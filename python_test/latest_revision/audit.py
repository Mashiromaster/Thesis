#!/usr/bin/env python3
"""Recheck archived latest-version evidence without a GUI, model or device."""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(__file__).resolve().parent
COMMIT = "f2116d4d99a91e940784ed300508ca394c7a79ab"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit():
    manifest = json.loads((BASE/"source_manifest.json").read_text())
    rtl = json.loads((BASE/"results/rtl_replay.json").read_text())
    software = json.loads((BASE/"results/software_suite.json").read_text())
    mcp = json.loads((BASE/"results/mcp_stdio.json").read_text())
    checks = {"versions_match": all(x["source_commit"] == COMMIT for x in (manifest, rtl, software, mcp))}
    checks["public_source_hashes_match"] = all(
        digest(BASE/"sources"/item["path"]) == item["sha256"] for item in manifest["files"])
    checks["verification_files_match"] = all(
        digest(ROOT/item["path"]) == item["sha256"] for item in manifest["verification_files"])
    checks["rtl_source_hashes_match"] = all(
        digest(BASE/"sources"/item["path"]) == item["sha256"] for item in rtl["source_files"])
    checks["software_log_matches"] = digest(BASE/"results/software_suite.log") == software["log_sha256"]
    checks["software_counts_balance"] = software["total"] == sum(software[k] for k in ("passed","skipped","failures","errors"))
    checks["known_upstream_failure_preserved"] = software["failures"] == 1 and software["errors"] == 0
    checks["all_82_new_rtl_cases_pass"] = rtl["passed"] and rtl["baseline"]["passed"] == rtl["baseline"]["cases"] == 82
    checks["versioned_reference_adapters_declared"] = rtl["reference_adapters"] == ["PipelinedParameterRAM", "PipelinedRouter"]
    compared = 0
    for item in rtl["baseline"]["results"]:
        name = item["name"]
        path = BASE/"results/data"/(name+".csv")
        report = json.loads((BASE/"results/reports"/(name+".json")).read_text())
        checks[name+"_hash"] = digest(path) == report["data_sha256"]
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        # The original per-case report supplies its comparison start and the
        # generator already scores every output/internal probe. Here check all
        # stored comparable model/RTL pairs in the valid window independently.
        valid = report.get("compare_from_cycle", 160)
        keys = [k for k in rows[0] if k.startswith("model_") and "rtl_"+k[6:] in rows[0]]
        for row in rows[valid:]:
            for key in keys:
                if row["rtl_"+key[6:]] != row[key]:
                    checks[name+"_pairs"] = False
                compared += 1
        checks.setdefault(name+"_pairs", True)
    for name, checksum in rtl["propagation"]["data_sha256"].items():
        checks[name+"_data_hash"] = digest(BASE/"results/data"/(name+".csv")) == checksum
    checks["runtime_aba_and_controls_pass"] = rtl["supplementary_aba"]["passed"] and rtl["propagation"]["passed"]
    checks["mcp_read_only_inventory"] = len(mcp["tools"]) == 5 and all(t["read_only"] for t in mcp["tools"])
    checks["mcp_8_expected_outcomes"] = len(mcp["calls"]) == 8 and all(c["matched_expectation"] for c in mcp["calls"])
    refusal = next(c for c in mcp["calls"] if c["tool"] == "validate_connection" and not c["expected_accept"])
    checks["connection_processing_not_acceptance"] = refusal["response"]["ok"] is True and refusal["response"]["compatible"] is False
    return {"source_commit": COMMIT, "archive_integrity_passed": all(checks.values()),
        "checks": checks, "checks_count": len(checks), "stored_pairs_rechecked": compared,
        "rtl": {"cases": 82, "port_samples": rtl["baseline"]["compared_port_samples"],
                "internal_samples": rtl["baseline"]["compared_internal_samples"],
                "unchanged_csv": sum(c["byte_identical_to_retained_csv"] for c in rtl["csv_comparisons"]),
                "events": rtl["propagation"]["events"]},
        "software": {k: software[k] for k in ("total", "passed", "skipped", "failures", "errors")},
        "mcp": {"tools": 5, "requests": 8, "matched_expectations": 8},
        "scope": "Archive integrity and versioned RTL consistency pass; upstream software suite still has the explicitly preserved one failure. No live LLM task success rate or board/optical result is inferred."}


if __name__ == "__main__":
    result = audit()
    (ROOT/"reports/latest_revision.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("checks","rtl")},ensure_ascii=False,indent=2))
    raise SystemExit(0 if result["archive_integrity_passed"] else 1)
