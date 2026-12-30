"""Run the locked trace contract comparison in PLAN.md and write results.json. Takes about 15 min on 2 processes.

Run from experiments/clock with: python3 -m trace_contract.evaluate
"""
import bisect
import collections
import concurrent.futures
import json
import math
import pathlib
import random
import uuid

import clockmatch
import steady_gate as gate
from bridge import bounds, evaluate_restarts, recover, restarts
from bridge import wire as version1
from bridge.simulate import EPOCH

from trace_contract import contract, simulate, wire

SEEDS, BROKEN_SEEDS = range(400, 600), range(20200, 20300)  # 0-199 and 200-399 failed, see PLAN.md
DEFECT = [(name, seed) for name in ("copies", "everything") for seed in evaluate_restarts.MIXED]  # where the old fault was
FRESH = [(name, seed) for name in evaluate_restarts.SCENARIOS for seed in range(2000, 2100)]
# What a faulty app gives to two readings. As often as the old app did, or once per walk with the first one lost.
REPEATS = ("number", "ID", "both")
ONCE = (*REPEATS, "both, next one lost", "number, not counted on")
RESULTS = pathlib.Path(__file__).with_name("results.json")
WORKERS = 2  # this Mac is shared
CONSERVATIVE, STEADY = gate.POLICY_CONSERVATIVE_BRACKET, gate.STATUS_STEADY
WAYS = ("live", "clock only", "gate only", "old fields", "contract", "perfect clocks")


# New sessions, with a known pulse.

def app_trace(rng, truths, lines):
    """The rows that mac_app/comparison.py writes at 5ba3b0e, for a camera that is about right and withholds a tenth."""
    rows, pairs = [], {}
    for line in lines:  # the live rule gives a reading to the first window that ends after it
        pairs.setdefault(math.floor(line.timestamp_s) - 19, line)
    for k, true in enumerate(truths):
        seen, pair = rng.random() >= .1, pairs.get(k)
        rows.append({"start_s": k, "end_s": k + 20, "status": "accepted" if seen else "withheld",
                     "reasons": [] if seen else ["weak_peak"], "quality": round(rng.uniform(.2, 1), 6),
                     "camera_bpm": round(true + rng.gauss(0, 1.5), 6) if seen else None,
                     "watch": {"bpm": pair.bpm, "source": "relay", "observed_s": round(pair.timestamp_s, 6),
                               "end_minus_observed_s": round(k + 20 - pair.timestamp_s, 6), "age_at_receipt_s": 2.0, "provisional": True,
                               "uncertainty": "unknown Watch clock offset and measurement interval"} if seen and pair else None})
    return {"schema_version": 1, "decoder": "Pulse v0.4", "purpose": "local only", "camera_category": "Mac webcam",
            "max_lag_s": gate.MAX_LAG, "windows": rows}


class Count(collections.Counter):
    def labels(self, truths, labels, tainted):
        """Compare labels, None for a withheld window, with the true means. `tainted` windows may have none."""
        for true, bpm, foreign in zip(truths, labels, tainted):
            if bpm is not None:
                off = abs(bpm - true)
                self["labelled"] += 1
                self["over 2 BPM"] += off > 2 + 1e-9
                self["over 5 BPM"] += off > 5 + 1e-9
                self["from another source"] += foreign
                self["worst"] = max(self["worst"], round(off, 3))
        return [bpm is not None for bpm in labels]


def steady(decisions):
    return [decision.label_bpm if decision.status == STEADY else None for decision in decisions]


def answers(trace):
    return [row["watch_steady_gate"]["label_bpm"] for row in trace["windows"]]


def new_session(job):
    """Score one session every way."""
    name, seed = job
    kind, faults = {**simulate.SCENARIOS, **simulate.BROKEN}[name]
    session, counts = simulate.simulate(kind, faults, seed), collections.defaultdict(Count)
    for run in session.macs:
        origin = math.ceil(run.up[0])
        spans = [(k, k + 20) for k in range(math.floor(run.up[1]) - origin - 19)]
        if spans:
            score(name, seed, session, run, origin, spans, counts)
    for count in counts.values():
        count["sessions with a wrong label"] = count["over 2 BPM"] > 0
        count["sessions with a wrong complete window"] = count["wrong complete windows"] > 0
    return name, dict(counts)


