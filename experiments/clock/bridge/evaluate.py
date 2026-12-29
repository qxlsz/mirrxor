"""Run the locked two-hop comparison in PLAN.md and write results.json. Takes about 30 s on 12 cores.

Run from experiments/clock with: python3 -m bridge.evaluate
"""
import collections
import concurrent.futures
import json
import math
import os
import pathlib

import clockmatch
import evaluate as trial7

from bridge import bounds, simulate, wire, walks

SEEDS, GUARDED, SWEPT = range(200, 400), range(200, 250), range(1050, 1100)  # 0-199 failed, see PLAN.md
RIVALS = ("today", "prompt echo", "held echo", "midpoint", "root distance", "two-hop")
SWEEP = tuple(range(10, 151, 10))
AHEAD = (-5, -1, -.1, 0, .02, .05, .1, 1, 5)
TIDY, DISORDERLY = 1334, 50000  # schedules of three and of four walks


# One check removed from the bounds at a time.

class NoLimit(bounds.Bridge):
    limit = math.inf


class NoReplies(bounds.Bridge):
    hop = trial7.OneWay  # takes the quickest message as instant


class NoDrift(bounds.Bridge):
    hop = trial7.NoDrift


class NoContradictions(bounds.Bridge):
    least = -math.inf


class NoSteps(bounds.Bridge):
    def _measured(self, walk, date, sent, wall):
        at = (date - wall + sent) * 1e-6
        return at - bounds.PAIR, at + bounds.PAIR


class NoIDs(bounds.Bridge):
    """Every Watch clock looks like one clock, and so do every phone clock and every Mac clock."""

    def receive(self, data, received):
        line = wire.decode("phone_line", data)
        line["phone"] = "0" * 16
        if "heard" in line:
            line["heard"]["mac"] = self.mac
        if "relay" in line:
            line["relay"]["message"]["walk"] = "0" * 16
            if "heard" in line["relay"]["message"]:
                line["relay"]["message"]["heard"]["phone"] = "0" * 16
        super().receive(wire.encode("phone_line", line), received)


GUARDS = {"delay limit": NoLimit, "replies": NoReplies, "clock-step check": NoSteps, "drift allowance": NoDrift,
          "contradiction check": NoContradictions, "clock IDs": NoIDs}


def collect(receiver, kind=bounds.Bridge):
    bridge = kind(receiver.mac)
    for data, received, _ in receiver.lines:
        bridge.receive(data, received)
    return bridge


def judged(bridge, receiver, true):
    """Pair each reading's timing with its true time and its error, which is None if it was refused."""
    readings = bridge.readings
    for key, timing in bridge.timings().items():
        truth = receiver.clock.seconds(true[key[1], readings[key][0]])
        yield key, timing, truth, timing.at - truth if isinstance(timing, bounds.Provisional) else None


# The other ways to time a reading. Each gets everything the simulated phone could have known.

def best(exchanges, at):
    """Largest error and offset at the best exchange, by the NTP formulas plus ageing."""
    return min((((t4 - t1) - (t3 - t2)) / 2 + clockmatch.DRIFT * abs(at - t1), ((t2 - t1) + (t3 - t4)) / 2)
               for t1, t2, t3, t4 in exchanges)


def midpoint(trace, mac, walk, at):
    """Return (time, largest error) from the best exchange on each hop, or None without one."""
    found = []
    for (name, phone), exchanges in trace.radio.items():
        if name == walk and trace.lan.get((phone, mac)):
            error, offset = best(exchanges, at)
            more, further = best(trace.lan[phone, mac], at + offset)
            found.append((error + more, at + offset + further))
    return min(found)[::-1] if found else None


def echo(there, back):
    """Bounds from Mac times that a phone without a clock passed on."""
    hop = clockmatch.Run()
    hop.upper = [(sent, got - sent) for sent, got in there]
    hop.lower = [(got, sent - got) for sent, got in back]
    hop.settle()
    return hop


