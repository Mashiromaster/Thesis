# 基于 FPGA 的智能控制系统

本文研究如何在同一套 FPGA 硬件上构建不同的实时闭环控制通路，并以螺旋微腔激光稳频实验验证系统功能。实验者可在可视化前端组合模块，也可调用已经保存的支路和实验方案。[论文全文](毕业论文初稿/全文.md)包括中英文摘要、目录、主要符号对照表、六章正文、参考文献、附录和致谢。

| 章节 | 作用 | 文件 |
|---|---|---|
| 第一章 绪论 | 统一接口的硬件模块、前端组合与封装复用、智能体辅助设计及两类光学应用 | [第一章](毕业论文初稿/第一章_绪论.md) |
| 第二章 面向通用控制的运行时可重构 FPGA 架构 | 模块划分、统一接口、数据与控制互联及可复用运算模块的定点实现 | [第二章](毕业论文初稿/第二章_硬件架构与数字控制实现.md) |
| 第三章 通用控制系统的可视化设计 | 自由组合硬件模块、封装并复用解调反馈支路、在线调参和观测波形 | [第三章](毕业论文初稿/第三章_上位机软件设计.md) |
| 第四章 面向复杂控制系统的智能体辅助设计方法 | 从自然语言目标生成控制线路，按需调用通用工具或整套实验技能，比较启用实验技能前后的指令执行结果和六个模型搭建 PDH 实验光路的表现 | [第四章](毕业论文初稿/第四章_Agent辅助设计系统.md) |
| 第五章 智能控制系统的功能验证与光学实验 | 考察螺旋微腔稳频效果，比较五套配置中的资源复用，评价智能体辅助设计 | [第五章](毕业论文初稿/第五章_实验设计与验证.md) |
| 第六章 总结与展望 | 结合微腔稳频实验和五套配置的离线比较归纳通用系统的适用条件，并讨论微腔光梳和多自由度控制 | [第六章](毕业论文初稿/第六章_总结与展望.md) |

[附录 A](毕业论文初稿/附录A_PDH反射光场与同步解调.md) 推导 PDH 反射光场与同步解调公式。[附录 B](毕业论文初稿/附录B_板级与光学性能测量方案.md) 给出板级与光学性能的测量方案。

[摘要](毕业论文初稿/摘要.md) · [目录](毕业论文初稿/目录.md) · [参考文献](毕业论文初稿/参考文献.md) · [全文](毕业论文初稿/全文.md) · [论文结构与实验复现说明](毕业论文初稿/初稿说明.md)。选题阶段的 [原始提纲](蒋政毕业设计提纲.md) 保留作历史参考。

## 论文方法与验证依据

[PDH 实验技能](python_test/experiments/pdh-design/SKILL.md)附有光路图、端口清单和分步调频示例。[第四章三组实验计数](python_test/experiments/agent_instruction_counts.json)分别记录 Qwen（27B）组未启用和启用实验技能时对六条指令的执行结果，以及六组模型搭建 PDH 实验光路的结果。第四章按汇总标记分组，第五章的 [Qwen3.8-27B 本地量化版本](python_test/experiments/qwen38_27b/README.md)有独立的运行清单。第 5.5 节进一步检验操作权限、逐步搭建和关键输入的选择。

