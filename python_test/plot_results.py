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
    style(axes[1,0],"(c) 有限长冲激响应与参考幅频对比",xlabel="频率 / MHz",ylabel="增益 / dB")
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
    style(axes[2],"(c) 状态机控制端口（各轨道 0/1，0 为使能）",xlabel="仿真采样时间 / μs",ylabel="控制电平")
    for ax in axes: ax.set_xlim(t[q.start],t[q.stop-1])
    save(fig,"pdh_manual","PDH 手动模式的持续判定与控制交接",["pdh_manual"])

    d=load("pdh_auto");q=slice(160,10500);t=d["time_ns"]/1000
    ev=events()
    (ROOT/"reports/pdh_events.json").write_text(json.dumps(ev,ensure_ascii=False,indent=2)+"\n")
    fig,axes=plt.subplots(4,1,figsize=(8.4,9),sharex=True)
    axes[0].step(t[q],d["sig_in"][q],where="post",label="判定输入（仿真激励）",linewidth=.9)
    axes[0].plot(t[q],d["vcd_auto_scan_threshold"][q],label="捕获阈值",linestyle="--")
    axes[0].plot(t[q],d["vcd_auto_lock_threshold"][q],label="失锁阈值",linestyle=":")
    axes[0].legend(ncol=3,fontsize=8)
    style(axes[0],"(a) 判定输入与幅度标定阈值",xlabel="仿真采样时间 / μs")
    axes[1].step(t[q],d["saw_input"][q],where="post",label="saw_input：实际回扫检测输入",linewidth=.9)
    jumps=np.flatnonzero(d["vcd_sawtooth_jump"]==1)
    jumps=jumps[(jumps>=q.start)&(jumps<q.stop)]
    axes[1].scatter(t[jumps],d["saw_input"][jumps],marker="v",s=23,color=COLORS[1],label="RTL 检出的扫描边界",zorder=4)
    axes[1].legend(ncol=2,fontsize=8)
    style(axes[1],"(b) 扫描输入与回扫事件",xlabel="仿真采样时间 / μs",ylabel="有符号相位码")
    axes[2].step(t[q],d["vcd_scan_duration"][q],where="post",label="捕获门限：400 周期")
    axes[2].step(t[q],d["vcd_lock_duration"][q],where="post",label="失锁门限：3200 周期")
    axes[2].legend(ncol=2,loc="upper left",fontsize=8)
    style(axes[2],"(c) 时间标定结果",xlabel="仿真采样时间 / μs",ylabel="时钟周期")
    for j,(key,label) in enumerate(controls):
        axes[3].step(t[q],d[key][q]+j*1.5,where="post",label=label)
    axes[3].legend(ncol=3,loc="upper left",fontsize=8)
    axes[3].set_yticks([0,1,1.5,2.5,3,4],["0","1","0","1","0","1"])
    style(axes[3],"(d) PID 接管与扫描保持的控制交接",xlabel="仿真采样时间 / μs",ylabel="控制电平")
    for key,color in (("time_calibration_done",COLORS[2]),("pid_takeover",COLORS[3])):
        when=ev["events"][key]["time_ns"]/1000
        for ax in axes: ax.axvline(when,color=color,linestyle="--",linewidth=.8,alpha=.7)
    done=ev["events"]["time_calibration_done"]["time_ns"]/1000
    take=ev["events"]["pid_takeover"]["time_ns"]/1000
    axes[2].annotate(f"时间标定完成\n{done:.3f} μs",xy=(done,3200),xytext=(done-8,2000),fontsize=8,color=COLORS[2],arrowprops={"arrowstyle":"->","color":COLORS[2]})
    axes[3].annotate(f"PID 接管\n{take:.3f} μs",xy=(take,0),xytext=(take-8,.35),fontsize=8,color=COLORS[3],arrowprops={"arrowstyle":"->","color":COLORS[3]})
    for ax in axes: ax.set_xlim(t[q.start],t[q.stop-1])
    save(fig,"pdh_auto","PDH 自动标定、实际扫描输入与 PID 接管",["pdh_auto","pdh_events"])
    CATALOG[-1]["time_basis"]="original_simulation_sample_time_ns"


