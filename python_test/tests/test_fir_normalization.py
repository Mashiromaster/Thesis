"""Compare the archived FIR driver's writes with the signed multiplier in the RTL."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scipy.signal import remez

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "latest_revision/sources"
CONTROL = SOURCES / "python control"
with patch.object(sys, "path", [str(CONTROL), *sys.path]):
    ModuleFIRFilter = runpy.run_path(str(CONTROL / "module.py"))["ModuleFIRFilter"]

NORM_ADDRESS = {16: 66, 32: 65, 64: 64}


class FIRNormalization(unittest.TestCase):
    def test_windowed_reference_words(self):
        for n, expected in ((16, 9737), (32, 15562), (64, 31331)):
            for signal in ("impulse", "step", "multitone"):
                path = ROOT / f"vectors/fir{n}_{signal}_parameters.json"
                params = int(json.loads(path.read_text())["0"], 16)
                self.assertEqual((params >> (32 * 67)) & 63, n - 1)
                self.assertEqual((params >> (32 * NORM_ADDRESS[n])) & 0xffffffff, expected)

    def test_automatic_designs(self):
        report = json.loads((ROOT / "reports/frontend_fir_design.json").read_text())
        for spec in report["designs"]:
            n = spec["taps"]
            args = (spec["freq_pass"], spec["freq_stop"], spec["freq_sample"], spec["weight"], n)
            with self.subTest(args=args):
                bus = Mock()
                fir = ModuleFIRFilter(bus, "FIRF")
                if "rejection" in spec:
                    # Recalculate the unsubmitted design independently of the UI message.
                    fp, fs, rate, weight, _ = args
                    h = remez(n, [0, fp, fs, rate/2], [1, 0], weight=[1, weight], fs=rate)
                    gain = n * max(abs(h)) / (2 * sum(abs(h)))
                    self.assertEqual(int(8191 * gain), 5930)
                    self.assertLess(gain, 1)
                    with self.assertRaisesRegex(ValueError, "normalization factor"):
                        fir.design_lowpass(*args)
                    bus.write.assert_not_called()
                    continue
                fir.design_lowpass(*args)
                words = [call.args[2] for call in bus.write.call_args_list]
                self.assertEqual(words[:-2], [w % 2**24 for w in spec["coefficient_words"]])
                self.assertEqual(words[-2], int(8191 * spec["normalization"]))
                self.assertTrue(0 < words[-2] < 2**17)
                self.assertEqual(words[-1], n - 1)

    def test_direct_load_limits(self):
        schema = runpy.run_path(str(CONTROL / "qt_module_schema.py"))["FIRF_SCHEMA"]
        fields = {f["key"]: f for f in schema}
        for n in NORM_ADDRESS:
            field = fields[f"norm_{n}"]
            self.assertEqual((field["min"], field["max"], field["free"]), (0, 262143, False))
            for gain in (0.724, 1024 / n + 0.0001):
                with self.subTest(taps=n, gain=gain):
                    bus = Mock()
                    with self.assertRaisesRegex(ValueError, "Normalization factor"):
                        ModuleFIRFilter(bus, "FIRF").load_coef([0.5] + [0] * (n - 1), gain, n)
                    bus.write.assert_not_called()

    def test_direct_load_rtl(self):
        ghdl = os.getenv("GHDL") or shutil.which("ghdl") or str(ROOT / ".tools/ghdl/bin/ghdl")
        ghdl = shutil.which(ghdl)
        if not ghdl:
            self.skipTest("GHDL is required to replay the FIR parameter words")
        ghdl = Path(ghdl).resolve()
        # Only C0 = 2**22 is nonzero. X = 1024 makes the sum exactly 32768.
        # Each row gives taps, requested gain, driver word and signed steady output.
        cases = [
            (64, 16,      131056,   255),
            (32, 16.0019, 131071,   511),
            (32, 16.002,  131072,  -512),
            (32, 32,      262112,    -1),
            (16, 16.0019, 131071,  1023),
            (16, 16.002,  131072, -1024),
            (16, 32.004,  262144,     0),
            (16, 64,      524224,    -1),
        ]
        with TemporaryDirectory() as work:
            stimulus = Path(work) / "stimulus.txt"
            with stimulus.open("w") as stream:
                for n, gain, word, _ in cases:
                    bus = Mock()
                    ModuleFIRFilter(bus, "FIRF").load_coef([0.5] + [0] * (n - 1), gain, n)
                    writes = [call.args for call in bus.write.call_args_list]
                    self.assertEqual(writes[-2], ("FIRF", NORM_ADDRESS[n], word, True))
                    self.assertEqual(writes[-1], ("FIRF", 67, n - 1, False))
                    params = sum(data << (32 * addr) for _, addr, data, _ in writes)
                    stream.write(f"1 {params:01024X} 0000\n")
                    stream.write(f"0 {params:01024X} 0400\n" * 15)
            subprocess.run([ghdl, "-a", "--std=08", SOURCES / "packages/mypak.vhdl",
                            SOURCES / "modules/fir_filter/fir_filter.vhdl",
                            ROOT / "testbenches/tb_fir_filter.vhdl"], cwd=work, check=True)
            subprocess.run([ghdl, "-e", "--std=08", "tb_fir_filter"], cwd=work, check=True)
            subprocess.run([ghdl, "-r", "--std=08", "tb_fir_filter", "--assert-level=error"],
                           cwd=work, check=True, stdout=subprocess.DEVNULL)
            rows = (Path(work) / "rtl.csv").read_text().splitlines()
            self.assertEqual(len(rows), 16 * len(cases))
            for i, (n, gain, _, expected) in enumerate(cases):
                with self.subTest(taps=n, gain=gain):
                    tail = rows[16*i + 12:16*i + 16]
                    self.assertEqual([int(row.split(",")[1], 16) for row in tail],
                                     [expected % 2**16] * 4)
