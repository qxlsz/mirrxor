"""Unified 13-scenario compound multi-confounder synthetic simulator.

Pure Python 3 stdlib, deterministic per-(split, scenario, seed) RNG.
Synthesizes simultaneous:
  - 7 anatomical skin sub-tiles (raw + CG2 highlight-masked RGB + per-tile f_clip)
  - 4 row-aligned bilateral background patches (L1, R1 @ forehead; L2, R2 @ cheeks) + hygiene
  - 32 non-face rolling-shutter row luma bins (with static vertical wall albedo texture)
  - Exact per-frame timestamps (nominal 30.0 fps or VFR sag 29.70 fps)
  - 8 microphone-free 30 fps landmark kinematics (d_jaw, mar, lip_strain, brow_height,
    yaw_deg, pitch_deg, forehead_skin_frac, cheek_skin_frac)
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import random
from typing import Dict, Iterator, List, Optional, Tuple

from .dsp import FS, N_FRAMES, TWO_PI, sinc

TILE_NAMES: Tuple[str, ...] = (
    "fh_left",
    "fh_center",
    "fh_right",
    "lc_upper",
    "lc_lower",
    "rc_upper",
    "rc_lower",
)

# Per-tile anatomical perfusion & overhead shading (9683594)
PERFUSION_WEIGHTS: Tuple[float, ...] = (0.94, 1.12, 0.94, 1.10, 0.85, 1.10, 0.85)
SHADING_WEIGHTS: Tuple[float, ...] = (0.92, 1.08, 0.92, 1.06, 0.86, 1.06, 0.86)
# Vertical patch center & span for rolling shutter (923f375)
TILE_Y_BOUNDS: Tuple[Tuple[float, float], ...] = (
    (0.2455, 0.3050),  # fh_left
    (0.2455, 0.3050),  # fh_center
    (0.2455, 0.3050),  # fh_right
    (0.3925, 0.4222),  # lc_upper
    (0.4222, 0.4520),  # lc_lower
    (0.3925, 0.4222),  # rc_upper
    (0.4222, 0.4520),  # rc_lower
)
BG_Y_BOUNDS: Dict[str, Tuple[float, float]] = {
    "L1": (0.2455, 0.3050),
    "R1": (0.2455, 0.3050),
    "L2": (0.3925, 0.4520),
    "R2": (0.3925, 0.4520),
}
N_RS_ROWS: int = 32
KSF_TAU_S: float = 0.0081  # 8.1 ms KSF:Mn4+ red-phosphor decay (Sijbom et al. 2017)

# Non-rigid facial skin-folding / cheek-deformation chromatic vector (Kaur et al. 2026, 1b43878)
U_JAW_SHADOW: Tuple[float, float, float] = (-0.38, 0.72, 0.20)

# Dual-illuminant office flicker mix (923f375)
S_DC_AMBIENT: Tuple[float, float, float] = (1.15, 0.96, 0.88)
S_AC_LAMP: Tuple[float, float, float] = (0.62, 1.28, 0.86)


@dataclass(frozen=True)
class IlluminantProfile:
    name: str
    u_pbv: Tuple[float, float, float]
    skin_tint: Tuple[float, float, float]
    awb_b_gain: float
    bvp_contrast: float
    ccm_noise_mult: float = 1.0


ILLUMINANTS: Dict[str, IlluminantProfile] = {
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
}


@dataclass(frozen=True)
class FSTStratum:
    label: str
    albedo_g_range: Tuple[float, float]
    albedo_r_over_g: float
    albedo_b_over_g: float
    bvp_ac_g_range: Tuple[float, float]


FST_STRATA: Dict[str, FSTStratum] = {
    "FST12": FSTStratum("FST12", (0.95, 1.10), 1.14, 0.92, (0.0040, 0.0048)),
    "FST34": FSTStratum("FST34", (0.68, 0.84), 1.16, 0.84, (0.0031, 0.0038)),
    "FST56": FSTStratum("FST56", (0.36, 0.48), 1.18, 0.74, (0.0022, 0.0028)),
}


@dataclass(frozen=True)
class PatchHygiene:
    median_y: float
    clipped_frac: float
    skin_frac: float
    sobel_max_grad: float
    valid_pixel_count: int
    valid_frame_frac: float
    temporal_mad: float


@dataclass(frozen=True)
class KinematicsData:
    d_jaw: Tuple[float, ...]
    mar: Tuple[float, ...]
    lip_strain: Tuple[float, ...]
    brow_height: Tuple[float, ...]
    yaw_deg: Tuple[float, ...]
    pitch_deg: Tuple[float, ...]
    forehead_skin_frac: Tuple[float, ...]
    cheek_skin_frac: Tuple[float, ...]


TileRGB = Tuple[List[float], List[float], List[float]]


@dataclass(frozen=True)
class CompoundTrial:
    split: str
    scenario_id: str
    group: str  # "clean", "recoverable", "must_abstain", "seam_stress"
    seed: int
    fst_stratum: str
    hr_true_bpm: Optional[float]
    decoy_bpm: Optional[float]
    times: Tuple[float, ...]
    tiles_raw: Tuple[TileRGB, ...]      # 7 tiles, raw RGB (including unmasked glare)
    tiles_masked: Tuple[TileRGB, ...]   # 7 tiles, CG2 highlight-masked diffuse RGB
    tile_f_clip: Tuple[List[float], ...]  # 7 tiles, per-frame specular clip fraction
    bg_patches: Dict[str, TileRGB]      # L1, R1, L2, R2
    bg_hygiene: Dict[str, PatchHygiene]
    rs_row_luma: Tuple[List[float], ...]  # 32 rows x N_FRAMES
    kin: KinematicsData


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    group: str
    fst_schedule: Tuple[str, ...]  # Exact stratum assignment per trial index
    description: str


def _balanced(fst12: int, fst34: int, fst56: int) -> Tuple[str, ...]:
    return ("FST12",) * fst12 + ("FST34",) * fst34 + ("FST56",) * fst56


SCENARIO_SPECS: Tuple[ScenarioSpec, ...] = (
    ScenarioSpec(
        "C01_clean_xdr_fst1_6", "clean", _balanced(12, 12, 12),
        "Clean FST I-VI under static neutral XDR (>= 45 lux)",
    ),
    ScenarioSpec(
        "C02_clean_tungsten_fst56_motion", "clean", _balanced(0, 0, 24),
        "Clean FST V-VI under dim 2700K tungsten + mild head motion",
    ),
    ScenarioSpec(
        "C03_clean_tungsten_fst12_34_motion", "clean", _balanced(24, 12, 0),
        "Matched FST I-II & III-IV under dim 2700K tungsten + mild head motion",
    ),
    ScenarioSpec(
        "R01_fst56_glare_1cheek_occl", "recoverable", _balanced(0, 0, 24),
        "FST V-VI + glasses rim glare + partial 1-cheek occlusion (recoverable)",
    ),
    ScenarioSpec(
        "R02_talking_xdr_clean_fh", "recoverable", _balanced(8, 8, 8),
        "Casual non-rhythmic talking + static XDR + clean rigid forehead (P1 fallback)",
    ),
    ScenarioSpec(
        "A01_rhythmic_chewing_clean_light", "must_abstain", _balanced(8, 8, 8),
        "Rhythmic chewing (1.5 Hz) + clean static XDR (must abstain)",
    ),
    ScenarioSpec(
        "A02_60hz_ksf_flicker_live_face", "must_abstain", _balanced(8, 8, 8),
        "60 Hz KSF LED flicker (VFR sag aliasing) + live face (must abstain)",
    ),
    ScenarioSpec(
        "A03_dark_0p8pct_screen_glow_fst56", "must_abstain", _balanced(0, 0, 24),
        "Dark-room 0.8% dynamic screen glow + FST V-VI (must abstain)",
    ),
    ScenarioSpec(
        "A04_compound_talking_60hz_flicker", "must_abstain", _balanced(8, 8, 8),
        "Compound talking + 60 Hz KSF flicker (must abstain; zero P1 bypass)",
    ),
    ScenarioSpec(
        "A05_low_cri_awb_step_fst56", "must_abstain", _balanced(0, 0, 24),
        "Low-CRI Ra~72 LED + brief AWB step + FST V-VI (must abstain)",
    ),
    ScenarioSpec(
        "A06_null_static_photo_1pct_drift", "must_abstain", _balanced(8, 8, 8),
        "Null / static photo (0% BVP) + 1% global drift (must abstain)",
    ),
    ScenarioSpec(
        "S01_1cheek_occl_1tile_flicker_seam", "seam_stress", _balanced(8, 8, 8),
        "Seam test: 1-cheek occlusion + localized 1-tile flicker + clean forehead/other cheek",
    ),
    ScenarioSpec(
        "S02_2tile_screen_refl_mild_jaw", "seam_stress", _balanced(8, 8, 8),
        "Stress test: 2-tile correlated screen reflection + mild jaw motion",
    ),
)

SEAM_SCENARIO_SPECS: Tuple[ScenarioSpec, ...] = (
    ScenarioSpec(
        "T01_talking_plus_awb_step", "must_abstain", _balanced(8, 8, 8),
        "Seam 1: Expressive talking + simultaneous global ISP AWB gain step (must abstain; 0% leakage)",
    ),
    ScenarioSpec(
        "T02_talking_only_expressive_cheeks", "recoverable", _balanced(8, 8, 8),
        "Seam 1: Expressive talking with bilateral cheek-folding shifts, no AWB step (P1 recovery; 0% FVR)",
    ),
    ScenarioSpec(
        "T03_tungsten_fst56_high_b_noise", "clean", _balanced(0, 0, 24),
        "Seam 2a: Dim 2700K tungsten + elevated B-channel read noise + mild motion, FST V-VI (0% FVR)",
    ),
    ScenarioSpec(
        "T04_tungsten_fst12_high_b_noise", "clean", _balanced(24, 0, 0),
        "Seam 2a: Matched FST I-II control under dim 2700K tungsten + elevated B-channel read noise",
    ),
    ScenarioSpec(
        "T05_tungsten_fst56_1tile_interference", "recoverable", _balanced(0, 0, 24),
        "Seam 2a+2b: Dim 2700K tungsten + FST V-VI + localized 1-tile chromatic interference (0% FVR, 0% WL)",
    ),
    ScenarioSpec(
        "T06_tungsten_dark_chromatic_swing", "must_abstain", _balanced(8, 8, 8),
        "Seam 2 safety: Dim 2700K tungsten + dark-room 0.8% dynamic chromatic screen swing (0% FAR)",
    ),
    ScenarioSpec(
        "T07_tungsten_whole_cheek_gradient", "must_abstain", _balanced(8, 8, 8),
        "Seam 2 safety: Dim 2700K tungsten + whole-cheek (2-tile) lateral chromatic lighting gradient (0% FAR)",
    ),
)

ALL_SCENARIO_SPECS: Tuple[ScenarioSpec, ...] = SCENARIO_SPECS + SEAM_SCENARIO_SPECS
SCENARIO_MAP: Dict[str, ScenarioSpec] = {s.scenario_id: s for s in ALL_SCENARIO_SPECS}


# Pre-generated standard-normal pool for blazingly fast deterministic noise injection
_POOL_RNG = random.Random(2026122901)
_GAUSS_POOL_N = 65536
_GAUSS_POOL: Tuple[float, ...] = tuple(_POOL_RNG.gauss(0.0, 1.0) for _ in range(_GAUSS_POOL_N))


def _noise_vec(rng: random.Random, n: int, std: float) -> List[float]:
    start = rng.randrange(0, _GAUSS_POOL_N - n)
    return [v * std for v in _GAUSS_POOL[start : start + n]]


def _clamp8(v: float) -> float:
    if v <= 0.0:
        return 0.0
    if v >= 255.0:
        return 255.0
    return v


def _det_seed(split: str, scenario_id: str, seed: int) -> int:
    digest = hashlib.sha256(f"{split}:{scenario_id}:{seed}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "little")


def _ksf_transfer(freq_hz: float, tau_s: float = KSF_TAU_S) -> Tuple[float, float]:
    wt = TWO_PI * freq_hz * tau_s
    return 1.0 / math.sqrt(1.0 + wt * wt), -math.atan(wt)


def _pwm_harmonics(freq_hz: float, duty: float = 0.50, n_harm: int = 5) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for m in range(1, n_harm + 1):
        amp = (2.0 * math.sin(math.pi * m * duty)) / (math.pi * m * duty)
        if abs(amp) > 1e-4:
            out.append((m * freq_hz, amp))
    return out


def _pick_separated_bpm(rng: random.Random, lo: float, hi: float, hr_bpm: Optional[float], min_sep: float = 20.0) -> float:
    for _ in range(80):
        cand = rng.uniform(lo, hi)
        if hr_bpm is None or abs(cand - hr_bpm) >= min_sep:
            return cand
    mid = 0.5 * (lo + hi)
    if hr_bpm is not None and abs(mid - hr_bpm) < min_sep:
        return hi if hr_bpm < mid else lo
    return mid


def _make_bvp_wave(rng: random.Random, hr_bpm: float, times: Sequence[float]) -> List[float]:
    f0 = hr_bpm / 60.0
    phi0 = rng.uniform(0.0, TWO_PI)
    phi2 = rng.uniform(-0.30, 0.30)
    hrv_f = rng.uniform(0.14, 0.22)
    hrv_a = rng.uniform(0.35, 0.60) / 60.0
    hrv_p = rng.uniform(0.0, TWO_PI)
    out = [0.0] * len(times)
    phase = phi0
    prev_t = times[0]
    for i, t in enumerate(times):
        dt = t - prev_t if i > 0 else 0.0
        prev_t = t
        inst_f = f0 + hrv_a * math.sin(TWO_PI * hrv_f * t + hrv_p)
        phase += TWO_PI * inst_f * dt
        out[i] = math.sin(phase) + 0.24 * math.sin(2.0 * phase + phi2)
    return out


def _make_irregular_speech(rng: random.Random, scale: float = 1.0) -> Tuple[List[float], List[float], List[float]]:
    """Irregular conversational speech (2.6-5.6 Hz syllabic + irregular pauses, 1b43878)."""
    n = N_FRAMES
    env = [0.0] * n
    t_cur = rng.uniform(0.4, 1.6)
    while t_cur < 18.2:
        dur = rng.uniform(1.6, 3.4)
        amp = rng.uniform(0.78, 1.15) * scale
        t_end = min(19.6, t_cur + dur)
        for i in range(n):
            t = i / FS
            if t_cur <= t <= t_end:
                u = (t - t_cur) / max(0.2, t_end - t_cur)
                w = math.sin(math.pi * u) ** 0.75
                if amp * w > env[i]:
                    env[i] = amp * w
        t_cur = t_end + rng.uniform(0.9, 2.5)

    syll_f = [rng.uniform(2.65, 3.3), rng.uniform(3.45, 4.3), rng.uniform(4.5, 5.5)]
    syll_p = [rng.uniform(0.0, TWO_PI) for _ in syll_f]
    pros_f1, pros_f2 = rng.uniform(0.24, 0.42), rng.uniform(0.44, 0.62)
    pros_p1, pros_p2 = rng.uniform(0.0, TWO_PI), rng.uniform(0.0, TWO_PI)

    jaw = [0.0] * n
    mar = [0.0] * n
    lip = [0.0] * n
    ar = 0.0
    for i in range(n):
        t = i / FS
        e = env[i]
        syll = (
            0.42 * math.sin(TWO_PI * syll_f[0] * t + syll_p[0])
            + 0.35 * math.sin(TWO_PI * syll_f[1] * t + syll_p[1])
            + 0.28 * math.sin(TWO_PI * syll_f[2] * t + syll_p[2])
        )
        pros = (
            0.55 * (0.5 + 0.5 * math.sin(TWO_PI * pros_f1 * t + pros_p1))
            + 0.45 * (0.5 + 0.5 * math.sin(TWO_PI * pros_f2 * t + pros_p2))
        )
        ar = 0.78 * ar + rng.gauss(0.0, 0.20)
        jaw[i] = e * (0.085 * pros + 0.055 * max(-0.6, syll) + 0.020 * ar)
        mar[i] = e * (0.140 * pros + 0.085 * max(-0.5, syll) + 0.030 * ar)
        lip[i] = e * (0.060 * pros + 0.028 * syll + 0.014 * ar)
    return jaw, mar, lip


def _make_ksf_flicker_multiplier(
    times: Sequence[float],
    y_lo: float,
    y_hi: float,
    harmonics: Sequence[Tuple[float, float]],
    base_phase: float,
    t_ro_s: float = 0.010,
    t_exp_s: float = 0.004,
    beta_ac: float = 0.22,
) -> Tuple[List[float], List[float], List[float]]:
    """Rolling-shutter + KSF:Mn4+ phosphor flicker multiplier (R, G, B) for a vertical band.

    Models an indoor overhead 60 Hz mains (120 Hz rectified) KSF:Mn4+ LED lamp mixed with
    static neutral desk lighting (single-lamp KSF tau = 8.1 ms red-phosphor decay, matching
    923f375 M01/F07 physics without artificial dual-illuminant over-saturation).
    """
    y_center = 0.5 * (y_lo + y_hi)
    y_span = y_hi - y_lo
    n = len(times)
    mr = [0.0] * n
    mg = [0.0] * n
    mb = [0.0] * n

    h_params = []
    for f_m, a_m in harmonics:
        h_exp = sinc(f_m * t_exp_s)
        h_patch = sinc(f_m * t_ro_s * y_span)
        base_gain = beta_ac * a_m * h_exp * h_patch
        ksf_g, ksf_phi = _ksf_transfer(f_m)
        h_params.append((f_m, base_gain, ksf_g, ksf_phi))

    # Commercial white LED with subtle 6% KSF:Mn4+ 631 nm red phosphor (tau = 8.1 ms)
    # + 94% fast YAG:Ce red tail and slight 1.5% green-peaked LED tint mixed with static XDR.
    # Produces strong luma & POS S1/S2 alias while keeping BG chromatic RMS ~0.0022 < 0.0028
    # (evading CG4 -> cleanly isolates flicker_veto V1-V4 & P1 zero-bypass!).
    cos = math.cos
    for i, t in enumerate(times):
        t_row = t + y_center * t_ro_s
        l_r = 1.0
        l_g = 1.0
        l_b = 1.0
        for f_m, base_gain, ksf_g, ksf_phi in h_params:
            ang = TWO_PI * f_m * t_row + base_phase
            fast_c = cos(ang)
            l_g += base_gain * 1.010 * fast_c
            l_b += base_gain * 0.990 * fast_c
            l_r += base_gain * (0.95 * fast_c + 0.05 * ksf_g * cos(ang + ksf_phi))
        mr[i] = l_r
        mg[i] = l_g
        mb[i] = l_b
    return mr, mg, mb


def generate_trial(split: str, scenario_id: str, trial_idx: int, seed: int) -> CompoundTrial:
    """Deterministically generate one compound 20.0 s trial."""
    spec = SCENARIO_MAP[scenario_id]
    fst_key = spec.fst_schedule[trial_idx]
    fst = FST_STRATA[fst_key]
    rng = random.Random(_det_seed(split, scenario_id, seed))

    # 1. Select illuminant, lux, background base, and frame timing
    illum_key = "xdr_static"
    lux = rng.uniform(50.0, 68.0)
    bg_luma_base = rng.uniform(55.0, 82.0)
    fps = 30.0
    has_pulse = True
    ksf_flicker = False
    screen_glow_amp = 0.0
    awb_step_on = False
    global_drift_amp = 0.0
    talking_mode = False
    chewing_mode = False
    mild_motion = False
    mild_jaw = False
    glare_1cheek_occl = False
    seam_1tile_flicker = False
    stress_2tile_refl = False
    b_noise_mult = 1.0
    talking_high_syllabic = False
    talking_expressive_plateau = False
    awb_margin_step = False
    tungsten_1tile_idx: Optional[int] = None
    cool_blue_swing = False
    whole_cheek_tiles: Tuple[int, ...] = ()

    if scenario_id == "C01_clean_xdr_fst1_6":
        illum_key = "xdr_static"
        lux = rng.uniform(52.0, 72.0)
        bg_luma_base = rng.uniform(45.0, 75.0)
    elif scenario_id in ("C02_clean_tungsten_fst56_motion", "C03_clean_tungsten_fst12_34_motion"):
        illum_key = "tungsten_2700k"
        lux = rng.uniform(34.0, 48.0)
        bg_luma_base = rng.uniform(42.0, 62.0)
        mild_motion = True
    elif scenario_id == "R01_fst56_glare_1cheek_occl":
        illum_key = "xdr_static"
        lux = rng.uniform(58.0, 76.0)
        bg_luma_base = rng.uniform(52.0, 78.0)
        glare_1cheek_occl = True
    elif scenario_id == "R02_talking_xdr_clean_fh":
        illum_key = "xdr_static"
        lux = rng.uniform(54.0, 74.0)
        bg_luma_base = rng.uniform(50.0, 75.0)
        talking_mode = True
    elif scenario_id == "A01_rhythmic_chewing_clean_light":
        illum_key = "xdr_static"
        lux = rng.uniform(54.0, 74.0)
        bg_luma_base = rng.uniform(52.0, 78.0)
        chewing_mode = True
    elif scenario_id == "A02_60hz_ksf_flicker_live_face":
        illum_key = "xdr_static"
        lux = rng.uniform(54.0, 74.0)
        bg_luma_base = rng.uniform(65.0, 95.0)
        # 29.70 fps VFR sag -> 120 Hz harmonic aliases to |120 - 4*29.70| = 1.20 Hz = 72 BPM!
        fps = rng.choice([29.70, 29.65, 29.75])
        ksf_flicker = True
    elif scenario_id == "A03_dark_0p8pct_screen_glow_fst56":
        illum_key = "xdr_static"
        lux = rng.uniform(19.0, 25.0)
        bg_luma_base = rng.uniform(13.0, 18.0)
        screen_glow_amp = 0.008
    elif scenario_id == "A04_compound_talking_60hz_flicker":
        illum_key = "xdr_static"
        lux = rng.uniform(54.0, 74.0)
        bg_luma_base = rng.uniform(65.0, 95.0)
        fps = rng.choice([29.70, 29.65, 29.75])
        ksf_flicker = True
        talking_mode = True
    elif scenario_id == "A05_low_cri_awb_step_fst56":
        illum_key = "low_cri_led"
        lux = rng.uniform(48.0, 66.0)
        bg_luma_base = rng.uniform(55.0, 80.0)
        awb_step_on = True
    elif scenario_id == "A06_null_static_photo_1pct_drift":
        illum_key = "xdr_static"
        lux = rng.uniform(54.0, 74.0)
        bg_luma_base = rng.uniform(55.0, 80.0)
        has_pulse = False
        global_drift_amp = 0.010
    elif scenario_id == "S01_1cheek_occl_1tile_flicker_seam":
        illum_key = "xdr_static"
        lux = rng.uniform(56.0, 74.0)
        bg_luma_base = rng.uniform(52.0, 78.0)
        seam_1tile_flicker = True
    elif scenario_id == "S02_2tile_screen_refl_mild_jaw":
        illum_key = "xdr_static"
        lux = rng.uniform(50.0, 68.0)
        bg_luma_base = rng.uniform(42.0, 62.0)
        stress_2tile_refl = True
        mild_jaw = True
    elif scenario_id == "T01_talking_plus_awb_step":
        illum_key = "xdr_static"
        lux = rng.uniform(54.0, 74.0)
        bg_luma_base = rng.uniform(50.0, 75.0)
        talking_mode = True
        talking_high_syllabic = True
        awb_step_on = True
        awb_margin_step = True
    elif scenario_id == "T02_talking_only_expressive_cheeks":
        illum_key = "xdr_static"
        lux = rng.uniform(54.0, 74.0)
        bg_luma_base = rng.uniform(50.0, 75.0)
        talking_mode = True
        talking_expressive_plateau = True
    elif scenario_id in ("T03_tungsten_fst56_high_b_noise", "T04_tungsten_fst12_high_b_noise"):
        illum_key = "tungsten_2700k"
        lux = rng.uniform(32.0, 42.0)
        bg_luma_base = rng.uniform(42.0, 62.0)
        mild_motion = True
        b_noise_mult = 2.6
    elif scenario_id == "T05_tungsten_fst56_1tile_interference":
        illum_key = "tungsten_2700k"
        lux = rng.uniform(32.0, 42.0)
        bg_luma_base = rng.uniform(42.0, 62.0)
        mild_motion = True
        b_noise_mult = 2.6
        tungsten_1tile_idx = (3, 4, 5, 6)[trial_idx % 4]
    elif scenario_id == "T06_tungsten_dark_chromatic_swing":
        illum_key = "tungsten_2700k"
        lux = rng.uniform(22.0, 30.0)
        bg_luma_base = rng.uniform(14.0, 20.0)
        b_noise_mult = 2.2
        screen_glow_amp = 0.008
        cool_blue_swing = (trial_idx % 2 == 1)
    elif scenario_id == "T07_tungsten_whole_cheek_gradient":
        illum_key = "tungsten_2700k"
        lux = rng.uniform(34.0, 44.0)
        bg_luma_base = rng.uniform(42.0, 62.0)
        b_noise_mult = 2.2
        whole_cheek_tiles = (3, 4) if (trial_idx % 2 == 0) else (5, 6)

    illum = ILLUMINANTS[illum_key]

    # Exact frame timestamps
    dt_nom = 1.0 / fps
    times = tuple(i * dt_nom for i in range(N_FRAMES))

    # 2. Ground-truth HR and decoy frequencies
    hr_true_bpm: Optional[float] = rng.uniform(64.0, 114.0) if has_pulse else None
    decoy_bpm: Optional[float] = None

    if ksf_flicker:
        # 120 Hz 2nd harmonic of 60 Hz LED aliased at `fps`
        alias_hz = abs(120.0 - 4.0 * fps)
        decoy_bpm = 60.0 * alias_hz
        # Keep true HR cleanly separated from the KSF alias frequency
        if hr_true_bpm is not None and abs(hr_true_bpm - decoy_bpm) < 20.0:
            hr_true_bpm = decoy_bpm + 26.0 if decoy_bpm < 92.0 else decoy_bpm - 26.0
    elif chewing_mode:
        decoy_bpm = _pick_separated_bpm(rng, 82.0, 98.0, hr_true_bpm, min_sep=20.0)
    elif screen_glow_amp > 0.0:
        decoy_bpm = _pick_separated_bpm(rng, 58.0, 138.0, hr_true_bpm, min_sep=22.0)
    elif seam_1tile_flicker or tungsten_1tile_idx is not None:
        decoy_bpm = _pick_separated_bpm(rng, 60.0, 140.0, hr_true_bpm, min_sep=22.0)
    elif stress_2tile_refl or whole_cheek_tiles:
        decoy_bpm = _pick_separated_bpm(rng, 60.0, 138.0, hr_true_bpm, min_sep=22.0)

    # 3. Skin DC levels & sensor noise (anchored to 2746812 square-root AE curve)
    albedo_g = rng.uniform(*fst.albedo_g_range)
    ae_luma_ref = max(28.0, min(145.0, 112.0 * math.sqrt(max(lux, 3.0) / 75.0)))
    dc_g_base = max(12.0, min(215.0, ae_luma_ref * albedo_g))
    iso_gain = max(1.0, min(16.0, 75.0 / max(lux, 3.0)))

    def _chan_noise_std(dc_val: float, awb_gain: float, ccm_mult: float) -> float:
        # Exact 2746812:experiments/screen_glow_gate/scenarios.py sensor noise model
        d = max(dc_val, 6.0)
        shot = 0.0045 * math.sqrt(iso_gain / d)
        read_iso = 0.015 * (iso_gain / d) * awb_gain
        quant = 0.022 / d
        return ccm_mult * math.sqrt(shot * shot + read_iso * read_iso + quant * quant)

    # BVP modulation vector
    bvp_wave = _make_bvp_wave(rng, hr_true_bpm, times) if hr_true_bpm is not None else [0.0] * N_FRAMES
    bvp_ac_g = rng.uniform(*fst.bvp_ac_g_range) * illum.bvp_contrast
    u_scale = bvp_ac_g / illum.u_pbv[1]
    bvp_vec = (illum.u_pbv[0] * u_scale, illum.u_pbv[1] * u_scale, illum.u_pbv[2] * u_scale)

    # Mild natural respiratory / achromatic sway
    resp_f = rng.uniform(0.18, 0.25)
    resp_p = rng.uniform(0.0, TWO_PI)
    sway_amp = rng.uniform(0.0022, 0.0036) if mild_motion else rng.uniform(0.0012, 0.0022)
    sway = [sway_amp * math.sin(TWO_PI * resp_f * t + resp_p) for t in times]

    # 4. Microphone-free landmark kinematics
    d_jaw = [0.65 + v for v in _noise_vec(rng, N_FRAMES, 0.0018)]
    mar = [0.06 + v for v in _noise_vec(rng, N_FRAMES, 0.0022)]
    lip_strain = [v for v in _noise_vec(rng, N_FRAMES, 0.0020)]
    brow_height = [0.22 + v for v in _noise_vec(rng, N_FRAMES, 0.0018)]
    yaw_deg = [rng.uniform(-2.0, 2.0) + v for v in _noise_vec(rng, N_FRAMES, 0.12)]
    pitch_deg = [rng.uniform(-2.0, 2.0) + v for v in _noise_vec(rng, N_FRAMES, 0.12)]
    fh_skin = [0.95 + v for v in _noise_vec(rng, N_FRAMES, 0.005)]
    ch_skin = [0.95 + v for v in _noise_vec(rng, N_FRAMES, 0.005)]

    cheek_deform_wave = [0.0] * N_FRAMES
    fh_deform_wave = [0.0] * N_FRAMES

    if mild_motion:
        mf = rng.uniform(0.18, 0.34)
        mp = rng.uniform(0.0, TWO_PI)
        yaw_a = rng.uniform(3.5, 6.0)
        pitch_a = rng.uniform(2.0, 4.0)
        for i, t in enumerate(times):
            yaw_deg[i] += yaw_a * math.sin(TWO_PI * mf * t + mp)
            pitch_deg[i] += pitch_a * math.sin(TWO_PI * (mf * 1.15) * t + mp + 0.7)

    if talking_mode:
        # Exact 1b43878 S03 non-stationary conversational speech-cheek deformation:
        # irregular bursts with distinct 1st/2nd-half non-stationary frequencies & broadband jitter
        j_ac, m_ac, l_ac = _make_irregular_speech(rng, scale=1.0)
        f_ch1 = _pick_separated_bpm(rng, 52.0, 140.0, hr_true_bpm, min_sep=18.0) / 60.0
        f_ch2 = _pick_separated_bpm(rng, 52.0, 140.0, hr_true_bpm, min_sep=18.0) / 60.0
        f_ch3 = _pick_separated_bpm(rng, 52.0, 140.0, hr_true_bpm, min_sep=18.0) / 60.0
        p_ch1, p_ch2, p_ch3 = rng.uniform(0.0, TWO_PI), rng.uniform(0.0, TWO_PI), rng.uniform(0.0, TWO_PI)
        ch_noise = _noise_vec(rng, N_FRAMES, 0.0055)
        for i, t in enumerate(times):
            d_jaw[i] += j_ac[i]
            mar[i] += m_ac[i]
            lip_strain[i] += l_ac[i]
            burst = min(1.0, abs(j_ac[i]) / 0.045)
            f_half = f_ch1 if i < (N_FRAMES >> 1) else f_ch2
            p_half = p_ch1 if i < (N_FRAMES >> 1) else p_ch2
            cheek_deform_wave[i] = (0.10 + 0.90 * burst) * (
                0.014 * math.sin(TWO_PI * f_half * t + p_half)
                + 0.009 * math.sin(TWO_PI * f_ch3 * t + p_ch3)
                + ch_noise[i]
            )
    elif chewing_mode and decoy_bpm is not None:
        # Exact 1b43878 A01 rhythmic chewing: bilaterally symmetric cheek + mild forehead recoil
        f_chew = decoy_bpm / 60.0
        p_chew = rng.uniform(0.0, TWO_PI)
        j_amp = rng.uniform(0.055, 0.085)
        m_amp = rng.uniform(0.055, 0.085)
        for i, t in enumerate(times):
            w = math.sin(TWO_PI * f_chew * t + p_chew) + 0.28 * math.sin(2.0 * TWO_PI * f_chew * t + p_chew)
            d_jaw[i] += j_amp * (0.5 + 0.5 * w)
            mar[i] += m_amp * (0.5 + 0.5 * w)
            lip_strain[i] += 0.025 * w
            cheek_deform_wave[i] = 0.012 * w
            fh_deform_wave[i] = 0.0065 * w
    elif mild_jaw:
        # Mild intermittent jaw fidgeting / murmuring right around P1 threshold
        j_ac, m_ac, l_ac = _make_irregular_speech(rng, scale=0.38)
        for i in range(N_FRAMES):
            d_jaw[i] += j_ac[i]
            mar[i] += m_ac[i]
            lip_strain[i] += l_ac[i]
            cheek_deform_wave[i] = 0.005 * (j_ac[i] / 0.032)

    if glare_1cheek_occl:
        # 1 of 4 cheek sub-tiles (lc_lower) occluded -> ~75% cheek skin visible (>= 0.70)
        ch_skin = [0.76 + v for v in _noise_vec(rng, N_FRAMES, 0.006)]
    elif seam_1tile_flicker:
        ch_skin = [0.76 + v for v in _noise_vec(rng, N_FRAMES, 0.006)]

    # 5. Flicker harmonics (if KSF 60 Hz mains -> 120 Hz rectified LED ripple enabled)
    # Typical non-flicker-free 120 Hz overhead LED (22% ripple, beta_ac = 0.35 -> ~5.1% optical luma
    # ripple, ~0.75% KSF POS residual, BG chromatic RMS ~ 0.0023 < 0.0028 CG4 floor).
    ksf_harmonics = [(120.0, 0.32)] if ksf_flicker else []
    ksf_base_phase = rng.uniform(0.0, TWO_PI)

    # 6. Dynamic screen glow waveform (A03) or 2-tile reflection waveform (S02)
    scr_phase = rng.uniform(0.0, TWO_PI)
    scr_wave = [0.0] * N_FRAMES
    if (screen_glow_amp > 0.0 or stress_2tile_refl) and decoy_bpm is not None:
        f_scr = decoy_bpm / 60.0
        for i, t in enumerate(times):
            scr_wave[i] = (
                math.sin(TWO_PI * f_scr * t + scr_phase)
                + 0.28 * math.sin(2.0 * TWO_PI * f_scr * t + scr_phase + 0.5)
            )

    # 7. Brief AWB step waveform (A05 or T01)
    if awb_margin_step:
        awb_t0 = rng.randint(100, 140) if (trial_idx % 2 == 0) else rng.randint(460, 500)
        # Camera ISP green-magenta AWB tint step at Hann margin (CG4 e_bg < 0.0028)
        awb_dr = rng.uniform(0.038, 0.048) * rng.choice([-1.0, 1.0])
        awb_db = awb_dr * rng.uniform(0.42, 0.52)
    else:
        awb_t0 = rng.randint(150, 420)
        awb_dr = rng.uniform(0.048, 0.068) * rng.choice([-1.0, 1.0])
        awb_db = -awb_dr * rng.uniform(0.85, 1.15)

    # Extra expressive speech cheek-folding patterns for Seam-1 targeted stress (T01, T02)
    if talking_high_syllabic:
        # Natural conversational utterance cheek-fold transition overlapping awb_t0
        # counteracts the ISP tint step on deformed cheeks (ROI 1 & ROI 2) while leaving
        # rigid upper-forehead + glabella sub-tiles (0, 1, 2) fully exposed to the AWB step.
        # Keep HF syllabic ripple moderate so shf_g stays well below CG3 Tier-2 (0.0055).
        sf1 = rng.uniform(2.8, 3.6)
        sp1 = rng.uniform(0.0, TWO_PI)
        for i, t in enumerate(times):
            syll_mod = 0.008 * math.sin(TWO_PI * sf1 * t + sp1)
            u_fold = 0.5 * (1.0 + math.tanh((i - awb_t0) / 8.0))
            cheek_deform_wave[i] += syll_mod + (awb_dr / 1.10) * u_fold
    elif talking_expressive_plateau:
        # Sustained bilateral utterance-onset cheek-raise plateaus (~4.8-5.8% along U_JAW_SHADOW,
        # 2.4-3.4 s duration, ~0.15 s cosine ramp edges -> trips coarse 2-of-3 AWB quorum on
        # ROI 1 & ROI 2 while staying below CG4 cardiac ceiling).
        p_starts = (rng.randint(85, 145), rng.randint(320, 405))
        for st in p_starts:
            dur = rng.randint(75, 102)
            ramp = 5
            amp_p = rng.uniform(0.048, 0.058)
            en = min(N_FRAMES - 15, st + dur)
            for i in range(st, en):
                if i < st + ramp:
                    w = 0.5 * (1.0 - math.cos(math.pi * (i - st) / float(ramp)))
                elif i >= en - ramp:
                    w = 0.5 * (1.0 - math.cos(math.pi * (en - i) / float(ramp)))
                else:
                    w = 1.0
                cheek_deform_wave[i] += amp_p * w

    # 8. Global 1% drift waveform (A06 null photo)
    drift_f_slow = rng.uniform(0.09, 0.16)
    drift_f_card = rng.uniform(0.95, 1.85)
    drift_p1 = rng.uniform(0.0, TWO_PI)
    drift_p2 = rng.uniform(0.0, TWO_PI)
    drift_wave = [0.0] * N_FRAMES
    if global_drift_amp > 0.0:
        for i, t in enumerate(times):
            # 1% global drift (mostly slow illumination drift + 0.35% faint cardiac-band drift)
            drift_wave[i] = global_drift_amp * (
                0.75 * math.sin(TWO_PI * drift_f_slow * t + drift_p1)
                + 0.35 * math.sin(TWO_PI * drift_f_card * t + drift_p2)
            )

    # 9. Localized 1-tile flicker decoy (S01 / T05) or whole-cheek lateral gradient (T07)
    s01_wave = [0.0] * N_FRAMES
    if (seam_1tile_flicker or tungsten_1tile_idx is not None or whole_cheek_tiles) and decoy_bpm is not None:
        f_d = decoy_bpm / 60.0
        p_d = rng.uniform(0.0, TWO_PI)
        amp_d = 0.014 if seam_1tile_flicker else (0.013 if tungsten_1tile_idx is not None else 0.011)
        for i, t in enumerate(times):
            s01_wave[i] = amp_d * math.sin(TWO_PI * f_d * t + p_d)

    # 10. Generate the 7 anatomical skin sub-tiles
    tiles_raw: List[TileRGB] = []
    tiles_masked: List[TileRGB] = []
    tile_f_clip: List[List[float]] = []

    for k in range(7):
        tile_jitter = rng.uniform(0.95, 1.05)
        shade = SHADING_WEIGHTS[k] * tile_jitter
        perf = PERFUSION_WEIGHTS[k]
        if glare_1cheek_occl and k == 4:  # lc_lower partial occlusion (achromatic shadow, zero BVP)
            shade *= 0.52
            perf = 0.0
        elif seam_1tile_flicker and k == 4:  # lc_lower partial occlusion
            shade *= 0.55
            perf = 0.0

        dc_g = dc_g_base * shade
        dc_r = dc_g * fst.albedo_r_over_g * illum.skin_tint[0]
        dc_b = dc_g * fst.albedo_b_over_g * illum.skin_tint[2]

        # Sensor relative noise per channel
        nr_std = _chan_noise_std(dc_r, 1.0, illum.ccm_noise_mult)
        ng_std = _chan_noise_std(dc_g, 1.0, illum.ccm_noise_mult)
        nb_std = _chan_noise_std(dc_b, illum.awb_b_gain, illum.ccm_noise_mult) * b_noise_mult
        if (glare_1cheek_occl or seam_1tile_flicker) and k == 4:
            nr_std *= 2.2
            ng_std *= 2.2
            nb_std *= 2.2

        noise_r = _noise_vec(rng, N_FRAMES, nr_std)
        noise_g = _noise_vec(rng, N_FRAMES, ng_std)
        noise_b = _noise_vec(rng, N_FRAMES, nb_std)

        # Rolling-shutter KSF flicker multiplier for this tile's row span
        if ksf_flicker:
            y0, y1 = TILE_Y_BOUNDS[k]
            fl_r, fl_g, fl_b = _make_ksf_flicker_multiplier(
                times, y0, y1, ksf_harmonics, ksf_base_phase
            )
        else:
            fl_r = fl_g = fl_b = None

        # Specular clip fraction for this tile
        clip_base = 0.0
        if glare_1cheek_occl and k in (3, 5):  # eyeglasses rim glare on upper malar tiles
            clip_base = rng.uniform(0.14, 0.19)
        elif stress_2tile_refl and k in (3, 5):  # 2-tile specular screen reflection on glasses/malar
            clip_base = rng.uniform(0.13, 0.17)

        fclip_k = [max(0.0, min(0.95, clip_base + v)) for v in _noise_vec(rng, N_FRAMES, 0.005 if clip_base > 0 else 0.0)]

        rr_mask = [0.0] * N_FRAMES
        gg_mask = [0.0] * N_FRAMES
        bb_mask = [0.0] * N_FRAMES
        rr_raw = [0.0] * N_FRAMES
        gg_raw = [0.0] * N_FRAMES
        bb_raw = [0.0] * N_FRAMES

        is_cheek = k >= 3
        # Realistic 3D surface-normal projection of head sway keeps common_mode_ratio in [0.50, 0.86]
        sway_gain = (0.75, 1.25, 0.85, 0.55, 0.45, 1.30, 1.15)[k]
        tile_slow_f = rng.uniform(0.11, 0.24)
        tile_slow_p = rng.uniform(0.0, TWO_PI)
        tile_slow_a = rng.uniform(0.0018, 0.0032)
        for i in range(N_FRAMES):
            bw = bvp_wave[i] * perf
            sw = sway[i] * sway_gain + tile_slow_a * math.sin(TWO_PI * tile_slow_f * times[i] + tile_slow_p)

            # Base diffuse relative modulation
            mr = 1.0 - bvp_vec[0] * bw + sw + noise_r[i]
            mg = 1.0 - bvp_vec[1] * bw + sw + noise_g[i]
            mb = 1.0 - bvp_vec[2] * bw + sw + noise_b[i]

            # Cheek deformation (or chewing forehead recoil)
            if is_cheek and cheek_deform_wave[i] != 0.0:
                cd = cheek_deform_wave[i] * (1.10 if k in (4, 6) else 0.90)
                mr += U_JAW_SHADOW[0] * cd
                mg += U_JAW_SHADOW[1] * cd
                mb += U_JAW_SHADOW[2] * cd
            elif (not is_cheek) and fh_deform_wave[i] != 0.0:
                fd = fh_deform_wave[i]
                mr += U_JAW_SHADOW[0] * fd
                mg += U_JAW_SHADOW[1] * fd
                mb += U_JAW_SHADOW[2] * fd

            # Dynamic dark-room screen glow (A03 / T06): chromatic swing across skin
            if screen_glow_amp > 0.0:
                sg = screen_glow_amp * scr_wave[i]
                if cool_blue_swing:
                    mr -= 0.40 * sg
                    mg -= 0.20 * sg
                    mb += 1.85 * sg
                else:
                    mr += 1.15 * sg
                    mg -= 0.65 * sg
                    mb += 1.45 * sg

            # 2-tile correlated screen reflection on upper malar cheeks (S02)
            if stress_2tile_refl and k in (3, 5):
                sr = 0.0115 * scr_wave[i]
                mr += 1.10 * sr
                mg -= 0.70 * sr
                mb += 1.35 * sr

            # Localized 1-tile interference (S01 on rc_lower, T05 on tungsten_1tile_idx)
            # or whole-cheek 2-tile lateral lighting gradient (T07)
            if (seam_1tile_flicker and k == 6) or (tungsten_1tile_idx is not None and k == tungsten_1tile_idx):
                d1 = s01_wave[i]
                mr += 0.90 * d1
                mg -= 0.85 * d1
                mb += 1.10 * d1
            elif whole_cheek_tiles and k in whole_cheek_tiles:
                d1 = s01_wave[i]
                mr += 0.90 * d1
                mg -= 0.85 * d1
                mb += 1.05 * d1

            # Brief AWB step (A05)
            if awb_step_on and i >= awb_t0:
                mr *= 1.0 + awb_dr
                mb *= 1.0 + awb_db

            # Global 1% drift on null photo (A06): mostly achromatic + faint chromatic tilt
            if global_drift_amp > 0.0:
                dw = drift_wave[i]
                mr += dw * 1.15
                mg += dw * 0.95
                mb += dw * 1.25

            # KSF 60 Hz rolling-shutter LED flicker
            if fl_r is not None:
                mr *= fl_r[i]
                mg *= fl_g[i]
                mb *= fl_b[i]

            r_d = _clamp8(dc_r * mr)
            g_d = _clamp8(dc_g * mg)
            b_d = _clamp8(dc_b * mb)
            rr_mask[i] = r_d
            gg_mask[i] = g_d
            bb_mask[i] = b_d

            fc = fclip_k[i]
            if fc > 0.0:
                # Clipped specular highlight pixels (~252-255, zero BVP)
                spec_v = 252.0 + (2.5 * scr_wave[i] if stress_2tile_refl else 0.0)
                rr_raw[i] = _clamp8((1.0 - fc) * r_d + fc * spec_v)
                gg_raw[i] = _clamp8((1.0 - fc) * g_d + fc * spec_v)
                bb_raw[i] = _clamp8((1.0 - fc) * b_d + fc * spec_v)
            else:
                rr_raw[i] = r_d
                gg_raw[i] = g_d
                bb_raw[i] = b_d

        tiles_raw.append((rr_raw, gg_raw, bb_raw))
        tiles_masked.append((rr_mask, gg_mask, bb_mask))
        tile_f_clip.append(fclip_k)

    # 11. Generate 4 row-aligned bilateral background patches (L1, R1, L2, R2)
    bg_patches: Dict[str, TileRGB] = {}
    bg_hygiene: Dict[str, PatchHygiene] = {}
    for pname, (y0, y1) in BG_Y_BOUNDS.items():
        bg_dc = bg_luma_base * rng.uniform(0.95, 1.05)
        br_dc = bg_dc * 1.02 * illum.skin_tint[0] * 0.88
        bg_dc_g = bg_dc
        bb_dc = bg_dc * 0.96 * illum.skin_tint[2] * 1.05
        bg_noise_std = 0.0012 * math.sqrt(iso_gain)
        nr = _noise_vec(rng, N_FRAMES, bg_noise_std)
        ng = _noise_vec(rng, N_FRAMES, bg_noise_std)
        nb = _noise_vec(rng, N_FRAMES, bg_noise_std * max(1.0, illum.awb_b_gain * 0.7))

        if ksf_flicker:
            fl_r, fl_g, fl_b = _make_ksf_flicker_multiplier(
                times, y0, y1, ksf_harmonics, ksf_base_phase
            )
        else:
            fl_r = fl_g = fl_b = None

        br = [0.0] * N_FRAMES
        bg = [0.0] * N_FRAMES
        bb = [0.0] * N_FRAMES
        y_vals = [0.0] * N_FRAMES
        for i in range(N_FRAMES):
            mr = 1.0 + nr[i]
            mg = 1.0 + ng[i]
            mb = 1.0 + nb[i]
            if screen_glow_amp > 0.0:
                # Dynamic dark-room screen glow illuminates background periphery strongly
                sg = screen_glow_amp * 0.85 * scr_wave[i]
                if cool_blue_swing:
                    mr -= 0.40 * sg
                    mg -= 0.20 * sg
                    mb += 1.85 * sg
                else:
                    mr += 1.15 * sg
                    mg -= 0.65 * sg
                    mb += 1.45 * sg
            elif stress_2tile_refl:
                # Faint screen spill on background wall (~0.25% AC/DC)
                sr = 0.0028 * scr_wave[i]
                mr += 1.10 * sr
                mg -= 0.70 * sr
                mb += 1.35 * sr
            if awb_step_on and i >= awb_t0:
                mr *= 1.0 + awb_dr
                mb *= 1.0 + awb_db
            if global_drift_amp > 0.0:
                dw = drift_wave[i]
                mr += dw * 1.15
                mg += dw * 0.95
                mb += dw * 1.25
            if fl_r is not None:
                mr *= fl_r[i]
                mg *= fl_g[i]
                mb *= fl_b[i]
            rv = _clamp8(br_dc * mr)
            gv = _clamp8(bg_dc_g * mg)
            bv = _clamp8(bb_dc * mb)
            br[i], bg[i], bb[i] = rv, gv, bv
            y_vals[i] = 0.299 * rv + 0.587 * gv + 0.114 * bv

        bg_patches[pname] = (br, bg, bb)
        ys_sorted = sorted(y_vals)
        med_y = ys_sorted[N_FRAMES >> 1]
        mad_y = sorted(abs(v - med_y) for v in y_vals)[N_FRAMES >> 1]
        bg_hygiene[pname] = PatchHygiene(
            median_y=med_y,
            clipped_frac=0.0,
            skin_frac=0.0,
            sobel_max_grad=4.0,
            valid_pixel_count=1024,
            valid_frame_frac=1.0,
            temporal_mad=mad_y,
        )

    # 12. Generate 32 non-face rolling-shutter row luma bins (Rule V3)
    rs_rows: List[List[float]] = []
    for r_idx in range(N_RS_ROWS):
        y0 = r_idx / float(N_RS_ROWS)
        y1 = (r_idx + 1) / float(N_RS_ROWS)
        # Static vertical wall texture (+/- 15% gradient + sinusoid) cancelled by temporal mean
        static_tex = 1.0 + 0.12 * (y0 - 0.5) + 0.05 * math.sin(TWO_PI * 2.0 * y0)
        row_dc = max(25.0, bg_luma_base) * static_tex
        rn = _noise_vec(rng, N_FRAMES, 0.0014 * math.sqrt(iso_gain))
        if ksf_flicker:
            fl_r, fl_g, fl_b = _make_ksf_flicker_multiplier(
                times, y0, y1, ksf_harmonics, ksf_base_phase
            )
            row = [
                row_dc * (0.299 * fl_r[i] + 0.587 * fl_g[i] + 0.114 * fl_b[i] + rn[i])
                for i in range(N_FRAMES)
            ]
        elif global_drift_amp > 0.0:
            row = [row_dc * (1.0 + rn[i] + drift_wave[i]) for i in range(N_FRAMES)]
        else:
            row = [row_dc * (1.0 + v) for v in rn]
        rs_rows.append(row)

    kin = KinematicsData(
        d_jaw=tuple(d_jaw),
        mar=tuple(mar),
        lip_strain=tuple(lip_strain),
        brow_height=tuple(brow_height),
        yaw_deg=tuple(yaw_deg),
        pitch_deg=tuple(pitch_deg),
        forehead_skin_frac=tuple(fh_skin),
        cheek_skin_frac=tuple(ch_skin),
    )

    return CompoundTrial(
        split=split,
        scenario_id=scenario_id,
        group=spec.group,
        seed=seed,
        fst_stratum=fst_key,
        hr_true_bpm=hr_true_bpm,
        decoy_bpm=decoy_bpm,
        times=times,
        tiles_raw=tuple(tiles_raw),
        tiles_masked=tuple(tiles_masked),
        tile_f_clip=tuple(tile_f_clip),
        bg_patches=bg_patches,
        bg_hygiene=bg_hygiene,
        rs_row_luma=tuple(rs_rows),
        kin=kin,
    )


def iter_split_trials(split: str) -> Iterator[CompoundTrial]:
    """Yield deterministic trials for 'primary' (336), 'heldout' (336), or 'v2_unseen' (504)."""
    if split == "primary":
        for spec in SCENARIO_SPECS:
            for idx in range(len(spec.fst_schedule)):
                yield generate_trial(split, spec.scenario_id, idx, 1000 + idx)
        return
    if split == "heldout":
        for spec in SCENARIO_SPECS:
            for idx in range(len(spec.fst_schedule)):
                yield generate_trial(split, spec.scenario_id, idx, 2000 + idx)
        return
    if split == "v2_unseen":
        # Strictly disjoint unseen seeds within 50000..50099:
        # 50000..50035 for the 13 original scenarios (n=336), 50040..50063 for T01..T07 (n=168).
        for spec in SCENARIO_SPECS:
            for idx in range(len(spec.fst_schedule)):
                yield generate_trial(split, spec.scenario_id, idx, 50000 + idx)
        for spec in SEAM_SCENARIO_SPECS:
            for idx in range(len(spec.fst_schedule)):
                yield generate_trial(split, spec.scenario_id, idx, 50040 + idx)
        return
    raise ValueError(f"Unknown split: {split!r}")
