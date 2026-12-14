#!/usr/bin/env python3
"""Archive and audit SCALO accuracy, digital LO convergence and command boundaries."""

import argparse
import csv
from dataclasses import dataclass
import gzip
import hashlib
import io
import json
from math import sqrt
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

from models import MODELS
from models.fixed import signed, unsigned
from run import command, write_gzip
from vcd_utils import sample_vcd

ROOT = Path(__file__).resolve().parent
PINNED = ROOT / "latest_revision"
ARCHIVE = ROOT / "experiments/scalo_study"
REPORT = ROOT / "reports/scalo_study.json"
BENCH = ROOT / "testbenches/tb_scalo_study.vhdl"
COMMIT = "f2116d4d99a91e940784ed300508ca394c7a79ab"
SOURCES = ("packages/mypak.vhdl", "modules/SCALO_state_machine/SCALO_state_machine.vhdl",
           "modules/accumulator/accumulator.vhdl")
CLOCK_NS, SAMPLE_NS = 4, 3
PHASE_BITS, WINDOW, DIVISOR = 16, 255, 256
RESET, REARM, WARM, VALID, START = 16, 24, 32, 48, 160
HZ_PER_CODE = (1e9 / CLOCK_NS) / (1 << PHASE_BITS)
LO_RATIO, LO_BASE_STEP = 8, 4096
JITTER_AMPLITUDE, JITTER_SEED, JITTER_RANGE = 32, 20261206, (500, 1500)
JUMP_CYCLE = 650
PROBES = {name: (f"tb_scalo_study.{path}", is_signed) for name, path, is_signed in (
    ("reset", "rst", False), ("command", "command", False),
    ("stimulus", "stimulus_phase", True), ("phase", "sampled_phase", True),
    ("lo", "fast_phase", True), ("bias", "bias", True), ("gate", "pid_reset", False),
    ("diff", "dut.phase_diff", True), ("sum", "dut.sum", True),
    ("counter", "dut.calibrating_counter", False),
)}


@dataclass(frozen=True)
class Case:
    step: int
    cycles: int = 1000
    lock: tuple = ((700, 920),)
    loopback: bool = False
    jitter: bool = False
    jump: bool = False


REPEATED = ((700, 860), (1150, 1310), (1600, 1760))
CASES = {
    "steady_pos": Case(192),
    "steady_neg": Case(-192),
    "early_window": Case(192, lock=((280, 520),)),
    "jitter": Case(256, cycles=1700, jitter=True),
    "phase_jump": Case(192, jump=True),
    "just_inside": Case(32767),
    "half_pos": Case(32768),
    "half_neg": Case(-32768),
    "retrigger": Case(192, lock=((700, 710), (750, 920))),
    "bias_wrap": Case(-20000, cycles=1390, lock=((700, 900), (1050, 1280))),
    "ideal_lo_pos": Case(2048, cycles=2050, lock=REPEATED, loopback=True),
    "ideal_lo_neg": Case(-2048, cycles=2050, lock=REPEATED, loopback=True),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_hashes():
    manifest = json.loads((PINNED / "source_manifest.json").read_text())
    require(manifest["source_commit"] == COMMIT, "Wrong SCALO RTL revision")
    expected = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
    result = {name: digest(PINNED / "sources" / name) for name in SOURCES}
    require(result == {name: expected[name] for name in SOURCES}, "SCALO/ACCM RTL hash differs")
    return result


def steady_correction(step):
    return WINDOW * signed(-step, PHASE_BITS) // DIVISOR


def jitter_codes(length):
    rng = random.Random(JITTER_SEED)
    return [0]*START + [rng.randint(-JITTER_AMPLITUDE, JITTER_AMPLITUDE)
                        for _ in range(length - START)]


def stimuli(case):
    noise = jitter_codes(case.cycles) if case.jitter else [0]*case.cycles
    step = LO_BASE_STEP-case.step if case.loopback else case.step
    for n in range(case.cycles):
        phase = step*max(0, n-START+1) + noise[n]
        if case.jump and n >= JUMP_CYCLE:
            phase += 1 << (PHASE_BITS-1)
        # The ACCM increment pipeline is not reset. Clock it first, then
        # synchronously clear phase/state before admitting any samples.
        rst = int(n < RESET or REARM <= n < WARM)
        yield (rst, int(any(lo <= n < hi for lo, hi in case.lock)), signed(phase, PHASE_BITS))


def stimulus_text(inputs):
    return "".join(f"{reset:X} {cmd:016X} {unsigned(phase, PHASE_BITS):04X}\n" for reset, cmd, phase in inputs)


def trace_csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=["cycle", *PROBES], lineterminator="\n")
    writer.writeheader()
    writer.writerows(dict(cycle=n, **row) for n, row in enumerate(rows))
    return stream.getvalue()


