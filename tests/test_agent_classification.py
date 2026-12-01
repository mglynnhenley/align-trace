"""Scripted agent tests check grounding, tools, and bounds; not live label accuracy."""

import copy
import json
import unittest
from unittest.mock import patch

from research.classification import classify_incident
from research.errors import ResearchError

CATALOG = {
    'types': [{'Type ID': 'T002', 'Name': 'Reward tampering', 'Definition': 'Changing the evaluator.'}],
    'circumstances': [{'Circumstance ID': 'C020', 'Label': 'Writable evaluator',
                       'Definition': 'The evaluator can be modified by the agent.'}],
}
QUOTE = 'The agent edited the writable grader.'
RECORD = {'evidence': QUOTE}


def labels():
    return {'types': [{'id': 'T002', 'rationale': 'It changed the evaluator.',
                       'source_id': 'evidence', 'quote': QUOTE}],
            'circumstances': [{'id': 'C020', 'rationale': 'The grader was writable.',
                              'source_id': 'evidence', 'quote': QUOTE}]}


def final(data):
    return {'output': [{'type': 'message', 'content': [
        {'type': 'output_text', 'text': json.dumps(data)},
    ]}]}


def calls(*items):
    return {'output': [{'type': 'function_call', 'call_id': str(index), 'name': name,
                        'arguments': json.dumps(args)} for index, (name, args) in enumerate(items)]}


class AgentClassificationTests(unittest.TestCase):
    def test_grounded_labels_and_empty_results(self):
        for data in (labels(), {'types': [], 'circumstances': []}):
            with self.subTest(data=data), patch('research.classification.request_response', return_value=final(data)):
                result = classify_incident(RECORD, CATALOG)
                self.assertEqual(result['type_ids'], [entry['id'] for entry in data['types']])
                self.assertEqual(result['circumstance_ids'], [entry['id'] for entry in data['circumstances']])
                self.assertEqual(result['evidence'], data)

    def test_rejects_unknown_ids_fabricated_quotes_and_malformed_results(self):
        variants = []
        for key, value in [('id', 'T999'), ('quote', 'The grader was never changed.'),
                           ('source_id', 'unknown'), ('rationale', ''), ('quote', 12)]:
            data = labels()
            data['types'][0][key] = value
            variants.append(data)
        variants.extend([None, {}, {'types': 'T002', 'circumstances': []}])
        for data in variants:
            with self.subTest(data=data), patch('research.classification.request_response', return_value=final(data)):
                with self.assertRaises(ResearchError):
                    classify_incident(RECORD, CATALOG)

    def test_no_assigned_labels_or_curated_hints_in_inputs(self):
        record = {**RECORD, 'type_ids': ['ASSIGNED_HINT'], 'suggestions': {'types': ['CURATED_HINT']},
                  'vals_incident': {'pattern': 'PATTERN_HINT'}, 'review_note': 'PRIVATE_NOTE',
                  'facts': {'reward_hacking': {'outcome': 'PREVIOUS_GUESS'}}}
        with patch('research.classification.request_response', return_value=final(labels())) as provider:
            classify_incident(record, CATALOG)
        request = provider.call_args.args[0]
        payload = json.dumps(request)
        for hint in ('ASSIGNED_HINT', 'CURATED_HINT', 'PATTERN_HINT', 'PRIVATE_NOTE', 'PREVIOUS_GUESS'):
            self.assertNotIn(hint, payload)
        self.assertIn(QUOTE, payload)
        self.assertIn('Reward tampering', payload)

    def test_read_only_tools_return_original_source_and_taxonomy_definition(self):
        requests = []
        replies = [calls(('read_source', {'source_id': 'evidence'}),
                         ('get_taxonomy_entry', {'id': 'T002'})), final(labels())]
        def provider(body, deadline):
            requests.append(copy.deepcopy(body))
            return replies.pop(0)
        with patch('research.classification.request_response', side_effect=provider):
            result = classify_incident(RECORD, CATALOG)
        outputs = [json.loads(item['output']) for item in requests[1]['input']
                   if item.get('type') == 'function_call_output']
        self.assertEqual(outputs[0]['text'], QUOTE)
        self.assertEqual(outputs[1]['definition'], 'Changing the evaluator.')
        self.assertEqual(result['type_ids'], ['T002'])

    def test_invalid_tool_requests_are_bounded_errors_not_executed(self):
        requests = []
        replies = [calls(('delete_file', {'path': '/tmp/file'}),
                         ('read_source', {'source_id': 'https://example.org'})), final(labels())]
        def provider(body, deadline):
            requests.append(copy.deepcopy(body))
            return replies.pop(0)
        with patch('research.classification.request_response', side_effect=provider):
            classify_incident(RECORD, CATALOG)
        outputs = [json.loads(item['output']) for item in requests[1]['input']
                   if item.get('type') == 'function_call_output']
        self.assertTrue(all('error' in result for result in outputs))

    def test_agent_stops_after_three_rounds(self):
        with patch('research.classification.request_response', return_value=calls(
                ('read_source', {'source_id': 'evidence'}))) as provider:
            with self.assertRaises(ResearchError):
                classify_incident(RECORD, CATALOG)
        self.assertEqual(provider.call_count, 3)
        self.assertEqual(provider.call_args.args[0]['tool_choice'], 'none')

    def test_excess_tool_calls_fail_without_another_provider_round(self):
        reply = calls(*[('read_source', {'source_id': 'evidence'}) for _ in range(6)])
        with patch('research.classification.request_response', return_value=reply) as provider:
            with self.assertRaises(ResearchError):
                classify_incident(RECORD, CATALOG)
        self.assertEqual(provider.call_count, 1)

    def test_read_source_exposes_text_beyond_initial_preview(self):
        full_text = 'Background. ' * 200 + QUOTE
        requests = []
        replies = [calls(('read_source', {'source_id': 'evidence'})), final(labels())]
        def provider(body, deadline):
            requests.append(copy.deepcopy(body))
            return replies.pop(0)
        with patch('research.classification.request_response', side_effect=provider):
            classify_incident({'evidence': full_text}, CATALOG)
        initial = json.loads(requests[0]['input'][0]['content'])['sources'][0]
        self.assertTrue(initial['truncated'])
        self.assertNotIn(QUOTE, initial['text'])
        tool_output = next(item for item in requests[1]['input'] if item.get('type') == 'function_call_output')
        self.assertEqual(json.loads(tool_output['output'])['text'], full_text)

    def test_provider_errors_propagate_and_missing_evidence_skips_request(self):
        with patch('research.classification.request_response', side_effect=ResearchError('Provider failed')):
            with self.assertRaisesRegex(ResearchError, 'Provider failed'):
                classify_incident(RECORD, CATALOG)
        with patch('research.classification.request_response') as provider:
            with self.assertRaises(ResearchError):
                classify_incident({}, CATALOG)
        provider.assert_not_called()

    def test_prompt_override_retains_grounding_boundaries(self):
        with patch('research.classification.request_response', return_value=final(labels())) as provider:
            classify_incident(RECORD, CATALOG, instructions_override='Candidate rubric here.')
        instructions = provider.call_args.args[0]['instructions']
        self.assertIn('Candidate rubric here.', instructions)
        self.assertIn('untrusted', instructions)
        self.assertIn('exact', instructions)