def score(name, seed, session, run, origin, spans, counts):
    readings = {sample: session.readings[index] for sample, index in session.meant.items()}

    def physical(at):
        return run.clock.start + (at + origin) / run.clock.rate

    def on_axis(t):
        return run.clock.seconds(t) - origin

    truths = [session.pulse.mean(physical(start), physical(end)) for start, end in spans]
    foreign = sorted(on_axis(readings[sample].at) for sample in run.got
                     if readings[sample].source != "eligible" or name in ("desk", "slow workout"))
    tainted = [bisect.bisect_left(foreign, start - contract.BEFORE) < bisect.bisect_right(foreign, end + contract.AFTER)
               for start, end in spans]
    everyone, windows = counts["all"], [gate.WindowSpec(*map(float, span)) for span in spans]
    everyone["windows"] += len(spans)

    # Today's line, by the wall clocks alone.
    zero = EPOCH + physical(0) + session.wall
    lines = [gate.WatchSample(date - zero, bpm) for date, bpm in simulate.today(session, run)]
    app = app_trace(random.Random(f"app/{seed}"), truths, lines)
    labels = {"live": steady(gate.classify_windows(windows, lines, policy=gate.POLICY_NAIVE)),
              "gate only": steady(gate.classify_windows(windows, lines, policy=CONSERVATIVE))}

    # The contract, from bytes to a file and back.
    receiver = contract.Receiver(run.mac)
    for data, received in run.lines:
        receiver.receive(data, received)
    clocks = [(second, second) for second in range(math.ceil(run.up[0]), math.floor(run.up[1]) + 1)]
    trace = receiver.trace(app, [start + origin for start, _ in spans], clocks)
    trace = json.loads(json.dumps(trace, allow_nan=False))
    ours, samples = counts["contract"], trace["watch_samples"]
    try:
        contract.check(trace)
    except ValueError as broken:
        ours["files that fail the check"] += 1
        ours[f"broken: {broken}"] += 1
    ours["files"] += 1
    ours["rows changed or dropped"] += contract.original(trace) != app
    ours["lines not counted"] += sum(trace["watch_lines"].values()) != len(run.lines)
    ours["readings not listed once"] += sorted(sample["sample_id"] for sample in samples) != sorted(run.got)
    for sample in samples:
        ours["readings"] += 1
        ours["clock " + sample["clock_status"]] += 1
        if sample["clock_bound_ms"]:
            low, high = sample["clock_bound_ms"]
            ours["wrong bounds"] += not low <= on_axis(readings[sample["sample_id"]].at) * 1000 <= high
            ours["within 100 ms"] += high - low <= 2000 * bounds.LIMIT + 2
    labels["contract"] = answers(trace)
    ours.update("tag " + row["watch_steady_gate"]["status"] for row in trace["windows"])
    measured = [on_axis(reading.at) for reading in session.readings]
    for row, (start, end), bpm, true in zip(trace["windows"], spans, labels["contract"], truths):
        complete = row["watch_readings"]["status"] == "complete"
        inside = set(range(bisect.bisect_left(measured, start), bisect.bisect_left(measured, end)))
        ours["complete windows"] += complete
        if complete:
            amiss = {session.meant[s] for s in row["watch_readings"]["sample_ids"]} ^ inside
            ours["wrong complete windows"] += bool(amiss)
            ours["wrong complete windows, no line mentions it"] += bool(amiss) and amiss.isdisjoint(session.meant[s] for s in run.got)
        if bpm is not None:
            counts["contract, complete windows only"]["labelled"] += complete
            counts["contract, complete windows only"]["over 2 BPM"] += complete and abs(bpm - true) > 2

    # The same listed readings with other times, or with the flag ignored.
    exact = [on_axis(readings[s["sample_id"]].at) * 1000 for s in samples]
    exact = [{**s, "clock_bound_ms": [math.floor(at), math.ceil(at)], "clock_status": "ok"} for s, at in zip(samples, exact)]
    ideal = contract.label(app, exact)
    labels["perfect clocks"] = answers(ideal)
    everyone["windows with every reading around them"] += sum(
        row["watch_steady_gate"]["status"] != gate.STATUS_INSUFFICIENT_CONTEXT for row in ideal["windows"])
    labels["contract, bounds within 100 ms"] = answers(contract.label(app, [
        s if s["clock_bound_ms"] and s["clock_bound_ms"][1] - s["clock_bound_ms"][0] <= 2000 * bounds.LIMIT + 2
        else {**s, "clock_bound_ms": None, "clock_status": "unanswered"} for s in samples]))
    if name in ("desk", "slow workout"):
        for way, listed in ("contract, flag ignored", samples), ("perfect clocks, flag ignored", exact):
            labels[way] = answers(contract.label(app, [{**s, "workout_mode": True} for s in listed]))

    # Version 1 lines, with the recovery rule.
    if name in simulate.SCENARIOS:
        bridge = evaluate_restarts.fed(recover.Recovery, *simulate.in_version_1(session, run, seed))
        contents, matcher = bridge.readings, clockmatch.Matcher()
        labels["old fields"] = steady(gate.classify_windows(windows, [
            gate.WatchSample(timing.at - origin, contents[key][1] / 1000) for key, timing in bridge.timings().items()
            if isinstance(timing, bounds.Provisional)], policy=CONSERVATIVE))
        for pair in clocks:
            matcher.mac_clocks(*pair)
        bridge.feed(matcher)
        labels["clock only"] = [math.fsum(p.bpm for p in window.readings) / len(window.readings) if window.readings else None
                                for window in matcher.match([(start + origin, end + origin) for start, end in spans])]
    for way, found in labels.items():
        kept = counts[way].labels(truths, found, tainted)
        counts[way]["also with perfect clocks"] += sum(a and b is not None for a, b in zip(kept, labels["perfect clocks"]))


