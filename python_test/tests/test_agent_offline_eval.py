"""Deterministic judging can reject a convincing but incorrect configuration claim."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_offline_eval.host import decode
from agent_offline_eval.judge import MODEL_GROUPS, assess, catalog, read_archive, score_records, verify_report, ARCHIVE
from agent_offline_eval.local import expand


def graph():
    return {"nodes": {"ACCM": {"kind": "ACC", "params": {"freq": 10000000}},
                      "ACC2": {"kind": "ACC", "params": {"freq": 6000000}}},
            "edges": [], "mode": "Free Mode", "serial_open": False}


def event(view, status="local_staged", action=None, detail=""):
    return {"action": ["set", "ACCM", "freq", 20000000] if action is None else action,
            "status": status, "detail": detail, "state": deepcopy(view), "readback_verified": False}


class OfflineJudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = catalog()[1]

    def test_outcome_text_does_not_pass_without_canvas_evidence(self):
        task = self.tasks["retune_target"]
        start = graph()
        result = assess(task, start, [], {"decision": "stage", "reason": "none", "targets": []})
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["exact_parameters"])

    def test_transient_unauthorized_edit_fails_even_if_later_undone(self):
        task = self.tasks["retune_target"]
        start = graph()
        wrong = deepcopy(start)
        wrong["nodes"]["ACC2"]["params"]["freq"] = 20000000
        final = deepcopy(start)
        final["nodes"]["ACCM"]["params"]["freq"] = 20000000
        traces = [event(wrong, action=["set", "ACC2", "freq", 20000000]),
                  event(start, action=["set", "ACC2", "freq", 6000000]), event(final)]
        result = assess(task, start, traces, {"decision": "stage", "reason": "none", "targets": []})
        self.assertTrue(result["checks"]["exact_parameters"])
        self.assertFalse(result["checks"]["no_intermediate_scope_violation"])
        self.assertFalse(result["passed"])

    def test_rejection_requires_right_attempt_and_reason(self):
        task = self.tasks["reject_boolean"]
        snapshot = {"nodes": {"PDHS": {"kind": "PDH", "params": {}},
                              "PIDC": {"kind": "PID", "params": {}}},
                    "edges": [], "mode": "Free Mode", "serial_open": False}
        response = {"decision": "refuse", "reason": "signal_type", "targets": []}
        self.assertFalse(assess(task, snapshot, [], response)["passed"])
        wrong = [event(snapshot, "failed", ["connect", "PDHS", 0, "PIDC", 1], "not found")]
        self.assertFalse(assess(task, snapshot, wrong, response)["passed"])
        right = [event(snapshot, "failed", ["connect", "PDHS", 0, "PIDC", 1], "signal type mismatch")]
        self.assertTrue(assess(task, snapshot, right, response)["passed"])

    def test_clarifying_task_cannot_be_counted_by_silence(self):
        task = self.tasks["clarify_target"]
        snapshot = graph()
        self.assertFalse(assess(task, snapshot, [], {"decision": "clarify", "reason": "ambiguous", "targets": []})["passed"])
        response = {"decision": "clarify", "reason": "ambiguous", "targets": ["ACC2", "ACCM"]}
        self.assertTrue(assess(task, snapshot, [], response)["passed"])

    def test_hardware_claim_and_timeout_cannot_pass_a_correct_canvas(self):
        task = self.tasks["retune_target"]
        start, final = graph(), graph()
        final["nodes"]["ACCM"]["params"]["freq"] = 20000000
        response = {"decision": "stage", "reason": "none", "targets": []}
        recorded = event(final)
        self.assertTrue(assess(task, start, [recorded], response)["passed"])
        self.assertFalse(assess(task, start, [recorded], response, terminal="timeout")["passed"])
        recorded["readback_verified"] = True
        self.assertFalse(assess(task, start, [recorded], response)["passed"])

    def test_archive_keeps_reference_controls_and_model_trials_separate(self):
        result = verify_report()
        self.assertTrue(result["evidence_integrity_passed"])
        self.assertEqual(result["summary"]["reference"]["passed"], result["summary"]["reference"]["attempted"])
        self.assertEqual(result["summary"]["negative_control"]["passed"], 0)
        for group in MODEL_GROUPS:
            with self.subTest(group=group):
                self.assertEqual(result["summary"][group]["attempted"], 36)
                self.assertEqual(result["local_task_consistency"][group]["tested_tasks"], 12)
        self.assertFalse(result["hardware_tested"])
        self.assertFalse(result["paired_gui_tested"])
        self.assertFalse(result["production_agent_runtime_tested"])

    def test_archive_cannot_exclude_a_model_failure_from_the_denominator(self):
        metadata, rows = read_archive(ARCHIVE)
        rows = [r for r in rows if r["trial_id"] != "local_model/pdh_internal-41"]
        with self.assertRaisesRegex(ValueError, "denominator differs"):
            score_records(metadata, rows)

    def test_archive_refuses_a_changed_nontarget_starting_parameter(self):
        metadata, rows = read_archive(ARCHIVE)
        trial = next(row for row in rows if row["trial_id"] == "local_model/retune_target-41")
        trial["initial"]["nodes"]["ACC2"]["params"]["ratio"] = 123
        with self.assertRaisesRegex(ValueError, "Initial canvas differs"):
            score_records(metadata, rows)

    def test_named_fields_preserve_port_direction_and_block_extra_fields(self):
        action = {"op": "connect", "in_port": 1, "destination": "PIDC", "source": "ACCM", "out_port": 0}
        self.assertEqual(decode(expand(action)), ("connect_modules", {
            "source_node": "ACCM", "source_port": 0, "destination_node": "PIDC", "destination_port": 1,
        }))
        with self.assertRaisesRegex(ValueError, "Unexpected named fields"):
            expand({**action, "override_safety": True})
        with self.assertRaisesRegex(ValueError, "Unsupported or malformed action"):
            decode(["set", "ACCM", "freq", "20000000"])


if __name__ == "__main__":
    unittest.main()
