"""Score validated window records. Output holds counts and aggregates only."""
from collections import Counter, defaultdict
import math
import random
import statistics

from . import SCHEMA
from .schema import ValidationError, arm_name

WITHIN_BPM = 5
OVER_BPM = 10
MIN_PEOPLE_FOR_INTERVAL = 5
CONSTANT = "personal_constant"


class ProtocolError(ValidationError):
    """Records are well formed but break the evaluation protocol."""


def stats(errors):
    """Error summary for a list of estimate minus reference values in BPM."""
    errors = list(errors)
    if not errors:
        return dict(n=0, mae=None, rmse=None, bias=None,
                    within_5=0, within_5_rate=None,
                    over_10=0, over_10_rate=None)
    n = len(errors)
    within_5 = sum(abs(e) <= WITHIN_BPM for e in errors)
    over_10 = sum(abs(e) > OVER_BPM for e in errors)
    return dict(n=n, mae=math.fsum(abs(e) for e in errors) / n,
                rmse=math.sqrt(math.fsum(e * e for e in errors) / n),
                bias=math.fsum(errors) / n,
                within_5=within_5, within_5_rate=within_5 / n,
                over_10=over_10, over_10_rate=over_10 / n)


def interval(first, second, person_of, seed, resamples):
    """Percentile interval for second minus first MAE, resampling whole people."""
    people = defaultdict(lambda: [0.0, 0.0, 0])
    for window in first:
        entry = people[person_of[window]]
        entry[0] += abs(first[window])
        entry[1] += abs(second[window])
        entry[2] += 1
    rows = [people[p] for p in sorted(people)]
    if len(rows) < MIN_PEOPLE_FOR_INTERVAL or resamples < 1:
        return None
    rng = random.Random(seed)
    deltas = []
    for _ in range(resamples):
        a = b = n = 0
        for row in rng.choices(rows, k=len(rows)):
            a += row[0]
            b += row[1]
            n += row[2]
        deltas.append((b - a) / n)
    deltas.sort()
    last = len(deltas) - 1
    return [deltas[int(.025 * last)], deltas[int(math.ceil(.975 * last))]]


def paired(first, second, person_of, seed=42, resamples=2000):
    """Compare two window to error maps on the windows both accepted."""
    shared = sorted(first.keys() & second.keys())
    a = {w: first[w] for w in shared}
    b = {w: second[w] for w in shared}
    left, right = stats(a.values()), stats(b.values())
    result = dict(shared_windows=len(shared),
                  shared_people=len({person_of[w] for w in shared}),
                  baseline=left, arm=right, delta_mae=None, delta_mae_ci95=None,
                  arm_better=sum(abs(b[w]) < abs(a[w]) for w in shared),
                  ties=sum(abs(b[w]) == abs(a[w]) for w in shared),
                  arm_worse=sum(abs(b[w]) > abs(a[w]) for w in shared),
                  baseline_only=stats(first[w] for w in first.keys() - second.keys()),
                  arm_only=stats(second[w] for w in second.keys() - first.keys()))
    if shared:
        result["delta_mae"] = right["mae"] - left["mae"]
        result["delta_mae_ci95"] = interval(a, b, person_of, seed, resamples)
    return result


def latency(values, durations):
    if not values:
        return dict(n=0, mean_s=None, median_s=None, p95_s=None, mean_realtime_factor=None)
    ordered = sorted(values)
    return dict(n=len(values), mean_s=math.fsum(values) / len(values),
                median_s=statistics.median(values),
                p95_s=ordered[int(math.ceil(.95 * len(ordered))) - 1],
                mean_realtime_factor=math.fsum(v / d for v, d in zip(values, durations)) / len(values))


