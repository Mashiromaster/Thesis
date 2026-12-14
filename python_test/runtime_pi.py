#!/usr/bin/env python3
"""Run and audit the pinned fixed-hardware FIR/IIR switching experiment with PI."""

import argparse
import csv
import gzip
import hashlib
import io
import json
from math import sin, tau
from pathlib import Path
import shutil
import subprocess
import tempfile

from latest_revision.reference_models import PipelinedParameterRAM, PipelinedRouter
from models import MODELS
from models.fixed import registers, signed, unsigned
from run import command, write_gzip
from vcd_utils import sample_vcd

ROOT = Path(__file__).resolve().parent
LATEST = ROOT / "latest_revision"
ARCHIVE = ROOT / "experiments/runtime_pi"
REPORT = ROOT / "reports/runtime_pi.json"
BENCH = ROOT / "testbenches/tb_runtime_pi.vhdl"
COEFFICIENTS = LATEST / "results/vectors/runtime_aba_parameters.txt"
SOURCE_COMMIT = "f2116d4d99a91e940784ed300508ca394c7a79ab"
SOURCES = (
    "packages/mypak.vhdl", "parameter_ram.vhdl",
    "modules/signal_router/signal_router.vhdl", "modules/fir_filter/fir_filter.vhdl",
    "modules/iir_filter/iir_filter.vhdl", "modules/pid_controller/pid_controller.vhdl",
)
CASES = ("retain", "reset", "always_a")
CLOCK_NS, SAMPLE_OFFSET_NS = 4, 3
CYCLES, VALID_FROM = 1792, 160
SWITCHES, RESET_CYCLES = (620, 1180), 16
RETURN_WINDOW = (1280, 1408)
DC_OFFSET, GAIN_P, GAIN_I, LIMIT = 1024, 1 << 16, 1 << 25, 20000
# Outputs 0/1 receive the common input; output 2 selects FIR or IIR;
# output 3 monitors the PID. Control outputs 0 and 1 are marker and reset.
DATA_A, DATA_B = 0x43414040, 0x43424040
PROBES = {
    "fir": ("fir_out", True), "iir": ("iir_out", True), "pid": ("pid_out", True),
    "pid_input": ("pid_input", True), "monitor": ("monitor", True),
    "route_word": ("route_word", False), "control_word": ("control_word", False),
    "read_data": ("read_data", False), "read_valid": ("read_valid", False),
    "marker": ("marker", False), "pid_reset": ("pid_reset", False),
    "integral": ("pid.integral", True),
}
PORTS = tuple(k for k in PROBES if k != "integral")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_sources():
    manifest = json.loads((LATEST / "source_manifest.json").read_text())
    require(manifest["source_commit"] == SOURCE_COMMIT, "Wrong RTL revision")
    pinned = {item["path"]: item["sha256"] for item in manifest["files"]}
    files = [LATEST / "sources" / path for path in SOURCES]
    for name, path in zip(SOURCES, files, strict=True):
        require(digest(path) == pinned[name], f"Archived RTL hash differs: {name}")
    return files


def parameters():
    # Copy exactly the FIR/IIR coefficients used by the pinned P-only experiment.
    fir, iir, _ = [int(word, 16) for word in COEFFICIENTS.read_text().split()]
    pi = registers({0: GAIN_P, 1: GAIN_I, 4: LIMIT, 5: LIMIT, 7: 1})
    return fir, iir, pi


def parameter_text(params):
    fir, iir, pi = params
    return f"{fir:01024X} {iir:0256X} {pi:064X}\n"


def control_word(mark_b, reset):
    return (0x4200 if reset else 0x4000) | (0x42 if mark_b else 0x41)


