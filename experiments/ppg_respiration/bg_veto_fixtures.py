"""Synthetic belt-aligned multimodal fixtures with background wall & 3 facial sub-ROIs.

Extends `experiments.ppg_respiration.fixtures` with physically grounded:
  - 30 fps static/spilled background wall RGB ROI (`bg_rgb_series`) across
    0%, 2%, 10%, 30% spill levels and dim/normal/bright static walls
  - 30 fps 3-ROI facial skin RGB traces (`forehead`, `left_cheek`, `right_cheek`)
    whose exact spatial average forms the pooled whole-face `rgb_series`
  - Static uneven lighting + coupled torso sway (0% wall spill, with lateral/yaw
    phase divergence and pitch/overhead specular-gradient subtypes)
  - 0% spill spatially uniform face-only illumination + coupled sway
    (exact camera-only identifiability limit)

Pure Python standard library (Python 3.9+, numpy-free). Synthetic fixtures only.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

try:
    from experiments.respiration.synthetic_eval import _generate_speech_waveform
except ImportError:
    import sys
    from pathlib import Path

    _REPO_ROOT = Path(__file__).resolve().parents[2]
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from experiments.respiration.synthetic_eval import _generate_speech_waveform

try:
    from .bg_veto_protocol import (
        BELT_HZ,
        FACIAL_ROI_NAMES,
        MOTION_FPS,
        VIDEO_RGB_FPS,
        WINDOW_DURATION_S,
    )
    from .fixtures import (
        _compute_belt_reference,
        _lag_series,
        _render_patch_illuminated,
        _resp_unit_wave,
    )
except ImportError:
    from bg_veto_protocol import (  # type: ignore[no-redef]
        BELT_HZ,
        FACIAL_ROI_NAMES,
        MOTION_FPS,
        VIDEO_RGB_FPS,
        WINDOW_DURATION_S,
    )
    from fixtures import (  # type: ignore[no-redef]
        _compute_belt_reference,
        _lag_series,
        _render_patch_illuminated,
        _resp_unit_wave,
    )


@dataclass(frozen=True)
class MultiROIBGTrialFixture:
    """One synthetic 60 s belt-aligned trial with multi-ROI face + background wall."""

    scenario: str
    seed: int
    trial_idx: int
    true_rr_bpm: float
    belt_reference_bpm: float
    belt_breath_count: int
    hr_bpm: float
    decoy_or_artifact_bpm: Optional[float]
    is_decoy_or_artifact: bool
    bg_spill_frac: float
    rgb_timestamps_s: Tuple[float, ...]
    rgb_series: Tuple[Tuple[float, float, float], ...]
    roi_rgb_map: Dict[str, Tuple[Tuple[float, float, float], ...]]
    bg_rgb_series: Tuple[Tuple[float, float, float], ...]
    motion_timestamps_s: Tuple[float, ...]
    left_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]
    right_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]
    ref_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]
    chest_frames: Tuple[Tuple[Tuple[float, ...], ...], ...]


def _synthesize_multi_roi_and_bg(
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
    face_rgb_noise_sigma: float = 0.08,
    roi_dc_scales: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    achrom_flicker_bpm: Optional[float] = None,
    achrom_flicker_amp: float = 0.0,
    chrom_flicker_bpm: Optional[float] = None,
    roi_chrom_rgb: Tuple[
        Tuple[float, float, float],
        Tuple[float, float, float],
        Tuple[float, float, float],
    ] = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
    roi_chrom_phase_offsets: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    roi_exposure_gain_amps: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    flicker_phase: float = 0.0,
    bg_base_brightness: float = 128.0,
    bg_spill_frac: float = 0.0,
    bg_spill_rgb_source: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    bg_noise_sigma: float = 0.18,
) -> Tuple[
    Tuple[Tuple[float, float, float], ...],
    Dict[str, Tuple[Tuple[float, float, float], ...]],
    Tuple[Tuple[float, float, float], ...],
]:
    """Synthesize 3 facial sub-ROIs, their exact spatial mean, and a static/spilled wall ROI."""
    n = len(timestamps_s)
    dt = (timestamps_s[-1] - timestamps_s[0]) / max(1, n - 1)
    omega_r = 2.0 * math.pi * (rr_bpm / 60.0)

    c0_r, c0_g, c0_b = 185.0, 138.0, 112.0
    w_ac_r, w_ac_g, w_ac_b = 0.35, 1.00, 0.55
    w_riiv_r, w_riiv_g, w_riiv_b = 0.45, 1.00, 0.60

    riiv_lag = rng.uniform(0.10, 0.35)
    riav_lag = rng.uniform(0.15, 0.45)
    rsa_lag = rng.uniform(-0.20, 0.20)
    cardiac_phase = rng.uniform(0.0, 2.0 * math.pi)
    slow_drift_phase = rng.uniform(0.0, 2.0 * math.pi)
    bg_drift_phase = rng.uniform(0.0, 2.0 * math.pi)

    # Small realistic anatomical perfusion differences across forehead/left-cheek/right-cheek
    roi_perf_scales = tuple(rng.uniform(0.90, 1.10) for _ in range(3))
    roi_riiv_phase_jitter = tuple(rng.uniform(-0.08, 0.08) for _ in range(3))
    # Sub-ROI noise scales by sqrt(3) so the 3-ROI spatial average has exact face_rgb_noise_sigma
    sub_roi_noise_sigma = face_rgb_noise_sigma * math.sqrt(3.0)

    bg0_r = bg_base_brightness * 1.02
    bg0_g = bg_base_brightness * 1.00
    bg0_b = bg_base_brightness * 0.96

    roi_lists: List[List[Tuple[float, float, float]]] = [[], [], []]
    face_mean_list: List[Tuple[float, float, float]] = []
    bg_list: List[Tuple[float, float, float]] = []

    for t in timestamps_s:
        r_rsa = math.sin(omega_r * t + resp_phase - rsa_lag)
        inst_hr_hz = (hr_bpm / 60.0) * (1.0 + rsa_depth_frac * r_rsa)
        cardiac_phase += 2.0 * math.pi * inst_hr_hz * dt
        pulse_shape = (
            math.sin(cardiac_phase) + 0.32 * math.sin(2.0 * cardiac_phase - 0.85)
        ) / 1.15

        r_riav = math.sin(omega_r * t + resp_phase - riav_lag)
        slow_drift = 0.0020 * math.sin(2.0 * math.pi * 0.04 * t + slow_drift_phase)

        da = 0.0
        if achrom_flicker_bpm is not None and achrom_flicker_amp != 0.0:
            wf_a = 2.0 * math.pi * (achrom_flicker_bpm / 60.0)
            da = achrom_flicker_amp * math.sin(wf_a * t + flicker_phase)

        wf_c = 2.0 * math.pi * (chrom_flicker_bpm / 60.0) if chrom_flicker_bpm is not None else 0.0

        sum_r = 0.0
        sum_g = 0.0
        sum_b = 0.0

        for k in range(3):
            r_riiv_k = math.sin(omega_r * t + resp_phase - riiv_lag + roi_riiv_phase_jitter[k])
            riiv_sig_k = -(riiv_depth * roi_perf_scales[k]) * r_riiv_k
            amp_mod_k = (pulse_ac_green * roi_perf_scales[k]) * (1.0 + riav_depth * r_riav)

            l_r = 1.0 + da
            l_g = 1.0 + da
            l_b = 1.0 + da

            if chrom_flicker_bpm is not None:
                sc_k = math.sin(wf_c * t + flicker_phase + roi_chrom_phase_offsets[k])
                cr, cg, cb = roi_chrom_rgb[k]
                l_r += cr * sc_k
                l_g += cg * sc_k
                l_b += cb * sc_k
                if roi_exposure_gain_amps[k] > 0.0:
                    amp_mod_k *= 1.0 + roi_exposure_gain_amps[k] * sc_k

            dc = roi_dc_scales[k]
            vr = (
                c0_r
                * dc
                * l_r
                * (1.0 + slow_drift + w_riiv_r * riiv_sig_k + w_ac_r * amp_mod_k * pulse_shape)
                + rng.gauss(0.0, sub_roi_noise_sigma)
            )
            vg = (
                c0_g
                * dc
                * l_g
                * (1.0 + slow_drift + w_riiv_g * riiv_sig_k + w_ac_g * amp_mod_k * pulse_shape)
                + rng.gauss(0.0, sub_roi_noise_sigma)
            )
            vb = (
                c0_b
                * dc
                * l_b
                * (1.0 + slow_drift + w_riiv_b * riiv_sig_k + w_ac_b * amp_mod_k * pulse_shape)
                + rng.gauss(0.0, sub_roi_noise_sigma)
            )
            pix = (
                max(1.0, min(255.0, vr)),
                max(1.0, min(255.0, vg)),
                max(1.0, min(255.0, vb)),
            )
            roi_lists[k].append(pix)
            sum_r += pix[0]
            sum_g += pix[1]
            sum_b += pix[2]

        face_mean_list.append((sum_r / 3.0, sum_g / 3.0, sum_b / 3.0))

        # Background/wall ROI: static baseline + slow non-respiratory drift + spill + sensor noise
        bg_slow = 0.0015 * math.sin(2.0 * math.pi * 0.035 * t + bg_drift_phase)
        bl_r = 1.0 + bg_slow
        bl_g = 1.0 + bg_slow
        bl_b = 1.0 + bg_slow
        if chrom_flicker_bpm is not None and bg_spill_frac > 0.0:
            sc_bg = math.sin(wf_c * t + flicker_phase)
            bl_r += bg_spill_frac * bg_spill_rgb_source[0] * sc_bg
            bl_g += bg_spill_frac * bg_spill_rgb_source[1] * sc_bg
            bl_b += bg_spill_frac * bg_spill_rgb_source[2] * sc_bg
        elif achrom_flicker_bpm is not None and bg_spill_frac > 0.0 and achrom_flicker_amp != 0.0:
            bl_r += bg_spill_frac * da
            bl_g += bg_spill_frac * da
            bl_b += bg_spill_frac * da

        bg_r = max(1.0, min(255.0, bg0_r * bl_r + rng.gauss(0.0, bg_noise_sigma)))
        bg_g = max(1.0, min(255.0, bg0_g * bl_g + rng.gauss(0.0, bg_noise_sigma)))
        bg_b = max(1.0, min(255.0, bg0_b * bl_b + rng.gauss(0.0, bg_noise_sigma)))
        bg_list.append((bg_r, bg_g, bg_b))

    roi_map = {
        FACIAL_ROI_NAMES[0]: tuple(roi_lists[0]),
        FACIAL_ROI_NAMES[1]: tuple(roi_lists[1]),
        FACIAL_ROI_NAMES[2]: tuple(roi_lists[2]),
    }
    return tuple(face_mean_list), roi_map, tuple(bg_list)


def generate_bg_veto_trial_fixture(
    scenario: str,
    trial_idx: int,
    seed: int,
) -> MultiROIBGTrialFixture:
    """Generate one deterministic 60 s belt-aligned synthetic trial for BG-veto evaluation."""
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

    hr_bpm = rng.uniform(62.0, 86.0)
    decoy_bpm: Optional[float] = None
    is_decoy = False
    pulse_ac_green = 0.0065
    riiv_depth = 0.0032
    riav_depth = 0.24
    rsa_depth_frac = 0.048
    face_rgb_noise_sigma = 0.08
    roi_dc_scales = (1.0, 1.0, 1.0)
    achrom_bpm: Optional[float] = None
    achrom_amp = 0.0
    chrom_bpm: Optional[float] = None
    roi_chrom_rgb: Tuple[
        Tuple[float, float, float],
        Tuple[float, float, float],
        Tuple[float, float, float],
    ] = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    roi_chrom_phase_offsets = (0.0, 0.0, 0.0)
    roi_exp_gain_amps = (0.0, 0.0, 0.0)
    flicker_phase = rng.uniform(0.0, 2.0 * math.pi)
    bg_base_brightness = rng.uniform(115.0, 145.0)
    bg_spill_frac = 0.0
    bg_spill_rgb_source = (0.0, 0.0, 0.0)
    bg_noise_sigma = 0.18
    patch_illum_scales = [1.0] * n_mot

    clean_bands = [(8.2, 11.5), (12.0, 15.5), (16.0, 19.5), (20.0, 23.8)]

    if scenario == "clean_resting_8_24_bpm_static_normal":
        lo, hi = clean_bands[trial_idx % len(clean_bands)]
        true_rr = rng.uniform(lo, hi)
        amp_px = rng.uniform(0.30, 0.42)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        c_scale = rng.uniform(1.05, 1.25)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [c_scale * r + s for r, s in zip(chest_m, sway)]

    elif scenario == "clean_resting_8_24_bpm_static_dim_bg":
        lo, hi = clean_bands[trial_idx % len(clean_bands)]
        true_rr = rng.uniform(lo, hi)
        amp_px = rng.uniform(0.30, 0.42)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        c_scale = rng.uniform(1.05, 1.25)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [c_scale * r + s for r, s in zip(chest_m, sway)]
        bg_base_brightness = rng.uniform(35.0, 55.0)
        bg_noise_sigma = 0.24
        face_rgb_noise_sigma = 0.12

    elif scenario == "clean_resting_8_24_bpm_static_bright_bg":
        lo, hi = clean_bands[trial_idx % len(clean_bands)]
        true_rr = rng.uniform(lo, hi)
        amp_px = rng.uniform(0.30, 0.42)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        c_scale = rng.uniform(1.05, 1.25)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [c_scale * r + s for r, s in zip(chest_m, sway)]
        bg_base_brightness = rng.uniform(205.0, 230.0)
        # Also include realistic static uneven DC brightness across facial ROIs (zero sway!)
        roi_dc_scales = (1.06, 1.18, 0.82)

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
        achrom_bpm = decoy_bpm
        achrom_amp = 0.0022

    elif scenario == "symmetric_shoulder_shrug_decoy":
        is_decoy = True
        true_rr = rng.uniform(9.2, 10.8) if trial_idx % 2 == 0 else rng.uniform(20.5, 22.8)
        resp_m = [0.10 * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        if trial_idx % 2 == 0:
            decoy_bpm = round(rng.uniform(14.0, 17.5), 2)
            shrug = [
                0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + flicker_phase)
                for t in mot_ts
            ]
        else:
            shrug_ibi = rng.uniform(3.6, 4.25)
            shrug, shrug_bpm = _generate_speech_waveform(mot_ts, rng, shrug_ibi, amp_px=0.38)
            decoy_bpm = round(shrug_bpm, 2)
        disp_l = [r + s + b for r, s, b in zip(resp_m, sway, shrug)]
        disp_r = [0.95 * r + s + b for r, s, b in zip(resp_m, sway, shrug)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s + 0.10 * b for r, s, b in zip(chest_m, sway, shrug)]
        achrom_bpm = decoy_bpm
        achrom_amp = 0.0014

    elif scenario == "low_snr_facial_pulse":
        true_rr = rng.uniform(10.0, 22.0)
        amp_px = rng.uniform(0.32, 0.40)
        resp_m = [amp_px * v for v in _resp_unit_wave(mot_ts, true_rr, resp_phase)]
        chest_m = _lag_series(resp_m, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp_m, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp_m, sway)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s for r, s in zip(chest_m, sway)]
        pulse_ac_green = rng.uniform(0.0012, 0.0018)
        riiv_depth = 0.0006
        face_rgb_noise_sigma = rng.uniform(1.8, 2.5)
        bg_base_brightness = rng.uniform(80.0, 130.0)

    elif scenario in (
        "shared_sway_chromatic_spill_30pct",
        "shared_sway_chromatic_spill_10pct",
        "shared_sway_chromatic_spill_2pct",
        "shared_sway_chromatic_spill_0pct_limit",
    ):
        spill_lookup = {
            "shared_sway_chromatic_spill_30pct": 0.30,
            "shared_sway_chromatic_spill_10pct": 0.10,
            "shared_sway_chromatic_spill_2pct": 0.02,
            "shared_sway_chromatic_spill_0pct_limit": 0.00,
        }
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

        # Identical spatially uniform face-wide chromatic flicker as 865f6cf
        chrom_bpm = decoy_bpm
        base_chrom = (0.006, 0.016, -0.010)
        roi_chrom_rgb = (base_chrom, base_chrom, base_chrom)
        roi_chrom_phase_offsets = (0.0, 0.0, 0.0)
        roi_exp_gain_amps = (0.55, 0.55, 0.55)
        bg_spill_frac = spill_lookup[scenario]
        bg_spill_rgb_source = base_chrom
        bg_base_brightness = rng.uniform(110.0, 145.0)

    elif scenario == "static_uneven_lighting_with_sway":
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

        # Lamps are 100% STATIC -> 0% background wall spill!
        chrom_bpm = decoy_bpm
        bg_spill_frac = 0.0
        bg_base_brightness = rng.uniform(110.0, 145.0)

        if trial_idx % 2 == 0:
            # Subtype A: lateral/yaw sway in directional warm-lamp / cool-monitor gradient
            roi_dc_scales = (1.06, 1.18, 0.82)
            roi_chrom_rgb = (
                (0.010, 0.022, -0.004),   # forehead: front-top directional gradient
                (0.012, 0.020, -0.016),   # left cheek: facing warm side lamp
                (0.006, 0.010, -0.008),   # right cheek: shaded side, out-of-phase normal
            )
            roi_chrom_phase_offsets = (0.0, 0.25, rng.uniform(1.65, 2.55))
            roi_exp_gain_amps = (0.58, 0.58, 0.35)
        else:
            # Subtype B: forward/pitch sway under overhead specular spotlight + side lamp
            # Mostly in-phase across ROIs, testing specular-gradient ratio & chromatic dispersion
            roi_dc_scales = (1.15, 1.05, 0.80)
            roi_chrom_rgb = (
                (0.024, 0.028, 0.018),    # forehead: strong near-white specular glint
                (0.008, 0.019, -0.018),   # left cheek: chromatic side illumination
                (0.002, 0.004, -0.003),   # right cheek: shaded side, weak modulation
            )
            roi_chrom_phase_offsets = (0.0, 0.18, 0.30)
            roi_exp_gain_amps = (0.65, 0.55, 0.25)

    else:
        raise ValueError(f"Unknown BG-veto scenario: {scenario}")

    belt_wave = _resp_unit_wave(belt_ts, true_rr, resp_phase)
    belt_force = [5.0 + 1.8 * v + rng.gauss(0.0, 0.03) for v in belt_wave]
    belt_ref_bpm, belt_breaths = _compute_belt_reference(belt_ts, belt_force, duration_s)

    face_rgb, roi_rgb_map, bg_rgb = _synthesize_multi_roi_and_bg(
        rgb_ts,
        rr_bpm=true_rr,
        resp_phase=resp_phase,
        hr_bpm=hr_bpm,
        rng=rng,
        pulse_ac_green=pulse_ac_green,
        riiv_depth=riiv_depth,
        riav_depth=riav_depth,
        rsa_depth_frac=rsa_depth_frac,
        face_rgb_noise_sigma=face_rgb_noise_sigma,
        roi_dc_scales=roi_dc_scales,
        achrom_flicker_bpm=achrom_bpm,
        achrom_flicker_amp=achrom_amp,
        chrom_flicker_bpm=chrom_bpm,
        roi_chrom_rgb=roi_chrom_rgb,
        roi_chrom_phase_offsets=roi_chrom_phase_offsets,
        roi_exposure_gain_amps=roi_exp_gain_amps,
        flicker_phase=flicker_phase,
        bg_base_brightness=bg_base_brightness,
        bg_spill_frac=bg_spill_frac,
        bg_spill_rgb_source=bg_spill_rgb_source,
        bg_noise_sigma=bg_noise_sigma,
    )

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

    return MultiROIBGTrialFixture(
        scenario=scenario,
        seed=seed,
        trial_idx=trial_idx,
        true_rr_bpm=round(true_rr, 2),
        belt_reference_bpm=round(belt_ref_bpm, 2),
        belt_breath_count=belt_breaths,
        hr_bpm=round(hr_bpm, 2),
        decoy_or_artifact_bpm=decoy_bpm,
        is_decoy_or_artifact=is_decoy,
        bg_spill_frac=bg_spill_frac,
        rgb_timestamps_s=rgb_ts,
        rgb_series=face_rgb,
        roi_rgb_map=roi_rgb_map,
        bg_rgb_series=bg_rgb,
        motion_timestamps_s=mot_ts,
        left_frames=left_frames,
        right_frames=right_frames,
        ref_frames=ref_frames,
        chest_frames=chest_frames,
    )
