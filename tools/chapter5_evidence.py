#!/usr/bin/env python3
"""Audit the design-to-result ledger of Chapter 5, without claiming new measurements."""

import argparse
import ast
import csv
import hashlib
from itertools import permutations
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from python_test.agent_offline_eval.judge import MODEL_GROUPS
from python_test.agent_offline_eval.pdh_diagnostics import audit_prompts, prompt_table
from python_test.agent_offline_eval.retest import RETEST, SHORT, audit_retest, table_rows
from tools.thesis_tables import data_tables
from python_test import loop_sine

EVIDENCE = ROOT / "python_test"
REPORT = EVIDENCE / "reports/chapter5_evidence.json"
PINNED = "f2116d4d99a91e940784ed300508ca394c7a79ab"
AGENT_INTERFACES = "4b1c77a84d4e904642195ad7b66ef0aa493562f9"
LEGACY = "273b291c2c6ca2fb14f41b2c5c47f4dc7e29417c"
LATEST = "latest_revision/results/"
CHAPTER = ROOT / "毕业论文初稿/第五章_实验设计与验证.md"
DEFERRED = ROOT / "毕业论文初稿/双光梳实验_暂存.md"
INSTRUCTION_COUNTS = "experiments/agent_instruction_counts.json"
# Preserve the recorded labels. Display names do not identify deployment snapshots.
INSTRUCTION_LABELS = {
    "Qwen-1.5B": "Qwen（1.5B）",
    "Qwen-7B": "Qwen（7B）",
    "Qwen-27B": "Qwen（27B）",
    "deepseek-v4 pro": "DeepSeek-V4-Pro",
    "chatgpt-6.3Astra": "GPT-6.3 Astra",
    "claude-Fable5": "Claude Fable 5",
}
RERUN = RETEST.relative_to(EVIDENCE).as_posix()+"/"


def read(path):
    return json.loads((EVIDENCE / path).read_text())


def require(mark, condition, message):
    if not condition:
        raise ValueError(f"{mark}: {message}")


def parse_routes(source, name):
    function = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == name)
    routes = {}
    for stmt in function.body:
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            continue
        call = stmt.value
        if ast.unparse(call.func) == "router.set_routing":
            target, origin = map(ast.unparse, call.args)
            routes[target] = origin
    return routes


def parameter_readback(report_path, data_path):
    """Check multiword updates and the synchronous readback described in section 5.2."""
    report = read(report_path)
    data = EVIDENCE / data_path
    require("U1", report["passed"] and report["core"] == "parameter_ram_256" and
            hashlib.sha256(data.read_bytes()).hexdigest() == report["data_sha256"],
            "Parameter memory trace differs from the RTL report")
    with data.open(newline="") as stream:
        window = [r for r in csv.DictReader(stream) if 160 <= int(r["cycle"]) <= 304]
    writes = [(int(r["cycle"]), int(r["waddr_in"])) for r in window if r["wen_in"] == "1"]
    commits = [int(r["cycle"]) for r in window if r["wval_in"] == "1"]
    require("U1", writes == [(200, 0), (240, 1)] and commits == [300] and
            all(r["raddr_in"] == "0" and r["ren_in"] == r["rtl_rval_out"] == "1" for r in window),
            "Expected two writes, one commit and continuous reads of word zero")
    words = [int(r["wdata_in"]) for r in window if r["wen_in"] == "1"]
    def transitions(column):
        return [(int(r["cycle"]), int(r[column], 0)) for previous, r in zip(window, window[1:])
                if previous[column] != r[column]]

    updates = transitions("rtl_ram_data_out")
    reads = transitions("rtl_rdata_out")
    require("U1", updates == [(303, words[0] | (words[1] << 32))] and reads == [(304, words[0])],
            "Unexpected parameter update or readback timing")
    return {"write_cycles": [cycle for cycle, _ in writes], "commit_cycle": commits[0],
            "update_cycle": updates[0][0], "word_zero_readback_cycle": reads[0][0]}


def optical_checks():
    """Recalculate Tables 5.1 and 5.11 from recorded routes and raw model outputs."""
    routes, completion = read("reports/optical_routes.json"), read(RERUN+"optical_completion.json")
    old_inputs = read("reports/optical_completion.json")
    profile = read(RERUN+"manifest.json")["model_profiles"]["local_model"]
    require("A3", routes["commit"] == completion["commit"] == PINNED and
            not routes["hardware_tested"] and not completion["hardware_tested"] and not routes["model_inference"],
            "Unexpected replay provenance")
    require("S1", all(completion["model"][k] == profile[k] for k in
                      ("name", "weights_digest", "context", "temperature", "runtime", "think", "quantization"))
            and completion["max_tokens"] == 96 and completion["system"] == old_inputs["system"]
            and set(completion["tasks"]) == {"pdh", "sclo"},
            "Different model or decoding conditions")
    reference = ast.parse((EVIDENCE/"paper_audit/sources/env.py").read_text())
    counts, trials, devices = [], {}, []
    for key, sources, destinations in (("pdh", ["UCMP1", "FIR2"], [10, 37]),
                                        ("sclo", ["UCMP1", "UCMP2"], [17, 18])):
        case = routes["applications"][key]
        target = sorted(e[2:] for e in case["reference"])
        require("A3", {d: s for s, d, *_ in case["reference"]} == parse_routes(reference, "setup_"+key)
                and len(target) == len({d for s, d in target}) == 15, "Reference paths changed")
        slots = set(case["flat"]["slots"])
        devices.append(slots)
        for mode in ("flat", "composite"):
            saved = case[mode]
            expanded = sorted(n for group in saved["slots"].values() for n in group)
            calls, inner, border = saved["gateway_connections"], len(saved["internal"]), len(saved["border"])
            require("U1", expanded == sorted(slots) and saved["routes"] == target
                    and len(saved["edges"]) == calls + border == 15 - inner,
                    "Offline Qt routing differs from the reference")
            counts.append([len(saved["slots"]), inner, calls, border, len(target)])
        task = completion["tasks"][key]
        require("S1", all(task[k] == old_inputs["tasks"][key][k] for k in ("request", "candidates", "targets")),
                "Different candidate meanings or task wording")
        initial = [e for e in target if e[1] not in destinations]
        require("S1", task["initial_routes"] == initial and len(initial) == 13, "Wrong starting graph")
        outputs = dict(zip(sources, (15, 21)))
        conditions, seen, by_order = [0]*4, set(), 0
        repeated = swapped = invalid = 0
        for row in task["trials"]:
            order, indices = row["source_order"], row["target_order"]
            condition = 2*[sources, sources[::-1]].index(order)+[[0, 1], [1, 0]].index(indices)
            seen.add((condition, row["seed"]))
            choices = "，".join(n+" 为 "+task["candidates"][n] for n in order)
            prompt = (task["request"]+"\n候选信号源："+choices+"。\n待接输入按顺序为："
                      +"，".join(task["targets"][i] for i in indices)+"。")
            require("S1", row["prompt"] == prompt and row["output_tokens"] > 0, "Missing inference or wrong prompt")
            try:
                raw = json.loads(row["raw"])
            except ValueError:
                raw = None
            valid = (row["finish"] == "stop" and isinstance(raw, dict) and set(raw) == {"first", "second"}
                     and all(n in sources for n in raw.values()))
            answer = [raw["first"], raw["second"]] if valid else None
            added = sorted([outputs[n], destinations[j]] for n, j in zip(answer, indices)) if valid else []
            correct = sorted(initial + added) == target
            require("S1", answer == row["answer"] and
                    added == row["routes_added"] and row["matched"] == correct,
                    "Model response, requested links and score disagree")
            invalid += not valid
            repeated += valid and answer[0] == answer[1]
            swapped += valid and answer[0] != answer[1] and not correct
            conditions[condition] += correct
            by_order += answer == order
        require("S1", len(task["trials"]) == 12 and
                seen == {(i, s) for i in range(4) for s in (41, 42, 43)}, "Missing order or seed")
        trials[key] = {"correct_by_order": conditions, "correct": sum(conditions), "followed_list": by_order,
                       "swapped": swapped, "repeated": repeated, "invalid": invalid}
    shared = sorted(devices[0] & devices[1])
    require("A3", len(shared) == 7 and all(len(d) == 10 for d in devices), "Different slot overlap")
    require("U1", counts == [[10,0,11,4,15], [9,1,10,4,15], [10,0,12,3,15], [8,2,10,3,15]],
            "Canvas or routing counts differ from Table 5.1")
    return shared, counts, trials


