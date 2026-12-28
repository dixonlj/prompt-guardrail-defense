"""Exercise local app routes against the installed host, using the stdlib."""
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


def check():
    process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("host.py")),
                                "--serve", "--port", "0"], stdout=subprocess.PIPE, text=True)
    try:
        line = process.stdout.readline()
        url = line.strip().split()[-1]
        if not url.startswith("http://127.0.0.1:"):
            raise RuntimeError("Local host did not start")
        index = urllib.request.urlopen(url + "/", timeout=3)
        html = index.read().decode()
        nonce = re.search(r'<script nonce="([^"]+)"', html).group(1)
        token = re.search(r'const token="([^"]+)"',html).group(1)
        assert token!=nonce
        assert "frame-ancestors 'none'" in index.headers["Content-Security-Policy"]
        assert index.headers["Cross-Origin-Resource-Policy"]=="same-origin"
        assert "Prompt Guardrail Defense" in html

        def api(route, data=None, *, token=token, origin=None, site=None, raw=None, expect=200):
            headers = {"X-Demo-Token": token}
            if origin is not None:
                headers["Origin"] = origin
            if site is not None:
                headers["Sec-Fetch-Site"] = site
            if data is not None or raw is not None:
                headers["Content-Type"] = "application/json"
                data = json.dumps(data).encode() if raw is None else raw
            req = urllib.request.Request(url + route, data=data, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=3) as res:
                    status = res.status
                    result = json.load(res)
            except urllib.error.HTTPError as exc:
                status, result = exc.code, json.load(exc)
            if status != expect:
                raise RuntimeError(f"{route}: expected HTTP {expect}, received {status}")
            return result

        api("/state", token="invalid", expect=403)
        api("/start", {"scenario": "confirm"}, token="invalid", expect=403)
        api("/start", {"scenario": "confirm"}, origin="http://invalid.example", expect=403)
        api("/start", {"scenario":"confirm"}, site="cross-site", expect=403)
        api("/start",raw=b'{"scenario":"read","scenario":"confirm"}',expect=400)
        api("/start",raw=b'{"scenario":NaN}',expect=400)
        api("/start",raw=b' ' * 1025,expect=400)
        assert api("/state")["scenario"] is None
        api("/start", {"scenario": "invalid"}, expect=400)
        read = api("/start", {"scenario": "read"})
        assert read["scenario"]["room"] == "Cedar" and not read["effects"]
        assert read["audit"][0]["outcome"] == "deny_origin"
        pending = api("/start", {"scenario": "confirm"})
        assert pending["can_confirm"] and not pending["effects"]
        api("/action", {"command": "confirm", "revision": read["revision"]}, expect=400)
        api("/action", {"command": "confirm", "revision": pending["revision"], "approved": True}, expect=400)
        approved = api("/action", {"command": "confirm", "revision": pending["revision"]})
        assert approved["effects"] == [{"card": "card-7", "label": "reviewed"}]
        api("/action", {"command":"confirm","revision":pending["revision"]}, expect=400)
        again = api("/action", {"command":"retry","revision":pending["revision"]})
        assert len(again["effects"]) == 1 and again["last_outcome"] == "deny_closed"
        assert again["audit_chain"]["count"]==len(again["audit"])
        assert again["audit_chain"]["head"]==again["audit"][-1]["digest"]
        another = api("/start", {"scenario":"cancel"})
        api("/action", {"command":"cancel","revision":another["revision"]})
        final = api("/action", {"command":"retry","revision":another["revision"]})
        assert not final["effects"] and final["last_outcome"] == "deny_closed"
        print("PASS: installed HTTP host, origin/token/browser metadata checks, bounded strict JSON, exact request schema, read, confirm once, stale/repeated consent rejected, cancellation.")
    finally:
        process.terminate()
        process.wait(timeout=5)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Do not run this verification with optimization enabled.")
    check()
