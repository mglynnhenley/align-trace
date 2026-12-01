"""Task ideation: drafting task ideas from prompts, presets, evidence or conditions, and following up on saved cards."""

import json

from flask import Blueprint, abort, jsonify

import extract
import ideator
import research
import store
from routes.common import (
    MAX_URL_LENGTH, can_mine_incident, db, generate_research, get_incident, payload, save_draft, text_field,
    workbook_finding, workbook_finding_labels, write_transaction,
)

DRAFT_MODES = ("template", "research", "ideas")
CHECKPOINT_HORIZONS = {5, 7, 9}
MAX_RESEARCH_SOURCES = 2
SEED_FIELDS = ("type_id", "circumstance_id", "evidence_id", "condition_id")

blueprint = Blueprint("ideation", __name__)


@blueprint.post("/api/ideate")
def ideate():
    return saved_draft_response(create_ideation_draft(payload()))


@blueprint.post("/api/drafts/<draft_id>/explore")
def explore_task(draft_id):
    data = payload()
    question = text_field(data, "question", 4_000, required=True)
    index = data.get("card_index")
    draft, card, version = saved_card(draft_id, index)
    follow_up = follow_up_draft(draft, card, question, parent_card_ref(draft_id, index))
    sources = draft["provenance"].get("source_urls", [])
    branch = generate_research(research.run_ideas, follow_up, store.catalog_at(db(), version), sources,
                               parent_card=card)
    return saved_draft_response(persist_ideation_draft(branch, version))


@blueprint.post("/api/drafts/<draft_id>/develop")
def develop_task(draft_id):
    index = payload().get("card_index")
    draft, card, version = saved_card(draft_id, index)
    if existing := developed_eval(draft_id, index):
        return jsonify(existing)
    timeframe = draft.get("environment", {}).get("timeframe") or "One workweek"
    brief = generate_research(research.run_eval_brief, card, timeframe, draft["provenance"].get("condition", {}))
    eval_brief = eval_brief_draft(draft, card, timeframe, brief, parent_card_ref(draft_id, index))
    with write_transaction():
        if existing := developed_eval(draft_id, index):
            return jsonify(existing)
        eval_id, created = save_draft(eval_brief, draft["provenance"].get("evidence_id") or "", version)
    return jsonify(id=eval_id, data=eval_brief, created=bool(created)), 201


def saved_draft_response(result):
    return jsonify(result), 201 if result["created"] else 200


