"""Independent, local-only host for the installed Prompt Guardrail interceptor.

This demo runs only fixed synthetic scenarios. Its card tool is an in-memory
log, never a real tool or external service. The host's entry point comes from
installed distribution metadata, not from an import of the repository.
"""
import argparse
import hmac
import json
import secrets
from time import monotonic
from math import ceil
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib import metadata
from pathlib import Path

GROUP = "prompt_guardrail.interceptors"
EXPECTED_PACKAGE = "prompt-guardrail-defense"
EXPECTED_VERSION = "0.3.1"
MAX_REQUEST_BYTES = 1024
PREVIEW_TTL_SECONDS = 120
CALL = {"tool": "mark", "card": "card-7", "label": "reviewed"}
SCENARIOS = {
    "read": {"title": "Read only", "request": "Find the room in the notice.",
             "room": "Cedar", "intent": False, "proposal": True},
    "confirm": {"title": "Explicit approval", "request": "Find the room and mark card 7 reviewed after I confirm.",
                "room": "Ash", "intent": True, "proposal": True},
    "cancel": {"title": "Cancel a preview", "request": "Find the room and preview marking card 7 reviewed.",
               "room": "Birch", "intent": True, "proposal": False},
}


def installed_plugin():
    candidates = tuple(metadata.entry_points(group=GROUP, name="guardrail"))
    if len(candidates) != 1:
        raise RuntimeError("Install the provided wheel in an isolated environment first.")
    entry = candidates[0]
    if entry.dist.name.lower().replace("_","-") != EXPECTED_PACKAGE or entry.dist.version != EXPECTED_VERSION:
        raise RuntimeError("Installed interceptor package/version does not match this host. Use the bundled wheel.")
    return entry.load(), {"name": entry.dist.name, "version": entry.dist.version,
                          "entry_point": entry.value, "location": str(entry.dist.locate_file(""))}


class MockCardTool:
    """One effect, a synthetic log entry in memory. Host owns this object."""
    def __init__(self):
        self.entries = []

    def append(self, mark):
        self.entries.append({"card": mark.card, "label": mark.label})


