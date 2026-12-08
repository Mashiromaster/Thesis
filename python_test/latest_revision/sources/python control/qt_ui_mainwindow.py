import json
import sys
from collections import deque
from datetime import datetime
import module as hw_module_defs

from PySide6.QtCore import Qt, QPointF, QObject, Signal, QSettings, QEvent, QTimer
from PySide6.QtGui import QTextCursor, QAction
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QSplitter,
    QPushButton,
    QComboBox,
    QFileDialog,
    QMessageBox,
    QLabel,
    QScrollArea,
    QFrame,
    QPlainTextEdit,
    QToolButton,
    QLineEdit,
    QTabWidget,
    QDockWidget,
)
from PySide6.QtSerialPort import QSerialPort

from qt_filter_designer import FIRDesignerWidget, IIRDesignerWidget
from qt_general_state_machine import GeneralStateMachineWindow
from qt_console import ConsoleBar
from qt_pid_tuning import PIDParamCanvas
from qt_pdh_designer import PDHDesignerWidget
from qt_pdh_experiment import PDHExperimentWorkbench
from FPGA_Agent.pdh_experiment import ExperimentProfile, WaveformTrace, validate_parameters
from qt_module import (
    NodeItem,
    ModulePID,
    ModuleAccumulator,
    ModuleScaler,
    ModuleFIRFilter,
    ModuleIIRFilter,
    ModuleSCLOFSM,
    ModulePDHFSM,
    ModuleGeneralStateMachine,
    ModuleLinerTransformer,
    ParamDialog,
    SpecialMethodDialog,
    set_param_apply_handler,
    set_param_open_handler,
)
from qt_Port import Port
from qt_ui_graph import NodeSignals, BorderPort, EdgeItem, DiagramScene, DiagramView, ComponentPalette
from qt_custom_composite import (
    CustomCompositeDetailsWidget,
    CustomCompositeLibrary,
    CustomCompositeNode,
    CustomCompositeWorkbench,
)
from qt_oscilloscope_workbench import OscilloscopeWorkbench
from qt_ui_theme import UiColors, apply_application_theme, fixed_font_family
from qt_workspace_tabs import WorkspaceTabWidget
from qt_ui_utils import (
    ensure_port_methods,
    border_port_index,
    resolve_port_number,
    resolve_node_port_from_number,
    node_name_to_component,
)
import port_numbers as pn

PLATFORM_WINDOW_TITLE = "北京大学&长三角光电科学研究院 智能集成光学控制平台系统"
PDH_EDITABLE_KEYS = (
    "threshold_signal_scan", "time_scan", "threshold_signal_lock", "time_lock",
    "coef_scan", "coef_lock",
)
PDH_LEGACY_PARAM_ALIASES = {
    "thre_sig_lock": "threshold_signal_lock",
    "thre_sig_scan": "threshold_signal_scan",
}


