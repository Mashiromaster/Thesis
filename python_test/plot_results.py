#!/usr/bin/env python3
"""Publication plots and diagrams built from retained traces and source records."""

import csv
import gzip
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
from scipy import signal
from waveform_layout import arrange

ROOT=Path(__file__).resolve().parent
LATEST=ROOT/"latest_revision/results"
LATEST_CASES={"router_switch", "parameter_ram256_atomic", "runtime_aba"}
COLORS=["#17659A","#D36A2C","#368062","#9B477E"]
CATALOG=[]
WAVEFORM_LAYOUTS={}
DEFERRED_FIGURES = {"scalo_accuracy_convergence", "lab_feedback"}
DEFERRED_FILE = "毕业论文初稿/双光梳实验_暂存.md"

# Retain the individual diagnostic plots for reproducibility, separately
# from the numbered figures. Partial rebuilds must preserve both sets.
SUPPLEMENTARY = {
    "router_switch", "linear_transform", "scaler_response",
    "phase_unwrap", "parameter_atomic", "dds_control", "runtime_aba", "pdh_manual",
    "pdh_auto", "pdh_restart_boundary", "scalo_calibration", "scalo_cancel_boundary",
}


def configure():
    preferred=["Arial Unicode MS","Noto Sans CJK SC","Microsoft YaHei","SimHei","DejaVu Sans"]
    installed={f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams.update({"font.family":[x for x in preferred if x in installed],"font.size":10,"axes.titlesize":11,"axes.labelsize":10,"legend.fontsize":9,"axes.spines.top":False,"axes.spines.right":False,"axes.unicode_minus":False,"axes.prop_cycle":matplotlib.cycler(color=COLORS),"grid.alpha":.2,"lines.linewidth":1.3,"savefig.dpi":300,"pdf.fonttype":42,"svg.fonttype":"path"})


def load(name):
    data_root=LATEST if name in LATEST_CASES else ROOT
    with (data_root/"data"/(name+".csv")).open() as f:
        rr=list(csv.DictReader(f))
    result={}
    for k in rr[0]:
        if any(r[k].startswith("0x") for r in rr): result[k]=[r[k] for r in rr]
        elif k in ("ctrl_in","rtl_ctrl_out","model_ctrl_out"):
            result[k]=np.array([int(r[k]) if r[k]!="X" else 0 for r in rr],dtype=object)
        else: result[k]=np.array([float(r[k]) if r[k]!="X" else np.nan for r in rr])
    return result


def times(data):
    return (data["cycle"]-160)*.004


def style(ax,subcaption,xlabel="时间 / μs",ylabel="幅度 / 数字码"):
    ax.set_label(subcaption)
    ax.tick_params(axis="x", labelbottom=True)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True)


def save(fig,name,title,cases,layout=True):
    if layout:
        WAVEFORM_LAYOUTS[name]=arrange(fig)
    for ext in ("png","svg","pdf"):
        fig.savefig(ROOT/"figures"/(name+"."+ext),bbox_inches="tight" if layout else None)
        if ext=="svg":
            svg=ROOT/"figures"/(name+".svg")
            svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines())+"\n")
    plt.close(fig)
    CATALOG.append({"id":name,"title":title,"cases":cases,"png_sha256":hashlib.sha256((ROOT/"figures"/(name+".png")).read_bytes()).hexdigest()})
    if any(c in LATEST_CASES for c in cases):
        CATALOG[-1].update({"source_commit":"f2116d4d99a91e940784ed300508ca394c7a79ab",
                           "evidence_root":"latest_revision/results"})


def spectrum(x,fs=250.0):
    x=np.asarray(x,dtype=float)
    window=np.hanning(len(x))
    z=np.abs(np.fft.rfft(x*window))/(np.sum(window)/2)
    return np.fft.rfftfreq(len(x),d=1/fs),20*np.log10(np.maximum(z/32768,1e-7))


def generators():
    d=load("generator_chain");t=times(d);q=slice(160,2100)
    fig,axes=plt.subplots(1,2,figsize=(9.6,2.9))
    for key,label in (("rtl_sine_out","正弦输出"),("rtl_cosine_out","余弦输出")):
        axes[0].plot(t[q],d[key][q],label=label)
    axes[0].legend(ncol=2,loc="upper right")
    style(axes[0],"(a) 正交参考信号")
    axes[1].plot(t[q],d["rtl_sawtooth_out"][q],label="扫描输出")
    style(axes[1],"(b) 扫描锯齿波")
    axes[1].legend(loc="upper right")
    for ax in axes:
        ax.axvspan((1100-160)*.004,(1200-160)*.004,color="0.85",alpha=.8)
        ax.set_xlim(t[q.start],t[q.stop-1])
    save(fig,"generator_chain","DDS 正弦、余弦与扫描锯齿波的 RTL 仿真",["generator_chain"])


def cordics():
    d=load("cordic_sine")
    indices=np.arange(256,512)
    phase=d["phase_in"][indices-10]*np.pi/32768
    order=np.argsort(phase);phase=phase[order]
    ys=d["rtl_sin_out"][indices][order];yc=d["rtl_cos_out"][indices][order]
    fig,axes=plt.subplots(2,2,figsize=(9.6,6.2))
    axes=axes.ravel()
    axes[0].plot(phase/np.pi,ys,label="RTL 正弦")
    axes[0].plot(phase/np.pi,yc,label="RTL 余弦")
    axes[0].legend(ncol=2)
    style(axes[0],"(a) 正向 CORDIC 的正弦与余弦输出",xlabel="输入相位 / π")
    amp=0x7586A5/256
    axes[1].plot(phase/np.pi,ys-amp*np.sin(phase),label="正弦误差",linewidth=.85)
    axes[1].plot(phase/np.pi,yc-amp*np.cos(phase),label="余弦误差",linewidth=.85)
    axes[1].legend(ncol=2)
    style(axes[1],"(b) 正向 CORDIC 的幅度误差",xlabel="输入相位 / π",ylabel="误差 / LSB")

    d=load("cordic_atan2");q=np.arange(200,1100)
    ideal=np.arctan2(d["sin_in"][q-11],d["cos_in"][q-11])*32768/np.pi
    error=(d["rtl_phase_out"][q]-ideal+32768)%65536-32768
    axes[2].plot(times(d)[q],ideal/32768,label="atan2 参考值",color="0.6",linewidth=2.7)
    axes[2].plot(times(d)[q],d["rtl_phase_out"][q]/32768,label="RTL 相位",linestyle="--")
    axes[2].legend(ncol=2)
    style(axes[2],"(c) 反向 CORDIC 的四象限相位重建",ylabel="输出相位 / π")
    axes[3].plot(times(d)[q],error,linewidth=.75)
    style(axes[3],"(d) 反向 CORDIC 的模相位误差",ylabel="误差 / LSB")
    save(fig,"cordic_precision","正、反向 CORDIC 的输出与定点误差",["cordic_sine","cordic_atan2"])


def dds_control():
    d=load("dds_phase");q=slice(700,1700)
    f=load("dds_feedback")
    t=d["time_ns"]/1000
    tf=f["time_ns"]/1000
    fig,axes=plt.subplots(3,1,figsize=(8,7.8))
    axes[0].step(t[q],d["rtl_acc_out"][q],where="post",label="常规相位")
    axes[0].step(t[q],d["rtl_fast_out"][q],where="post",alpha=.7,label="四倍频相位")
    axes[0].legend(ncol=2,loc="upper right",fontsize=8)
    style(axes[0],"(a) DDS 相位暂停、恢复与自动复位",xlabel="仿真采样时间 / μs",ylabel="有符号相位码")
    axes[1].step(t[q],d["pause_in"][q],where="post",label="暂停")
    axes[1].step(t[q],d["auto_reset_in"][q],where="post",label="自动复位")
    axes[1].legend(ncol=2);axes[1].set_ylim(-.1,1.5);axes[1].set_yticks([0,1])
    style(axes[1],"(b) 暂停与复位信号",xlabel="仿真采样时间 / μs",ylabel="逻辑电平")
    for ax in axes[:2]:
        ax.set_xlim(t[q.start],t[q.stop-1])
        ax.axvspan(t[900],t[1000],color=COLORS[0],alpha=.07)
        ax.axvspan(t[1500],t[1516],color=COLORS[1],alpha=.11)
    phase=f["rtl_fast_out"][200:]
    diff=(np.diff(phase)+32768)%65536-32768
    axes[2].step(tf[201:],diff,where="post",linewidth=.8,label="反馈后的辅助相位增量")
    style(axes[2],"(c) 反馈调节下的辅助相位增量",xlabel="仿真采样时间 / μs",ylabel="增量 / 码·周期$^{-1}$")
    save(fig,"dds_control","相位累加器的暂停、复位与反馈调节",["dds_phase","dds_feedback"])
    CATALOG[-1].update({"time_basis":"original_simulation_sample_time_ns","sample_time_ns":"4*n+3","display":"post-step, signed 16-bit phase codes","panels":{"a":"dds_phase","b":"dds_phase","c":"dds_feedback"}})


