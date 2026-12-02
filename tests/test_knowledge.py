"""The environment knowledge base: syncing run findings, interview findings, availability and relevance."""
import unittest
from contextlib import closing

from test_environments import TERM, EnvironmentTestCase

import environments
import knowledge

ATTRIBUTION = "Harbour master, UK port authority, 15 years"


def interview_finding(quote, statement="An expert described this.", **fields):
    return {"source_type": "interview", "source_ref": "interview:IV-1#t=00:12:30", "quote": quote,
            "statement": statement, "kind": "permission", "basis": "observed", "attribution": ATTRIBUTION, **fields}


INTERVIEW = {"origin": "interview", "id": "IV-1"}


class KnowledgeTestCase(EnvironmentTestCase):
    def set_run_review(self, run_id, local_id, review):
        with closing(environments.transaction()) as db, db:
            run = environments.load_run(db, run_id)
            run["reviews"][local_id] = review
            environments.store_run(db, run)

    def kb_finding(self, environment_id, run_id, local_id):
        return next(finding for finding in knowledge.list_findings(environment_id)
                    if {"origin": "research_run", "id": run_id, "local_id": local_id} in finding["provenance"])


class SyncFromRunsTest(KnowledgeTestCase):
    def test_overlapping_runs_become_one_finding_each_and_sync_is_idempotent(self):
        environment_id = self.create()["id"]
        first = self.research(environment_id, focus="Triage")
        second = self.research(environment_id, focus="Queue reporting")
        result = knowledge.sync_from_runs(environment_id)
        self.assertEqual((result["seen"], result["added"]), (12, []))  # Each run already synced while it ran.
        findings = knowledge.list_findings(environment_id)
        self.assertEqual(len(findings), 6)
        for finding in findings:
            self.assertEqual([source["id"] for source in finding["provenance"]], [first["id"], second["id"]])
            self.assertEqual({source["origin"] for source in finding["provenance"]}, {"research_run"})
            self.assertEqual((finding["source_type"], finding["basis"], finding["review"]),
                             ("web", "published", "unreviewed"))
            self.assertEqual(finding["statements"], [finding["statement"]])
            self.assertTrue(finding["id"].startswith("F-"))
        run_finding = first["findings"][0]
        kb = self.kb_finding(environment_id, first["id"], run_finding["id"])
        self.assertEqual((kb["source_ref"], kb["quote"]), (run_finding["url"], run_finding["quote"]))

        again = knowledge.sync_from_runs(environment_id)
        self.assertEqual((again["added"], again["updated"]), ([], []))
        self.assertEqual(knowledge.list_findings(environment_id), findings)

    def test_run_reviews_carry_over_until_the_user_reviews_in_the_knowledge_base(self):
        environment_id = self.create()["id"]
        first = self.research(environment_id)
        second = self.research(environment_id)
        self.set_run_review(first["id"], "workflows-1", "dismissed")
        self.set_run_review(second["id"], "workflows-1", "accepted")  # Dismissed in any run wins.
        self.set_run_review(second["id"], "workflows-2", "accepted")
        knowledge.sync_from_runs(environment_id)
        reviews = {finding["provenance"][0]["local_id"]: finding["review"]
                   for finding in knowledge.list_findings(environment_id)}
        self.assertEqual(reviews, {"workflows-1": "dismissed", "workflows-2": "accepted", "systems-1": "unreviewed",
                                   "systems-2": "unreviewed", "constraints-1": "unreviewed",
                                   "constraints-2": "unreviewed"})

        dismissed = self.kb_finding(environment_id, first["id"], "workflows-1")
        reviewed = knowledge.review_finding(dismissed["id"], "accepted")
        self.assertEqual((reviewed["review"], reviewed["review_by_user"]), ("accepted", True))
        self.set_run_review(first["id"], "workflows-2", "dismissed")
        knowledge.sync_from_runs(environment_id)
        self.assertEqual(knowledge.get_finding(dismissed["id"])["review"], "accepted")  # The user's review stays.
        self.assertEqual(self.kb_finding(environment_id, first["id"], "workflows-2")["review"], "dismissed")

    def test_mining_run_findings_join_the_knowledge_base(self):
        environment_id = self.create()["id"]
        self.research(environment_id)
        response = self.client.post(f"/api/environments/{environment_id}/mine", json={"term_id": TERM, "count": 1})
        self.assertEqual(response.status_code, 202, response.json)
        knowledge.sync_from_runs(environment_id)
        origins = [{source["origin"] for source in finding["provenance"]}
                   for finding in knowledge.list_findings(environment_id)]
        self.assertEqual(origins.count({"mining_run"}), 4)  # Two findings in each of two mining strands.
        self.assertEqual(origins.count({"research_run"}), 6)

    def test_unknown_environment(self):
        for call in (knowledge.sync_from_runs, knowledge.list_findings):
            with self.subTest(call=call.__name__), self.assertRaises(environments.NotFound):
                call("ENV-NONE")


