"""Print-sized diagrams with explicit ports and orthogonal connector geometry."""

from dataclasses import dataclass
from itertools import combinations

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle
from matplotlib.path import Path
from matplotlib.transforms import Bbox


BLUE, ORANGE, GREEN, PURPLE = "#17659A", "#B76229", "#287658", "#874B7C"
PALE_BLUE, PALE_ORANGE, PALE_GREEN = "#EEF4F9", "#FAF1E8", "#EDF5EF"


@dataclass
class Node:
    x: float
    y: float
    width: float
    height: float

    def port(self, side, fraction=.5):
        return {"left": (self.x, self.y+self.height*fraction),
                "right": (self.x+self.width, self.y+self.height*fraction),
                "top": (self.x+self.width*fraction, self.y+self.height),
                "bottom": (self.x+self.width*fraction, self.y)}[side]


class Diagram:
    """Coordinate dimensions are proportional to mm at the specified print width."""

    def __init__(self, height):
        self.width, self.height = 160., float(height)
        self.fig = plt.figure(figsize=(156/25.4, height*156/160/25.4))
        self.ax = self.fig.add_axes((0, 0, 1, 1))
        self.ax.set(xlim=(0, self.width), ylim=(0, self.height))
        self.ax.axis("off")
        self.nodes, self.texts, self.edges = {}, [], []

    def text(self, x, y, text, size=8.3, color="#202020", align="center"):
        artist = self.ax.text(x, y, text, fontsize=size, color=color, ha=align,
                              va="center", linespacing=1.2, zorder=5)
        self.texts.append((text, artist))
        return artist

    def box(self, key, x, y, width, height, text, fill="white", border="#535353", size=8.6):
        node = Node(x, y, width, height)
        self.nodes[key] = node
        self.ax.add_patch(FancyBboxPatch((x, y), width, height,
            boxstyle="round,pad=0,rounding_size=1", linewidth=.65,
            facecolor=fill, edgecolor=border, zorder=3))
        node.text = self.text(x+width/2, y+height/2, text, size=size)
        return node

    def edge(self, source, target, via=(), color="#3F3F3F", dashed=False,
             label=None, label_at=None, both=False):
        start = self.nodes[source[0]].port(*source[1:])
        end = self.nodes[target[0]].port(*target[1:])
        points = [start, *via, end]
        assert all(abs(a[0]-b[0]) < 1e-7 or abs(a[1]-b[1]) < 1e-7
                   for a, b in zip(points, points[1:])), points
        path = Path(points, [Path.MOVETO]+[Path.LINETO]*(len(points)-1))
        self.ax.add_patch(FancyArrowPatch(path=path, arrowstyle="<->" if both else "-|>",
            mutation_scale=7.5, linewidth=.9, color=color,
            linestyle=(0, (4, 2.5)) if dashed else "-", shrinkA=0, shrinkB=0, zorder=2))
        self.edges.append({"source": list(source), "target": list(target), "points": points,
                           "dashed": dashed, "both_directions": both})
        if label:
            assert label_at is not None
            self.text(*label_at, label, size=8.0, color=color)

    def layer(self, key, y, height, label, fill, color):
        self.ax.add_patch(Rectangle((131.5, y), .85, height, color=color, linewidth=0))
        self.box(key, 134, y, 24, height, label, fill, border=fill, size=8.0)

    def check(self):
        """Check actual rendered text bounds; no assumptions about glyph width."""
        self.fig.canvas.draw()
        renderer = self.fig.canvas.get_renderer()
        transform = self.ax.transData
        problems = []
        for name, node in self.nodes.items():
            rect = transform.transform_bbox(Bbox.from_bounds(node.x, node.y, node.width, node.height))
            glyph = node.text.get_window_extent(renderer)
            if not (rect.x0+1 <= glyph.x0 and glyph.x1 <= rect.x1-1 and
                    rect.y0+1 <= glyph.y0 and glyph.y1 <= rect.y1-1):
                problems.append(f"Node text extends outside its box: {name}")
        for (name_a, a), (name_b, b) in combinations(self.nodes.items(), 2):
            if Bbox.from_bounds(a.x, a.y, a.width, a.height).overlaps(Bbox.from_bounds(b.x, b.y, b.width, b.height)):
                problems.append(f"Overlapping boxes: {name_a}, {name_b}")
        for index, edge in enumerate(self.edges):
            path = Path(transform.transform(edge["points"]))
            for label, artist in self.texts:
                glyph = artist.get_window_extent(renderer).padded(1.)
                if path.intersects_bbox(glyph, filled=False):
                    problems.append(f"Connector {index} intersects text: {label}")
            for name, node in self.nodes.items():
                interior = transform.transform_bbox(Bbox.from_bounds(
                    node.x+.15, node.y+.15, node.width-.3, node.height-.3))
                if path.intersects_bbox(interior, filled=False):
                    problems.append(f"Connector {index} enters a box interior: {name}")
        assert not problems, "\n".join(problems)
        return {"passed": True, "print_width_mm": 156,
            "print_height_mm": round(self.height*156/160, 3),
            "minimum_font_pt": min(a.get_fontsize() for _, a in self.texts),
            "caption_location": "Numbered caption in manuscript below image; no global title inside artwork.",
            "chapter_labels": "omitted consistently",
            "checks": {"text_within_node_boxes": True, "node_boxes_disjoint": True,
                       "connector_lines_clear_of_text": True, "connectors_outside_box_interiors": True,
                       "named_ports_on_exact_box_boundaries": True, "orthogonal_connectors": True},
            "nodes": {k: {"bounds": [v.x, v.y, v.width, v.height], "text": v.text.get_text()}
                      for k, v in self.nodes.items()}, "connections": self.edges}


