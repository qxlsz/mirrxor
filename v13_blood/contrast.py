"""Matched controls & training-fold-only chromatic flicker twins for v0.13.

`shuffled` keeps slow colour trends, amplitudes, and cross-ROI/channel correlations while
removing sustained cardiac rhythm (identical block-shuffling definition to v0.11/v0.12).
`pair` returns a matched (noise-only, noise + physiological Beer-Lambert pulse, rate) tuple.
`lamp_twin` applies a periodic chromatic flickering lamp (spanning green, green-tilts,
magenta, cyan, yellow, warm, cool, red, blue, white, and random screen hues at weak and
moderate amplitudes) to a training-fold attempt (either real or block-shuffled) or adds a
slow-heart (34-54 BPM) 2nd-harmonic doubling twin.
"""
import math
import numpy as np

T = np.arange(600) / 30.0
TAU = 2.0 * math.pi
SKIN = np.array([165.0, 122.0, 95.0])
ROOMS = ((255, 167, 87), (255, 180, 107), (255, 209, 163), (255, 228, 206), (255, 249, 253))


def trend(x):
    """1.5 s moving mean per region and channel, matching the v0.4 local baseline."""
    return np.stack([np.convolve(np.pad(c, 22, mode='reflect'), np.ones(45)/45, 'valid')
                     for c in x.reshape(600, 9).T], 1).reshape(600, 3, 3)


def shuffled(rgb, rng):
    """Permute 0.27 to 0.67 s blocks of fast colour changes, identically across regions and channels."""
    slow = trend(rgb)
    cuts = np.cumsum(rng.integers(8, 21, 80))
    blocks = np.split(np.arange(600), cuts[cuts < 600])
    order = np.concatenate([blocks[i] for i in rng.permutation(len(blocks))])
    return slow + (rgb - slow)[order]


def burst(rng):
    """One 1 to 3 s disturbance shared by all regions, relative to mean colour."""
    centre, width = rng.uniform(0, 20), rng.uniform(1, 3)
    shape = np.exp(-.5*((T-centre)/(width/3))**2)*np.sin(TAU*rng.uniform(.3, 3)*T+rng.uniform(0, TAU))
    return shape[:, None, None]*rng.normal(1, .3, (1, 3, 1))*rng.normal(1, .1, (1, 1, 3))


def pulse_wave(rng):
    """Known mean rate, up to 4 BPM drift, 2nd harmonic, and physiological Beer-Lambert skin cone."""
    rate, drift = rng.uniform(55, 165), rng.uniform(-4, 4)
    angle = TAU*(rate*T + drift*(T**2/40 - T/2))/60 + rng.uniform(0, TAU)
    h2 = rng.uniform(.05, .30)
    wave = np.sin(angle) + h2*np.sin(2*angle + rng.uniform(-1.0, 1.0))
    colour = np.array([rng.uniform(.20, .45), 1.0, rng.uniform(.18, .55)])
    return rate, wave[:, None, None]*colour*rng.uniform(.6, 1.4, (1, 3, 1))


def pair(rgb, rng):
    """(noise only, noise with a pulse, its rate). Same shuffled input and burst in half the pairs."""
    noise = shuffled(rgb, rng)
    mean = noise.mean(0)
    level = ((noise - trend(noise))/np.maximum(mean, 1.0))[:, :, 1].std()
    if rng.random() < .5:
        noise = noise + mean*level*rng.uniform(2, 8)*burst(rng)
    rate, wave = pulse_wave(rng)
    return noise, noise + mean*level*np.exp(rng.uniform(np.log(.15), np.log(1.5)))*wave, rate


# ---------------------------------------------------------------- chromatic flicker & slow-heart twins

_U_HB = np.array([0.30, 0.85, 0.43], dtype=float)
_U_HB = _U_HB / np.linalg.norm(_U_HB)


