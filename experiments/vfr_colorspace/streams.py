"""Deterministic synthetic MacBook / USB / iPhone Continuity camera streams.

Generates realistic 3-ROI RGB mean time series matching pulse/controls.py's
calibrated skin intensity and SNR scale, with zero external downloads, zero
physical cameras, and zero participant files.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .preprocessing import apply_colorspace_mismatch

HR_GRID = (60, 72, 84, 96, 114, 138)
SEEDS_PER_HR = 10
STREAM_DURATION_S = 38.0  # Ensures >= 600 frames even at 18 fps.
WINDOW_DURATION_S = 20.0

BASE_SKIN_RGB = np.array([165.0, 122.0, 95.0], dtype=np.float64)
ROI_STATIC_OFFSETS = np.array(
    [
        [+3.5, +2.0, +1.5],  # Forehead slightly brighter
        [-1.5, -1.0, -0.5],  # Left cheek
        [-2.0, -1.0, -1.0],  # Right cheek
    ],
    dtype=np.float64,
)
PULSE_VECTOR_RGB = np.array([0.12, 0.55, 0.08], dtype=np.float64)

POSITIVE_SCENARIOS = (
    "control_30fps",
    "vfr_drift_18_30",
    "vfr_low_steady_20",
    "jitter_periodic",
    "jitter_random",
    "jitter_callback_clock",
    "burst_drop_sub_200_500ms",
    "burst_drop_severe_600_800ms",
    "color_bt709_to_bt601",
    "color_bt601_to_bt709_range",
    "awb_step_mild_moderate",
    "awb_step_severe",
    "device_composite_usb_iphone",
)

NEGATIVE_SCENARIOS = (
    "neg_awb_step_noise",
    "neg_burst_drop_corrupted",
    "neg_awb_plus_burst_severe",
)

ALL_SCENARIOS = POSITIVE_SCENARIOS + NEGATIVE_SCENARIOS


@dataclass(frozen=True)
class SyntheticWindow:
    """One deterministic test window with both 20 s timestamped and 600-frame views."""

    scenario: str
    true_bpm: int | None
    seed: int
    times: np.ndarray  # Relative timestamps in [0, 20.0) s
    colors: np.ndarray  # (N, 3, 3) RGB for timestamp pipelines
    uniform_colors: np.ndarray  # (600, 3, 3) RGB for uniform_index baseline
    metadata: dict[str, Any] = field(default_factory=dict)


def _generate_vfr_timestamps(
    rng: np.random.Generator, duration: float, mode: str
) -> np.ndarray:
    """Generate strictly increasing capture timestamps up to `duration` seconds."""
    if mode == "const_30":
        return np.arange(0, int(round(duration * 30.0)), dtype=np.float64) / 30.0
    if mode == "const_20":
        return np.arange(0, int(round(duration * 20.0)), dtype=np.float64) / 20.0
    if mode == "vfr_18_30":
        # Alternate sinusoidal VFR drift and monotonic ramp across seeds.
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        is_ramp = bool(rng.integers(0, 2))
        times = [0.0]
        t = 0.0
        while True:
            if is_ramp:
                # Ramp smoothly from 30 fps down to 18 fps over first 20 s, then back.
                frac = min(1.0, (t % 40.0) / 20.0)
                fps = 30.0 - 12.0 * frac
            else:
                fps = 24.0 + 6.0 * np.sin(2.0 * np.pi * t / 24.0 + phase)
            t += 1.0 / fps
            if t >= duration:
                break
            times.append(t)
        return np.array(times, dtype=np.float64)
    if mode == "vfr_20_30":
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        times = [0.0]
        t = 0.0
        while True:
            fps = 25.0 + 5.0 * np.sin(2.0 * np.pi * t / 22.0 + phase)
            t += 1.0 / fps
            if t >= duration:
                break
            times.append(t)
        return np.array(times, dtype=np.float64)
    raise ValueError(f"Unknown cadence mode: {mode}")


def _apply_burst_drops(
    times: np.ndarray,
    intervals: list[tuple[float, float]],
) -> np.ndarray:
    """Drop all frames whose timestamps fall strictly inside any (start, end) interval."""
    keep = np.ones(len(times), dtype=bool)
    for start, end in intervals:
        keep &= ~((times > start) & (times < end))
    return times[keep]


def _synthesize_base_rgb(
    rng: np.random.Generator,
    t_true: np.ndarray,
    bpm: int | None,
    *,
    noise_sigma: float = 0.25,
    correlated_flicker: bool = False,
) -> np.ndarray:
    """Generate clean (N, 3, 3) skin RGB time series sampled at true capture times."""
    n = len(t_true)
    rgb = np.broadcast_to(BASE_SKIN_RGB[None, None, :] + ROI_STATIC_OFFSETS[None, :, :], (n, 3, 3)).copy()
    if bpm is not None:
        freq_hz = bpm / 60.0
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        phase2 = float(rng.uniform(0.0, 2.0 * np.pi))
        wave = np.sin(2.0 * np.pi * freq_hz * t_true + phase) + 0.15 * np.sin(
            4.0 * np.pi * freq_hz * t_true + phase2
        )
        rgb += wave[:, None, None] * PULSE_VECTOR_RGB[None, None, :]

    noise = rng.normal(0.0, noise_sigma, size=(n, 3, 3))
    if correlated_flicker:
        # Smooth common-mode slow illumination ripple across all 3 ROIs (mimicking room/screen drift)
        # while keeping spatial correlation inside [0.55, 0.85] so downstream gates are genuinely stressed.
        freq_drift = float(rng.uniform(0.85, 2.1))
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        ripple = 0.18 * np.sin(2.0 * np.pi * freq_drift * t_true + phi)
        common = rng.normal(0.0, noise_sigma * 0.6, size=(n, 1, 3))
        # Apply common-mode in a non-pulsatile luminance direction (equal relative R,G,B).
        rgb += ripple[:, None, None] * np.array([0.35, 0.28, 0.22])[None, None, :] + common
    rgb += noise
    return np.clip(rgb, 1.0, 255.0)


def _apply_awb_steps(
    rgb: np.ndarray,
    t_true: np.ndarray,
    steps: list[tuple[float, float, np.ndarray]],
) -> np.ndarray:
    """Apply smooth or abrupt multiplicative AWB gain steps (t_start, ramp_s, gain_rgb)."""
    out = rgb.copy()
    gain = np.ones((len(t_true), 3), dtype=np.float64)
    for t_start, ramp_s, factor in steps:
        if ramp_s <= 1e-6:
            mask = t_true >= t_start
            gain[mask] *= factor[None, :]
        else:
            alpha = np.clip((t_true - t_start) / ramp_s, 0.0, 1.0)
            step_mult = 1.0 + alpha[:, None] * (factor[None, :] - 1.0)
            gain *= step_mult
    out *= gain[:, None, :]
    return np.clip(out, 1.0, 255.0)


def _enforce_strictly_monotonic(times: np.ndarray, min_dt: float = 0.002) -> np.ndarray:
    """Ensure strictly increasing timestamps after adding jitter."""
    out = times.copy()
    for i in range(1, len(out)):
        if out[i] <= out[i - 1] + min_dt:
            out[i] = out[i - 1] + min_dt
    return out


def generate_window(scenario: str, bpm: int | None, seed: int) -> SyntheticWindow:
    """Generate one deterministic SyntheticWindow for (scenario, bpm, seed)."""
    if scenario not in ALL_SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")
    # Deterministic per-(scenario, bpm, seed) RNG independent of call order.
    scenario_idx = ALL_SCENARIOS.index(scenario)
    bpm_key = 0 if bpm is None else int(bpm)
    rng = np.random.default_rng(100_000 * scenario_idx + 1_000 * bpm_key + int(seed))
    meta: dict[str, Any] = {}

    if scenario == "control_30fps":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)

    elif scenario == "vfr_drift_18_30":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "vfr_18_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)

    elif scenario == "vfr_low_steady_20":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_20")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)

    elif scenario == "jitter_periodic":
        base = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        # ±12 ms periodic jitter (USB isochronous / 3:2 pulldown beat at ~2.5 Hz).
        jitter = 0.012 * np.sin(2.0 * np.pi * 2.5 * base + phase)
        t_true = _enforce_strictly_monotonic(base + jitter)
        t_true -= t_true[0]
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)

    elif scenario == "jitter_random":
        base = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        jitter = rng.uniform(-0.010, 0.010, size=len(base))
        t_true = _enforce_strictly_monotonic(base + jitter)
        t_true -= t_true[0]
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)

    elif scenario == "jitter_callback_clock":
        # Sensor samples at steady 30 fps (t_true), but host callback uptime adds
        # 0–25 ms random delivery jitter to reported timestamps (Camera.swift behavior).
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        delivery_delay = rng.uniform(0.0, 0.025, size=len(t_true))
        t_rep = _enforce_strictly_monotonic(t_true + delivery_delay)
        t_rep -= t_rep[0]
        rgb = _synthesize_base_rgb(rng, t_true, bpm)

    elif scenario == "burst_drop_sub_200_500ms":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        # 3 burst drops of 300–480 ms inside [2.5, 17.5] s -> max_gap <= 0.50 s, total ~1.15 s.
        d1 = float(rng.uniform(0.32, 0.48))
        d2 = float(rng.uniform(0.30, 0.46))
        d3 = float(rng.uniform(0.28, 0.44))
        c1 = float(rng.uniform(3.0, 6.0))
        c2 = float(rng.uniform(8.5, 11.5))
        c3 = float(rng.uniform(14.0, 16.8))
        intervals = [(c1, c1 + d1), (c2, c2 + d2), (c3, c3 + d3)]
        t_true = _apply_burst_drops(t_true, intervals)
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)
        meta["drop_intervals"] = intervals

    elif scenario == "burst_drop_severe_600_800ms":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        # 1–2 severe burst drops of 620–800 ms inside [3.0, 16.5] s.
        d1 = float(rng.uniform(0.62, 0.80))
        c1 = float(rng.uniform(4.0, 9.0))
        intervals = [(c1, c1 + d1)]
        if bool(rng.integers(0, 2)):
            d2 = float(rng.uniform(0.62, 0.78))
            c2 = float(rng.uniform(12.0, 16.0))
            intervals.append((c2, c2 + d2))
        t_true = _apply_burst_drops(t_true, intervals)
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)
        meta["drop_intervals"] = intervals

    elif scenario == "color_bt709_to_bt601":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)
        rgb = apply_colorspace_mismatch(rgb, "bt709", "bt601")

    elif scenario == "color_bt601_to_bt709_range":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)
        rgb = apply_colorspace_mismatch(
            rgb, "bt601", "bt709", encode_limited=True, decode_limited=False
        )

    elif scenario == "awb_step_mild_moderate":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        # Slightly elevated realistic ROI sensor noise (0.35) + abrupt 3%–12% R/B gain step.
        rgb = _synthesize_base_rgb(rng, t_true, bpm, noise_sigma=0.35)
        t_step = float(rng.uniform(3.5, 16.5))
        ramp_s = float(rng.uniform(0.0, 0.15))  # 1–5 frames
        mag = float(rng.uniform(0.03, 0.12))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        g_shift = float(rng.uniform(-0.01, 0.01))
        factor = np.array([1.0 + sign * mag, 1.0 + g_shift, 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, ramp_s, factor)])
        meta["awb_step"] = {"t": t_step, "ramp_s": ramp_s, "factor": factor.tolist()}

    elif scenario == "awb_step_severe":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm, noise_sigma=0.35)
        t_step = float(rng.uniform(3.5, 16.5))
        ramp_s = float(rng.uniform(0.0, 0.25))  # 1–8 frames
        mag = float(rng.uniform(0.15, 0.30))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        g_shift = float(rng.uniform(-0.04, 0.04))
        factor = np.array([1.0 + sign * mag, 1.0 + g_shift, 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, ramp_s, factor)])
        meta["awb_step"] = {"t": t_step, "ramp_s": ramp_s, "factor": factor.tolist()}

    elif scenario == "device_composite_usb_iphone":
        # Realistic combined cross-device profile: 20–30 fps VFR + ±8 ms random jitter
        # + BT.709->601 conversion shift + one benign 190 ms hiccup (below 200 ms burst limit).
        base = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "vfr_20_30")
        jitter = rng.uniform(-0.008, 0.008, size=len(base))
        t_true = _enforce_strictly_monotonic(base + jitter)
        t_true -= t_true[0]
        hiccup_start = float(rng.uniform(4.0, 16.0))
        t_true = _apply_burst_drops(t_true, [(hiccup_start, hiccup_start + 0.18)])
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm)
        rgb = apply_colorspace_mismatch(rgb, "bt709", "bt601")

    elif scenario == "neg_awb_step_noise":
        # No cardiac pulse! Realistic skin noise + mild common flicker + 1–3 abrupt AWB steps.
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(
            rng, t_true, None, noise_sigma=0.30, correlated_flicker=True
        )
        n_steps = int(rng.integers(1, 4))
        step_times = sorted(rng.uniform(2.5, 17.5, size=n_steps).tolist())
        steps = []
        for ts in step_times:
            mag = float(rng.uniform(0.03, 0.20))
            sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
            factor = np.array([1.0 + sign * mag, 1.0 + float(rng.uniform(-0.02, 0.02)), 1.0 - sign * mag])
            steps.append((ts, float(rng.uniform(0.0, 0.15)), factor))
        rgb = _apply_awb_steps(rgb, t_true, steps)
        bpm = None

    elif scenario == "neg_burst_drop_corrupted":
        # No cardiac pulse! Correlated noise + severe 450–800 ms burst drops.
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        c1 = float(rng.uniform(3.0, 7.0))
        c2 = float(rng.uniform(11.0, 15.5))
        intervals = [
            (c1, c1 + float(rng.uniform(0.45, 0.80))),
            (c2, c2 + float(rng.uniform(0.45, 0.80))),
        ]
        t_true = _apply_burst_drops(t_true, intervals)
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(
            rng, t_true, None, noise_sigma=0.30, correlated_flicker=True
        )
        bpm = None

    elif scenario == "neg_awb_plus_burst_severe":
        # True pulse simultaneously hit by 400–750 ms burst drops and 8%–22% AWB step.
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        c1 = float(rng.uniform(3.5, 7.5))
        c2 = float(rng.uniform(12.0, 15.5))
        intervals = [
            (c1, c1 + float(rng.uniform(0.42, 0.75))),
            (c2, c2 + float(rng.uniform(0.36, 0.65))),
        ]
        t_true = _apply_burst_drops(t_true, intervals)
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm, noise_sigma=0.35)
        t_step = float(rng.uniform(6.0, 14.0))
        mag = float(rng.uniform(0.08, 0.22))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        factor = np.array([1.0 + sign * mag, 1.0 + float(rng.uniform(-0.02, 0.02)), 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, float(rng.uniform(0.0, 0.15)), factor)])

    else:
        raise AssertionError(f"Unhandled scenario: {scenario}")

    # Slice the 20.0 s window for timestamp pipelines and the first 600 frames for uniform_index.
    win_mask = t_rep < WINDOW_DURATION_S
    times_win = t_rep[win_mask]
    colors_win = rgb[win_mask]
    uniform_win = rgb[:600]
    if len(uniform_win) < 600:
        raise RuntimeError(
            f"Scenario {scenario} produced only {len(uniform_win)} frames (< 600)"
        )

    return SyntheticWindow(
        scenario=scenario,
        true_bpm=bpm,
        seed=seed,
        times=times_win,
        colors=colors_win,
        uniform_colors=uniform_win,
        metadata=meta,
    )


def build_benchmark_dataset(
    scenarios: tuple[str, ...] = ALL_SCENARIOS,
    hr_grid: tuple[int, ...] = HR_GRID,
    seeds_per_hr: int = SEEDS_PER_HR,
) -> list[SyntheticWindow]:
    """Build the full deterministic benchmark dataset (60 windows per scenario)."""
    windows: list[SyntheticWindow] = []
    for scenario in scenarios:
        for bpm in hr_grid:
            for seed in range(seeds_per_hr):
                windows.append(generate_window(scenario, bpm, seed))
    return windows