def research_roadmap_figure():
    """Signal paths for direct detection, synchronous detection, and phase tracking."""
    d = Diagram(91)
    for y, label in ((86, "光功率稳定"), (60, "相敏检测与反馈"), (34, "相位跟踪")):
        d.text(3, y, label, 9.5, BLUE, "left")
    for y in (66, 40):
        d.ax.plot((3, 157), (y, y), color="#A5B8C5", lw=.55)
    # The same horizontal positions represent the same kinds of operations.
    for k, y, source, error, out in (
            ("power", 74, "光功率信号", "与设定值比较", "调节光功率"),
            ("sync", 48, "调制信号响应", "与设定值比较", "调节激光频率"),
            ("phase", 16, "拍频信号", "相位解算\n与解卷绕", "调节相位")):
        d.box(k, 3, y-5, 26, 10, source, PALE_BLUE, BLUE, 9)
        d.box(k+"err", 84, y-7, 27, 14, error, PALE_GREEN, GREEN, 9)
        d.box(k+"pid", 116, y-5, 13, 10, "PID", PALE_ORANGE, ORANGE, 9)
        d.box(k+"out", 134, y-5, 23, 10, out, size=9)
        d.edge((k+"err", "right"), (k+"pid", "left"))
        d.edge((k+"pid", "right"), (k+"out", "left"))
        if k == "power":
            d.box(k+"lp", 58, y-5, 21, 10, "低通滤波", PALE_GREEN, GREEN, 9)
            d.edge((k, "right"), (k+"lp", "left"))
            d.edge((k+"lp", "right"), (k+"err", "left"))
            continue
        arms = (("sin", 0, "同步混频"),) if k == "sync" else (
            ("sin", 7, "正弦混频"), ("cos", -7, "余弦混频"))
        for arm, dy, title in arms:
            key = k+arm
            d.box(key, 34, y+dy-5, 19, 10, title, PALE_BLUE, BLUE, 9)
            d.box(key+"lp", 58, y+dy-5, 21, 10, "低通滤波", PALE_GREEN, GREEN, 9)
            left = [(31.5, y), (31.5, y+dy)] if dy else []
            right = [(81.5, y+dy), (81.5, y+dy/2)] if dy else []
            d.edge((k, "right"), (key, "left"), left)
            d.edge((key, "right"), (key+"lp", "left"))
            d.edge((key+"lp", "right"), (k+"err", "left", .5+dy/28), right)
    return d.fig, d.check()