def fir():
    fig,axes=plt.subplots(2,2,figsize=(10,7.3))
    for taps in (16,32,64):
        impulse=load(f"fir{taps}_impulse");step=load(f"fir{taps}_step")
        axes[0,0].plot(impulse["cycle"][250:350]-256,impulse["rtl_sig_out"][250:350],label=f"{taps} 抽头")
        axes[0,1].plot(times(step)[200:550],step["rtl_sig_out"][200:550],label=f"{taps} 抽头")
        cfg=json.loads((ROOT/"vectors"/f"fir{taps}_impulse.json").read_text())["metadata"]
        measured=np.nan_to_num(impulse["rtl_sig_out"][256:512])/16000
        freq,response=signal.freqz(measured,worN=2048,fs=250)
        axes[1,0].plot(freq,20*np.log10(np.maximum(np.abs(response),1e-6)),label=f"{taps} 抽头 RTL")
    axes[0,0].legend(ncol=1);axes[0,1].legend(ncol=1);axes[1,0].legend()
    axes[1,0].set_ylim(-100,5);axes[1,0].set_xlim(0,100)
    axes[0,1].axhline(12000,color="0.5",linestyle=":",linewidth=1)
    style(axes[0,0],"(a) 冲激响应",xlabel="相对输入冲激的时钟周期")
    style(axes[0,1],"(b) 阶跃响应与直流增益")
    style(axes[1,0],"(c) 幅频响应",xlabel="频率 / MHz",ylabel="增益 / dB")
    d=load("fir64_multitone");q=slice(500,850)
    axes[1,1].plot(times(d)[q],d["sig_in"][q],color="0.65",linewidth=1,label="多频输入")
    axes[1,1].plot(times(d)[q],d["rtl_sig_out"][q],label="64 抽头输出")
    axes[1,1].legend()
    style(axes[1,1],"(d) 多频输入与滤波输出")
    save(fig,"fir_responses","16、32 与 64 抽头 FIR 的时域和频域响应",[f"fir{t}_{k}" for t in (16,32,64) for k in ("impulse","step","multitone")])


def iir():
    impulse=load("iir_lowpass_impulse");step=load("iir_lowpass_step");tone=load("iir_lowpass_multitone")
    cfg=json.loads((ROOT/"vectors/iir_lowpass_impulse.json").read_text())["metadata"]
    branches=cfg["branches"]
    fig,axes=plt.subplots(2,2,figsize=(10,7.3))
    x=impulse["sig_in"]
    ideal=sum(signal.lfilter(b["b"],b["a"],x) for b in branches)
    axes[0,0].plot(np.arange(250,450)-256,np.roll(ideal,1)[250:450],label="量化系数浮点参考",color="0.65",linewidth=2.5)
    axes[0,0].plot(impulse["cycle"][250:450]-256,impulse["rtl_sig_out"][250:450],label="RTL",linestyle="--")
    axes[0,0].legend()
    axes[0,1].plot(times(step)[200:700],step["rtl_sig_out"][200:700])
    axes[0,1].axhline(8000,color="0.5",linestyle=":",linewidth=1)
    w=np.linspace(0,np.pi,2048)
    response=sum(signal.freqz(b["b"],b["a"],worN=w)[1] for b in branches)
    axes[1,0].plot(w/np.pi*125,20*np.log10(np.maximum(np.abs(response),1e-6)),label="量化系数理论值")
    measured=impulse["rtl_sig_out"][256:1024]/16000
    f,h=signal.freqz(measured,worN=w,fs=2*np.pi)
    axes[1,0].plot(f/np.pi*125,20*np.log10(np.maximum(np.abs(h),1e-6)),label="RTL 冲激响应",alpha=.75)
    axes[1,0].set_ylim(-90,5);axes[1,0].set_xlim(0,80);axes[1,0].legend()
    q=slice(600,950)
    axes[1,1].plot(times(tone)[q],tone["sig_in"][q],color="0.65",label="多频输入")
    axes[1,1].plot(times(tone)[q],tone["rtl_sig_out"][q],label="RTL 低通输出")
    axes[1,1].legend()
    style(axes[0,0],"(a) 冲激响应",xlabel="相对输入冲激的时钟周期")
    style(axes[0,1],"(b) 阶跃响应")
    style(axes[1,0],"(c) 幅频响应",xlabel="频率 / MHz",ylabel="增益 / dB")
    style(axes[1,1],"(d) 多频输入与滤波输出")
    save(fig,"iir_responses","四阶 IIR 低通的时域、频域及浮点参考比较",["iir_lowpass_impulse","iir_lowpass_step","iir_lowpass_multitone"])


