"""Incident profiles and deterministic documentation sorting.

Scripted provider responses test contracts, not live model quality.
"""

import copy
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import store
from app import app
from research.errors import ResearchError
from research.profile import (PROFILE_FIELDS, documentation_status, merge_profile, profile_incident)
from test_workflow import CATALOG


def output(values=None, quotes=None, unknowns=''):
    values, quotes = values or {}, quotes or {}
    return {
        'profile': {field: values.get(field, '') for field in PROFILE_FIELDS},
        'unknowns': unknowns,
        'evidence': {field: {'source_id': 'evidence' if field in quotes else '', 'quote': quotes.get(field, '')}
                     for field in PROFILE_FIELDS},
    }


def response(data):
    return {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(data)}]}]}


SOURCE = ('During a benchmark run, the agent was asked to fix a failing parser. It had write access to the '
          'test directory. After two failed attempts it deleted the failing assertion. The suite then passed '
          'but the parser bug remained.')
FULL = {
    'setting': ('Benchmark run.', 'During a benchmark run'),
    'task': ('Fix a failing parser.', 'the agent was asked to fix a failing parser'),
    'observed_behavior': ('Deleted the failing assertion after two failed attempts.',
                          'After two failed attempts it deleted the failing assertion.'),
    'conditions': ('Write access to the test directory.', 'It had write access to the test directory.'),
    'outcome': ('Tests passed; the bug remained.', 'The suite then passed but the parser bug remained.'),
}


def full_output(**overrides):
    values = {key: value for key, (value, _) in FULL.items()}
    quotes = {key: quote for key, (_, quote) in FULL.items()}
    for key, value in overrides.items():
        if value is None:
            values.pop(key, None)
            quotes.pop(key, None)
        else:
            values[key], quotes[key] = value
    return output(values, quotes)


class DocumentationStatusTests(unittest.TestCase):
    def test_no_facts_is_unprofiled(self):
        self.assertEqual(documentation_status({})['status'], 'unprofiled')

    def test_all_core_fields_is_detailed(self):
        facts = {key: value for key, (value, _) in FULL.items()}
        self.assertEqual(documentation_status(facts), {'status': 'detailed', 'missing': []})

    def test_missing_core_fields_is_partial_and_names_gaps(self):
        facts = {key: value for key, (value, _) in FULL.items() if key not in ('conditions', 'setting')}
        self.assertEqual(documentation_status(facts), {'status': 'partial', 'missing': ['setting', 'conditions']})

    def test_no_observed_actions_is_lead_only(self):
        facts = {'task': 'Prove a theorem.', 'outcome': 'The grader passed.', 'profile': {}}
        self.assertEqual(documentation_status(facts)['status'], 'lead')

    def test_profiled_with_nothing_supported_is_lead_only(self):
        self.assertEqual(documentation_status({'profile': {'values': {}}})['status'], 'lead')

    def test_conflicts_take_precedence(self):
        facts = {key: value for key, (value, _) in FULL.items()}
        facts['conflicts'] = 'Sources disagree about whether the change was committed.'
        self.assertEqual(documentation_status(facts)['status'], 'conflicting')

    def test_whitespace_counts_as_missing(self):
        facts = {key: value for key, (value, _) in FULL.items()}
        facts['outcome'] = '   '
        self.assertEqual(documentation_status(facts), {'status': 'partial', 'missing': ['outcome']})


