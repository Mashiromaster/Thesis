#!/usr/bin/env python3
"""Generate/audit PDH numerical loop data and a separate 4 ns PDH RTL port replay."""

import argparse
import csv
from dataclasses import asdict
import gzip
import hashlib
import io
import json
from math import log10
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
import scipy

from models import MODELS
from models.fixed import registers, unsigned
from pdh_plant import (
    DEFAULTS, FPGA_CLOCK_HZ, PRESETS, STEP_S, TAIL_START_S, TRACE_FIELDS,
    characterize_optics, linear_metrics, simulate, summarize,
)
from run import command, write_gzip


ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "experiments/pdh_closed_loop"
REPORT = ROOT / "reports/pdh_closed_loop.json"
PINNED = ROOT / "latest_revision"
COMMIT = "f2116d4d99a91e940784ed300508ca394c7a79ab"
SOURCES = ("packages/mypak.vhdl", "modules/pdh_state_machine/pdh_state_machine.vhdl",
           "modules/pid_controller/pid_controller.vhdl")
BENCH = ROOT / "testbenches/tb_pdh_state_machine.vhdl"
ARTEFACTS = ("toolchain.json", "traces.csv.gz", "handoff_stimulus.txt.gz", "handoff_rtl.csv.gz")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    manifest = json.loads((PINNED / "source_manifest.json").read_text())
    expected = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
    paths = [PINNED / "sources" / name for name in SOURCES]
    hashes = dict(zip(SOURCES, map(digest, paths), strict=True))
    require(manifest["source_commit"] == COMMIT and hashes == {name: expected[name] for name in SOURCES},
            "Pinned PDH or PID source differs")
    return paths, hashes


def prepare_replay(trace):
    p = DEFAULTS
    release, = np.flatnonzero(trace["controller_enable"] > np.r_[0, trace["controller_enable"][:-1]])
    enter = p.power_code(p.capture_watts)
    below = trace["power_code"] < enter
    first = release-1
    require(below[first], "Handover lacks a qualifying power sample")
    while first > 0 and below[first-1]:
        first -= 1
    start, end = max(0, int(first)-8), int(release)+12
    clocks = round(p.dt*FPGA_CLOCK_HZ)
    power = np.repeat(trace["power_code"][start:end].astype(int), clocks)
    scan = np.repeat(trace["scan_code"][start:end].astype(int), clocks)
    require(first > start and (first-start)*clocks > 16, "Replay window must start above threshold")
    words = {1: p.power_code(p.loss_watts), 2: enter, 3: p.enter_cycles, 4: p.loss_cycles}
    off, on = registers(words), registers({0: 1, **words})
    rows = [(int(n < 8), off if n < 16 else on, int(x), int(y))
            for n, (x, y) in enumerate(zip(power, scan, strict=True))]
    return rows, {"source_macro_slice": [start, end], "start_s": float(trace["time_s"][start]),
                  "macro_handoff_s": float(trace["time_s"][release]),
                  "first_below_cycle": (int(first)-start)*clocks}


def replay_text(inputs):
    return "".join(f"{rst:X} {word:064X} {unsigned(x,16):04X} {unsigned(y,16):04X}\n"
                   for rst, word, x, y in inputs)


def measure_replay(inputs, observed, anchor, hashes):
    dut = MODELS["pdh_state_machine"]()
    releases = []
    old = 1
    for n, ((rst, param, power, scan), words) in enumerate(zip(inputs, csv.reader(io.StringIO(observed)), strict=True)):
        cycle, pid, mixer, pause = map(int, words)
        model = dut.step({"rst": rst, "param": param, "sig_in": unsigned(power, 16),
                          "saw_input": unsigned(scan, 16)})
        require(cycle == n and (pid, mixer, pause) == tuple(model.values()),
                f"PDH RTL port replay differs at cycle {n}")
        if old == 1 and pid == 0:
            releases.append(n)
        old = pid
    require(len(releases) == 1, "Expected one raw-gate release")
    release = releases[0]
    waited = release-anchor["first_below_cycle"]
    delta = anchor["macro_handoff_s"]-(anchor["start_s"]+release/FPGA_CLOCK_HZ)
    require(waited == DEFAULTS.enter_cycles+1 and abs(delta) <= DEFAULTS.dt+1e-12,
            "RTL handoff no longer agrees with the power threshold and sample-grid allowance")
    return {**anchor, "source_commit": COMMIT, "source_sha256": hashes,
            "testbench_sha256": digest(BENCH), "first_release_cycle": release,
            "first_below_to_release_cycles": waited, "macro_minus_rtl_release_s": delta,
            "clock_s": 1/FPGA_CLOCK_HZ, "compared_port_samples": 3*len(inputs), "mismatch_samples": 0,
            "scope": "Off-line manual mode RTL port replay using held power/scan codes; no feedback into optical solver."}


def trace_text(traces):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("case", *TRACE_FIELDS))
    for name, trace in traces.items():
        writer.writerows((name, *(f"{v:.14g}" for v in row))
                         for row in zip(*(trace[key] for key in TRACE_FIELDS), strict=True))
    return stream.getvalue()


def read_trace_cases(archive=ARCHIVE):
    traces = {name: [] for name in PRESETS}
    with gzip.open(archive / "traces.csv.gz", "rt") as f:
        for row in csv.DictReader(f):
            traces[row["case"]].append([float(row[field]) for field in TRACE_FIELDS])
    return {name: dict(zip(TRACE_FIELDS, np.asarray(rows).T, strict=True)) for name, rows in traces.items()}


