# VHDL 模块仿真与论文插图

本目录保存论文使用的 RTL 仿真工程、Python 逐周期参考模型、激励、参数、原始结果和插图。测试直接执行 `rtl/` 中归档的原始 VHDL，再与 Python 定点模型比对；图片读取保存的 RTL 输出及 VCD 内部信号绘制。

快速查看：[全部波形图](figures/README.md) · [验证结果与原始数据索引](reports/validation.md) · [完整运行摘要](reports/summary.json)。

## 覆盖范围

| 分组 | 归档及仿真对象 | 激励与检查 |
| --- | --- | --- |
| 信号发生 | accumulator、trigonometric、scaler 及实际级联链路 | 正弦、余弦、锯齿波、倍频、暂停、复位、偏置及内部 PI |
| 相位处理 | trigonometric、inv_trigonometric、unwrapper | 全部 65536 个正向相位输入码、四象限相位解算、跨模边界及有界解卷绕 |
| 线性运算 | mixer、linear_transformer、scaler | 双音混频、和差频、二维变换、增益、偏置、限幅及回绕 |
| FIR | fir_filter 的 16/32/64 抽头支路 | 冲激、阶跃、多频、直流增益与浮点卷积比较 |
| IIR | iir_filter 的两条并行支路 | 四阶散布递归及 Butterworth 低通，全部前馈和反馈系数、冲激、阶跃、多频与浮点传递函数比较 |
| PID | pid_controller | P/I/D 独立通路、漏积分、反向误差、积分状态限幅、输出限幅与自动复位 |
| 路由 | signal_router 的 64 路数据及 64 路控制 | 路由源选择、切换、保持、禁用及四种 IO 缓冲模式 |
| 应用控制 | pdh_state_machine、SCALO_state_machine | PDH 手动与自动标定/锁定；SCALO 相位差分、滑动窗、偏置更新、清零与 PID 交接 |
| 参数存储 | parameter_ram_0/64/128/256/512/1024/2048/4096 | 影子写入、多参数原子提交、掩码更新与同步读回 |

共 13 类信号处理及应用内核、8 档参数存储器和 1 条组合信号发生链路。标准内核分别覆盖 `buf_none`、`buf_i_only`、`buf_o_only`、`buf_for_io`，合计 82 个确定性场景。固定随机种子为 `20261203`。范围围绕论文的数字信号处理和控制逻辑；板卡顶层、厂商时钟/DDR/ADC/DAC 原语属于器件级集成工程。

## 新版 f2116d4 与历史基准

新版原始源码、流水参考、82 场景重跑、A→B→A、运行时及 MCP 记录单列在 [latest_revision](latest_revision/README.md)。旧 rtl、models、data、vectors 和 reports 保留 273b291 的基准；下列旧入口用于复现历史记录。当前路由、参数提交和往返切换图读取新版数据，源码与图件目录标明来源。

新版延迟依次为配置 12 ns、PID 输入 24 ns、PID 输出 40 ns、监测口 48 ns；原 8/16/32/36 ns 仅对应旧版。软件全集 536 项包含 524 通过、11 跳过和一项旧依赖文件断言失败，19 项实际 Harness 集成和八组只读 MCP 请求分别统计。

## 论文方法与复现资料索引

