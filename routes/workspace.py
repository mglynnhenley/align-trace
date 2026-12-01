"""The single-page app shell, the workspace snapshot it loads, and workbook sync."""

import json

from flask import Blueprint, abort, current_app, jsonify, render_template

import alignment_taxonomy
import ideator
import research
import store
import vals_incidents
import workbook
from research.profile import documentation_status
from routes.common import classification_locked, db

blueprint = Blueprint("workspace", __name__)


@blueprint.get("/")
def index():
    return render_template("index.html", workbook_url=workbook.WORKBOOK)


@blueprint.get("/api/workspace")
def workspace():
    with db():
        db().execute("BEGIN")
        catalog, version, synced = store.current(db())
        incident_rows = incident_summary_rows()
        drafts = draft_rows()
        ideas = db().execute("SELECT * FROM industry_ideas ORDER BY rowid DESC").fetchall()
        conditions = store.conditions(db())
    return jsonify(catalog=catalog, version=version, synced_at=synced,
                   incident_type_ids=[row["Type ID"] for row in store.incident_catalog(catalog)["types"]],
                   scenarios=ideator.scenario_library(), research_available=research.available(),
                   industry_ideas=[dict(row) for row in ideas],
                   incidents=[incident_summary(row) for row in incident_rows], conditions=conditions,
                   drafts=[store.decode(row, ("data",)) for row in drafts])


def incident_summary_rows():
    return db().execute(
        """SELECT id, title, type_ids, circumstance_ids, status, created_at, catalog_version,
                  request_id, source_url, revision, classification_source, (SELECT publisher FROM incident_sources
                      WHERE incident_id=incidents.id ORDER BY rowid LIMIT 1) AS source_label,
                  substr(evidence, 1, 240) AS excerpt,
                  (SELECT data FROM incident_review_facts WHERE incident_id=incidents.id) AS facts
           FROM incidents ORDER BY created_at DESC, rowid DESC"""
    ).fetchall()


def draft_rows():
    return db().execute(
        """SELECT drafts.id, evidence_id, data, created_at, archived_at FROM drafts
           LEFT JOIN archived_task_ideas ON draft_id=drafts.id ORDER BY drafts.rowid DESC"""
    ).fetchall()


def incident_summary(row):
    """A workspace list entry; Vals reports show the published observation instead of the raw excerpt."""
    item = store.decode(row, ("type_ids", "circumstance_ids"))
    item["classification_locked"] = classification_locked(item)
    item["documentation"] = documentation_status(json.loads(item.pop("facts") or "{}"))
    item.pop("source_url")
    item["alignment_case_id"] = alignment_taxonomy.case_id(row["source_url"])
    report = vals_incidents.for_submission(row["source_url"], row["request_id"])
    if report:
        item["source_label"] = "Vals AI"
        item["excerpt"] = report["observed"]
    return item


@blueprint.post("/api/workbook/sync")
def sync_workbook():
    catalog = fetch_workbook()
    store.init()
    with db():
        version = store.install(db(), catalog)
    return jsonify(version=version)


def fetch_workbook():
    try:
        return workbook.fetch()
    except ValueError as error:
        abort(422, description=str(error))
    except Exception:
        current_app.logger.exception("Could not refresh the workbook")
        abort(502, description="The workbook export could not be refreshed. The last successful import is still available.")