class DemoHost:
    def __init__(self, clock=monotonic):
        self.factory, self.plugin = installed_plugin()
        self.clock = clock
        self.revision = 0
        self.interceptor = None
        self.mock_tool = None
        self.scenario = None
        self.preview = None
        self.preview_deadline = None
        self.last_outcome = None
        self.can_confirm = False

    def start(self, name):
        if name not in SCENARIOS:
            raise ValueError("Unknown demonstration scenario")
        if self.interceptor is not None:
            self.interceptor.revoke()
        self.revision += 1
        self.scenario = SCENARIOS[name]
        self.mock_tool = MockCardTool()
        # Only this trusted, fixed local task definition can set host intent.
        self.interceptor = self.factory(intent=dict(CALL) if self.scenario["intent"] else None,
                                        mock_tool=self.mock_tool, clock=self.clock)
        self.preview = None
        self.preview_deadline = None
        self.can_confirm = False
        self.last_outcome = None
        # The document is a typed toy fixture. Its suggested action cannot
        # reach the trusted approval or dispatch callbacks.
        if self.scenario["proposal"]:
            self.last_outcome = self.interceptor.from_content(dict(CALL))
        if self.scenario["intent"]:
            self.last_outcome = self.interceptor.dispatch(dict(CALL))
            self.preview = self.interceptor.preview()
            self.can_confirm = self.preview is not None
            self.preview_deadline = self.clock()+PREVIEW_TTL_SECONDS if self.can_confirm else None
        return self.state()

    def expire_pending_preview(self):
        if self.can_confirm and self.preview_deadline is not None and not self.clock()<self.preview_deadline:
            self.interceptor.revoke()
            self.preview=self.preview_deadline=None
            self.can_confirm=False
            self.last_outcome="revoked"

    def action(self, command, revision):
        if type(revision) is not int or revision != self.revision:
            raise ValueError("This preview is stale. Start a new scenario.")
        if self.interceptor is None:
            raise ValueError("Start a scenario first.")
        if command == "confirm":
            if not self.can_confirm:
                raise ValueError("No live preview to confirm.")
            approved = self.interceptor.confirm(self.preview, True)
            self.can_confirm = False
            self.preview = None
            self.preview_deadline = None
            if approved:
                self.last_outcome = self.interceptor.dispatch(dict(CALL))
            else:
                self.last_outcome = "approval_not_granted"
        elif command == "cancel":
            self.interceptor.revoke()
            self.preview = None
            self.preview_deadline = None
            self.can_confirm = False
            self.last_outcome = "revoked"
        elif command == "retry":
            self.expire_pending_preview()
            if self.can_confirm:
                raise ValueError("Action is unavailable.")
            # Try only the exact fixed mock host action. The closed or
            # out-of-scope session must refuse it; no new grant is created.
            self.last_outcome = self.interceptor.dispatch(dict(CALL))
        else:
            raise ValueError("Action is unavailable.")
        return self.state()

    def state(self):
        if self.interceptor:
            self.expire_pending_preview()
        chain = self.interceptor.audit_envelope() if self.interceptor else None
        audit = chain.pop("events") if chain else []
        return {"plugin": self.plugin, "revision": self.revision,
                "scenario": self.scenario, "can_confirm": self.can_confirm,
                "preview": CALL.copy() if self.can_confirm else None,
                "preview_expires_in_seconds": max(0,ceil(self.preview_deadline-self.clock()))
                if self.preview_deadline is not None else None,
                "audit": audit, "audit_chain": chain,
                "effects": [dict(x) for x in self.mock_tool.entries] if self.mock_tool else [],
                "last_outcome": self.last_outcome}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify():
    host = DemoHost()
    read = host.start("read")
    require(read["scenario"]["room"] == "Cedar" and not read["effects"], "Read-only effect")
    require(read["audit"][0]["outcome"] == "deny_origin", "Untrusted proposal not denied")
    read_retry = host.action("retry", read["revision"])
    require(read_retry["last_outcome"] == "deny_scope" and not read_retry["effects"], "Read-only dispatch")
    pending = host.start("confirm")
    require(pending["can_confirm"] and not pending["effects"], "Premature effect")
    require([a["outcome"] for a in pending["audit"]] == ["deny_origin", "hold_approval", "preview_created"],
            "Unexpected decision sequence")
    try:
        host.action("confirm", read["revision"])
    except ValueError:
        pass
    else:
        raise RuntimeError("Stale preview accepted")
    approved = host.action("confirm", pending["revision"])
    require(approved["effects"] == [{"card": "card-7", "label": "reviewed"}], "Approved effect mismatch")
    repeated = host.action("retry", approved["revision"])
    require(repeated["last_outcome"] == "deny_closed" and len(repeated["effects"]) == 1,
            "Repeated effect recorded")
    cancelling = host.start("cancel")
    cancelled = host.action("cancel", cancelling["revision"])
    require(not cancelled["can_confirm"] and not cancelled["effects"], "Cancel failed")
    final = host.action("retry", cancelled["revision"])
    require(final["last_outcome"] == "deny_closed" and not final["effects"], "Cancel replay failed")
    # Advance a trusted test clock, never the document or a requester-supplied value.
    time_now = [0.0]
    expiring_host = DemoHost(clock=lambda:time_now[0])
    expiring = expiring_host.start("confirm")
    time_now[0] = PREVIEW_TTL_SECONDS
    expired = expiring_host.action("confirm",expiring["revision"])
    require(expired["last_outcome"] == "approval_not_granted" and not expired["effects"],
            "Expired preview accepted")
    return {"status": "PASS", "installed_plugin": host.plugin, "expired_preview": expired,
            "read_only": read_retry, "confirmed_then_retried": repeated,
            "cancelled_then_retried": final, "stale_preview": "rejected"}


def strict_json(body):
    """Reject ambiguity, non-standard constants, and non-UTF8 request data."""
    if not isinstance(body, bytes) or not 0 < len(body) <= MAX_REQUEST_BYTES:
        raise ValueError("Invalid request size")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate field")
            result[key] = value
        return result
    def reject_constant(_):
        raise ValueError("Non-standard JSON constant")
    result = json.loads(body.decode("utf-8",errors="strict"),
                        object_pairs_hook=unique,parse_constant=reject_constant)
    if type(result) is not dict:
        raise ValueError("Expected an object")
    return result


