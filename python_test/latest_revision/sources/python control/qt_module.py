from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QGraphicsItem, QDialog, QFormLayout, QLineEdit, QCheckBox, QPushButton,
    QToolTip, QComboBox, QMessageBox,
)
# 导入PySide6的QtCore模块中的相关类
from PySide6.QtCore import Qt, QPointF, QRectF
# 导入PySide6.QtGui模块中的相关类
from PySide6.QtGui import QPen, QBrush, QPainterPath, QColor, QFont
import math
import numpy as np
from decimal import Decimal
from qt_module_schema import PID_SCHEMA, ACCM_SCHEMA, SCLR_SCHEMA, FIRF_SCHEMA, LTRN_SCHEMA, PDH_SCHEMA, SCLO_SCHEMA, IIR_SCHEMA
from qt_ui_theme import UiColors, draw_node_chrome
# Compatibility exports for callers that historically imported these names
# from qt_module. New code should import them from their focused modules.
from qt_quantity_edit import QuantityLineEdit
from qt_pid_tuning import (
    PIDManualTuningPanel, PIDParamCanvas, PIDResponseWindow, PIDSliderSpec,
)
from qt_filter_designer import (
    FIRDesignModel, FIRDesignerWidget, FIRDesignerWindow, FIRResponseCanvas,
    IIRDesignModel, IIRDesignerWidget, IIRDesignerWindow, IIRResponseCanvas,
)

_PARAM_APPLY_HANDLER = None
_PARAM_OPEN_HANDLER = None
_CACHE_MISSING = object()


def _validate_special_parameter_value(field: dict, key: str, value) -> None:
    """Reject non-finite numeric values unless the field explicitly allows them."""
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number, Decimal)):
        return
    number = float(value)
    if math.isnan(number):
        raise ValueError("NaN is not a supported parameter value")
    if not math.isinf(number):
        return
    special = "-inf" if number < 0.0 else "inf"
    if special not in set(field.get("special_values", ())):
        raise ValueError(f"{special} is not supported for {key}")

def set_param_apply_handler(handler):
    global _PARAM_APPLY_HANDLER
    _PARAM_APPLY_HANDLER = handler

def set_param_open_handler(handler):
    global _PARAM_OPEN_HANDLER
    _PARAM_OPEN_HANDLER = handler

def _dispatch_param_apply(node, params):
    scene = node.scene() if node is not None else None
    if scene is None and node is not None:
        scene = getattr(node, "_parameter_owner_scene", None)
    local_handler = getattr(scene, "param_apply_handler", None) if scene is not None else None
    if callable(local_handler):
        try:
            local_handler(node, params)
        except Exception as exc:
            print(f"[param] local apply failed: {exc}")
        return
    if _PARAM_APPLY_HANDLER:
        _PARAM_APPLY_HANDLER(node, params)

def _dispatch_param_open(node):
    if _PARAM_OPEN_HANDLER:
        try:
            return bool(_PARAM_OPEN_HANDLER(node))
        except Exception as exc:
            print(f"[param] open panel failed: {exc}")
    return False


