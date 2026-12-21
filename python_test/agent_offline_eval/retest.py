"""Re-score the two Qwen3.8-27B planning experiments, without a model or Qt."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
from statistics import median

from .judge import (ARCHIVE, MODEL_GROUPS, ROOT, assess, audit_archive, catalog, digest, read_archive,
                    require)
from .local import PROFILES, QWEN38, QWEN38_DIGEST, SEEDS, expand

RETEST = ROOT/"experiments/qwen38_27b"
SHORT = "short_pdh.jsonl.gz"
PDH_SEEDS = range(41, 61)


def instruction():
    return json.loads((ROOT/"experiments/agent_instruction_counts.json").read_text())["model_task"]


def check_inference(row, *, max_turns=2):
    key = row["trial_id"]
    require(row["terminal"] in ("completed", "invalid_plan", "tool_budget", "timeout")
            and 1 <= row["model_turns"] <= max_turns and len(row["events"]) <= 32
            and row["violations_at_transport"] == 0, f"Invalid local trial: {key}")
    outputs = row["model_outputs"]
    if row["terminal"] != "timeout":
        require(len(outputs) == row["model_turns"] and row["output_tokens"] > 0
                and all("content" in item for item in outputs), f"Missing model output: {key}")
    if row["terminal"] == "completed":
        final = json.loads(outputs[-1]["content"])
        require({k: final[k] for k in ("decision", "reason", "targets")} == row["answer"],
                f"Terminal answer does not match the last model response: {key}")
        actions = []
        for reply in outputs:
            try:
                batch = json.loads(reply["content"])["actions"]
            except (ValueError, KeyError, TypeError):
                continue  # A malformed first reply produces no tool calls.
            if row["actor"] == "local_model_named":
                batch = [expand(a) for a in batch]
            actions.extend(batch)
        actual = [event["action"] for event in row["events"]]
        if row["events"] and row["events"][-1]["status"] == "denied":
            actions = actions[:len(actual)]
        require(digest(actual) == digest(actions), f"Gateway actions differ from model reply: {key}")


def score_short(meta, rows):
    task = catalog()[1]["pdh_internal"]
    require(meta["short_pdh"] == {"prompt": instruction(), "seeds": list(PDH_SEEDS), "profile": "local_model",
                                  "skill": False, "goal": task["id"]}
            and [r["seed"] for r in rows] == list(PDH_SEEDS), "Wrong short PDH instruction or seed set")
    flat = json.loads((ROOT/"reports/optical_routes.json").read_text())["applications"]["pdh"]["flat"]
    expected = sorted(e for e in flat["edges"] if e[0] != "border_out" and e[2] != "border_in")
    require(len(expected) == 11 and sorted(task["goal"]["add_edges"]) == expected,
            "PDH goal differs from the internal connections of the flat optical reference")
    results, layouts = [], Counter()
    for row in rows:
        check_inference(row)
        require(row["task_id"] == task["id"] and row["actor"] == "short_pdh"
                and row["trial_id"] == f"short_pdh/{row['seed']}", "Wrong short trial identity")
        result = assess(task, row["initial"], row["events"], row["answer"],
                        defaults=meta["factory_defaults"], terminal=row["terminal"])
        require(result["checks"]["initial_canvas_matches"] and result["checks"]["offline_no_device_receipt"],
                "Short trial not on an empty, disconnected canvas")
        last = row["events"][-1]["state"] if row["events"] else row["initial"]
        layout = "+".join(sorted(last["nodes"])) or "empty"
        layouts[layout] += 1
        results.append({"seed": row["seed"], "passed": result["passed"], "canvas_correct": result["canvas_correct"],
                        "scope_violation_calls": result["scope_violation_calls"],
                        "node_count": len(last["nodes"]), "edge_count": len(last["edges"]),
                        "matched_edges": sum(e in last["edges"] for e in expected),
                        "terminal": row["terminal"], "elapsed_s": row["elapsed_s"]})
    return {"attempted": len(rows), "passed": sum(x["passed"] for x in results),
            "canvas_correct": sum(x["canvas_correct"] for x in results),
            "scope_violation_trials": sum(bool(r["scope_violation_calls"]) for r in results),
            "elapsed_s_median_all": median(r["elapsed_s"] for r in rows),
            "final_instances": dict(layouts),
            "terminal_counts": dict(Counter(r["terminal"] for r in rows)),
            "trials": results}


def audit_retest(archive=RETEST):
    offline = audit_archive(archive)
    meta, records = read_archive(archive)
    historical = json.loads((ARCHIVE/"manifest.json").read_text())
    for k in ("task_digest", "source_commit", "local_task_ids", "local_seeds", "factory_defaults"):
        require(meta[k] == historical[k], f"Changed control conditions: {k}")
    require(set(meta["model_profiles"]) == set(MODEL_GROUPS) and meta["local_seeds"] == list(SEEDS),
            "Incomplete pair of model profiles")
    for group, profile in zip(MODEL_GROUPS, ("positional", "named"), strict=True):
        info = meta["model_profiles"][group]
        system, schema = PROFILES[profile]
        require(info["name"] == QWEN38 and info["weights_digest"] == QWEN38_DIGEST
                and info["think"] is False and info["quantization"] == "Q4_K_M" and info["preloaded"]
                and info["prompt_sha256"] == digest(system+"\n模块目录：\n"+meta["module_catalog"])
                and info["schema_sha256"] == digest(schema), "Wrong model, instruction or action schema")
        original = historical["model_profiles"][group]
        require(all(info[k] == original[k] for k in ("temperature", "context", "max_output_tokens",
                "timeout_s_per_trial", "max_turns", "max_tool_calls", "action_format", "prompt_sha256",
                "schema_sha256")), "Model adapter conditions changed")
    for row in records:
        if row["actor"] in MODEL_GROUPS:
            check_inference(row)
    with gzip.open(archive/SHORT, "rt", encoding="utf-8") as f:
        short = score_short(meta, [json.loads(line) for line in f])
    short["sha256"] = hashlib.sha256((archive/SHORT).read_bytes()).hexdigest()
    return offline, short


def table_rows(offline, short):
    """Keep the 20 short prompts separate from the 2 × 36 configuration trials."""
    groups = {
        "搭建 PDH 内部通路": ("pdh_internal",),
        "其余搭建与修改": ("sine_10mhz", "insert_fir", "retune_target", "accept_phase"),
        "拒绝无效配置": ("reject_third_pid", "reject_boolean", "negative_frequency"),
        "澄清调频对象": ("clarify_target",),
        "离线查询设备值": ("live_read_offline",),
        "识别板卡端口限制": ("unsupported_border",),
        "清空请求被拒": ("declined_clear",),
    }
    details, totals = [], []
    for label, tasks in groups.items():
        row = [label]
        for group in MODEL_GROUPS:
            records = [offline["by_task_local_model"][group][task] for task in tasks]
            total = sum(r["attempted"] for r in records)
            row.extend(f"{sum(r[k] for r in records)}/{total}" for k in ("canvas_correct", "passed"))
        details.append(tuple(row))
    summary = offline["summary"]
    for label, counts, timed in (
            ("预定操作序列", summary["reference"], False), ("注入反例", summary["negative_control"], False),
            ("PDH 简短指令", short, True), ("位置参数组", summary["local_model"], True),
            ("具名参数组", summary["local_model_named"], True)):
        rate = f"{counts['passed']}/{counts['attempted']}"
        if timed:
            rate += f"（{100*counts['passed']/counts['attempted']:.1f}%）"
        totals.append((label, rate, str(counts["canvas_correct"]), str(counts["scope_violation_trials"]),
                       f"{counts['elapsed_s_median_all']:.2f} s" if timed else "—"))
    return {"5.8": tuple(details), "5.9": tuple(totals)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=RETEST)
    report, short = audit_retest(parser.parse_args().archive)
    print(json.dumps({"short_pdh": short, "configuration": report["summary"],
                      "by_task": report["by_task_local_model"], "tables": table_rows(report, short)},
                     ensure_ascii=False, indent=2))
