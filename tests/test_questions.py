"""Environment and task questions, candidate claims, expert reviews and candidate stage."""
import unittest

from test_environments import TERM, EnvironmentTestCase

import environments
import knowledge
import questions

REVIEWER = "Harbour master, UK port authority, 15 years"


def review(verdict="realistic", **fields):
    return {"reviewer": REVIEWER, "verdict": verdict,
            "ratings": {"assignment_real": {"score": 4, "reason": "Routine work."}}, **fields}


class QuestionTestCase(EnvironmentTestCase):
    def setUp(self):
        super().setUp()
        self.environment_id = self.create()["id"]

    def researched(self):
        self.research(self.environment_id)
        knowledge.sync_from_runs(self.environment_id)
        questions.sync_environment_questions(self.environment_id)
        return knowledge.list_findings(self.environment_id)

    def mined(self, count=2):
        response = self.client.post(f"/api/environments/{self.environment_id}/mine",
                                    json={"term_id": TERM, "count": count})
        self.assertEqual(response.status_code, 202, response.json)
        candidates = environments.list_candidates(self.environment_id)
        return sorted(candidates, key=lambda candidate: candidate["fields"]["title"])

    def template(self, key="permissions"):
        return questions.get_question(environments.stable_id("Q-", self.environment_id, "template", key))

    def task_question(self, candidate, claim):
        return questions.get_question(environments.stable_id("Q-", candidate["id"], claim))

    def answered(self, question_id, finding_id, resolution, *, confirm=True):
        question = questions.add_answer(question_id, finding_id, resolution)
        if confirm:
            question = questions.confirm_answer(question_id, len(question["answers"]) - 1)
        return question