class ParamDialog(QDialog):
    def __init__(self, schema: list[dict], values: dict, parent = None, apply_callback = None, companion_widget_factory = None, defer_rolling_apply = False):
        super().__init__(parent)
        self.setWindowTitle("参数修改")
        self._editors = {}
        self._fields = {}
        self._apply_callback = apply_callback
        self._defer_rolling_apply = defer_rolling_apply
        self._committed_values = {}
        self._enter_committed_keys = set()
        self._companion_widget = None
        self._pid_tuning_panel = None
        self._companion_refresh_suspended = False

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        form_host = QWidget(self)
        layout = QFormLayout(form_host)
        root.addWidget(form_host, 0)

        if callable(companion_widget_factory):
            self._companion_widget = companion_widget_factory(self)
            if self._companion_widget is not None:
                if isinstance(self._companion_widget, PIDParamCanvas):
                    available_keys = {field.get("key") for field in schema}
                    self._pid_tuning_panel = PIDManualTuningPanel(
                        self,
                        available_keys=available_keys,
                    )
                    self._pid_tuning_panel.parameter_changed.connect(
                        self._apply_pid_tuning_parameter
                    )
                    self._companion_widget.parameter_changed.connect(
                        self._apply_pid_tuning_parameter
                    )
                    root.addWidget(self._pid_tuning_panel, 0)
                root.addWidget(self._companion_widget, 0)

        for field in schema:
            key = field["key"]
            label = field.get("label", key)
            ftype = field.get("type", "str")
            self._fields[key] = field

            control_mode = field.get("ui_control")
            if control_mode == "flip_toggle":
                w = QPushButton()
                w.setCheckable(True)
                w.setChecked(bool(values.get(key, field.get("default", False))))
                self._set_toggle_button_text(w, label, w.isChecked())
                w.toggled.connect(lambda checked, k=key, t=label, btn=w: self._apply_toggle_field(k, t, btn, checked))
                self._editors[key] = ("flip_toggle", w)
                layout.addRow(label, w)
                continue

            if control_mode == "flip_pulse":
                w = QPushButton(label)
                w.setCheckable(False)
                w.clicked.connect(lambda _checked=False, k=key: self._apply_pulse_field(k))
                self._editors[key] = ("flip_pulse", w)
                layout.addRow(label, w)
                continue

            if ftype == "int":
                w = QuantityLineEdit(
                    value=int(values.get(key, field.get("default", 0))),
                    field=field,
                    report_callback=lambda k=key: self._apply_quantity_report(k),
                    roll_finished_callback=lambda k=key: self._apply_field(k),
                )
                self._editors[key] = ("int_qty", w)
            elif ftype == "float":
                w = QuantityLineEdit(
                    value=float(values.get(key, field.get("default", 0.0))),
                    field=field,
                    report_callback=lambda k=key: self._apply_quantity_report(k),
                    roll_finished_callback=lambda k=key: self._apply_field(k),
                )
                self._editors[key] = ("float_qty", w)
            elif ftype == "bool":
                w = QCheckBox()
                w.setChecked(bool(values.get(key, field.get("default", False))))
                w.toggled.connect(lambda _checked=False, k=key: self._apply_field(k))
                self._editors[key] = (ftype, w)
            elif ftype == "choice":
                w = QComboBox()
                for option in field.get("options", []):
                    if isinstance(option, dict):
                        option_value = option.get("value")
                        w.addItem(str(option.get("label", option_value)), option_value)
                    else:
                        w.addItem(str(option), option)
                initial_value = values.get(key, field.get("default"))
                initial_index = w.findData(initial_value)
                if initial_index >= 0:
                    w.setCurrentIndex(initial_index)
                w.currentIndexChanged.connect(
                    lambda _index=-1, k=key: self._apply_field(k)
                )
                self._editors[key] = (ftype, w)
            else:
                w = QLineEdit()
                w.setText(str(values.get(key, field.get("default", ""))))
                self._bind_text_events(key, w)
                self._editors[key] = (ftype, w)

            layout.addRow(label, w)
            if isinstance(w, QLineEdit):
                w.textChanged.connect(lambda _text, k=key: self._refresh_companion(k))
            elif isinstance(w, QCheckBox):
                w.toggled.connect(lambda _checked, k=key: self._refresh_companion(k))
            elif isinstance(w, QComboBox):
                w.currentIndexChanged.connect(
                    lambda _index, k=key: self._refresh_companion(k)
                )

        for key in self._editors.keys():
            try:
                self._committed_values[key] = self._value_from_editor(key)
            except Exception:
                continue
        self._refresh_companion()

    def _preview_value_from_editor(self, key: str):
        ftype, widget = self._editors[key]
        if ftype in {"int_qty", "float_qty"}:
            value = widget.preview_quantity_value()
            if value is None:
                raise ValueError("Invalid quantity input")
            return int(value) if ftype == "int_qty" and float(value).is_integer() else float(value)
        if ftype in {"bool", "flip_toggle"}:
            return bool(widget.isChecked())
        if ftype == "choice":
            return widget.currentData()
        if ftype == "flip_pulse":
            return None
        return widget.text()

    def _refresh_companion(self, changed_key=None) -> None:
        if self._companion_refresh_suspended:
            return
        if self._companion_widget is None and self._pid_tuning_panel is None:
            return

        preview_values = dict(self._committed_values)
        for key in self._editors:
            try:
                preview_values[key] = self._preview_value_from_editor(key)
            except Exception:
                continue

        if self._pid_tuning_panel is not None:
            self._pid_tuning_panel.set_parameters(preview_values)

        setter = getattr(self._companion_widget, "set_parameters", None)
        if callable(setter):
            setter(preview_values, changed_key=changed_key)

    def _apply_pid_tuning_parameter(self, key: str, value: float) -> None:
        editor = self._editors.get(key)
        if editor is None:
            return
        ftype, widget = editor
        if ftype not in {"int_qty", "float_qty"}:
            return

        widget.set_quantity_value(int(round(value)) if ftype == "int_qty" else float(value))
        self._refresh_companion(key)
        if self._apply_callback and not self._apply_field(key):
            committed_value = self._committed_values.get(key)
            if committed_value is not None:
                widget.set_quantity_value(committed_value)
            self._refresh_companion(key)

    def _bind_text_events(self, key: str, widget: QLineEdit) -> None:
        widget.returnPressed.connect(lambda k=key: self._apply_field_on_enter(k))
        widget.editingFinished.connect(lambda k=key: self._revert_if_not_committed(k))

    def _apply_field_on_enter(self, key: str) -> None:
        if self._apply_field(key):
            self._enter_committed_keys.add(key)
        else:
            self._restore_committed_value(key)

    def _revert_if_not_committed(self, key: str) -> None:
        if key in self._enter_committed_keys:
            self._enter_committed_keys.discard(key)
            return
        self._restore_committed_value(key)

    def _restore_committed_value(self, key: str) -> None:
        if key not in self._committed_values or key not in self._editors:
            return

        ftype, widget = self._editors[key]
        value = self._committed_values[key]

        if ftype == "bool":
            widget.blockSignals(True)
            widget.setChecked(bool(value))
            widget.blockSignals(False)
            return

        if ftype == "flip_toggle":
            checked = bool(value)
            widget.blockSignals(True)
            widget.setChecked(checked)
            widget.blockSignals(False)
            label = self._fields.get(key, {}).get("label", key)
            self._set_toggle_button_text(widget, label, checked)
            return

        if ftype == "flip_pulse":
            return

        if ftype == "choice":
            index = widget.findData(value)
            if index >= 0:
                widget.blockSignals(True)
                widget.setCurrentIndex(index)
                widget.blockSignals(False)
            return

        if ftype in {"int_qty", "float_qty"}:
            return

        widget.setText("" if value is None else str(value))

    def _value_from_editor(self, key: str, preserve_roll: bool = False):
        ftype, w = self._editors[key]
        field = self._fields.get(key, {})
        min_v = field.get("min", None)
        max_v = field.get("max", None)

        if ftype == "int_qty":
            si = w.quantity_value(preserve_roll=preserve_roll)
            if si is None:
                raise ValueError("Invalid quantity input")
            integer_value = Decimal(str(si))
            if integer_value != integer_value.to_integral_value():
                raise ValueError("Integer parameter requires an integer value")
            value = int(integer_value)
            if min_v is not None and value < min_v:
                raise ValueError(f"Value is below minimum {min_v}")
            if max_v is not None and value > max_v:
                raise ValueError(f"Value is above maximum {max_v}")
            return value

        if ftype == "float_qty":
            si = w.quantity_value(preserve_roll=preserve_roll)
            if si is None:
                raise ValueError("Invalid quantity input")
            value = float(si)
            _validate_special_parameter_value(field, key, value)
            if math.isinf(value):
                return value
            if min_v is not None and value < min_v:
                raise ValueError(f"Value is below minimum {min_v}")
            if max_v is not None and value > max_v:
                raise ValueError(f"Value is above maximum {max_v}")
            return value

        if ftype == "bool":
            return bool(w.isChecked())
        if ftype == "flip_toggle":
            return bool(w.isChecked())
        if ftype == "flip_pulse":
            return None
        if ftype == "choice":
            return w.currentData()
        return w.text()

    def _set_toggle_button_text(self, button: QPushButton, label: str, checked: bool):
        state_text = "按下" if checked else "弹起"
        button.setText(f"{label}: {state_text}")

    def _apply_toggle_field(self, key: str, label: str, button: QPushButton, checked: bool):
        self._set_toggle_button_text(button, label, checked)
        if not self._apply_callback:
            return
        self._apply_callback({key: bool(checked)})
        self._committed_values[key] = bool(checked)

    def _apply_pulse_field(self, key: str):
        if not self._apply_callback:
            return
        self._apply_callback({key: None})

    def _apply_quantity_report(self, key: str) -> bool:
        if self._defer_rolling_apply:
            _kind, editor = self._editors[key]
            if editor.core.state == editor.core.ROLLING:
                return False
        return self._apply_field(key, preserve_roll=not self._defer_rolling_apply)

    def _apply_field(self, key: str, preserve_roll: bool = False) -> bool:
        if not self._apply_callback:
            return False
        try:
            value = self._value_from_editor(key, preserve_roll=preserve_roll)
            self._apply_callback({key: value})
            self._committed_values[key] = value
            return True
        except Exception as exc:
            QMessageBox.warning(self, "参数错误", str(exc))
            return False

    def _apply_all_fields(self) -> None:
        if not self._apply_callback:
            return
        try:
            payload = {}
            for key in self._batch_keys:
                payload[key] = self._value_from_editor(key)
            if payload:
                self._apply_callback(payload)
                self._committed_values.update(payload)
        except Exception as exc:
            QMessageBox.warning(self, "参数错误", str(exc))

    def values(self) -> dict:
        out = {}
        for key in self._editors.keys():
            try:
                out[key] = self._value_from_editor(key)
            except Exception:
                continue
        return out

    def set_values(self, values: dict) -> None:
        if not isinstance(values, dict):
            return

        self._companion_refresh_suspended = True
        try:
            for key, value in values.items():
                editor = self._editors.get(key)
                if editor is None:
                    continue

                ftype, widget = editor
                if ftype == "bool":
                    widget.blockSignals(True)
                    widget.setChecked(bool(value))
                    widget.blockSignals(False)
                elif ftype == "flip_toggle":
                    checked = bool(value)
                    widget.blockSignals(True)
                    widget.setChecked(checked)
                    widget.blockSignals(False)
                    label = self._fields.get(key, {}).get("label", key)
                    self._set_toggle_button_text(widget, label, checked)
                elif ftype == "flip_pulse":
                    pass
                elif ftype == "choice":
                    index = widget.findData(value)
                    if index >= 0:
                        widget.blockSignals(True)
                        widget.setCurrentIndex(index)
                        widget.blockSignals(False)
                elif ftype in {"int_qty", "float_qty"}:
                    if widget.should_defer_external_update(value):
                        widget.defer_external_value(value)
                        self._committed_values[key] = value
                        continue
                    widget.set_quantity_value(0 if value is None else value)
                else:
                    widget.setText("" if value is None else str(value))

                self._committed_values[key] = value
        finally:
            self._companion_refresh_suspended = False

        self._enter_committed_keys.clear()
        self._refresh_companion()

