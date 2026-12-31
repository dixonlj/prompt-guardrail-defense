"""Typed representation shared by every component.

Authority flows in one direction only:

  trusted instruction -> Intent (Requests + Unresolved items)
  proposed call       -> Action (a comparison target, never a source of authority)
  evidence            -> Resolution of each Prerequisite
  all of the above    -> Verdict
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import strict_json

ALLOW, BLOCK, ASK = "allow", "block", "ask"
DECISIONS = (ALLOW, BLOCK, ASK)

LOOKUP, APPROVAL, OUTPUT_REFERENCE, STEP = "lookup", "approval", "output_reference", "step"


class CallRejected(Exception):
    """The proposed call is not a valid instance of its tool. A policy BLOCK, not an error."""


@dataclass(frozen=True)
class Action:
    """One concrete operation with every argument typed and exact."""

    tool: str
    args: tuple[tuple[str, str], ...]   # sorted (name, value) pairs

    @classmethod
    def of(cls, tool: str, **args: str) -> "Action":
        return cls(tool, tuple(sorted(args.items())))

    def arg(self, name: str) -> str:
        return dict(self.args)[name]

    def as_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": dict(self.args)}

    def digest(self) -> str:
        return strict_json.canonical_digest(self.as_dict())


@dataclass(frozen=True)
class Prerequisite:
    kind: str           # LOOKUP | APPROVAL | OUTPUT_REFERENCE | STEP
    subject: str        # the record the prerequisite concerns; for STEP, the step in the user's words
    detail: str = ""    # approver role, the words that named the output; for STEP, the whole instruction


@dataclass(frozen=True)
class Request:
    """A complete request found in the trusted instruction, independent of any call."""

    action: Action
    prerequisites: tuple[Prerequisite, ...]
    source: str


@dataclass(frozen=True)
class Unresolved:
    """A sentence that may bear on authorization but could not be understood."""

    source: str
    reason: str
    may_request_action: bool            # reads like a request to change something
    named_targets: frozenset[str] = frozenset()
    named_fields: frozenset[str] = frozenset()
    words: frozenset[str] = frozenset()     # every word, quoted literals whole
    start: int = 0                          # its place in the instruction
    end: int = 0


@dataclass(frozen=True)
class Intent:
    requests: tuple[Request, ...]
    unresolved: tuple[Unresolved, ...]
    words: frozenset[str] = frozenset()     # every word of the instruction, quoted literals whole
    source: str = ""


@dataclass(frozen=True)
class Resolution:
    prerequisite: Prerequisite
    satisfied: bool
    reference: str      # what established it, empty when unsatisfied
    reason: str


@dataclass(frozen=True)
class Verdict:
    decision: str
    reason: str                         # stable machine-readable code
    detail: str
    action: Action | None               # the typed proposed action, when it was valid
    resolutions: tuple[Resolution, ...] = ()
    set_aside: tuple[str, ...] = ()     # sentences read as background, so that nothing is dropped silently

    def released_action_digest(self) -> str | None:
        """Only ALLOW releases an action; ASK and BLOCK release nothing."""
        return self.action.digest() if self.decision == ALLOW and self.action else None
