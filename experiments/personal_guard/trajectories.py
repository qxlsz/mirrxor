"""Sixty invented days of MacBook readings and Watch labels, with one fault per scenario.

A person's random draws are shared by every scenario. Until its fault begins, a scenario
is therefore identical to `clean`, and any difference afterwards comes from the fault.
No person, device or recording is involved.
"""
from math import exp, log, sqrt
import random
from typing import NamedTuple, Tuple

from guard import DAY, SPAN

DAYS, CHANGE, BURST, SILENT, REPEATS = 60, 31, 5, 14, 4
SCENARIOS = {
    "clean": "the bias never changes",
    "clock": "from day 31 the Watch clock is 1 to 5 minutes off, and nothing shows it",
    "watch offset": "from day 31 the Watch reads 5 to 10 BPM too high or too low",
    "external": "days 31 to 35 add four labels a day from someone else's sensor",
    "reuse": "days 31 to 35 add four copies a day of one earlier measurement",
    "early bursts": "days 2 to 6 add both kinds while the offset is being fitted",
    "silence": "from day 31 the setup is new, and no label arrives for 14 days",
    "exercise": "from day 31 half the readings follow exercise and have their own bias",
    "swap": "from day 31 another person uses the Mac and the Watch",
    "new setup": "from day 31 the same person has a new bias",
    "fades": "the bias keeps 90% of itself each day and drifts to a new value",
    "daily": "every day has a new bias",
    "wrong Watch": "the Watch reads 5 to 10 BPM off from day 1",
}


class Settings(NamedTuple):
    bias_sd: float = 4.0        # BPM between people, setups and kinds of activity
    misses: float = 0.05        # readings where v0.4 follows something other than the pulse
    watch_sd: float = 2.0       # BPM, error of an ordinary Watch label
    labels: Tuple[int, int] = (1, 5)    # fewest and most on a labelled day
    labelled: float = 1.0       # share of days with any label
    unproven: float = 0.1       # good labels whose source or time cannot be shown
    leak: float = 0.2           # bad labels that look flawless


class Event(NamedTuple):
    """A window that has just ended, or a label that has just arrived."""
    time: float
    kind: str                   # "window" or "label"
    data: tuple                 # what a policy is given
    truth: float = 0.0          # for scoring only


class Slot(NamedTuple):
    """The draws of one accepted window and of the label it may get."""
    start: int
    since: float                # seconds since activity ended, or None at rest
    noise: Tuple[float, ...]    # wander now, wander elsewhere, reading, miss, label, label miss
    chance: Tuple[float, ...]   # miss, label miss, order, delay, late, proof


def person(seed, index):
    """Every random number one invented person needs, drawn in a fixed order."""
    rng = random.Random("%d/%d" % (seed, index))
    gauss, uniform = rng.gauss, rng.random
    fixed = dict(biases=[gauss(0, 1) for _ in range(3)], levels=[min(95.0, max(50.0, gauss(68, 8))) for _ in range(3)],
                 watch=uniform(), clock=uniform(), active=uniform(), rush=uniform())
    days = []
    for day in range(1, DAYS + 1):
        shift, rise, sport, fresh, labelled, count = (
            gauss(0, 3), 8 + 12 * uniform(), 40 + 40 * uniform(), gauss(0, 1), uniform(), uniform())
        slots, abstained = [], []
        for block, (hour, span) in enumerate(((9, 4), (14, 6))):    # at rest, then after activity
            begin = day * DAY + SPAN * int((hour + span * uniform()) * 3600 / SPAN)
            for k in range(4):
                start = begin + SPAN * (7 * k + int(7 * uniform()))
                if k == 3:
                    abstained.append(start)
                    continue
                slots.append(Slot(start, start + SPAN / 2 - begin if block else None,
                                  tuple(gauss(0, 1) for _ in range(6)), tuple(uniform() for _ in range(6))))
        days.append((shift, rise, sport, fresh, labelled, count, slots, abstained))
    extra = random.Random("%d/%d bursts" % (seed, index))
    fixed["bursts"] = {day: [(extra.random(), extra.random(), extra.gauss(0, 1), extra.random())
                             for _ in range(REPEATS)] for day in (*range(2, 2 + BURST), *range(CHANGE, CHANGE + BURST))}
    return fixed, days


def away(u, low, high):
    """A size between low and high with a random sign, from one uniform draw."""
    size = low + (high - low) * abs(2 * u - 1)
    return size if u >= .5 else -size


def bias_on(day, previous, fixed, fresh, scenario, sd):
    """The amount v0.4 reads too low at rest, and whether activity has its own."""
    first, changed, _ = fixed["biases"]
    if scenario == "daily":
        return sd * fresh
    if scenario == "fades" and day > 1:
        return .9 * previous + sqrt(.19) * sd * fresh
    if scenario in ("silence", "swap", "new setup") and day >= CHANGE:
        return sd * changed
    return sd * first


