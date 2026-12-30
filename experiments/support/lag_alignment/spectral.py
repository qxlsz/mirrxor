"""Pure-stdlib Hann-windowed radix-2 FFT camera estimator (W=20 s, fs=30 Hz)."""
from __future__ import annotations

import cmath
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

FS_HZ = 30.0
WINDOW_S = 20.0
FULL_LEN = 600
HALF_LEN = 300
FULL_NFFT = 1024
HALF_NFFT = 512

SEARCH_MIN_BPM = 30.0
SEARCH_MAX_BPM = 210.0
ACCEPT_MIN_BPM = 55.0
ACCEPT_MAX_BPM = 165.0
RIVAL_EXCL_BPM = 10.0
RIVAL_RATIO_MIN = 1.6
MASS_DENSITY_MIN = 0.09  # Equivalent to camera.js best >= 0.09 * total on 1.0 BPM grid
HALF_MASS_DENSITY_ENBW = 0.045  # Post-hoc diagnostic: ENBW-scaled (W_half / W_full) * 0.09

# Locked v3 spectral consistency, local SNR, coherence, and unknown-source pre-window constants
QUARTER_LEN = FULL_LEN // 4  # 150 samples = 5.0 s
LOCAL_BG_INNER_BPM = 5.5
LOCAL_BG_OUTER_BPM = 16.0
LOCAL_PEAK_TO_BG_MIN = 25.0
PHASE_COHERENCE_3SEG_MIN = 0.78
PHASE_COHERENCE_12_MIN = 0.72
PHASE_COHERENCE_4Q_MIN = 0.80
AMP_RATIO_4Q_MIN = 0.40
SEG_SPREAD_MAX_BPM = 2.5
SEG_TO_FULL_MAX_BPM = 3.0
PRE_WINDOW_20S_OFFSETS = (150, 300, 450, 600)
PRE_WINDOW_20S_MAX_DELTA_BPM = 2.5

_BITREV_CACHE: Dict[int, List[int]] = {}
_TWIDDLE_CACHE: Dict[int, List[List[complex]]] = {}
_REAL_TWIDDLE_CACHE: Dict[int, List[complex]] = {}
_HANN_CACHE: Dict[int, List[float]] = {}


def _hann_window(length: int) -> List[float]:
    win = _HANN_CACHE.get(length)
    if win is None:
        denom = float(length - 1)
        two_pi = 2.0 * math.pi
        win = [0.5 * (1.0 - math.cos(two_pi * i / denom)) for i in range(length)]
        _HANN_CACHE[length] = win
    return win


def _fft_tables(n: int) -> Tuple[List[int], List[List[complex]]]:
    bitrev = _BITREV_CACHE.get(n)
    twiddles = _TWIDDLE_CACHE.get(n)
    if bitrev is not None and twiddles is not None:
        return bitrev, twiddles

    bits = n.bit_length() - 1
    if (1 << bits) != n:
        raise ValueError(f"FFT length must be a power of two, got {n}")

    bitrev = [0] * n
    for i in range(n):
        rev = 0
        x = i
        for _ in range(bits):
            rev = (rev << 1) | (x & 1)
            x >>= 1
        bitrev[i] = rev

    twiddles = []
    size = 2
    while size <= n:
        half = size >> 1
        step = -2.0 * math.pi / size
        stage = [cmath.exp(1j * step * k) for k in range(half)]
        twiddles.append(stage)
        size <<= 1

    _BITREV_CACHE[n] = bitrev
    _TWIDDLE_CACHE[n] = twiddles
    return bitrev, twiddles


def _real_unpack_twiddles(nfft: int) -> List[complex]:
    tw = _REAL_TWIDDLE_CACHE.get(nfft)
    if tw is None:
        half = nfft >> 1
        step = -2.0 * math.pi / nfft
        tw = [cmath.exp(1j * step * k) for k in range(half)]
        _REAL_TWIDDLE_CACHE[nfft] = tw
    return tw


def _radix2_fft_inplace(buf: List[complex], twiddles: List[List[complex]], nfft: int) -> List[complex]:
    size = 2
    for stage in twiddles:
        half = size >> 1
        for start in range(0, nfft, size):
            end = start + half
            for k in range(half):
                i_u = start + k
                i_v = end + k
                u = buf[i_u]
                v = buf[i_v] * stage[k]
                buf[i_u] = u + v
                buf[i_v] = u - v
        size <<= 1
    return buf


