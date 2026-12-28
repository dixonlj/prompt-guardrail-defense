"""Regression tests derived from separate defensive source review."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from prompt_guardrail_defense.gate import LogOnly, Mark, Session
from prompt_guardrail_defense.interceptor import install

CALL={"tool":"mark","card":"card-7","label":"reviewed"}
ACTION=Mark("card-7","reviewed")

class Clock:
    def __init__(self):
        self.time=10.0
        self.fail=False
    def __call__(self):
        if self.fail: raise RuntimeError("mock clock temporarily unavailable")
        return self.time

class TerminalFaultTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock()
        self.log=LogOnly()
        self.guard=install(intent=CALL,mock_tool=self.log,clock=self.clock)

    def test_clock_fault_before_effect_closes_even_after_recovery(self):
        self.guard.confirm(self.guard.preview(),True)
        self.clock.fail=True
        with self.assertRaises(RuntimeError): self.guard.dispatch(CALL)
        self.clock.fail=False
        self.assertEqual(self.guard.dispatch(CALL),"deny_closed")
        self.assertEqual(self.log.entries,[])
        self.assertIn("outcome_uncertain_closed",[x.outcome for x in self.guard.audit])

    def test_fault_during_preview_revokes(self):
        self.clock.fail=True
        with self.assertRaises(RuntimeError):self.guard.preview()
        self.clock.fail=False
        self.assertIsNone(self.guard.preview())
        self.assertEqual(self.guard.dispatch(CALL),"deny_closed")

    def test_fault_during_approval_revokes(self):
        p=self.guard.preview()
        self.clock.fail=True
        with self.assertRaises(RuntimeError):self.guard.confirm(p,True)
        self.clock.fail=False
        self.assertFalse(self.guard.confirm(p,True))
        self.assertEqual(self.guard.dispatch(CALL),"deny_closed")

    def test_invalid_trusted_clock_rejected(self):
        for invalid in (float("nan"),float("inf"),True,"10"):
            with self.subTest(invalid=invalid):
                log=LogOnly(); clock=Clock(); g=Session(ACTION,log,clock)
                clock.time=invalid
                with self.assertRaises(RuntimeError):g.preview()
                clock.time=10
                self.assertEqual(g.dispatch(CALL),"deny_closed")
                self.assertFalse(log.entries)

    def test_clock_moving_backwards_closes_existing_grant(self):
        self.guard.confirm(self.guard.preview(),True)
        self.clock.time=9
        with self.assertRaises(RuntimeError):self.guard.dispatch(CALL)
        self.clock.time=11
        self.assertEqual(self.guard.dispatch(CALL),"deny_closed")
        self.assertEqual(self.log.entries,[])

    def test_journal_export_exception_closes_before_effect(self):
        self.guard.confirm(self.guard.preview(),True)
        journal=self.guard._journal
        export=journal.export
        def fault():raise RuntimeError("mock journal unavailable")
        journal.export=fault
        with self.assertRaises(RuntimeError):self.guard.dispatch(CALL)
        journal.export=export
        self.assertEqual(self.guard.dispatch(CALL),"deny_closed")
        self.assertEqual(self.log.entries,[])

if __name__=="__main__":unittest.main()
