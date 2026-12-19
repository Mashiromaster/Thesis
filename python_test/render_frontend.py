"""Render the actual DClocking front end offline from the pinned Git revision.

Run with the DClocking Python environment:
    python -B python_test/render_frontend.py /path/to/DClocking --output /tmp/qt-figures

The main window connects input A to output A via the demodulation and
feedback branch in Fig. 3.2(a). The router uses a memory bus, never a device.
SVG and PDF contain the same high-resolution screen capture as the PNG.
"""
import argparse
import hashlib
import json
import math
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from agent_offline_eval.host import QtHost, export_pinned

HERE = Path(__file__).resolve().parent
# Source and destination numbers in the two 64-port matrices (Chapter 2).
DATA_ROUTES = [(56, 12), (37, 4), (2, 13), (16, 11), (15, 10), (14, 5), (5, 56)]
CONTROL_ROUTES = [(62, 1)]


def save(widget, path):
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    from PySide6.QtSvg import QSvgGenerator

    image = widget.grab().toImage()
    image.setDevicePixelRatio(1)
    if image.isNull() or not image.save(str(path.with_suffix(".png"))):
        raise RuntimeError(f"Failed to capture {path.name}")
    # Preserve Qt clipping, Chinese glyphs, line patterns, and the displayed units
    # across platforms by embedding the original high-DPI rendering losslessly.
    svg = QSvgGenerator()
    svg.setFileName(str(path.with_suffix(".svg")))
    svg.setResolution(300)
    svg.setSize(image.size())
    svg.setViewBox(image.rect())
    pdf = QPdfWriter(str(path.with_suffix(".pdf")))
    pdf.setResolution(300)
    pdf.setPageSize(QPageSize(QSizeF(image.width() * 72 / 300, image.height() * 72 / 300),
                              QPageSize.Point, "", QPageSize.ExactMatch))
    pdf.setPageMargins(QMarginsF(), QPageLayout.Point)
    for target in (svg, pdf):
        with QPainter(target) as painter:
            painter.setRenderHint(QPainter.LosslessImageRendering)
            painter.drawImage(QRectF(0, 0, target.width(), target.height()), image)
    del target, pdf, svg
    # Qt leaves a trailing blank on the font declaration in the SVG header.
    vector = path.with_suffix(".svg")
    vector.write_bytes(b"\n".join(line.rstrip() for line in vector.read_bytes().split(b"\n")))
    print(path.name, image.size(), hashlib.sha256(path.with_suffix(".png").read_bytes()).hexdigest())


@contextmanager
def check_routes(window):
    """Verify the router writes for both interactive wiring and file reload."""
    from module_signal_router import ModuleSignalRouter

    # Start with enabled destinations and no active sources. Let the production
    # router encode and upload into a mock bus, including both output-hold phases.
    bus = Mock()
    bus.read.return_value = bytes.fromhex("40404040")
    router = ModuleSignalRouter(bus)
    with patch.object(window, "_ensure_router", return_value=router):
        yield

    # Check the actual written words, including both board ports. A source and
    # a destination with the same number are distinct endpoints.
    words = [0x40404040] * 32
    for call in bus.write.call_args_list:
        _, address, data, _ = call.args
        words[address] = data
    encoded = b"".join(word.to_bytes(4, "little") for word in words)
    expected = {dst: src for src, dst in DATA_ROUTES}
    expected.update({64+dst: src for src, dst in CONTROL_ROUTES})
    if encoded != bytes(0x40 | expected.get(i, 0) for i in range(128)):
        raise RuntimeError("Unexpected route bytes for the input A to output A example")


def wire_branch(window):
    """Use the editor's actual node factories, port checks and connection events."""
    from PySide6.QtCore import QPointF
    from qt_module import SINGenerator

    view, scene = window.view, window.scene
    view.centerOn(0, 0)
    view.update_border_ports()

    def add(kind, x, y):
        node = view.module_factory[kind](kind, view._alloc_index(kind), QPointF(x, y))
        view._apply_mode_to_node(node)
        scene.addItem(node)
        return node

    def connect(src, dst, color):
        # Choose reproducible colours from the UI palette instead of using object IDs.
        src.line_color = src.COLOR_POOL[color]
        if not scene.create_connection(src, dst):
            raise RuntimeError("Demodulation branch connection rejected")
        return True

    mixer = add("混频器", -339, -54)
    fir = add("FIR滤波器", -113, -54)
    pid = add("PID控制器", 113, -72)
    scaler = add("线性缩放器", 339, -72)
    low = add("布尔值：否", -80, -201)
    with check_routes(window):
        connect(scene.left_ports[0], mixer.in_ports[0], 1)
        acc, trig = SINGenerator.create_sub_modules(
            scene, QPointF(-136, 149), view._alloc_index, lambda a, b: connect(a, b, 15))
        for port in (acc.out_ports[0], trig.out_ports[1]):
            port.line_color = port.COLOR_POOL[18]
        trig.setPos(119, 179)
        connect(trig.out_ports[0], mixer.in_ports[1], 3)
        connect(mixer.out_ports[0], fir.in_ports[0], 1)
        connect(fir.out_ports[0], pid.in_ports[1], 8)
        connect(pid.out_ports[0], scaler.in_ports[0], 5)
        connect(scaler.out_ports[0], scene.right_ports[0], 2)
        connect(low.out_ports[0], pid.in_ports[0], 4)

    return pid


