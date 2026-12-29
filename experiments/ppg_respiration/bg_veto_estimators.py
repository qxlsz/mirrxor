"""Pure-stdlib background/ambient spill reference veto & multi-ROI spatial coherence.

Implements three strict veto-only mitigations layered on top of 865f6cf
`fusion_strict_veto` (never turning an abstention into an emission):
  1. `evaluate_background_reference_veto` / `fuse_with_bg_ref_veto`:
     Candidate-locked static background/wall ROI narrowband spectral SNR +
     zero-lag face-to-background correlation check across R, G, B, G-B, G-R.
  2. `evaluate_multi_roi_coherence` / `fuse_with_multi_roi_veto`:
     3-ROI (`forehead`, `left_cheek`, `right_cheek`) spatial phase spread,
     pairwise green RIIV correlation, spatial-gradient phasor ratio, and
     inter-ROI RGB chromaticity dispersion at the candidate respiratory rate.
  3. `fuse_with_bg_multi_roi_strict_veto`:
     Combined strict veto enforcing both checks simultaneously.

Pure Python standard library (Python 3.9+, numpy-free).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from .bg_veto_protocol import (
        BackgroundReferenceVetoConfig,
        FACIAL_ROI_NAMES,
        MultiROICoherenceConfig,
    )
    from .signal_ops import (
        goertzel_hann_spectrum,
        mean_val,
        spectral_concentration,
        zero_phase_bandpass,
    )
except ImportError:
    from bg_veto_protocol import (  # type: ignore[no-redef]
        BackgroundReferenceVetoConfig,
        FACIAL_ROI_NAMES,
        MultiROICoherenceConfig,
    )
    from signal_ops import (  # type: ignore[no-redef]
        goertzel_hann_spectrum,
        mean_val,
        spectral_concentration,
        zero_phase_bandpass,
    )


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
            "veto": False,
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
            "veto": False,
            "reasons": face_reasons,
            "diagnostics": {},
        }

    low_hz = config.resp_min_bpm / 60.0
    high_hz = config.resp_max_bpm / 60.0
    bg_r, bg_g, bg_b = _normalize_bandpass_rgb(bg_rgb_series, bg_means, fps, low_hz, high_hz)
    f_r, f_g, f_b = _normalize_bandpass_rgb(face_rgb_series, face_means, fps, low_hz, high_hz)

    dec = config.decimate_factor if (config.decimate_factor > 1 and fps / config.decimate_factor >= 4.0) else 1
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
    best_peak_bpm = candidate_bpm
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
        cand_idxs = [i for i, b in enumerate(bpms) if abs(b - candidate_bpm) <= config.candidate_match_tol_bpm]
        noise_idxs = [i for i, b in enumerate(bpms) if abs(b - candidate_bpm) > config.noise_exclude_tol_bpm]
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
    cand_hz = candidate_bpm / 60.0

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

        # Project RGB phasors onto this ROI's green phase for sign-consistent chromaticity vector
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

    cand_bpm = float(strict_res["bpm"])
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

    cand_bpm = float(strict_res["bpm"])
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

    cand_bpm = float(strict_res["bpm"])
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
