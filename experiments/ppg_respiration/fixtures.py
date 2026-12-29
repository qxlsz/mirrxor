"""Synthetic belt-aligned multimodal fixture generator (facial RGB + torso motion + belt).

Generates deterministic 60 s synthetic belt-aligned trials for all 10 predeclared
scenarios in `protocol.SCENARIO_ORDER`:
  - 50 Hz respiratory belt waveform scored via `experiments.respiration.belt_adapter`
    (`extract_belt_window_reference`, `60 * (N - 1) / (t_last - t_first)`)
  - 30 fps facial skin RGB trace with physically grounded cardiac pulse + dicrotic
    notch, RIIV, RIAV, continuous-time FM RSA, achromatic/chromatic illumination
    flicker, and realistic sensor noise
  - 15 fps 4-ROI grayscale torso/shoulder/chest/rigid-ref patches compatible with
    `experiments.respiration.estimator.estimate_motion_abstention_hybrid`

Pure Python standard library (Python 3.9+, numpy-free). Synthetic fixtures only.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

try:
    from experiments.respiration.belt_adapter import (
        BeltStreamLog,
        SyncFitResult,
        extract_belt_window_reference,
    )
    from experiments.respiration.synthetic_eval import (
        _clothing_texture,
        _generate_speech_waveform,
    )
except ImportError:
    import sys
    from pathlib import Path

    _REPO_ROOT = Path(__file__).resolve().parents[2]
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from experiments.respiration.belt_adapter import (
        BeltStreamLog,
        SyncFitResult,
        extract_belt_window_reference,
    )
    from experiments.respiration.synthetic_eval import (
        _clothing_texture,
        _generate_speech_waveform,
    )

try:
    from .protocol import BELT_HZ, MOTION_FPS, VIDEO_RGB_FPS, WINDOW_DURATION_S
except ImportError:
    from protocol import BELT_HZ, MOTION_FPS, VIDEO_RGB_FPS, WINDOW_DURATION_S  # type: ignore[no-redef]


@dataclass(frozen=True)
class BeltAlignedTrialFixture:
    """One synthetic 60 s belt-aligned multimodal trial."""

    scenario: str
    seed: int
    trial_idx: int
    true_rr_bpm: float
    belt_reference_bpm: float
    belt_breath_count: int
    hr_bpm: float
    decoy_or_artifact_bpm: Optional[float]
    is_decoy_or_artifact: bool
    rgb_timestamps_s: Tuple[float, ...]
    rgb_series: Tuple[Tuple[float, float, float], ...]
    motion_timestamps_s: Tuple[float, ...]
    left_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]
    right_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]
    ref_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]
    chest_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]


def _render_patch_illuminated(
    displacement_px: float,
    illumination_scale: float,
    rng: random.Random,
    rows: int = 16,
    cols: int = 2,
    noise_sigma: float = 0.25,
) -> Tuple[Tuple[float, ...], ...]:
    """Render a synthetic 2D grayscale patch shifted by displacement_px and scaled by light."""
    patch: List[Tuple[float, ...]] = []
    for r in range(rows):
        y_src = r + displacement_px
        row_vals: List[float] = []
        for c in range(cols):
            val = _clothing_texture(y_src, c) * illumination_scale + rng.gauss(0.0, noise_sigma)
            row_vals.append(max(0.0, min(255.0, val)))
        patch.append(tuple(row_vals))
    return tuple(patch)


def _lag_series(values: Sequence[float], lag_frames: int) -> List[float]:
    if lag_frames <= 0:
        return list(values)
    n = len(values)
    return [values[0] if i < lag_frames else values[i - lag_frames] for i in range(n)]


def _resp_unit_wave(timestamps_s: Sequence[float], rr_bpm: float, phase: float) -> List[float]:
    """Smooth realistic resting respiratory waveform normalized to [-1, 1]."""
    omega = 2.0 * math.pi * (rr_bpm / 60.0)
    # Mild physiological inspiratory/expiratory asymmetry (~42%/58%) via small 2nd harmonic
    return [
        (math.sin(omega * t + phase) + 0.12 * math.sin(2.0 * (omega * t + phase) - 0.4)) / 1.08
        for t in timestamps_s
    ]


def _compute_belt_reference(
    belt_ts: Sequence[float],
    belt_force: Sequence[float],
    duration_s: float,
) -> Tuple[float, int]:
    """Score belt force waveform using 08b9e43 belt_adapter onset-rate pipeline."""
    belt_log = BeltStreamLog(
        clock_domain="synthetic_aligned_belt",
        nominal_hz=BELT_HZ,
        sample_timestamps_s=tuple(belt_ts),
        force_values=tuple(belt_force),
        sync_events_s=(),
    )
    sync_fit = SyncFitResult(
        method="synthetic_exact_aligned",
        valid=True,
        belt_origin_s=0.0,
        intercept_s=0.0,
        slope=1.0,
        drift_ppm=0.0,
        bracket_video_start_s=0.0,
        bracket_video_end_s=duration_s,
    )
    win_ref = extract_belt_window_reference(
        belt=belt_log,
        sync_fit=sync_fit,
        window_index=0,
        start_s=0.0,
        end_s=duration_s,
        enforce_gates=True,
    )
    if not win_ref.valid or win_ref.reference_bpm is None:
        raise RuntimeError(f"Synthetic belt fixture failed belt QC: {win_ref.reasons}")
    return float(win_ref.reference_bpm), int(win_ref.breath_count)


def _synthesize_facial_rgb(
    timestamps_s: Sequence[float],
    rr_bpm: float,
    resp_phase: float,
    hr_bpm: float,
    rng: random.Random,
    *,
    pulse_ac_green: float = 0.0065,
    riiv_depth: float = 0.0032,
    riav_depth: float = 0.24,
    rsa_depth_frac: float = 0.048,
    rgb_noise_sigma: float = 0.08,
    achrom_flicker_bpm: Optional[float] = None,
    achrom_flicker_amp: float = 0.0,
    chrom_flicker_bpm: Optional[float] = None,
    chrom_flicker_rgb: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    exposure_gain_mod_amp: float = 0.0,
    flicker_phase: float = 0.0,
) -> Tuple[Tuple[float, float, float], ...]:
    """Synthesize 30 fps facial skin RGB ROI with physical rPPG + illumination optics."""
    n = len(timestamps_s)
    dt = (timestamps_s[-1] - timestamps_s[0]) / max(1, n - 1)
    omega_r = 2.0 * math.pi * (rr_bpm / 60.0)

    # Skin mean baseline (realistic warm Caucasian/medium tone in 8-bit RGB)
    c0_r, c0_g, c0_b = 185.0, 138.0, 112.0
    # Hemoglobin optical absorption weights across R, G, B
    w_ac_r, w_ac_g, w_ac_b = 0.35, 1.00, 0.55
    w_riiv_r, w_riiv_g, w_riiv_b = 0.45, 1.00, 0.60

    # Small physiological phase offsets between belt expansion and facial vascular cues
    riiv_lag = rng.uniform(0.10, 0.35)
    riav_lag = rng.uniform(0.15, 0.45)
    rsa_lag = rng.uniform(-0.20, 0.20)
    cardiac_phase = rng.uniform(0.0, 2.0 * math.pi)
    slow_drift_phase = rng.uniform(0.0, 2.0 * math.pi)

    out: List[Tuple[float, float, float]] = []
    for t in timestamps_s:
        r_riiv = math.sin(omega_r * t + resp_phase - riiv_lag)
        r_riav = math.sin(omega_r * t + resp_phase - riav_lag)
        r_rsa = math.sin(omega_r * t + resp_phase - rsa_lag)

        # Continuous-time FM cardiac phase integration for exact RSA
        inst_hr_hz = (hr_bpm / 60.0) * (1.0 + rsa_depth_frac * r_rsa)
        cardiac_phase += 2.0 * math.pi * inst_hr_hz * dt

        # Realistic PPG pulse shape (fundamental + dicrotic 2nd harmonic)
        pulse_shape = (
            math.sin(cardiac_phase) + 0.32 * math.sin(2.0 * cardiac_phase - 0.85)
        ) / 1.15

        # Respiratory-induced amplitude modulation (RIAV)
        amp_mod = pulse_ac_green * (1.0 + riav_depth * r_riav)

        # Optional multiplicative auto-exposure gain flicker at flicker frequency
        if chrom_flicker_bpm is not None and exposure_gain_mod_amp > 0.0:
            wf_c = 2.0 * math.pi * (chrom_flicker_bpm / 60.0)
            amp_mod *= 1.0 + exposure_gain_mod_amp * math.sin(wf_c * t + flicker_phase)

        # Very slow non-respiratory vasomotor/Mayer drift (~0.04 Hz, outside 0.10-0.50 Hz)
        slow_drift = 0.0020 * math.sin(2.0 * math.pi * 0.04 * t + slow_drift_phase)

        # Illumination multiplier L_c(t)
        l_r = 1.0
        l_g = 1.0
        l_b = 1.0
        if achrom_flicker_bpm is not None and achrom_flicker_amp != 0.0:
            wf_a = 2.0 * math.pi * (achrom_flicker_bpm / 60.0)
            da = achrom_flicker_amp * math.sin(wf_a * t + flicker_phase)
            l_r += da
            l_g += da
            l_b += da
        if chrom_flicker_bpm is not None:
            wf_c = 2.0 * math.pi * (chrom_flicker_bpm / 60.0)
            sc = math.sin(wf_c * t + flicker_phase)
            l_r += chrom_flicker_rgb[0] * sc
            l_g += chrom_flicker_rgb[1] * sc
            l_b += chrom_flicker_rgb[2] * sc

        # Combine baseline + RIIV + cardiac AC + slow drift + sensor noise
        riiv_sig = -riiv_depth * r_riiv
        val_r = c0_r * l_r * (1.0 + slow_drift + w_riiv_r * riiv_sig + w_ac_r * amp_mod * pulse_shape)
        val_g = c0_g * l_g * (1.0 + slow_drift + w_riiv_g * riiv_sig + w_ac_g * amp_mod * pulse_shape)
        val_b = c0_b * l_b * (1.0 + slow_drift + w_riiv_b * riiv_sig + w_ac_b * amp_mod * pulse_shape)

        val_r += rng.gauss(0.0, rgb_noise_sigma)
        val_g += rng.gauss(0.0, rgb_noise_sigma)
        val_b += rng.gauss(0.0, rgb_noise_sigma)
        out.append(
            (
                max(1.0, min(255.0, val_r)),
                max(1.0, min(255.0, val_g)),
                max(1.0, min(255.0, val_b)),
            )
        )
    return tuple(out)


def generate_trial_fixture(
    scenario: str,
    trial_idx: int,
    seed: int,
) -> BeltAlignedTrialFixture:
    """Generate one deterministic 60 s belt-aligned synthetic trial."""
    rng = random.Random(seed)
    duration_s = WINDOW_DURATION_S

    n_rgb = int(round(duration_s * VIDEO_RGB_FPS)) + 1
    rgb_ts = tuple(i / VIDEO_RGB_FPS for i in range(n_rgb))

    n_mot = int(round(duration_s * MOTION_FPS)) + 1
    mot_ts = tuple(i / MOTION_FPS for i in range(n_mot))

    n_belt = int(round(duration_s * BELT_HZ)) + 1
    belt_ts = tuple(i / BELT_HZ for i in range(n_belt))

    resp_phase = rng.uniform(0.0, 2.0 * math.pi)
    sway = [0.03 * math.sin(2.0 * math.pi * 0.05 * t + 0.3) for t in mot_ts]
    chest_lag_frames = rng.randint(1, 2)

    # Defaults (overridden per scenario)
    hr_bpm = rng.uniform(62.0, 86.0)
    decoy_bpm: Optional[float] = None
    is_decoy = False
    pulse_ac_green = 0.0065
    riiv_depth = 0.0032
    riav_depth = 0.24
    rsa_depth_frac = 0.048
    rgb_noise_sigma = 0.08
    achrom_bpm: Optional[float] = None
    achrom_amp = 0.0
    chrom_bpm: Optional[float] = None
    chrom_rgb = (0.0, 0.0, 0.0)
    exp_gain_amp = 0.0
    flicker_phase = rng.uniform(0.0, 2.0 * math.pi)
    patch_illum_scales = [1.0] * n_mot

    if scenario == "clean_resting_8_24_bpm":
        # Stratify across slow (8-12), mid (12-18), fast (18-24) on every seed
        bands = [(8.2, 11.5), (12.0, 15.5), (16.0, 19.5), (20.0, 23.8)]
        lo, hi = bands[trial_idx % len(bands)]
        true_rr = rng.uniform(lo, hi)
        amp_px = rng.uniform(0.30, 0.42)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        c_scale = rng.uniform(1.05, 1.25)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [c_scale * r + s for r, s in zip(chest_m, sway)]

    elif scenario == "whole_torso_sway_heave_decoy":
        is_decoy = True
        true_rr = rng.uniform(9.2, 10.8) if trial_idx % 2 == 0 else rng.uniform(20.5, 22.8)
        decoy_bpm = round(rng.uniform(14.0, 17.5), 2)
        resp_m = [0.10 * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        heave = [
            0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + flicker_phase)
            for t in mot_ts
        ]
        disp_l = [r + s + h for r, s, h in zip(resp_m, sway, heave)]
        disp_r = [0.96 * r + s + h for r, s, h in zip(resp_m, sway, heave)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.92 * h for r, s, h in zip(chest_m, sway, heave)]
        # Realistic mild achromatic facial lighting leakage from torso sway
        achrom_bpm = decoy_bpm
        achrom_amp = 0.0022

    elif scenario == "symmetric_shoulder_shrug_decoy":
        is_decoy = True
        true_rr = rng.uniform(9.2, 10.8) if trial_idx % 2 == 0 else rng.uniform(20.5, 22.8)
        resp_m = [0.10 * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        if trial_idx % 2 == 0:
            # Smooth matched-amplitude isolated shoulder bob (2bd6e83 3-ROI limit)
            decoy_bpm = round(rng.uniform(14.0, 17.5), 2)
            shrug = [
                0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + flicker_phase)
                for t in mot_ts
            ]
        else:
            # Sawtooth speech-mimic shoulder shrug (2bd6e83 3-ROI limit)
            shrug_ibi = rng.uniform(3.6, 4.25)  # ~14.1-16.7 bpm
            shrug, shrug_bpm = _generate_speech_waveform(mot_ts, rng, shrug_ibi, amp_px=0.38)
            decoy_bpm = round(shrug_bpm, 2)
        disp_l = [r + s + b for r, s, b in zip(resp_m, sway, shrug)]
        disp_r = [0.95 * r + s + b for r, s, b in zip(resp_m, sway, shrug)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s + 0.10 * b for r, s, b in zip(chest_m, sway, shrug)]
        achrom_bpm = decoy_bpm
        achrom_amp = 0.0014

    elif scenario == "screen_flicker_025hz_achromatic":
        is_decoy = True
        true_rr = rng.uniform(9.2, 11.2) if trial_idx % 2 == 0 else rng.uniform(19.8, 22.5)
        decoy_bpm = round(rng.uniform(14.5, 15.5), 2)  # Centered at 0.25 Hz (15.0 bpm)
        amp_px = rng.uniform(0.32, 0.40)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s for r, s in zip(chest_m, sway)]
        achrom_bpm = decoy_bpm
        achrom_amp = 0.011  # 1.1% uniform ambient luminance flicker at 0.25 Hz
        patch_illum_scales = [
            1.0 + achrom_amp * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + flicker_phase)
            for t in mot_ts
        ]

    elif scenario == "screen_flicker_025hz_chromatic":
        is_decoy = True
        true_rr = rng.uniform(9.2, 11.2) if trial_idx % 2 == 0 else rng.uniform(19.8, 22.5)
        decoy_bpm = round(rng.uniform(14.5, 15.5), 2)  # Centered at 0.25 Hz (15.0 bpm)
        amp_px = rng.uniform(0.32, 0.40)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s for r, s in zip(chest_m, sway)]
        # Strong RGB-imbalanced screen color flicker + auto-exposure gain modulation at 0.25 Hz
        chrom_bpm = decoy_bpm
        chrom_rgb = (0.006, 0.016, -0.010)
        exp_gain_amp = 0.52  # Exposure/AGC gain modulation corrupting pulse amplitude envelope
        patch_illum_scales = [
            1.0 + 0.008 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + flicker_phase)
            for t in mot_ts
        ]

    elif scenario == "low_snr_facial_pulse":
        true_rr = rng.uniform(10.0, 22.0)
        amp_px = rng.uniform(0.32, 0.40)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s for r, s in zip(chest_m, sway)]
        # Attenuated pulse AC + high low-light/codec RGB noise (< 0 dB cardiac POS SNR)
        pulse_ac_green = rng.uniform(0.0012, 0.0018)
        riiv_depth = 0.0006
        rgb_noise_sigma = rng.uniform(1.8, 2.5)

    elif scenario == "suppressed_rsa_clean_breathing":
        true_rr = rng.uniform(8.8, 22.8)
        amp_px = rng.uniform(0.32, 0.40)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s for r, s in zip(chest_m, sway)]
        # Physiologically suppressed RSA (<= 2 ms IBI swing); RIIV & RIAV remain intact
        rsa_depth_frac = rng.uniform(0.0015, 0.0030)

    elif scenario == "cardiac_harmonic_aliasing_bradycardia":
        is_decoy = True
        hr_bpm = rng.uniform(40.5, 45.5)  # Resting bradycardia: beat Nyquist = 20.25-22.75 bpm
        true_rr = rng.uniform(23.5, 25.5)  # Exceeds beat Nyquist -> folds to HR - RR in [15.5, 22.0]
        decoy_bpm = round(hr_bpm - true_rr, 2)  # Exact physical beat-Nyquist alias frequency
        amp_px = rng.uniform(0.30, 0.40)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s for r, s in zip(chest_m, sway)]
        # Strong cardiac AC relative to RIIV so AM lower sideband HR - RR also challenges RIIV
        pulse_ac_green = 0.0095
        riiv_depth = 0.0020
        riav_depth = 0.30
        rsa_depth_frac = 0.055

    elif scenario == "low_snr_pulse_plus_torso_decoy":
        is_decoy = True
        true_rr = rng.uniform(9.2, 10.8) if trial_idx % 2 == 0 else rng.uniform(20.5, 22.8)
        decoy_bpm = round(rng.uniform(14.5, 17.5), 2)
        resp_m = [0.10 * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        heave = [
            0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + flicker_phase)
            for t in mot_ts
        ]
        disp_l = [r + s + h for r, s, h in zip(resp_m, sway, heave)]
        disp_r = [0.96 * r + s + h for r, s, h in zip(resp_m, sway, heave)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.92 * h for r, s, h in zip(chest_m, sway, heave)]
        pulse_ac_green = rng.uniform(0.0012, 0.0018)
        riiv_depth = 0.0006
        rgb_noise_sigma = rng.uniform(1.8, 2.5)

    elif scenario == "shared_sway_chromatic_lighting_limit":
        is_decoy = True
        true_rr = rng.uniform(9.2, 10.8) if trial_idx % 2 == 0 else rng.uniform(20.5, 22.8)
        decoy_bpm = round(rng.uniform(14.5, 17.5), 2)
        resp_m = [0.10 * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        heave = [
            0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + flicker_phase)
            for t in mot_ts
        ]
        disp_l = [r + s + h for r, s, h in zip(resp_m, sway, heave)]
        disp_r = [0.96 * r + s + h for r, s, h in zip(resp_m, sway, heave)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.92 * h for r, s, h in zip(chest_m, sway, heave)]
        # Sway toward/away from colored monitor co-modulates chromatic RGB & exposure at identical frequency
        chrom_bpm = decoy_bpm
        chrom_rgb = (0.006, 0.016, -0.010)
        exp_gain_amp = 0.55

    else:
        raise ValueError(f"Unknown scenario: {scenario}")

    # Synthesize 50 Hz respiratory belt force waveform synced to true breathing
    belt_wave = _resp_unit_wave(belt_ts, true_rr, resp_phase)
    belt_force = [5.0 + 1.8 * v + rng.gauss(0.0, 0.03) for v in belt_wave]
    belt_ref_bpm, belt_breaths = _compute_belt_reference(belt_ts, belt_force, duration_s)

    # Synthesize 30 fps facial skin RGB ROI trace
    rgb_series = _synthesize_facial_rgb(
        rgb_ts,
        rr_bpm=true_rr,
        resp_phase=resp_phase,
        hr_bpm=hr_bpm,
        rng=rng,
        pulse_ac_green=pulse_ac_green,
        riiv_depth=riiv_depth,
        riav_depth=riav_depth,
        rsa_depth_frac=rsa_depth_frac,
        rgb_noise_sigma=rgb_noise_sigma,
        achrom_flicker_bpm=achrom_bpm,
        achrom_flicker_amp=achrom_amp,
        chrom_flicker_bpm=chrom_bpm,
        chrom_flicker_rgb=chrom_rgb,
        exposure_gain_mod_amp=exp_gain_amp,
        flicker_phase=flicker_phase,
    )

    # Render 15 fps 4-ROI optical motion patches
    left_frames = tuple(
        _render_patch_illuminated(d, illum, rng) for d, illum in zip(disp_l, patch_illum_scales)
    )
    right_frames = tuple(
        _render_patch_illuminated(d, illum, rng) for d, illum in zip(disp_r, patch_illum_scales)
    )
    ref_frames = tuple(
        _render_patch_illuminated(d, illum, rng) for d, illum in zip(disp_ref, patch_illum_scales)
    )
    chest_frames = tuple(
        _render_patch_illuminated(d, illum, rng) for d, illum in zip(disp_chest, patch_illum_scales)
    )

    return BeltAlignedTrialFixture(
        scenario=scenario,
        seed=seed,
        trial_idx=trial_idx,
        true_rr_bpm=round(true_rr, 2),
        belt_reference_bpm=round(belt_ref_bpm, 2),
        belt_breath_count=belt_breaths,
        hr_bpm=round(hr_bpm, 2),
        decoy_or_artifact_bpm=decoy_bpm,
        is_decoy_or_artifact=is_decoy,
        rgb_timestamps_s=rgb_ts,
        rgb_series=rgb_series,
        motion_timestamps_s=mot_ts,
        left_frames=left_frames,
        right_frames=right_frames,
        ref_frames=ref_frames,
        chest_frames=chest_frames,
    )
