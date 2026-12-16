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
    d = Diagram(103)
    d.box("aim", 3, 89, 154, 10, "基于 FPGA 的智能微纳光学控制系统", "#F4F4F4", size=9.5)
    columns = (
        ("rq1", 3, PALE_BLUE, BLUE, "RQ1　可复用硬件模块设计",
         "如何用同一组模块构建\n不同的光学控制通路？",
         "统一模块接口\n重配信号与控制通路",
         "模块仿真与通路切换\nPDH 稳频与双光梳本振校准"),
        ("rq2", 55.5, PALE_GREEN, GREEN, "RQ2　硬件参数实时读写",
         "如何在系统运行时调参\n并核对实际生效值？",
         "前端交互调参与物理量换算\n寄存器写入和回读",
         "片内参数更新与读回仿真\n前端模拟读写与波形采集"),
        ("rq3", 108, PALE_ORANGE, ORANGE, "RQ3　智能体辅助复杂系统设计",
         "如何根据实验目标确定\n模块、连接关系和参数？",
         "分解任务并生成配置方案\n检查资源、端口和参数约束",
         "离线搭建与修改控制通路\n核对操作过程和最终配置"),
    )
    for key, x, fill, color, title, question, method, evidence in columns:
        heading = d.box(key, x, 73, 49, 9, title, color, border=color)
        heading.text.set_color("white")
        d.box(key+"_question", x, 57, 49, 15, question, fill, border=color)
        d.box(key+"_method", x, 31, 49, 17, method, fill, border=color)
        d.box(key+"_evidence", x, 4, 49, 18, evidence, border=color)
        d.edge(("aim", "bottom", (x+24.5-3)/154), (key, "top"), color=color)
        d.edge((key+"_question", "bottom"), (key+"_method", "top"), color=color)
        d.edge((key+"_method", "bottom"), (key+"_evidence", "top"), color=color)
    return d.fig, d.check()


def optical_reuse_figure():
    d = Diagram(119)
    columns = (
        ("pdh", 5, PALE_BLUE, BLUE, "PDH 扫描捕获",
         "功率支路供捕获判定\n同步解调误差供 PID",
         "幅度、时间门限标定\n扫描识别共振区间",
         "暂停扫描相位累加器\n解除 PID 复位"),
        ("scalo", 86, PALE_GREEN, GREEN, "双光梳本振校准",
         "反 CORDIC 相位供频偏估计\n指定 FIR 输出供 PID",
         "相位差分与窗口累加\n更新本振偏置",
         "等待校正在链路中传播\n解除指定反馈复位"),
    )
    for key, x, fill, color, title, observe, decide, handoff in columns:
        d.box(key, x, 104, 69, 10, title, fill, border=color)
        d.box(key+"_observe", x, 80, 69, 15, observe, border=color)
        d.box(key+"_decide", x, 56, 69, 15, decide, fill, border=color)
        d.box(key+"_handoff", x, 32, 69, 15, handoff, fill, border=color)
        d.edge((key, "bottom"), (key+"_observe", "top"), color=color)
        d.edge((key+"_observe", "bottom"), (key+"_decide", "top"), color=color)
        d.edge((key+"_decide", "bottom"), (key+"_handoff", "top"), color=color)
    d.box("common", 5, 5, 150, 13,
          "共享既有资源：相位累加、混频、FIR、PID 等运算模块\n以及数据／布尔控制互联与寄存器接口", "#F4F4F4")
    for key, x, _, color, *_ in columns:
        d.edge(("common", "top", (x+34.5-5)/150), (key+"_handoff", "bottom"),
               color=color, dashed=True)
    d.text(80, 24, "虚线表示复用，不是物理连线", size=8.1)
    return d.fig, d.check()


