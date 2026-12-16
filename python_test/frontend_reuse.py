"""Reproduce the Chapter 3 composite example on a disconnected Qt canvas.

Route requests are recorded before upload. The PI example uses the
pinned PID driver on a separate, in-memory bus. No measured hardware data.
"""
import argparse
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_offline_eval.host import QtHost, export_pinned

ROOT = Path(__file__).resolve().parent
COMPONENTS = ("混频器", "FIR滤波器", "PID控制器", "线性缩放器")
TITLE = "解调反馈"
GP = 65536
TARGET = 1000
START = 125e6 / (math.tau * 65536)


def require(ok, detail):
    if not ok:
        raise RuntimeError(str(detail))


def define(library):
    """Build the four nodes in the editor, then select public fields in its trees."""
    from PySide6.QtCore import QPointF, Qt
    from qt_custom_composite import CustomCompositeWorkbench

    editor = CustomCompositeWorkbench(library)
    editor._name_edit.setText(TITLE)
    nodes = []
    for i, kind in enumerate(COMPONENTS):
        node = editor.view.module_factory[kind](kind, editor.view._alloc_index(kind), QPointF(i * 220, 0))
        editor.scene.addItem(node)
        nodes.append(node)
    for src, dst, port in zip(nodes, nodes[1:], [0, 1, 0]):
        require(editor.scene.create_connection(src.out_ports[0], dst.in_ports[port]), dst.name)
    editor._cache_node_params(nodes[2], {"gain_p": GP, "gain_i": GP, "gain_d": 2**21, "pi_corner": START,
                                         "enable_auto_reset": False})
    editor._refresh_black_box_settings()
    ports = editor._interface_tree
    require(ports.topLevelItemCount() == 4, "Unexpected unconnected ports")
    for i, label in enumerate(("探测", "参考", "复位", "输出")):
        ports.topLevelItem(i).setText(2, label)
    fields = editor._parameter_tree
    for i in range(fields.topLevelItemCount()):
        item = fields.topLevelItem(i)
        target = item.data(0, Qt.UserRole)["mapping"]["target_key"]
        item.setCheckState(0, Qt.Checked if target in ("pi_corner", "scale") else Qt.Unchecked)
    definition = editor.save_current_definition()
    editor.close()
    library.reload()
    return library.get(definition["id"])


def branches(window, definition):
    from PySide6.QtCore import QPointF
    from qt_module import SINGenerator

    view, scene = window.view, window.scene
    nodes = []
    for i, y in enumerate((-175, 100)):
        node = view.instantiate_custom_composite(definition, QPointF(140, y))
        nodes.append(node)
        _, trig = SINGenerator.create_sub_modules(scene, QPointF(-390, y), view._alloc_index,
                                                  scene.create_connection)
        for start, end in [(scene.left_ports[0], node.in_ports[0]),
                           (trig.out_ports[0], node.in_ports[1]),
                           (node.out_ports[0], scene.right_ports[i])]:
            require(scene.create_connection(start, end), "External connection failed")
    try:
        view.instantiate_custom_composite(definition, QPointF(140, 400))
    except ValueError as exc:
        require("PID控制器" in str(exc) and "可用实例不足" in str(exc), exc)
    else:
        raise RuntimeError("Unexpected third PID")
    return nodes


def run(host, window, storage):
    from qt_custom_composite import CustomCompositeNode
    from PySide6.QtWidgets import QFileDialog

    routes, changes = [], []

    def route(dst, src, label, **kwargs):
        routes.append([src, dst])
        return True

    def tune(node, params):
        changes.append([node.name, params])
        node._commit_pending_cache_update()

    window._apply_routing = route
    window.scene.param_apply_handler = tune
    definition = define(window.custom_composite_library)
    fields = {spec["mapping"]["target_key"]: spec["key"] for spec in definition["parameters"]}
    require(set(fields) == {"pi_corner", "scale"}, fields)
    pi = fields["pi_corner"]
    nodes = branches(window, definition)
    require(not changes and all(node.get_params()[pi] == START for node in nodes), changes)
    require(all(node.runtime_nodes[definition["nodes"][2]["local_id"]].get_params()["enable_auto_reset"] is False
                for node in nodes), "Automatic reset is enabled")
    nodes[0].set_params({pi: TARGET})
    require(changes == [["PIDC", {"pi_corner": TARGET}]], changes)
    original = check_graph(nodes, pi, routes)
    example = pid_example(*changes[0])

    # Round-trip a full configuration with no library entry available on reload.
    config = window._build_config_dict()
    require(len(config["nodes"]) == 6 and len(config["edges"]) == 8, "Unexpected canvas topology")
    file = storage / "example.json"
    file.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    require(window.custom_composite_library.delete(definition["id"]), "Missing temporary definition")
    routes.clear()
    changes.clear()
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(file), "")):
        window.load_configuration()
    restored = sorted((item for item in window.scene.items() if isinstance(item, CustomCompositeNode)),
                      key=lambda n: n.display_ordinal)
    # Requests for source 0 disconnect the old graph before the new connections.
    reloaded = check_graph(restored, pi, [r for r in routes if r[0] != 0])
    for branch in reloaded["branches"]:
        require([branch["instances"][2], {"pi_corner": branch["pi_hz"]}] in changes, changes)
    require(not host.violations and not window.port_ctrl.is_open(), "Serial access attempted")
    return {"scope": "offline Qt with route and parameter callbacks, separate in-memory PID driver",
            "hardware_tested": False, "components": COMPONENTS,
            "exposed_parameters": sorted(fields), "third_call_rejected": "PID控制器",
            "original": original, "reloaded": reloaded, "pid_example": example}


