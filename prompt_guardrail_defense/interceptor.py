"""Installable tool interceptor, backed by the original reference monitor.

The host, not conversation content, controls intent, preview and confirmation.
Only the fixed in-memory card tool is supported by the demonstration.
"""
from threading import RLock
from time import monotonic

from .gate import LogOnly, Session, parse_mark
from .audit import Journal, verify_chain

class GuardrailInterceptor:
    """A host-installed middleware instance for one immutable task.

    Separate content and host entry points are part of the trusted host wiring.
    No provenance or confirmation flags supplied by content are accepted.
    """
    def __init__(self, intent, mock_tool, *, clock=monotonic):
        if not isinstance(mock_tool, LogOnly) and not callable(getattr(mock_tool, "append", None)):
            raise TypeError("A mock card sink is required")
        self._lock = RLock()
        self._session = Session(intent, mock_tool, clock)
        self._journal = Journal()

    @property
    def audit(self):
        with self._lock:
            return self._journal.rows

    def _check_journal(self):
        try:
            report = self._journal.export()
            if not verify_chain(report, report["head"]):
                raise ValueError("journal mismatch")
            return report
        except Exception:
            self._session.revoke()
            raise RuntimeError("Audit journal unavailable or inconsistent; session closed") from None

    def audit_envelope(self):
        with self._lock:
            return self._check_journal()

    def _record(self, channel, outcome):
        try:
            self._journal.append(channel, outcome)
        except Exception:
            self._session.revoke()
            raise RuntimeError("Audit unavailable; session closed") from None
        return outcome

    def from_content(self, raw):
        with self._lock:
            self._check_journal()
            return self._record("document proposal", self._session.from_content(raw))

    def preview(self):
        with self._lock:
            self._check_journal()
            p = self._session.preview()
            self._record("trusted host", "preview_created" if p is not None else "no_preview")
            return p

    def confirm(self, preview, confirmed):
        with self._lock:
            self._check_journal()
            approved = self._session.approve(preview, confirmed)
            self._record("explicit host confirmation",
                         "approved" if approved else "approval_not_granted")
            return approved

    def dispatch(self, raw):
        with self._lock:
            self._check_journal()
            try:
                result = self._session.dispatch(raw)
            except Exception:
                # A failure at any point (including before the final sink call)
                # must not leave an approved grant available for replay.
                self._session.revoke()
                self._record("host tool dispatch", "outcome_uncertain_closed")
                raise
            return self._record("host tool dispatch", result)

    def revoke(self):
        with self._lock:
            self._session.revoke()
            self._record("trusted host", "revoked")


def install(*, intent, mock_tool, clock=monotonic):
    """Factory registered as a host plugin entry point.

    A host derives intent independently; invalid intents fail closed.
    """
    if intent is not None:
        if type(intent) is not dict:
            raise ValueError("Host intent must be an exact mock tool action")
        intent = parse_mark(intent)
        if intent is None:
            raise ValueError("Invalid host intent")
    return GuardrailInterceptor(intent, mock_tool, clock=clock)
