"""Does the guard keep the gain of a personal offset without the harm?

Run from the repository root. `run` scores the locked seed and writes
results.json, `check` repeats that and compares, `show` prints its tables.
Standard library only. Nothing is read or sent apart from files in this folder,
the drift trial and calibration/baseline.py.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from math import fsum, inf, nan, sqrt
import os
from pathlib import Path
import random

from guard import DAY, SPAN, Guard
from rivals import MAIN, PARTS, POLICIES, ROOT
from trajectories import CHANGE, SCENARIOS, Settings, person, simulate, twins

import drift  # the earlier trial, for its worlds and gates. rivals.py makes it importable

HERE = Path(__file__).resolve().parent
SEED, PEOPLE, STREAMS = 91300, 2000, 4000
UNGATED = "wrong Watch"             # nothing that trusts the Watch can pass it
CAMERA = ("swap", "new setup")      # a good offset turns bad while labels go on
MOVED = CAMERA + ("silence",)       # every scenario with a new bias on day 31
BURSTS = ("external", "reuse", "early bursts")
LIMITS = dict(benefit=1.0, over2=.05, over5=.01, loss=.25, harmed=.10, within10=.5, within25=.9,
              false_rollback=.05, false_start=.05, kept=.5)
FLOORS = ("benefit", "within10", "within25", "kept")    # limits to reach. The others are not to be passed
METRICS = ("gain", "gain_1", "gain_2", "over2_1", "over2_2", "over5_1", "over5_2", "harmed_1", "harmed_2",
           "changed_1", "changed_2")
VARIANTS = {
    "bias SD 2 BPM": Settings(bias_sd=2.0),
    "bias SD 6 BPM": Settings(bias_sd=6.0),
    "Watch error SD 4.5 BPM": Settings(watch_sd=4.5),
    "15% of readings miss": Settings(misses=.15),
    "one label a day": Settings(labels=(1, 1)),
    "labels on two days in seven": Settings(labelled=2 / 7),
    "half of good labels unproven": Settings(unproven=.5),
    "no bad label looks flawless": Settings(leak=0.0),
    "every bad label looks flawless": Settings(leak=1.0),
}
ARM = "%s:guarded" % (HERE / "arm.py")


def follow(policy, events, new_bias=None):
    """Score one policy on one trajectory.

    Returns the values of METRICS, then whether it ever changed readings, whether that ended
    for good, and for a policy that was live when day 31 began the labels delivered and
    days passed until it stopped (None if it never did) with whether it had to stop.
    """
    begin = CHANGE * DAY
    halves = [[0, [], 0, 0, 0], [0, [], 0, 0, 0]]
    was = ever = alarm = False
    at_change = stopped = None
    delivered = 0
    for time, kind, data, truth in events:
        if at_change is None and time >= begin:
            at_change = (policy.live, policy.offset)
        if kind == "window":
            shown, raw = policy.window(*data), data[1]
            if raw is not None:
                half = halves[time >= begin]
                worse = abs(shown - truth) - abs(raw - truth)
                half[0] += 1
                half[1].append(-worse)
                half[2] += worse > 2 + 1e-9     # an offset of exactly 2 BPM cannot do more harm than that
                half[3] += worse > 5 + 1e-9
                half[4] += shown != raw
        else:
            policy.label(*data)
            delivered += time >= begin
        live = policy.live
        if was and not live:
            alarm |= getattr(policy, "state", "frozen") != "shadow"
            if stopped is None and time >= begin:
                stopped = delivered, (time - begin) / DAY
        ever |= live
        was = live
    alarm |= ever and getattr(policy, "state", None) == "frozen"    # rejected in shadow after it had been live
    gains = [fsum(h[1]) / h[0] for h in halves]
    total = fsum(halves[0][1] + halves[1][1]) / (halves[0][0] + halves[1][0])
    shares = [halves[i][k] / halves[i][0] for k in (2, 3) for i in (0, 1)]
    changed = [h[4] / h[0] for h in halves]
    values = [total] + gains + shares + [float(g <= -1) for g in gains] + changed
    must = None
    if at_change[0]:
        offset = at_change[1]
        must = stopped, new_bias is not None and abs(new_bias - offset) - abs(new_bias) >= 1
    return values, ever, alarm, must


def tally(job):
    """Sums over one block of people for every policy and scenario."""
    settings, seed, start, stop, names, scenarios = job
    out = {}
    for index in range(start, stop):
        draws = person(seed, index)
        new_bias = settings.bias_sd * draws[0]["biases"][1]
        for scenario in scenarios:
            events = simulate(draws, scenario, settings)
            for name in names:
                policy = POLICIES[name]()
                if isinstance(policy, Guard):
                    policy.enroll(DAY)
                values, ever, alarm, must = follow(policy, events, new_bias if scenario in MOVED else None)
                row = out.setdefault((name, scenario), dict(n=0, sums=[0.0] * len(METRICS), squares=[0.0] * len(METRICS),
                                                            ever=0, alarm=0, live=0, stops=Counter()))
                row["n"] += 1
                row["sums"] = [a + b for a, b in zip(row["sums"], values)]
                row["squares"] = [a + b * b for a, b in zip(row["squares"], values)]
                row["ever"] += ever
                row["alarm"] += alarm
                if must is not None:
                    row["live"] += 1
                    if must[1] or scenario == "watch offset":
                        row["stops"][must[0] and (must[0][0], int(must[0][1]))] += 1
    return out


def share(hits, n):
    """A proportion with its 95% Wilson interval."""
    if not n:
        return [None, 0.0, 1.0, 0]
    z, p = 1.96, hits / n
    middle, half = p + z * z / (2 * n), z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [p, max(0.0, (middle - half) / (1 + z * z / n)), min(1.0, (middle + half) / (1 + z * z / n)), n]


def merge(blocks):
    """Mean and half width of its 95% interval over people, and shares with their intervals."""
    total = {}
    for block in blocks:
        for key, row in block.items():
            have = total.get(key)
            if have is None:
                total[key] = row
                continue
            for k in ("n", "ever", "alarm", "live"):
                have[k] += row[k]
            have["sums"] = [a + b for a, b in zip(have["sums"], row["sums"])]
            have["squares"] = [a + b for a, b in zip(have["squares"], row["squares"])]
            have["stops"] += row["stops"]
    out = {}
    for (name, scenario), row in total.items():
        n = row["n"]
        cell = {m: [s / n, 1.96 * sqrt(max(0.0, q / n - (s / n) ** 2) / (n - 1))]
                for m, s, q in zip(METRICS, row["sums"], row["squares"])}
        cell["ever"], cell["alarm"] = share(row["ever"], n), share(row["alarm"], row["ever"])
        cell["live"] = row["live"] / n
        if row["stops"]:
            pairs = sorted((k[0] if k else inf) for k, c in row["stops"].items() for _ in range(c))
            days = sorted((k[1] if k else inf) for k, c in row["stops"].items() for _ in range(c))
            cell["within10"] = share(sum(p <= 10 for p in pairs), len(pairs))
            cell["within25"] = share(sum(p <= 25 for p in pairs), len(pairs))
            at = lambda values, q: values[min(len(values) - 1, int(q * len(values)))]
            cell["pairs"] = [None if v == inf else v for v in (at(pairs, .5), at(pairs, .9))]
            cell["days"] = [None if v == inf else v for v in (at(days, .5), at(days, .9))]
        out.setdefault(name, {})[scenario] = cell
    return out


def score(pool, seed, people, names, scenarios=tuple(SCENARIOS), settings=Settings(), block=20):
    return merge(pool.map(tally, [(settings, seed, start, min(people, start + block), names, scenarios)
                                  for start in range(0, people, block)]))


def worst(pairs):
    """The largest value and where it is. Rounding noise does not decide ties."""
    return max(pairs, key=lambda pair: round(pair[0], 6))


def gates(cells):
    """Every requirement at the unfavourable end of its 95% interval, with the scenario that sets it."""
    kept = {s: c for s, c in cells.items() if s != UNGATED}

    def high(metric, sign=1):
        return worst((sign * c["%s_%d" % (metric, half)][0] + c["%s_%d" % (metric, half)][1], s)
                     for s, c in kept.items() for half in (1, 2))
    clean = kept["clean"]
    rows = dict(benefit=(clean["gain"][0] - clean["gain"][1], "clean"), over2=high("over2"), over5=high("over5"),
                loss=high("gain", -1), harmed=high("harmed"))
    for limit in ("within10", "within25"):
        # Nobody corrected means nobody to protect, so such a policy passes.
        rows[limit] = min((c[limit][1] if limit in c else 1.0, s) for s, c in kept.items() if s in CAMERA)
    rows["false_rollback"] = clean["alarm"][2] if clean["alarm"][3] else 0.0, "clean"
    rows["false_start"] = kept["daily"]["ever"][2], "daily"
    after = clean["gain_2"][0]      # what there is to keep on days 31 to 60
    rows["kept"] = min((((kept[s]["gain_2"][0] - kept[s]["gain_2"][1]) / after) if after > 0 else 1.0, s)
                       for s in BURSTS)
    out = {}
    for name, (value, where) in rows.items():
        good = value >= LIMITS[name] if name in FLOORS else value <= LIMITS[name]
        out[name] = [good, value, where]
    return dict(passes=all(r[0] for r in out.values()), **out)


def histories(job):
    """Gain and harm after day 31 in two histories no policy can tell apart."""
    seed, start, stop, names = job
    out = {}
    for index in range(start, stop):
        draws = person(seed, index)
        shift = 6 if draws[0]["watch"] >= .5 else -6
        pair = twins(draws, shift)
        for name in names:
            for which, events in zip(("camera", "Watch"), pair):
                policy = POLICIES[name]()
                if isinstance(policy, Guard):
                    policy.enroll(DAY)
                values = follow(policy, events)[0]
                row = out.setdefault((name, which), [0, 0.0, 0.0])
                row[0] += 1
                row[1] += values[METRICS.index("gain_2")]
                row[2] += values[METRICS.index("over2_2")]
    return out


def abuse(rng, events):
    """A trajectory with damaged, repeated, late, wide, contradictory and impossible events."""
    odd = (nan, inf, -inf, None, "72", True, [], -1, 1e18)
    out, ids = [], []
    for time, kind, data, _ in events:
        data = list(data)
        chance = rng.random()
        if kind == "label":
            ids.append(data[1])
            if chance < .04:
                data[int(6 * rng.random())] = odd[int(len(odd) * rng.random())]
            elif chance < .08:
                data[1] = ids[int(len(ids) * rng.random())]                 # another measurement's ID
            elif chance < .10:
                data[5] += 25 * (rng.random() - .5)
            elif chance < .12:
                data[3], data[4] = data[3] - 40 * rng.random(), data[4] + 40 * rng.random()
            elif chance < .14:
                data[0] += 2 * DAY * (rng.random() - .3)
        elif chance < .02:
            data[int(2 * rng.random())] = odd[int(len(odd) * rng.random())]
        elif chance < .04:
            data[0] += 400 * (rng.random() - .5)
        if rng.random() < .97:
            out.append((kind, tuple(data)))
        if rng.random() < .03:
            out.append((kind, tuple(data)))
        if rng.random() < .002:
            out.append(("reset", time))
    return out


DECISION = ("state", "reason", "fit", "days", "offset", "low", "high", "against", "misses", "first")


def invariants(job):
    """Count broken promises over streams of abuse. Every count should be zero."""
    seed, start, stop = job
    broken, seen = Counter(), Counter()
    for index in range(start, stop):
        rng = random.Random("%d/%d abuse" % (seed, index))
        names = list(SCENARIOS)
        # Every other stream has biases large enough to reach the limit on the offset.
        settings = Settings(bias_sd=(4.0, 12.0)[index % 2])
        events = simulate(person(seed, index), names[index % len(names)], settings)
        stream = abuse(rng, events)
        guard, fresh = Guard(), None
        guard.enroll(DAY)
        twin = Guard.load(guard.dump())
        counted, windows, frozen = set(), set(), False
        seen["streams"] += 1
        for kind, data in stream:
            seen["events"] += 1
            try:
                if kind == "reset":
                    guard.erase()
                    broken["erase"] += vars(guard) != vars(Guard())
                    guard.enroll(data)
                    fresh = Guard()
                    fresh.enroll(data)
                    twin = Guard.load(guard.dump())
                    counted, windows, frozen = set(), set(), False
                    seen["resets"] += 1
                elif kind == "window":
                    start_at, raw = data
                    shown = guard.window(start_at, raw)
                    same = shown is raw or shown == raw
                    broken["abstention"] += raw is None and shown is not None
                    if not same:
                        seen["corrected"] += 1
                        broken["not active"] += guard.state != "active"
                        broken["size"] += abs(shown - raw) > 10 + 1e-9 or not 42 <= shown <= 180
                        broken["range"] += not guard.low <= raw <= guard.high
                        broken["after freeze"] += frozen
                    broken["restart"] += repr(twin.window(start_at, raw)) != repr(shown)
                    if fresh:
                        broken["reset"] += repr(fresh.window(start_at, raw)) != repr(shown)
                else:
                    before = Guard.load(guard.dump())
                    said = guard.label(*data)
                    seen["label " + said] += 1
                    if said == "counted":
                        broken["measurement reused"] += data[1] in counted
                        broken["window reused"] += data[3] // SPAN in windows
                        broken["not eligible"] += data[2] != "eligible"
                        counted.add(data[1])
                        windows.add(data[3] // SPAN)
                    elif said not in ("mismatch", "conflict"):
                        if said not in ("off", "frozen", "malformed") and data[0] >= before.now:
                            before._advance(data[0])        # time may pass, nothing else may change
                        broken["refused label"] += any(getattr(before, k) != getattr(guard, k) for k in DECISION)
                    broken["restart"] += twin.label(*data) != said
                    if fresh:
                        broken["reset"] += fresh.label(*data) != said
                if frozen:
                    broken["left frozen"] += guard.state != "frozen"
                frozen = guard.state == "frozen"
                if rng.random() < .05:
                    twin = Guard.load(twin.dump())
            except Exception as error:      # nothing a camera or a Watch hands over may stop the display
                broken["raised " + type(error).__name__] += 1
    for state in ("abstention", "not active", "size", "range", "after freeze", "left frozen", "measurement reused",
                  "window reused", "not eligible", "refused label", "restart", "erase", "reset"):
        broken.setdefault(state, 0)
    return broken, seen


def drift_worlds(pool, seed, people):
    """The guard as an arm of the drift trial, through that trial's own worlds and gates."""
    moved = dict([drift.leaks((ARM, seed, 20))])
    table, gated = drift.judge(pool, seed, people, {"twice weekly": [ARM], "daily": [ARM]}, moved=moved)
    out = {}
    for key, value in gated.items():
        schedule = key.split(", ")[1]
        cells = table[key]
        out[schedule] = dict(gates=value, gain={w: cells[w]["all"][0] for w in cells})
    return out