def rivals(trace, receiver, bridge):
    """Time each reading every other way. Return {name: {key: (time, largest error)}} and the plain guess."""
    bridge._settle()
    found, guesses, arrived = {name: {} for name in RIVALS[:-1]}, {}, {}
    for data, received, wall in receiver.lines:
        message = wire.decode("phone_line", data).get("relay", {}).get("message", {})
        if "sample" in message:
            arrived.setdefault((message["walk"], message["sample"]["id"]), (received * 1e-6, wall))
    hops = {}
    for walk in {walk for walk, _ in bridge.readings}:
        there = trace.there.get((walk, receiver.mac), [])
        hops[walk] = {"prompt echo": echo(there, trace.prompt.get((walk, receiver.mac), [])),
                      "held echo": echo(there, trace.held.get((walk, receiver.mac), []))}
    for key, (date, _) in bridge.readings.items():
        walk, (sent, wall) = key[0], min(bridge.sends[key])[:2]
        received, mac_wall = arrived[key]
        lag = mac_wall - date * 1e-6
        if -1 <= lag <= 60:
            found["today"][key] = received - lag, None
        at = (date - wall + sent) * 1e-6
        guesses[key] = midpoint(trace, receiver.mac, walk, at)
        span = bridge._measured(walk, date, sent, wall)
        if span is None:
            continue
        slack = (span[1] - span[0]) / 2
        if guesses[key]:
            found["midpoint"][key] = guesses[key]
            if guesses[key][1] + slack <= bounds.LIMIT:
                found["root distance"][key] = guesses[key][0], guesses[key][1] + slack
        for name, hop in hops[walk].items():
            low, high = hop.on_mac(*span)
            if 0 <= (high - low) / 2 <= bounds.LIMIT:
                found[name][key] = (low + high) / 2, (high - low) / 2
    return found, guesses


def windows(trace, receiver, bridge):
    """Label 30 s windows with trial 7's unchanged matcher, fed from both hops."""
    matcher, (start, end) = clockmatch.Matcher(), receiver.up
    for second in range(math.ceil(start), math.floor(end)):
        matcher.mac_clocks(second, second)
    bridge.feed(matcher)
    spans = [(edge, edge + 30) for edge in range(math.ceil(start) + 7, math.floor(end) - 30, 30)]
    count = collections.Counter()
    for (low, high), window in zip(spans, matcher.match(spans)):
        if window.status == "ok":
            true = sorted((walk, number) for (walk, number, _), t in trace.measured.items()
                          if low <= receiver.clock.seconds(t) < high)
            count["windows"] += 1
            count["windows wrong"] += sorted((p.run, p.number) for p in window.readings) != true
    return count


def session(job):
    scenario, seed, radio = job
    trace, count, worst = simulate.simulate(scenario, seed, radio), collections.Counter(), collections.Counter()
    true = {(number, date): t for (_, number, date), t in trace.measured.items()}
    guards, timed = {name: collections.Counter() for name in GUARDS}, []
    count["measured"] = len(trace.measured)
    for receiver in trace.receivers:
        bridge = collect(receiver)
        others, guesses = rivals(trace, receiver, bridge)
        count["delivered"] += len(bridge.contents)
        count["conflicts"] += len(bridge.conflicts)
        truths = {}
        for key, timing, truth, error in judged(bridge, receiver, true):
            truths[key] = truth
            if error is not None:
                timed.append((key, timing))
                count["timed two-hop"] += 1
                count["wrong two-hop"] += abs(error) > min(timing.error, bounds.LIMIT)
                worst["two-hop"] = max(worst["two-hop"], abs(error))
                continue
            count["refused " + timing.why] += 1
            off = abs(guesses[key][0] - truth) > bounds.LIMIT if guesses[key] else None
            count["safe refusal" if off else "lost availability"] += 1
            count["lost with no guess"] += off is None
        for name, results in others.items():
            for key, (at, error) in results.items():
                off = abs(at - truths[key])
                count["timed " + name] += 1
                count["wrong " + name] += off > bounds.LIMIT
                worst[name] = max(worst[name], off)
        count += windows(trace, receiver, bridge)
        count += identity(trace, receiver, bridge)
        for name, kind in GUARDS.items() if seed in GUARDED else ():
            for _, timing, _, error in judged(collect(receiver, kind), receiver, true):
                if error is not None:
                    guards[name]["timed"] += 1
                    guards[name]["wrong"] += not abs(error) <= min(timing.error, bounds.LIMIT)
        if seed in GUARDED:
            count["timed with every guard"] += sum(isinstance(t, bounds.Provisional) for t in bridge.timings().values())
            count["delivered to the guarded"] += len(bridge.contents)
    count["sessions with a wrong time"] = count["wrong two-hop"] > 0
    return job, count, worst, guards, timed


