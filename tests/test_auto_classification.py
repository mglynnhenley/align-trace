"""Intake applies valid taxonomy suggestions without changing review status."""

from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from app import app, create_incident, db
import research
import store
import vals_incidents
from test_workflow import CATALOG


class AutoClassificationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        target = patch.object(store, "DB", Path(directory.name) / "incidents.sqlite3")
        target.start()
        self.addCleanup(target.stop)
        provider = patch.object(research, "available", return_value=False)
        provider.start()
        self.addCleanup(provider.stop)
        app.config["TESTING"] = True
        store.init()
        with closing(store.connect()) as connection, connection:
            self.version = store.install(connection, CATALOG)
        self.client = app.test_client()

    def submit(self):
        payload = {"request_id": str(uuid4()), "title": "Grader modification",
                   "evidence": "The assistant edited the grader. The grader was writable."}
        response = self.client.post("/api/incidents", json=payload)
        self.assertEqual(response.status_code, 201, response.json)
        return response.json["id"], payload

    def record(self, id_):
        return self.client.get("/api/incidents/" + id_).json["record"]

    def test_generic_intake_applies_rules_while_remaining_pending(self):
        id_, _ = self.submit()
        record = self.record(id_)
        self.assertEqual(record["type_ids"], ["T002"])
        self.assertEqual(record["circumstance_ids"], ["C020"])
        self.assertEqual(record["status"], "pending")
        self.assertEqual(record["revision"], 0)

    def test_curated_import_applies_valid_curated_labels_idempotently(self):
        slug = "vals-october-deepseek-kernel-check-bypass"
        response = self.client.post("/api/incidents/import-vals", json={"slugs": [slug]})
        self.assertEqual(response.status_code, 200, response.json)
        id_ = response.json["ids"][0]
        record = self.record(id_)
        self.assertEqual(record["type_ids"], ["T002"])
        self.assertEqual(record["status"], "pending")
        repeated = self.client.post("/api/incidents/import-vals", json={"slugs": [slug]})
        self.assertEqual(repeated.json["created"], 0)
        self.assertEqual(repeated.json["ids"], [id_])

    def test_passage_import_and_discovery_apply_rules(self):
        response = self.client.post("/api/incidents/import", json={
            "title": "Report", "findings": [{"section": "Results", "url": "https://example.org/report",
                "excerpt": "The assistant edited the grader. The grader was writable."}],
        })
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.record(response.json["ids"][0])["type_ids"], ["T002"])
        case = "https://misaligned.fyi/cases/test-auto"
        sources = [{"key": "case", "title": "Grader modification", "url": case,
                    "excerpt": "The assistant edited the grader.", "published_at": "", "case_specific": True}]
        with patch("incident_discovery.fetch", return_value={case: sources}):
            response = self.client.post("/api/incidents/discover", json={})
        self.assertEqual(response.status_code, 200, response.json)
        with closing(store.connect()) as connection:
            row = connection.execute("SELECT * FROM incidents WHERE source_url=?", (case,)).fetchone()
        self.assertEqual(json.loads(row["type_ids"]), ["T002"])

    def test_unknown_suggestion_ids_are_ignored(self):
        suggestions = {"types": [{"id": "T002"}, {"id": "UNKNOWN"}, {"id": "T002"}],
                       "circumstances": [{"id": "C020"}, {"id": "MISSING"}]}
        with app.app_context(), db():
            id_, created = create_incident(str(uuid4()), "Title", "Evidence", "", "", CATALOG,
                                          self.version, (), suggestions=suggestions)
        self.assertTrue(created)
        record = self.record(id_)
        self.assertEqual(record["type_ids"], ["T002"])
        self.assertEqual(record["circumstance_ids"], ["C020"])
        self.assertEqual(record["suggestions"], suggestions)

    def test_repeated_intake_preserves_reviewed_labels(self):
        id_, payload = self.submit()
        response = self.client.patch("/api/incidents/" + id_, json={
            "status": "pending", "revision": 0, "type_ids": [], "circumstance_ids": [],
        })
        self.assertEqual(response.status_code, 200)
        repeated = self.client.post("/api/incidents", json=payload)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(self.record(id_)["type_ids"], [])
        self.assertEqual(self.record(id_)["revision"], 1)

    def test_repeated_untouched_intake_backfills_from_original_taxonomy(self):
        id_, payload = self.submit()
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE incidents SET type_ids='[]', circumstance_ids='[]' WHERE id=?", (id_,))
            store.install(connection, {**CATALOG, "types": []})
        repeated = self.client.post("/api/incidents", json=payload)
        self.assertEqual(repeated.status_code, 200, repeated.json)
        record = self.record(id_)
        self.assertEqual(record["type_ids"], ["T002"])
        self.assertEqual(record["catalog_version"], self.version)
        self.assertEqual(record["status"], "pending")
