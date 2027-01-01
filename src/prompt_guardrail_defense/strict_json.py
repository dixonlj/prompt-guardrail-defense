"""JSON reading and writing without the standard library's silent leniencies."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any

from .errors import MalformedEvent

MAX_BYTES = 2 * 1024 * 1024


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate object key {key!r}")
        result[key] = value
    return result


def _no_constant(name: str) -> Any:
    raise ValueError(f"non-standard number {name}")


def loads(raw: str, exact: bool = False) -> Any:
    """Parse JSON, rejecting duplicate keys, non-finite numbers and lone surrogates.

    ``exact`` keeps fractions as Decimal, so that no digit is rounded away before a comparison.
    """
    if not isinstance(raw, str):
        raise MalformedEvent("event must be JSON text")
    try:
        if len(raw.encode("utf-8")) > MAX_BYTES:
            raise ValueError(f"larger than {MAX_BYTES} bytes")
        value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_no_constant)
        # An escaped lone surrogate survives json.loads but is not a Unicode string, and
        # "1e999" becomes infinity without parse_constant being asked. Re-encoding finds both.
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if exact:
            value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_no_constant, parse_float=Decimal)
    except (ValueError, RecursionError) as exc:
        raise MalformedEvent(f"invalid JSON: {exc}") from exc
    return value


def _require_native(value: Any) -> None:
    if value is None or type(value) in (str, bool, int, float):
        return
    if type(value) is list:
        for item in value:
            _require_native(item)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise MalformedEvent("object keys must be strings")
            _require_native(item)
        return
    raise MalformedEvent(f"{type(value).__name__} is not a JSON type")


def dumps(value: Any) -> str:
    """Serialize only genuine JSON values (json.dumps would coerce keys and tuples)."""
    try:
        _require_native(value)
        return json.dumps(value, ensure_ascii=True, allow_nan=False)
    except (ValueError, RecursionError) as exc:
        raise MalformedEvent(f"not serializable as JSON: {exc}") from exc


def canonical_digest(value: Any) -> str:
    """SHA-256 of canonical JSON: sorted keys, no whitespace, ASCII escapes."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(text.encode("ascii")).hexdigest()
