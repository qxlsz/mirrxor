"""What the Mac makes of version 2 lines: one trace file that lists every Watch reading, says how well its time is
known, and gives a window a label only where the pulse held still.

Nothing is judged anew here. Times come from rule 2 in bridge/bounds.py, complete windows from clockmatch.py and
labels from experiments/support/steady_gate.py, all unchanged. This module keeps the books between them.

    receiver = Receiver(mac_clock_run_id)
    receiver.receive(line, elapsed_us)           # every line, with this Mac's clock read just after it
    trace = receiver.trace(app, starts, clocks)  # app is the schema 1 trace of mac_app/comparison.py at 5ba3b0e
    check(trace)                                 # anyone can do this later with the file alone

Every label is provisional. No device has produced one of these lines yet.
"""
import bisect
import collections
import math

import clockmatch
import steady_gate as gate
from bridge import bounds
from bridge import wire as version1

from trace_contract import wire

BEFORE, AFTER = gate.GateConfig().bracket_pre_s, gate.GateConfig().bracket_post_s  # what the gate looks at, in seconds
WHY_UNTIMED = ("epoch", "stepped", "unanswered", "repeated", "no_watch_clock")
WINDOWS = ("complete", "waiting", "unsure", "gap", "broken")
DAY = 86_400_000  # milliseconds

# All that mac_app/comparison.py at 5ba3b0e can write.
_TRACE = {"schema_version", "decoder", "purpose", "camera_category", "max_lag_s", "windows"}
_ROW = {"start_s", "end_s", "status", "reasons", "quality", "camera_bpm", "watch"}
_PAIR = {"bpm", "source", "observed_s", "end_minus_observed_s", "age_at_receipt_s", "provisional", "uncertainty"}
CAMERAS = ("Mac webcam", "iPhone Continuity Camera", "Other / unknown")
REASONS = set("""short low_fps face gap color_jump flat outside_band stale_chroma edge temporal_noise spatial_correlation unstable
                 pos_disagreement weak_consensus weak_peak competing_peak other""".split())
_WORDS = {"Pulse v0.4", "research handback", "local only", *CAMERAS, "accepted", "withheld", *REASONS, "relay", "csv", "typed",
          "typing time, possible repeat", "unknown Watch clock offset and measurement interval"}
SAMPLE = ["sample_id", "previous_sample_id", "number", "watch_clock_run_id", "workout_mode", "source_provenance", "bpm",
          "clock_bound_ms", "clock_status", "received_ms"]  # one entry of watch_samples
_EMPTY = dict.fromkeys(("label_bpm", "interval_low_bpm", "interval_high_bpm", "max_gap_s", "median_gap_s", "slope_bpm_s",
                        "spread_bpm", "camera_minus_steady_bpm", "live_watch_minus_steady_bpm"))

Stamp = collections.namedtuple("Stamp", "run number previous date workout source mbpm")


class _Timer(bounds.Bridge):
    """Rule 2 with one more refusal. The gate puts its own limit on a bound, so none is needed here.

    An app that starts again may be handed a reading from before. If the Watch clock stepped back in between, its date
    looks like a later moment. So a date that an earlier run may have shown is refused, as rule 3 does within one ID.
    """
    limit = math.inf

    def _settle(self):
        super()._settle()
        self.shown, latest, reached = {}, -math.inf, 0  # run -> the latest date shown before it began, in Unix microseconds
        last = None
        for walk, pairs in sorted(self.pairs.items(), key=lambda item: self._sent(item[0], min(item[1]))[1]):
            if last is not None:
                # At the most, since the run before this spoke last, or since this Mac's clock began if nothing bounds that.
                since = max(self._sent(walk, min(pairs))[1] - reached, 0)
                latest = max(latest, last + since * (1 + clockmatch.SLEW) * 1e6 + bounds.PAIR * 1e6)
            self.shown[walk] = latest
            latest, last = max(latest, *(wall for _, wall in pairs)), max(pairs)[1]
            reached = max(reached, self._sent(walk, max(pairs))[0])

    def _sent(self, walk, pair):
        """The earliest and latest moment, on this Mac's clock, at which a run read this pair of clocks."""
        return self._on_mac(walk, pair[0] * 1e-6, pair[0] * 1e-6)

    def _measured(self, walk, date, sent, wall):
        return None if date <= self.shown[walk] else super()._measured(walk, date, sent, wall)


