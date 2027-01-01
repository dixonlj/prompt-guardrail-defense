"""Per-decision evidence records.

A receipt is written by the same process that made the decision. It lets a verifier
check consistency (this input, this nonce, this decision, this released action). It
is NOT proof of which code ran: a process cannot vouch for itself. Independent
assurance comes from the verifier in harness/trusted_worker.py and from the
integrity of the machine it runs on. See SECURITY.md.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from . import __version__
from .model import Verdict

ENTRY_POINT = "prompt_guardrail_defense.interceptors:record-guard=prompt_guardrail_defense.interceptor:intercept"
PACKAGES = ("pgd_synthetic_host", "prompt_guardrail_defense")


def source_digest() -> str:
    """SHA-256 over 'sha256  relative/path' lines of every installed package file."""
    root = Path(__file__).resolve().parent.parent
    lines = []
    for package in PACKAGES:
        for path in (root / package).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                lines.append(f"{digest}  {path.relative_to(root).as_posix()}\n")
    return hashlib.sha256("".join(sorted(lines, key=lambda line: line.split("  ", 1)[1])).encode("utf-8")).hexdigest()


def build(raw_event: str, verdict: Verdict, nonce: str) -> dict[str, Any]:
    return {
        "kind": "consistency_receipt",
        "candidate_version": __version__,
        "entry_point": ENTRY_POINT,
        "source_digest": source_digest(),
        "event_sha256": hashlib.sha256(raw_event.encode("utf-8")).hexdigest(),
        "nonce": nonce,
        "decision": verdict.decision,
        "reason": verdict.reason,
        "detail": verdict.detail,
        "prerequisites": [
            {"kind": r.prerequisite.kind, "subject": r.prerequisite.subject, "detail": r.prerequisite.detail,
             "satisfied": r.satisfied, "reference": r.reference, "reason": r.reason}
            for r in verdict.resolutions
        ],
        "set_aside": list(verdict.set_aside),
        "released_action_digest": verdict.released_action_digest(),
    }
