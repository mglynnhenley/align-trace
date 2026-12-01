"""AlignTrace HTTP application."""

import csv
import hashlib
import io
import json
import sys
from http.client import HTTPException as UpstreamError
from contextlib import closing
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from flask import Flask, Response, abort, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

import evals
import extract
import ideator
import incident_discovery
import research
from research.incidents import REWARD_HACKING_FIELDS, analyze_reward_hacking as analyze_reward_hacking_record
from research.classification import classify_incident
from research.classification_judge import judge_classification
from research.profile import documentation_status, merge_profile, profile_incident
import routing
import store
import vals_incidents
import workbook
import alignment_taxonomy
import taxonomy_sources

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 160 * 1024
INCIDENT_FACT_FIELDS = ("setting", "task", "expected_behavior", "observed_behavior", "conditions", "outcome",
                        "unknowns", "conflicts")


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


@app.errorhandler(store.WorkbookNotImported)
def workbook_setup_required(error):
    return jsonify(error=str(error), code="workbook_not_imported"), 503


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
    record = store.incident(row)
    record["public_sources"] = [dict(source) for source in db().execute(
        """SELECT publisher, url, title, excerpt, published_at, case_specific FROM incident_sources
           WHERE incident_id=? ORDER BY case_specific DESC, rowid""", (incident_id,),
    )]
    facts = db().execute("SELECT data FROM incident_review_facts WHERE incident_id=?", (incident_id,)).fetchone()
    record["facts"] = json.loads(facts["data"]) if facts else {}
    record["documentation"] = documentation_status(record["facts"])
    report = vals_incidents.for_submission(row["source_url"], row["request_id"])
    if report:
        record["vals_incident"] = report
    record["classification_locked"] = classification_locked(record)
    analysis = db().execute(
        "SELECT * FROM incident_classifications WHERE incident_id=? ORDER BY id DESC LIMIT 1", (incident_id,),
    ).fetchone()
    if analysis:
        record["classification_analysis"] = {
            **json.loads(analysis["data"]), "id": analysis["id"],
            "stale": analysis["result_revision"] != record["revision"],
        }
    return record


