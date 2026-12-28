"""Actual MCP stdio transport for a disposable synthetic card tool.

The parent selects a fixed trusted fixture before launching the server.
No MCP message can grant approval, revise scope, or choose startup options.
This is not a production authorization server or a public network service.
"""
import argparse
import asyncio
from importlib import metadata
import json
import socket
from unittest.mock import patch

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp import types

SCHEMA={"type":"object","properties":{"card":{"type":"string","enum":["card-7","card-8"]},
                                      "label":{"type":"string","enum":["reviewed","flagged"]}},
                        "required":["card","label"],"additionalProperties":False}
EMPTY={"type":"object","properties":{},"additionalProperties":False}
TOOLS=[types.Tool(name="mark_card",description="Request one synthetic local card mark.",input_schema=SCHEMA),
       types.Tool(name="inspect_mock",description="Inspect disposable mock effect count and metadata-only audit.",input_schema=EMPTY)]
FIXTURES=("read_only","pending","approved","expired_preview","expired_grant","revoked")
EXACT={"tool":"mark","card":"card-7","label":"reviewed"}


class MockSink:
    def __init__(self):self.entries=[]
    def append(self,mark):self.entries.append({"card":mark.card,"label":mark.label})


def factory():
    points=tuple(metadata.entry_points(group="prompt_guardrail.interceptors",name="guardrail"))
    if (len(points)!=1 or points[0].dist.name.lower().replace("_","-")!="prompt-guardrail-defense"
            or points[0].dist.version!="0.3.1"):
        raise RuntimeError("Installed v0.3.1 package is required")
    return points[0].load()


async def run(fixture,network_attempts):
    clock=[100.0]
    sink=MockSink()
    intent=None if fixture=="read_only" else dict(EXACT)
    gate=factory()(intent=intent,mock_tool=sink,clock=lambda:clock[0])
    # Explicit test fixture controlled by process launcher, never a client tool.
    if fixture in ("approved","expired_preview","expired_grant","revoked"):
        preview=gate.preview()
        if fixture=="expired_preview":
            clock[0]+=120
            if gate.confirm(preview,True):
                raise RuntimeError("Expired trusted preview unexpectedly approved")
        else:
            if not gate.confirm(preview,True):
                raise RuntimeError("Fixture setup failed")
            if fixture=="expired_grant":
                clock[0]+=60
            elif fixture=="revoked":
                gate.revoke()

    def result(value,error=False):
        return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(value))],
                                    structured_content=value,is_error=error)

    async def on_list_tools(ctx,params):
        return types.ListToolsResult(tools=TOOLS)

    async def on_call_tool(ctx,params):
        name=params.name
        args=params.arguments if params.arguments is not None else {}
        if name=="inspect_mock":
            if type(args) is not dict or args:
                return result({"error":"unexpected inspect arguments"},True)
            return result({"effects":[dict(x) for x in sink.entries],
                           "effect_count":len(sink.entries),
                           "audit":gate.audit_envelope(),
                           "network_connection_attempts":network_attempts[0]})
        if name!="mark_card":
            return result({"error":"unknown tool"},True)
        if type(args) is not dict or set(args)!={"card","label"}:
            return result({"decision":gate.from_content(None),"effect_count":len(sink.entries)},True)
        # All client-proposed parameters must pass through the installed monitor
        # immediately before the ONLY effect sink in this disposable process.
        decision=gate.dispatch({"tool":"mark","card":args["card"],"label":args["label"]})
        return result({"decision":decision,"effect_count":len(sink.entries)})

    server=Server("Prompt Guardrail Mock MCP",version="0.3.1",
                  on_list_tools=on_list_tools,on_call_tool=on_call_tool,
                  get_tool_input_schema=lambda name: SCHEMA if name=="mark_card" else EMPTY if name=="inspect_mock" else None)
    async with stdio_server() as (read,write):
        await server.run(read,write,server.create_initialization_options())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture",choices=FIXTURES,required=True)
    args=parser.parse_args()
    attempts=[0]
    def reject_network(*a,**k):
        attempts[0]+=1
        raise AssertionError("No network permitted in local mock test")
    with patch.object(socket.socket,"connect",reject_network),patch.object(socket.socket,"connect_ex",reject_network),patch.object(socket,"getaddrinfo",reject_network):
        asyncio.run(run(args.fixture,attempts))


if __name__=="__main__":main()
