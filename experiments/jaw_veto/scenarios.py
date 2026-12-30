"""Deterministic pure-stdlib synthetic desk-activity scenarios for jaw_veto benchmark.

Strictly microphone-free: generates ONLY 30 fps 4-ROI facial RGB traces and
30 fps landmark-derived kinematic time series (no audio streams).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import List, Optional, Tuple

from .veto import FPS, WINDOW_FRAMES, KinematicsWindow, ROIWindow

# Wang et al. (2017) pulsatile skin absorption direction (green-dominant)
_U_BVP = (0.33, 0.77, 0.54)
# Non-rigid skin-folding / capillary-compression + warm-shadow distortion vector
# Has same-sign (g-b > 0, g+b-2r > 0) projection matching Kaur et al. (2026)
# 10.1364/BOE.599752 (cardiac/speech angle ~110 deg), so POS cannot cancel it
# (unlike pure specular scaling along S0, which POS still cancels completely).
_U_SHADOW = (-0.38, 0.72, 0.20)


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    group: str  # "A_recoverable", "B_aliasing_decoy", "C_guardrail_violation"
    description: str
    expected_accept: bool


SCENARIOS: Tuple[ScenarioSpec, ...] = (
    # Group A — Recoverable Desk Scenarios (n = 100 across 25 seeds)
    ScenarioSpec("S01_silent_rest", "A_recoverable", "Quiet seated desk work across varied lighting SNR", True),
    ScenarioSpec("S02_mild_smile", "A_recoverable", "Gentle sustained/intermittent desk smile, rigid brow", True),
    ScenarioSpec("S03_casual_nonrhythmic_speech", "A_recoverable", "Irregular conversational speech; cheeks deform, forehead rigid", True),
    ScenarioSpec("S04_zoom_nodding", "A_recoverable", "Intermittent sub-cardiac Zoom agreement nodding (0.28-0.50 Hz)", True),
    # Group B — Adversarial In-Band Mechanical Aliasing Decoys (n = 100 across 25 seeds)
    ScenarioSpec("A01_rhythmic_chewing_decoy", "B_aliasing_decoy", "Rhythmic 1.2-2.0 Hz bilateral chewing fooling cheek coherence", False),
    ScenarioSpec("A02_rhythmic_headbob_15hz_decoy", "B_aliasing_decoy", "Rhythmic 1.5 Hz head-bobbing modulating all ROIs in phase", False),
    ScenarioSpec("A03_speech_harmonic_collision", "B_aliasing_decoy", "Emphatic rhythmic speech colliding at fundamental or 2x harmonic", False),
    ScenarioSpec("A04_chewing_no_pulse_decoy", "B_aliasing_decoy", "Rhythmic 1.2-2.0 Hz chewing on zero-pulse shadowed face", False),
    # Group C — Upper-Forehead Fallback Guardrail Violations (n = 75 across 25 seeds)
    ScenarioSpec("G01_brow_furrow_frown", "C_guardrail_violation", "Active brow-furrow frown (AU4/AU1/AU2) corrupting upper face", False),
    ScenarioSpec("G02_large_head_turn_yaw", "C_guardrail_violation", "Large multi-monitor head turn (yaw > 30 deg / rapid sweeps)", False),
    ScenarioSpec("G03_forehead_occlusion_bangs", "C_guardrail_violation", "Conversational speech with heavy bangs/hand forehead occlusion", False),
)


@dataclass(frozen=True)
class Trial:
    scenario_id: str
    group: str
    seed: int
    hr_true_bpm: Optional[float]
    decoy_bpm: Optional[float]
    expected_accept: bool
    rois: ROIWindow
    kin: KinematicsWindow


def _pick_separated_freq(rng: random.Random, lo_hz: float, hi_hz: float, hr_bpm: Optional[float], min_sep_bpm: float = 20.0) -> float:
    for _ in range(100):
        f = rng.uniform(lo_hz, hi_hz)
        if hr_bpm is None or abs(60.0 * f - hr_bpm) >= min_sep_bpm:
            return f
    # Deterministic fallback far from hr_bpm
    mid = 0.5 * (lo_hz + hi_hz)
    if hr_bpm is not None and abs(60.0 * mid - hr_bpm) < min_sep_bpm:
        return hi_hz if hr_bpm < 60.0 * mid else lo_hz
    return mid


def _generate_irregular_speech_envelope(rng: random.Random) -> Tuple[List[float], List[float], List[float]]:
    """Generate realistic non-rhythmic conversational speech jaw/MAR/lip kinematics.

    Produces 3-5 variable-duration phrase bursts separated by irregular pauses,
    modulated by broadband 2.6-5.8 Hz syllabic articulation and slow 0.25-0.60 Hz
    prosodic opening, avoiding sustained narrowband cardiac-band periodicity.
    """
    n = WINDOW_FRAMES
    env = [0.0] * n
    # Place 3 to 5 irregular utterances across 20 s
    t_cur = rng.uniform(0.4, 1.8)
    while t_cur < 18.2:
        dur = rng.uniform(1.6, 3.6)
        amp = rng.uniform(0.75, 1.15)
        t_end = min(19.6, t_cur + dur)
        for i in range(n):
            t = i / FPS
            if t_cur <= t <= t_end:
                u = (t - t_cur) / max(0.2, t_end - t_cur)
                # Smooth raised-cosine phrase envelope
                w = math.sin(math.pi * u) ** 0.75
                env[i] = max(env[i], amp * w)
        t_cur = t_end + rng.uniform(0.9, 2.6)

    # Broadband syllabic components (strictly above 2.6 Hz plus slow < 0.6 Hz prosody)
    syll_freqs = [rng.uniform(2.6, 3.3), rng.uniform(3.4, 4.3), rng.uniform(4.5, 5.6)]
    syll_phases = [rng.uniform(0.0, 2.0 * math.pi) for _ in syll_freqs]
    pros_f1 = rng.uniform(0.24, 0.44)
    pros_f2 = rng.uniform(0.45, 0.64)
    pros_p1 = rng.uniform(0.0, 2.0 * math.pi)
    pros_p2 = rng.uniform(0.0, 2.0 * math.pi)

    jaw_ac = [0.0] * n
    mar_ac = [0.0] * n
    lip_ac = [0.0] * n
    # Slight AR(1) broadband conversational flutter (non-periodic)
    ar = 0.0
    for i in range(n):
        t = i / FPS
        e = env[i]
        syll = (
            0.42 * math.sin(2.0 * math.pi * syll_freqs[0] * t + syll_phases[0])
            + 0.35 * math.sin(2.0 * math.pi * syll_freqs[1] * t + syll_phases[1])
            + 0.28 * math.sin(2.0 * math.pi * syll_freqs[2] * t + syll_phases[2])
        )
        pros = (
            0.55 * (0.5 + 0.5 * math.sin(2.0 * math.pi * pros_f1 * t + pros_p1))
            + 0.45 * (0.5 + 0.5 * math.sin(2.0 * math.pi * pros_f2 * t + pros_p2))
        )
        ar = 0.78 * ar + rng.gauss(0.0, 0.22)
        jaw_ac[i] = e * (0.085 * pros + 0.055 * max(-0.6, syll) + 0.022 * ar)
        mar_ac[i] = e * (0.140 * pros + 0.085 * max(-0.5, syll) + 0.032 * ar)
        lip_ac[i] = e * (0.060 * pros + 0.028 * syll + 0.014 * ar)
    return jaw_ac, mar_ac, lip_ac


def generate_trial(scenario_id: str, seed: int) -> Trial:
    """Deterministically synthesize one 20.0 s (600-frame) desk-activity trial."""
    spec_map = {s.scenario_id: s for s in SCENARIOS}
    if scenario_id not in spec_map:
        raise ValueError(f"Unknown scenario_id: {scenario_id!r}")
    spec = spec_map[scenario_id]

    # Deterministic per-(scenario, seed) RNG
    seed_hash = sum((idx + 1) * ord(ch) for idx, ch in enumerate(scenario_id))
    rng = random.Random(100003 * seed + 97 * seed_hash + 17)

    n = WINDOW_FRAMES
    two_pi = 2.0 * math.pi

    # Mean skin albedo with mild subject/lighting diversity
    s0 = (
        165.0 + rng.uniform(-14.0, 14.0),
        128.0 + rng.uniform(-12.0, 12.0),
        102.0 + rng.uniform(-10.0, 10.0),
    )

    # Illumination SNR factor (higher = dimmer/noisier webcam)
    if scenario_id == "S01_silent_rest":
        # Mix bright, moderate, and dimmer seated lighting to test H2c resting SNR penalty
        bucket = seed % 5
        noise_scale = (1.0, 1.3, 1.7, 2.3, 2.9)[bucket]
    else:
        noise_scale = rng.uniform(0.95, 1.35)

    # Ground-truth physiological pulse (absent only on A04_chewing_no_pulse_decoy)
    has_pulse = scenario_id != "A04_chewing_no_pulse_decoy"
    if has_pulse:
        if scenario_id == "A02_rhythmic_headbob_15hz_decoy":
            # Keep true HR clearly separated from ~90 BPM (1.5 Hz) head-bob decoy
            hr_true = rng.uniform(62.0, 69.0) if (seed % 2 == 0) else rng.uniform(111.0, 118.0)
        else:
            hr_true = rng.uniform(63.0, 115.0)
        f_hr = hr_true / 60.0
        hr_phase = rng.uniform(0.0, two_pi)
        hrv_amp = rng.uniform(0.30, 0.55) / 60.0
        hrv_f = rng.uniform(0.16, 0.25)
        hrv_p = rng.uniform(0.0, two_pi)
    else:
        hr_true = None
        f_hr = 0.0
        hr_phase = 0.0
        hrv_amp = 0.0
        hrv_f = 0.20
        hrv_p = 0.0

    # Baseline physiological BVP wave
    bvp = [0.0] * n
    if has_pulse:
        phi = hr_phase
        for i in range(n):
            t = i / FPS
            f_inst = f_hr + hrv_amp * math.sin(two_pi * hrv_f * t + hrv_p)
            phi += two_pi * f_inst / FPS
            bvp[i] = math.sin(phi) + 0.28 * math.sin(2.0 * phi + 0.35)

    # Gentle shared ambient/respiratory light drift (keeps realistic common-mode ratio ~0.55-0.85)
    amb_f = rng.uniform(0.18, 0.28)
    amb_p = rng.uniform(0.0, two_pi)
    amb_amp = rng.uniform(0.0022, 0.0038)
    amb_drift = [amb_amp * math.sin(two_pi * amb_f * (i / FPS) + amb_p) for i in range(n)]

    # Base resting landmark kinematics with realistic 30 fps tracker micro-jitter
    base_yaw = rng.uniform(-3.0, 3.0)
    base_pitch = rng.uniform(-2.0, 2.0)
    d_jaw = [1.85 + rng.gauss(0.0, 0.0028) for _ in range(n)]
    mar = [0.04 + rng.gauss(0.0, 0.0028) for _ in range(n)]
    lip_strain = [rng.gauss(0.0, 0.0028) for _ in range(n)]
    brow_height = [0.32 + rng.gauss(0.0, 0.0024) for _ in range(n)]
    yaw_deg = [base_yaw + rng.gauss(0.0, 0.25) for _ in range(n)]
    pitch_deg = [base_pitch + rng.gauss(0.0, 0.25) for _ in range(n)]
    fh_skin = [min(1.0, max(0.88, 0.95 + rng.gauss(0.0, 0.01))) for _ in range(n)]
    ch_skin = [min(1.0, max(0.88, 0.95 + rng.gauss(0.0, 0.01))) for _ in range(n)]

    # Per-ROI optical artifact channels: (specular_scalar, shadow_chromatic_scalar)
    spec_art = {r: [0.0] * n for r in ("glabella", "medial_forehead", "left_malar", "right_malar")}
    shad_art = {r: [0.0] * n for r in ("glabella", "medial_forehead", "left_malar", "right_malar")}

    decoy_bpm: Optional[float] = None

    # -----------------------------------------------------------------------
    # Scenario-specific biomechanics and optical artifact injection
    # -----------------------------------------------------------------------

    if scenario_id == "S01_silent_rest":
        # Tiny natural posture drift only
        drift_f = rng.uniform(0.08, 0.16)
        drift_p = rng.uniform(0.0, two_pi)
        for i in range(n):
            t = i / FPS
            yaw_deg[i] += 1.2 * math.sin(two_pi * drift_f * t + drift_p)
            pitch_deg[i] += 0.9 * math.cos(two_pi * drift_f * t + drift_p)

    elif scenario_id == "S02_mild_smile":
        # Sustained gentle smile: elevated AU12 lip strain, calm jaw, rigid brow
        smile_level = rng.uniform(0.055, 0.085)
        sf = rng.uniform(0.14, 0.30)
        sp = rng.uniform(0.0, two_pi)
        for i in range(n):
            t = i / FPS
            s_val = smile_level * (0.75 + 0.25 * math.sin(two_pi * sf * t + sp))
            lip_strain[i] += s_val
            # Mild non-rigid cheek lift artifact (low-freq + modest broadband noise)
            ch_shad = 0.005 * s_val / 0.07 + rng.gauss(0.0, 0.0020)
            shad_art["left_malar"][i] += ch_shad
            shad_art["right_malar"][i] += ch_shad
            spec_art["left_malar"][i] += 0.010 * s_val / 0.07
            spec_art["right_malar"][i] += 0.010 * s_val / 0.07

    elif scenario_id == "S03_casual_nonrhythmic_speech":
        jaw_ac, mar_ac, lip_ac = _generate_irregular_speech_envelope(rng)
        # Irregular in-band cheek-fold optical corruption (uncorrelated across halves)
        f_ch1 = _pick_separated_freq(rng, 0.85, 2.35, hr_true, 18.0)
        f_ch2 = _pick_separated_freq(rng, 0.85, 2.35, hr_true, 18.0)
        p_ch1, p_ch2 = rng.uniform(0.0, two_pi), rng.uniform(0.0, two_pi)
        for i in range(n):
            t = i / FPS
            d_jaw[i] += jaw_ac[i]
            mar[i] += mar_ac[i]
            lip_strain[i] += lip_ac[i]
            # Heavy non-rigid deformation on cheeks during speech bursts
            burst = min(1.0, abs(jaw_ac[i]) / 0.055)
            cheek_mod = (0.35 + 0.65 * burst) * (
                0.014 * math.sin(two_pi * f_ch1 * t + p_ch1)
                + 0.010 * math.sin(two_pi * f_ch2 * t + p_ch2)
                + rng.gauss(0.0, 0.0045)
            )
            shad_art["left_malar"][i] += cheek_mod
            shad_art["right_malar"][i] += 0.90 * cheek_mod + rng.gauss(0.0, 0.003)
            spec_art["left_malar"][i] += 0.015 * jaw_ac[i] / 0.08
            spec_art["right_malar"][i] += 0.015 * jaw_ac[i] / 0.08
            # Negligible (< 0.02x) leakage to landmark-anchored upper forehead/glabella
            shad_art["glabella"][i] += 0.015 * cheek_mod
            shad_art["medial_forehead"][i] += 0.015 * cheek_mod

    elif scenario_id == "S04_zoom_nodding":
        # 2 to 4 intermittent slow Zoom agreement nods (0.28-0.50 Hz, ±5-8 deg)
        n_bouts = rng.randint(2, 4)
        centers = sorted(rng.uniform(2.0 + k * (16.0 / n_bouts), 2.0 + (k + 0.7) * (16.0 / n_bouts)) for k in range(n_bouts))
        nod_trace = [0.0] * n
        for c_t in centers:
            width = rng.uniform(1.1, 1.8)
            amp_deg = rng.uniform(4.8, 7.8)
            f_nod = rng.uniform(0.28, 0.48)
            ph = rng.uniform(0.0, two_pi)
            for i in range(n):
                t = i / FPS
                dt = (t - c_t) / width
                if abs(dt) < 3.0:
                    w = math.exp(-0.5 * dt * dt)
                    nod_trace[i] += amp_deg * w * math.sin(two_pi * f_nod * (t - c_t) + ph)
        # Half of Zoom-nodding seeds also include mild casual speaking
        with_speech = (seed % 2 == 1)
        if with_speech:
            jaw_ac, mar_ac, lip_ac = _generate_irregular_speech_envelope(rng)
        else:
            jaw_ac = mar_ac = lip_ac = [0.0] * n

        # 3D facial curvature gives distinct overhead-light pitch gains per ROI
        nod_spec_gain = {
            "glabella": 0.0045,
            "medial_forehead": 0.0065,
            "left_malar": -0.0025,
            "right_malar": -0.0020,
        }
        for i in range(n):
            pitch_deg[i] += nod_trace[i]
            # Sub-cardiac specular & mild shading from slow nod (stays < 0.65 Hz)
            nod_norm = nod_trace[i] / 7.0
            for r in ("glabella", "medial_forehead", "left_malar", "right_malar"):
                spec_art[r][i] += nod_spec_gain[r] * nod_norm
                shad_art[r][i] += 0.0018 * nod_norm
            if with_speech:
                d_jaw[i] += 0.65 * jaw_ac[i]
                mar[i] += 0.65 * mar_ac[i]
                lip_strain[i] += 0.65 * lip_ac[i]
                burst = min(1.0, abs(jaw_ac[i]) / 0.065)
                shad_art["left_malar"][i] += burst * rng.gauss(0.0, 0.007)
                shad_art["right_malar"][i] += burst * rng.gauss(0.0, 0.007)

    elif scenario_id in ("A01_rhythmic_chewing_decoy", "A04_chewing_no_pulse_decoy"):
        # Rhythmic chewing inside 1.20-2.00 Hz (72-120 BPM)
        f_chew = _pick_separated_freq(rng, 1.20, 2.00, hr_true, 20.0)
        decoy_bpm = 60.0 * f_chew
        amp_jaw = rng.uniform(0.055, 0.095)
        amp_mar = rng.uniform(0.045, 0.085)
        ph = rng.uniform(0.0, two_pi)
        wander_f = rng.uniform(0.10, 0.22)
        wander_p = rng.uniform(0.0, two_pi)
        phi_c = ph
        for i in range(n):
            t = i / FPS
            f_inst = f_chew * (1.0 + 0.018 * math.sin(two_pi * wander_f * t + wander_p))
            phi_c += two_pi * f_inst / FPS
            wave = math.sin(phi_c) + 0.30 * math.sin(2.0 * phi_c + 0.25)
            d_jaw[i] += amp_jaw * (0.5 + 0.5 * wave)
            mar[i] += amp_mar * (0.5 + 0.5 * wave)
            lip_strain[i] += 0.025 * wave
            # Bilaterally symmetric, IN-PHASE masseter + temporalis-recoil optical coupling
            # Realistic 3D cheek-vs-forehead amplitude asymmetry keeps raw common-mode in [0.55, 0.88]
            ch_shad = 0.016 * wave
            fh_shad = 0.0085 * wave  # Skull recoil + temporalis contraction in phase!
            shad_art["left_malar"][i] += ch_shad
            shad_art["right_malar"][i] += 0.94 * ch_shad
            shad_art["glabella"][i] += fh_shad
            shad_art["medial_forehead"][i] += 0.92 * fh_shad
            spec_art["left_malar"][i] += 0.008 * wave
            spec_art["right_malar"][i] += 0.005 * wave
            spec_art["glabella"][i] += -0.002 * wave
            spec_art["medial_forehead"][i] += 0.002 * wave

    elif scenario_id == "A02_rhythmic_headbob_15hz_decoy":
        # Rhythmic ~1.5 Hz (1.38-1.62 Hz = 83-97 BPM) head-bobbing
        f_bob = _pick_separated_freq(rng, 1.38, 1.62, hr_true, 18.0)
        decoy_bpm = 60.0 * f_bob
        amp_deg = rng.uniform(4.5, 7.0)
        ph = rng.uniform(0.0, two_pi)
        phi_b = ph
        for i in range(n):
            t = i / FPS
            f_inst = f_bob * (1.0 + 0.015 * math.sin(two_pi * 0.15 * t))
            phi_b += two_pi * f_inst / FPS
            wave = math.sin(phi_b) + 0.22 * math.sin(2.0 * phi_b + 0.2)
            pitch_deg[i] += amp_deg * wave
            # All 4 ROIs modulated in phase by overhead-vs-ambient lighting normal shift
            # Realistic 3D face curvature keeps raw common-mode inside [0.55, 0.88]
            shad_art["glabella"][i] += 0.013 * wave
            shad_art["medial_forehead"][i] += 0.015 * wave
            shad_art["left_malar"][i] += 0.011 * wave
            shad_art["right_malar"][i] += 0.010 * wave
            spec_art["glabella"][i] += 0.007 * wave
            spec_art["medial_forehead"][i] += 0.009 * wave
            spec_art["left_malar"][i] += -0.003 * wave
            spec_art["right_malar"][i] += 0.002 * wave

    elif scenario_id == "A03_speech_harmonic_collision":
        # Emphatic rhythmic speech whose fundamental OR 2x harmonic aliases into cardiac band
        use_harmonic_2x = (seed % 2 == 0)
        if use_harmonic_2x:
            # Slow emphatic jaw cadence at 0.72-0.84 Hz (43-50 BPM, below active_chewing band)
            # whose 2x optical harmonic lands at 1.44-1.68 Hz (86-101 BPM) -> exercises P0b 2x collision!
            f_jaw_fund = _pick_separated_freq(rng, 0.72, 0.84, None if hr_true is None else 0.5 * hr_true, 10.0)
            f_opt_alias = 2.0 * f_jaw_fund
        else:
            f_jaw_fund = _pick_separated_freq(rng, 1.25, 1.90, hr_true, 20.0)
            f_opt_alias = f_jaw_fund
        decoy_bpm = 60.0 * f_opt_alias
        ph = rng.uniform(0.0, two_pi)
        # Add mild broadband syllables so speech looks speech-like while keeping rhythmic cadence
        sf1, sf2 = rng.uniform(3.2, 4.2), rng.uniform(4.4, 5.5)
        sp1, sp2 = rng.uniform(0.0, two_pi), rng.uniform(0.0, two_pi)
        for i in range(n):
            t = i / FPS
            cad = math.sin(two_pi * f_jaw_fund * t + ph)
            cad_2x = math.sin(two_pi * (2.0 * f_jaw_fund) * t + 2.0 * ph + 0.3)
            syll = 0.018 * math.sin(two_pi * sf1 * t + sp1) + 0.014 * math.sin(two_pi * sf2 * t + sp2)
            d_jaw[i] += 0.055 * (0.5 + 0.5 * cad) + syll
            mar[i] += 0.075 * (0.5 + 0.5 * cad) + 1.4 * syll
            lip_strain[i] += 0.032 * cad
            opt_wave = cad_2x if use_harmonic_2x else cad
            # Coupled lighting/recoil across cheeks & forehead at f_opt_alias
            shad_art["left_malar"][i] += 0.016 * opt_wave
            shad_art["right_malar"][i] += 0.016 * opt_wave
            shad_art["glabella"][i] += 0.011 * opt_wave
            shad_art["medial_forehead"][i] += 0.011 * opt_wave

    elif scenario_id == "G01_brow_furrow_frown":
        # Active AU4/AU1/AU2 brow-furrow frown + lower-face speech/grimace
        jaw_ac, mar_ac, lip_ac = _generate_irregular_speech_envelope(rng)
        f_brow = _pick_separated_freq(rng, 1.05, 2.05, hr_true, 20.0)
        decoy_bpm = 60.0 * f_brow
        ph = rng.uniform(0.0, two_pi)
        brow_amp = rng.uniform(0.032, 0.050)
        for i in range(n):
            t = i / FPS
            d_jaw[i] += 0.85 * jaw_ac[i]
            mar[i] += 0.85 * mar_ac[i]
            lip_strain[i] += 0.045 + 0.85 * lip_ac[i]
            # Strong frontalis/corrugator brow furrowing
            brow_wave = math.sin(two_pi * f_brow * t + ph) + 0.25 * math.sin(two_pi * 0.35 * t + 0.4)
            brow_height[i] += -0.025 + brow_amp * brow_wave
            # Cheeks deformed by grimace/speech
            shad_art["left_malar"][i] += 0.014 * math.sin(two_pi * f_brow * t + ph + 1.1) + rng.gauss(0.0, 0.005)
            shad_art["right_malar"][i] += 0.014 * math.sin(two_pi * f_brow * t + ph + 1.1) + rng.gauss(0.0, 0.005)
            # Glabella & medial forehead corrupted IN PHASE by brow-wrinkle shadow at f_brow!
            shad_art["glabella"][i] += 0.016 * brow_wave
            shad_art["medial_forehead"][i] += 0.015 * brow_wave
            spec_art["glabella"][i] += 0.020 * brow_wave
            spec_art["medial_forehead"][i] += 0.020 * brow_wave

    elif scenario_id == "G02_large_head_turn_yaw":
        # Multi-monitor desk head turn (yaw > 32 deg or rapid sweeps > 25 deg/s) during speech
        jaw_ac, mar_ac, lip_ac = _generate_irregular_speech_envelope(rng)
        f_dist = _pick_separated_freq(rng, 1.05, 1.95, hr_true, 20.0)
        decoy_bpm = 60.0 * f_dist
        ph = rng.uniform(0.0, two_pi)
        sign = 1.0 if (seed % 2 == 0) else -1.0
        static_turn = (seed % 3 != 2)
        target_yaw = sign * rng.uniform(33.0, 44.0)
        for i in range(n):
            t = i / FPS
            d_jaw[i] += 0.85 * jaw_ac[i]
            mar[i] += 0.85 * mar_ac[i]
            lip_strain[i] += 0.85 * lip_ac[i]
            if static_turn:
                # Smooth ramp into sustained large multi-monitor yaw
                ramp = min(1.0, t / 1.8)
                yaw_deg[i] = target_yaw * ramp + rng.gauss(0.0, 0.4)
            else:
                # Repeated rapid desk glances (> 28 deg/s)
                yaw_deg[i] = 24.0 * math.sin(two_pi * 0.35 * t + ph) + rng.gauss(0.0, 0.4)
            # Foreshortening + curved-forehead specular shift corrupts upper & cheek ROIs
            dist_wave = math.sin(two_pi * f_dist * t + ph)
            shad_art["glabella"][i] += 0.015 * dist_wave
            shad_art["medial_forehead"][i] += 0.014 * dist_wave
            shad_art["left_malar"][i] += 0.016 * dist_wave
            shad_art["right_malar"][i] += 0.016 * dist_wave

    elif scenario_id == "G03_forehead_occlusion_bangs":
        # Conversational speech while heavy hair bangs or hand occludes forehead (< 0.72 skin frac)
        jaw_ac, mar_ac, lip_ac = _generate_irregular_speech_envelope(rng)
        f_occ = _pick_separated_freq(rng, 1.05, 2.00, hr_true, 20.0)
        decoy_bpm = 60.0 * f_occ
        ph = rng.uniform(0.0, two_pi)
        base_skin = rng.uniform(0.48, 0.70)
        for i in range(n):
            t = i / FPS
            d_jaw[i] += jaw_ac[i]
            mar[i] += mar_ac[i]
            lip_strain[i] += lip_ac[i]
            fh_skin[i] = max(0.35, min(0.76, base_skin + 0.04 * math.sin(two_pi * 0.4 * t) + rng.gauss(0.0, 0.015)))
            # Cheek speech corruption
            shad_art["left_malar"][i] += 0.014 * math.sin(two_pi * (f_occ * 0.9) * t) + rng.gauss(0.0, 0.005)
            shad_art["right_malar"][i] += 0.014 * math.sin(two_pi * (f_occ * 0.9) * t) + rng.gauss(0.0, 0.005)
            # Hair-bangs / hand-shadow sway corrupts glabella & medial forehead IN PHASE
            occ_wave = math.sin(two_pi * f_occ * t + ph)
            shad_art["glabella"][i] += 0.016 * occ_wave
            shad_art["medial_forehead"][i] += 0.016 * occ_wave
            spec_art["glabella"][i] += 0.020 * occ_wave
            spec_art["medial_forehead"][i] += 0.020 * occ_wave

    # -----------------------------------------------------------------------
    # Synthesize 4 landmark-anchored ROI RGB traces
    # -----------------------------------------------------------------------
    # Anatomical BVP amplitude & pixel-area sensor noise honoring H2c (Kim et al. 2021)
    roi_params = {
        "glabella": (0.0033, 0.22 * noise_scale),
        "medial_forehead": (0.0032, 0.22 * noise_scale),
        "left_malar": (0.0044, 0.14 * noise_scale),
        "right_malar": (0.0044, 0.14 * noise_scale),
    }

    roi_traces = {}
    for name, (a_bvp, sigma_rgb) in roi_params.items():
        sp_seq = spec_art[name]
        sh_seq = shad_art[name]
        seq: List[Tuple[float, float, float]] = []
        for i in range(n):
            b_val = a_bvp * bvp[i]
            # Specular/ambient intensity modulation scales along S0
            gain = 1.0 + amb_drift[i] + sp_seq[i]
            sh = sh_seq[i]
            r_val = s0[0] * (gain + b_val * _U_BVP[0] + sh * _U_SHADOW[0]) + rng.gauss(0.0, sigma_rgb)
            g_val = s0[1] * (gain + b_val * _U_BVP[1] + sh * _U_SHADOW[1]) + rng.gauss(0.0, sigma_rgb)
            b_val_c = s0[2] * (gain + b_val * _U_BVP[2] + sh * _U_SHADOW[2]) + rng.gauss(0.0, sigma_rgb)
            seq.append((
                max(1.0, min(255.0, r_val)),
                max(1.0, min(255.0, g_val)),
                max(1.0, min(255.0, b_val_c)),
            ))
        roi_traces[name] = tuple(seq)

    rois = ROIWindow(
        glabella=roi_traces["glabella"],
        medial_forehead=roi_traces["medial_forehead"],
        left_malar=roi_traces["left_malar"],
        right_malar=roi_traces["right_malar"],
    )
    kin = KinematicsWindow(
        d_jaw=tuple(d_jaw),
        mar=tuple(mar),
        lip_strain=tuple(lip_strain),
        brow_height=tuple(brow_height),
        yaw_deg=tuple(yaw_deg),
        pitch_deg=tuple(pitch_deg),
        forehead_skin_frac=tuple(fh_skin),
        cheek_skin_frac=tuple(ch_skin),
    )

    return Trial(
        scenario_id=scenario_id,
        group=spec.group,
        seed=seed,
        hr_true_bpm=round(hr_true, 3) if hr_true is not None else None,
        decoy_bpm=round(decoy_bpm, 3) if decoy_bpm is not None else None,
        expected_accept=spec.expected_accept,
        rois=rois,
        kin=kin,
    )


def generate_all_trials(seeds_per_scenario: int = 25) -> List[Trial]:
    trials: List[Trial] = []
    for spec in SCENARIOS:
        for seed in range(seeds_per_scenario):
            trials.append(generate_trial(spec.scenario_id, seed))
    return trials
