"""Simulated Watch, link and Mac with known physical time.

Imports no matcher. Truth is computed from physical time alone, and a matcher sees only
what a real Mac could record. Times are seconds.
"""
import collections
import math
import random

SCENARIOS = ("steady", "mac_jump", "watch_jump", "repeats", "lag", "sleep",
             "reconnect", "one_sided", "combined")
LENGTH, WINDOW, EPOCH = 1200.0, 30.0, 1767323045.0

Arrival = collections.namedtuple("Arrival", "uptime continuous wall")
Trace = collections.namedtuple(
    "Trace", "events windows measured_in slept eligible resolvable source bpm")


class Mac:
    """Uptime stops during sleep. Continuous time does not. The wall clock can step."""

    def __init__(self, rate, sleeps, wall):
        self.rate, self.sleeps, self.wall = 1 + rate, sleeps, wall

    def continuous(self, t):
        return 5000 + t * self.rate

    def uptime(self, t):
        return 3000 + (t - sum(min(t, b) - a for a, b in self.sleeps if a < t)) * self.rate

    def when(self, uptime):
        """Physical time at which uptime reached this value."""
        t = (uptime - 3000) / self.rate
        for a, b in self.sleeps:
            if t > a:
                t += b - a
        return t

    def awake(self, t):
        return not any(a <= t < b for a, b in self.sleeps)

    def read(self, t):
        return Arrival(self.uptime(t), self.continuous(t), self.wall(t))


def wall_clock(offset, steps):
    return lambda t: EPOCH + t + offset + sum(size for when, size in steps if when <= t)


def jumps(rng):
    return [(rng.uniform(60, LENGTH - 60),
             rng.choice((-1, 1)) * math.exp(rng.uniform(math.log(0.5), math.log(300))))
            for _ in range(rng.randint(1, 3))]


def spells(rng, count, low, high):
    """Draw intervals that stay at least 30 s apart."""
    found = []
    while len(found) < count:
        a = rng.uniform(60, LENGTH - 60 - high)
        b = a + rng.uniform(low, high)
        if all(b + 30 < c or a > d + 30 for c, d in found):
            found.append((a, b))
    return sorted(found)


def heart_rate(rng):
    """Rest and movement levels joined by smooth transitions."""
    levels, t = [], 0
    while t < LENGTH:
        levels.append((t, rng.uniform(58, 125), rng.uniform(15, 45)))
        t += rng.uniform(90, 240)

    def bpm(t):
        value = levels[0][1]
        for (start, level, ease), following in zip(levels, levels[1:] + [(math.inf,)]):
            if t < start:
                break
            value = level + (value - level) * math.exp(-(min(t, following[0]) - start) / ease)
        return round(value)
    return bpm


