from datetime import datetime
import json
import os
import requests


SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


def _extract_since_value(metric_dict: dict) -> int:
    """Extract the rolling 5-year metric value (key starting with 'since_')."""
    for key, value in metric_dict.items():
        if key.startswith("since_") and value is not None:
            return int(value)
    return 0


def fetch_author_profile(scholar_id: str, serpapi_key: str) -> dict:
    """Fetch Google Scholar author profile and all publications via SerpApi."""
    params = {
        "engine": "google_scholar_author",
        "author_id": scholar_id,
        "api_key": serpapi_key,
        "hl": "en",
        "num": 100,
    }

    all_articles = []
    first_page = None
    start = 0

    while True:
        page_params = {**params, "start": start}
        response = requests.get(SERPAPI_ENDPOINT, params=page_params, timeout=30)
        response.raise_for_status()
        payload = response.json()

        if "error" in payload:
            raise RuntimeError(f"SerpApi returned an error: {payload['error']}")

        if first_page is None:
            first_page = payload

        articles = payload.get("articles", [])
        all_articles.extend(articles)

        pagination = payload.get("serpapi_pagination", {})
        if not pagination.get("next") or len(articles) < 100:
            break
        start += len(articles)

    return build_author_data(scholar_id, first_page or {}, all_articles)


def build_author_data(scholar_id: str, payload: dict, articles: list) -> dict:
    """Convert SerpApi response into the gs_data.json schema expected by the site."""
    author_info = payload.get("author", {})
    cited_by = payload.get("cited_by", {})

    total_citations = 0
    citedby5y = 0
    hindex = 0
    hindex5y = 0
    i10index = 0
    i10index5y = 0

    for row in cited_by.get("table", []):
        if "citations" in row:
            total_citations = int(row["citations"].get("all") or 0)
            citedby5y = _extract_since_value(row["citations"])
        elif "h_index" in row:
            hindex = int(row["h_index"].get("all") or 0)
            hindex5y = _extract_since_value(row["h_index"])
        elif "i10_index" in row:
            i10index = int(row["i10_index"].get("all") or 0)
            i10index5y = _extract_since_value(row["i10_index"])

    cites_per_year = {
        str(item["year"]): int(item.get("citations") or 0)
        for item in cited_by.get("graph", [])
        if "year" in item
    }

    publications = {}
    for article in articles:
        citation_id = article.get("citation_id")
        if not citation_id:
            continue
        article_cited_by = article.get("cited_by") or {}
        raw_cites_id = article_cited_by.get("cites_id")
        cites_id_list = [c.strip() for c in str(raw_cites_id).split(",") if c.strip()] if raw_cites_id else []

        pub_entry = {
            "container_type": "Publication",
            "source": "AUTHOR_PUBLICATION_ENTRY",
            "bib": {
                "title": article.get("title", ""),
                "pub_year": str(article.get("year") or ""),
                "author": article.get("authors", ""),
                "citation": article.get("publication", ""),
            },
            "filled": False,
            "author_pub_id": citation_id,
            "num_citations": int(article_cited_by.get("value") or 0),
        }
        if article_cited_by.get("link"):
            pub_entry["citedby_url"] = article_cited_by["link"]
        if cites_id_list:
            pub_entry["cites_id"] = cites_id_list

        publications[citation_id] = pub_entry

    return {
        "container_type": "Author",
        "filled": ["basics", "publications", "indices", "counts"],
        "scholar_id": scholar_id,
        "source": "AUTHOR_PROFILE_PAGE",
        "name": author_info.get("name", ""),
        "url_picture": author_info.get("thumbnail", ""),
        "affiliation": author_info.get("affiliations", ""),
        "interests": [i.get("title", "") for i in author_info.get("interests", []) if i.get("title")],
        "email_domain": author_info.get("email", ""),
        "homepage": author_info.get("website", ""),
        "citedby": total_citations,
        "publications": publications,
        "citedby5y": citedby5y,
        "hindex": hindex,
        "hindex5y": hindex5y,
        "i10index": i10index,
        "i10index5y": i10index5y,
        "cites_per_year": cites_per_year,
        "updated": str(datetime.now()),
    }


def main() -> None:
    scholar_id = os.environ.get("GOOGLE_SCHOLAR_ID", "").strip()
    serpapi_key = os.environ.get("SERPAPI_KEY", "").strip()

    if not scholar_id:
        raise ValueError("Missing required environment variable: GOOGLE_SCHOLAR_ID")
    if not serpapi_key:
        raise ValueError("Missing required environment variable: SERPAPI_KEY")

    print(">>> Fetching Google Scholar stats via SerpApi for:", scholar_id)
    author = fetch_author_profile(scholar_id, serpapi_key)
    print(json.dumps(author, indent=2, ensure_ascii=False))

    os.makedirs("results", exist_ok=True)
    with open("results/gs_data.json", "w", encoding="utf-8") as outfile:
        json.dump(author, outfile, ensure_ascii=False)

    shieldsio_data = {
        "schemaVersion": 1,
        "label": "citations",
        "message": f"{author['citedby']}",
    }
    with open("results/gs_data_shieldsio.json", "w", encoding="utf-8") as outfile:
        json.dump(shieldsio_data, outfile, ensure_ascii=False)


if __name__ == "__main__":
    main()
