"""The PI switching result must be recoverable from the original RTL traces."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runtime_pi import ARCHIVE, REPORT, analyze, audit_archive, load_trace


class RuntimePIEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.traces = {name: load_trace(ARCHIVE / f"{name}.csv.gz")
                      for name in ("retain", "reset", "always_a")}
        cls.analysis = analyze(cls.traces)

    def test_archive_matches_scored_vcd_and_versioned_model(self):
        report = audit_archive(ARCHIVE)
        self.assertEqual(report, json.loads(REPORT.read_text()))
        self.assertEqual(report["source_commit"][:7], "f2116d4")
        self.assertEqual(report["comparison"]["port_mismatches"], 0)
        self.assertEqual(report["comparison"]["integral_mismatches"], 0)
        self.assertGreater(report["comparison"]["integral_samples"], 0)

    def test_reset_is_routed_at_both_switches_and_clears_actual_integral(self):
        for event in self.analysis["transitions"]:
            with self.subTest(transition=event["transition"]):
                self.assertEqual(event["commit_to_config_ns"], 12)
                self.assertEqual(event["commit_to_pid_input_ns"], 24)
                self.assertEqual(event["reset_assert_cycle"], event["pid_input_cycle"])
                self.assertEqual(event["reset_clear_cycle"], event["reset_assert_cycle"] + 1)
                self.assertEqual(event["reset_release_cycle"] - event["reset_assert_cycle"], 16)
                self.assertNotEqual(event["retain_integral_before_route"], 0)
                self.assertNotEqual(event["retain_integral_at_reset_clear"], 0)
                self.assertEqual(event["reset_integral_at_clear"], 0)
                self.assertEqual(event["monitor_gate_cycles"],
                                 [event["pid_input_cycle"]+2, event["reset_release_cycle"]+2])
                self.assertEqual(event["gate_end_to_first_nonzero_ns"], 16)

    def test_return_to_same_samples_does_not_restore_retained_state(self):
        window = self.analysis["return_to_a"]
        lo, hi = window["cycles"]
        retain, baseline = self.traces["retain"], self.traces["always_a"]
        self.assertEqual(hi - lo, 128)
        self.assertEqual([row["pid_input"] for row in retain[lo:hi]],
                         [row["pid_input"] for row in baseline[lo:hi]])
        self.assertGreater(window["retain"]["monitor_peak_delta_lsb"], 0)
        self.assertEqual(window["retain"]["memory_only_mismatches"], 0)
        self.assertTrue(self.analysis["checks"]["retained_difference_matches_error_history"])

    def test_corrupted_returned_monitor_is_rejected(self):
        lo, _ = self.analysis["return_to_a"]["cycles"]
        altered = {name: [dict(r) for r in rows] for name, rows in self.traces.items()}
        altered["retain"][lo]["monitor"] += 1
        with self.assertRaisesRegex(ValueError, "memory-only"):
            analyze(altered)


if __name__ == "__main__":
    unittest.main()
