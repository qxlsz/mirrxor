"""Post-primary boundary & adversarial stress probes (research-value-loop).

Challenges the strongest objections to the locked primary benchmark:
- B1: Low-SNR dim-room 18-30 fps VFR (does cubic Hermite beat linear at low SNR?)
- B2: Low-SNR repeated sub-threshold burst drops (4x 420-530 ms, all <= 0.55 s)
- B3: Mid-window 3-10% AWB step under realistic independent per-ROI lighting drift
      (tests whether common <= 0.90 lets AWB steps bypass BOTH color_jump and spatial_correlation)
- B4: No-pulse periodic AWB hunting (2-6% R/B steps at 1.1-1.8 Hz) with realistic ROI drift
      (tests false-accept rate when common stays in [0.45, 0.90])
- B5: Severe 0-80 ms bursty callback-clock delivery jitter (Camera.swift uptime vs pts)
- B6: Low-SNR + strong specular decoy interference + BT.601/709 limited-range mismatch

Clearly separated from the locked primary protocol in PROTOCOL.md / benchmark.py.
"""
from __future__ import annotations

import gc
import json
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from typing import Any

import numpy as np

from macpulse.fixtures import synthetic_ranker_weights
from .benchmark import summarize_scenario
from .preprocessing import (
    CANDIDATE_PIPELINES,
    apply_colorspace_mismatch,
    balanced_multichannel_weights,
    preprocess_window,
    run_pipeline,
    score_resampled_rgb,
)
from .streams import (
    BASE_SKIN_RGB,
    HR_GRID,
    PULSE_VECTOR_RGB,
    ROI_STATIC_OFFSETS,
    SEEDS_PER_HR,
    STREAM_DURATION_S,
    WINDOW_DURATION_S,
    SyntheticWindow,
    _apply_awb_steps,
    _apply_burst_drops,
    _enforce_strictly_monotonic,
    _generate_vfr_timestamps,
)

BOUNDARY_SCENARIOS = (
    "b1_low_snr_vfr_18_30",
    "b2_low_snr_sub_burst_420_530ms",
    "b3_awb_step_with_roi_drift",
    "b4_neg_awb_hunting_roi_drift",
    "b5_severe_callback_jitter_80ms",
    "b6_low_snr_specular_color_range",
)


def _low_snr_skin_rgb(
    rng: np.random.Generator,
    t_true: np.ndarray,
    bpm: int | None,
    *,
    pulse_scale: float = 0.55,
    noise_sigma: float = 0.60,
    roi_drift_amp: float = 0.0,
    specular_amp: float = 0.0,
) -> np.ndarray:
    """Synthesize lower-SNR realistic webcam skin RGB with optional per-ROI drift / specular."""
    n = len(t_true)
    rgb = np.broadcast_to(
        BASE_SKIN_RGB[None, None, :] + ROI_STATIC_OFFSETS[None, :, :], (n, 3, 3)
    ).copy()
    if bpm is not None:
        freq_hz = bpm / 60.0
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        phase2 = float(rng.uniform(0.0, 2.0 * np.pi))
        wave = np.sin(2.0 * np.pi * freq_hz * t_true + phase) + 0.15 * np.sin(
            4.0 * np.pi * freq_hz * t_true + phase2
        )
        rgb += wave[:, None, None] * (pulse_scale * PULSE_VECTOR_RGB)[None, None, :]

    if roi_drift_amp > 0.0:
        # Independent slow lighting/Haar-box drift per ROI (0.08-0.25 Hz), realistic on live faces.
        for r in range(3):
            f_d = float(rng.uniform(0.08, 0.25))
            phi_d = float(rng.uniform(0.0, 2.0 * np.pi))
            drift = roi_drift_amp * np.sin(2.0 * np.pi * f_d * t_true + phi_d)
            # Slow illumination shading changes RGB proportionally to skin reflectance.
            rgb[:, r, :] += drift[:, None] * np.array([1.2, 1.0, 0.85])[None, :]

    if specular_amp > 0.0:
        # Strong achromatic specular/head-bobbing interference at a decoy cardiac-band frequency.
        decoy_bpm = float(rng.choice([78.0, 104.0, 126.0]))
        if bpm is not None and abs(decoy_bpm - bpm) < 15.0:
            decoy_bpm = 152.0 if bpm < 110 else 66.0
        phi_s = float(rng.uniform(0.0, 2.0 * np.pi))
        spec = specular_amp * np.sin(2.0 * np.pi * (decoy_bpm / 60.0) * t_true + phi_s)
        rgb += spec[:, None, None] * np.array([1.0, 1.0, 1.0])[None, None, :]

    rgb += rng.normal(0.0, noise_sigma, size=(n, 3, 3))
    return np.clip(rgb, 1.0, 255.0)


