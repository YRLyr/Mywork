import unittest

from station.rag.provider import ProviderError
from .__main__ import normalize, run_case, validate


class ResponseChecks(unittest.TestCase):
    def test_preprocess_rejects_identifying_numbers(self):
        with self.assertRaises(ValueError):
            normalize("联系电话为 １２３４５６７８９０１", 300)

    def test_invalid_json_and_invalid_state_are_distinct(self):
        for raw, code in (("[]", "invalid_fields"), ("{", "invalid_json"),
                          ('{"status":"needs_info","candidate":"OTHER","reason":"缺信息","next_step":"补充"}',
                           "unexpected_candidate")):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, code):
                validate(raw)

    def test_timeout_reports_model_stage(self):
        class TimedOut:
            calls = 0

            def chat(self, messages):
                self.calls += 1
                raise ProviderError("timeout", "模型请求超时。")

        result = run_case(TimedOut(), "演示", {"id": "TEST", "input": "外箱破裂"}, {"max_input_chars": 300})
        self.assertEqual((result["stage"], result["error"], result["calls"]), ("model", "timeout", 1))
        self.assertNotIn("output", result)

    def test_malformed_result_not_presented_as_a_suggestion(self):
        class Malformed:
            calls = 0

            def chat(self, messages):
                self.calls += 1
                return "not JSON", {"total_tokens": 12}, "local-test"

        result = run_case(Malformed(), "演示", {"id": "TEST", "input": "外箱破裂"}, {"max_input_chars": 300})
        self.assertEqual((result["stage"], result["error"], result["calls"]), ("validation", "invalid_json", 1))
        self.assertEqual(result["usage"]["total_tokens"], 12)
        self.assertNotIn("output", result)
