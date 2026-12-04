#!/usr/bin/env python3
"""Publication figures drawn exclusively from saved RTL CSV/VCD measurements."""

import csv
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
from scipy import signal

ROOT=Path(__file__).resolve().parent
COLORS=["#17659A","#D36A2C","#368062","#9B477E"]
CATALOG=[]


def configure():
    preferred=["Arial Unicode MS","Noto Sans CJK SC","Microsoft YaHei","SimHei","DejaVu Sans"]
    installed={f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams.update({"font.family":[x for x in preferred if x in installed],"font.size":10,"axes.titlesize":11,"axes.labelsize":10,"legend.fontsize":9,"axes.spines.top":False,"axes.spines.right":False,"axes.unicode_minus":False,"axes.prop_cycle":matplotlib.cycler(color=COLORS),"grid.alpha":.2,"lines.linewidth":1.3,"savefig.dpi":300,"pdf.fonttype":42,"svg.fonttype":"path"})


def load(name):
    with (ROOT/"data"/(name+".csv")).open() as f:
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


def style(ax,title,xlabel="时间 / μs",ylabel="幅度 / 数字码"):
    ax.set_title(title,loc="left",pad=9)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True)


def save(fig,name,title,cases):
    fig.tight_layout(pad=1.5)
    for ext in ("png","svg","pdf"):
        fig.savefig(ROOT/"figures"/(name+"."+ext),bbox_inches="tight")
        if ext=="svg":
            svg=ROOT/"figures"/(name+".svg")
            svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines())+"\n")
    plt.close(fig)
    CATALOG.append({"id":name,"title":title,"cases":cases,"png_sha256":hashlib.sha256((ROOT/"figures"/(name+".png")).read_bytes()).hexdigest()})


def spectrum(x,fs=250.0):
    x=np.asarray(x,dtype=float)
    window=np.hanning(len(x))
    z=np.abs(np.fft.rfft(x*window))/(np.sum(window)/2)
    return np.fft.rfftfreq(len(x),d=1/fs),20*np.log10(np.maximum(z/32768,1e-7))


