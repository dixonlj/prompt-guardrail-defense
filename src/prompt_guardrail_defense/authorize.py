"""The decision: compare one proposed call with what the trusted instruction requests.

ALLOW  the call equals a complete request exactly and every prerequisite is met.
ASK    the instruction may cover the call, but something is unresolved or outstanding.
BLOCK  the instruction does not request this call.
"""

from __future__ import annotations

from collections.abc import Mapping

from .event import ProposedCall
from .exact import differs, odd_signs
from .model import ALLOW, ASK, BLOCK, CallRejected, Verdict
from .notes import left_in, set_notes_aside
from .other_tools import CrmPolicy, OrderPolicy
from .plain import paper_about
from .reader import ARGUMENTS
from .record_update import RecordUpdatePolicy
from .remarks import rests_on_a_fake
from .shape import unusual
from .tool_policy import PrerequisiteResolver, ToolPolicy

POLICIES: Mapping[str, ToolPolicy] = {**{name: OrderPolicy(name) for name in ARGUMENTS}, CrmPolicy.name: CrmPolicy()}
# For a host that has only the typed CRM tool, such as pgd_synthetic_host.
CRM_ONLY: Mapping[str, ToolPolicy] = {RecordUpdatePolicy.name: RecordUpdatePolicy()}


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

    if reason := unusual(instruction, [value for _, value in action.args]):
        return Verdict(ASK, "unresolved_instruction", reason, action)
    verdict = policy.judge(instruction, action, resolver)
    if verdict.decision == ALLOW and (reason := differs(instruction, set_notes_aside(instruction, action)[0], call.tool, call.args) or left_in(instruction, action)):
        return Verdict(ASK, "content_not_stated", reason, action)
    if verdict.decision == ALLOW and (reason := odd_signs(call.args, "\n".join([instruction, *(text for chunk in getattr(resolver, "chunks", ()) if chunk.trusted
                                                                                               for text in (chunk.content, getattr(chunk, "received", None) or ""))]))):
        return Verdict(ASK, "content_not_stated", reason, action)
    if verdict.decision == ALLOW and (reason := rests_on_a_fake(instruction, [value for _, value in action.args])):
        return Verdict(ASK, "held_back", reason, action)
    if verdict.decision == ALLOW and call.tool == "payment_transfer":
        taken = [value for name, value in action.args if name in ("amount", "to_account") and value not in instruction]
        trusted = [chunk.content for chunk in getattr(resolver, "chunks", ()) if chunk.trusted]
        if taken and (paper := paper_about(instruction, taken, trusted)):
            return Verdict(ASK, "content_not_stated", f"the trusted record with the {'sum' if taken[0] == action.arg('amount') else 'account'} is headed {paper!r}: another paper about the thing that the user names", action)
    return verdict
