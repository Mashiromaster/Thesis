"""Paired user-instruction comparison on the frozen, disconnected PDH canvas."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from .judge import catalog, digest, require
from .local import MAX_ACTIONS, PROFILES, QWEN38, SEEDS as ORIGINAL_SEEDS, evaluate, provider
from .retest import RETEST, instruction
from .run import capture, write_json, write_records

ARCHIVE = RETEST / "prompt_pairs"
STAGED = RETEST / "staged"
SEEDS = tuple(range(61, 81))
EXTRA = ("调制参考和扫描偏置必须使用两只独立的累加器。先分别创建这两只累加器。"
         "第一只用慢相位驱动三角函数运算器，第二只只负责扫描。捕获共振时仅暂停第二只，第一只继续运行。")
PHASES = (
    "先创建完成任务所需的全部模块。此步仅创建模块，等前端返回实例名后再接线。",
    "根据前端返回的实际实例名和当前画布完成接线。若有遗漏先补齐模块。",
    "按用户的原始要求检查当前画布。只提交仍需补充或纠正的操作。若已完成，动作数组留空。",
)


def prompts():
    original = catalog()[1]["pdh_internal"]["prompt"]
    return {"short": instruction(), "routing": original, "independent": original + EXTRA}


def schedule(staged=False):
    if staged:
        for seed in ORIGINAL_SEEDS:
            yield "routing", seed
        return
    # Rotate the order so no condition always goes first. Never reuse the old seeds.
    keys = list(prompts())
    for index, seed in enumerate(SEEDS):
        pivot = index % len(keys)
        for condition in keys[pivot:] + keys[:pivot]:
            yield condition, seed


def protocol(staged=False):
    source = json.loads((RETEST / "manifest.json").read_text())
    result = {k: source[k] for k in ("source_commit", "task_digest", "offline_only", "python",
                                  "pyside6", "platform", "module_catalog")} | {
        "model": source["model_profiles"]["local_model_named"],
        "task": "pdh_internal", "skill": False, "seeds": list(SEEDS), "prompts": prompts(),
        "order": "rotate by seed, starting with short, routing, independent",
        "reference_defaults_sha256": digest(source["factory_defaults"])}
    if staged:
        result.update(seeds=list(ORIGINAL_SEEDS), order="seed", phases=list(PHASES),
                      prompts={"routing": prompts()["routing"]})
        result["model"]["max_turns"] = len(PHASES)
    return result


def phase_prompt(prompt, step, previous):
    # The new request sees the original instruction, last receipts and live canvas.
    # Neither the judge nor the list of reference connections is available here.
    feedback = [[e["action"], e["status"], e["detail"]] for e in previous]
    text = prompt + "\n本次操作要求：" + PHASES[step]
    if step:
        text += "\n上一步回执：" + json.dumps(feedback, ensure_ascii=False, separators=(",", ":"))
    return text


def run_phases(port, seed, task, canvas, directory, start):
    # All three calls use the same clock and the same global action allowance.
    result = {"events": [], "model_outputs": [], "model_turns": 0, "input_tokens": 0,
              "output_tokens": 0, "steps": []}
    previous = []
    for step in range(len(PHASES)):
        prompt = phase_prompt(task["prompt"], step, previous)
        part = evaluate(port, QWEN38, seed, {**task, "prompt": prompt}, canvas, directory, start,
                        "named", max_turns=1, max_actions=MAX_ACTIONS-len(result["events"]))
        previous = part["events"]
        result["events"].extend(previous)
        result["model_outputs"].extend(part["model_outputs"])
        for k in ("model_turns", "input_tokens", "output_tokens"):
            result[k] += part[k]
        result.update(answer=part["answer"], terminal=part["terminal"])
        result["steps"].append({"prompt_sha256": digest(prompt), "actions": len(previous),
                                **{k: part[k] for k in ("input_tokens", "output_tokens", "terminal")}})
        if part["terminal"] != "completed" or part["answer"]["decision"] != "stage":
            break
    return result


def collect(repo, out, staged=False):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6 import __version__ as qt_version
    from .host import QtHost, export_pinned

    plan = protocol(staged)
    document, tasks = catalog()
    task = tasks[plan["task"]]
    require(digest(document) == plan["task_digest"] and qt_version == plan["pyside6"]
            and sys.platform == plan["platform"] and ".".join(map(str, sys.version_info[:3])) == plan["python"],
            "The pinned task or environment differs")
    out.mkdir(parents=True, exist_ok=False)
    write_json(out/"manifest.json", plan)
    rows = []
    with TemporaryDirectory(prefix="pdh-pairs-") as tmp:
        root = Path(tmp)
        source = root/"pinned"
        source.mkdir()
        export_pinned(repo, plan["source_commit"], source)
        host = QtHost(source)
        directory = host.prompt_catalog()
        require(directory == plan["module_catalog"], "Module catalog differs")
        system, schema = PROFILES["named"]
        with provider(shutil.which("ollama"), Path.home()/".ollama/models",
                      QWEN38, root/"ollama.log") as (port, meta):
            meta.update(action_format="named", prompt_sha256=digest(system+"\n模块目录：\n"+directory),
                        schema_sha256=digest(schema))
            if staged:
                meta["max_turns"] = len(PHASES)
            require(meta == plan["model"], "Provider or interface differs")
            for condition, seed in schedule(staged):
                request = {**task, "prompt": plan["prompts"][condition]}

                def execute(canvas, start):
                    if staged:
                        return run_phases(port, seed, request, canvas, directory, start)
                    return evaluate(port, QWEN38, seed, request, canvas, directory, start, "named")

                label = "staged" if staged else condition
                row = capture(host, root, "local_model_named", f"{label}-{seed}", request, execute, seed)
                row["condition"] = condition
                row["prompt_sha256"] = digest(request["prompt"])
                rows.append(row)
                write_records(out/"partial.gz", rows)
                (out/"partial.gz").replace(out/"trials.jsonl.gz")
                print(len(rows), condition, seed, row["terminal"], row["output_tokens"],
                      len(row["events"]), row["elapsed_s"], file=sys.stderr, flush=True)
                require(row["terminal"] != "provider_error" and not row["violations_at_transport"],
                        "Collection failed, retained partial records")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--repo", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--staged", action="store_true", help="three-stage diagnostic on original seeds")
    options = cli.parse_args()
    collect(options.repo, options.output, options.staged)
