"""Pure-stdlib lag-alignment v3 engine for MirrXor Mac trace pairing.

Ports the verified v3 algorithm (commit 29b4a37, 20/20 adversarial audit pass)
using only the Python standard library — zero third-party, GUI, hardware,
network, or filesystem dependencies.

Key guarantees:
- Explicit ``ref_source`` metadata with fail-closed defaults:
  ``apple_watch_workout`` (tau_hat=7.0 s), ``ble_chest_strap`` (tau_hat=0.0 s,
  5 s mean-grouped guard), and ``unknown_legacy`` (fail-closed default for
  unlabelled Watch CSV / Relay / Shortcut / BLE traces: strict 1.0 BPM
  3-segment spread, 20 s pre-window steadiness, stricter reference guard, and
  automatic 5 s grouping on high-rate streams).
- Camera-side 3-segment consistency, local peak-to-background ratio (>= 25.0),
  3-segment & 4-quarter complex phase coherence, and 4-quarter envelope
  stationarity (exact 30 Hz v3 parity plus 10 Hz ``green_ac_10hz`` support).
- Strict reference sanitization (length checks, non-finite rejection, sorting,
  exact duplicate deduplication, conflicting-BPM interval poisoning, 8 s max
  internal gap, and window-end settle guard).
- Strict exclusion of ``Early`` (10-19 s) and disturbance-masked provisional
  windows from calibration/pairing pairs.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
import cmath
from dataclasses import dataclass
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Locked v3 spectral constants (exact parity with 29b4a37 spectral.py)
# ---------------------------------------------------------------------------
FS_HZ: float = 30.0
WINDOW_S: float = 20.0
FULL_LEN: int = 600
HALF_LEN: int = 300
FULL_NFFT: int = 1024
HALF_NFFT: int = 512
QUARTER_LEN: int = FULL_LEN // 4  # 150 samples = 5.0 s

# Native 10 Hz trace constants for mac_app's 200-sample green_ac_10hz windows
TRACE_10HZ_FS: float = 10.0
TRACE_10HZ_FULL_LEN: int = 200
TRACE_10HZ_HALF_LEN: int = 100
TRACE_10HZ_QUARTER_LEN: int = 50
TRACE_10HZ_FULL_NFFT: int = 512
TRACE_10HZ_HALF_NFFT: int = 256

SEARCH_MIN_BPM: float = 30.0
SEARCH_MAX_BPM: float = 210.0
ACCEPT_MIN_BPM: float = 55.0
ACCEPT_MAX_BPM: float = 165.0
RIVAL_EXCL_BPM: float = 10.0
RIVAL_RATIO_MIN: float = 1.6
MASS_DENSITY_MIN: float = 0.09
HALF_MASS_DENSITY_ENBW: float = 0.045

LOCAL_BG_INNER_BPM: float = 5.5
LOCAL_BG_OUTER_BPM: float = 16.0
LOCAL_PEAK_TO_BG_MIN: float = 25.0
PHASE_COHERENCE_3SEG_MIN: float = 0.78
PHASE_COHERENCE_12_MIN: float = 0.72
PHASE_COHERENCE_4Q_MIN: float = 0.80
AMP_RATIO_4Q_MIN: float = 0.40
SEG_SPREAD_MAX_BPM: float = 2.5
SEG_TO_FULL_MAX_BPM: float = 3.0
PRE_WINDOW_20S_OFFSETS: Tuple[int, ...] = (150, 300, 450, 600)
PRE_WINDOW_20S_OFFSETS_S: Tuple[float, ...] = (5.0, 10.0, 15.0, 20.0)
PRE_WINDOW_20S_MAX_DELTA_BPM: float = 2.5

# ---------------------------------------------------------------------------
# Locked v3 alignment constants (exact parity with 29b4a37 alignment.py)
# ---------------------------------------------------------------------------
CAUSAL_MAX_LAG_S: float = 1.6
HANN_MAX_GAP_HALF_S: float = 4.0
HANN_MAX_INTERNAL_GAP_S: float = 8.0
HANN_END_SETTLE_MARGIN_S: float = 2.5
HANN_MIN_SAMPLES: int = 3
HANN_MIN_MASS: float = 0.75

REF_GUARD_PRE_S: float = 5.0
REF_GUARD_POST_S: float = 10.0
REF_GUARD_EXT_PRE_S: float = 5.0
REF_GUARD_MAX_SLOPE: float = 0.25
REF_GUARD_MAX_RANGE: float = 6.0
REF_GUARD_MAX_STEP: float = 4.0
REF_GUARD_MAX_RESIDUAL_RANGE: float = 3.5

STRAP_BIN_S: float = 5.0
UNKNOWN_SOURCE_MAX_SEG_SPREAD: float = 1.0
UNKNOWN_SOURCE_MAX_SLOPE: float = 0.10
UNKNOWN_SOURCE_MAX_RANGE: float = 4.0
UNKNOWN_SOURCE_MAX_STEP: float = 3.0
UNKNOWN_SOURCE_MAX_RESIDUAL_RANGE: float = 3.0

VALID_REF_SOURCES: Tuple[str, ...] = ("chest_strap", "watch_workout", "unknown")
MAC_REF_SOURCES: Tuple[str, ...] = (
    "apple_watch_workout",
    "ble_chest_strap",
    "unknown_legacy",
)

_MAC_TO_CORE_SOURCE: Dict[str, Tuple[str, str]] = {
    "apple_watch_workout": ("apple_watch_workout", "watch_workout"),
    "watch_workout": ("apple_watch_workout", "watch_workout"),
    "ble_chest_strap": ("ble_chest_strap", "chest_strap"),
    "chest_strap": ("ble_chest_strap", "chest_strap"),
    "unknown_legacy": ("unknown_legacy", "unknown"),
    "unknown": ("unknown_legacy", "unknown"),
    # Legacy transport labels cannot prove Watch workout 4-10 s lag or 0 s ECG:
    # always fail closed to unknown_legacy / unknown.
    "relay": ("unknown_legacy", "unknown"),
    "csv": ("unknown_legacy", "unknown"),
    "shortcut": ("unknown_legacy", "unknown"),
    "ble": ("unknown_legacy", "unknown"),
    "typed": ("unknown_legacy", "unknown"),
    "manual": ("unknown_legacy", "unknown"),
    "manual ≈": ("unknown_legacy", "unknown"),
}

_BITREV_CACHE: Dict[int, List[int]] = {}
_TWIDDLE_CACHE: Dict[int, List[List[complex]]] = {}
_REAL_TWIDDLE_CACHE: Dict[int, List[complex]] = {}
_HANN_CACHE: Dict[int, List[float]] = {}


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def normalize_mac_ref_source(ref_source: Optional[str] = None) -> Tuple[str, str]:
    """Map an explicit or legacy Mac reference source to ``(mac_source, core_source)``.

    Omitted (``None`` or empty) and legacy transport labels (``Relay``, ``CSV``,
    ``Shortcut``, ``BLE``, ``Manual ≈``, ``typed``) fail closed to
    ``("unknown_legacy", "unknown")``. Unrecognized explicit names raise
    ``ValueError``.
    """
    if ref_source is None:
        return ("unknown_legacy", "unknown")
    if not isinstance(ref_source, str):
        raise ValueError(f"ref_source must be a string or None, got {type(ref_source).__name__}")
    key = ref_source.strip().lower()
    if not key:
        return ("unknown_legacy", "unknown")
    mapped = _MAC_TO_CORE_SOURCE.get(key)
    if mapped is None:
        raise ValueError(
            f"Unknown ref_source: {ref_source!r}, expected one of {MAC_REF_SOURCES}"
        )
    return mapped


# ---------------------------------------------------------------------------
# Pure-stdlib Hann-windowed radix-2 FFT & v3 spectral estimators
# ---------------------------------------------------------------------------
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


def _radix2_fft_inplace(
    buf: List[complex], twiddles: List[List[complex]], nfft: int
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
        if not math.isfinite(p):
            return PeakEstimate(None, None, 0.0, 0.0, 0.0, False)
        total_power += p
        if p > best_val:
            best_val = p
            best_idx = idx

    if best_val <= 0.0 or total_power <= 0.0 or not math.isfinite(total_power):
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
            ll = math.log(p_l)
            lc = math.log(p_c)
            lr = math.log(p_r)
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
        and math.isfinite(bpm)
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
    if n < 32 or not (_is_finite_number(fs_hz) and fs_hz > 0.0):
        return PeakEstimate(None, None, 0.0, 0.0, 0.0, False)
    if not all(_is_finite_number(x) for x in wave):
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
    half_len: int = HALF_LEN,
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
    rm, im = _dft_at_f0(tap_mid, half_len >> 1)
    r2, i2 = _dft_at_f0(tap_h2, half_len)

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
    quarter_len: int = QUARTER_LEN,
) -> Tuple[float, float]:
    """Compute 4-quarter (5 s) phase-amplitude coherence C_4 and min/max amplitude ratio at f0."""
    w = -2.0 * math.pi * (bpm_full / 60.0) / fs_hz
    c_step = math.cos(w)
    s_step = math.sin(w)
    win_q = _hann_window(quarter_len)

    sum_r = 0.0
    sum_i = 0.0
    sum_p = 0.0
    min_amp = float("inf")
    max_amp = 0.0

    for q in range(4):
        off = q * quarter_len
        q_seg = seg[off:off + quarter_len]
        q_mean = sum(q_seg) / float(quarter_len)
        cr = math.cos(w * off)
        ci = math.sin(w * off)
        sr = 0.0
        si = 0.0
        for i in range(quarter_len):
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


def _invalid_camera_estimate(window_start: float) -> CameraWindowEstimate:
    w_start = float(window_start) if _is_finite_number(window_start) else 0.0
    return CameraWindowEstimate(
        window_start=w_start,
        window_end=w_start + WINDOW_S,
        window_mid=w_start + 0.5 * WINDOW_S,
        bpm_full=None,
        bpm_h1=None,
        bpm_h2=None,
        half_delta_bpm=None,
        r_cam_bpm_per_s=None,
        spectral_ok=False,
        half_spectral_ok=False,
        legacy_half_gate_ok=False,
        tight_half_gate_ok=False,
        rival_ratio=0.0,
        mass_density=0.0,
        pre_window_20s_ok=False,
    )


def _evaluate_window_segment(
    seg: Sequence[float],
    window_start: float,
    *,
    fs_hz: float,
    full_len: int,
    half_len: int,
    quarter_len: int,
    full_nfft: int,
    half_nfft: int,
    half_mass_density_min: float,
    pre_segments: Sequence[Sequence[float]] = (),
) -> CameraWindowEstimate:
    if len(seg) != full_len or not _is_finite_number(window_start):
        return _invalid_camera_estimate(window_start)
    if not all(_is_finite_number(x) for x in seg):
        return _invalid_camera_estimate(window_start)

    df_full = (fs_hz / float(full_nfft)) * 60.0
    k_min_f = max(1, int(math.floor(SEARCH_MIN_BPM / df_full)))
    k_max_f = min((full_nfft // 2) - 1, int(math.ceil(SEARCH_MAX_BPM / df_full)))
    mean_full = sum(seg) / float(full_len)
    win_f = _hann_window(full_len)
    tap_full = [(seg[i] - mean_full) * win_f[i] for i in range(full_len)]
    pow_full = radix2_rfft_band_powers(tap_full, full_nfft, k_min_f, k_max_f)
    full_est = _peak_from_band_powers(pow_full, k_min_f, df_full, MASS_DENSITY_MIN)

    df_half = (fs_hz / float(half_nfft)) * 60.0
    k_min_h = max(1, int(math.floor(SEARCH_MIN_BPM / df_half)))
    k_max_h = min((half_nfft // 2) - 1, int(math.ceil(SEARCH_MAX_BPM / df_half)))
    win_h = _hann_window(half_len)
    seg_h1 = seg[:half_len]
    seg_h2 = seg[half_len:]
    mean_h1 = sum(seg_h1) / float(half_len)
    mean_h2 = sum(seg_h2) / float(half_len)
    tap_h1 = [(seg_h1[i] - mean_h1) * win_h[i] for i in range(half_len)]
    tap_h2 = [(seg_h2[i] - mean_h2) * win_h[i] for i in range(half_len)]
    pow_h1, pow_h2 = radix2_dual_real_band_powers(tap_h1, tap_h2, half_nfft, k_min_h, k_max_h)
    h1_est = _peak_from_band_powers(pow_h1, k_min_h, df_half, half_mass_density_min)
    h2_est = _peak_from_band_powers(pow_h2, k_min_h, df_half, half_mass_density_min)

    mid_offset = half_len >> 1
    seg_mid = seg[mid_offset:mid_offset + half_len]
    mean_mid = sum(seg_mid) / float(half_len)
    tap_mid = [(seg_mid[i] - mean_mid) * win_h[i] for i in range(half_len)]
    pow_mid = radix2_rfft_band_powers(tap_mid, half_nfft, k_min_h, k_max_h)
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
        local_peak_to_bg = _local_peak_to_bg(
            pow_full, k_min_f, df_full, full_est.bpm, full_est.best_power
        )
        c3, c12 = _segment_phase_coherence(
            tap_h1, tap_mid, tap_h2, full_est.bpm, fs_hz=fs_hz, half_len=half_len
        )
        c4, amp_ratio_4q = _quarter_coherence_and_stationarity(
            seg, full_est.bpm, fs_hz=fs_hz, quarter_len=quarter_len
        )

    half_delta: Optional[float] = None
    r_cam: Optional[float] = None
    seg_spread: Optional[float] = None
    legacy_ok = False
    tight_ok = False
    if (
        spectral_ok
        and half_spectral_ok
        and full_est.bpm is not None
        and h1_est.bpm is not None
        and h2_est.bpm is not None
    ):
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

    pre_window_20s_ok = True
    if tight_ok and h1_est.bpm is not None and pre_segments:
        for seg_p in pre_segments:
            if len(seg_p) != half_len or not all(_is_finite_number(x) for x in seg_p):
                pre_window_20s_ok = False
                break
            mean_p = sum(seg_p) / float(half_len)
            tap_p = [(seg_p[i] - mean_p) * win_h[i] for i in range(half_len)]
            pow_p = radix2_rfft_band_powers(tap_p, half_nfft, k_min_h, k_max_h)
            pe = _peak_from_band_powers(pow_p, k_min_h, df_half, half_mass_density_min)
            if (
                not pe.valid
                or pe.bpm is None
                or abs(pe.bpm - h1_est.bpm) > PRE_WINDOW_20S_MAX_DELTA_BPM
            ):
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


def estimate_camera_window(
    signal: Sequence[float],
    window_start: float,
    fs_hz: float = FS_HZ,
    half_mass_density_min: float = MASS_DENSITY_MIN,
) -> CameraWindowEstimate:
    """Evaluate MirrXor's 20 s full + three 10 s + 4-quarter coherence spectra (30 Hz v3 parity)."""
    idx0 = int(round(window_start * fs_hz))
    idx1 = idx0 + FULL_LEN
    if idx0 < 0 or idx1 > len(signal):
        raise ValueError(f"Window [{window_start}, {window_start + WINDOW_S}] out of bounds")

    seg = signal[idx0:idx1]
    pre_segs: List[Sequence[float]] = []
    if idx0 >= PRE_WINDOW_20S_OFFSETS[0]:
        for sh in PRE_WINDOW_20S_OFFSETS:
            if idx0 >= sh:
                pre_segs.append(signal[idx0 - sh:idx0 - sh + HALF_LEN])

    return _evaluate_window_segment(
        seg,
        window_start,
        fs_hz=fs_hz,
        full_len=FULL_LEN,
        half_len=HALF_LEN,
        quarter_len=QUARTER_LEN,
        full_nfft=FULL_NFFT,
        half_nfft=HALF_NFFT,
        half_mass_density_min=half_mass_density_min,
        pre_segments=pre_segs,
    )


