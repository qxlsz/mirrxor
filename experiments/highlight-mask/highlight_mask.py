"""Reference-free clipped pixel masking and exposure telemetry experiment.

Pure Python standard-library module (no third-party dependencies, no camera, no
participant data, separate from production MirrXor app). Evaluates reference-free
clipped pixel masking (per-frame vs. window-persistent union masking) and exposure
telemetry against unmasked RGB and whole-window clip gating across static and
moving specular glare (plus clean baseline and flicker-free underexposure) on
matched synthetic pulse and no-pulse clips.

Display flicker and AC mains / screen-AE modulation are explicitly excluded from
this experiment's scope.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import random
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import schema as bench_schema  # noqa: E402
from bench import score as bench_score  # noqa: E402

WINDOW_S = 20.0
FPS = 30.0
SAMPLES = int(WINDOW_S * FPS)  # 600 frames
POS_WIN = 48  # 1.6 s at 30 Hz, matching mirror.py and browser/site/signal.js
BPM_MIN = 42
BPM_MAX = 180
QUALITY_MIN = 0.18
AMP_MIN = 1e-4

# Locked reference-free masking and exposure telemetry thresholds.
# Exposure/motion/signal thresholds inherit mirror.py and experiments/skin-light;
# mask-motion thresholds (sweep excess, churn rate) flag moving specular highlights
# symmetrically across skin tones.
CLIP_DN = 250
CLIP_EXIT_DN = 244  # 6-DN Schmitt-trigger hysteresis prevents static shot-noise boundary chatter
UNDEREXPOSED_DN = 28
MIN_CHANNEL_DN = 30.0
MAX_UNDEREXPOSED_FRAC = 0.20
MIN_UNCLIPPED_FRAC = 0.25
UNION_MIN_CLIP_FRAMES = 3  # >=0.5% of 600 frames avoids single-frame noise dropout
MAX_WHOLE_WINDOW_CLIP_FRAC = 0.05
MAX_GLARE_SWEEP_EXCESS = 0.08
MAX_MASK_CHURN_RATE = 0.01
MAX_LUMA_AC_RATIO = 0.015
MAX_CHROMA_MOD_INDEX = 0.008
MAX_P95_FRAME_DIFF_DN = 5.0

# 5x5 spatial ROI grid (25 pixels) over normalized coordinates [-1, 1] x [-1, 1].
GRID_H = 5
GRID_W = 5
GRID_PIXELS = GRID_H * GRID_W
# Scale per-pixel noise by sqrt(GRID_PIXELS / 8) so the spatial-mean ROI noise
# matches the 8-patch webcam noise calibration in experiments/skin-light/sim_skin_light.py.
NOISE_GRID_SCALE = math.sqrt(GRID_PIXELS / 8.0)

_AXIS_U = [-1.0 + 2.0 * c / (GRID_W - 1) for c in range(GRID_W)]
_AXIS_V = [-1.0 + 2.0 * r / (GRID_H - 1) for r in range(GRID_H)]
_GRID_COORDS = [(u, v) for v in _AXIS_V for u in _AXIS_U]

# Objective pigmentation bands aligned with FDA Jan 2025 draft guidance (MST + ITA)
# and experiments/skin-light/sim_skin_light.py.
TONE_BANDS = {
    "mst_1_3": {
        "mst_range": "1-3",
        "ita_range_deg": [41.0, 65.0],
        "diffuse_rgb": (0.62, 0.47, 0.37),
        "pulse_ac_dc": (0.0022, 0.0068, 0.0034),
        "specular_base": 0.04,
    },
    "mst_4_7": {
        "mst_range": "4-7",
        "ita_range_deg": [10.0, 40.0],
        "diffuse_rgb": (0.42, 0.29, 0.20),
        "pulse_ac_dc": (0.0017, 0.0046, 0.0021),
        "specular_base": 0.04,
    },
    "mst_8_10": {
        "mst_range": "8-10",
        "ita_range_deg": [-65.0, -35.0],
        "diffuse_rgb": (0.20, 0.125, 0.085),
        "pulse_ac_dc": (0.0011, 0.0023, 0.0009),
        "specular_base": 0.04,
    },
}

# Paired steady-illumination and specular glare conditions.
# Display flicker, AC mains flicker, and screen-AE modulation are explicitly excluded
# (zero flicker and zero screen modulation across every condition).
CONDITIONS = {
    "diffuse_clean": {
        "description": "Steady 300 lux diffuse lighting, locked AE/AWB, no specular glare, no flicker",
        "glare_mode": "none",
        "lux": 300.0,
        "exposure_scale": 1.0,
        "lamp_weight": 0.0,
        "fill_weight": 1.0,
        "lamp_rgb": (1.00, 1.00, 0.98),
        "fill_rgb": (1.00, 1.00, 0.98),
        "spec_amp": 0.0,
        "spec_sigma": 0.45,
        "center_uv": (0.0, 0.0),
        "motion_amp_uv": (0.0, 0.0),
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.00035,
    },
    "static_glare_local": {
        "description": "Static localized directional lamp specular glare clipping ~30-45% of ROI",
        "glare_mode": "static",
        "lux": 650.0,
        "exposure_scale": 1.08,
        "lamp_weight": 0.55,
        "fill_weight": 0.45,
        "lamp_rgb": (1.10, 0.99, 0.86),
        "fill_rgb": (0.92, 0.99, 1.10),
        "spec_amp": 2.10,
        "spec_sigma": 0.54,
        "center_uv": (-0.65, -0.50),
        "motion_amp_uv": (0.0, 0.0),
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.0004,
    },
    "static_glare_severe": {
        "description": "Severe static specular glare clipping ~76-92% of ROI (insufficient unclipped skin)",
        "glare_mode": "static",
        "lux": 1100.0,
        "exposure_scale": 1.15,
        "lamp_weight": 0.65,
        "fill_weight": 0.35,
        "lamp_rgb": (1.08, 1.00, 0.90),
        "fill_rgb": (0.94, 0.99, 1.08),
        "spec_amp": 2.25,
        "spec_sigma": 0.92,
        "center_uv": (-0.18, -0.18),
        "motion_amp_uv": (0.0, 0.0),
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.0004,
    },
    "moving_glare_local": {
        "description": "Moving localized specular glare oscillating over ~45-60% of shaded ROI in cardiac band",
        "glare_mode": "moving",
        "lux": 650.0,
        "exposure_scale": 1.05,
        "lamp_weight": 0.55,
        "fill_weight": 0.45,
        "lamp_rgb": (1.10, 0.99, 0.86),
        "fill_rgb": (0.92, 0.99, 1.10),
        "spec_amp": 1.70,
        "spec_sigma": 0.40,
        "center_uv": (-0.38, -0.35),
        "motion_amp_uv": (0.50, 0.25),
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.0004,
    },
    "moving_glare_sweep": {
        "description": "Broad moving specular glare sweeping across >80% of ROI with moving unclipped halo",
        "glare_mode": "moving",
        "lux": 850.0,
        "exposure_scale": 1.10,
        "lamp_weight": 0.60,
        "fill_weight": 0.40,
        "lamp_rgb": (1.10, 0.99, 0.86),
        "fill_rgb": (0.92, 0.99, 1.10),
        "spec_amp": 1.85,
        "spec_sigma": 0.55,
        "center_uv": (0.0, 0.0),
        "motion_amp_uv": (0.80, 0.55),
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.0004,
    },
    "underexposed_dim": {
        "description": "Steady dim desk exposure floor (~30 lux) with high ISO gain, no glare, no flicker",
        "glare_mode": "none",
        "lux": 30.0,
        "exposure_scale": 0.14,
        "lamp_weight": 0.0,
        "fill_weight": 1.0,
        "lamp_rgb": (0.96, 0.98, 1.04),
        "fill_rgb": (0.96, 0.98, 1.04),
        "spec_amp": 0.0,
        "spec_sigma": 0.45,
        "center_uv": (0.0, 0.0),
        "motion_amp_uv": (0.0, 0.0),
        "ae_gain_boost": 3.8,
        "read_noise_lin": 0.0014,
    },
}

METHODS = (
    "pos_unmasked",
    "pos_window_clip_gate",
    "pos_frame_mask",
    "pos_union_mask",
    "pos_union_mask_guarded",
)


def linear_to_srgb_u8(val: float) -> int:
    """Exact IEC 61966-2-1 sRGB transfer with 8-bit quantization."""
    if val <= 0.0:
        return 0
    if val >= 1.0:
        return 255
    if val <= 0.0031308:
        s = 12.92 * val
    else:
        s = 1.055 * (val ** (1.0 / 2.4)) - 0.055
    return int(round(s * 255.0))


_LUT_SIZE = 8192
_SRGB_LUT = [linear_to_srgb_u8(i / _LUT_SIZE) for i in range(_LUT_SIZE + 1)]


def _mean(xs: list[float]) -> float:
    return math.fsum(xs) / len(xs)


def _std(xs: list[float]) -> float:
    m = _mean(xs)
    return math.sqrt(math.fsum((x - m) ** 2 for x in xs) / len(xs))


def pos(rgb_series: list[tuple[float, float, float]]) -> list[float]:
    """MirrXor-exact POS (Wang et al. 2017): 48-frame sliding normalization + OLA."""
    n = len(rgb_series)
    out = [0.0] * n
    inv_w = 1.0 / POS_WIN
    fsum = math.fsum
    sqrt = math.sqrt
    for i in range(n - POS_WIN + 1):
        block = rgb_series[i : i + POS_WIN]
        m0 = max(1.0, fsum(c[0] for c in block) * inv_w)
        m1 = max(1.0, fsum(c[1] for c in block) * inv_w)
        m2 = max(1.0, fsum(c[2] for c in block) * inv_w)
        inv0 = 1.0 / m0
        inv1 = 1.0 / m1
        inv2 = 1.0 / m2
        s = [c[1] * inv1 - c[2] * inv2 for c in block]
        d = [c[1] * inv1 + c[2] * inv2 - 2.0 * (c[0] * inv0) for c in block]
        sm = fsum(s) * inv_w
        dm = fsum(d) * inv_w
        s_std = sqrt(fsum((v - sm) ** 2 for v in s) * inv_w)
        d_std = sqrt(fsum((v - dm) ** 2 for v in d) * inv_w)
        scale = s_std / (d_std if d_std > 1e-9 else 1e-9)
        pm = sm + scale * dm
        for k in range(POS_WIN):
            out[i + k] += (s[k] + scale * d[k] - pm) * inv_w
    return out


_HANN = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (SAMPLES - 1)) for i in range(SAMPLES)]
_GOERTZEL = [
    (
        2.0 * math.cos(2.0 * math.pi * bpm / 1800.0),
        math.cos(2.0 * math.pi * bpm / 1800.0),
        math.sin(2.0 * math.pi * bpm / 1800.0),
    )
    for bpm in range(BPM_MIN, BPM_MAX + 1)
]


def hann_spectrum_bpm(wave: list[float]) -> tuple[int, float, float]:
    """Return (peak_bpm, 7-bin spectral quality, wave std) matching mirror.py."""
    n = len(wave)
    m = math.fsum(wave) / n
    amp = math.sqrt(math.fsum((v - m) ** 2 for v in wave) / n)
    x = [(wave[i] - m) * _HANN[i] for i in range(n)]
    powers = []
    for coeff, cos_w, sin_w in _GOERTZEL:
        s_prev = 0.0
        s_prev2 = 0.0
        for sample in x:
            s = sample + coeff * s_prev - s_prev2
            s_prev2 = s_prev
            s_prev = s
        re = s_prev - s_prev2 * cos_w
        im = s_prev2 * sin_w
        powers.append(re * re + im * im)
    total = max(1e-14, math.fsum(powers))
    norm = [p / total for p in powers]
    peak_7 = max(math.fsum(norm[i : i + 7]) for i in range(len(norm) - 6))
    best_idx = max(range(len(powers)), key=powers.__getitem__)
    return BPM_MIN + best_idx, peak_7, amp


def _trace_telemetry(rgb_series: list[tuple[float, float, float]]) -> dict:
    """Compute reference-free temporal exposure/modulation telemetry on an RGB trace."""
    means = [_mean([c[k] for c in rgb_series]) for k in range(3)]
    luma = [0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] for c in rgb_series]
    luma_mean = max(1e-6, _mean(luma))
    luma_ac_ratio = _std(luma) / luma_mean
    norm_stds = [_std([c[k] for c in rgb_series]) / max(1.0, means[k]) for k in range(3)]
    chroma_mod_index = max(abs(norm_stds[2] - norm_stds[0]), abs(norm_stds[2] - norm_stds[1]))
    diffs = sorted(
        abs(rgb_series[i + 1][k] - rgb_series[i][k])
        for i in range(len(rgb_series) - 1)
        for k in range(3)
    )
    p95_diff = diffs[int(0.95 * (len(diffs) - 1))] if diffs else 0.0
    return {
        "mean_rgb_dn": [round(v, 2) for v in means],
        "min_channel_dn": round(min(means), 2),
        "luma_ac_ratio": round(luma_ac_ratio, 5),
        "chroma_mod_index": round(chroma_mod_index, 5),
        "p95_frame_diff_dn": round(p95_diff, 3),
    }


def extract_masked_traces_and_telemetry(
    frames_rgb_u8: list[list[tuple[int, int, int]]],
    *,
    clip_dn: int = CLIP_DN,
    clip_exit_dn: int = CLIP_EXIT_DN,
    underexposed_dn: int = UNDEREXPOSED_DN,
    union_min_clip_frames: int = UNION_MIN_CLIP_FRAMES,
) -> dict:
    """Extract unmasked, per-frame masked, and union-masked RGB traces + telemetry.

    Strictly reference-free: operates solely on 8-bit ROI pixel frames with no
    knowledge of heart rate, condition, or skin-tone labels.
    """
    n_frames = len(frames_rgb_u8)
    n_pixels = len(frames_rgb_u8[0]) if n_frames else 0
    if n_frames == 0 or n_pixels == 0:
        raise ValueError("frames_rgb_u8 must be a non-empty list of non-empty frames")

    clip_counts_per_pixel = [0] * n_pixels
    frame_clip_fracs = []
    frame_unclipped_fracs = []
    unmasked_trace: list[tuple[float, float, float]] = []
    frame_masked_trace: list[tuple[float, float, float]] = []
    prev_hyst_mask = -1
    hyst_state = [False] * n_pixels
    churn_fractions = []
    unmasked_underexposed = 0
    inv_p = 1.0 / n_pixels

    for frame in frames_rgb_u8:
        ur = ug = ub = 0
        mr = mg = mb = 0
        m_count = 0
        cur_hyst_mask = 0
        for p_idx, (r, g, b) in enumerate(frame):
            ur += r
            ug += g
            ub += b
            if r <= underexposed_dn or g <= underexposed_dn or b <= underexposed_dn:
                unmasked_underexposed += 1
            hi = r if r >= g and r >= b else (g if g >= b else b)
            if hi >= clip_dn:
                clip_counts_per_pixel[p_idx] += 1
                hyst_state[p_idx] = True
            else:
                mr += r
                mg += g
                mb += b
                m_count += 1
                if hi <= clip_exit_dn:
                    hyst_state[p_idx] = False
            if hyst_state[p_idx]:
                cur_hyst_mask |= 1 << p_idx
        unmasked_trace.append((ur * inv_p, ug * inv_p, ub * inv_p))
        if m_count > 0:
            inv_m = 1.0 / m_count
            frame_masked_trace.append((mr * inv_m, mg * inv_m, mb * inv_m))
        else:
            frame_masked_trace.append((ur * inv_p, ug * inv_p, ub * inv_p))
        frame_clip_fracs.append((n_pixels - m_count) * inv_p)
        frame_unclipped_fracs.append(m_count * inv_p)
        if prev_hyst_mask != -1:
            churn_fractions.append(bin(prev_hyst_mask ^ cur_hyst_mask).count("1") * inv_p)
        prev_hyst_mask = cur_hyst_mask

    kept_indices = [p for p, cnt in enumerate(clip_counts_per_pixel) if cnt < union_min_clip_frames]
    union_clip_frac = (n_pixels - len(kept_indices)) * inv_p
    persistent_unclipped_frac = len(kept_indices) * inv_p

    union_masked_trace: list[tuple[float, float, float]] = []
    masked_underexposed = 0
    if kept_indices:
        k_len = len(kept_indices)
        inv_k = 1.0 / k_len
        for frame in frames_rgb_u8:
            sr = sg = sb = 0
            for p_idx in kept_indices:
                r, g, b = frame[p_idx]
                sr += r
                sg += g
                sb += b
                if r <= underexposed_dn or g <= underexposed_dn or b <= underexposed_dn:
                    masked_underexposed += 1
            union_masked_trace.append((sr * inv_k, sg * inv_k, sb * inv_k))
        masked_underexposed_frac = masked_underexposed / (n_frames * k_len)
    else:
        union_masked_trace = list(unmasked_trace)
        masked_underexposed_frac = unmasked_underexposed / (n_frames * n_pixels)

    unmasked_tel = _trace_telemetry(unmasked_trace)
    frame_mask_tel = _trace_telemetry(frame_masked_trace)
    union_mask_tel = _trace_telemetry(union_masked_trace)

    clip_frac_mean = _mean(frame_clip_fracs)
    clip_frac_max = max(frame_clip_fracs)
    clip_frac_std = _std(frame_clip_fracs)
    mask_churn_rate = _mean(churn_fractions) if churn_fractions else 0.0
    glare_sweep_excess = max(0.0, union_clip_frac - clip_frac_mean)

    telemetry = {
        "clip_dn_threshold": clip_dn,
        "clip_exit_dn_threshold": clip_exit_dn,
        "underexposed_dn_threshold": underexposed_dn,
        "clip_frac_mean": round(clip_frac_mean, 4),
        "clip_frac_max": round(clip_frac_max, 4),
        "clip_frac_std": round(clip_frac_std, 4),
        "union_clip_frac": round(union_clip_frac, 4),
        "persistent_unclipped_frac": round(persistent_unclipped_frac, 4),
        "min_frame_unclipped_frac": round(min(frame_unclipped_fracs), 4),
        "glare_sweep_excess": round(glare_sweep_excess, 4),
        "mask_churn_rate": round(mask_churn_rate, 5),
        "unmasked_underexposed_frac": round(unmasked_underexposed / (n_frames * n_pixels), 4),
        "masked_underexposed_frac": round(masked_underexposed_frac, 4),
        "unmasked_min_channel_dn": unmasked_tel["min_channel_dn"],
        "unmasked_luma_ac_ratio": unmasked_tel["luma_ac_ratio"],
        "unmasked_chroma_mod_index": unmasked_tel["chroma_mod_index"],
        "unmasked_p95_frame_diff_dn": unmasked_tel["p95_frame_diff_dn"],
        "frame_mask_luma_ac_ratio": frame_mask_tel["luma_ac_ratio"],
        "frame_mask_chroma_mod_index": frame_mask_tel["chroma_mod_index"],
        "frame_mask_p95_frame_diff_dn": frame_mask_tel["p95_frame_diff_dn"],
        "masked_min_channel_dn": union_mask_tel["min_channel_dn"],
        "masked_luma_ac_ratio": union_mask_tel["luma_ac_ratio"],
        "masked_chroma_mod_index": union_mask_tel["chroma_mod_index"],
        "masked_p95_frame_diff_dn": union_mask_tel["p95_frame_diff_dn"],
    }
    return {
        "unmasked": unmasked_trace,
        "frame_masked": frame_masked_trace,
        "union_masked": union_masked_trace,
        "telemetry": telemetry,
    }


def _run_pos_estimate(method: str, rgb_trace: list[tuple[float, float, float]]) -> dict:
    wave = pos(rgb_trace)
    bpm, qual, amp = hann_spectrum_bpm(wave)
    if amp < AMP_MIN or qual < QUALITY_MIN:
        return {
            "method": method,
            "bpm": None,
            "reasons": ["insufficient_signal"],
            "quality": round(qual, 4),
        }
    return {
        "method": method,
        "bpm": float(bpm),
        "reasons": [],
        "quality": round(qual, 4),
    }


def evaluate_extracted(extracted: dict) -> list[dict]:
    """Run all five reference-free estimators on extracted traces + telemetry."""
    tel = extracted["telemetry"]
    out = []

    # 1. Unmasked RGB baseline (mirror.py POS + motion/signal gates only).
    if tel["unmasked_p95_frame_diff_dn"] > MAX_P95_FRAME_DIFF_DN:
        out.append({"method": "pos_unmasked", "bpm": None, "reasons": ["motion"], "quality": 0.0})
    else:
        out.append(_run_pos_estimate("pos_unmasked", extracted["unmasked"]))

    # 2. Whole-window clip/exposure gate on unmasked RGB (trial-3 baseline rival).
    win_reasons = []
    if tel["unmasked_p95_frame_diff_dn"] > MAX_P95_FRAME_DIFF_DN:
        win_reasons.append("motion")
    if (
        tel["unmasked_min_channel_dn"] < MIN_CHANNEL_DN
        or tel["unmasked_underexposed_frac"] > MAX_UNDEREXPOSED_FRAC
    ):
        win_reasons.append("underexposed_roi")
    if tel["clip_frac_mean"] > MAX_WHOLE_WINDOW_CLIP_FRAC:
        win_reasons.append("specular_clipping")
    if (
        tel["unmasked_luma_ac_ratio"] > MAX_LUMA_AC_RATIO
        or tel["unmasked_chroma_mod_index"] > MAX_CHROMA_MOD_INDEX
    ):
        win_reasons.append("glare_modulation")
    if win_reasons:
        out.append(
            {
                "method": "pos_window_clip_gate",
                "bpm": None,
                "reasons": sorted(win_reasons),
                "quality": 0.0,
            }
        )
    else:
        out.append(_run_pos_estimate("pos_window_clip_gate", extracted["unmasked"]))

    # 3. Naive per-frame clipped-pixel mask (drops clipped pixels per frame only).
    fm_reasons = []
    if tel["min_frame_unclipped_frac"] < MIN_UNCLIPPED_FRAC:
        fm_reasons.append("insufficient_unclipped_roi")
    if tel["frame_mask_p95_frame_diff_dn"] > MAX_P95_FRAME_DIFF_DN:
        fm_reasons.append("motion")
    if fm_reasons:
        out.append(
            {
                "method": "pos_frame_mask",
                "bpm": None,
                "reasons": sorted(fm_reasons),
                "quality": 0.0,
            }
        )
    else:
        out.append(_run_pos_estimate("pos_frame_mask", extracted["frame_masked"]))

    # 4. Window-persistent union clipped-pixel mask (fixed spatial support, no churn/exposure gate).
    um_reasons = []
    if tel["persistent_unclipped_frac"] < MIN_UNCLIPPED_FRAC:
        um_reasons.append("insufficient_unclipped_roi")
    if tel["masked_p95_frame_diff_dn"] > MAX_P95_FRAME_DIFF_DN:
        um_reasons.append("motion")
    if um_reasons:
        out.append(
            {
                "method": "pos_union_mask",
                "bpm": None,
                "reasons": sorted(um_reasons),
                "quality": 0.0,
            }
        )
    else:
        out.append(_run_pos_estimate("pos_union_mask", extracted["union_masked"]))

    # 5. Window-persistent union clipped-pixel mask + reference-free exposure & mask-motion telemetry.
    g_reasons = []
    if tel["persistent_unclipped_frac"] < MIN_UNCLIPPED_FRAC:
        g_reasons.append("insufficient_unclipped_roi")
    if (
        tel["masked_min_channel_dn"] < MIN_CHANNEL_DN
        or tel["masked_underexposed_frac"] > MAX_UNDEREXPOSED_FRAC
    ):
        g_reasons.append("underexposed_roi")
    if tel["masked_p95_frame_diff_dn"] > MAX_P95_FRAME_DIFF_DN:
        g_reasons.append("motion")
    if (
        tel["glare_sweep_excess"] > MAX_GLARE_SWEEP_EXCESS
        or tel["mask_churn_rate"] > MAX_MASK_CHURN_RATE
    ):
        g_reasons.append("moving_glare_churn")
    if (
        tel["masked_luma_ac_ratio"] > MAX_LUMA_AC_RATIO
        or tel["masked_chroma_mod_index"] > MAX_CHROMA_MOD_INDEX
    ):
        g_reasons.append("glare_modulation")
    if g_reasons:
        out.append(
            {
                "method": "pos_union_mask_guarded",
                "bpm": None,
                "reasons": sorted(g_reasons),
                "quality": 0.0,
            }
        )
    else:
        out.append(_run_pos_estimate("pos_union_mask_guarded", extracted["union_masked"]))

    return out


def simulate_matched_pair(
    tone_key: str,
    cond_key: str,
    true_bpm: float,
    rng: random.Random,
) -> tuple[list[list[tuple[int, int, int]]], list[list[tuple[int, int, int]]], dict]:
    """Simulate matched 20 s 2D-ROI pulse and no-pulse clips.

    Both clips share identical skin albedo, spatial directional shading, specular
    glare geometry/motion trajectory, exposure scale, and per-pixel noise samples.
    They differ solely in physiological blood-volume pulse (present vs. zero).
    """
    tone = TONE_BANDS[tone_key]
    cond = CONDITIONS[cond_key]
    hr_hz = true_bpm / 60.0
    pulse_phase = rng.uniform(0.0, 2.0 * math.pi)
    glare_phase = rng.uniform(0.0, 2.0 * math.pi)

    glare_bpm = 81.0 if abs(true_bpm - 81.0) >= 18.0 else 102.0
    glare_hz = glare_bpm / 60.0 if cond["glare_mode"] == "moving" else 0.0

    albedo_jitter = rng.uniform(0.93, 1.07)
    pulse_jitter = rng.uniform(0.88, 1.12)
    diff_r = tone["diffuse_rgb"][0] * albedo_jitter
    diff_g = tone["diffuse_rgb"][1] * albedo_jitter
    diff_b = tone["diffuse_rgb"][2] * albedo_jitter
    pac_r = tone["pulse_ac_dc"][0] * pulse_jitter
    pac_g = tone["pulse_ac_dc"][1] * pulse_jitter
    pac_b = tone["pulse_ac_dc"][2] * pulse_jitter
    spec_base = tone["specular_base"]

    exp_scale = cond["exposure_scale"]
    lw = cond["lamp_weight"]
    fw = cond["fill_weight"]
    lr, lg, lb = cond["lamp_rgb"]
    fr, fg, fb = cond["fill_rgb"]
    spec_amp = cond["spec_amp"]
    inv_2s2 = 1.0 / (2.0 * cond["spec_sigma"] ** 2)
    cx0, cy0 = cond["center_uv"]
    ax, ay = cond["motion_amp_uv"]
    gain = cond["ae_gain_boost"]
    read_sigma = cond["read_noise_lin"] * gain * NOISE_GRID_SCALE
    shot_k = 0.0022 * math.sqrt(gain) * NOISE_GRID_SCALE

    pixel_dr = []
    pixel_dg = []
    pixel_db = []
    pixel_sbase_r = []
    pixel_sbase_g = []
    pixel_sbase_b = []
    spec_r_scale = exp_scale * lr
    spec_g_scale = exp_scale * lg
    spec_b_scale = exp_scale * lb

    for u, v in _GRID_COORDS:
        if lw > 0.0:
            lamp_grad = max(0.35, 1.0 - 0.24 * u - 0.08 * v)
            fill_grad = max(0.55, 1.0 + 0.14 * u)
            ir = exp_scale * (lw * lamp_grad * lr + fw * fill_grad * fr)
            ig = exp_scale * (lw * lamp_grad * lg + fw * fill_grad * fg)
            ib = exp_scale * (lw * lamp_grad * lb + fw * fill_grad * fb)
        else:
            curv = 1.0 - 0.08 * (u * u + v * v)
            ir = exp_scale * curv * fr
            ig = exp_scale * curv * fg
            ib = exp_scale * curv * fb
        pixel_dr.append(ir * diff_r)
        pixel_dg.append(ig * diff_g)
        pixel_db.append(ib * diff_b)
        pixel_sbase_r.append(ir * spec_base)
        pixel_sbase_g.append(ig * spec_base)
        pixel_sbase_b.append(ib * spec_base)

    static_lobe = None
    if cond["glare_mode"] != "moving":
        static_lobe = [
            spec_amp * math.exp(-((u - cx0) ** 2 + (v - cy0) ** 2) * inv_2s2)
            if spec_amp > 0.0
            else 0.0
            for u, v in _GRID_COORDS
        ]

    pulse_frames: list[list[tuple[int, int, int]]] = []
    nopulse_frames: list[list[tuple[int, int, int]]] = []
    gauss = rng.gauss
    lut = _SRGB_LUT
    lut_n = _LUT_SIZE
    sqrt = math.sqrt
    exp = math.exp
    sin = math.sin
    cos = math.cos
    two_pi = 2.0 * math.pi
    n_pix = GRID_PIXELS

    for idx in range(SAMPLES):
        t = idx / FPS
        ang = two_pi * hr_hz * t + pulse_phase
        pulse = sin(ang) + 0.25 * sin(2.0 * ang + 0.5)
        pr_m = pac_r * pulse
        pg_m = pac_g * pulse
        pb_m = pac_b * pulse

        if static_lobe is not None:
            lobe = static_lobe
        else:
            g_ang = two_pi * glare_hz * t + glare_phase
            cx = cx0 + ax * sin(g_ang)
            cy = cy0 + ay * cos(g_ang)
            ex = [exp(-((u - cx) ** 2) * inv_2s2) for u in _AXIS_U]
            ey = [spec_amp * exp(-((v - cy) ** 2) * inv_2s2) for v in _AXIS_V]
            lobe = [ev * eu for ev in ey for eu in ex]

        p_frame: list[tuple[int, int, int]] = []
        n_frame: list[tuple[int, int, int]] = []
        p_append = p_frame.append
        n_append = n_frame.append
        for p in range(n_pix):
            sp = lobe[p]
            dr = pixel_dr[p]
            dg = pixel_dg[p]
            db = pixel_db[p]
            lin_nr = dr + pixel_sbase_r[p] + spec_r_scale * sp
            lin_ng = dg + pixel_sbase_g[p] + spec_g_scale * sp
            lin_nb = db + pixel_sbase_b[p] + spec_b_scale * sp

            nr = gauss(0.0, sqrt(lin_nr if lin_nr > 1e-6 else 1e-6) * shot_k + read_sigma)
            ng = gauss(0.0, sqrt(lin_ng if lin_ng > 1e-6 else 1e-6) * shot_k + read_sigma)
            nb = gauss(0.0, sqrt(lin_nb if lin_nb > 1e-6 else 1e-6) * shot_k + read_sigma)

            vr = lin_nr + nr
            vg = lin_ng + ng
            vb = lin_nb + nb
            n_append(
                (
                    0 if vr <= 0.0 else (255 if vr >= 1.0 else lut[int(vr * lut_n + 0.5)]),
                    0 if vg <= 0.0 else (255 if vg >= 1.0 else lut[int(vg * lut_n + 0.5)]),
                    0 if vb <= 0.0 else (255 if vb >= 1.0 else lut[int(vb * lut_n + 0.5)]),
                )
            )
            vr = lin_nr + dr * pr_m + nr
            vg = lin_ng + dg * pg_m + ng
            vb = lin_nb + db * pb_m + nb
            p_append(
                (
                    0 if vr <= 0.0 else (255 if vr >= 1.0 else lut[int(vr * lut_n + 0.5)]),
                    0 if vg <= 0.0 else (255 if vg >= 1.0 else lut[int(vg * lut_n + 0.5)]),
                    0 if vb <= 0.0 else (255 if vb >= 1.0 else lut[int(vb * lut_n + 0.5)]),
                )
            )
        pulse_frames.append(p_frame)
        nopulse_frames.append(n_frame)

    meta = {
        "glare_mode": cond["glare_mode"],
        "glare_hz": round(glare_hz, 4),
        "glare_bpm": round(glare_hz * 60.0, 2),
    }
    return pulse_frames, nopulse_frames, meta


def build_synthetic_study(
    people_per_tone: int = 8,
    windows_per_person: int = 2,
    seed: int = 202604,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Generate matched synthetic pulse and no-pulse study across all 6 conditions."""
    rng = random.Random(seed)
    pulse_records: list[dict] = []
    pulse_rows: list[dict] = []
    nopulse_rows: list[dict] = []
    pid_num = 1

    for tone_key in ("mst_1_3", "mst_4_7", "mst_8_10"):
        for _ in range(people_per_tone):
            person_id = f"HM{pid_num:02d}"
            pid_num += 1
            base_hr = rng.uniform(56.0, 96.0)
            for w_idx in range(windows_per_person):
                true_bpm = round(max(52.0, min(110.0, base_hr + rng.uniform(-5.0, 7.0))), 1)
                wid = f"{person_id}-d1-w{w_idx + 1}"
                for cond_key in CONDITIONS:
                    p_frames, n_frames, meta = simulate_matched_pair(tone_key, cond_key, true_bpm, rng)
                    p_ext = extract_masked_traces_and_telemetry(p_frames)
                    n_ext = extract_masked_traces_and_telemetry(n_frames)
                    p_est = evaluate_extracted(p_ext)
                    n_est = evaluate_extracted(n_ext)
                    pulse_records.append(
                        {
                            "schema": "mirrxor-bench/1",
                            "person_id": person_id,
                            "day": 1,
                            "start_s": float(w_idx * 20),
                            "duration_s": WINDOW_S,
                            "window_id": wid,
                            "role": "test",
                            "condition": cond_key,
                            "reference_bpm": true_bpm,
                            "subgroups": {"tone": tone_key},
                            "estimates": p_est,
                        }
                    )
                    pulse_rows.append(
                        {
                            "tone": tone_key,
                            "condition": cond_key,
                            "reference_bpm": true_bpm,
                            "telemetry": p_ext["telemetry"],
                            "estimates": {e["method"]: e for e in p_est},
                            "meta": meta,
                        }
                    )
                    nopulse_rows.append(
                        {
                            "tone": tone_key,
                            "condition": cond_key,
                            "telemetry": n_ext["telemetry"],
                            "estimates": {e["method"]: e for e in n_est},
                            "meta": meta,
                        }
                    )
    return pulse_records, pulse_rows, nopulse_rows


