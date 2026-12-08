# 新版代码与论文一致性复核

固定 DClocking 提交 **f2116d4d99a91e940784ed300508ca394c7a79ab**，来源为 https://github.com/hosinonisiki/DClocking 。本目录保留公开源码快照、版本化参考、真实传输请求、仿真原始数据及软件测试日志。既有 273b291 数据和旧前端画布记录保持原样。

## 结果与统计单位

| 对象 | 结果 | 依据 |
| --- | --- | --- |
| 新版 RTL 基准 | 82/82；324352 端口、144384 内部寄存器比对零失配 | results/rtl_replay.json |
| 历史数据比较 | 71 场景逐字节一致，11 场景因流水变化重新建模 | 同上 csv_comparisons |
| 新版 A→B→A | 16320 端口比对零失配；返回窗口 0 LSB | results/reports/runtime_aba.json |
| 同激励静态支路对照 | 两个方向配置、PID 输入、PID 输出、监测口分别为 12/24/40/48 ns | results/reports/runtime_propagation.json |
| 软件全集 | 536 项：524 通过、11 跳过、1 失败、0 错误 | results/software_suite.json 及完整日志 |
| 真实 Harness/Qt 集成 | 全集中的 19 项通过；使用受控模型响应 | 同上 harness_real_runtime |
| 独立只读 MCP | 5 个工具，8 个请求预期结果一致 | results/mcp_stdio.json |

软件唯一失败是旧断言要求 mcp==2.2.0 直接位于 requirements.txt；实际主文件引用 requirements-mcp.txt，后者仍固定该版本。跳过项包括九个 Windows 管道后端测试、一个显式依赖安装测试和一个当前停用的生成工具测试。未改变上游测试以获得通过状态。

MCP 通过真实 stdio 子进程初始化并发起请求；不操作 Qt、不访问设备，也不调用付费模型。validate_connection 的 ok 是处理状态，compatible 才表示连接相容。初次观察器只读 ok 的结果另存 mcp_stdio_initial_evaluation.json，随后按字段语义修正观察器并重新执行八个请求。

真实 Harness 指实际 SDK 和独立运行时进程，模型端使用本地固定 HTTP 响应。因此 19 项是集成检查，8 组是协议请求，均不能用作独立 LLM 配置成功率、人机效率或板级实验样本。

## RTL 迁移与独立参考

第一次直接套用旧模型得到 71 通过、11 失配，其原始日志为 results/legacy_reference_migration.log。新版参数 RAM 缓存总线输入并分两级译码，路由增加一级数据寄存，因此旧时序参考不能直接沿用。

reference_models.py 用捕获事务和被选样本建立两个版本化参考，未改原模型或测试激励。replay_rtl.py 在临时目录复制原测试平台和数学参考，替换为固定新版 RTL，再注入这两个参考；另对五个 PDH 内部探针重命名。模型依新增寄存结构更新，未对 RTL 波形任意平移或修改验收样本。

results/data 保存所有新版 CSV/VCD，results/vectors 保存逐周期激励和参数，results/reports 保存逐场景结果和仿真日志。legacy_figures 保存被替换的旧图。新版路由、参数和 A→B→A 图从本目录读取，其余 71 个一致场景仍可使用原图。通用状态机及回读总线不在旧 82 场景内，相关接口与专用测试属于上游软件全集的覆盖范围。

## 复现

将 DCLOCKING_CHECKOUT 指向干净的固定版本工作区。数学依赖和 GHDL 沿用 python_test/setup.sh 的环境；MCP 检查使用安装了固定 MCP 依赖的 Python。

~~~sh
python3 python_test/latest_revision/replay_rtl.py --source "$DCLOCKING_CHECKOUT"
"$DCLOCKING_CHECKOUT/.venv/bin/python" python_test/latest_revision/probe_mcp.py --source "$DCLOCKING_CHECKOUT"
python3 python_test/latest_revision/audit.py
python3 python_test/plot_results.py --only router parameter_ram runtime_reconfiguration system_architecture agent_gateway
python3 tools/sync_thesis.py
python3 -m unittest discover -s python_test/tests -v
python3 tools/audit_thesis.py
npm --prefix tools run check:math
~~~

上游软件测试在固定版本根目录运行，显式启用真实 Harness 并排除回环代理：

~~~sh
NO_PROXY=127.0.0.1,localhost,::1 no_proxy=127.0.0.1,localhost,::1 \
DCLOCKING_TEST_HARNESS_RUNTIME=1 QT_QPA_PLATFORM=offscreen \
PATH="$THESIS_CHECKOUT/python_test/.tools/ghdl/bin:$PATH" \
.venv/bin/python -m unittest discover -s tests -v
~~~

sources 仅含公开工程文件，不保存 API Key、用户配置或系统钥匙串。source_manifest.json 记录源码哈希；python_test/reports/latest_revision.json 重新检查版本、数据及统计。该报告的 archive_integrity_passed 表示归档一致性，软件全集的一项失败仍明确保留。