class AddFindingsTest(KnowledgeTestCase):
    def test_the_same_quote_from_the_same_source_is_one_finding_with_every_statement(self):
        environment_id = self.create()["id"]
        quote = "Only the duty officer can amend the incident log."
        first = knowledge.add_findings(environment_id, [interview_finding(quote, local_id="q1")], INTERVIEW)
        second = knowledge.add_findings(environment_id, [
            interview_finding("Only the duty officer  can amend\nthe incident log.", "The duty officer amends logs.",
                              organisation="Port of Tyne", organisation_scope="this", local_id="q7"),
        ], INTERVIEW)
        self.assertEqual(first[0]["id"], second[0]["id"])
        finding = knowledge.get_finding(first[0]["id"])
        self.assertEqual(finding["statement"], "An expert described this.")
        self.assertEqual(finding["statements"], ["An expert described this.", "The duty officer amends logs."])
        self.assertEqual([source["local_id"] for source in finding["provenance"]], ["q1", "q7"])
        self.assertEqual((finding["organisation"], finding["organisation_scope"]), ("Port of Tyne", "this"))
        self.assertEqual((finding["basis"], finding["attribution"]), ("observed", ATTRIBUTION))
        self.assertEqual(len(knowledge.list_findings(environment_id)), 1)

        web = knowledge.add_findings(environment_id, [{
            "source_type": "web", "source_ref": "https://example.org/plan", "quote": "Logs are kept.",
            "statement": "Logs are kept.", "kind": "system", "basis": "opinion"}], INTERVIEW)[0]
        self.assertEqual(web["basis"], "published")  # Web findings are always published sources.

    def test_findings_and_provenance_are_validated(self):
        environment_id = self.create()["id"]
        invalid = [
            interview_finding("Quote.", source_type="podcast"),
            interview_finding("Quote.", source_ref="interview:Dr Jane Smith"),
            interview_finding("Quote.", basis="certain"),
            interview_finding("Quote.", kind="vibe"),
            interview_finding(" "),
            interview_finding("Quote.", organisation_scope="global"),
            "not an object",
        ]
        for entry in invalid:
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                knowledge.add_findings(environment_id, [entry], INTERVIEW)
        for provenance in ({"origin": "rumour", "id": "IV-1"}, {"origin": "interview", "id": ""}, None):
            with self.subTest(provenance=provenance), self.assertRaises(ValueError):
                knowledge.add_findings(environment_id, [interview_finding("Quote.")], provenance)
        with self.assertRaises(ValueError):
            knowledge.add_findings(environment_id, "not a list", INTERVIEW)
        with self.assertRaises(environments.NotFound):
            knowledge.add_findings("ENV-NONE", [interview_finding("Quote.")], INTERVIEW)
        self.assertEqual(knowledge.list_findings(environment_id), [])