def read_address(cycle):
    return (cycle // 8 % 2) * 16


def stimuli(case):
    require(case in CASES, f"Unknown experiment case: {case}")
    choose_b = case != "always_a"
    strobe_reset = case == "reset"
    first, second = SWITCHES
    writes = {
        40: (0, DATA_A), 44: (16, control_word(False, False)),
        first - 20: (0, DATA_B if choose_b else DATA_A),
        first - 16: (16, control_word(choose_b, strobe_reset)),
        first + 8: (16, control_word(choose_b, False)),
        second - 20: (0, DATA_A), second - 16: (16, control_word(False, strobe_reset)),
        second + 8: (16, control_word(False, False)),
    }
    commits = {48, first, first + RESET_CYCLES, second, second + RESET_CYCLES}
    address = data = 0
    for n in range(CYCLES):
        if n in writes:
            address, data = writes[n]
        phase = n % 64
        x = DC_OFFSET + round(9000*sin(tau*phase/64) + 4000*sin(tau*12*phase/64))
        yield {"rst": int(n < 16), "sig_in": unsigned(x, 16), "waddr_in": address,
               "wdata_in": data, "wmask_in": 0xFFFFFFFF, "wen_in": int(n in writes),
               "wval_in": int(n in commits), "raddr_in": read_address(n), "ren_in": 1}


def stimulus_text(rows):
    return "".join(f"{r['rst']:X} {r['sig_in']:04X} {r['wdata_in']:08X} {r['waddr_in']:02X} "
                   f"{r['wen_in']:X} {r['wval_in']:X} {r['raddr_in']:02X}\n" for r in rows)


def reference(case, params):
    fp, ip, pp = params
    fir, iir, pid = (MODELS[key]() for key in ("fir_filter", "iir_filter", "pid_controller"))
    ram, router = PipelinedParameterRAM(1024), PipelinedRouter()
    bank = controls = fir_out = iir_out = pid_out = exposed = 0
    for cycle, row in enumerate(stimuli(case)):
        rst = row["rst"]
        new_ram = ram.step(row)
        new_router = router.step({"rst": rst, "param": exposed, "ctrl_in": 4,
                                  "sig_in": row["sig_in"] | fir_out << 16 | iir_out << 32 | pid_out << 48})
        fir_out = fir.step({"rst": rst, "param": fp, "sig_in": bank & 65535})["sig_out"]
        iir_out = iir.step({"rst": rst, "param": ip, "sig_in": (bank >> 16) & 65535})["sig_out"]
        # The state update samples the OLD routed reset at the edge. With
        # buf_none the output gate responds to the NEW reset after that edge.
        pid.step({"rst": rst, "param": pp, "error_in": (bank >> 32) & 65535,
                  "auto_reset_in": (controls >> 1) & 1})
        bank, controls = new_router["sig_out"], new_router["ctrl_out"]
        exposed = new_ram["ram_data_out"]
        pid_reset = (controls >> 1) & 1
        pid_out = 0 if rst or pid_reset else unsigned(pid.output, 16)
        yield {"cycle": cycle, "fir": signed(fir_out, 16), "iir": signed(iir_out, 16),
               "pid": signed(pid_out, 16), "pid_input": signed(bank >> 32, 16),
               "monitor": signed(bank >> 48, 16), "route_word": exposed & 0xFFFFFFFF,
               "control_word": (exposed >> 512) & 0xFFFFFFFF, "read_data": new_ram["rdata_out"],
               "read_valid": new_ram["rval_out"], "marker": controls & 1,
               "pid_reset": pid_reset, "integral": pid.integral}


def sample_trace(path):
    suffixes = {key: (f"tb_runtime_pi.{suffix}", is_signed)
                for key, (suffix, is_signed) in PROBES.items()}
    return [dict(cycle=n, **row) for n, row in enumerate(
        sample_vcd(path, suffixes, CYCLES, CLOCK_NS, SAMPLE_OFFSET_NS))]


def trace_text(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=["cycle", *PROBES], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def load_trace(path):
    with gzip.open(path, "rt", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == ["cycle", *PROBES], f"Unexpected trace header: {path}")
        rows = [{key: int(value) if value else None for key, value in row.items()} for row in reader]
    require([r["cycle"] for r in rows] == list(range(CYCLES)), f"Non-contiguous trace: {path}")
    return rows


def verify_pairs(traces, params):
    report = {"from_cycle": VALID_FROM, "ports": list(PORTS), "integral_probes": ["pid.integral"],
              "port_samples": 0, "integral_samples": 0, "port_mismatches": 0, "integral_mismatches": 0}
    first = None
    for case, actual in traces.items():
        for observed, predicted in zip(actual, reference(case, params), strict=True):
            if predicted["cycle"] < VALID_FROM:
                continue
            for key in PROBES:
                category = "integral" if key == "integral" else "port"
                report[category + "_samples"] += 1
                if observed[key] != predicted[key]:
                    report[category + "_mismatches"] += 1
                    if first is None:
                        first = (case, key, predicted["cycle"], observed[key], predicted[key])
    require(first is None, f"RTL/model mismatch (case, signal, cycle, RTL, model): {first}")
    return report


def analyze(traces):
    """Check the causal contrasts in addition to exact cycle-model agreement."""
    require(set(traces) == set(CASES), "All three control cases are required")
    retain, reset, baseline = (traces[name] for name in CASES)
    require(all(len(rows) == CYCLES for rows in traces.values()), "Unexpected trace length")
    for n in range(VALID_FROM, CYCLES):
        require(all(retain[n][k] == reset[n][k] == baseline[n][k] for k in ("fir", "iir")),
                f"Filter branches do not have identical histories: cycle {n}")
        require(retain[n]["pid_input"] == reset[n]["pid_input"],
                f"Reset policy changed the selected data: cycle {n}")
        require(baseline[n]["route_word"] == DATA_A, f"Always-A route changed: cycle {n}")
    require(all(retain[n]["integral"] == reset[n]["integral"] == baseline[n]["integral"]
                and retain[n]["monitor"] == reset[n]["monitor"] == baseline[n]["monitor"]
                for n in range(VALID_FROM, SWITCHES[0])), "Initial states or control outputs differ")

    events, reset_intervals = [], []
    for index, commit in enumerate(SWITCHES):
        to_b = index == 0
        old_word, target = (DATA_A, DATA_B) if to_b else (DATA_B, DATA_A)
        new_source, old_source = ("iir", "fir") if to_b else ("fir", "iir")
        effective = next((n for n in range(commit, commit+16) if retain[n]["route_word"] == target), None)
        require(effective is not None, f"No active route update after commit at cycle {commit}")
        routed = next((n for n in range(effective, commit+16) if retain[n]["marker"] == int(to_b)), None)
        require(routed is not None, f"No routed source marker after commit at cycle {commit}")
        require(effective-commit == 3 and routed-commit == 6, "Unexpected configuration/data latency")
        for name, rows in (("retain", retain), ("reset", reset)):
            do_reset = name == "reset"
            prev_ctrl, next_ctrl = control_word(not to_b, False), control_word(to_b, do_reset)
            for n in range(commit-20, effective):
                require(rows[n]["route_word"] == old_word and rows[n]["control_word"] == prev_ctrl,
                        f"{name}: shadow write exposed before commit, cycle {n}")
            require(rows[effective]["control_word"] == next_ctrl, f"{name}: non-atomic control commit")
            for address, word in ((0, target), (16, next_ctrl)):
                require(any(rows[n]["read_valid"] and rows[n]["read_data"] == word
                            and read_address(n-2) == address for n in range(effective+1, effective+16)),
                        f"{name}: committed word not read back at address {address}")
            for n in range(routed-8, routed+64):
                branch = new_source if n >= routed else old_source
                require(rows[n]["pid_input"] == rows[n-2][branch],
                        f"{name}: PID input not from expected branch at cycle {n}")
        clear, release = routed + 1, routed + RESET_CYCLES
        reset_intervals.append((routed, release))
        require(reset[routed]["integral"] != 0 and reset[clear]["integral"] == 0,
                "Routed reset did not clear an existing integral on the next clock edge")
        require(all(reset[n]["integral"] == 0 for n in range(clear, release+1)),
                "Integral was nonzero while the controller sampled the reset")
        require(retain[routed-1]["integral"] != 0 and retain[clear]["integral"] != 0,
                "Retain control did not have meaningful integral memory")
        gate = (routed+2, release+2)
        require(all(reset[n]["monitor"] == 0 for n in range(*gate)),
                "Routed reset did not gate the entire monitor window")
        entry = gate[0]
        resumes = next((n for n in range(gate[1], gate[1]+16) if reset[n]["monitor"]), None)
        require(resumes is not None, "Reset case did not resume nonzero output near gate release")
        events.append({
            "transition": "A_to_B" if to_b else "B_to_A",
            "commit_cycle": commit, "config_cycle": effective, "pid_input_cycle": routed,
            "commit_to_config_ns": CLOCK_NS*(effective-commit),
            "commit_to_pid_input_ns": CLOCK_NS*(routed-commit),
            "reset_assert_cycle": routed, "reset_clear_cycle": clear, "reset_release_cycle": release,
            "retain_integral_before_route": retain[routed-1]["integral"],
            "retain_integral_at_reset_clear": retain[clear]["integral"],
            "reset_integral_at_assertion": reset[routed]["integral"],
            "reset_integral_at_clear": reset[clear]["integral"],
            "monitor_gate_cycles": list(gate),
            "monitor_first_nonzero_after_gate_cycle": resumes,
            "gate_end_to_first_nonzero_ns": CLOCK_NS*(resumes-gate[1]),
            "entry_step_lsb": {name: rows[entry]["monitor"]-rows[entry-1]["monitor"]
                               for name, rows in (("retain", retain), ("reset", reset))},
            "monitor_peak_policy_delta_lsb": max(
                abs(retain[n]["monitor"]-reset[n]["monitor"]) for n in range(*gate)),
        })

    expected_changes = [e["config_cycle"] for e in events]
    for policy, rows in traces.items():
        changes = [n for n in range(VALID_FROM+1, CYCLES) if rows[n]["route_word"] != rows[n-1]["route_word"]]
        require(changes == ([] if policy == "always_a" else expected_changes),
                f"{policy}: incorrect number or timing of topology changes")
        for n in range(VALID_FROM, CYCLES):
            expected_reset = policy == "reset" and any(a <= n < b for a, b in reset_intervals)
            require(rows[n]["pid_reset"] == expected_reset, f"{policy}: unexpected reset at cycle {n}")
            require(abs(rows[n]["integral"]) < LIMIT << 24 and abs(rows[n]["pid"]) < LIMIT,
                    f"{policy}: saturation would invalidate the state-memory comparison at cycle {n}")

    # No leak, clip, or reset in the retain and fixed-A runs. Their state
    # difference equals the sum of accepted error differences, independent of
    # the pipeline model. The integral takes the previous buffer on even edges.
    accumulated = 0
    for n in range(VALID_FROM, CYCLES):
        if n % 2 == 0:
            accumulated += (GAIN_I >> 8)*(retain[n-4]["pid_input"]-baseline[n-4]["pid_input"])
        require(retain[n]["integral"]-baseline[n]["integral"] == accumulated,
                f"Accumulated accepted-error history does not explain state difference at cycle {n}")

    # At the monitor the P contribution uses input[n-6] and the quantized
    # integral uses integral[n-4]. Compare simultaneous samples, not a
    # pre-switch periodic window: the biased PI can drift even in always-A.
    lo, hi = RETURN_WINDOW
    result = {"cycles": [lo, hi], "baseline": "always_a", "pid_input_peak_delta_lsb": 0}
    for name, rows in (("retain", retain), ("reset", reset)):
        require(all(rows[n]["pid_input"] == baseline[n]["pid_input"] for n in range(lo-6, hi)),
                f"{name}: returned FIR data not aligned to always-A")
        deltas = [rows[n]["monitor"]-baseline[n]["monitor"] for n in range(lo, hi)]
        memory_only = [(rows[n-4]["integral"] >> 24)-(baseline[n-4]["integral"] >> 24)
                       for n in range(lo, hi)]
        mismatches = sum(a != b for a, b in zip(deltas, memory_only, strict=True))
        require(mismatches == 0, f"{name}: return difference is not memory-only")
        state_deltas = [rows[n]["integral"]-baseline[n]["integral"] for n in range(lo, hi)]
        require(state_deltas[0] != 0 and len(set(state_deltas)) == 1 and any(deltas),
                f"{name}: return window lacks a persistent nonzero state difference")
        result[name] = {"integral_delta_raw": state_deltas[0], "memory_only_mismatches": mismatches,
                        "monitor_min_delta_lsb": min(deltas), "monitor_max_delta_lsb": max(deltas),
                        "monitor_peak_delta_lsb": max(map(abs, deltas))}
    return {"transitions": events, "return_to_a": result, "checks": {
        "same_filter_histories_and_pre_switch_states": True,
        "two_atomic_commits_and_correct_routed_data": True,
        "nonzero_integral_and_explicit_reset": True,
        "retained_difference_matches_error_history": True,
        "no_integrator_or_output_saturation": True,
        "returned_monitor_difference_is_memory_only": True,
    }}


def audit_archive(archive):
    files = checked_sources()
    params = parameters()
    traces = {}
    artifacts = [archive / "parameters.txt", archive / "ghdl_version.txt"]
    require(artifacts[0].read_text() == parameter_text(params), "PI parameter artifact differs")
    for case in CASES:
        vectors, wave, table = (archive / (case + suffix) for suffix in (".txt.gz", ".vcd.gz", ".csv.gz"))
        with gzip.open(vectors, "rt") as stream:
            require(stream.read() == stimulus_text(stimuli(case)), f"Stimulus artifact differs: {case}")
        traces[case] = load_trace(table)
        require(traces[case] == sample_trace(wave), f"CSV samples do not match the raw VCD: {case}")
        artifacts.extend((vectors, wave, table))
    return {
        "name": "runtime_pi", "passed": True, "source_commit": SOURCE_COMMIT,
        "evidence_type": "supplementary_functional_rtl",
        "clock_ns": CLOCK_NS, "sample_offset_ns": SAMPLE_OFFSET_NS, "cycles_per_case": CYCLES,
        "case_policies": {"retain": "FIR -> IIR -> FIR, preserve PI integral",
                          "reset": "FIR -> IIR -> FIR, routed auto-reset at each switch",
                          "always_a": "FIR throughout, no auto-reset"},
        "input": {"dc_offset_codes": DC_OFFSET, "period_cycles": 64,
                  "tones_hz": [3906250, 46875000], "tone_peak_codes": [9000, 4000]},
        "pi": {"p_code": GAIN_P, "i_code": GAIN_I, "d_code": 0, "leak": 0, "setpoint": 0,
               "integral_limit_lsb": LIMIT, "output_limit_lsb": LIMIT, "auto_reset_enabled": True},
        "source_sha256": {p.relative_to(LATEST/"sources").as_posix(): digest(p) for p in files},
        "testbench_sha256": digest(BENCH), "filter_parameter_source_sha256": digest(COEFFICIENTS),
        "artifact_sha256": {path.name: digest(path) for path in artifacts},
        "comparison": verify_pairs(traces, params), **analyze(traces),
        "scope": "Three clocked fixed-RTL runs with exogenous input, no plant or UART; no claim of bumpless closed-loop switching.",
    }


def generate_archive(ghdl, archive):
    with tempfile.TemporaryDirectory(prefix="thesis-runtime-pi-") as tmp:
        build = Path(tmp)
        (build / "parameters.txt").write_text(parameter_text(parameters()))
        (build / "ghdl_version.txt").write_text(
            subprocess.check_output([str(ghdl), "--version"], text=True, timeout=30))
        log = []
        command([ghdl, "-a", "--std=08", *checked_sources(), BENCH], build, log)
        command([ghdl, "-e", "--std=08", "tb_runtime_pi"], build, log)
        for case in CASES:
            stimulus = stimulus_text(stimuli(case))
            (build / "stimulus.txt").write_text(stimulus)
            write_gzip(build / f"{case}.txt.gz", stimulus)
            wave = build / f"{case}.vcd.gz"
            command([ghdl, "-r", "--std=08", "tb_runtime_pi", f"--vcdgz={wave}",
                     "--assert-level=error"], build, log)
            write_gzip(build / f"{case}.csv.gz", trace_text(sample_trace(wave)))
        report = audit_archive(build)
        archive.mkdir(parents=True, exist_ok=True)
        for file in report["artifact_sha256"]:
            shutil.copyfile(build / file, archive / file)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Read-only re-audit of saved evidence")
    parser.add_argument("--output", type=Path, help="Use an isolated directory and write its report there")
    bundled = ROOT / ".tools/ghdl/bin/ghdl"
    parser.add_argument("--ghdl", default=str(bundled) if bundled.is_file() else (shutil.which("ghdl") or "ghdl"))
    args = parser.parse_args()
    archive = args.output or ARCHIVE
    report_path = archive / "runtime_pi.json" if args.output else REPORT
    if args.check:
        report = audit_archive(archive)
        require(json.loads(report_path.read_text()) == report, "Archived summary differs on re-audit")
    else:
        report = generate_archive(args.ghdl, archive)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({k: report[k] for k in ("passed", "comparison", "transitions", "return_to_a")}, indent=2))


if __name__ == "__main__":
    main()
