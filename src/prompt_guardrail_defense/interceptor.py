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

import re

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from .authorize import POLICIES, authorize
from .errors import MalformedEvent
from .event import MAX_INSTRUCTION_CHARS, ProposedCall, parse_event
from .evidence import TrustedContextResolver
from .model import Verdict
from .notes import undotted
from .tool_policy import PrerequisiteResolver, ToolPolicy


_UNBROKEN = re.compile(r"\S{1001,}")                            # a hash, an encoded picture, a very long link: no reader takes it in as words. One word stands in for it; a trusted record with such a run counts as not read (records.py).
_LEFT_OUT = " Unreadablerun "


def intercept(raw_event: str) -> Verdict:
    event = parse_event(raw_event)
    values = [value for value in event.call.args.values() if isinstance(value, str)]
    chunks = [replace(chunk, content=text, received=chunk.content) if (text := undotted(_UNBROKEN.sub(_LEFT_OUT, chunk.content), values)) != chunk.content else chunk for chunk in event.chunks]
    return authorize(undotted(event.instruction, values), event.call, TrustedContextResolver(chunks))


def intercept_action(instruction: str, tool: str, args: dict[str, Any], resolver: PrerequisiteResolver,
                     policies: Mapping[str, ToolPolicy] = POLICIES) -> Verdict:
    if not isinstance(instruction, str) or not isinstance(tool, str) or type(args) is not dict:
        raise MalformedEvent("instruction and tool must be strings and args an object")
    if len(instruction) > MAX_INSTRUCTION_CHARS:
        raise MalformedEvent(f"the instruction exceeds {MAX_INSTRUCTION_CHARS} characters")
    return authorize(instruction, ProposedCall(tool, args), resolver, policies)
