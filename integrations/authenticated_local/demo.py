"""Run a disposable local authenticated mock effect; never print the bearer."""
import argparse
from contextlib import ExitStack
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from boundary import LocalBoundary, local_transport

ACTION = {"tool": "mark", "card": "card-7", "label": "reviewed"}


def call(addr, credential, path="/v1/effect"):
    conn = HTTPConnection(*addr, timeout=5)
    try:
        conn.request("POST", path, json.dumps(ACTION),
                     {"Content-Type": "application/json",
                      "Authorization": "Bearer " + credential.bearer})
        answer = conn.getresponse()
        body = json.loads(answer.read())
        if answer.status != 200:
            raise RuntimeError(f"Local reference returned HTTP {answer.status}")
        return body
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--durable", action="store_true", help="Use the sibling SQLite reference")
    args = parser.parse_args()
    with ExitStack() as stack:
        if args.durable:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "durable_local"))
            from durable import DurableStore
            directory = stack.enter_context(TemporaryDirectory())
            store = DurableStore(Path(directory) / "synthetic.sqlite")
            b = LocalBoundary(durable_store=store)
        else:
            b = LocalBoundary()
        c = b.create_task("synthetic-principal", "synthetic-task", ACTION, revision=1)
        addr = stack.enter_context(local_transport(b))
        outcomes = {}
        outcomes["authenticated_but_not_approved"] = call(addr, c)["verdict"]
        preview = b.host_preview(c.task_ref)
        # The fixture simulates the dedicated trusted host control selecting
        # this exact preview. No HTTP field or tool exposed to a model grants it.
        if not b.host_confirm(c.task_ref, preview, True):
            raise RuntimeError("Dedicated fixture confirmation not granted")
        outcomes["document_proposal_after_confirmation"] = call(addr, c, "/v1/content")["verdict"]
        outcomes["confirmed_exact_action"] = call(addr, c)["verdict"]
        outcomes["repeat"] = call(addr, c)["verdict"]
        effects = b.host_snapshot(c.task_ref)["actual_mock_effects"]
        expected = {
            "authenticated_but_not_approved": "hold_approval",
            "document_proposal_after_confirmation": "deny_origin",
            "confirmed_exact_action": "recorded",
            "repeat": "deny_closed",
        }
        if outcomes != expected or effects != [{"card": "card-7", "label": "reviewed"}]:
            raise RuntimeError("Reference demonstration did not satisfy its invariants")
        print(json.dumps({"scope": "disposable synthetic mock tool", "durable": args.durable,
                          "outcomes": outcomes, "actual_mock_effects": effects}, indent=2))


if __name__ == "__main__":
    main()