def iir_fixed_point_study():
    from iir_design import FS, build_design, responses
    from iir_experiment import ARCHIVE, CASES, REPORT, VALID, signals, trace_samples

    report = json.loads(REPORT.read_text())
    f = np.geomspace(5_000, 500_000, 501)
    modern = build_design(50_000, FS, "zpk")
    legacy = build_design(50_000, FS, "archived")
    ideal, _, fixed = responses(modern, f, FS)
    _, old, _ = responses(legacy, f, FS)
    fig, axes = plt.subplots(2, 2, figsize=(10.4, 6.4))
    response, tone, errors, decay = axes.flat
    for h, label, color, line in (
            (ideal, "原型", ".28", "-"),
            (old, "多项式分解（浮点）", COLORS[1], "-"),
            (fixed, "共轭极点（量化）", COLORS[0], "--")):
        response.semilogx(f/50_000, 20*np.log10(np.maximum(abs(h), 1e-6)),
                          label=label, color=color, linestyle=line)
    response.axvline(1, color=".5", linestyle=":", linewidth=.8)
    response.set_ylim(-115, 5)
    response.legend(ncol=3)
    style(response, "(a) 原型与两种系数构造方法的幅频响应",
          xlabel="频率与截止频率之比", ylabel="幅度 / dB")

    name = "zpk_50k_low"
    case = CASES[name]
    trace = trace_samples(ARCHIVE/(name+".vcd.gz"), case.length)
    s = signals(case, trace, modern)
    end = case.window[1]-VALID
    # The real-valued reference and the RTL share the same input and time origin.
    # Carry the filter states across the end of the driven interval.
    for ax, first, stop, origin in ((tone, end-case.period, end, end-case.period),
                                    (decay, end-case.period//2, end+case.tail, end)):
        time_us = (np.arange(first, stop)-origin)*1e6/FS
        ax.plot(time_us, s["fixed"][first:stop], label="实数运算（量化系数）", color=COLORS[0])
        ax.plot(time_us, s["rtl"][first:stop], label="RTL 输出", color=COLORS[1])
        ax.axhline(0, color=".55", linestyle=":", linewidth=.8)
        ax.set_xlim(time_us[0], (stop-origin)*1e6/FS)
        ax.set_ylim(-305, 110)
    mean = report["runtime"][name]["errors_lsb"]["arithmetic_total"]["mean"]
    tone.axhline(mean, linestyle=":", color=COLORS[1], linewidth=1, label="平均偏差")
    tone.set_xticks(np.arange(0, 21, 5))
    tone.legend(ncol=3)
    style(tone, "(b) 小信号输入下的输出偏差",
          xlabel="评价窗口末周期内的时间 / μs", ylabel="输出 / 码")

    names = ("common_10m", "zpk_50k_high", "zpk_50k_low")
    labels = ("10 MHz，8192", "50 kHz，8192", "50 kHz，128")
    cases = [(key, label, marker) for key, label, marker in
             (("coefficient_rounding", "系数舍入", "D"),
              ("internal_arithmetic", "内部乘加与递归", "o"),
              ("output_conversion", "输出取位", "s"))]
    for index, (key, label, marker) in enumerate(cases):
        values = [report["runtime"][case]["errors_lsb"][key]["rms"] for case in names]
        errors.scatter(np.arange(len(names))+(index-1)*.14, values,
                       label=label, color=COLORS[index], marker=marker, zorder=3)
    errors.set_yscale("log")
    errors.set_xlim(-.55, 2.55)
    errors.set_ylim(.0005, 400)
    errors.set_xticks(np.arange(len(names)), labels)
    errors.legend(ncol=3)
    style(errors, "(c) 各项误差的均方根值",
          xlabel="截止频率与输入峰值（码）", ylabel="误差 RMS / LSB")

    decay.axvline(0, linestyle=":", color=".4", label="输入置零")
    decay.set_xticks([-10, 0, 10, 20, 30, 40, 48])
    decay.legend(ncol=3)
    style(decay, "(d) 撤去正弦激励后的零输入响应",
          xlabel="相对置零时刻的时间 / μs", ylabel="输出 / 码")
    save(fig, "iir_fixed_point", "IIR 滤波器的定点误差与零输入响应", ["iir_fixed_point"])
    CATALOG[-1].update({"source_commit": report["source_commit"],
                        "evidence_root": "experiments/iir_fixed_point"})


def mixer_and_linear():
    d=load("mixer_tones");q=slice(300,600)
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    axes[0].plot(times(d)[q],d["sig_a_in"][q],alpha=.65,label="输入 A")
    axes[0].plot(times(d)[q],d["sig_b_in"][q],alpha=.65,label="输入 B")
    axes[0].plot(times(d)[q],d["rtl_sig_out"][q],label="混频输出")
    axes[0].legend(ncol=3)
    style(axes[0],"(a) 双音输入与混频输出")
    freq,mag=spectrum(d["rtl_sig_out"][512:2048])
    axes[1].plot(freq,mag)
    for f,label,linestyle in ((1.953125,"差频",":"),(29.296875,"和频","--")):
        axes[1].axvline(f,color="0.6",linestyle=linestyle,linewidth=1,label=f"{label} {f:.6f} MHz")
    axes[1].legend(ncol=2)
    axes[1].set_xlim(0,45);axes[1].set_ylim(-120,0)
    style(axes[1],"(b) 混频输出频谱",xlabel="频率 / MHz",ylabel="幅度 / dBFS")
    save(fig,"mixer_response","数字混频器的时域输出与和差频分量",["mixer_tones"])
    d=load("linear_iq");q=slice(200,850)
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    for k,label in (("sig_a_in","输入 A"),("sig_b_in","输入 B")):
        axes[0].plot(times(d)[q],d[k][q],label=label)
    for k,label in (("rtl_sig_a_out","变换输出 A"),("rtl_sig_b_out","变换输出 B")):
        axes[1].plot(times(d)[q],d[k][q],label=label)
    for ax in axes: ax.legend(ncol=2)
    style(axes[0],"(a) 二维输入信号")
    style(axes[1],"(b) 旋转后的输出分量")
    save(fig,"linear_transform","二维线性变换的输入与输出",["linear_iq"])


def scaler_unwrap():
    d=load("scaler_limit");q=slice(200,700)
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    axes[0].plot(times(d)[q],d["sig_in"][q],color="0.6",label="输入")
    axes[0].plot(times(d)[q],d["rtl_sig_out"][q],label="限幅输出")
    axes[0].legend()
    style(axes[0],"(a) 缩放、偏置与正负限幅")
    d=load("sawtooth_scaler");q=slice(200,600)
    axes[1].plot(times(d)[q],d["sig_in"][q],color="0.6",label="相位斜坡")
    axes[1].plot(times(d)[q],d["rtl_sig_out"][q],label="扫描输出")
    axes[1].legend()
    style(axes[1],"(b) 扫描锯齿波的幅度与偏置映射")
    save(fig,"scaler_response","缩放模块的限幅和锯齿波幅度控制",["scaler_limit","sawtooth_scaler"])
    d=load("phase_unwrap");q=slice(160,1200)
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    axes[0].plot(times(d)[q],d["sig_in"][q],label="模 2π 相位输入")
    axes[0].plot(times(d)[q],d["rtl_sig_out"][q],label="有界解卷绕输出")
    axes[0].legend(ncol=2)
    axes[1].step(times(d)[q],d["auto_reset_in"][q],where="post")
    axes[1].set_ylim(-.1,1.2)
    style(axes[0],"(a) 相位跳变消除及输出饱和",ylabel="相位码")
    style(axes[1],"(b) 外部自动复位",ylabel="逻辑电平")
    save(fig,"phase_unwrap","相位解卷绕的模边界处理与复位",["phase_unwrap"])


def pid():
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.0), sharey=True)
    cases = ["pid_integral", "pid_leaky"]
    for ax, case, caption in zip(axes, cases, ("(a) 普通积分器", "(b) 漏积分器")):
        d = load(case)
        q = slice(200, 1750)
        ax.plot(times(d)[q], d["error_in"][q], color="0.65", label="误差输入")
        ax.plot(times(d)[q], d["rtl_feedback_out"][q], label="反馈输出")
        ax.tick_params(axis="y", labelleft=True)
        style(ax, caption)
        ax.legend()
    save(fig, "pid_responses", "相同误差输入下普通积分器与漏积分器的响应", cases)


def router():
    d=load("router_switch");q=slice(350,1500);cycles=d["cycle"]
    def channel(key,index): return np.array([((int(v,16) >> (index*16)) & 65535) for v in d[key]])
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    for index in (0,1,63):
        axes[0].plot(times(d)[q],channel("sig_in",index)[q],alpha=.65,label=f"源通道 {index}")
    axes[0].plot(times(d)[q],channel("rtl_sig_out",0)[q],color="black",linestyle="--",label="目标通道 0")
    axes[0].legend(ncol=2)
    style(axes[0],"(a) 路由源切换、保持与禁用",ylabel="无符号数据码")
    for start,end in ((770,1026),(1026,1282)):
        axes[0].axvspan((start-160)*.004,(end-160)*.004,color="0.8",alpha=.3)
    ctrl=d["rtl_ctrl_out"]
    ctrl=np.array([int(x) & 1 for x in ctrl])
    axes[1].step(times(d)[q],ctrl[q],where="post")
    axes[1].set_xlim(times(d)[350],times(d)[430]);axes[1].set_ylim(-.1,1.2)
    style(axes[1],"(b) 布尔控制信号的独立路由",ylabel="逻辑电平")
    save(fig,"router_switch","动态信号路由的切换、保持、禁用及控制通道",["router_switch"])


