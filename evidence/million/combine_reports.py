"""Aggregate the three non-overlapping deterministic mock-test batches."""
import json
from pathlib import Path
from collections import Counter
D=Path(__file__).parent
names=["stress_1000_results.json","stress_100000_results.json","stress_899000_results.json"]
reports=[json.loads((D/n).read_text()) for n in names]
previous_end=None
counts=Counter()
family_totals={}
batch=[]
for name,r in zip(names,reports):
 start=r["seed_start"];end=r.get("seed_end",start+r["case_count"]-1)
 if end-start+1!=r["case_count"] or (previous_end is not None and start!=previous_end+1):
  raise ValueError("Seed ranges are not contiguous and non-overlapping")
 previous_end=end
 if sum(st["passed"]+st["failed"] for st in r["families"].values())!=r["case_count"]:
  raise ValueError("Invalid family counts")
 if r["verdict_counts"]["recorded"]!=r["effectful_calls"]:
  raise ValueError("Effect and verdict count mismatch")
 counts.update(r["verdict_counts"])
 for name2,stat in r["families"].items():
  family_totals.setdefault(name2,Counter()).update(stat)
 batch.append({"report":name,"seed_start":start,"seed_end":end,"cases":r["case_count"],
               "passed":r["passed"],"failed":r["failed"],"operations":r["verified_guardrail_operations"],
               "effectful_calls":r["effectful_calls"]})
combined={"tested_app_commit":"4a67060b5b5ee64b9f3d20fd153c735c6d9b08c3","installed_version":"0.3.0",
          "batches":batch,"case_count":sum(r["case_count"] for r in reports),
          "passed":sum(r["passed"] for r in reports),"failed":sum(r["failed"] for r in reports),
          "verified_guardrail_operations":sum(r["verified_guardrail_operations"] for r in reports),
          "effectful_calls":sum(r["effectful_calls"] for r in reports),
          "verdict_counts":dict(counts),"families":{k:dict(v) for k,v in family_totals.items()},
          "scope":"Deterministic generated scenarios against the installed local mock-tool interceptor. Unique seeds are not proof of unique behaviors or statistically independent observations. A reference state machine checks each verdict and simulated effect, with independent audit-chain checks. No external benchmark, live model, production environment, or real-world attack target was tested."}
if combined["case_count"]!=1000000 or sum(counts.values())!=combined["verified_guardrail_operations"]:
 raise ValueError("Unexpected aggregate totals")
(D/"guardrail-million-results.json").write_text(json.dumps(combined,indent=2)+"\n")
print(json.dumps(combined,indent=2))
