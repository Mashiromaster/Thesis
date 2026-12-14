# 带积分的运行时重配（独立 RTL 对照）

三组采用同一份已归档并校验哈希的 DClocking `f2116d4` 内核：参数 RAM、双通路路由、16 抽头 FIR、四阶 IIR 和 PID。两条滤波分支持续运行。两组按同一时刻执行 FIR→IIR→FIR，差别是布尔路由是否令 PID 自动复位；第三组始终选 FIR。没有实机、UART、被控对象或光学反馈模型。

| 文件 | 作用 |
| --- | --- |
| `retain.*`、`reset.*`、`always_a.*` | 独立激励字（`.txt.gz`）、原始波形（`.vcd.gz`）、从 VCD 提取的时钟样本（`.csv.gz`） |
| `parameters.txt` | 与纯比例用例相同的滤波系数和三组共用的 PI 参数字 |
| `ghdl_version.txt` | 仿真工具版本，VCD 本身的文件头不足以标识构建 |
| [测试平台](../../testbenches/tb_runtime_pi.vhdl) | 固定连接与时钟驱动；路由及自动复位均由寄存器事务控制 |
| [报告](../../reports/runtime_pi.json) | 哈希、逐周期比较、观测事件、返回窗口和结论边界 |

输入为 1024 码偏置叠加两个周期分量。每组 1,792 个周期；第 160 拍开始比较 11 个接口／配置观测值和一个 48 位积分寄存器，共 53,856 次接口比对和 4,896 次积分比对，无失配。第 1280–1407 拍以同一时刻的恒 FIR 组作基准，因此不把偏置导致的共同积分增长误判为切换遗留量。PI 组与 82 个基准场景及纯比例往返分别统计。

在仓库根目录执行：

```sh
python3 python_test/runtime_pi.py --check
python3 python_test/plot_results.py --only runtime_pi_reconfiguration
```

前者不启动 GHDL：对照归档 VCD 和 CSV，重算模型、接受的误差历史、复位与返回指标，并校验报告。要重新运行 RTL 而不覆盖论文归档，将新证据写入临时目录：

```sh
pi_verify_dir=$(mktemp -d)
python3 python_test/runtime_pi.py --output "$pi_verify_dir"
python3 python_test/runtime_pi.py --output "$pi_verify_dir" --check
```

可用 `--ghdl` 指定工具路径。跨次运行的 VCD 头包含运行时间，宜比较提取的样本、计数和事件，不要求原始 VCD 文件哈希跨次相同。
