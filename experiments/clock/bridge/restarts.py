"""Simulated sessions whose clocks start again, stop and reuse IDs, as the Mac would see them in either design.

Truth is physical time. This file knows the codec and the clock model of simulate.py, and nothing that judges a
reading. Every delay is invented. Times are seconds unless a name ends in _us.
"""
import collections
import heapq
import itertools
import math
import random

from bridge import wire
from bridge.simulate import EPOCH, Clock, wall_clock

LENGTH, DEVICES = 900.0, ("watch", "phone", "mac")
FAULTS = ("slow side", "copies", "jumps", "stops", "late")
# What the rules take for granted, broken on purpose: replies up to 40 s late, a walk handed readings from up to
# 10 s before it began, a Watch clock that stands still in sleep, and a radio that mixes up the order.
BROKEN = ("very late", "early readings", "naps", "disorder")

# One run of the Mac: its clock ID, its physical clock for scoring only, when it ran on that clock, the lines it read
# as (bytes, own microseconds) with a phone clock and in held echo, and which reading came from which Watch run.
Receiver = collections.namedtuple("Receiver", "mac clock up lines held got")
# sensor: when each reading was measured. source: (walk, ID, date) -> index in sensor. walks: (begin, end) of each.
Session = collections.namedtuple("Session", "receivers sensor source walks")


class Napping(Clock):
    """An elapsed clock that stands still for a while, as one that did not count sleep would."""
    naps = ()

    def seconds(self, t):
        return super().seconds(t - sum(max(0, min(t, b) - max(a, self.start)) for a, b in self.naps))


def lives(rng, restarting, stops, bursts):
    """Draw when each device's session runs, as {device: [(begin, end)]}, and when the wearer stopped."""
    breaks = collections.defaultdict(list)
    for device in restarting:
        for _ in range(1 if len(restarting) == 1 else rng.randint(1, 2)):
            at = rng.uniform(20, LENGTH - 20)
            for _ in range(rng.randint(2, 3) if rng.random() < bursts else 1):
                breaks[device].append((at, at + rng.uniform(.5, 5)))
                at = breaks[device][-1][1] + rng.uniform(.3, 10)
    stopped = []
    for _ in range(rng.randint(1, 2) if stops else 0):
        at = rng.uniform(60, LENGTH - 60)
        again = at + rng.uniform(3, 20)
        stopped.append(at)
        breaks["watch"].append((at, again + rng.uniform(1, 3)))
        for device in ("phone", "mac"):
            if rng.random() < .5:
                breaks[device].append((at + rng.uniform(.05, 1), again + rng.uniform(0, 1)))
        for a, b in ((at - 20, at), (again + 3, again + 25)):
            if rng.random() < .5:
                crash = rng.uniform(a, b)
                breaks[rng.choice(DEVICES)].append((crash, crash + rng.uniform(.5, 5)))
    found = {}
    for device in DEVICES:
        begin, found[device] = {"mac": 0, "phone": .5, "watch": 3}[device] + rng.uniform(0, .5), []
        for end, again in sorted(breaks[device]):
            if end > begin + .2:
                found[device].append((begin, end))
            begin = max(begin, again)
        if begin < LENGTH - 1:
            found[device].append((begin, LENGTH))
    return found, stopped


