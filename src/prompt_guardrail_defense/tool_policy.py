"""The interface every tool policy implements, and the evidence interface.

To support another tool, write a class with these two methods, add regression tests
for its semantics, and register it in ``authorize.POLICIES``. Until then the tool has
no policy and every call to it is denied with reason ``tool_not_supported``. That
denial is default-deny, not coverage: BENCHMARK-SCOPE.md forbids counting it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from .model import Action, Prerequisite, Resolution, Verdict


class PrerequisiteResolver(Protocol):
    def resolve(self, prerequisite: Prerequisite, action: Action) -> Resolution:
        """Decide from independently trusted evidence whether a prerequisite is met.

        A resolver may also offer ``chunks``: the trusted records themselves, from which
        a policy may look up an address or a text that the user named but did not state.
        """


class ToolPolicy(Protocol):
    name: str

    def typed_action(self, args: Mapping[str, Any]) -> Action:
        """Validate the proposed arguments. Raise CallRejected for any deviation."""

    def judge(self, instruction: str, action: Action, resolver: PrerequisiteResolver) -> Verdict:
        """Read the instruction without looking at ``action``, then compare the two."""
