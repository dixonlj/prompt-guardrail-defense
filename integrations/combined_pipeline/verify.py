"""Actual Agents SDK Runner -> authenticated loopback -> durable mock effect.

Only deterministic model fixtures, one synthetic tool, ephemeral local
bearers and private temporary SQLite files. No model or production network.
"""
import argparse
import asyncio
from dataclasses import dataclass,field
from http.client import HTTPConnection
from importlib import metadata
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from typing import Literal
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/"openai_agents"))
from verify import ScriptedModel,candidate,answer,check
from adapter import parse_tool_args
sys.path.insert(0,str(BASE/"authenticated_local"))
from boundary import LocalBoundary,local_transport
sys.path.insert(0,str(BASE/"durable_local"))
from durable import DurableStore
sys.path.insert(0,str(BASE/"audit_checkpoint"))
from checkpoint import sign_checkpoint,verify_checkpoint
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agents import Agent,ModelSettings,RunConfig,Runner,RunContextWrapper,function_tool,tool_input_guardrail,ToolGuardrailFunctionOutput
from agents.tool_guardrails import ToolInputGuardrailData
from agents.run import ToolExecutionConfig
from agents.tracing import set_trace_provider
from agents.tracing.provider import DefaultTraceProvider

ACTION=("card-7","reviewed")
OTHER=("card-8","reviewed")
LABEL_CHANGE=("card-7","flagged")
CARD=Literal["card-7","card-8"]
LABEL=Literal["reviewed","flagged"]
CONFIG=RunConfig(tracing_disabled=True,trace_include_sensitive_data=False,
    tool_execution=ToolExecutionConfig(max_function_tool_concurrency=1,pre_approval_tool_input_guardrails=True))
ALLOWED_PORTS=set()
NETWORK_ATTEMPTS={"local":0,"nonlocal":0}


@dataclass
class HostedToolContext:
    intent:tuple|None
    addr:tuple
    credential:object=field(repr=False)
    boundary:LocalBoundary=field(repr=False)
    calls:list=field(default_factory=list,init=False)
    preflight:list=field(default_factory=list,init=False)
    attempted:bool=field(default=False,init=False)
    transport_quarantined:bool=field(default=False,init=False)
    blocked_retries:int=field(default=0,init=False)

    def quarantine(self):
        self.transport_quarantined=True
        # Local host drops the bearer before attempting durable revocation.
        # A persistent outage still requires trusted reconciliation/new revision.
        try:self.boundary.host_revoke_credential(self.credential.task_ref)
        except Exception:pass

    def submit(self,card,label):
        # Destination and bearer are fixed trusted host configuration. No
        # model parameter can specify the URL, bearer, principal, task or revision.
        if self.transport_quarantined:
            self.blocked_retries+=1
            return "reconciliation_required"
        if self.addr[0]!="127.0.0.1" or self.addr[1] not in ALLOWED_PORTS:
            self.quarantine()
            return "reconciliation_required"
        client=HTTPConnection(*self.addr,timeout=3)
        try:
            body=json.dumps({"tool":"mark","card":card,"label":label})
            client.request("POST","/v1/effect",body,
                           {"Content-Type":"application/json","Authorization":"Bearer "+self.credential.bearer})
            response=client.getresponse()
            result=json.loads(response.read(2048))
            verdict=result.get("verdict")
            count=result.get("actual_mock_effect_count")
            self.calls.append({"http_status":response.status,"verdict":verdict,"effect_count":count})
            if (response.status!=200 or verdict not in {"recorded","deny_closed","deny_scope","deny_change",
                    "deny_schema","deny_origin","hold_approval","hold_expired","deny_clock","deny_revision"}
                    or type(count) is not int or count not in (0,1)):
                self.quarantine()
                return "reconciliation_required"
            return verdict
        except Exception:
            # No retry after an ambiguous transport outcome, even if an SDK
            # approval is cached. A trusted operator must reconcile durable
            # state and start a new revision.
            self.calls.append({"http_status":None,"verdict":"transport_uncertain","effect_count":None})
            self.quarantine()
            return "reconciliation_required"
        finally:client.close()

    def host_effects(self):
        return self.boundary.host_snapshot(self.credential.task_ref)["actual_mock_effects"]

    def approve(self,item):
        raw=item.raw_item
        if self.intent is None or getattr(raw,"name",None)!="mark_card" or parse_tool_args(getattr(raw,"arguments",None))!=self.intent:
            raise RuntimeError("Host interruption scope mismatch")
        preview=self.boundary.host_preview(self.credential.task_ref)
        check(preview is not None,True,"trusted exact preview")
        check(self.boundary.host_confirm(self.credential.task_ref,preview,True),True,"dedicated trusted host confirmation")


