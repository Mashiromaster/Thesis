"""The chapter's traceability rows distinguish active results, archived studies and measurement plans."""
import hashlib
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
                         ["F1", "F2", "R1", "R2", "A1", "A2", "A3", "A4", "L1", "L2", "U1", "S1", "S2", "S3"])
        archived = {row["id"]: row for row in report["chains"] if row.get("status") == "deferred"}
        self.assertEqual(set(archived), {"A2", "L2"})
        for mark, section in (("A2", "5.5.1"), ("L2", "5.5.2")):
            self.assertEqual(archived[mark]["verification_sections"], [])
            self.assertEqual(archived[mark]["archived_verification_sections"], [section])
            self.assertEqual(archived[mark]["deferred_to"], "毕业论文初稿/双光梳实验_暂存.md")
        for row in report["chains"]:
            if row["id"] not in archived:
                self.assertTrue(row["verification_sections"])
            self.assertTrue(row["evidence"])
            for path in row["evidence"]:
                self.assertEqual(report["evidence_sha256"][path],
                                 hashlib.sha256((ledger.EVIDENCE / path).read_bytes()).hexdigest())
        observations = {row["id"]: row["observations"] for row in report["chains"]}
        plot = observations["L1"]["plot"]
        self.assertEqual(plot["plot_columns"], 10)
        self.assertEqual(plot["free_minus_FPGA_dB"], 38)
        self.assertEqual(plot["paired_median_dB"], 37.9)
        self.assertEqual(plot["paired_range_dB"], [37.4, 38.5])
        self.assertEqual(plot["median_below_and_above_15_Hz_dB"], [37.8, 38.1])
        self.assertEqual(plot["dB_per_vertical_pixel"], 0.24)
        self.assertEqual(plot["opposite_one_pixel_shifts_dB"], 0.48)
        self.assertEqual(observations["L2"]["integral_increase_percent"], 20)
        self.assertEqual(observations["A4"]["unique_links"], 58)
        ram = observations["U1"]["baseline_parameter_ram"]
        self.assertEqual(ram["update_cycle"] - ram["commit_cycle"], 3)
        self.assertEqual(ram["word_zero_readback_cycle"] - ram["update_cycle"], 1)
        self.assertEqual(observations["U1"]["included_in_suite"], 64)
        self.assertLessEqual(observations["U1"]["included_in_suite"], observations["S1"]["upstream_total"])
        self.assertEqual(observations["S1"]["upstream_failures"], 1)
        planning = observations["S1"]
        self.assertEqual(planning["model_profile"]["name"], "qwen3.8:27b")
        self.assertEqual(planning["short_instruction"]["attempted"], 20)
        self.assertEqual([s["attempted"] for s in planning["offline_model_trials"].values()], [36, 36])
        prompt = planning["pdh_prompt_comparison"]
        self.assertEqual(prompt["original"]["local_model_named"]["matched_distribution"], {"7": 1, "8": 2})
        self.assertEqual([s["attempted"] for s in prompt["instruction"].values()], [20, 20, 20])
        self.assertEqual(prompt["staged"]["attempted"], 3)
        self.assertEqual([s["seed"] for s in prompt["staged_details"]], [41, 42, 43])
        for task in planning["two_input_selection"].values():
            self.assertEqual(sum(task[k] for k in ("correct", "swapped", "repeated", "invalid")), 12)
        selection = observations["S1"]["skill_selection"]
        self.assertEqual(selection["correct_by_target"], {"pdh-design": 12, "mix-filter": 9, "view": 5})
        self.assertEqual((selection["prompts"], selection["trials"]), (6, 36))
        comparison = observations["S1"]["instruction_comparison"]
        self.assertEqual((comparison["model"], comparison["per_condition"]), ("Qwen-27B", 20))
        self.assertEqual(comparison["without_skill"], {"correct": 103, "incorrect": 17, "attempted": 120})
        self.assertEqual(comparison["with_skill"], {"correct": 119, "incorrect": 1, "attempted": 120})
        self.assertEqual(comparison["pdh_correct_by_model"], {
            "Qwen-1.5B": 2, "Qwen-7B": 4, "Qwen-27B": 15,
            "deepseek-v4 pro": 17, "chatgpt-6.3Astra": 20, "claude-Fable5": 20,
        })
        self.assertEqual(comparison["manuscript_labels"], {
            "Qwen-1.5B": "Qwen（1.5B）", "Qwen-7B": "Qwen（7B）", "Qwen-27B": "Qwen（27B）",
            "deepseek-v4 pro": "DeepSeek-V4-Pro", "chatgpt-6.3Astra": "GPT-6.3 Astra",
            "claude-Fable5": "Claude Fable 5",
        })
        self.assertEqual({row["domain"] for row in report["unmeasured"]},
                         {"实现时序及资源", "板级", "独立频率稳定度", "人机任务对照", "新模块的板级验证与跨任务改进"})
        self.assertTrue(all(row["status"] == "not_measured_here" for row in report["unmeasured"]))

    def test_deferred_chapter_matches_original_study(self):
        text = ledger.DEFERRED.read_text()
        start = text.index("## 5.5 双光梳本振校准与单自由度锁定\n")
        end = text.index("## 已从正文分离的关联论述（恢复清单）\n")
        # Original section between the 5.5 and 5.6 headings in a5a5120, including trailing newlines.
        self.assertEqual(hashlib.sha256(text[start:end].encode()).hexdigest(),
                         "881421e92b83bda5ea6d77b6e4f968351f9d227eabcbd378e3ada45513d2cbb2")

    def test_recovery_notes_cannot_supply_missing_evidence(self):
        read = Path.read_text
        for mark, term in (("A2", r"\frac{S[n]}{256}"), ("L2", "3.7 GHz")):
            def changed(path, *args, **kwargs):
                text = read(path, *args, **kwargs)
                if path == ledger.DEFERRED:
                    return text.replace(term, "") + "\n" + term
                return text

            with self.subTest(chain=mark), patch.object(Path, "read_text", changed):
                with self.assertRaisesRegex(ValueError, "^" + mark + ":"):
                    ledger.audit()

    def test_dds_offset_timing_and_independent_implementations(self):
        sine = ledger.loop_sine
        core = sine.load_rows(sine.CORE_DATA, sine.CORE_FIELDS)
        pairs = sine.load_rows(sine.PAIR_DATA, sine.PAIR_FIELDS)
        report = sine.evaluate(core, pairs)
        self.assertEqual(report["core"]["original_offset_matches_at"], [543, 671])
        self.assertEqual(report["core"]["original_peak_absolute_error_codes"], 46340)
        self.assertEqual(report["wrapper"]["period_samples"], [256, 128])
        self.assertEqual(report["wrapper"]["quarter_period_samples"], [64, 32])
        self.assertEqual(core[0], (0, 0, 804, 804, 804))
        self.assertEqual(core[575], (575, 1, 32767, 0, 0))
        self.assertEqual([core[n][1] for n in (512, 513, 768, 769)], [0, 1, 1, 0])
        for group, advance in ((pairs[:256], 64), (pairs[256:], 32)):
            a, b = zip(*(row[2:] for row in group))
            self.assertEqual(a[advance:]+a[:advance], b)

    def test_dds_checks_the_reported_mismatches_in_both_chapters(self):
        read = Path.read_text
        for chapter, section in (("第四章_", "4.3"), ("第五章_", "5.5.2")):
            def changed(path, *args, **kwargs):
                text = read(path, *args, **kwargs)
                if path.name.startswith(chapter):
                    return text.replace("256 个样本中有 254 个", "256 个样本中有 0 个")
                return text

            with self.subTest(section=section), patch.object(Path, "read_text", changed):
                with self.assertRaisesRegex(ValueError, f"S3: Sine experiment differs from Section {section}"):
                    ledger.audit()

    def test_dds_rejects_ignored_offset_and_non_quadrature_outputs(self):
        sine = ledger.loop_sine
        core = sine.load_rows(sine.CORE_DATA, sine.CORE_FIELDS)
        pairs = sine.load_rows(sine.PAIR_DATA, sine.PAIR_FIELDS)
        with self.assertRaisesRegex(ValueError, "corrected sample"):
            sine.evaluate([(n, flag, a, a, ref) for n, flag, a, b, ref in core], pairs)
        with self.assertRaisesRegex(ValueError, "quadrature mismatch"):
            sine.evaluate(core, [(step, n, a, a) for step, n, a, b in pairs])

    def test_instruction_counts_and_percentages_must_match_all_three_tables(self):
        original = Path.read_text
        for before, after in (
            ("| 搭建 PDH 实验光路 | 15 | 5 | 75 |", "| 搭建 PDH 实验光路 | 14 | 6 | 70 |"),
            ("| 合计 | 119 | 1 | 99.17 | 13.33 |", "| 合计 | 119 | 1 | 99.17 | 13.34 |"),
            ("| Qwen（27B） | 15 | 5 | 75 |", "| Qwen（27B） | 19 | 1 | 95 |"),
            ("| Qwen（27B） |", "| Qwen3.8-27B |"),
            ("| GPT-6.3 Astra |", "| chatgpt-6.3Astra |"),
        ):
            def changed(path):
                text = original(path)
                return text.replace(before, after) if path.name.startswith("第四章_") else text

            with self.subTest(row=before), patch.object(Path, "read_text", changed):
                with self.assertRaisesRegex(ValueError, r"S1: Table 4\."):
                    ledger.instruction_comparison_check()

    def test_instruction_summary_rejects_missing_trial(self):
        data = ledger.read(ledger.INSTRUCTION_COUNTS)
        data["instructions"][0]["without_skill"]["incorrect"] -= 1
        with patch.object(ledger, "read", return_value=data):
            with self.assertRaisesRegex(ValueError, "Instruction counts inconsistent"):
                ledger.instruction_comparison_check()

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
        text = ledger.CHAPTER.read_text().replace("第 5.6 节", "第 5.5 节", 1)
        with patch.object(ledger, "CHAPTER", wraps=ledger.CHAPTER) as chapter:
            chapter.read_text.return_value = text
            with self.assertRaisesRegex(ValueError, r"Section 5\.1"):
                ledger.audit()

    def test_stale_frontend_section_in_prose_is_detected(self):
        text = ledger.CHAPTER.read_text().replace("第 5.2 节", "第 5.3 节", 1)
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
            if path == ledger.RERUN+"optical_completion.json":
                trial = content["tasks"]["pdh"]["trials"][0]
                trial["matched"] = not trial["matched"]
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "S1"):
                ledger.audit()

    def test_retest_rejects_an_altered_source_prompt(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == ledger.RERUN+"optical_completion.json":
                content["tasks"]["sclo"]["trials"][0]["prompt"] += "另选同一信号源"
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "wrong prompt"):
                ledger.optical_checks()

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

    def test_pdh_range_contrast_must_start_from_the_nominal_capture(self):
        read = ledger.read

        def changed(path):
            content = read(path)
            if path == "reports/pdh_closed_loop.json":
                content["cases"]["range_limit_after_capture"] = content["cases"]["range_limit"]
            return content

        with patch.object(ledger, "read", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "A1"):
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
