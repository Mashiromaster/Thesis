#!/usr/bin/env python3
"""Check the real layout adapter with chains, disconnected graphs and feedback."""

import argparse
import json
import os
from pathlib import Path
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    sys.path[:0] = [str(args.source/"FPGA_Agent"),str(args.source/"python control")]
    from PySide6.QtWidgets import QApplication
    from qt_ui_mainwindow import MainWindow
    from canvas_bridge import CanvasBridge
    from qt_module import NodeItem
    app = QApplication([])
    window = MainWindow()
    bridge = CanvasBridge(window)
    cases = [
        ("empty",[],[]),
        ("chain",["累加器","三角函数运算器","线性缩放器"],[("ACCM",0,"TRIG",0),("TRIG",0,"SCLR",0)]),
        ("disconnected",["累加器","PID控制器","FIR滤波器"],[]),
        ("feedback",["累加器","三角函数运算器","PID控制器"],[("ACCM",0,"TRIG",0),("TRIG",0,"PIDC",1),("PIDC",0,"ACCM",0)]),
    ]
    results = []
    for name,components,edges in cases:
        window._clear_canvas()
        for component in components: assert bridge.create_node(component)["success"]
        for edge in edges: assert bridge.create_connection(*edge)["success"]
        before = sorted(bridge.list_connections(),key=lambda e:json.dumps(e,sort_keys=True))
        result = bridge.auto_layout()
        assert result["success"], result
        after = sorted(bridge.list_connections(),key=lambda e:json.dumps(e,sort_keys=True))
        assert before == after, "Layout changed wiring"
        nodes = [n for n in window.scene.items() if isinstance(n,NodeItem)]
        assert len(nodes) == len(components)
        for i,node in enumerate(nodes):
            for other in nodes[i+1:]:
                assert not node.sceneBoundingRect().intersects(other.sceneBoundingRect()), "Nodes overlap"
        results.append({"case":name,"passed":True,"node_count":len(nodes),"edge_count":len(edges)})
    output = Path(__file__).resolve().parents[1]/"reports/agent_layout_regression.json"
    output.write_text(json.dumps({"passed":True,"source":str(args.source),"cases":results},ensure_ascii=False,indent=2)+"\n")
    print("Real Qt layout regression:",len(results),"passed")
    window.close(); app.quit()


if __name__ == "__main__": main()
