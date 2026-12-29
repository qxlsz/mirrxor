"""Does a perfectly dated Watch reading describe the 20 s webcam window it falls in?

Every clock here is exact and shared, so no error comes from a clock. The pulse is known at
every moment. A reading is its average over the stretch the Watch looked at, called the
reading's support. A window's true label is its average over the window. Times are seconds,
rates are BPM.
"""
import bisect
import cmath
import collections
import math

WINDOW = 20       # Length of a webcam window
TOLERANCE = 2.0   # The calibration pilot calls a smaller change flat
MAX_LAG = 1.6     # The live rule's limit between a reading and the end of its window
MAX_GAP = 35      # Lets one background reading every 30 s through
BACK, AHEAD = 20, 5  # Longest look back and look ahead that the published wording allows

Support = collections.namedtuple("Support", "name back ahead")
ALLOWED = (Support("the instant", 0, 0), Support("5 s before", 5, 0), Support("8 s before", 8, 0),
           Support("20 s before", 20, 0), Support("5 s after", 0, 5))
BEYOND = (Support("30 s before", 30, 0), Support("5 s, dated 40 s late", 45, -40))
Answer = collections.namedtuple("Answer", "status label low high")


# The pulse. Each history is a rate and the running area under it, so averages are exact.

class Pulse:
    def __init__(self, rate, area):
        self.rate, self.area = rate, area

    def mean(self, start, end):
        if start == end:
            return self.rate(start)
        return (self.area(end) - self.area(start)) / (end - start)


def ramp(bpm, slope, seconds):
    """Hold, change steadily from time 0 for some seconds, then hold."""
    def area(t):
        x = min(max(t, 0), seconds)
        return bpm * t + slope * (x * x / 2 + seconds * max(t - seconds, 0))
    return Pulse(lambda t: bpm + slope * min(max(t, 0), seconds), area)


def stairs(bpm, steps):
    """Sudden changes, given as (time, size) pairs."""
    return Pulse(lambda t: bpm + sum(size for at, size in steps if t >= at),
                 lambda t: bpm * t + sum(size * max(t - at, 0) for at, size in steps))


def recovery(bpm, extra, tau):
    """Hold above rest until time 0, then fall back exponentially."""
    return Pulse(lambda t: bpm + extra * (math.exp(-t / tau) if t > 0 else 1),
                 lambda t: bpm * t + extra * (tau * (1 - math.exp(-t / tau)) if t > 0 else t))


def breathing(bpm, swing, period, phase=0):
    """Steady on average, faster while breathing in and slower while breathing out."""
    turn = 2 * math.pi / period
    return Pulse(lambda t: bpm + swing * math.sin(turn * t + phase),
                 lambda t: bpm * t - swing / turn * math.cos(turn * t + phase))


def smoothed(pulse, seconds, steps=2000):
    """The history whose rate at each moment is `pulse` averaged over the seconds before it."""
    class Smoothed(Pulse):
        def mean(self, start, end):
            if start == end:
                return self.rate(start)
            width = (end - start) / steps
            return math.fsum(self.rate(start + (i + .5) * width) for i in range(steps)) / steps
    return Smoothed(lambda t: pulse.mean(t - seconds, t), None)


def spectral(pulse, start, end):
    """BPM of the strongest peak in a noise-free pulse wave, found as mirror.py `power` does."""
    count = 30 * (end - start)
    beats = [pulse.area(start + i / 30) / 60 for i in range(count)]
    wave = [math.cos(2 * math.pi * (b - beats[0])) for b in beats]
    middle = math.fsum(wave) / count
    wave = [(x - middle) * (.5 - .5 * math.cos(2 * math.pi * i / (count - 1)))
            for i, x in enumerate(wave)]

    def power(bpm):
        turn, total = cmath.exp(-2j * math.pi * bpm / 1800), 0
        for x in reversed(wave):  # Horner's rule for the sum of x[i] * turn**i
            total = total * turn + x
        return abs(total)
    return max(range(42, 181), key=power)


def camera(pulse, end):
    return spectral(pulse, end - WINDOW, end)


# The Watch.

