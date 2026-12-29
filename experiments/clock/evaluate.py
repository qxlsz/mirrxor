"""Run the locked comparison in PLAN.md and write results.json. Takes about 15 s."""
import collections
import concurrent.futures
import json
import math
import os
import pathlib

import clockmatch
import matchers
import synthetic

# Seeds per scenario: compared, replayed, compared and replayed with a guard removed.
SEEDS, REPLAYED, UNGUARDED, UNREPLAYED = 200, 10, 50, 2
MATCHERS = ("arrival", "anchor", "wall", "mac_only", "midpoint", "interval")
YIELD = {"steady": .9, "combined": .6}  # every other scenario needs .8


class OneWay(clockmatch.Run):
    """Trust the smallest delay seen as if it were zero, with no lower bound."""

    def on_mac(self, earliest, latest):
        return earliest + self.greatest.at(earliest), latest + self.greatest.at(latest)


class NoDrift(clockmatch.Run):
    """Treat both devices as if they counted seconds at the same rate."""

    def contradicts(self):
        return self.conflict or (max((b for _, b in self.lower), default=-math.inf)
                                 > min((b for _, b in self.upper), default=math.inf))

    def on_mac(self, earliest, latest):
        return (earliest + max((b for _, b in self.lower), default=-math.inf),
                latest + min((b for _, b in self.upper), default=math.inf))


class NoStepSearch(clockmatch.Run):
    """Date each reading with only the clock pair from the moment the app got it."""

    def measured(self):
        spans, _ = super().measured()
        for number, span in spans.items():
            if span != clockmatch.REPEAT:
                reading = self.readings[number]
                at = reading.noted - (reading.noted_wall - reading.stamp)
                spans[number] = at - clockmatch.TICK, at + clockmatch.TICK
        return spans, []


class NoRepeats(clockmatch.Run):
    """Count a measurement again when the app reads it again."""

    def measured(self):
        (spans, late), last = super().measured(), None
        for number in sorted(spans):
            spans[number] = last if spans[number] == clockmatch.REPEAT else spans[number]
            last = spans[number]
        return spans, late


class NoWaiting(clockmatch.Matcher):
    """Label from whatever has arrived, without a later reading or a complete count."""

    def _label(self, start, end, runs):
        edges = self._edges(start, end)
        if isinstance(edges, str):
            return clockmatch.Window(edges, [])
        opens, closes = edges
        known = [p for placed, _ in filter(None, runs) for p in placed.values()
                 if isinstance(p, clockmatch.Placed)]
        return clockmatch.Window("ok", [p for p in known if p.earliest >= opens[1]
                                        and p.latest < closes[0]])


def on_uptime(trace):
    """Stamp every Mac event, replies included, with uptime, which stops in sleep."""
    events, replied = [], {}
    for kind, seen, run, body in trace.events:
        if kind == "ping":
            sent, answered, echo = body
            replied[answered] = answered - seen.continuous + seen.uptime
            body = sent, replied[answered], echo and (replied[echo[0]], echo[1])
        events.append((kind, seen._replace(continuous=seen.uptime), run, body))
    return trace._replace(events=events)


GUARDS = {
    "lower time bound": (clockmatch.Matcher, OneWay, None),
    "drift allowance": (clockmatch.Matcher, NoDrift, None),
    "clock-step search": (clockmatch.Matcher, NoStepSearch, None),
    "repeat handling": (clockmatch.Matcher, NoRepeats, None),
    "sleep-counting Mac time": (clockmatch.Matcher, clockmatch.Run, on_uptime),
    "waiting for a later reading": (NoWaiting, clockmatch.Run, None),
}


def without(guard, trace, self_check=True):
    """The trace and matcher with one guard removed, and optionally the contradiction check."""
    matcher_class, run_class, change = GUARDS[guard]
    if not self_check:
        run_class = type("Unchecked", (run_class,), {"contradicts": lambda self: self.conflict})
    matcher = matcher_class()
    matcher.runs = collections.defaultdict(run_class)
    return change(trace) if change else trace, matcher


def replay(trace, matcher=None):
    """Relabel after every tenth line. Count labels that later change or disappear."""
    matcher, seen, lines, checks, changed = matcher or clockmatch.Matcher(), {}, 0, 0, 0
    for event in trace.events:
        matchers.feed(matcher, event)
        lines += event[0] != "clocks"
        if event[0] != "clocks" and lines % 10 == 0:
            now = matchers.labels(matcher, trace)
            changed += sum(now.get(window) != keys for window, keys in seen.items())
            checks += len(seen)
            seen.update(now)
    return checks, changed


def round_trip(trace):
    """Shortest exchange in the session, the least offset uncertainty any method can have."""
    sent, best = {}, math.inf
    for kind, seen, run, body in trace.events:
        if kind == "ping":
            sent[run, body[1]] = body[0], seen.continuous
            if body[2]:
                (t1, t2), (t3, t4) = sent[run, body[2][0]], body[2]
                best = min(best, (t4 - t1) - (t3 - t2))
    return best