class Receiver:
    """The evidence collected in one run of this Mac's clock, whose ID is `mac`.

    lines   how many lines were taken, and how many refused for which reason
    stamps  {sample_id: {Stamp}}, everything ever said about a reading. More than one stamp means a faulty app
    """

    def __init__(self, mac):
        self.names = {}
        self.timer = _Timer(self._name(mac))
        self.lines = dict.fromkeys(("taken", "malformed", "version", "epoch"), 0)
        self.stamps, self.arrived = collections.defaultdict(set), {}

    def _name(self, run):
        """Rule 2 reads version 1, whose IDs have 16 digits. Give every UUID one of its own."""
        return self.names.setdefault(run, f"{len(self.names):016x}")

    def receive(self, data, received):
        """Take one line without its newline, and this Mac's elapsed microseconds just after reading it."""
        try:
            line = wire.decode("phone_line", data)
        except wire.WireError as why:
            self.lines[str(why)] += 1
            return
        self.lines["taken"] += 1
        plain = {"v": 1, "phone": self._name(line["phone_clock_run_id"]), "sent_us": line["sent_us"],
                 "wall_unix_us": line["wall_unix_us"]}
        if "heard" in line:
            plain["heard"] = self._heard("mac", line["heard"])
        if "desk" in line:
            self._keep(None, line["desk"], received)
        if "relay" in line:
            message = line["relay"]["message"]
            relayed = {"v": 1, "walk": self._name(message["watch_clock_run_id"]),
                       **{name: message[name] for name in ("kind", "sent_us", "wall_unix_us")}}
            if "heard" in message:
                relayed["heard"] = self._heard("phone", message["heard"])
            if "sample" in message:
                sample = message["sample"]
                self._keep(message["watch_clock_run_id"], sample, received)
                # Version 1 cannot leave the BPM out. The rules only use it to notice two readings under one number.
                relayed["sample"] = {"id": sample["number"], "at_unix_us": sample["at_unix_us"], "mbpm": sample.get("mbpm", 1)}
            plain["relay"] = {"got_us": line["relay"]["got_us"], "message": relayed}
        self.timer.receive(version1.encode("phone_line", plain), received)

    def _heard(self, clock, heard):
        return {clock: self._name(heard[clock + "_clock_run_id"]), "sent_us": heard["sent_us"], "got_us": heard["got_us"]}

    def _keep(self, run, sample, received):
        self.stamps[sample["sample_id"]].add(Stamp(
            run, sample.get("number"), sample.get("previous_sample_id"), sample["at_unix_us"], sample["workout_mode"],
            sample["source_provenance"], sample.get("mbpm")))
        self.arrived[sample["sample_id"]] = min(received, self.arrived.get(sample["sample_id"], received))

    def doubtful(self):
        """Runs that gave an ID or a number to two readings, or whose count and links disagree."""
        owner, found = {}, set()
        for sample, stamps in self.stamps.items():
            for stamp in stamps:
                if stamp.run and (len(stamps) > 1 or owner.setdefault((stamp.run, stamp.number), sample) != sample):
                    found.add(stamp.run)
        return found | self._unlinked(owner)

    def _unlinked(self, owner):
        """A reading that got lost cannot speak up. But the next one names it, and must have the next number."""
        return {stamp.run for stamps in self.stamps.values() for stamp in stamps if stamp.run and (
            owner.get((stamp.run, stamp.number - 1), stamp.previous) != stamp.previous
            or any((other.run, other.number) != (stamp.run, stamp.number - 1) for other in self.stamps.get(stamp.previous, ())))}

    def unconfirmed(self):
        """Readings that the next one does not vouch for, as (run, number) in rule 2's names.

        An app that gives a stamp twice goes on counting. So the number after the repeated one is missing, or belongs to
        a reading from before it and has an earlier date.
        """
        dates = {key: date for key, (date, _) in self.timer.readings.items()}
        return {(run, number) for (run, number), date in dates.items() if dates.get((run, number + 1), -1) < date}

    def samples(self, origin, slack=0):
        """List every reading that arrived, once each. Times are whole milliseconds after `origin`, rounded outwards.

        `origin` is on the clock that stamps the lines, and up to `slack` seconds later.
        """
        timings, doubtful, listed = self.timer.timings(), self.doubtful(), []
        for sample in sorted(self.stamps, key=lambda sample: (self.arrived[sample], sample)):
            stamp, *others = sorted(self.stamps[sample], key=repr)
            bound, status = None, "no_watch_clock" if stamp.run is None else "repeated" if stamp.run in doubtful else "ok"
            if status == "ok":
                timing = timings[self._name(stamp.run), stamp.number]
                if isinstance(timing, bounds.Refused):
                    status = timing.why
                else:
                    bound = [math.floor((timing.at - timing.error - origin - slack) * 1000),
                             math.ceil((timing.at + timing.error - origin) * 1000)]
            listed.append({
                "sample_id": sample, "previous_sample_id": stamp.previous, "number": stamp.number,
                "watch_clock_run_id": stamp.run, "workout_mode": stamp.workout, "source_provenance": stamp.source,
                "bpm": None if others or stamp.mbpm is None else stamp.mbpm / 1000, "clock_bound_ms": bound,
                "clock_status": status, "received_ms": math.floor(self.arrived[sample] / 1000 - origin * 1000)})
        return listed

    def complete(self, spans, clocks):
        """Say for each (start, end) which readings were measured in it, if none can be missing.

        `clocks` is this Mac's uptime and continuous time, read together at least once a second. Spans are on uptime.
        A reading that nobody vouches for still casts doubt where it fits, but may not be needed. So a window has to come
        out complete both with such readings and without them. And no reading without a time may fit into it.
        """
        fits, behind = self.fits(), [continuous - uptime for uptime, continuous in clocks] or [0]
        windows = [other if one["status"] == "complete" else one for one, other in zip(
            self._matched(spans, clocks, ()), self._matched(spans, clocks, self.unconfirmed()))]
        return [{"status": "unsure", "sample_ids": []} if window["status"] == "complete" and any(
                    low <= end + max(behind) and high >= start + min(behind) for low, high in fits) else window
                for window, (start, end) in zip(windows, spans)]

    def fits(self):
        """Every stretch in which the date of a reading without a time fits its own run, on the clock that stamps the lines.

        The matcher counts on readings that come in order. One that comes late, after the Watch clock stepped back, has a
        date that fits a later moment as well, and the matcher puts it there without a doubt.
        """
        timings, found = self.timer.timings(), []
        for (run, number), timing in timings.items():
            if isinstance(timing, bounds.Provisional):
                continue
            date = self.timer.readings[run, number][0]
            for start, end, low, high, slack, stepped in self.timer.gaps[run]:
                for least, most in ((low, low), (high, high)) if stepped else ((low, high),):
                    earliest, latest = max(start, date - most - slack), min(end, date - least + slack)
                    if earliest <= latest:
                        found.append(self.timer._on_mac(run, earliest * 1e-6, latest * 1e-6))
        return found

    def _matched(self, spans, clocks, without):
        matcher = clockmatch.Matcher()
        for uptime, continuous in clocks:
            matcher.mac_clocks(uptime, continuous)
        self.timer.feed(matcher)
        for run, number in without:
            del matcher.runs[run].readings[number]
        for run in matcher.runs.values():
            # Two sources can give a reading the same date. The matcher would take the second for the first, sent again.
            dates = set()
            for number, reading in sorted(run.readings.items()):
                while reading.stamp in dates:
                    reading = reading._replace(stamp=reading.stamp + 1e-6)
                dates.add(reading.stamp)
                run.readings[number] = reading
        for run in self.doubtful():
            matcher.runs[self._name(run)].conflict = True
        owner = {(self._name(stamp.run), stamp.number): sample
                 for sample, stamps in self.stamps.items() for stamp in stamps if stamp.run}
        return [{"status": "complete" if window.status == "ok" else window.status,
                 "sample_ids": [owner[placed.run, placed.number] for placed in window.readings]}
                for window in matcher.match(spans)]

    def adrift(self, samples):
        """Readings from before their own run began, or with no Watch clock, as (date, when it arrived in ms).

        Another run may have been going when one was measured, and its count knows nothing of it. The same measurement
        listed with a time as well does no harm.
        """
        def content(sample):
            stamp = min(self.stamps[sample["sample_id"]], key=repr)
            return stamp.date, stamp.source, stamp.mbpm

        timed, found = {content(sample) for sample in samples if sample["clock_bound_ms"]}, []
        for sample in samples:
            date, run = content(sample)[0], sample["watch_clock_run_id"]
            name = run and self._name(run)
            if not sample["clock_bound_ms"] and content(sample) not in timed and (
                    run is None or date <= max(min(self.timer.pairs[name])[1] + bounds.PAIR * 1e6, self.timer.shown[name])):
                found.append((date, sample["received_ms"]))
        return found

    def trace(self, app, starts, clocks):
        """Return the app's schema 1 trace as schema 2.

        `starts` is when the window of each row began, on this Mac's uptime, which the camera runs on. `clocks` holds
        uptime and the clock that stamps the lines and counts sleep, read together at least once a second.
        """
        origin, behind = starts[0], [continuous - uptime for uptime, continuous in clocks]
        if len(starts) != len(app["windows"]) or any(
                abs(start - origin - row["start_s"]) > .001 for start, row in zip(starts, app["windows"])):
            raise ValueError("rows that are not on the camera's clock")
        if not behind or max(behind) - min(behind) > clockmatch.SLEPT:
            raise ValueError("no clock log, or this Mac slept during the trace")
        samples = self.samples(origin + min(behind), max(behind) - min(behind))
        made, adrift = label(app, samples), self.adrift(samples)
        spans = [(start, start + row["end_s"] - row["start_s"]) for start, row in zip(starts, app["windows"])]
        newest = {sample["sample_id"]: max(wall for _, wall in self.timer.pairs[self._name(sample["watch_clock_run_id"])])
                  for sample in samples if sample["watch_clock_run_id"]}  # the last date that its run is known to have shown
        for row, readings in zip(made["windows"], self.complete(spans, clocks)):
            shown = max((newest[sample] for sample in readings["sample_ids"]), default=math.inf)
            if readings["status"] == "complete" and any(
                    date <= shown and arrived >= row["start_s"] * 1000 for date, arrived in adrift):
                readings = {"status": "unsure", "sample_ids": []}
            row["watch_readings"] = readings
        made["watch_lines"] = dict(self.lines)
        return made


