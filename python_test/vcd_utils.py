"""Read selected original VCD signals at the CSV sampling instants."""

import gzip
import re

from models.fixed import signed


def sample_vcd(path, suffixes, count, period_ns=4, offset_ns=3):
    """suffixes maps output names to (hierarchical suffix, signed flag).

    Values are sampled after all changes at the requested timestamp. Unknown
    bits remain None and are never silently interpreted as a valid zero.
    """
    scope=[]
    selected={}
    values={key:None for key in suffixes}
    result=[]
    unit_fs=1
    in_timescale=False
    with gzip.open(path,"rt") as f:
        for raw in f:
            line=raw.strip()
            if "$timescale" in line: in_timescale=True
            if in_timescale:
                match=re.search(r"(\d+)\s*(fs|ps|ns|us|ms|s)\b",line)
                if match: unit_fs=int(match[1])*{"fs":1,"ps":1000,"ns":1000000,"us":10**9,"ms":10**12,"s":10**15}[match[2]]
                if "$end" in line: in_timescale=False
            if line.startswith("$scope "): scope.append(line.split()[2])
            elif line.startswith("$upscope"): scope.pop()
            elif line.startswith("$var "):
                parts=line.split()
                name=".".join(scope+[parts[4].split("[")[0]])
                for key,(suffix,is_signed) in suffixes.items():
                    if name.endswith(suffix): selected[parts[3]]=(key,int(parts[2]),is_signed)
            elif line.startswith("$enddefinitions"): break
        found={item[0] for item in selected.values()}
        if found!=set(suffixes): raise ValueError("Signals absent in VCD: "+str(set(suffixes)-found))
        def sample_before(next_fs):
            while len(result)<count and (len(result)*period_ns+offset_ns)*1000000<next_fs:
                result.append(dict(values))
        for raw in f:
            line=raw.strip()
            if not line: continue
            if line.startswith("#"):
                sample_before(int(line[1:])*unit_fs)
                if len(result)==count: break
            elif line[0] in "bB":
                bits,identifier=line[1:].split()
                if identifier in selected:
                    key,width,is_signed=selected[identifier]
                    val=int(bits,2) if set(bits)<=set("01") else None
                    values[key]=signed(val,width) if val is not None and is_signed else val
            elif line[0] in "01xXzZuU":
                identifier=line[1:]
                if identifier in selected:
                    key,_,_=selected[identifier]
                    values[key]=int(line[0]) if line[0] in "01" else None
        while len(result)<count: result.append(dict(values))
    return result


# (VCD suffix, signed arithmetic, corresponding reference-model register)
INTERNALS={
    "pid_controller":{
        "integral":("dut.integral",True,"integral"),
        "sum":("dut.sum",True,"total"),
        "differential":("dut.differential",True,"difference"),
        "integral_leak":("dut.integral_leak",True,None),
    },
    "SCALO_state_machine":{
        "phase_diff":("dut.phase_diff",True,"difference"),
        "window_sum":("dut.sum",True,"total"),
        "calibrating_counter":("dut.calibrating_counter",False,"counter"),
    },
    "pdh_state_machine":{
        "auto_scan_threshold":("dut.auto_threshold_signal_scanning",True,"scan_threshold"),
        "auto_lock_threshold":("dut.auto_threshold_signal_locking",True,"lock_threshold"),
        "scan_duration":("dut.auto_time_duration_scanning",False,"scan_time"),
        "lock_duration":("dut.auto_time_duration_locking",False,"lock_time"),
        "time_counter":("dut.time_able",False,"time"),
        "sawtooth_jump":("dut.sawtooth_jump",False,"jump"),
    },
}