def session(job):
    scenario, seed = job
    trace = synthetic.simulate(scenario, seed)
    found = {name: synthetic.score(trace, getattr(matchers, name)(trace)) for name in MATCHERS}
    guards = {(guard, check): synthetic.score(
        trace, matchers.interval(*without(guard, trace, check)))[0]
        for guard in GUARDS for check in (True, False) if seed < UNGUARDED}
    for guard in GUARDS if seed < UNREPLAYED else ():
        guards[guard, True]["changed"] = replay(*without(guard, trace))[1]
    return (scenario, found, guards, replay(trace) if seed < REPLAYED else (0, 0),
            round_trip(trace))


def summary(counts, errors):
    errors = sorted(errors)
    row = {key: counts[key] for key in ("labelled", "labelled_eligible", "wrong", "misplaced",
                                        "repeated", "slept")}
    row["yield"] = round(counts["labelled_eligible"] / counts["eligible"], 4)
    row["over_5_bpm"] = sum(error > 5 for error in errors)
    row["worst_bpm_error"] = round(errors[-1], 1) if errors else None
    return row


def main():
    counts = collections.defaultdict(collections.Counter)
    errors = collections.defaultdict(list)
    guards, final, trips = collections.defaultdict(collections.Counter), collections.Counter(), []
    jobs = [(scenario, seed) for scenario in synthetic.SCENARIOS for seed in range(SEEDS)]
    with concurrent.futures.ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        for scenario, found, broken, (checks, changed), trip in pool.map(session, jobs, chunksize=5):
            for name, (count, error) in found.items():
                counts[scenario, name] += count
                errors[scenario, name] += error
            for name, count in broken.items():
                guards[name] += count
            final.update(checked=checks, changed=changed)
            trips.append((trip, found["interval"][0]))

    results = {"sessions": len(jobs), "seeds": SEEDS, "scenarios": {}}
    for scenario in synthetic.SCENARIOS:
        total = counts[scenario, "interval"]
        results["scenarios"][scenario] = dict(
            windows=total["windows"], eligible=total["eligible"],
            best_yield_without_guessing=round(total["resolvable"] / total["eligible"], 4),
            **{name: summary(counts[scenario, name], errors[scenario, name])
               for name in MATCHERS})

    pair = synthetic.twins()
    views = [[(kind, seen) + ((body[1], body[2]) if kind == "reading" else ())
              for kind, seen, _, body in trace.events] for trace in pair]
    results["decisive_pair"] = {
        "current_line_identical": views[0] == views[1],
        "truth_differs": pair[0].measured_in != pair[1].measured_in,
        "misplaced": {name: [synthetic.score(t, getattr(matchers, name)(t))[0]["misplaced"]
                             for t in pair] for name in MATCHERS}}
    results["finality"] = dict(final)
    results["guards_removed"] = {guard: {
        "self_check_on" if check else "self_check_off": {
            key: guards[guard, check][key]
            for key in ("labelled", "wrong", "misplaced", "repeated", "slept")}
        for check in (True, False)} for guard in GUARDS}
    for guard in GUARDS:
        results["guards_removed"][guard]["labels_changed_later"] = guards[guard, True]["changed"]
    results["yield_by_round_trip_s"] = {}
    for low, high in ((0, .1), (.1, .5), (.5, 1), (1, 2)):
        group = [count for trip, count in trips if low <= trip < high]
        eligible = sum(count["eligible"] for count in group)
        if eligible:
            results["yield_by_round_trip_s"][f"{low}-{high}"] = {
                "sessions": len(group),
                "yield": round(sum(c["labelled_eligible"] for c in group) / eligible, 4)}

    found = results["scenarios"]
    safe = [found[s]["interval"][key] for s in found for key in
            ("wrong", "misplaced", "repeated", "slept")]
    results["gates"] = {
        "1 safety": not any(safe),
        "2 yield": {s: found[s]["interval"]["yield"] >= YIELD.get(s, .8) for s in found},
        "3 finality": final["changed"] == 0 and final["checked"] > 0,
        "4 need": (results["decisive_pair"]["current_line_identical"]
                   and results["decisive_pair"]["truth_differs"]
                   and found["watch_jump"]["wall"]["wrong"] > 0),
        "5 power": {guard: guards[guard, True]["wrong"] > 0 or guards[guard, True]["changed"] > 0
                    for guard in GUARDS}}
    path = pathlib.Path(__file__).with_name("results.json")
    path.write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps(results["gates"], indent=1))
    for scenario in found:
        row = found[scenario]
        print(f"{scenario:10} eligible {row['eligible']:5}  best "
              f"{row['best_yield_without_guessing']:.1%}  " + "  ".join(
            f"{name} {row[name]['yield']:.1%}/{row[name]['wrong']}w" for name in MATCHERS))


if __name__ == "__main__":
    main()