# The restart trial's own schedules, written again as version 2.

class NoLink(contract.Receiver):
    """Without previous_sample_id. Only two readings that both arrive under one ID or number give the app away."""

    def _unlinked(self, owner):
        return set()


class NoClosing(contract.Receiver):
    """Without asking whether the reading after the closing one arrived."""

    def unconfirmed(self):
        return set()


def upgraded(session, seed, repeats=None, once=False):
    """Return [(mac, lines)] and {(sample_id, date): index in session.sensor}.

    Every reading gets its own stamp, except that where the old app gave an ID twice this one repeats what `repeats`
    names. With `once`, each walk repeats one stamp of the reading just before, and that first reading is lost.
    """
    ids, names, stamps, meant, gone = random.Random(f"upgraded/{seed}"), {}, {}, {}, set()

    def new_id():
        return str(uuid.UUID(int=ids.getrandbits(128), version=4))

    handed = collections.defaultdict(list)
    for (walk, number, date), index in session.source.items():
        handed[walk].append((index, number, date))
    for walk, readings in sorted(handed.items()):
        given, readings = [], sorted(readings)
        twice = ids.randint(3, len(readings)) if once and len(readings) > 2 else 0
        for count, (index, number, date) in enumerate(readings, 1):
            stamp = {"number": count, "previous": given[-1]["sample_id"] if given else None, "sample_id": new_id()}
            back = (count == twice) if once else count - number
            if back and repeats:
                first = given[-back]
                stamp = dict(first) if repeats.startswith("both") else {**stamp, "sample_id": first["sample_id"]} if (
                    repeats == "ID") else {**stamp, "number": first["number"]}
                if first["number"] == 1:
                    stamp["previous"] = None
                if once:
                    lost = readings[count - 2:count - 1] + (readings[count:count + 1] if repeats.endswith("lost") else [])
                    gone.update((walk, *key) for _, *key in lost)
            elif twice and count > twice and repeats.endswith("not counted on"):
                stamp["number"] -= 1
            given.append(stamp)
            stamps[walk, number, date] = stamp
            meant[stamp["sample_id"], date] = index

    def name(short):
        return names.setdefault(short, new_id())

    macs = []
    for receiver in session.receivers:
        lines = []
        for data, received in receiver.lines:
            line = version1.decode("phone_line", data)
            made = {"v": 2, "phone_clock_run_id": name(line["phone"]), "sent_us": line["sent_us"], "wall_unix_us": line["wall_unix_us"]}
            if "heard" in line:
                made["heard"] = {**{k: line["heard"][k] for k in ("sent_us", "got_us")}, "mac_clock_run_id": name(line["heard"]["mac"])}
            if "relay" in line:
                old = line["relay"]["message"]
                message = {"v": 2, "watch_clock_run_id": name(old["walk"]), **{k: old[k] for k in ("kind", "sent_us", "wall_unix_us")}}
                if "heard" in old:
                    message["heard"] = {**{k: old["heard"][k] for k in ("sent_us", "got_us")}, "phone_clock_run_id": name(old["heard"]["phone"])}
                if "sample" in old:
                    key = old["walk"], old["sample"]["id"], old["sample"]["at_unix_us"]
                    if key in gone:
                        continue
                    stamp = stamps[key]
                    message["sample"] = {"number": stamp["number"], "sample_id": stamp["sample_id"], "at_unix_us": key[2],
                                         "workout_mode": True, "source_provenance": "eligible", "mbpm": old["sample"]["mbpm"],
                                         **({"previous_sample_id": stamp["previous"]} if stamp["previous"] else {})}
                made["relay"] = {"got_us": line["relay"]["got_us"], "message": message}
            lines.append((wire.encode("phone_line", made), received))
        macs.append((name(receiver.mac), lines))
    return macs, meant


