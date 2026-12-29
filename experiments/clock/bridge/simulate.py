"""Simulated Watch, iPhone and Mac exchanging real encoded bytes over two slow hops.

Truth is physical time. This file knows the codec and nothing that judges a reading. Times
are seconds unless a name ends in _us. Every delay is invented.
"""
import collections
import heapq
import itertools
import math
import random

from bridge import wire

SCENARIOS = ("steady", "ahead", "watch_jump", "other_jump", "restart", "one_sided", "stall", "loss",
             "combined",
             "resend")  # added at the coordinator's request after the lock, and not part of combined
LENGTH, EPOCH = 900.0, 1767323045.0

# One Mac receiver: its clock ID, the lines it read as (bytes, own microseconds, own wall seconds),
# the moments it was up on its own clock, and its physical Clock for scoring only.
Receiver = collections.namedtuple("Receiver", "mac lines up clock")
# measured: (walk, ID, date) -> physical time. The rest is what each rival way to time a reading
# may use: finished exchanges on each hop, and Mac times passed on by a phone that adds no clock.
Trace = collections.namedtuple("Trace", "receivers measured radio lan there held prompt")


class Clock:
    """One session's elapsed clock on one device."""

    def __init__(self, name, start, rate):
        self.name, self.start, self.rate = name, start, 1 + rate

    def seconds(self, t):
        return (t - self.start) * self.rate

    def us(self, t):
        return math.floor(self.seconds(t) * 1e6)


def wall_clock(offset, steps, slew):
    """A wall clock with sudden steps and one gradual correction at 5 ms per second."""
    def read(t):
        value = EPOCH + t + offset + sum(size for when, size in steps if when <= t)
        if slew and t > slew[0]:
            value += math.copysign(min(abs(slew[1]), .005 * (t - slew[0])), slew[1])
        return value
    return read


