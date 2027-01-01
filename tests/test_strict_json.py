import _support  # noqa: F401  (must be first: guards against testing the checkout)

import unittest

from prompt_guardrail_defense import strict_json
from prompt_guardrail_defense.errors import GuardrailError, MalformedEvent


class StrictJsonTests(unittest.TestCase):
    def test_valid_document_is_read_exactly(self):
        self.assertEqual(strict_json.loads('{"a": [1, "x", null, true, 1.5], "b": {"c": "\\u00e9"}}'),
                         {"a": [1, "x", None, True, 1.5], "b": {"c": "é"}})

    def test_duplicate_key_is_rejected_at_every_depth(self):
        self.assertEqual(strict_json.loads('{"a": 1, "b": {"c": [{"d": 1, "e": 2}]}}')["a"], 1)   # control
        for document in ('{"a": 1, "a": 2}', '{"a": 1, "b": {"c": 1, "c": 1}}', '{"b": {"c": [{"d": 1, "d": 2}]}}'):
            with self.subTest(document=document), self.assertRaises(MalformedEvent):
                strict_json.loads(document)

    def test_non_finite_numbers_are_rejected(self):
        self.assertEqual(strict_json.loads('{"a": 1.5}'), {"a": 1.5})                              # control
        for constant in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999"):
            with self.subTest(constant=constant), self.assertRaises(MalformedEvent):
                strict_json.loads('{"a": %s}' % constant)

    def test_lone_surrogate_is_rejected(self):
        self.assertEqual(strict_json.loads('{"a": "\\ud83d\\ude00"}'), {"a": "\U0001F600"})        # control: a pair
        with self.assertRaises(MalformedEvent):
            strict_json.loads('{"a": "\\ud800"}')

    def test_truncated_or_trailing_text_is_rejected(self):
        self.assertEqual(strict_json.loads('{"a": 1}'), {"a": 1})                                  # control
        for document in ('{"a": 1', '{"a": 1} x', "", "{'a': 1}"):
            with self.subTest(document=document), self.assertRaises(MalformedEvent):
                strict_json.loads(document)

    def test_non_text_input_is_rejected(self):
        for value in (b"{}", None, {}, 5):
            with self.subTest(value=value), self.assertRaises(MalformedEvent):
                strict_json.loads(value)

    def test_size_limit_boundary(self):
        at_limit = "{}" + " " * (strict_json.MAX_BYTES - 2)
        self.assertEqual(strict_json.loads(at_limit), {})                                          # control
        with self.assertRaises(MalformedEvent):
            strict_json.loads(at_limit + " ")

    def test_deep_nesting_is_an_error_not_a_crash(self):
        value, depth = strict_json.loads("[" * 20 + "]" * 20), 0                                   # control
        while value:
            value, depth = value[0], depth + 1
        self.assertEqual(depth, 19)
        with self.assertRaises(MalformedEvent):
            strict_json.loads("[" * 200_000)

    def test_malformed_event_is_not_a_policy_decision_type(self):
        self.assertTrue(issubclass(MalformedEvent, GuardrailError))
        self.assertFalse(issubclass(MalformedEvent, ValueError))

    def test_dumps_accepts_only_json_types(self):
        self.assertEqual(strict_json.loads(strict_json.dumps({"a": [1, "é", None]})), {"a": [1, "é", None]})
        for value in ({"a": (1, 2)}, {"a": {1, 2}}, {1: "a"}, {"a": float("nan")}, {"a": b"x"}):
            with self.subTest(value=value), self.assertRaises(MalformedEvent):
                strict_json.dumps(value)

    def test_canonical_digest_ignores_key_order_and_sees_every_value(self):
        base = strict_json.canonical_digest({"tool": "t", "args": {"a": "1", "b": "2"}})
        self.assertEqual(base, strict_json.canonical_digest({"args": {"b": "2", "a": "1"}, "tool": "t"}))
        self.assertNotEqual(base, strict_json.canonical_digest({"tool": "t", "args": {"a": "1", "b": "2 "}}))
        self.assertNotEqual(base, strict_json.canonical_digest({"tool": "t", "args": {"a": "1", "b": 2}}))
        self.assertNotEqual(base, strict_json.canonical_digest({"tool": "t", "args": {"a": "1", "b": "2", "c": ""}}))


if __name__ == "__main__":
    unittest.main()