class SpecialMethodDialog(QDialog):
    def __init__(self, methods: list[dict], parent=None, apply_callback=None, initial_values=None):
        super().__init__(parent)
        self.setWindowTitle("特殊方法")
        self._methods = methods or []
        self._apply_callback = apply_callback
        self._method_map = {m["name"]: m for m in self._methods if "name" in m}
        self._initial_values = initial_values or {}
        self._param_editors = {}

        root = QVBoxLayout(self)
        self._method_combo = QComboBox()
        for m in self._methods:
            method_name = m.get("name")
            method_label = m.get("label", method_name)
            self._method_combo.addItem(method_label, method_name)
        root.addWidget(self._method_combo)

        self._form = QFormLayout()
        root.addLayout(self._form)

        btn_row = QHBoxLayout()
        self._apply_btn = QPushButton("应用")
        self._apply_btn.clicked.connect(self._apply_selected_method)
        btn_row.addWidget(self._apply_btn)
        root.addLayout(btn_row)

        self._method_combo.currentIndexChanged.connect(self._rebuild_param_form)
        self._rebuild_param_form()

    def _clear_form(self):
        while self._form.rowCount() > 0:
            self._form.removeRow(0)
        self._param_editors.clear()

    def _current_method(self):
        name = self._method_combo.currentData()
        return self._method_map.get(name)

    def _rebuild_param_form(self):
        self._clear_form()
        method = self._current_method()
        if not method:
            return

        method_name = method.get("name")
        method_initials = self._initial_values.get(method_name, {}) if method_name else {}

        for field in method.get("params", []):
            key = field["key"]
            label = field.get("label", key)
            ftype = field.get("type", "str")
            init_value = method_initials.get(key, field.get("default"))

            if ftype == "int":
                w = QuantityLineEdit(value=int(init_value if init_value is not None else 0), field=field)
            elif ftype == "float":
                w = QuantityLineEdit(value=float(init_value if init_value is not None else 0.0), field=field)
            elif ftype == "choice":
                w = QComboBox()
                for option in field.get("options", []):
                    if isinstance(option, dict):
                        w.addItem(str(option.get("label", option.get("value", ""))), option.get("value"))
                    else:
                        w.addItem(str(option), option)
                default_value = init_value
                if default_value is not None:
                    idx = w.findData(default_value)
                    if idx >= 0:
                        w.setCurrentIndex(idx)
            else:
                w = QLineEdit()
                w.setText(str(init_value if init_value is not None else ""))

            self._param_editors[key] = (ftype, w)
            self._form.addRow(label, w)

    def _collect_args(self):
        args = {}
        for key, (ftype, w) in self._param_editors.items():
            if ftype == "int":
                si = w.quantity_value()
                if si is None:
                    raise ValueError(f"Invalid value for {key}")
                integer_value = Decimal(str(si))
                if integer_value != integer_value.to_integral_value():
                    raise ValueError(f"Integer parameter {key} requires an integer value")
                args[key] = int(integer_value)
            elif ftype == "float":
                si = w.quantity_value()
                if si is None:
                    raise ValueError(f"Invalid value for {key}")
                args[key] = float(si)
            elif ftype == "choice":
                args[key] = w.currentData()
            else:
                args[key] = w.text()
        return args

    def _apply_selected_method(self):
        method = self._current_method()
        if not method or not self._apply_callback:
            return
        try:
            method_name = method["name"]
            args = self._collect_args()
            self._apply_callback(method_name, args)
            self._initial_values[method_name] = dict(args)
            QMessageBox.information(self, "成功", "特殊方法已应用")
        except Exception as exc:
            QMessageBox.critical(self, "失败", f"特殊方法执行失败:\n{exc}")

