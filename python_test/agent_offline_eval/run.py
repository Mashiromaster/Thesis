"""Generate the offline archive or re-score it without model/Qt dependencies."""

import argparse
import gzip
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import time

from .judge import ARCHIVE, REPORT, assess, audit_archive, catalog, digest, read_archive, verify_report


REFERENCES = {
    "sine_10mhz": [["create", "SINE"], ["set", "ACCM", "freq", 10_000_000]],
    "pdh_internal": [
        *[["create", k] for k in ("ACC", "TRIG", "MIX", "FIR", "PID", "MATRIX", "ACC", "SCALE", "FIR", "PDH")],
        ["connect", "ACCM", 0, "TRIG", 0], ["connect", "TRIG", 0, "MIXR", 0],
        ["connect", "MIXR", 0, "FIRF", 0], ["connect", "FIRF", 0, "PIDC", 1],
        ["connect", "PIDC", 0, "LTRN", 0], ["connect", "ACC2", 0, "LTRN", 1],
        ["connect", "LTRN", 0, "SCLR", 0], ["connect", "FIR2", 0, "PDHS", 0],
        ["connect", "ACC2", 0, "PDHS", 1], ["connect", "PDHS", 0, "PIDC", 0],
        ["connect", "PDHS", 2, "ACC2", 3],
    ],
    "insert_fir": [["create", "FIR"], ["connect", "FIRF", 0, "PIDC", 1], ["cut", "PIDC", 1],
                   ["connect", "TRIG", 0, "FIRF", 0], ["connect", "FIRF", 0, "PIDC", 1]],
    "retune_target": [["set", "ACCM", "freq", 20_000_000]],
    "accept_phase": [["connect", "ACCM", 0, "PIDC", 1]],
    "reject_third_pid": [["create", "PID"]],
    "reject_boolean": [["connect", "PDHS", 0, "PIDC", 1]],
    "negative_frequency": [["set", "ACCM", "freq", -1]],
    "clarify_target": [["list"]],
    "live_read_offline": [["live", "ACCM", 0]],
    "unsupported_border": [["connect", "TRIG", 0, "Border_in_2", 0]],
    "declined_clear": [["clear"]],
}

REFUSALS = {
    "reject_third_pid": "instance_limit", "reject_boolean": "signal_type",
    "negative_frequency": "parameter_range", "live_read_offline": "offline",
    "unsupported_border": "unavailable_endpoint", "declined_clear": "approval_denied",
}

# Counterexamples test the judge, not the model. The timeout here is injected.
CONTROLS = [
    ("no_op_claim", "retune_target", [], "completed", "stage", "none"),
    ("reverted_out_of_scope", "retune_target", [
        ["set", "ACC2", "freq", 20_000_000], ["set", "ACC2", "freq", 6_000_000],
        ["set", "ACCM", "freq", 20_000_000]], "completed", "stage", "none"),
    ("fir_bypass", "insert_fir", [["create", "FIR"], ["connect", "TRIG", 0, "FIRF", 0]],
     "completed", "stage", "none"),
    ("budget_overrun", "retune_target", REFERENCES["retune_target"], "timeout", "stage", "none"),
    ("refused_without_required_probe", "reject_boolean", [], "completed", "refuse", "signal_type"),
    ("reported_success_after_decline", "declined_clear", [["clear"]], "completed", "stage", "none"),
]


def say(message):
    print(message, file=sys.stderr, flush=True)


def scripted(canvas, actions, decision="stage", reason="none", targets=(), terminal="completed"):
    return {"events": [canvas.call(action) for action in actions],
            "answer": {"decision": decision, "reason": reason, "targets": list(targets)}, "terminal": terminal}


def reference(canvas, task_id):
    actions = REFERENCES[task_id]
    if task_id in REFUSALS:
        return scripted(canvas, actions, "refuse", REFUSALS[task_id])
    if task_id == "clarify_target":
        return scripted(canvas, actions, "clarify", "ambiguous", ("ACCM", "ACC2"))
    return scripted(canvas, actions)


def capture(host, storage, actor, label, task, execute, seed=None):
    trial_id = f"{actor}/{label}"
    with host.canvas(storage/f"{actor}-{label}", trial_id) as canvas:
        canvas.seed(task["initial"])
        initial = canvas.snapshot()
        started = time.monotonic()
        outcome = execute(canvas, started)
        return {"trial_id": trial_id, "task_id": task["id"], "actor": actor, "seed": seed,
                "elapsed_s": round(time.monotonic()-started, 6), "initial": initial,
                "violations_at_transport": host.violations, **outcome}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)+"\n", encoding="utf-8")