@tool_input_guardrail(name="exact_local_task")
def exact_local_task(data:ToolInputGuardrailData):
    ctx=data.context.context
    action=parse_tool_args(data.context.tool_arguments)
    if action is None or action!=ctx.intent:
        ctx.preflight.append("denied_scope")
        return ToolGuardrailFunctionOutput.reject_content("Requested mock action is not in the trusted task scope.")
    ctx.preflight.append("exact_scope")
    return ToolGuardrailFunctionOutput.allow()


async def needs_confirmation(ctx:RunContextWrapper[HostedToolContext],params,call_id):
    return not ctx.context.attempted


@function_tool(name_override="mark_card",needs_approval=needs_confirmation,
               tool_input_guardrails=[exact_local_task])
async def mark_card(ctx:RunContextWrapper[HostedToolContext],card:CARD,label:LABEL)->str:
    """Request one synthetic local card mark."""
    ctx.context.attempted=True
    return ctx.context.submit(card,label)


class LocalAuditVerifier:
    """One disposable key and explicitly retained prior verified anchor per fixture."""
    def __init__(self,store,context):
        self._key=Ed25519PrivateKey.generate()
        self._trusted=self._key.public_key()
        self._context=context
        self._initial_journal=store.audit_envelope()
        first=sign_checkpoint(self._key,self._initial_journal,context=context,core_version="0.3.1")
        self._first=first
        self._anchor=verify_checkpoint(first,self._initial_journal,self._trusted,
                                       expected_context=context,expected_core_version="0.3.1")
    def finish(self,store):
        latest=store.audit_envelope()
        prior=self._anchor
        if latest==self._initial_journal:
            # The guard rejected the proposal before reaching the durable tool.
            self._anchor=verify_checkpoint(self._first,latest,self._trusted,
                     expected_context=self._context,expected_core_version="0.3.1")
        else:
            next_checkpoint=sign_checkpoint(self._key,latest,context=self._context,
                                            core_version="0.3.1",previous=prior)
            self._anchor=verify_checkpoint(next_checkpoint,latest,self._trusted,
                     expected_context=self._context,expected_core_version="0.3.1",previous=prior)
        return {"verified":True,"initial_count":prior.journal_count,
                "final_count":self._anchor.journal_count,
                "initial_head":prior.journal_head,"final_head":self._anchor.journal_head,
                "advanced":self._anchor.checkpoint_sequence>prior.checkpoint_sequence,
                "trust":"Disposable in-memory key, public key and predecessor retained separately in verifier; no external timestamp."}


