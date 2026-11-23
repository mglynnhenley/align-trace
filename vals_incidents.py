"""Curated summaries of the Vals AI incident tracker."""

import json
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

INDEX = "https://www.vals.ai/incidents"
REPORTS = {
    slug: {"slug": slug, "url": f"{INDEX}/{slug}", "setting": "Benchmark run",
           "verification": "Verified by Vals", **report}
    for slug, report in json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8")).items()
}


def preview(url):
    parts = urlsplit(url)
    if parts.hostname not in {"www.vals.ai", "vals.ai"}:
        return None
    path = parts.path.rstrip("/")
    if path == "/incidents":
        return list(REPORTS.values())
    if path.startswith("/incidents/"):
        report = REPORTS.get(path.removeprefix("/incidents/"))
        if not report:
            raise ValueError("This report is outside the curated Vals collection. Paste an excerpt to send it to review.")
        return [report]
    return None


def request_id(report):
    return str(uuid5(NAMESPACE_URL, "aligntrace:vals:" + report["url"]))


def for_submission(source_url, submission_id):
    report = REPORTS.get(source_url.removeprefix(INDEX + "/"))
    if report and source_url == report["url"] and submission_id == request_id(report):
        return report
    return None


def suggestions(report, catalog):
    return {
        collection: [
            {"id": row[id_field], "label": row[label_field], "score": 1, "matches": [report["pattern"]]}
            for row in catalog[collection] if row[id_field] in report[collection]
        ]
        for collection, id_field, label_field in (
            ("types", "Type ID", "Name"), ("circumstances", "Circumstance ID", "Label"),
        )
    }