def lab_feedback_figure():
    """Show the measured optical paths separately from the reference simulations."""
    d = Diagram(94)
    d.text(3, 89, "螺旋微腔稳频", 9.5, BLUE, "left")
    d.text(3, 43, "双光梳单自由度锁定", 9.5, BLUE, "left")
    d.ax.plot((3, 157), (48, 48), color="#A5B8C5", lw=.55)
    for row, y, signals in (
        ("ring", 68, ("DFB 激光器", "电光调制", "螺旋微腔", "透射光强\n探测", "同步解调\n与反馈")),
        ("comb", 23, ("两套光梳", "梳齿拍频\n探测与放大", "下变频\n约 70 MHz", "数字八分频\n约 8.75 MHz", "锁相与\n反馈调节")),
    ):
        for i, label in enumerate(signals):
            color = [(PALE_BLUE, BLUE), ("white", "#535353"), ("white", "#535353"),
                     (PALE_GREEN, GREEN), (PALE_ORANGE, ORANGE)][i]
            d.box(row+str(i), 3+i*32, y-6.5, 26, 13, label, *color, size=9)
            if i:
                d.edge((row+str(i-1), "right"), (row+str(i), "left"))
    d.box("ref", 75, 80, 35, 9, "调制参考", PALE_BLUE, BLUE, 9)
    d.edge(("ref", "left"), ("ring1", "top"), [(48, 84.5)], BLUE)
    d.edge(("ref", "right"), ("ring4", "top"), [(144, 84.5)], BLUE)
    d.edge(("ring4", "bottom"), ("ring0", "bottom"), [(144, 54), (16, 54)], ORANGE)
    d.text(80, 57.5, "叠加扫描偏置后调节激光频率", 9, ORANGE)
    d.box("microwave", 61, 35, 38, 9, "3.7 GHz 微波源", PALE_BLUE, BLUE, 9)
    d.edge(("microwave", "bottom"), ("comb2", "top"), color=BLUE)
    d.box("attenuator", 61, 1, 38, 10, "外接 20 dB 衰减器", size=9)
    d.edge(("comb4", "bottom"), ("attenuator", "right"), [(144, 6)], ORANGE)
    d.edge(("attenuator", "left"), ("comb0", "bottom"), [(16, 6)], ORANGE)
    return d.fig, d.check()


def optical_reuse_figure():
    """The four coloured output edges are the two source-selection tasks."""
    d = Diagram(112)
    d.text(80, 67.5, "(a) PDH 激光稳频", size=9.2)
    d.text(80, 4, "(b) 双光梳本振校准", size=9.2)
    d.ax.plot([2, 158], [62.5, 62.5], color="#A5B8C5", lw=.5)

    def branch(key, y, ordinal, inputs, blocks):
        d.box(key, 47, y-9, 54, 18, f"混频滤波 UCMP{ordinal}\n{blocks}", PALE_GREEN, GREEN)
        for which, (label, offset) in enumerate(zip(inputs, (5, -5))):
            port = ("BA" if key == "sin" else "AB")[which]
            d.text(50.6, y+offset, port, size=8.0, color=GREEN)
            if key in ("sin", "cos") and label == "拍频信号 F":
                d.edge(("beat", "right"), (key, "left", (offset+9)/18),
                       via=((42, 32), (42, y+offset)), color=BLUE)
                continue
            node = key+str(which)
            d.box(node, 2, y+offset-4, 35, 8, label, PALE_BLUE, BLUE)
            d.edge((node, "right"), (key, "left", (offset+9)/18), color=BLUE)

    branch("error", 99, 1, ["正弦参考", "反射信号 C"], "MIXR → FIRF")
    d.box("pid", 117, 92, 41, 14, "PID 控制器\n误差输入", PALE_ORANGE, ORANGE)
    d.edge(("error", "right"), ("pid", "left"), color=ORANGE)
    d.box("lp", 47, 74, 54, 12, "直接滤波 FIR2")
    d.box("capture", 117, 73, 41, 14, "PDH 状态机\n功率输入", PALE_ORANGE, ORANGE)
    d.edge(("error1", "right"), ("lp", "left"), via=((42, 94), (42, 80)), color=BLUE)
    d.edge(("lp", "right"), ("capture", "left"), color=ORANGE)

    d.box("beat", 2, 28, 35, 8, "拍频信号 F", PALE_BLUE, BLUE)
    branch("sin", 45, 1, ["正弦参考", "拍频信号 F"], "MIXR → FIRF")
    branch("cos", 19, 2, ["拍频信号 F", "余弦参考"], "MIX2 → FIR2")
    d.box("atan_s", 117, 33, 41, 12, "反向 CORDIC\n正弦输入", PALE_ORANGE, ORANGE)
    d.box("atan_c", 117, 13, 41, 12, "反向 CORDIC\n余弦输入", PALE_ORANGE, ORANGE)
    d.box("phase", 117, 49, 41, 9, "PID 误差输入")
    d.edge(("sin", "right"), ("atan_s", "left"), via=((109, 45), (109, 39)), color=ORANGE)
    d.edge(("cos", "right"), ("atan_c", "left"), color=ORANGE)
    d.edge(("sin", "right"), ("phase", "left"), via=((109, 45), (109, 53.5)))
    for x, y, c in ((42, 94, BLUE), (42, 32, BLUE), (109, 45, "#3F3F3F")):
        d.ax.plot(x, y, "o", ms=2.8, color=c, zorder=4)
    return d.fig, d.check()


