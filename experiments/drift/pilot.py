"""How often the pilot's advance rule would pass, and what a persistence check needs.

The rule is the one in docs/calibration-pilot.md, applied to days 4 to 10.
"""
from collections import defaultdict
from functools import lru_cache
from math import factorial
from statistics import mean, median

import arms
from worlds import Settings, person, simulate

DAYS = range(4, 11)
# No missing windows, which is the rule's best case.
COMPLETE = Settings(abstain=0.0, reject=0.0)
PILOT_WORLDS = ("persistent", "fades", "daily", "state_bias", "compressed")
CASES = {"ridge first": (arms.ridge, arms.first, 10), "ridge spread": (arms.ridge, arms.spread, 10),
         "ridge first 60": (arms.ridge, arms.first, 60), "robust first": (arms.robust, arms.first, 10),
         "shrunk spread": (arms.shrunk, arms.spread, 10)}


@lru_cache(None)
def resamples(n):
    """Every way to redraw n dates with replacement, with its probability."""
    def counts(left, slots):
        if slots == 1:
            yield (left,)
            return
        for k in range(left + 1):
            for rest in counts(left - k, slots - 1):
                yield (k,) + rest
    out = []
    for c in counts(n, n):
        ways = factorial(n)
        for k in c:
            ways //= factorial(k)
        out.append((c, ways / n ** n))
    return out


def exceeds(values, limit):
    """Is the 95% interval of the mean over resampled dates above the limit?

    Sums the exact probability of every resample instead of 10,000 draws.
    """
    if min(values) > limit:
        return True
    n = len(values)
    return sum(p for counts, p in resamples(n)
               if sum(c * v for c, v in zip(counts, values)) <= limit * n) < 0.025


def gains(later, correct, constant):
    """Per date error of raw POS and of the constant minus that of the arm.

    Returns absolute gains over (raw, constant), change gains over the same
    two, and whether coverage and pulse variation meet the pilot's minimum.
    """
    scheduled = [w for w in later if w.role == "score" and w.day in DAYS]
    seen = {(w.day, w.slot): w for w in scheduled if w.pos is not None and w.reference is not None}
    absolute, change, moved = defaultdict(list), defaultdict(list), set()
    for (day, slot), w in seen.items():
        absolute[day].append([abs(p - w.reference) for p in (w.pos, constant, correct(w.pos))])
        after = seen.get((day, slot + 2)) if slot < 2 else None
        if after:
            true = after.reference - w.reference
            change[day].append([abs(p - true) for p in (
                after.pos - w.pos, 0.0, correct(after.pos) - correct(w.pos))])
            if abs(true) >= 5:
                moved.add(day)
    enough = (sum(w.reference is not None for w in scheduled) >= 0.9 * len(scheduled)
              and sum(map(len, change.values())) >= 0.8 * len(scheduled) / 2
              and len(change) >= 6 and len(moved) >= 4)
    return [[mean(row[control] for row in days[d]) - mean(row[2] for row in days[d]) for d in sorted(days)]
            for days in (absolute, change) for control in (0, 1)], enough


def clear(values):
    """At least 1 BPM better on average with the lower bound above zero."""
    return mean(values) >= 1 and exceeds(values, 0)


def advance(series, enough):
    """The locked rule asks for a clear gain on both metrics over both controls."""
    return enough and all(map(clear, series))


def revised(series, enough):
    """Same, but change only has to be no more than 1 BPM worse than raw POS."""
    over_raw, over_constant, change_raw, change_constant = series
    return (enough and all(map(clear, (over_raw, over_constant, change_constant)))
            and exceeds(change_raw, -1))


def rates(job):
    """Pass counts and mean gains for one world."""
    world, outliers, seed, start, stop = job
    out = {name: [0, 0, 0.0, 0.0] for name in CASES}
    for index in range(start, stop):
        history, later = simulate(person(seed, index), world, COMPLETE._replace(outliers=outliers))
        for name, (fit, choose, count) in CASES.items():
            constant = arms.pilot_model(arms.first(history, count)).constant
            series, enough = gains(later, fit(choose(history, count)), constant)
            row = out[name]
            row[0] += advance(series, enough)
            row[1] += revised(series, enough)
            row[2] += mean(series[0])
            row[3] += mean(series[2])
    return world, outliers, stop - start, out


def persistence(people):
    """Cross-day product over mean square of daily median residuals, days 3+ apart.

    This is the best multiplier for a correction measured on one day. Below
    one half, applying the full correction later is worse than doing nothing.
    """
    top = bottom = 0.0
    for days in people:
        for i, a in enumerate(days):
            for b in days[i + 3:]:
                top += a * b
                bottom += (a * a + b * b) / 2
    return top / bottom


def persistence_days(job):
    """Daily median residuals over the pilot's ten dates for each person."""
    world, seed, start, stop = job
    out = []
    for index in range(start, stop):
        history, later = simulate(person(seed, index), world)
        rows = [w for w in arms.usable(history + later) if w.day <= 10 and w.role != "audit"]
        out.append(arms.by_day(rows))
    return world, out
