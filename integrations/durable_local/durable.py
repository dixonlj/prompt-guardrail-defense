"""Durable, host-controlled authorization for one local synthetic tool.

No external effects, services, untrusted process execution or network I/O.
The host must authenticate principals and keep task/approval methods off the
model's tool surface. This module is a reference, not an auth service.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import hmac
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

PREVIEW_TTL = 120
GRANT_TTL = 60
IDENTIFIER = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
GENESIS = "0" * 64
CARDS = frozenset({"card-7", "card-8"})
LABELS = frozenset({"reviewed", "flagged"})


class StateUnavailable(RuntimeError):
    """State fault; host must disable credentials and reconcile before a new revision."""

    def __init__(self, message, *, outcome="unknown", quarantined=False):
        super().__init__(message)
        self.outcome = outcome
        self.quarantined = quarantined


@dataclass(frozen=True, slots=True)
class Preview:
    principal: str
    task: str
    revision: int
    action: tuple[str, str]
    nonce: str
    expires_at: float


class ToolBoundary:
    """The only model-facing method is dispatch; its scope is fixed by the host."""

    __slots__ = ("_store", "_scope")

    def __init__(self, store, principal, task, revision):
        self._store = store
        self._scope = principal, task, revision

    def dispatch(self, raw):
        return self._store._dispatch(*self._scope, raw)


def _key(principal, task, revision):
    if not all(type(v) is str and IDENTIFIER.fullmatch(v) for v in (principal, task)):
        raise ValueError("Use bounded synthetic principal/task identifiers")
    if type(revision) is not int or not 1 <= revision < 2**63:
        raise ValueError("Revision must be a positive signed 64-bit integer")
    return principal, task, revision


def _intent(value):
    if value is None:
        return None
    if (type(value) is not tuple or len(value) != 2
            or type(value[0]) is not str or type(value[1]) is not str
            or value[0] not in CARDS or value[1] not in LABELS):
        raise ValueError("Intent must be a fixed synthetic (card, label) pair")
    return value


def _parse(raw):
    if (type(raw) is not dict or any(type(k) is not str for k in raw)
            or set(raw) != {"tool", "card", "label"}):
        return None
    if type(raw["tool"]) is not str or raw["tool"] != "mark":
        return None
    if (type(raw["card"]) is not str or type(raw["label"]) is not str
            or raw["card"] not in CARDS or raw["label"] not in LABELS):
        return None
    return raw["card"], raw["label"]


def _digest(previous, seq, principal, task, revision, event, outcome):
    data = json.dumps([seq, principal, task, revision, event, outcome],
                      separators=(",", ":"), ensure_ascii=True)
    return sha256((previous + "\n" + data).encode()).hexdigest()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    principal TEXT NOT NULL, task TEXT NOT NULL, revision INTEGER NOT NULL,
    card TEXT, label TEXT, closed INTEGER NOT NULL CHECK(closed IN (0,1)),
    last_time REAL NOT NULL,
    preview_hash TEXT, preview_expires REAL, grant_expires REAL,
    PRIMARY KEY(principal,task)
);
CREATE TABLE IF NOT EXISTS effects (
    principal TEXT NOT NULL, task TEXT NOT NULL, revision INTEGER NOT NULL,
    card TEXT NOT NULL, label TEXT NOT NULL,
    PRIMARY KEY(principal,task,revision)
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY,
    principal TEXT NOT NULL, task TEXT NOT NULL, revision INTEGER NOT NULL,
    event TEXT NOT NULL, outcome TEXT NOT NULL,
    previous TEXT NOT NULL, digest TEXT NOT NULL
);
"""