def system_figure():
    d = Diagram(115)
    d.box("user", 3, 96, 32, 16, "实验者\n实验目标与要求", PALE_ORANGE, border=ORANGE)
    d.box("agent", 50, 96, 52, 16, "智能体辅助设计\n模块选择、连线与参数方案", PALE_ORANGE, border=ORANGE)
    d.box("library", 112, 96, 45, 16, "复合模块库\n内部连线与默认参数", PALE_BLUE, border=BLUE)
    d.edge(("user", "right"), ("agent", "left"), color=ORANGE)
    d.box("canvas", 3, 67, 154, 16,
          "可视化前端\n模块组合与封装　　端口与资源检查　　硬件参数读写　　波形观测", PALE_BLUE, border=BLUE)
    for key, x, label, color in (
        ("user", 19, "搭建与核对", BLUE), ("agent", 76, "工具调用与结果反馈", ORANGE),
        ("library", 134.5, "保存与复用", BLUE)
    ):
        d.edge((key, "bottom"), ("canvas", "top", (x-3)/154), color=color, both=True,
               label=label, label_at=(x+2.1+len(label)*1.5, 89.5))
    d.box("fpga", 36, 32, 88, 21,
          "FPGA 实时控制\n统一接口的运算模块与状态机\n数据互联与布尔控制互联", PALE_GREEN, border=GREEN, size=8.9)
    d.edge(("canvas", "bottom", 51/154), ("fpga", "top", 18/88),
           color=BLUE, dashed=True, label="路由与参数写入", label_at=(40, 60))
    d.edge(("fpga", "top", 70/88), ("canvas", "bottom", 103/154),
           color=BLUE, dashed=True, label="配置回读与波形采集", label_at=(123, 60))
    for key, x, y, text in (
        ("adc", 3, 35.5, "模数转换\nADC"), ("dac", 132, 35.5, "数模转换\nDAC"),
        ("detector", 3, 5, "光电探测器"), ("actuator", 132, 5, "驱动电路\n与执行器")
    ):
        d.box(key, x, y, 25, 14, text, PALE_GREEN, border=GREEN)
    d.box("plant", 47, 5, 66, 14, "外部激光与被控光路", PALE_GREEN, border=GREEN)
    d.edge(("detector", "top"), ("adc", "bottom"), color=GREEN,
           label="电信号", label_at=(23, 27))
    d.edge(("adc", "right"), ("fpga", "left"), color=GREEN)
    d.edge(("fpga", "right"), ("dac", "left"), color=GREEN)
    d.edge(("dac", "bottom"), ("actuator", "top"), color=GREEN,
           label="控制电压", label_at=(135, 27))
    d.edge(("actuator", "left"), ("plant", "right"), color=GREEN,
           label="调节", label_at=(122.5, 15.5))
    d.edge(("plant", "left"), ("detector", "right"), color=GREEN,
           label="光信号", label_at=(37.5, 15.5))
    return d.fig, d.check()


