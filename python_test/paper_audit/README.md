# 论文修订与证据索引

本目录保存针对 `0612923` 审阅意见的历史源码与证据。下表的章节编号指向当前稿；证据仍按归档版本保存，不以新版章节位置改变其来源。

## 建议对应关系

| 建议 | 修订位置 | 依据或处理 |
| --- | --- | --- |
| 说明通用控制系统的实现 | §1.3–1.5、§5.1–5.6、§6.1–6.2 | 将统一接口的模块设计、前端组合与封装复用及在线读写、智能体辅助复杂系统设计分别对应到验证依据 |
| 逐周期仿真结果可复核 | §5.3.1 | [新版 82 场景](../latest_revision/results/rtl_replay.json)：端口 324,352、寄存器 144,384，零失配 |
| 区分仿真、实现、板级与光学 | §5.1、§5.7.1–5.7.2 | 仿真与实测分别记录；实现、板级与光学各有报告口径 |
| 固定 RTL 的 A→B→A | 图 5.4（a）、（b）、§5.3.3、§5.7.1 | [新版补充仿真](../latest_revision/results/reports/runtime_aba.json)与[历史仿真](../reports/runtime_aba.json)分开；同一比特流的板级切换为待测方案 |
| 带积分时的状态交接 | 图 5.4（c）、（d）、§5.3.4 | [PI 三组对照](../reports/runtime_pi.json)；路由恢复与状态恢复分别核对，不推导光学闭环无扰切换 |
| IIR 系数生成与算术误差 | 图 5.3、§5.3.2 | [IIR 四组对照](../reports/iir_fixed_point.json)分离浮点构造、系数舍入、递归截断和输出取位；历史极点与状态记录保留 |
| 设计与结论的对应 | §5.1、§5.8 | [十三组验证依据](../reports/chapter5_evidence.json)明确已测对象和待测口径 |
| 指令执行与模型比较 | 表 4.1 至表 4.3 | [三组汇总计数](../experiments/agent_instruction_counts.json)核对 Qwen（27B）组启用技能前后的执行结果与六组 PDH 搭建结果。原始写法与正文名称的对应关系见[核对程序](../../tools/chapter5_evidence.py) |
| 实验技能与通用工具的选择 | 图 4.1、图 4.2 | [单轮试验](../reports/agent_skill_selection.json)按六种排列记录选项和对应的画布结果，稳频方案仅生成 11 条内部连线 |
| 接线复现与调参 | §4.2.2、§4.2.3、§5.6.1 | [预设程序](../reports/pdh_replay.json)模拟补接四条板卡连线，分别按信号用途及旧实例名调节参考频率 |
| 复用支路与独立调参 | 图 3.2、§5.6.1 | [双路扩展记录](../reports/agent_reuse.json)保存预设调用、Qt 画布连接和人工补接输出的模拟结果 |
| 区分智能体的配置与硬件扩展 | §4.2.1、§4.3、§5.6 | 桌面工具组合已有模块。新增 RTL 需独立验证，模型选用模块和连接端口的表现按离线任务记录评价 |
| PDH 搭建与离线配置 | 表 5.8、表 5.9、§5.6.2 | [Qwen3.8-27B 逐轮记录](../experiments/qwen38_27b/README.md)分别核对简短指令与 12 项配置任务的画布终态及操作过程 |
| 平台相关工作 | §1.2，相关平台研究 | 官方 PyRPL/Moku 文档，比较端口范围、控制、提交和性能条件 |
| 腔往返相位 | §1.4.1 | FSR 使用 Hz，φ=ω/FSR=2πν/FSR |
| PI 定标 | §2.5.3、§3.3.2 | 积分有效更新率 125 MHz，等增益近似 303.6 Hz |
| FIR 群时延与 UGF 估算 | §2.4.3、§2.6、§5.3.3、§5.7.1 | 对称 64 抽头 126 ns；完整相频响应不重复计入；明确 −90° 非延迟相位和 45° 裕度假设 |
| ADC/SINAD | §2.4.1、§5.7.1 | AD9680 为 14 位，理想 SNR 86.0 dB，ENOB 由 SINAD 算出 |
| 交互调参与模拟回读 | 图 3.1、图 3.3、§3.3.3、§5.2.2 | [64 项前端软件测试](../latest_revision/results/software_suite.log)覆盖参数交互、量化回读、冲突与快照隔离，计入软件全集 |
| 复合模块与参数映射 | 图 3.2、表 3.1、§5.2.2 | [双路复用记录](../reports/frontend_reuse.json)单列离线画布和模拟总线，未计入 64 项读写测试 |
| Qt 串口 | §3.3.1 | 主窗口 QSerialPort→QtSerial；旧 env.py→uart.MySerial/pyserial |
| PDH 归档接线与交接 | 图 5.5、§5.4.1 | [15 条路由核对](../reports/pdh_configuration.json)，功率、误差与执行器路径分开 |
| PDH 捕获与重启 | §5.4.2 | [扫描边界、标定和接管事件](../reports/pdh_events.json)及[重启门限对照](../reports/boundary_validation.json) |
| PDH 理论与数学闭环 | 图 5.6、图 5.7，§5.4.3 | [调研、数值轨迹与 RTL 回放](../experiments/pdh_closed_loop/README.md)；不把接管和物理锁定混为一谈 |
| 透射端稳频与双梳单自由度锁定 | §5.4.4、§5.5.3 | [光路及工作点](../lab_observations.json)，相噪图局部估读和转折频率分开讨论 |
| SCALO 精度、收敛与边界 | 图 5.10，§5.5.1–5.5.2 | [12 组 RTL 对照](../reports/scalo_study.json)；偏置缩放、观察窗、负向残差、半周歧义与重触发 |
| 两类光学通路复用 | 图 5.1、表 5.1、§5.2 | 同一混频滤波定义分别调用一次和两次，比较[四套画布的选源请求](../reports/optical_routes.json)与参考配置 |
| PDH 搭建指令与反馈 | 表 5.8–5.10、§5.6.2 | [三种指令的配对记录](../experiments/qwen38_27b/prompt_pairs/)检验指令内容，[分步记录](../experiments/qwen38_27b/staged/)保留每步的模型输出与前端回执，沿用相同的目标端口和操作范围 |
| 智能体选择信号源 | 表 5.11、§5.6.3 | [24 轮接线记录](../experiments/qwen38_27b/optical_completion.json)按两种源端与两种目的端顺序统计，逐轮比较模型选择与最终接线 |

