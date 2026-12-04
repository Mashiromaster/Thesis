#!/usr/bin/env python3
"""Audit archived configuration routes and extract PDH events from original VCD."""

import ast
import csv
import hashlib
import json
from pathlib import Path

from vcd_utils import sample_vcd

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT/"paper_audit/sources"
EXPECTED_ROUTES = [
    ("TRI_IN","ACC_SLOW_OUT"), ("MIXER_IN_A","TRI_SIN"),
    ("MIXER_IN_B","INPUT_C"), ("FIR_IN","MIXER_OUT"),
    ("PID_IN","FIR_OUT"), ("LN_TRANSFORMER_IN_A","PID_OUT"),
    ("LN_TRANSFORMER_IN_B","ACC2_SLOW_OUT"),
    ("SCALER_IN","LN_TRANSFORMER_OUT_A"), ("OUTPUT_B","SCALER_OUT"),
    ("OUTPUT_C","TRI_SIN"), ("FIR2_IN","INPUT_C"),
    ("PDHFSM_IN_POWER","FIR2_OUT"), ("PDHFSM_IN_SCAN","ACC2_SLOW_OUT"),
    ("PID_RESET","PDHFSM_PID_RESET_CTRL"),
    ("ACC2_PAUSE","PDHFSM_SCAN_RESET_CTRL"),
]


def configuration():
    manifest=json.loads((SOURCE.parent/"source_manifest.json").read_text())
    for item in manifest["files"]:
        assert hashlib.sha256((SOURCE/item["path"]).read_bytes()).hexdigest()==item["sha256"]
    env=ast.parse((SOURCE/"env.py").read_text())
    setup=next(n for n in env.body if isinstance(n,ast.FunctionDef) and n.name=="setup_pdh")
    routes=[]
    for node in ast.walk(setup):
        if (isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)
            and node.func.attr=="set_routing"):
            routes.append(tuple(arg.id for arg in node.args))
    assert routes==EXPECTED_ROUTES
    names={}
    for node in ast.parse((SOURCE/"port_numbers.py").read_text()).body:
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name):
            expression=ast.Expression(node.value)
            # This archive contains integer constants and arithmetic only.
            if all(isinstance(n,(ast.Expression,ast.Constant,ast.BinOp,ast.Add,ast.Sub,
                                 ast.Name,ast.Load)) for n in ast.walk(expression)):
                names[node.targets[0].id]=eval(compile(expression,"ports","eval"),{"__builtins__":{}},names)
    record=[{"destination":d,"source":s,"destination_port":names[d],
             "source_port":names[s],"kind":"control" if names[d]>=64 else "data"}
            for d,s in routes]
    return {"name":"pdh_configuration","passed":True,"evidence_type":"archived_source_configuration",
      "source_commit":manifest["source_commit"],"routes":record,
      "data_routes":sum(r["kind"]=="data" for r in record),
      "control_routes":sum(r["kind"]=="control" for r in record),
      "power_path":["INPUT_C","FIR2","PDHFSM_IN_POWER"],
      "error_path":["INPUT_C","MIXER","FIR","PID_IN"],
      "actuator_path":["PID_OUT + ACC2_SLOW_OUT","LN_TRANSFORMER_OUT_A","SCALER","OUTPUT_B"],
      "mixer_control_connected":False,
      "scope":"Archived setup_pdh wiring, not a measured optical transfer function."}


def events():
    with (ROOT/"data/pdh_auto.csv").open() as f:
        rows=list(csv.DictReader(f))
    samples=sample_vcd(ROOT/"data/pdh_auto.vcd.gz",
      {"measurement_done":("dut.measurement_done",False)},len(rows))
    def first(predicate):
        return next(n for n in range(160,len(rows)) if predicate(n))
    calibration=first(lambda n:samples[n]["measurement_done"]==1)
    takeover=first(lambda n:int(rows[n]["rtl_pid_enable"])==0)
    thresholds=first(lambda n:int(rows[n]["vcd_auto_scan_threshold"])==-5000
                          and int(rows[n]["vcd_auto_lock_threshold"])==5000)
    jump=[n for n in range(160,takeover+1) if int(rows[n]["vcd_sawtooth_jump"])==1]
    observed={"amplitude_thresholds_ready":thresholds,"time_calibration_done":calibration,
              "pid_takeover":takeover}
    return {"name":"pdh_events","passed":thresholds<calibration<takeover,
      "sample_time_ns":"4*n+3","events":{k:{"cycle":n,"time_ns":int(rows[n]["time_ns"])}
                                             for k,n in observed.items()},
      "jump_cycles_before_takeover":jump,"scan_threshold_codes":-5000,
      "lock_threshold_codes":5000,
      "scan_duration_cycles":int(rows[takeover]["vcd_scan_duration"]),
      "lock_duration_cycles":int(rows[takeover]["vcd_lock_duration"]),
      "measurement_done_source":"tb_pdh_state_machine.dut.measurement_done",
      "scope":"Synthetic power-decision stimulus and FSM control outputs; no optical plant model."}


if __name__=="__main__":
    for name,result in (("pdh_configuration",configuration()),("pdh_events",events())):
        (ROOT/"reports"/(name+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
        print(json.dumps(result,ensure_ascii=False,indent=2))