def simulate(scenario, seed, radio=None):
    """Run one 15-minute session. `radio` fixes the radio delay each way instead of drawing it."""
    if scenario not in SCENARIOS:
        raise ValueError(scenario)
    rng = random.Random(f"{'steady' if scenario == 'ahead' else scenario}/{seed}")

    def has(name):
        return scenario in (name, "combined")

    def wall(jumps, ahead=0):
        offset, steps, slew = rng.uniform(-.05, .05) + ahead, [], None
        if jumps:
            steps = [(rng.uniform(60, LENGTH - 60), rng.choice((-1, 1)) *
                      math.exp(rng.uniform(math.log(.05), math.log(300)))) for _ in range(rng.randint(1, 3))]
            slew = rng.uniform(60, LENGTH - 60), rng.choice((-1, 1)) * rng.uniform(.02, .1)
        return wall_clock(offset, steps, slew)

    walls = {"watch": wall(has("watch_jump"), .1 if has("ahead") else 0),
             "phone": wall(has("other_jump")), "mac": wall(has("other_jump"))}

    # Each clock lives once, or twice when the device's session starts again.
    lives, keeps = {}, rng.choice(tuple(walls)) if has("restart") and rng.random() < 1 / 3 else None
    for device in walls:
        rate, name = rng.uniform(-50e-6, 50e-6), f"{rng.getrandbits(64):016x}"
        begin = {"mac": 0, "phone": .5, "watch": 3}[device] + rng.uniform(0, .5)
        lives[device] = [(begin, LENGTH, Clock(name, begin, rate))]
        if has("restart"):
            end = rng.uniform(100, LENGTH - 100)
            again = end + rng.uniform(2, 5)
            name = name if device == keeps else f"{rng.getrandbits(64):016x}"
            lives[device] = [(begin, end, lives[device][0][2]), (again, LENGTH, Clock(name, again, rate))]

    def alive(device, t):
        return next((clock for a, b, clock in lives[device] if a <= t < b), None)

    # Delays. Messages keep their order in each direction, as Apple documents for both transports.
    base = {way: rng.uniform(.010, .060) if radio is None else radio for way in ("up", "down")}
    base.update({way: rng.uniform(.001, .005) for way in ("to_mac", "from_mac")})
    if has("one_sided"):
        base[rng.choice(tuple(base))] += rng.uniform(0, .5)
    gaps = []
    if has("loss"):
        for _ in range(2):
            a = rng.uniform(60, LENGTH - 150)
            gaps.append((a, a + rng.uniform(20, 90)))
    last, busy = collections.defaultdict(lambda: -math.inf), [-math.inf]

    def carry(way, sent, queue=None):
        """Return the arrival time, or None when the radio loses the message."""
        on_radio = way in ("up", "down")
        delay = base[way] + rng.expovariate(1 / (.015 if on_radio else .003))
        if on_radio and has("stall") and rng.random() < .1:
            delay += rng.uniform(.1, 2)
        if on_radio and has("loss") and (rng.random() < .2 or any(a <= sent < b for a, b in gaps)):
            return None
        last[queue or way] = max(last[queue or way], sent + delay)
        return last[queue or way]

    def phone_done(t):
        """The phone's main thread handles one Watch message at a time and sometimes sits on it."""
        busy[0] = max(busy[0], t) + rng.uniform(.001, .005)
        if has("stall") and rng.random() < .3:
            busy[0] += rng.uniform(.05, 1)
        return busy[0]

    events, order = [], itertools.count()

    def at(t, action, *details):
        heapq.heappush(events, (t, next(order), action, details))

    receivers = [Receiver(clock.name, [], (clock.seconds(a), clock.seconds(b)), clock)
                 for a, b, clock in lives["mac"]]
    trace = Trace(receivers, {}, *(collections.defaultdict(list) for _ in range(5)))
    heard = {}     # Watch clock -> what it last heard from the phone
    answer = {}    # phone clock -> what it last heard from the Mac

    def watch_sends(now, clock, kind, sample):
        if alive("watch", now) is not clock:
            return
        message = {"v": 1, "walk": clock.name, "kind": kind, "sent_us": clock.us(now),
                   "wall_unix_us": math.floor(walls["watch"](now + rng.uniform(0, .0009)) * 1e6)}
        if clock in heard:
            message["heard"] = heard[clock]
        if sample:
            message["sample"] = sample
        for _ in range(2 if scenario == "resend" and rng.random() < .1 else 1):  # sometimes delivered twice
            arrives = carry("up", now)
            if arrives is not None:
                at(arrives, phone_gets, clock, wire.encode("watch", message), now)

    def phone_gets(now, watch, data, sent):
        """The delegate runs off the main thread, so its stamp never waits for a busy phone."""
        phone = alive("phone", now)
        if phone is None:
            return
        relay, done = {"got_us": phone.us(now), "message": wire.decode("watch", data)}, phone_done(now)
        at(done, phone_sends, phone, relay, (watch, sent))
        at(done, phone_answers, phone, watch, sent, now)

    def phone_answers(now, phone, watch, sent, got):
        arrives = carry("down", now)
        if arrives is None:
            return
        data = wire.encode("phone_reply", {"v": 1, "phone": phone.name, "sent_us": phone.us(now)})
        at(arrives, watch_hears, watch, data)
        trace.radio[watch.name, phone.name].append(
            (watch.seconds(sent), phone.seconds(got), phone.seconds(now), watch.seconds(arrives)))
        if phone in answer:  # what a prompt echo without a phone clock would pass on instead
            trace.prompt[watch.name, answer[phone]["mac"]].append(
                (answer[phone]["sent_us"] * 1e-6, watch.seconds(arrives)))

    def watch_hears(now, watch, data):
        if alive("watch", now) is watch:
            reply = wire.decode("phone_reply", data)
            heard[watch] = {"phone": reply["phone"], "sent_us": reply["sent_us"], "got_us": watch.us(now)}

    def phone_sends(now, phone, relay, origin):
        line = {"v": 1, "phone": phone.name, "sent_us": phone.us(now),
                "wall_unix_us": math.floor(walls["phone"](now + rng.uniform(0, .0009)) * 1e6)}
        if phone in answer:
            line["heard"] = answer[phone]
        if relay:
            line["relay"] = relay
        at(carry("to_mac", now), mac_gets, phone, wire.encode("phone_line", line), now, origin)

    def mac_gets(now, phone, data, sent, origin):
        mac = alive("mac", now)
        if mac is None:
            return
        receiver = next(receiver for receiver in receivers if receiver.clock is mac)
        receiver.lines.append((data, mac.us(now), walls["mac"](now)))
        if origin:
            trace.there[origin[0].name, mac.name].append((origin[0].seconds(origin[1]), mac.seconds(now)))
        at(now + rng.uniform(0, .002), mac_answers, mac, phone, sent, now, origin)

    def mac_answers(now, mac, phone, sent, got, origin):
        data = wire.encode("mac_reply", {"v": 1, "mac": mac.name, "sent_us": mac.us(now)})
        at(carry("from_mac", now), phone_called, phone, mac, data, (sent, got, now), origin)

    def phone_called(now, *details):
        """Today's connection calls back on the main thread, after whatever it is busy with."""
        at(max(now, busy[0]), phone_hears, *details)

    def phone_hears(now, phone, mac, data, stamps, origin):
        if alive("phone", now) is not phone:
            return
        reply, (sent, got, answered) = wire.decode("mac_reply", data), stamps
        answer[phone] = {"mac": reply["mac"], "sent_us": reply["sent_us"], "got_us": phone.us(now)}
        trace.lan[phone.name, mac.name].append(
            (phone.seconds(sent), mac.seconds(got), mac.seconds(answered), phone.seconds(now)))
        if origin:  # a held echo answers the Watch only now
            arrives = carry("down", now, "held")
            if arrives is not None:
                trace.held[origin[0].name, mac.name].append((mac.seconds(answered), origin[0].seconds(arrives)))

    # What the Watch app does. Readings come in the order they were measured, some time later.
    readings, t = [], rng.uniform(0, 5)
    while t < LENGTH:
        if rng.random() >= .05:
            readings.append(t)
        t += 5 + rng.uniform(-.5, .5)
    for a, b, clock in lives["watch"]:
        at(a + .05, watch_sends, clock, "hello", None)
        at(a + 1, watch_sends, clock, "begin", None)
        for k in range(1, int((b - a) / 5) + 1):
            at(a + 5 * k, watch_sends, clock, "check", None)
        noted, number = a, 0
        faulty = scenario == "resend" and rng.random() < 1 / 3  # the app gives a few IDs out twice
        slips = {rng.randint(40, 160): rng.randint(1, 30) for _ in range(rng.randint(1, 3))} if faulty else {}
        for measured in readings:
            noted = max(noted + .001, measured + rng.uniform(.5, 4))
            if measured >= a and noted < b:
                number += 1
                date = math.floor(walls["watch"](measured) * 1e6)
                sample = {"id": number - slips.get(number, 0), "at_unix_us": date, "mbpm": 1000 * rng.randint(55, 130)}
                trace.measured[clock.name, sample["id"], date] = measured
                at(noted, watch_sends, clock, "sample", sample)
                if scenario == "resend" and rng.random() < .3:
                    for _ in range(rng.randint(1, 2)):
                        at(noted + rng.uniform(.2, 30), watch_sends, clock, "sample", sample)
    for a, b, clock in lives["phone"]:
        for k in range(int((b - a) / 5) + 1):
            at(a + .1 + 5 * k, phone_sends, clock, None, None)

    while events:
        now, _, action, details = heapq.heappop(events)
        if now >= LENGTH:
            break
        action(now, *details)
    return trace


