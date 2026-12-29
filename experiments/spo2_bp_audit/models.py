"""Simulated estimators. Each maps windows to predictions, in the order the windows come.

Models that need fitting see a separate training cohort. Only the shared face lookup sees the
people it is tested on, which is the leak it stands for.
"""
from collections import defaultdict
import math

from .cohort import MANEUVERS, TONES
from .metrics import mean

RESTING = ("calibration", "library", "rest")


def by_person(windows, states, field):
    """Mean of a field over each person's day 0 windows in the given states."""
    values = defaultdict(list)
    for w in windows:
        if w["state"] in states:
            values[w["person"]].append(field(w))
    return {p: mean(v) for p, v in values.items()}


def solve(matrix, right):
    """Gaussian elimination with partial pivoting for a small square system."""
    rows = [list(row) + [value] for row, value in zip(matrix, right)]
    size = len(rows)
    for i in range(size):
        pivot = max(range(i, size), key=lambda r: abs(rows[r][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        for r in range(size):
            if r != i:
                factor = rows[r][i] / rows[i][i]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[i])]
    return [rows[i][-1] / rows[i][i] for i in range(size)]


def fit_demographics(people, windows):
    """Least squares of resting BP on age, sex and body mass index."""
    resting = by_person(windows, RESTING, lambda w: w["reference"])
    x = [[1, p["age"], p["male"], p["bmi"]] for p in people]
    y = [resting[i] for i in range(len(people))]
    normal = [[math.fsum(r[i] * r[j] for r in x) for j in range(4)] for i in range(4)]
    return solve(normal, [math.fsum(r[i] * v for r, v in zip(x, y)) for i in range(4)])


def changes(windows, field):
    """Change of a field from the person's resting mean, listed by maneuver."""
    resting = by_person(windows, RESTING, field)
    out = defaultdict(list)
    for w in windows:
        if w["state"] in MANEUVERS:
            out[w["state"]].append(field(w) - resting[w["person"]])
    return out


def nearest(face, library):
    return min(library, key=lambda item: math.dist(face, item[0]))[1]


def bp_models(people, windows, training, names=None):
    """Blood pressure models from the locked table, as name to predictions."""
    known_people, known_windows = training
    weights = fit_demographics(known_people, known_windows)
    rise = changes(known_windows, lambda w: w["reference"])
    beats = changes(known_windows, lambda w: w["heart"])
    per_beat = (math.fsum(a * b for a, b in zip(rise["handgrip"], beats["handgrip"]))
                / math.fsum(b * b for b in beats["handgrip"]))
    usual = {name: mean(values) for name, values in rise.items()}
    same = [(w["face"], w["reference"]) for w in windows if w["state"] == "library"]
    other = list({w["person"]: (w["face"], w["reference"]) for w in known_windows
                  if w["state"] == "library"}.values())

    cuff = by_person(windows, ("calibration",), lambda w: w["reference"])
    pulse = by_person(windows, ("calibration",), lambda w: w["heart"])

    def tracker(gain=lambda p: 1, drift=False):
        def seen(w):
            person = people[w["person"]]
            return (gain(person) * w["optical"] + w["noise"]
                    + (person["drift"] * w["visit"] if drift else 0))
        zero = by_person(windows, ("calibration",), seen)
        return [cuff[w["person"]] + seen(w) - zero[w["person"]] for w in windows]

    def demographic(p):
        return weights[0] + weights[1] * p["age"] + weights[2] * p["male"] + weights[3] * p["bmi"]

    build = {
        "resting_mean": lambda: [cuff[w["person"]] for w in windows],
        "demographics": lambda: [demographic(people[w["person"]]) for w in windows],
        "face_lookup_shared_people": lambda: [nearest(w["face"], same) for w in windows],
        "face_lookup_new_people": lambda: [nearest(w["face"], other) for w in windows],
        "heart_rate": lambda: [cuff[w["person"]] + per_beat * (w["heart"] - pulse[w["person"]])
                               for w in windows],
        "maneuver_average": lambda: [cuff[w["person"]] + usual.get(w["state"], 0) for w in windows],
        "tracker_aging": lambda: tracker(drift=True),
        # Weak enough to fail alone, mild enough that the pooled gates still pass.
        "tracker_weak_on_dark_skin": lambda: tracker(gain=lambda p: .45 if p["tone"] == TONES[2] else 1),
        "tracker_working": lambda: tracker(),
    }
    return {name: build[name]() for name in names or build}


def spo2_models(people, windows):
    """All oxygen models from the locked table, as name to predictions."""
    rest = by_person(windows, ("calibration",), lambda w: w["reference"])

    def ratio(offset):
        return [min(100, w["true"] + w["noise"] + people[w["person"]]["offset"]
                    + offset(people[w["person"]]["tone"], w["true"])) for w in windows]

    return {
        "constant_97": [97] * len(windows),
        "resting_value": [rest[w["person"]] for w in windows],
        "ratio_skin_offset": ratio(lambda tone, true: 0 if tone != TONES[2] else 5 if true <= 85 else 2.5),
        "ratio_working": ratio(lambda tone, true: 0),
    }