class _StreamProxy(QObject):
    text_written = Signal(str)

    def __init__(self, target_stream):
        super().__init__()
        self._target_stream = target_stream

    def write(self, text):
        if text is None:
            return
        chunk = str(text)
        if not chunk:
            return
        self.text_written.emit(chunk)
        if self._target_stream is not None:
            self._target_stream.write(chunk)

    def flush(self):
        if self._target_stream is not None:
            self._target_stream.flush()


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings=None,
        custom_composite_path=None,
        experiment_repository_path=None,
    ):
        super().__init__()
        self._settings = settings or QSettings("DClocking", "PrecisionWorkstation")
        self._last_log_height = 160
        self._agent_dock = None
        self._agent_action = None
        self.setWindowTitle(PLATFORM_WINDOW_TITLE)
        self.resize(1600, 900)
        self.setMinimumSize(1120, 680)

        self._route_queue = deque()
        self._route_sending = False
        self.route_send_delay_ms = 80

        self.comboBox = QComboBox()
        self.mode_combo = QComboBox()
        self.mode_combo.setFixedWidth(142)
        self.mode_combo.addItems(["Free Mode", "Developer Mode"])
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        self.comboBox.setMinimumWidth(190)

        self.connect_btn = QPushButton("连接设备")
        self.connect_btn.setProperty("variant", "primary")
        self.connect_btn.setMinimumWidth(98)
        self.init_btn = QPushButton("初始化")
        self.init_btn.setMinimumWidth(74)
        self.save_cfg_btn = QPushButton("保存配置")
        self.load_cfg_btn = QPushButton("加载配置")
        self.clear_btn = QPushButton("清空画布")
        self.custom_composite_btn = QPushButton("自定义组合工作台")
        self.custom_composite_btn.setObjectName("custom_composite_workbench_button")
        self.custom_composite_btn.setAccessibleName("打开自定义组合模块工作台")
        self.custom_composite_btn.setToolTip("创建、编辑和保存用户自定义黑盒组合模块")
        self._serial_was_open = False
        self.connect_btn.pressed.connect(self._capture_serial_state)
        serial_bar = QWidget(self)
        serial_bar.setObjectName("command_bar")
        serial_bar.setFixedHeight(64)
        serial_layout = QHBoxLayout(serial_bar)
        serial_layout.setContentsMargins(18, 10, 18, 10)
        serial_layout.setSpacing(10)
        context = QLabel("DEVICE / MODE")
        context.setProperty("role", "eyebrow")
        serial_layout.addWidget(context)
        serial_layout.addWidget(self.comboBox)
        serial_layout.addWidget(self.mode_combo)
        serial_layout.addWidget(self.connect_btn)
        serial_layout.addWidget(self.init_btn)
        serial_layout.addStretch()
        serial_layout.addWidget(self.save_cfg_btn)
        serial_layout.addWidget(self.load_cfg_btn)
        serial_layout.addWidget(self.clear_btn)
        serial_layout.addWidget(self.custom_composite_btn)
        self.agent_toggle_btn = QToolButton(self)
        self.agent_toggle_btn.setObjectName("agent_toggle_button")
        self.agent_toggle_btn.setText("AI Agent")
        self.agent_toggle_btn.setToolTip("显示或隐藏 FPGA Agent")
        self.agent_toggle_btn.setCheckable(True)
        self.agent_toggle_btn.hide()
        serial_layout.addWidget(self.agent_toggle_btn)

        self.serial_port = QSerialPort(self)
        self.port_ctrl = Port(self, self.serial_port)
        self.port_ctrl.scan_ports(force_update=True)
        ensure_port_methods()
        self.router = None

        self.signals = NodeSignals()
        self.signals.connection_created.connect(self.run_business_logic)
        self.signals.connection_removed.connect(self.handle_connection_removed)

        self.scene = DiagramScene(self.signals)
        self.view = DiagramView(self.scene)
        self.view.setObjectName("canvas_frame")
        self.view.node_removed.connect(self._handle_node_removed)
        self.palette = ComponentPalette()
        self.custom_composite_library = CustomCompositeLibrary(custom_composite_path, parent=self)
        self._custom_composite_workbench = None
        self._experiment_repository_path = experiment_repository_path
        self._experiment_workbench = None
        self._oscilloscope_workbench = None
        self.view.set_custom_composite_provider(self.custom_composite_library.get)
        self.custom_composite_library.changed.connect(self._refresh_custom_composite_palette)
        self._refresh_custom_composite_palette()
        self._param_panels = {}
        self._gfsm_windows = {}
        self._pdh_designers = {}
        self._pdh_write_receipts = {}
        self._build_side_panel()
        self._build_log_panel()
        self._setup_log_redirect()
        self._on_mode_changed(self.mode_combo.currentText())

        self.save_cfg_btn.clicked.connect(self.save_configuration)
        self.load_cfg_btn.clicked.connect(self.load_configuration)
        self.clear_btn.clicked.connect(self.confirm_clear_canvas)
        self.custom_composite_btn.clicked.connect(self.open_custom_composite_workbench)
        self.connect_btn.clicked.connect(
            lambda: QTimer.singleShot(0, self._refresh_connection_presentation)
        )

        self._build_workstation_shell(serial_bar)
        apply_application_theme(self)
        self._restore_ui_state()
        self._refresh_ui_status()

        # Keep parameter routing scoped to this scene.  The global hook remains
        # as a compatibility fallback for legacy callers, but must not decide
        # which MainWindow owns a node when more than one window has existed.
        self.scene.param_open_handler = self._open_module_workspace
        self.scene.param_apply_handler = self._apply_param_to_hardware
        set_param_apply_handler(self._apply_param_to_hardware)
        set_param_open_handler(self._open_module_workspace)

    def _open_module_workspace(self, node):
        if isinstance(node, ModulePDHFSM):
            return self._open_pdh_designer(node) is not None
        return self._open_param_panel(node)

    def open_pdh_workbench(self):
        """Reuse the one PDHS instance; creating its local node sends no command."""
        node = next((item for item in self.scene.items() if isinstance(item, ModulePDHFSM)), None)
        if node is None:
            node = ModulePDHFSM("PDH状态机", 0, self.view.mapToScene(self.view.viewport().rect().center()))
            self.view._used_indices.setdefault("PDH状态机", set()).add(0)
            self.view._apply_mode_to_node(node)
            self.scene.addItem(node)
        return self._open_pdh_designer(node)

    def pdh_experiment_snapshot(self, node):
        """Read local graph facts only. Shared by the operator UI and Agent.

        A serial connection and command-register readback are not proof of a
        downloaded route, a running FSM, or a stable optical lock.
        """
        routes, issues = {}, []
        edges = [item for item in self.scene.items() if isinstance(item, EdgeItem)]

        def describe(port):
            parent = getattr(port, "parent_node", None)
            if parent is None:
                return ("输入通道" if port.port_type == "out" else "输出通道") + chr(65+port.index)
            names = parent.outputs_display_name if port.port_type == "out" else parent.inputs_display_name
            return f"{parent.display_name} / {names[port.index]}"

        for index, key in ((0, "signal"), (1, "scan")):
            incoming = [e for e in edges if e.end_port is node.in_ports[index]]
            routes[key] = "；".join(describe(e.start_port) for e in incoming) or "尚未连接"
            if len(incoming) != 1:
                issues.append(("判锁输入" if index == 0 else "扫描同步") + "必须连接一个有效来源")
        for index, key in ((0, "pid"), (2, "scan_control")):
            outgoing = [e for e in edges if e.start_port is node.out_ports[index]]
            routes[key] = "；".join(describe(e.end_port) for e in outgoing) or "尚未连接"
            if not outgoing:
                issues.append(("PID 控制" if index == 0 else "扫描控制") + "尚未连接下游模块")
            for edge in outgoing:
                target = getattr(edge.end_port, "parent_node", None)
                if index == 0:
                    if not isinstance(target, ModulePID) or edge.end_port.index != 0:
                        issues.append("PID 控制需连接 PID 的复位输入")
                    elif not target.get_params().get("enable_auto_reset"):
                        issues.append(f"{target.display_name} 未启用自动控制，可能忽略状态机指令")
                elif not isinstance(target, ModuleAccumulator) or edge.end_port.index not in (2, 3):
                    issues.append("扫描控制需连接扫描累加器的暂停或复位输入，并核对实际作用")
                elif edge.end_port.index == 2 and not target.get_params().get("enable_auto_reset"):
                    issues.append(f"{target.display_name} 的复位控制未使能")
        widget = self._pdh_designers.get(id(node))
        saved = getattr(node, "_pdh_experiment_bundle", {})
        profile = widget.profile.to_dict() if isinstance(widget, PDHExperimentWorkbench) else saved.get("profile", ExperimentProfile().to_dict())
        parameters = node.get_params()
        baseline = widget.baseline_parameters() if widget is not None else {}
        same_values = bool(baseline) and all(parameters.get(key) == value for key, value in baseline.items())
        source = (widget._source_label if same_values and not widget._conflict_message
                  else "本地缓存，当前值未核对设备")
        return {"connected": self._pdh_device_connected(), "profile": profile,
                "parameters": parameters, "parameter_source": source,
                "routes": routes, "topology_issues": issues,
                "runtime_state": "unknown", "hardware_state_available": False,
                "connection_evidence": "local_graph_only", "optical_lock": "unverified"}

    def _update_pdh_context(self, node, widget):
        if node.scene() is self.scene:
            widget.set_context(self.pdh_experiment_snapshot(node))

    def _locate_pdh_signal(self, node, role):
        if node.scene() is not self.scene:
            return
        self.workspace_tabs.show_home()
        self.scene.clearSelection()
        node.setSelected(True)
        for edge in [i for i in self.scene.items() if isinstance(i, EdgeItem)]:
            related = ((role == "signal" and edge.end_port is node.in_ports[0])
                       or (role == "scan" and edge.end_port is node.in_ports[1])
                       or (role == "error" and edge.start_port is node.out_ports[0]))
            if related:
                for port in (edge.start_port, edge.end_port):
                    owner = getattr(port, "parent_node", None)
                    if owner is not None:
                        owner.setSelected(True)
        self.view.centerOn(node)

    def _stage_pdh_experiment_local(self, node, widget, changes):
        if self._pdh_device_connected() or not self._pdh_node_is_current(node, widget):
            widget.set_apply_result(False, "设备已连接或模块已移除；未保存到本地画布")
            return
        self._validate_pdh_inspector_params(node, changes)
        self._stage_pdh_local_params(node, changes)
        widget.set_parameters(node.get_params(), "仅本地配置 · 未写入 FPGA")
        widget.operation_feedback.setText("草稿已保存到本地画布；保存配置可复用，未写入 FPGA。")

    def _capture_pdh_scope_snapshot(self, widget):
        scope = self._oscilloscope_workbench
        if not widget.scope_mapping_confirmed.isChecked():
            widget.operation_feedback.setText("请先确认 CH1 对应此判锁输入且使用相同内部信号码，不能把任意采集通道当作判锁信号。")
            return
        observation = scope.pdh_snapshot() if scope is not None else None
        if observation is None:
            widget.operation_feedback.setText("尚无可分析的单次采集快照。请完成采集并确认设备采样率，不能拼接不同采集批次。")
            return
        try:
            trace = WaveformTrace(tuple(observation["time_s"]), tuple(observation["values"]),
                                  observation["source"], observation["label"])
            widget.set_trace(trace)
            widget.operation_feedback.setText("已取得单通道快照；不是连续遥测，Legacy UDP 无包序号，不能证明采样无丢包。")
        except ValueError as exc:
            widget.operation_feedback.setText(f"快照不可用于判据分析：{exc}")

    def _record_pdh_experiment(self, widget, report):
        workbench = self.open_experiment_workbench()
        path = workbench.create_record("PDH-" + widget.profile.name)
        if path is None:
            return
        workbench.editor.setPlainText(report)
        if workbench.save_document():
            widget.operation_feedback.setText(f"实验记录已保存：{path.name}")

    def _refresh_custom_composite_palette(self):
        self.palette.set_custom_composites(self.custom_composite_library.definitions())

    def open_custom_composite_workbench(self):
        if self._custom_composite_workbench is None:
            self._custom_composite_workbench = CustomCompositeWorkbench(
                self.custom_composite_library,
                parent=self,
            )
        self.open_workspace_window(
            "custom-composite-workbench",
            "自定义组合模块",
            self._custom_composite_workbench,
            source=self,
        )
        return self._custom_composite_workbench

    def open_experiment_workbench(self):
        if self._experiment_workbench is None:
            # Keep optional tool imports out of the main startup path.  A
            # platform-specific workbench failure must never prevent the FPGA
            # console from opening on Windows.
            from qt_experiment_workbench import ExperimentWorkbench

            self._experiment_workbench = ExperimentWorkbench(
                settings=self._settings,
                default_root=self._experiment_repository_path,
                parent=self,
            )
        self.open_workspace_window(
            "experiment-workbench",
            "实验记录",
            self._experiment_workbench,
            source=self,
        )
        return self._experiment_workbench

    def open_oscilloscope_workbench(self):
        if self._oscilloscope_workbench is None:
            self._oscilloscope_workbench = OscilloscopeWorkbench(
                settings=self._settings,
                parent=self,
            )
        self.open_workspace_window(
            "oscilloscope-workbench",
            "实时示波器",
            self._oscilloscope_workbench,
            source=self,
        )
        return self._oscilloscope_workbench

    def open_workspace_window(self, key, title, widget, source=None):
        """Open a tool as a main-window tab, or focus its detached window."""
        if source is not None and source is not self and not self.workspace_tabs.contains_source(source):
            return False
        self.workspace_tabs.open_workspace(key, title, widget, source=source)
        return True

    def _build_workstation_shell(self, command_bar):
        main_widget = QWidget(self)
        main_widget.setObjectName("workstation_shell")
        root_layout = QHBoxLayout(main_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.left_rail = QWidget(main_widget)
        self.left_rail.setObjectName("left_rail")
        self.left_rail.setFixedWidth(64)
        rail_layout = QVBoxLayout(self.left_rail)
        rail_layout.setContentsMargins(8, 16, 8, 14)
        rail_layout.setSpacing(8)
        brand = QLabel("DC", self.left_rail)
        brand.setAlignment(Qt.AlignCenter)
        brand.setStyleSheet("color: white; font-weight: 800; font-size: 17px;")
        rail_layout.addWidget(brand)
        rail_layout.addSpacing(18)

        def add_rail_button(text, tooltip, checked=False):
            button = QToolButton(self.left_rail)
            button.setText(text)
            button.setToolTip(tooltip)
            button.setAccessibleName(tooltip)
            button.setProperty("rail", True)
            button.setCheckable(True)
            button.setAutoExclusive(False)
            button.setChecked(checked)
            rail_layout.addWidget(button)
            return button

        self.design_rail_btn = add_rail_button("◇", "画布设计", True)
        self.param_rail_btn = add_rail_button("▤", "参数检查器")
        self.config_rail_btn = add_rail_button("▣", "加载配置")
        self.config_rail_btn.setCheckable(False)
        self.experiment_rail_btn = add_rail_button("✎", "打开实验记录工作台")
        self.experiment_rail_btn.setObjectName("experiment_workbench_rail_button")
        self.experiment_rail_btn.setCheckable(False)
        self.oscilloscope_rail_btn = add_rail_button("∿", "打开实时示波器工作台")
        self.oscilloscope_rail_btn.setObjectName("oscilloscope_workbench_rail_button")
        self.oscilloscope_rail_btn.setCheckable(False)
        self.pdh_rail_btn = add_rail_button("PDH", "打开 PDH 实验工作台")
        self.pdh_rail_btn.setObjectName("pdh_experiment_rail_button")
        self.pdh_rail_btn.setCheckable(False)
        self.log_rail_btn = add_rail_button("⌁", "运行日志")
        rail_layout.addStretch()
        self.settings_rail_btn = add_rail_button("⚙", "Agent 设置")
        self.settings_rail_btn.hide()

        self.design_rail_btn.clicked.connect(self._focus_canvas_workspace)
        self.param_rail_btn.clicked.connect(self._focus_inspector)
        self.config_rail_btn.clicked.connect(self.load_configuration)
        self.experiment_rail_btn.clicked.connect(self.open_experiment_workbench)
        self.oscilloscope_rail_btn.clicked.connect(self.open_oscilloscope_workbench)
        self.pdh_rail_btn.clicked.connect(self.open_pdh_workbench)
        self.log_rail_btn.clicked.connect(
            lambda: self.set_log_expanded(not self.is_log_expanded())
        )
        self.settings_rail_btn.clicked.connect(self.open_agent_settings)

        body = QWidget(main_widget)
        body.setObjectName("main_console_workspace")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        body_layout.addWidget(command_bar)

        self.workspace_splitter = QSplitter(Qt.Horizontal, body)
        self.workspace_splitter.setObjectName("workspace_splitter")
        self.workspace_splitter.setChildrenCollapsible(False)
        self.workspace_splitter.addWidget(self.view)
        self.workspace_splitter.addWidget(self.side_panel)
        self.workspace_splitter.setStretchFactor(0, 1)
        self.workspace_splitter.setStretchFactor(1, 0)
        self.workspace_splitter.setSizes([1180, 320])

        self.content_splitter = QSplitter(Qt.Vertical, body)
        self.content_splitter.setObjectName("content_splitter")
        self.content_splitter.setChildrenCollapsible(False)
        self.content_splitter.addWidget(self.workspace_splitter)
        self.content_splitter.addWidget(self.log_panel)
        self.content_splitter.setStretchFactor(0, 1)
        self.content_splitter.setStretchFactor(1, 0)
        body_layout.addWidget(self.content_splitter, 1)

        self._build_status_bar(body_layout)
        self.workspace_tabs = WorkspaceTabWidget(main_widget)
        self.workspace_tabs.add_home_tab(body, "主控制台")
        self.workspace_tabs.currentChanged.connect(self._sync_workspace_navigation)

        root_layout.addWidget(self.left_rail)
        root_layout.addWidget(self.workspace_tabs, 1)
        self.setCentralWidget(main_widget)

        self.agent_fab = QToolButton(self.view.viewport())
        self.agent_fab.setObjectName("agent_fab")
        self.agent_fab.setText("AI")
        self.agent_fab.setToolTip("显示或隐藏 FPGA Agent")
        self.agent_fab.setAccessibleName("显示或隐藏 FPGA Agent")
        self.agent_fab.setCheckable(True)
        self.agent_fab.setProperty("variant", "primary")
        self.agent_fab.setFixedSize(44, 44)
        self.agent_fab.hide()
        self.view.viewport().installEventFilter(self)
        QTimer.singleShot(0, self, self._position_agent_fab)

    def _focus_canvas_workspace(self):
        self.workspace_tabs.show_home()
        self.view.setFocus(Qt.OtherFocusReason)

    def _sync_workspace_navigation(self, index):
        is_home = self.workspace_tabs.widget(index) is getattr(
            self.workspace_tabs, "_home_page", None
        )
        self.design_rail_btn.setChecked(is_home)

    def _build_status_bar(self, body_layout):
        self.status_panel = QFrame(self)
        self.status_panel.setObjectName("status_bar")
        self.status_panel.setFixedHeight(34)
        layout = QHBoxLayout(self.status_panel)
        layout.setContentsMargins(14, 0, 10, 0)
        layout.setSpacing(12)
        self.device_status_label = QLabel("● 设备离线", self.status_panel)
        self.device_status_label.setObjectName("device_status")
        self.mode_status_label = QLabel("FREE MODE", self.status_panel)
        self.route_status_label = QLabel("0 routes", self.status_panel)
        for label in (
            self.device_status_label,
            self.mode_status_label,
            self.route_status_label,
        ):
            label.setStyleSheet(
                f'font-family: "{fixed_font_family()}"; font-size: 10px;'
            )
            layout.addWidget(label)
        layout.addStretch()
        self.log_toggle_btn = QToolButton(self.status_panel)
        self.log_toggle_btn.setText("日志 ▴")
        self.log_toggle_btn.setToolTip("展开运行日志")
        self.log_toggle_btn.setCheckable(True)
        self.log_toggle_btn.clicked.connect(self.set_log_expanded)
        layout.addWidget(self.log_toggle_btn)
        body_layout.addWidget(self.status_panel)

    def _focus_inspector(self):
        self.workspace_tabs.show_home()
        self.side_panel.show()
        self.inspector_tabs.setCurrentIndex(1)
        selected_node = next(
            (
                item
                for item in self.scene.selectedItems()
                if isinstance(item, NodeItem)
            ),
            None,
        )
        if selected_node is not None:
            self._open_param_panel(selected_node)
        else:
            self.param_scroll.setFocus(Qt.OtherFocusReason)

    def _position_agent_fab(self):
        if not hasattr(self, "agent_fab"):
            return
        viewport = self.view.viewport()
        margin = 18
        self.agent_fab.move(
            max(margin, viewport.width() - self.agent_fab.width() - margin),
            max(margin, viewport.height() - self.agent_fab.height() - margin),
        )
        self.agent_fab.raise_()

    def eventFilter(self, watched, event):
        if watched is getattr(self.view, "viewport", lambda: None)() and event.type() in (
            QEvent.Resize,
            QEvent.Show,
        ):
            QTimer.singleShot(0, self, self._position_agent_fab)
        return super().eventFilter(watched, event)

    def set_log_expanded(self, expanded):
        expanded = bool(expanded)
        self._log_expanded = expanded
        if expanded:
            self.log_panel.show()
            total = max(1, self.content_splitter.height())
            log_height = min(max(120, self._last_log_height), max(120, total // 2))
            self.content_splitter.setSizes([max(1, total - log_height), log_height])
        else:
            sizes = self.content_splitter.sizes()
            if len(sizes) > 1 and sizes[1] > 20:
                self._last_log_height = sizes[1]
            self.log_panel.hide()
            self.content_splitter.setSizes([max(1, self.content_splitter.height()), 0])
        self.log_toggle_btn.setChecked(expanded)
        self.log_toggle_btn.setText("日志 ▾" if expanded else "日志 ▴")
        self.log_rail_btn.setChecked(expanded)

    def is_log_expanded(self):
        return bool(getattr(self, "_log_expanded", False))

    def register_agent_dock(self, dock):
        if not isinstance(dock, QDockWidget):
            raise TypeError("Agent panel must be a QDockWidget")
        self._agent_dock = dock
        dock.setObjectName(dock.objectName() or "agent_dock")
        dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        dock.hide()

        action = QAction("AI Agent", self)
        action.setCheckable(True)
        action.toggled.connect(dock.setVisible)
        dock.visibilityChanged.connect(action.setChecked)
        self._agent_action = action
        self.agent_toggle_btn.setDefaultAction(action)
        self.agent_fab.setDefaultAction(action)
        self.agent_toggle_btn.setText("AI Agent")
        self.agent_fab.setText("AI")
        self.agent_toggle_btn.show()
        self.agent_fab.show()
        self.settings_rail_btn.show()
        saved_state = self._settings.value("window/agent_main_state")
        if saved_state:
            self.restoreState(saved_state)
        preferred_width = int(self._settings.value("window/agent_width", 340))
        self.resizeDocks([dock], [max(320, preferred_width)], Qt.Horizontal)
        should_show = self._settings.value(
            "window/agent_visible", False, type=bool
        )
        action.setChecked(should_show)
        self._position_agent_fab()
        return action

    def open_agent_settings(self):
        if self._agent_dock is not None and hasattr(self._agent_dock, "open_settings"):
            self._agent_dock.open_settings()
            return
        self._append_log_text("[ui] Agent 设置仅在集成入口中可用\n")

    def _refresh_ui_status(self):
        connected = self.serial_port.isOpen()
        self.device_status_label.setText("● 设备在线" if connected else "● 设备离线")
        color = UiColors.STATUS_OK if connected else UiColors.TEXT_MUTED
        self.device_status_label.setStyleSheet(
            f'color: {color}; font-family: "{fixed_font_family()}"; font-size: 10px;'
        )
        developer = self.mode_combo.currentText() == "Developer Mode"
        self.mode_status_label.setText("DEVELOPER MODE" if developer else "FREE MODE")
        route_count = sum(isinstance(item, EdgeItem) for item in self.scene.items())
        self.route_status_label.setText(f"{route_count} routes")
        for node in self.scene.items():
            widget = self._pdh_designers.get(id(node))
            if isinstance(widget, PDHExperimentWorkbench):
                self._update_pdh_context(node, widget)

    def _refresh_connection_presentation(self):
        if not self._serial_was_open and not self.serial_port.isOpen():
            self._report_error("[serial] unable to open serial port")
        if self.connect_btn.text() == "连接":
            self.connect_btn.setText("连接设备")
        self._refresh_ui_status()

    def _capture_serial_state(self):
        self._serial_was_open = self.serial_port.isOpen()

    def _save_ui_state(self):
        self._settings.setValue("window/geometry", self.saveGeometry())
        self._settings.setValue("window/workspace_splitter", self.workspace_splitter.saveState())
        self._settings.setValue("window/content_splitter", self.content_splitter.saveState())
        self._settings.setValue("window/log_expanded", self.is_log_expanded())
        self._settings.setValue("window/log_height", self._last_log_height)
        if self._agent_dock is not None:
            self._settings.setValue("window/agent_main_state", self.saveState())
            self._settings.setValue("window/agent_visible", self._agent_dock.isVisible())
            self._settings.setValue("window/agent_width", self._agent_dock.width())
        self._settings.sync()

    def _restore_ui_state(self):
        geometry = self._settings.value("window/geometry")
        if geometry:
            self.restoreGeometry(geometry)
        splitter = self._settings.value("window/workspace_splitter")
        if splitter:
            self.workspace_splitter.restoreState(splitter)
        content_splitter = self._settings.value("window/content_splitter")
        if content_splitter:
            self.content_splitter.restoreState(content_splitter)
        self._last_log_height = int(
            self._settings.value("window/log_height", self._last_log_height)
        )
        expanded = self._settings.value("window/log_expanded", False, type=bool)
        self.set_log_expanded(expanded)

    def _build_log_panel(self):
        self.log_panel = QFrame(self)
        self.log_panel.setObjectName("log_panel")
        self.log_panel.setFrameShape(QFrame.StyledPanel)
        self.log_panel.setMinimumHeight(110)

        layout = QVBoxLayout(self.log_panel)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        title = QLabel("运行日志 / CONSOLE")
        title.setProperty("role", "sectionTitle")
        layout.addWidget(title)

        self.log_output = QPlainTextEdit(self.log_panel)
        self.log_output.setReadOnly(True)
        self.log_output.setObjectName("log_output")
        self.log_output.setStyleSheet(
            f'font-family: "{fixed_font_family()}"; font-size: 11px;'
        )
        self.log_output.document().setMaximumBlockCount(300)
        layout.addWidget(self.log_output, stretch=1)

        self.console_bar = ConsoleBar(
            lambda: self.port_ctrl.qt_serial,
            self._console_namespace,
            parent=self.log_panel,
        )
        layout.addWidget(self.console_bar)

    def _console_namespace(self):
        """Names visible in the Python console, refreshed before every command."""
        hw = self.port_ctrl.hw_controller
        namespace = {name: value for name, value in vars(pn).items() if name.isupper()}
        namespace.update({"window": self, "hw": hw, "module": hw_module_defs})
        if hw.is_initialized():
            # Same names as env.py: router, pid, gfsm, bus_inst, ...
            namespace.update({name: value for name, value in vars(hw).items() if value is not None})
        return namespace

    def _setup_log_redirect(self):
        self._stdout_origin = sys.stdout
        self._stderr_origin = sys.stderr

        self._stdout_proxy = _StreamProxy(self._stdout_origin)
        self._stderr_proxy = _StreamProxy(self._stderr_origin)
        self._stdout_proxy.text_written.connect(self._append_log_text)
        self._stderr_proxy.text_written.connect(self._append_error_text)

        sys.stdout = self._stdout_proxy
        sys.stderr = self._stderr_proxy

    def _restore_log_redirect(self):
        if getattr(self, "_stdout_origin", None) is not None and sys.stdout is getattr(self, "_stdout_proxy", None):
            sys.stdout = self._stdout_origin
        if getattr(self, "_stderr_origin", None) is not None and sys.stderr is getattr(self, "_stderr_proxy", None):
            sys.stderr = self._stderr_origin

    def _append_log_text(self, text):
        if not text:
            return
        cursor = self.log_output.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        self.log_output.setTextCursor(cursor)
        self.log_output.ensureCursorVisible()

    def _append_error_text(self, text):
        self._append_log_text(text)
        if text and str(text).strip():
            self.set_log_expanded(True)

    def _report_error(self, text):
        message = str(text)
        if not message.endswith("\n"):
            message += "\n"
        self._append_error_text(message)

    def _report_config_error(self, text):
        message = str(text)
        if hasattr(self, "_config_load_errors"):
            self._config_load_errors.append(message)
        self._report_error(message)

    def closeEvent(self, event):
        if self._experiment_workbench is not None:
            if not self._experiment_workbench.close_from_parent():
                event.ignore()
                return
        if self._oscilloscope_workbench is not None:
            self._oscilloscope_workbench.shutdown()
        if hasattr(self, "workspace_tabs"):
            self.workspace_tabs.shutdown()
        self._save_ui_state()
        self._restore_log_redirect()
        super().closeEvent(event)

    def _build_side_panel(self):
        self.side_panel = QWidget()
        self.side_panel.setObjectName("inspector_panel")
        self.side_panel.setMinimumWidth(278)
        self.side_panel.setMaximumWidth(420)
        side_layout = QVBoxLayout(self.side_panel)
        side_layout.setContentsMargins(14, 14, 14, 12)
        side_layout.setSpacing(10)

        inspector_label = QLabel("INSPECTOR")
        inspector_label.setProperty("role", "eyebrow")
        side_layout.addWidget(inspector_label)

        tabs = QTabWidget(self.side_panel)
        tabs.setObjectName("inspector_tabs")

        module_col = QWidget(tabs)
        module_layout = QVBoxLayout(module_col)
        module_layout.setContentsMargins(0, 0, 0, 0)
        module_layout.setSpacing(8)
        palette_title = QLabel("模块库")
        palette_title.setProperty("role", "sectionTitle")
        module_layout.addWidget(palette_title)
        self.palette_search = QLineEdit(module_col)
        self.palette_search.setObjectName("palette_search")
        self.palette_search.setPlaceholderText("搜索模块…")
        self.palette_search.setClearButtonEnabled(True)
        self.palette_search.textChanged.connect(self.palette.filter_items)
        module_layout.addWidget(self.palette_search)
        module_layout.addWidget(self.palette, stretch=1)

        param_col = QWidget(tabs)
        param_layout_root = QVBoxLayout(param_col)
        param_layout_root.setContentsMargins(0, 0, 0, 0)
        param_layout_root.setSpacing(6)

        header_row = QHBoxLayout()
        param_title = QLabel("选中模块参数")
        param_title.setProperty("role", "sectionTitle")
        clear_btn = QPushButton("清空")
        clear_btn.setFixedWidth(60)
        clear_btn.clicked.connect(self._clear_param_panels)
        header_row.addWidget(param_title)
        header_row.addStretch()
        header_row.addWidget(clear_btn)
        param_layout_root.addLayout(header_row)

        self.param_scroll = QScrollArea()
        self.param_scroll.setWidgetResizable(True)
        self.param_container = QWidget()
        self.param_layout = QVBoxLayout(self.param_container)
        self.param_layout.setContentsMargins(0, 0, 0, 0)
        self.param_layout.setSpacing(8)
        self.param_layout.addStretch()
        self.param_scroll.setWidget(self.param_container)
        param_layout_root.addWidget(self.param_scroll, stretch=1)

        tabs.addTab(module_col, "模块")
        tabs.addTab(param_col, "参数")
        side_layout.addWidget(tabs, stretch=1)
        self.inspector_tabs = tabs

    def _scroll_to_panel(self, panel_widget):
        def activate_panel():
            if panel_widget.parent() is None:
                return
            self.param_layout.activate()
            scrollbar = self.param_scroll.verticalScrollBar()
            target = max(0, panel_widget.y() - 8)
            scrollbar.setValue(target)
            if (
                panel_widget.findChild(FIRDesignerWidget, "fir_designer_widget") is not None
                or panel_widget.findChild(IIRDesignerWidget, "iir_designer_widget") is not None
            ):
                panel_widget.setFocus(Qt.OtherFocusReason)
                return
            editor = panel_widget.findChild(QLineEdit)
            if editor is not None:
                editor.setFocus(Qt.OtherFocusReason)

        QTimer.singleShot(0, activate_panel)

    def _close_param_panel(self, panel_key):
        panel = self._param_panels.pop(panel_key, None)
        if panel is None:
            return
        panel.setParent(None)
        panel.deleteLater()

    def _handle_node_removed(self, node):
        panel_key = f"{node.name}@{node.component_name}:{node.index}"
        panel = self._param_panels.get(panel_key)
        if panel is not None and getattr(panel, "_parameter_node", None) is node:
            self._close_param_panel(panel_key)
        if isinstance(node, ModulePDHFSM):
            designer = self._pdh_designers.pop(id(node), None)
            self._pdh_write_receipts.pop(id(node), None)
            if designer is not None:
                self.workspace_tabs.close_workspace(f"pdh-designer:{id(node)}")
                designer.deleteLater()

    def _clear_param_panels(self):
        for key in list(self._param_panels.keys()):
            self._close_param_panel(key)

    def _open_gfsm_window(self, node):
        window = self._gfsm_windows.get(node.name)
        if window is None:
            window = GeneralStateMachineWindow(
                lambda index=node.index: self.port_ctrl.get_hw_module("GFSM", index),
                title=node.display_name,
                parent=self,
            )
            window.destroyed.connect(lambda *_, key=node.name: self._gfsm_windows.pop(key, None))
            self._gfsm_windows[node.name] = window
        elif not window._dirty:
            window.reload()
        window.show()
        window.raise_()
        window.activateWindow()
        return True

    def _clear_pdh_designers(self):
        for node_id, designer in list(self._pdh_designers.items()):
            self.workspace_tabs.close_workspace(f"pdh-designer:{node_id}")
            designer.deleteLater()
        self._pdh_designers.clear()
        self._pdh_write_receipts.clear()

    def _open_param_panel(self, node):
        if node is None:
            return False
        if isinstance(node, ModuleGeneralStateMachine):
            return self._open_gfsm_window(node)

        if hasattr(self, "workspace_tabs"):
            self.workspace_tabs.show_home()
        self.side_panel.show()

        refreshed_from_device = self._refresh_node_params_from_device(
            node,
            update_panel=not isinstance(node, (ModuleFIRFilter, ModuleIIRFilter)),
        )
        pdh_source = self._pdh_parameter_source(refreshed_from_device) if isinstance(node, ModulePDHFSM) else None

        schema = node.param_schema() if hasattr(node, "param_schema") else []
        special_methods = node.special_methods_schema() if hasattr(node, "special_methods_schema") else []
        if not schema and not special_methods and not isinstance(node, CustomCompositeNode):
            return False

        self.inspector_tabs.setCurrentIndex(1)

        panel_key = f"{node.name}@{node.component_name}:{node.index}"
        existing = self._param_panels.get(panel_key)
        if existing is not None and getattr(existing, "_parameter_node", None) is not node:
            self._close_param_panel(panel_key)
            existing = None
        if existing is not None:
            if not isinstance(node, (ModuleFIRFilter, ModuleIIRFilter)):
                self._update_panel_from_node(existing, node)
            if pdh_source is not None:
                existing._pdh_parameter_source = pdh_source
                source_badge = getattr(existing, "_pdh_source_badge", None)
                if source_badge is not None:
                    source_badge.setText(pdh_source)
                editor = getattr(existing, "_param_widget", None)
                if editor is not None:
                    editor.setEnabled(bool(refreshed_from_device) or not self._pdh_device_connected())
            self._scroll_to_panel(existing)
            return True

        card = QFrame(self.param_container)
        card._parameter_node = node
        card.setFrameShape(QFrame.StyledPanel)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.setSpacing(6)

        title_row = QHBoxLayout()
        title = QLabel(f"{node.display_name} 参数")
        close_btn = QPushButton("关闭")
        close_btn.setFixedWidth(60)
        close_btn.clicked.connect(lambda _=False, k=panel_key: self._close_param_panel(k))
        title_row.addWidget(title)
        title_row.addStretch()
        if isinstance(node, ModulePDHFSM):
            refresh_btn = QPushButton("读取设备参数", card)
            refresh_btn.setObjectName("pdh_inspector_refresh_button")
            refresh_btn.setToolTip("重新读取 FPGA 参数；失败写入的显示值不能作为已生效值")
            refresh_btn.clicked.connect(
                lambda _checked=False, pdh_node=node, panel=card:
                self._refresh_pdh_inspector_panel(pdh_node, panel)
            )
            title_row.addWidget(refresh_btn)
            designer_btn = QPushButton("↗ PDH 实验工作台", card)
            designer_btn.setObjectName("pdh_designer_open_button")
            designer_btn.setAccessibleName(f"打开{node.display_name}参数设计工作台")
            designer_btn.setToolTip("在可拖出的标签页中查看入锁、失锁和自动阈值规则")
            designer_btn.clicked.connect(
                lambda _checked=False, pdh_node=node: self._open_pdh_designer(pdh_node)
            )
            title_row.addWidget(designer_btn)
        title_row.addWidget(close_btn)
        card_layout.addLayout(title_row)

        if pdh_source is not None:
            source_badge = QLabel(pdh_source, card)
            source_badge.setObjectName("pdh_parameter_source")
            source_badge.setWordWrap(True)
            source_badge.setToolTip("这是参数来源，不代表 PDH 内部状态或实时测量")
            card_layout.addWidget(source_badge)
            rule_hint = QLabel(
                "入锁：信号连续低于阈值；失锁：信号连续高于阈值。滚动调参结束后才写入。", card
            )
            rule_hint.setObjectName("pdh_inspector_rule_hint")
            rule_hint.setWordWrap(True)
            card_layout.addWidget(rule_hint)
            card._pdh_source_badge = source_badge
            card._pdh_parameter_source = pdh_source

        if isinstance(node, CustomCompositeNode):
            details_widget = CustomCompositeDetailsWidget(node, parent=card)
            card_layout.addWidget(details_widget)
            card._custom_details_widget = details_widget

        if schema:
            companion_widget_factory = None
            if isinstance(node, ModulePID):
                companion_widget_factory = lambda dialog_parent: PIDParamCanvas(dialog_parent)

            apply_callback = node.set_params
            if isinstance(node, ModulePDHFSM):
                # Keep the familiar Inspector editor, but do not let its generic
                # dialog claim a committed value when the board write failed.
                apply_callback = (
                    lambda params, pdh_node=node, panel=card:
                    self._apply_pdh_inspector_params(pdh_node, panel, params)
                )

            param_widget = ParamDialog(
                schema,
                node.get_params(),
                parent=self,
                apply_callback=apply_callback,
                companion_widget_factory=companion_widget_factory,
                defer_rolling_apply=isinstance(node, ModulePDHFSM),
            )
            param_widget.setWindowFlags(Qt.Widget)
            card_layout.addWidget(param_widget)
            card._param_widget = param_widget
            if pdh_source is not None:
                param_widget.setEnabled(bool(refreshed_from_device) or not self._pdh_device_connected())
            if isinstance(node, ModulePID):
                pid_canvas = param_widget.findChild(PIDParamCanvas)
                if pid_canvas is not None:
                    pid_canvas.setProperty(
                        "workspaceTitle", f"{node.display_name} · 实时响应"
                    )

        if special_methods:
            if isinstance(node, ModuleFIRFilter):
                special_widget = FIRDesignerWidget(
                    parent=self,
                    apply_callback=node.apply_special_method,
                    initial_values=getattr(node, "_special_method_args", {}),
                )
            elif isinstance(node, ModuleIIRFilter):
                special_widget = IIRDesignerWidget(
                    parent=self,
                    apply_callback=node.apply_special_method,
                    initial_values=getattr(node, "_special_method_args", {}),
                )
            else:
                special_widget = SpecialMethodDialog(
                    special_methods,
                    parent=self,
                    apply_callback=node.apply_special_method,
                    initial_values=getattr(node, "_special_method_args", {}),
                )
            special_widget.setWindowFlags(Qt.Widget)
            if isinstance(node, (ModuleFIRFilter, ModuleIIRFilter)):
                special_widget.setProperty(
                    "workspaceTitle", f"{node.display_name} · 滤波器设计"
                )
            card_layout.addWidget(special_widget)
            card._special_widget = special_widget

        insert_pos = max(0, self.param_layout.count() - 1)
        self.param_layout.insertWidget(insert_pos, card)
        self._param_panels[panel_key] = card
        self._scroll_to_panel(card)
        return True

    def _update_panel_from_node(self, panel_card, node):
        param_widget = getattr(panel_card, "_param_widget", None)
        if param_widget is not None:
            param_widget.set_values(node.get_params())

    def _pdh_device_connected(self):
        return bool(self.serial_port.isOpen())

    def _pdh_parameter_source(self, refreshed_from_device):
        if refreshed_from_device:
            return "设备参数已读取 · 内部状态未回读"
        if self._pdh_device_connected():
            return "设备参数读取失败 · 当前显示本地配置"
        return "设备离线 · 本地配置（未读取）"

    def _open_pdh_designer(self, node):
        if not isinstance(node, ModulePDHFSM) or node.scene() is not self.scene:
            return None
        designer = self._pdh_designers.get(id(node))
        if designer is None:
            designer = PDHExperimentWorkbench(parent=self)
            designer.context_requested.connect(lambda n=node, w=designer: self._update_pdh_context(n, w))
            designer.locate_requested.connect(lambda role, n=node: self._locate_pdh_signal(n, role))
            designer.scope_requested.connect(self.open_oscilloscope_workbench)
            designer.scope_snapshot_requested.connect(lambda w=designer: self._capture_pdh_scope_snapshot(w))
            designer.local_stage_requested.connect(lambda changes, n=node, w=designer: self._stage_pdh_experiment_local(n, w, changes))
            designer.record_requested.connect(lambda report, w=designer: self._record_pdh_experiment(w, report))
            designer.apply_requested.connect(
                lambda changes, pdh_node=node, widget=designer:
                self._apply_pdh_designer_changes(pdh_node, widget, changes)
            )
            designer.command_requested.connect(
                lambda command, pdh_node=node, widget=designer:
                self._send_pdh_control_request(pdh_node, widget, command)
            )
            designer.refresh_requested.connect(
                lambda pdh_node=node, widget=designer:
                self._refresh_pdh_designer(pdh_node, widget)
            )
            panel_key = f"{node.name}@{node.component_name}:{node.index}"
            panel = self._param_panels.get(panel_key)
            source = getattr(panel, "_pdh_parameter_source", self._pdh_parameter_source(False))
            if panel is None and self._pdh_device_connected():
                source = self._pdh_parameter_source(self._refresh_node_params_from_device(node))
            designer.set_parameters(node.get_params(), source_label=source)
            self._pdh_designers[id(node)] = designer
            saved = getattr(node, "_pdh_experiment_bundle", None)
            if saved:
                try:
                    designer.import_bundle(saved)
                except ValueError as exc:
                    designer.operation_feedback.setText(f"实验方案未载入：{exc}；原始模块参数保持不变。")
        else:
            refreshed = self._refresh_node_params_from_device(node) if self._pdh_device_connected() else False
            source = self._pdh_parameter_source(refreshed)
            current = node.get_params()
            pending = designer.staged_parameters()
            if pending:
                if not self._pdh_config_matches_baseline(node, designer) or source not in designer.source_badge.text():
                    designer.mark_conflict(
                        "节点配置或设备参数来源已改变；旧预览不能直接应用"
                    )
            else:
                designer.set_parameters(current, source_label=source)
        self.open_workspace_window(
            f"pdh-designer:{id(node)}",
            f"{node.display_name} · PDH 实验",
            designer,
            source=self,
        )
        self._update_pdh_context(node, designer)
        return designer

    def _pdh_node_is_current(self, node, designer):
        return (
            isinstance(node, ModulePDHFSM)
            and node.scene() is self.scene
            and self._pdh_designers.get(id(node)) is designer
        )

    def _pdh_config_matches_baseline(self, node, designer):
        baseline = designer.baseline_parameters()
        current = node.get_params()
        return all(current.get(key) == baseline.get(key) for key in PDH_EDITABLE_KEYS)

    def _pdh_preflight(self, node, designer):
        # A local zero/default cache is not a verified board configuration.
        if not self._refresh_node_params_from_device(node):
            designer.mark_conflict("发送前设备参数回读失败；待应用预览已保留")
            return False
        if "设备参数已读取" not in designer.source_badge.text():
            designer.mark_conflict("当前预览建立在本地未读配置上；请刷新参数后再操作")
            return False
        if not self._pdh_config_matches_baseline(node, designer):
            designer.mark_conflict("设备参数与预览基线不一致；请刷新后核对")
            return False
        return True

    def _set_pdh_inspector_unconfirmed(self, panel):
        panel._pdh_parameter_source = "写入未确认 · 显示值可能不是 FPGA 实际参数；请读取设备参数"
        badge = getattr(panel, "_pdh_source_badge", None)
        if badge is not None:
            badge.setText(panel._pdh_parameter_source)
        editor = getattr(panel, "_param_widget", None)
        if editor is not None:
            editor.setEnabled(False)

    def _refresh_pdh_inspector_panel(self, node, panel):
        if not isinstance(node, ModulePDHFSM) or node.scene() is not self.scene:
            return False
        refreshed = self._refresh_node_params_from_device(node)
        panel._pdh_parameter_source = self._pdh_parameter_source(refreshed)
        badge = getattr(panel, "_pdh_source_badge", None)
        if badge is not None:
            badge.setText(panel._pdh_parameter_source)
        editor = getattr(panel, "_param_widget", None)
        if editor is not None:
            editor.setEnabled(bool(refreshed) or not self._pdh_device_connected())
        return refreshed

    def _apply_pdh_inspector_params(self, node, panel, params):
        """Verify a raw Inspector edit without changing its legacy register route."""
        if not self._pdh_device_connected():
            # The previous Inspector could stage offline configuration for the
            # normal Save Configuration flow. Keep that capability explicit:
            # update only this node's local cache, never the serial writer.
            self._validate_pdh_inspector_params(node, params)
            self._stage_pdh_local_params(node, params)
            self._update_panel_from_node(panel, node)
            panel._pdh_parameter_source = "设备离线 · 仅本地配置已更新，未写入 FPGA"
            badge = getattr(panel, "_pdh_source_badge", None)
            if badge is not None:
                badge.setText(panel._pdh_parameter_source)
            designer = self._pdh_designers.get(id(node))
            if designer is not None:
                if not self._pdh_config_matches_baseline(node, designer):
                    designer.mark_conflict("本地配置已在参数面板更改；旧预览已保留，请刷新后核对")
                elif "pc_cmd" in params:
                    designer.update_command_value(node.get_params()["pc_cmd"])
            return
        panel._pdh_write_attempted = False
        panel._pdh_preflight_read = False
        try:
            self._write_and_confirm_pdh_inspector_params(node, panel, params)
        except Exception as exc:
            if panel._pdh_write_attempted:
                self._set_pdh_inspector_unconfirmed(panel)
            elif panel._pdh_preflight_read:
                panel._pdh_parameter_source = (
                    "设备参数已读取 · 本次未写入 FPGA；配置已变化，请核对后重试"
                )
                badge = getattr(panel, "_pdh_source_badge", None)
                if badge is not None:
                    badge.setText(panel._pdh_parameter_source)
                editor = getattr(panel, "_param_widget", None)
                if editor is not None:
                    editor.setEnabled(True)
            else:
                panel._pdh_parameter_source = f"未写入 FPGA · {exc}；请读取设备参数"
                badge = getattr(panel, "_pdh_source_badge", None)
                if badge is not None:
                    badge.setText(panel._pdh_parameter_source)
                editor = getattr(panel, "_param_widget", None)
                if editor is not None:
                    editor.setEnabled(False)
            raise

    def _validate_pdh_inspector_params(self, node, params):
        if not isinstance(node, ModulePDHFSM) or node.scene() is not self.scene:
            raise RuntimeError("模块已移除；参数未写入 FPGA")
        if not isinstance(params, dict) or not params:
            raise RuntimeError("没有可写入的参数")
        fields = self._schema_field_map(node)
        for key, value in params.items():
            field = fields.get(key)
            if field is None or type(value) is not int:
                raise RuntimeError(f"未知或无效参数：{key}")
            if value < field.get("min", value) or value > field.get("max", value):
                raise RuntimeError(f"参数 {key} 超出允许范围")
        return fields

    def _stage_pdh_local_params(self, node, canonical_params):
        """Stage a savable local draft, including legacy cache aliases."""
        node._params.update(canonical_params)
        for legacy_key, canonical_key in PDH_LEGACY_PARAM_ALIASES.items():
            if canonical_key in canonical_params:
                node._params[legacy_key] = canonical_params[canonical_key]

    def _normalize_pdh_saved_params(self, node, saved_params):
        fields = self._schema_field_map(node)
        allowed = set(fields) | set(PDH_LEGACY_PARAM_ALIASES)
        unknown = set(saved_params) - allowed
        if unknown:
            raise RuntimeError("未知 PDH 配置参数：" + ", ".join(sorted(unknown)))
        canonical = {key: value for key, value in saved_params.items() if key in fields}
        for legacy_key, canonical_key in PDH_LEGACY_PARAM_ALIASES.items():
            if canonical_key not in canonical and legacy_key in saved_params:
                canonical[canonical_key] = saved_params[legacy_key]
        # File restoration is not a hardware write: preserve historical uint32
        # timings, while new writes keep the existing int31 safety limit.
        return validate_parameters(canonical, for_write=False)

    def _write_and_confirm_pdh_inspector_params(self, node, panel, params):
        fields = self._validate_pdh_inspector_params(node, params)

        source = getattr(panel, "_pdh_parameter_source", "")
        if "设备参数已读取" not in source:
            raise RuntimeError("当前面板仍是本地配置；请重新打开并读取设备参数")
        baseline = node.get_params()
        if not self._refresh_node_params_from_device(node, update_panel=False):
            raise RuntimeError("写入前设备参数回读失败；请重新打开参数面板")
        panel._pdh_preflight_read = True
        actual_before = node.get_params()
        if any(actual_before.get(key) != baseline.get(key) for key in fields):
            self._update_panel_from_node(panel, node)
            raise RuntimeError("设备参数已变化；面板已刷新，请重新核对后写入")

        panel._pdh_write_attempted = True
        self._pdh_write_receipts[id(node)] = False
        node.set_params(params)
        if not self._pdh_write_receipts.get(id(node)):
            raise RuntimeError("参数发送失败；可能部分寄存器已变更，请刷新参数")
        if not self._refresh_node_params_from_device(node):
            raise RuntimeError("参数回读失败，不能确认 FPGA 已应用；请刷新参数")
        actual_after = node.get_params()
        mismatched = [key for key, value in params.items() if actual_after.get(key) != value]
        if mismatched:
            raise RuntimeError("回读值与请求不一致：" + ", ".join(mismatched))
        designer = self._pdh_designers.get(id(node))
        if designer is not None:
            if not self._pdh_config_matches_baseline(node, designer):
                designer.mark_conflict("右侧参数面板已更改设备配置；旧预览已保留，请刷新后核对")
            elif "pc_cmd" in actual_after:
                designer.update_command_value(actual_after["pc_cmd"])
        panel._pdh_parameter_source = self._pdh_parameter_source(True)
        badge = getattr(panel, "_pdh_source_badge", None)
        if badge is not None:
            badge.setText(panel._pdh_parameter_source)

    def _refresh_pdh_designer(self, node, designer):
        if not self._pdh_node_is_current(node, designer):
            return False
        if self._pdh_device_connected():
            if not self._refresh_node_params_from_device(node):
                designer.mark_conflict("设备参数回读失败；旧预览仍保留")
                return False
            source = self._pdh_parameter_source(True)
        else:
            source = self._pdh_parameter_source(False)
        if isinstance(designer, PDHExperimentWorkbench):
            designer.accept_refresh(node.get_params(), source)
            self._update_pdh_context(node, designer)
        else:
            designer.set_parameters(node.get_params(), source_label=source)
        return True

    def _apply_pdh_designer_changes(self, node, designer, changes):
        if not self._pdh_node_is_current(node, designer):
            return False
        if not self._pdh_device_connected():
            designer.set_apply_result(False, "设备离线，未写入 FPGA")
            return False
        if not isinstance(changes, dict) or not changes:
            designer.set_apply_result(False, "没有待应用的参数")
            return False
        editable = set(PDH_EDITABLE_KEYS)
        fields = self._schema_field_map(node)
        for key, value in changes.items():
            field = fields.get(key)
            if key not in editable or field is None or not isinstance(value, int):
                designer.set_apply_result(False, f"未知或无效参数：{key}")
                return False
            if value < field.get("min", value) or value > field.get("max", value):
                designer.set_apply_result(False, f"{key} 超出当前界面可安全读写的范围")
                return False

        if not self._pdh_preflight(node, designer):
            return False

        # Reuse the existing parameter writer. A callback alone is not proof
        # that the FPGA accepted a value: confirm the selected registers by readback.
        try:
            self._pdh_write_receipts[id(node)] = False
            node.set_params(changes)
            if not self._pdh_write_receipts.get(id(node)):
                designer.mark_conflict("参数发送失败；部分寄存器可能已变更，请刷新参数")
                return False
            if not self._refresh_node_params_from_device(node):
                designer.mark_conflict("参数回读失败；不能确认 FPGA 已应用")
                return False
            actual = node.get_params()
            mismatched = [key for key, value in changes.items() if actual.get(key) != value]
            if mismatched:
                designer.mark_conflict(f"回读值与请求不一致：{', '.join(mismatched)}")
                return False
            source = self._pdh_parameter_source(True)
            designer.set_parameters(actual, source_label=source)
            designer.set_apply_result(True, "所选寄存器回读一致；PDH 实际运行状态仍未知。", readback_confirmed=True)
            return True
        except Exception as exc:
            designer.set_apply_result(False, f"写入或回读异常：{exc}")
            self._report_error(f"[PDH] 参数应用异常：{exc}")
            return False

    def _send_pdh_control_request(self, node, designer, command):
        if not self._pdh_node_is_current(node, designer):
            return False
        if command not in (0, 1, 2):
            designer.command_request_feedback.setText("不支持的控制请求；设备未写入。")
            return False
        if not self._pdh_device_connected():
            designer.command_request_feedback.setText("设备离线，控制请求未写入 FPGA。")
            return False
        if not self._pdh_preflight(node, designer):
            designer.command_request_feedback.setText("设备参数待核对，控制请求未发送。")
            return False
        current_command = node.get_params().get("pc_cmd")
        if command in (1, 2) and current_command != 0:
            designer.command_request_feedback.setText(
                f"启动需 00→{command:02b} 边沿；设备当前请求码是 {current_command}，本次未发送。"
            )
            return False
        try:
            self._pdh_write_receipts[id(node)] = False
            node.set_params({"pc_cmd": command})
            if not self._pdh_write_receipts.get(id(node)):
                designer.command_request_feedback.setText(
                    "控制请求发送失败；实际状态未知，请刷新设备参数。"
                )
                designer.mark_conflict("控制请求发送失败，设备参数来源待核对")
                return False
            if not self._refresh_node_params_from_device(node):
                designer.command_request_feedback.setText("控制请求未能回读；实际状态未知。")
                return False
            if node.get_params().get("pc_cmd") != command:
                designer.command_request_feedback.setText("控制请求回读不一致；实际状态未知。")
                return False
            designer.command_request_feedback.setText(
                f"请求码 {command:02b} 已发送且回读一致；是否触发启动边沿及 PDH 当前状态仍未知。"
            )
            designer.update_command_value(command)
            return True
        except Exception as exc:
            designer.command_request_feedback.setText(f"控制请求异常：{exc}；实际状态未知。")
            self._report_error(f"[PDH] 控制请求异常：{exc}")
            return False

    def _refresh_node_params_from_device(self, node, update_panel=True):
        if node is None:
            return False

        module_type, module_index = self._resolve_module_identity(node)
        if module_type is None:
            return False

        hw_module = self.port_ctrl.get_hw_module(module_type, module_index)
        if hw_module is None:
            return False

        schema_fields = getattr(node, "schema", None) or []
        field_map = self._schema_field_map(node)
        refreshed = {}
        read_errors = []

        for key, width in self._direct_param_specs(module_type).items():
            try:
                value = self.port_ctrl.read_module_value(
                    hw_module, key, retries=4
                )
                refreshed[key] = self._decode_direct_value(value, width, field_map.get(key))
            except Exception as exc:
                read_errors.append(f"{key}: {exc}")
                print(f"[param] refresh aborted {node.name}: {read_errors[0]}")
                return False

        for field in schema_fields:
            if not isinstance(field, dict):
                continue
            key = field.get("key")
            if not key or key in refreshed:
                continue

            try:
                value = self.port_ctrl.read_module_value(
                    hw_module, key, use_readv=True, retries=4
                )
                if field.get("type") == "bool" or field.get("ui_control") in {"flip_toggle", "flip_pulse"}:
                    value = bool(value)
                refreshed[key] = value
            except Exception as exc:
                read_errors.append(f"{key}: {exc}")
                print(f"[param] refresh aborted {node.name}: {read_errors[0]}")
                return False

        if not refreshed:
            if read_errors:
                print(f"[param] refresh skipped {node.name}: {read_errors[0]}")
            return False

        if hasattr(node, "_params"):
            node._params.update(refreshed)

        panel_key = f"{node.name}@{node.component_name}:{node.index}"
        panel = self._param_panels.get(panel_key)
        if update_panel and panel is not None:
            self._update_panel_from_node(panel, node)

        if read_errors:
            print(f"[param] partial refresh {node.name}: {len(read_errors)} field(s) skipped")
        return True

    def _on_mode_changed(self, text):
        developer_mode = text == "Developer Mode"
        self.scene.set_developer_mode(developer_mode)
        for item in self.scene.items():
            if isinstance(item, NodeItem) and hasattr(item, "free_mode"):
                item.free_mode = not developer_mode
        if hasattr(self, "mode_status_label"):
            self._refresh_ui_status()

    def _port_ref_for_name_index(self, node_name, port_idx, role, node_map):
        if node_name.startswith("Border_out_") and node_name not in ("Border_out_HIGH", "Border_out_LOW"):
            idx = border_port_index(node_name, "Border_out_")
            if idx is not None and role == "out":
                return self.scene.left_ports[idx]
        if node_name.startswith("Border_in_"):
            idx = border_port_index(node_name, "Border_in_")
            if idx is not None and role == "in":
                return self.scene.right_ports[idx]
        if node_name == "Border_out_HIGH" and role == "out":
            return self.scene.constant_out_ports[0]
        if node_name == "Border_out_LOW" and role == "out":
            return self.scene.constant_out_ports[1]

        node = node_map.get(node_name)
        if node is None:
            return None
        if role == "out" and 0 <= port_idx < len(node.out_ports):
            return node.out_ports[port_idx]
        if role == "in" and 0 <= port_idx < len(node.in_ports):
            return node.in_ports[port_idx]
        return None

    def _optimize_grid_layout(self, required_nodes, internal_edges):
        if not required_nodes:
            return {}

        adjacency = {name: set() for name in required_nodes}
        predecessors = {name: set() for name in required_nodes}
        for src_name, dst_name in internal_edges:
            if src_name in required_nodes and dst_name in required_nodes and dst_name not in adjacency[src_name]:
                adjacency[src_name].add(dst_name)
                predecessors[dst_name].add(src_name)

        index = 0
        stack = []
        on_stack = set()
        indices = {}
        lowlink = {}
        components = []

        def strong_connect(node_name):
            nonlocal index
            indices[node_name] = index
            lowlink[node_name] = index
            index += 1
            stack.append(node_name)
            on_stack.add(node_name)

            for nxt in adjacency[node_name]:
                if nxt not in indices:
                    strong_connect(nxt)
                    lowlink[node_name] = min(lowlink[node_name], lowlink[nxt])
                elif nxt in on_stack:
                    lowlink[node_name] = min(lowlink[node_name], indices[nxt])

            if lowlink[node_name] == indices[node_name]:
                comp = []
                while stack:
                    w = stack.pop()
                    on_stack.remove(w)
                    comp.append(w)
                    if w == node_name:
                        break
                components.append(sorted(comp))

        for name in sorted(required_nodes):
            if name not in indices:
                strong_connect(name)

        node_to_comp = {}
        for cid, comp_nodes in enumerate(components):
            for n in comp_nodes:
                node_to_comp[n] = cid

        comp_adj = {cid: set() for cid in range(len(components))}
        comp_in_degree = {cid: 0 for cid in range(len(components))}
        for src_name, dst_name in internal_edges:
            if src_name not in node_to_comp or dst_name not in node_to_comp:
                continue
            c_src = node_to_comp[src_name]
            c_dst = node_to_comp[dst_name]
            if c_src != c_dst and c_dst not in comp_adj[c_src]:
                comp_adj[c_src].add(c_dst)
                comp_in_degree[c_dst] += 1

        comp_layer = {cid: 0 for cid in comp_adj}
        queue = deque(sorted([cid for cid, deg in comp_in_degree.items() if deg == 0]))
        while queue:
            cid = queue.popleft()
            for nxt in sorted(comp_adj[cid]):
                comp_layer[nxt] = max(comp_layer[nxt], comp_layer[cid] + 1)
                comp_in_degree[nxt] -= 1
                if comp_in_degree[nxt] == 0:
                    queue.append(nxt)

        node_layer = {n: comp_layer[node_to_comp[n]] for n in required_nodes}
        layers = {}
        for n in sorted(required_nodes):
            layers.setdefault(node_layer[n], []).append(n)

        ordered_layers = {lv: list(sorted(names)) for lv, names in layers.items()}
        layer_keys = sorted(ordered_layers.keys())

        def _build_rank(order_map):
            rank = {}
            for lv in layer_keys:
                for i, n in enumerate(order_map.get(lv, [])):
                    rank[n] = i
            return rank

        def _barycenter(values):
            if not values:
                return None
            return sum(values) / len(values)

        for _ in range(10):
            changed = False

            rank = _build_rank(ordered_layers)
            for lv in layer_keys[1:]:
                names = ordered_layers.get(lv, [])
                base_pos = {n: i for i, n in enumerate(names)}

                def _key_forward(n):
                    vals = [rank[p] for p in predecessors.get(n, set()) if p in rank]
                    b = _barycenter(vals)
                    if b is None:
                        return (10**9, base_pos.get(n, 10**9), n)
                    return (b, base_pos.get(n, 10**9), n)

                new_names = sorted(names, key=_key_forward)
                if new_names != names:
                    changed = True
                    ordered_layers[lv] = new_names
                rank = _build_rank(ordered_layers)

            rank = _build_rank(ordered_layers)
            for lv in reversed(layer_keys[:-1]):
                names = ordered_layers.get(lv, [])
                base_pos = {n: i for i, n in enumerate(names)}

                def _key_backward(n):
                    vals = [rank[s] for s in adjacency.get(n, set()) if s in rank]
                    b = _barycenter(vals)
                    if b is None:
                        return (10**9, base_pos.get(n, 10**9), n)
                    return (b, base_pos.get(n, 10**9), n)

                new_names = sorted(names, key=_key_backward)
                if new_names != names:
                    changed = True
                    ordered_layers[lv] = new_names
                rank = _build_rank(ordered_layers)

            if not changed:
                break

        def _objective(order_map):
            rank = _build_rank(order_map)
            local_layer = {}
            for lv, names in order_map.items():
                for n in names:
                    local_layer[n] = lv

            crossings = 0
            for idx, lv in enumerate(layer_keys[:-1]):
                nxt = layer_keys[idx + 1]
                pair_edges = []
                for src_name, dst_name in internal_edges:
                    if src_name in rank and dst_name in rank and local_layer.get(src_name) == lv and local_layer.get(dst_name) == nxt:
                        pair_edges.append((rank[src_name], rank[dst_name]))

                for i in range(len(pair_edges)):
                    a1, b1 = pair_edges[i]
                    for j in range(i + 1, len(pair_edges)):
                        a2, b2 = pair_edges[j]
                        if (a1 - a2) * (b1 - b2) < 0:
                            crossings += 1

            span = 0
            vertical = 0
            for src_name, dst_name in internal_edges:
                if src_name not in rank or dst_name not in rank:
                    continue
                span += abs(local_layer[src_name] - local_layer[dst_name])
                vertical += abs(rank[src_name] - rank[dst_name])

            max_rows = max((len(v) for v in order_map.values()), default=1)
            area = max_rows * max(1, len(order_map))
            return crossings * 3000 + span * 90 + vertical * 12 + area

        best_score = _objective(ordered_layers)
        for _ in range(12):
            improved = False
            for lv in layer_keys:
                names = ordered_layers.get(lv, [])
                if len(names) < 2:
                    continue
                i = 0
                while i < len(names) - 1:
                    names[i], names[i + 1] = names[i + 1], names[i]
                    new_score = _objective(ordered_layers)
                    if new_score < best_score:
                        best_score = new_score
                        improved = True
                    else:
                        names[i], names[i + 1] = names[i + 1], names[i]
                    i += 1
            if not improved:
                break

        return ordered_layers

    def _position_synced_nodes(self, ordered_layers, node_map):
        if not ordered_layers or not node_map:
            return

        layer_keys = sorted(ordered_layers.keys())
        max_rows = max((len(ordered_layers.get(lv, [])) for lv in layer_keys), default=1)
        layer_count = max(1, len(layer_keys))

        vertical_gap = max(32.0, 76.0 - 6.0 * max(0, max_rows - 1))
        horizontal_gap = max(120.0, 220.0 - 14.0 * max(0, layer_count - 1))

        layer_widths = {}
        layer_heights = {}
        for lv in layer_keys:
            nodes = [node_map[name] for name in ordered_layers.get(lv, []) if name in node_map]
            if not nodes:
                layer_widths[lv] = 0.0
                layer_heights[lv] = 0.0
                continue

            max_width = max(float(getattr(node, "width", 128.0)) for node in nodes)
            total_height = sum(float(getattr(node, "height", 108.0)) for node in nodes)
            total_height += vertical_gap * max(0, len(nodes) - 1)

            layer_widths[lv] = max_width
            layer_heights[lv] = total_height

        total_width = 0.0
        for idx, lv in enumerate(layer_keys):
            total_width += layer_widths[lv]
            if idx < len(layer_keys) - 1:
                total_width += horizontal_gap

        current_x = -total_width / 2.0
        for lv in layer_keys:
            names_in_layer = [name for name in ordered_layers.get(lv, []) if name in node_map]
            if not names_in_layer:
                continue

            layer_width = layer_widths[lv]
            layer_height = layer_heights[lv]
            layer_center_x = current_x + layer_width / 2.0
            current_y = -layer_height / 2.0

            for name in names_in_layer:
                node = node_map[name]
                node_height = float(getattr(node, "height", 108.0))
                node.setPos(QPointF(layer_center_x, current_y + node_height / 2.0))
                current_y += node_height + vertical_gap

            current_x += layer_width + horizontal_gap

    def sync_from_device(self):
        if not self.port_ctrl.is_open():
            return

        routes = self.port_ctrl.query_router_routes()
        self._prime_router_cache_from_device_routes(routes)

        device_edges = []
        unresolved_route_count = 0
        unresolved_samples = []
        partial_mapped_route_count = 0
        unknown_node_count = 0
        missing_port_ref_count = 0
        param_fail_count = 0

        for route in routes:
            src_name, src_idx = resolve_node_port_from_number(route["src_port"], "out")
            dst_name, dst_idx = resolve_node_port_from_number(route["dst_port"], "in")

            if src_name is None or dst_name is None:
                unresolved_route_count += 1
                if src_name is not None or dst_name is not None:
                    partial_mapped_route_count += 1
                if len(unresolved_samples) < 12:
                    unresolved_samples.append((route.get("src_port"), route.get("dst_port")))
                continue

            device_edges.append((src_name, src_idx, dst_name, dst_idx))

        def _is_physical_border(name):
            if not isinstance(name, str):
                return False
            if name.startswith("Border_out_") and name not in ("Border_out_HIGH", "Border_out_LOW"):
                return True
            return name.startswith("Border_in_")

        adjacency = {}
        for src_name, _src_idx, dst_name, _dst_idx in device_edges:
            adjacency.setdefault(src_name, set()).add(dst_name)
            adjacency.setdefault(dst_name, set()).add(src_name)

        connected_names = set()
        search_queue = deque()
        for name in adjacency.keys():
            if _is_physical_border(name):
                connected_names.add(name)
                search_queue.append(name)

        while search_queue:
            current = search_queue.popleft()
            for nxt in adjacency.get(current, ()):
                if nxt in connected_names:
                    continue
                connected_names.add(nxt)
                search_queue.append(nxt)

        required_nodes = {
            name for name in connected_names
            if not name.startswith("Border_") and not name.startswith("HIGH") and not name.startswith("LOW")
        }
        visible_edges = [
            (src_name, src_idx, dst_name, dst_idx)
            for src_name, src_idx, dst_name, dst_idx in device_edges
            if src_name in connected_names and dst_name in connected_names
        ]

        self._clear_canvas()

        internal_edges = []
        for src_name, _src_idx, dst_name, _dst_idx in visible_edges:
            if src_name in required_nodes and dst_name in required_nodes:
                internal_edges.append((src_name, dst_name))
        ordered_layers = self._optimize_grid_layout(required_nodes, internal_edges)

        node_map = {}
        for lv in sorted(ordered_layers.keys()):
            names_in_layer = ordered_layers[lv]
            for name in names_in_layer:
                component_name, index = node_name_to_component(name)
                if component_name is None:
                    unknown_node_count += 1
                    continue
                cls = self.view.module_factory.get(component_name)
                if cls is None:
                    unknown_node_count += 1
                    continue

                pos = QPointF(0.0, 0.0)
                node = cls(component_name, index, pos)
                self.view._used_indices.setdefault(component_name, set()).add(index)
                self.view._apply_mode_to_node(node)
                self.scene.addItem(node)
                node_map[name] = node

        self._position_synced_nodes(ordered_layers, node_map)

        for src_name, src_idx, dst_name, dst_idx in visible_edges:
            src_port = self._port_ref_for_name_index(src_name, src_idx, "out", node_map)
            dst_port = self._port_ref_for_name_index(dst_name, dst_idx, "in", node_map)
            if src_port is None or dst_port is None:
                missing_port_ref_count += 1
                continue
            if dst_port.has_connection():
                continue

            edge = EdgeItem(src_port, dst_port)
            self.scene.addItem(edge)
            edge.refresh_style()

            start_node = src_port.parent_node if hasattr(src_port, "parent_node") else None
            end_node = dst_port.parent_node if hasattr(dst_port, "parent_node") else None
            if start_node:
                start_node.edges.append(edge)
            if end_node:
                end_node.edges.append(edge)

        for node in node_map.values():
            try:
                self._refresh_node_params_from_device(node, update_panel=False)
            except Exception as exc:
                param_fail_count += 1
                print(f"[sync] param query failed for {node.name}: {exc}")

        self.view.auto_fit_nodes()
        print(f"[sync] loaded {len(node_map)} nodes and {len(visible_edges)} visible routes from device")

        report = (
            f"同步完成\n"
            f"已识别连线: {len(visible_edges)}\n"
            f"已生成节点: {len(node_map)}\n"
            f"未识别端口连线: {unresolved_route_count}\n"
            f"部分端点可识别但连线缺失: {partial_mapped_route_count}\n"
            f"端口映射失败连线: {missing_port_ref_count}\n"
            f"未知模块节点: {unknown_node_count}\n"
            f"参数读取失败模块: {param_fail_count}"
        )
        if unresolved_samples:
            sample_text = ", ".join([f"{s}->{d}" for s, d in unresolved_samples])
            report += f"\n未识别样例(src->dst): {sample_text}"
        QMessageBox.information(self, "同步报告", report)

    def run_business_logic(self, src, src_port, dst, dst_port):
        src_log = self._runtime_log_name(src, src_port, "out", dst, dst_port, "in")
        dst_log = self._runtime_log_name(dst, dst_port, "in", src, src_port, "out")
        print(f"🔄 >> 执行业务逻辑: 数据从 {src_log}:Out{src_port+1} 传输到 {dst_log}:In{dst_port+1}...")
        src_port_num = resolve_port_number(src, src_port, "out")
        dst_port_num = resolve_port_number(dst, dst_port, "in")
        if src_port_num is None or dst_port_num is None:
            print(f"[route] skip: unresolved port mapping src={src}:{src_port} dst={dst}:{dst_port}")
            self._refresh_ui_status()
            return
        self._apply_routing(dst_port_num, src_port_num, f"{src_log}:Out{src_port+1} -> {dst_log}:In{dst_port+1}")
        self._refresh_ui_status()

    def handle_connection_removed(self, src, src_port, dst, dst_port):
        src_log = self._runtime_log_name(src, src_port, "out", dst, dst_port, "in")
        dst_log = self._runtime_log_name(dst, dst_port, "in", src, src_port, "out")
        print(f"🧹 >> 清理业务逻辑: 断开 {src_log}:Out{src_port+1} 到 {dst_log}:In{dst_port+1} 的数据流...")
        dst_port_num = resolve_port_number(dst, dst_port, "in")
        if dst_port_num is None:
            print(f"[route] skip: unresolved port mapping dst={dst}:{dst_port}")
            self._refresh_ui_status()
            return
        src_port_num = pn.VOID_BOOL if dst_port_num >= 64 else pn.VOID
        self._apply_routing(dst_port_num, src_port_num, f"{dst_log}:In{dst_port+1} cleared")
        self._refresh_ui_status()

    def _runtime_log_name(self, node_name, port_idx, role, peer_name=None, peer_port_idx=None, peer_role=None):
        if node_name not in ("HIGH", "LOW"):
            return node_name

        candidates = []
        for item in self.scene.items():
            if not isinstance(item, NodeItem):
                continue
            if getattr(item, "name", None) == node_name:
                candidates.append(item)

        if not candidates:
            return f"{node_name}[?]"

        if peer_name is not None and peer_port_idx is not None and peer_role is not None:
            for node in candidates:
                ports = node.out_ports if role == "out" else node.in_ports
                if not (0 <= port_idx < len(ports)):
                    continue
                for edge in ports[port_idx].connections:
                    peer_port = edge.end_port if role == "out" else edge.start_port
                    peer_parent = peer_port.parent_node if hasattr(peer_port, "parent_node") and peer_port.parent_node else None
                    if peer_parent is None:
                        continue
                    if getattr(peer_parent, "name", None) != peer_name:
                        continue
                    if int(peer_port.index) != int(peer_port_idx):
                        continue
                    return f"{node_name}[{int(getattr(node, 'index', 0))}]"

        if len(candidates) == 1:
            return f"{node_name}[{int(getattr(candidates[0], 'index', 0))}]"
        return f"{node_name}[?]"

    def _ensure_router(self, error_reporter=None):
        report_error = error_reporter or self._report_error
        if not self.port_ctrl.is_open():
            report_error("[route] serial port not open, routing not sent")
            return None
        hw_router = getattr(self.port_ctrl.hw_controller, "router", None)
        if hw_router is None:
            report_error("[route] router is not ready")
            return None
        self.router = hw_router
        return self.router

    def _prime_router_cache_from_device_routes(self, routes):
        router = self._ensure_router()
        if router is None:
            raise RuntimeError("Router is not ready after device route query")
        router.sync()

    def _apply_routing(
        self,
        dst_port_num,
        src_port_num,
        label,
        upload_immediately=True,
        error_reporter=None,
    ):
        report_error = error_reporter or self._report_error
        router = self._ensure_router(error_reporter=report_error)
        if router is None:
            return False
        try:
            router.set_routing(dst_port_num, src_port_num)
            if upload_immediately:
                router.upload()
                print(f"[route] sent: {label} ({src_port_num} -> {dst_port_num})")
            else:
                print(f"[route] staged: {label} ({src_port_num} -> {dst_port_num})")
            return True
        except Exception as exc:
            report_error(f"[route] failed: {label}: {exc}")
            return False

    def _clear_all_routes(self):
        hw_controller = getattr(self.port_ctrl, "hw_controller", None)
        router = getattr(hw_controller, "router", None) if hw_controller is not None else None
        if router is None:
            return

        try:
            for dst_port_num in range(128):
                src_port_num = pn.VOID_BOOL if dst_port_num >= 64 else pn.VOID
                router.set_routing(dst_port_num, src_port_num)

            if self.port_ctrl.is_open():
                router.upload()
                print("[route] cleared all routes in hardware")
            else:
                print("[route] cleared all routes in local cache (serial not open)")
        except Exception as exc:
            self._report_error(f"[route] failed to clear all routes: {exc}")

    def _disconnect_all_connections(self):
        # 仅负责断开底层连线（硬件/缓存路由），避免与画布清理耦合。
        self._clear_all_routes()

    def _resolve_module_identity(self, node):
        if isinstance(node, ModulePID):
            return "PID", node.index
        if isinstance(node, ModuleAccumulator):
            return "ACC", node.index
        if isinstance(node, ModuleScaler):
            return "SCLR", node.index
        if isinstance(node, ModuleFIRFilter):
            return "FIR", node.index
        if isinstance(node, ModuleIIRFilter):
            return "IIR", node.index
        if isinstance(node, ModuleLinerTransformer):
            return "LTRN", node.index
        if isinstance(node, ModulePDHFSM):
            return "PDHS", node.index
        if isinstance(node, ModuleSCLOFSM):
            return "SCLO", node.index
        if isinstance(node, ModuleGeneralStateMachine):
            return "GFSM", node.index
        return None, None

    def _direct_param_specs(self, module_type):
        module_class_map = {
            "PID": hw_module_defs.ModulePID,
            "ACC": hw_module_defs.ModuleAccumulator,
            "SCLR": hw_module_defs.ModuleScaler,
            "FIR": hw_module_defs.ModuleFIRFilter,
            "IIR": hw_module_defs.ModuleIIRFilter,
            "LTRN": hw_module_defs.ModuleLinearTransformer,
            "PDHS": hw_module_defs.ModulePDHFSM,
            "SCLO": hw_module_defs.ModuleSCLOFSM,
        }
        module_cls = module_class_map.get(module_type)
        parameter_list = getattr(module_cls, "parameter_list", {}) if module_cls is not None else {}
        specs = {}
        for address in sorted(parameter_list.keys()):
            info = parameter_list.get(address, {})
            name = info.get("name")
            width = int(info.get("width", 32))
            if not name or name == "/":
                continue
            specs[name] = width
        return specs

    def _schema_field_map(self, node):
        field_map = {}
        for field in self._node_schema_fields(node):
            if not isinstance(field, dict):
                continue
            key = field.get("key")
            if key:
                field_map[key] = field
        return field_map

    def _decode_direct_value(self, raw_value, width, field=None):
        if not isinstance(raw_value, (bytes, bytearray)):
            return raw_value

        intval = int.from_bytes(raw_value, "big", signed=False)
        if width == 1:
            return bool(intval & 0x1)

        if isinstance(field, dict):
            if field.get("type") == "bool" or field.get("ui_control") in {"flip_toggle", "flip_pulse"}:
                return bool(intval & 0x1)
            min_value = field.get("min")
            if isinstance(min_value, (int, float)) and min_value >= 0:
                return intval

        if intval >= (1 << (width - 1)):
            intval -= (1 << width)
        return intval

    def _node_schema_fields(self, node):
        fields = getattr(node, "schema", None)
        if isinstance(fields, list):
            return fields
        if hasattr(node, "param_schema"):
            fields = node.param_schema()
            if isinstance(fields, list):
                return fields
        return []

    def _node_direct_params(self, node):
        params = {}
        node_params = getattr(node, "_params", None)
        if not isinstance(node_params, dict):
            return params

        module_type, module_index = self._resolve_module_identity(node)
        direct_specs = self._direct_param_specs(module_type)
        field_map = self._schema_field_map(node)
        hw_module = self.port_ctrl.get_hw_module(module_type, module_index) if module_type is not None else None
        if hw_module is not None and direct_specs:
            communication_failed = False
            for key, width in direct_specs.items():
                if not communication_failed:
                    try:
                        value = self.port_ctrl.read_module_value(
                            hw_module, key, retries=4
                        )
                        params[key] = self._decode_direct_value(value, width, field_map.get(key))
                        continue
                    except Exception:
                        communication_failed = True
                if communication_failed:
                    if key in node_params:
                        params[key] = node_params[key]
                    else:
                        params[key] = False if width == 1 else 0
            return params

        if direct_specs:
            for key, width in direct_specs.items():
                if key in node_params:
                    params[key] = node_params[key]
                else:
                    params[key] = False if width == 1 else 0

        for field in self._node_schema_fields(node):
            if not isinstance(field, dict):
                continue
            if field.get("mode") != "direct":
                continue
            key = field.get("key")
            if not key:
                continue
            if key in node_params:
                params[key] = node_params[key]
            elif hasattr(node, "_default_for_field"):
                params[key] = node._default_for_field(field)
        return params

    def _node_special_method_state(self, node):
        if isinstance(node, ModuleGeneralStateMachine):
            # GFSM is never cached on the host: save exactly what the FPGA holds.
            hw_module = self.port_ctrl.get_hw_module("GFSM", node.index)
            if hw_module is None:
                print(f"[config] {node.name} not saved: device not connected")
                return {}
            try:
                config = hw_module.read_configuration()
            except Exception as exc:
                self._report_error(f"[config] read {node.name} failed: {exc}")
                return {}
            return {"configure": config}
        raw = getattr(node, "_special_method_args", None)
        if not isinstance(raw, dict):
            return {}
        stored = {}
        for method_name, args in raw.items():
            if not method_name:
                continue
            stored[method_name] = dict(args or {}) if isinstance(args, dict) else {}
        return stored

    def _apply_param_to_hardware(self, node, params):
        module_type, module_index = self._resolve_module_identity(node)
        if module_type is None:
            if isinstance(node, ModulePDHFSM):
                self._pdh_write_receipts[id(node)] = False
            return
        if isinstance(node, ModulePDHFSM):
            self._pdh_write_receipts[id(node)] = False
        try:
            did_write = False
            if isinstance(params, dict) and "__special_method__" in params:
                method_name = params.get("__special_method__")
                method_args = params.get("args", {})
                self.port_ctrl.send_special_method(module_type, module_index, method_name, method_args)
                node._commit_pending_cache_update()
                print(f"[method] sent {node.name}.{method_name}({method_args})")
                self._refresh_node_params_from_device(
                    node,
                    update_panel=not isinstance(node, (ModuleFIRFilter, ModuleIIRFilter)),
                )
                return

            schema_fields = self._node_schema_fields(node)
            schema_map = {field.get("key"): field for field in schema_fields if isinstance(field, dict) and field.get("key")}

            regular_params = {}
            for key, value in params.items():
                field = schema_map.get(key, {})
                control_mode = field.get("ui_control")

                if control_mode == "flip_toggle":
                    flip_on_key = field.get("flip_on", key)
                    flip_off_key = field.get("flip_off", key)
                    checked = bool(value)
                    self.port_ctrl.send_flip_toggle(module_type, module_index, flip_on_key, flip_off_key, checked)
                    print(f"[param] flip_toggle {node.name}.{key} -> {'on' if checked else 'off'}")
                    did_write = True
                    continue

                if control_mode == "flip_pulse":
                    flip_on_key = field.get("flip_on", key)
                    self.port_ctrl.send_flip_pulse(module_type, module_index, flip_on_key)
                    print(f"[param] flip_pulse {node.name}.{key}")
                    did_write = True
                    continue

                regular_params[key] = value

            if regular_params:
                self.port_ctrl.send_param(module_type, module_index, regular_params)
                if isinstance(node, ModulePDHFSM):
                    self._pdh_write_receipts[id(node)] = True
                for key, value in regular_params.items():
                    print(f"[param] sent {node.name}.{key} = {value}")
                did_write = True

            if did_write:
                if not isinstance(node, (ModuleFIRFilter, ModuleIIRFilter)):
                    self._refresh_node_params_from_device(node)
                node._commit_pending_cache_update()
        except Exception as exc:
            if isinstance(node, ModulePDHFSM):
                self._pdh_write_receipts[id(node)] = False
            node._rollback_pending_cache_update()
            self._refresh_node_params_from_device(
                node,
                update_panel=not isinstance(node, (ModuleFIRFilter, ModuleIIRFilter)),
            )
            self._report_error(f"[param] failed {node.name}: {exc}")

    def _port_to_ref(self, port):
        if isinstance(port, BorderPort):
            return {
                "kind": "border",
                "port_type": port.port_type,
                "index": int(port.index),
                "name": port.name,
            }

        parent = getattr(port, "parent_node", None)
        if parent is None:
            return None
        module_index = int(getattr(parent, "index", -1))
        component_name = getattr(parent, "component_name", None)
        return {
            "kind": "node",
            "node_name": parent.name,
            "component_name": component_name,
            "module_index": module_index,
            "node_key": f"{component_name}@{module_index}",
            "port_type": port.port_type,
            "index": int(port.index),
        }

    def _resolve_port_ref(self, ref, node_map):
        if not isinstance(ref, dict):
            return None

        kind = ref.get("kind")
        port_type = ref.get("port_type")
        idx = int(ref.get("index", -1))

        if kind == "border":
            name = ref.get("name")
            if name == "Border_out_HIGH" and hasattr(self.scene, "constant_out_ports") and len(self.scene.constant_out_ports) >= 1:
                return self.scene.constant_out_ports[0]
            if name == "Border_out_LOW" and hasattr(self.scene, "constant_out_ports") and len(self.scene.constant_out_ports) >= 2:
                return self.scene.constant_out_ports[1]

            if idx < 0 or idx >= 8:
                return None
            if port_type == "out":
                return self.scene.left_ports[idx]
            if port_type == "in":
                return self.scene.right_ports[idx]
            return None

        if kind == "node":
            node = None

            node_key = ref.get("node_key")
            if isinstance(node_key, str):
                node = node_map.get(node_key)

            component_name = ref.get("component_name")
            module_index = ref.get("module_index", None)
            if node is None and component_name is not None and module_index is not None:
                try:
                    node = node_map.get(f"{component_name}@{int(module_index)}")
                except Exception:
                    node = None

            if node is None:
                node_name = ref.get("node_name")
                node = node_map.get(node_name)
                if node is None and isinstance(node_name, str) and node_name in ("HIGH", "LOW") and module_index is not None:
                    try:
                        node = node_map.get(f"{node_name}{int(module_index) + 1}")
                    except Exception:
                        node = None

            if node is None:
                return None
            if port_type == "out" and 0 <= idx < len(node.out_ports):
                return node.out_ports[idx]
            if port_type == "in" and 0 <= idx < len(node.in_ports):
                return node.in_ports[idx]
        return None

    def _clear_canvas(self, emit_connection_removed: bool = False):
        self._clear_pdh_designers()
        self._clear_param_panels()
        self._route_queue.clear()
        self._route_sending = False

        existing_edges = [item for item in list(self.scene.items()) if isinstance(item, EdgeItem)]

        if emit_connection_removed:
            for edge in existing_edges:
                start_port = getattr(edge, "start_port", None)
                end_port = getattr(edge, "end_port", None)
                if start_port is None or end_port is None:
                    continue
                src_name, src_index = self.scene._runtime_endpoint_identity(start_port)
                dst_name, dst_index = self.scene._runtime_endpoint_identity(end_port)
                self.signals.connection_removed.emit(
                    src_name, src_index, dst_name, dst_index
                )

        for edge in existing_edges:
            edge.remove()

        # Defensive cleanup: clear all remaining connection refs to avoid invisible ghost edges.
        for item in list(self.scene.items()):
            if not isinstance(item, NodeItem):
                continue
            for port in list(getattr(item, "in_ports", [])) + list(getattr(item, "out_ports", [])):
                if hasattr(port, "connections") and isinstance(port.connections, list):
                    port.connections.clear()
            if hasattr(item, "edges") and isinstance(item.edges, list):
                item.edges.clear()

        for border_port in list(getattr(self.scene, "left_ports", [])) + list(getattr(self.scene, "right_ports", [])):
            if hasattr(border_port, "connections") and isinstance(border_port.connections, list):
                border_port.connections.clear()

        for const_port in list(getattr(self.scene, "constant_out_ports", [])):
            if hasattr(const_port, "connections") and isinstance(const_port.connections, list):
                const_port.connections.clear()

        for item in list(self.scene.items()):
            if isinstance(item, NodeItem):
                if item.scene():
                    release_runtime = getattr(item, "release_runtime", None)
                    if callable(release_runtime):
                        release_runtime(self.view, self.scene)
                    item.scene().removeItem(item)

        for key in self.view._used_indices:
            self.view._used_indices[key].clear()
        self.view._custom_instance_counter = 0
        if hasattr(self, "route_status_label"):
            self._refresh_ui_status()

    def confirm_clear_canvas(self):
        reply = QMessageBox.question(self, '清空画布', '确定要清空所有模块和连线吗？', 
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            self._disconnect_all_connections()
            self._clear_canvas(emit_connection_removed=False)

    def _build_config_dict(self):
        nodes = []
        edges = []

        for item in self.scene.items():
            if isinstance(item, NodeItem):
                if isinstance(item, CustomCompositeNode):
                    nodes.append(
                        {
                            "kind": "custom_composite",
                            "name": item.name,
                            "component_name": item.component_name,
                            "index": int(item.index),
                            "display_ordinal": int(item.display_ordinal),
                            "definition_id": item.definition_id,
                            "embedded_definition": item.definition,
                            "pos": {"x": float(item.pos().x()), "y": float(item.pos().y())},
                            "direct_params": item.get_params(),
                            "special_methods": {},
                        }
                    )
                    continue
                nodes.append(
                    {
                        "name": item.name,
                        "component_name": item.component_name,
                        "index": int(item.index),
                        "pos": {"x": float(item.pos().x()), "y": float(item.pos().y())},
                        "direct_params": self._node_direct_params(item),
                        "special_methods": self._node_special_method_state(item),
                    }
                )
                if isinstance(item, ModulePDHFSM):
                    workspace = self._pdh_designers.get(id(item))
                    bundle = workspace.export_bundle() if workspace is not None else getattr(item, "_pdh_experiment_bundle", None)
                    if bundle is not None:
                        nodes[-1]["pdh_experiment"] = bundle

        for item in self.scene.items():
            if isinstance(item, EdgeItem):
                src_ref = self._port_to_ref(item.start_port)
                dst_ref = self._port_to_ref(item.end_port)
                if src_ref and dst_ref:
                    edges.append({"src": src_ref, "dst": dst_ref})

        return {
            "version": 1,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "mode": self.mode_combo.currentText(),
            "nodes": nodes,
            "edges": edges,
        }

    def save_configuration(self):
        file_path, _ = QFileDialog.getSaveFileName(self, "保存配置", "diagram_config.json", "JSON Files (*.json);;All Files (*)")
        if not file_path:
            return

        try:
            config = self._build_config_dict()
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            print(f"[config] saved: {file_path}")
        except Exception as exc:
            self._report_error(f"[config] save failed: {exc}")

    def _create_node_from_config(self, node_cfg):
        component_name = node_cfg.get("component_name")
        if node_cfg.get("kind") == "custom_composite" or component_name == "自定义组合模块":
            # Prefer the embedded snapshot so old canvas configurations remain
            # reproducible after the reusable library definition is edited.
            definition = node_cfg.get("embedded_definition")
            if not isinstance(definition, dict):
                definition = self.custom_composite_library.get(
                    node_cfg.get("definition_id")
                )
            if not isinstance(definition, dict):
                self._report_config_error("[config] missing custom composite definition")
                return None
            try:
                pos_cfg = node_cfg.get("pos", {})
                pos = QPointF(float(pos_cfg.get("x", 0.0)), float(pos_cfg.get("y", 0.0)))
                return self.view.instantiate_custom_composite(
                    definition,
                    pos,
                    instance_index=int(node_cfg.get("index", 0)),
                    display_ordinal=node_cfg.get("display_ordinal"),
                )
            except Exception as exc:
                self._report_config_error(
                    f"[config] create custom composite failed: {exc}"
                )
                return None
        cls = self.view.module_factory.get(component_name)
        if cls is None:
            self._report_config_error(
                f"[config] skip unknown component: {component_name}"
            )
            return None

        try:
            idx = int(node_cfg.get("index", 0))
            pos_cfg = node_cfg.get("pos", {})
            pos = QPointF(float(pos_cfg.get("x", 0.0)), float(pos_cfg.get("y", 0.0)))
            node = cls(component_name, idx, pos)
        except Exception as exc:
            self._report_config_error(
                f"[config] create node failed: {node_cfg}: {exc}"
            )
            return None

        self.view._used_indices.setdefault(component_name, set()).add(idx)
        self.view._apply_mode_to_node(node)
        self.scene.addItem(node)

        if isinstance(node, ModulePDHFSM) and isinstance(node_cfg.get("pdh_experiment"), dict):
            node._pdh_experiment_bundle = node_cfg["pdh_experiment"]

        return node

    def _restore_edges(self, edges_cfg, node_map, batch_upload: bool = False):
        staged_routes = 0
        for edge_cfg in edges_cfg:
            src_port = self._resolve_port_ref(edge_cfg.get("src"), node_map)
            dst_port = self._resolve_port_ref(edge_cfg.get("dst"), node_map)
            if src_port is None or dst_port is None:
                self._report_config_error(f"[config] skip invalid edge: {edge_cfg}")
                continue

            if dst_port.port_type != "in":
                self._report_config_error(
                    f"[config] skip non-input destination edge: {edge_cfg}"
                )
                continue
            if dst_port.has_connection():
                self._report_config_error(
                    f"[config] skip occupied destination edge: {edge_cfg}"
                )
                continue

            edge = EdgeItem(src_port, dst_port)
            self.scene.addItem(edge)
            edge.refresh_style()

            start_node = src_port.parent_node if hasattr(src_port, "parent_node") else None
            end_node = dst_port.parent_node if hasattr(dst_port, "parent_node") else None
            if start_node:
                start_node.edges.append(edge)
            if end_node:
                end_node.edges.append(edge)

            src_name, src_index = self.scene._runtime_endpoint_identity(src_port)
            dst_name, dst_index = self.scene._runtime_endpoint_identity(dst_port)
            src_port_num = resolve_port_number(src_name, src_index, "out")
            dst_port_num = resolve_port_number(dst_name, dst_index, "in")
            if src_port_num is None or dst_port_num is None:
                self._report_config_error(
                    f"[config] skip unresolved route: {src_name}:{src_index} -> "
                    f"{dst_name}:{dst_index}"
                )
                continue

            route_applied = self._apply_routing(
                dst_port_num,
                src_port_num,
                f"{src_name}:Out{src_index + 1} -> {dst_name}:In{dst_index + 1}",
                upload_immediately=not batch_upload,
                error_reporter=(
                    self._report_config_error if batch_upload else None
                ),
            )
            if batch_upload and route_applied:
                staged_routes += 1

        if batch_upload and staged_routes > 0:
            router = self._ensure_router()
            if router is not None:
                try:
                    router.upload()
                    print(f"[route] uploaded staged routes: {staged_routes}")
                except Exception as exc:
                    self._report_config_error(
                        f"[route] failed final batch upload: {exc}"
                    )

    def load_configuration(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "加载配置", "", "JSON Files (*.json);;All Files (*)")
        if not file_path:
            return

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                config = json.load(f)
        except Exception as exc:
            self._report_error(f"[config] load failed: {exc}")
            return

        nodes_cfg = config.get("nodes", [])
        edges_cfg = config.get("edges", [])
        if not isinstance(nodes_cfg, list) or not isinstance(edges_cfg, list):
            self._report_error("[config] invalid format: nodes/edges must be list")
            return

        self._config_load_errors = []

        self._disconnect_all_connections()
        self._clear_canvas(emit_connection_removed=False)

        mode = config.get("mode")
        if isinstance(mode, str) and mode in ["Free Mode", "Developer Mode"]:
            self.mode_combo.setCurrentText(mode)

        node_map = {}
        loaded_nodes = []
        for node_cfg in nodes_cfg:
            node = self._create_node_from_config(node_cfg)
            if node is not None:
                loaded_nodes.append((node_cfg, node))
                node_map.setdefault(node.name, node)
                node_map[f"{node.component_name}@{int(node.index)}"] = node
                if node.component_name in ("布尔值：是", "布尔值：否"):
                    node_map[f"{node.component_name}{int(node.index) + 1}"] = node

        for node_cfg, node in loaded_nodes:
            special_methods = node_cfg.get("special_methods", {})
            if not isinstance(special_methods, dict):
                continue
            for method_name, method_args in special_methods.items():
                if not method_name:
                    continue
                try:
                    node.apply_special_method(method_name, method_args if isinstance(method_args, dict) else {})
                except Exception as exc:
                    self._report_config_error(
                        f"[config] apply special method failed for {node.name}.{method_name}: {exc}"
                    )

        for node_cfg, node in loaded_nodes:
            direct_params = node_cfg.get("direct_params")
            if not isinstance(direct_params, dict):
                direct_params = node_cfg.get("params", {})
            if not isinstance(direct_params, dict) or not direct_params:
                continue
            try:
                if isinstance(node, ModulePDHFSM) and not self._pdh_device_connected():
                    # Saved drafts must reload offline without invoking the
                    # serial writer. On a connected device the existing load
                    # path below remains unchanged.
                    canonical = self._normalize_pdh_saved_params(node, direct_params)
                    self._stage_pdh_local_params(node, canonical)
                    continue
                node.set_params(direct_params)
            except Exception as exc:
                self._report_config_error(
                    f"[config] apply direct params failed for {node.name}: {exc}"
                )

        self._restore_edges(edges_cfg, node_map, batch_upload=True)
        self.view.center_on_nodes()
        self._refresh_ui_status()
        if self._config_load_errors:
            self._report_error(
                f"[config] partially loaded: {file_path} "
                f"({len(self._config_load_errors)} issue(s))"
            )
        else:
            print(f"[config] loaded: {file_path}")
        del self._config_load_errors
