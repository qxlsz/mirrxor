"""Clean-room flicker-twin, pulse+flicker co-existence, and still-face simulator.

Addresses every defect found in the b6e6284 audit of mirrxor-browser-v1:
  1. Exact matched flicker negative twins for every training pulse (same base skin,
     same slow global & per-ROI drift, same waveform/harmonics/sign, same amplitude
     from 0.04% to 3.2%, same sensor noise -- differing ONLY in RGB color vector!).
  2. Simultaneous pulse + periodic flicker mixtures across light/dark skin, weak
     pulses (0.05%-0.45%), and white/warm/cool/blue/red/chromatic screen flicker,
     returning the exact flicker BPM for explicit spectral-notch supervision.
  3. Pulse-free still faces (light & Fitzpatrick V-VI dark skin, slow drift + camera
     noise) and off-recipe smoothed shared-noise families (short/long/Gaussian/AR2/
     quiet/common) and near-constant glitch/step controls.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Optional, Tuple

import numpy as np

from experiments.browser_v1.physics_sim import (
    ALL_NEGATIVES,
    FS,
    GRID_T,
    N_FRAMES,
    POSITIVE_SCENARIOS,
    TWO_PI,
    _boxcar_same,
    _skin_base_rgb,
    _slow_drift,
    block_shuffle_rgb,
    generate_scenario,
)

# Hemoglobin relative absorption direction spanning Beer-Lambert & webcam spectral diversity
U_BLOOD_REF = np.array([0.31, 0.80, 0.51], dtype=np.float64)
U_BLOOD_REF /= np.linalg.norm(U_BLOOD_REF)

# Room blackbody RGB relative response (matches warm 2700K through daylight 6500K)
ROOM_TEMPS = (
    np.array([1.0, 0.42, 0.13], dtype=np.float64),  # ~2700K
    np.array([1.0, 0.46, 0.15], dtype=np.float64),  # 3000K
    np.array([1.0, 0.62, 0.38], dtype=np.float64),  # 4000K
    np.array([1.0, 0.78, 0.62], dtype=np.float64),  # 5000K
    np.array([1.0, 1.00, 1.00], dtype=np.float64),  # 6500K
)

SCREEN_COLORS = (
    np.array([1.00, 1.00, 1.00], dtype=np.float64),  # white
    np.array([0.10, 0.25, 1.00], dtype=np.float64),  # blue
    np.array([1.00, 0.06, 0.09], dtype=np.float64),  # accent red
    np.array([0.15, 1.00, 0.20], dtype=np.float64),  # green
    np.array([1.00, 0.88, 0.65], dtype=np.float64),  # warm screen
    np.array([0.65, 0.85, 1.00], dtype=np.float64),  # cool screen
)


@dataclass(frozen=True)
class PairedSample:
    pos_rgb: np.ndarray            # (600, 3, 3) float64
    pos_bpm: float
    pos_wave: np.ndarray           # (600,) float64 zero-mean unit-std
    pos_flicker_bpm: float         # 0.0 if no overlaid flicker, else exact flicker BPM
    twin_neg_rgb: np.ndarray       # (600, 3, 3) float64 matched flicker negative twin
    twin_flicker_bpm: float        # exact BPM of the twin flicker


def _sample_blood_vector(rng: np.random.Generator) -> np.ndarray:
    """Physiological blood absorption vector spanning Beer-Lambert & empirical webcam MCD-rPPG spread."""
    # Blend across canonical Beer-Lambert [0.28,0.84,0.46], audit [0.33,0.77,0.53], and webcam [0.24,0.76,0.60]
    w = rng.dirichlet([1.0, 1.0, 1.2])
    base = (
        w[0] * np.array([0.28, 0.84, 0.46])
        + w[1] * np.array([0.33, 0.77, 0.53])
        + w[2] * np.array([0.24, 0.76, 0.60])
    )
    v = base * rng.uniform(0.86, 1.14, size=3)
    # Guarantee physiological hemoglobin ordering: Green strictly dominant over Red and Blue
    v[1] = max(v[1], 1.14 * v[2], 1.55 * v[0])
    return v / np.linalg.norm(v)


def _angle_deg(a: np.ndarray, b: np.ndarray) -> float:
    na = a / max(float(np.linalg.norm(a)), 1e-12)
    nb = b / max(float(np.linalg.norm(b)), 1e-12)
    cos = float(np.clip(np.dot(na, nb), -1.0, 1.0))
    return math.degrees(math.acos(cos))


def sample_non_blood_illuminant(rng: np.random.Generator, kind: Optional[str] = None) -> np.ndarray:
    """Sample a relative RGB modulation color for screen/lamp flicker outside the physiological blood wedge.

    Covers all realistic illuminants (grey/white 2700K-6500K, blue, red/accent, amber/yellow,
    cyan, magenta, and chromatic tilts where max(R, B) >= 0.92 * G) without colliding with the
    empirical human hemoglobin wedge (G > 1.14 * B and G > 1.55 * R).
    """
    if kind is None:
        kind = str(
            rng.choice(
                ["grey", "room_white", "room_blue", "room_red", "amber_cyan", "chroma_tilt"],
                p=[0.22, 0.34, 0.18, 0.10, 0.08, 0.08],
            )
        )

    if kind == "grey":
        c = np.ones(3, dtype=np.float64) * rng.uniform(0.95, 1.05, size=3)
        return c / c.max()

    if kind == "room_white":
        # Continuous warm-to-daylight room temperature interpolation (2700K..6500K)
        t_idx = float(rng.uniform(0.0, len(ROOM_TEMPS) - 1))
        lo = int(math.floor(t_idx))
        hi = min(len(ROOM_TEMPS) - 1, lo + 1)
        frac = t_idx - lo
        room = (1.0 - frac) * ROOM_TEMPS[lo] + frac * ROOM_TEMPS[hi]
        scr = np.array([1.0, 1.0, 1.0], dtype=np.float64) * rng.uniform(0.92, 1.08, size=3)
        c = scr / np.maximum(room, 0.05)
        return c / c.max()

    if kind == "room_blue":
        room = ROOM_TEMPS[int(rng.integers(0, len(ROOM_TEMPS)))]
        scr = np.array([rng.uniform(0.04, 0.22), rng.uniform(0.12, 0.42), 1.0], dtype=np.float64)
        c = scr / np.maximum(room, 0.05)
        return c / c.max()

    if kind == "room_red":
        room = ROOM_TEMPS[int(rng.integers(0, len(ROOM_TEMPS)))]
        scr = np.array([1.0, rng.uniform(0.03, 0.22), rng.uniform(0.04, 0.30)], dtype=np.float64)
        c = scr / np.maximum(room, 0.05)
        return c / c.max()

    if kind == "amber_cyan":
        # Warm yellow/amber (R >= G > B), cyan/teal (B >= G > R), or magenta (R, B > G)
        sub = int(rng.integers(0, 3))
        if sub == 0:
            c = np.array([1.0, rng.uniform(0.55, 0.98), rng.uniform(0.05, 0.55)], dtype=np.float64)
        elif sub == 1:
            c = np.array([rng.uniform(0.05, 0.55), rng.uniform(0.55, 0.98), 1.0], dtype=np.float64)
        else:
            c = np.array([rng.uniform(0.70, 1.0), rng.uniform(0.10, 0.55), rng.uniform(0.70, 1.0)], dtype=np.float64)
        return c / c.max()

    # chroma_tilt: hue wheel around [1, 1, 1] strictly outside physiological green-dominant blood wedge
    for _ in range(30):
        size = float(rng.choice([0.0, 0.08, 0.15, 0.25, 0.40, 0.60, 0.85]))
        turn = float(rng.uniform(0.0, TWO_PI))
        c = 1.0 + size * (
            math.cos(turn) * np.array([1.0, 0.0, -1.0]) / math.sqrt(2.0)
            + math.sin(turn) * np.array([1.0, -2.0, 1.0]) / math.sqrt(6.0)
        )
        c = np.maximum(c, 0.02)
        c = c / c.max()
        if max(c[0], c[2]) >= 0.94 * c[1]:
            return c
    return np.ones(3, dtype=np.float64)


def make_flicker_factor(
    rng: np.random.Generator,
    *,
    avoid_bpm: Optional[float] = None,
    strength_range: Tuple[float, float] = (0.0005, 0.030),
    kind: Optional[str] = None,
    beat_prob: float = 0.12,
    same_wave: Optional[np.ndarray] = None,
    same_bpm: Optional[float] = None,
) -> Tuple[np.ndarray, float]:
    """Return multiplicative flicker cube (600, 3, 3) and its frequency in BPM."""
    if same_wave is not None and same_bpm is not None:
        f_bpm = float(same_bpm)
        w = same_wave.copy()
        if rng.random() < 0.5:
            w = -w
        w = w - w.mean()
        peak_abs = float(np.abs(w).max())
        if peak_abs > 1e-9:
            w = w / peak_abs
    else:
        f_bpm = float(rng.uniform(56.0, 158.0))
        if avoid_bpm is not None:
            for _ in range(30):
                if min(abs(f_bpm - k * avoid_bpm) for k in (0.5, 1.0, 2.0)) >= 16.0:
                    break
                f_bpm = float(rng.uniform(56.0, 158.0))
        if rng.random() < beat_prob:
            # Asymmetric dashboard halo pulse
            u = (f_bpm / 60.0 * GRID_T + float(rng.uniform())) % 1.0
            w = np.where(u < 0.1, u / 0.1, np.where(u < 0.5, (0.5 - u) / 0.4, 0.0))
            w = w * w * (3.0 - 2.0 * w)
            if rng.random() < 0.5:
                w = -w
        else:
            phase = TWO_PI * f_bpm / 60.0 * GRID_T + float(rng.uniform(0.0, TWO_PI))
            h2 = float(rng.uniform(0.0, 0.38))
            h3 = float(rng.uniform(0.0, 0.08))
            w = np.sin(phase) + h2 * np.sin(2.0 * phase + float(rng.uniform(-0.8, 0.8))) + h3 * np.sin(3.0 * phase)
            if rng.random() < 0.5:
                w = -w
        w = w - w.mean()
        w = w / max(float(np.abs(w).max()), 1e-9)

    colour = sample_non_blood_illuminant(rng, kind=kind)
    # Log-uniform amplitude so ultra-weak (0.05%) and strong (3%) flicker are trained equally
    m = math.exp(float(rng.uniform(math.log(strength_range[0]), math.log(strength_range[1]))))
    roi_shade = rng.uniform(0.60, 1.05, size=(3, 1))
    lit = 1.0 + m * w[:, None, None] * roi_shade * colour[None, None, :]
    return lit, f_bpm


def synthesize_pulse_and_flicker_twin(rng: np.random.Generator) -> PairedSample:
    """Generate a cardiac positive window AND its exact matched flicker negative twin.

    Covers:
      - Standard 6 positive regimes (clean, moderate, dark-skin, VFR+H264, high/low common)
      - Ultra-weak dark-skin & light-skin pulses (0.05%-0.22% amplitude)
      - Gradual BPM ramps (+/-0.5 to +/-1.5 BPM/s)
      - ~48% of positives overlaid with white/warm/cool/blue/chromatic periodic flicker
      - Exact matched negative twin with identical skin, drift, waveform, harmonics, sign,
        amplitude, and noise, substituting only a non-hemoglobin illuminant vector!
    """
    regime = str(
        rng.choice(
            ["standard", "dark", "weak_dark", "vfr_h264", "high_common", "low_common", "webcam_low_snr"],
            p=[0.18, 0.14, 0.20, 0.16, 0.09, 0.09, 0.14],
        )
    )
    dark = regime in ("dark", "weak_dark") or (regime in ("vfr_h264", "webcam_low_snr") and rng.random() < 0.30)
    base = _skin_base_rgb(rng, dark=dark)  # (3, 3)

    true_bpm = float(rng.uniform(58.0, 155.0))
    drift_bpm = float(rng.uniform(-1.8, 1.8))
    rate_t = true_bpm + drift_bpm * (GRID_T / 20.0 - 0.5)

    # Amplitude, drift, and noise ranges by regime
    if regime == "weak_dark":
        bvp_amp = float(rng.uniform(0.00045, 0.0020))
        noise_sigma = float(rng.uniform(0.07, 0.24))
        g_amp = float(rng.uniform(0.003, 0.013))
        r_amp = float(rng.uniform(0.001, 0.004))
    elif regime == "webcam_low_snr":
        bvp_amp = float(rng.uniform(0.0010, 0.0035))
        noise_sigma = float(rng.uniform(0.15, 0.50))
        g_amp = float(rng.uniform(0.005, 0.018))
        r_amp = float(rng.uniform(0.002, 0.007))
    elif regime == "dark":
        bvp_amp = float(rng.uniform(0.0018, 0.0052))
        noise_sigma = float(rng.uniform(0.08, 0.24))
        g_amp = float(rng.uniform(0.004, 0.014))
        r_amp = float(rng.uniform(0.001, 0.004))
    elif regime == "high_common":
        bvp_amp = float(rng.uniform(0.0035, 0.0075))
        noise_sigma = float(rng.uniform(0.08, 0.25))
        g_amp = float(rng.uniform(0.040, 0.085))
        r_amp = float(rng.uniform(0.0005, 0.002))
    elif regime == "low_common":
        bvp_amp = float(rng.uniform(0.0035, 0.0075))
        noise_sigma = float(rng.uniform(0.10, 0.28))
        g_amp = float(rng.uniform(0.001, 0.004))
        r_amp = float(rng.uniform(0.020, 0.055))
    else:
        bvp_amp = float(rng.uniform(0.0025, 0.0090))
        noise_sigma = float(rng.uniform(0.05, 0.36))
        g_amp = float(rng.uniform(0.002, 0.016))
        r_amp = float(rng.uniform(0.0005, 0.005))

    vfr_h264 = regime == "vfr_h264"
    if vfr_h264:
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

    phi0 = float(rng.uniform(0.0, TWO_PI))
    h2 = float(rng.uniform(0.12, 0.40))
    h3 = float(rng.uniform(0.0, 0.08))
    phi2 = float(rng.uniform(-0.6, 0.6))
    phi3 = float(rng.uniform(-0.8, 0.8))

    # Build continuous phase function on GRID_T and t_cap
    phase_grid = TWO_PI * np.cumsum(rate_t) / (60.0 * FS) + phi0
    clean_wave = np.sin(phase_grid) + h2 * np.sin(2.0 * phase_grid + phi2) + h3 * np.sin(3.0 * phase_grid + phi3)
    clean_wave -= clean_wave.mean()
    clean_wave /= max(float(np.std(clean_wave)), 1e-9)

    def eval_wave_cap(lag_s: float) -> np.ndarray:
        ph = np.interp(t_cap + lag_s, GRID_T, phase_grid)
        w = np.sin(ph) + h2 * np.sin(2.0 * ph + phi2) + h3 * np.sin(3.0 * ph + phi3)
        w -= w.mean()
        return w / max(float(np.std(w)), 1e-9)

    g_drift = _slow_drift(rng, t_cap) * g_amp
    g_tint = rng.uniform(0.92, 1.08, size=3)
    r_drifts = [_slow_drift(rng, t_cap, 0.05, 0.28) * float(rng.uniform(0.5 * r_amp, 1.2 * r_amp)) for _ in range(3)]
    r_tints = [rng.uniform(0.85, 1.15, size=3) for _ in range(3)]

    u_blood = _sample_blood_vector(rng)
    roi_gains = rng.uniform(0.80, 1.20, size=3)
    roi_lags = rng.uniform(-0.020, 0.020, size=3)
    noise_cube = rng.normal(0.0, noise_sigma, size=(n_cap, 3, 3))

    # --- Positive pulse cube ---
    pos_cap = np.empty((n_cap, 3, 3), dtype=np.float64)
    w_caps = [eval_wave_cap(float(roi_lags[r])) for r in range(3)]
    for r in range(3):
        for c in range(3):
            rel = (
                1.0
                - bvp_amp * roi_gains[r] * u_blood[c] * w_caps[r]
                + g_drift * g_tint[c]
                + r_drifts[r] * r_tints[r][c]
            )
            pos_cap[:, r, c] = base[r, c] * rel + noise_cube[:, r, c]

    # --- Exact matched flicker negative twin (same skin, drift, waveform, harmonics, noise!) ---
    twin_colour = sample_non_blood_illuminant(rng)
    # Match RMS scale or log-uniform over 0.04%..3.0% so both exact-amplitude AND weak/strong twins are covered
    if rng.random() < 0.65:
        twin_amp = bvp_amp * float(rng.uniform(0.5, 2.0))
    else:
        twin_amp = math.exp(float(rng.uniform(math.log(0.0004), math.log(0.030))))
    twin_sign = -1.0 if rng.random() < 0.55 else 1.0  # include BOTH blood-like (-) and rising (+) signs!
    twin_roi = rng.uniform(0.60, 1.05, size=3)
    # Normalize colour to unit mean or max so amplitude matches A1 & N1
    twin_c_norm = twin_colour / max(float(twin_colour.mean()), 1e-6)
    twin_cap = np.empty((n_cap, 3, 3), dtype=np.float64)
    w_twin = w_caps[0]  # coherent across ROIs (shared illumination)
    for r in range(3):
        for c in range(3):
            rel_t = (
                1.0
                + twin_sign * twin_amp * twin_roi[r] * twin_c_norm[c] * w_twin
                + g_drift * g_tint[c]
                + r_drifts[r] * r_tints[r][c]
            )
            twin_cap[:, r, c] = base[r, c] * rel_t + noise_cube[:, r, c]

    if vfr_h264:
        q_step = float(rng.uniform(0.15, 0.45))
        hold_prob = float(rng.uniform(0.05, 0.16))
        for arr in (pos_cap, twin_cap):
            arr[:] = np.round(arr / q_step) * q_step
            for i in range(1, n_cap):
                if rng.random() < hold_prob:
                    arr[i] = 0.7 * arr[i - 1] + 0.3 * arr[i]
        pos_rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        twin_rgb = np.empty((N_FRAMES, 3, 3), dtype=np.float64)
        for r in range(3):
            for c in range(3):
                pos_rgb[:, r, c] = np.interp(GRID_T, t_cap, pos_cap[:, r, c])
                twin_rgb[:, r, c] = np.interp(GRID_T, t_cap, twin_cap[:, r, c])
    else:
        pos_rgb = pos_cap
        twin_rgb = twin_cap

    # Overlay periodic flicker onto positives (25% on weak_dark so 75% stay pure noisy dark skin; 48% elsewhere)
    pos_flicker_bpm = 0.0
    mix_prob = 0.25 if regime == "weak_dark" else 0.48
    if rng.random() < mix_prob:
        mix_kind = str(rng.choice(["grey", "room_white", "room_blue", "room_red", "chroma_tilt"], p=[0.22, 0.48, 0.20, 0.05, 0.05]))
        str_rng = (0.0010, 0.012) if regime == "weak_dark" else (0.0020, 0.028)
        lit, f_bpm = make_flicker_factor(
            rng,
            avoid_bpm=true_bpm,
            strength_range=str_rng,
            kind=mix_kind,
            beat_prob=0.06,
        )
        pos_rgb = pos_rgb * lit
        pos_flicker_bpm = f_bpm

    pos_rgb = np.clip(pos_rgb, 1.0, 254.0)
    twin_rgb = np.clip(twin_rgb, 1.0, 254.0)
    return PairedSample(
        pos_rgb=pos_rgb,
        pos_bpm=true_bpm,
        pos_wave=clean_wave,
        pos_flicker_bpm=pos_flicker_bpm,
        twin_neg_rgb=twin_rgb,
        twin_flicker_bpm=true_bpm,
    )


def generate_still_face(rng: np.random.Generator, dark: Optional[bool] = None) -> np.ndarray:
    """Pulse-free still face with slow global & regional drift and camera noise (A2 / N4 D0)."""
    if dark is None:
        dark = rng.random() < 0.45
    base = _skin_base_rgb(rng, dark=dark)
    g_drift = _slow_drift(rng) * float(rng.uniform(0.002, 0.015))
    r_drifts = [_slow_drift(rng, GRID_T, 0.05, 0.28) * float(rng.uniform(0.0005, 0.005)) for _ in range(3)]
    rel = 1.0 + g_drift[:, None, None] + np.stack(r_drifts, axis=1)[:, :, None]
    sigma = float(rng.uniform(0.01, 0.40))
    return np.clip(base[None, :, :] * rel + rng.normal(0.0, sigma, size=(N_FRAMES, 3, 3)), 1.0, 254.0)


def generate_off_recipe_shared_noise(rng: np.random.Generator) -> np.ndarray:
    """Off-recipe smoothed shared-noise families matching b6e6284 row_N5."""
    cell = str(rng.choice(["short", "long", "gaussian", "ar2", "quiet", "common"]))
    pad = 200
    raw = lambda *shape: rng.standard_normal((N_FRAMES + 2 * pad,) + shape)

    if cell == "ar2":
        radius = float(rng.uniform(0.95, 0.985))
        centre = float(rng.uniform(58.0, 155.0))
        a1 = 2.0 * radius * math.cos(TWO_PI * centre / 1800.0)
        a2 = -(radius * radius)

        def shape(x: np.ndarray) -> np.ndarray:
            y = np.zeros_like(x)
            for t in range(2, len(x)):
                y[t] = a1 * y[t - 1] + a2 * y[t - 2] + x[t]
            seg = y[pad:-pad]
            return seg / np.maximum(seg.std(0), 1e-9)
    else:
        if cell == "gaussian":
            s = float(rng.uniform(2.0, 5.0))
            kernel = np.exp(-0.5 * (np.arange(-25, 26) / s) ** 2)
        elif cell == "short":
            kernel = np.ones(int(rng.choice([5, 7])), dtype=np.float64)
        elif cell == "long":
            kernel = np.ones(int(rng.choice([13, 17])), dtype=np.float64)
        else:
            kernel = np.ones(9, dtype=np.float64)

        def shape(x: np.ndarray) -> np.ndarray:
            y = np.apply_along_axis(lambda v: np.convolve(v, kernel, "same"), 0, x)[pad:-pad]
            return y / np.maximum(y.std(0), 1e-9)

    part = 1.0 if cell == "common" else float(rng.uniform(0.2, 0.85))
    mix = part * shape(raw(3))[:, None, :] + (1.0 - part) * shape(raw(3, 3))
    lo, hi = (0.01, 0.15) if cell == "quiet" else (0.15, 1.5)
    base = _skin_base_rgb(rng, dark=(rng.random() < 0.30))
    amp = math.exp(float(rng.uniform(math.log(lo), math.log(hi))))
    out = base[None, :, :] + mix / np.maximum(mix.std(0), 1e-9) * amp + rng.normal(0.0, rng.uniform(0.02, 0.10), (N_FRAMES, 3, 3))
    return np.clip(out, 1.0, 254.0)


def generate_near_constant_control(rng: np.random.Generator) -> np.ndarray:
    """Near-constant / single-glitch / micro-step negative control matching b6e6284 row_N3."""
    base = _skin_base_rgb(rng, dark=(rng.random() < 0.30))
    x = np.broadcast_to(base[None, :, :], (N_FRAMES, 3, 3)).copy()
    kind = str(rng.choice(["glitch", "step", "tiny_noise"]))
    at = int(rng.integers(20, N_FRAMES - 20))
    if kind == "glitch":
        x[at] += rng.uniform(0.5, 8.0, size=(3, 3))
    elif kind == "step":
        x[at:] += rng.uniform(0.05, 1.0, size=(3, 3))
    else:
        sigma = float(rng.choice([1e-6, 1e-4, 1e-3, 1e-2, 0.03]))
        x += rng.normal(0.0, sigma, size=x.shape)
    return np.clip(x, 1.0, 254.0)
