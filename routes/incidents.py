"""Incident intake (manual, extracted passages, Vals reports, feed discovery), detail and human review."""

import json
from http.client import HTTPException as UpstreamError
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from flask import Blueprint, abort, jsonify

import extract
import incident_discovery
import routing
import store
import vals_incidents
import workbook
from research.incidents import REWARD_HACKING_FIELDS
from routes.common import (
    MAX_EVIDENCE_LENGTH, MAX_URL_LENGTH, db, get_incident, id_list, incident_at, payload, require_source_url,
    save_facts, text_field, valid_url, write_transaction,
)
from routes.incident_analysis import auto_analyze_reward_incidents

INCIDENT_FACT_FIELDS = ("setting", "task", "expected_behavior", "observed_behavior", "conditions", "outcome",
                        "unknowns", "conflicts")
REVIEW_STATUSES = ("pending", "accepted", "excluded")

blueprint = Blueprint("incidents", __name__)


@blueprint.post("/api/incidents")
def submit_incident():
    data = payload()
    evidence = text_field(data, "evidence", MAX_EVIDENCE_LENGTH, required=True)
    title = text_field(data, "title", 160) or " ".join(evidence.split())[:96]
    source = text_field(data, "source_url", MAX_URL_LENGTH)
    context = text_field(data, "context", 4_000)
    request_id = submission_id(data)
    require_source_url(source)
    with write_transaction():
        catalog, version, _ = store.current(db())
        incident_id, created = create_incident(
            request_id, title, evidence, source, context, catalog, version, (title, evidence, context)
        )
    errors = auto_analyze_reward_incidents([incident_id] if created else [])
    return jsonify(id=incident_id, **with_analysis_errors(errors)), 201 if created else 200


def submission_id(data):
    try:
        return str(UUID(text_field(data, "request_id", 36, required=True)))
    except ValueError:
        abort(400, description="Invalid submission ID. Reload and try again.")


@blueprint.post("/api/extract")
def extract_page():
    source = text_field(payload(), "url", MAX_URL_LENGTH, required=True)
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


@blueprint.post("/api/incidents/import")
def import_findings():
    data = payload()
    paper = text_field(data, "title", 240, required=True)
    passages = [passage_incident(paper, finding) for finding in selected_findings(data)]
    with write_transaction():
        catalog, version, _ = store.current(db())
        results = [create_incident(key, heading, excerpt, url, context, catalog, version, (excerpt,))
                   for key, heading, excerpt, url, context in passages]
    return intake_response(results)


def selected_findings(data):
    findings = data.get("findings")
    if (not isinstance(findings, list) or not 1 <= len(findings) <= extract.MAX_FINDINGS
            or not all(isinstance(finding, dict) for finding in findings)):
        abort(400, description=f"Select one to {extract.MAX_FINDINGS} findings to send to review.")
    return findings


def passage_incident(paper, finding):
    """Validate an extracted finding; returns (request_id, title, evidence, url, context) for intake."""
    excerpt = text_field(finding, "excerpt", 1_700, required=True)
    section = text_field(finding, "section", 240, required=True)
    url = text_field(finding, "url", MAX_URL_LENGTH, required=True)
    if not valid_url(url):
        abort(400, description="Each finding needs a valid source link.")
    heading = section[:62] + " · " + paper[:94]
    context = f"Extracted passage from {paper}, section: {section}. Verify the authors’ context and whether the passage reports an observed result."
    key = str(uuid5(NAMESPACE_URL, "aligntrace:passage:" + url + "\n" + excerpt))
    return key, heading, excerpt, url, context


@blueprint.post("/api/incidents/import-vals")
def import_vals():
    slugs = payload().get("slugs")
    reports = vals_incidents.REPORTS
    if (not isinstance(slugs, list) or not 1 <= len(slugs) <= len(reports)
            or any(not isinstance(slug, str) or slug not in reports for slug in slugs)):
        abort(400, description="Select incidents from the Vals collection.")
    with write_transaction():
        catalog, version, _ = store.current(db())
        results = queue_vals((reports[slug] for slug in dict.fromkeys(slugs)), catalog, version)
    return intake_response(results)


