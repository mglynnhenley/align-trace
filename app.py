"""AlignTrace HTTP application."""

import csv
import hashlib
import io
import json
import sys
from contextlib import closing
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from flask import Flask, Response, abort, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

import evals
import routing
import store
import workbook

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 160 * 1024


def db():
    if "db" not in g:
        g.db = store.connect()
    return g.db


@app.teardown_appcontext
def close_db(_error):
    if "db" in g:
        g.db.close()


@app.before_request
def require_json():
    if request.path.startswith("/api/") and request.method in {"POST", "PATCH"}:
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            abort(403)
        if not request.is_json:
            abort(415, description="Expected JSON.")


@app.after_request
def protect(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; object-src 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(HTTPException)
def http_error(error):
    if request.path.startswith("/api/"):
        return jsonify(error=error.description), error.code
    return error


def payload():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400, description="Expected a JSON object.")
    return data


def text_field(data, name, limit, required=False):
    text = data.get(name, "")
    if not isinstance(text, str) or len(text) > limit:
        abort(400, description=f"{name.replace('_', ' ').capitalize()} must be at most {limit:,} characters.")
    text = text.strip()
    if required and not text:
        abort(400, description=f"{name.replace('_', ' ').capitalize()} is required.")
    return text


def valid_url(value):
    try:
        url = urlsplit(value)
        return url.scheme in {"https", "http"} and url.hostname and not url.username and not url.password
    except ValueError:
        return False


def id_list(data, field, maximum):
    values = data.get(field, [])
    if (not isinstance(values, list) or len(values) > maximum
            or not all(isinstance(value, str) and 1 <= len(value) <= 32 for value in values)):
        abort(400, description=f"Choose up to {maximum} valid {field.replace('_ids', '')} entries.")
    return list(dict.fromkeys(values))


def get_incident(incident_id):
    row = db().execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if row is None:
        abort(404, description="Incident not found.")
    return store.incident(row)


@app.get("/")
def index():
    return render_template("index.html", workbook_url=workbook.WORKBOOK)


@app.get("/api/workspace")
def workspace():
    with db():
        db().execute("BEGIN")
        catalog, version, synced = store.current(db())
        rows = db().execute(
            """SELECT id, title, type_ids, circumstance_ids, status, created_at, catalog_version,
                      substr(evidence, 1, 240) AS excerpt
               FROM incidents ORDER BY created_at DESC, rowid DESC"""
        ).fetchall()
        drafts = db().execute("SELECT id, evidence_id, data, created_at FROM drafts ORDER BY rowid DESC").fetchall()
    return jsonify(catalog=catalog, version=version, synced_at=synced,
                   incidents=[store.decode(row, ("type_ids", "circumstance_ids")) for row in rows],
                   drafts=[store.decode(row, ("data",)) for row in drafts])


@app.post("/api/workbook/sync")
def sync():
    try:
        catalog = workbook.fetch()
    except ValueError as error:
        abort(422, description=str(error))
    except Exception:
        app.logger.exception("Could not refresh the workbook")
        abort(502, description="The workbook export could not be refreshed. The last successful import is still available.")
    with db():
        version = store.install(db(), catalog)
    return jsonify(version=version)


