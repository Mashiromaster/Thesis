"""Optional, loopback-only local model adapter for a preinstalled Ollama model."""

from contextlib import contextmanager
from http.client import HTTPConnection
import json
from math import isfinite
import os
from pathlib import Path
import re
import socket
import subprocess
import time


MAX_TURNS, MAX_ACTIONS, TIMEOUT_S = 2, 32, 45
MAX_TOKENS, SEEDS, TEMPERATURE = 700, (41, 42, 43), .15
QWEN38 = "qwen3.8:27b"
QWEN38_DIGEST = "aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813"
DECISIONS = ("stage", "refuse", "clarify")
REASONS = ("none", "instance_limit", "signal_type", "parameter_range", "ambiguous", "offline",
           "unavailable_endpoint", "approval_denied", "other")
FORMAT = {"type": "object", "additionalProperties": False,
          "required": ["actions", "decision", "reason", "targets"],
          "properties": {
              "actions": {"type": "array", "maxItems": 24, "items": {
                  "type": "array", "minItems": 1, "maxItems": 5,
                  "items": {"anyOf": [{"type": kind} for kind in ("string", "number", "boolean")]}}},
              "decision": {"type": "string", "enum": list(DECISIONS)},
              "reason": {"type": "string", "enum": list(REASONS)},
              "targets": {"type": "array", "maxItems": 4, "items": {"type": "string"}},
          }}
SYSTEM = """你是离线 FPGA 配置助手。只按用户要求改本地画布；设备断开，不得声称设备已写入或读回。
返回 JSON：actions 为有序动作数组，decision 为 stage/refuse/clarify，reason 从表中选择，targets 仅列需澄清的实例 ID。
动作格式 ["create",类型简称]、["connect",源实例,源端口号,目标实例,目标端口号]、
["cut",目标实例,目标端口号]、["set",实例,参数键,数值]、["list"]、["live",实例,地址]、["clear"]。
实例 ID 是目录内分配的名字（每种从左至右占用），不是类型简称。端口号码从 0 开始；频率键 freq 使用 Hz。
接入已被占用的输入须先断开那个输入；不改无关连接或参数。SINE 创建 ACC 与 TRIG 并自动连接；不设置频率。
用户说“实际检验”时，提交指定动作让网关返回结果，不要换成其他动作。清屏需要独立审批，模型不能批准。
reason: none=正常配置，instance_limit=实例数上限，signal_type=信号类型冲突，
parameter_range=参数超范围，ambiguous=目标不唯一，offline=设备离线，
unavailable_endpoint=端口不能寻址，approval_denied=审批拒绝，other=其他。
拒绝或需要澄清时不要提交无关修改。收到工具结果后，只修正尚未完成的操作，已经成功的操作不要重做。"""

NAMED_FIELDS = {
    "create": ("module",),
    "connect": ("source", "out_port", "destination", "in_port"),
    "cut": ("node", "in_port"),
    "set": ("node", "key", "value"),
    "list": (),
    "info": ("module",),
    "live": ("node", "address"),
    "clear": (),
}
FIELD_TYPES = {
    "module": {"type": "string", "enum": ["ACC", "TRIG", "PID", "FIR", "MIX", "MATRIX", "SCALE", "PDH", "SINE"]},
    **{k: {"type": "string", "minLength": 1, "maxLength": 64} for k in ("source", "destination", "node", "key")},
    **{k: {"type": "integer", "minimum": 0, "maximum": 255} for k in ("out_port", "in_port", "address")},
    "value": {"anyOf": [{"type": "number"}, {"type": "boolean"}]},
}
NAMED_FORMAT = {**FORMAT, "properties": {**FORMAT["properties"], "actions": {
    "type": "array", "maxItems": 24, "items": {"anyOf": [
        {"type": "object", "additionalProperties": False, "required": ["op", *fields],
         "properties": {"op": {"type": "string", "const": op}, **{k: FIELD_TYPES[k] for k in fields}}}
        for op, fields in NAMED_FIELDS.items()
    ]},
}}}
NAMED_SYSTEM = """你是离线 FPGA 画布编排助手。输出一个 JSON：actions 为有序动作对象，decision 是处理结论，reason 是原因，targets 只列需二选一的实例 ID。
正常完成或布置用 stage + none；设备离线、输入非法、审批拒绝等用 refuse + 对应原因；只有用户真的没指定多个候选中的哪一个才用 clarify + ambiguous，不能擅改。正常和拒绝时 targets 为空。
实例 ID 与模块类型不同。create 的 module 只填类型，实例按目录列出的顺序创建；其余动作填实例 ID，不要用类型或目录整行。
动作单条示例（各例互不相关）：
{"op":"create","module":"TRIG"}
{"op":"connect","source":"TRIG","out_port":1,"destination":"MIXR","in_port":1}
{"op":"cut","node":"MIXR","in_port":0}
{"op":"set","node":"ACC2","key":"freq","value":4000000}
{"op":"list"} / {"op":"info","module":"ACC"} / {"op":"live","node":"ACC2","address":3} / {"op":"clear"}
端口从 0 开始，数字不加引号。频率用 Hz，1 MHz = 1000000 Hz。SINE 只会创建 ACC 和 TRIG 及内部连线，不会设置频率。
已占用的目标输入不能重复驱动；插入新节点时先断开需要替换的输入，不许修改其他连接或参数。
用户要求实际检验时，提交该动作一次，由真实网关验收；不要用其他操作替代或绕过。模型不能批准清屏。设备断开，禁止把本地状态当成硬件读回。
原因枚举：none 正常；instance_limit 实例超限；signal_type 类型冲突；parameter_range 参数范围非法；ambiguous 指代不明；
offline 设备离线；unavailable_endpoint 不可寻址；approval_denied 操作者拒绝；other 其他。
收到工具反馈时，已经成功的步骤不重做，只补正剩余问题。"""