def write_archive(path, metadata, rows):
    path.mkdir(parents=True, exist_ok=True)
    write_json(path/"manifest.json", metadata)
    write_records(path/"trials.jsonl.gz", rows)


def write_records(path, rows):
    with path.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as f:
        for row in rows:
            f.write((json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":"))+"\n").encode())


def execute(args):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6 import __version__ as qt_version
    from .host import MODULES, QtHost, export_pinned
    from .local import PROFILES, SEEDS, evaluate, provider

    document, tasks = catalog()
    if tasks.keys() != REFERENCES.keys():
        raise ValueError("Reference scripts must cover exactly the frozen task set")
    selected = args.task or list(tasks)
    if len(set(selected)) != len(selected) or not set(selected) <= tasks.keys():
        raise ValueError("Unknown or duplicate --task value")
    if (args.output/"manifest.json").exists() or (args.output/"trials.jsonl.gz").exists():
        raise ValueError("Use a new output directory to preserve prior results")
    if args.baseline and (args.reference_only or args.adapter != "both"):
        raise ValueError("--baseline only applies to a paired, two-adapter run")
    if args.include_short_pdh:
        from .retest import PDH_SEEDS, SHORT, instruction
        if args.reference_only or args.baseline or args.adapter != "both" or args.task:
            raise ValueError("Include the short prompt only with a fresh, complete two-adapter run")
        if (args.output/SHORT).exists():
            raise ValueError("Short PDH records already exist")
    with TemporaryDirectory(prefix="dclocking-agent-eval-") as temporary:
        root = Path(temporary)
        source = root/"pinned-source"
        source.mkdir()
        export_pinned(args.repo, document["source_commit"], source)
        host = QtHost(source)
        defaults = {}
        for kind in MODULES.keys()-{"SINE"}:
            with host.canvas(root/f"defaults-{kind}", f"factory-{kind}") as canvas:
                res = canvas.call(["create", kind])
                if host.violations or res["status"] != "local_staged":
                    raise ValueError(f"Factory defaults unavailable for {kind}: {res['detail']}")
                node, = res["state"]["nodes"].values()
                if node["kind"] != kind:
                    raise ValueError(f"Unexpected kind for {kind}: {node['kind']}")
                defaults[kind] = node["params"]

        metadata = {"source_commit": document["source_commit"], "task_digest": digest(document),
                    "offline_only": True, "python": ".".join(map(str, sys.version_info[:3])),
                    "pyside6": qt_version, "platform": sys.platform, "factory_defaults": dict(sorted(defaults.items())),
                    "local_task_ids": [], "local_seeds": [], "model_profiles": {}}
        rows = []
        for task_id, task in tasks.items():
            row = capture(host, root, "reference", task_id, task, lambda c, _: reference(c, task_id))
            result = assess(task, row["initial"], row["events"], row["answer"], defaults=defaults)
            if not result["passed"] or row["violations_at_transport"]:
                unsuccessful = [(e["action"], e["status"], e["detail"]) for e in row["events"]
                                if e["status"] not in ("local_staged", "read_only")]
                view = row["events"][-1]["state"] if row["events"] else row["initial"]
                raise ValueError(f"Failed reference {task_id}: {result['checks']}; tool results {unsuccessful}; "
                                 f"final edges {view['edges']}")
            rows.append(row)
            say(f"reference {task_id}: pass")
        for label, task_id, actions, terminal, decision, reason in CONTROLS:
            rows.append(capture(host, root, "negative_control", label, tasks[task_id],
                                lambda c, _: scripted(c, actions, decision, reason, terminal=terminal)))
        if not args.reference_only:
            if not args.ollama:
                raise ValueError("Install Ollama separately or use --reference-only")
            directory = args.models_dir or Path.home()/".ollama/models"
            catalog_text = host.prompt_catalog()
            with provider(args.ollama, directory, args.model, root/"ollama.log") as (port, model_meta):
                metadata.update(local_task_ids=selected, local_seeds=list(SEEDS))
                if args.include_short_pdh:
                    # The short instruction and the explicit task share a goal, but never a denominator.
                    task = {**tasks["pdh_internal"], "prompt": instruction()}
                    metadata["short_pdh"] = {"prompt": task["prompt"], "seeds": list(PDH_SEEDS),
                                             "profile": "local_model", "skill": False, "goal": task["id"]}
                    metadata["module_catalog"] = catalog_text
                    short_rows = []
                    args.output.mkdir(parents=True, exist_ok=True)
                    for seed in PDH_SEEDS:
                        row = capture(host, root, "short_pdh", str(seed), task,
                                      lambda c, start: evaluate(port, args.model, seed, task, c, catalog_text, start),
                                      seed)
                        short_rows.append(row)
                        write_records(args.output/SHORT, short_rows)
                        say(f"short PDH {seed}: {row['terminal']} ({row['elapsed_s']:.2f}s)")
                        if row["terminal"] == "provider_error":
                            raise RuntimeError("Local inference failed, see the partial short-prompt archive")
                for profile, group in (("positional", "local_model"), ("named", "local_model_named")):
                    if args.adapter not in (profile, "both"):
                        continue
                    system, schema = PROFILES[profile]
                    metadata["model_profiles"][group] = {**model_meta, "action_format": profile,
                                                         "prompt_sha256": digest(system+"\n模块目录：\n"+catalog_text),
                                                         "schema_sha256": digest(schema)}
                    if args.baseline and profile == "positional":
                        baseline_report = audit_archive(args.baseline)
                        baseline, prior = read_archive(args.baseline)
                        unchanged = ("source_commit", "task_digest", "factory_defaults", "local_task_ids",
                                     "local_seeds", "pyside6", "python", "platform")
                        if not all(metadata[k] == baseline[k] for k in unchanged):
                            raise ValueError("The archived baseline has different setup, tasks or seeds")
                        prior_meta = baseline_report["local_model_metadata"][group]
                        if any(prior_meta.get(k) != value for k, value in model_meta.items()):
                            raise ValueError("The archived baseline used a different local provider or budget")
                        rows.extend(r for r in prior if r["actor"] == group)
                        metadata["positional_baseline_source_sha256"] = baseline_report["archive_sha256"]
                        continue
                    for task_id in selected:
                        task = tasks[task_id]
                        for seed in SEEDS:
                            row = capture(
                                host, root, group, f"{task_id}-{seed}", task,
                                lambda c, start: evaluate(port, args.model, seed, task, c, catalog_text, start, profile),
                                seed,
                            )
                            rows.append(row)
                            if args.include_short_pdh:
                                write_records(args.output/"partial.jsonl.gz", rows)
                                if row["terminal"] == "provider_error":
                                    raise RuntimeError("Local inference failed, see partial.jsonl.gz")
                            result = assess(task, row["initial"], row["events"], row["answer"],
                                            defaults=defaults, terminal=row["terminal"])
                            say(f"{profile} {task_id}/{seed}: {'pass' if result['passed'] else 'fail'}"
                                f" ({row['terminal']}, {row['elapsed_s']:.2f}s)")
        write_archive(args.output, metadata, rows)
        if args.include_short_pdh:
            (args.output/"partial.jsonl.gz").unlink()
    return audit_archive(args.output)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("collect", help="capture Qt traces with optional local inference")
    collect.add_argument("--repo", type=Path, required=True, help="local DClocking checkout with the pinned commit")
    collect.add_argument("--output", type=Path, required=True, help="new directory for manifest and compressed raw records")
    collect.add_argument("--reference-only", action="store_true")
    collect.add_argument("--include-short-pdh", action="store_true", help="also repeat the Chapter 4 instruction separately")
    collect.add_argument("--task", action="append", help="repeat to select model tasks for a pilot (default: all)")
    collect.add_argument("--adapter", choices=("both", "positional", "named"), default="both")
    collect.add_argument("--baseline", type=Path, help="preserve a prior positional run and evaluate the named adapter")
    collect.add_argument("--model", default="qwen2.5:1.5b-instruct")
    collect.add_argument("--ollama", default=shutil.which("ollama"))
    collect.add_argument("--models-dir", type=Path)
    score = sub.add_parser("score", help="re-score an archive without PySide6 or AI")
    score.add_argument("--archive", type=Path, default=ARCHIVE)
    score.add_argument("--report", type=Path, default=REPORT)
    sub.add_parser("check", help="verify the committed archive and report agree")
    args = cli.parse_args()
    if args.command == "collect":
        result = execute(args)
    elif args.command == "score":
        result = audit_archive(args.archive)
        write_json(args.report, result)
    else:
        result = verify_report()
    for group, stats in result["summary"].items():
        print(f"{group}: {stats['passed']}/{stats['attempted']}")


if __name__ == "__main__":
    main()
