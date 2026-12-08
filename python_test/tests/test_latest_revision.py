"""Protect version attribution and independently replay the changed pipelines."""
import csv
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cases import SPECS, all_cases
from latest_revision.audit import audit
from latest_revision.reference_models import install
from models import MODELS
from models.fixed import signed
import runtime_aba

LATEST = ROOT/"latest_revision/results"


class LatestRevisionEvidence(unittest.TestCase):
    def test_archive_and_version_scopes_match_the_saved_audit(self):
        report = audit()
        self.assertTrue(report["archive_integrity_passed"])
        self.assertEqual(report, json.loads((ROOT/"reports/latest_revision.json").read_text()))
        self.assertEqual(report["software"], {"total":536,"passed":524,"skipped":11,"failures":1,"errors":0})
        self.assertEqual(report["rtl"]["unchanged_csv"],71)

    def test_changed_ram_and_router_reference_predictions(self):
        registry = dict(MODELS)
        install(registry)
        summary = json.loads((LATEST/"rtl_replay.json").read_text())
        changed = {r["case"] for r in summary["csv_comparisons"] if not r["byte_identical_to_retained_csv"]}
        self.assertEqual(len(changed),11)
        for case in all_cases():
            if case.name not in changed:
                continue
            model = registry[case.core](case.mode)
            with (LATEST/"data"/(case.name+".csv")).open() as stream:
                rows = list(csv.DictReader(stream))
            for n,(stimulus,row) in enumerate(zip(case.rows,rows,strict=True)):
                expected = model.step(stimulus)
                if n < case.valid_from:
                    continue
                for name,width in SPECS[case.core].outputs.items():
                    observed = int(row["rtl_"+name],0) if width>64 else int(row["rtl_"+name])
                    predicted = signed(expected[name],16) if width==16 else expected[name]
                    self.assertEqual(observed,predicted,(case.name,n,name))

    def test_latest_aba_predictions_and_actual_arrival_events(self):
        registry = dict(MODELS)
        install(registry)
        params = [int(v,16) for v in (LATEST/"vectors/runtime_aba_parameters.txt").read_text().split()]
        with patch.object(runtime_aba,"MODELS",registry):
            predictions = runtime_aba.reference(runtime_aba.stimuli(),*params)
        with (LATEST/"data/runtime_aba.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        for n in range(160,len(rows)):
            for key,width in runtime_aba.FIELDS.items():
                value = signed(predictions[n][key],16) if width==16 else predictions[n][key]
                self.assertEqual(int(rows[n]["rtl_"+key]),value,(n,key))
        report=json.loads((LATEST/"reports/runtime_propagation.json").read_text())
        for event in report["events"]:
            self.assertEqual([event[k]["delay_ns"] for k in ("route_word","pid_input","pid","monitor")],[12,24,40,48])
            self.assertEqual(event["monitor_difference_from_target_lsb"]["peak_after_arrival"],0)

    def test_mcp_incompatible_result_is_a_successfully_processed_rejection(self):
        report=json.loads((LATEST/"mcp_stdio.json").read_text())
        rejected=next(c for c in report["calls"] if c["tool"]=="validate_connection" and not c["expected_accept"])
        self.assertTrue(rejected["response"]["ok"])
        self.assertFalse(rejected["response"]["compatible"])
        self.assertTrue(rejected["matched_expectation"])


if __name__=="__main__": unittest.main()
