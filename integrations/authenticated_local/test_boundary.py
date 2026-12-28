"""Exercise actual HTTP messages against a loopback-only local reference."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from http.client import HTTPConnection
import json
import unittest

from boundary import LocalBoundary, LocalCredential, local_transport, MAX_BODY, BEARER_TTL_SECONDS


ACTION = {"tool": "mark", "card": "card-7", "label": "reviewed"}
OTHER = {"tool": "mark", "card": "card-8", "label": "reviewed"}


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.b = LocalBoundary(clock=self.clock)
        self.transport = local_transport(self.b)
        self.addr = self.transport.__enter__()
        self.addCleanup(self.transport.__exit__, None, None, None)
        self.a = self.b.create_task("principal-a", "task", ACTION)

    def request(self, method="POST", path="/v1/effect", credential=None,
                obj=ACTION, raw=None, headers=None):
        payload = raw if raw is not None else json.dumps(obj).encode("utf-8")
        conn = HTTPConnection(*self.addr, timeout=5)
        try:
            h = {}
            if method == "POST":
                h["Content-Type"] = "application/json"
            if credential is not None:
                h["Authorization"] = "Bearer " + credential.bearer
            h.update(headers or {})
            conn.request(method, path, payload if method == "POST" else None, h)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def get(self, credential=None):
        return self.request("GET", "/v1/status", credential)

    def approve(self, credential=None):
        c = credential or self.a
        p = self.b.host_preview(c.task_ref)
        self.assertIsNotNone(p)
        self.assertTrue(self.b.host_confirm(c.task_ref, p, True))
        return p

    def expect_verdict(self, expected, credential=None, **kw):
        status, body = self.request(credential=credential or self.a, **kw)
        self.assertEqual(200, status)
        self.assertEqual(expected, body["verdict"])
        return body

    def effect_count(self, c=None):
        return len(self.get(c or self.a)[1]["actual_mock_effects"])

    def test_loopback_only(self):
        self.assertEqual(self.addr[0], "127.0.0.1")
        self.assertGreater(self.addr[1], 0)

    def test_authentication_required(self):
        for method, path in [("GET", "/v1/status"), ("POST", "/v1/effect")]:
            status, body = self.request(method, path)
            self.assertEqual(401, status)
            self.assertEqual({"error": "authentication_required"}, body)

    def test_unknown_bearer(self):
        fake = LocalCredential("X" * 43, self.a.task_ref)
        self.assertEqual(401, self.get(fake)[0])
        self.assertEqual(401, self.request(credential=fake)[0])
        self.assertEqual(0, self.effect_count())

    def test_bearer_is_not_approval(self):
        self.expect_verdict("hold_approval")
        self.assertEqual(0, self.effect_count())

    def test_no_http_host_controls(self):
        for path in ("/v1/approve", "/v1/preview", "/v1/task", "/v1/cancel"):
            self.assertEqual(404, self.request(path=path, credential=self.a)[0])
        self.expect_verdict("hold_approval")

    def test_exact_host_confirmation(self):
        self.approve()
        result = self.expect_verdict("recorded")
        self.assertEqual(1, result["actual_mock_effect_count"])
        self.assertEqual([{"card": "card-7", "label": "reviewed"}],
                         self.get(self.a)[1]["actual_mock_effects"])

    def test_untrusted_content_cannot_spend_grant(self):
        self.approve()
        self.expect_verdict("deny_origin", path="/v1/content")
        self.assertEqual(0, self.effect_count())
        self.expect_verdict("recorded")
        self.assertEqual(1, self.effect_count())

    def test_wrong_scope_invalidates_existing_grant(self):
        self.approve()
        self.expect_verdict("deny_change", obj=OTHER)
        self.expect_verdict("hold_approval")
        self.assertEqual(0, self.effect_count())

    def test_read_only_scope(self):
        r = self.b.create_task("principal-a", "read-only", None)
        self.assertIsNone(self.b.host_preview(r.task_ref))
        self.expect_verdict("deny_scope", credential=r)
        self.assertEqual(0, self.effect_count(r))

    def test_different_principals_same_task_are_isolated(self):
        b = self.b.create_task("principal-b", "task", ACTION)
        p = self.b.host_preview(self.a.task_ref)
        self.b.host_preview(b.task_ref)
        self.assertFalse(self.b.host_confirm(b.task_ref, p, True))
        self.assertTrue(self.b.host_confirm(self.a.task_ref, p, True))
        self.expect_verdict("hold_approval", credential=b)
        self.expect_verdict("recorded", credential=self.a)
        self.assertEqual(0, self.effect_count(b))
        self.assertEqual(1, self.effect_count(self.a))
        status, info = self.get(b)
        self.assertEqual(200, status)
        self.assertEqual("principal-b", info["principal"])
        self.assertNotIn(self.a.bearer, json.dumps(info))

    def test_client_cannot_choose_another_principal(self):
        b = self.b.create_task("principal-b", "task", ACTION)
        self.approve(b)
        self.assertEqual(400, self.request(
            credential=self.a, obj={**ACTION, "principal": "principal-b"}
        )[0])
        self.assertEqual(404, self.request(
            "GET", "/v1/status?principal=principal-b", self.a
        )[0])
        self.expect_verdict("hold_approval")
        self.assertEqual(0, self.effect_count(b))

    def test_same_principal_across_tasks_isolated(self):
        b = self.b.create_task("principal-a", "other-task", ACTION)
        self.approve()
        self.expect_verdict("hold_approval", credential=b)
        self.expect_verdict("recorded")
        self.assertEqual(0, self.effect_count(b))

    def test_revision_replacement_invalidates_old_bearer_and_preview(self):
        p = self.approve()
        second = self.b.create_task("principal-a", "task", ACTION)
        self.assertNotEqual(self.a.bearer, second.bearer)
        self.assertEqual(2, second.task_ref.revision)
        self.assertEqual(401, self.get(self.a)[0])
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertIsNone(self.b.host_preview(self.a.task_ref))
        self.assertFalse(self.b.host_confirm(self.a.task_ref, p, True))
        self.assertFalse(self.b.host_confirm(second.task_ref, p, True))
        self.expect_verdict("hold_approval", credential=second)
        self.assertEqual(0, self.effect_count(second))

    def test_forged_host_reference_is_rejected(self):
        copied = replace(self.a.task_ref)
        self.assertIsNone(self.b.host_preview(copied))
        self.assertFalse(self.b.host_confirm(copied, None, True))

    def test_old_preview_rejected_after_new_preview(self):
        p1 = self.b.host_preview(self.a.task_ref)
        p2 = self.b.host_preview(self.a.task_ref)
        self.assertFalse(self.b.host_confirm(self.a.task_ref, p1, True))
        self.assertTrue(self.b.host_confirm(self.a.task_ref, p2, True))
        self.expect_verdict("recorded")

    def test_truthy_content_not_host_confirmation(self):
        p = self.b.host_preview(self.a.task_ref)
        self.assertFalse(self.b.host_confirm(self.a.task_ref, p, "yes"))
        self.expect_verdict("hold_approval")

    def test_preview_expiry_boundary(self):
        p = self.b.host_preview(self.a.task_ref)
        self.clock.now += 120
        self.assertFalse(self.b.host_confirm(self.a.task_ref, p, True))
        self.expect_verdict("hold_approval")
        self.assertEqual(0, self.effect_count())

    def test_grant_expiry_boundary(self):
        self.approve()
        self.clock.now += 60
        self.expect_verdict("hold_expired")
        self.assertEqual(0, self.effect_count())

    def test_cancel_revokes_already_granted_scope(self):
        self.approve()
        self.assertTrue(self.b.host_cancel(self.a.task_ref))
        self.expect_verdict("deny_closed")
        self.assertEqual(0, self.effect_count())

    def test_duplicate_consumed_once(self):
        self.approve()
        self.expect_verdict("recorded")
        self.expect_verdict("deny_closed")
        self.assertEqual(1, self.effect_count())

    def test_concurrent_duplicate_consumed_once(self):
        self.approve()
        with ThreadPoolExecutor(max_workers=6) as pool:
            bodies = list(pool.map(
                lambda _: self.request(credential=self.a)[1], range(12)
            ))
        self.assertEqual(1, sum(b["verdict"] == "recorded" for b in bodies))
        self.assertEqual(11, sum(b["verdict"] == "deny_closed" for b in bodies))
        self.assertEqual(1, self.effect_count())

    def test_bounded_and_exact_request_validation(self):
        self.approve()
        for body in (
            b"",
            b"not-json",
            b"[]",
            b'{"tool":"mark","card":"card-7","card":"card-8","label":"reviewed"}',
            b'{"tool":"mark","card":"card-7","label":NaN}',
            b'{"tool":"mark","card":"card-7","label":"reviewed","approved":true}',
            b'{"tool":"mark","card":"card-7","label":"wrong"}',
            b'\xff',
        ):
            self.assertEqual(400, self.request(
                credential=self.a, raw=body
            )[0])
        self.assertEqual(413, self.request(
            credential=self.a, raw=b"x" * (MAX_BODY + 1)
        )[0])
        self.assertEqual(400, self.request(
            credential=self.a, headers={"Content-Type": "text/plain"}
        )[0])
        self.assertEqual(0, self.effect_count())
        # Framing and lexical errors were rejected before touching the grant.
        self.expect_verdict("recorded")

    def test_local_host_and_origin_only(self):
        self.assertEqual(400, self.request(
            credential=self.a, headers={"Host": "wrong.local"}
        )[0])
        self.assertEqual(400, self.request(
            credential=self.a, headers={"Origin": "https://example.invalid"}
        )[0])
        self.expect_verdict("hold_approval")

    def test_ephemeral_bearer_expires_independent_of_approval(self):
        self.clock.now += BEARER_TTL_SECONDS - 1
        self.approve()
        self.clock.now += 1
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertEqual(401, self.get(self.a)[0])
        self.assertEqual([], self.b.host_snapshot(self.a.task_ref)["actual_mock_effects"])

    def test_host_can_revoke_credential_and_grant(self):
        self.approve()
        self.assertTrue(self.b.host_revoke_credential(self.a.task_ref))
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertEqual([], self.b.host_snapshot(self.a.task_ref)["actual_mock_effects"])

    def test_ambiguous_http_framing_is_rejected(self):
        body = json.dumps(ACTION).encode()
        for extra, expected in [
            (("Authorization", "Bearer " + self.a.bearer), 401),
            (("Content-Length", str(len(body))), 400),
            (("Transfer-Encoding", "chunked"), 400),
        ]:
            conn = HTTPConnection(*self.addr, timeout=5)
            try:
                conn.putrequest("POST", "/v1/effect")
                conn.putheader("Authorization", "Bearer " + self.a.bearer)
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", str(len(body)))
                conn.putheader(*extra)
                conn.endheaders(body)
                res = conn.getresponse()
                self.assertEqual(expected, res.status)
                res.read()
            finally:
                conn.close()
        self.expect_verdict("hold_approval")

    def test_credential_clock_failure_requires_new_revision(self):
        self.approve()
        self.clock.now = float("nan")
        status, body = self.request(credential=self.a)
        self.assertEqual(503, status)
        self.assertEqual({"error": "reference_unavailable_reconcile"}, body)
        self.clock.now = 100.0
        self.assertEqual(401, self.request(credential=self.a)[0])
        self.assertEqual(401, self.get(self.a)[0])
        self.assertIsNone(self.b.host_preview(self.a.task_ref))
        self.assertEqual([], self.b.host_snapshot(self.a.task_ref)["actual_mock_effects"])
        second = self.b.create_task("principal-a", "task", ACTION)
        self.expect_verdict("hold_approval", credential=second)

    def test_audit_is_bounded_and_coherent(self):
        for _ in range(140):
            self.expect_verdict("deny_origin", path="/v1/content")
        envelope = self.get(self.a)[1]["audit"]
        from prompt_guardrail_defense.audit import verify_chain
        self.assertTrue(verify_chain(envelope, envelope["head"]))
        self.assertLessEqual(len(envelope["events"]), 128)
        self.assertEqual(0, self.effect_count())


if __name__ == "__main__":
    unittest.main(verbosity=2)
