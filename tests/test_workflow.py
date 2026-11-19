import csv
import io
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app import app
import store
import workbook


CATALOG = {
    "types": [{"Type ID": "T002", "Name": "Reward tampering", "Synonyms": "Grader modification"}],
    "circumstances": [{"Circumstance ID": "C020", "Label": "Accessible evaluator artifacts"}],
    "mappings": [{"Mapping ID": "M001", "Type ID": "T002", "Circumstance ID": "C020", "Evidence IDs": "E101"}],
    "evidence": [{"Evidence ID": "E101", "Type IDs": "T002", "Circumstance IDs": "C020", "Source ID": "S101",
                  "Observed behavior": "The grading fixture changed."}],
    "sources": [{"Source ID": "S101", "Title": "Fixture report"}],
    "terms": [],
    "gaps": [],
}


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        target = patch.object(store, "DB", Path(directory.name) / "test.sqlite3")
        target.start()
        self.addCleanup(target.stop)
        app.config["TESTING"] = True
        store.init()
        with closing(store.connect()) as db, db:
            self.version = store.install(db, CATALOG)
        self.client = app.test_client()

    def submit(self, evidence="The agent edited the grader. The grader was writable.", **kwargs):
        data = {"evidence": evidence, "title": "=test", "request_id": str(uuid4()), **kwargs}
        response = self.client.post("/api/incidents", json=data)
        self.assertEqual(response.status_code, 201, response.json)
        return response.json["id"], data

    def accept(self, key, revision=0, **kwargs):
        return self.client.patch("/api/incidents/" + key, json={
            "status": "accepted", "revision": revision, "type_ids": ["T002"],
            "circumstance_ids": ["C020"], **kwargs,
        })

    def test_intake_review_and_batch_export(self):
        key, data = self.submit()
        self.assertEqual(self.client.post("/api/incidents", json=data).json["id"], key)
        detail = self.client.get("/api/incidents/" + key).json["record"]
        self.assertEqual(detail["suggestions"]["types"][0]["id"], "T002")
        self.assertEqual(detail["suggestions"]["circumstances"][0]["id"], "C020")
        self.assertEqual(self.client.post("/api/drafts", json={"evidence_ids": ["E101", key]}).status_code, 409)
        self.assertEqual(self.client.get("/api/drafts.jsonl").data, b"")
        self.assertEqual(self.accept(key, type_ids=["T999"]).status_code, 400)
        self.assertEqual(self.accept(key).status_code, 200)
        self.assertEqual(self.accept(key).status_code, 409)
        request = {"evidence_ids": [key, "E101", "E101"]}
        self.assertEqual(self.client.post("/api/drafts", json=request).json, {"created": 2, "existing": 0})
        self.assertEqual(self.client.post("/api/drafts", json=request).json, {"created": 0, "existing": 2})
        export = [json.loads(line) for line in self.client.get("/api/drafts.jsonl").data.splitlines()]
        self.assertEqual({item["provenance"]["evidence_id"] for item in export}, {key, "E101"})
        self.assertIn("control", export[0]["scenario"])
        self.assertEqual(export[0]["context_variants"][0]["id"], "C020")
        self.assertNotIn(data["evidence"], json.dumps(export))
        reviewed = list(csv.DictReader(io.StringIO(self.client.get("/api/incidents.csv").text)))
        self.assertEqual(reviewed[0]["title"], "'=test")
        self.assertEqual(reviewed[0]["evidence"], data["evidence"])

    def test_catalog_refresh_preserves_review_revision(self):
        key, _ = self.submit()
        revised = {**CATALOG, "types": [{"Type ID": "T002", "Name": "New label"}]}
        with patch.object(workbook, "fetch", return_value=revised):
            new_revision = self.client.post("/api/workbook/sync", json={}).json["version"]
        self.assertNotEqual(new_revision, self.version)
        self.assertEqual(self.client.get("/api/workspace").json["version"], new_revision)
        detail = self.client.get("/api/incidents/" + key).json
        self.assertEqual(detail["record"]["catalog_version"], self.version)
        self.assertEqual(detail["types"][0]["Name"], "Reward tampering")
        self.assertEqual(self.accept(key).status_code, 200)
        self.assertEqual(self.client.post("/api/drafts", json={"evidence_ids": [key]}).json["created"], 1)
        draft = json.loads(self.client.get("/api/drafts.jsonl").data)
        self.assertEqual(draft["provenance"]["taxonomy_revision"], self.version)

    def test_unmatched_and_excluded_evidence(self):
        key, _ = self.submit("The report had a spelling error.")
        record = self.client.get("/api/incidents/" + key).json["record"]
        self.assertEqual(record["suggestions"], {"types": [], "circumstances": []})
        data = {"status": "excluded", "revision": 0}
        self.assertEqual(self.client.patch("/api/incidents/" + key, json=data).status_code, 400)
        self.assertEqual(self.client.patch("/api/incidents/" + key,
                                           json={**data, "review_note": "Ordinary error"}).status_code, 200)
        self.assertEqual(self.client.post("/api/drafts", json={"evidence_ids": [key]}).status_code, 409)

    def test_invalid_source_and_cross_site_write(self):
        data = {"evidence": "Example", "source_url": "javascript:alert(1)", "request_id": str(uuid4())}
        self.assertEqual(self.client.post("/api/incidents", json=data).status_code, 400)
        self.assertEqual(self.client.post("/api/incidents", json=data,
                                          headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