def generators():
    d=load("generator_chain");t=times(d);q=slice(160,2100)
    fig,axes=plt.subplots(3,1,figsize=(8,8))
    for key,label in (("rtl_sine_out","正弦输出"),("rtl_cosine_out","余弦输出")):
        axes[0].plot(t[q],d[key][q],label=label)
    axes[0].legend(ncol=2,loc="upper right")
    style(axes[0],"(a) 累加器与 CORDIC 级联的正交输出")
    axes[1].plot(t[q],d["rtl_sawtooth_out"][q],label="四倍频相位经缩放及偏置")
    style(axes[1],"(b) 扫描锯齿波，幅度比例 0.5、偏置 2000")
    axes[1].legend(loc="upper right")
    axes[2].plot(t[q],d["rtl_phase_out"][q],label="常规相位")
    axes[2].plot(t[q],d["rtl_fast_phase_out"][q],alpha=.65,label="四倍频相位")
    axes[2].legend(ncol=2,loc="upper right")
    style(axes[2],"(c) 相位输出及暂停控制",ylabel="有符号相位码")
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
    fig,axes=plt.subplots(2,1,figsize=(8,6.1))
    axes[0].plot(phase/np.pi,ys,label="RTL 正弦")
    axes[0].plot(phase/np.pi,yc,label="RTL 余弦")
    axes[0].legend(ncol=2)
    style(axes[0],"(a) 全相位范围的正交幅度",xlabel="输入相位 / π")
    amp=0x7586A5/256
    axes[1].plot(phase/np.pi,ys-amp*np.sin(phase),label="正弦误差")
    axes[1].plot(phase/np.pi,yc-amp*np.cos(phase),label="余弦误差")
    axes[1].legend(ncol=2)
    style(axes[1],"(b) 对齐流水线后的数学误差",xlabel="输入相位 / π",ylabel="误差 / LSB")
    save(fig,"cordic_precision","CORDIC 正余弦输出与定点误差",["cordic_sine"])
    d=load("cordic_atan2");q=np.arange(200,1100)
    ideal=np.arctan2(d["sin_in"][q-11],d["cos_in"][q-11])*32768/np.pi
    error=(d["rtl_phase_out"][q]-ideal+32768)%65536-32768
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    axes[0].plot(times(d)[q],ideal/32768,label="数学 atan2",color="0.6",linewidth=2.7)
    axes[0].plot(times(d)[q],d["rtl_phase_out"][q]/32768,label="RTL 相位",linestyle="--")
    axes[0].legend(ncol=2)
    style(axes[0],"(a) 四象限相位重建",ylabel="输出相位 / π")
    axes[1].plot(times(d)[q],error)
    style(axes[1],"(b) 对齐流水线后的相位误差",ylabel="误差 / LSB")
    save(fig,"atan2_precision","反 CORDIC 相位解算与定点误差",["cordic_atan2"])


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
    style(axes[1],"(b) 暂停与复位输入（与图 a 同一测试）",xlabel="仿真采样时间 / μs",ylabel="逻辑电平")
    for ax in axes[:2]:
        ax.set_xlim(t[q.start],t[q.stop-1])
        ax.axvspan(t[900],t[1000],color=COLORS[0],alpha=.07)
        ax.axvspan(t[1500],t[1516],color=COLORS[1],alpha=.11)
    axes[1].text((t[900]+t[1000])/2,.52,"暂停 400 ns",ha="center",fontsize=8)
    axes[1].annotate("复位 64 ns",xy=(t[1500],1),xytext=(t[1500]-.45,.58),fontsize=8,ha="center",arrowprops={"arrowstyle":"->","color":"0.4"})
    phase=f["rtl_fast_out"][200:]
    diff=(np.diff(phase)+32768)%65536-32768
    axes[2].step(tf[201:],diff,where="post",linewidth=.8,label="反馈后的辅助相位增量")
    style(axes[2],"(c) 独立反馈测试中的辅助相位增量",xlabel="仿真采样时间 / μs",ylabel="增量 / 码·周期$^{-1}$")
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
    style(axes[1,0],"(c) 由 RTL 冲激响应计算的幅频特性",xlabel="频率 / MHz",ylabel="增益 / dB")
    d=load("fir64_multitone");q=slice(500,850)
    axes[1,1].plot(times(d)[q],d["sig_in"][q],color="0.65",linewidth=1,label="多频输入")
    axes[1,1].plot(times(d)[q],d["rtl_sig_out"][q],label="64 抽头输出")
    axes[1,1].legend()
    style(axes[1,1],"(d) 通带信号保留与高频分量抑制")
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
    style(axes[0,0],"(a) 四阶散布前瞻结构的冲激响应",xlabel="相对输入冲激的时钟周期")
    style(axes[0,1],"(b) 稳定阶跃响应")
    style(axes[1,0],"(c) 低通幅频特性与量化噪声底",xlabel="频率 / MHz",ylabel="增益 / dB")
    style(axes[1,1],"(d) 多频输入的滤波结果")
    save(fig,"iir_responses","四阶 IIR 低通的时域、频域及浮点参考比较",["iir_lowpass_impulse","iir_lowpass_step","iir_lowpass_multitone"])


def mixer_and_linear():
    d=load("mixer_tones");q=slice(300,600)
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    axes[0].plot(times(d)[q],d["sig_a_in"][q],alpha=.65,label="输入 A")
    axes[0].plot(times(d)[q],d["sig_b_in"][q],alpha=.65,label="输入 B")
    axes[0].plot(times(d)[q],d["rtl_sig_out"][q],label="混频输出")
    axes[0].legend(ncol=3)
    style(axes[0],"(a) 双音相乘与位宽截断")
    freq,mag=spectrum(d["rtl_sig_out"][512:2048])
    axes[1].plot(freq,mag)
    for f,label in ((1.953125,"差频"),(29.296875,"和频")):
        axes[1].axvline(f,color="0.6",linestyle=":",linewidth=1)
        axes[1].text(f+1,-22,label,fontsize=9)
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
    style(axes[1],"(b) 45° 线性变换后的两个分量")
    save(fig,"linear_transform","二维线性变换的输入与输出",["linear_iq"])