def pdh_template_check(template_path, diagram_path, replay_path):
    """Check both allocation orders and the isolated stale-name control by signal role."""
    template, replay = read(template_path), read(replay_path)
    flat = read("reports/optical_routes.json")["applications"]["pdh"]["flat"]["edges"]
    diagram = (EVIDENCE / diagram_path).read_text().split("## FPGA 内部信号与控制")[-1]
    wiring = re.findall(r'^\s*(\w+)(?:\[[^\]]+\])? +(?:-->|-\.->)(?:\|[^|]+\|)? +(\w+)', diagram, re.M)
    boundary = {("border_out", 2): "probe", ("border_in", 1): "drive_out", ("border_in", 2): "mod_out"}
    pairs = [(boundary.get((a, i), a), boundary.get((b, j), b))
             for a, i, b, j in template["connections"] + template["board"]]
    require("S1", sorted(wiring) == sorted(pairs), "PDH diagram disagrees with the role-based route")
    frequencies = [6_000_000, 8_000_000, 10_000_000]
    initial = {"reference": 4_000_000, "scan": 1_000}
    require("S1", replay["source_commit"] == AGENT_INTERFACES and replay["reloaded_saved_route"]
            and replay["template_sha256"] == hashlib.sha256((EVIDENCE / template_path).read_bytes()).hexdigest()
            and template["sweep"] == {"target": "reference", "ratio": 1, "interval_s": 1,
                                      "initial_hz": initial, "frequencies_hz": frequencies}
            and replay["interval_s"] == 1 and len(replay["cases"]) == 2
            and replay["cases"][0]["edges"] == flat, "PDH template or baseline changed")
    for trace, reference, scan in zip(replay["cases"], ("ACCM", "ACC2"), ("ACC2", "ACCM"), strict=True):
        names = trace["roles"]
        edges = sorted([[names.get(a, a), i, names.get(b, b), j]
                        for a, i, b, j in template["connections"] + template["board"]])
        require("S1", names["reference"] == trace["target"] == reference and names["scan"] == scan
                and set(names) == set(template["nodes"]) and len(set(names.values())) == 10
                and trace["edges"] == edges and len(edges) == 15
                and [reference, 0, "TRIG", 0] in edges and ["PDHS", 2, scan, 3] in edges
                and trace["calls"]["connect_modules"] == 11 and trace["serial_attempts"] == 0
                and trace["initial_hz"] == initial
                and trace["steps"] == [{"requested_hz": f, "cached_hz": f, "effect": "local_staged",
                                        "reference_hz": f, "scan_hz": initial["scan"]}
                                      for f in frequencies], "PDH replay changed target, routing or cached frequency")
    control, swapped = replay["stale_name_control"], replay["cases"][1]
    require("S1", all(control[k] == swapped[k] for k in ("initial_hz", "roles", "edges", "calls", "serial_attempts"))
            and control["target"] == swapped["roles"]["scan"] == replay["cases"][0]["target"]
            and control["steps"] == [{"requested_hz": f, "cached_hz": f, "effect": "local_staged",
                                      "reference_hz": initial["reference"], "scan_hz": f}
                                     for f in frequencies], "PDH stale-name control no longer isolates target selection")
    return {"reference_instances": [c["target"] for c in replay["cases"]], "edges_per_case": 15,
            "initial_hz": initial, "stale_name_modified_role": "scan",
            "reference_cache_hz": frequencies, "wait_s": replay["interval_s"], "scope": replay["scope"]}


def instruction_comparison_check():
    """Check Tables 4.1–4.3 against author-supplied counts, without creating trial records."""
    data = read(INSTRUCTION_COUNTS)
    tasks, models = data["instructions"], data["models"]
    n = data["trials_per_condition"]
    require("S1", n == 20 and data["instruction_model"] == "Qwen-27B"
            and data["model_task"] == tasks[0]["task"] == "搭建 PDH 实验光路"
            and len(tasks) == len({t["task"] for t in tasks}) == 6
            and len(models) == len(INSTRUCTION_LABELS)
            and {m["model"] for m in models} == INSTRUCTION_LABELS.keys(),
            "Instruction comparison design mismatch")
    chapter = next(CHAPTER.parent.glob("第四章_*.md")).read_text()
    tables = {t.number: t for t in data_tables(chapter)}

    def row(label, counts):
        correct, incorrect = counts["correct"], counts["incorrect"]
        require("S1", all(type(c) is int and c >= 0 for c in (correct, incorrect))
                and correct + incorrect == n, f"Instruction counts inconsistent for {label}")
        return label, str(correct), str(incorrect), f"{100 * correct / n:g}"

    summary = {}
    for number, condition in (("4.1", "without_skill"), ("4.2", "with_skill")):
        rows = [row(t["task"], t[condition]) for t in tasks]
        correct = sum(t[condition]["correct"] for t in tasks)
        total = n * len(tasks)
        rows.append(("合计", str(correct), str(total - correct), f"{100 * correct / total:.2f}"))
        if condition == "with_skill":
            gains = [t[condition]["correct"] - t["without_skill"]["correct"] for t in tasks]
            deltas = [f"{100 * gain / n:g}" for gain in gains] + [f"{100 * sum(gains) / total:.2f}"]
            rows = [(*r, change) for r, change in zip(rows, deltas)]
        require("S1", number in tables and INSTRUCTION_LABELS[data["instruction_model"]] in tables[number].title
                and tables[number].rows[1:] == tuple(rows), f"Table {number} differs from instruction counts")
        summary[condition] = {"correct": correct, "incorrect": total - correct, "attempted": total}
    expected = tuple(row(INSTRUCTION_LABELS[m["model"]], m) for m in models)
    require("S1", "4.3" in tables and tables["4.3"].rows[1:] == expected,
            "Table 4.3 differs from PDH model counts")
    return {"model": data["instruction_model"], "per_condition": n, **summary,
            "manuscript_labels": INSTRUCTION_LABELS,
            "pdh_correct_by_model": {m["model"]: m["correct"] for m in models}}


