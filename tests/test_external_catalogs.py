import copy
import hashlib
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import action_records
import external_catalogs
import store
from app import app
from helpers import message_response as response
from test_taxonomy_sources import EVIDENCE,RESULT

class ExternalCatalogTests(unittest.TestCase):
    def test_pinned_catalogs_and_stable_identifiers(self):
        pins=external_catalogs.verify_pins()
        self.assertEqual({p['id'] for p in pins},{'misalignment-watch','swarmproof'})
        bundle=external_catalogs.bundle();records=bundle['sources']
        self.assertEqual(len(records),sum(c['record_count'] for c in bundle['catalogs']))
        self.assertEqual(len({s['id'] for s in records}),len(records))
        for s in records:
            self.assertEqual(hashlib.sha256(s['evidence'].encode()).hexdigest(),s['evidence_sha256'])
            self.assertTrue(s['attribution']);self.assertTrue(s['terms_url'])
            self.assertTrue(s['source_url'].startswith('https://'))

    def test_every_published_extraction_matches_its_evidence(self):
        ids=set(action_records.model()['alignment_pattern_layers'])
        for s in external_catalogs.bundle()['sources']:
            if s['status']=='analyzed':
                action_records.validate(s['result']['units'],s['evidence'],ids)
                expected=[dict(l,unit_id=u['unit_id']) for u in s['result']['units'] for l in u['labels']]
                self.assertEqual(s['result']['labels'],expected)
            else:
                self.assertIsNone(s['result'])

    def test_shared_articles_are_flags_not_merged_events(self):
        module=runpy.run_path('taxonomy/alignment_incidents/external/import_catalogs.py')
        catalogs,records=module['normalize']()
        self.assertEqual(len(records),sum(c['record_count'] for c in catalogs))
        self.assertTrue(any(r['shared_reporting'] for r in records))
        for r in records:
            self.assertNotIn(r['id'],[x['id'] for x in r['shared_reporting']])
        self.assertEqual(module['select'](records,24),module['select'](records,24))

    def test_read_is_preloaded_and_pending_is_not_negative(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(store,'DB',Path(tmp)/'absent.sqlite3'),patch('taxonomy_sources.available',return_value=False),patch('store.connect',side_effect=AssertionError('Database should not be needed')):
            data=app.test_client().get('/api/alignment-taxonomy').json
        self.assertEqual(len(data['catalogs']),2)
        pending=[c for c in data['cases'] if c['automated_status'] in ['imported_saved','imported_declined']]
        self.assertTrue(pending)
        for c in pending:
            self.assertEqual(c['assessment_state'],'unassessed')
            self.assertEqual(c['core_behaviours'],[])
        self.assertTrue(all('evidence' not in s for s in data['sources']))

    def test_bundled_source_analysis_copies_to_workspace_without_duplicate(self):
        fixture=dict(id='ext-test',title='Test catalog',database_id='test',database_name='Test catalog',
            evidence=EVIDENCE,source_url='https://example.org/case',status='saved',result=None,error='',source_date='2026-11')
        with tempfile.TemporaryDirectory() as tmp,patch.object(store,'DB',Path(tmp)/'new.sqlite3'),patch.object(external_catalogs,'bundle',return_value={'sources':[fixture],'catalogs':[]}),patch('taxonomy_sources.available',return_value=True),patch('taxonomy_sources.request_response',return_value=response(copy.deepcopy(RESULT))):
            client=app.test_client();result=client.post('/api/taxonomy-sources/ext-test/analyze',json={})
            self.assertEqual(result.status_code,200);self.assertEqual(result.json['status'],'analyzed')
            data=client.get('/api/alignment-taxonomy').json
            self.assertEqual(sum(c['case_id']=='ext-test' for c in data['cases']),1)
            self.assertEqual(fixture['status'],'saved')

    def test_refusal_retains_source_without_positive_or_negative_labels(self):
        fixture=dict(id='ext-test',title='Test',evidence=EVIDENCE,source_url='https://example.org',status='saved',result=None,error='')
        with tempfile.TemporaryDirectory() as tmp,patch.object(store,'DB',Path(tmp)/'new.sqlite3'),patch.object(external_catalogs,'bundle',return_value={'sources':[fixture],'catalogs':[]}),patch('taxonomy_sources.available',return_value=True),patch('taxonomy_sources.request_response',return_value={'incomplete_details':{'reason':'content_filter'},'output':[]}):
            r=app.test_client().post('/api/taxonomy-sources/ext-test/analyze',json={})
            self.assertEqual(r.json['status'],'declined');self.assertIsNone(r.json['result'])

    def test_declined_source_is_retried_on_fallback_model(self):
        import taxonomy_sources
        fixture=dict(id='ext-test',title='Test',evidence=EVIDENCE,source_url='https://example.org',status='saved',result=None,error='')
        declined={'incomplete_details':{'reason':'content_filter'},'output':[]}
        replies=[declined,response(copy.deepcopy(RESULT))]
        with tempfile.TemporaryDirectory() as tmp,patch.object(store,'DB',Path(tmp)/'new.sqlite3'),patch.object(external_catalogs,'bundle',return_value={'sources':[fixture],'catalogs':[]}),patch('taxonomy_sources.available',return_value=True),patch('taxonomy_sources.model_name',return_value='primary/model'),patch('taxonomy_sources.request_response',side_effect=replies) as request:
            result=taxonomy_sources.generate('ext-test',fallback_model='fallback/model')
        self.assertEqual([call.args[2] for call in request.call_args_list],['primary/model','fallback/model'])
        self.assertEqual(result['status'],'analyzed')
        self.assertEqual(result['model'],'fallback/model')
        self.assertEqual(result['declined_by'],['primary/model'])

    def test_bulk_run_skips_finished_work_and_retries_declines_only_on_fallback(self):
        module=runpy.run_path('taxonomy/alignment_incidents/external/import_catalogs.py')
        states={'a':'analyzed','d':'declined','s':'saved','e':'error'}
        self.assertEqual(list(module['analysis_calls'](list(states),states,None)),
                         [('s',{'fallback_model':None}),('e',{'fallback_model':None})])
        self.assertEqual(list(module['analysis_calls'](list(states),states,'other/model')),
                         [('d',{'model':'other/model'}),('s',{'fallback_model':'other/model'}),('e',{'fallback_model':'other/model'})])
        catalogs,records=module['normalize']()
        selected=module['select_all'](records)
        self.assertTrue(set(module['select'](records,10**6))<=set(selected))
        self.assertFalse(any(module['is_catalog_announcement'](r) for r in records if r['id'] in selected))

    def test_arxiv_urls_and_tracking_variants_share_a_key(self):
        self.assertEqual(external_catalogs.canonical_url('https://arxiv.org/pdf/2501.01234v2.pdf'),external_catalogs.canonical_url('http://www.arxiv.org/abs/2501.01234?utm_source=x#section'))
