"""Invented people whose POS bias behaves differently after calibration.

All worlds reuse one person's random draws, so day 1 is identical in every
world where the bias starts the same way. No person or recording is involved.
"""
from math import exp, sqrt
import random
from typing import NamedTuple, Optional

CALIBRATION_DAYS = 3
LAST_DAY = 31
CHANGE_DAY = 11
WORLDS = {
    "persistent": "the day 1 bias stays",
    "fades": "the bias keeps 90% of itself each day and drifts to a new value",
    "daily": "every day has a new bias",
    "setup_change": "the day 1 bias stays until a new one replaces it on day 11",
    "state_bias": "the active state has its own bias, unseen at rest",
    "no_bias": "there is nothing to correct",
    "compressed": "the day 1 bias stays and POS shows 70% of pulse changes",
    "no_pulse": "POS is noise unrelated to the pulse",
}


class Window(NamedTuple):
    """One 30 s window. None marks a POS abstention or a missing reference."""
    day: int
    slot: int
    state: str      # "rest" or "active", blocks A and B of the pilot
    role: str       # "history", "score" or "audit"
    pos: Optional[float]
    reference: Optional[float]


class Settings(NamedTuple):
    bias_sd: float = 4.0        # BPM, between people and between fresh biases
    keep: float = 0.9           # share of the bias kept per day in "fades"
    outliers: float = 0.08      # windows where POS locks onto something else
    abstain: float = 0.05
    reject: float = 0.03
    audit_sd: float = 0.0       # BPM error of later audit labels


# State, role and position in the block. Days 1 to 3 hold two five-minute
# blocks, later days two scored minutes and one separate audit window per state.
HISTORY = [(state, "history", k) for state in ("rest", "active") for k in range(10)]
LATER = [("rest", "score", 0), ("rest", "score", 1), ("active", "score", 0), ("active", "score", 1),
         ("rest", "audit", 2), ("active", "audit", 2)]


def person(seed, index):
    """Every random number one invented person needs, drawn in a fixed order."""
    rng = random.Random("%d/%d" % (seed, index))
    gauss, uniform = rng.gauss, rng.random
    biases = [gauss(0, 1) for _ in range(3)]    # day 1, active state, new setup
    level = min(95.0, max(50.0, gauss(68, 8)))
    days = []
    for day in range(1, LAST_DAY + 1):
        shift, rise, fresh = gauss(0, 3), 8 + 12 * uniform(), gauss(0, 1)
        days.append((shift, rise, fresh, [
            (block, gauss(0, 1.5), gauss(0, 1.5), gauss(0, 25), gauss(0, 1), uniform(), uniform(), uniform())
            for block in (HISTORY if day <= CALIBRATION_DAYS else LATER)]))
    return biases, level, days


def simulate(draws, world, settings=Settings()):
    """Return calibration windows (days 1 to 3) and later windows for one world."""
    if world not in WORLDS:
        raise ValueError("unknown world")
    biases, level, days = draws
    first, other, changed = (settings.bias_sd * z for z in biases)
    keep = {"fades": settings.keep, "daily": 0.0}.get(world, 1.0)
    bias, windows = first, []
    for day, (shift, rise, fresh, blocks) in enumerate(days, 1):
        if day > 1:
            bias = keep * bias + sqrt(1 - keep * keep) * settings.bias_sd * fresh
        if world == "setup_change" and day == CHANGE_DAY:
            bias = changed
        for slot, ((state, role, k), wobble, error, lock, audit, u, v, w) in enumerate(blocks):
            pulse = level + shift + wobble + (rise * exp(-k / 4) if state == "active" else 0)
            offset = 0 if world == "no_bias" else other if (world, state) == ("state_bias", "active") else bias
            pos = pulse - offset + error + (lock if u < settings.outliers else 0)
            if world == "compressed":
                pos -= 0.3 * (pulse - level)
            if world == "no_pulse":
                pos = 100 + lock
            reference = pulse + settings.audit_sd * audit if role == "audit" else pulse
            windows.append(Window(day, slot, state, role,
                                  None if v < settings.abstain else min(180.0, max(42.0, pos)),
                                  None if w < settings.reject else reference))
    split = CALIBRATION_DAYS * len(HISTORY)
    return windows[:split], windows[split:]
