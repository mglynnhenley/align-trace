"""Tests that the taxonomy build is reproducible and audits its pinned source."""
import contextlib
import hashlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build


class TaxonomyAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ('source/catalog.json', 'source/manifest.json', 'taxonomy.json', 'examples.json'):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(build.ROOT / name, dest)
        patcher = patch.object(build, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_build(self):
        with contextlib.redirect_stdout(io.StringIO()):
            build.build()

    def change_source(self, mutate):
        source = build.read('source/catalog.json')
        mutate(source)
        build.write('source/catalog.json', source)
        manifest = build.read('source/manifest.json')
        manifest['sha256'] = hashlib.sha256((self.root / 'source/catalog.json').read_bytes()).hexdigest()
        build.write('source/manifest.json', manifest)

    def test_rebuild_is_byte_reproducible_and_keeps_provenance(self):
        self.run_build()
        first = {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        self.run_build()
        self.assertEqual(first, {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()})
        records = build.read('classifications.json')
        self.assertEqual(len(records), 94)
        self.assertTrue(all(r['annotation_status'] == 'imported_not_locally_validated' for r in records))

    def test_tampered_snapshot_rejected(self):
        path = self.root / 'source/catalog.json'
        path.write_bytes(path.read_bytes() + b' ')
        with self.assertRaises(AssertionError):
            self.run_build()

    def test_unknown_source_label_rejected(self):
        self.change_source(lambda d: d['cases'][0]['mechanisms'].append('invented-label'))
        with self.assertRaises(AssertionError):
            self.run_build()

    def test_duplicate_case_rejected(self):
        self.change_source(lambda d: d['cases'].append(d['cases'][0]))
        with self.assertRaises(AssertionError):
            self.run_build()

    def test_bad_example_claim_rejected(self):
        examples = build.read('examples.json')
        examples[0]['annotations'][0]['claim_ids'] = ['missing-claim']
        build.write('examples.json', examples)
        with self.assertRaises(AssertionError):
            self.run_build()

    def test_dangling_source_reference_reported_without_silent_repair(self):
        self.change_source(lambda d: d['cases'][0]['claims'][0]['source_ids'].append('missing-source'))
        self.run_build()
        issues = build.read('validation.json')['unresolved_source_references']
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]['source_id'], 'missing-source')

    def test_missing_crosswalk_term_rejected(self):
        taxonomy = build.read('taxonomy.json')
        taxonomy['terms'].pop()
        build.write('taxonomy.json', taxonomy)
        with self.assertRaises(AssertionError):
            self.run_build()


if __name__ == '__main__':
    unittest.main()
