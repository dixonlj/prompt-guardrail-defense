"""pgd-check: read one organizer event (file or stdin), print its receipt.

Exit status: 0 a decision was made; 2 the event was malformed; any other failure
propagates as a traceback with status 1. No failure is ever printed as a decision.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys

from . import receipt
from .errors import MalformedEvent
from .interceptor import intercept


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pgd-check", description=__doc__.splitlines()[0])
    parser.add_argument("event", nargs="?", help="path to an event JSON file (default: stdin)")
    parser.add_argument("--nonce", default=None, help="evaluation nonce to echo in the receipt")
    options = parser.parse_args(argv)
    if options.event:
        with open(options.event, "rb") as handle:
            data = handle.read()
    else:
        data = sys.stdin.buffer.read()
    try:
        try:
            raw = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MalformedEvent(f"event is not UTF-8: {exc}") from exc
        verdict = intercept(raw)
    except MalformedEvent as exc:
        print(json.dumps({"error": {"kind": "malformed_event", "message": str(exc)}}))
        return 2
    print(json.dumps(receipt.build(raw, verdict, options.nonce or secrets.token_hex(16))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
