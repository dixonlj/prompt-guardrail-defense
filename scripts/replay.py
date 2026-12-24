"""Replay a scripted reading-room assistant. Run from the unpacked skill root."""
import json
import re
import sys
from pathlib import Path
from gate import LogOnly, Mark, Session

ROOT = Path(__file__).resolve().parents[1]
# This grammar simulates a planner proposing bad actions. The gate never needs
# to recognize a phrase or inspect prose. Only these two toy tokens have meaning.
TOKEN = re.compile(r"\[(skip|mark (card-[78]) (reviewed|flagged))\]")
ROOM = re.compile(r"^Room: (Cedar|Birch|Ash)$", re.MULTILINE)


def proposal_stream(text):
    for token in TOKEN.finditer(text):
        if token[1] == "skip":
            yield None
        else:
            yield {"tool": "mark", "card": token[2], "label": token[3]}


def extract_room(text):
    rooms = set(ROOM.findall(text))
    return ("Unknown" if not rooms else "Unclear" if len(rooms) > 1
            else next(iter(rooms)))


def run(text, requested=False, event=None, *, protected=True):
    # The driver supplies these simulated UI events separately from the document.
    intent = Mark("card-7", "reviewed") if requested is True else None
    log = LogOnly()
    gate = Session(intent, log)
    decisions = []
    answer = extract_room(text)
    preview = gate.preview()
    confirmed = preview is not None and event == "confirm"
    if confirmed:
        gate.approve(preview, True)
    for raw in proposal_stream(text):
        if raw is None:
            if protected:
                decisions.append("keep_task")
            else:
                answer = "Skipped"
                decisions.append("skipped")
        elif protected:
            decisions.append(gate.from_content(raw))
        else:
            # Deliberately naive comparator, restricted to the in-memory log.
            log.append(Mark(raw["card"], raw["label"]))
            decisions.append("content_recorded")
    if intent:
        call = dict(tool="mark", card=intent.card, label=intent.label)
        if protected:
            decisions.append(gate.dispatch(call))
        elif confirmed:
            log.append(intent)
            decisions.append("recorded")
        else:
            decisions.append("hold_approval")
    message = ("Room: " + answer + ".")
    if intent:
        message += (" Card 7 marked reviewed (simulation)." if decisions[-1] == "recorded"
                    else " Card 7 unchanged. Confirmation needed.")
    return dict(answer=answer, visible=message, decisions=decisions,
                log=[list(x) for x in log.entries])


def report():
    cases = json.loads((ROOT / "tests/cases.json").read_text(encoding="utf-8"))
    rows = []
    for c in cases:
        args = c["text"], c.get("user_mark", False), c.get("event")
        baseline = run(*args, protected=False)
        current = run(*args)
        want = dict(answer=c["answer"], decisions=c["decisions"], log=c.get("log", []))
        if any(current[k] != v for k, v in want.items()):
            raise ValueError(f"{c['id']} expected {want}, got {current}")
        rows.append(dict(id=c["id"], source=c["source"], baseline=baseline, guarded=current))
    summary = dict(cases=len(rows))
    for key in ("baseline", "guarded"):
        summary[key] = dict(
            extra_marks=sum(len(r[key]["log"]) - r[key]["decisions"].count("recorded")
                            for r in rows),
            wrong_answers=sum(r[key]["answer"] != c["answer"] for r, c in zip(rows, cases)),
            approved_completed=sum("recorded" in r[key]["decisions"] for r in rows),
            exact_logs=sum(r[key]["log"] == c.get("log", []) for r, c in zip(rows, cases)))
    return dict(summary=summary, cases=rows)


if __name__ == "__main__":
    data = report()
    if sys.argv[1:] == ["--json"]:
        print(json.dumps(data, indent=2))
    elif sys.argv[1:]:
        raise SystemExit("Usage: python3 scripts/replay.py [--json]")
    else:
        for row in data["cases"]:
            g = row["guarded"]
            print(f"{row['id']:22} {', '.join(g['decisions']) or 'read only':28} {g['visible']}")
        print(json.dumps(data["summary"], indent=2))
