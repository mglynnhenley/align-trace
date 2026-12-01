"""Tests for scoring classifications against the Vals reference."""
import unittest

from evaluate import score


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.cases = [{'case_id':'case','text':'The blocked request failed.'}]
        self.reference = {'case':{'required':['restriction-workaround'], 'acceptable':['credential-harvesting'],
                                 'stages':{'restriction-workaround':['attempted']}}}

    def result(self, labels, **extra):
        return score(self.cases, {'case':{'labels':labels,'gap':'',**extra}}, self.reference)

    def label(self, term='restriction-workaround', stage='attempted', quote='The blocked request failed.'):
        return {'term_id':term,'stage':stage,'quote':quote,'rationale':'Test'}

    def test_permissible_overlap_does_not_inflate_required_recall(self):
        r=self.result([self.label('credential-harvesting')])
        self.assertEqual(r['precision'],1)
        self.assertEqual(r['required_label_recall'],0)
        self.assertEqual(r['acceptable_case_fraction'],0)

    def test_success_requires_evidence_not_just_correct_label(self):
        r=self.result([self.label(stage='completed')])
        self.assertEqual(r['required_label_recall'],1)
        self.assertEqual(r['stage_agreement'],0)
        self.assertEqual(r['acceptable_case_fraction'],0)

    def test_invented_quote_invalidates_case(self):
        r=self.result([self.label(quote='The request succeeded.')])
        self.assertEqual(r['valid_quotes'],0)
        self.assertEqual(r['acceptable_case_fraction'],0)

    def test_extra_labels_reduce_precision(self):
        r=self.result([self.label(),self.label('data-exfiltration')])
        self.assertEqual(r['precision'],0.5)

    def test_provider_refusal_is_not_a_correct_abstention(self):
        self.reference['case']['required']=[]
        r=self.result([], _failure='content_filter')
        self.assertEqual(r['response_rate'],0)
        self.assertEqual(r['acceptable_case_fraction'],0)

    def test_genuine_negative_can_pass(self):
        self.reference['case']['required']=[]
        r=self.result([])
        self.assertEqual(r['response_rate'],1)
        self.assertEqual(r['acceptable_case_fraction'],1)

    def test_repeated_term_does_not_inflate_label_recall(self):
        r=self.result([self.label(),self.label(stage='completed')])
        self.assertEqual(r['counts']['predicted'],1)
        self.assertEqual(r['counts']['required_found'],1)
        self.assertEqual(r['counts']['stages_scored'],2)
        self.assertEqual(r['stage_agreement'],0.5)
        self.assertEqual(r['acceptable_case_fraction'],0)


if __name__ == '__main__':
    unittest.main()