def identity(trace, receiver, bridge):
    """Check what was measured, apart from when, against every copy that arrived."""
    copies = collections.defaultdict(list)
    for data, _, _ in receiver.lines:
        message = wire.decode("phone_line", data).get("relay", {}).get("message", {})
        if "sample" in message:
            copies[message["walk"], message["sample"]["id"]].append(message)
    count, timings, readings, conflicts = collections.Counter(), bridge.timings(), bridge.readings, bridge.conflicts
    count["copies"] = sum(map(len, copies.values()))
    count["copies with new stamps"] = sum(len({c["sent_us"] for c in group}) - 1 for group in copies.values())
    for key, group in copies.items():
        contents = {(c["sample"]["at_unix_us"], c["sample"]["mbpm"]) for c in group}
        if len(contents) > 1:
            right = key in conflicts and key not in readings and key not in timings
        else:
            right = key not in conflicts and {readings.get(key)} == contents and key in timings
        count["identity errors"] += not right or any((*key, date) not in trace.measured for date, _ in contents)
    count["identity errors"] += len(readings) + len(conflicts) != len(copies)
    return count


def same_times(one, other):
    """The same readings, timed alike to 10 us. A different wall clock rounds each date differently."""
    return [key for key, _ in one] == [key for key, _ in other] and all(
        abs(a.at - b.at) < 1e-5 and abs(a.error - b.error) < 1e-5 for (_, a), (_, b) in zip(one, other))


def walk_job(job):
    rule, ahead, tidy, first, last = job
    count = collections.Counter()
    for seed in range(first, last):
        count += walks.schedule(getattr(walks, rule), seed, ahead, tidy)
    return (rule, ahead, tidy), count


def share(part, whole):
    return round(part / whole, 4) if whole else None


