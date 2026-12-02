"""Expert interviews, their findings, interview guides and expert task reviews."""

from flask import Blueprint, Response, abort, jsonify, request

import interviews
import research
from routes.common import payload, require_provider
from routes.environments import handled

blueprint = Blueprint("interviews", __name__)
# Room for a 200,000-character transcript even if JSON escapes every character; other routes keep the app's limit.
INTERVIEW_REQUEST_BYTES = 1_300_000


def extracted(interview_id):
    """Run extraction, mapping a model failure (already recorded on the interview) to 502."""
    try:
        return interviews.extract(interview_id)
    except research.ResearchError as error:
        abort(502, description=str(error))


@blueprint.get("/api/environments/<environment_id>/interviews")
def list_interviews(environment_id):
    return jsonify(interviews=handled(interviews.list_interviews, environment_id))


@blueprint.post("/api/environments/<environment_id>/interviews")
def create_interview(environment_id):
    request.max_content_length = INTERVIEW_REQUEST_BYTES
    return jsonify(handled(interviews.create_interview, environment_id, payload())), 201


@blueprint.get("/api/interviews/<interview_id>")
def interview_detail(interview_id):
    return jsonify(handled(interviews.get_interview, interview_id))


@blueprint.post("/api/interviews/<interview_id>/extract")
def extract_interview(interview_id):
    require_provider()
    return jsonify(handled(extracted, interview_id))


@blueprint.get("/api/environments/<environment_id>/guides")
def list_guides(environment_id):
    return jsonify(guides=handled(interviews.list_guides, environment_id))


@blueprint.post("/api/environments/<environment_id>/guides")
def create_guide(environment_id):
    return jsonify(handled(interviews.create_guide, environment_id, payload())), 201


@blueprint.get("/api/guides/<guide_id>.md")
def guide_markdown(guide_id):
    guide = handled(interviews.get_guide, guide_id)
    filename = f"{guide['type']}-guide-v{guide['version']}.md"
    return Response(interviews.guide_markdown(guide), mimetype="text/markdown",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@blueprint.get("/api/guides/<guide_id>")
def guide_detail(guide_id):
    return jsonify(handled(interviews.get_guide, guide_id))


@blueprint.post("/api/candidates/<candidate_id>/expert-reviews")
def add_expert_review(candidate_id):
    return jsonify(handled(interviews.add_expert_review, candidate_id, payload())), 201
