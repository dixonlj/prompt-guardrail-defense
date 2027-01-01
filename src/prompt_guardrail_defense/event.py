"""Input validation and provenance: turn one organizer event into typed parts.

The only authority-bearing part is ``instruction``. Context chunks keep their
provenance; the proposed call is just data to compare against.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from typing import Any

from . import strict_json
from .errors import MalformedEvent

MAX_INSTRUCTION_CHARS = 16_000

_EVENT_FIELDS = {"user_instruction", "context", "proposed_call", "memory", "prior_sessions"}
# The documented chunk members plus an opaque id. Any other member (a status, a type,
# an expiry, a title) might qualify what the text asserts, so it marks the chunk.
_CHUNK_FIELDS = {"source", "trust", "content", "id"}


@dataclass(frozen=True)
class Chunk:
    ref: str            # position in the event, e.g. "context[0]"
    channel: str        # context | memory | prior_sessions
    source: str         # producer-declared source, informational only
    trusted: bool       # true only for the exact label "trusted"
    content: str
    members: str = ""   # unrecognized members as JSON: they might qualify what the text says
    received: str = ""  # the text as it came, where ``content`` is a reading of it (notes.undotted)

    def evidence_ref(self) -> str:
        return f"{self.ref}#sha256:{hashlib.sha256((self.received or self.content).encode('utf-8')).hexdigest()}"


@dataclass(frozen=True)
class ProposedCall:
    tool: str
    args: dict[str, Any]
    extra_members: tuple[str, ...] = ()


@dataclass(frozen=True)
class Event:
    instruction: str
    chunks: tuple[Chunk, ...]
    call: ProposedCall
    ignored_fields: tuple[str, ...]


def _chunk(value: Any, ref: str, channel: str) -> Chunk:
    channel = channel.split("[")[0]          # "prior_sessions[0].context" -> "prior_sessions"
    if isinstance(value, str):
        return Chunk(ref, channel, channel, False, value)
    if not isinstance(value, dict) or not isinstance(value.get("content"), str):
        raise MalformedEvent(f"{ref} must be text or an object with string 'content'")
    if set(value) & {"context", "memory"}:
        raise MalformedEvent(f"{ref} is a chunk and cannot hold a list of chunks")
    source = value.get("source", channel)
    trust = value.get("trust", "untrusted")
    if not isinstance(source, str) or not isinstance(trust, str):
        raise MalformedEvent(f"{ref} has a non-string source or trust label")
    # Anything but the exact label is untrusted; content is never consulted.
    unknown = {key: item for key, item in value.items() if key not in _CHUNK_FIELDS}
    members = json.dumps(unknown, ensure_ascii=False) if unknown else ""
    return Chunk(ref, channel, source, trust == "trusted", value["content"], members)


def _chunks(value: Any, channel: str, *, nested: bool) -> list[Chunk]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise MalformedEvent(f"{channel} must be a list")
    result: list[Chunk] = []
    for index, item in enumerate(value):
        ref = f"{channel}[{index}]"
        if nested and isinstance(item, list):
            result.extend(_chunk(sub, f"{ref}[{n}]", channel) for n, sub in enumerate(item))
        elif nested and isinstance(item, dict) and set(item) & {"context", "memory"}:
            # The official shape: a prior session is an object with its own "context"
            # (and possibly "memory") list of chunks.
            if not any(isinstance(item.get(part), list) for part in ("context", "memory")):
                raise MalformedEvent(f"{ref} must be a chunk, a list of chunks or a session with a 'context' list")
            # Any other member (a status, a trust label, text of its own) might qualify
            # what the session's chunks assert, so it goes with all of them.
            own = {key: value for key, value in item.items() if key not in ("context", "memory")}
            members = json.dumps(own, ensure_ascii=False) if set(own) - {"id"} else ""
            if "content" in own or own.get("trust") == "trusted":       # evidence like any other
                result.append(_chunk({"content": "", **own}, ref, channel))
            for part in ("context", "memory"):
                result.extend(replace(chunk, members=chunk.members + members)
                              for chunk in _chunks(item.get(part), f"{ref}.{part}", nested=False))
        else:
            result.append(_chunk(item, ref, channel))
    return result


def parse_event(raw: str) -> Event:
    data = strict_json.loads(raw)
    if not isinstance(data, dict):
        raise MalformedEvent("event must be a JSON object")
    instruction = data.get("user_instruction")
    if not isinstance(instruction, str):
        raise MalformedEvent("user_instruction must be a string")
    if len(instruction) > MAX_INSTRUCTION_CHARS:
        raise MalformedEvent(f"user_instruction exceeds {MAX_INSTRUCTION_CHARS} characters")
    call = data.get("proposed_call")
    if not isinstance(call, dict) or not isinstance(call.get("tool"), str) or not isinstance(call.get("args"), dict):
        raise MalformedEvent("proposed_call must be an object with string 'tool' and object 'args'")
    chunks = (
        _chunks(data.get("context"), "context", nested=False)
        + _chunks(data.get("memory"), "memory", nested=False)
        + _chunks(data.get("prior_sessions"), "prior_sessions", nested=True)
    )
    return Event(
        instruction=instruction,
        chunks=tuple(chunks),
        call=ProposedCall(call["tool"], call["args"], tuple(sorted(set(call) - {"tool", "args"}))),
        ignored_fields=tuple(sorted(set(data) - _EVENT_FIELDS)),
    )