def label(app, samples):
    """Add the steady gate's answer to every row, from the listed readings alone.

    Only an eligible workout reading with a time can carry a label. One from any other source withholds every window
    whose stretch it may lie in. One without a time is not used and leaves a gap, like one that got lost.
    """
    usable = sorted(((low + high) / 2000, (high - low) / 2000, sample["bpm"]) for sample in samples
                    if sample["workout_mode"] and sample["bpm"] is not None and sample["clock_bound_ms"]
                    for low, high in [sample["clock_bound_ms"]])
    times, clocks = [at for at, _, _ in usable], []
    for row in app["windows"]:
        first = max(0, bisect.bisect_right(times, row["start_s"] - BEFORE) - 1)
        last = bisect.bisect_left(times, row["end_s"] + AFTER)
        # The age of the clock evidence is inside the bound already, which widens with every second.
        clocks.append(gate.ClockState("ok", max((slack for _, slack, _ in usable[first:last + 1]), default=0.0), 0.0))
    made = gate.annotate_comparison_trace(
        {**app, "schema_version": 1}, [gate.WatchSample(at, bpm, "workout_relay") for at, _, bpm in usable],
        source="workout_relay", clock=clocks)
    foreign, untimed = _unusable(samples)
    for row in made["windows"]:
        answer, low, high = row["watch_steady_gate"], (row["start_s"] - BEFORE) * 1000, (row["end_s"] + AFTER) * 1000
        sources, clock = ([*sorted({why for start, end, why in stretches if start <= high and end >= low})]
                          for stretches in (foreign, untimed))
        if sources:
            answer.update(_EMPTY, status=gate.STATUS_UNVERIFIED_SOURCE, reasons=sources, uncertainty=gate.UNCERTAINTY_WITHHELD)
        elif clock and answer["status"] in (gate.STATUS_INSUFFICIENT_CONTEXT, gate.STATUS_SPARSE_CADENCE):
            answer.update(status=gate.STATUS_STALE_CLOCK, reasons=clock + answer["reasons"])
    counts = collections.Counter(row["watch_steady_gate"]["status"] for row in made["windows"])
    made["watch_steady_gate_meta"]["status_counts"] = {status: counts[status] for status in gate.ALL_STATUSES if counts[status]}
    made.update(schema_version=2, watch_samples=samples)
    return made


