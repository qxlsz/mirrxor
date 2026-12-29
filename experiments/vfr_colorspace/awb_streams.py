"""Expanded deterministic synthetic stress matrix for smoothed AWB step guards.

Implements all 20 scenarios locked in AWB_GUARD_PROTOCOL.md (60 windows each =
1,200 windows per pipeline) strictly offline with order-independent RNG seeds.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from .boundary_probes import _low_snr_skin_rgb
from .preprocessing import apply_colorspace_mismatch
from .streams import (
    HR_GRID,
    SEEDS_PER_HR,
    STREAM_DURATION_S,
    WINDOW_DURATION_S,
    SyntheticWindow,
    _apply_awb_steps,
    _enforce_strictly_monotonic,
    _generate_vfr_timestamps,
    _synthesize_base_rgb,
)

HUNTING_NOPULSE_SCENARIOS = (
    "hunt_nopulse_b4_fast",
    "hunt_nopulse_ramped",
    "hunt_nopulse_wideband",
    "vfr_plus_awb_hunting_nopulse",
)

NOISY_CLEAN_TARGET_SCENARIOS = (
    "noise_clean_sigma_065",
    "noise_clean_sigma_085",
    "noise_clean_sigma_100",
)

NOISY_CLEAN_ALL_SCENARIOS = (
    "noise_clean_sigma_050",
    "noise_clean_sigma_065",
    "noise_clean_sigma_085",
    "noise_clean_sigma_100",
    "noise_clean_sigma_150",
    "low_snr_vfr_clean",
)

FLUSH_CONTROL_SCENARIOS = (
    "flush_slow_perfusion",
    "flush_fast_ambient_ramp",
)

AWB_STRESS_SCENARIOS = (
    # Family A: Periodic AWB hunting
    "hunt_nopulse_b4_fast",
    "hunt_nopulse_ramped",
    "hunt_nopulse_wideband",
    "hunt_with_pulse_decoy",
    # Family B: Single AWB steps (3-20%)
    "single_awb_mild_3_8_pulse",
    "single_awb_severe_10_20_pulse",
    "single_awb_edge_margin",
    "single_awb_nopulse_3_20",
    # Family C: Slow genuine skin perfusion / flushing trends
    "flush_slow_perfusion",
    "flush_fast_ambient_ramp",
    # Family D: White noise clean pulse (sigma = 0.5-1.5)
    "noise_clean_sigma_050",
    "noise_clean_sigma_065",
    "noise_clean_sigma_085",
    "noise_clean_sigma_100",
    "noise_clean_sigma_150",
    # Family E: Low-SNR & VFR + AWB composite
    "low_snr_vfr_clean",
    "vfr_plus_awb_hunting_nopulse",
    "vfr_plus_awb_step_pulse",
    # Family F: Clean & single-ROI controls
    "control_clean_30fps",
    "single_roi_glitch_clean",
)


def _trapezoid_wave(
    t: np.ndarray, freq_hz: float, phi: float, ramp_s: float
) -> np.ndarray:
    """Periodic [-1, +1] square/trapezoid wave with linear ramp transitions of duration ramp_s."""
    if ramp_s <= 1e-6:
        return np.where(np.sin(2.0 * np.pi * freq_hz * t + phi) >= 0.0, 1.0, -1.0)
    u = (freq_hz * t + phi / (2.0 * np.pi)) % 1.0
    tr = min(0.24, ramp_s * freq_hz)
    out = np.empty_like(u)
    m1 = u < tr
    m2 = (u >= tr) & (u < 0.5)
    m3 = (u >= 0.5) & (u < 0.5 + tr)
    m4 = u >= 0.5 + tr
    out[m1] = -1.0 + 2.0 * (u[m1] / tr)
    out[m2] = 1.0
    out[m3] = 1.0 - 2.0 * ((u[m3] - 0.5) / tr)
    out[m4] = -1.0
    return out


def _apply_periodic_hunting(
    rgb: np.ndarray,
    t_true: np.ndarray,
    hunt_hz: float,
    mag: float,
    phi: float,
    ramp_s: float,
) -> np.ndarray:
    """Apply periodic opposite R/B color-temperature AWB hunting."""
    wave = _trapezoid_wave(t_true, hunt_hz, phi, ramp_s)
    gain = np.column_stack([1.0 + mag * wave, np.ones_like(wave), 1.0 - mag * wave])
    return np.clip(rgb * gain[:, None, :], 1.0, 255.0)


def generate_awb_window(scenario: str, bpm: int | None, seed: int) -> SyntheticWindow:
    """Generate one deterministic SyntheticWindow for the AWB guard stress matrix."""
    if scenario not in AWB_STRESS_SCENARIOS:
        raise ValueError(f"Unknown AWB stress scenario: {scenario}")
    idx = AWB_STRESS_SCENARIOS.index(scenario)
    bpm_key = 0 if bpm is None else int(bpm)
    rng = np.random.default_rng(9_000_000 + 100_000 * idx + 1_000 * bpm_key + int(seed))
    meta: dict[str, Any] = {}

    if scenario == "hunt_nopulse_b4_fast":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, None, pulse_scale=0.0, noise_sigma=0.45, roi_drift_amp=3.0
        )
        hunt_hz = float(rng.uniform(1.15, 1.75))
        mag = float(rng.uniform(0.025, 0.055))
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        rgb = _apply_periodic_hunting(rgb, t_true, hunt_hz, mag, phi, ramp_s=0.0)
        meta.update(hunt_hz=hunt_hz, mag=mag, ramp_s=0.0)
        bpm = None

    elif scenario == "hunt_nopulse_ramped":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, None, pulse_scale=0.0, noise_sigma=0.45, roi_drift_amp=3.0
        )
        hunt_hz = float(rng.uniform(1.00, 1.80))
        mag = float(rng.uniform(0.025, 0.060))
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        ramp_s = float(rng.uniform(2.0 / 30.0, 4.0 / 30.0))  # 2-4 frame smooth ramp
        rgb = _apply_periodic_hunting(rgb, t_true, hunt_hz, mag, phi, ramp_s=ramp_s)
        meta.update(hunt_hz=hunt_hz, mag=mag, ramp_s=ramp_s)
        bpm = None

    elif scenario == "hunt_nopulse_wideband":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, None, pulse_scale=0.0, noise_sigma=0.50, roi_drift_amp=3.0
        )
        if bool(rng.integers(0, 2)):
            hunt_hz = float(rng.uniform(0.75, 1.15))
        else:
            hunt_hz = float(rng.uniform(1.75, 2.30))
        mag = float(rng.uniform(0.025, 0.060))
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        ramp_s = float(rng.uniform(0.0, 3.0 / 30.0))
        rgb = _apply_periodic_hunting(rgb, t_true, hunt_hz, mag, phi, ramp_s=ramp_s)
        meta.update(hunt_hz=hunt_hz, mag=mag, ramp_s=ramp_s)
        bpm = None

    elif scenario == "hunt_with_pulse_decoy":
        assert bpm is not None
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=0.80, noise_sigma=0.40, roi_drift_amp=2.8
        )
        # Pick decoy hunting frequency >= 20 BPM away from true_bpm inside [66, 132] BPM.
        candidates = [f for f in (66, 78, 92, 106, 120, 132) if abs(f - bpm) >= 20]
        decoy_bpm = float(rng.choice(candidates))
        hunt_hz = decoy_bpm / 60.0
        mag = float(rng.uniform(0.030, 0.060))
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        ramp_s = float(rng.uniform(0.0, 3.0 / 30.0))
        rgb = _apply_periodic_hunting(rgb, t_true, hunt_hz, mag, phi, ramp_s=ramp_s)
        meta.update(decoy_bpm=decoy_bpm, mag=mag, ramp_s=ramp_s)

    elif scenario == "single_awb_mild_3_8_pulse":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=0.70, noise_sigma=0.35, roi_drift_amp=2.8
        )
        t_step = float(rng.uniform(3.5, 16.5))
        mag = float(rng.uniform(0.03, 0.08))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        ramp_s = float(rng.uniform(0.0, 5.0 / 30.0))
        factor = np.array([1.0 + sign * mag, 1.0, 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, ramp_s, factor)])
        meta.update(t_step=t_step, mag=mag, ramp_s=ramp_s)

    elif scenario == "single_awb_severe_10_20_pulse":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=0.70, noise_sigma=0.35, roi_drift_amp=2.8
        )
        t_step = float(rng.uniform(3.5, 16.5))
        mag = float(rng.uniform(0.10, 0.20))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        g_shift = float(rng.uniform(-0.04, 0.04))
        ramp_s = float(rng.uniform(0.0, 8.0 / 30.0))
        factor = np.array([1.0 + sign * mag, 1.0 + g_shift, 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, ramp_s, factor)])
        meta.update(t_step=t_step, mag=mag, ramp_s=ramp_s)

    elif scenario == "single_awb_edge_margin":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=0.70, noise_sigma=0.35, roi_drift_amp=2.5
        )
        if bool(rng.integers(0, 2)):
            t_step = float(rng.uniform(0.15, 0.70))
        else:
            t_step = float(rng.uniform(19.30, 19.85))
        mag = float(rng.uniform(0.05, 0.15))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        ramp_s = float(rng.uniform(0.0, 3.0 / 30.0))
        factor = np.array([1.0 + sign * mag, 1.0, 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, ramp_s, factor)])
        meta.update(t_step=t_step, mag=mag, ramp_s=ramp_s)

    elif scenario == "single_awb_nopulse_3_20":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(
            rng, t_true, None, noise_sigma=0.35, correlated_flicker=True
        )
        # Add realistic per-ROI slow drift so common remains in [0.45, 0.90].
        for r in range(3):
            f_d = float(rng.uniform(0.08, 0.25))
            phi_d = float(rng.uniform(0.0, 2.0 * np.pi))
            rgb[:, r, :] += (
                2.5 * np.sin(2.0 * np.pi * f_d * t_true + phi_d)[:, None]
                * np.array([1.2, 1.0, 0.85])[None, :]
            )
        t_step = float(rng.uniform(3.0, 17.0))
        mag = float(rng.uniform(0.03, 0.20))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        ramp_s = float(rng.uniform(0.0, 5.0 / 30.0))
        factor = np.array([1.0 + sign * mag, 1.0 + float(rng.uniform(-0.02, 0.02)), 1.0 - sign * mag])
        rgb = _apply_awb_steps(rgb, t_true, [(t_step, ramp_s, factor)])
        bpm = None

    elif scenario == "flush_slow_perfusion":
        # Genuine slow physiological skin flushing / hemoglobin perfusion over 8-16 s.
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=1.0, noise_sigma=0.35, roi_drift_amp=1.5
        )
        t0 = float(rng.uniform(1.5, 6.0))
        dur = float(rng.uniform(8.0, 16.0))
        alpha = np.clip((t_true - t0) / dur, 0.0, 1.0)
        # Smooth raised-cosine perfusion profile (continuous derivative).
        prof = 0.5 * (1.0 - np.cos(np.pi * alpha))
        flush_g = float(rng.uniform(0.04, 0.08))
        # Cheeks flush stronger than forehead; hemoglobin reduces G much more than R.
        roi_w = np.array([0.60, 1.15, 1.20], dtype=np.float64)
        ch_shift = np.array([-0.20 * flush_g, -1.0 * flush_g, -0.55 * flush_g], dtype=np.float64)
        gain = 1.0 + prof[:, None, None] * roi_w[None, :, None] * ch_shift[None, None, :]
        rgb = np.clip(rgb * gain, 1.0, 255.0)
        meta.update(t0=t0, dur=dur, flush_g=flush_g)

    elif scenario == "flush_fast_ambient_ramp":
        # Faster smooth ambient/blush color-temperature ramp: 5-10% R/B over 1.8-3.5 s.
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=1.0, noise_sigma=0.40, roi_drift_amp=1.8
        )
        t0 = float(rng.uniform(3.0, 13.0))
        dur = float(rng.uniform(1.8, 3.5))
        alpha = np.clip((t_true - t0) / dur, 0.0, 1.0)
        prof = 0.5 * (1.0 - np.cos(np.pi * alpha))
        mag = float(rng.uniform(0.05, 0.10))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        gain = np.column_stack(
            [1.0 + sign * mag * prof, np.ones_like(prof), 1.0 - sign * mag * prof]
        )
        rgb = np.clip(rgb * gain[:, None, :], 1.0, 255.0)
        meta.update(t0=t0, dur=dur, mag=mag)

    elif scenario.startswith("noise_clean_sigma_"):
        sigma_map = {
            "noise_clean_sigma_050": 0.50,
            "noise_clean_sigma_065": 0.65,
            "noise_clean_sigma_085": 0.85,
            "noise_clean_sigma_100": 1.00,
            "noise_clean_sigma_150": 1.50,
        }
        sigma = sigma_map[scenario]
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm, noise_sigma=sigma)
        meta["noise_sigma"] = sigma

    elif scenario == "low_snr_vfr_clean":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "vfr_18_30")
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(rng, t_true, bpm, pulse_scale=0.55, noise_sigma=0.65)

    elif scenario == "vfr_plus_awb_hunting_nopulse":
        base = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "vfr_18_30")
        jitter = rng.uniform(-0.010, 0.010, size=len(base))
        t_true = _enforce_strictly_monotonic(base + jitter)
        t_true -= t_true[0]
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, None, pulse_scale=0.0, noise_sigma=0.45, roi_drift_amp=3.0
        )
        hunt_hz = float(rng.uniform(1.10, 1.75))
        mag = float(rng.uniform(0.025, 0.055))
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        ramp_s = float(rng.uniform(0.0, 3.0 / 30.0))
        rgb = _apply_periodic_hunting(rgb, t_true, hunt_hz, mag, phi, ramp_s=ramp_s)
        rgb = apply_colorspace_mismatch(rgb, "bt709", "bt601")
        meta.update(hunt_hz=hunt_hz, mag=mag, ramp_s=ramp_s)
        bpm = None

    elif scenario == "vfr_plus_awb_step_pulse":
        base = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "vfr_18_30")
        jitter = rng.uniform(-0.010, 0.010, size=len(base))
        t_true = _enforce_strictly_monotonic(base + jitter)
        t_true -= t_true[0]
        t_rep = t_true.copy()
        rgb = _low_snr_skin_rgb(
            rng, t_true, bpm, pulse_scale=0.75, noise_sigma=0.40, roi_drift_amp=2.8
        )
        n_steps = int(rng.integers(1, 3))
        step_times = sorted(rng.uniform(3.0, 17.0, size=n_steps).tolist())
        steps = []
        for ts in step_times:
            mag = float(rng.uniform(0.05, 0.15))
            sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
            factor = np.array([1.0 + sign * mag, 1.0, 1.0 - sign * mag])
            steps.append((ts, float(rng.uniform(0.0, 5.0 / 30.0)), factor))
        rgb = _apply_awb_steps(rgb, t_true, steps)
        rgb = apply_colorspace_mismatch(rgb, "bt709", "bt601")
        meta["n_steps"] = n_steps

    elif scenario == "control_clean_30fps":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm, noise_sigma=0.25)

    elif scenario == "single_roi_glitch_clean":
        t_true = _generate_vfr_timestamps(rng, STREAM_DURATION_S, "const_30")
        t_rep = t_true.copy()
        rgb = _synthesize_base_rgb(rng, t_true, bpm, noise_sigma=0.30)
        roi_idx = int(rng.integers(0, 3))
        t_step = float(rng.uniform(3.5, 16.5))
        mag = float(rng.uniform(0.06, 0.12))
        sign = 1.0 if bool(rng.integers(0, 2)) else -1.0
        mask_t = t_true >= t_step
        rgb[mask_t, roi_idx, 0] *= 1.0 + sign * mag
        rgb[mask_t, roi_idx, 2] *= 1.0 - sign * mag
        rgb = np.clip(rgb, 1.0, 255.0)
        meta.update(roi_idx=roi_idx, t_step=t_step, mag=mag)

    else:
        raise AssertionError(f"Unhandled scenario: {scenario}")

    win_mask = t_rep < WINDOW_DURATION_S
    return SyntheticWindow(
        scenario=scenario,
        true_bpm=bpm,
        seed=seed,
        times=t_rep[win_mask],
        colors=rgb[win_mask],
        uniform_colors=rgb[:600],
        metadata=meta,
    )


def build_awb_benchmark_dataset(
    scenarios: tuple[str, ...] = AWB_STRESS_SCENARIOS,
    hr_grid: tuple[int, ...] = HR_GRID,
    seeds_per_hr: int = SEEDS_PER_HR,
) -> list[SyntheticWindow]:
    """Build deterministic AWB guard stress dataset (60 windows/scenario)."""
    windows: list[SyntheticWindow] = []
    for sc in scenarios:
        for bpm in hr_grid:
            for seed in range(seeds_per_hr):
                windows.append(generate_awb_window(sc, bpm, seed))
    return windows
