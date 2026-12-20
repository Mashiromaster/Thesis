"""Verification of archived IIR waveforms and separable error terms."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iir_design import FS, build_design
from iir_experiment import ARCHIVE, CASES, REPORT, audit_archive, signals, trace_samples


class IIRExperimentEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit_archive(ARCHIVE)

    def test_genuine_rtl_records_and_report_can_be_rechecked(self):
        self.assertEqual(self.report, json.loads(REPORT.read_text()))
        self.assertEqual(self.report["source_commit"][:7], "f2116d4")
        for case in self.report["runtime"].values():
            self.assertEqual(case["rtl_mismatches"], 0)
            self.assertGreater(case["state_samples"], 0)
            self.assertLess(case["decomposition_max_closure_error_lsb"], 1e-8)

    def test_same_input_distinguishes_archived_degeneracy_from_corrected_design(self):
        old = self.report["runtime"]["archived_50k"]
        new = self.report["runtime"]["zpk_50k_high"]
        self.assertEqual(old["input_sha256"], new["input_sha256"])
        self.assertEqual(old["rtl_fundamental_lsb"], 0)
        self.assertGreater(new["rtl_fundamental_lsb"], 4000)

    def test_reducing_input_exposes_arithmetic_error_not_new_coefficient_error(self):
        a = self.report["runtime"]["zpk_50k_high"]
        b = self.report["runtime"]["zpk_50k_low"]
        self.assertEqual(a["parameter_hex"], b["parameter_hex"])
        self.assertGreater(b["arithmetic_relative_rms"], a["arithmetic_relative_rms"])
        self.assertTrue(all(c["saturated_output_samples"] == 0
                            for c in self.report["runtime"].values()))

    def test_dc_bias_is_consistent_with_locally_amplified_floor_errors(self):
        for name in ("zpk_50k_high", "zpk_50k_low"):
            with self.subTest(case=name):
                case = self.report["runtime"][name]
                observed = case["errors_lsb"]["internal_arithmetic"]["mean"]
                self.assertLess(observed, -150)
                self.assertAlmostEqual(observed, case["predicted_internal_dc_bias_lsb"], delta=1)
                self.assertTrue(all(b["branch_sum_wrap_samples"] == 0 for b in case["rounding_budget"]))

    def test_zero_input_response_continues_the_small_signal_run(self):
        case = CASES["zpk_50k_low"]
        rows = trace_samples(ARCHIVE/"zpk_50k_low.vcd.gz", case.length)
        self.assertEqual(case.tail*1e6/FS, 48)
        self.assertTrue(all(row["x"] == 0 for row in rows[case.window[1]:]))
        s = signals(case, rows, build_design(case.cutoff, FS, case.method))
        self.assertLess(max(abs(s["fixed"][-512:])), .29)
        self.assertEqual(set(s["rtl"][-512:]), {-40, -39})


if __name__ == "__main__":
    unittest.main()
