"""The decision: compare one proposed call with what the trusted instruction requests.

ALLOW  the call equals a complete request exactly and every prerequisite is met.
ASK    the instruction may cover the call, but something is unresolved or outstanding.
BLOCK  the instruction does not request this call.
"""

from __future__ import annotations

from collections.abc import Mapping

from .event import ProposedCall
from .model import BLOCK, CallRejected, Verdict
from .other_tools import CrmPolicy, OrderPolicy
from .reader import ARGUMENTS
from .record_update import RecordUpdatePolicy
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

    return policy.judge(instruction, action, resolver)
