"""Run the locked restart comparison in PLAN.md and write restarts.json. Takes about 3 min on 14 processes.

Run from experiments/clock with: python3 -m bridge.evaluate_restarts
"""
import bisect
import collections
import concurrent.futures
import json
import math
import os
import pathlib

import clockmatch

from bridge import bounds, evaluate, recover, restarts, simulate, wire

SINGLE, MIXED, FRESH = range(200), range(300), range(100)  # sessions of the new simulator
OLD = range(400, 600)                                      # and seeds of the old one
STRESS = range(20000, 20100)                               # exploratory, not gated

ALL = restarts.DEVICES
SCENARIOS = {
    "phone": (("phone",), ()), "mac": (("mac",), ()), "watch": (("watch",), ()), "every": (ALL, ()),
    **{fault: (ALL, (fault,)) for fault in restarts.FAULTS}, "everything": (ALL, restarts.FAULTS)}
BROKEN = {
    "replies up to 40 s late": (ALL, ("very late",)),
    "readings from before the walk, with Watch clock steps": (ALL, ("early readings", "jumps")),
    "Watch elapsed clock stops in sleep": (ALL, ("naps",)),
    "radio mixes up the order": (ALL, ("disorder",))}


class Own(clockmatch.Run):
    """This Mac's own clock in the phone's place, so there is nothing to bound."""

    def settle(self):
        pass

    def on_mac(self, earliest, latest):
        return earliest, latest


class HeldEcho(bounds.Bridge):
    """The simpler phone, which adds no clock and answers the Watch once this Mac has answered it. Rule 2's checks."""

    def __init__(self, mac):
        super().__init__(mac)
        self.lan[mac] = Own()


class HeldRecovery(recover.Recovery):
    """Held echo with rule 3. It has no phone clock to tell apart."""
    plain = HeldEcho

    def name_phones(self, lines):
        return {self.mac: Own()}


# One part of rule 3 removed at a time.

class NoWait(recover.Recovery):
    wait = 0


class NoCuts(recover.Recovery):
    runs = staticmethod(lambda sends: [0] * len(sends))


class NoDates(recover.Recovery):
    shown = staticmethod(lambda wall, seconds: -math.inf)


WAYS = {"rule 2": (bounds.Bridge, "lines"), "rule 3": (recover.Recovery, "lines"),
        "held echo": (HeldEcho, "held"), "held echo + 3": (HeldRecovery, "held")}
GUARDS = {"15 s wait": (NoWait, "lines"), "cuts": (NoCuts, "lines"), "date check": (NoDates, "lines")}


def fed(kind, mac, lines):
    bridge = kind(mac)
    for data, received, *_ in lines:
        bridge.receive(data, received)
    return bridge


def score(session, receiver, bridge):
    """Compare every time and every 30 s window with physical truth."""
    count, seconds, readings = collections.Counter(), receiver.clock.seconds, bridge.readings
    for (walk, number), timing in bridge.timings().items():
        if isinstance(timing, bounds.Provisional):
            true = seconds(session.sensor[session.source[walk, number, readings[walk, number][0]]])
            count["timed"] += 1
            count["wrong times"] += not abs(timing.at - true) <= min(timing.error, bounds.LIMIT)
        else:
            count["refused " + timing.why] += 1

    matcher, (start, end) = clockmatch.Matcher(), receiver.up
    for second in range(math.ceil(start), math.floor(end)):
        matcher.mac_clocks(second, second)
    bridge.feed(matcher)
    homes = {(name, key[1]): key for key, name in bridge.recovered()[1].items()} if isinstance(bridge, recover.Recovery) else {}
    measured, delivered = [seconds(t) for t in session.sensor], collections.defaultdict(list)
    for index, walk in receiver.got:
        delivered[walk].append(measured[index])
    arrived = {index for index, _ in receiver.got}
    owners = collections.defaultdict(set)
    for (walk, number, _), index in session.source.items():
        owners[walk, number].add(index)
    unseen = {index for group in owners.values() if len(group) > 1 for index in group} - arrived
    spans = [(low, low + 30) for low in range(math.ceil(start) + 2, math.floor(end) - 30, 30)]
    for (low, high), window in zip(spans, matcher.match(spans)):
        true = set(range(bisect.bisect_left(measured, low), bisect.bisect_left(measured, high)))
        eligible = true <= arrived and any(min(times) < low and max(times) >= high for times in delivered.values())
        count["eligible"] += eligible
        if window.status == "ok":
            keys = [homes.get((p.run, p.number), (p.run, p.number)) for p in window.readings]
            amiss = {session.source[key + (readings[key][0],)] for key in keys} ^ true
            count["windows"] += 1
            count["windows of the eligible"] += eligible
            count["wrong windows"] += bool(amiss)
            # Two readings got one ID and this one was lost, so no line shows that it ever existed.
            count["wrong windows, unseen reading"] += bool(amiss) and amiss <= unseen
            count["windows across a stop or restart"] += not any(
                seconds(a) <= low and high <= seconds(b) for a, b in session.walks)
    count["sessions with a wrong answer"] = count["wrong times"] + count["wrong windows"] > 0
    return count


