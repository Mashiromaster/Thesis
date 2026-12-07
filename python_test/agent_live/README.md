# 真实 Qt 画布的 MCP 执行记录

本组运行实际创建 Qt 节点、调用原工程工具执行器并读取实际图对象。桌面操作使用 `mcp__cua_repl`；工具调用通过新增的记录面板进入既有 `ToolExecutor`，并不是原工程自带的 MCP 服务器。

固定任务为“空画布建链”和“既有链路插入 FIR”。验收范围为拓扑、节点缓存参数及自动布局；模块使用默认参数。前者不包含 10 MHz 参数配置，后者不包含低通系数设计。任务定义在运行前保存在 [tasks.json](tasks.json)，与完整人机成对协议中的任务分别列名。

## 本轮结果

| 版本与执行主体 | 任务 | 通过数/尝试数 | 工具调用 |
| --- | --- | --- | --- |
| 原版门面，Codex 经桌面 MCP | 空画布建链 | 0/1 | 9 次，布局调用失败 |
| 修正后门面，Codex 经桌面 MCP | 空画布建链、插入 FIR 各一次 | 2/2 | 分别 9 次、7 次，均无工具错误 |
| 修正后门面，精确工具回放 | 每项任务回放两次 | 4/4 | 复用相同工具计划，最终拓扑与参数一致 |
| 原应用 `deepseek-chat` | 空画布任务一次 | 0/1 | 模型接口返回 HTTP 401，工具调用 0 次 |

上述失败均保留。两个 Codex 工具计划由本聊天中的模型给出，模型在计时开始前已完成规划；0.710 s 和 0.716 s 是准备按钮之后的 MCP 提交、工具执行及图结构验收区间。回放耗时单独保存。它们不提供自然语言端到端耗时、人机节时比例或模型独立采样成功率。

本轮没有人工手动 GUI 样本，也没有 FPGA 实机样本。提交确认、寄存器回读、实际输出字段均为 `null`，不能解释为通过。原应用鉴权失败保留为执行失败，不用于判断已获得模型响应时的推理质量。`config.json` 与请求头中的密钥不归档。

## 原始文件与审计

- [全部运行文件](../experiments/agent_live_20261208/)：每次运行保存 `initial.json`、`final.json`、`tools.jsonl`、`result.json` 和 `canvas.png`。原应用失败还保存 `llm_requests.json`。各会话的 `manifest.json` 保存实际工程文件哈希、软件包和模型参数。
- [独立重算报告](../reports/agent_live.json)：从实际图对象快照与工具返回联合验收，保留所有版本、执行主体和失败。首条原始记录的早期判据只检查布局调用与几何关系；本报告依据布局实际返回值将其重新判为失败，原始记录保持不变。
- [Qt 布局回归](../reports/agent_layout_regression.json)：真实 Qt 对象上的空图、链路、断开分量和反馈环四类结构，检查布局成功、节点不重叠及连线不变。
- [布局修正补丁](canvas_bridge_auto_layout.patch) 与 [原版](sources/canvas_bridge.original.py)、[修正版](sources/canvas_bridge.fixed.py)：原接口把 `NodeItem/EdgeItem` 传给接收名称与名称对的算法，并将分层结果误认为坐标映射。修正后复用原界面的分层及定位函数。

修正补丁已应用于本机工程的 `FPGA_Agent/canvas_bridge.py`。本组源版本为 `273b291c2c6ca2fb14f41b2c5c47f4dc7e29417c` 加该补丁；原有源码路径检查仍使用自己的归档版本。

重算与回归：

```sh
python3 python_test/agent_live/audit.py
python3 python_test/agent_live/test_qt_layout.py --source /path/to/DClocking
```

独立环境可安装 `python3 -m pip install -r python_test/agent_live/requirements.txt`；实际运行版本以各会话的 `manifest.json` 为准。仅重算归档验收结果所需的依赖为 Python 标准库。

再次进行真实 MCP 任务时使用新的输出目录，避免覆盖原始运行：

```sh
python3 python_test/agent_live/gui.py --source /path/to/DClocking --output /path/to/new-run --task build_chain_canvas
python3 python_test/agent_live/gui.py --source /path/to/DClocking --output /path/to/another-new-run --task insert_filter_canvas
```

原应用模型通过“运行原应用 Agent”按钮启动；读取本机配置中的实际服务与密钥。MCP 控制使用“准备任务→工具调用 JSON→执行工具并验收”，回放通过单独按钮运行。人工成对样本按 [成对协议](../experiments/agent_gui_protocol.json) 另行记录。

## 实际画布导出

以下图片由运行中的 Qt 场景直接渲染，保留真实节点、端口和连线。桌面 MCP 另外检查了运行窗口；场景导出用于查看超出当前视口的完整链路。

![修正后空画布建链](../experiments/agent_live_20261208/fixed/01_build_chain_canvas_codex_mcp/canvas.png)

![修正后插入 FIR](../experiments/agent_live_20261208/fixed_filter/01_insert_filter_canvas_codex_mcp/canvas.png)