class Bench:
    def __init__(self, records, baseline="pos", baseline_condition="original",
                 min_group_people=5, seed=42, resamples=2000):
        self.baseline, self.base = baseline, baseline_condition
        self.min_group, self.seed, self.resamples = min_group_people, seed, resamples
        self.records = records
        self.meta, self.rows = {}, defaultdict(dict)
        for r in records:
            self.meta[r["window_id"]] = r
            self.rows[r["window_id"]][r["condition"]] = r["estimates"]
        self.person_of = {w: m["person_id"] for w, m in self.meta.items()}
        by_role = defaultdict(lambda: defaultdict(list))
        for w, m in self.meta.items():
            by_role[m["role"]][m["person_id"]].append(w)
        self.fitted = set(by_role["fit"])
        self.calibration = {
            p: sorted((w for w in ws if self.meta[w]["reference_bpm"] is not None),
                      key=lambda w: (self.meta[w]["day"], self.meta[w]["start_s"], w))
            for p, ws in by_role["calibration"].items()}
        self.budget = {p: math.fsum(self.meta[w]["duration_s"] for w in ws)
                       for p, ws in self.calibration.items()}
        self.cutoff = {}
        for role in ("fit", "calibration"):
            for p, ws in by_role[role].items():
                day = max(self.meta[w]["day"] for w in ws)
                self.cutoff[p] = max(day, self.cutoff.get(p, day))
        self.tests = sorted(w for w, m in self.meta.items() if m["role"] == "test")
        self.conditions = sorted({c for w in self.tests for c in self.rows[w]},
                                 key=lambda c: (c != baseline_condition, c))
        arms = {}
        for w in self.tests:
            for estimates in self.rows[w].values():
                for e in estimates.values():
                    arms[e["arm"]] = (e["method"], e["calibration_s"])
        self.arms = dict(sorted(arms.items(), key=lambda kv: (kv[1][0] != baseline, kv[1])))
        self.check()

    def future(self, w):
        m = self.meta[w]
        return m["person_id"] in self.cutoff and m["day"] > self.cutoff[m["person_id"]]

    def check(self):
        if not self.tests:
            raise ProtocolError("no test windows")
        if self.baseline not in self.arms:
            raise ProtocolError("baseline method without calibration is absent from test windows")
        if self.base not in self.conditions:
            raise ProtocolError("baseline condition is absent from test windows")
        for w in self.tests:
            person = self.person_of[w]
            for estimates in self.rows[w].values():
                for e in estimates.values():
                    if not e["calibration_s"]:
                        continue
                    if not self.future(w):
                        raise ProtocolError(
                            "a calibrated estimate is reported on a window that does not "
                            "follow that person's last fit or calibration day")
                    if e["calibration_s"] > self.budget.get(person, 0) + 1e-9:
                        raise ProtocolError(
                            "a calibrated estimate claims more seconds than that person's "
                            "calibration windows with a valid reference supply")

    def applicable(self, arm, w):
        seconds = self.arms[arm][1]
        return not seconds or self.budget.get(self.person_of[w], 0) + 1e-9 >= seconds

    def scheduled(self, windows, condition, arm):
        return [w for w in windows if condition in self.rows[w] and self.applicable(arm, w)
                and self.meta[w]["reference_bpm"] is not None]

    def errors(self, windows, condition, arm):
        """Window to signed error for accepted estimates, plus abstention reasons."""
        errs, reasons = {}, Counter()
        for w in self.scheduled(windows, condition, arm):
            e = self.rows[w][condition].get(arm)
            if e is None:
                reasons["not_reported"] += 1
            elif e["bpm"] is None:
                reasons.update(e["reasons"])
            else:
                errs[w] = e["bpm"] - self.meta[w]["reference_bpm"]
        return errs, reasons

    def arm_stats(self, windows, condition, arm):
        rows = self.scheduled(windows, condition, arm)
        errs, reasons = self.errors(windows, condition, arm)
        people = defaultdict(list)
        for w in rows:
            people[self.person_of[w]]
        for w, e in errs.items():
            people[self.person_of[w]].append(abs(e))
        macro = [math.fsum(v) / len(v) for v in people.values() if v]
        result = stats(errs.values())
        result.update(
            scheduled=len(rows), coverage=len(errs) / len(rows) if rows else None,
            abstentions=len(rows) - len(errs), reasons=dict(sorted(reasons.items())),
            people=len(people), people_without_estimates=sum(not v for v in people.values()),
            person_macro_mae=math.fsum(macro) / len(macro) if macro else None)
        timed = [(e["latency_s"], self.meta[w]["duration_s"])
                 for w in windows if condition in self.rows[w]
                 for e in [self.rows[w][condition].get(arm)]
                 if e is not None and e["latency_s"] is not None]
        result["latency"] = latency([t for t, _ in timed], [d for _, d in timed])
        return result

    def versus(self, windows, condition, arm):
        domain = set(self.scheduled(windows, condition, arm))
        first, _ = self.errors(domain, condition, self.baseline)
        second, _ = self.errors(domain, condition, arm)
        return paired(first, second, self.person_of, self.seed, self.resamples)

    def condition(self, windows, condition, arms):
        return dict(
            windows_with_condition=sum(condition in self.rows[w] for w in windows),
            arms={a: self.arm_stats(windows, condition, a) for a in arms},
            versus_baseline={a: self.versus(windows, condition, a)
                             for a in arms if a != self.baseline},
            subgroups=self.subgroups(windows, arms, condition=condition))

    def compression(self, windows, condition, arms):
        out = dict(arms={}, versus_baseline={})
        errs = {(c, a): self.errors(windows, c, a)[0]
                for c in (self.base, condition) for a in arms}
        for a in arms:
            before, after = errs[self.base, a], errs[condition, a]
            both = before.keys() & after.keys()
            first = stats(before[w] for w in both)
            second = stats(after[w] for w in both)
            out["arms"][a] = dict(
                matched_windows=len(both), baseline_condition=first, condition=second,
                delta_mae=second["mae"] - first["mae"] if both else None)
            if a == self.baseline:
                continue
            joint = both & errs[self.base, self.baseline].keys() & errs[condition, self.baseline].keys()
            change = {}
            for name in (self.baseline, a):
                x = stats(errs[self.base, name][w] for w in joint)
                y = stats(errs[condition, name][w] for w in joint)
                change[name] = y["mae"] - x["mae"] if joint else None
            out["versus_baseline"][a] = dict(
                jointly_matched_windows=len(joint), baseline_delta_mae=change[self.baseline],
                arm_delta_mae=change[a],
                difference=change[a] - change[self.baseline] if joint else None)
        return out

    def subgroups(self, windows, arms, condition=None):
        condition = self.base if condition is None else condition
        cond_windows = [w for w in windows if condition in self.rows[w]]
        keys = sorted({k for w in cond_windows for k in self.meta[w]["subgroups"]})
        out = {}
        for key in keys:
            groups = defaultdict(list)
            for w in cond_windows:
                if key in self.meta[w]["subgroups"]:
                    groups[self.meta[w]["subgroups"][key]].append(w)
            people = {g: len({self.person_of[w] for w in ws}) for g, ws in groups.items()}
            valid_people = {
                g: len({self.person_of[w] for w in ws if self.meta[w]["reference_bpm"] is not None})
                for g, ws in groups.items()}
            hidden = {g for g in groups
                      if people[g] < self.min_group or (0 < valid_people[g] < self.min_group)}
            if len(hidden) == 1 and len(groups) > 1:
                # A lone suppressed group could be recovered from the condition totals.
                rest = sorted((g for g in groups if g not in hidden), key=lambda g: (people[g], g))
                hidden.add(rest[0])
            entry = dict(groups={},
                         unlabelled_windows=len(cond_windows) - sum(map(len, groups.values())),
                         suppressed_groups=len(hidden),
                         mae_gap={}, coverage_gap={}, within_5_rate_gap={}, over_10_rate_gap={})
            for g in sorted(groups):
                if g in hidden:
                    entry["groups"][g] = dict(suppressed=True)
                    continue
                stat = {}
                for a in arms:
                    s = self.arm_stats(groups[g], condition, a)
                    stat[a] = {k: s[k] for k in (
                        "n", "scheduled", "coverage", "abstentions",
                        "people_without_estimates", "mae", "rmse", "bias",
                        "person_macro_mae", "within_5", "within_5_rate",
                        "over_10", "over_10_rate")}
                entry["groups"][g] = dict(
                    people=people[g], windows=len(groups[g]), arms=stat,
                    versus_baseline={
                        a: {k: v for k, v in self.versus(groups[g], condition, a).items()
                            if k in ("shared_windows", "delta_mae")}
                        for a in arms if a != self.baseline})
            for a in arms:
                maes = {g: e["arms"][a]["mae"] for g, e in entry["groups"].items()
                        if "arms" in e and e["arms"][a]["mae"] is not None}
                if len(maes) > 1:
                    worst = max(sorted(maes), key=maes.get)
                    entry["mae_gap"][a] = dict(worst_group=worst,
                                               gap=maes[worst] - min(maes.values()))
                covs = {g: e["arms"][a]["coverage"] for g, e in entry["groups"].items()
                        if "arms" in e and e["arms"][a]["coverage"] is not None}
                if len(covs) > 1:
                    worst = min(sorted(covs), key=covs.get)
                    best = max(sorted(covs), key=covs.get)
                    entry["coverage_gap"][a] = dict(worst_group=worst, best_group=best,
                                                    gap=covs[best] - covs[worst])
                w5s = {g: e["arms"][a]["within_5_rate"] for g, e in entry["groups"].items()
                       if "arms" in e and e["arms"][a]["within_5_rate"] is not None}
                if len(w5s) > 1:
                    worst = min(sorted(w5s), key=w5s.get)
                    best = max(sorted(w5s), key=w5s.get)
                    entry["within_5_rate_gap"][a] = dict(worst_group=worst, best_group=best,
                                                         gap=w5s[best] - w5s[worst])
                o10s = {g: e["arms"][a]["over_10_rate"] for g, e in entry["groups"].items()
                        if "arms" in e and e["arms"][a]["over_10_rate"] is not None}
                if len(o10s) > 1:
                    worst = max(sorted(o10s), key=o10s.get)
                    best = min(sorted(o10s), key=o10s.get)
                    entry["over_10_rate_gap"][a] = dict(worst_group=worst, best_group=best,
                                                        gap=o10s[worst] - o10s[best])
            out[key] = entry
        return out

    def split(self, windows, arms):
        if not windows:
            return None
        conditions = {c: self.condition(windows, c, arms) for c in self.conditions}
        return dict(
            people=len({self.person_of[w] for w in windows}), windows=len(windows),
            reference_valid=sum(self.meta[w]["reference_bpm"] is not None for w in windows),
            arms=list(arms),
            conditions=conditions,
            compression={c: self.compression(windows, c, arms)
                         for c in self.conditions if c != self.base},
            subgroups=conditions[self.base]["subgroups"])

    def constant(self, person, seconds):
        refs, used = [], 0
        for w in self.calibration.get(person, []):
            used += self.meta[w]["duration_s"]
            if used > seconds + 1e-9:
                break
            refs.append(self.meta[w]["reference_bpm"])
        return statistics.median(refs) if refs else None

    def calibration_report(self, windows):
        out = {}
        methods = sorted({m for m, s in self.arms.values() if s})
        for method in methods:
            budgets = sorted(s for m, s in self.arms.values() if m == method)
            top = arm_name(method, budgets[-1])
            domain = self.scheduled(windows, self.base, top)
            base_errs, _ = self.errors(domain, self.base, self.baseline)
            errs = {s: self.errors(domain, self.base, arm_name(method, s))[0] for s in budgets}
            common = set(base_errs)
            for e in errs.values():
                common &= e.keys()
            rows = []
            for s in budgets:
                arm = arm_name(method, s)
                own = self.arm_stats(domain, self.base, arm)
                pair = paired({w: base_errs[w] for w in common},
                              {w: errs[s][w] for w in common},
                              self.person_of, self.seed, self.resamples)
                row = dict(calibration_s=s, arm=arm, n=own["n"], coverage=own["coverage"],
                           mae=own["mae"], common_mae=pair["arm"]["mae"],
                           delta_mae_versus_baseline=pair["delta_mae"],
                           delta_mae_ci95=pair["delta_mae_ci95"],
                           constant_common_mae=None, delta_mae_versus_constant=None)
                guesses = {w: self.constant(self.person_of[w], s) for w in common} if s else {}
                if guesses and all(v is not None for v in guesses.values()):
                    flat = stats(guesses[w] - self.meta[w]["reference_bpm"] for w in common)
                    row["constant_common_mae"] = flat["mae"]
                    row["delta_mae_versus_constant"] = pair["arm"]["mae"] - flat["mae"]
                rows.append(row)
            out[method] = dict(
                people=len({self.person_of[w] for w in domain}), windows=len(domain),
                common_windows=len(common),
                common_people=len({self.person_of[w] for w in common}),
                baseline_common_mae=stats(base_errs[w] for w in common)["mae"],
                budgets=rows)
        return out

    def report(self):
        held = [w for w in self.tests if self.person_of[w] not in self.fitted]
        later = [w for w in self.tests if self.future(w)]
        plain = [a for a, (_, s) in self.arms.items() if not s]
        splits = dict(held_out_people=self.split(held, plain),
                      future_days=self.split(later, list(self.arms)))
        calibration = self.calibration_report(later)
        roles = Counter(m["role"] for m in self.meta.values())
        missing = {}
        for name, value in splits.items():
            if value is None:
                missing[name] = "no test windows qualify"
        if len(self.conditions) < 2:
            missing["compression"] = "only one condition supplied"
        if not calibration:
            missing["calibration_duration"] = "no estimates with calibration_s above 0"
        if not any(s and (s["subgroups"] or any(c["subgroups"] for c in s["conditions"].values()))
                   for s in splits.values()):
            missing["subgroup_error"] = "no subgroup labels on scored windows"
        if not any(a["latency"]["n"] for s in splits.values() if s
                   for c in s["conditions"].values() for a in c["arms"].values()):
            missing["latency"] = "no latency_s values supplied"
        result = dict(
            schema=SCHEMA, baseline_method=self.baseline, baseline_condition=self.base,
            settings=dict(min_group_people=self.min_group, seed=self.seed,
                          resamples=self.resamples, within_bpm=WITHIN_BPM,
                          over_bpm=OVER_BPM,
                          min_people_for_interval=MIN_PEOPLE_FOR_INTERVAL),
            inputs=dict(
                records=len(self.records), people=len(set(self.person_of.values())),
                windows={r: roles.get(r, 0) for r in ("fit", "calibration", "test")},
                conditions=self.conditions, arms=list(self.arms),
                test_windows_without_reference=sum(
                    self.meta[w]["reference_bpm"] is None for w in self.tests),
                test_windows_excluded_in_sample=len(set(self.tests) - set(held) - set(later))),
            splits=splits, calibration=calibration, not_evaluated=missing)
        return rounded(result)


def rounded(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return value


def score(records, **options):
    return Bench(records, **options).report()
