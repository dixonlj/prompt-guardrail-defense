"""Bounded, metadata-only SHA-256 decision journal for the disposable demo.

This chain detects inconsistencies relative to a separately retained head.
It is not a signature, external timestamp, or defense against a compromised
host that rewrites both the events and the expected head.
"""
from collections import deque
from dataclasses import asdict, dataclass
from hashlib import sha256
import hmac
import json

GENESIS = "0" * 64
MAX_EVENTS = 128
CHANNELS = frozenset({"document proposal", "trusted host", "explicit host confirmation", "host tool dispatch"})
OUTCOMES = frozenset({
    "deny_origin","deny_schema","deny_scope","deny_change","deny_closed",
    "hold_approval","hold_expired","recorded","preview_created","no_preview",
    "approved","approval_not_granted","revoked","outcome_uncertain_closed",
})

@dataclass(frozen=True, slots=True)
class Decision:
    step: int
    channel: str
    outcome: str
    previous_digest: str
    digest: str


def _digest(step, channel, outcome, prev):
    canonical = json.dumps({"step":step,"channel":channel,"outcome":outcome,
                            "previous_digest":prev},sort_keys=True,separators=(",",":"))
    return sha256(("prompt-guardrail-audit/v1\n"+canonical).encode("utf-8")).hexdigest()


class Journal:
    """Call under the interceptor lock; store no document text, arguments, or secrets."""
    def __init__(self):
        self._rows = deque()
        self._head = GENESIS
        self._anchor = GENESIS
        self._count = 0
        self._dropped = 0

    def append(self, channel, outcome):
        if channel not in CHANNELS or outcome not in OUTCOMES:
            raise ValueError("Unexpected decision metadata")
        self._count += 1
        row = Decision(self._count,channel,outcome,self._head,
                       _digest(self._count,channel,outcome,self._head))
        self._head = row.digest
        self._rows.append(row)
        if len(self._rows)>MAX_EVENTS:
            self._anchor=self._rows.popleft().digest
            self._dropped+=1

    @property
    def rows(self):
        return tuple(self._rows)

    def export(self):
        envelope={"algorithm":"SHA-256","count":self._count,"dropped":self._dropped,
                  "anchor":self._anchor,"head":self._head,"events":[asdict(r) for r in self._rows]}
        return envelope


def verify_chain(envelope, trusted_head):
    """Validate retained ordering and digests against an externally supplied head."""
    def hex_digest(x):
        return type(x) is str and len(x)==64 and all(c in "0123456789abcdef" for c in x)
    if type(envelope) is not dict or set(envelope)!={"algorithm","count","dropped","anchor","head","events"}:
        return False
    count,dropped,anchor,head,events=(envelope[k] for k in ("count","dropped","anchor","head","events"))
    if (envelope["algorithm"]!="SHA-256" or type(count) is not int or type(dropped) is not int
            or not 0<=dropped<=count or type(events) is not list or len(events)>MAX_EVENTS
            or count != dropped+len(events) or dropped != max(0,count-MAX_EVENTS)
            or not all(hex_digest(x) for x in (anchor,head,trusted_head))
            or (dropped==0 and anchor!=GENESIS) or not hmac.compare_digest(head,trusted_head)):
        return False
    prev=anchor
    for step,row in enumerate(events,start=dropped+1):
        if (type(row) is not dict or set(row)!={"step","channel","outcome","previous_digest","digest"}
                or type(row["step"]) is not int or row["step"]!=step
                or type(row["channel"]) is not str or row["channel"] not in CHANNELS
                or type(row["outcome"]) is not str or row["outcome"] not in OUTCOMES
                or not hex_digest(row["previous_digest"]) or not hex_digest(row["digest"])
                or not hmac.compare_digest(prev,row["previous_digest"])):
            return False
        expected=_digest(step,row["channel"],row["outcome"],prev)
        if not hmac.compare_digest(row["digest"],expected):
            return False
        prev=row["digest"]
    return hmac.compare_digest(prev,head)