class Readings:
    """Dated values, indexed so that the average over any stretch is cheap."""

    def __init__(self, pairs):
        self.dates, self.values = map(list, zip(*sorted(pairs)))
        self.held, self.following, self.known = [0.0], [0.0], {}
        for i in range(1, len(self.dates)):
            gap = self.dates[i] - self.dates[i - 1]
            self.held.append(self.held[-1] + gap * self.values[i - 1])
            self.following.append(self.following[-1] + gap * self.values[i])

    def area(self, t, following=False):
        """Area up to `t` when each moment takes the last reading before it, or the next one."""
        if (t, following) not in self.known:
            i = bisect.bisect_right(self.dates, t) - 1
            past, areas = t - self.dates[i], self.following if following else self.held
            self.known[t, following] = areas[i] + (past * self.values[i + following] if past else 0)
        return self.known[t, following]

    def between(self, start, end):
        return self.values[bisect.bisect_left(self.dates, start):bisect.bisect_left(self.dates, end)]


def read(pulse, support, dates, error=lambda: 0):
    """What a Watch with this support reports at these dates."""
    return Readings((date, pulse.mean(date - support.back, date + support.ahead) + error())
                    for date in dates)


# Ways to label a window that ends at `end`. None means no label.

def live(readings, ends):
    """The app's rule. A reading goes to the first window ending within 1.6 s after it."""
    labels = {}
    for date, value in zip(readings.dates, readings.values):
        i = bisect.bisect_right(ends, date)
        if i < len(ends) and ends[i] - date <= MAX_LAG:
            labels.setdefault(ends[i], value)
    return labels


def nearest(readings, end):
    """The reading nearest the middle of the window, if there is one inside."""
    middle = end - WINDOW / 2
    i = bisect.bisect_left(readings.dates, middle)
    distance, value = min((abs(date - middle), value) for date, value in zip(
        readings.dates[max(i - 1, 0):i + 1], readings.values[max(i - 1, 0):i + 1]))
    return value if distance <= WINDOW / 2 else None


def inside(readings, end, delay=0, spread=math.inf):
    """The mean of the readings dated in the window, or in the window moved by a known delay.

    `spread` refuses a window whose own readings differ by more than this.
    """
    values = readings.between(end - WINDOW + delay, end + delay)
    if not values or max(values) - min(values) > spread:
        return None
    return math.fsum(values) / len(values)


def interval(readings, end, back=BACK, ahead=AHEAD):
    """Average over the window at every delay the sources allow. Label it only if all agree.

    The last reading at least `ahead` before a moment describes nothing after that moment. The
    first reading at least `back` after it describes nothing before it. So while the pulse only
    rises, the earliest average cannot exceed the true mean and the latest cannot fall below it.
    While it only falls, the reverse holds. Either way the range holds the true mean, whatever
    weights the Watch uses. The averages in between are there to notice a pulse that turned
    around, but nothing is promised then.
    """
    start, dates = end - WINDOW, readings.dates
    first = bisect.bisect_right(dates, start - ahead) - 1
    last = bisect.bisect_left(dates, end + back)
    if first < 0 or last == len(dates):
        return Answer("waiting", None, None, None)
    if max(b - a for a, b in zip(dates[first:last], dates[first + 1:last + 1])) > MAX_GAP:
        return Answer("gap", None, None, None)
    areas = [readings.area(start + delay) for delay in range(-ahead, back + WINDOW + 1)]
    averages = [(b - a) / WINDOW for a, b in zip(areas, areas[WINDOW:])]
    averages.append((readings.area(end + back, True) - readings.area(start + back, True)) / WINDOW)
    low, high = min(averages), max(averages)
    if (high - low) / 2 > TOLERANCE:
        return Answer("changing", None, low, high)
    return Answer("ok", (low + high) / 2, low, high)


def twins(support, pulse, dates):
    """Two histories with the same readings at the same dates.

    One Watch has the given support. The other reads the instant, from a pulse that already
    moves the way the first Watch's average does.
    """
    instant = smoothed(pulse, support.back)
    return ((pulse, read(pulse, support, dates)),
            (instant, read(instant, Support("the instant", 0, 0), dates)))