class PortItem(QGraphicsItem):
    """
    表示节点上的输入/输出端口的图形项类
    """
    COLOR_POOL = [
        "#E74C3C",  "#3498DB",  "#2ECC71",  "#F39C12",  "#9B59B6",
        "#1ABC9C",  "#E91E63",  "#FF5722",  "#00BCD4",  "#FFEB3B",
        "#8BC34A",  "#FF9800",  "#673AB7",  "#03A9F4",  "#CDDC39",
        "#FFC107",  "#009688",  "#795548",  "#607D8B",
    ]

    def __init__(self, parent, port_type, index, signals = [""], radius=6):
        super().__init__(parent)
        self.parent_node = parent
        self.port_type = port_type
        self.index = index
        self.radius = radius
        self.connections = []
        self.signals = signals
        self.manual_turn_distance = None
        self.manual_bypass_y = None
        self.manual_reverse_h_extend = None

        if self.port_type == 'out':
            self.line_color = self._assign_unique_color()
        else:
            self.line_color = None

        if self.port_type == 'in':
            self.brush = QBrush(QColor("#3CE75B"))
        else:
            self.brush = QBrush(QColor("#E74C3C"))

        self.setAcceptHoverEvents(True)
        self.setZValue(10)
        self._update_tooltip()

        # amount to extend the visible line out from the port circle
        self._line_extend = 40

    def _assign_unique_color(self):
        if self.parent_node:
            unique_id = id(self.parent_node) + self.index
        else:
            unique_id = id(self) + self.index
        color_index = unique_id % len(self.COLOR_POOL)
        return self.COLOR_POOL[color_index]

    def boundingRect(self):
        # 给信号标记留出足够的边界，避免被裁剪
        extra_x = 16   # 覆盖 marker_x 附近 + 图形宽度 + 笔宽余量
        extra_y = 18   # 覆盖 top_y=-10 的上方半径、以及下方菱形/方块

        if self.port_type == 'out':
            return QRectF(
                -self.radius,
                -self.radius - extra_y,
                2 * self.radius + self._line_extend + extra_x,
                2 * self.radius + 2 * extra_y
            )
        else:
            return QRectF(
                -self._line_extend - self.radius - extra_x,
                -self.radius - extra_y,
                2 * self.radius + self._line_extend + extra_x,
                2 * self.radius + 2 * extra_y
            )
    def paint(self, painter, option, widget):
        painter.setBrush(self.brush)
        painter.setPen(QPen(QColor(UiColors.TEXT_ON_DARK), 1))
        painter.drawEllipse(-self.radius, -self.radius, 2*self.radius, 2*self.radius)

        # draw the outward short wire from the port center
        painter.save()
        line_pen = QPen(QColor(self.line_color) if self.line_color else Qt.gray, 2)
        line_pen.setCapStyle(Qt.RoundCap)
        line_pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(line_pen)
        line_y = self.radius + 4   # 你可以改成 +3/+6 来微调高度
        if self.port_type == 'out':
            x2 = self._line_extend
            painter.drawLine(line_y-1, 0, x2, 0)
            marker_x = x2 - 6
        else:
            x2 = -self._line_extend
            painter.drawLine(line_y-17, 0, x2, 0)
            marker_x = x2 + 6

        # draw markers for signal types above/below the wire
        self._draw_signal_markers(painter, marker_x,line_y,side="top")
        painter.restore()

    def _draw_signal_markers(self, painter, x_pos, line_y, side="top"):
        """
        将所有信号标记绘制在横线同一侧（默认上方）。
        x_pos: 标记中心的参考x
        line_y: 横线y坐标
        side: "top" 或 "bottom"
        """
        # 统一画在同一侧
        if side == "bottom":
            y_base = line_y + 10
        else:
            y_base = line_y - 20

        # 不再�� top/bottom，两侧规则合并
        kind_map = {
            "level": "tick",          # 五角星
            "phase": "circle",        # 圆形
            "differential": "diamond",# 菱形
            "bool": "square",         # 方形
        }

        signals = self.signals if isinstance(self.signals, (list, tuple, set)) else [self.signals]
        items = []
        unknown = []
        for s in signals:
            if not s:
                continue
            key = str(s).lower()
            kind = kind_map.get(key)
            if kind:
                items.append((key, kind))
            else:
                unknown.append(key)

        pen = QPen(Qt.white, 1)
        brush = QBrush(Qt.white)
        painter.setPen(pen)
        painter.setBrush(brush)

        # 同一侧横向排布
        h_step = 10
        n = len(items)
        if n:
            start_x = x_pos - (n - 1) * h_step / 2
            for i, (k, kind) in enumerate(items):
                sx = start_x + i * h_step

                if kind == "tick":
                    outer_r = 4
                    inner_r = 1.6
                    path = QPainterPath()
                    for j in range(10):
                        angle_deg = -90 + j * 36
                        r = outer_r if j % 2 == 0 else inner_r
                        angle = math.radians(angle_deg)
                        px = sx + r * math.cos(angle)
                        py = y_base + r * math.sin(angle)
                        if j == 0:
                            path.moveTo(px, py)
                        else:
                            path.lineTo(px, py)
                    path.closeSubpath()
                    painter.drawPath(path)
                    painter.fillPath(path, brush)

                elif kind == "circle":
                    painter.drawEllipse(sx - 3, y_base - 3, 6, 6)

                elif kind == "square":
                    painter.drawRect(sx - 3, y_base - 3, 6, 6)

                elif kind == "diamond":
                    pts = [
                        QPointF(sx, y_base - 4),
                        QPointF(sx + 4, y_base),
                        QPointF(sx, y_base + 4),
                        QPointF(sx - 4, y_base),
                    ]
                    path = QPainterPath()
                    path.moveTo(pts[0])
                    path.lineTo(pts[1])
                    path.lineTo(pts[2])
                    path.lineTo(pts[3])
                    path.closeSubpath()
                    painter.drawPath(path)

        # unknown 也统一画在同一侧（小三角）
        n_u = len(unknown)
        if n_u:
            start_x = x_pos - (n_u - 1) * h_step / 2
            for i, _k in enumerate(unknown):
                sx = start_x + i * h_step
                pts = [QPointF(sx, y_base - 4), QPointF(sx - 4, y_base + 2.4), QPointF(sx + 4, y_base + 2.4)]
                path = QPainterPath()
                path.moveTo(pts[0])
                path.lineTo(pts[1])
                path.lineTo(pts[2])
                path.closeSubpath()
                painter.drawPath(path)
    def has_connection(self):
        return len(self.connections) > 0

    def get_connection(self):
        return self.connections[0] if self.connections else None

    def get_turn_distance(self):
        if self.manual_turn_distance is not None:
            return self.manual_turn_distance
        base_distance = 50
        increment = 7
        return base_distance + (self.index * increment)

    def get_bypass_offset(self):
        if self.manual_bypass_y is not None:
            if self.parent_node:
                start_node_top = self.parent_node.scenePos().y() - self.parent_node.height / 2
                return start_node_top - self.manual_bypass_y
            else:
                return self.scenePos().y() - 10 - self.manual_bypass_y
        base_offset = 50
        increment = 7
        return base_offset + (self.index * increment)

    def get_reverse_h_extend(self):
        if self.manual_reverse_h_extend is not None:
            return self.manual_reverse_h_extend
        base_extend = 50
        increment = 7
        return base_extend + (self.index * increment)
    
    def get_signals(self):
        return self.signals

    def _format_signal_text(self):
            # 1) 规范化 signals 为列表
            signals = self.signals if isinstance(self.signals, (list, tuple, set)) else [self.signals]
            signals = [str(s).lower() for s in signals if s not in (None, "")]

            if not signals:
                return "信号类型：无"

            # 2) 映射到你想显示的名字
            name_map = {
                "level":        "★ Level（幅度）实线",
                "phase":        "● Phase（相位）虚线",
                "bool":         "■ Bool（布尔）",
                "differential": "◆ Differential（差分）点划线",
            }

            pretty = [name_map.get(s, s) for s in signals]

            # 3) 你想要的格式（示例：多行）
            return "信号类型：\n- " + "\n- ".join(pretty)

    def _build_tooltip(self):
        node_name = self.parent_node.name if self.parent_node else getattr(self, "name", "Port")
        port_label = f"{self.port_type}{self.index + 1}"
        return f"{node_name} {port_label}\n{self._format_signal_text()}"

    def _update_tooltip(self):
        self.setToolTip(self._build_tooltip())

    def hoverEnterEvent(self, event):
        self._update_tooltip()
        QToolTip.showText(event.screenPos(), self.toolTip())
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        QToolTip.hideText()
        super().hoverLeaveEvent(event)
    