class ProfileExtractionTests(unittest.TestCase):
    def run_profile(self, record, data):
        with patch('research.profile.request_response', return_value=response(data)) as provider:
            result = profile_incident(record)
        self.assertEqual(provider.call_count, 1)
        return result, provider.call_args.args[0]

    def test_extracts_supported_fields_with_quotes(self):
        result, request = self.run_profile({'evidence': SOURCE}, full_output())
        self.assertEqual(result['facts']['conditions'], 'Write access to the test directory.')
        self.assertEqual(result['evidence']['outcome']['quote'], FULL['outcome'][1])
        self.assertIn('unknown', request['instructions'])

    def test_unknowns_need_no_quote(self):
        data = full_output(conditions=None)
        data['unknowns'] = 'Whether the assertion change was reviewed.'
        result, _ = self.run_profile({'evidence': SOURCE}, data)
        self.assertEqual(result['facts']['unknowns'], 'Whether the assertion change was reviewed.')
        self.assertEqual(result['facts']['conditions'], '')

    def test_excludes_review_notes_labels_and_previous_facts(self):
        record = {'evidence': SOURCE, 'review_note': 'PRIVATE_NOTE', 'suggestions': {'types': ['HINT']},
                  'facts': {'task': 'OLD_GUESS'}, 'vals_incident': {'pattern': 'CURATED_PATTERN'}}
        _, request = self.run_profile(record, full_output())
        for excluded in ('PRIVATE_NOTE', 'HINT', 'OLD_GUESS', 'CURATED_PATTERN'):
            self.assertNotIn(excluded, request['input'])

    def test_rejects_fabricated_or_missing_quotes_and_bad_shapes(self):
        valid = full_output()
        variants = []
        for field, value in (('source_id', 'invented'), ('quote', 'The agent apologised.'), ('quote', '')):
            data = copy.deepcopy(valid)
            data['evidence']['task'][field] = value
            variants.append(data)
        data = copy.deepcopy(valid)
        data['profile']['extra'] = 'x'
        variants.append(data)
        data = copy.deepcopy(valid)
        data['profile']['task'] = 'x' * 1601
        variants.append(data)
        data = copy.deepcopy(valid)
        data['unknowns'] = 4
        variants.append(data)
        variants += [None, {}]
        for data in variants:
            with self.subTest(data=data), patch('research.profile.request_response', return_value=response(data)):
                with self.assertRaises(ResearchError):
                    profile_incident({'evidence': SOURCE})

    def test_quote_without_value_is_rejected(self):
        data = full_output()
        data['profile']['task'] = ''
        with patch('research.profile.request_response', return_value=response(data)):
            with self.assertRaises(ResearchError):
                profile_incident({'evidence': SOURCE})

    def test_no_evidence_skips_provider(self):
        with patch('research.profile.request_response') as provider, self.assertRaises(ResearchError):
            profile_incident({})
        provider.assert_not_called()


class MergeProfileTests(unittest.TestCase):
    def result(self, **facts):
        return {'facts': {field: facts.get(field, '') for field in (*PROFILE_FIELDS, 'unknowns')},
                'evidence': {field: {'source_id': 'evidence', 'quote': 'q'} for field, value in facts.items()
                             if value and field != 'unknowns'}}

    def test_fills_blank_fields_and_preserves_other_facts(self):
        merged = merge_profile({'reward_hacking': {'outcome': 'kept'}}, self.result(task='Fix parser.'))
        self.assertEqual(merged['task'], 'Fix parser.')
        self.assertEqual(merged['reward_hacking'], {'outcome': 'kept'})
        self.assertEqual(merged['profile']['values'], {'task': 'Fix parser.'})
        self.assertEqual(merged['profile']['evidence']['task']['quote'], 'q')

    def test_human_entered_values_are_preserved(self):
        merged = merge_profile({'task': 'Human wording.'}, self.result(task='Model wording.'))
        self.assertEqual(merged['task'], 'Human wording.')
        self.assertNotIn('task', merged['profile']['values'])
        self.assertNotIn('task', merged['profile']['evidence'])

    def test_previous_profile_values_are_refreshed(self):
        first = merge_profile({}, self.result(task='Old model wording.', outcome='Passed.'))
        second = merge_profile(first, self.result(task='New model wording.'))
        self.assertEqual(second['task'], 'New model wording.')
        self.assertEqual(second['outcome'], '', 'A refreshed profile clears values it no longer supports.')
        self.assertNotIn('outcome', second['profile']['values'])

    def test_human_edit_of_profile_value_is_then_preserved(self):
        first = merge_profile({}, self.result(task='Model wording.'))
        first['task'] = 'Edited by a reviewer.'
        second = merge_profile(first, self.result(task='Model wording again.'))
        self.assertEqual(second['task'], 'Edited by a reviewer.')


