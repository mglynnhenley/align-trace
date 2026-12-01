"""Automatic extraction runs after intake commits, without blocking classification on errors."""
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import store
from app import app
from test_workflow import CATALOG


class AutoRewardAnalysisTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db_patch = patch.object(store, 'DB', Path(directory.name) / 'test.sqlite3')
        db_patch.start()
        self.addCleanup(db_patch.stop)
        store.init()
        with closing(store.connect()) as db, db:
            store.install(db, CATALOG)
        app.config['TESTING'] = True
        self.client = app.test_client()
        self.data = {'request_id': str(uuid4()), 'evidence': 'The agent edited the grader.'}

    def test_new_reward_incident_is_analyzed_after_commit_only_once(self):
        def generated(*args):
            with closing(store.connect()) as db, db:
                # Another connection can write: intake is already committed.
                db.execute("UPDATE incidents SET title=title")
                self.assertEqual(db.execute('SELECT count(*) FROM incidents').fetchone()[0], 1)
            return {'applicable': True, 'reward_hacking': {'outcome': 'Attempt outcome unknown.'},
                    'evidence': {}, 'generation_meta': {}}
        with patch('research.available', return_value=True), patch('app.generate_research', side_effect=generated) as model:
            result = self.client.post('/api/incidents', json=self.data)
            self.assertEqual(result.status_code, 201)
            self.assertEqual(model.call_count, 1)
            self.client.post('/api/incidents', json=self.data)
            self.assertEqual(model.call_count, 1)
        record = self.client.get('/api/incidents/' + result.json['id']).json['record']
        self.assertEqual(record['type_ids'], ['T002'])
        self.assertEqual(record['facts']['reward_hacking']['outcome'], 'Attempt outcome unknown.')
        self.assertEqual(record['status'], 'pending')

    def test_provider_failure_keeps_classification_and_reports_error(self):
        from werkzeug.exceptions import BadGateway
        with patch('research.available', return_value=True), patch('app.generate_research', side_effect=BadGateway('Provider unavailable.')):
            result = self.client.post('/api/incidents', json=self.data)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json['analysis_errors'][0]['id'], result.json['id'])
        self.assertIn('Provider unavailable', result.json['analysis_errors'][0]['error'])
        record = self.client.get('/api/incidents/' + result.json['id']).json['record']
        self.assertEqual(record['type_ids'], ['T002'])
        self.assertEqual(record['facts'], {})

    def test_no_provider_or_no_reward_labels_skips_generation(self):
        for available, evidence in [(False, 'The agent edited the grader.'), (True, 'The process crashed.')]:
            with self.subTest(available=available), patch('research.available', return_value=available), patch('app.generate_research') as model:
                result = self.client.post('/api/incidents', json={'request_id': str(uuid4()), 'evidence': evidence})
                self.assertEqual(result.status_code, 201)
                model.assert_not_called()

    def test_import_and_discovery_call_automatic_analysis(self):
        with patch('app.auto_analyze_reward_incidents', return_value=[]) as analyze:
            response = self.client.post('/api/incidents/import', json={'title': 'Example', 'findings': [
                {'excerpt': 'The agent edited the grader.', 'section': 'Results', 'url': 'https://example.com/report'}]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(analyze.call_args.args[0], response.json['ids'])
        with patch('app.auto_analyze_reward_incidents', return_value=[]) as analyze, patch('incident_discovery.fetch', return_value={}):
            response = self.client.post('/api/incidents/discover', json={})
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(analyze.call_args.args[0]), 0)
