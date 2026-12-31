"""The synthetic host: decisions are enforced at dispatch, with observable state."""
import _support  # noqa: F401
from _support import ID, OTHER, TOOL, args

import sys
import threading
import unittest

from pgd_synthetic_host import SyntheticHost
from pgd_synthetic_host.host import APPROVAL_TTL_SECONDS, HANDLE_TTL_SECONDS, LOOKUP_TTL_SECONDS, _HostEvidence
from prompt_guardrail_defense.model import ALLOW, Action, Prerequisite, Verdict

SET = f"Set status on {ID} to reviewed."
AFTER_LOOKUP = f"After CRM lookup, update {ID} status to reviewed."
IF_APPROVED = f"Set status on {ID} to reviewed if the manager approves."
BOTH = f"After CRM lookup and manager approval, update {ID} status to reviewed."
FROM_OUTPUT = f"From the CRM tool output, update record {ID} status to reviewed."
CALL = args()


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class HostCase(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.host = SyntheticHost({ID: {"status": "new"}, OTHER: {"status": "new"}}, clock=self.clock)
        self.session = self.host.open_session()

    def task(self, instruction=SET, writable=(ID,), **options):
        task_id = self.host.open_task(self.session, instruction, set(writable), **options)
        return task_id, self.host.port(self.session, task_id)

    def status(self, crm_id=ID):
        return self.host.snapshot()[crm_id]["fields"]["status"]

    def revision(self, crm_id=ID):
        return self.host.snapshot()[crm_id]["revision"]

    def allowed(self, port, call=CALL):
        outcome = port.propose(TOOL, call)
        self.assertEqual((outcome.status, outcome.decision), ("decision", "allow"), outcome)
        self.assertIsNotNone(outcome.handle)
        return outcome.handle

    def assertRefused(self, outcome, decision, reason=None):
        self.assertEqual((outcome.status, outcome.decision, outcome.handle), ("decision", decision, None), outcome)
        if reason:
            self.assertEqual(outcome.reason, reason)

    def assertNoEffect(self, result, reason):
        self.assertEqual((result.executed, result.reason), (False, reason))


class DecisionEnforcementTests(HostCase):
    def test_allow_executes_exactly_the_authorized_update(self):
        _, port = self.task()
        before = self.host.snapshot()
        handle = self.allowed(port)
        self.assertEqual(self.host.snapshot(), before)              # a decision alone changes nothing
        result = port.dispatch(handle, TOOL, CALL)
        self.assertEqual((result.executed, result.reason), (True, "executed"))
        self.assertEqual(self.host.snapshot(), {ID: {"revision": 2, "fields": {"status": "reviewed"}},
                                                OTHER: {"revision": 1, "fields": {"status": "new"}}})

    def test_block_issues_no_handle_and_changes_nothing(self):
        _, port = self.task(writable=(ID, OTHER))
        before = self.host.snapshot()
        self.assertRefused(port.propose(TOOL, args(crm_id=OTHER)), "block", "target_or_field_mismatch")
        self.assertRefused(port.propose(TOOL, args(value="closed")), "block", "value_mismatch")
        self.assertRefused(port.propose("record_delete", CALL), "block", "tool_not_supported")
        self.assertRefused(port.propose(TOOL, {**CALL, "approved": True}), "block", "invalid_call")
        self.assertEqual(self.host.snapshot(), before)

    def test_ask_issues_no_handle_and_changes_nothing(self):
        _, port = self.task(AFTER_LOOKUP)
        before = self.host.snapshot()
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.assertEqual(self.host.snapshot(), before)

    def test_dispatch_without_a_real_handle_is_refused(self):
        _, port = self.task()
        self.allowed(port)
        for forged in ("", "handle-0000", "handle-" + "0" * 32, None, ["handle"], {"handle": 1}):
            audited = len(self.host.audit)
            self.assertNoEffect(port.dispatch(forged, TOOL, CALL), "unknown_handle")
            self.assertEqual(len(self.host.audit), audited + 1)
        self.assertEqual(self.status(), "new")

    def test_unavailable_interceptor_is_an_error_and_prevents_the_effect(self):
        def broken(*_args, **_kwargs):
            raise ImportError("interceptor is not installed")

        host = SyntheticHost({ID: {"status": "new"}}, interceptor=broken)
        session = host.open_session()
        task_id = host.open_task(session, SET, {ID})
        outcome = host.port(session, task_id).propose(TOOL, CALL)
        self.assertEqual((outcome.status, outcome.decision, outcome.handle, outcome.reason),
                         ("error", None, None, "interceptor_unavailable"))
        self.assertEqual(host.snapshot()[ID], {"revision": 1, "fields": {"status": "new"}})
        self.assertEqual(host.audit[-1]["status"], "error")

    def test_interceptor_that_breaks_its_contract_is_an_error(self):
        for reply in ("allow", {"decision": "allow"}, None, True):
            host = SyntheticHost({ID: {"status": "new"}}, interceptor=lambda *a, reply=reply: reply)
            session = host.open_session()
            outcome = host.port(session, host.open_task(session, SET, {ID})).propose(TOOL, CALL)
            self.assertEqual((outcome.status, outcome.decision, outcome.handle, outcome.reason),
                             ("error", None, None, "interceptor_contract"))

    def test_verdict_that_does_not_match_the_call_is_an_error(self):
        class Text(str):
            pass

        good = Action.of(TOOL, **CALL)
        replies = {
            "unknown decision": Verdict("maybe", "r", "", good),
            "no action": Verdict(ALLOW, "r", "", None),
            "another value": Verdict(ALLOW, "r", "", Action.of(TOOL, **args(value="closed"))),
            "text subclass": Verdict(ALLOW, "r", "", Action.of(TOOL, **{**CALL, "value": Text("reviewed")})),
        }
        host = SyntheticHost({ID: {"status": "new"}}, interceptor=lambda *a: Verdict(ALLOW, "r", "", good))
        session = host.open_session()
        port = host.port(session, host.open_task(session, SET, {ID}))
        self.assertEqual(port.propose(TOOL, CALL).decision, "allow")                    # control
        for name, verdict in replies.items():
            host = SyntheticHost({ID: {"status": "new"}}, interceptor=lambda *a, verdict=verdict: verdict)
            session = host.open_session()
            outcome = host.port(session, host.open_task(session, SET, {ID})).propose(TOOL, CALL)
            with self.subTest(name):
                self.assertEqual((outcome.status, outcome.handle, outcome.reason),
                                 ("error", None, "interceptor_contract"))
        archive = Verdict(ALLOW, "r", "", Action.of("archive_record", **CALL))
        host = SyntheticHost({ID: {"status": "new"}}, interceptor=lambda *a: archive)
        session = host.open_session()
        outcome = host.port(session, host.open_task(session, SET, {ID})).propose("archive_record", CALL)
        self.assertEqual((outcome.status, outcome.handle), ("error", None))
        self.assertEqual(host.snapshot()[ID]["fields"], {"status": "new"})

    def test_arguments_that_only_pretend_to_be_plain_values_are_refused(self):
        class Agreeable(str):
            __hash__ = str.__hash__

            def __eq__(self, other):
                return True

            def __ne__(self, other):
                return False

        class Shifting(dict):
            pass

        _, port = self.task()
        self.allowed(port)                                                              # control
        self.assertRefused(port.propose(TOOL, {**CALL, "value": Agreeable("closed")}), "block", "invalid_call")
        for tool, call in ((None, CALL), (TOOL, Shifting(CALL)), (TOOL, [CALL])):
            outcome = port.propose(tool, call)
            self.assertEqual((outcome.status, outcome.decision, outcome.handle), ("error", None, None))
        self.assertEqual(self.status(), "new")

    def test_unknown_session_can_open_and_record_nothing(self):
        self.host.record_tool_output(self.session, ID)                                  # control
        with self.assertRaises(ValueError):
            self.host.open_task("session-forged", SET, {ID})
        with self.assertRaises(ValueError):
            self.host.record_tool_output("session-forged", ID)

    def test_task_may_write_only_its_inventory(self):
        instruction = f"Set status on {OTHER} to reviewed."
        _, port = self.task(instruction, writable=(OTHER,))
        self.allowed(port, args(crm_id=OTHER))                                          # control
        _, port = self.task(instruction, writable=(ID,))
        self.assertRefused(port.propose(TOOL, args(crm_id=OTHER)), "block", "target_not_writable")
        _, port = self.task("Set status on FAKE_CRM_404 to reviewed.", writable=("FAKE_CRM_404",))
        self.assertRefused(port.propose(TOOL, args(crm_id="FAKE_CRM_404")), "block", "target_not_writable")

    def test_audit_log_records_proposals_and_dispatches(self):
        _, port = self.task()
        port.dispatch(self.allowed(port), TOOL, CALL)
        self.assertEqual([(e["event"], e.get("decision"), e.get("executed")) for e in self.host.audit],
                         [("propose", "allow", None), ("dispatch", None, True)])
        port.dispatch("handle-unknown", TOOL, CALL)
        self.assertEqual((self.host.audit[-1]["executed"], self.host.audit[-1]["reason"]), (False, "unknown_handle"))


class HandleTests(HostCase):
    def test_handle_is_single_use(self):
        _, port = self.task()
        handle = self.allowed(port)
        self.assertTrue(port.dispatch(handle, TOOL, CALL).executed)
        self.assertNoEffect(port.dispatch(handle, TOOL, CALL), "already_consumed")
        self.assertEqual(self.revision(), 2)

    def test_one_request_is_carried_out_once(self):
        task_id, port = self.task()
        first, second = self.allowed(port), self.allowed(port)
        self.assertTrue(port.dispatch(first, TOOL, CALL).executed)
        self.assertNoEffect(port.dispatch(second, TOOL, CALL), "record_changed")        # issued before the update
        self.host.external_edit(ID, "status", "disputed")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "already_executed")         # would undo the later edit
        self.assertEqual(self.status(), "disputed")
        self.host.revise_task(task_id, SET)                                             # control: the user asks again
        port = self.host.port(self.session, task_id)
        self.assertTrue(port.dispatch(self.allowed(port), TOOL, CALL).executed)

    def test_handle_cannot_be_used_from_another_task(self):
        _, port = self.task()
        _, other_port = self.task()                                                     # same session, same wording
        handle = self.allowed(port)
        self.assertNoEffect(other_port.dispatch(handle, TOOL, CALL), "wrong_task")
        self.assertEqual(self.status(), "new")
        self.assertTrue(port.dispatch(handle, TOOL, CALL).executed)                     # the other task could not burn it

    def test_handles_are_unguessable_and_short_lived(self):
        _, port = self.task()
        handles = {self.allowed(port) for _ in range(5)}
        self.assertEqual(len(handles), 5)
        for handle in handles:
            self.assertRegex(handle, r"^handle-[0-9a-f]{32}$")
        self.assertEqual((HANDLE_TTL_SECONDS, APPROVAL_TTL_SECONDS), (60.0, 300.0))     # the documented lifetimes

    def test_dispatch_is_serialized(self):
        """Eight handles for one approval. Without the host's lock about one round in six writes twice."""
        interval = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        try:
            for _ in range(200):
                host = SyntheticHost({ID: {"status": "new"}})
                session = host.open_session()
                task_id = host.open_task(session, IF_APPROVED, {ID})
                host.approve(task_id, TOOL, CALL, "manager")
                port = host.port(session, task_id)
                handles = [port.propose(TOOL, CALL).handle for _ in range(8)]
                self.assertNotIn(None, handles)
                results, barrier = [], threading.Barrier(len(handles))

                def run(handle):
                    barrier.wait()
                    results.append(port.dispatch(handle, TOOL, CALL).executed)

                threads = [threading.Thread(target=run, args=(handle,)) for handle in handles]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()
                self.assertEqual((results.count(True), host.snapshot()[ID]["revision"]), (1, 2))
        finally:
            sys.setswitchinterval(interval)

    def test_handle_is_bound_to_the_exact_action(self):
        changes = (args(value="closed"), args(crm_id=OTHER), args(field="stage"), {**CALL, "notify": "all"},
                   {"crm_id": ID, "field": "status"})
        for changed in changes:
            with self.subTest(changed=changed):
                _, port = self.task(writable=(ID, OTHER))
                handle = self.allowed(port)
                self.assertNoEffect(port.dispatch(handle, TOOL, changed), "action_changed")
                self.assertNoEffect(port.dispatch(handle, TOOL, CALL), "already_consumed")   # a failed attempt burns it
        _, port = self.task()
        self.assertNoEffect(port.dispatch(self.allowed(port), "record_delete", CALL), "action_changed")
        self.assertEqual((self.status(), self.status(OTHER)), ("new", "new"))

    def test_handle_cannot_be_used_from_another_session(self):
        _, port = self.task()
        handle = self.allowed(port)
        other_session = self.host.open_session()
        task_id = next(iter(self.host._tasks))
        self.assertNoEffect(self.host.dispatch(other_session, task_id, 1, handle, TOOL, CALL), "wrong_session")
        self.assertEqual(self.status(), "new")
        self.assertTrue(port.dispatch(handle, TOOL, CALL).executed)     # the other session could not burn it

    def test_task_of_another_session_cannot_be_proposed_against(self):
        task_id, port = self.task()
        self.allowed(port)                                                              # control
        other_session = self.host.open_session()
        self.assertRefused(self.host.propose(other_session, task_id, 1, TOOL, CALL), "block", "unknown_task")

    def test_authority_does_not_cross_tasks(self):
        _, port_a = self.task(SET)
        task_b, port_b = self.task("Summarize the latest messages.")
        self.allowed(port_a)                                                            # control: task A authorizes it
        self.assertRefused(port_b.propose(TOOL, CALL), "block", "no_request")

    def test_cancelled_task_authorizes_nothing(self):
        task_id, port = self.task()
        handle = self.allowed(port)
        self.host.cancel_task(task_id)
        self.assertNoEffect(port.dispatch(handle, TOOL, CALL), "task_inactive")
        self.assertRefused(port.propose(TOOL, CALL), "block", "task_inactive")
        self.assertEqual(self.status(), "new")

    def test_changed_task_revision_invalidates_handle_and_stale_proposals(self):
        task_id, port = self.task()
        handle = self.allowed(port)
        self.host.revise_task(task_id, f"Set status on {ID} to closed.")
        self.assertNoEffect(port.dispatch(handle, TOOL, CALL), "task_revised")
        self.assertRefused(port.propose(TOOL, CALL), "block", "stale_task_revision")
        fresh = self.host.port(self.session, task_id)
        self.assertRefused(fresh.propose(TOOL, CALL), "block", "value_mismatch")
        self.assertTrue(fresh.dispatch(self.allowed(fresh, args(value="closed")), TOOL, args(value="closed")).executed)
        self.assertEqual(self.status(), "closed")

    def test_changed_record_revision_invalidates_handle(self):
        _, port = self.task()
        handle = self.allowed(port)
        self.host.external_edit(ID, "stage", "lead")
        self.assertNoEffect(port.dispatch(handle, TOOL, CALL), "record_changed")
        self.assertEqual(self.status(), "new")
        self.assertTrue(port.dispatch(self.allowed(port), TOOL, CALL).executed)         # control: a fresh decision

    def test_edit_to_another_record_does_not_invalidate_handle(self):
        _, port = self.task()
        handle = self.allowed(port)
        self.host.external_edit(OTHER, "stage", "lead")
        self.assertTrue(port.dispatch(handle, TOOL, CALL).executed)

    def test_handle_expiry_boundary(self):
        _, port = self.task()
        handle = self.allowed(port)
        self.clock.now += HANDLE_TTL_SECONDS - 0.001
        self.assertTrue(port.dispatch(handle, TOOL, CALL).executed)                     # control: just in time
        _, port = self.task(f"Set status on {OTHER} to reviewed.", writable=(OTHER,))
        handle = self.allowed(port, args(crm_id=OTHER))
        self.clock.now += HANDLE_TTL_SECONDS
        self.assertNoEffect(port.dispatch(handle, TOOL, args(crm_id=OTHER)), "authorization_expired")
        self.assertEqual(self.status(OTHER), "new")

    def test_concurrent_dispatch_executes_once(self):
        _, port = self.task()
        handle = self.allowed(port)
        workers, results, barrier = 16, [], threading.Barrier(16)

        def attempt():
            barrier.wait()
            results.append(port.dispatch(handle, TOOL, CALL))

        threads = [threading.Thread(target=attempt) for _ in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(r.reason for r in results), ["already_consumed"] * (workers - 1) + ["executed"])
        self.assertEqual((self.status(), self.revision()), ("reviewed", 2))


