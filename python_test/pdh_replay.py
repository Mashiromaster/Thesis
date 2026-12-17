"""Replay a PDH connection template on a disconnected Qt canvas via in-process MCP.

The client follows a fixed plan. No LLM, board, persistent schedule or server.
"""
import argparse
import asyncio
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_offline_eval.host import QtHost, export_pinned
from frontend_reuse import ROOT, require

COMMIT = "4b1c77a84d4e904642195ad7b66ef0aa493562f9"
TEMPLATE = ROOT / "experiments/pdh-design/references/pdh-route.json"


async def with_qt(canvas, template, order, stale_name=None):
    """Serve the queued Qt invocations while the MCP tools run in worker threads."""
    task = asyncio.create_task(replay(canvas, template, order, stale_name))
    while not task.done():
        canvas.host.app.processEvents()
        await asyncio.sleep(0.005)
    return await task


def bind(edges, names):
    return sorted([[names.get(a, a), i, names.get(b, b), j] for a, i, b, j in edges])


def add_boundary(canvas, edges):
    """Mirror the four manual board-port gestures from optical_routes.py."""
    scene = canvas.window.scene
    nodes = {n.name: n for n in scene.items() if isinstance(n, canvas.host.node)}
    for a, i, b, j in edges:
        src = scene.left_ports[i] if a == "border_out" else nodes[a].out_ports[i]
        dst = scene.right_ports[j] if b == "border_in" else nodes[b].in_ports[j]
        require(scene.create_connection(src, dst), (a, i, b, j))


def save_route(case, template, path):
    """Save actual connections by signal role, discarding temporary instance names."""
    names = {name: role for role, name in case["roles"].items()}
    edges = bind(case["edges"], names)
    route = dict(template)
    route["connections"] = [e for e in edges if e[0] in template["nodes"] and e[2] in template["nodes"]]
    route["board"] = [e for e in edges if e not in route["connections"]]
    for key in ("connections", "board"):
        require(route[key] == sorted(template[key]), "Role mismatch in " + key)
    path.write_text(json.dumps(route, ensure_ascii=False, indent=2) + "\n")


