"""Environments, their background research, and research-driven task mining."""

import json

from flask import Blueprint, Response, abort, jsonify, request

import environments
import research
from routes.common import payload, require_provider, text_field

blueprint = Blueprint("environments", __name__)


def handled(action, *args):
    """Run a domain action, mapping its errors to HTTP responses."""
    try:
        return action(*args)
    except environments.NotFound as error:
        abort(404, description=str(error))
    except ValueError as error:
        abort(400, description=str(error))


@blueprint.errorhandler(environments.Conflict)
def conflict(error):
    return jsonify(error=str(error), run_id=error.run_id), 409


def revision_of(data):
    revision = data.get("revision")
    if type(revision) is not int:
        abort(400, description="Include the revision you are editing.")
    return revision


@blueprint.get("/api/environments")
def list_environments():
    return jsonify(environments=environments.list_environments(), model_available=research.available())


@blueprint.post("/api/environments")
def create_environment():
    data = payload()
    request_id = text_field(data, "request_id", 64)
    environment, created = handled(environments.create_environment, data, request_id)
    return jsonify(environment), 201 if created else 200


@blueprint.get("/api/environments/<environment_id>")
def environment_detail(environment_id):
    return jsonify(handled(environments.get_environment, environment_id))


@blueprint.patch("/api/environments/<environment_id>")
def update_environment(environment_id):
    data = payload()
    revision = revision_of(data)
    changes = {key: value for key, value in data.items() if key != "revision"}
    handled(environments.update_environment, environment_id, revision, changes)
    return jsonify(handled(environments.get_environment, environment_id))


@blueprint.post("/api/environments/<environment_id>/research")
def research_environment(environment_id):
    require_provider()
    data = payload()
    focus = text_field(data, "focus", 1500)
    question_ids = data.get("question_ids") or []
    return jsonify(handled(environments.start_environment_research, environment_id, focus, question_ids)), 202


@blueprint.get("/api/research-runs/<run_id>")
def research_run(run_id):
    return jsonify(handled(environments.get_run, run_id))


@blueprint.post("/api/research-runs/<run_id>/cancel")
def cancel_research_run(run_id):
    return jsonify(handled(environments.cancel_run, run_id))


@blueprint.post("/api/research-runs/<run_id>/retry")
def retry_research_run(run_id):
    require_provider()
    return jsonify(handled(environments.retry_run, run_id)), 202


@blueprint.patch("/api/research-runs/<run_id>")
def update_research_run(run_id):
    return jsonify(handled(environments.set_use_in_mining, run_id, payload().get("use_in_mining")))


@blueprint.patch("/api/research-runs/<run_id>/findings/<finding_id>")
def review_finding(run_id, finding_id):
    return jsonify(handled(environments.review_finding, run_id, finding_id, payload().get("review")))


@blueprint.get("/api/task-mining/options")
def mining_options():
    return jsonify(**environments.characteristic_options(), model_available=research.available(),
                   default_count=environments.DEFAULT_CANDIDATES, max_count=environments.MAX_CANDIDATES,
                   reject_reasons=environments.REJECT_REASONS)


@blueprint.get("/api/task-mining/runs")
def mining_runs():
    environment_id = request.args.get("environment_id", "")
    if not environment_id:
        abort(400, description="Choose an environment.")
    return jsonify(runs=[environments.present_run(run) for run in
                         handled(environments.runs, environment_id, "mining")[:10]])


@blueprint.post("/api/environments/<environment_id>/mine")
def mine_tasks(environment_id):
    require_provider()
    return jsonify(handled(environments.start_mining, environment_id, payload())), 202


@blueprint.get("/api/task-candidates")
def task_candidates():
    return jsonify(candidates=handled(environments.list_candidates, request.args.get("environment_id", ""),
                                      request.args.get("status", "")))


@blueprint.patch("/api/task-candidates/<candidate_id>")
def update_task_candidate(candidate_id):
    data = payload()
    revision = revision_of(data)
    return jsonify(handled(environments.update_candidate, candidate_id, revision, data))


@blueprint.get("/api/task-candidates/export")
def export_task_candidates():
    exported = handled(environments.export_candidates, request.args.get("environment_id", ""),
                       request.args.get("status", ""))
    return Response(json.dumps(exported, indent=2, ensure_ascii=False), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=task-candidates.json"})
