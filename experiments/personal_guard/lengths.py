"""How many labels each alarm needs, for one offset against one constant bias.

The guard's limits were chosen from this table before any policy was scored. It has
no trajectories, shadow stage, gates or lease, only the rule that ends a correction.

    python3 experiments/personal_guard/lengths.py
"""
from concurrent.futures import ProcessPoolExecutor
import random

from guard import Guard
import report
import rivals

OFFSETS, RUNS, MONTH_AND_A_HALF, FOREVER = (2, 3, 4, 6), 1000, 130, 400
RULES = {"guard": Guard, "threshold": rivals.Threshold, "guard, wilcoxon": rivals.Wilcoxon, "strikes": rivals.Strikes}


def residual(rng, bias):
    """Label minus reading, with the error sizes of the trajectories."""
    reading = 1.5 * rng.gauss(0, 1) - bias + (25 * rng.gauss(0, 1) if rng.random() < .05 else 0)
    return round(2 * rng.gauss(0, 1) + (20 * rng.gauss(0, 1) if rng.random() < .02 else 0)) - round(reading)


def until_alarm(kind, offset, bias, rng, most):
    """Labels until this rule withdraws the offset, or None."""
    policy = kind()
    policy.offset = offset
    if isinstance(policy, Guard):
        policy.state = "active"
        if hasattr(policy, "recent"):
            policy.recent = [1.0] * 10          # it worked until now
    else:
        policy.fitted = policy.live = True
    for n in range(1, most + 1):
        r = residual(rng, bias)
        if isinstance(policy, Guard):
            if abs(r) > policy.MISS:
                continue
            if policy._turned((abs(r) - abs(r - offset)) / offset):
                return n
        else:
            policy.learn(0, 0, 0, r)
            if policy.strikes >= 2:
                return n
    return None


def row(name):
    cells = [name]
    for offset in OFFSETS:
        rng = random.Random("%s/%d" % (name, offset))
        runs = lambda bias, most: [until_alarm(RULES[name], offset, bias, rng, most) or most + 1 for _ in range(RUNS)]
        false = sum(n <= MONTH_AND_A_HALF for n in runs(offset / .78, MONTH_AND_A_HALF)) / RUNS
        gone, turned = (sorted(runs(bias, FOREVER))[RUNS // 2] for bias in (0, -offset))
        cells.append("%.0f%% / %d / %d" % (100 * false, gone, turned))
    return cells


def table():
    with ProcessPoolExecutor(len(RULES)) as pool:
        return report.rows(["Alarm"] + ["Offset %d BPM" % o for o in OFFSETS], list(pool.map(row, RULES)))


if __name__ == "__main__":
    print(table())
