"""What the Mac makes of version 2 lines: one trace file that lists every Watch reading, says how well its time is
known, and gives a window a label only where the pulse held still.

Nothing is judged anew here. Times come from rule 2 in bridge/bounds.py, complete windows from clockmatch.py and
labels from experiments/support/steady_gate.py, all unchanged. This module keeps the books between them.

    receiver = Receiver(mac_clock_run_id)
    receiver.receive(line, elapsed_us)           # every line, with this Mac's clock read just after it
    trace = receiver.trace(app, origin, clocks)  # app is the schema 1 trace of mac_app/comparison.py at 5ba3b0e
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

_TRACE = {"schema_version", "decoder", "purpose", "camera_category", "max_lag_s", "windows"}
_ROW = {"start_s", "end_s", "status", "reasons", "quality", "camera_bpm", "watch"}
_SAMPLE = {"sample_id", "previous_sample_id", "number", "watch_clock_run_id", "workout_mode", "source_provenance", "bpm",
           "clock_bound_ms", "clock_status", "received_ms"}
_EMPTY = dict.fromkeys(("label_bpm", "interval_low_bpm", "interval_high_bpm", "max_gap_s", "median_gap_s", "slope_bpm_s",
                        "spread_bpm", "camera_minus_steady_bpm", "live_watch_minus_steady_bpm"))

Stamp = collections.namedtuple("Stamp", "run number previous date workout source mbpm")


class _Timer(bounds.Bridge):
    """Rule 2. The gate puts its own limit on a bound, so none is needed here."""
    limit = math.inf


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

    def samples(self, origin):
        """List every reading that arrived, once each. Times are whole milliseconds after `origin`, rounded outwards."""
        timings, doubtful, listed = self.timer.timings(), self.doubtful(), []
        for sample in sorted(self.stamps, key=lambda sample: (self.arrived[sample], sample)):
            stamp, *others = sorted(self.stamps[sample], key=repr)
            bound, status = None, "no_watch_clock" if stamp.run is None else "repeated" if stamp.run in doubtful else "ok"
            if status == "ok":
                timing = timings[self._name(stamp.run), stamp.number]
                if isinstance(timing, bounds.Refused):
                    status = timing.why
                else:
                    bound = [math.floor((timing.at - timing.error - origin) * 1000),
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
        """
        matcher = clockmatch.Matcher()
        for uptime, continuous in clocks:
            matcher.mac_clocks(uptime, continuous)
        self.timer.feed(matcher)
        for run in self.doubtful():
            matcher.runs[self._name(run)].conflict = True
        owner = {(self._name(stamp.run), stamp.number): sample
                 for sample, stamps in self.stamps.items() for stamp in stamps if stamp.run}
        return [{"status": "complete" if window.status == "ok" else window.status,
                 "sample_ids": [owner[placed.run, placed.number] for placed in window.readings]}
                for window in matcher.match(spans)]

    def trace(self, app, origin, clocks):
        """Return the app's schema 1 trace as schema 2. `origin` is where its time axis starts on this Mac's clock."""
        made = label(app, self.samples(origin))
        spans = [(row["start_s"] + origin, row["end_s"] + origin) for row in app["windows"]]
        for row, readings in zip(made["windows"], self.complete(spans, clocks)):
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

    A run hands its readings over in the order they were measured. So a reading without a time lies between its
    neighbours, and in any case before it arrived.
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
            low, high = sample["clock_bound_ms"] or (floor, min(ceiling, sample["received_ms"]))
            ceiling = high if sample["clock_bound_ms"] else ceiling
            if sample["source_provenance"] != "eligible":
                foreign.append((low, high, sample["source_provenance"] + "_source"))
            elif not sample["workout_mode"]:
                foreign.append((low, high, "not_a_workout"))
            elif not sample["clock_bound_ms"]:
                untimed.append((low, high, "untimed_" + sample["clock_status"]))
    return foreign, untimed


def mostly_steady(trace):
    """Whether the gate found the pulse steady in most of the windows it could judge.

    Now and then a change slips past the gate. Where a pulse keeps changing there are few labels, so those make up more
    of them. Use a file's labels only if this holds.
    """
    counts = trace["watch_steady_gate_meta"]["status_counts"]
    return counts.get(gate.STATUS_STEADY, 0) > counts.get(gate.STATUS_TRANSIENT_HR, 0)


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
         and all(type(count) is int and count >= 0 for count in trace["watch_lines"].values()), "line counts")
    listed = {}
    for sample in trace["watch_samples"]:
        need(set(sample) == _SAMPLE, "fields of a reading")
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
    for row in trace["windows"]:
        need(_ROW | {"watch_readings", "watch_steady_gate"} <= set(row) <= _ROW | {
            "watch_readings", "watch_steady_gate", "green_ac_10hz"}, "fields of a row")
        answer, readings = row["watch_steady_gate"], row["watch_readings"]
        need(answer["status"] in gate.ALL_STATUSES and answer["provisional"] is True
             and (answer["label_bpm"] is not None) == (answer["status"] == gate.STATUS_STEADY) == (not answer["reasons"]), "a label")
        need(set(readings) == {"status", "sample_ids"} and readings["status"] in WINDOWS
             and (readings["status"] == "complete" or not readings["sample_ids"]), "the readings of a window")
        inside = [listed.get(sample) for sample in readings["sample_ids"]]
        need(None not in inside and len({sample["watch_clock_run_id"] for sample in inside}) <= 1, "an unlisted reading")
        need([sample["number"] for sample in inside] == sorted({sample["number"] for sample in inside}), "the order of a window")
        need(all(sample["clock_bound_ms"][0] < row["end_s"] * 1000 and sample["clock_bound_ms"][1] >= row["start_s"] * 1000
                 for sample in inside if sample["clock_bound_ms"]), "a reading outside its window")
    again = label(original(trace), trace["watch_samples"])
    need(again["watch_steady_gate_meta"] == trace["watch_steady_gate_meta"] and [row["watch_steady_gate"] for row in again["windows"]]
         == [row["watch_steady_gate"] for row in trace["windows"]], "labels that do not follow from the listed readings")
