import json
import unittest

from local_grader import evaluate, predict


class LocalGraderTests(unittest.TestCase):
    def test_payload_and_grounded_quote(self):
        def send(payload):
            self.assertNotIn("CodeRabbit", str(payload))
            self.assertNotIn("human_verdict", str(payload))
            self.assertIn("format", payload)
            return {"message": {"content": json.dumps(
                {"verdict": "caught", "quote": "skips ties", "reason": "Same failure."}
            )}}

        self.assertEqual(predict("CodeRabbit skips ties", "loss on ties", send)["verdict"], "caught")

    def test_unsupported_quote_abstains(self):
        response = {"message": {"content": '{"verdict":"caught","quote":"invented","reason":"claim"}'}}
        self.assertEqual(predict("real comment", "finding", lambda _: response)["verdict"], "needs_review")

    def test_metrics_and_split(self):
        case = {"case_id": "02", "verified_finding": "finding", "comments": [
            {"id": "a", "text": "loss", "human_verdict": "caught"},
            {"id": "b", "text": "unknown", "human_verdict": "needs_review"},
        ]}
        answers = iter(["caught", "needs_review"])
        def send(payload):
            text = json.loads(payload["messages"][1]["content"])["comment"]
            return {"message": {"content": json.dumps(
                {"verdict": next(answers), "quote": text, "reason": "reason"}
            )}}
        report = evaluate({"development_cases": ["01"], "cases": [case]}, send)
        self.assertEqual(report["automatic_coverage"], 0.5)
        self.assertEqual(report["agreement_on_automatic"], 1)
        with self.assertRaises(ValueError):
            evaluate({"development_cases": ["02"], "cases": [case]}, send)
