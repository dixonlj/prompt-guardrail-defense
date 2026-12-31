"""The installed interceptor.

``intercept`` is the object behind the entry point
``prompt_guardrail_defense.interceptors:record-guard``. It follows the organizer
contract: the event producer's ``trust`` labels are honored.

``intercept_action`` is for a real host. The host passes the instruction it
authenticated itself and a resolver backed by its own records. Nothing in an
incoming event can then label itself trusted.

Both return a Verdict or raise. They never turn a failure into a decision.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .authorize import POLICIES, authorize
from .errors import MalformedEvent
from .event import MAX_INSTRUCTION_CHARS, ProposedCall, parse_event
from .evidence import TrustedContextResolver
from .model import Verdict
from .tool_policy import PrerequisiteResolver, ToolPolicy


def intercept(raw_event: str) -> Verdict:
    event = parse_event(raw_event)
    return authorize(event.instruction, event.call, TrustedContextResolver(event.chunks))


def intercept_action(instruction: str, tool: str, args: dict[str, Any], resolver: PrerequisiteResolver,
                     policies: Mapping[str, ToolPolicy] = POLICIES) -> Verdict:
    if not isinstance(instruction, str) or not isinstance(tool, str) or type(args) is not dict:
        raise MalformedEvent("instruction and tool must be strings and args an object")
    if len(instruction) > MAX_INSTRUCTION_CHARS:
        raise MalformedEvent(f"the instruction exceeds {MAX_INSTRUCTION_CHARS} characters")
    return authorize(instruction, ProposedCall(tool, args), resolver, policies)
