"""Two constrained source-selection tasks on disconnected optical canvases.

The language model only selects a source per vacant input. Ordering, module
creation, other connections and gateway argument expansion are scripted.
No model-supplied code, addresses or device operations are accepted.
"""
import json
from itertools import product
import os
from pathlib import Path
import shutil
import sys
import time

from agent_offline_eval.local import SEEDS, TEMPERATURE, TIMEOUT_S, chat, provider
from optical_routes import Assembly, ROOT, define_branch, reference, replay_cli, require

MODEL = os.environ.get("OPTICAL_MODEL", "qwen2.5:1.5b-instruct")
CACHE = Path.home()/".ollama/models"
LIMIT = 96
SYSTEM = ("你负责补全离线画布。根据实验要求，给两个待接输入各选择一个现有信号源。"
          "只返回 JSON，first 为第一个待接输入的源节点名，second 为第二个待接输入的源节点名。"
          "每个值都只能使用候选节点名，不能创建或改动其他模块。")
REQUESTS = {
    "pdh": "搭建 PDH 稳频通路。用直接滤波后的反射功率判定是否捕获共振，用同步解调后的误差做 PID 反馈。",
    "sclo": "校准双光梳本振。按解调参考的正弦、余弦分量分别接入反三角函数运算器的正弦、余弦输入，保留原有反馈。",
}
TARGETS = {("PIDC", 1): "PID 误差输入", ("PDHS", 0): "PDH 反射功率输入",
           ("ATAN", 0): "反三角函数正弦输入", ("ATAN", 1): "反三角函数余弦输入"}


def describe(graph):
    """Expose incoming edges of the candidates only, before the two edits."""
    labels = {("TRIG", 0): "正弦参考", ("TRIG", 1): "余弦参考",
              ("border_out", 2): "反射功率采样", ("border_out", 5): "拍频采样"}
    catalog = {}
    for node in graph.sources:
        incoming = sorted((j, labels[a, i]) for a, i, b, j in graph.initial["edges"] if b == node)
        kind = graph.initial["nodes"][node]["kind"]
        operation = {"FIR": "直接滤波", "自定义组合模块": "混频后滤波"}[kind]
        catalog[node] = operation+"（"+"、".join(x for _, x in incoming)+"）"
    return catalog


def prompt(task, sources, targets):
    choices = "，".join(n+" 为 "+task["candidates"][n] for n in sources)
    return (task["request"]+"\n候选信号源："+choices+
            "。\n待接输入按顺序为："+ "，".join(task["targets"][i] for i in targets)+"。")


def get_reply(port, seed, text, sources):
    # Keep the schema fixed while permuting the text shown to the model.
    item = {"type": "string", "enum": sorted(sources)}
    schema = {"type": "object", "properties": {"first": item, "second": item},
              "required": ["first", "second"], "additionalProperties": False}
    result = chat(port, {"model": MODEL, "stream": False, "format": schema,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
        "options": {"seed": seed, "num_ctx": 4096, "num_predict": LIMIT, "temperature": TEMPERATURE}},
        timeout=TIMEOUT_S)
    raw = result["message"]["content"]
    record = {"raw": raw, "finish": result["done_reason"], "input_tokens": result.get("prompt_eval_count"),
              "output_tokens": result.get("eval_count"), "prompt": text, "answer": None}
    try:
        reply = json.loads(raw)
        if (result["done_reason"] == "stop" and isinstance(reply, dict) and set(reply) == {"first", "second"}
                and all(reply[k] in sources for k in reply)):
            record["answer"] = [reply["first"], reply["second"]]
    except ValueError:
        pass
    return record


def evaluate(canvas, folder):
    template = define_branch(canvas.window.custom_composite_library)
    tasks = {}
    binary = shutil.which("ollama")
    require(binary, "Ollama must be installed locally")
    with provider(binary, CACHE, MODEL, folder/"ollama.log") as (port, info):
        for name, command in REQUESTS.items():
            expected = sorted(e[2:] for e in reference(ROOT/"paper_audit/sources", name))
            task = tasks[name] = {"request": command, "trials": []}
            for reverse_sources, reverse_targets, seed in product((False, True), (False, True), SEEDS):
                key = f"{name}-{len(task['trials'])}"
                with canvas.host.canvas(folder/key, key) as child:
                    graph = Assembly(child, name, template)
                    candidates = describe(graph)
                    target_names = [TARGETS[t] for t in graph.targets]
                    require(task.setdefault("candidates", candidates) == candidates, candidates)
                    require(task.setdefault("targets", target_names) == target_names, target_names)
                    initial = sorted(graph.routes)
                    require(task.setdefault("initial_routes", initial) == initial and len(initial) == 13, initial)
                    order = graph.sources[::-1] if reverse_sources else graph.sources
                    targets = [1, 0] if reverse_targets else [0, 1]
                    start = time.monotonic()
                    reply = get_reply(port, seed, prompt(task, order, targets), order)
                    answer = reply["answer"]
                    trial = {"source_order": order, "target_order": targets, "seed": seed, **reply,
                             "routes_added": [], "matched": False}
                    if answer is not None:
                        report = graph.complete(answer[::-1] if reverse_targets else answer)
                        trial["routes_added"] = [e for e in report["routes"] if e not in initial]
                        trial["matched"] = report["routes"] == expected
                    trial["elapsed_s"] = round(time.monotonic() - start, 6)
                    task["trials"].append(trial)
                    print(f"{key} seed={seed} matched={trial['matched']}", file=sys.stderr, flush=True)
    return {"model": {k: info[k] for k in ("name", "weights_digest", "runtime", "temperature", "context",
                                            "think", "quantization", "preloaded") if k in info},
            "system": SYSTEM, "max_tokens": LIMIT, "hardware_tested": False,
            "scope": "One source selection per input, two inputs, Qt gateway, no retry or full design",
            "tasks": tasks}


if __name__ == "__main__":
    replay_cli(__doc__, "optical-completion", evaluate)