def skill_selection_check():
    """Check the archived menu experiment and the port pairs in Fig. 4.2 separately."""
    plan_path = "experiments/pdh-design-cases.json"
    plan = read(plan_path)
    run = read("reports/agent_skill_selection.json")
    profile = read("experiments/agent_offline_v1/manifest.json")["model_profiles"]["local_model"]
    sources = [plan_path, "experiments/pdh-design/SKILL.md", "experiments/pdh-design/references/pdh-route.json"]
    require("S1", run["source_commit"] == AGENT_INTERFACES
            and run["sources"] == {p: hashlib.sha256((EVIDENCE / p).read_bytes()).hexdigest() for p in sources}
            and run["model"] == plan["model"] == profile["name"]
            and run["weights_digest"] == profile["weights_digest"], "Skill selection sources changed")
    options = ["pdh-design", "mix-filter", "view"]
    targets = [t["target"] for t in plan["tasks"]]
    require("S1", list(plan["options"]) == options and targets == [k for k in options for _ in range(2)]
            and [(row["task"], tuple(row["order"])) for row in run["trials"]] ==
            [(i, order) for i in range(len(targets)) for order in permutations(options)],
            "Skill selection requires all six permutations of each prompt")
    counts = [[0] * len(options) for _ in targets]
    for row in run["trials"]:
        letter = json.loads(row["raw"])["choice"]
        require("S1", letter in ("A", "B", "C") and row["order"]["ABC".index(letter)] == row["applied"],
                "Skill selection differs from the recorded model response")
        counts[row["task"]][options.index(row["applied"])] += 1
    chapter4 = next(CHAPTER.parent.glob("第四章_*.md")).read_text()
    require("S1", "> " + plan["tasks"][1]["prompt"] in chapter4,
            "Skill selection prompt differs from the example in Section 4.2.2")
    totals = {k: sum(c[i] for task, c in zip(targets, counts) if task == k) for i, k in enumerate(options)}
    require("S1", counts == [[6, 0, 0], [6, 0, 0], [0, 5, 1], [2, 4, 0], [2, 1, 3], [2, 2, 2]]
            and totals == dict(zip(options, [12, 9, 5])), "Skill selection counts disagree with archive")

    fig = read("reports/agent_gateway_layout.json")
    drawn = sorted([[e["source"][0], e["ports"][0], e["target"][0], e["ports"][1]] for e in fig["connections"]])
    flat = read("reports/optical_routes.json")["applications"]["pdh"]["flat"]
    edges = [e for e in flat["edges"] if not e[0].startswith("border") and not e[2].startswith("border")]
    # The later host numbers Boolean ports from 96 instead of 64.
    routes = [[v + 32 if v >= 64 else v for v in pair] for pair in flat["routes"] if pair not in flat["border"]]
    obs = run["observations_by_choice"]
    pdh, mix, view = (obs[k] for k in options)
    require("S1", fig["passed"] and fig["source_commit"] == run["source_commit"]
            and pdh["nodes"] == sorted(flat["slots"]) == sorted(fig["nodes"]) and pdh["created"] == 10
            and pdh["edges"] == edges == drawn and pdh["connected"] == len(edges) == 11
            and pdh["routes"] == routes and len(flat["border"]) == 4
            and mix["nodes"] == ["UCMP1"] and mix["routes"] == [[16, 11]] and mix["edges"] == []
            and mix["created"] == 1 and mix["connected"] == 0
            and view["nodes"] == view["edges"] == view["routes"] == []
            and view["created"] == view["connected"] == 0
            and all(item["serial_attempts"] == 0 for item in obs.values()), "Skill selection canvas mismatch")
    return {"model": run["model"], "trials": len(run["trials"]), "prompts": len(targets),
            "correct_by_target": totals, "internal_connections": len(edges),
            "excluded_board_connections": len(flat["border"]), "scope": run["scope"]}


def agent_trial_sections(chapter):
    """Keep the scripted, offline design and signal-selection trials separate within 5.5.1."""
    trials = chapter.partition("### 5.5.1 ")[2].partition("### 5.5.2 ")[0]
    parts = re.split(r"\n\n(?=[^\n]*(?:“搭建 PDH 实验光路”给出|预先搭建表 5\.1 ))", trials)
    require("S1", len(parts) == 3, "Missing trial boundaries in Section 5.5.1")
    return parts


