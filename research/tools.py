"""Read-only tools the model can call while drafting."""

import re
from http.client import HTTPException

import extract
import workbook

from . import cassette
from .schemas import TEXT, object_schema

TOOLS = [
    {"type": "function", "name": "read_public_article", "strict": True,
     "description": "Read candidate excerpts from a public article supplied by the author, numbered starting at 1.",
     "parameters": object_schema(source_number={"type": "integer"})},
    {"type": "function", "name": "find_workbook_evidence", "strict": True,
     "description": "Find published evidence in the shared taxonomy workbook by type ID or topic. This tool does not read private submissions.",
     "parameters": object_schema(query=TEXT)},
]


def cited_pages(response, prefix, section, *, limit, excerpt_limit=1500):
    """Unique public pages cited by a web-search response, as references with IDs prefix1, prefix2, ...

    Only url_citation annotations with an excerpt count; the model's own summary text is never used as evidence.
    """
    pages = {}
    for item in response.get("output") or []:
        if item.get("type") != "message":
            continue
        for part in item.get("content") or []:
            for annotation in part.get("annotations") or []:
                if annotation.get("type") != "url_citation":
                    continue
                url = annotation.get("url", "")
                excerpt = annotation.get("content") or ""
                if not isinstance(url, str) or not isinstance(excerpt, str) or not excerpt.strip():
                    continue
                try:
                    normalized = extract.normalize_url(url)
                except ValueError:
                    continue
                if normalized not in pages:
                    pages[normalized] = {"id": f"{prefix}{len(pages) + 1}",
                                         "title": str(annotation.get("title") or normalized)[:250],
                                         "section": section, "url": normalized,
                                         "excerpt": excerpt.strip()[:excerpt_limit]}
                if len(pages) == limit:
                    return list(pages.values())
    return list(pages.values())


def find_evidence(catalog, query, selected_type, *, circumstances=(), evidence_id=""):
    terms = set(re.findall(r"[a-z0-9-]{3,}", query[:220].lower()))
    conditions = set(circumstances)
    sources = {row["Source ID"]: row for row in catalog["sources"]}
    ranked = []
    for row in catalog["evidence"]:
        description = " ".join(row.get(key, "") for key in
                               ("Type IDs", "Circumstance IDs", "Observed behavior", "Source-specific setting"))
        score = len(terms & set(re.findall(r"[a-z0-9-]{3,}", description.lower())))
        if selected_type and selected_type in workbook.split_ids(row.get("Type IDs", "")):
            score += 3
        score += 5 * len(conditions.intersection(workbook.split_ids(row.get("Circumstance IDs", ""))))
        is_seed = evidence_id == row["Evidence ID"]
        if score or is_seed:
            ranked.append((not is_seed, -score, row["Evidence ID"], row))
    hits = []
    for _, _, id_, row in sorted(ranked)[:5]:
        source = sources.get(row["Source ID"], {})
        url = source.get("URL", "")
        hits.append({"id": "W:" + id_, "title": source.get("Title") or "Workbook finding",
                     "section": row.get("Page or section") or id_, "url": url,
                     "excerpt": row.get("Observed behavior", "")[:850], "limitations": row.get("Limitations", "")[:300],
                     "condition": row.get("Abstract circumstance", "")[:300]})
    return hits


def read_article(sources, index, catalog):
    normalized = sources[index - 1]
    try:
        url, html = cassette.fetch_page(normalized, extract.fetch)
        article = extract.extract(html, url, catalog)
    except (ValueError, OSError, HTTPException):
        return {"source_number": index, "error": "No readable article passages were available."}
    findings = [
        {"id": f"A:{index}:{i}", "title": article["title"], "section": entry["section"], "url": entry["url"],
         "excerpt": entry["excerpt"][:1000], "kind": entry["kind"]}
        for i, entry in enumerate(article["findings"][:6], 1)
    ]
    return {"source_number": index, "findings": findings}