[复现资料索引](python_test/README.md#论文方法与复现资料索引)汇集各章使用的硬件配置、参考模型、软件测试与原始数据。两项光学实验的[数据摘要](python_test/lab_observations.json)和[实测图](毕业论文初稿/实验图/)与硬件仿真分开保存。进一步的独立测量方法见[附录 B](毕业论文初稿/附录B_板级与光学性能测量方案.md)。

## 模块仿真与论文插图

[`python_test/`](python_test/README.md) 保存原始 RTL 快照、Python 定点模型、VHDL 测试平台、逐周期激励、CSV 数据、VCD 波形和[26 张生成插图](python_test/figures/README.md)，其中 24 张用于正文、2 张用于暂存稿。正文另含稳频实验的两张实测图。另有 [12 组核对图件](python_test/figures/verification_catalog.json)供复核。82 个基准场景覆盖 13 类核心模块、8 档参数存储器及信号发生链路，结果见 [RTL 复跑结果](python_test/latest_revision/results/rtl_replay.json)。

[带积分的运行时重配](python_test/experiments/runtime_pi/README.md) 单列三组同版 RTL 对照：恒 FIR、切换并保留积分、切换且显式复位。用 `python3 python_test/runtime_pi.py --check` 从归档波形复核数据与报告；这组三个工况不并入 82 个基准场景。

[IIR 系数与定点误差](python_test/experiments/iir_fixed_point/README.md) 提供离线系数生成、量化筛查和四组固定 RTL 对照。[第五章证据索引](python_test/reports/chapter5_evidence.json) 将十四组验证对象对应到判据、归档文件和结论边界，可用 `python3 tools/chapter5_evidence.py --check` 复核。

数字本振校准仿真和双光梳拍频锁定实验已移至[双光梳实验暂存稿](毕业论文初稿/双光梳实验_暂存.md)。证据索引保留正文的 12 条记录和暂存的 A2、L2 两条记录。[SCALO 精度与边界](python_test/experiments/scalo_study/README.md) 单列 12 组直接相位和数字本振耦合对照，区分估计窗、反馈释放与残差收敛。

[PDH 理论调研和数学闭环](python_test/experiments/pdh_closed_loop/README.md) 包含光腔复包络、分离的功率／误差支路、执行器，以及原版采样门控的独立 RTL 回放。仿真结果不作为物理光路实测。

[前端配置与模拟回读](毕业论文初稿/第三章_上位机软件设计.md)通过[双路复用示例](python_test/figures/frontend_composite.png)说明复合模块的端口与参数映射，用三张 Qt 离线界面图展示接线、PID 调参与 [FIR 滤波器设计](python_test/figures/frontend_fir.png)。[离线复现记录](python_test/reports/frontend_reuse.json)列出两条支路重载前后的实例、路由与模拟总线访问。第 5.2 节通过[参数存储器波形](python_test/latest_revision/results/data/parameter_ram256_atomic.csv)核对片内提交和读回时序，并依据[软件测试日志](python_test/latest_revision/results/software_suite.log)分析其中 64 项前端测试，已计入软件全集。实机通信时延和光学性能另行评价。

[两套参考配置的离线对照](python_test/reports/optical_routes.json)比较逐个放置基础模块与调用同一“混频滤波”支路的结果。四套离线画布各产生 15 条与参考一致的选源请求。[局部接线试验](python_test/reports/optical_completion.json)从每套参考配置中留出两个输入，分别调换候选信号源与待接输入的列举顺序，单独评价本地模型的选择。

[双路扩展离线复现](python_test/reports/agent_reuse.json)通过预设工具调用在 Native 运行时和 Qt 画布上增加第二路解调反馈，核对已有连接、新支路的独立调参和人工补接输出。此例单独记录，未调用语言模型。

[Agent 离线配置评价](python_test/experiments/agent_offline_v1/README.md) 固定 12 项任务，以真实 Qt 画布和网关回执评分，分别归档参考执行、反例和两种本地模型适配器的试次；不计为生产运行时或板级结果。

```sh
python3 python_test/run.py --no-plots
python3 python_test/runtime_aba.py
python3 python_test/audit_pdh.py
python3 python_test/plot_results.py
python3 -m unittest discover -s python_test/tests -v
python3 tools/sync_thesis.py --check
```

环境准备、单场景复现和原始数据格式见[仿真工程说明](python_test/README.md)。修改分章或附录后运行 `python3 tools/sync_thesis.py` 同步目录和全文。

## 写作与验证状态

第五章报告 FPGA 片内重配、PDH 捕获与反馈接管、微腔稳频实验、前端参数读写和智能体辅助设计的验证结果。器件实现、板级时延、光学闭环及人机任务对照按各自的测量条件评价，不由 RTL 或软件回归替代。第 4.2.3 节的 ReAct 循环作用于前端配置。第 4.2.4 节介绍 Loop Engineer 的[正弦波发生器开发试验](python_test/experiments/loop_sine/README.md)。第 4.3 节报告智能体排除两处 Vivado 调用故障但未检出相位错误的结果，第 5.5.2 节给出作者用 GHDL 逐拍校验、手动修正电路及封装复用的过程。

中英文摘要各列 5 个关键词，目录从第一章起列。图、表和独立公式按章分别编号，如图 1.1、表 2.1 和式（1.3）。附录按字母分别编号，如式（A-1）和式（B-1）。独立公式在结束的 `$$` 前单列 `\qquad\text{(1.3)}`，多行推导共用一个编号。GitHub 预览将编号放在公式右侧。避免使用 `\tag`，它在 GitHub 的浏览器预览中可能使公式逐字符竖排。增删公式后需核对同章后续编号和正文引用。

导出 Word 稿时运行 `python3 tools/export_docx.py 论文.docx`。导出器生成三级目录、分页、奇偶页眉、可编辑公式及右端编号，支持在本地载入学校模板和封面信息。具体步骤和范文的章节安排见[写作与排版规范](毕业论文初稿/写作与排版规范.md)。

历史版本围绕“运行时重配如何支持不同光学控制流程”修订，修改建议对应关系见[修订与证据索引](python_test/paper_audit/README.md)。82 场景在临时目录复跑通过，归档 CSV 逐字节一致；A→B→A 补充实验另完成 16,320 次端口比对。PDH 实际接线和自动流程波形已按归档配置与原始时标修正。

复跑并比较归档数据，以及检查结构和公式：

```sh
python3 python_test/replay_validation.py
python3 tools/audit_thesis.py
npm ci --prefix tools --ignore-scripts
npm --prefix tools run check:math
```

本地公式检查同时筛查已知的 GitHub 预览不兼容写法。对于已推送的提交，可运行 `python3 -B tools/check_github_math.py --ref HEAD`，利用 GitHub CLI 逐项比较 GitHub 预览中的公式和源 Markdown；检查只读取已发布版本。

## 参考文献

参考文献包含 60 篇英文期刊论文及 1 篇 ReAct 原始会议论文，正文采用按首次出现顺序编号的方括号上标，并按北京大学硕士论文规范著录。核验记录和学校格式来源见[文献调研说明](literature/README.md)，另附[Word 参考文献排版版](毕业论文初稿/参考文献_北大硕士格式.docx)和[BibTeX](literature/references.bib)。

历史补充包含九个数值与状态边界场景、两组始终选中目标支路的 RTL 对照及五项源码合约检查。入口和适用范围见 [补充验证](python_test/README.md#状态与数值边界复核)。