def module_reuse_figure():
    """Compare the two configured processing paths, omitting monitor outputs."""
    d = Diagram(132)
    for key, y, heading, refs in (
        ("phase", 101, "(a) 相位反馈", ("正弦参考", "余弦参考")),
        ("dual", 36, "(b) 双路控制", ("参考信号 1", "参考信号 2")),
    ):
        d.text(80, y-32, heading, size=9.1)
        d.box(key+"_input", 3, y-8, 22, 16, "探测信号\n采样值", "#F4F4F4")
        if key == "phase":
            d.box("angle", 84, y-13, 16, 26, "反正切\n运算器", PALE_GREEN, border=GREEN)
            d.box("unwrap", 105, y-8, 15, 16, "相位\n解卷绕", PALE_GREEN, border=GREEN)
            d.box("feedback", 125, y-8, 13, 16, "PID 1", PALE_GREEN, border=GREEN)
            d.box("gain", 143, y-8, 14, 16, "缩放器\n1", PALE_GREEN, border=GREEN)
            for src, dst in (("angle", "unwrap"), ("unwrap", "feedback"), ("feedback", "gain")):
                d.edge((src, "right"), (dst, "left"), color=GREEN)
        for channel, sign in enumerate((1, -1), 1):
            suffix = str(channel)
            row = key+suffix
            mid = y+sign*10
            d.box(row+"_reference", 31, y+sign*23-4, 30, 8, refs[channel-1],
                  PALE_ORANGE, border=ORANGE)
            d.box(row+"_mix", 35, mid-5, 22, 10, "混频器 "+suffix, PALE_BLUE, border=BLUE)
            d.box(row+"_fir", 64, mid-5, 15, 10, "FIR "+suffix, PALE_BLUE, border=BLUE)
            d.edge((key+"_input", "right", .5+sign*.22), (row+"_mix", "left"),
                   via=((29, y+sign*3.52), (29, mid)), color=BLUE)
            d.edge((row+"_reference", "bottom" if sign == 1 else "top"),
                   (row+"_mix", "top" if sign == 1 else "bottom"), color=ORANGE)
            d.edge((row+"_mix", "right"), (row+"_fir", "left"), color=BLUE)
            if key == "phase":
                d.edge((row+"_fir", "right"), ("angle", "left", (13+sign*10)/26), color=BLUE)
            else:
                d.box(row+"_pid", 85, mid-5, 32, 10, "PID "+suffix, PALE_GREEN, border=GREEN)
                d.box(row+"_scale", 125, mid-5, 32, 10, "缩放器 "+suffix, PALE_GREEN, border=GREEN)
                d.edge((row+"_fir", "right"), (row+"_pid", "left"), color=BLUE)
                d.edge((row+"_pid", "right"), (row+"_scale", "left"), color=GREEN)
    d.ax.plot([3, 157], [65, 65], color="#B6C4CA", linewidth=.6)
    return d.fig, d.check()


def frontend_composite_figure():
    """Show which ports and parameters survive encapsulation and reuse."""
    d = Diagram(103)
    d.text(80, 59, "(a) 解调反馈支路的封装", size=9)
    d.ax.add_patch(Rectangle((29, 64), 99, 26, facecolor="#F8FAFC", edgecolor=BLUE,
                             linewidth=.7, linestyle=(0, (4, 2)), zorder=0))
    d.box("detector", 3, 80, 20, 8, "探测信号", border=BLUE)
    d.box("reference", 3, 66, 20, 8, "参考信号", border=ORANGE)
    d.box("reset", 75, 92, 23, 7, "复位请求", border=PURPLE)
    d.box("output", 134, 73, 23, 8, "控制输出", border=GREEN)
    for key, x, text, fill, color in (
        ("mix", 33, "混频器", PALE_BLUE, BLUE), ("fir", 56, "FIR", PALE_BLUE, BLUE),
        ("pid", 78, "PID", PALE_GREEN, GREEN), ("scale", 103, "缩放器", PALE_GREEN, GREEN)
    ):
        d.box(key, x, 71, 17, 12, text, fill, color)
    d.edge(("detector", "right"), ("mix", "left", .75), via=((26, 84), (26, 80)), color=BLUE)
    d.edge(("reference", "right"), ("mix", "left", .25), via=((26, 70), (26, 74)), color=ORANGE)
    d.edge(("reset", "bottom"), ("pid", "top"), color=PURPLE)
    for left, right, color in (("mix", "fir", BLUE), ("fir", "pid", BLUE),
                               ("pid", "scale", GREEN), ("scale", "output", GREEN)):
        d.edge((left, "right"), (right, "left"), color=color)
    d.text(86.5, 67.5, "PI 交点频率", 8, GREEN)
    d.text(111.5, 67.5, "缩放系数", 8, GREEN)
    d.ax.plot([3, 157], [54, 54], color="#B6C4CA", linewidth=.6)
    d.text(80, 3.5, "(b) 同一支路的双路复用", size=9)
    d.box("adc", 3, 25, 25, 12, "探测信号\n输入 A", PALE_BLUE, BLUE)
    for i, sign in enumerate((1, -1), 1):
        key, mid = str(i), 31+sign*12
        d.box("ref"+key, 35, mid-9-4, 27, 8, "正弦参考 "+key, PALE_ORANGE, ORANGE)
        d.box("branch"+key, 73, mid-7, 47, 14, "解调反馈支路 "+key, PALE_GREEN, GREEN)
        d.box("out"+key, 132, mid-5, 25, 10, "输出 "+"AB"[i-1], border=GREEN)
        signal_y = mid+3
        d.edge(("adc", "right", .5+sign*.25), ("branch"+key, "left", 10/14),
               via=((31, 31+sign*3), (31, signal_y)), color=BLUE)
        d.edge(("ref"+key, "right"), ("branch"+key, "left", 4/14),
               via=((67, mid-9), (67, mid-3)), color=ORANGE)
        d.edge(("branch"+key, "right"), ("out"+key, "left"), color=GREEN)
    return d.fig, d.check()