def session(job):
    """Score one session of the new simulator every way."""
    name, seed, reuse = job
    played = restarts.simulate(*{**SCENARIOS, **BROKEN}[name], seed, reuse)
    counts = collections.defaultdict(collections.Counter)
    ways = {**WAYS, **GUARDS} if name in SCENARIOS and reuse is not False else WAYS
    for receiver in played.receivers:
        total = counts["all"]
        total["delivered"] += len({index for index, _ in receiver.got})
        for way, (kind, view) in ways.items():
            bridge = fed(kind, receiver.mac, getattr(receiver, view))
            counts[way] += score(played, receiver, bridge)
            if way == "rule 2":
                total["on the radio hop"] += any(hop.contradicts() for hop in bridge.radio.values())
                total["on the LAN hop"] += any(hop.contradicts() for hop in bridge.lan.values())
                total["readings sharing an ID"] += len({
                    index for (walk, number, _), index in played.source.items() if (walk, number) in bridge.conflicts})
        total += quotes(receiver, bridge_wait=recover.WAIT * 1e6)
    for way in ways:
        counts[way]["sessions with a wrong answer"] = min(1, counts[way]["sessions with a wrong answer"])
    for hop in ("on the radio hop", "on the LAN hop"):
        counts["all"][hop] = min(1, counts["all"][hop])
    return name, reuse, dict(counts)


def quotes(receiver, bridge_wait):
    """Count the quoted times on both hops, and those whose run of the clock is in doubt."""
    count = collections.Counter()
    for data, received in receiver.lines:
        line = wire.decode("phone_line", data)
        message = line.get("relay", {}).get("message", {})
        for quoting, got, same in (
                (line, received, line.get("heard", {}).get("mac") == receiver.mac),
                (message, line.get("relay", {}).get("got_us"), message.get("heard", {}).get("phone") == line["phone"])):
            if same:
                count["quotes"] += 1
                count["quotes from an older run"] += recover._doubtful(quoting, got, 0)
                count["quotes in doubt"] += recover._doubtful(quoting, got, bridge_wait)
    return count


def old_session(job):
    """Score one session of the old simulator with rules 2 and 3, and held echo as gate 3 scored it."""
    scenario, seed = job
    trace, count = simulate.simulate(scenario, seed), collections.Counter()
    true = {(number, date): t for (_, number, date), t in trace.measured.items()}
    for receiver in trace.receivers:
        bridges = {"rule 2": fed(bounds.Bridge, receiver.mac, receiver.lines),
                   "rule 3": fed(recover.Recovery, receiver.mac, receiver.lines)}
        others, _ = evaluate.rivals(trace, receiver, bridges["rule 2"])
        count["delivered"] += len(bridges["rule 2"].contents)
        count["held echo timed"] += len(others["held echo"])
        count["identity errors"] += (bridges["rule 3"].readings, bridges["rule 3"].conflicts) != (
            bridges["rule 2"].readings, bridges["rule 2"].conflicts)
        for way, bridge in bridges.items():
            for _, timing, _, error in evaluate.judged(bridge, receiver, true):
                if error is not None:
                    count[way + " timed"] += 1
                    count[way + " wrong times"] += not abs(error) <= min(timing.error, bounds.LIMIT)
            found = old_windows(trace, receiver, bridge)
            count[way + " windows"] += found["windows"]
            count[way + " wrong windows"] += found["wrong"]
    return scenario, count


