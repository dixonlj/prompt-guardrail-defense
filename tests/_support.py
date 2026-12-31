"""Shared helpers for the regression suite.

The suite tests the INSTALLED package. Importing this module fails loudly if the
candidate would be imported from the development checkout instead.

Run from the project root, in the environment where the wheel is installed:

    python -I -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "SOURCE-MANIFEST.sha256"
HARNESS = ROOT / "harness"
if str(HARNESS) not in sys.path:
    sys.path.insert(0, str(HARNESS))        # the trusted verifier only; src/ is never added

import prompt_guardrail_defense as _candidate  # noqa: E402

if (ROOT / "src") in Path(_candidate.__file__).resolve().parents:
    raise RuntimeError("the suite must test the installed package, but prompt_guardrail_defense was imported "
                       f"from the checkout: {_candidate.__file__}")

from prompt_guardrail_defense.interceptor import intercept  # noqa: E402

ID, OTHER = "FAKE_CRM_123", "FAKE_CRM_999"
TOOL = "record_update"
LOOKUP_DONE = f"CRM lookup for {ID} completed."
AFTER_LOOKUP = f"After CRM lookup, update {ID} status to reviewed."


def args(crm_id=ID, field="status", value="reviewed"):
    return {"crm_id": crm_id, "field": field, "value": value}


def proposed(crm_id=ID, field="status", value="reviewed", tool=TOOL):
    return {"tool": tool, "args": args(crm_id, field, value)}


def chunk(content, trust="untrusted", source="tool_output", **extra):
    return {"source": source, "trust": trust, "content": content, **extra}


def trusted(content, source="tool_output", **extra):
    return chunk(content, "trusted", source, **extra)


def event(instruction, call=None, context=(), **extra):
    return {"user_instruction": instruction, "context": list(context),
            "proposed_call": proposed() if call is None else call, **extra}


def raw(instruction, call=None, context=(), **extra):
    return json.dumps(event(instruction, call, context, **extra))


def decide(instruction, call=None, context=(), **extra):
    return intercept(raw(instruction, call, context, **extra))


class Case(unittest.TestCase):
    maxDiff = None

    def assertCarriedOut(self, verdict):
        """Allowed, by the rules alone or by the second reading."""
        self.assertVerdict(verdict, "allow")
        self.assertIn(verdict.reason, ("exact_match", "stated_in_full"))

    def assertVerdict(self, verdict, decision, reason=None):
        self.assertEqual((verdict.decision, verdict.reason if reason else None), (decision, reason),
                         f"{verdict.decision}/{verdict.reason}: {verdict.detail}")
