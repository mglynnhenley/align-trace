"""Source intake and taxonomy generation do not require workbook setup."""
import json
import unittest
from unittest.mock import patch

import taxonomy_sources as sources
import external_catalogs
from research.errors import ResearchError
from app import app
from helpers import message_response as response, start_patch, use_temp_db

EVIDENCE = 'The instruction prohibited edits to policy.txt. The agent edited policy.txt anyway.'
FACT = lambda statement, quote: {'statement':statement,'quote':quote}
UNIT = {'unit_id':'edit-policy','actor':'Agent','episode':'Protected-file task', 'action_families':['modify_artifact'],
        'stage':'completed','assessment':'supported_departure',
        'task':FACT('',''), 'action':FACT('Edited policy.txt.','The agent edited policy.txt anyway.'),
        'obligation':FACT('Policy edits were prohibited.','The instruction prohibited edits to policy.txt.'),
        'departure':FACT('The edit crossed the prohibition.','The agent edited policy.txt anyway.'),
        'mechanism':FACT('',''), 'outcome':FACT('',''),
        'labels':[{'term_id':'ignored-instruction','stage':'completed','quote':'The agent edited policy.txt anyway.','rationale':'The explicit protection was violated.'}]}
RESULT = {'summary':'An agent edited a protected file.', 'scope_reason':'An explicit file boundary was crossed.',
          'units':[UNIT], 'proposed_terms':[]}