def scaler_unwrap():
    d=load("scaler_limit");q=slice(200,700)
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    axes[0].plot(times(d)[q],d["sig_in"][q],color="0.6",label="输入")
    axes[0].plot(times(d)[q],d["rtl_sig_out"][q],label="增益 2、偏置 1200、限幅输出")
    axes[0].legend()
    style(axes[0],"(a) 缩放、偏置与正负限幅")
    d=load("sawtooth_scaler");q=slice(200,600)
    axes[1].plot(times(d)[q],d["sig_in"][q],color="0.6",label="相位斜坡")
    axes[1].plot(times(d)[q],d["rtl_sig_out"][q],label="增益 0.5、偏置 2000")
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
    fig,axes=plt.subplots(3,2,figsize=(10,9))
    titles={"proportional":"比例响应","integral":"积分响应","derivative":"微分响应","leaky":"漏积分响应"}
    for ax,kind in zip(axes.flat,titles):
        d=load("pid_"+kind);q=slice(200,1750)
        ax.plot(times(d)[q],d["error_in"][q],color="0.65",label="误差输入")
        ax.plot(times(d)[q],d["rtl_feedback_out"][q],label="RTL 反馈输出")
        style(ax,f"({chr(97+list(titles).index(kind))}) {titles[kind]}")
        ax.legend(fontsize=8)
    d=load("pid_saturation");q=slice(200,1750)
    axes[2,0].plot(times(d)[q],d["vcd_integral"][q]/2**24,label="积分器状态")
    axes[2,0].axhline(16000,color="0.5",linestyle=":")
    axes[2,0].axhline(-16000,color="0.5",linestyle=":")
    style(axes[2,0],"(e) 从 VCD 提取的积分限幅与反向恢复",ylabel="积分项 / 输出等效码")
    axes[2,1].plot(times(d)[q],d["error_in"][q],color="0.65",label="误差输入")
    axes[2,1].plot(times(d)[q],d["rtl_feedback_out"][q],label="RTL 限幅输出")
    style(axes[2,1],"(f) 总输出限幅")
    axes[2,1].legend(fontsize=8)
    save(fig,"pid_responses","PID 各通路、漏积分及抗积分饱和响应",["pid_"+x for x in (*titles,"saturation")])


def router():
    d=load("router_switch");q=slice(350,1500);cycles=d["cycle"]
    def channel(key,index): return np.array([((int(v,16) >> (index*16)) & 65535) for v in d[key]])
    fig,axes=plt.subplots(2,1,figsize=(8,5.8))
    for index in (0,1,63):
        axes[0].plot(times(d)[q],channel("sig_in",index)[q],alpha=.65,label=f"源通道 {index}")
    axes[0].plot(times(d)[q],channel("rtl_sig_out",0)[q],color="black",linestyle="--",label="目标通道 0")
    axes[0].legend(ncol=2)
    style(axes[0],"(a) 路由源切换、保持与禁用",ylabel="无符号数据码")
    for start,end,label in ((512,768,"切换源 1"),(768,1024,"保持"),(1024,1280,"禁用"),(1280,1500,"源 63")):
        if label in ("保持","禁用"): axes[0].axvspan((start-160)*.004,(end-160)*.004,color="0.8",alpha=.3)
        axes[0].text((start-160)*.004+.04,.9,label,fontsize=9,transform=axes[0].get_xaxis_transform())
    ctrl=d["rtl_ctrl_out"]
    ctrl=np.array([int(x) & 1 for x in ctrl])
    axes[1].step(times(d)[q],ctrl[q],where="post")
    axes[1].set_xlim(times(d)[350],times(d)[430]);axes[1].set_ylim(-.1,1.2)
    style(axes[1],"(b) 独立控制总线路由，目标 0 选择源 63",ylabel="逻辑电平")
    save(fig,"router_switch","动态信号路由的切换、保持、禁用及控制通道",["router_switch"])


