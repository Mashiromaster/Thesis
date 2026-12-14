#!/usr/bin/env python3
"""Pinned RTL IIR experiment separating design, coefficient and arithmetic error."""

import argparse
import csv
from dataclasses import dataclass
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
import scipy
from scipy import signal

from iir_design import (
    FLOAT_COMPLEX_BUDGET, FS, METHODS, PASSBAND_DB_BUDGET, PINNED, SOURCE_COMMIT,
    build_design, check_pinned, sha256,
)
from models import MODELS
from models.fixed import signed, unsigned
from run import command, write_gzip
from vcd_utils import sample_vcd

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "experiments/iir_fixed_point"
REPORT = ROOT / "reports/iir_fixed_point.json"
BENCH = ROOT / "testbenches/tb_iir_filter.vhdl"
SOURCES = ("packages/mypak.vhdl", "modules/iir_filter/iir_filter.vhdl")
DESIGN_SOURCES = ("python control/IIR.py", "python control/fixed.py", "python control/module.py")
CUTOFFS = (1000, 50000, 250000, 1000000, 3000000, 10000000)
PROBES = {"x": ("tb_iir_filter.sig_in", True), "out": ("tb_iir_filter.sig_out", True),
          "state0": ("tb_iir_filter.dut.bq1_sum_ya_0", True),
          "state1": ("tb_iir_filter.dut.bq2_sum_ya_0", True),
          "result": ("tb_iir_filter.dut.result", True)}
VALID = 160
STATE_SCALE = 1 << 11
ALIGNMENT = 1  # Sample input at edge n, branch feeds it into sum_y at edge n+1.


@dataclass(frozen=True)
class Case:
    method: str
    cutoff: int
    amplitude: int
    warmup: int
    record: int
    tail: int

    @property
    def period(self):
        return FS // self.cutoff

    @property
    def window(self):
        start = VALID+self.warmup
        return start, start+self.record

    @property
    def length(self):
        return self.window[1]+self.tail


CASES = {
    "common_10m": Case("zpk", 10_000_000, 8192, 2000, 2000, 2000),
    "archived_50k": Case("archived", 50_000, 8192, 20_000, 10_000, 12_000),
    "zpk_50k_high": Case("zpk", 50_000, 8192, 20_000, 10_000, 12_000),
    "zpk_50k_low": Case("zpk", 50_000, 128, 20_000, 10_000, 12_000),
}


def samples(case):
    if FS % case.cutoff or case.record % case.period:
        raise ValueError("Tone record requires an integer number of coherent periods")
    period = np.rint(case.amplitude*np.sin(2*np.pi*np.arange(case.period)/case.period))
    x = np.zeros(case.length, dtype=np.int64)
    x[VALID:case.window[1]] = np.resize(period.astype(np.int64), case.window[1]-VALID)
    return x


def stimulus(x, packed):
    param = f"{packed:0256X}"
    return "".join(f"{int(n < 16):X} {param} {unsigned(int(code),16):04X}\n"
                   for n, code in enumerate(x))


def trace_csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=["cycle", *PROBES], lineterminator="\n")
    writer.writeheader()
    writer.writerows(dict(cycle=n, **r) for n, r in enumerate(rows))
    return stream.getvalue()


def trace_samples(wave, count):
    return sample_vcd(wave, PROBES, count)


def signals(case, rows, design):
    x = samples(case)
    if len(rows) != case.length or x.tolist() != [r["x"] for r in rows]:
        raise ValueError("RTL stimulus does not match the declared coherent tone")
    dut = MODELS["iir_filter"]()
    model_comparisons = 0
    for n, r in enumerate(rows):
        expected = dut.step({"rst": int(n < 16), "param": design.packed, "sig_in": unsigned(r["x"],16)})
        if n >= VALID:
            if (r["out"] != signed(expected["sig_out"], 16) or
                    r["state0"] != dut.branches[0]["sumy"][0] or
                    r["state1"] != dut.branches[1]["sumy"][0] or
                    r["result"] != signed(r["state0"]+r["state1"], 30)):
                raise ValueError(f"IIR cycle-model comparison failed at cycle {n}")
            model_comparisons += 1
    # Align all mathematical references to the SAME one-cycle feedforward offset.
    delayed = np.r_[np.zeros(ALIGNMENT), x[:-ALIGNMENT]]
    target = signal.sosfilt(design.target, delayed)
    floating = sum(signal.lfilter(b.b, b.denominator, delayed) for b in design.floating)
    fixed = sum(signal.lfilter(b.b, b.denominator, delayed) for b in design.quantized)
    out = np.array([r["out"] for r in rows[VALID:]])
    internal = np.array([r["result"] for r in rows[VALID:]], dtype=float)/STATE_SCALE
    if not np.array_equal(out, np.clip(np.floor(internal), -32768, 32767)):
        raise ValueError("Output conversion does not match the observed signed pre-output word")
    return {"target": target[VALID:], "float": floating[VALID:], "fixed": fixed[VALID:],
            "internal": internal, "rtl": out, "comparison_cycles": model_comparisons}


