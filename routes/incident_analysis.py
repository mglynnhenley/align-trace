"""Model-assisted incident analysis: reward-hacking breakdowns, classification, judging and profiling.

Every provider call finishes before a write transaction starts, and each save re-checks the
incident revision so concurrent human edits are never overwritten.
"""

import json

from flask import Blueprint, abort, jsonify
from werkzeug.exceptions import HTTPException

import research
import store
import workbook
from research.classification import classify_incident
from research.classification_judge import judge_classification
from research.incidents import analyze_reward_hacking as analyze_reward_hacking_record
from research.profile import merge_profile, profile_incident
from routes.common import (
    bump_revision, db, generate_research, get_incident, id_list, incident_at, payload, requested_revision,
    save_facts, write_transaction,
)

REWARD_TYPE_IDS = {"T001", "T002"}

blueprint = Blueprint("incident_analysis", __name__)


@blueprint.post("/api/incidents/<incident_id>/analyze-reward-hacking")
def analyze_reward_hacking(incident_id):
    record = incident_at(incident_id, requested_revision(),
                         "This incident changed. Reopen it before analyzing again.")
    result = generate_research(analyze_reward_hacking_record, record)
    record = save_reward_analysis(record, result)
    return jsonify(record=record, applicable=result["applicable"], evidence=result["evidence"],
                   generation_meta=result["generation_meta"])


def save_reward_analysis(record, result):
    incident_id, revision = record["id"], record["revision"]
    with write_transaction():
        current = incident_at(incident_id, revision,
                              "This incident changed during analysis. Reopen it before trying again.")
        if result["applicable"]:
            save_facts(incident_id, {**current["facts"], "reward_hacking": result["reward_hacking"]})
            bump_revision(incident_id)
        return get_incident(incident_id)


def auto_analyze_reward_incidents(incident_ids):
    """Enrich new reward-labeled incidents after intake commits; retain intake on failure."""
    if not incident_ids or not research.available():
        return []
    errors = []
    for incident_id in dict.fromkeys(incident_ids):
        record = get_incident(incident_id)
        if not needs_reward_analysis(record):
            continue
        try:
            save_reward_analysis(record, generate_research(analyze_reward_hacking_record, record))
        except HTTPException as error:
            errors.append({"id": incident_id, "error": error.description})
    return errors


def needs_reward_analysis(record):
    """Untouched pending intake labelled as reward hacking that has no breakdown yet."""
    return (record["revision"] == 0 and record["status"] == "pending"
            and bool(REWARD_TYPE_IDS.intersection(record["type_ids"]))
            and not record["facts"].get("reward_hacking"))


@blueprint.post("/api/incidents/<incident_id>/classify")
def classify_incident_endpoint(incident_id):
    return jsonify(run_incident_classification(incident_id, requested_revision()))


@blueprint.post("/api/incidents/classify")
def classify_incidents_endpoint():
    incident_ids = id_list(payload(), "incident_ids", 1)
    if not incident_ids:
        abort(400, description="Choose one incident per classification request.")
    return jsonify(results=[batch_classification_result(incident_id) for incident_id in incident_ids])


def batch_classification_result(incident_id):
    try:
        record = get_incident(incident_id)
        if record["classification_locked"]:
            return {"id": incident_id, "status": "skipped",
                    "error": "Manual edits or review decisions are preserved."}
        analysis = run_incident_classification(incident_id, record["revision"])["analysis"]
        return {"id": incident_id, "status": "classified",
                "judge_status": (analysis.get("judge") or {}).get("verdict", "unavailable"),
                "errors": analysis["errors"]}
    except HTTPException as error:
        return {"id": incident_id, "status": "error", "error": error.description}


def run_incident_classification(incident_id, revision):
    record = incident_at(incident_id, revision, "This incident changed. Reopen it before classifying again.")
    if record["classification_locked"]:
        abort(409, description="Manual edits and reviewed incidents are preserved by automatic classification.")
    catalog = store.incident_catalog(store.catalog_at(db(), record["catalog_version"]))
    analysis = classification_analysis(record, catalog)
    record = save_classification(incident_id, revision, analysis)
    return {"record": record, "analysis": record["classification_analysis"]}