def summarize_telemetry(rows: list[dict]) -> dict:
    """Aggregate exposure & highlight telemetry per condition x tone band."""
    out = {}
    for cond_key in CONDITIONS:
        cond_rows = [r for r in rows if r["condition"] == cond_key]
        by_tone = {}
        for tone_key in ("mst_1_3", "mst_4_7", "mst_8_10"):
            sub = [r["telemetry"] for r in cond_rows if r["tone"] == tone_key]
            by_tone[tone_key] = {
                "mean_clip_frac": round(statistics.mean(t["clip_frac_mean"] for t in sub), 4),
                "mean_union_clip_frac": round(statistics.mean(t["union_clip_frac"] for t in sub), 4),
                "mean_persistent_unclipped_frac": round(
                    statistics.mean(t["persistent_unclipped_frac"] for t in sub), 4
                ),
                "mean_glare_sweep_excess": round(
                    statistics.mean(t["glare_sweep_excess"] for t in sub), 4
                ),
                "mean_mask_churn_rate": round(
                    statistics.mean(t["mask_churn_rate"] for t in sub), 5
                ),
                "mean_masked_underexposed_frac": round(
                    statistics.mean(t["masked_underexposed_frac"] for t in sub), 4
                ),
                "mean_masked_min_channel_dn": round(
                    statistics.mean(t["masked_min_channel_dn"] for t in sub), 2
                ),
                "mean_unmasked_luma_ac_ratio": round(
                    statistics.mean(t["unmasked_luma_ac_ratio"] for t in sub), 5
                ),
                "mean_masked_luma_ac_ratio": round(
                    statistics.mean(t["masked_luma_ac_ratio"] for t in sub), 5
                ),
                "mean_unmasked_chroma_mod_index": round(
                    statistics.mean(t["unmasked_chroma_mod_index"] for t in sub), 5
                ),
                "mean_masked_chroma_mod_index": round(
                    statistics.mean(t["masked_chroma_mod_index"] for t in sub), 5
                ),
            }
        out[cond_key] = by_tone
    return out


