"""The locked gates G1 to G7. A gate that cannot be evaluated counts as failed.

Thresholds are fixed in docs/contactless-spo2-bp-evidence.md, section 1. They are engineering
choices and not a clinical or regulatory standard.
"""
from collections import defaultdict
import random

from .cohort import MANEUVERS, TONES, VISITS
from .metrics import mean, slope, summary, within_5_8

PEOPLE = 10             # least number of people behind any claim
BP_CHANGE, BP_FLAT = 15, 5
SLOPE, WITHIN_SLOPE, SKILL = (.7, 1.3), .5, .30
BP_MISSED, SPO2_MISSED = .10, .05
BP_GAP, SPO2_GAP = 3, ((85, 100, 1.5), (0, 85, 3.5))
A_RMS = 3.5


def changes(windows, predictions, before, during):
    """Reference and predicted change from each person's own resting windows."""
    start = defaultdict(lambda: ([], []))
    for w, p in zip(windows, predictions):
        if w["state"] in before:
            start[w["person"]][0].append(w["reference"])
            start[w["person"]][1].append(p)
    zero = {k: (mean(r), mean(p)) for k, (r, p) in start.items()}
    return [dict(person=w["person"], state=w["state"], reference=w["reference"] - zero[w["person"]][0],
                 predicted=p - zero[w["person"]][1])
            for w, p in zip(windows, predictions) if w["state"] in during]


def within_slope(rows):
    """Slope across people inside one maneuver, on each person's mean change.

    A model that recognises the maneuver and returns its usual response scores zero here.
    """
    people = defaultdict(lambda: ([], []))
    for r in rows:
        people[r["person"]][0].append(r["reference"])
        people[r["person"]][1].append(r["predicted"])
    return slope([mean(a) for a, _ in people.values()], [mean(b) for _, b in people.values()])


def skill(rows, resamples=200, seed=11):
    """Gain in change error over predicting no change, with a 95% lower bound over people."""
    people = defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        people[r["person"]][0] += abs(r["predicted"] - r["reference"])
        people[r["person"]][1] += abs(r["reference"])
    totals = [people[p] for p in sorted(people)]

    def gain(items):
        return 1 - sum(i[0] for i in items) / sum(i[1] for i in items)

    rng = random.Random(seed)
    draws = sorted(gain(rng.choices(totals, k=len(totals))) for _ in range(resamples))
    return gain(totals), draws[int(.025 * (len(draws) - 1))]


def verdict(checks):
    """Gate results plus the names of the gates that failed."""
    return dict(checks, failed=[name for name in checks if not checks[name]["passed"]])


def tracking(rows, missed, limit, by_maneuver):
    """G2 to G4 on one set of people."""
    overall = slope([r["reference"] for r in rows], [r["predicted"] for r in rows])
    inside = {m: within_slope([r for r in rows if r["state"] == m]) for m in MANEUVERS} if by_maneuver else {}
    steady = overall is not None and SLOPE[0] <= overall <= SLOPE[1]
    individual = all(s is not None and s >= WITHIN_SLOPE for s in inside.values())
    gain, low = skill(rows)
    share = mean(missed) if missed else None
    return dict(
        G2=dict(passed=steady and individual, overall=overall, within=inside,
                overall_passed=steady, within_passed=individual),
        G3=dict(passed=gain >= SKILL and low > 0, skill=gain, low=low),
        G4=dict(passed=share is not None and share <= limit, missed=share))


def bp_missed(rows):
    """For each large reference change, whether it was called flat or the wrong way."""
    return [abs(r["predicted"]) < BP_FLAT or r["predicted"] * r["reference"] < 0
            for r in rows if abs(r["reference"]) >= BP_CHANGE]