def estimate_camera_window_10hz(
    signal_10hz: Sequence[float],
    window_start: float,
    *,
    pre_segments_10hz: Sequence[Sequence[float]] = (),
    half_mass_density_min: float = HALF_MASS_DENSITY_ENBW,
) -> CameraWindowEstimate:
    """Evaluate v3 spectral + 3-segment + 4-quarter coherence on mac_app's 200-sample 10 Hz trace."""
    return _evaluate_window_segment(
        signal_10hz,
        window_start,
        fs_hz=TRACE_10HZ_FS,
        full_len=TRACE_10HZ_FULL_LEN,
        half_len=TRACE_10HZ_HALF_LEN,
        quarter_len=TRACE_10HZ_QUARTER_LEN,
        full_nfft=TRACE_10HZ_FULL_NFFT,
        half_nfft=TRACE_10HZ_HALF_NFFT,
        half_mass_density_min=half_mass_density_min,
        pre_segments=pre_segments_10hz,
    )


# ---------------------------------------------------------------------------
# Reference sanitization, Hann quadrature, 5 s chest-strap guard & v3 policy
# ---------------------------------------------------------------------------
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
    """Sort by timestamp, deduplicate exact copies, and flag non-finite or conflicting readings."""
    if len(times) != len(bpms):
        return CleanedReferenceSeries((), (), (), True)

    valid_pairs: List[Tuple[float, float]] = []
    bad_times: List[float] = []
    for t_raw, b_raw in zip(times, bpms):
        if isinstance(t_raw, bool) or isinstance(b_raw, bool):
            return CleanedReferenceSeries((), (), (), True)
        try:
            t_val = float(t_raw)
            b_val = float(b_raw)
        except (TypeError, ValueError):
            return CleanedReferenceSeries((), (), (), True)
        if not math.isfinite(t_val):
            return CleanedReferenceSeries((), (), (), True)
        if not math.isfinite(b_val):
            bad_times.append(t_val)
            continue
        valid_pairs.append((t_val, b_val))

    valid_pairs.sort(key=lambda pair: pair[0])

    dedup_times: List[float] = []
    dedup_bpms: List[float] = []
    for t_val, b_val in valid_pairs:
        if dedup_times and abs(t_val - dedup_times[-1]) <= 1e-9:
            if abs(b_val - dedup_bpms[-1]) > 1e-6:
                bad_times.append(t_val)
            continue
        dedup_times.append(t_val)
        dedup_bpms.append(b_val)

    bad_times.sort()
    return CleanedReferenceSeries(
        times=tuple(dedup_times),
        bpms=tuple(dedup_bpms),
        bad_times=tuple(bad_times),
        invalid_global=False,
    )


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
    """Aggregate readings in [window_start, window_end] into equal-width bin means."""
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
        if idx < 0:
            idx = 0
        elif idx >= n_bins:
            idx = n_bins - 1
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
    """Exact normalized Hann integral over [a, b] subset of [0, 1]."""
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
    max_gap_half_s: float = HANN_MAX_GAP_HALF_S,
    max_internal_gap_s: float = HANN_MAX_INTERNAL_GAP_S,
    min_samples: int = HANN_MIN_SAMPLES,
    min_mass: float = HANN_MIN_MASS,
    now_s: Optional[float] = None,
    _cleaned: Optional[CleanedReferenceSeries] = None,
) -> HannReferenceResult:
    """Compute cleaned Voronoi Hann-kernel-matched reference HR over [t_start+tau, t_end+tau]."""
    if not (
        _is_finite_number(window_start)
        and _is_finite_number(window_end)
        and _is_finite_number(tau_ref)
    ):
        return HannReferenceResult(None, 0, 0.0, False)
    duration = window_end - window_start
    if duration <= 0.0:
        return HannReferenceResult(None, 0, 0.0, False)

    cleaned = _cleaned if _cleaned is not None else clean_reference_series(times, bpms)
    if cleaned.invalid_global or not cleaned.times:
        return HannReferenceResult(None, 0, 0.0, False)

    t_lo = window_start + tau_ref
    t_hi = window_end + tau_ref

    if _has_bad_in_interval(cleaned.bad_times, t_lo, t_hi):
        return HannReferenceResult(None, 0, 0.0, False)

    if now_s is not None:
        if not _is_finite_number(now_s) or now_s < t_hi:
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

    if ts_in[0] - t_lo > max_internal_gap_s or t_hi - ts_in[-1] > max_internal_gap_s:
        return HannReferenceResult(None, count, 0.0, False)
    for j in range(1, count):
        if ts_in[j] - ts_in[j - 1] > max_internal_gap_s:
            return HannReferenceResult(None, count, 0.0, False)

    half_u = max_gap_half_s / duration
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

    if count < min_samples or total_mass < min_mass or total_mass <= 0.0:
        return HannReferenceResult(None, count, total_mass, False)

    bpm_out = weighted_sum / total_mass
    if not math.isfinite(bpm_out):
        return HannReferenceResult(None, count, total_mass, False)

    return HannReferenceResult(
        bpm=bpm_out,
        sample_count=count,
        mass_coverage=total_mass,
        ok=True,
    )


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
    pre_s: float = REF_GUARD_PRE_S,
    post_s: float = REF_GUARD_POST_S,
    max_slope: float = REF_GUARD_MAX_SLOPE,
    max_range: float = REF_GUARD_MAX_RANGE,
    max_step: float = REF_GUARD_MAX_STEP,
    group_bin_s: Optional[float] = None,
    max_residual_range: Optional[float] = None,
    _cleaned: Optional[CleanedReferenceSeries] = None,
) -> RefGuardStats:
    """Cleaned reference-side OLS slope, range, burst-step, and optional residual guard."""
    cleaned = _cleaned if _cleaned is not None else clean_reference_series(times, bpms)
    if cleaned.invalid_global or not cleaned.times:
        return RefGuardStats(0, None, None, None, False, None)

    t_lo = window_start - pre_s
    t_hi = window_end + post_s
    if _has_bad_in_interval(cleaned.bad_times, t_lo, t_hi):
        return RefGuardStats(0, None, None, None, False, None)

    i0 = bisect_left(cleaned.times, t_lo)
    i1 = bisect_right(cleaned.times, t_hi)
    ts: Sequence[float] = cleaned.times[i0:i1]
    ys: Sequence[float] = cleaned.bpms[i0:i1]

    if group_bin_s is not None and group_bin_s > 0.0:
        ts, ys = group_strap_means(ts, ys, t_lo, t_hi, bin_s=group_bin_s)

    n = len(ts)
    if n < 3:
        return RefGuardStats(n, None, None, None, False, None)

    y_min = min(ys)
    y_max = max(ys)
    range_bpm = y_max - y_min

    max_step_bpm = 0.0
    for j in range(1, n):
        step = abs(ys[j] - ys[j - 1])
        if step > max_step_bpm:
            max_step_bpm = step

    t_mean = sum(ts) / float(n)
    y_mean = sum(ys) / float(n)
    s_tt = 0.0
    s_ty = 0.0
    for t_val, y_val in zip(ts, ys):
        dt = t_val - t_mean
        s_tt += dt * dt
        s_ty += dt * (y_val - y_mean)

    if s_tt <= 1e-9:
        return RefGuardStats(n, None, range_bpm, max_step_bpm, False, None)

    slope = s_ty / s_tt
    intercept = y_mean - slope * t_mean
    res_min = float("inf")
    res_max = float("-inf")
    for t_val, y_val in zip(ts, ys):
        r_val = y_val - (intercept + slope * t_val)
        if r_val < res_min:
            res_min = r_val
        if r_val > res_max:
            res_max = r_val
    residual_range = res_max - res_min

    ok = (
        abs(slope) <= max_slope
        and range_bpm <= max_range
        and max_step_bpm <= max_step
        and (max_residual_range is None or residual_range <= max_residual_range)
    )
    return RefGuardStats(
        sample_count=n,
        slope_bpm_per_s=slope,
        range_bpm=range_bpm,
        max_step_bpm=max_step_bpm,
        ok=ok,
        residual_range_bpm=residual_range,
    )


