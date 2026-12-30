"""Fit one participant at a time following docs/calibration-pilot.md.

Use integer day indices and chronological within-day slots across all blocks.
Pass None for a rejected reference or a POS abstention. Freeze first_test_day
before fitting. No recordings, file access or signal processing are needed.
"""

from dataclasses import dataclass
from math import isfinite
from statistics import mean, median
from typing import Iterable, Optional


BUDGETS = (0, 1, 5, 30)


@dataclass(frozen=True)
class Window:
    participant: str
    day: int
    slot: int
    pos: Optional[float]
    reference: Optional[float]


@dataclass(frozen=True)
class Baseline:
    participant: str
    first_test_day: int
    minutes: int
    center: float = 0.0
    offset: float = 0.0
    slope_adjustment: float = 0.0
    constant: Optional[float] = None

    def predict(self, participant: str, day: int, pos: Optional[float]) -> Optional[float]:
        """Return raw POS at zero minutes or calibrated POS on a future day.

        The separate median comparator is available as .constant even if POS
        abstains. Zero minutes provides no personal comparator.
        """
        if participant != self.participant or not isinstance(day, int) or day < self.first_test_day:
            raise ValueError("expected the same participant on a held-out day")
        if pos is None:
            return None
        if not isfinite(pos):
            raise ValueError("use None for missing POS")
        return pos + self.offset + self.slope_adjustment * (pos - self.center)


def fit(history: Iterable[Window], *, participant: str, first_test_day: int,
        minutes: int) -> Baseline:
    """Fit the earliest usable prefix. Reject any holdout rows, even unused ones."""
    if type(minutes) is not int or minutes not in BUDGETS:
        raise ValueError("expected 0, 1, 5 or 30 minutes")
    if not isinstance(first_test_day, int) or not participant.strip():
        raise ValueError("invalid first test day or participant")
    slots = set()
    pairs = []
    for row in history:
        if row.participant != participant:
            raise ValueError("mixed participants")
        if not isinstance(row.day, int) or row.day >= first_test_day:
            raise ValueError("history must strictly precede the first test day")
        key = (row.day, row.slot)
        if not isinstance(row.slot, int) or key in slots:
            raise ValueError("expected unique integer slots per day")
        slots.add(key)
        if row.pos is not None and row.reference is not None:
            if not isfinite(row.pos) or not isfinite(row.reference):
                raise ValueError("use None for rejected values")
            pairs.append(row)

    if minutes == 0:
        return Baseline(participant, first_test_day, minutes)
    count = 2 * minutes
    if len(pairs) < count:
        raise ValueError("insufficient paired calibration windows")
    pairs.sort(key=lambda row: (row.day, row.slot))
    prefix = pairs[:count]
    center = mean(row.pos for row in prefix)
    residuals = [row.reference - row.pos for row in prefix]
    offset = mean(residuals)
    # Centering makes the intercept independent of the ridge penalty.
    dx = [row.pos - center for row in prefix]
    slope = sum(x * (r - offset) for x, r in zip(dx, residuals)) / (
        400 + sum(x * x for x in dx)
    )
    return Baseline(participant, first_test_day, minutes, center, offset, slope,
                    median(row.reference for row in prefix))
