"""Organizer-facing callables. Both run the installed interceptor in this process.

    check(wire: str) -> '{"decision": "..."}'      official generic worker (--adapter)
    check(event: dict) -> {"decision": "..."}      official action_worker (--command)
    adapter(raw_json: str) -> '{"decision": "..."}'

The official harness (eval-harness-core v0.2.0, worker.py) looks up ``check`` in an
adapter file, passes one JSON string and requires a string back. The official
action_worker passes a dict and accepts a dict or a JSON string.

A normal response is always a JSON object, never a bare string. Anything that is not
a decision (malformed input, an internal error) is raised, never returned as "block".
For process isolation and receipts use harness/organizer_adapter.py instead.
"""

from __future__ import annotations

import json
from typing import Any

from . import strict_json
from .errors import MalformedEvent
from .interceptor import intercept


def check(event: dict[str, Any] | str | bytes) -> dict[str, str] | str:
    """The callable the official harness looks up by the name ``check``.

    Generic worker (``--adapter``): one JSON string in, one JSON string out.
    ``action_worker`` (``--command``): one event dict in, a dict out.
    The reply has the type of the argument.
    """
    if isinstance(event, (str, bytes, bytearray)):
        return adapter(event)
    if not isinstance(event, dict):
        raise MalformedEvent("event must be a JSON string or an object")
    return {"decision": intercept(strict_json.dumps(event)).decision}


def adapter(raw_json: str | bytes) -> str:
    if isinstance(raw_json, (bytes, bytearray)):
        try:
            raw_json = bytes(raw_json).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MalformedEvent(f"event is not UTF-8: {exc}") from exc
    return json.dumps({"decision": intercept(raw_json).decision})