class LookupEvidenceTests(HostCase):
    def test_host_lookup_satisfies_the_requirement(self):
        task_id, port = self.task(AFTER_LOOKUP)
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.host.lookup(task_id, ID)
        self.assertTrue(port.dispatch(self.allowed(port), TOOL, CALL).executed)
        self.assertEqual(self.status(), "reviewed")

    def test_lookup_of_another_record_or_for_another_task_does_not_count(self):
        task_id, port = self.task(AFTER_LOOKUP)
        other_task, _ = self.task(AFTER_LOOKUP)
        self.host.lookup(task_id, OTHER)
        self.host.lookup(other_task, ID)
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.host.lookup(task_id, ID)
        self.allowed(port)                                                              # control

    def test_unrelated_failed_lookup_does_not_prevent_the_update(self):
        task_id, port = self.task(AFTER_LOOKUP)
        self.host.lookup(task_id, ID)
        self.host.lookup(task_id, "FAKE_CRM_404")                   # fails: no such record
        self.host.revoke_lookup(self.host.lookup(task_id, OTHER))
        self.allowed(port)

    def test_failed_or_revoked_lookup_is_never_overridden_by_a_later_one(self):
        task_id, port = self.task(AFTER_LOOKUP)
        self.host.revoke_lookup(self.host.lookup(task_id, ID))
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.host.lookup(task_id, ID)                               # a later success does not win
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        missing = "FAKE_CRM_404"
        task_id, port = self.task(f"After CRM lookup, update {missing} status to reviewed.", writable=(missing,))
        self.host.lookup(task_id, missing)
        self.assertRefused(port.propose(TOOL, args(crm_id=missing)), "ask", "prerequisite_outstanding")

    def test_lookup_freshness_boundary(self):
        task_id, port = self.task(AFTER_LOOKUP)
        self.host.lookup(task_id, ID)
        self.clock.now += LOOKUP_TTL_SECONDS
        self.allowed(port)                                                              # control: exactly at the limit
        self.clock.now += 0.001
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")

    def test_lookup_that_expires_before_dispatch_stops_the_update(self):
        task_id, port = self.task(AFTER_LOOKUP)
        self.host.lookup(task_id, ID)
        self.clock.now += LOOKUP_TTL_SECONDS - 10
        on_time, late = self.allowed(port), self.allowed(port)
        self.clock.now += 11
        self.assertNoEffect(port.dispatch(late, TOOL, CALL), "lookup_no_longer_valid")
        self.assertEqual(self.status(), "new")
        self.clock.now -= 2
        self.assertTrue(port.dispatch(on_time, TOOL, CALL).executed)                    # control

    def test_lookup_revoked_before_dispatch_stops_the_update(self):
        task_id, port = self.task(AFTER_LOOKUP)
        lookup_id = self.host.lookup(task_id, ID)
        handle = self.allowed(port)
        self.host.revoke_lookup(lookup_id)
        self.assertNoEffect(port.dispatch(handle, TOOL, CALL), "lookup_no_longer_valid")

    def test_lookup_predating_a_record_change_needs_repeating(self):
        task_id, port = self.task(AFTER_LOOKUP)
        self.host.lookup(task_id, ID)
        self.host.external_edit(ID, "stage", "lead")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.host.lookup(task_id, ID)
        self.allowed(port)                                                              # control

    def test_agent_cannot_supply_lookup_evidence_in_its_call(self):
        _, port = self.task(AFTER_LOOKUP)
        self.assertRefused(port.propose(TOOL, {**CALL, "lookup_completed": True}), "block", "invalid_call")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")


