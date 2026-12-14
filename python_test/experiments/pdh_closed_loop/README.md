# PDH 数学对象闭环与 RTL 交接回放

[PDH 理论与实验调研](PDH_理论与实验调研.md) · [数值、判据与源码哈希](../../reports/pdh_closed_loop.json)

本试验让控制量改变激光相对腔模的频率，再从更新后的光场生成下一批相位敏感误差和反射功率。功率决定扫描保持和反馈复位，误差输入 PI，扫描保持偏置和 PI 校正一起驱动执行器。闭环并非重放预先计算的误差轨迹。

| 对象 | 可替换参数与边界 |
| --- | --- |
| Fabry–Pérot 腔 | FSR 1.5 GHz、FWHM 200 kHz、入射 1 mW；理论对称无损单模 |
| 调制与解调 | 5 MHz、0.25 rad；独立显式射频拍频验证相敏输出的符号和归一化；动态仿真用包络 |
| FPGA 接口等效 | 功率和误差分路、−6,800／1,000 码手动门限、3,749／14,999 写入计数门限、P/I 字 32,768／310,000；不等同于当前设备配置 |
| 执行器 | 线性和中点以模型为准：50 μV/码、1 MHz/V、一阶极点 6 kHz、纯延迟 3.2 μs；未进行板级辨识 |
| 仿真 | 0.4 μs 宏步，另用 0.2 μs 检查标称结果；两个基带一阶低通替代具体 FIR，不按宏步采样 5 MHz 射频 |

六组分别对照标称、断开 PI、解调反相、纯延迟增大、等效 RAM 直流偏置和输出行程不足。真实锁定要求使能且失谐在 ±5 kHz 内持续至少 60 μs；开环数值保留相同扫描偏置。2.4–4 ms 原始失谐 RMS 含直流偏差，不是噪声 PSD、频率稳定度或激光线宽。

数值轨迹保存在 `traces.csv.gz`，逐点记录自由失谐、真实失谐、反射功率、鉴频误差、扫描码、PI 码、DAC 码和门控。为检查接口，独立取标称捕获附近 58 个样本的反射和扫描码，每个保持 100 个时钟，运行归档 f2116d4 手动模式原版 FSM；输入和实际 RTL 的三个端口输出分别记录在 `handoff_stimulus.txt.gz`、`handoff_rtl.csv.gz`。此回放不改变数学对象的已计算轨迹，不能称作带原版 PID 的 RTL 联合闭环或硬件在环。

在仓库根目录复核和绘图：

```sh
python3 python_test/pdh_closed_loop.py --check
python3 tools/chapter5_evidence.py --check
python3 python_test/plot_results.py --only pdh_optical_loop
```

在独立目录重跑数学对象及 GHDL（可用 `--ghdl` 指定工具）：

```sh
pdh_replay_dir=$(mktemp -d)
python3 python_test/pdh_closed_loop.py --output "$pdh_replay_dir"
python3 python_test/pdh_closed_loop.py --output "$pdh_replay_dir" --check
```

工具版本见 `toolchain.json`。只改模型参数可在 Python 中用 `dataclasses.replace(DEFAULTS, ...)` 调用 `pdh_plant.simulate`；报告中的默认参数为可复现实例，不能无条件移植到仪器。研究结论与基准集、自动标定 RTL、板级与实际光路测量分别统计。
