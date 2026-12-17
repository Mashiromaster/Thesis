# 论文图件与数据索引

波形、仿真结果和结构图的来源见各图说明。两张前端图由离线 Qt 控件生成，PDF 和 SVG 内嵌高清截图。

## DDS 正弦、余弦与扫描锯齿波的 RTL 仿真

![DDS 正弦、余弦与扫描锯齿波的 RTL 仿真](generator_chain.png)

[PNG](generator_chain.png) · [SVG](generator_chain.svg) · [PDF](generator_chain.pdf)

对应依据：[generator_chain](../reports/generator_chain.json)

## 正向 CORDIC 正余弦输出与定点误差

![正向 CORDIC 正余弦输出与定点误差](cordic_precision.png)

[PNG](cordic_precision.png) · [SVG](cordic_precision.svg) · [PDF](cordic_precision.pdf)

对应依据：[cordic_sine](../reports/cordic_sine.json)

## 反向 CORDIC 相位解算与定点误差

![反向 CORDIC 相位解算与定点误差](atan2_precision.png)

[PNG](atan2_precision.png) · [SVG](atan2_precision.svg) · [PDF](atan2_precision.pdf)

对应依据：[cordic_atan2](../reports/cordic_atan2.json)

## 相位累加器的暂停、复位与反馈调节

![相位累加器的暂停、复位与反馈调节](dds_control.png)

[PNG](dds_control.png) · [SVG](dds_control.svg) · [PDF](dds_control.pdf)

对应依据：[dds_phase](../reports/dds_phase.json)、[dds_feedback](../reports/dds_feedback.json)

## 16、32 与 64 抽头 FIR 的时域和频域响应

![16、32 与 64 抽头 FIR 的时域和频域响应](fir_responses.png)

[PNG](fir_responses.png) · [SVG](fir_responses.svg) · [PDF](fir_responses.pdf)

对应依据：[fir16_impulse](../reports/fir16_impulse.json)、[fir16_step](../reports/fir16_step.json)、[fir16_multitone](../reports/fir16_multitone.json)、[fir32_impulse](../reports/fir32_impulse.json)、[fir32_step](../reports/fir32_step.json)、[fir32_multitone](../reports/fir32_multitone.json)、[fir64_impulse](../reports/fir64_impulse.json)、[fir64_step](../reports/fir64_step.json)、[fir64_multitone](../reports/fir64_multitone.json)

## 四阶 IIR 低通的时域、频域及浮点参考比较

![四阶 IIR 低通的时域、频域及浮点参考比较](iir_responses.png)

[PNG](iir_responses.png) · [SVG](iir_responses.svg) · [PDF](iir_responses.pdf)

对应依据：[iir_lowpass_impulse](../reports/iir_lowpass_impulse.json)、[iir_lowpass_step](../reports/iir_lowpass_step.json)、[iir_lowpass_multitone](../reports/iir_lowpass_multitone.json)

## 数字混频器的时域输出与和差频分量

![数字混频器的时域输出与和差频分量](mixer_response.png)

[PNG](mixer_response.png) · [SVG](mixer_response.svg) · [PDF](mixer_response.pdf)

对应依据：[mixer_tones](../reports/mixer_tones.json)

## 二维线性变换的输入与输出

![二维线性变换的输入与输出](linear_transform.png)

[PNG](linear_transform.png) · [SVG](linear_transform.svg) · [PDF](linear_transform.pdf)

对应依据：[linear_iq](../reports/linear_iq.json)

## 缩放模块的限幅和锯齿波幅度控制

![缩放模块的限幅和锯齿波幅度控制](scaler_response.png)

[PNG](scaler_response.png) · [SVG](scaler_response.svg) · [PDF](scaler_response.pdf)

对应依据：[scaler_limit](../reports/scaler_limit.json)、[sawtooth_scaler](../reports/sawtooth_scaler.json)

## 相位解卷绕的模边界处理与复位

![相位解卷绕的模边界处理与复位](phase_unwrap.png)

[PNG](phase_unwrap.png) · [SVG](phase_unwrap.svg) · [PDF](phase_unwrap.pdf)

对应依据：[phase_unwrap](../reports/phase_unwrap.json)

## PID 各通路、漏积分及抗积分饱和响应

![PID 各通路、漏积分及抗积分饱和响应](pid_responses.png)

[PNG](pid_responses.png) · [SVG](pid_responses.svg) · [PDF](pid_responses.pdf)

对应依据：[pid_proportional](../reports/pid_proportional.json)、[pid_integral](../reports/pid_integral.json)、[pid_derivative](../reports/pid_derivative.json)、[pid_leaky](../reports/pid_leaky.json)、[pid_saturation](../reports/pid_saturation.json)

