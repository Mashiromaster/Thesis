"""The chapter's traceability rows distinguish results from measurement plans."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import chapter5_evidence as ledger


class Chapter5Evidence(unittest.TestCase):
    def test_chapter_plan_matches_archived_evidence(self):
        report = ledger.audit()
        self.assertEqual(report, json.loads(ledger.REPORT.read_text()))
        self.assertEqual([e["id"] for e in report["chains"]],
                         ["F1", "F2", "R1", "R2", "A1", "A2", "A3", "A4", "L1", "L2", "U1", "S1", "S2"])
        observations = {row["id"]: row["observations"] for row in report["chains"]}
        self.assertEqual(observations["L1"]["plot"]["free_minus_FPGA_dB"], 38)
        self.assertEqual(observations["L2"]["integral_increase_percent"], 20)
        self.assertEqual(observations["A4"]["unique_links"], 58)
        ram = observations["U1"]["baseline_parameter_ram"]
        self.assertEqual(ram["update_cycle"] - ram["commit_cycle"], 3)
        self.assertEqual(ram["word_zero_readback_cycle"] - ram["update_cycle"], 1)
        self.assertEqual(observations["U1"]["included_in_suite"], 64)
        self.assertLessEqual(observations["U1"]["included_in_suite"], observations["S1"]["upstream_total"])
        self.assertEqual(observations["S1"]["upstream_failures"], 1)
        selection = observations["S1"]["skill_selection"]
        self.assertEqual(selection["correct_by_target"], {"pdh-design": 12, "mix-filter": 9, "view": 5})
        self.assertEqual((selection["prompts"], selection["trials"]), (6, 36))
        self.assertEqual({row["domain"] for row in report["unmeasured"]},
                         {"实现时序及资源", "板级", "独立频率稳定度", "人机任务与新 RTL"})
        self.assertTrue(all(row["status"] == "not_measured_here" for row in report["unmeasured"]))

    def test_skill_selection_rejects_changed_decisions_or_connections(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/agent_skill_selection.json":
                if error == "choice":
                    content["trials"][0]["raw"] = '{"choice":"C"}'
                elif error == "order":
                    content["trials"][1]["order"] = content["trials"][0]["order"]
                elif error == "port":
                    content["observations_by_choice"]["pdh-design"]["edges"][0][1] += 1
                elif error == "view":
                    content["observations_by_choice"]["view"]["nodes"].append("ACCM")
            if error == "figure" and path == "reports/agent_gateway_layout.json":
                content["connections"][0]["ports"][0] += 1
            return content

        for error in ("choice", "order", "port", "view", "figure"):
            with self.subTest(error=error), patch.object(ledger, "read", side_effect=changed):
                with self.assertRaisesRegex(ValueError, "S1: Skill selection"):
                    ledger.skill_selection_check()

    def test_pdh_replay_cannot_reuse_stale_instance_or_claim_hardware_readback(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/pdh_replay.json":
                case = content["cases"][1]
                if error == "target":
                    case["target"] = case["roles"]["scan"]
                elif error == "routing":
                    case["edges"][0][1] += 1
                elif error == "control":
                    content["stale_name_control"]["steps"] = case["steps"]
                else:
                    case["steps"][1]["effect"] = "hardware_verified"
            return content

        for error in ("target", "routing", "effect", "control"):
            with self.subTest(error=error), patch.object(ledger, "read", side_effect=changed):
                with self.assertRaisesRegex(ValueError, "S1: PDH (replay|stale-name)"):
                    ledger.audit()

    def test_live_mcp_requires_both_permission_settings_even_when_total_is_unchanged(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/agent_interfaces.json":
                checks = content["groups"]["mcp"]["passed"]
                selected = next(i for i, case in enumerate(checks) if "write_enabled_host_applies" in case)
                checks[selected] = "unrelated_check"
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "S2"):
                ledger.audit()

    def test_frontend_evidence_requires_the_recorded_passes(self):
        original = Path.read_text

        def changed(path, *args, **kwargs):
            text = original(path, *args, **kwargs)
            if path.name == "software_suite.log":
                return text.replace("test_apply_writes_and_reads_back_state) ... ok",
                                    "test_apply_writes_and_reads_back_state) ... FAIL")
            return text

        with patch.object(Path, "read_text", changed):
            with self.assertRaisesRegex(ValueError, "U1"):
                ledger.audit()

    def test_experiment_plan_cannot_omit_configuration_comparison(self):
        text = ledger.CHAPTER.read_text().replace("第 5.7.3 节", "第 5.6 节")
        with patch.object(ledger, "CHAPTER", wraps=ledger.CHAPTER) as chapter:
            chapter.read_text.return_value = text
            with self.assertRaisesRegex(ValueError, r"Section 5\.1"):
                ledger.audit()

    def test_stale_frontend_section_in_prose_is_detected(self):
        text = ledger.CHAPTER.read_text().replace("第 5.2.2 节", "第 5.2.1 节")
        with patch.object(ledger, "CHAPTER", wraps=ledger.CHAPTER) as chapter:
            chapter.read_text.return_value = text
            with self.assertRaisesRegex(ValueError, r"Section 5\.1"):
                ledger.audit()

    def test_optical_comparison_detects_duplicate_output_or_missing_source(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/optical_routes.json":
                edges = content["applications"]["sclo"]["composite"]["routes"]
                next(row for row in edges if row[1] == 18)[0] = 15
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "U1"):
                ledger.audit()

    def test_changed_model_choice_cannot_keep_the_archived_score(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/optical_completion.json":
                trial = content["tasks"]["pdh"]["trials"][0]
                trial["matched"] = not trial["matched"]
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "S1"):
                ledger.audit()

    def test_a_changed_integration_result_cannot_keep_the_same_conclusion(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path.endswith("/software_suite.json"):
                content["harness_real_runtime"]["passed"] -= 1
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "S1"):
                ledger.audit()

    def test_scalo_audit_rejects_a_claim_of_exact_negative_convergence(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/scalo_study.json":
                content["cases"]["ideal_lo_neg"]["measured_residual_slopes"][-1] = 0
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "A2"):
                ledger.audit()

    def test_pdh_numerical_model_cannot_be_reported_as_physical_evidence(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/pdh_closed_loop.json":
                content["physical_measurement"] = True
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "A1"):
                ledger.audit()


if __name__ == "__main__":
    unittest.main()
