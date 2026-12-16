"""Compare flat and encapsulated optical paths on the pinned, offline Qt canvas.

The gateway handles module-to-module connections. Board edges are simulated
separately through Qt, and requests are intercepted before device upload.
"""
import ast
import json

from agent_offline_eval.host import MODULES
from agent_reuse import connect
from frontend_reuse import ROOT, replay_cli, require

BRANCH = "混频滤波"
KINDS = {**MODULES, "BR": BRANCH, "ATAN": "反三角函数运算器", "SCLO": "LO自动校准状态机"}
# Logical roles are independent of slot names. Both layouts leave two inputs
# open for the last two connections. The model receives no expected assignments.
TASKS = {
    "pdh": {
        "modules": "ACC ACC TRIG MIX FIR FIR PID MATRIX SCALE PDH",
        "links": [
            ("ACC", 0, "TRIG", 0), ("TRIG", 0, "MIX", 0), ("MIX", 0, "FIR", 0),
            ("PID", 0, "MATRIX", 0), ("ACC2", 0, "MATRIX", 1), ("MATRIX", 0, "SCALE", 0),
            ("ACC2", 0, "PDH", 1), ("PDH", 0, "PID", 0), ("PDH", 2, "ACC2", 3)],
        "border": [("IN", 2, "MIX", 1), ("IN", 2, "FIR2", 0),
                   ("SCALE", 0, "OUT", 1), ("TRIG", 0, "OUT", 2)],
        "finish": [("FIR", 0, "PID", 1), ("FIR2", 0, "PDH", 0)]},
    "sclo": {
        "modules": "ACC TRIG MIX FIR MIX FIR PID SCALE ATAN SCLO",
        "links": [
            ("ACC", 1, "TRIG", 0), ("TRIG", 0, "MIX", 1), ("TRIG", 1, "MIX2", 1),
            ("MIX", 0, "FIR", 0), ("MIX2", 0, "FIR2", 0), ("ATAN", 0, "SCLO", 0),
            ("SCLO", 0, "ACC", 1), ("FIR", 0, "PID", 1), ("SCLO", 1, "PID", 0),
            ("PID", 0, "SCALE", 0)],
        "border": [("IN", 5, "MIX", 0), ("IN", 5, "MIX2", 0), ("SCALE", 0, "OUT", 0)],
        "finish": [("FIR", 0, "ATAN", 0), ("FIR2", 0, "ATAN", 1)]},
}


def reference(folder, name, file="env.py"):
    """Read route constants without executing the device setup routines."""
    numbers = {}
    for node in ast.parse((folder / "port_numbers.py").read_text()).body:
        if isinstance(node, ast.Assign):
            value = node.value
            if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
                number = ast.literal_eval(value.left) + ast.literal_eval(value.right)
            else:
                number = ast.literal_eval(value)
            numbers[node.targets[0].id] = number
    fn, = [n for n in ast.walk(ast.parse((folder / file).read_text()))
           if isinstance(n, ast.FunctionDef) and n.name == "setup_" + name]
    result = []
    for call in ast.walk(fn):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "set_routing":
            dst, src = [a.id for a in call.args]
            result.append([src, dst, numbers[src], numbers[dst]])
    require(len(result) == len({edge[3] for edge in result}) == 15, result)
    return sorted(result)


def define_branch(library):
    from PySide6.QtCore import QPointF
    from qt_custom_composite import CustomCompositeWorkbench

    editor = CustomCompositeWorkbench(library)
    editor._name_edit.setText(BRANCH)
    nodes = []
    for i, kind in enumerate((KINDS["MIX"], KINDS["FIR"])):
        node = editor.view.module_factory[kind](kind, editor.view._alloc_index(kind), QPointF(i * 220, 0))
        editor.scene.addItem(node)
        nodes.append(node)
    require(editor.scene.create_connection(nodes[0].out_ports[0], nodes[1].in_ports[0]), "Mixer to FIR")
    editor._refresh_black_box_settings()
    ports = editor._interface_tree
    require(ports.topLevelItemCount() == 3, "Unexpected ports")
    for i, label in enumerate(("输入 A", "输入 B", "滤波输出")):
        ports.topLevelItem(i).setText(2, label)
    definition = editor.save_current_definition()
    editor.close()
    library.reload()
    return library.get(definition["id"])


