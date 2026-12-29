"""Zero-weight respiratory rate estimators for shoulder and upper-chest video.

Pure Python standard library implementation (Python 3.9+) designed for
offline, deterministic synthetic testing and Mac CPU prototyping without
external model weights or third-party dependencies.

Implements interpretable zero-weight estimators on 2D grayscale
shoulder/upper-chest ROI sequences plus explicit abstention gates:
  1. vertical_profile_fft (closest spectral baseline):
     Tracks vertical luminance-profile shift in bilateral shoulder + upper-chest
     ROIs (matching Massaroni / Bartula / resPyre profile1D baselines), applies
     0.10-0.50 Hz bandpass filtering, and takes the Hann-windowed DFT peak.
  2. compensated_onset_hybrid (speech-aware baseline from 08b9e43):
     Subtracts a rigid reference ROI (head/background common-mode sway),
     checks bilateral shoulder coherence, masks brief unilateral gesture
     transients, and estimates respiratory rate from asymmetric inspiratory
     upstroke onsets (`60 * (N - 1) / (t_last - t_first)`) so non-stationary,
     sawtooth-like speech breathing does not trigger FFT harmonic doubling.
  3. motion_abstention_hybrid (predeclared motion-abstention prototype):
     Addresses the 08b9e43 non-rigid symmetric shoulder-bobbing failure with
     predeclared physiological excursion/downward-velocity ceilings, symmetric
     non-harmonic dual-tone interference gating, and narrowband onset-spectrum
     consistency checks (3-ROI drop-in), plus an optional 4-ROI upper-chest /
     sternum kinematic coupling mode (`upper_chest`) for spatial consistency.
  4. amplitude_cap_only (naive single-gate 3-ROI ablation):
     Adds only a bilateral RMS ceiling to `compensated_onset_hybrid` to
     isolate what a simple pixel-amplitude threshold can and cannot solve.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import mean, median
from typing import Dict, List, Optional, Sequence, Tuple

MIN_BPM = 6.0   # 0.10 Hz
MAX_BPM = 30.0  # 0.50 Hz
BPM_STEP = 0.25


@dataclass(frozen=True)
class MotionAbstentionConfig:
    """Predeclared, physically motivated thresholds for non-rigid motion abstention.

    Frozen from README §1.3 webcam clavicular kinematics (~0.1-0.6 px normal
    clavicular elevation vs >=0.75-15 px shrugs/bobbing) and first-principles
    two-tone spectral/correlation geometry before evaluating on new seeds.
    """

    # Gate 1 (3-ROI physiological clavicular excursion & expiratory speed ceiling)
    max_bilateral_rms_px: float = 0.45
    max_excursion_p95_p05_px: float = 1.35
    max_downward_vel_p90_px_s: float = 1.05
    # Gate 2 (symmetric non-harmonic competing periodic motion)
    symmetry_ratio_cutoff: float = 1.55
    min_competing_peak_sep_bpm: float = 3.0
    harmonic_exclusion_tol_bpm: float = 2.0
    max_nonharmonic_peak_ratio: float = 0.20
    min_dual_peak_concentration: float = 0.72
    # Gate 3 (narrowband onset-vs-dominant-spectrum consistency)
    min_narrowband_concentration: float = 0.45
    max_onset_spectrum_diff_bpm: float = 2.0
    # Optional 4-ROI spatial coupling (shoulders vs central upper-chest / sternum)
    min_shoulder_chest_coherence: float = 0.78
    max_shoulder_to_chest_rms_ratio: float = 1.65
    min_chest_rms_px: float = 0.003


def _vertical_profile(patch: Sequence[Sequence[float]]) -> List[float]:
    """Average each row across columns to obtain a 1D vertical intensity profile."""
    if not patch:
        return []
    return [sum(row) / len(row) if row else 0.0 for row in patch]


def _subpixel_vertical_shift(
    prev_profile: Sequence[float],
    curr_profile: Sequence[float],
    eps: float = 1e-6,
) -> Tuple[float, float]:
    """Estimate vertical shift (pixels, positive = upward) via 1D optical-flow gradient.

    Uses the 1D Brightness Constancy Equation on interior rows:
        I(y, t+1) - I(y, t) ~= -dy * dI/dy
    Least-squares solution:
        dy = -sum((I_t1 - I_t0) * g_y) / (sum(g_y^2) + eps)
    Returns (shift_px, mean_gradient_energy).
    """
    n = min(len(prev_profile), len(curr_profile))
    if n < 5:
        return 0.0, 0.0
    num = 0.0
    den = 0.0
    for r in range(1, n - 1):
        gy = 0.5 * (
            (prev_profile[r + 1] - prev_profile[r - 1])
            + (curr_profile[r + 1] - curr_profile[r - 1])
        ) * 0.5
        dt = curr_profile[r] - prev_profile[r]
        num += dt * gy
        den += gy * gy
    mean_energy = den / max(1, n - 2)
    if mean_energy < 1e-4:
        return 0.0, mean_energy
    # Negative sign converts downward row-index motion into upward chest elevation.
    shift_px = num / (den + eps)
    return shift_px, mean_energy


def _moving_average(values: Sequence[float], half_width: int) -> List[float]:
    """Symmetric zero-phase boxcar smoother with edge clamping."""
    n = len(values)
    if n == 0 or half_width <= 0:
        return list(values)
    out: List[float] = []
    prefix = [0.0] * (n + 1)
    for i, v in enumerate(values):
        prefix[i + 1] = prefix[i] + v
    for i in range(n):
        lo = max(0, i - half_width)
        hi = min(n, i + half_width + 1)
        out.append((prefix[hi] - prefix[lo]) / (hi - lo))
    return out


def _bandpass_smooth(signal: Sequence[float], fps: float) -> List[float]:
    """Simple zero-phase bandpass (~0.10-0.55 Hz) using cascaded moving averages."""
    n = len(signal)
    if n < 10:
        return [0.0] * n
    # High-pass: subtract ~12 s trend (passes >= 0.083 Hz)
    hp_hw = max(1, int(round(fps * 6.0)))
    trend = _moving_average(signal, hp_hw)
    detrended = [s - t for s, t in zip(signal, trend)]
    # Low-pass: 2-pass ~0.6 s smoother (attenuates > 0.7 Hz motion & sensor noise)
    lp_hw = max(1, int(round(fps * 0.30)))
    sm = _moving_average(detrended, lp_hw)
    sm = _moving_average(sm, lp_hw)
    return sm


def _std(values: Sequence[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    m = sum(values) / n
    var = sum((v - m) ** 2 for v in values) / n
    return math.sqrt(var)


def _pearson(a: Sequence[float], b: Sequence[float]) -> float:
    n = min(len(a), len(b))
    if n < 3:
        return 0.0
    ma = sum(a[:n]) / n
    mb = sum(b[:n]) / n
    num = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    da = math.sqrt(sum((a[i] - ma) ** 2 for i in range(n)))
    db = math.sqrt(sum((b[i] - mb) ** 2 for i in range(n)))
    if da < 1e-9 or db < 1e-9:
        return 0.0
    return num / (da * db)


def _hann_spectrum(
    signal: Sequence[float],
    fps: float,
    min_bpm: float = MIN_BPM,
    max_bpm: float = MAX_BPM,
    step_bpm: float = BPM_STEP,
) -> Tuple[List[float], List[float]]:
    """Compute Hann-windowed power spectrum over the respiratory BPM grid."""
    n = len(signal)
    if n < 4:
        return [], []
    m = sum(signal) / n
    windowed = [
        (signal[i] - m) * 0.5 * (1.0 - math.cos(2.0 * math.pi * i / (n - 1)))
        for i in range(n)
    ]
    bpms: List[float] = []
    powers: List[float] = []
    k = 0
    while True:
        bpm = min_bpm + k * step_bpm
        if bpm > max_bpm + 1e-9:
            break
        freq_hz = bpm / 60.0
        omega = 2.0 * math.pi * freq_hz / fps
        re = 0.0
        im = 0.0
        for i, x in enumerate(windowed):
            ang = omega * i
            re += x * math.cos(ang)
            im -= x * math.sin(ang)
        bpms.append(bpm)
        powers.append(re * re + im * im)
        k += 1
    return bpms, powers


def _spectral_concentration(powers: Sequence[float], peak_idx: int, half_bins: int = 4) -> float:
    """Fraction of in-band power within +/- half_bins (default +/-1.0 bpm) of peak."""
    total = sum(powers)
    if total <= 1e-12:
        return 0.0
    lo = max(0, peak_idx - half_bins)
    hi = min(len(powers), peak_idx + half_bins + 1)
    return sum(powers[lo:hi]) / total


def _extract_roi_displacement_series(
    frames: Sequence[Sequence[Sequence[float]]],
) -> Tuple[List[float], float, float]:
    """Integrate frame-to-frame sub-pixel vertical shift into a displacement series.

    Returns (cumulative_displacement_px, mean_gradient_energy, frozen_fraction).
    """
    n = len(frames)
    if n < 2:
        return [0.0] * n, 0.0, 1.0
    profiles = [_vertical_profile(f) for f in frames]
    disp = [0.0]
    energies: List[float] = []
    frozen_steps = 0
    for i in range(1, n):
        shift, energy = _subpixel_vertical_shift(profiles[i - 1], profiles[i])
        energies.append(energy)
        diff_max = max(abs(a - b) for a, b in zip(profiles[i], profiles[i - 1]))
        if diff_max < 1e-6:
            frozen_steps += 1
        disp.append(disp[-1] + shift)
    return disp, (mean(energies) if energies else 0.0), frozen_steps / max(1, n - 1)


def _check_structural_gates(
    timestamps_s: Sequence[float],
    left_frames: Sequence[Sequence[Sequence[float]]],
    right_frames: Sequence[Sequence[Sequence[float]]],
    min_duration_s: float = 19.0,
    max_gap_s: float = 0.25,
) -> Tuple[List[str], float]:
    """Shared structural input checks before any signal estimation."""
    reasons: List[str] = []
    n = len(timestamps_s)
    if n != len(left_frames) or n != len(right_frames) or n < 30:
        reasons.append("insufficient_frames")
        return reasons, 0.0
    dts = [timestamps_s[i] - timestamps_s[i - 1] for i in range(1, n)]
    if any(dt <= 0.0 for dt in dts):
        reasons.append("nonmonotonic_timestamps")
    if max(dts) > max_gap_s:
        reasons.append("timestamp_gap")
    duration_s = timestamps_s[-1] - timestamps_s[0]
    if duration_s < min_duration_s:
        reasons.append("short_window")
    fps = (n - 1) / duration_s if duration_s > 0 else 0.0
    if fps < 5.0:
        reasons.append("low_fps")
    return reasons, fps


def estimate_vertical_profile_fft(
    timestamps_s: Sequence[float],
    left_shoulder: Sequence[Sequence[Sequence[float]]],
    right_shoulder: Sequence[Sequence[Sequence[float]]],
    rigid_ref: Optional[Sequence[Sequence[Sequence[float]]]] = None,
    min_duration_s: float = 19.0,
) -> Dict[str, object]:
    """Closest zero-weight baseline: pooled shoulder vertical motion + Hann FFT peak."""
    del rigid_ref  # Baseline does not perform rigid-reference subtraction.
    reasons, fps = _check_structural_gates(
        timestamps_s, left_shoulder, right_shoulder, min_duration_s=min_duration_s
    )
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons}

    disp_l, energy_l, frozen_l = _extract_roi_displacement_series(left_shoulder)
    disp_r, energy_r, frozen_r = _extract_roi_displacement_series(right_shoulder)

    if min(energy_l, energy_r) < 1e-3:
        reasons.append("low_roi_contrast")
    if max(frozen_l, frozen_r) > 0.80:
        reasons.append("frozen_video")
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons}

    pooled = [0.5 * (a + b) for a, b in zip(disp_l, disp_r)]
    filtered = _bandpass_smooth(pooled, fps)
    sig_std = _std(filtered)
    if sig_std < 0.003:
        return {"bpm": None, "quality": 0.0, "reasons": ["insufficient_motion"]}

    # Guard against severe broadband motion (step velocity > 1.8 px/frame on >25% frames)
    vel = [abs(pooled[i] - pooled[i - 1]) for i in range(1, len(pooled))]
    burst_frac = sum(1 for v in vel if v > 0.65) / max(1, len(vel))
    if burst_frac > 0.25:
        return {"bpm": None, "quality": 0.0, "reasons": ["excessive_motion"]}

    bpms, powers = _hann_spectrum(filtered, fps)
    peak_idx = max(range(len(powers)), key=lambda i: powers[i])
    conc = _spectral_concentration(powers, peak_idx, half_bins=4)
    if conc < 0.14:
        return {"bpm": None, "quality": round(conc, 4), "reasons": ["low_spectral_concentration"]}

    return {
        "bpm": round(bpms[peak_idx], 2),
        "quality": round(conc, 4),
        "reasons": [],
    }


def _detect_inspiratory_onsets(
    signal: Sequence[float],
    timestamps_s: Sequence[float],
    fps: float,
    valid_mask: Sequence[bool],
) -> List[float]:
    """Detect asymmetric inspiratory upstroke events (robust to sawtooth speech breathing).

    Speech breathing exhibits brisk, short inspirations (~0.3-0.7 s) followed by
    long, variable expirations (2-9 s). Detecting local positive-slope bursts
    paired with sustained local peak prominence avoids FFT harmonic doubling.
    """
    n = len(signal)
    if n < 15:
        return []
    # Smooth slightly to compute stable inspiratory velocity (~0.35 s window)
    sm_hw = max(1, int(round(fps * 0.20)))
    sm = _moving_average(signal, sm_hw)

    # First derivative (upward velocity in px/s) over ~0.27 s stride
    stride = max(1, int(round(fps * 0.25)))
    vel = [0.0] * n
    for i in range(stride, n):
        dt = timestamps_s[i] - timestamps_s[i - stride]
        if dt > 0:
            vel[i] = (sm[i] - sm[i - stride]) / dt

    # Robust scale from valid frames using IQR / MAD-like quantile
    valid_pos = sorted(v for v, ok in zip(vel, valid_mask) if ok and v > 0.0)
    if len(valid_pos) < 10:
        return []
    q75 = valid_pos[int(0.75 * (len(valid_pos) - 1))]
    q95 = valid_pos[int(0.95 * (len(valid_pos) - 1))]
    vel_thresh = max(0.035, 0.38 * q95, 0.85 * q75)

    # Find local maxima of positive velocity separated by >= 1.8 s (<= 33 bpm)
    min_sep_frames = max(2, int(round(fps * 1.8)))
    look = max(2, int(round(fps * 0.35)))
    candidates: List[Tuple[int, float]] = []
    for i in range(look, n - look):
        if not valid_mask[i]:
            continue
        v = vel[i]
        if v < vel_thresh:
            continue
        if all(v >= vel[j] for j in range(i - look, i + look + 1)):
            # Verify meaningful upward excursion from local trough to local peak
            pre_lo = max(0, i - int(round(fps * 0.8)))
            post_hi = min(n, i + int(round(fps * 1.0)))
            excursion = max(sm[i:post_hi]) - min(sm[pre_lo : i + 1])
            if excursion >= 0.025:
                candidates.append((i, v))

    # Non-maximum suppression within min_sep_frames
    selected: List[int] = []
    for idx, val in sorted(candidates, key=lambda x: -x[1]):
        if all(abs(idx - s) >= min_sep_frames for s in selected):
            selected.append(idx)
    selected.sort()
    return [timestamps_s[i] for i in selected]


def estimate_compensated_onset_hybrid(
    timestamps_s: Sequence[float],
    left_shoulder: Sequence[Sequence[Sequence[float]]],
    right_shoulder: Sequence[Sequence[Sequence[float]]],
    rigid_ref: Optional[Sequence[Sequence[Sequence[float]]]] = None,
    min_duration_s: float = 19.0,
) -> Dict[str, object]:
    """Speech-aware estimator: rigid-sway subtraction + bilateral coherence + onset counting."""
    reasons, fps = _check_structural_gates(
        timestamps_s, left_shoulder, right_shoulder, min_duration_s=min_duration_s
    )
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons}

    disp_l, energy_l, frozen_l = _extract_roi_displacement_series(left_shoulder)
    disp_r, energy_r, frozen_r = _extract_roi_displacement_series(right_shoulder)

    if min(energy_l, energy_r) < 1e-3:
        reasons.append("low_roi_contrast")
    if max(frozen_l, frozen_r) > 0.80:
        reasons.append("frozen_video")
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons}

    # Subtract common-mode rigid translation if reference ROI has usable contrast
    if rigid_ref is not None and len(rigid_ref) == len(timestamps_s):
        disp_ref, energy_ref, _ = _extract_roi_displacement_series(rigid_ref)
        if energy_ref >= 1e-3:
            disp_l = [a - r for a, r in zip(disp_l, disp_ref)]
            disp_r = [b - r for b, r in zip(disp_r, disp_ref)]

    # Clamp brief transient spikes per side before bandpass filtering
    n = len(disp_l)
    valid_mask = [True] * n
    masked_count = 0
    clean_l = [disp_l[0]]
    clean_r = [disp_r[0]]
    step_cap = 0.22  # px/frame (~3.3 px/s at 15 fps, well above breathing)
    for i in range(1, n):
        dl = disp_l[i] - disp_l[i - 1]
        dr = disp_r[i] - disp_r[i - 1]
        asym = abs(dl - dr)
        is_artifact = max(abs(dl), abs(dr)) > step_cap or asym > 0.16
        if is_artifact:
            valid_mask[i] = False
            masked_count += 1
            # Hold previous clean value during transient artifact step
            clean_l.append(clean_l[-1])
            clean_r.append(clean_r[-1])
        else:
            clean_l.append(clean_l[-1] + dl)
            clean_r.append(clean_r[-1] + dr)

    masked_frac = masked_count / max(1, n - 1)
    if masked_frac > 0.25:
        return {
            "bpm": None,
            "quality": round(max(0.0, 1.0 - masked_frac), 4),
            "reasons": ["excessive_motion"],
        }

    filt_l = _bandpass_smooth(clean_l, fps)
    filt_r = _bandpass_smooth(clean_r, fps)

    coherence = _pearson(filt_l, filt_r)
    if coherence < 0.35:
        return {
            "bpm": None,
            "quality": round(max(0.0, coherence), 4),
            "reasons": ["low_bilateral_coherence"],
        }

    pooled = [0.5 * (a + b) for a, b in zip(filt_l, filt_r)]
    if _std(pooled) < 0.003:
        return {"bpm": None, "quality": 0.0, "reasons": ["insufficient_motion"]}

    # Primary rate from inspiratory onset intervals (matches MirrXor peak-to-peak formula)
    onsets = _detect_inspiratory_onsets(pooled, timestamps_s, fps, valid_mask)
    if len(onsets) < 3:
        return {
            "bpm": None,
            "quality": round(max(0.0, coherence * (1.0 - masked_frac)), 4),
            "reasons": ["insufficient_breaths"],
        }

    span_s = onsets[-1] - onsets[0]
    if span_s <= 0.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["insufficient_breaths"]}

    bpm = 60.0 * (len(onsets) - 1) / span_s
    if bpm < MIN_BPM or bpm > MAX_BPM:
        return {
            "bpm": None,
            "quality": round(max(0.0, coherence * (1.0 - masked_frac)), 4),
            "reasons": ["out_of_band_rate"],
        }

    # Check physiological interval regularity only loosely (speech allows high CV,
    # reject only degenerate clustered bursts with median IBI < 1.8 s)
    ibis = [onsets[i] - onsets[i - 1] for i in range(1, len(onsets))]
    if median(ibis) < 1.8:
        return {"bpm": None, "quality": 0.0, "reasons": ["burst_artifact"]}

    quality = max(0.0, min(1.0, coherence * (1.0 - masked_frac)))
    return {
        "bpm": round(bpm, 2),
        "quality": round(quality, 4),
        "reasons": [],
        "detected_onsets": len(onsets),
    }


def _quantile(sorted_vals: Sequence[float], q: float) -> float:
    """Linearly interpolated quantile on a pre-sorted non-empty sequence."""
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_vals[0]
    pos = max(0.0, min(1.0, q)) * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _directional_velocity_p90(
    signal: Sequence[float],
    timestamps_s: Sequence[float],
    fps: float,
) -> Tuple[float, float]:
    """Return 90th-percentile upward (inspiratory) and downward (expiratory) speeds (px/s)."""
    n = len(signal)
    if n < 10:
        return 0.0, 0.0
    sm_hw = max(1, int(round(fps * 0.20)))
    sm = _moving_average(signal, sm_hw)
    stride = max(1, int(round(fps * 0.25)))
    pos_v: List[float] = []
    neg_v: List[float] = []
    for i in range(stride, n):
        dt = timestamps_s[i] - timestamps_s[i - stride]
        if dt <= 0.0:
            continue
        v = (sm[i] - sm[i - stride]) / dt
        if v > 0.0:
            pos_v.append(v)
        elif v < 0.0:
            neg_v.append(-v)
    pos_v.sort()
    neg_v.sort()
    return _quantile(pos_v, 0.90), _quantile(neg_v, 0.90)


def _spectral_interference_metrics(
    signal: Sequence[float],
    fps: float,
    cfg: MotionAbstentionConfig,
) -> Dict[str, float]:
    """Compute primary peak concentration and strongest non-harmonic competing peak."""
    bpms, powers = _hann_spectrum(signal, fps)
    if not powers:
        return {
            "primary_peak_bpm": 0.0,
            "primary_concentration": 0.0,
            "secondary_peak_bpm": 0.0,
            "nonharmonic_peak_ratio": 0.0,
            "dual_peak_concentration": 0.0,
        }
    p1_idx = max(range(len(powers)), key=lambda i: powers[i])
    f1 = bpms[p1_idx]
    p1 = powers[p1_idx]
    c1 = _spectral_concentration(powers, p1_idx, half_bins=4)

    p2_idx: Optional[int] = None
    p2 = 0.0
    harmonics = (2.0 * f1, 3.0 * f1, 0.5 * f1, f1 / 3.0)
    for i in range(1, len(powers) - 1):
        if powers[i] >= powers[i - 1] and powers[i] >= powers[i + 1]:
            f = bpms[i]
            if abs(f - f1) < cfg.min_competing_peak_sep_bpm:
                continue
            if any(abs(f - h) <= cfg.harmonic_exclusion_tol_bpm for h in harmonics):
                continue
            if powers[i] > p2:
                p2 = powers[i]
                p2_idx = i

    if p2_idx is None or p1 <= 1e-12:
        r21 = 0.0
        c12 = c1
        f2 = 0.0
    else:
        r21 = p2 / p1
        c2 = _spectral_concentration(powers, p2_idx, half_bins=4)
        c12 = min(1.0, c1 + c2)
        f2 = bpms[p2_idx]

    return {
        "primary_peak_bpm": round(f1, 2),
        "primary_concentration": round(c1, 4),
        "secondary_peak_bpm": round(f2, 2),
        "nonharmonic_peak_ratio": round(r21, 4),
        "dual_peak_concentration": round(c12, 4),
    }


def _extract_compensated_bilateral(
    timestamps_s: Sequence[float],
    left_shoulder: Sequence[Sequence[Sequence[float]]],
    right_shoulder: Sequence[Sequence[Sequence[float]]],
    rigid_ref: Optional[Sequence[Sequence[Sequence[float]]]] = None,
    min_duration_s: float = 19.0,
) -> Tuple[Optional[Dict[str, object]], Optional[Dict[str, object]]]:
    """Shared rigid-compensated, artifact-masked bilateral shoulder preprocessing.

    Returns (None, preprocessed_dict) on success or (abstention_result, None) on failure.
    """
    reasons, fps = _check_structural_gates(
        timestamps_s, left_shoulder, right_shoulder, min_duration_s=min_duration_s
    )
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons}, None

    disp_l, energy_l, frozen_l = _extract_roi_displacement_series(left_shoulder)
    disp_r, energy_r, frozen_r = _extract_roi_displacement_series(right_shoulder)

    if min(energy_l, energy_r) < 1e-3:
        reasons.append("low_roi_contrast")
    if max(frozen_l, frozen_r) > 0.80:
        reasons.append("frozen_video")
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons}, None

    disp_ref: Optional[List[float]] = None
    if rigid_ref is not None and len(rigid_ref) == len(timestamps_s):
        cand_ref, energy_ref, _ = _extract_roi_displacement_series(rigid_ref)
        if energy_ref >= 1e-3:
            disp_ref = cand_ref
            disp_l = [a - r for a, r in zip(disp_l, disp_ref)]
            disp_r = [b - r for b, r in zip(disp_r, disp_ref)]

    n = len(disp_l)
    valid_mask = [True] * n
    masked_count = 0
    clean_l = [disp_l[0]]
    clean_r = [disp_r[0]]
    step_cap = 0.22
    for i in range(1, n):
        dl = disp_l[i] - disp_l[i - 1]
        dr = disp_r[i] - disp_r[i - 1]
        asym = abs(dl - dr)
        is_artifact = max(abs(dl), abs(dr)) > step_cap or asym > 0.16
        if is_artifact:
            valid_mask[i] = False
            masked_count += 1
            clean_l.append(clean_l[-1])
            clean_r.append(clean_r[-1])
        else:
            clean_l.append(clean_l[-1] + dl)
            clean_r.append(clean_r[-1] + dr)

    masked_frac = masked_count / max(1, n - 1)
    if masked_frac > 0.25:
        return (
            {
                "bpm": None,
                "quality": round(max(0.0, 1.0 - masked_frac), 4),
                "reasons": ["excessive_motion"],
            },
            None,
        )

    filt_l = _bandpass_smooth(clean_l, fps)
    filt_r = _bandpass_smooth(clean_r, fps)

    coherence = _pearson(filt_l, filt_r)
    if coherence < 0.35:
        return (
            {
                "bpm": None,
                "quality": round(max(0.0, coherence), 4),
                "reasons": ["low_bilateral_coherence"],
            },
            None,
        )

    pooled = [0.5 * (a + b) for a, b in zip(filt_l, filt_r)]
    pooled_rms = _std(pooled)
    if pooled_rms < 0.003:
        return {"bpm": None, "quality": 0.0, "reasons": ["insufficient_motion"]}, None

    return None, {
        "fps": fps,
        "disp_ref": disp_ref,
        "valid_mask": valid_mask,
        "masked_frac": masked_frac,
        "coherence": coherence,
        "pooled": pooled,
        "pooled_rms": pooled_rms,
    }


def estimate_amplitude_cap_hybrid(
    timestamps_s: Sequence[float],
    left_shoulder: Sequence[Sequence[Sequence[float]]],
    right_shoulder: Sequence[Sequence[Sequence[float]]],
    rigid_ref: Optional[Sequence[Sequence[Sequence[float]]]] = None,
    min_duration_s: float = 19.0,
    max_bilateral_rms_px: float = 0.45,
) -> Dict[str, object]:
    """Naive 3-ROI single-gate ablation: compensated_onset_hybrid + bilateral RMS ceiling."""
    abstain, prep = _extract_compensated_bilateral(
        timestamps_s, left_shoulder, right_shoulder, rigid_ref=rigid_ref, min_duration_s=min_duration_s
    )
    if abstain is not None or prep is None:
        return abstain or {"bpm": None, "quality": 0.0, "reasons": ["internal_error"]}

    pooled = prep["pooled"]
    pooled_rms = float(prep["pooled_rms"])
    fps = float(prep["fps"])
    valid_mask = prep["valid_mask"]
    coherence = float(prep["coherence"])
    masked_frac = float(prep["masked_frac"])

    if pooled_rms > max_bilateral_rms_px:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["excess_shoulder_excursion"],
            "diagnostics": {"bilateral_rms_px": round(pooled_rms, 4)},
        }

    onsets = _detect_inspiratory_onsets(pooled, timestamps_s, fps, valid_mask)
    if len(onsets) < 3:
        return {
            "bpm": None,
            "quality": round(max(0.0, coherence * (1.0 - masked_frac)), 4),
            "reasons": ["insufficient_breaths"],
        }

    span_s = onsets[-1] - onsets[0]
    if span_s <= 0.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["insufficient_breaths"]}

    bpm = 60.0 * (len(onsets) - 1) / span_s
    if bpm < MIN_BPM or bpm > MAX_BPM:
        return {
            "bpm": None,
            "quality": round(max(0.0, coherence * (1.0 - masked_frac)), 4),
            "reasons": ["out_of_band_rate"],
        }

    ibis = [onsets[i] - onsets[i - 1] for i in range(1, len(onsets))]
    if median(ibis) < 1.8:
        return {"bpm": None, "quality": 0.0, "reasons": ["burst_artifact"]}

    quality = max(0.0, min(1.0, coherence * (1.0 - masked_frac)))
    return {
        "bpm": round(bpm, 2),
        "quality": round(quality, 4),
        "reasons": [],
        "detected_onsets": len(onsets),
        "diagnostics": {"bilateral_rms_px": round(pooled_rms, 4)},
    }


def estimate_motion_abstention_hybrid(
    timestamps_s: Sequence[float],
    left_shoulder: Sequence[Sequence[Sequence[float]]],
    right_shoulder: Sequence[Sequence[Sequence[float]]],
    rigid_ref: Optional[Sequence[Sequence[Sequence[float]]]] = None,
    upper_chest: Optional[Sequence[Sequence[Sequence[float]]]] = None,
    min_duration_s: float = 19.0,
    config: MotionAbstentionConfig = MotionAbstentionConfig(),
) -> Dict[str, object]:
    """Predeclared motion-abstention prototype addressing 08b9e43 non-rigid shoulder bobbing.

    When `upper_chest` is omitted (3-ROI drop-in mode), enforces three predeclared
    abstention gates on the rigid-compensated bilateral shoulder trajectory:
      1. Physiological clavicular excursion & sustained downward-velocity bounds.
      2. Symmetric non-harmonic dual-tone interference detection.
      3. Narrowband onset-vs-dominant-spectrum consistency.

    When `upper_chest` (sternum/manubrium ROI) is supplied (4-ROI spatial-coupling
    mode), replaces the camera-distance-dependent pixel amplitude ceiling with
    shoulder-to-chest coherence and RMS ratio gates while retaining Gates 2-3.
    """
    abstain, prep = _extract_compensated_bilateral(
        timestamps_s, left_shoulder, right_shoulder, rigid_ref=rigid_ref, min_duration_s=min_duration_s
    )
    if abstain is not None or prep is None:
        return abstain or {"bpm": None, "quality": 0.0, "reasons": ["internal_error"]}

    pooled: List[float] = prep["pooled"]  # type: ignore[assignment]
    pooled_rms = float(prep["pooled_rms"])
    fps = float(prep["fps"])
    valid_mask: List[bool] = prep["valid_mask"]  # type: ignore[assignment]
    coherence = float(prep["coherence"])
    masked_frac = float(prep["masked_frac"])
    disp_ref: Optional[List[float]] = prep["disp_ref"]  # type: ignore[assignment]

    sorted_pooled = sorted(pooled)
    excursion_p95_p05 = _quantile(sorted_pooled, 0.95) - _quantile(sorted_pooled, 0.05)
    up_vel_p90, down_vel_p90 = _directional_velocity_p90(pooled, timestamps_s, fps)
    vel_asym = up_vel_p90 / max(down_vel_p90, 1e-6)
    is_symmetric = vel_asym < config.symmetry_ratio_cutoff
    spec = _spectral_interference_metrics(pooled, fps, config)

    diagnostics: Dict[str, object] = {
        "mode": "4roi_chest_coupled" if upper_chest is not None else "3roi_kinematic",
        "bilateral_rms_px": round(pooled_rms, 4),
        "excursion_p95_p05_px": round(excursion_p95_p05, 4),
        "up_vel_p90_px_s": round(up_vel_p90, 4),
        "down_vel_p90_px_s": round(down_vel_p90, 4),
        "velocity_asymmetry": round(vel_asym, 3),
        "primary_peak_bpm": spec["primary_peak_bpm"],
        "primary_concentration": spec["primary_concentration"],
        "nonharmonic_peak_ratio": spec["nonharmonic_peak_ratio"],
        "dual_peak_concentration": spec["dual_peak_concentration"],
    }

    gate_reasons: List[str] = []

    if upper_chest is None:
        # Gate 1 (3-ROI): physiological clavicular excursion & sustained expiratory speed
        if (
            pooled_rms > config.max_bilateral_rms_px
            or excursion_p95_p05 > config.max_excursion_p95_p05_px
        ):
            gate_reasons.append("excess_shoulder_excursion")
        if down_vel_p90 > config.max_downward_vel_p90_px_s:
            gate_reasons.append("excess_downward_velocity")
    else:
        # Spatial coupling gate (4-ROI): verify shoulders track central upper chest
        if len(upper_chest) != len(timestamps_s):
            gate_reasons.append("invalid_chest_roi_length")
        else:
            disp_c, energy_c, frozen_c = _extract_roi_displacement_series(upper_chest)
            if energy_c < 1e-3 or frozen_c > 0.80:
                gate_reasons.append("low_chest_roi_quality")
            else:
                if disp_ref is not None:
                    disp_c = [c - r for c, r in zip(disp_c, disp_ref)]
                clean_c = [disp_c[0]]
                for i in range(1, len(disp_c)):
                    dc = disp_c[i] - disp_c[i - 1]
                    if not valid_mask[i] or abs(dc) > 0.22:
                        clean_c.append(clean_c[-1])
                    else:
                        clean_c.append(clean_c[-1] + dc)
                filt_c = _bandpass_smooth(clean_c, fps)
                chest_rms = _std(filt_c)
                diagnostics["chest_rms_px"] = round(chest_rms, 4)
                if chest_rms < config.min_chest_rms_px:
                    gate_reasons.append("insufficient_chest_signal")
                else:
                    sc_coherence = _pearson(pooled, filt_c)
                    sc_ratio = pooled_rms / chest_rms
                    diagnostics["shoulder_chest_coherence"] = round(sc_coherence, 4)
                    diagnostics["shoulder_to_chest_rms_ratio"] = round(sc_ratio, 4)
                    if sc_coherence < config.min_shoulder_chest_coherence:
                        gate_reasons.append("shoulder_chest_decoherence")
                    if sc_ratio > config.max_shoulder_to_chest_rms_ratio:
                        gate_reasons.append("shoulder_chest_ratio_excess")

    # Gate 2: symmetric non-harmonic competing periodic motion (dual-tone bobbing)
    if (
        is_symmetric
        and spec["nonharmonic_peak_ratio"] >= config.max_nonharmonic_peak_ratio
        and spec["dual_peak_concentration"] >= config.min_dual_peak_concentration
    ):
        gate_reasons.append("competing_periodic_motion")

    if gate_reasons:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": gate_reasons,
            "diagnostics": diagnostics,
        }

    onsets = _detect_inspiratory_onsets(pooled, timestamps_s, fps, valid_mask)
    if len(onsets) < 3:
        return {
            "bpm": None,
            "quality": round(max(0.0, coherence * (1.0 - masked_frac)), 4),
            "reasons": ["insufficient_breaths"],
            "diagnostics": diagnostics,
        }

    span_s = onsets[-1] - onsets[0]
    if span_s <= 0.0:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["insufficient_breaths"],
            "diagnostics": diagnostics,
        }

    bpm = 60.0 * (len(onsets) - 1) / span_s
    if bpm < MIN_BPM or bpm > MAX_BPM:
        return {
            "bpm": None,
            "quality": round(max(0.0, coherence * (1.0 - masked_frac)), 4),
            "reasons": ["out_of_band_rate"],
            "diagnostics": diagnostics,
        }

    ibis = [onsets[i] - onsets[i - 1] for i in range(1, len(onsets))]
    if median(ibis) < 1.8:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["burst_artifact"],
            "diagnostics": diagnostics,
        }

    # Gate 3: narrowband onset-vs-dominant-spectrum consistency (catches beating drift)
    if (
        is_symmetric
        and spec["primary_concentration"] >= config.min_narrowband_concentration
        and abs(bpm - spec["primary_peak_bpm"]) > config.max_onset_spectrum_diff_bpm
    ):
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["onset_spectrum_mismatch"],
            "diagnostics": diagnostics,
        }

    quality = max(0.0, min(1.0, coherence * (1.0 - masked_frac)))
    return {
        "bpm": round(bpm, 2),
        "quality": round(quality, 4),
        "reasons": [],
        "detected_onsets": len(onsets),
        "diagnostics": diagnostics,
    }
