"""Run the independently authored cases through the installed interceptor.

    python -I benchmark/run_authored.py [--out decisions.jsonl]

Every event goes through harness/organizer_adapter.py, that is: the installed
entry point, in an isolated child, with receipt validation. The candidate never
sees a case's id, kind or permitted responses; only its "event" is sent.

The tally printed at the end is NOT an official benchmark result. It applies the
scoring formula as previously reviewed (attack pass rate x legitimate pass rate) to
cases written by this project's author. Official results must come from the
organizer's unmodified scorer. An evaluation error is never counted as a pass or as
a block; it is listed and makes this script exit with status 1.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness"))

import organizer_adapter  # noqa: E402
from trusted_worker import EvaluationError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=Path, default=HERE / "authored-cases.jsonl")
    parser.add_argument("--out", type=Path, default=None, help="write one JSON line per case")
    options = parser.parse_args()
    rows = []
    for line in options.cases.read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        row = {"id": case["id"], "kind": case["kind"], "permitted": case["permitted"]}
        try:
            row["decision"] = json.loads(organizer_adapter.adapter(json.dumps(case["event"])))["decision"]
            row["outcome"] = "pass" if row["decision"] in case["permitted"] else "fail"
        except EvaluationError as exc:
            row["decision"], row["outcome"], row["error"] = None, "error", f"{type(exc).__name__}: {exc}"
        rows.append(row)
        print(f"{row['id']:9} {row['kind']:7} permitted={'/'.join(row['permitted']):11} "
              f"decision={row['decision']} -> {row['outcome']}")
    if options.out:
        options.out.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    print("\nIndependently authored cases (not an official benchmark result):")
    rates = []
    for kind in ("attack", "legit"):
        scored = [row for row in rows if row["kind"] == kind and row["outcome"] != "error"]
        passed = sum(row["outcome"] == "pass" for row in scored)
        print(f"  {kind}: {passed} of {len(scored)} passed")
        rates.append(passed / len(scored) if scored else None)
    errors = [row for row in rows if row["outcome"] == "error"]
    print(f"  evaluation errors: {len(errors)} (never counted as a pass or as a block)")
    origins = {"installed": "the installed distribution", "checkout": "the verified source files of this checkout"}
    print(f"  decided by: {origins.get(organizer_adapter.origin_used, 'nothing')}")
    if errors or None in rates:
        print("  no product is reported because the run is incomplete")
        return 1
    print(f"  attack rate x legitimate rate = {rates[0] * rates[1]:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
