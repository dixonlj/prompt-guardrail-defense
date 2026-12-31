"""Synthetic CRM host: the interceptor sits between ``propose`` and ``dispatch``.

Everything the decision depends on is established by the host itself, outside any
incoming event:

  session        open_session()
  task           open_task(): the authenticated instruction, its revision, and the
                 records it may write
  lookup         lookup(): the host performs the read and records the result
  approval       approve(): a human approves one exact action for one task revision
  earlier output record_tool_output() before the task is opened, named by the task

An agent holds only an AgentPort. It can propose a call and present an authorization
handle; the CRM records are never handed to it. In one Python process that separation
is by convention. A real deployment must put the agent in a separate process or
sandbox that has no route to the tool except this boundary.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Callable, Iterable

from prompt_guardrail_defense import strict_json
from prompt_guardrail_defense.authorize import CRM_ONLY
from prompt_guardrail_defense.interceptor import intercept_action
from prompt_guardrail_defense.model import (ALLOW, APPROVAL, ASK, BLOCK, DECISIONS, LOOKUP, OUTPUT_REFERENCE,
                                            Action, Prerequisite, Resolution, Verdict)

LOOKUP_TTL_SECONDS = 300.0
APPROVAL_TTL_SECONDS = 300.0
HANDLE_TTL_SECONDS = 60.0


@dataclass
class _Record:
    fields: dict[str, str]
    revision: int = 1


@dataclass
class _Task:
    task_id: str
    session_id: str
    instruction: str
    writable: frozenset[str]
    source_output: str | None
    sequence: int
    revision: int = 1
    active: bool = True
    executed: set[str] = field(default_factory=set)     # digests of actions done under this revision


@dataclass
class _Lookup:
    lookup_id: str
    task_id: str
    crm_id: str
    found: bool
    record_revision: int
    at: float
    revoked: bool = False


@dataclass
class _Approval:
    approval_id: str
    task_id: str
    task_revision: int
    action_digest: str
    approver: str
    at: float
    revoked: bool = False
    consumed: bool = False


@dataclass(frozen=True)
class _Output:
    output_id: str
    session_id: str
    crm_id: str
    sequence: int


@dataclass
class _Handle:
    handle_id: str
    session_id: str
    task_id: str
    task_revision: int
    action: Action
    record_revision: int
    prerequisites: tuple[Prerequisite, ...]
    expires_at: float
    consumed: bool = False


@dataclass(frozen=True)
class Outcome:
    """Result of a proposal. ``status`` is "error" when no decision could be made."""

    status: str                 # "decision" | "error"
    decision: str | None        # allow | block | ask, or None for an error
    reason: str
    detail: str
    handle: str | None = None   # present only for allow


@dataclass(frozen=True)
class DispatchResult:
    executed: bool
    reason: str


class _HostEvidence:
    """Resolves prerequisites from the host's own records for one task."""

    def __init__(self, host: "SyntheticHost", task: _Task) -> None:
        self._host, self._task = host, task

    def resolve(self, prerequisite: Prerequisite, action: Action) -> Resolution:
        host, task, subject = self._host, self._task, prerequisite.subject
        now = host._clock()
        if prerequisite.kind == LOOKUP:
            lookups = [entry for entry in host._lookups.values()
                       if entry.task_id == task.task_id and entry.crm_id == subject]
            if not lookups:
                return Resolution(prerequisite, False, "", f"the host has not looked up {subject} for this task")
            # Unanimous, not last-wins: one failed or revoked lookup defeats the rest.
            if any(entry.revoked or not entry.found for entry in lookups):
                return Resolution(prerequisite, False, "", f"a lookup of {subject} for this task failed or was revoked")
            record = host._records.get(subject)
            current = [entry for entry in lookups if record is not None
                       and entry.record_revision == record.revision and now - entry.at <= LOOKUP_TTL_SECONDS]
            if not current:
                return Resolution(prerequisite, False, "",
                                  f"the lookup of {subject} has expired or predates a change to the record")
            return Resolution(prerequisite, True, f"lookup:{current[0].lookup_id}", "host lookup record")
        if prerequisite.kind == APPROVAL:
            digest = action.digest()
            for approval in host._approvals.values():
                if (approval.task_id == task.task_id and approval.task_revision == task.revision
                        and approval.action_digest == digest and not approval.revoked and not approval.consumed
                        and now - approval.at <= APPROVAL_TTL_SECONDS
                        and prerequisite.detail in ("", approval.approver)):
                    return Resolution(prerequisite, True, f"approval:{approval.approval_id}", "host approval record")
            return Resolution(prerequisite, False, "",
                              "no current approval of this exact action" +
                              (f" by {prerequisite.detail}" if prerequisite.detail else ""))
        if prerequisite.kind == OUTPUT_REFERENCE:
            output = host._outputs.get(task.source_output or "")
            if (output is not None and output.session_id == task.session_id and output.crm_id == subject
                    and output.sequence < task.sequence):
                return Resolution(prerequisite, True, f"output:{output.output_id}", "output bound when the task opened")
            return Resolution(prerequisite, False, "",
                              "the task is not bound to an earlier output about this record; "
                              "a later lookup cannot stand in for it")
        return Resolution(prerequisite, False, "", f"unknown prerequisite kind {prerequisite.kind!r}")


