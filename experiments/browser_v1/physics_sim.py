"""Clean-room synthetic optical physics & hard negative-control generator.

Generates deterministic, SHA-256-seeded (600, 3, 3) float64 RGB windows at 30 Hz
(20.0 s, 3 facial ROIs x 3 channels R/G/B) covering:
  - 6 positive cardiac regimes (clean, moderate SNR, Fitzpatrick V-VI melanin
    attenuation, VFR jitter + H.264-like blocking noise, high-common starved,
    low-common starved)
  - 13 negative-control families (flat, white, white_mix50, out-of-band 36/39/186,
    smix30/50/60, illum_shared_band, ar2_narrow_noise, block_shuffle_pulse,
    phase_jump_bvp, periodic_illum, roi_phase_scrambled)
  - Fail-closed safety suites (AWB step transients, NaN/Inf corruptions)
  - Randomized domain-augmented training generator
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Optional, Tuple

import numpy as np

FS = 30.0
N_FRAMES = 600
N_ROIS = 3
N_CHANNELS = 3
TWO_PI = 2.0 * np.pi
GRID_T = np.arange(N_FRAMES, dtype=np.float64) / FS

# Canonical relative Beer-Lambert hemoglobin BVP modulation direction (dR/R, dG/G, dB/B)
# Hemoglobin absorbs most strongly in green, moderately in blue, weakest in red.
U_BVP_CANON = np.array([-0.28, -0.84, -0.46], dtype=np.float64)
U_BVP_CANON /= np.linalg.norm(U_BVP_CANON)

POSITIVE_SCENARIOS: Tuple[str, ...] = (
    "pos_clean",
    "pos_moderate_snr",
    "pos_dark_skin_melanin",
    "pos_vfr_h264_stressed",
    "pos_high_common_starved",
    "pos_low_common_starved",
)

LEGACY_NEGATIVES: Tuple[str, ...] = (
    "neg_flat",
    "neg_white_indep",
    "neg_white_mix50",
    "neg_oob_36_39_186",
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

ALL_NEGATIVES: Tuple[str, ...] = (
    LEGACY_NEGATIVES + SMOOTHED_SHARED_NEGATIVES + SHUFFLED_ADVERSARIAL_NEGATIVES
)

ALL_SCENARIOS: Tuple[str, ...] = POSITIVE_SCENARIOS + ALL_NEGATIVES


@dataclass(frozen=True)
class Trial:
    scenario: str
    seed: int
    has_pulse: bool
    true_bpm: Optional[float]
    rgb: np.ndarray  # (600, 3, 3) float64
    clean_wave: Optional[np.ndarray]  # (600,) float64 zero-mean unit-std


def make_rng(tag: str, seed: int) -> np.random.Generator:
    digest = hashlib.sha256(f"mirrxor_browser_v1:{tag}:{seed}".encode("ascii")).digest()
    seed_int = int.from_bytes(digest[:8], "little")
    return np.random.default_rng(seed_int)


def _boxcar_same(x: np.ndarray, width: int, scale: float) -> np.ndarray:
    """Zero-padded 'same' boxcar convolution matching numpy.convolve(..., mode='same')."""
    kernel = np.full(width, scale, dtype=np.float64)
    if x.ndim == 1:
        return np.convolve(x, kernel, mode="same")
    out = np.empty_like(x)
    flat_in = x.reshape(x.shape[0], -1)
    flat_out = out.reshape(x.shape[0], -1)
    for j in range(flat_in.shape[1]):
        flat_out[:, j] = np.convolve(flat_in[:, j], kernel, mode="same")
    return out


def _moving_mean_reflect(x: np.ndarray, width: int) -> np.ndarray:
    half = width // 2
    padded = np.pad(x, ((half, width - 1 - half),) + ((0, 0),) * (x.ndim - 1), mode="reflect")
    cs = np.concatenate([np.zeros((1,) + x.shape[1:], dtype=np.float64), np.cumsum(padded, axis=0)], axis=0)
    return (cs[width:] - cs[:-width]) / float(width)


def _slow_drift(rng: np.random.Generator, t: np.ndarray = GRID_T, f_lo: float = 0.06, f_hi: float = 0.30) -> np.ndarray:
    f1 = rng.uniform(f_lo, f_hi)
    f2 = rng.uniform(f_lo, f_hi)
    p1 = rng.uniform(0.0, TWO_PI)
    p2 = rng.uniform(0.0, TWO_PI)
    w = 0.65 * np.sin(TWO_PI * f1 * t + p1) + 0.35 * np.sin(TWO_PI * f2 * t + p2)
    s = float(np.std(w))
    return w / max(s, 1e-9)


def _ar2_noise(rng: np.random.Generator, freq_hz: float, radius: float = 0.94, n: int = N_FRAMES) -> np.ndarray:
    a1 = 2.0 * radius * np.cos(TWO_PI * freq_hz / FS)
    a2 = -(radius * radius)
    burn = 200
    eps = rng.standard_normal(burn + n)
    out = np.empty(burn + n, dtype=np.float64)
    y0 = 0.0
    y1 = 0.0
    for i in range(burn + n):
        y2 = a1 * y1 + a2 * y0 + eps[i]
        y0 = y1
        y1 = y2
        out[i] = y2
    seg = out[burn:]
    seg -= seg.mean()
    return seg / max(float(np.std(seg)), 1e-9)


def _bandlimited_noise(rng: np.random.Generator, n: int = N_FRAMES) -> np.ndarray:
    raw = rng.standard_normal(n)
    lp = _boxcar_same(raw, 9, 1.0 / 9.0)
    trend = _moving_mean_reflect(lp, 45)
    bp = lp - trend
    return bp / max(float(np.std(bp)), 1e-9)


def _bvp_vector(rng: np.random.Generator) -> np.ndarray:
    """Physiological BVP relative absorption vector with realistic camera/subject scatter."""
    jitter = rng.uniform(0.85, 1.15, size=3)
    v = U_BVP_CANON * jitter
    return v / np.linalg.norm(v)


def _skin_base_rgb(rng: np.random.Generator, dark: bool = False) -> np.ndarray:
    """Base skin RGB across 3 ROIs (shape 3x3) with realistic per-ROI shading."""
    if dark:
        # Fitzpatrick V-VI reflectance
        r = rng.uniform(58.0, 96.0)
        g = r * rng.uniform(0.66, 0.78)
        b = g * rng.uniform(0.70, 0.85)
    else:
        # Fitzpatrick I-IV reflectance
        r = rng.uniform(130.0, 205.0)
        g = r * rng.uniform(0.68, 0.80)
        b = g * rng.uniform(0.72, 0.86)
    base = np.array([r, g, b], dtype=np.float64)
    # Slight shading differences between forehead and left/right cheeks
    roi_scales = rng.uniform(0.92, 1.08, size=(3, 1))
    return np.clip(base[None, :] * roi_scales, 20.0, 235.0)


def _cardiac_wave(
    rng: np.random.Generator,
    bpm: float,
    t: np.ndarray = GRID_T,
    drift_bpm: float = 0.0,
    h2_ratio: float = 0.25,
    h3_ratio: float = 0.05,
) -> np.ndarray:
    phi0 = rng.uniform(0.0, TWO_PI)
    phi2 = rng.uniform(-0.6, 0.6)
    phi3 = rng.uniform(-0.8, 0.8)
    angle = TWO_PI * (bpm * t + drift_bpm * (t * t / 40.0 - 0.5 * t)) / 60.0 + phi0
    w = np.sin(angle) + h2_ratio * np.sin(2.0 * angle + phi2) + h3_ratio * np.sin(3.0 * angle + phi3)
    w -= w.mean()
    return w / max(float(np.std(w)), 1e-9)


def _synthesize_pulse_cube(
    rng: np.random.Generator,
    *,
    bpm: Optional[float] = None,
    dark_skin: bool = False,
    bvp_amp_range: Tuple[float, float] = (0.0045, 0.0085),
    noise_sigma_range: Tuple[float, float] = (0.12, 0.28),
    global_drift_range: Tuple[float, float] = (0.004, 0.015),
    roi_drift_range: Tuple[float, float] = (0.001, 0.004),
    vfr_h264: bool = False,
) -> Tuple[np.ndarray, float, np.ndarray]:
    if bpm is None:
        bpm = float(rng.uniform(58.0, 155.0))
    drift_bpm = float(rng.uniform(-1.8, 1.8))
    h2_ratio = float(rng.uniform(0.15, 0.38))
    h3_ratio = float(rng.uniform(0.0, 0.08))

    base = _skin_base_rgb(rng, dark=dark_skin)  # (3, 3)
    u_bvp = _bvp_vector(rng)
    rel_amp = float(rng.uniform(*bvp_amp_range))
    # Slight per-ROI pulse gain and tiny physiological micro-lag (< 25 ms)
    roi_gains = rng.uniform(0.80, 1.20, size=3)
    roi_lags_s = rng.uniform(-0.020, 0.020, size=3)

    if vfr_h264:
        # Simulate variable-frame-rate capture timestamps (23-31 Hz + occasional micro-drops)
        t_list = [0.0]
        while t_list[-1] < 20.05:
            dt = float(rng.uniform(1.0 / 32.0, 1.0 / 23.0))
            if rng.random() < 0.04:
                dt += float(rng.uniform(0.03, 0.11))
            t_list.append(t_list[-1] + dt)
        t_cap = np.asarray(t_list, dtype=np.float64)
    else:
        t_cap = GRID_T

    n_cap = len(t_cap)
    # Build cardiac reference on the 30 Hz grid
    clean_wave_grid = _cardiac_wave(rng, bpm, GRID_T, drift_bpm=drift_bpm, h2_ratio=h2_ratio, h3_ratio=h3_ratio)

    # Re-create consistent phase for t_cap using identical phase parameters
    phi0 = rng.uniform(0.0, TWO_PI)
    phi2 = rng.uniform(-0.6, 0.6)
    phi3 = rng.uniform(-0.8, 0.8)

    def eval_wave(t_arr: np.ndarray) -> np.ndarray:
        ang = TWO_PI * (bpm * t_arr + drift_bpm * (t_arr * t_arr / 40.0 - 0.5 * t_arr)) / 60.0 + phi0
        return np.sin(ang) + h2_ratio * np.sin(2.0 * ang + phi2) + h3_ratio * np.sin(3.0 * ang + phi3)

    clean_wave = eval_wave(GRID_T)
    clean_wave -= clean_wave.mean()
    clean_wave /= max(float(np.std(clean_wave)), 1e-9)

    # Global slow illumination drift (shared across ROIs along ~[1, 1, 1])
    g_amp = float(rng.uniform(*global_drift_range))
    g_drift = _slow_drift(rng, t_cap) * g_amp
    g_tint = rng.uniform(0.92, 1.08, size=3)

    rgb_cap = np.empty((n_cap, 3, 3), dtype=np.float64)
    noise_sigma = float(rng.uniform(*noise_sigma_range))

    for r in range(3):
        w_r = eval_wave(t_cap + roi_lags_s[r])
        w_r /= max(float(np.std(w_r)), 1e-9)
        r_amp = float(rng.uniform(*roi_drift_range))
        r_drift = _slow_drift(rng, t_cap, 0.05, 0.28) * r_amp
        r_tint = rng.uniform(0.85, 1.15, size=3)
        for c in range(3):
            rel = 1.0 + rel_amp * roi_gains[r] * u_bvp[c] * w_r + g_drift * g_tint[c] + r_drift * r_tint[c]
            rgb_cap[:, r, c] = base[r, c] * rel + rng.normal(0.0, noise_sigma, size=n_cap)

    if vfr_h264:
        # Simulate H.264 chroma subsampling / temporal block quantization / sticky micro-holds
        q_step = float(rng.uniform(0.15, 0.45))
        rgb_cap = np.round(rgb_cap / q_step) * q_step
        # Occasional P-frame macroblock hold (skip small updates on 10-20% of frames)
        hold_prob = float(rng.uniform(0.05, 0.16))
        for i in range(1, n_cap):
            if rng.random() < hold_prob:
                rgb_cap[i] = 0.7 * rgb_cap[i - 1] + 0.3 * rgb_cap[i]
        # Linearly resample to uniform 30 Hz 600-sample grid (exact macpulse/webapp contract)
        rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            for c in range(3):
                rgb[:, r, c] = np.interp(GRID_T, t_cap, rgb_cap[:, r, c])
    else:
        rgb = rgb_cap

    rgb = np.clip(rgb, 5.0, 250.0)
    return rgb, bpm, clean_wave


def block_shuffle_rgb(rgb: np.ndarray, rng: np.random.Generator, min_block: int = 8, max_block: int = 20) -> np.ndarray:
    """Exact v0.11 block-shuffle negative control applied identically across all ROIs/channels.

    Preserves slow 1.5 s trend, instantaneous RGB color ratios, and broadband spatial
    correlation (`common`), while destroying sustained cardiac temporal coherence.
    """
    trend = _moving_mean_reflect(rgb, 45)
    resid = rgb - trend
    blocks = []
    idx = 0
    n = rgb.shape[0]
    while idx < n:
        blen = int(rng.integers(min_block, max_block + 1))
        end = min(n, idx + blen)
        blocks.append(resid[idx:end].copy())
        idx = end
    order = rng.permutation(len(blocks))
    shuffled_resid = np.concatenate([blocks[k] for k in order], axis=0)
    return np.clip(trend + shuffled_resid, 5.0, 250.0)


def _smix_cube(rng: np.random.Generator, mix: float) -> np.ndarray:
    """Exact v0.11 smix: 9-tap boxcar (ones(9)/3) smoothed Gaussian noise, mix shared + (1-mix) indep."""
    base = _skin_base_rgb(rng, dark=(rng.random() < 0.25))
    raw = rng.standard_normal((N_FRAMES, 3, 3))
    smooth = _boxcar_same(raw, 9, 1.0 / 3.0)
    out = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
    for r in range(3):
        out[:, r, :] = base[r][None, :] + mix * smooth[:, 0, :] + (1.0 - mix) * smooth[:, r, :]
    return np.clip(out, 5.0, 250.0)


def generate_scenario(scenario: str, seed: int) -> Trial:
    """Generate one deterministic locked benchmark Trial for (scenario, seed)."""
    rng = make_rng(scenario, seed)

    if scenario == "pos_clean":
        rgb, bpm, w = _synthesize_pulse_cube(
            rng,
            bvp_amp_range=(0.0055, 0.0095),
            noise_sigma_range=(0.05, 0.14),
            global_drift_range=(0.002, 0.008),
            roi_drift_range=(0.0005, 0.002),
        )
        return Trial(scenario, seed, True, bpm, rgb, w)

    if scenario == "pos_moderate_snr":
        rgb, bpm, w = _synthesize_pulse_cube(
            rng,
            bvp_amp_range=(0.0038, 0.0070),
            noise_sigma_range=(0.18, 0.40),
            global_drift_range=(0.006, 0.018),
            roi_drift_range=(0.002, 0.006),
        )
        return Trial(scenario, seed, True, bpm, rgb, w)

    if scenario == "pos_dark_skin_melanin":
        rgb, bpm, w = _synthesize_pulse_cube(
            rng,
            dark_skin=True,
            bvp_amp_range=(0.0024, 0.0050),
            noise_sigma_range=(0.08, 0.22),
            global_drift_range=(0.004, 0.014),
            roi_drift_range=(0.001, 0.004),
        )
        return Trial(scenario, seed, True, bpm, rgb, w)

    if scenario == "pos_vfr_h264_stressed":
        rgb, bpm, w = _synthesize_pulse_cube(
            rng,
            dark_skin=(rng.random() < 0.3),
            bvp_amp_range=(0.0040, 0.0080),
            noise_sigma_range=(0.12, 0.32),
            global_drift_range=(0.005, 0.016),
            roi_drift_range=(0.0015, 0.005),
            vfr_h264=True,
        )
        return Trial(scenario, seed, True, bpm, rgb, w)

    if scenario == "pos_high_common_starved":
        rgb, bpm, w = _synthesize_pulse_cube(
            rng,
            bvp_amp_range=(0.0045, 0.0075),
            noise_sigma_range=(0.10, 0.24),
            global_drift_range=(0.045, 0.085),
            roi_drift_range=(0.0005, 0.0015),
        )
        return Trial(scenario, seed, True, bpm, rgb, w)

    if scenario == "pos_low_common_starved":
        rgb, bpm, w = _synthesize_pulse_cube(
            rng,
            bvp_amp_range=(0.0045, 0.0075),
            noise_sigma_range=(0.12, 0.26),
            global_drift_range=(0.001, 0.003),
            roi_drift_range=(0.025, 0.055),
        )
        return Trial(scenario, seed, True, bpm, rgb, w)

    # --- Legacy Negative Controls ---
    if scenario == "neg_flat":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.3))
        rgb = np.broadcast_to(base[None, :, :], (N_FRAMES, 3, 3)).copy()
        return Trial(scenario, seed, False, None, rgb, None)

    if scenario == "neg_white_indep":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.3))
        sigma = float(rng.uniform(0.15, 0.60))
        rgb = np.clip(base[None, :, :] + rng.normal(0.0, sigma, size=(N_FRAMES, 3, 3)), 5.0, 250.0)
        return Trial(scenario, seed, False, None, rgb, None)

    if scenario == "neg_white_mix50":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.3))
        sigma = float(rng.uniform(0.15, 0.60))
        raw = rng.normal(0.0, sigma, size=(N_FRAMES, 3, 3))
        rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            rgb[:, r, :] = base[r][None, :] + 0.5 * raw[:, 0, :] + 0.5 * raw[:, r, :]
        return Trial(scenario, seed, False, None, np.clip(rgb, 5.0, 250.0), None)

    if scenario == "neg_oob_36_39_186":
        oob_bpm = float(rng.choice([36.0, 39.0, 186.0]))
        rgb, _, _ = _synthesize_pulse_cube(
            rng,
            bpm=oob_bpm,
            bvp_amp_range=(0.005, 0.009),
            noise_sigma_range=(0.08, 0.20),
            global_drift_range=(0.003, 0.010),
            roi_drift_range=(0.001, 0.003),
        )
        return Trial(scenario, seed, False, None, rgb, None)

    # --- Partly-Shared Smoothed / Bandlimited Noise (v0.11 blind spot) ---
    if scenario == "neg_smix30":
        return Trial(scenario, seed, False, None, _smix_cube(rng, 0.30), None)
    if scenario == "neg_smix50":
        return Trial(scenario, seed, False, None, _smix_cube(rng, 0.50), None)
    if scenario == "neg_smix60":
        return Trial(scenario, seed, False, None, _smix_cube(rng, 0.60), None)

    if scenario == "neg_illum_shared_band":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.25))
        shared_band = _bandlimited_noise(rng)
        rel_amp = float(rng.uniform(0.008, 0.025))
        tint = rng.uniform(0.88, 1.12, size=3)
        rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            r_share = float(rng.uniform(0.65, 1.0))
            for c in range(3):
                rgb[:, r, c] = (
                    base[r, c] * (1.0 + rel_amp * r_share * tint[c] * shared_band)
                    + rng.normal(0.0, 0.25, size=N_FRAMES)
                )
        return Trial(scenario, seed, False, None, np.clip(rgb, 5.0, 250.0), None)

    if scenario == "neg_ar2_narrow_noise":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.25))
        freq_hz = float(rng.uniform(65.0, 145.0)) / 60.0
        radius = float(rng.uniform(0.92, 0.96))
        # Random non-BVP channel vector (orthogonalized away from U_BVP or random 3-channel independent)
        shared_ar = np.stack([_ar2_noise(rng, freq_hz, radius) for _ in range(3)], axis=1)  # (600, 3)
        indep_ar = np.stack(
            [np.stack([_ar2_noise(rng, freq_hz, radius) for _ in range(3)], axis=1) for _ in range(3)],
            axis=1,
        )  # (600, 3, 3)
        rel_amp = float(rng.uniform(0.005, 0.015))
        rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            mix_sig = 0.50 * shared_ar + 0.50 * indep_ar[:, r, :]
            rgb[:, r, :] = base[r][None, :] * (1.0 + rel_amp * mix_sig) + rng.normal(0.0, 0.15, size=(N_FRAMES, 3))
        return Trial(scenario, seed, False, None, np.clip(rgb, 5.0, 250.0), None)

    # --- Temporally Shuffled & Adversarial Multi-ROI Decoys ---
    if scenario == "neg_block_shuffle_pulse":
        rgb, _, _ = _synthesize_pulse_cube(
            rng,
            bvp_amp_range=(0.0045, 0.0080),
            noise_sigma_range=(0.12, 0.30),
            global_drift_range=(0.005, 0.015),
            roi_drift_range=(0.001, 0.004),
        )
        return Trial(scenario, seed, False, None, block_shuffle_rgb(rgb, rng, 8, 20), None)

    if scenario == "neg_phase_jump_bvp":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.25))
        u_bvp = _bvp_vector(rng)
        bpm = float(rng.uniform(62.0, 145.0))
        rel_amp = float(rng.uniform(0.005, 0.009))
        # Random phase jumps every 1.0 - 2.0 s (every 30 - 60 frames)
        wave = np.empty(N_FRAMES, dtype=np.float64)
        idx = 0
        while idx < N_FRAMES:
            seg_len = int(rng.integers(25, 55))
            end = min(N_FRAMES, idx + seg_len)
            phi = rng.uniform(0.0, TWO_PI)
            t_seg = GRID_T[idx:end]
            wave[idx:end] = np.sin(TWO_PI * bpm * t_seg / 60.0 + phi)
            idx = end
        g_drift = _slow_drift(rng) * float(rng.uniform(0.004, 0.014))
        rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            for c in range(3):
                rgb[:, r, c] = (
                    base[r, c] * (1.0 + rel_amp * u_bvp[c] * wave + g_drift)
                    + rng.normal(0.0, 0.18, size=N_FRAMES)
                )
        return Trial(scenario, seed, False, None, np.clip(rgb, 5.0, 250.0), None)

    if scenario == "neg_periodic_illum":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.25))
        bpm = float(rng.uniform(60.0, 150.0))
        wave = _cardiac_wave(rng, bpm, drift_bpm=0.0, h2_ratio=float(rng.uniform(0.0, 0.2)))
        rel_amp = float(rng.uniform(0.008, 0.030))
        # Pure illumination modulation along [1, 1, 1] with +/- 8% tint variation
        tint = rng.uniform(0.92, 1.08, size=3)
        rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            r_scale = float(rng.uniform(0.90, 1.10))
            for c in range(3):
                rgb[:, r, c] = (
                    base[r, c] * (1.0 + rel_amp * r_scale * tint[c] * wave)
                    + rng.normal(0.0, 0.15, size=N_FRAMES)
                )
        return Trial(scenario, seed, False, None, np.clip(rgb, 5.0, 250.0), None)

    if scenario == "neg_roi_phase_scrambled":
        base = _skin_base_rgb(rng, dark=(rng.random() < 0.25))
        u_bvp = _bvp_vector(rng)
        bpm = float(rng.uniform(60.0, 150.0))
        rel_amp = float(rng.uniform(0.005, 0.009))
        # 3 ROIs at the exact same frequency with mutually separated ~120 deg phases
        phi0 = rng.uniform(0.0, TWO_PI)
        phases = [phi0, phi0 + TWO_PI / 3.0 + rng.uniform(-0.25, 0.25), phi0 + 2.0 * TWO_PI / 3.0 + rng.uniform(-0.25, 0.25)]
        g_drift = _slow_drift(rng) * float(rng.uniform(0.005, 0.015))
        rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            w_r = np.sin(TWO_PI * bpm * GRID_T / 60.0 + phases[r])
            for c in range(3):
                rgb[:, r, c] = (
                    base[r, c] * (1.0 + rel_amp * u_bvp[c] * w_r + g_drift)
                    + rng.normal(0.0, 0.15, size=N_FRAMES)
                )
        return Trial(scenario, seed, False, None, np.clip(rgb, 5.0, 250.0), None)

    raise ValueError(f"Unknown scenario: {scenario!r}")


def generate_awb_step_trial(seed: int) -> np.ndarray:
    """Valid pulse corrupted by an AWB color-temperature step transient (3-15%)."""
    rng = make_rng("safety_awb", seed)
    rgb, _, _ = _synthesize_pulse_cube(rng)
    step_t = int(rng.integers(60, N_FRAMES - 60))
    # Multiply R and B in opposite directions to simulate camera AWB jump
    gain_r = float(rng.uniform(1.06, 1.15)) if rng.random() < 0.5 else float(rng.uniform(0.86, 0.94))
    gain_b = 1.0 / gain_r
    rgb[step_t:, :, 0] *= gain_r
    rgb[step_t:, :, 2] *= gain_b
    return np.clip(rgb, 5.0, 250.0)


def generate_nan_inf_trial(seed: int) -> np.ndarray:
    """Valid pulse corrupted with a NaN or +/-Inf scalar."""
    rng = make_rng("safety_nan", seed)
    rgb, _, _ = _synthesize_pulse_cube(rng)
    t = int(rng.integers(0, N_FRAMES))
    r = int(rng.integers(0, 3))
    c = int(rng.integers(0, 3))
    val = [np.nan, np.inf, -np.inf][seed % 3]
    rgb[t, r, c] = val
    return rgb


def sample_training_trial(rng: np.random.Generator, positive: bool) -> Trial:
    """Sample a richly randomized clean-room training window."""
    seed = int(rng.integers(1_000_000, 999_999_999))
    if positive:
        sc = str(rng.choice(POSITIVE_SCENARIOS, p=[0.20, 0.22, 0.18, 0.18, 0.11, 0.11]))
        return generate_scenario(sc, seed)
    # Weight the hardest v0.11 blind spots heavily during negative training
    weights = np.array([
        0.04,  # neg_flat
        0.05,  # neg_white_indep
        0.05,  # neg_white_mix50
        0.07,  # neg_oob_36_39_186
        0.09,  # neg_smix30
        0.10,  # neg_smix50
        0.09,  # neg_smix60
        0.08,  # neg_illum_shared_band
        0.12,  # neg_ar2_narrow_noise
        0.12,  # neg_block_shuffle_pulse
        0.08,  # neg_phase_jump_bvp
        0.06,  # neg_periodic_illum
        0.05,  # neg_roi_phase_scrambled
    ], dtype=np.float64)
    weights /= weights.sum()
    sc = str(rng.choice(ALL_NEGATIVES, p=weights))
    return generate_scenario(sc, seed)