def check_graph(nodes, pi, routes):
    """Check the two chains by reference and output, irrespective of allocation order."""
    require(len(nodes) == 2, "Expected two instances")
    # Port numbers in the archived routing map, in source/destination order.
    slots = {
        "MIXR": (["MIXR", "FIRF", "PIDC", "SCLR"], [[16, 11], [15, 10], [14, 5]], 12, 13, 5),
        "MIX2": (["MIX2", "FIR2", "PID2", "SCL2"], [[22, 19], [21, 24], [27, 14]], 20, 21, 17),
    }
    expected = [[37, 4], [38, 23]]  # auxiliary phase to each sine generator
    records = []
    for i, node in enumerate(nodes):
        names = [n.name for n in node.runtime_nodes.values()]
        slot, internal, probe, ref, out = slots.pop(names[0])
        require(slot == names, names)
        require([node.runtime_port_reference("in", j) for j in range(3)] ==
                [(names[0], 0), (names[0], 1), (names[2], 0)], "Input mapping")
        require(node.runtime_port_reference("out", 0) == (names[3], 0), "Output mapping")
        value = node.get_params()[pi]
        require(value == (TARGET, START)[i] and node.display_ordinal == i + 1, value)
        expected.extend(internal + [[56, probe], [(2, 24)[i], ref], [out, 56+i]])
        records.append({"ordinal": i+1, "instances": names, "pi_hz": value,
                        "reference_source": (2, 24)[i], "output_destination": 56+i})
    require(sorted(routes) == sorted(expected), routes)
    return {"branches": records, "source_to_destination": sorted(routes)}


def pid_example(name, params):
    """Replay the captured edit through the actual driver on three memory words."""
    from module import ModulePID

    class Bus:
        def __init__(self):
            self.words = [GP, GP, 2**21]
            self.trace = []

        def read(self, module, addr):
            self.trace.append(["read", module, addr, self.words[addr]])
            return self.words[addr].to_bytes(4, "big")

        def write(self, module, addr, value, hold):
            require(not hold, "Unexpected deferred commit")
            self.trace.append(["write", module, addr, value])
            self.words[addr] = value

    bus = Bus()
    driver = ModulePID(bus, name)
    driver.write("pi_corner", params["pi_corner"])
    result = driver.read("pi_corner")
    require(bus.words == [GP, 215889, 2**21] and abs(result - TARGET) < 0.002, bus.trace)
    return {"target_hz": TARGET, "trace": bus.trace, "readback_hz": result}


def replay_cli(description, run_id, replay):
    """Export the pinned UI and run one experiment without any serial access."""
    cli = argparse.ArgumentParser(description=description)
    cli.add_argument("dclocking", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    commit = json.loads((ROOT / "agent_offline_eval/tasks.json").read_text())["source_commit"]
    with TemporaryDirectory() as folder:
        storage = Path(folder)
        for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                    "TMPDIR", "MPLCONFIGDIR", "CFFIXED_USER_HOME", "XDG_RUNTIME_DIR"):
            os.environ[key] = folder
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        export_pinned(args.dclocking.resolve(), commit, storage)
        host = QtHost(storage)
        with host.canvas(storage / "settings", run_id) as canvas:
            report = replay(canvas, storage)
    args.output.write_text(json.dumps({"commit": commit, **report}, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    replay_cli(__doc__, "frontend-reuse", lambda canvas, folder: run(canvas.host, canvas.window, folder))