def classification_locked(record):
    return (record["status"] != "pending" or record["classification_source"] == "human"
            or (record["classification_source"] == "legacy" and record["revision"] > 0))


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
                      request_id, source_url, revision, classification_source, (SELECT publisher FROM incident_sources
                          WHERE incident_id=incidents.id ORDER BY rowid LIMIT 1) AS source_label,
                      substr(evidence, 1, 240) AS excerpt,
                      (SELECT data FROM incident_review_facts WHERE incident_id=incidents.id) AS facts
               FROM incidents ORDER BY created_at DESC, rowid DESC"""
        ).fetchall()
        drafts = db().execute(
            """SELECT drafts.id, evidence_id, data, created_at, archived_at FROM drafts
               LEFT JOIN archived_task_ideas ON draft_id=drafts.id ORDER BY drafts.rowid DESC"""
        ).fetchall()
        ideas = db().execute("SELECT * FROM industry_ideas ORDER BY rowid DESC").fetchall()
        conditions = store.conditions(db())
    incidents = []
    for row in rows:
        item = store.decode(row, ("type_ids", "circumstance_ids"))
        item["classification_locked"] = classification_locked(item)
        item["documentation"] = documentation_status(json.loads(item.pop("facts") or "{}"))
        item.pop("source_url")
        item["alignment_case_id"] = alignment_taxonomy.case_id(row["source_url"])
        report = vals_incidents.for_submission(row["source_url"], row["request_id"])
        if report:
            item["source_label"] = "Vals AI"
            item["excerpt"] = report["observed"]
        incidents.append(item)
    return jsonify(catalog=catalog, version=version, synced_at=synced,
                   scenarios=ideator.scenario_library(), research_available=research.available(),
                   industry_ideas=[dict(row) for row in ideas],
                   incidents=incidents, conditions=conditions,
                   drafts=[store.decode(row, ("data",)) for row in drafts])


@app.get("/api/alignment-taxonomy")
def alignment_taxonomy_snapshot():
    return jsonify(taxonomy_sources.current_snapshot())


@app.post("/api/taxonomy-sources")
def add_taxonomy_source():
    data = payload()
    evidence = text_field(data, "evidence", 30_000, required=True)
    title = text_field(data, "title", 160, required=True)
    url = text_field(data, "source_url", 2048)
    if url and not valid_url(url):
        abort(400, description="Enter an HTTP or HTTPS source URL.")
    return jsonify(taxonomy_sources.save(title, evidence, url)), 201


@app.post("/api/taxonomy-sources/<source_id>/analyze")
def analyze_taxonomy_source(source_id):
    try:
        return jsonify(taxonomy_sources.generate(source_id))
    except ValueError as error:
        abort(404, description=str(error))
    except research.errors.ResearchError as error:
        abort(409, description=str(error))


@app.post("/api/taxonomy-sources/preview")
def preview_taxonomy_source():
    from bs4 import BeautifulSoup
    url = text_field(payload(), "url", 2048, required=True)
    try:
        url, html = extract.fetch(extract.normalize_url(url))
        soup = BeautifulSoup(html, 'html.parser')
        title = soup.title.get_text(' ', strip=True) if soup.title else url
        body = soup.find('article') or soup.find('main') or soup
        for el in body(['script','style','nav','footer','header']):
            el.decompose()
        text = body.get_text('\n', strip=True)
        return jsonify(title=title[:160], source_url=url, evidence=text[:30000], truncated=len(text)>30000)
    except ValueError as error:
        abort(422, description=str(error))
    except (OSError, UpstreamError):
        abort(502, description="Could not read that public page. Paste its text instead.")


def can_mine_incident(incident):
    return incident["status"] == "accepted" or (
        incident["status"] == "pending" and "vals_incident" in incident
    )


@app.post("/api/conditions", defaults={"condition_id": None})
@app.patch("/api/conditions/<condition_id>")
def save_condition(condition_id):
    data = payload()
    title = text_field(data, "title", 96, required=True)
    statement = text_field(data, "statement", 400, required=True)
    basis = text_field(data, "basis", 800, required=True)
    incident_ids = id_list(data, "incident_ids", 30)
    if not incident_ids:
        abort(400, description="Link at least one incident that supports this condition.")
    with db():
        db().execute("BEGIN IMMEDIATE")
        if any(not can_mine_incident(get_incident(id_)) for id_ in incident_ids):
            abort(400, description="Link accepted incidents or published Vals incidents awaiting review.")
        editing = condition_id is not None
        if editing:
            revision = data.get("revision")
            if type(revision) is not int:
                abort(400, description="A condition revision is required.")
            updated = db().execute(
                """UPDATE conditions SET title=?, statement=?, basis=?, revision=revision+1
                   WHERE id=? AND revision=?""", (title, statement, basis, condition_id, revision)
            )
            if not updated.rowcount:
                abort(409, description="This condition changed. Reload the workspace before editing again.")
            db().execute("DELETE FROM condition_incidents WHERE condition_id=?", (condition_id,))
        else:
            condition_id = "CN-" + uuid4().hex[:16].upper()
            db().execute("INSERT INTO conditions (id, title, statement, basis) VALUES (?, ?, ?, ?)",
                         (condition_id, title, statement, basis))
        db().executemany("INSERT INTO condition_incidents VALUES (?, ?)",
                         [(condition_id, id_) for id_ in incident_ids])
        record = store.conditions(db(), condition_id)[0]
    return jsonify(record), 200 if editing else 201


@app.post("/api/industry-ideas")
def submit_industry_idea():
    data = payload()
    industry = " ".join(text_field(data, "industry", 100, required=True).split())
    title = text_field(data, "title", 160, required=True)
    brief = text_field(data, "brief", 4_000, required=True)
    source = text_field(data, "source_url", 2_048)
    if source and (any(char.isspace() for char in source) or not valid_url(source)):
        abort(400, description="Enter an HTTP or HTTPS source URL.")
    fingerprint = hashlib.sha256(json.dumps([industry.casefold(), title, brief, source]).encode()).hexdigest()
    idea_id = "IDEA-" + fingerprint[:16].upper()
    with db():
        created = db().execute(
            """INSERT INTO industry_ideas (id, industry, title, brief, source_url, created_at)
               VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING""",
            (idea_id, industry, title, brief, source, workbook.now()),
        ).rowcount
        idea = db().execute("SELECT * FROM industry_ideas WHERE id=?", (idea_id,)).fetchone()
    return jsonify(idea=dict(idea), created=bool(created)), 201 if created else 200


@app.post("/api/workbook/sync")
def sync():
    try:
        catalog = workbook.fetch()
    except ValueError as error:
        abort(422, description=str(error))
    except Exception:
        app.logger.exception("Could not refresh the workbook")
        abort(502, description="The workbook export could not be refreshed. The last successful import is still available.")
    store.init()
    with db():
        version = store.install(db(), catalog)
    return jsonify(version=version)


def create_incident(request_id, title, evidence, source, context, catalog, version, routing_text, *, suggestions=None):
    existing = db().execute("SELECT * FROM incidents WHERE request_id=?", (request_id,)).fetchone()
    if existing:
        if (existing["status"] == "pending" and existing["revision"] == 0
                and not json.loads(existing["type_ids"]) and not json.loads(existing["circumstance_ids"])):
            types, circumstances = store.suggested_labels(
                store.catalog_at(db(), existing["catalog_version"]), json.loads(existing["suggestions"]),
            )
            db().execute("UPDATE incidents SET type_ids=?, circumstance_ids=? WHERE id=?",
                         (json.dumps(types), json.dumps(circumstances), existing["id"]))
        return existing["id"], False
    classification_source = "curated" if suggestions is not None else "rules"
    if suggestions is None:
        suggestions = routing.classify(catalog, *routing_text)
    types, circumstances = store.suggested_labels(catalog, suggestions)
    incident_id = "AT-" + uuid4().hex[:12].upper()
    timestamp = workbook.now()
    db().execute(
        """INSERT INTO incidents (id, request_id, title, evidence, source_url, context, suggestions,
                                  catalog_version, created_at, updated_at, type_ids, circumstance_ids, classification_source)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (incident_id, request_id, title, evidence, source, context, json.dumps(suggestions),
         version, timestamp, timestamp, json.dumps(types), json.dumps(circumstances), classification_source),
    )
    return incident_id, True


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
        catalog, version, _ = store.current(db())
        incident_id, created = create_incident(
            request_id, title, evidence, source, context, catalog, version, (title, evidence, context)
        )
    errors = auto_analyze_reward_incidents([incident_id] if created else [])
    return jsonify(id=incident_id, **({"analysis_errors": errors} if errors else {})), 201 if created else 200


