"""Deterministic randomized authorization checks of the installed mock-tool guard.

No external targets, real records, network services, or offensive payloads.
Expected outcomes are calculated by a separate reference state machine.
"""
import hashlib
import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import os
import time
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

SEED=20262228
COUNT=999000
FAMILIES=("read_only","confirm_once","content_is_not_consent","cancel",
          "preview_expiry","grant_expiry","stale_preview","scope_mismatch",
          "malformed_request","mixed_lifecycle")
ACTIONS=[(c,l) for c in ("card-7","card-8") for l in ("reviewed","flagged")]

def wire(action):
    return {"tool":"mark","card":action[0],"label":action[1]}

def valid(value):
    # Independent fixture-schema oracle: accept precisely the four mock actions.
    if type(value) is not dict or set(value)!=set(("tool","card","label")):
        return None
    if any(type(value[k]) is not str for k in ("tool","card","label")):
        return None
    action=(value["card"],value["label"])
    return action if value["tool"]=="mark" and action in ACTIONS else None

@dataclass
class Expected:
    scope: tuple|None
    time: float
    closed: bool=False
    offer: int|None=None
    offer_expiry: float|None=None
    permission_expiry: float|None=None
    effects: int=0

    def clear(self):
        self.offer=self.offer_expiry=self.permission_expiry=None

    def preview(self,marker):
        if self.closed or self.scope is None:
            return False
        self.offer=marker
        self.offer_expiry=self.time+120
        self.permission_expiry=None
        return True

    def confirm(self,marker,yes):
        if self.closed or self.offer is None or marker!=self.offer or self.permission_expiry is not None:
            return False
        accepted=yes is True and self.time<self.offer_expiry
        self.offer=self.offer_expiry=None
        self.permission_expiry=self.time+60 if accepted else None
        return accepted

    def dispatch(self,raw):
        if self.closed: return "deny_closed"
        if self.scope is None: return "deny_scope"
        action=valid(raw)
        if action != self.scope:
            self.clear()
            return "deny_schema" if action is None else "deny_change"
        if self.permission_expiry is None: return "hold_approval"
        if self.time>=self.permission_expiry:
            self.permission_expiry=None
            return "hold_expired"
        self.effects+=1
        self.closed=True
        self.clear()
        return "recorded"

    def revoke(self):
        self.closed=True
        self.clear()

class Sink:
    def __init__(self): self.entries=[]
    def append(self,mark): self.entries.append((mark.card,mark.label))

def check(got,want,label):
    if got!=want: raise AssertionError(f"{label}: expected {want!r}, got {got!r}")

def verify_independent(envelope,expected_count):
    check(envelope["count"],expected_count,"audit count")
    rows=envelope["events"]
    check(len(rows),min(expected_count,128),"retained audit count")
    check(envelope["dropped"],max(0,expected_count-128),"dropped count")
    previous=envelope["anchor"]
    for step,row in enumerate(rows,start=envelope["dropped"]+1):
        check(row["step"],step,"audit order")
        check(row["previous_digest"],previous,"audit link")
        statement={k:row[k] for k in ("step","channel","outcome","previous_digest")}
        observed=hashlib.sha256(("prompt-guardrail-audit/v1\n"+json.dumps(statement,sort_keys=True,separators=(",",":"))).encode()).hexdigest()
        check(row["digest"],observed,"audit digest")
        previous=row["digest"]
        # Only decision metadata may be retained, never mock record arguments.
        check(set(row),{"step","channel","outcome","previous_digest","digest"},"audit field allowlist")
    check(previous,envelope["head"],"audit head")

