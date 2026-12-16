"""Reproduce Chapter 4's scripted single-to-dual-channel edit in the Native runtime.

A deterministic tool-call fixture replaces the language model. No network,
serial device, measured response or model performance is involved.
"""
import json
import time

from frontend_reuse import TITLE, START, TARGET, define, replay_cli, require


INSTRUCTION = ("保留第一路的接线和参数。共用缩放后的探测信号，调用库中的“解调反馈”再加一路。"
               "第二路用独立的 6 MHz 正弦参考，PI 交点设为 1 kHz。只改离线画布，输出 B 留给我接。")
HANDOFF = "已在离线画布上添加第二路，输出 B 待接。"
ACC, TRIG = "累加器", "三角函数运算器"


def prepare(window):
    from PySide6.QtCore import QPointF
    from qt_module import SINGenerator

    view, scene = window.view, window.scene
    definition = define(window.custom_composite_library)
    kind = "线性缩放器"
    source = view.module_factory[kind](kind, view._alloc_index(kind), QPointF(-380, 150))
    scene.addItem(source)
    first = view.instantiate_custom_composite(definition, QPointF(150, -100))
    acc, trig = SINGenerator.create_sub_modules(scene, QPointF(-380, -100), view._alloc_index,
                                              scene.create_connection)
    acc._stage_param_cache_update({"freq": 10_000_000})
    acc._commit_pending_cache_update()
    for a, b in ((scene.left_ports[0], source.in_ports[0]), (source.out_ports[0], first.in_ports[0]),
                 (trig.out_ports[0], first.in_ports[1]), (first.out_ports[0], scene.right_ports[0])):
        require(scene.create_connection(a, b), "Invalid initial connection")
    return first


def connect(a, i, b, j):
    return "connect_modules", dict(source_node=a, source_port=i, destination_node=b, destination_port=j)


def plan():
    """The edit strategy is fixed. Names, field keys and port indices come from receipts."""
    initial, = yield [("list_modules", {"scope": "both"})]
    require(any(m["name"] == TITLE for m in initial["available_modules"]), "Missing template")
    (first,) = [n["name"] for n in initial["nodes_on_canvas"] if n["display_name"] == TITLE]
    kinds = (ACC, TRIG, TITLE)
    acc, trig, recipe = yield [("get_module_info", {"module_type": k}) for k in kinds]
    probe, ref, _ = recipe["inputs"]
    require([p["display"] for p in recipe["inputs"]] == ["探测", "参考", "复位"], recipe)
    pi, = [p for p in recipe["parameter_schema"] if "PI交点" in p["label"] and p["agent_writable"]]
    require("mapping" not in pi and pi["unit"] == "Hz", pi)
    freq, = [p for p in acc["parameter_schema"] if p["key"] == "freq" and p["agent_writable"]]
    require(freq["unit"] == "Hz", freq)
    shared, = [e["source"] for e in initial["connections_on_canvas"]
               if e["destination"] == {"node": first, "port_idx": probe["index"]}]
    created = yield [("create_module", {"module_type": k}) for k in kinds]
    nco, wave, second = [r["node_name"] for r in created]

    def port(spec, direction, name):
        return next(p["index"] for p in spec[direction] if p["name"] == name)

    yield [connect(nco, port(acc, "outputs", "FAST_OUT"), wave, port(trig, "inputs", "IN")),
           connect(wave, port(trig, "outputs", "SIN"), second, ref["index"]),
           connect(shared["node"], shared["port_idx"], second, probe["index"])]
    yield [("set_parameter", {"node_name": nco, "params": {freq["key"]: 6_000_000}}),
           ("set_parameter", {"node_name": second, "params": {pi["key"]: TARGET}})]
    final, = yield [("list_modules", {"scope": "on_canvas"})]
    old = initial["connections_on_canvas"]
    edges = final["connections_on_canvas"]
    require(all(e in edges for e in old) and len(edges) == len(old)+3, edges)
    return pi["key"]


