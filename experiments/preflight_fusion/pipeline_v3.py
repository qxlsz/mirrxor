"""Composite Preflight v3: Multi-ROI v2.1 (5f53f5c) + Stage-2 & Seam-2 Repairs.

Implements the preregistered specification locked in `V3_PLAN.md` using pure Python 3
standard library only, leaving `pipeline.py`, `dsp.py`, `simulator.py`, `AUDIT_PLAN.md`,
`AUDIT_REPORT.md`, and `test_fusion_audit.py` byte-identical to `9777bbb`.

Directly targetable by the unmodified audit gate:
    FUSION_AUDIT_GATE=1 \
    FUSION_AUDIT_TARGET=experiments.preflight_fusion.pipeline_v3:evaluate_v3_target \
    python3 -m unittest experiments.preflight_fusion.test_fusion_audit.Gate
"""
from __future__ import annotations

from dataclasses import replace
import math
from operator import mul
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import dsp, pipeline
from .dsp import (
    BPM_MAX_INT,
    BPM_MIN_INT,
    FS,
    GRID,
    N_FRAMES,
    FlickerSpectralBasis,
    analyze_kinematic_spectrum,
    apply_interp_table,
    build_interp_table,
    detect_awb_step,
    linear_detrend,
    median_fast,
    percentile,
    reflect_boxcar,
    rms,
)
from .pipeline import (
    CG5_STATIC_THR,
    CG5_TILE_DYN_THR,
    CG5V2Assessment,
    KinematicSummary,
    PipelineDecision,
    PrecomputedTrial,
    _luma,
    _pair_chromatic_div,
    _resample_tile,
    _weighted_sum,
    assess_cg5_v2,
    check_cg4_peak_match,
    check_p0_kinematic_veto,
    check_stage1_ambient_flicker,
    classify_vfr_danger,
    compute_cg_observables,
    evaluate_flicker_rules_at_bpm,
    fuse_active_tiles_soft,
    lower_face_deformed,
    _check_patch_hygiene,
    _coarse_3roi,
    _coarse_f_clip,
    _extract_tile_bundle,
    _attach_tier1_gr,
    _log_series,
)
from .simulator import CompoundTrial, KinematicsData, TileRGB
from .stage3_v2 import EstimateResultV2, estimate_soft_quality_7tile_v2

TAU: float = 2.0 * math.pi

# Locked Stage-0 input & gap thresholds (V3_PLAN.md §2.1)
MAX_TIME_GAP_S: float = 0.55
MIN_WINDOW_END_S: float = 19.45
MIN_FINITE_FRAC: float = 0.85

# Locked Stage-2 post-candidate kinematic collision thresholds (V3_PLAN.md §2.3)
KIN_COLLISION_FLOORS: Tuple[Tuple[str, float], ...] = (
    ("d_jaw", 0.002),
    ("mar", 0.002),
    ("pitch_deg", 0.15),
    ("yaw_deg", 0.15),
)
KIN_COLLISION_CONC_MIN: float = 0.16
KIN_COLLISION_PROM_MIN: float = 6.0
KIN_COLLISION_BPM_MIN: int = 24
KIN_COLLISION_BPM_MAX: int = 186

# Precomputed Hann-weighted cos/sin basis for 1-BPM kinematic collision check (20..190 BPM, N=600)
_HANN_600: Tuple[float, ...] = tuple(dsp._HANN_600)
_HANN_600_E: float = float(dsp._HANN_600_E)
_KIN_COLLISION_COS: Dict[int, Tuple[float, ...]] = {}
_KIN_COLLISION_SIN: Dict[int, Tuple[float, ...]] = {}
for _bpm in range(20, 191):
    _w = TAU * _bpm / 1800.0
    _KIN_COLLISION_COS[_bpm] = tuple(_HANN_600[i] * math.cos(_w * i) for i in range(N_FRAMES))
    _KIN_COLLISION_SIN[_bpm] = tuple(_HANN_600[i] * math.sin(_w * i) for i in range(N_FRAMES))

