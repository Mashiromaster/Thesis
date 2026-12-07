#!/usr/bin/env python3
"""Reproduce state-machine and coefficient boundaries without changing archived RTL.

The boundary assertions describe observed behavior, not an acceptance test for a
repaired controller. Baseline scenarios and their summary remain unchanged.
"""

import argparse
import csv
import json
from pathlib import Path
import shutil
import sys
import tempfile

import numpy as np

from cases import Case, rows
from models import MODELS
from models.fixed import registers
from run import command, make_bench, run_case, verify_sources
from vcd_utils import INTERNALS

ROOT = Path(__file__).resolve().parent
FS = 250_000_000


def coefficient_set(cutoff):
    original = ROOT / "rtl" / "python control"
    sys.path.insert(0, str(original))
    try:
        from IIR import get_IIR_parameters
        b0, a0, b1, a1 = get_IIR_parameters("butter", cutoff, FS)
    finally:
        sys.path.remove(str(original))
    words, branches = {}, []
    for branch, (b, a) in enumerate(((b0, a0), (b1, a1))):
        qb = np.rint(b * 2**24).astype(np.int64)
        qa = np.rint(a[[4, 8]] * 2**25).astype(np.int64)
        assert np.all(np.abs(qb) < 2**26) and np.all(np.abs(qa) < 2**26)
        words.update({branch*11+i: int(v) for i, v in enumerate(qb)})
        words.update({branch*11+9+i: int(v) for i, v in enumerate(qa)})
        # D(z) = 1 - A4*z^-4 - A8*z^-8; solve in w=z^4.
        # Integer D(1) detects an exact unit root without a root-finder tolerance.
        rho = float(np.max(np.abs(np.roots([1., -qa[0]/2**25, -qa[1]/2**25])))**.25)
        d1 = int(2**25 - int(qa[0]) - int(qa[1]))
        if d1 == 0:
            rho = max(1., rho)
        branches.append({"branch": branch+1, "b_q24": qb.tolist(),
                         "a_q25": qa.tolist(), "denominator_at_one_integer": d1,
                         "b": (qb/2**24).tolist(),
                         "a": [1.,0.,0.,0.,-qa[0]/2**25,0.,0.,0.,-qa[1]/2**25],
                         "maximum_pole_modulus": rho})
    return registers(words), branches


