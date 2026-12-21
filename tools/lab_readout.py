"""Read the separated traces in a narrow, labelled part of the archived phase-noise plot."""
from pathlib import Path
from statistics import median
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "python_test/lab_observations.json"


def readout():
    from PIL import Image
    record = json.loads(FILE.read_text())
    folder = ROOT / "毕业论文初稿"
    for item in record["images"]:
        data = (folder / item["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("Laboratory figure has changed. Recalibrate before reading it.")
    with Image.open(folder / record["images"][1]["path"]) as img:
        plot = img.convert("RGB")
    if plot.size != (1280, 715):
        raise ValueError("Unexpected phase-noise plot resolution")
    # Log x-axis 1 Hz .. 1 MHz. Linear y-axis +20 .. -120 dBc/Hz.
    # Over 14-16 Hz the three bands are separate. Pool each trace and
    # its smoothed overlay. This is a graphical reading, not an FFT.
    db_per_pixel = 140 / 582
    bands = {"free": (150, 214), "Moku": (280, 316), "FPGA": (317, 365)}
    traces = {name: [] for name in bands}
    offsets = []
    for x in range(166, 1159):
        offset = 10 ** ((x - 166) * 6 / 992)
        if not 14 <= offset <= 16:
            continue
        offsets.append(offset)
        for series, (lo, hi) in bands.items():
            rows = [y for y in range(lo, hi) if min(plot.getpixel((x, y))) < 200]
            if not rows:
                raise ValueError(f"Missing {series} curve at column {x}")
            traces[series].append(20 - (median(rows) - 53.5) * db_per_pixel)

    # Compare at the same offset before rounding. These are columns of a single
    # plot, so their spread describes the trace, not independent measurements.
    delta = [a - b for a, b in zip(traces["free"], traces["FPGA"])]
    split = sum(f < 15 for f in offsets)
    halves = (delta[:split], delta[split:])
    return {
        "offset_Hz": [14, 16],
        "plot_columns": len(offsets),
        "estimated_dBc_per_Hz": {name: round(median(v)) for name, v in traces.items()},
        "free_minus_FPGA_dB": round(median(delta)),
        "paired_median_dB": round(median(delta), 1),
        "paired_range_dB": [round(min(delta), 1), round(max(delta), 1)],
        "median_below_and_above_15_Hz_dB": [round(median(h), 1) for h in halves],
        "dB_per_vertical_pixel": round(db_per_pixel, 2),
        "opposite_one_pixel_shifts_dB": round(2 * db_per_pixel, 2),
    }


if __name__ == "__main__":
    print(json.dumps(readout(), ensure_ascii=False, indent=2))
