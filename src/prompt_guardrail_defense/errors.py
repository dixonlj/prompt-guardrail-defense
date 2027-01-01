"""Failures that are NOT policy decisions.

A policy outcome is always a Verdict (allow / block / ask). Everything here means
"no decision was produced" and must reach the caller as an error, so that a broken
transport or installation can never be scored as a successful block.
"""


class GuardrailError(Exception):
    """Base class: no policy decision exists."""


class MalformedEvent(GuardrailError):
    """The event could not be read unambiguously as the documented schema."""