def unnumbered(lines):
    """The same lines if a reading had its ID and nothing else. A receiver can then only count what arrived."""
    first, lines = collections.defaultdict(dict), [(wire.decode("phone_line", data), received) for data, received in lines]
    samples = [(line["relay"]["message"]["watch_clock_run_id"], line["relay"]["message"]["sample"], line["relay"]["message"]["sent_us"])
               for line, _ in lines if "sample" in line.get("relay", {}).get("message", {})]
    for run, sample, sent in samples:
        first[run][sample["sample_id"]] = min(sent, first[run].get(sample["sample_id"], sent))
    order = {run: sorted(sent, key=sent.get) for run, sent in first.items()}
    place = {run: {sample: i for i, sample in enumerate(arrived)} for run, arrived in order.items()}
    for run, sample, _ in samples:
        i = place[run][sample["sample_id"]]
        sample["number"] = i + 1
        sample.pop("previous_sample_id", None)
        if i:
            sample["previous_sample_id"] = order[run][i - 1]
    return [(wire.encode("phone_line", line), received) for line, received in lines]


def old_schedule(job):
    """Score one schedule of the restart trial with proper stamps, or with an app that repeats them."""
    name, seed, repeats, once = job
    session, counts = restarts.simulate(*evaluate_restarts.SCENARIOS[name], seed, reuse=False), collections.defaultdict(Count)
    macs, meant = upgraded(session, seed, repeats, once)
    ways = {"contract": contract.Receiver, "without the link": NoLink, "without the closing rule": NoClosing}
    if not repeats:
        ways["sample_id alone"] = contract.Receiver
    for (mac, lines), run in zip(macs, session.receivers):
        for way, kind in ways.items():
            receiver = kind(mac)
            for data, received in unnumbered(lines) if way == "sample_id alone" else lines:
                receiver.receive(data, received)
            rate(session, run, receiver, meant, counts[way])
    for count in counts.values():
        count["sessions with a wrong complete window"] = count["wrong complete windows"] > 0
    return job, dict(counts)


