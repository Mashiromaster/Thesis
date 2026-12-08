#!/usr/bin/env python3
"""Use the real stdio MCP server; no Qt, FPGA, credentials or model calls."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import anyio
from mcp import StdioServerParameters
from mcp.client import Client


async def probe(source, output):
    parameters=StdioServerParameters(command=sys.executable,args=["-m","FPGA_Agent.mcp_server"],cwd=str(source),env=os.environ.copy())
    calls=[]
    with anyio.fail_after(30):
        async with Client(parameters,raise_exceptions=True,read_timeout_seconds=10) as client:
            discovered=await client.list_tools()
            inventory=[{"name":tool.name,"read_only":bool(tool.annotations.read_only_hint)} for tool in discovered.tools]
            async def call(name,arguments,expected):
                result=await client.call_tool(name,arguments)
                payload=json.loads(result.content[0].text)
                observed=(not result.is_error and payload.get("ok") is True
                          and (name!="validate_connection" or payload.get("compatible") is True))
                calls.append({"tool":name,"arguments":arguments,"is_error":result.is_error,"response":payload,
                              "expected_accept":expected,"matched_expectation":observed==expected})
            await call("list_module_types",{},True)
            await call("get_module_spec",{"module_type":"通用状态机"},True)
            await call("validate_parameters",{"module_type":"累加器","parameters":{"freq":10000000}},True)
            await call("validate_parameters",{"module_type":"累加器","parameters":{"freq":-1}},False)
            await call("validate_connection",{"source_module":"三角函数运算器","source_port":"SIN","destination_module":"PID控制器","destination_port":"IN"},True)
            await call("validate_connection",{"source_module":"布尔值：是","source_port":0,"destination_module":"PID控制器","destination_port":"IN"},False)
            design={"nodes":[{"id":"acc","module_type":"累加器","parameters":{}},{"id":"trig","module_type":"三角函数运算器","parameters":{}}],
                    "connections":[{"source":{"node":"acc","port":"SLOW_OUT"},"destination":{"node":"trig","port":"IN"}}]}
            await call("validate_design",{"design":design},True)
            invalid=json.loads(json.dumps(design)); invalid["connections"].append({"source":{"node":"acc","port":"FAST_OUT"},"destination":{"node":"trig","port":"IN"}})
            await call("validate_design",{"design":invalid},False)
            result={"source_commit":subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip(),
                    "server_name":client.server_info.name,"transport":"real stdio child process",
                    "tools":inventory,"calls":calls,"passed":len(inventory)==5 and all(t["read_only"] for t in inventory) and all(c["matched_expectation"] for c in calls),
                    "scope":"Offline semantic validation through actual MCP transport; not GUI mutation, model accuracy, device submission or hardware readback."}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"passed":result["passed"],"tools":len(inventory),"calls":len(calls),"matched":sum(c["matched_expectation"] for c in calls)},indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--output",type=Path,default=Path(__file__).resolve().parent/"results/mcp_stdio.json")
    args=parser.parse_args()
    anyio.run(probe,args.source.resolve(),args.output.resolve())
