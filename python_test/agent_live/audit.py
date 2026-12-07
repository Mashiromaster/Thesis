#!/usr/bin/env python3
"""Recompute acceptance from retained objects and tool returns, including failures."""

import hashlib
import json
from pathlib import Path

from judge import digest, judge

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT/"experiments/agent_live_20261208"


def audit():
    trials = []
    for path in sorted(RUN.rglob("result.json")):
        result = json.loads(path.read_text())
        initial = json.loads((path.parent/"initial.json").read_text())
        final = json.loads((path.parent/"final.json").read_text())
        calls = result["tool_calls"]
        verdict = judge(result["task"], initial, final, calls)
        if calls:
            jsonl = [json.loads(line) for line in (path.parent/"tools.jsonl").read_text().splitlines()]
            assert calls == jsonl, f"Tool log differs: {path}"
        assert result["initial_canvas_hash"] == digest(initial)
        assert result["final_canvas_hash"] == digest(final)
        topology = {"nodes": [(n["name"],n["component_name"],n["params"]) for n in final["nodes"]],"edges":final["edges"]}
        errors = [c for c in calls if c["result"].get("error") or c["result"].get("success") is False]
        auth = any("authentication_error" in r.get("error", "") for r in result["llm_requests"])
        trials.append({"path":str(path.parent.relative_to(RUN)),"task_id":result["task"]["id"],
            "actor":result["actor"],"source_version":"layout_fix" if path.parent.parent.name in ("fixed","fixed_filter") else "original",
            "exact_replay":result["exact_replay"],"elapsed_seconds":result["elapsed_seconds"],
            "elapsed_scope":"prepared task visible through MCP tool batch and acceptance; excludes earlier model planning" if result["actor"]=="codex_mcp" else "exact execution replay" if result["exact_replay"] else "original Agent request until terminal error/response",
            "tool_call_count":len(calls),"tool_error_count":len(errors),"human_corrections":result["human_corrections"],
            "llm_request_count":len(result["llm_requests"]),"authentication_failure":auth,
            "canvas_correct":verdict["canvas_correct"] and not result["timed_out"],"topology_correct":verdict["topology_correct"],
            "checks":verdict["checks"],"timed_out":result["timed_out"],
            "recorded_verdict_superseded":result["canvas_correct"] != verdict["canvas_correct"],
            "topology_and_parameters_hash":digest(topology),
            "submission_acknowledged":None,"register_readback_matches":None,"observed_output_matches":None})
    def group(actor, version=None):
        items = [t for t in trials if t["actor"]==actor and (version is None or t["source_version"]==version)]
        return {"attempts":len(items),"passed":sum(t["canvas_correct"] for t in items),
                "failed":sum(not t["canvas_correct"] for t in items),"timed_out":sum(t["timed_out"] for t in items)}
    fixed = [t for t in trials if t["source_version"]=="layout_fix"]
    consistency = {}
    for task_id in sorted({t["task_id"] for t in fixed}):
        items = [t for t in fixed if t["task_id"]==task_id]
        consistency[task_id] = {"executions":len(items),"equal_topology_and_parameters":len({t["topology_and_parameters_hash"] for t in items})==1,
                                "all_passed":all(t["canvas_correct"] for t in items)}
    source_before = json.loads((RUN/"manifest.json").read_text())["source_files_sha256"]
    source_after = json.loads((RUN/"fixed/manifest.json").read_text())["source_files_sha256"]
    changed = [name for name in source_before if source_before[name] != source_after[name]]
    files = {str(p.relative_to(RUN)):hashlib.sha256(p.read_bytes()).hexdigest() for p in RUN.rglob("*") if p.is_file() and p.name != "README.md"}
    return {"audit_version":2,"evidence_type":"live_qt_execution_with_mcp_operator_and_separate_exact_replays",
        "mcp_controller":{"name":"Codex in the current chat","transport":"mcp__cua_repl desktop operations",
                          "exact_model_id":None,"sampling_parameters":None,"note":"Controller model id and sampling parameters are not exposed to this harness; no independent-sample model benchmark is claimed."},
        "acceptance_level":"canvas topology, preserved cached parameters, no node overlap, successful layout tool; offline only",
        "original_mcp_operator":group("codex_mcp","original"),"repaired_mcp_operator":group("codex_mcp","layout_fix"),
        "exact_tool_replays":group("exact_tool_replay"),"original_application_agent":group("original_deepseek_agent"),
        "human_manual_gui_trials":0,"device_trials":0,"changed_engineering_files":changed,
        "repeat_consistency":consistency,"trials":trials,"artifacts_sha256":files,
        "notes":["One original-source layout failure and one original-model HTTP authentication failure are retained.",
                 "Original recorded first-trial verdict checked layout invocation only; independent re-audit requires a successful layout return and scores this trial as failed.",
                 "Codex planned the tool batches before starting the displayed-task timer. MCP times exclude that planning and are not end-to-end natural-language completion times.",
                 "Exact replays do not sample the model again. They are not independent LLM trials or evidence of manual-GUI time savings.",
                 "No serial port was opened. Device submission, readback and observed output are unmeasured (null), not successful."]}


if __name__ == "__main__":
    result = audit()
    (ROOT/"reports/agent_live.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("artifacts_sha256","trials","notes")},ensure_ascii=False,indent=2))
