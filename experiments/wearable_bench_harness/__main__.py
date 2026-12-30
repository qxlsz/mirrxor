"""CLI entry point for the MirrXor Wearable Bench Harness.

Run from repository root:
  python3 -m experiments.wearable_bench_harness evaluate <session_dir>
  python3 -m experiments.wearable_bench_harness generate-fixtures <out_dir>
  python3 -m experiments.wearable_bench_harness run-suite [--determinism-check]
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
import tempfile
from typing import List, Optional

from .ble_validator import get_harness_tmpdir
from .orchestrator import evaluate_session
from .report import (
    canonical_sha256,
    render_session_markdown,
    render_suite_markdown,
    to_canonical_json,
)
from .synthetic_sessions import (
    SCENARIO_IDS,
    generate_all_scenarios,
    run_synthetic_suite,
)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m experiments.wearable_bench_harness",
        description="End-to-end MirrXor Watch Shortcut + BLE 0x180D + Lag-v3 + unified bench replay harness",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ev = sub.add_parser("evaluate", help="Evaluate one multi-source session bundle directory")
    ev.add_argument("session_dir", type=Path, help="Path to session bundle containing session_manifest.json")
    ev.add_argument("--format", choices=("markdown", "json"), default="markdown")
    ev.add_argument("--out-json", type=Path, default=None, help="Optional path to write canonical JSON report")
    ev.add_argument("--out-md", type=Path, default=None, help="Optional path to write Markdown report")
    ev.add_argument("--allow-fail-closed", action="store_true", help="Exit 0 even if verdict is FAIL-CLOSED")

    gen = sub.add_parser("generate-fixtures", help="Generate all 8 locked synthetic E2E session bundles")
    gen.add_argument("out_dir", type=Path, help="Output directory for synthetic session bundles")
    gen.add_argument("--scenarios", default="all", help="Comma-separated scenario IDs or 'all'")

    suite = sub.add_parser("run-suite", help="Run all 8 locked synthetic E2E scenarios end-to-end")
    suite.add_argument("--out-dir", type=Path, default=None, help="Optional directory for generated bundles & reports")
    suite.add_argument("--out-json", type=Path, default=None, help="Optional path to write canonical suite JSON report")
    suite.add_argument("--out-md", type=Path, default=None, help="Optional path to write suite Markdown report")
    suite.add_argument("--scenarios", default="all", help="Comma-separated scenario IDs or 'all'")
    suite.add_argument("--determinism-check", action="store_true",
                       help="Run the full suite twice sequentially and assert byte-identical JSON")

    args = parser.parse_args(argv)

    if args.command == "evaluate":
        report = evaluate_session(args.session_dir)
        json_text = to_canonical_json(report)
        md_text = render_session_markdown(report)
        if args.out_json:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(json_text, encoding="utf-8")
        if args.out_md:
            args.out_md.parent.mkdir(parents=True, exist_ok=True)
            args.out_md.write_text(md_text, encoding="utf-8")
        if not args.out_json and not args.out_md:
            sys.stdout.write(json_text if args.format == "json" else md_text)
        else:
            sys.stdout.write(
                f"Session {report['session_id']}: {report['verdict']} "
                f"(sha256={canonical_sha256(report)[:16]})\n"
            )
        if report["verdict"] != "GO" and not args.allow_fail_closed:
            return 2
        return 0

    selected = (
        list(SCENARIO_IDS)
        if args.scenarios == "all"
        else [s.strip() for s in args.scenarios.split(",") if s.strip()]
    )

    if args.command == "generate-fixtures":
        created = generate_all_scenarios(args.out_dir, scenario_ids=selected)
        for sid, path in created.items():
            sys.stdout.write(f"{sid}: {path}\n")
        return 0

    # run-suite
    ephemeral_dir: Optional[Path] = None
    if args.out_dir is None:
        ephemeral_dir = Path(tempfile.mkdtemp(prefix="suite_run_", dir=str(get_harness_tmpdir())))
        work_root = ephemeral_dir
    else:
        work_root = args.out_dir
        work_root.mkdir(parents=True, exist_ok=True)

    try:
        run1 = run_synthetic_suite(work_root / "run1", scenario_ids=selected)
        json1 = to_canonical_json(run1)
        det_ok = True
        sha1 = run1["report_sha256"]
        sha2 = None

        if args.determinism_check:
            run2 = run_synthetic_suite(work_root / "run2", scenario_ids=selected)
            json2 = to_canonical_json(run2)
            sha2 = run2["report_sha256"]
            det_ok = (json1 == json2) and (sha1 == sha2)

        md_text = render_suite_markdown(run1)
        if args.out_json:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(json1, encoding="utf-8")
        if args.out_md:
            args.out_md.parent.mkdir(parents=True, exist_ok=True)
            args.out_md.write_text(md_text, encoding="utf-8")

        sys.stdout.write(
            f"Suite result: {run1['passed_count']}/{run1['scenario_count']} PASS "
            f"(sha256={sha1})\n"
        )
        if args.determinism_check:
            sys.stdout.write(
                f"Determinism check (2 sequential runs): {'BYTE-IDENTICAL PASS' if det_ok else 'MISMATCH FAIL'} "
                f"(run1={sha1}, run2={sha2})\n"
            )
        for entry in run1["scenarios"]:
            mark = "PASS" if entry["passed"] else "FAIL"
            sys.stdout.write(
                f"  [{mark}] {entry['scenario_id']}: "
                f"expected={entry['expected_verdict']} observed={entry['observed_verdict']} "
                f"— {entry['summary_note']}\n"
            )
        if not run1["all_passed"] or not det_ok:
            return 2
        return 0
    finally:
        if ephemeral_dir is not None:
            shutil.rmtree(ephemeral_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