class Assembly:
    def __init__(self, canvas, name, definition=None):
        self.canvas = canvas
        self.calls, self.routes = [], []
        self.roles = {}
        window = canvas.window
        window._apply_routing = self.record
        task = TASKS[name]
        parts = task["modules"].split()
        if definition:
            lib = window.custom_composite_library
            lib.save_definition(definition)
            lib.reload()
            catalog = self.call("list_modules", {"scope": "both"})
            require(any(m["name"] == BRANCH for m in catalog["available_modules"]), BRANCH)
            info = self.call("get_module_info", {"module_type": BRANCH})
            require([x["display"] for x in info["inputs"]] == ["输入 A", "输入 B"], info)
        count = {}
        for part in parts:
            count[part] = count.get(part, 0)+1
            suffix = "" if count[part] == 1 else str(count[part])
            if definition and part == "FIR" and "MIX"+suffix in self.roles:
                self.roles["FIR"+suffix] = self.roles["MIX"+suffix]
                continue
            kind = "BR" if definition and part == "MIX" else part
            item = self.call("create_module", {"module_type": KINDS[kind]})
            self.roles[part+suffix] = item["node_name"]
        self.internal = sorted(self.routes)
        for a, i, b, j in task["links"]:
            if self.roles[a] != self.roles[b]:
                self.link(self.roles[a], i, self.roles[b], j)
        scene = window.scene
        nodes = {n.name: n for n in scene.items() if isinstance(n, canvas.host.node)}
        self.slots = {k: [n.name for n in v.runtime_nodes.values()] if hasattr(v, "runtime_nodes")
                      else [k] for k, v in sorted(nodes.items())}
        start = len(self.routes)
        for a, i, b, j in task["border"]:
            src = scene.left_ports[i] if a == "IN" else nodes[self.roles[a]].out_ports[i]
            dst = scene.right_ports[j] if b == "OUT" else nodes[self.roles[b]].in_ports[j]
            require(scene.create_connection(src, dst), (a, i, b, j))
        self.manual = sorted(self.routes[start:])
        require(len(self.manual) == len(task["border"]), self.manual)
        self.initial = self.canvas.snapshot()
        self.targets = [(self.roles[b], j) for a, i, b, j in task["finish"]]
        self.sources = [self.roles[key] for key in ("FIR", "FIR2")]

    def record(self, dst, src, label, **kwargs):
        self.routes.append([src, dst])
        return True

    def call(self, tool, arguments):
        cid = str(len(self.calls)+1)
        r = json.loads(self.canvas.gateway.dispatch(tool, arguments, run_id=self.canvas.run_id, call_id=cid))
        status = "read_only" if tool in ("list_modules", "get_module_info") else "local_staged"
        require(r["call_id"] == cid and r["run_id"] == self.canvas.run_id and r["status"] == status
                and not r["readback_verified"], (arguments, r))
        self.calls.append(tool)
        return r["result"]

    def link(self, a, i, b, j):
        self.call(*connect(a, i, b, j))

    def complete(self, sources):
        for src, (dst, index) in zip(sources, self.targets, strict=True):
            self.link(src, 0, dst, index)
        last = self.canvas.snapshot()
        require(self.initial["nodes"] == last["nodes"] and
                all(edge in last["edges"] for edge in self.initial["edges"]), "Existing path modified")
        require(not self.canvas.host.violations and not last["serial_open"], "Serial access attempted")
        return {"slots": self.slots, "edges": last["edges"], "internal": self.internal, "border": self.manual,
                "gateway_connections": self.calls.count("connect_modules"), "routes": sorted(self.routes)}


def compare(canvas, folder):
    definition = define_branch(canvas.window.custom_composite_library)
    application = {}
    for name in TASKS:
        entries = reference(ROOT/"paper_audit/sources", name)
        for src in ("env.py", "qt_env.py"):
            require(entries == reference(folder/"python control", name, src), (name, src))
        task = {"reference": entries}
        for mode in ("flat", "composite"):
            key = name+"-"+mode
            with canvas.host.canvas(folder/key, key) as child:
                graph = Assembly(child, name, definition if mode == "composite" else None)
                report = graph.complete(graph.sources)
                require(report["routes"] == sorted(e[2:] for e in entries), (name, mode, report))
                task[mode] = report
        application[name] = task
    return {"hardware_tested": False, "model_inference": False, "scope": "Offline routing only",
            "branch": BRANCH, "applications": application}


if __name__ == "__main__":
    replay_cli(__doc__, "optical-routes", compare)