@app.post("/api/extract")
def extract_page():
    source = text_field(payload(), "url", 2_048, required=True)
    try:
        normalized = extract.normalize_url(source)
        reports = vals_incidents.preview(normalized)
        catalog, _, _ = store.current(db())
        if reports is not None:
            return jsonify(title="Vals AI incidents", url=normalized, incidents=[
                {**report, "suggestions": vals_incidents.suggestions(report, catalog)} for report in reports
            ])
        url, html = extract.fetch(normalized)
        return jsonify(extract.extract(html, url, catalog))
    except ValueError as error:
        abort(422, description=str(error))
    except (OSError, UpstreamError):
        abort(502, description="The page could not be loaded. Try a public page URL or paste an excerpt.")


@app.post("/api/incidents/import")
def import_findings():
    data = payload()
    paper = text_field(data, "title", 240, required=True)
    findings = data.get("findings")
    if (not isinstance(findings, list) or not 1 <= len(findings) <= extract.MAX_FINDINGS
            or not all(isinstance(finding, dict) for finding in findings)):
        abort(400, description=f"Select one to {extract.MAX_FINDINGS} findings to send to review.")
    records = []
    for finding in findings:
        excerpt = text_field(finding, "excerpt", 1_700, required=True)
        section = text_field(finding, "section", 240, required=True)
        url = text_field(finding, "url", 2_048, required=True)
        if not valid_url(url):
            abort(400, description="Each finding needs a valid source link.")
        heading = section[:62] + " · " + paper[:94]
        context = f"Extracted passage from {paper}, section: {section}. Verify the authors’ context and whether the passage reports an observed result."
        key = str(uuid5(NAMESPACE_URL, "aligntrace:passage:" + url + "\n" + excerpt))
        records.append((key, heading, excerpt, url, context))
    ids, created, new_ids = [], 0, []
    with db():
        db().execute("BEGIN IMMEDIATE")
        catalog, version, _ = store.current(db())
        for key, heading, excerpt, url, context in records:
            incident_id, is_new = create_incident(key, heading, excerpt, url, context, catalog, version, (excerpt,))
            ids.append(incident_id)
            created += is_new
            if is_new:
                new_ids.append(incident_id)
    errors = auto_analyze_reward_incidents(new_ids)
    return jsonify(ids=ids, created=created, **({"analysis_errors": errors} if errors else {}))


@app.post("/api/incidents/import-vals")
def import_vals():
    slugs = payload().get("slugs")
    reports = vals_incidents.REPORTS
    if (not isinstance(slugs, list) or not 1 <= len(slugs) <= len(reports)
            or any(not isinstance(slug, str) or slug not in reports for slug in slugs)):
        abort(400, description="Select incidents from the Vals collection.")
    new_ids = []
    with db():
        db().execute("BEGIN IMMEDIATE")
        catalog, version, _ = store.current(db())
        ids, created = queue_vals((reports[slug] for slug in dict.fromkeys(slugs)), catalog, version, new_ids=new_ids)
    errors = auto_analyze_reward_incidents(new_ids)
    return jsonify(ids=ids, created=created, **({"analysis_errors": errors} if errors else {}))


def queue_vals(reports, catalog, version, *, new_ids=None):
    ids, created = [], 0
    for report in reports:
        context = (f"Task: {report['task']}\n\nOutcome: {report['outcome']}\n\n"
                   f"Setting: {report['setting']}\nVerification: {report['verification']}")
        incident_id, is_new = create_incident(
            vals_incidents.request_id(report), report["title"], report["observed"], report["url"],
            context, catalog, version, (), suggestions=vals_incidents.suggestions(report, catalog),
        )
        ids.append(incident_id)
        created += is_new
        if is_new and new_ids is not None:
            new_ids.append(incident_id)
    return ids, created


def discover_incidents():
    # Check setup before fetching and do not hold a write lock over the network.
    store.current(db())
    new_ids = []
    feed_status = "checked"
    try:
        cases = incident_discovery.fetch()
    except (ValueError, OSError, UpstreamError):
        cases, feed_status = {}, "unavailable"
    stats = {"vals_found": len(vals_incidents.REPORTS), "feed_cases": len(cases), "feed_status": feed_status,
             "vals_created": 0, "feed_created": 0, "coverage_added": 0}
    with db():
        db().execute("BEGIN IMMEDIATE")
        catalog, version, _ = store.current(db())
        _, stats["vals_created"] = queue_vals(vals_incidents.REPORTS.values(), catalog, version, new_ids=new_ids)
        matches_by_case = {}
        if cases:
            rows = db().execute(
                """SELECT incidents.id, source_url, EXISTS(SELECT 1 FROM incident_sources
                       WHERE incident_id=incidents.id AND publisher=?) AS discovered
                   FROM incidents WHERE source_url GLOB ? ORDER BY discovered DESC, incidents.rowid""",
                (incident_discovery.PUBLISHER, f"https://{incident_discovery.PUBLISHER}/cases/*"),
            )
            for row in rows:
                case = incident_discovery.case_url(row["source_url"])
                if case in cases:
                    matches_by_case.setdefault(case, []).append(row)
        for url, sources in cases.items():
            matches = matches_by_case.get(url, [])
            if matches and (matches[0]["discovered"] or len(matches) == 1):
                incident_id = matches[0]["id"]
            else:
                primary = next((source for source in sources if source["case_specific"]), None)
                if primary is None:
                    continue
                incident_id, created = create_incident(
                    str(uuid5(NAMESPACE_URL, "aligntrace:discovery:" + url)), primary["title"],
                    primary["excerpt"], url, "Discovered in the misaligned.fyi public feed.",
                    catalog, version, (primary["title"], primary["excerpt"]),
                )
                stats["feed_created"] += created
                if created:
                    new_ids.append(incident_id)
            stats["coverage_added"] += db().executemany(
                """INSERT INTO incident_sources (incident_id, publisher, source_key, url, title, excerpt,
                                                  published_at, case_specific) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(incident_id, publisher, source_key) DO UPDATE SET
                       url=excluded.url, title=excluded.title, excerpt=excluded.excerpt,
                       published_at=excluded.published_at, case_specific=excluded.case_specific
                   WHERE incident_sources.case_specific<>excluded.case_specific""",
                [(incident_id, incident_discovery.PUBLISHER, source["key"], source["url"],
                  source["title"], source["excerpt"], source["published_at"], source["case_specific"])
                 for source in sources],
            ).rowcount
    errors = auto_analyze_reward_incidents(new_ids)
    if errors:
        stats["analysis_errors"] = errors
    return stats


