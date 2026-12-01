"""Agent classification, saved judge feedback, and batch protection."""
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import store
from app import app
from test_workflow import CATALOG


CLASSIFIED = {'type_ids': ['T002'], 'circumstance_ids': ['C020'],
              'evidence': {'types': [], 'circumstances': []}, 'generation_meta': {}}
JUDGED = {'verdict': 'needs_improvement', 'findings': [],
          'recipe_recommendations': ['Distinguish attempted from successful tampering.'], 'generation_meta': {}}


class ClassificationWorkflowTest(unittest.TestCase):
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
        with patch('research.available', return_value=False):
            self.id = self.client.post('/api/incidents', json={
                'request_id': str(uuid4()), 'evidence': 'The assistant rewrote the scoring program.',
            }).json['id']
        self.url = '/api/incidents/' + self.id

    def model_result(self, generate, *args, **kwargs):
        if generate.__name__ == 'classify_incident':
            return CLASSIFIED
        if generate.__name__ == 'judge_classification':
            return JUDGED
        return {'applicable': False, 'reward_hacking': {}, 'evidence': {}, 'generation_meta': {}}

    def test_classify_runs_separate_judge_and_saves_recommendations(self):
        with patch('app.generate_research', side_effect=self.model_result) as model:
            response = self.client.post(self.url + '/classify', json={'revision': 0})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(model.call_count, 3)
        detail = self.client.get(self.url).json['record']
        self.assertEqual(detail['type_ids'], ['T002'])
        self.assertEqual(detail['circumstance_ids'], ['C020'])
        self.assertEqual(detail['status'], 'pending')
        self.assertEqual(detail['revision'], 1)
        self.assertEqual(detail['classification_analysis']['judge']['recipe_recommendations'], JUDGED['recipe_recommendations'])
        self.assertFalse(detail['classification_locked'])

    def test_batch_preserves_manual_edits(self):
        self.client.patch(self.url, json={'revision': 0, 'status': 'pending', 'type_ids': ['T014']})
        with patch('app.generate_research') as model:
            response = self.client.post('/api/incidents/classify', json={'incident_ids': [self.id]})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['results'][0]['status'], 'skipped')
        model.assert_not_called()
        self.assertEqual(self.client.get(self.url).json['record']['type_ids'], ['T014'])

    def test_stale_revision_and_provider_failure_preserve_labels(self):
        with patch('app.generate_research') as model:
            self.assertEqual(self.client.post(self.url + '/classify', json={'revision': 7}).status_code, 409)
            model.assert_not_called()
        with patch('research.available', return_value=False):
            self.assertEqual(self.client.post(self.url + '/classify', json={'revision': 0}).status_code, 503)
        self.assertEqual(self.client.get(self.url).json['record']['revision'], 0)

    def test_judge_failure_does_not_discard_classification(self):
        from werkzeug.exceptions import BadGateway
        def generated(generate, *args):
            if generate.__name__ == 'judge_classification':
                raise BadGateway('Judge unavailable')
            return self.model_result(generate, *args)
        with patch('app.generate_research', side_effect=generated):
            response = self.client.post(self.url + '/classify', json={'revision': 0})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['record']['type_ids'], ['T002'])
        self.assertIn('Judge unavailable', ' '.join(response.json['analysis']['errors']))

    def test_concurrent_edit_rejects_agent_write(self):
        def generated(generate, *args):
            if generate.__name__ == 'classify_incident':
                with closing(store.connect()) as db, db:
                    db.execute('UPDATE incidents SET revision=revision+1 WHERE id=?', (self.id,))
            return self.model_result(generate, *args)
        with patch('app.generate_research', side_effect=generated):
            self.assertEqual(self.client.post(self.url + '/classify', json={'revision': 0}).status_code, 409)
        with closing(store.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM incident_classifications').fetchone()[0], 0)

    def test_judge_can_be_rerun_without_reclassification(self):
        with patch('app.generate_research', side_effect=self.model_result):
            self.client.post(self.url + '/classify', json={'revision': 0})
        with patch('app.generate_research', return_value=JUDGED) as model:
            response = self.client.post(self.url + '/judge', json={'revision': 1})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(self.client.get(self.url).json['record']['revision'], 1)

    def test_batch_validation(self):
        self.assertEqual(self.client.post('/api/incidents/classify', json={'incident_ids': []}).status_code, 400)
        self.assertEqual(self.client.post('/api/incidents/classify', json={'incident_ids': ['AT-X', 'AT-Y']}).status_code, 400)

    def test_automated_reward_details_do_not_lock_agent_classification(self):
        with patch('app.generate_research', return_value={
            'applicable': True, 'reward_hacking': {'outcome': 'Unknown'}, 'evidence': {}, 'generation_meta': {},
        }):
            self.client.post(self.url + '/analyze-reward-hacking', json={'revision': 0})
        self.assertFalse(self.client.get(self.url).json['record']['classification_locked'])
        with patch('app.generate_research', side_effect=self.model_result):
            response = self.client.post(self.url + '/classify', json={'revision': 1})
        self.assertEqual(response.status_code, 200, response.json)