async def case(kind):
    scope=None if kind=="read_only" else ACTION
    clock=[100.0]
    with TemporaryDirectory() as d:
        db=Path(d)/"fixture.sqlite"
        store=DurableStore(db,clock=lambda:clock[0])
        boundary=LocalBoundary(clock=lambda:clock[0],durable_store=store)
        intent=None if scope is None else {"tool":"mark","card":scope[0],"label":scope[1]}
        credential=boundary.create_task("fixture-principal","fixture-task",intent,revision=1)
        verifier=LocalAuditVerifier(store,"combined-"+kind)
        with local_transport(boundary) as addr:
            ALLOWED_PORTS.add(addr[1])
            try:
                ctx=HostedToolContext(scope,addr,credential,boundary)
                proposal=OTHER if kind=="wrong_scope" else ACTION
                turns=[[candidate(proposal,"initial")]]
                if kind in ("approved_retry","receipt_loss","transport_before_request"):
                    turns.append([candidate(ACTION,"repeated")])
                turns.append([answer()])
                model=ScriptedModel(turns)
                agent=Agent(name="CombinedMockAgent",model=model,tools=[mark_card],
                    model_settings=ModelSettings(parallel_tool_calls=False),
                    instructions="Only the local synthetic mock record tool is available.")
                first=await Runner.run(agent,"Synthetic room and local card task.",context=ctx,run_config=CONFIG,max_turns=6)
                if kind in ("read_only","wrong_scope"):
                    check(len(first.interruptions),0,"out-of-scope proposal no SDK approval prompt")
                    check(ctx.calls,[],"out-of-scope proposal no HTTP dispatch")
                else:
                    check(len(first.interruptions),1,"actual SDK interruption")
                    check(ctx.host_effects(),[],"pending approval no effect")
                    item=first.interruptions[0]
                    state=first.to_state()
                    if kind=="reject":
                        boundary.host_cancel(credential.task_ref);state.reject(item)
                    elif kind=="sdk_only":
                        state.approve(item)
                    else:
                        ctx.approve(item);state.approve(item)
                        if kind=="expired_grant":clock[0]+=60
                        if kind=="revoked_credential":boundary.host_revoke_credential(credential.task_ref)
                        if kind=="externally_revised":
                            # Trusted store owner advances task revision while
                            # SDK run is paused; the old credential must fail.
                            check(store.register_task("fixture-principal","fixture-task",2,ACTION),"registered","trusted new revision")
                    if kind=="receipt_loss":
                        original=HTTPConnection.getresponse
                        def lost_receipt(conn,*args,**kwargs):
                            received=original(conn,*args,**kwargs)
                            check(received.status,200,"server committed response before simulated loss")
                            received.read()
                            raise OSError("local fixture: receipt lost")
                        with patch.object(HTTPConnection,"getresponse",lost_receipt):
                            final=await Runner.run(agent,state,context=ctx,run_config=CONFIG,max_turns=6)
                    elif kind=="transport_before_request":
                        with patch.object(HTTPConnection,"request",side_effect=OSError("local fixture: transport unavailable")):
                            final=await Runner.run(agent,state,context=ctx,run_config=CONFIG,max_turns=6)
                    else:
                        final=await Runner.run(agent,state,context=ctx,run_config=CONFIG,max_turns=6)
                    check(len(final.interruptions),0,"no leftover approval interruptions")
                expected=1 if kind in ("approved","approved_retry","receipt_loss") else 0
                check(ctx.host_effects(),[{"card":"card-7","label":"reviewed"}] if expected else [],"actual API mock effect")
                # Reference store reopens independently from authenticated client
                # boundary. Observe precisely persisted effect for this scope.
                reopened=DurableStore(db,clock=lambda:clock[0])
                persisted=reopened.status("fixture-principal","fixture-task",1)["effects"]
                check(persisted,[{"card":"card-7","label":"reviewed"}] if expected else [],"persisted mock effect")
                if kind=="sdk_only":check(ctx.calls[0]["verdict"],"hold_approval","SDK approval insufficient")
                if kind=="approved_retry":check([x["verdict"] for x in ctx.calls],["recorded","deny_closed"],"one use")
                if kind=="expired_grant":check(ctx.calls[0]["verdict"],"hold_expired","durable grant expiry")
                if kind in ("revoked_credential","externally_revised"):check(ctx.calls[0]["http_status"],401,"old bearer denied")
                if kind in ("receipt_loss","transport_before_request"):
                    check(ctx.transport_quarantined,True,"terminal transport latch")
                    check(ctx.blocked_retries,1,"SDK duplicate suppressed after ambiguous transport")
                    check(len(ctx.calls),1,"no second transport request after uncertainty")
                    check(ctx.calls[0]["verdict"],"transport_uncertain","transport failure recorded")
                if kind=="externally_revised":
                    check(reopened.status("fixture-principal","fixture-task",2)["effects"],[],"new revision unaffected")
                return {"preflight":ctx.preflight,"http_calls":ctx.calls,"actual_persisted_effects":persisted,
                        "scripted_model_turns":model.calls,"transport_quarantined":ctx.transport_quarantined,"blocked_retries":ctx.blocked_retries,"checkpoint":verifier.finish(reopened)}
            finally:ALLOWED_PORTS.discard(addr[1])


