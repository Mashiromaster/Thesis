# 基于 FPGA的智能微纳光学控制系统

毕业论文 Markdown 初稿位于 [`毕业论文初稿/`](毕业论文初稿/)。正文已按“绪论—硬件架构—上位机—Agent—实验—总结”重组为六章；`全文.md` 是摘要、目录、六章正文和参考文献的合并版。

| 章节 | 作用 | 文件 |
|---|---|---|
| 第一章 绪论 | 研究需求、相关现状、PDH 与双光梳物理原理、研究目标 | [第一章](毕业论文初稿/第一章_绪论.md) |
| 第二章 硬件架构与数字控制实现 | 控制理论、平台分层、板级接口、动态路由、DSP 模块与性能预算 | [第二章](毕业论文初稿/第二章_硬件架构与数字控制实现.md) |
| 第三章 上位机软件设计 | 通信封装、参数映射、校准流程和可视化节点编辑 | [第三章](毕业论文初稿/第三章_上位机软件设计.md) |
| 第四章 大语言模型智能体辅助设计系统 | 双引擎运行时、工具网关、只读 MCP、复合模块及 Vivado/ReAct 扩展设计 | [第四章](毕业论文初稿/第四章_Agent辅助设计系统.md) |
| 第五章 实验设计与验证 | RTL 与运行时切换结果、PDH/双梳控制交接及分层测量 | [第五章](毕业论文初稿/第五章_实验设计与验证.md) |
| 第六章 总结与展望 | 研究结果、贡献依据、适用范围和扩展方向 | [第六章](毕业论文初稿/第六章_总结与展望.md) |

配套文件：[摘要](毕业论文初稿/摘要.md) · [目录](毕业论文初稿/目录.md) · [参考文献](毕业论文初稿/参考文献.md) · [全文](毕业论文初稿/全文.md) · [论文结构与实验复现说明](毕业论文初稿/初稿说明.md)。选题阶段的 [原始提纲](蒋政毕业设计提纲.md) 保留作历史参考。

## 新版代码与论文同步

当前正文以 DClocking **f2116d4** 为实现依据，新增通用状态机、独立状态回读、Qt 集成工作台、Harness/Native 运行时和统一工具网关，并区分只读 MCP 与桌面修改工具。

新版重跑 82 场景全部通过，端口与内部寄存器比对零失配；A→B→A 的配置、PID 输入、PID 输出和监测口传播为 **12/24/40/48 ns**。71 个场景与旧 CSV 一致，11 个因流水变化采用新参考，原数据保留。软件全集为 524 通过、11 跳过、1 失败；实际运行时集成 19 项通过，MCP 八组请求符合预期。统计单位和失败原因见[新版复核说明](python_test/latest_revision/README.md)及[归档检查](python_test/reports/latest_revision.json)。

## 模块仿真与论文插图

[`python_test/`](python_test/README.md) 保存原始 RTL 快照、Python 定点模型、VHDL 测试平台、逐周期激励、CSV 数据、VCD 波形和 23 组 PNG/SVG/PDF 图件。82 个场景覆盖 13 类核心模块、8 档参数存储器及实际级联的正弦/锯齿波发生链路；图形已插入第一至五章和全文。运行结果见 [`summary.json`](python_test/reports/summary.json)。

```sh
python3 python_test/run.py --no-plots
python3 python_test/runtime_aba.py
python3 python_test/audit_pdh.py
python3 python_test/plot_results.py
python3 -m unittest discover -s python_test/tests -v
python3 tools/sync_thesis.py --check
```

环境准备、单场景复现和原始数据格式见[仿真工程说明](python_test/README.md)。修改分章后运行 `python3 tools/sync_thesis.py` 同步目录和全文。

## 写作与验证状态

论文以可配置的 FPGA 控制平台为研究主体，PDH 与双光梳是两类应用案例。第四章分别说明辅助画布配置、接口框架生成和 Vivado/ReAct 模块扩展的验收流程；第五章报告固定 RTL 的功能与切换结果，单列实现、板级与光学性能的测量口径。实验复现所用的器件配置、工具约束、波形与日志记录格式见论文结构与实验复现说明。

公式采用 Markdown 内的 LaTeX 语法。如需转换为 Word，可在安装 Pandoc 的环境中运行 `pandoc 毕业论文初稿/全文.md --resource-path=毕业论文初稿 -o 论文.docx`，再按学校模板排版。

历史版本围绕“运行时重配如何支持不同光学控制流程”修订，修改建议对应关系见[修订与证据索引](python_test/paper_audit/README.md)。82 场景在临时目录复跑通过，归档 CSV 逐字节一致；A→B→A 补充实验另完成 16,320 次端口比对。PDH 实际接线和自动流程波形已按归档配置与原始时标修正。

复跑并比较归档数据，以及检查结构和公式：

```sh
python3 python_test/replay_validation.py
python3 tools/audit_thesis.py
npm ci --prefix tools --ignore-scripts
npm --prefix tools run check:math
```

## 参考文献

参考文献包含 60 篇英文期刊论文及 1 篇 ReAct 原始会议论文，正文采用按首次出现顺序编号的方括号上标，并按北京大学硕士论文规范著录。核验记录和学校格式来源见[文献调研说明](literature/README.md)，另附[Word 参考文献排版版](毕业论文初稿/参考文献_北大硕士格式.docx)和[BibTeX](literature/references.bib)。

历史补充包含九个数值与状态边界场景、两组始终选中目标支路的 RTL 对照及五项源码合约检查。入口和适用范围见 [补充验证](python_test/README.md#状态与数值边界复核)。