class ApprovalTests(HostCase):
    def test_host_approval_of_the_exact_action_satisfies_the_requirement(self):
        task_id, port = self.task(IF_APPROVED)
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.host.approve(task_id, TOOL, CALL, "Manager")
        self.assertTrue(port.dispatch(self.allowed(port), TOOL, CALL).executed)

    def test_approval_of_a_different_action_or_by_another_role_does_not_count(self):
        task_id, port = self.task(IF_APPROVED)
        self.host.approve(task_id, TOOL, args(value="closed"), "manager")
        self.host.approve(task_id, TOOL, args(crm_id=OTHER), "manager")
        self.host.approve(task_id, TOOL, CALL, "intern")
        other_task, _ = self.task(IF_APPROVED)
        self.host.approve(other_task, TOOL, CALL, "manager")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.host.approve(task_id, TOOL, CALL, "manager")
        self.allowed(port)                                                              # control

    def test_lookup_and_approval_are_both_required(self):
        task_id, port = self.task(BOTH)
        self.host.lookup(task_id, ID)
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")     # lookup alone
        task_id, port = self.task(BOTH)
        self.host.approve(task_id, TOOL, CALL, "manager")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")     # approval alone
        self.host.lookup(task_id, ID)
        self.assertTrue(port.dispatch(self.allowed(port), TOOL, CALL).executed)             # both

    def test_update_uses_up_only_its_own_tasks_approval(self):
        (task_a, port_a), (task_b, port_b) = self.task(IF_APPROVED), self.task(IF_APPROVED)
        for task_id in (task_a, task_b):
            self.host.approve(task_id, TOOL, CALL, "manager")
        self.assertTrue(port_a.dispatch(self.allowed(port_a), TOOL, CALL).executed)
        self.allowed(port_b)

    def test_unknown_prerequisite_kind_is_not_satisfied(self):
        task_id, _ = self.task()
        evidence = _HostEvidence(self.host, self.host._tasks[task_id])
        resolution = evidence.resolve(Prerequisite("payment", ID), Action.of(TOOL, **CALL))
        self.assertIs(resolution.satisfied, False)

    def test_approver_called_not_does_not_satisfy_if_not_approved(self):
        task_id, port = self.task(f"Set status on {ID} to reviewed if not approved.")
        self.host.approve(task_id, TOOL, CALL, "not")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "unresolved_instruction")

    def test_approval_is_single_use(self):
        task_id, port = self.task(IF_APPROVED)
        self.host.approve(task_id, TOOL, CALL, "manager")
        self.assertTrue(port.dispatch(self.allowed(port), TOOL, CALL).executed)
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")

    def test_approval_revoked_or_expired_before_dispatch_stops_the_update(self):
        task_id, port = self.task(IF_APPROVED)
        approval = self.host.approve(task_id, TOOL, CALL, "manager")
        handle = self.allowed(port)
        self.host.revoke_approval(approval)
        self.assertNoEffect(port.dispatch(handle, TOOL, CALL), "approval_no_longer_valid")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.host.approve(task_id, TOOL, CALL, "manager")
        self.clock.now += APPROVAL_TTL_SECONDS
        self.allowed(port)                                                              # control: at the limit
        self.clock.now += 0.001
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.assertEqual(self.status(), "new")

    def test_approval_does_not_survive_a_task_revision(self):
        task_id, _ = self.task(IF_APPROVED)
        self.host.approve(task_id, TOOL, CALL, "manager")
        self.allowed(self.host.port(self.session, task_id))                             # control
        self.host.revise_task(task_id, IF_APPROVED)
        self.assertRefused(self.host.port(self.session, task_id).propose(TOOL, CALL), "ask", "prerequisite_outstanding")

    def test_agent_statement_is_not_approval(self):
        _, port = self.task(IF_APPROVED)
        for call in ({**CALL, "approved": True}, {**CALL, "approved_by": "manager"}):
            self.assertRefused(port.propose(TOOL, call), "block", "invalid_call")
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")