_DEFAULT_BASIS: Optional[FlickerSpectralBasis] = None


def _get_default_basis() -> FlickerSpectralBasis:
    global _DEFAULT_BASIS
    if _DEFAULT_BASIS is None:
        _DEFAULT_BASIS = FlickerSpectralBasis()
    return _DEFAULT_BASIS


# ---------------------------------------------------------------------------
# Stage 0: Fail-Closed Input Validation & Unified Clock Alignment
# ---------------------------------------------------------------------------

def _bridge_missing(seq: Sequence[float], expected_len: int) -> Optional[List[float]]:
    """Bridge isolated missing samples (<= 15% non-finite) by linear interpolation; else None."""
    if len(seq) != expected_len or expected_len < 2:
        return None
    isfinite = math.isfinite
    good_idx = [i for i, v in enumerate(seq) if isfinite(v)]
    if len(good_idx) == expected_len:
        return list(seq)
    if len(good_idx) < MIN_FINITE_FRAC * expected_len:
        return None
    table = build_interp_table(range(expected_len), good_idx)
    return apply_interp_table(table, [seq[i] for i in good_idx])


def validate_and_align_trial(
    trial: CompoundTrial,
) -> Tuple[Optional[CompoundTrial], Optional[str], Optional[str]]:
    """Validate timestamps, color finiteness, landmark liveness, and align landmarks to GRID.

    Returns (aligned_trial, fail_stage, fail_reason). On failure, aligned_trial is None.
    """
    times = trial.times
    n_t = len(times)
    if n_t < 2 or not all(math.isfinite(t) for t in times):
        return None, "stage1_input", "temporal_gap_or_missing_input"
    steps = [b - a for a, b in zip(times, times[1:])]
    if min(steps) <= 0.0 or max(steps) > MAX_TIME_GAP_S or times[0] > MAX_TIME_GAP_S or times[-1] < MIN_WINDOW_END_S:
        return None, "stage1_input", "temporal_gap_or_missing_input"

    # Fail-closed on any non-finite value or malformed channel in color tiles
    isfinite = math.isfinite
    for tile_group in (trial.tiles_masked, trial.tiles_raw):
        if len(tile_group) != 7:
            return None, "stage1_input", "non_finite_color"
        for tile in tile_group:
            if len(tile) != 3:
                return None, "stage1_input", "non_finite_color"
            for ch in tile:
                if len(ch) != n_t or not all(isfinite(v) for v in ch):
                    return None, "stage1_input", "non_finite_color"

    # Validate & gap-bridge (<=15%) kinematic traces; fail-closed on >15% missing or frozen trace
    kin_filled: Dict[str, List[float]] = {}
    for name, seq in vars(trial.kin).items():
        bridged = _bridge_missing(seq, n_t)
        if bridged is None:
            return None, "stage2_jaw", "missing_landmarks"
        if max(bridged) == min(bridged):
            return None, "stage2_jaw", "frozen_landmarks"
        kin_filled[name] = bridged

    # Validate & gap-bridge (<=15%) background patches and rolling-shutter rows
    bg_filled: Dict[str, TileRGB] = {}
    for pname in ("L1", "R1", "L2", "R2"):
        if pname not in trial.bg_patches or len(trial.bg_patches[pname]) != 3:
            return None, "stage1_input", "missing_bg_or_rs_input"
        ch_list: List[List[float]] = []
        for ch in trial.bg_patches[pname]:
            bridged = _bridge_missing(ch, n_t)
            if bridged is None:
                return None, "stage1_input", "missing_bg_or_rs_input"
            ch_list.append(bridged)
        bg_filled[pname] = (ch_list[0], ch_list[1], ch_list[2])

    rs_filled: List[List[float]] = []
    for row in trial.rs_row_luma:
        bridged = _bridge_missing(row, n_t)
        if bridged is None:
            return None, "stage1_input", "missing_bg_or_rs_input"
        rs_filled.append(bridged)

    # Resample all kinematic traces onto the exact 600-frame 30 Hz color clock GRID
    table = build_interp_table(GRID, times)
    kin_aligned = KinematicsData(
        **{name: tuple(apply_interp_table(table, vals)) for name, vals in kin_filled.items()}
    )
    aligned = replace(
        trial,
        kin=kin_aligned,
        bg_patches=bg_filled,
        rs_row_luma=tuple(rs_filled),
    )
    return aligned, None, None