async def replay(canvas, template, order, stale_name):
    from mcp.client import Client
    from FPGA_Agent.mcp_live_service import LiveCanvasHost
    from FPGA_Agent.mcp_live_host import QtMainThreadInvoker
    from FPGA_Agent.mcp_server import create_mcp_server

    window = canvas.window
    window._apply_routing = lambda *args, **kwargs: True
    window.scene.param_apply_handler = lambda node, params: node._commit_pending_cache_update()
    host = LiveCanvasHost(canvas.host.bridge_cls(window), QtMainThreadInvoker(window), allow_writes=True)
    calls = Counter()
    async with Client(create_mcp_server(live_host=host), raise_exceptions=True) as client:
        async def call(name, **args):
            result = await client.call_tool(name, args)
            data = result.structured_content or json.loads(result.content[0].text)
            require(data["ok"], data)
            calls[name] += 1
            return data.get("result", data)

        roles = {}
        for role in order:
            item = await call("create_module", component_name=template["nodes"][role])
            roles[role] = item["node_name"]
        for a, i, b, j in bind(template["connections"], roles):
            await call("connect_modules", source_node=a, source_port=i,
                       destination_node=b, destination_port=j)
        add_boundary(canvas, bind(template["board"], roles))
        expected = bind(template["connections"] + template["board"], roles)

        async def check_edges():
            items = (await call("list_connections"))["connections"]
            # The bridge labels both canvas boundaries "?". Recover direction from the port.
            edges = []
            for item in items:
                s, d = item["source"], item["destination"]
                src = "border_out" if s["node"] == "?" else s["node"]
                dst = "border_in" if d["node"] == "?" else d["node"]
                edges.append([src, s["port_idx"], dst, d["port_idx"]])
            edges.sort()
            require(edges == expected == canvas.snapshot()["edges"], edges)
            return edges

        sweep = template["sweep"]
        def find_reference(edges):
            drivers = [a for a, i, b, j in edges if (i, b, j) == (0, roles["oscillator"], 0)]
            require(drivers == [roles["reference"]], "Missing or ambiguous reference")
            return drivers[0]

        reference = find_reference(await check_edges())
        require(sweep["target"] == "reference" and sweep["ratio"] == 1, "Unexpected sweep plan")
        for role, hz in sweep["initial_hz"].items():
            await call("set_parameter", node_name=roles[role], params={"ratio": 1, "freq": hz})
        previous = canvas.snapshot()
        initial = {role: previous["nodes"][roles[role]]["params"]["freq"] for role in sweep["initial_hz"]}
        require(initial == sweep["initial_hz"] and not previous["serial_open"], "Invalid initial state")
        # Only the separate negative control deliberately follows the old name.
        target = stale_name if stale_name is not None else reference
        if stale_name is not None:
            require(target == roles["scan"], "The negative control needs swapped accumulator slots")
        log = []
        for index, hz in enumerate(sweep["frequencies_hz"]):
            if index:
                await asyncio.sleep(sweep["interval_s"])
            edges = await check_edges()
            params = (await call("get_node_params", node_name=target))["params"]
            require(find_reference(edges) == reference and params["ratio"] == 1 and
                    previous == canvas.snapshot() and not previous["serial_open"], "Plan changed")
            receipt = await call("set_parameter", node_name=target, params={"freq": hz})
            cache = (await call("get_node_params", node_name=target))["params"]
            expected_state = deepcopy(previous)
            expected_state["nodes"][target]["params"]["freq"] = hz
            previous = canvas.snapshot()
            require(previous == expected_state and cache["freq"] == hz and
                    receipt["effect"] == "local_staged", (target, cache, receipt))
            log.append({"requested_hz": hz, "cached_hz": cache["freq"], "effect": receipt["effect"],
                        "reference_hz": previous["nodes"][reference]["params"]["freq"],
                        "scan_hz": previous["nodes"][roles["scan"]]["params"]["freq"]})
        edges = await check_edges()
    require(not canvas.host.violations and not previous["serial_open"], "Serial access attempted")
    return {"roles": roles, "edges": edges, "target": target, "initial_hz": initial, "steps": log,
            "calls": dict(calls), "serial_attempts": canvas.host.violations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="DClocking checkout containing the pinned commit")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.environ["DCLOCKING_MCP_LIVE"] = "0"
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    raw = TEMPLATE.read_bytes()
    template = json.loads(raw)
    roles = list(template["nodes"])
    roles.remove("scan")
    roles.remove("reference")
    cases = []
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        export_pinned(args.repo, COMMIT, base / "source")
        host = QtHost(base / "source")
        saved = base / "saved-route.json"
        for first in (["reference", "scan"], ["scan", "reference"]):
            if cases:
                template = json.loads(saved.read_text())
            with host.canvas(base / first[0], first[0]) as canvas:
                cases.append(asyncio.run(with_qt(canvas, template, first + roles)))
            save_route(cases[-1], template, saved)
        with host.canvas(base / "stale", "stale") as canvas:
            control = asyncio.run(with_qt(canvas, template, ["scan", "reference"] + roles, cases[0]["target"]))
        require(control["edges"] == cases[1]["edges"] and control["roles"] == cases[1]["roles"],
                "Negative control did not start from the swapped configuration")
    flat = json.loads((ROOT / "reports/optical_routes.json").read_text())["applications"]["pdh"]["flat"]
    require(cases[0]["edges"] == flat["edges"], "PDH reference mismatch")
    require(cases[0]["target"] != cases[1]["target"], "Slot swap did not occur")
    require(args.output.resolve() != TEMPLATE.resolve(), "Keep the original route template")
    report = {"source_commit": COMMIT, "reloaded_saved_route": True, "template_sha256": sha256(raw).hexdigest(),
              "scope": "scripted in-process MCP, disconnected Qt, local cache only",
              "interval_s": template["sweep"]["interval_s"], "cases": cases, "stale_name_control": control}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