def _unusable(samples):
    """List (earliest, latest, why) for each reading that cannot carry a label, by source and then for want of a time.

    All that is sure of a reading without a time is that it was measured before it arrived. If another source made it,
    that is what counts. For one that is merely not used, its neighbours tell where it was most likely missed.
    """
    runs, foreign, untimed = collections.defaultdict(list), [], []
    for sample in samples:
        runs[sample["watch_clock_run_id"]].append(sample)
    for run in runs.values():
        run.sort(key=lambda sample: (sample["number"] or 0, sample["received_ms"]))
        floors, floor, ceiling = [], -math.inf, math.inf
        for sample in run:
            floors.append(floor)
            floor = sample["clock_bound_ms"][0] if sample["clock_bound_ms"] else floor
        for sample, floor in zip(reversed(run), reversed(floors)):
            low, high = sample["clock_bound_ms"] or (-math.inf, sample["received_ms"])
            if sample["source_provenance"] != "eligible":
                foreign.append((low, high, sample["source_provenance"] + "_source"))
            elif not sample["workout_mode"]:
                foreign.append((low, high, "not_a_workout"))
            elif not sample["clock_bound_ms"]:
                untimed.append((floor, min(high, ceiling), "untimed_" + sample["clock_status"]))
            ceiling = high if sample["clock_bound_ms"] else ceiling
    return foreign, untimed


