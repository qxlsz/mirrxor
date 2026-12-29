"""Personal corrections of POS, how they are watched, and deliberate cheats.

An arm maps (history, later) to one prediction per later window. `history`
holds labelled calibration windows. In `later` a reference is present only on
a scheduled audit window and may be used from the next day on.
"""
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))
from calibration import baseline  # noqa: E402  the pilot's own fit


def residuals(windows):
    return [w.reference - w.pos for w in windows]


def usable(windows):
    return [w for w in windows if w.pos is not None and w.reference is not None]


def by_day(windows):
    """Median residual of each labelled day."""
    days = defaultdict(list)
    for w in windows:
        days[w.day].append(w.reference - w.pos)
    return [median(days[d]) for d in sorted(days)]


# Which calibration windows are used. None means the budget is unavailable.

def first(history, count=10):
    """The pilot's rule: the earliest usable windows, so ten come from day 1."""
    labels = usable(history)[:count]
    return labels if len(labels) == count else None


def spread(history, count=10):
    """The same number of windows, dealt over days 1 to 3 and both states."""
    cells = [[w for w in usable(history) if (w.day, w.state) == cell] for cell in (
        (1, "rest"), (2, "active"), (3, "rest"), (1, "active"), (2, "rest"), (3, "active"))]
    labels = []
    while len(labels) < count and any(cells):
        for cell in cells:
            if cell and len(labels) < count:
                labels.append(cell.pop(0))
    return sorted(labels) if len(labels) == count else None


# Fits. Each returns a function from POS to a corrected rate.

def add(offset):
    return lambda pos: pos + offset


def naive(labels):
    return add(mean(residuals(labels)))


def robust(labels):
    return add(median(residuals(labels)))


def shrunk(labels):
    """Trust D labelled days by D / (D + 1), so one day counts for half."""
    days = by_day(labels)
    return add(mean(days) * len(days) / (len(days) + 1))


def scaled(factor):
    """A fixed share of the average daily bias, however many days it rests on."""
    return lambda labels: add(factor * mean(by_day(labels)))


def by_windows(labels):
    """Shrinkage that wrongly counts windows of one day as independent."""
    r = residuals(labels)
    center = mean(r)
    noise = sum((v - center) ** 2 for v in r) / (len(r) - 1) / len(r)
    return add(center * max(0.0, 1 - noise / center ** 2) if center else 0.0)


def pilot_model(labels):
    return baseline.fit([baseline.Window("p", w.day, w.slot, w.pos, w.reference) for w in labels],
                        participant="p", first_test_day=4, minutes=len(labels) // 2)


def ridge(labels):
    model = pilot_model(labels)
    return lambda pos: model.predict("p", 4, pos)


def constant(labels):
    value = pilot_model(labels).constant
    return lambda pos: value


def vote(corrected, pos, reference):
    """Share of the correction that moved away from the reference, -1 to 1."""
    size = abs(corrected - pos)
    return (abs(corrected - reference) - abs(pos - reference)) / size if size else 0.0


def follow(correct, later, watch):
    """Apply a correction, or raw POS once the audit labels turn against it.

    A correction starts on probation with one strike. Votes add up, never
    below zero. Two strikes bring raw POS back from the next day on.
    """
    out, strikes, live, day = [], 1.0, True, None
    for w in later:
        if w.day != day:
            day, live = w.day, live and strikes < 2
        out.append(None if w.pos is None else correct(w.pos) if live else w.pos)
        if watch and live and w.pos is not None and w.reference is not None:
            strikes = max(0.0, strikes + vote(correct(w.pos), w.pos, w.reference))
    return out


def arm(fit, choose=first, count=10, watch=False):
    def predict(history, later):
        labels = choose(history, count)
        return follow(fit(labels) if labels else add(0.0), later, watch)
    return predict


def refit(watch):
    """Refit the shrunk offset on the five latest labelled days instead."""
    def predict(history, later):
        labels = spread(history)
        days = by_day(labels) if labels else []
        out, strikes, live, day, offset = [], 1.0, True, None, 0.0
        for w in later:
            if w.day != day:
                day, live, recent = w.day, live and strikes < 2, days[-5:]
                offset = median(recent) * len(recent) / (len(recent) + 1) if live and recent else 0.0
            out.append(None if w.pos is None else w.pos + offset)
            if w.pos is not None and w.reference is not None:
                days.append(w.reference - w.pos)
                if watch:
                    strikes = max(0.0, strikes + vote(w.pos + offset, w.pos, w.reference))
        return out
    return predict


# Positive controls. Each uses something a deployed correction cannot have.

def same_day(history, later):
    """Correct each day with that day's own audit label."""
    labels = {w.day: w.reference - w.pos for w in usable(later)}
    return [None if w.pos is None else w.pos + labels.get(w.day, 0.0) for w in later]


def future(history, later):
    """Correct every day with the median over all later audit labels."""
    offset = median(residuals(usable(later)) or [0.0])
    return [None if w.pos is None else w.pos + offset for w in later]


def whole_period(history, later):
    """Centre POS over all later days, including days not yet recorded."""
    usual = median(w.reference for w in spread(history) or usable(history))
    offset = usual - median(w.pos for w in later if w.pos is not None)
    return [None if w.pos is None else w.pos + offset for w in later]


def state_tag(history, later):
    """Ignore POS and answer with the person's usual rate for the tagged state."""
    usual = {s: median(w.reference for w in usable(history) if w.state == s) for s in ("rest", "active")}
    return [None if w.pos is None else usual[w.state] for w in later]


FITS = {"median": constant, "ridge": ridge, "naive": naive, "robust": robust,
        "by_windows": by_windows, "shrunk": shrunk}
LAYOUTS = {"first": first, "spread": spread}
CHEATS = {"cheat same day": same_day, "cheat future": future, "cheat state tag": state_tag,
          "cheat whole period": whole_period}


def lookup(name):
    """Build an arm from its name, "FIT LAYOUT [COUNT] [+ rollback]".

    FIT is a key of FITS or a fixed share such as x0.4.
    """
    if name in CHEATS:
        return CHEATS[name]
    base, _, option = name.partition(" + ")
    if option not in ("", "rollback"):
        raise ValueError("unknown option")
    if base == "raw":
        return lambda history, later: [w.pos for w in later]
    if base == "refit":
        return refit(bool(option))
    fit, layout, *count = base.split()
    fitted = scaled(float(fit[1:])) if fit.startswith("x") else FITS[fit]
    return arm(fitted, LAYOUTS[layout], int(count[0]) if count else 10, bool(option))
