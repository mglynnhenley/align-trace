"""Existing untouched incidents acquire their stored, valid suggested labels."""

from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import store

CATALOG = {'types': [{'Type ID': 'T002'}], 'circumstances': [{'Circumstance ID': 'C020'}]}
SUGGESTIONS = {'types': [{'id': 'T002'}], 'circumstances': [{'id': 'C020'}]}


class ClassificationBackfillTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        target = patch.object(store, 'DB', Path(directory.name) / 'backfill.sqlite3')
        target.start()
        self.addCleanup(target.stop)
        store.init()
        with closing(store.connect()) as db, db:
            self.version = store.install(db, CATALOG)

    def insert(self, id_, status='pending', revision=0, types=None, circumstances=None, suggestions=None):
        with closing(store.connect()) as db, db:
            db.execute('''INSERT INTO incidents
                       (id, request_id, title, evidence, source_url, context, suggestions,
                        type_ids, circumstance_ids, status, revision, catalog_version, created_at, updated_at)
                       VALUES (?, ?, '', '', '', '', ?, ?, ?, ?, ?, ?, 'created', 'updated')''',
                       (id_, id_, json.dumps(SUGGESTIONS if suggestions is None else suggestions),
                        json.dumps(types or []), json.dumps(circumstances or []), status, revision, self.version))

    def rows(self):
        with closing(store.connect()) as db:
            return {row['id']: dict(row) for row in db.execute('SELECT * FROM incidents')}

    def test_untouched_incident_is_backfilled_without_review_or_revision_change(self):
        self.insert('untouched')
        store.init()
        row = self.rows()['untouched']
        self.assertEqual(json.loads(row['type_ids']), ['T002'])
        self.assertEqual(json.loads(row['circumstance_ids']), ['C020'])
        self.assertEqual((row['status'], row['revision'], row['updated_at']), ('pending', 0, 'updated'))
        self.assertEqual(json.loads(row['suggestions']), SUGGESTIONS)
        before = self.rows()
        store.init()
        self.assertEqual(self.rows(), before)

    def test_manual_and_nonempty_classifications_are_preserved(self):
        self.insert('edited', revision=1)
        self.insert('accepted', status='accepted')
        self.insert('excluded', status='excluded')
        self.insert('type', types=['T014'])
        self.insert('circumstance', circumstances=['C001'])
        before = self.rows()
        store.init()
        self.assertEqual(self.rows(), before)

    def test_validation_uses_incident_catalog_and_deduplicates_suggestions(self):
        self.insert('old', suggestions={
            'types': [{'id': 'T002'}, {'id': 'T002'}, {'id': 'T999'}, {'id': 3}, {}, None],
            'circumstances': [{'id': 'C020'}, {'id': 'C999'}],
        })
        with closing(store.connect()) as db, db:
            store.install(db, {'types': [{'Type ID': 'T999'}], 'circumstances': [{'Circumstance ID': 'C999'}]})
        store.init()
        row = self.rows()['old']
        self.assertEqual(json.loads(row['type_ids']), ['T002'])
        self.assertEqual(json.loads(row['circumstance_ids']), ['C020'])

    def test_empty_and_malformed_suggestions_are_not_guessed(self):
        for id_, suggestions in [('empty', {}), ('null', None), ('list', []),
                                 ('bad', {'types': 'T002', 'circumstances': [{'id': 'C999'}]})]:
            self.insert(id_, suggestions=suggestions if suggestions is not None else {})
        with closing(store.connect()) as db, db:
            db.execute("UPDATE incidents SET suggestions='null' WHERE id='null'")
        before = self.rows()
        store.init()
        self.assertEqual(self.rows(), before)