def bp_gates(people, windows, predictions):
    rows = changes(windows, predictions, ("rest",), MANEUVERS)
    moved = {m: len({r["person"] for r in rows if r["state"] == m and abs(r["reference"]) >= BP_CHANGE})
             for m in MANEUVERS}
    checks = dict(G1=dict(passed=bool(rows) and min(moved.values()) >= PEOPLE, moved=moved))
    if not rows:
        blank = dict(passed=False, reason="no induced change")
        return verdict(dict(checks, G2=blank, G3=blank, G4=blank, G5=blank, G6=blank))
    checks.update(tracking(rows, bp_missed(rows), BP_MISSED, True))

    visits = {}
    for visit in VISITS[1:]:
        errors = [p - w["reference"] for w, p in zip(windows, predictions)
                  if w["state"] == "follow_up" and w["visit"] == visit]
        visits[visit] = dict(passed=within_5_8(errors), **summary(errors))
    expired = [v for v in visits if not visits[v]["passed"]]
    checks["G5"] = dict(passed=not expired, expires=expired[0] if expired else None, visits=visits)

    groups, reasons = {}, []
    for tone in TONES:
        own = [r for r in rows if people[r["person"]]["tone"] == tone]
        count = len({r["person"] for r in own})
        if count < PEOPLE:
            reasons.append("%s has %d people" % (tone, count))
            continue
        part = tracking(own, bp_missed(own), BP_MISSED, True)
        groups[tone] = dict(people=count, mae=mean(abs(r["predicted"] - r["reference"]) for r in own),
                            passed=all(part[g]["passed"] for g in part))
    errors = [g["mae"] for g in groups.values()]
    gap = max(errors) - min(errors) if errors else None
    checks["G6"] = dict(passed=not reasons and all(g["passed"] for g in groups.values()) and gap <= BP_GAP,
                        gap=gap, groups=groups, reasons=reasons)
    return verdict(checks)


def spo2_gates(people, windows, predictions):
    scored = [(w, p) for w, p in zip(windows, predictions) if w["state"] != "calibration"]
    bands = ((0, 80), (80, 90), (90, 101))
    held = [[w["person"] for w, _ in scored if low <= w["reference"] < high] for low, high in bands]
    ranged = all(len(b) >= .2 * len(scored) and len(set(b)) >= PEOPLE for b in held)
    checks = dict(G1=dict(passed=ranged, shares=[len(b) / len(scored) for b in held]))
    rows = changes(windows, predictions, ("rest",), ("plateau",))
    if not rows:
        blank = dict(passed=False, reason="no desaturation")
        return verdict(dict(checks, G2=blank, G3=blank, G4=blank, G6=blank, G7=blank))

    def missed(tone=None):
        return [p >= 92 for w, p in scored
                if w["reference"] <= 88 and tone in (None, people[w["person"]]["tone"])]

    checks.update(tracking(rows, missed(), SPO2_MISSED, False))
    groups, reasons = {}, []
    for tone in TONES:
        own = [r for r in rows if people[r["person"]]["tone"] == tone]
        count = len({r["person"] for r in own})
        if count < PEOPLE:
            reasons.append("%s has %d people" % (tone, count))
            continue
        part = tracking(own, missed(tone), SPO2_MISSED, False)
        bias = [mean(p - w["reference"] for w, p in scored
                     if people[w["person"]]["tone"] == tone and low < w["reference"] <= high)
                for low, high, _ in SPO2_GAP]
        groups[tone] = dict(people=count, bias=bias, passed=all(part[g]["passed"] for g in part))
    gaps = [max(g["bias"][i] for g in groups.values()) - min(g["bias"][i] for g in groups.values())
            for i in range(len(SPO2_GAP))] if groups else []
    level = bool(gaps) and all(gap <= limit for gap, (_, _, limit) in zip(gaps, SPO2_GAP))
    checks["G6"] = dict(passed=not reasons and all(g["passed"] for g in groups.values()) and level,
                        gaps=gaps, groups=groups, reasons=reasons)
    error = summary(p - w["reference"] for w, p in scored if w["state"] == "plateau")["rms"]
    checks["G7"] = dict(passed=error <= A_RMS, a_rms=error)
    return verdict(checks)
