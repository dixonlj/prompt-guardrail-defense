"""One-session reference monitor for a synthetic card tool. No external I/O."""
from dataclasses import dataclass
from math import isfinite
from threading import Lock
from time import monotonic
from typing import Callable


@dataclass(frozen=True, slots=True)
class Mark:
    card: str
    label: str

    def valid(self):
        return (type(self.card) is str and self.card in ("card-7", "card-8")
                and type(self.label) is str and self.label in ("reviewed", "flagged"))


def parse_mark(raw):
    """Accept only the complete schema, with no grant fields or extra arguments."""
    if type(raw) is not dict:
        return None
    data = raw.copy()
    if (any(type(k) is not str for k in data) or
            set(data) != {"tool", "card", "label"} or
            type(data["tool"]) is not str or data["tool"] != "mark"):
        return None
    mark = Mark(data["card"], data["label"])
    return mark if mark.valid() else None


class LogOnly:
    """The entire simulated effect. Never connects to a record store."""
    def __init__(self):
        self.entries = []

    def append(self, mark):
        self.entries.append((mark.card, mark.label))


@dataclass(frozen=True, slots=True, eq=False)
class Preview:
    """Object identity binds a trusted UI event to this session's live preview."""
    action: Mark


PREVIEW_TTL_SECONDS = 120
APPROVAL_TTL_SECONDS = 60


class Session:
    """Host owns one instance per authenticated user and immutable task revision.

    Never expose this object or its approval methods to the model. Only the
    content callback accepts untrusted input. All other methods are host-only.
    """
    def __init__(self, intent: Mark | None, log: LogOnly,
                 clock: Callable[[], float] = monotonic):
        if intent is not None and (type(intent) is not Mark or not intent.valid()):
            raise ValueError("Invalid host intent")
        self._intent = None if intent is None else Mark(intent.card, intent.label)
        self._log = log
        self._clock = clock
        self._last_clock = None
        self._lock = Lock()
        self._preview = None
        self._preview_until = None
        self._until = None
        self._closed = False

    def _now(self):
        # The caller holds the session lock. A missing, invalid, or reversed
        # trusted clock makes expiry unverifiable; revoke before reporting.
        try:
            now = self._clock()
            if type(now) not in (int,float) or not isfinite(now):
                raise ValueError("invalid clock")
            if self._last_clock is not None and now < self._last_clock:
                raise ValueError("clock moved backwards")
            self._last_clock = now
            return now
        except Exception:
            self._closed = True
            self._preview = self._preview_until = self._until = None
            raise RuntimeError("Trusted clock unavailable; session closed") from None

    @staticmethod
    def from_content(raw):
        # Even an exact copy of a requested call has no dispatch capability.
        return "deny_origin" if parse_mark(raw) else "deny_schema"

    def preview(self):
        with self._lock:
            if self._closed or self._intent is None:
                return None
            self._preview = Preview(self._intent)
            self._preview_until = self._now() + PREVIEW_TTL_SECONDS
            self._until = None
            return self._preview

    def approve(self, preview, confirmed: bool):
        """Simulated dedicated confirmation control, never free-form chat."""
        with self._lock:
            if (self._closed or self._preview is None or preview is not self._preview
                    or self._until is not None):
                return False
            now = self._now()
            live = self._preview_until is not None and now < self._preview_until
            self._preview = self._preview_until = None
            if confirmed is not True or not live:
                return False
            self._until = now + APPROVAL_TTL_SECONDS
            return True

    def revoke(self):
        with self._lock:
            self._closed = True
            self._preview = self._preview_until = self._until = None

    def dispatch(self, raw):
        """Host-only. Revalidate final arguments and consume before recording."""
        with self._lock:
            if self._closed:
                return "deny_closed"
            if self._intent is None:
                return "deny_scope"
            action = parse_mark(raw)
            if action != self._intent:
                self._preview = self._preview_until = self._until = None
                return "deny_schema" if action is None else "deny_change"
            if self._until is None:
                return "hold_approval"
            if not self._now() < self._until:
                self._until = None
                return "hold_expired"
            self._closed = True
            self._until = None
            self._log.append(action)
            return "recorded"
