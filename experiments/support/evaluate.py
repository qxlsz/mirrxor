"""Score the locked test in docs/wearables.md and write results.json. Takes under 20 s."""
import collections
import concurrent.futures
import datetime
import json
import math
import os
import pathlib
import random
import statistics

import support as s

RULES = ("live", "nearest", "inside", "interval")
ONE_WAY = {  # Histories that only rise or only fall
    "ramp 0.1 BPM/s": s.ramp(70, .1, 60), "ramp 0.3 BPM/s": s.ramp(70, .3, 60),
    "ramp 1 BPM/s": s.ramp(70, 1, 60), "step 5 BPM": s.stairs(70, [(0, 5)]),
    "step 10 BPM": s.stairs(70, [(0, 10)]), "step 20 BPM": s.stairs(70, [(0, 20)]),
    "recovery 30 s": s.recovery(70, 40, 30), "recovery 60 s": s.recovery(70, 40, 60),
    "recovery 120 s": s.recovery(70, 40, 120)}
OTHERS = {
    "steady": s.stairs(70, []), "breathing": s.breathing(70, 5, 5),
    "burst 4 s": s.stairs(70, [(0, 20), (4, -20)]), "burst 10 s": s.stairs(70, [(0, 20), (10, -20)])}
HISTORIES = {**ONE_WAY, **OTHERS}
ENDS = list(range(-60, 301))
NARROW = {"no early delays": dict(ahead=0), "no delays past 8 s": dict(back=8)}
LAGS = (0, 2, 15, 60)
COUNTS = ("labelled", "wrong", "moving", "moving_wrong", "range misses")
GUARDS = {f"inside, spread up to {limit} BPM": limit for limit in (1, 2, 3, 4, 6)}
RECOVERIES = 20
# Apple's 2024 paper, Table 2. Share of readings within 5 BPM sitting still and in intervals.
SITTING, MOVING = (5 / statistics.NormalDist().inv_cdf((1 + share) / 2) for share in (.98, .91))


