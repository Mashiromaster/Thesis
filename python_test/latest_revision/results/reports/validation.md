# RTL 仿真结果

原始设计提交：`f2116d4d99a91e940784ed300508ca394c7a79ab`。

GHDL 6.0.0 (6.0.0.r0.ge589c698c) [Dunoon edition]；Python 3.14.6；250 MHz 功能仿真时钟。

场景：82/82 通过；输出端口比较 324352 项；内部寄存器比较 144384 项。

| 场景 | 缓冲模式 | 周期数 | 端口比较 | 寄存器比较 | 结果 | 原始数据 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| cordic_sine | buf_none | 2304 | 4288 | 0 | 通过 | [CSV](../data/cordic_sine.csv) / [VCD](../data/cordic_sine.vcd.gz) |
| cordic_full_scale | buf_none | 65728 | 131136 | 0 | 通过 | [CSV](../data/cordic_full_scale.csv) / [VCD](../data/cordic_full_scale.vcd.gz) |
| cordic_atan2 | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/cordic_atan2.csv) / [VCD](../data/cordic_atan2.vcd.gz) |
| dds_phase | buf_none | 2304 | 4288 | 0 | 通过 | [CSV](../data/dds_phase.csv) / [VCD](../data/dds_phase.vcd.gz) |
| dds_feedback | buf_none | 2304 | 4288 | 0 | 通过 | [CSV](../data/dds_feedback.csv) / [VCD](../data/dds_feedback.vcd.gz) |
| generator_chain | buf_none | 2304 | 10720 | 0 | 通过 | [CSV](../data/generator_chain.csv) / [VCD](../data/generator_chain.vcd.gz) |
| sawtooth_scaler | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/sawtooth_scaler.csv) / [VCD](../data/sawtooth_scaler.vcd.gz) |
| scaler_limit | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/scaler_limit.csv) / [VCD](../data/scaler_limit.vcd.gz) |
| mixer_tones | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/mixer_tones.csv) / [VCD](../data/mixer_tones.vcd.gz) |
| linear_iq | buf_none | 2304 | 4288 | 0 | 通过 | [CSV](../data/linear_iq.csv) / [VCD](../data/linear_iq.vcd.gz) |
| phase_unwrap | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/phase_unwrap.csv) / [VCD](../data/phase_unwrap.vcd.gz) |
| fir16_impulse | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir16_impulse.csv) / [VCD](../data/fir16_impulse.vcd.gz) |
| fir16_step | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir16_step.csv) / [VCD](../data/fir16_step.vcd.gz) |
| fir16_multitone | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir16_multitone.csv) / [VCD](../data/fir16_multitone.vcd.gz) |
| fir32_impulse | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir32_impulse.csv) / [VCD](../data/fir32_impulse.vcd.gz) |
| fir32_step | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir32_step.csv) / [VCD](../data/fir32_step.vcd.gz) |
| fir32_multitone | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir32_multitone.csv) / [VCD](../data/fir32_multitone.vcd.gz) |
| fir64_impulse | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir64_impulse.csv) / [VCD](../data/fir64_impulse.vcd.gz) |
| fir64_step | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir64_step.csv) / [VCD](../data/fir64_step.vcd.gz) |
| fir64_multitone | buf_none | 2304 | 2144 | 0 | 通过 | [CSV](../data/fir64_multitone.csv) / [VCD](../data/fir64_multitone.vcd.gz) |
| iir_impulse | buf_none | 4096 | 3936 | 0 | 通过 | [CSV](../data/iir_impulse.csv) / [VCD](../data/iir_impulse.vcd.gz) |
| iir_step | buf_none | 4096 | 3936 | 0 | 通过 | [CSV](../data/iir_step.csv) / [VCD](../data/iir_step.vcd.gz) |
| iir_multitone | buf_none | 4096 | 3936 | 0 | 通过 | [CSV](../data/iir_multitone.csv) / [VCD](../data/iir_multitone.vcd.gz) |
| iir_lowpass_impulse | buf_none | 4096 | 3936 | 0 | 通过 | [CSV](../data/iir_lowpass_impulse.csv) / [VCD](../data/iir_lowpass_impulse.vcd.gz) |
| iir_lowpass_step | buf_none | 4096 | 3936 | 0 | 通过 | [CSV](../data/iir_lowpass_step.csv) / [VCD](../data/iir_lowpass_step.vcd.gz) |
| iir_lowpass_multitone | buf_none | 4096 | 3936 | 0 | 通过 | [CSV](../data/iir_lowpass_multitone.csv) / [VCD](../data/iir_lowpass_multitone.vcd.gz) |
| pid_proportional | buf_none | 2304 | 2144 | 6432 | 通过 | [CSV](../data/pid_proportional.csv) / [VCD](../data/pid_proportional.vcd.gz) |
| pid_integral | buf_none | 2304 | 2144 | 6432 | 通过 | [CSV](../data/pid_integral.csv) / [VCD](../data/pid_integral.vcd.gz) |
| pid_derivative | buf_none | 2304 | 2144 | 6432 | 通过 | [CSV](../data/pid_derivative.csv) / [VCD](../data/pid_derivative.vcd.gz) |
| pid_leaky | buf_none | 2304 | 2144 | 6432 | 通过 | [CSV](../data/pid_leaky.csv) / [VCD](../data/pid_leaky.vcd.gz) |
| pid_saturation | buf_none | 2304 | 2144 | 6432 | 通过 | [CSV](../data/pid_saturation.csv) / [VCD](../data/pid_saturation.vcd.gz) |
| router_switch | buf_none | 2304 | 4288 | 0 | 通过 | [CSV](../data/router_switch.csv) / [VCD](../data/router_switch.vcd.gz) |
| scalo_calibration | buf_none | 2304 | 4288 | 6432 | 通过 | [CSV](../data/scalo_calibration.csv) / [VCD](../data/scalo_calibration.vcd.gz) |
| pdh_manual | buf_none | 2304 | 6432 | 12864 | 通过 | [CSV](../data/pdh_manual.csv) / [VCD](../data/pdh_manual.vcd.gz) |
| pdh_auto | buf_none | 12000 | 35520 | 71040 | 通过 | [CSV](../data/pdh_auto.csv) / [VCD](../data/pdh_auto.vcd.gz) |
| mixer_buf_for_io | buf_for_io | 768 | 608 | 0 | 通过 | [CSV](../data/mixer_buf_for_io.csv) / [VCD](../data/mixer_buf_for_io.vcd.gz) |
| mixer_buf_i_only | buf_i_only | 768 | 608 | 0 | 通过 | [CSV](../data/mixer_buf_i_only.csv) / [VCD](../data/mixer_buf_i_only.vcd.gz) |
| mixer_buf_o_only | buf_o_only | 768 | 608 | 0 | 通过 | [CSV](../data/mixer_buf_o_only.csv) / [VCD](../data/mixer_buf_o_only.vcd.gz) |
| trigonometric_buf_for_io | buf_for_io | 768 | 1216 | 0 | 通过 | [CSV](../data/trigonometric_buf_for_io.csv) / [VCD](../data/trigonometric_buf_for_io.vcd.gz) |
| trigonometric_buf_i_only | buf_i_only | 768 | 1216 | 0 | 通过 | [CSV](../data/trigonometric_buf_i_only.csv) / [VCD](../data/trigonometric_buf_i_only.vcd.gz) |
| trigonometric_buf_o_only | buf_o_only | 768 | 1216 | 0 | 通过 | [CSV](../data/trigonometric_buf_o_only.csv) / [VCD](../data/trigonometric_buf_o_only.vcd.gz) |
| inv_trigonometric_buf_for_io | buf_for_io | 768 | 608 | 0 | 通过 | [CSV](../data/inv_trigonometric_buf_for_io.csv) / [VCD](../data/inv_trigonometric_buf_for_io.vcd.gz) |
| inv_trigonometric_buf_i_only | buf_i_only | 768 | 608 | 0 | 通过 | [CSV](../data/inv_trigonometric_buf_i_only.csv) / [VCD](../data/inv_trigonometric_buf_i_only.vcd.gz) |
| inv_trigonometric_buf_o_only | buf_o_only | 768 | 608 | 0 | 通过 | [CSV](../data/inv_trigonometric_buf_o_only.csv) / [VCD](../data/inv_trigonometric_buf_o_only.vcd.gz) |
| linear_transformer_buf_for_io | buf_for_io | 768 | 1216 | 0 | 通过 | [CSV](../data/linear_transformer_buf_for_io.csv) / [VCD](../data/linear_transformer_buf_for_io.vcd.gz) |
| linear_transformer_buf_i_only | buf_i_only | 768 | 1216 | 0 | 通过 | [CSV](../data/linear_transformer_buf_i_only.csv) / [VCD](../data/linear_transformer_buf_i_only.vcd.gz) |
| linear_transformer_buf_o_only | buf_o_only | 768 | 1216 | 0 | 通过 | [CSV](../data/linear_transformer_buf_o_only.csv) / [VCD](../data/linear_transformer_buf_o_only.vcd.gz) |
| scaler_buf_for_io | buf_for_io | 768 | 608 | 0 | 通过 | [CSV](../data/scaler_buf_for_io.csv) / [VCD](../data/scaler_buf_for_io.vcd.gz) |
| scaler_buf_i_only | buf_i_only | 768 | 608 | 0 | 通过 | [CSV](../data/scaler_buf_i_only.csv) / [VCD](../data/scaler_buf_i_only.vcd.gz) |
| scaler_buf_o_only | buf_o_only | 768 | 608 | 0 | 通过 | [CSV](../data/scaler_buf_o_only.csv) / [VCD](../data/scaler_buf_o_only.vcd.gz) |
| fir_filter_buf_for_io | buf_for_io | 768 | 608 | 0 | 通过 | [CSV](../data/fir_filter_buf_for_io.csv) / [VCD](../data/fir_filter_buf_for_io.vcd.gz) |
| fir_filter_buf_i_only | buf_i_only | 768 | 608 | 0 | 通过 | [CSV](../data/fir_filter_buf_i_only.csv) / [VCD](../data/fir_filter_buf_i_only.vcd.gz) |
| fir_filter_buf_o_only | buf_o_only | 768 | 608 | 0 | 通过 | [CSV](../data/fir_filter_buf_o_only.csv) / [VCD](../data/fir_filter_buf_o_only.vcd.gz) |
| iir_filter_buf_for_io | buf_for_io | 768 | 608 | 0 | 通过 | [CSV](../data/iir_filter_buf_for_io.csv) / [VCD](../data/iir_filter_buf_for_io.vcd.gz) |
| iir_filter_buf_i_only | buf_i_only | 768 | 608 | 0 | 通过 | [CSV](../data/iir_filter_buf_i_only.csv) / [VCD](../data/iir_filter_buf_i_only.vcd.gz) |
| iir_filter_buf_o_only | buf_o_only | 768 | 608 | 0 | 通过 | [CSV](../data/iir_filter_buf_o_only.csv) / [VCD](../data/iir_filter_buf_o_only.vcd.gz) |
| pid_controller_buf_for_io | buf_for_io | 768 | 608 | 1824 | 通过 | [CSV](../data/pid_controller_buf_for_io.csv) / [VCD](../data/pid_controller_buf_for_io.vcd.gz) |
| pid_controller_buf_i_only | buf_i_only | 768 | 608 | 1824 | 通过 | [CSV](../data/pid_controller_buf_i_only.csv) / [VCD](../data/pid_controller_buf_i_only.vcd.gz) |
| pid_controller_buf_o_only | buf_o_only | 768 | 608 | 1824 | 通过 | [CSV](../data/pid_controller_buf_o_only.csv) / [VCD](../data/pid_controller_buf_o_only.vcd.gz) |
| accumulator_buf_for_io | buf_for_io | 768 | 1216 | 0 | 通过 | [CSV](../data/accumulator_buf_for_io.csv) / [VCD](../data/accumulator_buf_for_io.vcd.gz) |
| accumulator_buf_i_only | buf_i_only | 768 | 1216 | 0 | 通过 | [CSV](../data/accumulator_buf_i_only.csv) / [VCD](../data/accumulator_buf_i_only.vcd.gz) |
| accumulator_buf_o_only | buf_o_only | 768 | 1216 | 0 | 通过 | [CSV](../data/accumulator_buf_o_only.csv) / [VCD](../data/accumulator_buf_o_only.vcd.gz) |
| unwrapper_buf_for_io | buf_for_io | 768 | 608 | 0 | 通过 | [CSV](../data/unwrapper_buf_for_io.csv) / [VCD](../data/unwrapper_buf_for_io.vcd.gz) |
| unwrapper_buf_i_only | buf_i_only | 768 | 608 | 0 | 通过 | [CSV](../data/unwrapper_buf_i_only.csv) / [VCD](../data/unwrapper_buf_i_only.vcd.gz) |
| unwrapper_buf_o_only | buf_o_only | 768 | 608 | 0 | 通过 | [CSV](../data/unwrapper_buf_o_only.csv) / [VCD](../data/unwrapper_buf_o_only.vcd.gz) |
| signal_router_buf_for_io | buf_for_io | 768 | 1216 | 0 | 通过 | [CSV](../data/signal_router_buf_for_io.csv) / [VCD](../data/signal_router_buf_for_io.vcd.gz) |
| signal_router_buf_i_only | buf_i_only | 768 | 1216 | 0 | 通过 | [CSV](../data/signal_router_buf_i_only.csv) / [VCD](../data/signal_router_buf_i_only.vcd.gz) |
| signal_router_buf_o_only | buf_o_only | 768 | 1216 | 0 | 通过 | [CSV](../data/signal_router_buf_o_only.csv) / [VCD](../data/signal_router_buf_o_only.vcd.gz) |
| SCALO_state_machine_buf_for_io | buf_for_io | 768 | 1216 | 1824 | 通过 | [CSV](../data/SCALO_state_machine_buf_for_io.csv) / [VCD](../data/SCALO_state_machine_buf_for_io.vcd.gz) |
| SCALO_state_machine_buf_i_only | buf_i_only | 768 | 1216 | 1824 | 通过 | [CSV](../data/SCALO_state_machine_buf_i_only.csv) / [VCD](../data/SCALO_state_machine_buf_i_only.vcd.gz) |
| SCALO_state_machine_buf_o_only | buf_o_only | 768 | 1216 | 1824 | 通过 | [CSV](../data/SCALO_state_machine_buf_o_only.csv) / [VCD](../data/SCALO_state_machine_buf_o_only.vcd.gz) |
| pdh_state_machine_buf_for_io | buf_for_io | 768 | 1824 | 3648 | 通过 | [CSV](../data/pdh_state_machine_buf_for_io.csv) / [VCD](../data/pdh_state_machine_buf_for_io.vcd.gz) |
| pdh_state_machine_buf_i_only | buf_i_only | 768 | 1824 | 3648 | 通过 | [CSV](../data/pdh_state_machine_buf_i_only.csv) / [VCD](../data/pdh_state_machine_buf_i_only.vcd.gz) |
| pdh_state_machine_buf_o_only | buf_o_only | 768 | 1824 | 3648 | 通过 | [CSV](../data/pdh_state_machine_buf_o_only.csv) / [VCD](../data/pdh_state_machine_buf_o_only.vcd.gz) |
| parameter_ram0_atomic | buf_none | 768 | 1216 | 0 | 通过 | [CSV](../data/parameter_ram0_atomic.csv) / [VCD](../data/parameter_ram0_atomic.vcd.gz) |
| parameter_ram64_atomic | buf_none | 768 | 1824 | 0 | 通过 | [CSV](../data/parameter_ram64_atomic.csv) / [VCD](../data/parameter_ram64_atomic.vcd.gz) |
| parameter_ram128_atomic | buf_none | 768 | 1824 | 0 | 通过 | [CSV](../data/parameter_ram128_atomic.csv) / [VCD](../data/parameter_ram128_atomic.vcd.gz) |
| parameter_ram256_atomic | buf_none | 768 | 1824 | 0 | 通过 | [CSV](../data/parameter_ram256_atomic.csv) / [VCD](../data/parameter_ram256_atomic.vcd.gz) |
| parameter_ram512_atomic | buf_none | 768 | 1824 | 0 | 通过 | [CSV](../data/parameter_ram512_atomic.csv) / [VCD](../data/parameter_ram512_atomic.vcd.gz) |
| parameter_ram1024_atomic | buf_none | 768 | 1824 | 0 | 通过 | [CSV](../data/parameter_ram1024_atomic.csv) / [VCD](../data/parameter_ram1024_atomic.vcd.gz) |
| parameter_ram2048_atomic | buf_none | 768 | 1824 | 0 | 通过 | [CSV](../data/parameter_ram2048_atomic.csv) / [VCD](../data/parameter_ram2048_atomic.vcd.gz) |
| parameter_ram4096_atomic | buf_none | 768 | 1824 | 0 | 通过 | [CSV](../data/parameter_ram4096_atomic.csv) / [VCD](../data/parameter_ram4096_atomic.vcd.gz) |

比较区间从第 160 周期开始，原始初始化波形仍保留在 CSV 与 VCD 中。独立数学参考检查的数值见各场景同名 JSON。