def audit():
    entries = []

    def add(mark, design, verification, evidence, observations, limitation, *, deferred=False):
        row = {"id": mark, "design_sections": design,
               "verification_sections": [] if deferred else verification, "evidence": evidence,
               "observations": observations, "limitation": limitation}
        if deferred:
            row.update(status="deferred", deferred_to=DEFERRED.relative_to(ROOT).as_posix(),
                       archived_verification_sections=verification)
        entries.append(row)

    replay_path = LATEST+"rtl_replay.json"
    replay = read(replay_path)
    base = replay["baseline"]
    require("F1", replay["source_commit"] == PINNED and replay["passed"] and
            base["cases"] == base["passed"] == 82, "Pinned 82-scenario baseline no longer matches")
    add("F1", ["2.2", "2.5"], ["5.3.1"], [replay_path],
        {"scenarios": base["cases"], "output_samples": base["compared_port_samples"],
         "register_samples": base["compared_internal_samples"]}, "仅归档 RTL 的功能与定点实现。")

    iir_path, border_path = "reports/iir_fixed_point.json", "reports/boundary_validation.json"
    iir, border = read(iir_path), read(border_path)
    points, runs = iir["coefficient_points"], iir["runtime"]
    require("F2", iir["source_commit"] == PINNED and iir["passed"] and border["source_commit"] == LEGACY and
            border["checks"]["iir_1khz_exact_unit_root"] and not points["1000"]["zpk"]["eligible"] and
            not points["50000"]["archived"]["eligible"] and points["50000"]["zpk"]["eligible"] and
            runs["archived_50k"]["rtl_fundamental_lsb"] == 0 and
            runs["zpk_50k_high"]["rtl_fundamental_lsb"] > 0 and
            runs["zpk_50k_low"]["arithmetic_relative_rms"] > runs["zpk_50k_high"]["arithmetic_relative_rms"],
            "IIR coefficient guard or fixed-point contrast no longer reproduces")
    add("F2", ["2.5.2", "3.3.3"], ["5.3.1"], [iir_path, border_path],
        {"rtl_cases": len(runs), "rtl_output_samples": sum(r["rtl_samples"] for r in runs.values()),
         "relative_arithmetic_rms_50k_high": runs["zpk_50k_high"]["arithmetic_relative_rms"],
         "relative_arithmetic_rms_50k_low": runs["zpk_50k_low"]["arithmetic_relative_rms"]},
        "数学候选准入和有限字长波形须分别评价；不定义通用截止频率下限。")

    aba_path, propagation_path = (LATEST+"reports/"+n+".json" for n in ("runtime_aba", "runtime_propagation"))
    aba, propagation = read(aba_path), read(propagation_path)
    delays = [[e[k]["delay_ns"] for k in ("route_word", "pid_input", "pid", "monitor")]
              for e in propagation["events"]]
    require("R1", aba["source_commit"] == PINNED and aba["passed"] and propagation["passed"] and
            delays == [[12,24,40,48]]*2 and aba["A_return_max_error_lsb"] == 0,
            "Commit propagation or periodic P-only return no longer matches")
    add("R1", ["2.2", "2.3.1", "3.1"], ["5.3.2"], [aba_path, propagation_path],
        {"port_samples": aba["compared_port_samples"], "delay_ns": delays,
         "p_only_return_peak_lsb": aba["A_return_max_error_lsb"]}, "片内、持续运行支路；不含串口或转换链。")

    pi_path = "reports/runtime_pi.json"
    pi = read(pi_path)
    window = pi["return_to_a"]
    require("R2", pi["source_commit"] == PINNED and pi["passed"] and
            window["pid_input_peak_delta_lsb"] == 0 and
            all(window[k]["memory_only_mismatches"] == 0 for k in ("retain", "reset")) and
            window["reset"]["monitor_peak_delta_lsb"] > window["retain"]["monitor_peak_delta_lsb"] > 0,
            "PI-state memory contrast did not reproduce")
    add("R2", ["2.3.1", "2.5.3"], ["5.3.2"], [pi_path],
        {"port_samples": pi["comparison"]["port_samples"], "state_samples": pi["comparison"]["integral_samples"],
         "retain_peak_lsb": window["retain"]["monitor_peak_delta_lsb"],
         "reset_peak_lsb": window["reset"]["monitor_peak_delta_lsb"]}, "外部给定激励，不是无扰闭环试验。")

    pdh_path, commands_path = "reports/pdh_events.json", "reports/pdh_configuration.json"
    pdh, routes = read(pdh_path), read(commands_path)
    choice = {r["destination"]: r["source"] for r in routes["routes"]}
    require("A1", pdh["passed"] and routes["source_commit"] == LEGACY and routes["passed"] and
            choice["PDHFSM_IN_POWER"] == "FIR2_OUT" and choice["PID_IN"] == "FIR_OUT" and
            pdh["events"]["time_calibration_done"]["cycle"] < pdh["events"]["pid_takeover"]["cycle"] and
            border["checks"]["pdh_retained_old_threshold"], "PDH paths, timing, or restart controls failed")
    optical_loop_path = "reports/pdh_closed_loop.json"
    optical = read(optical_loop_path)
    scenarios = optical["cases"]
    replay = optical["rtl_replay"]
    nominal, opened, ram = (scenarios[n] for n in ("nominal", "open_loop", "ram_bias"))
    limited = scenarios["range_limit_after_capture"]
    startup = scenarios["range_limit"]
    bounds = optical["analysis"]["range_limit_comparison"]
    change_s = optical["case_settings"]["range_limit_after_capture"]["dac_limit_from_s"]
    step_s = optical["analysis"]["disturbance_step_time_s"]
    trace_path = "experiments/pdh_closed_loop/traces.csv.gz"
    require("A1", hashlib.sha256((EVIDENCE / trace_path).read_bytes()).hexdigest() ==
            optical["artifact_sha256"]["traces.csv.gz"] and
            nominal["first_enable_s"] == limited["first_enable_s"] != startup["first_enable_s"] and
            nominal["scan_code_at_enable"] == limited["scan_code_at_enable"] and
            nominal["first_qualified_s"] < change_s < step_s < bounds["first_clip_s"] and
            bounds["matched_pre_step_samples"] == round(step_s / optical["model_parameters"]["dt"]) and
            limited["tail_dac_clipped_fraction"] == 1 and limited["final_enable"] and
            bounds["pi_limit_only"]["dac_and_detuning_match"] == "range_limit_after_capture" and
            bounds["dac_limit_only"]["dac_and_detuning_match"] == "nominal" and
            bounds["dac_limit_only"]["step_to_qualified_s"] == nominal["step_to_qualified_s"] and
            bounds["tail_min_detuning_hz"] > optical["model_parameters"]["true_lock_hz"] and
            abs(bounds["tail_free_mean_hz"] + bounds["rail_shift_hz"] - limited["tail_mean_hz"]) < 1e-6 and
            all(abs(c["tail_centered_rms_hz"] - bounds["tail_free_centered_rms_hz"]) < 1e-6
                for c in (limited, startup, opened, scenarios["wrong_phase"])),
            "PDH comparison needs a common capture before clipping and a constant actuator shift in the tail")
    require("A1", optical["evidence_type"] == "numerical_plant_and_separate_rtl_replay" and
            not optical["physical_measurement"] and optical["passed"] and
            replay["source_commit"] == PINNED and replay["mismatch_samples"] == 0 and
            replay["first_below_to_release_cycles"] == optical["model_parameters"]["enter_cycles"]+1 and
            nominal["first_enable_s"] == opened["first_enable_s"] and nominal["qualified_at_end"] and
            not any(c["qualified_at_end"] for n, c in scenarios.items() if n != "nominal") and
            ram["final_enable"] and optical["linear"]["nominal"]["phase_margin_deg"] > 0 >
            optical["linear"]["long_delay"]["phase_margin_deg"],
            "PDH numerical and RTL evidence (not a physical measurement) no longer supports the stated contrast")
    add("A1", ["1.4.1", "2.3.2", "3.4"], ["5.4.1", "5.4.2"],
        [pdh_path, commands_path, border_path, optical_loop_path, trace_path],
        {"data_routes": routes["data_routes"], "control_routes": routes["control_routes"],
         "handoff_cycle": pdh["events"]["pid_takeover"]["cycle"],
         "restart_measurement_done": border["findings"]["pdh_retained"]["measurement_done_at_enable"],
         "model_cases": len(scenarios), "model_rms_closed_hz": nominal["tail_rms_hz"],
         "model_rms_open_hz": opened["tail_rms_hz"], "rtl_replayed_port_samples": replay["compared_port_samples"],
         "matched_pre_step_samples": bounds["matched_pre_step_samples"],
         "limited_min_detuning_hz": bounds["tail_min_detuning_hz"],
         "limited_mean_detuning_hz": limited["tail_mean_hz"],
         "limited_centered_rms_hz": limited["tail_centered_rms_hz"]},
        "表 5.7 采用捕获后收窄输出范围的仿真，全程限幅另作初态对照。RTL 回放只核验标称组的反馈交接。")

    scalo_path, study_path = "reports/scalo_calibration.json", "reports/scalo_study.json"
    scalo = read(scalo_path)
    bias = scalo["analytic_checks"]["calibration_bias"]
    f = border["findings"]
    require("A2", scalo["passed"] and bias["observed_code"] == bias["expected_code"] and
            scalo["analytic_checks"]["pid_handoff"]["passed"] and
            f["scalo_early"]["final_pid_reset"] == 0 and f["scalo_locking"]["final_pid_reset"] == 1,
            "SCALO bias, handoff or cancellation contrast failed")
    scalo_study = read(study_path)
    c = scalo_study["cases"]
    early, again = c["early_window"], c["retrigger"]
    pos = c["ideal_lo_pos"]["measured_residual_slopes"]
    neg = c["ideal_lo_neg"]["measured_residual_slopes"]
    require("A2", scalo_study["source_commit"] == PINNED and scalo_study["passed"] and
            len(c) == 12 and all(x["mismatches"] == 0 for x in c.values()) and
            (scalo_study["difference_window"], scalo_study["fixed_divisor"]) == (255, 256) and
            early["feedback_release_cycles"][0] < early["first_full_request_cycle"] and
            early["requests"][0]["bias_code"] == -89 and early["final_bias_code"] == -89 and
            pos == [2048, 8, 0, 0] and neg == [-2048, -8, -1, -1] and
            c["half_pos"]["input_sha256"] == c["half_neg"]["input_sha256"] and
            again["released_after_last_request_cycles"] == [79] and
            c["bias_wrap"]["requests"][1]["bias_wrapped"], "SCALO quantization or timing evidence differs")
    add("A2", ["1.4.2", "2.3.2"], ["5.5.1"],
        [scalo_path, border_path, study_path],
        {"bias_correction_code": bias["observed_code"],
         "bias_to_release_cycles": f["scalo_early"]["bias_to_release_cycles"],
         "supplement_cases": len(c), "supplement_port_samples": sum(x["compared_port_samples"] for x in c.values()),
         "supplement_internal_samples": sum(x["compared_internal_samples"] for x in c.values()),
         "digital_residue_slopes": {"positive": pos, "negative": neg},
         "early_gate_cycle": early["feedback_release_cycles"][0],
         "full_window_command_cycle": early["first_full_request_cycle"]},
        "指定数字相位与单位增益本振，固定等待不表示 PID 或光学闭环收敛。", deferred=True)

    env = "paper_audit/sources/env.py"
    source = ast.parse((EVIDENCE / env).read_text())
    p, s = (parse_routes(source, n) for n in ("setup_pdh", "setup_sclo"))
    shared = sorted(k for k in p.keys() & s.keys() if p[k] == s[k])
    slots, canvas_counts, completions = optical_checks()
    route_files = ["reports/optical_routes.json", "optical_routes.py", "paper_audit/sources/port_numbers.py"]
    require("A3", {"PID_IN", "FIR_IN"} == set(shared) and
            p["FIR2_IN"] == "INPUT_C" and s["FIR2_IN"] == "MIXER2_OUT" and
            p["PID_RESET"] != s["PID_RESET"], "Archived source does not show the stated reuse")
    add("A3", ["2.1", "2.3.1"], ["5.2"], [env, pdh_path, scalo_path, *route_files],
        {"shared_instances": slots, "same_source_destinations": shared, "fir2_sources": [p["FIR2_IN"], s["FIR2_IN"]]},
        "仅核对两套参考配置的实例和连线，双光梳实验结果另行暂存。")

    # Slots are physical module instances, links are ordered pairs of ports.
    names = ["setup_pll", "setup_duallock", "setup_pdh", "setup_sclo", "setup_sclodpllpid"]
    labels = ["相位反馈", "双路解调反馈", "激光稳频", "本振校准", "两级本振校准"]
    modules, links, stats = [], [], []
    for name in names:
        routes = parse_routes(source, name)
        instances = {port.replace("LN_TRANSFORMER", "MATRIX").split("_")[0]
                     for port in (*routes, *routes.values()) if not port.startswith(("INPUT_", "OUTPUT_"))}
        modules.append(instances)
        links.append(set(routes.items()))
        stats.append([len(instances), len(routes), sum(k.endswith(("_PAUSE", "_RESET")) for k in routes),
                      sum(k.startswith("FIR") and v.startswith("MIXER") for k, v in routes.items()),
                      sum(x.startswith("PID") for x in instances)])
    common = sorted(set.intersection(*modules))
    joint = sorted([src, dst] for dst, src in set.intersection(*links))
    unique = [len(set.union(*modules)), len(set.union(*links))]
    require("A4", len(common) == 7 and joint == [["MIXER_OUT", "FIR_IN"]] and unique == [24, 58],
            "Five-configuration intersection or union differs from Section 5.6")
    add("A4", ["1.3", "2.1", "3.2"], ["5.6"], [env],
        {"configurations": dict(zip(names, stats)), "common_instances": common, "common_links": joint,
         "unique_instances": unique[0], "unique_links": unique[1]},
        "按工程配置中实际接线统计，共用实例不要求参数相同。")

    from lab_readout import readout
    lab = "lab_observations.json"
    data = read(lab)
    comparison = readout()
    require("L1", comparison["estimated_dBc_per_Hz"] == {"free": -11, "Moku": -40, "FPGA": -49},
            "Recheck plot calibration")
    add("L1", ["1.4.1", "3.4"], ["5.4.3"], [lab, "../tools/lab_readout.py"],
        {"setup": data["transmission_setup"], "plot": comparison, "images": data["images"]},
        "透射端调试与相噪谱采集条件分列。谱差按同一频偏逐列计算，范围与像素灵敏度均不代表测量不确定度。")
    beat = data["single_beat"]
    pi = beat["PI_corner_kHz"]
    add("L2", ["1.4.2", "2.5.3"], ["5.5.2"], [lab],
        {"setup": beat, "nominal_divided_MHz": beat["IF_MHz_approx"]/beat["division"],
         "integral_increase_percent": round(100*(pi["lost"]/pi["lock"]-1), 2)},
        "单个泵浦梳齿拍频的稳定观测。转折频率与闭环带宽分开。", deferred=True)

    software_path = LATEST+"software_suite.json"
    software = read(software_path)
    suite = software["harness_real_runtime"]
    require("S1", software["source_commit"] == PINNED and suite["passed"] == suite["tests"] == 19 and
            software["total"] == sum(software[k] for k in ("passed", "failures", "skipped", "errors")),
            "Controlled-runtime integration evidence/counts failed")
    # The front-end tests are part of the suite. Qt may print a diagnostic
    # between unittest's test name and the final status on a separate line.
    log_path = LATEST+"software_suite.log"
    log = (EVIDENCE/log_path).read_text()
    groups_ui = {"test_general_state_machine_ui": 9, "test_pid_param_canvas": 13,
                 "test_pdh_workspace_integration": 33, "test_scope_pdh_snapshot": 9}
    for module, expected in groups_ui.items():
        cases = re.findall(rf"^test_\w+ \(({module}\.[^)]+)\) \.\.\. (.*?)(?=^test_\w+ \(|^--|\Z)",
                           log, re.M | re.S)
        require("U1", len({name for name, _ in cases}) == len(cases) == expected and
                all(result.strip().splitlines()[-1] == "ok" for _, result in cases),
                f"Changed front-end test counts or outcome for {module}")
    ram_report = LATEST+"reports/parameter_ram256_atomic.json"
    ram_trace = LATEST+"data/parameter_ram256_atomic.csv"
    reuse_path = "reports/frontend_reuse.json"
    reuse = read(reuse_path)
    edit = reuse["pid_example"]
    require("U1", reuse["commit"] == PINNED and reuse["hardware_tested"] is False and
            reuse["third_call_rejected"] == "PID控制器" and
            edit["trace"] == [["read", "PIDC", 0, 65536], ["write", "PIDC", 1, 215889],
                              ["read", "PIDC", 0, 65536], ["read", "PIDC", 1, 215889]] and
            round(edit["readback_hz"], 5) == 1000.00184, "Unexpected offline PID replay")
    add("U1", ["2.2", "3.2", "3.3", "3.4"], ["5.2"],
        [*route_files, ram_report, ram_trace, software_path, log_path, reuse_path, "frontend_reuse.py",
         "latest_revision/sources/python control/module_general_state_machine.py",
         "latest_revision/sources/python control/qt_ui_mainwindow.py",
         "latest_revision/sources/python control/qt_oscilloscope_workbench.py"],
        {"optical_canvas_table": canvas_counts, "baseline_parameter_ram": parameter_readback(ram_report, ram_trace),
         "separate_offline_replay": {"pid_readback_hz": edit["readback_hz"],
                                     "third_call_rejected": reuse["third_call_rejected"]},
         "passed_by_module": groups_ui, "included_in_suite": sum(groups_ui.values())},
        "片内时序取自已有 RTL 基准集。复合模块的离线复现单独记录，未计入软件全集。Qt 控件使用模拟设备接口，未测量前端至板卡的总延迟。")
    offline, short = audit_retest()
    pdh_prompts = audit_prompts()
    profile = offline["local_model_metadata"]["local_model"]
    model_manifest = RERUN + "ollama-manifest.json"
    text = CHAPTER.read_text()
    tooling, configuration, selection = agent_trial_sections(text)
    require("S1", hashlib.sha256((EVIDENCE / model_manifest).read_bytes()).hexdigest() == profile["weights_digest"]
            and f'[{profile["name"]}](https://ollama.com/library/{profile["name"]})' in text
            and all(term in configuration for term in ("Qwen3.8-27B", profile["runtime"], profile["quantization"])),
            "Section 5.5.1 or the Ollama manifest differs from the recorded local model")
    groups = offline["summary"]
    require("S1", offline["source_commit"] == PINNED and offline["task_count"] == 12 and
            groups["reference"]["passed"] == 12 and groups["negative_control"]["passed"] == 0 and
            all(groups[group]["attempted"] == 36 for group in MODEL_GROUPS) and
            not any(offline[key] for key in ("hardware_tested", "paired_gui_tested", "production_agent_runtime_tested")),
            "Offline Agent evidence uses different task coverage or scope")
    archive = RERUN
    reuse_trace = "reports/agent_reuse.json"
    edit = read(reuse_trace)
    require("S1", "> " + edit["instruction"] in tooling and
            edit["commit"] == PINNED and edit["runtime"] == "Native" and
            edit["model_inference"] is False and edit["hardware_tested"] is False and
            len(edit["preserved_edges"]) == 5 and len(edit["new_edges"]) == 3 and
            edit["reference_hz"] == [10_000_000, 6_000_000] and
            [round(value, 3) for value in edit["pi_hz"]] == [303.564, 1000] and
            edit["staged_routes"] == [[5, 20], [21, 24], [22, 19], [24, 21], [27, 15], [38, 23]] and
            edit["output_b_via_qt"] == [18, 57], "Scripted branch reuse differs from Section 5.5.1")
    interface_path = "reports/agent_interfaces.json"
    interfaces = read(interface_path)
    groups_checked = interfaces["groups"]
    require("S1", interfaces["source_commit"] == AGENT_INTERFACES and
            not interfaces["hardware_tested"] and not interfaces["model_inference"],
            "The separate interface checks must not include hardware or model inference")
    for group, passed, skipped in (("tools", 44, 1), ("harness", 19, 0), ("mcp", 33, 0)):
        recorded = groups_checked[group]
        require("S2" if group == "mcp" else "S1",
                recorded["total"] == passed + skipped and len(recorded["skipped"]) == skipped and
                len(set(recorded["passed"])) == len(recorded["passed"]) == passed and
                set(recorded["passed"]).isdisjoint(recorded["skipped"]),
                f"Separate {group} interface checks differ from the recorded run")
    template_path = "experiments/pdh-design/references/pdh-route.json"
    diagram_path = "experiments/pdh-design/references/pdh-layout.md"
    pdh_trace = "reports/pdh_replay.json"
    add("S1", ["3.2", "4.1", "4.2.1", "4.2.2", "4.2.3", "4.3"], ["5.5.1"],
        [software_path, "agent_offline_eval/tasks.json", archive+"manifest.json", model_manifest,
         archive+"trials.jsonl.gz", archive+SHORT, "agent_reuse.py", "frontend_reuse.py",
         archive+"prompt_pairs/manifest.json", archive+"prompt_pairs/trials.jsonl.gz",
         archive+"staged/manifest.json", archive+"staged/trials.jsonl.gz",
         "agent_offline_eval/pdh_prompt.py", "agent_offline_eval/pdh_diagnostics.py",
         "agent_offline_eval/run.py", "agent_offline_eval/judge.py", "agent_offline_eval/retest.py",
         "experiments/agent_offline_v1/manifest.json", archive+"optical_completion.json",
         "agent_offline_eval/host.py", reuse_trace, *route_files, "agent_offline_eval/local.py",
         "optical_completion.py", "reports/optical_completion.json", interface_path,
         "experiments/pdh-design/SKILL.md", template_path, diagram_path, "pdh_replay.py", pdh_trace,
         "experiments/pdh-design-cases.json", "agent_skill_selection.py", "reports/agent_skill_selection.json",
         "reports/agent_gateway_layout.json", INSTRUCTION_COUNTS],
        {"two_input_selection": completions, "integration_passed": suite["passed"], "upstream_total": software["total"],
         "instruction_comparison": instruction_comparison_check(),
         "skill_selection": skill_selection_check(),
         "scripted_pdh_replay": pdh_template_check(template_path, diagram_path, pdh_trace),
         "separate_interface_checks": {"commit": AGENT_INTERFACES,
                                       "tool_checks_passed": len(groups_checked["tools"]["passed"]),
                                       "tool_checks_skipped": len(groups_checked["tools"]["skipped"]),
                                       "harness_passed": len(groups_checked["harness"]["passed"])},
         "upstream_failures": software["failures"], "offline_tasks": offline["task_count"],
         "separate_native_replay": {k: edit[k] for k in ("model_inference", "hardware_tested", "new_edges",
                                                          "reference_hz", "pi_hz", "output_b_via_qt")},
         "offline_reference_passed": groups["reference"]["passed"],
         "model_profile": profile,
         "short_instruction": {k: v for k, v in short.items() if k != "trials"},
         "pdh_prompt_comparison": pdh_prompts,
         "offline_negative_controls_rejected": groups["negative_control"]["attempted"],
         "offline_model_trials": {group: {key: groups[group][key] for key in ("passed", "attempted")}
                                  for group in MODEL_GROUPS}},
        "第 4.3 节按原始汇总分组，公开名称仅用于规范标注，具体部署版本未记录。"
        "第 5.5 节的 Qwen3.8-27B 由 Ollama 清单和运行参数确认，分开统计 20 轮 PDH 简短指令、72 轮配置和 24 轮接线。"
        "另行对照三种指令各 20 轮和分步搭建 3 轮。预定操作与注入反例单列。")

    mcp_path = LATEST+"mcp_stdio.json"
    mcp = read(mcp_path)
    require("S2", mcp["source_commit"] == PINNED and len(mcp["tools"]) == 5 and
            all(t["read_only"] for t in mcp["tools"]) and len(mcp["calls"]) == 8 and
            all(c["matched_expectation"] for c in mcp["calls"]), "Read-only MCP inventory/outcomes failed")
    policy_cases = {"tests.test_mcp_live_server.LiveTransportTests." + case for case in (
        "test_read_only_host_exposes_catalog_and_live_tools", "test_write_enabled_host_applies_canvas_writes")}
    require("S2", policy_cases.issubset(groups_checked["mcp"]["passed"]),
            "Live MCP needs both the default refusal and the opt-in write check")
    add("S2", ["4.2.3"], ["5.5.1"], [mcp_path, interface_path],
        {"tools": len(mcp["tools"]), "requests": len(mcp["calls"]),
         "separate_mcp_checks": {"commit": AGENT_INTERFACES, "passed": len(groups_checked["mcp"]["passed"]),
                                 "live_write_policy_cases": sorted(policy_cases)}},
        "独立服务采用 stdio。实时 MCP 权限对照使用本机 HTTP 和模拟画布接口，未核验设备写入或光学效果。")

    # Archived Vivado runs and supplementary GHDL sample checks have different scope.
    sine = loop_sine.audit()
    core, wrapper = sine["core"], sine["wrapper"]
    chapter4 = next(CHAPTER.parent.glob("第四章_*.md")).read_text()
    results = chapter4.partition("## 4.3 ")[2].partition("## 4.4 ")[0]
    section = text.partition("### 5.5.2 ")[2].partition("## 5.6 ")[0]
    vivado = (loop_sine.CASE / "original/vivado_excerpt.txt").read_text()
    stages = ('invalid command name "xvhdl"', "XSIM 43-4316", "compile DUT", "compile TB",
              "elaborate", "simulate", "done")
    require("S3", all(stage in vivado for stage in stages) and
            [vivado.index(stage) for stage in stages] == sorted(vivado.index(stage) for stage in stages),
            "Missing or reordered Vivado diagnostics")
    original = (loop_sine.CASE / "original/report_excerpt.txt").read_text()
    require("S3", all(item in original for item in ("tb_dds_sine", "xsim sim_snapshot",
            f'| 样本总数 | {core["valid"]} |', f'| 峰峰值 | {core["original_peak_to_peak_codes"]} |')),
            "Original run and replay summary disagree")
    mismatches = f'{core["offset_samples"]} 个样本中有 {core["original_offset_mismatches"]} 个'
    require("S3", all(term in results for term in (
            "Vivado 2023.2", f'{core["valid"]} 个有效样本', f'{core["original_peak_to_peak_codes"]:,} 码',
            "GHDL", mismatches, f'修正后的 {core["valid"]} 个样本',
            f'{wrapper["sample_pairs"]} 对样本', "第 5.5.2 节")),
            "Sine experiment differs from Section 4.3")
    first, last = core["offset_window_inclusive"]
    require("S3", all(term in section for term in ("第 4.3 节", "GHDL", "图 5.10",
            f'{core["frequency_hz"]/1000:g} kHz', f"{first} 至 {last}",
            mismatches,
            f'修正后的 {core["valid"]} 个有效样本均与式（5.9）一致',
            f'全部 {wrapper["sample_pairs"]} 对输出', 'RTL 仿真')),
            "Sine experiment differs from Section 5.5.2")
    artifacts = [*loop_sine.INPUTS, loop_sine.CORE_DATA, loop_sine.PAIR_DATA,
                 loop_sine.REPORT, Path(loop_sine.__file__)]
    add("S3", ["2.2", "4.2.4"], ["4.3", "5.5.2"],
        [p.relative_to(EVIDENCE).as_posix() for p in artifacts], sine,
        "第 4.3 节报告智能体修正两处 Vivado 调用故障但漏检相位错误的结果。"
        "第 5.5.2 节的逐拍校验、RTL 修正和双实例封装由作者完成。"
        "一项设计任务不用于估计自主开发成功率或跨任务改进幅度。")

    # Section 5.1 should follow the actual experimental sequence.
    plan = text.partition("## 5.1 ")[2].partition("## 5.2 ")[0]
    listed = re.findall(r"第 ([\d.]+) 节", plan)
    targets = {".".join(v.split(".")[:2])
               for row in entries for v in row["verification_sections"] if v.startswith("5.")}
    require("chapter5", listed == sorted(targets), "Section 5.1 does not match experimental order")
    comparison_text = text.partition("## 5.6 ")[2].partition("## 5.7 ")[0]
    table = comparison_text.partition("\n表 5.12 ")[2].split("\n\n")[1].splitlines()[2:]
    require("A4", [[c.strip() for c in row.split("|")[1:-1]] for row in table] ==
            [[name, *map(str, row)] for name, row in zip(labels, stats)], "Table 5.12 mismatch")
    lock = text.partition("### 5.4.3 ")[2].partition("## 5.5 ")[0]
    require("L1", all(term in lock for term in ("透射", "−11、−49 和 −40", "38 dB", "14–16 Hz",
            "200 mA", "1.5 V", "100 μW", "图 5.8", "图 5.9")), "Missing measured transmission data")
    low, high = comparison["paired_range_dB"]
    left, right = comparison["median_below_and_above_15_Hz_dB"]
    require("L1", all(term in lock for term in (
        f"{comparison['plot_columns']} 个像素列", f"{low}–{high} dB", f"{comparison['paired_median_dB']} dB",
        f"{left} dB 和 {right} dB", f"{comparison['dB_per_vertical_pixel']} dB",
        f"{comparison['opposite_one_pixel_shifts_dB']} dB")), "Figure 5.9 readout differs from Section 5.4.3")
    # The two archived section numbers are now reused by the active agent trials.
    # Neither the recovery notes nor the new sections can stand in for the original results.
    archive, end, _ = DEFERRED.read_text().partition("\n## 已从正文分离的关联论述（恢复清单）")
    original = archive.partition("\n## 5.5 双光梳本振校准与单自由度锁定\n")[2]
    calibration, lock_title, comb = original.partition("\n### 5.5.2 双光梳泵浦梳齿拍频的锁定\n")
    require("A2", end and lock_title and "### 5.5.1 正交解调频偏估计与校准残差验证" in calibration
            and all(term in calibration for term in (
                r"S[n]=S[n-1]+d[n]-d[n-255]", r"\hat d[n]=\left\lfloor\frac{S[n]}{256}\right\rfloor",
                r"r=m+\hat d=\left\lfloor\frac{m}{256}\right\rfloor",
                r"\qquad\text{(5.9)}", r"\qquad\text{(5.10)}", "图 5.10 SCALO",
                "scalo_accuracy_convergence.png", "0 和 −1 码/拍", "29,228", "43,842")),
            "Deferred SCALO equations, samples or residuals differ from original Section 5.5.1")
    require("L2", all(term in comb for term in ("图 5.11", "lab_feedback.png",
            "单自由度", "3.7 GHz", "70 MHz", "8.75 MHz",
            "15 kHz", "18 kHz", "20%", "失锁")), "Missing single-beat comparison")
    tables = {t.number: t for t in data_tables(text)}
    require("A1", tables["5.7"].rows[-1] == (
            f"总输出限幅（{change_s*1000:g} ms 起）", f'{limited["tail_mean_hz"]/1000:+.3f}',
            f'{limited["tail_rms_hz"]/1000:.3f}', f'{limited["tail_centered_rms_hz"]/1000:.3f}'),
            "Table 5.7 must use the post-capture DAC limit experiment")
    require("5.1", [list(r[2:]) for r in tables["5.1"].rows[1:]] ==
            [[*map(str, row[:4]), "15/15"] for row in canvas_counts], "Optical routing counts differ")
    require("S1", [t.number for t in data_tables(configuration)] == ["5.8", "5.9", "5.10"]
            and [t.number for t in data_tables(selection)] == ["5.11"],
            "Configuration or signal selection tables misplaced in Section 5.5.1")
    for n, expected in table_rows(offline, short).items():
        require("S1", tables[n].rows[1:] == expected, f"Table {n} differs from configuration traces")
    pdh, sclo = completions["pdh"], completions["sclo"]
    orders = (("原序", "原序"), ("原序", "逆序"), ("逆序", "原序"), ("逆序", "逆序"))
    expected = [(*order, f"{a}/3", f"{b}/3") for order, a, b in zip(
                orders, pdh["correct_by_order"], sclo["correct_by_order"], strict=True)]
    expected.append(("合计", "四种组合", f"{pdh['correct']}/12", f"{sclo['correct']}/12"))
    require("S1", tables["5.10"].rows[1:] == prompt_table(pdh_prompts),
            "Table 5.10 differs from paired PDH instructions")
    require("S1", tables["5.11"].rows[1:] == tuple(expected), "Table 5.11 differs from recorded connections")
    headings = set(re.findall(r"^#{2,3} (5\.\d+(?:\.\d+)?) ", text, re.M))
    documents = tuple(CHAPTER.parent.glob("第*章*.md"))
    all_sections = set(re.findall(r"^#{2,3} (\d+\.\d+(?:\.\d+)?) ",
                                  "\n".join(p.read_text() for p in documents), re.M))
    result_sections = headings | {s for s in all_sections if s.startswith("4.")}
    archived_sections = set(re.findall(r"^### (5\.5\.\d+) ", original, re.M))
    for row in entries:
        if row.get("status") == "deferred":
            verified = row["archived_verification_sections"]
            available = archived_sections
        else:
            verified = row["verification_sections"]
            available = result_sections
        require(row["id"], verified and set(verified) <= available and
                set(row["design_sections"]) <= all_sections, "Broken design/verification section link")

    missing = [("实现时序及资源", ["5.6"]), ("板级", ["5.6"]),
               ("独立频率稳定度", ["5.6"]), ("人机任务对照", ["5.5.1"]),
               ("新模块的板级验证与跨任务改进", ["5.5.2"])]
    for name, sections in missing:
        require("chapter5", set(sections) <= headings, f"Missing protocol sections: {name}")
    artifacts = sorted({path for row in entries for path in row["evidence"]})
    return {"passed": True, "chains": entries,
            "evidence_sha256": {path: hashlib.sha256((EVIDENCE/path).read_bytes()).hexdigest()
                                for path in artifacts},
            "unmeasured": [{"domain": domain, "protocol_sections": sections, "status": "not_measured_here"}
                           for domain, sections in missing]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the ledger without writing")
    args = parser.parse_args()
    result = audit()
    if args.check:
        require("chapter5", json.loads(REPORT.read_text()) == result, "Saved ledger is stale")
    else:
        REPORT.write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n")
    total = len(result["chains"])
    deferred = sum(row.get("status") == "deferred" for row in result["chains"])
    print(f"Chapter 5 has {total} evidence chains ({total - deferred} active, {deferred} deferred). "
          f"{len(result['unmeasured'])} evaluation domains remain unmeasured.")


if __name__ == "__main__":
    main()
