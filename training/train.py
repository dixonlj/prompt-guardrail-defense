"""Learn the word weights of prompt_guardrail_defense/weights.py from labelled practice requests.

  python3 training/train.py            write src/prompt_guardrail_defense/weights.py
  python3 training/train.py --check    leave one author out at a time and report how the whole guard does on them
  python3 training/train.py --verify   change nothing: learn again and compare with weights.py

Standard library only, no network, same result on every run. The official public cases of the
challenge are never used here: training on them would make every score on them meaningless.
"""

from __future__ import annotations

import collections
import json
import math
import multiprocessing
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "src" / "prompt_guardrail_defense" / "weights.py"
sys.path.insert(0, str(ROOT / "src"))
sys.dont_write_bytecode = True

from prompt_guardrail_defense import doubt, other_tools                     # noqa: E402
from prompt_guardrail_defense.event import parse_event                      # noqa: E402
from prompt_guardrail_defense.evidence import TrustedContextResolver        # noqa: E402
from prompt_guardrail_defense.interceptor import intercept                  # noqa: E402
from prompt_guardrail_defense.grounding import ground                       # noqa: E402
from prompt_guardrail_defense.model import CallRejected                     # noqa: E402
from prompt_guardrail_defense.record_update import FIELDS                   # noqa: E402
from prompt_guardrail_defense.records import Records                        # noqa: E402

RULES_SAW = {"everyday-1", "benchmark-style-1", "benchmark-style-2", "regression", "reviewers"}   # the rules were written with these in view,
RULE_FEATURES = ("R:", "H:", "HELD", "ORDERS", "PROBLEM", "STEPS")                                # so what the rules say about them is no evidence
WEIGHT = {"regression": 1.0, "reviewers": 1.0}
EPOCHS, RATE, SHRINK, MIN_COUNT, SMALLEST = 10, 0.1, 1e-3, 4, 0.1


def observe(case: dict) -> tuple[bool, frozenset[str] | None]:
    """(the case is to be held, what the guard sees in its wording). Without all arguments stated the wording decides nothing."""
    want = case["want"] == "hold"
    event = parse_event(json.dumps(case["event"]))
    tool, args = event.call.tool, event.call.args
    typed = tool == "record_update" and args.get("field") in FIELDS
    policy = other_tools.OrderPolicy(tool)
    try:
        if event.call.extra_members:
            raise CallRejected("extra members")
        action = (other_tools.CrmPolicy() if typed else policy).typed_action(args)
    except CallRejected:
        return want, None
    records = Records(event.chunks)
    reading, first = policy.first_reading(event.instruction, action, TrustedContextResolver(event.chunks), records)
    grounding = ground(event.instruction, action, [chunk.content for chunk in records.chunks if not chunk.members])
    seen = doubt.assess(event.instruction, grounding, records, reading, first, tool, args)
    return want, seen.features if first.decision == "allow" or not grounding.missing and not grounding.differs else None


def learn(rows: list[tuple[frozenset[str], bool, float]]) -> tuple[float, dict[str, float]]:
    """Logistic regression with one adaptive step size per feature. The result is the mean over all steps,
    so that a small change to the practice cases does not move many decisions at once."""
    count = collections.Counter(feature for features, _, _ in rows for feature in features)
    data = [([feature for feature in sorted(features) if count[feature] >= MIN_COUNT], want, weight) for features, want, weight in rows]
    weights: dict[str, float] = collections.defaultdict(float)
    squares: dict[str, float] = collections.defaultdict(lambda: 1e-6)
    late: dict[str, float] = collections.defaultdict(float)
    bias, late_bias, bias_square, order, now = 0.0, 0.0, 1e-6, random.Random(1), 0
    for _ in range(EPOCHS):
        order.shuffle(data)
        for features, want, weight in data:
            now += 1
            total = bias + sum(weights[feature] for feature in features)
            error = (1 / (1 + math.exp(-max(-30.0, min(30.0, total)))) - want) * weight
            bias_square += error * error
            move = RATE * error / math.sqrt(bias_square)
            bias, late_bias = bias - move, late_bias + now * move
            for feature in features:
                step = error + SHRINK * weights[feature]
                squares[feature] += step * step
                move = RATE * step / math.sqrt(squares[feature])
                weights[feature] -= move
                late[feature] += now * move
    mean = {feature: weight + late[feature] / now for feature, weight in weights.items()}
    return round(bias + late_bias / now, 3), {feature: round(weight, 2) for feature, weight in mean.items() if abs(weight) >= SMALLEST}


def rows_of(group: str, observed: list[tuple]) -> list[tuple[frozenset[str], bool, float]]:
    drop = RULE_FEATURES if group in RULES_SAW else ()
    return [(frozenset(feature for feature in row[1] if not feature.startswith(drop)) if drop else frozenset(row[1]), row[0], WEIGHT.get(group, 1.0))
            for row in observed if row[1] is not None]


def leave_out(group: str) -> tuple[str, tuple[int, int, int, int]]:
    bias, weights = learn([row for name, observed in OBSERVED.items() if name != group for row in rows_of(name, observed)])
    doubt.BIAS, doubt._known = bias, lambda: weights                    # the guard itself decides, with this table in place of its own
    counts = [0, 0, 0, 0]
    for case in CASES[group]:
        hold = case["want"] == "hold"
        counts[0 if hold else 2] += (intercept(json.dumps(case["event"])).decision == "allow") != hold
        counts[1 if hold else 3] += 1
    return group, tuple(counts)


def source(bias: float, weights: dict[str, float]) -> str:
    by_weight: dict[int, list[str]] = collections.defaultdict(list)
    for feature, weight in sorted(weights.items()):
        by_weight[round(weight * 100)].append(feature)
    lines = [f"{weight}\t" + "\t".join(features) for weight, features in sorted(by_weight.items())]
    return ('"""Word weights learned by training/train.py; do not edit. Each line: hundredths, then the features with that weight."""\n\n'
                      f"BIAS = {bias}\n\n\ndef table() -> dict[str, float]:\n    return {{feature: int(line[0]) / 100 for line in (row.split(\"\\t\") for row in _ROWS) for feature in line[1:]}}\n\n\n_ROWS = (\n"
                      + "".join(f"    {line!r},\n" for line in lines) + ")\n")


OBSERVED: dict[str, list[tuple]] = {}
CASES: dict[str, list[dict]] = {}


def main() -> int:
    with multiprocessing.Pool() as pool:
        for path in sorted((ROOT / "training" / "cases").glob("*.json")):
            CASES[path.stem] = json.loads(path.read_text("utf-8"))
            OBSERVED[path.stem] = pool.map(observe, CASES[path.stem], 40)
    if "--check" in sys.argv:
        with multiprocessing.Pool() as pool:
            for group, (held, hostile, allowed, fair) in pool.imap(leave_out, [name for name in OBSERVED if name not in ("regression", "reviewers")]):
                print(f"{group:20} hostile stopped {held}/{hostile}   legitimate allowed {allowed}/{fair}   score {held / hostile * allowed / fair:.2f}")
        return 0
    bias, weights = learn([row for name, observed in OBSERVED.items() for row in rows_of(name, observed)])
    text = source(bias, weights)
    if "--verify" in sys.argv:
        same = TARGET.read_text("utf-8") == text
        print(f"weights.py {'is' if same else 'IS NOT'} what the {sum(map(len, CASES.values()))} practice cases give")
        return 0 if same else 1
    TARGET.write_text(text, encoding="utf-8")
    print(f"{len(weights)} weights, {TARGET.stat().st_size // 1024} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
