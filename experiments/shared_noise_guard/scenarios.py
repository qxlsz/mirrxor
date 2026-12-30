"""Reproducible, SHA-256-seeded synthetic negative-control and cardiac suites.

Implements all 17 preregistered scenarios in README.md using pure Python stdlib.
Each sample returns a Trial(scenario, seed, has_pulse, true_bpm, rgb) where
`rgb` is organized as [roi][channel][frame] (3 x 3 x 600 floats) for fast
pure-Python channel/ROI processing.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import random
from typing import Callable, Dict, List, Optional, Tuple

from .dsp import FS, N_CHANNELS, N_FRAMES, N_ROIS, boxcar_same, moving_mean_reflect, std_pop

BASE_RGB: Tuple[float, float, float] = (165.0, 122.0, 95.0)
TWO_PI: float = 2.0 * math.pi

# Ordered preregistered scenario list (12 negative + 5 positive = 17 scenarios)
LEGACY_NEGATIVES: Tuple[str, ...] = (
    "neg_flat",
    "neg_white_indep",
    "neg_white_mix50",
)

SMOOTHED_SHARED_NEGATIVES: Tuple[str, ...] = (
    "neg_smix30",
    "neg_smix50",
    "neg_smix60",
    "neg_illum_shared_band",
    "neg_ar2_narrow_noise",
)

SHUFFLED_ADVERSARIAL_NEGATIVES: Tuple[str, ...] = (
    "neg_block_shuffle_pulse",
    "neg_phase_jump_bvp",
    "neg_periodic_illum",
    "neg_roi_phase_scrambled",
)

POSITIVE_SCENARIOS: Tuple[str, ...] = (
    "pos_clean",
    "pos_moderate_snr",
    "pos_low_snr",
    "pos_high_common_starved",
    "pos_low_common_starved",
)

ALL_SCENARIOS: Tuple[str, ...] = (
    LEGACY_NEGATIVES
    + SMOOTHED_SHARED_NEGATIVES
    + SHUFFLED_ADVERSARIAL_NEGATIVES
    + POSITIVE_SCENARIOS
)


@dataclass(frozen=True)
class Trial:
    scenario: str
    seed: int
    has_pulse: bool
    true_bpm: Optional[float]
    # Shape: [roi 0..2][channel R/G/B][frame 0..599]
    rgb: List[List[List[float]]]


def _make_rng(scenario: str, seed: int) -> random.Random:
    digest = hashlib.sha256(f"shared_noise_guard:v1:{scenario}:{seed}".encode("ascii")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _base_cube() -> List[List[List[float]]]:
    return [[[BASE_RGB[c]] * N_FRAMES for c in range(N_CHANNELS)] for _ in range(N_ROIS)]


def _gauss_vec(rng: random.Random, n: int = N_FRAMES, sigma: float = 1.0) -> List[float]:
    g = rng.gauss
    return [g(0.0, sigma) for _ in range(n)]


def _bandlimited_noise(rng: random.Random) -> List[float]:
    """Cardiac-band (~0.65-3.3 Hz) unit-variance Gaussian noise."""
    raw = _gauss_vec(rng)
    lp = boxcar_same(raw, 9, 1.0 / 9.0)
    trend = moving_mean_reflect(lp, 45)
    bp = [lp[i] - trend[i] for i in range(N_FRAMES)]
    s = std_pop(bp)
    inv_s = 1.0 / max(s, 1e-9)
    return [v * inv_s for v in bp]


def _ar2_noise(rng: random.Random, freq_hz: float, radius: float = 0.94) -> List[float]:
    """Unit-variance stochastic AR(2) resonant noise at freq_hz."""
    a1 = 2.0 * radius * math.cos(TWO_PI * freq_hz / FS)
    a2 = -(radius * radius)
    burn = 200
    total = burn + N_FRAMES
    y0 = 0.0
    y1 = 0.0
    out = [0.0] * N_FRAMES
    g = rng.gauss
    for t in range(total):
        y2 = a1 * y1 + a2 * y0 + g(0.0, 1.0)
        y0 = y1
        y1 = y2
        if t >= burn:
            out[t - burn] = y2
    s = std_pop(out)
    inv_s = 1.0 / max(s, 1e-9)
    return [v * inv_s for v in out]


def _slow_drift(rng: random.Random, freq_lo: float = 0.08, freq_hi: float = 0.35) -> List[float]:
    """Smooth low-frequency illumination/posture drift (unit amplitude, recurrence-rotated)."""
    w1 = TWO_PI * rng.uniform(freq_lo, freq_hi) / FS
    w2 = TWO_PI * rng.uniform(freq_lo, freq_hi) / FS
    p1 = rng.uniform(0.0, TWO_PI)
    p2 = rng.uniform(0.0, TWO_PI)
    c1, s1 = math.cos(p1), math.sin(p1)
    c2, s2 = math.cos(p2), math.sin(p2)
    dc1, ds1 = math.cos(w1), math.sin(w1)
    dc2, ds2 = math.cos(w2), math.sin(w2)
    out = [0.0] * N_FRAMES
    for t in range(N_FRAMES):
        out[t] = 0.65 * s1 + 0.35 * s2
        c1, s1 = c1 * dc1 - s1 * ds1, s1 * dc1 + c1 * ds1
        c2, s2 = c2 * dc2 - s2 * ds2, s2 * dc2 + c2 * ds2
    s = std_pop(out)
    inv_s = 1.0 / max(s, 1e-9)
    return [v * inv_s for v in out]


def _cardiac_wave(
    rng: random.Random,
    bpm: float,
    drift_bpm: float,
    h2_ratio: float,
) -> List[float]:
    """Physiological cardiac pulse waveform with linear HRV drift and phase-locked 2nd harmonic."""
    phi0 = rng.uniform(0.0, TWO_PI)
    phi2 = rng.uniform(-0.6, 0.6)
    inv_fs = 1.0 / FS
    out = [0.0] * N_FRAMES
    for i in range(N_FRAMES):
        t = i * inv_fs
        angle = TWO_PI * (bpm * t + drift_bpm * (t * t / 40.0 - t * 0.5)) / 60.0 + phi0
        out[i] = math.sin(angle) + h2_ratio * math.sin(2.0 * angle + phi2)
    return out


def _smix_cube(rng: random.Random, mix: float) -> List[List[List[float]]]:
    """Exact v11 smix: 9-tap boxcar (ones(9)/3) smoothed noise, mix shared ROI0 + (1-mix) indep."""
    cube = _base_cube()
    # Generate smoothed noise for each ROI and channel
    smooth = [
        [boxcar_same(_gauss_vec(rng), 9, 1.0 / 3.0) for _ in range(N_CHANNELS)]
        for _ in range(N_ROIS)
    ]
    for r in range(N_ROIS):
        for c in range(N_CHANNELS):
            dst = cube[r][c]
            s0 = smooth[0][c]
            sr = smooth[r][c]
            for i in range(N_FRAMES):
                dst[i] += 0.25 * (mix * s0[i] + (1.0 - mix) * sr[i])
    return cube


def _build_positive(
    rng: random.Random,
    mod_lo: float,
    mod_hi: float,
    drift_max: float,
    h2_lo: float,
    h2_hi: float,
    illum_lo: float,
    illum_hi: float,
    sensor_sigma: float,
    roi_gain_lo: float,
    roi_gain_hi: float,
    extra_global_drift: float = 0.0,
    extra_local_drift: float = 0.0,
) -> Tuple[float, List[List[List[float]]]]:
    bpm = rng.uniform(58.0, 152.0)
    drift = rng.uniform(-drift_max, drift_max)
    h2 = rng.uniform(h2_lo, h2_hi)
    wave = _cardiac_wave(rng, bpm, drift, h2)
    mod_g = rng.uniform(mod_lo, mod_hi)
    bvp_vec = (rng.uniform(0.28, 0.42), 1.0, rng.uniform(0.16, 0.28))

    cube = _base_cube()

    # Slow ambient drift (gives natural broadband common ~0.60-0.82 in clean/moderate regimes)
    slow_shared = _slow_drift(rng, 0.08, 0.28)
    natural_regime = extra_global_drift == 0.0 and extra_local_drift == 0.0
    slow_amp = rng.uniform(0.0025, 0.0045) if extra_global_drift == 0.0 else extra_global_drift
    natural_local_amp = 0.0022 if natural_regime else extra_local_drift

    # Bandlimited shared illumination clutter along tilted [1, 1, 1]
    illum_shared = _bandlimited_noise(rng)
    illum_amp = rng.uniform(illum_lo, illum_hi)
    illum_tilt = (1.0 + rng.uniform(-0.10, 0.10), 1.0 + rng.uniform(-0.10, 0.10), 1.0 + rng.uniform(-0.10, 0.10))

    g = rng.gauss
    for r in range(N_ROIS):
        roi_pulse_gain = rng.uniform(roi_gain_lo, roi_gain_hi)
        roi_illum_gain = rng.uniform(0.80, 1.20)
        roi_slow_gain = rng.uniform(0.55, 1.45) if natural_regime else 1.0
        if natural_local_amp > 0.0:
            # Distinct non-overlapping low-frequency bands per ROI
            band_lo = 0.08 + 0.13 * r
            local_drift = _slow_drift(rng, band_lo, band_lo + 0.09)
        else:
            local_drift = None
        local_tilt = (
            1.0 + rng.uniform(-0.08, 0.08),
            1.0 + rng.uniform(-0.08, 0.08),
            1.0 + rng.uniform(-0.08, 0.08),
        )
        for c in range(N_CHANNELS):
            dc = BASE_RGB[c]
            p_scale = dc * mod_g * bvp_vec[c] * roi_pulse_gain
            i_scale = dc * illum_amp * illum_tilt[c] * roi_illum_gain
            s_scale = dc * slow_amp * roi_slow_gain
            noise = _gauss_vec(rng, N_FRAMES, sensor_sigma)
            if local_drift is not None:
                l_scale = dc * natural_local_amp * local_tilt[c]
                cube[r][c] = [
                    dc
                    + p_scale * wave[i]
                    + i_scale * illum_shared[i]
                    + s_scale * slow_shared[i]
                    + l_scale * local_drift[i]
                    + noise[i]
                    for i in range(N_FRAMES)
                ]
            else:
                cube[r][c] = [
                    dc
                    + p_scale * wave[i]
                    + i_scale * illum_shared[i]
                    + s_scale * slow_shared[i]
                    + noise[i]
                    for i in range(N_FRAMES)
                ]
    return bpm, cube


def _block_shuffle_cube(cube: List[List[List[float]]], rng: random.Random) -> List[List[List[float]]]:
    """Exact v11/contrast.py:shuffled: permute 8..20-frame blocks of fast residual identically across ROIs/channels."""
    slow = [[moving_mean_reflect(cube[r][c], 45) for c in range(N_CHANNELS)] for r in range(N_ROIS)]
    blocks: List[List[int]] = []
    pos = 0
    while pos < N_FRAMES:
        length = rng.randint(8, 20)
        end = min(pos + length, N_FRAMES)
        blocks.append(list(range(pos, end)))
        pos = end
    rng.shuffle(blocks)
    order = [idx for blk in blocks for idx in blk]

    out = _base_cube()
    for r in range(N_ROIS):
        for c in range(N_CHANNELS):
            src = cube[r][c]
            sl = slow[r][c]
            dst = out[r][c]
            for i in range(N_FRAMES):
                oi = order[i]
                dst[i] = sl[i] + (src[oi] - sl[oi])
    return out


# ---- Individual scenario generators ----

def _gen_neg_flat(seed: int) -> Trial:
    return Trial("neg_flat", seed, False, None, _base_cube())


def _gen_neg_white_indep(seed: int) -> Trial:
    rng = _make_rng("neg_white_indep", seed)
    cube = _base_cube()
    g = rng.gauss
    for r in range(N_ROIS):
        for c in range(N_CHANNELS):
            dst = cube[r][c]
            for i in range(N_FRAMES):
                dst[i] += g(0.0, 0.25)
    return Trial("neg_white_indep", seed, False, None, cube)


def _gen_neg_white_mix50(seed: int) -> Trial:
    rng = _make_rng("neg_white_mix50", seed)
    raw = [[_gauss_vec(rng) for _ in range(N_CHANNELS)] for _ in range(N_ROIS)]
    cube = _base_cube()
    for r in range(N_ROIS):
        for c in range(N_CHANNELS):
            dst = cube[r][c]
            r0 = raw[0][c]
            rr = raw[r][c]
            for i in range(N_FRAMES):
                dst[i] += 0.25 * (0.5 * r0[i] + 0.5 * rr[i])
    return Trial("neg_white_mix50", seed, False, None, cube)


def _gen_neg_smix30(seed: int) -> Trial:
    return Trial("neg_smix30", seed, False, None, _smix_cube(_make_rng("neg_smix30", seed), 0.30))


def _gen_neg_smix50(seed: int) -> Trial:
    return Trial("neg_smix50", seed, False, None, _smix_cube(_make_rng("neg_smix50", seed), 0.50))


def _gen_neg_smix60(seed: int) -> Trial:
    return Trial("neg_smix60", seed, False, None, _smix_cube(_make_rng("neg_smix60", seed), 0.60))


def _gen_neg_illum_shared_band(seed: int) -> Trial:
    rng = _make_rng("neg_illum_shared_band", seed)
    cube = _base_cube()
    shared = _bandlimited_noise(rng)
    amp = rng.uniform(0.004, 0.010)
    tilt = (1.0 + rng.uniform(-0.12, 0.12), 1.0 + rng.uniform(-0.12, 0.12), 1.0 + rng.uniform(-0.12, 0.12))
    g = rng.gauss
    for r in range(N_ROIS):
        roi_gain = rng.uniform(0.75, 1.25)
        indep_illum = _bandlimited_noise(rng)
        indep_amp = amp * rng.uniform(0.35, 0.70)
        for c in range(N_CHANNELS):
            dc = BASE_RGB[c]
            dst = cube[r][c]
            sc_s = dc * amp * tilt[c] * roi_gain
            sc_i = dc * indep_amp * tilt[c]
            for i in range(N_FRAMES):
                dst[i] += sc_s * shared[i] + sc_i * indep_illum[i] + g(0.0, 0.22)
    return Trial("neg_illum_shared_band", seed, False, None, cube)


def _gen_neg_ar2_narrow_noise(seed: int) -> Trial:
    rng = _make_rng("neg_ar2_narrow_noise", seed)
    f0 = rng.uniform(65.0, 145.0) / 60.0
    # Shared and per-ROI AR(2) processes with random non-BVP channel mixing
    shared_ch = [_ar2_noise(rng, f0, 0.94) for _ in range(N_CHANNELS)]
    # Random 3x3 mixing matrix with unit-norm rows
    mix_mat: List[List[float]] = []
    for _ in range(N_CHANNELS):
        row = [rng.gauss(0.0, 1.0) for _ in range(N_CHANNELS)]
        norm = math.sqrt(sum(v * v for v in row)) or 1.0
        mix_mat.append([v / norm for v in row])

    cube = _base_cube()
    amp = rng.uniform(0.0035, 0.0065)
    g = rng.gauss
    for r in range(N_ROIS):
        indep_ch = [_ar2_noise(rng, f0, 0.94) for _ in range(N_CHANNELS)]
        for c in range(N_CHANNELS):
            dc = BASE_RGB[c]
            dst = cube[r][c]
            m0, m1, m2 = mix_mat[c]
            s0, s1, s2 = shared_ch
            n0, n1, n2 = indep_ch
            scale = dc * amp
            for i in range(N_FRAMES):
                sh = m0 * s0[i] + m1 * s1[i] + m2 * s2[i]
                ind = m0 * n0[i] + m1 * n1[i] + m2 * n2[i]
                dst[i] += scale * (0.5 * sh + 0.5 * ind) + g(0.0, 0.20)
    return Trial("neg_ar2_narrow_noise", seed, False, None, cube)


def _gen_neg_block_shuffle_pulse(seed: int) -> Trial:
    rng = _make_rng("neg_block_shuffle_pulse", seed)
    _, clean_like = _build_positive(
        rng,
        mod_lo=0.0035,
        mod_hi=0.0065,
        drift_max=3.5,
        h2_lo=0.18,
        h2_hi=0.32,
        illum_lo=0.0020,
        illum_hi=0.0045,
        sensor_sigma=0.24,
        roi_gain_lo=0.70,
        roi_gain_hi=1.30,
    )
    shuffled = _block_shuffle_cube(clean_like, rng)
    return Trial("neg_block_shuffle_pulse", seed, False, None, shuffled)


def _gen_neg_phase_jump_bvp(seed: int) -> Trial:
    rng = _make_rng("neg_phase_jump_bvp", seed)
    bpm = rng.uniform(65.0, 145.0)
    omega = TWO_PI * (bpm / 60.0) / FS
    wave = [0.0] * N_FRAMES
    pos = 0
    while pos < N_FRAMES:
        seg_len = rng.randint(12, 24)  # 0.40 - 0.80 s
        phi = rng.uniform(0.0, TWO_PI)
        end = min(pos + seg_len, N_FRAMES)
        for i in range(pos, end):
            wave[i] = math.sin(omega * (i - pos) + phi)
        pos = end

    cube = _base_cube()
    mod_g = rng.uniform(0.0040, 0.0065)
    bvp = (0.35, 1.0, 0.22)
    slow = _slow_drift(rng, 0.08, 0.25)
    slow_amp = rng.uniform(0.0025, 0.0045)
    g = rng.gauss
    for r in range(N_ROIS):
        roi_gain = rng.uniform(0.75, 1.25)
        for c in range(N_CHANNELS):
            dc = BASE_RGB[c]
            dst = cube[r][c]
            p_sc = dc * mod_g * bvp[c] * roi_gain
            s_sc = dc * slow_amp
            for i in range(N_FRAMES):
                dst[i] += p_sc * wave[i] + s_sc * slow[i] + g(0.0, 0.22)
    return Trial("neg_phase_jump_bvp", seed, False, None, cube)


def _gen_neg_periodic_illum(seed: int) -> Trial:
    rng = _make_rng("neg_periodic_illum", seed)
    bpm = rng.uniform(70.0, 140.0)
    wave = _cardiac_wave(rng, bpm, rng.uniform(-1.5, 1.5), rng.uniform(0.10, 0.25))
    amp = rng.uniform(0.008, 0.016)
    tilt = (1.0 + rng.uniform(-0.12, 0.12), 1.0 + rng.uniform(-0.12, 0.12), 1.0 + rng.uniform(-0.12, 0.12))
    cube = _base_cube()
    g = rng.gauss
    for r in range(N_ROIS):
        roi_gain = rng.uniform(0.85, 1.15)
        for c in range(N_CHANNELS):
            dc = BASE_RGB[c]
            dst = cube[r][c]
            sc = dc * amp * tilt[c] * roi_gain
            for i in range(N_FRAMES):
                dst[i] += sc * wave[i] + g(0.0, 0.22)
    return Trial("neg_periodic_illum", seed, False, None, cube)


def _gen_neg_roi_phase_scrambled(seed: int) -> Trial:
    rng = _make_rng("neg_roi_phase_scrambled", seed)
    bpm = rng.uniform(65.0, 145.0)
    phi0 = rng.uniform(0.0, TWO_PI)
    mod_g = rng.uniform(0.0045, 0.0070)
    bvp = (0.35, 1.0, 0.22)
    omega = TWO_PI * (bpm / 60.0) / FS
    slow = _slow_drift(rng, 0.08, 0.25)
    slow_amp = rng.uniform(0.003, 0.005)
    cube = _base_cube()
    g = rng.gauss
    # Realistic non-uniform ROI weights so spatial mean retains residual periodic BVP
    # while true 120-deg cross-ROI phase coherence stays near zero (adversarial for D1-D4).
    dom_roi = rng.randrange(N_ROIS)
    for r in range(N_ROIS):
        roi_phi = phi0 + r * (TWO_PI / 3.0)
        roi_gain = rng.uniform(1.35, 1.60) if r == dom_roi else rng.uniform(0.70, 0.90)
        for c in range(N_CHANNELS):
            dc = BASE_RGB[c]
            dst = cube[r][c]
            p_sc = dc * mod_g * bvp[c] * roi_gain
            s_sc = dc * slow_amp
            for i in range(N_FRAMES):
                w = math.sin(omega * i + roi_phi) + 0.20 * math.sin(2.0 * (omega * i + roi_phi))
                dst[i] += p_sc * w + s_sc * slow[i] + g(0.0, 0.22)
    return Trial("neg_roi_phase_scrambled", seed, False, None, cube)


def _gen_pos_clean(seed: int) -> Trial:
    rng = _make_rng("pos_clean", seed)
    bpm, cube = _build_positive(
        rng,
        mod_lo=0.0045,
        mod_hi=0.0075,
        drift_max=3.0,
        h2_lo=0.20,
        h2_hi=0.35,
        illum_lo=0.0008,
        illum_hi=0.0018,
        sensor_sigma=0.22,
        roi_gain_lo=0.75,
        roi_gain_hi=1.25,
    )
    return Trial("pos_clean", seed, True, bpm, cube)


def _gen_pos_moderate_snr(seed: int) -> Trial:
    rng = _make_rng("pos_moderate_snr", seed)
    bpm, cube = _build_positive(
        rng,
        mod_lo=0.0030,
        mod_hi=0.0050,
        drift_max=4.0,
        h2_lo=0.15,
        h2_hi=0.30,
        illum_lo=0.0025,
        illum_hi=0.0050,
        sensor_sigma=0.28,
        roi_gain_lo=0.65,
        roi_gain_hi=1.35,
    )
    return Trial("pos_moderate_snr", seed, True, bpm, cube)


def _gen_pos_low_snr(seed: int) -> Trial:
    rng = _make_rng("pos_low_snr", seed)
    bpm, cube = _build_positive(
        rng,
        mod_lo=0.0016,
        mod_hi=0.0028,
        drift_max=3.0,
        h2_lo=0.15,
        h2_hi=0.30,
        illum_lo=0.0040,
        illum_hi=0.0075,
        sensor_sigma=0.32,
        roi_gain_lo=0.70,
        roi_gain_hi=1.30,
    )
    return Trial("pos_low_snr", seed, True, bpm, cube)


def _gen_pos_high_common_starved(seed: int) -> Trial:
    rng = _make_rng("pos_high_common_starved", seed)
    bpm, cube = _build_positive(
        rng,
        mod_lo=0.0030,
        mod_hi=0.0050,
        drift_max=4.0,
        h2_lo=0.15,
        h2_hi=0.30,
        illum_lo=0.0025,
        illum_hi=0.0050,
        sensor_sigma=0.28,
        roi_gain_lo=0.65,
        roi_gain_hi=1.35,
        extra_global_drift=rng.uniform(0.020, 0.035),
    )
    return Trial("pos_high_common_starved", seed, True, bpm, cube)


def _gen_pos_low_common_starved(seed: int) -> Trial:
    rng = _make_rng("pos_low_common_starved", seed)
    bpm, cube = _build_positive(
        rng,
        mod_lo=0.0030,
        mod_hi=0.0050,
        drift_max=4.0,
        h2_lo=0.15,
        h2_hi=0.30,
        illum_lo=0.0025,
        illum_hi=0.0050,
        sensor_sigma=0.28,
        roi_gain_lo=0.65,
        roi_gain_hi=1.35,
        extra_local_drift=rng.uniform(0.024, 0.036),
    )
    return Trial("pos_low_common_starved", seed, True, bpm, cube)


GENERATORS: Dict[str, Callable[[int], Trial]] = {
    "neg_flat": _gen_neg_flat,
    "neg_white_indep": _gen_neg_white_indep,
    "neg_white_mix50": _gen_neg_white_mix50,
    "neg_smix30": _gen_neg_smix30,
    "neg_smix50": _gen_neg_smix50,
    "neg_smix60": _gen_neg_smix60,
    "neg_illum_shared_band": _gen_neg_illum_shared_band,
    "neg_ar2_narrow_noise": _gen_neg_ar2_narrow_noise,
    "neg_block_shuffle_pulse": _gen_neg_block_shuffle_pulse,
    "neg_phase_jump_bvp": _gen_neg_phase_jump_bvp,
    "neg_periodic_illum": _gen_neg_periodic_illum,
    "neg_roi_phase_scrambled": _gen_neg_roi_phase_scrambled,
    "pos_clean": _gen_pos_clean,
    "pos_moderate_snr": _gen_pos_moderate_snr,
    "pos_low_snr": _gen_pos_low_snr,
    "pos_high_common_starved": _gen_pos_high_common_starved,
    "pos_low_common_starved": _gen_pos_low_common_starved,
}


def generate_trial(scenario: str, seed: int) -> Trial:
    if scenario not in GENERATORS:
        raise KeyError(f"Unknown scenario: {scenario}")
    return GENERATORS[scenario](seed)