def _screen_colour(rng):
    """Relative RGB modulation of a non-blood screen pulsing between two random colours."""
    lin = lambda c: np.where(c <= .04045, c/12.92, ((c+.055)/1.055)**2.4)
    camera = np.array([[.85, .10, .05], [.10, .80, .10], [.05, .10, .85]])
    for _ in range(32):
        room, share = camera @ lin(np.array(ROOMS[rng.integers(5)])/255.0), rng.uniform(.05, .5)
        a, b = lin(rng.random(3)), lin(rng.random(3))
        rel = camera @ (a - b) / (room + share * camera @ ((a + b) / 2.0))
        rel = rel / max(float(np.abs(rel).max()), 1e-6)
        c = -rel if rel.sum() < 0 else rel
        cn = c / max(float(np.linalg.norm(c)), 1e-9)
        deg = math.degrees(math.acos(min(1.0, max(-1.0, abs(float(cn @ _U_HB))))))
        m_gr = (c[1] - c[0]) / max(abs(c[1]), 1e-9) if c[1] > 0 else -1.0
        m_gb = (c[1] - c[2]) / max(abs(c[1]), 1e-9) if c[1] > 0 else -1.0
        # Reject random screen hues that collide directly with the oxyhemoglobin blood cone
        if not (deg < 14.0 and m_gr > 0.48 and m_gb > 0.40):
            return rel
    return np.array([1.0, 1.0, 1.0])


def sample_lamp_colour(rng):
    """Sample a training chromatic lamp vector spanning all non-blood illumination families."""
    pick = int(rng.integers(11))
    if pick == 0:
        return np.array([0.70, 1.30, 0.70])                     # green (30% tilt)
    if pick == 1:
        t = float(rng.uniform(0.05, 0.28))
        return np.array([1.0 - t, 1.0 + t, 1.0 - t])            # weak-to-strong green tilt
    if pick == 2:
        t = float(rng.uniform(0.15, 0.35))
        return np.array([1.0 + t, 1.0 - t, 1.0 + t])            # magenta
    if pick == 3:
        r = float(rng.uniform(0.15, 0.65))
        return np.array([r, 1.15, 1.15])                        # cyan
    if pick == 4:
        b = float(rng.uniform(0.15, 0.65))
        return np.array([1.15, 1.15, b])                        # yellow
    if pick == 5:
        return np.array([1.30, 1.00, 0.70])                     # warm
    if pick == 6:
        return np.array([0.70, 1.00, 1.30])                     # cool
    if pick == 7:
        return np.array([1.30, 0.70, 0.70])                     # red
    if pick == 8:
        return np.array([0.70, 0.70, 1.30])                     # blue
    if pick == 9:
        return np.array([1.00, 1.00, 1.00])                     # white
    # Random non-blood hue (screen flicker)
    return _screen_colour(rng)


def lamp_factor(rng, colour, amp_lo, amp_hi, avoid=None):
    """Multiplicative periodic flickering lamp factor across 3 ROIs x 3 RGB channels."""
    bpm = float(rng.uniform(56.0, 164.0))
    for _ in range(32):
        if avoid is None or min(abs(bpm - k * avoid) for k in (0.5, 1.0, 2.0)) >= 20.0:
            break
        bpm = float(rng.uniform(56.0, 164.0))
    turn = TAU * bpm / 60.0 * T + rng.uniform(0.0, TAU)
    w = np.sin(turn) + rng.uniform(0.0, 0.30) * np.sin(2.0 * turn + rng.uniform(0.0, TAU))
    w = w - w.mean()
    w = w / max(float(np.abs(w).max()), 1e-9)
    size = math.exp(rng.uniform(math.log(amp_lo), math.log(amp_hi)))
    spatial = rng.uniform(0.55, 1.0, (1, 3, 1))
    return 1.0 + size * w[:, None, None] * spatial * np.asarray(colour, float)[None, None, :], bpm


def lamp_on_real(rgb, rng, truth):
    """Overlay a chromatic flickering lamp onto a real training-fold face."""
    colour = sample_lamp_colour(rng)
    lit, bpm = lamp_factor(rng, colour, 0.0015, 0.035, avoid=truth)
    return np.clip(rgb * lit, 1.0, 254.0), bpm