def stats(x):
    return {"rms": float(np.sqrt(np.mean(np.square(x)))), "mean": float(np.mean(x)),
            "peak_abs": float(np.max(np.abs(x)))}


def rounding_budget(case, rows, design):
    """Reconstruct each observed branch from its operands and local floor errors."""
    x = samples(case)
    n = np.arange(VALID, case.length)
    lo, hi = (index-VALID for index in case.window)
    budget = []
    for branch_id, b in enumerate(design.summary["branches"]):
        state_start = VALID-8
        state = np.array([r[f"state{branch_id}"] for r in rows[state_start:]], dtype=np.int64)
        ff_products = [q*x[n-1-i] for i, q in enumerate(b["q_b"])]
        fb_products = [q*state[n-i-state_start] for i, q in zip((4, 8), b["q_a4_a8"], strict=True)]
        summed = sum(p >> 13 for p in ff_products)+sum(p >> 25 for p in fb_products)
        wrap = (summed+(1 << 29)) % (1 << 30)-(1 << 29)
        if not np.array_equal(wrap, state[n-state_start]):
            raise ValueError(f"Archived IIR recurrence differs from observed branch {branch_id+1}")
        # Local truncation errors in branch-state LSBs; compute from the
        # discarded bits rather than subtracting nearly equal wide products.
        ff = float(np.mean(sum(-(p % (1 << 13)) for p in ff_products)[lo:hi]) / (1 << 13))
        fb = float(np.mean(sum(-(p % (1 << 25)) for p in fb_products)[lo:hi]) / (1 << 25))
        dc_den = b["jury_numerators"][0] / (1 << 25)
        budget.append({"branch": branch_id+1, "dc_denominator": dc_den,
                       "feedforward_mean_floor_error_state_lsb": ff,
                       "feedback_mean_floor_error_state_lsb": fb,
                       "predicted_dc_bias_output_lsb": (ff+fb)/(dc_den*STATE_SCALE),
                       "branch_sum_wrap_samples": int(np.count_nonzero(wrap != summed))})
    return budget


def measure(case, rows, design):
    s = signals(case, rows, design)
    lo, hi = case.window
    window = slice(lo-VALID, hi-VALID)
    target, floating, fixed, internal, rtl = (s[k][window] for k in ("target", "float", "fixed", "internal", "rtl"))
    terms = {"float_design": floating-target, "coefficient_rounding": fixed-floating,
             "internal_arithmetic": internal-fixed, "output_conversion": rtl-internal}
    arithmetic = rtl-fixed
    budget = rounding_budget(case, rows, design)
    tone = np.exp(-2j*np.pi*np.arange(len(rtl))/case.period)
    output_tail = s["rtl"][-512:]
    return {"amplitude_codes": case.amplitude, "cutoff_hz": case.cutoff, "method": case.method,
            "cycles": case.length, "analysis_window": list(case.window),
            "parameter_hex": f"0x{design.packed:0256X}",
            "input_sha256": hashlib.sha256(samples(case).astype("<i2").tobytes()).hexdigest(),
            "rtl_samples": s["comparison_cycles"], "state_samples": 2*s["comparison_cycles"],
            "rtl_mismatches": 0,
            "errors_lsb": {**{name: stats(error) for name, error in terms.items()},
                           "arithmetic_total": stats(arithmetic), "total": stats(rtl-target)},
            "rounding_budget": budget,
            "predicted_internal_dc_bias_lsb": sum(b["predicted_dc_bias_output_lsb"] for b in budget),
            "decomposition_max_closure_error_lsb": float(np.max(np.abs(sum(terms.values())-(rtl-target)))),
            "arithmetic_relative_rms": stats(arithmetic)["rms"]/stats(target)["rms"],
            "rtl_fundamental_lsb": float(2*abs(np.dot(rtl, tone))/len(rtl)),
            "target_fundamental_lsb": float(2*abs(np.dot(target, tone))/len(target)),
            "saturated_output_samples": int(np.count_nonzero((s["internal"] < -32768) | (s["internal"] >= 32768))),
            "last_zero_input_512_min_max_lsb": [int(np.min(output_tail)), int(np.max(output_tail))]}


def cases_and_designs():
    return {(fc, method): build_design(fc, FS, method) for fc in CUTOFFS for method in METHODS}


