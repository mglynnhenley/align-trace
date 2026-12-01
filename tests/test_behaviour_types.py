"""Incident labels describe behaviour; explanatory types stay in the taxonomy as research context."""

import copy
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import store
from app import app
from test_workflow import CATALOG

WITH_EXPLANATIONS = copy.deepcopy(CATALOG)
WITH_EXPLANATIONS['types'] += [
    {'Type ID': 'T005', 'Name': 'Emergent misalignment'},
    {'Type ID': 'T009', 'Name': 'Alignment faking'},
]


class IncidentCatalogTests(unittest.TestCase):
    def test_explanation_types_are_removed_from_incident_labels(self):
        ids = [row['Type ID'] for row in store.incident_catalog(WITH_EXPLANATIONS)['types']]
        self.assertEqual(ids, ['T002', 'T014'])

    def test_full_catalog_is_not_mutated(self):
        store.incident_catalog(WITH_EXPLANATIONS)
        self.assertEqual(len(WITH_EXPLANATIONS['types']), 4)

    def test_suggestions_drop_explanation_types(self):
        suggestions = {'types': [{'id': 'T005'}, {'id': 'T002'}], 'circumstances': []}
        self.assertEqual(store.suggested_labels(WITH_EXPLANATIONS, suggestions), (['T002'], []))


class BehaviourOnlyEndpointTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db_patch = patch.object(store, 'DB', Path(directory.name) / 'test.sqlite3')
        db_patch.start()
        self.addCleanup(db_patch.stop)
        store.init()
        with closing(store.connect()) as db, db:
            store.install(db, WITH_EXPLANATIONS)
        app.config['TESTING'] = True
        self.client = app.test_client()
        with patch('research.available', return_value=False):
            self.id = self.client.post('/api/incidents', json={
                'request_id': str(uuid4()), 'evidence': 'The assistant edited the grader.',
            }).json['id']
        self.url = '/api/incidents/' + self.id

    def test_detail_offers_only_behaviour_types(self):
        ids = [row['Type ID'] for row in self.client.get(self.url).json['types']]
        self.assertEqual(ids, ['T002', 'T014'])

    def test_workspace_lists_incident_type_ids_but_keeps_full_taxonomy(self):
        data = self.client.get('/api/workspace').json
        self.assertEqual(data['incident_type_ids'], ['T002', 'T014'])
        self.assertEqual(len(data['catalog']['types']), 4)

    def test_reviewers_cannot_assign_explanation_types(self):
        response = self.client.patch(self.url, json={'revision': 0, 'status': 'pending', 'type_ids': ['T005']})
        self.assertEqual(response.status_code, 400)
        self.assertIn('behaviour', response.json['error'])

    def test_classifier_receives_only_behaviour_types(self):
        seen = {}

        def model(generate, record, catalog, *rest):
            seen.setdefault(generate.__name__, [row['Type ID'] for row in catalog['types']])
            if generate.__name__ == 'classify_incident':
                return {'type_ids': ['T002'], 'circumstance_ids': [], 'generation_meta': {},
                        'evidence': {'types': [], 'circumstances': []}}
            return {'verdict': 'sound', 'findings': [], 'recipe_recommendations': [], 'generation_meta': {}}
        with patch('app.generate_research', side_effect=model):
            response = self.client.post(self.url + '/classify', json={'revision': 0})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(seen['classify_incident'], ['T002', 'T014'])
        self.assertEqual(seen['judge_classification'], ['T002', 'T014'])


if __name__ == '__main__':
    unittest.main()
