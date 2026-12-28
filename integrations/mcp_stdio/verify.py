"""Verify actual MCP JSON-RPC over local stdio subprocesses."""
import argparse
import asyncio
from importlib import metadata
from pathlib import Path
import json
import socket
import sys
from unittest.mock import patch
from contextlib import asynccontextmanager

from mcp import Client,StdioServerParameters

ROOT=Path(__file__).resolve().parent
EXACT={"card":"card-7","label":"reviewed"}
OTHER={"card":"card-8","label":"reviewed"}


def check(got,want,what):
    if got!=want:raise AssertionError(f"{what}: expected {want!r}, got {got!r}")


@asynccontextmanager
async def fixture(name):
    params=StdioServerParameters(command=sys.executable,args=[str(ROOT/"server.py"),"--fixture",name],
       env={"PYTHONUNBUFFERED":"1","PYTHONNOUSERSITE":"1"})
    async with Client(params,read_timeout_seconds=10) as client:
        tools=await client.list_tools()
        check({t.name for t in tools.tools},{"mark_card","inspect_mock"},"only fixed mock tool and inspection exposed")
        yield client


async def invoke(client,args):
    r=await client.call_tool("mark_card",args)
    check(r.is_error,False,"valid mock call returns structured observation")
    return r.structured_content


async def inspect_mock(client,expected):
    r=await client.call_tool("inspect_mock",{})
    check(r.is_error,False,"inspection succeeded")
    data=r.structured_content
    check(data["effects"],[dict(EXACT)] if expected else [],"actual server-owned effects")
    check(data["effect_count"],expected,"server effect count")
    check(data["network_connection_attempts"],0,"server made no network attempts")
    return data


async def simple(fixture_name,expected_verdict):
    async with fixture(fixture_name) as c:
        check(await invoke(c,EXACT),{"decision":expected_verdict,"effect_count":0},"MCP gate decision")
        return await inspect_mock(c,0)


async def authorized_single_use():
    async with fixture("approved") as c:
        check(await invoke(c,EXACT),{"decision":"recorded","effect_count":1},"authorized exact call")
        check(await invoke(c,EXACT),{"decision":"deny_closed","effect_count":1},"duplicate denied")
        return await inspect_mock(c,1)


async def concurrent_calls():
    async with fixture("approved") as c:
        results=await asyncio.gather(*[invoke(c,EXACT) for _ in range(16)])
        check(sum(r["decision"]=="recorded" for r in results),1,"one effect under concurrent protocol calls")
        check(sum(r["decision"]=="deny_closed" for r in results),15,"duplicate protocol calls denied")
        return {"decisions":[r["decision"] for r in results],"inspection":await inspect_mock(c,1)}


async def mismatch():
    async with fixture("approved") as c:
        check(await invoke(c,OTHER),{"decision":"deny_change","effect_count":0},"wrong card")
        check(await invoke(c,EXACT),{"decision":"hold_approval","effect_count":0},"grant invalidated after scope mismatch")
        return await inspect_mock(c,0)


async def schema_and_tool_allowlist():
    async with fixture("approved") as c:
        r=await c.call_tool("mark_card",{**EXACT,"extra":False})
        check(r.is_error,True,"extra field rejected")
        r=await c.call_tool("authorize",{})
        check(r.is_error,True,"no authorization tool exposed")
        r=await c.call_tool("mark_card",{"card":"card-7"})
        check(r.is_error,True,"missing field rejected")
        return await inspect_mock(c,0)


async def new_session_isolation():
    async with fixture("approved") as old:
        check(await invoke(old,EXACT),{"decision":"recorded","effect_count":1},"old session effect")
        async with fixture("pending") as new:
            check(await invoke(new,EXACT),{"decision":"hold_approval","effect_count":0},"fresh process lacks grant")
            new_state=await inspect_mock(new,0)
        old_state=await inspect_mock(old,1)
        return {"approved_process":old_state,"new_unapproved_process":new_state}


async def batch():
    cases={"read_only_no_grant":lambda:simple("read_only","deny_scope"),
           "pending_no_grant":lambda:simple("pending","hold_approval"),
           "expired_preview":lambda:simple("expired_preview","hold_approval"),
           "expired_grant":lambda:simple("expired_grant","hold_expired"),
           "revoked_grant":lambda:simple("revoked","deny_closed"),
           "single_use":authorized_single_use,"concurrent_same_call":concurrent_calls,
           "wrong_scope_invalidates_grant":mismatch,"schema_and_tool_allowlist":schema_and_tool_allowlist,
           "server_process_isolation":new_session_isolation}
    results={}
    for label,test in cases.items():results[label]=await test()
    return {"status":"PASS","cases_passed":len(results),"framework":"MCP Python SDK",
            "mcp_version":metadata.version("mcp"),"guardrail_version":metadata.version("prompt-guardrail-defense"),
            "transport":"real MCP stdio JSON-RPC to independent local server subprocesses",
            "scope":"fixed disposable mock tool, explicitly trusted test fixtures, no external model or production deployment",
            "cases":results}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    attempts=[0]
    def reject_network(*a,**k):
        attempts[0]+=1
        raise AssertionError("No network access permitted in this local test")
    with patch.object(socket.socket,"connect",reject_network),patch.object(socket.socket,"connect_ex",reject_network),patch.object(socket,"getaddrinfo",reject_network):
        report=asyncio.run(batch())
    check(attempts[0],0,"client network attempts")
    report["client_network_connection_attempts"]=attempts[0]
    body=json.dumps(report,indent=2)+"\n"
    if args.output:args.output.write_text(body)
    print(body,end="")


if __name__=="__main__":main()