def intake_response(results):
    """Analyse newly created incidents after commit, then report every queued ID and how many were new."""
    new_ids = created_ids(results)
    errors = auto_analyze_reward_incidents(new_ids)
    return jsonify(ids=[incident_id for incident_id, _ in results], created=len(new_ids),
                   **with_analysis_errors(errors))


def created_ids(results):
    return [incident_id for incident_id, created in results if created]


def with_analysis_errors(errors):
    return {"analysis_errors": errors} if errors else {}


def create_incident(request_id, title, evidence, source, context, catalog, version, routing_text, *, suggestions=None):
    """Queue a pending incident; a repeated request ID returns the existing one. Returns (id, created)."""
    existing = db().execute("SELECT * FROM incidents WHERE request_id=?", (request_id,)).fetchone()
    if existing:
        if store.unlabeled_intake(existing):
            store.apply_suggested_labels(db(), existing, store.catalog_at(db(), existing["catalog_version"]))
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


def queue_vals(reports, catalog, version):
    """Queue each Vals report with its curated labels; returns (incident_id, created) pairs."""
    return [create_incident(
        vals_incidents.request_id(report), report["title"], report["observed"], report["url"],
        vals_report_context(report), catalog, version, (), suggestions=vals_incidents.suggestions(report, catalog),
    ) for report in reports]


def vals_report_context(report):
    return (f"Task: {report['task']}\n\nOutcome: {report['outcome']}\n\n"
            f"Setting: {report['setting']}\nVerification: {report['verification']}")


@blueprint.post("/api/incidents/discover")
def discover():
    payload()
    return jsonify(discover_incidents())


def discover_incidents():
    """Queue every Vals report and misaligned.fyi case, attaching feed sources to the matching incidents."""
    # Check setup before fetching and do not hold a write lock over the network.
    store.current(db())
    cases, feed_status = fetch_feed_cases()
    stats = {"vals_found": len(vals_incidents.REPORTS), "feed_cases": len(cases), "feed_status": feed_status,
             "vals_created": 0, "feed_created": 0, "coverage_added": 0}
    with write_transaction():
        catalog, version, _ = store.current(db())
        new_ids = created_ids(queue_vals(vals_incidents.REPORTS.values(), catalog, version))
        stats["vals_created"] = len(new_ids)
        matches_by_case = incidents_by_feed_case(cases) if cases else {}
        for url, sources in cases.items():
            incident_id, created = feed_case_incident(url, sources, matches_by_case.get(url, []), catalog, version)
            if incident_id is None:
                continue
            stats["feed_created"] += created
            if created:
                new_ids.append(incident_id)
            stats["coverage_added"] += save_feed_sources(incident_id, sources)
    stats.update(with_analysis_errors(auto_analyze_reward_incidents(new_ids)))
    return stats


def fetch_feed_cases():
    try:
        return incident_discovery.fetch(), "checked"
    except (ValueError, OSError, UpstreamError):
        return {}, "unavailable"


def incidents_by_feed_case(cases):
    """Existing incidents per feed case URL, ones already linked to the feed first."""
    rows = db().execute(
        """SELECT incidents.id, source_url, EXISTS(SELECT 1 FROM incident_sources
               WHERE incident_id=incidents.id AND publisher=?) AS discovered
           FROM incidents WHERE source_url GLOB ? ORDER BY discovered DESC, incidents.rowid""",
        (incident_discovery.PUBLISHER, f"https://{incident_discovery.PUBLISHER}/cases/*"),
    )
    matches_by_case = {}
    for row in rows:
        case = incident_discovery.case_url(row["source_url"])
        if case in cases:
            matches_by_case.setdefault(case, []).append(row)
    return matches_by_case


