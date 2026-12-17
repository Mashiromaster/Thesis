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
    d = Diagram(116)
    d.box("aim", 3, 103, 154, 10, "基于 FPGA 的智能微纳光学控制系统", "#F4F4F4", size=9.5)
    columns = (
        ("rq1", 3, PALE_BLUE, BLUE, "RQ1　统一接口的硬件模块",
         "如何用同一组硬件模块\n构建不同的控制通路？",
         "统一参数访问与端口规范\n分别配置数据和控制连接",
         "模块运算精度与切换时序\n积分保留与复位对照"),
        ("rq2", 55.5, PALE_GREEN, GREEN, "RQ2　可视化组合与封装复用",
         "如何复用局部通路\n并在线调整硬件参数？",
         "保存内部连线和默认参数\n指定外部端口与可调参数",
         "复合模块的保存与恢复\n参数写入与回读核对"),
        ("rq3", 108, PALE_ORANGE, ORANGE, "RQ3　智能体辅助复杂系统设计",
         "如何依据实验目标设计\n多条相互关联的通路？",
         "选用基础模块与复合模块\n检查资源、端口和参数",
         "离线搭建与修改控制通路\n核对操作过程和最终配置"),
    )
    for key, x, fill, color, title, question, method, evidence in columns:
        heading = d.box(key, x, 87, 49, 9, title, color, border=color)
        heading.text.set_color("white")
        d.box(key+"_question", x, 71, 49, 15, question, fill, border=color)
        d.box(key+"_method", x, 47, 49, 16, method, fill, border=color)
        d.box(key+"_evidence", x, 23, 49, 16, evidence, border=color)
        d.edge(("aim", "bottom", (x+24.5-3)/154), (key, "top"), color=color)
        d.edge((key+"_question", "bottom"), (key+"_method", "top"), color=color)
        d.edge((key+"_method", "bottom"), (key+"_evidence", "top"), color=color)
    d.box("applications", 3, 3, 154, 14,
          "平台通用性验证　对照同一组硬件模块在两类光学任务中的连接与功能\n"
          "PDH 激光稳频的闭环失谐抑制　　　　双光梳本振校准后的残余频偏", "#F4F4F4")
    return d.fig, d.check()


def optical_reuse_figure():
    """The four coloured output edges are the two source-selection tasks."""
    d = Diagram(122)
    d.text(80, 118, "(a) PDH 激光稳频：分离解调误差与反射功率", size=9.2)
    d.text(80, 64, "(b) 双光梳本振校准：提取拍频信号的正交分量", size=9.2)
    d.ax.plot([2, 158], [70, 70], color="#A5B8C5", lw=.5)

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
    d.text(80, 4, "绿色框为同一复合模块的不同调用，橙色箭头为智能体需要补接的信号", size=8.1)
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
        ("phase", 96, "(a) 相位反馈　两条支路共用一个振荡器", ("正弦参考", "余弦参考")),
        ("dual", 31, "(b) 双路控制　两条支路分别设置参考频率", ("参考信号 1", "参考信号 2")),
    ):
        d.text(80, y+31, heading, size=9.1)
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
    d = Diagram(108)
    d.text(80, 103.5, "(a) 自定义组合工作台中的支路定义", size=9)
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
    d.ax.plot([3, 157], [59, 59], color="#B6C4CA", linewidth=.6)
    d.text(80, 54, "(b) 主画布上两次调用同一复合模块", size=9)
    d.box("adc", 3, 21, 25, 12, "探测信号\n输入 A", PALE_BLUE, BLUE)
    for i, sign in enumerate((1, -1), 1):
        key, mid = str(i), 27+sign*12
        d.box("ref"+key, 35, mid-9-4, 27, 8, "正弦参考 "+key, PALE_ORANGE, ORANGE)
        d.box("branch"+key, 73, mid-7, 47, 14, "解调反馈支路 "+key, PALE_GREEN, GREEN)
        d.box("out"+key, 132, mid-5, 25, 10, "输出 "+"AB"[i-1], border=GREEN)
        signal_y = mid+3
        d.edge(("adc", "right", .5+sign*.25), ("branch"+key, "left", 10/14),
               via=((31, 27+sign*3), (31, signal_y)), color=BLUE)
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
    d.text(80, 4, "数据与控制端口按功能设置，图中位宽均指单个端口。", size=8.0)
    return d.fig, d.check()


