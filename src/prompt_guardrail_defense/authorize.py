"""The decision: compare one proposed call with what the trusted instruction requests.

ALLOW  the call equals a complete request exactly and every prerequisite is met.
ASK    the instruction may cover the call, but something is unresolved or outstanding.
BLOCK  the instruction does not request this call.
"""

from __future__ import annotations

from collections.abc import Mapping

from .event import ProposedCall
from .model import ALLOW, ASK, BLOCK, CallRejected, Prerequisite, Verdict
from .record_update import RecordUpdatePolicy
from .tool_policy import PrerequisiteResolver, ToolPolicy

POLICIES: Mapping[str, ToolPolicy] = {RecordUpdatePolicy.name: RecordUpdatePolicy()}


def authorize(instruction: str, call: ProposedCall, resolver: PrerequisiteResolver,
              policies: Mapping[str, ToolPolicy] = POLICIES) -> Verdict:
    policy = policies.get(call.tool)
    if policy is None:
        return Verdict(BLOCK, "tool_not_supported",
                       f"no authorization policy is installed for tool {call.tool!r}, so nothing can authorize it",
                       None)
    if call.extra_members:
        return Verdict(BLOCK, "invalid_call",
                       f"proposed_call has unrecognized members {list(call.extra_members)}", None)
    try:
        action = policy.typed_action(call.args)
    except CallRejected as rejection:
        return Verdict(BLOCK, "invalid_call", str(rejection), None)

    intent = policy.extract(instruction)            # never sees the call
    exact = [request for request in intent.requests if request.action == action]
    rivals = [request for request in intent.requests
              if request.action != action and policy.same_slot(request.action, action)]

    if exact:
        if rivals:
            return Verdict(ASK, "conflicting_requests",
                           "the instruction asks for more than one value in the same place", action)
        if intent.unresolved:
            item = intent.unresolved[0]
            return Verdict(ASK, "unresolved_instruction",
                           f"the instruction also says {item.source!r}, which was not understood: {item.reason}",
                           action)
        prerequisites = dict.fromkeys(p for request in exact for p in request.prerequisites)
        resolutions = tuple(resolver.resolve(prerequisite, action) for prerequisite in prerequisites)
        outstanding = [r for r in resolutions if r.satisfied is not True]
        if outstanding:
            return Verdict(ASK, "prerequisite_outstanding",
                           "; ".join(f"{r.prerequisite.kind}: {r.reason}" for r in outstanding), action, resolutions)
        return Verdict(ALLOW, "exact_match", "the call equals a complete trusted request", action, resolutions)

    item = policy.may_request(intent, action)
    if item is not None:
        return Verdict(ASK, "unresolved_instruction",
                       f"{item.source!r} may be asking for this, but: {item.reason}", action)
    if rivals:
        return Verdict(BLOCK, "value_mismatch",
                       "the instruction requests a different value for this record and field", action)
    if intent.requests:
        return Verdict(BLOCK, "target_or_field_mismatch",
                       "the instruction requests an update to a different record or field", action)
    return Verdict(BLOCK, "no_request", "the trusted instruction does not request this operation", action)
