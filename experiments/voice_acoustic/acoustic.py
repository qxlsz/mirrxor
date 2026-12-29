"""Word-free acoustic descriptors of one window. Standard library only, deterministic.

Frame values never leave this module. Each result is one number per window, built from
sorted values or exactly rounded sums. The order of sounds inside the window is therefore
lost for everything except the two loudness cycles.
"""
from itertools import accumulate
import math
from operator import mul

RATE = 8000
WINDOW_S = 60
FRAME = 320             # 40 ms without overlap
STEP = 80               # 10 ms loudness steps
PITCH_HZ = (60, 500)
VOICED = 0.5            # normalized autocorrelation, equal to 0 dB harmonics-to-noise
SOUND = 0.1             # quieter than 20 dB below the loud level counts as silence
FLOOR = 1e-4            # full scale is 1
PAUSE_S = 0.3           # most accurate pause rule against airflow in Wang et al. 2012
MIN_DEPTH = 0.1
MIN_REGULAR = 0.3
SLOW_PER_MIN = (4, 40)
MIN_VOICED = 25         # frames, one second
DETAIL = 40             # voiced frames used for tilt and formants
ORDER = 10              # linear prediction order for the 0-4 kHz band

_HANN = [0.5 - 0.5 * math.cos(2 * math.pi * (n + 0.5) / FRAME) for n in range(FRAME)]
_REACH = 8              # lags each side used to interpolate a correlation peak
_SHIFTS = [k / 16 for k in range(-16, 17)]
_KERNEL = [[(1.0 if s == k else math.sin(math.pi * (s - k)) / (math.pi * (s - k)))
            * math.cos(math.pi * (s - k) / (2 * (_REACH + 1))) ** 2
            for k in range(-_REACH, _REACH + 1)] for s in _SHIFTS]
_GRID = [100 + 20 * k for k in range(186)]
_COS = [[math.cos(2 * math.pi * hz * k / RATE) for k in range(ORDER + 1)] for hz in _GRID]
_SIN = [[math.sin(2 * math.pi * hz * k / RATE) for k in range(ORDER + 1)] for hz in _GRID]


def percentile(values, q):
    s = sorted(values)
    k = (len(s) - 1) * q
    i = int(k)
    return s[i] + (k - i) * (s[min(i + 1, len(s) - 1)] - s[i])


def _energy(x):
    return [0.0] + list(accumulate(v * v for v in x))


def _steady(x):
    """Remove offset and rumble below about 40 Hz.

    A constant offset in a silent gap would otherwise correlate perfectly and pass as voice.
    """
    keep, before, y, out = math.exp(-2 * math.pi * 40 / RATE), 0.0, 0.0, []
    for v in x:
        y = v - before + keep * y
        before = v
        out.append(y)
    return out


def _match(x, energy, lag):
    """Normalized correlation of a frame with itself `lag` samples later."""
    n = len(x) - lag
    scale = energy[n] * (energy[-1] - energy[lag])
    return sum(map(mul, x, x[lag:])) / math.sqrt(scale) if scale > 0 else 0.0


def _refine(x, energy, guess):
    """Interpolated height and position of the correlation peak near an even lag."""
    r = {lag: _match(x, energy, lag) for lag in range(guess - 2, guess + 3)}
    centre = max(r, key=lambda lag: (r[lag], -lag))
    near = [r[lag] if lag in r else _match(x, energy, lag)
            for lag in range(centre - _REACH, centre + _REACH + 1)]
    strength, _, shift = max((sum(map(mul, near, row)), -abs(s), s) for s, row in zip(_SHIFTS, _KERNEL))
    return min(strength, 0.99999), centre + shift


