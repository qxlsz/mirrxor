"""Competing pure-signal pulse-vs-shared-noise discriminators (pure stdlib).

Implements the 8 preregistered discriminator configurations locked in README.md:
  - D0_v04_proxy
  - D1_chrom_orthog
  - D2_bvp_vector_angle
  - D3_temporal_coherence
  - D4_harmonic_structure
  - D5_cross_roi_coherence
  - D6_multi_axis_guard
  - D7_multi_axis_plus_harmonic
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from operator import mul, sub
from typing import Dict, List, Optional, Sequence, Tuple

from .dsp import (
    FS,
    N_CHANNELS,
    N_FRAMES,
    N_ROIS,
    U_BVP,
    U_BVP_PERP,
    U_ILLUM,
    bin_to_bpm,
    bpm_to_bin,
    chrom_trace,
    dft_basis,
    dft_with_basis,
    local_annulus_snr,
    median,
    moving_mean_reflect,
    multi_cycle_autocorr,
    parabolic_peak_bpm,
    percentile,
    pos_trace,
    rfft_pair,
    rfft_single,
    self_bicoherence,
    spectral_snr,
    std_pop,
    windowed_centered,
)

DISCRIMINATOR_NAMES: Tuple[str, ...] = (
    "D0_v04_proxy",
    "D1_chrom_orthog",
    "D2_bvp_vector_angle",
    "D3_temporal_coherence",
    "D4_harmonic_structure",
    "D5_cross_roi_coherence",
    "D6_multi_axis_guard",
    "D7_multi_axis_plus_harmonic",
)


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


def extract_evidence(rgb: Sequence[Sequence[Sequence[float]]]) -> Evidence:
    """Extract all shared label-free evidence metrics from a (3, 3, 600) RGB cube."""
    # Spatial mean across 3 ROIs -> [channel][frame]
    inv_rois = 1.0 / N_ROIS
    mean_rgb = [
        [(a + b + c_v) * inv_rois for a, b, c_v in zip(rgb[0][c], rgb[1][c], rgb[2][c])]
        for c in range(N_CHANNELS)
    ]

    pos_pooled = pos_trace(mean_rgb[0], mean_rgb[1], mean_rgb[2], hop=4)
    amp = std_pop(pos_pooled)

    if amp < 1e-4:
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
        )

    # Regional POS traces (92%-overlap hop=4 matches hop=1 to r>0.9998 at 4x speed)
    pos_roi = [pos_trace(rgb[r][0], rgb[r][1], rgb[r][2], hop=4) for r in range(N_ROIS)]

    # 1024-pt Hann-windowed FFTs (paired real FFTs: only 2 complex FFTs for pooled + 3 ROIs)
    max_bin_pooled = 215  # ~378 BPM (covers 2nd harmonic)
    max_bin_cardiac = 105  # ~185 BPM (covers [42, 180] BPM)
    sp_pooled, sp_r0 = rfft_pair(windowed_centered(pos_pooled), windowed_centered(pos_roi[0]), 1024, max_bin_pooled)
    sp_r1, sp_r2 = rfft_pair(windowed_centered(pos_roi[1]), windowed_centered(pos_roi[2]), 1024, max_bin_cardiac)
    sp_rois = (sp_r0[: max_bin_cardiac + 1], sp_r1, sp_r2)

    p_pooled = _power_spec(sp_pooled)
    p_rois = [_power_spec(s) for s in sp_rois]

    k_42 = int(math.floor(bpm_to_bin(42.0, 1024)))
    k_55 = int(math.ceil(bpm_to_bin(55.0, 1024)))
    k_165 = int(math.floor(bpm_to_bin(165.0, 1024)))
    k_180 = int(math.ceil(bpm_to_bin(180.0, 1024)))

    # Candidate heart-rate peak in [55, 165] BPM
    f_bpm, _, _ = parabolic_peak_bpm(p_pooled, k_55, k_165, 1024)
    f_hz = f_bpm / 60.0

    snr_full = spectral_snr(
        p_pooled, f_bpm, 1024, band_lo_bpm=42.0, band_hi_bpm=180.0, peak_radius_bpm=4.0, excl_radius_bpm=10.0
    )

    # --- Axis 1: Physiological BVP Chrominance Geometry (exact DFT at f*) ---
    basis_f = dft_basis(N_FRAMES, f_hz)
    norm_mean_rgb: List[List[float]] = []
    for c in range(N_CHANNELS):
        base = moving_mean_reflect(mean_rgb[c], 45)
        src = mean_rgb[c]
        norm_mean_rgb.append([src[t] / (base[t] if base[t] > 1.0 else 1.0) - 1.0 for t in range(N_FRAMES)])

    z = [dft_with_basis(norm_mean_rgb[c], basis_f) for c in range(N_CHANNELS)]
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

    # --- Axis 2: Sustained Temporal Coherence (5 overlapping 10 s sub-windows + long-lag ACF) ---
    sub_starts = (0, 75, 150, 225, 300)
    sub_len = 300
    max_bin_512 = 54  # ~190 BPM (covers [42, 180] BPM)
    w_subs = [windowed_centered(pos_pooled[s : s + sub_len]) for s in sub_starts]
    ss0, ss1 = rfft_pair(w_subs[0], w_subs[1], 512, max_bin_512)
    ss2, ss3 = rfft_pair(w_subs[2], w_subs[3], 512, max_bin_512)
    ss4 = rfft_single(w_subs[4], 512, max_bin_512)
    sub_powers = [_power_spec(s) for s in (ss0, ss1, ss2, ss3, ss4)]

    k512_42 = int(math.floor(bpm_to_bin(42.0, 512)))
    k512_180 = int(math.ceil(bpm_to_bin(180.0, 512)))
    sub_agree = 0
    sub_snrs: List[float] = []
    for sp in sub_powers:
        sbpm, _, _ = parabolic_peak_bpm(sp, k512_42, k512_180, 512)
        if abs(sbpm - f_bpm) <= 6.0:
            sub_agree += 1
        sub_snrs.append(
            spectral_snr(sp, f_bpm, 512, band_lo_bpm=42.0, band_hi_bpm=180.0, peak_radius_bpm=5.0, excl_radius_bpm=12.0)
        )
    sub_snrs.sort()
    sub_snr_2nd = sub_snrs[1]
    a_long = multi_cycle_autocorr(pos_pooled, f_bpm)
    local_snr = local_annulus_snr(p_pooled, f_bpm, 1024)

    # --- Axis 3: Harmonic Structure (2nd harmonic SNR + 4-segment self-bicoherence) ---
    h2_bpm = 2.0 * f_bpm
    h2_snr = spectral_snr(
        p_pooled,
        h2_bpm,
        1024,
        band_lo_bpm=max(80.0, h2_bpm - 45.0),
        band_hi_bpm=min(360.0, h2_bpm + 45.0),
        peak_radius_bpm=5.0,
        excl_radius_bpm=12.0,
    )
    bicoherence = self_bicoherence(pos_pooled, f_hz)

    # --- Axis 4: Narrowband Cross-ROI Physiological Coherence ---
    pr = [dft_with_basis(pos_roi[r], basis_f) for r in range(N_ROIS)]
    sum_pr = pr[0] + pr[1] + pr[2]
    denom_pr = 3.0 * sum(v.real * v.real + v.imag * v.imag for v in pr)
    c_roi = (sum_pr.real * sum_pr.real + sum_pr.imag * sum_pr.imag) / max(denom_pr, 1e-30)
    roi_snrs = [
        spectral_snr(
            p_rois[r], f_bpm, 1024, band_lo_bpm=42.0, band_hi_bpm=180.0, peak_radius_bpm=4.0, excl_radius_bpm=10.0
        )
        for r in range(N_ROIS)
    ]
    roi_med_snr = median(roi_snrs)

    # --- Frozen v0.4 Proxy Features (faithful to pulse/pulse.py, candidate.py, v04.py) ---
    # 1. chroma_floor: 10th percentile of mean_r |delta_G - delta_R|
    d0 = map(sub, map(sub, rgb[0][1][1:], rgb[0][1]), map(sub, rgb[0][0][1:], rgb[0][0]))
    d1 = map(sub, map(sub, rgb[1][1][1:], rgb[1][1]), map(sub, rgb[1][0][1:], rgb[1][0]))
    d2 = map(sub, map(sub, rgb[2][1][1:], rgb[2][1]), map(sub, rgb[2][0][1:], rgb[2][0]))
    chroma_diffs = [(abs(a) + abs(b) + abs(c_v)) * inv_rois for a, b, c_v in zip(d0, d1, d2)]
    v04_chroma_floor = percentile(chroma_diffs, 10.0)

    # 2 & 3. lag and broadband common computed together with C-speed map(mul)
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
            arr = rgb[r][c]
            m = sum(arr) * inv_n
            carr = [v - m for v in arr]
            roi_vars += sum(map(mul, carr, carr)) * inv_n
        ratio = (energy * inv_n) / max(roi_vars * inv_rois, 1e-12)
        if ratio > v04_common:
            v04_common = ratio

    # Fast exact short-circuit for v0.4 spectral branches that cannot pass lag/common/chroma gates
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
        v04_bpm = f_bpm
        v04_peak_score = 0.0
        v04_margin = 0.0
        v04_pooled_mass = 0.0
        v04_consensus = 0.0
        v04_peak_local = 0.0
        v04_phase = 0.0
        v04_support = 0.0
    else:
        # 4. Regional CHROM traces for v0.4 consensus & scoring
        chrom_rois: List[List[float]] = []
        for r in range(N_ROIS):
            rn_r = []
            for c in range(N_CHANNELS):
                src = rgb[r][c]
                base = moving_mean_reflect(src, 45)
                rn_r.append([src[t] / (base[t] if base[t] > 1.0 else 1.0) - 1.0 for t in range(N_FRAMES)])
            chrom_rois.append(chrom_trace(rn_r[0], rn_r[1], rn_r[2]))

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

        # Only compute expensive 6-half-window FFTs for v04_support when all earlier/cheaper v0.4 gates pass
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
            v04_support = 1.0  # irrelevant: trial already fails an orthogonal v0.4 gate

    return Evidence(
        bpm=f_bpm,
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
    )


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def evaluate_all(ev: Evidence) -> Dict[str, Decision]:
    """Evaluate all 8 preregistered discriminators on extracted Evidence."""
    out: Dict[str, Decision] = {}

    # --- D0_v04_proxy ---
    d0_reason = "ok"
    if ev.amp < 1e-4:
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
    d0_score = ev.v04_peak_score if (ev.amp >= 1e-4 and ev.v04_lag >= 0.30 and 0.45 <= ev.v04_common <= 0.90) else 0.0
    out["D0_v04_proxy"] = Decision(d0_ok, ev.v04_bpm if d0_ok else None, d0_score, d0_reason)

    # --- D1_chrom_orthog ---
    if ev.amp < 1e-4:
        d1_reason = "flat"
    elif ev.snr_full < 10.0:
        d1_reason = "low_snr"
    elif ev.rho_chrom < 0.06:
        d1_reason = "illumination_axis"
    else:
        d1_reason = "ok"
    d1_ok = d1_reason == "ok"
    d1_score = min(ev.snr_full / 10.0, ev.rho_chrom / 0.06) if ev.amp >= 1e-4 else 0.0
    out["D1_chrom_orthog"] = Decision(d1_ok, ev.bpm if d1_ok else None, d1_score, d1_reason)

    # --- D2_bvp_vector_angle (v2 illumination-invariant chrominance BVP projection) ---
    if ev.amp < 1e-4:
        d2_reason = "flat"
    elif ev.snr_full < 10.0:
        d2_reason = "low_snr"
    elif ev.rho_chrom < 0.04:
        d2_reason = "illumination_axis"
    elif ev.cos_bvp2 < 0.82:
        d2_reason = "bvp_angle_chrom"
    elif ev.cos_bvp3 < 0.65:
        d2_reason = "bvp_antiphase_3d"
    else:
        d2_reason = "ok"
    d2_ok = d2_reason == "ok"
    d2_score = (
        min(
            ev.snr_full / 10.0,
            ev.rho_chrom / 0.04,
            ev.cos_bvp2 / 0.82,
            ev.cos_bvp3 / 0.65,
        )
        if ev.amp >= 1e-4
        else 0.0
    )
    out["D2_bvp_vector_angle"] = Decision(d2_ok, ev.bpm if d2_ok else None, d2_score, d2_reason)

    # --- D3_temporal_coherence (v2 local-sidelobe contrast + long-lag persistence) ---
    if ev.amp < 1e-4:
        d3_reason = "flat"
    elif ev.snr_full < 12.0:
        d3_reason = "low_snr"
    elif ev.local_snr < 6.0:
        d3_reason = "broad_sidelobes"
    elif ev.sub_agree < 4:
        d3_reason = "subwindow_disagree"
    elif ev.sub_snr_2nd < 4.0:
        d3_reason = "subwindow_weak"
    elif ev.a_long < 0.32:
        d3_reason = "short_coherence"
    else:
        d3_reason = "ok"
    d3_ok = d3_reason == "ok"
    d3_score = (
        min(
            ev.snr_full / 12.0,
            ev.local_snr / 6.0,
            ev.sub_agree / 4.0,
            ev.sub_snr_2nd / 4.0,
            max(0.0, ev.a_long) / 0.32,
        )
        if ev.amp >= 1e-4
        else 0.0
    )
    out["D3_temporal_coherence"] = Decision(d3_ok, ev.bpm if d3_ok else None, d3_score, d3_reason)

    # --- D4_harmonic_structure ---
    if ev.amp < 1e-4:
        d4_reason = "flat"
    elif ev.snr_full < 10.0:
        d4_reason = "low_snr"
    elif ev.h2_snr < 4.5:
        d4_reason = "weak_h2"
    elif ev.bicoherence < 0.45:
        d4_reason = "low_bicoherence"
    else:
        d4_reason = "ok"
    d4_ok = d4_reason == "ok"
    d4_score = (
        min(ev.snr_full / 10.0, ev.h2_snr / 4.5, ev.bicoherence / 0.45) if ev.amp >= 1e-4 else 0.0
    )
    out["D4_harmonic_structure"] = Decision(d4_ok, ev.bpm if d4_ok else None, d4_score, d4_reason)

    # --- D5_cross_roi_coherence ---
    if ev.amp < 1e-4:
        d5_reason = "flat"
    elif ev.snr_full < 10.0:
        d5_reason = "low_snr"
    elif ev.c_roi < 0.70:
        d5_reason = "roi_incoherent"
    elif ev.roi_med_snr < 6.0:
        d5_reason = "roi_weak"
    else:
        d5_reason = "ok"
    d5_ok = d5_reason == "ok"
    d5_score = min(ev.snr_full / 10.0, ev.c_roi / 0.70, ev.roi_med_snr / 6.0) if ev.amp >= 1e-4 else 0.0
    out["D5_cross_roi_coherence"] = Decision(d5_ok, ev.bpm if d5_ok else None, d5_score, d5_reason)

    # --- D6_multi_axis_guard (D2 + D3 + D5, no broadband common gate) ---
    if not d2_ok:
        d6_reason = f"bvp:{d2_reason}"
    elif not d3_ok:
        d6_reason = f"temp:{d3_reason}"
    elif not d5_ok:
        d6_reason = f"roi:{d5_reason}"
    else:
        d6_reason = "ok"
    d6_ok = d6_reason == "ok"
    d6_score = min(d2_score, d3_score, d5_score)
    out["D6_multi_axis_guard"] = Decision(d6_ok, ev.bpm if d6_ok else None, d6_score, d6_reason)

    # --- D7_multi_axis_plus_harmonic (D6 + D4 diagnostic ablation) ---
    if not d6_ok:
        d7_reason = d6_reason
    elif not d4_ok:
        d7_reason = f"harm:{d4_reason}"
    else:
        d7_reason = "ok"
    d7_ok = d7_reason == "ok"
    d7_score = min(d6_score, d4_score)
    out["D7_multi_axis_plus_harmonic"] = Decision(d7_ok, ev.bpm if d7_ok else None, d7_score, d7_reason)

    return out
