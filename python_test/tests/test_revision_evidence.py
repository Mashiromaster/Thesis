"""Recompute added experiments and cross-check their raw simulator traces."""

import csv
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from audit_pdh import configuration,events
from runtime_aba import FIELDS,reference,stimuli,verify_saved
from models.fixed import signed
from vcd_utils import sample_vcd


class RevisionEvidence(unittest.TestCase):
    def test_aba_output_recomputed_from_retained_inputs(self):
        with (ROOT/"data/runtime_aba.csv").open() as f:
            rows=list(csv.DictReader(f))
        parameters=[int(x,16) for x in (ROOT/"vectors/runtime_aba_parameters.txt").read_text().split()]
        inputs=stimuli()
        expected=reference(inputs,*parameters)
        self.assertEqual(len(rows),len(expected))
        for n,(actual,inp,model) in enumerate(zip(rows,inputs,expected,strict=True)):
            for key,value in inp.items():
                self.assertEqual(int(actual[key]),value,(n,key))
            if n<160: continue
            for key,width in FIELDS.items():
                value=signed(model[key],16) if width==16 else model[key]
                self.assertEqual(int(actual["rtl_"+key]),value,(n,key))
        report=verify_saved()
        self.assertTrue(report["passed"],report["checks"])
        self.assertEqual(report,json.loads((ROOT/"reports/runtime_aba.json").read_text()))

    def test_aba_waveform_agrees_with_csv(self):
        with (ROOT/"data/runtime_aba.csv").open() as f:
            rows=list(csv.DictReader(f))
        suffixes={"fir":("tb_runtime_aba.fir_out",True),"iir":("tb_runtime_aba.iir_out",True),
                  "pid":("tb_runtime_aba.pid_out",True),"ram":("tb_runtime_aba.exposed",False),
                  "read":("tb_runtime_aba.rdata",False),"control":("tb_runtime_aba.ctrl_out",False)}
        sampled=sample_vcd(ROOT/"data/runtime_aba.vcd.gz",suffixes,len(rows))
        for n in range(160,len(rows)):
            row,raw=rows[n],sampled[n]
            for key in ("fir","iir","pid"):
                self.assertEqual(int(row["rtl_"+key]),raw[key],(n,key))
            self.assertEqual(int(row["rtl_route_word"]),raw["ram"] & 0xFFFFFFFF)
            self.assertEqual(int(row["rtl_control_word"]),(raw["ram"]>>512) & 0xFFFFFFFF)
            self.assertEqual(int(row["rtl_read_data"]),raw["read"])
            self.assertEqual(int(row["rtl_control_marker"]),raw["control"] & 1)

    def test_pdh_events_come_from_original_waveforms(self):
        result=events()
        self.assertTrue(result["passed"])
        self.assertEqual(result,json.loads((ROOT/"reports/pdh_events.json").read_text()))
        self.assertEqual(result["scan_duration_cycles"],400)
        self.assertEqual(result["lock_duration_cycles"],3200)

    def test_pdh_diagram_routes_match_archived_configuration(self):
        result=configuration()
        self.assertEqual(result,json.loads((ROOT/"reports/pdh_configuration.json").read_text()))
        self.assertEqual(result["data_routes"],13)
        self.assertEqual(result["control_routes"],2)
        self.assertFalse(result["mixer_control_connected"])
        sources=json.loads((ROOT/"paper_audit/source_manifest.json").read_text())
        for entry in sources["files"]:
            data=(ROOT/"paper_audit/sources"/entry["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),entry["sha256"])


if __name__=="__main__": unittest.main()