def module_interface_figure():
    """Logical interfaces of one parameterized instance, independent of core type."""
    d = Diagram(113)
    d.box("bus", 18, 99, 124, 11, "片内总线　模块选择与地址译码　　命令、数据与应答",
          "#F4F4F4", size=9)
    d.box("handler", 18, 77, 124, 11, "总线处理器　命令解析、读写控制与复位管理",
          PALE_BLUE, border=BLUE, size=9)
    d.edge(("bus", "bottom", .25), ("handler", "top", .25), color=BLUE,
           label="选通、字地址、命令与数据", label_at=(29, 93.5))
    d.edge(("handler", "top", .75), ("bus", "bottom", .75), color=BLUE,
           label="返回数据与响应状态", label_at=(129, 93.5))
    d.box("parameter", 6, 46, 55, 17, "参数存储器\n影子写入与统一提交",
          PALE_BLUE, border=BLUE)
    d.box("readback", 99, 46, 55, 17, "只读状态接口\n选择并寄存当前状态字",
          PALE_BLUE, border=BLUE)
    d.edge(("handler", "bottom", .125), ("parameter", "top"), color=BLUE, both=True,
           label="参数读写", label_at=(20, 70))
    d.edge(("handler", "bottom", .875), ("readback", "top"), color=BLUE, both=True,
           label="状态读取", label_at=(140, 70))
    d.box("core", 39, 10, 82, 21, "运算内核或状态机\n按系统时钟处理输入并更新内部状态",
          PALE_GREEN, border=GREEN, size=8.9)
    d.edge(("parameter", "bottom", .8), ("core", "top", 11/82), color=BLUE,
           label="有效参数", label_at=(40, 38.5))
    d.edge(("core", "top", 71/82), ("readback", "bottom", .2), color=BLUE,
           label="状态向量", label_at=(120, 38.5))
    d.edge(("handler", "bottom"), ("core", "top"), color=BLUE, dashed=True,
           label="内核复位", label_at=(89, 54.5))
    d.box("inputs", 3, 10, 28, 21, "输入端口\n16 位数据\n1 位控制", PALE_GREEN, border=GREEN)
    d.box("outputs", 129, 10, 28, 21, "输出端口\n16 位数据\n1 位控制", PALE_GREEN, border=GREEN)
    d.edge(("inputs", "right"), ("core", "left"), color=GREEN)
    d.edge(("core", "right"), ("outputs", "left"), color=GREEN)
    return d.fig, d.check()


