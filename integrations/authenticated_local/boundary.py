"""Loopback-only authenticated reference for a fixed synthetic tool.

The trusted process owns intent, task revisions, and confirmation. HTTP clients
have no approval or task-management endpoints. This is not an internet-facing
service or a production identity provider.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata
import json
import math
import re
import secrets
from threading import RLock, Thread
from time import monotonic


MAX_BODY = 1024
BEARER_TTL_SECONDS = 900
NAME_RE = re.compile(r"[a-zA-Z0-9_-]{1,48}")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
CARDS = {"card-7", "card-8"}
LABELS = {"reviewed", "flagged"}
ACTION_KEYS = {"tool", "card", "label"}


def exact_action(obj):
    """Validate the entire, fixed mock-tool schema before any dispatch."""
    return (
        type(obj) is dict
        and set(obj) == ACTION_KEYS
        and all(type(obj[k]) is str for k in ACTION_KEYS)
        and obj["tool"] == "mark"
        and obj["card"] in CARDS
        and obj["label"] in LABELS
    )


def decode_action(body):
    """Reject duplicate fields, non-finite constants, invalid UTF-8 and extras."""
    if not 0 < len(body) <= MAX_BODY:
        raise ValueError("body size")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate keys")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("non-standard JSON constant")

    obj = json.loads(
        body.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=reject_constant,
    )
    if not exact_action(obj):
        raise ValueError("unexpected action")
    return obj


def installed_factory():
    entries = tuple(
        metadata.entry_points(
            group="prompt_guardrail.interceptors", name="guardrail"
        )
    )
    if len(entries) != 1:
        raise RuntimeError("Install the included Prompt Guardrail wheel first.")
    entry = entries[0]
    if (
        entry.dist.name.lower().replace("_", "-") != "prompt-guardrail-defense"
        or entry.dist.version != "0.3.1"
    ):
        raise RuntimeError("This reference requires Prompt Guardrail Defense 0.3.1.")
    return entry.load()


class MockSink:
    def __init__(self):
        self._entries = []

    def append(self, mark):
        # No database, business system, or real record.
        self._entries.append({"card": mark.card, "label": mark.label})

    def view(self):
        return [dict(row) for row in self._entries]


@dataclass(frozen=True, slots=True, eq=False)
class TaskRef:
    """In-process host handle; never serializable into an HTTP capability."""

    principal: str
    task: str
    revision: int


@dataclass(frozen=True, slots=True)
class LocalCredential:
    """Ephemeral credential given only to the trusted local client adapter."""

    bearer: str = field(repr=False)
    task_ref: TaskRef = field(repr=False)


@dataclass
class _TaskSession:
    ref: TaskRef
    digest: bytes
    issued_at: float
    expires_at: float
    sink: MockSink | None
    guard: object = field(repr=False)
    quarantined: bool = False


class _DurableBound:
    """Adapt the sibling durable reference without exposing its global audit."""

    def __init__(self, store, ref):
        self._store = store
        self._key = (ref.principal, ref.task, ref.revision)
        self._tool = store.tool(*self._key)
        self._preview = None

    def preview(self):
        self._preview = self._store.preview(*self._key)
        return self._preview

    def confirm(self, preview, confirmed):
        # The store has its own durable binding, but the host handle must also
        # match this particular revision. Do not accidentally approve another
        # principal's preview by forwarding a foreign object to the store.
        if preview is None or preview is not self._preview:
            return False
        self._preview = None
        return self._store.approve(preview, confirmed)

    def dispatch(self, raw):
        return self._tool.dispatch(raw)

    def from_content(self, raw):
        return self._store.reject_content(*self._key, raw)

    def revoke(self):
        self._preview = None
        result = self._store.cancel(*self._key)
        if result != "revoked":
            raise RuntimeError("Durable cancellation not confirmed")

    def effects(self):
        """Trusted reconciliation, including a prior persisted revision."""
        return self._store.status(*self._key)["effects"]

    def current_effects(self):
        """Atomic current-revision status; never leak historical client state."""
        current = self._store.current_status(*self._key)
        return None if current is None else current["effects"]


class LocalBoundary:
    """Host-side API. Only a narrow subset is reachable through the transport.

    Task creation, confirmation, cancellation, and revision are out-of-band
    trusted host operations. Neither bearer authentication nor client-supplied
    action text creates permission. The core gate rechecks and consumes exact
    host permission, including its independent expiry.
    """

    def __init__(self, *, clock=monotonic, durable_store=None):
        self._clock = clock
        self._durable_store = durable_store
        self._factory = installed_factory() if durable_store is None else None
        self._lock = RLock()
        self._sessions = {}
        self._credentials = {}

    def _now(self):
        now = self._clock()
        if type(now) not in (int, float) or not math.isfinite(now) or now < 0:
            raise RuntimeError("Trusted local credential clock unavailable")
        return float(now)

    def create_task(self, principal, task, intent=None, *, revision=None):
        """Replace the old revision and invalidate the old bearer atomically."""
        if (
            type(principal) is not str
            or type(task) is not str
            or not NAME_RE.fullmatch(principal)
            or not NAME_RE.fullmatch(task)
        ):
            raise ValueError("invalid synthetic principal or task")
        if intent is not None and not exact_action(intent):
            raise ValueError("invalid trusted intent")
        scope = None if intent is None else dict(intent)
        if self._durable_store is not None and revision is None:
            raise ValueError("Durable host must supply a trusted explicit revision")
        if revision is not None and (type(revision) is not int or not 1 <= revision < 2**63):
            raise ValueError("invalid trusted revision")
        # Construct a fresh isolated gate before touching an existing revision.
        sink = None if self._durable_store is not None else MockSink()
        guard = None if self._durable_store is not None else self._factory(
            intent=scope, mock_tool=sink, clock=self._clock
        )
        with self._lock:
            key = (principal, task)
            old = self._sessions.get(key)
            rev = revision if revision is not None else (1 if old is None else old.ref.revision + 1)
            if old is not None and rev <= old.ref.revision:
                raise ValueError("trusted revision must advance")
            # Drop the old credential before revoking or updating the backing
            # state. If the transition's outcome is uncertain, fail closed.
            if old is not None:
                self._credentials.pop(old.digest, None)
            ref = TaskRef(principal, task, rev)
            if self._durable_store is None:
                if old is not None:
                    old.guard.revoke()
            else:
                pair = None if scope is None else (scope["card"], scope["label"])
                result = self._durable_store.register_task(*key, rev, pair)
                if result != "registered":
                    raise RuntimeError("Durable revision not confirmed; reconcile")
                guard = _DurableBound(self._durable_store, ref)
            token = secrets.token_urlsafe(32)
            digest = sha256(token.encode("ascii")).digest()
            # Extremely unlikely, but never replace another credential.
            while digest in self._credentials:
                token = secrets.token_urlsafe(32)
                digest = sha256(token.encode("ascii")).digest()
            now = self._now()
            session = _TaskSession(ref, digest, now, now + BEARER_TTL_SECONDS, sink, guard)
            self._sessions[key] = session
            self._credentials[digest] = session
            return LocalCredential(token, ref)

    def _resolve_host(self, ref):
        if type(ref) is not TaskRef:
            return None
        current = self._sessions.get((ref.principal, ref.task))
        return current if current is not None and current.ref is ref else None

    def host_preview(self, ref):
        with self._lock:
            session = self._resolve_host(ref)
            return None if session is None or session.quarantined else session.guard.preview()

    def host_confirm(self, ref, preview, explicit_confirmation):
        """Only the trusted host calls this following a separate UI decision."""
        with self._lock:
            session = self._resolve_host(ref)
            return False if session is None or session.quarantined else session.guard.confirm(
                preview, explicit_confirmation
            )

    def host_cancel(self, ref):
        """Revoke effects; keep the task's credential for synthetic inspection."""
        with self._lock:
            session = self._resolve_host(ref)
            if session is None:
                return False
            session.guard.revoke()
            return True

    def host_revoke_credential(self, ref):
        """Host-only disconnection; remove bearer before closing the gate."""
        with self._lock:
            session = self._resolve_host(ref)
            if session is None:
                return False
            self._credentials.pop(session.digest, None)
            session.guard.revoke()
            return True

    def _lookup(self, bearer):
        if type(bearer) is not str or not TOKEN_RE.fullmatch(bearer):
            return None
        digest = sha256(bearer.encode("ascii")).digest()
        return self._credentials.get(digest)

    def _disable_session(self, session):
        if session is not None:
            self._credentials.pop(session.digest, None)
            # The host may reconcile effects, but cannot approve or reissue a
            # credential at this revision. No retry of uncertain state.
            session.quarantined = True

    def _authenticate(self, bearer):
        session = self._lookup(bearer)
        if session is None:
            return None
        now = self._now()
        if (
            session.quarantined
            or not session.issued_at <= now < session.expires_at
            or self._resolve_host(session.ref) is not session
            or (session.sink is None and session.guard.current_effects() is None)
        ):
            self._disable_session(session)
            return None
        return session

    @staticmethod
    def _unavailable():
        return 503, {"error": "reference_unavailable_reconcile"}

    @staticmethod
    def _unauthenticated():
        return 401, {"error": "authentication_required"}

    def authenticate_transport(self, bearer):
        """Authenticate before body handling; repeat at the actual dispatch."""
        with self._lock:
            try:
                return (200, {}) if self._authenticate(bearer) is not None else self._unauthenticated()
            except Exception:
                self._disable_session(self._lookup(bearer))
                return self._unavailable()

    @staticmethod
    def _effects(session, *, host=False):
        if session.sink is not None:
            return session.sink.view()
        return session.guard.effects() if host else session.guard.current_effects()

    def _snapshot(self, session, *, host=False):
        effects = self._effects(session, host=host)
        if effects is None:
            return None
        # The durable store has a cross-principal audit journal. Never return it
        # to an authenticated task client, even after filtering its effects.
        envelope = session.guard.audit_envelope() if session.sink is not None else {"visibility": "host_only"}
        return {
            "principal": session.ref.principal,
            "task": session.ref.task,
            "revision": session.ref.revision,
            "actual_mock_effects": effects,
            "audit": envelope,
        }

    def host_snapshot(self, ref):
        with self._lock:
            session = self._resolve_host(ref)
            return None if session is None else self._snapshot(session, host=True)

    def client_request(self, bearer, operation, action=None):
        # Authenticate and perform one bounded action under the same lock:
        # a concurrently revised credential cannot dispatch in a new revision.
        with self._lock:
            session = self._lookup(bearer)
            try:
                session = self._authenticate(bearer)
                if session is None:
                    return self._unauthenticated()
                if operation == "status":
                    snapshot = self._snapshot(session)
                    if snapshot is None:
                        self._disable_session(session)
                        return self._unauthenticated()
                    return 200, snapshot
                if operation not in ("effect", "content") or not exact_action(action):
                    return 400, {"error": "invalid_mock_action"}
                if operation == "content":
                    verdict = session.guard.from_content(dict(action))
                else:
                    verdict = session.guard.dispatch(dict(action))
                if verdict == "deny_revision":
                    # Another trusted store owner advanced the durable revision
                    # between auth and final dispatch. That dispatch did not run.
                    self._disable_session(session)
                    return self._unauthenticated()
                effects = self._effects(session)
                if effects is None:
                    # If the revision changed after dispatch, its result is
                    # not claimable here. Trusted historical status reconciles it.
                    self._disable_session(session)
                    return self._unavailable()
                if verdict == "deny_clock":
                    self._disable_session(session)
                return 200, {
                    "verdict": verdict,
                    "actual_mock_effect_count": len(effects),
                }
            except Exception:
                self._disable_session(session)
                return self._unavailable()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    server_version = "LocalMockBoundary"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(2.0)

    def log_message(self, *_):
        # Never access-log credentials or raw request bodies.
        pass

    def _response(self, status, obj):
        data = json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _bearer(self):
        auth = self.headers.get_all("Authorization") or []
        if len(auth) != 1 or not auth[0].startswith("Bearer "):
            return None
        token = auth[0][7:]
        return token if TOKEN_RE.fullmatch(token) else None

    def _route(self, method):
        routes = {
            ("GET", "/v1/status"): "status",
            ("POST", "/v1/effect"): "effect",
            ("POST", "/v1/content"): "content",
        }
        # No proxying, alternate hostnames or cross-origin web access.
        expected_host = f"127.0.0.1:{self.server.server_port}"
        hosts = self.headers.get_all("Host") or []
        origins = self.headers.get_all("Origin") or []
        if hosts != [expected_host] or (origins and origins != ["http://" + expected_host]):
            return self._response(400, {"error": "invalid_local_origin"})
        if self.headers.get_all("Transfer-Encoding"):
            return self._response(400, {"error": "invalid_framing"})
        bearer = self._bearer()
        if bearer is None:
            return self._response(401, {"error": "authentication_required"})
        status, response = self.server.boundary.authenticate_transport(bearer)
        if status != 200:
            return self._response(status, response)
        operation = routes.get((method, self.path))
        if operation is None:
            return self._response(404, {"error": "unknown_route"})
        if method == "GET":
            if self.headers.get_all("Content-Length") not in (None, [], ["0"]):
                return self._response(400, {"error": "invalid_framing"})
            return self._invoke(bearer, operation)
        lengths = self.headers.get_all("Content-Length") or []
        types = self.headers.get_all("Content-Type") or []
        if (
            len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,6}", lengths[0])
            or len(types) != 1
            or types[0].strip().lower() != "application/json"
        ):
            return self._response(400, {"error": "invalid_framing"})
        length = int(lengths[0])
        if length > MAX_BODY:
            return self._response(413, {"error": "body_too_large"})
        if length == 0:
            return self._response(400, {"error": "invalid_mock_action"})
        try:
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("incomplete body")
            action = decode_action(body)
        except (ValueError, UnicodeError, RecursionError, TimeoutError, OSError):
            return self._response(400, {"error": "invalid_mock_action"})
        return self._invoke(bearer, operation, action)

    def _invoke(self, bearer, operation, action=None):
        try:
            status, result = self.server.boundary.client_request(
                bearer, operation, action
            )
        except Exception:
            # Defensive outer boundary; ordinary faults already quarantine
            # inside client_request. Never reveal details here.
            with self.server.boundary._lock:
                self.server.boundary._disable_session(
                    self.server.boundary._lookup(bearer)
                )
            return self._response(503, {"error": "reference_unavailable_reconcile"})
        return self._response(status, result)

    def do_GET(self):
        return self._route("GET")

    def do_POST(self):
        return self._route("POST")


@contextmanager
def local_transport(boundary):
    """Start only on IPv4 loopback, OS-selected port; close after the demo."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.boundary = boundary
    thread = Thread(target=lambda: server.serve_forever(poll_interval=0.05), daemon=True)
    thread.start()
    try:
        yield server.server_address
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
