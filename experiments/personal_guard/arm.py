"""The guard as an arm of the drift trial, so its own worlds and gates can judge it.

    python3 experiments/drift/drift.py try experiments/personal_guard/arm.py:guarded --schedule daily
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import DAY, SPAN, Guard  # noqa: E402


def guarded(history, later):
    """Predictions for the later windows. Every label is given perfect proof of source and time."""
    guard, out = Guard(), []
    guard.enroll(DAY)
    for w in history + later:
        start = w.day * DAY + 9 * 3600 + SPAN * w.slot
        shown = guard.window(start, w.pos)
        if w.reference is not None:
            guard.label(start + SPAN + 1, "%d/%d" % (w.day, w.slot), "eligible", start + 9, start + 11, w.reference)
        out.append(shown)
    return out[len(history):]