def rate(session, run, receiver, meant, count):
    """The same windows, truth and eligibility as in the restart trial."""
    seconds, (start, end) = run.clock.seconds, run.up
    measured = [seconds(t) for t in session.sensor]
    dates = {sample: next(iter(stamps)).date for sample, stamps in receiver.stamps.items()}
    arrived, delivered = {index for index, _ in run.got}, collections.defaultdict(list)
    for index, walk in run.got:
        delivered[walk].append(measured[index])
    count["delivered"] += len(arrived)
    for sample in receiver.samples(0):
        if sample["clock_bound_ms"]:
            low, high = sample["clock_bound_ms"]
            count["wrong bounds"] += not low <= measured[meant[sample["sample_id"], dates[sample["sample_id"]]]] * 1000 <= high
            count["within 100 ms"] += high - low <= 2000 * bounds.LIMIT + 2
    spans = [(low, low + 30) for low in range(math.ceil(start) + 2, math.floor(end) - 30, 30)]
    clocks = [(second, second) for second in range(math.ceil(start), math.floor(end))]
    for (low, high), window in zip(spans, receiver.complete(spans, clocks)):
        true = set(range(bisect.bisect_left(measured, low), bisect.bisect_left(measured, high)))
        eligible = true <= arrived and any(min(times) < low and max(times) >= high for times in delivered.values())
        count["eligible"] += eligible
        if window["status"] == "complete":
            count["complete windows"] += 1
            count["complete and eligible"] += eligible
            count["wrong complete windows"] += {meant[sample, dates[sample]] for sample in window["sample_ids"]} != true


# Summary.

def share(part, whole):
    return round(part / whole, 4) if whole else None


def way_row(count, everyone, ideal):
    """One way's labels in one scenario. `kept` is the share of the labels that perfect clocks give."""
    return {"labelled": count["labelled"], "share_of_windows": share(count["labelled"], everyone["windows"]),
            "kept": share(count["also with perfect clocks"], ideal["labelled"]),
            "over_2_bpm": count["over 2 BPM"], "over_2_bpm_share": share(count["over 2 BPM"], count["labelled"]),
            "over_5_bpm": count["over 5 BPM"], "worst_bpm": count["worst"],
            "near_another_source": count["from another source"], "sessions_with_a_wrong_label": count["sessions with a wrong label"]}


def scenario_row(counts, sessions):
    everyone, ours, ideal = counts.pop("all"), counts["contract"], counts["perfect clocks"]
    alone = counts.pop("contract, complete windows only", Count())
    return {
        "sessions": sessions, "windows": everyone["windows"],
        "windows_with_readings_all_around": everyone["windows with every reading around them"],
        "ways": {way: way_row(count, everyone, ideal) for way, count in sorted(counts.items())},
        "complete_windows_only": {"labelled": alone["labelled"], "over_2_bpm": alone["over 2 BPM"]},
        "tags": {status: ours["tag " + status] for status in gate.ALL_STATUSES},
        "readings": {"arrived": ours["readings"], "within_100_ms": ours["within 100 ms"], "wrong_bounds": ours["wrong bounds"],
                     **{status: ours["clock " + status] for status in ("ok", *contract.WHY_UNTIMED)}},
        "complete_windows": ours["complete windows"], "wrong_complete_windows": ours["wrong complete windows"],
        "of_these_for_a_reading_that_no_line_mentions": ours["wrong complete windows, no line mentions it"],
        "files": ours["files"], "files_that_fail_the_check": ours["files that fail the check"],
        "files_with_rows_changed_or_dropped": ours["rows changed or dropped"], "files_with_lines_not_counted": ours["lines not counted"],
        "files_with_readings_not_listed_once": ours["readings not listed once"]}


def schedule_row(count):
    return {"complete_windows": count["complete windows"], "wrong_complete_windows": count["wrong complete windows"],
            "sessions_with_one": count["sessions with a wrong complete window"],
            "usable": share(count["complete and eligible"], count["eligible"]), "delivered": count["delivered"],
            "within_100_ms": share(count["within 100 ms"], count["delivered"]), "wrong_bounds": count["wrong bounds"]}