def _pitch(x):
    """Correlation strength and period in samples of one frame."""
    half = [a + b for a, b in zip(x[::2], x[1::2])]
    energy = _energy(half)
    low, high = RATE // (2 * PITCH_HZ[1]), RATE // (2 * PITCH_HZ[0]) + 1
    r = [_match(half, energy, lag) for lag in range(low - 1, high + 2)]
    peaks = [i for i in range(1, len(r) - 1) if r[i - 1] <= r[i] >= r[i + 1]]
    top = max((r[i] for i in peaks), default=0.0)
    if top < VOICED / 2:
        return 0.0, None
    # Half-rate lags miss the true period by up to one sample, so each candidate is refined
    # before the choice. The shortest strong one wins, which avoids reporting a multiple.
    energy, found = _energy(x), []
    for i in peaks:
        if r[i] >= 0.6 * top:
            found.append(_refine(x, energy, 2 * (low - 1 + i)))
            if found[-1][0] >= 0.95:
                break
    best = max(f[0] for f in found)
    return next(f for f in found if f[0] >= 0.9 * best)


def _cycles(x, energy, start, end, period):
    """Period and loudness of each cycle in a voiced run, by matching it to the next cycle."""
    def pulse(places, reach):
        # A pulse begins where the following half cycle holds the most energy.
        return max(places, key=lambda n: (energy[min(n + reach, len(x))] - energy[n], -n))

    first = int(period(start))
    p, out = pulse(range(start, start + first), first // 2), []
    while True:
        span = period(min(p, end - 1))
        size, low, high = int(round(span)), int(0.85 * span) - 1, int(1.15 * span) + 2
        if p + high + size + 2 >= end:
            # The last cycle has no successor to match. Dropping the first one too keeps a
            # rising and a falling glide alike.
            return out[1:]
        # Two thirds of a cycle, so an early next pulse is not part of the comparison.
        match, r = 2 * size // 3, []
        part = x[p:p + match]
        for lag in range(low, high + 1):
            scale = energy[p + lag + match] - energy[p + lag]
            r.append(sum(map(mul, part, x[p + lag:p + lag + match])) / math.sqrt(scale) if scale > 0 else 0.0)
        k = max(range(1, len(r) - 1), key=lambda i: (r[i], -i))
        bend = r[k - 1] - 2 * r[k] + r[k + 1]
        lag = low + k + (0.5 * (r[k - 1] - r[k + 1]) / bend if bend < 0 else 0.0)
        out.append((lag, math.sqrt((energy[p + size] - energy[p]) / size)))
        # Finding each pulse again stops small lag errors from adding up.
        near = p + int(round(lag))
        p = pulse(range(near - 2, near + 3), size // 2)


def _wobble(runs, item, limit):
    """Mean change between neighbouring cycles, as a percentage of the mean.

    Neighbours that differ by more than `limit` are tracking slips and are skipped.
    """
    changes = [abs(a[item] - b[item]) for run in runs for a, b in zip(run, run[1:])
               if a[item] < limit * b[item] and b[item] < limit * a[item]]
    values = [cycle[item] for run in runs for cycle in run]
    if len(changes) < 2:
        return None
    return 100 * (math.fsum(changes) / len(changes)) / (math.fsum(values) / len(values))


def _formants(x):
    """First two peaks of a linear prediction spectrum in Hz."""
    w = list(map(mul, x, _HANN))
    raw = [sum(map(mul, w, w[k:])) for k in range(ORDER + 2)]
    a = 0.94                                    # pre-emphasis, applied to the correlation
    r = [(1 + a * a) * raw[k] - a * (raw[abs(k - 1)] + raw[k + 1]) for k in range(ORDER + 1)]
    poly, error = [1.0] + [0.0] * ORDER, r[0] * (1 + 1e-9)
    for i in range(1, ORDER + 1):
        k = -sum(poly[j] * r[i - j] for j in range(i)) / error
        poly = [poly[j] + k * poly[i - j] if j <= i else 0.0 for j in range(ORDER + 1)]
        error *= 1 - k * k
    level = [-math.log(sum(map(mul, poly, c)) ** 2 + sum(map(mul, poly, s)) ** 2)
             for c, s in zip(_COS, _SIN)]
    found = []
    for i in range(5, len(level) - 1):          # from 200 Hz
        if level[i - 1] < level[i] >= level[i + 1]:
            bend = level[i - 1] - 2 * level[i] + level[i + 1]
            found.append(_GRID[i] + 10 * (level[i - 1] - level[i + 1]) / bend)
    return found[:2] if len(found) > 1 else None


def _tilt(x, pitch):
    """Slope of harmonic levels in dB per octave between 150 and 3800 Hz."""
    w, points = list(map(mul, x, _HANN)), []
    for k in range(1, int(3800 / pitch) + 1):
        if k * pitch >= 150:
            turn = 2 * math.pi * k * pitch / RATE
            re = sum(v * math.cos(turn * n) for n, v in enumerate(w))
            im = sum(v * math.sin(turn * n) for n, v in enumerate(w))
            points.append((math.log2(k * pitch), 10 * math.log10(re * re + im * im + 1e-30)))
    mx = math.fsum(p[0] for p in points) / len(points)
    my = math.fsum(p[1] for p in points) / len(points)
    return (math.fsum((a - mx) * (b - my) for a, b in points)
            / math.fsum((a - mx) ** 2 for a, _ in points))


def _swing(loud, per_second, low, high, step):
    """Strongest cycle in a loudness series, as cycles per second and depth around the mean."""
    size, mean = len(loud), math.fsum(loud) / len(loud)
    window = [0.5 - 0.5 * math.cos(2 * math.pi * (n + 0.5) / size) for n in range(size)]
    series, best = [(v - mean) * w for v, w in zip(loud, window)], []
    for i in range(int(round((high - low) / step)) + 1):
        turn = 2 * math.cos(2 * math.pi * (low + i * step) / per_second)
        a = b = 0.0                             # Goertzel's recurrence for one frequency
        for v in series:
            a, b = v + turn * a - b, a
        best.append(a * a + b * b - turn * a * b)
    k = max(range(len(best)), key=lambda i: (best[i], -i))
    depth = 2 * math.sqrt(max(best[k], 0.0)) / (mean * math.fsum(window)) if mean > 0 else 0.0
    # A maximum at the edge of the range is a trend, not a cycle.
    if depth < MIN_DEPTH or k in (0, len(best) - 1):
        return None, None
    return low + k * step, min(depth, 1.0)


def _repeat(loud, per_second, low, high):
    """Shortest strong repeat of a loudness series: cycles per second and regularity from 0 to 1.

    A loudness spectrum would count inhalation and exhalation as two cycles.
    """
    loud = [(a + 2 * b + c) / 4 for a, b, c in zip(loud, loud[1:], loud[2:])]
    mean = math.fsum(loud) / len(loud)
    series = [v - mean for v in loud]
    energy = _energy(series)
    if math.sqrt(energy[-1] / len(series)) < MIN_DEPTH * mean:
        return None, None
    first, last = int(per_second / high), min(int(per_second / low) + 1, len(loud) // 2)
    r = [_match(series, energy, lag) for lag in range(first - 1, last + 2)]
    peaks = [i for i in range(1, len(r) - 1) if r[i - 1] < r[i] >= r[i + 1]]
    top = max((r[i] for i in peaks), default=0.0)
    if top < MIN_REGULAR:
        return None, None
    i = next(i for i in peaks if r[i] >= 0.9 * top)
    bend = r[i - 1] - 2 * r[i] + r[i + 1]
    lag = first - 1 + i + 0.5 * (r[i - 1] - r[i + 1]) / bend
    return per_second / lag, min(r[i], 1.0)


def _runs(flags):
    out, start = [], None
    for i, flag in enumerate(list(flags) + [False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            out.append((start, i))
            start = None
    return out


def measure(x):
    """Descriptors for any length above one second. None marks what cannot be measured."""
    x = _steady(x)
    energy = _energy(x)
    loud = [math.sqrt(max(energy[i + STEP] - energy[i], 0.0) / STEP)
            for i in range(0, len(x) - STEP + 1, STEP)]
    quiet = SOUND * percentile(loud, 0.95)
    frames, periods = [], {}
    count = len(x) // FRAME
    sounding = 0
    for f in range(count):
        s = f * FRAME
        if math.sqrt(max(energy[s + FRAME] - energy[s], 0.0) / FRAME) <= quiet:
            continue
        sounding += 1
        strength, period = _pitch(x[s:s + FRAME])
        if strength >= VOICED:
            frames.append((strength, RATE / period, f))
            periods[f] = period
    pauses = [(b - a) * STEP / RATE for a, b in _runs(v <= quiet for v in loud)
              if a > 0 and b < len(loud) and (b - a) * STEP >= PAUSE_S * RATE]
    fast, fast_depth = _swing(loud, RATE / STEP, 1.0, 12.0, 0.1)
    coarse = [math.fsum(loud[i:i + 25]) / 25 for i in range(0, len(loud) - 24, 25)]
    slow, regular = _repeat(coarse, 4.0, SLOW_PER_MIN[0] / 60, SLOW_PER_MIN[1] / 60)
    out = dict(voiced_fraction=len(frames) / count, unvoiced_fraction=(sounding - len(frames)) / count,
               pause_count=len(pauses), pause_median_s=percentile(pauses, 0.5) if pauses else None,
               slow_cycles_per_min=slow and slow * 60, slow_regularity=regular,
               fast_cycles_hz=fast, fast_depth=fast_depth,
               pitch_median_hz=None, pitch_spread_st=None, jitter_pct=None, shimmer_pct=None,
               hnr_db=None, tilt_db_per_octave=None, f1_hz=None, f2_hz=None)
    if len(frames) < MIN_VOICED:
        return out
    runs = [_cycles(x, energy, a * FRAME, b * FRAME, lambda n: periods[n // FRAME])
            for a, b in _runs(f in periods for f in range(count)) if b - a > 1]
    # Pitch comes from cycles. A frame value leans towards the pulses early in the frame.
    pitches = [RATE / lag for run in runs for lag, _ in run]
    if not pitches:
        return out
    # Picked from a sorted list, so the choice does not depend on when a frame occurred.
    ranked = sorted(frames)
    detail = [ranked[i * (len(ranked) - 1) // (DETAIL - 1)] for i in range(DETAIL)] \
        if len(ranked) > DETAIL else ranked
    pairs = [p for p in (_formants(x[f * FRAME:(f + 1) * FRAME]) for _, _, f in detail) if p]
    out.update(
        pitch_median_hz=percentile(pitches, 0.5),
        pitch_spread_st=12 * math.log2(percentile(pitches, 0.95) / percentile(pitches, 0.05)),
        jitter_pct=_wobble(runs, 0, 1.3), shimmer_pct=_wobble(runs, 1, 1.6),
        hnr_db=percentile([10 * math.log10(r / (1 - r)) for r, _, _ in frames], 0.5),
        tilt_db_per_octave=percentile([_tilt(x[f * FRAME:(f + 1) * FRAME], hz) for _, hz, f in detail], 0.5),
        f1_hz=percentile([p[0] for p in pairs], 0.5) if pairs else None,
        f2_hz=percentile([p[1] for p in pairs], 0.5) if pairs else None)
    return out


def describe(x, task):
    """Raw descriptors and reasons for one 60 s window. For local use only, see contract.py."""
    if len(x) != WINDOW_S * RATE:
        return {}, ("window_length",)
    if sum(1 for v in x if abs(v) >= 0.999) > len(x) // 1000:
        return {}, ("clipped",)
    if math.sqrt(math.fsum(v * v for v in x) / len(x)) < FLOOR:
        return {}, ("silence",)
    out = measure(x)
    if task == "quiet_breathing" and out["voiced_fraction"] > 0.01:
        return {}, ("voice_present",)
    reasons = []
    if out["pitch_median_hz"] is None and task != "quiet_breathing":
        reasons.append("no_voicing")
    if out["slow_cycles_per_min"] is None:
        reasons.append("no_slow_cycle")
    if out["fast_cycles_hz"] is None and task != "quiet_breathing":
        reasons.append("no_fast_cycle")
    return out, tuple(reasons)
