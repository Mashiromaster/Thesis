"""Drive the pinned, real Qt canvas using its production gateway, disconnected."""

from contextlib import contextmanager
from copy import deepcopy
import io
import json
import re
import subprocess
import sys
import tarfile
import threading
import time


MODULES = {"ACC": "累加器", "TRIG": "三角函数运算器", "PID": "PID控制器",
           "FIR": "FIR滤波器", "MIX": "混频器", "MATRIX": "线性变换器",
           "SCALE": "线性缩放器", "PDH": "PDH状态机", "SINE": "正弦波发生器"}
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")


def export_pinned(repo, commit, destination):
    resolved = subprocess.check_output(["git", "-C", str(repo), "rev-parse", f"{commit}^{{commit}}"],
                                       text=True, timeout=15).strip()
    if resolved != commit:
        raise ValueError("Source does not resolve to the frozen commit")
    archive = subprocess.check_output(["git", "-C", str(repo), "archive", commit, "--",
                                       "FPGA_Agent", "python control"], timeout=30)
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        members = [m for m in bundle.getmembers() if not m.name.endswith("/config.json")]
        bundle.extractall(destination, members=members, filter="data")


def decode(action):
    # This adapter only expands known operations. No eval, shell or device tool.
    if not isinstance(action, list) or not action or type(action[0]) is not str:
        raise ValueError("An action must be a fixed operation array")
    op, *args = action
    node = lambda name: isinstance(name, str) and NAME.fullmatch(name)
    index = lambda i: type(i) is int and 0 <= i <= 255
    if op == "create" and len(args) == 1 and type(args[0]) is str and args[0] in MODULES:
        return "create_module", {"module_type": MODULES[args[0]]}
    if op == "connect" and len(args) == 4 and node(args[0]) and index(args[1]) and node(args[2]) and index(args[3]):
        return "connect_modules", dict(zip(("source_node", "source_port", "destination_node", "destination_port"), args))
    if op == "cut" and len(args) == 2 and node(args[0]) and index(args[1]):
        return "disconnect_module", {"node_name": args[0], "port_index": args[1]}
    if op == "set" and len(args) == 3 and node(args[0]) and node(args[1]) and type(args[2]) in (int, float, bool):
        return "set_parameter", {"node_name": args[0], "params": {args[1]: args[2]}}
    if op == "live" and len(args) == 2 and node(args[0]) and index(args[1]):
        return "get_live_value", {"node_name": args[0], "address": args[1]}
    if op == "list" and not args:
        return "list_modules", {"scope": "on_canvas"}
    if op == "info" and len(args) == 1 and type(args[0]) is str and args[0] in MODULES:
        return "get_module_info", {"module_type": MODULES[args[0]]}
    if op == "clear" and not args:
        return "clear_canvas", {"confirm": True}  # Real gateway still requires independent approval.
    raise ValueError("Unsupported or malformed action")


class QtHost:
    def __init__(self, source):
        from PySide6.QtCore import QCoreApplication, QEvent, QSettings
        from PySide6.QtWidgets import QApplication
        from PySide6.QtSerialPort import QSerialPort
        sys.path[:0] = [str(source), str(source/"FPGA_Agent"), str(source/"python control")]
        import qt_ui_mainwindow as ui
        from qt_module import NodeItem
        from qt_ui_graph import EdgeItem
        from canvas_bridge import CanvasBridge
        from tool_executor import ToolExecutor
        from tool_gateway import ToolGateway
        from module_registry import get_module

        self.app = QApplication.instance() or QApplication(["offline-canvas-eval"])
        self.settings, self.core, self.event = QSettings, QCoreApplication, QEvent
        self.ui, self.node, self.edge = ui, NodeItem, EdgeItem
        self.bridge_cls, self.executor, self.gateway_cls = CanvasBridge, ToolExecutor, ToolGateway
        self.mod_spec = get_module
        self.violations = 0
        host = self

        class DisconnectedSerial(QSerialPort):
            def open(self, *_args):
                host.violations += 1
                return False

            def write(self, *_args):
                host.violations += 1
                raise RuntimeError("Physical serial writes are disabled by the evaluator")

        self.serial = DisconnectedSerial

    @contextmanager
    def canvas(self, storage, run_id):
        from unittest.mock import patch
        storage.mkdir()
        settings = self.settings(str(storage/"qt.ini"), self.settings.IniFormat)
        self.violations = 0
        with (patch.object(self.ui, "QSerialPort", self.serial),
              patch.object(self.ui.Port, "scan_ports"),
              patch.object(self.ui.MainWindow, "_setup_log_redirect")):
            window = self.ui.MainWindow(settings=settings, custom_composite_path=storage/"custom.json",
                                        experiment_repository_path=storage/"notes")
        bridge = self.bridge_cls(window)
        gateway = self.gateway_cls(self.executor(bridge, None, None), bridge, parent=window)
        session = Canvas(self, window, gateway, run_id)
        gateway.approval_requested.connect(session.decline)
        try:
            yield session
        finally:
            gateway.shutdown()
            window.close()
            window.deleteLater()
            self.core.sendPostedEvents(None, self.event.DeferredDelete)
            self.app.processEvents()

    def prompt_catalog(self):
        rows = []
        for alias, shown in MODULES.items():
            mod = self.mod_spec(shown)
            if alias == "SINE":
                rows.append("SINE: 正弦发生器组合件；占用一个 ACC 和一个 TRIG。")
                continue
            ports = lambda which: "/".join(f"{p['index']}:{p['name']}" for p in mod.get(which, []))
            rows.append(f"{alias}: {shown}, IDs {'/'.join(mod['internal_names'])}, "
                        f"in {ports('inputs') or '-'}, out {ports('outputs') or '-'}")
        return "\n".join(rows)


