"""Place Watch heart-rate readings in Mac capture windows, or say why not.

Every reading gets an earliest and a latest possible time from one fact: a message
arrives after it was sent. Network delays are never assumed equal, and heart rates are
never used for alignment. All times are seconds.
"""
import bisect
import collections
import math
import time

DRIFT = 500e-6  # largest rate difference between two clocks (RFC 5905 MAXFREQ)
SLEW = 0.006    # fastest gradual wall-clock correction, XNU adjtime 5 ms/s plus 500 ppm
TICK = 0.003    # three times cut to whole milliseconds, one pair read up to 1 ms apart
SLEPT = 0.05    # Mac uptime falls behind continuous time by more than this only in sleep
APART = 0.5     # two different heart-rate readings are never this close together

Reading = collections.namedtuple("Reading", "stamp bpm noted_wall noted")
Placed = collections.namedtuple("Placed", "run number bpm earliest latest")
Window = collections.namedtuple("Window", "status readings")
REPEAT = "repeat"


def mac_now():
    """Read uptime and continuous time on macOS within 1 ms of each other.

    Uptime is macOS host time and stops in sleep. Avoid time.monotonic(), which before
    Python 3.10 starts from zero in every process.
    """
    while True:
        uptime = time.clock_gettime(time.CLOCK_UPTIME_RAW)
        continuous = time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        if time.clock_gettime(time.CLOCK_UPTIME_RAW) - uptime < .001:
            return uptime, continuous


class Ceiling:
    """The lowest of many bounds on a value that moves by at most DRIFT per second."""

    def __init__(self, bounds):
        points = sorted(bounds)
        self.when, self.best = [when for when, _ in points], [bound for _, bound in points]
        # Each bound also limits its neighbours, loosened by the time between them.
        ahead = [(i, i - 1) for i in range(1, len(points))]
        for i, j in ahead + [(j, i) for i, j in reversed(ahead)]:
            self.best[i] = min(self.best[i], self._from(j, self.when[i]))

    def _from(self, i, when):
        return self.best[i] + DRIFT * abs(when - self.when[i])

    def at(self, when):
        i = bisect.bisect(self.when, when)
        return min((self._from(j, when) for j in (i - 1, i) if 0 <= j < len(self.when)),
                   default=math.inf)


class Run:
    """Evidence from one launch of the Watch app, which owns one elapsed clock."""

    def __init__(self):
        self.readings = {}      # number -> Reading
        self.pairs = set()      # (elapsed, wall) read together on the Watch
        self.lower = []         # (elapsed, least possible Mac time minus elapsed time)
        self.upper = []         # (elapsed, greatest possible Mac time minus elapsed time)
        self.conflict = False   # one number or one measurement arrived with two values

    def settle(self):
        """Index the offset bounds received so far, before a round of matching."""
        self.greatest = Ceiling(self.upper)
        self.least = Ceiling((e, -bound) for e, bound in self.lower)

    def contradicts(self):
        """True when no single pair of clocks could have produced this evidence."""
        return self.conflict or any(low > self.greatest.at(e) for e, low in self.lower)

    def measured(self):
        """Bound when each reading was measured, on the Watch's elapsed clock.

        Return ({number: (earliest, latest), REPEAT or None}, [spans of late readings]).
        HealthKit should hand readings over in the order they were measured. One that fits
        only if that order is ignored is late, and casts doubt on wherever it does fit.
        """
        pairs = sorted(self.pairs)
        spans, late, seen, after, previous = {}, [], set(), -math.inf, None
        for number in sorted(self.readings):
            reading = self.readings[number]
            span = _fit(pairs, reading, after)
            if span is None:
                spans[number] = REPEAT if (reading.stamp, reading.bpm) in seen else None
                stray = _fit(pairs, reading, -math.inf)
                if spans[number] is None and stray:
                    late.append(stray)
            elif previous and previous[0].stamp == reading.stamp and all(
                    abs(a - b) < APART for a, b in zip(previous[1], span)):
                self.conflict |= previous[0].bpm != reading.bpm
                spans[number] = REPEAT
            else:
                spans[number] = span
                after, previous = span[0], (reading, span)
            seen.add((reading.stamp, reading.bpm))
        return spans, late

    def on_mac(self, earliest, latest):
        """Carry an elapsed span to the Mac clock that keeps counting in sleep."""
        return earliest - self.least.at(earliest), latest + self.greatest.at(latest)


def _fit(pairs, reading, after):
    """Bound a reading by its wall-clock stamp, or return None if no time explains it.

    The Watch wall clock can step. Neighbouring clock pairs limit what it showed between
    them, so a reading belongs only to a gap whose wall times can include its stamp.
    """
    fits = []
    for i in range(max(1, bisect.bisect_left(pairs, (after,))), len(pairs)):
        if pairs[i][0] > reading.noted:
            break
        for low, high in _offsets(pairs[i - 1], pairs[i]):
            earliest = max(after, pairs[i - 1][0] - TICK, reading.stamp - high)
            latest = min(pairs[i][0] + TICK, reading.stamp - low)
            if earliest <= latest:
                fits.append((earliest, latest))
    return (min(fits)[0], max(latest for _, latest in fits)) if fits else None


