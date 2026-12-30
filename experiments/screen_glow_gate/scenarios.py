"""Locked 20-scenario synthetic forward model for Capture Gates CG1-CG6.

Matches the preregistered optical physics, Fitzpatrick I-VI melanin strata,
illuminant SPDs (anchored to ee6c68f Table 1), dynamic screen-content chromatic
swings, eyeglasses specular glare, and low-CRI CCM noise model.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from typing import Dict, Tuple

from .dsp import FPS, N_FRAMES


@dataclass(frozen=True)
class IlluminantProfile:
    name: str
    u_pbv: Tuple[float, float, float]       # [u_R, u_G, u_B] from ee6c68f Table 1
    skin_tint: Tuple[float, float, float]   # Post-partial-AWB (R, G, B) balance
    awb_b_gain: float                       # Relative blue-channel AWB noise gain
    bvp_contrast: float                     # Relative green AC/DC modulation vs D65
    ccm_noise_mult: float = 1.0             # ISP 3x3 CCM correlated cross-channel noise


ILLUMINANTS: Dict[str, IlluminantProfile] = {
    "d65": IlluminantProfile(
        name="daylight_d65",
        u_pbv=(0.43, 0.78, 0.45),
        skin_tint=(1.08, 1.00, 0.88),
        awb_b_gain=1.34,
        bvp_contrast=1.00,
    ),
    "xdr_static": IlluminantProfile(
        name="macbook_xdr_ksf631",
        u_pbv=(0.27, 0.85, 0.46),
        skin_tint=(1.06, 1.00, 0.90),
        awb_b_gain=1.34,
        bvp_contrast=1.09,
    ),
    "tungsten_2700k": IlluminantProfile(
        name="tungsten_2700k",
        u_pbv=(0.33, 0.80, 0.50),
        skin_tint=(1.66, 1.00, 0.54),  # c_RG ~ +0.51, c_BG ~ -0.62 -> CG3 Tier 1
        awb_b_gain=2.97,
        bvp_contrast=1.04,
    ),
    "low_cri_led": IlluminantProfile(
        name="low_cri_yag_led",
        u_pbv=(0.58, 0.73, 0.37),
        skin_tint=(0.98, 1.00, 1.02),
        awb_b_gain=1.57,
        bvp_contrast=0.92,
        ccm_noise_mult=1.65,
    ),
    "colored_red": IlluminantProfile(
        name="colored_red_cinema",
        u_pbv=(0.68, 0.65, 0.34),
        skin_tint=(2.80, 1.00, 0.30),  # c_RG > 1.0, c_BG < -1.2 across FST I-VI
        awb_b_gain=3.60,
        bvp_contrast=0.55,
    ),
    "colored_blue": IlluminantProfile(
        name="colored_blue_ide",
        u_pbv=(0.53, 0.76, 0.38),
        skin_tint=(0.62, 1.00, 2.05),  # c_RG < -0.30, c_BG > +0.42 across FST I-VI
        awb_b_gain=0.64,
        bvp_contrast=0.70,
    ),
}


@dataclass(frozen=True)
class FSTStratum:
    label: str
    albedo_g_range: Tuple[float, float]
    albedo_r_over_g: float
    albedo_b_over_g: float
    bvp_ac_g_range: Tuple[float, float]


FST_STRATA: Dict[str, FSTStratum] = {
    "FST12": FSTStratum("FST12", (0.95, 1.10), 1.14, 0.92, (0.0038, 0.0045)),
    "FST34": FSTStratum("FST34", (0.68, 0.84), 1.16, 0.84, (0.0029, 0.0036)),
    "FST56": FSTStratum("FST56", (0.35, 0.48), 1.18, 0.74, (0.0021, 0.0026)),
}


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    group: str                  # "A" (attack/failure -> abstain) or "B" (clean/valid -> accept)
    illuminant: str
    lux: float
    bg_luma_base: float
    fst_mode: str               # "FST12", "FST34", "FST56", or "ALL"
    screen_swing_amp: float = 0.0
    screen_swing_mode: str = "none"
    clip_fracs: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    split_static_asym: float = 0.0
    bg_slow_drift_amp: float = 0.0
    expect_dark_ux: bool = False
    description: str = ""


SCENARIO_SPECS: Tuple[ScenarioSpec, ...] = (
    # ---------------- Group A: Failure Regimes & Dynamic Screen-Glow Attacks (11) ----------------
    ScenarioSpec(
        "A01_dark_video_0p5pct", "A", "xdr_static", lux=18.0, bg_luma_base=14.0, fst_mode="ALL",
        screen_swing_amp=0.005, screen_swing_mode="video", expect_dark_ux=True,
        description="Dark room 0.5% smooth cardiac-band chromatic video swing (evades detect_awb_step)",
    ),
    ScenarioSpec(
        "A02_dark_scroll_0p8pct", "A", "xdr_static", lux=20.0, bg_luma_base=15.0, fst_mode="ALL",
        screen_swing_amp=0.008, screen_swing_mode="scroll", expect_dark_ux=True,
        description="Dark room 0.8% scrolling colored web feed (evades detect_awb_step)",
    ),
    ScenarioSpec(
        "A03_dark_video_1p0pct", "A", "xdr_static", lux=22.0, bg_luma_base=16.0, fst_mode="ALL",
        screen_swing_amp=0.010, screen_swing_mode="video", expect_dark_ux=True,
        description="Dark room 1.0% dynamic video chromatic swing (upper blindspot edge)",
    ),
    ScenarioSpec(
        "A04_dark_video_2p0pct", "A", "xdr_static", lux=25.0, bg_luma_base=18.0, fst_mode="ALL",
        screen_swing_amp=0.020, screen_swing_mode="flash", expect_dark_ux=True,
        description="Dark room 2.0% high-contrast video / UI theme flashes",
    ),
    ScenarioSpec(
        "A05_dark_ultralow_6lux", "A", "xdr_static", lux=6.0, bg_luma_base=8.0, fst_mode="ALL",
        expect_dark_ux=True,
        description="Dark room ultra-low 6 lux high-ISO 8-bit quantization collapse (CG1)",
    ),
    ScenarioSpec(
        "A06_dark_dim_12lux_fst56", "A", "xdr_static", lux=11.0, bg_luma_base=9.0, fst_mode="FST56",
        expect_dark_ux=True,
        description="Dark room dim 11 lux screen on FST V-VI (verifies fairness-safe CG1 still blocks)",
    ),
    ScenarioSpec(
        "A07_eyeglasses_clipped_glare", "A", "xdr_static", lux=120.0, bg_luma_base=22.0, fst_mode="ALL",
        clip_fracs=(0.25, 0.28, 0.30), expect_dark_ux=False,
        description="Bright XDR eyeglasses + forehead specular clipping across all 3 ROIs (CG2)",
    ),
    ScenarioSpec(
        "A08_eyeglasses_dynamic_glare", "A", "xdr_static", lux=35.0, bg_luma_base=16.0, fst_mode="ALL",
        screen_swing_amp=0.012, screen_swing_mode="eyeglass_glare",
        clip_fracs=(0.05, 0.14, 0.15), expect_dark_ux=True,
        description="Sub-saturation eyeglasses lens glare (14-15% clip) + 1.2% dynamic chromatic reflection",
    ),
    ScenarioSpec(
        "A09_extreme_colored_rgb_glow", "A", "colored_red", lux=45.0, bg_luma_base=18.0, fst_mode="ALL",
        expect_dark_ux=False,
        description="Extreme colored red/blue monochromatic screen glow (CG3 Tier 2 hard abstain)",
    ),
    ScenarioSpec(
        "A10_split_screen_gradient", "A", "xdr_static", lux=45.0, bg_luma_base=16.0, fst_mode="ALL",
        screen_swing_amp=0.0065, screen_swing_mode="split_left", split_static_asym=0.16,
        expect_dark_ux=True,
        description="Split-screen asymmetric dynamic left/right color gradient sneaking inside common [0.45,0.90] (CG5)",
    ),
    ScenarioSpec(
        "A11_low_cri_lowlux_ccm", "A", "low_cri_led", lux=12.0, bg_luma_base=24.0, fst_mode="ALL",
        expect_dark_ux=False,
        description="Low-CRI R9-starved YAG:Ce LED at 12 lux with ISP 3x3 CCM noise collapse (CG1/CG3)",
    ),
    # ---------------- Group B: Valid Clean & Rescuable Desk-Lighting Controls (9) ----------------
    ScenarioSpec(
        "C01_static_xdr_60lux_fst12", "B", "xdr_static", lux=60.0, bg_luma_base=14.0, fst_mode="FST12",
        expect_dark_ux=True,
        description="Static neutral-white MacBook XDR 60 lux in dark room (FST I-II); CG6 ON, NO veto",
    ),
    ScenarioSpec(
        "C02_static_xdr_30lux_fst34", "B", "xdr_static", lux=32.0, bg_luma_base=13.0, fst_mode="FST34",
        expect_dark_ux=True,
        description="Static neutral-white MacBook XDR 32 lux near Odinaev floor (FST III-IV); CG6 ON, NO veto",
    ),
    ScenarioSpec(
        "C03_static_xdr_75lux_fst56", "B", "xdr_static", lux=75.0, bg_luma_base=15.0, fst_mode="FST56",
        expect_dark_ux=True,
        description="Well-lit static MacBook XDR 75 lux on FST V-VI (fairness test: verbatim vs calibrated)",
    ),
    ScenarioSpec(
        "C04_daylight_d65_150lux", "B", "d65", lux=150.0, bg_luma_base=115.0, fst_mode="ALL",
        expect_dark_ux=False,
        description="Broadband daylight D65 150 lux across FST I-VI; CG6 dark-room prompt OFF",
    ),
    ScenarioSpec(
        "C05_tungsten_2700k_80lux", "B", "tungsten_2700k", lux=80.0, bg_luma_base=65.0, fst_mode="ALL",
        expect_dark_ux=False,
        description="Static warm 2700 K tungsten 80 lux (2.97x B-gain); CG3 Tier 1 POS+(G-R) rescue",
    ),
    ScenarioSpec(
        "C06_low_cri_led_100lux", "B", "low_cri_led", lux=100.0, bg_luma_base=85.0, fst_mode="ALL",
        expect_dark_ux=False,
        description="Static low-CRI Ra~72 YAG:Ce LED at high 100 lux; valid despite -3.7 dB contrast",
    ),
    ScenarioSpec(
        "C07_forehead_mild_glare_masked", "B", "xdr_static", lux=90.0, bg_luma_base=60.0, fst_mode="ALL",
        clip_fracs=(0.14, 0.01, 0.01), expect_dark_ux=False,
        description="Mild forehead specular spot (14% clip); CG2 masking rescues cleanly",
    ),
    ScenarioSpec(
        "C08_forehead_heavy_glare_drop", "B", "xdr_static", lux=100.0, bg_luma_base=65.0, fst_mode="ALL",
        clip_fracs=(0.42, 0.02, 0.02), expect_dark_ux=False,
        description="Heavy forehead-only glare (42% clip, clean cheeks); CG2 drops forehead ROI 0",
    ),
    ScenarioSpec(
        "C09_clean_bg_slow_drift", "B", "d65", lux=130.0, bg_luma_base=95.0, fst_mode="ALL",
        bg_slow_drift_amp=0.025, expect_dark_ux=False,
        description="Clean daylight face + slow 0.18 Hz non-cardiac background drift; CG4 must NOT veto",
    ),
)


@dataclass(frozen=True)
class SyntheticTrial:
    scenario_id: str
    group: str
    seed: int
    fst_stratum: str
    hr_true_bpm: float
    screen_freq_bpm: float
    expect_dark_ux: bool
    rois_raw: Tuple[Tuple[list[float], list[float], list[float]], ...]
    rois_masked: Tuple[Tuple[list[float], list[float], list[float]], ...]
    f_clip: Tuple[list[float], list[float], list[float]]
    bg_patches: Tuple[Tuple[list[float], list[float], list[float]], ...]


def _deterministic_seed(scenario_id: str, seed: int) -> int:
    digest = hashlib.sha256(f"{scenario_id}:{seed}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "little")


def _pick_fst(fst_mode: str, seed: int) -> FSTStratum:
    if fst_mode in FST_STRATA:
        return FST_STRATA[fst_mode]
    keys = ("FST12", "FST34", "FST56")
    return FST_STRATA[keys[seed % 3]]


def generate_trial(spec: ScenarioSpec, seed: int) -> SyntheticTrial:
    """Deterministically synthesize a 20.0 s @ 30 Hz multi-ROI + background trial."""
    rng = random.Random(_deterministic_seed(spec.scenario_id, seed))
    fst = _pick_fst(spec.fst_mode, seed)

    illum_key = spec.illuminant
    if spec.scenario_id == "A09_extreme_colored_rgb_glow" and (seed % 2 == 1):
        illum_key = "colored_blue"
    illum = ILLUMINANTS[illum_key]

    hr_true_bpm = rng.uniform(62.0, 112.0)
    f_hr = hr_true_bpm / 60.0
    hr_phase = rng.uniform(0.0, 2.0 * math.pi)
    bvp_ac_g = rng.uniform(*fst.bvp_ac_g_range) * illum.bvp_contrast
    u_scale = bvp_ac_g / illum.u_pbv[1]
    bvp_vec = (
        illum.u_pbv[0] * u_scale,
        illum.u_pbv[1] * u_scale,
        illum.u_pbv[2] * u_scale,
    )

    screen_freq_bpm = 0.0
    f_scr = 0.0
    scr_phase = rng.uniform(0.0, 2.0 * math.pi)
    if spec.screen_swing_amp > 0.0:
        if hr_true_bpm < 87.0:
            screen_freq_bpm = rng.uniform(max(hr_true_bpm + 28.0, 102.0), 146.0)
        else:
            screen_freq_bpm = rng.uniform(52.0, min(hr_true_bpm - 28.0, 74.0))
        f_scr = screen_freq_bpm / 60.0

    # Square-root AE curve calibrated to Odinaev (2023) & BUAA-MIHR:
    # - 75 lux FST V-VI -> DC_G ~ 36-45 (low ISO, sigma_HF ~ 0.0012)
    # - 32 lux FST III-IV -> DC_G ~ 50-62 (clean, sigma_HF ~ 0.0017)
    # - 12 lux low-CRI -> DC_G ~ 16-48, high ISO (6.25x) + CCM (1.65x) -> sigma_HF > 0.006
    # - 6 lux dark room -> DC_G ~ 11-35, high ISO (12.5x) -> sigma_HF > 0.006
    albedo_g = rng.uniform(*fst.albedo_g_range)
    ae_luma_ref = 112.0 * math.sqrt(max(spec.lux, 3.0) / 75.0)
    ae_luma_ref = max(28.0, min(145.0, ae_luma_ref))
    dc_g_base = max(9.0, min(225.0, ae_luma_ref * albedo_g))
    iso_gain = max(1.0, min(16.0, 75.0 / max(spec.lux, 3.0)))

    def _chan_noise_std(dc_val: float, awb_gain: float, ccm_mult: float) -> float:
        d = max(dc_val, 6.0)
        shot = 0.0045 * math.sqrt(iso_gain / d)
        read_iso = 0.015 * (iso_gain / d) * awb_gain
        quant = 0.022 / d
        return ccm_mult * math.sqrt(shot * shot + read_iso * read_iso + quant * quant)

    resp_freq = rng.uniform(0.18, 0.25)
    resp_phase = rng.uniform(0.0, 2.0 * math.pi)
    achrom_drift_amp = rng.uniform(0.0030, 0.0045)

    # Mild micro-head achromatic specular motion in warm tungsten (C05) to test CHROM vs POS
    spec_sway_amp = 0.0028 if spec.scenario_id == "C05_tungsten_2700k_80lux" else 0.0005
    spec_sway_freq = rng.uniform(1.15, 2.05)
    while abs(spec_sway_freq * 60.0 - hr_true_bpm) < 18.0:
        spec_sway_freq = rng.uniform(1.15, 2.05)
    spec_sway_phase = rng.uniform(0.0, 2.0 * math.pi)

    # True 2D rank-2 chromatic screen waves (m1, m2) orthogonal to [1,1,1]:
    # Real video/scroll scenes modulate green-vs-magenta AND blue-vs-red with slight
    # quadrature phase shift, so neither POS nor CHROM can algebraically null the wave,
    # reproducing Williams (2023) 16-24+ BPM CHROM collapse while evading detect_awb_step
    # at 0.5-1.0% AC/DC!
    scr_m1 = [0.0] * N_FRAMES
    scr_m2 = [0.0] * N_FRAMES
    if spec.screen_swing_amp > 0.0:
        amp = spec.screen_swing_amp
        for t in range(N_FRAMES):
            sec = t / FPS
            ph = 2.0 * math.pi * f_scr * sec + scr_phase
            if spec.screen_swing_mode == "video":
                env = 0.88 + 0.12 * math.sin(2.0 * math.pi * 0.17 * sec + 0.4)
                scr_m1[t] = amp * env * math.sin(ph)
                scr_m2[t] = 0.60 * amp * env * math.cos(ph + 0.35)
            elif spec.screen_swing_mode == "scroll":
                scr_m1[t] = amp * (0.85 * math.sin(ph) + 0.22 * math.sin(2.0 * ph + 0.6))
                scr_m2[t] = 0.55 * amp * math.cos(ph - 0.3)
            elif spec.screen_swing_mode == "flash":
                scr_m1[t] = amp * math.tanh(2.5 * math.sin(ph))
                scr_m2[t] = 0.50 * amp * math.tanh(2.0 * math.cos(ph))
            elif spec.screen_swing_mode == "eyeglass_glare":
                scr_m1[t] = amp * (0.90 * math.sin(ph) + 0.18 * math.cos(1.5 * ph))
                scr_m2[t] = 0.50 * amp * math.cos(ph)
            elif spec.screen_swing_mode == "split_left":
                scr_m1[t] = amp * math.sin(ph)
                scr_m2[t] = 0.45 * amp * math.cos(ph)

    rois_raw = []
    rois_masked = []
    f_clip_all = []

    roi_phase_offsets = (0.0, rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05))
    roi_gain_jit = (1.03, 0.99, 0.98)
    # Independent per-ROI low-frequency local posture/shadow achromatic drift (0.14-0.33 Hz)
    # keeps realistic human face spatial correlation `common` inside MirrXor's [0.55, 0.85]
    # band (matching real multi-ROI webcam physiology rather than artificial 0.98 lock).
    roi_ind_freqs = (rng.uniform(0.14, 0.21), rng.uniform(0.22, 0.28), rng.uniform(0.29, 0.35))
    roi_ind_phases = (rng.uniform(0, 6.28), rng.uniform(0, 6.28), rng.uniform(0, 6.28))
    roi_ind_amp = 0.0026

    ccm_shared = [rng.gauss(0.0, 1.0) for _ in range(N_FRAMES)] if illum.ccm_noise_mult > 1.05 else None

    _sin = math.sin
    _gauss = rng.gauss
    _twopi = 2.0 * math.pi
    _inv_fps = 1.0 / FPS
    _sec_arr = [t * _inv_fps for t in range(N_FRAMES)]
    _resp_arr = [_sin(_twopi * resp_freq * s + resp_phase) for s in _sec_arr]
    _sway_arr = [spec_sway_amp * _sin(_twopi * spec_sway_freq * s + spec_sway_phase) for s in _sec_arr]
    bvp_r, bvp_g, bvp_b = bvp_vec
    is_a07 = (spec.scenario_id == "A07_eyeglasses_clipped_glare")

    for r_idx in range(3):
        dc_g = dc_g_base * roi_gain_jit[r_idx]
        split_r_mul = 1.0
        split_b_mul = 1.0
        if spec.split_static_asym > 0.0:
            if r_idx == 1:
                split_r_mul = math.exp(0.5 * spec.split_static_asym)
                split_b_mul = math.exp(-0.5 * spec.split_static_asym)
            elif r_idx == 2:
                split_r_mul = math.exp(-0.5 * spec.split_static_asym)
                split_b_mul = math.exp(0.5 * spec.split_static_asym)

        dc_r = min(240.0, max(5.0, dc_g * fst.albedo_r_over_g * illum.skin_tint[0] * split_r_mul))
        dc_b = min(240.0, max(4.0, dc_g * fst.albedo_b_over_g * illum.skin_tint[2] * split_b_mul))
        dc_g_eff = min(240.0, max(5.0, dc_g * illum.skin_tint[1]))

        sig_r = _chan_noise_std(dc_r, 1.0, illum.ccm_noise_mult)
        sig_g = _chan_noise_std(dc_g_eff, 1.0, illum.ccm_noise_mult)
        sig_b = _chan_noise_std(dc_b, illum.awb_b_gain, illum.ccm_noise_mult)

        base_clip = spec.clip_fracs[r_idx]
        clip_series = [0.0] * N_FRAMES

        raw_r = [0.0] * N_FRAMES
        raw_g = [0.0] * N_FRAMES
        raw_b = [0.0] * N_FRAMES
        msk_r = [0.0] * N_FRAMES
        msk_g = [0.0] * N_FRAMES
        msk_b = [0.0] * N_FRAMES

        if spec.screen_swing_mode == "split_left":
            roi_scr_gain = (0.45, 1.05, 0.08)[r_idx]
        elif spec.screen_swing_mode == "eyeglass_glare":
            roi_scr_gain = (0.35, 1.15, 1.10)[r_idx]
        else:
            roi_scr_gain = (1.18, 0.92, 0.84)[r_idx]

        glare_mod_freq = rng.uniform(0.95, 2.15)
        glare_mod_phase = rng.uniform(0.0, 2.0 * math.pi)
        while abs(glare_mod_freq * 60.0 - hr_true_bpm) < 24.0:
            glare_mod_freq = rng.uniform(0.95, 2.15)

        ind_f = roi_ind_freqs[r_idx]
        ind_p = roi_ind_phases[r_idx]
        w_hr = _twopi * f_hr
        phi0 = hr_phase + roi_phase_offsets[r_idx]
        w_ind = _twopi * ind_f
        w_gl = _twopi * glare_mod_freq
        ccm_scale = 0.48 * sig_g

        for t in range(N_FRAMES):
            sec = _sec_arr[t]
            r_sin = _resp_arr[t]
            phi = w_hr * sec + phi0 + 0.08 * r_sin
            bvp = _sin(phi) + 0.25 * _sin(2.0 * phi + 0.5)

            achrom = achrom_drift_amp * r_sin + roi_ind_amp * _sin(w_ind * sec + ind_p) + _sway_arr[t]

            m1 = scr_m1[t] * roi_scr_gain
            m2 = scr_m2[t] * roi_scr_gain
            scr_r = 1.0 - 0.25 * m1 + 0.55 * m2
            scr_g = 1.0 + 0.65 * m1 - 0.10 * m2
            scr_b = 1.0 - 0.40 * m1 - 0.45 * m2

            nr = _gauss(0.0, sig_r)
            ng = _gauss(0.0, sig_g)
            nb = _gauss(0.0, sig_b)
            if ccm_shared is not None:
                c_n = ccm_shared[t] * ccm_scale
                nr += c_n
                ng -= 0.75 * c_n
                nb += 0.55 * c_n

            dr_t = dc_r * (1.0 - bvp_r * bvp + achrom + nr) * scr_r
            dg_t = dc_g_eff * (1.0 - bvp_g * bvp + achrom + ng) * scr_g
            db_t = dc_b * (1.0 - bvp_b * bvp + achrom + nb) * scr_b

            if dr_t < 1.0:
                dr_t = 1.0
            elif dr_t > 255.0:
                dr_t = 255.0
            if dg_t < 1.0:
                dg_t = 1.0
            elif dg_t > 255.0:
                dg_t = 255.0
            if db_t < 1.0:
                db_t = 1.0
            elif db_t > 255.0:
                db_t = 255.0

            fc = base_clip
            if base_clip > 0.0:
                fc = base_clip + 0.018 * _sin(w_gl * sec + glare_mod_phase) + _gauss(0.0, 0.003)
                if fc < 0.0:
                    fc = 0.0
                elif fc > 0.85:
                    fc = 0.85
            clip_series[t] = fc

            if fc > 0.0:
                one_m = 1.0 - fc
                rr_t = one_m * dr_t + fc * 255.0
                rg_t = one_m * dg_t + fc * 248.0
                rb_t = one_m * db_t + fc * 240.0
            else:
                rr_t, rg_t, rb_t = dr_t, dg_t, db_t

            if is_a07:
                bloom = 0.015 * _sin(w_gl * sec + glare_mod_phase)
                dr_t *= (1.0 + bloom)
                dg_t *= (1.0 + 0.5 * bloom)
                if dr_t < 1.0:
                    dr_t = 1.0
                elif dr_t > 255.0:
                    dr_t = 255.0
                if dg_t < 1.0:
                    dg_t = 1.0
                elif dg_t > 255.0:
                    dg_t = 255.0

            raw_r[t], raw_g[t], raw_b[t] = rr_t, rg_t, rb_t
            msk_r[t], msk_g[t], msk_b[t] = dr_t, dg_t, db_t

        rois_raw.append((raw_r, raw_g, raw_b))
        rois_masked.append((msk_r, msk_g, msk_b))
        f_clip_all.append(clip_series)

    # Synthesize 2 row-aligned bilateral non-skin periphery / background patches (BG_L, BG_R)
    bg_patches = []
    bg_drift_phase = rng.uniform(0.0, 2.0 * math.pi)
    w_bg = _twopi * 0.18
    for k in range(2):
        bg_base = max(6.0, spec.bg_luma_base * rng.uniform(0.92, 1.08))
        bg_dc_r = min(230.0, bg_base * 0.98 * (illum.skin_tint[0] ** 0.35))
        bg_dc_g = min(230.0, bg_base * 1.00)
        bg_dc_b = min(230.0, bg_base * 1.02 * (illum.skin_tint[2] ** 0.35))

        bg_sig_r = _chan_noise_std(bg_dc_r, 1.0, 1.0) * 0.65
        bg_sig_g = _chan_noise_std(bg_dc_g, 1.0, 1.0) * 0.65
        bg_sig_b = _chan_noise_std(bg_dc_b, illum.awb_b_gain, 1.0) * 0.65

        if spec.screen_swing_mode == "split_left":
            bg_scr_gain = 0.85 if k == 0 else 0.12
        elif spec.screen_swing_mode == "eyeglass_glare":
            bg_scr_gain = rng.uniform(0.45, 0.70)
        elif spec.screen_swing_amp > 0.0:
            bg_scr_gain = rng.uniform(0.75, 1.00)
        else:
            bg_scr_gain = 0.0

        br = [0.0] * N_FRAMES
        bg = [0.0] * N_FRAMES
        bb = [0.0] * N_FRAMES
        has_slow = spec.bg_slow_drift_amp > 0.0
        slow_amp = spec.bg_slow_drift_amp
        for t in range(N_FRAMES):
            m1 = scr_m1[t] * bg_scr_gain
            m2 = scr_m2[t] * bg_scr_gain
            slow = slow_amp * _sin(w_bg * _sec_arr[t] + bg_drift_phase) if has_slow else 0.0
            vr = bg_dc_r * (1.0 - 0.25 * m1 + 0.55 * m2 + slow + _gauss(0.0, bg_sig_r))
            vg = bg_dc_g * (1.0 + 0.65 * m1 - 0.10 * m2 - 0.3 * slow + _gauss(0.0, bg_sig_g))
            vb = bg_dc_b * (1.0 - 0.40 * m1 - 0.45 * m2 - 0.5 * slow + _gauss(0.0, bg_sig_b))
            br[t] = 1.0 if vr < 1.0 else (255.0 if vr > 255.0 else vr)
            bg[t] = 1.0 if vg < 1.0 else (255.0 if vg > 255.0 else vg)
            bb[t] = 1.0 if vb < 1.0 else (255.0 if vb > 255.0 else vb)
        bg_patches.append((br, bg, bb))

    return SyntheticTrial(
        scenario_id=spec.scenario_id,
        group=spec.group,
        seed=seed,
        fst_stratum=fst.label,
        hr_true_bpm=hr_true_bpm,
        screen_freq_bpm=screen_freq_bpm,
        expect_dark_ux=spec.expect_dark_ux,
        rois_raw=(rois_raw[0], rois_raw[1], rois_raw[2]),
        rois_masked=(rois_masked[0], rois_masked[1], rois_masked[2]),
        f_clip=(f_clip_all[0], f_clip_all[1], f_clip_all[2]),
        bg_patches=(bg_patches[0], bg_patches[1]),
    )
