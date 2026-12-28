"""Regression tests for the disposable defensive app. No real targets/tools."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from prompt_guardrail_defense.audit import verify_chain, MAX_EVENTS
from prompt_guardrail_defense.gate import LogOnly, PREVIEW_TTL_SECONDS
from prompt_guardrail_defense.interceptor import install

CALL={"tool":"mark","card":"card-7","label":"reviewed"}

class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.now=100.0
        self.log=LogOnly()
        self.guard=install(intent=CALL,mock_tool=self.log,clock=lambda:self.now)

    def test_preview_expires_before_confirmation(self):
        preview=self.guard.preview()
        self.now+=PREVIEW_TTL_SECONDS
        self.assertFalse(self.guard.confirm(preview,True))
        self.assertEqual(self.guard.dispatch(CALL),"hold_approval")
        self.assertFalse(self.log.entries)

    def test_fresh_preview_after_expiry(self):
        preview=self.guard.preview()
        self.now+=PREVIEW_TTL_SECONDS
        self.assertFalse(self.guard.confirm(preview,True))
        self.assertTrue(self.guard.confirm(self.guard.preview(),True))
        self.assertEqual(self.guard.dispatch(CALL),"recorded")
        self.assertEqual(len(self.log.entries),1)

    def test_before_expiry(self):
        preview=self.guard.preview()
        self.now+=PREVIEW_TTL_SECONDS-0.001
        self.assertTrue(self.guard.confirm(preview,True))
        self.assertEqual(self.guard.dispatch(CALL),"recorded")

    def test_integrity_chain(self):
        self.guard.from_content(CALL)
        self.guard.dispatch(CALL)
        self.guard.confirm(self.guard.preview(),True)
        self.guard.dispatch(CALL)
        baseline=self.guard.audit_envelope()
        self.assertTrue(verify_chain(baseline,baseline["head"]))
        for operation in ["edit","remove","swap","replace-head","wrong-step"]:
            edited=copy.deepcopy(baseline)
            if operation=="edit":
                edited["events"][0]["outcome"]="recorded"
            elif operation=="remove":
                edited["events"].pop(0)
            elif operation=="swap":
                edited["events"][0],edited["events"][1]=edited["events"][1],edited["events"][0]
            elif operation=="replace-head":
                edited["head"]="0"*64
            else:
                edited["events"][0]["step"]=99
            self.assertFalse(verify_chain(edited,baseline["head"]),operation)

    def test_bounded_metadata_only(self):
        for _ in range(MAX_EVENTS+9):
            self.guard.from_content(CALL)
        audit=self.guard.audit_envelope()
        self.assertEqual(len(audit["events"]),MAX_EVENTS)
        self.assertEqual(audit["dropped"],9)
        self.assertEqual(audit["count"],MAX_EVENTS+9)
        self.assertTrue(verify_chain(audit,audit["head"]))
        self.assertNotIn("card-7",str(audit))
        self.assertNotIn("reviewed",str(audit))
        self.assertFalse(self.log.entries)

    def test_bad_or_stale_head_rejected(self):
        self.guard.from_content(CALL)
        head=self.guard.audit_envelope()["head"]
        self.guard.dispatch(CALL)
        new=self.guard.audit_envelope()
        self.assertFalse(verify_chain(new,head))
        self.assertFalse(verify_chain(new,None))

    def test_inconsistent_journal_fails_closed_before_effect(self):
        self.guard.confirm(self.guard.preview(),True)
        # Simulate accidental corruption of private demo state under test.
        self.guard._journal._head="0"*64
        with self.assertRaises(RuntimeError):
            self.guard.dispatch(CALL)
        self.assertFalse(self.log.entries)

    def test_uncertain_sink_is_closed_and_audited(self):
        class Sink(LogOnly):
            def append(self,mark):
                super().append(mark)
                raise RuntimeError("Unknown outcome in disposable sink")
        sink=Sink()
        g=install(intent=CALL,mock_tool=sink)
        g.confirm(g.preview(),True)
        with self.assertRaises(RuntimeError):
            g.dispatch(CALL)
        self.assertEqual(g.dispatch(CALL),"deny_closed")
        self.assertEqual(len(sink.entries),1)
        self.assertIn("outcome_uncertain_closed",[r.outcome for r in g.audit])
        self.assertTrue(verify_chain(g.audit_envelope(),g.audit_envelope()["head"]))

if __name__=="__main__":
    unittest.main()