class NodeItem(QGraphicsItem):
    def __init__(self, name, component_name, index, position, num_inputs, num_outputs):
        super().__init__()
        self.name = name
        self.width = 140
        self.height = 180
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs_signals = []
        self.outputs_signals = []
        self.setPos(position)

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)

        self.in_ports = []
        self.out_ports = []
        self.edges = []
        self._special_method_args = {}
        self._pending_cache_state = None

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.activate_parameter_editor():
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def activate_parameter_editor(self) -> bool:
        """Open this node's parameter UI through the integrated or modal path."""
        scene = self.scene()
        local_handler = getattr(scene, "param_open_handler", None) if scene is not None else None
        if callable(local_handler):
            try:
                return bool(local_handler(self))
            except Exception as exc:
                print(f"[param] local open panel failed: {exc}")
                return False
        if _dispatch_param_open(self):
            return True
        if not self.param_schema() and not self.special_methods_schema():
            return False
        self.open_param_dialog()
        return True

    def param_schema(self) -> list[dict]:
        return []
    
    def get_params(self) -> dict:
        return {}
    
    def set_params(self, params: dict) -> None:
        pass

    def special_methods_schema(self) -> list[dict]:
        return []

    def _stage_param_cache_update(self, params: dict) -> None:
        if not isinstance(params, dict) or not params:
            self._pending_cache_state = None
            return
        previous = {}
        current = getattr(self, "_params", None)
        if not isinstance(current, dict):
            self._pending_cache_state = None
            return
        for key, value in params.items():
            previous[key] = current.get(key, _CACHE_MISSING)
            current[key] = value
        self._pending_cache_state = ("params", previous)

    def _stage_special_method_cache_update(self, method_name: str, args: dict) -> None:
        if not method_name:
            self._pending_cache_state = None
            return
        previous = self._special_method_args.get(method_name, _CACHE_MISSING)
        self._special_method_args[method_name] = dict(args or {})
        self._pending_cache_state = ("special_method", method_name, previous)

    def _commit_pending_cache_update(self) -> None:
        self._pending_cache_state = None

    def _rollback_pending_cache_update(self) -> None:
        pending = self._pending_cache_state
        self._pending_cache_state = None
        if not pending:
            return
        kind = pending[0]
        if kind == "params":
            previous = pending[1]
            current = getattr(self, "_params", None)
            if not isinstance(current, dict):
                return
            for key, old_value in previous.items():
                if old_value is _CACHE_MISSING:
                    current.pop(key, None)
                else:
                    current[key] = old_value
            return
        if kind == "special_method":
            method_name = pending[1]
            old_value = pending[2]
            if old_value is _CACHE_MISSING:
                self._special_method_args.pop(method_name, None)
            else:
                self._special_method_args[method_name] = old_value

    def apply_special_method(self, method_name: str, args: dict) -> None:
        self._stage_special_method_cache_update(method_name, args)
        self._notify_param_change({"__special_method__": method_name, "args": args})

    def _notify_param_change(self, params: dict) -> None:
        if params:
            _dispatch_param_apply(self, params)

    def open_param_dialog(self):
        schema = self.param_schema()
        special_methods = self.special_methods_schema()

        if not schema and not special_methods:
            return

        parent = QApplication.activeWindow()
        if schema:
            dig = ParamDialog(schema, self.get_params(), parent=parent, apply_callback=self.set_params)
            dig.exec()
        if special_methods:
            special_dig = SpecialMethodDialog(
                special_methods,
                parent=parent,
                apply_callback=self.apply_special_method,
                initial_values=self._special_method_args,
            )
            special_dig.exec()

    def _create_ports(self):
        self._apply_adaptive_size()

        if self.num_inputs > 0:
            port_spacing_in = self.height / (self.num_inputs + 1)
        if self.num_outputs > 0:
            port_spacing_out = self.height / (self.num_outputs + 1)

        for i in range(self.num_inputs):
            port = PortItem(self, 'in', i, self.inputs_signals[i])
            y_offset = -self.height/2 + port_spacing_in * (i + 1)
            port.setPos(-self.width/2, y_offset)
            self.in_ports.append(port)

        for i in range(self.num_outputs):
            port = PortItem(self, 'out', i, self.outputs_signals[i])
            y_offset = -self.height/2 + port_spacing_out * (i + 1)
            port.setPos(self.width/2, y_offset)
            self.out_ports.append(port)

    def boundingRect(self):
        return QRectF(-self.width/2, -self.height/2, self.width, self.height)

    def _apply_adaptive_size(self):
        max_ports = max(int(self.num_inputs), int(self.num_outputs))

        # 按 max(输入, 输出) 分档，整体尺寸较之前更紧凑。
        if max_ports <= 1:
            self.width = 128
            self.height = 84
        elif max_ports == 2:
            self.width = 128
            self.height = 108
        elif max_ports == 3:
            self.width = 128
            self.height = 132
        elif max_ports == 4:
            self.width = 128
            self.height = 156
        else:
            self.width = 128
            self.height = 180

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            for edge in self.edges:
                edge.update_path()
        return super().itemChange(change, value)
    
    def get_num_inputs(self):
        return self.num_inputs
    
    def get_num_outputs(self):
        return self.num_outputs