def system_figure():
    d = Diagram(115)
    d.box("task", 3, 94, 27, 15, "用户意图\n实验任务", PALE_ORANGE)
    d.box("agent", 42, 94, 43, 15, "Agent 双引擎运行时\n网关校验与单次批准", PALE_ORANGE)
    d.box("extension", 99, 94, 28, 15, "新 RTL 扩展方案\n（未启用）", PALE_ORANGE, size=8.0)
    d.edge(("task", "right"), ("agent", "left"))
    d.edge(("agent", "right"), ("extension", "left"), dashed=True)
    d.box("qt", 3, 61, 45, 15, "Qt 集成工作台\n画布、参数与实验记录\n示波及 PDH 配置", PALE_BLUE, size=8.2)
    d.box("registers", 80, 61, 47, 15, "参数 RAM／状态回读 RAM\n影子提交／独立只读状态", PALE_BLUE, size=8.2)
    d.edge(("agent", "bottom"), ("qt", "top"), via=((63.5, 84), (25.5, 84)),
           color=ORANGE, dashed=True, label="工具调用与结果反馈", label_at=(45, 87.2), both=True)
    d.edge(("qt", "right", .72), ("registers", "left", .72), color=BLUE, dashed=True,
           label="命令提交", label_at=(64, 75))
    d.edge(("registers", "left", .28), ("qt", "right", .28), color=BLUE, dashed=True,
           label="协议应答与寄存器回读", label_at=(64, 60))
    d.box("adc", 3, 33, 22, 14, "ADC\n观测采样", PALE_GREEN)
    d.box("fpga", 38, 33, 52, 14, "FPGA 实时反馈\n数据／布尔路由、运算与状态机", PALE_GREEN, size=8.2)
    d.box("dac", 103, 33, 24, 14, "DAC／执行器\n校正输出", PALE_GREEN, size=8.2)
    d.box("plant", 38, 6, 52, 14, "被控光学系统\n激光、参考腔或拍频链", PALE_GREEN)
    d.edge(("adc", "right"), ("fpga", "left"), color=GREEN)
    d.edge(("fpga", "right"), ("dac", "left"), color=GREEN)
    d.edge(("registers", "bottom", .38), ("fpga", "top", .75),
           via=((97.86, 53), (77, 53)), color=BLUE, dashed=True,
           label="参数／状态接口", label_at=(86.5, 56), both=True)
    d.edge(("dac", "bottom"), ("plant", "right"), via=((115, 13),), color=GREEN)
    d.edge(("plant", "left"), ("adc", "bottom"), via=((14, 13),), color=GREEN)
    d.layer("planning_layer", 92, 19, "智能规划层\n（非实时）", PALE_ORANGE, ORANGE)
    d.layer("configuration_layer", 59, 19, "配置与交互层\n（非实时）", PALE_BLUE, BLUE)
    d.layer("realtime_layer", 6, 41, "硬件实时\n反馈闭环\n（确定性延迟）", PALE_GREEN, GREEN)
    return d.fig, d.check()


def agent_figure():
    d = Diagram(112)
    d.box("request", 3, 94, 32, 13, "用户任务\n聊天与停止", PALE_ORANGE)
    d.box("runtime", 49, 94, 58, 13, "智能体运行时\nHarness／Native", PALE_ORANGE)
    d.box("model", 122, 94, 35, 13, "模型服务\n响应与工具请求", PALE_ORANGE, size=8.2)
    d.edge(("request", "right"), ("runtime", "left"))
    d.edge(("runtime", "right"), ("model", "left"), both=True)
    d.box("approval", 3, 61, 29, 18, "操作员\n单次批准", PALE_BLUE)
    d.box("gateway", 49, 61, 58, 18, "工具网关\n结构／参数／上下文检查\n取消、去重与分级回执", PALE_BLUE, size=8.2)
    d.box("schema", 122, 61, 35, 18, "目录与参数规范\n类型、范围与资源", PALE_BLUE, size=8.0)
    d.edge(("runtime", "bottom"), ("gateway", "top"), both=True,
           label="工具请求／观察", label_at=(99, 87), color=BLUE)
    d.edge(("approval", "right"), ("gateway", "left"), both=True, color=BLUE)
    d.edge(("schema", "left"), ("gateway", "right"), color=BLUE)
    d.box("executor", 49, 34, 58, 14, "执行器与画布桥接\nQt 主线程操作", PALE_GREEN)
    d.box("host", 49, 7, 58, 14, "Qt 画布／设备接口\n本地配置、提交与回读", PALE_GREEN, size=8.2)
    d.edge(("gateway", "bottom"), ("executor", "top"), both=True, color=GREEN)
    d.edge(("executor", "bottom"), ("host", "top"), both=True, color=GREEN)
    d.box("mcp", 122, 34, 35, 14, "独立只读 MCP\n候选设计检查", PALE_BLUE, size=8.2)
    d.edge(("mcp", "top"), ("schema", "bottom"), both=True, color=BLUE)
    d.text(139.5, 21, "stdio／回环 HTTP", size=8.0, color=BLUE)
    d.text(25, 13, "配置与智能体路径\n均在实时反馈环外", size=8.0)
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