## 动态信号路由的切换、保持、禁用及控制通道

![动态信号路由的切换、保持、禁用及控制通道](router_switch.png)

[PNG](router_switch.png) · [SVG](router_switch.svg) · [PDF](router_switch.pdf)

对应依据：[router_switch](../reports/router_switch.json)

## PDH 手动模式的持续判定与控制交接

![PDH 手动模式的持续判定与控制交接](pdh_manual.png)

[PNG](pdh_manual.png) · [SVG](pdh_manual.svg) · [PDF](pdh_manual.pdf)

对应依据：[pdh_manual](../reports/pdh_manual.json)

## PDH 自动标定、实际扫描输入与 PID 接管

![PDH 自动标定、实际扫描输入与 PID 接管](pdh_auto.png)

[PNG](pdh_auto.png) · [SVG](pdh_auto.svg) · [PDF](pdh_auto.pdf)

对应依据：[pdh_auto](../reports/pdh_auto.json)、[pdh_events](../reports/pdh_events.json)

## SCALO 相位差分、滑动窗估计与本振校准

![SCALO 相位差分、滑动窗估计与本振校准](scalo_calibration.png)

[PNG](scalo_calibration.png) · [SVG](scalo_calibration.svg) · [PDF](scalo_calibration.pdf)

对应依据：[scalo_calibration](../reports/scalo_calibration.json)

## 参数影子写入、原子提交与掩码更新

![参数影子写入、原子提交与掩码更新](parameter_atomic.png)

[PNG](parameter_atomic.png) · [SVG](parameter_atomic.svg) · [PDF](parameter_atomic.pdf)

对应依据：[parameter_ram256_atomic](../reports/parameter_ram256_atomic.json)

## 固定 RTL 中 A→B→A 拓扑切换与配置回读

![固定 RTL 中 A→B→A 拓扑切换与配置回读](runtime_aba.png)

[PNG](runtime_aba.png) · [SVG](runtime_aba.svg) · [PDF](runtime_aba.pdf)

对应依据：[runtime_aba](../reports/runtime_aba.json)、[runtime_propagation](../reports/runtime_propagation.json)

## PDH 配置的功率判定、解调误差与执行器路径

![PDH 配置的功率判定、解调误差与执行器路径](pdh_wiring.png)

[PNG](pdh_wiring.png) · [SVG](pdh_wiring.svg) · [PDF](pdh_wiring.pdf)

对应依据：[pdh_configuration](../reports/pdh_configuration.json)、[pdh_wiring_layout](../reports/pdh_wiring_layout.json)

## PDH 二次启动的旧门限保留及复位对照

![PDH 二次启动的旧门限保留及复位对照](pdh_restart_boundary.png)

[PNG](pdh_restart_boundary.png) · [SVG](pdh_restart_boundary.svg) · [PDF](pdh_restart_boundary.pdf)

对应依据：[pdh_restart_retained](../reports/pdh_restart_retained.json)、[pdh_restart_fresh](../reports/pdh_restart_fresh.json)、[pdh_restart_reset](../reports/pdh_restart_reset.json)

## SCALO 校准中撤销与锁定后撤销的差异

![SCALO 校准中撤销与锁定后撤销的差异](scalo_cancel_boundary.png)

[PNG](scalo_cancel_boundary.png) · [SVG](scalo_cancel_boundary.svg) · [PDF](scalo_cancel_boundary.pdf)

对应依据：[scalo_cancel_early](../reports/scalo_cancel_early.json)、[scalo_cancel_locking](../reports/scalo_cancel_locking.json)

## IIR 量化极点与长阶跃、零输入状态

![IIR 量化极点与长阶跃、零输入状态](iir_stability_boundary.png)

[PNG](iir_stability_boundary.png) · [SVG](iir_stability_boundary.svg) · [PDF](iir_stability_boundary.pdf)

对应依据：[iir_pole_sweep](../reports/iir_pole_sweep.json)、[iir_long_1000](../reports/iir_long_1000.json)、[iir_long_10000000](../reports/iir_long_10000000.json)、[iir_unitroot_seeded](../reports/iir_unitroot_seeded.json)

## 基于 FPGA 的智能微纳光学控制系统总体架构

![基于 FPGA 的智能微纳光学控制系统总体架构](system_architecture.png)

[PNG](system_architecture.png) · [SVG](system_architecture.svg) · [PDF](system_architecture.pdf)

对应依据：[system_architecture](../reports/system_architecture.json)、[system_architecture_layout](../reports/system_architecture_layout.json)

## 调用 PDH 实验技能生成的 FPGA 内部控制线路

![调用 PDH 实验技能生成的 FPGA 内部控制线路](agent_gateway.png)

[PNG](agent_gateway.png) · [SVG](agent_gateway.svg) · [PDF](agent_gateway.pdf)

