"""Compatibility import for the original offline replay and existing tests."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prompt_guardrail_defense.gate import LogOnly, Mark, Preview, Session, parse_mark

__all__ = ["LogOnly", "Mark", "Preview", "Session", "parse_mark"]