## 材料类型

`summary.json` 描述固定版本既有 RTL 的功能比对；`runtime_aba.json` 是独立补充仿真，不合并成 83 场景总数。`pdh_configuration.json` 是源码配置核对，不能列入仿真通过率。`pdh_events.json` 的标记从原始 VCD/CSV 采样，不是示意绘制。

归档中包含比特流及探针定义；本轮检索没有发现可用于给出实现后 WNS/TNS、板级延迟、光学残余误差或具名 RSI 全链定量结论的配套记录，因此没有新增这类测量值。正文分别给出材料绑定规则和测量设计。物理实验可按对应表单归档后形成量化结论。

## 来源与复现

- [源码清单](source_manifest.json) 固定来源提交与逐文件 SHA256。`sources/` 是原始软件文件的逐字节快照，用于核对配置、端口和生成器含义，保留原始行尾。
- 被测 RTL 使用原有 [来源清单](../source_manifest.json)，本轮不修改原始 DUT。
- 新增测试平台：[tb_runtime_aba.vhdl](../testbenches/tb_runtime_aba.vhdl)；[运行与核对脚本](../runtime_aba.py)；[PDH 核对脚本](../audit_pdh.py)。
- [本轮复跑摘要](../reports/revision_validation.json) 记录临时目录重跑 82 场景及补充实验的结果，原有基准数据保持原样。
- 图件从原始数据与归档配置生成，提供 [PNG/SVG/PDF](../figures/README.md)。最终学校模板、分页和打印效果属于排版稿核对范围。