@dataclass(frozen=True)
class PolicySpec:
    policy_id: str
    label: str
    pairing_mode: str        # "causal", "midpoint", "hann_matched"
    tau_mode: str            # "none", "prior_4p5", "prior_7p0", "bench_cal"
    camera_gate: str         # "legacy_5p0", "tight_2p5"
    use_ref_guard: bool


POLICY_SPECS: Tuple[PolicySpec, ...] = (
    PolicySpec(
        policy_id="P1_causal_legacy",
        label="Causal right-edge (Mac/Web live) + legacy ±5 BPM gate",
        pairing_mode="causal",
        tau_mode="none",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P2_midpoint_legacy",
        label="Unshifted midpoint (Web correlation.js) + legacy ±5 BPM gate",
        pairing_mode="midpoint",
        tau_mode="none",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P3_hann_prior4p5_legacy",
        label="Hann-matched (tau_hat=4.5 s audit prior) + legacy ±5 BPM gate",
        pairing_mode="hann_matched",
        tau_mode="prior_4p5",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P4_hann_prior7p0_legacy",
        label="Hann-matched (tau_hat=7.0 s minimax prior) + legacy ±5 BPM gate",
        pairing_mode="hann_matched",
        tau_mode="prior_7p0",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P5_hann_prior7p0_gate2p5_cam",
        label="Hann-matched (tau_hat=7.0 s) + camera 2.5 BPM inter-half gate",
        pairing_mode="hann_matched",
        tau_mode="prior_7p0",
        camera_gate="tight_2p5",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P6_hann_prior7p0_gate2p5_dual",
        label="Hann-matched (tau_hat=7.0 s) + dual 2.5 BPM & Watch burst/slope gate",
        pairing_mode="hann_matched",
        tau_mode="prior_7p0",
        camera_gate="tight_2p5",
        use_ref_guard=True,
    ),
    PolicySpec(
        policy_id="P7_hann_benchcal_legacy",
        label="Hann-matched (bench-calibrated tau_hat) + legacy ±5 BPM gate",
        pairing_mode="hann_matched",
        tau_mode="bench_cal",
        camera_gate="legacy_5p0",
        use_ref_guard=False,
    ),
    PolicySpec(
        policy_id="P8_hann_benchcal_gate2p5_dual",
        label="Hann-matched (bench-calibrated tau_hat) + dual 2.5 BPM & Watch gate",
        pairing_mode="hann_matched",
        tau_mode="bench_cal",
        camera_gate="tight_2p5",
        use_ref_guard=True,
    ),
)