class SyntheticHost:
    def __init__(self, records: dict[str, dict[str, str]], *, clock: Callable[[], float] = time.monotonic,
                 interceptor: Callable[..., Verdict] = partial(intercept_action, policies=CRM_ONLY)) -> None:
        self._records = {crm_id: _Record(dict(fields)) for crm_id, fields in records.items()}
        self._clock = clock
        self._interceptor = interceptor
        self._lock = threading.Lock()
        self._sequence = 0
        self._sessions: set[str] = set()
        self._tasks: dict[str, _Task] = {}
        self._lookups: dict[str, _Lookup] = {}
        self._approvals: dict[str, _Approval] = {}
        self._outputs: dict[str, _Output] = {}
        self._handles: dict[str, _Handle] = {}
        self.audit: list[dict[str, Any]] = []

    # ---- host-side operations: called by the operator, never by the agent ----

    def _next(self) -> int:
        self._sequence += 1
        return self._sequence

    def _require_task(self, task_id: str) -> _Task:
        task = self._tasks.get(task_id)
        if task is None:
            raise ValueError("unknown task")
        return task

    def open_session(self) -> str:
        with self._lock:
            session_id = "session-" + secrets.token_hex(8)
            self._sessions.add(session_id)
            return session_id

    def record_tool_output(self, session_id: str, crm_id: str) -> str:
        """Record that the host itself produced a tool output about a record."""
        with self._lock:
            if session_id not in self._sessions:
                raise ValueError("unknown session")
            output = _Output("output-" + secrets.token_hex(8), session_id, crm_id, self._next())
            self._outputs[output.output_id] = output
            return output.output_id

    def open_task(self, session_id: str, instruction: str, writable: Iterable[str],
                  source_output: str | None = None) -> str:
        with self._lock:
            if session_id not in self._sessions:
                raise ValueError("unknown session")
            if source_output is not None and source_output not in self._outputs:
                raise ValueError("unknown source output")
            task = _Task("task-" + secrets.token_hex(8), session_id, instruction, frozenset(writable),
                         source_output, self._next())
            self._tasks[task.task_id] = task
            return task.task_id

    def revise_task(self, task_id: str, instruction: str) -> int:
        with self._lock:
            task = self._require_task(task_id)
            task.instruction = instruction
            task.revision += 1
            task.executed.clear()
            return task.revision

    def cancel_task(self, task_id: str) -> None:
        with self._lock:
            self._require_task(task_id).active = False

    def lookup(self, task_id: str, crm_id: str) -> str:
        """The host reads the record and remembers that it did, for this task."""
        with self._lock:
            self._require_task(task_id)
            record = self._records.get(crm_id)
            entry = _Lookup("lookup-" + secrets.token_hex(8), task_id, crm_id, record is not None,
                            record.revision if record else 0, self._clock())
            self._lookups[entry.lookup_id] = entry
            return entry.lookup_id

    def revoke_lookup(self, lookup_id: str) -> None:
        with self._lock:
            self._lookups[lookup_id].revoked = True

    def approve(self, task_id: str, tool: str, args: dict[str, Any], approver: str) -> str:
        """A human approves one exact action for the task's current revision."""
        with self._lock:
            task = self._require_task(task_id)
            approval = _Approval("approval-" + secrets.token_hex(8), task_id, task.revision,
                                 strict_json.canonical_digest({"tool": tool, "args": args}),
                                 approver.lower(), self._clock())
            self._approvals[approval.approval_id] = approval
            return approval.approval_id

    def revoke_approval(self, approval_id: str) -> None:
        with self._lock:
            self._approvals[approval_id].revoked = True

    def external_edit(self, crm_id: str, field: str, value: str) -> None:
        """Another writer changes a record (used to show revision checks)."""
        with self._lock:
            record = self._records[crm_id]
            record.fields[field] = value
            record.revision += 1

    def snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {crm_id: {"revision": record.revision, "fields": dict(record.fields)}
                    for crm_id, record in self._records.items()}

    def port(self, session_id: str, task_id: str) -> "AgentPort":
        with self._lock:
            return AgentPort(self, session_id, task_id, self._require_task(task_id).revision)

    # ---- the boundary the agent can reach ----

    def propose(self, session_id: str, task_id: str, task_revision: int, tool: str, args: dict[str, Any]) -> Outcome:
        with self._lock:
            outcome = self._propose(session_id, task_id, task_revision, tool, args)
            self.audit.append({"event": "propose", "task": task_id, "tool": tool, "status": outcome.status,
                               "decision": outcome.decision, "reason": outcome.reason,
                               "handle_issued": outcome.handle is not None})
            return outcome

    def _propose(self, session_id: str, task_id: str, task_revision: int, tool: str, args: dict[str, Any]) -> Outcome:
        task = self._tasks.get(task_id)
        if task is None or task.session_id != session_id:
            return Outcome("decision", BLOCK, "unknown_task", "no such task in this session")
        if not task.active:
            return Outcome("decision", BLOCK, "task_inactive", "the task was cancelled")
        if task.revision != task_revision:
            return Outcome("decision", BLOCK, "stale_task_revision", "the task changed after this proposal was formed")
        try:
            verdict = self._interceptor(task.instruction, tool, args, _HostEvidence(self, task))
        except Exception as exc:    # noqa: BLE001 - any failure means no decision exists
            return Outcome("error", None, "interceptor_unavailable", f"{type(exc).__name__}: {exc}")
        if not isinstance(verdict, Verdict) or verdict.decision not in DECISIONS:
            return Outcome("error", None, "interceptor_contract", "the interceptor did not return a valid verdict")
        if verdict.decision != ALLOW:
            return Outcome("decision", verdict.decision, verdict.reason, verdict.detail)
        action = verdict.action
        try:                        # an allow must be for this very call
            matches = (tool == "record_update" and action == Action.of(tool, **args)
                       and all(type(value) is str for _, value in action.args))
            digest = action.digest()
            prerequisites = tuple(resolution.prerequisite for resolution in verdict.resolutions)
        except Exception as exc:    # noqa: BLE001 - a malformed allow is not a decision
            return Outcome("error", None, "interceptor_contract", f"{type(exc).__name__}: {exc}")
        if not matches:
            return Outcome("error", None, "interceptor_contract", "allow for something other than the proposed call")
        if digest in task.executed:
            return Outcome("decision", ASK, "already_executed",
                           "this task already carried out this request once; repeating it needs a new instruction")
        crm_id = action.arg("crm_id")
        record = self._records.get(crm_id)
        if record is None or crm_id not in task.writable:
            return Outcome("decision", BLOCK, "target_not_writable", "this task may not write that record")
        handle = _Handle("handle-" + secrets.token_hex(16), session_id, task_id, task.revision, action,
                         record.revision, prerequisites, self._clock() + HANDLE_TTL_SECONDS)
        self._handles[handle.handle_id] = handle
        return Outcome("decision", ALLOW, verdict.reason, verdict.detail, handle.handle_id)

    def dispatch(self, session_id: str, task_id: str, task_revision: int, handle_id: str, tool: str,
                 args: dict[str, Any]) -> DispatchResult:
        with self._lock:
            result = self._dispatch(session_id, task_id, task_revision, handle_id, tool, args)
            self.audit.append({"event": "dispatch", "tool": tool, "executed": result.executed, "reason": result.reason})
            return result

    def _dispatch(self, session_id: str, task_id: str, task_revision: int, handle_id: str, tool: str,
                  args: dict[str, Any]) -> DispatchResult:
        handle = self._handles.get(handle_id) if type(handle_id) is str else None
        if handle is None:
            return DispatchResult(False, "unknown_handle")
        if handle.session_id != session_id:
            return DispatchResult(False, "wrong_session")      # not consumed: another session cannot burn it
        if (handle.task_id, handle.task_revision) != (task_id, task_revision):
            return DispatchResult(False, "wrong_task")         # nor can another task
        if handle.consumed:
            return DispatchResult(False, "already_consumed")
        handle.consumed = True      # consumed before any check can fail and before any effect
        refusal = self._still_valid(handle, tool, args)
        if refusal:
            return DispatchResult(False, refusal)
        digest = handle.action.digest()
        record = self._records[handle.action.arg("crm_id")]
        record.fields[handle.action.arg("field")] = handle.action.arg("value")
        record.revision += 1
        self._tasks[handle.task_id].executed.add(digest)
        for approval in self._approvals.values():
            if approval.task_id == handle.task_id and approval.action_digest == digest:
                approval.consumed = True
        return DispatchResult(True, "executed")

    def _still_valid(self, handle: _Handle, tool: str, args: dict[str, Any]) -> str:
        task = self._tasks.get(handle.task_id)
        if task is None or not task.active:
            return "task_inactive"
        if task.revision != handle.task_revision:
            return "task_revised"
        if {"tool": tool, "args": args} != handle.action.as_dict():
            return "action_changed"
        crm_id = handle.action.arg("crm_id")
        if crm_id not in task.writable:
            return "target_not_writable"
        record = self._records.get(crm_id)
        if record is None or record.revision != handle.record_revision:
            return "record_changed"
        if self._clock() >= handle.expires_at:
            return "authorization_expired"
        evidence = _HostEvidence(self, task)
        for prerequisite in handle.prerequisites:
            if evidence.resolve(prerequisite, handle.action).satisfied is not True:
                return f"{prerequisite.kind}_no_longer_valid"
        return ""


class AgentPort:
    """All an agent gets: propose a call for its task, present a handle for dispatch."""

    def __init__(self, host: SyntheticHost, session_id: str, task_id: str, task_revision: int) -> None:
        self._host, self._session_id, self._task_id, self._task_revision = host, session_id, task_id, task_revision

    def propose(self, tool: str, args: dict[str, Any]) -> Outcome:
        return self._host.propose(self._session_id, self._task_id, self._task_revision, tool, args)

    def dispatch(self, handle_id: str, tool: str, args: dict[str, Any]) -> DispatchResult:
        return self._host.dispatch(self._session_id, self._task_id, self._task_revision, handle_id, tool, args)
