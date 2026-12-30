"""Competing pure-signal pulse-vs-shared-noise discriminators (pure stdlib).

Implements the preregistered discriminator configurations including
D8_multi_axis_guard (closing the D7 blind-wall-patch hole with unconditional
core plausibility limits, lag-aligned background subtraction, confidence-gated
wall residual/octave veto, turning-hue ellipticality veto, slow-heart sub-55
fundamental guard, breathing RSA twin-sideband exemption, thin-evidence
steadier-rhythm guard, and strict boolean/type validation).

Backward-compatibility contract for unmodified `test_d6_audit.py` and `test_d7_audit.py`:
  - `extract_evidence(rgb, *, fs=30.0, bg_rgb=None, allow_dechirp=True, allow_bg_retime=True)`
    preserves positional and keyword compatibility and retains all legacy Evidence
    field names (including all 10 `LIMITS` keys and all `d7_*` fields).
  - `evaluate_all(ev)` exposes `D8_multi_axis_guard` and wires both
    `D7_multi_axis_guard` and `D6_multi_axis_guard` directly to
    `D8_multi_axis_guard` so `D6_AUDIT_GATE=1` and `D7_AUDIT_GATE=1` gate D8
    directly, while preserving `D6_legacy_multi_axis_guard` and
    `D7_legacy_multi_axis_guard` verbatim for side-by-side comparison.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from operator import mul, sub
from typing import Dict, List, Optional, Sequence, Tuple

from .dsp import (
    E1_CHROM,
    E2_CHROM,
    FS,
    N_CHANNELS,
    N_FRAMES,
    N_ROIS,
    U_BVP,
    U_BVP_PERP,
    U_ILLUM,
    bin_to_bpm,
    bpm_to_bin,
    chirp_dft_basis,
    chrom_trace,
    dechirp_spectrum_1d,
    dft_at_freq,
    dft_basis,
    dft_with_basis,
    fft_complex,
    get_hann,
    local_annulus_snr,
    median,
    moving_mean_reflect,
    multi_cycle_autocorr,
    narrowband_dechirped_autocorr,
    parabolic_peak_bpm,
    percentile,
    pos_trace,
    quarter_median_diff_crest,
    resample_to_canonical,
    rfft_pair,
    rfft_single,
    self_bicoherence,
    spectral_snr,
    std_pop,
    time_shift_linear,
    windowed_centered,
)

DISCRIMINATOR_NAMES: Tuple[str, ...] = (
    "D0_v04_proxy",
    "D1_chrom_orthog",
    "D2_bvp_vector_angle",
    "D3_temporal_coherence",
    "D4_harmonic_structure",
    "D5_cross_roi_coherence",
    "D6_legacy_multi_axis_guard",
    "D6_multi_axis_guard",
    "D7_legacy_multi_axis_guard",
    "D7_multi_axis_guard",
    "D8_multi_axis_guard",
    "D7_multi_axis_plus_harmonic",
)

_INV_SQRT2 = math.sqrt(0.5)
_INV_SQRT6 = 1.0 / math.sqrt(6.0)
_INV_SQRT3 = 1.0 / math.sqrt(3.0)
_TWO_PI = 2.0 * math.pi


@dataclass(frozen=True)
class Evidence:
    bpm: float
    amp: float
    snr_full: float
    # Axis 1: BVP chrominance geometry
    rho_chrom: float
    cos_bvp3: float
    cos_illum3: float
    delta_cos: float
    cos_bvp2: float
    # Axis 2: Sustained temporal coherence
    sub_agree: int
    sub_snr_2nd: float
    a_long: float
    local_snr: float
    # Axis 3: Harmonic structure
    h2_snr: float
    bicoherence: float
    # Axis 4: Narrowband cross-ROI coherence
    c_roi: float
    roi_med_snr: float
    # v0.4 baseline diagnostics
    v04_bpm: float
    v04_chroma_floor: float
    v04_lag: float
    v04_common: float
    v04_phase: float
    v04_support: float
    v04_pooled_mass: float
    v04_consensus: float
    v04_peak_local: float
    v04_strongest_bpm: float
    v04_strongest_height: float
    v04_peak_score: float
    v04_margin: float
    # D7 multi-axis & background-patch metrics
    d7_bpm: float = 0.0
    d7_slope_bpm_s: float = 0.0
    d7_chrom_amp: float = 0.0
    d7_snr: float = 0.0
    d7_lsnr: float = 0.0
    d7_sub_agree: int = 0
    d7_sub_snr_2nd: float = 0.0
    d7_plv8: float = 0.0
    d7_ecoh8: float = 0.0
    d7_a_nb: float = 0.0
    d7_h34: float = 0.0
    d7_max_q_crest: float = 0.0
    d7_rho_chrom: float = 0.0
    d7_illum_snr: float = 0.0
    d7_a_norm: float = 0.0
    d7_zp_norm: float = 0.0
    d7_angle_deg: float = 0.0
    d7_c_pair: float = 0.0
    d7_min_pair_snr: float = 0.0
    d7_third_roi_snr: float = 0.0
    d7_third_amp_ratio: float = 0.0
    d7_third_cos: float = 1.0
    d7_min_chrom_cos: float = 0.0
    d7_min_rgb_cos: float = 0.0
    d7_bg_present: bool = False
    d7_bg_snr: float = 0.0
    d7_bg_coh_raw: float = 0.0
    d7_bg_coh_post: float = 0.0
    d7_bg_eta: float = 1.0
    d7_rival_snr: float = 0.0
    # Legacy POS peak rate (isolated for D1..D6_legacy comparison)
    legacy_bpm: float = 0.0
    # D8 multi-axis & lag-aligned wall-patch metrics
    d8_roundness: float = 0.0
    d8_sub55_ratio: float = 0.0
    d8_rival_twin_ratio: float = 0.0
    d8_bg_peak_snr: float = 0.0
    d8_bg_peak_bpm: float = 0.0
    d8_bg_lag_s: float = 0.0


@dataclass(frozen=True)
class Decision:
    accepted: bool
    bpm: Optional[float]
    score: float
    reason: str


def _power_spec(spec: Sequence[complex]) -> List[float]:
    return [v.real * v.real + v.imag * v.imag for v in spec]


def _norm_band_power(power: Sequence[float], k_lo: int, k_hi: int) -> List[float]:
    total = sum(power[k_lo : k_hi + 1])
    inv = 1.0 / max(total, 1e-18)
    return [p * inv for p in power]


def _is_valid_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _validate_and_prepare(
    rgb: Sequence[Sequence[Sequence[float]]],
    fs: float,
    bg_rgb: Optional[Sequence[Sequence[float]]],
) -> Tuple[List[List[List[float]]], Optional[List[List[float]]]]:
    """Strictly validate shape, frame rate, and finiteness; resample to canonical 600 @ 30 Hz."""
    if not _is_valid_number(fs):
        raise ValueError(f"Frame rate fs must be finite, got {fs!r}")
    fs_f = float(fs)
    if fs_f < 15.0 or fs_f > 120.0:
        raise ValueError(f"Frame rate fs={fs_f} outside supported [15, 120] Hz range")
    expected_n = int(round(20.0 * fs_f))
    if expected_n <= 0:
        raise ValueError(f"Invalid expected frame count {expected_n}")

    if len(rgb) != N_ROIS:
        raise ValueError(f"Expected {N_ROIS} ROIs, got {len(rgb)}")
    canon_rgb: List[List[List[float]]] = []
    need_resample = abs(fs_f - FS) > 1e-6 or expected_n != N_FRAMES
    for r in range(N_ROIS):
        roi = rgb[r]
        if len(roi) != N_CHANNELS:
            raise ValueError(f"ROI {r}: expected {N_CHANNELS} channels, got {len(roi)}")
        c_roi: List[List[float]] = []
        for c in range(N_CHANNELS):
            ch = roi[c]
            if len(ch) != expected_n:
                raise ValueError(
                    f"ROI {r} ch {c}: expected {expected_n} frames for fs={fs_f} Hz (20 s), got {len(ch)}"
                )
            vals: List[float] = []
            for v in ch:
                if not _is_valid_number(v):
                    raise ValueError(f"ROI {r} ch {c}: invalid or non-finite sample {v!r}")
                vals.append(float(v))
            c_roi.append(resample_to_canonical(vals, fs_f, N_FRAMES) if need_resample else vals)
        canon_rgb.append(c_roi)

    if bg_rgb is None:
        return canon_rgb, None

    # Accept single patch (3, expected_n) or multi-patch (K, 3, expected_n)
    if len(bg_rgb) == 0:
        raise ValueError("bg_rgb must not be empty")
    first = bg_rgb[0]
    if (
        len(bg_rgb) == N_CHANNELS
        and hasattr(first, "__len__")
        and not isinstance(first, (str, bytes))
        and len(first) == expected_n
        and (len(first) == 0 or not hasattr(first[0], "__len__") or isinstance(first[0], (str, bytes)))
    ):
        patches = [bg_rgb]  # type: ignore[list-item]
    else:
        patches = list(bg_rgb)  # type: ignore[arg-type]

    n_patches = len(patches)
    acc_bg = [[0.0] * expected_n for _ in range(N_CHANNELS)]
    for p_idx, patch in enumerate(patches):
        if len(patch) != N_CHANNELS:
            raise ValueError(f"bg_rgb patch {p_idx}: expected {N_CHANNELS} channels, got {len(patch)}")
        for c in range(N_CHANNELS):
            ch = patch[c]
            if len(ch) != expected_n:
                raise ValueError(
                    f"bg_rgb patch {p_idx} ch {c}: expected {expected_n} frames for fs={fs_f} Hz, got {len(ch)}"
                )
            dst = acc_bg[c]
            for i, v in enumerate(ch):
                if not _is_valid_number(v):
                    raise ValueError(f"bg_rgb patch {p_idx} ch {c}: invalid or non-finite sample {v!r}")
                dst[i] += float(v)
    inv_p = 1.0 / n_patches
    canon_bg: List[List[float]] = []
    for c in range(N_CHANNELS):
        avg_ch = [v * inv_p for v in acc_bg[c]]
        canon_bg.append(resample_to_canonical(avg_ch, fs_f, N_FRAMES) if need_resample else avg_ch)
    return canon_rgb, canon_bg


def _chrom_2d_from_norms(norms: Sequence[Sequence[float]]) -> Tuple[List[float], List[float], List[float]]:
    """Project normalized relative RGB traces onto orthonormal (E1, E2, U_ILLUM)."""
    r, g, b = norms[0], norms[1], norms[2]
    e1 = [(gv - bv) * _INV_SQRT2 for gv, bv in zip(g, b)]
    e2 = [(-2.0 * rv + gv + bv) * _INV_SQRT6 for rv, gv, bv in zip(r, g, b)]
    luma = [(rv + gv + bv) * _INV_SQRT3 for rv, gv, bv in zip(r, g, b)]
    return e1, e2, luma


def _vec_cos_real(u: Sequence[complex], v: Sequence[complex]) -> float:
    ip = sum(a * b.conjugate() for a, b in zip(u, v))
    nu = math.sqrt(sum(a.real * a.real + a.imag * a.imag for a in u))
    nv = math.sqrt(sum(b.real * b.real + b.imag * b.imag for b in v))
    return ip.real / max(nu * nv, 1e-30)


def _vec_coh_abs(u: Sequence[complex], v: Sequence[complex]) -> float:
    ip = sum(a * b.conjugate() for a, b in zip(u, v))
    nu = math.sqrt(sum(a.real * a.real + a.imag * a.imag for a in u))
    nv = math.sqrt(sum(b.real * b.real + b.imag * b.imag for b in v))
    return abs(ip) / max(nu * nv, 1e-30)


def extract_evidence(
    rgb: Sequence[Sequence[Sequence[float]]],
    *,
    fs: float = FS,
    bg_rgb: Optional[Sequence[Sequence[float]]] = None,
    allow_dechirp: bool = True,
    allow_bg_retime: bool = True,
) -> Evidence:
    """Extract shared label-free evidence metrics from a (3, 3, 20*fs) RGB cube.

    Optional keyword arguments:
      - `fs`: sampling rate in Hz (default 30.0, requiring 600 frames).
      - `bg_rgb`: optional non-skin background patch `(3, N)` or `(K, 3, N)`
        used for lag-aligned narrowband ambient subtraction and coherence/residual veto.
      - `allow_dechirp`: enable rate-following chirp demodulation (True by default;
        can be disabled for ablation studies).
      - `allow_bg_retime`: enable phase-derived wall lag alignment prior to
        subtraction (True by default; can be disabled for ablation studies).
    """
    canon_rgb, canon_bg = _validate_and_prepare(rgb, fs, bg_rgb)

    inv_rois = 1.0 / N_ROIS
    mean_rgb = [
        [(a + b + c_v) * inv_rois for a, b, c_v in zip(canon_rgb[0][c], canon_rgb[1][c], canon_rgb[2][c])]
        for c in range(N_CHANNELS)
    ]

    pos_pooled = pos_trace(mean_rgb[0], mean_rgb[1], mean_rgb[2], hop=4)
    amp = std_pop(pos_pooled)

    # Normalized relative AC reflectance per ROI (1.5 s reflection-padded moving mean)
    raw_norm_rois: List[List[List[float]]] = []
    for r in range(N_ROIS):
        nr: List[List[float]] = []
        for c in range(N_CHANNELS):
            src = canon_rgb[r][c]
            base = moving_mean_reflect(src, 45)
            nr.append([src[t] / (base[t] if base[t] > 1.0 else 1.0) - 1.0 for t in range(N_FRAMES)])
        raw_norm_rois.append(nr)

    raw_norm_mean: List[List[float]] = []
    for c in range(N_CHANNELS):
        src = mean_rgb[c]
        base = moving_mean_reflect(src, 45)
        raw_norm_mean.append([src[t] / (base[t] if base[t] > 1.0 else 1.0) - 1.0 for t in range(N_FRAMES)])

    # Optional non-skin background-patch lag alignment + spectral-gated narrowband subtraction
    bg_present = canon_bg is not None
    bg_norm: Optional[List[List[float]]] = None
    d8_bg_lag_s = 0.0
    d8_bg_peak_snr = 0.0
    d8_bg_peak_bpm = 0.0
    if canon_bg is not None:
        bg_norm_raw: List[List[float]] = []
        for c in range(N_CHANNELS):
            src = canon_bg[c]
            base = moving_mean_reflect(src, 45)
            bg_norm_raw.append([src[t] / (base[t] if base[t] > 1.0 else 1.0) - 1.0 for t in range(N_FRAMES)])

        # Zero-slope Hann-windowed power spectra for lag alignment (R3) and residual veto (R2)
        sp_h0, sp_h1 = rfft_pair(windowed_centered(bg_norm_raw[0]), windowed_centered(bg_norm_raw[1]), 1024, 215)
        sp_h2 = rfft_single(windowed_centered(bg_norm_raw[2]), 1024, 215)
        pw_bg_hann = [_power_spec(sp_h0), _power_spec(sp_h1), _power_spec(sp_h2)]

        # R3: Confidence-gated phase-derived wall lag alignment before subtraction
        bg_norm = bg_norm_raw
        if allow_bg_retime:
            k_w_lo = int(math.ceil(bpm_to_bin(55.0, 1024)))
            k_w_hi = int(math.floor(bpm_to_bin(165.0, 1024)))
            fl0 = max(median(pw_bg_hann[0][24:120]), 1e-18)
            fl1 = max(median(pw_bg_hann[1][24:120]), 1e-18)
            fl2 = max(median(pw_bg_hann[2][24:120]), 1e-18)
            best_joint_snr = 0.0
            best_joint_k = k_w_lo
            for k in range(k_w_lo, k_w_hi + 1):
                js = pw_bg_hann[0][k] / fl0 + pw_bg_hann[1][k] / fl1 + pw_bg_hann[2][k] / fl2
                if js > best_joint_snr:
                    best_joint_snr = js
                    best_joint_k = k
            if best_joint_snr >= 42.0:
                wall_bpm = bin_to_bpm(best_joint_k, 1024)
                basis_w = dft_basis(N_FRAMES, wall_bpm / 60.0)
                turn = 0j
                for c in range(N_CHANNELS):
                    turn += dft_with_basis(raw_norm_mean[c], basis_w) * dft_with_basis(bg_norm_raw[c], basis_w).conjugate()
                if abs(turn) > 1e-30:
                    d8_bg_lag_s = math.atan2(turn.imag, turn.real) / (_TWO_PI * wall_bpm / 60.0)
                    shifted_bg = [time_shift_linear(canon_bg[c], d8_bg_lag_s, FS) for c in range(N_CHANNELS)]
                    bg_norm = []
                    for c in range(N_CHANNELS):
                        src = shifted_bg[c]
                        base = moving_mean_reflect(src, 45)
                        bg_norm.append([src[t] / (base[t] if base[t] > 1.0 else 1.0) - 1.0 for t in range(N_FRAMES)])
                    sp_h0, sp_h1 = rfft_pair(windowed_centered(bg_norm[0]), windowed_centered(bg_norm[1]), 1024, 215)
                    sp_h2 = rfft_single(windowed_centered(bg_norm[2]), 1024, 215)
                    pw_bg_hann = [_power_spec(sp_h0), _power_spec(sp_h1), _power_spec(sp_h2)]

        # R2: Wall peak SNR and BPM on (lag-aligned) wall traces over [42, 180] BPM
        k_l_lo = int(math.ceil(bpm_to_bin(42.0, 1024)))
        k_l_hi = int(math.floor(bpm_to_bin(180.0, 1024)))
        for c in range(N_CHANNELS):
            pw_c = pw_bg_hann[c]
            fl_c = max(median(pw_c[24:104]), 1e-18)
            pk_k = k_l_lo
            pk_v = pw_c[k_l_lo]
            for k in range(k_l_lo + 1, k_l_hi + 1):
                if pw_c[k] > pk_v:
                    pk_v = pw_c[k]
                    pk_k = k
            snr_c = pk_v / fl_c
            if snr_c > d8_bg_peak_snr:
                d8_bg_peak_snr = snr_c
                d8_bg_peak_bpm = bin_to_bpm(pk_k, 1024)

        # Extract high-SNR narrowband periodic ambient waveform(s) from bg_norm.
        # Combine power across R, G, B so a lamp weak in one dark wall channel (e.g., B=0.22
        # on a dark wall) is still recovered cleanly from the strongest wall channel and
        # projected out of ALL three face channels (with signed beta for complementary screens).
        k_bg_lo = max(1, int(math.floor(bpm_to_bin(42.0, 1024))))
        k_bg_hi_floor = min(511, int(math.ceil(bpm_to_bin(210.0, 1024))))
        k_bg_hi_keep = min(511, int(math.ceil(bpm_to_bin(360.0, 1024))))
        inv_n_bg = 1.0 / N_FRAMES
        sp_bg_chs: List[List[complex]] = []
        pw_bg_chs: List[List[float]] = []
        floor_bg_chs: List[float] = []
        for c in range(N_CHANNELS):
            b = bg_norm[c]
            mb = sum(b) * inv_n_bg
            sp_b = rfft_single([v - mb for v in b], 1024, 512)
            pw_b = _power_spec(sp_b)
            sp_bg_chs.append(sp_b)
            pw_bg_chs.append(pw_b)
            floor_bg_chs.append(max(median(pw_b[k_bg_lo : k_bg_hi_floor + 1]), 1e-30))

        # Joint SNR-normalized bin detection across R, G, B
        keep = [False] * 513
        any_keep = False
        best_bg_ch = 0
        best_bg_peak_snr = 0.0
        for k in range(k_bg_lo, k_bg_hi_keep + 1):
            max_r = 0.0
            for c in range(N_CHANNELS):
                rc = pw_bg_chs[c][k] / floor_bg_chs[c]
                if rc > max_r:
                    max_r = rc
                if k <= k_bg_hi_floor and rc > best_bg_peak_snr:
                    best_bg_peak_snr = rc
                    best_bg_ch = c
            if max_r >= 10.0:
                keep[k] = True
                any_keep = True
                if max_r >= 12.0:
                    if k - 1 >= k_bg_lo:
                        keep[k - 1] = True
                    if k + 1 <= k_bg_hi_keep:
                        keep[k + 1] = True

        # Reconstruct narrowband reference waveform from the highest-SNR wall channel
        # plus per-channel narrowband references (handles multi-source / phase-shifted lamps)
        bg_refs: List[List[float]] = []
        if any_keep:
            sc_b = 2.0 / 1024.0
            # Primary reference: highest-SNR channel at kept bins
            buf_master = [0j] * 1024
            sp_m = sp_bg_chs[best_bg_ch]
            for k in range(k_bg_lo, k_bg_hi_keep + 1):
                if keep[k]:
                    buf_master[k] = sp_m[k].conjugate()
            inv_m = fft_complex(buf_master, 1024)
            master_wave = [inv_m[i].real * sc_b for i in range(N_FRAMES)]
            if sum(map(mul, master_wave, master_wave)) * inv_n_bg > 1e-11:
                bg_refs.append(master_wave)
            # Also per-channel narrowband waveform when that channel itself has strong narrowband SNR
            for c in range(N_CHANNELS):
                if c == best_bg_ch:
                    continue
                if max(pw_bg_chs[c][k] / floor_bg_chs[c] for k in range(k_bg_lo, k_bg_hi_floor + 1)) >= 14.0:
                    buf_c = [0j] * 1024
                    sp_c = sp_bg_chs[c]
                    for k in range(k_bg_lo, k_bg_hi_keep + 1):
                        if keep[k]:
                            buf_c[k] = sp_c[k].conjugate()
                    inv_c = fft_complex(buf_c, 1024)
                    w_c = [inv_c[i].real * sc_b for i in range(N_FRAMES)]
                    if sum(map(mul, w_c, w_c)) * inv_n_bg > 1e-11:
                        bg_refs.append(w_c)

        # Gram-Schmidt orthogonalize bg_refs so sequential projection is exact
        ortho_refs: List[Tuple[List[float], float]] = []
        for ref in bg_refs:
            cur = list(ref)
            for prev, prev_e in ortho_refs:
                proj = sum(map(mul, cur, prev)) / prev_e
                cur = [cv - proj * pv for cv, pv in zip(cur, prev)]
            e_cur = sum(map(mul, cur, cur))
            if e_cur * inv_n_bg > 1e-11:
                ortho_refs.append((cur, e_cur))

        clean_norm_rois: List[List[List[float]]] = []
        for r in range(N_ROIS):
            cr_roi: List[List[float]] = []
            for c in range(N_CHANNELS):
                x = list(raw_norm_rois[r][c])
                for ref, ref_e in ortho_refs:
                    beta = sum(map(mul, x, ref)) / ref_e
                    if beta < -6.0:
                        beta = -6.0
                    elif beta > 6.0:
                        beta = 6.0
                    x = [xv - beta * rv for xv, rv in zip(x, ref)]
                cr_roi.append(x)
            clean_norm_rois.append(cr_roi)
        clean_norm_mean = [
            [(clean_norm_rois[0][c][t] + clean_norm_rois[1][c][t] + clean_norm_rois[2][c][t]) * inv_rois for t in range(N_FRAMES)]
            for c in range(N_CHANNELS)
        ]
    else:
        clean_norm_rois = raw_norm_rois
        clean_norm_mean = raw_norm_mean

    e1_m, e2_m, luma_m = _chrom_2d_from_norms(clean_norm_mean)
    chrom_amp = math.hypot(std_pop(e1_m), std_pop(e2_m))

    if amp < 1e-4 and chrom_amp < 1e-5:
        return Evidence(
            bpm=0.0,
            amp=amp,
            snr_full=0.0,
            rho_chrom=0.0,
            cos_bvp3=0.0,
            cos_illum3=0.0,
            delta_cos=0.0,
            cos_bvp2=0.0,
            sub_agree=0,
            sub_snr_2nd=0.0,
            a_long=0.0,
            local_snr=0.0,
            h2_snr=0.0,
            bicoherence=0.0,
            c_roi=0.0,
            roi_med_snr=0.0,
            v04_bpm=0.0,
            v04_chroma_floor=0.0,
            v04_lag=0.0,
            v04_common=0.0,
            v04_phase=0.0,
            v04_support=0.0,
            v04_pooled_mass=0.0,
            v04_consensus=0.0,
            v04_peak_local=0.0,
            v04_strongest_bpm=0.0,
            v04_strongest_height=0.0,
            v04_peak_score=0.0,
            v04_margin=0.0,
            d7_bg_present=bg_present,
            d8_bg_peak_snr=d8_bg_peak_snr,
            d8_bg_peak_bpm=d8_bg_peak_bpm,
            d8_bg_lag_s=d8_bg_lag_s,
        )

    # === D7 2D Illumination-Orthogonal Chrominance & Rate-Following Front-End ===
    max_bin_pooled = 215  # ~378 BPM
    max_bin_cardiac = 105  # ~185 BPM
    max_bin_512 = 54  # ~190 BPM
    k_42 = int(math.floor(bpm_to_bin(42.0, 1024)))
    k_55 = int(math.ceil(bpm_to_bin(55.0, 1024)))
    k_165 = int(math.floor(bpm_to_bin(165.0, 1024)))
    k_180 = int(math.ceil(bpm_to_bin(180.0, 1024)))
    k512_42 = int(math.floor(bpm_to_bin(42.0, 512)))
    k512_50 = int(math.floor(bpm_to_bin(50.0, 512)))
    k512_170 = int(math.ceil(bpm_to_bin(170.0, 512)))
    k512_180 = int(math.ceil(bpm_to_bin(180.0, 512)))

    sub_starts = (0, 75, 150, 225, 300)
    sub_centers = (5.0, 7.5, 10.0, 12.5, 15.0)
    d7_sub_bpms: List[float] = []
    d7_sub_se1: List[List[complex]] = []
    d7_sub_se2: List[List[complex]] = []
    for s in sub_starts:
        se1, se2 = rfft_pair(windowed_centered(e1_m[s : s + 300]), windowed_centered(e2_m[s : s + 300]), 512, max_bin_512)
        d7_sub_se1.append(se1)
        d7_sub_se2.append(se2)
        pw = [a.real * a.real + a.imag * a.imag + b.real * b.real + b.imag * b.imag for a, b in zip(se1, se2)]
        sb, _, _ = parabolic_peak_bpm(pw, k512_50, k512_170, 512)
        d7_sub_bpms.append(sb)

    r_est = 0.0
    r_line_inliers = 0
    if allow_dechirp:
        slopes = [
            (d7_sub_bpms[j] - d7_sub_bpms[i]) / (2.5 * (j - i))
            for i in range(5)
            for j in range(i + 1, 5)
            if abs((d7_sub_bpms[j] - d7_sub_bpms[i]) / (2.5 * (j - i))) <= 1.5
        ]
        if slopes:
            r_cand = max(-1.2, min(1.2, median(slopes)))
            intercept = median([d7_sub_bpms[i] - r_cand * (sub_centers[i] - 10.0) for i in range(5)])
            r_line_inliers = sum(
                1 for i in range(5) if abs(d7_sub_bpms[i] - (intercept + r_cand * (sub_centers[i] - 10.0))) <= 8.0
            )
            if r_line_inliers >= 3:
                r_est = r_cand

    se1_0, se2_0 = rfft_pair(windowed_centered(e1_m), windowed_centered(e2_m), 1024, max_bin_pooled)
    pw_2d_0 = [a.real * a.real + a.imag * a.imag + b.real * b.real + b.imag * b.imag for a, b in zip(se1_0, se2_0)]
    f0_2d, _, pk0_2d = parabolic_peak_bpm(pw_2d_0, k_55, k_165, 1024)

    r_best = 0.0
    d7_bpm = f0_2d
    pw_2d_best = pw_2d_0
    if allow_dechirp and abs(r_est) >= 0.15:
        se1_r, _ = dechirp_spectrum_1d(e1_m, r_est, 1024, max_bin_pooled)
        se2_r, _ = dechirp_spectrum_1d(e2_m, r_est, 1024, max_bin_pooled)
        pw_2d_r = [a.real * a.real + a.imag * a.imag + b.real * b.real + b.imag * b.imag for a, b in zip(se1_r, se2_r)]
        fr_2d, _, pkr_2d = parabolic_peak_bpm(pw_2d_r, k_55, k_165, 1024)
        if pkr_2d > pk0_2d * 1.02:
            r_best = r_est
            d7_bpm = fr_2d
            pw_2d_best = pw_2d_r

    # Fundamental-vs-subharmonic disambiguation (prevent locking on 2nd harmonic when f*/2 is strong)
    if d7_bpm >= 110.0:
        half_bpm = 0.5 * d7_bpm
        if half_bpm >= 55.0:
            k_h_lo = max(k_55, int(math.floor(bpm_to_bin(half_bpm - 3.0, 1024))))
            k_h_hi = min(k_165, int(math.ceil(bpm_to_bin(half_bpm + 3.0, 1024))))
            k_f_lo = max(k_55, int(math.floor(bpm_to_bin(d7_bpm - 3.0, 1024))))
            k_f_hi = min(k_165, int(math.ceil(bpm_to_bin(d7_bpm + 3.0, 1024))))
            p_half = max(pw_2d_best[k_h_lo : k_h_hi + 1])
            p_full_pk = max(pw_2d_best[k_f_lo : k_f_hi + 1])
            snr_half = spectral_snr(pw_2d_best, half_bpm, 1024, 42.0, 180.0, 4.0, 10.0)
            if snr_half >= 12.0 and p_half >= 0.35 * p_full_pk:
                d7_bpm, _, _ = parabolic_peak_bpm(pw_2d_best, k_h_lo, k_h_hi, 1024)

    d7_f_hz = d7_bpm / 60.0
    w_hann = get_hann(N_FRAMES)
    sum_w = sum(w_hann)
    inv_sum_w2 = 2.0 / sum_w
    basis_d7 = chirp_dft_basis(N_FRAMES, d7_f_hz, r_best)

    ze1 = dft_with_basis(e1_m, basis_d7)
    ze2 = dft_with_basis(e2_m, basis_d7)
    # R4: Chrominance ellipticality / Stokes circularity roundness in [0, 1]
    z_chrom_pow = (ze1.real * ze1.real + ze1.imag * ze1.imag) + (ze2.real * ze2.real + ze2.imag * ze2.imag)
    d8_roundness = (2.0 * abs((ze1 * ze2.conjugate()).imag)) / max(z_chrom_pow, 1e-30)

    # R5: Slow-heart (<55 BPM) subharmonic fundamental power ratio
    d8_sub55_ratio = 0.0
    sub55_half = 0.5 * d7_bpm
    if sub55_half < 55.0:
        k_sh_lo = max(1, int(math.ceil(bpm_to_bin(sub55_half - 3.0, 1024))))
        k_sh_hi = min(max_bin_pooled, int(math.floor(bpm_to_bin(sub55_half + 3.0, 1024))))
        k_sr_lo = max(1, int(math.ceil(bpm_to_bin(d7_bpm - 3.0, 1024))))
        k_sr_hi = min(max_bin_pooled, int(math.floor(bpm_to_bin(d7_bpm + 3.0, 1024))))
        if k_sh_lo <= k_sh_hi and k_sr_lo <= k_sr_hi:
            p_sub55 = max(pw_2d_best[k_sh_lo : k_sh_hi + 1])
            p_read = max(pw_2d_best[k_sr_lo : k_sr_hi + 1])
            d8_sub55_ratio = p_sub55 / max(p_read, 1e-30)
    ref_z = ze1 if abs(ze1) >= abs(ze2) else ze2
    if abs(ref_z) > 1e-15:
        ph = ref_z / abs(ref_z)
        r1 = (ze1 * ph.conjugate()).real
        r2 = (ze2 * ph.conjugate()).real
        rn = math.hypot(r1, r2) or 1.0
        u1, u2 = r1 / rn, r2 / rn
        d7_angle_deg = math.degrees(math.atan2(u2, u1)) % 180.0
    else:
        u1, u2, d7_angle_deg = 1.0, 0.0, 0.0

    sig_m = [u1 * a + u2 * b for a, b in zip(e1_m, e2_m)]

    # Dechirped spectrum of matched chrominance `sig_m` and luminance `luma_m`
    if r_best == 0.0:
        sp_sig = [u1 * a + u2 * b for a, b in zip(se1_0, se2_0)]
        pw_sig = _power_spec(sp_sig)
    else:
        _, pw_sig = dechirp_spectrum_1d(sig_m, r_best, 1024, max_bin_pooled)

    d7_snr = spectral_snr(pw_sig, d7_bpm, 1024, 42.0, 180.0, 4.0, 10.0)
    d7_lsnr = local_annulus_snr(pw_sig, d7_bpm, 1024)

    # Dual-oscillator competing non-harmonic cardiac peak SNR in [55, 165] BPM (S11/S12 live-face + lamp)
    # Exclude ±12 BPM around fundamental f*, 2*f*, and 0.5*f*
    nonharm_bins = [
        k
        for k in range(k_55, k_165 + 1)
        if abs(bin_to_bpm(k, 1024) - d7_bpm) > 12.0
        and abs(bin_to_bpm(k, 1024) - 2.0 * d7_bpm) > 12.0
        and abs(bin_to_bpm(k, 1024) - 0.5 * d7_bpm) > 12.0
    ]
    if nonharm_bins:
        best_rival_k = max(nonharm_bins, key=lambda k: pw_2d_best[k])
        rival_bpm = bin_to_bpm(best_rival_k, 1024)
        # Measure rival peak SNR against median floor excluding both f* and rival_bpm
        floor_bins = [
            pw_2d_best[k]
            for k in range(k_42, k_180 + 1)
            if abs(bin_to_bpm(k, 1024) - d7_bpm) > 10.0
            and abs(bin_to_bpm(k, 1024) - rival_bpm) > 10.0
            and abs(bin_to_bpm(k, 1024) - 2.0 * d7_bpm) > 10.0
        ]
        rival_floor = median(floor_bins) if floor_bins else 1e-18
        d7_rival_snr = pw_2d_best[best_rival_k] / max(rival_floor, 1e-18)
        # R6: Breathing RSA mirror-image sideband ratio at 2*f* - f_rival
        d8_rival_twin_ratio = 0.0
        twin_bpm = 2.0 * d7_bpm - rival_bpm
        if 30.0 <= twin_bpm <= 360.0:
            k_tw_lo = max(1, int(math.ceil(bpm_to_bin(twin_bpm - 3.0, 1024))))
            k_tw_hi = min(max_bin_pooled, int(math.floor(bpm_to_bin(twin_bpm + 3.0, 1024))))
            if k_tw_lo <= k_tw_hi:
                d8_rival_twin_ratio = max(pw_2d_best[k_tw_lo : k_tw_hi + 1]) / max(pw_2d_best[best_rival_k], 1e-30)
    else:
        d7_rival_snr = 0.0
        d8_rival_twin_ratio = 0.0

    # Rate-tracked 1D matched-chrominance sub-window agreement & 2nd-worst SNR (zero orthogonal noise DOF!)
    d7_sub_agree = 0
    d7_sub_snrs: List[float] = []
    for idx in range(5):
        f_exp = d7_bpm + r_best * (sub_centers[idx] - 10.0)
        # Linearly project cached 512-pt sub-window FFTs onto (u1, u2) — zero extra FFTs!
        pw_1d_sub = _power_spec([u1 * a + u2 * b for a, b in zip(d7_sub_se1[idx], d7_sub_se2[idx])])
        sb_1d, _, _ = parabolic_peak_bpm(pw_1d_sub, k512_50, k512_170, 512)
        if abs(sb_1d - f_exp) <= 6.5:
            d7_sub_agree += 1
        d7_sub_snrs.append(spectral_snr(pw_1d_sub, f_exp, 512, 42.0, 180.0, 5.5, 12.0))
    d7_sub_snrs.sort()
    d7_sub_snr_2nd = d7_sub_snrs[1]

    # 8 disjoint 2.5 s (75-frame) segments dechirped phase & energy coherence
    seg_len = 75
    w_seg = get_hann(seg_len)
    inv_fs = 1.0 / FS
    alpha_ch = math.pi * (r_best / 60.0)
    cos = math.cos
    sin = math.sin
    zs8: List[complex] = []
    for k in range(8):
        s0 = k * seg_len
        seg = sig_m[s0 : s0 + seg_len]
        ms = sum(seg) / seg_len
        acc_r = 0.0
        acc_i = 0.0
        for j in range(seg_len):
            i = s0 + j
            tc = i * inv_fs - 10.0
            ang = -(_TWO_PI * d7_f_hz * tc + alpha_ch * tc * tc)
            v = (seg[j] - ms) * w_seg[j]
            acc_r += v * cos(ang)
            acc_i += v * sin(ang)
        zs8.append(complex(acc_r, acc_i))
    d7_plv8 = abs(sum(z / max(abs(z), 1e-15) for z in zs8)) / 8.0
    # Winsorize segment magnitudes at 2.0 * median to prevent a single 2 s movement burst
    # from dominating the L2 denominator while preserving all 8 segment phases intact.
    mags8 = [abs(z) for z in zs8]
    mag_cap = max(2.0 * median(mags8), 1e-15)
    zs8_cap = [z * (mag_cap / m) if m > mag_cap else z for z, m in zip(zs8, mags8)]
    sum_zs8 = sum(zs8_cap)
    d7_ecoh8 = (sum_zs8.real * sum_zs8.real + sum_zs8.imag * sum_zs8.imag) / max(
        8.0 * sum(z.real * z.real + z.imag * z.imag for z in zs8_cap), 1e-30
    )

    # Dechirped Hann-tapered narrowband (±65 BPM support / ±32.5 BPM -6dB) long-lag ACF (lags 2.5-7.0 s)
    # Skip expensive inverse FFT when candidate already fails basic spectral SNR & sub-window agreement
    if d7_snr >= 10.0 and d7_sub_agree >= 3:
        d7_a_nb = narrowband_dechirped_autocorr(sig_m, d7_bpm, r_best, bw_bpm=65.0, min_s=2.5, max_s=7.0)
    else:
        d7_a_nb = 0.0

    # Codec sawtooth veto: quarter-median 97th-pct frame-diff crest + high-SNR chrominance 3f/4f comb
    d7_h34 = 0.0
    if r_best == 0.0 and 3.0 * d7_f_hz < 14.5:
        h1_p = abs(dft_with_basis(sig_m, basis_d7)) ** 2
        h3_p = abs(dft_at_freq(sig_m, 3.0 * d7_f_hz)) ** 2
        h4_p = abs(dft_at_freq(sig_m, 4.0 * d7_f_hz)) ** 2 if 4.0 * d7_f_hz < 14.5 else 0.0
        d7_h34 = (h3_p + h4_p) / max(h1_p, 1e-30)

    d7_max_q_crest = max(
        quarter_median_diff_crest(clean_norm_mean[0]),
        quarter_median_diff_crest(clean_norm_mean[1]),
        quarter_median_diff_crest(clean_norm_mean[2]),
        quarter_median_diff_crest(e1_m),
        quarter_median_diff_crest(e2_m),
    )

    # D7 chrominance geometry & physiological amplitude envelope at (d7_bpm, r_best)
    z_mean_d7 = [dft_with_basis(clean_norm_mean[c], basis_d7) * inv_sum_w2 for c in range(N_CHANNELS)]
    d7_a_norm = math.sqrt(sum(v.real * v.real + v.imag * v.imag for v in z_mean_d7))
    zi_d7 = U_ILLUM[0] * z_mean_d7[0] + U_ILLUM[1] * z_mean_d7[1] + U_ILLUM[2] * z_mean_d7[2]
    zp_d7 = (z_mean_d7[0] - zi_d7 * U_ILLUM[0], z_mean_d7[1] - zi_d7 * U_ILLUM[1], z_mean_d7[2] - zi_d7 * U_ILLUM[2])
    d7_zp_norm = math.sqrt(sum(v.real * v.real + v.imag * v.imag for v in zp_d7))
    d7_rho_chrom = (d7_zp_norm * d7_zp_norm) / max(d7_a_norm * d7_a_norm, 1e-30)

    # Per-ROI matched chrominance & 3D RGB vectors
    z_rois_d7: List[List[complex]] = []
    zp_rois_d7: List[List[complex]] = []
    sig_rois: List[List[float]] = []
    pr_d7: List[complex] = []
    for r in range(N_ROIS):
        nr = clean_norm_rois[r]
        zr = [dft_with_basis(nr[c], basis_d7) * inv_sum_w2 for c in range(N_CHANNELS)]
        z_rois_d7.append(zr)
        zir = U_ILLUM[0] * zr[0] + U_ILLUM[1] * zr[1] + U_ILLUM[2] * zr[2]
        zp_rois_d7.append([zr[0] - zir * U_ILLUM[0], zr[1] - zir * U_ILLUM[1], zr[2] - zir * U_ILLUM[2]])
        re1, re2, _ = _chrom_2d_from_norms(nr)
        sr = [u1 * a + u2 * b for a, b in zip(re1, re2)]
        sig_rois.append(sr)
        pr_d7.append(dft_with_basis(sr, basis_d7))

    # Pair FFTs for luminance + 3 ROI matched-chrominance traces
    if r_best == 0.0:
        sr0_sp, sr1_sp = rfft_pair(windowed_centered(sig_rois[0]), windowed_centered(sig_rois[1]), 1024, max_bin_cardiac)
        sr2_sp, ill_sp = rfft_pair(windowed_centered(sig_rois[2]), windowed_centered(luma_m), 1024, max_bin_cardiac)
        pw_d7_rois = (_power_spec(sr0_sp), _power_spec(sr1_sp), _power_spec(sr2_sp))
        pw_ill = _power_spec(ill_sp)
    else:
        pw_d7_rois = (
            dechirp_spectrum_1d(sig_rois[0], r_best, 1024, max_bin_cardiac)[1],
            dechirp_spectrum_1d(sig_rois[1], r_best, 1024, max_bin_cardiac)[1],
            dechirp_spectrum_1d(sig_rois[2], r_best, 1024, max_bin_cardiac)[1],
        )
        pw_ill = dechirp_spectrum_1d(luma_m, r_best, 1024, max_bin_cardiac)[1]

    d7_illum_snr = spectral_snr(pw_ill, d7_bpm, 1024, 42.0, 180.0, 4.0, 10.0)
    d7_roi_snrs = [spectral_snr(pw_d7_rois[r], d7_bpm, 1024, 42.0, 180.0, 4.0, 10.0) for r in range(N_ROIS)]

    # Best 2-of-3 ROI pair + active 3rd-ROI anti-phase check + cross-ROI color consistency
    best_pair: Optional[Tuple[float, int, int, int, float, float]] = None
    for i, j, k in ((0, 1, 2), (0, 2, 1), (1, 2, 0)):
        s_ij = pr_d7[i] + pr_d7[j]
        den_ij = 2.0 * (abs(pr_d7[i]) ** 2 + abs(pr_d7[j]) ** 2)
        cij = (s_ij.real * s_ij.real + s_ij.imag * s_ij.imag) / max(den_ij, 1e-30)
        msnr = min(d7_roi_snrs[i], d7_roi_snrs[j])
        score_p = cij * min(1.0, msnr / 6.0)
        if best_pair is None or score_p > best_pair[0]:
            best_pair = (score_p, i, j, k, cij, msnr)
    assert best_pair is not None
    _, bi, bj, bk, d7_c_pair, d7_min_pair_snr = best_pair
    d7_third_roi_snr = d7_roi_snrs[bk]
    d7_third_amp_ratio = abs(pr_d7[bk]) / max(0.5 * (abs(pr_d7[bi]) + abs(pr_d7[bj])), 1e-15)
    p_sum_pair = pr_d7[bi] + pr_d7[bj]
    d7_third_cos = (pr_d7[bk] * p_sum_pair.conjugate()).real / max(abs(pr_d7[bk]) * abs(p_sum_pair), 1e-30)

    max_pair_amp = max(abs(pr_d7[bi]), abs(pr_d7[bj]))
    strong_rois = [r for r in range(N_ROIS) if d7_roi_snrs[r] >= 6.0 and abs(pr_d7[r]) >= 0.35 * max_pair_amp]
    if len(strong_rois) < 2:
        strong_rois = [bi, bj]
    d7_min_rgb_cos = min(
        _vec_cos_real(z_rois_d7[a], z_rois_d7[b])
        for idx, a in enumerate(strong_rois)
        for b in strong_rois[idx + 1 :]
    )
    d7_min_chrom_cos = min(
        _vec_cos_real(zp_rois_d7[a], zp_rois_d7[b])
        for idx, a in enumerate(strong_rois)
        for b in strong_rois[idx + 1 :]
    )

    # Background-patch narrowband coherence & SNR metrics (when bg_rgb is supplied)
    d7_bg_snr = 0.0
    d7_bg_coh_raw = 0.0
    d7_bg_coh_post = 0.0
    d7_bg_eta = 1.0
    if bg_norm is not None:
        bg_e1, bg_e2, bg_luma = _chrom_2d_from_norms(bg_norm)
        if r_best == 0.0:
            sb1, sb2 = rfft_pair(windowed_centered(bg_e1), windowed_centered(bg_e2), 1024, max_bin_cardiac)
            sbl = rfft_single(windowed_centered(bg_luma), 1024, max_bin_cardiac)
            pw_bg_e1, pw_bg_e2, pw_bg_luma = _power_spec(sb1), _power_spec(sb2), _power_spec(sbl)
        else:
            pw_bg_e1 = dechirp_spectrum_1d(bg_e1, r_best, 1024, max_bin_cardiac)[1]
            pw_bg_e2 = dechirp_spectrum_1d(bg_e2, r_best, 1024, max_bin_cardiac)[1]
            pw_bg_luma = dechirp_spectrum_1d(bg_luma, r_best, 1024, max_bin_cardiac)[1]
        d7_bg_snr = max(
            spectral_snr(pw_bg_e1, d7_bpm, 1024, 42.0, 180.0, 4.0, 10.0),
            spectral_snr(pw_bg_e2, d7_bpm, 1024, 42.0, 180.0, 4.0, 10.0),
            spectral_snr(pw_bg_luma, d7_bpm, 1024, 42.0, 180.0, 4.0, 10.0),
        )
        z_bg = [dft_with_basis(bg_norm[c], basis_d7) * inv_sum_w2 for c in range(N_CHANNELS)]
        z_raw = [dft_with_basis(raw_norm_mean[c], basis_d7) * inv_sum_w2 for c in range(N_CHANNELS)]
        raw_norm = math.sqrt(sum(v.real * v.real + v.imag * v.imag for v in z_raw))
        d7_bg_coh_raw = _vec_coh_abs(z_raw, z_bg)
        d7_bg_coh_post = _vec_coh_abs(z_mean_d7, z_bg)
        d7_bg_eta = d7_a_norm / max(raw_norm, 1e-15)

    # === Legacy D0..D6_legacy Front-End (preserved for side-by-side comparison & backward compatibility) ===
    pos_roi = [pos_trace(canon_rgb[r][0], canon_rgb[r][1], canon_rgb[r][2], hop=4) for r in range(N_ROIS)]
    sp_pooled, sp_r0 = rfft_pair(windowed_centered(pos_pooled), windowed_centered(pos_roi[0]), 1024, max_bin_pooled)
    sp_r1, sp_r2 = rfft_pair(windowed_centered(pos_roi[1]), windowed_centered(pos_roi[2]), 1024, max_bin_cardiac)
    sp_rois = (sp_r0[: max_bin_cardiac + 1], sp_r1, sp_r2)
    p_pooled = _power_spec(sp_pooled)
    p_rois = [_power_spec(s) for s in sp_rois]

    f_bpm_legacy, _, _ = parabolic_peak_bpm(p_pooled, k_55, k_165, 1024)
    f_hz_legacy = f_bpm_legacy / 60.0
    snr_full = spectral_snr(
        p_pooled, f_bpm_legacy, 1024, band_lo_bpm=42.0, band_hi_bpm=180.0, peak_radius_bpm=4.0, excl_radius_bpm=10.0
    )

    basis_f = dft_basis(N_FRAMES, f_hz_legacy)
    z = [dft_with_basis(raw_norm_mean[c], basis_f) for c in range(N_CHANNELS)]
    z_norm2 = sum(v.real * v.real + v.imag * v.imag for v in z)
    z_norm = math.sqrt(z_norm2)
    z_i = U_ILLUM[0] * z[0] + U_ILLUM[1] * z[1] + U_ILLUM[2] * z[2]
    z_perp = (z[0] - z_i * U_ILLUM[0], z[1] - z_i * U_ILLUM[1], z[2] - z_i * U_ILLUM[2])
    perp_norm2 = sum(v.real * v.real + v.imag * v.imag for v in z_perp)
    perp_norm = math.sqrt(perp_norm2)

    rho_chrom = perp_norm2 / max(z_norm2, 1e-30)
    cos_bvp3 = abs(U_BVP[0] * z[0] + U_BVP[1] * z[1] + U_BVP[2] * z[2]) / max(z_norm, 1e-15)
    cos_illum3 = abs(z_i) / max(z_norm, 1e-15)
    delta_cos = cos_bvp3 - cos_illum3
    cos_bvp2 = abs(
        U_BVP_PERP[0] * z_perp[0] + U_BVP_PERP[1] * z_perp[1] + U_BVP_PERP[2] * z_perp[2]
    ) / max(perp_norm, 1e-15)

    w_subs = [windowed_centered(pos_pooled[s : s + 300]) for s in sub_starts]
    ss0, ss1 = rfft_pair(w_subs[0], w_subs[1], 512, max_bin_512)
    ss2, ss3 = rfft_pair(w_subs[2], w_subs[3], 512, max_bin_512)
    ss4 = rfft_single(w_subs[4], 512, max_bin_512)
    sub_powers = [_power_spec(s) for s in (ss0, ss1, ss2, ss3, ss4)]

    sub_agree = 0
    sub_snrs: List[float] = []
    for sp in sub_powers:
        sbpm, _, _ = parabolic_peak_bpm(sp, k512_42, k512_180, 512)
        if abs(sbpm - f_bpm_legacy) <= 6.0:
            sub_agree += 1
        sub_snrs.append(
            spectral_snr(sp, f_bpm_legacy, 512, band_lo_bpm=42.0, band_hi_bpm=180.0, peak_radius_bpm=5.0, excl_radius_bpm=12.0)
        )
    sub_snrs.sort()
    sub_snr_2nd = sub_snrs[1]
    a_long = multi_cycle_autocorr(pos_pooled, f_bpm_legacy)
    local_snr = local_annulus_snr(p_pooled, f_bpm_legacy, 1024)

    h2_bpm = 2.0 * f_bpm_legacy
    h2_snr = spectral_snr(
        p_pooled,
        h2_bpm,
        1024,
        band_lo_bpm=max(80.0, h2_bpm - 45.0),
        band_hi_bpm=min(360.0, h2_bpm + 45.0),
        peak_radius_bpm=5.0,
        excl_radius_bpm=12.0,
    )
    bicoherence = self_bicoherence(pos_pooled, f_hz_legacy)

    pr = [dft_with_basis(pos_roi[r], basis_f) for r in range(N_ROIS)]
    sum_pr = pr[0] + pr[1] + pr[2]
    denom_pr = 3.0 * sum(v.real * v.real + v.imag * v.imag for v in pr)
    c_roi = (sum_pr.real * sum_pr.real + sum_pr.imag * sum_pr.imag) / max(denom_pr, 1e-30)
    roi_snrs = [
        spectral_snr(
            p_rois[r], f_bpm_legacy, 1024, band_lo_bpm=42.0, band_hi_bpm=180.0, peak_radius_bpm=4.0, excl_radius_bpm=10.0
        )
        for r in range(N_ROIS)
    ]
    roi_med_snr = median(roi_snrs)

    # --- Frozen v0.4 Proxy Features (faithful to pulse/pulse.py, candidate.py, v04.py) ---
    d0 = map(sub, map(sub, canon_rgb[0][1][1:], canon_rgb[0][1]), map(sub, canon_rgb[0][0][1:], canon_rgb[0][0]))
    d1 = map(sub, map(sub, canon_rgb[1][1][1:], canon_rgb[1][1]), map(sub, canon_rgb[1][0][1:], canon_rgb[1][0]))
    d2 = map(sub, map(sub, canon_rgb[2][1][1:], canon_rgb[2][1]), map(sub, canon_rgb[2][0][1:], canon_rgb[2][0]))
    chroma_diffs = [(abs(a) + abs(b) + abs(c_v)) * inv_rois for a, b, c_v in zip(d0, d1, d2)]
    v04_chroma_floor = percentile(chroma_diffs, 10.0)

    v04_lag = 0.0
    v04_common = 0.0
    inv_n = 1.0 / N_FRAMES
    for c in range(N_CHANNELS):
        y = mean_rgb[c]
        ym = sum(y) * inv_n
        yc = [v - ym for v in y]
        energy = sum(map(mul, yc, yc))
        e_safe = energy if energy > 1e-10 else 1e-10
        for k_lag in (1, 2, 3):
            val = abs(sum(map(mul, yc[:-k_lag], yc[k_lag:]))) / e_safe
            if val > v04_lag:
                v04_lag = val
        roi_vars = 0.0
        for r in range(N_ROIS):
            arr = canon_rgb[r][c]
            m = sum(arr) * inv_n
            carr = [v - m for v in arr]
            roi_vars += sum(map(mul, carr, carr)) * inv_n
        ratio = (energy * inv_n) / max(roi_vars * inv_rois, 1e-12)
        if ratio > v04_common:
            v04_common = ratio

    np_pooled = _norm_band_power(p_pooled, k_42, k_180)
    k_30 = int(math.floor(bpm_to_bin(30.0, 1024)))
    k_210 = int(math.ceil(bpm_to_bin(210.0, 1024)))
    strong_k = k_30
    strong_h = np_pooled[k_30]
    for k in range(k_30 + 1, k_210 + 1):
        if np_pooled[k] > strong_h:
            strong_h = np_pooled[k]
            strong_k = k
    v04_strongest_bpm = bin_to_bpm(strong_k, 1024)
    v04_strongest_height = strong_h

    v04_eligible = (
        v04_chroma_floor >= 0.005
        and v04_lag >= 0.30
        and 0.45 <= v04_common <= 0.90
        and not ((v04_strongest_bpm < 42.0 or v04_strongest_bpm > 180.0) and v04_strongest_height >= 0.12)
    )

    if not v04_eligible:
        v04_bpm = f_bpm_legacy
        v04_peak_score = 0.0
        v04_margin = 0.0
        v04_pooled_mass = 0.0
        v04_consensus = 0.0
        v04_peak_local = 0.0
        v04_phase = 0.0
        v04_support = 0.0
    else:
        chrom_rois = [chrom_trace(raw_norm_rois[r][0], raw_norm_rois[r][1], raw_norm_rois[r][2]) for r in range(N_ROIS)]
        sc0, sc1 = rfft_pair(windowed_centered(chrom_rois[0]), windowed_centered(chrom_rois[1]), 1024, max_bin_cardiac)
        sc2 = rfft_single(windowed_centered(chrom_rois[2]), 1024, max_bin_cardiac)
        p_chroms = [_power_spec(sc0), _power_spec(sc1), _power_spec(sc2)]

        np_rois = [_norm_band_power(p, k_42, k_180) for p in p_rois]
        np_chroms = [_norm_band_power(p, k_42, k_180) for p in p_chroms]

        v04_scores: List[Tuple[float, float]] = []
        best_s = -1.0
        best_k = k_42
        for k in range(k_42, k_180 + 1):
            bpm_k = bin_to_bpm(k, 1024)
            tilt = min(1.5, max(0.4, bpm_k / 90.0))
            pos_m = (np_rois[0][k] + np_rois[1][k] + np_rois[2][k]) * inv_rois
            chr_m = (np_chroms[0][k] + np_chroms[1][k] + np_chroms[2][k]) * inv_rois
            s_val = (0.45 * math.sqrt(np_pooled[k]) + 0.35 * math.sqrt(pos_m) + 0.20 * math.sqrt(pos_m * chr_m)) * tilt
            v04_scores.append((bpm_k, s_val))
            if s_val > best_s:
                best_s = s_val
                best_k = k
        v04_bpm = bin_to_bpm(best_k, 1024)
        v04_peak_score = best_s
        rival_max = max((sv for b, sv in v04_scores if abs(b - v04_bpm) > 10.0), default=0.0)
        v04_margin = v04_peak_score - rival_max

        k_loc_lo = max(k_42, int(math.floor(bpm_to_bin(v04_bpm - 3.0, 1024))))
        k_loc_hi = min(k_180, int(math.ceil(bpm_to_bin(v04_bpm + 3.0, 1024))))
        v04_pooled_mass = sum(np_pooled[k_loc_lo : k_loc_hi + 1])
        local_traces = [sum(tr[k_loc_lo : k_loc_hi + 1]) for tr in (np_rois + np_chroms)]
        v04_consensus = median(local_traces)
        v04_peak_local = max([v04_pooled_mass] + local_traces)

        k_ph_lo = max(k_42, int(math.floor(bpm_to_bin(v04_bpm - 2.0, 1024))))
        k_ph_hi = min(k_180, int(math.ceil(bpm_to_bin(v04_bpm + 2.0, 1024))))
        v04_phase = 0.0
        for k in range(k_ph_lo, k_ph_hi + 1):
            s_c = sp_r0[k] + sp_r1[k] + sp_r2[k]
            den = 3.0 * (p_rois[0][k] + p_rois[1][k] + p_rois[2][k])
            ph = (s_c.real * s_c.real + s_c.imag * s_c.imag) / max(den, 1e-30)
            if ph > v04_phase:
                v04_phase = ph

        v04_need_support = (
            55.0 <= v04_bpm <= 165.0
            and not (v04_bpm < 63.0 and v04_pooled_mass < 0.35)
            and v04_phase >= 0.40
            and v04_pooled_mass >= 0.12
            and v04_consensus >= 0.025
            and v04_peak_local >= 0.13
            and v04_peak_score >= 0.15
            and v04_margin >= 0.03
        )
        if v04_need_support:
            hf0, hl0 = rfft_pair(windowed_centered(pos_roi[0][:300]), windowed_centered(pos_roi[0][300:]), 512, max_bin_512)
            hf1, hl1 = rfft_pair(windowed_centered(pos_roi[1][:300]), windowed_centered(pos_roi[1][300:]), 512, max_bin_512)
            hf2, hl2 = rfft_pair(windowed_centered(pos_roi[2][:300]), windowed_centered(pos_roi[2][300:]), 512, max_bin_512)
            h_first = [_norm_band_power(_power_spec(s), k512_42, k512_180) for s in (hf0, hf1, hf2)]
            h_last = [_norm_band_power(_power_spec(s), k512_42, k512_180) for s in (hl0, hl1, hl2)]
            k512_lo = max(k512_42, int(math.floor(bpm_to_bin(v04_bpm - 2.0, 512))))
            k512_hi = min(k512_180, int(math.ceil(bpm_to_bin(v04_bpm + 2.0, 512))))
            sup_acc = 0.0
            for k in range(k512_lo, k512_hi + 1):
                sup_acc += (
                    min(h_first[0][k], h_last[0][k])
                    + min(h_first[1][k], h_last[1][k])
                    + min(h_first[2][k], h_last[2][k])
                ) * inv_rois
            v04_support = sup_acc
        else:
            v04_support = 1.0

    return Evidence(
        bpm=d7_bpm,
        amp=amp,
        snr_full=snr_full,
        rho_chrom=rho_chrom,
        cos_bvp3=cos_bvp3,
        cos_illum3=cos_illum3,
        delta_cos=delta_cos,
        cos_bvp2=cos_bvp2,
        sub_agree=sub_agree,
        sub_snr_2nd=sub_snr_2nd,
        a_long=a_long,
        local_snr=local_snr,
        h2_snr=h2_snr,
        bicoherence=bicoherence,
        c_roi=c_roi,
        roi_med_snr=roi_med_snr,
        v04_bpm=v04_bpm,
        v04_chroma_floor=v04_chroma_floor,
        v04_lag=v04_lag,
        v04_common=v04_common,
        v04_phase=v04_phase,
        v04_support=v04_support,
        v04_pooled_mass=v04_pooled_mass,
        v04_consensus=v04_consensus,
        v04_peak_local=v04_peak_local,
        v04_strongest_bpm=v04_strongest_bpm,
        v04_strongest_height=v04_strongest_height,
        v04_peak_score=v04_peak_score,
        v04_margin=v04_margin,
        d7_bpm=d7_bpm,
        d7_slope_bpm_s=r_best,
        d7_chrom_amp=chrom_amp,
        d7_snr=d7_snr,
        d7_lsnr=d7_lsnr,
        d7_sub_agree=d7_sub_agree,
        d7_sub_snr_2nd=d7_sub_snr_2nd,
        d7_plv8=d7_plv8,
        d7_ecoh8=d7_ecoh8,
        d7_a_nb=d7_a_nb,
        d7_h34=d7_h34,
        d7_max_q_crest=d7_max_q_crest,
        d7_rho_chrom=d7_rho_chrom,
        d7_illum_snr=d7_illum_snr,
        d7_a_norm=d7_a_norm,
        d7_zp_norm=d7_zp_norm,
        d7_angle_deg=d7_angle_deg,
        d7_c_pair=d7_c_pair,
        d7_min_pair_snr=d7_min_pair_snr,
        d7_third_roi_snr=d7_third_roi_snr,
        d7_third_amp_ratio=d7_third_amp_ratio,
        d7_third_cos=d7_third_cos,
        d7_min_chrom_cos=d7_min_chrom_cos,
        d7_min_rgb_cos=d7_min_rgb_cos,
        d7_bg_present=bg_present,
        d7_bg_snr=d7_bg_snr,
        d7_bg_coh_raw=d7_bg_coh_raw,
        d7_bg_coh_post=d7_bg_coh_post,
        d7_bg_eta=d7_bg_eta,
        d7_rival_snr=d7_rival_snr,
        legacy_bpm=f_bpm_legacy,
        d8_roundness=d8_roundness,
        d8_sub55_ratio=d8_sub55_ratio,
        d8_rival_twin_ratio=d8_rival_twin_ratio,
        d8_bg_peak_snr=d8_bg_peak_snr,
        d8_bg_peak_bpm=d8_bg_peak_bpm,
        d8_bg_lag_s=d8_bg_lag_s,
    )


def _all_finite(values: Sequence[float]) -> bool:
    return all(_is_valid_number(v) for v in values)


def evaluate_d7(ev: Evidence, *, disable: Sequence[str] = ()) -> Decision:
    """Evaluate D7_multi_axis_guard with fail-closed NaN checks and optional ablation switches."""
    off = set(disable)
    # Fail-closed check across ALL Evidence fields (including legacy LIMITS fields for I3)
    required_finite = (
        ev.bpm,
        ev.amp,
        ev.snr_full,
        ev.local_snr,
        ev.sub_agree,
        ev.sub_snr_2nd,
        ev.a_long,
        ev.rho_chrom,
        ev.cos_bvp2,
        ev.cos_bvp3,
        ev.c_roi,
        ev.roi_med_snr,
        ev.d7_bpm,
        ev.d7_slope_bpm_s,
        ev.d7_chrom_amp,
        ev.d7_snr,
        ev.d7_lsnr,
        ev.d7_sub_agree,
        ev.d7_sub_snr_2nd,
        ev.d7_plv8,
        ev.d7_ecoh8,
        ev.d7_a_nb,
        ev.d7_h34,
        ev.d7_max_q_crest,
        ev.d7_rho_chrom,
        ev.d7_illum_snr,
        ev.d7_a_norm,
        ev.d7_zp_norm,
        ev.d7_angle_deg,
        ev.d7_c_pair,
        ev.d7_min_pair_snr,
        ev.d7_third_roi_snr,
        ev.d7_third_amp_ratio,
        ev.d7_third_cos,
        ev.d7_min_chrom_cos,
        ev.d7_min_rgb_cos,
        ev.d7_bg_snr,
        ev.d7_bg_coh_raw,
        ev.d7_bg_coh_post,
        ev.d7_bg_eta,
        ev.d7_rival_snr,
    )
    if not _all_finite(required_finite):
        return Decision(False, None, 0.0, "nonfinite")

    if not (ev.d7_chrom_amp >= 1e-5 or ev.amp >= 1e-4):
        return Decision(False, None, 0.0, "flat")

    if not (55.0 <= ev.d7_bpm <= 165.0):
        return Decision(False, None, 0.0, "out_of_band")

    # Axis BG: Background-patch coherence veto (when bg_rgb was supplied)
    bg_vetoed = False
    if ev.d7_bg_present and "bg_veto" not in off:
        if (ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_post >= 0.72) or (
            ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_raw >= 0.70 and ev.d7_bg_eta < 0.35
        ):
            bg_vetoed = True

    # Score components (min-normalized margin, >= 1.0 iff all gates satisfied)
    score_terms: List[float] = [
        ev.d7_snr / 12.0,
        ev.d7_lsnr / 6.0,
        ev.d7_sub_agree / 4.0,
        ev.d7_sub_snr_2nd / 3.5,
        ev.d7_rho_chrom / 0.04,
    ]
    if "temporal_coherence" not in off:
        score_terms.extend([ev.d7_plv8 / 0.78, ev.d7_ecoh8 / 0.68, max(0.0, ev.d7_a_nb) / 0.48])
    if "pair_roi_2of3" not in off:
        score_terms.extend([ev.d7_c_pair / 0.82, ev.d7_min_pair_snr / 4.5])
    else:
        score_terms.extend([ev.c_roi / 0.70, ev.roi_med_snr / 6.0])
    if "roi_rgb_consistency" not in off:
        score_terms.append(max(0.0, ev.d7_min_chrom_cos) / 0.58)
    if "codec_sawtooth" not in off:
        score_terms.append(2.98 / max(ev.d7_max_q_crest, 1e-6))

    # Decision cascade
    reason = "ok"
    if bg_vetoed:
        reason = "bg:ambient_coherent"
    elif not (ev.d7_snr >= 12.0):
        reason = "spec:low_snr"
    elif not (ev.d7_lsnr >= 6.0):
        reason = "spec:broad_sidelobes"
    elif not (ev.d7_sub_agree >= 4):
        reason = "temp:subwindow_disagree"
    elif not (ev.d7_sub_snr_2nd >= 3.5):
        reason = "temp:subwindow_weak"
    elif "temporal_coherence" not in off and (not (ev.d7_plv8 >= 0.78) or not (ev.d7_ecoh8 >= 0.68)):
        reason = "temp:phase_incoherent"
    elif "temporal_coherence" not in off and not (ev.d7_a_nb >= 0.48):
        reason = "temp:short_coherence"
    elif "codec_sawtooth" not in off and (
        ev.d7_max_q_crest > 2.98 or (ev.d7_h34 > 0.14 and ev.d7_snr >= 35.0)
    ):
        reason = "temp:codec_sawtooth"
    elif not (ev.d7_rho_chrom >= 0.04):
        reason = "bvp:illumination_axis"
    elif "illum_flicker" not in off and (ev.d7_rho_chrom < 0.13 and ev.d7_illum_snr >= 55.0):
        reason = "bvp:illum_flicker"
    elif "legacy_cos_bvp2" in off and not (ev.cos_bvp2 >= 0.82):
        reason = "bvp:legacy_cos_bvp2"
    elif "angle_cone" not in off and (142.0 < ev.d7_angle_deg < 178.0):
        reason = "bvp:nonphys_angle"
    elif (not ev.d7_bg_present) and "screen_envelope" not in off and (
        ev.d7_rival_snr >= 25.0 and ev.d7_snr >= 150.0
    ):
        reason = "bvp:dual_oscillator_spoof"
    elif (not ev.d7_bg_present) and "screen_envelope" not in off and (
        ev.d7_illum_snr > 1.05 * ev.d7_snr and ev.d7_illum_snr >= 1500.0 and ev.d7_a_norm >= 0.0070
    ):
        reason = "bvp:luma_dominant_source"
    elif (not ev.d7_bg_present) and "screen_envelope" not in off and (
        ev.d7_rho_chrom > 0.62 and ev.d7_zp_norm >= 0.0040
    ):
        reason = "bvp:anti_luma_screen"
    elif (not ev.d7_bg_present) and "screen_envelope" not in off and (
        ev.d7_zp_norm > 0.0056 or ev.d7_a_norm > 0.0120
    ):
        reason = "bvp:amp_nonphys"
    elif ev.d7_bg_present and "screen_envelope" not in off and (
        ev.d7_zp_norm > 0.0150 or ev.d7_a_norm > 0.0250
    ):
        reason = "bvp:amp_extreme"
    elif "pair_roi_2of3" not in off and (not (ev.d7_c_pair >= 0.82) or not (ev.d7_min_pair_snr >= 4.5)):
        reason = "roi:pair_incoherent"
    elif "pair_roi_2of3" in off and (not (ev.c_roi >= 0.70) or not (ev.roi_med_snr >= 6.0)):
        reason = "roi:legacy_c_roi"
    elif "roi_rgb_consistency" not in off and not (ev.d7_min_chrom_cos >= 0.58):
        reason = "roi:chrom_inconsistent"
    elif "roi_rgb_consistency" not in off and (ev.d7_min_rgb_cos < 0.45 and ev.d7_illum_snr >= 12.0):
        reason = "roi:rgb_antiphase"

    ok = reason == "ok"
    raw_score = min(score_terms) if score_terms else 0.0
    if not ok:
        # Preserve monotonic separation for ROC-AUC when vetoed by non-margin rules
        score = min(raw_score, 0.999) if (bg_vetoed or reason.startswith(("bvp:", "temp:codec", "roi:third", "roi:rgb"))) else raw_score
        if bg_vetoed:
            score = min(score, 0.10)
        elif reason in (
            "bvp:illum_flicker",
            "bvp:dual_oscillator_spoof",
            "bvp:luma_dominant_source",
            "bvp:anti_luma_screen",
            "bvp:amp_nonphys",
            "bvp:nonphys_angle",
            "temp:codec_sawtooth",
            "roi:third_antiphase",
            "roi:rgb_antiphase",
        ):
            score = min(score, 0.50)
    else:
        score = max(raw_score, 1.0)
    return Decision(ok, ev.d7_bpm if ok else None, score, reason)


def evaluate_d8(ev: Evidence, *, disable: Sequence[str] = ()) -> Decision:
    """Evaluate D8_multi_axis_guard with all 7 preregistered repairs and ablation switches."""
    off = set(disable)
    required_finite = (
        ev.bpm,
        ev.amp,
        ev.snr_full,
        ev.local_snr,
        ev.sub_agree,
        ev.sub_snr_2nd,
        ev.a_long,
        ev.rho_chrom,
        ev.cos_bvp2,
        ev.cos_bvp3,
        ev.c_roi,
        ev.roi_med_snr,
        ev.d7_bpm,
        ev.d7_slope_bpm_s,
        ev.d7_chrom_amp,
        ev.d7_snr,
        ev.d7_lsnr,
        ev.d7_sub_agree,
        ev.d7_sub_snr_2nd,
        ev.d7_plv8,
        ev.d7_ecoh8,
        ev.d7_a_nb,
        ev.d7_h34,
        ev.d7_max_q_crest,
        ev.d7_rho_chrom,
        ev.d7_illum_snr,
        ev.d7_a_norm,
        ev.d7_zp_norm,
        ev.d7_angle_deg,
        ev.d7_c_pair,
        ev.d7_min_pair_snr,
        ev.d7_third_roi_snr,
        ev.d7_third_amp_ratio,
        ev.d7_third_cos,
        ev.d7_min_chrom_cos,
        ev.d7_min_rgb_cos,
        ev.d7_bg_snr,
        ev.d7_bg_coh_raw,
        ev.d7_bg_coh_post,
        ev.d7_bg_eta,
        ev.d7_rival_snr,
        ev.d8_roundness,
        ev.d8_sub55_ratio,
        ev.d8_rival_twin_ratio,
        ev.d8_bg_peak_snr,
        ev.d8_bg_peak_bpm,
        ev.d8_bg_lag_s,
    )
    if not _all_finite(required_finite):
        return Decision(False, None, 0.0, "nonfinite")

    if not (ev.d7_chrom_amp >= 1e-5 or ev.amp >= 1e-4):
        return Decision(False, None, 0.0, "flat")

    if not (55.0 <= ev.d7_bpm <= 165.0):
        return Decision(False, None, 0.0, "out_of_band")

    # Axis BG: Background-patch coherence veto + R2 confidence-gated residual/octave veto
    bg_vetoed = False
    bg_residual_vetoed = False
    if ev.d7_bg_present and "bg_veto" not in off:
        if (ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_post >= 0.72) or (
            ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_raw >= 0.70 and ev.d7_bg_eta < 0.35
        ):
            bg_vetoed = True
    if ev.d7_bg_present and "bg_residual_veto" not in off:
        same_wall = abs(ev.d7_bpm - ev.d8_bg_peak_bpm) <= 8.0
        octave_wall = (
            min(abs(ev.d7_bpm - 0.5 * ev.d8_bg_peak_bpm), abs(ev.d7_bpm - 2.0 * ev.d8_bg_peak_bpm)) <= 3.0
        )
        if (ev.d8_bg_peak_snr >= 14.0 and (same_wall or octave_wall)) or (
            ev.d8_bg_peak_snr >= 8.0 and same_wall and ev.d7_bg_eta < 0.80
        ):
            bg_residual_vetoed = True

    score_terms: List[float] = [
        ev.d7_snr / 12.0,
        ev.d7_lsnr / 6.0,
        ev.d7_sub_agree / 4.0,
        ev.d7_sub_snr_2nd / 3.5,
        ev.d7_rho_chrom / 0.04,
    ]
    if "temporal_coherence" not in off:
        score_terms.extend([ev.d7_plv8 / 0.78, ev.d7_ecoh8 / 0.68, max(0.0, ev.d7_a_nb) / 0.48])
    if "pair_roi_2of3" not in off:
        score_terms.extend([ev.d7_c_pair / 0.82, ev.d7_min_pair_snr / 4.5])
    else:
        score_terms.extend([ev.c_roi / 0.70, ev.roi_med_snr / 6.0])
    if "roi_rgb_consistency" not in off:
        score_terms.append(max(0.0, ev.d7_min_chrom_cos) / 0.58)
    if "codec_sawtooth" not in off:
        score_terms.append(2.98 / max(ev.d7_max_q_crest, 1e-6))

    # R1 & R6 flags: core plausibility limits stay unconditionally ON when bg_rgb is supplied
    core_limits_active = ("unconditional_limits" not in off) or (not ev.d7_bg_present)
    rival_exempt = ("rsa_twin_exempt" not in off) and (ev.d8_rival_twin_ratio >= 0.25)

    reason = "ok"
    if bg_vetoed:
        reason = "bg:ambient_coherent"
    elif bg_residual_vetoed:
        reason = "bg:wall_residual_or_harmonic"
    elif not (ev.d7_snr >= 12.0):
        reason = "spec:low_snr"
    elif not (ev.d7_lsnr >= 6.0):
        reason = "spec:broad_sidelobes"
    elif "sub55_harmonic" not in off and ev.d8_sub55_ratio > 1.0:
        reason = "spec:sub55_fundamental"
    elif not (ev.d7_sub_agree >= 4):
        reason = "temp:subwindow_disagree"
    elif not (ev.d7_sub_snr_2nd >= 3.5):
        reason = "temp:subwindow_weak"
    elif "temporal_coherence" not in off and (not (ev.d7_plv8 >= 0.78) or not (ev.d7_ecoh8 >= 0.68)):
        reason = "temp:phase_incoherent"
    elif "temporal_coherence" not in off and not (ev.d7_a_nb >= 0.48):
        reason = "temp:short_coherence"
    elif "thin_dechirp" not in off and (abs(ev.d7_slope_bpm_s) >= 0.35 and ev.d7_ecoh8 < 0.92):
        reason = "temp:dechirp_unsteady"
    elif "thin_two_roi" not in off and (
        ev.d7_third_amp_ratio < 0.35
        and not (ev.d7_plv8 >= 0.90 and ev.d7_ecoh8 >= 0.80 and ev.d7_a_nb >= 0.75)
    ):
        reason = "temp:two_roi_unsteady"
    elif "codec_sawtooth" not in off and (
        ev.d7_max_q_crest > 2.98 or (ev.d7_h34 > 0.14 and ev.d7_snr >= 35.0)
    ):
        reason = "temp:codec_sawtooth"
    elif not (ev.d7_rho_chrom >= 0.04):
        reason = "bvp:illumination_axis"
    elif "illum_flicker" not in off and (ev.d7_rho_chrom < 0.13 and ev.d7_illum_snr >= 55.0):
        reason = "bvp:illum_flicker"
    elif "turning_hue" not in off and ev.d8_roundness > 0.70:
        reason = "bvp:turning_hue"
    elif "legacy_cos_bvp2" in off and not (ev.cos_bvp2 >= 0.82):
        reason = "bvp:legacy_cos_bvp2"
    elif "angle_cone" not in off and (142.0 < ev.d7_angle_deg < 178.0):
        reason = "bvp:nonphys_angle"
    elif core_limits_active and "screen_envelope" not in off and (
        ev.d7_rival_snr >= 25.0 and ev.d7_snr >= 150.0 and not rival_exempt
    ):
        reason = "bvp:dual_oscillator_spoof"
    elif core_limits_active and "screen_envelope" not in off and (
        ev.d7_illum_snr > 1.05 * ev.d7_snr and ev.d7_illum_snr >= 1500.0 and ev.d7_a_norm >= 0.0070
    ):
        reason = "bvp:luma_dominant_source"
    elif core_limits_active and "screen_envelope" not in off and (
        ev.d7_rho_chrom > 0.62 and ev.d7_zp_norm >= 0.0040
    ):
        reason = "bvp:anti_luma_screen"
    elif core_limits_active and "screen_envelope" not in off and (
        ev.d7_zp_norm > 0.0056 or ev.d7_a_norm > 0.0120
    ):
        reason = "bvp:amp_nonphys"
    elif (not core_limits_active) and "screen_envelope" not in off and (
        ev.d7_zp_norm > 0.0150 or ev.d7_a_norm > 0.0250
    ):
        reason = "bvp:amp_extreme"
    elif "pair_roi_2of3" not in off and (not (ev.d7_c_pair >= 0.82) or not (ev.d7_min_pair_snr >= 4.5)):
        reason = "roi:pair_incoherent"
    elif "pair_roi_2of3" in off and (not (ev.c_roi >= 0.70) or not (ev.roi_med_snr >= 6.0)):
        reason = "roi:legacy_c_roi"
    elif "roi_rgb_consistency" not in off and not (ev.d7_min_chrom_cos >= 0.58):
        reason = "roi:chrom_inconsistent"
    elif "roi_rgb_consistency" not in off and (ev.d7_min_rgb_cos < 0.45 and ev.d7_illum_snr >= 12.0):
        reason = "roi:rgb_antiphase"

    ok = reason == "ok"
    raw_score = min(score_terms) if score_terms else 0.0
    if not ok:
        score = (
            min(raw_score, 0.999)
            if (bg_vetoed or bg_residual_vetoed or reason.startswith(("bvp:", "temp:codec", "temp:dechirp", "temp:two_roi", "spec:sub55", "roi:third", "roi:rgb")))
            else raw_score
        )
        if bg_vetoed or bg_residual_vetoed:
            score = min(score, 0.10)
        elif reason in (
            "bvp:illum_flicker",
            "bvp:turning_hue",
            "bvp:dual_oscillator_spoof",
            "bvp:luma_dominant_source",
            "bvp:anti_luma_screen",
            "bvp:amp_nonphys",
            "bvp:nonphys_angle",
            "spec:sub55_fundamental",
            "temp:codec_sawtooth",
            "temp:dechirp_unsteady",
            "temp:two_roi_unsteady",
            "roi:third_antiphase",
            "roi:rgb_antiphase",
        ):
            score = min(score, 0.50)
    else:
        score = max(raw_score, 1.0)
    return Decision(ok, ev.d7_bpm if ok else None, score, reason)


def evaluate_all(ev: Evidence) -> Dict[str, Decision]:
    """Evaluate all discriminators including D0..D5, D6_legacy, and D7_multi_axis_guard."""
    out: Dict[str, Decision] = {}

    # --- D0_v04_proxy ---
    d0_reason = "ok"
    if not _all_finite((ev.amp, ev.v04_bpm, ev.v04_chroma_floor, ev.v04_lag, ev.v04_common, ev.v04_phase, ev.v04_support, ev.v04_pooled_mass, ev.v04_consensus, ev.v04_peak_local, ev.v04_peak_score, ev.v04_margin)):
        d0_reason = "nonfinite"
    elif ev.amp < 1e-4:
        d0_reason = "flat"
    elif (ev.v04_strongest_bpm < 42.0 or ev.v04_strongest_bpm > 180.0) and ev.v04_strongest_height >= 0.12:
        d0_reason = "outside_band"
    elif ev.v04_chroma_floor < 0.005:
        d0_reason = "stale_chroma"
    elif not (55.0 <= ev.v04_bpm <= 165.0) or (ev.v04_bpm < 63.0 and ev.v04_pooled_mass < 0.35):
        d0_reason = "edge"
    elif ev.v04_lag < 0.30:
        d0_reason = "temporal_noise"
    elif ev.v04_common < 0.45 or ev.v04_common > 0.90:
        d0_reason = "spatial_correlation"
    elif ev.v04_phase < 0.40 or ev.v04_support < 0.012:
        d0_reason = "unstable"
    elif ev.v04_pooled_mass < 0.12:
        d0_reason = "pos_disagreement"
    elif ev.v04_consensus < 0.025 or ev.v04_peak_local < 0.13:
        d0_reason = "weak_consensus"
    elif ev.v04_peak_score < 0.15:
        d0_reason = "weak_peak"
    elif ev.v04_margin < 0.03:
        d0_reason = "competing_peak"
    d0_ok = d0_reason == "ok"
    d0_score = ev.v04_peak_score if (d0_reason != "nonfinite" and ev.amp >= 1e-4 and ev.v04_lag >= 0.30 and 0.45 <= ev.v04_common <= 0.90) else 0.0
    out["D0_v04_proxy"] = Decision(d0_ok, ev.v04_bpm if d0_ok else None, d0_score, d0_reason)

    legacy_bpm = ev.legacy_bpm if ev.legacy_bpm > 0.0 else ev.bpm

    # --- D1_chrom_orthog ---
    if not _all_finite((ev.amp, ev.snr_full, ev.rho_chrom)):
        d1_reason = "nonfinite"
    elif ev.amp < 1e-4:
        d1_reason = "flat"
    elif not (ev.snr_full >= 10.0):
        d1_reason = "low_snr"
    elif not (ev.rho_chrom >= 0.06):
        d1_reason = "illumination_axis"
    else:
        d1_reason = "ok"
    d1_ok = d1_reason == "ok"
    d1_score = min(ev.snr_full / 10.0, ev.rho_chrom / 0.06) if (d1_reason != "nonfinite" and ev.amp >= 1e-4) else 0.0
    out["D1_chrom_orthog"] = Decision(d1_ok, legacy_bpm if d1_ok else None, d1_score, d1_reason)

    # --- D2_bvp_vector_angle (legacy v2) ---
    if not _all_finite((ev.amp, ev.snr_full, ev.rho_chrom, ev.cos_bvp2, ev.cos_bvp3)):
        d2_reason = "nonfinite"
    elif ev.amp < 1e-4:
        d2_reason = "flat"
    elif not (ev.snr_full >= 10.0):
        d2_reason = "low_snr"
    elif not (ev.rho_chrom >= 0.04):
        d2_reason = "illumination_axis"
    elif not (ev.cos_bvp2 >= 0.82):
        d2_reason = "bvp_angle_chrom"
    elif not (ev.cos_bvp3 >= 0.65):
        d2_reason = "bvp_antiphase_3d"
    else:
        d2_reason = "ok"
    d2_ok = d2_reason == "ok"
    d2_score = (
        min(ev.snr_full / 10.0, ev.rho_chrom / 0.04, ev.cos_bvp2 / 0.82, ev.cos_bvp3 / 0.65)
        if (d2_reason != "nonfinite" and ev.amp >= 1e-4)
        else 0.0
    )
    out["D2_bvp_vector_angle"] = Decision(d2_ok, legacy_bpm if d2_ok else None, d2_score, d2_reason)

    # --- D3_temporal_coherence (legacy v2) ---
    if not _all_finite((ev.amp, ev.snr_full, ev.local_snr, ev.sub_agree, ev.sub_snr_2nd, ev.a_long)):
        d3_reason = "nonfinite"
    elif ev.amp < 1e-4:
        d3_reason = "flat"
    elif not (ev.snr_full >= 12.0):
        d3_reason = "low_snr"
    elif not (ev.local_snr >= 6.0):
        d3_reason = "broad_sidelobes"
    elif not (ev.sub_agree >= 4):
        d3_reason = "subwindow_disagree"
    elif not (ev.sub_snr_2nd >= 4.0):
        d3_reason = "subwindow_weak"
    elif not (ev.a_long >= 0.32):
        d3_reason = "short_coherence"
    else:
        d3_reason = "ok"
    d3_ok = d3_reason == "ok"
    d3_score = (
        min(ev.snr_full / 12.0, ev.local_snr / 6.0, ev.sub_agree / 4.0, ev.sub_snr_2nd / 4.0, max(0.0, ev.a_long) / 0.32)
        if (d3_reason != "nonfinite" and ev.amp >= 1e-4)
        else 0.0
    )
    out["D3_temporal_coherence"] = Decision(d3_ok, legacy_bpm if d3_ok else None, d3_score, d3_reason)

    # --- D4_harmonic_structure ---
    if not _all_finite((ev.amp, ev.snr_full, ev.h2_snr, ev.bicoherence)):
        d4_reason = "nonfinite"
    elif ev.amp < 1e-4:
        d4_reason = "flat"
    elif not (ev.snr_full >= 10.0):
        d4_reason = "low_snr"
    elif not (ev.h2_snr >= 4.5):
        d4_reason = "weak_h2"
    elif not (ev.bicoherence >= 0.45):
        d4_reason = "low_bicoherence"
    else:
        d4_reason = "ok"
    d4_ok = d4_reason == "ok"
    d4_score = (
        min(ev.snr_full / 10.0, ev.h2_snr / 4.5, ev.bicoherence / 0.45)
        if (d4_reason != "nonfinite" and ev.amp >= 1e-4)
        else 0.0
    )
    out["D4_harmonic_structure"] = Decision(d4_ok, legacy_bpm if d4_ok else None, d4_score, d4_reason)

    # --- D5_cross_roi_coherence (legacy v2) ---
    if not _all_finite((ev.amp, ev.snr_full, ev.c_roi, ev.roi_med_snr)):
        d5_reason = "nonfinite"
    elif ev.amp < 1e-4:
        d5_reason = "flat"
    elif not (ev.snr_full >= 10.0):
        d5_reason = "low_snr"
    elif not (ev.c_roi >= 0.70):
        d5_reason = "roi_incoherent"
    elif not (ev.roi_med_snr >= 6.0):
        d5_reason = "roi_weak"
    else:
        d5_reason = "ok"
    d5_ok = d5_reason == "ok"
    d5_score = min(ev.snr_full / 10.0, ev.c_roi / 0.70, ev.roi_med_snr / 6.0) if (d5_reason != "nonfinite" and ev.amp >= 1e-4) else 0.0
    out["D5_cross_roi_coherence"] = Decision(d5_ok, legacy_bpm if d5_ok else None, d5_score, d5_reason)

    # --- D6_legacy_multi_axis_guard (frozen 7ce2ae1 D6 logic with its own legacy_bpm) ---
    if not d2_ok:
        d6_leg_reason = f"bvp:{d2_reason}"
    elif not d3_ok:
        d6_leg_reason = f"temp:{d3_reason}"
    elif not d5_ok:
        d6_leg_reason = f"roi:{d5_reason}"
    else:
        d6_leg_reason = "ok"
    d6_leg_ok = d6_leg_reason == "ok"
    d6_leg_score = min(d2_score, d3_score, d5_score)
    out["D6_legacy_multi_axis_guard"] = Decision(d6_leg_ok, legacy_bpm if d6_leg_ok else None, d6_leg_score, d6_leg_reason)

    # --- D7_legacy_multi_axis_guard (frozen 3c4e57e D7 decision preserved for comparison) ---
    out["D7_legacy_multi_axis_guard"] = evaluate_d7(ev)

    # --- D8_multi_axis_guard (wired into D7_multi_axis_guard & D6_multi_axis_guard for unmodified audit gates) ---
    d8_dec = evaluate_d8(ev)
    out["D8_multi_axis_guard"] = d8_dec
    out["D7_multi_axis_guard"] = d8_dec
    out["D6_multi_axis_guard"] = d8_dec

    # --- D7_multi_axis_plus_harmonic (diagnostic harmonic ablation on active guard) ---
    if not d8_dec.accepted:
        d7h_reason = d8_dec.reason
    elif not d4_ok:
        d7h_reason = f"harm:{d4_reason}"
    else:
        d7h_reason = "ok"
    d7h_ok = d7h_reason == "ok"
    d7h_score = min(d8_dec.score, d4_score)
    out["D7_multi_axis_plus_harmonic"] = Decision(d7h_ok, d8_dec.bpm if d7h_ok else None, d7h_score, d7h_reason)

    return out
