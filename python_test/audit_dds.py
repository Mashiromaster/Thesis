#!/usr/bin/env python3
"""Independently audit the retained DDS data, without using its Python model."""

import csv
import hashlib
import json
from pathlib import Path

from vcd_utils import sample_vcd

ROOT=Path(__file__).resolve().parent


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def high_intervals(rows,key,period):
    intervals=[]
    start=None
    for i,row in enumerate(rows+[dict.fromkeys(rows[0],"0")]):
        if int(row[key]) and start is None:
            start=i
        elif not int(row[key]) and start is not None:
            intervals.append({"start_cycle":start,"end_cycle_exclusive":i,
                "active_samples":i-start,"duration_ns":(i-start)*period,
                "stimulus_start_ns":start*period,"stimulus_end_ns":i*period,
                "first_sample_ns":int(rows[start]["time_ns"]),
                "next_inactive_sample_ns":int(rows[i]["time_ns"]) if i<len(rows) else None,
                "normal_codes":sorted({int(r["rtl_acc_out"]) for r in rows[start:i]}),
                "fast_codes":sorted({int(r["rtl_fast_out"]) for r in rows[start:i]})})
            start=None
    return intervals


def audit():
    rows=read_csv(ROOT/"data/dds_phase.csv")
    config=json.loads((ROOT/"vectors/dds_phase.json").read_text())
    parameters=json.loads((ROOT/"vectors/dds_phase_parameters.json").read_text())
    period=int(config["clock_period_ns"])
    start=int(config["compare_from_cycle"])
    param=int(parameters[rows[start]["parameter_id"]],16)
    delta=param & ((1<<64)-1)
    divisor=(param >> 64) & 65535
    log_divisor=divisor.bit_length()-1
    checks={}
    checks["raw_time_grid"]=all(int(r["time_ns"])==period*i+3 for i,r in enumerate(rows))
    checks["feedback_disabled_in_phase_test"]=all(int(r["error_in"])==0 and int(r["bias_in"])==0 for r in rows[start:]) and ((param >> 128) & ((1<<64)-1))==0
    expected={"acc_out":delta >> 48,"fast_out":delta >> (48-log_divisor)}
    increments={}
    periods={}
    def running(i):
        r=rows[i]
        return not (int(r["rst"]) or int(r["auto_reset_in"]) or int(r["pause_in"]))
    for key,want in expected.items():
        values=[int(r["rtl_"+key]) if r["rtl_"+key]!="X" else None for r in rows]
        differences=[(values[i]-values[i-1])%65536 for i in range(start+1,len(rows)) if running(i)]
        increments[key]=sorted(set(differences))
        checks[key+"_increment"]=bool(differences) and all(v==want for v in differences)
        wraps=[i for i in range(start+1,len(rows)) if running(i) and values[i]-values[i-1]<-32768]
        observed=[b-a for a,b in zip(wraps,wraps[1:]) if all(running(i) for i in range(a+1,b+1))]
        periods[key]=sorted(set(observed))
        checks[key+"_wrap_period"]=bool(observed) and all(v==65536//want for v in observed)
    checks["fourfold_modular_phase_relation"]=all((int(r["rtl_fast_out"])-divisor*int(r["rtl_acc_out"]))%65536==0 for r in rows[start:])
    pauses=high_intervals(rows,"pause_in",period)
    resets=high_intervals(rows,"auto_reset_in",period)
    checks["pause_holds_previous_codes"]=bool(pauses) and all(p["normal_codes"]==[int(rows[p["start_cycle"]-1]["rtl_acc_out"])] and p["fast_codes"]==[int(rows[p["start_cycle"]-1]["rtl_fast_out"])] for p in pauses)
    checks["reset_clears_both_outputs"]=bool(resets) and all(p["normal_codes"]==[0] and p["fast_codes"]==[0] for p in resets)
    evidence={}
    for case in ("dds_phase","dds_feedback"):
        path=ROOT/"data"/(case+".csv")
        rr=read_csv(path)
        report=json.loads((ROOT/"reports"/(case+".json")).read_text())
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        checks[case+"_recorded_sha256"]=digest==report["data_sha256"]
        requested={key:("tb_accumulator."+key,key.endswith("_out")) for key in ("acc_out","fast_out","pause_in","auto_reset_in")}
        vcd=sample_vcd(ROOT/"data"/(case+".vcd.gz"),requested,len(rr))
        checks[case+"_vcd_equals_csv"]=all(vcd[i][k]==int(rr[i]["rtl_"+k if k.endswith("_out") else k]) for i in range(start,len(rr)) for k in requested)
        evidence[case]={"csv_sha256":digest,"vcd_sha256":hashlib.sha256((ROOT/"data"/(case+".vcd.gz")).read_bytes()).hexdigest(),"compared_vcd_samples":(len(rr)-start)*len(requested)}
    return {"passed":all(checks.values()),"checks":checks,"frequency_word_hex":hex(delta),"clock_period_ns":period,"normal_frequency_hz":delta/(1<<64)*(1e9/period),"fast_frequency_hz":divisor*delta/(1<<64)*(1e9/period),"increment_codes_per_cycle":increments,"free_running_wrap_period_cycles":periods,"pause_intervals":pauses,"automatic_reset_intervals":resets,"previous_plot_time_origin_ns":int(rows[160]["time_ns"]),"corrected_time_basis":"CSV time_ns / 1000; original simulation sample timestamps in microseconds","sources":evidence}


if __name__=="__main__":
    result=audit()
    (ROOT/"reports/dds_figure_audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result["passed"] else 1)