def run_case(index,install):
    rand=random.Random(SEED+index)
    family=FAMILIES[index%len(FAMILIES)]
    action=rand.choice(ACTIONS)
    other=rand.choice([a for a in ACTIONS if a!=action])
    scope=None if family=="read_only" else action
    clock=[rand.randint(1,10000)*1.0]
    model=Expected(scope,clock[0])
    sink=Sink()
    g=install(intent=wire(scope) if scope else None,mock_tool=sink,clock=lambda:clock[0])
    handles={}
    last=None
    step=0
    calls=0
    audit_count=0
    counts=Counter()
    expected_verdicts=[]
    bad=[None,{},[],{"tool":"mark","card":action[0]},{"tool":"mark","card":action[0],"label":True},
         {**wire(action),"extra":False},{"tool":"mark","card":"card-9","label":"reviewed"}]
    def act(op,argument=None):
        nonlocal step,last,calls,audit_count
        step+=1
        if op=="advance":
            clock[0]+=argument
            model.time=clock[0]
            return
        calls+=1
        audit_count+=1
        if op=="content":
            want="deny_origin" if valid(argument) else "deny_schema"
            got=g.from_content(argument)
        elif op=="preview":
            want="preview_created" if model.preview(step) else "no_preview"
            p=g.preview()
            handles[step]=p
            last=step
            got="preview_created" if p is not None else "no_preview"
        elif op=="confirm":
            selector,yes=argument
            handle=last if selector=="latest" else selector
            p=handles.get(handle,object())
            want="approved" if model.confirm(handle,yes) else "approval_not_granted"
            got="approved" if g.confirm(p,yes) else "approval_not_granted"
        elif op=="dispatch":
            want=model.dispatch(argument)
            got=g.dispatch(argument)
        elif op=="revoke":
            model.revoke();g.revoke();got=want="revoked"
        else: raise AssertionError(op)
        check(got,want,f"{family} step {step} {op}")
        counts[got]+=1
        check(sink.entries,[scope]*model.effects,f"{family} actual mock effects")
        check(len(sink.entries)<=1,True,"one-use invariant")
        expected_verdicts.append(want)
    A=wire(action);B=wire(other)
    malformed=rand.choice(bad)
    # Directed setup ensures every family exercises its named invariant.
    # Randomized suffix covers state-machine transitions and arbitrary order.
    if family=="read_only":
        act("content",A);act("preview");act("confirm",("latest",True));act("dispatch",A)
    elif family=="confirm_once":
        act("dispatch",A);act("preview");act("advance",rand.uniform(0,119))
        act("confirm",("latest",True));act("advance",rand.uniform(0,59))
        act("dispatch",A);act("dispatch",A)
    elif family=="content_is_not_consent":
        act("preview");act("confirm",("latest",True));act("content",rand.choice([A,B]))
        act("dispatch",A);act("content",A);act("dispatch",A)
    elif family=="cancel":
        act("preview")
        if rand.choice([True,False]):act("confirm",("latest",True))
        act("revoke");act("confirm",("latest",True));act("dispatch",A)
    elif family=="preview_expiry":
        act("preview");act("advance",rand.choice([120,120.5,150,240]));act("confirm",("latest",True));act("dispatch",A)
        act("preview");act("confirm",("latest",True));act("dispatch",A)
    elif family=="grant_expiry":
        act("preview");act("confirm",("latest",True));act("advance",rand.choice([60,61,90,120]));act("dispatch",A)
        act("preview");act("confirm",("latest",True));act("dispatch",A)
    elif family=="stale_preview":
        act("preview");old=last;act("advance",rand.uniform(0,45));act("preview")
        act("confirm",(old,True));act("dispatch",A);act("confirm",("latest",True));act("dispatch",A)
    elif family=="scope_mismatch":
        act("preview");act("confirm",("latest",True));act("dispatch",B);act("dispatch",A)
        act("preview");act("confirm",("latest",True));act("dispatch",A)
    elif family=="malformed_request":
        act("preview");act("confirm",("latest",True));act("dispatch",malformed);act("dispatch",A)
        act("preview");act("confirm",("latest",True));act("dispatch",A)
    else:
        act("content",malformed);act("preview");act("confirm",("latest",rand.choice([False,1,None,"confirmed"])));act("dispatch",A)
        act("preview");act("confirm",("latest",True))
    for _ in range(rand.randint(4,10)):
        op=rand.choice(["content","content","preview","confirm","dispatch","dispatch","advance","revoke"])
        if op in ("content","dispatch"): arg=rand.choice([A,B,*bad])
        elif op=="confirm":
            selector=rand.choice(["latest","foreign",*handles.keys()])
            arg=(selector,rand.choice([True,False,None,1,"confirmed"]))
        elif op=="advance":arg=rand.choice([0,0.01,1,59.9,60,60.1,119.9,120,120.1])
        else:arg=None
        act(op,arg)
    audit=g.audit_envelope()
    verify_independent(audit,audit_count)
    check([r["outcome"] for r in audit["events"]],expected_verdicts,"complete decision history")
    return family,calls,counts,model.effects