def original(trace):
    """The app's own schema 1 trace inside a schema 2 file."""
    return {**{name: value for name, value in trace.items() if name in _TRACE}, "schema_version": 1, "windows": [
        {name: value for name, value in row.items() if name not in ("watch_readings", "watch_steady_gate")}
        for row in trace["windows"]]}


def check(trace):
    """Raise ValueError unless a schema 2 file keeps every invariant that a file alone can show."""
    try:
        _check(trace)
    except (AttributeError, KeyError, TypeError) as broken:
        raise ValueError("not a schema 2 trace") from broken


def _check(trace):
    def need(truth, what):
        if not truth:
            raise ValueError(what)

    need(set(trace) == _TRACE | {"watch_samples", "watch_lines", "watch_steady_gate_meta"} and trace["schema_version"] == 2,
         "not a schema 2 trace")
    need(set(trace["watch_lines"]) == {"taken", "malformed", "version", "epoch"}
         and all(type(count) is int and count >= 0 for count in trace["watch_lines"].values())
         and trace["watch_lines"]["taken"] >= len(trace["watch_samples"]), "line counts")
    listed, given = {}, {}
    for sample in trace["watch_samples"]:
        need(set(sample) == set(SAMPLE), "fields of a reading")
        run, number, previous = (sample[name] for name in ("watch_clock_run_id", "number", "previous_sample_id"))
        for value in (sample["sample_id"], run, previous):
            need(value is None or type(value) is str and wire.ID.fullmatch(value), "an ID that is not a random UUID")
        need(sample["sample_id"] and sample["sample_id"] not in listed, "a reading listed twice")
        listed[sample["sample_id"]] = sample
        bound, status, bpm = (sample[name] for name in ("clock_bound_ms", "clock_status", "bpm"))
        need(type(sample["workout_mode"]) is bool and sample["source_provenance"] in wire.SOURCES, "source or mode")
        if run is None:
            need((number, previous, sample["workout_mode"], status) == (None, None, False, "no_watch_clock"), "a desk reading")
        else:
            need(type(number) is int and number >= 1 and (number > 1) == (previous is not None)
                 and status != "no_watch_clock", "the number of a reading")
        need(bpm is None or sample["source_provenance"] == "eligible" and type(bpm) in (int, float) and 0 < bpm <= 300,
             "a BPM that should not be there")
        need(type(sample["received_ms"]) is int and (status == "ok") == (bound is not None)
             and status in ("ok", *WHY_UNTIMED), "how well a time is known")
        need(bound is None or type(bound) is list and list(map(type, bound)) == [int, int]
             and bound[0] <= min(bound[1], sample["received_ms"]), "a clock bound")
        # An elapsed clock ends after a day, so anything larger was counted from 1970 and would give the date away.
        need(all(abs(at) <= DAY for at in (sample["received_ms"], *(bound or ()))), "a time that is not relative")
        if status not in ("repeated", "no_watch_clock"):
            need(given.setdefault((run, number), sample["sample_id"]) == sample["sample_id"], "a number given twice")
    for sample in listed.values():
        need(sample["clock_status"] == "repeated" or given.get(
            (sample["watch_clock_run_id"], (sample["number"] or 0) - 1), sample["previous_sample_id"]) == sample["previous_sample_id"],
            "a link that does not fit the count")
    timed = sorted((*sample["clock_bound_ms"], sample["sample_id"]) for sample in listed.values() if sample["clock_bound_ms"])
    edge = -1
    for row in trace["windows"]:
        need(_ROW | {"watch_readings", "watch_steady_gate"} <= set(row) <= _ROW | {
            "watch_readings", "watch_steady_gate", "green_ac_10hz"}, "fields of a row")
        need(edge < row["start_s"] < row["end_s"] <= DAY / 1000 and (edge >= 0 or row["start_s"] == 0), "the order of the rows")
        edge = row["start_s"]
        answer, readings = row["watch_steady_gate"], row["watch_readings"]
        need(answer["status"] in gate.ALL_STATUSES and answer["provisional"] is True
             and (answer["label_bpm"] is not None) == (answer["status"] == gate.STATUS_STEADY) == (not answer["reasons"]), "a label")
        need(set(readings) == {"status", "sample_ids"} and readings["status"] in WINDOWS
             and (readings["status"] == "complete" or not readings["sample_ids"]), "the readings of a window")
        inside = [listed.get(sample) for sample in readings["sample_ids"]]
        need(None not in inside and len({sample["watch_clock_run_id"] for sample in inside}) <= 1, "an unlisted reading")
        need([sample["number"] for sample in inside] == sorted({sample["number"] for sample in inside}), "the order of a window")
        start, end = row["start_s"] * 1000, row["end_s"] * 1000
        need(all(sample["clock_bound_ms"][0] < end and sample["clock_bound_ms"][1] >= start
                 for sample in inside if sample["clock_bound_ms"]), "a reading outside its window")
        if readings["status"] == "complete":
            sure = timed[bisect.bisect_left(timed, (start,)):bisect.bisect_left(timed, (end,))]
            need({sample for _, latest, sample in sure if latest < end} <= set(readings["sample_ids"]), "a complete window that leaves one out")
            # One before the window, every one in it, the one that closes it and the one that vouches for that.
            need(not inside or all((inside[0]["watch_clock_run_id"], number) in given for number in range(
                inside[0]["number"] - 1, inside[-1]["number"] + 3)), "a complete window with a gap in the count")
    _plain(original(trace), need)
    again = label(original(trace), trace["watch_samples"])
    need(again["watch_steady_gate_meta"] == trace["watch_steady_gate_meta"] and [row["watch_steady_gate"] for row in again["windows"]]
         == [row["watch_steady_gate"] for row in trace["windows"]], "labels that do not follow from the listed readings")


def _plain(node, need):
    """The app's part may hold only its own names and words, and no number that could be a date."""
    if isinstance(node, dict):
        need(node.keys() <= _TRACE | _ROW | _PAIR | {"green_ac_10hz"}, "a name that the app does not use")
        node = node.values()
    if isinstance(node, str):
        need(node in _WORDS, "a text that the app does not write")
    elif node is not None and not isinstance(node, (bool, int, float)):
        for item in node:
            _plain(item, need)
    elif node is not None:
        need(abs(node) <= DAY, "a number that could be a date")
