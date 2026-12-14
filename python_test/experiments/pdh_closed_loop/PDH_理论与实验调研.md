# PDH 理论、实验流程与 FPGA 映射

调研日期：2026-12-14。类型：面向本文问题的范围综述，不作跨实验的性能汇总。问题是：在反射式 Fabry–Pérot 参考腔中，如何用可标定的鉴频信号闭合数字反馈，又如何区分扫描捕获、控制器接管与物理稳频？

## 1. 从光场到鉴频器

PDH 不是把反射功率最小值直接送进 PID。直接检测的反射功率在理想共振附近近似偶对称，不能区分激光在共振的哪一侧。相位调制产生载波及边带；腔改变各分量的复反射系数；光电探测使它们在调制频率处拍频；同步混频和低通提取能过零并带符号的分量。[Drever 等的原始实验](https://link.springer.com/article/10.1007/BF00702605)给出反射式方案和快慢响应的物理解释；[Black 的推导，§III–IV](https://ew.lens.unifi.it/notes/Pound-Drever-Hall.pdf)区分慢调制的功率导数极限与边带远离线宽时的正交鉴频。

本仿真用 Hz 表示失谐和调制频率，光腔相位是 $2\pi\Delta\nu/\mathrm{FSR}$。半高半宽 $\gamma$、全宽 $2\gamma$、腔极点和环路交越是不同概念。对称无损腔的完整往返复响应作静态基准，动态对象用载波及两个边带的有记忆复包络。观测用一组明确约定：LO 峰值为 1，$e_\theta=\langle P(t)\cos(2\pi f_m t-\theta)\rangle$。这比用 RF 正交分量的峰值作误差多一个 $1/2$ 因子；实际 V/Hz、码/Hz 还随探测增益和数字缩放而变。

当载波在选定腔模附近且边带离开腔线宽时，解调相位可选到最大局部鉴频斜率。两条 RF 路的传播和前端响应会转动这个最佳相位。应在扫描时记录 I/Q，选择斜率和偏置兼顾的投影，不能以电缆相位或图像的 S 形方向预设反馈极性。$f_m$ 应兼顾线宽、相邻腔模、探测器带宽及 ADC 混叠余量；调制深度提高不是无限有益，若高阶边带不可忽略，不能只用三音模型。[Black，§III–IV](https://ew.lens.unifi.it/notes/Pound-Drever-Hall.pdf)

RAM、电子直流零漂及检测串扰能改变鉴频零点。RAM 到频偏的系数还依赖模式匹配、阻抗匹配与解调投影；本仿真只注入一个等效解调直流偏置，未实现这些物理机制。[Shi 等，2018](https://link.springer.com/article/10.1007/s00340-018-7021-y)

## 2. 从开环扫描到闭环：可执行的实验顺序

以下是后续实验方案，不是已操作的器件或实测数据。实际操作须遵守所在实验室的激光和驱动器保护要求。

| 阶段 | 操作与观察 | 进入下一阶段的依据 |
| --- | --- | --- |
| 定义对象与量程 | 固定光腔功能、选定纵模；记录参考腔或激光哪一端由执行器驱动。用受控幅度检查调谐符号和范围，记录 V/码、Hz/V、PD 增益及模拟端饱和。暂不接反馈。 | 参数带单位，扫描能覆盖目标模且不触发出界，探测直流与 RF 均有余量。 |
| 光路与双路观测 | 共用 RF 参考驱动相位调制并作解调参考，记录反射探测；有条件同时记录透射以确认目标模。测量载波越腔时反射凹陷、透射峰和 I/Q。 | 三者时刻与方向一致；反射低谷或解调零点单独出现不算识别完成。 |
| 定标与正负扫描 | 用独立参考或已辨别的 $\pm f_m$ 边带间隔建立 Hz 轴；在扫描正、反方向测线宽、中心与斜率。慢扫描时核对腔响应时间内的失谐变化远小于线宽；若方向相关则先处理腔瞬态、执行器迟滞或滤波延迟。 | 线性拟合报告区间、截距、码/Hz 和不确定度；拆分直流功率判区间和解调误差判方向。 |
| 确认控制符号与动态 | 在可回退的近共振状态测小扰动，从命令到失谐或误差估计符号、极点、共振和延迟；按公开伺服辨识法区分转换链与执行器。若有慢 PZT、快电流两路，分别量测并记录各自限幅和重叠带宽。 | 实测小信号开环或闭环辨识能推得可用的交越与裕量；驱动命令离限幅和机械共振有适当余量。 |
| 扫描、保持与接管 | 先验证“功率条件持续成立→冻结扫描→解除 PID 复位”，同时记录功率、误差、扫描码、控制门控和模拟输出。越过阈值后的保持偏置应继续叠加，不能把它当作应清零的积分量。 | 在独立失谐容差内保持指定时间，且控制量不长时间饱和；不以 UI 锁定标记或 PID 门控单独验收。 |
| 失锁、重捕与性能 | 试验初始失谐、扫速、调制相位、执行器余量、失锁和重启条件，记录失败样本；以同光路、同带宽的开/闭环比较和独立拍频表征稳定度。 | 单独报告捕获/重捕时长、成功率、时域残差、噪声谱、平均时间和光学稳定度；注明环内或环外。 |

实验流程参照 [Black 的扫描与解调相位调整](https://ew.lens.unifi.it/notes/Pound-Drever-Hall.pdf)、[Leibrandt 和 Heidecker 的伺服与传递函数辨识](https://tsapps.nist.gov/publication/get_pdf.cfm?pub_id=919237)及 [PyRPL 的分段捕获实例](https://arxiv.org/pdf/2310.00086)。环内低误差可能来自反馈压低读数，或零点本身偏移；验证实际频率应尽量用独立观测。[Lam 等的数字 PDH 与拍频评价](https://researchportalplus.anu.edu.au/en/publications/digital-laser-frequency-stabilization-using-an-optical-cavity/)

## 3. 和本项目怎么接

归档的 setup_pdh 用 ACCM/TRI 生成 EOM 调制与混频参考，INPUT_C → FIR2_OUT 给状态机功率判据；同一探测信号经 MIXER/FIR 形成 FIR_OUT → PID_IN。状态机以高有效布尔线请求 PID 自动复位、暂停 ACC2；扫频偏置与 PID 校正经线性变换同权相加后，才经缩放与 DAC 施加到执行器。发命令、路由完成、参数回读与实际闭环是不同事件。归档初始化将缩放增益设为零；不能把其中的初始值直接作为有效闭环参数。

模型采用手动捕获的门限与持续条件，离散 PI 使用 FPGA 寄存器的平均增益定标，另对原版 FSM 的输入和片内 4 ns 时序作独立回放。复包络计算并未驱动板卡，模拟低通也不是归档 FIR 的逐拍实现。若今后改成真实硬件在环，可参考 [Bisi 与 Francese 的 INRIM 技术报告](https://metrica.inrim.it/retrieve/f1e0a31b-64f6-4b9b-8e7b-77e2fe480dd7/RT%202020-2%20FPGA-based%20Pound-Drever-Hall%20electronics%20with%20automatic%20relock.pdf)将同一数学对象、A/D–D/A 路径与实物分别测试的方法。本项目本轮未进行这一步。

## 4. 来源筛选与适用条件

| 来源与类别 | 采用的证据 | 不移植的结论 |
| --- | --- | --- |
| [Drever 等 1983](https://link.springer.com/article/10.1007/BF00702605)，原始实验 | 相位调制、反射检测与反馈，快慢测量域 | 不将其伺服性能当作本系统数据。 |
| [Black 2001](https://doi.org/10.1119/1.1286663)，教程；[开放全文](https://ew.lens.unifi.it/notes/Pound-Drever-Hall.pdf) | 复反射、边带、混频相位、局部斜率 | 理想对称腔、充分离谐边带及小调制假设只在相应范围适用。 |
| [LIGO T0900325-v2，§4.2.1](https://dcc.ligo.org/public/0003/T0900325/002/T0900325-v2.pdf#page=30)，技术报告 | 反射鉴频器的腔极点形式及其假设 | 腔长扰动的传递式不代替激光执行器或项目整链的实测。 |
| [Lam 等 2010](https://researchportalplus.anu.edu.au/en/publications/digital-laser-frequency-stabilization-using-an-optical-cavity/)，同行评审论文 | 数字解调、闭环噪声来源、两激光拍频对比（机构摘要核对） | 共腔拍频条件不能直接等同于本系统绝对频率噪声。 |
| [Leibrandt、Heidecker 2015](https://www.nist.gov/publications/open-source-digital-servo-atomic-molecular-and-optical-physics-experiments)，同行评审论文 | 反射式 PDH、独立透射量；分辨转换、执行器和控制动态 | 实验中的快慢执行器、带宽及共振不能直接赋值给本设备。 |
| [Shi 等 2018](https://link.springer.com/article/10.1007/s00340-018-7021-y)，模型与原始实验 | RAM 转频偏受耦合影响 | 本仿真等效偏置不是该器件的 RAM 谱或调制深度测量。 |
| [Bisi、Francese 2020](https://metrica.inrim.it/retrieve/f1e0a31b-64f6-4b9b-8e7b-77e2fe480dd7/RT%202020-2%20FPGA-based%20Pound-Drever-Hall%20electronics%20with%20automatic%20relock.pdf)，机构技术报告 | I/Q、扫频检测、数学对象的 FPGA 在环验证，再接真实光学系统 | 检测算法和重锁时间属于其系统，非本论文成果。 |
| [Neuhaus 等 2024](https://doi.org/10.1063/5.0178481)，同行评审论文；[开放作者稿](https://arxiv.org/pdf/2310.00086) | 记录反射、鉴频误差、PZT 动作；分阶段捕获与后续监督 | 其软件序列和功能覆盖不代表本项目 FPGA 内核行为。 |

检索覆盖 1983–2026 年，优先采纳可定位公式、图或实验描述的原始论文、正式教程及机构报告。以 DOI 去重；Black 的不同开放镜像、PyRPL 作者稿和出版版本各计为一条。未把视频、厂商演示、一般相关激光报道及无法核实的性能数据作为论据。

| 检索入口 | 代表性查询 |
| --- | --- |
| Springer、AIP 与开放全文索引 | Pound Drever Hall laser phase and frequency stabilization using an optical resonator Drever 1983 10.1007 BF00702605；Black 2001 introduction Pound Drever Hall laser frequency stabilization equation reflection coefficient error signal Caltech 10.1119 1.1286663 |
| arXiv、NIST、ANU 与专业库 | An open source digital servo for atomic molecular optical physics experiments Leibrandt Heidecker 2015 arXiv Pound Drever Hall；PyRPL Neuhaus 10.1063/5.0178481 Pound Drever Hall FPGA optical cavity experimental auto lock preprint |
| LIGO、INRIM 与出版版本 | Fabry Perot cavity pole dynamical Pound Drever Hall laser frequency transfer function LIGO Black servo T laser frequency Pound Drever Hall；automatic high finesse optical cavity lock scan digital Pound Drever Hall reacquire FPGA paper 10 laser frequency algorithm Leibrandt；Hong Shi suppression residual amplitude modulation Pound Drever Hall Appl Phys B DOI Shi Lu mode matching cavity 1710.08575 |