def _offsets(before, after):
    """Ranges of wall minus elapsed time possible between two neighbouring clock pairs."""
    (e0, w0), (e1, w1) = before, after
    low, high = sorted((w0 - e0, w1 - e1))
    gradual = TICK + SLEW * (e1 - e0)
    if high - low <= gradual:
        slack = TICK + DRIFT * (e1 - e0)
        return [(low - slack, high + slack)]
    # Too fast for a gradual correction, so the clock stepped from one value to the other.
    return [(offset - gradual, offset + gradual) for offset in (low, high)]


class Matcher:
    """Collect clock evidence in any order, then label windows as often as needed.

    "ok" means the listed readings are exactly those measured in the window, and stays so
    unless a reading turns up out of order. Otherwise the list is empty and the status says why:
      waiting  later lines may settle it
      unsure   a reading could fall on either side of an edge, or arrived out of order
      gap      the Mac slept, or its two clocks were not logged, during the window
      broken   the Watch evidence contradicts itself
    """

    def __init__(self):
        self.runs = collections.defaultdict(Run)
        self.mac = []

    def mac_clocks(self, uptime, continuous):
        """Log both Mac clocks, read together, at least once a second while capturing."""
        _finite(uptime, continuous)
        if self.mac and (uptime < self.mac[-1][0] or continuous < self.mac[-1][1]):
            raise ValueError("Mac clocks went backwards")
        self.mac.append((uptime, continuous))

    def watch_clocks(self, run, elapsed, wall):
        """Record both Watch clocks, read together. Send one pair when the app opens."""
        _finite(elapsed, wall)
        self.runs[run].pairs.add((elapsed, wall))

    def to_mac(self, run, sent, received):
        """A line left the Watch at `sent` elapsed and reached the Mac at `received`."""
        _finite(sent, received)
        self.runs[run].upper.append((sent, received - sent + TICK))

    def to_watch(self, run, sent, received):
        """A line left the Mac at `sent` and reached the Watch at `received` elapsed."""
        _finite(sent, received)
        self.runs[run].lower.append((received, sent - received - TICK))

    def reading(self, run, number, stamp, bpm, noted_wall, noted, received):
        """Record a numbered reading with the Watch clocks from when the app got it."""
        _finite(stamp, bpm, noted_wall, noted, received)
        entry = Reading(stamp, bpm, noted_wall, noted)
        if self.runs[run].readings.setdefault(number, entry) != entry:
            self.runs[run].conflict = True
        self.watch_clocks(run, noted, noted_wall)
        self.to_mac(run, noted, received)

    def match(self, windows):
        """Label each (start, end) window given on Mac uptime. The end is exclusive."""
        runs = [self._place(name, run) for name, run in self.runs.items()]
        return [self._label(start, end, runs) for start, end in windows]

    def _place(self, name, run):
        run.settle()
        spans, late = run.measured()
        if run.contradicts():
            return None
        return {number: span if span in (None, REPEAT) else
                Placed(name, number, run.readings[number].bpm, *run.on_mac(*span))
                for number, span in spans.items()}, [run.on_mac(*span) for span in late]

    def _edges(self, start, end):
        """Bound both window edges on the clock that counts sleep."""
        first = bisect.bisect_right(self.mac, (start, math.inf)) - 1
        last = bisect.bisect_left(self.mac, (end,))
        if last == len(self.mac):
            return "waiting"
        behind = [continuous - uptime for uptime, continuous in self.mac[max(first, 0):last + 1]]
        if first < 0 or max(behind) - min(behind) > SLEPT:
            return "gap"
        return [(edge + min(behind) - TICK, edge + max(behind) + TICK) for edge in (start, end)]

    def _label(self, start, end, runs):
        edges = self._edges(start, end)
        if isinstance(edges, str):
            return Window(edges, [])
        opens, closes = edges
        for placed, late in filter(None, runs):
            known = [p for p in placed.values() if isinstance(p, Placed)]
            first = max((p.number for p in known if p.latest < opens[0]), default=None)
            if first is None:
                continue
            last = min((p.number for p in known
                        if p.number > first and p.earliest >= closes[1]), default=None)
            if last is None:
                continue
            if any(number not in placed for number in range(first + 1, last)):
                return Window("waiting", [])
            between = [placed[number] for number in range(first + 1, last)
                       if placed[number] != REPEAT]
            if (any(p is None or p.earliest < opens[1] or p.latest >= closes[0] for p in between)
                    or any(latest >= opens[0] and earliest < closes[1] for earliest, latest in late)):
                return Window("unsure", [])
            return Window("ok", between)
        return Window("broken" if None in runs else "waiting", [])


def _finite(*values):
    if not all(map(math.isfinite, values)):
        raise ValueError("Times and heart rates must be finite")
