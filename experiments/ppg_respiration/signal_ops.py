"""Pure-stdlib signal processing primitives for facial rPPG respiration.

Zero third-party dependencies (Python 3.9+ stdlib only, numpy-free):
  - 2nd-order Butterworth highpass/lowpass biquads (bilinear transform)
  - Zero-phase forward-backward `filtfilt` with reflected edge padding
  - Fast Goertzel Hann-windowed power spectrum over arbitrary frequency grids
  - Piecewise-linear resampling onto uniform grids
  - Sub-frame parabolic peak/trough detection & cardiac SNR estimation
"""

from __future__ import annotations

import math
from statistics import median
from typing import List, Sequence, Tuple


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