# ---------------------------------------------------------------------------
# Stage 1b Hardening: Seam-2 Forehead+Cheek Pair Divergence Guard
# ---------------------------------------------------------------------------

def assess_cg5_v3(
    cg: pipeline.CGObservables,
    tiles_masked: Sequence[TileRGB],
    coarse_masked: Sequence[TileRGB],
) -> CG5V2Assessment:
    """Blue-free CG5 with hardened Seam-2 1-tile isolation (blocks forehead+cheek pairs).

    Extends `assess_cg5_v2` by verifying that forehead sub-tiles (0, 1, 2) do not also
    exhibit a localized chromatic divergence (> CG5_TILE_DYN_THR or > CG5_STATIC_THR).
    Closes `pair_side_empty` directly at Stage 1 without silencing `edge_t05` (where 5%
    neighbor spill is ~0.00065 << 0.0055).
    """
    cg5 = assess_cg5_v2(cg, tiles_masked, coarse_masked)
    if not (cg5.coarse_hit and cg5.localized_1tile_geometry):
        return cg5

    blue_starved = cg5.blue_starved
    fh_rg: Dict[int, List[float]] = {}
    fh_bg: Dict[int, Optional[List[float]]] = {}
    for k in (0, 1, 2):
        rr, gg, bb = tiles_masked[k]
        lr, lg = _log_series(rr), _log_series(gg)
        fh_rg[k] = [lr[t] - lg[t] for t in range(N_FRAMES)]
        if not blue_starved:
            lb = _log_series(bb)
            fh_bg[k] = [lb[t] - lg[t] for t in range(N_FRAMES)]
        else:
            fh_bg[k] = None

    fh_diverged = False
    for a, b in ((0, 1), (1, 2), (0, 2)):
        st, dy = _pair_chromatic_div(fh_rg[a], fh_bg[a], fh_rg[b], fh_bg[b], blue_starved)
        if dy > CG5_TILE_DYN_THR or st > CG5_STATIC_THR:
            fh_diverged = True
            break

    if fh_diverged:
        return replace(cg5, localized_1tile_geometry=False)
    return cg5


# ---------------------------------------------------------------------------
# Stage 2 Repairs: Crash-Free Kinematics Summary & Collision Check
# ---------------------------------------------------------------------------

def summarize_kinematics_v3(trial: CompoundTrial, tiles_pos_rms: Sequence[float]) -> KinematicSummary:
    """Crash-free kinematic summary: drops the 0.70-deg rms_skip_thr shortcut so spectra are never empty."""
    kin = trial.kin
    (
        jaw_rms, jaw_c_rms, jaw_chew_c, jaw_chew_p, _, _, _, _, jaw_pwr, jaw_e, jaw_med,
    ) = analyze_kinematic_spectrum(kin.d_jaw, fast_10hz=False, rms_skip_thr=0.0)
    (
        mar_rms, mar_c_rms, mar_chew_c, mar_chew_p, _, _, _, _, mar_pwr, mar_e, mar_med,
    ) = analyze_kinematic_spectrum(kin.mar, fast_10hz=False, rms_skip_thr=0.0)

    lip_rms = rms(linear_detrend(kin.lip_strain))
    lip_mean_abs = sum(abs(v) for v in kin.lip_strain) / N_FRAMES

    brow_rms, brow_c_rms, *_ = analyze_kinematic_spectrum(kin.brow_height, fast_10hz=True, rms_skip_thr=0.0)
    brow_med = statistics.median(kin.brow_height)
    brow_p95_dev = percentile([abs(v - brow_med) for v in kin.brow_height], 95.0)

    (
        _, pitch_c_rms, _, _, _, _, pitch_pk_c, pitch_pk_p, pitch_pwr, pitch_e, pitch_med,
    ) = analyze_kinematic_spectrum(kin.pitch_deg, fast_10hz=True, rms_skip_thr=0.0)
    (
        _, yaw_c_rms, _, _, _, _, yaw_pk_c, yaw_pk_p, yaw_pwr, yaw_e, yaw_med,
    ) = analyze_kinematic_spectrum(kin.yaw_deg, fast_10hz=True, rms_skip_thr=0.0)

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


