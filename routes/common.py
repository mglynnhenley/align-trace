"""Request parsing, database access and incident loading shared by the route modules."""

import hashlib
import json
from contextlib import contextmanager
from urllib.parse import urlsplit

from flask import abort, g, request

import research
import store
import vals_incidents
import workbook
from research.profile import documentation_status

MAX_EVIDENCE_LENGTH = 30_000
MAX_URL_LENGTH = 2_048


def db():
    if "db" not in g:
        g.db = store.connect()
    return g.db


def close_db(_error):
    if "db" in g:
        g.db.close()


@contextmanager
def write_transaction():
    """Hold SQLite's write lock for the block; commit on success, roll back on error."""
    with db():
        db().execute("BEGIN IMMEDIATE")
        yield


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


def require_source_url(url, *, reject_whitespace=False):
    """Abort unless an optional source URL is empty or a public HTTP(S) link."""
    if url and ((reject_whitespace and any(char.isspace() for char in url)) or not valid_url(url)):
        abort(400, description="Enter an HTTP or HTTPS source URL.")


def id_list(data, field, maximum):
    values = data.get(field, [])
    if (not isinstance(values, list) or len(values) > maximum
            or not all(isinstance(value, str) and 1 <= len(value) <= 32 for value in values)):
        abort(400, description=f"Choose up to {maximum} valid {field.replace('_ids', '')} entries.")
    return list(dict.fromkeys(values))


def requested_revision():
    revision = payload().get("revision")
    if type(revision) is not int:
        abort(400, description="An incident revision is required.")
    return revision


def get_incident(incident_id):
    """An incident with its public sources, review facts, Vals report and latest classification."""
    row = db().execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if row is None:
        abort(404, description="Incident not found.")
    record = store.incident(row)
    record["public_sources"] = public_sources(incident_id)
    record["facts"] = review_facts(incident_id)
    record["documentation"] = documentation_status(record["facts"])
    report = vals_incidents.for_submission(row["source_url"], row["request_id"])
    if report:
        record["vals_incident"] = report
    record["classification_locked"] = classification_locked(record)
    analysis = latest_classification(incident_id, record["revision"])
    if analysis:
        record["classification_analysis"] = analysis
    return record


def public_sources(incident_id):
    return [dict(source) for source in db().execute(
        """SELECT publisher, url, title, excerpt, published_at, case_specific FROM incident_sources
           WHERE incident_id=? ORDER BY case_specific DESC, rowid""", (incident_id,),
    )]


def review_facts(incident_id):
    row = db().execute("SELECT data FROM incident_review_facts WHERE incident_id=?", (incident_id,)).fetchone()
    return json.loads(row["data"]) if row else {}


def latest_classification(incident_id, revision):
    row = db().execute(
        "SELECT * FROM incident_classifications WHERE incident_id=? ORDER BY id DESC LIMIT 1", (incident_id,),
    ).fetchone()
    if row is None:
        return None
    return {**json.loads(row["data"]), "id": row["id"], "stale": row["result_revision"] != revision}


def classification_locked(record):
    return (record["status"] != "pending" or record["classification_source"] == "human"
            or (record["classification_source"] == "legacy" and record["revision"] > 0))


def can_mine_incident(incident):
    return incident["status"] == "accepted" or (
        incident["status"] == "pending" and "vals_incident" in incident
    )


def incident_at(incident_id, revision, conflict):
    """Load an incident, or abort with 409 if it is no longer at the revision the caller saw."""
    record = get_incident(incident_id)
    if record["revision"] != revision:
        abort(409, description=conflict)
    return record


def save_facts(incident_id, facts):
    db().execute(
        """INSERT INTO incident_review_facts VALUES (?, ?)
           ON CONFLICT(incident_id) DO UPDATE SET data=excluded.data""",
        (incident_id, json.dumps(facts)),
    )


def bump_revision(incident_id):
    db().execute("UPDATE incidents SET revision=revision+1, updated_at=? WHERE id=?", (workbook.now(), incident_id))


def workbook_finding(catalog, evidence_id):
    return next((row for row in catalog["evidence"] if row["Evidence ID"] == evidence_id), None)


def workbook_finding_labels(finding):
    return workbook.split_ids(finding["Type IDs"]), workbook.split_ids(finding["Circumstance IDs"])


def save_draft(draft, evidence_id, version):
    """Store a draft keyed by its content hash; returns (draft_id, 1 if newly inserted else 0)."""
    content = json.dumps(draft, sort_keys=True, ensure_ascii=False)
    fingerprint = hashlib.sha256(content.encode()).hexdigest()
    draft_id = "EV-" + fingerprint[:16].upper()
    result = db().execute(
        "INSERT OR IGNORE INTO drafts VALUES (?, ?, ?, ?, ?, ?)",
        (draft_id, fingerprint, evidence_id, version, content, workbook.now()),
    )
    return draft_id, result.rowcount


def require_provider():
    if not research.available():
        abort(503, description="OpenRouter is not connected. Set OPENROUTER_API_KEY (or "
              "ALIGNTRACE_OPENROUTER_API_KEY) in the server environment, then restart the server.")


def generate_research(generate, *args, **options):
    """Run a model-backed generator, mapping provider problems to 503/502 and attaching trace metadata."""
    require_provider()
    try:
        with research.trace() as trace:
            result = generate(*args, **options)
    except research.ResearchError as error:
        abort(502, description=str(error))
    return {**result, "generation_meta": trace.meta()}
