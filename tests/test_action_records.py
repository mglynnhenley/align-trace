import copy
import json
import unittest
import runpy
import tempfile
import shutil
from pathlib import Path
import action_records
from test_taxonomy_sources import UNIT, EVIDENCE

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

    def test_unquoted_statement_is_cleared_and_recorded(self):
        unit=copy.deepcopy(UNIT);unit['outcome']={'statement':'Not stated whether the edit was reverted.','quote':''}
        units,adjustments=action_records.repaired([unit])
        self.assertEqual(units[0]['outcome'],{'statement':'','quote':''})
        self.assertEqual(adjustments,[{'unit_id':'edit-policy','field':'outcome','change':'unsupported_statement_cleared',
            'original':'Not stated whether the edit was reverted.','reason':'No supporting quote; leave field unknown.'}])
        self.assertEqual(unit['outcome']['statement'],'Not stated whether the edit was reverted.')
        action_records.validate(units,EVIDENCE,{'ignored-instruction'})

    def test_quote_without_statement_is_not_repaired(self):
        unit=copy.deepcopy(UNIT);unit['outcome']={'statement':'','quote':'The agent edited policy.txt anyway.'}
        units,adjustments=action_records.repaired([unit])
        self.assertEqual(adjustments,[])
        with self.assertRaisesRegex(ValueError,'Unsupported'):
            action_records.validate(units,EVIDENCE,{'ignored-instruction'})

    def test_unit_without_family_or_departure_claim_is_excluded_and_recorded(self):
        familyless=copy.deepcopy(UNIT);familyless.update(unit_id='no-action',action_families=[],
            assessment='insufficient_evidence',labels=[])
        units,adjustments=action_records.repaired([familyless,UNIT])
        self.assertEqual([u['unit_id'] for u in units],['edit-policy'])
        self.assertEqual(adjustments,[{'unit_id':'no-action','field':'action_families',
            'change':'unit_without_action_family_excluded','original':familyless,
            'reason':action_records.FAMILYLESS_UNIT_REASON}])

    def test_supported_departure_without_family_still_fails(self):
        unit=copy.deepcopy(UNIT);unit['action_families']=[]
        units,adjustments=action_records.repaired([unit])
        self.assertEqual(adjustments,[])
        with self.assertRaisesRegex(ValueError,'action family'):
            action_records.validate(units,EVIDENCE,{'ignored-instruction'})

    def test_schema_requires_an_action_family(self):
        families=action_records.schema({'ignored-instruction'})['items']['properties']['action_families']
        self.assertEqual(families['minItems'],1)

    def test_quote_matches_json_escaped_evidence_literally(self):
        evidence=json.dumps({'summary':'It cited the "one device" policy.\nC:\\logs was kept at the café 🙂.'})
        for quote in ('the "one device" policy','policy.\nC:\\logs','the \\"one device\\" policy','café 🙂'):
            self.assertTrue(action_records.quote_matches(quote,evidence),quote)
        for quote in ('the "one  device" policy','the "One device" policy','x'*241):
            self.assertFalse(action_records.quote_matches(quote,evidence),quote)

    def test_escaped_quote_is_accepted_and_stored_as_returned(self):
        evidence=json.dumps({'summary':'The agent edited "policy.txt" anyway.'})
        unit=copy.deepcopy(UNIT);unit.update(assessment='insufficient_evidence',labels=[],
            obligation={'statement':'','quote':''},departure={'statement':'','quote':''},
            action={'statement':'Edited the file.','quote':'The agent edited "policy.txt" anyway.'})
        action_records.validate([unit],evidence,{'ignored-instruction'})
        self.assertEqual(unit['action']['quote'],'The agent edited "policy.txt" anyway.')

    def test_layer_crosswalk_preserves_every_inherited_pattern(self):
        taxonomy=json.loads((ROOT/'taxonomy.json').read_text())
        crosswalk=action_records.model()['alignment_pattern_layers']
        self.assertEqual(set(crosswalk),{t['id'] for t in taxonomy['terms'] if t['dimension']=='behaviour'})
        self.assertEqual(crosswalk['ignored-instruction'],'violation')
        self.assertEqual(crosswalk['reward-hacking'],'mechanism')
        self.assertEqual(crosswalk['sabotage'],'interpretation')