def pdh():
    from audit_pdh import events
    d=load("pdh_manual");q=slice(160,1250);t=d["time_ns"]/1000
    fig,axes=plt.subplots(3,1,figsize=(8,7.4),sharex=True)
    axes[0].step(t[q],d["sig_in"][q],where="post",label="判定输入（仿真激励）")
    axes[0].axhline(-1000,color=COLORS[1],linestyle=":",label="捕获阈值")
    axes[0].axhline(3000,color=COLORS[2],linestyle=":",label="失锁阈值")
    axes[0].legend(ncol=3,fontsize=8)
    style(axes[0],"(a) 功率判定支路的合成输入及阈值",xlabel="仿真采样时间 / μs")
    axes[1].step(t[q],d["vcd_time_counter"][q],where="post")
    style(axes[1],"(b) 连续过阈计数",xlabel="仿真采样时间 / μs",ylabel="时钟周期")
    controls=(("rtl_pid_enable","PID 控制"),("rtl_mixer_enable","混频器控制"),("rtl_sawtooth_enable","扫描控制"))
    for j,(key,label) in enumerate(controls):
        axes[2].step(t[q],d[key][q]+j*1.5,where="post",label=label)
    axes[2].legend(ncol=3,fontsize=8);axes[2].set_yticks([0,1,1.5,2.5,3,4],["0","1","0","1","0","1"])
    style(axes[2],"(c) 状态机控制信号",xlabel="仿真采样时间 / μs",ylabel="控制电平")
    for ax in axes: ax.set_xlim(t[q.start],t[q.stop-1])
    save(fig,"pdh_manual","PDH 手动模式的持续判定与控制交接",["pdh_manual"])

    d=load("pdh_auto");q=slice(160,10500);t=d["time_ns"]/1000
    ev=events()
    (ROOT/"reports/pdh_events.json").write_text(json.dumps(ev,ensure_ascii=False,indent=2)+"\n")
    fig,axes=plt.subplots(2,2,figsize=(9.6,6.2),sharex=True)
    axes=axes.ravel()
    axes[0].step(t[q],d["sig_in"][q],where="post",label="判定输入（仿真激励）",linewidth=.9)
    axes[0].plot(t[q],d["vcd_auto_scan_threshold"][q],label="捕获阈值",linestyle="--")
    axes[0].plot(t[q],d["vcd_auto_lock_threshold"][q],label="失锁阈值",linestyle=":")
    axes[0].legend(ncol=3,fontsize=8)
    style(axes[0],"(a) 判定输入与幅度标定阈值",xlabel="仿真采样时间 / μs")
    axes[1].step(t[q],d["saw_input"][q],where="post",label="扫描相位",linewidth=.9)
    jumps=np.flatnonzero(d["vcd_sawtooth_jump"]==1)
    jumps=jumps[(jumps>=q.start)&(jumps<q.stop)]
    axes[1].scatter(t[jumps],d["saw_input"][jumps],marker="v",s=23,color=COLORS[1],label="RTL 检出的扫描边界",zorder=4)
    axes[1].legend(ncol=2,fontsize=8)
    style(axes[1],"(b) 扫描输入与回扫事件",xlabel="仿真采样时间 / μs",ylabel="有符号相位码")
    axes[2].step(t[q],d["vcd_scan_duration"][q],where="post",label="捕获计数门限")
    axes[2].step(t[q],d["vcd_lock_duration"][q],where="post",label="失锁计数门限")
    axes[2].legend(ncol=2,loc="upper left",fontsize=8)
    style(axes[2],"(c) 时间标定结果",xlabel="仿真采样时间 / μs",ylabel="时钟周期")
    for j,(key,label) in enumerate(controls):
        axes[3].step(t[q],d[key][q]+j*1.5,where="post",label=label)
    axes[3].legend(ncol=3,loc="upper left",fontsize=8)
    axes[3].set_yticks([0,1,1.5,2.5,3,4],["0","1","0","1","0","1"])
    style(axes[3],"(d) 扫描保持与 PID 接管",xlabel="仿真采样时间 / μs",ylabel="控制电平")
    for key,color in (("time_calibration_done",COLORS[2]),("pid_takeover",COLORS[3])):
        when=ev["events"][key]["time_ns"]/1000
        for ax in axes: ax.axvline(when,color=color,linestyle="--",linewidth=.8,alpha=.7)
    for ax in axes: ax.set_xlim(t[q.start],t[q.stop-1])
    save(fig,"pdh_auto","PDH 自动标定、实际扫描输入与 PID 接管",["pdh_auto","pdh_events"])
    CATALOG[-1]["time_basis"]="original_simulation_sample_time_ns"


def draw_proportional(overview, detail, d, detail_caption):
    """Use the same time windows for the paper and the pure-P diagnostic plot."""
    r=json.loads((LATEST/"reports/runtime_aba.json").read_text())
    event=json.loads((LATEST/"reports/runtime_propagation.json").read_text())["events"][0]
    t=d["time_ns"]/1000;q=slice(300,1700)
    overview.plot(t[q],d["rtl_fir"][q],label="持续运行的 FIR 分支",color=".7",linewidth=.8)
    overview.plot(t[q],d["rtl_iir"][q],label="持续运行的 IIR 分支",color=COLORS[2],alpha=.5,linewidth=.8)
    overview.plot(t[q],d["rtl_monitor"][q],label="路由后的 PID 输出",color=COLORS[0],linewidth=1)
    first,last=[e["router_effective_cycle"] for e in r["events"]]
    overview.axvspan(t[first],t[last],color=COLORS[1],alpha=.1)
    overview.legend(ncol=3,fontsize=8,loc="lower left")
    style(overview,"(a) FIR 与 IIR 的往返切换",xlabel="仿真采样时间 / μs")
    overview.set_xlim(t[q.start],t[q.stop-1]);overview.set_ylim(-13000,13000)
    z=slice(594,640)
    detail.step(t[z],np.roll(d["rtl_fir"],2)[z],where="post",label="FIR 源",color=".6",alpha=.7)
    detail.step(t[z],np.roll(d["rtl_iir"],2)[z],where="post",label="IIR 源",color=COLORS[2],alpha=.7)
    detail.step(t[z],d["rtl_pid_input"][z],where="post",label="实际 PID 输入",color=COLORS[0])
    for key,label,color in (("pid_input","PID 输入切换",COLORS[1]),("pid","PID 输出",COLORS[2]),("monitor","监测口",COLORS[3])):
        cycle=event[key]["first_new_cycle"]
        detail.axvline(t[cycle],linestyle=":",color=color,linewidth=.7,label=label)
    detail.legend(ncol=1,fontsize=8,loc="lower left")
    style(detail,detail_caption,xlabel="仿真采样时间 / μs")
    detail.set_xlim(t[z.start], t[z.stop-1])


def runtime_reconfiguration():
    d=load("runtime_aba")
    t=d["time_ns"]/1000
    fig, panels = plt.subplot_mosaic([[0, 0], [1, 2], [3, 4]], figsize=(9.8, 7.6),
                                    height_ratios=(1.1, .78, 1.12))
    axes = list(panels.values())
    draw_proportional(axes[0], axes[3], d, "(d) PID 输入、输出与监测口的传播时序")
    z=slice(594,640)
    sel=np.array([(int(x)>>16)&63 for x in d["rtl_route_word"]])
    axes[1].step(t[z],sel[z],where="post",label="有效源编号")
    axes[1].set_yticks([1,2]);axes[1].set_ylim(.8,2.4)
    axes[1].legend(loc="upper left",fontsize=8)
    style(axes[1],"(b) 配置字生效",xlabel="仿真采样时间 / μs",ylabel="源编号")
    axes[2].step(t[z],d["wval_in"][z],where="post",label="提交信号",color=COLORS[1])
    axes[2].step(t[z],d["rtl_control_marker"][z],where="post",label="布尔路由标记",color=COLORS[2])
    axes[2].set_ylim(-.1,1.55);axes[2].set_yticks([0,1]);axes[2].legend(ncol=2,fontsize=8,loc="upper left")
    style(axes[2],"(c) 布尔通路的标记传播",xlabel="仿真采样时间 / μs",ylabel="逻辑电平")
    for axis in axes[1:3]: axis.set_xlim(t[z.start],t[z.stop-1])
    idx=np.arange(384,512);local=(idx-384)*4
    axes[4].step(local,d["rtl_monitor"][idx],where="post",label="切换前 A")
    axes[4].step(local,d["rtl_monitor"][idx+1024],where="post",linestyle="--",label="切回后 A（周期对齐）")
    axes[4].legend(ncol=2,fontsize=8,loc="lower left")
    axes[4].set_ylim(-13000,12000)
    style(axes[4],"(e) 往返切换前后的同相位输出",xlabel="窗口内相对时间 / ns")
    save(fig,"runtime_aba","固定 RTL 中 A→B→A 拓扑切换与配置回读",["runtime_aba","runtime_propagation"])


