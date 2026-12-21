"""Deterministic judging can reject a convincing but incorrect configuration claim."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_offline_eval.host import decode
from agent_offline_eval.judge import MODEL_GROUPS, assess, catalog, read_archive, score_records, verify_report, ARCHIVE
from agent_offline_eval.local import expand
from agent_offline_eval import pdh_diagnostics as pdh
from agent_offline_eval.pdh_prompt import ARCHIVE as PAIRS, STAGED, EXTRA, protocol
from agent_offline_eval.retest import RETEST, SHORT, audit_retest, score_short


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

    def test_short_instruction_is_separate_from_the_explicit_pdh_task(self):
        offline, short = audit_retest()
        self.assertEqual(short["attempted"], 20)
        self.assertEqual(short["final_instances"], {"PDHS": 16, "ACCM+PDHS+TRIG": 2, "empty": 2})
        self.assertEqual(short["passed"], 0)
        self.assertEqual(sum(offline["summary"][g]["attempted"] for g in MODEL_GROUPS), 72)
        for g in MODEL_GROUPS:
            self.assertEqual(offline["by_task_local_model"][g]["pdh_internal"]["attempted"], 3)

    def test_same_instruction_and_budget_in_every_paired_comparison(self):
        metadata, rows = read_archive(PAIRS)
        self.assertEqual(metadata, protocol())
        self.assertEqual(metadata["prompts"]["short"], "搭建 PDH 实验光路")
        self.assertEqual(metadata["prompts"]["routing"], self.tasks["pdh_internal"]["prompt"])
        self.assertEqual(metadata["prompts"]["independent"], self.tasks["pdh_internal"]["prompt"] + EXTRA)
        self.assertFalse(metadata["skill"])
        self.assertEqual(metadata["model"], read_archive(RETEST)[0]["model_profiles"]["local_model_named"])
        self.assertEqual(len(rows), 60)
        for group in metadata["prompts"]:
            self.assertEqual([r["seed"] for r in rows if r["condition"] == group], list(range(61,81)))
        for mutation in ("seed", "model", "prompt", "action"):
            plan, cases = deepcopy((metadata, rows))
            if mutation == "seed":
                cases[-1] = cases[0]
            elif mutation == "model":
                plan["model"]["max_output_tokens"] += 1
            elif mutation == "prompt":
                cases[0]["prompt_sha256"] = cases[1]["prompt_sha256"]
            elif mutation == "action":
                cases[0]["events"][0]["action"] = ["list"]
            with self.subTest(mutation=mutation), patch.object(pdh, "read_archive", return_value=(plan,cases)):
                with self.assertRaises(ValueError):
                    pdh.read_comparison(PAIRS)

    def test_staged_requests_reuse_actual_receipts_and_share_one_budget(self):
        plan, rows = read_archive(STAGED)
        self.assertEqual(plan, protocol(True))
        self.assertEqual(plan["prompts"], {"routing": self.tasks["pdh_internal"]["prompt"]})
        self.assertEqual(plan["seeds"], [41, 42, 43])
        for key, value in protocol()["model"].items():
            self.assertEqual(plan["model"][key], 3 if key == "max_turns" else value)
        for row in rows:
            self.assertLessEqual(len(row["events"]), 32)
            self.assertEqual(len(row["steps"]), 3)
            self.assertTrue(all(step["output_tokens"] <= 700 for step in row["steps"]))
        rows[0]["events"][0]["detail"] += "!"
        with patch.object(pdh, "read_archive", return_value=(plan,rows)):
            with self.assertRaisesRegex(ValueError, "feedback"):
                pdh.read_comparison(STAGED, True)

    def test_completed_pdh_connection_list_is_checked_against_actual_canvas(self):
        report = pdh.audit_prompts()
        self.assertEqual(sum(g["normal_stop"] for g in report["original"].values()), 26)
        self.assertEqual(sum(g["total_calls"] for g in report["original"].values()), 30)
        self.assertEqual(report["original"]["short_pdh"]["one_call"], 19)
        self.assertEqual(report["original"]["local_model_named"]["shared_accumulator"], 3)
        for counts in report["paired"].values():
            self.assertEqual(sum(counts.values()), 20)
        for values in report["instruction"].values():
            self.assertEqual(sum(values["matched_distribution"].values()), 20)
            self.assertLessEqual(values["passed"], values["canvas_correct"])
            self.assertLessEqual(values["passed_after_truncation"], values["truncated"])
            self.assertLessEqual(values["canvas_correct"], values["exact_nodes"])
        changed = report["paired"]["short_to_independent"]
        groups = report["instruction"]
        self.assertEqual(changed["gained"]-changed["lost"], groups["independent"]["passed"]-groups["short"]["passed"])

    def test_mutating_the_short_instruction_or_repeating_a_seed_is_detected(self):
        meta = json.loads((RETEST/"manifest.json").read_text())
        with gzip.open(RETEST/SHORT, "rt") as f:
            rows = list(map(json.loads, f))
        with self.assertRaisesRegex(ValueError, "seed set"):
            score_short(meta, rows[:-1]+[rows[0]])
        meta["short_pdh"]["prompt"] = self.tasks["pdh_internal"]["prompt"]
        with self.assertRaisesRegex(ValueError, "instruction"):
            score_short(meta, rows)

    def test_detailed_pdh_plans_are_checked_by_source_and_destination(self):
        _, rows = read_archive(RETEST)
        trials = [r for r in rows if r["actor"] in MODEL_GROUPS and r["task_id"] == "pdh_internal"]
        self.assertEqual(len(trials), 6)
        for row in trials:
            end = row["events"][-1]["state"]
            if row["actor"] == "local_model":
                self.assertEqual(end["edges"], [["ACCM", 1, "TRIG", 0]])
                for e in row["events"]:
                    if e["action"][0] == "connect":
                        self.assertEqual(e["status"], "invalid_action")
                        self.assertTrue(any(isinstance(e["action"][k], str) for k in (2, 4)))
            else:
                self.assertEqual((len(end["nodes"]), len(end["edges"])), (9, 11))
                self.assertNotIn("ACC2", end["nodes"])
                self.assertIn(["ACCM", 0, "LTRN", 1], end["edges"])
                self.assertIn(["ACCM", 0, "PDHS", 1], end["edges"])
                self.assertIn(["PDHS", 2, "ACCM", 3], end["edges"])
                self.assertTrue(any(a == "ACCM" and b == "TRIG" for a, _, b, _ in end["edges"]))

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