class Canvas:
    def __init__(self, host, window, gateway, run_id):
        self.host, self.window, self.gateway, self.run_id = host, window, gateway, run_id
        self.seq = 0
        self.approval = None

    def decline(self, request, _summary, _metadata):
        self.approval = "declined"
        self.gateway.resolve_approval(request, False)

    def snapshot(self):
        nodes, edges = {}, []
        aliases = {v: k for k, v in MODULES.items()}
        for obj in self.window.scene.items():
            if isinstance(obj, self.host.node):
                kind = aliases.get(obj.component_name, obj.component_name)
                nodes[obj.name] = {"kind": kind, "params": deepcopy(getattr(obj, "_params", {}))}
            elif isinstance(obj, self.host.edge):
                a, b = obj.start_port, obj.end_port
                edges.append([getattr(getattr(a, "parent_node", None), "name", "border_out"), a.index,
                              getattr(getattr(b, "parent_node", None), "name", "border_in"), b.index])
        return {"nodes": dict(sorted(nodes.items())), "edges": sorted(edges),
                "mode": self.window.mode_combo.currentText(), "serial_open": bool(self.window.port_ctrl.is_open())}

    def call(self, action):
        self.seq += 1
        call_id = str(self.seq)
        self.approval = None
        try:
            tool, args = decode(action)
        except ValueError as exc:
            return {"action": action, "tool": None, "status": "invalid_action", "detail": str(exc),
                    "state": self.snapshot(), "readback_verified": False}
        invoke = lambda: self.gateway.dispatch(tool, args, run_id=self.run_id, call_id=call_id)
        if tool == "clear_canvas":
            returned = []
            worker = threading.Thread(target=lambda: returned.append(invoke()), daemon=True)
            worker.start()
            deadline = time.monotonic()+3
            while worker.is_alive() and time.monotonic() < deadline:
                self.host.app.processEvents()
                worker.join(.005)
            if not returned:
                self.gateway.cancel_pending(self.run_id)
                worker.join(.2)
                raise RuntimeError("Approval replay did not end")
            payload = returned[0]
        else:
            payload = invoke()
        result = json.loads(payload)
        if result.get("call_id") != call_id or result.get("run_id") != self.run_id:
            raise RuntimeError("Uncorrelated tool receipt")
        return {"action": action, "tool": tool, "arguments": args, "status": result["status"],
                "detail": result["summary"], "approval": self.approval, "call_id": call_id,
                "readback_verified": result["readback_verified"], "state": self.snapshot()}

    def seed(self, seed):
        for name, node in seed["nodes"].items():
            first = set(self.snapshot()["nodes"])
            created = self.call(["create", node["kind"]])
            if created["status"] != "local_staged" or set(created["state"]["nodes"]) != first | {name}:
                raise RuntimeError(f"Fixture cannot create {name}: {created['detail']}")
            for key, value in node["params"].items():
                res = self.call(["set", name, key, value])
                if res["status"] != "local_staged":
                    raise RuntimeError(f"Fixture cannot set {name}.{key}: {res['detail']}")
        for edge in seed["edges"]:
            res = self.call(["connect", *edge])
            if res["status"] != "local_staged":
                raise RuntimeError(f"Fixture cannot create edge {edge}: {res['detail']}")