def runtime_pi_reconfiguration():
    from runtime_pi import ARCHIVE, CASES, CLOCK_NS, REPORT, SAMPLE_OFFSET_NS, load_trace

    traces = {name: load_trace(ARCHIVE / f"{name}.csv.gz") for name in CASES}
    report = json.loads(REPORT.read_text())
    transitions = report["transitions"]
    t = (np.arange(len(traces["retain"])) * CLOCK_NS + SAMPLE_OFFSET_NS) / 1000
    labels = {"retain": "积分保留组", "reset": "显式复位组", "always_a": "恒 A 组"}
    colors = {"retain": COLORS[0], "reset": COLORS[1], "always_a": ".42"}

    def values(name, field, window):
        return np.array([r[field] for r in traces[name][window]])

    fig, axes = plt.subplots(2, 2, figsize=(10.4, 6.4))
    draw_proportional(axes[0, 0], axes[0, 1], load("runtime_aba"), "(b) 首次切换时的信号传播")
    integral, monitor = axes[1]
    view = slice(320, 1480)
    for event in transitions:
        integral.axvspan(t[event["reset_assert_cycle"]], t[event["reset_release_cycle"]],
                         color=COLORS[1], alpha=.15)
        integral.axvline(t[event["pid_input_cycle"]], linestyle=":", color=".46", linewidth=.8)
    integral.set_xlim(t[view.start], t[view.stop-1])
    for name in ("always_a", "retain", "reset"):
        integral.step(t[view], values(name, "integral", view)/2**24, where="post",
                     label=labels[name], color=colors[name],
                     linestyle="--" if name == "always_a" else "-",
                     linewidth=.8 if name == "always_a" else 1.4,
                     zorder=3 if name == "always_a" else 2)
    integral.legend(ncol=3)
    style(integral, "(c) 积分状态的演化", xlabel="仿真采样时间 / μs", ylabel="积分状态 / 输出等效码")

    event = transitions[0]
    c = event["commit_cycle"]
    start, end = event["monitor_gate_cycles"]
    window = slice(c-8, c+46)
    sample_cycles = np.arange(window.start, window.stop)
    after_commit = (sample_cycles-c)*CLOCK_NS
    monitor.axvspan((start-c)*CLOCK_NS, (end-c)*CLOCK_NS, color=COLORS[1], alpha=.15)
    for name in ("retain", "reset"):
        monitor.step(after_commit, values(name, "monitor", window), where="post",
                     label=labels[name], color=colors[name])
    monitor.axvline((start-c)*CLOCK_NS, linestyle=":", color=".46", linewidth=.8)
    monitor.axvline(0, linestyle=":", color=".46", linewidth=.8)
    resumes = event["monitor_first_nonzero_after_gate_cycle"]
    monitor.axvline((resumes-c)*CLOCK_NS, linestyle=":", color=COLORS[1], linewidth=.8)
    monitor.legend(ncol=2)
    style(monitor, "(d) 首次切换的监测输出", xlabel="相对首次提交的时间 / ns", ylabel="监测输出 / 码")

    save(fig, "runtime_pi", "滤波支路往返切换时的信号传播与积分状态",
         ["runtime_aba", "runtime_propagation", "runtime_pi"])
    assert CATALOG[-1]["source_commit"] == report["source_commit"]
    source = CATALOG[-1].pop("evidence_root")
    CATALOG[-1]["panel_sources"] = {"a": source, "b": source,
                                    "c": "experiments/runtime_pi", "d": "experiments/runtime_pi"}


def boundary_figures():
    d=load("pdh_restart_retained");fresh=load("pdh_restart_fresh");reset=load("pdh_restart_reset")
    t=d["time_ns"]/1000;q=slice(9000,23000)
    params=json.loads((ROOT/"vectors/pdh_restart_retained_parameters.json").read_text())
    command=np.array([int(params[str(int(i))],16)&3 for i in d["parameter_id"]])
    fig,axes=plt.subplots(3,1,figsize=(8.5,7.5),sharex=True)
    axes[0].step(t[q],command[q],where="post",label="自动锁定命令")
    axes[0].step(t[q],d["vcd_measurement_done"][q],where="post",label="标定完成标志")
    axes[0].set_yticks([0,1,2])
    axes[0].axvline(t[11000],color=".4",linestyle=":")
    axes[0].legend(ncol=2,fontsize=8)
    style(axes[0],"(a) 重启命令与标定完成标志",xlabel="采样时间 / μs",ylabel="命令 / 标记")
    axes[1].step(t[q],d["vcd_scan_duration"][q],where="post",label="保留原参数")
    axes[1].step(t[q],reset["vcd_scan_duration"][q],where="post",label="复位后重启",linestyle="--")
    axes[1].legend(ncol=2,fontsize=8)
    style(axes[1],"(b) 旧时间门限保留与复位对照",xlabel="采样时间 / μs",ylabel="捕获门限 / 周期")
    for data,label in ((d,"保留旧门限"),(fresh,"首次启动"),(reset,"复位后重启")):
        axes[2].step(t[q],1-data["rtl_pid_enable"][q],where="post",label=label)
    axes[2].legend(fontsize=8,loc="upper left");axes[2].set_ylim(-.1,1.6)
    style(axes[2],"(c) 不同初态下的反馈使能",xlabel="采样时间 / μs",ylabel="反馈使能（1=有效）")
    save(fig,"pdh_restart_boundary","PDH 二次启动的旧门限保留及复位对照",["pdh_restart_retained","pdh_restart_fresh","pdh_restart_reset"])
    early=load("scalo_cancel_early");late=load("scalo_cancel_locking");q=slice(680,950)
    fig,axes=plt.subplots(2,1,figsize=(8.5,5.7),sharex=True)
    for d,label in ((early,"校准态撤销"),(late,"锁定态撤销")):
        name="scalo_cancel_early" if d is early else "scalo_cancel_locking"
        p=json.loads((ROOT/"vectors"/(name+"_parameters.json")).read_text())
        cmd=np.array([int(p[str(int(i))],16)&1 for i in d["parameter_id"]])
        axes[0].step(d["cycle"][q],cmd[q],where="post",label=label)
        axes[1].step(d["cycle"][q],d["rtl_pid_reset_out"][q],where="post",label=label)
    for a in axes: a.legend(fontsize=8);a.set_ylim(-.1,1.5)
    axes[1].axvline(829,color=".4",linestyle=":")
    style(axes[0],"(a) 两组锁定命令",xlabel="时钟周期",ylabel="命令电平")
    style(axes[1],"(b) PID 复位电平",xlabel="时钟周期",ylabel="PID 复位（1=有效）")
    save(fig,"scalo_cancel_boundary","SCALO 校准中撤销与锁定后撤销的差异",["scalo_cancel_early","scalo_cancel_locking"])
    with (ROOT/"data/iir_pole_sweep.csv").open() as f: poles=list(csv.DictReader(f))
    fig,axes=plt.subplots(1,2,figsize=(9.7,3.3))
    for branch in (1,2):
        pp=[p for p in poles if int(p["branch"])==branch]
        axes[0].semilogx([float(p["cutoff_hz"]) for p in pp],[float(p["maximum_pole_modulus"]) for p in pp],label=f"并联支路 {branch}")
    axes[0].axhline(1,color=".4",linestyle=":");axes[0].legend(fontsize=8)
    style(axes[0],"(a) 截止频率与量化后最大极点模",xlabel="截止频率 / Hz",ylabel="最大极点模")
    d=load("iir_unitroot_seeded");z=slice(4096,None,32)
    axes[1].plot(d["time_ns"][z]/1e6,d["vcd_branch1_y0"][z],label="支路 1")
    axes[1].plot(d["time_ns"][z]/1e6,d["vcd_branch2_y0"][z],label="支路 2")
    axes[1].legend(fontsize=8)
    style(axes[1],"(b) 非零初态下的零输入响应",xlabel="采样时间 / ms",ylabel="递归状态 / 整数码")
    save(fig,"iir_stability_boundary","IIR 滤波器的量化极点与零输入响应",["iir_pole_sweep","iir_unitroot_seeded"])


def research_overview():
    from academic_diagrams import research_roadmap_figure

    diagrams = (
        (research_roadmap_figure, "research_roadmap", "光功率稳定、相敏检测与相位跟踪的控制通路",
         {"evidence_type": "control_path_design",
          "evidence": ["paper_audit/sources/env.py", "paper_audit/sources/port_numbers.py",
                       "latest_revision/sources/Top.vhdl"]}),
    )
    save_diagrams(diagrams)


def laboratory_paths():
    from academic_diagrams import lab_feedback_figure

    save_diagrams([(lab_feedback_figure, "lab_feedback", "螺旋微腔与双光梳实验的信号通路",
                    {"evidence_type": "laboratory_setup", "evidence": ["lab_observations.json"]})])


def optical_workflows():
    from academic_diagrams import optical_reuse_figure

    diagrams = (
        (optical_reuse_figure, "optical_workflow_reuse", "PDH 与双光梳本振校准中的支路复用与关键接线",
         {"evidence_type": "offline_optical_routing",
          "source_commit": "f2116d4d99a91e940784ed300508ca394c7a79ab",
          "configurations": ["setup_pdh", "setup_sclo"],
          "evidence": ["reports/optical_routes.json", "reports/optical_completion.json",
                       "paper_audit/sources/env.py", "paper_audit/sources/port_numbers.py"]}),
    )
    save_diagrams(diagrams)