def dates(cadence, offset):
    return [offset + cadence * k for k in range(-150 // cadence, 420 // cadence)]


def score(labels, pulse):
    """Compare labels, as {window end: BPM}, with the true mean rate of each window."""
    count, worst = collections.Counter(), 0
    for end, label in labels.items():
        true = pulse.mean(end - s.WINDOW, end)
        moving = abs(pulse.rate(end) - pulse.rate(end - s.WINDOW)) >= s.TOLERANCE
        wrong = abs(label - true) > s.TOLERANCE + 1e-9
        count.update(labelled=1, wrong=wrong, moving=moving, moving_wrong=moving and wrong)
        worst = max(worst, abs(label - true))
    return count, worst


def compare(job):
    """One history, support and cadence at ten offsets between readings and windows."""
    name, support, cadence = job
    pulse, rows, worst = HISTORIES[name], collections.defaultdict(collections.Counter), {}
    main_run = name in ONE_WAY and support in s.ALLOWED and cadence == 5
    quiet = {"interval": (0, ENDS[0]), "measured": (0, ENDS[0])}
    for offset in (i * cadence / 10 for i in range(10)):
        readings = s.read(pulse, support, dates(cadence, offset))
        answers = {"interval": {end: s.interval(readings, end) for end in ENDS}}
        for ablation, limits in NARROW.items() if main_run else ():
            answers[ablation] = {end: s.interval(readings, end, **limits) for end in ENDS}
        centre = (support.back - support.ahead) / 2
        if main_run:
            answers["measured"] = {end: s.interval(readings, end, back=math.ceil(centre + 2),
                                                   ahead=math.ceil(2 - centre)) for end in ENDS}
        labels = {rule: {end: a.label for end, a in found.items() if a.status == "ok"}
                  for rule, found in answers.items()}
        labels["live"] = {end: label for end, label in
                          s.live(readings, [ENDS[0] - 1] + ENDS).items() if end in answers["interval"]}
        found = {rule: {end: getattr(s, rule)(readings, end) for end in ENDS}
                 for rule in ("nearest", "inside")}
        for guard, spread in GUARDS.items() if main_run else ():
            found[guard] = {end: s.inside(readings, end, spread=spread) for end in ENDS}
        for rule, given in found.items():
            labels[rule] = {end: label for end, label in given.items() if label is not None}
        for rule, found in labels.items():
            count, error = score(found, pulse)
            rows[rule] += count
            worst[rule] = max(worst.get(rule, 0), error)
        for rule, found in answers.items():
            for end, a in found.items():
                if a.low is not None:
                    true = pulse.mean(end - s.WINDOW, end)
                    rows[rule]["range misses"] += not a.low - 1e-9 <= true <= a.high + 1e-9
        for rule in quiet.keys() & answers.keys():
            withheld = [end for end, a in answers[rule].items() if a.status == "changing"]
            seconds, last = quiet[rule]
            quiet[rule] = max(seconds, len(withheld)), max([last] + withheld)
    return job, {rule: dict(rows[rule], worst=worst[rule]) for rule in rows}, quiet


def random_run(seed):
    """A random rise or fall read at uneven times with random weights. Return counts."""
    rng = random.Random(f"weights/{seed}")
    sign = 1 if seed % 2 else -1
    pulse = s.stairs(90, [(rng.uniform(-60, 80), sign * rng.expovariate(1 / 4))
                          for _ in range(rng.randint(1, 12))])
    at, pairs = -90.0, []
    while at < 110:
        looks = [(rng.random(), rng.uniform(at - s.BACK, at + s.AHEAD)) for _ in range(6)]
        pairs.append((at, sum(w * pulse.rate(t) for w, t in looks) / sum(w for w, _ in looks)))
        at += rng.uniform(1, rng.choice((6, 34)))
    readings, count = s.Readings(pairs), collections.Counter()
    for end in range(-30, 80, 5):
        a, true = s.interval(readings, end), pulse.mean(end - s.WINDOW, end)
        count[a.status] += 1
        count["range misses"] += a.low is not None and not a.low - 1e-9 <= true <= a.high + 1e-9
        count["wrong"] += a.status == "ok" and abs(a.label - true) > s.TOLERANCE + 1e-9
    return count


def sitting(job):
    """A steady pulse with Apple's published error, scored on windows that do not overlap."""
    cadence, seed = job
    rng, pulse = random.Random(f"sitting/{cadence}/{seed}"), OTHERS["steady"]
    readings = s.read(pulse, s.ALLOWED[0], [cadence * k + rng.uniform(0, 1) for k in range(
        -60 // cadence, 1300 // cadence)], lambda: rng.gauss(0, SITTING))
    ends, count = list(range(20, 1201)), collections.Counter()
    labels = {"live": s.live(readings, ends)}
    grid = ends[::s.WINDOW]
    for rule in ("nearest", "inside"):
        labels[rule] = {end: getattr(s, rule)(readings, end) for end in grid}
    labels["interval"] = {end: s.interval(readings, end).label for end in grid}
    for guard, spread in GUARDS.items():
        labels[guard] = {end: s.inside(readings, end, spread=spread) for end in grid}
    for rule, found in labels.items():
        found = {end: label for end, label in found.items() if label is not None}
        count[cadence, rule, "right"] = len(found) - score(found, pulse)[0]["wrong"]
        count[cadence, rule, "labelled"] = len(found)
    count[cadence, "windows"] = len(grid)
    return count


def sitting_down(job):
    """The two minutes after sitting down, with the same published error on every reading."""
    tau, support, seed = job
    rng, pulse = random.Random(f"down/{tau}/{support.name}/{seed}"), s.recovery(70, 40, tau)
    offset = rng.uniform(0, 5)
    readings = s.read(pulse, support, dates(5, offset), lambda: rng.gauss(0, SITTING))
    ends, count = list(range(20, 121)), collections.Counter()
    labels = {rule: {end: getattr(s, rule)(readings, end) for end in ends}
              for rule in ("nearest", "inside")}
    labels["live"] = s.live(readings, ends)
    labels["interval"] = {end: s.interval(readings, end).label for end in ends}
    for rule, found in labels.items():
        scored, _ = score({end: v for end, v in found.items() if v is not None}, pulse)
        count[rule, "labelled"] = scored["labelled"]
        count[rule, "wrong"] = scored["wrong"]
    count["windows"] = len(ends)
    return count


def bench(job):
    """Can seated recoveries beside a chest strap show which moment a reading describes?

    Each recovery is a minute of walking pulse, then two minutes of sitting. The strap gives the
    true rate. Slide it past the readings and keep the delay with the least squared error, after
    removing any constant difference. Return whether that delay is within 2 s of the truth after
    one recovery, after two and so on.
    """
    spread, seed = job
    rng, found = random.Random(f"bench/{seed}"), []
    width, late = rng.choice((0, 5, 8, 20)), rng.uniform(0, 15)
    support = s.Support("", late + width, -late)
    delays = [i / 2 for i in range(-10, 91)]
    count, sums, squares = 0, [0.0] * len(delays), [0.0] * len(delays)
    for _ in range(RECOVERIES):
        pulse = s.recovery(70, rng.uniform(20, 40), rng.uniform(30, 120))
        readings = s.read(pulse, support, [5 * k + rng.uniform(-.5, .5) for k in range(-11, 24)],
                          lambda: rng.gauss(0, spread))
        count += len(readings.dates)
        for date, value in zip(readings.dates, readings.values):
            # Areas half a second apart, so entries i and i + 10 bound the 5 s around each delay.
            areas = [pulse.area(date + 7.5 - i / 2) for i in range(len(delays) + 10)]
            for i, (after, before) in enumerate(zip(areas, areas[10:])):
                gap = value - (after - before) / 5
                sums[i] += gap
                squares[i] += gap * gap
        best = min(range(len(delays)), key=lambda i: squares[i] / count - (sums[i] / count) ** 2)
        found.append(abs(delays[best] - (late + width / 2)) <= 2)
    return spread, found


def line(date, bpm):
    """The two fields the app sends today."""
    moment = datetime.datetime(2026, 1, 2, tzinfo=datetime.timezone.utc)
    return f"{(moment + datetime.timedelta(seconds=date)).isoformat(timespec='milliseconds')},{bpm!r}"


def need():
    """Gate 1. Identical lines from two histories, and how far apart their window means are.

    Up to twice the tolerance, a label halfway between would still be right for both.
    """
    rows = {}
    for tau in (30, 60, 120):
        for support in s.ALLOWED[1:4]:
            (slow, one), (fast, two) = s.twins(support, s.recovery(70, 40, tau), dates(5, 0))
            same = ([line(*r) for r in zip(one.dates, one.values)]
                    == [line(*r) for r in zip(two.dates, two.values)])
            apart = max(abs(slow.mean(end - 20, end) - fast.mean(end - 20, end))
                        for end in range(-10, 90, 2))
            rows[f"{support.name}, recovery {tau} s"] = dict(
                identical=same, bpm_apart=round(apart, 2), undecidable=apart > 2 * s.TOLERANCE)
    return rows


def delays():
    """Seconds of pulse change between a label and the true mean, on a long steady climb."""
    climb, rows = s.ramp(70, 1, 400), {}
    for support in s.ALLOWED:
        found = collections.defaultdict(list)
        for offset in (i / 2 for i in range(10)):
            readings, ends = s.read(climb, support, dates(5, offset)), list(range(99, 301))
            labels = {rule: {end: getattr(s, rule)(readings, end) for end in ends[1:]}
                      for rule in ("nearest", "inside")}
            labels["live"] = {end: v for end, v in s.live(readings, ends).items() if end > ends[0]}
            for lag in LAGS[1:]:  # Mistake the arrival for the date
                late = s.Readings((date + lag, v) for date, v in zip(readings.dates, readings.values))
                labels[f"live by arrival {lag} s late"] = {
                    end: v for end, v in s.live(late, ends).items() if end > ends[0]}
            for rule, values in labels.items():
                found[rule] += [v - climb.mean(end - 20, end) for end, v in values.items()]
        rows[support.name] = {rule: [round(min(v), 1), round(max(v), 1)] for rule, v in found.items()}
    return rows


def transport():
    """Gate 4. Deliver the same readings late, one at a time, and keep each first answer."""
    pulse, support = ONE_WAY["recovery 60 s"], s.ALLOWED[3]
    offline = s.read(pulse, support, dates(5, 1.5))
    wanted = {end: s.interval(offline, end) for end in ENDS}
    rows = {}
    for lag in LAGS:
        given, waits, changed, pending = {}, [], 0, list(ENDS)
        for count in range(2, len(offline.dates) + 1):
            seen = s.Readings(zip(offline.dates[:count], offline.values[:count]))
            for end in list(pending):
                answer = s.interval(seen, end)
                if answer.status != "waiting":
                    given[end] = answer
                    waits.append(offline.dates[count - 1] + lag - end)
                    pending.remove(end)
            if count % 20 == 0:
                changed += sum(s.interval(seen, end) != a for end, a in given.items())
        rows[lag] = dict(same_answers=given == wanted, changed_later=changed,
                         wait_after_window_s=[round(min(waits), 1), round(max(waits), 1)])
    return rows


def spectral_watch(job):
    """Repeat the comparison with a Watch built like Apple's patent, without any averaging.

    Each reading is the strongest peak in the pulse wave of the seconds before its date.
    """
    name, seconds = job
    pulse, count, worst = ONE_WAY[name], collections.Counter(), collections.Counter()
    for offset in range(5):
        readings = s.Readings((date, s.spectral(pulse, date - seconds, date))
                              for date in range(offset - 65, 190, 5))
        ends = list(range(-30, 160))
        labels = {rule: {end: getattr(s, rule)(readings, end) for end in ends}
                  for rule in ("nearest", "inside")}
        labels["live"] = s.live(readings, ends)
        answers = {end: s.interval(readings, end) for end in ends}
        labels["interval"] = {end: a.label for end, a in answers.items() if a.status == "ok"}
        for rule, found in labels.items():
            scored, error = score(found, pulse)
            count[rule, "labelled"] += scored["labelled"]
            count[rule, "wrong"] += scored["wrong"]
            worst[rule] = max(worst[rule], error)
        for end, a in answers.items():
            true = pulse.mean(end - s.WINDOW, end)
            worst["outside range"] = max(worst["outside range"], a.low - true, true - a.high)
    return job, count, worst


def camera_gap(name):
    """How far a noise-free camera lands from the true mean of its own window."""
    pulse = HISTORIES[name]
    return round(max(abs(s.camera(pulse, end) - pulse.mean(end - s.WINDOW, end))
                     for end in range(-10, 100)), 1)


def main():
    jobs = [(name, support, cadence) for name in HISTORIES for support in s.ALLOWED
            for cadence in (5, 30)] + [(name, support, 5) for name in ONE_WAY for support in s.BEYOND]
    with concurrent.futures.ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        parts = {"need": pool.submit(need), "delays_s": pool.submit(delays),
                 "transport": pool.submit(transport)}
        compared = pool.map(compare, jobs, chunksize=2)
        gaps = pool.map(camera_gap, HISTORIES)
        peaks = pool.map(spectral_watch, [(name, seconds) for name in ONE_WAY for seconds in (8, 20)])
        wild = pool.map(random_run, range(2000), chunksize=50)
        still = pool.map(sitting, [(c, seed) for c in (5, 30) for seed in range(200)], chunksize=10)
        down = pool.map(sitting_down, [(tau, support, seed) for tau in (30, 60, 120)
                                       for support in s.ALLOWED for seed in range(40)], chunksize=10)
        sessions = pool.map(bench, [(spread, seed) for spread in (SITTING, MOVING)
                                    for seed in range(200)], chunksize=5)
        compared = {job: found for job, *found in compared}
        wild = sum(wild, collections.Counter())
        still = sum(still, collections.Counter())
        down = sum(down, collections.Counter())
        settled = collections.defaultdict(list)
        for spread, found in sessions:
            settled[spread].append(found)
        gaps, peaks = dict(zip(HISTORIES, gaps)), list(peaks)
        results = {"tolerance_bpm": s.TOLERANCE, **{k: part.result() for k, part in parts.items()}}

    def pick(names, supports, cadence, rule):
        """Pool one rule's counts and keep its worst error."""
        rows = [compared[name, support, cadence][0][rule] for name in names for support in supports]
        return {**{key: sum(row.get(key, 0) for row in rows) for key in COUNTS},
                "worst": round(max(row["worst"] for row in rows), 2)}

    def silence(name, cadence, rule):
        """Most windows withheld around one change, and when after it the last one ends."""
        runs = [compared[name, support, cadence][1][rule] for support in s.ALLOWED]
        seconds, last = (max(run[i] for run in runs) for i in (0, 1))
        return dict(windows_withheld=seconds, last_ends_s=last if seconds else None)

    for cadence in (5, 30):
        results[f"every {cadence} s"] = {name: {
            **{rule: pick([name], s.ALLOWED, cadence, rule)["worst"] for rule in RULES},
            **silence(name, cadence, "interval")} for name in HISTORIES}
        results[f"every {cadence} s"]["all one-way"] = {
            rule: pick(ONE_WAY, s.ALLOWED, cadence, rule)
            for rule in RULES + (tuple(NARROW) + tuple(GUARDS) if cadence == 5 else ())}
    results["once the delay is known within 2 s"] = {name: {
        "interval": pick([name], s.ALLOWED, 5, "measured")["worst"],
        **silence(name, 5, "measured")} for name in ONE_WAY}
    results["beyond the range"] = {x.name: pick(ONE_WAY, [x], 5, "interval") for x in s.BEYOND}
    results["by support"] = {x.name: {rule: pick(ONE_WAY, [x], 5, rule)["worst"] for rule in RULES}
                             for x in s.ALLOWED}
    results["a Watch that picks a spectral peak"] = {f"{seconds} s before": {
        **{rule: dict(wrong=sum(c[rule, "wrong"] for (_, x), c, _ in peaks if x == seconds),
                      labelled=sum(c[rule, "labelled"] for (_, x), c, _ in peaks if x == seconds),
                      worst=round(max(w[rule] for (_, x), _, w in peaks if x == seconds), 2))
           for rule in RULES},
        "true mean outside range by": round(max(
            w["outside range"] for (_, x), _, w in peaks if x == seconds), 2)} for seconds in (8, 20)}
    results["defeats interval support"] = {
        name: {x.name: pick([name], [x], 5, "interval") for x in s.ALLOWED}
        for name in ("breathing", "burst 4 s", "burst 10 s")}
    results["random rises and falls"] = {key: wild[key] for key in (
        "ok", "changing", "waiting", "gap", "range misses", "wrong")}
    results["sitting still with published error"] = {
        "spread_bpm": round(SITTING, 3), **{f"every {c} s": {rule: {
            "labelled": round(still[c, rule, "labelled"] / still[c, "windows"], 4) if rule != "live"
            else None,
            "right": round(still[c, rule, "right"] / still[c, rule, "labelled"], 4)}
            for rule in RULES + tuple(GUARDS)} for c in (5, 30)}}
    results["two minutes after sitting down, with published error"] = {rule: {
        "labelled": round(down[rule, "labelled"] / down["windows"], 4) if rule != "live" else None,
        "wrong": round(down[rule, "wrong"] / down[rule, "labelled"], 4)} for rule in RULES}
    results["camera_vs_window_mean_bpm"] = gaps
    results["bench, share within 2 s"] = {f"error spread {spread:.2f} BPM": {
        n + 1: sum(found[n] for found in runs) / len(runs) for n in range(RECOVERIES)}
        for spread, runs in settled.items()}

    main_run, still_run = (results[k] for k in ("every 5 s", "sitting still with published error"))
    pooled = main_run["all one-way"]
    results["gates"] = {
        "1 need": all(row["identical"] for row in results["need"].values())
        and results["need"]["20 s before, recovery 60 s"]["undecidable"],
        "2 a point rule suffices": any(
            pooled[rule]["worst"] <= s.TOLERANCE for rule in ("live", "nearest", "inside")),
        "3 interval safety": not any((
            pooled["interval"]["range misses"], pooled["interval"]["wrong"],
            results["every 30 s"]["all one-way"]["interval"]["range misses"],
            results["every 30 s"]["all one-way"]["interval"]["wrong"],
            wild["range misses"], wild["wrong"])),
        "4 transport": all(row["same_answers"] and not row["changed_later"]
                           for row in results["transport"].values()),
        "5 availability": {k: still_run[k]["interval"]["labelled"] >= .9
                           and still_run[k]["interval"]["right"] >= .95
                           for k in ("every 5 s", "every 30 s")},
        "6 power": {name: {"range misses": pooled[name]["range misses"], "wrong": pooled[name]["wrong"]}
                    for name in NARROW}}
    pathlib.Path(__file__).with_name("results.json").write_text(json.dumps(results, indent=1) + "\n")
    return results


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))
