#!/usr/bin/env python3
"""Replay retained stimuli with versioned references against pinned latest RTL."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent/"results"
ALIASES = {
    "dut.auto_threshold_signal_scanning": "dut.auto_enter_threshold_adc",
    "dut.auto_threshold_signal_locking": "dut.auto_loss_threshold_adc",
    "dut.auto_time_duration_scanning": "dut.auto_enter_hold_cycles",
    "dut.auto_time_duration_locking": "dut.auto_loss_hold_cycles",
    "dut.time_able": "dut.condition_elapsed_cycles",
}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    args=parser.parse_args(); source=args.source.resolve(); OUT.mkdir(exist_ok=True)
    commit=subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()
    if commit != "f2116d4d99a91e940784ed300508ca394c7a79ab":
        parser.error("This versioned experiment requires DClocking f2116d4; create a new evidence directory for another revision.")
    if subprocess.run(["git","-C",str(source),"diff","--quiet","HEAD"]).returncode:
        parser.error("Tracked source changes must be isolated before replaying this pinned experiment.")
    baseline=json.loads((ROOT/"source_manifest.json").read_text())
    with tempfile.TemporaryDirectory(prefix="thesis-latest-rtl-") as temp:
        work=Path(temp)
        for name in ("models","testbenches"):
            shutil.copytree(ROOT/name,work/name,ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("run.py","cases.py","vcd_utils.py","runtime_aba.py"):
            shutil.copy2(ROOT/name,work/name)
        shutil.copy2(Path(__file__).with_name("reference_models.py"),work/"reference_models.py")
        with (work/"models/__init__.py").open("a") as stream:
            stream.write("\nfrom reference_models import install\ninstall(MODELS)\n")
        # A routed sample now crosses two internal sample registers.  Keep the
        # old assertions intact in the archive; adapt only the versioned copy.
        aba_code=(work/"runtime_aba.py").read_text()
        assert 'rows[n-1]["rtl_"+expected_source]' in aba_code
        aba_code=aba_code.replace('rows[n-1]["rtl_"+expected_source]',
                                  'rows[n-2]["rtl_"+expected_source]')
        (work/"runtime_aba.py").write_text(aba_code)
        for name in ("data","reports","vectors","rtl"): (work/name).mkdir()
        files=[]
        for entry in baseline["files"]:
            name=entry["path"]; dest=work/"rtl"/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            data=(source/name).read_bytes(); dest.write_bytes(data)
            files.append({"path":name,"sha256":hashlib.sha256(data).hexdigest()})
        manifest={"source_repository":baseline["source_repository"],"source_commit":commit,"files":files}
        (work/"source_manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
        code=(work/"vcd_utils.py").read_text()
        for old,new in ALIASES.items():
            assert old in code
            code=code.replace(old,new)
        (work/"vcd_utils.py").write_text(code)
        ghdl=str(ROOT/".tools/ghdl/bin/ghdl")
        def run(script,log,extra=()):
            command=[sys.executable,str(work/script),"--ghdl",ghdl,*extra]
            if script=="run.py": command.append("--no-plots")
            with (OUT/log).open("w") as stream:
                proc=subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT)
            return proc.returncode
        baseline_code=run("run.py","latest_rtl_baseline.log")
        summary=json.loads((work/"reports/summary.json").read_text())
        samples=[]
        for item in summary["results"]:
            name=item["name"]; data=(work/"data"/(name+".csv")).read_bytes()
            samples.append({"case":name,"sha256":hashlib.sha256(data).hexdigest(),
                            "byte_identical_to_retained_csv":data==(ROOT/"data"/(name+".csv")).read_bytes()})
        aba_code=run("runtime_aba.py","latest_rtl_aba.log")
        aba=json.loads((work/"reports/runtime_aba.json").read_text())
        controls_code=run("runtime_aba.py","latest_rtl_controls.log",("--baselines",))
        propagation=json.loads((work/"reports/runtime_propagation.json").read_text())
        aba_data=(work/"data/runtime_aba.csv").read_bytes()
        result={"source_commit":commit,"baseline":summary,"csv_comparisons":samples,
            "all_baseline_csv_byte_identical":all(s["byte_identical_to_retained_csv"] for s in samples),
            "supplementary_aba":aba,"propagation":propagation,"aba_csv_byte_identical":aba_data==(ROOT/"data/runtime_aba.csv").read_bytes(),
            "probe_aliases":ALIASES,"source_files":files,
            "reference_adapters":["PipelinedParameterRAM", "PipelinedRouter"],
            "scope":"Actual latest core RTL with retained stimuli. RAM and router references explicitly model the new pipeline; archived references/data remain unchanged. Port and register comparisons are scored against versioned references, not byte identity to old timing. New core_readback_out and GFSM are outside these baseline benches."}
        result["passed"]=(baseline_code==0 and aba_code==0 and controls_code==0 and summary["passed"]==summary["cases"] and aba["passed"] and propagation["passed"])
        (OUT/"rtl_replay.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
        shutil.copy2(work/"reports/compile.log",OUT/"latest_rtl_compile.log")
        for folder in ("data","vectors","reports"):
            target=OUT/folder; target.mkdir(exist_ok=True)
            for path in (work/folder).iterdir():
                if path.is_file(): shutil.copy2(path,target/path.name)
        print(json.dumps({"passed":result["passed"],"cases":summary["cases"],"passed_cases":summary["passed"],
              "port_comparisons":summary["compared_port_samples"],"register_comparisons":summary["compared_internal_samples"],
              "all_baseline_csv_byte_identical":result["all_baseline_csv_byte_identical"],"aba_csv_byte_identical":result["aba_csv_byte_identical"]},indent=2))
        if not result["passed"]: raise SystemExit(1)


if __name__=="__main__": main()