POLICY_BY_ID: Dict[str, PolicySpec] = {p.policy_id: p for p in POLICY_SPECS}
V3_DEFAULT_POLICY: PolicySpec = POLICY_BY_ID["P6_hann_prior7p0_gate2p5_dual"]
V3_CALIBRATED_POLICY: PolicySpec = POLICY_BY_ID["P8_hann_benchcal_gate2p5_dual"]


@dataclass(frozen=True)
class PolicyDecision:
    accepted: bool
    reason: str
    cam_bpm: Optional[float]
    ref_bpm: Optional[float]
    error_bpm: Optional[float]


def resolve_tau_hat(policy: PolicySpec, is_ecg: bool, tau_bench_cal: float) -> float:
    if is_ecg:
        return 0.0
    if policy.tau_mode == "prior_4p5":
        return 4.5
    if policy.tau_mode == "prior_7p0":
        return 7.0
    if policy.tau_mode == "bench_cal":
        return tau_bench_cal
    return 0.0


def resolve_ref_source(is_ecg: bool, ref_source: Optional[str]) -> str:
    """Resolve core v3 ``ref_source`` (supports both v3 and Mac app canonical names)."""
    if ref_source is None:
        return "chest_strap" if is_ecg else "watch_workout"
    if ref_source in VALID_REF_SOURCES:
        return ref_source
    if isinstance(ref_source, str):
        key = ref_source.strip().lower()
        if key == "apple_watch_workout":
            return "watch_workout"
        if key == "ble_chest_strap":
            return "chest_strap"
        if key == "unknown_legacy":
            return "unknown"
    raise ValueError(
        f"Unknown ref_source: {ref_source!r}, expected one of {VALID_REF_SOURCES} or {MAC_REF_SOURCES}"
    )


