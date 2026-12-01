"""Shared contributing conditions across incidents, and industry ideas that seed task mining."""

import hashlib
import json
from uuid import uuid4

from flask import Blueprint, abort, jsonify

import store
import workbook
from routes.common import (
    MAX_URL_LENGTH, can_mine_incident, db, get_incident, id_list, payload, require_source_url, text_field,
    write_transaction,
)

blueprint = Blueprint("conditions", __name__)


@blueprint.post("/api/conditions", defaults={"condition_id": None})
@blueprint.patch("/api/conditions/<condition_id>")
def save_condition(condition_id):
    data = payload()
    title = text_field(data, "title", 96, required=True)
    statement = text_field(data, "statement", 400, required=True)
    basis = text_field(data, "basis", 800, required=True)
    incident_ids = id_list(data, "incident_ids", 30)
    if not incident_ids:
        abort(400, description="Link at least one incident that supports this condition.")
    editing = condition_id is not None
    with write_transaction():
        require_minable_incidents(incident_ids)
        if editing:
            update_condition(condition_id, data, title, statement, basis)
        else:
            condition_id = insert_condition(title, statement, basis)
        db().executemany("INSERT INTO condition_incidents VALUES (?, ?)",
                         [(condition_id, incident_id) for incident_id in incident_ids])
        record = store.conditions(db(), condition_id)[0]
    return jsonify(record), 200 if editing else 201


def require_minable_incidents(incident_ids):
    if any(not can_mine_incident(get_incident(incident_id)) for incident_id in incident_ids):
        abort(400, description="Link accepted incidents or published Vals incidents awaiting review.")


def update_condition(condition_id, data, title, statement, basis):
    """Update a condition at the caller's revision and clear its incident links for relinking."""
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


def insert_condition(title, statement, basis):
    condition_id = "CN-" + uuid4().hex[:16].upper()
    db().execute("INSERT INTO conditions (id, title, statement, basis) VALUES (?, ?, ?, ?)",
                 (condition_id, title, statement, basis))
    return condition_id


@blueprint.post("/api/industry-ideas")
def submit_industry_idea():
    data = payload()
    industry = " ".join(text_field(data, "industry", 100, required=True).split())
    title = text_field(data, "title", 160, required=True)
    brief = text_field(data, "brief", 4_000, required=True)
    source = text_field(data, "source_url", MAX_URL_LENGTH)
    require_source_url(source, reject_whitespace=True)
    idea_id = industry_idea_id(industry, title, brief, source)
    with db():
        created = db().execute(
            """INSERT INTO industry_ideas (id, industry, title, brief, source_url, created_at)
               VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING""",
            (idea_id, industry, title, brief, source, workbook.now()),
        ).rowcount
        idea = db().execute("SELECT * FROM industry_ideas WHERE id=?", (idea_id,)).fetchone()
    return jsonify(idea=dict(idea), created=bool(created)), 201 if created else 200


def industry_idea_id(industry, title, brief, source):
    """A stable ID so resubmitting the same idea is idempotent."""
    fingerprint = hashlib.sha256(json.dumps([industry.casefold(), title, brief, source]).encode()).hexdigest()
    return "IDEA-" + fingerprint[:16].upper()