def blocks(seed, count, size, *extra):
    return [(seed, start, min(count, start + size), *extra) for start in range(0, count, size)]


def evaluate(seed, people, streams, workers):
    with ProcessPoolExecutor(workers) as pool:
        scores = score(pool, seed, people, list(POLICIES))
        pairs = {}
        for block in pool.map(histories, blocks(seed, people // 2, 20, list(MAIN))):
            for key, row in block.items():
                pairs[key] = [a + b for a, b in zip(pairs.get(key, [0, 0.0, 0.0]), row)]
        broken, seen = Counter(), Counter()
        for b, s in pool.map(invariants, blocks(seed, streams, 20)):
            broken.update(b)
            seen.update(s)
        varied = {name: score(pool, seed, people // 2, ["guard"], settings=settings)["guard"]
                  for name, settings in VARIANTS.items()}
        return rounded(dict(
            schema="mirrxor-personal-guard/1", seed=seed, people=people, settings=Settings()._asdict(), limits=LIMITS,
            gates={name: gates(cells) for name, cells in scores.items()}, scores=scores,
            twins={name: {which: dict(gain=pairs[name, which][1] / pairs[name, which][0],
                                      over2=pairs[name, which][2] / pairs[name, which][0])
                          for which in ("camera", "Watch")} for name in MAIN},
            invariants=dict(broken=dict(sorted(broken.items())), seen=dict(sorted(seen.items()))),
            sensitivity={name: dict(gates=gates(cells), gain=cells["clean"]["gain"], ever=cells["clean"]["ever"],
                                    live=cells["clean"]["live"]) for name, cells in varied.items()},
            drift=drift_worlds(pool, seed, people // 2)))


def rounded(value):
    if isinstance(value, float):
        return round(value, 4) + 0.0    # no negative zero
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
        return [] if abs(got - want) < 0.00015 else [path]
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
    pairs = [line.split() for line in (HERE / "lock.sha256").read_text().splitlines() if line]
    return [name for digest, name in pairs
            if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("run", "check", "show"))
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    results = HERE / "results.json"
    if args.mode == "show":
        import report
        print(report.render(json.loads(results.read_text())))
        return
    changed = locked()
    if changed:
        parser.exit(2, "differs from the lock: %s\n" % ", ".join(changed))
    got = json.loads(json.dumps(evaluate(SEED, PEOPLE, STREAMS, args.workers)))
    if args.mode == "run":
        results.write_text(dump(got) + "\n")
        print("wrote %s" % results.name)
        return
    wrong = differences(got, json.loads(results.read_text()))
    print("%d differences" % len(wrong), *wrong[:20], sep="\n")
    parser.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