def _median_dt_in_window(
    times: Sequence[float],
    t_lo: float,
    t_hi: float,
) -> Optional[float]:
    i0 = bisect_left(times, t_lo)
    i1 = bisect_right(times, t_hi)
    if i1 - i0 < 2:
        return None
    dts = sorted(times[i] - times[i - 1] for i in range(i0 + 1, i1))
    m = len(dts)
    mid = m >> 1
    return dts[mid] if (m & 1) else 0.5 * (dts[mid - 1] + dts[mid])


def evaluate_policy(
    policy: PolicySpec,
    *,
    anchor_time: float,
    anchor_bpm: float,
    cam_causal: CameraWindowEstimate,
    cam_mid: CameraWindowEstimate,
    ref_times: Sequence[float],
    ref_bpms: Sequence[float],
    is_ecg: bool,
    tau_bench_cal: float,
    align_ref_guard_to_hann_window: bool = False,
    ref_source: Optional[str] = None,
    now_s: Optional[float] = None,
) -> PolicyDecision:
    """Evaluate a single v3 lag-alignment policy on one window opportunity."""
    cam = cam_causal if policy.pairing_mode == "causal" else cam_mid
    effective_source = resolve_ref_source(is_ecg, ref_source)
    effective_is_ecg = effective_source == "chest_strap"

    # 1. Camera spectral validity.
    if not cam.spectral_ok or cam.bpm_full is None:
        return PolicyDecision(False, "camera_spectral_abstain", None, None, None)

    # 2. Camera ramp / 3-segment consistency & narrowband motion gate.
    if not cam.half_spectral_ok:
        return PolicyDecision(False, "camera_half_abstain", cam.bpm_full, None, None)
    if policy.camera_gate == "legacy_5p0":
        if not cam.legacy_half_gate_ok:
            return PolicyDecision(False, "camera_legacy_ramp_reject", cam.bpm_full, None, None)
    elif policy.camera_gate == "tight_2p5":
        if not cam.tight_half_gate_ok:
            return PolicyDecision(False, "camera_tight_2p5_reject", cam.bpm_full, None, None)
        if effective_source == "unknown":
            if cam.seg_spread_bpm is None or cam.seg_spread_bpm > UNKNOWN_SOURCE_MAX_SEG_SPREAD:
                return PolicyDecision(False, "unknown_source_ramp_abstain", cam.bpm_full, None, None)
            if not cam.pre_window_20s_ok:
                return PolicyDecision(
                    False, "unknown_source_pre_transient_abstain", cam.bpm_full, None, None
                )
    else:
        raise ValueError(f"Unknown camera_gate: {policy.camera_gate}")

    cleaned: Optional[CleanedReferenceSeries] = None

    # 3. Reference pairing.
    if policy.pairing_mode == "causal":
        if (
            not (_is_finite_number(anchor_time) and _is_finite_number(anchor_bpm))
            or anchor_time < cam.window_start
            or (cam.window_end - anchor_time) > CAUSAL_MAX_LAG_S
            or anchor_time > cam.window_end
        ):
            return PolicyDecision(False, "causal_tolerance_miss", cam.bpm_full, None, None)
        ref_bpm = float(anchor_bpm)
    elif policy.pairing_mode == "midpoint":
        if (
            not (_is_finite_number(anchor_time) and _is_finite_number(anchor_bpm))
            or abs(cam.window_mid - anchor_time) > 1.0
        ):
            return PolicyDecision(False, "midpoint_tolerance_miss", cam.bpm_full, None, None)
        ref_bpm = float(anchor_bpm)
    elif policy.pairing_mode == "hann_matched":
        cleaned = clean_reference_series(ref_times, ref_bpms)
        tau_hat = resolve_tau_hat(policy, is_ecg=effective_is_ecg, tau_bench_cal=tau_bench_cal)
        matched = hann_matched_reference(
            ref_times,
            ref_bpms,
            cam.window_start,
            cam.window_end,
            tau_hat,
            now_s=now_s,
            _cleaned=cleaned,
        )
        if not matched.ok or matched.bpm is None:
            return PolicyDecision(False, "hann_coverage_reject", cam.bpm_full, None, None)
        ref_bpm = matched.bpm
    else:
        raise ValueError(f"Unknown pairing_mode: {policy.pairing_mode}")

    # 4. Optional reference-side slope, burst & curvature guard.
    if policy.use_ref_guard:
        if cleaned is None:
            cleaned = clean_reference_series(ref_times, ref_bpms)
        tau_hat = resolve_tau_hat(policy, is_ecg=effective_is_ecg, tau_bench_cal=tau_bench_cal)
        group_bin_s: Optional[float] = STRAP_BIN_S if effective_is_ecg else None
        if effective_source == "unknown" and not cleaned.invalid_global:
            med_dt = _median_dt_in_window(
                cleaned.times,
                cam.window_start + tau_hat,
                cam.window_end + tau_hat,
            )
            if med_dt is not None and med_dt < 2.0:
                group_bin_s = STRAP_BIN_S

        max_slope = UNKNOWN_SOURCE_MAX_SLOPE if effective_source == "unknown" else REF_GUARD_MAX_SLOPE
        max_range = UNKNOWN_SOURCE_MAX_RANGE if effective_source == "unknown" else REF_GUARD_MAX_RANGE
        max_step = UNKNOWN_SOURCE_MAX_STEP if effective_source == "unknown" else REF_GUARD_MAX_STEP
        max_res: Optional[float] = (
            None
            if effective_is_ecg
            else (
                UNKNOWN_SOURCE_MAX_RESIDUAL_RANGE
                if effective_source == "unknown"
                else REF_GUARD_MAX_RESIDUAL_RANGE
            )
        )

        if align_ref_guard_to_hann_window:
            guard = evaluate_ref_guard(
                ref_times,
                ref_bpms,
                cam.window_start + tau_hat,
                cam.window_end + tau_hat,
                pre_s=0.0,
                post_s=0.0,
                max_slope=max_slope,
                max_range=max_range,
                max_step=max_step,
                group_bin_s=group_bin_s,
                max_residual_range=max_res,
                _cleaned=cleaned,
            )
        else:
            guard = evaluate_ref_guard(
                ref_times,
                ref_bpms,
                cam.window_start,
                cam.window_end,
                max_slope=max_slope,
                max_range=max_range,
                max_step=max_step,
                group_bin_s=group_bin_s,
                _cleaned=cleaned,
            )
        if not guard.ok:
            return PolicyDecision(False, "ref_slope_burst_reject", cam.bpm_full, ref_bpm, None)

    return PolicyDecision(
        accepted=True,
        reason="accepted",
        cam_bpm=cam.bpm_full,
        ref_bpm=ref_bpm,
        error_bpm=cam.bpm_full - ref_bpm,
    )