def radix2_fft(samples: Sequence[float], nfft: int) -> List[complex]:
    """Iterative Cooley-Tukey radix-2 FFT of a real sequence zero-padded to nfft."""
    bitrev, twiddles = _fft_tables(nfft)
    n_in = len(samples)
    if n_in > nfft:
        raise ValueError(f"Input length {n_in} exceeds nfft {nfft}")

    buf: List[complex] = [0j] * nfft
    for i in range(n_in):
        buf[bitrev[i]] = complex(samples[i], 0.0)

    return _radix2_fft_inplace(buf, twiddles, nfft)


def radix2_rfft_band_powers(
    samples: Sequence[float],
    nfft: int,
    k_min: int,
    k_max: int,
) -> List[float]:
    """Exact real-FFT band powers over k in [k_min, k_max] via a half-size complex FFT."""
    n_in = len(samples)
    if n_in > nfft:
        raise ValueError(f"Input length {n_in} exceeds nfft {nfft}")
    half_n = nfft >> 1
    bitrev, twiddles = _fft_tables(half_n)
    unpack = _real_unpack_twiddles(nfft)

    buf: List[complex] = [0j] * half_n
    full_pairs = n_in >> 1
    for j in range(full_pairs):
        buf[bitrev[j]] = complex(samples[2 * j], samples[2 * j + 1])
    if n_in & 1:
        buf[bitrev[full_pairs]] = complex(samples[n_in - 1], 0.0)

    spec_z = _radix2_fft_inplace(buf, twiddles, half_n)

    powers = [0.0] * (k_max - k_min + 1)
    for idx, k in enumerate(range(k_min, k_max + 1)):
        if k == 0:
            c = complex(spec_z[0].real + spec_z[0].imag, 0.0)
        elif k == half_n:
            c = complex(spec_z[0].real - spec_z[0].imag, 0.0)
        else:
            zk = spec_z[k]
            zmk_conj = spec_z[half_n - k].conjugate()
            even = 0.5 * (zk + zmk_conj)
            odd = -0.5j * (zk - zmk_conj)
            c = even + unpack[k] * odd
        powers[idx] = c.real * c.real + c.imag * c.imag
    return powers


def radix2_dual_real_band_powers(
    samples_a: Sequence[float],
    samples_b: Sequence[float],
    nfft: int,
    k_min: int,
    k_max: int,
) -> Tuple[List[float], List[float]]:
    """Exact simultaneous band powers of two real sequences via a single nfft complex FFT."""
    n_a = len(samples_a)
    n_b = len(samples_b)
    if n_a > nfft or n_b > nfft:
        raise ValueError(f"Input lengths ({n_a}, {n_b}) exceed nfft {nfft}")
    bitrev, twiddles = _fft_tables(nfft)

    buf: List[complex] = [0j] * nfft
    n_common = min(n_a, n_b)
    for i in range(n_common):
        buf[bitrev[i]] = complex(samples_a[i], samples_b[i])
    for i in range(n_common, n_a):
        buf[bitrev[i]] = complex(samples_a[i], 0.0)
    for i in range(n_common, n_b):
        buf[bitrev[i]] = complex(0.0, samples_b[i])

    spec_z = _radix2_fft_inplace(buf, twiddles, nfft)

    n_bins = k_max - k_min + 1
    powers_a = [0.0] * n_bins
    powers_b = [0.0] * n_bins
    for idx, k in enumerate(range(k_min, k_max + 1)):
        if k == 0:
            ca = complex(spec_z[0].real, 0.0)
            cb = complex(spec_z[0].imag, 0.0)
        else:
            zk = spec_z[k]
            zmk_conj = spec_z[nfft - k].conjugate()
            ca = 0.5 * (zk + zmk_conj)
            cb = -0.5j * (zk - zmk_conj)
        powers_a[idx] = ca.real * ca.real + ca.imag * ca.imag
        powers_b[idx] = cb.real * cb.real + cb.imag * cb.imag
    return powers_a, powers_b


@dataclass(frozen=True)
class PeakEstimate:
    bpm: Optional[float]
    raw_peak_bpm: Optional[float]
    best_power: float
    rival_ratio: float
    mass_density: float
    valid: bool