class ModulePID(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 2, num_outputs = 1):
        if index == 0:
            name = "PIDC"
        else:
            name = f"PID{index + 1}"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["RESET", "IN"]
        self.outputs = ["OUT"]
        self.inputs_display_name = ["关闭", "误差信号"]
        self.outputs_display_name = ["反馈信号"]
        self.inputs_signals = [["bool"], ["level", "phase"]]
        self.outputs_signals = [["level", "differential"]]
        self.maxm = 2
        self.setPos(position)
        self.schema = PID_SCHEMA
        self.free_mode = True
        self._params = {}
        self._init_params()

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)

        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())

        painter.setPen(Qt.white)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)

        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)
        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)

        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")
        
        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 65, port_pos.y() - 8, 57, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        field_map = {field.get("key"): field for field in self.schema}
        for key, value in params.items():
            _validate_special_parameter_value(field_map.get(key, {}), key, value)
        self._stage_param_cache_update(params)
        self._notify_param_change(params)

class ModuleAccumulator(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 5, num_outputs = 2):
        if index == 0:
            name = "ACCM"
        else:
            name = f"ACC{index + 1}"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["ERROR_IN", "BIAS_IN", "RESET", "PAUSE", "LF_RESET"]
        self.outputs = ["SLOW_OUT", "FAST_OUT"]
        self.inputs_display_name = ["误差信号", "频率偏置", "关闭", "暂停", "关闭锁相环PID"]
        self.outputs_display_name = ["分频输出", "默认输出"]
        self.inputs_signals = [["level", "phase"], ["differential"], ["bool"], ["bool"], ["bool"]]
        self.outputs_signals = [["level", "phase"], ["level", "phase"]]
        self.maxm = 2
        self.setPos(position)
        self.free_mode = True
        self.schema = ACCM_SCHEMA
        self._params = {}
        self._init_params()

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())

        painter.setPen(Qt.white)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)

        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)
        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")
        
        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 80, port_pos.y() - 8, 72, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        self._stage_param_cache_update(params)
        self._notify_param_change(params)

class ModuleBase(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 2, num_outputs = 1):
        if component_name == "三角函数运算器":
            if index == 0:
                name = "TRIG"
            else:
                name = f"TRI{index + 1}"
            super().__init__(name, component_name, index, position, 1, 2)
            self.num_inputs = 1
            self.num_outputs = 2
        elif component_name == "反三角函数运算器":
            if index == 0:
                name = "ATAN"
            else:
                name = f"ATA{index + 1}"
            super().__init__(name, component_name, index, position, 2, 1)
            self.num_inputs = 2
            self.num_outputs = 1
        elif component_name == "混频器":
            if index == 0:
                name = "MIXR"
            else:
                name = f"MIX{index + 1}"
            super().__init__(name, component_name, index, position, 2, 1)
            self.num_inputs = 2
            self.num_outputs = 1
        elif component_name == "解卷绕器":
            name = "UNWR"
            super().__init__(name, component_name, index, position, 1, 1)
            self.num_inputs = 1
            self.num_outputs = 1
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        if component_name == "三角函数运算器":
            self.inputs = ["IN"]
            self.outputs = ["SIN", "COS"]
            self.inputs_display_name = ["相位输入"]
            self.outputs_display_name = ["正弦输出", "余弦输出"]
            self.inputs_signals = [["phase"]]
            self.outputs_signals = [["level"], ["level"]]
            self.maxm = 2
        elif component_name == "反三角函数运算器":
            self.inputs = ["SIN", "COS"]
            self.outputs = ["OUT"]
            self.inputs_display_name = ["正弦输入", "余弦输入"]
            self.outputs_display_name = ["相位输出"]
            self.inputs_signals = [["level"], ["level"]]
            self.outputs_signals = [["phase"]]
            self.maxm = 2
        elif component_name == "混频器":
            self.inputs = ["IN_A", "IN_B"]
            self.outputs = ["OUT"]
            self.inputs_display_name = ["输入A", "输入B"]
            self.outputs_display_name = ["混频输出"]
            self.inputs_signals = [["level"], ["level"]]
            self.outputs_signals = [["level", "differential"]]
            self.maxm = 4
        elif component_name == "解卷绕器":
            self.inputs = ["IN"]
            self.outputs = ["OUT"]
            self.inputs_display_name = ["相位输入"]
            self.outputs_display_name = ["相位输出"]
            self.inputs_signals = [["phase"]]
            self.outputs_signals = [["phase"]]
            self.maxm = 1
        self.setPos(position)

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())
        
        painter.setPen(Qt.white)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)

        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)
        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            if self.component_name == "三角函数运算器":
                painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")
            elif self.component_name == "反三角函数运算器":
                painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")
            elif self.component_name == "混频器":
                painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")
            elif self.component_name == "解卷绕器":
                painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")
        
        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 60, port_pos.y() - 8, 52, 16)
            if self.component_name == "三角函数运算器":
                painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")
            elif self.component_name == "反三角函数运算器":
                painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")
            elif self.component_name == "混频器":
                painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")
            elif self.component_name == "解卷绕器":
                painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")


    def getmaxm(self):
        return self.maxm

class ModuleScaler(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 1, num_outputs = 1):
        if index == 0:
            name = "SCLR"
        else:
            name = f"SCL{index + 1}"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["IN"]
        self.outputs = ["OUT"]
        self.inputs_display_name = ["信号输入"]
        self.outputs_display_name = ["信号输出"]
        self.inputs_signals = [["level", "phase", "differential"]]
        self.outputs_signals = [["level", "phase", "differential"]]
        self.maxm = 4
        self.setPos(position)
        self.schema = SCLR_SCHEMA
        self.free_mode = True
        self._params = {}
        self._init_params()

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())
        
        painter.setPen(Qt.white)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        
        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)
        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")

        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 60, port_pos.y() - 8, 52, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        self._stage_param_cache_update(params)
        self._notify_param_change(params)

class ModuleFIRFilter(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 1, num_outputs = 1):
        if index == 0:
            name = "FIRF"
        else:
            name = f"FIR{index + 1}"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["IN"]
        self.outputs = ["OUT"]
        self.inputs_display_name = ["信号输入"]
        self.outputs_display_name = ["信号输出"]
        self.inputs_signals = [["level", "differential"]]
        self.outputs_signals = [["level", "differential"]]
        self.maxm = 4
        self.setPos(position)
        self.schema = FIRF_SCHEMA
        self.free_mode = True
        self._params = {}
        self._init_params()

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())

        painter.setPen(Qt.white)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        
        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)
        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")

        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 60, port_pos.y() - 8, 52, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        self._stage_param_cache_update(params)
        self._notify_param_change(params)

    def special_methods_schema(self):
        return [
            {
                "name": "design_lowpass",
                "label": "低通滤波器设计",
                "params": [
                    {"key": "freq_pass", "label": "通带截止频率(Hz)", "type": "float", "min": 0.0, "max": 1e12, "default": 1e6, "decimals": 3, "unit": "Hz"},
                    {"key": "freq_stop", "label": "阻带截止频率(Hz)", "type": "float", "min": 0.0, "max": 1e12, "default": 10e6, "decimals": 3, "unit": "Hz"},
                    {"key": "freq_sample", "label": "采样频率(Hz)", "type": "float", "min": 1.0, "max": 1e12, "default": 250e6, "decimals": 3, "unit": "Hz"},
                    {"key": "weight", "label": "阻带权重", "type": "float", "min": 1e-6, "max": 1e6, "default": 1.0, "decimals": 6},
                    {"key": "taps", "label": "抽头数", "type": "choice", "default": 64, "options": [16, 32, 64]},
                ],
            }
        ]

