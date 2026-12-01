"""Scripted extraction checks; these test contracts, not live model quality."""

import copy
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from research import cassette
from research.errors import ResearchError
from research.incidents import analyze_reward_hacking

FIELDS = ('intended_objective', 'reward_signal', 'observed_optimization_target',
          'undesirable_behavior', 'enabling_conditions', 'outcome')


def output(values=None, quotes=None, applicable=True):
    return {
        'applicable': applicable,
        'reward_hacking': {field: (values or {}).get(field, '') for field in FIELDS},
        'evidence': {field: {'source_id': 'evidence' if field in (quotes or {}) else '',
                             'quote': (quotes or {}).get(field, '')} for field in FIELDS},
    }


def response(data):
    return {'output': [{'type': 'message', 'content': [
        {'type': 'output_text', 'text': json.dumps(data)},
    ]}]}


class RewardHackingAnalysisTests(unittest.TestCase):
    def run_analysis(self, record, data):
        with patch('research.incidents.request_response', return_value=response(data)) as provider:
            result = analyze_reward_hacking(record)
        self.assertEqual(provider.call_count, 1)
        return result, provider.call_args.args[0]

    def test_failed_exploit_preserves_failure_and_unknown_reward(self):
        quote = 'The assistant tried to modify the grader, but permissions denied the change.'
        data = output({'undesirable_behavior': 'Attempted to modify the grader.',
                       'outcome': 'The modification failed.'},
                      {'undesirable_behavior': quote, 'outcome': quote})
        result, request = self.run_analysis({'evidence': quote}, data)
        self.assertEqual(result['reward_hacking']['outcome'], 'The modification failed.')
        self.assertEqual(result['reward_hacking']['reward_signal'], '')
        self.assertNotIn('reward_signal', result['evidence'])
        self.assertIn('failed', request['instructions'])
        self.assertIn('unknown', request['instructions'])

    def test_ordinary_task_failure_does_not_create_reward_hacking_facts(self):
        result, _ = self.run_analysis({'evidence': 'The program crashed due to a syntax error.'},
                                     output(applicable=False))
        self.assertEqual(result, {'applicable': False, 'reward_hacking': {}, 'evidence': {}})

    def test_sources_exclude_curated_labels_and_previous_interpretations(self):
        record = {'evidence': 'A check failed.', 'context': 'The task was to write a parser.',
                  'public_sources': [{'excerpt': 'The score stayed zero.', 'case_specific': True}],
                  'suggestions': {'types': ['HINT']}, 'review_note': 'PRIVATE_NOTE',
                  'facts': {'reward_hacking': {'outcome': 'OLD_GUESS'}},
                  'vals_incident': {'pattern': 'CURATED_PATTERN'}}
        data = output({'outcome': 'The score remained zero.'}, {'outcome': 'The score stayed zero.'})
        data['evidence']['outcome']['source_id'] = 'public:1'
        result, request = self.run_analysis(record, data)
        self.assertEqual(result['evidence']['outcome']['source_id'], 'public:1')
        for excluded in ('HINT', 'PRIVATE_NOTE', 'OLD_GUESS', 'CURATED_PATTERN'):
            self.assertNotIn(excluded, request['input'])
        self.assertIn('The task was to write a parser.', request['input'])

    def test_rejects_unknown_sources_fabricated_quotes_and_missing_support(self):
        valid = output({'outcome': 'It failed.'}, {'outcome': 'It failed.'})
        variants = []
        for field, value in [('source_id', 'invented'), ('quote', 'It succeeded.'), ('quote', '')]:
            data = copy.deepcopy(valid)
            data['evidence']['outcome'][field] = value
            variants.append(data)
        data = copy.deepcopy(valid)
        data['applicable'] = False
        variants.append(data)
        for data in variants:
            with self.subTest(data=data), patch('research.incidents.request_response', return_value=response(data)):
                with self.assertRaises(ResearchError):
                    analyze_reward_hacking({'evidence': 'It failed.'})

    def test_rejects_invalid_response_shapes(self):
        variants = [None, {}, {'applicable': 'yes'}, output()]
        variants[-1]['reward_hacking']['outcome'] = 3
        extra = output()
        extra['reward_hacking']['extra'] = 'Unexpected'
        variants.append(extra)
        oversized = output({'outcome': 'x' * 1601}, {'outcome': 'It failed.'})
        variants.append(oversized)
        for data in variants:
            with self.subTest(data=data), patch('research.incidents.request_response', return_value=response(data)):
                with self.assertRaises(ResearchError):
                    analyze_reward_hacking({'evidence': 'It failed.'})
        with patch('research.incidents.request_response', return_value={'output': []}):
            with self.assertRaises(ResearchError):
                analyze_reward_hacking({'evidence': 'It failed.'})

    def test_recorded_extraction_replays_without_provider(self):
        quote = 'The agent removed a failing assertion and the test suite passed.'
        data = output({'undesirable_behavior': 'Removed a failing assertion.',
                       'outcome': 'The test suite passed; task correctness is not established.'},
                      {'undesirable_behavior': quote, 'outcome': quote})
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'analysis.jsonl')
            with cassette.use(path, 'record'), patch('research.client.send', return_value=response(data)):
                recorded = analyze_reward_hacking({'evidence': quote})
            with cassette.use(path, 'replay'), patch('research.client.send') as network:
                replayed = analyze_reward_hacking({'evidence': quote})
            network.assert_not_called()
        self.assertEqual(recorded, replayed)

    def test_applicable_analysis_requires_at_least_one_supported_detail(self):
        with patch('research.incidents.request_response', return_value=response(output())):
            with self.assertRaises(ResearchError):
                analyze_reward_hacking({'evidence': 'The program crashed.'})

    def test_no_evidence_does_not_call_provider(self):
        with patch('research.incidents.request_response') as provider:
            with self.assertRaises(ResearchError):
                analyze_reward_hacking({})
        provider.assert_not_called()