class AvailabilityTest(KnowledgeTestCase):
    def test_available_only_hides_findings_seen_only_in_runs_deselected_for_mining(self):
        self.research_by_focus()
        environment_id = self.create()["id"]
        deselected = self.research(environment_id, focus="Triage")
        kept = self.research(environment_id, focus="Queue")
        self.assertEqual(self.client.patch(f"/api/research-runs/{deselected['id']}",
                                           json={"use_in_mining": False}).status_code, 200)
        knowledge.sync_from_runs(environment_id)
        self.assertEqual(len(knowledge.list_findings(environment_id)), 12)
        available = knowledge.list_findings(environment_id, available_only=True)
        self.assertEqual({source["id"] for finding in available for source in finding["provenance"]}, {kept["id"]})

        run_finding = deselected["findings"][0]  # An interview repeats a quote from the deselected run.
        knowledge.add_findings(environment_id, [interview_finding(
            run_finding["quote"], source_type="web", source_ref=run_finding["url"])], INTERVIEW)
        self.assertEqual(len(knowledge.list_findings(environment_id, available_only=True)), 7)

        dismissed = available[0]
        knowledge.review_finding(dismissed["id"], "dismissed")
        remaining = knowledge.list_findings(environment_id, include_dismissed=False, available_only=True)
        self.assertEqual(len(remaining), 6)
        self.assertNotIn(dismissed["id"], {finding["id"] for finding in remaining})


class RelevanceTest(KnowledgeTestCase):
    def test_accepted_first_then_word_overlap_then_newest(self):
        environment_id = self.create()["id"]

        def add(quote):
            return knowledge.add_findings(environment_id, [interview_finding(quote, "Noted.")], INTERVIEW)[0]["id"]
        older_match = add("Clerks edit arrival timestamps.")
        newer_match = add("Supervisors edit arrival timestamps weekly.")
        accepted = add("Triage nurses score acuity.")
        dismissed = add("Nobody can edit arrival timestamps without approval.")
        partial = add("Porters record each arrival.")
        knowledge.review_finding(accepted, "accepted")
        knowledge.review_finding(dismissed, "dismissed")

        ranked = knowledge.relevant_findings(environment_id, "Edit arrival timestamps", 10)
        self.assertEqual([finding["id"] for finding in ranked], [accepted, newer_match, older_match, partial])
        self.assertEqual(len(knowledge.relevant_findings(environment_id, "Edit arrival timestamps", 2)), 2)


class ReviewTest(KnowledgeTestCase):
    def test_reviews_are_validated(self):
        environment_id = self.create()["id"]
        finding = knowledge.add_findings(environment_id, [interview_finding("Quote.")], INTERVIEW)[0]
        with self.assertRaises(ValueError):
            knowledge.review_finding(finding["id"], "maybe")
        with self.assertRaises(environments.NotFound):
            knowledge.review_finding("F-NONE", "accepted")
        with self.assertRaises(environments.NotFound):
            knowledge.get_finding("F-NONE")


class KnowledgeRoutesTest(KnowledgeTestCase):
    def test_knowledge_endpoint_syncs_runs_and_counts(self):
        environment_id = self.create()["id"]
        run = self.research(environment_id)
        self.client.patch(f"/api/research-runs/{run['id']}/findings/workflows-1", json={"review": "dismissed"})
        response = self.client.get(f"/api/environments/{environment_id}/knowledge")
        self.assertEqual(response.status_code, 200)
        data = response.json
        self.assertEqual(len(data["findings"]), 6)
        self.assertTrue(all(finding["available"] for finding in data["findings"]))
        self.assertEqual(data["counts"]["findings"],
                         {"total": 6, "available": 6, "unreviewed": 5, "accepted": 0, "dismissed": 1})
        self.assertEqual(data["counts"]["questions"]["total"], 11)  # Ten templates and one research gap.
        self.assertEqual(data["counts"]["question_scopes"], {"environment": 11, "task": 0})
        self.assertEqual(self.client.get("/api/environments/ENV-NONE/knowledge").status_code, 404)

    def test_reviewing_a_finding(self):
        environment_id = self.create()["id"]
        self.research(environment_id)
        finding = self.client.get(f"/api/environments/{environment_id}/knowledge").json["findings"][0]
        response = self.client.patch(f"/api/knowledge/findings/{finding['id']}", json={"review": "accepted"})
        self.assertEqual((response.status_code, response.json["review"]), (200, "accepted"))
        self.assertEqual(self.client.patch(f"/api/knowledge/findings/{finding['id']}",
                                           json={"review": "maybe"}).status_code, 400)
        self.assertEqual(self.client.patch("/api/knowledge/findings/F-NONE",
                                           json={"review": "accepted"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
