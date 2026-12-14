"""Independent acceptance checks for the versioned SCALO experiment."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scalo_study import ARCHIVE, REPORT, audit_archive, steady_correction


class ScaloStudyEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit_archive(ARCHIVE)
        cls.cases = cls.report["cases"]

    def test_archived_signals_and_analysis_reproduce(self):
        self.assertEqual(self.report, json.loads(REPORT.read_text()))
        self.assertEqual(self.report["source_commit"][:7], "f2116d4")
        for case in self.cases.values():
            self.assertGreater(case["compared_port_samples"], 1000)
            self.assertGreater(case["compared_internal_samples"], 1000)
            self.assertEqual(case["mismatches"], 0)

    def test_full_window_exposes_fixed_point_directional_asymmetry(self):
        for step in (-32767, -2048, -192, -1, 0, 1, 192, 2048, 32767):
            with self.subTest(step=step):
                self.assertEqual(step + steady_correction(step), step // 256)
        self.assertEqual(self.cases["steady_pos"]["requests"][0]["bias_code"], -192)
        self.assertEqual(self.cases["steady_neg"]["requests"][0]["bias_code"], 191)

    def test_gate_can_release_before_window_contains_only_new_differences(self):
        c = self.cases["early_window"]
        request, = c["requests"]
        self.assertEqual(request["fresh_differences"], 118)
        self.assertEqual(request["bias_code"], -89)
        self.assertEqual(c["first_full_estimate_cycle"], 416)
        self.assertEqual(c["first_full_request_cycle"], 417)
        self.assertEqual(c["feedback_release_cycles"], [409])
        self.assertLess(c["feedback_release_cycles"][0], c["first_full_request_cycle"])
        self.assertEqual(c["final_bias_code"], -89)  # No automatic second correction.

    def test_digital_lo_residual_converges_to_integer_floor_not_always_zero(self):
        for case, residuals in (("ideal_lo_pos", [2048, 8, 0, 0]),
                                ("ideal_lo_neg", [-2048, -8, -1, -1])):
            with self.subTest(case=case):
                c = self.cases[case]
                self.assertEqual(c["measured_residual_slopes"], residuals)
                self.assertTrue(c["fast_lo_scale_matches_bias"])

    def test_phase_modulus_distinguishes_wrap_from_ambiguity(self):
        for case in ("half_pos", "half_neg"):
            self.assertEqual(self.cases[case]["requests"][0]["bias_code"], -32640)
        self.assertEqual(self.cases["half_pos"]["input_sha256"], self.cases["half_neg"]["input_sha256"])
        self.assertEqual(self.cases["just_inside"]["requests"][0]["raw_residual_codes"], 127)
        jump = self.cases["phase_jump"]
        self.assertEqual(jump["contaminated_sum_cycles"], 255)
        self.assertEqual(jump["requests"][0]["raw_residual_codes"], 128)

    def test_bounded_jitter_budget_and_negative_truncation(self):
        jitter = self.cases["jitter"]["jitter"]
        self.assertEqual(jitter["endpoint_identity_max_error_codes"], 0)
        self.assertLessEqual(jitter["window_noise_peak_codes"], .25)
        self.assertLess(jitter["window_noise_rms_codes"], jitter["raw_noise_rms_codes"])
        self.assertEqual(jitter["candidate_codes"], [-256, -255])

    def test_strobe_can_change_bias_independently_of_gate_and_wrap(self):
        again = self.cases["retrigger"]
        self.assertEqual([r["bias_code"] for r in again["requests"]], [-192, -384])
        self.assertEqual(again["feedback_release_cycles"], [829])
        self.assertEqual(again["released_after_last_request_cycles"], [79])
        overflow = self.cases["bias_wrap"]["requests"][1]
        self.assertEqual(overflow["unwrapped_bias_code"], 39842)
        self.assertEqual(overflow["bias_code"], -25694)
        self.assertTrue(overflow["bias_wrapped"])


if __name__ == "__main__":
    unittest.main()
