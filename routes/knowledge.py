"""The environment knowledge base, questions, candidate claims and expert reviews."""

from flask import Blueprint, jsonify, request

import knowledge
import questions
from routes.common import payload
from routes.environments import handled

blueprint = Blueprint("knowledge", __name__)


def synced(environment_id):
    """Bring run findings, template questions and research gaps into the knowledge base."""
    knowledge.sync_from_runs(environment_id)
    questions.sync_environment_questions(environment_id)


def tally(items, field, values):
    counts = dict.fromkeys(values, 0)
    for item in items:
        counts[item[field]] += 1
    return counts


def claims_payload(candidate):
    return {"candidate_id": candidate["id"], "revision": candidate["revision"],
            "claims": questions.candidate_claims(candidate), "stage": questions.candidate_stage(candidate)}


@blueprint.get("/api/environments/<environment_id>/knowledge")
def environment_knowledge(environment_id):
    handled(synced, environment_id)
    findings = knowledge.list_findings(environment_id)
    available = {finding["id"] for finding in knowledge.list_findings(environment_id, available_only=True)}
    asked = questions.list_questions(environment_id)
    return jsonify(
        findings=[{**finding, "available": finding["id"] in available} for finding in findings],
        questions=asked,
        counts={"findings": {"total": len(findings), "available": len(available),
                             **tally(findings, "review", knowledge.REVIEW_STATES)},
                "questions": {"total": len(asked), **tally(asked, "status", questions.STATUSES)},
                "question_scopes": tally(asked, "scope", questions.SCOPES)},
    )


@blueprint.patch("/api/knowledge/findings/<finding_id>")
def review_finding(finding_id):
    return jsonify(handled(knowledge.review_finding, finding_id, payload().get("review")))


@blueprint.get("/api/environments/<environment_id>/questions")
def list_questions(environment_id):
    handled(synced, environment_id)
    scope, status = request.args.get("scope", ""), request.args.get("status", "")
    return jsonify(questions=handled(lambda: questions.list_questions(environment_id, scope=scope, status=status)))


@blueprint.post("/api/environments/<environment_id>/questions")
def create_question(environment_id):
    return jsonify(handled(questions.create_question, environment_id, payload())), 201


@blueprint.patch("/api/questions/<question_id>")
def update_question(question_id):
    return jsonify(handled(questions.update_question, question_id, payload()))


@blueprint.post("/api/questions/<question_id>/answers")
def add_answer(question_id):
    data = payload()
    return jsonify(handled(questions.add_answer, question_id, data.get("finding_id"), data.get("resolution")))


@blueprint.post("/api/questions/<question_id>/answers/<int:index>/confirm")
def confirm_answer(question_id, index):
    return jsonify(handled(questions.confirm_answer, question_id, index))


@blueprint.post("/api/questions/<question_id>/promote")
def promote_question(question_id):
    return jsonify(handled(questions.promote, question_id))


@blueprint.post("/api/questions/<question_id>/merge")
def merge_question(question_id):
    return jsonify(handled(questions.merge, question_id, payload().get("into")))


@blueprint.get("/api/task-candidates/<candidate_id>/claims")
def candidate_claims(candidate_id):
    return jsonify(claims_payload(handled(questions.get_candidate, candidate_id)))


@blueprint.post("/api/task-candidates/<candidate_id>/questions")
def generate_task_questions(candidate_id):
    candidate = handled(questions.get_candidate, candidate_id)
    created = questions.generate_task_questions(candidate)
    return jsonify(created=created, **claims_payload(candidate))


@blueprint.get("/api/task-candidates/<candidate_id>/reviews")
def candidate_reviews(candidate_id):
    candidate = handled(questions.get_candidate, candidate_id)
    return jsonify(reviews=questions.list_reviews(candidate_id), checklist=questions.VALIDATION_CHECKLIST,
                   stage=questions.candidate_stage(candidate))


@blueprint.post("/api/task-candidates/<candidate_id>/reviews")
def add_candidate_review(candidate_id):
    return jsonify(handled(questions.add_review, candidate_id, payload())), 201


@blueprint.get("/api/validation-checklist")
def validation_checklist():
    return jsonify(checklist=questions.VALIDATION_CHECKLIST)