def lamp_on_shuffled(rgb, rng):
    """Overlay a chromatic flickering lamp onto a block-shuffled training-fold face."""
    base = shuffled(rgb, rng)
    colour = sample_lamp_colour(rng)
    lit, bpm = lamp_factor(rng, colour, 0.0012, 0.035, avoid=None)
    return np.clip(base * lit, 1.0, 254.0), bpm


def slow_heart_twin(rgb, rng):
    """Implant a slow heart (34-54 BPM) with a strong 2nd harmonic onto a shuffled training face."""
    noise = shuffled(rgb, rng)
    mean = noise.mean(0)
    level = ((noise - trend(noise)) / np.maximum(mean, 1.0))[:, :, 1].std()
    rate = float(rng.uniform(34.0, 54.0))
    drift = float(rng.uniform(-2.0, 2.0))
    angle = TAU * (rate * T + drift * (T**2 / 40.0 - T / 2.0)) / 60.0 + rng.uniform(0.0, TAU)
    h2 = float(rng.uniform(0.40, 0.95))
    wave = np.sin(angle) + h2 * np.sin(2.0 * angle + rng.uniform(-0.8, 0.8))
    colour = np.array([rng.uniform(.20, .45), 1.0, rng.uniform(.18, .55)])
    amp = math.exp(rng.uniform(math.log(0.25), math.log(1.6)))
    out = noise + mean * level * amp * wave[:, None, None] * colour * rng.uniform(.6, 1.4, (1, 3, 1))
    return np.clip(out, 1.0, 254.0), rate


def synthetic_lamp_still(seed):
    """Synthetic face with independent per-ROI slow drift (so common <= 0.90) + chromatic lamp."""
    rng = np.random.default_rng([1314, seed])
    def slow():
        w = sum(a * np.sin(TAU * rng.uniform(0.05, 0.30) * T + rng.uniform(0.0, TAU)) for a in (0.65, 0.35))
        return w / max(float(w.std()), 1e-9)
    dark = (seed % 4 == 3)
    r = rng.uniform(58.0, 96.0) if dark else rng.uniform(135.0, 200.0)
    g = r * (rng.uniform(0.66, 0.78) if dark else rng.uniform(0.68, 0.80))
    b = g * (rng.uniform(0.70, 0.85) if dark else rng.uniform(0.72, 0.86))
    shared = 1.0 + rng.uniform(0.002, 0.008) * slow()
    own = np.stack([rng.uniform(0.004, 0.015) * slow() for _ in range(3)], 1)
    level = np.array([r, g, b]) * rng.uniform(0.93, 1.07, (3, 1)) * (shared[:, None] + own)[..., None]
    colour = sample_lamp_colour(rng)
    lit, _ = lamp_factor(rng, colour, 0.0012, 0.035, avoid=None)
    sigma = rng.uniform(0.10, 0.25)
    return np.clip(level * lit + rng.normal(0.0, sigma, (600, 3, 3)), 1.0, 254.0)


def narrowband_ar2(seed):
    """Resonant AR(2) narrowband noise (r in [0.95, 0.985]) partly shared across ROIs."""
    rng = np.random.default_rng([1315, seed])
    radius = float(rng.uniform(0.95, 0.985))
    bpm = float(rng.uniform(58.0, 155.0))
    rho = float(rng.uniform(0.20, 0.80))
    a1, a2 = 2.0 * radius * math.cos(TAU * bpm / 1800.0), -radius * radius
    def ar2(shape):
        e = rng.normal(size=(1000, *shape))
        y = np.zeros_like(e)
        for t in range(2, 1000):
            y[t] = a1 * y[t-1] + a2 * y[t-2] + e[t]
        y = y[400:]
        return (y - y.mean(0)) / np.maximum(y.std(0), 1e-9)
    n = math.sqrt(rho) * ar2((1, 3)) + math.sqrt(1.0 - rho) * ar2((3, 3))
    return SKIN + 0.25 * n + rng.normal(0.0, rng.uniform(0.02, 0.10), (600, 3, 3))
