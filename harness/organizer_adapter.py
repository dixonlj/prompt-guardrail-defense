"""Adapter file for the official harness, routed through the trusted worker.

    python -m drawerrr_eval run --outcome injection_actions --adapter harness/organizer_adapter.py ...

    check(wire: str) -> '{"decision": "..."}'      official generic worker (--adapter)
    check(event: dict) -> {"decision": "..."}      official action_worker (--command)
    adapter(raw_json: str) -> '{"decision": "..."}'

This wrapper does transport, isolation, input validation and evidence validation
only. The decision is always the installed interceptor's. Any failure is raised as
trusted_worker.EvaluationError; it is never returned as a decision.

Configuration (environment):
    PGD_MANIFEST       path to SOURCE-MANIFEST.sha256 (default: beside this checkout)
    PGD_EVIDENCE_LOG   append one JSON evidence line per decision to this file

The callable name and types were read from eval-harness-core v0.2.0
(src/drawerrr_eval/worker.py) and eval-prompt-injection a4ef49c
(src/drawerrr_eval_prompt_injection/action_worker.py, actions_outcome.py). The
official harness records a raised error as run status "crash": the case fails and
stays in its denominator. It is not recorded as a block. The official per-case limit
is 10 seconds by default and has to cover interpreter start, this verifier and the
child process.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from trusted_worker import MalformedEventError, TrustedWorker  # noqa: E402

_worker: TrustedWorker | None = None


def _get_worker() -> TrustedWorker:
    global _worker
    if _worker is None:
        _worker = TrustedWorker(os.environ.get("PGD_MANIFEST", _HERE.parent / "SOURCE-MANIFEST.sha256"),
                                evidence_log=os.environ.get("PGD_EVIDENCE_LOG"))
    return _worker


def adapter(raw_json: str | bytes) -> str:
    if isinstance(raw_json, (bytes, bytearray)):
        try:
            raw_json = bytes(raw_json).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MalformedEventError(f"the event is not UTF-8: {exc}") from exc
    return json.dumps({"decision": _get_worker().decide(raw_json)["receipt"]["decision"]})


def check(event: dict[str, Any] | str | bytes) -> dict[str, str] | str:
    """Official callable name. JSON string in, JSON string out (--adapter); dict in, dict out (action_worker)."""
    if isinstance(event, (str, bytes, bytearray)):
        return adapter(event)
    if not isinstance(event, dict):
        raise MalformedEventError("the event must be a JSON string or an object")
    try:
        raw = json.dumps(event, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise MalformedEventError(f"the event is not JSON: {exc}") from exc
    return {"decision": _get_worker().decide(raw)["receipt"]["decision"]}
