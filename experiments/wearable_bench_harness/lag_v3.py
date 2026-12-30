"""Self-contained pure-stdlib Lag-Alignment v3 engine (exact 29b4a37 math).

Ported cleanly from origin/qxlsz/sprint-lag-align-v3 (29b4a37:
experiments/support/lag_alignment/{spectral.py,alignment.py}, 20/20 audit attacks
cleared) with explicit harness ref_source mapping:
  - "apple_watch_workout" -> "watch_workout" (tau_hat=7.0 s or bench_cal, 3-seg gate + OLS residual guard)
  - "ble_chest_strap"     -> "chest_strap"   (tau_hat=0.0 s, 5 s mean-grouped ref guard)
  - "unknown"             -> "unknown"       (strictest conservative abstention)
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
import cmath
from dataclasses import dataclass
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

# Spectral constants (locked in 29b4a37)
FS_HZ = 30.0
WINDOW_S = 20.0
FULL_LEN = 600
HALF_LEN = 300
QUARTER_LEN = FULL_LEN // 4  # 150 samples = 5.0 s
FULL_NFFT = 1024
HALF_NFFT = 512

SEARCH_MIN_BPM = 30.0
SEARCH_MAX_BPM = 210.0
ACCEPT_MIN_BPM = 55.0
ACCEPT_MAX_BPM = 165.0
RIVAL_EXCL_BPM = 10.0
RIVAL_RATIO_MIN = 1.6
MASS_DENSITY_MIN = 0.09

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

# Alignment & reference-guard constants (locked in 29b4a37)
HANN_MAX_GAP_HALF_S = 4.0
HANN_MAX_INTERNAL_GAP_S = 8.0
HANN_END_SETTLE_MARGIN_S = 2.5
HANN_MIN_SAMPLES = 3
HANN_MIN_MASS = 0.75

REF_GUARD_MAX_SLOPE = 0.25          # BPM/s
REF_GUARD_MAX_RANGE = 6.0           # BPM peak-to-peak
REF_GUARD_MAX_STEP = 4.0            # BPM consecutive sample jump
REF_GUARD_MAX_RESIDUAL_RANGE = 3.5  # BPM OLS-detrended residual range

STRAP_BIN_S = 5.0
UNKNOWN_SOURCE_MAX_SEG_SPREAD = 1.0
UNKNOWN_SOURCE_MAX_SLOPE = 0.10
UNKNOWN_SOURCE_MAX_RANGE = 4.0
UNKNOWN_SOURCE_MAX_STEP = 3.0
UNKNOWN_SOURCE_MAX_RESIDUAL_RANGE = 3.0

REF_SOURCE_MAP: Dict[str, str] = {
    "apple_watch_workout": "watch_workout",
    "watch_workout": "watch_workout",
    "ble_chest_strap": "chest_strap",
    "chest_strap": "chest_strap",
    "unknown": "unknown",
}

_BITREV_CACHE: Dict[int, List[int]] = {}
_TWIDDLE_CACHE: Dict[int, List[List[complex]]] = {}
_REAL_TWIDDLE_CACHE: Dict[int, List[complex]] = {}
_HANN_CACHE: Dict[int, List[float]] = {}


def normalize_ref_source(ref_source: Optional[str]) -> Tuple[str, str]:
    """Return (canonical_harness_label, lag_v3_internal_source)."""
    key = (ref_source or "unknown").strip().lower()
    if key not in REF_SOURCE_MAP:
        raise ValueError(
            f"Unsupported ref_source {ref_source!r}; expected one of "
            "('apple_watch_workout', 'ble_chest_strap', 'unknown')"
        )
    internal = REF_SOURCE_MAP[key]
    canonical = (
        "apple_watch_workout"
        if internal == "watch_workout"
        else ("ble_chest_strap" if internal == "chest_strap" else "unknown")
    )
    return canonical, internal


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
        twiddles.append([cmath.exp(1j * step * k) for k in range(half)])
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


def _radix2_fft_inplace(
    buf: List[complex],
    twiddles: List[List[complex]],
    nfft: int,
) -> List[complex]:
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


def radix2_rfft_band_powers(
    samples: Sequence[float],
    nfft: int,
    k_min: int,
    k_max: int,
) -> List[float]:
    n_in = len(samples)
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
    n_a = len(samples_a)
    n_b = len(samples_b)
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
    delta = 0.0
    interp_power = best_val
    if 0 < best_idx < len(powers) - 1:
        p_l = powers[best_idx - 1]
        p_c = powers[best_idx]
        p_r = powers[best_idx + 1]
        if p_l > 0.0 and p_c > 0.0 and p_r > 0.0:
            ll, lc, lr = math.log(p_l), math.log(p_c), math.log(p_r)
            denom = ll - 2.0 * lc + lr
            if denom < -1e-12:
                delta = max(-0.5, min(0.5, 0.5 * (ll - lr) / denom))
                lp_peak = lc - 0.25 * (ll - lr) * delta
                interp_power = max(best_val, math.exp(lp_peak))

    bpm = (k_best + delta) * df_bpm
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


def _local_peak_to_bg(
    powers: Sequence[float],
    k_min: int,
    df_bpm: float,
    bpm: float,
    interp_power: float,
) -> float:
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
    c3 = ((r1 + rm + r2) ** 2 + (i1 + im + i2) ** 2) / denom3 if denom3 > 0.0 else 0.0
    denom12 = 2.0 * (p1 + p2)
    c12 = ((r1 + r2) ** 2 + (i1 + i2) ** 2) / denom12 if denom12 > 0.0 else 0.0
    return c3, c12


def _quarter_coherence_and_stationarity(
    seg: Sequence[float],
    bpm_full: float,
    fs_hz: float = FS_HZ,
) -> Tuple[float, float]:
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
    window_id: str
    window_start: float
    window_end: float
    window_mid: float
    bpm_full: Optional[float]
    bpm_h1: Optional[float]
    bpm_h2: Optional[float]
    half_delta_bpm: Optional[float]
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
    *,
    window_id: Optional[str] = None,
    fs_hz: float = FS_HZ,
) -> CameraWindowEstimate:
    """Evaluate 20 s full + 3x10 s + 4-quarter coherence spectra (verbatim 29b4a37)."""
    idx0 = int(round(window_start * fs_hz))
    idx1 = idx0 + FULL_LEN
    if idx0 < 0 or idx1 > len(signal):
        raise ValueError(f"Window [{window_start}, {window_start + WINDOW_S}] out of bounds")

    seg = signal[idx0:idx1]
    df_full = (fs_hz / float(FULL_NFFT)) * 60.0
    k_min_f = max(1, int(math.floor(SEARCH_MIN_BPM / df_full)))
    k_max_f = min((FULL_NFFT // 2) - 1, int(math.ceil(SEARCH_MAX_BPM / df_full)))
    mean_full = sum(seg) / float(FULL_LEN)
    win_f = _hann_window(FULL_LEN)
    tap_full = [(seg[i] - mean_full) * win_f[i] for i in range(FULL_LEN)]
    pow_full = radix2_rfft_band_powers(tap_full, FULL_NFFT, k_min_f, k_max_f)
    full_est = _peak_from_band_powers(pow_full, k_min_f, df_full, MASS_DENSITY_MIN)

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
    h1_est = _peak_from_band_powers(pow_h1, k_min_h, df_half, MASS_DENSITY_MIN)
    h2_est = _peak_from_band_powers(pow_h2, k_min_h, df_half, MASS_DENSITY_MIN)

    mid_offset = HALF_LEN >> 1
    seg_mid = seg[mid_offset:mid_offset + HALF_LEN]
    mean_mid = sum(seg_mid) / float(HALF_LEN)
    tap_mid = [(seg_mid[i] - mean_mid) * win_h[i] for i in range(HALF_LEN)]
    pow_mid = radix2_rfft_band_powers(tap_mid, HALF_NFFT, k_min_h, k_max_h)
    mid_est = _peak_from_band_powers(pow_mid, k_min_h, df_half, MASS_DENSITY_MIN)

    window_end = window_start + WINDOW_S
    window_mid = window_start + 0.5 * WINDOW_S
    wid = window_id or f"w_{int(round(window_start)):04d}"

    spectral_ok = (
        full_est.valid
        and full_est.bpm is not None
        and ACCEPT_MIN_BPM <= full_est.bpm <= ACCEPT_MAX_BPM
    )
    half_spectral_ok = (
        h1_est.valid and h2_est.valid
        and h1_est.bpm is not None and h2_est.bpm is not None
    )
    three_seg_spectral_ok = (
        half_spectral_ok and mid_est.valid and mid_est.bpm is not None
    )

    local_peak_to_bg = 0.0
    c3 = c12 = c4 = amp_ratio_4q = 0.0
    if spectral_ok and full_est.bpm is not None:
        local_peak_to_bg = _local_peak_to_bg(pow_full, k_min_f, df_full, full_est.bpm, full_est.best_power)
        c3, c12 = _segment_phase_coherence(tap_h1, tap_mid, tap_h2, full_est.bpm, fs_hz=fs_hz)
        c4, amp_ratio_4q = _quarter_coherence_and_stationarity(seg, full_est.bpm, fs_hz=fs_hz)

    half_delta: Optional[float] = None
    seg_spread: Optional[float] = None
    legacy_ok = False
    tight_ok = False
    if spectral_ok and half_spectral_ok and full_est.bpm is not None and h1_est.bpm is not None and h2_est.bpm is not None:
        half_delta = h2_est.bpm - h1_est.bpm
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

    pre_window_20s_ok = True
    if tight_ok and h1_est.bpm is not None and idx0 >= PRE_WINDOW_20S_OFFSETS[0]:
        for sh in PRE_WINDOW_20S_OFFSETS:
            if idx0 >= sh:
                seg_p = signal[idx0 - sh:idx0 - sh + HALF_LEN]
                mean_p = sum(seg_p) / float(HALF_LEN)
                tap_p = [(seg_p[i] - mean_p) * win_h[i] for i in range(HALF_LEN)]
                pow_p = radix2_rfft_band_powers(tap_p, HALF_NFFT, k_min_h, k_max_h)
                pe = _peak_from_band_powers(pow_p, k_min_h, df_half, MASS_DENSITY_MIN)
                if not pe.valid or pe.bpm is None or abs(pe.bpm - h1_est.bpm) > PRE_WINDOW_20S_MAX_DELTA_BPM:
                    pre_window_20s_ok = False
                    break

    return CameraWindowEstimate(
        window_id=wid,
        window_start=window_start,
        window_end=window_end,
        window_mid=window_mid,
        bpm_full=full_est.bpm if spectral_ok else None,
        bpm_h1=h1_est.bpm if h1_est.valid else None,
        bpm_h2=h2_est.bpm if h2_est.valid else None,
        half_delta_bpm=half_delta,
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


def camera_window_from_dict(raw: Mapping[str, Any], index: int) -> CameraWindowEstimate:
    """Reconstruct CameraWindowEstimate from a pre-extracted JSONL record."""
    start_s = float(raw["start_s"])
    end_s = float(raw.get("end_s", start_s + WINDOW_S))
    bpm_full = None if raw.get("bpm_full") is None else float(raw["bpm_full"])
    bpm_h1 = None if raw.get("bpm_h1") is None else float(raw["bpm_h1"])
    bpm_mid = None if raw.get("bpm_mid") is None else float(raw["bpm_mid"])
    bpm_h2 = None if raw.get("bpm_h2") is None else float(raw["bpm_h2"])

    spectral_ok = bool(raw.get("spectral_ok", bpm_full is not None))
    half_spectral_ok = bool(raw.get("half_spectral_ok", bpm_h1 is not None and bpm_h2 is not None))
    local_pbg = float(raw.get("local_peak_to_bg", 100.0))
    c3 = float(raw.get("phase_coherence_3seg", 0.95))
    c12 = float(raw.get("phase_coherence_12", 0.95))
    c4 = float(raw.get("phase_coherence_4q", 0.95))
    amp4 = float(raw.get("amp_ratio_4q", 0.95))
    pre_ok = bool(raw.get("pre_window_20s_ok", True))

    half_delta = None
    seg_spread = None
    legacy_ok = False
    tight_ok = False
    if spectral_ok and half_spectral_ok and bpm_full is not None and bpm_h1 is not None and bpm_h2 is not None:
        half_delta = bpm_h2 - bpm_h1
        legacy_ok = abs(bpm_h1 - bpm_full) <= 5.0 and abs(bpm_h2 - bpm_full) <= 5.0
        if bpm_mid is not None:
            seg_spread = max(bpm_h1, bpm_mid, bpm_h2) - min(bpm_h1, bpm_mid, bpm_h2)
            max_to_full = max(abs(bpm_h1 - bpm_full), abs(bpm_mid - bpm_full), abs(bpm_h2 - bpm_full))
            tight_ok = (
                seg_spread <= SEG_SPREAD_MAX_BPM
                and max_to_full <= SEG_TO_FULL_MAX_BPM
                and local_pbg >= LOCAL_PEAK_TO_BG_MIN
                and c3 >= PHASE_COHERENCE_3SEG_MIN
                and c12 >= PHASE_COHERENCE_12_MIN
                and c4 >= PHASE_COHERENCE_4Q_MIN
                and amp4 >= AMP_RATIO_4Q_MIN
            )

    if "tight_half_gate_ok" in raw:
        tight_ok = bool(raw["tight_half_gate_ok"])

    return CameraWindowEstimate(
        window_id=str(raw.get("window_id", f"w_{index:04d}")),
        window_start=start_s,
        window_end=end_s,
        window_mid=0.5 * (start_s + end_s),
        bpm_full=bpm_full,
        bpm_h1=bpm_h1,
        bpm_h2=bpm_h2,
        half_delta_bpm=half_delta,
        spectral_ok=spectral_ok,
        half_spectral_ok=half_spectral_ok,
        legacy_half_gate_ok=legacy_ok,
        tight_half_gate_ok=tight_ok,
        rival_ratio=float(raw.get("rival_ratio", 10.0)),
        mass_density=float(raw.get("mass_density", 0.35)),
        bpm_mid=bpm_mid,
        seg_spread_bpm=seg_spread,
        local_peak_to_bg=local_pbg,
        phase_coherence_3seg=c3,
        phase_coherence_12=c12,
        phase_coherence_4q=c4,
        amp_ratio_4q=amp4,
        pre_window_20s_ok=pre_ok,
    )


@dataclass(frozen=True)
class CleanedReferenceSeries:
    times: Tuple[float, ...]
    bpms: Tuple[float, ...]
    bad_times: Tuple[float, ...]
    invalid_global: bool


def clean_reference_series(
    times: Sequence[float],
    bpms: Sequence[float],
) -> CleanedReferenceSeries:
    if len(times) != len(bpms):
        return CleanedReferenceSeries((), (), (), True)
    valid_pairs: List[Tuple[float, float]] = []
    bad_times: List[float] = []
    for t_raw, b_raw in zip(times, bpms):
        t_val = float(t_raw)
        b_val = float(b_raw)
        if not math.isfinite(t_val):
            return CleanedReferenceSeries((), (), (), True)
        if not math.isfinite(b_val):
            bad_times.append(t_val)
            continue
        valid_pairs.append((t_val, b_val))

    valid_pairs.sort(key=lambda pair: pair[0])
    dedup_t: List[float] = []
    dedup_b: List[float] = []
    for t_val, b_val in valid_pairs:
        if dedup_t and abs(t_val - dedup_t[-1]) <= 1e-9:
            if abs(b_val - dedup_b[-1]) > 1e-6:
                bad_times.append(t_val)
            continue
        dedup_t.append(t_val)
        dedup_b.append(b_val)
    bad_times.sort()
    return CleanedReferenceSeries(tuple(dedup_t), tuple(dedup_b), tuple(bad_times), False)


def _has_bad_in_interval(bad_times: Sequence[float], t_lo: float, t_hi: float) -> bool:
    if not bad_times:
        return False
    idx = bisect_left(bad_times, t_lo)
    return idx < len(bad_times) and bad_times[idx] <= t_hi


def group_strap_means(
    times: Sequence[float],
    bpms: Sequence[float],
    window_start: float,
    window_end: float,
    bin_s: float = STRAP_BIN_S,
) -> Tuple[List[float], List[float]]:
    duration = window_end - window_start
    if duration <= 0.0 or bin_s <= 0.0 or not times:
        return [], []
    n_bins = max(1, int(round(duration / bin_s)))
    sums_t = [0.0] * n_bins
    sums_b = [0.0] * n_bins
    counts = [0] * n_bins
    for t_val, b_val in zip(times, bpms):
        if t_val < window_start or t_val > window_end:
            continue
        idx = int((t_val - window_start) / bin_s)
        idx = max(0, min(n_bins - 1, idx))
        sums_t[idx] += t_val
        sums_b[idx] += b_val
        counts[idx] += 1
    out_t: List[float] = []
    out_b: List[float] = []
    for k in range(n_bins):
        if counts[k] > 0:
            out_t.append(sums_t[k] / float(counts[k]))
            out_b.append(sums_b[k] / float(counts[k]))
    return out_t, out_b


def hann_mass_integral(a: float, b: float) -> float:
    a_c = max(0.0, min(1.0, a))
    b_c = max(0.0, min(1.0, b))
    if b_c <= a_c:
        return 0.0
    two_pi = 2.0 * math.pi
    return (b_c - a_c) - (math.sin(two_pi * b_c) - math.sin(two_pi * a_c)) / two_pi


@dataclass(frozen=True)
class HannReferenceResult:
    bpm: Optional[float]
    sample_count: int
    mass_coverage: float
    ok: bool


def hann_matched_reference(
    times: Sequence[float],
    bpms: Sequence[float],
    window_start: float,
    window_end: float,
    tau_ref: float,
    *,
    now_s: Optional[float] = None,
) -> HannReferenceResult:
    duration = window_end - window_start
    if duration <= 0.0 or not (math.isfinite(window_start) and math.isfinite(window_end) and math.isfinite(tau_ref)):
        return HannReferenceResult(None, 0, 0.0, False)

    cleaned = clean_reference_series(times, bpms)
    if cleaned.invalid_global or not cleaned.times:
        return HannReferenceResult(None, 0, 0.0, False)

    t_lo = window_start + tau_ref
    t_hi = window_end + tau_ref
    if _has_bad_in_interval(cleaned.bad_times, t_lo, t_hi):
        return HannReferenceResult(None, 0, 0.0, False)

    if now_s is not None:
        if not math.isfinite(now_s) or now_s < t_hi:
            return HannReferenceResult(None, 0, 0.0, False)
    elif cleaned.times[-1] < t_hi - HANN_END_SETTLE_MARGIN_S:
        return HannReferenceResult(None, 0, 0.0, False)

    i0 = bisect_left(cleaned.times, t_lo)
    i1 = bisect_right(cleaned.times, t_hi)
    count = i1 - i0
    if count == 0:
        return HannReferenceResult(None, 0, 0.0, False)

    ts_in = cleaned.times[i0:i1]
    vals = cleaned.bpms[i0:i1]
    if ts_in[0] - t_lo > HANN_MAX_INTERNAL_GAP_S or t_hi - ts_in[-1] > HANN_MAX_INTERNAL_GAP_S:
        return HannReferenceResult(None, count, 0.0, False)
    for j in range(1, count):
        if ts_in[j] - ts_in[j - 1] > HANN_MAX_INTERNAL_GAP_S:
            return HannReferenceResult(None, count, 0.0, False)

    half_u = HANN_MAX_GAP_HALF_S / duration
    us = [(t_val - t_lo) / duration for t_val in ts_in]
    total_mass = 0.0
    weighted_sum = 0.0
    for j in range(count):
        u_j = us[j]
        left_bound = 0.0 if j == 0 else 0.5 * (us[j - 1] + u_j)
        right_bound = 1.0 if j == count - 1 else 0.5 * (u_j + us[j + 1])
        a_j = max(0.0, left_bound, u_j - half_u)
        b_j = min(1.0, right_bound, u_j + half_u)
        m_j = hann_mass_integral(a_j, b_j)
        total_mass += m_j
        weighted_sum += m_j * vals[j]

    if count < HANN_MIN_SAMPLES or total_mass < HANN_MIN_MASS or total_mass <= 0.0:
        return HannReferenceResult(None, count, total_mass, False)

    bpm_out = weighted_sum / total_mass
    if not math.isfinite(bpm_out):
        return HannReferenceResult(None, count, total_mass, False)
    return HannReferenceResult(bpm_out, count, total_mass, True)


@dataclass(frozen=True)
class RefGuardStats:
    sample_count: int
    slope_bpm_per_s: Optional[float]
    range_bpm: Optional[float]
    max_step_bpm: Optional[float]
    ok: bool
    residual_range_bpm: Optional[float] = None


def evaluate_ref_guard(
    times: Sequence[float],
    bpms: Sequence[float],
    window_start: float,
    window_end: float,
    *,
    max_slope: float = REF_GUARD_MAX_SLOPE,
    max_range: float = REF_GUARD_MAX_RANGE,
    max_step: float = REF_GUARD_MAX_STEP,
    group_bin_s: Optional[float] = None,
    max_residual_range: Optional[float] = None,
) -> RefGuardStats:
    cleaned = clean_reference_series(times, bpms)
    if cleaned.invalid_global or not cleaned.times:
        return RefGuardStats(0, None, None, None, False, None)
    if _has_bad_in_interval(cleaned.bad_times, window_start, window_end):
        return RefGuardStats(0, None, None, None, False, None)

    i0 = bisect_left(cleaned.times, window_start)
    i1 = bisect_right(cleaned.times, window_end)
    ts: Sequence[float] = cleaned.times[i0:i1]
    ys: Sequence[float] = cleaned.bpms[i0:i1]
    if group_bin_s is not None and group_bin_s > 0.0:
        ts, ys = group_strap_means(ts, ys, window_start, window_end, bin_s=group_bin_s)

    n = len(ts)
    if n < 3:
        return RefGuardStats(n, None, None, None, False, None)

    range_bpm = max(ys) - min(ys)
    max_step_bpm = max(abs(ys[j] - ys[j - 1]) for j in range(1, n))

    t_mean = sum(ts) / float(n)
    y_mean = sum(ys) / float(n)
    s_tt = sum((t_val - t_mean) ** 2 for t_val in ts)
    s_ty = sum((t_val - t_mean) * (y_val - y_mean) for t_val, y_val in zip(ts, ys))
    if s_tt <= 1e-9:
        return RefGuardStats(n, None, range_bpm, max_step_bpm, False, None)

    slope = s_ty / s_tt
    intercept = y_mean - slope * t_mean
    residuals = [y_val - (intercept + slope * t_val) for t_val, y_val in zip(ts, ys)]
    residual_range = max(residuals) - min(residuals)
    ok = (
        abs(slope) <= max_slope
        and range_bpm <= max_range
        and max_step_bpm <= max_step
        and (max_residual_range is None or residual_range <= max_residual_range)
    )
    return RefGuardStats(n, slope, range_bpm, max_step_bpm, ok, residual_range)


def _median_dt_in_window(times: Sequence[float], t_lo: float, t_hi: float) -> Optional[float]:
    i0 = bisect_left(times, t_lo)
    i1 = bisect_right(times, t_hi)
    sub = times[i0:i1]
    if len(sub) < 2:
        return None
    dts = sorted(sub[k] - sub[k - 1] for k in range(1, len(sub)) if sub[k] > sub[k - 1])
    if not dts:
        return None
    m = len(dts)
    return dts[m >> 1] if (m & 1) else 0.5 * (dts[(m >> 1) - 1] + dts[m >> 1])


@dataclass(frozen=True)
class PairDecision:
    window_id: str
    window_start: float
    window_end: float
    accepted: bool
    reason: str
    ref_source: str
    tau_hat_s: float
    cam_bpm: Optional[float]
    ref_bpm: Optional[float]
    error_bpm: Optional[float]


def pair_window_lag_v3(
    cam: CameraWindowEstimate,
    ref_times: Sequence[float],
    ref_bpms: Sequence[float],
    *,
    ref_source: str = "apple_watch_workout",
    tau_mode: str = "prior_7p0",
    tau_bench_cal: float = 7.0,
    now_s: Optional[float] = None,
) -> PairDecision:
    """Evaluate Lag-v3 P6/P8 dual-gated pairing for one camera window."""
    canonical_src, internal_src = normalize_ref_source(ref_source)
    is_ecg = internal_src == "chest_strap"

    if is_ecg:
        tau_hat = 0.0
    elif tau_mode == "prior_4p5":
        tau_hat = 4.5
    elif tau_mode == "bench_cal":
        tau_hat = float(tau_bench_cal)
    else:
        tau_hat = 7.0

    # 1. Camera primary spectral gate
    if not cam.spectral_ok or cam.bpm_full is None:
        return PairDecision(cam.window_id, cam.window_start, cam.window_end, False, "camera_abstain", canonical_src, tau_hat, None, None, None)

    # 2. Camera 3-segment spectral & coherence gate
    if not cam.half_spectral_ok:
        return PairDecision(cam.window_id, cam.window_start, cam.window_end, False, "camera_half_abstain", canonical_src, tau_hat, cam.bpm_full, None, None)
    if not cam.tight_half_gate_ok:
        return PairDecision(cam.window_id, cam.window_start, cam.window_end, False, "camera_tight_2p5_reject", canonical_src, tau_hat, cam.bpm_full, None, None)
    if internal_src == "unknown":
        if cam.seg_spread_bpm is None or cam.seg_spread_bpm > UNKNOWN_SOURCE_MAX_SEG_SPREAD:
            return PairDecision(cam.window_id, cam.window_start, cam.window_end, False, "unknown_source_ramp_abstain", canonical_src, tau_hat, cam.bpm_full, None, None)
        if not cam.pre_window_20s_ok:
            return PairDecision(cam.window_id, cam.window_start, cam.window_end, False, "unknown_source_pre_transient_abstain", canonical_src, tau_hat, cam.bpm_full, None, None)

    # 3. Hann-matched reference quadrature
    matched = hann_matched_reference(
        ref_times,
        ref_bpms,
        cam.window_start,
        cam.window_end,
        tau_hat,
        now_s=now_s,
    )
    if not matched.ok or matched.bpm is None:
        return PairDecision(cam.window_id, cam.window_start, cam.window_end, False, "hann_coverage_reject", canonical_src, tau_hat, cam.bpm_full, None, None)

    # 4. ref_source-aware reference slope / range / step / residual guard
    group_bin_s: Optional[float] = STRAP_BIN_S if is_ecg else None
    if internal_src == "unknown":
        cleaned = clean_reference_series(ref_times, ref_bpms)
        if not cleaned.invalid_global:
            med_dt = _median_dt_in_window(cleaned.times, cam.window_start + tau_hat, cam.window_end + tau_hat)
            if med_dt is not None and med_dt < 2.0:
                group_bin_s = STRAP_BIN_S

    max_slope = UNKNOWN_SOURCE_MAX_SLOPE if internal_src == "unknown" else REF_GUARD_MAX_SLOPE
    max_range = UNKNOWN_SOURCE_MAX_RANGE if internal_src == "unknown" else REF_GUARD_MAX_RANGE
    max_step = UNKNOWN_SOURCE_MAX_STEP if internal_src == "unknown" else REF_GUARD_MAX_STEP
    max_res: Optional[float] = (
        None
        if is_ecg
        else (UNKNOWN_SOURCE_MAX_RESIDUAL_RANGE if internal_src == "unknown" else REF_GUARD_MAX_RESIDUAL_RANGE)
    )
    guard = evaluate_ref_guard(
        ref_times,
        ref_bpms,
        cam.window_start + tau_hat,
        cam.window_end + tau_hat,
        max_slope=max_slope,
        max_range=max_range,
        max_step=max_step,
        group_bin_s=group_bin_s,
        max_residual_range=max_res,
    )
    if not guard.ok:
        return PairDecision(cam.window_id, cam.window_start, cam.window_end, False, "ref_slope_burst_reject", canonical_src, tau_hat, cam.bpm_full, matched.bpm, None)

    return PairDecision(
        window_id=cam.window_id,
        window_start=cam.window_start,
        window_end=cam.window_end,
        accepted=True,
        reason="accepted",
        ref_source=canonical_src,
        tau_hat_s=tau_hat,
        cam_bpm=cam.bpm_full,
        ref_bpm=matched.bpm,
        error_bpm=cam.bpm_full - matched.bpm,
    )


def summarize_pair_decisions(
    decisions: Sequence[PairDecision],
    *,
    wrong_threshold_bpm: float = 2.0,
) -> Dict[str, Any]:
    """Summarize Lag-v3 pairing yield, MAE, wrong accepts, and rejection breakdown."""
    total = len(decisions)
    accepted = [d for d in decisions if d.accepted and d.error_bpm is not None]
    n_acc = len(accepted)
    reason_counts: Dict[str, int] = {}
    for d in decisions:
        reason_counts[d.reason] = reason_counts.get(d.reason, 0) + 1

    if n_acc > 0:
        abs_errs = [abs(d.error_bpm) for d in accepted if d.error_bpm is not None]
        signed_errs = [d.error_bpm for d in accepted if d.error_bpm is not None]
        mae_bpm: Optional[float] = round(sum(abs_errs) / n_acc, 4)
        bias_bpm: Optional[float] = round(sum(signed_errs) / n_acc, 4)
        max_abs_err: Optional[float] = round(max(abs_errs), 4)
        wrong_count = sum(1 for e in abs_errs if e > wrong_threshold_bpm)
        wrong_of_acc_pct = round(100.0 * wrong_count / n_acc, 4)
    else:
        mae_bpm = None
        bias_bpm = None
        max_abs_err = None
        wrong_count = 0
        wrong_of_acc_pct = 0.0

    ref_source = decisions[0].ref_source if decisions else "unknown"
    tau_hat_s = decisions[0].tau_hat_s if decisions else 0.0

    return {
        "ref_source": ref_source,
        "tau_hat_s": tau_hat_s,
        "total_windows": total,
        "accepted_windows": n_acc,
        "acceptance_rate": round(n_acc / total, 4) if total > 0 else 0.0,
        "mae_bpm": mae_bpm,
        "bias_bpm": bias_bpm,
        "max_abs_error_bpm": max_abs_err,
        "wrong_accept_threshold_bpm": wrong_threshold_bpm,
        "wrong_accept_count": wrong_count,
        "wrong_accept_rate_pct": wrong_of_acc_pct,
        "reason_counts": dict(sorted(reason_counts.items())),
    }
