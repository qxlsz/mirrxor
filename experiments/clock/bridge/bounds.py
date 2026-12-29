"""Time Watch readings on the Mac clock across both hops, or say why not.

A message arrives after it was sent. That alone bounds the phone's clock against the
Watch's, and this Mac's clock against the phone's. Carrying a reading through both bounds
gives its earliest and latest time, however the delay was split between directions.

What was measured and when it was measured are kept apart. `readings` holds each measurement
once, however often it was sent. `timings()` says how well its time is known.

Every time returned here is provisional. No delay has been measured on a device, so none may
label calibration data yet. Store its rule beside any label it leads to.
"""
import collections
import math

from clockmatch import DRIFT, SLEW, Run

from bridge import wire

RULE = "two-hop/2"  # rule 1 trusted a date shown twice and was rejected, see PLAN.md
LIMIT = .100   # seconds, held_out_midpoint_max_ms_including_uncertainty in docs/experiment-sequence.json
PAIR = .001    # two clocks read together are at most this far apart
TICK = 2e-6    # two times cut to whole microseconds

Provisional = collections.namedtuple("Provisional", "at error rule")
Refused = collections.namedtuple("Refused", "why")


class Bridge:
    """Evidence collected by one Mac receiver, whose clock ID is `mac`.

    readings    {(walk, id): (date in Unix microseconds, thousandths of a BPM)}, each measurement once
    conflicts   {(walk, id)} that arrived with two different contents. They are in neither of the others
    timings()   {(walk, id): time in seconds on the Mac clock with its largest error, or a refusal}
      epoch       times under one clock ID contradict each other, so the ID covered two clocks
      stepped     the Watch wall clock may have jumped nearby or shown the reading's date twice
      unanswered  no reply came back over one of the hops, so a clock is bounded on one side only
      delay       the delays leave room for more than LIMIT of error, in whichever direction
    """
    limit, least, hop = LIMIT, 0, Run

    def __init__(self, mac):
        self.mac = mac
        self.contents = collections.defaultdict(set)    # (walk, id) -> {(date, mbpm)}
        self.sends = collections.defaultdict(set)       # (walk, id) -> {(Watch elapsed, Watch wall, received)}
        self.pairs = collections.defaultdict(set)       # walk -> {(Watch elapsed, Watch wall)}
        self.radio = collections.defaultdict(self.hop)  # (walk, phone) -> phone clock minus Watch clock
        self.lan = collections.defaultdict(self.hop)    # phone -> this Mac's clock minus phone clock
        self.leads = []                                 # (walk, Watch elapsed, phone, Watch wall minus phone wall)

    def receive(self, data, received):
        """Take one line without its newline, and this Mac's elapsed microseconds just after reading it."""
        line = wire.decode("phone_line", data)
        phone, lan = line["phone"], self.lan[line["phone"]]
        _there(lan, line["sent_us"], received)
        if "heard" in line and line["heard"]["mac"] == self.mac:  # another receiver's clock is no use here
            _back(lan, line["heard"]["sent_us"], line["heard"]["got_us"])
        if "relay" not in line:
            return
        got, message = line["relay"]["got_us"], line["relay"]["message"]
        walk, elapsed, wall = message["walk"], message["sent_us"], message["wall_unix_us"]
        self.pairs[walk].add((elapsed, wall))
        self.leads.append((walk, elapsed, phone, wall - elapsed - (line["wall_unix_us"] - line["sent_us"])))
        _there(self.radio[walk, phone], elapsed, got)
        if "heard" in message:
            heard = message["heard"]
            _back(self.radio[walk, heard["phone"]], heard["sent_us"], heard["got_us"])
        if "sample" in message:
            key = walk, message["sample"]["id"]
            self.contents[key].add((message["sample"]["at_unix_us"], message["sample"]["mbpm"]))
            self.sends[key].add((elapsed, wall, received))

    @property
    def readings(self):
        return {key: next(iter(found)) for key, found in self.contents.items() if len(found) == 1}

    @property
    def conflicts(self):
        return {key for key, found in self.contents.items() if len(found) > 1}

    def timings(self):
        """Decide after the session, since later lines can expose a broken clock or a conflict."""
        self._settle()
        return {key: self._time(key[0], date, *min(self.sends[key])[:2])
                for key, (date, _) in sorted(self.readings.items())}

    def _settle(self):
        self.gaps = {walk: list(_gaps(sorted(pairs))) for walk, pairs in self.pairs.items()}
        self.routes = collections.defaultdict(list)
        for (walk, phone), hop in self.radio.items():
            self.routes[walk].append((hop, self.lan[phone]))  # empty for a phone clock only the Watch heard
        for hop in [*self.radio.values(), *self.lan.values()]:
            hop.settle()

    def _time(self, walk, date, sent, wall):
        span = self._measured(walk, date, sent, wall)
        if span is None:
            return Refused("stepped")
        earliest, latest = self._on_mac(walk, *span)
        if math.isinf(latest - earliest):
            return Refused("unanswered")
        error = (latest - earliest) / 2
        if error < self.least:  # earliest comes after latest
            return Refused("epoch")
        if error > self.limit:
            return Refused("delay")
        return Provisional(earliest + error, error, RULE)

    def _on_mac(self, walk, earliest, latest):
        """Carry a span of Watch time over both hops. Every phone clock heard gives its own bounds."""
        spans = [lan.on_mac(*radio.on_mac(earliest, latest)) for radio, lan in self.routes[walk]]
        return max(low for low, _ in spans), min(high for _, high in spans)

    def _measured(self, walk, date, sent, wall):
        """Bound a reading on the Watch's elapsed clock, or return None if its date cannot be trusted.

        HealthKit dates a reading by the Watch wall clock. After a step back that clock shows some
        dates twice. So exactly one moment of the walk may fit the date, and the clock must not have
        stepped at that moment or between it and the sending.
        """
        found = None
        for start, end, low, high, slack, stepped in self.gaps[walk]:
            if start >= sent:
                break
            for least, most in ((low, low), (high, high)) if stepped else ((low, high),):
                earliest, latest = max(start, date - most - slack), min(end, date - least + slack)
                if earliest <= latest:
                    if stepped or (found and earliest > found[1]):
                        return None
                    found = found[0] if found else earliest, latest
            if stepped and found:
                return None
        return found and (found[0] * 1e-6, found[1] * 1e-6)

    def watch_leads(self):
        """For each relayed message, bound how many seconds the Watch wall clock ran ahead of the phone's."""
        self._settle()
        bounds = []
        for walk, elapsed, phone, difference in self.leads:
            low, high = self.radio[walk, phone].on_mac(elapsed * 1e-6, elapsed * 1e-6)
            seconds = (difference + elapsed) * 1e-6
            bounds.append((seconds - high - 2 * PAIR, seconds - low + 2 * PAIR))
        return bounds

    def feed(self, matcher):
        """Hand the same evidence to trial 7's window matcher. Its labels are provisional too."""
        self._settle()
        for walk, pairs in self.pairs.items():
            for elapsed, wall in pairs:
                matcher.watch_clocks(walk, elapsed * 1e-6, wall * 1e-6)
        for (walk, phone), radio in self.radio.items():
            for sent, bound in radio.upper:
                _pass(matcher.to_mac, walk, sent, self.lan[phone].on_mac(sent + bound, sent + bound)[1])
            for got, bound in radio.lower:
                _pass(matcher.to_watch, walk, self.lan[phone].on_mac(got + bound, got + bound)[0], got)
        for (walk, number), (date, mbpm) in self.readings.items():
            sent, wall, received = min(self.sends[walk, number])
            matcher.reading(walk, number, date * 1e-6, mbpm / 1000, wall * 1e-6, sent * 1e-6, received * 1e-6)
        for walk, _ in self.conflicts:  # it counts readings, so one doubtful ID spoils the whole walk
            matcher.runs[walk].conflict = True


def _gaps(pairs):
    """Describe each stretch between neighbouring clock pairs of one walk, in microseconds.

    Yield its start and end, the least and greatest wall minus elapsed time at its ends, how far
    from those the wall clock can have been, and whether it moved too fast for a gradual correction.
    """
    for (start, wall), (end, later) in zip(pairs, pairs[1:]):
        low, high = sorted((wall - start, later - end))
        gradual = math.ceil(PAIR * 1e6 + SLEW * (end - start))
        stepped = high - low > gradual
        yield start, end, low, high, gradual if stepped else math.ceil(PAIR * 1e6 + DRIFT * (end - start)), stepped


def _there(hop, sent, got):
    """The nearer clock read `sent` before the farther clock read `got`."""
    hop.upper.append((sent * 1e-6, (got - sent) * 1e-6 + TICK))


def _back(hop, sent, got):
    """The farther clock read `sent` before the nearer clock read `got`."""
    hop.lower.append((got * 1e-6, (sent - got) * 1e-6 - TICK))


def _pass(accept, walk, sent, received):
    if math.isfinite(sent) and math.isfinite(received):
        accept(walk, sent, received)
