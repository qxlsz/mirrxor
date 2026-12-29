"""Rule 3. Tell apart the runs of a clock that share one ID, then let rule 2 time the readings.

Offline, for saved lines. Nothing live uses it.

A clock ID should name one run of one clock. When it names two, rule 2 meets a contradiction and refuses every
time that rests on it. Most of that evidence is still good. A message is stamped by the run that sent it, and the
stamps show when that clock started. What is lost is which run a quoted time came from.

It assumes that messages arrive in the order they were sent, that no round trip takes WAIT, and that an app hands
a walk no reading from before the walk began.
"""
import collections
import itertools
import math

from clockmatch import DRIFT, SLEW, Run

from bridge import wire
from bridge.bounds import PAIR, Bridge, Provisional, Refused, _back, _there

RULE = "two-hop/3"
WAIT = 15  # seconds. The live app already ends a walk this long after its last reply

# When a message was sent, by its own clock, and at the earliest and latest by this Mac's. In seconds.
Sent = collections.namedtuple("Sent", "elapsed earliest latest")


def runs(sends):
    """Number the run of the clock behind each message that shares one ID. All zeros means one run.

    A clock starts again after every moment its last run reached. So a restart fits between two messages only if
    each later one allows a start after the latest moment an earlier one proves. Every such place is cut, because
    a cut too many only wastes evidence.
    """
    proven = [*itertools.accumulate((sent.earliest for sent in sends), max)]
    allowed = [sent.latest - sent.elapsed * (1 - DRIFT) for sent in sends]  # the latest start of each clock
    allowed = [*itertools.accumulate(reversed(allowed), min)][::-1]
    cuts = [start > moment for moment, start in zip(proven, allowed[1:])]
    started = max(sent.earliest - sent.elapsed * (1 + DRIFT) for sent in sends)  # the earliest start of the last clock
    if started <= allowed[0] and not any(cut and moment > -math.inf for moment, cut in zip(proven, cuts)):
        return [0] * len(sends)  # nothing shows a restart
    return [*itertools.accumulate(cuts, initial=0)]


