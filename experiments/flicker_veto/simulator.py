"""Pure-stdlib synthetic rolling-shutter LED PWM & cardiac BVP scene simulator."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .dsp import TWO_PI, sinc

# Geometry locked in README.md §2 (matching pulse/video.py & 373f075 §1.5).
Y_FACE = 0.20
H_FACE = 0.35
Y_FOREHEAD = (Y_FACE + 0.13 * H_FACE, Y_FACE + 0.30 * H_FACE)  # [0.2455, 0.3050], center 0.27525
Y_CHEEKS = (Y_FACE + 0.55 * H_FACE, Y_FACE + 0.72 * H_FACE)    # [0.3925, 0.4520], center 0.42225
Y_BG_LOW = (0.72525, 0.82525)                                   # center 0.77525 -> Δy_fh_low = 0.500 H
N_RS_ROWS = 32

# Optical & physiological constants.
KSF_TAU_S = 0.0081  # 8.1 ms KSF:Mn4+ red phosphor decay (Sijbom et al. 2017)
SKIN_ALBEDO = (0.62, 0.44, 0.34)
WALL_ALBEDO = (0.58, 0.56, 0.53)
# Dual-illuminant indoor office/desk mix: warm ambient DC + green-peaked fluorescent/phosphor AC
# (avoids the degenerate POS/CHROM linear sign-cancellation axis).
S_DC_AMBIENT = (1.15, 0.96, 0.88)
S_AC_LAMP = (0.62, 1.28, 0.86)
U_BVP = (0.33, 0.77, 0.54)  # Green-dominant hemoglobin absorption direction (Wang et al. 2017)

# Precomputed 4096-entry sRGB gamma LUT (precision < 0.02 / 255, 6x faster than pow()).
_LUT_N = 4096
_SRGB_LUT: Tuple[float, ...] = tuple(
    255.0 * ((i / _LUT_N) ** (1.0 / 2.2)) for i in range(_LUT_N + 1)
)
# Deterministic pre-generated standard-normal pool for fast C-level noise injection.
_POOL_RNG = random.Random(20261229)
_GAUSS_POOL_N = 32768
_GAUSS_POOL: Tuple[float, ...] = tuple(_POOL_RNG.gauss(0.0, 1.0) for _ in range(_GAUSS_POOL_N))


def _noise_vec(rng: random.Random, n: int, std: float) -> List[float]:
    start = rng.randrange(0, _GAUSS_POOL_N - n)
    return [v * std for v in _GAUSS_POOL[start : start + n]]


def _srgb8(lin: float) -> float:
    if lin <= 0.0:
        return 0.0
    if lin >= 1.0:
        return 255.0
    return _SRGB_LUT[int(lin * _LUT_N)]


def ksf_transfer(freq_hz: float, tau_s: float = KSF_TAU_S) -> Tuple[float, float]:
    """Exact first-order KSF:Mn4+ phosphor response: (gain, phase_rad)."""
    w_tau = TWO_PI * freq_hz * tau_s
    gain = 1.0 / math.sqrt(1.0 + w_tau * w_tau)
    phase = -math.atan(w_tau)
    return gain, phase


def pwm_harmonics(freq_hz: float, duty: float, n_harmonics: int = 7) -> List[Tuple[float, float]]:
    """Rectangular LED PWM Fourier series harmonics (f_m, a_m) normalized by DC average."""
    out: List[Tuple[float, float]] = []
    for m in range(1, n_harmonics + 1):
        amp = (2.0 * math.sin(math.pi * m * duty)) / (math.pi * m * duty)
        if abs(amp) > 1e-4:
            out.append((m * freq_hz, amp))
    return out


@dataclass(frozen=True)
class HarmonicComponent:
    freq_hz: float
    amp: float
    phase_rad: float = 0.0


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    group: str  # "flicker_only", "contaminated", "clean_pulse"
    description: str
    fps: float
    vfr_jitter_rel: float = 0.0  # Bounded UVC clock-jitter std relative to 1/fps
    t_ro_ms: float = 10.0
    t_exp_ms: float = 4.0
    harmonics: Tuple[HarmonicComponent, ...] = ()
    dual_illuminant: bool = True
    beta_ac: float = 0.55
    ksf_phosphor: bool = False
    has_pulse: bool = False
    hr_bpm_range: Tuple[float, float] = (62.0, 118.0)
    bvp_green_ac_dc: float = 0.0035
    bg_unavailable: bool = False
    head_tilt_row_shift: float = 0.0
    unilateral_shadow_bcg_amp: float = 0.0
    sharp_shadow_sobel_grad: float = 0.0
    roi_noise_std: float = 0.16
    row_noise_std: float = 0.18


@dataclass
class PatchHygieneSample:
    median_y: float
    clipped_frac: float
    skin_frac: float
    sobel_max_grad: float
    valid_pixel_count: int
    valid_frame_frac: float
    temporal_mad: float


@dataclass
class SyntheticWindow:
    scenario_id: str
    group: str
    seed: int
    true_hr_bpm: Optional[float]
    times: List[float]
    face_rgb: List[List[Tuple[float, float, float]]]
    bg_aligned_rgb: Dict[str, List[Tuple[float, float, float]]]
    bg_hygiene: Dict[str, PatchHygieneSample]
    bg_low_rgb: List[Tuple[float, float, float]]
    rs_row_luma: List[List[float]]


def _pwm_components(freq_hz: float, duty: float, mod_scale: float = 1.0) -> Tuple[HarmonicComponent, ...]:
    return tuple(
        HarmonicComponent(freq_hz=f, amp=a * mod_scale)
        for f, a in pwm_harmonics(freq_hz, duty, n_harmonics=6)
    )


def build_preregistered_scenarios() -> List[ScenarioSpec]:
    """Exact 18 preregistered scenarios locked in experiments/flicker_veto/README.md §4."""
    return [
        # --- Group A: Flicker-Only Non-Pulse Controls (10 scenarios) ---
        ScenarioSpec(
            scenario_id="F01_mains60_120hz_vfr2970",
            group="flicker_only",
            description="60 Hz mains (120 Hz ripple, 15%, dual-illum) at 29.70 fps -> 72 BPM",
            fps=29.70,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(120.0, 0.15),),
            dual_illuminant=True,
        ),
        ScenarioSpec(
            scenario_id="F02_mains50_100hz_vfr2470",
            group="flicker_only",
            description="50 Hz mains (100 Hz ripple, 15%, dual-illum) at 24.70 fps -> 72 BPM",
            fps=24.70,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(100.0, 0.15),),
            dual_illuminant=True,
        ),
        ScenarioSpec(
            scenario_id="F03_mains50_asym_2400fps",
            group="flicker_only",
            description="50 Hz asym mains (50 Hz 10% + 100 Hz 15%) at 24.000 fps -> 120 BPM + 4 Hz",
            fps=24.000,
            t_ro_ms=15.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(50.0, 0.10), HarmonicComponent(100.0, 0.15)),
            dual_illuminant=True,
        ),
        ScenarioSpec(
            scenario_id="F04_pwm200hz_vfr2470",
            group="flicker_only",
            description="200 Hz LED PWM (D=0.35, dual-illum) at 24.70 fps -> 144 BPM",
            fps=24.70,
            t_ro_ms=32.5,
            t_exp_ms=2.0,
            harmonics=_pwm_components(200.0, duty=0.35, mod_scale=0.075),
            dual_illuminant=True,
        ),
        ScenarioSpec(
            scenario_id="F05_pwm120hz_drift_3000fps",
            group="flicker_only",
            description="Free-running 121.2 Hz PWM (D=0.30) at exact 30.000 fps (vfr_danger=False)",
            fps=30.000,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=_pwm_components(121.2, duty=0.30, mod_scale=0.09),
            dual_illuminant=True,
        ),
        ScenarioSpec(
            scenario_id="F06_pwm240hz_ntsc2997_harmonics",
            group="flicker_only",
            description="240 Hz PWM (D=0.15) at exact NTSC 29.97003 fps -> 57.6/71.9 BPM (960/1200 Hz) + 0.24 Hz beat",
            fps=30000.0 / 1001.0,
            t_ro_ms=5.7,
            t_exp_ms=0.5,
            harmonics=_pwm_components(240.0, duty=0.15, mod_scale=0.07),
            dual_illuminant=True,
        ),
        ScenarioSpec(
            scenario_id="F07_ksf_single_lamp_120hz_vfr2970",
            group="flicker_only",
            description="Single-lamp 120 Hz KSF red-phosphor (tau=8.1 ms, 20%, NO daylight) at 29.70 fps",
            fps=29.70,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(120.0, 0.20),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
        ),
        ScenarioSpec(
            scenario_id="F08_rs_antiphase_100hz_vfr2470",
            group="flicker_only",
            description="100 Hz KSF LED (8% IEEE-compliant ripple) at 24.70 fps, T_ro=10 ms -> exact 180 deg lag to BG_low",
            fps=24.70,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(100.0, 0.08),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
        ),
        ScenarioSpec(
            scenario_id="F09_vfr_jitter_120hz",
            group="flicker_only",
            description="120 Hz KSF LED under 29.70 fps + 4.5% IQR UVC VFR jitter",
            fps=29.70,
            vfr_jitter_rel=0.024,  # Bounded clock jitter: diff std = sqrt(2)*0.024 = 0.034 -> IQR/med ~ 4.5%
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(120.0, 0.16),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
        ),
        ScenarioSpec(
            scenario_id="F10_bg_unavailable_rs_banding_200hz",
            group="flicker_only",
            description="200 Hz PWM at 24.70 fps with all BG patches rejected -> Rule V3 rescue",
            fps=24.70,
            t_ro_ms=32.5,
            t_exp_ms=2.0,
            harmonics=_pwm_components(200.0, duty=0.35, mod_scale=0.075),
            dual_illuminant=True,
            bg_unavailable=True,
        ),
        # --- Group B: Contaminated Flicker + Human Pulse (3 scenarios) ---
        ScenarioSpec(
            scenario_id="M01_pulse_plus_ksf120_vfr2970",
            group="contaminated",
            description="Human pulse (96 BPM) + dominant 120 Hz KSF LED (29.70 fps -> 72 BPM)",
            fps=29.70,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(120.0, 0.15),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
            has_pulse=True,
            hr_bpm_range=(95.0, 97.0),
        ),
        ScenarioSpec(
            scenario_id="M02_pulse_plus_rs_antiphase_100hz",
            group="contaminated",
            description="Human pulse (102 BPM) + 100 Hz KSF anti-phase (8% ripple, 24.70 fps -> 72 BPM)",
            fps=24.70,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(100.0, 0.08),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
            has_pulse=True,
            hr_bpm_range=(101.0, 103.0),
        ),
        ScenarioSpec(
            scenario_id="M03_pulse_plus_headtilt_rowlag_120hz",
            group="contaminated",
            description="Human pulse (98 BPM) + 120 Hz KSF + 0.15 H head-tilt lag (65 deg)",
            fps=29.70,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(120.0, 0.15),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
            has_pulse=True,
            hr_bpm_range=(97.0, 99.0),
            head_tilt_row_shift=0.15,
        ),
        # --- Group C: Clean Desk-Lighting Cardiac Pulse Controls (5 scenarios) ---
        ScenarioSpec(
            scenario_id="C01_clean_dc_desk_3000fps",
            group="clean_pulse",
            description="Clean DC desk lamp at 30.000 fps + human BVP (62-118 BPM)",
            fps=30.000,
            t_ro_ms=10.0,
            t_exp_ms=8.0,
            harmonics=(),
            dual_illuminant=False,
            beta_ac=0.0,
            has_pulse=True,
            hr_bpm_range=(62.0, 118.0),
        ),
        ScenarioSpec(
            scenario_id="C02_clean_60hz_exact3000fps_outofband",
            group="clean_pulse",
            description="120 Hz KSF indoor LED at exact 30.000 fps (DC alias) + human BVP",
            fps=30.000,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(120.0, 0.15),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
            has_pulse=True,
            hr_bpm_range=(65.0, 115.0),
        ),
        ScenarioSpec(
            scenario_id="C03_clean_50hz_exact3000fps_outofband",
            group="clean_pulse",
            description="100 Hz KSF indoor LED at exact 30.000 fps (10 Hz out-of-band) + human BVP",
            fps=30.000,
            t_ro_ms=10.0,
            t_exp_ms=4.0,
            harmonics=(HarmonicComponent(100.0, 0.15),),
            dual_illuminant=False,
            beta_ac=1.0,
            ksf_phosphor=True,
            has_pulse=True,
            hr_bpm_range=(65.0, 115.0),
        ),
        ScenarioSpec(
            scenario_id="C04_clean_dc_vfr_jitter",
            group="clean_pulse",
            description="Clean DC desk lamp under 29.70 fps + 4.5% IQR VFR jitter + human BVP",
            fps=29.70,
            vfr_jitter_rel=0.024,
            t_ro_ms=10.0,
            t_exp_ms=8.0,
            harmonics=(),
            dual_illuminant=False,
            beta_ac=0.0,
            has_pulse=True,
            hr_bpm_range=(65.0, 115.0),
        ),
        ScenarioSpec(
            scenario_id="C05_clean_dc_unilateral_shadow_bcg",
            group="clean_pulse",
            description="Clean DC lamp + 0.40% unilateral soft-shadow BCG leak on L1 only",
            fps=30.000,
            t_ro_ms=10.0,
            t_exp_ms=8.0,
            harmonics=(),
            dual_illuminant=False,
            beta_ac=0.0,
            has_pulse=True,
            hr_bpm_range=(65.0, 115.0),
            unilateral_shadow_bcg_amp=0.0040,
        ),
    ]


def _luma(r: float, g: float, b: float) -> float:
    return 0.299 * r + 0.587 * g + 0.114 * b


def _generate_timestamps(fps: float, jitter_rel: float, rng: random.Random) -> List[float]:
    """Generate 20.05 s capture timestamps with bounded UVC delivery/clock jitter."""
    dt_nom = 1.0 / fps
    n_est = int(math.ceil(20.05 * fps)) + 1
    if jitter_rel <= 0.0:
        return [i * dt_nom for i in range(n_est)]
    times: List[float] = [0.0]
    jit_std = jitter_rel * dt_nom
    jit_lim = 0.25 * dt_nom
    prev = 0.0
    for i in range(1, n_est):
        jit = max(-jit_lim, min(jit_lim, rng.gauss(0.0, jit_std)))
        t = i * dt_nom + jit
        if t <= prev + 0.2 * dt_nom:
            t = prev + 0.2 * dt_nom
        times.append(t)
        prev = t
    return times


def simulate_window(spec: ScenarioSpec, seed: int) -> SyntheticWindow:
    """Simulate a full 20 s rolling-shutter rPPG window for the given scenario and seed."""
    rng = random.Random(seed)
    gauss = rng.gauss
    times = _generate_timestamps(spec.fps, spec.vfr_jitter_rel, rng)
    n_frames = len(times)
    t_ro = spec.t_ro_ms * 1e-3
    t_exp = spec.t_exp_ms * 1e-3
    lamp_phase0 = rng.uniform(0.0, TWO_PI)

    harm_pre = []
    for h in spec.harmonics:
        h_exp = sinc(h.freq_hz * t_exp)
        base_amp = h.amp * h_exp
        if abs(base_amp) < 1e-7:
            continue
        if spec.ksf_phosphor:
            r_gain, r_lag = ksf_transfer(h.freq_hz, KSF_TAU_S)
        else:
            r_gain, r_lag = 1.0, 0.0
        w = TWO_PI * h.freq_hz
        phi0 = lamp_phase0 + h.phase_rad
        cos_t = [math.cos(w * t + phi0) for t in times]
        sin_t = [math.sin(w * t + phi0) for t in times]
        harm_pre.append((h.freq_hz, base_amp, r_gain, r_lag, cos_t, sin_t))

    true_hr_bpm: Optional[float] = None
    bvp_series = [0.0] * n_frames
    if spec.has_pulse:
        true_hr_bpm = rng.uniform(spec.hr_bpm_range[0], spec.hr_bpm_range[1])
        f_hr = true_hr_bpm / 60.0
        hr_phi0 = rng.uniform(0.0, TWO_PI)
        hr_phi2 = hr_phi0 * 2.0 + 0.4
        rsa_phi = rng.uniform(0.0, TWO_PI)
        scale = spec.bvp_green_ac_dc / U_BVP[1]
        for i, t in enumerate(times):
            phase = TWO_PI * f_hr * t + hr_phi0 + (0.01 / 0.22) * math.sin(TWO_PI * 0.22 * t + rsa_phi)
            bvp_series[i] = scale * (math.sin(phase) + 0.30 * math.sin(2.0 * phase + hr_phi2))

    if spec.dual_illuminant:
        w_dc = tuple((1.0 - spec.beta_ac) * c for c in S_DC_AMBIENT)
        w_ac = tuple(spec.beta_ac * c for c in S_AC_LAMP)
    else:
        w_dc = (1.0 - spec.beta_ac, 1.0 - spec.beta_ac, 1.0 - spec.beta_ac)
        w_ac = (spec.beta_ac, spec.beta_ac, spec.beta_ac)

    mod_cache: Dict[Tuple[float, float], Tuple[List[float], List[float]]] = {}

    def _patch_mod(y_span: Tuple[float, float]) -> Tuple[List[float], List[float]]:
        cached = mod_cache.get(y_span)
        if cached is not None:
            return cached
        y_center = 0.5 * (y_span[0] + y_span[1])
        dy = y_span[1] - y_span[0]
        if not harm_pre:
            res = ([0.0] * n_frames, [0.0] * n_frames)
            mod_cache[y_span] = res
            return res
        mod_r = [0.0] * n_frames
        mod_gb = [0.0] * n_frames
        for freq_hz, base_amp, r_gain, r_lag, cos_t, sin_t in harm_pre:
            h_patch = sinc(freq_hz * t_ro * dy)
            amp_gb = base_amp * h_patch
            amp_r = amp_gb * r_gain
            theta_gb = TWO_PI * freq_hz * y_center * t_ro
            theta_r = theta_gb + r_lag
            c_gb, s_gb = amp_gb * math.cos(theta_gb), -amp_gb * math.sin(theta_gb)
            c_r, s_r = amp_r * math.cos(theta_r), -amp_r * math.sin(theta_r)
            mod_gb = [mg + c_gb * ct + s_gb * st for mg, ct, st in zip(mod_gb, cos_t, sin_t)]
            mod_r = [mr + c_r * ct + s_r * st for mr, ct, st in zip(mod_r, cos_t, sin_t)]
        res = (mod_r, mod_gb)
        mod_cache[y_span] = res
        return res

    def eval_patch_rgb(
        y_span: Tuple[float, float],
        albedo: Tuple[float, float, float],
        apply_bvp: bool,
        bvp_scale_override: float = 0.0,
        noise_std: float = spec.roi_noise_std,
    ) -> List[Tuple[float, float, float]]:
        mod_r, mod_gb = _patch_mod(y_span)
        ar, ag, ab = albedo
        dc_r, dc_g, dc_b = w_dc
        ac_r, ac_g, ac_b = w_ac
        u_r, u_g, u_b = U_BVP
        lut = _SRGB_LUT
        lut_n = _LUT_N
        nr_off = rng.randrange(0, _GAUSS_POOL_N - n_frames)
        ng_off = rng.randrange(0, _GAUSS_POOL_N - n_frames)
        nb_off = rng.randrange(0, _GAUSS_POOL_N - n_frames)
        nr_s = _GAUSS_POOL[nr_off : nr_off + n_frames]
        ng_s = _GAUSS_POOL[ng_off : ng_off + n_frames]
        nb_s = _GAUSS_POOL[nb_off : nb_off + n_frames]

        if not harm_pre and not apply_bvp and bvp_scale_override == 0.0:
            r0 = _srgb8(ar * (dc_r + ac_r))
            g0 = _srgb8(ag * (dc_g + ac_g))
            b0 = _srgb8(ab * (dc_b + ac_b))
            return [
                (r0 + noise_std * nr, g0 + noise_std * ng, b0 + noise_std * nb)
                for nr, ng, nb in zip(nr_s, ng_s, nb_s)
            ]

        out: List[Tuple[float, float, float]] = [None] * n_frames  # type: ignore[list-item]
        for i in range(n_frames):
            mr = 1.0 + mod_r[i]
            mgb = 1.0 + mod_gb[i]
            ir_r = dc_r + ac_r * (mr if mr > 0.02 else 0.02)
            ir_g = dc_g + ac_g * (mgb if mgb > 0.02 else 0.02)
            ir_b = dc_b + ac_b * (mgb if mgb > 0.02 else 0.02)
            if apply_bvp:
                b = bvp_series[i]
                lr = ar * (1.0 + b * u_r) * ir_r
                lg = ag * (1.0 + b * u_g) * ir_g
                lb = ab * (1.0 + b * u_b) * ir_b
            elif bvp_scale_override != 0.0:
                sh = 1.0 + bvp_scale_override * bvp_series[i]
                lr = ar * sh * ir_r
                lg = ag * sh * ir_g
                lb = ab * sh * ir_b
            else:
                lr = ar * ir_r
                lg = ag * ir_g
                lb = ab * ir_b
            r8 = (0.0 if lr <= 0.0 else (255.0 if lr >= 1.0 else lut[int(lr * lut_n)])) + noise_std * nr_s[i]
            g8 = (0.0 if lg <= 0.0 else (255.0 if lg >= 1.0 else lut[int(lg * lut_n)])) + noise_std * ng_s[i]
            b8 = (0.0 if lb <= 0.0 else (255.0 if lb >= 1.0 else lut[int(lb * lut_n)])) + noise_std * nb_s[i]
            out[i] = (
                0.0 if r8 < 0.0 else (255.0 if r8 > 255.0 else r8),
                0.0 if g8 < 0.0 else (255.0 if g8 > 255.0 else g8),
                0.0 if b8 < 0.0 else (255.0 if b8 > 255.0 else b8),
            )
        return out

    fh_rgb = eval_patch_rgb(Y_FOREHEAD, SKIN_ALBEDO, apply_bvp=spec.has_pulse)
    lc_rgb = eval_patch_rgb(Y_CHEEKS, SKIN_ALBEDO, apply_bvp=spec.has_pulse)
    rc_rgb = eval_patch_rgb(Y_CHEEKS, SKIN_ALBEDO, apply_bvp=spec.has_pulse)

    y_bg1 = (Y_FOREHEAD[0] + spec.head_tilt_row_shift, Y_FOREHEAD[1] + spec.head_tilt_row_shift)
    y_bg2 = (Y_CHEEKS[0] + spec.head_tilt_row_shift, Y_CHEEKS[1] + spec.head_tilt_row_shift)

    shadow_scale = 0.0
    if spec.unilateral_shadow_bcg_amp > 0.0 and spec.has_pulse:
        shadow_scale = (spec.unilateral_shadow_bcg_amp / spec.bvp_green_ac_dc) * U_BVP[1]

    bg_aligned = {
        "L1": eval_patch_rgb(y_bg1, WALL_ALBEDO, apply_bvp=False, bvp_scale_override=shadow_scale),
        "R1": eval_patch_rgb(y_bg1, WALL_ALBEDO, apply_bvp=False),
        "L2": eval_patch_rgb(y_bg2, WALL_ALBEDO, apply_bvp=False),
        "R2": eval_patch_rgb(y_bg2, WALL_ALBEDO, apply_bvp=False),
    }

    bg_hygiene: Dict[str, PatchHygieneSample] = {}
    for name, series in bg_aligned.items():
        ys = [_luma(r, g, b) for r, g, b in series]
        med_y = sorted(ys)[len(ys) // 2]
        if spec.bg_unavailable:
            bg_hygiene[name] = PatchHygieneSample(
                median_y=med_y,
                clipped_frac=0.18,
                skin_frac=0.0,
                sobel_max_grad=45.0,
                valid_pixel_count=80,
                valid_frame_frac=0.60,
                temporal_mad=12.0,
            )
        else:
            bg_hygiene[name] = PatchHygieneSample(
                median_y=med_y,
                clipped_frac=0.005,
                skin_frac=0.0,
                sobel_max_grad=spec.sharp_shadow_sobel_grad if name == "L1" else 6.0,
                valid_pixel_count=1024,
                valid_frame_frac=1.0,
                temporal_mad=1.2,
            )

    bg_low_rgb = eval_patch_rgb(Y_BG_LOW, WALL_ALBEDO, apply_bvp=False)

    # Non-face 32-bin vertical rolling-shutter row profile for Rule V3.
    # Uses exact local 2nd-order sRGB luma expansion around DC operating point (error < 0.01/255)
    # and C-level map/add for fast pure-stdlib execution.
    rs_row_luma: List[List[float]] = []
    row_h = 1.0 / N_RS_ROWS
    wall_r, wall_g, wall_b = WALL_ALBEDO
    dc_r, dc_g, dc_b = w_dc
    ac_r, ac_g, ac_b = w_ac
    r_noise = spec.row_noise_std
    has_harm = len(harm_pre) > 0
    inv_g = 1.0 / 2.2

    def _srgb_val_and_slope(lin0: float, dlin: float) -> Tuple[float, float]:
        if lin0 <= 1e-6:
            return 0.0, 0.0
        if lin0 >= 1.0:
            return 255.0, 0.0
        val = 255.0 * (lin0 ** inv_g)
        slope = val * inv_g * (dlin / lin0)
        return val, slope

    for r_idx in range(N_RS_ROWS):
        y_c = (r_idx + 0.5) * row_h
        static_shade = 1.0 + 0.12 * (y_c - 0.5) + 0.06 * math.sin(TWO_PI * 2.5 * y_c)
        ar = wall_r * static_shade
        ag = wall_g * static_shade
        ab = wall_b * static_shade
        vr, sr = _srgb_val_and_slope(ar * (dc_r + ac_r), ar * ac_r)
        vg, sg = _srgb_val_and_slope(ag * (dc_g + ac_g), ag * ac_g)
        vb, sb = _srgb_val_and_slope(ab * (dc_b + ac_b), ab * ac_b)
        y0 = 0.299 * vr + 0.587 * vg + 0.114 * vb
        k_r = 0.299 * sr
        k_gb = 0.587 * sg + 0.114 * sb
        n_off = rng.randrange(0, _GAUSS_POOL_N - n_frames)
        n_slice = _GAUSS_POOL[n_off : n_off + n_frames]

        if not has_harm:
            row_vals = [y0 + r_noise * nv for nv in n_slice]
        elif len(harm_pre) == 1:
            freq_hz, base_amp, r_gain, r_lag, cos_t, sin_t = harm_pre[0]
            h_row = sinc(freq_hz * t_ro * row_h)
            amp_gb = base_amp * h_row
            amp_r = amp_gb * r_gain
            theta_gb = TWO_PI * freq_hz * y_c * t_ro
            theta_r = theta_gb + r_lag
            a_coeff = k_gb * amp_gb * math.cos(theta_gb) + k_r * amp_r * math.cos(theta_r)
            b_coeff = -(k_gb * amp_gb * math.sin(theta_gb) + k_r * amp_r * math.sin(theta_r))
            row_vals = [
                y0 + r_noise * nv + a_coeff * ct + b_coeff * st
                for nv, ct, st in zip(n_slice, cos_t, sin_t)
            ]
        else:
            row_vals = [y0 + r_noise * nv for nv in n_slice]
            for freq_hz, base_amp, r_gain, r_lag, cos_t, sin_t in harm_pre:
                h_row = sinc(freq_hz * t_ro * row_h)
                amp_gb = base_amp * h_row
                amp_r = amp_gb * r_gain
                theta_gb = TWO_PI * freq_hz * y_c * t_ro
                theta_r = theta_gb + r_lag
                a_coeff = k_gb * amp_gb * math.cos(theta_gb) + k_r * amp_r * math.cos(theta_r)
                b_coeff = -(k_gb * amp_gb * math.sin(theta_gb) + k_r * amp_r * math.sin(theta_r))
                row_vals = [
                    rv + a_coeff * ct + b_coeff * st
                    for rv, ct, st in zip(row_vals, cos_t, sin_t)
                ]
        rs_row_luma.append(row_vals)

    return SyntheticWindow(
        scenario_id=spec.scenario_id,
        group=spec.group,
        seed=seed,
        true_hr_bpm=true_hr_bpm,
        times=times,
        face_rgb=[fh_rgb, lc_rgb, rc_rgb],
        bg_aligned_rgb=bg_aligned,
        bg_hygiene=bg_hygiene,
        bg_low_rgb=bg_low_rgb,
        rs_row_luma=rs_row_luma,
    )