class ScriptedReplies:
    """Use the actual Qt worker, tool protocol and receipts, with no model inference."""
    def __init__(self):
        self.script = plan()
        self.pending = []
        self.log = []

    def chat(self, messages, tools, **kwargs):
        if not self.pending:
            require(messages[-1] == {"role": "user", "content": INSTRUCTION}, "Wrong request")
            steps = next(self.script)
        else:
            feedback = []
            for (ident, name, args), message in zip(self.pending, messages[-len(self.pending):]):
                require(message["role"] == "tool" and message["tool_call_id"] == ident, ident)
                r = json.loads(message["content"])
                expected = "read_only" if name in ("list_modules", "get_module_info") else "local_staged"
                require(r["status"] == expected and r["readback_verified"] is False, r["summary"])
                feedback.append(r["result"])
                row = {"tool": name, "arguments": args, "status": r["status"]}
                if name == "create_module":
                    row["allocated"] = r["result"]["node_name"]
                self.log.append(row)
            try:
                steps = self.script.send(feedback)
            except StopIteration as done:
                self.pi_key = done.value
                return {"content": HANDOFF}
        self.pending = [(str(len(self.log)+i), name, args) for i, (name, args) in enumerate(steps)]
        return {"tool_calls": [{"id": ident, "type": "function",
                                "function": {"name": name, "arguments": json.dumps(args)}}
                               for ident, name, args in self.pending]}


def run(canvas, _storage):
    from agent_core import AgentCore

    host, window = canvas.host, canvas.window
    routes = []

    def record(dst, src, label, **kwargs):
        routes.append([src, dst])
        return True

    window._apply_routing = record
    first = prepare(window)
    before = canvas.snapshot()
    routes.clear()
    fixture = ScriptedReplies()
    agent = AgentCore(fixture, canvas.gateway, None, canvas.gateway._bridge, {"agent": {}})
    replies, errors = [], []
    agent.response_ready.connect(replies.append)
    agent.error_occurred.connect(errors.append)
    try:
        require(agent.send_message(INSTRUCTION), "Could not start Native runtime")
        deadline = time.monotonic()+15
        while agent.is_busy and time.monotonic() < deadline:
            host.app.processEvents()
            time.sleep(.002)
        require(not errors and replies == [HANDOFF], errors or replies)
    finally:
        agent.shutdown(2000)
    after = canvas.snapshot()
    new_nodes = sorted(set(after["nodes"])-set(before["nodes"]))
    new_edges = [e for e in after["edges"] if e not in before["edges"]]
    require(all(after["nodes"][n] == v for n, v in before["nodes"].items()), "Existing node changed")
    require(all(e in after["edges"] for e in before["edges"]), "Existing edge lost")
    require(new_nodes == ["ACC2", "TRI2", "UCMP2"], new_nodes)
    require(new_edges == [["ACC2", 1, "TRI2", 0], ["SCLR", 0, "UCMP2", 0],
                          ["TRI2", 0, "UCMP2", 1]], new_edges)
    require(after["nodes"]["ACC2"]["params"]["freq"] == 6_000_000, "Wrong reference")
    second = next(n for n in window.scene.items() if getattr(n, "name", "") == "UCMP2")
    for branch, expected in [(first, START), (second, TARGET)]:
        pid = next(n for n in branch.runtime_nodes.values() if n.component_name == "PID控制器")
        require(branch.get_params()[fixture.pi_key] == pid.get_params()["pi_corner"] == expected, pid.name)
    staged = sorted(routes)
    # Three internal links and three visible links. None may replace a route of branch 1.
    require(staged == [[5, 20], [21, 24], [22, 19], [24, 21], [27, 15], [38, 23]], staged)
    require(before["nodes"]["ACCM"]["params"]["freq"] == 10_000_000, "Initial carrier")
    require(not any(e[0] == second.name for e in after["edges"]), "Output connected early")
    require(window.scene.create_connection(second.out_ports[0], window.scene.right_ports[1]), "Output B")
    require(routes[-1] == [18, 57], "Manual output routing")
    require(not host.violations and not window.port_ctrl.is_open(), "Unexpected serial access")
    # Exposed property keys contain per-definition random IDs. Keep the public label instead.
    log = json.loads(json.dumps(fixture.log).replace(fixture.pi_key, "<PI交点频率>"))
    return {"instruction": INSTRUCTION, "runtime": "Native", "model_inference": False,
            "hardware_tested": False, "scripted_calls": log, "preserved_edges": before["edges"],
            "new_nodes": new_nodes, "new_edges": new_edges, "staged_routes": staged,
            "output_b_via_qt": routes[-1], "pi_hz": [START, TARGET],
            "reference_hz": [after["nodes"][name]["params"]["freq"] for name in ("ACCM", "ACC2")]}


if __name__ == "__main__":
    replay_cli(__doc__, "agent-reuse", run)