def moves_with_v3(trace: Sequence[float], bpm: float, floor: float) -> bool:
    """True iff resampled landmark trace is rhythmic at bpm, 0.5*bpm (down to 24 BPM), or 2*bpm."""
    x = linear_detrend(trace)
    mx = sum(x) / N_FRAMES
    xc = [v - mx for v in x]
    energy = sum((h * v) ** 2 for h, v in zip(_HANN_600, x))
    if energy <= 1e-18:
        return False

    # Compute only the bins needed for the median (42..180:3) and the three target windows
    needed: set[int] = set(range(42, 181, 3))
    target_windows: List[List[int]] = []
    for rate, slack in ((bpm, 4), (0.5 * bpm, 3), (2.0 * bpm, 4)):
        center = int(round(rate))
        around = [r for r in range(center - slack, center + slack + 1) if KIN_COLLISION_BPM_MIN <= r <= KIN_COLLISION_BPM_MAX]
        if around:
            target_windows.append(around)
            lo_r = max(20, around[0] - 4)
            hi_r = min(190, around[-1] + 4)
            needed.update(range(lo_r, hi_r + 1))

    power: Dict[int, float] = {}
    for r in needed:
        re = sum(map(mul, xc, _KIN_COLLISION_COS[r]))
        im = sum(map(mul, xc, _KIN_COLLISION_SIN[r]))
        power[r] = re * re + im * im

    middle = median_fast([power[r] for r in range(42, 181, 3)])
    energy_scale = 900.0 * energy
    rms_denom = 900.0 * _HANN_600_E

    for around in target_windows:
        best = max(around, key=power.__getitem__)
        lobe = sum(power[r] for r in range(best - 4, best + 5))
        pk5 = sum(power[r] for r in range(best - 2, best + 3)) * 0.2
        if (
            lobe >= KIN_COLLISION_CONC_MIN * energy_scale
            and pk5 >= KIN_COLLISION_PROM_MIN * middle
            and math.sqrt(lobe / rms_denom) >= floor
        ):
            return True
    return False


def check_kinematic_collision_v3(kin_data: KinematicsData, bpm: float) -> Optional[str]:
    """Return refusal reason if jaw, mouth, pitch, or yaw moves rhythmically at bpm / 0.5x / 2x."""
    for name, floor in KIN_COLLISION_FLOORS:
        if moves_with_v3(getattr(kin_data, name), bpm, floor):
            return f"{name}_moves_at_the_reading"
    return None


# ---------------------------------------------------------------------------
# Precomputation & Unified Composite Preflight v3 Evaluation
# ---------------------------------------------------------------------------