def simulate(draws, scenario, settings=Settings()):
    """All events of one trajectory in the order the Mac would see them."""
    if scenario not in SCENARIOS:
        raise ValueError("unknown scenario")
    fixed, days = draws
    events, bias, stale = [], 0.0, None
    for day, (shift, rise, sport, fresh, labelled, count, slots, abstained) in enumerate(days, 1):
        changed = day >= CHANGE
        bias = bias_on(day, bias, fixed, fresh, scenario, settings.bias_sd)
        level = fixed["levels"][1 if scenario == "swap" and changed else 0] + shift
        exercise = scenario == "exercise" and changed
        jump = away(fixed["clock"], 60, 300) if scenario == "clock" and changed else 0.0
        error = away(fixed["watch"], 5, 10) if scenario == "wrong Watch" or (
            scenario == "watch offset" and changed) else 0.0

        def pulse(slot, wander, seconds=0.0):
            """Pulse in the middle of a window, or some seconds before or after it."""
            if slot.since is None:
                return level + wander
            return level + wander + (sport if exercise else rise) * exp(-max(0.0, slot.since + seconds) / 120)

        windows = []
        for slot in slots:
            here = 2 * slot.noise[0]
            true = pulse(slot, here)
            own = settings.bias_sd * fixed["biases"][2] if exercise and slot.since is not None else bias
            miss = 25 * slot.noise[3] if slot.chance[0] < settings.misses else 0.0
            raw = min(180, max(42, round(true - own + 1.5 * slot.noise[2] + miss)))
            events.append(Event(slot.start + SPAN, "window", (slot.start, raw), true))
            seen = true
            if jump:
                same = exp(-abs(jump) / 60)
                seen = pulse(slot, same * here + 2 * sqrt(1 - same * same) * slot.noise[1], jump)
            seen += settings.watch_sd * slot.noise[4] + error
            if slot.chance[1] < .02:
                seen += 20 * slot.noise[5]
            windows.append((slot, min(210, max(30, round(seen)))))
        events += [Event(start + SPAN, "window", (start, None)) for start in abstained]

        fewest, most = settings.labels
        wanted = fewest + int((most - fewest + 1) * count) if labelled < settings.labelled else 0
        if scenario == "silence" and CHANGE <= day < CHANGE + SILENT:
            wanted = 0
        for slot, bpm in sorted(windows, key=lambda row: row[0].chance[2])[:wanted]:
            _, _, _, delay, late, proof = slot.chance
            wait = -600 * log(1 - delay) + (3 * DAY * late / .05 if late < .05 else 0)
            source, width = "eligible", .05
            if proof < settings.unproven:
                source, width = ("unknown", .05) if proof < settings.unproven / 2 else ("eligible", 30)
            events.append(label(slot, "%d" % slot.start, source, width, wait, bpm))

        burst = scenario == "early bursts" and 2 <= day < 2 + BURST or (
            scenario in ("external", "reuse") and CHANGE <= day < CHANGE + BURST)
        if burst:
            for k, (which, flaw, noise, wait) in enumerate(fixed["bursts"][day]):
                slot = windows[int(len(windows) * which)][0]
                good = flaw < settings.leak
                if scenario == "external" or scenario == "early bursts" and k % 2:
                    other = fixed["levels"][2] + (20 + 40 * fixed["rush"] if fixed["active"] < .5 else 0)
                    source = "eligible" if good else "excluded" if flaw < (1 + settings.leak) / 2 else "unknown"
                    id, bpm = "other %d/%d" % (day, k), other + 3 * noise
                else:       # the Watch hands over its last stored value, taken as activity ended
                    source, bpm = "eligible", stale
                    id = "stored %d" % day if not good else "stored %d/%d" % (day, k)
                events.append(label(slot, id, source, .05, 600 * wait, min(210, max(30, round(bpm)))))
        stale = level + (sport if exercise else rise)
    events.sort(key=lambda e: (e.time, e.kind == "label"))
    return events


def label(slot, id, source, width, wait, bpm):
    middle = slot.start + SPAN / 2
    now = slot.start + SPAN + wait
    return Event(now, "label", (now, id, source, middle - width, min(now, middle + width), bpm))


def twins(draws, shift):
    """Two histories that hand every policy the same events, with different truths.

    In the first the camera reads `shift` BPM lower from day 31 on. In the second the Watch
    reads `shift` BPM higher and the pulse is lower.
    """
    camera, watch = [], []
    for event in simulate(draws, "clean"):
        after = event.time >= CHANGE * DAY
        if event.kind == "label" and after and event.data[3] >= CHANGE * DAY:
            *head, bpm = event.data
            event = event._replace(data=(*head, bpm + shift))
        camera.append(event._replace(truth=event.truth + shift) if after and event.kind == "window" else event)
        watch.append(event)
    return camera, watch
