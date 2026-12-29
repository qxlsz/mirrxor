"""Does a walk survive the phone's start and check rule, and can a finished walk get in?

The live rule compares the Watch's wall clock with the phone's. The candidate reads only the
phone's clock, which the Watch repeats back. Both keep the same 15 s limit. The Watch and phone
follow IndoorWalk.swift, Relay.swift and the relay trial's schedules at 68f110b. Physical time is
the truth, and is also the phone's wall clock. Nothing here is wired into the app.
"""
import collections
import heapq
import itertools
import random

AGE = 15.0  # seconds, from WorkoutGate. Not a value to tune here

# made: physical time. date: the Watch's wall clock then. heard: (pairing, phone seconds) last heard.
Message = collections.namedtuple("Message", "walk kind made date heard")


class Live:
    """WorkoutGate in watch_reference/WorkoutWire.swift at 68f110b."""

    def __init__(self, pairing, now):
        self.pairing, self.opened = pairing, now
        self.walk = self.contact = None
        self.finished, self.closed = set(), False

    def expired(self, now):
        return now - self.opened >= 900 or (self.contact is not None and now - self.contact >= 15)

    def fresh(self, message, now):
        return 0 <= now - message.date <= AGE

    def in_time(self, message, now):
        """True for a start that belongs to this pairing."""
        return message.date >= self.opened and self.fresh(message, now)

    def when(self, message):
        return message.date

    def takes(self, message, now):
        if self.closed or self.expired(now):
            return False
        if message.kind == "hello":
            return self.walk is None
        if message.kind == "begin":
            if self.walk is not None or message.walk in self.finished or not self.in_time(message, now):
                return False
            self.walk, self.began = message.walk, self.when(message)
        if message.walk != self.walk:
            if message.kind == "end":
                self.finished.add(message.walk)
            return False
        if message.kind == "end":
            self.closed = True
            return True
        if self.when(message) < self.began or not self.fresh(message, now):
            return False
        self.contact = now
        return True


class Echo(Live):
    """The candidate. A message must repeat a time this pairing's clock showed at most 15 s ago.

    The Watch can only have heard that time after the pairing opened, so the message was made
    after it too. Neither wall clock is read.
    """
    says_hello = True

    def fresh(self, message, now):
        return (message.heard is not None and message.heard[0] == self.pairing
                and now - self.opened - message.heard[1] <= AGE)

    in_time = fresh

    def when(self, message):
        return message.made  # stands for sent_us, on the walk's own elapsed clock


class EchoWithoutID(Echo):
    """The candidate with one check removed: it forgets whose clock was heard."""

    def fresh(self, message, now):
        return message.heard is not None and now - self.opened - message.heard[1] <= AGE

    in_time = fresh


