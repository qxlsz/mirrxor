"""Matched face+background controls and training-fold-only twins for v0.14.

Includes:
  - `shuffled` / `pair`: exact v0.12 block-shuffled noise and implanted BVP pulse pairs
    (paired with shuffled/independent background carrying ZERO cardiac oscillation).
  - `passerby_bg`: moving-background / passerby positive robustness twin (adds slow shadows,
    1-4 s passing occlusions, and broadband/non-HR motion ONLY to `bg_rgb`, leaving face untouched).
  - `lamp_on_pair`: illuminated-room (bg_share 0.25-1.0) and dim laptop-wall (bg_share 0.06-0.25)
    chromatic flicker lamp twins spanning all lamp colors (green, pure green, magenta, cyan, white,
    warm, cool, red, blue, green tilts, random screens) with arbitrary constant face-to-wall phase
    lag (rolling shutter / room geometry).
  - `synthetic_lamp_bg`: synthetic still/drifting face + wall illuminated by chromatic lamp.
"""
import math
import numpy as np

T = np.arange(600) / 30.0
TAU = 2.0 * math.pi

LAMP_PALETTE = (
    np.array([0.7, 1.3, 0.7]),   # green
    np.array([0.2, 1.3, 0.2]),   # pure green
    np.array([1.3, 0.7, 1.3]),   # magenta
    np.array([0.4, 1.2, 1.2]),   # cyan
    np.array([1.0, 1.0, 1.0]),   # white
    np.array([1.3, 1.0, 0.7]),   # warm
    np.array([0.7, 1.0, 1.3]),   # cool
    np.array([1.3, 0.7, 0.7]),   # red
    np.array([0.7, 0.7, 1.3]),   # blue
)
ROOMS = ((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))


def trend(x):
    """1.5 s moving mean per region and channel, matching the v0.4 local baseline."""
    return np.stack([np.convolve(np.pad(c, 22, mode='reflect'), np.ones(45) / 45, 'valid')
                     for c in x.reshape(600, 9).T], 1).reshape(600, 3, 3)


def trend_bg(bg):
    """1.5 s moving mean per channel for a (600, 3) background trace."""
    return np.stack([np.convolve(np.pad(bg[:, c], 22, mode='reflect'), np.ones(45) / 45, 'valid')
                     for c in range(3)], 1)


def shuffled(rgb, rng):
    """Permute 0.27 to 0.67 s blocks of fast colour changes, identically across regions and channels."""
    slow = trend(rgb)
    cuts = np.cumsum(rng.integers(8, 21, 80))
    blocks = np.split(np.arange(600), cuts[cuts < 600])
    order = np.concatenate([blocks[i] for i in rng.permutation(len(blocks))])
    return slow + (rgb - slow)[order]


def shuffled_bg(bg, rng):
    """Block-shuffle fast changes of a (600, 3) background trace, or synthesize a quiet wall if None."""
    if bg is None:
        return quiet_wall(rng)
    slow = trend_bg(bg)
    cuts = np.cumsum(rng.integers(8, 21, 80))
    blocks = np.split(np.arange(600), cuts[cuts < 600])
    order = np.concatenate([blocks[i] for i in rng.permutation(len(blocks))])
    return np.clip(slow + (bg - slow)[order], 1.0, 254.0)


def quiet_wall(rng):
    """Realistic quiet indoor background wall (600, 3) with slow drift and realistic read noise."""
    base = rng.uniform(55.0, 205.0, size=3)
    # Slow room drift (< 0.30 Hz)
    drift = sum(rng.uniform(0.002, 0.010) * np.sin(TAU * rng.uniform(0.04, 0.28) * T + rng.uniform(0.0, TAU))
                for _ in range(2))
    sigma = rng.uniform(0.08, 0.30)
    bg = base[None, :] * (1.0 + drift[:, None]) + rng.normal(0.0, sigma, (600, 3))
    return np.clip(bg, 15.0, 245.0)


def burst(rng):
    """One 1 to 3 s disturbance shared by all regions, relative to mean colour."""
    centre, width = rng.uniform(0, 20), rng.uniform(1, 3)
    shape = np.exp(-.5 * ((T - centre) / (width / 3)) ** 2) * np.sin(2 * np.pi * rng.uniform(.3, 3) * T + rng.uniform(0, 2 * np.pi))
    return shape[:, None, None] * rng.normal(1, .3, (1, 3, 1)) * rng.normal(1, .1, (1, 1, 3))