def generate_boundary_window(scenario: str, bpm: int | None, seed: int) -> SyntheticWindow:
    idx = BOUNDARY_SCENARIOS.index(scenario)
    bpm_key = 0 if bpm is None else int(bpm)
    rng = np.random.default_rng(7_000_000 + 100_000 * idx + 1_000 * bpm_key + int(seed))
    meta: dict[str, Any] = {}

    if scenario == "b1_low_snr_vfr_18_30":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "vfr_18_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(rng, t_true, bpm, pulse_scale=0.55, noise_sigma=0.65)

    elif scenario == "b2_low_snr_sub_burst_420_530ms":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        # Four sub-threshold burst drops (420-530 ms each -> all <= 0.55 s, total ~1.9 s missing).
        intervals = []
        for base_c in (2.5, 7.0, 11.5, 15.8):
            c = base_c + float(rng.uniform(-0.3, 0.3))
            d = float(rng.uniform(0.42, 0.52))
            intervals.append((c, c + d))
        t_true = _apply_burst_drops(t_true, intervals)
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(rng, t_true, bpm, pulse_scale=0.55, noise_sigma=0.65)
        meta["drop_intervals"] = intervals

    elif scenario == "b3_awb_step_with_roi_drift":
        # Independent per-ROI slow drift (2.5 counts) keeps `common` inside [0.45, 0.90]
        # even during an abrupt 3%-8% AWB gain step!
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=0.60, noise_sigma=0.35, roi_drift_amp=2.8
        )
        t_step = float(rng.uniform(4.0, 16.0))
        mag = float(rng.uniform(0.03, 0.08))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        factor = np.array([1.0 + sign * mag, 1.0, 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, float(rng.uniform(0.0, 0.12)), factor)])

    elif scenario == "b4_neg_awb_hunting_roi_drift":
        # NO cardiac pulse! Periodic AWB hunting (2.5%-5% R/B steps toggling at cardiac rate
        # 1.1-1.7 Hz, e.g. oscillating screen/LED vs AWB loop) plus realistic per-ROI drift
        # so common stays inside [0.45, 0.90].
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, None, pulse_scale=0.0, noise_sigma=0.45, roi_drift_amp=3.0
        )
        hunt_hz = float(rng.uniform(1.15, 1.75))  # 69-105 BPM decoy!
        mag = float(rng.uniform(0.025, 0.055))
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        # Square-ish AWB step hunting every half-cycle (with 1-frame transitions).
        sq = np.sign(np.sin(2.0 * np.pi * hunt_hz * t_true + phi))
        # Modulate R and B oppositely (classic AWB color-temperature oscillation).
        gain = np.column_stack([1.0 + mag * sq, np.ones_like(sq), 1.0 - mag * sq])
        rgb = np.clip(rgb * gain[:, None, :], 1.0, 255.0)
        bpm = None

    elif scenario == "b5_severe_callback_jitter_80ms":
        # Sensor runs steady 30 fps (t_true), but bursty USB/Wi-Fi Continuity host queueing
        # adds 0-80 ms correlated delivery delay onto reported timestamps (Camera.swift uptime).
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        # Bursty queueing latency: exponential/clipped bursts up to 80 ms.
        raw_delay = np.clip(rng.exponential(0.022, size=len(t_true)), 0.0, 0.080)
        t_rep = _enforce_strictly_monotonic(t_true + raw_delay, min_dt=0.002)
        t_rep -= t_rep[0]
        rgb = _low_snr_skin_rgb(rng, t_true, bpm, pulse_scale=0.55, noise_sigma=0.50)

    elif scenario == "b6_low_snr_specular_color_range":
        # Low-SNR pulse + strong specular interference + BT.601 limited -> BT.709 full mismatch.
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=0.55, noise_sigma=0.45, specular_amp=4.0
        )
        rgb = apply_colorspace_mismatch(
            rgb, "bt601", "bt709", encode_limited=True, decode_limited=False
        )

    else:
        raise ValueError(scenario)

    mask = t_rep < WINDOW_DURATION_S
    return SyntheticWindow(
        scenario=scenario,
        true_bpm=bpm,
        seed=seed,
        times=t_rep[mask],
        colors=rgb[mask],
        uniform_colors=rgb[:600],
        metadata=meta,
    )