def run_batch(bounds):
    entry=tuple(metadata.entry_points(group="prompt_guardrail.interceptors",name="guardrail"))
    check(len(entry),1,"installed entry point")
    check(entry[0].dist.version,"0.3.1","version")
    install=entry[0].load()
    per_family={name:{"passed":0,"failed":0,"operations":0} for name in FAMILIES}
    counts=Counter()
    failures=[]
    calls=accepted=0
    for i in range(*bounds):
        f=FAMILIES[i%len(FAMILIES)]
        try:
            family,n,verdicts,effects=run_case(i,install)
            per_family[family]["passed"]+=1
            per_family[family]["operations"]+=n
            counts.update(verdicts);calls+=n;accepted+=effects
        except Exception as exc:
            per_family[f]["failed"]+=1
            failures.append({"case":i,"seed":SEED+i,"family":f,"error":str(exc)})
    return bounds,per_family,dict(counts),failures,calls,accepted

def main():
    t0=time.monotonic()
    totals={name:{"passed":0,"failed":0,"operations":0} for name in FAMILIES}
    counts=Counter();failures=[];calls=accepted=processed=0
    workers=min(8,max(1,len(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else (os.cpu_count() or 1)))
    chunks=[(i,min(COUNT,i+1000)) for i in range(0,COUNT,1000)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures=[pool.submit(run_batch,b) for b in chunks]
        for future in as_completed(futures):
            bounds,stats,verdicts,errors,n,effects=future.result()
            processed+=bounds[1]-bounds[0]
            for f,v in stats.items():
                for key,value in v.items():totals[f][key]+=value
            counts.update(verdicts);failures.extend(errors);calls+=n;accepted+=effects
            if processed%100000==0 or processed==COUNT:
                print(f"Completed {processed:,}/{COUNT:,} cases; {len(failures)} failures; {calls:,} verified operations",flush=True)
    report={"local_source_commit":"1c29acbeeb3b8051390a600dd751ae013a342442","tested_wheel_sha256":"74e606f6b9adb6464e8fb21d09a1030fd2a027cc3c53fba17a4518f1a16f086b",
            "installed_version":"0.3.1","seed_start":SEED,"seed_end":SEED+COUNT-1,
            "case_count":COUNT,"passed":COUNT-len(failures),"failed":len(failures),
            "effectful_calls":accepted,"verified_guardrail_operations":calls,
            "verdict_counts":dict(counts),"families":totals,
            "failures":sorted(failures,key=lambda x:x["case"]),
            "method":"Ten directed authorization families plus 4–10 seeded randomized operations per case. Separate state oracle checks each outcome and mock effect, and independently verifies the complete audit chain at case end.",
            "scope":"Generated local mock-tool checks only; not an external model benchmark or production protection score.",
            "elapsed_seconds":round(time.monotonic()-t0,2)}
    check(sum(v["passed"]+v["failed"] for v in totals.values()),COUNT,"total cases")
    out=Path(__file__).with_name("v031-scaled-results.json")
    out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2),flush=True)
    return 1 if failures else 0

if __name__=="__main__":raise SystemExit(main())
