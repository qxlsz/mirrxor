"""Synthetic skin-tone and illumination optical simulator and evaluator for MirrXor.

Pure Python standard-library module (no third-party dependencies, no camera, no
participant data). Models consumer laptop webcam rPPG under dichromatic skin
reflection across objective ITA/MST pigmentation strata and paired illumination
confounds, then evaluates MirrXor's exact POS algorithm, CHROM, and a linearized
confound-guarded POS variant via MirrXor's mirrxor-bench/1 scoring schema.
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
TARGET_FPS = 30.0
SAMPLES = int(WINDOW_S * TARGET_FPS)  # 600 frames
POS_WIN = 48  # 1.6 s at 30 Hz, matching mirror.py and browser/site/signal.js
BPM_MIN = 42
BPM_MAX = 180
QUALITY_MIN = 0.18
AMP_MIN = 1e-4

# Objective pigmentation bands aligned with FDA Jan 2025 draft guidance (MST + ITA).
# Diffuse RGB albedos represent relative visible reflectance (R, G, B) under D65
# before camera exposure; pulsatile modulation vector u_p follows hemoglobin
# absorption (strongest in G ~540-570 nm, weaker in B, weakest in R).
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

# Paired consumer laptop illumination / ISP conditions.
CONDITIONS = {
    "diffuse_300lux": {
        "description": "Steady diffuse 300 lux, 5000K, locked AE/AWB, minimal glare",
        "lux": 300.0,
        "exposure_scale": 1.0,
        "illuminant_rgb": (1.00, 1.00, 0.98),
        "specular_gain": 1.0,
        "fps_actual": 30.0,
        "flicker_hz": 0.0,
        "flicker_depth": 0.0,
        "flicker_rgb": (0.0, 0.0, 0.0),
        "screen_hz": 0.0,
        "screen_depth": 0.0,
        "screen_rgb": (0.0, 0.0, 0.0),
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.00035,
    },
    "low_lux_40": {
        "description": "Dim room ~40 lux with UVC ISO gain boost and 8-bit floor",
        "lux": 40.0,
        "exposure_scale": 0.24,
        "illuminant_rgb": (0.96, 0.98, 1.04),
        "specular_gain": 1.0,
        "fps_actual": 29.9,
        "flicker_hz": 0.0,
        "flicker_depth": 0.0,
        "flicker_rgb": (0.0, 0.0, 0.0),
        "screen_hz": 0.0,
        "screen_depth": 0.0,
        "screen_rgb": (0.0, 0.0, 0.0),
        "ae_gain_boost": 3.8,
        "read_noise_lin": 0.0014,
    },
    "mixed_flicker": {
        "description": "Mixed overhead 120 Hz LED + steady cool laptop screen at 29.6 fps droop (aliases to 1.60 Hz / 96 BPM)",
        "lux": 220.0,
        "exposure_scale": 0.90,
        "illuminant_rgb": (1.02, 0.99, 0.92),
        "specular_gain": 1.2,
        "fps_actual": 29.6,
        "flicker_hz": 120.0,
        "flicker_depth": 0.065,
        "flicker_rgb": (1.15, 0.96, 0.55),
        "screen_hz": 0.0,
        "screen_depth": 0.0,
        "screen_rgb": (0.0, 0.0, 0.0),
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "screen_ae_pump": {
        "description": "Smooth 1.15 Hz (69 BPM) cool display luminance swing + unlocked AE drift",
        "lux": 160.0,
        "exposure_scale": 0.82,
        "illuminant_rgb": (0.94, 0.99, 1.08),
        "specular_gain": 1.3,
        "fps_actual": 30.0,
        "flicker_hz": 0.0,
        "flicker_depth": 0.0,
        "flicker_rgb": (0.0, 0.0, 0.0),
        "screen_hz": 1.15,
        "screen_depth": 0.045,
        "screen_rgb": (0.72, 0.95, 1.32),
        "ae_gain_boost": 1.5,
        "read_noise_lin": 0.0005,
    },
    "specular_glare": {
        "description": "Directional lamp/window specular glare with partial highlight clipping",
        "lux": 650.0,
        "exposure_scale": 1.35,
        "illuminant_rgb": (1.04, 1.00, 0.95),
        "specular_gain": 6.5,
        "fps_actual": 30.0,
        "flicker_hz": 0.0,
        "flicker_depth": 0.0,
        "flicker_rgb": (0.0, 0.0, 0.0),
        "screen_hz": 0.0,
        "screen_depth": 0.0,
        "screen_rgb": (0.0, 0.0, 0.0),
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.0004,
    },
}


def ita_degrees(l_star: float, b_star: float) -> float:
    """Individual Typology Angle in degrees (Chardon et al. 1991; Del Bino 2013)."""
    return math.degrees(math.atan2(l_star - 50.0, b_star))


def aliased_frequency_hz(signal_hz: float, sample_fps: float) -> float:
    """Fold a continuous sinusoidal frequency into [0, sample_fps / 2]."""
    if signal_hz <= 0.0 or sample_fps <= 0.0:
        return 0.0
    rem = signal_hz % sample_fps
    if rem > sample_fps / 2.0:
        rem = sample_fps - rem
    return rem


def linear_to_srgb_u8(val: float) -> int:
    """Standard IEC 61966-2-1 sRGB transfer function with 8-bit quantization."""
    c = max(0.0, min(1.0, val))
    if c <= 0.0031308:
        s = 12.92 * c
    else:
        s = 1.055 * (c ** (1.0 / 2.4)) - 0.055
    return int(round(max(0.0, min(1.0, s)) * 255.0))


def srgb_u8_to_linear(dn: float) -> float:
    """Inverse IEC 61966-2-1 sRGB transfer from [0, 255] digital count to linear [0, 1]."""
    s = max(0.0, min(1.0, dn / 255.0))
    if s <= 0.04045:
        return s / 12.92
    return ((s + 0.055) / 1.055) ** 2.4


def _mean(xs: list[float]) -> float:
    return math.fsum(xs) / len(xs)


def _std(xs: list[float]) -> float:
    m = _mean(xs)
    return math.sqrt(math.fsum((x - m) ** 2 for x in xs) / len(xs))


def pos(rgb_series: list[tuple[float, float, float]]) -> list[float]:
    """MirrXor-exact POS (Wang et al. 2017): 48-frame sliding normalization + OLA."""
    n = len(rgb_series)
    out = [0.0] * n
    for i in range(n - POS_WIN + 1):
        block = rgb_series[i : i + POS_WIN]
        means = [max(1.0, _mean([c[k] for c in block])) for k in range(3)]
        s = []
        d = []
        for c in block:
            r = c[0] / means[0]
            g = c[1] / means[1]
            b = c[2] / means[2]
            s.append(g - b)
            d.append(g + b - 2.0 * r)
        scale = _std(s) / max(1e-9, _std(d))
        p = [s[k] + scale * d[k] for k in range(POS_WIN)]
        pm = _mean(p)
        for k in range(POS_WIN):
            out[i + k] += (p[k] - pm) / POS_WIN
    return out


def chrom(rgb_series: list[tuple[float, float, float]]) -> list[float]:
    """CHROM baseline (de Haan & Jeanne 2013): 48-frame sliding chrominance + OLA."""
    n = len(rgb_series)
    out = [0.0] * n
    for i in range(n - POS_WIN + 1):
        block = rgb_series[i : i + POS_WIN]
        means = [max(1.0, _mean([c[k] for c in block])) for k in range(3)]
        xs = []
        ys = []
        for c in block:
            r = c[0] / means[0]
            g = c[1] / means[1]
            b = c[2] / means[2]
            xs.append(3.0 * r - 2.0 * g)
            ys.append(1.5 * r + g - 1.5 * b)
        alpha = _std(xs) / max(1e-9, _std(ys))
        p = [xs[k] - alpha * ys[k] for k in range(POS_WIN)]
        pm = _mean(p)
        for k in range(POS_WIN):
            out[i + k] += (p[k] - pm) / POS_WIN
    return out


# Precompute Hann window and exact Goertzel coefficients for 600-sample
# 1800-point DFT at integer bins 42..180 BPM (identical to mirror.py rfft).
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


def _resample_to_30hz(
    times: list[float],
    rgb_rows: list[tuple[float, float, float]],
) -> list[tuple[float, float, float]]:
    """Linearly interpolate timestamped RGB means to the 30 Hz [0, 20) grid."""
    out = []
    j = 0
    last = len(times) - 1
    for i in range(SAMPLES):
        t = i / TARGET_FPS
        while j + 1 <= last and times[j + 1] <= t:
            j += 1
        if j >= last or times[j + 1] == times[j]:
            out.append(rgb_rows[min(j, last)])
        else:
            w = (t - times[j]) / (times[j + 1] - times[j])
            a = rgb_rows[j]
            b = rgb_rows[j + 1]
            out.append(
                (
                    a[0] + (b[0] - a[0]) * w,
                    a[1] + (b[1] - a[1]) * w,
                    a[2] + (b[2] - a[2]) * w,
                )
            )
    return out


def simulate_window(
    tone_key: str,
    cond_key: str,
    true_bpm: float,
    rng: random.Random,
    roi_patches: int = 8,
) -> dict:
    """Simulate one 20 s consumer laptop webcam ROI trace + confound telemetry.

    Models spatial averaging across `roi_patches` sub-patches (with localized
    specular glare & per-pixel 8-bit sRGB quantization), melanin-dependent
    diffuse reflectance, dichromatic pulse modulation, mixed-spectrum flicker,
    screen/AE luminance swing, and sensor shot + read noise.
    """
    tone = TONE_BANDS[tone_key]
    cond = CONDITIONS[cond_key]
    fps = cond["fps_actual"]
    n_frames = int(math.ceil(WINDOW_S * fps)) + 2
    hr_hz = true_bpm / 60.0
    phase = rng.uniform(0.0, 2.0 * math.pi)
    flicker_phase = rng.uniform(0.0, 2.0 * math.pi)
    screen_phase = rng.uniform(0.0, 2.0 * math.pi)

    # Individual physiological/optical variation within band.
    albedo_jitter = rng.uniform(0.92, 1.08)
    pulse_jitter = rng.uniform(0.85, 1.15)
    # 2 of 8 sub-patches sit on specular forehead/cheek zones.
    spec_cutoff = max(1, roi_patches // 4)
    patch_spec_weights = [2.4 if p < spec_cutoff else 0.72 for p in range(roi_patches)]

    times = []
    rgb_u8_means = []
    clipped_samples = 0
    total_channel_samples = 0
    underexposed_samples = 0

    for idx in range(n_frames):
        t = idx / fps
        times.append(t)
        # Physiological blood-volume pulse (fundamental + mild dicrotic 2nd harmonic).
        pulse = math.sin(2.0 * math.pi * hr_hz * t + phase) + 0.25 * math.sin(
            4.0 * math.pi * hr_hz * t + 2.0 * phase + 0.5
        )
        # Chromatic ambient flicker + smooth screen/AE swing.
        f_wave = (
            cond["flicker_depth"] * math.sin(2.0 * math.pi * cond["flicker_hz"] * t + flicker_phase)
            if cond["flicker_hz"] > 0
            else 0.0
        )
        s_wave = (
            cond["screen_depth"] * math.sin(2.0 * math.pi * cond["screen_hz"] * t + screen_phase)
            if cond["screen_hz"] > 0
            else 0.0
        )

        acc = [0.0, 0.0, 0.0]
        for p_idx in range(roi_patches):
            spec_w = patch_spec_weights[p_idx]
            for c in range(3):
                illum = cond["illuminant_rgb"][c] * (
                    1.0 + f_wave * cond["flicker_rgb"][c] + s_wave * cond["screen_rgb"][c]
                )
                diffuse = (
                    tone["diffuse_rgb"][c]
                    * albedo_jitter
                    * (1.0 + tone["pulse_ac_dc"][c] * pulse_jitter * pulse)
                )
                specular = tone["specular_base"] * cond["specular_gain"] * spec_w
                lin = cond["exposure_scale"] * illum * (diffuse + specular)
                # Shot noise scales with sqrt(signal * gain); read noise scales with gain.
                shot_sigma = math.sqrt(max(lin, 1e-6) * cond["ae_gain_boost"]) * 0.0022
                noise = rng.gauss(0.0, shot_sigma + cond["read_noise_lin"] * cond["ae_gain_boost"])
                u8 = linear_to_srgb_u8(lin + noise)
                if u8 >= 254:
                    clipped_samples += 1
                if u8 <= 28:
                    underexposed_samples += 1
                total_channel_samples += 1
                acc[c] += u8
        rgb_u8_means.append((acc[0] / roi_patches, acc[1] / roi_patches, acc[2] / roi_patches))

    grid_rgb = _resample_to_30hz(times, rgb_u8_means)

    # Measurable confound telemetry (computed strictly from video + capture metadata,
    # NEVER from reference HR).
    channel_means = [_mean([c[k] for c in grid_rgb]) for k in range(3)]
    luma_series = [0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] for c in grid_rgb]
    luma_mean = max(1e-6, _mean(luma_series))
    luma_ac_ratio = _std(luma_series) / luma_mean
    # Chromatic modulation index: difference between blue/red normalized temporal std
    # and green normalized temporal std — elevated under mixed-spectrum flicker or screen swing.
    norm_stds = [_std([c[k] for c in grid_rgb]) / max(1.0, channel_means[k]) for k in range(3)]
    chroma_mod_index = max(abs(norm_stds[2] - norm_stds[0]), abs(norm_stds[2] - norm_stds[1]))
    # Mirror v0.1 frame-to-frame color jump gate (95th percentile abs diff across channels).
    diffs = sorted(
        abs(grid_rgb[i + 1][k] - grid_rgb[i][k])
        for i in range(len(grid_rgb) - 1)
        for k in range(3)
    )
    p95_frame_diff = diffs[int(0.95 * (len(diffs) - 1))]

    telemetry = {
        "lux_nominal": cond["lux"],
        "fps_actual": fps,
        "aliased_flicker_hz": round(aliased_frequency_hz(cond["flicker_hz"], fps), 4),
        "mean_rgb_dn": [round(v, 2) for v in channel_means],
        "min_channel_dn": round(min(channel_means), 2),
        "clip_frac": round(clipped_samples / total_channel_samples, 4),
        "underexposed_frac": round(underexposed_samples / total_channel_samples, 4),
        "luma_ac_ratio": round(luma_ac_ratio, 5),
        "chroma_mod_index": round(chroma_mod_index, 5),
        "p95_frame_diff_dn": round(p95_frame_diff, 3),
    }
    return {"rgb": grid_rgb, "telemetry": telemetry}


def evaluate_window(sim: dict) -> list[dict]:
    """Run POS (Mirror exact), CHROM, and linearized+confound-guarded POS."""
    rgb = sim["rgb"]
    tel = sim["telemetry"]
    mirror_motion_fail = tel["p95_frame_diff_dn"] > 5.0

    results = []

    # 1. MirrXor exact POS baseline (sRGB, mirror.py gates only).
    if mirror_motion_fail:
        results.append({"method": "pos", "bpm": None, "reasons": ["motion"], "quality": 0.0})
    else:
        wave = pos(rgb)
        bpm, qual, amp = hann_spectrum_bpm(wave)
        if amp < AMP_MIN or qual < QUALITY_MIN:
            results.append(
                {"method": "pos", "bpm": None, "reasons": ["insufficient_signal"], "quality": round(qual, 4)}
            )
        else:
            results.append({"method": "pos", "bpm": float(bpm), "reasons": [], "quality": round(qual, 4)})

    # 2. CHROM baseline (de Haan & Jeanne 2013, mirror.py gates only).
    if mirror_motion_fail:
        results.append({"method": "chrom", "bpm": None, "reasons": ["motion"], "quality": 0.0})
    else:
        wave = chrom(rgb)
        bpm, qual, amp = hann_spectrum_bpm(wave)
        if amp < AMP_MIN or qual < QUALITY_MIN:
            results.append(
                {"method": "chrom", "bpm": None, "reasons": ["insufficient_signal"], "quality": round(qual, 4)}
            )
        else:
            results.append({"method": "chrom", "bpm": float(bpm), "reasons": [], "quality": round(qual, 4)})

    # 3. Linearized + measurable-confound-guarded POS.
    # Uses ONLY reference-free image/telemetry signals:
    # - inverse-sRGB linearization before POS (scaled to 0..255 linear units)
    # - explicit confound gates: severe underexposure, specular clipping, and
    #   macroscopic luminance/chromatic illumination modulation.
    guard_reasons = []
    if mirror_motion_fail:
        guard_reasons.append("motion")
    if tel["min_channel_dn"] < 30.0 or tel["underexposed_frac"] > 0.20:
        guard_reasons.append("underexposed_roi")
    if tel["clip_frac"] > 0.05:
        guard_reasons.append("specular_clipping")
    if tel["luma_ac_ratio"] > 0.015 or tel["chroma_mod_index"] > 0.008:
        guard_reasons.append("illumination_modulation")

    if guard_reasons:
        results.append(
            {
                "method": "pos_linear_guarded",
                "bpm": None,
                "reasons": sorted(guard_reasons),
                "quality": 0.0,
            }
        )
    else:
        lin_rgb = [
            (
                srgb_u8_to_linear(c[0]) * 255.0,
                srgb_u8_to_linear(c[1]) * 255.0,
                srgb_u8_to_linear(c[2]) * 255.0,
            )
            for c in rgb
        ]
        wave = pos(lin_rgb)
        bpm, qual, amp = hann_spectrum_bpm(wave)
        if amp < AMP_MIN or qual < QUALITY_MIN:
            results.append(
                {
                    "method": "pos_linear_guarded",
                    "bpm": None,
                    "reasons": ["insufficient_signal"],
                    "quality": round(qual, 4),
                }
            )
        else:
            results.append(
                {
                    "method": "pos_linear_guarded",
                    "bpm": float(bpm),
                    "reasons": [],
                    "quality": round(qual, 4),
                }
            )

    return results


def build_synthetic_study(
    people_per_tone: int = 8,
    windows_per_person: int = 3,
    seed: int = 202601,
) -> tuple[list[dict], list[dict]]:
    """Generate a paired synthetic skin-tone x illumination study.

    Each person is assigned one objective pigmentation band (balanced across
    mst_1_3, mst_4_7, mst_8_10; 24 people total) and evaluated across all 5
    paired illumination conditions on identical ground-truth heart rates.
    """
    rng = random.Random(seed)
    records = []
    telemetry_rows = []
    pid_num = 1
    for tone_key in ("mst_1_3", "mst_4_7", "mst_8_10"):
        for _ in range(people_per_tone):
            person_id = f"SYN{pid_num:02d}"
            pid_num += 1
            base_hr = rng.uniform(56.0, 94.0)
            for w_idx in range(windows_per_person):
                # Avoid landing directly on the 69 or 96 BPM confound tones by sampling
                # realistic resting/mild-recovery HRs with modest per-window variation.
                true_bpm = round(max(52.0, min(112.0, base_hr + rng.uniform(-6.0, 8.0))), 1)
                wid = f"{person_id}-d1-w{w_idx + 1}"
                for cond_key in CONDITIONS:
                    sim = simulate_window(tone_key, cond_key, true_bpm, rng)
                    estimates = evaluate_window(sim)
                    records.append(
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
                            "estimates": estimates,
                        }
                    )
                    telemetry_rows.append(
                        {
                            "tone": tone_key,
                            "condition": cond_key,
                            "reference_bpm": true_bpm,
                            "telemetry": sim["telemetry"],
                            "estimates": {e["method"]: e for e in estimates},
                        }
                    )
    return records, telemetry_rows


def audit_disparities(telemetry_rows: list[dict]) -> dict:
    """Compute per-condition x tone metrics including coverage gap and silent failures."""
    methods = ("pos", "chrom", "pos_linear_guarded")
    by_cond = {}
    for cond_key in CONDITIONS:
        cond_rows = [r for r in telemetry_rows if r["condition"] == cond_key]
        cond_out = {}
        for method in methods:
            tones_out = {}
            for tone_key in ("mst_1_3", "mst_4_7", "mst_8_10"):
                sub = [r for r in cond_rows if r["tone"] == tone_key]
                n_total = len(sub)
                errs = []
                over_10 = 0
                reasons = {}
                for r in sub:
                    est = r["estimates"][method]
                    if est["bpm"] is None:
                        for reason in est["reasons"]:
                            reasons[reason] = reasons.get(reason, 0) + 1
                    else:
                        err = abs(est["bpm"] - r["reference_bpm"])
                        errs.append(err)
                        if err > 10.0:
                            over_10 += 1
                n_acc = len(errs)
                tones_out[tone_key] = {
                    "scheduled": n_total,
                    "accepted": n_acc,
                    "coverage": round(n_acc / n_total, 4) if n_total else None,
                    "mae_bpm": round(statistics.mean(errs), 3) if errs else None,
                    "over_10_count": over_10,
                    "confident_failure_rate": round(over_10 / n_acc, 4) if n_acc else None,
                    "reasons": dict(sorted(reasons.items())),
                }
            covs = [v["coverage"] for v in tones_out.values() if v["coverage"] is not None]
            maes = [v["mae_bpm"] for v in tones_out.values() if v["mae_bpm"] is not None]
            cond_out[method] = {
                "by_tone": tones_out,
                "coverage_gap": round(max(covs) - min(covs), 4) if len(covs) >= 2 else None,
                "mae_gap_bpm": round(max(maes) - min(maes), 3) if len(maes) >= 2 else None,
                "total_confident_failures": sum(v["over_10_count"] for v in tones_out.values()),
            }
        # Summarize observable confound telemetry per condition x tone.
        tel_summary = {}
        for tone_key in ("mst_1_3", "mst_4_7", "mst_8_10"):
            sub = [r["telemetry"] for r in cond_rows if r["tone"] == tone_key]
            tel_summary[tone_key] = {
                "mean_min_channel_dn": round(statistics.mean(t["min_channel_dn"] for t in sub), 2),
                "mean_clip_frac": round(statistics.mean(t["clip_frac"] for t in sub), 4),
                "mean_underexposed_frac": round(statistics.mean(t["underexposed_frac"] for t in sub), 4),
                "mean_luma_ac_ratio": round(statistics.mean(t["luma_ac_ratio"] for t in sub), 5),
                "mean_chroma_mod_index": round(statistics.mean(t["chroma_mod_index"] for t in sub), 5),
                "max_p95_frame_diff_dn": round(max(t["p95_frame_diff_dn"] for t in sub), 3),
            }
        by_cond[cond_key] = {
            "description": CONDITIONS[cond_key]["description"],
            "telemetry": tel_summary,
            "methods": cond_out,
        }
    return by_cond


def run_all() -> dict:
    """Run synthetic study, validate with mirrxor-bench/1, and return aggregate report."""
    records, telemetry_rows = build_synthetic_study()
    # Round-trip through JSON strings to verify strict mirrxor-bench/1 serialization.
    raws = [json.loads(json.dumps(r)) for r in records]
    validated = bench_schema.validate_records(raws)
    bench_report = bench_score.score(
        validated,
        baseline="pos",
        baseline_condition="diffuse_300lux",
        min_group_people=5,
        seed=42,
        resamples=500,
    )
    disparities = audit_disparities(telemetry_rows)
    return {
        "synthetic_study": {
            "note": "Synthetic optical-physics simulation only; no human recordings or private data.",
            "people_per_tone": 8,
            "total_people": 24,
            "windows_per_person": 3,
            "conditions": list(CONDITIONS.keys()),
            "seed": 202601,
            "aliasing_check": {
                "mains_60hz_led_120hz_at_29_6fps_hz": round(aliased_frequency_hz(120.0, 29.6), 4),
                "mains_60hz_led_120hz_at_29_6fps_bpm": round(aliased_frequency_hz(120.0, 29.6) * 60.0, 2),
                "mains_50hz_led_100hz_at_24_5fps_hz": round(aliased_frequency_hz(100.0, 24.5), 4),
                "mains_50hz_led_100hz_at_24_5fps_bpm": round(aliased_frequency_hz(100.0, 24.5) * 60.0, 2),
            },
        },
        "bench_summary": {
            "schema": bench_report["schema"],
            "inputs": bench_report["inputs"],
            "held_out_baseline_subgroups": bench_report["splits"]["held_out_people"]["subgroups"],
            "held_out_condition_subgroups": {
                c: block["subgroups"]
                for c, block in bench_report["splits"]["held_out_people"]["conditions"].items()
            },
            "held_out_conditions": {
                c: {
                    arm: {
                        k: v
                        for k, v in stats.items()
                        if k in ("scheduled", "n", "coverage", "mae", "within_5",
                                 "within_5_rate", "over_10", "over_10_rate", "reasons")
                    }
                    for arm, stats in block["arms"].items()
                }
                for c, block in bench_report["splits"]["held_out_people"]["conditions"].items()
            },
        },
        "condition_by_tone_audit": disparities,
    }


def main() -> None:
    report = run_all()
    out_path = Path(__file__).with_name("results.json")
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