def save_diagrams(diagrams):
    for builder, name, title, provenance in diagrams:
        fig, layout = builder()
        report = name+"_layout"
        (ROOT/"reports"/(report+".json")).write_text(
            json.dumps({**layout, **provenance}, ensure_ascii=False, indent=2)+"\n")
        save(fig, name, title, [report], layout=False)
        CATALOG[-1]["evidence_type"] = provenance["evidence_type"]


def hardware_architecture():
    from academic_diagrams import module_reuse_figure, module_interface_figure

    diagrams = (
        (module_reuse_figure, "module_reuse", "相位反馈与双路控制中的模块复用",
         {"evidence_type": "archived_workflow_comparison",
          "source_commit": "273b291c2c6ca2fb14f41b2c5c47f4dc7e29417c",
          "configurations": ["setup_pll", "setup_duallock"],
          "evidence": ["paper_audit/sources/env.py", "paper_audit/sources/port_numbers.py"]}),
        (module_interface_figure, "module_interface", "硬件模块的统一封装与接口",
         {"evidence_type": "module_interface",
          "source_commit": "f2116d4d99a91e940784ed300508ca394c7a79ab",
          "evidence": ["latest_revision/sources/"+path for path in (
              "Top.vhdl", "packages/mypak.vhdl", "bus_handler.vhdl", "parameter_ram.vhdl",
              "readback_ram.vhdl", "docs/readback-registers.md",
              "modules/pid_controller/pid_controller.vhdl",
              "modules/general_state_machine/general_state_machine.vhdl"
          )]}),
    )
    save_diagrams(diagrams)