def coefficient_sweep():
    frequencies = sorted(set(np.geomspace(1000, 20_000_000, 121).tolist()+[1000., 1e6, 1e7]))
    records = []
    for cutoff in frequencies:
        _, branches = coefficient_set(cutoff)
        for b in branches:
            records.append({"cutoff_hz": cutoff, "branch": b["branch"],
                "a4_q25": b["a_q25"][0], "a8_q25": b["a_q25"][1],
                "denominator_at_one_integer": b["denominator_at_one_integer"],
                "maximum_pole_modulus": b["maximum_pole_modulus"],
                "strictly_inside_unit_circle": int(b["maximum_pole_modulus"] < 1.)})
    with (ROOT/"data/iir_pole_sweep.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader(); writer.writerows(records)
    result = {"sample_rate_hz": FS, "cutoff_count": len(frequencies),
              "quantization": "round-to-nearest, Q3.24 feedforward, Q2.25 feedback",
              "generator": "rtl/python control/IIR.py:get_IIR_parameters",
              "points": {str(int(fc)): coefficient_set(fc)[1] for fc in (1000, 1e6, 1e7)},
              "scope": "Per-branch quantized scattered-look-ahead denominator; not an optical loop stability test."}
    (ROOT/"reports/iir_pole_sweep.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    return result


def boundary_cases():
    cases = []
    for suffix, reset_second, first_calibration in (("retained", False, True),
                                                   ("reset", True, True),
                                                   ("fresh", False, False)):
        def inputs(n):
            tick = max(0, n-160) % 2048
            duration = 800 if n < 10800 else 450
            return {"sig_in": -10000 if 500 <= tick < 500+duration else 10000,
                    "saw_input": tick*32}
        def param(n, first=first_calibration):
            return registers({0: 2 if (first and 220 <= n < 10500) or 11000 <= n < 23000 else 0,
                              5:8192, 6:24576})
        cases.append(Case("pdh_restart_"+suffix, "pdh_state_machine",
            rows("pdh_state_machine", 24000, inputs, param,
                 rst=lambda n, reset_second=reset_second: n < 16 or reset_second and 10800 <= n < 10816),
            "800-cycle calibration followed by 450-cycle restart; retained/reset/fresh comparison",
            meta={"second_start_cycle":11000, "first_low_cycles":800,
                  "second_low_cycles":450, "reset_before_second_start":reset_second,
                  "first_calibration_enabled":first_calibration}))
    cases.append(Case("pdh_manual_recovery", "pdh_state_machine",
        rows("pdh_state_machine", 2304,
             lambda n: {"sig_in":-4000 if 350 <= n < 700 or 1350 <= n < 1700 else 8000,
                        "saw_input":(n-160)*1024},
             lambda n: registers({0:int(220 <= n < 900 or 1000 <= n < 1950),
                  1:3000, 2:-1000, 3:40, 4:60, 5:8192, 6:24576})),
        "Manual loss exit, held command, explicit 00-to-01 restart and reacquisition"))
    for label, end in (("early", 710), ("locking", 900)):
        cases.append(Case("scalo_cancel_"+label, "SCALO_state_machine",
            rows("SCALO_state_machine", 1100, lambda n:{"phase_in":(n-160)*192},
                 lambda n,end=end:registers({0:int(700 <= n < end)})),
            "Lock-command cancellation during calibration versus after entering LOCKING",
            meta={"command_rise_cycle":700,"command_fall_cycle":end}))
    for fc, count, fall in ((1000, 262144, 131072), (10_000_000, 32768, 16384)):
        param, branches = coefficient_set(fc)
        cases.append(Case(f"iir_long_{fc}", "iir_filter",
            rows("iir_filter", count, lambda n,fall=fall:{"sig_in":8000 if 256 <= n < fall else 0}, param),
            "Long step followed by zero input; retain recursive internal states",
            meta={"cutoff_hz":fc,"sample_rate_hz":FS,"step_start_cycle":256,
                  "zero_input_start_cycle":fall,"quantized_branches":branches}))
    low, branches=coefficient_set(1000)
    high, _=coefficient_set(10_000_000)
    cases.append(Case("iir_unitroot_seeded", "iir_filter",
        rows("iir_filter",65536,lambda n:{"sig_in":8000 if 256<=n<4096 else 0},
             lambda n:high if n<4096 else low),
        "Excite recursive states with 10 MHz coefficients, then apply 1 kHz coefficients and zero input without resetting states",
        meta={"coefficient_change_cycle":4096,"zero_input_start_cycle":4096,
              "initial_cutoff_hz":10_000_000,"final_cutoff_hz":1000,
              "state_policy":"Preserve recursive states during coefficient change", "quantized_branches":branches}))
    return cases


def read_data(name):
    with (ROOT/"data"/(name+".csv")).open() as f:
        return list(csv.DictReader(f))


def evaluate():
    findings, checks = {}, {}
    for name in ("retained", "reset", "fresh"):
        data = read_data("pdh_restart_"+name)
        second = data[11000:23000]
        enabled = [int(r["cycle"]) for r in second if r["rtl_pid_enable"] == "0"]
        while_enabled = [r for r in second if r["rtl_pid_enable"] == "0"]
        findings["pdh_"+name] = {"first_pid_enable_cycle":enabled[0] if enabled else None,
            "measurement_done_at_enable":int(while_enabled[0]["vcd_measurement_done"]) if enabled else None,
            "scan_duration_at_enable":int(while_enabled[0]["vcd_scan_duration"]) if enabled else None,
            "lock_duration_at_enable":int(while_enabled[0]["vcd_lock_duration"]) if enabled else None}
        checks["pdh_"+name] = bool(enabled) if name == "retained" else not enabled
    checks["pdh_retained_old_threshold"] = findings["pdh_retained"]["scan_duration_at_enable"] == 400 and findings["pdh_retained"]["measurement_done_at_enable"] == 0
    data=read_data("pdh_manual_recovery")
    falls=[n for n in range(161,len(data)) if data[n]["rtl_pid_enable"]=="0" and data[n-1]["rtl_pid_enable"]=="1"]
    rises=[n for n in range(161,len(data)) if data[n]["rtl_pid_enable"]=="1" and data[n-1]["rtl_pid_enable"]=="0"]
    findings["pdh_manual"]={"feedback_enable_cycles":falls,"feedback_reset_cycles":rises}
    checks["manual_loss_requires_command_edge_for_restart"] = len(falls)==2 and falls[0]<rises[0]<900<1000<falls[1]
    for name in ("early", "locking"):
        data=read_data("scalo_cancel_"+name)
        enabled=[int(r["cycle"]) for r in data[700:] if r["rtl_pid_reset_out"]=="0"]
        findings["scalo_"+name]={"bias_update_cycle":700, "feedback_release_cycle":enabled[0],
            "bias_to_release_cycles":enabled[0]-700, "final_pid_reset":int(data[-1]["rtl_pid_reset_out"])}
    checks["scalo_early_cancel_not_consumed_in_calibration"] = findings["scalo_early"]["feedback_release_cycle"]==829 and findings["scalo_early"]["final_pid_reset"]==0
    checks["scalo_locking_cancel_consumed"] = findings["scalo_locking"]["final_pid_reset"]==1
    recursive_samples=0
    for name in ("iir_long_1000","iir_long_10000000","iir_unitroot_seeded"):
        data=read_data(name)
        tail=data[-8192:]
        state_keys=["vcd_branch1_y0","vcd_branch2_y0"]
        label=name.replace("iir_long_","iir_")
        findings[label]={"cycles":len(data), "duration_ms":len(data)*4e-6,
            "tail_output_min_lsb":min(int(r["rtl_sig_out"]) for r in tail),
            "tail_output_max_lsb":max(int(r["rtl_sig_out"]) for r in tail),
            "peak_recursive_state_integer":max(abs(int(r[k])) for r in data[160:] for k in state_keys),
            "final_recursive_states":{k:int(data[-1][k]) for k in state_keys},
            "tail_peak_state_integer":max(abs(int(r[k])) for r in tail for k in state_keys)}
        # Independently check recursive state values against the cycle model;
        # output saturation alone could conceal internal wrap or cancellation.
        cfg=json.loads((ROOT/"vectors"/(name+"_parameters.json")).read_text())
        model=MODELS["iir_filter"](); mismatch=0
        for n,r in enumerate(data):
            param=int(cfg[r["parameter_id"]],16)
            model.step({"rst":int(r["rst"]),"param":param,"sig_in":int(r["sig_in"]) & 65535})
            if n>=160:
                mismatch+=sum(int(r[k])!=model.branches[i]["sumy"][0] for i,k in enumerate(state_keys))
        findings[label]["recursive_state_mismatches"]=mismatch
        recursive_samples+=2*(len(data)-160)
        checks[f"recursive_states_match_{name}"]=mismatch==0
    checks["seeded_unit_root_state_not_asymptotically_zero_in_record"] = findings["iir_unitroot_seeded"]["tail_peak_state_integer"] > 100
    pole=json.loads((ROOT/"reports/iir_pole_sweep.json").read_text())
    checks["iir_1khz_exact_unit_root"] = any(b["denominator_at_one_integer"]==0 for b in pole["points"]["1000"])
    reports=[json.loads((ROOT/"reports"/(c.name+".json")).read_text()) for c in boundary_cases()]
    checks["all_supplementary_cycle_comparisons_match"]=all(r["passed"] for r in reports)
    report={"passed":all(checks.values()),"source_commit":verify_sources()["source_commit"],
        "scope":"Archived RTL boundary characterization; distinct from 82 nominal baseline scenarios and from board/optical experiments.",
        "cases":len(reports),"compared_port_samples":sum(r["compared_port_samples"] for r in reports),
        "state_machine_internal_samples":sum(r["compared_internal_samples"] for r in reports),
        "iir_recursive_state_samples":recursive_samples,
        "compared_internal_samples":sum(r["compared_internal_samples"] for r in reports)+recursive_samples,
        "checks":checks,"findings":findings,
        "data_sha256":{r["name"]:r["data_sha256"] for r in reports}}
    (ROOT/"reports/boundary_validation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    return report


def run(ghdl, selected=None):
    verify_sources(); coefficient_sweep()
    INTERNALS["pdh_state_machine"]["measurement_done"]=("dut.measurement_done",False,"done")
    INTERNALS["iir_filter"]={"branch1_y0":("dut.bq1_sum_ya_0",True,None),
                             "branch2_y0":("dut.bq2_sum_ya_0",True,None)}
    with tempfile.TemporaryDirectory(prefix="thesis-boundaries-") as tmp:
        build=Path(tmp); log=[]
        sources=[ROOT/"rtl/packages/mypak.vhdl"]
        for core in ("pdh_state_machine","SCALO_state_machine","iir_filter"):
            sources.append(ROOT/"rtl/modules"/core/(core+".vhdl"))
            (ROOT/"testbenches"/("tb_"+core+".vhdl")).write_text("\n".join(line.rstrip() for line in make_bench(core).splitlines()).rstrip()+"\n")
            sources.append(ROOT/"testbenches"/("tb_"+core+".vhdl"))
        command([ghdl,"-a","--std=08",*sources],build,log)
        for core in ("pdh_state_machine","SCALO_state_machine","iir_filter"):
            command([ghdl,"-e","--std=08","tb_"+core],build,log)
        for case in boundary_cases():
            if selected and case.name not in selected: continue
            result=run_case(case,ghdl,build)
            print(case.name, result["passed"], flush=True)
            assert result["passed"],result["mismatch_examples"]
    report=evaluate()
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not report["passed"]: raise SystemExit(1)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ghdl",default=shutil.which("ghdl") or str(ROOT/".tools/ghdl/bin/ghdl"))
    parser.add_argument("--audit-only",action="store_true")
    parser.add_argument("--case",nargs="+",help="Run selected boundary cases, then audit the retained complete boundary set")
    args=parser.parse_args()
    if args.audit_only:
        result=evaluate()
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if not result["passed"]: raise SystemExit(1)
    else: run(args.ghdl,args.case)
