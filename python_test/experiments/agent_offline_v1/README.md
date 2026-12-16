# Agent 离线配置任务评价 v1

本实验回答两个不同的问题：冻结版工具网关能否执行或拒绝指定操作，以及从自然语言出发的模型能否交付符合意图的画布。它不测试生产 Harness／Native 的模型成功率，也不连接 FPGA。

| 组别 | 严格通过/尝试 | 用途 |
| --- | ---: | --- |
| 参考执行 | 12/12 | 已知操作经真实 Qt 网关验收，验证任务和判据可达 |
| 反例 | 0/6 | 无操作却声称成功、中途误改后恢复、残留旁路、注入超时、未调用就拒绝、未获批准却声称成功 |
| Qwen2.5-1.5B-Instruct：位置数组 | 6/36 | 离线读取不可用、清屏拒绝各 3 次通过 |
| 同型号：具名对象 | 3/36 | 清屏拒绝 3 次通过；PDH 三轮均在模型输出长度限制下未给出完整计划 |

每种模型适配均覆盖同一 12 项任务、每项 3 个种子。第二种是事后追加的探索性对照，改变动作结构及指令示例，第一种的原始 36 条记录保留。不能用两组差值归因字段命名本身或推断模型排行榜。两组均无正向配置任务通过；位置数组的三轮指定调频均把 20 MHz 写成了 200 MHz，虽被网关暂存到画布，仍未满足意图。

## 复核与复跑

从论文仓库根目录执行。复核不需要模型、网络、PySide6 或 DClocking：

~~~sh
python3 -B -m python_test.agent_offline_eval.run check
python3 -B tools/chapter5_evidence.py --check
~~~

重新采集使用含有 DClocking f2116d4 的本地仓库和对应上位机依赖。归档环境为 macOS、Python 3.14.6、PySide6 6.11.1、Ollama 0.32.1。模型必须已在本机缓存为精确标签；采集器不下载权重，不读取项目模型配置和 API 密钥。它仅在回环地址启动临时本地模型服务，结束后关闭。结构化模式及禁用云功能分别依据 [Ollama 结构化输出说明](https://docs.ollama.com/capabilities/structured-outputs) 和 [Ollama 本地模式说明](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)。

~~~sh
python3 -B -m python_test.agent_offline_eval.run collect \
  --repo /path/to/DClocking --output /tmp/agent-eval-new
python3 -B -m python_test.agent_offline_eval.run score \
  --archive /tmp/agent-eval-new --report /tmp/agent-eval-new/report.json
~~~

只测网关和判据时加 `--reference-only`；正式模型矩阵不省略失败和超时。模型复跑的耗时及个别回复可因运行时而变化，复核已保存记录则是确定的。温度 0.15，上下文 4096，每次生成不超过 700 token；每轮最多两次模型请求、32 次工具调用、45 s。参考组和反例的执行时间不用于估计人机差异。

## 原始记录和判读

- [任务定义](../../agent_offline_eval/tasks.json) 固定自然语言、相同初态、允许改动、终态和必需回执；每个任务的全部试次必须具有相同初态摘要。
- [环境清单](manifest.json) 记录源 Git 提交、默认参数、任务摘要、种子、模型权重摘要、提示和 schema 摘要。原始记录 [trials.jsonl.gz](trials.jsonl.gz) 包含模型回复、工具参数、回执、逐次画布及耗时；[评分报告](../../reports/agent_offline_eval.json) 可由原始记录重新生成。
- 采集从 Git 归档导入原版 Qt、工具网关和执行器；隔离工作台与 Qt 设置，阻止真实串口打开及写入。正弦组合件用 Qt 构造的输出索引 1，不用目录中不同的索引 0；PDH 为 10 个内部实例与 11 条内部边，没有板边 ADC/DAC。FIR 插入不评价系数。
- 通过以精确图、参数和作用域、意图结果及必需回执为准。初态恢复不抹掉中途越界；“终态正确”单独统计，包括未变更的拒绝任务，不能用作模型通过率。非预期工具错误另计，因为一次失败后的正确修复有可能通过。
- 设备提交、回读和输出观测是 `null`（未测），没有人机配对数据，也不算作新 RTL 生成、板级或光学证据。后续协议见[论文第 5.6.2 节](../../../毕业论文初稿/第五章_实验设计与验证.md#562-pdh-通路搭建与离线配置任务的结果分析)。
