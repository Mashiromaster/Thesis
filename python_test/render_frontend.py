"""Render the actual DClocking front end offline from the pinned Git revision.

Run with the DClocking Python environment:
    python -B python_test/render_frontend.py /path/to/DClocking --output /tmp/qt-figures

The offline gateway stages a four-node subset of pdh_internal with illustrative
PID settings. No model, serial connection, or optical data is involved.
SVG and PDF contain the same high-resolution screen capture as the PNG.
"""
import argparse
import hashlib
import json
import math
import os
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_offline_eval.host import QtHost, export_pinned

HERE = Path(__file__).resolve().parent
POSITIONS = {"FIRF": (-120, 117), "FIR2": (-120, -124), "PIDC": (120, 99), "PDHS": (120, -102)}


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


def configure(canvas, goal):
    def stage(*action):
        result = canvas.call(list(action))
        if result["status"] != "local_staged" or result["state"]["serial_open"]:
            raise RuntimeError(f"Unexpected status in offline example: {result['detail']}")

    window = canvas.window
    for name, kind in goal["add_nodes"].items():
        if name in POSITIONS:
            stage("create", kind)
    nodes = {item.name: item for item in window.scene.items() if isinstance(item, canvas.host.node)}
    for name, node in nodes.items():
        node.setPos(*POSITIONS[name])
        # The stock UI allocates colours using transient object addresses.
        # Use fixed entries of the same palette solely for reproducible printing.
        start = {"FIRF": 5, "FIR2": 1, "PIDC": 3, "PDHS": 15}[name]
        for port in node.out_ports:
            port.line_color = port.COLOR_POOL[start + port.index]
    edges = [e for e in goal["add_edges"] if e[0] in nodes and e[2] in nodes]
    for edge in edges:
        stage("connect", *edge)
    if len(edges) != 3 or sorted(edges) != canvas.snapshot()["edges"]:
        raise RuntimeError("Unexpected PDH connections")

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
    pid = nodes["PIDC"]
    pid.setSelected(True)
    window._open_param_panel(pid)
    window.set_log_expanded(False)
    window.workspace_splitter.setSizes([775, 420])
    window.view.scale_factor = 1.12
    window.view.scale(1.12, 1.12)
    window.view.centerOn(0, 0)
    window.view.update_border_ports()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dclocking", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    tasks = json.loads((HERE / "agent_offline_eval/tasks.json").read_text(encoding="utf-8"))
    goal = next(t["goal"] for t in tasks["tasks"] if t["id"] == "pdh_internal")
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
            window.resize(1260, 799)
            window.show()
            layout()
            configure(canvas, goal)
            layout()
            window.setFocus()
            layout()
            save(window, args.output / "frontend_pdh")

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
        if host.violations:
            raise RuntimeError("Unexpected serial access attempt")


if __name__ == "__main__":
    main()
