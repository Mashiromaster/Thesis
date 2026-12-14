# IIR 系数生成与定点误差分解

使用 DClocking 固定归档的 IIR RTL 和同一 22 字布局。离线方法直接从四阶 Butterworth 原型的共轭极点构造四阶前瞻支路，与旧生成器及量化系数对照。候选须满足：浮点复响应最大差 ≤ 2e-6；每支路严格通过整数 Jury 判据、前馈不全零且总直流增益为正；指定频点网格上 0–截止频率的系数级增益差 ≤ 0.10 dB。此门槛只用于离线筛查，不代表板级验收，更不包含小信号算术误差。

四组使用同一固定 RTL，无 IO 缓冲：10 MHz 两种方法参数字一致；50 kHz 对照归档字与离线新字，以及新字下 8,192 码和 128 码两种输入幅度。文件包括实际整数激励（`.txt.gz`）、保留所需探针的原始 VCD（`.vcd.gz`）、相同采样时标的整数读数（`.csv.gz`）和工具链（`toolchain.json`）。[报告](../../reports/iir_fixed_point.json) 记录四段误差、截断驱动、样本统计、哈希和适用范围。

从仓库根目录运行：

```sh
python3 python_test/iir_design.py --cutoff-hz 50000
python3 python_test/iir_experiment.py --check
python3 tools/chapter5_evidence.py --check
python3 python_test/plot_results.py --only iir_fixed_point_study
```

生成器只输出离线候选，不访问设备；不通过时不提供写入字。用 `--method archived` 可按旧生成方法诊断同一个截止频率。复核命令读取原始 VCD，重算位级比较、数学模型和报告；绘图不启动 GHDL。要独立重跑 RTL：

```sh
iir_compare_dir=$(mktemp -d)
python3 python_test/iir_experiment.py --output "$iir_compare_dir"
python3 python_test/iir_experiment.py --output "$iir_compare_dir" --check
```

可用 `--ghdl` 指定 GHDL。对归档 JSON 逐值复核时，使用 `toolchain.json` 记录的 NumPy 和 SciPy 版本；多项式求根、舍入边界及浮点末位不要求在不同工具版本间按字节相同。独立重跑的 VCD 文件头包含日期，比较提取的整数样本和结果指标，不要求包含日期的原始文件哈希相同。