def agent_reuse_figure():
    """Separate experiment-level knowledge from reusable frontend operations."""
    d = Diagram(114)
    d.box("task", 31, 99, 98, 12, "实验要求　用参考腔稳频，生成扫描与反馈线路", "#F4F4F4", size=9.1)
    d.box("agent", 54, 70, 52, 18, "智能体\n理解实验目标，选择操作", PALE_ORANGE, ORANGE, size=9.0)
    d.box("skill", 2, 70, 41, 18, "实验技能\n光路图、接线与操作条件", PALE_BLUE, BLUE, size=8.5)
    d.box("tool", 117, 70, 41, 18, "通用工具\n模块及复合通路的调用", PALE_BLUE, BLUE, size=8.5)
    d.edge(("task", "bottom"), ("agent", "top"), color=ORANGE)
    d.edge(("skill", "right"), ("agent", "left"), color=BLUE, both=True)
    d.edge(("tool", "left"), ("agent", "right"), color=BLUE, both=True)
    d.box("frontend", 54, 35, 52, 18, "可视化前端\n分配实例、接线、调参", PALE_GREEN, GREEN, size=9.0)
    d.edge(("agent", "bottom", .29), ("frontend", "top", .29), color=ORANGE,
           label="操作请求", label_at=(60.5, 61.5))
    d.edge(("frontend", "top", .71), ("agent", "bottom", .71), color=GREEN,
           label="结果反馈", label_at=(99.5, 61.5))
    d.box("inspect", 2, 35, 41, 18, "查询与核对\n资源占用、端口及权限", border=GREEN)
    d.box("canvas", 117, 35, 41, 18, "控制线路图\n查看、修改与保存", border=GREEN)
    d.edge(("frontend", "left"), ("inspect", "right"), color=GREEN, both=True)
    d.edge(("frontend", "right"), ("canvas", "left"), color=GREEN, both=True)
    d.box("fpga", 31, 3, 98, 15, "FPGA　　信号处理、扫描捕获与实时反馈控制", border=BLUE, size=9.1)
    d.edge(("frontend", "bottom", .29), ("fpga", "top", (23+52*.29)/98),
           color=BLUE, label="确认后提交配置", label_at=(56, 26.5))
    d.edge(("fpga", "top", (23+52*.71)/98), ("frontend", "bottom", .71),
           color=BLUE, label="配置与状态回读", label_at=(104, 26.5))
    return d.fig, d.check()


def agent_figure(observed):
    """Draw the observed internal graph only. Board wiring is still pending."""
    d = Diagram(108)
    d.box("ACCM", 3, 88, 24, 16, "参考累加器\nACCM", PALE_BLUE, BLUE)
    d.box("TRIG", 35, 88, 24, 16, "正弦参考\nTRIG", PALE_BLUE, BLUE)
    d.box("MIXR", 67, 88, 24, 16, "混频器\nMIXR", PALE_BLUE, BLUE)
    d.box("FIRF", 99, 88, 24, 16, "误差低通\nFIRF", PALE_BLUE, BLUE)
    d.box("PIDC", 131, 88, 24, 16, "反馈控制\nPIDC", PALE_BLUE, BLUE)
    d.box("FIR2", 3, 55, 24, 16, "功率低通\nFIR2", PALE_GREEN, GREEN)
    d.box("PDHS", 67, 55, 24, 16, "捕获状态机\nPDHS", PALE_GREEN, GREEN)
    d.box("ACC2", 35, 22, 24, 16, "扫描累加器\nACC2", PALE_ORANGE, ORANGE)
    d.box("LTRN", 99, 22, 24, 16, "线性叠加\nLTRN", PALE_ORANGE, ORANGE)
    d.box("SCLR", 131, 22, 24, 16, "输出缩放\nSCLR", PALE_ORANGE, ORANGE)

    def wire(a, i, b, j, start, end, color, **kw):
        assert [a, i, b, j] in observed["edges"], (a, i, b, j)
        d.edge((a, *start), (b, *end), color=color, **kw)
        d.edges[-1]["ports"] = [i, j]

    for a, b, j in (("ACCM", "TRIG", 0), ("TRIG", "MIXR", 0),
                    ("MIXR", "FIRF", 0), ("FIRF", "PIDC", 1)):
        wire(a, 0, b, j, ("right",), ("left",), BLUE)
    wire("FIR2", 0, "PDHS", 0, ("right", .75), ("left", .75), GREEN,
         label="反射功率", label_at=(47, 71))
    wire("PDHS", 0, "PIDC", 0, ("right",), ("bottom", .32), GREEN,
         via=((138.68, 63),), dashed=True, label="复位请求", label_at=(112, 67))
    wire("PDHS", 2, "ACC2", 3, ("left", .25), ("top",), GREEN, via=((47, 59),),
         dashed=True, label="暂停扫描", label_at=(38, 49))
    wire("ACC2", 0, "PDHS", 1, ("right", .75), ("bottom",), ORANGE, via=((79, 34),),
         label="扫描观测", label_at=(88, 46))
    wire("ACC2", 0, "LTRN", 1, ("right", .25), ("left", .25), ORANGE,
         label="扫描偏置", label_at=(79, 21))
    wire("PIDC", 0, "LTRN", 0, ("bottom", .78), ("top",), BLUE,
         via=((149.72, 48), (111, 48)), label="反馈校正", label_at=(130, 52))
    wire("LTRN", 0, "SCLR", 0, ("right",), ("left",), ORANGE)
    assert sorted(observed["nodes"]) == sorted(d.nodes)
    assert sorted(observed["edges"]) == sorted([e["source"][0], e["ports"][0],
                                               e["target"][0], e["ports"][1]] for e in d.edges)
    d.ax.plot([50, 60], [8, 8], color=BLUE, linewidth=.9)
    d.text(70, 8, "数据连接", size=8.1)
    d.ax.plot([84, 94], [8, 8], color=GREEN, linewidth=.9, linestyle=(0, (4, 2.5)))
    d.text(104, 8, "控制连接", size=8.1)
    return d.fig, d.check()


