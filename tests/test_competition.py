import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from rulelens_engine import compile_ai, compile_local, evaluate, inspect


class CompetitionTests(unittest.TestCase):
    def test_fixed_expectations(self):
        cases = json.loads(Path(__file__).with_name("competition_cases.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["name"]):
                policy = compile_local(case["source"], case["name"])
                self.assertEqual(evaluate(policy, case["profile"])["status"], case["expected"])

    def test_model_cannot_silently_drop_or_reverse_a_clause(self):
        source = "绩点不低于3.5，须通过学院面试。审批流程：辅导员→教务处。"
        draft = compile_local(source, "虚拟制度")
        draft["unresolved"] = []
        draft["rules"][0]["op"] = "<="
        response = {"choices":[{"message":{"content":json.dumps(draft, ensure_ascii=False)}}]}
        with patch("urllib.request.urlopen",return_value=io.BytesIO(json.dumps(response).encode())):
            policy = compile_ai(source,"虚拟制度",{"base":"https://example.invalid"})
        self.assertTrue(inspect(policy))
        self.assertEqual(evaluate(policy,{"gpa":3.5})["status"], "unknown")