def precompute_trial_v3(
    trial: CompoundTrial,
    basis: FlickerSpectralBasis,
    *,
    repair_stage2: bool = True,
) -> Tuple[Optional[PrecomputedTrial], Optional[str], Optional[str]]:
    """Validate/align inputs (when repair_stage2=True) and precompute trial observables."""
    if repair_stage2:
        aligned, fail_stage, fail_reason = validate_and_align_trial(trial)
        if aligned is None:
            return None, fail_stage, fail_reason
    else:
        aligned = trial

    table = build_interp_table(GRID, aligned.times)
    tiles_raw_res = tuple(_resample_tile(table, t) for t in aligned.tiles_raw)
    tiles_masked_res = tuple(_resample_tile(table, t) for t in aligned.tiles_masked)
    coarse_raw = _coarse_3roi(tiles_raw_res)
    coarse_masked = _coarse_3roi(tiles_masked_res)
    f_clip_3 = _coarse_f_clip(aligned.tile_f_clip)

    bg_res_rgb: Dict[str, TileRGB] = {}
    bg_res_y: Dict[str, List[float]] = {}
    valid_patches: List[str] = []
    for pname in ("L1", "R1", "L2", "R2"):
        rgb = _resample_tile(table, aligned.bg_patches[pname])
        y = _luma(*rgb)
        bg_res_rgb[pname] = rgb
        bg_res_y[pname] = y
        if _check_patch_hygiene(aligned.bg_hygiene[pname], y):
            valid_patches.append(pname)

    ntsc_y = None
    if valid_patches:
        inv_v = 1.0 / len(valid_patches)
        ntsc_y = [sum(bg_res_y[p][i] for p in valid_patches) * inv_v for i in range(N_FRAMES)]
    vfr_danger, measured_fps = classify_vfr_danger(aligned.times, ntsc_y, basis)
    rs_resampled = tuple(apply_interp_table(table, row) for row in aligned.rs_row_luma)

    cg = compute_cg_observables(coarse_masked, f_clip_3, (bg_res_rgb["L2"], bg_res_rgb["R2"]))

    bundle_masked = _extract_tile_bundle(tiles_masked_res, tier1_warm=False)
    bundle_masked_t1 = _attach_tier1_gr(tiles_masked_res, bundle_masked) if cg.tier1_warm else None

    any_clip = any(v > 0.0 for v in f_clip_3)
    bundle_raw = _extract_tile_bundle(tiles_raw_res, tier1_warm=False) if any_clip else bundle_masked

    if repair_stage2:
        kin = summarize_kinematics_v3(aligned, bundle_masked.raw_rms)
    else:
        kin = pipeline.summarize_kinematics(aligned, bundle_masked.raw_rms)

    pre = PrecomputedTrial(
        trial=aligned,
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
    return pre, None, None


def _avg_wall_rgb(bg_res_rgb: Dict[str, TileRGB]) -> TileRGB:
    """Average all 4 resampled background wall patches (L1, R1, L2, R2) for Stage-3 bg hook."""
    return (
        [0.25 * (bg_res_rgb["L1"][0][i] + bg_res_rgb["R1"][0][i] + bg_res_rgb["L2"][0][i] + bg_res_rgb["R2"][0][i]) for i in range(N_FRAMES)],
        [0.25 * (bg_res_rgb["L1"][1][i] + bg_res_rgb["R1"][1][i] + bg_res_rgb["L2"][1][i] + bg_res_rgb["R2"][1][i]) for i in range(N_FRAMES)],
        [0.25 * (bg_res_rgb["L1"][2][i] + bg_res_rgb["R1"][2][i] + bg_res_rgb["L2"][2][i] + bg_res_rgb["R2"][2][i]) for i in range(N_FRAMES)],
    )


def evaluate_v3_from_pre(
    pre: PrecomputedTrial,
    basis: FlickerSpectralBasis,
    *,
    method: str = "v3_composite",
    repair_stage2: bool = True,
    use_stage3_v2: bool = True,
) -> PipelineDecision:
    """Execute Composite Preflight v3 (or Stage-2-only / Stage-3-only ablation) from PrecomputedTrial."""
    cg = pre.cg
    kin = pre.kin
    ux = cg.ux_advisories

    # ---- STAGE 1: Ambient Flicker & Capture Gates (Unconditional Fail-Closed) ----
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

    reasons_cg: List[str] = []
    lfd = lower_face_deformed(kin, robust_1tile=True)
    awb_fh_quorum_used = False
    if lfd and (not cg.dropped_forehead):
        awb_fh_quorum_used = True
        if pre.awb_step_forehead_cache is None:
            pre.awb_step_forehead_cache = detect_awb_step(
                (pre.tiles_masked_res[0], pre.tiles_masked_res[1], pre.tiles_masked_res[2])
            )
        awb_hit = pre.awb_step_forehead_cache
    else:
        awb_hit = cg.awb_step_masked
    if awb_hit:
        reasons_cg.append("awb_step")

    for r in cg.pre_reasons:
        if r not in ("awb_step", "spatial_lighting_gradient"):
            reasons_cg.append(r)

    cg5_v2 = assess_cg5_v3(cg, pre.tiles_masked_res, pre.coarse_masked) if repair_stage2 else assess_cg5_v2(
        cg, pre.tiles_masked_res, pre.coarse_masked
    )
    cg5_1tile_deferred = False
    if cg5_v2.coarse_hit:
        if cg5_v2.localized_1tile_geometry:
            cg5_1tile_deferred = True
        else:
            reasons_cg.append("spatial_lighting_gradient")

    if reasons_cg:
        return PipelineDecision(
            method=method,
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed="stage1_cg",
            reasons=tuple(reasons_cg),
            ux_advisories=ux,
            diagnostics={
                "awb_forehead_quorum_used": awb_fh_quorum_used,
                "cg5_blue_starved": cg.blue_starved,
                "cg5_1tile_deferred": cg5_1tile_deferred,
                "cg5_eff_dyn": round(cg5_v2.eff_dyn, 5),
                "cg5_min_pair_dyn": round(cg5_v2.min_pair_dyn, 5),
                "cg5_n_div_dyn": cg5_v2.n_div_dyn,
            },
        )

    dropped_forehead = cg.dropped_forehead
    tier1_warm = cg.tier1_warm

    # ---- STAGE 2: Repaired Anatomical Kinematics Gate & ROI Routing ----
    if kin.yaw_p90_abs > 28.0 or kin.pitch_p90_abs > 25.0 or kin.ang_vel_p90 > 22.0:
        return PipelineDecision(
            method=method,
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed="stage2_jaw",
            reasons=("head_turn",),
            ux_advisories=ux,
        )

    global_p0 = check_p0_kinematic_veto(kin, bpm_cand=None)
    if global_p0:
        return PipelineDecision(
            method=method,
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed="stage2_jaw",
            reasons=tuple(global_p0),
            ux_advisories=ux,
        )

    active_tiles: Tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)
    mode = "full_7tile"
    w_max = 0.35
    p1_used = False

    if lfd:
        guard_reasons: List[str] = []
        if dropped_forehead or kin.forehead_skin_p10 < 0.80:
            guard_reasons.append("forehead_occluded")
        if kin.brow_rms > 0.015 or kin.brow_cardiac_rms > 0.010 or kin.brow_p95_dev > 0.040:
            guard_reasons.append("brow_furrow_motion")
        if kin.yaw_p90_abs > 25.0 or kin.pitch_p90_abs > 20.0 or kin.ang_vel_p90 > 18.0:
            guard_reasons.append("head_turn")
        if guard_reasons:
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage2_jaw",
                reasons=tuple(guard_reasons),
                ux_advisories=ux,
            )
        p1_used = True
        mode = "upper_forehead_fallback"
        if not use_stage3_v2:
            active_tiles = (0, 1, 2)
            w_max = 0.50
    else:
        if (not dropped_forehead) and kin.forehead_skin_p10 < 0.70:
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage2_jaw",
                reasons=("forehead_occluded",),
                ux_advisories=ux,
            )
        if kin.brow_rms > 0.020 or kin.brow_cardiac_rms > 0.014:
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage2_jaw",
                reasons=("brow_furrow_motion",),
                ux_advisories=ux,
            )
        if dropped_forehead:
            mode = "cheek_4tile"
            if not use_stage3_v2:
                active_tiles = (3, 4, 5, 6)
                w_max = 0.40

    # ---- STAGE 3: Multi-ROI v2.1 (always all 7 tiles!) or v2 Ablation ----
    est_v2: Optional[EstimateResultV2] = None
    if use_stage3_v2:
        wall_rgb = _avg_wall_rgb(pre.bg_res_rgb)
        # Always pass all 7 masked tiles cleanly so talking is never silenced and 2-tile forehead light is outvoted
        est_v2 = estimate_soft_quality_7tile_v2(
            list(pre.tiles_masked_res),
            fs=FS,
            bg_rgb=wall_rgb,
            jaw_trace=pre.trial.kin.d_jaw,
            lower_face_active=(p1_used and repair_stage2),
            blue_starved=(cg.blue_starved and repair_stage2),
        )
        bpm_acc = est_v2.bpm
        bpm_cand = est_v2.candidate_bpm
        s3_err = est_v2.reason
        fused_trace = _weighted_sum([pre.bundle_masked.unit_traces[k] for k in range(7)], est_v2.weights)
        loo_snr_db = est_v2.loo_snr_db if est_v2.loo_snr_db is not None else -12.0
        support_tiles = est_v2.support_tiles if est_v2.support_tiles is not None else 0
    else:
        bundle = pre.bundle_masked_t1 if (tier1_warm and pre.bundle_masked_t1 is not None) else pre.bundle_masked
        bpm_acc, bpm_cand, s3_err, fused_trace, loo_snr_db, support_tiles = fuse_active_tiles_soft(
            bundle,
            active_tiles=active_tiles,
            w_max=w_max,
            tier1_warm=tier1_warm,
            soft_weighting=True,
        )

    if s3_err is not None or bpm_acc is None:
        diag_s3: Dict[str, Any] = {
            "candidate_bpm": round(bpm_cand, 2),
            "loo_snr_db": round(loo_snr_db, 2),
            "support_tiles": support_tiles,
        }
        if est_v2 is not None:
            diag_s3["votes"] = (est_v2.votes_for, est_v2.votes_against, est_v2.votes_abstain)
            diag_s3["bvp_chr_purity"] = round(est_v2.bvp_chr_purity, 3)
        return PipelineDecision(
            method=method,
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed="stage3_multi_roi",
            reasons=(s3_err or "low_snr",),
            ux_advisories=ux,
            p1_used=p1_used,
            diagnostics=diag_s3,
        )

    bpm_int = max(BPM_MIN_INT, min(BPM_MAX_INT, int(round(bpm_acc))))

    # ---- MANDATORY POST-CANDIDATE CROSS-STAGE VERIFICATION (Zero-Bypass Lock) ----
    # 1. Flicker Rules V1-V3 evaluated at bpm_int on Stage-3 active trace(s)
    if mode == "upper_forehead_fallback":
        face_bands = {1: fused_trace, 2: fused_trace}
    elif mode == "cheek_4tile":
        face_bands = {2: fused_trace}
    else:
        bundle_ref = pre.bundle_masked
        fh_tr = [
            (bundle_ref.unit_traces[0][i] + bundle_ref.unit_traces[1][i] + bundle_ref.unit_traces[2][i]) / 3.0
            for i in range(N_FRAMES)
        ]
        ch_tr = [
            0.25 * (
                bundle_ref.unit_traces[3][i]
                + bundle_ref.unit_traces[4][i]
                + bundle_ref.unit_traces[5][i]
                + bundle_ref.unit_traces[6][i]
            )
            for i in range(N_FRAMES)
        ]
        face_bands = {1: fh_tr, 2: ch_tr}

    fl_reasons, fl_diag = evaluate_flicker_rules_at_bpm(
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
    if check_cg4_peak_match(cg, bpm_acc):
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

    # 3. Stage-2 P0b/P0c candidate-peak collision against bpm_int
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

    # 4. Stage-2 repaired all-amplitude rhythm collision check (bpm, 0.5x down to 24 BPM, 2x)
    if repair_stage2:
        coll_reason = check_kinematic_collision_v3(pre.trial.kin, bpm_acc)
        if coll_reason is not None:
            return PipelineDecision(
                method=method,
                accepted=False,
                bpm=None,
                mode="vetoed",
                stage_failed="stage2_jaw",
                reasons=(coll_reason,),
                ux_advisories=ux,
                p1_used=p1_used,
            )

    diag_ok: Dict[str, Any] = {
        "loo_snr_db": round(loo_snr_db, 2),
        "support_tiles": support_tiles,
        "tier1_warm": tier1_warm,
        "vfr_danger": pre.vfr_danger,
        "awb_forehead_quorum_used": awb_fh_quorum_used,
        "cg5_blue_starved": cg.blue_starved,
        "cg5_1tile_deferred": cg5_1tile_deferred,
    }
    if est_v2 is not None:
        diag_ok["votes"] = (est_v2.votes_for, est_v2.votes_against, est_v2.votes_abstain)
        diag_ok["bvp_chr_purity"] = round(est_v2.bvp_chr_purity, 3)

    return PipelineDecision(
        method=method,
        accepted=True,
        bpm=bpm_acc,
        mode=mode,
        stage_failed=None,
        reasons=(),
        ux_advisories=ux,
        p1_used=p1_used,
        diagnostics=diag_ok,
    )


def evaluate_v3(
    trial: CompoundTrial,
    basis: Optional[FlickerSpectralBasis] = None,
    *,
    method: str = "v3_composite",
    repair_stage2: bool = True,
    use_stage3_v2: bool = True,
) -> PipelineDecision:
    """Evaluate Composite Preflight v3 (or Stage-2-only / Stage-3-only ablation) on one trial."""
    b = basis or _get_default_basis()
    pre, fail_stage, fail_reason = precompute_trial_v3(trial, b, repair_stage2=repair_stage2)
    if pre is None:
        return PipelineDecision(
            method=method,
            accepted=False,
            bpm=None,
            mode="vetoed",
            stage_failed=fail_stage or "stage1_input",
            reasons=(fail_reason or "missing_input",),
        )
    return evaluate_v3_from_pre(
        pre,
        b,
        method=method,
        repair_stage2=repair_stage2,
        use_stage3_v2=use_stage3_v2,
    )


def evaluate_v3_target(
    trial: CompoundTrial,
    basis: Optional[FlickerSpectralBasis] = None,
) -> PipelineDecision:
    """Entry point for unmodified FUSION_AUDIT_GATE=1 FUSION_AUDIT_TARGET."""
    return evaluate_v3(trial, basis, method="v3_composite", repair_stage2=True, use_stage3_v2=True)


def evaluate_v3_stage2_only(
    trial: CompoundTrial,
    basis: Optional[FlickerSpectralBasis] = None,
) -> PipelineDecision:
    """Ablation: repaired Stage 0/1/2 with original v2 Stage 3 (`fuse_active_tiles_soft`)."""
    return evaluate_v3(trial, basis, method="v3_stage2_only", repair_stage2=True, use_stage3_v2=False)


def evaluate_v3_stage3_only(
    trial: CompoundTrial,
    basis: Optional[FlickerSpectralBasis] = None,
) -> PipelineDecision:
    """Ablation: multi-ROI v2.1 on all 7 tiles behind original unrepaired Stage 1/2."""
    return evaluate_v3(trial, basis, method="v3_stage3_only", repair_stage2=False, use_stage3_v2=True)