def simulate(scenario, seed):
    if scenario not in SCENARIOS:
        raise ValueError(scenario)
    rng = random.Random(f"{scenario}/{seed}")

    def has(name):
        return scenario in (name, "combined")

    mac = Mac(rng.uniform(-50e-6, 50e-6),
              spells(rng, rng.randint(1, 3), 20, 300) if has("sleep") else [],
              wall_clock(rng.uniform(-.05, .05), jumps(rng) if has("mac_jump") else []))
    watch_wall = wall_clock(rng.uniform(-.05, .05), jumps(rng) if has("watch_jump") else [])
    watch_rate = 1 + rng.uniform(-50e-6, 50e-6)
    wire = rng.choice((lambda x: math.floor(x * 1000) / 1000, lambda x: round(x, 3)))
    suspended = spells(rng, 2, 20, 120) if has("lag") else []
    base = {way: rng.uniform(.005, .040) for way in ("up", "down")}
    if has("one_sided"):
        base[rng.choice(("up", "down"))] += rng.uniform(.3, 1.5)

    def delay(way):
        late = rng.uniform(0, 10) if has("lag") and rng.random() < .05 else 0
        return base[way] + rng.expovariate(1 / .015) + late

    def resumed(t):
        """First moment at or after t when the Watch app can run."""
        return next((b for a, b in suspended if a <= t < b), t)

    # One launch of the app, or two with a crash between them.
    runs = [["a", rng.uniform(0, 10), LENGTH]]
    if has("reconnect"):
        crash = rng.uniform(200, LENGTH - 200)
        runs = [["a", runs[0][1], crash], ["b", crash + rng.uniform(1, 5), LENGTH]]
    keeps_queue = rng.random() < .5

    # The sensor. Physical measurement times are the ground truth.
    bpm, measurements, t = heart_rate(rng), [], rng.uniform(0, 5)
    while t < LENGTH:
        if rng.random() >= .05:
            measurements.append(t)
        t += 5 + rng.uniform(-.5, .5)

    # HealthKit hands readings to the app in measurement order, some time later.
    lines = {name: [(start, "open", None)] for name, start, _ in runs}
    source, noted = {}, 0
    for index, t in enumerate(measurements):
        noted = resumed(max(noted + .001, t + rng.uniform(.5, 4)))
        for name, start, stop in runs:
            if start <= t and noted < stop:
                times = [noted]
                if has("repeats") and rng.random() < .2:
                    again = resumed(noted + rng.uniform(.01, .4))
                    if again < stop:
                        times.append(again)
                        noted = again
                for moment in times:
                    number = len(lines[name])
                    lines[name].append((moment, number, index))
                    source[name, number] = index

    # The link. Sleep, drops and a crash all break the connection.
    down = [(a, b + rng.uniform(2, 10)) for a, b in mac.sleeps]
    if has("reconnect"):
        down += spells(rng, rng.randint(2, 4), 10, 120)
    received, fastest = [], {"up": math.inf, "down": math.inf}
    for name, start, stop in runs:
        elapsed = lambda t, start=start: wire((t - start) * watch_rate)
        payload = {}
        for moment, number, index in lines[name]:
            beside = wire(watch_wall(moment + rng.uniform(0, .0009)))  # two reads, never one
            payload[number] = (elapsed(moment), beside) if number == "open" else (
                wire(watch_wall(measurements[index])), bpm(measurements[index]),
                beside, elapsed(moment))
        up, links = start + rng.uniform(.2, 1), []
        for a, b in sorted(down):
            if a > up:
                links.append((up, min(a, stop)))
            up = max(up, b)
        links = [(a, b) for a, b in links + [(up, stop)] if a < b]
        if keeps_queue and name == "a" and len(runs) > 1:
            # The next launch still holds the unsent lines and sends them under the old run.
            late = runs[1][1] + rng.uniform(1, 3)
            for a, b in sorted(down):
                late = b if a <= late < b else late
            links.append((late, min([late + 5] + [a for a, _ in down if a > late])))
        pings, pongs, tried = {}, [], 0
        for up, off in links:
            outbox = [(resumed(max(up, moment)), "line", number)
                      for moment, number, _ in lines[name][max(0, tried - 5):] if moment < off]
            tried = max(tried, sum(moment < off for moment, _, _ in lines[name]))
            if has("repeats"):
                outbox += [(sent + rng.uniform(0, 2), kind, number)
                           for sent, kind, number in outbox if rng.random() < .3]
            beat = up
            while beat < min(off, stop):
                outbox.append((resumed(beat), "ping", None))
                beat += 5
            arrives = replies = up
            for sent, kind, number in sorted(outbox, key=lambda item: item[0]):
                arrives = max(arrives, sent + delay("up"))
                if sent >= off or arrives >= off:
                    break
                fastest["up"] = min(fastest["up"], arrives - sent)
                if kind == "line":
                    received.append((arrives, name, number, payload[number]))
                    continue
                known = [pong for pong in pongs if pong[0] <= sent]
                echo = (pings[known[-1][1]], elapsed(known[-1][0])) if known else None
                ping = len(pings)
                answered = arrives + rng.uniform(0, .002)
                pings[ping] = mac.continuous(answered)
                received.append((arrives, name, "ping", (elapsed(sent), pings[ping], echo)))
                replies = max(replies, answered + delay("down"))
                fastest["down"] = min(fastest["down"], replies - answered)
                if replies < off:
                    pongs.append((resumed(replies), ping))

    # What the Mac recorded, in order.
    events = [(t, "clocks", mac.read(t)._replace(continuous=mac.continuous(t + rng.uniform(0, .0009))),
               None, None) for t in map(float, range(int(LENGTH) + 1)) if mac.awake(t)]
    for t, name, number, content in received:
        kind = number if number in ("open", "ping") else "reading"
        body = (number,) + content if kind == "reading" else content
        events.append((t, kind, mac.read(t), name, body))
    events.sort(key=lambda event: event[0])

    # Truth. Which measurements fell in each window, and could anyone have known. Even with
    # perfect clocks, the shortest delay each way leaves that much doubt about the offset.
    windows, measured_in, slept, eligible, resolvable = [], [], [], [], []
    delivered = {name: sorted({measurements[source[name, number]]
                               for _, run, number, _ in received
                               if run == name and (name, number) in source})
                 for name, _, _ in runs}
    begin = mac.uptime(0) + rng.uniform(0, WINDOW)
    while begin + WINDOW < mac.uptime(LENGTH):
        t0, t1 = mac.when(begin), mac.when(begin + WINDOW)
        inside = [i for i, t in enumerate(measurements) if t0 <= t < t1]
        asleep = any(a < t1 and b > t0 for a, b in mac.sleeps)
        windows.append((begin, begin + WINDOW, mac.wall(t0), mac.wall(t1)))
        measured_in.append(inside)
        slept.append(asleep)
        eligible.append(not asleep and any(
            times and times[0] < t0 and times[-1] >= t1
            and all(measurements[i] in times for i in inside) for times in delivered.values()))
        resolvable.append(not any(edge - fastest["up"] < t < edge + fastest["down"]
                                  for t in measurements for edge in (t0, t1)))
        begin += WINDOW
    return Trace([event[1:] for event in events], windows, measured_in, slept, eligible,
                 resolvable, source, [bpm(t) for t in measurements])