def _peak_from_band_powers(
    powers: Sequence[float],
    k_min: int,
    df_bpm: float,
    mass_density_min: float,
) -> PeakEstimate:
    best_idx = 0
    best_val = -1.0
    total_power = 0.0
    for idx, p in enumerate(powers):
        total_power += p
        if p > best_val:
            best_val = p
            best_idx = idx

    if best_val <= 0.0 or total_power <= 0.0:
        return PeakEstimate(None, None, 0.0, 0.0, 0.0, False)

    k_best = k_min + best_idx
    raw_bpm = k_best * df_bpm

    # Log-power parabolic refinement around discrete peak bin.
    delta = 0.0
    interp_power = best_val
    if 0 < best_idx < len(powers) - 1:
        p_l = powers[best_idx - 1]
        p_c = powers[best_idx]
        p_r = powers[best_idx + 1]
        if p_l > 0.0 and p_c > 0.0 and p_r > 0.0:
            ll = math.log(p_l)
            lc = math.log(p_c)
            lr = math.log(p_r)
            denom = ll - 2.0 * lc + lr
            if denom < -1e-12:
                delta = max(-0.5, min(0.5, 0.5 * (ll - lr) / denom))
                lp_peak = lc - 0.25 * (ll - lr) * delta
                interp_power = max(best_val, math.exp(lp_peak))

    bpm = (k_best + delta) * df_bpm

    # Rival peak outside ±10 BPM of dominant peak.
    rival_val = 0.0
    for idx, p in enumerate(powers):
        bin_bpm = (k_min + idx) * df_bpm
        if abs(bin_bpm - bpm) > RIVAL_EXCL_BPM and p > rival_val:
            rival_val = p

    rival_ratio = interp_power / rival_val if rival_val > 0.0 else float("inf")
    mass_density = interp_power / (total_power * df_bpm)

    valid = (
        interp_power > 0.0
        and rival_ratio >= RIVAL_RATIO_MIN
        and mass_density >= mass_density_min
    )
    return PeakEstimate(
        bpm=bpm if valid else None,
        raw_peak_bpm=raw_bpm,
        best_power=interp_power,
        rival_ratio=rival_ratio,
        mass_density=mass_density,
        valid=valid,
    )


