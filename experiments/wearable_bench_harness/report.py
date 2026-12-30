"""Deterministic JSON & Markdown Device Bench Readiness Report renderer."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Mapping, Sequence


def to_canonical_json(payload: Mapping[str, Any]) -> str:
    """Serialize report deterministically with sorted keys and finite numbers only."""
    return json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"


def canonical_sha256(payload: Mapping[str, Any]) -> str:
    """Return deterministic SHA-256 hex digest of canonical JSON."""
    return hashlib.sha256(to_canonical_json(payload).encode("utf-8")).hexdigest()


def _fmt_opt(val: Any, fmt: str = ".2f", suffix: str = "") -> str:
    if val is None:
        return "n/a"
    if isinstance(val, (int, float)):
        return f"{val:{fmt}}{suffix}"
    return str(val)


def render_session_markdown(report: Mapping[str, Any]) -> str:
    """Render one session readiness report as clear operator-ready Markdown."""
    s1 = report["stages"]["stage1_clock_and_packets"]
    s2 = report["stages"]["stage2_compression_preflight"]
    s3 = report["stages"]["stage3_lag_v3_pairing"]
    s4 = report["stages"]["stage4_bench_cohort_gates"]

    lines: List[str] = [
        f"# Device Bench Readiness Report — `{report['session_id']}`",
        "",
        f"- **Overall Verdict:** **`{report['verdict']}`**",
        f"- **Platform:** `{report['platform']}`",
        f"- **Schema:** `{report['schema']}`",
    ]
    if report.get("description"):
        lines.append(f"- **Scenario:** {report['description']}")
    if report["blocking_reasons"]:
        lines.append(
            "- **Blocking Reasons:** "
            + ", ".join(f"`{r}`" for r in report["blocking_reasons"])
        )
    lines.extend([
        "",
        "## Stage Summary",
        "",
        "| Stage | Gate | Status | Key Metric |",
        "|---|---|---|---|",
        f"| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `{s1['status']}` | {len(s1['sources'])} source(s) checked |",
        f"| 2 | Compression Preflight (`bench compression-check`) | `{'pass' if s2['ok'] else 'fail_closed'}` | `{s2.get('codec')}` · {_fmt_opt(s2.get('bppf'), '.5f', ' bppf')} (`{s2.get('verdict')}`) |",
        f"| 3 | `ref_source`-Aware Lag-Alignment v3 | `{s3['status']}` | {s3['total_accepted_pairs']} accepted pair(s) |",
        f"| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `{s4['status']}` | {_stage4_short_metric(s4)} |",
        "",
    ])

    # Stage 1 details
    if s1["sources"]:
        lines.extend([
            "## Stage 1 — Source Validation & Clock-Skew Details",
            "",
        ])
        for key, src in sorted(s1["sources"].items()):
            lines.append(f"### `{key}` (`ref_source={src.get('ref_source')}`)")
            if src["source_type"] == "watch_shortcut":
                lines.append(
                    f"- Status: `{'ok' if src['ok'] else 'fail_closed'}` · "
                    f"Clock Skew: `{_fmt_opt(src.get('clock_skew_ms'), '+d', ' ms')}` "
                    f"(`{src.get('clock_skew_status')}`) · "
                    f"HR Samples: `{src.get('sample_count')}`"
                )
            elif src["source_type"] == "ble_hr":
                lines.append(
                    f"- Status: `{'ok' if src['ok'] else 'fail_closed'}` · "
                    f"Normalized Source: `{src.get('source')}` · "
                    f"Packets: `{src.get('packet_count')}` (gated: `{src.get('gated_count')}`)"
                )
                hrv = src.get("hrv")
                if isinstance(hrv, dict):
                    lines.append(
                        f"- BLE RR-HRV (`rr_hrv_engine.mjs`): status=`{hrv.get('status')}`, "
                        f"RMSSD=`{_fmt_opt(hrv.get('rmssdMs'), '.2f', ' ms')}`, "
                        f"SDNN=`{_fmt_opt(hrv.get('sdnnMs'), '.2f', ' ms')}`, "
                        f"artifacts=`{hrv.get('artifactCount')}` "
                        f"(`{_fmt_opt((hrv.get('artifactFraction') or 0.0) * 100.0, '.1f', '%')}`, "
                        f"ectopic=`{hrv.get('artifactBreakdown', {}).get('ectopic', 0)}`)"
                    )
            for d in src.get("diagnostics", []):
                lines.append(f"- {d}")
            lines.append("")

    # Stage 3 details
    if s3["sources"]:
        lines.extend([
            "## Stage 3 — Lag-Alignment v3 Pairing Breakdown",
            "",
            "| Source | `ref_source` | `tau_hat` | Accepted / Total | Yield | MAE (BPM) | Bias (BPM) | Wrong (`>2 BPM`) |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ])
        for key, st in sorted(s3["sources"].items()):
            lines.append(
                f"| `{key}` | `{st['ref_source']}` | {st['tau_hat_s']:.1f} s | "
                f"{st['accepted_windows']}/{st['total_windows']} | "
                f"{st['acceptance_rate'] * 100.0:.1f}% | "
                f"{_fmt_opt(st['mae_bpm'])} | {_fmt_opt(st['bias_bpm'], '+.2f')} | "
                f"{st['wrong_accept_count']} ({st['wrong_accept_rate_pct']:.2f}%) |"
            )
        lines.append("")
        cross = s3.get("cross_device_comparison")
        if isinstance(cross, dict):
            lines.extend([
                "### Cross-Device Provenance Comparison (Apple Watch vs BLE Chest Strap)",
                "",
                f"- Provenance Strictly Separated: `{cross['provenance_separated']}`",
                f"- Overlap Accepted Windows: `{cross['overlap_windows']}`",
                f"- Mean Signed Delta (Watch − BLE): `{_fmt_opt(cross['mean_signed_delta_bpm'], '+.3f', ' BPM')}`",
                f"- Cross-Device MAE: `{_fmt_opt(cross['cross_device_mae_bpm'], '.3f', ' BPM')}`",
                f"- Max Absolute Delta: `{_fmt_opt(cross['max_abs_delta_bpm'], '.3f', ' BPM')}`",
                "",
            ])
    else:
        lines.extend([
            "## Stage 3 — Lag-Alignment v3 Pairing Breakdown",
            "",
            *(f"- {d}" for d in s3.get("diagnostics", [])),
            "",
        ])

    # Stage 4 details
    if s4["status"] != "skipped":
        guards = s4.get("r1_r3_guards") or {}
        lines.extend([
            "## Stage 4 — Unified `bench` Cohort Gates (`change-gates` + `fairness-gates`)",
            "",
            f"- `e36c690` R1–R3 Guard Triggered: `{guards.get('triggered')}`",
            f"- Max `people_not_scored` (`change-gates`): `{guards.get('people_not_scored_max')}`",
            f"- `test_windows_without_reference` (`change-gates`): `{guards.get('test_windows_without_reference')}`",
            f"- Max `people_without_calibration` (`fairness-gates`): `{guards.get('people_without_calibration_max')}`",
            "",
        ])
        for d in s4.get("diagnostics", []):
            lines.append(f"- {d}")
        lines.append("")

    if report["remediation_steps"]:
        lines.extend([
            "## Plain-English Remediation Steps",
            "",
            *(f"- {step}" for step in report["remediation_steps"]),
            "",
        ])

    return "\n".join(lines).rstrip() + "\n"


def _stage4_short_metric(s4: Mapping[str, Any]) -> str:
    if s4["status"] == "skipped":
        return "single-session mode"
    guards = s4.get("r1_r3_guards") or {}
    return (
        f"unscored={guards.get('people_not_scored_max', 0)}, "
        f"no_ref_win={guards.get('test_windows_without_reference', 0)}, "
        f"uncal={guards.get('people_without_calibration_max', 0)}"
    )


def render_suite_markdown(suite_report: Mapping[str, Any]) -> str:
    """Render the full 8-scenario E2E suite summary + detailed sample reports."""
    lines: List[str] = [
        "# MirrXor Wearable Bench Harness — Synthetic E2E Readiness Report",
        "",
        f"- **Schema:** `{suite_report['schema']}`",
        f"- **Suite Status:** **`{'PASS' if suite_report['all_passed'] else 'FAIL'}`** "
        f"({suite_report['passed_count']}/{suite_report['scenario_count']} scenarios matched locked expectations)",
        f"- **Canonical Suite JSON SHA-256:** `{suite_report['report_sha256']}`",
        "",
        "## Scenario Matrix",
        "",
        "| # | Scenario ID | Expected | Observed | Check | Key Outcome |",
        "|---:|---|---|---|---|---|",
    ]
    for idx, entry in enumerate(suite_report["scenarios"], 1):
        status = "PASS" if entry["passed"] else "FAIL"
        lines.append(
            f"| {idx} | `{entry['scenario_id']}` | `{entry['expected_verdict']}` | "
            f"`{entry['observed_verdict']}` | **{status}** | {entry['summary_note']} |"
        )
    lines.append("")
    lines.append("---")
    lines.append("")
    for entry in suite_report["scenarios"]:
        lines.append(render_session_markdown(entry["report"]))
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