def evaluate(archive, traces=None):
    _, hashes = sources()
    if traces is None:
        traces = {name: simulate(c) for name, c in PRESETS.items()}
    with gzip.open(archive / "traces.csv.gz", "rt") as f:
        require(f.read() == trace_text(traces), "Numerical traces differ from the regenerated loop")
    inputs, limits = prepare_replay(traces["nominal"])
    with gzip.open(archive / "handoff_stimulus.txt.gz", "rt") as f:
        require(f.read() == replay_text(inputs), "RTL replay input differs from the numerical trace")
    with gzip.open(archive / "handoff_rtl.csv.gz", "rt") as f:
        replay = measure_replay(inputs, f.read(), limits, hashes)
    cases = {name: summarize(trace) for name, trace in traces.items()}
    nominal = cases["nominal"]
    fine = summarize(simulate(PRESETS["nominal"], dt=DEFAULTS.dt/2))
    return {
        "passed": True, "evidence_type": "numerical_plant_and_separate_rtl_replay", "physical_measurement": False,
        "toolchain": json.loads((archive / "toolchain.json").read_text()),
        "artifact_sha256": {name: digest(archive / name) for name in ARTEFACTS},
        "plant_model_sha256": digest(ROOT / "pdh_plant.py"),
        "model_parameters": asdict(DEFAULTS), "case_settings": {n: asdict(c) for n, c in PRESETS.items()},
        "register_word_mapping": {"kp_code_per_code": DEFAULTS.kp, "ki_code_per_code_per_second": DEFAULTS.ki_per_s,
                                  "fpga_clock_hz": FPGA_CLOCK_HZ, "integrator_update_hz": FPGA_CLOCK_HZ/2,
                                  "manual_enter_code": DEFAULTS.power_code(DEFAULTS.capture_watts),
                                  "manual_loss_code": DEFAULTS.power_code(DEFAULTS.loss_watts)},
        "analysis": {"tail_window_s": [TAIL_START_S, DEFAULTS.end_s], "disturbance_step_time_s": STEP_S,
                     "disturbance_step_hz": 28000,
                     "scenario_rms_reduction_db": 20*log10(cases["open_loop"]["tail_rms_hz"]/nominal["tail_rms_hz"]),
                     "half_time_step_s": DEFAULTS.dt/2, "half_time_step_nominal": fine,
                     "scope": "Deterministic residual, not a noise PSD, linewidth or capture-probability measurement."},
        "optics": characterize_optics(DEFAULTS),
        "linear": {name: linear_metrics(PRESETS[name]) for name in ("nominal", "long_delay")},
        "cases": cases, "rtl_replay": replay,
    }


def generate(archive, ghdl):
    paths, _ = sources()
    traces = {name: simulate(c) for name, c in PRESETS.items()}
    inputs, _ = prepare_replay(traces["nominal"])
    with tempfile.TemporaryDirectory(prefix="thesis-pdh-loop-") as tmp:
        work = Path(tmp)
        stim = replay_text(inputs)
        (work / "stimulus.txt").write_text(stim)
        log = []
        command([ghdl, "-a", "--std=08", *paths[:2], BENCH], work, log)
        command([ghdl, "-e", "--std=08", "tb_pdh_state_machine"], work, log)
        command([ghdl, "-r", "--std=08", "tb_pdh_state_machine", "--assert-level=error"], work, log)
        versions = {"ghdl": subprocess.check_output([str(ghdl), "--version"], text=True, timeout=30).splitlines()[0],
                    "numpy": np.__version__, "scipy": scipy.__version__}
        (work / "toolchain.json").write_text(json.dumps(versions, indent=2)+"\n")
        write_gzip(work / "traces.csv.gz", trace_text(traces))
        write_gzip(work / "handoff_stimulus.txt.gz", stim)
        write_gzip(work / "handoff_rtl.csv.gz", (work / "rtl.csv").read_text())
        report = evaluate(work, traces)
        archive.mkdir(parents=True, exist_ok=True)
        for name in ARTEFACTS:
            shutil.copyfile(work / name, archive / name)
        return report


def verify_archive(archive=ARCHIVE, report_path=REPORT):
    result = evaluate(archive)
    require(result == json.loads(report_path.read_text()), "Saved PDH loop report differs from re-audit")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare against archives without running GHDL")
    parser.add_argument("--output", type=Path, help="Save/check an independent replay and analysis directory")
    bundled = ROOT / ".tools/ghdl/bin/ghdl"
    parser.add_argument("--ghdl", default=str(bundled) if bundled.is_file() else shutil.which("ghdl") or "ghdl")
    args = parser.parse_args()
    archive = args.output or ARCHIVE
    report_path = archive / "pdh_closed_loop.json" if args.output else REPORT
    if args.check:
        report = verify_archive(archive, report_path)
    else:
        report = generate(archive, args.ghdl)
        report_path.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    print(json.dumps({"cases": len(report["cases"]), "closed_to_open_rms_improvement_db":
                      report["analysis"]["scenario_rms_reduction_db"], "rtl_replay": report["rtl_replay"]}, indent=2))


if __name__ == "__main__":
    main()