def pulse_wave(rng):
    """Known mean rate, up to 4 BPM drift, 2nd harmonic, and physiological/webcam skin cone."""
    rate, drift = rng.uniform(55, 165), rng.uniform(-4, 4)
    angle = 2 * np.pi * (rate * T + drift * (T ** 2 / 40 - T / 2)) / 60 + rng.uniform(0, 2 * np.pi)
    h2 = rng.uniform(.05, .30)
    wave = np.sin(angle) + h2 * np.sin(2 * angle + rng.uniform(-1.0, 1.0))
    colour = np.array([rng.uniform(.20, .48), 1.0, rng.uniform(.18, .85)])
    return rate, wave[:, None, None] * colour * rng.uniform(.6, 1.4, (1, 3, 1))


def pair(rgb, rng):
    """(noise only, noise with a pulse, its rate). Same shuffled input and burst in half the pairs."""
    noise = shuffled(rgb, rng)
    mean = noise.mean(0)
    level = ((noise - trend(noise)) / np.maximum(mean, 1.0))[:, :, 1].std()
    if rng.random() < .5:
        noise = noise + mean * level * rng.uniform(2, 8) * burst(rng)
    rate, wave = pulse_wave(rng)
    return noise, noise + mean * level * np.exp(rng.uniform(np.log(.15), np.log(1.5))) * wave, rate


def passerby_bg(bg, rng, avoid_bpm=None):
    """Inject realistic moving-background / passerby disturbances ONLY onto bg_rgb.

    Combines slow shadows (0.08-0.45 Hz), 1-3 passing-person occlusion/reflectance bursts
    (1-4 s Gaussian envelopes), smoothed broadband motion noise, and an optional unrelated
    background vibration (> 20 BPM away from avoid_bpm) so real moving backgrounds never
    trigger false face-vs-background lamp vetoes.
    """
    base = quiet_wall(rng) if bg is None else np.asarray(bg, dtype=float).copy()
    mean = np.maximum(base.mean(0), 20.0)
    out = base.copy()
    # 1. Slow drifting shadow / cloud / posture sway on wall (0.08-0.42 Hz)
    shadow = sum(rng.uniform(0.015, 0.08) * np.sin(TAU * rng.uniform(0.08, 0.42) * T + rng.uniform(0.0, TAU))
                 for _ in range(2))
    out = out * (1.0 + shadow[:, None] * rng.uniform(0.7, 1.3, (1, 3)))
    # 2. 1-3 passing-person bursts (Gaussian envelope 1.0-4.0 s, 4%-22% color/luminance shift)
    for _ in range(int(rng.integers(1, 4))):
        c_t = rng.uniform(1.0, 19.0)
        w_t = rng.uniform(0.6, 2.2)
        env = np.exp(-0.5 * ((T - c_t) / w_t) ** 2)
        delta_c = rng.uniform(-0.22, 0.22, size=3)
        out = out + mean[None, :] * env[:, None] * delta_c[None, :]
    # 3. Smoothed broadband background motion / camera compression jitter
    raw_n = rng.normal(0.0, 1.0, (600, 3))
    sm_n = np.stack([np.convolve(np.pad(raw_n[:, c], 4, mode='reflect'), np.ones(9) / 9.0, 'valid')
                     for c in range(3)], 1)
    out = out + mean[None, :] * rng.uniform(0.005, 0.03) * sm_n
    # 4. Half the time: an unrelated background periodic motion (fan/pet/clock > 20 BPM from avoid_bpm)
    if rng.random() < 0.5:
        fb = float(rng.uniform(55.0, 165.0))
        if avoid_bpm is not None:
            for _ in range(20):
                if min(abs(fb - k * avoid_bpm) for k in (0.5, 1.0, 2.0)) >= 20.0:
                    break
                fb = float(rng.uniform(55.0, 165.0))
        amp_b = rng.uniform(0.005, 0.04)
        col_b = rng.uniform(0.6, 1.4, size=3)
        out = out * (1.0 + amp_b * np.sin(TAU * fb / 60.0 * T + rng.uniform(0.0, TAU))[:, None] * col_b[None, :])
    return np.clip(out, 15.0, 245.0)


def _sample_lamp_colour(rng):
    """Sample diverse chromatic lamp vectors (palette, green tilts, or random screen)."""
    u = float(rng.random())
    if u < 0.65:
        return LAMP_PALETTE[int(rng.integers(len(LAMP_PALETTE)))].copy()
    if u < 0.85:
        tilt = float(rng.uniform(0.05, 0.28))
        sign = 1.0 if rng.random() < 0.65 else -1.0
        return np.array([1.0 - sign * tilt, 1.0 + sign * tilt, 1.0 - sign * tilt])
    # Random screen color jump
    lin = lambda c: np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    cam = np.array([[0.85, 0.10, 0.05], [0.10, 0.80, 0.10], [0.05, 0.10, 0.85]])
    room, share = cam @ lin(np.array(ROOMS[int(rng.integers(5))]) / 255.0), float(rng.uniform(0.05, 0.5))
    c1, c2 = lin(rng.random(3)), lin(rng.random(3))
    rel = cam @ (c1 - c2) / (room + share * cam @ ((c1 + c2) / 2.0))
    return rel / max(float(np.abs(rel).max()), 1e-6)


