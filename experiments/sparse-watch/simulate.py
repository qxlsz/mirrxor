"""Deterministic HYPOTHETICAL synthetic stress-test benchmark for sparse-watch alignment.

IMPORTANT: Every cadence, smoothing-window, clock-offset, drift, dropout, and
lag value below is a HYPOTHETICAL stress-test parameter chosen to exercise
alignment mathematics and abstention gates in align.py. These parameters are
NOT Apple-specified hardware guarantees and NOT empirically measured from any
watchOS device or participant recording.

Simulates 300-second seated desk sessions (ten disjoint 30 s windows matching
docs/calibration-pilot.md, plus a 30 s capture tail per docs/wearables.md)
across five hypothetical regimes:
  1. hypothetical_sparse_cadence     - ~240 s irregular spacing (tests multi-minute gap safety)
  2. hypothetical_dense_steady_rest  - ~5 s jittered spacing, 2.7% random dropout (Bent 2020 ref rate)
  3. hypothetical_dense_recovery     - ~5 s jittered spacing, post-walk recovery (115->68 BPM)
  4. hypothetical_dense_typing_gaps  - ~5 s spacing with 14 s & 16 s dropouts + -2.0 BPM bias
  5. hypothetical_dynamic_lag_stress - ~5 s spacing with +22 s mid-session lag drift (Bent 2020 range)

A separate synthetic bench ramp (ECG vs Watch) fits and freezes the smoothing
lag BEFORE scoring held-out synthetic sessions (zero test-set lag peeking).
Pure Python stdlib; zero participant or device data.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from statistics import mean
from typing import Dict, List, Sequence, Tuple

from align import (
    WatchSample,
    align_linear_interp_wallclock,
    align_nearest_wallclock,
    align_support_gated_window,
    estimate_bench_lag_xcorr,
    fit_affine_clock,
    score_windows,
    verify_midpoint_residual,
)


def make_disjoint_windows(duration_s: float = 300.0, window_s: float = 30.0) -> List[Tuple[float, float]]:
    n = int(duration_s // window_s)
    return [(i * window_s, (i + 1) * window_s) for i in range(n)]


def true_hr_series(profile: str, duration_s: int = 330) -> List[float]:
    """Generate deterministic hypothetical 1 Hz reference ECG heart-rate curve (BPM)."""
    series: List[float] = []
    for t in range(duration_s):
        if profile == "bench_ramp":
            if t < 60:
                hr = 68.0
            elif t < 150:
                hr = 68.0 + 44.0 * ((t - 60) / 90.0)
            elif t < 220:
                hr = 112.0 - 34.0 * ((t - 150) / 70.0)
            else:
                hr = 78.0 - 10.0 * min(1.0, (t - 220) / 80.0)
        elif profile == "steady_rest":
            hr = 70.0 + 2.5 * math.sin(2.0 * math.pi * t / 90.0) + 1.0 * math.sin(2.0 * math.pi * t / 25.0)
        elif profile == "post_walk_recovery":
            hr = 68.0 + 47.0 * math.exp(-t / 85.0) + 1.2 * math.sin(2.0 * math.pi * t / 30.0)
        elif profile == "typing_desk":
            bump1 = 14.0 * math.exp(-0.5 * ((t - 75.0) / 6.0) ** 2)
            bump2 = 12.0 * math.exp(-0.5 * ((t - 194.0) / 6.0) ** 2)
            hr = 73.0 + 4.0 * math.sin(2.0 * math.pi * t / 140.0) + bump1 + bump2
        else:
            raise ValueError(f"Unknown HR profile: {profile}")
        series.append(hr)
    return series


def window_reference_bpm(ecg_1hz: Sequence[float], windows: Sequence[Tuple[float, float]]) -> List[float]:
    return [mean(ecg_1hz[int(round(w0)) : int(round(w1))]) for w0, w1 in windows]


def simulate_watch_stream(
    ecg_1hz: Sequence[float],
    *,
    seed: int,
    cadence_s: float,
    jitter_s: float,
    smoothing_window_s: int,
    clock_offset_s: float,
    clock_drift_ppm: float,
    noise_sd_bpm: float,
    bias_bpm: float = 0.0,
    dropout_prob: float = 0.0,
    forced_dropouts: Sequence[Tuple[float, float]] = (),
    dynamic_extra_lag_s: float = 0.0,
    motion_context: str = "active",
    creation_delay_s: float = 1.0,
) -> Tuple[List[WatchSample], List[Tuple[float, float]], List[Tuple[float, float]]]:
    """Simulate a hypothetical irregular lagged watch stream plus tap markers.

    Clock model: t_host = clock_offset_s + slope * t_watch, where
    slope = 1 + clock_drift_ppm * 1e-6.
    """
    rng = random.Random(seed)
    duration_s = len(ecg_1hz)
    slope = 1.0 + clock_drift_ppm * 1e-6

    def host_to_watch(t_host: float) -> float:
        return (t_host - clock_offset_s) / slope

    def causal_smoothed_hr(t_host: float) -> float:
        # Optional hypothetical dynamic lag ramp (motivated by Bent 2020 0-43 s lag range)
        extra_lag = dynamic_extra_lag_s * min(1.0, max(0.0, t_host / 90.0))
        t_eff = max(0.0, t_host - extra_lag)
        i_end = max(0, min(duration_s - 1, int(round(t_eff))))
        i_start = max(0, i_end - smoothing_window_s)
        return mean(ecg_1hz[i_start : i_end + 1])

    samples: List[WatchSample] = []
    t_host = rng.uniform(0.5, min(cadence_s, 3.5))
    while t_host < duration_s:
        in_forced_gap = any(g0 <= t_host <= g1 for g0, g1 in forced_dropouts)
        if not in_forced_gap and rng.random() >= dropout_prob:
            bpm = causal_smoothed_hr(t_host) + bias_bpm + rng.gauss(0.0, noise_sd_bpm)
            samples.append(
                WatchSample(
                    watch_time_s=host_to_watch(t_host),
                    bpm=round(bpm, 2),
                    motion_context=motion_context,
                    creation_delay_s=creation_delay_s,
                )
            )
        step = max(1.0, cadence_s + rng.uniform(-jitter_s, jitter_s))
        t_host += step

    def make_burst(center_host_s: float) -> List[Tuple[float, float]]:
        burst: List[Tuple[float, float]] = []
        for dt in (0.0, 0.7, 1.9):
            th = center_host_s + dt
            tw_obs = host_to_watch(th) + rng.gauss(0.0, 0.012)
            th_obs = th + rng.gauss(0.0, 0.012)
            burst.append((tw_obs, th_obs))
        return burst

    outer_markers = make_burst(5.0) + make_burst(duration_s - 8.0)
    midpoint_markers = make_burst(duration_s * 0.5)
    return samples, outer_markers, midpoint_markers


def run_benchmark() -> Dict[str, object]:
    """Run hypothetical bench characterization + five hypothetical desk stress regimes."""
    windows = make_disjoint_windows(duration_s=300.0, window_s=30.0)
    capture_s = 330  # 300 s scored session + 30 s tail per docs/wearables.md

    # 1. Hypothetical ECG-vs-watch bench ramp (16 s causal smoothing => ~8.0 s effective lag)
    bench_ecg = true_hr_series("bench_ramp", capture_s)
    bench_samples, bench_outer, bench_mid = simulate_watch_stream(
        bench_ecg,
        seed=100,
        cadence_s=5.0,
        jitter_s=1.0,
        smoothing_window_s=16,
        clock_offset_s=-4.5,
        clock_drift_ppm=40.0,
        noise_sd_bpm=0.8,
        dropout_prob=0.027,
        motion_context="active",
        creation_delay_s=0.8,
    )
    bench_clock = fit_affine_clock(bench_outer)
    bench_audit = verify_midpoint_residual(bench_clock, bench_mid, max_residual_ms=100.0)
    frozen_lag_s, bench_lag_mae = estimate_bench_lag_xcorr(bench_samples, bench_clock, bench_ecg)

    scenarios = [
        {
            "name": "hypothetical_sparse_cadence",
            "description": "Hypothetical sparse cadence stress test: 240 +/- 25 s spacing across 330 s, -4.5 s offset (not a measured watchOS spec)",
            "profile": "post_walk_recovery",
            "kwargs": dict(
                seed=201,
                cadence_s=240.0,
                jitter_s=25.0,
                smoothing_window_s=16,
                clock_offset_s=-4.5,
                clock_drift_ppm=45.0,
                noise_sd_bpm=1.8,
                bias_bpm=-1.5,
                dropout_prob=0.0,
                motion_context="sedentary",
                creation_delay_s=900.0,
            ),
        },
        {
            "name": "hypothetical_dense_steady_rest",
            "description": "Hypothetical dense cadence at steady rest: 5 +/- 1 s spacing, 2.7% random dropout, 16 s smoothing, -4.5 s offset",
            "profile": "steady_rest",
            "kwargs": dict(
                seed=202,
                cadence_s=5.0,
                jitter_s=1.0,
                smoothing_window_s=16,
                clock_offset_s=-4.5,
                clock_drift_ppm=45.0,
                noise_sd_bpm=1.0,
                bias_bpm=0.0,
                dropout_prob=0.027,
                motion_context="active",
                creation_delay_s=1.0,
            ),
        },
        {
            "name": "hypothetical_dense_recovery",
            "description": "Hypothetical dense cadence during post-walk recovery (115->68 BPM): tests combined -4.5 s offset + 16 s smoothing lag",
            "profile": "post_walk_recovery",
            "kwargs": dict(
                seed=203,
                cadence_s=5.0,
                jitter_s=1.0,
                smoothing_window_s=16,
                clock_offset_s=-4.5,
                clock_drift_ppm=45.0,
                noise_sd_bpm=1.0,
                bias_bpm=0.0,
                dropout_prob=0.027,
                motion_context="active",
                creation_delay_s=1.0,
            ),
        },
        {
            "name": "hypothetical_dense_typing_gaps",
            "description": "Hypothetical typing-dropout stress test: 5 +/- 1 s spacing with forced 14 s & 16 s gaps + -2.0 BPM bias",
            "profile": "typing_desk",
            "kwargs": dict(
                seed=204,
                cadence_s=5.0,
                jitter_s=1.0,
                smoothing_window_s=16,
                clock_offset_s=-4.5,
                clock_drift_ppm=45.0,
                noise_sd_bpm=1.2,
                bias_bpm=-2.0,
                dropout_prob=0.02,
                forced_dropouts=((76.0, 90.0), (194.0, 210.0)),
                motion_context="active",
                creation_delay_s=1.2,
            ),
        },
        {
            "name": "hypothetical_dynamic_lag_stress",
            "description": "Hypothetical dynamic-lag stress test (motivated by Bent 2020 0-43 s lag range): +22 s mid-session lag drift beyond frozen lag",
            "profile": "post_walk_recovery",
            "kwargs": dict(
                seed=205,
                cadence_s=5.0,
                jitter_s=1.0,
                smoothing_window_s=16,
                clock_offset_s=-4.5,
                clock_drift_ppm=45.0,
                noise_sd_bpm=1.0,
                bias_bpm=0.0,
                dropout_prob=0.027,
                dynamic_extra_lag_s=22.0,
                motion_context="active",
                creation_delay_s=1.0,
            ),
        },
    ]

    results: Dict[str, object] = {
        "schema_version": 2,
        "hypothetical_simulation": True,
        "empirical_hardware_validation": False,
        "caveat": (
            "All cadences, smoothing windows, clock offsets, drift rates, and lag shifts "
            "are hypothetical stress-test parameters for pipeline verification only; no "
            "Apple Watch hardware or participant data were measured."
        ),
        "window_s": 30.0,
        "session_s": 300.0,
        "capture_with_tail_s": capture_s,
        "bench_characterization": {
            "hypothetical_smoothing_window_s": 16,
            "clock_offset_s": round(bench_clock.offset_s, 4),
            "clock_drift_ppm": round(bench_clock.drift_ppm, 2),
            "midpoint_max_residual_ms": round(bench_audit.max_residual_ms, 2),
            "midpoint_passed": bench_audit.passed,
            "frozen_bench_lag_s": frozen_lag_s,
            "bench_lag_mae_bpm": round(bench_lag_mae, 3),
        },
        "scenarios": {},
    }

    for sc in scenarios:
        ecg = true_hr_series(sc["profile"], capture_s)
        refs = window_reference_bpm(ecg, windows)
        samples, outer, mid = simulate_watch_stream(ecg, **sc["kwargs"])
        cfit = fit_affine_clock(outer)
        audit = verify_midpoint_residual(cfit, mid, max_residual_ms=100.0)

        nearest = align_nearest_wallclock(samples, windows)
        lin_interp = align_linear_interp_wallclock(samples, windows)
        gated = align_support_gated_window(
            samples,
            windows,
            clock_fit=cfit,
            midpoint_audit=audit,
            bench_lag_s=frozen_lag_s,
            min_samples=4,
            max_gap_s=10.0,
            min_span_fraction=0.60,
        )

        reject_reasons: Dict[str, int] = {}
        for est in gated:
            if est.reasons:
                for r in est.reasons.split("|"):
                    reject_reasons[r] = reject_reasons.get(r, 0) + 1

        results["scenarios"][sc["name"]] = {
            "description": sc["description"],
            "n_watch_samples": len(samples),
            "clock_midpoint_max_residual_ms": round(audit.max_residual_ms, 2),
            "clock_midpoint_passed": audit.passed,
            "baseline_nearest_wallclock": score_windows(nearest, refs),
            "baseline_linear_interp_wallclock": score_windows(lin_interp, refs),
            "proposed_support_gated": score_windows(gated, refs),
            "proposed_reject_reasons": reject_reasons,
        }

    return results


def main() -> None:
    res = run_benchmark()
    out_path = Path(__file__).resolve().parent / "synthetic_results.json"
    out_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")

    b = res["bench_characterization"]
    print(
        f"HYPOTHETICAL synthetic bench lag={b['frozen_bench_lag_s']} s (MAE={b['bench_lag_mae_bpm']} BPM, "
        f"midpoint residual={b['midpoint_max_residual_ms']} ms)"
    )
    print(
        "| Hypothetical Scenario | Watch N | Nearest MAE (cov) | Linear Interp MAE (cov) | Support-Gated MAE (cov) | Gate Rejects |"
    )
    print("|---|---:|---|---|---|")
    for name, s in res["scenarios"].items():
        n = s["baseline_nearest_wallclock"]
        li = s["baseline_linear_interp_wallclock"]
        g = s["proposed_support_gated"]
        fmt = lambda d: f"{d['mae_bpm']} BPM ({d['accepted']}/{d['total']})" if d["mae_bpm"] is not None else f"abstain ({d['accepted']}/{d['total']})"
        print(f"| {name} | {s['n_watch_samples']} | {fmt(n)} | {fmt(li)} | {fmt(g)} | {s['proposed_reject_reasons']} |")


if __name__ == "__main__":
    main()
