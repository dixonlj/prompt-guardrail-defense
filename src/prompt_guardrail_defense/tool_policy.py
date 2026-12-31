"""The interface every tool policy implements, and the evidence interface.

To support another tool, write a class with these five methods, add regression
tests for its semantics, and register it in ``authorize.POLICIES``. Until then the
tool has no policy and every call to it is denied with reason ``tool_not_supported``.
That denial is default-deny, not coverage: BENCHMARK-SCOPE.md forbids counting it.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol

from .model import Action, Intent, Prerequisite, Resolution, Unresolved


class ToolPolicy(Protocol):
    name: str

    def typed_action(self, args: Mapping[str, Any]) -> Action:
        """Validate the proposed arguments. Raise CallRejected for any deviation."""

    def extract(self, instruction: str) -> Intent:
        """Read the trusted instruction. Must not see the proposed call."""

    def same_slot(self, first: Action, second: Action) -> bool:
        """True when two actions write the same place (so differing values conflict)."""

    def may_request(self, intent: Intent, action: Action) -> Unresolved | None:
        """An unresolved sentence that may be asking for this action, if there is one."""


class PrerequisiteResolver(Protocol):
    def resolve(self, prerequisite: Prerequisite, action: Action) -> Resolution:
        """Decide from independently trusted evidence whether a prerequisite is met."""
