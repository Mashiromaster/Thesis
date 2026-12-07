"""Independently check the retained boundary traces and their interpretation."""

import csv
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from audit_agent_contracts import audit
from runtime_aba import propagation_audit


class BoundaryEvidence(unittest.TestCase):
    def test_boundary_data_match_reports_and_cycle_models(self):
        summary=json.loads((ROOT/"reports/boundary_validation.json").read_text())
        self.assertTrue(summary["passed"])
        self.assertEqual(summary["cases"],9)
        for name,digest in summary["data_sha256"].items():
            path=ROOT/"data"/(name+".csv")
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),digest)
            result=json.loads((ROOT/"reports"/(name+".json")).read_text())
            self.assertEqual(result["mismatched_signal_samples"],0)
            with path.open() as f:
                for r in csv.DictReader(f):
                    if int(r["cycle"])<160:continue
                    for key in r:
                        if key.startswith("rtl_"):
                            self.assertEqual(r[key],r["model_"+key[4:]],(name,r["cycle"],key))

    def test_pdh_restart_and_manual_recovery_from_raw_data(self):
        with (ROOT/"data/pdh_restart_retained.csv").open() as f:
            rows=list(csv.DictReader(f))
        r=rows[17445]
        self.assertEqual((r["rtl_pid_enable"],r["vcd_measurement_done"],r["vcd_scan_duration"]),("0","0","400"))
        for name in ("reset","fresh"):
            with (ROOT/"data"/("pdh_restart_"+name+".csv")).open() as f:
                self.assertTrue(all(r["rtl_pid_enable"]=="1" for r in csv.DictReader(f) if 11000<=int(r["cycle"])<23000))
        with (ROOT/"data/pdh_manual_recovery.csv").open() as f: rows=list(csv.DictReader(f))
        self.assertTrue(all(r["rtl_pid_enable"]=="1" for r in rows[761:1000]))
        self.assertEqual(rows[1391]["rtl_pid_enable"],"0")

    def test_scalo_early_and_locking_cancel(self):
        for name,final in (("early","0"),("locking","1")):
            with (ROOT/"data"/("scalo_cancel_"+name+".csv")).open() as f: rows=list(csv.DictReader(f))
            self.assertEqual(rows[828]["rtl_pid_reset_out"],"1")
            self.assertEqual(rows[829]["rtl_pid_reset_out"],"0")
            self.assertEqual(rows[-1]["rtl_pid_reset_out"],final)

    def test_iir_exact_unit_root_and_nonzero_state_record(self):
        with (ROOT/"data/iir_pole_sweep.csv").open() as f:
            points=[r for r in csv.DictReader(f) if float(r["cutoff_hz"])==1000]
        self.assertEqual(len(points),2)
        for r in points:
            self.assertEqual(2**25-int(r["a4_q25"])-int(r["a8_q25"]),0)
            self.assertEqual(r["strictly_inside_unit_circle"],"0")
        with (ROOT/"data/iir_unitroot_seeded.csv").open() as f:
            tail=[r for r in csv.DictReader(f) if int(r["cycle"])>=57344]
        self.assertTrue(all(r["sig_in"]=="0" for r in tail))
        self.assertGreater(max(abs(int(r["vcd_branch1_y0"])) for r in tail),1000000)
        self.assertIn("-32768",{r["rtl_sig_out"] for r in tail})
        self.assertIn("32767",{r["rtl_sig_out"] for r in tail})

    def test_switch_stages_against_always_selected_rtl(self):
        actual=propagation_audit(write_report=False)
        self.assertTrue(actual["passed"])
        self.assertEqual(actual,json.loads((ROOT/"reports/runtime_propagation.json").read_text()))
        for event in actual["events"]:
            self.assertEqual([event[k]["delay_ns"] for k in ("route_word","pid_input","pid","monitor")],[8,16,32,36])
            self.assertEqual(event["monitor_difference_from_target_lsb"]["peak_after_arrival"],0)

    def test_agent_contracts_are_source_probes_not_device_trials(self):
        result=audit()
        self.assertTrue(result["passed"])
        self.assertEqual(result,json.loads((ROOT/"reports/agent_contracts.json").read_text()))
        self.assertEqual(result["observed_calls"]["runtime_registration"],0)
        self.assertEqual(result["observed_calls"]["readbacks_during_upload_path"],0)


if __name__=="__main__":unittest.main()