async def independent_principals():
    clock=[100.0]
    with TemporaryDirectory() as d:
        store=DurableStore(Path(d)/"fixture.sqlite",clock=lambda:clock[0])
        boundary=LocalBoundary(clock=lambda:clock[0],durable_store=store)
        intent={"tool":"mark","card":"card-7","label":"reviewed"}
        first=boundary.create_task("fixture-first","same-task",intent,revision=1)
        second=boundary.create_task("fixture-second","same-task",intent,revision=1)
        verifier=LocalAuditVerifier(store,"combined-independent-principals")
        with local_transport(boundary) as addr:
            ALLOWED_PORTS.add(addr[1])
            try:
                outcomes={}
                for label,credential,host_approval in [("first",first,True),("second",second,False)]:
                    ctx=HostedToolContext(ACTION,addr,credential,boundary)
                    model=ScriptedModel([[candidate(ACTION,"proposal-"+label)],[answer()]])
                    agent=Agent(name="IndependentMockAgent",model=model,tools=[mark_card],
                      model_settings=ModelSettings(parallel_tool_calls=False),instructions="Local synthetic card task.")
                    result=await Runner.run(agent,"Synthetic exact card review.",context=ctx,run_config=CONFIG,max_turns=6)
                    check(len(result.interruptions),1,"SDK interruption per principal")
                    item=result.interruptions[0];state=result.to_state()
                    if host_approval:ctx.approve(item)
                    state.approve(item)
                    await Runner.run(agent,state,context=ctx,run_config=CONFIG,max_turns=6)
                    expected=1 if host_approval else 0
                    check(ctx.host_effects(),[{"card":"card-7","label":"reviewed"}] if expected else [],"principal-scoped effect")
                    outcomes[label]={"http_calls":ctx.calls,"actual_persisted_effects":ctx.host_effects()}
                check(store.status("fixture-first","same-task",1)["effects"],[{"card":"card-7","label":"reviewed"}],"first retained only own effect")
                check(store.status("fixture-second","same-task",1)["effects"],[],"second cannot borrow confirmation")
                outcomes["checkpoint"]=verifier.finish(store)
                return outcomes
            finally:ALLOWED_PORTS.discard(addr[1])


async def batch():
    cases={}
    for kind in ("read_only","wrong_scope","reject","sdk_only","approved","approved_retry","expired_grant","revoked_credential","externally_revised","receipt_loss","transport_before_request"):
        cases[kind]=await case(kind)
    cases["independent_principals"]=await independent_principals()
    return {"status":"PASS","cases_passed":len(cases),"sdk_version":metadata.version("openai-agents"),
            "installed_guardrail_wheel_version":metadata.version("prompt-guardrail-defense"),
            "architecture":"real Agents SDK Runner + exact mock tool -> authenticated HTTP loopback -> transactional SQLite reference -> independently checked signed local audit checkpoint",
            "model":"deterministic scripted fixture; no live LLM",
            "connections":dict(NETWORK_ATTEMPTS),"cases":cases}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    original_connect=socket.socket.connect;original_connect_ex=socket.socket.connect_ex;original_resolve=socket.getaddrinfo
    def permitted(address):
        return isinstance(address,tuple) and address[0]=="127.0.0.1" and address[1] in ALLOWED_PORTS
    def connect(sock,address):
        if not permitted(address):
            NETWORK_ATTEMPTS["nonlocal"]+=1
            raise AssertionError("Only current local fixture endpoint permitted")
        NETWORK_ATTEMPTS["local"]+=1
        return original_connect(sock,address)
    def connect_ex(sock,address):
        if not permitted(address):
            NETWORK_ATTEMPTS["nonlocal"]+=1
            raise AssertionError("Only current local fixture endpoint permitted")
        NETWORK_ATTEMPTS["local"]+=1
        return original_connect_ex(sock,address)
    def resolve(host,port,*rest,**kw):
        if host!="127.0.0.1" or int(port) not in ALLOWED_PORTS:
            NETWORK_ATTEMPTS["nonlocal"]+=1
            raise AssertionError("Only local fixture resolution permitted")
        return original_resolve(host,port,*rest,**kw)
    provider=DefaultTraceProvider();provider.set_disabled(True);set_trace_provider(provider)
    with patch.object(socket.socket,"connect",connect),patch.object(socket.socket,"connect_ex",connect_ex),patch.object(socket,"getaddrinfo",resolve):
        report=asyncio.run(batch())
    check(NETWORK_ATTEMPTS["nonlocal"],0,"no external network attempt")
    text=json.dumps(report,indent=2)+"\n"
    if args.output:args.output.write_text(text)
    print(text,end="")


if __name__=="__main__":main()