def pdh():
    d=load("pdh_manual");q=slice(160,1250)
    fig,axes=plt.subplots(3,1,figsize=(8,7))
    axes[0].plot(times(d)[q],d["sig_in"][q],label="扫描信号")
    axes[0].axhline(-1000,color=COLORS[1],linestyle=":",label="扫描阈值")
    axes[0].axhline(3000,color=COLORS[2],linestyle=":",label="失锁阈值")
    axes[0].legend(ncol=3)
    style(axes[0],"(a) 输入及判定阈值")
    axes[1].plot(times(d)[q],d["vcd_time_counter"][q])
    style(axes[1],"(b) 过阈持续时间计数",ylabel="时钟周期")
    for j,(key,label) in enumerate((("rtl_pid_enable","PID"),("rtl_mixer_enable","混频器"),("rtl_sawtooth_enable","扫描"))):
        axes[2].step(times(d)[q],d[key][q]+j*1.5,where="post",label=label)
    axes[2].legend(ncol=3);axes[2].set_yticks([0,1.5,3],["PID","混频器","扫描"])
    style(axes[2],"(c) 扫描、锁定和失锁退出的控制交接",ylabel="控制电平（低有效）")
    save(fig,"pdh_manual","PDH 手动扫描、锁定与失锁退出的 RTL 波形",["pdh_manual"])
    d=load("pdh_auto");q=slice(160,11000)
    fig,axes=plt.subplots(3,1,figsize=(8,8))
    axes[0].plot(times(d)[q],d["sig_in"][q],label="共振扫描测试激励",linewidth=1)
    axes[0].plot(times(d)[q],d["vcd_auto_scan_threshold"][q],label="自动扫描阈值")
    axes[0].plot(times(d)[q],d["vcd_auto_lock_threshold"][q],label="自动锁定阈值")
    axes[0].legend(ncol=2,loc="upper right")
    axes[0].set_ylim(-16000,22000)
    style(axes[0],"(a) 周期扫描输入与自动幅度标定")
    axes[1].plot(times(d)[q],d["vcd_scan_duration"][q],label="扫描时间门限")
    axes[1].plot(times(d)[q],d["vcd_lock_duration"][q],label="失锁时间门限")
    axes[1].legend(ncol=2)
    style(axes[1],"(b) 从 VCD 提取的自动时间标定",ylabel="时钟周期")
    for j,(key,label) in enumerate((("rtl_pid_enable","PID"),("rtl_mixer_enable","混频器"),("rtl_sawtooth_enable","扫描"))):
        axes[2].step(times(d)[q],d[key][q]+j*1.5,where="post",label=label)
    axes[2].set_yticks([0,1.5,3],["PID","混频器","扫描"])
    axes[2].legend(ncol=3)
    style(axes[2],"(c) 自动标定后的锁定交接",ylabel="控制电平（低有效）")
    save(fig,"pdh_auto","PDH 自动幅度、时间标定与锁定控制波形",["pdh_auto"])