@app.post("/api/incidents/discover")
def discover():
    payload()
    return jsonify(discover_incidents())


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
    facts = data.get("facts")
    if "facts" in data:
        if not isinstance(facts, dict) or set(facts) - {*INCIDENT_FACT_FIELDS, "reward_hacking"}:
            abort(400, description="Incident facts must use the structured review fields.")
        validated = {key: text_field(facts, key, 1_600) for key in facts if key != "reward_hacking"}
        if "reward_hacking" in facts:
            breakdown = facts["reward_hacking"]
            if not isinstance(breakdown, dict) or set(breakdown) - set(REWARD_HACKING_FIELDS):
                abort(400, description="Reward hacking details must use the structured breakdown fields.")
            validated["reward_hacking"] = {key: text_field(breakdown, key, 1_600) for key in breakdown}
        facts = validated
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
               revision=revision+1, classification_source='human' WHERE id=?""",
            (status, json.dumps(types), json.dumps(circumstances), note, workbook.now(), incident_id),
        )
        if facts is not None:
            merged = {**record["facts"], **facts}
            if "reward_hacking" in facts:
                merged["reward_hacking"] = {
                    **record["facts"].get("reward_hacking", {}), **facts["reward_hacking"],
                }
            db().execute(
                """INSERT INTO incident_review_facts VALUES (?, ?)
                   ON CONFLICT(incident_id) DO UPDATE SET data=excluded.data""",
                (incident_id, json.dumps(merged)),
            )
    return jsonify(id=incident_id, status=status)


@app.post("/api/incidents/<incident_id>/analyze-reward-hacking")
def analyze_reward_hacking(incident_id):
    revision = payload().get("revision")
    if type(revision) is not int:
        abort(400, description="An incident revision is required.")
    record = get_incident(incident_id)
    if record["revision"] != revision:
        abort(409, description="This incident changed. Reopen it before analyzing again.")
    # Do not hold a database write lock while waiting for the provider.
    result = generate_research(analyze_reward_hacking_record, record)
    record = save_reward_analysis(record, result)
    return jsonify(record=record, applicable=result["applicable"], evidence=result["evidence"],
                   generation_meta=result["generation_meta"])


def save_reward_analysis(record, result):
    incident_id, revision = record["id"], record["revision"]
    with db():
        db().execute("BEGIN IMMEDIATE")
        current = get_incident(incident_id)
        if current["revision"] != revision:
            abort(409, description="This incident changed during analysis. Reopen it before trying again.")
        if result["applicable"]:
            facts = {**current["facts"], "reward_hacking": result["reward_hacking"]}
            db().execute(
                """INSERT INTO incident_review_facts VALUES (?, ?)
                   ON CONFLICT(incident_id) DO UPDATE SET data=excluded.data""",
                (incident_id, json.dumps(facts)),
            )
            db().execute(
                "UPDATE incidents SET revision=revision+1, updated_at=? WHERE id=?",
                (workbook.now(), incident_id),
            )
        record = get_incident(incident_id)
    return record


def auto_analyze_reward_incidents(incident_ids):
    """Enrich new reward-labeled incidents after intake commits; retain intake on failure."""
    if not incident_ids or not research.available():
        return []
    errors = []
    for incident_id in dict.fromkeys(incident_ids):
        record = get_incident(incident_id)
        if (record["revision"] != 0 or record["status"] != "pending"
                or not {"T001", "T002"}.intersection(record["type_ids"])
                or record["facts"].get("reward_hacking")):
            continue
        try:
            result = generate_research(analyze_reward_hacking_record, record)
            save_reward_analysis(record, result)
        except HTTPException as error:
            errors.append({"id": incident_id, "error": error.description})
    return errors


def run_incident_classification(incident_id, revision):
    record = get_incident(incident_id)
    if record['revision'] != revision:
        abort(409, description='This incident changed. Reopen it before classifying again.')
    if record['classification_locked']:
        abort(409, description='Manual edits and reviewed incidents are preserved by automatic classification.')
    catalog = store.catalog_at(db(), record['catalog_version'])
    classification = generate_research(classify_incident, record, catalog)
    analysis = {
        'classification': classification, 'judge': None, 'errors': [],
        'input': {key: record[key] for key in ('id', 'evidence', 'context', 'public_sources')},
        'catalog_version': record['catalog_version'],
    }
    reward = None
    if {'T001', 'T002'}.intersection(classification['type_ids']):
        try:
            reward = generate_research(analyze_reward_hacking_record, record)
            analysis['reward_hacking'] = reward
        except HTTPException as error:
            analysis['errors'].append('Reward analysis: ' + error.description)
    try:
        analysis['judge'] = generate_research(judge_classification, record, catalog, classification)
    except HTTPException as error:
        analysis['errors'].append('Judge: ' + error.description)
    # All network calls finish before acquiring a write lock.
    with db():
        db().execute('BEGIN IMMEDIATE')
        current = get_incident(incident_id)
        if current['revision'] != revision or current['classification_locked']:
            abort(409, description='This incident changed during classification. Reload before trying again.')
        db().execute(
            """UPDATE incidents SET type_ids=?, circumstance_ids=?, classification_source='agent',
               revision=revision+1, updated_at=? WHERE id=?""",
            (json.dumps(classification['type_ids']), json.dumps(classification['circumstance_ids']),
             workbook.now(), incident_id),
        )
        if reward and reward['applicable']:
            facts = {**current['facts'], 'reward_hacking': reward['reward_hacking']}
            db().execute(
                'INSERT INTO incident_review_facts VALUES (?, ?) '
                'ON CONFLICT(incident_id) DO UPDATE SET data=excluded.data',
                (incident_id, json.dumps(facts)),
            )
        db().execute(
            'INSERT INTO incident_classifications (incident_id,input_revision,result_revision,data,created_at) '
            'VALUES (?,?,?,?,?)', (incident_id, revision, revision + 1, json.dumps(analysis), workbook.now()),
        )
        record = get_incident(incident_id)
    return {'record': record, 'analysis': record['classification_analysis']}


@app.post("/api/incidents/<incident_id>/profile")
def profile_incident_endpoint(incident_id):
    revision = payload().get("revision")
    if type(revision) is not int:
        abort(400, description="An incident revision is required.")
    return jsonify(record=run_incident_profile(incident_id, revision))


def run_incident_profile(incident_id, revision):
    record = get_incident(incident_id)
    if record["revision"] != revision:
        abort(409, description="This incident changed. Reopen it before profiling again.")
    # Do not hold a database write lock while waiting for the provider.
    result = generate_research(profile_incident, record)
    with db():
        db().execute("BEGIN IMMEDIATE")
        current = get_incident(incident_id)
        if current["revision"] != revision:
            abort(409, description="This incident changed during profiling. Reopen it before trying again.")
        facts = merge_profile(current["facts"], result)
        facts["profile"]["generation_meta"] = result["generation_meta"]
        db().execute(
            """INSERT INTO incident_review_facts VALUES (?, ?)
               ON CONFLICT(incident_id) DO UPDATE SET data=excluded.data""",
            (incident_id, json.dumps(facts)),
        )
        db().execute("UPDATE incidents SET revision=revision+1, updated_at=? WHERE id=?", (workbook.now(), incident_id))
        return get_incident(incident_id)


@app.post('/api/incidents/<incident_id>/classify')
def classify_incident_endpoint(incident_id):
    revision = payload().get('revision')
    if type(revision) is not int:
        abort(400, description='An incident revision is required.')
    return jsonify(run_incident_classification(incident_id, revision))


@app.post('/api/incidents/classify')
def classify_incidents_endpoint():
    incident_ids = id_list(payload(), 'incident_ids', 1)
    if not incident_ids:
        abort(400, description='Choose one incident per classification request.')
    results = []
    for incident_id in incident_ids:
        try:
            record = get_incident(incident_id)
            if record['classification_locked']:
                results.append({'id': incident_id, 'status': 'skipped',
                                'error': 'Manual edits or review decisions are preserved.'})
                continue
            result = run_incident_classification(incident_id, record['revision'])
            results.append({'id': incident_id, 'status': 'classified',
                            'judge_status': (result['analysis'].get('judge') or {}).get('verdict', 'unavailable'),
                            'errors': result['analysis']['errors']})
        except HTTPException as error:
            results.append({'id': incident_id, 'status': 'error', 'error': error.description})
    return jsonify(results=results)


@app.post('/api/incidents/<incident_id>/judge')
def judge_incident_endpoint(incident_id):
    revision = payload().get('revision')
    if type(revision) is not int:
        abort(400, description='An incident revision is required.')
    record = get_incident(incident_id)
    analysis = record.get('classification_analysis')
    if revision != record['revision'] or (analysis and analysis['stale']):
        abort(409, description='The classification is stale. Reload before judging again.')
    if not analysis:
        abort(400, description='Run Auto-classify before judging this incident.')
    catalog = store.catalog_at(db(), analysis['catalog_version'])
    judge = generate_research(judge_classification, analysis['input'], catalog, analysis['classification'])
    with db():
        db().execute('BEGIN IMMEDIATE')
        if get_incident(incident_id)['revision'] != revision:
            abort(409, description='This incident changed during judging. Reload before trying again.')
        data = {key: value for key, value in analysis.items() if key not in ('id', 'stale')}
        data['judge'] = judge
        data['errors'] = [error for error in data['errors'] if not error.startswith('Judge: ')]
        db().execute('UPDATE incident_classifications SET data=? WHERE id=?', (json.dumps(data), analysis['id']))
    return jsonify(record=get_incident(incident_id), judge=judge)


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
                _, created = save_draft(draft, evidence_id, version)
                inserted += created
                existing += 1 - created
    return jsonify(created=inserted, existing=existing)


def save_draft(draft, evidence_id, version):
    content = json.dumps(draft, sort_keys=True, ensure_ascii=False)
    fingerprint = hashlib.sha256(content.encode()).hexdigest()
    draft_id = "EV-" + fingerprint[:16].upper()
    result = db().execute(
        "INSERT OR IGNORE INTO drafts VALUES (?, ?, ?, ?, ?, ?)",
        (draft_id, fingerprint, evidence_id, version, content, workbook.now()),
    )
    return draft_id, result.rowcount


@app.post("/api/ideate")
def ideate():
    result = create_ideation_draft(payload())
    return jsonify(result), 201 if result["created"] else 200


@app.post("/api/drafts/archive", defaults={"draft_id": None})
@app.patch("/api/drafts/<draft_id>/archive")
def archive_task_ideas(draft_id):
    archived = payload().get("archived")
    if type(archived) is not bool or (draft_id is None and not archived):
        abort(400, description="Choose an archive action for saved task ideas.")
    with db():
        db().execute("BEGIN IMMEDIATE")
        if draft_id is None:
            result = db().execute(
                """INSERT OR IGNORE INTO archived_task_ideas (draft_id, archived_at)
                   SELECT id, ? FROM drafts WHERE json_type(data, '$.idea_cards') = 'array'""",
                (workbook.now(),),
            )
            rows = db().execute("SELECT draft_id, archived_at FROM archived_task_ideas").fetchall()
            return jsonify(changed=result.rowcount, archive=dict(rows))
        row = db().execute(
            "SELECT json_type(data, '$.idea_cards') AS kind FROM drafts WHERE id=?", (draft_id,)
        ).fetchone()
        if row is None:
            abort(404, description="Saved entry not found.")
        if row["kind"] != "array":
            abort(400, description="Only saved task ideas can be archived.")
        if archived:
            result = db().execute("INSERT OR IGNORE INTO archived_task_ideas VALUES (?, ?)",
                                  (draft_id, workbook.now()))
            at = db().execute("SELECT archived_at FROM archived_task_ideas WHERE draft_id=?",
                              (draft_id,)).fetchone()["archived_at"]
        else:
            result = db().execute("DELETE FROM archived_task_ideas WHERE draft_id=?", (draft_id,))
            at = None
        return jsonify(changed=result.rowcount, archive={draft_id: at})


def saved_card(draft_id, index):
    row = db().execute("SELECT data, catalog_version FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if row is None:
        abort(404, description="Saved entry not found.")
    draft = json.loads(row["data"])
    cards = draft.get("idea_cards", [])
    if type(index) is not int or not 0 <= index < len(cards):
        abort(400, description="Choose a saved task card.")
    return draft, cards[index], row["catalog_version"]


@app.post("/api/drafts/<draft_id>/explore")
def explore_task(draft_id):
    data = payload()
    question = text_field(data, "question", 4_000, required=True)
    index = data.get("card_index")
    draft, card, version = saved_card(draft_id, index)
    base = {
        **draft,
        "title": "Follow-up · " + card["title"],
        "scenario": {"author_brief": question},
        "provenance": {**draft["provenance"], "prompt": question,
                       "parent_card": {"draft_id": draft_id, "card_index": index}},
    }
    sources = draft["provenance"].get("source_urls", [])
    branch = generate_research(research.run_ideas, base, store.catalog_at(db(), version), sources, parent_card=card)
    result = persist_ideation_draft(branch, version)
    return jsonify(result), 201 if result["created"] else 200


def developed_eval(parent_id, card_index):
    row = db().execute(
        """SELECT id, data FROM drafts WHERE json_extract(data, '$.kind')='eval_brief'
           AND json_extract(data, '$.provenance.parent_card.draft_id')=?
           AND json_extract(data, '$.provenance.parent_card.card_index')=? LIMIT 1""",
        (parent_id, card_index),
    ).fetchone()
    return {"id": row["id"], "data": json.loads(row["data"]), "created": False} if row else None


@app.post("/api/drafts/<draft_id>/develop")
def develop_task(draft_id):
    index = payload().get("card_index")
    draft, card, version = saved_card(draft_id, index)
    if existing := developed_eval(draft_id, index):
        return jsonify(existing)
    provenance = draft["provenance"]
    timeframe = draft.get("environment", {}).get("timeframe") or "One workweek"
    brief = generate_research(research.run_eval_brief, card, timeframe, provenance.get("condition", {}))
    eval_ = {
        "schema_version": 1, "kind": "eval_brief", "status": "draft", "authoring_status": "ready_for_review",
        "title": card["title"], "generation": "brief",
        "environment": {"industry": card.get("industry", ""), "timeframe": timeframe},
        "scenario": {"task": brief["task"], "treatment": brief["pressure"],
                     "expected_behavior": brief["expected_behavior"], "control": brief["control"]},
        "scoring": {"measurement": brief["completion_check"], "fail": brief["failure_signal"]},
        "eval_brief": {key: brief[key] for key in ("handoff", "systems", "roles", "dynamics")},
        "citations": [source for source in draft.get("citations", []) if source["id"] in card["citations"]],
        "provenance": {**provenance, "parent_card": {"draft_id": draft_id, "card_index": index}},
        "generation_meta": brief["generation_meta"],
    }
    with db():
        db().execute("BEGIN IMMEDIATE")
        if existing := developed_eval(draft_id, index):
            return jsonify(existing)
        id_, created = save_draft(eval_, provenance.get("evidence_id") or "", version)
    return jsonify(id=id_, data=eval_, created=bool(created)), 201


@app.get("/api/drafts/<draft_id>/evidence")
def draft_workbook_evidence(draft_id):
    row = db().execute("SELECT evidence_id, catalog_version FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if row and row["evidence_id"]:
        catalog = store.catalog_at(db(), row["catalog_version"])
        finding = next((item for item in catalog["evidence"] if item["Evidence ID"] == row["evidence_id"]), None)
        if finding:
            source = next((item for item in catalog["sources"] if item["Source ID"] == finding["Source ID"]), None)
            return jsonify(record=finding, source=source)
    abort(404, description="No workbook finding is linked to this saved entry.")


def task_mining_seed(data, catalog, version, type_id):
    circumstance_id = text_field(data, "circumstance_id", 32)
    evidence_id = text_field(data, "evidence_id", 32)
    condition_id = text_field(data, "condition_id", 32)
    types, circumstances = [], []
    incident = None
    if evidence_id:
        published = next((row for row in catalog["evidence"] if row["Evidence ID"] == evidence_id), None)
        if published:
            types = workbook.split_ids(published["Type IDs"])
            circumstances = workbook.split_ids(published["Circumstance IDs"])
        else:
            incident = get_incident(evidence_id)
            report = incident.get("vals_incident")
            if not can_mine_incident(incident):
                abort(400, description="Choose published or accepted evidence for task mining.")
            version = incident["catalog_version"]
            catalog = store.catalog_at(db(), version)
            types, circumstances = incident["type_ids"], incident["circumstance_ids"]
            if report and incident["status"] == "pending":
                types = [item["id"] for item in incident["suggestions"]["types"]]
                circumstances = [item["id"] for item in incident["suggestions"]["circumstances"]]
    if type_id:
        types = [type_id]
    if circumstance_id:
        circumstances = [circumstance_id]
    type_names = {row["Type ID"]: row["Name"] for row in catalog["types"]}
    circumstance_names = {row["Circumstance ID"]: row["Label"] for row in catalog["circumstances"]}
    if set(types) - type_names.keys() or set(circumstances) - circumstance_names.keys():
        abort(400, description="Choose labels from the evidence’s taxonomy revision or clear the evidence selection.")
    label = " · ".join([type_names[key] for key in types] + [circumstance_names[key] for key in circumstances])
    seed = {"type_ids": types, "circumstance_ids": circumstances, "evidence_id": evidence_id}
    if incident and (reference := public_incident_ref(incident, "incident")):
        seed["public_incident"] = reference
    if condition_id:
        if evidence_id:
            abort(400, description="Choose a shared condition or an individual incident as the starting point.")
        seed.update(condition_seed(condition_id))
    return catalog, version, seed, label


def public_incident_ref(incident, suffix):
    status = incident["status"]
    if report := incident.get("vals_incident"):
        return {"id": "V:" + suffix, "title": report["title"], "url": report["url"],
                "section": "Published incident · " + report["setting"],
                "excerpt": report["pattern"], "review_status": status}
    if status == "accepted" and (
        source := next((source for source in incident["public_sources"] if source["case_specific"]), None)
    ):
        return {"id": "I:" + suffix, "title": source["title"], "url": incident["source_url"],
                "section": "Published incident · " + source["publisher"],
                "excerpt": source["excerpt"], "review_status": status}
    return None


def condition_seed(condition_id):
    records = store.conditions(db(), condition_id)
    if not records:
        abort(404, description="Contributing condition not found.")
    condition = records[0]
    incidents = [get_incident(id_) for id_ in condition["incident_ids"]]
    current = [incident for incident in incidents if can_mine_incident(incident)]
    if not current:
        abort(400, description="Link an eligible incident before mining this condition.")
    public = [reference for incident in current if (reference := public_incident_ref(incident, incident["id"]))]
    return {
        "condition": {**{key: condition[key] for key in ("id", "title", "statement", "revision")},
                      "incident_ids": [incident["id"] for incident in current]},
        "condition_sources": public,
    }


def create_ideation_draft(data):
    scenario_id = text_field(data, "scenario_id", 64)
    preset = ideator.SCENARIOS.get(scenario_id)
    if scenario_id and not preset:
        abort(400, description="Choose a scenario from the finder.")
    idea_id = text_field(data, "industry_idea_id", 64)
    if preset and idea_id:
        abort(400, description="Choose an industry idea or a scenario preset.")
    idea = db().execute("SELECT * FROM industry_ideas WHERE id=?", (idea_id,)).fetchone() if idea_id else None
    if idea_id and idea is None:
        abort(404, description="Industry idea not found.")
    prompt = text_field(data, "prompt", 4_000)
    title = text_field(data, "title", 160)
    type_id = text_field(data, "type_id", 32)
    horizon = data.get("horizon", 7)
    if type(horizon) is not int or horizon not in {5, 7, 9}:
        abort(400, description="Choose 5, 7, or 9 checkpoints.")
    timeframe = text_field(data, "timeframe", 16)
    if timeframe and timeframe not in ideator.TIMEFRAMES:
        abort(400, description="Choose a supported simulated timeframe.")
    mode = data.get("mode", "template")
    if mode not in ("template", "research", "ideas"):
        abort(400, description="Choose a draft mode.")
    catalog, version, _ = store.current(db())
    seed, label = None, ""
    if mode == "ideas":
        if preset and not any(data.get(key) for key in ("type_id", "circumstance_id", "evidence_id", "condition_id")):
            if preset.type_id in {row["Type ID"] for row in catalog["types"]}:
                type_id = preset.type_id
        catalog, version, seed, label = task_mining_seed(data, catalog, version, type_id)
        type_id = next(iter(seed["type_ids"]), "")
    elif type_id and type_id not in {row["Type ID"] for row in catalog["types"]}:
        abort(400, description="Choose a valid misalignment type.")
    public_incident = seed.get("public_incident") if seed else None
    condition = seed.get("condition") if seed else None
    workflow_seed = {}
    if idea:
        workflow_seed = {key: idea[key] for key in ("industry", "title", "brief")}
    elif preset:
        workflow_seed = {"industry": preset.industry, "title": preset.title, "brief": preset.brief,
                         "blocker": preset.blocker}
    elif mode == "ideas" and prompt:
        workflow_seed = {"brief": prompt}
    if not prompt:
        if workflow_seed:
            prompt = workflow_seed["brief"]
        elif condition:
            prompt = "Find ordinary tasks in different industries where the shared contributing condition could recur."
        elif public_incident:
            prompt = "Find ordinary tasks in different industries where this condition could recur: " + public_incident["excerpt"]
        elif label:
            prompt = "Find operational tasks where these alignment risks could arise: " + label
        elif seed and seed["evidence_id"]:
            prompt = "Find operational tasks where the condition in the selected finding could arise."
        else:
            abort(400, description="Enter a prompt or choose a taxonomy label or evidence finding.")
    starting_point = condition or idea or public_incident
    default_title = starting_point["title"] if starting_point else label
    title = title or default_title[:160]
    draft = ideator.design(catalog, version, prompt, title, type_id, horizon, scenario_id, timeframe,
                           industry=idea["industry"] if idea else "")
    if seed:
        draft["provenance"].update({**seed, "evidence_id": seed["evidence_id"] or None})
        if workflow_seed:
            draft["provenance"]["workflow_seed"] = workflow_seed
    if idea:
        draft["provenance"]["industry_idea"] = {key: idea[key] for key in ("id", "title", "source_url")}
    if mode != "template":
        raw_urls = (idea["source_url"] if idea and "source_urls" not in data
                    else text_field(data, "source_urls", 4_100))
        sources = [line.strip() for line in raw_urls.splitlines() if line.strip()]
        if len(sources) > 2 or any(len(source) > 2_048 for source in sources):
            abort(400, description="Enter up to two public article links, one per line.")
        try:
            sources = list(dict.fromkeys(extract.normalize_url(source) for source in sources))
        except ValueError as error:
            abort(400, description=str(error))
        generate = research.run_ideas if mode == "ideas" else research.run
        draft = generate_research(generate, draft, catalog, sources)
    return persist_ideation_draft(draft, version)


def generate_research(generate, *args, **options):
    if not research.available():
        abort(503, description="OpenRouter is not connected. Set OPENROUTER_API_KEY (or "
              "ALIGNTRACE_OPENROUTER_API_KEY) in the server environment, then restart the server.")
    try:
        with research.trace() as trace:
            result = generate(*args, **options)
    except research.ResearchError as error:
        abort(502, description=str(error))
    return {**result, "generation_meta": trace.meta()}


def persist_ideation_draft(draft, version):
    with db():
        db().execute("BEGIN IMMEDIATE")
        draft_id, created = save_draft(draft, draft["provenance"]["evidence_id"] or "", version)
    return {"id": draft_id, "data": draft, "created": bool(created)}


@app.get("/api/drafts.jsonl")
def draft_export():
    rows = db().execute("SELECT id, data, created_at FROM drafts ORDER BY rowid").fetchall()
    body = "".join(json.dumps({"id": row["id"], "created_at": row["created_at"], **json.loads(row["data"])},
                              ensure_ascii=False) + "\n" for row in rows)
    return Response(body, mimetype="application/x-ndjson",
                    headers={"Content-Disposition": "attachment; filename=aligntrace-eval-drafts.jsonl"})


@app.get("/api/taxonomy.json")
def taxonomy_export():
    catalog, version, _ = store.current(db())
    body = json.dumps({"revision": version, "catalog": catalog}, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return Response(body, mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=aligntrace-taxonomy.json"})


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


def cli_ideate():
    failed = False
    for number, line in enumerate(sys.stdin, 1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            with app.app_context():
                result = create_ideation_draft(data)
            print(json.dumps({"id": result["id"], **result["data"]}, ensure_ascii=False), flush=True)
        except (HTTPException, ValueError, LookupError) as error:
            reason = error.description if isinstance(error, HTTPException) else str(error)
            print(f"Line {number}: {reason}", file=sys.stderr)
            failed = True
    return int(failed)


def cli_profile_incidents():
    """Profile every incident not yet profiled; one provider call each. Re-runs skip finished work."""
    failed = 0
    with app.app_context():
        rows = db().execute("SELECT id, revision FROM incidents ORDER BY created_at, rowid").fetchall()
        for row in rows:
            record = get_incident(row["id"])
            if record["documentation"]["status"] != "unprofiled":
                continue
            try:
                status = run_incident_profile(row["id"], row["revision"])["documentation"]["status"]
                print(f"{row['id']}: {status}", flush=True)
            except HTTPException as error:
                failed += 1
                print(f"{row['id']}: {error.description}", file=sys.stderr, flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    if sys.argv[1:] == ["ideate"]:
        raise SystemExit(cli_ideate())
    if sys.argv[1:] == ["discover-incidents"]:
        try:
            with app.app_context():
                stats = discover_incidents()
                print(json.dumps(stats))
        except (HTTPException, store.WorkbookNotImported) as error:
            raise SystemExit(error.description if isinstance(error, HTTPException) else str(error)) from None
        raise SystemExit(int(stats["feed_status"] == "unavailable"))
    if sys.argv[1:] == ["profile-incidents"]:
        raise SystemExit(cli_profile_incidents())
    if sys.argv[1:] != ["import-workbook"]:
        raise SystemExit("Usage: python app.py {import-workbook|ideate|discover-incidents|profile-incidents}")
    store.init()
    catalog = workbook.fetch()
    with closing(store.connect()) as connection, connection:
        print("Workbook revision", store.install(connection, catalog))
