"""Pure-stdlib facial rPPG respiration (6-30 BrPM) & sway-lighting veto.

Opt-in research helper ported from `origin/qxlsz/sprint-breath-bg-veto` and
`a7d6cc2:experiments/ppg_respiration/breath_veto.mjs`. Zero third-party
dependencies (Python 3.9+ stdlib only, numpy-free) and zero coupling to
`PulseDecoder` v0.4 or default `mac_app` capture.

Non-diagnostic research-only output: estimates optical breathing rate (rRR) in
6-30 BrPM via POS-derived RIIV/RIAV/RSA 2-of-3 consensus, cross-cue
disagreement veto, candidate-locked static background/wall spill veto, and
3-ROI facial spatial phase / specular-gradient / chromaticity coherence.
Fails closed on non-finite (NaN/Inf), clipped/saturated, dark, frozen, short,
gapped, or missing-ROI windows.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from statistics import median
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

RESEARCH_ONLY_LABEL: str = "non_diagnostic_research_only"
RESEARCH_ONLY_NOTICE: str = (
    "Research-only optical respiration estimate (6-30 BrPM); "
    "not a medical or diagnostic measurement."
)
FACIAL_ROI_NAMES: Tuple[str, ...] = ("forehead", "left_cheek", "right_cheek")


@dataclass(frozen=True)
class RPPGRespirationConfig:
    """Frozen pure-stdlib signal-processing and QC gates for facial rPPG RR."""

    resp_min_bpm: float = 6.0
    resp_max_bpm: float = 30.0
    bpm_step: float = 0.25
    cardiac_min_hz: float = 0.60   # 36 bpm (captures bradycardia down to 36 bpm)
    cardiac_max_hz: float = 3.20   # 192 bpm
    pos_window_s: float = 1.6      # Wang et al. 2017 POS temporal window
    min_pulse_snr_db: float = 3.0  # Cardiac band SNR gate for beat-derived cues
    min_cardiac_concentration: float = 0.22
    min_valid_beats: int = 28      # In a 60 s window
    max_ibi_outlier_frac: float = 0.15
    min_riiv_rms: float = 0.0004   # 0.04% normalized green DC modulation floor
    min_riav_cv: float = 0.015     # 1.5% pulse amplitude modulation CV floor
    min_rsa_rms_ms: float = 5.0    # 5.0 ms bandpassed IBI RMS floor
    resample_hz: float = 4.0       # Uniform resampling rate for beat-to-beat RIAV/RSA
    min_resp_concentration: float = 0.22  # Power within +/- 1.0 bpm of spectral peak
    rppg_consensus_tol_bpm: float = 2.0   # >=2 of 3 rPPG cues agreeing within 2.0 bpm
    max_gap_s: float = 0.25
    min_duration_s: float = 55.0


@dataclass(frozen=True)
class FusionConfig:
    """Frozen cross-cue disagreement-veto fusion parameters."""

    disagreement_veto_tol_bpm: float = 2.0
    motion_weight: float = 0.50
    rppg_weight: float = 0.50
    beat_nyquist_safety_ratio: float = 0.48


@dataclass(frozen=True)
class BackgroundReferenceVetoConfig:
    """Frozen pure-stdlib thresholds for static background/wall spill reference veto."""

    resp_min_bpm: float = 6.0
    resp_max_bpm: float = 30.0
    bpm_step: float = 0.25
    decimate_factor: int = 6              # 30 fps -> 5.0 Hz post-bandpass (Nyquist 150 bpm)
    candidate_match_tol_bpm: float = 1.5  # Match window around candidate RR
    noise_exclude_tol_bpm: float = 2.5    # Exclude +/- 2.5 bpm when estimating off-peak floor
    min_bg_mean_rgb: float = 8.0          # Reject unlit/black background ROI
    max_bg_mean_rgb: float = 250.0        # Reject saturated/clipped background ROI
    max_frozen_frac: float = 0.80
    veto_min_snr_db: float = 8.5          # Peak/off-peak-mean power >= 7.08x at f_cand
    veto_min_abs_corr: float = 0.35       # Zero-lag bandpassed |r(bg_c, face_c)|
    standalone_veto_min_snr_db: float = 12.0
    standalone_veto_min_conc: float = 0.35


@dataclass(frozen=True)
class MultiROICoherenceConfig:
    """Frozen pure-stdlib thresholds for 3-ROI facial spatial phase & specular coherence."""

    resp_min_bpm: float = 6.0
    resp_max_bpm: float = 30.0
    min_roi_mean_rgb: float = 8.0
    max_roi_mean_rgb: float = 250.0
    max_frozen_frac: float = 0.80
    max_spatial_phase_spread_deg: float = 35.0
    min_pairwise_corr: float = 0.55
    max_spatial_gradient_ratio: float = 0.85
    max_chromatic_dispersion: float = 0.28


@dataclass(frozen=True)
class CardiacExtractionResult:
    """Shared POS cardiac extraction & beat-detection state for RIAV/RSA."""

    valid: bool
    reasons: Tuple[str, ...]
    fps: float
    hr_bpm: float
    pulse_snr_db: float
    cardiac_concentration: float
    pulse_signal: Tuple[float, ...]
    peak_times_s: Tuple[float, ...]
    peak_amplitudes: Tuple[float, ...]
    valid_ibi_times_s: Tuple[float, ...]
    valid_ibis_s: Tuple[float, ...]
    ibi_outlier_frac: float


# ---------------------------------------------------------------------------
# Fail-closed finite validators
# ---------------------------------------------------------------------------


def _is_finite_number(val: Any) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _all_finite_timestamps(timestamps_s: Sequence[float]) -> bool:
    for t in timestamps_s:
        if not _is_finite_number(t):
            return False
    return True


def _all_finite_rgb(rgb_series: Sequence[Tuple[float, float, float]]) -> bool:
    for sample in rgb_series:
        try:
            if len(sample) != 3:
                return False
            r, g, b = sample[0], sample[1], sample[2]
        except TypeError:
            return False
        if not (_is_finite_number(r) and _is_finite_number(g) and _is_finite_number(b)):
            return False
    return True


# ---------------------------------------------------------------------------
# Pure-stdlib signal processing primitives
# ---------------------------------------------------------------------------


def mean_val(values: Sequence[float]) -> float:
    n = len(values)
    return sum(values) / n if n > 0 else 0.0


def std_val(values: Sequence[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    m = sum(values) / n
    return math.sqrt(sum((v - m) ** 2 for v in values) / n)


def _butterworth_biquad_lowpass(cutoff_hz: float, fs: float) -> Tuple[float, float, float, float, float]:
    """Return (b0, b1, b2, a1, a2) for a 2nd-order Butterworth lowpass biquad."""
    fc = max(1e-4, min(0.49 * fs, cutoff_hz))
    k = math.tan(math.pi * fc / fs)
    q = math.sqrt(0.5)
    norm = 1.0 / (1.0 + k / q + k * k)
    b0 = k * k * norm
    b1 = 2.0 * b0
    b2 = b0
    a1 = 2.0 * (k * k - 1.0) * norm
    a2 = (1.0 - k / q + k * k) * norm
    return b0, b1, b2, a1, a2


def _butterworth_biquad_highpass(cutoff_hz: float, fs: float) -> Tuple[float, float, float, float, float]:
    """Return (b0, b1, b2, a1, a2) for a 2nd-order Butterworth highpass biquad."""
    fc = max(1e-4, min(0.49 * fs, cutoff_hz))
    k = math.tan(math.pi * fc / fs)
    q = math.sqrt(0.5)
    norm = 1.0 / (1.0 + k / q + k * k)
    b0 = norm
    b1 = -2.0 * norm
    b2 = norm
    a1 = 2.0 * (k * k - 1.0) * norm
    a2 = (1.0 - k / q + k * k) * norm
    return b0, b1, b2, a1, a2


def _apply_biquad(
    signal: Sequence[float],
    coeffs: Tuple[float, float, float, float, float],
) -> List[float]:
    """Apply Direct Form II Transposed biquad filter."""
    b0, b1, b2, a1, a2 = coeffs
    z1 = 0.0
    z2 = 0.0
    out: List[float] = []
    for x in signal:
        y = b0 * x + z1
        z1 = b1 * x - a1 * y + z2
        z2 = b2 * x - a2 * y
        out.append(y)
    return out


def _filtfilt_biquad(
    signal: Sequence[float],
    coeffs: Tuple[float, float, float, float, float],
    pad_len: int,
) -> List[float]:
    """Zero-phase forward-backward biquad filtering with odd-reflected padding."""
    n = len(signal)
    if n < 4:
        return list(signal)
    p = max(1, min(pad_len, n - 1))
    x0 = signal[0]
    xn = signal[-1]
    left_pad = [2.0 * x0 - signal[i] for i in range(p, 0, -1)]
    right_pad = [2.0 * xn - signal[n - 1 - i] for i in range(1, p + 1)]
    padded = left_pad + list(signal) + right_pad

    fwd = _apply_biquad(padded, coeffs)
    fwd.reverse()
    rev = _apply_biquad(fwd, coeffs)
    rev.reverse()
    return rev[p : p + n]


def zero_phase_bandpass(
    signal: Sequence[float],
    fs: float,
    low_hz: float,
    high_hz: float,
) -> List[float]:
    """Zero-phase 4th-order Butterworth bandpass filter (highpass + lowpass)."""
    n = len(signal)
    if n < 12 or fs <= 0.0:
        return [0.0] * n
    m = sum(signal) / n
    centered = [x - m for x in signal]
    pad_len = min(n - 1, max(12, int(round(3.0 * fs))))

    hp_coeffs = _butterworth_biquad_highpass(low_hz, fs)
    hp_out = _filtfilt_biquad(centered, hp_coeffs, pad_len)

    if high_hz < 0.48 * fs:
        lp_coeffs = _butterworth_biquad_lowpass(high_hz, fs)
        bp_out = _filtfilt_biquad(hp_out, lp_coeffs, pad_len)
    else:
        bp_out = hp_out
    return bp_out


def resample_linear(
    timestamps_s: Sequence[float],
    values: Sequence[float],
    grid_s: Sequence[float],
) -> List[float]:
    """Piecewise-linear interpolation onto a monotonically increasing time grid."""
    n = len(timestamps_s)
    if n == 0 or not grid_s:
        return [0.0] * len(grid_s)
    out: List[float] = []
    j = 0
    t_first = timestamps_s[0]
    t_last = timestamps_s[-1]
    for t in grid_s:
        while j + 1 < n and timestamps_s[j + 1] < t:
            j += 1
        if t <= t_first:
            out.append(values[0])
        elif j + 1 >= n or t >= t_last:
            out.append(values[-1])
        else:
            t0 = timestamps_s[j]
            t1 = timestamps_s[j + 1]
            dt = t1 - t0
            if dt <= 1e-12:
                out.append(values[j])
            else:
                alpha = (t - t0) / dt
                out.append(values[j] + alpha * (values[j + 1] - values[j]))
    return out


def goertzel_hann_spectrum(
    signal: Sequence[float],
    fs: float,
    min_hz: float,
    max_hz: float,
    step_hz: float,
) -> Tuple[List[float], List[float]]:
    """Compute Hann-windowed power spectrum over [min_hz, max_hz] using Goertzel."""
    n = len(signal)
    if n < 8 or fs <= 0.0 or step_hz <= 0.0:
        return [], []
    m = sum(signal) / n
    denom = float(n - 1)
    windowed = [
        (signal[i] - m) * 0.5 * (1.0 - math.cos(2.0 * math.pi * i / denom))
        for i in range(n)
    ]

    freqs: List[float] = []
    powers: List[float] = []
    k = 0
    two_pi_over_fs = 2.0 * math.pi / fs
    while True:
        f_hz = min_hz + k * step_hz
        if f_hz > max_hz + 1e-12:
            break
        c = 2.0 * math.cos(two_pi_over_fs * f_hz)
        s_prev = 0.0
        s_prev2 = 0.0
        for x in windowed:
            s = x + c * s_prev - s_prev2
            s_prev2 = s_prev
            s_prev = s
        power = s_prev * s_prev + s_prev2 * s_prev2 - c * s_prev * s_prev2
        freqs.append(f_hz)
        powers.append(max(0.0, power))
        k += 1
    return freqs, powers


def spectral_concentration(
    powers: Sequence[float],
    peak_idx: int,
    half_bins: int = 4,
) -> float:
    """Fraction of total in-band power within +/- half_bins of peak_idx."""
    total = sum(powers)
    if total <= 1e-15:
        return 0.0
    lo = max(0, peak_idx - half_bins)
    hi = min(len(powers), peak_idx + half_bins + 1)
    return sum(powers[lo:hi]) / total


def estimate_cardiac_hr_and_snr(
    pulse: Sequence[float],
    fs: float,
    min_hz: float = 0.60,
    max_hz: float = 3.20,
    step_hz: float = 0.01,
) -> Tuple[float, float, float]:
    """Return (hr_bpm, snr_db, concentration) from cardiac-band Hann spectrum."""
    freqs, powers = goertzel_hann_spectrum(pulse, fs, min_hz, max_hz, step_hz)
    if not powers:
        return 0.0, -40.0, 0.0
    total = sum(powers)
    if total <= 1e-15:
        return 0.0, -40.0, 0.0

    # Restrict fundamental HR search to [0.60, 2.50] Hz (36-150 bpm) to avoid 2nd-harmonic lock
    fund_indices = [i for i, f in enumerate(freqs) if f <= 2.50 + 1e-9]
    if not fund_indices:
        fund_indices = list(range(len(freqs)))
    peak_idx = max(fund_indices, key=lambda i: powers[i])
    f_hr = freqs[peak_idx]

    sig_power = 0.0
    noise_power = 0.0
    bw_fund = 0.12
    bw_harm = 0.18
    for f, p in zip(freqs, powers):
        if abs(f - f_hr) <= bw_fund or abs(f - 2.0 * f_hr) <= bw_harm:
            sig_power += p
        else:
            noise_power += p

    conc = sig_power / total
    snr_ratio = sig_power / max(noise_power, 1e-15)
    snr_db = 10.0 * math.log10(max(snr_ratio, 1e-6))
    return f_hr * 60.0, snr_db, conc


def detect_systolic_peaks_and_troughs(
    timestamps_s: Sequence[float],
    pulse: Sequence[float],
    fs: float,
    hr_bpm_est: float,
) -> Tuple[List[float], List[float], List[float]]:
    """Detect sub-frame interpolated systolic peaks and preceding diastolic troughs.

    Returns (peak_times_s, peak_values, trough_values).
    """
    n = len(pulse)
    if n < 10 or fs <= 0.0:
        return [], [], []

    sig_std = std_val(pulse)
    if sig_std < 1e-9:
        return [], [], []

    expected_period_s = 60.0 / max(36.0, min(180.0, hr_bpm_est if hr_bpm_est > 0 else 72.0))
    # Refractory period avoids double-triggering on the dicrotic notch while allowing RSA
    min_sep_frames = max(3, int(round(fs * max(0.30, 0.58 * expected_period_s))))
    look_frames = max(2, int(round(fs * 0.10)))
    min_height = 0.25 * sig_std

    candidates: List[Tuple[int, float]] = []
    for i in range(look_frames, n - look_frames):
        v = pulse[i]
        if v < min_height:
            continue
        is_max = True
        for j in range(i - look_frames, i + look_frames + 1):
            if pulse[j] > v:
                is_max = False
                break
        if is_max:
            candidates.append((i, v))

    # Greedy amplitude-priority refractory selection
    selected: List[int] = []
    for idx, _ in sorted(candidates, key=lambda kv: -kv[1]):
        if all(abs(idx - s) >= min_sep_frames for s in selected):
            selected.append(idx)
    selected.sort()

    peak_times: List[float] = []
    peak_vals: List[float] = []
    trough_vals: List[float] = []
    trough_search = max(3, int(round(fs * min(0.55 * expected_period_s, 0.65))))

    for idx in selected:
        # 3-point parabolic sub-frame interpolation for systolic peak
        y_m = pulse[idx - 1]
        y_0 = pulse[idx]
        y_p = pulse[idx + 1]
        denom = y_m - 2.0 * y_0 + y_p
        if abs(denom) > 1e-12:
            delta = 0.5 * (y_m - y_p) / denom
            delta = max(-0.5, min(0.5, delta))
            y_interp = y_0 - 0.25 * (y_m - y_p) * delta
        else:
            delta = 0.0
            y_interp = y_0
        t_interp = timestamps_s[idx] + delta / fs

        lo = max(0, idx - trough_search)
        trough_idx = min(range(lo, idx + 1), key=lambda k: pulse[k])
        if 0 < trough_idx < n - 1:
            tm = pulse[trough_idx - 1]
            t0 = pulse[trough_idx]
            tp = pulse[trough_idx + 1]
            td = tm - 2.0 * t0 + tp
            if abs(td) > 1e-12:
                tdelta = max(-0.5, min(0.5, 0.5 * (tm - tp) / td))
                trough_interp = t0 - 0.25 * (tm - tp) * tdelta
            else:
                trough_interp = t0
        else:
            trough_interp = pulse[trough_idx]

        peak_times.append(t_interp)
        peak_vals.append(y_interp)
        trough_vals.append(trough_interp)

    return peak_times, peak_vals, trough_vals


def filter_valid_ibis(
    peak_times_s: Sequence[float],
) -> Tuple[List[float], List[float], float]:
    """Compute inter-beat intervals and reject physiological/local outliers.

    Returns (valid_mid_times_s, valid_ibis_s, outlier_fraction).
    """
    n = len(peak_times_s)
    if n < 4:
        return [], [], 1.0
    raw_mid: List[float] = []
    raw_ibi: List[float] = []
    for i in range(1, n):
        ibi = peak_times_s[i] - peak_times_s[i - 1]
        raw_mid.append(0.5 * (peak_times_s[i] + peak_times_s[i - 1]))
        raw_ibi.append(ibi)

    m = len(raw_ibi)
    valid_t: List[float] = []
    valid_ibi: List[float] = []
    outliers = 0
    for i in range(m):
        ibi = raw_ibi[i]
        lo = max(0, i - 2)
        hi = min(m, i + 3)
        local_med = median(raw_ibi[lo:hi])
        if ibi < 0.30 or ibi > 1.85 or abs(ibi - local_med) > 0.25 * max(local_med, 0.30):
            outliers += 1
        else:
            valid_t.append(raw_mid[i])
            valid_ibi.append(ibi)

    return valid_t, valid_ibi, outliers / max(1, m)


# ---------------------------------------------------------------------------
# Facial rPPG cardiac & respiratory estimators (RIIV, RIAV, RSA, consensus)
# ---------------------------------------------------------------------------


def _check_rgb_structural_gates(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig,
) -> Tuple[List[str], float]:
    reasons: List[str] = []
    n = len(timestamps_s)
    if n != len(rgb_series) or n < 60:
        return ["insufficient_frames"], 0.0
    if not _all_finite_timestamps(timestamps_s) or not _all_finite_rgb(rgb_series):
        return ["non_finite_input"], 0.0
    dts = [timestamps_s[i] - timestamps_s[i - 1] for i in range(1, n)]
    if any(dt <= 0.0 for dt in dts):
        reasons.append("nonmonotonic_timestamps")
    if max(dts) > config.max_gap_s:
        reasons.append("timestamp_gap")
    duration_s = timestamps_s[-1] - timestamps_s[0]
    if duration_s < config.min_duration_s:
        reasons.append("short_window")
    fps = (n - 1) / duration_s if duration_s > 0 else 0.0
    if fps < 12.0:
        reasons.append("low_fps")
    if reasons:
        return reasons, fps

    frozen = 0
    for i in range(1, n):
        r0, g0, b0 = rgb_series[i - 1]
        r1, g1, b1 = rgb_series[i]
        if abs(r1 - r0) < 1e-7 and abs(g1 - g0) < 1e-7 and abs(b1 - b0) < 1e-7:
            frozen += 1
    if frozen / max(1, n - 1) > 0.80:
        reasons.append("frozen_video")
    return reasons, fps


def extract_pos_cardiac(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
) -> CardiacExtractionResult:
    """Extract cardiac pulse waveform via Wang et al. (2017) POS projection."""
    reasons, fps = _check_rgb_structural_gates(timestamps_s, rgb_series, config)
    if reasons:
        return CardiacExtractionResult(
            valid=False,
            reasons=tuple(reasons),
            fps=fps,
            hr_bpm=0.0,
            pulse_snr_db=-40.0,
            cardiac_concentration=0.0,
            pulse_signal=(),
            peak_times_s=(),
            peak_amplitudes=(),
            valid_ibi_times_s=(),
            valid_ibis_s=(),
            ibi_outlier_frac=1.0,
        )

    n = len(rgb_series)
    rs = [p[0] for p in rgb_series]
    gs = [p[1] for p in rgb_series]
    bs = [p[2] for p in rgb_series]

    if min(mean_val(rs), mean_val(gs), mean_val(bs)) <= 1.0:
        return CardiacExtractionResult(
            valid=False,
            reasons=("dark_or_empty_roi",),
            fps=fps,
            hr_bpm=0.0,
            pulse_snr_db=-40.0,
            cardiac_concentration=0.0,
            pulse_signal=(),
            peak_times_s=(),
            peak_amplitudes=(),
            valid_ibi_times_s=(),
            valid_ibis_s=(),
            ibi_outlier_frac=1.0,
        )

    # Windowed POS overlap-add (Wang et al. 2017, Algorithm 1)
    win_len = max(12, int(round(config.pos_window_s * fps)))
    h = [0.0] * n
    counts = [0.0] * n
    stride = max(1, win_len // 4)

    for start in range(0, n, stride):
        end = min(n, start + win_len)
        if end - start < 8:
            break
        mr = mean_val(rs[start:end])
        mg = mean_val(gs[start:end])
        mb = mean_val(bs[start:end])
        if mr <= 1e-6 or mg <= 1e-6 or mb <= 1e-6:
            continue

        s1: List[float] = []
        s2: List[float] = []
        for i in range(start, end):
            rn = rs[i] / mr - 1.0
            gn = gs[i] / mg - 1.0
            bn = bs[i] / mb - 1.0
            # POS projection matrix: [[0, 1, -1], [-2, 1, 1]]
            s1.append(gn - bn)
            s2.append(gn + bn - 2.0 * rn)

        std1 = std_val(s1)
        std2 = std_val(s2)
        alpha = (std1 / std2) if std2 > 1e-12 else 0.0
        seg = [a + alpha * b for a, b in zip(s1, s2)]
        seg_m = mean_val(seg)
        for k, val in enumerate(seg):
            idx = start + k
            h[idx] += val - seg_m
            counts[idx] += 1.0

    pos_raw = [h[i] / counts[i] if counts[i] > 0.0 else 0.0 for i in range(n)]
    pulse = zero_phase_bandpass(
        pos_raw, fs=fps, low_hz=config.cardiac_min_hz, high_hz=config.cardiac_max_hz
    )

    hr_bpm, snr_db, cardiac_conc = estimate_cardiac_hr_and_snr(
        pulse, fs=fps, min_hz=config.cardiac_min_hz, max_hz=config.cardiac_max_hz
    )

    qc_reasons: List[str] = []
    if snr_db < config.min_pulse_snr_db:
        qc_reasons.append("low_pulse_snr")
    if cardiac_conc < config.min_cardiac_concentration:
        qc_reasons.append("low_cardiac_concentration")

    peak_times, peak_vals, trough_vals = detect_systolic_peaks_and_troughs(
        timestamps_s, pulse, fs=fps, hr_bpm_est=hr_bpm
    )
    peak_amps = [pv - tv for pv, tv in zip(peak_vals, trough_vals)]
    valid_ibi_t, valid_ibis, outlier_frac = filter_valid_ibis(peak_times)

    if len(valid_ibis) < config.min_valid_beats:
        qc_reasons.append("insufficient_valid_beats")
    if outlier_frac > config.max_ibi_outlier_frac:
        qc_reasons.append("high_ibi_outlier_rate")

    return CardiacExtractionResult(
        valid=(len(qc_reasons) == 0),
        reasons=tuple(qc_reasons),
        fps=fps,
        hr_bpm=round(hr_bpm, 2),
        pulse_snr_db=round(snr_db, 2),
        cardiac_concentration=round(cardiac_conc, 3),
        pulse_signal=tuple(pulse),
        peak_times_s=tuple(peak_times),
        peak_amplitudes=tuple(peak_amps),
        valid_ibi_times_s=tuple(valid_ibi_t),
        valid_ibis_s=tuple(valid_ibis),
        ibi_outlier_frac=round(outlier_frac, 3),
    )


def _peak_resp_from_series(
    series: Sequence[float],
    fs: float,
    config: RPPGRespirationConfig,
) -> Tuple[Optional[float], float, List[str]]:
    """Compute dominant respiratory BPM and spectral concentration in [6, 30] bpm."""
    freqs, powers = goertzel_hann_spectrum(
        series,
        fs=fs,
        min_hz=config.resp_min_bpm / 60.0,
        max_hz=config.resp_max_bpm / 60.0,
        step_hz=config.bpm_step / 60.0,
    )
    if not powers or sum(powers) <= 1e-18:
        return None, 0.0, ["flat_resp_spectrum"]
    peak_idx = max(range(len(powers)), key=lambda i: powers[i])
    conc = spectral_concentration(powers, peak_idx, half_bins=4)
    if conc < config.min_resp_concentration:
        return None, conc, ["low_resp_spectral_concentration"]
    return round(freqs[peak_idx] * 60.0, 2), round(conc, 3), []


def estimate_rppg_riiv(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
) -> Dict[str, Any]:
    """Estimate respiratory rate from green-channel baseline intensity (RIIV)."""
    reasons, fps = _check_rgb_structural_gates(timestamps_s, rgb_series, config)
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons, "diagnostics": {}}

    gs = [p[1] for p in rgb_series]
    mg = mean_val(gs)
    if mg <= 1.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["dark_or_empty_roi"], "diagnostics": {}}

    g_norm = [-(g / mg - 1.0) for g in gs]
    riiv_bp = zero_phase_bandpass(
        g_norm,
        fs=fps,
        low_hz=config.resp_min_bpm / 60.0,
        high_hz=config.resp_max_bpm / 60.0,
    )
    rms = std_val(riiv_bp)
    if rms < config.min_riiv_rms:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["insufficient_riiv_modulation"],
            "diagnostics": {"riiv_rms": round(rms, 6)},
        }

    bpm, conc, spec_reasons = _peak_resp_from_series(riiv_bp, fs=fps, config=config)
    return {
        "bpm": bpm,
        "quality": conc if bpm is not None else 0.0,
        "reasons": spec_reasons,
        "diagnostics": {"riiv_rms": round(rms, 6), "spectral_concentration": round(conc, 3)},
    }


def estimate_rppg_riav(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
    cardiac: Optional[CardiacExtractionResult] = None,
) -> Dict[str, Any]:
    """Estimate respiratory rate from beat-to-beat cardiac pulse amplitude (RIAV)."""
    c = cardiac if cardiac is not None else extract_pos_cardiac(timestamps_s, rgb_series, config)
    diag: Dict[str, Any] = {
        "hr_bpm": c.hr_bpm,
        "pulse_snr_db": c.pulse_snr_db,
        "valid_beats": len(c.valid_ibis_s),
        "beat_nyquist_bpm": round(0.5 * c.hr_bpm, 2),
    }
    if not c.valid or len(c.peak_times_s) < config.min_valid_beats:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": list(c.reasons) or ["insufficient_valid_beats"],
            "diagnostics": diag,
        }

    amp_mean = mean_val(c.peak_amplitudes)
    amp_std = std_val(c.peak_amplitudes)
    amp_cv = amp_std / max(amp_mean, 1e-12)
    diag["riav_cv"] = round(amp_cv, 4)
    if amp_mean <= 1e-9 or amp_cv < config.min_riav_cv:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["insufficient_riav_modulation"],
            "diagnostics": diag,
        }

    t0 = c.peak_times_s[0]
    t1 = c.peak_times_s[-1]
    if t1 - t0 < 20.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["short_beat_span"], "diagnostics": diag}
    m = int(round((t1 - t0) * config.resample_hz)) + 1
    grid = [t0 + i / config.resample_hz for i in range(m)]
    resampled = resample_linear(c.peak_times_s, c.peak_amplitudes, grid)
    bp = zero_phase_bandpass(
        resampled,
        fs=config.resample_hz,
        low_hz=config.resp_min_bpm / 60.0,
        high_hz=config.resp_max_bpm / 60.0,
    )
    bpm, conc, spec_reasons = _peak_resp_from_series(bp, fs=config.resample_hz, config=config)
    diag["spectral_concentration"] = round(conc, 3)
    return {
        "bpm": bpm,
        "quality": conc if bpm is not None else 0.0,
        "reasons": spec_reasons,
        "diagnostics": diag,
    }


def estimate_rppg_rsa(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
    cardiac: Optional[CardiacExtractionResult] = None,
) -> Dict[str, Any]:
    """Estimate respiratory rate from beat-to-beat pulse-interval modulation (RSA/RIFV)."""
    c = cardiac if cardiac is not None else extract_pos_cardiac(timestamps_s, rgb_series, config)
    diag: Dict[str, Any] = {
        "hr_bpm": c.hr_bpm,
        "pulse_snr_db": c.pulse_snr_db,
        "valid_beats": len(c.valid_ibis_s),
        "ibi_outlier_frac": c.ibi_outlier_frac,
        "beat_nyquist_bpm": round(0.5 * c.hr_bpm, 2),
    }
    if not c.valid or len(c.valid_ibis_s) < config.min_valid_beats:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": list(c.reasons) or ["insufficient_valid_beats"],
            "diagnostics": diag,
        }

    t0 = c.valid_ibi_times_s[0]
    t1 = c.valid_ibi_times_s[-1]
    if t1 - t0 < 20.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["short_beat_span"], "diagnostics": diag}
    m = int(round((t1 - t0) * config.resample_hz)) + 1
    grid = [t0 + i / config.resample_hz for i in range(m)]
    resampled = resample_linear(c.valid_ibi_times_s, c.valid_ibis_s, grid)
    bp = zero_phase_bandpass(
        resampled,
        fs=config.resample_hz,
        low_hz=config.resp_min_bpm / 60.0,
        high_hz=config.resp_max_bpm / 60.0,
    )
    rsa_rms_ms = std_val(bp) * 1000.0
    diag["rsa_rms_ms"] = round(rsa_rms_ms, 2)
    if rsa_rms_ms < config.min_rsa_rms_ms:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["suppressed_rsa_amplitude"],
            "diagnostics": diag,
        }

    bpm, conc, spec_reasons = _peak_resp_from_series(bp, fs=config.resample_hz, config=config)
    diag["spectral_concentration"] = round(conc, 3)
    return {
        "bpm": bpm,
        "quality": conc if bpm is not None else 0.0,
        "reasons": spec_reasons,
        "diagnostics": diag,
    }


def combine_rppg_consensus(
    riiv_res: Dict[str, Any],
    riav_res: Dict[str, Any],
    rsa_res: Dict[str, Any],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
    hr_bpm: Optional[float] = None,
) -> Dict[str, Any]:
    """Charlton/Karlen-style 2-of-3 consensus over RIIV, RIAV, and RSA."""
    hr_clean: Optional[float] = float(hr_bpm) if (hr_bpm is not None and _is_finite_number(hr_bpm)) else None
    if hr_bpm is not None and hr_clean is None:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["non_finite_input"],
            "diagnostics": {"valid_cues": [], "cue_bpms": {}, "hr_bpm": None},
        }

    cues: List[Tuple[str, float, float]] = []
    for name, res in (("riiv", riiv_res), ("riav", riav_res), ("rsa", rsa_res)):
        bpm_val = res.get("bpm")
        if bpm_val is not None:
            qual_val = res.get("quality", 0.0)
            if not (_is_finite_number(bpm_val) and _is_finite_number(qual_val)):
                return {
                    "bpm": None,
                    "quality": 0.0,
                    "reasons": ["non_finite_input"],
                    "diagnostics": {"valid_cues": [], "cue_bpms": {}, "hr_bpm": hr_clean},
                }
            cues.append((name, float(bpm_val), float(qual_val)))

    diag: Dict[str, Any] = {
        "valid_cues": [c[0] for c in cues],
        "cue_bpms": {c[0]: c[1] for c in cues},
        "hr_bpm": hr_clean,
    }

    if len(cues) < 2:
        reasons = ["insufficient_rppg_cues"]
        if len(cues) == 0:
            for r in ("low_pulse_snr", "frozen_video", "timestamp_gap"):
                if r in riav_res.get("reasons", []) or r in riiv_res.get("reasons", []):
                    reasons.append(r)
        return {"bpm": None, "quality": 0.0, "reasons": reasons, "diagnostics": diag}

    tol = config.rppg_consensus_tol_bpm
    if len(cues) == 3:
        bpms = [c[1] for c in cues]
        if max(bpms) - min(bpms) <= tol:
            est = round(mean_val(bpms), 2)
            qual = round(mean_val([c[2] for c in cues]), 3)
            diag["agreeing_cues"] = ["riiv", "riav", "rsa"]
            diag["spread_bpm"] = round(max(bpms) - min(bpms), 2)
            return {"bpm": est, "quality": qual, "reasons": [], "diagnostics": diag}

    best_pair: Optional[Tuple[Tuple[str, float, float], Tuple[str, float, float], float]] = None
    for i in range(len(cues)):
        for j in range(i + 1, len(cues)):
            diff = abs(cues[i][1] - cues[j][1])
            if diff <= tol:
                if best_pair is None or diff < best_pair[2]:
                    best_pair = (cues[i], cues[j], diff)

    if best_pair is None:
        diag["spread_bpm"] = round(max(c[1] for c in cues) - min(c[1] for c in cues), 2)
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["rppg_inter_cue_disagreement"],
            "diagnostics": diag,
        }

    c_a, c_b, diff = best_pair
    est = round(0.5 * (c_a[1] + c_b[1]), 2)
    qual = round(0.5 * (c_a[2] + c_b[2]), 3)
    diag["agreeing_cues"] = [c_a[0], c_b[0]]
    diag["spread_bpm"] = round(diff, 2)
    return {"bpm": est, "quality": qual, "reasons": [], "diagnostics": diag}


def estimate_rppg_consensus(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
) -> Dict[str, Any]:
    """End-to-end facial rPPG consensus estimator (extracts POS + RIIV/RIAV/RSA)."""
    cardiac = extract_pos_cardiac(timestamps_s, rgb_series, config)
    riiv = estimate_rppg_riiv(timestamps_s, rgb_series, config)
    riav = estimate_rppg_riav(timestamps_s, rgb_series, config, cardiac=cardiac)
    rsa = estimate_rppg_rsa(timestamps_s, rgb_series, config, cardiac=cardiac)
    return combine_rppg_consensus(riiv, riav, rsa, config=config, hr_bpm=cardiac.hr_bpm)


# ---------------------------------------------------------------------------
# Cross-cue disagreement veto
# ---------------------------------------------------------------------------


def fuse_with_disagreement_veto(
    motion_res: Dict[str, Any],
    rppg_res: Dict[str, Any],
    fusion_config: FusionConfig = FusionConfig(),
    allow_single_cue_fallback: bool = False,
) -> Dict[str, Any]:
    """Cross-cue disagreement-veto fusion between optical motion and facial rPPG.

    Strict mode (`allow_single_cue_fallback=False`):
      Requires BOTH optical motion and rPPG consensus to be valid and agree
      within `disagreement_veto_tol_bpm` (default 2.0 bpm). Any disagreement
      or single-modality dropout triggers honest abstention.
    """
    m_bpm = motion_res.get("bpm")
    r_bpm = rppg_res.get("bpm")
    hr_raw = rppg_res.get("diagnostics", {}).get("hr_bpm")
    hr_bpm: Optional[float] = float(hr_raw) if (hr_raw is not None and _is_finite_number(hr_raw)) else None

    mode = "fallback_veto" if allow_single_cue_fallback else "strict_veto"

    if (m_bpm is not None and not _is_finite_number(m_bpm)) or (
        r_bpm is not None and not _is_finite_number(r_bpm)
    ):
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["non_finite_input"],
            "diagnostics": {
                "motion_bpm": None,
                "rppg_bpm": None,
                "hr_bpm": hr_bpm,
                "mode": mode,
            },
        }

    m_qual = motion_res.get("quality", 0.0)
    r_qual = rppg_res.get("quality", 0.0)
    if (m_bpm is not None and not _is_finite_number(m_qual)) or (
        r_bpm is not None and not _is_finite_number(r_qual)
    ):
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["non_finite_input"],
            "diagnostics": {
                "motion_bpm": float(m_bpm) if m_bpm is not None else None,
                "rppg_bpm": float(r_bpm) if r_bpm is not None else None,
                "hr_bpm": hr_bpm,
                "mode": mode,
            },
        }

    diag: Dict[str, Any] = {
        "motion_bpm": m_bpm,
        "rppg_bpm": r_bpm,
        "hr_bpm": hr_bpm,
        "mode": mode,
    }

    if m_bpm is not None and r_bpm is not None:
        diff = abs(float(m_bpm) - float(r_bpm))
        diag["cross_cue_diff_bpm"] = round(diff, 2)
        if hr_bpm and hr_bpm > 0.0:
            diag["beat_nyquist_risk"] = bool(
                float(r_bpm) > fusion_config.beat_nyquist_safety_ratio * hr_bpm
                or hr_bpm < 52.0
            )
        if diff > fusion_config.disagreement_veto_tol_bpm:
            return {
                "bpm": None,
                "quality": 0.0,
                "reasons": ["cross_cue_disagreement_veto"],
                "diagnostics": diag,
            }
        w_m = fusion_config.motion_weight
        w_r = fusion_config.rppg_weight
        fused_bpm = round((w_m * float(m_bpm) + w_r * float(r_bpm)) / (w_m + w_r), 2)
        fused_q = round(0.5 * (float(m_qual) + float(r_qual)), 3)
        return {"bpm": fused_bpm, "quality": fused_q, "reasons": [], "diagnostics": diag}

    if allow_single_cue_fallback:
        if m_bpm is not None:
            diag["fallback_source"] = "optical_motion"
            return {
                "bpm": round(float(m_bpm), 2),
                "quality": round(float(m_qual), 3),
                "reasons": [],
                "diagnostics": diag,
            }
        if r_bpm is not None:
            diag["fallback_source"] = "rppg_consensus"
            return {
                "bpm": round(float(r_bpm), 2),
                "quality": round(float(r_qual), 3),
                "reasons": [],
                "diagnostics": diag,
            }

    reasons: List[str] = []
    if m_bpm is None:
        reasons.append("motion_abstained")
    if r_bpm is None:
        reasons.append("rppg_abstained")
    return {"bpm": None, "quality": 0.0, "reasons": reasons, "diagnostics": diag}


# ---------------------------------------------------------------------------
# Background spill reference veto & multi-ROI spatial coherence veto
# ---------------------------------------------------------------------------


def _pearson_corr(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = min(len(xs), len(ys))
    if n < 4:
        return 0.0
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    sxx = 0.0
    syy = 0.0
    sxy = 0.0
    for i in range(n):
        dx = xs[i] - mx
        dy = ys[i] - my
        sxx += dx * dx
        syy += dy * dy
        sxy += dx * dy
    denom = math.sqrt(sxx * syy)
    if denom <= 1e-18:
        return 0.0
    return max(-1.0, min(1.0, sxy / denom))


def _hann_phasor(signal: Sequence[float], fs: float, freq_hz: float) -> complex:
    """Single-frequency Hann-windowed complex Fourier phasor at freq_hz."""
    n = len(signal)
    if n < 8 or fs <= 0.0:
        return 0.0j
    m = sum(signal) / n
    denom = float(n - 1)
    two_pi_f_over_fs = 2.0 * math.pi * freq_hz / fs
    re = 0.0
    im = 0.0
    for i in range(n):
        w = 0.5 * (1.0 - math.cos(2.0 * math.pi * i / denom))
        x = (signal[i] - m) * w
        ang = two_pi_f_over_fs * i
        re += x * math.cos(ang)
        im -= x * math.sin(ang)
    scale = 2.0 / n
    return complex(re * scale, im * scale)


def _wrap_angle_diff_deg(a_rad: float, b_rad: float) -> float:
    """Smallest absolute angular difference in degrees within [0, 180]."""
    diff = (a_rad - b_rad + math.pi) % (2.0 * math.pi) - math.pi
    return abs(math.degrees(diff))


def _check_roi_series_usability(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    *,
    min_mean_rgb: float,
    max_mean_rgb: float,
    max_frozen_frac: float,
    prefix: str,
) -> Tuple[List[str], float, Tuple[float, float, float]]:
    n = len(timestamps_s)
    if n != len(rgb_series) or n < 60:
        return [f"{prefix}_insufficient_frames"], 0.0, (0.0, 0.0, 0.0)
    if not _all_finite_timestamps(timestamps_s) or not _all_finite_rgb(rgb_series):
        return [f"{prefix}_non_finite"], 0.0, (0.0, 0.0, 0.0)
    dts = [timestamps_s[i] - timestamps_s[i - 1] for i in range(1, n)]
    if any(dt <= 0.0 for dt in dts):
        return [f"{prefix}_nonmonotonic_timestamps"], 0.0, (0.0, 0.0, 0.0)
    duration_s = timestamps_s[-1] - timestamps_s[0]
    if duration_s < 55.0:
        return [f"{prefix}_short_window"], 0.0, (0.0, 0.0, 0.0)
    fps = (n - 1) / duration_s
    if fps < 12.0:
        return [f"{prefix}_low_fps"], fps, (0.0, 0.0, 0.0)

    frozen = 0
    for i in range(1, n):
        r0, g0, b0 = rgb_series[i - 1]
        r1, g1, b1 = rgb_series[i]
        if abs(r1 - r0) < 1e-7 and abs(g1 - g0) < 1e-7 and abs(b1 - b0) < 1e-7:
            frozen += 1
    if frozen / max(1, n - 1) > max_frozen_frac:
        return [f"{prefix}_frozen"], fps, (0.0, 0.0, 0.0)

    mr = mean_val([p[0] for p in rgb_series])
    mg = mean_val([p[1] for p in rgb_series])
    mb = mean_val([p[2] for p in rgb_series])
    if max(mr, mg, mb) < min_mean_rgb or min(mr, mg, mb) <= 1.0:
        return [f"{prefix}_dark"], fps, (mr, mg, mb)
    if min(mr, mg, mb) > max_mean_rgb:
        return [f"{prefix}_saturated"], fps, (mr, mg, mb)
    return [], fps, (mr, mg, mb)


def _normalize_bandpass_rgb(
    rgb_series: Sequence[Tuple[float, float, float]],
    means: Tuple[float, float, float],
    fps: float,
    low_hz: float,
    high_hz: float,
    negate: bool = False,
) -> Tuple[List[float], List[float], List[float]]:
    mr, mg, mb = means
    sign = -1.0 if negate else 1.0
    rn = [sign * (p[0] / mr - 1.0) for p in rgb_series]
    gn = [sign * (p[1] / mg - 1.0) for p in rgb_series]
    bn = [sign * (p[2] / mb - 1.0) for p in rgb_series]
    bp_r = zero_phase_bandpass(rn, fs=fps, low_hz=low_hz, high_hz=high_hz)
    bp_g = zero_phase_bandpass(gn, fs=fps, low_hz=low_hz, high_hz=high_hz)
    bp_b = zero_phase_bandpass(bn, fs=fps, low_hz=low_hz, high_hz=high_hz)
    return bp_r, bp_g, bp_b


def evaluate_background_reference_veto(
    timestamps_s: Sequence[float],
    bg_rgb_series: Sequence[Tuple[float, float, float]],
    face_rgb_series: Sequence[Tuple[float, float, float]],
    candidate_bpm: float,
    config: BackgroundReferenceVetoConfig = BackgroundReferenceVetoConfig(),
) -> Dict[str, Any]:
    """Check whether a static background/wall ROI oscillates coherently at candidate_bpm."""
    if not _is_finite_number(candidate_bpm):
        return {
            "usable": False,
            "veto": True,
            "reasons": ["non_finite_candidate_bpm"],
            "diagnostics": {},
        }

    bg_reasons, fps, bg_means = _check_roi_series_usability(
        timestamps_s,
        bg_rgb_series,
        min_mean_rgb=config.min_bg_mean_rgb,
        max_mean_rgb=config.max_bg_mean_rgb,
        max_frozen_frac=config.max_frozen_frac,
        prefix="bg_roi",
    )
    if bg_reasons:
        return {
            "usable": False,
            "veto": any(r.endswith("_non_finite") for r in bg_reasons),
            "reasons": bg_reasons,
            "diagnostics": {"bg_mean_rgb": [round(x, 2) for x in bg_means]},
        }

    face_reasons, _, face_means = _check_roi_series_usability(
        timestamps_s,
        face_rgb_series,
        min_mean_rgb=2.0,
        max_mean_rgb=254.0,
        max_frozen_frac=0.95,
        prefix="face_roi",
    )
    if face_reasons:
        return {
            "usable": False,
            "veto": any(r.endswith("_non_finite") for r in face_reasons),
            "reasons": face_reasons,
            "diagnostics": {},
        }

    low_hz = config.resp_min_bpm / 60.0
    high_hz = config.resp_max_bpm / 60.0
    bg_r, bg_g, bg_b = _normalize_bandpass_rgb(bg_rgb_series, bg_means, fps, low_hz, high_hz)
    f_r, f_g, f_b = _normalize_bandpass_rgb(face_rgb_series, face_means, fps, low_hz, high_hz)

    dec = (
        config.decimate_factor
        if (config.decimate_factor > 1 and fps / config.decimate_factor >= 4.0)
        else 1
    )
    fs_dec = fps / dec

    bg_ch: Dict[str, List[float]] = {
        "r": bg_r[::dec],
        "g": bg_g[::dec],
        "b": bg_b[::dec],
        "gb": [g - b for g, b in zip(bg_g[::dec], bg_b[::dec])],
        "gr": [g - r for g, r in zip(bg_g[::dec], bg_r[::dec])],
    }
    face_ch: Dict[str, List[float]] = {
        "r": f_r[::dec],
        "g": f_g[::dec],
        "b": f_b[::dec],
        "gb": [g - b for g, b in zip(f_g[::dec], f_b[::dec])],
        "gr": [g - r for g, r in zip(f_g[::dec], f_r[::dec])],
    }

    best_channel = "g"
    best_snr_db = -40.0
    best_abs_corr = 0.0
    best_conc = 0.0
    best_peak_bpm = float(candidate_bpm)
    veto_triggered = False
    trigger_mode = "none"
    channel_metrics: Dict[str, Dict[str, float]] = {}

    for ch_name in ("r", "g", "b", "gb", "gr"):
        freqs, powers = goertzel_hann_spectrum(
            bg_ch[ch_name],
            fs=fs_dec,
            min_hz=low_hz,
            max_hz=high_hz,
            step_hz=config.bpm_step / 60.0,
        )
        if not powers:
            continue
        bpms = [f * 60.0 for f in freqs]
        cand_idxs = [
            i for i, b in enumerate(bpms) if abs(b - candidate_bpm) <= config.candidate_match_tol_bpm
        ]
        noise_idxs = [
            i for i, b in enumerate(bpms) if abs(b - candidate_bpm) > config.noise_exclude_tol_bpm
        ]
        if not cand_idxs or not noise_idxs:
            continue

        peak_idx = max(cand_idxs, key=lambda i: powers[i])
        p_cand = powers[peak_idx]
        p_noise = mean_val([powers[i] for i in noise_idxs])
        snr_db = 10.0 * math.log10(max(p_cand, 1e-18) / max(p_noise, 1e-18))
        conc = spectral_concentration(powers, peak_idx, half_bins=4)
        abs_corr = abs(_pearson_corr(bg_ch[ch_name], face_ch[ch_name]))

        channel_metrics[ch_name] = {
            "snr_db": round(snr_db, 2),
            "abs_corr": round(abs_corr, 3),
            "conc": round(conc, 3),
            "peak_bpm": round(bpms[peak_idx], 2),
        }

        dual_hit = snr_db >= config.veto_min_snr_db and abs_corr >= config.veto_min_abs_corr
        standalone_hit = (
            snr_db >= config.standalone_veto_min_snr_db
            and conc >= config.standalone_veto_min_conc
        )
        if snr_db > best_snr_db:
            best_snr_db = snr_db
            best_channel = ch_name
            best_abs_corr = abs_corr
            best_conc = conc
            best_peak_bpm = bpms[peak_idx]
        if dual_hit or standalone_hit:
            veto_triggered = True
            trigger_mode = "dual_snr_corr" if dual_hit else "standalone_bg_snr"

    return {
        "usable": True,
        "veto": veto_triggered,
        "reasons": ["bg_ambient_spill_veto"] if veto_triggered else [],
        "diagnostics": {
            "bg_mean_rgb": [round(x, 2) for x in bg_means],
            "best_channel": best_channel,
            "best_snr_db": round(best_snr_db, 2),
            "best_abs_corr": round(best_abs_corr, 3),
            "best_conc": round(best_conc, 3),
            "best_peak_bpm": round(best_peak_bpm, 2),
            "trigger_mode": trigger_mode,
            "channels": channel_metrics,
        },
    }


def evaluate_multi_roi_coherence(
    timestamps_s: Sequence[float],
    roi_rgb_map: Mapping[str, Sequence[Tuple[float, float, float]]],
    candidate_bpm: float,
    config: MultiROICoherenceConfig = MultiROICoherenceConfig(),
) -> Dict[str, Any]:
    """Check 3-ROI facial spatial phase & specular-gradient coherence at candidate_bpm."""
    if not _is_finite_number(candidate_bpm):
        return {
            "usable": False,
            "veto": True,
            "reasons": ["non_finite_candidate_bpm"],
            "diagnostics": {},
        }

    for name in FACIAL_ROI_NAMES:
        if name not in roi_rgb_map:
            return {
                "usable": False,
                "veto": True,
                "reasons": [f"missing_facial_roi_{name}"],
                "diagnostics": {},
            }

    low_hz = config.resp_min_bpm / 60.0
    high_hz = config.resp_max_bpm / 60.0
    cand_hz = float(candidate_bpm) / 60.0

    bp_g_dec: Dict[str, List[float]] = {}
    z_g: Dict[str, complex] = {}
    chrom_u: Dict[str, Tuple[float, float, float]] = {}
    roi_means_diag: Dict[str, List[float]] = {}
    fps = 0.0

    for name in FACIAL_ROI_NAMES:
        series = roi_rgb_map[name]
        reasons, roi_fps, means = _check_roi_series_usability(
            timestamps_s,
            series,
            min_mean_rgb=config.min_roi_mean_rgb,
            max_mean_rgb=config.max_roi_mean_rgb,
            max_frozen_frac=config.max_frozen_frac,
            prefix=f"multi_roi_{name}",
        )
        if reasons:
            return {
                "usable": False,
                "veto": True,
                "reasons": reasons,
                "diagnostics": {"failed_roi": name},
            }
        fps = roi_fps
        roi_means_diag[name] = [round(x, 2) for x in means]
        bp_r, bp_g, bp_b = _normalize_bandpass_rgb(
            series, means, fps, low_hz, high_hz, negate=True
        )
        dec = 6 if fps / 6.0 >= 4.0 else 1
        fs_dec = fps / dec
        r_d = bp_r[::dec]
        g_d = bp_g[::dec]
        b_d = bp_b[::dec]
        bp_g_dec[name] = g_d

        zr = _hann_phasor(r_d, fs_dec, cand_hz)
        zg = _hann_phasor(g_d, fs_dec, cand_hz)
        zb = _hann_phasor(b_d, fs_dec, cand_hz)
        z_g[name] = zg

        theta_g = math.atan2(zg.imag, zg.real)
        rot = complex(math.cos(-theta_g), math.sin(-theta_g))
        ur = (zr * rot).real
        ug = (zg * rot).real
        ub = (zb * rot).real
        norm_u = math.sqrt(ur * ur + ug * ug + ub * ub)
        if norm_u <= 1e-15:
            chrom_u[name] = (0.0, 1.0, 0.0)
        else:
            chrom_u[name] = (ur / norm_u, ug / norm_u, ub / norm_u)

    names = list(FACIAL_ROI_NAMES)
    z_mean = sum((z_g[n] for n in names), 0.0j) / len(names)
    z_mean_mag = abs(z_mean)

    max_phase_spread_deg = 0.0
    min_pairwise_corr = 1.0
    max_grad_diff = 0.0
    max_chrom_disp = 0.0

    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            ni, nj = names[i], names[j]
            pi = math.atan2(z_g[ni].imag, z_g[ni].real)
            pj = math.atan2(z_g[nj].imag, z_g[nj].real)
            phase_diff = _wrap_angle_diff_deg(pi, pj)
            if phase_diff > max_phase_spread_deg:
                max_phase_spread_deg = phase_diff

            corr = _pearson_corr(bp_g_dec[ni], bp_g_dec[nj])
            if corr < min_pairwise_corr:
                min_pairwise_corr = corr

            gdiff = abs(z_g[ni] - z_g[nj])
            if gdiff > max_grad_diff:
                max_grad_diff = gdiff

            ui, uj = chrom_u[ni], chrom_u[nj]
            cdisp = math.sqrt(
                (ui[0] - uj[0]) ** 2 + (ui[1] - uj[1]) ** 2 + (ui[2] - uj[2]) ** 2
            )
            if cdisp > max_chrom_disp:
                max_chrom_disp = cdisp

    spatial_grad_ratio = max_grad_diff / max(z_mean_mag, 1e-12)

    veto_reasons: List[str] = []
    if max_phase_spread_deg > config.max_spatial_phase_spread_deg:
        veto_reasons.append("multi_roi_phase_divergence")
    if min_pairwise_corr < config.min_pairwise_corr:
        veto_reasons.append("multi_roi_low_spatial_corr")
    if spatial_grad_ratio > config.max_spatial_gradient_ratio:
        veto_reasons.append("multi_roi_specular_gradient_excess")
    if max_chrom_disp > config.max_chromatic_dispersion:
        veto_reasons.append("multi_roi_chromatic_dispersion")

    return {
        "usable": True,
        "veto": len(veto_reasons) > 0,
        "reasons": veto_reasons,
        "diagnostics": {
            "max_spatial_phase_spread_deg": round(max_phase_spread_deg, 2),
            "min_pairwise_corr": round(min_pairwise_corr, 3),
            "spatial_gradient_ratio": round(spatial_grad_ratio, 3),
            "max_chromatic_dispersion": round(max_chrom_disp, 3),
            "roi_green_phasor_mags": {n: round(abs(z_g[n]), 6) for n in names},
            "roi_mean_rgb": roi_means_diag,
        },
    }


def fuse_with_bg_ref_veto(
    strict_res: Dict[str, Any],
    timestamps_s: Sequence[float],
    bg_rgb_series: Sequence[Tuple[float, float, float]],
    face_rgb_series: Sequence[Tuple[float, float, float]],
    bg_config: BackgroundReferenceVetoConfig = BackgroundReferenceVetoConfig(),
) -> Dict[str, Any]:
    """Strict veto-only wrapper adding background/wall spill reference check."""
    if strict_res.get("bpm") is None:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": list(strict_res.get("reasons", [])),
            "diagnostics": {
                **strict_res.get("diagnostics", {}),
                "mode": "fusion_bg_ref_veto",
                "bg_veto_evaluated": False,
            },
        }

    cand_raw = strict_res["bpm"]
    if not _is_finite_number(cand_raw):
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["non_finite_input"],
            "diagnostics": {
                **strict_res.get("diagnostics", {}),
                "mode": "fusion_bg_ref_veto",
                "bg_veto_evaluated": False,
            },
        }

    cand_bpm = float(cand_raw)
    bg_eval = evaluate_background_reference_veto(
        timestamps_s, bg_rgb_series, face_rgb_series, cand_bpm, config=bg_config
    )
    diag = {
        **strict_res.get("diagnostics", {}),
        "mode": "fusion_bg_ref_veto",
        "bg_veto_evaluated": True,
        "bg_veto": bg_eval["diagnostics"],
    }
    if bg_eval["veto"]:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": list(bg_eval["reasons"]),
            "diagnostics": diag,
        }
    return {
        "bpm": strict_res["bpm"],
        "quality": strict_res["quality"],
        "reasons": [],
        "diagnostics": diag,
    }


def fuse_with_multi_roi_veto(
    strict_res: Dict[str, Any],
    timestamps_s: Sequence[float],
    roi_rgb_map: Mapping[str, Sequence[Tuple[float, float, float]]],
    multi_roi_config: MultiROICoherenceConfig = MultiROICoherenceConfig(),
) -> Dict[str, Any]:
    """Strict veto-only wrapper adding 3-ROI spatial phase & specular-gradient check."""
    if strict_res.get("bpm") is None:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": list(strict_res.get("reasons", [])),
            "diagnostics": {
                **strict_res.get("diagnostics", {}),
                "mode": "fusion_multi_roi_veto",
                "multi_roi_evaluated": False,
            },
        }

    cand_raw = strict_res["bpm"]
    if not _is_finite_number(cand_raw):
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["non_finite_input"],
            "diagnostics": {
                **strict_res.get("diagnostics", {}),
                "mode": "fusion_multi_roi_veto",
                "multi_roi_evaluated": False,
            },
        }

    cand_bpm = float(cand_raw)
    m_eval = evaluate_multi_roi_coherence(
        timestamps_s, roi_rgb_map, cand_bpm, config=multi_roi_config
    )
    diag = {
        **strict_res.get("diagnostics", {}),
        "mode": "fusion_multi_roi_veto",
        "multi_roi_evaluated": True,
        "multi_roi": m_eval["diagnostics"],
    }
    if (not m_eval["usable"]) or m_eval["veto"]:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": list(m_eval["reasons"]),
            "diagnostics": diag,
        }
    return {
        "bpm": strict_res["bpm"],
        "quality": strict_res["quality"],
        "reasons": [],
        "diagnostics": diag,
    }


def fuse_with_bg_multi_roi_strict_veto(
    strict_res: Dict[str, Any],
    timestamps_s: Sequence[float],
    bg_rgb_series: Sequence[Tuple[float, float, float]],
    face_rgb_series: Sequence[Tuple[float, float, float]],
    roi_rgb_map: Mapping[str, Sequence[Tuple[float, float, float]]],
    bg_config: BackgroundReferenceVetoConfig = BackgroundReferenceVetoConfig(),
    multi_roi_config: MultiROICoherenceConfig = MultiROICoherenceConfig(),
) -> Dict[str, Any]:
    """Combined strict veto enforcing motion-vs-rPPG + background spill + multi-ROI coherence."""
    if strict_res.get("bpm") is None:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": list(strict_res.get("reasons", [])),
            "diagnostics": {
                **strict_res.get("diagnostics", {}),
                "mode": "fusion_bg_multi_roi_strict_veto",
                "bg_veto_evaluated": False,
                "multi_roi_evaluated": False,
            },
        }

    cand_raw = strict_res["bpm"]
    if not _is_finite_number(cand_raw):
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["non_finite_input"],
            "diagnostics": {
                **strict_res.get("diagnostics", {}),
                "mode": "fusion_bg_multi_roi_strict_veto",
                "bg_veto_evaluated": False,
                "multi_roi_evaluated": False,
            },
        }

    cand_bpm = float(cand_raw)
    bg_eval = evaluate_background_reference_veto(
        timestamps_s, bg_rgb_series, face_rgb_series, cand_bpm, config=bg_config
    )
    m_eval = evaluate_multi_roi_coherence(
        timestamps_s, roi_rgb_map, cand_bpm, config=multi_roi_config
    )
    diag = {
        **strict_res.get("diagnostics", {}),
        "mode": "fusion_bg_multi_roi_strict_veto",
        "bg_veto_evaluated": True,
        "multi_roi_evaluated": True,
        "bg_veto": bg_eval["diagnostics"],
        "multi_roi": m_eval["diagnostics"],
    }
    reasons: List[str] = []
    if bg_eval["veto"]:
        reasons.extend(bg_eval["reasons"])
    if (not m_eval["usable"]) or m_eval["veto"]:
        reasons.extend(m_eval["reasons"])

    if reasons:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": reasons,
            "diagnostics": diag,
        }
    return {
        "bpm": strict_res["bpm"],
        "quality": strict_res["quality"],
        "reasons": [],
        "diagnostics": diag,
    }


# ---------------------------------------------------------------------------
# High-level opt-in research helper (with non-diagnostic labeling & rail guard)
# ---------------------------------------------------------------------------


def _is_face_clipped_or_saturated(face_rgb: Sequence[Tuple[float, float, float]]) -> bool:
    n = len(face_rgb)
    if n < 60 or not _all_finite_rgb(face_rgb):
        return False
    mr = mean_val([p[0] for p in face_rgb])
    mg = mean_val([p[1] for p in face_rgb])
    mb = mean_val([p[2] for p in face_rgb])
    if min(mr, mg, mb) > 250.0:
        return True
    clipped = 0
    for r, g, b in face_rgb:
        if r >= 254.5 or g >= 254.5 or b >= 254.5 or r <= 0.5 or g <= 0.5 or b <= 0.5:
            clipped += 1
    return (clipped / n) > 0.50


def evaluate_respiration_window(
    timestamps_s: Sequence[float],
    face_rgb: Sequence[Tuple[float, float, float]],
    *,
    bg_rgb: Optional[Sequence[Tuple[float, float, float]]] = None,
    roi_rgb_map: Optional[Mapping[str, Sequence[Tuple[float, float, float]]]] = None,
    motion_res: Optional[Dict[str, Any]] = None,
    rppg_config: RPPGRespirationConfig = RPPGRespirationConfig(),
    fusion_config: FusionConfig = FusionConfig(),
    bg_config: BackgroundReferenceVetoConfig = BackgroundReferenceVetoConfig(),
    multi_roi_config: MultiROICoherenceConfig = MultiROICoherenceConfig(),
) -> Dict[str, Any]:
    """Opt-in end-to-end research-only respiration & sway-lighting veto window evaluator.

    Returns a strictly finite JSON-serializable (`allow_nan=False`) dict tagged
    with non-diagnostic research-only metadata, per-stage results, and `final`.
    """
    riiv = estimate_rppg_riiv(timestamps_s, face_rgb, config=rppg_config)
    cardiac = extract_pos_cardiac(timestamps_s, face_rgb, config=rppg_config)
    riav = estimate_rppg_riav(timestamps_s, face_rgb, config=rppg_config, cardiac=cardiac)
    rsa = estimate_rppg_rsa(timestamps_s, face_rgb, config=rppg_config, cardiac=cardiac)
    consensus = combine_rppg_consensus(
        riiv, riav, rsa, config=rppg_config, hr_bpm=cardiac.hr_bpm
    )

    out: Dict[str, Any] = {
        "label": RESEARCH_ONLY_LABEL,
        "notice": RESEARCH_ONLY_NOTICE,
        "non_diagnostic": True,
        "research_only": True,
        "rppg_riiv": riiv,
        "pos_cardiac": {
            "valid": cardiac.valid,
            "reasons": list(cardiac.reasons),
            "fps": round(cardiac.fps, 3) if _is_finite_number(cardiac.fps) else 0.0,
            "hr_bpm": cardiac.hr_bpm,
            "pulse_snr_db": cardiac.pulse_snr_db,
            "cardiac_concentration": cardiac.cardiac_concentration,
            "valid_beats": len(cardiac.valid_ibis_s),
            "ibi_outlier_frac": cardiac.ibi_outlier_frac,
        },
        "rppg_riav": riav,
        "rppg_rsa": rsa,
        "rppg_consensus": consensus,
    }

    if motion_res is not None:
        f_strict = fuse_with_disagreement_veto(
            motion_res, consensus, fusion_config=fusion_config, allow_single_cue_fallback=False
        )
        f_fallback = fuse_with_disagreement_veto(
            motion_res, consensus, fusion_config=fusion_config, allow_single_cue_fallback=True
        )
        out["fusion_strict_veto"] = f_strict
        out["fusion_fallback_veto"] = f_fallback
        final_res = f_strict
        if bg_rgb is not None:
            f_bg = fuse_with_bg_ref_veto(
                f_strict, timestamps_s, bg_rgb, face_rgb, bg_config=bg_config
            )
            out["fusion_bg_ref_veto"] = f_bg
            final_res = f_bg
        if roi_rgb_map is not None:
            f_mr = fuse_with_multi_roi_veto(
                f_strict, timestamps_s, roi_rgb_map, multi_roi_config=multi_roi_config
            )
            out["fusion_multi_roi_veto"] = f_mr
            if bg_rgb is None:
                final_res = f_mr
        if bg_rgb is not None and roi_rgb_map is not None:
            f_both = fuse_with_bg_multi_roi_strict_veto(
                f_strict,
                timestamps_s,
                bg_rgb,
                face_rgb,
                roi_rgb_map,
                bg_config=bg_config,
                multi_roi_config=multi_roi_config,
            )
            out["fusion_bg_multi_roi_strict_veto"] = f_both
            final_res = f_both
    else:
        final_res = consensus
        if bg_rgb is not None:
            r_bg = fuse_with_bg_ref_veto(
                consensus, timestamps_s, bg_rgb, face_rgb, bg_config=bg_config
            )
            out["rppg_bg_ref_veto"] = r_bg
            final_res = r_bg
        if roi_rgb_map is not None:
            r_mr = fuse_with_multi_roi_veto(
                consensus, timestamps_s, roi_rgb_map, multi_roi_config=multi_roi_config
            )
            out["rppg_multi_roi_veto"] = r_mr
            if bg_rgb is None:
                final_res = r_mr
        if bg_rgb is not None and roi_rgb_map is not None:
            r_both = fuse_with_bg_multi_roi_strict_veto(
                consensus,
                timestamps_s,
                bg_rgb,
                face_rgb,
                roi_rgb_map,
                bg_config=bg_config,
                multi_roi_config=multi_roi_config,
            )
            out["rppg_bg_multi_roi_strict_veto"] = r_both
            final_res = r_both

    if final_res.get("bpm") is not None and _is_face_clipped_or_saturated(face_rgb):
        final_res = {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["face_roi_clipped_or_saturated"],
            "diagnostics": {
                **final_res.get("diagnostics", {}),
                "clipped_or_saturated_face": True,
            },
        }

    out["final"] = final_res
    return out


__all__ = [
    "RESEARCH_ONLY_LABEL",
    "RESEARCH_ONLY_NOTICE",
    "FACIAL_ROI_NAMES",
    "RPPGRespirationConfig",
    "FusionConfig",
    "BackgroundReferenceVetoConfig",
    "MultiROICoherenceConfig",
    "CardiacExtractionResult",
    "mean_val",
    "std_val",
    "zero_phase_bandpass",
    "resample_linear",
    "goertzel_hann_spectrum",
    "spectral_concentration",
    "estimate_cardiac_hr_and_snr",
    "detect_systolic_peaks_and_troughs",
    "filter_valid_ibis",
    "extract_pos_cardiac",
    "estimate_rppg_riiv",
    "estimate_rppg_riav",
    "estimate_rppg_rsa",
    "combine_rppg_consensus",
    "estimate_rppg_consensus",
    "fuse_with_disagreement_veto",
    "evaluate_background_reference_veto",
    "evaluate_multi_roi_coherence",
    "fuse_with_bg_ref_veto",
    "fuse_with_multi_roi_veto",
    "fuse_with_bg_multi_roi_strict_veto",
    "evaluate_respiration_window",
]
