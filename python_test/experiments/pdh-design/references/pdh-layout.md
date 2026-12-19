# PDH 激光稳频光路与控制接线

## 光路和板卡接口

光路按光的传播方向绘制。反射光的分离器件、调制器驱动和激光执行器依实验装置而定。图中的端口与论文第 5.4.1 节及图 5.5 的通道分配一致。

```mermaid
flowchart LR
    laser["外部激光器"] --> mod["电光相位调制器"] --> cavity["参考腔"]
    cavity -->|反射光| detector["光电探测器"]
    detector --> adc["ADC · 输入 C"]
    rf["DAC · 输出 C"] -->|调制驱动| mod
    control["DAC · 输出 B"] -->|调频执行器| laser
    classDef optic fill:#eaf3fa,stroke:#1a628b,color:#122d46
    classDef port fill:#ecf6f0,stroke:#227156,color:#144d3a
    class laser,mod,cavity,detector optic
    class rf,control,adc port
```

## FPGA 内部信号与控制

实线传递采样数据，虚线传递控制信号。图中节点标识与[端口连接清单](pdh-route.json)中的角色相同，实例名由前端分配。保存接线副本时保留这组标识，修改端口后同步核对图和清单。

```mermaid
flowchart LR
    reference["参考累加器"] --> oscillator["正弦参考"]
    oscillator --> mod_out["输出 C"]
    oscillator --> demod["混频器"]
    probe["输入 C"] --> demod
    demod --> error_filter["误差低通"]
    error_filter --> feedback["PID 控制器"]
    probe --> power_filter["功率低通"]
    power_filter --> capture["捕获状态机"]
    scan["扫描累加器"] --> capture
    capture -.->|复位| feedback
    capture -.->|暂停| scan
    scan --> combine["线性叠加"]
    feedback --> combine
    combine --> drive["输出缩放"]
    drive --> drive_out["输出 B"]
    classDef port fill:#ecf6f0,stroke:#227156,color:#144d3a
    classDef ref fill:#eaf3fa,stroke:#1a628b,color:#122d46
    classDef state fill:#fff2e4,stroke:#b45c18,color:#753900
    class probe,mod_out,drive_out port
    class reference,oscillator,demod,error_filter,feedback ref
    class scan,capture,power_filter state
```

`probe` 对应 `border_out[2]`，`drive_out` 对应 `border_in[1]`，`mod_out` 对应 `border_in[2]`。调节正弦参考时，同时检查输出 C 和混频器的参考输入。捕获后只暂停扫描累加器。