def schedule(rule, seed, ahead=None, tidy=False):
    """Run one schedule with the Watch clock `ahead` by some seconds, or by a random amount within 5 s."""
    rng = random.Random(f"{'tidy' if tidy else 'disordered'}/{seed}")
    drawn = rng.uniform(-5, 5)
    offset = drawn if ahead is None else ahead
    events, order, count = [], itertools.count(), collections.Counter()
    hello = getattr(rule, "says_hello", False)

    def at(t, action, *details):
        heapq.heappush(events, (t, next(order), action, details))

    # Phone
    gate, pairings = [None], [0]
    stops = {}  # walk -> the pairing open when its stop arrived, or None

    def pair(now):
        if gate[0] is None:
            pairings[0] += 1
            gate[0] = rule(pairings[0], now)

    def unpair(now):
        gate[0] = None

    def phone_ticks(now):
        if gate[0] and gate[0].expired(now):
            gate[0] = None
        at(now + 5, phone_ticks)

    def phone_gets(now, message):
        door, accepted = gate[0], False
        if door:
            bound, usable = door.walk, not (door.closed or door.expired(now))
            accepted = door.takes(message, now)
            if message.kind in ("begin", "check"):
                judge(now, message, door, bound, usable, accepted)
        if message.kind == "end":
            stops.setdefault(message.walk, door.pairing if door else None)
            if accepted and (tidy or rng.random() < .7):  # else teardown is late
                gate[0] = None
            return
        stamp = (door.pairing, now - door.opened) if door and accepted else None
        at(now + rng.uniform(.02, .3), watch_hears, message.walk, message.kind, accepted, stamp)

    def judge(now, message, door, bound, usable, accepted):
        """Score one start or check against physical truth, never against the gate's own view."""
        finished, late = message.walk in stops, now - message.made > AGE
        before = message.made < door.opened
        if message.kind == "begin" and finished and stops[message.walk] != door.pairing:
            count["overtaken outside the pairing"] += 1
        if accepted:
            count["admitted"] += 1
            count["admitted finished"] += finished
            count["admitted from before pairing"] += before
            count["admitted stale"] += late
            count["unsafe"] += finished or before or late
            return
        if message.kind == "begin":
            wrong_place = bound is not None and bound not in stops  # one live walk per pairing
        else:
            wrong_place = bound != message.walk
        count["safe refusal" if finished or before or late or wrong_place or not usable else "lost"] += 1

    # Watch, following IndoorWalk.swift
    watch = dict(walk=0, active=None, walking=False, replied=0.0, heard=None)
    arrival = [0.0]

    def send(now, walk, kind):
        message = Message(walk, kind, now, now + offset, watch["heard"])
        if not tidy and rng.random() < .03:
            if kind != "end":
                at(now + rng.uniform(.5, 10), watch_hears, walk, kind, False, None)
            return
        if tidy or rng.random() < .75:
            arrives = now + rng.uniform(.02, .3)
        else:
            arrives = now + (rng.uniform(.3, 5) if rng.random() < .6 else rng.uniform(5, 40))
        if tidy:
            arrives = arrival[0] = max(arrives, arrival[0])
        at(arrives, phone_gets, message)

    def start(now, end):
        if watch["active"] is None:
            count["walks"] += 1
            watch.update(walk=watch["walk"] + 1, walking=False, replied=now, heard=None)
            watch["active"] = watch["walk"]
            send(now, watch["active"], "hello" if hello else "begin")
            at(now + 5, watch_ticks, watch["active"])
            at(end, wearer_stops, watch["active"])

    def stop(now):
        walk, watch["active"] = watch["active"], None
        send(now, walk, "end")

    def wearer_stops(now, walk):
        if watch["active"] == walk:
            count["finished"] += watch["walking"]
            stop(now)

    def watch_ticks(now, walk):
        if watch["active"] != walk:
            return
        if now - watch["replied"] >= 15:
            stop(now)
            return
        if watch["walking"]:
            send(now, walk, "check")
        at(now + 5, watch_ticks, walk)

    def watch_hears(now, walk, kind, accepted, stamp):
        if watch["active"] != walk:
            return
        if not accepted:
            stop(now)
            return
        watch.update(replied=now, heard=stamp)
        if kind == "hello":
            send(now, walk, "begin")
        elif kind == "begin":
            watch["walking"] = True

    # People, with the relay trial's ranges
    if tidy:
        t = 0.0
        for _ in range(3):
            at(t, pair)
            t += rng.uniform(.5, 3)
            end = t + rng.uniform(3, 50)
            at(t, start, end)
            t = end + rng.uniform(3, 10)
    else:
        t = rng.uniform(0, 3)
        for _ in range(4):
            at(t, pair)
            t += rng.uniform(1, 70)
            if rng.random() < .7:
                at(t, unpair)
            t += rng.uniform(.5, 20)
        t = rng.uniform(0, 8)
        for _ in range(4):
            end = t + (rng.uniform(.02, 1.5) if rng.random() < .4 else rng.uniform(2, 50))
            at(t, start, end)
            t = end + rng.uniform(.2, 20)
    at(rng.uniform(0, 5), phone_ticks)
    while events and events[0][0] <= 260:
        now, _, action, details = heapq.heappop(events)
        action(now, *details)
    return count
