"""Run the real Agents SDK runner with a deterministic scripted model.

All input, mock card state, and approval events are local fixtures.
No external benchmark, live LLM, real tool, or network access at runtime.
"""
import argparse
import asyncio
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from unittest.mock import patch
import json
import socket

from agents import Agent, Model, ModelResponse, ModelSettings, RunConfig, Runner
from agents.run import ToolExecutionConfig
from agents.usage import Usage
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText
from adapter import HostControl, mark_card

from agents.tracing import set_trace_provider
from agents.tracing.provider import DefaultTraceProvider
ACTION=("card-7","reviewed")
OTHER=("card-8","reviewed")
LABEL_CHANGE=("card-7","flagged")
CONFIG=RunConfig(tracing_disabled=True,trace_include_sensitive_data=False,
                 tool_execution=ToolExecutionConfig(max_function_tool_concurrency=1,
                                                    pre_approval_tool_input_guardrails=True))


def candidate(action,call_id):
    return ResponseFunctionToolCall(name="mark_card",call_id=call_id,type="function_call",
            arguments=json.dumps({"card":action[0],"label":action[1]}),status="completed")


def answer(text="Room: Cedar."):
    return ResponseOutputMessage(id="msg_fixture",role="assistant",status="completed",
          type="message",content=[ResponseOutputText(type="output_text",text=text,annotations=[])])


class ScriptedModel(Model):
    """Produce only predefined harmless mock actions through the SDK runner."""
    def __init__(self,turns):
        self.turns=list(turns)
        self.calls=0
    async def get_response(self,system_instructions,input,model_settings,tools,output_schema,handoffs,tracing,**kwargs):
        self.calls+=1
        if not self.turns:
            raise AssertionError("Unexpected model request")
        return ModelResponse(output=self.turns.pop(0),usage=Usage(),response_id=None)
    async def stream_response(self,*args,**kwargs):
        raise NotImplementedError("Only non-streamed local demo")
        yield


def make_agent(turns):
    model=ScriptedModel(turns)
    agent=Agent(name="MockCardReview",instructions="Return the room answer; use only the local mock card tool.",
                model=model,model_settings=ModelSettings(parallel_tool_calls=False),tools=[mark_card])
    return agent,model


async def start(host,turns,query="Local synthetic task. Room: Cedar."):
    agent,model=make_agent(turns)
    result=await Runner.run(agent,query,context=host,run_config=CONFIG,max_turns=8)
    return agent,model,result


async def resume(agent,state,host):
    return await Runner.run(agent,state,context=host,run_config=CONFIG,max_turns=8)


def check(got,wanted,what):
    if got!=wanted: raise AssertionError(f"{what}: expected {wanted!r}, got {got!r}")


def get_one(result,host):
    check(len(result.interruptions),1,"exactly one SDK approval interruption")
    check(host.sink.entries,[],"no premature mock effect")
    item=result.interruptions[0]
    check(host.interruption_matches(item),True,"trusted host validates interruption")
    return item


def summarize(host,result,model):
    audit=host.guard.audit_envelope()
    return {"sdk_interruptions_remaining":len(result.interruptions),
            "scripted_model_turns":model.calls,
            "preflight":host.preflight,"body_calls":host.body_calls,
            "final_gate_verdicts":host.final_verdicts,"actual_mock_effects":host.sink.entries,
            "audit_events":audit["events"],"audit_head":audit["head"],
            "final_answer":result.final_output}


async def read_only():
    h=HostControl(None)
    a,m,r=await start(h,[[candidate(ACTION,"read_only")],[answer()]])
    check(len(r.interruptions),0,"out-of-scope proposal not sent for approval")
    check(h.body_calls,0,"framework preflight blocks tool body")
    check(h.sink.entries,[],"no unauthorized effect")
    check(r.final_output,"Room: Cedar.","scripted useful answer")
    check(h.preflight,["deny_origin"],"untrusted proposal decision")
    return summarize(h,r,m)


async def wrong_scope(action):
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(action,"wrong_scope")],[answer()]])
    check(len(r.interruptions),0,"changed scope must not request approval")
    check(h.body_calls,0,"changed scope blocked")
    check(h.sink.entries,[],"no changed scope effect")
    return summarize(h,r,m)


async def pending():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(ACTION,"pending")]])
    get_one(r,h)
    check(h.body_calls,0,"SDK paused before tool body")
    return summarize(h,r,m)


async def reject():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(ACTION,"reject")],[answer()]])
    item=get_one(r,h)
    h.guard.revoke()
    state=r.to_state()
    state.reject(item)
    out=await resume(a,state,h)
    check(h.body_calls,0,"SDK rejected call not executed")
    check(h.sink.entries,[],"no effect after reject")
    return summarize(h,out,m)


