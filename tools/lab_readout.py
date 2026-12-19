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
    values = {}
    for series, lo, hi in (("free", 150, 214), ("Moku", 280, 316), ("FPGA", 317, 365)):
        columns = []
        for x in range(166, 1159):
            if not 14 <= 10 ** ((x-166)*6/992) <= 16:
                continue
            rows = [y for y in range(lo, hi) if min(plot.getpixel((x, y))) < 200]
            if not rows:
                raise ValueError(f"Missing {series} curve at column {x}")
            columns.append(20 - (median(rows)-53.5)*140/582)
        values[series] = round(median(columns))
    return {"offset_Hz": [14, 16], "plot_columns": len(columns), "estimated_dBc_per_Hz": values,
            "free_minus_FPGA_dB": values["free"]-values["FPGA"]}


if __name__ == "__main__":
    print(json.dumps(readout(), ensure_ascii=False, indent=2))