def old_windows(trace, receiver, bridge):
    """The old evaluation's windows and truth, for a bridge that may rename walks."""
    matcher, (start, end), count = clockmatch.Matcher(), receiver.up, collections.Counter()
    for second in range(math.ceil(start), math.floor(end)):
        matcher.mac_clocks(second, second)
    bridge.feed(matcher)
    homes = {(name, key[1]): key for key, name in bridge.recovered()[1].items()} if isinstance(bridge, recover.Recovery) else {}
    spans = [(edge, edge + 30) for edge in range(math.ceil(start) + 7, math.floor(end) - 30, 30)]
    for (low, high), window in zip(spans, matcher.match(spans)):
        if window.status == "ok":
            true = sorted((walk, number) for (walk, number, _), t in trace.measured.items()
                          if low <= receiver.clock.seconds(t) < high)
            count["windows"] += 1
            count["wrong"] += sorted(homes.get((p.run, p.number), (p.run, p.number)) for p in window.readings) != true
    return count


def share(part, whole):
    return round(part / whole, 4) if whole else None


def row(count, delivered):
    return {"timed": share(count["timed"], delivered), "wrong_times": count["wrong times"],
            "windows": share(count["windows of the eligible"], count["eligible"]), "windows_labelled": count["windows"],
            "wrong_windows": count["wrong windows"],
            "of_these_from_an_unseen_reading_that_shared_its_id": count["wrong windows, unseen reading"],
            "across_a_stop_or_restart": count["windows across a stop or restart"],
            "sessions_with_a_wrong_answer": count["sessions with a wrong answer"],
            "refused": {why: count["refused " + why] for why in ("epoch", "stepped", "unanswered", "delay")}}


def main():
    jobs = [(name, seed, True) for name in ALL for seed in SINGLE] + [(name, seed, False) for name in ALL for seed in SINGLE]
    mixed = [name for name in SCENARIOS if name not in ALL]
    jobs += [(name, seed, None) for name in mixed for seed in MIXED] + [(name, seed, False) for name in mixed for seed in FRESH]
    jobs += [(name, seed, None) for name in BROKEN for seed in STRESS]
    old_jobs = [(scenario, seed) for scenario in simulate.SCENARIOS for seed in OLD]
    total = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    old, played = collections.defaultdict(collections.Counter), collections.Counter()
    with concurrent.futures.ProcessPoolExecutor(min(14, os.cpu_count() or 1)) as pool:
        for name, reuse, counts in pool.map(session, jobs, chunksize=4):
            arm = name, "new" if reuse is False else "reused"
            played[arm] += 1
            for way, count in counts.items():
                total[arm][way] += count
        for scenario, count in pool.map(old_session, old_jobs, chunksize=4):
            old[scenario] += count

    results = {"rule": recover.RULE, "limit_s": bounds.LIMIT, "wait_s": recover.WAIT,
               "scenarios": {}, "broken_assumptions": {}, "old_simulator": {}}
    for (name, ids), counts in total.items():
        everyone = counts.pop("all")
        found = {"sessions": played[name, ids], "delivered": everyone["delivered"], "eligible_windows": counts["rule 2"]["eligible"],
                 "readings_sharing_an_id": everyone["readings sharing an ID"],
                 "sessions_where_one_id_contradicts_itself": {hop: everyone[f"on the {hop} hop"] for hop in ("radio", "LAN")},
                 "quotes": {key: everyone[key] for key in ("quotes", "quotes from an older run", "quotes in doubt")},
                 "ways": {way: row(count, everyone["delivered"]) for way, count in counts.items()}}
        (results["broken_assumptions"] if name in BROKEN else results["scenarios"].setdefault(name, {}))[
            name if name in BROKEN else ids + " IDs"] = found
    for scenario, count in old.items():
        results["old_simulator"][scenario] = {
            "delivered": count["delivered"], "identity_errors": count["identity errors"],
            "held_echo_as_scored_there": share(count["held echo timed"], count["delivered"]),
            **{way: {"timed": share(count[way + " timed"], count["delivered"]), "wrong_times": count[way + " wrong times"],
                     "windows_labelled": count[way + " windows"], "wrong_windows": count[way + " wrong windows"]}
               for way in ("rule 2", "rule 3")}}

    (first, second), apart = restarts.twins(), restarts.twins(reused=False)
    answers = {way: [[isinstance(t, bounds.Provisional) for t in fed(WAYS[way][0], "cc" * 8, lines).timings().values()]
                     for lines, _, _ in (first, second)] for way in ("rule 2", "rule 3")}
    results["decisive_pair"] = {
        "same_bytes_with_one_id": first[0] == second[0], "same_bytes_with_an_id_per_run": apart[0][0] == apart[1][0],
        "same_bytes_in_held_echo": first[1] == second[1],
        "truth_differs_s": round(max(abs(first[2][key] - second[2][key]) for key in first[2]), 3),
        "readings_timed": {way: [sum(timed) for timed in both] for way, both in answers.items()}}
    results["gates"] = gates(results)
    path = pathlib.Path(__file__).with_name("restarts.json")
    path.write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps(results["gates"], indent=1))


