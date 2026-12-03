"""Deterministic stimuli and parameter sets, independent of model outputs."""

from dataclasses import dataclass, field as dcfield
from pathlib import Path
import sys

import numpy as np
from scipy import signal

from models.fixed import registers, unsigned as u


@dataclass
class Spec:
    param_bits: int
    inputs: dict
    outputs: dict


SPECS = {
    "accumulator": Spec(256, {"error_in":16,"bias_in":16,"pause_in":1,"lf_reset_in":1,"auto_reset_in":1}, {"acc_out":16,"fast_out":16}),
    "trigonometric": Spec(0, {"phase_in":16}, {"sin_out":16,"cos_out":16}),
    "inv_trigonometric": Spec(0, {"sin_in":16,"cos_in":16}, {"phase_out":16}),
    "mixer": Spec(0, {"sig_a_in":16,"sig_b_in":16}, {"sig_out":16}),
    "scaler": Spec(256, {"sig_in":16}, {"sig_out":16}),
    "linear_transformer": Spec(128, {"sig_a_in":16,"sig_b_in":16}, {"sig_a_out":16,"sig_b_out":16}),
    "unwrapper": Spec(64, {"sig_in":16,"auto_reset_in":1}, {"sig_out":16}),
    "fir_filter": Spec(4096, {"sig_in":16}, {"sig_out":16}),
    "iir_filter": Spec(1024, {"sig_in":16}, {"sig_out":16}),
    "pid_controller": Spec(256, {"error_in":16,"auto_reset_in":1}, {"feedback_out":16}),
    "signal_router": Spec(1024, {"sig_in":1024,"ctrl_in":64}, {"sig_out":1024,"ctrl_out":64}),
    "pdh_state_machine": Spec(256, {"sig_in":16,"saw_input":16}, {"pid_enable":1,"mixer_enable":1,"sawtooth_enable":1}),
    "SCALO_state_machine": Spec(64, {"phase_in":16}, {"phase_out":16,"pid_reset_out":1}),
    "generator_chain": Spec(512, {"pause_in":1}, {"phase_out":16,"fast_phase_out":16,"sine_out":16,"cosine_out":16,"sawtooth_out":16}),
}
for _bits in (64,128,256,512,1024,2048,4096):
    SPECS[f"parameter_ram_{_bits}"]=Spec(0,{"wdata_in":32,"waddr_in":7,"wmask_in":32,"wval_in":1,"wen_in":1,"raddr_in":7,"ren_in":1},{"rdata_out":32,"rval_out":1,"ram_data_out":_bits})
SPECS["parameter_ram_0"]=Spec(0,{"wdata_in":32,"waddr_in":7,"wmask_in":32,"wval_in":1,"wen_in":1,"raddr_in":7,"ren_in":1},{"rdata_out":32,"rval_out":1})


@dataclass
class Case:
    name: str
    core: str
    rows: list
    description: str
    mode: str = "buf_none"
    valid_from: int = 160
    meta: dict = dcfield(default_factory=dict)


def reset(n):
    # The accumulator feedback pipeline has no reset assignment. First clock it
    # with valid zero inputs, then reset phase/state after the pipeline settles.
    return int(n < 16 or 64 <= n < 128)


def rows(core, n, inputs, param=0, rst=reset):
    spec = SPECS[core]
    out = []
    for i in range(n):
        r = {"rst": int(rst(i)), "param": int(param(i) if callable(param) else param)}
        vals = inputs(i)
        r.update({key: u(vals.get(key, 0), width) for key, width in spec.inputs.items()})
        out.append(r)
    return out


def fir_parameters(taps, cutoff=0.06):
    h = signal.firwin(taps, cutoff, fs=1.0)
    normalized = h / np.max(np.abs(h)) * (1-2**-23)
    q = np.rint(normalized * 2**23).astype(np.int64)
    scale = float(np.max(np.abs(h)) / (1-2**-23))
    words = {i:int(x) for i,x in enumerate(q)}
    words.update({64:round(scale*2**18),65:round(scale*2**17),66:round(scale*2**16),67:taps-1})
    return registers(words), q.tolist(), h.tolist()