对应依据：[agent_gateway_layout](../reports/agent_gateway_layout.json)

## 研究问题、技术路线与验证依据

![研究问题、技术路线与验证依据](research_roadmap.png)

[PNG](research_roadmap.png) · [SVG](research_roadmap.svg) · [PDF](research_roadmap.pdf)

对应依据：[research_roadmap_layout](../reports/research_roadmap_layout.json)

## PDH 与双光梳本振校准中的支路复用与关键接线

![PDH 与双光梳本振校准中的支路复用与关键接线](optical_workflow_reuse.png)

[PNG](optical_workflow_reuse.png) · [SVG](optical_workflow_reuse.svg) · [PDF](optical_workflow_reuse.pdf)

对应依据：[optical_workflow_reuse_layout](../reports/optical_workflow_reuse_layout.json)

## 带积分状态的运行时重配与自动复位对照

![带积分状态的运行时重配与自动复位对照](runtime_pi.png)

[PNG](runtime_pi.png) · [SVG](runtime_pi.svg) · [PDF](runtime_pi.pdf)

对应依据：[runtime_pi](../reports/runtime_pi.json)

## IIR 生成对照、递归截断与小信号偏差

![IIR 生成对照、递归截断与小信号偏差](iir_fixed_point.png)

[PNG](iir_fixed_point.png) · [SVG](iir_fixed_point.svg) · [PDF](iir_fixed_point.pdf)

对应依据：[iir_fixed_point](../reports/iir_fixed_point.json)

## SCALO 窗口建立、重复校准与重触发边界

![SCALO 窗口建立、重复校准与重触发边界](scalo_accuracy_convergence.png)

[PNG](scalo_accuracy_convergence.png) · [SVG](scalo_accuracy_convergence.svg) · [PDF](scalo_accuracy_convergence.pdf)

对应依据：[scalo_study](../reports/scalo_study.json)

## PDH 光学鉴频、扫描交接与反馈对照

![PDH 光学鉴频、扫描交接与反馈对照](pdh_optical_loop.png)

[PNG](pdh_optical_loop.png) · [SVG](pdh_optical_loop.svg) · [PDF](pdh_optical_loop.pdf)

对应依据：[pdh_closed_loop](../reports/pdh_closed_loop.json)

## PDH 环路相位裕度与反例

![PDH 环路相位裕度与反例](pdh_loop_boundaries.png)

[PNG](pdh_loop_boundaries.png) · [SVG](pdh_loop_boundaries.svg) · [PDF](pdh_loop_boundaries.pdf)

对应依据：[pdh_closed_loop](../reports/pdh_closed_loop.json)

## 可视化前端的 PDH 局部通路与 PID 参数面板

![可视化前端的 PDH 局部通路与 PID 参数面板](frontend_pdh.png)

[PNG](frontend_pdh.png) · [SVG](frontend_pdh.svg) · [PDF](frontend_pdh.pdf)

离线界面示例，见[生成脚本](../render_frontend.py)与[画布定义](../agent_offline_eval/tasks.json)。

## PID 参数面板的幅频响应预览与交点调节

![PID 参数面板的幅频响应预览与交点调节](frontend_pid.png)

[PNG](frontend_pid.png) · [SVG](frontend_pid.svg) · [PDF](frontend_pid.pdf)

离线界面示例，见[生成脚本](../render_frontend.py)与[画布定义](../agent_offline_eval/tasks.json)。

## 相位反馈与双路控制中的模块复用

![相位反馈与双路控制中的模块复用](module_reuse.png)

[PNG](module_reuse.png) · [SVG](module_reuse.svg) · [PDF](module_reuse.pdf)

对应依据：[module_reuse_layout](../reports/module_reuse_layout.json)

## 硬件模块的统一封装与接口

![硬件模块的统一封装与接口](module_interface.png)

[PNG](module_interface.png) · [SVG](module_interface.svg) · [PDF](module_interface.pdf)

对应依据：[module_interface_layout](../reports/module_interface_layout.json)

## 解调反馈支路的封装与双路复用

![解调反馈支路的封装与双路复用](frontend_composite.png)

[PNG](frontend_composite.png) · [SVG](frontend_composite.svg) · [PDF](frontend_composite.pdf)

对应依据：[frontend_composite_layout](../reports/frontend_composite_layout.json)

## 光学控制系统中智能体与实验技能、前端工具及 FPGA 的关系

![光学控制系统中智能体与实验技能、前端工具及 FPGA 的关系](agent_reuse.png)

[PNG](agent_reuse.png) · [SVG](agent_reuse.svg) · [PDF](agent_reuse.pdf)

对应依据：[agent_reuse_layout](../reports/agent_reuse_layout.json)