def twins():
    """Two histories that give the current two-field line, and its arrival, identically.

    First, the Watch clock steps back 30 s during a pause in readings. Second, the Watch
    clock is steady and HealthKit hands the later readings over 30 s late. Only the Watch
    wall clock read beside its elapsed clock differs.
    """
    def history(stepped):
        def at(t):
            return Arrival(t, t, EPOCH + t)
        events = [(t, "clocks", at(t), None, None) for t in map(float, range(181))]
        events.append((.1, "open", at(.1), "a", (0.0, EPOCH)))
        for sent in map(float, range(1, 180, 5)):
            echo = (sent - 5 + .02, sent - 5 + .04) if sent > 1 else None
            events.append((sent + .02, "ping", at(sent + .02), "a", (sent, sent + .02, echo)))
        measured = []
        for number, stamp in enumerate(range(2, 130, 5), 1):
            late = 30 if stamp > 60 else 0
            measured.append(stamp + (late if stepped else 0))
            noted = stamp + late + .5
            events.append((noted + .5, "reading", at(noted + .5), "a",
                           (number, EPOCH + stamp, 60 + number,
                            EPOCH + noted - (late if stepped else 0), noted)))
        windows = [(t, t + 30.0, EPOCH + t, EPOCH + t + 30) for t in (30.0, 60.0, 90.0)]
        return Trace([event[1:] for event in sorted(events, key=lambda event: event[0])], windows,
                     [[i for i, t in enumerate(measured) if start <= t < end]
                      for start, end, _, _ in windows], [False] * 3, [True] * 3, [True] * 3,
                     {("a", i + 1): i for i in range(len(measured))},
                     [61 + i for i in range(len(measured))])
    return history(True), history(False)


def score(trace, labels):
    """Compare labels, as {window index: [(run, number), ...]}, with physical truth."""
    total = collections.Counter(
        windows=len(trace.windows), eligible=sum(trace.eligible),
        resolvable=sum(map(min, trace.eligible, trace.resolvable)))
    errors = []
    for window, keys in labels.items():
        got, true = [trace.source[key] for key in keys], trace.measured_in[window]
        total["labelled"] += 1
        total["labelled_eligible"] += trace.eligible[window]
        total["misplaced"] += sum(i not in true for i in got)
        total["repeated"] += len(got) - len(set(got))
        total["slept"] += trace.slept[window]
        total["wrong"] += sorted(got) != true or trace.slept[window]
        if got and true and not trace.slept[window]:
            errors.append(abs(sum(trace.bpm[i] for i in got) / len(got)
                              - sum(trace.bpm[i] for i in true) / len(true)))
    return total, errors
