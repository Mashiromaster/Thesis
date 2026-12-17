"""A fixed three-choice local-model test. Only a disposable, disconnected Qt canvas is used."""
import argparse
from hashlib import sha256
from itertools import permutations
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_offline_eval.host import QtHost, export_pinned
from agent_offline_eval.local import provider, request
from agent_reuse import connect
from frontend_reuse import ROOT, require
from optical_routes import BRANCH, define_branch
from pdh_replay import COMMIT, TEMPLATE

PLAN = ROOT / "experiments/pdh-design-cases.json"
SKILL = TEMPLATE.parent.parent / "SKILL.md"
FORMAT = {"type": "object", "required": ["choice"], "additionalProperties": False,
          "properties": {"choice": {"type": "string", "enum": ["A", "B", "C"]}}}


def choose(port, plan, prompt, order):
    menu = "\n".join(f"{k}. {plan['options'][name]}" for k, name in zip("ABC", order, strict=True))
    messages = [{"role": "system", "content": plan["system"] + "\n" + menu},
                {"role": "user", "content": prompt}]
    reply = request(port, "/api/chat", {"model": plan["model"], "messages": messages,
                    "stream": False, "format": FORMAT, "options": {"seed": plan["seed"],
                    "num_ctx": plan["context"], "temperature": plan["temperature"],
                    "num_predict": plan["limit"]}}, timeout=45)
    raw = reply["message"]["content"]
    value = json.loads(raw)["choice"]
    require(value in FORMAT["properties"]["choice"]["enum"], raw)
    return raw, order["ABC".index(value)]


def execute(canvas, definition, choice):
    """Apply the selected design without receiving the prompt or the expected answer."""
    paths, calls = [], []
    window = canvas.window
    window._apply_routing = lambda dst, src, *args, **kwargs: paths.append([src, dst]) or True
    lib = window.custom_composite_library
    lib.save_definition(definition)
    lib.reload()

    def call(tool, args):
        cid = str(len(calls) + 1)
        r = json.loads(canvas.gateway.dispatch(tool, args, run_id=canvas.run_id, call_id=cid))
        require(r["call_id"] == cid and r["run_id"] == canvas.run_id
                and r["status"] == "local_staged" and not r["readback_verified"], r)
        calls.append(tool)
        return r["result"]

    def create(kind):
        return call("create_module", {"module_type": kind})["node_name"]

    require(not canvas.snapshot()["nodes"] and not canvas.snapshot()["serial_open"], "Canvas not empty/offline")
    if choice == "pdh-design":
        # Only the saved wiring is needed. This task does not request the optional sweep.
        require("references/pdh-route.json" in SKILL.read_text(), "Skill lost the route reference")
        route = json.loads(TEMPLATE.read_text())
        names = {role: create(kind) for role, kind in route["nodes"].items()}
        for a, i, b, j in route["connections"]:
            call(*connect(names[a], i, names[b], j))
    elif choice == "mix-filter":
        create(BRANCH)
    else:
        require(choice == "view", choice)
    state = canvas.snapshot()
    require(not state["serial_open"] and not canvas.host.violations, "Attempted serial access")
    return {"nodes": sorted(state["nodes"]), "edges": state["edges"], "routes": sorted(paths),
            "created": calls.count("create_module"), "connected": calls.count("connect_modules"),
            "serial_attempts": canvas.host.violations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--models", type=Path, default=Path.home()/".ollama/models")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.environ["DCLOCKING_MCP_LIVE"] = "0"
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    plan = json.loads(PLAN.read_text())
    trials, observations = [], {}
    with TemporaryDirectory() as td:
        base = Path(td)
        export_pinned(args.repo, COMMIT, base / "source")
        host = QtHost(base / "source")
        with host.canvas(base / "library", "library") as canvas:
            definition = define_branch(canvas.window.custom_composite_library)
        with provider("ollama", args.models, plan["model"], base / "ollama.log") as (port, params):
            for index, task in enumerate(plan["tasks"]):
                for order in permutations(plan["options"]):
                    raw, choice = choose(port, plan, task["prompt"], order)
                    uid = str(len(trials))
                    with host.canvas(base / uid, uid) as canvas:
                        actual = execute(canvas, definition, choice)
                    require(observations.setdefault(choice, actual) == actual, "Variable canvas for one choice")
                    trials.append({"task": index, "order": order, "raw": raw, "applied": choice})
                    print(index, uid, choice, flush=True)
    sources = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in (PLAN, SKILL, TEMPLATE)}
    report = {"source_commit": COMMIT, "sources": sources, "model": params["name"],
              "weights_digest": params["weights_digest"], "runtime": params["runtime"], "format": FORMAT,
              "scope": "single selection, separate local adapter, real offline Qt gateway, no board ports",
              "trials": trials, "observations_by_choice": observations}
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
