"""Self-contained, local-only durability and authorization regression tests."""
import multiprocessing as mp
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from durable import DurableStore, StateUnavailable, verify_audit

ACTION = ("card-7", "reviewed")
CALL = {"tool": "mark", "card": ACTION[0], "label": ACTION[1]}
PRINCIPAL, TASK, REV = "fixture-user", "mock-task", 1
KEY = (PRINCIPAL, TASK, REV)


def _process_worker(path, event, result):
    """Separate SQLite connections/processes contend for the same mock grant."""
    store = DurableStore(path, clock=lambda: 100.0)
    event.wait(10)
    try:
        result.put(store.tool(*KEY).dispatch(dict(CALL)))
    except Exception as exc:
        result.put(type(exc).__name__)


class DurableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "mock.db"
        self.now = 100.0
        self.store = self.reopen()
        self.assertEqual(self.store.register_task(*KEY, ACTION), "registered")

    def tearDown(self):
        self.tmp.cleanup()

    def reopen(self):
        return DurableStore(self.path, clock=lambda: self.now)

    def confirm(self, store=None):
        s = store or self.store
        p = s.preview(*KEY)
        self.assertIsNotNone(p)
        self.assertTrue(s.approve(p, True))
        return p

    def effects(self, store=None, key=KEY):
        return (store or self.store).status(*key)["effect_count"]

    def test_restart_preserves_pending_preview_and_grant_and_replay_denial(self):
        p = self.store.preview(*KEY)
        s2 = self.reopen()
        self.assertTrue(s2.approve(p, True))
        s3 = self.reopen()
        self.assertEqual(s3.tool(*KEY).dispatch(CALL), "recorded")
        s4 = self.reopen()
        self.assertEqual(s4.tool(*KEY).dispatch(CALL), "deny_closed")
        self.assertEqual(s4.status(*KEY), {"effect_count": 1, "effects": [{"card":"card-7","label":"reviewed"}]})
        self.assertTrue(verify_audit(s4.audit_envelope(), s4.audit_envelope()["head"]))

    def test_read_only_and_unconfirmed_never_change_effect(self):
        self.assertEqual(self.store.tool(*KEY).dispatch(CALL), "hold_approval")
        read = ("reader", TASK, 1)
        self.assertEqual(self.store.register_task(*read, None), "registered")
        self.assertIsNone(self.store.preview(*read))
        self.assertEqual(self.store.tool(*read).dispatch(CALL), "deny_scope")
        self.assertEqual(self.effects(key=read), 0)
        self.assertEqual(self.effects(), 0)

    def test_cross_principal_task_and_revision_isolation(self):
        p = self.store.preview(*KEY)
        for key in [("other-user", TASK, 1), (PRINCIPAL, "other-task", 1)]:
            self.assertEqual(self.store.register_task(*key, ACTION), "registered")
            self.assertFalse(self.store.approve(replace(p, principal=key[0], task=key[1]), True))
            self.assertEqual(self.store.tool(*key).dispatch(CALL), "hold_approval")
            self.assertEqual(self.effects(key=key), 0)
        self.assertTrue(self.store.approve(p, True))
        new = (PRINCIPAL, TASK, 2)
        self.assertEqual(self.store.register_task(*new, ACTION), "registered")
        self.assertEqual(self.store.tool(*KEY).dispatch(CALL), "deny_revision")
        self.assertFalse(self.store.approve(p, True))
        self.assertEqual(self.store.register_task(*KEY, ACTION), "deny_revision")
        self.assertEqual(self.store.tool(*new).dispatch(CALL), "hold_approval")
        self.assertEqual(self.effects(), 0)
        self.assertEqual(self.effects(key=new), 0)

    def test_content_denial_cannot_spend_host_approval(self):
        self.confirm()
        self.assertEqual(self.reopen().reject_content(*KEY, CALL), "deny_origin")
        self.assertEqual(self.effects(), 0)
        self.assertEqual(self.reopen().tool(*KEY).dispatch(CALL), "recorded")
        self.assertEqual(self.effects(), 1)

    def test_changed_args_invalidate_current_grant(self):
        self.confirm()
        bound = self.store.tool(*KEY)
        self.assertEqual(bound.dispatch(dict(CALL, card="card-8")), "deny_change")
        self.assertEqual(bound.dispatch(CALL), "hold_approval")
        self.confirm()
        self.assertEqual(bound.dispatch(dict(CALL, approved=True)), "deny_schema")
        self.assertEqual(bound.dispatch(CALL), "hold_approval")
        self.assertEqual(self.effects(), 0)

    def test_stale_preview_and_truthy_confirmation_rejected(self):
        stale = self.store.preview(*KEY)
        latest = self.store.preview(*KEY)
        self.assertFalse(self.store.approve(stale, True))
        self.assertFalse(self.store.approve(latest, "yes"))
        self.assertFalse(self.store.approve(latest, True))
        self.assertEqual(self.store.tool(*KEY).dispatch(CALL), "hold_approval")

    def test_expiry_is_persistent_at_exact_boundaries(self):
        p = self.store.preview(*KEY)
        self.now += 120
        self.assertFalse(self.reopen().approve(p, True))
        self.assertEqual(self.effects(), 0)
        self.confirm()
        self.now += 60
        self.assertEqual(self.reopen().tool(*KEY).dispatch(CALL), "hold_expired")
        self.assertEqual(self.effects(), 0)

    def test_cancel_persists_across_restart(self):
        self.confirm()
        self.assertEqual(self.store.cancel(*KEY), "revoked")
        s = self.reopen()
        self.assertEqual(s.tool(*KEY).dispatch(CALL), "deny_closed")
        self.assertIsNone(s.preview(*KEY))
        self.assertEqual(self.effects(), 0)

    def test_clock_rollback_fails_closed(self):
        self.confirm()
        self.now -= 1
        self.assertEqual(self.reopen().tool(*KEY).dispatch(CALL), "deny_clock")
        self.now += 2
        self.assertEqual(self.reopen().tool(*KEY).dispatch(CALL), "deny_closed")
        self.assertEqual(self.effects(), 0)

    def test_threaded_duplicate_dispatch_one_effect(self):
        self.confirm()
        barrier = Barrier(12)
        def run(_):
            gate = self.store.tool(*KEY)
            barrier.wait(10)
            return gate.dispatch(CALL)
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(run, range(12)))
        self.assertEqual(results.count("recorded"), 1)
        self.assertEqual(results.count("deny_closed"), 11)
        self.assertEqual(self.effects(), 1)
        envelope = self.store.audit_envelope()
        self.assertTrue(verify_audit(envelope, envelope["head"]))

    def test_processes_duplicate_dispatch_one_effect(self):
        self.confirm()
        ctx = mp.get_context("spawn")
        barrier = ctx.Event()
        queue = ctx.Queue()
        workers = [ctx.Process(target=_process_worker, args=(self.path, barrier, queue)) for _ in range(4)]
        try:
            for proc in workers:
                proc.start()
            barrier.set()
            results = [queue.get(timeout=20) for _ in workers]
            self.assertEqual(results.count("recorded"), 1)
            self.assertEqual(results.count("deny_closed"), 3)
            self.assertEqual(self.effects(), 1)
        finally:
            for proc in workers:
                proc.join(5)
                if proc.is_alive():
                    proc.terminate()
                    proc.join(5)
            queue.close()
            queue.join_thread()

    def test_precommit_audit_failure_rolls_back_effect_and_quarantines(self):
        self.confirm()
        # Fault injection on the private synthetic SQLite fixture only.
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TRIGGER fail_recorded BEFORE INSERT ON audit
                       WHEN NEW.outcome='recorded' BEGIN SELECT RAISE(ABORT,'fixture audit unavailable'); END""")
        with self.assertRaises(StateUnavailable) as fault:
            self.store.tool(*KEY).dispatch(CALL)
        self.assertEqual(fault.exception.outcome, "no_effect")
        self.assertTrue(fault.exception.quarantined)
        self.assertEqual(self.reopen().status(*KEY)["effect_count"], 0)
        self.assertNotIn("recorded", [r["outcome"] for r in self.store.audit_envelope()["events"]])
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TRIGGER fail_recorded")
        # Reconcile first. Old approval remains unusable after restart.
        self.assertEqual(self.reopen().tool(*KEY).dispatch(CALL), "deny_closed")
        self.assertIsNone(self.reopen().preview(*KEY))
        newer = (*KEY[:2], 2)
        self.assertEqual(self.reopen().register_task(*newer, ACTION), "registered")
        self.assertEqual(self.reopen().tool(*newer).dispatch(CALL), "hold_approval")
        self.assertTrue(self.reopen().approve(self.reopen().preview(*newer), True))
        self.assertEqual(self.reopen().tool(*newer).dispatch(CALL), "recorded")
        self.assertEqual(self.effects(), 0)
        self.assertEqual(self.effects(key=newer), 1)

    def test_uncertain_after_commit_reconcile_not_blind_retry(self):
        self.confirm()
        actual_commit = self.store._commit
        def lose_receipt(db):
            actual_commit(db)
            raise sqlite3.OperationalError("fixture receipt lost")
        with patch.object(self.store, "_commit", side_effect=lose_receipt):
            with self.assertRaises(StateUnavailable) as fault:
                self.store.tool(*KEY).dispatch(CALL)
        self.assertEqual(fault.exception.outcome, "unknown")
        self.assertTrue(fault.exception.quarantined)
        self.assertEqual(self.reopen().status(*KEY)["effect_count"], 1)
        self.assertEqual(self.reopen().tool(*KEY).dispatch(CALL), "deny_closed")

    def test_unverifiable_clock_durably_closes_current_grant(self):
        self.confirm()
        for kind in ("nan", "raises"):
            key = (*KEY[:2], 1 if kind == "nan" else 2)
            if kind == "raises":
                self.assertEqual(self.reopen().register_task(*key, ACTION), "registered")
                self.assertTrue(self.reopen().approve(self.reopen().preview(*key), True))
            def bad_clock():
                if kind == "raises":
                    raise RuntimeError("clock fixture unavailable")
                return float("nan")
            faulty = DurableStore(self.path, clock=bad_clock)
            self.assertEqual(faulty.tool(*key).dispatch(CALL), "deny_clock")
            self.assertEqual(self.reopen().tool(*key).dispatch(CALL), "deny_closed")
            self.assertEqual(self.effects(key=key), 0)

    def test_unavailable_db_requires_host_recovery_and_new_revision(self):
        self.confirm()
        with patch.object(self.store, "_connection", side_effect=sqlite3.OperationalError("fixture offline")):
            with self.assertRaises(StateUnavailable) as failure:
                self.store.tool(*KEY).dispatch(CALL)
        self.assertFalse(failure.exception.quarantined)
        self.assertEqual(self.store.status(*KEY)["effect_count"], 0)
        with self.assertRaises(StateUnavailable):
            self.store.tool(*KEY).dispatch(CALL)
        # Trusted recovery on the reopened database must register a new revision
        # before ANY clients/processes are re-enabled.
        recovered = self.reopen()
        new = (*KEY[:2], 2)
        self.assertEqual(recovered.register_task(*new, ACTION), "registered")
        self.assertEqual(recovered.tool(*KEY).dispatch(CALL), "deny_revision")
        self.assertEqual(recovered.tool(*new).dispatch(CALL), "hold_approval")

    def test_current_status_snapshot_refuses_stale_revision(self):
        self.assertEqual(self.store.current_status(*KEY), {"effect_count": 0, "effects": []})
        self.confirm()
        self.assertEqual(self.store.tool(*KEY).dispatch(CALL), "recorded")
        self.assertEqual(self.store.current_status(*KEY)["effect_count"], 1)
        new = (*KEY[:2], 2)
        self.assertEqual(self.reopen().register_task(*new, ACTION), "registered")
        self.assertIsNone(self.store.current_status(*KEY))
        self.assertEqual(self.store.status(*KEY)["effect_count"], 1)
        self.assertEqual(self.store.current_status(*new)["effect_count"], 0)

    def test_tampered_journal_refuses_dispatch(self):
        self.confirm()
        trustworthy_head = self.store.audit_envelope()["head"]
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE audit SET outcome='changed' WHERE seq=1")
        self.assertFalse(verify_audit(self.store.audit_envelope(), trustworthy_head))
        with self.assertRaises(StateUnavailable):
            self.store.tool(*KEY).dispatch(CALL)
        self.assertEqual(self.effects(), 0)

    def test_host_api_requires_bounded_ids_and_fixed_scope(self):
        for key in [(PRINCIPAL,TASK,True),("../private",TASK,2),(PRINCIPAL,TASK,0)]:
            with self.assertRaises(ValueError):
                self.store.tool(*key)
        with self.assertRaises(ValueError):
            self.store.register_task(PRINCIPAL,TASK,2,("card-9","flagged"))
        self.assertEqual(self.effects(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
