"""MirrXor Sprint 01 Trial 1: Registry-disjointness validator and decisive
synthetic desk-typing / head-motion rPPG confounder check.

Pure Python 3.9+ standard library only (zero external packages, zero network
calls, zero real participant media). Synthetic results verify signal-processing
and gating behavior on constructed waveforms ONLY; they do NOT measure real
physiological accuracy.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
REGISTRY_CSV = ROOT / "research" / "registry.csv"
CANDIDATES_CSV = Path(__file__).with_name("candidates.csv")

WINDOW_S = 20
FS_HZ = 30
N_SAMPLES = WINDOW_S * FS_HZ  # 600 samples
POS_WIN = 48  # 1.6 s at 30 Hz, matching mirror.py
DFT_N = 1800  # 1 BPM grid (30 Hz * 60 / 1800 = 1 BPM/bin)
BPM_MIN = 42
BPM_MAX = 180
BPM_GRID = list(range(BPM_MIN, BPM_MAX + 1))

VALID_ACCESS_TIERS = {
    "open_direct",
    "open_gated_login",
    "academic_eula",
    "credentialed_dua",
    "request_only",
    "unavailable_or_empty",
}
VALID_WEIGHT_RIGHTS = {
    "permissive_commercial_ok_with_attribution",
    "share_alike_verify_derivatives",
    "conflict_verify_before_release",
    "unclear_or_privacy_unsettled",
    "research_or_noncommercial_only",
    "prohibited_commercial_results",
}
REQUIRED_CANDIDATE_COLS = [
    "id",
    "name",
    "language_region",
    "desk_typing_motion_scope",
    "subjects",
    "scale_and_size",
    "video_spec",
    "reference_signal",
    "access_tier",
    "download_verification",
    "artifact_test_status",
    "source_license",
    "trained_weight_rights",
    "primary_url",
    "notes",
]


def validate_candidates(
    candidates_path: Path = CANDIDATES_CSV,
    registry_path: Path = REGISTRY_CSV,
) -> Dict[str, object]:
    """Verify candidates.csv schema, enums, URLs, and strict disjointness from registry.csv."""
    with registry_path.open(newline="", encoding="utf-8") as fh:
        registry_rows = list(csv.DictReader(fh))
    registry_ids = {r["id"].strip() for r in registry_rows}
    registry_urls = {r["primary_url"].strip().rstrip("/") for r in registry_rows}

    with candidates_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        if header != REQUIRED_CANDIDATE_COLS:
            raise ValueError(f"Header mismatch: got {header}, expected {REQUIRED_CANDIDATE_COLS}")
        rows = list(reader)

    if not rows:
        raise ValueError("candidates.csv has zero rows")

    seen_ids = set()
    tier_counts: Dict[str, int] = {}
    lang_counts: Dict[str, int] = {}
    for row in rows:
        cid = row["id"].strip()
        if not cid or cid in seen_ids:
            raise ValueError(f"Empty or duplicate candidate id: {cid!r}")
        if cid in registry_ids:
            raise ValueError(f"Candidate id overlaps research/registry.csv: {cid!r}")
        seen_ids.add(cid)

        url = row["primary_url"].strip()
        if not (url.startswith("https://") or url.startswith("http://")):
            raise ValueError(f"Invalid primary_url for {cid}: {url!r}")
        if url.rstrip("/") in registry_urls:
            raise ValueError(f"Candidate primary_url overlaps research/registry.csv: {cid} -> {url}")

        tier = row["access_tier"].strip()
        if tier not in VALID_ACCESS_TIERS:
            raise ValueError(f"Invalid access_tier for {cid}: {tier!r}")
        tier_counts[tier] = tier_counts.get(tier, 0) + 1

        rights = row["trained_weight_rights"].strip()
        if rights not in VALID_WEIGHT_RIGHTS:
            raise ValueError(f"Invalid trained_weight_rights for {cid}: {rights!r}")

        lang = row["language_region"].strip()
        lang_counts[lang] = lang_counts.get(lang, 0) + 1

        if row["artifact_test_status"].strip() == "tested_in_repo":
            raise ValueError(f"No real participant dataset should be marked tested_in_repo: {cid}")

    return {
        "registry_count": len(registry_rows),
        "candidate_count": len(rows),
        "disjoint_from_registry": True,
        "by_access_tier": dict(sorted(tier_counts.items())),
        "by_language_region": dict(sorted(lang_counts.items())),
    }


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _std(xs: Sequence[float]) -> float:
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def pos_stdlib(rgb_series: Sequence[Tuple[float, float, float]]) -> List[float]:
    """Exact stdlib port of mirror.py:pos() (1.6 s sliding normalization & overlap-add at 30 Hz)."""
    n = len(rgb_series)
    if n < POS_WIN:
        raise ValueError("Series shorter than POS window")
    out = [0.0] * n
    for start in range(n - POS_WIN + 1):
        seg = rgb_series[start : start + POS_WIN]
        mr = max(_mean([p[0] for p in seg]), 1.0)
        mg = max(_mean([p[1] for p in seg]), 1.0)
        mb = max(_mean([p[2] for p in seg]), 1.0)
        s = [p[1] / mg - p[2] / mb for p in seg]
        d = [p[1] / mg + p[2] / mb - 2.0 * (p[0] / mr) for p in seg]
        alpha = _std(s) / max(_std(d), 1e-9)
        pulse = [sv + alpha * dv for sv, dv in zip(s, d)]
        pm = _mean(pulse)
        for i, val in enumerate(pulse):
            out[start + i] += val - pm
    return [v / POS_WIN for v in out]


def power_spectrum_bpm(signal: Sequence[float]) -> List[float]:
    """Exact stdlib port of mirror.py:power() on the 42..180 BPM Hann-windowed DFT grid."""
    n = len(signal)
    mu = _mean(signal)
    # Match numpy.hanning(n): 0.5 - 0.5 * cos(2*pi*i/(n-1))
    windowed = [
        (signal[i] - mu) * (0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)))
        for i in range(n)
    ]
    two_pi_over_n = 2.0 * math.pi / DFT_N
    spec: List[float] = []
    for k in BPM_GRID:
        w = two_pi_over_n * k
        re_sum = 0.0
        im_sum = 0.0
        for i, x in enumerate(windowed):
            ang = w * i
            re_sum += x * math.cos(ang)
            im_sum -= x * math.sin(ang)
        spec.append(re_sum * re_sum + im_sum * im_sum)
    return spec


def _normalize_spec(spec: Sequence[float]) -> List[float]:
    denom = max(sum(spec), 1e-14)
    return [v / denom for v in spec]


def _spectral_quality(norm_spec: Sequence[float]) -> float:
    return max(sum(norm_spec[i : i + 7]) for i in range(len(norm_spec) - 6))


def _p95_abs_rgb_diff(valid_colors: Sequence[Tuple[float, float, float]]) -> float:
    diffs: List[float] = []
    for a, b in zip(valid_colors[:-1], valid_colors[1:]):
        diffs.extend([abs(b[0] - a[0]), abs(b[1] - a[1]), abs(b[2] - a[2])])
    diffs.sort()
    idx = 0.95 * (len(diffs) - 1)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    return diffs[lo] + (diffs[hi] - diffs[lo]) * (idx - lo)


def _linear_interp(grid: Sequence[float], xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    out: List[float] = []
    j = 0
    m = len(xs)
    for g in grid:
        if g <= xs[0]:
            out.append(ys[0])
            continue
        if g >= xs[-1]:
            out.append(ys[-1])
            continue
        while j + 1 < m and xs[j + 1] < g:
            j += 1
        x0, x1 = xs[j], xs[j + 1]
        y0, y1 = ys[j], ys[j + 1]
        out.append(y0 + (y1 - y0) * ((g - x0) / (x1 - x0)))
    return out


def analyze_window(
    batch: Sequence[Tuple[float, Optional[Tuple[float, float, float]], Sequence[str], float]],
    motion_guard: bool = False,
    motion_lock_tol_bpm: int = 2,
    motion_peak_min_quality: float = 0.25,
) -> Dict[str, object]:
    """Run MirrXor v0.1 baseline POS+gates, or with the candidate desk-motion harmonic guard.

    Each batch item is (t_s, mean_rgb_or_None, flags, head_motion_proxy).
    """
    flags = set()
    for _, _, item_flags, _ in batch:
        flags.update(item_flags)

    valid = [(t, rgb, mot) for t, rgb, _, mot in batch if rgb is not None]
    if not valid or len(valid) < 0.9 * len(batch):
        flags.add("insufficient_face")
    if len(batch) < 15 * WINDOW_S:
        flags.add("low_frame_rate")

    if valid:
        times = [v[0] for v in valid]
        rgbs = [v[1] for v in valid]
        edges = [0.0, *times, float(WINDOW_S)]
        if max(b - a for a, b in zip(edges[:-1], edges[1:])) > 0.21:
            flags.add("gap")
        if len(valid) > 1 and _p95_abs_rgb_diff(rgbs) > 5.0:
            flags.add("motion")

    if flags:
        return {
            "pos_bpm": None,
            "quality": 0.0,
            "motion_peak_bpm": None,
            "reasons": sorted(flags),
        }

    times = [v[0] for v in valid]
    rgbs = [v[1] for v in valid]
    mots = [v[2] for v in valid]
    grid = [i / FS_HZ for i in range(N_SAMPLES)]
    r_i = _linear_interp(grid, times, [c[0] for c in rgbs])
    g_i = _linear_interp(grid, times, [c[1] for c in rgbs])
    b_i = _linear_interp(grid, times, [c[2] for c in rgbs])
    mot_i = _linear_interp(grid, times, mots)

    trace = pos_stdlib(list(zip(r_i, g_i, b_i)))
    amp = _std(trace)
    norm_spec = _normalize_spec(power_spectrum_bpm(trace))
    quality = _spectral_quality(norm_spec)
    if amp < 0.0001 or quality < 0.18:
        return {
            "pos_bpm": None,
            "quality": round(quality, 4),
            "motion_peak_bpm": None,
            "reasons": ["insufficient_signal"],
        }

    best_idx = max(range(len(norm_spec)), key=lambda idx: norm_spec[idx])
    est_bpm = BPM_GRID[best_idx]

    motion_peak_bpm = None
    if motion_guard and _std(mot_i) > 1e-6:
        mot_spec = _normalize_spec(power_spectrum_bpm(mot_i))
        mot_qual = _spectral_quality(mot_spec)
        if mot_qual >= motion_peak_min_quality:
            mot_idx = max(range(len(mot_spec)), key=lambda idx: mot_spec[idx])
            motion_peak_bpm = BPM_GRID[mot_idx]
            if abs(est_bpm - motion_peak_bpm) <= motion_lock_tol_bpm:
                return {
                    "pos_bpm": None,
                    "quality": round(quality, 4),
                    "motion_peak_bpm": motion_peak_bpm,
                    "reasons": ["motion_harmonic_lock"],
                }

    return {
        "pos_bpm": est_bpm,
        "quality": round(quality, 4),
        "motion_peak_bpm": motion_peak_bpm,
        "reasons": [],
    }


def make_synthetic_desk_scenarios() -> List[Dict[str, object]]:
    """Deterministic synthetic 20 s desk-typing & head-motion scenarios (NO real participant data)."""
    ts = [i / FS_HZ for i in range(N_SAMPLES)]

    def pulse_rgb(t: float, hr_bpm: float = 72.0) -> Tuple[float, float, float]:
        f = hr_bpm / 60.0
        w = math.sin(2.0 * math.pi * f * t)
        # Physiological green-dominant pulsatile modulation around typical skin RGB
        return (160.0 + 0.25 * w, 120.0 + 0.90 * w, 90.0 + 0.35 * w)

    # 1. Clean seated desk baseline (72 BPM)
    s1 = [(t, pulse_rgb(t, 72.0), (), 0.0) for t in ts]

    # 2. Subtle periodic typing-cadence / desk-bobbing confounder at 1.8 Hz (108 BPM):
    # Frame-to-frame RGB delta stays ~1.1 (< 5.0 p95 gate!), so baseline POS accepts and
    # falsely locks onto 108 BPM (+36 BPM error), while a co-tracked head/ROI displacement
    # proxy reveals the exact 108 BPM periodic mechanical motion.
    s2 = []
    for t in ts:
        r, g, b = pulse_rgb(t, 72.0)
        m = math.sin(2.0 * math.pi * 1.8 * t)
        # Specular/shading shift with slight chromatic skew that survives POS projection
        s2.append((t, (r + 1.2 * m, g + 2.8 * m, b + 0.4 * m), (), 3.5 * m))

    # 3. Harmless high-frequency typing micro-vibration at 4.2 Hz (252 BPM, out of cardiac band)
    s3 = []
    for t in ts:
        r, g, b = pulse_rgb(t, 72.0)
        m = math.sin(2.0 * math.pi * 4.2 * t)
        s3.append((t, (r + 0.8 * m, g + 0.8 * m, b + 0.8 * m), (), 2.0 * m))

    # 4. Brief look-down-at-keyboard dropout (0.30 s = 9 missing face frames > 0.21 s gap gate)
    s4 = [
        (t, None if 180 <= i < 189 else pulse_rgb(t, 72.0), (), 0.0)
        for i, t in enumerate(ts)
    ]

    # 5. Large head turn / lighting jump (p95 RGB delta > 5)
    s5 = [
        (
            t,
            (
                pulse_rgb(t, 72.0)[0] + (18.0 if i % 2 else 0.0),
                pulse_rgb(t, 72.0)[1] + (18.0 if i % 2 else 0.0),
                pulse_rgb(t, 72.0)[2] + (18.0 if i % 2 else 0.0),
            ),
            (),
            12.0 if i % 2 else 0.0,
        )
        for i, t in enumerate(ts)
    ]

    # 6. Frozen-frame control (static RGB, zero physiological variance)
    s6 = [(t, (160.0, 120.0, 90.0), (), 0.0) for t in ts]

    return [
        {"name": "clean_seated_72bpm", "true_bpm": 72, "batch": s1},
        {"name": "typing_cadence_confounder_108bpm", "true_bpm": 72, "batch": s2},
        {"name": "typing_out_of_band_4p2hz", "true_bpm": 72, "batch": s3},
        {"name": "keyboard_glance_gap_300ms", "true_bpm": 72, "batch": s4},
        {"name": "large_head_turn_rgb_jump", "true_bpm": 72, "batch": s5},
        {"name": "frozen_frame_control", "true_bpm": None, "batch": s6},
    ]


def run_synthetic_suite() -> Dict[str, object]:
    scenarios = make_synthetic_desk_scenarios()
    results = []
    for sc in scenarios:
        base = analyze_window(sc["batch"], motion_guard=False)
        guarded = analyze_window(sc["batch"], motion_guard=True)
        true_bpm = sc["true_bpm"]
        base_err = None if (base["pos_bpm"] is None or true_bpm is None) else abs(base["pos_bpm"] - true_bpm)
        guard_err = None if (guarded["pos_bpm"] is None or true_bpm is None) else abs(guarded["pos_bpm"] - true_bpm)
        results.append(
            {
                "scenario": sc["name"],
                "true_bpm": true_bpm,
                "baseline_pos_bpm": base["pos_bpm"],
                "baseline_abs_err_bpm": base_err,
                "baseline_quality": base["quality"],
                "baseline_reasons": base["reasons"],
                "guarded_pos_bpm": guarded["pos_bpm"],
                "guarded_abs_err_bpm": guard_err,
                "guarded_quality": guarded["quality"],
                "guarded_motion_peak_bpm": guarded["motion_peak_bpm"],
                "guarded_reasons": guarded["reasons"],
            }
        )
    return {
        "synthetic_fixture_only": True,
        "note": "Deterministic synthetic fixtures verify signal-processing/gating logic only, not real human accuracy.",
        "scenarios": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    reg_summary = validate_candidates()
    syn_summary = run_synthetic_suite()
    payload = {"registry_validation": reg_summary, "synthetic_decisive_check": syn_summary}

    if args.json:
        print(json.dumps(payload, indent=2))
        return

    print("=== Candidate Catalog Validation ===")
    print(
        f"Verified {reg_summary['candidate_count']} beyond-registry candidates "
        f"(disjoint from {reg_summary['registry_count']} research/registry.csv entries)."
    )
    print("Access tiers:", reg_summary["by_access_tier"])
    print("Languages/regions:", reg_summary["by_language_region"])
    print("\n=== Decisive Synthetic Desk-Motion Confounder Check (Synthetic Only) ===")
    for row in syn_summary["scenarios"]:
        print(
            f"- {row['scenario']:34s} | true={str(row['true_bpm']):4s} | "
            f"baseline={str(row['baseline_pos_bpm']):4s} (err={row['baseline_abs_err_bpm']}, reasons={row['baseline_reasons']}) | "
            f"guarded={str(row['guarded_pos_bpm']):4s} (err={row['guarded_abs_err_bpm']}, reasons={row['guarded_reasons']})"
        )


if __name__ == "__main__":
    main()