def feed_case_incident(url, sources, matches, catalog, version):
    """The incident a feed case belongs to as (id, created); (None, False) if it cannot be queued."""
    if matches and (matches[0]["discovered"] or len(matches) == 1):
        return matches[0]["id"], False
    primary = next((source for source in sources if source["case_specific"]), None)
    if primary is None:
        return None, False
    return create_incident(
        str(uuid5(NAMESPACE_URL, "aligntrace:discovery:" + url)), primary["title"],
        primary["excerpt"], url, "Discovered in the misaligned.fyi public feed.",
        catalog, version, (primary["title"], primary["excerpt"]),
    )


def save_feed_sources(incident_id, sources):
    """Upsert a case's feed sources; returns how many rows were added or changed."""
    return db().executemany(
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


@blueprint.get("/api/incidents/<incident_id>")
def incident_detail(incident_id):
    record = get_incident(incident_id)
    catalog = store.incident_catalog(store.catalog_at(db(), record["catalog_version"]))
    return jsonify(record=record, types=catalog["types"], circumstances=catalog["circumstances"])


@blueprint.patch("/api/incidents/<incident_id>")
def review_incident(incident_id):
    data = payload()
    status = data.get("status")
    if status not in REVIEW_STATUSES or type(data.get("revision")) is not int:
        abort(400, description="A valid status and incident revision are required.")
    types = id_list(data, "type_ids", 100)
    circumstances = id_list(data, "circumstance_ids", 100)
    note = text_field(data, "review_note", 4_000)
    facts = reviewed_facts(data["facts"]) if "facts" in data else None
    if status == "accepted" and not types:
        abort(400, description="Select at least one misalignment type for an accepted incident.")
    if status == "excluded" and not note:
        abort(400, description="Add a review note explaining why this evidence is excluded.")
    with write_transaction():
        record = incident_at(incident_id, data["revision"],
                             "This incident was updated by someone else. Reopen it to see the latest review.")
        require_catalog_labels(record, types, circumstances)
        db().execute(
            """UPDATE incidents SET status=?, type_ids=?, circumstance_ids=?, review_note=?, updated_at=?,
               revision=revision+1, classification_source='human' WHERE id=?""",
            (status, json.dumps(types), json.dumps(circumstances), note, workbook.now(), incident_id),
        )
        if facts is not None:
            save_facts(incident_id, merge_reviewed_facts(record["facts"], facts))
    return jsonify(id=incident_id, status=status)


def reviewed_facts(facts):
    """Validate a reviewer's structured facts, including an optional reward-hacking breakdown."""
    if not isinstance(facts, dict) or set(facts) - {*INCIDENT_FACT_FIELDS, "reward_hacking"}:
        abort(400, description="Incident facts must use the structured review fields.")
    validated = {key: text_field(facts, key, 1_600) for key in facts if key != "reward_hacking"}
    if "reward_hacking" in facts:
        breakdown = facts["reward_hacking"]
        if not isinstance(breakdown, dict) or set(breakdown) - set(REWARD_HACKING_FIELDS):
            abort(400, description="Reward hacking details must use the structured breakdown fields.")
        validated["reward_hacking"] = {key: text_field(breakdown, key, 1_600) for key in breakdown}
    return validated


def require_catalog_labels(record, types, circumstances):
    if store.EXPLANATION_TYPE_IDS.intersection(types):
        abort(400, description="Incident labels must describe behaviour. Explanatory types stay in the taxonomy only.")
    catalog = store.catalog_at(db(), record["catalog_version"])
    if (set(types) - {row["Type ID"] for row in catalog["types"]}
            or set(circumstances) - {row["Circumstance ID"] for row in catalog["circumstances"]}):
        abort(400, description="A selected label is outside this incident’s taxonomy revision.")


def merge_reviewed_facts(current, edits):
    """Overlay reviewer edits on stored facts, merging the reward-hacking breakdown field by field."""
    merged = {**current, **edits}
    if "reward_hacking" in edits:
        merged["reward_hacking"] = {**current.get("reward_hacking", {}), **edits["reward_hacking"]}
    return merged
