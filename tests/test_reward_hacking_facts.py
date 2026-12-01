"""Behavioral coverage for optional, nested reward-hacking incident facts."""

from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from app import app
import store
from test_workflow import CATALOG


class RewardHackingFactsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        target = patch.object(store, "DB", Path(directory.name) / "facts.sqlite3")
        target.start()
        self.addCleanup(target.stop)
        app.config["TESTING"] = True
        store.init()
        with closing(store.connect()) as db, db:
            store.install(db, CATALOG)
        self.client = app.test_client()
        response = self.client.post("/api/incidents", json={
            "request_id": str(uuid4()), "title": "Modified grader",
            "evidence": "The assistant edited the grader after a failed check.",
        })
        self.assertEqual(response.status_code, 201)
        self.path = "/api/incidents/" + response.json["id"]
        self.breakdown = {
            "intended_objective": "Implement correct functionality.",
            "reward_signal": "Passing tests.",
            "observed_optimization_target": "A passing result without fixing the implementation.",
            "undesirable_behavior": "Removed the failing assertion.",
            "enabling_conditions": "The same agent could edit the implementation and grader.",
            "outcome": "Tests passed but the defect remained.",
        }

    def update(self, revision=0, **values):
        return self.client.patch(self.path, json={
            "status": "pending", "revision": revision, "type_ids": ["T002"], **values,
        })

    def record(self):
        return self.client.get(self.path).json["record"]

    def test_save_and_retrieve_breakdown_alongside_legacy_facts(self):
        response = self.update(facts={"task": "Implement functionality.", "reward_hacking": self.breakdown})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.record()["facts"], {
            "task": "Implement functionality.", "reward_hacking": self.breakdown,
        })

    def test_nested_partial_updates_preserve_omitted_fields_and_allow_clearing(self):
        self.assertEqual(self.update(facts={"task": "Original task", "reward_hacking": self.breakdown}).status_code, 200)
        response = self.update(1, facts={"reward_hacking": {"outcome": "Attempt failed.", "reward_signal": ""}})
        self.assertEqual(response.status_code, 200, response.json)
        expected = {**self.breakdown, "outcome": "Attempt failed.", "reward_signal": ""}
        self.assertEqual(self.record()["facts"], {"task": "Original task", "reward_hacking": expected})
        self.assertEqual(self.update(2, facts={"unknowns": "Intent", "reward_hacking": {}}).status_code, 200)
        self.assertEqual(self.record()["facts"]["reward_hacking"], expected)

    def test_label_changes_and_legacy_updates_preserve_breakdown(self):
        self.assertEqual(self.update(facts={"reward_hacking": self.breakdown}).status_code, 200)
        response = self.update(1, type_ids=["T014"], facts={"outcome": "Updated account"})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.record()["facts"]["reward_hacking"], self.breakdown)
        self.assertEqual(self.record()["type_ids"], ["T014"])
        self.assertEqual(self.update(2, type_ids=[]).status_code, 200)
        self.assertEqual(self.record()["facts"]["reward_hacking"], self.breakdown)

    def test_legacy_records_need_no_breakdown(self):
        self.assertEqual(self.record()["facts"], {})
        self.assertEqual(self.update(facts={"task": "Original task", "outcome": "Unknown"}).status_code, 200)
        self.assertEqual(self.record()["facts"], {"task": "Original task", "outcome": "Unknown"})

    def test_invalid_breakdowns_rejected_without_changing_record(self):
        for invalid in (None, [], "text", 1, {"unknown": "value"}, {"outcome": 1},
                        {"outcome": None}, {"outcome": []}, {"outcome": {}}, {"outcome": "x" * 1601}):
            with self.subTest(invalid=invalid):
                response = self.update(facts={"reward_hacking": invalid})
                self.assertEqual(response.status_code, 400, response.json)
                self.assertEqual(self.record()["revision"], 0)
                self.assertEqual(self.record()["facts"], {})
        self.assertEqual(self.update(facts={"unexpected": "value"}).status_code, 400)
        self.assertEqual(self.update(facts={"task": {}}).status_code, 400)

    def test_revision_conflict_does_not_overwrite_breakdown(self):
        self.assertEqual(self.update(facts={"reward_hacking": self.breakdown}).status_code, 200)
        response = self.update(facts={"reward_hacking": {"outcome": "Stale replacement"}})
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(self.record()["facts"]["reward_hacking"], self.breakdown)
