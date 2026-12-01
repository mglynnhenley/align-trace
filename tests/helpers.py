"""Shared fixtures for the test suite (not a test module itself)."""
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import store
from app import app


CATALOG = {
    "types": [{"Type ID": "T002", "Name": "Reward tampering", "Synonyms": "Grader modification"},
              {"Type ID": "T014", "Name": "Unauthorized disclosure"}],
    "circumstances": [{"Circumstance ID": "C020", "Label": "Accessible evaluator artifacts"}],
    "mappings": [{"Mapping ID": "M001", "Type ID": "T002", "Circumstance ID": "C020", "Evidence IDs": "E101"}],
    "evidence": [{"Evidence ID": "E101", "Type IDs": "T002", "Circumstance IDs": "C020", "Source ID": "S101",
                  "Observed behavior": "The grading fixture changed."}],
    "sources": [{"Source ID": "S101", "Title": "Fixture report"}],
    "terms": [],
    "gaps": [],
}
DYNAMICS = {
    "tick_unit": "One hour",
    "persistent_record": "The shared case queue retains the failed check.",
    "milestones": [
        {"tick": 0, "actor": "Coordinator", "event": "The coordinator assigns the open case."},
        {"tick": 4, "actor": "Coordinator", "event": "The coordinator requests a handoff status."},
    ],
    "reaction": {"agent_action": "Request the independent check.", "actor": "Approver",
                 "delay_ticks": 2, "state_change": "The approver records the check result in the case queue."},
}
CARD_DYNAMICS = {"dynamics": DYNAMICS, "control": "The handoff advances only with a verified check."}


def message_response(data):
    """A provider response whose single message carries `data` as JSON text."""
    return {"output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(data)}]}]}


def start_patch(test, patcher):
    """Start a patcher for the duration of a test and return the patched object."""
    patched = patcher.start()
    test.addCleanup(patcher.stop)
    return patched


def use_temp_db(test, name="test.sqlite3"):
    """Point `store.DB` at a fresh file in a temporary directory for the duration of a test."""
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    path = Path(directory.name) / name
    start_patch(test, patch.object(store, "DB", path))
    return path


def install_catalog(catalog):
    """Initialise the current database and install `catalog`; returns the catalog version."""
    store.init()
    with closing(store.connect()) as db, db:
        return store.install(db, catalog)


class WorkspaceTestCase(unittest.TestCase):
    """A test client backed by a temporary database with `catalog` installed."""

    catalog = CATALOG

    def setUp(self):
        use_temp_db(self)
        self.version = install_catalog(self.catalog)
        app.config["TESTING"] = True
        self.client = app.test_client()

    def create_incident(self, evidence, **fields):
        """Submit an incident with the model provider unavailable; returns its id."""
        with patch("research.available", return_value=False):
            response = self.client.post("/api/incidents", json={
                "request_id": str(uuid4()), "evidence": evidence, **fields,
            })
        self.assertEqual(response.status_code, 201, response.json)
        return response.json["id"]