def runtime_reconfiguration():
    d=load("runtime_aba");r=json.loads((ROOT/"reports/runtime_aba.json").read_text())
    t=d["time_ns"]/1000;q=slice(300,1700)
    fig,axes=plt.subplots(5,1,figsize=(8.5,11.5),gridspec_kw={"height_ratios":[2,1,1,1.6,2]})
    axes[0].plot(t[q],d["rtl_fir"][q],label="持续运行的 FIR 分支",color=".7",linewidth=.8)
    axes[0].plot(t[q],d["rtl_iir"][q],label="持续运行的 IIR 分支",color=COLORS[2],alpha=.5,linewidth=.8)
    axes[0].plot(t[q],d["rtl_monitor"][q],label="路由后的 PID 输出",color=COLORS[0],linewidth=1)
    first,last=[e["router_effective_cycle"] for e in r["events"]]
    axes[0].axvspan(t[first],t[last],color=COLORS[1],alpha=.1)
    axes[0].legend(ncol=3,fontsize=8,loc="lower left")
    for x,label in ((t[450],"A：FIR → PID"),(t[880],"B：IIR → PID"),(t[1430],"A：FIR → PID")):
        axes[0].text(x,10500,label,ha="center",fontsize=9)
    style(axes[0],"(a) 同一固定 RTL 设计中的运行时往返切换",xlabel="仿真采样时间 / μs")
    axes[0].set_xlim(t[q.start],t[q.stop-1]);axes[0].set_ylim(-13000,13000)
    z=slice(594,640)
    sel=np.array([(int(x)>>16)&63 for x in d["rtl_route_word"]])
    axes[1].step(t[z],sel[z],where="post",label="有效配置字：1=FIR，2=IIR（622）")
    axes[1].set_yticks([1,2]);axes[1].set_ylim(.8,2.4)
    axes[1].legend(loc="upper left",fontsize=8)
    style(axes[1],"(b1) 提交后 8 ns：配置字生效",xlabel="仿真采样时间 / μs",ylabel="源编号")
    axes[2].step(t[z],d["wval_in"][z],where="post",label="提交（620）",color=COLORS[1])
    axes[2].step(t[z],d["rtl_control_marker"][z],where="post",label="布尔路由标记（624）",color=COLORS[2])
    axes[2].set_ylim(-.1,1.55);axes[2].set_yticks([0,1]);axes[2].legend(ncol=2,fontsize=8,loc="upper left")
    style(axes[2],"(b2) 提交后 16 ns：独立标记到达控制端口",xlabel="仿真采样时间 / μs",ylabel="逻辑电平")
    axes[3].step(t[z],np.roll(d["rtl_fir"],1)[z],where="post",label="FIR 源（对齐路由一级）",color=".6",alpha=.7)
    axes[3].step(t[z],np.roll(d["rtl_iir"],1)[z],where="post",label="IIR 源（对齐路由一级）",color=COLORS[2],alpha=.7)
    axes[3].step(t[z],d["rtl_pid_input"][z],where="post",label="实际 PID 输入（624）",color=COLORS[0])
    for cycle,label in ((624,"输入 16 ns"),(628,"PID 输出 32 ns"),(629,"监测口 36 ns")):
        axes[3].axvline(t[cycle],linestyle=":",color=".45",linewidth=.7)
        axes[3].text(t[cycle]+.001,1.02 if cycle!=628 else 1.17,label,transform=axes[3].get_xaxis_transform(),fontsize=8)
    axes[3].legend(ncol=1,fontsize=8,loc="lower left")
    style(axes[3],"(b3) 实际数据与寄存传播",xlabel="仿真采样时间 / μs")
    for axis in axes[1:4]: axis.set_xlim(t[z.start],t[z.stop-1])
    idx=np.arange(384,512);local=(idx-384)*4
    axes[4].step(local,d["rtl_monitor"][idx],where="post",label="切换前 A")
    axes[4].step(local,d["rtl_monitor"][idx+1024],where="post",linestyle="--",label="切回后 A（周期对齐）")
    axes[4].legend(ncol=2,fontsize=8,loc="lower left")
    axes[4].set_ylim(-13000,12000)
    axes[4].text(.98,.08,f"128 点对齐窗口最大差值：{r['A_return_max_error_lsb']} LSB",ha="right",va="bottom",transform=axes[4].transAxes,fontsize=9,bbox={"facecolor":"white","edgecolor":"none","alpha":.85})
    style(axes[4],"(c) 周期激励下 A 构型的返回一致性",xlabel="窗口内相对时间 / ns")
    save(fig,"runtime_aba","固定 RTL 中 A→B→A 拓扑切换与配置回读",["runtime_aba","runtime_propagation"])


