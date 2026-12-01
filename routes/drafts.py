"""Eval drafts from reviewed evidence, task-idea archiving, and the workbook finding behind a draft."""

from typing import NamedTuple

from flask import Blueprint, abort, jsonify

import evals
import store
import workbook
from routes.common import (
    db, get_incident, id_list, payload, save_draft, workbook_finding, workbook_finding_labels, write_transaction,
)

blueprint = Blueprint("drafts", __name__)


class DraftBasis(NamedTuple):
    catalog: dict
    version: str
    title: str
    source: str
    type_ids: list
    circumstance_ids: list


@blueprint.post("/api/drafts")
def create_eval_drafts():
    evidence_ids = id_list(payload(), "evidence_ids", 100)
    if not evidence_ids:
        abort(400, description="Choose evidence to draft evals from.")
    created = existing = 0
    with write_transaction():
        catalog, version, _ = store.current(db())
        findings = {row["Evidence ID"]: row for row in catalog["evidence"]}
        for evidence_id in evidence_ids:
            basis = draft_basis(evidence_id, findings, catalog, version)
            for type_id in basis.type_ids:
                draft = evals.make_draft(basis.catalog, basis.version, evidence_id, basis.title, basis.source,
                                         type_id, basis.circumstance_ids)
                _, inserted = save_draft(draft, evidence_id, basis.version)
                created += inserted
                existing += 1 - inserted
    return jsonify(created=created, existing=existing)


def draft_basis(evidence_id, findings, current_catalog, current_version):
    """Labels and taxonomy for a workbook finding, or for an accepted incident at its pinned revision."""
    if evidence_id in findings:
        finding = findings[evidence_id]
        types, circumstances = workbook_finding_labels(finding)
        title = finding["Source ID"] + " · " + finding.get("Evidence method", "Workbook finding")
        return DraftBasis(current_catalog, current_version, title, "workbook", types, circumstances)
    record = get_incident(evidence_id)
    if record["status"] != "accepted":
        abort(409, description=f"{evidence_id} must be accepted before drafting evals.")
    version = record["catalog_version"]
    return DraftBasis(store.catalog_at(db(), version), version, "Reviewed submission", "incident",
                      record["type_ids"], record["circumstance_ids"])


@blueprint.post("/api/drafts/archive", defaults={"draft_id": None})
@blueprint.patch("/api/drafts/<draft_id>/archive")
def archive_task_ideas(draft_id):
    archived = payload().get("archived")
    if type(archived) is not bool or (draft_id is None and not archived):
        abort(400, description="Choose an archive action for saved task ideas.")
    with write_transaction():
        if draft_id is None:
            changed, archive = archive_all_task_ideas()
        else:
            changed, archive = set_task_idea_archived(draft_id, archived)
    return jsonify(changed=changed, archive=archive)


def archive_all_task_ideas():
    """Archive every saved task-idea draft; returns (rows changed, full archive map)."""
    result = db().execute(
        """INSERT OR IGNORE INTO archived_task_ideas (draft_id, archived_at)
           SELECT id, ? FROM drafts WHERE json_type(data, '$.idea_cards') = 'array'""",
        (workbook.now(),),
    )
    rows = db().execute("SELECT draft_id, archived_at FROM archived_task_ideas").fetchall()
    return result.rowcount, dict(rows)


def set_task_idea_archived(draft_id, archived):
    """Archive or restore one task-idea draft; returns (rows changed, {draft_id: archived_at or None})."""
    row = db().execute(
        "SELECT json_type(data, '$.idea_cards') AS kind FROM drafts WHERE id=?", (draft_id,)
    ).fetchone()
    if row is None:
        abort(404, description="Saved entry not found.")
    if row["kind"] != "array":
        abort(400, description="Only saved task ideas can be archived.")
    if not archived:
        result = db().execute("DELETE FROM archived_task_ideas WHERE draft_id=?", (draft_id,))
        return result.rowcount, {draft_id: None}
    result = db().execute("INSERT OR IGNORE INTO archived_task_ideas VALUES (?, ?)", (draft_id, workbook.now()))
    archived_at = db().execute("SELECT archived_at FROM archived_task_ideas WHERE draft_id=?",
                               (draft_id,)).fetchone()["archived_at"]
    return result.rowcount, {draft_id: archived_at}


@blueprint.get("/api/drafts/<draft_id>/evidence")
def draft_workbook_evidence(draft_id):
    row = db().execute("SELECT evidence_id, catalog_version FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if row and row["evidence_id"]:
        catalog = store.catalog_at(db(), row["catalog_version"])
        if finding := workbook_finding(catalog, row["evidence_id"]):
            source = next((item for item in catalog["sources"] if item["Source ID"] == finding["Source ID"]), None)
            return jsonify(record=finding, source=source)
    abort(404, description="No workbook finding is linked to this saved entry.")