- 第二、三章采用[串口请求帧格式](latest_revision/sources/python%20control/qt_bus.py)及[模块驱动的读写次序](latest_revision/sources/python%20control/module.py)计算请求发送时间。图 3.2 和表 3.1 的依据为[双路复用对照](reports/frontend_reuse.json)。
- 第四章的 PDH 方案包括[光路与控制接线图](experiments/pdh-design/references/pdh-layout.md)、[连接清单](experiments/pdh-design/references/pdh-route.json)和[技能说明](experiments/pdh-design/SKILL.md)。表 4.1 至表 4.3 的[实验计数](experiments/agent_instruction_counts.json)按指令或模型分组。第 5.5.1 节的[分步调频](reports/pdh_replay.json)中，累加器甲、乙分别对应 `ACCM` 和 `ACC2`。
- 第 5.2 节采用 `setup_pdh` 和 `setup_sclo` 作为[参考路由](reports/optical_routes.json)。全局布尔端口的[编号起点](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/python%20control/port_numbers.py#L3-L5)有 64 和 96 两种约定，比较时以模块、方向和模块内序号为准。实际接线方法见[搭建程序](optical_routes.py)。
- 第 5.3 节的反向 CORDIC 边界对照见[边界输入波形](latest_revision/results/data/inv_trigonometric_buf_for_io.csv)和[反向 CORDIC 内核](latest_revision/sources/modules/inv_trigonometric/inv_trigonometric.vhdl#L110-L130)。FIR 基准用 `firwin` 设计，多项式分解对照用 `residuez` 求留数。图 5.4 对照[纯比例切换](latest_revision/results/reports/runtime_aba.json)、[传播时序](latest_revision/results/reports/runtime_propagation.json)与[积分状态](reports/runtime_pi.json)。
- 第 5.4 节给出 [PDH 数值模型及逐拍回放](reports/pdh_closed_loop.json)。[SCALO 数字本振耦合](reports/scalo_study.json)及双光梳锁定实验的论述移至[双光梳实验暂存稿](../毕业论文初稿/双光梳实验_暂存.md)。RTL 功能仿真使用 GHDL 6.0.0。[复现环境与基准数据](latest_revision/README.md)列出不同寄存结构下的周期参考。[第五章验证索引](reports/chapter5_evidence.json)区分各组数据的来源与适用范围。
- 第 5.5.1 节的两组授权对照分别见[累加器调参与清空画布的对照](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/tests/test_harness_qt_e2e.py#L170-L241)和[实时画布权限试验](reports/agent_interfaces.json)。候选参数与通路的校验依据[独立只读请求](latest_revision/results/mcp_stdio.json)。第 5.5.1 节的 [Qwen3.8-27B 试验](experiments/qwen38_27b/README.md)分开统计 20 轮 PDH 简短指令、72 轮离线配置和 24 轮接线。另用相同的具名参数接口和判据比较[三种指令](experiments/qwen38_27b/prompt_pairs/manifest.json)，每种 20 轮。针对原具名参数组的 3 个种子，另做[分步搭建](experiments/qwen38_27b/staged/manifest.json)，检查实际取得前端回执后的接线结果。

[软件测试全集](latest_revision/results/software_suite.json)在 macOS、Python 3.14、PySide6 6.11.1 和 Qt 离屏模式下运行。536 项中 524 项通过，11 项跳过，1 项未通过。64 项前端调参与采集检查及 19 项受控运行时集成检查已计入全集。未通过项涉及 MCP 依赖声明所在的文件，具体原因与跳过项见[环境及测试说明](latest_revision/README.md#结果与统计单位)。这些测试与模型配置试验分别统计。

[正弦波发生器开发试验](experiments/loop_sine/README.md)的设计与结果见第 4.2.4 节和第 4.3 节。第 5.5.2 节给出作者进行的 GHDL 补充仿真、相位修正和接口封装。图 5.10 取自补充仿真的逐拍输出。

从论文根目录复核各组数据、同步全文并检查结构可依次运行下列命令。

```sh
python3 python_test/run.py --no-plots
python3 python_test/runtime_aba.py
python3 python_test/runtime_pi.py --check
python3 python_test/iir_experiment.py --check
python3 python_test/pdh_closed_loop.py --check
python3 python_test/scalo_study.py --check
python3 python_test/loop_sine.py --check
python3 tools/chapter5_evidence.py --check
python3 python_test/audit_pdh.py
python3 python_test/plot_results.py
python3 tools/sync_thesis.py
python3 -m unittest discover -s python_test/tests -v
python3 tools/audit_thesis.py
```

## 运行

已有 NumPy、SciPy、Matplotlib 与 GHDL 时，从仓库根目录运行：

```sh
python3 python_test/run.py --no-plots
python3 python_test/runtime_aba.py
python3 python_test/audit_pdh.py
python3 python_test/plot_results.py
python3 -m unittest discover -s python_test/tests -v
python3 tools/sync_thesis.py --check
```

创建独立 Python 环境并准备工具：

```sh
sh python_test/setup.sh
python_test/.venv/bin/python python_test/run.py
```

Apple Silicon 的本地安装脚本从 GHDL 官方发布下载 6.0.0，并验证固定 SHA256 后解压到 `.tools/ghdl/`。已有仿真器时也可用 `--ghdl /absolute/path/to/ghdl`，或设置 `GHDL`。Linux 可使用系统安装的 GHDL。下载遵循环境中的 HTTPS 代理配置。中文图形优先使用 Arial Unicode MS 或 Noto Sans CJK SC。

仅复现一个场景或仅从已有数据重新绘图：

```sh
python3 python_test/run.py --case fir64_impulse --no-plots
python3 python_test/plot_results.py
```

完整运行更新 `reports/summary.json`；局部运行单独更新 `summary_selected.json`，不将局部结果计作全量通过。

## 原始文件与数据

| 路径 | 内容 |
| --- | --- |
| `rtl/` | 字节一致的原始 VHDL、IIR 系数设计程序及其依赖 |
| `source_manifest.json` | 来源仓库、提交号、逐文件 SHA256 |
| `models/` | 有符号定点、截断、回绕、饱和、同时赋值和流水线模型 |
| `cases.py` | 原始测试场景、参数设计和固定随机种子 |
| `testbenches/` | 可独立使用的 VHDL 测试平台源码 |
| `vectors/*.txt.gz` | 实际输入仿真器的十六进制逐周期激励，gzip 无损压缩 |
| `vectors/*.json` | 列定义、时钟、缓冲模式、参数字和测试条件 |
| `data/*.csv` | 时刻、输入、参数编号、RTL 输出、参考输出及 VCD 内部状态 |
| `data/*.vcd.gz` | 仿真器直接生成的原始 VCD，gzip 无损压缩，可供 GTKWave 打开 |
| `reports/*.json` | 比较样本数、差异、独立数学检查和原始数据校验和 |
| `reports/*.log.gz` | 原始仿真命令和仿真器日志 |
| `figures/` | [26 张生成插图](figures/catalog.json)（正文 24 张，暂存 2 张）及[12 组补充核对图件](figures/verification_catalog.json)，均提供 PNG、SVG、PDF |

CSV 中 16 位数据端口按有符号码保存；1 位控制端口为 0/1；大于 64 位的总线为完整十六进制字符串，64 位控制总线使用精确整数。参数总线以 `parameter_id` 关联同名 `*_parameters.json`。`X` 原样保留初始化期间的不定值。

时钟周期为 4 ns，输入在下降相位更新，上升沿后 1 ns 采集输出，即第 `n` 行时间为 `4*n+3 ns`。初始化先使反馈流水线接收确定输入，再复位相位和控制状态；严格比较从第 160 周期开始，随后测试中的暂停、复位、更新和状态交接全部纳入比较。没有复位分支的流水寄存器保留其原始 RTL 行为。

独立数学检查包含：CORDIC 对正余弦/atan2 的误差；FIR 对浮点卷积的误差与归一化增益；IIR 对量化系数传递函数的误差；PID 输出界限；PDH 锁定可达性；SCALO 偏置和控制交接；参数存储器的原子提交与掩码更新。PID、PDH 和 SCALO 的关键内部寄存器还从 VCD 采样，与 Python 状态逐周期核对。

## 论文插图

波形与数值图由 `waveform_layout.py` 在各分图下方放置图例和居中的分图短标题。同一行的短标题对齐。采样条件、阴影与虚线的含义及结果说明集中写在论文中整幅图下方的编号图注内，按分图顺序排列。导出时检查图例和短标题是否遮挡绘图区、坐标轴或相邻分图，12 张正文波形与数值图、1 张暂存的 SCALO 波形图以及 12 张补充波形图的结果保存在[波形排版检查](reports/waveform_layout.json)。PNG、SVG 与 PDF 共用布局，重新运行 `plot_results.py` 即可从归档数据复现。

系统总图、智能体网关图与 PDH 接线图由 `academic_diagrams.py` 统一排版，采用 156 mm 原始印刷宽度、至少 8 pt 图内文字、正交连线和按方框边界计算的端点。全图图题保留在正文图片下方；图内仅保留功能标签、分层标记及必要子图说明。导出前检查真实字体边界、连线穿字和方框重叠，结果见 `reports/system_architecture_layout.json` 与 `reports/pdh_wiring_layout.json`。PNG、SVG、PDF 使用同一布局，PDF 以其原始宽度插入论文。

图 2.1 根据 `setup_pll` 和 `setup_duallock` 的实际接线对比相位反馈和双路控制，仅画出主通路。图 2.2 根据顶层与模块源码说明统一封装。两图可用 `python3 python_test/plot_results.py --only hardware_architecture` 重新生成。

第二章比较信号发生、CORDIC 运算、混频、滤波与积分响应。第三章以三张前端界面图和一张复合模块图说明连线、交互调参、滤波器设计与封装复用。第四章用智能体交互图和 PDH 内部接线图说明如何从实验目标生成控制线路。第五章保留通路对照、IIR 数值分析、往返切换、PDH 接线与闭环响应、微腔稳频实测和正弦波相位校验。正文和各章使用相同的相对路径。

仿真时钟用于定义离散时间轴。图中的数字码、逻辑状态与定点误差来自 RTL 功能仿真；板级相位噪声、模拟转换器噪声和光学稳频性能按论文相应的实验测量条件评价。

第 5.3.1 节的[相位累加器补充波形](figures/dds_control.png)直接使用 CSV 中的原始采样时间 `time_ns / 1000`，两路相位按有符号码以阶梯线显示；（a）、（b）来自同一暂停/复位场景，（c）来自独立反馈场景。运行 `python3 python_test/audit_dds.py` 可复核相位增量、模关系、周期、暂停、复位以及 CSV 与 VCD 的一致性，结果保存在 `reports/dds_figure_audit.json`。

## 本轮补充验证与论文核对

- [A→B→A 报告](reports/runtime_aba.json)：固定 RTL 中并列实例化 FIR/IIR 与共同 PID，仅改写路由 RAM。16,320 次端口比对无失配，两次回读及数据/控制统一提交均符合预期。片内提交至路由输入切换为 16 ns；这是功能仿真传播量。
- [PDH 实际接线](reports/pdh_configuration.json)：对归档 `setup_pdh` 作 AST 核对，13 条数据连接、2 条控制连接；功率判定与解调误差分开，扫描与调制使用独立累加器。
- [PDH 事件](reports/pdh_events.json)：原始 VCD 的时间标定完成采样点为 22.227 μs，PID 使能采样点为 37.015 μs。
- [审阅建议与依据](paper_audit/README.md)：贡献归属、技术修正、章节与材料对应关系。

`runtime_aba.py` 保留独立测试平台、参数、激励、CSV、VCD 与日志。该补充集与 `summary.json` 的 82 场景分开统计；`reports/revision_validation.json` 汇总本轮从原始 RTL 重新运行的结果及归档 CSV 一致性。

重绘往返切换、PDH 接线和相关核对图件可运行以下命令。

```sh
python3 python_test/plot_results.py --only pdh runtime_reconfiguration runtime_pi_reconfiguration pdh_wiring
python3 tools/audit_thesis.py
```

完整重画仍使用 `plot_results.py`。局部绘图保留其他图件及其清单记录。

公式渲染检查另采用 Node.js 22.12 及以上版本和锁定的 KaTeX/Markdown 依赖：运行 `npm ci --prefix tools --ignore-scripts` 后执行 `npm --prefix tools run check:math`。结构检查与渲染报告分别保存为 `reports/paper_structure.json` 和 `reports/thesis_math.json`。运行 `python3 python_test/replay_validation.py` 可在临时目录复跑并核对归档数据，保持原有基准数据不变。

## 第五章验证索引与 IIR 定点对照

第 5.1 节说明离线配置、数字仿真、微腔稳频实验和智能体试验的评价方法。[机器可读证据索引](reports/chapter5_evidence.json)逐项绑定设计章节、结果位置、数据来源、指标和结论边界。12 条记录对应正文，A2、L2 依据暂存稿中的原节号单独核对。索引另将实现后时序、板级时延、独立频率稳定度、人机任务对照以及新模块的板级验证与跨任务改进单列为待测项目。运行 `python3 tools/chapter5_evidence.py --check` 可检查正文和归档是否一致。

图 5.3 对比多项式分解法与共轭极点法生成的 IIR 系数，用四组独立 RTL 仿真区分浮点分解、系数舍入、递归运算与输出取位误差。[报告](reports/iir_fixed_point.json) · [原始数据与复现步骤](experiments/iir_fixed_point/README.md)。运行 `python3 python_test/iir_experiment.py --check` 可从保留的波形重算指标；该补充组不计入 82 个基准场景。生成和筛查不改变上位机或 FPGA 行为。

## PDH 数学对象与 FPGA 交接

图 5.6、图 5.7 和表 5.7 来自 [PDH 数学闭环与独立 RTL 回放](experiments/pdh_closed_loop/README.md)。[调研](experiments/pdh_closed_loop/PDH_理论与实验调研.md)给出光学鉴频与实验流程。[报告](reports/pdh_closed_loop.json)列出表中六种工况、全程限幅的初态对照、基带定标、相位裕度与标称捕获门控的 4 ns 回放。运行 `python3 python_test/pdh_closed_loop.py --check` 可复核。该仿真独立于透射端的光路实验。

## 微腔稳频实测与暂存的本振校准研究

图 5.8 和图 5.9 取自项目报告的第 22、23 页，暂存稿原图 5.11 按实验接线绘制。[实验数据摘要](lab_observations.json)记录两项调试的工作点与图像校验值。运行 `python3 tools/lab_readout.py` 可复核图 5.9 在 14–16 Hz 的图读值。该方法按横坐标对数标度取 10 个像素列，按曲线分离的三个纵坐标区间分别提取轨迹。每组包含其平均曲线，逐列取轨迹像素的纵坐标中位数，按纵轴刻度换算。各状态的代表谱值为各列读数的中位数。按相同频偏对未舍入的自由运行与板卡锁定读数作差，报告中位数、范围及以 15 Hz 为界的两段中位数。纵轴每像素对应 140/582 dB，两条曲线各向相反方向偏移一个像素时，谱差改变约 0.48 dB。这些量只描述读图结果与定位敏感度，无法代替独立重复测量或延时自外差定标。表 5.12 对五个配置函数的输入选源表分别求交集和并集，由 `tools/chapter5_evidence.py` 从源码重算。

暂存稿原图 5.10 来自 [12 组 SCALO 补充对照](experiments/scalo_study/README.md)，使用 f2116d4 的原始状态机与累加器。[报告](reports/scalo_study.json) 区分直接相位输入与数字本振耦合、窗口建立与反馈释放，并记录量化、相位歧义、重触发和偏置回绕。运行 `python3 python_test/scalo_study.py --check` 可从归档激励和 VCD 重算；该组不并入 82 场景或旧边界场景。

## 带积分的运行时重配

图 5.4（a）、（b）给出纯比例控制下的往返切换与传播延迟。（c）、（d）采用同一版 f2116d4 RTL，比较「恒 FIR」「切换保留积分」「切换显式复位」。重新选中 FIR 后按同一时刻与恒 FIR 比较，并用积分轨迹解释残差。运行 `python3 python_test/runtime_pi.py --check` 可不启动 GHDL 复核三组 VCD、CSV 与指标；[复现说明](experiments/runtime_pi/README.md) 给出了隔离重跑方法。此实验不与纯比例往返、82 场景基准或九个历史边界场景合并计数。

## 状态与数值边界复核

Agent 的真实 Qt 画布执行另见 [MCP 实测记录](agent_live/README.md) 和 [独立验收报告](reports/agent_live.json)。报告分别统计原版布局失败、修正后的两项 MCP 任务、四次精确回放与原应用模型的鉴权失败，保存真实图对象、工具返回和渲染图。人机成对协议、外部智能体执行与原样回放各有独立统计口径。

本轮按原始 RTL 增加九个边界场景，独立于 82 个基准场景。测试的“通过”表示实际 RTL 与定点模型一致、预定边界已复现，不表示所有被测配置均满足应用要求。

```sh
python3 python_test/runtime_aba.py --baselines
python3 python_test/boundary_validation.py
python3 python_test/audit_agent_contracts.py
python3 python_test/plot_results.py --only iir runtime_reconfiguration pdh_wiring boundary_figures system_architecture
python3 -m unittest discover -s python_test/tests -v
```

- `runtime_always_a/b` 是相同输入、参数、时钟下始终选定 FIR/IIR 的真实 RTL 对照。`runtime_propagation.json` 区分配置字 8 ns、实际 PID 输入 16 ns、PID 输出 32 ns、监测口 36 ns；传播期间的目标基线差为 207/300 LSB，到达后 64 点为 0 LSB。原始 `runtime_aba.csv` 保持不变。
- `pdh_restart_retained/reset/fresh` 对照 800 周期标定后以 450 周期重启、复位后重启和首次启动；第二轮仅保留旧门限时使能反馈。`pdh_manual_recovery` 检验失锁退出、保持命令及重新给出启动边沿。
- `scalo_cancel_early/locking` 区分校准中撤销与进入锁定后撤销；偏置更新至反馈释放为 129 周期。
- `iir_pole_sweep.csv` 保留 123 个截止频率、两支路的量化反馈系数、整数 D(1) 与最大极点模。`iir_long_1000/10000000` 保存长阶跃与零输入；`iir_unitroot_seeded` 先激励递归状态，再于第 4096 周期切入 1 kHz 系数并置零输入，保存内部状态回绕与输出限幅记录。
- `boundary_validation.json` 汇总 584720 次端口、1241224 次内部状态比对（其中 719936 次为 IIR 递归状态）。CSV、VCD、激励、参数和仿真日志均按场景原名保存。
- `agent_contracts.json` 为执行归档 Python 方法的隔离源码合约检查，覆盖 5 项调用路径。它使用替身对象，不是模型效果、手动 GUI 用时或实际设备试验。

三类补充测试均保留原始设计提交与数据哈希。运行 `boundary_validation.py --audit-only` 从已有数据重算报告；该步骤不重跑 RTL。图 1.1 为系统总体架构图，图 5.2 对应 IIR 数值边界。第 5.4.1 节讨论 [PDH 重启](figures/pdh_restart_boundary.png)。第 5.3.1 节保留 [SCALO 撤销命令](figures/scalo_cancel_boundary.png)的模块级边界仿真，完整的校准研究见暂存稿。图 5.1 由 `plot_results.py --only optical_workflows` 生成。

手动 GUI 与 Agent 的共同任务、成功等级和记录字段见 [对照协议](experiments/agent_gui_protocol.json)，尚无成对数据。历史[离线配置任务 v1](experiments/agent_offline_v1/README.md) 已完成 12 项网关参考和两个各 36 轮的本地模型条件，与受控运行时集成、MCP 测试分别统计。板级与光学性能的评价依据见第 5.6 节，详细测量方案见[附录 B](../毕业论文初稿/附录B_板级与光学性能测量方案.md)。

## 两类光学控制通路的复用与局部接线

图 5.1 与表 5.1 对照[四套离线配置](reports/optical_routes.json)。脚本读取两个版本的端口定义与配置函数，在 Qt 工作台内保存同一“混频滤波”定义，在独立画布上通过工具网关搭建基础模块版和封装版。板边端口通过 Qt 模拟接入，路由记录按“源、目的”排列，上传前截取。核对范围为接线，未加载实验用滤波系数或接入光学对象。

表 5.11 的[局部接线记录](experiments/qwen38_27b/optical_completion.json)独立于原 12 项模型任务。以每个封装版的 13 条已有路由为起点，按实际入边概括候选支路，模型仅为两个待接输入各选一个来源。两个列表分别正排和倒排，回复字段的枚举顺序固定，允许重复选源。按原目的端顺序执行请求。每种次序使用种子 41、42、43，在两套参考配置上合计 24 轮离线接线。相同任务的顺序对照不能当作 24 种独立设计。

在论文仓库根目录执行以下命令。`dc` 指向包含提交 `f2116d4` 与 PySide6 环境的 DClocking 仓库。前两条 Python 命令可直接复核存档和重绘图。后两条在临时目录生成单独记录，模型试验使用本机 Ollama 缓存中的 `qwen3.8:27b`，服务仅监听本机回环地址。不同模型权重、运行库和硬件可能影响回答。

```sh
dc=/path/to/DClocking
out=$(mktemp -d)
python3 -B tools/chapter5_evidence.py --check
python3 -B python_test/plot_results.py --only optical_workflows
"$dc/.venv/bin/python" -B python_test/optical_routes.py "$dc" --output "$out/routes.json"
OPTICAL_MODEL=qwen3.8:27b "$dc/.venv/bin/python" -B python_test/optical_completion.py "$dc" --output "$out/completion.json"
```

## 智能体通过前端复用已有支路

第 5.5.1 节的双路扩展结果见[画布操作记录](reports/agent_reuse.json)。在论文仓库根目录运行以下命令。`dc` 指向含提交 `f2116d4d99a91e940784ed300508ca394c7a79ab` 与 PySide6 环境的 DClocking 仓库。

```sh
dc=/path/to/DClocking
"$dc/.venv/bin/python" -B python_test/agent_reuse.py "$dc" --output python_test/reports/agent_reuse.json
```

脚本向 Native 运行时发送第 5.5.1 节的双路扩展指令。预设程序按既定顺序请求工具，根据前端返回的节点名、端口序号和参数字段调整调用参数。脚本核对原有节点及连线、复合模块的内部路由和两路 PID 的交点设定值，最后在 Qt 画布上模拟实验者补接输出 B。记录以 `<PI交点频率>` 代替每次封装时随机生成的参数标识，便于比较。运行中不访问串口，不调用语言模型。该记录独立于软件测试全集和第 5.5.1 节的离线模型评价。

## 第四章的智能体接口检查

[图 4.1](figures/agent_reuse.png)说明智能体如何使用工具和实验技能。[图 4.2](figures/agent_gateway.png)依据离线画布生成，保留 10 个节点、9 条数值连接和 2 条控制连接。配套的 [PDH 实验技能](experiments/pdh-design/SKILL.md)包括[光路与控制接线图](experiments/pdh-design/references/pdh-layout.md)和[端口清单](experiments/pdh-design/references/pdh-route.json)。清单用信号用途标识模块，可适应不同的实例分配。

表 4.1 至表 4.3 使用[作者提供的三组汇总计数](experiments/agent_instruction_counts.json)。前两组用原记录中标注为 27B 的 Qwen 模型执行相同的六条指令，每条在两种实验技能设置下各重复 20 次。每组总正确率的分母为 120。表 4.2 的百分点变化先按正确次数之差计算，再四舍五入，合计为 (119 − 103) / 120 × 100 ≈ 13.33。表 4.3 按原始标识分组，每组单独统计 20 次 PDH 搭建结果。原始汇总保留原拼写。[核对程序](../tools/chapter5_evidence.py)用 INSTRUCTION_LABELS 将各组映射到论文中的名称，再逐行核对次数与百分比。三组数据分表报告，不跨表累加试次。运行 `python3 -B tools/chapter5_evidence.py --check` 可以从汇总计数复核三个表中的次数与百分比。汇总未提供逐轮调用时的实际模型标识。公开名称只用于统一写法，不据此推断服务端快照、Qwen 代际或量化格式。

图 4.2 对应的[单轮方案选择试验](agent_skill_selection.py)使用[固定的操作说明和指令](experiments/pdh-design-cases.json)。在论文仓库根目录使用能导入 PySide6 和 mcp 的 Python 环境。需安装 Ollama 并已缓存与离线评价清单摘要相符的 `qwen2.5:1.5b-instruct` 模型，`dc` 指向含提交 `4b1c77a` 的 DClocking 仓库。

```sh
dc=/path/to/DClocking
python3 -B python_test/agent_skill_selection.py "$dc" --models "$HOME/.ollama/models" --output /tmp/agent_skill_selection.json
diff -u python_test/reports/agent_skill_selection.json /tmp/agent_skill_selection.json
```

模型只收到当前指令和三项操作说明。固定随机种子与温度，每条指令遍历六种排列。程序将实际选择交给断开设备的空白 Qt 画布。选择 PDH 时按端口清单生成内部连接，选择混频滤波时创建一个复合模块，选择只读时保持画布不变。每次读取实际画布，只有相同选择的画布结果逐项相同，才在[记录](reports/agent_skill_selection.json)中按选项合并存储。模型没有参与逐条选端口，也没有控制板卡。运行 `python3 -B tools/chapter5_evidence.py --check` 可由原始回复复核该组选择记录及图 4.2 的端点、端口与参考线路。该项检查独立于第 4.3 节的三组实验。

第 5.5.1 节的[离线复现](reports/pdh_replay.json)使用预设程序直接读取清单。以含下述提交的 DClocking 仓库为 `dc`，在论文仓库根目录执行。实测环境为 Python 3.13、PySide6 6.12.0 和 mcp 2.2.0。Python 环境需能加载 Qt 的 offscreen 插件。

```sh
dc=/path/to/DClocking
python3 -B python_test/pdh_replay.py "$dc" --output /tmp/pdh_replay.json
diff -u python_test/reports/pdh_replay.json /tmp/pdh_replay.json
```

脚本导出固定提交，调用进程内 MCP 客户端和服务端，将请求交给 Qt 主线程执行。第一次创建 10 个基础节点，通过工具连接 11 条内部连线，模拟人工补接 4 条板卡连线。程序读取画布并将连接按用途写入临时文件。第二次读取该文件，反向分配两个累加器。两组均以 4 MHz 参考频率、1 kHz 扫描频率和单位倍率为初始条件，沿三角函数运算器的相位输入确定调节对象，依次调至 6、8、10 MHz，逐次核对画布后等待 1 s 再执行下一步。另在隔离的空白画布上恢复第二组配置，故意沿用第一组的旧实例名。这组反例仅用于验证错选分支时缓存仍可与请求相符。每组结束后立即停止。串口访问被禁用，路由提交被拦截，设参仅更新本地缓存。未启动常驻服务，未调用语言模型，也未测量定时精度。

上述方案选择与模板复现采用 DClocking 的 `FPGA_Agent` 分支提交 `4b1c77a84d4e904642195ad7b66ef0aa493562f9`。[接口检查记录](reports/agent_interfaces.json)保留测试名称、跳过原因、环境版本和测试文件的 SHA-256。第 5.5.1 节的画布写权限对照来自此处的模拟画布试验。同节的独立协议请求、软件全集及离线模型试验按各自的验证条件分别统计。

| 设计环节 | 实现依据与核对内容 |
| --- | --- |
| 工具封装 | [工具定义](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/tool_definitions.py)、[参数与权限检查](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/tool_gateway.py)、[画布接口](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/canvas_bridge.py)共同处理按名称调用组合模块的请求。 |
| 实验技能 | [系统提示](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/prompts/system_prompt.txt)、[PDH 接线范例](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/module_registry.py#L743-L787)和[阅读指南](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/docs/implementations/agent-reading-guide.md)提供搭建规则。第 4.2.2 节说明如何把这些规则、光路图和可供程序读取的接线清单组织为实验技能。 |
| 外部模型接入 | [MCP 工具和资源](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/mcp_server.py)与[实时画布权限](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/mcp_live_service.py)分别说明可发现的工具和允许执行的操作。[实时服务测试](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/tests/test_mcp_live_server.py#L114-L174)通过本机 HTTP 调用模拟画布接口。 |
| 设计循环 | [引擎选择与上下文](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/runtime_agent_core.py)、[运行时](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/harness_runtime.py)与[宿主工具注册](https://github.com/hosinonisiki/DClocking/blob/4b1c77a84d4e904642195ad7b66ef0aa493562f9/FPGA_Agent/harness_host_tools.mjs)说明模型请求、回执和下一轮决策的关系。 |

组合模块、工具网关及 PDH 上下文检查 44 项通过，因代码生成入口停用跳过 1 项。MCP 协议和实时服务检查 33 项通过。DeepSeek Harness 运行时与 Qt 集成检查 19 项通过，模型端使用本地预设回复。这些检查不连接实验设备，也不评价模型自主设计的成功率。

如需复跑，在上述提交的独立源码目录中使用已安装其 `requirements.txt` 依赖的 Python 环境，分三次执行。图 4.1 和图 4.2 在论文仓库根目录运行 `python3 -B python_test/plot_results.py --only agent_reuse agent_gateway` 生成。

```sh
export QT_QPA_PLATFORM=offscreen DCLOCKING_TEST_HARNESS_RUNTIME=1
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export PYTHONPATH="$PWD:$PWD/FPGA_Agent:$PWD/python control"
python3 -B -m unittest -v tests.test_custom_composites tests.test_tool_gateway tests.test_pdh_agent_context
python3 -B -m unittest -v tests.test_mcp_server tests.test_mcp_live_service tests.test_mcp_live_host tests.test_mcp_live_server
python3 -B -m unittest -v tests.test_harness_runtime_integration tests.test_harness_qt_e2e
```

## 前端图件与读写验证

[图 3.1](figures/frontend_demod.png)展示 Qt 前端中的单路解调反馈。板卡输入 A 和片内正弦参考分别接入混频器的 A、B 两端。混频结果依次经过 FIR、PID 和线性缩放器后送至板卡输出 A。布尔常量“否”使 PID 的复位请求保持低电平。脚本使用真实的端口检查和路由编码，在模拟总线上核对 7 条数据连线和 1 条控制连线。可在离线前端加载[接线示例](reports/frontend_demod_wiring.json)，其中只保存节点位置和端口连接，不含设备参数。

[图 3.3](figures/frontend_pid.png)展示由图 3.1 右侧 PID 参数计算的幅频响应。出图时隐藏左侧导航栏，固定原生连线配色，放大端口小字，调整板卡 A 通道连线的折点以避开文字，并将响应曲线的纵轴单位下移以避开最高刻度。PDF、SVG 内嵌高清界面截图。

[图 3.4](figures/frontend_fir.png)展示图 3.1 中 FIR 节点的低通设计窗口。出图时采用 MHz 输入频率，放大字体并调整坐标标注间距。[设计记录](reports/frontend_fir_design.json)保留三组有效设计的有符号系数码和一组未通过归一化范围检查的设置。脚本将预览系数与驱动在模拟总线上写入的各参数字逐一比对。通带纹波与阻带抑制按 768 个等间隔频点计算，预览曲线另用对数频率网格绘制，均为离线结果。

[FIR 归一化边界对照](tests/test_fir_normalization.py)核对图 2.6 的支路选择与定标码，重放图 3.4 的设计参数，并用归档驱动直接加载自定义系数。第 5.3.1 节的边界仿真将模拟总线写出的参数字传给原 FIR 内核，关闭端口缓冲，各组复位一拍后输入 15 拍恒定信号，比较最后四拍的输出。该对照独立于基准仿真。运行 `python3 -B -m unittest -v python_test/tests/test_fir_normalization.py` 可复核。缺少 GHDL 时，直接加载的 RTL 对照会标记为跳过。

[图 3.2](figures/frontend_composite.png)是依据[离线画布记录](reports/frontend_reuse.json)绘制的示意图。`frontend_reuse.py` 在实际 Qt 工作台上定义解调反馈支路，记录两次调用、第三次调用的资源检查、调参及整图重载。模拟回调截取路由和参数请求，再将首次调参请求交给使用内存总线的 PID 驱动。记录中的连线按“源、目的”排列。两次创建与文件重载的实例分配顺序可能不同，核对时按各支路的参考信号、输出通道及参数逐项比较。此例未配置完整滤波器系数或实际执行器，未测量控制输出，也未计入既有软件测试总数。

在论文仓库根目录运行下列命令。`dc` 指向含提交 `f2116d4d99a91e940784ed300508ca394c7a79ab` 与 PySide6 环境的 DClocking 仓库。脚本将该版本导出至临时目录，执行时禁止访问串口。不同平台的系统字体和 Qt 版本可能影响像素排列。

```sh
dc=/path/to/DClocking
"$dc/.venv/bin/python" -B python_test/render_frontend.py "$dc" --output python_test/figures --wiring python_test/reports/frontend_demod_wiring.json --fir-report python_test/reports/frontend_fir_design.json
python3 -B python_test/plot_results.py --only frontend_figures
"$dc/.venv/bin/python" -B python_test/frontend_reuse.py "$dc" --output python_test/reports/frontend_reuse.json
python3 -B python_test/plot_results.py --only frontend_composite
```

第 5.2 节的片内参数更新与读回时序来自[参数存储器仿真](latest_revision/results/data/parameter_ram256_atomic.csv)，属于已有 RTL 基准集。该节的前端读写结果（含 PDH 手动捕获阈值的模拟回读对照）取自[软件全集日志](latest_revision/results/software_suite.log)中的四组测试。使用上述提交的干净工作目录，从 DClocking 根目录复跑这 64 项软件测试。测试使用内存总线与模拟回调，既不连接板卡，也不测量串口延迟。

```sh
cd "$dc"
QT_QPA_PLATFORM=offscreen PYTHONPATH="$dc/python control:$dc" \
  .venv/bin/python -B -m unittest -v tests.test_general_state_machine_ui \
  tests.test_pid_param_canvas tests.test_pdh_workspace_integration tests.test_scope_pdh_snapshot
```