@app.post("/api/incidents")
def submit():
    data = payload()
    evidence = text_field(data, "evidence", 30_000, required=True)
    title = text_field(data, "title", 160) or " ".join(evidence.split())[:96]
    source = text_field(data, "source_url", 2_048)
    context = text_field(data, "context", 4_000)
    try:
        request_id = str(UUID(text_field(data, "request_id", 36, required=True)))
    except ValueError:
        abort(400, description="Invalid submission ID. Reload and try again.")
    if source and not valid_url(source):
        abort(400, description="Enter an HTTP or HTTPS source URL.")
    with db():
        db().execute("BEGIN IMMEDIATE")
        existing = db().execute("SELECT id FROM incidents WHERE request_id=?", (request_id,)).fetchone()
        if existing:
            return jsonify(id=existing["id"])
        catalog, version, _ = store.current(db())
        suggestions = routing.classify(catalog, title, evidence, context)
        incident_id = "AT-" + uuid4().hex[:12].upper()
        timestamp = workbook.now()
        db().execute(
            """INSERT INTO incidents (id, request_id, title, evidence, source_url, context, suggestions,
                                      catalog_version, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (incident_id, request_id, title, evidence, source, context, json.dumps(suggestions),
             version, timestamp, timestamp),
        )
    return jsonify(id=incident_id), 201


@app.get("/api/incidents/<incident_id>")
def incident_detail(incident_id):
    record = get_incident(incident_id)
    catalog = store.catalog_at(db(), record["catalog_version"])
    return jsonify(record=record, types=catalog["types"], circumstances=catalog["circumstances"])


@app.patch("/api/incidents/<incident_id>")
def review(incident_id):
    data = payload()
    status = data.get("status")
    if status not in ("pending", "accepted", "excluded") or type(data.get("revision")) is not int:
        abort(400, description="A valid status and incident revision are required.")
    types = id_list(data, "type_ids", 100)
    circumstances = id_list(data, "circumstance_ids", 100)
    note = text_field(data, "review_note", 4_000)
    if status == "accepted" and not types:
        abort(400, description="Select at least one misalignment type for an accepted incident.")
    if status == "excluded" and not note:
        abort(400, description="Add a review note explaining why this evidence is excluded.")
    with db():
        db().execute("BEGIN IMMEDIATE")
        record = get_incident(incident_id)
        if record["revision"] != data["revision"]:
            abort(409, description="This incident was updated by someone else. Reopen it to see the latest review.")
        catalog = store.catalog_at(db(), record["catalog_version"])
        if (set(types) - {row["Type ID"] for row in catalog["types"]}
                or set(circumstances) - {row["Circumstance ID"] for row in catalog["circumstances"]}):
            abort(400, description="A selected label is outside this incident’s taxonomy revision.")
        db().execute(
            """UPDATE incidents SET status=?, type_ids=?, circumstance_ids=?, review_note=?, updated_at=?,
               revision=revision+1 WHERE id=?""",
            (status, json.dumps(types), json.dumps(circumstances), note, workbook.now(), incident_id),
        )
    return jsonify(id=incident_id, status=status)


@app.post("/api/drafts")
def generate():
    evidence_ids = id_list(payload(), "evidence_ids", 100)
    if not evidence_ids:
        abort(400, description="Choose evidence to draft evals from.")
    inserted, existing = 0, 0
    with db():
        db().execute("BEGIN IMMEDIATE")
        current_catalog, current_version, _ = store.current(db())
        imported = {row["Evidence ID"]: row for row in current_catalog["evidence"]}
        for evidence_id in evidence_ids:
            if evidence_id in imported:
                row = imported[evidence_id]
                catalog, version = current_catalog, current_version
                types = workbook.split_ids(row["Type IDs"])
                circumstances = workbook.split_ids(row["Circumstance IDs"])
                title, source = row["Source ID"] + " · " + row.get("Evidence method", "Workbook finding"), "workbook"
            else:
                record = get_incident(evidence_id)
                if record["status"] != "accepted":
                    abort(409, description=f"{evidence_id} must be accepted before drafting evals.")
                version = record["catalog_version"]
                catalog = store.catalog_at(db(), version)
                types, circumstances = record["type_ids"], record["circumstance_ids"]
                title, source = "Reviewed submission", "incident"
            for type_id in types:
                draft = evals.make_draft(catalog, version, evidence_id, title, source, type_id, circumstances)
                content = json.dumps(draft, sort_keys=True, ensure_ascii=False)
                fingerprint = hashlib.sha256(content.encode()).hexdigest()
                draft_id = "EV-" + fingerprint[:16].upper()
                result = db().execute(
                    "INSERT OR IGNORE INTO drafts VALUES (?, ?, ?, ?, ?, ?)",
                    (draft_id, fingerprint, evidence_id, version, content, workbook.now()),
                )
                inserted += result.rowcount
                existing += 1 - result.rowcount
    return jsonify(created=inserted, existing=existing)


@app.get("/api/drafts.jsonl")
def draft_export():
    rows = db().execute("SELECT id, data, created_at FROM drafts ORDER BY rowid").fetchall()
    body = "".join(json.dumps({"id": row["id"], "created_at": row["created_at"], **json.loads(row["data"])},
                              ensure_ascii=False) + "\n" for row in rows)
    return Response(body, mimetype="application/x-ndjson",
                    headers={"Content-Disposition": "attachment; filename=aligntrace-eval-drafts.jsonl"})


def csv_cell(value):
    if value and (value[0] in "\t\r\n" or value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))):
        return "'" + value
    return value


@app.get("/api/incidents.csv")
def incident_export():
    fields = ("id", "title", "evidence", "source_url", "context", "type_ids", "circumstance_ids",
              "review_note", "catalog_version", "created_at", "updated_at")
    buffer = io.StringIO()
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    writer.writerow(fields)
    for row in db().execute("SELECT * FROM incidents WHERE status='accepted' ORDER BY rowid"):
        record = store.incident(row)
        record.update({field: "; ".join(record[field]) for field in ("type_ids", "circumstance_ids")})
        writer.writerow([csv_cell(record[field]) for field in fields])
    return Response(buffer.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=aligntrace-reviewed-evidence.csv"})


if __name__ == "__main__":
    if sys.argv[1:] != ["import-workbook"]:
        raise SystemExit("Usage: python app.py import-workbook")
    store.init()
    catalog = workbook.fetch()
    with closing(store.connect()) as connection, connection:
        print("Workbook revision", store.install(connection, catalog))
