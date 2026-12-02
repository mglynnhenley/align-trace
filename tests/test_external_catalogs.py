import copy
import hashlib
import io
import json
import runpy
import tempfile
import time
import unittest
from contextlib import closing,redirect_stdout
from pathlib import Path
from unittest.mock import patch

import action_records
import external_catalogs
import research.client
import store
import taxonomy_sources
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

    def bulk_run(self,outcomes,count=20,workers=1,threshold=3):
        """Run analyze_selected over `count` saved sources; generate() returns the next of `outcomes` each call."""
        module=runpy.run_path('taxonomy/alignment_incidents/external/import_catalogs.py')
        replies=iter(outcomes)
        def generate(sid,**options):
            return dict(id=sid,started=time.time(),**next(replies))
        ids=[f's{i}' for i in range(count)]
        with patch.object(taxonomy_sources,'generate',side_effect=generate) as called,redirect_stdout(io.StringIO()) as log:
            tally=module['analyze_selected'](ids,dict.fromkeys(ids,'saved'),workers,None,threshold)
        return tally,called.call_count,log.getvalue()

    def test_bulk_run_stops_submitting_work_after_consecutive_transport_failures(self):
        outage=dict(status='error',error=research.client.UNREACHABLE_MESSAGE)
        tally,calls,log=self.bulk_run([outage]*20)
        self.assertEqual(calls,3);self.assertEqual(tally['error'],3);self.assertEqual(tally['not_started'],17)
        self.assertIn('ANALYSIS analyzed=0 declined=0 error=3 skipped=0 not_started=17',log)
        tally,calls,_=self.bulk_run([outage]*20,workers=3)
        self.assertLessEqual(calls,5);self.assertEqual(tally['not_started'],20-calls)

    def test_other_outcomes_reset_the_circuit_breaker(self):
        outage=dict(status='error',error=research.client.UNREACHABLE_MESSAGE)
        busy=dict(status='error',error='OpenRouter returned HTTP 503. '+research.client.TRANSIENT_HTTP_ADVICE)
        invalid=dict(status='error',error='Invalid action family')
        analyzed=dict(status='analyzed',result={'units':[{}]})
        tally,calls,_=self.bulk_run([outage,busy,analyzed,outage,busy,invalid]*2,count=12)
        self.assertEqual(calls,12);self.assertEqual(tally['not_started'],0)
        self.assertEqual((tally['analyzed'],tally['error']),(2,10))
        tally,calls,_=self.bulk_run([outage]*20,threshold=0)
        self.assertEqual(calls,20);self.assertEqual(tally['not_started'],0)

    def test_bulk_log_reports_sources_analyzed_before_the_call_as_skipped(self):
        module=runpy.run_path('taxonomy/alignment_incidents/external/import_catalogs.py')
        now=time.time()
        self.assertEqual(module['classify'](dict(status='analyzed',started=now-60),now),'skipped')
        self.assertEqual(module['classify'](dict(status='analyzed'),now),'skipped')
        self.assertEqual(module['classify'](dict(status='analyzed',started=now+1),now),'analyzed')
        self.assertEqual(module['classify'](dict(status='declined',started=now+1),now),'declined')
        states={'a':'analyzed','d':'declined','s':'saved'}
        claimed=taxonomy_sources.ResearchError('This source is already being analyzed.')
        with patch.object(taxonomy_sources,'generate',side_effect=claimed),redirect_stdout(io.StringIO()) as log:
            tally=module['analyze_selected'](list(states),states,2,None)
        self.assertEqual((tally['skipped'],tally['error']),(2,1))
        self.assertIn('s error ResearchError This source is already being analyzed.',log.getvalue())

    def test_second_run_against_the_same_database_refuses_to_start(self):
        module=runpy.run_path('taxonomy/alignment_incidents/external/import_catalogs.py')
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'runs'/'progress.sqlite3'
            with module['exclusive_run'](db):
                self.assertTrue((Path(tmp)/'runs'/'progress.sqlite3.lock').exists())
                with self.assertRaises(SystemExit) as refused,module['exclusive_run'](db):
                    self.fail('A second run must not start')
                self.assertIn('Another import is already using',str(refused.exception))
            with module['exclusive_run'](db):
                pass

    def test_new_run_returns_sources_left_mid_analysis_to_the_queue(self):
        module=runpy.run_path('taxonomy/alignment_incidents/external/import_catalogs.py')
        def record(sid,**extra):
            return {**dict(id=sid,evidence=EVIDENCE,evidence_sha256='hash',status='saved',result=None,error=''),**extra}
        with tempfile.TemporaryDirectory() as tmp,patch.object(store,'DB',Path(tmp)/'progress.sqlite3'):
            with closing(store.connect()) as db,db:
                db.execute(taxonomy_sources.TABLE)
                for saved in (record('claimed',status='analyzing',started=time.time()),record('failed',status='error',error='Invalid action family')):
                    db.execute('INSERT INTO taxonomy_sources VALUES (?,?)',(saved['id'],json.dumps(saved)))
            records=[record('claimed'),record('failed'),record('imported')]
            module['sync_records'](records,{'imported':record('imported',status='analyzing')})
            with closing(store.connect()) as db:
                rows={row['id']:json.loads(row['data']) for row in db.execute('SELECT id,data FROM taxonomy_sources')}
        self.assertEqual({sid:row['status'] for sid,row in rows.items()},{'claimed':'saved','failed':'error','imported':'saved'})
        self.assertEqual(rows['failed']['error'],'Invalid action family')

    def test_arxiv_urls_and_tracking_variants_share_a_key(self):
        self.assertEqual(external_catalogs.canonical_url('https://arxiv.org/pdf/2501.01234v2.pdf'),external_catalogs.canonical_url('http://www.arxiv.org/abs/2501.01234?utm_source=x#section'))
