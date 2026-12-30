"""Pure-stdlib implementation of MirrXor baselines and Fail-Closed Flicker Veto Rules V1-V4."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .dsp import (
    BPM_BINS,
    GRID,
    GRID_N,
    SpectralBasis,
    apply_interp_table,
    boxcar3x2_decimate3,
    build_interp_table,
    chrom_trace,
    mean,
    median,
    percentile,
    pos_trace,
    reflect_boxcar,
    std_pop,
)
from .simulator import PatchHygieneSample, SyntheticWindow

# Exact Section 1.3 VFR danger bands from 373f075:docs/led-pwm-flicker-aliasing.md
VFR_DANGER_BANDS: Tuple[Tuple[float, float], ...] = (
    # 100 Hz (k=4, 5, 7)
    (24.250, 24.825), (25.175, 25.750),
    (19.400, 19.860), (20.140, 20.600),
    (14.386, 14.714),
    # 120 Hz (k=4, 5, 6, 8)
    (29.250, 29.825), (30.175, 30.750),
    (23.400, 23.860), (24.140, 24.600),
    (19.500, 19.883), (20.117, 20.500),
    (14.625, 14.912), (15.088, 15.375),
    # 150 Hz (k=5, 6, 10)
    (29.400, 29.860), (30.140, 30.600),
    (24.500, 24.883), (25.117, 25.500),
    (14.700, 14.930), (15.070, 15.300),
    # 180 Hz (k=6, 7, 9, 12)
    (29.500, 29.883), (30.117, 30.500),
    (25.286, 25.614), (25.814, 26.143),
    (19.667, 19.922), (20.078, 20.333),
    (14.750, 14.942),
    # 200 Hz (k=7, 8, 10)
    (28.143, 28.471), (28.671, 29.000),
    (24.625, 24.913), (25.087, 25.375),
    (19.700, 19.930), (20.070, 20.300),
    # 240 Hz (k=8, 10, 12)
    (29.625, 29.913), (30.087, 30.375),
    (23.700, 23.930), (24.070, 24.300),
    (19.750, 19.942), (20.058, 20.250),
    # 300 Hz (k=10, 12, 15)
    (29.700, 29.930), (30.070, 30.300),
    (24.750, 24.942), (25.058, 25.250),
    (19.800, 19.953), (20.047, 20.200),
    # 50 Hz asymmetric cinema/AE 24.00 / 23.976 fps +/- 0.15 Hz (Section 4.3)
    (23.826, 24.150),
)

OUTSIDE_BAND_BINS: Tuple[int, ...] = tuple(range(30, 211))
NTSC_BEAT_BINS: Tuple[int, ...] = tuple(range(6, 22))


@dataclass
class VetoConfig:
    """Configuration toggling verbatim (373f075), preregistered calibrated, and Stage-2 unified-floor Rules V1-V4."""

    enable_v1: bool = True
    enable_v2: bool = True
    enable_v3: bool = True
    enable_v4_tightening: bool = True
    v1_rms_floor_nominal: float = 0.0
    v1_rms_floor_vfr: float = 0.0
    v2_bilateral_guard: bool = False
    v3_ratio_nominal: float = 12.0
    v3_ratio_vfr: float = 8.0
    v3_rms_floor_nominal: float = 0.0
    v3_rms_floor_vfr: float = 0.0


VERBATIM_CONFIG = VetoConfig(
    enable_v1=True,
    enable_v2=True,
    enable_v3=True,
    enable_v4_tightening=True,
    v1_rms_floor_nominal=0.0,
    v1_rms_floor_vfr=0.0,
    v2_bilateral_guard=False,
    v3_ratio_nominal=12.0,
    v3_ratio_vfr=8.0,
    v3_rms_floor_nominal=0.0,
    v3_rms_floor_vfr=0.0,
)

CALIBRATED_CONFIG = VetoConfig(
    enable_v1=True,
    enable_v2=True,
    enable_v3=True,
    enable_v4_tightening=True,
    v1_rms_floor_nominal=0.0,
    v1_rms_floor_vfr=0.0,
    v2_bilateral_guard=True,
    v3_ratio_nominal=16.0,
    v3_ratio_vfr=13.5,
    v3_rms_floor_nominal=0.0015,
    v3_rms_floor_vfr=0.0010,
)

# Stage-2 post-hoc follow-up (validated on held-out seed split):
# Applies Rule V2's existing 0.0015 / 0.0010 AC/DC quantization floor uniformly to Rule V1 too.
UNIFIED_FLOOR_CONFIG = VetoConfig(
    enable_v1=True,
    enable_v2=True,
    enable_v3=True,
    enable_v4_tightening=True,
    v1_rms_floor_nominal=0.0015,
    v1_rms_floor_vfr=0.0010,
    v2_bilateral_guard=True,
    v3_ratio_nominal=16.0,
    v3_ratio_vfr=13.5,
    v3_rms_floor_nominal=0.0015,
    v3_rms_floor_vfr=0.0010,
)


@dataclass
class EstimateResult:
    bpm: Optional[int]
    pos_bpm: Optional[int]
    reasons: List[str]
    quality: float
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class _BandEvidence:
    has_l: bool
    has_r: bool
    v1_pairs: List[Tuple[float, float]]  # (E_bg, SNR_bg) for Y_bg and P_bg
    v2_max_msc: float
    v2_rms: float
    lr_msc: float
    both_sides_v1_ok: bool
    v2_l_msc: float
    v2_r_msc: float
    v2_l_rms: float
    v2_r_rms: float


@dataclass
class WindowVetoContext:
    """Shared precomputed evidence per window for fast multi-config evaluation."""

    base_pos: EstimateResult
    valid_patches: List[str]
    bg_unavailable: bool
    vfr_danger_raw: bool
    vfr_meta: Dict[str, Any]
    bands: List[_BandEvidence]
    rs_ratio: float
    rs_rms: float


def _resample_rgb_with_table(
    table: Sequence[Tuple[int, int, float]], rgb_seq: Sequence[Tuple[float, float, float]]
) -> Tuple[List[float], List[float], List[float]]:
    r = [p[0] for p in rgb_seq]
    g = [p[1] for p in rgb_seq]
    b = [p[2] for p in rgb_seq]
    return (
        apply_interp_table(table, r),
        apply_interp_table(table, g),
        apply_interp_table(table, b),
    )


def _luma_series(r: Sequence[float], g: Sequence[float], b: Sequence[float]) -> List[float]:
    return [0.299 * r[i] + 0.587 * g[i] + 0.114 * b[i] for i in range(len(r))]


def check_patch_hygiene(
    sample: PatchHygieneSample, resampled_y: Sequence[float]
) -> Tuple[bool, List[str]]:
    """Step B patch hygiene check (373f075 §4.2)."""
    fails: List[str] = []
    if not (20.0 <= sample.median_y <= 235.0) or sample.clipped_frac >= 0.05:
        fails.append("clipped")
    if sample.sobel_max_grad > 25.0:
        fails.append("shadow_edge")
    if sample.skin_frac > 0.05:
        fails.append("skin")
    if sample.valid_pixel_count < 256 or sample.valid_frame_frac < 0.85:
        fails.append("low_support")
    if sample.temporal_mad >= 8.0:
        fails.append("nonstationary_mad")
    if fails:
        return False, fails
    smooth = reflect_boxcar(resampled_y, 7)
    diffs = [abs(smooth[i + 1] - smooth[i]) for i in range(len(smooth) - 1)]
    if percentile(diffs, 95.0) >= 3.0:
        fails.append("nonstationary_jump")
    return len(fails) == 0, fails


def _in_vfr_danger_band(fps: float) -> bool:
    for lo, hi in VFR_DANGER_BANDS:
        if lo <= fps <= hi:
            return True
    return False


def classify_vfr_danger(
    times: Sequence[float],
    bg_y_for_ntsc: Optional[Sequence[float]],
    basis: SpectralBasis,
) -> Tuple[bool, Dict[str, Any]]:
    """Step C / Rule V4 pre-resample VFR danger-zone classifier (373f075 §4.3)."""
    dts = [times[i + 1] - times[i] for i in range(len(times) - 1) if times[i + 1] > times[i]]
    if not dts:
        return True, {"measured_fps": 0.0, "iqr_ratio": 1.0, "ntsc_beat_snr": 0.0}
    med_dt = median(dts)
    measured_fps = 1.0 / med_dt if med_dt > 0.0 else 0.0
    iqr_dt = percentile(dts, 75.0) - percentile(dts, 25.0)
    iqr_ratio = iqr_dt / med_dt if med_dt > 0.0 else 0.0

    sub_fps: List[float] = []
    for s0 in (0.0, 5.0, 10.0, 15.0):
        sub_dts = [
            times[i + 1] - times[i]
            for i in range(len(times) - 1)
            if s0 <= times[i] < s0 + 5.0 and times[i + 1] > times[i]
        ]
        if sub_dts:
            m_sub = median(sub_dts)
            if m_sub > 0.0:
                sub_fps.append(1.0 / m_sub)

    band_hit = _in_vfr_danger_band(measured_fps) or any(_in_vfr_danger_band(f) for f in sub_fps)
    jitter_hit = iqr_ratio > 0.03

    ntsc_beat_snr = 0.0
    ntsc_hit = False
    if abs(measured_fps - 29.970) < 0.02 and bg_y_for_ntsc is not None:
        p_low = basis.power600(bg_y_for_ntsc, NTSC_BEAT_BINS)
        vals = list(p_low.values())
        med_p = median(vals)
        if med_p > 1e-18:
            ntsc_beat_snr = max(vals) / med_p
            if ntsc_beat_snr > 4.0:
                ntsc_hit = True

    danger = band_hit or jitter_hit or ntsc_hit
    return danger, {
        "measured_fps": round(measured_fps, 4),
        "iqr_ratio": round(iqr_ratio, 5),
        "band_hit": band_hit,
        "jitter_hit": jitter_hit,
        "ntsc_beat_snr": round(ntsc_beat_snr, 3),
        "ntsc_hit": ntsc_hit,
    }


def _winsorize(xs: Sequence[float]) -> List[float]:
    med_abs = median([abs(v) for v in xs])
    lim = 5.0 * med_abs + 1e-8
    return [lim if v > lim else (-lim if v < -lim else v) for v in xs]


def _extract_core_estimate(
    face_resampled: List[Tuple[List[float], List[float], List[float]]],
    basis: SpectralBasis,
    method: str = "pos",
    need_reg_traces: bool = False,
) -> Tuple[EstimateResult, List[List[float]]]:
    """Run MirrXor-aligned POS or CHROM estimator + standard pulse/pulse.py quality gates."""
    r0, g0, b0 = face_resampled[0]
    r1, g1, b1 = face_resampled[1]
    r2, g2, b2 = face_resampled[2]
    pool_raw_r = [(a + b + c) / 3.0 for a, b, c in zip(r0, r1, r2)]
    pool_raw_g = [(a + b + c) / 3.0 for a, b, c in zip(g0, g1, g2)]
    pool_raw_b = [(a + b + c) / 3.0 for a, b, c in zip(b0, b1, b2)]

    for ch in (pool_raw_r, pool_raw_g, pool_raw_b):
        sm = reflect_boxcar(ch, 7)
        diffs = [abs(sm[i + 1] - sm[i]) for i in range(GRID_N - 1)]
        if percentile(diffs, 95.0) > 3.0:
            return EstimateResult(None, None, ["color_jump"], 0.0), []

    if method == "chrom":
        raw_trace = chrom_trace(pool_raw_r, pool_raw_g, pool_raw_b)
    else:
        raw_trace = pos_trace(pool_raw_r, pool_raw_g, pool_raw_b)

    amp = std_pop(raw_trace)
    bpm, outside_peak, pooled_local, _ = basis.peak_and_local_spectrum(raw_trace, check_outside=True)

    # Early fail-closed short-circuit before per-ROI extraction when baseline already rejects.
    early_reason: Optional[str] = None
    if amp < 1e-4:
        early_reason = "flat"
    elif outside_peak < 42 or outside_peak > 180:
        early_reason = "outside_band"
    elif not (55 <= bpm <= 165):
        early_reason = "edge"
    elif pooled_local < 0.16 and not need_reg_traces:
        early_reason = "pos_disagreement"

    if early_reason is not None:
        return (
            EstimateResult(
                bpm=None,
                pos_bpm=None,
                reasons=[early_reason],
                quality=0.0,
                metadata={"candidate_bpm": bpm, "pooled_local": round(pooled_local, 4)},
            ),
            [],
        )

    sm_rois = [
        (reflect_boxcar(r, 5), reflect_boxcar(g, 5), reflect_boxcar(b, 5))
        for r, g, b in face_resampled
    ]
    if method == "chrom":
        reg_traces = [_winsorize(chrom_trace(r, g, b)) for r, g, b in sm_rois]
    else:
        reg_traces = [_winsorize(pos_trace(r, g, b)) for r, g, b in sm_rois]

    phase_bins = list(range(max(42, bpm - 2), min(180, bpm + 2) + 1))
    reg_ffts = [basis.dft600_complex(rt, phase_bins) for rt in reg_traces]
    max_phase = 0.0
    for k in phase_bins:
        z_mean = (reg_ffts[0][k] + reg_ffts[1][k] + reg_ffts[2][k]) / 3.0
        pow_mean = (abs(reg_ffts[0][k]) ** 2 + abs(reg_ffts[1][k]) ** 2 + abs(reg_ffts[2][k]) ** 2) / 3.0
        coh = (abs(z_mean) ** 2) / (pow_mean if pow_mean > 1e-15 else 1e-15)
        if coh > max_phase:
            max_phase = coh

    dec_regs = [boxcar3x2_decimate3(rt) for rt in reg_traces]
    first_specs = [basis.half_window_normalized_from_dec(dr[:100], phase_bins) for dr in dec_regs]
    last_specs = [basis.half_window_normalized_from_dec(dr[100:], phase_bins) for dr in dec_regs]
    support_sum = 0.0
    for k in phase_bins:
        support_sum += (
            min(first_specs[0][k], last_specs[0][k])
            + min(first_specs[1][k], last_specs[1][k])
            + min(first_specs[2][k], last_specs[2][k])
        ) / 3.0

    reg_locals = [basis.local_energy_and_snr_from_dec(dr, bpm)[0] for dr in dec_regs]
    quality = median(reg_locals)

    reason: Optional[str] = None
    if max_phase < 0.60 or support_sum < 0.025:
        reason = "unstable"
    elif pooled_local < 0.16:
        reason = "pos_disagreement"
    elif quality < 0.065 or max(pooled_local, max(reg_locals)) < 0.16:
        reason = "weak_consensus"

    res = EstimateResult(
        bpm=None if reason else bpm,
        pos_bpm=None if reason else bpm,
        reasons=[reason] if reason else [],
        quality=round(quality, 6),
        metadata={
            "candidate_bpm": bpm,
            "phase_coh": round(max_phase, 4),
            "support": round(support_sum, 4),
            "pooled_local": round(pooled_local, 4),
        },
    )
    return res, reg_traces


def _peak_and_snr(spec: Dict[int, float], bpm: int) -> Tuple[float, float]:
    lo = max(42, bpm - 3)
    hi = min(180, bpm + 3)
    local_e = sum(spec[k] for k in range(lo, hi + 1))
    local_max = max(spec[k] for k in range(lo, hi + 1))
    med = median([spec[k] for k in BPM_BINS])
    snr = local_max / (med if med > 1e-18 else 1e-18)
    return local_e, snr


def prepare_window_evaluations(
    window: SyntheticWindow, basis: SpectralBasis
) -> Tuple[EstimateResult, EstimateResult, EstimateResult, WindowVetoContext]:
    """Compute POS, CHROM, Naive-BG-Sub, and shared V1-V4 veto context ONCE per window."""
    table = build_interp_table(GRID, window.times)
    face_res = [_resample_rgb_with_table(table, roi) for roi in window.face_rgb]

    pos_res, reg_traces = _extract_core_estimate(face_res, basis, method="pos", need_reg_traces=True)
    chrom_res, _ = _extract_core_estimate(face_res, basis, method="chrom", need_reg_traces=False)

    # Naive vertically-offset lower-BG illumination ratio/rectification + POS.
    bg_r, bg_g, bg_b = _resample_rgb_with_table(table, window.bg_low_rgb)
    mr, mg, mb = max(mean(bg_r), 1.0), max(mean(bg_g), 1.0), max(mean(bg_b), 1.0)
    nr = [v / mr for v in bg_r]
    ng = [v / mg for v in bg_g]
    nb = [v / mb for v in bg_b]
    rectified = [
        (
            [fr[i] / (nr[i] if nr[i] > 0.1 else 0.1) for i in range(GRID_N)],
            [fg[i] / (ng[i] if ng[i] > 0.1 else 0.1) for i in range(GRID_N)],
            [fb[i] / (nb[i] if nb[i] > 0.1 else 0.1) for i in range(GRID_N)],
        )
        for fr, fg, fb in face_res
    ]
    nbg_res, _ = _extract_core_estimate(rectified, basis, method="pos")

    # Step A & Step B: Resample and hygiene-check row-aligned background patches.
    bg_res_rgb: Dict[str, Tuple[List[float], List[float], List[float]]] = {}
    bg_res_y: Dict[str, List[float]] = {}
    valid_patches: List[str] = []
    for name in ("L1", "R1", "L2", "R2"):
        r, g, b = _resample_rgb_with_table(table, window.bg_aligned_rgb[name])
        y = _luma_series(r, g, b)
        bg_res_rgb[name] = (r, g, b)
        bg_res_y[name] = y
        ok, _ = check_patch_hygiene(window.bg_hygiene[name], y)
        if ok:
            valid_patches.append(name)

    bg_unavailable = len(valid_patches) < 1
    ntsc_y = None
    if not bg_unavailable:
        inv_v = 1.0 / len(valid_patches)
        ntsc_y = [sum(bg_res_y[p][i] for p in valid_patches) * inv_v for i in range(GRID_N)]

    vfr_danger_raw, vfr_meta = classify_vfr_danger(window.times, ntsc_y, basis)

    bands: List[_BandEvidence] = []
    rs_ratio = 0.0
    rs_rms = 0.0
    if pos_res.bpm is not None:
        bpm = pos_res.bpm
        p_face_bands = {
            1: reg_traces[0],
            2: [0.5 * (reg_traces[1][i] + reg_traces[2][i]) for i in range(GRID_N)],
        }
        f1_bins = list(range(max(42, bpm - 3), min(180, bpm + 3) + 1))
        f2_bins = list(range(max(84, 2 * bpm - 4), min(360, 2 * bpm + 4) + 1))
        msc_bins = f1_bins + f2_bins

        for band_idx, (l_name, r_name) in ((1, ("L1", "R1")), (2, ("L2", "R2"))):
            has_l = l_name in valid_patches
            has_r = r_name in valid_patches
            if not (has_l or has_r):
                continue
            if has_l and has_r:
                br = [0.5 * (bg_res_rgb[l_name][0][i] + bg_res_rgb[r_name][0][i]) for i in range(GRID_N)]
                bg = [0.5 * (bg_res_rgb[l_name][1][i] + bg_res_rgb[r_name][1][i]) for i in range(GRID_N)]
                bb = [0.5 * (bg_res_rgb[l_name][2][i] + bg_res_rgb[r_name][2][i]) for i in range(GRID_N)]
                y_bg = [0.5 * (bg_res_y[l_name][i] + bg_res_y[r_name][i]) for i in range(GRID_N)]
            elif has_l:
                br, bg, bb = bg_res_rgb[l_name]
                y_bg = bg_res_y[l_name]
            else:
                br, bg, bb = bg_res_rgb[r_name]
                y_bg = bg_res_y[r_name]

            p_bg = pos_trace(br, bg, bb)
            v1_pairs = [
                basis.local_energy_and_snr_at(y_bg, bpm),
                basis.local_energy_and_snr_at(p_bg, bpm),
            ]
            p_face = p_face_bands[band_idx]
            pf_dft = basis.welch_segment_dfts(p_face, msc_bins)
            yb_dft = basis.welch_segment_dfts(y_bg, msc_bins)
            pb_dft = basis.welch_segment_dfts(p_bg, msc_bins)
            msc_y = basis.welch_msc_from_dfts(pf_dft, yb_dft, msc_bins)
            msc_p = basis.welch_msc_from_dfts(pf_dft, pb_dft, msc_bins)
            v2_max_msc = max(max(msc_y.values()), max(msc_p.values()))
            v2_rms = basis.inband_rms_ratio(y_bg)

            lr_msc = 1.0
            both_v1_ok = True
            v2_l_msc = v2_max_msc
            v2_r_msc = v2_max_msc
            v2_l_rms = v2_rms
            v2_r_rms = v2_rms
            if has_l and has_r:
                yl_dft = basis.welch_segment_dfts(bg_res_y[l_name], f1_bins)
                yr_dft = basis.welch_segment_dfts(bg_res_y[r_name], f1_bins)
                lr_msc = max(basis.welch_msc_from_dfts(yl_dft, yr_dft, f1_bins).values())
                if lr_msc < 0.45:
                    _, snr_l = basis.local_energy_and_snr_at(bg_res_y[l_name], bpm)
                    _, snr_r = basis.local_energy_and_snr_at(bg_res_y[r_name], bpm)
                    both_v1_ok = (snr_l >= 4.0) and (snr_r >= 4.0)
                    v2_l_msc = max(basis.welch_msc_from_dfts(pf_dft, yl_dft, f1_bins).values())
                    v2_r_msc = max(basis.welch_msc_from_dfts(pf_dft, yr_dft, f1_bins).values())
                    v2_l_rms = basis.inband_rms_ratio(bg_res_y[l_name])
                    v2_r_rms = basis.inband_rms_ratio(bg_res_y[r_name])

            bands.append(
                _BandEvidence(
                    has_l=has_l,
                    has_r=has_r,
                    v1_pairs=v1_pairs,
                    v2_max_msc=v2_max_msc,
                    v2_rms=v2_rms,
                    lr_msc=lr_msc,
                    both_sides_v1_ok=both_v1_ok,
                    v2_l_msc=v2_l_msc,
                    v2_r_msc=v2_r_msc,
                    v2_l_rms=v2_l_rms,
                    v2_r_rms=v2_r_rms,
                )
            )

        rs_resampled = [apply_interp_table(table, row) for row in window.rs_row_luma]
        rs_ratio, rs_rms = basis.rs_banding_2d_metrics(rs_resampled, bpm)

    ctx = WindowVetoContext(
        base_pos=pos_res,
        valid_patches=valid_patches,
        bg_unavailable=bg_unavailable,
        vfr_danger_raw=vfr_danger_raw,
        vfr_meta=vfr_meta,
        bands=bands,
        rs_ratio=rs_ratio,
        rs_rms=rs_rms,
    )
    return pos_res, chrom_res, nbg_res, ctx


def apply_veto_config(ctx: WindowVetoContext, config: VetoConfig) -> EstimateResult:
    """Apply Rules V1-V4 decision thresholds to precomputed WindowVetoContext."""
    vfr_danger = ctx.vfr_danger_raw if config.enable_v4_tightening else False
    meta: Dict[str, Any] = dict(ctx.base_pos.metadata)
    meta.update(
        {
            "bg_valid_patches": list(ctx.valid_patches),
            "bg_unavailable": ctx.bg_unavailable,
            "measured_fps": ctx.vfr_meta["measured_fps"],
            "iqr_ratio": ctx.vfr_meta["iqr_ratio"],
            "vfr_danger": vfr_danger,
            "vfr_danger_raw": ctx.vfr_danger_raw,
            "ntsc_beat_snr": ctx.vfr_meta["ntsc_beat_snr"],
            "v1_max_snr": 0.0,
            "v1_max_e": 0.0,
            "bg_msc_at_bpm": 0.0,
            "rs_band_snr_at_bpm": round(ctx.rs_ratio, 3),
            "rs_band_inband_rms": round(ctx.rs_rms, 5),
            "veto_triggers": [],
        }
    )

    if ctx.base_pos.bpm is None:
        return EstimateResult(None, None, list(ctx.base_pos.reasons), ctx.base_pos.quality, meta)

    v1_e_thr = 0.12 if vfr_danger else 0.18
    v1_snr_thr = 5.0 if vfr_danger else 8.0
    v1_rms_thr = config.v1_rms_floor_vfr if vfr_danger else config.v1_rms_floor_nominal
    v2_msc_thr = 0.48 if vfr_danger else 0.62
    v2_rms_thr = 0.0010 if vfr_danger else 0.0015
    v3_snr_thr = config.v3_ratio_vfr if vfr_danger else config.v3_ratio_nominal
    v3_rms_thr = config.v3_rms_floor_vfr if vfr_danger else config.v3_rms_floor_nominal

    v1_triggered = False
    v2_triggered = False
    max_v1_snr = 0.0
    max_v1_e = 0.0
    max_v2_msc = 0.0

    for b in ctx.bands:
        if config.enable_v1:
            if v1_rms_thr > 0.0:
                both_v1_sym = b.both_sides_v1_ok and (b.v2_l_rms >= v1_rms_thr) and (b.v2_r_rms >= v1_rms_thr)
            else:
                both_v1_sym = b.both_sides_v1_ok
            sym_v1 = (not (b.has_l and b.has_r)) or (b.lr_msc >= 0.45) or both_v1_sym
            for e_bg, snr_bg in b.v1_pairs:
                if snr_bg > max_v1_snr:
                    max_v1_snr = snr_bg
                if e_bg > max_v1_e:
                    max_v1_e = e_bg
                if e_bg >= v1_e_thr and snr_bg >= v1_snr_thr and b.v2_rms >= v1_rms_thr and sym_v1:
                    v1_triggered = True

        if config.enable_v2:
            if b.v2_max_msc > max_v2_msc:
                max_v2_msc = b.v2_max_msc
            if b.v2_max_msc >= v2_msc_thr and b.v2_rms >= v2_rms_thr:
                if (not config.v2_bilateral_guard) or (not (b.has_l and b.has_r)) or (b.lr_msc >= 0.45):
                    v2_triggered = True
                elif (
                    b.v2_l_msc >= v2_msc_thr
                    and b.v2_l_rms >= v2_rms_thr
                    and b.v2_r_msc >= v2_msc_thr
                    and b.v2_r_rms >= v2_rms_thr
                ):
                    v2_triggered = True

    veto_reasons: List[str] = []
    if v1_triggered:
        veto_reasons.append("flicker_bg_peak")
    if v2_triggered:
        veto_reasons.append("flicker_bg_msc")
    if config.enable_v3 and ctx.rs_ratio >= v3_snr_thr and ctx.rs_rms >= v3_rms_thr:
        veto_reasons.append("flicker_rs_banding")

    meta["v1_max_snr"] = round(max_v1_snr, 3)
    meta["v1_max_e"] = round(max_v1_e, 4)
    meta["bg_msc_at_bpm"] = round(max_v2_msc, 4)
    meta["veto_triggers"] = list(veto_reasons)

    if veto_reasons:
        return EstimateResult(None, None, veto_reasons, ctx.base_pos.quality, meta)

    return EstimateResult(ctx.base_pos.bpm, ctx.base_pos.pos_bpm, [], ctx.base_pos.quality, meta)


def estimate_unguarded_pos(window: SyntheticWindow, basis: SpectralBasis) -> EstimateResult:
    table = build_interp_table(GRID, window.times)
    face_res = [_resample_rgb_with_table(table, roi) for roi in window.face_rgb]
    res, _ = _extract_core_estimate(face_res, basis, method="pos")
    return res


def estimate_unguarded_chrom(window: SyntheticWindow, basis: SpectralBasis) -> EstimateResult:
    table = build_interp_table(GRID, window.times)
    face_res = [_resample_rgb_with_table(table, roi) for roi in window.face_rgb]
    res, _ = _extract_core_estimate(face_res, basis, method="chrom")
    return res


def estimate_naive_bg_sub(window: SyntheticWindow, basis: SpectralBasis) -> EstimateResult:
    _, _, nbg_res, _ = prepare_window_evaluations(window, basis)
    return nbg_res


def estimate_with_veto(
    window: SyntheticWindow,
    basis: SpectralBasis,
    config: VetoConfig = CALIBRATED_CONFIG,
) -> EstimateResult:
    _, _, _, ctx = prepare_window_evaluations(window, basis)
    return apply_veto_config(ctx, config)