def classification_analysis(record, catalog):
    """Classify, then add a reward-hacking breakdown if relevant and a judge verdict; later steps may fail softly."""
    classification = generate_research(classify_incident, record, catalog)
    analysis = {
        "classification": classification, "judge": None, "errors": [],
        "input": {key: record[key] for key in ("id", "evidence", "context", "public_sources")},
        "catalog_version": record["catalog_version"],
    }
    if REWARD_TYPE_IDS.intersection(classification["type_ids"]):
        try:
            analysis["reward_hacking"] = generate_research(analyze_reward_hacking_record, record)
        except HTTPException as error:
            analysis["errors"].append("Reward analysis: " + error.description)
    try:
        analysis["judge"] = generate_research(judge_classification, record, catalog, classification)
    except HTTPException as error:
        analysis["errors"].append("Judge: " + error.description)
    return analysis


def save_classification(incident_id, revision, analysis):
    classification, reward = analysis["classification"], analysis.get("reward_hacking")
    with write_transaction():
        current = get_incident(incident_id)
        if current["revision"] != revision or current["classification_locked"]:
            abort(409, description="This incident changed during classification. Reload before trying again.")
        db().execute(
            """UPDATE incidents SET type_ids=?, circumstance_ids=?, classification_source='agent',
               revision=revision+1, updated_at=? WHERE id=?""",
            (json.dumps(classification["type_ids"]), json.dumps(classification["circumstance_ids"]),
             workbook.now(), incident_id),
        )
        if reward and reward["applicable"]:
            save_facts(incident_id, {**current["facts"], "reward_hacking": reward["reward_hacking"]})
        db().execute(
            "INSERT INTO incident_classifications (incident_id,input_revision,result_revision,data,created_at) "
            "VALUES (?,?,?,?,?)", (incident_id, revision, revision + 1, json.dumps(analysis), workbook.now()),
        )
        return get_incident(incident_id)


@blueprint.post("/api/incidents/<incident_id>/judge")
def judge_incident_endpoint(incident_id):
    revision = requested_revision()
    analysis = current_classification(incident_id, revision)
    catalog = store.incident_catalog(store.catalog_at(db(), analysis["catalog_version"]))
    judge = generate_research(judge_classification, analysis["input"], catalog, analysis["classification"])
    save_judgement(incident_id, revision, analysis, judge)
    return jsonify(record=get_incident(incident_id), judge=judge)


def current_classification(incident_id, revision):
    """The latest classification, provided it still matches the incident revision the caller saw."""
    record = get_incident(incident_id)
    analysis = record.get("classification_analysis")
    if revision != record["revision"] or (analysis and analysis["stale"]):
        abort(409, description="The classification is stale. Reload before judging again.")
    if not analysis:
        abort(400, description="Run Auto-classify before judging this incident.")
    return analysis


def save_judgement(incident_id, revision, analysis, judge):
    """Replace the judge verdict on a stored classification and drop earlier judge errors."""
    with write_transaction():
        incident_at(incident_id, revision, "This incident changed during judging. Reload before trying again.")
        data = {key: value for key, value in analysis.items() if key not in ("id", "stale")}
        data["judge"] = judge
        data["errors"] = [error for error in data["errors"] if not error.startswith("Judge: ")]
        db().execute("UPDATE incident_classifications SET data=? WHERE id=?", (json.dumps(data), analysis["id"]))


@blueprint.post("/api/incidents/<incident_id>/profile")
def profile_incident_endpoint(incident_id):
    return jsonify(record=run_incident_profile(incident_id, requested_revision()))


def run_incident_profile(incident_id, revision):
    record = incident_at(incident_id, revision, "This incident changed. Reopen it before profiling again.")
    result = generate_research(profile_incident, record)
    with write_transaction():
        current = incident_at(incident_id, revision,
                              "This incident changed during profiling. Reopen it before trying again.")
        facts = merge_profile(current["facts"], result)
        facts["profile"]["generation_meta"] = result["generation_meta"]
        save_facts(incident_id, facts)
        bump_revision(incident_id)
        return get_incident(incident_id)