def summarize_nopulse(nopulse_rows: list[dict]) -> dict:
    """Summarize false-pulse acceptance rates on matched no-pulse clips."""
    out = {}
    for cond_key in CONDITIONS:
        cond_rows = [r for r in nopulse_rows if r["condition"] == cond_key]
        methods_out = {}
        for method in METHODS:
            by_tone = {}
            total_sched = 0
            total_false = 0
            all_reasons: dict[str, int] = {}
            for tone_key in ("mst_1_3", "mst_4_7", "mst_8_10"):
                sub = [r for r in cond_rows if r["tone"] == tone_key]
                n_sched = len(sub)
                n_false = 0
                reasons: dict[str, int] = {}
                for r in sub:
                    est = r["estimates"][method]
                    if est["bpm"] is not None:
                        n_false += 1
                    else:
                        for reason in est["reasons"]:
                            reasons[reason] = reasons.get(reason, 0) + 1
                            all_reasons[reason] = all_reasons.get(reason, 0) + 1
                total_sched += n_sched
                total_false += n_false
                by_tone[tone_key] = {
                    "scheduled": n_sched,
                    "false_accepts": n_false,
                    "false_accept_rate": round(n_false / n_sched, 4) if n_sched else None,
                    "reasons": dict(sorted(reasons.items())),
                }
            rates = [v["false_accept_rate"] for v in by_tone.values() if v["false_accept_rate"] is not None]
            methods_out[method] = {
                "scheduled": total_sched,
                "false_accepts": total_false,
                "false_accept_rate": round(total_false / total_sched, 4) if total_sched else None,
                "false_accept_rate_gap": round(max(rates) - min(rates), 4) if len(rates) >= 2 else None,
                "reasons": dict(sorted(all_reasons.items())),
                "by_tone": by_tone,
            }
        out[cond_key] = {
            "description": CONDITIONS[cond_key]["description"],
            "methods": methods_out,
        }
    return out


