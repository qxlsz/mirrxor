"""Read-only subprocess runner for MirrXor unified bench/ CLI (origin/main 462a672).

Invokes:
  - python3 -B -m bench compression-check --strict --format json <spec.json>
  - python3 -B -m bench validate <windows.jsonl>
  - python3 -B -m bench change-gates <windows.jsonl> --format json ...
  - python3 -B -m bench fairness-gates <windows.jsonl> --format json ...

Never modifies bench/ or writes bytecode outside $TMPDIR.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Mapping, Optional

from .ble_validator import get_harness_tmpdir

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent


def _bench_env() -> Dict[str, str]:
    tmp = get_harness_tmpdir()
    env = dict(os.environ)
    env["TMPDIR"] = str(tmp)
    env["PYTHONPYCACHEPREFIX"] = str(tmp / "pyc")
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["VECLIB_MAXIMUM_THREADS"] = "1"
    return env


def _run_bench_cmd(args: List[str], timeout_s: int = 45) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", "-m", "bench", *args],
        cwd=str(REPO_ROOT),
        env=_bench_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout_s,
        check=False,
    )


def run_compression_check(capture_spec: Mapping[str, Any]) -> Dict[str, Any]:
    """Run read-only `python3 -m bench compression-check --strict` on capture_spec."""
    tmp_base = get_harness_tmpdir()
    work_dir = Path(tempfile.mkdtemp(prefix="bench_comp_", dir=str(tmp_base)))
    try:
        spec_path = work_dir / "capture_spec.json"
        spec_path.write_text(
            json.dumps(capture_spec, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        proc = _run_bench_cmd(
            ["compression-check", "--strict", "--format", "json", str(spec_path)]
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    report: Optional[Dict[str, Any]] = None
    if proc.stdout.strip():
        try:
            report = json.loads(proc.stdout)
        except ValueError:
            report = None

    if report is None:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return {
            "ok": False,
            "exit_code": proc.returncode,
            "verdict": "reject",
            "bppf": None,
            "codec": None,
            "rejections": ["compression_check_cli_error"],
            "warnings": [],
            "report": None,
            "diagnostics": [f"bench compression-check failed: {err}"],
        }

    verdict = str(report.get("verdict", "reject"))
    rejections = list(report.get("rejections", []))
    warnings = list(report.get("warnings", []))
    bppf = report.get("bppf")
    codec = report.get("codec")
    ok = proc.returncode == 0 and verdict != "reject"

    diagnostics: List[str] = []
    bppf_str = f"{bppf:.5f} bppf" if isinstance(bppf, (int, float)) else "n/a bppf"
    if ok:
        if warnings:
            diagnostics.append(
                f"Capture preflight passed with warnings ({codec}, {bppf_str}): {', '.join(warnings)}."
            )
        else:
            diagnostics.append(
                f"Capture preflight passed ({codec}, {bppf_str}, verdict={verdict})."
            )
    else:
        reasons = ", ".join(rejections) if rejections else "rejected by compression guard"
        diagnostics.append(
            f"Capture preflight FAIL-CLOSED ({codec}, {bppf_str}, exit={proc.returncode}): {reasons}."
        )

    return {
        "ok": ok,
        "exit_code": proc.returncode,
        "verdict": verdict,
        "bppf": round(float(bppf), 6) if isinstance(bppf, (int, float)) else None,
        "codec": codec,
        "rejections": rejections,
        "warnings": warnings,
        "report": report,
        "diagnostics": diagnostics,
    }


def run_bench_cohort_gates(
    windows_path: Path,
    config: Mapping[str, Any],
) -> Dict[str, Any]:
    """Run read-only `bench validate`, `change-gates`, and `fairness-gates`."""
    if not windows_path.exists():
        return {
            "ok": False,
            "status": "fail_closed",
            "validate": {"ok": False, "message": f"Missing cohort file: {windows_path.name}"},
            "change_gates": None,
            "fairness_gates": None,
            "r1_r3_guards": {
                "people_not_scored_max": 0,
                "test_windows_without_reference": 0,
                "people_without_calibration_max": 0,
                "triggered": False,
            },
            "diagnostics": [f"Cohort windows file not found: {windows_path.name}"],
        }

    condition = str(config.get("condition", "original"))
    baseline = str(config.get("baseline", "pos"))
    tier = str(config.get("tier", "tier1"))
    tier2_condition = config.get("tier2_condition")
    min_people = int(config.get("min_people", 10))
    min_group_people = int(config.get("min_group_people", 5))
    resamples = int(config.get("resamples", 40))
    seed = int(config.get("seed", 42))
    do_change = bool(config.get("run_change_gates", True))
    do_fairness = bool(config.get("run_fairness_gates", True))

    diagnostics: List[str] = []

    # 1. bench validate
    val_proc = _run_bench_cmd([
        "validate",
        str(windows_path),
        "--baseline",
        baseline,
        "--baseline-condition",
        condition,
    ])
    val_ok = val_proc.returncode == 0
    val_msg = (val_proc.stdout if val_ok else (val_proc.stderr or val_proc.stdout)).strip()
    if not val_ok:
        diagnostics.append(f"bench validate FAIL-CLOSED: {val_msg}")
        return {
            "ok": False,
            "status": "fail_closed",
            "validate": {"ok": False, "exit_code": val_proc.returncode, "message": val_msg},
            "change_gates": None,
            "fairness_gates": None,
            "r1_r3_guards": {
                "people_not_scored_max": 0,
                "test_windows_without_reference": 0,
                "people_without_calibration_max": 0,
                "triggered": True,
            },
            "diagnostics": diagnostics,
        }
    diagnostics.append(f"bench validate passed ({val_msg}).")

    # 2. bench change-gates
    cg_summary: Optional[Dict[str, Any]] = None
    cg_ok = True
    max_people_not_scored = 0
    test_windows_without_reference = 0

    if do_change:
        cg_proc = _run_bench_cmd([
            "change-gates",
            str(windows_path),
            "--format",
            "json",
            "--baseline-condition",
            condition,
            "--min-people",
            str(min_people),
            "--min-group-people",
            str(min_group_people),
            "--resamples",
            str(resamples),
            "--seed",
            str(seed),
        ])
        if cg_proc.returncode != 0:
            cg_ok = False
            err = (cg_proc.stderr or cg_proc.stdout).strip()
            cg_summary = {"exit_code": cg_proc.returncode, "error": err}
            diagnostics.append(f"bench change-gates refused input (exit={cg_proc.returncode}): {err}")
        else:
            cg_raw = json.loads(cg_proc.stdout)
            test_windows_without_reference = int(cg_raw.get("test_windows_without_reference", 0))
            in_sample_excl = int(cg_raw.get("test_windows_excluded_in_sample", 0))
            arms_out: Dict[str, Any] = {}
            any_arm_failed = False
            for arm_key in sorted(cg_raw.get("arms", {})):
                arm_data = cg_raw["arms"][arm_key]
                ev = arm_data.get("evaluable", {})
                pns = int(ev.get("people_not_scored", 0))
                if pns > max_people_not_scored:
                    max_people_not_scored = pns
                passed = bool(arm_data.get("passed", False))
                if not passed:
                    any_arm_failed = True
                arms_out[arm_key] = {
                    "passed": passed,
                    "people": int(ev.get("people", 0)),
                    "people_not_scored": pns,
                    "coverage": ev.get("coverage"),
                    "rest_coverage": ev.get("rest_coverage"),
                    "evaluable_passed": bool(ev.get("passed", False)),
                }
            cg_summary = {
                "exit_code": 0,
                "test_windows_without_reference": test_windows_without_reference,
                "test_windows_excluded_in_sample": in_sample_excl,
                "arms": arms_out,
            }
            if any_arm_failed or max_people_not_scored > 0 or test_windows_without_reference > 0:
                cg_ok = False
                diagnostics.append(
                    "bench change-gates surfaced release blockers: "
                    f"max people_not_scored={max_people_not_scored}, "
                    f"test_windows_without_reference={test_windows_without_reference}, "
                    f"any_arm_failed={any_arm_failed}."
                )
            else:
                diagnostics.append("bench change-gates passed across all evaluated arms.")

    # 3. bench fairness-gates
    fg_summary: Optional[Dict[str, Any]] = None
    fg_ok = True
    max_people_without_cal = 0

    if do_fairness:
        fg_args = [
            "fairness-gates",
            str(windows_path),
            "--format",
            "json",
            "--condition",
            condition,
            "--tier",
            tier,
            "--min-group-people",
            str(min_group_people),
            "--resamples",
            "0",
            "--seed",
            str(seed),
        ]
        if tier2_condition:
            fg_args.extend(["--tier2-condition", str(tier2_condition)])
        fg_proc = _run_bench_cmd(fg_args)
        if fg_proc.returncode != 0:
            fg_ok = False
            err = (fg_proc.stderr or fg_proc.stdout).strip()
            fg_summary = {"exit_code": fg_proc.returncode, "error": err}
            diagnostics.append(f"bench fairness-gates refused input (exit={fg_proc.returncode}): {err}")
        else:
            fg_raw = json.loads(fg_proc.stdout)
            arms_out = {}
            any_fg_failed = False
            for arm_key in sorted(fg_raw.get("arms", {})):
                arm_data = fg_raw["arms"][arm_key]
                if "tier1" in arm_data and isinstance(arm_data["tier1"], dict):
                    pwc = max(
                        int(arm_data["tier1"].get("people_without_calibration", 0)),
                        int(arm_data.get("tier2", {}).get("people_without_calibration", 0)),
                    )
                    rel_pass = bool(arm_data.get("joint_release_pass", False))
                    gates_map = {
                        k: bool(v.get("passed", False))
                        for k, v in sorted(arm_data["tier1"].get("gates", {}).items())
                    }
                else:
                    pwc = int(arm_data.get("people_without_calibration", 0))
                    rel_pass = bool(arm_data.get("release_pass", False))
                    gates_map = {
                        k: bool(v.get("passed", False))
                        for k, v in sorted(arm_data.get("gates", {}).items())
                    }
                if pwc > max_people_without_cal:
                    max_people_without_cal = pwc
                if not rel_pass:
                    any_fg_failed = True
                arms_out[arm_key] = {
                    "release_pass": rel_pass,
                    "people_without_calibration": pwc,
                    "gates_passed": gates_map,
                }
            fg_summary = {
                "exit_code": 0,
                "tier": tier,
                "tier2_condition": tier2_condition,
                "arms": arms_out,
            }
            if any_fg_failed or max_people_without_cal > 0:
                fg_ok = False
                diagnostics.append(
                    "bench fairness-gates surfaced release blockers: "
                    f"max people_without_calibration={max_people_without_cal}, "
                    f"any_arm_failed={any_fg_failed}."
                )
            else:
                diagnostics.append("bench fairness-gates passed G1-G6 across all evaluated arms.")

    r1_r3_triggered = (
        max_people_not_scored > 0
        or test_windows_without_reference > 0
        or max_people_without_cal > 0
    )
    overall_ok = val_ok and cg_ok and fg_ok and not r1_r3_triggered

    return {
        "ok": overall_ok,
        "status": "pass" if overall_ok else "fail_closed",
        "validate": {"ok": val_ok, "exit_code": val_proc.returncode, "message": val_msg},
        "change_gates": cg_summary,
        "fairness_gates": fg_summary,
        "r1_r3_guards": {
            "people_not_scored_max": max_people_not_scored,
            "test_windows_without_reference": test_windows_without_reference,
            "people_without_calibration_max": max_people_without_cal,
            "triggered": r1_r3_triggered,
        },
        "diagnostics": diagnostics,
    }