def configure(canvas):
    def stage(*action):
        result = canvas.call(list(action))
        if result["status"] != "local_staged" or result["state"]["serial_open"]:
            raise RuntimeError(f"Unexpected status in offline example: {result['detail']}")

    window = canvas.window
    window.workspace_splitter.setSizes([1162, 420])
    pid = wire_branch(window)
    state = canvas.snapshot()
    if len(state["edges"]) != 8 or state["serial_open"]:
        raise RuntimeError("Unexpected offline canvas")

    # Staging a raw parameter offline does not query the device for derived
    # values. Specify both views using the documented fixed-point conversion.
    gp, gi, gd, leak = 2**16, 2**16, 2**21, 4096
    params = {
        "gain_p": gp, "gain_i": gi, "gain_d": gd, "leak_digit": leak,
        "limit_integral": 20000, "limit_sum": 20000, "enable_auto_reset": True,
        "overall_gain": 20 * math.log10(gp / 2**16),
        "pi_corner": 125e6 * gi / (math.tau * 2**16 * gp),
        "pd_corner": 250e6 * gp / (math.tau * gd),
        "saturation_gain": 20 * math.log10(gi * leak * 256 / 2**32),
        "saturation_turning_frequency": 125e6 / (math.tau * 256 * leak),
    }
    window.mode_combo.setCurrentText("Developer Mode")  # 'leak_digit' is a raw field.
    for name, value in params.items():
        stage("set", "PIDC", name, value)
    window.mode_combo.setCurrentText("Free Mode")
    pid.setSelected(True)
    window._open_param_panel(pid)
    window.set_log_expanded(False)


def print_layout(window):
    """Bend the two board leads around the channel labels for the printed figure."""
    from PySide6.QtGui import QPainterPath

    view, scene = window.view, window.scene
    view.centerOn(0, 0)
    view.update_border_ports()
    for port in scene.left_ports + scene.right_ports:
        port.moveBy(9 if port.port_type == "out" else -9, 0)
    for sign, terminal in ((1, scene.left_ports[0]), (-1, scene.right_ports[0])):
        edge, = terminal.connections
        end = edge.end_port if sign == 1 else edge.start_port
        a, b = terminal.scenePos(), end.scenePos()
        turn = b.x() - sign * 52
        line = QPainterPath(a)
        line.lineTo(a.x(), a.y() + 23)
        line.lineTo(turn, a.y() + 23)
        line.lineTo(turn, b.y())
        line.lineTo(b)
        edge.setPath(line if sign == 1 else line.toReversed())


