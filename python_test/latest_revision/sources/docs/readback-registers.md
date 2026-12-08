# 核心回读寄存器

总线指令 `10100`（`READ_HEAD` + `READBACK`）读取核心实时状态，与参数 RAM 的 `10000` 读取独立。总线写指令仍只写参数 RAM；回读空间没有总线写端口。

## 结构

- `readback_ram.vhdl` 与 `parameter_ram` 严格对应、平级：两者都在 `modules/*/module_*.vhdl` 里实例化，`bus_handler` 内不含任何存储器。
- 两者共用 `raddr` 读地址，各自有读使能。`bus_handler` 只做仲裁：指令体为 `READBACK` 时拉高 `rbren_out` 并把 `rbdata_in` / `rbval_in` 接到响应通路，其余读指令走 `ren_out` / `rdata_in` / `rval_in`。
- 15 个现有总线模块及模板通过 `core_readback_out` → `core_readback` → `readback_ram` 接入。目前只有通用状态机接入了真实状态（见下节），其余核心仍驱动 `(others => '0')`，实现实际状态时替换该赋值。
- 字宽不贯通 generic：每个 module 与核心直接写死实际位宽（当前 64 bit，即 `63 downto 0`），模板里 `<readback_size>` 是元语言占位，替换时写成数字。`readback_ram` 用 `ram_size` 泛型，实例化时传同一个数字。
- 支持 1 至 4096 bit（当前总线为 7 位字地址）；越界配置在展开期被 `assert ... severity failure` 拦下。

## 地址与字

- 字地址 0 对应向量 `[31:0]`，地址 1 对应 `[63:32]`。
- 非整字位宽的末字高位补零；非 2 的幂字数扩展到下一地址边界，空字返回零。
- 仅取 `ceil(log2(ceil(bit / 32)))` 个地址低位；单字空间忽略所有地址位。例如 64 bit 配置下地址 2 等价于地址 0。
- 回读存储器是寄存读：`ren` 在 `clk` 上采样，数据与 `rval` 下一拍出现，与 `parameter_ram` 是同一套时序（实测两种读占用同样拍数）。核心只需保证 `core_readback_out` 是总线时钟域上的实时值，打拍由回读存储器负责；跨域状态需由核心自己同步。两个字分两次读取，不保证 64 bit 原子快照。

## UART 指令

`READ` 之后加 `BACK`，与原有 `READ` 组合，其余段不变：

```
:BUS_.SCLR.READ.BACK.ADDR.<4-byte big-endian address>!
```

`central_control` 在 `s_bus_read_parse_body` 里像处理 `HOLD` 那样解析 `BACK`：把指令体改成 `READBACK`，不改变状态，继续按 `ADDR` 解析地址，再照常发送。原有 `READ.ADDR.<addr>`（参数区）与 `WRTE` 的报文与行为都不变。

## Python

普通 `bus.py` 和 `qt_bus.py` 均提供：

```python
low_bytes = bus.readback("SCLR", 0)  # 每次发送，返回 4 字节
high_bytes = bus.readback("SCLR", 1)
low = module.readbackv(0)            # 默认按有符号解释（与 readv 一致）
high = module.readbackv(1, signed=False)   # 需要无符号时显式关闭
```

`ModuleBase.readback(address=0)` 返回原始字节，`readbackv` 返回整数，符号规则与 `readv` 一致：默认有符号，需要无符号时传 `signed=False`。地址沿用现有总线接口的整数、十六进制字符串或四字节格式。回读不访问参数别名或参数缓存，响应格式沿用 READ。

## 当前接入

| 模块 | 字地址 | 位 | 内容 |
|---|---|---|---|
| 通用状态机 `GFSM` | 0 | `2:0` | 正在执行的状态号（0–7）；`31:3` 保留，读 0 |

其余 14 个核心的回读字全部读 0，等实现实际状态时再接线。

## 上位机与 agent

- 通用状态机编辑器窗口每 300 ms 读一次字 0，顶部显示「当前状态：S<n>」并把该状态加粗；窗口隐藏时停止轮询，主机不缓存该值。
- 控制台（日志面板底部 Python 模式）可直接用：`hw.gfsm.read_current_state()`，或 `hw.gfsm.readbackv(0)`。
- agent 工具 `get_live_value(node_name, address=0)` 读同一个字；模块类型支持哪些回读字，列在 `get_module_info` 返回的 `readback` 字段里。

## 工程集成

将 `readback_ram.vhdl` 加入 Vivado 工程，编译顺序放在 `packages/mypak.vhdl` 之后、两个 bus handler 之前。仓库未提供 Vivado 工程文件或源文件清单，新增文件必须手工加入工程。
