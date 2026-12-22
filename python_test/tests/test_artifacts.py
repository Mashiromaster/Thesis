"""Independent integrity checks for retained simulation evidence and figures."""

import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT.parent/"tools"))
from chapter5_evidence import DEFERRED, agent_trial_sections
from audit_thesis import audit as audit_manuscript, catalog_paths, front_matter, manuscript_equations, manuscript_tables
from check_github_math import compare as compare_github_math
from thesis_tables import data_tables, plain_tables, preview_tables
from cases import SPECS,all_cases
from models import MODELS
from models.fixed import signed,unsigned
from run import verify_sources
from vcd_utils import sample_vcd
from audit_dds import audit


class SimulationEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases=all_cases()
        cls.summary=json.loads((ROOT/"reports/summary.json").read_text())

    def test_original_sources_match_manifest(self):
        self.assertTrue(verify_sources()["source_commit"])

    def test_complete_run_covers_every_case(self):
        self.assertEqual(self.summary["cases"],len(self.cases))
        self.assertEqual(self.summary["passed"],len(self.cases))
        self.assertEqual({x["name"] for x in self.summary["results"]},{x.name for x in self.cases})

    def test_all_buffer_modes_covered_for_thirteen_cores(self):
        for core in list(SPECS)[:13]:
            with self.subTest(core=core):
                self.assertEqual({c.mode for c in self.cases if c.core==core},{"buf_none","buf_for_io","buf_i_only","buf_o_only"})

    def test_raw_data_and_every_compared_port_sample(self):
        ports=registers=0
        for case in self.cases:
            with self.subTest(case=case.name):
                path=ROOT/"data"/(case.name+".csv")
                report=json.loads((ROOT/"reports"/(case.name+".json")).read_text())
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),report["data_sha256"])
                self.assertTrue(report["passed"])
                self.assertEqual(report["mismatched_signal_samples"],0)
                ports+=report["compared_port_samples"]
                registers+=report["compared_internal_samples"]
                with path.open() as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual(len(rows),len(case.rows))
                for row in rows[case.valid_from:]:
                    for key in SPECS[case.core].outputs:
                        self.assertNotEqual(row["rtl_"+key],"X")
                        self.assertEqual(row["rtl_"+key],row["model_"+key])
                for suffix,folder in ((".txt.gz","vectors"),(".vcd.gz","data"),(".log.gz","reports")):
                    self.assertGreater((ROOT/folder/(case.name+suffix)).stat().st_size,0)
        self.assertEqual(ports,self.summary["compared_port_samples"])
        self.assertEqual(registers,self.summary["compared_internal_samples"])

    def test_vcd_public_signals_agree_with_csv(self):
        selected={"cordic_sine":("sin_out",16),"dds_phase":("acc_out",16),"iir_lowpass_step":("sig_out",16),"pid_saturation":("feedback_out",16),"pdh_auto":("pid_enable",1),"scalo_calibration":("phase_out",16),"parameter_ram256_atomic":("ram_data_out",256)}
        case_map={c.name:c for c in self.cases}
        for name,(port,width) in selected.items():
            with self.subTest(case=name):
                c=case_map[name]
                samples=sample_vcd(ROOT/"data"/(name+".vcd.gz"),{"out":("tb_"+c.core.lower()+"."+port,width==16)},len(c.rows))
                with (ROOT/"data"/(name+".csv")).open() as f: rows=list(csv.DictReader(f))
                for i in range(c.valid_from,len(rows)):
                    value=rows[i]["rtl_"+port]
                    self.assertEqual(samples[i]["out"],int(value,16) if value.startswith("0x") else int(value))

    def test_exhaustive_phase_codes_and_independent_accuracy(self):
        case=next(c for c in self.cases if c.name=="cordic_full_scale")
        self.assertEqual(len({r["phase_in"] for r in case.rows[160:160+65536]}),65536)
        report=json.loads((ROOT/"reports/cordic_full_scale.json").read_text())
        self.assertLess(report["analytic_checks"]["sine_cosine_math"]["max_error_lsb"],2)

    def test_cordic_sample_offsets_and_zero_vector_boundary(self):
        data = ROOT / "latest_revision/results/data"
        scale = 32768 / math.pi
        cases = (("cordic_sine", 10), ("cordic_atan2", 11),
                 ("trigonometric_buf_for_io", 12), ("inv_trigonometric_buf_for_io", 13))
        for name, expected in cases:
            with self.subTest(case=name):
                with (data / (name + ".csv")).open() as f:
                    rows = list(csv.DictReader(f))

                def error(n, lag):
                    src, out = rows[n-lag], rows[n]
                    if "phase_in" in src:
                        ref = (0x7586A5 / 256) * math.sin(int(src["phase_in"]) / scale)
                        return abs(int(out["rtl_sin_out"]) - ref)
                    x, y = int(src["cos_in"]), int(src["sin_in"])
                    if x == y == 0:
                        return None
                    delta = int(out["rtl_phase_out"]) - scale * math.atan2(y, x)
                    return abs((delta + 32768) % 65536 - 32768)

                # The median estimates alignment even with near-zero boundary samples.
                def score(lag):
                    return median(e for n in range(180, len(rows)) if (e := error(n, lag)) is not None)

                self.assertEqual(min(range(1, 21), key=score), expected)
                if name == "inv_trigonometric_buf_for_io":
                    self.assertEqual([(int(r["cos_in"]), int(r["sin_in"])) for r in rows[167:169]],
                                     [(24202, 22486), (0, 0)])
                    self.assertEqual(int(rows[180]["rtl_phase_out"]), 6273)
                    self.assertAlmostEqual(error(180, expected), 1535.8, places=1)

    def test_dds_frequency_pause_reset_and_vcd_contract(self):
        result=audit()
        self.assertTrue(result["passed"],result["checks"])

    def test_fixed_width_negative_rounding_and_mixer_boundaries(self):
        self.assertEqual(signed(0x8000,16),-32768)
        self.assertEqual(unsigned(-1,16),65535)
        self.assertEqual(signed(-32769,16),32767)
        m=MODELS["mixer"]()
        for a in (-32768,-1,0,1,32767):
            for b in (-32768,-1,0,1,32767):
                r=m.step({"rst":0,"param":0,"sig_a_in":unsigned(a,16),"sig_b_in":unsigned(b,16)})
                self.assertEqual(signed(r["sig_out"],16),(a*b)//65536)

    def test_module_inventory_matches_top_level_wiring(self):
        """Check Table 2.1 against the archived bus decoder and signal banks."""
        sources = ROOT/"latest_revision/sources"
        top = (sources/"Top.vhdl").read_text().lower()
        package = (sources/"packages/mypak.vhdl").read_text().lower()
        addresses = dict(re.findall(r"constant (bus_\w+_addr)\s*:.*?to_unsigned\((\d+),", package))
        blocks = re.findall(r"module_(\d+)_block\s*:\s*block(.*?)end block module_\1_block;", top, re.S)
        inventory = {}
        for number, block in blocks:
            symbol = re.search(r"mbus\s*=\s*(\w+)", block)[1]
            self.assertEqual(addresses[symbol], number)
            kind = re.search(r"entity work\.module_(\w+)", block)[1]
            # A module input uses a router output, and vice versa.
            ports = tuple(block.count(f"{bank}_bank_{direction}(")
                          for bank in ("sig", "ctrl") for direction in ("out", "in"))
            inventory[int(number)] = (kind, ports)
        self.assertEqual(set(inventory), set(range(1, 36)))
        self.assertEqual(inventory.pop(1)[0], "signal_router")
        self.assertEqual(inventory.pop(5)[0], "moku_mim_wrapper")

        text = (ROOT.parent/"毕业论文初稿/第二章_硬件架构与数字控制实现.md").read_text()
        table = re.search(r"^表 2\.1 [^\n]+\n\n((?:\|[^\n]+\n)+)", text, re.M)[1]
        header, separator, *rows = table.splitlines()
        self.assertEqual([c.strip() for c in header.strip("|").split("|")],
                         ["功能", "基础模块", "实例数", "数据输入／输出", "控制输入／输出"])
        self.assertEqual(len(separator.strip("|").split("|")), 5)
        kinds = {
            "相位累加器": "accumulator", "三角函数运算器": "trigonometric",
            "混频器": "mixer", "FIR 滤波器": "fir_filter", "IIR 滤波器": "iir_filter",
            "四象限反正切运算器": "inv_trigonometric", "相位解卷绕模块": "unwrapper",
            "PID 控制器": "pid_controller", "二维线性变换器": "linear_transformer",
            "缩放器": "scaler", "通用状态机": "general_state_machine",
            "PDH 状态机": "pdh_state_machine", "SCALO 状态机": "scalo_state_machine",
        }
        self.assertEqual(len(rows), len(kinds))
        for row in rows:
            _, name, count, data, control = [c.strip() for c in row.strip("|").split("|")]
            with self.subTest(module=name):
                ports = tuple(map(int, data.split("／") + control.split("／")))
                self.assertIn(name, kinds)
                kind = kinds.pop(name)
                ids = [addr for addr, (entity, _) in inventory.items() if entity == kind]
                self.assertTrue(ids)
                self.assertEqual(len(ids), int(count))
                for address in ids:
                    self.assertEqual(inventory.pop(address), (kind, ports))
        self.assertFalse(kinds)
        self.assertFalse(inventory)

    def test_frontend_demodulation_wiring_from_input_a_to_output_a(self):
        config = json.loads((ROOT/"reports/frontend_demod_wiring.json").read_text())
        self.assertEqual(config["mode"], "Free Mode")
        self.assertCountEqual([n["name"] for n in config["nodes"]],
                              ["MIXR", "FIRF", "PIDC", "SCLR", "ACCM", "TRIG", "LOW"])

        def port(ref):
            return (ref["name"] if ref["kind"] == "border" else ref["node_name"], ref["index"])

        self.assertCountEqual([(port(e["src"]), port(e["dst"])) for e in config["edges"]], [
            (("Border_out_0", 0), ("MIXR", 0)),
            (("ACCM", 1), ("TRIG", 0)),
            (("TRIG", 0), ("MIXR", 1)),
            (("MIXR", 0), ("FIRF", 0)),
            (("FIRF", 0), ("PIDC", 1)),
            (("LOW", 0), ("PIDC", 0)),
            (("PIDC", 0), ("SCLR", 0)),
            (("SCLR", 0), ("Border_in_0", 0)),
        ])

    def test_frontend_composite_bindings_match_table_and_routes(self):
        # Check the saved logical branch and its reallocated hardware separately.
        replay = json.loads((ROOT/"reports/frontend_reuse.json").read_text())
        package = (ROOT/"latest_revision/sources/packages/mypak.vhdl").read_text()
        addresses = dict(re.findall(r"constant BUS_(\w+)_ADDR\s*:.*?to_unsigned\((\d+),", package))
        chapter = (ROOT.parent/"毕业论文初稿/第三章_上位机软件设计.md").read_text()
        table = re.search(r"^表 3\.1 [^\n]+\n\n((?:\|[^\n]+\n)+)", chapter, re.M)[1]
        rows = table.splitlines()[2:]
        self.assertEqual(len(rows), 2)
        self.assertEqual(replay["exposed_parameters"], ["pi_corner", "scale"])
        for col, phase in enumerate(("original", "reloaded"), 3):
            graph = replay[phase]
            self.assertEqual(len(graph["branches"]), 2)
            routes = {dst: src for src, dst in graph["source_to_destination"]}
            self.assertEqual(len(routes), 14)
            for i, (branch, row) in enumerate(zip(graph["branches"], rows)):
                cells = [v.strip() for v in row.strip("|").split("|")]
                self.assertEqual(cells[:3], [str(i+1), f"正弦参考 {i+1}", "AB"[i]])
                self.assertEqual(cells[col].split("、"), [addresses[n] for n in branch["instances"]])
                self.assertEqual(float(cells[5].removesuffix(" Hz").replace(",", "")), round(branch["pi_hz"], 3))
                self.assertEqual(branch["reference_source"], (2, 24)[i])
                self.assertEqual(branch["output_destination"], 56+i)
                # Follow each path from its mixer through the FIR, PID and scaler.
                a, b, fir, pid, scale, out = {
                    "MIXR": (12, 13, 11, 10, 5, 5), "MIX2": (20, 21, 19, 24, 14, 17),
                }[branch["instances"][0]]
                self.assertEqual([routes[a], routes[b], routes[56+i]], [56, (2, 24)[i], out])
                self.assertEqual([routes[fir], routes[pid], routes[scale]],
                                 [16, 15, 14] if out == 5 else [22, 21, 27])

    def test_scripted_agent_reuses_a_branch_without_writing_to_the_first(self):
        edit = json.loads((ROOT/"reports/agent_reuse.json").read_text())
        chapter = (ROOT.parent/"毕业论文初稿/第五章_实验设计与验证.md").read_text()
        section, _, _ = agent_trial_sections(chapter)
        self.assertIn("> " + edit["instruction"], section)
        self.assertFalse(edit["model_inference"] or edit["hardware_tested"])
        calls = edit["scripted_calls"]
        self.assertEqual([c["status"] for c in calls], ["read_only"]*4 + ["local_staged"]*8 + ["read_only"])
        self.assertEqual([c["tool"] for c in calls],
                         ["list_modules"] + ["get_module_info"]*3 + ["create_module"]*3 +
                         ["connect_modules"]*3 + ["set_parameter"]*2 + ["list_modules"])
        self.assertEqual([c["allocated"] for c in calls[4:7]], edit["new_nodes"])
        self.assertEqual(calls[6]["arguments"]["module_type"], "解调反馈")
        keys = ("source_node", "source_port", "destination_node", "destination_port")
        edges = sorted([call["arguments"][key] for key in keys] for call in calls[7:10])
        self.assertEqual(edges, edit["new_edges"])
        self.assertEqual(edges, [["ACC2", 1, "TRI2", 0], ["SCLR", 0, "UCMP2", 0], ["TRI2", 0, "UCMP2", 1]])
        self.assertIn(["SCLR", 0, "UCMP1", 0], edit["preserved_edges"])
        self.assertEqual([call["arguments"] for call in calls[10:12]],
                         [{"node_name": "ACC2", "params": {"freq": 6000000}},
                          {"node_name": "UCMP2", "params": {"<PI交点频率>": 1000}}])
        self.assertNotIn(edit["output_b_via_qt"], edit["staged_routes"])

    def test_fir_edit_examples_match_archived_calls(self):
        with gzip.open(ROOT/"experiments/agent_offline_v1/trials.jsonl.gz", "rt") as records:
            trials = {r["trial_id"]: r["events"] for r in map(json.loads, records)}
        reference = trials["reference/insert_fir"]
        self.assertEqual([e["action"][0] for e in reference], ["create", "connect", "cut", "connect", "connect"])
        self.assertEqual(reference[1]["status"], "failed")
        bypass = trials["negative_control/fir_bypass"]
        good, bad = (events[-1]["state"]["edges"] for events in (reference, bypass))
        self.assertEqual(len(good), len(bad))
        self.assertIn(["FIRF", 0, "PIDC", 1], good)
        self.assertIn(["TRIG", 0, "PIDC", 1], bad)
        for seed in (42, 43):
            create, first, second = trials[f"local_model_named/insert_fir-{seed}"]
            self.assertIn("FIRF", create["state"]["nodes"])
            for event in (first, second):
                self.assertIn("FIR2", event["action"])
                self.assertEqual(event["status"], "failed")

    def test_optical_routes_match_archived_ports_with_and_without_a_branch(self):
        from optical_routes import reference
        data = json.loads((ROOT/"reports/optical_routes.json").read_text())["applications"]
        for key in ("pdh", "sclo"):
            app = data[key]
            expected = reference(ROOT/"paper_audit/sources", key)
            self.assertEqual(app["reference"], expected)
            for version in ("flat", "composite"):
                case = app[version]
                self.assertEqual(case["routes"], sorted(row[2:] for row in expected))
                self.assertEqual(case["border"], sorted([s, d] for _, _, s, d in expected
                                                        if 56 <= s < 64 or 56 <= d < 64))
                self.assertEqual(case["gateway_connections"] + len(case["internal"]) + len(case["border"]), 15)
            self.assertEqual(app["composite"]["slots"]["UCMP1"], ["MIXR", "FIRF"])
        self.assertEqual(data["pdh"]["composite"]["slots"]["FIR2"], ["FIR2"])
        self.assertEqual(data["sclo"]["composite"]["slots"]["UCMP2"], ["MIX2", "FIR2"])
        shared = set(data["pdh"]["flat"]["slots"]) & set(data["sclo"]["flat"]["slots"])
        self.assertEqual(shared, {"ACCM", "TRIG", "MIXR", "FIRF", "FIR2", "PIDC", "SCLR"})

    def test_completion_inputs_and_paired_order_control(self):
        from optical_completion import REQUESTS, prompt
        from agent_offline_eval.retest import RETEST
        chapter = (ROOT.parent/"毕业论文初稿/第五章_实验设计与验证.md").read_text()
        data = json.loads((RETEST/"optical_completion.json").read_text())
        self.assertEqual(data["model"]["name"], "qwen3.8:27b")
        for app, task in data["tasks"].items():
            self.assertEqual(task["request"], REQUESTS[app])
            self.assertIn("> "+task["request"], chapter)
            texts, positional, matched = set(), 0, 0
            correct = ["UCMP1", "FIR2" if app == "pdh" else "UCMP2"]
            for trial in task["trials"]:
                order = trial["target_order"]
                texts.add(prompt(task, trial["source_order"], order))
                self.assertEqual(trial["prompt"], prompt(task, trial["source_order"], order))
                wanted = [correct[i] for i in order]
                positional += trial["source_order"] == wanted
                matched += trial["answer"] == wanted
                self.assertEqual(trial["matched"], trial["answer"] == wanted)
                count = 2 if trial["answer"] is not None else 0
                self.assertEqual(len(trial["routes_added"]), count)
                self.assertEqual(len({d for s, d in task["initial_routes"] + trial["routes_added"]}), 13+count)
            self.assertEqual((len(texts), positional, len(task["trials"])), (4, 6, 12))
            self.assertEqual(matched, sum(t["matched"] for t in task["trials"]))

    def test_pdh_from_empty_canvas_in_archived_model_trials(self):
        with gzip.open(ROOT/"experiments/agent_offline_v1/trials.jsonl.gz", "rt") as records:
            runs = {r["trial_id"]: r for r in map(json.loads, records) if r["task_id"] == "pdh_internal"}
        flat = json.loads((ROOT/"reports/optical_routes.json").read_text())["applications"]["pdh"]["flat"]
        goal = [edge for edge in flat["edges"] if edge[0] != "border_out" and edge[2] != "border_in"]
        self.assertEqual(runs["reference/pdh_internal"]["events"][-1]["state"]["edges"], goal)
        for seed in (41, 42, 43):
            events = runs[f"local_model/pdh_internal-{seed}"]["events"]
            self.assertEqual(events[0]["action"], ["create", "ACCM"])
            self.assertEqual(events[-1]["state"]["edges"], [])
            self.assertEqual(list(events[-1]["state"]["nodes"]), ["TRIG"] if seed == 42 else [])
            named = runs[f"local_model_named/pdh_internal-{seed}"]
            self.assertEqual(named["events"], [])
            self.assertEqual([o["finish"] for o in named["model_outputs"]], ["length", "length"])

    def test_frontend_fir_preview_from_signed_coefficients(self):
        report = json.loads((ROOT/"reports/frontend_fir_design.json").read_text())
        commit = json.loads((ROOT/"agent_offline_eval/tasks.json").read_text())["source_commit"]
        self.assertEqual(report["source_commit"], commit)
        points = report["response_points"]
        self.assertEqual(points, 768)
        metrics = {}
        for design in report["designs"]:
            n = design["taps"]
            fs = design["freq_sample"]
            self.assertEqual((fs, design["freq_pass"]), (250e6, 1e6))
            key = (n, design["freq_stop"], design["weight"])
            if n == 32:
                self.assertIn("0.724", design["rejection"])
                self.assertNotIn("coefficient_words", design)
                metrics[key] = None
                continue
            words = design["coefficient_words"]
            self.assertEqual(len(words), n)
            self.assertEqual(words, words[::-1])
            self.assertTrue(all(-2**23 <= code < 2**23 for code in words))
            self.assertAlmostEqual(design["group_delay_seconds"], (n-1)/(2*fs), places=14)
            # Remove the common linear phase and calculate the response directly.
            amps = [abs(sum(c * math.cos(math.pi*k*(i-(n-1)/2)/points)
                            for i, c in enumerate(words))) for k in range(points)]
            band = [a for k, a in enumerate(amps) if k*fs/(2*points) <= design["freq_pass"]]
            stop = [a for k, a in enumerate(amps) if k*fs/(2*points) >= design["freq_stop"]]
            ripple = 20*math.log10(max(band)/min(band))
            attenuation = 20*math.log10(max(band)/max(stop))
            self.assertAlmostEqual(ripple, design["passband_ripple_db"])
            self.assertAlmostEqual(attenuation, design["stopband_attenuation_db"])
            metrics[key] = (round(ripple, 2), round(attenuation, 1))
        self.assertEqual(metrics, {(64, 10e6, 1): (0.12, 42.7), (16, 10e6, 1): (0.07, 10.6),
                                   (32, 10e6, 1): None, (64, 9e6, 2): (0.25, 42.5)})

    def test_figures_have_sources_and_export_formats(self):
        catalog=json.loads((ROOT/"figures/catalog.json").read_text())
        extra = json.loads((ROOT/"figures/verification_catalog.json").read_text())
        self.assertEqual((len(catalog), len(extra)), (26, 12))
        self.assertEqual(len({e["id"] for e in catalog + extra}), 38)
        for entry in catalog + extra:
            for ext in ("png","svg","pdf"):
                self.assertGreater((ROOT/"figures"/(entry["id"]+"."+ext)).stat().st_size,1000)
            for case in entry["cases"]:
                self.assertTrue((ROOT/"reports"/(case+".json")).is_file())
            self.assertEqual(hashlib.sha256((ROOT/"figures"/(entry["id"]+".png")).read_bytes()).hexdigest(),entry["png_sha256"])

    def test_thesis_images_and_combined_manuscript(self):
        thesis=ROOT.parent/"毕业论文初稿"
        for filename in ("第二章_硬件架构与数字控制实现.md","第三章_上位机软件设计.md","第五章_实验设计与验证.md","全文.md"):
            text=(thesis/filename).read_text()
            for target in re.findall(r"!\[[^\]]*\]\(([^)]+)\)",text):
                self.assertTrue((thesis/target).is_file(),target)
        parts=["摘要.md","目录.md","主要符号对照表.md","第一章_绪论.md","第二章_硬件架构与数字控制实现.md","第三章_上位机软件设计.md","第四章_Agent辅助设计系统.md","第五章_实验设计与验证.md","第六章_总结与展望.md","参考文献.md",
               "附录A_PDH反射光场与同步解调.md","附录B_板级与光学性能测量方案.md","致谢.md"]
        expected="# 基于 FPGA 的智能微纳光学控制系统\n\n"+"\n\n".join((thesis/f).read_text().strip() for f in parts)+"\n"
        self.assertEqual((thesis/"全文.md").read_text(),expected)
        contents=(thesis/"目录.md").read_text()
        self.assertLess(contents.index("参考文献"),contents.index("附录 A"))
        self.assertLess(contents.index("附录 A"),contents.index("附录 B"))

    def test_table_previews_preserve_rows_and_three_rules(self):
        thesis = ROOT.parent / "毕业论文初稿"
        full = (thesis / "全文.md").read_text()
        synced, previews = preview_tables(full)
        self.assertEqual(synced, full)
        raw = plain_tables(full)
        self.assertNotIn('src="tables/', raw)
        specs = list(data_tables(raw))
        self.assertEqual(len(specs), 20)
        self.assertEqual([t.number for t in specs if t.number.startswith("4.")], ["4.1", "4.2", "4.3"])
        self.assertEqual(set(previews), {t.path for t in specs})
        ns = {"s": "http://www.w3.org/2000/svg"}
        for spec in specs:
            with self.subTest(table=spec.number):
                svg = ET.parse(thesis / spec.path)
                self.assertEqual(svg.findtext("s:title", namespaces=ns), spec.caption)
                rules = svg.findall(".//s:line", ns)
                self.assertEqual([float(l.get("stroke-width")) for l in rules], [1.5, 1, 1.5])
                self.assertTrue(all(l.get("y1") == l.get("y2") for l in rules))
                group = svg.find("s:g", ns)
                self.assertEqual(group.get("text-anchor"), "middle")
                rows = group.findall("s:g", ns)
                self.assertEqual(tuple(tuple(c.text for c in row) for row in rows), spec.rows)
                for row in rows:
                    self.assertEqual(row[0].get("text-anchor"), "start")
                    self.assertEqual(row[0].get("x"), rules[0].get("x1"))
                    self.assertTrue(all(c.get("text-anchor", "middle") == "middle" for c in row[1:]))

    def test_deferred_figure_must_be_linked_and_unchanged(self):
        catalog = json.loads((ROOT / "figures/catalog.json").read_text())
        entry = next(row for row in catalog if row["id"] == "lab_feedback")
        destinations = {DEFERRED.relative_to(ROOT.parent).as_posix()}
        for change, message in (
            ({"id": "loop_sine"}, "missing or duplicate deferred image"),
            ({"png_sha256": "0" * 64}, "deferred image hash mismatch"),
        ):
            with self.subTest(change=change):
                errors = []
                self.assertEqual(catalog_paths([{**entry, **change}], destinations, errors), set())
                self.assertEqual(len(errors), 1)
                self.assertIn(message, errors[0])

    def test_figure_captions_match_subpanels(self):
        text = (ROOT.parent / "毕业论文初稿" / "全文.md").read_text()
        archived = DEFERRED.read_text().partition("\n## 已从正文分离的关联论述")[0]
        caption_pattern = r"(?m)^!\[[^\n]*\]\(\.\./python_test/figures/(\w+)\.png\)\n\n(图 \d+\.\d+ [^\n]+)$"
        pairs = re.findall(caption_pattern, text)
        deferred_pairs = re.findall(caption_pattern, archived)
        catalog = {entry["id"]: entry for entry in json.loads((ROOT/"figures/catalog.json").read_text())}
        deferred = {name for name, entry in catalog.items() if "deferred_to" in entry}
        self.assertEqual(deferred, {"scalo_accuracy_convergence", "lab_feedback"})
        for name in deferred:
            self.assertEqual(catalog[name]["deferred_to"], DEFERRED.relative_to(ROOT.parent).as_posix())
        self.assertCountEqual([name for name, _ in pairs], catalog.keys() - deferred)
        self.assertCountEqual([name for name, _ in deferred_pairs], deferred)
        self.assertEqual(catalog["cordic_precision"]["cases"], ["cordic_sine", "cordic_atan2"])
        layouts = json.loads((ROOT/"reports/waveform_layout.json").read_text())["figures"]
        subpanels, archived_panels = {}, {}
        for name, caption in pairs + deferred_pairs:
            svg = (ROOT/"figures"/(name+".svg")).read_text()
            panels = re.findall(r"<!-- \(([a-z])\) ", svg)
            self.assertEqual(panels, list("abcdefghijklmnopqrstuvwxyz"[:len(panels)]), name)
            self.assertEqual(re.findall(r"\*\*（([a-z])）\*\* ", caption), panels, name)
            target = archived_panels if name in deferred else subpanels
            target[caption.split()[1]] = panels
            if name in layouts:
                layout = layouts[name]
                self.assertTrue(layout["legend_and_subcaption_below_plot"], name)
                self.assertEqual(len(layout["panels"]), len(panels), name)
        # The archived study cites Figure 5.1 in the main text but has its own Figure 5.10.
        for document, lookup in ((text, subpanels), (archived, {**subpanels, **archived_panels})):
            for number, refs in re.findall(r"图 (\d+\.\d+)((?:、?（[a-z]）)+)", document):
                for label in re.findall(r"（([a-z])）", refs):
                    self.assertIn(label, lookup[number], f"图 {number}（{label}）")
        for name in ("cordic_precision", "runtime_pi", "iir_fixed_point", "pdh_optical_loop"):
            self.assertEqual([(p["row"],p["column"]) for p in layouts[name]["panels"]],
                             [(1,1), (1,2), (2,1), (2,2)])
        boundaries = layouts["pdh_loop_boundaries"]["panels"]
        self.assertEqual([(p["row"], p["column"]) for p in boundaries], [(1, 1), (1, 2)])
        self.assertIn("相频响应", boundaries[0]["subcaption"])
        self.assertIn("失谐", boundaries[1]["subcaption"])

    def test_gallery_separates_manuscript_and_diagnostic_plots(self):
        gallery = ROOT / "figures"
        primary = {e["id"] for e in json.loads((gallery / "catalog.json").read_text())}
        extra = {e["id"] for e in json.loads((gallery / "verification_catalog.json").read_text())}
        index = (gallery / "README.md").read_text()
        self.assertCountEqual(re.findall(r"(?m)^!\[[^\]]*\]\((\w+)\.png\)$", index), primary)
        self.assertCountEqual(re.findall(r"\[PNG\]\((\w+)\.png\)", index), primary | extra)
        self.assertTrue({"pdh_restart_boundary", "scalo_cancel_boundary"} <= extra)
        self.assertTrue(primary.isdisjoint(extra))

    def test_manuscript_keeps_revision_metadata_in_reproduction_notes(self):
        text = (ROOT.parent / "毕业论文初稿" / "全文.md").read_text()
        # Figure paths are shared with the reproduction material. Hardware
        # configuration commits are part of the experiment's timing model.
        metadata = re.compile(
            r"DClocking|FPGA_Agent|分支提交|提交哈希|提交记录|源码快照|软件回归|"
            r"github\.com/[^/\s]+/[^/\s]+/(?:blob|tree|commit)/[0-9a-f]{7,40}|"
            r"(?<!!)\[[^\]]*\]\(\.\./python_test/|"
            r"(?:版本|提交|commit)\s*[\x60*]*[0-9a-f]{7,40}\b",
            re.I,
        )
        for number, line in enumerate(text.splitlines(), 1):
            self.assertNotRegex(line, metadata, f"全文.md:{number}")

    def test_chapter5_numerical_tables_match_recordings(self):
        chapter = (ROOT.parent/"毕业论文初稿/第五章_实验设计与验证.md").read_text()
        tables = dict(re.findall(r"^表 (5\.\d+) [^\n]+\n\n((?:\|[^\n]+\n)+)", chapter, re.M))

        def rows(number):
            return [[cell.strip() for cell in line.strip("|").split("|")]
                    for line in tables[number].splitlines()[2:]]

        def report(name):
            return json.loads((ROOT/"reports"/f"{name}.json").read_text())

        simulations = ("cordic_full_scale", "cordic_atan2", "fir16_impulse", "fir32_impulse",
                       "fir64_impulse", "iir_lowpass_impulse", "iir_lowpass_step", "iir_lowpass_multitone")
        errors = []
        for name in simulations:
            check, = report(name)["analytic_checks"].values()
            errors.append(f"{check['max_error_lsb']:.3f}")
        self.assertEqual([row[-1] for row in rows("5.2")], errors)

        cases = report("pdh_closed_loop")["cases"]
        conditions = {"标称闭环": "nominal", "开环": "open_loop", "解调反相": "wrong_phase",
                      "长延迟": "long_delay", "等效 RAM": "ram_bias",
                      "总输出限幅（1 ms 起）": "range_limit_after_capture"}
        expected = {}
        for label, name in conditions.items():
            mean = cases[name]["tail_mean_hz"] / 1000
            rms = cases[name]["tail_rms_hz"] / 1000
            expected[label] = [round(v, 3) for v in (mean, rms, math.sqrt(rms**2 - mean**2))]
        self.assertEqual({label: [float(v.replace("−", "-")) for v in values]
                          for label, *values in rows("5.7")}, expected)

        from agent_offline_eval.retest import audit_retest
        offline, short = audit_retest()
        trials = offline["by_task_local_model"]
        groups = {
            "搭建 PDH 内部通路": ("pdh_internal",),
            "其余搭建与修改": ("sine_10mhz", "insert_fir", "retune_target", "accept_phase"),
            "拒绝无效配置": ("reject_third_pid", "reject_boolean", "negative_frequency"),
            "澄清调频对象": ("clarify_target",),
            "离线查询设备值": ("live_read_offline",),
            "识别板卡端口限制": ("unsupported_border",),
            "清空请求被拒": ("declined_clear",),
        }
        counts = {}
        for label, tasks in groups.items():
            counts[label] = []
            for model in ("local_model", "local_model_named"):
                records = [trials[model][task] for task in tasks]
                total = sum(r["attempted"] for r in records)
                for measure in ("canvas_correct", "passed"):
                    counts[label].append(f"{sum(r[measure] for r in records)}/{total}")
        self.assertEqual({label: values for label, *values in rows("5.8")}, counts)
        for cells, records in zip(rows("5.9")[2:], (short["trials"], *(
                [r for r in offline["trials"] if r["trial_id"].startswith(group+"/")]
                for group in ("local_model", "local_model_named"))), strict=True):
            self.assertEqual(cells[1].split("（")[0], f"{sum(r['passed'] for r in records)}/{len(records)}")
            self.assertEqual(int(cells[2]), sum(r["canvas_correct"] for r in records))
            self.assertEqual(cells[4], f"{median(r['elapsed_s'] for r in records):.2f} s")

    def test_core_questions_link_methods_validation_and_conclusion(self):
        report=audit_manuscript()
        self.assertTrue(report["passed"],report["errors"])
        self.assertEqual(report["keyword_counts"], {"关键词": 5, "KEY WORDS": 5})
        self.assertEqual(report["figure_count"],26)
        self.assertEqual(report["numbered_tables"],20)
        design = next((ROOT.parent/"毕业论文初稿").glob("第四章_*.md")).read_text()
        methods = design.partition("### 4.2.1 ")[2].partition("### 4.2.3 ")[0]
        self.assertIn("### 4.2.2 ", methods)
        self.assertNotRegex(methods, r"(?m)^\s*\|")
        chapter = (ROOT.parent/"毕业论文初稿/第五章_实验设计与验证.md").read_text()
        plan = chapter.partition("## 5.1 ")[2].partition("## 5.2 ")[0]
        self.assertNotRegex(plan, r"(?m)^\s*\|")
        self.assertIn("\n表 5.1 两类光学通路在不同搭建方式下的离线配置结果\n", chapter)
        archived = DEFERRED.read_text()
        title = "## 5.5 双光梳本振校准与单自由度锁定"
        dual_comb = archived[archived.index(title):archived.index("\n## 已从正文分离的关联论述")]
        self.assertNotIn(title, chapter)
        for fragment in ("正交解调频偏估计与校准残差验证", "双光梳泵浦梳齿拍频的锁定",
                         "图 5.10 SCALO", "图 5.11 两项光学实验中的信号处理和反馈"):
            self.assertIn(fragment, dual_comb)
            self.assertNotIn(fragment, chapter)
        self.assertIn("图 5.10 正弦波发生器的相位校验与双实例仿真", chapter)
        self.assertIn("SCALO 校准命令撤销", chapter)
        self.assertIn("> 校准双光梳本振。", chapter)
        calibration, heading, locking = dual_comb.partition("### 5.5.2 ")
        self.assertTrue(heading and locking)
        self.assertIn("图 5.10", calibration)
        self.assertNotRegex(dual_comb, r"(?m)^\s*\|")
        tooling, _, _ = agent_trial_sections(chapter)
        self.assertIn("只读 MCP 服务", tooling)
        self.assertNotRegex(tooling, r"(?m)^\s*\|")
        self.assertEqual(report["chapter5_evidence_chains"],14)
        intro = [Path(f["path"]).stem for f in report["figures"] if f["number"].startswith("1.")]
        self.assertEqual(intro, ["system_architecture", "research_roadmap"])
        hardware = [Path(f["path"]).stem for f in report["figures"] if f["number"].startswith("2.")]
        self.assertEqual(hardware[:4], ["module_reuse", "module_interface", "generator_chain", "cordic_precision"])
        frontend = [Path(f["path"]).stem for f in report["figures"] if f["number"].startswith("3.")]
        self.assertEqual(frontend, ["frontend_demod", "frontend_composite", "frontend_pid", "frontend_fir"])
        agent = [Path(f["path"]).stem for f in report["figures"] if f["number"].startswith("4.")]
        self.assertEqual(agent, ["agent_reuse", "agent_gateway"])
        self.assertEqual(report["appendices"],2)
        self.assertEqual(report["numbered_equations"],68)
        evidence = report["research_traceability"]
        deferred = {k: v for k, v in evidence.items() if v.get("status") == "deferred"}
        self.assertEqual(set(deferred), {"A2", "L2"})
        active = {k: v for k, v in evidence.items() if k not in deferred}
        self.assertEqual(len(active), 12)
        self.assertEqual({record["conclusion"] for record in active.values()}, {"6.1"})
        for mark, old_section in (("A2", "5.5.1"), ("L2", "5.5.2")):
            row = deferred[mark]
            self.assertEqual(row["archived_verification_sections"], [old_section])
            self.assertEqual(row["deferred_to"], DEFERRED.relative_to(ROOT.parent).as_posix())
            self.assertEqual(row["validation"], [])
            self.assertIsNone(row["conclusion"])
        self.assertEqual(evidence["L1"]["validation"], ["5.4.3"])
        self.assertEqual(evidence["S3"]["validation"], ["4.3", "5.5.2"])
        self.assertEqual(evidence["A4"]["validation"], ["5.6"])
        self.assertTrue(all(row["design"] for row in evidence.values()))
        self.assertTrue(all(row["validation"] for row in active.values()))
        self.assertEqual([f["number"] for f in report["figures"] if f["path"].startswith("实验图/")],
                         ["5.8", "5.9"])

    def test_table_without_caption_is_reported_even_at_chapter_end(self):
        body = ["| 名称 | 值 |", "| :--- | ---: |", "| 输入 | 1 |"]
        lines = ["表 2.1 取值示例", "", *body, "", "另一组取值如下。", "", *body]
        tables, errors = manuscript_tables(lines, "chapter.md")
        self.assertEqual([table["number"] for table in tables], ["2.1"])
        self.assertEqual(errors, ["chapter.md:9: table needs numbered caption"])
        self.assertTrue(manuscript_tables(["表 2-1 旧格式", *body], "chapter.md")[1])

    def test_abstract_keywords_and_first_contents_entry(self):
        abstract = "**关键词**　甲，乙，丙\n**KEY WORDS** A, B, C"
        contents = "# 目录\n\n## 第一章 绪论"
        self.assertFalse(front_matter(abstract, contents)[1])
        self.assertTrue(front_matter(abstract + ", D", contents)[1])
        self.assertTrue(front_matter(abstract.replace("丙","丙，丁，戊，己") + ", D, E, F", contents)[1])
        self.assertTrue(front_matter(abstract, contents.replace("## 第一章", "摘要 / Abstract\n## 第一章"))[1])

    def test_display_math_requires_one_sequential_number_per_block(self):
        label = r"\qquad\text{(3.1)}"
        text = "\n".join(["$x$", "$$", r"\begin{aligned}x&=1\\y&=2\end{aligned}", label, "$$"])
        self.assertEqual(manuscript_equations(text, "chapter.md", 3), (["3.1"], []))
        for bad in ("", r"\tag{3.1}", r"\qquad\text{(3-1)}", r"\qquad\text{(4.1)}",
                    r"\qquad\text{(3.2)}", label + "\n" + label, "\\tag{3.1}\n" + label):
            self.assertTrue(manuscript_equations(text.replace(label, bad), "chapter.md", 3)[1])

    def test_appendix_numbering_is_separate_from_chapter_numbering(self):
        body = "$$\nx=1\n" + r"\qquad\text{(A-1)}" + "\n$$"
        self.assertEqual(manuscript_equations(body, "appendix.md", "A"), (["A-1"], []))
        for wrong in ("A.1", "1.1", "B-1", "A-2"):
            self.assertTrue(manuscript_equations(body.replace("A-1", wrong), "appendix.md", "A")[1])
        self.assertTrue(manuscript_equations(body, "chapter.md", 1)[1])
        lines = ["表 B.1 测量指标", "", "| 名称 | 数值 |", "| --- | --- |", "| 指标 | 1 |"]
        tables, errors = manuscript_tables(lines, "appendix.md")
        self.assertEqual([t["number"] for t in tables], ["B.1"])
        self.assertFalse(errors)

    def test_github_payload_match_does_not_make_a_labeled_row_safe(self):
        for label, valid in ((r"\qquad\text{(1.2)}", True), (r"\tag{1.2}", False)):
            source = "\n".join(["$$", r"\phi(\omega)=\frac{2L\omega}{c}", label, "$$"])
            preview = f"<math-renderer>{source}</math-renderer>"
            wanted, actual, errors = compare_github_math(source, preview)
            self.assertEqual((wanted, actual), (1, 1))
            self.assertEqual(not errors, valid)

    def test_new_diagrams_are_layout_checked_and_traceable(self):
        for name in ("system_architecture", "research_roadmap", "lab_feedback", "optical_workflow_reuse",
                     "module_reuse", "module_interface", "frontend_composite", "agent_reuse"):
            with self.subTest(diagram=name):
                report=json.loads((ROOT/"reports"/(name+"_layout.json")).read_text())
                self.assertTrue(report["passed"])
                self.assertTrue(all(report["checks"].values()))
                if name == "system_architecture":
                    sources = json.loads((ROOT/"reports/system_architecture.json").read_text())["sources"]
                else:
                    sources = report["evidence"] + ([report["source"]] if "source" in report else [])
                self.assertTrue(sources)
                for source in sources:
                    self.assertTrue((ROOT/source).is_file(), source)


if __name__=="__main__": unittest.main()
