#!/usr/bin/env python3
"""Supplementary fixed-design A/B/A RTL experiment, separate from 82 baselines."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np

from cases import fir_parameters, iir_lowpass_parameters
from models import MODELS
from models.fixed import registers, signed, unsigned
from run import command, verify_sources, write_gzip

ROOT = Path(__file__).resolve().parent
DATA_A, DATA_B = 0x43414040, 0x43424040
CTRL_A, CTRL_B = 0x41, 0x42
FIELDS = {"fir":16, "iir":16, "pid":16, "pid_input":16, "monitor":16,
          "route_word":32, "control_word":32, "read_data":32,
          "read_valid":1, "control_marker":1}


def stimuli():
    writes = {40:(0, DATA_A), 44:(16, CTRL_A), 600:(0, DATA_B),
              604:(16, CTRL_B), 1160:(0, DATA_A), 1164:(16, CTRL_A)}
    # The original RAM registers wen but consumes the address/data on the next
    # edge. Keep both stable through that edge, as the real bus master does.
    address = data = 0
    rows = []
    for n in range(1792):
        if n in writes:
            address, data = writes[n]
        x = round(9000*np.sin(2*np.pi*2*n/128)+4000*np.sin(2*np.pi*24*n/128))
        rows.append({"cycle":n, "time_ns":4*n+3, "rst":int(n<16),
                     "sig_in":unsigned(x,16), "wdata_in":data,
                     "waddr_in":address, "wmask_in":0xFFFFFFFF,
                     "wen_in":int(n in writes), "wval_in":int(n in (48,620,1180)),
                     "raddr_in":0 if (n//8)%2==0 else 16, "ren_in":1})
    return rows


def reference(rows, fp, ip, pp):
    models = {k:MODELS[k]() for k in ("fir_filter","iir_filter","pid_controller",
                                     "signal_router","parameter_ram_1024")}
    fir = iir = pid = bank = exposed = 0
    result = []
    for r in rows:
        old_bank, old_exposed = bank, exposed
        ram = models["parameter_ram_1024"].step(r)
        router = models["signal_router"].step({"rst":r["rst"], "param":old_exposed,
          "sig_in":r["sig_in"] | (fir<<16) | (iir<<32) | (pid<<48), "ctrl_in":4})
        fir = models["fir_filter"].step({"rst":r["rst"], "param":fp,
          "sig_in":old_bank & 65535})["sig_out"]
        iir = models["iir_filter"].step({"rst":r["rst"], "param":ip,
          "sig_in":(old_bank>>16) & 65535})["sig_out"]
        pid = models["pid_controller"].step({"rst":r["rst"], "param":pp,
          "error_in":(old_bank>>32) & 65535,"auto_reset_in":0})["feedback_out"]
        bank, exposed = router["sig_out"], ram["ram_data_out"]
        result.append({"fir":fir,"iir":iir,"pid":pid,"pid_input":(bank>>32)&65535,
          "monitor":(bank>>48)&65535, "route_word":exposed & 0xFFFFFFFF,
          "control_word":(exposed>>512) & 0xFFFFFFFF, "read_data":ram["rdata_out"],
          "read_valid":ram["rval_out"],"control_marker":router["ctrl_out"] & 1})
    return result


def verify_saved():
    with (ROOT/"data/runtime_aba.csv").open() as f:
        rows = list(csv.DictReader(f))
    mismatches = sum(r["rtl_"+k] != r["model_"+k] for r in rows[160:] for k in FIELDS)
    active = [int(r["rtl_route_word"]) for r in rows]
    control = [int(r["rtl_control_word"]) for r in rows]
    changes = [n for n in range(161,len(rows)) if active[n] != active[n-1]]
    events = []
    checks = {"all_compared_ports_match":mismatches==0}
    for commit, previous, target, prev_ctl, target_ctl in (
            (620,DATA_A,DATA_B,CTRL_A,CTRL_B),(1180,DATA_B,DATA_A,CTRL_B,CTRL_A)):
        effective = next(n for n in range(commit,len(rows)) if active[n]==target)
        checks[f"shadow_writes_isolated_{commit}"] = all(
          active[n]==previous and control[n]==prev_ctl for n in range(commit-20,effective))
        checks[f"data_control_atomic_{commit}"] = control[effective]==target_ctl
        checks[f"data_readback_{commit}"] = any(
          int(rows[n]["raddr_in"])==0 and int(rows[n]["rtl_read_data"])==target
          for n in range(effective+2,effective+24))
        checks[f"control_readback_{commit}"] = any(
          int(rows[n]["raddr_in"])==16 and int(rows[n]["rtl_read_data"])==target_ctl
          for n in range(effective+2,effective+24))
        routed = next(n for n in range(effective,len(rows))
                      if int(rows[n]["rtl_control_marker"]) == (target==DATA_B))
        # Marker and PID-input data traverse the same router register stages.
        expected_source = "iir" if target==DATA_B else "fir"
        checks[f"selected_filter_to_pid_{commit}"] = all(
          int(rows[n]["rtl_pid_input"])==int(rows[n-1]["rtl_"+expected_source])
          for n in range(routed,routed+64))
        events.append({"commit_cycle":commit, "parameter_effective_cycle":effective,
          "router_effective_cycle":routed, "commit_to_parameter_ns":4*(effective-commit),
          "commit_to_routed_input_ns":4*(routed-commit), "route_word":f"0x{target:08X}"})
    checks["exactly_two_runtime_topology_changes"] = len(changes)==2
    repeat_error = max(abs(int(rows[n]["rtl_monitor"])-int(rows[n+1024]["rtl_monitor"]))
                       for n in range(384,512))
    checks["periodic_A_return_matches"] = repeat_error==0
    report = {"name":"runtime_aba","evidence_type":"supplementary_rtl_simulation",
      "passed":all(checks.values()),"cycles":len(rows),"compare_from_cycle":160,
      "compared_port_samples":(len(rows)-160)*len(FIELDS),
      "mismatched_signal_samples":mismatches,"checks":checks,"events":events,
      "A_return_max_error_lsb":repeat_error,"repeat_window_cycles":[384,512],
      "repeat_offset_cycles":1024,
      "source_commit":verify_sources()["source_commit"],
      "data_sha256":hashlib.sha256((ROOT/"data/runtime_aba.csv").read_bytes()).hexdigest(),
      "scope":"Fixed RTL design; not a physical bitstream, UART timing or optical measurement."}
    return report


def run(ghdl, name="runtime_aba", input_rows=None):
    verify_sources()
    rows = stimuli() if input_rows is None else input_rows
    fp, q, h = fir_parameters(16)
    ip, branches = iir_lowpass_parameters()
    pp = registers({0:65536,4:20000,5:20000}) # unity P, I=D=0
    expected = reference(rows,fp,ip,pp)
    stimulus = "".join(f"{r['rst']:X} {r['sig_in']:04X} {r['wdata_in']:08X} "
      f"{r['waddr_in']:02X} {r['wen_in']:X} {r['wval_in']:X} {r['raddr_in']:02X}\n" for r in rows)
    parameters = f"{fp:01024X} {ip:0256X} {pp:064X}\n"
    write_gzip(ROOT/"vectors"/(name+".txt.gz"),stimulus)
    (ROOT/"vectors"/(name+"_parameters.txt")).write_text(parameters)
    (ROOT/"vectors"/(name+".json")).write_text(json.dumps({"cycles":len(rows),
      "clock_period_ns":4,"stimulus_block_cycles":128,"input_period_cycles":64,"input_tones_hz":[3906250,46875000],
      "topology_A":"source -> FIR16 -> PID(P=1) -> monitor",
      "topology_B":"source -> IIR4 -> PID(P=1) -> monitor",
      "filter_state_policy":"Both filter branches continuously clocked; no state reset on switching.",
      "fir_coefficients":q,"fir_float":h,"iir_branches":branches,
      "writes":[{k:r[k] for k in ("cycle","waddr_in","wdata_in","wen_in","wval_in")}
                for r in rows if r["wen_in"] or r["wval_in"]]},ensure_ascii=False,indent=2)+"\n")
    log=[]
    with tempfile.TemporaryDirectory(prefix="thesis-aba-") as tmp:
        build=Path(tmp)
        (build/"stimulus.txt").write_text(stimulus)
        (build/"parameters.txt").write_text(parameters)
        sources=[ROOT/"rtl/packages/mypak.vhdl",ROOT/"rtl/parameter_ram.vhdl"]
        sources += [ROOT/"rtl/modules"/k/(k+".vhdl") for k in
                    ("signal_router","fir_filter","iir_filter","pid_controller")]
        sources += [ROOT/"testbenches/tb_runtime_aba.vhdl"]
        command([ghdl,"-a","--std=08",*sources],build,log)
        command([ghdl,"-e","--std=08","tb_runtime_aba"],build,log)
        command([ghdl,"-r","--std=08","tb_runtime_aba",
          "--vcdgz="+str(ROOT/"data"/(name+".vcd.gz")),"--assert-level=error"],build,log)
        actual=list(csv.reader((build/"rtl.csv").open()))
    write_gzip(ROOT/"reports"/(name+".log.gz"),"\n".join(log))
    with (ROOT/"data"/(name+".csv")).open("w",newline="") as out:
        columns=list(rows[0])+[prefix+k for k in FIELDS for prefix in ("rtl_","model_")]
        writer=csv.DictWriter(out,fieldnames=columns);writer.writeheader()
        for r,values,reference_row in zip(rows,actual,expected,strict=True):
            assert int(values[0])==r["cycle"]
            item=dict(r)
            for k,width,value in zip(FIELDS,FIELDS.values(),values[1:],strict=True):
                item["rtl_"+k]=int(value,16) if set(value.upper()) <= set("0123456789ABCDEF") else "X"
                item["model_"+k]=reference_row[k]
                if width==16:
                    for prefix in ("rtl_","model_"):
                        if item[prefix+k]!="X": item[prefix+k]=signed(item[prefix+k],16)
            writer.writerow(item)
    if name == "runtime_aba":
        report=verify_saved()
    else:
        with (ROOT/"data"/(name+".csv")).open() as f:
            saved=list(csv.DictReader(f))
        mismatches=sum(r["rtl_"+k]!=r["model_"+k] for r in saved[160:] for k in FIELDS)
        report={"name":name,"passed":mismatches==0,"mismatched_signal_samples":mismatches,
                "compared_port_samples":(len(rows)-160)*len(FIELDS),
                "data_sha256":hashlib.sha256((ROOT/"data"/(name+".csv")).read_bytes()).hexdigest(),
                "scope":"Always-selected branch RTL control experiment, same input and parameters as runtime_aba."}
    (ROOT/"reports"/(name+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not report["passed"]: raise SystemExit(1)


def static_baselines(ghdl):
    for name, data, ctrl in (("runtime_always_a",DATA_A,CTRL_A),("runtime_always_b",DATA_B,CTRL_B)):
        rows=stimuli()
        for row in rows:
            row["wdata_in"]=data if row["waddr_in"]==0 else ctrl
        run(ghdl,name,rows)


def propagation_audit(write_report=True):
    def load(name):
        with (ROOT/"data"/(name+".csv")).open() as f: return list(csv.DictReader(f))
    observed=load("runtime_aba")
    a,b=load("runtime_always_a"),load("runtime_always_b")
    events=[]; checks={}
    for commit,old,target,label in ((620,a,b,"A_to_B"),(1180,b,a,"B_to_A")):
        event={"transition":label,"commit_cycle":commit}
        for key in ("route_word","control_marker","pid_input","pid","monitor"):
            field="rtl_"+key
            changed=next(n for n in range(commit,commit+24) if observed[n][field]!=old[n][field])
            agrees=all(observed[n][field]==target[n][field] for n in range(changed,changed+64))
            event[key]={"first_new_cycle":changed,"delay_ns":4*(changed-commit)}
            checks[f"{label}_{key}_matches_target_baseline"]=agrees
        end=event["monitor"]["first_new_cycle"]
        event["monitor_difference_from_target_lsb"]={
            "window_cycles":[commit,end+64],
            "peak_before_arrival":max(abs(int(observed[n]["rtl_monitor"])-int(target[n]["rtl_monitor"])) for n in range(commit,end)),
            "peak_after_arrival":max(abs(int(observed[n]["rtl_monitor"])-int(target[n]["rtl_monitor"])) for n in range(end,end+64))}
        events.append(event)
    report={"passed":all(checks.values()),"checks":checks,"events":events,
            "baseline":"Original RTL, always selects target FIR or IIR branch; identical input, parameters, clock and P-only PID.",
            "scope":"Propagation and baseline-relative differences for continuously running branches, not integral-loop bumpless transfer.",
            "data_sha256":{n:hashlib.sha256((ROOT/"data"/(n+".csv")).read_bytes()).hexdigest() for n in ("runtime_aba","runtime_always_a","runtime_always_b")}}
    if write_report:
        (ROOT/"reports/runtime_propagation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ghdl",default=shutil.which("ghdl") or str(ROOT/".tools/ghdl/bin/ghdl"))
    parser.add_argument("--baselines",action="store_true",help="Run always-A and always-B RTL controls and audit the existing A/B/A trace")
    args=parser.parse_args()
    if args.baselines:
        static_baselines(args.ghdl)
        result=propagation_audit(); print(json.dumps(result,ensure_ascii=False,indent=2))
        if not result["passed"]: raise SystemExit(1)
    else: run(args.ghdl)