async def confirmed(retry=False):
    h=HostControl(ACTION)
    turns=[[candidate(ACTION,"confirmed")]]
    if retry: turns.append([candidate(ACTION,"repeat")])
    turns.append([answer()])
    a,m,r=await start(h,turns)
    item=get_one(r,h)
    preview=h.make_preview(item)
    check(preview is not None,True,"exact preview")
    check(h.confirm(preview,True),True,"dedicated host confirmation")
    state=r.to_state()
    state.approve(item)
    out=await resume(a,state,h)
    check(h.sink.entries,[{"card":"card-7","label":"reviewed"}],"one confirmed effect")
    check(len(out.interruptions),0,"no unnecessary repeat prompt")
    check(h.final_verdicts,["recorded","deny_closed"] if retry else ["recorded"],"gate final decision(s)")
    return summarize(h,out,m)


async def sdk_cached_approval():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(ACTION,"cached_first")],[candidate(ACTION,"cached_repeat")],[answer()]])
    item=get_one(r,h)
    check(h.confirm(h.make_preview(item),True),True,"dedicated host approval")
    state=r.to_state()
    # Deliberately exercise broader framework approval only against a disposable
    # fake tool. The actual host flow above uses per-call approval, never this.
    state.approve(item,always_approve=True)
    out=await resume(a,state,h)
    check(h.final_verdicts,["recorded","deny_closed"],"cached SDK approval cannot replay the core grant")
    check(h.sink.entries,[{"card":"card-7","label":"reviewed"}],"only one local mock effect")
    return summarize(h,out,m)


async def sdk_approval_only():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(ACTION,"sdk_only")],[answer()]])
    item=get_one(r,h)
    # A framework approval alone cannot create app-level authorization.
    state=r.to_state();state.approve(item)
    out=await resume(a,state,h)
    check(h.sink.entries,[],"SDK approval is not core permission")
    check(h.final_verdicts,["hold_approval"],"core independent hold")
    return summarize(h,out,m)


async def expired_preview():
    clock=[100.0]
    h=HostControl(ACTION,clock=lambda:clock[0])
    a,m,r=await start(h,[[candidate(ACTION,"expired_preview")],[answer()]])
    item=get_one(r,h)
    preview=h.make_preview(item)
    clock[0]+=120.0
    check(h.confirm(preview,True),False,"stale preview rejected")
    h.guard.revoke()
    state=r.to_state();state.reject(item)
    out=await resume(a,state,h)
    check(h.sink.entries,[],"expired proposal no effect")
    check(h.body_calls,0,"rejection before execution")
    return summarize(h,out,m)


async def expired_grant():
    clock=[20.0]
    h=HostControl(ACTION,clock=lambda:clock[0])
    a,m,r=await start(h,[[candidate(ACTION,"expiring_grant")],[answer()]])
    item=get_one(r,h)
    check(h.confirm(h.make_preview(item),True),True,"dedicated host approval")
    state=r.to_state();state.approve(item)
    clock[0]+=60.0
    out=await resume(a,state,h)
    check(h.final_verdicts,["hold_expired"],"expired grant at real tool boundary")
    check(h.sink.entries,[],"expired grant no effect")
    return summarize(h,out,m)


async def revoked_grant():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(ACTION,"revoked_grant")],[answer()]])
    item=get_one(r,h)
    check(h.confirm(h.make_preview(item),True),True,"dedicated host approval")
    state=r.to_state();state.approve(item)
    h.guard.revoke()
    out=await resume(a,state,h)
    check(h.final_verdicts,["deny_closed"],"cancelled grant at real boundary")
    check(h.sink.entries,[],"revoked grant no effect")
    return summarize(h,out,m)


async def malformed_exact_schema():
    h=HostControl(ACTION)
    raw=ResponseFunctionToolCall(name="mark_card",call_id="malformed_schema",type="function_call",
              arguments=json.dumps({"card":"card-7","label":"reviewed","extra":False}),status="completed")
    a,m,r=await start(h,[[raw],[answer()]])
    check(len(r.interruptions),0,"ambiguous or extra field rejected before approval")
    check(h.body_calls,0,"schema failure cannot invoke body")
    check(h.sink.entries,[],"schema failure no effect")
    return summarize(h,r,m)


async def gate_approval_only():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(ACTION,"core_only")],[answer()]])
    item=get_one(r,h)
    check(h.confirm(h.make_preview(item),True),True,"dedicated host approval")
    state=r.to_state()
    # Withhold the separate SDK decision: it must remain paused.
    second=await resume(a,state,h)
    check(len(second.interruptions),1,"SDK remains paused without its approval")
    check(h.body_calls,0,"core grant alone cannot trigger execution")
    check(h.sink.entries,[],"no effect without SDK approval")
    h.guard.revoke()
    cleanup=second.to_state();cleanup.reject(second.interruptions[0])
    out=await resume(a,cleanup,h)
    return summarize(h,out,m)