def pdh_figure():
    d = Diagram(98)
    for key, x, text, color in (("accm", 3, "ACCM\n调制相位", PURPLE),
                               ("cordic", 25, "CORDIC\n正弦参考", PURPLE),
                               ("eom", 47, "OUTPUT_C\nEOM 驱动", PURPLE)):
        d.box(key, x, 79, 19, 13, text, border=color, size=8.0)
    chain = [("input", "INPUT_C\n探测器采样", BLUE), ("mixer", "MIXER\n同步解调", BLUE),
             ("fir", "FIR\n误差低通", BLUE), ("pid", "PID\n反馈校正", BLUE),
             ("linear", "LTRN\n线性叠加", ORANGE),
             ("scaler", "SCALER\n增益／偏置\n输出限幅", ORANGE),
             ("output", "OUTPUT_B\n执行器驱动", ORANGE)]
    for index, (key, text, color) in enumerate(chain):
        d.box(key, 3+22*index, 48, 19, 15, text, border=color, size=8.0)
    d.edge(("accm", "right"), ("cordic", "left"), color=PURPLE)
    d.edge(("cordic", "right"), ("eom", "left"), color=PURPLE)
    d.edge(("cordic", "bottom"), ("mixer", "top"), color=PURPLE,
           label="调制参考", label_at=(45, 71))
    for a, b in zip(chain, chain[1:]):
        d.edge((a[0], "right"), (b[0], "left"), color=b[2])
    d.box("power_fir", 25, 20, 19, 14, "FIR2\n功率低通", border=GREEN, size=8.0)
    d.box("fsm", 58, 20, 23, 14, "PDH FSM\n捕获与交接", border=GREEN, size=8.0)
    d.box("scan", 91, 8, 19, 14, "ACC2\n独立扫描相位", border=ORANGE, size=8.0)
    d.edge(("input", "bottom"), ("power_fir", "left"), via=((12.5, 27),),
           color=GREEN, label="功率判定支路", label_at=(25, 39))
    d.edge(("power_fir", "right"), ("fsm", "left"), color=GREEN,
           label="功率输入", label_at=(51, 30))
    d.edge(("scan", "top"), ("linear", "bottom"), color=ORANGE,
           label="扫描／保持值", label_at=(113, 38))
    d.edge(("scan", "bottom", .24), ("fsm", "bottom", .33),
           via=((95.56, 4), (65.59, 4)), color=ORANGE,
           label="扫描输入", label_at=(80, 7))
    d.edge(("fsm", "top", .8), ("pid", "bottom"),
           via=((76.4, 41), (78.5, 41)), color=GREEN, dashed=True,
           label="PID 复位", label_at=(67, 42))
    d.edge(("fsm", "right"), ("scan", "left"),
           via=((86, 27), (86, 15)), color=GREEN, dashed=True,
           label="扫描暂停", label_at=(86, 37))
    # A compact line-style key, not a duplicate global figure title.
    d.ax.plot([116, 124], [87, 87], color="#3F3F3F", linewidth=.9)
    d.ax.plot([116, 124], [81, 81], color="#3F3F3F", linewidth=.9, linestyle=(0, (4, 2.5)))
    d.text(127, 87, "数据路径", size=8.0, align="left")
    d.text(127, 81, "控制路径", size=8.0, align="left")
    report = d.check()
    report["data_route_count"] = sum(not edge["dashed"] for edge in d.edges)
    report["control_route_count"] = sum(edge["dashed"] for edge in d.edges)
    assert report["data_route_count"] == 13 and report["control_route_count"] == 2
    return d.fig, report