# ---------------------------------------------------------------------------
# Mac app trace-pairing integration layer (relative-time, privacy-safe)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class AlignedWindowDecision:
    start_s: float
    end_s: float
    accepted: bool
    reason: str
    camera_bpm: Optional[float]
    ref_bpm: Optional[float]
    error_bpm: Optional[float]
    camera_spectral_verified: bool
    provisional: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "start_s": round(self.start_s, 6),
            "end_s": round(self.end_s, 6),
            "accepted": bool(self.accepted),
            "reason": self.reason,
            "camera_bpm": None if self.camera_bpm is None else round(self.camera_bpm, 6),
            "ref_bpm": None if self.ref_bpm is None else round(self.ref_bpm, 6),
            "error_bpm": None if self.error_bpm is None else round(self.error_bpm, 6),
            "camera_spectral_verified": bool(self.camera_spectral_verified),
            "provisional": True,
        }


@dataclass(frozen=True)
class TraceAlignmentSummary:
    version: str
    ref_source: str
    core_ref_source: str
    policy_id: str
    tau_hat_s: float
    provisional: bool
    evaluated_windows: int
    accepted_pairs: int
    excluded_early_provisional: int
    mae_bpm: Optional[float]
    bias_bpm: Optional[float]
    reject_reason_counts: Dict[str, int]
    decisions: Tuple[AlignedWindowDecision, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "ref_source": self.ref_source,
            "core_ref_source": self.core_ref_source,
            "policy_id": self.policy_id,
            "tau_hat_s": round(self.tau_hat_s, 6),
            "provisional": True,
            "evaluated_windows": self.evaluated_windows,
            "accepted_pairs": self.accepted_pairs,
            "excluded_early_provisional": self.excluded_early_provisional,
            "mae_bpm": None if self.mae_bpm is None else round(self.mae_bpm, 6),
            "bias_bpm": None if self.bias_bpm is None else round(self.bias_bpm, 6),
            "reject_reason_counts": dict(self.reject_reason_counts),
            "pairs": [d.to_dict() for d in self.decisions if d.accepted],
        }


def _is_early_or_masked_window(win: Mapping[str, Any], duration: float) -> bool:
    if bool(win.get("early")) or bool(win.get("masked")) or bool(win.get("provisional")):
        return True
    raw_ws = win.get("window_seconds")
    if _is_finite_number(raw_ws) and float(raw_ws) < 20.0:
        return True
    if duration < 19.5:
        return True
    return False


