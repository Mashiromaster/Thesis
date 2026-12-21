"""Reconstruct the PDH comparisons from responses, receipts and final port pairs."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

from .judge import assess, catalog, digest, edges, read_archive, require
from .local import MAX_ACTIONS, MAX_TOKENS, MAX_TURNS, TIMEOUT_S
from .pdh_prompt import ARCHIVE, PHASES, STAGED, phase_prompt, protocol, schedule
from .retest import RETEST, SHORT, check_inference

LABELS = {"short": "仅给出实验名称", "routing": "说明信号走向", "independent": "补充累加器分工"}


def inspect_trial(row, task, defaults, staged=False):
    key = row["trial_id"]
    check_inference(row, max_turns=len(PHASES) if staged else MAX_TURNS)
    events, initial = row["events"], row["initial"]
    outputs = row["model_outputs"]
    require(row["task_id"] == task["id"] and not initial["nodes"] and not initial["edges"]
            and 0 <= row["output_tokens"] <= MAX_TOKENS*row["model_turns"]
            and len(events) <= MAX_ACTIONS, f"Different PDH task, canvas or budget: {key}")
    if staged:
        previous, offset = [], 0
        steps = row["steps"]
        for i, step in enumerate(steps):
            expected = phase_prompt(task["prompt"], i, previous)
            require(digest(expected) == step["prompt_sha256"] and 0 <= step["output_tokens"] <= MAX_TOKENS,
                    f"Wrong feedback or token count: {key}")
            previous = events[offset:offset+step["actions"]]
            offset += len(previous)
            if step["terminal"] == "completed":
                actions = json.loads(outputs[i]["content"])["actions"]
                require(len(actions) == len(previous) == step["actions"], f"Wrong step boundary: {key}")
        require(offset == len(events) and len(steps) <= len(PHASES)
                and (row["terminal"] != "completed" or len(steps) == row["model_turns"])
                and sum(s["output_tokens"] for s in steps) == row["output_tokens"]
                and sum(s["input_tokens"] for s in steps) == row["input_tokens"], f"Bad phase totals: {key}")
    score = assess(task, initial, events, row["answer"], defaults=defaults, terminal=row["terminal"])
    require(score["checks"]["offline_no_device_receipt"] and score["checks"]["initial_canvas_matches"],
            f"Offline check failed: {key}")
    end = events[-1]["state"] if events else initial
    expected = {tuple(edge) for edge in task["goal"]["add_edges"]}
    present = edges(end)
    # Both phase outputs stop if this accumulator receives the scan pause.
    reference = {("ACCM", phase, "TRIG", 0) for phase in (0, 1)}
    scan = {("ACCM", 0, "LTRN", 1), ("ACCM", 0, "PDHS", 1), ("PDHS", 2, "ACCM", 3)}
    return {"seed": row["seed"], "passed": score["passed"] and row["elapsed_s"] <= TIMEOUT_S,
            "canvas_correct": score["canvas_correct"], "exact_nodes": score["checks"]["exact_nodes"],
            "matched": len(expected & present), "nodes": len(end["nodes"]), "links": len(present),
            "shared_accumulator": bool(reference & present) and scan <= present and "ACC2" not in end["nodes"],
            "turns": row["model_turns"], "actions": len(events), "tokens": row["output_tokens"],
            "elapsed": row["elapsed_s"], "truncated": any(o.get("finish") == "length" for o in outputs),
            "normal_stop": len(outputs) == row["model_turns"] and all(o.get("finish") == "stop" for o in outputs),
            "terminal": row["terminal"]}


def aggregate(rows):
    counts = Counter(str(r["matched"]) for r in rows)
    return {"attempted": len(rows), **{k: sum(r[k] for r in rows) for k in (
                "passed", "canvas_correct", "exact_nodes", "truncated", "normal_stop", "shared_accumulator")},
            "matched_median": median(r["matched"] for r in rows),
            "matched_distribution": dict(sorted(counts.items())),
            "total_calls": sum(r["turns"] for r in rows),
            "one_call": sum(r["turns"] == 1 for r in rows),
            "passed_one_call": sum(r["turns"] == 1 and r["passed"] for r in rows),
            "passed_after_truncation": sum(r["truncated"] and r["passed"] for r in rows),
            "passed_call_tokens": sorted({r["tokens"] for r in rows if r["passed"] and r["turns"] == 1}),
            "passed_call_actions": sorted({r["actions"] for r in rows if r["passed"] and r["turns"] == 1}),
            "max_actions": max(r["actions"] for r in rows),
            "median_tokens_per_trial": median(r["tokens"] for r in rows),
            "median_seconds": round(median(r["elapsed"] for r in rows), 2),
            "termination": dict(Counter(r["terminal"] for r in rows))}


def read_comparison(archive, staged=False):
    meta, rows = read_archive(archive)
    require(meta == protocol(staged), "PDH model, user instructions or budgets differ")
    expected = list(schedule(staged))
    require([(r["condition"], r["seed"]) for r in rows] == expected, "Incomplete or reordered PDH pairs")
    defaults = json.loads((RETEST/"manifest.json").read_text())["factory_defaults"]
    task = catalog()[1]["pdh_internal"]
    trials = {name: [] for name in meta["prompts"]}
    for (name, seed), row in zip(expected, rows, strict=True):
        label = "staged" if staged else name
        require(row["actor"] == "local_model_named" and row["trial_id"] == f"local_model_named/{label}-{seed}"
                and row["prompt_sha256"] == digest(meta["prompts"][name]), "Wrong PDH trial or instruction")
        trials[name].append(inspect_trial(row, task, defaults, staged))
    return trials


def audit_prompts(pairs=ARCHIVE, staged=STAGED):
    original, rows = read_archive(RETEST)
    task = catalog()[1]["pdh_internal"]
    with gzip.open(RETEST/SHORT, "rt", encoding="utf-8") as f:
        records = list(map(json.loads, f))
    records.extend(r for r in rows if r["task_id"] == task["id"] and r["actor"].startswith("local_model"))
    baseline = {}
    for actor in ("short_pdh", "local_model", "local_model_named"):
        group = [inspect_trial(r, task, original["factory_defaults"]) for r in records if r["actor"] == actor]
        baseline[actor] = aggregate(group)
    trials = read_comparison(pairs)
    stages = read_comparison(staged, True)["routing"]
    comparisons = {}
    for a, b in (("short", "routing"), ("routing", "independent"), ("short", "independent")):
        pairs_ab = Counter((x["passed"], y["passed"]) for x, y in zip(trials[a], trials[b], strict=True))
        comparisons[f"{a}_to_{b}"] = {"gained": pairs_ab[False, True], "lost": pairs_ab[True, False],
                                      "both_pass": pairs_ab[True, True], "both_fail": pairs_ab[False, False]}
    return {"original": baseline, "instruction": {name: aggregate(values) for name, values in trials.items()},
            "paired": comparisons, "staged": aggregate(stages), "staged_details": stages}


def prompt_table(report):
    result = []
    for name, label in LABELS.items():
        data = report["instruction"][name]
        n = data["attempted"]
        result.append((label, str(data["exact_nodes"]), f"{data['matched_median']:g}",
                       str(data["truncated"]), f"{data['passed']}/{n}（{100*data['passed']/n:g}%）"))
    return tuple(result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pairs", type=Path, default=ARCHIVE)
    cli.add_argument("--staged", type=Path, default=STAGED)
    options = cli.parse_args()
    print(json.dumps(audit_prompts(options.pairs, options.staged), ensure_ascii=False, indent=2))
