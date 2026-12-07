"""Re-audit actual canvas records and guard against false layout success."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"agent_live"))
from audit import audit as audit_live
from judge import judge


class LiveAgentEvidence(unittest.TestCase):
    def test_raw_artifacts_and_source_versions_match_audit(self):
        saved = json.loads((ROOT/"reports/agent_live.json").read_text())
        self.assertEqual(audit_live(),saved)
        self.assertEqual(saved["changed_engineering_files"],["FPGA_Agent/canvas_bridge.py"])
        for variant, folder in (("original",""),("fixed","fixed")):
            source = ROOT/"agent_live/sources"/f"canvas_bridge.{variant}.py"
            manifest = json.loads((ROOT/"experiments/agent_live_20261208"/folder/"manifest.json").read_text())
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),manifest["source_files_sha256"]["FPGA_Agent/canvas_bridge.py"])

    def test_failed_layout_is_not_accepted_as_successful_canvas_task(self):
        results = audit_live()
        original = results["original_mcp_operator"]
        self.assertEqual((original["attempts"],original["passed"]),(1,0))
        first = next(t for t in results["trials"] if t["path"].startswith("01_"))
        self.assertTrue(first["topology_correct"])
        self.assertFalse(first["checks"]["layout_call_succeeded"])

    def test_live_plans_replays_and_authentication_failures_are_separate(self):
        report = audit_live()
        self.assertEqual(report["repaired_mcp_operator"]["passed"],2)
        self.assertEqual(report["exact_tool_replays"]["attempts"],4)
        self.assertEqual(report["exact_tool_replays"]["passed"],4)
        self.assertEqual(report["original_application_agent"]["failed"],1)
        self.assertEqual(report["device_trials"],0)
        self.assertEqual(report["human_manual_gui_trials"],0)
        for trial in report["trials"]:
            self.assertIsNone(trial["register_readback_matches"])
        for result in report["repeat_consistency"].values():
            self.assertTrue(result["equal_topology_and_parameters"])

    def test_modified_existing_parameters_are_rejected(self):
        folder=ROOT/"experiments/agent_live_20261208/fixed_filter/01_insert_filter_canvas_codex_mcp"
        result=json.loads((folder/"result.json").read_text())
        initial=json.loads((folder/"initial.json").read_text())
        final=json.loads((folder/"final.json").read_text())
        self.assertTrue(judge(result["task"],initial,final,result["tool_calls"])["canvas_correct"])
        changed=deepcopy(final)
        node=next(n for n in changed["nodes"] if n["name"]=="PIDC")
        node["params"]["gain_p"]=123456
        self.assertFalse(judge(result["task"],initial,changed,result["tool_calls"])["canvas_correct"])


if __name__ == "__main__": unittest.main()