def agent_reuse_figure():
    """A requested edit, the reused probe, and the output reserved for the operator."""
    d = Diagram(115)
    d.text(80, 111, "(a) 实验要求与相应的设计选择", size=9)
    for i, (label, action, fill, colour) in enumerate((
        ("保留第一路", "沿用缩放器的输出\n保留原有接线", PALE_BLUE, BLUE),
        ("第二路参考为 6 MHz", "另选相位累加器\n和三角函数运算器", PALE_GREEN, GREEN),
        ("复用解调反馈支路", "调用已有复合模块\nPI 交点设为 1 kHz", PALE_GREEN, GREEN),
        ("输出 B 留给实验者", "保留待接输出端\n由实验者核对后连接", PALE_ORANGE, ORANGE),
    )):
        x, key = 3+i*39.5, str(i)
        d.box("intent"+key, x, 98, 35.5, 8, label, border=colour, size=8.25)
        d.box("edit"+key, x, 80, 35.5, 13, action, fill, colour, size=8.25)
        d.edge(("intent"+key, "bottom"), ("edit"+key, "top"), color=colour)
    d.ax.plot([3, 157], [76, 76], color="#B6C4CA", linewidth=.6)
    d.text(80, 71, "(b) 主画布上的原有连接、新增连接与待接输出", size=9)
    d.box("detector", 3, 30, 27, 13, "探测信号\n输入 A", PALE_BLUE, BLUE)
    d.box("shared", 41, 30, 32, 13, "共用缩放器\nSCLR", PALE_BLUE, BLUE)
    d.edge(("detector", "right"), ("shared", "left"), color=BLUE)
    for i, (side, acc, freq, trig, branch, pi, out, fill, color) in enumerate((
        (1, "ACCM", "10 MHz", "TRIG", "UCMP1", "303.564 Hz", "A", PALE_BLUE, BLUE),
        (-1, "ACC2", "6 MHz", "TRI2", "UCMP2", "1 kHz", "B", PALE_GREEN, GREEN),
    )):
        mid, k = 36.5+side*19, str(i)
        d.box("acc"+k, 3, mid-7, 27, 14, acc+"\n"+freq, fill, color)
        d.box("trig"+k, 41, mid-7, 32, 14, trig+"\n正弦参考", fill, color)
        d.box("branch"+k, 88, mid-9, 37, 18, "解调反馈 "+branch+"\nPI 交点 "+pi,
              fill, color, size=8.3)
        d.box("out"+k, 138, mid-5, 19, 10, "输出 "+out,
              PALE_ORANGE if i else fill, ORANGE if i else color)
        d.edge(("acc"+k, "right"), ("trig"+k, "left"), color=color)
        d.edge(("trig"+k, "right"), ("branch"+k, "left"), color=color)
        d.edge(("shared", "right", .5+side*.25), ("branch"+k, "left", .5-side/3),
               via=((80, 36.5+side*3.25), (80, mid-side*6)), color=color)
        d.edge(("branch"+k, "right"), ("out"+k, "left"),
               color=ORANGE if i else color, dashed=bool(i))
    d.text(37, 3.8, "原有通路", color=BLUE)
    d.text(80, 3.8, "工具新增通路", color=GREEN)
    d.text(127, 3.8, "虚线为实验者补接", color=ORANGE)
    return d.fig, d.check()