def history(watch, phone, radio, relay, ping, gap):
    """A scripted session with perfect clocks, in whole microseconds of Mac time.

    The Watch and phone clocks read zero at `watch` and `phone`. Each other argument but the last
    is a delay (out, back): the radio, a relayed line, and the phone's own ping, sent `gap` before
    each Watch message arrives. The phone answers the Watch at once.

    Return the lines as (bytes, arrival), then what the Mac would see at the same moments from a
    phone that adds no clock and passes on the last Mac time it has, then the true Mac times.
    """
    names, unix = dict(walk="aa" * 8, phone="bb" * 8, mac="cc" * 8), int(EPOCH) * 1_000_000
    lines, plain, truth = [], [], {}
    heard, passed_on, answer = None, None, None
    for k in range(8):
        sent = 1_000_000 + 5_000_000 * k
        there = watch + sent + radio[0]  # the phone gets it, relays it and answers it at this moment
        for arrival_delay, relayed in ((ping, False), (relay, True)):
            leaves = there if relayed else there - gap
            line = {"v": 1, "phone": names["phone"], "sent_us": leaves - phone, "wall_unix_us": unix + leaves - phone}
            if answer:
                line["heard"] = {"mac": names["mac"], "sent_us": answer[0], "got_us": answer[1] - phone}
            view = None
            if relayed:
                message = {"v": 1, "walk": names["walk"], "kind": "sample" if k > 1 else "check",
                           "sent_us": sent, "wall_unix_us": unix + sent}
                if heard:
                    message["heard"] = heard
                if k > 1:
                    message["sample"] = {"id": k, "at_unix_us": unix + sent - 1_000_000, "mbpm": 70_000}
                    truth[names["walk"], k] = (watch + sent - 1_000_000) * 1e-6
                line["relay"] = {"got_us": there - phone, "message": message}
                view = {name: value for name, value in message.items() if name != "heard"}, passed_on
                heard = {"phone": names["phone"], "sent_us": there - phone, "got_us": sent + sum(radio)}
                passed_on = answer and (answer[0], sent + sum(radio))
            arrives = leaves + arrival_delay[0]
            lines.append((wire.encode("phone_line", line), arrives))
            plain.append((arrives, view))
            if not relayed or answer is None:
                answer = arrives, arrives + arrival_delay[1]
    return lines, plain, truth


def twins():
    """Two pairs of histories. Within a pair the Mac sees the same thing and the truth differs."""
    s, ms = 1_000_000, 1_000
    quick = (5 * ms, 5 * ms)
    without_phone_clock = (
        history(10 * s, 0, (20 * ms, 20 * ms), quick, quick, 2_010 * ms),          # sat on the Mac's time for 2 s
        history(8 * s, 0, (20 * ms, 20 * ms), (2_005 * ms, 5 * ms), quick, 10 * ms))  # took 2 s to reach the Mac
    radio, lan = 300 * ms, 100 * ms
    lopsided = (history(10 * s, 3 * s, (radio, 0), (lan, 0), (lan, 0), s),
                history(10 * s + radio + lan, 3 * s + lan, (0, radio), (0, lan), (0, lan), s))
    return without_phone_clock, lopsided