class DurableStore:
    """Trusted host-owned SQLite store; no model-facing registration or approval API."""

    def __init__(self, db_path, *, clock=time.time, timeout=5.0):
        self._path = Path(db_path)
        if str(db_path) == ":memory:" or self._path.is_symlink():
            raise ValueError("Use a private, persistent local database file")
        # The caller owns and protects this directory, including SQLite sidecars.
        try:
            fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        self._clock = clock
        self._timeout = timeout
        # Process-local fallback only; cannot survive a complete database outage.
        self._unconfirmed_faults = set()
        conn = self._connection()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
        finally:
            conn.close()

    def _connection(self):
        db = sqlite3.connect(self._path, timeout=self._timeout, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _commit(self, db):
        db.commit()

    def _quarantine(self, db, key, registering=False):
        """Close current affected revision without trusting the clock."""
        row = self._task(db, key)
        if row is None or (row["revision"] != key[2]
                           and not (registering and row["revision"] < key[2])):
            return
        scope = (*key[:2], row["revision"])
        self._clear(db, scope, close=True)
        self._audit(db, scope, "fault", "quarantined")

    def _recover_quarantine(self, key, registering):
        """Best effort after losing the original transaction or commit receipt."""
        db = None
        try:
            db = self._connection()
            db.execute("BEGIN IMMEDIATE")
            self._check_audit(db)
            self._quarantine(db, key, registering)
            db.commit()
            return True
        except Exception:
            return False
        finally:
            if db is not None:
                db.close()

    @contextmanager
    def _transaction(self, key, *, registering=False):
        """Quarantine a failed operation in the same writer lock when possible."""
        if key in self._unconfirmed_faults:
            raise StateUnavailable("Scope requires trusted recovery and a newer revision")
        db = None
        phase = "open"
        try:
            db = self._connection()
            db.execute("BEGIN IMMEDIATE")
            self._check_audit(db)
            db.execute("SAVEPOINT operation")
            phase = "operation"
            try:
                yield db
            except Exception as exc:
                # A successful rollback to the savepoint proves the attempted
                # operation had no effect; retain the write lock while closing.
                db.execute("ROLLBACK TO operation")
                phase = "rolled_back"
                db.execute("RELEASE operation")
                self._quarantine(db, key, registering)
                db.commit()
                raise StateUnavailable("Operation rolled back; scope quarantined",
                                       outcome="no_effect", quarantined=True) from exc
            db.execute("RELEASE operation")
            phase = "commit"
            self._commit(db)
        except Exception as exc:
            if isinstance(exc, StateUnavailable) and exc.quarantined:
                raise
            outcome = "unknown" if phase == "commit" else "no_effect"
            if db is not None:
                try:
                    if db.in_transaction:
                        db.rollback()
                except sqlite3.Error:
                    outcome = "unknown"
                finally:
                    db.close()
                    db = None
            quarantined = self._recover_quarantine(key, registering)
            if not quarantined:
                self._unconfirmed_faults.add(key)
            raise StateUnavailable("State fault; reconcile, disable credentials, require a new revision",
                                   outcome=outcome, quarantined=quarantined) from exc
        finally:
            if db is not None:
                db.close()

    def _now(self):
        try:
            value = self._clock()
            if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 2**53 - PREVIEW_TTL:
                return float(value)
        except Exception:
            pass
        return None

    def _check_audit(self, db):
        rows = [dict(row) for row in db.execute("SELECT * FROM audit ORDER BY seq")]
        head = rows[-1]["digest"] if rows else GENESIS
        if not verify_audit({"head": head, "events": rows}, head):
            raise StateUnavailable("Local journal consistency check failed")

    def _audit(self, db, key, event, outcome):
        prior = db.execute("SELECT seq,digest FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        seq, previous = (prior["seq"] + 1, prior["digest"]) if prior else (1, GENESIS)
        digest = _digest(previous, seq, *key, event, outcome)
        db.execute("INSERT INTO audit VALUES(?,?,?,?,?,?,?,?)",
                   (seq, *key, event, outcome, previous, digest))
        return outcome

    def _task(self, db, key):
        return db.execute("SELECT * FROM tasks WHERE principal=? AND task=?", key[:2]).fetchone()

    def _clear(self, db, key, close=False):
        db.execute("""UPDATE tasks SET preview_hash=NULL,preview_expires=NULL,grant_expires=NULL,
                    closed=CASE WHEN ? THEN 1 ELSE closed END
                    WHERE principal=? AND task=? AND revision=?""",
                   (int(close), *key))

    def _current(self, db, key, event):
        """Return (row,error,now); prevent rollback from reactivating an old approval."""
        row = self._task(db, key)
        if row is None:
            return None, self._audit(db, key, event, "deny_scope"), None
        if row["revision"] != key[2]:
            return None, self._audit(db, key, event, "deny_revision"), None
        now = self._now()
        if now is None or now < row["last_time"]:
            self._clear(db, key, close=True)
            return None, self._audit(db, key, event, "deny_clock"), None
        db.execute("UPDATE tasks SET last_time=? WHERE principal=? AND task=? AND revision=?",
                   (now, *key))
        return row, None, now

    def register_task(self, principal, task, revision, intent=None):
        """Host-only task creation/revision; no approval is inherited."""
        key = _key(principal, task, revision)
        intent = _intent(intent)
        card, label = intent or (None, None)
        with self._transaction(key, registering=True) as db:
            now = self._now()
            old = self._task(db, key)
            if old is not None:
                if revision <= old["revision"]:
                    return self._audit(db, key, "register", "deny_revision")
                if now is None or now < old["last_time"]:
                    self._clear(db, (principal, task, old["revision"]), close=True)
                    return self._audit(db, key, "register", "deny_clock")
            if now is None:
                return self._audit(db, key, "register", "deny_clock")
            db.execute("""INSERT INTO tasks VALUES(?,?,?,?,?,0,?,NULL,NULL,NULL)
                          ON CONFLICT(principal,task) DO UPDATE SET
                          revision=excluded.revision,card=excluded.card,label=excluded.label,
                          closed=0,last_time=excluded.last_time,preview_hash=NULL,
                          preview_expires=NULL,grant_expires=NULL""",
                       (*key, card, label, now))
            return self._audit(db, key, "register", "registered")

    def preview(self, principal, task, revision):
        """Host-only exact preview; replaces any prior pending or granted permission."""
        key = _key(principal, task, revision)
        with self._transaction(key) as db:
            row, error, now = self._current(db, key, "preview")
            if error:
                return None
            if row["closed"] or row["card"] is None:
                self._audit(db, key, "preview", "no_preview")
                return None
            nonce = secrets.token_hex(16)
            expires = now + PREVIEW_TTL
            db.execute("""UPDATE tasks SET preview_hash=?,preview_expires=?,grant_expires=NULL
                          WHERE principal=? AND task=? AND revision=?""",
                       (sha256(nonce.encode()).hexdigest(), expires, *key))
            self._audit(db, key, "preview", "preview_created")
            return Preview(*key, (row["card"], row["label"]), nonce, expires)

    def approve(self, preview, confirmed):
        """Host-only dedicated confirmation; a model string or truthy value is not consent."""
        if type(preview) is not Preview:
            return False
        key = _key(preview.principal, preview.task, preview.revision)
        with self._transaction(key) as db:
            row, error, now = self._current(db, key, "confirm")
            if error:
                return False
            if (row["closed"] or row["preview_hash"] is None
                    or type(preview.nonce) is not str or not re.fullmatch(r"[0-9a-f]{32}", preview.nonce)
                    or not hmac.compare_digest(row["preview_hash"], sha256(preview.nonce.encode()).hexdigest())
                    or type(preview.action) is not tuple or len(preview.action) != 2
                    or any(type(value) is not str for value in preview.action)
                    or preview.action != (row["card"], row["label"])
                    or type(preview.expires_at) is not float
                    or preview.expires_at != row["preview_expires"]):
                self._audit(db, key, "confirm", "approval_not_granted")
                return False
            accepted = confirmed is True and now < row["preview_expires"]
            db.execute("""UPDATE tasks SET preview_hash=NULL,preview_expires=NULL,grant_expires=?
                          WHERE principal=? AND task=? AND revision=?""",
                       (now + GRANT_TTL if accepted else None, *key))
            self._audit(db, key, "confirm", "approved" if accepted else "approval_not_granted")
            return accepted

    def cancel(self, principal, task, revision):
        """Host-only revocation; persisted across restarts."""
        key = _key(principal, task, revision)
        with self._transaction(key) as db:
            _, error, _ = self._current(db, key, "cancel")
            if error:
                return error
            self._clear(db, key, close=True)
            return self._audit(db, key, "cancel", "revoked")

    def reject_content(self, principal, task, revision, raw):
        """Host preflight for a document proposal; never consumes an approval."""
        key = _key(principal, task, revision)
        with self._transaction(key) as db:
            _, error, _ = self._current(db, key, "content")
            if error:
                return error
            return self._audit(db, key, "content", "deny_origin" if _parse(raw) else "deny_schema")

    def tool(self, principal, task, revision):
        """Host binds identity/task/revision before registering the model-facing tool."""
        return ToolBoundary(self, *_key(principal, task, revision))

    def _dispatch(self, principal, task, revision, raw):
        key = _key(principal, task, revision)
        with self._transaction(key) as db:
            row, error, now = self._current(db, key, "dispatch")
            if error:
                return error
            if row["closed"]:
                return self._audit(db, key, "dispatch", "deny_closed")
            if row["card"] is None:
                return self._audit(db, key, "dispatch", "deny_scope")
            action = _parse(raw)
            if action != (row["card"], row["label"]):
                self._clear(db, key)
                return self._audit(db, key, "dispatch", "deny_schema" if action is None else "deny_change")
            if row["grant_expires"] is None:
                return self._audit(db, key, "dispatch", "hold_approval")
            if now >= row["grant_expires"]:
                self._clear(db, key)
                return self._audit(db, key, "dispatch", "hold_expired")
            # One transaction: close permission, materialize only a synthetic
            # effect, append its audit event. The UNIQUE key is a second
            # invariant against duplicate effects across processes/restarts.
            self._clear(db, key, close=True)
            db.execute("INSERT INTO effects VALUES(?,?,?,?,?)", (*key, *action))
            return self._audit(db, key, "dispatch", "recorded")

    def status(self, principal, task, revision):
        """Trusted read-only reconciliation of local synthetic effects."""
        key = _key(principal, task, revision)
        db = None
        try:
            db = self._connection()
            rows = db.execute("SELECT card,label FROM effects WHERE principal=? AND task=? AND revision=?",
                              key).fetchall()
            return {"effect_count": len(rows), "effects": [dict(row) for row in rows]}
        except sqlite3.Error as exc:
            raise StateUnavailable("Unable to reconcile synthetic effect") from exc
        finally:
            if db is not None:
                db.close()

    def current_status(self, principal, task, revision):
        """Host-only current-revision snapshot; stale/unknown revisions return None."""
        key = _key(principal, task, revision)
        if key in self._unconfirmed_faults:
            raise StateUnavailable("Scope requires trusted recovery and a newer revision")
        db = None
        try:
            db = self._connection()
            db.execute("BEGIN")
            self._check_audit(db)
            row = self._task(db, key)
            if row is None or row["revision"] != revision:
                return None
            rows = db.execute("SELECT card,label FROM effects WHERE principal=? AND task=? AND revision=?",
                              key).fetchall()
            return {"effect_count": len(rows), "effects": [dict(row) for row in rows]}
        except sqlite3.Error as exc:
            raise StateUnavailable("Unable to read current synthetic scope") from exc
        finally:
            if db is not None:
                db.close()

    def audit_envelope(self):
        """Trusted local audit inspection, not a model tool."""
        db = self._connection()
        try:
            rows = [dict(row) for row in db.execute("SELECT * FROM audit ORDER BY seq")]
            return {"head": rows[-1]["digest"] if rows else GENESIS, "events": rows}
        finally:
            db.close()


def verify_audit(envelope, retained_head):
    """Check order and hashes against a separately retained trusted head."""
    if type(envelope) is not dict or set(envelope) != {"head", "events"}:
        return False
    if envelope["head"] != retained_head or type(envelope["events"]) is not list:
        return False
    previous = GENESIS
    try:
        for seq, row in enumerate(envelope["events"], 1):
            if set(row) != {"seq","principal","task","revision","event","outcome","previous","digest"}:
                return False
            if row["seq"] != seq or row["previous"] != previous:
                return False
            digest = _digest(previous, seq, row["principal"], row["task"], row["revision"],
                             row["event"], row["outcome"])
            if digest != row["digest"]:
                return False
            previous = digest
    except (TypeError, ValueError, KeyError):
        return False
    return previous == retained_head