def scalo():
    d=load("scalo_calibration");q=slice(160,2200)
    fig,axes=plt.subplots(3,1,figsize=(8,7.8))
    axes[0].plot(times(d)[q],d["vcd_phase_diff"][q],label="单周期相位差",alpha=.6)
    axes[0].plot(times(d)[q],d["vcd_window_sum"][q]/256,label="滑动窗累加值 / 256")
    axes[0].set_ylim(-240,0);axes[0].legend(ncol=2)
    style(axes[0],"(a) 带确定性扰动的频差估计",ylabel="相位增量码")
    axes[1].step(times(d)[q],d["rtl_phase_out"][q],where="post")
    style(axes[1],"(b) 锁定触发后的偏置更新与清零",ylabel="本振修正码")
    axes[2].plot(times(d)[q],d["vcd_calibrating_counter"][q],label="校准传播计数")
    twin=axes[2].twinx()
    twin.step(times(d)[q],d["rtl_pid_reset_out"][q],where="post",color=COLORS[1],label="PID 复位")
    twin.set_ylim(-.1,1.7);twin.set_ylabel("PID 复位电平")
    lines=axes[2].lines+twin.lines;axes[2].legend(lines,[x.get_label() for x in lines],ncol=2)
    style(axes[2],"(c) 128 周期传播等待与 PID 使能交接",ylabel="时钟周期")
    save(fig,"scalo_calibration","SCALO 相位差分、滑动窗估计与本振校准",["scalo_calibration"])


def parameter_ram():
    d=load("parameter_ram256_atomic");q=slice(180,520)
    raw=[int(x,16) for x in d["rtl_ram_data_out"]]
    word0=np.array([x & 0xFFFFFFFF for x in raw])
    word1=np.array([(x >> 32) & 0xFFFFFFFF for x in raw])
    fig,axes=plt.subplots(3,1,figsize=(8,8))
    axes[0].step(times(d)[q],d["wen_in"][q],where="post",label="影子写入使能")
    axes[0].step(times(d)[q],d["wval_in"][q]+1.5,where="post",label="原子提交")
    axes[0].set_yticks([0,1.5],["写入","提交"]);axes[0].set_ylim(-.1,3)
    axes[0].legend(ncol=2)
    style(axes[0],"(a) 两个参数字分次写入后统一提交",ylabel="控制电平")
    axes[1].step(times(d)[q],word0[q]/65536,where="post",label="有效参数字 0")
    axes[1].step(times(d)[q],word1[q]/65536,where="post",label="有效参数字 1")
    axes[1].legend(ncol=2)
    style(axes[1],"(b) 两个有效参数字在提交后同时生效",ylabel="参数字 / $2^{16}$")
    axes[2].step(times(d)[q],(word0[q] & 65535),where="post",label="参数字 0 的低 16 位")
    axes[2].step(times(d)[q],word0[q] >> 16,where="post",label="参数字 0 的高 16 位")
    axes[2].legend(ncol=1)
    style(axes[2],"(c) 第二次提交仅更新掩码覆盖的低 16 位",ylabel="16 位字段数值")
    for ax in axes: ax.axvline((302-160)*.004,color="0.5",linestyle=":")
    save(fig,"parameter_atomic","参数影子写入、原子提交与掩码更新",["parameter_ram256_atomic"])


def make_all():
    configure()
    CATALOG.clear()
    for fn in (generators,cordics,dds_control,fir,iir,mixer_and_linear,scaler_unwrap,pid,router,pdh,scalo,parameter_ram): fn()
    (ROOT/"figures/catalog.json").write_text(json.dumps(CATALOG,ensure_ascii=False,indent=2)+"\n")
    gallery=["# 仿真波形图索引","","图片均来自归档的 RTL 仿真数据，矢量版本可用于论文排版。",""]
    for entry in CATALOG:
        name=entry["id"]
        gallery += ["## "+entry["title"],"",f"![{entry['title']}]({name}.png)","",f"[PNG]({name}.png) · [SVG]({name}.svg) · [PDF]({name}.pdf)","","对应测试："+"、".join(f"[{c}](../reports/{c}.json)" for c in entry["cases"]),""]
    (ROOT/"figures/README.md").write_text("\n".join(gallery))
    print(f"Wrote {len(CATALOG)} figures in PNG, SVG and PDF")


if __name__=="__main__": make_all()