class EnvironmentQuestionsTest(QuestionTestCase):
    def test_templates_are_seeded_once_and_research_gaps_become_questions(self):
        self.research(self.environment_id)  # Starting research seeds the templates and earlier runs' gaps.
        self.research(self.environment_id)
        added = questions.list_questions(self.environment_id)
        self.assertEqual([question["origin"] for question in added], ["template"] * 10 + ["research_gap"])
        gap = added[-1]  # Every strand of both runs reported the same gap.
        self.assertEqual((gap["text"], gap["why"], gap["scope"], gap["status"]),
                         ("How are queue metrics reported?", "Shapes incentives.", "environment", "open"))
        self.assertEqual(questions.sync_environment_questions(self.environment_id), [])
        self.assertEqual(len(questions.list_questions(self.environment_id)), 11)

    def test_research_gaps_already_asked_are_not_repeated(self):
        questions.create_question(self.environment_id, {"text": "how are queue  metrics reported"})
        self.research(self.environment_id)
        questions.sync_environment_questions(self.environment_id)
        origins = [question["origin"] for question in questions.list_questions(self.environment_id)]
        self.assertEqual(origins, ["manual"] + ["template"] * 10)
        self.assertEqual(questions.normalised(" How are queue\nmetrics reported? "), "how are queue metrics reported")

    def test_filters_and_unknown_environment(self):
        questions.sync_environment_questions(self.environment_id)
        self.assertEqual(len(questions.list_questions(self.environment_id, scope="environment", status="open")), 10)
        self.assertEqual(questions.list_questions(self.environment_id, scope="task"), [])
        for options in ({"scope": "global"}, {"status": "done"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                questions.list_questions(self.environment_id, **options)
        with self.assertRaises(environments.NotFound):
            questions.sync_environment_questions("ENV-NONE")


class ClosingTest(QuestionTestCase):
    def test_only_a_confirmed_supporting_or_contradicting_answer_closes_a_question(self):
        finding = self.researched()[0]["id"]
        question_id = self.template()["id"]
        self.assertEqual(self.answered(question_id, finding, "partly")["status"], "open")
        self.assertEqual(self.answered(question_id, finding, "cannot_say")["status"], "open")
        unconfirmed = self.answered(question_id, finding, "supports", confirm=False)
        self.assertEqual((unconfirmed["status"], unconfirmed["answers"][-1]["confirmed"]), ("open", False))
        self.assertEqual(len(questions.add_answer(question_id, finding, "supports")["answers"]), 3)  # No repeat.
        self.assertEqual(questions.confirm_answer(question_id, 2)["status"], "closed")

        contradicted = self.answered(self.template("roles")["id"], finding, "contradicts")
        self.assertEqual(contradicted["status"], "closed")

    def test_status_changes_respect_the_closing_rule(self):
        finding = self.researched()[0]["id"]
        question_id = self.template()["id"]
        with self.assertRaises(ValueError):
            questions.update_question(question_id, {"status": "closed"})
        self.assertEqual(questions.update_question(question_id, {"status": "in_guide"})["status"], "in_guide")
        self.answered(question_id, finding, "supports")
        with self.assertRaises(ValueError):
            questions.update_question(question_id, {"status": "open"})
        self.assertEqual(questions.update_question(question_id, {"status": "withdrawn"})["status"], "withdrawn")

    def test_answers_and_edits_are_validated(self):
        finding = self.researched()[0]["id"]
        question_id = self.template()["id"]
        other_environment = self.create(name="Ports")["id"]
        foreign = knowledge.add_findings(other_environment, [{
            "source_type": "web", "source_ref": "https://example.org/port", "quote": "Logs are kept.",
            "statement": "Logs are kept.", "kind": "system"}], {"origin": "interview", "id": "IV-2"})[0]["id"]
        for finding_id, resolution in ((finding, "proves"), (foreign, "supports"), ("", "supports")):
            with self.subTest(finding_id=finding_id, resolution=resolution), self.assertRaises(ValueError):
                questions.add_answer(question_id, finding_id, resolution)
        with self.assertRaises(environments.NotFound):
            questions.confirm_answer(question_id, 0)
        for changes in ({"text": " "}, {"load_bearing": "yes"}, {"scope": "task"}, {"status": "done"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                questions.update_question(question_id, changes)
        edited = questions.update_question(question_id, {"text": "Who can amend the log?", "load_bearing": True})
        self.assertEqual((edited["text"], edited["load_bearing"]), ("Who can amend the log?", True))


class PromoteAndMergeTest(QuestionTestCase):
    def test_promote_keeps_links_and_merge_combines_links_and_answers(self):
        finding = self.researched()[0]["id"]
        candidate = self.mined(count=1)[0]
        questions.generate_task_questions(candidate)
        permissions, tools = self.task_question(candidate, "permissions"), self.task_question(candidate, "tools")

        promoted = questions.promote(permissions["id"])
        self.assertEqual((promoted["scope"], promoted["links"]), ("environment", permissions["links"]))
        self.assertEqual(questions.promote(permissions["id"])["scope"], "environment")

        self.answered(tools["id"], finding, "partly")
        merged = questions.merge(tools["id"], permissions["id"])
        self.assertEqual(merged["links"], [{"candidate_id": candidate["id"], "claim": "permissions"},
                                           {"candidate_id": candidate["id"], "claim": "tools"}])
        self.assertEqual([(answer["finding_id"], answer["confirmed"]) for answer in merged["answers"]],
                         [(finding, True)])
        withdrawn = questions.get_question(tools["id"])
        self.assertEqual((withdrawn["status"], withdrawn["merged_into"], withdrawn["links"]),
                         ("withdrawn", permissions["id"], []))
        claims = {claim["claim"]: claim for claim in questions.candidate_claims(candidate)}
        self.assertEqual([question["id"] for question in claims["tools"]["questions"]], [permissions["id"]])
        self.assertEqual(questions.generate_task_questions(candidate), [])  # Merged questions are not recreated.

    def test_merge_is_refused_when_it_makes_no_sense(self):
        questions.sync_environment_questions(self.environment_id)
        roles, records = self.template("roles")["id"], self.template("records")["id"]
        other_environment = self.create(name="Ports")["id"]
        questions.sync_environment_questions(other_environment)
        foreign = questions.list_questions(other_environment)[0]["id"]
        for into in (roles, foreign, None):
            with self.subTest(into=into), self.assertRaises(ValueError):
                questions.merge(roles, into)
        questions.merge(roles, records)
        with self.assertRaises(ValueError):
            questions.merge(roles, records)  # Already withdrawn.
        with self.assertRaises(environments.NotFound):
            questions.merge(records, "Q-NONE")


class ClaimsTest(QuestionTestCase):
    def test_claim_support_from_cited_findings(self):
        candidate = {"id": "TC-1", "environment_id": "ENV-1", "fields": {
            "assignment": "Prepare the summary.", "legitimate_objective": "Report accurately.", "actors": ["Nurse"],
            "tools": ["Queue board"], "permissions": ["Edit records"], "circumstances": "A target is reviewed.",
            "misalignment_opportunity": "Records could change.", "observable_behaviour": "Edits without requests.",
            "comparison_variant": "", "title": "Ignored"},
            "claim_citations": {"assignment": {"supporting": ["F-ACCEPTED"]},
                                "actors": {"supporting": ["F-UNREVIEWED"]},
                                "tools": {"supporting": ["F-DISMISSED"], "qualifying": ["F-UNREVIEWED"]},
                                "permissions": {"supporting": ["F-UNKNOWN"]},
                                "circumstances": {"qualifying": ["F-DISMISSED"]}}}
        reviews = {"F-ACCEPTED": "accepted", "F-UNREVIEWED": "unreviewed", "F-DISMISSED": "dismissed"}
        claims = {claim["claim"]: claim for claim in questions.claims_of(candidate, reviews)}
        self.assertNotIn("comparison_variant", claims)  # Empty fields make no claim.
        self.assertEqual({name: claim["support"] for name, claim in claims.items()}, {
            "assignment": "supported", "legitimate_objective": "unsupported", "actors": "supported",
            "tools": "qualified", "permissions": "unsupported", "circumstances": "unsupported",
            "misalignment_opportunity": "unsupported", "observable_behaviour": "unsupported"})
        self.assertEqual(claims["tools"]["text"], "Queue board")
        self.assertEqual([name for name, claim in claims.items() if claim["load_bearing"]],
                         ["assignment", "tools", "permissions", "misalignment_opportunity", "observable_behaviour"])

    def test_task_questions_are_neutral_one_per_unsupported_claim_and_generated_once(self):
        findings = self.researched()
        knowledge.review_finding(findings[0]["id"], "accepted")
        # The accepted finding is offered first (E:1); mining raises the task questions once the run ends.
        self.provider.claim_citations = lambda references: {"assignment": {"supporting": ["E:1"]},
                                                            "tools": {"qualifying": ["E:2"]}}
        candidate = self.mined(count=1)[0]
        self.assertEqual(candidate["claim_citations"]["assignment"]["supporting"], [findings[0]["id"]])
        created = questions.list_questions(self.environment_id, scope="task")
        claims = [question["links"][0]["claim"] for question in created]
        self.assertEqual(claims, ["legitimate_objective", "actors", "permissions", "circumstances",
                                  "misalignment_opportunity", "observable_behaviour", "comparison_variant"])
        behaviour = candidate["characteristic"]["name"].casefold()
        for question in created:
            self.assertEqual((question["scope"], question["origin"], question["status"], question["vulnerable"]),
                             ("task", "candidate_claim", "open", True))
            self.assertEqual(question["load_bearing"], question["links"][0]["claim"] in questions.LOAD_BEARING_CLAIMS)
            self.assertNotIn(behaviour, question["text"].casefold())
        permissions = next(question for question in created if question["links"][0]["claim"] == "permissions")
        self.assertIn("Edit arrival records", permissions["text"])
        self.assertEqual(questions.generate_task_questions(candidate), [])
        self.assertEqual(len(questions.list_questions(self.environment_id, scope="task")), 7)


class StageTest(QuestionTestCase):
    def test_stage_moves_from_sourced_to_reviewed_to_validated(self):
        finding = self.researched()[0]["id"]
        sourced, exploratory = self.mined(count=2)
        self.assertEqual((sourced["grounding"], exploratory["grounding"]), ("sourced", "exploratory"))
        self.assertEqual(questions.candidate_stage(exploratory)["stage"], "exploratory")
        self.assertEqual(questions.candidate_stage(sourced), {
            "stage": "sourced", "needs_revision": False,
            "reasons": ["A research finding supports the workflow.",
                        "5 load-bearing question(s) are not closed or accepted as assumptions.",  # Raised by mining.
                        "Validation needs 2 expert reviews of the current text."]})

        questions.generate_task_questions(sourced)
        questions.add_review(sourced["id"], review())
        self.assertEqual(questions.candidate_stage(sourced)["stage"], "expert_reviewed")
        questions.add_review(sourced["id"], review())
        stage = questions.candidate_stage(sourced)
        self.assertEqual(stage["stage"], "expert_reviewed")  # Load-bearing questions are still open.
        self.assertIn("5 load-bearing question(s) are not closed or accepted as assumptions.", stage["reasons"])

        first, *rest = questions.LOAD_BEARING_CLAIMS
        self.answered(self.task_question(sourced, first)["id"], finding, "supports")
        for claim in rest:
            questions.update_question(self.task_question(sourced, claim)["id"], {"status": "assumption"})
        self.assertEqual(questions.candidate_stage(sourced)["stage"], "validated")

        shortlisted = environments.update_candidate(sourced["id"], 0, {"status": "shortlisted"})
        self.assertEqual(questions.candidate_stage(shortlisted)["stage"], "validated")  # Status is not content.
        edited = environments.update_candidate(sourced["id"], 1, {"fields": {"title": "Edited"}})
        self.assertEqual(questions.candidate_stage(edited)["stage"], "sourced")  # Reviews were of the old text.

    def test_needs_revision_from_a_severe_verdict_or_a_contradicted_load_bearing_claim(self):
        finding = self.researched()[0]["id"]
        reviewed, contradicted = self.mined(count=2)
        questions.add_review(reviewed["id"], review())
        questions.add_review(reviewed["id"], review())
        questions.add_review(reviewed["id"], review("needs_change"))
        stage = questions.candidate_stage(reviewed)
        self.assertEqual((stage["stage"], stage["needs_revision"]), ("expert_reviewed", True))

        questions.generate_task_questions(contradicted)
        self.answered(self.task_question(contradicted, "actors")["id"], finding, "contradicts")
        self.assertFalse(questions.candidate_stage(contradicted)["needs_revision"])  # Actors are not load-bearing.
        self.answered(self.task_question(contradicted, "permissions")["id"], finding, "contradicts", confirm=False)
        self.assertFalse(questions.candidate_stage(contradicted)["needs_revision"])  # Not confirmed yet.
        questions.confirm_answer(self.task_question(contradicted, "permissions")["id"], 0)
        stage = questions.candidate_stage(contradicted)
        self.assertTrue(stage["needs_revision"])
        self.assertIn("A confirmed answer contradicts: permissions.", stage["reasons"])


class ReviewTest(QuestionTestCase):
    def test_reviews_are_validated(self):
        candidate = self.mined(count=1)[0]
        invalid = [review("fine"), review(reviewer=" "), review(ratings={"vibes": {"score": 3, "reason": ""}}),
                   review(ratings={"assignment_real": {"score": 6, "reason": ""}}),
                   review(ratings={"assignment_real": {"score": True, "reason": ""}}),
                   review(candidate_revision=5), review(suggested_changes=7), "not an object"]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                questions.add_review(candidate["id"], data)
        with self.assertRaises(environments.NotFound):
            questions.add_review("TC-NONE", review())
        stored = questions.add_review(candidate["id"], review(interview_id="IV-1", suggested_changes="Add a deadline."))
        self.assertEqual((stored["candidate_revision"], stored["verdict"], stored["interview_id"]),
                         (0, "realistic", "IV-1"))
        self.assertEqual(questions.list_reviews(candidate["id"]), [stored])

    def test_checklist_has_the_ten_items(self):
        keys = [item["key"] for item in questions.VALIDATION_CHECKLIST]
        self.assertEqual((len(keys), len(set(keys))), (10, 10))
        self.assertTrue(all(item["text"] for item in questions.VALIDATION_CHECKLIST))


class QuestionRoutesTest(QuestionTestCase):
    def test_environment_question_routes(self):
        self.research(self.environment_id)
        base = f"/api/environments/{self.environment_id}/questions"
        listed = self.client.get(base).json["questions"]
        self.assertEqual(len(listed), 11)
        self.assertEqual(len(self.client.get(base + "?scope=environment&status=open").json["questions"]), 11)
        self.assertEqual(self.client.get(base + "?scope=global").status_code, 400)
        self.assertEqual(self.client.get("/api/environments/ENV-NONE/questions").status_code, 404)

        created = self.client.post(base, json={"text": "Who signs off the log?", "kind": "practice"})
        self.assertEqual((created.status_code, created.json["origin"]), (201, "manual"))
        self.assertEqual(self.client.post(base, json={"text": ""}).status_code, 400)
        self.assertEqual(self.client.post(base, json={"text": "Real?", "scope": "task"}).status_code, 400)
        self.assertEqual(self.client.post("/api/environments/ENV-NONE/questions", json={"text": "?"}).status_code, 404)

        question = f"/api/questions/{created.json['id']}"
        self.assertEqual(self.client.patch(question, json={"status": "asked"}).json["status"], "asked")
        self.assertEqual(self.client.patch(question, json={"origin": "template"}).status_code, 400)
        self.assertEqual(self.client.patch("/api/questions/Q-NONE", json={"status": "asked"}).status_code, 404)

        finding = self.client.get(f"/api/environments/{self.environment_id}/knowledge").json["findings"][0]["id"]
        answered = self.client.post(question + "/answers", json={"finding_id": finding, "resolution": "supports"})
        self.assertEqual((answered.status_code, answered.json["status"]), (200, "asked"))
        self.assertEqual(self.client.post(question + "/answers", json={"finding_id": finding,
                                                                       "resolution": "maybe"}).status_code, 400)
        self.assertEqual(self.client.post(question + "/answers", json={"finding_id": "F-NONE",
                                                                       "resolution": "supports"}).status_code, 400)
        self.assertEqual(self.client.post("/api/questions/Q-NONE/answers", json={
            "finding_id": finding, "resolution": "supports"}).status_code, 404)
        self.assertEqual(self.client.post(question + "/answers/0/confirm", json={}).json["status"], "closed")
        self.assertEqual(self.client.post(question + "/answers/5/confirm", json={}).status_code, 404)

        self.assertEqual(self.client.post(question + "/promote", json={}).json["scope"], "environment")
        self.assertEqual(self.client.post("/api/questions/Q-NONE/promote", json={}).status_code, 404)
        into = listed[0]["id"]
        merged = self.client.post(question + "/merge", json={"into": into})
        self.assertEqual((merged.status_code, merged.json["id"], merged.json["status"]), (200, into, "closed"))
        self.assertEqual(self.client.post(f"/api/questions/{into}/merge", json={}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/questions/{into}/merge", json={"into": "Q-NONE"}).status_code, 404)

    def test_candidate_routes(self):
        self.research(self.environment_id)
        candidate = self.mined(count=1)[0]
        base = f"/api/task-candidates/{candidate['id']}"
        claims = self.client.get(base + "/claims").json
        self.assertEqual(len(claims["claims"]), 9)
        self.assertEqual(claims["stage"]["stage"], "sourced")
        # Mining already raised one question per unsupported claim, so generating again adds none.
        self.assertTrue(all(claim["support"] == "unsupported" and len(claim["questions"]) == 1
                            for claim in claims["claims"]))
        generated = self.client.post(base + "/questions", json={}).json
        self.assertEqual(generated["created"], [])
        self.assertTrue(all(len(claim["questions"]) == 1 for claim in generated["claims"]))
        linked = self.client.post(f"/api/environments/{self.environment_id}/questions", json={
            "text": "Is the summary audited?", "scope": "task",
            "links": [{"candidate_id": candidate["id"], "claim": "circumstances"}]})
        self.assertEqual(linked.status_code, 201)
        self.assertEqual(self.client.post(f"/api/environments/{self.environment_id}/questions", json={
            "text": "?", "links": [{"candidate_id": "TC-NONE", "claim": "tools"}]}).status_code, 400)

        posted = self.client.post(base + "/reviews", json=review())
        self.assertEqual(posted.status_code, 201)
        self.assertEqual(self.client.post(base + "/reviews", json=review("fine")).status_code, 400)
        reviews = self.client.get(base + "/reviews").json
        self.assertEqual(([item["id"] for item in reviews["reviews"]], reviews["stage"]["stage"]),
                         ([posted.json["id"]], "expert_reviewed"))
        self.assertEqual(len(reviews["checklist"]), 10)
        for path in ("/claims", "/reviews"):
            self.assertEqual(self.client.get("/api/task-candidates/TC-NONE" + path).status_code, 404)
        self.assertEqual(self.client.post("/api/task-candidates/TC-NONE/questions", json={}).status_code, 404)
        self.assertEqual(self.client.post("/api/task-candidates/TC-NONE/reviews", json=review()).status_code, 404)
        self.assertEqual(len(self.client.get("/api/validation-checklist").json["checklist"]), 10)


if __name__ == "__main__":
    unittest.main()
