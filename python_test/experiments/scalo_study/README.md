# SCALO 数值精度、收敛与命令边界

使用 DClocking 固定提交 f2116d4 的 SCALO、累加器和公共包。原始 RTL 按源码清单校验 SHA256；研究测试台只提供激励与观测，不修改 DUT。功能仿真时钟为 4 ns，按第 n 拍的 4n+3 ns 提取 VCD 样本；原始整数命令及输入保存在同名 `.txt.gz`，VCD 按所需探针保留，采样表为 `.csv.gz`。

| 工况组 | 对照 | 主要量 |
| --- | --- | --- |
| 恒定步进 | 正、负 192 码/拍；提前触发 | 定点校正方向、窗口填满与实际释放时机 |
| 相位扰动 | 固定种子 ±32 码、单次半周突变 | 差分与窗输出的 RMS、端点关系和窗口污染长度 |
| 差分歧义 | +32767 及正、负半周 | 相同模相位输入和误差方向边界 |
| 命令与字长 | 校准中重触发、强制输入下两次累加 | 释放计数是否重启、16 位偏置回绕 |
| 数字本振耦合 | 归档累加器快速端减去数字参考相位；初始 ±2048 码/拍 | 重复校准后的真实斜率平台和快速端偏置比例 |

直接注入组的偏置不会改变激励，报告中的相加残差只是在单位比例假定下的推算；实际残余斜率来自两组耦合波形。耦合组按 8 倍快速相位配置，反馈滤波保持复位，既不包含 PID 闭环，也不模拟探测器或光路。预热几拍累加器中不随复位清零的增量管线，再同步复位；比较从第 48 拍开始，不把未知样本当成零。

[量化与事件报告](../../reports/scalo_study.json) 记录 12 组独立工况的判据和来源。复核器从整数输入重算 255 项窗、逐拍比对端口与内部寄存器，另检查实际数字本振斜率。

```sh
python3 python_test/scalo_study.py --check
python3 tools/chapter5_evidence.py --check
python3 python_test/plot_results.py --only scalo_accuracy_convergence
```

可使用 `--ghdl` 指定仿真器。在临时目录独立重跑并复核：

```sh
scalo_replay_dir=$(mktemp -d)
python3 python_test/scalo_study.py --output "$scalo_replay_dir"
python3 python_test/scalo_study.py --output "$scalo_replay_dir" --check
```

比较结果指标和提取的整数数据，而非带生成日期的 VCD 文件头哈希。12 组对照不并入基准集或既有九个历史边界场景，也不表示 FPGA 或光学系统的物理验收。