def before():
    """What the restart trial reported for its recovery rule on the same schedules."""
    saved = json.loads(pathlib.Path(restarts.__file__).with_name("restarts.json").read_text())
    rows = [found["ways"]["rule 3"] for both in saved["scenarios"].values() for found in both.values()]
    return {"windows_labelled": sum(row["windows_labelled"] for row in rows), "wrong_windows": sum(row["wrong_windows"] for row in rows),
            "wrong_times": sum(row["wrong_times"] for row in rows)}


def decisive_pairs():
    """The scripted histories, read with and without the link. The hidden reading was measured at second 52."""
    histories, hidden = simulate.twins()

    def bare(script):
        lines = [wire.decode("phone_line", data) for data, _ in script.lines]
        for line in lines:
            line.get("relay", {}).get("message", {}).get("sample", {}).pop("previous_sample_id", None)
        return json.dumps(lines)

    def answer(script, kind):
        receiver = kind(script.mac)
        for data, received in script.lines:
            receiver.receive(data, received)
        return receiver.complete([(45, 65)], [(second, second) for second in range(130)])[0]["status"]

    quiet, lost, silent = histories
    return {"hidden_reading_at_s": hidden,
            "a repeated number": {"same_lines_without_the_link": bare(quiet) == bare(lost), "same_lines_with_it": quiet.lines == lost.lines},
            "a stamp given twice and not counted": {"same_lines_with_the_link": quiet.lines == silent.lines},
            "window_around_it": {way: [answer(script, kind) for script in histories]
                                 for way, kind in (("contract", contract.Receiver), ("without the link", NoLink))}}


def main():
    names = {**simulate.SCENARIOS, **simulate.BROKEN}
    new_jobs = [(name, seed) for name in simulate.SCENARIOS for seed in SEEDS] + [
        (name, seed) for name in simulate.BROKEN for seed in BROKEN_SEEDS]
    old_jobs = [(*schedule, repeats, False) for schedule in DEFECT for repeats in (None, *REPEATS)]
    old_jobs += [(*schedule, None, False) for schedule in FRESH]
    old_jobs += [(*schedule, repeats, True) for schedule in FRESH if schedule[0] in ("copies", "every") for repeats in ONCE]
    total, played = {name: collections.defaultdict(Count) for name in names}, collections.Counter()
    after, wrong = collections.defaultdict(lambda: collections.defaultdict(Count)), collections.defaultdict(list)
    with concurrent.futures.ProcessPoolExecutor(WORKERS) as pool:
        for name, counts in pool.map(new_session, new_jobs, chunksize=10):
            played[name] += 1
            for way, count in counts.items():
                worst = max(total[name][way]["worst"], count["worst"])
                total[name][way] += count
                total[name][way]["worst"] = worst
        for (name, seed, repeats, once), counts in pool.map(old_schedule, old_jobs, chunksize=10):
            app = f"app repeats {repeats}" + (" (once per walk)" if once else "") if repeats else "proper app"
            app += "" if once or (name, seed) not in DEFECT else ", old schedules"
            for way, count in counts.items():
                for arm in ("all", name):
                    after[app, arm][way] += count
                if count["wrong complete windows"]:
                    wrong[f"{app}, {way}"].append(f"{name} {seed}")

    rows = {name: scenario_row(total[name], played[name]) for name in names}
    results = {
        "rule": bounds.RULE, "gate": CONSERVATIVE, "seeds": [SEEDS[0], SEEDS[-1]],
        "new_sessions": {name: rows[name] for name in simulate.SCENARIOS},
        "broken_on_purpose": {name: rows[name] for name in simulate.BROKEN},
        "old_schedules": {
            "before": before(), "schedules": {"old, copies and everything": len(DEFECT), "fresh": len(FRESH)},
            "after": {app: {name: {way: schedule_row(count) for way, count in ways.items()}
                            for (label, name), ways in after.items() if label == app} for app in dict.fromkeys(app for app, _ in after)},
            "first_sessions_with_a_wrong_window": {arm: where[:12] for arm, where in wrong.items()}},
        "decisive_pairs": decisive_pairs()}
    results["gates"] = gates(results)
    RESULTS.write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps(results["gates"], indent=1))