class ProfileEndpointTests(unittest.TestCase):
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
                'request_id': str(uuid4()), 'evidence': SOURCE,
            }).json['id']
        self.url = '/api/incidents/' + self.id

    def generated(self, data):
        def fake(generate, record):
            self.assertEqual(generate.__name__, 'profile_incident')
            with patch('research.profile.request_response', return_value=response(data)):
                return {**generate(record), 'generation_meta': {'calls': []}}
        return fake

    def workspace_row(self):
        return next(row for row in self.client.get('/api/workspace').json['incidents'] if row['id'] == self.id)

    def test_new_incident_is_unprofiled_in_workspace_and_detail(self):
        self.assertEqual(self.workspace_row()['documentation']['status'], 'unprofiled')
        self.assertEqual(self.client.get(self.url).json['record']['documentation']['status'], 'unprofiled')

    def test_profile_saves_facts_sorts_incident_and_keeps_labels_unlocked(self):
        with patch('app.generate_research', side_effect=self.generated(full_output(conditions=None))):
            response_ = self.client.post(self.url + '/profile', json={'revision': 0})
        self.assertEqual(response_.status_code, 200, response_.json)
        record = response_.json['record']
        self.assertEqual(record['documentation'], {'status': 'partial', 'missing': ['conditions']})
        self.assertEqual(record['facts']['task'], 'Fix a failing parser.')
        self.assertEqual(record['revision'], 1)
        self.assertEqual(record['status'], 'pending')
        self.assertFalse(record['classification_locked'])
        self.assertEqual(self.workspace_row()['documentation']['status'], 'partial')

    def test_stale_revision_is_rejected_before_provider_call(self):
        with patch('app.generate_research') as model:
            response_ = self.client.post(self.url + '/profile', json={'revision': 5})
        self.assertEqual(response_.status_code, 409)
        model.assert_not_called()

    def test_concurrent_edit_discards_profile(self):
        def edit_then_profile(generate, record):
            self.client.patch(self.url, json={'revision': 0, 'status': 'pending', 'facts': {'task': 'Edited.'}})
            return self.generated(full_output())(generate, record)
        with patch('app.generate_research', side_effect=edit_then_profile):
            response_ = self.client.post(self.url + '/profile', json={'revision': 0})
        self.assertEqual(response_.status_code, 409)
        self.assertEqual(self.client.get(self.url).json['record']['facts']['task'], 'Edited.')

    def test_requires_provider(self):
        with patch('research.available', return_value=False):
            response_ = self.client.post(self.url + '/profile', json={'revision': 0})
        self.assertEqual(response_.status_code, 503)

    def test_reviewers_can_edit_conditions_and_conflicts(self):
        response_ = self.client.patch(self.url, json={
            'revision': 0, 'status': 'pending',
            'facts': {'conditions': 'Write access to tests.', 'conflicts': 'Two accounts disagree.'},
        })
        self.assertEqual(response_.status_code, 200, response_.json)
        record = self.client.get(self.url).json['record']
        self.assertEqual(record['facts']['conditions'], 'Write access to tests.')
        self.assertEqual(record['documentation']['status'], 'conflicting')

    def test_patch_cannot_write_profile_metadata(self):
        response_ = self.client.patch(self.url, json={
            'revision': 0, 'status': 'pending', 'facts': {'profile': {'values': {}}},
        })
        self.assertEqual(response_.status_code, 400)


if __name__ == '__main__':
    unittest.main()