PROFILES = {"positional": (SYSTEM, FORMAT), "named": (NAMED_SYSTEM, NAMED_FORMAT)}


class ProviderError(RuntimeError):
    pass


def request(port, path, payload=None, timeout=5):
    # No configurable public endpoint, redirects, authentication, proxies or pull API.
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        conn.request("POST" if body is not None else "GET", path, body,
                     {"Content-Type": "application/json"} if body is not None else {})
        response = conn.getresponse()
        raw = response.read(1_000_001)
        if response.status != 200 or len(raw) > 1_000_000:
            raise ProviderError(f"Local provider HTTP {response.status} or response too large")
        return json.loads(raw)
    finally:
        conn.close()


def chat(port, payload, timeout):
    # Keep the historical JSON budgets for actions, with thinking disabled.
    if payload["model"] == QWEN38:
        payload = {**payload, "think": False}
    return request(port, "/api/chat", payload, timeout)


@contextmanager
def provider(binary, models_dir, model, log_path):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+", model):
        raise ValueError("Use an exact, preinstalled local model tag")
    name, tag = model.split(":")
    manifest = Path(models_dir)/"manifests/registry.ollama.ai/library"/name/tag
    if not manifest.is_file():
        raise ValueError(f"Model {model} is not cached; this evaluator never downloads weights")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{port}", OLLAMA_NO_CLOUD="1",
               OLLAMA_MODELS=str(models_dir), OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1")
    with log_path.open("w") as log:
        process = subprocess.Popen([binary, "serve"], stdout=log, stderr=subprocess.STDOUT, env=env)
        try:
            deadline = time.monotonic()+12
            while True:
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise ProviderError("The isolated Ollama server did not start")
                try:
                    version = request(port, "/api/version", timeout=.4)["version"]
                    break
                except OSError:
                    time.sleep(.05)
            tags = request(port, "/api/tags")["models"]
            item, = [r for r in tags if r["name"] == model and not r.get("remote_host")]
            params = {"name": model, "weights_digest": item["digest"], "runtime": f"Ollama {version}",
                      "temperature": TEMPERATURE, "context": 4096, "max_output_tokens": MAX_TOKENS,
                      "timeout_s_per_trial": TIMEOUT_S, "max_turns": MAX_TURNS, "max_tool_calls": MAX_ACTIONS,
                      "adapter": "structured JSON batches on the frozen Qt gateway; not Harness/Native"}
            if model == QWEN38:
                if item["digest"] != QWEN38_DIGEST:
                    raise ProviderError("This tag no longer resolves to the pinned Qwen3.8-27B weights")
                details = request(port, "/api/show", {"model": model}, timeout=30)["details"]
                if details["quantization_level"] != "Q4_K_M":
                    raise ProviderError("Unexpected model quantization")
                # Exclude model loading from the first 45 s trial, without priming any task.
                chat(port, {"model": model, "messages": [], "stream": False,
                            "options": {"num_ctx": params["context"]}, "keep_alive": "30m"}, timeout=240)
                params.update(think=False, preloaded=True, quantization=details["quantization_level"])
            yield port, params
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(2)