def render_fir(window, layout, output):
    """Open Fig. 3.1's FIR inspector and compare the preview with driver words."""
    from module import ModuleFIRFilter as FIRDriver
    import qt_filter_designer as filters
    from qt_module import ModuleFIRFilter

    fir, = (item for item in window.scene.items() if isinstance(item, ModuleFIRFilter))
    window.scene.clearSelection()
    fir.setSelected(True)
    window._open_param_panel(fir)
    layout()
    workbench = window.findChild(filters.FIRDesignerWidget).open_expanded_window()
    layout()
    workbench.setFixedSize(990, 616)
    workbench.setFocus()
    editor = workbench._designer
    editor.setStyleSheet(editor.styleSheet().replace("10px", "14px") +
                         "QLabel, QLineEdit, QComboBox, QPushButton { font-size: 15px; }")
    editor._editors["freq_sample"].setText("250MHz")
    editor._editors["freq_pass"].setText("1MHz")
    designs = []
    # Finish on the 10 MHz stopband, 64-tap example shown in the figure.
    for taps, stop_mhz, weight in ((64, 9, 2), (16, 10, 1), (32, 10, 1), (64, 10, 1)):
        editor._editors["freq_stop"].setText(f"{stop_mhz}MHz")
        editor._editors["weight"].setText(str(weight))
        combo = editor._taps_combo
        combo.setCurrentIndex(combo.findData(taps))
        layout()
        specs = editor._collect_specs()
        if specs != dict(freq_sample=250e6, freq_pass=1e6, freq_stop=stop_mhz * 1e6,
                         weight=weight, taps=taps):
            raise RuntimeError("Unexpected filter specifications")
        result = editor.design_result()
        if result is None:
            if taps != 32 or editor._apply_btn.isEnabled():
                raise RuntimeError(editor._status_label.text())
            designs.append({**specs, "rejection": editor._status_label.text()})
            continue
        # Independently run the production driver on a mock bus. The GUI
        # preview uses signed codes, the driver sends 24-bit words.
        bus = Mock()
        FIRDriver(bus, fir.name).design_lowpass(**specs)
        writes = [call.args[1:] for call in bus.write.call_args_list]
        expected = [(i, code & 0xffffff, True) for i, code in enumerate(result["coefficient_words"])]
        expected += [({16: 66, 32: 65, 64: 64}[taps], int(result["normalization"] * 8191), True),
                     (67, taps - 1, False)]
        if writes != expected or not editor._apply_btn.isEnabled():
            raise RuntimeError("FIR preview and driver disagree")
        designs.append({key: result[key] for key in (
            *specs, "coefficient_words", "normalization", "passband_ripple_db",
            "stopband_attenuation_db", "group_delay_seconds")})
    # Print layout only. Keep the last frequency label inside the frame
    # and the two band labels clear of the response curve.
    class AxisFont(filters.QFont):
        def setPointSize(self, size):
            super().setPointSize(9 if size == 6 else size)

    class AxisPainter(filters.QPainter):
        def drawText(self, rect, flags, text):
            if text in ("FP", "FS"):
                rect = rect.translated(0, -18)
            elif text == "dB":
                rect = rect.translated(-17, -2)
            elif text.endswith("Hz"):
                rect = rect.translated(-13 if text == "125MHz" else 0, 4)
            super().drawText(rect, flags, text)

    with patch.object(filters, "QFont", AxisFont), patch.object(filters, "QPainter", AxisPainter):
        save(workbench, output / "frontend_fir")
    return {"response_points": len(result["frequencies_hz"]), "designs": designs}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dclocking", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--wiring", type=Path, help="Save the offline wiring diagram without device parameters")
    cli.add_argument("--fir-report", type=Path, help="Save the FIR preview results for Fig. 3.4")
    args = cli.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    tasks = json.loads((HERE / "agent_offline_eval/tasks.json").read_text(encoding="utf-8"))
    with TemporaryDirectory() as storage:
        root = Path(storage)
        for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                    "TMPDIR", "MPLCONFIGDIR", "CFFIXED_USER_HOME", "XDG_RUNTIME_DIR"):
            os.environ[key] = storage
        os.environ.update(QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="2")
        export_pinned(args.dclocking.resolve(), tasks["source_commit"], root)
        host = QtHost(root)
        from qt_pid_tuning import PIDParamCanvas

        def layout():
            for _ in range(8):
                host.app.processEvents()

        with host.canvas(root / "settings", "frontend-example") as canvas:
            window = canvas.window
            window.left_rail.hide()  # The application navigation is outside the figure.
            window.resize(1582, 810)
            window.show()
            layout()
            configure(canvas)
            layout()
            window.setFocus()
            layout()
            if args.wiring:
                edges = canvas.snapshot()["edges"]
                config = window._build_config_dict()
                config.pop("saved_at")
                # This is a wiring example, not an actuator or filter preset.
                for node in config["nodes"]:
                    del node["direct_params"], node["special_methods"]
                args.wiring.parent.mkdir(parents=True, exist_ok=True)
                args.wiring.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print_layout(window)
            import qt_module

            # Increase the small port labels by one point on paper.
            class NodeFont(qt_module.QFont):
                def setPointSize(self, size):
                    super().setPointSize(9 if size == 8 else size)

            with patch.object(qt_module, "QFont", NodeFont):
                save(window, args.output / "frontend_demod")

            inspector = window.findChild(PIDParamCanvas)
            response = inspector.open_expanded_window()
            layout()
            response.resize(684, 412)
            layout()
            # Print layout only. The native unit label and the top tick
            # overlap. Move the unit down in the margin before capture.
            import qt_pid_tuning

            class PrintPainter(qt_pid_tuning.QPainter):
                def drawText(self, *args):
                    if len(args) == 3 and args[2] == "dB":
                        args = (args[0].translated(0, 13), *args[1:])
                    return super().drawText(*args)

            with patch.object(qt_pid_tuning, "QPainter", PrintPainter):
                save(response._canvas, args.output / "frontend_pid")
            if "pi_corner" not in response._canvas.interactive_handle_positions():
                raise RuntimeError("PI handle was not rendered")
            report = render_fir(window, layout, args.output)
            if args.fir_report:
                report.update(source_commit=tasks["source_commit"], evidence_type="offline_qt_preview")
                args.fir_report.parent.mkdir(parents=True, exist_ok=True)
                args.fir_report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
        if host.violations:
            raise RuntimeError("Unexpected serial access attempt")
        if args.wiring:
            from PySide6.QtWidgets import QFileDialog

            with host.canvas(root / "reload", "frontend-reload") as replay:
                with (patch.object(QFileDialog, "getOpenFileName", return_value=(str(args.wiring), "")),
                      check_routes(replay.window)):
                    replay.window.load_configuration()
                state = replay.snapshot()
                if state["edges"] != edges or state["serial_open"] or host.violations:
                    raise RuntimeError("Unexpected wiring or serial access on reload")


if __name__ == "__main__":
    main()
