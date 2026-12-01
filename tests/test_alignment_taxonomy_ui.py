"""The research browser is complete without a workbook or a live model connection."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import alignment_taxonomy
import external_catalogs
from app import app


class AlignmentTaxonomyUITests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_preloaded_snapshot_needs_neither_database_nor_provider(self):
        missing_db = Path(tempfile.mkdtemp()) / 'absent.sqlite3'
        with patch('store.DB', missing_db), patch('store.connect', side_effect=AssertionError('Unexpected database call')), patch('research.client.send', side_effect=AssertionError('Unexpected model call')):
            response = self.client.get('/api/alignment-taxonomy')
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data['taxonomy_version'], data['taxonomy']['version'])
        self.assertEqual(len(data['cases']), 24 + len(external_catalogs.bundle()['sources']))
        self.assertEqual(len(data['taxonomy']['terms']), 44)
        self.assertEqual(sum(t['dimension']=='behaviour' for t in data['taxonomy']['terms']), 37)
        ids = {t['id'] for t in data['taxonomy']['terms']}
        for case in data['cases']:
            self.assertTrue(case.get('database_id') or case['source_url'].startswith(('https://www.vals.ai/incidents/', 'https://misaligned.fyi/cases/')))
            self.assertTrue(all(l['term_id'] in ids for l in case['core_behaviours'] + case['model_annotations']))
            self.assertNotIn('.context/', str(case))

    def test_abstentions_negatives_and_disputes_are_not_silently_accepted(self):
        cases = {c['case_id']:c for c in alignment_taxonomy.snapshot()['cases']}
        for cid in ('beam-auth', 'minimax-database'):
            self.assertEqual(cases[cid]['automated_status'], 'provider_abstention')
            self.assertTrue(cases[cid]['core_behaviours'])
            self.assertEqual(cases[cid]['model_annotations'], [])
        for cid in ('gemini-metadata', 'kimi-paper'):
            self.assertEqual(cases[cid]['core_behaviours'], [])
        self.assertEqual(cases['muse-baseline']['review_flags'][0]['status'], 'disputed')
        self.assertNotIn('concealment', [l['term_id'] for l in cases['muse-baseline']['core_behaviours']])

    def test_case_matching_is_exact_and_ignores_url_fragment(self):
        url = alignment_taxonomy.snapshot()['cases'][0]['source_url']
        self.assertEqual(alignment_taxonomy.case_id(url+'/?view=1#source'), 'gemini-metadata')
        self.assertIsNone(alignment_taxonomy.case_id('https://example.org/'+url.rsplit('/',1)[-1]))
        self.assertIsNone(alignment_taxonomy.case_id(None))

    def test_index_contains_independent_browser_and_legacy_workbook(self):
        text=self.client.get('/').get_data(as_text=True)
        for marker in ('vals-results', 'alignment-results', 'taxonomy-results', 'taxonomy.js', 'Workbook taxonomy'):
            self.assertIn(marker,text)

if __name__ == '__main__':
    unittest.main()
