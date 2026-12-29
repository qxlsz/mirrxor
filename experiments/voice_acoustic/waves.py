"""Synthetic test sounds with known truth. Nothing here is a recording or derived from one."""
import math
from operator import add
import random

RATE = 8000
VOWEL_A = ((700, 80), (1200, 100), (2600, 140))     # formant frequency and bandwidth in Hz
VOWEL_I = ((300, 60), (2300, 110), (3000, 150))
_PHASES = 32


def _grains(formants):
    """One pulse ringing through the formants, at 32 sub-sample offsets."""
    out = []
    for phase in range(_PHASES):
        times = [(n - phase / _PHASES) / RATE for n in range(1, 241)]
        out.append([sum(math.exp(-math.pi * width * t) * math.sin(2 * math.pi * hz * t) / 2 ** k
                        for k, (hz, width) in enumerate(formants)) for t in times])
    return out


def voice(pitch, seconds, formants=VOWEL_A, jitter=0.0, shimmer=0.0, seed=0, level=0.2):
    """A pulse train through formants. `pitch` is Hz or a function of time.

    Returns samples plus the cycle periods in seconds and cycle amplitudes actually used.
    """
    rng, grains = random.Random(seed), _grains(formants)
    at = pitch if callable(pitch) else lambda t: pitch
    out, t, periods, sizes = [0.0] * int(seconds * RATE), 0.002, [], []
    while t < seconds - 0.001:
        period = (1 + jitter * rng.uniform(-1, 1)) / at(t)
        size = 1 + shimmer * rng.uniform(-1, 1)
        place = int(round(t * RATE * _PHASES))
        start, grain = place // _PHASES, grains[place % _PHASES]
        end = min(len(out), start + len(grain))
        out[start:end] = map(add, out[start:end], [size * level * g for g in grain[:end - start]])
        periods.append(period)
        sizes.append(size)
        t += period
    return out, periods, sizes


def noise(seconds, level=0.1, seed=0):
    rng = random.Random(seed)
    return [rng.gauss(0, level) for _ in range(int(seconds * RATE))]


def with_noise(x, snr_db, seed=1):
    level = math.sqrt(math.fsum(v * v for v in x) / len(x)) * 10 ** (-snr_db / 20)
    return [a + b for a, b in zip(x, noise(len(x) / RATE, level, seed))]


def harmonics(pitch, slope_db_per_octave, seconds, level=0.05):
    """Harmonics whose level falls by a fixed number of dB per octave."""
    count = int(3900 / pitch)
    sizes = [level * k ** (slope_db_per_octave / (20 * math.log10(2))) for k in range(1, count + 1)]
    turn = 2 * math.pi * pitch / RATE
    return [sum(a * math.cos(turn * k * n + k * k) for k, a in enumerate(sizes, 1))
            for n in range(int(seconds * RATE))]


def modulated(cycles_hz, depth, seconds, seed=0):
    """Noise whose loudness swings sinusoidally."""
    turn = 2 * math.pi * cycles_hz / RATE
    return [v * (1 + depth * math.cos(turn * n)) for n, v in enumerate(noise(seconds, 0.05, seed))]


def _ramp(n, length, edge=80):
    return min(1.0, (n + 1) / edge, (length - n) / edge)


def sequence(parts):
    """Join (samples, gap seconds) parts with 10 ms fades, so every gap is truly silent."""
    out = []
    for samples, gap in parts:
        out += [v * _ramp(n, len(samples)) for n, v in enumerate(samples)]
        out += [0.0] * int(round(gap * RATE))
    return out


def fit(x, seconds=60):
    """Trim or pad with silence to an exact window."""
    size = int(seconds * RATE)
    return x[:size] + [0.0] * (size - len(x))


def breaths(rates_per_min, exhale=0.35, seconds=60, seed=0, level=0.05):
    """Noise bursts for inhalation and exhalation. `rates_per_min` holds one rate per breath.

    Returns samples and the number of breaths that start inside the window.
    """
    out, count = [], 0
    for rate in rates_per_min:
        if len(out) >= seconds * RATE:
            break
        cycle = int(60 / rate * RATE)
        for share, size in ((0.35, 1.0), (0.15, 0.0), (0.35, exhale), (0.15, 0.0)):
            span = int(share * cycle)
            out += [size * math.sin(math.pi * n / span) for n in range(span)]
        count += 1
    out = fit(out, seconds)
    return [a * b for a, b in zip(out, noise(seconds, level, seed))], count