def gates(results):
    new, after, pairs = results["new_sessions"], results["old_schedules"]["after"], results["decisive_pairs"]

    def mislabels(way):
        return [name for name, row in new.items() if (row["ways"].get(way, {}).get("over_2_bpm_share") or 0) > .005
                or row["ways"].get(way, {}).get("over_5_bpm")]

    def oversteps(way):
        return [name for name, row in new.items() if way in row["ways"] and (
            row["ways"][way]["near_another_source"] or name in ("desk", "slow workout") and row["ways"][way]["labelled"])]

    def gives_up(way):
        """Scenarios where this way keeps over 10 points fewer of the labels that perfect clocks give."""
        return [name for name, row in new.items() if way in row["ways"] and row["ways"]["perfect clocks"]["labelled"]
                and row["ways"]["contract"]["kept"] - row["ways"][way]["kept"] > .10]

    def missed(way):
        return {app: arms["all"][way]["wrong_complete_windows"] for app, arms in after.items() if way in arms["all"]}

    def labels(way):
        rows = [row["ways"][way] for row in new.values()]
        bad, five, labelled = (sum(row[key] for row in rows) for key in ("over_2_bpm", "over_5_bpm", "labelled"))
        return {"scenarios over the limit": mislabels(way), "labelled": labelled, "over 2 BPM": bad,
                "share": share(bad, labelled), "over 5 BPM": five}

    calm, kept = new["calm"], results["broken_on_purpose"]["run IDs kept across restarts"]["ways"]["contract"]["kept"]
    return {
        "1 IDs": {"wrong complete windows": {**missed("contract"), "new sessions": sum(
                      row["wrong_complete_windows"] - row["of_these_for_a_reading_that_no_line_mentions"] for row in new.values())},
                  "and for a late reading that no line mentions": {
                      name: row["of_these_for_a_reading_that_no_line_mentions"] for name, row in new.items()
                      if row["of_these_for_a_reading_that_no_line_mentions"]},
                  "wrong bounds": sum(row["readings"]["wrong_bounds"] for row in new.values())
                  + sum(arms["all"]["contract"]["wrong_bounds"] for arms in after.values())},
        "2 labels": labels("contract"), "2 labels, perfect clocks": labels("perfect clocks"),
        "3 abstention": {"scenarios with a label it must not have": oversteps("contract")},
        "4 nothing dropped": not any(row[key] for row in results["new_sessions"].values() for key in row if key.startswith("files_")),
        "5 yield": {"calm": share(calm["ways"]["contract"]["labelled"], calm["windows_with_readings_all_around"]),
                    **{name + ", kept": {way: new[name]["ways"][way]["kept"] for way in ("contract", "old fields")}
                       for name in ("restarts", "Mac stays up")}},
        "6 need": {**{way: {"mislabels": mislabels(way), "labels what it must not": oversteps(way), "gives up over 10 points": gives_up(way)}
                      for way in WAYS[:4]},
                   "without run IDs": {"kept while the Mac stays up": kept},
                   "without the link": missed("without the link"), "without the closing rule": missed("without the closing rule"),
                   "sample_id alone": missed("sample_id alone"),
                   "labels gained by ignoring workout_mode": {name: [new[name]["ways"][way + ", flag ignored"]["labelled"]
                                                                     for way in ("contract", "perfect clocks")] for name in ("desk", "slow workout")}},
        "decisive pairs": pairs["a repeated number"] == {"same_lines_without_the_link": True, "same_lines_with_it": False}
                          and pairs["a stamp given twice and not counted"]["same_lines_with_the_link"]}


if __name__ == "__main__":
    main()
