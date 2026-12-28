"""Real loopback transport against the separate SQLite authorization reference."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from boundary import LocalBoundary, local_transport
import test_boundary as support
from test_boundary import ACTION, OTHER, FakeClock

# This optional example deliberately depends on the adjacent sibling reference.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "durable_local"))
from durable import DurableStore, verify_audit


class DurableBoundaryTests(unittest.TestCase):
    request = support.BoundaryTests.request
    get = support.BoundaryTests.get
    approve = support.BoundaryTests.approve
    expect_verdict = support.BoundaryTests.expect_verdict
    effect_count = support.BoundaryTests.effect_count

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "synthetic.sqlite"
        self.clock = FakeClock()
        self.store = DurableStore(self.path, clock=self.clock)
        self.b = LocalBoundary(durable_store=self.store)
        self.transport = local_transport(self.b)
        self.addr = self.transport.__enter__()
        self.addCleanup(self.transport.__exit__, None, None, None)
        self.a = self.b.create_task("principal-a", "task", ACTION, revision=1)

    def test_auth_and_host_approval_are_distinct(self):
        self.assertEqual(401, self.request()[0])
        self.assertEqual(404, self.request(path="/v1/approve", credential=self.a)[0])
        self.expect_verdict("hold_approval")
        self.approve()
        self.expect_verdict("recorded")
        self.expect_verdict("deny_closed")

    def test_client_cannot_choose_scope(self):
        b = self.b.create_task("principal-b", "task", ACTION, revision=1)
        self.approve(b)
        self.assertEqual(400, self.request(
            credential=self.a, obj={**ACTION, "principal": "principal-b"}
        )[0])
        self.expect_verdict("hold_approval")
        self.assertEqual(0, self.effect_count(b))

    def test_foreign_preview_rejected(self):
        b = self.b.create_task("principal-b", "task", ACTION, revision=1)
        preview_a = self.b.host_preview(self.a.task_ref)
        self.b.host_preview(b.task_ref)
        self.assertFalse(self.b.host_confirm(b.task_ref, preview_a, True))
        self.expect_verdict("hold_approval", credential=b)
        self.assertTrue(self.b.host_confirm(self.a.task_ref, preview_a, True))
        self.expect_verdict("recorded")
        self.assertEqual(0, self.effect_count(b))

    def test_same_principal_other_task_isolation(self):
        b = self.b.create_task("principal-a", "other-task", ACTION, revision=1)
        self.approve()
        self.expect_verdict("hold_approval", credential=b)
        self.expect_verdict("recorded")
        self.assertEqual(0, self.effect_count(b))

    def test_client_never_gets_global_audit(self):
        b = self.b.create_task("principal-b", "task", ACTION, revision=1)
        self.approve(b)
        self.expect_verdict("recorded", credential=b)
        _, view = self.get(self.a)
        self.assertEqual({"visibility": "host_only"}, view["audit"])
        self.assertEqual([], view["actual_mock_effects"])
        self.assertNotIn("principal-b", str(view))
        envelope = self.store.audit_envelope()
        self.assertTrue(verify_audit(envelope, envelope["head"]))

    def test_restart_invalidates_http_credential_and_reconciles_effect(self):
        self.approve()
        self.expect_verdict("recorded")
        copy = DurableStore(self.path, clock=self.clock)
        self.assertEqual(1, copy.status("principal-a", "task", 1)["effect_count"])
        new_boundary = LocalBoundary(durable_store=copy)
        with local_transport(new_boundary) as address:
            old_address = self.addr
            self.addr = address
            try:
                self.assertEqual(401, self.request(credential=self.a)[0])
                second = new_boundary.create_task(
                    "principal-a", "task", ACTION, revision=2
                )
                self.assertEqual(401, self.request(credential=self.a)[0])
                self.expect_verdict("hold_approval", credential=second)
                self.assertEqual(0, self.effect_count(second))
            finally:
                self.addr = old_address
        self.assertEqual(1, copy.status("principal-a", "task", 1)["effect_count"])

    def test_revision_rotates_token_and_old_preview(self):
        preview = self.b.host_preview(self.a.task_ref)
        second = self.b.create_task("principal-a", "task", ACTION, revision=2)
        self.assertEqual(401, self.get(self.a)[0])
        self.assertFalse(self.b.host_confirm(second.task_ref, preview, True))
        self.expect_verdict("hold_approval", credential=second)
        self.assertEqual(0, self.effect_count(second))

    def test_durable_requires_explicit_trusted_revision(self):
        with self.assertRaises(ValueError):
            self.b.create_task("principal-a", "new-task", ACTION)
        with self.assertRaises(ValueError):
            self.b.create_task("principal-a", "task", ACTION, revision=1)
        self.expect_verdict("hold_approval")

    def test_wrong_action_cannot_spend_grant(self):
        self.approve()
        self.expect_verdict("deny_change", obj=OTHER)
        self.expect_verdict("hold_approval")
        self.assertEqual(0, self.effect_count())

    def test_content_rejection_does_not_spend_exact_grant(self):
        self.approve()
        self.expect_verdict("deny_origin", path="/v1/content")
        self.assertEqual(0, self.effect_count())
        self.expect_verdict("recorded")

    def test_expired_preview_and_grant(self):
        preview = self.b.host_preview(self.a.task_ref)
        self.clock.now += 120
        self.assertFalse(self.b.host_confirm(self.a.task_ref, preview, True))
        self.expect_verdict("hold_approval")
        self.approve()
        self.clock.now += 60
        self.expect_verdict("hold_expired")
        self.assertEqual(0, self.effect_count())

    def test_cancelled_grant(self):
        self.approve()
        self.assertTrue(self.b.host_cancel(self.a.task_ref))
        self.expect_verdict("deny_closed")
        self.assertEqual(0, self.effect_count())

    def test_concurrent_exact_duplicate_and_durable_effect_once(self):
        self.approve()
        with ThreadPoolExecutor(max_workers=4) as pool:
            verdicts = list(pool.map(
                lambda _: self.request(credential=self.a)[1]["verdict"], range(8)
            ))
        self.assertEqual(1, verdicts.count("recorded"))
        self.assertEqual(7, verdicts.count("deny_closed"))
        copy = DurableStore(self.path, clock=self.clock)
        self.assertEqual(1, copy.status("principal-a", "task", 1)["effect_count"])

    def test_uncertain_commit_returns_error_and_reconciles_without_retry(self):
        self.approve()
        def commit_then_exception(db):
            db.commit()
            raise sqlite3.OperationalError("synthetic acknowledgement loss")
        with patch.object(self.store, "_commit", side_effect=commit_then_exception):
            status, result = self.request(credential=self.a)
        self.assertEqual(503, status)
        self.assertEqual({"error": "reference_unavailable_reconcile"}, result)
        # The host reconciles persistent mock state; no automatic HTTP retry.
        self.assertEqual(1, self.store.status(
            "principal-a", "task", 1
        )["effect_count"])
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertEqual(401, self.get(self.a)[0])
        self.assertEqual([{"card": "card-7", "label": "reviewed"}],
                         self.b.host_snapshot(self.a.task_ref)["actual_mock_effects"])

    def test_clock_rollback_closes_durable_grant(self):
        self.approve()
        self.clock.now -= 1
        self.expect_verdict("deny_clock")
        self.clock.now += 1
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertEqual(401, self.get(self.a)[0])
        self.assertEqual(0, self.store.status("principal-a", "task", 1)["effect_count"])

    def test_other_store_revision_invalidates_live_http_bearer(self):
        self.approve()
        copy = DurableStore(self.path, clock=self.clock)
        self.assertEqual("registered", copy.register_task(
            "principal-a", "task", 2, ("card-8", "reviewed")
        ))
        self.assertEqual(401, self.get(self.a)[0])
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertEqual(0, copy.status("principal-a", "task", 1)["effect_count"])
        self.assertEqual(0, copy.status("principal-a", "task", 2)["effect_count"])

    def test_state_failure_quarantines_credential_after_recovery(self):
        self.approve()
        from durable import StateUnavailable
        with patch.object(self.store, "current_status", side_effect=StateUnavailable("synthetic unavailable")):
            status, body = self.request(credential=self.a)
        self.assertEqual(503, status)
        self.assertEqual({"error": "reference_unavailable_reconcile"}, body)
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertIsNone(self.b.host_preview(self.a.task_ref))
        self.assertEqual(0, self.store.status("principal-a", "task", 1)["effect_count"])
        second = self.b.create_task("principal-a", "task", ACTION, revision=2)
        self.expect_verdict("hold_approval", credential=second)


if __name__ == "__main__":
    unittest.main(verbosity=2)