def run_boundary_probes(output_path: Path | None = None) -> dict[str, Any]:
    dataset = [
        generate_boundary_window(sc, bpm, seed)
        for sc in BOUNDARY_SCENARIOS
        for bpm in HR_GRID
        for seed in range(SEEDS_PER_HR)
    ]
    by_sc: dict[str, list[SyntheticWindow]] = {}
    for w in dataset:
        by_sc.setdefault(w.scenario, []).append(w)

    primary_w = synthetic_ranker_weights()
    secondary_w = balanced_multichannel_weights()

    results: dict[str, Any] = {}
    for label, weights, pipes in (
        ("primary_synthetic_ranker", primary_w, CANDIDATE_PIPELINES),
        (
            "secondary_multichannel_ranker",
            secondary_w,
            ("mac_linear", "mono_cubic", "awb_guard_linear", "awb_guard_color_norm"),
        ),
    ):
        block: dict[str, Any] = {}
        for pipe in pipes:
            sc_out: dict[str, Any] = {}
            for sc, swins in by_sc.items():
                rows = [
                    run_pipeline(
                        pipe,
                        w.times,
                        w.colors,
                        uniform_colors=w.uniform_colors,
                        weights=weights,
                    )
                    for w in swins
                ]
                sc_out[sc] = summarize_scenario(rows, [w.true_bpm for w in swins])
            block[pipe] = sc_out
        results[label] = block

    # Clean GC-isolated latency measurement over 200 control+VFR windows.
    from .streams import generate_window

    timing_wins = [
        generate_window(sc, bpm, s)
        for sc in ("control_30fps", "vfr_drift_18_30")
        for bpm in HR_GRID
        for s in range(10)
    ]  # 120 windows
    clean_latency: dict[str, dict[str, float]] = {}
    for pipe in CANDIDATE_PIPELINES:
        for w in timing_wins[:15]:
            run_pipeline(pipe, w.times, w.colors, uniform_colors=w.uniform_colors, weights=primary_w)
        gc.collect()
        gc.disable()
        try:
            cpu_prep_ms = []
            cpu_tot_ms = []
            wall_prep_ms = []
            wall_tot_ms = []
            for w in timing_wins:
                c0, t0 = process_time_ns(), perf_counter_ns()
                prep = preprocess_window(pipe, w.times, w.colors, uniform_colors=w.uniform_colors)
                c1, t1 = process_time_ns(), perf_counter_ns()
                if prep.rgb is not None:
                    score_resampled_rgb(prep.rgb, weights=primary_w)
                c2, t2 = process_time_ns(), perf_counter_ns()
                cpu_prep_ms.append((c1 - c0) / 1e6)
                cpu_tot_ms.append((c2 - c0) / 1e6)
                wall_prep_ms.append((t1 - t0) / 1e6)
                wall_tot_ms.append((t2 - t0) / 1e6)
        finally:
            gc.enable()
        cp50, cp95 = np.percentile(cpu_prep_ms, [50, 95])
        ct50, ct95 = np.percentile(cpu_tot_ms, [50, 95])
        wp50, wp95 = np.percentile(wall_prep_ms, [50, 95])
        wt50, wt95 = np.percentile(wall_tot_ms, [50, 95])
        clean_latency[pipe] = {
            "cpu_prep_p50_ms": round(float(cp50), 4),
            "cpu_prep_p95_ms": round(float(cp95), 4),
            "cpu_total_p50_ms": round(float(ct50), 4),
            "cpu_total_p95_ms": round(float(ct95), 4),
            "wall_prep_p50_ms": round(float(wp50), 4),
            "wall_prep_p95_ms": round(float(wp95), 4),
            "wall_total_p50_ms": round(float(wt50), 4),
            "wall_total_p95_ms": round(float(wt95), 4),
        }

    payload = {
        "scenarios": list(BOUNDARY_SCENARIOS),
        "results": results,
        "gc_isolated_latency": clean_latency,
    }
    if output_path is not None:
        output_path.write_text(json.dumps(payload, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    out_file = Path(__file__).resolve().parent / "boundary_results.json"
    rep = run_boundary_probes(out_file)
    prim = rep["results"]["primary_synthetic_ranker"]
    print("=== Boundary Probes (Primary Synthetic Ranker) ===")
    for sc in BOUNDARY_SCENARIOS:
        print(f"\n[{sc}]")
        for pipe in ("uniform_index", "mac_linear", "mono_cubic", "gap_aware_linear", "awb_guard_linear", "awb_guard_cubic", "awb_guard_color_norm"):
            m = prim[pipe][sc]
            if "false_accept_rate" in m:
                print(f"  {pipe:22s}: FAR={m['false_accept_rate']*100:5.1f}% ({m['accepted']}/{m['total']}) reasons={m['reasons']}")
            else:
                mae_s = "--" if m["mae_bpm"] is None else f"{m['mae_bpm']:5.2f}"
                print(
                    f"  {pipe:22s}: acc={m['accepted']:2d}/{m['total']} mae={mae_s} "
                    f"w5={m['within_5_uncond']*100:5.1f}% bad={m['bad_accept_rate']*100:5.1f}% reasons={m['reasons']}"
                )
    print("\n=== GC-Isolated Latency (120 windows, CPU p50 / p95 ms) ===")
    for pipe, lat in rep["gc_isolated_latency"].items():
        print(
            f"  {pipe:22s}: prep={lat['cpu_prep_p50_ms']:.3f}/{lat['cpu_prep_p95_ms']:.3f} ms, "
            f"total={lat['cpu_total_p50_ms']:.3f}/{lat['cpu_total_p95_ms']:.3f} ms"
        )