def compare_trace(name, case, inputs, rows):
    dut = MODELS["SCALO_state_machine"]()
    diffs = []
    previous_phase = 0
    for n, (row, (rst, cmd, phase)) in enumerate(zip(rows, inputs, strict=True)):
        require((row["reset"], row["command"], row["stimulus"]) == (rst, cmd, phase),
                f"{name}: archived input differs at {n}")
        if n < REARM:
            continue
        sample = 0 if rst else row["phase"]
        require(sample is not None, f"{name}: unknown phase after reset at {n}")
        diffs.append(0 if rst else signed(previous_phase-sample, PHASE_BITS))
        previous_phase = sample
        ports = dut.step({"rst": rst, "param": cmd, "phase_in": sample})
        if n < VALID:
            continue
        if case.loopback:
            # No-input-buffer ACCM: bias to fast phase increment is three edges.
            lo_step = signed(row["lo"]-rows[n-1]["lo"], PHASE_BITS)
            require(lo_step == signed(LO_BASE_STEP+rows[n-3]["bias"], PHASE_BITS)
                    and sample == signed(rows[n-1]["lo"]-phase, PHASE_BITS),
                    f"{name}: ACCM scale/sampling differs at {n}")
        else:
            require(sample == phase, f"{name}: direct phase probe differs at {n}")
        i = n-REARM
        expected = (signed(ports["phase_out"], PHASE_BITS), ports["pid_reset_out"],
                    dut.counter, diffs[i], sum(diffs[max(0, i-WINDOW-1):i-1]))
        actual = tuple(row[k] for k in ("bias", "gate", "counter", "diff", "sum"))
        require(expected == actual and (dut.difference, dut.total) == actual[3:],
                f"{name}: ports, bit model or independent finite window differ at {n}")


