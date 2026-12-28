"""Check the saved, bounded local journal chains for internal consistency."""
import argparse
import json
from pathlib import Path
from prompt_guardrail_defense.audit import verify_chain

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    with args.report.open("rb") as stream:
        raw=stream.read(2*1024*1024+1)
    if len(raw)>2*1024*1024:
        raise SystemExit("Report exceeds verification size limit")
    report=json.loads(raw.decode("utf-8"))
    count=0
    for label in ("read_only","confirmed_then_retried","cancelled_then_retried","expired_preview"):
        state=report.get(label,{})
        chain=state.get("audit_chain")
        if type(chain) is not dict or type(state.get("audit")) is not list:
            raise SystemExit(f"{label}: audit evidence missing")
        envelope={**chain,"events":state["audit"]}
        if not verify_chain(envelope,chain.get("head")):
            raise SystemExit(f"{label}: invalid journal chain")
        count+=1
        print(f"{label}: consistent ({chain['count']} events; head {chain['head'][:12]}…)")
    print(f"PASS: {count} local journal chains. Heads are from the same report; "
          "this checks consistency, not external authenticity.")

if __name__=="__main__":
    main()