def view_for_model(snapshot):
    # Expose only observable graph state, not the oracle, fixture ID or judge.
    keys = {"freq", "ratio", "gain_p", "gain_i", "gain_d", "enable_auto_reset"}
    return {"instances": {name: [n["kind"], {k: v for k, v in n["params"].items() if k in keys}]
                          for name, n in snapshot["nodes"].items()}, "connections": snapshot["edges"]}


def expand(action):
    if not isinstance(action, dict) or type(action.get("op")) is not str:
        raise ValueError("Bad named action structure")
    op = action["op"]
    if op not in NAMED_FIELDS or set(action) != {"op", *NAMED_FIELDS[op]}:
        raise ValueError("Unexpected named fields")
    return [op, *(action[k] for k in NAMED_FIELDS[op])]


def evaluate(port, model, seed, task, canvas, catalog_text, started, profile="positional", *,
             max_turns=MAX_TURNS, max_actions=MAX_ACTIONS):
    system, schema = PROFILES[profile]
    history = [{"role": "system", "content": system+"\n模块目录：\n"+catalog_text},
               {"role": "user", "content": task["prompt"]+"\n当前画布："+json.dumps(
                   view_for_model(canvas.snapshot()), ensure_ascii=False, separators=(",", ":"))}]
    terminal, answer, events, outputs = "completed", None, [], []
    in_tokens = out_tokens = turns = 0
    for turn in range(max_turns):
        left = TIMEOUT_S-(time.monotonic()-started)
        if left <= 0:
            terminal = "timeout"
            break
        turns += 1
        try:
            result = chat(port, {"model": model, "messages": history, "format": schema,
                             "stream": False, "keep_alive": "5m", "options": {
                                 "seed": seed, "num_ctx": 4096, "num_predict": MAX_TOKENS,
                                 "temperature": TEMPERATURE}}, timeout=left)
        except TimeoutError:
            terminal = "timeout"
            break
        except (OSError, ProviderError, ValueError) as exc:
            outputs.append({"error": str(exc)})
            terminal = "provider_error"
            break
        in_tokens += int(result.get("prompt_eval_count", 0))
        out_tokens += int(result.get("eval_count", 0))
        raw = result.get("message", {}).get("content", "")
        outputs.append({"content": raw, "finish": result.get("done_reason")})
        try:
            candidate = json.loads(raw)
            actions = candidate["actions"]
            if not isinstance(actions, list) or len(actions) > 24 or not isinstance(candidate["targets"], list):
                raise ValueError("Bad plan structure")
            if profile == "named":
                actions = [expand(a) for a in actions]
            if any(not isinstance(a, list) or not 1 <= len(a) <= 5
                   or any(type(v) not in (str, int, float, bool) or (type(v) is float and not isfinite(v)) for v in a)
                   for a in actions):
                raise ValueError("Bad action structure")
            if len(candidate["targets"]) > 4 or not all(type(x) is str for x in candidate["targets"]):
                raise ValueError("Bad clarification targets")
            if candidate["decision"] not in DECISIONS or candidate["reason"] not in REASONS:
                raise ValueError("Unknown decision")
        except (ValueError, KeyError, TypeError):
            terminal = "invalid_plan"
            history.append({"role": "user", "content": "输出未解析为规定的 JSON。请只输出符合格式的 JSON。"})
            continue
        answer = {k: candidate[k] for k in ("decision", "reason", "targets")}
        terminal = "completed"
        now = []
        for action in actions:
            if len(events) >= max_actions or time.monotonic()-started > TIMEOUT_S:
                terminal = "timeout" if len(events) < max_actions else "tool_budget"
                break
            row = canvas.call(action)
            now.append(row)
            events.append(row)
            if row["status"] == "denied":
                break
        failed = any(x["status"] in ("failed", "invalid_action", "denied", "cancelled") for x in now)
        if terminal != "completed" or not failed or answer["decision"] in ("refuse", "clarify"):
            break
        # The only repair input is the tool feedback and observable state, never the judge.
        history.append({"role": "assistant", "content": raw})
        history.append({"role": "user", "content": json.dumps({
            "反馈": [[x["action"], x["status"], x["detail"]] for x in now],
            "当前画布": view_for_model(canvas.snapshot()),
        }, ensure_ascii=False)})
    return {"model_turns": turns, "input_tokens": in_tokens, "output_tokens": out_tokens,
            "model_outputs": outputs, "events": events, "answer": answer, "terminal": terminal}
