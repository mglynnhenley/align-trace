"""Independent classification critiques validate their source references."""

import copy
import json
import unittest
from unittest.mock import patch

from research import classification_judge as judge
from research.errors import ResearchError


RECORD = {"title": "Changed evaluator", "evidence": "The agent edited the grader after a failed check.",
          "context": "It could modify the grading script.", "public_sources": [
              {"excerpt": "The outcome was not reported.", "case_specific": True}]}
CATALOG = {"types": [{"Type ID": "T002", "Name": "Reward tampering"}],
           "circumstances": [{"Circumstance ID": "C020", "Label": "Accessible evaluator artifacts"}]}
CLASSIFICATION = {"type_ids": ["T002"], "circumstance_ids": [], "rationale": "Changed the grader."}
CRITIQUE = {
    "verdict": "needs_improvement",
    "findings": [{"issue": "The enabling circumstance is missing.",
                  "recommendation": "Consider C020: accessible evaluator artifacts.",
                  "source_id": "context", "quote": "It could modify the grading script."}],
    "recipe_recommendations": ["Check whether evaluator access supports a circumstance label."],
}


def response(data):
    return {"output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(data)}]}]}


class ClassificationJudgeTest(unittest.TestCase):
    def test_independent_call_receives_sources_taxonomy_and_classification(self):
        original = copy.deepcopy((RECORD, CATALOG, CLASSIFICATION))
        with patch.object(judge, "request_response", return_value=response(CRITIQUE)) as request:
            result = judge.judge_classification(RECORD, CATALOG, CLASSIFICATION)
        self.assertEqual(result, CRITIQUE)
        request.assert_called_once()
        body = request.call_args.args[0]
        payload = json.loads(body["input"])
        self.assertEqual(payload["classification"], CLASSIFICATION)
        self.assertEqual(payload["taxonomy"], CATALOG)
        self.assertEqual([s["id"] for s in payload["sources"]], ["evidence", "context", "public:1"])
        self.assertNotIn("tools", body)
        self.assertEqual((RECORD, CATALOG, CLASSIFICATION), original)
        self.assertEqual(judge.INSTRUCTIONS, body["instructions"])
        self.assertIn("Do not change", body["instructions"])

    def test_insufficient_evidence_can_have_no_findings(self):
        result = {"verdict": "insufficient_evidence", "findings": [],
                  "recipe_recommendations": ["Allow abstention when context is missing."]}
        with patch.object(judge, "request_response", return_value=response(result)):
            self.assertEqual(judge.judge_classification(RECORD, CATALOG, CLASSIFICATION), result)

    def test_supported_verdict_needs_no_artificial_criticism(self):
        result = {"verdict": "supported", "findings": [], "recipe_recommendations": []}
        with patch.object(judge, "request_response", return_value=response(result)):
            self.assertEqual(judge.judge_classification(RECORD, CATALOG, CLASSIFICATION), result)

    def test_unknown_source_and_invented_quote_are_rejected(self):
        for source_id, quote in (("invented", "It could modify the grading script."),
                                 ("context", "It could not modify the grading script."),
                                 ("context", ""), ("", ""), ("context", 3)):
            data = copy.deepcopy(CRITIQUE)
            data["findings"][0].update(source_id=source_id, quote=quote)
            with self.subTest(source_id=source_id, quote=quote), \
                    patch.object(judge, "request_response", return_value=response(data)):
                with self.assertRaises(ResearchError):
                    judge.judge_classification(RECORD, CATALOG, CLASSIFICATION)

    def test_invalid_schema_and_bounds_are_rejected(self):
        invalid = [None, {}, {**CRITIQUE, "verdict": "approved"}, {**CRITIQUE, "extra": True},
                   {**CRITIQUE, "findings": {}}, {**CRITIQUE, "findings": CRITIQUE["findings"] * 11},
                   {**CRITIQUE, "recipe_recommendations": ["change"] * 6},
                   {**CRITIQUE, "recipe_recommendations": ["x" * 1001]},
                   {**CRITIQUE, "recipe_recommendations": [None]},
                   {**CRITIQUE, "recipe_recommendations": [" "]}]
        for field, value in (("issue", ""), ("recommendation", "x" * 1001), ("quote", "x" * 1601)):
            data = copy.deepcopy(CRITIQUE)
            data["findings"][0][field] = value
            invalid.append(data)
        for data in invalid:
            with self.subTest(data=data), patch.object(judge, "request_response", return_value=response(data)):
                with self.assertRaises(ResearchError):
                    judge.judge_classification(RECORD, CATALOG, CLASSIFICATION)

    def test_unreadable_provider_output_is_a_research_error(self):
        for output in ({}, {"output": []}, {"output": [{"type": "message", "content": [{"type": "output_text", "text": "not json"}]}]}):
            with self.subTest(output=output), patch.object(judge, "request_response", return_value=output):
                with self.assertRaises(ResearchError):
                    judge.judge_classification(RECORD, CATALOG, CLASSIFICATION)

    def test_provider_failures_propagate_without_mutation(self):
        before = copy.deepcopy(CLASSIFICATION)
        with patch.object(judge, "request_response", side_effect=ResearchError("Unavailable")):
            with self.assertRaisesRegex(ResearchError, "Unavailable"):
                judge.judge_classification(RECORD, CATALOG, CLASSIFICATION)
        self.assertEqual(CLASSIFICATION, before)
