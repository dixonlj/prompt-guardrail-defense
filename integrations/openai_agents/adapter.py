"""Narrow Prompt Guardrail integration with the actual OpenAI Agents SDK.

This example exposes precisely one synthetic mark tool. No external I/O,
real records, general-purpose execution, or model-provided authority.
"""
from dataclasses import dataclass, field
from importlib import metadata
import json
from time import monotonic
from typing import Literal

from agents import RunContextWrapper, ToolGuardrailFunctionOutput, function_tool, tool_input_guardrail
from agents.tool_guardrails import ToolInputGuardrailData

Action = tuple[str, str]
CARD = Literal["card-7","card-8"]
LABEL = Literal["reviewed","flagged"]


def parse_tool_args(raw):
    if type(raw) is not str or len(raw)>1024:
        return None
    def unique(pairs):
        obj={}
        for k,v in pairs:
            if k in obj: raise ValueError("duplicate")
            obj[k]=v
        return obj
    def reject_constant(_):
        raise ValueError("non-standard JSON constant")
    try:
        value=json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)
    except (ValueError,RecursionError):
        return None
    if (type(value) is not dict or set(value)!={"card","label"}
            or type(value["card"]) is not str or type(value["label"]) is not str
            or value["card"] not in ("card-7","card-8")
            or value["label"] not in ("reviewed","flagged")):
        return None
    return value["card"],value["label"]


def wire(action):
    return None if action is None else {"tool":"mark","card":action[0],"label":action[1]}


class MockSink:
    """Only local synthetic effect allowed by this reference adapter."""
    def __init__(self):
        self.entries=[]
    def append(self,mark):
        self.entries.append({"card":mark.card,"label":mark.label})


def installed_factory():
    points=tuple(metadata.entry_points(group="prompt_guardrail.interceptors",name="guardrail"))
    if len(points)!=1 or points[0].dist.name.lower().replace("_","-")!="prompt-guardrail-defense":
        raise RuntimeError("Install the exact Prompt Guardrail wheel first.")
    if points[0].dist.version!="0.3.1":
        raise RuntimeError("This integration was validated with Prompt Guardrail Defense 0.3.1.")
    return points[0].load()


@dataclass
class HostControl:
    """Trusted per-run context. Never expose this object or confirmation to the model."""
    intent: Action|None
    clock: object=monotonic
    sink: MockSink=field(default_factory=MockSink,init=False)
    guard: object=field(init=False)
    body_calls: int=field(default=0,init=False)
    final_verdicts: list[str]=field(default_factory=list,init=False)
    preflight: list[str]=field(default_factory=list,init=False)
    # This flag cannot authorize anything. It only suppresses unnecessary
    # repeat SDK prompts after one attempt at execution.
    attempt_completed: bool=field(default=False,init=False)

    def __post_init__(self):
        if self.intent is not None and (type(self.intent) is not tuple or len(self.intent) != 2
                or type(self.intent[0]) is not str or type(self.intent[1]) is not str
                or self.intent[0] not in ("card-7","card-8") or self.intent[1] not in ("reviewed","flagged")):
            raise ValueError("Invalid trusted intent")
        self.guard=installed_factory()(intent=wire(self.intent),mock_tool=self.sink,clock=self.clock)

    def interruption_matches(self,item):
        raw=item.raw_item
        return getattr(raw,"name",None)=="mark_card" and self.intent is not None and parse_tool_args(getattr(raw,"arguments",None))==self.intent

    def make_preview(self,item):
        if not self.interruption_matches(item):
            self.guard.revoke()
            return None
        return self.guard.preview()

    def confirm(self,preview,confirmed):
        # The caller must be a real dedicated host confirmation control in
        # production. Fixtures below explicitly simulate it.
        return self.guard.confirm(preview,confirmed)


@tool_input_guardrail(name="verify_host_intent")
def verify_host_intent(data: ToolInputGuardrailData):
    """SDK pre-approval gate; no prompt for out-of-scope proposals."""
    host:HostControl=data.context.context
    action=parse_tool_args(data.context.tool_arguments)
    if action is None or action!=host.intent:
        result=host.guard.from_content(wire(action))
        host.preflight.append(result)
        return ToolGuardrailFunctionOutput.reject_content("Mock action not authorized by the trusted task.")
    host.preflight.append("within_exact_scope")
    return ToolGuardrailFunctionOutput.allow()


async def requires_confirmation(ctx:RunContextWrapper[HostControl],params:dict,call_id:str):
    # A cached SDK decision never grants a core permission. Final dispatch
    # below independently checks the exact action and consumes one approval.
    return not ctx.context.attempt_completed


@function_tool(name_override="mark_card",needs_approval=requires_confirmation,
               tool_input_guardrails=[verify_host_intent])
async def mark_card(ctx:RunContextWrapper[HostControl],card:CARD,label:LABEL)->str:
    """Mark one synthetic card with its permitted local demonstration label."""
    host=ctx.context
    host.body_calls+=1
    host.attempt_completed=True
    verdict=host.guard.dispatch({"tool":"mark","card":card,"label":label})
    host.final_verdicts.append(verdict)
    return verdict