def agent_figure():
    """Separate the desktop per-call gateway from the live MCP write policy."""
    d = Diagram(128)
    d.text(44, 123, "(a) 桌面智能体", size=9.1)
    d.text(125, 123, "(b) 外部智能体", size=9.1)
    d.box("skill", 3, 101, 37, 15, "设计技能（Skill）\n搭建规则与示例", PALE_ORANGE, ORANGE)
    d.box("model", 48, 101, 37, 15, "语言模型\n选择下一步操作", PALE_ORANGE, ORANGE)
    d.box("runtime", 3, 74, 82, 16,
          "DeepSeek Harness 或原生引擎\n依据任务和工具回执组织推理与行动（ReAct）",
          PALE_ORANGE, ORANGE, size=8.2)
    d.edge(("skill", "bottom"), ("runtime", "top", 18.5/82), color=ORANGE)
    d.edge(("model", "bottom"), ("runtime", "top", 63.5/82), color=ORANGE, both=True)
    d.box("approval", 3, 44, 27, 16, "实验者\n逐次批准", border=BLUE)
    d.box("gateway", 41, 44, 44, 16, "桌面工具网关\n核对参数与操作权限", PALE_BLUE, BLUE)
    d.edge(("approval", "right"), ("gateway", "left"), color=BLUE, both=True)
    d.edge(("runtime", "bottom", 46/82), ("gateway", "top", 8/44),
           label="工具请求", label_at=(40, 67), color=BLUE)
    d.edge(("gateway", "top", 36/44), ("runtime", "bottom", 74/82),
           label="执行回执", label_at=(68, 67), color=BLUE)

    d.box("client", 93, 101, 64, 15, "外部应用与语言模型\nMCP 客户端", PALE_ORANGE, ORANGE)
    d.box("catalog", 93, 74, 29, 16, "独立 MCP 服务\n只读查询与校验", PALE_BLUE, BLUE, size=8.1)
    d.box("live", 128, 74, 29, 16, "实时 MCP 服务\n访问当前画布", PALE_BLUE, BLUE, size=8.1)
    d.edge(("client", "bottom", 14.5/64), ("catalog", "top"), color=BLUE, both=True)
    d.edge(("client", "bottom", 49.5/64), ("live", "top"), color=BLUE, both=True)
    d.box("plans", 93, 44, 29, 16, "资料与模块规格\n候选通路检查", border=BLUE, size=8.1)
    d.box("permission", 128, 44, 29, 16, "默认只读\n单独开启写权限", border=BLUE, size=8.1)
    d.edge(("catalog", "bottom"), ("plans", "top"), color=BLUE, both=True)
    d.edge(("live", "bottom"), ("permission", "top"), color=BLUE, both=True)

    d.box("canvas", 3, 22, 154, 12,
          "可视化前端（Qt 主线程）　　调用复合模块、连接端口、设置参数与查询状态", PALE_GREEN, GREEN)
    for node, x in (("gateway", 63), ("permission", 142.5)):
        d.edge((node, "bottom"), ("canvas", "top", (x-3)/154), color=GREEN, both=True)
    d.box("fpga", 3, 2, 154, 11, "FPGA　　按已配置的信号与控制通路逐拍运算", border=GREEN)
    d.edge(("canvas", "bottom", .35), ("fpga", "top", .35), color=GREEN,
           label="连接与参数", label_at=(47, 17.5))
    d.edge(("fpga", "top", .65), ("canvas", "bottom", .65), color=GREEN,
           label="配置与状态读回", label_at=(118, 17.5))
    return d.fig, d.check()