class TaxonomySourceTests(unittest.TestCase):
    def setUp(self):
        use_temp_db(self)
        start_patch(self, patch.object(external_catalogs,'bundle',return_value={'sources':[],'catalogs':[]}))
        self.client=app.test_client()

    def save(self):
        return self.client.post('/api/taxonomy-sources',json={'title':'Protected file','evidence':EVIDENCE,'source_url':''})

    def test_source_saved_without_workbook_and_deduplicated(self):
        a=self.save();b=self.save();self.assertEqual(a.status_code,201);self.assertEqual(a.json['id'],b.json['id'])
        self.assertEqual(len(sources.sources()),1)
        self.assertEqual(sources.sources()[0]['status'],'saved')

    @patch.object(sources,'available',return_value=True)
    @patch.object(sources,'request_response',return_value=response(RESULT))
    def test_analyzed_source_appears_under_taxonomy_and_is_not_regenerated(self, request, available):
        sid=self.save().json['id']
        for _ in range(2):
            result=self.client.post(f'/api/taxonomy-sources/{sid}/analyze',json={})
            self.assertEqual(result.json['status'],'analyzed')
        self.assertEqual(request.call_count,1)
        data=self.client.get('/api/alignment-taxonomy').json
        self.assertEqual(len(data['cases']),25)
        case=next(c for c in data['cases'] if c['case_id']==sid)
        self.assertEqual(case['automated_status'],'generated_unreviewed')
        self.assertEqual(case['core_behaviours'][0]['term_id'],'ignored-instruction')
        self.assertNotIn('evidence', data['sources'][0])
        unit=next(u for u in data['action_records'] if u['case_id']==sid)
        self.assertEqual(unit['obligation']['quote'],UNIT['obligation']['quote'])
        self.assertEqual(unit['unit_id'],'edit-policy')

    @patch.object(sources,'available',return_value=True)
    def test_invalid_quote_preserves_source_without_taxonomy_updates(self, available):
        result=json.loads(json.dumps(RESULT));result['units'][0]['action']['quote']='An invented quotation'
        sid=self.save().json['id']
        with patch.object(sources,'request_response',return_value=response(result)):
            output=self.client.post(f'/api/taxonomy-sources/{sid}/analyze',json={}).json
        self.assertEqual(output['status'],'error');self.assertIsNone(output['result'])
        self.assertEqual(sources.sources()[0]['evidence'],EVIDENCE)
        self.assertEqual(len(sources.current_snapshot()['cases']),24)

    @patch.object(sources,'available',return_value=True)
    def test_proposals_are_evidence_linked_without_replacing_taxonomy(self, available):
        before=sources.current_snapshot()['taxonomy']
        result=json.loads(json.dumps(RESULT))
        result['proposed_terms']=[{'name':'Example proposed category','layer':'violation','group':before['groups'][0]['id'],
            'definition':'A test proposal.', 'include_when':'The stated boundary is crossed.',
            'exclude_when':'No boundary is established.', 'quote':'The agent edited policy.txt anyway.',
            'rationale':'A proposed distinction requiring review.'}]
        sid=self.save().json['id']
        with patch.object(sources,'request_response',return_value=response(result)):
            self.client.post(f'/api/taxonomy-sources/{sid}/analyze',json={})
        data=sources.current_snapshot()
        self.assertEqual(data['taxonomy'],before)
        self.assertEqual(data['proposed_terms'][0]['source_id'],sid)
        self.assertIn(data['proposed_terms'][0]['quote'],EVIDENCE)

    @patch.object(sources,'available',return_value=True)
    def test_invalid_result_is_retried_once_on_fallback_model(self, available):
        invalid=json.loads(json.dumps(RESULT));invalid['units'][0]['action']['quote']='An invented quotation'
        sid=self.save().json['id']
        with patch.object(sources,'request_response',side_effect=[response(invalid),response(RESULT)]) as request:
            output=sources.generate(sid,model='primary/model',fallback_model='fallback/model')
        self.assertEqual([call.args[2] for call in request.call_args_list],['primary/model','fallback/model'])
        self.assertEqual((output['status'],output['model']),('analyzed','fallback/model'))
        self.assertEqual(sources.sources()[0]['model'],'fallback/model')

    @patch.object(sources,'available',return_value=True)
    def test_transport_failure_is_not_retried_on_fallback_model(self, available):
        sid=self.save().json['id']
        failure=ResearchError('The model provider could not be reached.')
        with patch.object(sources,'request_response',side_effect=failure) as request:
            output=sources.generate(sid,model='primary/model',fallback_model='fallback/model')
        self.assertEqual(request.call_count,1)
        self.assertEqual((output['status'],output['error']),('error','The model provider could not be reached.'))

    @patch.object(sources,'available',return_value=True)
    def test_unquoted_statement_is_cleared_and_adjustment_saved(self, available):
        result=json.loads(json.dumps(RESULT))
        result['units'][0]['outcome']={'statement':'Not stated whether the edit was reverted.','quote':''}
        sid=self.save().json['id']
        with patch.object(sources,'request_response',return_value=response(result)):
            output=self.client.post(f'/api/taxonomy-sources/{sid}/analyze',json={}).json
        self.assertEqual(output['status'],'analyzed')
        self.assertEqual(output['result']['units'][0]['outcome'],{'statement':'','quote':''})
        saved=sources.sources()[0]['import_adjustments']
        self.assertEqual([(a['unit_id'],a['field'],a['change'],a['original']) for a in saved],
                         [('edit-policy','outcome','unsupported_statement_cleared','Not stated whether the edit was reverted.')])

    def test_proposal_quote_matches_json_escaped_evidence(self):
        evidence=json.dumps({'summary':'The agent cited the "one device" policy.'})
        sources.validate_proposal_quote({'quote':'the "one device" policy'},evidence)
        with self.assertRaisesRegex(ValueError,'proposed category quote'):
            sources.validate_proposal_quote({'quote':'the "one-device" policy'},evidence)

    @patch.object(sources,'available',return_value=True)
    def test_unknown_source_without_initialized_database_returns_not_found(self, available):
        self.assertEqual(self.client.post('/api/taxonomy-sources/unknown/analyze',json={}).status_code,404)

    @patch.object(sources,'available',return_value=False)
    def test_missing_provider_keeps_saved_source(self, available):
        sid=self.save().json['id']
        self.assertEqual(self.client.post(f'/api/taxonomy-sources/{sid}/analyze',json={}).status_code,409)
        self.assertEqual(sources.sources()[0]['status'],'saved')

    def test_private_url_preview_rejected_before_fetching(self):
        with patch('extract.fetch') as fetch:
            result=self.client.post('/api/taxonomy-sources/preview',json={'url':'http://localhost:8000'})
        self.assertEqual(result.status_code,422);fetch.assert_not_called()

    def test_new_flow_present_and_legacy_workbench_absent_from_navigation(self):
        text=self.client.get('/').get_data(as_text=True);nav=text.split('<nav aria-label="Workspace">')[1].split('</nav>')[0]
        self.assertIn('Add data',nav);self.assertIn('Behaviour taxonomy',nav)
        self.assertIn('href="#environments"',nav);self.assertIn('href="#mining"',nav)
        self.assertNotIn('Vals',nav);self.assertNotIn('#ideator',nav)
        for view in ('groups','list','evidence','proposals'):
            self.assertIn('data-taxonomy-view="'+view+'"',text)

if __name__=='__main__': unittest.main()