def main():
    jobs = [(scenario, seed, None) for scenario in simulate.SCENARIOS for seed in SEEDS]
    jobs += [("steady", seed, delay / 1000) for delay in SWEEP for seed in SWEPT]
    counts, worst = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    guards, times = collections.defaultdict(collections.Counter), {}
    walked = collections.defaultdict(collections.Counter)
    walk_jobs = [(rule, ahead, True, 0, TIDY) for rule in ("Live", "Echo") for ahead in AHEAD]
    walk_jobs += [(rule, ahead, False, first, first + 2500) for rule, ahead in (
        ("Live", None), ("Echo", None), ("EchoWithoutID", None), ("Live", 0), ("Echo", 0))
        for first in range(0, DISORDERLY, 2500)]
    with concurrent.futures.ProcessPoolExecutor(min(12, os.cpu_count() or 1)) as pool:
        for (scenario, seed, radio), count, most, broken, timed in pool.map(session, jobs, chunksize=5):
            name = scenario if radio is None else radio
            counts[name] += count
            for rival, value in most.items():
                worst[name][rival] = max(worst[name][rival], value)
            for guard, found in broken.items():
                guards[guard, scenario] += found
            if scenario in ("steady", "ahead") and radio is None:
                times[scenario, seed] = timed
        for arm, count in pool.map(walk_job, walk_jobs):
            walked[arm] += count

    results = {"rule": bounds.RULE, "limit_s": bounds.LIMIT, "seeds": [SEEDS[0], SEEDS[-1]], "scenarios": {}}
    for scenario in simulate.SCENARIOS:
        c = counts[scenario]
        results["scenarios"][scenario] = dict(
            measured=c["measured"], delivered=c["delivered"], conflicting_ids=c["conflicts"],
            safe_refusals=c["safe refusal"], lost_availability=c["lost availability"],
            lost_with_no_guess=c["lost with no guess"],
            refused={why: c["refused " + why] for why in ("epoch", "stepped", "unanswered", "delay")},
            sessions_with_a_wrong_time=c["sessions with a wrong time"],
            windows_labelled=c["windows"], windows_wrong=c["windows wrong"],
            ways={name: dict(timed=c["timed " + name], share=share(c["timed " + name], c["delivered"]),
                             wrong=c["wrong " + name], worst_error_s=round(worst[scenario][name], 4)) for name in RIVALS})
    results["radio_delay_each_way_ms"] = {
        delay: {name: share(counts[delay / 1000]["timed " + name], counts[delay / 1000]["delivered"])
                for name in ("two-hop", "root distance", "held echo", "prompt echo")} for delay in SWEEP}
    results["guards_removed"] = {guard: {scenario: dict(
        wrong=guards[guard, scenario]["wrong"],
        timed=share(guards[guard, scenario]["timed"], counts[scenario]["delivered to the guarded"]),
        timed_with_it=share(counts[scenario]["timed with every guard"], counts[scenario]["delivered to the guarded"]))
        for scenario in simulate.SCENARIOS} for guard in GUARDS}
    c = counts["resend"]
    results["identity"] = {key.replace(" ", "_"): c[key] for key in (
        "copies", "copies with new stamps", "delivered", "conflicts", "identity errors")}
    results["identity"]["errors_in_other_scenarios"] = sum(
        counts[s]["identity errors"] for s in simulate.SCENARIOS if s != "resend")

    plain, lopsided = simulate.twins()
    limitless = [collect(simulate.Receiver("cc" * 8, [(d, t, 0) for d, t in lines], None, None), NoLimit).timings()
                 for pair in (plain, lopsided) for lines, _, _ in pair]
    truths = [truth for pair in (plain, lopsided) for _, _, truth in pair]
    results["decisive_pairs"] = {
        "phone_clock": {
            "same_view_without_it": plain[0][1] == plain[1][1], "same_bytes_with_it": plain[0][0] == plain[1][0],
            "truth_differs_s": round(max(abs(truths[0][k] - truths[1][k]) for k in truths[0]), 3),
            "largest_error_with_it_s": round(max(t.error for part in limitless[:2] for t in part.values()), 4)},
        "lopsided_delays": {
            "same_bytes": lopsided[0][0] == lopsided[1][0],
            "truth_differs_s": round(max(abs(truths[2][k] - truths[3][k]) for k in truths[2]), 3),
            "stated_error_s": round(max(t.error for t in limitless[2].values()), 4)}}

    def walk_row(arm):
        c = walked[arm]
        return dict(walks=c["walks"], finished=share(c["finished"], c["walks"]), **{key.replace(" ", "_"): c[key] for key in (
            "admitted", "unsafe", "admitted finished", "admitted from before pairing", "admitted stale", "safe refusal",
            "lost", "overtaken outside the pairing")})
    results["walks"] = {
        "undisturbed": {str(ahead): {rule: walk_row((rule, ahead, True)) for rule in ("Live", "Echo")} for ahead in AHEAD},
        "disordered": {rule: walk_row((rule, None, False)) for rule in ("Live", "Echo", "EchoWithoutID")},
        "disordered_with_clocks_agreeing": {rule: walk_row((rule, 0, False)) for rule in ("Live", "Echo")}}

    s, w, pairs = results["scenarios"], results["walks"], results["decisive_pairs"]
    ours = {name: row["ways"]["two-hop"] for name, row in s.items()}
    live = {ahead: w["undisturbed"][str(ahead)]["Live"]["finished"] for ahead in (.02, .05, .1)}
    results["gates"] = {
        "1 safety": not any(ours[n]["wrong"] or s[n]["windows_wrong"] for n in s) and w["disordered"]["Echo"]["admitted_finished"] == 0,
        "2 never looser": w["disordered"]["Echo"]["unsafe"] == 0 and not any(row["Echo"]["unsafe"] for row in w["undisturbed"].values()),
        "3 need": (pairs["phone_clock"]["same_view_without_it"] and not pairs["phone_clock"]["same_bytes_with_it"]
                   and pairs["phone_clock"]["truth_differs_s"] > bounds.LIMIT),
        "3 held echo ahead by over a point": [n for n in s if s[n]["ways"]["held echo"]["share"] - ours[n]["share"] > .01],
        "4 availability": {"steady": ours["steady"]["share"] >= .9,
                           "ahead": all(same_times(times["steady", seed], times["ahead", seed]) for seed in SEEDS),
                           **{n: ours[n]["share"] >= .8 for n in ("other_jump", "stall", "loss")},
                           "walks": all(row["Echo"]["finished"] >= .99 for row in w["undisturbed"].values())},
        "6 power": {guard: any(row["wrong"] for row in found.values()) or (
            guard == "clock IDs" and found["restart"]["timed_with_it"] - found["restart"]["timed"] >= .1)
            for guard, found in results["guards_removed"].items()},
        "6 overtaken stops": w["disordered"]["Echo"]["overtaken_outside_the_pairing"] >= 100
                             and w["disordered"]["Live"]["admitted_finished"] > 0 and w["disordered"]["EchoWithoutID"]["admitted_finished"] > 0,
        "walk model matches the relay trial": abs(live[.02] - 1) < .01 and abs(live[.05] - .54) < .03 and abs(live[.1] - .21) < .03,
        "identity": c["identity errors"] == 0 and results["identity"]["errors_in_other_scenarios"] == 0 and c["conflicts"] > 0
                    and c["copies with new stamps"] > 0}
    path = pathlib.Path(__file__).with_name("results.json")
    path.write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps(results["gates"], indent=1))


if __name__ == "__main__":
    main()
