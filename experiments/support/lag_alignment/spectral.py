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

_BITREV_CACHE: Dict[int, List[int]] = {}
_TWIDDLE_CACHE: Dict[int, List[List[complex]]] = {}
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


def radix2_fft(samples: Sequence[float], nfft: int) -> List[complex]:
    """Iterative Cooley-Tukey radix-2 FFT of a real sequence zero-padded to nfft."""
    bitrev, twiddles = _fft_tables(nfft)
    n_in = len(samples)
    if n_in > nfft:
        raise ValueError(f"Input length {n_in} exceeds nfft {nfft}")

    buf: List[complex] = [0j] * nfft
    for i in range(n_in):
        buf[bitrev[i]] = complex(samples[i], 0.0)

    size = 2
    for stage in twiddles:
        half = size >> 1
        for start in range(0, nfft, size):
            for k in range(half):
                u = buf[start + k]
                v = buf[start + k + half] * stage[k]
                buf[start + k] = u + v
                buf[start + k + half] = u - v
        size <<= 1
    return buf


@dataclass(frozen=True)
class PeakEstimate:
    bpm: Optional[float]
    raw_peak_bpm: Optional[float]
    best_power: float
    rival_ratio: float
    mass_density: float
    valid: bool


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

    mean_val = sum(wave) / float(n)
    win = _hann_window(n)
    tapered = [(wave[i] - mean_val) * win[i] for i in range(n)]

    spec = radix2_fft(tapered, nfft)
    df_bpm = (fs_hz / float(nfft)) * 60.0

    k_min = max(1, int(math.floor(SEARCH_MIN_BPM / df_bpm)))
    k_max = min((nfft // 2) - 1, int(math.ceil(SEARCH_MAX_BPM / df_bpm)))
    if k_max <= k_min:
        return PeakEstimate(None, None, 0.0, 0.0, 0.0, False)

    powers = [0.0] * (k_max - k_min + 1)
    best_idx = 0
    best_val = -1.0
    total_power = 0.0
    for idx, k in enumerate(range(k_min, k_max + 1)):
        c = spec[k]
        p = c.real * c.real + c.imag * c.imag
        powers[idx] = p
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


def estimate_camera_window(
    signal: Sequence[float],
    window_start: float,
    fs_hz: float = FS_HZ,
    half_mass_density_min: float = MASS_DENSITY_MIN,
) -> CameraWindowEstimate:
    """Evaluate MirrXor's 20 s full + two 10 s half-window Hann spectra."""
    idx0 = int(round(window_start * fs_hz))
    idx1 = idx0 + FULL_LEN
    if idx0 < 0 or idx1 > len(signal):
        raise ValueError(f"Window [{window_start}, {window_start + WINDOW_S}] out of bounds")

    seg = signal[idx0:idx1]
    full_est = hann_peak_bpm(seg, fs_hz=fs_hz, nfft=FULL_NFFT, mass_density_min=MASS_DENSITY_MIN)
    h1_est = hann_peak_bpm(seg[:HALF_LEN], fs_hz=fs_hz, nfft=HALF_NFFT, mass_density_min=half_mass_density_min)
    h2_est = hann_peak_bpm(seg[HALF_LEN:], fs_hz=fs_hz, nfft=HALF_NFFT, mass_density_min=half_mass_density_min)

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

    half_delta: Optional[float] = None
    r_cam: Optional[float] = None
    legacy_ok = False
    tight_ok = False
    if spectral_ok and half_spectral_ok and full_est.bpm is not None and h1_est.bpm is not None and h2_est.bpm is not None:
        half_delta = h2_est.bpm - h1_est.bpm
        r_cam = half_delta / (0.5 * WINDOW_S)
        legacy_ok = (
            abs(h1_est.bpm - full_est.bpm) <= 5.0
            and abs(h2_est.bpm - full_est.bpm) <= 5.0
        )
        tight_ok = abs(half_delta) <= 2.5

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
    )