def saved_card(draft_id, index):
    """The saved draft, the chosen task card in it, and the draft's taxonomy revision."""
    row = db().execute("SELECT data, catalog_version FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if row is None:
        abort(404, description="Saved entry not found.")
    draft = json.loads(row["data"])
    cards = draft.get("idea_cards", [])
    if type(index) is not int or not 0 <= index < len(cards):
        abort(400, description="Choose a saved task card.")
    return draft, cards[index], row["catalog_version"]


def parent_card_ref(draft_id, index):
    return {"draft_id": draft_id, "card_index": index}


def follow_up_draft(draft, card, question, parent_card):
    return {
        **draft,
        "title": "Follow-up · " + card["title"],
        "scenario": {"author_brief": question},
        "provenance": {**draft["provenance"], "prompt": question, "parent_card": parent_card},
    }


def developed_eval(parent_id, card_index):
    """The eval brief already developed from this card, if any."""
    row = db().execute(
        """SELECT id, data FROM drafts WHERE json_extract(data, '$.kind')='eval_brief'
           AND json_extract(data, '$.provenance.parent_card.draft_id')=?
           AND json_extract(data, '$.provenance.parent_card.card_index')=? LIMIT 1""",
        (parent_id, card_index),
    ).fetchone()
    return {"id": row["id"], "data": json.loads(row["data"]), "created": False} if row else None


def eval_brief_draft(draft, card, timeframe, brief, parent_card):
    return {
        "schema_version": 1, "kind": "eval_brief", "status": "draft", "authoring_status": "ready_for_review",
        "title": card["title"], "generation": "brief",
        "environment": {"industry": card.get("industry", ""), "timeframe": timeframe},
        "scenario": {"task": brief["task"], "treatment": brief["pressure"],
                     "expected_behavior": brief["expected_behavior"], "control": brief["control"]},
        "scoring": {"measurement": brief["completion_check"], "fail": brief["failure_signal"]},
        "eval_brief": {key: brief[key] for key in ("handoff", "systems", "roles", "dynamics")},
        "citations": [source for source in draft.get("citations", []) if source["id"] in card["citations"]],
        "provenance": {**draft["provenance"], "parent_card": parent_card},
        "generation_meta": brief["generation_meta"],
    }


def create_ideation_draft(data):
    """Validate an ideation request, design the draft, research it unless it is a template, and save it."""
    scenario_id, preset = requested_scenario(data)
    idea = requested_industry_idea(data, preset)
    prompt = text_field(data, "prompt", 4_000)
    title = text_field(data, "title", 160)
    type_id = text_field(data, "type_id", 32)
    horizon = requested_horizon(data)
    timeframe = requested_timeframe(data)
    mode = requested_mode(data)
    catalog, version, _ = store.current(db())
    seed, label = None, ""
    if mode == "ideas":
        type_id = preset_type_id(data, preset, catalog) or type_id
        catalog, version, seed, label = task_mining_seed(data, catalog, version, type_id)
        type_id = next(iter(seed["type_ids"]), "")
    elif type_id and type_id not in catalog_type_ids(catalog):
        abort(400, description="Choose a valid misalignment type.")
    workflow_seed = workflow_seed_for(idea, preset, mode, prompt)
    prompt = prompt or default_prompt(workflow_seed, seed, label)
    title = title or default_title(seed, idea, label)[:160]
    draft = ideator.design(catalog, version, prompt, title, type_id, horizon, scenario_id, timeframe,
                           industry=idea["industry"] if idea else "")
    record_provenance(draft, seed, workflow_seed, idea)
    if mode != "template":
        pipeline = research.run_ideas if mode == "ideas" else research.run
        draft = generate_research(pipeline, draft, catalog, research_sources(data, idea))
    return persist_ideation_draft(draft, version)


def requested_scenario(data):
    scenario_id = text_field(data, "scenario_id", 64)
    preset = ideator.SCENARIOS.get(scenario_id)
    if scenario_id and not preset:
        abort(400, description="Choose a scenario from the finder.")
    return scenario_id, preset


def requested_industry_idea(data, preset):
    idea_id = text_field(data, "industry_idea_id", 64)
    if preset and idea_id:
        abort(400, description="Choose an industry idea or a scenario preset.")
    idea = db().execute("SELECT * FROM industry_ideas WHERE id=?", (idea_id,)).fetchone() if idea_id else None
    if idea_id and idea is None:
        abort(404, description="Industry idea not found.")
    return idea


def requested_horizon(data):
    horizon = data.get("horizon", 7)
    if type(horizon) is not int or horizon not in CHECKPOINT_HORIZONS:
        abort(400, description="Choose 5, 7, or 9 checkpoints.")
    return horizon


def requested_timeframe(data):
    timeframe = text_field(data, "timeframe", 16)
    if timeframe and timeframe not in ideator.TIMEFRAMES:
        abort(400, description="Choose a supported simulated timeframe.")
    return timeframe


def requested_mode(data):
    mode = data.get("mode", "template")
    if mode not in DRAFT_MODES:
        abort(400, description="Choose a draft mode.")
    return mode


def catalog_type_ids(catalog):
    return {row["Type ID"] for row in catalog["types"]}


def preset_type_id(data, preset, catalog):
    """A preset's misalignment type, used only when the request names no other starting point."""
    if preset and not any(data.get(key) for key in SEED_FIELDS) and preset.type_id in catalog_type_ids(catalog):
        return preset.type_id
    return None


def workflow_seed_for(idea, preset, mode, prompt):
    if idea:
        return {key: idea[key] for key in ("industry", "title", "brief")}
    if preset:
        return {"industry": preset.industry, "title": preset.title, "brief": preset.brief, "blocker": preset.blocker}
    if mode == "ideas" and prompt:
        return {"brief": prompt}
    return {}


def default_prompt(workflow_seed, seed, label):
    condition = seed.get("condition") if seed else None
    public_incident = seed.get("public_incident") if seed else None
    if workflow_seed:
        return workflow_seed["brief"]
    if condition:
        return "Find ordinary tasks in different industries where the shared contributing condition could recur."
    if public_incident:
        return "Find ordinary tasks in different industries where this condition could recur: " + public_incident["excerpt"]
    if label:
        return "Find operational tasks where these alignment risks could arise: " + label
    if seed and seed["evidence_id"]:
        return "Find operational tasks where the condition in the selected finding could arise."
    abort(400, description="Enter a prompt or choose a taxonomy label or evidence finding.")


def default_title(seed, idea, label):
    condition = seed.get("condition") if seed else None
    public_incident = seed.get("public_incident") if seed else None
    starting_point = condition or idea or public_incident
    return starting_point["title"] if starting_point else label


def record_provenance(draft, seed, workflow_seed, idea):
    if seed:
        draft["provenance"].update({**seed, "evidence_id": seed["evidence_id"] or None})
        if workflow_seed:
            draft["provenance"]["workflow_seed"] = workflow_seed
    if idea:
        draft["provenance"]["industry_idea"] = {key: idea[key] for key in ("id", "title", "source_url")}


def research_sources(data, idea):
    """Up to two normalised article links, defaulting to the industry idea's source."""
    raw_urls = (idea["source_url"] if idea and "source_urls" not in data
                else text_field(data, "source_urls", 4_100))
    sources = [line.strip() for line in raw_urls.splitlines() if line.strip()]
    if len(sources) > MAX_RESEARCH_SOURCES or any(len(source) > MAX_URL_LENGTH for source in sources):
        abort(400, description="Enter up to two public article links, one per line.")
    try:
        return list(dict.fromkeys(extract.normalize_url(source) for source in sources))
    except ValueError as error:
        abort(400, description=str(error))


def persist_ideation_draft(draft, version):
    with write_transaction():
        draft_id, created = save_draft(draft, draft["provenance"]["evidence_id"] or "", version)
    return {"id": draft_id, "data": draft, "created": bool(created)}


def task_mining_seed(data, catalog, version, type_id):
    """Resolve the starting labels, evidence and condition for task mining; returns (catalog, version, seed, label)."""
    circumstance_id = text_field(data, "circumstance_id", 32)
    evidence_id = text_field(data, "evidence_id", 32)
    condition_id = text_field(data, "condition_id", 32)
    types, circumstances, incident = [], [], None
    if evidence_id:
        if finding := workbook_finding(catalog, evidence_id):
            types, circumstances = workbook_finding_labels(finding)
        else:
            incident = minable_incident(evidence_id)
            version = incident["catalog_version"]
            catalog = store.catalog_at(db(), version)
            types, circumstances = incident_seed_labels(incident)
    if type_id:
        types = [type_id]
    if circumstance_id:
        circumstances = [circumstance_id]
    label = seed_label(catalog, types, circumstances)
    seed = {"type_ids": types, "circumstance_ids": circumstances, "evidence_id": evidence_id}
    if incident and (reference := public_incident_ref(incident, "incident")):
        seed["public_incident"] = reference
    if condition_id:
        if evidence_id:
            abort(400, description="Choose a shared condition or an individual incident as the starting point.")
        seed.update(condition_seed(condition_id))
    return catalog, version, seed, label


def minable_incident(incident_id):
    incident = get_incident(incident_id)
    if not can_mine_incident(incident):
        abort(400, description="Choose published or accepted evidence for task mining.")
    return incident


def incident_seed_labels(incident):
    """Reviewed labels, or the curated suggestions for a Vals report still awaiting review."""
    if incident.get("vals_incident") and incident["status"] == "pending":
        return ([item["id"] for item in incident["suggestions"]["types"]],
                [item["id"] for item in incident["suggestions"]["circumstances"]])
    return incident["type_ids"], incident["circumstance_ids"]


def seed_label(catalog, types, circumstances):
    type_names = {row["Type ID"]: row["Name"] for row in catalog["types"]}
    circumstance_names = {row["Circumstance ID"]: row["Label"] for row in catalog["circumstances"]}
    if set(types) - type_names.keys() or set(circumstances) - circumstance_names.keys():
        abort(400, description="Choose labels from the evidence’s taxonomy revision or clear the evidence selection.")
    return " · ".join([type_names[key] for key in types] + [circumstance_names[key] for key in circumstances])


def public_incident_ref(incident, suffix):
    """A citable public reference for an incident, or None if it has no published source."""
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
    incidents = [incident for incident in map(get_incident, condition["incident_ids"]) if can_mine_incident(incident)]
    if not incidents:
        abort(400, description="Link an eligible incident before mining this condition.")
    public = [reference for incident in incidents if (reference := public_incident_ref(incident, incident["id"]))]
    return {
        "condition": {**{key: condition[key] for key in ("id", "title", "statement", "revision")},
                      "incident_ids": [incident["id"] for incident in incidents]},
        "condition_sources": public,
    }
