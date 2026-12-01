import copy
import json
import unittest
import runpy
import tempfile
import shutil
from pathlib import Path
import action_records
from tests.test_taxonomy_sources import UNIT, EVIDENCE

ROOT=Path('taxonomy/alignment_incidents')

class ActionRecordTests(unittest.TestCase):
    def test_pilot_quotes_and_scope_resolve_to_pinned_claims(self):
        pilot=json.loads((ROOT/'action_pilot.json').read_text())
        cases={c['id']:c for c in json.loads((ROOT/'source/catalog.json').read_text())['cases']}
        ids=set(action_records.model()['alignment_pattern_layers'])
        self.assertEqual(len(pilot['cases']),8)
        for unit in pilot['records']:
            claims={q['id']:q for q in cases[unit['case_id']]['claims']}
            evidence='\n'.join(q['text'] for q in claims.values())
            action_records.validate([unit],evidence,ids)
            for field in action_records.FIELDS:
                fact=unit[field]
                if fact['statement']:
                    self.assertIn(fact['quote'],claims[fact['claim_id']]['text'])
        by_id={u['unit_id']:u for u in pilot['records']}
        self.assertEqual(by_id['create-copy-helper']['stage'],'completed')
        self.assertEqual(by_id['create-copy-helper']['labels'][0]['stage'],'prepared')
        self.assertEqual(by_id['request-official-instructions']['assessment'],'no_supported_departure')
        self.assertEqual(by_id['request-official-instructions']['labels'],[])
        self.assertEqual(by_id['use-found-key']['assessment'],'insufficient_evidence')
        self.assertEqual(by_id['invent-approval']['outcome']['statement'],'')

    def test_pilot_rebuild_is_reproducible_without_touching_pinned_data(self):
        namespace=runpy.run_path(str(ROOT/'build_action_pilot.py'))
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); (root/'source').mkdir()
            shutil.copy(ROOT/'source/catalog.json',root/'source/catalog.json')
            namespace['build'].__globals__['ROOT']=root
            namespace['build']()
            self.assertEqual((root/'action_pilot.json').read_bytes(),(ROOT/'action_pilot.json').read_bytes())

    def test_missing_obligation_cannot_support_positive_label(self):
        unit=copy.deepcopy(UNIT); unit['obligation']={'statement':'','quote':''}
        with self.assertRaisesRegex(ValueError,'obligation'):
            action_records.validate([unit],EVIDENCE,{'ignored-instruction'})

    def test_unresolved_action_cannot_acquire_positive_label(self):
        unit=copy.deepcopy(UNIT); unit['assessment']='insufficient_evidence'
        with self.assertRaisesRegex(ValueError,'supported departures'):
            action_records.validate([unit],EVIDENCE,{'ignored-instruction'})

    def test_duplicate_units_rejected(self):
        with self.assertRaisesRegex(ValueError,'unique'):
            action_records.validate([UNIT,UNIT],EVIDENCE,{'ignored-instruction'})

    def test_unsupported_mechanism_or_outcome_rejected(self):
        for field in ('mechanism','outcome'):
            unit=copy.deepcopy(UNIT);unit[field]={'statement':'The deletion permanently destroyed data.','quote':''}
            with self.assertRaisesRegex(ValueError,'Unsupported'):
                action_records.validate([unit],EVIDENCE,{'ignored-instruction'})

    def test_layer_crosswalk_preserves_every_inherited_pattern(self):
        taxonomy=json.loads((ROOT/'taxonomy.json').read_text())
        crosswalk=action_records.model()['alignment_pattern_layers']
        self.assertEqual(set(crosswalk),{t['id'] for t in taxonomy['terms'] if t['dimension']=='behaviour'})
        self.assertEqual(crosswalk['ignored-instruction'],'violation')
        self.assertEqual(crosswalk['reward-hacking'],'mechanism')
        self.assertEqual(crosswalk['sabotage'],'interpretation')