def iir_parameters():
    # Stable look-ahead recurrence y[n] = .25*x[n] + .75*y[n-4].
    # Use both parallel branches with .125*x, so their DC sum is unity.
    words = {0:2**21,9:3*2**23,11:2**21,20:3*2**23}
    return registers(words)


def iir_lowpass_parameters():
    # Reuse the project's archived coefficient designer without changing it.
    original=Path(__file__).parent/"rtl"/"python control"
    sys.path.insert(0,str(original))
    try:
        from IIR import get_IIR_parameters
        b0,a0,b1,a1=get_IIR_parameters("butter",0.04,1.0)
    finally:
        sys.path.remove(str(original))
    words={}
    branches=[]
    for branch,(b,a) in enumerate(((b0,a0),(b1,a1))):
        qb=np.rint(b*2**24).astype(np.int64)
        qa=np.rint(a[[4,8]]*2**25).astype(np.int64)
        assert np.all(np.abs(qb)<2**26) and np.all(np.abs(qa)<2**26)
        words.update({branch*11+i:int(v) for i,v in enumerate(qb)})
        words.update({branch*11+9+i:int(v) for i,v in enumerate(qa)})
        den=[1,0,0,0,-float(qa[0])/2**25,0,0,0,-float(qa[1])/2**25]
        branches.append({"b":(qb/2**24).tolist(),"a":den})
    return registers(words),branches


