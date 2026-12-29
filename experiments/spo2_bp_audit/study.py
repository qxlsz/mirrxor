"""Run the audit over many invented cohorts and count verdicts. No files are read."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import random

from . import cohort, gates, metrics, models, optics

WORKING = ("tracker_working", "ratio_working")
SIZES, SEEDS, SAMPLE = (30, 45, 60, 90), 200, 10
TRAINING_PEOPLE = 100


def change_test(windows, predictions):
    """Induced-change test as described in FDA's January 2026 draft guidance on cuffless devices.

    Large changes only, at least 30% up and 30% down, then mean error within 5 and SD below 8.
    """
    rows = gates.changes(windows, predictions, ("rest",), cohort.MANEUVERS)
    absolute = [p - w["reference"] for w, p in zip(windows, predictions) if w["state"] in cohort.MANEUVERS]
    large = [(r["reference"], e) for r, e in zip(rows, absolute) if abs(r["reference"]) >= gates.BP_CHANGE]
    up = sum(change > 0 for change, _ in large) / len(large)
    return .3 <= up <= .7 and metrics.within_5_8(e for _, e in large)


def resting(windows, predictions):
    return [p - w["reference"] for w, p in zip(windows, predictions) if w["state"] == "rest"]


def bp_row(people, windows, predictions):
    errors, result = resting(windows, predictions), gates.bp_gates(people, windows, predictions)
    score, slopes = metrics.summary(errors), result["G2"]
    return dict(mae=score["mae"], sd=score["sd"], grade=metrics.bhs(errors),
                static=metrics.within_5_8(errors), failed=result["failed"],
                expires=result["G5"]["expires"], draft=change_test(windows, predictions),
                # Caught by the slope inside a maneuver and by no other change gate.
                only_within=(not slopes["within_passed"] and slopes["overall_passed"]
                             and result["G3"]["passed"] and result["G4"]["passed"]))


def audit(seed, people, names=None, response_sd=8, drift_per_day=.35, healthy=True):
    """Blood pressure models on one cohort. All of them unless `names` picks some."""
    rng = random.Random(1000 * seed + 1)
    who, windows = cohort.bp_cohort(people, rng, healthy, response_sd, drift_per_day)
    training = cohort.bp_cohort(TRAINING_PEOPLE, random.Random(1000 * seed + 2), healthy, response_sd)
    return {name: bp_row(who, windows, p)
            for name, p in models.bp_models(who, windows, training, names).items()}


def audit_spo2(seed, people):
    """Every oxygen model on a desaturation cohort, with its score on a resting-only one."""
    who, windows = cohort.spo2_cohort(people, random.Random(1000 * seed + 3))
    calm_who, calm = cohort.spo2_cohort(people, random.Random(1000 * seed + 4), desaturate=False)
    quiet = models.spo2_models(calm_who, calm)
    return {name: dict(failed=gates.spo2_gates(who, windows, p)["failed"],
                       a_rms=gates.spo2_gates(who, windows, p)["G7"]["a_rms"],
                       rest_a_rms=metrics.summary(resting(calm, quiet[name]))["rms"],
                       rest_failed=gates.spo2_gates(calm_who, calm, quiet[name])["failed"])
            for name, p in models.spo2_models(who, windows).items()}


def both(size, seed):
    return dict(bp=audit(seed, size), spo2=audit_spo2(seed, size))


def middle(values):
    return sorted(values)[len(values) // 2]


def summarize(cohorts):
    """Medians and counts per model over a list of `both` results."""
    out = {}
    for kind in ("bp", "spo2"):
        for name in cohorts[0][kind]:
            rows = [c[kind][name] for c in cohorts]
            row = dict(passed=sum(not r["failed"] for r in rows), cohorts=len(rows),
                       first_failure=dict(Counter(r["failed"][0] if r["failed"] else "none" for r in rows)))
            if kind == "bp":
                row.update(rest_mae=round(middle([r["mae"] for r in rows]), 2),
                           rest_sd=round(middle([r["sd"] for r in rows]), 2),
                           rest_grade=dict(sorted(Counter(r["grade"] for r in rows).items())),
                           rest_within_5_8=sum(r["static"] for r in rows),
                           draft_change_test=sum(r["draft"] for r in rows),
                           only_change_check_failed_is_within_maneuver=sum(r["only_within"] for r in rows))
            else:
                row.update(rest_a_rms=round(middle([r["rest_a_rms"] for r in rows]), 2),
                           rest_only_blocked=sum(r["rest_failed"][0] == "G1" for r in rows),
                           a_rms=round(middle([r["a_rms"] for r in rows]), 2))
            out[name] = row
    return out


def expiry(rate, seed):
    return audit(seed, 60, ["tracker_aging"], drift_per_day=rate)["tracker_aging"]["expires"]


def recognised(spread, seed):
    rows = audit(seed, 60, ["maneuver_average", "tracker_working"], response_sd=spread)
    return {name: (row["draft"], not row["failed"]) for name, row in rows.items()}


def wide(seed):
    """Two models with no camera signal, on people aged 20 to 75 with a wide BP range."""
    return audit(seed, 60, ["resting_mean", "demographics"], healthy=False)


def diluted(shares=(0, .02, .05, .1, .2, .3), people=400, seed=5):
    """Pooled scores of the resting mean as change windows are mixed into a resting set."""
    who, windows = cohort.bp_cohort(people, random.Random(seed))
    training = cohort.bp_cohort(30, random.Random(seed + 1))
    p = models.bp_models(who, windows, training, ["resting_mean"])["resting_mean"]
    calm = resting(windows, p)
    moved = [a - w["reference"] for w, a in zip(windows, p) if w["state"] in cohort.MANEUVERS]
    random.Random(seed + 2).shuffle(moved)
    out = {}
    for share in shares:
        errors = calm + moved[:round(len(calm) * share / (1 - share))]
        score = metrics.summary(errors)
        out[str(share)] = dict(mae=round(score["mae"], 2), sd=round(score["sd"], 2),
                               grade=metrics.bhs(errors), within_5_8=metrics.within_5_8(errors))
    return out


def run(seeds=SEEDS, sizes=SIZES, workers=2):
    """The full study. Deterministic for given arguments, whatever the worker count."""
    with ProcessPoolExecutor(workers) as pool:
        every = {n: list(pool.map(partial(both, n), range(seeds), chunksize=5)) for n in sizes}
        half = range(seeds // 2)
        ages = {rate: Counter(pool.map(partial(expiry, rate), half, chunksize=5))
                for rate in (.2, .35, .6, 1.0)}
        seen = {spread: list(pool.map(partial(recognised, spread), half, chunksize=5))
                for spread in (4, 6, 8, 10)}
        broad = list(pool.map(wide, half, chunksize=5))
    return dict(
        seeds=seeds, sizes={str(n): summarize(rows) for n, rows in every.items()},
        sample=summarize(every[60][:SAMPLE]) if 60 in every and seeds >= SAMPLE else None,
        exploratory=dict(
            calibration_expiry={str(rate): {str(k): v for k, v in sorted(c.items(), key=str)}
                                for rate, c in ages.items()},
            response_spread={str(spread): {name: dict(
                draft_change_test=sum(r[name][0] for r in rows), all_gates=sum(r[name][1] for r in rows),
                cohorts=len(rows)) for name in rows[0]} for spread, rows in seen.items()},
            wide_bp_range={name: dict(
                rest_mae=round(middle([r[name]["mae"] for r in broad]), 2),
                rest_sd=round(middle([r[name]["sd"] for r in broad]), 2),
                rest_grade=dict(sorted(Counter(r[name]["grade"] for r in broad).items())),
                rest_within_5_8=sum(r[name]["static"] for r in broad), cohorts=len(broad))
                for name in broad[0]},
            resting_mean_with_change_windows=diluted()),
        closed_form=dict(widest_sd_for_grade={g: round(metrics.widest_sd(g), 2) for g in "ABC"}),
        optics={k: round(v, 3) if isinstance(v, float) else {a: round(b, 3) for a, b in v.items()}
                for k, v in optics.summary().items()})
