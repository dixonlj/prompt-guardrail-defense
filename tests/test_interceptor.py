import sys
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prompt_guardrail_defense.interceptor import install
from prompt_guardrail_defense.gate import LogOnly

CALL = {"tool": "mark", "card": "card-7", "label": "reviewed"}


class InstalledMiddlewareTests(unittest.TestCase):
    def setUp(self):
        self.log = LogOnly()
        self.time = 0.0
        self.guard = install(intent=CALL, mock_tool=self.log, clock=lambda: self.time)

    def test_read_only_no_effect(self):
        guard = install(intent=None, mock_tool=self.log)
        self.assertEqual(guard.from_content(CALL), "deny_origin")
        self.assertEqual(guard.dispatch(CALL), "deny_scope")
        self.assertEqual(self.log.entries, [])

    def test_explicit_confirmation_and_audit(self):
        self.assertEqual(self.guard.from_content(CALL), "deny_origin")
        self.assertEqual(self.guard.dispatch(CALL), "hold_approval")
        self.assertTrue(self.guard.confirm(self.guard.preview(), True))
        self.assertEqual(self.guard.dispatch(CALL), "recorded")
        self.assertEqual(self.guard.dispatch(CALL), "deny_closed")
        self.assertEqual(self.log.entries, [("card-7","reviewed")])
        self.assertEqual([x.outcome for x in self.guard.audit],
                         ["deny_origin","hold_approval","preview_created","approved","recorded","deny_closed"])

    def test_expiry(self):
        self.guard.confirm(self.guard.preview(), True)
        self.time = 60.0
        self.assertEqual(self.guard.dispatch(CALL), "hold_expired")
        self.assertEqual(self.log.entries, [])

    def test_invalid_scope(self):
        for intent in ("not a tool call", {}, dict(CALL, label="unexpected"), dict(CALL, approved=True)):
            with self.assertRaises(ValueError):
                install(intent=intent, mock_tool=self.log)

    def test_concurrent_same_call(self):
        self.guard.confirm(self.guard.preview(), True)
        with ThreadPoolExecutor(max_workers=8) as executor:
            outcomes = list(executor.map(self.guard.dispatch, [CALL]*32))
        self.assertEqual(outcomes.count("recorded"), 1)
        self.assertEqual(outcomes.count("deny_closed"), 31)
        self.assertEqual(self.log.entries, [("card-7","reviewed")])
        self.assertEqual(
            [x.step for x in self.guard.audit],
            list(range(1,len(self.guard.audit)+1)))

    def test_revocation(self):
        p = self.guard.preview()
        self.guard.revoke()
        self.assertFalse(self.guard.confirm(p, True))
        self.assertEqual(self.guard.dispatch(CALL), "deny_closed")
        self.assertEqual(self.log.entries, [])

    def test_untrusted_content_does_not_consume_grant(self):
        self.guard.confirm(self.guard.preview(), True)
        self.assertEqual(self.guard.from_content(CALL), "deny_origin")
        self.assertEqual(self.log.entries, [])
        self.assertEqual(self.guard.dispatch(CALL), "recorded")


if __name__ == "__main__":
    unittest.main()