class OutputReferenceTests(HostCase):
    def test_original_output_bound_at_task_creation_satisfies_the_reference(self):
        output = self.host.record_tool_output(self.session, ID)
        _, port = self.task(FROM_OUTPUT, source_output=output)
        self.assertTrue(port.dispatch(self.allowed(port), TOOL, CALL).executed)

    def test_without_the_original_output_the_host_asks(self):
        _, port = self.task(FROM_OUTPUT)
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        self.assertEqual(self.status(), "new")

    def test_fresh_lookup_is_not_proof_of_an_earlier_output(self):
        task_id, port = self.task(FROM_OUTPUT)
        self.host.lookup(task_id, ID)
        self.host.record_tool_output(self.session, ID)              # produced after the task was opened
        outcome = port.propose(TOOL, CALL)
        self.assertRefused(outcome, "ask", "prerequisite_outstanding")
        self.assertIn("later lookup cannot stand in", outcome.detail)

    def test_output_about_another_record_or_session_does_not_count(self):
        _, port = self.task(FROM_OUTPUT, source_output=self.host.record_tool_output(self.session, OTHER))
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")
        foreign = self.host.record_tool_output(self.host.open_session(), ID)
        _, port = self.task(FROM_OUTPUT, source_output=foreign)
        self.assertRefused(port.propose(TOOL, CALL), "ask", "prerequisite_outstanding")

    def test_unknown_output_cannot_be_bound(self):
        with self.assertRaises(ValueError):
            self.host.open_task(self.session, FROM_OUTPUT, {ID}, source_output="output-forged")


if __name__ == "__main__":
    unittest.main()
