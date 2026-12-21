"""Reproduce the sine-generator experiment separately from the 82 platform cases."""

import argparse
import csv
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
CASE = ROOT / "experiments/loop_sine"
PLATFORM = ROOT / "latest_revision/sources"
SUPPORT = [PLATFORM / name for name in (
    "packages/mypak.vhdl", "packages/bus_protocol.vhdl", "bus_handler.vhdl",
    "parameter_ram.vhdl", "readback_ram.vhdl")]
REPORT = ROOT / "reports/loop_sine.json"
CORE_DATA = CASE / "replay.csv"
PAIR_DATA = CASE / "pair.csv"
TESTBENCH = CASE / "original/tb_dds_sine.vhd"
INPUTS = [CASE / "original/dds_sine.vhd", TESTBENCH, CASE / "original/vivado_excerpt.txt",
          CASE / "original/report_excerpt.txt",
          CASE / "dds_sine.vhd", CASE / "sine_module.vhd", CASE / "tb_sine_module.vhd", *SUPPORT]


def require(condition, message):
    if not condition:
        raise ValueError("DDS: " + message)


def reference(n):
    # The logging process sees the previous registered sample. Sample 0 is
    # logged at 75 ns and was computed at 65 ns, from phase accumulator 1.
    lookup_ns = 65 + 10*n
    shifted = 5190 <= lookup_ns < 7750
    angle = math.tau * (n+1)/256 + (math.pi/2 if shifted else 0)
    return int(shifted), round(32767*math.sin(angle))


def evaluate(core, pairs):
    require(len(core) == 896, "expected 896 valid original and corrected samples")
    errors = []
    for n, (i, shifted, original, corrected, target) in enumerate(core):
        require(i == n and (shifted, target) == reference(n), f"reference at {n}")
        require(original == round(32767*math.sin(math.tau*(n+1)/256)), f"original sample {n}")
        require(corrected == target, f"corrected sample {n}")
        errors.append(original - target)
    active = [n for n, row in enumerate(core) if row[1]]
    require(len(pairs) == 512, "two runs of 256 simultaneous sample pairs required")
    pair_errors = []
    for i, (step, n, a, b) in enumerate(pairs):
        require((step, n) == (i//256+1, i%256), f"pair index {i}")
        angle = math.tau * (n+1)*step/256
        if (a, b) != (round(32767*math.sin(angle)), round(32767*math.cos(angle))):
            pair_errors.append(i)
    if pair_errors:
        raise ValueError(f"DDS: quadrature mismatch at row {pair_errors[0]}")
    # Determine the period and leading time directly from the two output records.
    periods, leads = [], []
    for start in (0, 256):
        a, b = zip(*(row[2:] for row in pairs[start:start+256]))
        period = next(d for d in range(1, 257) if a[d:] + a[:d] == a)
        lead = next(d for d in range(period) if a[d:] + a[:d] == b)
        require(lead*4 == period, "phase separation differs from one quarter period")
        periods.append(period)
        leads.append(lead)
    return {
        "scope": "supplementary_ghdl_rtl_replay",
        "core": {
            "clock_hz": 100_000_000, "frequency_word": 2**24, "offset_word": 2**30,
            "frequency_hz": 100_000_000/256, "valid": len(core),
            "offset_window_inclusive": [active[0], active[-1]], "offset_samples": len(active),
            "original_offset_mismatches": sum(errors[n] != 0 for n in active),
            "original_offset_matches_at": [n for n in active if errors[n] == 0],
            "original_peak_absolute_error_codes": max(map(abs, errors)),
            "original_peak_to_peak_codes": max(r[2] for r in core) - min(r[2] for r in core),
            "corrected_mismatches": sum(r[3] != r[4] for r in core),
        },
        "wrapper": {
            "clock_hz": 250_000_000, "instances": 2, "frequency_words": [2**24, 2**25],
            "offset_words": [0, 2**30], "sample_pairs": len(pairs),
            "period_samples": periods, "quarter_period_samples": leads,
            "mismatched_pairs": len(pair_errors),
        },
    }


def load_rows(path, fields):
    with path.open() as stream:
        rows = csv.reader(stream)
        require(next(rows) == fields, f"unexpected header in {path.name}")
        return [tuple(map(int, row)) for row in rows]


CORE_FIELDS = ["n", "offset_active", "original", "corrected", "reference"]
PAIR_FIELDS = ["address_step", "n", "sine", "quadrature"]


def audit():
    core = load_rows(CORE_DATA, CORE_FIELDS)
    pairs = load_rows(PAIR_DATA, PAIR_FIELDS)
    report = evaluate(core, pairs)
    require(report == json.loads(REPORT.read_text()), "archived report differs from samples")
    return report


def simulate(ghdl, sources, bench, output):
    with TemporaryDirectory() as temp:
        for args in [("-a", "--std=08", *sources), ("-e", "--std=08", bench),
                     ("-r", "--std=08", bench, "--assert-level=warning")]:
            process = subprocess.run([ghdl, *args], cwd=temp, text=True, capture_output=True, timeout=60)
            if process.returncode:
                raise RuntimeError(process.stdout + process.stderr)
        return (Path(temp) / output).read_text().splitlines()


def csv_text(fields, rows):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(fields)
    writer.writerows(rows)
    return stream.getvalue()


def replay(ghdl):
    ghdl = Path(shutil.which(str(ghdl)) or ghdl).resolve()
    versions = [CASE / "original/dds_sine.vhd", CASE / "dds_sine.vhd"]
    before, after = [simulate(ghdl, [v, TESTBENCH], "tb_dds_sine", "samples.txt") for v in versions]
    core = []
    for n, (a, b) in enumerate(zip(before, after, strict=True)):
        flag, expected = reference(n)
        core.append((n, flag, int(a), int(b), expected))
    sources = [*SUPPORT, versions[1], CASE / "sine_module.vhd", CASE / "tb_sine_module.vhd"]
    pairs = [tuple(map(int, line.split())) for line in simulate(ghdl, sources, "tb_sine_module", "pair.txt")]
    report = evaluate(core, pairs)
    return {CORE_DATA: csv_text(CORE_FIELDS, core), PAIR_DATA: csv_text(PAIR_FIELDS, pairs),
            REPORT: json.dumps(report, indent=2)+"\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Repeat all simulations without modifying the archive")
    parser.add_argument("--ghdl", default=os.environ.get("GHDL") or shutil.which("ghdl") or ROOT/".tools/ghdl/bin/ghdl")
    args = parser.parse_args()
    for path, text in replay(args.ghdl).items():
        if args.check:
            require(path.read_text() == text, f"stale output {path.name}")
        else:
            path.write_text(text)
    print(json.dumps(audit(), indent=2))
