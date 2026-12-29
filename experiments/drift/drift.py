"""Does a personal POS correction still help on later days?

Run from the repository root. `run` scores the locked arms and writes
results.json, `check` repeats that and compares, `show` prints its tables and
`try FILE:NAME` puts your own arm through the same gates on another seed.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import hashlib
import importlib.util
import json
from math import sqrt
import os
from pathlib import Path
from statistics import mean

import arms
import pilot
from worlds import LAST_DAY, WORLDS, Settings, person, simulate

HERE = Path(__file__).resolve().parent
SEED, DEVELOPMENT_SEED, PEOPLE = 80200, 1000, 2000
BENEFIT, LOSS, HARMED = 1.0, 0.25, 0.10     # BPM, BPM, share of people
METRICS = ("all", "week1", "week2", "week3", "week4", "rest", "active", "change")
MEDIANS = ("median first", "median spread")
MAIN = "twice weekly"

# Which later windows carry an audit label. State alternates between labels.
SCHEDULES = {
    "none": lambda w: False,
    "weekly": lambda w: w.day % 7 == 3 and w.state == ("rest" if w.day % 2 else "active"),
    "twice weekly": lambda w: (w.day % 7, w.state) in ((3, "rest"), (6, "active")),
    "daily": lambda w: w.state == ("rest" if w.day % 2 else "active"),
    "daily at rest": lambda w: w.state == "rest",
}
SAME_DAY = ("ridge first", "naive first", "robust first", "by_windows first", "shrunk first")
ROLLBACK = ["ridge first + rollback", "naive first + rollback", "shrunk first + rollback",
            "shrunk spread + rollback", "refit", "refit + rollback"]
PLAN = {
    "none": list(MEDIANS) + ["ridge first", "ridge spread", "naive first", "naive spread", "robust first",
                             "robust spread", "by_windows first", "shrunk first", "shrunk spread"]
    + ["%s %s %d" % (f, c, n) for f in ("naive", "shrunk") for c in ("first", "spread") for n in (2, 40)],
    "weekly": ROLLBACK,
    "twice weekly": ROLLBACK,
    "daily": ROLLBACK + list(arms.CHEATS),
    "daily at rest": ROLLBACK[1:4],
}
LEADING = {"none": ["x0.4 first"], MAIN: ROLLBACK[1:4]}
SHARES = ["x%g %s" % (share, layout) for layout in ("first", "spread") for share in (0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1)]
SWEEP = {"none": SHARES, MAIN: [name + " + rollback" for name in SHARES]}
VARIANTS = {
    "bias SD 2 BPM": Settings(bias_sd=2.0),
    "bias SD 6 BPM": Settings(bias_sd=6.0),
    "bias keeps 80% a day": Settings(keep=0.8),
    "bias keeps 95% a day": Settings(keep=0.95),
    "no POS outliers": Settings(outliers=0.0),
    "15% POS outliers": Settings(outliers=0.15),
    "later labels off by 3 BPM": Settings(audit_sd=3.0),
}


@lru_cache(None)
def find(name):
    """An arm by name, or a function from a file given as FILE:NAME."""
    path, colon, attribute = name.rpartition(":")
    if not colon:
        return arms.lookup(name)
    spec = importlib.util.spec_from_file_location("candidate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, attribute)


def mask(later, schedule):
    """Hide every reference except the scheduled audit labels."""
    labelled = SCHEDULES[schedule]
    return [w if w.role == "audit" and labelled(w) else w._replace(reference=None) for w in later]


def scorer(later):
    """Return a function from predictions to errors in BPM, one per metric.

    Errors are averaged within a date, then equally over dates. Every arm is
    scored on the same windows, those with both POS and a reference.
    """
    valid = {(w.day, w.slot): i for i, w in enumerate(later)
             if w.role == "score" and w.pos is not None and w.reference is not None}

    def weights(keep):
        keys, days = [k for k in valid if keep(k)], defaultdict(int)
        for day, _ in keys:
            days[day] += 1
        return {k: 1 / days[k[0]] / len(days) for k in keys}

    every = weights(lambda k: True)
    week = {k: v for n in range(4) for k, v in weights(lambda k: (k[0] - 4) // 7 == n).items()}
    state = {k: v for s in range(2) for k, v in weights(lambda k: k[1] // 2 == s).items()}
    rows = [(i, later[i].reference, every[k], week[k], state[k], 1 + (k[0] - 4) // 7, 5 + k[1] // 2)
            for k, i in valid.items()]
    pairs = []
    for (day, slot), v in weights(lambda k: k[1] < 2 and (k[0], k[1] + 2) in valid).items():
        a, b = valid[day, slot], valid[day, slot + 2]
        pairs.append((a, b, later[b].reference - later[a].reference, v))

    def errors(predictions):
        out = [0.0] * len(METRICS)
        for i, reference, over_all, over_week, over_state, w, s in rows:
            e = abs(predictions[i] - reference)
            out[0] += over_all * e
            out[w] += over_week * e
            out[s] += over_state * e
        out[7] = sum(v * abs(predictions[b] - predictions[a] - true) for a, b, true, v in pairs)
        return out
    return errors


def same_day_gain(name, history):
    """What the same fit seems to gain on the unused windows of day 1."""
    labels = arms.first(history)
    held = [w for w in arms.usable(history) if w.day == labels[0].day and w not in labels]
    guesses = find(name)(history, [w._replace(reference=None, role="score") for w in held])
    return mean(abs(w.pos - w.reference) - abs(g - w.reference) for w, g in zip(held, guesses))


def label(name, schedule):
    return name if schedule == "none" else "%s, %s" % (name, schedule)


def tally(job):
    """Sums of gains over raw POS for one block of people, by arm and world."""
    settings, seed, start, stop, plan, extra = job
    sums = {}

    def add(name, world, values, harmed=0):
        row = sums.setdefault((name, world), [0, 0, [0.0] * len(values), [0.0] * len(values)])
        row[0] += 1
        row[1] += harmed
        for i, v in enumerate(values):
            row[2][i] += v
            row[3][i] += v * v

    for index in range(start, stop):
        draws = person(seed, index)
        for world in WORLDS:
            history, later = simulate(draws, world, settings)
            errors = scorer(later)
            raw = errors([w.pos for w in later])
            medians = [errors(find(name)(history, later))[0] for name in MEDIANS]
            add("raw", world, raw)
            for schedule, names in plan.items():
                seen = mask(later, schedule)
                for name in names:
                    e = errors(find(name)(history, seen))
                    gain = [r - v for r, v in zip(raw, e)]
                    add(label(name, schedule), world, gain + [m - e[0] for m in medians], gain[0] <= -1)
            for name in extra:
                add("same day, " + name, world, [same_day_gain(name, history)])
    return sums


def merge(blocks):
    """Mean and half width of its 95% interval over people, for every metric.

    `harmed` is the share of people at least 1 BPM worse than raw POS.
    """
    total, out = {}, {}
    for sums in blocks:
        for key, (n, harmed, s, q) in sums.items():
            row = total.setdefault(key, [0, 0, [0.0] * len(s), [0.0] * len(s)])
            row[0] += n
            row[1] += harmed
            row[2] = [a + b for a, b in zip(row[2], s)]
            row[3] = [a + b for a, b in zip(row[3], q)]
    for (name, world), (n, harmed, s, q) in total.items():
        row = out.setdefault(name, {})[world] = {}
        for key, a, b in zip(METRICS + tuple("over " + m for m in MEDIANS), s, q):
            m = a / n
            half = 1.96 * sqrt(max(0.0, b / n - m * m) / (n - 1))
            row[key] = [m, half]
        if len(s) > len(METRICS):
            share = harmed / n
            row["harmed"] = [share, 1.96 * sqrt(share * (1 - share) / n)]
    return out


def score(pool, seed, people, plan, settings=Settings(), extra=(), block=25):
    return merge(pool.map(tally, [(settings, seed, start, min(people, start + block), plan, extra)
                                  for start in range(0, people, block)]))


def scramble(seen, day):
    """Alter everything a prediction for `day` must not depend on."""
    flip = {"rest": "active", "active": "rest"}
    return [w._replace(state=flip[w.state],
                       reference=w.reference + 40 if w.reference is not None and w.day >= day else w.reference,
                       pos=222 - w.pos if w.pos is not None and w.day > day else w.pos) for w in seen]


def leaks(job):
    """Count predictions that move with state tags, same-day labels or the future."""
    name, seed, people = job
    checked = moved = 0
    for world in ("persistent", "daily", "state_bias"):
        for index in range(people):
            history, later = simulate(person(seed, index), world)
            seen = mask(later, "daily")
            before = find(name)(history, seen)
            if [p is None for p in before] != [w.pos is None for w in seen]:
                raise ValueError("an arm must answer exactly where POS does")
            for day in (4, 5, 12, 20, LAST_DAY):
                after = find(name)(history, scramble(seen, day))
                same = [a == b for w, a, b in zip(seen, before, after) if w.day == day and w.role == "score"]
                checked += len(same)
                moved += same.count(False)
    return name, dict(checked=checked, moved=moved)


def worst(pairs):
    """The largest value with its world. Ties up to rounding noise go to the first."""
    return max(pairs, key=lambda pair: round(pair[0], 6))


def gates(worlds, moved):
    """Worst case of each requirement, taking the unfavourable 95% bound."""
    kept, empty = worlds["persistent"], worlds["no_pulse"]
    versus = ["over " + m for m in MEDIANS]
    benefit = min(kept[c][0] - kept[c][1] for c in ["all"] + versus)
    loss, loss_world = worst((c[s][1] - c[s][0], w) for w, c in worlds.items() for s in ("rest", "active"))
    harmed, harmed_world = worst((sum(c["harmed"]), w) for w, c in worlds.items())
    change, change_world = worst((c["change"][1] - c["change"][0], w) for w, c in worlds.items())
    blind = min(sum(empty[c]) for c in versus)
    rows = dict(benefit=[benefit >= BENEFIT, benefit, "persistent"], loss=[loss <= LOSS, loss, loss_world],
                harmed=[harmed <= HARMED, harmed, harmed_world], change=[change <= LOSS, change, change_world],
                no_pulse=[blind <= 0, blind, "no_pulse"], leakage=[moved == 0, moved, "scrambled"])
    return dict(qualifies=all(r[0] for r in rows.values()), **rows)


def pilot_table(pool, seed, people):
    total = {}
    for world, outliers, n, rows in pool.map(pilot.rates, [
            (world, outliers, seed, start, start + 100) for outliers in (0.08, 0.0)
            for world in pilot.PILOT_WORLDS for start in range(0, people, 100)]):
        for name, row in rows.items():
            cell = total.setdefault("outliers %g" % outliers, {}).setdefault(name, {}).setdefault(world, [0.0] * 5)
            for i, v in enumerate([n] + row):
                cell[i] += v
    return {o: {a: {w: dict(zip(("advance", "revised", "gain", "change"), (v / c[0] for v in c[1:])))
                    for w, c in worlds.items()} for a, worlds in names.items()} for o, names in total.items()}


def persistence_table(pool, seed, people, sizes=(1, 3, 11, 20)):
    days = defaultdict(list)
    for world, rows in pool.map(pilot.persistence_days, [
            (world, seed, start, start + 100) for world in ("persistent", "fades", "daily")
            for start in range(0, people, 100)]):
        days[world] += rows
    out = defaultdict(dict)
    for world, rows in days.items():
        for size in sizes:
            values = [pilot.persistence(rows[i:i + size]) for i in range(0, len(rows) - size + 1, size)]
            out[world]["1 person" if size == 1 else "%d people" % size] = dict(
                groups=len(values), mean=mean(values), above_half=mean(v > 0.5 for v in values))
    return dict(out)


def judge(pool, seed, people, plan, settings=Settings(), moved=None):
    """Gate results for every arm in a plan."""
    names = {label(n, s): n for s, group in plan.items() for n in group}
    table = score(pool, seed, people, plan, settings, SAME_DAY if plan is PLAN else ())
    moved = moved or {}
    return table, {key: gates(table[key], moved.get(name, {"moved": 0})["moved"]) for key, name in names.items()}


def evaluate(seed, people, workers):
    with ProcessPoolExecutor(workers) as pool:
        everyone = ["raw"] + list(dict.fromkeys(n for group in PLAN.values() for n in group))
        moved = dict(pool.map(leaks, [(name, seed, 20) for name in everyone]))
        table, gated = judge(pool, seed, people, PLAN, moved=moved)
        return rounded(dict(
            schema="mirrxor-drift/1", seed=seed, people=people, settings=Settings()._asdict(),
            limits=dict(benefit_bpm=BENEFIT, loss_bpm=LOSS, harmed_share=HARMED),
            gates=gated, leaks=moved, scores=table, pilot=pilot_table(pool, seed, people // 4),
            persistence=persistence_table(pool, seed, people),
            shares=judge(pool, seed, people, SWEEP)[1],
            sensitivity={label: judge(pool, seed, people // 2, LEADING, settings)[1]
                         for label, settings in VARIANTS.items()}))


def rounded(value):
    if isinstance(value, float):
        return round(value, 3) + 0.0    # no negative zero
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(v) for v in value]
    return value


def differences(got, want, path="results"):
    """Paths where two results differ by more than rounding."""
    if isinstance(want, dict) and isinstance(got, dict) and set(got) == set(want):
        return [d for k in want for d in differences(got[k], want[k], "%s / %s" % (path, k))]
    if isinstance(want, list) and isinstance(got, list) and len(got) == len(want):
        return [d for i, pair in enumerate(zip(got, want)) for d in differences(*pair, "%s[%d]" % (path, i))]
    if type(got) is type(want) is float:
        return [] if abs(got - want) < 0.0015 else [path]
    return [] if got == want else [path]


def dump(value, depth=0):
    """JSON with one line per innermost record, so diffs stay readable."""
    if isinstance(value, dict) and any(isinstance(v, dict) for v in value.values()):
        pad = " " * (depth + 1)
        body = ",\n".join(pad + json.dumps(k) + ": " + dump(v, depth + 1) for k, v in value.items())
        return "{\n" + body + "\n" + " " * depth + "}"
    return json.dumps(value, allow_nan=False)


def locked():
    """Names of locked files that no longer match lock.sha256."""
    lines = (HERE / "lock.sha256").read_text().split("\n")
    pairs = [line.split() for line in lines if line]
    return [name for digest, name in pairs
            if hashlib.sha256((arms.ROOT / name).read_bytes()).hexdigest() != digest]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("run", "check", "show", "try"))
    parser.add_argument("target", nargs="?", help="FILE:NAME, for try")
    parser.add_argument("--schedule", choices=SCHEDULES, default=MAIN, help="audit labels, for try")
    parser.add_argument("--seed", type=int, default=DEVELOPMENT_SEED, help="for try")
    parser.add_argument("--people", type=int, default=500, help="for try")
    parser.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1))
    args = parser.parse_args()
    results = HERE / "results.json"
    if args.mode == "try":
        if not args.target or ":" not in args.target:
            parser.error("try needs FILE:NAME")
        if args.seed == SEED:
            parser.error("seed %d is reserved for run and check" % SEED)
        moved = dict([leaks((args.target, args.seed, 20))])
        with ProcessPoolExecutor(args.workers) as pool:
            _, gated = judge(pool, args.seed, args.people, {args.schedule: [args.target]}, moved=moved)
        print(dump(rounded(gated)))
        return
    if args.mode == "show":
        import tables
        print(tables.render(json.loads(results.read_text())))
        return
    changed = locked()
    if changed:
        parser.exit(2, "differs from the lock: %s\n" % ", ".join(changed))
    got = evaluate(SEED, PEOPLE, args.workers)
    if args.mode == "run":
        results.write_text(dump(got) + "\n")
        print("wrote %s" % results.name)
        return
    wrong = differences(got, json.loads(results.read_text()))
    print("%d differences" % len(wrong), *wrong[:20], sep="\n")
    parser.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
