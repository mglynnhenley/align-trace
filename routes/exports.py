"""Downloadable exports: eval drafts (JSONL), the current taxonomy (JSON) and accepted incidents (CSV)."""

import csv
import io
import json

from flask import Blueprint, Response

import store
from routes.common import db

ACCEPTED_INCIDENT_FIELDS = ("id", "title", "evidence", "source_url", "context", "type_ids", "circumstance_ids",
                            "review_note", "catalog_version", "created_at", "updated_at")
SPREADSHEET_FORMULA_PREFIXES = ("=", "+", "-", "@", "＝", "＋", "－", "＠")

blueprint = Blueprint("exports", __name__)


@blueprint.get("/api/drafts.jsonl")
def draft_export():
    rows = db().execute("SELECT id, data, created_at FROM drafts ORDER BY rowid").fetchall()
    body = "".join(json.dumps({"id": row["id"], "created_at": row["created_at"], **json.loads(row["data"])},
                              ensure_ascii=False) + "\n" for row in rows)
    return attachment(body, "application/x-ndjson", "aligntrace-eval-drafts.jsonl")


@blueprint.get("/api/taxonomy.json")
def taxonomy_export():
    catalog, version, _ = store.current(db())
    body = json.dumps({"revision": version, "catalog": catalog}, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return attachment(body, "application/json", "aligntrace-taxonomy.json")


@blueprint.get("/api/incidents.csv")
def incident_export():
    buffer = io.StringIO()
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    writer.writerow(ACCEPTED_INCIDENT_FIELDS)
    for row in db().execute("SELECT * FROM incidents WHERE status='accepted' ORDER BY rowid"):
        record = store.incident(row)
        record.update({field: "; ".join(record[field]) for field in ("type_ids", "circumstance_ids")})
        writer.writerow([csv_cell(record[field]) for field in ACCEPTED_INCIDENT_FIELDS])
    return attachment(buffer.getvalue(), "text/csv", "aligntrace-reviewed-evidence.csv")


def attachment(body, mimetype, filename):
    return Response(body, mimetype=mimetype, headers={"Content-Disposition": f"attachment; filename={filename}"})


def csv_cell(value):
    """Neutralise values a spreadsheet would otherwise run as a formula."""
    if value and (value[0] in "\t\r\n" or value.lstrip().startswith(SPREADSHEET_FORMULA_PREFIXES)):
        return "'" + value
    return value
