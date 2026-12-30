"""What each arm shows at each second. Section 4 of the locked plan."""
from dataclasses import dataclass

from .estimator import BLOCK, RATE

FULL = 20  # Seconds, the shipped window.
LADDER = (20, 16, 12, 10, 8)
FRESH, WARMUP, WITHHELD = "fresh", "warmup", "withheld"


@dataclass(frozen=True)
class Arm:
    window: int = None  # Fixed length. None for the arms that grow.
    least: int = 10  # Clean seconds needed before the first number.
    grow: bool = True  # Use windows shorter than 20 s.
    mask: bool = True  # Leave out disturbed blocks. Otherwise restart after a step.
    bridge: float = 0.  # Lost-face gaps of up to this many seconds do not clear the history.
    web: bool = False
    confirm: bool = False  # After a disturbance, wait until the new stretch alone shows the same rate.
    full: bool = True  # A clean 20 s window goes through the app's own gate. Otherwise the strict one.


ARMS = {
    "S20": Arm(20), "S16": Arm(16), "S12": Arm(12), "S10": Arm(10), "S8": Arm(8),
    "A10": Arm(mask=False), "M20": Arm(grow=False), "A10M": Arm(), "A10C": Arm(confirm=True),
    "A8M": Arm(least=8), "A12M": Arm(least=12), "A10X": Arm(bridge=3.),
    "S20w": Arm(20, web=True), "A10Mw": Arm(web=True), "A10S": Arm(web=True, confirm=True, full=False),
}


@dataclass(frozen=True)
class Choice:
    """One second of one arm."""

    state: str
    rate: int = None
    seconds: int = None  # Window length behind the number.
    start: int = None  # First sample of that window.
    cause: str = None  # Why nothing is shown.
    judged: bool = False  # The strict gate was asked.
    strict: bool = False  # The number comes from the strict gate.


def fixed(s, t, seconds, web, judged=False):
    """A fixed window, handled as the apps do today."""
    b = t*RATE
    a = b-seconds*RATE
    if s.history(t) > a:
        return Choice(WARMUP, cause="collecting", judged=judged)
    if web:
        rate = s.web(a, b)
        cause = "unreliable"
    elif s.stepped(a, b):
        rate, cause = None, "awb_step"
    else:
        w = s.judge(a, b)
        rate, cause = None if w.reason else w.rate, w.reason
    if rate is None:
        return Choice(WITHHELD, cause=cause, judged=judged)
    return Choice(FRESH, rate, seconds, a, judged=judged)


def decide(s, t, arm, share):
    """The choice of `arm` at second t. `share` holds the strict gate's least signal share."""
    if not s.face(t):
        return Choice(WITHHELD, cause="face")
    if arm.window:
        return fixed(s, t, arm.window, arm.web)
    b, start = t*RATE, s.history(t, arm.bridge)
    if not arm.mask:
        known = s.stepped(start, b)
        if known:
            start = known[-1]+3
    window = None
    for seconds in LADDER if arm.grow else (FULL,):
        a = b-seconds*RATE
        if a < start or seconds < arm.least:
            continue
        keep = s.usable(a, b) if arm.mask else None
        if keep is None or all(keep):
            if seconds == FULL and arm.full:
                return fixed(s, t, FULL, arm.web)  # A clean full window, as today.
            window = s.judge(a, b)
            break
        if s.admissible(keep, arm.least) is not None:
            window = s.judge(a, b, keep)
            break
    if (window is not None and window.passes(share) and (window.confirmed or not arm.confirm)
            and not (arm.web and s.lit(window.start, b, window.rate))):
        return Choice(FRESH, window.rate, window.seconds, window.start, judged=True, strict=True)
    if not arm.full:
        waiting = s.history(t) > b-FULL*RATE
        return Choice(WARMUP if waiting else WITHHELD, cause="collecting" if waiting else "strict",
                      judged=window is not None)
    return fixed(s, t, FULL, arm.web, judged=window is not None)


def timeline(s, arm, share):
    """One choice for each second of the session."""
    return [Choice(WARMUP, cause="collecting")]+[decide(s, t, arm, share) for t in range(1, s.session.seconds)]


assert all(seconds*RATE > 2*BLOCK for seconds in LADDER)
