"""Standalone editor window for the generic FPGA state machine (GFSM).

The window keeps no configuration cache: every view is read back from the
FPGA through ``ModuleGeneralStateMachine`` and every write is followed by a
readback, so the widgets always show what the hardware actually holds.
"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QScrollArea, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from module_general_state_machine import ModuleGeneralStateMachine as GFSM
from qt_quantity_edit import QuantityLineEdit
from qt_ui_theme import UiColors

__all__ = ["GeneralStateMachineWindow"]

_PHYSICAL_FIELD = {
    "type": "int", "min": -(2 ** 15), "max": 2 ** 15 - 1, "display_voltage": True,
}
_DELAY_FIELD = {
    "type": "float",
    "min": 0.0,
    "max": GFSM.MAX_DELAY_LEVELS * (1 << GFSM.DELAY_EXPONENTS[-1]) / GFSM.CLOCK_FREQUENCY,
    "unit": "s",
    "decimals": 9,
}
_CONDITION_TYPES = (
    ("", "— 未使用"),
    ("value", "输入 ⋚ 常数"),
    ("channel", "输入 ⋚ 输入"),
    ("delay", "驻留 ≥ 时间"),
    ("always", "恒真"),
)
_COMPARISONS = (">", "=", "<")
_CONNECTORS = ("and", "or", "xor")


class _BatchQuantityEdit(QuantityLineEdit):
    """Keep typed text on focus loss: values here are committed by the write button.

    The base editor reverts uncommitted text on focus-out, which would silently
    discard an edit as soon as the user clicks "写入".
    """

    def focusOutEvent(self, event):
        if self.core.state == self.core.CHANGED and not self.core.store():
            # Leave invalid text visible; the write button reports it.
            QLineEdit.focusOutEvent(self, event)
            return
        super().focusOutEvent(event)


def _channel_combo(prefix="IN"):
    combo = QComboBox()
    for channel in range(GFSM.PHYSICAL_CHANNEL_COUNT):
        combo.addItem(f"{prefix}{channel}", channel)
    return combo


def _state_combo():
    combo = QComboBox()
    for state in range(GFSM.STATE_COUNT):
        combo.addItem(f"S{state}", state)
    return combo


class ConditionRow(QWidget):
    """One condition slot of a transition path, with its leading connector."""

    def __init__(self, slot, on_change, parent=None):
        super().__init__(parent)
        self.slot = slot
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        self.connector = QComboBox()
        for name in _CONNECTORS:
            self.connector.addItem(name.upper(), name)
        self.connector.setFixedWidth(84)
        if slot == 0:
            lead = QLabel("IF")
            lead.setObjectName("gfsm_if_label")
            lead.setFixedWidth(84)
            lead.setAlignment(Qt.AlignCenter)
            layout.addWidget(lead)
            self.connector.hide()
        else:
            layout.addWidget(self.connector)

        self.negate = QCheckBox("NOT")
        self.negate.setToolTip("对该条件取反")
        layout.addWidget(self.negate)

        self.kind = QComboBox()
        for key, label in _CONDITION_TYPES:
            self.kind.addItem(label, key)
        self.kind.setFixedWidth(128)
        layout.addWidget(self.kind)

        self.channel = _channel_combo()
        layout.addWidget(self.channel)
        self.comparison = QComboBox()
        for symbol in _COMPARISONS:
            self.comparison.addItem(symbol, symbol)
        self.comparison.setFixedWidth(56)
        layout.addWidget(self.comparison)

        self.operand = QStackedWidget()
        self.value = _BatchQuantityEdit(value=0, field=_PHYSICAL_FIELD)
        self.value.setToolTip("有符号 16 位比较阈值")
        self.other_channel = _channel_combo()
        self.delay = _BatchQuantityEdit(value=0.001, field=_DELAY_FIELD)
        self.delay.setToolTip(
            "自进入本状态起的驻留时间；按 2^8 / 2^16 / 2^24 时钟量化并向上取整"
        )
        placeholder = QWidget()
        placeholder.setStyleSheet("background: transparent;")
        for widget in (self.value, self.other_channel, self.delay, placeholder):
            self.operand.addWidget(widget)
        layout.addWidget(self.operand, 1)

        self.kind.currentIndexChanged.connect(self._sync_visibility)
        for combo in (self.connector, self.kind, self.channel,
                      self.comparison, self.other_channel):
            combo.currentIndexChanged.connect(on_change)
        self.negate.toggled.connect(on_change)
        self.value.textChanged.connect(on_change)
        self.delay.textChanged.connect(on_change)
        self._sync_visibility()

    def _sync_visibility(self):
        kind = self.kind.currentData()
        used = bool(kind)
        compare = kind in ("value", "channel")
        self.negate.setEnabled(used)
        self.connector.setEnabled(used)
        self.channel.setVisible(compare)
        self.comparison.setVisible(compare)
        self.operand.setCurrentIndex({"value": 0, "channel": 1, "delay": 2}.get(kind, 3))

    def set_condition(self, condition, connector="and"):
        condition = condition or {}
        kind = condition.get("type", "")
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)))
        self.negate.setChecked(bool(condition.get("negate", False)))
        self.connector.setCurrentIndex(max(0, self.connector.findData(connector)))
        if kind in ("value", "channel"):
            self.channel.setCurrentIndex(condition["channel"])
            self.comparison.setCurrentIndex(self.comparison.findData(condition["comparison"]))
        if kind == "value":
            self.value.set_quantity_value(condition["value"])
        elif kind == "channel":
            self.other_channel.setCurrentIndex(condition["other_channel"])
        elif kind == "delay":
            self.delay.set_quantity_value(condition["actual_seconds"])
            self.delay.setToolTip(
                f"{condition['levels']} × 2^{condition['quantum_exponent']} 时钟"
                f" = {condition['actual_cycles']} 时钟"
            )

    def condition(self):
        """Return the condition dictionary, ``None`` if unused; raise on bad input."""
        kind = self.kind.currentData()
        if not kind:
            return None
        negate = self.negate.isChecked()
        if kind == "always":
            return {"type": "always", "negate": negate}
        if kind == "delay":
            seconds = self.delay.quantity_value()
            if seconds is None:
                raise ValueError(f"条件 {self.slot + 1} 的时间无效")
            # Send integer clocks so a readback value re-applies without drift.
            return GFSM.delay_condition(
                cycles=round(float(seconds) * GFSM.CLOCK_FREQUENCY), negate=negate
            )
        channel = self.channel.currentData()
        comparison = self.comparison.currentData()
        if kind == "channel":
            return GFSM.input_channel_condition(
                channel, comparison, self.other_channel.currentData(), negate=negate
            )
        value = self.value.quantity_value()
        if value is None:
            raise ValueError(f"条件 {self.slot + 1} 的阈值无效")
        return GFSM.input_value_condition(channel, comparison, int(value), negate=negate)

    def describe(self):
        kind = self.kind.currentData()
        if kind == "always":
            text = "TRUE"
        elif kind == "delay":
            text = f"t ≥ {self.delay.text()}"
        elif kind == "channel":
            text = (f"{self.channel.currentText()} {self.comparison.currentText()} "
                    f"{self.other_channel.currentText()}")
        else:
            text = (f"{self.channel.currentText()} {self.comparison.currentText()} "
                    f"{self.value.text()}")
        return f"¬({text})" if self.negate.isChecked() else text


class PathCard(QFrame):
    """Editor for one prioritized transition path (1–3 conditions)."""

    def __init__(self, path, on_change, parent=None):
        super().__init__(parent)
        self.path = path
        self._on_change = on_change
        self.setObjectName("gfsm_path_card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel(f"P{path}")
        title.setObjectName("gfsm_path_title")
        hint = QLabel("最高优先级" if path == 0 else f"优先级 {path + 1}")
        hint.setProperty("role", "eyebrow")
        header.addWidget(title)
        header.addWidget(hint)
        header.addStretch()
        header.addWidget(QLabel("跳转至"))
        self.target = _state_combo()
        header.addWidget(self.target)
        clear_btn = QToolButton()
        clear_btn.setText("清空")
        clear_btn.setToolTip("禁用本路径（写入后生效）")
        clear_btn.clicked.connect(lambda: self.set_transition(None))
        header.addWidget(clear_btn)
        layout.addLayout(header)

        self.rows = [ConditionRow(slot, self._changed, self) for slot in range(GFSM.CONDITION_COUNT)]
        for row in self.rows:
            layout.addWidget(row)

        self.summary = QLabel()
        self.summary.setObjectName("gfsm_path_summary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        self.target.currentIndexChanged.connect(self._changed)
        self._refresh_summary()

    def _changed(self, *_):
        self._refresh_summary()
        self._on_change()

    def _used_rows(self):
        return [row for row in self.rows if row.kind.currentData()]

    def _refresh_summary(self):
        used = self._used_rows()
        if not used:
            self.summary.setText("未启用")
            return
        text = used[0].describe()
        for row in used[1:]:
            text = f"({text}) {row.connector.currentText()} {row.describe()}"
        self.summary.setText(f"{text}  ⇒  {self.target.currentText()}")

    def set_transition(self, transition):
        transition = transition or {}
        conditions = transition.get("conditions", [])
        connectors = ["and"] + list(transition.get("connectors", []))
        self.target.setCurrentIndex(transition.get("target_state", 0))
        for slot, row in enumerate(self.rows):
            if slot < len(conditions):
                row.set_condition(conditions[slot], connectors[slot])
            else:
                row.set_condition(None)
        self._changed()

    def transition(self):
        """Return the transition dictionary or ``None`` for a disabled path."""
        kinds = [bool(row.kind.currentData()) for row in self.rows]
        count = sum(kinds)
        if count == 0:
            return None
        if kinds[:count] != [True] * count:
            raise ValueError(f"P{self.path}: 条件必须从第一行起连续填写")
        rows = self.rows[:count]
        return {
            "target_state": self.target.currentData(),
            "conditions": [row.condition() for row in rows],
            "connectors": [row.connector.currentData() for row in rows[1:]],
        }


class GeneralStateMachineWindow(QDialog):
    """Non-modal workbench editing one GFSM instance state by state."""

    def __init__(self, module_getter, title="通用状态机", parent=None):
        super().__init__(parent)
        self._module_getter = module_getter
        self._state = 0
        self._loading = False
        self._dirty = False
        self._live_state = None
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(300)
        self._live_timer.timeout.connect(self._poll_live_state)

        self.setObjectName("gfsm_window")
        self.setAccessibleName("通用状态机独立窗口")
        self.setWindowTitle(f"{title} · 通用状态机")
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setMinimumSize(980, 640)
        self.resize(1240, 800)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        heading = QLabel("GENERAL STATE MACHINE")
        heading.setObjectName("gfsm_title")
        chip = QLabel("8 状态 · 4 路径 · 3 条件")
        chip.setObjectName("gfsm_chip")
        header.addWidget(heading)
        header.addWidget(chip)
        self.live_label = QLabel("当前状态：—")
        self.live_label.setObjectName("gfsm_live")
        self.live_label.setToolTip("每 300 ms 从设备读回（READ.BACK），不缓存")
        header.addWidget(self.live_label)
        header.addStretch()
        header.addWidget(QLabel("复位默认状态"))
        self.default_combo = _state_combo()
        self.default_combo.setToolTip("立即写入；重启或复位后进入该状态")
        header.addWidget(self.default_combo)
        self.reload_btn = QPushButton("从设备读取")
        self.restart_btn = QPushButton("重启状态机")
        self.restart_btn.setToolTip("回到默认状态，不清除配置")
        header.addWidget(self.reload_btn)
        header.addWidget(self.restart_btn)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(14)
        self.state_list = QListWidget()
        self.state_list.setObjectName("gfsm_state_list")
        self.state_list.setFixedWidth(130)
        for state in range(GFSM.STATE_COUNT):
            self.state_list.addItem(f"S{state}")
        body.addWidget(self.state_list)

        editor = self._editor = QWidget()
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(8)

        self.outputs_title = QLabel()
        self.outputs_title.setProperty("role", "sectionTitle")
        editor_layout.addWidget(self.outputs_title)
        editor_layout.addWidget(self._build_outputs_panel())

        self.paths_title = QLabel()
        self.paths_title.setProperty("role", "sectionTitle")
        editor_layout.addWidget(self.paths_title)
        paths_grid = QGridLayout()
        paths_grid.setSpacing(10)
        self.path_cards = [PathCard(path, self._mark_dirty) for path in range(GFSM.PATH_COUNT)]
        for path, card in enumerate(self.path_cards):
            paths_grid.addWidget(card, path // 2, path % 2)
        editor_layout.addLayout(paths_grid)
        editor_layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        scroll.setWidget(editor)
        body.addWidget(scroll, 1)
        root.addLayout(body, 1)

        footer = QHBoxLayout()
        self.status_label = QLabel()
        self.status_label.setObjectName("gfsm_status")
        self.status_label.setWordWrap(True)
        self.apply_btn = QPushButton()
        self.apply_btn.setProperty("variant", "primary")
        footer.addWidget(self.status_label, 1)
        footer.addWidget(self.apply_btn)
        root.addLayout(footer)

        self.setStyleSheet(
            f"#gfsm_title {{ color: {UiColors.TEXT}; font-weight: 700; letter-spacing: 1px; }}"
            f"#gfsm_chip {{ color: {UiColors.PKU_WINE}; background: #F5E6EB; border: 1px solid #E5C7D2;"
            " border-radius: 8px; padding: 2px 7px; font-size: 10px; }"
            f"#gfsm_path_card, #gfsm_outputs_panel {{ background: {UiColors.SURFACE_RAISED};"
            f" border: 1px solid {UiColors.BORDER}; border-radius: 8px; }}"
            f"#gfsm_path_title {{ color: {UiColors.PKU_WINE}; font-weight: 700; }}"
            f"#gfsm_if_label {{ color: {UiColors.TEXT_MUTED}; font-weight: 700; }}"
            f"#gfsm_path_summary {{ color: {UiColors.TEXT_MUTED}; background: {UiColors.SURFACE_ALT};"
            " border-radius: 5px; padding: 5px; font-family: Menlo; font-size: 11px; }"
            f"#gfsm_status {{ color: {UiColors.TEXT_MUTED}; }}"
        )

        self.state_list.currentRowChanged.connect(self._on_state_selected)
        self.default_combo.activated.connect(self._apply_default_state)
        self.reload_btn.clicked.connect(self.reload)
        self.restart_btn.clicked.connect(self._restart)
        self.apply_btn.clicked.connect(self._apply_state)

        self.state_list.blockSignals(True)
        self.state_list.setCurrentRow(0)
        self.state_list.blockSignals(False)
        self.reload()

    def _build_outputs_panel(self):
        panel = QFrame()
        panel.setObjectName("gfsm_outputs_panel")
        grid = QGridLayout(panel)
        grid.setContentsMargins(12, 10, 12, 10)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        for column, text in enumerate(("物理输出", "来源", "固定值", "", "布尔输出")):
            label = QLabel(text)
            label.setProperty("role", "eyebrow")
            grid.addWidget(label, 0, column)

        self.route_combos = []
        self.value_edits = []
        self.bool_checks = []
        for channel in range(GFSM.PHYSICAL_CHANNEL_COUNT):
            route = QComboBox()
            route.addItem("固定值", None)
            for source in range(GFSM.PHYSICAL_CHANNEL_COUNT):
                route.addItem(f"直通 IN{source}", source)
            value = _BatchQuantityEdit(value=0, field=_PHYSICAL_FIELD)
            value.setFixedWidth(160)
            value.setToolTip("直通时该值仍保留在寄存器中，切回固定值无需重新输入")
            check = QCheckBox(f"B{channel}")
            route.currentIndexChanged.connect(self._mark_dirty)
            value.textChanged.connect(self._mark_dirty)
            check.toggled.connect(self._mark_dirty)
            grid.addWidget(QLabel(f"OUT{channel}"), channel + 1, 0)
            grid.addWidget(route, channel + 1, 1)
            grid.addWidget(value, channel + 1, 2)
            grid.addWidget(check, channel + 1, 4)
            self.route_combos.append(route)
            self.value_edits.append(value)
            self.bool_checks.append(check)
        grid.setColumnMinimumWidth(3, 24)
        grid.setColumnStretch(5, 1)
        return panel

    # ---- hardware access -------------------------------------------------

    def _module(self):
        module = self._module_getter() if self._module_getter else None
        if module is None:
            raise RuntimeError("设备未连接")
        return module

    def _report(self, text, error=False):
        color = UiColors.ERROR if error else UiColors.TEXT_MUTED
        self.status_label.setStyleSheet(f"color: {color};")
        self.status_label.setText(text)
        print(f"[gfsm] {text}")

    def _set_editor_enabled(self, enabled):
        # Greyed out when the readback fails, so stale values never look current.
        for widget in (self._editor, self.apply_btn, self.restart_btn, self.default_combo):
            widget.setEnabled(enabled)

    # ---- live state polling ---------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        self._poll_live_state()
        self._live_timer.start()

    def hideEvent(self, event):
        self._live_timer.stop()
        super().hideEvent(event)

    def _poll_live_state(self):
        """Show the state the machine is executing; the host caches nothing."""
        if self._loading:
            return
        try:
            module = self._module()
        except RuntimeError:
            self.live_label.setText("当前状态：设备未连接")
            self._highlight_live_state(None)
            return
        try:
            state = module.read_current_state()
        except Exception:
            self.live_label.setText("当前状态：读取失败")
            self._highlight_live_state(None)
            return
        if state != self._live_state:
            self._live_state = state
            self.live_label.setText("当前状态：S%d" % state)
        self._highlight_live_state(state)

    def _highlight_live_state(self, state):
        """Bold the executing state; item text stays as the editor drew it."""
        for row in range(self.state_list.count()):
            item = self.state_list.item(row)
            font = item.font()
            bold = state is not None and row == state
            if font.bold() != bold:
                font.setBold(bold)
                item.setFont(font)

    def reload(self):
        """Re-read the default state and the selected state from the FPGA."""
        try:
            module = self._module()
            default_state = module.readv("default_state") & 0x7
            outputs = module.get_state_outputs(self._state)
            transitions = [module.get_transition(self._state, path)
                           for path in range(GFSM.PATH_COUNT)]
        except Exception as exc:
            self._set_editor_enabled(False)
            self._refresh_titles()
            self._report(f"读取失败：{exc}", error=True)
            return False

        self._loading = True
        try:
            self.default_combo.setCurrentIndex(default_state)
            for state in range(GFSM.STATE_COUNT):
                suffix = "  · 默认" if state == default_state else ""
                self.state_list.item(state).setText(f"S{state}{suffix}")
            for channel in range(GFSM.PHYSICAL_CHANNEL_COUNT):
                route = outputs["input_routes"][channel]
                self.route_combos[channel].setCurrentIndex(0 if route is None else route + 1)
                self.value_edits[channel].set_quantity_value(outputs["physical_outputs"][channel])
                self.bool_checks[channel].setChecked(outputs["boolean_outputs"][channel])
            for card, transition in zip(self.path_cards, transitions):
                card.set_transition(transition)
        finally:
            self._loading = False
        self._dirty = False
        self._set_editor_enabled(True)
        self._refresh_titles()
        self._report(f"已从设备读取 S{self._state}")
        return True

    def _collect_state(self):
        physical = []
        for channel, edit in enumerate(self.value_edits):
            value = edit.quantity_value()
            if value is None:
                raise ValueError(f"OUT{channel} 固定值无效")
            physical.append(int(value))
        return {
            "physical_outputs": physical,
            "boolean_outputs": [check.isChecked() for check in self.bool_checks],
            "input_routes": [combo.currentData() for combo in self.route_combos],
            "transitions": [card.transition() for card in self.path_cards],
        }

    def _apply_state(self):
        state = self._state
        try:
            config = self._collect_state()
        except Exception as exc:
            self._report(f"输入有误：{exc}", error=True)
            return
        try:
            module = self._module()
            module.set_state_outputs(
                state, config["physical_outputs"], config["boolean_outputs"],
                input_routes=config["input_routes"],
            )
            for path, transition in enumerate(config["transitions"]):
                if transition is None:
                    module.clear_transition(state, path)
                else:
                    module.set_transition(state, path, transition["target_state"],
                                          transition["conditions"], transition["connectors"])
        except Exception as exc:
            self._report(f"写入 S{state} 失败：{exc}；已回读设备当前值", error=True)
            self.reload()
            return
        if self.reload():
            self._report(f"已写入并回读 S{state}")

    def _apply_default_state(self, index):
        try:
            self._module().set_default_state(index)
        except Exception as exc:
            self._report(f"设置默认状态失败：{exc}", error=True)
        self._reload_keep_edits()

    def _restart(self):
        try:
            self._module().restart()
            self._report("状态机已重启，回到默认状态")
        except Exception as exc:
            self._report(f"重启失败：{exc}", error=True)

    def _reload_keep_edits(self):
        """Refresh only the default-state marker so unsaved edits survive."""
        try:
            default_state = self._module().readv("default_state") & 0x7
        except Exception as exc:
            self._report(f"读取默认状态失败：{exc}", error=True)
            return
        self.default_combo.setCurrentIndex(default_state)
        for state in range(GFSM.STATE_COUNT):
            suffix = "  · 默认" if state == default_state else ""
            self.state_list.item(state).setText(f"S{state}{suffix}")
        self._report(f"默认状态为 S{default_state}")

    # ---- UI state --------------------------------------------------------

    def _mark_dirty(self, *_):
        if self._loading or self._dirty:
            return
        self._dirty = True
        self._refresh_titles()
        self._report(f"S{self._state} 有未写入的修改")

    def _refresh_titles(self):
        mark = " *" if self._dirty else ""
        self.outputs_title.setText(f"S{self._state} 输出{mark}")
        self.paths_title.setText(
            f"S{self._state} 跳转条件{mark}　按 P0 → P3 依次检查，首个成立者生效；条件自上而下依次结合"
        )
        self.apply_btn.setText(f"写入 S{self._state}")

    def _on_state_selected(self, row):
        if row < 0 or row == self._state:
            return
        if self._dirty:
            answer = QMessageBox.question(
                self, "未写入的修改",
                f"S{self._state} 的修改尚未写入设备，切换将丢弃这些修改。是否继续？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.state_list.blockSignals(True)
                self.state_list.setCurrentRow(self._state)
                self.state_list.blockSignals(False)
                return
        self._state = row
        self.reload()