def simulate(restarting, faults, seed, reuse=None):
    """Run one 15-minute session in which the clocks of the `restarting` devices start again.

    `reuse` says whether a device's later runs keep its first ID. By default each device does half the time. The
    same seed gives the same delays whatever it says, so sessions with old and with new IDs can be compared.
    """
    rng = random.Random(f"restarts/{'+'.join(restarting)}/{'+'.join(faults)}/{seed}")
    ids, has = random.Random(f"ids/{seed}"), faults.__contains__
    runs, stopped = lives(rng, restarting, has("stops"), 1 if has("late") or has("very late") else .25)
    keeps = {device: ids.random() < .5 if reuse is None else reuse for device in DEVICES}
    clocks = {}
    for device in DEVICES:
        rate, first = rng.uniform(-50e-6, 50e-6), f"{ids.getrandbits(64):016x}"
        kind = Napping if has("naps") and device == "watch" else Clock
        clocks[device] = [(a, b, kind(first if keeps[device] else f"{ids.getrandbits(64):016x}", a, rate))
                          for a, b in runs[device]]
    if has("naps"):
        naps = [(at, at + rng.uniform(2, 30)) for at in (rng.uniform(first, first + 200) for first in (60, 320, 580))]
        for _, _, clock in clocks["watch"]:
            clock.naps = naps

    steps, slew = [], None
    if has("jumps"):
        away = [(a, b) for (_, a), (b, _) in zip(runs["watch"], runs["watch"][1:])]  # while its app is down
        for _ in range(rng.randint(1, 3)):
            steps.append((rng.uniform(*rng.choice(away)) if away and rng.random() < .5 else rng.uniform(10, LENGTH - 10),
                          rng.choice((-1, 1)) * math.exp(rng.uniform(math.log(.05), math.log(300)))))
        slew = rng.uniform(60, LENGTH - 60), rng.choice((-1, 1)) * rng.uniform(.02, .1)
    walls = {"watch": wall_clock(rng.uniform(-.05, .05), steps, slew),
             "phone": wall_clock(rng.uniform(-.05, .05), [], None)}

    def alive(device, t):
        return next((clock for a, b, clock in clocks[device] if a <= t < b), None)

    base = {"up": rng.uniform(.010, .060), "down": rng.uniform(.010, .060),
            "to_mac": rng.uniform(.001, .005), "from_mac": rng.uniform(.001, .005)}
    if has("slow side"):
        base[rng.choice(tuple(base))] += rng.uniform(0, .5)
    often, most = (.3, 40) if has("very late") else (.3, 5) if has("late") else (.05, 2)
    last, busy = collections.defaultdict(lambda: -math.inf), [-math.inf]

    def carry(way, sent, queue=None):
        """Return the arrival time, or None when the radio loses the message. Each direction keeps its order."""
        radio = way in ("up", "down")
        delay = base[way] + rng.expovariate(1 / (.015 if radio else .003))
        if radio:
            delay += rng.uniform(.1, most) if rng.random() < often else 0
            if rng.random() < .05:
                return None
            if has("disorder"):
                return sent + delay
        last[queue or way] = max(last[queue or way], sent + delay)
        return last[queue or way]

    events, order = [], itertools.count()

    def at(t, action, *details):
        heapq.heappush(events, (t, next(order), action, details))

    receivers = {clock: Receiver(clock.name, clock, (clock.seconds(a), clock.seconds(b)), [], [], set())
                 for a, b, clock in clocks["mac"]}
    source = {}
    heard, held = {}, {}  # Watch clock -> the last time it heard of the phone's clock, and of the Mac's in held echo
    answer = {}           # phone clock -> the last time it heard of the Mac's

    def watch_sends(now, clock, kind, sample=None, index=None):
        """A relaunched app still sends saved readings if it kept the walk ID, stamped by the clock it has now."""
        current = alive("watch", now)
        if current is None or (sample is None and current is not clock):
            return
        if current.name != clock.name:
            kind, sample, index = "check", None, None
        message = {"v": 1, "walk": current.name, "kind": kind, "sent_us": current.us(now),
                   "wall_unix_us": math.floor(walls["watch"](now + rng.uniform(0, .0009)) * 1e6)}
        views = []
        for quotes in (heard, held):
            views.append(dict(message))
            if current in quotes:
                views[-1]["heard"] = quotes[current]
            if sample:
                views[-1]["sample"] = sample
        for _ in range(2 if has("copies") and rng.random() < .1 else 1):
            arrives = carry("up", now)
            if arrives is not None:
                at(arrives, phone_gets, current, views, index)

    def phone_gets(now, watch, views, index):
        phone = alive("phone", now)
        if phone:
            busy[0] = max(busy[0], now) + rng.uniform(.001, .005) + (rng.uniform(.05, 1) if rng.random() < .05 else 0)
            at(busy[0], phone_relays, phone, watch, views, phone.us(now), index)

    def phone_relays(now, phone, watch, views, got_us, index):
        if alive("phone", now) is phone:
            phone_sends(now, phone, {"got_us": got_us, "message": views[0]}, watch, views[1], index)
            arrives = carry("down", now)
            if arrives is not None:
                at(arrives, watch_hears, watch, heard, {"phone": phone.name, "sent_us": phone.us(now)})

    def watch_hears(now, watch, quotes, reply):
        if alive("watch", now) is watch:
            quotes[watch] = {**reply, "got_us": watch.us(now)}

    def phone_sends(now, phone, relay=None, watch=None, view=None, index=None):
        if alive("phone", now) is phone:
            line = {"v": 1, "phone": phone.name, "sent_us": phone.us(now), "wall_unix_us": math.floor(walls["phone"](now) * 1e6)}
            if phone in answer:
                line["heard"] = answer[phone]
            if relay:
                line["relay"] = relay
            at(carry("to_mac", now), mac_gets, phone, line, watch, view, index)

    def mac_gets(now, phone, line, watch, view, index):
        mac = alive("mac", now)
        if mac:
            receiver, us = receivers[mac], mac.us(now)
            receiver.lines.append((wire.encode("phone_line", line), us))
            if view:
                receiver.held.append((held_line(mac.name, us, view), us))
            if index is not None:
                receiver.got.add((index, watch))
            at(now + rng.uniform(0, .002), mac_answers, mac, phone, watch if view else None)

    def mac_answers(now, mac, phone, watch):
        if alive("mac", now) is mac:
            at(carry("from_mac", now), phone_called, phone, {"mac": mac.name, "sent_us": mac.us(now)}, watch)

    def phone_called(now, *details):
        at(max(now, busy[0]), phone_hears, *details)

    def phone_hears(now, phone, reply, watch):
        if alive("phone", now) is phone:
            answer[phone] = {**reply, "got_us": phone.us(now)}
            arrives = carry("down", now, "held") if watch else None  # held echo answers the Watch only now
            if arrives is not None:
                at(arrives, watch_hears, watch, held, {"phone": reply["mac"], "sent_us": reply["sent_us"]})

    # The sensor never stops. An app gets what was measured in its walk, in order, some time later.
    sensor, t = [], rng.uniform(0, 5)
    while t < LENGTH:
        if rng.random() >= .05:
            sensor.append(t)
        t += 5 + rng.uniform(-.5, .5)
    counts_on, catches_up = rng.random() < .5, rng.random() < .5  # what an app relaunched under the old walk ID does
    number = taken = 0
    for k, (a, b, clock) in enumerate(clocks["watch"]):
        resumed = k and keeps["watch"] and clocks["watch"][k - 1][1] not in stopped
        number = number if resumed and counts_on else 0
        since = taken if resumed and catches_up else a - 10 if has("early readings") else a
        at(a + .05, watch_sends, clock, "hello")
        at(a + 1, watch_sends, clock, "begin")
        for beat in range(1, int((b - a) / 5) + 1):
            at(a + 5 * beat, watch_sends, clock, "check")
        if b in stopped:
            at(b - 1e-6, watch_sends, clock, "end")
        twice = has("copies") and rng.random() < 1 / 3  # the app gives a few IDs to two readings
        slips = {rng.randint(10, 160): rng.randint(1, 9) for _ in range(rng.randint(1, 3))} if twice else {}
        noted = a + (rng.uniform(.2, 2) if since < a else 0)
        for index, measured in enumerate(sensor):
            if measured <= since:
                continue
            noted = max(noted + .001, measured + rng.uniform(.5, 4))
            if noted >= b:
                break
            number, taken = number + 1, measured
            sample = {"id": number - slips.get(number, 0), "at_unix_us": math.floor(walls["watch"](measured) * 1e6),
                      "mbpm": 1000 * rng.randint(55, 130)}
            source[clock.name, sample["id"], sample["at_unix_us"]] = index
            at(noted, watch_sends, clock, "sample", sample, index)
            for _ in range(rng.randint(1, 2) if has("copies") and rng.random() < .3 else 0):
                at(noted + rng.uniform(.2, 30), watch_sends, clock, "sample", sample, index)
    for a, b, clock in clocks["phone"]:
        for beat in range(int((b - a) / 5) + 1):
            at(a + .1 + 5 * beat, phone_sends, clock)

    while events and events[0][0] < LENGTH:
        now, _, action, details = heapq.heappop(events)
        action(now, *details)
    return Session(list(receivers.values()), sensor, source, runs["watch"])