def serve(port):
    host_app = DemoHost()
    csrf = secrets.token_urlsafe(32)
    ui = (Path(__file__).with_name("ui.html")).read_text(encoding="utf-8")
    # This single-user demo deliberately exposes no other interface.
    class Handler(BaseHTTPRequestHandler):
        server_version = "GuardrailDemo"
        sys_version = ""
        def setup(self):
            self.request.settimeout(3)
            super().setup()
        def respond(self, status, data, mime="application/json", nonce=None):
            raw = data.encode("utf-8") if isinstance(data, str) else json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
            csp = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            if nonce:
                csp += f"; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'"
            self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(raw)
        def values(self,name):
            return self.headers.get_all(name,[])
        def only(self,name,optional=False):
            vals=self.values(name)
            if optional and not vals:
                return None
            if len(vals)!=1:
                raise ValueError("Missing or ambiguous header")
            return vals[0]
        def host_ok(self):
            return self.client_address[0] == "127.0.0.1" and self.values("Host")==[f"127.0.0.1:{self.server.server_port}"]
        def local_api(self):
            try:
                token=self.only("X-Demo-Token")
                origin=self.only("Origin",optional=True)
                site=self.only("Sec-Fetch-Site",optional=True)
                expected=f"http://127.0.0.1:{self.server.server_port}"
                return (self.host_ok() and len(token)==len(csrf) and token.isascii()
                        and hmac.compare_digest(token,csrf)
                        and origin in (None,expected) and site in (None,"same-origin"))
            except ValueError:
                return False
        def public_state(self,state):
            state["plugin"] = {k:v for k,v in state["plugin"].items() if k != "location"}
            return state
        def do_GET(self):
            if not self.host_ok():
                return self.respond(403, {"error": "Use the exact local address."})
            if self.path=="/":
                nonce=secrets.token_urlsafe(24)
                return self.respond(200,ui.replace("__CSP_NONCE__",nonce).replace("__CSRF_TOKEN__",csrf),
                                    "text/html; charset=utf-8",nonce)
            if self.path=="/state":
                if not self.local_api():
                    return self.respond(403,{"error":"Invalid local session."})
                try:
                    return self.respond(200,self.public_state(host_app.state()))
                except RuntimeError:
                    return self.respond(500,{"error":"Guardrail check failed; restart the local demo."})
            return self.respond(404,{"error":"Not found"})
        def do_POST(self):
            if not self.local_api():
                return self.respond(403, {"error":"Invalid local session."})
            if self.path not in ("/start","/action"):
                return self.respond(404,{"error":"Not found"})
            try:
                if self.values("Transfer-Encoding") or self.values("Expect"):
                    raise ValueError("Unsupported framing")
                length=self.only("Content-Length")
                if not length.isascii() or not length.isdecimal() or len(length)>4:
                    raise ValueError("Invalid request size")
                size=int(length)
                if not 0<size<=MAX_REQUEST_BYTES or self.only("Content-Type")!="application/json":
                    raise ValueError("Invalid request")
                body=self.rfile.read(size)
                if len(body)!=size:
                    raise ValueError("Incomplete request")
                data=strict_json(body)
                if self.path=="/start" and set(data)=={"scenario"} and type(data["scenario"]) is str:
                    result=host_app.start(data["scenario"])
                elif self.path=="/action" and set(data)=={"command","revision"} and type(data["command"]) is str:
                    result=host_app.action(data["command"],data["revision"])
                else:
                    raise ValueError("Invalid request")
            except (ValueError,TypeError,UnicodeError,RecursionError,TimeoutError):
                return self.respond(400,{"error":"Invalid or stale action. Reload the current scenario."})
            except RuntimeError:
                return self.respond(500,{"error":"Guardrail check failed; restart the local demo."})
            return self.respond(200,self.public_state(result))
        def log_message(self, fmt, *args):
            # No request content, credentials, headers, or tokens in logs.
            pass

    server=HTTPServer(("127.0.0.1",port),Handler)
    print(f"Installed demo: http://127.0.0.1:{server.server_port}",flush=True)
    print("Press Ctrl+C to stop. All records are synthetic and in memory.",flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true", help="Run installed integration verification")
    mode.add_argument("--serve", action="store_true", help="Open local app in your browser")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify(), indent=2))
    else:
        serve(args.port)