class Recovery(Bridge):
    """Answers like Bridge, whose record of what was measured it keeps. Only the times differ."""
    wait, runs, plain = WAIT, staticmethod(runs), Bridge

    def __init__(self, mac):
        super().__init__(mac)
        self.lines, self.found = [], None

    def receive(self, data, received):
        super().receive(data, received)
        self.lines.append((data, received))
        self.found = None

    def timings(self):
        bridge, homes, _ = self.recovered()
        timings = bridge.timings()
        return {key: _ours(timings.get((homes[key], key[1]), Refused("stepped"))) for key in sorted(self.readings)}

    def feed(self, matcher):
        bridge, _, names = self.recovered()
        bridge.feed(matcher)
        for walk in {walk for walk, _ in self.conflicts}:  # as before, one doubtful ID spoils the whole walk
            for name in names[walk]:
                matcher.runs[name].conflict = True

    def recovered(self):
        """Feed rule 2 the same lines with each run under its own name.

        Return that bridge, {(walk, reading ID): name of the run that sent it} and {walk: names of its runs}.
        """
        if not self.found:
            lines = [(wire.decode("phone_line", data), received)
                     for data, received in sorted(self.lines, key=lambda line: line[1])]
            _drop_doubtful_quotes(lines, self.mac, self.wait * 1e6)
            homes, names = self.name_walks(lines, self.name_phones(lines))
            bridge = self.plain(self.mac)
            for line, received in lines:
                bridge.receive(wire.encode("phone_line", line), received)
            self.found = bridge, homes, names
        return self.found

    def name_phones(self, lines):
        """Name each run of each phone clock. Return {name: bounds between it and this Mac's clock}."""
        sends = []
        for line, received in lines:
            quote, earliest = line.get("heard", {}), -math.inf
            if quote.get("mac") == self.mac:
                earliest = quote["sent_us"] * 1e-6 + _since(line)
            sends.append((line["phone"], Sent(line["sent_us"] * 1e-6, earliest, received * 1e-6)))
        names = self.named(sends)
        cut = {phone for (phone, _), name in zip(sends, names) if name != phone}
        lan = collections.defaultdict(Run)
        for (line, received), name in zip(lines, names):
            message = line.get("relay", {}).get("message", {})
            quote = message.get("heard", {})
            if quote.get("phone") == line["phone"]:
                quote["phone"] = name  # an older run is ruled out by now
            elif quote.get("phone") in cut:
                del message["heard"]  # another phone clock, and no telling which run
            line["phone"] = name
            _there(lan[name], line["sent_us"], received)
            if line.get("heard", {}).get("mac") == self.mac:
                _back(lan[name], line["heard"]["sent_us"], line["heard"]["got_us"])
        for hop in lan.values():
            hop.settle()
        return lan

    def name_walks(self, lines, lan):
        """Name each run of each walk's clock. Drop readings with two contents or a date the walk may show twice."""
        messages, sends, reached = [], [], -math.inf
        for line, _ in lines:
            if "relay" in line:
                message, got, earliest = line["relay"]["message"], line["relay"]["got_us"] * 1e-6, -math.inf
                if message.get("heard", {}).get("phone") in lan:
                    then = message["heard"]["sent_us"] * 1e-6
                    earliest = lan[message["heard"]["phone"]].on_mac(then, then)[0] + _since(message)
                messages.append(message)
                sends.append((message["walk"], Sent(message["sent_us"] * 1e-6, earliest,
                                                    lan[line["phone"]].on_mac(got, got)[1])))
        homes, names, floors, conflicts = {}, collections.defaultdict(list), {}, self.conflicts
        walks = collections.defaultdict(lambda: (-math.inf, -math.inf, 0))
        for message, (walk, sent), name in zip(messages, sends, self.named(sends)):
            latest, wall, since = walks[walk]  # the latest date shown so far, the last wall time and when that was
            latest = max(latest, self.shown(wall, sent.latest - since))
            if name not in floors:
                names[walk].append(name)
                floors[name] = latest
            reached = max(reached, sent.earliest)
            walks[walk] = latest, message["wall_unix_us"] * 1e-6, max(reached, sent.latest - WAIT)
            message["walk"] = name
            if "sample" in message:
                key = walk, message["sample"]["id"]
                if (homes.setdefault(key, name) != name or key in conflicts
                        or message["sample"]["at_unix_us"] * 1e-6 <= floors[name]):
                    del message["sample"]
                    message["kind"] = "check"
        return homes, names

    def named(self, sends):
        """Return a name for each (clock ID, Sent). The first run of an ID keeps it."""
        groups = collections.defaultdict(list)
        for clock, sent in sends:
            groups[clock].append(sent)
        numbers = {clock: iter(self.runs(group)) for clock, group in groups.items()}
        return [f"{(int(clock, 16) + next(numbers[clock]) * 0x9e3779b97f4a7c15) % 2 ** 64:016x}" for clock, _ in sends]

    @staticmethod
    def shown(wall, seconds):
        """The latest date a wall clock shows in the `seconds` after it read `wall`, unless it steps ahead and back."""
        return wall + seconds * (1 + SLEW) + PAIR


def _drop_doubtful_quotes(lines, mac, wait):
    """Drop each quoted time that an older run of the clock it names could have sent.

    If one did, the true round trip is longer than the one the stamps imply, by at least the time quoted. So a
    clock that had run for `wait` was quoted by its own run, unless the round trip comes out negative.
    """
    for line, received in lines:
        if line.get("heard", {}).get("mac") == mac and _doubtful(line, received, wait):
            del line["heard"]
        if "relay" in line:
            message = line["relay"]["message"]
            if "heard" in message:
                same = message["heard"]["phone"] == line["phone"]  # otherwise no clock timed the round trip
                if _doubtful(message, line["relay"]["got_us"] if same else math.inf, wait):
                    del message["heard"]


def _doubtful(message, got, wait):
    quoted = message["heard"]["sent_us"]
    return quoted < wait or got - quoted + 2 < _since(message) * 1e6  # 2 us for two cut stamps


def _since(message):
    """The least time, in seconds, from hearing a quoted time to sending the message that quotes it."""
    return (message["sent_us"] - message["heard"]["got_us"]) * 1e-6 * (1 - DRIFT)


def _ours(timing):
    return timing._replace(rule=RULE) if isinstance(timing, Provisional) else timing