def audit_archive(archive):
    source_hashes = check_pinned(SOURCES+DESIGN_SOURCES)
    designs = cases_and_designs()
    result = {}
    artifacts = [archive / "toolchain.json"]
    toolchain = json.loads(artifacts[0].read_text())
    for name, case in CASES.items():
        design = designs[(case.cutoff, case.method)]
        vector, wave, table = (archive / (name+suffix) for suffix in (".txt.gz", ".vcd.gz", ".csv.gz"))
        with gzip.open(vector, "rt") as f:
            if f.read() != stimulus(samples(case), design.packed):
                raise ValueError(f"Stimulus bytes differ: {name}")
        rows = trace_samples(wave, case.length)
        with gzip.open(table, "rt") as f:
            if f.read() != trace_csv(rows):
                raise ValueError(f"Stored sample table does not match original VCD: {name}")
        result[name] = measure(case, rows, design)
        artifacts.extend((vector, wave, table))
    return {"name": "iir_fixed_point", "source_commit": SOURCE_COMMIT, "passed": True,
            "toolchain": toolchain, "source_sha256": source_hashes, "testbench_sha256": sha256(BENCH),
            "artifact_sha256": {p.name: sha256(p) for p in artifacts},
            "clock_ns": 4, "sample_ns_within_cycle": 3, "sample_rate_hz": FS,
            "float_complex_budget": FLOAT_COMPLEX_BUDGET, "passband_db_budget": PASSBAND_DB_BUDGET,
            "output_alignment_cycles": ALIGNMENT,
            "coefficient_points": {str(fc): {method: designs[(fc, method)].summary for method in METHODS}
                                   for fc in CUTOFFS},
            "runtime": result,
            "scope": "Coefficient screen and fixed-RTL tone tests only; no universal cutoff, response or physical stability guarantee."}


def generate(ghdl, archive):
    toolchain = {"ghdl": subprocess.check_output([str(ghdl), "--version"], text=True, timeout=30).splitlines()[0],
                 "numpy": np.__version__, "scipy": scipy.__version__}
    designs = cases_and_designs()
    check_pinned(SOURCES)
    with tempfile.TemporaryDirectory(prefix="thesis-iir-fixed-") as temp:
        build = Path(temp)
        (build / "toolchain.json").write_text(json.dumps(toolchain, indent=2)+"\n")
        paths = [PINNED / "sources" / name for name in SOURCES]
        log = []
        command([ghdl, "-a", "--std=08", *paths, BENCH], build, log)
        command([ghdl, "-e", "--std=08", "tb_iir_filter"], build, log)
        opts = build / "probes.txt"
        opts.write_text("$ version 1.1\n"+"".join("/"+p.replace(".", "/")+"\n" for p, _ in PROBES.values()))
        for name, case in CASES.items():
            design = designs[(case.cutoff, case.method)]
            vector = stimulus(samples(case), design.packed)
            (build / "stimulus.txt").write_text(vector)
            write_gzip(build / f"{name}.txt.gz", vector)
            wave = build / f"{name}.vcd.gz"
            command([ghdl, "-r", "--std=08", "tb_iir_filter", "--assert-level=error",
                     f"--read-wave-opt={opts}", f"--vcdgz={wave}"], build, log)
            rows = trace_samples(wave, case.length)
            with (build / "rtl.csv").open() as stream:
                for n, pair in enumerate(csv.reader(stream)):
                    if int(pair[0]) != n or (n >= VALID and signed(int(pair[1],16),16) != rows[n]["out"]):
                        raise ValueError(f"Testbench output and VCD differ: {name}, cycle {n}")
            write_gzip(build / f"{name}.csv.gz", trace_csv(rows))
        report = audit_archive(build)
        archive.mkdir(parents=True, exist_ok=True)
        for artifact in report["artifact_sha256"]:
            shutil.copyfile(build / artifact, archive / artifact)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Read-only recomputation from retained VCD")
    parser.add_argument("--output", type=Path, help="Save an independent evidence bundle")
    bundled = ROOT / ".tools/ghdl/bin/ghdl"
    parser.add_argument("--ghdl", default=str(bundled) if bundled.is_file() else shutil.which("ghdl") or "ghdl")
    args = parser.parse_args()
    archive = args.output or ARCHIVE
    report_path = archive / "iir_fixed_point.json" if args.output else REPORT
    if args.check:
        report = audit_archive(archive)
        if report != json.loads(report_path.read_text()):
            raise ValueError("Archived IIR report does not match re-audit")
    else:
        report = generate(args.ghdl, archive)
        report_path.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)+"\n")
    print(json.dumps({n: {k: c[k] for k in ("rtl_samples", "state_samples", "rtl_fundamental_lsb",
                                          "arithmetic_relative_rms", "saturated_output_samples")}
                      for n, c in report["runtime"].items()}, indent=2))


if __name__ == "__main__":
    main()