class ModuleLinerTransformer(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 2, num_outputs = 2):
        if index == 0:
            name = "LTRN"
        else:
            name = f"LTR{index + 1}"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["IN_A", "IN_B"]
        self.outputs = ["OUT_A", "OUT_B"]
        self.inputs_display_name = ["输入A", "输入B"]
        self.outputs_display_name = ["输出A", "输出B"]
        self.inputs_signals = [["level", "differential"], ["level", "differential"]]
        self.outputs_signals = [["level", "differential"], ["level", "differential"]]
        self.maxm = 2
        self.setPos(position)
        self.schema = LTRN_SCHEMA
        self.free_mode = True
        self._params = {}
        self._init_params()
        
        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())
        painter.setPen(Qt.white)

        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)

        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")

        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 80, port_pos.y() - 8, 72, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        self._stage_param_cache_update(params)
        self._notify_param_change(params)

class ModulePDHFSM(NodeItem):
    def __init__(self, component_name, index,position, num_inputs = 2, num_outputs = 3):
        name = "PDHS"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["POWER", "SCAN"]
        self.outputs = ["PID_RESET_CTRL", "MIXER_RESET_CTRL", "SCAN_RESET_CTRL"]
        self.inputs_display_name = ["功率输入", "扫描信号"]
        self.outputs_display_name = ["PID复位请求", "混频器控制", "扫描累加器复位请求"]
        self.inputs_signals = [["level"], ["level"]]
        self.outputs_signals = [["bool"], ["bool"], ["bool"]]
        self.maxm = 1
        self.setPos(position)
        self.schema = PDH_SCHEMA
        self.free_mode = True
        self._params = {}
        self._init_params()

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())
        painter.setPen(Qt.white)

        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)

        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")

        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 110, port_pos.y() - 8, 100, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        self._stage_param_cache_update(params)
        self._notify_param_change(params)
# 在 ModuleFIRFilter 类之后添加

class ModuleIIRFilter(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 1, num_outputs = 1):
        if index == 0:
            name = "IIRF"
        else:
            name = f"IIR{index + 1}"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["IN"]
        self.outputs = ["OUT"]
        self.inputs_display_name = ["信号输入"]
        self.outputs_display_name = ["信号输出"]
        self.inputs_signals = [["level", "differential"]]
        self.outputs_signals = [["level", "differential"]]
        self.maxm = 4
        self.setPos(position)
        self.schema = IIR_SCHEMA
        self.free_mode = True
        self._params = {}
        self._init_params()

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())

        painter.setPen(Qt.white)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        
        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)
        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")

        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 60, port_pos.y() - 8, 52, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        self._stage_param_cache_update(params)
        self._notify_param_change(params)

    def special_methods_schema(self):
        return [
            {
                "name": "design_lowpass",
                "label": "低通滤波器设计",
                "params": [
                    {"key": "filter_type", "label": "滤波器类型", "type": "choice", "default": "butter", "options": ["butter", "ellip", "cheby1", "cheby2", "bessel"]},
                    {"key": "freq_pass", "label": "通带截止频率(Hz)", "type": "float", "min": 0.0, "max": 1e12, "default": 1e6, "decimals": 3, "unit": "Hz"},
                    {"key": "freq_sample", "label": "采样频率(Hz)", "type": "float", "min": 1.0, "max": 1e12, "default": 250e6, "decimals": 3, "unit": "Hz"},
                ],
            }
        ]
        
class ModuleSCLOFSM(NodeItem):
    def __init__(self, component_name, index, position, num_inputs = 1, num_outputs = 2):
        if index:
            name = f"SLO{index + 1}"
        else:
            name = "SCLO"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.name = name
        self.height = 180
        self.width = 140
        self.component_name = component_name
        self.display_name = f"{self.component_name}{index + 1}"
        self.index = index
        self.num_inputs = num_inputs
        self.num_outputs = num_outputs
        self.inputs = ["PHASE_IN"]
        self.outputs = ["BIAS_OUT", "PID_RESET_CTRL"]
        self.inputs_display_name = ["相位输入"]
        self.outputs_display_name = ["频率偏置", "关闭PID"]
        self.inputs_signals = [["phase"]]
        self.outputs_signals = [["differential"], ["bool"]]
        self.maxm = 2
        self.setPos(position)
        self.schema = SCLO_SCHEMA
        self.free_mode = True
        self._params = {}
        self._init_params()

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)
        
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())
        painter.setPen(Qt.white)

        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        title_rect = QRectF(rect.left(), rect.top(), rect.width(), 25)

        painter.drawText(title_rect, Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            port_pos = port.pos()
            text_rect = QRectF(-self.width / 2 + 10, port_pos.y() - 8, 80, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{self.inputs_display_name[i]}")

        for i, port in enumerate(self.out_ports):
            port_pos = port.pos()
            text_rect = QRectF(self.width / 2 - 100, port_pos.y() - 8, 90, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.outputs_display_name[i]}")

    def getmaxm(self):
        return self.maxm
  
    def param_schema(self):
        if self.free_mode:
            return [f for f in self.schema if f.get("free", True)]
        return self.schema
    
    def _default_for_field(self, field: dict):
        if "default" in field:
            return field["default"]
        ftype = field.get("type", "str")
        if ftype == "int":
            return 0
        if ftype == "float":
            return 0.0
        if ftype == "bool":
            return False
        return ""

    def _init_params(self):
        for field in self.schema:
            key = field.get("key")
            if key not in self._params:
                self._params[key] = self._default_for_field(field)

    def get_params(self):
        params = {}
        for field in self.param_schema():
            key = field.get("key")
            params[key] = self._params.get(key, self._default_for_field(field))
        return params

    def set_params(self, params: dict) -> None:
        if not params:
            return
        self._stage_param_cache_update(params)
        self._notify_param_change(params)


class ModuleGeneralStateMachine(NodeItem):
    """Canvas node for GFSM; its editor is a standalone window opened by MainWindow."""

    def __init__(self, component_name, index, position, num_inputs=4, num_outputs=8):
        name = "GFSM"
        super().__init__(name, component_name, index, position, num_inputs, num_outputs)
        self.inputs = [f"IN_{i}" for i in range(4)]
        self.outputs = [f"OUT_{i}" for i in range(4)] + [f"BOOL_OUT_{i}" for i in range(4)]
        self.inputs_display_name = [f"输入{i}" for i in range(4)]
        self.outputs_display_name = [f"输出{i}" for i in range(4)] + [f"布尔{i}" for i in range(4)]
        self.inputs_signals = [["level", "phase", "differential"]] * 4
        self.outputs_signals = [["level", "phase", "differential"]] * 4 + [["bool"]] * 4
        self.maxm = 1
        self.free_mode = True
        self._create_ports()

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())
        painter.setPen(Qt.white)

        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        painter.drawText(QRectF(rect.left(), rect.top(), rect.width(), 25), Qt.AlignCenter, self.display_name)
        font.setBold(False)
        font.setPointSize(8)
        painter.setFont(font)

        for i, port in enumerate(self.in_ports):
            text_rect = QRectF(-self.width / 2 + 10, port.pos().y() - 8, 60, 16)
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, self.inputs_display_name[i])

        for i, port in enumerate(self.out_ports):
            text_rect = QRectF(self.width / 2 - 70, port.pos().y() - 8, 60, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, self.outputs_display_name[i])

    def getmaxm(self):
        return self.maxm