def measure_jitter(case, rows):
    lo, hi = JITTER_RANGE
    trace = rows[lo:hi]
    noise = jitter_codes(case.cycles)
    raw = [row["diff"]+case.step for row in trace]
    summed = [row["sum"]+WINDOW*case.step for row in trace]
    identity_error = max(abs(summed[n-lo] - (noise[n-WINDOW-2]-noise[n-2])) for n in range(lo, hi))
    quantized = [row["sum"] // DIVISOR for row in trace]
    return {"cycles": list(JITTER_RANGE), "phase_jitter_amplitude_codes": JITTER_AMPLITUDE,
            "seed": JITTER_SEED, "endpoint_identity_max_error_codes": identity_error,
            "raw_noise_rms_codes": sqrt(sum(v*v for v in raw)/len(raw)),
            "window_noise_rms_codes": sqrt(sum(v*v for v in summed)/len(summed))/DIVISOR,
            "window_noise_peak_codes": max(map(abs, summed))/DIVISOR,
            "candidate_codes": sorted(set(quantized)),
            "candidate_counts": {str(k): quantized.count(k) for k in sorted(set(quantized))}}


def measured_slopes(case, rows):
    def slope(window):
        deltas = {-rows[n]["diff"] for n in window}
        require(len(deltas) == 1, f"Residue did not plateau over {window}")
        return deltas.pop()

    before = range(case.lock[0][0]-64, case.lock[0][0])
    # Read the new plateau after the estimator window has had time to refill.
    after = [range(lo+300, lo+340) for lo, _ in case.lock]
    return [slope(w) for w in (before, *after)]


def measure(name, case, rows, inputs):
    compare_trace(name, case, inputs, rows)
    requests, releases, reacquires, release_age = [], [], [], []
    for n in range(VALID, len(rows)):
        row, old = rows[n], rows[n-1]
        if row["command"] and not old["command"]:
            trial_sum = old["sum"]
            bias_before_wrap = old["bias"] + trial_sum // DIVISOR
            requests.append({"cycle": n, "sampled_sum": trial_sum, "bias_code": row["bias"],
                             "unwrapped_bias_code": bias_before_wrap,
                             "bias_wrapped": row["bias"] != bias_before_wrap})
        if old["gate"] == 1 and row["gate"] == 0:
            releases.append(n)
            release_age.append(n-requests[-1]["cycle"])
        elif old["gate"] == 0 and row["gate"] == 1:
            reacquires.append(n)
    sample_count = len(rows)-VALID
    result = {"mode": "scalo_accm_digital" if case.loopback else "forced_phase",
              "true_initial_step": case.step, "stimulus_cycles": case.cycles,
              "compared_port_samples": 2*sample_count, "compared_internal_samples": 3*sample_count,
              "mismatches": 0, "requests": requests, "feedback_release_cycles": releases,
              "feedback_reset_cycles": reacquires, "released_after_last_request_cycles": release_age,
              "final_bias_code": rows[-1]["bias"], "final_gate": rows[-1]["gate"]}
    if not case.loopback:
        result["full_window_correction_code"] = steady_correction(case.step)
        for request in requests:
            fresh = min(WINDOW, max(0, request["cycle"]-START-2))
            raw_residual = case.step + request["bias_code"]
            request.update({"fresh_differences": fresh, "raw_residual_codes": raw_residual,
                            "raw_residual_hz": raw_residual*HZ_PER_CODE})
    if name in ("steady_pos", "early_window"):
        first = next(n for n in range(START, len(rows)) if rows[n]["sum"] == -WINDOW*case.step)
        result.update({"first_full_estimate_cycle": first, "first_full_request_cycle": first+1})
    if case.jitter:
        result["jitter"] = measure_jitter(case, rows)
    if case.jump:
        affected = [n for n in range(START+WINDOW+2, len(rows)) if rows[n]["sum"] != -WINDOW*case.step]
        result.update({"contaminated_sum_cycles": len(affected), "contaminated_range": [affected[0], affected[-1]+1]})
    if case.loopback:
        slopes = measured_slopes(case, rows)
        require(all(new == old//DIVISOR for old, new in zip(slopes, slopes[1:])),
                f"{name}: integer residual map failed")
        result.update({"measured_residual_slopes": slopes, "residual_hz": [s*HZ_PER_CODE for s in slopes],
                       "fast_lo_scale_matches_bias": True})
    return result


def audit_archive(archive):
    hashes = source_hashes()
    artifacts = [archive / "toolchain.json"]
    toolchain = json.loads(artifacts[0].read_text())
    records = {}
    for name, case in CASES.items():
        inputs = list(stimuli(case))
        vector, wave, table = (archive / (name+suffix) for suffix in (".txt.gz", ".vcd.gz", ".csv.gz"))
        with gzip.open(vector, "rt") as f:
            require(f.read() == stimulus_text(inputs), f"{name}: archived stimulus differs")
        rows = sample_vcd(wave, PROBES, case.cycles, CLOCK_NS, SAMPLE_NS)
        with gzip.open(table, "rt") as f:
            require(f.read() == trace_csv(rows), f"{name}: CSV does not match sampled VCD")
        records[name] = {**measure(name, case, rows, inputs), "input_sha256": digest(vector)}
        artifacts.extend((vector, wave, table))
    return {"passed": True, "source_commit": COMMIT, "source_sha256": hashes,
            "testbench_sha256": digest(BENCH), "toolchain": toolchain,
            "artifact_sha256": {p.name: digest(p) for p in artifacts},
            "clock_ns": CLOCK_NS, "sample_ns_within_cycle": SAMPLE_NS, "slope_starts_cycle": START,
            "difference_window": WINDOW, "fixed_divisor": DIVISOR, "fast_lo_ratio": LO_RATIO,
            "hz_per_code_at_fast_lo": HZ_PER_CODE, "cases": records,
            "scope": "Unmodified SCALO/ACCM RTL; direct phase and ideal digital beat only, no detector or physical loop."}


def generate(ghdl, archive):
    source_hashes()
    version = subprocess.check_output([str(ghdl), "--version"], text=True, timeout=30).splitlines()[0]
    with tempfile.TemporaryDirectory(prefix="thesis-scalo-") as temp:
        build = Path(temp)
        (build / "toolchain.json").write_text(json.dumps({"ghdl": version}, indent=2)+"\n")
        sources = [PINNED / "sources" / name for name in SOURCES]
        log = []
        command([ghdl, "-a", "--std=08", *sources, BENCH], build, log)
        command([ghdl, "-e", "--std=08", "tb_scalo_study"], build, log)
        opts = build / "probes.txt"
        opts.write_text("$ version 1.1\n"+"".join("/"+p.replace(".", "/")+"\n" for p, _ in PROBES.values()))
        for name, case in CASES.items():
            raw = stimulus_text(stimuli(case))
            (build / "stimulus.txt").write_text(raw)
            write_gzip(build / f"{name}.txt.gz", raw)
            wave = build / f"{name}.vcd.gz"
            command([ghdl, "-r", "--std=08", "tb_scalo_study", f"-gCONNECT_LO={str(case.loopback).lower()}",
                     "--assert-level=error", f"--read-wave-opt={opts}", f"--vcdgz={wave}"], build, log)
            table = sample_vcd(wave, PROBES, case.cycles, CLOCK_NS, SAMPLE_NS)
            write_gzip(build / f"{name}.csv.gz", trace_csv(table))
        report = audit_archive(build)
        archive.mkdir(parents=True, exist_ok=True)
        for artifact in report["artifact_sha256"]:
            shutil.copyfile(build / artifact, archive / artifact)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Recompute metrics from the archived waveforms")
    parser.add_argument("--output", type=Path, help="Save/recheck an independent experiment directory")
    bundled = ROOT / ".tools/ghdl/bin/ghdl"
    parser.add_argument("--ghdl", default=str(bundled) if bundled.is_file() else shutil.which("ghdl") or "ghdl")
    args = parser.parse_args()
    archive = args.output or ARCHIVE
    report_path = archive / "scalo_study.json" if args.output else REPORT
    if args.check:
        report = audit_archive(archive)
        require(report == json.loads(report_path.read_text()), "SCALO report does not match re-audit")
    else:
        report = generate(args.ghdl, archive)
        report_path.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    cases = report["cases"]
    print(f"{len(cases)} SCALO cases; "
          f"{sum(c['compared_port_samples'] for c in cases.values()):,} port samples and "
          f"{sum(c['compared_internal_samples'] for c in cases.values()):,} internal samples without mismatch.")


if __name__ == "__main__":
    main()