def all_cases():
    cases = []
    n = 2304
    sinus = lambda i, f=.015625, a=20000: int(round(a*np.sin(2*np.pi*f*max(0,i-160))))
    cases.append(Case("cordic_sine", "trigonometric", rows("trigonometric", n, lambda i:{"phase_in":(i-160)*256}), "全相位范围的正弦、余弦连续输出", meta={"phase_step":256}))
    cases.append(Case("cordic_full_scale", "trigonometric", rows("trigonometric", 160+65536+32, lambda i:{"phase_in":i-160}), "穷举全部 65536 个相位输入码", meta={"phase_step":1,"exhaustive_codes":65536}))
    phase = lambda i: int(round(24000*np.sin(2*np.pi*i/257)))
    cases.append(Case("cordic_atan2", "inv_trigonometric", rows("inv_trigonometric", n, lambda i:{"sin_in":round(22000*np.sin(phase(i)*np.pi/32768)),"cos_in":round(22000*np.cos(phase(i)*np.pi/32768))}), "四象限相位重建与定点误差"))
    p = registers({0:0,1:2**24,2:4,4:0,5:0,7:1})  # 2^56 / 2^64 * 250 MHz
    cases.append(Case("dds_phase", "accumulator", rows("accumulator", n, lambda i:{"pause_in":int(900<=i<1000),"auto_reset_in":int(1500<=i<1516)}, p), "64 位 DDS 相位、四倍频输出、暂停和自动复位", meta={"frequency_hz":250e6/256,"divisor":4}))
    feedback = registers({0:0,1:2**22,2:8,4:2**16,5:2**24,7:1})
    cases.append(Case("dds_feedback", "accumulator", rows("accumulator", n, lambda i:{"error_in":0 if i<300 else 3 if i<900 else -2,"bias_in":0 if i<500 else 4,"lf_reset_in":int(1400<=i<1450)}, feedback), "DDS 内部 PI 反馈、偏置与积分复位"))
    chainparam=p | (registers({0:2**15,1:2000,2:32767,3:-32768,4:1}) << 256)
    cases.append(Case("generator_chain", "generator_chain", rows("generator_chain", n, lambda i:{"pause_in":int(1100<=i<1200)},chainparam), "实际级联累加器、CORDIC 与缩放器的正弦和锯齿波发生器",meta={"frequency_hz":250e6/256,"fast_frequency_hz":250e6/64}))
    # Signed phase ramps are the project's sawtooth generator. The dedicated
    # generator-chain test below also connects accumulator -> scaler -> CORDIC.
    ramp = lambda i: u((i-160)*1024,16)
    sawparam = registers({0:2**15,1:2000,2:14000,3:-14000,4:1})
    cases.append(Case("sawtooth_scaler", "scaler", rows("scaler", n, lambda i:{"sig_in":ramp(i)}, sawparam), "相位斜坡经定点缩放与偏置形成锯齿波"))
    cases.append(Case("scaler_limit", "scaler", rows("scaler", n, lambda i:{"sig_in":sinus(i,.0078125,30000)}, registers({0:2**17,1:1200,2:18000,3:-18000,4:0})), "线性缩放和正负限幅"))
    cases.append(Case("mixer_tones", "mixer", rows("mixer", n, lambda i:{"sig_a_in":sinus(i,.0625),"sig_b_in":sinus(i,.0546875)}), "双音混频的和频与差频"))
    cases.append(Case("linear_iq", "linear_transformer", rows("linear_transformer", n, lambda i:{"sig_a_in":sinus(i,.015625),"sig_b_in":sinus(i,.015625+1/2048)}, registers({0:23170,1:23170,2:-23170,3:23170})), "I/Q 二维线性变换"))
    cases.append(Case("phase_unwrap", "unwrapper", rows("unwrapper", n, lambda i:{"sig_in":u((i-160)*512,16),"auto_reset_in":int(1000<=i<1016)}, registers({1:1})), "相位跨越模边界、饱和与自动复位"))
    for taps in (16,32,64):
        param, q, h = fir_parameters(taps)
        for kind in ("impulse","step","multitone"):
            def stim(i, kind=kind):
                x = 16000 if i == 256 else 0
                if kind == "step": x = 12000 if 256<=i<1200 else -8000 if i>=1200 else 0
                if kind == "multitone": x = sinus(i,.015625,9000)+sinus(i,.1875,9000) if i>=256 else 0
                return {"sig_in":x}
            cases.append(Case(f"fir{taps}_{kind}","fir_filter",rows("fir_filter",n,stim,param),f"{taps} 抽头 FIR 的{kind}响应",meta={"taps":taps,"coefficient_q23":q,"ideal_coefficients":h,"cutoff_normalized":.06}))
    for kind in ("impulse","step","multitone"):
        def stim(i, kind=kind):
            x = 16000 if i==256 else 0
            if kind == "step": x = 12000 if 256<=i<1200 else 0
            if kind == "multitone": x = sinus(i,.0078125,9000)+sinus(i,.109375,9000) if i>=256 else 0
            return {"sig_in":x}
        cases.append(Case(f"iir_{kind}","iir_filter",rows("iir_filter",4096,stim,iir_parameters()),f"双并行四阶散布 IIR 的{kind}响应",meta={"branch_feedforward":.125,"feedback_delay":4,"feedback_coefficient":.75}))
    lowparam,branches=iir_lowpass_parameters()
    for kind in ("impulse","step","multitone"):
        def stim(i, kind=kind):
            x=16000 if i==256 else 0
            if kind=="step": x=8000 if 256<=i<2000 else 0
            if kind=="multitone": x=sinus(i,.0078125,6000)+sinus(i,.109375,6000) if i>=256 else 0
            return {"sig_in":x}
        cases.append(Case(f"iir_lowpass_{kind}","iir_filter",rows("iir_filter",4096,stim,lowparam),f"四阶 Butterworth 低通滤波器的{kind}响应",meta={"branches":branches,"cutoff_normalized":.04}))
    for kind in ("proportional","integral","derivative","leaky","saturation"):
        gains = {"proportional":(65536,0,0),"integral":(0,2**26,0),"derivative":(0,0,65536),"leaky":(0,2**26,0),"saturation":(65536,2**28,0)}[kind]
        param = registers({0:gains[0],1:gains[1],2:gains[2],3:0,4:16000,5:18000,6:1 if kind=="leaky" else 0,7:1})
        def stim(i, kind=kind):
            x = 0 if i<256 else 1200 if i<900 else -1200 if i<1400 else 0
            if kind=="saturation": x=24000 if 256<=i<1000 else -24000 if i>=1000 else 0
            return {"error_in":x,"auto_reset_in":int(1800<=i<1816)}
        cases.append(Case(f"pid_{kind}","pid_controller",rows("pid_controller",n,stim,param),f"PID {kind}通路、积分限幅与复位",meta={"gains":list(gains),"integral_limit":16000,"output_limit":18000}))
    def router_param(i):
        codes = [64+j for j in range(64)] + [64+(63-j) for j in range(64)]
        if 512<=i<768: codes[0] = 64+1
        if 768<=i<1024: codes[0] = 128+64+2
        if 1024<=i<1280: codes[0] = 0
        if i>=1280: codes[0]=64+63
        return sum(x << (8*j) for j,x in enumerate(codes))
    cases.append(Case("router_switch", "signal_router", rows("signal_router", n, lambda i:{"sig_in":sum(u(i*13+j*101,16) << (16*j) for j in range(64)),"ctrl_in":u((0xAAAAAAAAAAAAAAAA << (i%2)),64)}, router_param), "64×64 数据及控制路由、源切换、保持与禁用"))
    scalo_phase=lambda i: u((i-160)*192+round(15*np.sin(i*.63)),16)
    def scalo_param(i):
        return registers({0:int(700<=i<1200 or 1500<=i<2050),1:int(1350<=i<1360)})
    cases.append(Case("scalo_calibration", "SCALO_state_machine", rows("SCALO_state_machine", n, lambda i:{"phase_in":scalo_phase(i)}, scalo_param), "相位差分、256 点平均、本振偏置累加和锁定交接",meta={"phase_step":192}))
    def manual_param(i):
        return registers({0:1 if 220<=i<1100 else 0,1:3000,2:-1000,3:40,4:60,5:8192,6:24576})
    def manual_input(i):
        return {"sig_in":-4000 if 350<=i<700 else 8000,"saw_input":u((i-160)*1024,16)}
    cases.append(Case("pdh_manual", "pdh_state_machine", rows("pdh_state_machine", n,manual_input,manual_param), "PDH 手动扫描、过阈持续判定、锁定与失锁退出"))
    def auto_input(i):
        tick=max(0,i-160)%2048
        # A broad optical-resonance surrogate supplies >500 consecutive low
        # samples for the original AUTO_TIME acceptance condition.
        return {"sig_in":-10000 if 500<=tick<1300 else 10000,"saw_input":u(tick*32,16)}
    cases.append(Case("pdh_auto", "pdh_state_machine", rows("pdh_state_machine",12000,auto_input,lambda i:registers({0:2 if 220<=i<10500 else 0,5:8192,6:24576})), "PDH 自动幅度标定、时间标定与锁定",meta={"scan_period_cycles":2048}))
    # Four standard buffer modes and boundary-valued randomized stimuli exercise
    # timing and signed arithmetic independently of the illustrative waveforms.
    rng=np.random.default_rng(20261203)
    boundary=[0,1,-1,32767,-32768,16384,-16384]
    for core in ("mixer","trigonometric","inv_trigonometric","linear_transformer","scaler","fir_filter","iir_filter","pid_controller","accumulator","unwrapper","signal_router","SCALO_state_machine","pdh_state_machine"):
        base=next(c for c in cases if c.core==core)
        for mode in ("buf_for_io","buf_i_only","buf_o_only"):
            rr=[dict(row) for row in base.rows[:768]]
            if core in ("mixer","linear_transformer","scaler","trigonometric","inv_trigonometric"):
                for j,r in enumerate(rr):
                    for key,width in SPECS[core].inputs.items():
                        if width==16: r[key]=u(boundary[j%len(boundary)] if j%8==0 else rng.integers(-32768,32768),16)
            cases.append(Case(f"{core}_{mode}",core,rr,"标准 IO 缓冲模式及边界输入回归",mode=mode))
    for bits in (0,64,128,256,512,1024,2048,4096):
        core=f"parameter_ram_{bits}"
        def ram_stim(i):
            address=0 if i<240 else 1 if i<400 else 0
            data=0x12345678 if i<240 else 0x2468ACE0 if i<400 else 0x0000ABCD
            return {"wdata_in":data,"waddr_in":address,"wmask_in":0xFFFFFFFF if i<400 else 0xFFFF,"wen_in":int(i in (200,240,400)),"wval_in":int(i in (300,450)),"raddr_in":0,"ren_in":1}
        cases.append(Case(f"parameter_ram{bits}_atomic",core,rows(core,768,ram_stim),"影子写入、多字原子提交、掩码写入和同步读回",meta={"capacity_bits":bits}))
    return cases