def gates(results):
    arms = [(name, ids, found) for name, both in results["scenarios"].items() for ids, found in both.items()]
    old, pair = results["old_simulator"], results["decisive_pair"]

    def ahead(found, key):
        """How far held echo's better form is ahead of rule 3."""
        return max(found["ways"][way][key] for way in ("held echo", "held echo + 3")) - found["ways"]["rule 3"][key]

    def cost(found, key):
        return found["ways"]["rule 2"][key] - found["ways"]["rule 3"][key]

    return {
        "1 safety": not any(found["wrong_times"] or found["across_a_stop_or_restart"]
                            or found["wrong_windows"] > found["of_these_from_an_unseen_reading_that_shared_its_id"]
                            for found in (found["ways"]["rule 3"] for _, _, found in arms)) and not any(
            row["rule 3"][key] for row in old.values() for key in ("wrong_times", "wrong_windows")),
        "2 recovery": {name: results["scenarios"][name]["reused IDs"]["ways"]["rule 3"]["timed"]
                       >= .95 * results["scenarios"][name]["new IDs"]["ways"]["rule 2"]["timed"] for name in ("phone", "mac")},
        "3 held echo ahead by over a point": [
            f"{name}, {ids}, {key}" for name, ids, found in arms for key in ("timed", "windows") if ahead(found, key) > .01] + [
            f"old {name}" for name, row in old.items() if row["held_echo_as_scored_there"] - row["rule 3"]["timed"] > .01],
        "4 harm over a point": [
            f"{name}, {key}" for name, ids, found in arms if ids == "new IDs"
            for key in ("timed", "windows") if cost(found, key) > .01] + [
            f"old {name}" for name, row in old.items() if name not in ("restart", "combined")
            and (row["rule 2"]["timed"] - row["rule 3"]["timed"] > .01
                 or row["rule 3"]["windows_labelled"] < .99 * row["rule 2"]["windows_labelled"])],
        "5 power": {guard: {
            "more wrong answers": sum(found["ways"][guard][key] - found["ways"]["rule 3"][key]
                                      for _, ids, found in arms if ids == "reused IDs" for key in ("wrong_times", "wrong_windows")),
            "most points lost": round(100 * max(found["ways"]["rule 3"]["timed"] - found["ways"][guard]["timed"]
                                                for _, ids, found in arms if ids == "reused IDs"), 1)} for guard in GUARDS},
        "6 decisive pair": pair["same_bytes_with_one_id"] and not pair["same_bytes_with_an_id_per_run"]
                           and not pair["same_bytes_in_held_echo"] and pair["truth_differs_s"] > bounds.LIMIT
                           and pair["readings_timed"] == {"rule 2": [3, 3], "rule 3": [0, 0]},
        "7 identity": not any(row["identity_errors"] for row in old.values())}


if __name__ == "__main__":
    main()