def hann_peak_bpm(
    wave: Sequence[float],
    fs_hz: float = FS_HZ,
    nfft: Optional[int] = None,
    mass_density_min: float = MASS_DENSITY_MIN,
) -> PeakEstimate:
    """Estimate dominant cardiac BPM via Hann-windowed radix-2 FFT + parabolic interpolation."""
    n = len(wave)
    if n < 32:
        return PeakEstimate(None, None, 0.0, 0.0, 0.0, False)

    if nfft is None:
        nfft = FULL_NFFT if n >= 512 else HALF_NFFT

    df_bpm = (fs_hz / float(nfft)) * 60.0
    k_min = max(1, int(math.floor(SEARCH_MIN_BPM / df_bpm)))
    k_max = min((nfft // 2) - 1, int(math.ceil(SEARCH_MAX_BPM / df_bpm)))
    if k_max <= k_min:
        return PeakEstimate(None, None, 0.0, 0.0, 0.0, False)

    mean_val = sum(wave) / float(n)
    win = _hann_window(n)
    tapered = [(wave[i] - mean_val) * win[i] for i in range(n)]

    powers = radix2_rfft_band_powers(tapered, nfft, k_min, k_max)
    return _peak_from_band_powers(powers, k_min, df_bpm, mass_density_min)


def _local_peak_to_bg(
    powers: Sequence[float],
    k_min: int,
    df_bpm: float,
    bpm: float,
    interp_power: float,
) -> float:
    """Ratio of interpolated peak power to median power in local shoulders [5.5, 16.0] BPM."""
    if interp_power <= 0.0:
        return 0.0
    shoulder: List[float] = []
    for idx, p in enumerate(powers):
        dist = abs((k_min + idx) * df_bpm - bpm)
        if LOCAL_BG_INNER_BPM <= dist <= LOCAL_BG_OUTER_BPM:
            shoulder.append(p)
    if not shoulder:
        return float("inf")
    shoulder.sort()
    m = len(shoulder)
    mid = m >> 1
    bg_med = shoulder[mid] if (m & 1) else 0.5 * (shoulder[mid - 1] + shoulder[mid])
    return interp_power / bg_med if bg_med > 0.0 else float("inf")


def _segment_phase_coherence(
    tap_h1: Sequence[float],
    tap_mid: Sequence[float],
    tap_h2: Sequence[float],
    bpm_full: float,
    fs_hz: float = FS_HZ,
) -> Tuple[float, float]:
    """Compute 3-segment (C_3) and disjoint-half (C_12) complex phase-amplitude coherence at f0."""
    w = -2.0 * math.pi * (bpm_full / 60.0) / fs_hz
    c_step = math.cos(w)
    s_step = math.sin(w)

    def _dft_at_f0(tap: Sequence[float], offset: int) -> Tuple[float, float]:
        cr = math.cos(w * offset)
        ci = math.sin(w * offset)
        sr = 0.0
        si = 0.0
        for x in tap:
            sr += x * cr
            si += x * ci
            ncr = cr * c_step - ci * s_step
            ci = cr * s_step + ci * c_step
            cr = ncr
        return sr, si

    r1, i1 = _dft_at_f0(tap_h1, 0)
    rm, im = _dft_at_f0(tap_mid, HALF_LEN >> 1)
    r2, i2 = _dft_at_f0(tap_h2, HALF_LEN)

    p1 = r1 * r1 + i1 * i1
    pm = rm * rm + im * im
    p2 = r2 * r2 + i2 * i2

    denom3 = 3.0 * (p1 + pm + p2)
    if denom3 > 0.0:
        sr3 = r1 + rm + r2
        si3 = i1 + im + i2
        c3 = (sr3 * sr3 + si3 * si3) / denom3
    else:
        c3 = 0.0

    denom12 = 2.0 * (p1 + p2)
    if denom12 > 0.0:
        sr12 = r1 + r2
        si12 = i1 + i2
        c12 = (sr12 * sr12 + si12 * si12) / denom12
    else:
        c12 = 0.0

    return c3, c12


def _quarter_coherence_and_stationarity(
    seg: Sequence[float],
    bpm_full: float,
    fs_hz: float = FS_HZ,
) -> Tuple[float, float]:
    """Compute 4-quarter (5 s) phase-amplitude coherence C_4 and min/max amplitude ratio at f0."""
    w = -2.0 * math.pi * (bpm_full / 60.0) / fs_hz
    c_step = math.cos(w)
    s_step = math.sin(w)
    win_q = _hann_window(QUARTER_LEN)

    sum_r = 0.0
    sum_i = 0.0
    sum_p = 0.0
    min_amp = float("inf")
    max_amp = 0.0

    for q in range(4):
        off = q * QUARTER_LEN
        q_seg = seg[off:off + QUARTER_LEN]
        q_mean = sum(q_seg) / float(QUARTER_LEN)
        cr = math.cos(w * off)
        ci = math.sin(w * off)
        sr = 0.0
        si = 0.0
        for i in range(QUARTER_LEN):
            x = (q_seg[i] - q_mean) * win_q[i]
            sr += x * cr
            si += x * ci
            ncr = cr * c_step - ci * s_step
            ci = cr * s_step + ci * c_step
            cr = ncr
        p = sr * sr + si * si
        amp = math.sqrt(p)
        sum_r += sr
        sum_i += si
        sum_p += p
        if amp < min_amp:
            min_amp = amp
        if amp > max_amp:
            max_amp = amp

    c4 = (sum_r * sum_r + sum_i * sum_i) / (4.0 * sum_p) if sum_p > 0.0 else 0.0
    amp_ratio = (min_amp / max_amp) if max_amp > 0.0 else 0.0
    return c4, amp_ratio


@dataclass(frozen=True)
class CameraWindowEstimate:
    window_start: float
    window_end: float
    window_mid: float
    bpm_full: Optional[float]
    bpm_h1: Optional[float]
    bpm_h2: Optional[float]
    half_delta_bpm: Optional[float]
    r_cam_bpm_per_s: Optional[float]
    spectral_ok: bool
    half_spectral_ok: bool
    legacy_half_gate_ok: bool
    tight_half_gate_ok: bool
    rival_ratio: float
    mass_density: float
    bpm_mid: Optional[float] = None
    seg_spread_bpm: Optional[float] = None
    local_peak_to_bg: float = 0.0
    phase_coherence_3seg: float = 0.0
    phase_coherence_12: float = 0.0
    phase_coherence_4q: float = 0.0
    amp_ratio_4q: float = 0.0
    pre_window_20s_ok: bool = True


def estimate_camera_window(
    signal: Sequence[float],
    window_start: float,
    fs_hz: float = FS_HZ,
    half_mass_density_min: float = MASS_DENSITY_MIN,
) -> CameraWindowEstimate:
    """Evaluate MirrXor's 20 s full + three 10 s (left/mid/right) + 4-quarter coherence spectra."""
    idx0 = int(round(window_start * fs_hz))
    idx1 = idx0 + FULL_LEN
    if idx0 < 0 or idx1 > len(signal):
        raise ValueError(f"Window [{window_start}, {window_start + WINDOW_S}] out of bounds")

    seg = signal[idx0:idx1]
    # Full 20 s Hann spectrum (retaining band powers for local peak-to-background check).
    df_full = (fs_hz / float(FULL_NFFT)) * 60.0
    k_min_f = max(1, int(math.floor(SEARCH_MIN_BPM / df_full)))
    k_max_f = min((FULL_NFFT // 2) - 1, int(math.ceil(SEARCH_MAX_BPM / df_full)))
    mean_full = sum(seg) / float(FULL_LEN)
    win_f = _hann_window(FULL_LEN)
    tap_full = [(seg[i] - mean_full) * win_f[i] for i in range(FULL_LEN)]
    pow_full = radix2_rfft_band_powers(tap_full, FULL_NFFT, k_min_f, k_max_f)
    full_est = _peak_from_band_powers(pow_full, k_min_f, df_full, MASS_DENSITY_MIN)

    # Compute left [0, 10 s] and right [10, 20 s] 10 s spectra in one exact 512-pt complex FFT.
    df_half = (fs_hz / float(HALF_NFFT)) * 60.0
    k_min_h = max(1, int(math.floor(SEARCH_MIN_BPM / df_half)))
    k_max_h = min((HALF_NFFT // 2) - 1, int(math.ceil(SEARCH_MAX_BPM / df_half)))
    win_h = _hann_window(HALF_LEN)
    seg_h1 = seg[:HALF_LEN]
    seg_h2 = seg[HALF_LEN:]
    mean_h1 = sum(seg_h1) / float(HALF_LEN)
    mean_h2 = sum(seg_h2) / float(HALF_LEN)
    tap_h1 = [(seg_h1[i] - mean_h1) * win_h[i] for i in range(HALF_LEN)]
    tap_h2 = [(seg_h2[i] - mean_h2) * win_h[i] for i in range(HALF_LEN)]
    pow_h1, pow_h2 = radix2_dual_real_band_powers(tap_h1, tap_h2, HALF_NFFT, k_min_h, k_max_h)
    h1_est = _peak_from_band_powers(pow_h1, k_min_h, df_half, half_mass_density_min)
    h2_est = _peak_from_band_powers(pow_h2, k_min_h, df_half, half_mass_density_min)

    # Compute middle [5, 15 s] 10 s spectrum.
    mid_offset = HALF_LEN >> 1
    seg_mid = seg[mid_offset:mid_offset + HALF_LEN]
    mean_mid = sum(seg_mid) / float(HALF_LEN)
    tap_mid = [(seg_mid[i] - mean_mid) * win_h[i] for i in range(HALF_LEN)]
    pow_mid = radix2_rfft_band_powers(tap_mid, HALF_NFFT, k_min_h, k_max_h)
    mid_est = _peak_from_band_powers(pow_mid, k_min_h, df_half, half_mass_density_min)

    window_end = window_start + WINDOW_S
    window_mid = window_start + 0.5 * WINDOW_S

    spectral_ok = (
        full_est.valid
        and full_est.bpm is not None
        and ACCEPT_MIN_BPM <= full_est.bpm <= ACCEPT_MAX_BPM
    )
    half_spectral_ok = (
        h1_est.valid
        and h2_est.valid
        and h1_est.bpm is not None
        and h2_est.bpm is not None
    )
    three_seg_spectral_ok = (
        half_spectral_ok
        and mid_est.valid
        and mid_est.bpm is not None
    )

    local_peak_to_bg = 0.0
    c3 = 0.0
    c12 = 0.0
    c4 = 0.0
    amp_ratio_4q = 0.0
    if spectral_ok and full_est.bpm is not None:
        local_peak_to_bg = _local_peak_to_bg(pow_full, k_min_f, df_full, full_est.bpm, full_est.best_power)
        c3, c12 = _segment_phase_coherence(tap_h1, tap_mid, tap_h2, full_est.bpm, fs_hz=fs_hz)
        c4, amp_ratio_4q = _quarter_coherence_and_stationarity(seg, full_est.bpm, fs_hz=fs_hz)

    half_delta: Optional[float] = None
    r_cam: Optional[float] = None
    seg_spread: Optional[float] = None
    legacy_ok = False
    tight_ok = False
    if spectral_ok and half_spectral_ok and full_est.bpm is not None and h1_est.bpm is not None and h2_est.bpm is not None:
        half_delta = h2_est.bpm - h1_est.bpm
        r_cam = half_delta / (0.5 * WINDOW_S)
        legacy_ok = (
            abs(h1_est.bpm - full_est.bpm) <= 5.0
            and abs(h2_est.bpm - full_est.bpm) <= 5.0
        )
        if three_seg_spectral_ok and mid_est.bpm is not None:
            seg_lo = min(h1_est.bpm, mid_est.bpm, h2_est.bpm)
            seg_hi = max(h1_est.bpm, mid_est.bpm, h2_est.bpm)
            seg_spread = seg_hi - seg_lo
            max_to_full = max(
                abs(h1_est.bpm - full_est.bpm),
                abs(mid_est.bpm - full_est.bpm),
                abs(h2_est.bpm - full_est.bpm),
            )
            tight_ok = (
                seg_spread <= SEG_SPREAD_MAX_BPM
                and max_to_full <= SEG_TO_FULL_MAX_BPM
                and local_peak_to_bg >= LOCAL_PEAK_TO_BG_MIN
                and c3 >= PHASE_COHERENCE_3SEG_MIN
                and c12 >= PHASE_COHERENCE_12_MIN
                and c4 >= PHASE_COHERENCE_4Q_MIN
                and amp_ratio_4q >= AMP_RATIO_4Q_MIN
            )

    # Compute 20 s pre-window camera steadiness lazily only when tight_ok passes (for unknown source).
    pre_window_20s_ok = True
    if tight_ok and h1_est.bpm is not None and idx0 >= PRE_WINDOW_20S_OFFSETS[0]:
        for sh in PRE_WINDOW_20S_OFFSETS:
            if idx0 >= sh:
                seg_p = signal[idx0 - sh:idx0 - sh + HALF_LEN]
                mean_p = sum(seg_p) / float(HALF_LEN)
                tap_p = [(seg_p[i] - mean_p) * win_h[i] for i in range(HALF_LEN)]
                pow_p = radix2_rfft_band_powers(tap_p, HALF_NFFT, k_min_h, k_max_h)
                pe = _peak_from_band_powers(pow_p, k_min_h, df_half, half_mass_density_min)
                if not pe.valid or pe.bpm is None or abs(pe.bpm - h1_est.bpm) > PRE_WINDOW_20S_MAX_DELTA_BPM:
                    pre_window_20s_ok = False
                    break

    return CameraWindowEstimate(
        window_start=window_start,
        window_end=window_end,
        window_mid=window_mid,
        bpm_full=full_est.bpm if spectral_ok else None,
        bpm_h1=h1_est.bpm if h1_est.valid else None,
        bpm_h2=h2_est.bpm if h2_est.valid else None,
        half_delta_bpm=half_delta,
        r_cam_bpm_per_s=r_cam,
        spectral_ok=spectral_ok,
        half_spectral_ok=half_spectral_ok,
        legacy_half_gate_ok=legacy_ok,
        tight_half_gate_ok=tight_ok,
        rival_ratio=full_est.rival_ratio,
        mass_density=full_est.mass_density,
        bpm_mid=mid_est.bpm if mid_est.valid else None,
        seg_spread_bpm=seg_spread,
        local_peak_to_bg=local_peak_to_bg,
        phase_coherence_3seg=c3,
        phase_coherence_12=c12,
        phase_coherence_4q=c4,
        amp_ratio_4q=amp_ratio_4q,
        pre_window_20s_ok=pre_window_20s_ok,
    )
