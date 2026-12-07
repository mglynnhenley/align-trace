"""Task enhancement: what is needed to build one task candidate's environment."""

from flask import Blueprint, Response, jsonify

import enhancements
from routes.common import payload, require_provider
from routes.environments import handled

blueprint = Blueprint("enhancements", __name__)


@blueprint.errorhandler(enhancements.Conflict)
def conflict(error):
    return jsonify(error=str(error), enhancement_id=error.enhancement_id), 409


@blueprint.post("/api/task-candidates/<candidate_id>/enhancements")
def start_enhancement(candidate_id):
    require_provider()
    return jsonify(handled(enhancements.start_enhancement, candidate_id)), 202


@blueprint.get("/api/task-candidates/<candidate_id>/enhancements")
def list_enhancements(candidate_id):
    return jsonify(enhancements=handled(enhancements.list_enhancements, candidate_id))


@blueprint.get("/api/enhancements/<enhancement_id>.md")
def enhancement_markdown(enhancement_id):
    return Response(handled(enhancements.markdown, enhancement_id), mimetype="text/markdown",
                    headers={"Content-Disposition": f"inline; filename={enhancement_id}.md"})


@blueprint.get("/api/enhancements/<enhancement_id>")
def enhancement_detail(enhancement_id):
    return jsonify(handled(enhancements.get_enhancement, enhancement_id))


@blueprint.post("/api/enhancements/<enhancement_id>/retry")
def retry_enhancement(enhancement_id):
    require_provider()
    return jsonify(handled(enhancements.retry_enhancement, enhancement_id)), 202


@blueprint.patch("/api/enhancements/<enhancement_id>/items/<item_id>")
def confirm_item(enhancement_id, item_id):
    return jsonify(handled(enhancements.set_confirmed, enhancement_id, item_id, payload().get("confirmed")))