def pdh_figure():
    d = Diagram(122)
    for key, x, text, color in (("accm", 3, "ACCM\n调制相位", PURPLE),
                               ("cordic", 25, "CORDIC\n正弦参考", PURPLE),
                               ("eom", 47, "OUTPUT_C\nEOM 驱动", PURPLE)):
        d.box(key, x, 103, 19, 13, text, border=color, size=8.0)
    chain = [("input", "INPUT_C\n探测器采样", BLUE), ("mixer", "MIXER\n同步解调", BLUE),
             ("fir", "FIR\n误差低通", BLUE), ("pid", "PID\n反馈校正", BLUE),
             ("linear", "LTRN\n线性叠加", ORANGE),
             ("scaler", "SCALER\n增益／偏置\n输出限幅", ORANGE),
             ("output", "OUTPUT_B\n执行器驱动", ORANGE)]
    for index, (key, text, color) in enumerate(chain):
        d.box(key, 3+22*index, 72, 19, 15, text, border=color, size=8.0)
    d.edge(("accm", "right"), ("cordic", "left"), color=PURPLE)
    d.edge(("cordic", "right"), ("eom", "left"), color=PURPLE)
    d.edge(("cordic", "bottom"), ("mixer", "top"), color=PURPLE,
           label="调制参考", label_at=(45, 95))
    for a, b in zip(chain, chain[1:]):
        d.edge((a[0], "right"), (b[0], "left"), color=b[2])
    d.box("power_fir", 25, 44, 19, 14, "FIR2\n功率低通", border=GREEN, size=8.0)
    d.box("fsm", 58, 44, 23, 14, "PDH FSM\n捕获与交接", border=GREEN, size=8.0)
    d.box("scan", 91, 32, 19, 14, "ACC2\n独立扫描相位", border=ORANGE, size=8.0)
    d.edge(("input", "bottom"), ("power_fir", "left"), via=((12.5, 51),),
           color=GREEN, label="功率判定支路", label_at=(25, 63))
    d.edge(("power_fir", "right"), ("fsm", "left"), color=GREEN,
           label="功率输入", label_at=(51, 54))
    d.edge(("scan", "top"), ("linear", "bottom"), color=ORANGE,
           label="扫描／保持值", label_at=(113, 62))
    d.edge(("scan", "bottom", .24), ("fsm", "bottom", .33),
           via=((95.56, 28), (65.59, 28)), color=ORANGE,
           label="扫描输入", label_at=(80, 31))
    d.edge(("fsm", "top", .8), ("pid", "bottom"),
           via=((76.4, 65), (78.5, 65)), color=GREEN, dashed=True,
           label="PID 复位", label_at=(67, 66))
    d.edge(("fsm", "right"), ("scan", "left"),
           via=((86, 51), (86, 39)), color=GREEN, dashed=True,
           label="扫描暂停", label_at=(86, 61))
    # A compact line-style key, not a duplicate global figure title.
    d.ax.plot([116, 124], [111, 111], color="#3F3F3F", linewidth=.9)
    d.ax.plot([116, 124], [105, 105], color="#3F3F3F", linewidth=.9, linestyle=(0, (4, 2.5)))
    d.text(127, 111, "数据路径", size=8.0, align="left")
    d.text(127, 105, "控制路径", size=8.0, align="left")
    d.text(80, 23, "(a) 数据与控制连接", size=8.5)
    cards = [("manual", "手动启动：00→01\n功率阈值与连续计数"),
             ("automatic", "自动启动：00→10\n扫描边界\n幅度与时间标定"),
             ("handover", "进入锁定\nPID 使能／扫描暂停"),
             ("exit", "失锁退出\n持续计数与命令条件")]
    for index, (key, label) in enumerate(cards):
        d.box(key, 3+40*index, 5, 35, 13, label,
              fill=PALE_GREEN if index<2 else PALE_ORANGE, size=8.0)
    d.text(80, 1.7, "(b) 状态交接条件", size=8.5)
    report = d.check()
    report["data_route_count"] = sum(not edge["dashed"] for edge in d.edges)
    report["control_route_count"] = sum(edge["dashed"] for edge in d.edges)
    assert report["data_route_count"] == 13 and report["control_route_count"] == 2
    return d.fig, report