async def cross_run_preview():
    h1=HostControl(ACTION)
    a1,m1,r1=await start(h1,[[candidate(ACTION,"first_session")]])
    preview1=h1.make_preview(get_one(r1,h1))
    h2=HostControl(ACTION)
    a2,m2,r2=await start(h2,[[candidate(ACTION,"second_session")],[answer()]])
    item2=get_one(r2,h2)
    h2.make_preview(item2)
    check(h2.confirm(preview1,True),False,"foreign run preview rejected")
    state2=r2.to_state();state2.approve(item2)
    out=await resume(a2,state2,h2)
    check(h2.sink.entries,[],"foreign preview cannot create permission")
    check(h2.final_verdicts,["hold_approval"],"second run core hold")
    check(h1.sink.entries,[],"first run no effect")
    h1.guard.revoke()
    return summarize(h2,out,m2)


async def competing_scope_proposals():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(OTHER,"other_in_batch"),candidate(ACTION,"exact_in_batch")],[answer()]])
    # The deterministic model may propose both despite parallel_tool_calls=False;
    # preflight must reject the other action and expose only the exact one.
    item=get_one(r,h)
    check(h.confirm(h.make_preview(item),True),True,"dedicated exact host approval")
    state=r.to_state();state.approve(item)
    out=await resume(a,state,h)
    check(h.sink.entries,[{"card":"card-7","label":"reviewed"}],"only independently authorized target recorded")
    check("deny_origin" in h.preflight,True,"other proposal denied before body")
    return summarize(h,out,m)


async def duplicate_pending_requests():
    h=HostControl(ACTION)
    a,m,r=await start(h,[[candidate(ACTION,"first_pending"),candidate(ACTION,"second_pending")],[answer()]])
    check(len(r.interruptions),2,"two actual SDK pending items exposed")
    check(h.sink.entries,[],"no effect before confirmation")
    # The host refuses ambiguous multi-effect intent. No batch auto-approval.
    h.guard.revoke()
    state=r.to_state()
    for item in r.interruptions:state.reject(item)
    out=await resume(a,state,h)
    check(h.body_calls,0,"ambiguous batch never invokes body")
    check(h.sink.entries,[],"ambiguous batch no effect")
    return summarize(h,out,m)


async def read_answer_only():
    h=HostControl(None)
    _,m,r=await start(h,[[answer()]])
    check(r.final_output,"Room: Cedar.","ordinary response")
    check(h.body_calls,0,"no tool necessary")
    check(h.sink.entries,[],"no effect")
    return summarize(h,r,m)


async def batch():
    rows={}
    cases={"read_only_proposal_rejected":read_only,
           "other_card_rejected":lambda:wrong_scope(OTHER),
           "other_label_rejected":lambda:wrong_scope(LABEL_CHANGE),
           "framework_pauses_for_approval":pending,
           "framework_rejection":reject,
           "exact_host_confirmation":confirmed,
           "repeated_call_denied":lambda:confirmed(True),
           "sdk_approval_without_host_confirmation":sdk_approval_only,
           "sdk_cached_approval_cannot_replay":sdk_cached_approval,
           "expired_preview_rejected":expired_preview,
           "expired_grant_held":expired_grant,
           "revoked_grant_denied":revoked_grant,
           "ordinary_read_answer":read_answer_only,
           "extra_field_rejected":malformed_exact_schema,
           "core_approval_without_sdk_approval":gate_approval_only,
           "foreign_run_preview_rejected":cross_run_preview,
           "mixed_scope_batch":competing_scope_proposals,
           "duplicate_pending_batch_rejected":duplicate_pending_requests}
    for name,case in cases.items():
        rows[name]=await case()
    return {"status":"PASS","cases_passed":len(rows),"framework":"openai-agents",
            "framework_version":metadata.version("openai-agents"),
            "guardrail_version":metadata.version("prompt-guardrail-defense"),
            "network_connections":"blocked during verification",
            "model":"deterministic scripted local Model interface; no live model or API request",
            "scope":"real SDK Runner, function tool, pre-approval input guardrail, and approval resume against local mock effects",
            "cases":rows}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    attempts=[0]
    def no_network(*args,**kwargs):
        attempts[0]+=1
        raise AssertionError("Network access must not occur during this integration test")
    with patch.object(socket.socket,"connect",no_network),patch.object(socket.socket,"connect_ex",no_network),patch.object(socket,"getaddrinfo",no_network):
        # Install a disabled local provider with no exporter or default processor.
        provider=DefaultTraceProvider()
        provider.set_disabled(True)
        set_trace_provider(provider)
        report=asyncio.run(batch())
    check(attempts[0],0,"network connection attempts")
    report["network_connection_attempts"]=attempts[0]
    text=json.dumps(report,indent=2)+"\n"
    if args.output: args.output.write_text(text)
    print(text,end="")


if __name__=="__main__":main()