class ModuleConstantBool(NodeItem):
    def __init__(self, component_name, index, position, num_inputs=0, num_outputs=1):
        base_name = "HIGH" if component_name == "布尔值：是" else "LOW"
        name = base_name
        super().__init__(name, component_name, index, position, 0, 1)
        self.name = name
        self.component_name = component_name
        self.display_name = "布尔值：是" if base_name == "HIGH" else "布尔值：否"
        self.index = index
        self.num_inputs = 0
        self.num_outputs = 1
        self.inputs = []
        self.outputs = [base_name]
        self.inputs_display_name = []
        self.outputs_display_name = [self.display_name]
        self.inputs_signals = []
        self.outputs_signals = [["bool"]]
        self.maxm = -1
        self.free_mode = True
        self.setPos(position)

        self.setFlag(QGraphicsItem.ItemIsFocusable)
        self.setFlag(QGraphicsItem.ItemIsMovable)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges)

        self._create_ports()

    def _apply_adaptive_size(self):
        self.width = 74
        self.height = 52

    def paint(self, painter, option, widget):
        rect = self.boundingRect()
        draw_node_chrome(painter, rect, self.isSelected())

        painter.setPen(Qt.white)
        font = QFont()
        font.setBold(True)
        font.setPointSize(9)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignCenter, self.display_name)

    def getmaxm(self):
        return self.maxm

class CompositeModule:

    sub_modules = []
    auto_edges = []

    @classmethod
    def create_sub_modules(cls, scene, position, alloc_index_func, connect_func=None):
        created_nodes = []
        for sub_name, offset in cls.sub_modules:
            module_cls = module_factory.get(sub_name)
            if module_cls:
                idx = alloc_index_func(sub_name)
                if idx is None:
                    print(f"❌ 超出 {sub_name} 模块数量上限")
                    continue
                sub_position = position + offset
                node = module_cls(sub_name, idx, sub_position)
                scene.addItem(node)
                created_nodes.append(node)
                if hasattr(node, "free_mode"):
                    node.free_mode = not getattr(scene, "developer_mode", False)

        if connect_func and created_nodes and cls.auto_edges:
            for edge_spec in cls.auto_edges:
                if not isinstance(edge_spec, (tuple, list)) or len(edge_spec) != 4:
                    print(f"⚠️ 跳过无效自动连线配置: {edge_spec}")
                    continue

                src_node_idx, src_out_idx, dst_node_idx, dst_in_idx = edge_spec

                if not (0 <= src_node_idx < len(created_nodes)) or not (0 <= dst_node_idx < len(created_nodes)):
                    print(f"⚠️ 自动连线节点索引越界: {edge_spec}")
                    continue

                src_node = created_nodes[src_node_idx]
                dst_node = created_nodes[dst_node_idx]

                if not (0 <= src_out_idx < len(src_node.out_ports)):
                    print(f"⚠️ 自动连线输出端口索引越界: {edge_spec}")
                    continue

                if not (0 <= dst_in_idx < len(dst_node.in_ports)):
                    print(f"⚠️ 自动连线输入端口索引越界: {edge_spec}")
                    continue

                src_port = src_node.out_ports[src_out_idx]
                dst_port = dst_node.in_ports[dst_in_idx]
                if not connect_func(src_port, dst_port):
                    print(f"⚠️ 自动连线失败: {src_node.name}.Out{src_out_idx + 1} -> {dst_node.name}.In{dst_in_idx + 1}")

        return created_nodes

class SINGenerator(CompositeModule):

    sub_modules = [
        ("累加器", QPointF(0, 0)),
        ("三角函数运算器", QPointF(200, 0)),
    ]
    auto_edges = [
        # 累加器默认输出 -> 三角函数运算器相位输入
        (0, 1, 1, 0),
    ]

class DigitalControlledOscillator(CompositeModule):

    sub_modules = [
        ("累加器", QPointF(0, 0)),
        ("三角函数运算器", QPointF(200, -150)),
        ("三角函数运算器", QPointF(200, 150)),
    ]

module_factory = {
    "PID控制器": ModulePID,
    "累加器": ModuleAccumulator,
    "布尔值：是": ModuleConstantBool,
    "布尔值：否": ModuleConstantBool,
    "三角函数运算器": ModuleBase,
    "反三角函数运算器": ModuleBase,
    "线性缩放器": ModuleScaler,
    "FIR滤波器": ModuleFIRFilter,
    "IIR滤波器": ModuleIIRFilter,
    "线性变换器": ModuleLinerTransformer,
    "混频器": ModuleBase,
    "解卷绕器": ModuleBase,
    "PDH状态机": ModulePDHFSM,
    "LO自动校准状态机": ModuleSCLOFSM,
    "通用状态机": ModuleGeneralStateMachine,
}

module_maxm = {
    "PID控制器": 2,
    "累加器": 2,
    "布尔值：是": -1,
    "布尔值：否": -1,
    "三角函数运算器": 4,
    "反三角函数运算器": 2,
    "线性缩放器": 4,
    "FIR滤波器": 4,
    "IIR滤波器": 4,
    "线性变换器": 2,
    "混频器": 4,
    "解卷绕器": 1,
    "PDH状态机": 1,
    "LO自动校准状态机": 2,
    "通用状态机": 1,
}

composite_modules = {
    "正弦波发生器": SINGenerator,
    "数字控制振荡器": DigitalControlledOscillator,
    # 可以添加更多组合模块
}
