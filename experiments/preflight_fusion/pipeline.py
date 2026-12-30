"""Ordered 3-Stage Composite Preflight Fusion Pipeline, Naive Parallel AND, Legacy POS, & Ablations.

Pure Python 3 standard library only. Faithfully combines the locked thresholds
and formulas of:
  - Stage 1a: Screen-glow & low-CRI Capture Gates CG1-CG6 + detect_awb_step (2746812)
  - Stage 1b: Row-aligned LED PWM Flicker Veto Rules V1-V4, UNIFIED_FLOOR_CONFIG (923f375)
  - Stage 2:  Microphone-free Jaw-Kinematics Spectral Veto P0 + Upper-Forehead Fallback P1 (1b43878)
  - Stage 3:  Label-free 7-tile Soft Quality Weighting + LOO Spatial Consensus (9683594)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from operator import mul
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .dsp import (
    BPM_BINS,
    BPM_MAX_INT,
    BPM_MIN_INT,
    FS,
    GRID,
    HALF_FRAMES,
    N_FFT_FULL,
    N_FRAMES,
    NTSC_BEAT_BINS,
    FlickerSpectralBasis,
    analyze_kinematic_spectrum,
    apply_interp_table,
    bandpass_cardiac,
    boxcar3x2_decimate3,
    build_interp_table,
    cardiac_band_corr_and_peak,
    cardiac_band_var_from_power,
    chrom_and_s12_coherence,
    common_mode_ratio,
    detect_awb_step,
    g_minus_r_rgb,
    hf_noise_std_pair,
    linear_detrend,
    local_alias_collision,
    median_fast,
    percentile,
    pos_rgb,
    reflect_boxcar,
    rfft_pair_2048,
    rfft_power,
    rfft_power_pair_2048,
    rms,
    snr_at_bpm,
    spectral_metrics_with_power,
    standardize,
    std_pop,
    winsorize_mad,
)
from .simulator import CompoundTrial, PatchHygiene, TileRGB

# Exact VFR danger bands from 923f375 / 373f075 §1.3
VFR_DANGER_BANDS: Tuple[Tuple[float, float], ...] = (
    (24.250, 24.825), (25.175, 25.750),
    (19.400, 19.860), (20.140, 20.600),
    (14.386, 14.714),
    (29.250, 29.825), (30.175, 30.750),
    (23.400, 23.860), (24.140, 24.600),
    (19.500, 19.883), (20.117, 20.500),
    (14.625, 14.912), (15.088, 15.375),
    (29.400, 29.860), (30.140, 30.600),
    (24.500, 24.883), (25.117, 25.500),
    (14.700, 14.930), (15.070, 15.300),
    (29.500, 29.883), (30.117, 30.500),
    (25.286, 25.614), (25.814, 26.143),
    (19.667, 19.922), (20.078, 20.333),
    (14.750, 14.942),
    (28.143, 28.471), (28.671, 29.000),
    (24.625, 24.913), (25.087, 25.375),
    (19.700, 19.930), (20.070, 20.300),
    (29.625, 29.913), (30.087, 30.375),
    (23.700, 23.930), (24.070, 24.300),
    (19.750, 19.942), (20.058, 20.250),
    (29.700, 29.930), (30.070, 30.300),
    (24.750, 24.942), (25.058, 25.250),
    (19.800, 19.953), (20.047, 20.200),
    (23.826, 24.150),
)

# Locked Stage-3 thresholds (9683594)
SNR_DB_GATE: float = -2.5
HALF_AGREE_GATE: float = 0.12
BPM_EDGE_LO: float = 45.0
BPM_EDGE_HI: float = 175.0
LOO_SNR_DB_GATE: float = -4.5
LOO_TILE_MASS_MIN: float = 0.14
LOO_MIN_SUPPORT_TILES: int = 2

METHODS: Tuple[str, ...] = (
    "legacy_3roi_pos",
    "naive_parallel_and",
    "ordered_composite",
    "ablation_no_flicker",
    "ablation_no_cg",
    "ablation_no_jaw_p0p1",
    "ablation_no_soft_7tile",
    "ablation_p1_bypass_bug",
)

V2_METHODS: Tuple[str, ...] = (
    "legacy_3roi_pos",
    "naive_parallel_and",
    "v1_ordered_composite",
    "v2_seam1_only",
    "v2_seam2_only",
    "v2_seam_fixed",
)

# Locked Seam-2 CG5 1-tile isolation threshold (sqrt(2) * 0.0040 ~ 0.00566)
CG5_TILE_DYN_THR: float = 0.0055
CG5_STATIC_THR: float = 0.25
CG5_DYN_THR: float = 0.0040


@dataclass(frozen=True)
class PipelineDecision:
    method: str
    accepted: bool
    bpm: Optional[float]
    mode: str  # "full_7tile", "upper_forehead_fallback", "cheek_4tile", "legacy_3roi", "vetoed"
    stage_failed: Optional[str]  # None, "stage1_cg", "stage1_flicker", "stage2_jaw", "stage3_multi_roi", "parallel_and"
    reasons: Tuple[str, ...] = field(default_factory=tuple)
    ux_advisories: Tuple[str, ...] = field(default_factory=tuple)
    p1_used: bool = False
    diagnostics: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Helpers: Coarse 3-ROI pooling, Resampling, Weight capping
# ---------------------------------------------------------------------------

def _resample_tile(table: Sequence[Tuple[int, int, float]], tile: TileRGB) -> TileRGB:
    return (
        apply_interp_table(table, tile[0]),
        apply_interp_table(table, tile[1]),
        apply_interp_table(table, tile[2]),
    )


def _luma(r: Sequence[float], g: Sequence[float], b: Sequence[float]) -> List[float]:
    return [0.299 * r[i] + 0.587 * g[i] + 0.114 * b[i] for i in range(len(r))]


def _pool_tiles(tiles: Sequence[TileRGB], indices: Sequence[int]) -> TileRGB:
    n = len(tiles[0][0])
    inv_k = 1.0 / float(len(indices))
    out_r = [0.0] * n
    out_g = [0.0] * n
    out_b = [0.0] * n
    for idx in indices:
        rr, gg, bb = tiles[idx]
        for i in range(n):
            out_r[i] += rr[i] * inv_k
            out_g[i] += gg[i] * inv_k
            out_b[i] += bb[i] * inv_k
    return out_r, out_g, out_b


def _coarse_3roi(tiles: Sequence[TileRGB]) -> Tuple[TileRGB, TileRGB, TileRGB]:
    """Aggregate 7 sub-tiles into 3 coarse ROIs: Forehead (0,1,2), L Cheek (3,4), R Cheek (5,6)."""
    return (
        _pool_tiles(tiles, (0, 1, 2)),
        _pool_tiles(tiles, (3, 4)),
        _pool_tiles(tiles, (5, 6)),
    )


def _coarse_f_clip(tile_f_clip: Sequence[Sequence[float]]) -> Tuple[float, float, float]:
    fh = (median_fast(tile_f_clip[0]) + median_fast(tile_f_clip[1]) + median_fast(tile_f_clip[2])) / 3.0
    lc = 0.5 * (median_fast(tile_f_clip[3]) + median_fast(tile_f_clip[4]))
    rc = 0.5 * (median_fast(tile_f_clip[5]) + median_fast(tile_f_clip[6]))
    return fh, lc, rc


def _cap_and_normalize(raw_w: Sequence[float], w_max: float) -> List[float]:
    k = len(raw_w)
    if k == 0:
        return []
    tot = sum(raw_w)
    if tot <= 1e-18:
        return [1.0 / k] * k
    w = [max(0.0, v) / tot for v in raw_w]
    capped = [False] * k
    for _ in range(k):
        overflow = False
        fixed = 0.0
        free = 0.0
        for i in range(k):
            if capped[i]:
                fixed += w[i]
            elif w[i] > w_max:
                w[i] = w_max
                capped[i] = True
                fixed += w_max
                overflow = True
            else:
                free += w[i]
        if not overflow:
            break
        rem = max(0.0, 1.0 - fixed)
        if free > 1e-18:
            sc = rem / free
            for i in range(k):
                if not capped[i]:
                    w[i] *= sc
        else:
            n_free = sum(1 for c in capped if not c)
            if n_free > 0:
                fill = rem / n_free
                for i in range(k):
                    if not capped[i]:
                        w[i] = fill
            break
    s = sum(w)
    return [v / s for v in w] if s > 1e-18 else [1.0 / k] * k


# ---------------------------------------------------------------------------
# Stage 1a: Screen-Glow & Low-CRI Capture Gates CG1-CG6 (2746812)
# ---------------------------------------------------------------------------

@dataclass
class CGObservables:
    mu_g: Tuple[float, float, float]
    y_roi: Tuple[float, float, float]
    mu_min: Tuple[float, float, float]
    y_face: float
    y_bg: float
    f_clip: Tuple[float, float, float]
    sigma_hf_g: Tuple[float, float, float]
    rho_b: float
    c_rg: float
    c_bg: float
    e_bg_cardiac: float
    r_skin_bg: float
    f_peak_bg_bpm: float
    kappa_bg: float
    e_skin_cardiac: float
    delta_c_lr_static: float
    delta_c_lr_dyn: float
    delta_c_lr_static_rg: float
    delta_c_lr_dyn_rg: float
    blue_starved: bool
    awb_step_masked: bool
    pre_reasons: Tuple[str, ...]
    tier1_warm: bool
    dropped_forehead: bool
    ux_advisories: Tuple[str, ...]


@dataclass(frozen=True)
class CG5V2Assessment:
    blue_starved: bool
    eff_static: float
    eff_dyn: float
    coarse_hit: bool
    localized_1tile_geometry: bool
    min_pair_dyn: float
    min_pair_static: float
    n_div_dyn: int
    n_div_static: int


def _log_series(arr: Sequence[float]) -> List[float]:
    return [math.log(v if v > 1.0 else 1.0) for v in arr]


def compute_cg_observables(
    coarse_masked: Tuple[TileRGB, TileRGB, TileRGB],
    f_clip_3: Tuple[float, float, float],
    bg_l2_r2: Tuple[TileRGB, TileRGB],
) -> CGObservables:
    """Compute exact fairness-calibrated CG1-CG6 observables (2746812)."""
    mu_g_l: List[float] = []
    y_l: List[float] = []
    mmin_l: List[float] = []
    shf_g_l: List[float] = []
    shf_b_l: List[float] = []
    c_rg_l: List[float] = []
    c_bg_l: List[float] = []
    log_rg_rois: List[List[float]] = []
    log_bg_rois: List[List[float]] = []

    for r in range(3):
        rr, gg, bb = coarse_masked[r]
        mr, mg, mb = median_fast(rr), median_fast(gg), median_fast(bb)
        mu_g_l.append(mg)
        y_l.append(0.299 * mr + 0.587 * mg + 0.114 * mb)
        mmin_l.append(min(mr, mg, mb))
        lr, lg, lb = _log_series(rr), _log_series(gg), _log_series(bb)
        sg_hf, sb_hf = hf_noise_std_pair(lg, lb)
        shf_g_l.append(sg_hf)
        shf_b_l.append(sb_hf)
        c_rg_l.append(math.log(max(mr, 1.0) / max(mg, 1.0)))
        c_bg_l.append(math.log(max(mb, 1.0) / max(mg, 1.0)))
        log_rg_rois.append([lr[t] - lg[t] for t in range(N_FRAMES)])
        log_bg_rois.append([lb[t] - lg[t] for t in range(N_FRAMES)])

    rho_b = median_fast([shf_b_l[r] / max(shf_g_l[r], 1e-5) for r in range(3)])
    y_face = median_fast(y_l)
    c_rg_med = median_fast(c_rg_l)
    c_bg_med = median_fast(c_bg_l)

    bg_y_vals = []
    bg_log_rg = []
    bg_log_bg = []
    for k in range(2):
        br, bg, bb = bg_l2_r2[k]
        bg_y_vals.append(median_fast(_luma(br, bg, bb)))
        lr, lg, lb = _log_series(br), _log_series(bg), _log_series(bb)
        bg_log_rg.append([lr[t] - lg[t] for t in range(N_FRAMES)])
        bg_log_bg.append([lb[t] - lg[t] for t in range(N_FRAMES)])
    y_bg = median_fast(bg_y_vals)

    active = (1, 2) if (f_clip_3[0] > 0.35 and f_clip_3[1] <= 0.20 and f_clip_3[2] <= 0.20) else (0, 1, 2)
    skin_pr, skin_pg, skin_pb = _pool_tiles(coarse_masked, active)
    slr, slg, slb = _log_series(skin_pr), _log_series(skin_pg), _log_series(skin_pb)
    skin_u_rg = [slr[t] - slg[t] for t in range(N_FRAMES)]
    skin_u_bg = [slb[t] - slg[t] for t in range(N_FRAMES)]
    s_rg_spec, s_bg_spec = rfft_pair_2048(skin_u_rg, skin_u_bg, apply_hann=True)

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
        skin_rms_rg, skin_rms_bg = sr_rg, sr_bg
        e_bg_k = math.sqrt(br_rg * br_rg + br_bg * br_bg)
        if e_bg_k > e_bg_max:
            e_bg_max = e_bg_k
            if br_rg >= br_bg:
                best_bg_peak_bpm, best_bg_kappa = pk_rg, kap_rg
            else:
                best_bg_peak_bpm, best_bg_kappa = pk_bg, kap_bg
        if corr_rg > r_skin_bg_max:
            r_skin_bg_max = corr_rg
        if corr_bg > r_skin_bg_max:
            r_skin_bg_max = corr_bg

    e_skin_cardiac = max(skin_rms_rg, skin_rms_bg)

    # CG5: Left cheek vs Right cheek spatial chromaticity divergence
    diff_rg = [log_rg_rois[1][t] - log_rg_rois[2][t] for t in range(N_FRAMES)]
    diff_bg = [log_bg_rois[1][t] - log_bg_rois[2][t] for t in range(N_FRAMES)]
    delta_c_lr_static_rg = abs(median_fast(diff_rg))
    delta_c_lr_static = max(delta_c_lr_static_rg, abs(median_fast(diff_bg)))
    p_drg, p_dbg = rfft_power_pair_2048(diff_rg, diff_bg, apply_hann=True)
    var_drg = max(cardiac_band_var_from_power(p_drg), 0.0)
    var_dbg = max(cardiac_band_var_from_power(p_dbg), 0.0)
    delta_c_lr_dyn_rg = math.sqrt(var_drg)
    delta_c_lr_dyn = math.sqrt(var_drg + var_dbg)
    blue_starved = (rho_b > 2.5) or (c_bg_med < -0.55)

    awb_step_masked = detect_awb_step(coarse_masked)

    # Evaluate calibrated CG1-CG6 pre-candidate gates
    reasons: List[str] = []
    ux: List[str] = []

    if awb_step_masked:
        reasons.append("awb_step")

    # CG1 calibrated
    hard_hits = sum(1 for r in range(3) if (y_l[r] < 26.0 or mu_g_l[r] < 22.0 or mmin_l[r] < 10.0))
    joint_hits = sum(
        1 for r in range(3)
        if ((y_l[r] < 50.0 or mu_g_l[r] < 44.0 or mmin_l[r] < 20.0) and shf_g_l[r] > 0.0028)
    )
    if hard_hits >= 2 or joint_hits >= 2:
        reasons.append("low_light")

    # CG2
    clip_hits = sum(1 for r in range(3) if f_clip_3[r] > 0.20)
    dropped_forehead = False
    if clip_hits >= 2:
        reasons.append("specular_clip")
    elif f_clip_3[0] > 0.35:
        dropped_forehead = True

    # CG3
    tier2_spectral = (
        c_rg_med > 0.85 or c_rg_med < -0.10 or c_bg_med > 0.30 or c_bg_med < -1.10
        or median_fast(shf_g_l) > 0.0055
    )
    tier1_warm = (not tier2_spectral) and (
        (0.45 < c_rg_med <= 0.85) or (c_bg_med < -0.55) or (rho_b > 2.5)
    )
    if tier2_spectral:
        reasons.append("spectral_tilt")

    # CG4 pre-candidate (correlation + skin ceiling + cheek glare; peak-match checked post-Stage-3)
    bg_corr_hit = e_bg_max > 0.0028 and r_skin_bg_max > 0.30
    skin_ceil_hit = e_skin_cardiac > 0.015
    cheek_glare_hit = max(f_clip_3[1], f_clip_3[2]) > 0.10 and e_skin_cardiac > 0.0085
    if bg_corr_hit or skin_ceil_hit or cheek_glare_hit:
        reasons.append("monitor_glow")

    # CG5
    if delta_c_lr_static > 0.25 or delta_c_lr_dyn > 0.0040:
        reasons.append("spatial_lighting_gradient")

    # CG6 UX advisories (non-blocking)
    front_lit_dark = y_face >= 28.0 and y_bg < 25.0 and (y_face / max(y_bg, 1.0)) > 2.5
    if front_lit_dark or "low_light" in reasons or "monitor_glow" in reasons:
        ux.extend(("recommend_light_theme", "keep_screen_static"))
    if tier1_warm or ("spectral_tilt" in reasons and c_rg_med > 0.45):
        ux.append("pause_night_shift")
    if "specular_clip" in reasons or dropped_forehead:
        ux.append("reduce_glare")

    return CGObservables(
        mu_g=(mu_g_l[0], mu_g_l[1], mu_g_l[2]),
        y_roi=(y_l[0], y_l[1], y_l[2]),
        mu_min=(mmin_l[0], mmin_l[1], mmin_l[2]),
        y_face=y_face,
        y_bg=y_bg,
        f_clip=f_clip_3,
        sigma_hf_g=(shf_g_l[0], shf_g_l[1], shf_g_l[2]),
        rho_b=rho_b,
        c_rg=c_rg_med,
        c_bg=c_bg_med,
        e_bg_cardiac=e_bg_max,
        r_skin_bg=r_skin_bg_max,
        f_peak_bg_bpm=best_bg_peak_bpm,
        kappa_bg=best_bg_kappa,
        e_skin_cardiac=e_skin_cardiac,
        delta_c_lr_static=delta_c_lr_static,
        delta_c_lr_dyn=delta_c_lr_dyn,
        delta_c_lr_static_rg=delta_c_lr_static_rg,
        delta_c_lr_dyn_rg=delta_c_lr_dyn_rg,
        blue_starved=blue_starved,
        awb_step_masked=awb_step_masked,
        pre_reasons=tuple(reasons),
        tier1_warm=tier1_warm,
        dropped_forehead=dropped_forehead,
        ux_advisories=tuple(ux),
    )


def _pair_chromatic_div(
    rg_a: Sequence[float],
    bg_a: Optional[Sequence[float]],
    rg_b: Sequence[float],
    bg_b: Optional[Sequence[float]],
    blue_starved: bool,
) -> Tuple[float, float]:
    """Compute effective (static, cardiac-band dynamic) chromaticity divergence between 2 regions."""
    drg = [rg_a[t] - rg_b[t] for t in range(N_FRAMES)]
    if blue_starved or bg_a is None or bg_b is None:
        stat = abs(median_fast(drg))
        p_rg = rfft_power(drg, N_FFT_FULL)
        dyn = math.sqrt(max(cardiac_band_var_from_power(p_rg), 0.0))
        return stat, dyn
    dbg = [bg_a[t] - bg_b[t] for t in range(N_FRAMES)]
    stat = max(abs(median_fast(drg)), abs(median_fast(dbg)))
    p_rg, p_bg = rfft_power_pair_2048(drg, dbg, apply_hann=True)
    dyn = math.sqrt(
        max(cardiac_band_var_from_power(p_rg) + cardiac_band_var_from_power(p_bg), 0.0)
    )
    return stat, dyn


def assess_cg5_v2(
    cg: CGObservables,
    tiles_masked: Sequence[TileRGB],
    coarse_masked: Tuple[TileRGB, TileRGB, TileRGB],
) -> CG5V2Assessment:
    """Seam-2 blue-free CG5 & 2x2 cross-cheek localized 1-tile isolation assessment."""
    blue_starved = cg.blue_starved
    eff_stat = cg.delta_c_lr_static_rg if blue_starved else cg.delta_c_lr_static
    eff_dyn = cg.delta_c_lr_dyn_rg if blue_starved else cg.delta_c_lr_dyn
    coarse_hit = (eff_stat > CG5_STATIC_THR) or (eff_dyn > CG5_DYN_THR)
    if not coarse_hit:
        return CG5V2Assessment(
            blue_starved=blue_starved,
            eff_static=eff_stat,
            eff_dyn=eff_dyn,
            coarse_hit=False,
            localized_1tile_geometry=False,
            min_pair_dyn=eff_dyn,
            min_pair_static=eff_stat,
            n_div_dyn=0,
            n_div_static=0,
        )

    # Extract log chromaticity for pooled forehead (ROI 0) and 4 cheek sub-tiles (3, 4, 5, 6)
    fh_r, fh_g, fh_b = coarse_masked[0]
    fh_lr, fh_lg = _log_series(fh_r), _log_series(fh_g)
    fh_rg = [fh_lr[t] - fh_lg[t] for t in range(N_FRAMES)]
    fh_bg: Optional[List[float]] = None
    if not blue_starved:
        fh_lb = _log_series(fh_b)
        fh_bg = [fh_lb[t] - fh_lg[t] for t in range(N_FRAMES)]

    ch_rg: Dict[int, List[float]] = {}
    ch_bg: Dict[int, Optional[List[float]]] = {}
    for k in (3, 4, 5, 6):
        rr, gg, bb = tiles_masked[k]
        lr, lg = _log_series(rr), _log_series(gg)
        ch_rg[k] = [lr[t] - lg[t] for t in range(N_FRAMES)]
        if not blue_starved:
            lb = _log_series(bb)
            ch_bg[k] = [lb[t] - lg[t] for t in range(N_FRAMES)]
        else:
            ch_bg[k] = None

    # 1. Cross-cheek 2x2 pairwise minimum divergence (L={3,4} vs R={5,6})
    min_pair_stat = float("inf")
    min_pair_dyn = float("inf")
    for li in (3, 4):
        for rj in (5, 6):
            st, dy = _pair_chromatic_div(ch_rg[li], ch_bg[li], ch_rg[rj], ch_bg[rj], blue_starved)
            if st < min_pair_stat:
                min_pair_stat = st
            if dy < min_pair_dyn:
                min_pair_dyn = dy

    # 2. Forehead-referenced cheek sub-tile outlier count
    n_div_dyn = 0
    n_div_static = 0
    for k in (3, 4, 5, 6):
        st, dy = _pair_chromatic_div(ch_rg[k], ch_bg[k], fh_rg, fh_bg, blue_starved)
        if dy > CG5_TILE_DYN_THR:
            n_div_dyn += 1
        if st > CG5_STATIC_THR:
            n_div_static += 1

    localized_1tile_geometry = (
        min_pair_dyn <= CG5_DYN_THR
        and min_pair_stat <= CG5_STATIC_THR
        and n_div_dyn <= 1
        and n_div_static <= 1
    )
    return CG5V2Assessment(
        blue_starved=blue_starved,
        eff_static=eff_stat,
        eff_dyn=eff_dyn,
        coarse_hit=True,
        localized_1tile_geometry=localized_1tile_geometry,
        min_pair_dyn=min_pair_dyn,
        min_pair_static=min_pair_stat,
        n_div_dyn=n_div_dyn,
        n_div_static=n_div_static,
    )


def check_cg4_peak_match(cg: CGObservables, bpm_hat: float) -> bool:
    """Post-candidate CG4 spectral peak-match verification (2746812)."""
    return (
        cg.e_bg_cardiac > 0.0028
        and abs(cg.f_peak_bg_bpm - bpm_hat) <= 3.0
        and cg.kappa_bg >= 0.18
    )


# ---------------------------------------------------------------------------
# Stage 1b: Flicker Veto Rules V1-V4 (923f375 UNIFIED_FLOOR_CONFIG)
# ---------------------------------------------------------------------------

def _check_patch_hygiene(sample: PatchHygiene, resampled_y: Sequence[float]) -> bool:
    if not (20.0 <= sample.median_y <= 235.0) or sample.clipped_frac >= 0.05:
        return False
    if sample.sobel_max_grad > 25.0 or sample.skin_frac > 0.05:
        return False
    if sample.valid_pixel_count < 256 or sample.valid_frame_frac < 0.85 or sample.temporal_mad >= 8.0:
        return False
    sm = reflect_boxcar(resampled_y, 7)
    diffs = [abs(sm[i + 1] - sm[i]) for i in range(len(sm) - 1)]
    return percentile(diffs, 95.0) < 3.0


def _in_vfr_danger(fps: float) -> bool:
    return any(lo <= fps <= hi for lo, hi in VFR_DANGER_BANDS)


def classify_vfr_danger(
    times: Sequence[float],
    bg_y_for_ntsc: Optional[Sequence[float]],
    basis: FlickerSpectralBasis,
) -> Tuple[bool, float]:
    """Rule V4 pre-resample VFR danger-zone classifier (923f375)."""
    dts = [times[i + 1] - times[i] for i in range(len(times) - 1) if times[i + 1] > times[i]]
    if not dts:
        return True, 0.0
    med_dt = median_fast(dts)
    measured_fps = 1.0 / med_dt if med_dt > 0.0 else 0.0
    iqr_ratio = (percentile(dts, 75.0) - percentile(dts, 25.0)) / med_dt if med_dt > 0.0 else 0.0

    sub_fps = []
    for s0 in (0.0, 5.0, 10.0, 15.0):
        sub = [
            times[i + 1] - times[i]
            for i in range(len(times) - 1)
            if s0 <= times[i] < s0 + 5.0 and times[i + 1] > times[i]
        ]
        if sub:
            ms = median_fast(sub)
            if ms > 0.0:
                sub_fps.append(1.0 / ms)

    band_hit = _in_vfr_danger(measured_fps) or any(_in_vfr_danger(f) for f in sub_fps)
    jitter_hit = iqr_ratio > 0.03
    ntsc_hit = False
    if abs(measured_fps - 29.970) < 0.02 and bg_y_for_ntsc is not None:
        p_low = basis.power600(bg_y_for_ntsc, NTSC_BEAT_BINS)
        vals = list(p_low.values())
        mp = median_fast(vals)
        if mp > 1e-18 and (max(vals) / mp) > 4.0:
            ntsc_hit = True
    return (band_hit or jitter_hit or ntsc_hit), measured_fps


def evaluate_flicker_rules_at_bpm(
    target_bpm: int,
    face_band_traces: Dict[int, List[float]],
    bg_res_rgb: Dict[str, TileRGB],
    bg_res_y: Dict[str, List[float]],
    valid_patches: Sequence[str],
    rs_resampled: Sequence[Sequence[float]],
    vfr_danger: bool,
    basis: FlickerSpectralBasis,
    rs_cache: Optional[Dict[int, Tuple[float, float]]] = None,
    bg_band_cache: Optional[Dict[int, Tuple[bool, bool, List[float], List[float], float]]] = None,
) -> Tuple[List[str], Dict[str, float]]:
    """Evaluate exact UNIFIED_FLOOR_CONFIG Rules V1, V2, V3 at ``target_bpm`` (923f375)."""
    v1_e_thr = 0.12 if vfr_danger else 0.18
    v1_snr_thr = 5.0 if vfr_danger else 8.0
    v1_rms_thr = 0.0010 if vfr_danger else 0.0015
    v2_msc_thr = 0.48 if vfr_danger else 0.62
    v2_rms_thr = 0.0010 if vfr_danger else 0.0015
    v3_snr_thr = 13.5 if vfr_danger else 16.0
    v3_rms_thr = 0.0010 if vfr_danger else 0.0015

    f1_bins = list(range(max(42, target_bpm - 3), min(180, target_bpm + 3) + 1))
    f2_bins = list(range(max(84, 2 * target_bpm - 4), min(360, 2 * target_bpm + 4) + 1))
    msc_bins = f1_bins + f2_bins

    v1_triggered = False
    v2_triggered = False
    max_v1_snr = 0.0
    max_v2_msc = 0.0

    for band_idx, (l_name, r_name) in ((1, ("L1", "R1")), (2, ("L2", "R2"))):
        if band_idx not in face_band_traces:
            continue
        if bg_band_cache is not None and band_idx in bg_band_cache:
            has_l, has_r, y_bg, p_bg, v2_rms = bg_band_cache[band_idx]
        else:
            has_l = l_name in valid_patches
            has_r = r_name in valid_patches
            if not (has_l or has_r):
                continue
            if has_l and has_r:
                br = [0.5 * (bg_res_rgb[l_name][0][i] + bg_res_rgb[r_name][0][i]) for i in range(N_FRAMES)]
                bg = [0.5 * (bg_res_rgb[l_name][1][i] + bg_res_rgb[r_name][1][i]) for i in range(N_FRAMES)]
                bb = [0.5 * (bg_res_rgb[l_name][2][i] + bg_res_rgb[r_name][2][i]) for i in range(N_FRAMES)]
                y_bg = [0.5 * (bg_res_y[l_name][i] + bg_res_y[r_name][i]) for i in range(N_FRAMES)]
            elif has_l:
                br, bg, bb = bg_res_rgb[l_name]
                y_bg = bg_res_y[l_name]
            else:
                br, bg, bb = bg_res_rgb[r_name]
                y_bg = bg_res_y[r_name]
            p_bg = pos_rgb(br, bg, bb)
            v2_rms = basis.inband_rms_ratio(y_bg)
            if bg_band_cache is not None:
                bg_band_cache[band_idx] = (has_l, has_r, y_bg, p_bg, v2_rms)

        if v2_rms < v1_rms_thr and v2_rms < v2_rms_thr:
            continue

        v1_pairs = [
            basis.local_energy_and_snr_at(y_bg, target_bpm),
            basis.local_energy_and_snr_at(p_bg, target_bpm),
        ]
        p_face = face_band_traces[band_idx]
        pf_dft = basis.welch_segment_dfts(p_face, msc_bins)
        yb_dft = basis.welch_segment_dfts(y_bg, msc_bins)
        pb_dft = basis.welch_segment_dfts(p_bg, msc_bins)
        v2_max_msc = max(
            max(basis.welch_msc_from_dfts(pf_dft, yb_dft, msc_bins).values()),
            max(basis.welch_msc_from_dfts(pf_dft, pb_dft, msc_bins).values()),
        )

        lr_msc = 1.0
        both_v1_ok = True
        v2_l_msc = v2_r_msc = v2_max_msc
        v2_l_rms = v2_r_rms = v2_rms
        if has_l and has_r:
            yl_dft = basis.welch_segment_dfts(bg_res_y[l_name], f1_bins)
            yr_dft = basis.welch_segment_dfts(bg_res_y[r_name], f1_bins)
            lr_msc = max(basis.welch_msc_from_dfts(yl_dft, yr_dft, f1_bins).values())
            if lr_msc < 0.45:
                _, snr_l = basis.local_energy_and_snr_at(bg_res_y[l_name], target_bpm)
                _, snr_r = basis.local_energy_and_snr_at(bg_res_y[r_name], target_bpm)
                v2_l_rms = basis.inband_rms_ratio(bg_res_y[l_name])
                v2_r_rms = basis.inband_rms_ratio(bg_res_y[r_name])
                both_v1_ok = (snr_l >= 4.0 and snr_r >= 4.0 and v2_l_rms >= v1_rms_thr and v2_r_rms >= v1_rms_thr)
                v2_l_msc = max(basis.welch_msc_from_dfts(pf_dft, yl_dft, f1_bins).values())
                v2_r_msc = max(basis.welch_msc_from_dfts(pf_dft, yr_dft, f1_bins).values())

        sym_v1 = (not (has_l and has_r)) or (lr_msc >= 0.45) or both_v1_ok
        for e_bg, snr_bg in v1_pairs:
            if snr_bg > max_v1_snr:
                max_v1_snr = snr_bg
            if e_bg >= v1_e_thr and snr_bg >= v1_snr_thr and v2_rms >= v1_rms_thr and sym_v1:
                v1_triggered = True

        if v2_max_msc > max_v2_msc:
            max_v2_msc = v2_max_msc
        if v2_max_msc >= v2_msc_thr and v2_rms >= v2_rms_thr:
            if (not (has_l and has_r)) or (lr_msc >= 0.45):
                v2_triggered = True
            elif (
                v2_l_msc >= v2_msc_thr and v2_l_rms >= v2_rms_thr
                and v2_r_msc >= v2_msc_thr and v2_r_rms >= v2_rms_thr
            ):
                v2_triggered = True

    # Check if V3 can trigger (skip 2D spatial loop early when row RMS is below floor)
    if rs_cache is not None and target_bpm in rs_cache:
        rs_ratio, rs_rms = rs_cache[target_bpm]
    else:
        rs_ratio, rs_rms = basis.rs_banding_2d_metrics(rs_resampled, target_bpm, rms_floor=v3_rms_thr)
        if rs_cache is not None:
            rs_cache[target_bpm] = (rs_ratio, rs_rms)
    v3_triggered = rs_ratio >= v3_snr_thr and rs_rms >= v3_rms_thr

    reasons: List[str] = []
    if v1_triggered:
        reasons.append("flicker_bg_peak")
    if v2_triggered:
        reasons.append("flicker_bg_msc")
    if v3_triggered:
        reasons.append("flicker_rs_banding")
    return reasons, {
        "v1_max_snr": round(max_v1_snr, 2),
        "v2_max_msc": round(max_v2_msc, 3),
        "rs_ratio": round(rs_ratio, 2),
        "rs_rms": round(rs_rms, 5),
    }


# ---------------------------------------------------------------------------
# Stage 2: Jaw-Kinematics Spectral Veto P0 + Upper-Forehead Fallback P1 (1b43878)
# ---------------------------------------------------------------------------

@dataclass
class KinematicSummary:
    jaw_rms: float
    jaw_cardiac_rms: float
    jaw_chew_conc: float
    jaw_chew_prom: float
    jaw_pwr: Dict[int, float]
    jaw_total_e: float
    jaw_med_cardiac: float

    mar_rms: float
    mar_cardiac_rms: float
    mar_chew_conc: float
    mar_chew_prom: float
    mar_pwr: Dict[int, float]
    mar_total_e: float
    mar_med_cardiac: float

    lip_strain_rms: float
    lip_strain_mean_abs: float
    brow_rms: float
    brow_cardiac_rms: float
    brow_p95_dev: float

    yaw_p90_abs: float
    pitch_p90_abs: float
    ang_vel_p90: float
    pose_cardiac_rms: float
    pose_peak_conc: float
    pose_peak_prom: float
    pitch_pwr: Dict[int, float]
    pitch_total_e: float
    pitch_med_cardiac: float
    yaw_pwr: Dict[int, float]
    yaw_total_e: float
    yaw_med_cardiac: float

    forehead_skin_p10: float
    cheek_skin_p10: float
    cheek_vs_forehead_ratio: float
    cheek_vs_forehead_ratio_robust: float


def summarize_kinematics(trial: CompoundTrial, tiles_pos_rms: Sequence[float]) -> KinematicSummary:
    kin = trial.kin
    (
        jaw_rms, jaw_c_rms, jaw_chew_c, jaw_chew_p, _, _, _, _, jaw_pwr, jaw_e, jaw_med,
    ) = analyze_kinematic_spectrum(kin.d_jaw, fast_10hz=False, rms_skip_thr=0.010)
    (
        mar_rms, mar_c_rms, mar_chew_c, mar_chew_p, _, _, _, _, mar_pwr, mar_e, mar_med,
    ) = analyze_kinematic_spectrum(kin.mar, fast_10hz=False, rms_skip_thr=0.014)

    lip_rms = rms(linear_detrend(kin.lip_strain))
    lip_mean_abs = sum(abs(v) for v in kin.lip_strain) / N_FRAMES

    brow_rms, brow_c_rms, *_ = analyze_kinematic_spectrum(kin.brow_height, fast_10hz=True, rms_skip_thr=0.008)
    brow_med = statistics.median(kin.brow_height)
    brow_p95_dev = percentile([abs(v - brow_med) for v in kin.brow_height], 95.0)

    (
        _, pitch_c_rms, _, _, _, _, pitch_pk_c, pitch_pk_p, pitch_pwr, pitch_e, pitch_med,
    ) = analyze_kinematic_spectrum(kin.pitch_deg, fast_10hz=True, rms_skip_thr=0.70)
    (
        _, yaw_c_rms, _, _, _, _, yaw_pk_c, yaw_pk_p, yaw_pwr, yaw_e, yaw_med,
    ) = analyze_kinematic_spectrum(kin.yaw_deg, fast_10hz=True, rms_skip_thr=0.70)

    yaw_p90_abs = percentile([abs(v) for v in kin.yaw_deg], 90.0)
    pitch_p90_abs = percentile([abs(v) for v in kin.pitch_deg], 90.0)

    yaw_sm = reflect_boxcar(kin.yaw_deg, 5)
    pitch_sm = reflect_boxcar(kin.pitch_deg, 5)
    ang_speeds = [
        math.hypot((yaw_sm[i + 1] - yaw_sm[i - 1]) * (0.5 * FS), (pitch_sm[i + 1] - pitch_sm[i - 1]) * (0.5 * FS))
        for i in range(1, N_FRAMES - 1)
    ]
    ang_vel_p90 = percentile(ang_speeds, 90.0)

    if pitch_c_rms >= yaw_c_rms:
        pose_c_rms, pose_pk_c, pose_pk_p = pitch_c_rms, pitch_pk_c, pitch_pk_p
    else:
        pose_c_rms, pose_pk_c, pose_pk_p = yaw_c_rms, yaw_pk_c, yaw_pk_p

    fh_rms = (tiles_pos_rms[0] + tiles_pos_rms[1] + tiles_pos_rms[2]) / 3.0
    ch_rms = 0.25 * (tiles_pos_rms[3] + tiles_pos_rms[4] + tiles_pos_rms[5] + tiles_pos_rms[6])
    cheek_vs_fh = ch_rms / max(1e-6, fh_rms)
    fh_rms_med = median_fast(tiles_pos_rms[0:3])
    ch_rms_med = median_fast(tiles_pos_rms[3:7])
    cheek_vs_fh_robust = ch_rms_med / max(1e-6, fh_rms_med)

    return KinematicSummary(
        jaw_rms=jaw_rms,
        jaw_cardiac_rms=jaw_c_rms,
        jaw_chew_conc=jaw_chew_c,
        jaw_chew_prom=jaw_chew_p,
        jaw_pwr=jaw_pwr,
        jaw_total_e=jaw_e,
        jaw_med_cardiac=jaw_med,
        mar_rms=mar_rms,
        mar_cardiac_rms=mar_c_rms,
        mar_chew_conc=mar_chew_c,
        mar_chew_prom=mar_chew_p,
        mar_pwr=mar_pwr,
        mar_total_e=mar_e,
        mar_med_cardiac=mar_med,
        lip_strain_rms=lip_rms,
        lip_strain_mean_abs=lip_mean_abs,
        brow_rms=brow_rms,
        brow_cardiac_rms=brow_c_rms,
        brow_p95_dev=brow_p95_dev,
        yaw_p90_abs=yaw_p90_abs,
        pitch_p90_abs=pitch_p90_abs,
        ang_vel_p90=ang_vel_p90,
        pose_cardiac_rms=pose_c_rms,
        pose_peak_conc=pose_pk_c,
        pose_peak_prom=pose_pk_p,
        pitch_pwr=pitch_pwr,
        pitch_total_e=pitch_e,
        pitch_med_cardiac=pitch_med,
        yaw_pwr=yaw_pwr,
        yaw_total_e=yaw_e,
        yaw_med_cardiac=yaw_med,
        forehead_skin_p10=percentile(kin.forehead_skin_frac, 10.0),
        cheek_skin_p10=percentile(kin.cheek_skin_frac, 10.0),
        cheek_vs_forehead_ratio=cheek_vs_fh,
        cheek_vs_forehead_ratio_robust=cheek_vs_fh_robust,
    )


def check_p0_kinematic_veto(kin: KinematicSummary, bpm_cand: Optional[int]) -> List[str]:
    """Exact P0 chewing / head-bob / candidate-peak collision checks (1b43878)."""
    reasons: List[str] = []
    jaw_chewing = kin.jaw_cardiac_rms >= 0.015 and kin.jaw_chew_conc >= 0.25 and kin.jaw_chew_prom >= 6.0
    mar_chewing = kin.mar_cardiac_rms >= 0.020 and kin.mar_chew_conc >= 0.25 and kin.mar_chew_prom >= 6.0
    if jaw_chewing or mar_chewing:
        reasons.append("active_chewing")
    if kin.pose_cardiac_rms >= 1.0 and kin.pose_peak_conc >= 0.28 and kin.pose_peak_prom >= 6.0:
        reasons.append("head_bob_aliasing")

    if bpm_cand is not None:
        jaw_hit = False
        if kin.jaw_cardiac_rms >= 0.014:
            hit, _, _, _ = local_alias_collision(
                kin.jaw_pwr, kin.jaw_total_e, kin.jaw_med_cardiac, bpm_cand, 0.16, 6.0, 9
            )
            jaw_hit = jaw_hit or hit
        if kin.mar_cardiac_rms >= 0.020:
            hit, _, _, _ = local_alias_collision(
                kin.mar_pwr, kin.mar_total_e, kin.mar_med_cardiac, bpm_cand, 0.16, 6.0, 9
            )
            jaw_hit = jaw_hit or hit
        if jaw_hit and "jaw_motion_aliasing" not in reasons:
            reasons.append("jaw_motion_aliasing")

        if kin.pose_cardiac_rms >= 0.85 and "head_bob_aliasing" not in reasons:
            p_hit, _, _, _ = local_alias_collision(
                kin.pitch_pwr, kin.pitch_total_e, kin.pitch_med_cardiac, bpm_cand, 0.18, 6.0, 9
            )
            y_hit, _, _, _ = local_alias_collision(
                kin.yaw_pwr, kin.yaw_total_e, kin.yaw_med_cardiac, bpm_cand, 0.18, 6.0, 9
            )
            if p_hit or y_hit:
                reasons.append("head_bob_aliasing")
    return reasons


def lower_face_deformed(kin: KinematicSummary, robust_1tile: bool = False) -> bool:
    ch_fh = kin.cheek_vs_forehead_ratio_robust if robust_1tile else kin.cheek_vs_forehead_ratio
    return (
        kin.jaw_rms >= 0.018
        or kin.mar_rms >= 0.025
        or kin.lip_strain_rms >= 0.022
        or kin.lip_strain_mean_abs >= 0.045
        or ch_fh >= 2.3
        or kin.cheek_skin_p10 < 0.70
    )


# ---------------------------------------------------------------------------
# Stage 3: Soft Multi-ROI Quality Weighting + LOO Spatial Consensus (9683594)
# ---------------------------------------------------------------------------

@dataclass
class TileFeatureBundle:
    unit_traces: List[List[float]]
    raw_rms: List[float]
    gr_unit_traces: List[List[float]]
    tile_metrics: List[Dict[str, float]]
    tile_pwrs: List[List[float]]
    q_sat: List[float]
    q_stab: List[float]
    q_chr: List[float]


def _extract_tile_bundle(tiles_rgb: Sequence[TileRGB], tier1_warm: bool) -> TileFeatureBundle:
    unit_traces: List[List[float]] = []
    raw_rms: List[float] = []
    gr_unit_traces: List[List[float]] = []
    tile_metrics: List[Dict[str, float]] = []
    tile_pwrs: List[List[float]] = []
    q_sat_l: List[float] = []
    q_stab_l: List[float] = []
    q_chr_l: List[float] = []

    for r, g, b in tiles_rgb:
        tr = bandpass_cardiac(pos_rgb(r, g, b))
        u_tr, r_val = standardize(tr)
        if tier1_warm:
            gr_tr = bandpass_cardiac(g_minus_r_rgb(r, g))
            u_gr, _ = standardize(gr_tr)
        else:
            u_gr = []
        m, pwr = spectral_metrics_with_power(u_tr, extra_trace=u_gr if tier1_warm else None)
        unit_traces.append(u_tr)
        raw_rms.append(r_val)
        gr_unit_traces.append(u_gr)
        tile_metrics.append(m)
        tile_pwrs.append(pwr)

        # Saturation & stability factor q_sat * q_stab (9683594)
        n = len(r)
        hi_count = 0 if (max(r) < 246.0 and max(g) < 246.0 and max(b) < 246.0) else sum(
            1 for ri, gi, bi in zip(r, g, b) if ri >= 246.0 or gi >= 246.0 or bi >= 246.0
        )
        lum = _luma(r, g, b)
        lo_count = 0 if min(lum) > 12.0 else sum(1 for y in lum if y <= 12.0)
        mean_y = max(1.0, sum(lum) / n)
        inv_y = 1.0 / mean_y
        steps = [abs(lum[i + 1] - lum[i]) * inv_y for i in range(n - 1)]
        p50 = percentile(steps, 50.0)
        p90 = percentile(steps, 90.0)
        p95 = percentile(steps, 95.0)
        q_sat = math.exp(-12.0 * (hi_count / n) - 8.0 * (lo_count / n)) / (1.0 + (p95 / 0.04) ** 2)
        q_mot = 1.0 / (1.0 + ((p50 + 0.5 * p90) / 0.025) ** 2)
        q_half = max(0.08, min(1.0, m["half_bhatt"]))
        q_sat_l.append(q_sat)
        q_stab_l.append(q_mot * q_half)

        pc_corr, s12_corr = chrom_and_s12_coherence(r, g, b, u_tr)
        q_pc = 0.08 if pc_corr < 0.08 else pc_corr
        q_s12 = max(0.10, min(1.0, 0.60 + 0.80 * s12_corr))
        q_chr_l.append(q_pc * q_s12)

    return TileFeatureBundle(
        unit_traces=unit_traces,
        raw_rms=raw_rms,
        gr_unit_traces=gr_unit_traces,
        tile_metrics=tile_metrics,
        tile_pwrs=tile_pwrs,
        q_sat=q_sat_l,
        q_stab=q_stab_l,
        q_chr=q_chr_l,
    )


def _attach_tier1_gr(tiles_rgb: Sequence[TileRGB], base: TileFeatureBundle) -> TileFeatureBundle:
    """Attach CG3 Tier-1 G-R traces & combined spectra reusing base POS traces & quality factors."""
    gr_unit_traces: List[List[float]] = []
    tile_metrics: List[Dict[str, float]] = []
    tile_pwrs: List[List[float]] = []
    for idx, (r, g, _b) in enumerate(tiles_rgb):
        gr_tr = bandpass_cardiac(g_minus_r_rgb(r, g))
        u_gr, _ = standardize(gr_tr)
        m, pwr = spectral_metrics_with_power(base.unit_traces[idx], extra_trace=u_gr)
        gr_unit_traces.append(u_gr)
        tile_metrics.append(m)
        tile_pwrs.append(pwr)
    return TileFeatureBundle(
        unit_traces=base.unit_traces,
        raw_rms=base.raw_rms,
        gr_unit_traces=gr_unit_traces,
        tile_metrics=tile_metrics,
        tile_pwrs=tile_pwrs,
        q_sat=base.q_sat,
        q_stab=base.q_stab,
        q_chr=base.q_chr,
    )
def _weighted_sum(traces: Sequence[Sequence[float]], weights: Sequence[float]) -> List[float]:
    n = len(traces[0])
    out = [0.0] * n
    for tr, w in zip(traces, weights):
        if w == 0.0:
            continue
        for i in range(n):
            out[i] += w * tr[i]
    return out


def fuse_active_tiles_soft(
    bundle: TileFeatureBundle,
    active_tiles: Sequence[int],
    w_max: float,
    tier1_warm: bool,
    soft_weighting: bool = True,
) -> Tuple[Optional[float], float, Optional[str], List[float], float, int]:
    """Run Stage-3 soft quality fusion + LOO spatial consensus on ``active_tiles``."""
    k_act = len(active_tiles)
    u_sub = [bundle.unit_traces[idx] for idx in active_tiles]
    gr_sub = [bundle.gr_unit_traces[idx] for idx in active_tiles] if tier1_warm else []
    m_sub = [bundle.tile_metrics[idx] for idx in active_tiles]
    p_sub = [bundle.tile_pwrs[idx] for idx in active_tiles]

    max_amp = max(bundle.raw_rms[idx] for idx in active_tiles)
    if max_amp < 1e-4:
        return None, 0.0, "flat", [0.0] * N_FRAMES, -12.0, 0

    if soft_weighting:
        inv_n = 1.0 / float(N_FRAMES)
        corr = [[0.0] * k_act for _ in range(k_act)]
        for i in range(k_act):
            ui = u_sub[i]
            for j in range(i + 1, k_act):
                c = max(-1.0, min(1.0, sum(map(mul, ui, u_sub[j])) * inv_n))
                corr[i][j] = c
                corr[j][i] = c
        raw_w = [0.0] * k_act
        for i, orig_idx in enumerate(active_tiles):
            nbrs = sorted((corr[i][j] for j in range(k_act) if j != i), reverse=True)
            top3 = nbrs[:3]
            c_k = top3[1] if len(top3) >= 3 else (sum(top3) / max(1, len(top3)))
            q_xroi = (max(0.0, c_k) + 0.04) ** 2
            snr_c = max(0.05, min(8.0, m_sub[i]["snr_lin"]))
            q_snr = math.log(1.0 + snr_c)
            raw_w[i] = bundle.q_sat[orig_idx] * bundle.q_stab[orig_idx] * bundle.q_chr[orig_idx] * q_xroi * q_snr
        w = _cap_and_normalize(raw_w, w_max=w_max)
    else:
        w = [1.0 / k_act] * k_act

    fused = _weighted_sum(u_sub, w)
    fused_gr = _weighted_sum(gr_sub, w) if tier1_warm else None
    metrics, _ = spectral_metrics_with_power(fused, extra_trace=fused_gr)
    bpm_hat = metrics["bpm_hat"]

    reason: Optional[str] = None
    if not (BPM_EDGE_LO <= bpm_hat <= BPM_EDGE_HI):
        reason = "edge_bpm"
    elif metrics["snr_db"] < SNR_DB_GATE:
        reason = "low_snr"
    elif metrics["half_agree"] < HALF_AGREE_GATE:
        reason = "unstable_half"

    # LOO spatial consensus veto (only when soft_weighting enabled and >=2 tiles)
    loo_snr_db = metrics["snr_db"]
    support_tiles = k_act
    if soft_weighting and k_act >= 2:
        local_fracs = []
        contrib = []
        for i in range(k_act):
            _, _, s_frac = snr_at_bpm(p_sub[i], bpm_hat, FS, N_FFT_FULL)
            local_fracs.append(s_frac)
            contrib.append(w[i] * s_frac)
        drop_i = max(range(k_act), key=lambda i: contrib[i])
        rem_w = sum(w[i] for i in range(k_act) if i != drop_i)
        if rem_w > 1e-12:
            loo_w = [0.0 if i == drop_i else w[i] / rem_w for i in range(k_act)]
            loo_tr = _weighted_sum(u_sub, loo_w)
            loo_gr = _weighted_sum(gr_sub, loo_w) if tier1_warm else None
            if loo_gr is not None:
                p1, p2 = rfft_power_pair_2048(loo_tr, loo_gr, apply_hann=True)
                s1 = sum(p1) + 1e-18
                s2 = sum(p2) + 1e-18
                loo_pwr = [p1[k] / s1 + p2[k] / s2 for k in range(len(p1))]
            else:
                loo_pwr = rfft_power(loo_tr, N_FFT_FULL)
            _, loo_snr_db, _ = snr_at_bpm(loo_pwr, bpm_hat, FS, N_FFT_FULL)
        else:
            loo_snr_db = -12.0
        support_tiles = sum(1 for f in local_fracs if f >= LOO_TILE_MASS_MIN)
        if reason is None:
            if loo_snr_db < LOO_SNR_DB_GATE:
                reason = "loo_decoy_veto"
            elif support_tiles < LOO_MIN_SUPPORT_TILES:
                reason = "single_tile_only"

    return (None if reason else bpm_hat), bpm_hat, reason, fused, loo_snr_db, support_tiles


# ---------------------------------------------------------------------------
# Precomputed Trial Context (shared across all 8 comparators for speed)
# ---------------------------------------------------------------------------

@dataclass
class PrecomputedTrial:
    trial: CompoundTrial
    tiles_raw_res: Tuple[TileRGB, ...]
    tiles_masked_res: Tuple[TileRGB, ...]
    coarse_raw: Tuple[TileRGB, TileRGB, TileRGB]
    coarse_masked: Tuple[TileRGB, TileRGB, TileRGB]
    bg_res_rgb: Dict[str, TileRGB]
    bg_res_y: Dict[str, List[float]]
    valid_bg_patches: Tuple[str, ...]
    rs_resampled: Tuple[List[float], ...]
    vfr_danger: bool
    measured_fps: float
    cg: CGObservables
    bundle_masked: TileFeatureBundle
    bundle_masked_t1: Optional[TileFeatureBundle]
    bundle_raw: TileFeatureBundle
    kin: KinematicSummary
    # Per-trial caches to eliminate redundant work across the 8 comparators/ablations
    rs_cache: Dict[int, Tuple[float, float]] = field(default_factory=dict)
    bg_band_cache: Dict[int, Tuple[bool, bool, List[float], List[float], float]] = field(default_factory=dict)
    standalone_flicker_cache: Optional[Tuple[bool, Optional[int], List[str]]] = None
    amb_flicker_cache: Optional[Tuple[List[str], Dict[str, float]]] = None
    stage3_cache: Dict[Tuple[Any, ...], Tuple[Optional[float], float, Optional[str], List[float], float, int]] = field(default_factory=dict)
    post_flicker_cache: Dict[Tuple[Any, ...], Tuple[List[str], Dict[str, float]]] = field(default_factory=dict)
    awb_step_forehead_cache: Optional[bool] = None
    cg5_v2_cache: Optional[CG5V2Assessment] = None


def precompute_trial(trial: CompoundTrial, basis: FlickerSpectralBasis) -> PrecomputedTrial:
    table = build_interp_table(GRID, trial.times)
    tiles_raw_res = tuple(_resample_tile(table, t) for t in trial.tiles_raw)
    tiles_masked_res = tuple(_resample_tile(table, t) for t in trial.tiles_masked)
    coarse_raw = _coarse_3roi(tiles_raw_res)
    coarse_masked = _coarse_3roi(tiles_masked_res)
    f_clip_3 = _coarse_f_clip(trial.tile_f_clip)

    bg_res_rgb: Dict[str, TileRGB] = {}
    bg_res_y: Dict[str, List[float]] = {}
    valid_patches: List[str] = []
    for pname in ("L1", "R1", "L2", "R2"):
        rgb = _resample_tile(table, trial.bg_patches[pname])
        y = _luma(*rgb)
        bg_res_rgb[pname] = rgb
        bg_res_y[pname] = y
        if _check_patch_hygiene(trial.bg_hygiene[pname], y):
            valid_patches.append(pname)

    ntsc_y = None
    if valid_patches:
        inv_v = 1.0 / len(valid_patches)
        ntsc_y = [sum(bg_res_y[p][i] for p in valid_patches) * inv_v for i in range(N_FRAMES)]
    vfr_danger, measured_fps = classify_vfr_danger(trial.times, ntsc_y, basis)
    rs_resampled = tuple(apply_interp_table(table, row) for row in trial.rs_row_luma)

    cg = compute_cg_observables(coarse_masked, f_clip_3, (bg_res_rgb["L2"], bg_res_rgb["R2"]))

    bundle_masked = _extract_tile_bundle(tiles_masked_res, tier1_warm=False)
    bundle_masked_t1 = _attach_tier1_gr(tiles_masked_res, bundle_masked) if cg.tier1_warm else None

    any_clip = any(v > 0.0 for v in f_clip_3)
    bundle_raw = _extract_tile_bundle(tiles_raw_res, tier1_warm=False) if any_clip else bundle_masked

    kin = summarize_kinematics(trial, bundle_masked.raw_rms)

    return PrecomputedTrial(
        trial=trial,
        tiles_raw_res=tiles_raw_res,
        tiles_masked_res=tiles_masked_res,
        coarse_raw=coarse_raw,
        coarse_masked=coarse_masked,
        bg_res_rgb=bg_res_rgb,
        bg_res_y=bg_res_y,
        valid_bg_patches=tuple(valid_patches),
        rs_resampled=rs_resampled,
        vfr_danger=vfr_danger,
        measured_fps=measured_fps,
        cg=cg,
        bundle_masked=bundle_masked,
        bundle_masked_t1=bundle_masked_t1,
        bundle_raw=bundle_raw,
        kin=kin,
    )


# ---------------------------------------------------------------------------
# Standalone Legacy 3-ROI & Standalone Flicker-Proto 3-ROI (for Comparators)
# ---------------------------------------------------------------------------

def _eval_legacy_3roi(pre: PrecomputedTrial) -> PipelineDecision:
    """MirrXor legacy coarse 3-ROI uniform average POS baseline."""
    pr, pg, pb = _pool_tiles(pre.coarse_raw, (0, 1, 2))
    tr = bandpass_cardiac(pos_rgb(pr, pg, pb))
    u_tr, amp = standardize(tr)
    if amp < 1e-4:
        return PipelineDecision("legacy_3roi_pos", False, None, "vetoed", "stage3_multi_roi", ("flat",))
    metrics, _ = spectral_metrics_with_power(u_tr)
    bpm_hat = metrics["bpm_hat"]
    reasons: List[str] = []
    if not (BPM_EDGE_LO <= bpm_hat <= BPM_EDGE_HI):
        reasons.append("edge_bpm")
    elif metrics["snr_db"] < SNR_DB_GATE:
        reasons.append("low_snr")
    elif metrics["half_agree"] < HALF_AGREE_GATE:
        reasons.append("unstable_half")
    if reasons:
        return PipelineDecision("legacy_3roi_pos", False, None, "vetoed", "stage3_multi_roi", tuple(reasons))
    return PipelineDecision("legacy_3roi_pos", True, bpm_hat, "legacy_3roi", None, ())


def _standalone_flicker_proto(pre: PrecomputedTrial, basis: FlickerSpectralBasis) -> Tuple[bool, Optional[int], List[str]]:
    """Exact standalone flicker_veto prototype (923f375) with its internal 3-ROI POS gate."""
    if pre.standalone_flicker_cache is not None:
        return pre.standalone_flicker_cache
    r0, g0, b0 = pre.coarse_raw[0]
    r1, g1, b1 = pre.coarse_raw[1]
    r2, g2, b2 = pre.coarse_raw[2]
    pr = [(a + b + c) / 3.0 for a, b, c in zip(r0, r1, r2)]
    pg = [(a + b + c) / 3.0 for a, b, c in zip(g0, g1, g2)]
    pb = [(a + b + c) / 3.0 for a, b, c in zip(b0, b1, b2)]

    for ch in (pr, pg, pb):
        sm = reflect_boxcar(ch, 7)
        diffs = [abs(sm[i + 1] - sm[i]) for i in range(N_FRAMES - 1)]
        if percentile(diffs, 95.0) > 3.0:
            pre.standalone_flicker_cache = (False, None, ["color_jump"])
            return pre.standalone_flicker_cache

    raw_tr = pos_rgb(pr, pg, pb)
    if std_pop(raw_tr) < 1e-4:
        pre.standalone_flicker_cache = (False, None, ["flat"])
        return pre.standalone_flicker_cache
    bpm, out_pk, pooled_local, _ = basis.peak_and_local_spectrum(raw_tr, check_outside=True)
    if out_pk < 42 or out_pk > 180:
        pre.standalone_flicker_cache = (False, None, ["outside_band"])
        return pre.standalone_flicker_cache
    if not (55 <= bpm <= 165):
        pre.standalone_flicker_cache = (False, None, ["edge"])
        return pre.standalone_flicker_cache

    sm_rois = [(reflect_boxcar(r, 5), reflect_boxcar(g, 5), reflect_boxcar(b, 5)) for r, g, b in pre.coarse_raw]
    reg_traces = [winsorize_mad(pos_rgb(r, g, b)) for r, g, b in sm_rois]
    phase_bins = list(range(max(42, bpm - 2), min(180, bpm + 2) + 1))
    reg_ffts = [basis.dft600_complex(rt, phase_bins) for rt in reg_traces]
    max_phase = 0.0
    for k in phase_bins:
        zm = (reg_ffts[0][k] + reg_ffts[1][k] + reg_ffts[2][k]) / 3.0
        pm = (abs(reg_ffts[0][k]) ** 2 + abs(reg_ffts[1][k]) ** 2 + abs(reg_ffts[2][k]) ** 2) / 3.0
        coh = (abs(zm) ** 2) / (pm if pm > 1e-15 else 1e-15)
        if coh > max_phase:
            max_phase = coh

    dec_regs = [boxcar3x2_decimate3(rt) for rt in reg_traces]
    first_specs = [basis.half_window_normalized_from_dec(dr[:100], phase_bins) for dr in dec_regs]
    last_specs = [basis.half_window_normalized_from_dec(dr[100:], phase_bins) for dr in dec_regs]
    support_sum = sum(
        (min(first_specs[0][k], last_specs[0][k]) + min(first_specs[1][k], last_specs[1][k]) + min(first_specs[2][k], last_specs[2][k])) / 3.0
        for k in phase_bins
    )
    reg_locals = [basis.local_energy_and_snr_from_dec(dr, bpm)[0] for dr in dec_regs]
    quality = median_fast(reg_locals)

    if max_phase < 0.60 or support_sum < 0.025:
        pre.standalone_flicker_cache = (False, None, ["flicker_proto_unstable"])
        return pre.standalone_flicker_cache
    if pooled_local < 0.16:
        pre.standalone_flicker_cache = (False, None, ["flicker_proto_pos_disagreement"])
        return pre.standalone_flicker_cache
    if quality < 0.065 or max(pooled_local, max(reg_locals)) < 0.16:
        pre.standalone_flicker_cache = (False, None, ["flicker_proto_weak_consensus"])
        return pre.standalone_flicker_cache

    face_bands = {
        1: reg_traces[0],
        2: [0.5 * (reg_traces[1][i] + reg_traces[2][i]) for i in range(N_FRAMES)],
    }
    v_reasons, _ = evaluate_flicker_rules_at_bpm(
        bpm, face_bands, pre.bg_res_rgb, pre.bg_res_y, pre.valid_bg_patches, pre.rs_resampled, pre.vfr_danger, basis,
        rs_cache=pre.rs_cache, bg_band_cache=pre.bg_band_cache,
    )
    if v_reasons:
        pre.standalone_flicker_cache = (False, None, v_reasons)
        return pre.standalone_flicker_cache
    pre.standalone_flicker_cache = (True, bpm, [])
    return pre.standalone_flicker_cache


def _eval_naive_parallel_and(pre: PrecomputedTrial, basis: FlickerSpectralBasis) -> PipelineDecision:
    """Naive Parallel AND-Gating: runs all 4 source prototypes independently & accepts iff ALL 4 accept."""
    all_reasons: List[str] = []

    # 1. Standalone Flicker Veto prototype (internal legacy 3-ROI POS + V1-V4)
    fl_ok, fl_bpm, fl_reasons = _standalone_flicker_proto(pre, basis)
    if not fl_ok:
        all_reasons.extend(fl_reasons)

    # 2. Standalone Screen-Glow CG1-CG6 calibrated prototype
    cg_reasons = list(pre.cg.pre_reasons)
    if fl_bpm is not None and check_cg4_peak_match(pre.cg, float(fl_bpm)):
        if "monitor_glow" not in cg_reasons:
            cg_reasons.append("monitor_glow")
    if cg_reasons:
        all_reasons.extend(cg_reasons)

    # 3. Standalone Jaw-Veto P0 + P1 prototype (strict kinematic + upper-face / 4-ROI check)
    kin = pre.kin
    jaw_reasons: List[str] = []
    if kin.yaw_p90_abs > 28.0 or kin.pitch_p90_abs > 25.0 or kin.ang_vel_p90 > 22.0:
        jaw_reasons.append("head_turn")
    jaw_reasons.extend(check_p0_kinematic_veto(kin, bpm_cand=fl_bpm))
    if lower_face_deformed(kin):
        if kin.forehead_skin_p10 < 0.80:
            jaw_reasons.append("forehead_occluded")
        if kin.brow_rms > 0.015 or kin.brow_cardiac_rms > 0.010 or kin.brow_p95_dev > 0.040:
            jaw_reasons.append("brow_furrow_motion")
        if kin.yaw_p90_abs > 25.0 or kin.pitch_p90_abs > 20.0 or kin.ang_vel_p90 > 18.0:
            jaw_reasons.append("head_turn")
    else:
        comm = common_mode_ratio(pre.coarse_raw)
        if comm < 0.35 or comm > 0.96:
            jaw_reasons.append("spatial_correlation")
    if jaw_reasons:
        all_reasons.extend(jaw_reasons)

    # 4. Standalone Multi-ROI 7-tile soft quality weighting prototype (on raw unmasked RGB)
    m_key = ("raw", (0, 1, 2, 3, 4, 5, 6), 0.35, False, True)
    if m_key not in pre.stage3_cache:
        pre.stage3_cache[m_key] = fuse_active_tiles_soft(
            pre.bundle_raw, (0, 1, 2, 3, 4, 5, 6), w_max=0.35, tier1_warm=False, soft_weighting=True
        )
    m_bpm, m_cand, m_err, _, _, _ = pre.stage3_cache[m_key]
    if m_err is not None:
        all_reasons.append(f"multi_roi_{m_err}")

    # 5. Cross-module consensus check: independent modules must agree on the BPM when all accept
    if fl_ok and fl_bpm is not None and m_bpm is not None and abs(float(fl_bpm) - m_bpm) > 5.0:
        all_reasons.append("parallel_bpm_disagreement")

    # 6. Standalone CG3/CG1 fairness trap check: in naive parallel AND-gating, standalone
    # flicker_veto uses raw unadapted POS (no CG3 Tier-1 warm G-R reinforcement) and
    # standalone multi_roi_weight uses raw unmasked RGB (no CG2 highlight masking).
    if all_reasons:
        return PipelineDecision(
            method="naive_parallel_and",
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed="parallel_and",
            reasons=tuple(dict.fromkeys(all_reasons)),
            ux_advisories=pre.cg.ux_advisories,
        )
    return PipelineDecision(
        method="naive_parallel_and",
        accepted=True,
        bpm=m_bpm,
        mode="full_7tile",
        stage_failed=None,
        reasons=(),
        ux_advisories=pre.cg.ux_advisories,
    )


# ---------------------------------------------------------------------------
# Ordered 3-Stage Composite Pipeline & Controlled Ablations
# ---------------------------------------------------------------------------

def check_stage1_ambient_flicker(
    bg_res_rgb: Dict[str, TileRGB],
    bg_res_y: Dict[str, List[float]],
    valid_patches: Sequence[str],
    vfr_danger: bool,
    basis: FlickerSpectralBasis,
    bg_band_cache: Optional[Dict[int, Tuple[bool, bool, List[float], List[float], float]]] = None,
) -> Tuple[List[str], Dict[str, float]]:
    """BPM-agnostic Stage-1 ambient Rule V1 preflight using exact UNIFIED_FLOOR_CONFIG thresholds.

    Scans row-aligned bilateral background bands (L1/R1 and L2/R2) for a bilaterally coherent
    narrowband cardiac-band flicker peak (Y_bg) BEFORE Stage 2 runs, ensuring ambient LED PWM
    flicker is vetoed fail-closed regardless of whether Stage 2 routes to P1 forehead fallback.
    """
    v1_e_thr = 0.12 if vfr_danger else 0.18
    v1_snr_thr = 5.0 if vfr_danger else 8.0
    v1_rms_thr = 0.0010 if vfr_danger else 0.0015

    max_snr = 0.0
    max_rms = 0.0
    triggered = False

    for band_idx, (l_name, r_name) in ((1, ("L1", "R1")), (2, ("L2", "R2"))):
        if bg_band_cache is not None and band_idx in bg_band_cache:
            has_l, has_r, y_bg, p_bg, v_rms = bg_band_cache[band_idx]
        else:
            has_l = l_name in valid_patches
            has_r = r_name in valid_patches
            if not (has_l or has_r):
                continue
            if has_l and has_r:
                br = [0.5 * (bg_res_rgb[l_name][0][i] + bg_res_rgb[r_name][0][i]) for i in range(N_FRAMES)]
                bg = [0.5 * (bg_res_rgb[l_name][1][i] + bg_res_rgb[r_name][1][i]) for i in range(N_FRAMES)]
                bb = [0.5 * (bg_res_rgb[l_name][2][i] + bg_res_rgb[r_name][2][i]) for i in range(N_FRAMES)]
                y_bg = [0.5 * (bg_res_y[l_name][i] + bg_res_y[r_name][i]) for i in range(N_FRAMES)]
            elif has_l:
                br, bg, bb = bg_res_rgb[l_name]
                y_bg = bg_res_y[l_name]
            else:
                br, bg, bb = bg_res_rgb[r_name]
                y_bg = bg_res_y[r_name]
            p_bg = pos_rgb(br, bg, bb)
            v_rms = basis.inband_rms_ratio(y_bg)
            if bg_band_cache is not None:
                bg_band_cache[band_idx] = (has_l, has_r, y_bg, p_bg, v_rms)

        if v_rms > max_rms:
            max_rms = v_rms
        if v_rms < v1_rms_thr:
            continue

        bg_peak_bpm, _, _, _ = basis.peak_and_local_spectrum(y_bg, check_outside=False)
        e_bg, snr_bg = basis.local_energy_and_snr_at(y_bg, bg_peak_bpm)
        if snr_bg > max_snr:
            max_snr = snr_bg
        if e_bg < v1_e_thr or snr_bg < v1_snr_thr:
            continue

        # Require bilateral coherence across left/right wall patches (exact V1 symmetry guard)
        sym_ok = True
        if has_l and has_r:
            f1_bins = list(range(max(42, bg_peak_bpm - 3), min(180, bg_peak_bpm + 3) + 1))
            yl_dft = basis.welch_segment_dfts(bg_res_y[l_name], f1_bins)
            yr_dft = basis.welch_segment_dfts(bg_res_y[r_name], f1_bins)
            lr_msc = max(basis.welch_msc_from_dfts(yl_dft, yr_dft, f1_bins).values())
            if lr_msc < 0.45:
                _, snr_l = basis.local_energy_and_snr_at(bg_res_y[l_name], bg_peak_bpm)
                _, snr_r = basis.local_energy_and_snr_at(bg_res_y[r_name], bg_peak_bpm)
                rms_l = basis.inband_rms_ratio(bg_res_y[l_name])
                rms_r = basis.inband_rms_ratio(bg_res_y[r_name])
                sym_ok = (snr_l >= 4.0 and snr_r >= 4.0 and rms_l >= v1_rms_thr and rms_r >= v1_rms_thr)
        if sym_ok:
            triggered = True

    return (["flicker_bg_peak"] if triggered else []), {
        "amb_v1_max_snr": round(max_snr, 2),
        "amb_v1_max_rms": round(max_rms, 5),
    }


def evaluate_ordered(
    pre: PrecomputedTrial,
    basis: FlickerSpectralBasis,
    method: str = "ordered_composite",
    enable_flicker: bool = True,
    enable_cg: bool = True,
    enable_jaw: bool = True,
    enable_soft_7tile: bool = True,
    p1_bypass_bug: bool = False,
    fix_seam1_awb: bool = False,
    fix_seam2_cg5: bool = False,
) -> PipelineDecision:
    """Execute the locked 3-stage ordered composite pipeline (or controlled ablation / v2 seam-fixed)."""
    cg = pre.cg
    kin = pre.kin
    ux = cg.ux_advisories if enable_cg else ()

    # ---- STAGE 1: Ambient & Capture Preflight (Unconditional Fail-Closed) ----
    # 1a. BPM-agnostic ambient LED PWM flicker preflight (Rule V1 bilateral background check)
    if enable_flicker and not p1_bypass_bug:
        if pre.amb_flicker_cache is None:
            pre.amb_flicker_cache = check_stage1_ambient_flicker(
                pre.bg_res_rgb,
                pre.bg_res_y,
                pre.valid_bg_patches,
                pre.vfr_danger,
                basis,
                bg_band_cache=pre.bg_band_cache,
            )
        amb_reasons, amb_diag = pre.amb_flicker_cache
        if amb_reasons:
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage1_flicker",
                reasons=tuple(amb_reasons),
                ux_advisories=ux,
                diagnostics=amb_diag,
            )

    # 1b. Screen-glow & low-CRI Capture Gates CG1-CG6 + detect_awb_step
    dropped_forehead = False
    tier1_warm = False
    awb_fh_quorum_used = False
    cg5_1tile_deferred = False
    cg5_v2: Optional[CG5V2Assessment] = None
    if enable_cg:
        if not fix_seam1_awb and not fix_seam2_cg5:
            stage1_cg_reasons = cg.pre_reasons
        else:
            reasons_v2: List[str] = []
            # Seam 1: Forehead + glabella 3-sub-tile AWB quorum when cheeks are kinematically deformed
            if fix_seam1_awb and enable_jaw and lower_face_deformed(kin, robust_1tile=fix_seam2_cg5) and (not cg.dropped_forehead):
                awb_fh_quorum_used = True
                if pre.awb_step_forehead_cache is None:
                    pre.awb_step_forehead_cache = detect_awb_step(
                        (pre.tiles_masked_res[0], pre.tiles_masked_res[1], pre.tiles_masked_res[2])
                    )
                awb_hit = pre.awb_step_forehead_cache
            else:
                awb_hit = cg.awb_step_masked
            if awb_hit:
                reasons_v2.append("awb_step")

            for r in cg.pre_reasons:
                if r not in ("awb_step", "spatial_lighting_gradient"):
                    reasons_v2.append(r)

            # Seam 2: Blue-free CG5 under blue starvation + 2x2 cross-cheek 1-tile isolation deferral
            if fix_seam2_cg5:
                if pre.cg5_v2_cache is None:
                    pre.cg5_v2_cache = assess_cg5_v2(cg, pre.tiles_masked_res, pre.coarse_masked)
                cg5_v2 = pre.cg5_v2_cache
                if cg5_v2.coarse_hit:
                    if enable_soft_7tile and cg5_v2.localized_1tile_geometry:
                        cg5_1tile_deferred = True
                    else:
                        reasons_v2.append("spatial_lighting_gradient")
            elif "spatial_lighting_gradient" in cg.pre_reasons:
                reasons_v2.append("spatial_lighting_gradient")

            stage1_cg_reasons = tuple(reasons_v2)

        if stage1_cg_reasons:
            diag_cg: Dict[str, Any] = {
                "awb_forehead_quorum_used": awb_fh_quorum_used,
                "cg5_blue_starved": cg.blue_starved,
                "cg5_1tile_deferred": cg5_1tile_deferred,
            }
            if cg5_v2 is not None:
                diag_cg["cg5_eff_dyn"] = round(cg5_v2.eff_dyn, 5)
                diag_cg["cg5_min_pair_dyn"] = round(cg5_v2.min_pair_dyn, 5)
                diag_cg["cg5_n_div_dyn"] = cg5_v2.n_div_dyn
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage1_cg",
                reasons=stage1_cg_reasons,
                ux_advisories=ux,
                diagnostics=diag_cg,
            )
        dropped_forehead = cg.dropped_forehead
        tier1_warm = cg.tier1_warm

    # Negative-control bug simulation: evaluates flicker ONLY on legacy 3-ROI before Stage 2
    if p1_bypass_bug and enable_flicker:
        fl_ok, _, fl_reasons = _standalone_flicker_proto(pre, basis)
        # Bug: if legacy 3-ROI failed because of talking ("flicker_proto_unstable"), it did NOT emit
        # a flicker_* reason, so the buggy pipeline lets Stage 2 P1 fallback continue unchecked!
        if any(r.startswith("flicker_") and not r.startswith("flicker_proto_") for r in fl_reasons):
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage1_flicker",
                reasons=tuple(fl_reasons),
                ux_advisories=ux,
            )

    # ---- STAGE 2: Anatomical Kinematics Gate & ROI Routing (jaw_veto P0 + P1) ----
    active_tiles: Tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)
    mode = "full_7tile"
    w_max = 0.35
    p1_used = False

    if enable_jaw:
        if kin.yaw_p90_abs > 28.0 or kin.pitch_p90_abs > 25.0 or kin.ang_vel_p90 > 22.0:
            return PipelineDecision(
                method=method, accepted=False, bpm=None, mode="vetoed",
                stage_failed="stage2_jaw", reasons=("head_turn",), ux_advisories=ux,
            )
        global_p0 = check_p0_kinematic_veto(kin, bpm_cand=None)
        if global_p0:
            return PipelineDecision(
                method=method, accepted=False, bpm=None, mode="vetoed",
                stage_failed="stage2_jaw", reasons=tuple(global_p0), ux_advisories=ux,
            )

        if lower_face_deformed(kin, robust_1tile=fix_seam2_cg5):
            guard_reasons: List[str] = []
            if dropped_forehead or kin.forehead_skin_p10 < 0.80:
                guard_reasons.append("forehead_occluded")
            if kin.brow_rms > 0.015 or kin.brow_cardiac_rms > 0.010 or kin.brow_p95_dev > 0.040:
                guard_reasons.append("brow_furrow_motion")
            if kin.yaw_p90_abs > 25.0 or kin.pitch_p90_abs > 20.0 or kin.ang_vel_p90 > 18.0:
                guard_reasons.append("head_turn")
            if guard_reasons:
                return PipelineDecision(
                    method=method, accepted=False, bpm=None, mode="vetoed",
                    stage_failed="stage2_jaw", reasons=tuple(guard_reasons), ux_advisories=ux,
                )
            active_tiles = (0, 1, 2)
            mode = "upper_forehead_fallback"
            w_max = 0.50
            p1_used = True
        else:
            if (not dropped_forehead) and kin.forehead_skin_p10 < 0.70:
                return PipelineDecision(
                    method=method, accepted=False, bpm=None, mode="vetoed",
                    stage_failed="stage2_jaw", reasons=("forehead_occluded",), ux_advisories=ux,
                )
            if kin.brow_rms > 0.020 or kin.brow_cardiac_rms > 0.014:
                return PipelineDecision(
                    method=method, accepted=False, bpm=None, mode="vetoed",
                    stage_failed="stage2_jaw", reasons=("brow_furrow_motion",), ux_advisories=ux,
                )
            if dropped_forehead:
                active_tiles = (3, 4, 5, 6)
                mode = "cheek_4tile"
                w_max = 0.40
    elif dropped_forehead:
        active_tiles = (3, 4, 5, 6)
        mode = "cheek_4tile"
        w_max = 0.40

    # ---- STAGE 3: Unified Soft Multi-ROI Fusion ----
    if enable_cg:
        b_tag = "masked_t1" if (tier1_warm and pre.bundle_masked_t1 is not None) else "masked"
        bundle = pre.bundle_masked_t1 if b_tag == "masked_t1" else pre.bundle_masked
    else:
        b_tag = "raw"
        bundle = pre.bundle_raw

    s3_key = (b_tag, active_tiles, w_max, tier1_warm, enable_soft_7tile)
    if s3_key not in pre.stage3_cache:
        pre.stage3_cache[s3_key] = fuse_active_tiles_soft(
            bundle,
            active_tiles=active_tiles,
            w_max=w_max,
            tier1_warm=tier1_warm,
            soft_weighting=enable_soft_7tile,
        )
    bpm_acc, bpm_cand, s3_err, fused_trace, loo_snr_db, support_tiles = pre.stage3_cache[s3_key]
    if s3_err is not None or bpm_acc is None:
        return PipelineDecision(
            method=method,
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed="stage3_multi_roi",
            reasons=(s3_err or "low_snr",),
            ux_advisories=ux,
            p1_used=p1_used,
            diagnostics={"candidate_bpm": round(bpm_cand, 2), "loo_snr_db": round(loo_snr_db, 2), "support_tiles": support_tiles},
        )

    bpm_int = max(BPM_MIN_INT, min(BPM_MAX_INT, int(round(bpm_acc))))

    # ---- MANDATORY POST-CANDIDATE CROSS-STAGE VERIFICATION (Zero-Bypass Lock) ----
    # 1. Flicker Rules V1-V3 evaluated at bpm_int on the ACTIVE Stage-3 face trace(s)
    if enable_flicker and not (p1_bypass_bug and p1_used):
        pf_key = (b_tag, mode, bpm_int, enable_soft_7tile)
        if pf_key not in pre.post_flicker_cache:
            if mode == "upper_forehead_fallback":
                face_bands = {1: fused_trace, 2: fused_trace}
            elif mode == "cheek_4tile":
                face_bands = {2: fused_trace}
            else:
                fh_tr = [
                    (bundle.unit_traces[0][i] + bundle.unit_traces[1][i] + bundle.unit_traces[2][i]) / 3.0
                    for i in range(N_FRAMES)
                ]
                ch_tr = [
                    0.25 * (bundle.unit_traces[3][i] + bundle.unit_traces[4][i] + bundle.unit_traces[5][i] + bundle.unit_traces[6][i])
                    for i in range(N_FRAMES)
                ]
                face_bands = {1: fh_tr, 2: ch_tr}

            pre.post_flicker_cache[pf_key] = evaluate_flicker_rules_at_bpm(
                bpm_int,
                face_bands,
                pre.bg_res_rgb,
                pre.bg_res_y,
                pre.valid_bg_patches,
                pre.rs_resampled,
                pre.vfr_danger,
                basis,
                rs_cache=pre.rs_cache,
                bg_band_cache=pre.bg_band_cache,
            )
        fl_reasons, fl_diag = pre.post_flicker_cache[pf_key]
        if fl_reasons:
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage1_flicker",
                reasons=tuple(fl_reasons),
                ux_advisories=ux,
                p1_used=p1_used,
                diagnostics=fl_diag,
            )

    # 2. CG4 post-candidate spectral peak-match re-check at bpm_acc
    if enable_cg and check_cg4_peak_match(cg, bpm_acc):
        return PipelineDecision(
            method=method,
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed="stage1_cg",
            reasons=("monitor_glow",),
            ux_advisories=ux,
            p1_used=p1_used,
        )

    # 3. Jaw/Pose P0b/P0c candidate-peak collision against bpm_int
    if enable_jaw:
        peak_p0 = check_p0_kinematic_veto(kin, bpm_cand=bpm_int)
        if peak_p0:
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage2_jaw",
                reasons=tuple(peak_p0),
                ux_advisories=ux,
                p1_used=p1_used,
            )

    return PipelineDecision(
        method=method,
        accepted=True,
        bpm=bpm_acc,
        mode=mode,
        stage_failed=None,
        reasons=(),
        ux_advisories=ux,
        p1_used=p1_used,
        diagnostics={
            "loo_snr_db": round(loo_snr_db, 2),
            "support_tiles": support_tiles,
            "tier1_warm": tier1_warm,
            "vfr_danger": pre.vfr_danger,
            "awb_forehead_quorum_used": awb_fh_quorum_used,
            "cg5_blue_starved": cg.blue_starved,
            "cg5_1tile_deferred": cg5_1tile_deferred,
        },
    )


def evaluate_all_methods(trial: CompoundTrial, basis: FlickerSpectralBasis) -> Dict[str, PipelineDecision]:
    """Evaluate all 8 locked comparators/ablations on one trial sharing precomputation."""
    pre = precompute_trial(trial, basis)
    return {
        "legacy_3roi_pos": _eval_legacy_3roi(pre),
        "naive_parallel_and": _eval_naive_parallel_and(pre, basis),
        "ordered_composite": evaluate_ordered(pre, basis, "ordered_composite"),
        "ablation_no_flicker": evaluate_ordered(pre, basis, "ablation_no_flicker", enable_flicker=False),
        "ablation_no_cg": evaluate_ordered(pre, basis, "ablation_no_cg", enable_cg=False),
        "ablation_no_jaw_p0p1": evaluate_ordered(pre, basis, "ablation_no_jaw_p0p1", enable_jaw=False),
        "ablation_no_soft_7tile": evaluate_ordered(pre, basis, "ablation_no_soft_7tile", enable_soft_7tile=False),
        "ablation_p1_bypass_bug": evaluate_ordered(pre, basis, "ablation_p1_bypass_bug", p1_bypass_bug=True),
    }


def evaluate_v2_methods(trial: CompoundTrial, basis: FlickerSpectralBasis) -> Dict[str, PipelineDecision]:
    """Evaluate v1 vs v2 seam-fixed comparators & single-seam ablations sharing precomputation."""
    pre = precompute_trial(trial, basis)
    return {
        "legacy_3roi_pos": _eval_legacy_3roi(pre),
        "naive_parallel_and": _eval_naive_parallel_and(pre, basis),
        "v1_ordered_composite": evaluate_ordered(pre, basis, "v1_ordered_composite"),
        "v2_seam1_only": evaluate_ordered(pre, basis, "v2_seam1_only", fix_seam1_awb=True, fix_seam2_cg5=False),
        "v2_seam2_only": evaluate_ordered(pre, basis, "v2_seam2_only", fix_seam1_awb=False, fix_seam2_cg5=True),
        "v2_seam_fixed": evaluate_ordered(pre, basis, "v2_seam_fixed", fix_seam1_awb=True, fix_seam2_cg5=True),
    }