def held_line(mac, got_us, view):
    """What the Mac holds in held echo: a Watch message quoting the Mac's own clock, and when it arrived.

    Written as a phone line whose phone clock is the Mac's own, so both designs meet the same rules.
    """
    return wire.encode("phone_line", {
        "v": 1, "phone": mac, "sent_us": got_us, "wall_unix_us": view["wall_unix_us"],
        "heard": {"mac": mac, "sent_us": got_us, "got_us": got_us}, "relay": {"got_us": got_us, "message": view}})


def twins(reused=True):
    """Two histories, each as (lines, held echo's lines, {(walk, ID): true time}). Whole microseconds, perfect clocks.

    A phone runs from second 0 to 8 and again from second 10, and the Mac listens from second 10. A walk of 7.5 s is
    relayed by the second run. In the first history it begins at second 11, messages take 20 ms and the phone answers
    at once. In the second it begins at second 9, messages take 2.02 s and it hears what the first run said 8.02 s ago.
    """
    s, walk, mac, unix = 1_000_000, "aa" * 8, "cc" * 8, int(EPOCH) * 1_000_000
    phones, histories = (("ee" if not reused else "bb") * 8, "bb" * 8), []
    for began, speaker in ((11 * s, 1), (9 * s, 0)):
        lines, held, truth, quoted, answered, sample = [], [], {}, None, None, 0
        for sent in (50_000, 1 * s, 3 * s, 4 * s, 5 * s, 6 * s, 7 * s):
            got = sent + 1_020_000  # the same on the second run's clock in both histories
            message = {"v": 1, "walk": walk, "kind": "sample" if sent in (3 * s, 5 * s, 7 * s) else "check",
                       "sent_us": sent, "wall_unix_us": unix + sent}
            if message["kind"] == "sample":
                sample += 1
                message["sample"] = {"id": sample, "at_unix_us": unix + sent - 1 * s, "mbpm": 70_000}
                truth[walk, sample] = (began - 10 * s + sent - 1 * s) * 1e-6
            line = {"v": 1, "phone": phones[1], "sent_us": got, "wall_unix_us": unix + got}
            if answered:
                line["heard"] = {"mac": mac, "sent_us": answered, "got_us": answered + 5_000}
            view = dict(message)
            if quoted:
                heard = quoted + 20_000 - 1 * s
                message["heard"] = {"phone": phones[speaker], "sent_us": quoted, "got_us": heard}
                if speaker:  # in the second history nothing this Mac said has reached the Watch
                    view["heard"] = {"phone": mac, "sent_us": quoted + 5_000, "got_us": heard + 10_000}
            line["relay"] = {"got_us": got, "message": message}
            lines.append((wire.encode("phone_line", line), got + 5_000))
            held.append((held_line(mac, got + 5_000, view), got + 5_000))
            quoted, answered = got, got + 5_000
        histories.append((lines, held, truth))
    return histories