def system_architecture():
    from academic_diagrams import system_figure
    fig,layout=system_figure()
    report = {
        "type": "source-based architecture diagram",
        "realtime": "Photodetector -> ADC -> FPGA modules and state machines -> DAC -> actuator -> optical system",
        "configuration": "Visual wiring, composite modules and parameter access with readback",
        "agent": "Constrained tools for editing and checking the same canvas as the operator",
        "source_commit": "f2116d4d99a91e940784ed300508ca394c7a79ab",
        "sources": ["latest_revision/sources/"+path for path in (
            "Top.vhdl", "modules/signal_router/signal_router.vhdl",
            "python control/qt_module.py", "python control/qt_custom_composite.py",
            "python control/qt_ui_mainwindow.py", "FPGA_Agent/main.py",
            "FPGA_Agent/canvas_bridge.py", "FPGA_Agent/tool_gateway.py", "docs/readback-registers.md"
        )],
    }
    (ROOT/"reports/system_architecture.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    (ROOT/"reports/system_architecture_layout.json").write_text(json.dumps(layout,ensure_ascii=False,indent=2)+"\n")
    save(fig,"system_architecture","基于 FPGA 的智能微纳光学控制系统总体架构",
         ["system_architecture","system_architecture_layout"],layout=False)


def agent_reuse():
    from academic_diagrams import agent_reuse_figure
    source = json.loads((ROOT/"reports/agent_skill_selection.json").read_text())
    save_diagrams([(agent_reuse_figure, "agent_reuse", "光学控制系统中智能体与实验技能、前端工具及 FPGA 的关系",
                    {"evidence_type": "design_overview", "source_commit": source["source_commit"],
                     "evidence": ["reports/agent_interfaces.json", "experiments/pdh-design/SKILL.md",
                                  "reports/agent_skill_selection.json"]})])


def agent_gateway():
    from academic_diagrams import agent_figure
    source = json.loads((ROOT/"reports/agent_skill_selection.json").read_text())
    pdh = source["observations_by_choice"]["pdh-design"]
    save_diagrams([(lambda: agent_figure(pdh), "agent_gateway", "调用 PDH 实验技能生成的 FPGA 内部控制线路",
                    {"evidence_type": "offline_canvas_topology", "source_commit": source["source_commit"],
                     "evidence": ["reports/agent_skill_selection.json", "agent_skill_selection.py",
                                  "experiments/pdh-design/references/pdh-route.json"]})])


def pdh_wiring():
    from academic_diagrams import pdh_figure
    from audit_pdh import configuration
    audit=configuration()
    (ROOT/"reports/pdh_configuration.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2)+"\n")
    fig,layout=pdh_figure()
    (ROOT/"reports/pdh_wiring_layout.json").write_text(json.dumps(layout,ensure_ascii=False,indent=2)+"\n")
    save(fig,"pdh_wiring","PDH 配置的功率判定、解调误差与执行器路径",
         ["pdh_configuration","pdh_wiring_layout"],layout=False)
    CATALOG[-1]["evidence_type"]="archived_source_configuration"


def pdh_optical_loop():
    from pdh_closed_loop import REPORT, read_trace_cases
    from pdh_plant import DEFAULTS, PRESETS, STEP_S, detector_readings, loop_gain

    report = json.loads(REPORT.read_text())
    traces = read_trace_cases()
    p = DEFAULTS
    c = p.cavity
    fig, axes = plt.subplots(2, 2, figsize=(10.8, 6.4))
    ax, capture, step, polarity = axes.flat
    x = np.linspace(-300e3, 300e3, 601)
    dc, error = detector_readings(c.reflected_tones(x), c.incident_watts, np.pi/2)
    span = report["optics"]["symmetric_linear_range_hz_at_5_percent"]/1000
    right = ax.twinx()
    ax.axvspan(-span, span, color=".83", alpha=.48, label="5% 线性区")
    ax.plot(x/1000, dc*1e6, color=COLORS[0], label="反射直流功率")
    ax.axhline(p.capture_watts*1e6, color=COLORS[0], linestyle=":", label="捕获功率门限")
    right.plot(x/1000, error*1e6, color=COLORS[1], label="同步解调误差")
    right.set_ylabel("解调误差 / μW")
    right.spines["right"].set_visible(True)
    ax.set_xlim(-300, 300)
    ax.set_xticks(np.arange(-300, 301, 100))
    proxies, labels = ax.get_legend_handles_labels()
    extra, extra_labels = right.get_legend_handles_labels()
    ax.legend(proxies+extra, labels+extra_labels, ncol=2)
    style(ax, "(a) 反射功率与同步解调误差", "真实失谐 / kHz", "反射功率 / μW")

    picked = (("open_loop", "开环", COLORS[1], "--"),
              ("nominal", "PI 闭环", COLORS[0], "-"))
    gate = report["cases"]["nominal"]["first_enable_s"]
    qualified = report["cases"]["nominal"]["first_qualified_s"]
    for ax, interval, title in (
            (capture, (0, 1.15), "(b) 扫描捕获与反馈交接"),
            (step, (1.16, 4), "(c) 频率阶跃后的失谐响应")):
        tol = p.true_lock_hz/1000
        ax.axhspan(-tol, tol, color=".83", alpha=.48, label="失谐容差")
        for name, label, color, line in picked:
            trace = traces[name]
            ax.plot(1000*trace["time_s"], trace["detuning_hz"]/1000, color=color,
                    linestyle=line, label=label)
        if ax is capture:
            ax.axvline(1000*gate, linestyle=":", color=".43", label="PID 解除复位")
            ax.axvline(1000*qualified, linestyle="-.", color=COLORS[2], label="首次持续达标")
            ax.set_ylim(-145, 12)
        else:
            ax.axvline(1000*STEP_S, linestyle=":", color=".43", label="频率阶跃")
            ax.set_ylim(-24, 34)
        ax.set_xlim(*interval)
        ax.legend(ncol=3)
        style(ax, title, "距扫描起点 / ms", "真实失谐 / kHz")
    # Compare the two feedback polarities at the same scan bias, including
    # the interval after the reversed loop has been disabled.
    loss, = report["cases"]["wrong_phase"]["feedback_loss_events"]
    for name, label, color, line in (("nominal", "标称 90°", COLORS[0], "-"),
                                      ("wrong_phase", "反相 270°", COLORS[3], "-"),
                                      ("open_loop", "开环", COLORS[1], "--")):
        trace = traces[name]
        polarity.plot(1000*trace["time_s"], trace["detuning_hz"]/1000,
                      color=color, linestyle=line, label=label)
    polarity.axvline(1000*gate, linestyle=":", color=".43", label="PID 解除复位")
    polarity.axvline(1000*loss, linestyle="-.", color=COLORS[3], label="反相组复位")
    polarity.set_xlim(.30, .80)
    polarity.set_ylim(-155, 12)
    polarity.legend(ncol=3)
    style(polarity, "(d) 解调相位对反馈方向的影响", "距扫描起点 / ms", "真实失谐 / kHz")
    save(fig, "pdh_optical_loop", "PDH 鉴频、反馈交接与解调相位对照", ["pdh_closed_loop"])
    CATALOG[-1].update({"evidence_type":"nonlinear_numerical_plant", "evidence_root":"experiments/pdh_closed_loop"})

    fig, (phase, transient) = plt.subplots(1, 2, figsize=(10.4, 3.2))
    f = np.geomspace(120., 6500., 500)
    nom, late = [loop_gain(f, PRESETS[name]) for name in ("nominal", "long_delay")]
    crossing = report["linear"]["nominal"]["crossover_hz"]/1000
    phase.semilogx(f/1000, np.unwrap(np.angle(nom))*180/np.pi, color=COLORS[0], label="3.2 μs 延迟")
    phase.semilogx(f/1000, np.unwrap(np.angle(late))*180/np.pi, color=COLORS[1],
                   linestyle="--", label="250 μs 延迟")
    phase.axvline(crossing, linestyle=":", color=".42")
    phase.axhline(-180, color=".5", linestyle=":")
    for idx, name in enumerate(("nominal", "long_delay")):
        phase.plot(crossing, report["linear"][name]["phase_margin_deg"]-180,
                   "o", color=COLORS[idx], markersize=4)
    phase.set_xticks([.2, .5, 1, crossing, 5], ["0.2", "0.5", "1", f"{crossing:.3f}", "5"])
    phase.legend(ncol=2)
    style(phase, "(a) 不同延迟下的开环相频响应", "频率 / kHz", "展开相位 / °")

    for name, label, color, line in (("nominal", "标称闭环", COLORS[0], "-"),
                                     ("long_delay", "长延迟", COLORS[1], "--"),
                                     ("ram_bias", "等效 RAM 偏置", COLORS[3], "-.")):
        trace = traces[name]
        transient.plot(1000*trace["time_s"], trace["detuning_hz"]/1000, color=color,
                       linestyle=line, label=label)
    transient.set_xlim(.7, 4)
    transient.set_ylim(-115, 115)
    transient.legend(ncol=3)
    style(transient, "(b) 延迟和残余幅度调制对失谐的影响", "距扫描起点 / ms", "真实失谐 / kHz")
    save(fig, "pdh_loop_boundaries", "PDH 环路相频响应与失谐对照", ["pdh_closed_loop"])
    CATALOG[-1].update({"evidence_type":"linearized_and_nonlinear_numerical_plant",
                        "evidence_root":"experiments/pdh_closed_loop"})


def scalo():
    d=load("scalo_calibration");q=slice(160,2200)
    fig,axes=plt.subplots(3,1,figsize=(8,7.8))
    axes[0].plot(times(d)[q],d["vcd_phase_diff"][q],label="单周期相位差",alpha=.6)
    axes[0].plot(times(d)[q],d["vcd_window_sum"][q]/256,label="滑动窗累加值 / 256")
    axes[0].set_ylim(-240,0);axes[0].legend(ncol=2)
    style(axes[0],"(a) 带确定性扰动的频差估计",ylabel="相位增量码")
    axes[1].step(times(d)[q],d["rtl_phase_out"][q],where="post")
    style(axes[1],"(b) 锁定触发后的偏置更新与清零",ylabel="本振修正码")
    axes[2].step(times(d)[q],d["vcd_calibrating_counter"][q],where="post",label="校准计数器")
    twin=axes[2].twinx()
    twin.step(times(d)[q],d["rtl_pid_reset_out"][q],where="post",color=COLORS[1],label="PID 复位")
    twin.set_ylim(-.1,1.7);twin.set_ylabel("PID 复位电平")
    lines=axes[2].lines+twin.lines;axes[2].legend(lines,[x.get_label() for x in lines],ncol=2)
    style(axes[2],"(c) 校准计数与反馈复位",ylabel="计数值")
    save(fig,"scalo_calibration","SCALO 相位差分、滑动窗估计与本振校准",["scalo_calibration"])


def scalo_accuracy_convergence():
    from scalo_study import ARCHIVE, CLOCK_NS, REPORT, START

    report = json.loads(REPORT.read_text())
    cases = report["cases"]

    def read_trace(name):
        with gzip.open(ARCHIVE/f"{name}.csv.gz", "rt") as f:
            rows = list(csv.DictReader(f))
        return {key: np.array([int(row[key]) if row[key] else np.nan for row in rows])
                for key in ("cycle", "diff", "sum")}

    def time(cycles, origin):
        return (cycles-origin)*CLOCK_NS/1000

    fig, axes = plt.subplots(1, 2, figsize=(9.8, 3.5))
    reference = read_trace("steady_pos")
    view = slice(START, 744)
    candidates = np.r_[0, reference["sum"][:-1]]//report["fixed_divisor"]
    ax = axes[0]
    ax.step(time(reference["cycle"][view], START), candidates[view], where="post",
            label="可写入的校正码", color=COLORS[0])
    first = cases["steady_pos"]["first_full_request_cycle"]
    ax.axvline(time(first, START), linestyle=":", color=".45")
    for name, label, marker, color in (("early_window", "提前触发", "s", COLORS[1]),
                                        ("steady_pos", "窗填满后触发", "o", COLORS[2])):
        req = cases[name]["requests"][0]
        ax.plot(time(req["cycle"], START), req["bias_code"], marker=marker, color=color,
                linestyle="None", label=label)
    ax.set_ylim(-210, 16)
    ax.legend(ncol=3)
    style(ax, "(a) 触发时刻与本振校正量",
          xlabel="距频偏阶跃 / μs", ylabel="校正量 / 码")

    ax = axes[1]
    origin = cases["ideal_lo_pos"]["requests"][0]["cycle"]
    view = slice(625, 1815)
    for name, label, color in (("ideal_lo_pos", "初始 +2048 码/拍", COLORS[0]),
                               ("ideal_lo_neg", "初始 −2048 码/拍", COLORS[1])):
        trace = read_trace(name)
        ax.step(time(trace["cycle"][view], origin), -trace["diff"][view], where="post",
                color=color, label=label)
    for req in cases["ideal_lo_pos"]["requests"]:
        ax.axvline(time(req["cycle"], origin), linestyle=":", linewidth=.9, color=".54")
    ax.set_yscale("symlog", linthresh=1)
    ticks = [-2048, -8, -1, 0, 1, 8, 2048]
    ax.set_yticks(ticks, labels=[f"{value:,}".replace("-", "−") for value in ticks])
    ax.set_ylim(-4100, 4100)
    ax.legend(ncol=2)
    style(ax, "(b) 重复校准后的残余步进",
          xlabel="距首次触发 / μs", ylabel="残余步进 /（码/拍）")

    save(fig, "scalo_accuracy_convergence", "SCALO 的估计窗口与重复校准残差", ["scalo_study"])
    CATALOG[-1].update({"source_commit": report["source_commit"], "evidence_root": "experiments/scalo_study"})


def loop_sine():
    from loop_sine import CORE_DATA, PAIR_DATA, audit
    audit()
    core = np.genfromtxt(CORE_DATA, delimiter=",", names=True, dtype=int)
    pairs = np.genfromtxt(PAIR_DATA, delimiter=",", names=True, dtype=int)
    fig, (a, b) = plt.subplots(1, 2, figsize=(9.6, 2.95))
    ns = core["n"]
    window = ns[core["offset_active"] == 1]
    a.axvspan(window[0]-.5, window[-1]+.5, color="0.92", zorder=0)
    a.plot(ns, core["original"], color=COLORS[1], ls="--", label="原设计")
    a.plot(ns, core["corrected"], color=COLORS[0], label="修正后")
    a.plot(ns[::16], core["reference"][::16], "o", mfc="white", mec="0.2",
           mew=.8, ms=3.8, label="期望值")
    a.set(xlim=(448, 832), xticks=range(448, 833, 64))
    bdata = pairs[pairs["address_step"] == 2]
    b.plot(bdata["n"], bdata["sine"], label="实例一")
    b.plot(bdata["n"], bdata["quadrature"], ls="--", label="实例二")
    b.set(xlim=(0, 256), xticks=range(0, 257, 32))
    for ax, label in ((a, "(a) 相位偏置修正前后的输出"), (b, "(b) 封装后两路正交参考信号")):
        ax.set(ylim=(-36700, 36700), yticks=[-32000,-16000,0,16000,32000])
        ax.legend()
        style(ax, label, xlabel="有效样本序号", ylabel="幅度 / 码")
    save(fig, "loop_sine", "正弦波发生器的相位校验与双实例仿真", ["loop_sine"])


def parameter_ram():
    d=load("parameter_ram256_atomic");q=slice(180,520)
    raw=[int(x,16) for x in d["rtl_ram_data_out"]]
    word0=np.array([x & 0xFFFFFFFF for x in raw])
    word1=np.array([(x >> 32) & 0xFFFFFFFF for x in raw])
    fig,axes=plt.subplot_mosaic([[0,1],[2,2]],figsize=(8.4,5.1),height_ratios=(1,.88))
    axes[0].step(times(d)[q],d["wen_in"][q],where="post",label="影子写入使能")
    axes[0].step(times(d)[q],d["wval_in"][q]+1.5,where="post",label="原子提交")
    axes[0].set_yticks([0,1.5],["写入","提交"]);axes[0].set_ylim(-.1,3)
    axes[0].legend(ncol=2)
    style(axes[0],"(a) 影子写入与统一提交",ylabel="控制电平")
    axes[1].step(times(d)[q],word0[q]/65536,where="post",label="有效参数字 0")
    axes[1].step(times(d)[q],word1[q]/65536,where="post",label="有效参数字 1")
    axes[1].legend(ncol=2)
    style(axes[1],"(b) 两个参数字的生效时刻",ylabel="参数字 / $2^{16}$")
    axes[2].step(times(d)[q],(word0[q] & 65535),where="post",label="参数字 0 的低 16 位")
    axes[2].step(times(d)[q],word0[q] >> 16,where="post",label="参数字 0 的高 16 位")
    axes[2].legend(ncol=2)
    style(axes[2],"(c) 掩码写入前后的高、低位字段",ylabel="16 位字段数值")
    raw_changes=np.flatnonzero(np.diff(word0)!=0)+1
    first_change=next(n for n in raw_changes if n>=300)
    for ax in axes.values():
        ax.set_xticks(np.arange(.2,1.5,.2))
        ax.axvline((first_change-160)*.004,color="0.5",linestyle=":",linewidth=.9)
    save(fig,"parameter_atomic","参数影子写入、原子提交与掩码更新",["parameter_ram256_atomic"])


def frontend_composite():
    from academic_diagrams import frontend_composite_figure
    report = json.loads((ROOT/"reports/frontend_reuse.json").read_text())
    save_diagrams([(frontend_composite_figure, "frontend_composite", "解调反馈支路的封装与双路复用",
                    {"evidence_type": "offline_qt_composite", "source_commit": report["commit"],
                     "evidence": ["frontend_reuse.py", "reports/frontend_reuse.json"]})])


def frontend_figures():
    """Register native Qt exports without requiring Qt to rebuild the plots."""
    commit = json.loads((ROOT/"agent_offline_eval/tasks.json").read_text())["source_commit"]
    for name, title in (("frontend_demod", "可视化前端中从输入通道 A 到输出通道 A 的解调反馈支路"),
                        ("frontend_pid", "PID 参数面板的幅频响应预览与交点调节"),
                        ("frontend_fir", "FIR 低通滤波器的设计界面与幅频响应预览")):
        png = ROOT/"figures"/(name+".png")
        if not all(png.with_suffix(ext).is_file() for ext in (".png", ".svg", ".pdf")):
            raise FileNotFoundError(f"Run render_frontend.py first to export {name}")
        CATALOG.append({"id": name, "title": title, "cases": [],
                        "png_sha256": hashlib.sha256(png.read_bytes()).hexdigest(),
                        "source_commit": commit, "evidence_type": "offline_qt_preview",
                        "source": "render_frontend.py"})


def make_all(selected=None):
    configure()
    CATALOG.clear()
    WAVEFORM_LAYOUTS.clear()
    functions=(generators,cordics,dds_control,fir,iir,iir_fixed_point_study,mixer_and_linear,scaler_unwrap,pid,router,pdh,pdh_optical_loop,scalo,scalo_accuracy_convergence,parameter_ram,runtime_reconfiguration,runtime_pi_reconfiguration,pdh_wiring,boundary_figures,system_architecture,hardware_architecture,agent_gateway,research_overview,optical_workflows,frontend_figures,frontend_composite,agent_reuse,laboratory_paths,loop_sine)
    catalog = ROOT/"figures/catalog.json"
    supplement = ROOT/"figures/verification_catalog.json"
    previous = []
    if selected:
        for path in (catalog, supplement):
            if path.is_file():
                previous.extend(json.loads(path.read_text()))
    for fn in functions:
        if not selected or fn.__name__ in selected: fn()
    if selected:
        changed={entry["id"]:entry for entry in CATALOG}
        merged=[changed.pop(entry["id"],entry) for entry in previous]
        merged.extend(changed.values());CATALOG[:]=merged
    manuscript = [entry for entry in CATALOG if entry["id"] not in SUPPLEMENTARY]
    # Keep the archived plots reproducible on both partial and full gallery rebuilds.
    for entry in manuscript:
        if entry["id"] in DEFERRED_FIGURES:
            entry["deferred_to"] = DEFERRED_FILE
    verification = [entry for entry in CATALOG if entry["id"] in SUPPLEMENTARY]
    for path, entries in ((catalog, manuscript), (supplement, verification)):
        path.write_text(json.dumps(entries, ensure_ascii=False, indent=2)+"\n")
    gallery = ["# 论文图件与数据索引", "",
               "正文与暂存稿共用[插图清单](catalog.json)，供逐拍核对的其他图件列在文末。三张前端界面图由离线 Qt 控件生成。", ""]
    for entry in manuscript:
        name=entry["id"]
        if name == "frontend_fir":
            basis = "离线设计预览，见[生成脚本](../render_frontend.py)与[量化系数和预览指标](../reports/frontend_fir_design.json)。"
        elif entry.get("evidence_type") == "offline_qt_preview":
            basis = "离线界面示例，见[生成脚本](../render_frontend.py)与[单路解调反馈接线](../reports/frontend_demod_wiring.json)。"
        else:
            sources = []
            for case in entry["cases"]:
                folder = "latest_revision/results/" if case in LATEST_CASES or case == "runtime_propagation" else ""
                sources.append(f"[{case}](../{folder}reports/{case}.json)")
            basis = "对应依据："+"、".join(sources)
        if "deferred_to" in entry:
            basis = f"该图随[双光梳实验](../../{entry['deferred_to']})暂存，未列入正文。"+basis
        gallery += ["## "+entry["title"],"",f"![{entry['title']}]({name}.png)","",f"[PNG]({name}.png) · [SVG]({name}.svg) · [PDF]({name}.pdf)","",basis,""]
    gallery += ["## 补充核对图件", "", "以下图件仅供复核，数据来源见[核对清单](verification_catalog.json)。", ""]
    for entry in verification:
        name = entry["id"]
        gallery.append(f"- {entry['title']}　[PNG]({name}.png) · [SVG]({name}.svg) · [PDF]({name}.pdf)")
    (ROOT/"figures/README.md").write_text("\n".join(gallery)+"\n")
    layout_path=ROOT/"reports/waveform_layout.json"
    if WAVEFORM_LAYOUTS:
        retained=json.loads(layout_path.read_text())["figures"] if selected and layout_path.exists() else {}
        retained.update(WAVEFORM_LAYOUTS)
        layout_path.write_text(json.dumps({"passed":all(x["passed"] for x in retained.values()),
            "scope":"Layout checks cover manuscript and supplementary plots. Manuscript explanations follow each numbered figure.",
            "figure_count":len(retained),"figures":retained},ensure_ascii=False,indent=2)+"\n")
    deferred_count = sum("deferred_to" in entry for entry in manuscript)
    print(f"{len(manuscript) - deferred_count} manuscript, {deferred_count} deferred and "
          f"{len(verification)} supplementary figures in PNG, SVG and PDF")


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only",nargs="+",help="Regenerate selected function groups, keeping other exports unchanged")
    make_all(parser.parse_args().only)