def run_all() -> dict:
    """Run matched synthetic study and score pulse clips via mirrxor-bench/1 stress scorer."""
    pulse_records, pulse_rows, nopulse_rows = build_synthetic_study()
    raws = [json.loads(json.dumps(r)) for r in pulse_records]
    validated = bench_schema.validate_records(raws)
    bench_report = bench_score.score(
        validated,
        baseline="pos_unmasked",
        baseline_condition="diffuse_clean",
        min_group_people=5,
        seed=42,
        resamples=500,
    )
    held = bench_report["splits"]["held_out_people"]
    return {
        "synthetic_study": {
            "note": (
                "Synthetic 2D-ROI optical simulation only (pulse and matched no-pulse clips); "
                "display flicker excluded; no human recordings, cameras, or private data."
            ),
            "display_flicker_excluded": True,
            "grid_shape": [GRID_H, GRID_W],
            "people_per_tone": 8,
            "total_people": 24,
            "windows_per_person": 2,
            "pulse_records": len(pulse_records),
            "matched_nopulse_clips": len(nopulse_rows),
            "conditions": list(CONDITIONS.keys()),
            "methods": list(METHODS),
            "thresholds": {
                "clip_dn": CLIP_DN,
                "clip_exit_dn": CLIP_EXIT_DN,
                "underexposed_dn": UNDEREXPOSED_DN,
                "min_channel_dn": MIN_CHANNEL_DN,
                "max_underexposed_frac": MAX_UNDEREXPOSED_FRAC,
                "min_unclipped_frac": MIN_UNCLIPPED_FRAC,
                "union_min_clip_frames": UNION_MIN_CLIP_FRAMES,
                "max_whole_window_clip_frac": MAX_WHOLE_WINDOW_CLIP_FRAC,
                "max_glare_sweep_excess": MAX_GLARE_SWEEP_EXCESS,
                "max_mask_churn_rate": MAX_MASK_CHURN_RATE,
                "max_luma_ac_ratio": MAX_LUMA_AC_RATIO,
                "max_chroma_mod_index": MAX_CHROMA_MOD_INDEX,
                "max_p95_frame_diff_dn": MAX_P95_FRAME_DIFF_DN,
            },
            "seed": 202604,
        },
        "bench_pulse_report": {
            "schema": bench_report["schema"],
            "baseline_method": bench_report["baseline_method"],
            "baseline_condition": bench_report["baseline_condition"],
            "inputs": bench_report["inputs"],
            "conditions": {
                cond: {
                    "arms": {
                        arm: {
                            k: v
                            for k, v in stats.items()
                            if k
                            in (
                                "scheduled",
                                "n",
                                "coverage",
                                "abstentions",
                                "people_without_estimates",
                                "mae",
                                "person_macro_mae",
                                "within_5",
                                "within_5_rate",
                                "over_10",
                                "over_10_rate",
                                "reasons",
                            )
                        }
                        for arm, stats in block["arms"].items()
                    },
                    "versus_baseline": {
                        arm: {
                            k: v
                            for k, v in pair.items()
                            if k
                            in (
                                "shared_windows",
                                "shared_people",
                                "delta_mae",
                                "delta_mae_ci95",
                                "arm_better",
                                "ties",
                                "arm_worse",
                            )
                        }
                        for arm, pair in block["versus_baseline"].items()
                    },
                    "subgroups": block["subgroups"],
                }
                for cond, block in held["conditions"].items()
            },
            "condition_vs_baseline_compression": held["compression"],
        },
        "matched_nopulse_audit": summarize_nopulse(nopulse_rows),
        "exposure_telemetry_pulse": summarize_telemetry(pulse_rows),
        "exposure_telemetry_nopulse": summarize_telemetry(nopulse_rows),
    }


def main() -> None:
    report = run_all()
    out_path = Path(__file__).with_name("results.json")
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