def _collect_10hz_pre_segments(
    windows: Sequence[Mapping[str, Any]],
    current_idx: int,
    start_s: float,
) -> List[Sequence[float]]:
    """Gather available 10 s (100-sample) pre-window segments at -5/-10/-15/-20 s."""
    found: List[Sequence[float]] = []
    for sh in PRE_WINDOW_20S_OFFSETS_S:
        target_start = start_s - sh
        best_seg: Optional[Sequence[float]] = None
        best_err = 0.51
        for j in range(current_idx - 1, -1, -1):
            prev = windows[j]
            p_start = prev.get("start_s")
            if not _is_finite_number(p_start):
                continue
            err = abs(float(p_start) - target_start)
            if err < best_err:
                sig = prev.get("green_ac_10hz")
                if isinstance(sig, (list, tuple)) and len(sig) == TRACE_10HZ_FULL_LEN:
                    best_err = err
                    best_seg = sig[:TRACE_10HZ_HALF_LEN]
            if float(p_start) < target_start - 1.0:
                break
        if best_seg is not None:
            found.append(best_seg)
    return found


def align_windows_v3(
    windows: Sequence[Mapping[str, Any]],
    ref_times: Sequence[float],
    ref_bpms: Sequence[float],
    *,
    ref_source: Optional[str] = None,
    now_s: Optional[float] = None,
    tau_bench_cal: Optional[float] = None,
) -> TraceAlignmentSummary:
    """Run lag-alignment v3 across relative-time Mac comparison windows.

    Every window marked ``early``, ``masked``, ``provisional``, or shorter than
    20 s is strictly excluded (``early_provisional_excluded``). When a window
    carries 200-sample ``green_ac_10hz``, full v3 spectral + 3-segment + local
    peak-to-background + 4-quarter coherence checks are enforced. When
    ``green_ac_10hz`` is absent, a fail-closed neighboring-window BPM steadiness
    check runs alongside the exact v3 Hann-matched reference quadrature and
    reference-side guard, and ``camera_spectral_verified`` is recorded as
    ``False``.
    """
    mac_source, core_source = normalize_mac_ref_source(ref_source)
    is_ecg = core_source == "chest_strap"

    if tau_bench_cal is not None:
        if not (_is_finite_number(tau_bench_cal) and 0.0 <= float(tau_bench_cal) <= 20.0):
            raise ValueError("tau_bench_cal must be a finite number in [0.0, 20.0]")
        policy = V3_CALIBRATED_POLICY
        tau_cal_val = float(tau_bench_cal)
    else:
        policy = V3_DEFAULT_POLICY
        tau_cal_val = 0.0

    tau_hat = resolve_tau_hat(policy, is_ecg=is_ecg, tau_bench_cal=tau_cal_val)
    cleaned = clean_reference_series(ref_times, ref_bpms)

    # Pre-index eligible full 20 s accepted windows for BPM-only steadiness fallback.
    full_accepted: List[Tuple[float, float]] = []
    for win in windows:
        ws = win.get("start_s")
        we = win.get("end_s")
        bpm = win.get("camera_bpm")
        if (
            _is_finite_number(ws)
            and _is_finite_number(we)
            and float(we) > float(ws)
            and not _is_early_or_masked_window(win, float(we) - float(ws))
            and win.get("status") == "accepted"
            and _is_finite_number(bpm)
        ):
            full_accepted.append((float(ws), float(bpm)))
    full_accepted.sort(key=lambda pair: pair[0])
    full_acc_starts = [pair[0] for pair in full_accepted]

    decisions: List[AlignedWindowDecision] = []
    reject_counts: Dict[str, int] = {}
    excluded_early = 0
    accepted_errors: List[float] = []
    first_epoch: Optional[int] = None

    def _reject(
        start_s: float,
        end_s: float,
        reason: str,
        *,
        cam_bpm: Optional[float] = None,
        ref_bpm: Optional[float] = None,
        verified: bool = False,
    ) -> None:
        reject_counts[reason] = reject_counts.get(reason, 0) + 1
        decisions.append(
            AlignedWindowDecision(
                start_s=start_s,
                end_s=end_s,
                accepted=False,
                reason=reason,
                camera_bpm=cam_bpm,
                ref_bpm=ref_bpm,
                error_bpm=None,
                camera_spectral_verified=verified,
                provisional=True,
            )
        )

    for idx, win in enumerate(windows):
        raw_start = win.get("start_s")
        raw_end = win.get("end_s")
        if not (_is_finite_number(raw_start) and _is_finite_number(raw_end)):
            _reject(0.0, 0.0, "invalid_window")
            continue
        start_s = float(raw_start)
        end_s = float(raw_end)
        duration = end_s - start_s
        if duration <= 0.0:
            _reject(start_s, end_s, "invalid_window")
            continue

        # 1. Strict exclusion of Early (10-19 s) & disturbance-masked provisional readings.
        if _is_early_or_masked_window(win, duration):
            excluded_early += 1
            _reject(start_s, end_s, "early_provisional_excluded")
            continue

        # 1b. A new face-lock epoch may be another person; keep the reference bound to the first epoch.
        raw_epoch = win.get("identity_epoch")
        if raw_epoch is not None and not isinstance(raw_epoch, bool):
            try:
                epoch = int(raw_epoch)
            except (TypeError, ValueError):
                epoch = None
            if epoch is not None:
                if first_epoch is None:
                    first_epoch = epoch
                elif epoch != first_epoch:
                    _reject(start_s, end_s, "new_identity_epoch")
                    continue

        # 2. Camera acceptance & finite BPM validation.
        raw_bpm = win.get("camera_bpm")
        if win.get("status") != "accepted" or raw_bpm is None:
            _reject(start_s, end_s, "camera_abstained")
            continue
        if not _is_finite_number(raw_bpm):
            _reject(start_s, end_s, "non_finite_camera_bpm")
            continue
        cam_bpm = float(raw_bpm)
        if not (ACCEPT_MIN_BPM <= cam_bpm <= ACCEPT_MAX_BPM):
            _reject(start_s, end_s, "camera_outside_band", cam_bpm=cam_bpm)
            continue

        # 3. Camera gate: full v3 waveform checks when green_ac_10hz is present, else BPM fallback.
        sig = win.get("green_ac_10hz")
        has_signal = isinstance(sig, (list, tuple)) and len(sig) == TRACE_10HZ_FULL_LEN
        if has_signal:
            pre_segs = _collect_10hz_pre_segments(windows, idx, start_s)
            cam_est = estimate_camera_window_10hz(
                sig,
                start_s,
                pre_segments_10hz=pre_segs,
                half_mass_density_min=HALF_MASS_DENSITY_ENBW,
            )
            decision = evaluate_policy(
                policy,
                anchor_time=end_s,
                anchor_bpm=math.nan,
                cam_causal=cam_est,
                cam_mid=cam_est,
                ref_times=ref_times,
                ref_bpms=ref_bpms,
                is_ecg=is_ecg,
                tau_bench_cal=tau_cal_val,
                align_ref_guard_to_hann_window=True,
                ref_source=core_source,
                now_s=now_s,
            )
            if not decision.accepted or decision.ref_bpm is None or cam_est.bpm_full is None:
                _reject(
                    start_s,
                    end_s,
                    decision.reason,
                    cam_bpm=cam_bpm,
                    ref_bpm=decision.ref_bpm,
                    verified=True,
                )
                continue
            if abs(cam_bpm - cam_est.bpm_full) > SEG_TO_FULL_MAX_BPM:
                _reject(
                    start_s,
                    end_s,
                    "camera_signal_bpm_mismatch",
                    cam_bpm=cam_bpm,
                    ref_bpm=decision.ref_bpm,
                    verified=True,
                )
                continue
            err_bpm = cam_bpm - decision.ref_bpm
            accepted_errors.append(err_bpm)
            decisions.append(
                AlignedWindowDecision(
                    start_s=start_s,
                    end_s=end_s,
                    accepted=True,
                    reason="accepted",
                    camera_bpm=cam_bpm,
                    ref_bpm=decision.ref_bpm,
                    error_bpm=err_bpm,
                    camera_spectral_verified=True,
                    provisional=True,
                )
            )
            continue

        # BPM-only fallback (no green_ac_10hz recorded): enforce neighbor BPM steadiness + full v3 ref gates.
        lo_i = bisect_left(full_acc_starts, start_s - 10.0)
        hi_i = bisect_right(full_acc_starts, start_s + 10.0)
        local_bpms = [full_accepted[k][1] for k in range(lo_i, hi_i)]
        local_spread = (max(local_bpms) - min(local_bpms)) if local_bpms else 0.0
        spread_limit = UNKNOWN_SOURCE_MAX_SEG_SPREAD if core_source == "unknown" else SEG_SPREAD_MAX_BPM
        if local_spread > spread_limit:
            reason = (
                "unknown_source_ramp_abstain"
                if core_source == "unknown"
                else "camera_tight_2p5_reject"
            )
            _reject(start_s, end_s, reason, cam_bpm=cam_bpm, verified=False)
            continue
        if core_source == "unknown":
            pre_lo = bisect_left(full_acc_starts, start_s - 20.0)
            pre_hi = bisect_left(full_acc_starts, start_s)
            if any(
                abs(full_accepted[k][1] - cam_bpm) > PRE_WINDOW_20S_MAX_DELTA_BPM
                for k in range(pre_lo, pre_hi)
            ):
                _reject(
                    start_s,
                    end_s,
                    "unknown_source_pre_transient_abstain",
                    cam_bpm=cam_bpm,
                    verified=False,
                )
                continue

        matched = hann_matched_reference(
            ref_times,
            ref_bpms,
            start_s,
            end_s,
            tau_hat,
            now_s=now_s,
            _cleaned=cleaned,
        )
        if not matched.ok or matched.bpm is None:
            _reject(start_s, end_s, "hann_coverage_reject", cam_bpm=cam_bpm, verified=False)
            continue

        group_bin_s: Optional[float] = STRAP_BIN_S if is_ecg else None
        if core_source == "unknown" and not cleaned.invalid_global:
            med_dt = _median_dt_in_window(cleaned.times, start_s + tau_hat, end_s + tau_hat)
            if med_dt is not None and med_dt < 2.0:
                group_bin_s = STRAP_BIN_S

        max_slope = UNKNOWN_SOURCE_MAX_SLOPE if core_source == "unknown" else REF_GUARD_MAX_SLOPE
        max_range = UNKNOWN_SOURCE_MAX_RANGE if core_source == "unknown" else REF_GUARD_MAX_RANGE
        max_step = UNKNOWN_SOURCE_MAX_STEP if core_source == "unknown" else REF_GUARD_MAX_STEP
        max_res: Optional[float] = (
            None
            if is_ecg
            else (
                UNKNOWN_SOURCE_MAX_RESIDUAL_RANGE
                if core_source == "unknown"
                else REF_GUARD_MAX_RESIDUAL_RANGE
            )
        )
        guard = evaluate_ref_guard(
            ref_times,
            ref_bpms,
            start_s + tau_hat,
            end_s + tau_hat,
            pre_s=0.0,
            post_s=0.0,
            max_slope=max_slope,
            max_range=max_range,
            max_step=max_step,
            group_bin_s=group_bin_s,
            max_residual_range=max_res,
            _cleaned=cleaned,
        )
        if not guard.ok:
            _reject(
                start_s,
                end_s,
                "ref_slope_burst_reject",
                cam_bpm=cam_bpm,
                ref_bpm=matched.bpm,
                verified=False,
            )
            continue

        err_bpm = cam_bpm - matched.bpm
        accepted_errors.append(err_bpm)
        decisions.append(
            AlignedWindowDecision(
                start_s=start_s,
                end_s=end_s,
                accepted=True,
                reason="accepted",
                camera_bpm=cam_bpm,
                ref_bpm=matched.bpm,
                error_bpm=err_bpm,
                camera_spectral_verified=False,
                provisional=True,
            )
        )

    n_acc = len(accepted_errors)
    mae = (math.fsum(abs(e) for e in accepted_errors) / n_acc) if n_acc else None
    bias = (math.fsum(accepted_errors) / n_acc) if n_acc else None

    return TraceAlignmentSummary(
        version="v3",
        ref_source=mac_source,
        core_ref_source=core_source,
        policy_id=policy.policy_id,
        tau_hat_s=tau_hat,
        provisional=True,
        evaluated_windows=len(windows),
        accepted_pairs=n_acc,
        excluded_early_provisional=excluded_early,
        mae_bpm=mae,
        bias_bpm=bias,
        reject_reason_counts=reject_counts,
        decisions=tuple(decisions),
    )
