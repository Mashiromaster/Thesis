#!/usr/bin/env python3
"""Observe the original Qt application, using a separate evaluation control dock.

The dock accepts tools selected by an external MCP operator. Tool dispatch,
CanvasBridge, graph classes and auto-layout are imported from the specified
engineering checkout. Exact replay is labelled separately from live planning.
No board, serial acknowledgement, LLM response or human trial is simulated.
"""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import time

from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import (QApplication, QComboBox, QDockWidget, QHBoxLayout,
                              QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from judge import digest, judge

HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE/"tasks.json").read_text())


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task", choices=[t["id"] for t in PROTOCOL["tasks"]])
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    sys.path[:0] = [str(source/"FPGA_Agent"), str(source/"python control")]
    from qt_ui_mainwindow import MainWindow
    from qt_module import NodeItem
    from qt_ui_graph import EdgeItem
    from canvas_bridge import CanvasBridge
    from tool_executor import ToolExecutor
    from code_generator import CodeGenerator
    from llm_client import LLMClient
    from agent_core import AgentCore
    from agent_chat_widget import AgentChatWidget

    app = QApplication(sys.argv[:1])
    app.setApplicationName("FPGA Agent Live Evaluation")
    app.setStyle("Fusion")
    window = MainWindow()
    window.setWindowTitle("FPGA Agent — MCP 真实画布实测（离线）")
    bridge = CanvasBridge(window)
    executor = ToolExecutor(bridge, None, CodeGenerator())
    config_path = source/"FPGA_Agent/config.json"
    config = json.loads(config_path.read_text())
    llm = LLMClient.from_config(config)
    llm.timeout = 25
    agent = AgentCore(llm, executor, None, bridge, config)
    chat = AgentChatWidget()
    window.addDockWidget(Qt.RightDockWidgetArea, chat)
    chat.setMinimumWidth(280)

    dock = QDockWidget("MCP 实测控制与原始记录", window)
    widget = QWidget(); layout = QVBoxLayout(widget); dock.setWidget(widget)
    row = QHBoxLayout()
    select = QComboBox(); select.addItems([t["id"] for t in PROTOCOL["tasks"]]); row.addWidget(select)
    if args.task: select.setCurrentText(args.task)
    prepare_button = QPushButton("准备任务"); row.addWidget(prepare_button)
    execute_button = QPushButton("执行工具并验收"); row.addWidget(execute_button)
    replay_button = QPushButton("原样回放两次"); row.addWidget(replay_button)
    native_button = QPushButton("运行原应用 Agent"); row.addWidget(native_button)
    layout.addLayout(row)
    task_label = QLabel("先选择任务并准备。MCP操作与精确回放分开统计。")
    task_label.setWordWrap(True); layout.addWidget(task_label)
    commands = QPlainTextEdit(); commands.setAccessibleName("工具调用 JSON")
    commands.setPlaceholderText('[{"tool":"list_modules","arguments":{"scope":"on_canvas"}}]')
    commands.setMaximumHeight(90); layout.addWidget(commands)
    result_label = QLabel("尚无试验记录"); result_label.setWordWrap(True); layout.addWidget(result_label)
    window.addDockWidget(Qt.BottomDockWidgetArea, dock)

    record = {"active": None, "counter": 0, "native": False}
    layout_calls = {"count": 0}
    original_layout = bridge.auto_layout
    def counted_layout():
        layout_calls["count"] += 1
        return original_layout()
    bridge.auto_layout = counted_layout

    def snapshot():
        nodes = []
        for item in window.scene.items():
            if isinstance(item, NodeItem):
                rect = item.sceneBoundingRect()
                nodes.append({"name": item.name, "component_name": item.component_name,
                    "params": deepcopy(getattr(item, "_params", {})),
                    "scene_rect": [rect.left(), rect.top(), rect.right(), rect.bottom()],
                    "position": [item.pos().x(), item.pos().y()]})
        edges = []
        for edge in window.scene.items():
            if isinstance(edge, EdgeItem):
                sp, ep = edge.start_port, edge.end_port
                edges.append([getattr(getattr(sp, "parent_node", None), "name", "border"), sp.index,
                              getattr(getattr(ep, "parent_node", None), "name", "border"), ep.index])
        return {"nodes": sorted(nodes, key=lambda n: n["name"]), "edges": sorted(edges),
                "serial_open": window.port_ctrl.is_open(), "mode": window.mode_combo.currentText(),
                "layout_call_count": layout_calls["count"]}

    def prepare(actor="codex_mcp", replay=False):
        if agent._worker and agent._worker.isRunning():
            raise RuntimeError("Agent request is still running")
        task = deepcopy(PROTOCOL["tasks"][select.currentIndex()])
        window._clear_canvas()
        if task["id"] == "insert_filter_canvas":
            for component in ("累加器", "三角函数运算器", "PID控制器", "线性缩放器"):
                result = bridge.create_node(component)
                if not result.get("success"): raise RuntimeError(result)
            for src, sp, dst, dp in (("ACCM",0,"TRIG",0),("TRIG",0,"PIDC",1),("PIDC",0,"SCLR",0)):
                result = bridge.create_connection(src,sp,dst,dp)
                if not result.get("success"): raise RuntimeError(result)
            node_map = {n.name:n for n in window.scene.items() if isinstance(n,NodeItem)}
            pairs = [("ACCM","TRIG"),("TRIG","PIDC"),("PIDC","SCLR")]
            window._position_synced_nodes(window._optimize_grid_layout(set(node_map),pairs),node_map)
        layout_calls["count"] = 0
        agent.reset_conversation()
        record["counter"] += 1
        trial_id = f"{record['counter']:02d}_{task['id']}_{actor}"
        folder = output/trial_id; folder.mkdir()
        record["active"] = {"trial_id": trial_id, "task": task, "actor": actor,
            "exact_replay": replay, "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "start": time.monotonic(), "tool_calls": [], "llm_requests": [],
            "initial": snapshot(), "folder": folder, "finished": False}
        write(folder/"initial.json", record["active"]["initial"])
        task_label.setText(task["prompt"])
        result_label.setText(f"{trial_id} 已准备；计时包括 MCP 交互，回放计时另报。")

    original_dispatch = executor.dispatch
    def observed_dispatch(name, arguments):
        started = time.monotonic()
        result = original_dispatch(name, arguments)
        trial = record["active"]
        if trial and not trial["finished"]:
            entry = {"tool": name, "arguments": deepcopy(arguments), "result": json.loads(result),
                     "elapsed_seconds": time.monotonic()-started}
            trial["tool_calls"].append(entry)
            with (trial["folder"]/"tools.jsonl").open("a") as stream:
                stream.write(json.dumps(entry,ensure_ascii=False)+"\n")
        return result
    executor.dispatch = observed_dispatch

    def render_canvas(path):
        nodes = [n for n in window.scene.items() if isinstance(n, NodeItem)]
        rect = QRectF()
        for node in nodes: rect = rect.united(node.sceneBoundingRect())
        if rect.isNull(): rect = QRectF(0,0,600,250)
        rect = rect.adjusted(-50,-50,50,50)
        image = QImage(int(rect.width()*2),int(rect.height()*2),QImage.Format_ARGB32)
        image.fill(Qt.white)
        painter = QPainter(image); painter.setRenderHint(QPainter.Antialiasing)
        window.scene.render(painter,QRectF(0,0,image.width(),image.height()),rect)
        painter.end(); image.save(str(path))

    def finish():
        trial = record["active"]
        if not trial or trial["finished"]: return
        trial["finished"] = True
        final = snapshot()
        verdict = judge(trial["task"],trial["initial"],final,trial["tool_calls"])
        elapsed = time.monotonic()-trial["start"]
        calls = trial["tool_calls"]
        errors = sum(bool(c["result"].get("error")) or c["result"].get("success") is False for c in calls)
        result = {k:v for k,v in trial.items() if k not in ("folder","start","initial","finished")}
        result.update(verdict)
        result.update({"elapsed_seconds": elapsed, "timeout_seconds": PROTOCOL["timeout_seconds"],
            "timed_out": elapsed>PROTOCOL["timeout_seconds"], "human_corrections": 0,
            "tool_error_count": errors, "tool_call_count": len(calls),
            "initial_canvas_hash": digest(trial["initial"]), "final_canvas_hash": digest(final),
            "submission_acknowledged": None, "register_readback_matches": None, "observed_output_matches": None,
            "acceptance_level": "canvas_correct"})
        write(trial["folder"]/"final.json",final)
        write(trial["folder"]/"result.json",result)
        render_canvas(trial["folder"]/"canvas.png")
        result_label.setText(f"{trial['trial_id']}：画布 {'PASS' if verdict['canvas_correct'] else 'FAIL'}；{len(calls)} 次工具，{errors} 项工具错误；{elapsed:.3f} s。记录已保存。")
        window.view.center_on_nodes()

    def execute():
        if not record["active"] or record["active"]["finished"]: return
        try:
            plan = json.loads(commands.toPlainText())
            for call in plan: executor.dispatch(call["tool"],call.get("arguments",{}))
            record["plan"] = deepcopy(plan)
            finish()
        except Exception as exc:
            result_label.setText(f"工具批次错误：{exc}")
            record["active"]["batch_error"] = str(exc)
            finish()

    def replay():
        if not record.get("plan"): return
        for _ in range(2):
            prepare("exact_tool_replay",True)
            for call in record["plan"]: executor.dispatch(call["tool"],call.get("arguments",{}))
            finish()

    def native():
        prepare("original_deepseek_agent")
        cfg = json.loads(config_path.read_text())
        client = LLMClient.from_config(cfg); client.timeout = 25
        original_chat = client.chat
        def observed_chat(messages,tools=None):
            trial = record["active"]; start = time.monotonic()
            entry = {"model":client.model,"temperature":client.temperature,"messages":deepcopy(messages)}
            try:
                response = original_chat(messages,tools); entry["response"] = response
                return response
            except Exception as exc:
                entry["error"] = str(exc)
                raise
            finally:
                entry["elapsed_seconds"] = time.monotonic()-start
                trial["llm_requests"].append(entry)
                write(trial["folder"]/"llm_requests.json",trial["llm_requests"])
        client.chat = observed_chat; agent._llm = client
        text = record["active"]["task"]["prompt"]
        chat.add_user_message(text); agent.send_message(text)

    prepare_button.clicked.connect(lambda:prepare())
    execute_button.clicked.connect(execute)
    replay_button.clicked.connect(replay)
    native_button.clicked.connect(native)
    agent.response_ready.connect(chat.add_assistant_message)
    agent.response_ready.connect(lambda _text:finish())
    agent.error_occurred.connect(chat.add_system_message)
    agent.error_occurred.connect(lambda _text:finish())
    agent.thinking_started.connect(lambda:chat.set_thinking(True))
    agent.thinking_stopped.connect(lambda:chat.set_thinking(False))
    agent.tool_executed.connect(lambda name,args,result:chat.add_tool_call(name,args,result))
    chat.user_message_submitted.connect(agent.send_message)
    packages = {}
    for package in ("PySide6","numpy","scipy","pyserial","requests"):
        packages[package] = importlib.metadata.version(package)
    files = list((source/"FPGA_Agent").glob("*.py"))+list((source/"python control").glob("*.py"))
    write(output/"manifest.json",{"source_commit":subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip(),
        "source_files_sha256":{str(f.relative_to(source)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
        "python":sys.version,"packages":packages,"protocol_sha256":hashlib.sha256((HERE/"tasks.json").read_bytes()).hexdigest(),
        "model_configuration":{k:config.get("llm",{}).get(k) for k in ("endpoint","model","temperature","max_tokens")},
        "scope":"Real Qt objects imported from the source tree pinned by file hashes; offline canvas only. Separate MCP operator, exact replay and original application model actors. No human manual-GUI trials."})
    write(output/"protocol.json",PROTOCOL)
    window.resize(1680,1000); window.show()
    chat.add_system_message("离线实测：原应用模型与 Codex/MCP 分开记样本；设备各项不评分。")
    QTimer.singleShot(0,lambda:result_label.setText("实测界面已就绪，等待 MCP 操作。"))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
