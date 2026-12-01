"""The alignment taxonomy snapshot and the taxonomy sources it is built from."""

from http.client import HTTPException as UpstreamError

from flask import Blueprint, abort, jsonify

import extract
import research
import taxonomy_sources
from routes.common import MAX_EVIDENCE_LENGTH, MAX_URL_LENGTH, payload, require_source_url, text_field

blueprint = Blueprint("taxonomy", __name__)


@blueprint.get("/api/alignment-taxonomy")
def alignment_taxonomy_snapshot():
    return jsonify(taxonomy_sources.current_snapshot())


@blueprint.post("/api/taxonomy-sources")
def add_taxonomy_source():
    data = payload()
    evidence = text_field(data, "evidence", MAX_EVIDENCE_LENGTH, required=True)
    title = text_field(data, "title", 160, required=True)
    url = text_field(data, "source_url", MAX_URL_LENGTH)
    require_source_url(url)
    return jsonify(taxonomy_sources.save(title, evidence, url)), 201


@blueprint.post("/api/taxonomy-sources/<source_id>/analyze")
def analyze_taxonomy_source(source_id):
    try:
        return jsonify(taxonomy_sources.generate(source_id))
    except ValueError as error:
        abort(404, description=str(error))
    except research.ResearchError as error:
        abort(409, description=str(error))


@blueprint.post("/api/taxonomy-sources/preview")
def preview_taxonomy_source():
    url = text_field(payload(), "url", MAX_URL_LENGTH, required=True)
    try:
        return jsonify(readable_page(*extract.fetch(extract.normalize_url(url))))
    except ValueError as error:
        abort(422, description=str(error))
    except (OSError, UpstreamError):
        abort(502, description="Could not read that public page. Paste its text instead.")


def readable_page(url, html):
    """The page title and main text, trimmed to the evidence limit."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else url
    body = soup.find("article") or soup.find("main") or soup
    for element in body(["script", "style", "nav", "footer", "header"]):
        element.decompose()
    text = body.get_text("\n", strip=True)
    return {"title": title[:160], "source_url": url, "evidence": text[:MAX_EVIDENCE_LENGTH],
            "truncated": len(text) > MAX_EVIDENCE_LENGTH}
