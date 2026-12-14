"""Design, register-encoding and stability gates for the offline IIR study."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iir_design import FS, build_design, pole_screen, quantize


class IIRDesignEvidence(unittest.TestCase):
    def test_exact_jury_inequality_detects_unit_root(self):
        boundary = pole_screen(67104457, -33550025)
        self.assertEqual(boundary["jury_numerators"][0], 0)
        self.assertFalse(boundary["strictly_stable"])
        self.assertTrue(pole_screen(0, 0)["strictly_stable"])
        self.assertFalse(pole_screen(0, -(1 << 25))["strictly_stable"])

    def test_quantizer_uses_signed_27_bit_range_and_ties_to_even(self):
        self.assertEqual(quantize([-4., 0.5 / (1 << 24), 1.5 / (1 << 24)], 24),
                         (-(1 << 26), 0, 2))
        for invalid in (4., float("nan"), float("inf")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                quantize([invalid], 24)

    def test_pole_stability_does_not_release_degenerate_configuration(self):
        candidate = build_design(50000, FS, "archived")
        self.assertTrue(all(b["strictly_stable"] for b in candidate.summary["branches"]))
        self.assertIn("zero_feedforward_branch", candidate.summary["blocked_by"])
        self.assertIsNone(candidate.export_words)

    def test_zpk_repairs_float_response_without_assuming_q_format_is_sufficient(self):
        old = build_design(50000, FS, "archived")
        new = build_design(50000, FS, "zpk")
        self.assertLess(old.summary["archived_distinct_poles"], 4)
        self.assertGreater(old.summary["float_max_complex_error"], 0.5)
        self.assertLess(new.summary["float_max_complex_error"], 2e-6)

    def test_valid_export_round_trips_existing_22_word_layout(self):
        old = build_design(10_000_000, FS, "archived")
        new = build_design(10_000_000, FS, "zpk")
        params = ROOT / "latest_revision/results/vectors/iir_lowpass_impulse_parameters.json"
        original = int(next(iter(json.loads(params.read_text()).values())), 16)
        self.assertEqual(len(new.export_words), 22)
        self.assertEqual(old.packed, original)
        self.assertEqual(new.packed, old.packed)
        self.assertEqual([w["address"] for w in new.export_words], list(range(22)))

    def test_invalid_frequencies_are_rejected(self):
        for fc in (0, -1, FS/2, float("nan")):
            with self.subTest(fc=fc), self.assertRaises(ValueError):
                build_design(fc, FS, "zpk")


if __name__ == "__main__":
    unittest.main()