def boundary_figures():
    d=load("pdh_restart_retained");fresh=load("pdh_restart_fresh");reset=load("pdh_restart_reset")
    t=d["time_ns"]/1000;q=slice(9000,23000)
    params=json.loads((ROOT/"vectors/pdh_restart_retained_parameters.json").read_text())
    command=np.array([int(params[str(int(i))],16)&3 for i in d["parameter_id"]])
    fig,axes=plt.subplots(3,1,figsize=(8.5,7.5),sharex=True)
    axes[0].step(t[q],command[q],where="post",label="自动命令：10 / 撤销：00")
    axes[0].step(t[q],d["vcd_measurement_done"][q],where="post",label="本轮时间标定完成")
    axes[0].legend(ncol=2,fontsize=8)
    style(axes[0],"(a) 第一轮撤销与第二轮命令边沿",xlabel="采样时间 / μs",ylabel="命令 / 标记")
    axes[1].step(t[q],d["vcd_scan_duration"][q],where="post",label="保留参数：400 周期")
    axes[1].step(t[q],reset["vcd_scan_duration"][q],where="post",label="复位后重新标定",linestyle="--")
    axes[1].legend(ncol=2,fontsize=8)
    style(axes[1],"(b) 旧时间门限保留与复位对照",xlabel="采样时间 / μs",ylabel="捕获门限 / 周期")
    for data,label in ((d,"保留旧门限"),(fresh,"首次启动：450 周期"),(reset,"复位后重启：450 周期")):
        axes[2].step(t[q],1-data["rtl_pid_enable"][q],where="post",label=label)
    axes[2].legend(fontsize=8,loc="upper left");axes[2].set_ylim(-.1,1.6)
    style(axes[2],"(c) 第二轮标定标记为零时的反馈使能",xlabel="采样时间 / μs",ylabel="反馈使能（1=有效）")
    save(fig,"pdh_restart_boundary","PDH 二次启动的旧门限保留及复位对照",["pdh_restart_retained","pdh_restart_fresh","pdh_restart_reset"])
    early=load("scalo_cancel_early");late=load("scalo_cancel_locking");q=slice(680,950)
    fig,axes=plt.subplots(2,1,figsize=(8.5,5.7),sharex=True)
    for d,label in ((early,"校准阶段撤销（710）"),(late,"LOCKING 阶段撤销（900）")):
        name="scalo_cancel_early" if d is early else "scalo_cancel_locking"
        p=json.loads((ROOT/"vectors"/(name+"_parameters.json")).read_text())
        cmd=np.array([int(p[str(int(i))],16)&1 for i in d["parameter_id"]])
        axes[0].step(d["cycle"][q],cmd[q],where="post",label=label)
        axes[1].step(d["cycle"][q],d["rtl_pid_reset_out"][q],where="post",label=label)
    for a in axes: a.legend(fontsize=8);a.set_ylim(-.1,1.5)
    axes[1].axvline(829,color=".4",linestyle=":")
    axes[1].text(832,.5,"829：反馈释放\n距偏置更新 129 周期",fontsize=9)
    style(axes[0],"(a) 两组锁定命令",xlabel="时钟周期",ylabel="命令电平")
    style(axes[1],"(b) 相同校准完成时刻与不同撤销结果",xlabel="时钟周期",ylabel="PID 复位（1=有效）")
    save(fig,"scalo_cancel_boundary","SCALO 校准中撤销与锁定后撤销的差异",["scalo_cancel_early","scalo_cancel_locking"])
    with (ROOT/"data/iir_pole_sweep.csv").open() as f: poles=list(csv.DictReader(f))
    fig,axes=plt.subplots(2,2,figsize=(10,7.6))
    for branch in (1,2):
        pp=[p for p in poles if int(p["branch"])==branch]
        axes[0,0].semilogx([float(p["cutoff_hz"]) for p in pp],[float(p["maximum_pole_modulus"]) for p in pp],label=f"并联支路 {branch}")
    axes[0,0].axhline(1,color=".4",linestyle=":");axes[0,0].legend(fontsize=8)
    style(axes[0,0],"(a) 截止频率与量化后最大极点模",xlabel="截止频率 / Hz",ylabel="最大极点模")
    axes[0,0].text(.04,.08,"1 kHz：两支路 D(1)=0，存在单位根",transform=axes[0,0].transAxes,fontsize=8)
    for index,fc in enumerate((1000,10_000_000)):
        d=load(f"iir_long_{fc}");stride=max(1,len(d["cycle"])//2500);z=slice(0,None,stride);t=d["time_ns"]/1e6
        ax=axes[1,index]
        for key,label in (("vcd_branch1_y0","支路 1 递归状态"),("vcd_branch2_y0","支路 2 递归状态")):
            ax.plot(t[z],d[key][z]/2048,label=label)
        ax.plot(t[z],d["rtl_sig_out"][z],linestyle="--",label="16 位输出",alpha=.8)
        ax.plot(t[z],d["sig_in"][z],color=".65",linewidth=.7,label="阶跃 / 零输入")
        ax.legend(fontsize=7)
        frequency="1 kHz" if index==0 else "10 MHz"
        style(ax,f"({'c' if index==0 else 'd'}) {frequency}：长阶跃及零输入",xlabel="采样时间 / ms",ylabel="等效输出码（状态 / 2048）")
    d=load("iir_unitroot_seeded");z=slice(4096,None,32)
    axes[0,1].plot(d["time_ns"][z]/1e6,d["vcd_branch1_y0"][z],label="支路 1")
    axes[0,1].plot(d["time_ns"][z]/1e6,d["vcd_branch2_y0"][z],label="支路 2")
    axes[0,1].legend(fontsize=8)
    style(axes[0,1],"(b) 激励后切入 1 kHz 配置：零输入递归状态",xlabel="采样时间 / ms",ylabel="递归状态 / 整数码")
    save(fig,"iir_stability_boundary","IIR 量化极点与长阶跃、零输入状态",["iir_pole_sweep","iir_long_1000","iir_long_10000000","iir_unitroot_seeded"])


def system_architecture():
    from matplotlib.patches import FancyBboxPatch
    fig,ax=plt.subplots(figsize=(10,6));ax.set_xlim(0,10);ax.set_ylim(0,6);ax.axis("off")
    def box(x,y,w,h,label,color):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=.05",facecolor=color,edgecolor=".35",linewidth=.8))
        ax.text(x+w/2,y+h/2,label,ha="center",va="center",fontsize=10)
    def arrow(a,b,label="",color=".25",dashed=False):
        ax.annotate("",xy=b,xytext=a,arrowprops={"arrowstyle":"->","color":color,"linestyle":"--" if dashed else "-","lw":1.4})
        if label: ax.text((a[0]+b[0])/2,(a[1]+b[1])/2+.13,label,ha="center",fontsize=9,color=color)
    box(.3,4.8,2.4,.8,"用户意图 / 实验任务", "#f6e8d9")
    box(3.5,4.8,2.6,.8,"Agent：查询、规划\n受限工具与错误反馈", "#f6e8d9")
    box(7,4.8,2.7,.8,"模块扩展设计\n生成 → 验证 → 封装", "#f6e8d9")
    arrow((2.7,5.2),(3.5,5.2));arrow((6.1,5.2),(7,5.2))
    box(.3,3,3.4,.95,"Qt：画布、物理量定标\n配置状态与执行结果分层", "#e3edf6")
    box(5.5,3,4.2,.95,"配置 RAM 与状态寄存器\n影子写入、统一提交、回读", "#e3edf6")
    arrow((4.6,4.8),(2,3.95),"工具调用",COLORS[1],True)
    arrow((3.7,3.62),(5.5,3.62),"命令提交",COLORS[0],True)
    arrow((5.5,3.22),(3.7,3.22),"协议应答 / 寄存器回读",COLORS[0],True)
    box(.3,1.2,1.35,.9,"ADC\n观测采样", "#e1f0e6")
    box(2.35,1.2,4.6,.9,"FPGA 实时反馈（第二章）\n数据 / 布尔路由、运算与应用状态机", "#e1f0e6")
    box(7.65,1.2,2.05,.9,"DAC / 执行器\n校正输出", "#e1f0e6")
    arrow((1.65,1.65),(2.35,1.65));arrow((6.95,1.65),(7.65,1.65))
    arrow((7.6,3),(6.3,2.1),"参数 / 状态接口",COLORS[0],True)
    box(2.35,.05,4.6,.6,"被控光学系统：激光、参考腔或拍频链", "#e1f0e6")
    ax.plot([8.7,8.7,6.95],[1.2,.35,.35],color=COLORS[2]);arrow((6.95,.35),(6.65,.35),color=COLORS[2])
    ax.plot([2.35,.95,.95],[.35,.35,1.2],color=COLORS[2]);arrow((.95,.9),(.95,1.2),color=COLORS[2])
    ax.text(.35,2.5,"配置与 Agent 路径不参与逐采样实时反馈；物理性能按第五章测量口径评价。",fontsize=10)
    ax.set_title("系统总图：实时反馈、Qt 配置回读与 Agent 工具调用",fontsize=13,pad=12)
    report={"type":"source-based architecture diagram","realtime":"ADC -> FPGA route/compute/state -> DAC -> optical plant",
            "configuration":"Qt -> protocol -> parameter RAM; reply/readback -> Qt",
            "agent":"Constrained canvas tools, outside the real-time feedback loop",
            "sources":["paper_audit/sources/env.py","paper_audit/sources/qt_ui_mainwindow.py","paper_audit/sources/code_generator.py"]}
    (ROOT/"reports/system_architecture.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    save(fig,"system_architecture","系统实时反馈、上位机配置回读与智能体工具调用",["system_architecture"])


def pdh_wiring():
    from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
    from audit_pdh import configuration
    audit=configuration()
    (ROOT/"reports/pdh_configuration.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2)+"\n")
    fig,ax=plt.subplots(figsize=(13.2,7.1));ax.set_xlim(-.2,17.5);ax.set_ylim(-2,8.3);ax.axis("off")
    blue,orange,green,purple=COLORS
    def box(x,y,text,width=1.55,height=.85,color=blue):
        ax.add_patch(FancyBboxPatch((x-width/2,y-height/2),width,height,boxstyle="round,pad=0.06",facecolor="white",edgecolor=color,linewidth=1.4,zorder=4))
        ax.text(x,y,text,ha="center",va="center",fontsize=9,zorder=5)
    def line(points,color=blue,dashed=False,label=None,where=None):
        for a,b in zip(points[:-2],points[1:-1]): ax.plot([a[0],b[0]],[a[1],b[1]],color=color,linewidth=1.4,linestyle="--" if dashed else "-",zorder=2)
        ax.add_patch(FancyArrowPatch(points[-2],points[-1],arrowstyle="-|>",mutation_scale=10,linewidth=1.4,color=color,linestyle="--" if dashed else "-",zorder=3))
        if label: ax.text(*where,label,color=color,fontsize=8,ha="center",va="bottom",bbox={"facecolor":"white","edgecolor":"none","pad":1},zorder=6)
    ax.text(0,8,"(a) 归档配置中的实际接线：数据路由 13 条，控制路由 2 条",fontsize=12,weight="bold")
    for x,y,text,c in ((1,7,"ACCM\n调制相位",purple),(4,7,"CORDIC\n正弦参考",purple),(7,7,"OUTPUT_C\nEOM 驱动",purple),
        (1,4.7,"INPUT_C\n探测器采样",blue),(4,4.7,"MIXER\n同步解调",blue),(6.5,4.7,"FIR\n误差低通",blue),
        (9,4.7,"PID\n反馈校正",blue),(11.5,4.7,"LTRN\n0.5(PID+扫描)",orange),(14,4.7,"SCALER\n增益/偏置/限幅",orange),
        (16.5,4.7,"OUTPUT_B\n执行器驱动",orange),(4,2.1,"FIR2\n功率低通",green),(7.8,2.1,"PDH FSM\n捕获/交接",green),
        (11.5,.8,"ACC2\n独立扫描相位",orange)):
        box(x,y,text,color=c)
    line([(1.82,7),(3.17,7)],purple)
    line([(4.82,7),(6.17,7)],purple)
    line([(4,6.51),(4,5.19)],purple,label="同一调制参考",where=(5.1,5.9))
    for a,b,c in ((1,4,blue),(4,6.5,blue),(6.5,9,blue),(9,11.5,blue),(11.5,14,orange),(14,16.5,orange)):
        line([(a+.82,4.7),(b-.82,4.7)],c)
    line([(1,4.21),(1,2.1),(3.17,2.1)],green,label="判定功率支路",where=(1.8,2.5))
    line([(4.82,2.1),(6.97,2.1)],green,label="sig_in",where=(5.85,2.2))
    line([(11.5,1.29),(11.5,4.21)],orange,label="扫描 + 保持值",where=(12.5,3.0))
    line([(10.67,.8),(7.8,.8),(7.8,1.61)],orange,label="saw_input",where=(8.9,.9))
    line([(7.8,2.59),(7.8,3.55),(9,3.55),(9,4.21)],green,True,label="PID_RESET",where=(8.5,3.6))
    line([(8.62,2.1),(10,2.1),(10,.45),(10.67,.45)],green,True,label="ACC2_PAUSE",where=(9.6,2.25))
    ax.text(13.7,1.2,"实线：数据信号\n虚线：复位/暂停控制\n混频器控制输出未接入本配置",fontsize=9,ha="center",va="center",bbox={"facecolor":"#f4f6f8","edgecolor":"none","pad":6})
    ax.text(0,-.3,"(b) 状态交接所依赖的观测量",fontsize=11,weight="bold")
    steps=[("手动启动：00 → 01","命令边沿 + 功率阈值\n连续计数"),("自动启动：00 → 10","命令边沿 + 扫描边界\n幅度与时间标定"),("进入锁定","解除 PID 复位\n暂停 ACC2 扫描"),("失锁退出","功率阈值 + 持续计数\n再次捕获须重发启动边沿")]
    for i,(title,desc) in enumerate(steps):
        x=2.0+i*4.3
        box(x,-1.25,title+"\n"+desc,width=3.9,height=1.02,color=green if i<2 else orange)
    save(fig,"pdh_wiring","PDH 配置的功率判定、解调误差与执行器路径",["pdh_configuration"])
    CATALOG[-1]["evidence_type"]="archived_source_configuration"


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


def make_all(selected=None):
    configure()
    CATALOG.clear()
    functions=(generators,cordics,dds_control,fir,iir,mixer_and_linear,scaler_unwrap,pid,router,pdh,scalo,parameter_ram,runtime_reconfiguration,pdh_wiring,boundary_figures,system_architecture)
    previous=json.loads((ROOT/"figures/catalog.json").read_text()) if selected else []
    for fn in functions:
        if not selected or fn.__name__ in selected: fn()
    if selected:
        changed={entry["id"]:entry for entry in CATALOG}
        merged=[changed.pop(entry["id"],entry) for entry in previous]
        merged.extend(changed.values());CATALOG[:]=merged
    (ROOT/"figures/catalog.json").write_text(json.dumps(CATALOG,ensure_ascii=False,indent=2)+"\n")
    gallery=["# 论文图件与数据索引","","波形来自归档 RTL 数据；PDH 接线图来自归档配置。各图提供可用于论文排版的矢量版本。",""]
    for entry in CATALOG:
        name=entry["id"]
        gallery += ["## "+entry["title"],"",f"![{entry['title']}]({name}.png)","",f"[PNG]({name}.png) · [SVG]({name}.svg) · [PDF]({name}.pdf)","","对应依据："+"、".join(f"[{c}](../reports/{c}.json)" for c in entry["cases"]),""]
    (ROOT/"figures/README.md").write_text("\n".join(gallery))
    print(f"Catalog contains {len(CATALOG)} figures in PNG, SVG and PDF")


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only",nargs="+",help="Regenerate selected function groups, keeping other exports unchanged")
    make_all(parser.parse_args().only)