def _lamp_waves(rng, bpm, phase_lag=None):
    """Unit-peak periodic lamp wave on face and phase-lagged copy on background."""
    phi0 = float(rng.uniform(0.0, TAU))
    h2 = float(rng.uniform(0.0, 0.30))
    phi2 = float(rng.uniform(0.0, TAU))
    lag = float(rng.uniform(0.0, TAU)) if phase_lag is None else float(phase_lag)

    def mk(offset):
        turn = TAU * bpm / 60.0 * T + phi0 + offset
        w = np.sin(turn) + h2 * np.sin(2.0 * turn + phi2)
        w = w - w.mean()
        return w / max(float(np.abs(w).max()), 1e-9)

    return mk(0.0), mk(lag)


def apply_lamp_pair(face_rgb, bg_rgb, rng, bg_share, strength=(0.002, 0.03),
                    colour=None, avoid_bpm=None, phase_lag=None):
    """Overlay the same chromatic flickering lamp onto both face_rgb and bg_rgb (scaled by bg_share)."""
    bpm = float(rng.uniform(60.0, 150.0))
    if avoid_bpm is not None:
        for _ in range(30):
            if min(abs(bpm - k * avoid_bpm) for k in (0.5, 1.0, 2.0)) >= 20.0:
                break
            bpm = float(rng.uniform(60.0, 150.0))
    col = _sample_lamp_colour(rng) if colour is None else np.asarray(colour, dtype=float)
    size = math.exp(rng.uniform(math.log(strength[0]), math.log(strength[1])))
    w_face, w_bg = _lamp_waves(rng, bpm, phase_lag=phase_lag)
    roi_gain = rng.uniform(0.6, 1.0, (1, 3, 1))
    face_out = np.clip(face_rgb * (1.0 + size * w_face[:, None, None] * roi_gain * col[None, None, :]),
                       1.0, 254.0)
    if bg_rgb is None:
        bg_out = None
    else:
        bg_out = np.clip(bg_rgb * (1.0 + (size * float(bg_share)) * w_bg[:, None] * col[None, :]),
                         1.0, 254.0)
    return face_out, bg_out, bpm, size


def lamp_twin_on_attempt(face_rgb, bg_rgb, rng, mode, avoid_bpm=None):
    """Training-fold-only illuminated-room or dim-wall chromatic lamp twin.

    mode == 'room': bg_share in [0.25, 1.0], strength in [0.002, 0.03]
    mode == 'wall': bg_share in [0.06, 0.25], strength chosen so size * bg_share >= 0.0005
                    (observable above camera read noise floor).
    """
    bg_base = quiet_wall(rng) if bg_rgb is None else bg_rgb
    if mode == 'room':
        bg_share = math.exp(rng.uniform(math.log(0.25), math.log(1.0)))
        strength = (0.002, 0.03)
    else:
        bg_share = math.exp(rng.uniform(math.log(0.06), math.log(0.25)))
        min_s = max(0.003, 0.0005 / bg_share)
        strength = (min(min_s, 0.025), 0.035)
    return apply_lamp_pair(face_rgb, bg_base, rng, bg_share=bg_share, strength=strength,
                           avoid_bpm=avoid_bpm)


def synthetic_lamp_still(seed):
    """Synthetic drifting still face + wall illuminated by room or dim-wall chromatic lamp."""
    rng = np.random.default_rng([1414, 77, seed])
    dark = (seed % 4 == 3)
    r = rng.uniform(58.0, 96.0) if dark else rng.uniform(135.0, 200.0)
    g = r * rng.uniform(0.66, 0.80)
    b = g * rng.uniform(0.70, 0.86)
    def slow():
        w = sum(c * np.sin(TAU * rng.uniform(0.05, 0.30) * T + rng.uniform(0.0, TAU)) for c in (0.65, 0.35))
        return w / max(float(w.std()), 1e-9)
    shared = 1.0 + rng.uniform(0.002, 0.010) * slow()
    own = np.stack([rng.uniform(0.002, 0.010) * slow() for _ in range(3)], 1)
    level = np.array([r, g, b]) * rng.uniform(0.93, 1.07, (3, 1)) * (shared[:, None] + own)[..., None]
    sigma = rng.uniform(0.10, 0.25)
    face_clean = np.clip(level + rng.normal(0.0, sigma, (600, 3, 3)), 1.0, 254.0)
    bg_clean = quiet_wall(rng)
    mode = 'room' if (seed % 3 != 0) else 'wall'
    face_out, bg_out, _, _ = lamp_twin_on_attempt(face_clean, bg_clean, rng, mode=mode)
    return face_out, bg_out, mode
