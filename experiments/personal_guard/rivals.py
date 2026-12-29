"""The policies the guard has to beat, and the guard with one part changed at a time.

Every policy has window(start, raw), label(now, id, source, earliest, latest, bpm) and
`live`, which is true while it would change a reading. Offsets are limited to 10 BPM.
"""
from functools import lru_cache
from math import fsum
from pathlib import Path
from statistics import median
import sys

from guard import DAY, SPAN, Guard, vote

ROOT = Path(__file__).resolve().parents[2]
sys.path += [str(ROOT), str(ROOT / "experiments" / "drift")]
import arms  # noqa: E402  the drift trial's rules
from calibration import baseline  # noqa: E402  the pilot's fit, which the paused profile uses

CAP = Guard.CAP


def shrunk(days):
    """Offset from residuals by day: the mean daily median times D / (D + 1)."""
    offset = fsum(map(median, days.values())) / (len(days) + 1)
    return min(CAP, max(-CAP, offset))


class Frozen:
    """v0.4 alone."""
    live = False
    offset = 0.0

    def __init__(self):
        self.windows = {}

    def window(self, start, raw):
        self.windows[start // SPAN] = raw
        return raw if raw is None or not self.live else min(180, max(42, raw + self.offset))

    def label(self, now, id, source, earliest, latest, bpm):
        """Pair on the stated time alone, with no question about source, age or reuse."""
        index = (earliest + latest) / 2 // SPAN
        raw = self.windows.get(index)
        if raw is None:
            return "no window"
        self.learn(now, int(index * SPAN // DAY), raw, bpm)
        return "counted"

    def learn(self, now, day, raw, bpm):
        pass


class Online(Frozen):
    """No guard. The drift trial's `refit`, a shrunk median over the five latest labelled days."""

    def __init__(self):
        super().__init__()
        self.days = {}

    def learn(self, now, day, raw, bpm):
        self.days.setdefault(day, []).append(bpm - raw)
        self.days = {d: self.days[d] for d in sorted(self.days)[-5:]}
        middle = median(map(median, self.days.values()))
        self.offset = min(CAP, max(-CAP, middle * len(self.days) / (len(self.days) + 1)))
        self.live = True


class Fixed(Frozen):
    """Fit ten labels, show the result at once, go back when the last ten say it costs 1 BPM."""

    def __init__(self):
        super().__init__()
        self.fit, self.costs, self.done = [], [], False

    def learn(self, now, day, raw, bpm):
        if self.done:
            return
        if not self.live:
            self.fit.append((day, bpm - raw))
            if len(self.fit) == 10:
                self.offset = shrunk(by_day(self.fit))
                self.live = self.offset != 0
            return
        self.costs = (self.costs + [-vote(self.offset, raw, bpm) * abs(self.offset)])[-10:]
        if len(self.costs) == 10 and fsum(self.costs) > 10:
            self.live, self.done = False, True


class Strikes(Frozen):
    """The rule that qualified in the drift trial: three-day fit, then two strikes and out."""

    def __init__(self):
        super().__init__()
        self.fit, self.strikes, self.ready, self.fitted = [], 1.0, None, False

    def window(self, start, raw):
        day = start // DAY
        if self.fitted and day != self.ready:       # a label counts from the next day on
            self.ready = day
            self.live = self.strikes < 2 and self.offset != 0
        return super().window(start, raw)

    def learn(self, now, day, raw, bpm):
        if not self.fitted:
            self.fit.append((day, bpm - raw))
            days = by_day(self.fit)
            if len(self.fit) >= 10 and len(days) >= 3:
                self.offset, self.fitted, self.ready = shrunk(days), True, now // DAY
        elif self.live:
            self.strikes = max(0.0, self.strikes + arms.vote(raw + self.offset, raw, bpm))


def by_day(pairs):
    days = {}
    for day, residual in pairs:
        days.setdefault(day, []).append(residual)
    return days


class Profile(Frozen):
    """The paused app profile (calibration/personal.py at db59867), switched on once eligible.

    Its own rules for reuse are kept: one use per ID and per stated time, one label per window.
    """

    def __init__(self):
        super().__init__()
        self.train, self.test, self.used, self.cutoff = [], [], set(), None
        self.model, self.decision = None, "pending"

    def correct(self, raw):
        delta = self.model.offset + self.model.slope_adjustment * (raw - self.model.center)
        return min(180, max(40, raw + min(10, max(-10, delta))))

    def window(self, start, raw):
        self.windows[start // SPAN] = raw
        if raw is None or not self.live or start < self.cutoff * DAY:
            return raw
        return self.correct(raw)

    def label(self, now, id, source, earliest, latest, bpm):
        stamp = (earliest + latest) / 2
        index = stamp // SPAN
        keys = {("id", id), ("stamp", stamp)}
        if keys & self.used or not 30 <= bpm <= 240:
            return "copy"
        self.used |= keys
        raw = self.windows.get(index)
        if raw is None or ("window", index) in self.used:
            return "no window"
        if self.cutoff is not None and index * SPAN < self.cutoff * DAY:
            return "time"
        self.used.add(("window", index))
        day = int(index * SPAN // DAY)
        if self.cutoff is None:
            self.train.append((day, raw, bpm))
            if len(self.train) == 10:
                self.cutoff = int(max(self.windows) * SPAN // DAY) + 1
                rows = [baseline.Window("p", d, i, r, b) for i, (d, r, b) in enumerate(sorted(self.train))]
                self.model = baseline.fit(rows, participant="p", first_test_day=self.cutoff, minutes=5)
        else:
            self.test.append((index, day, raw, bpm))
            self.test.sort()
            if self.decision != "rollback":
                self.evaluate()
        return "counted"

    def scores(self, rows):
        """Mean absolute error and errors of 10 BPM or more for raw, bias, median and corrected."""
        out = []
        for predict in (lambda r: r, lambda r: r + self.model.offset, lambda r: self.model.constant, self.correct):
            errors = [abs(predict(raw) - bpm) for *_, raw, bpm in rows]
            out.append((fsum(errors) / len(errors), sum(e >= 10 for e in errors)))
        return out

    def wins(self, rows):
        *others, (mine, large) = self.scores(rows)
        return all(mine + 1 <= mae and large <= n for mae, n in others)

    def evaluate(self):
        days = {}
        for row in self.test:
            days.setdefault(row[1], []).append(row)
        if self.decision == "pending":
            if len(self.test) < 20 or sum(len(rows) >= 5 for rows in days.values()) < 3:
                return
            scores = [self.scores(rows) for rows in days.values()]
            if self.wins(self.test) and all(s[3][0] <= s[0][0] for s in scores):
                self.decision, self.live = "eligible", True
                return
        else:
            raw, *_, mine = self.scores(self.test[-10:])
            if self.wins(self.test) and mine[0] <= raw[0] and mine[1] <= raw[1]:
                return
        self.decision, self.live = "rollback", False


@lru_cache(None)
def rank_sums(ranks):
    """How many of the sign patterns of these ranks give each sum of positive ranks."""
    counts = {0: 1}
    for r in ranks:
        new = dict(counts)
        for total, n in counts.items():
            new[total + r] = new.get(total + r, 0) + n
        counts = new
    return counts


def signed_rank(values):
    """Exact one-sided Wilcoxon test: the chance of a positive rank sum this large if signs are fair.

    Zeros are dropped and ties share their average rank. Ranks are doubled to stay whole.
    """
    values = [v for v in values if v]
    sizes = sorted(map(abs, values))
    ranks = [2 * sizes.index(abs(v)) + sizes.count(abs(v)) + 1 for v in values]
    got = sum(r for r, v in zip(ranks, values) if v > 0)
    return sum(n for total, n in rank_sums(tuple(sorted(ranks))).items() if total >= got) / 2 ** len(values)


# The guard with one part changed.

class Recent(Guard):
    """Keeps the last ten votes for rules that look at a window of labels."""

    def _forget(self, state, reason=""):
        super()._forget(state, reason)
        self.recent, self.looks = [], 0

    def _lapse(self, today):
        super()._lapse(today)
        self.recent, self.looks = [], 0

    def _turned(self, v):
        self.recent = (self.recent + [v])[-10:]
        return self.worse()


class Wilcoxon(Recent):
    """Signed-rank tests. Three looks after 10, 20 and 30 days share 5%, then the last ten labels at 5%.

    Votes of plus or minus one tie, so among those this is a sign test.
    """

    def _proven(self):
        closed = [fsum(v) / len(v) for d, v in sorted(self.days.items()) if (d + 1) * DAY + self.LATE <= self.now]
        size = 10 * (self.looks + 1)
        if len(closed) < size:
            return False
        self.looks += 1
        if signed_rank(closed[:size]) <= .05 / 3:
            return True
        if self.looks == 3:
            self._freeze("not proven")
        return False

    def worse(self):
        return len(self.recent) >= 5 and signed_rank([-v for v in self.recent]) <= .05


class Threshold(Recent):
    """The fixed threshold in place of the CUSUM: the last ten labels cost 1 BPM on average."""

    def worse(self):
        return len(self.recent) == 10 and -fsum(self.recent) * abs(self.offset) > 10


class NoGates(Guard):
    """Accepts every label whose stated time falls in a recorded window, as often as it comes."""

    def _admit(self, now, id, source, earliest, latest, bpm):
        return self.windows.get((earliest + latest) / 2 // SPAN, "no window")


class NoShadow(Guard):
    """Shows the offset as soon as it is fixed."""

    def _fix(self):
        super()._fix()
        if self.state == "shadow":
            self.state = "active"


class NoRange(Guard):
    """Applies the offset to every reading."""
    MARGIN = 1000


class NoLease(Guard):
    """Never expires without labels."""
    LEASE = 1e9


class NoMismatch(Guard):
    """Counts labels however far they are from the camera."""
    MISS = 1000


class Retry(Guard):
    """Collects and tests again by itself after a rollback."""

    def _freeze(self, reason):
        now = self.now
        super()._freeze(reason)
        if reason != "nothing to correct":
            self.state, self.since, self.now = "collect", now, now


MAIN = {"frozen v0.4": Frozen, "online": Online, "fixed": Fixed, "strikes": Strikes, "profile": Profile,
        "guard, wilcoxon": Wilcoxon, "guard": Guard}
PARTS = {"no gates": NoGates, "no shadow": NoShadow, "no range": NoRange, "no lease": NoLease,
         "no mismatch": NoMismatch, "threshold": Threshold, "retry": Retry}
POLICIES = {**MAIN, **PARTS}
