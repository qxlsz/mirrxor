"""Capture Gates CG1-CG6 (verbatim & fairness-calibrated) and baseline pipelines.

Implements the exact locked formulas from ``experiments/screen_glow_gate/README.md``
strictly in pure Python 3 stdlib.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from .dsp import (
    N_FRAMES,
    cardiac_band_corr_and_peak,
    cardiac_band_var_from_power,
    chrom_trace,
    common_mode_ratio,
    detect_awb_step,
    estimate_hr_and_snr,
    g_minus_r_trace,
    hf_noise_std_pair,
    pos_trace,
    rfft_pair_2048,
    rfft_power_pair_2048,
)


def _median(vals: Sequence[float]) -> float:
    s = sorted(vals)
    m = len(s)
    mid = m >> 1
    if m & 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def _log_series(arr: Sequence[float]) -> list[float]:
    return [math.log(v if v > 1.0 else 1.0) for v in arr]


def _pool_rgb(
    rois_rgb: Sequence[Tuple[Sequence[float], Sequence[float], Sequence[float]]],
    active_indices: Sequence[int],
) -> Tuple[list[float], list[float], list[float]]:
    n = len(rois_rgb[0][0])
    inv_k = 1.0 / len(active_indices)
    out_r = [0.0] * n
    out_g = [0.0] * n
    out_b = [0.0] * n
    for idx in active_indices:
        rr, gg, bb = rois_rgb[idx]
        for t in range(n):
            out_r[t] += rr[t] * inv_k
            out_g[t] += gg[t] * inv_k
            out_b[t] += bb[t] * inv_k
    return out_r, out_g, out_b


@dataclass(frozen=True)
class WindowObservables:
    mu_r: Tuple[float, float, float]
    mu_g: Tuple[float, float, float]
    mu_b: Tuple[float, float, float]
    y_roi: Tuple[float, float, float]
    mu_min: Tuple[float, float, float]
    y_face: float
    y_bg: float
    f_clip: Tuple[float, float, float]
    sigma_hf_g: Tuple[float, float, float]
    sigma_hf_b: Tuple[float, float, float]
    rho_b: float
    c_rg: float
    c_bg: float
    e_bg_cardiac: float
    r_skin_bg: float
    f_peak_bg_bpm: float
    f_peak_skin_bpm: float
    kappa_bg: float
    e_skin_cardiac: float
    delta_c_lr_static: float
    delta_c_lr_dyn: float
    awb_step_raw: bool
    awb_step_masked: bool
    common_raw: float
    common_masked: float
    # Cached HR/SNR on active masked POS & raw POS/CHROM to avoid duplicate FFTs
    active_pos_bpm: float
    active_pos_snr: float
    active_tier1_bpm: float
    active_tier1_snr: float
    raw_pos_bpm: float
    raw_pos_snr: float
    raw_chrom_bpm: float
    raw_chrom_snr: float


@dataclass(frozen=True)
class CGResult:
    method: str
    accepted: bool
    bpm: Optional[float]
    snr_db: float
    reasons: Tuple[str, ...]
    adaptive_mode: str = "standard_pos"
    dropped_forehead: bool = False
    ux_advisories: Tuple[str, ...] = field(default_factory=tuple)


def extract_observables(trial) -> WindowObservables:
    """Compute all zero-ML in-memory CG1-CG6 observables for a synthetic trial."""
    rois = trial.rois_masked
    mu_r_l = []
    mu_g_l = []
    mu_b_l = []
    y_l = []
    mmin_l = []
    f_clip_l = []
    shf_g_l = []
    shf_b_l = []
    c_rg_l = []
    c_bg_l = []

    log_rg_rois = []
    log_bg_rois = []

    for r in range(3):
        rr, gg, bb = rois[r]
        mr = _median(rr)
        mg = _median(gg)
        mb = _median(bb)
        mu_r_l.append(mr)
        mu_g_l.append(mg)
        mu_b_l.append(mb)
        y_l.append(0.299 * mr + 0.587 * mg + 0.114 * mb)
        mmin_l.append(min(mr, mg, mb))
        f_clip_l.append(_median(trial.f_clip[r]))

        lr = _log_series(rr)
        lg = _log_series(gg)
        lb = _log_series(bb)
        sg_hf, sb_hf = hf_noise_std_pair(lg, lb)
        shf_g_l.append(sg_hf)
        shf_b_l.append(sb_hf)
        c_rg_l.append(math.log(max(mr, 1.0) / max(mg, 1.0)))
        c_bg_l.append(math.log(max(mb, 1.0) / max(mg, 1.0)))

        log_rg_rois.append([lr[t] - lg[t] for t in range(N_FRAMES)])
        log_bg_rois.append([lb[t] - lg[t] for t in range(N_FRAMES)])

    rho_b = _median([shf_b_l[r] / max(shf_g_l[r], 1e-5) for r in range(3)])
    y_face = _median(y_l)

    bg_luma_vals = []
    bg_log_rg = []
    bg_log_bg = []
    for k in range(2):
        br, bg, bb = trial.bg_patches[k]
        bg_luma_vals.append(_median([0.299 * br[t] + 0.587 * bg[t] + 0.114 * bb[t] for t in range(N_FRAMES)]))
        lr = _log_series(br)
        lg = _log_series(bg)
        lb = _log_series(bb)
        bg_log_rg.append([lr[t] - lg[t] for t in range(N_FRAMES)])
        bg_log_bg.append([lb[t] - lg[t] for t in range(N_FRAMES)])
    y_bg = _median(bg_luma_vals)

    # Active skin ROIs for pooled chromaticity (drop forehead if heavy forehead-only clip)
    active = (1, 2) if (f_clip_l[0] > 0.35 and f_clip_l[1] <= 0.20 and f_clip_l[2] <= 0.20) else (0, 1, 2)
    unclipped = (f_clip_l[0] == 0.0 and f_clip_l[1] == 0.0 and f_clip_l[2] == 0.0 and active == (0, 1, 2))
    skin_pr, skin_pg, skin_pb = _pool_rgb(rois, active)
    slr = _log_series(skin_pr)
    slg = _log_series(skin_pg)
    slb = _log_series(skin_pb)
    skin_u_rg = [slr[t] - slg[t] for t in range(N_FRAMES)]
    skin_u_bg = [slb[t] - slg[t] for t in range(N_FRAMES)]

    s_rg_spec, s_bg_spec = rfft_pair_2048(skin_u_rg, skin_u_bg, apply_hann=True)

    # Compute pooled active POS & Tier-1 (POS + G-R) once
    active_pos = pos_trace(skin_pr, skin_pg, skin_pb)
    active_pos_bpm, active_pos_snr = estimate_hr_and_snr(active_pos)

    c_rg_med = _median(c_rg_l)
    c_bg_med = _median(c_bg_l)
    need_tier1 = (0.45 < c_rg_med <= 0.85) or (c_bg_med < -0.55) or (rho_b > 2.5)
    if need_tier1:
        active_gr = g_minus_r_trace(skin_pr, skin_pg)
        active_t1_bpm, active_t1_snr = estimate_hr_and_snr(active_pos, extra_trace=active_gr)
    else:
        active_t1_bpm, active_t1_snr = active_pos_bpm, active_pos_snr

    # Raw unmasked POS & CHROM computed once for baselines (reuse active_pos when unclipped)
    if unclipped:
        raw_pr, raw_pg, raw_pb = skin_pr, skin_pg, skin_pb
        raw_pos_bpm, raw_pos_snr = active_pos_bpm, active_pos_snr
    else:
        raw_pr, raw_pg, raw_pb = _pool_rgb(trial.rois_raw, (0, 1, 2))
        raw_pos_bpm, raw_pos_snr = estimate_hr_and_snr(pos_trace(raw_pr, raw_pg, raw_pb))
    raw_chrom_bpm, raw_chrom_snr = estimate_hr_and_snr(chrom_trace(raw_pr, raw_pg, raw_pb))

    # Background cardiac-band chromaticity RMS, correlation with skin, and peak match
    e_bg_max = 0.0
    r_skin_bg_max = 0.0
    best_bg_peak_bpm = 0.0
    best_bg_kappa = 0.0
    skin_rms_rg = 0.0
    skin_rms_bg = 0.0

    for k in range(2):
        b_rg_spec, b_bg_spec = rfft_pair_2048(bg_log_rg[k], bg_log_bg[k], apply_hann=True)
        sr_rg, br_rg, corr_rg, pk_rg, kap_rg = cardiac_band_corr_and_peak(s_rg_spec, b_rg_spec)
        sr_bg, br_bg, corr_bg, pk_bg, kap_bg = cardiac_band_corr_and_peak(s_bg_spec, b_bg_spec)
        skin_rms_rg = sr_rg
        skin_rms_bg = sr_bg
        e_bg_k = math.sqrt(br_rg * br_rg + br_bg * br_bg)
        if e_bg_k > e_bg_max:
            e_bg_max = e_bg_k
            if br_rg >= br_bg:
                best_bg_peak_bpm = pk_rg
                best_bg_kappa = kap_rg
            else:
                best_bg_peak_bpm = pk_bg
                best_bg_kappa = kap_bg
        if corr_rg > r_skin_bg_max:
            r_skin_bg_max = corr_rg
        if corr_bg > r_skin_bg_max:
            r_skin_bg_max = corr_bg

    e_skin_cardiac = max(skin_rms_rg, skin_rms_bg)

    # CG5: Left cheek (ROI 1) vs Right cheek (ROI 2) spatial chromaticity divergence
    diff_rg = [log_rg_rois[1][t] - log_rg_rois[2][t] for t in range(N_FRAMES)]
    diff_bg = [log_bg_rois[1][t] - log_bg_rois[2][t] for t in range(N_FRAMES)]
    delta_c_lr_static = max(abs(_median(diff_rg)), abs(_median(diff_bg)))
    p_drg, p_dbg = rfft_power_pair_2048(diff_rg, diff_bg, apply_hann=True)
    delta_c_lr_dyn = math.sqrt(
        max(cardiac_band_var_from_power(p_drg) + cardiac_band_var_from_power(p_dbg), 0.0)
    )

    awb_raw = detect_awb_step(trial.rois_raw)
    awb_masked = awb_raw if (f_clip_l[0] == 0.0 and f_clip_l[1] == 0.0 and f_clip_l[2] == 0.0) else detect_awb_step(rois)
    comm_raw = common_mode_ratio(trial.rois_raw)
    comm_masked = comm_raw if (f_clip_l[0] == 0.0 and f_clip_l[1] == 0.0 and f_clip_l[2] == 0.0) else common_mode_ratio(rois)

    return WindowObservables(
        mu_r=(mu_r_l[0], mu_r_l[1], mu_r_l[2]),
        mu_g=(mu_g_l[0], mu_g_l[1], mu_g_l[2]),
        mu_b=(mu_b_l[0], mu_b_l[1], mu_b_l[2]),
        y_roi=(y_l[0], y_l[1], y_l[2]),
        mu_min=(mmin_l[0], mmin_l[1], mmin_l[2]),
        y_face=y_face,
        y_bg=y_bg,
        f_clip=(f_clip_l[0], f_clip_l[1], f_clip_l[2]),
        sigma_hf_g=(shf_g_l[0], shf_g_l[1], shf_g_l[2]),
        sigma_hf_b=(shf_b_l[0], shf_b_l[1], shf_b_l[2]),
        rho_b=rho_b,
        c_rg=c_rg_med,
        c_bg=c_bg_med,
        e_bg_cardiac=e_bg_max,
        r_skin_bg=r_skin_bg_max,
        f_peak_bg_bpm=best_bg_peak_bpm,
        f_peak_skin_bpm=active_pos_bpm,
        kappa_bg=best_bg_kappa,
        e_skin_cardiac=e_skin_cardiac,
        delta_c_lr_static=delta_c_lr_static,
        delta_c_lr_dyn=delta_c_lr_dyn,
        awb_step_raw=awb_raw,
        awb_step_masked=awb_masked,
        common_raw=comm_raw,
        common_masked=comm_masked,
        active_pos_bpm=active_pos_bpm,
        active_pos_snr=active_pos_snr,
        active_tier1_bpm=active_t1_bpm,
        active_tier1_snr=active_t1_snr,
        raw_pos_bpm=raw_pos_bpm,
        raw_pos_snr=raw_pos_snr,
        raw_chrom_bpm=raw_chrom_bpm,
        raw_chrom_snr=raw_chrom_snr,
    )


def evaluate_baseline(trial, method: str, obs: Optional[WindowObservables] = None) -> CGResult:
    """Evaluate unguarded_chrom, unguarded_pos, or awb_step_only_pos."""
    if obs is None:
        obs = extract_observables(trial)
    if method == "unguarded_chrom":
        return CGResult(method=method, accepted=True, bpm=obs.raw_chrom_bpm, snr_db=obs.raw_chrom_snr, reasons=())
    if method == "unguarded_pos":
        return CGResult(method=method, accepted=True, bpm=obs.raw_pos_bpm, snr_db=obs.raw_pos_snr, reasons=())
    if method == "awb_step_only_pos":
        reasons: List[str] = []
        if obs.awb_step_raw:
            reasons.append("awb_step")
        if obs.common_raw < 0.45 or obs.common_raw > 0.90:
            reasons.append("spatial_correlation")
        if reasons:
            return CGResult(method=method, accepted=False, bpm=None, snr_db=obs.raw_pos_snr, reasons=tuple(reasons))
        return CGResult(method=method, accepted=True, bpm=obs.raw_pos_bpm, snr_db=obs.raw_pos_snr, reasons=())
    raise ValueError(f"Unknown baseline method: {method}")


def _evaluate_cg(trial, calibrated: bool, obs: Optional[WindowObservables] = None) -> CGResult:
    if obs is None:
        obs = extract_observables(trial)

    reasons: List[str] = []
    ux: List[str] = []
    method_name = "cg_calibrated" if calibrated else "cg_verbatim"

    # Legacy AWB step guard on masked ROIs
    if obs.awb_step_masked:
        reasons.append("awb_step")

    # CG1: Low-light / quantization floor
    if not calibrated:
        cg1_hits = sum(
            1
            for r in range(3)
            if (obs.y_roi[r] < 45.0 or obs.mu_g[r] < 40.0 or obs.mu_min[r] < 18.0)
        )
        if cg1_hits >= 2:
            reasons.append("low_light")
    else:
        hard_hits = sum(
            1
            for r in range(3)
            if (obs.y_roi[r] < 26.0 or obs.mu_g[r] < 22.0 or obs.mu_min[r] < 10.0)
        )
        joint_hits = sum(
            1
            for r in range(3)
            if (
                (obs.y_roi[r] < 50.0 or obs.mu_g[r] < 44.0 or obs.mu_min[r] < 20.0)
                and obs.sigma_hf_g[r] > 0.0028
            )
        )
        if hard_hits >= 2 or joint_hits >= 2:
            reasons.append("low_light")

    # CG2: Specular highlight clipping (mask -> drop forehead -> abstain)
    clip_hits = sum(1 for r in range(3) if obs.f_clip[r] > 0.20)
    dropped_forehead = False
    if clip_hits >= 2:
        reasons.append("specular_clip")
    elif obs.f_clip[0] > 0.35:
        dropped_forehead = True

    # CG3: Spectral tilt & blue-channel starvation (2-tier: adapt -> abstain)
    tier2_spectral = (
        obs.c_rg > 0.85
        or obs.c_rg < -0.10
        or obs.c_bg > 0.30
        or obs.c_bg < -1.10
    )
    if calibrated and _median(obs.sigma_hf_g) > 0.0055:
        tier2_spectral = True

    tier1_warm_adapt = (not tier2_spectral) and (
        (0.45 < obs.c_rg <= 0.85) or (obs.c_bg < -0.55) or (obs.rho_b > 2.5)
    )
    if tier2_spectral:
        reasons.append("spectral_tilt")

    # CG4: Continuous monitor-glow chromatic drift
    if not calibrated:
        bg_hit = obs.e_bg_cardiac > 0.0035 and (
            obs.r_skin_bg > 0.35
            or abs(obs.f_peak_bg_bpm - obs.f_peak_skin_bpm) <= 3.0
        )
        skin_ceiling_hit = obs.e_skin_cardiac > 0.015
        if bg_hit or skin_ceiling_hit:
            reasons.append("monitor_glow")
    else:
        bg_hit = obs.e_bg_cardiac > 0.0028 and (
            obs.r_skin_bg > 0.30
            or (
                abs(obs.f_peak_bg_bpm - obs.f_peak_skin_bpm) <= 3.0
                and obs.kappa_bg >= 0.18
            )
        )
        skin_ceiling_hit = obs.e_skin_cardiac > 0.015
        cheek_glare_hit = (
            max(obs.f_clip[1], obs.f_clip[2]) > 0.10
            and obs.e_skin_cardiac > 0.0085
        )
        if bg_hit or skin_ceiling_hit or cheek_glare_hit:
            reasons.append("monitor_glow")

    # CG5: Split-screen spatial color gradient
    if obs.delta_c_lr_static > 0.25 or obs.delta_c_lr_dyn > 0.0040:
        reasons.append("spatial_lighting_gradient")

    # CG6: Dark-room screen fill UX policy (non-blocking)
    face_floor = 28.0 if calibrated else 45.0
    front_lit_dark = (
        obs.y_face >= face_floor
        and obs.y_bg < 25.0
        and (obs.y_face / max(obs.y_bg, 1.0)) > 2.5
    )
    if front_lit_dark or "low_light" in reasons or "monitor_glow" in reasons:
        ux.append("recommend_light_theme")
        ux.append("keep_screen_static")
    if tier1_warm_adapt or ("spectral_tilt" in reasons and obs.c_rg > 0.45):
        ux.append("pause_night_shift")
    if "specular_clip" in reasons or dropped_forehead:
        ux.append("reduce_glare")

    if tier1_warm_adapt:
        bpm = obs.active_tier1_bpm
        snr = obs.active_tier1_snr
        adaptive_mode = "cg3_tier1_pos_plus_gr"
    else:
        bpm = obs.active_pos_bpm
        snr = obs.active_pos_snr
        adaptive_mode = "standard_pos"

    if reasons:
        return CGResult(
            method=method_name,
            accepted=False,
            bpm=None,
            snr_db=snr,
            reasons=tuple(reasons),
            adaptive_mode=adaptive_mode,
            dropped_forehead=dropped_forehead,
            ux_advisories=tuple(ux),
        )
    return CGResult(
        method=method_name,
        accepted=True,
        bpm=bpm,
        snr_db=snr,
        reasons=(),
        adaptive_mode=adaptive_mode,
        dropped_forehead=dropped_forehead,
        ux_advisories=tuple(ux),
    )


def evaluate_cg_verbatim(trial, obs: Optional[WindowObservables] = None) -> CGResult:
    """Evaluate exact ee6c68f §10.1 verbatim CG1-CG6 policy."""
    return _evaluate_cg(trial, calibrated=False, obs=obs)


def evaluate_cg_calibrated(trial, obs: Optional[WindowObservables] = None) -> CGResult:
    """Evaluate fairness- & physics-calibrated CG1-CG6 policy."""
    return _evaluate_cg(trial, calibrated=True, obs=obs)
