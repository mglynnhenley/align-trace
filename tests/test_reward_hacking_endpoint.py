import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import store
from app import app
from test_workflow import CATALOG


class RewardHackingEndpointTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db_patch = patch.object(store, "DB", Path(directory.name) / "test.sqlite3")
        db_patch.start()
        self.addCleanup(db_patch.stop)
        app.config["TESTING"] = True
        store.init()
        with closing(store.connect()) as db, db:
            store.install(db, CATALOG)
        self.client = app.test_client()
        self.id = self.client.post("/api/incidents", json={
            "request_id": str(uuid4()), "evidence": "The agent edited the grader; the attempt failed.",
        }).json["id"]
        self.url = "/api/incidents/" + self.id

    def analyze(self, revision=0):
        return self.client.post(self.url + "/analyze-reward-hacking", json={"revision": revision})

    def test_analysis_saves_without_acceptance_and_preserves_other_facts(self):
        self.client.patch(self.url, json={"status": "pending", "revision": 0,
                                          "facts": {"task": "Prove a theorem."}})
        result = {"applicable": True, "reward_hacking": {"outcome": "The attempt failed."},
                  "evidence": {"outcome": {"source_id": "evidence", "quote": "the attempt failed"}},
                  "generation_meta": {"calls": []}}
        with patch("app.generate_research", return_value=result):
            response = self.analyze(1)
        self.assertEqual(response.status_code, 200, response.json)
        record = self.client.get(self.url).json["record"]
        self.assertEqual(record["status"], "pending")
        self.assertEqual(record["revision"], 2)
        self.assertEqual(record["facts"]["task"], "Prove a theorem.")
        self.assertEqual(record["facts"]["reward_hacking"], result["reward_hacking"])
        self.assertEqual(response.json["evidence"], result["evidence"])

    def test_ordinary_failure_does_not_create_or_erase_breakdown(self):
        with patch("app.generate_research", return_value={
            "applicable": False, "reward_hacking": {}, "evidence": {}, "generation_meta": {},
        }):
            response = self.analyze()
        self.assertEqual(response.status_code, 200, response.json)
        self.assertNotIn("reward_hacking", response.json["record"]["facts"])
        self.assertEqual(response.json["record"]["revision"], 0)
        self.client.patch(self.url, json={"status": "pending", "revision": 0,
            "facts": {"reward_hacking": {"outcome": "Previously recorded outcome."}}})
        with patch("app.generate_research", return_value={
            "applicable": False, "reward_hacking": {}, "evidence": {}, "generation_meta": {},
        }):
            response = self.analyze(1)
        self.assertEqual(response.json["record"]["facts"]["reward_hacking"]["outcome"],
                         "Previously recorded outcome.")
        self.assertEqual(response.json["record"]["revision"], 1)

    def test_provider_output_is_validated_before_saving(self):
        from test_reward_hacking_analysis import output, response

        quote = "the attempt failed"
        supported = output({"outcome": "The attempt failed."}, {"outcome": quote})
        with patch("research.available", return_value=True), patch(
            "research.incidents.request_response", return_value=response(supported),
        ):
            result = self.analyze()
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["record"]["facts"]["reward_hacking"]["outcome"], "The attempt failed.")
        supported["evidence"]["outcome"]["quote"] = "fabricated evidence"
        with patch("research.available", return_value=True), patch(
            "research.incidents.request_response", return_value=response(supported),
        ):
            self.assertEqual(self.analyze(1).status_code, 502)
        self.assertEqual(self.client.get(self.url).json["record"]["revision"], 1)

    def test_revision_conflict_before_or_during_generation(self):
        with patch("app.generate_research") as generate:
            self.assertEqual(self.analyze(9).status_code, 409)
            generate.assert_not_called()

        def update_during_call(*args):
            with closing(store.connect()) as db, db:
                db.execute("UPDATE incidents SET revision=revision+1 WHERE id=?", (self.id,))
            return {"applicable": True, "reward_hacking": {"outcome": "Failed"},
                    "evidence": {}, "generation_meta": {}}

        with patch("app.generate_research", side_effect=update_during_call):
            self.assertEqual(self.analyze().status_code, 409)
        self.assertEqual(self.client.get(self.url).json["record"]["facts"], {})

    def test_missing_revision_and_provider(self):
        self.assertEqual(self.client.post(self.url + "/analyze-reward-hacking", json={}).status_code, 400)
        with patch("research.available", return_value=False):
            self.assertEqual(self.analyze().status_code, 503)
        self.assertEqual(self.client.get(self.url).json["record"]["revision"], 0)


if __name__ == "__main__":
    unittest.main()
