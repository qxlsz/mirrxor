"""Simulated walks with a known pulse, as version 2 lines reach the Mac, and the same evidence in the older forms.

Truth is physical time and the pulse itself. This file knows the codecs, the clock model of the earlier trials and the
pulse model of the pairing trial, and nothing that judges. Every delay and fault is invented. Times are seconds unless
a name ends in _us.
"""
import collections
import heapq
import itertools
import math
import random
import statistics
import uuid

import support
from bridge import wire as version1
from bridge.simulate import EPOCH, Clock, wall_clock

from trace_contract import wire

LENGTH, DEVICES = 900.0, ("watch", "phone", "mac")
SIGMA = 5 / statistics.NormalDist().inv_cdf(.99)  # Apple's published spread while sitting, 98% within 5 BPM
CHANGES = [("sit", 30), ("sit", 60), ("sit", 120), ("climb", .1), ("climb", .3), ("climb", 1),
           ("step", 5), ("step", 10), ("step", 20)]  # the gate's own nine

# `usual` is what goes wrong on an ordinary day. 5% of readings never made, 5% of radio messages lost and 5% late.
_STORM = ("usual", "restarts", "lossy", "jumps", "slow side")
SCENARIOS = {
    "calm": ("steady", ()), "changing": ("changing", ()), "rare changes": ("rare", ("usual",)),
    "restarts": ("steady", ("usual", "restarts")), "Mac stays up": ("steady", ("usual", "Mac stays up")),
    "lossy": ("changing", ("usual", "lossy")), "storm": ("changing", _STORM), "strap": ("changing", ("usual", "strap")),
    "late strap": ("steady", ("usual", "Mac stays up", "jumps", "strap", "late strap")),
    "desk": ("either", ("usual", "desk")), "slow workout": ("either", ("usual", "slow workout")),
    "replays": ("changing", ("usual", "restarts", "replays", "old readings")),
    "everything": ("changing", (*_STORM, "strap", "replays"))}
BROKEN = {
    "bursts": ("bursts", ("usual", "lossy")), "run IDs kept across restarts": ("steady", ("usual", "Mac stays up", "kept")),
    "old readings offered as new while the Watch clock steps": ("changing", ("usual", "restarts", "jumps", "old readings")),
    "every eighth reading hidden by the app": ("steady", ("usual", "hidden"))}

# One reading: when it was measured, its date on the Watch's wall clock, its BPM and what the source check says.
Reading = collections.namedtuple("Reading", "at date_us bpm source")
# One run of the Mac: its ID, its physical clock for scoring only, when it ran on that clock, the lines it read as
# (bytes, own microseconds), and the sample IDs that reached it.
MacRun = collections.namedtuple("MacRun", "mac clock up lines got")
# meant: sample_id -> index of the reading. given: Watch run ID -> how many readings it numbered, in order.
# wall: this Mac's wall clock minus physical time.
Session = collections.namedtuple("Session", "macs pulse readings meant given wall")


def draw_pulse(rng, kind):
    """A history that holds still, or starts something new every 60 to 150 s, or every 200 to 400 s if `rare`."""
    base = level = rng.uniform(55, 85)
    gap = (200, 400) if kind == "rare" else (60, 150)
    parts, t = [(0, support.stairs(base, []))], rng.uniform(40, gap[1] - 30)
    while kind != "steady" and t < LENGTH:
        what, size = rng.choice(CHANGES)
        if kind == "bursts":
            up = rng.choice((-1, 1)) * rng.uniform(10, 20)
            parts.append((t, support.stairs(0, [(0, up), (rng.uniform(4, 10), -up)])))
        elif what == "sit":  # up by 40 BPM within 40 s, then down again after sitting down
            parts.append((t, support.ramp(0, 1, 40)))
            parts.append((t + 40 + rng.uniform(20, 60), support.recovery(-40, 40, size)))
        else:
            change = size * 60 if what == "climb" else size
            sign = 1 if level - change < 50 else -1 if level + change > 140 else rng.choice((-1, 1))
            parts.append((t, support.ramp(0, sign * size, 60) if what == "climb" else support.stairs(0, [(0, sign * size)])))
            level += sign * change
        t += rng.uniform(*gap)
    return support.Pulse(lambda t: sum(part.rate(t - at) for at, part in parts),
                         lambda t: sum(part.area(t - at) for at, part in parts))


def simulate(kind, faults, seed):
    """Run one session of 15 minutes."""
    rng, ids = random.Random(f"contract/{kind}/{'+'.join(faults)}/{seed}"), random.Random(f"contract IDs/{seed}")
    has, usual = faults.__contains__, "usual" in faults

    def new_id():
        return str(uuid.UUID(int=ids.getrandbits(128), version=4))

    pulse = draw_pulse(rng, rng.choice(("steady", "changing")) if kind == "either" else kind)
    breaks = collections.defaultdict(list)
    for _ in range(rng.randint(1, 2) if has("restarts") or has("Mac stays up") else 0):
        moment = rng.uniform(60, LENGTH - 60)
        hit = DEVICES if has("restarts") else rng.choice((("watch",), ("phone",), ("watch", "phone")))
        for device in hit:
            breaks[device].append(moment + rng.uniform(0, 3))
        for _ in range(rng.randint(1, 2) if rng.random() < .25 else 0):
            breaks[rng.choice(hit)].append(moment + rng.uniform(3, 10))
    clocks = {device: [] for device in DEVICES}
    for device, runs in clocks.items():
        begin, rate = {"mac": 0, "phone": .5, "watch": 3}[device] + rng.uniform(0, .5), rng.uniform(-50e-6, 50e-6)
        for end in [*sorted(breaks[device]), LENGTH]:
            if end > begin + .2:
                runs.append((begin, end, Clock(runs[0][2].name if runs and has("kept") else new_id(), begin, rate)))
                begin = end + rng.uniform(.5, 5)

    steps, slew = [], None
    if has("jumps"):
        away = [(a, b) for (_, a, _), (b, _, _) in zip(clocks["watch"], clocks["watch"][1:])]  # while its app is down
        for _ in range(rng.randint(1, 3)):
            steps.append((rng.uniform(*rng.choice(away)) if away and rng.random() < .5 else rng.uniform(10, LENGTH - 10),
                          rng.choice((-1, 1)) * math.exp(rng.uniform(math.log(.05), math.log(300)))))
        slew = rng.uniform(60, LENGTH - 60), rng.choice((-1, 1)) * rng.uniform(.02, .1)
    walls = {"watch": wall_clock(rng.uniform(-.05, .05), steps, slew), "phone": wall_clock(rng.uniform(-.05, .05), [], None)}

    # What the sensor makes. It never stops, and never knows of any clock but the Watch's wall clock.
    sensor, straps, readings = rng.choice(support.ALLOWED), [], []
    for _ in range(rng.randint(1, 2) if has("strap") else 0):
        begin = rng.uniform(60, LENGTH - 60)
        straps.append((begin, begin + rng.uniform(30, 240), rng.choice(("excluded", "unknown")),
                       rng.choice((0, 1)) * rng.choice((-1, 1)) * rng.uniform(5, 25)))
    every = 30 if has("desk") or has("slow workout") else 5
    t = rng.uniform(0, every)
    while t < LENGTH:
        made = t if usual else t + rng.uniform(-.4, .4)
        strap = next((strap for strap in straps if strap[0] <= made < strap[1]), None)
        bpm = (pulse.mean(made - 5, made) + strap[3] + rng.gauss(0, 1) if strap else
               pulse.mean(made - sensor.back, made + sensor.ahead) + rng.gauss(0, SIGMA))
        if not usual or rng.random() >= .05:
            readings.append(Reading(made, math.floor(walls["watch"](made) * 1e6), round(min(max(bpm, 25), 250), 3),
                                    strap[2] if strap else "eligible"))
        t += every + (rng.uniform(-.5, .5) if usual else 0)

    base = {"up": rng.uniform(.010, .060), "down": rng.uniform(.010, .060),
            "to_mac": rng.uniform(.001, .005), "from_mac": rng.uniform(.001, .005)}
    if has("slow side"):
        base[rng.choice(tuple(base))] += rng.uniform(0, .5)
    gaps = [(a, a + rng.uniform(10, 40)) for a in (rng.uniform(60, LENGTH - 100) for _ in range(2 if has("lossy") else 0))]
    lost = .10 if has("lossy") else .05 if usual else 0
    last, busy = collections.defaultdict(lambda: -math.inf), [-math.inf]

    def alive(device, t):
        return next((clock for a, b, clock in clocks[device] if a <= t < b), None)

    def carry(way, sent):
        """Return the arrival time, or None when the radio loses the message. Each direction keeps its order."""
        radio = way in ("up", "down")
        delay = base[way] + rng.expovariate(1 / (.015 if radio else .003))
        if radio and usual:
            delay += rng.uniform(.1, 2) if rng.random() < .05 else 0
            if rng.random() < lost or any(a <= sent < b for a, b in gaps):
                return None
        last[way] = max(last[way], sent + delay)
        return last[way]

    events, order = [], itertools.count()

    def at(t, action, *details):
        heapq.heappush(events, (t, next(order), action, details))

    macs = {clock: MacRun(clock.name, clock, (clock.seconds(a), clock.seconds(b)), [], set()) for a, b, clock in clocks["mac"]}
    heard, answer, said = {}, {}, []  # the last reply each Watch and phone clock got, and every line the phone sent

    # `sample` is the ID of the reading that a message or line brings along, if any.

    def watch_sends(now, clock, kind, stamp=None):
        if alive("watch", now) is clock:
            message = {"v": 2, "watch_clock_run_id": clock.name, "kind": kind, "sent_us": clock.us(now),
                       "wall_unix_us": math.floor(walls["watch"](now + rng.uniform(0, .0009)) * 1e6)}
            if clock in heard:
                message["heard"] = heard[clock]
            if stamp:
                message["sample"] = stamp
            arrives = carry("up", now)
            if arrives is not None:
                at(arrives, phone_gets, clock, message, stamp and stamp["sample_id"])

    def phone_gets(now, watch, message, sample):
        phone = alive("phone", now)
        if phone:
            busy[0] = max(busy[0], now) + rng.uniform(.001, .005) + (
                rng.uniform(.05, 1) if usual and rng.random() < .05 else 0)
            at(busy[0], phone_relays, phone, watch, {"got_us": phone.us(now), "message": message}, sample)

    def phone_relays(now, phone, watch, relay, sample):
        if alive("phone", now) is phone:
            phone_sends(now, phone, {"relay": relay}, sample)
            arrives = carry("down", now)
            if arrives is not None:
                at(arrives, hears, "watch", watch, heard, {"phone_clock_run_id": phone.name, "sent_us": phone.us(now)})

    def phone_sends(now, phone, news, sample=None):
        if alive("phone", now) is phone:
            line = {"v": 2, "phone_clock_run_id": phone.name, "sent_us": phone.us(now),
                    "wall_unix_us": math.floor(walls["phone"](now) * 1e6), **news}
            if phone in answer:
                line["heard"] = answer[phone]
            data = wire.encode("phone_line", line)
            said.append((now, data, sample))
            at(carry("to_mac", now), mac_gets, phone, data, sample)

    def mac_gets(now, phone, data, sample):
        """`phone` is None for a line that comes again. Nobody waits for an answer to that one."""
        mac = alive("mac", now)
        if mac:
            macs[mac].lines.append((data, mac.us(now)))
            if sample:
                macs[mac].got.add(sample)
            if phone:
                at(now + rng.uniform(0, .002), mac_answers, mac, phone)
                if has("replays") and rng.random() < .2:
                    at(now + rng.uniform(.2, 60), mac_gets, None, data, sample)

    def mac_answers(now, mac, phone):
        if alive("mac", now) is mac:
            at(carry("from_mac", now), phone_called, phone, {"mac_clock_run_id": mac.name, "sent_us": mac.us(now)})

    def phone_called(now, phone, reply):
        at(max(now, busy[0]), hears, "phone", phone, answer, reply)

    def hears(now, device, clock, replies, reply):
        if alive(device, now) is clock:
            replies[clock] = {**reply, "got_us": clock.us(now)}

    def phone_repeats(now, began):
        """The phone sends everything of the last minute again to a Mac that has just started."""
        for then, data, sample in said:
            if began - 60 <= then < began:
                at(now, mac_gets, None, data, sample)

    def describe(reading, workout):
        return {"sample_id": new_id(), "at_unix_us": reading.date_us, "workout_mode": workout, "source_provenance": reading.source,
                **({"mbpm": round(reading.bpm * 1000)} if reading.source == "eligible" else {})}

    # In `late strap` a strap's readings are handed over up to 90 s late, and a relaunched app is handed what it missed.
    due = [reading.at + (rng.uniform(0, 90) if has("late strap") and reading.source != "eligible" else 0) for reading in readings]
    missed = [index for index, reading in enumerate(readings) if reading.at >= clocks["watch"][0][0]]
    meant, given = {}, {}
    for k, (a, b, clock) in enumerate(() if has("desk") else clocks["watch"]):
        at(a + .05, watch_sends, clock, "hello")
        at(a + 1, watch_sends, clock, "begin")
        for beat in range(1, int((b - a) / 5) + 1):
            at(a + 5 * beat, watch_sends, clock, "check")
        # The app stamps every reading the moment it is handed over, in order, before anything else can go wrong.
        first = next((i for i, reading in enumerate(readings) if reading.at >= a), len(readings))
        first -= min(first, rng.randint(1, 5)) if k and has("old readings") else 0
        noted, number, previous = a + 1, 0, None
        for index in sorted(missed, key=due.__getitem__) if has("late strap") else range(first, len(readings)):
            noted = max(noted + .001, due[index] + rng.uniform(.5, 4))
            if noted >= b:
                break
            missed.remove(index) if has("late strap") else None
            if has("hidden") and index % 8 == 0:
                continue
            number += 1
            stamp = {"number": number, **describe(readings[index], True), **({"previous_sample_id": previous} if previous else {})}
            previous = stamp["sample_id"]
            meant[previous] = index
            at(noted, watch_sends, clock, "sample", stamp)
        given[clock.name] = number
    if has("desk"):
        for index, reading in enumerate(readings):
            stamp, passes = describe(reading, False), reading.at + rng.uniform(1, 60)
            meant[stamp["sample_id"]] = index
            if alive("phone", passes):
                at(passes, phone_sends, alive("phone", passes), {"desk": stamp}, stamp["sample_id"])
    for a, b, clock in clocks["phone"]:
        for beat in range(int((b - a) / 5) + 1):
            at(a + .1 + 5 * beat, phone_sends, clock, {})
    for a, _, _ in clocks["mac"][1:] if has("replays") else ():
        at(a + .5, phone_repeats, a)

    while events and events[0][0] < LENGTH:
        now, _, action, details = heapq.heappop(events)
        action(now, *details)
    return Session(list(macs.values()), pulse, readings, meant, given, rng.uniform(-.05, .05))


# The same evidence in the older forms.

def today(session, run):
    """What the live line tells this Mac of each reading: a date in whole milliseconds and the BPM, whatever its source."""
    readings = [session.readings[session.meant[sample]] for sample in run.got]
    return sorted({(reading.date_us // 1000 / 1000, reading.bpm) for reading in readings})


def in_version_1(session, run, seed):
    """This Mac's lines as version 1 would have carried them, as (bytes, own microseconds).

    Each device keeps its first ID across restarts half the time. A Watch app that does goes on counting half the time.
    Version 1 knows no source, so every reading brings its BPM, and it cannot carry desk readings.
    """
    rng, lines, names, offsets = random.Random(f"kept/{seed}"), [], {}, {}
    keeps, counts_on = {device: rng.random() < .5 for device in DEVICES}, rng.random() < .5

    def name(device, run_id):
        kept = names.setdefault(device, run_id) if keeps[device] else run_id
        return kept.replace("-", "")[-16:]

    names.update(watch=next(iter(session.given), None), mac=session.macs[0].mac)
    for number, run_id in enumerate(session.given):
        earlier = sum(itertools.islice(session.given.values(), number))
        offsets[run_id] = earlier if keeps["watch"] and counts_on else 0
    for other in session.macs:  # the phone's first ID, whichever Mac run heard it
        for data, _ in other.lines[:1]:
            names.setdefault("phone", wire.decode("phone_line", data)["phone_clock_run_id"])
    for data, received in run.lines:
        line = wire.decode("phone_line", data)
        plain = {"v": 1, "phone": name("phone", line["phone_clock_run_id"]), "sent_us": line["sent_us"],
                 "wall_unix_us": line["wall_unix_us"]}
        if "heard" in line:
            plain["heard"] = {"mac": name("mac", line["heard"]["mac_clock_run_id"]), "sent_us": line["heard"]["sent_us"],
                              "got_us": line["heard"]["got_us"]}
        if "relay" in line:
            message = line["relay"]["message"]
            relayed = {"v": 1, "walk": name("watch", message["watch_clock_run_id"]), "kind": message["kind"],
                       "sent_us": message["sent_us"], "wall_unix_us": message["wall_unix_us"]}
            if "heard" in message:
                relayed["heard"] = {"phone": name("phone", message["heard"]["phone_clock_run_id"]),
                                    "sent_us": message["heard"]["sent_us"], "got_us": message["heard"]["got_us"]}
            if "sample" in message:
                sample = message["sample"]
                reading = session.readings[session.meant[sample["sample_id"]]]
                relayed["sample"] = {"id": sample["number"] + offsets[message["watch_clock_run_id"]],
                                     "at_unix_us": sample["at_unix_us"], "mbpm": round(reading.bpm * 1000)}
            plain["relay"] = {"got_us": line["relay"]["got_us"], "message": relayed}
        lines.append((version1.encode("phone_line", plain), received))
    return name("mac", run.mac), lines


class Script:
    """Lines made by hand, in seconds of the first Mac clock, with 20 ms on the radio and 5 ms on the LAN each way.

    IDs are counted, so two scripts make the same bytes until they are told something different. Each `..._zero` is the
    moment that clock began, and `ahead` is how far the Watch's wall clock leads.
    """

    def __init__(self):
        self.lines, self.count, self.ahead, self.made = [], 0, 0, {}
        self.new_mac(0)
        self.new_phone(-30)
        self.new_watch(-20)

    def new_id(self):
        self.count += 1
        return str(uuid.UUID(int=self.count, version=4))

    def new_mac(self, zero):
        self.mac, self.mac_zero, self.mac_said, self.lines = self.new_id(), zero, None, []

    def new_phone(self, zero, name=None):
        self.phone, self.phone_zero, self.mac_said = name or self.new_id(), zero, None

    def new_watch(self, zero, name=None):
        self.watch, self.watch_zero, self.phone_said, self.number, self.previous = name or self.new_id(), zero, None, 0, None

    def line(self, t, **news):
        line = {"v": 2, "phone_clock_run_id": self.phone, "sent_us": _us(t - self.phone_zero), "wall_unix_us": UNIX + _us(t), **news}
        if self.mac_said:
            line["heard"] = self.mac_said
        self.lines.append((wire.encode("phone_line", line), _us(t + .005 - self.mac_zero)))
        self.mac_said = {"mac_clock_run_id": self.mac, "sent_us": self.lines[-1][1], "got_us": _us(t + .01 - self.phone_zero)}

    def say(self, t, stamp=None):
        message = {"v": 2, "watch_clock_run_id": self.watch, "kind": "sample" if stamp else "check",
                   "sent_us": _us(t - self.watch_zero), "wall_unix_us": UNIX + _us(t + self.ahead)}
        if self.phone_said:
            message["heard"] = self.phone_said
        if stamp:
            message["sample"] = stamp
        self.line(t + .02, relay={"got_us": _us(t + .02 - self.phone_zero), "message": message})
        self.phone_said = {"phone_clock_run_id": self.phone, "sent_us": _us(t + .02 - self.phone_zero), "got_us": _us(t + .04 - self.watch_zero)}

    def stamp(self, t, bpm=70, **changes):
        """Stamp a reading measured at t, as the app does when it is handed over."""
        self.number += 1
        source = changes.get("source_provenance", "eligible")
        stamp = {"number": self.number, "sample_id": self.new_id(), "at_unix_us": UNIX + _us(t + self.ahead), "workout_mode": True,
                 "source_provenance": source, **({"mbpm": _us(bpm / 1000)} if source == "eligible" else {}),
                 **({"previous_sample_id": self.previous} if self.previous else {}), **changes}
        self.previous, self.made[stamp["sample_id"]] = stamp["sample_id"], t
        return stamp

    def ids(self, *moments):
        """The IDs of the readings measured at these moments."""
        return [sample for moment in moments for sample, made in self.made.items() if made == moment]

    def walk(self, start, end, bpm=lambda t: 70, **changes):
        """A reading every five seconds, sent one second after it was measured, and a check after each."""
        self.say(start)
        for t in range(start + 2, end, 5):
            self.say(t + 1, self.stamp(t, bpm(t), **changes))
            self.say(t + 2)
        return self


UNIX = int(EPOCH) * 1_000_000


def _us(seconds):
    return round(seconds * 1e6)


def twins():
    """Three histories of one walk, as scripts, and the moment of the reading that two of them hide.

    In the first the sensor makes nothing at second 52. In the others it does, the reading is lost, and the app gives its
    number to the next. In the second the next reading still names the lost one. In the third it does not.
    """
    histories = []
    for made, linked in ((False, True), (True, True), (True, False)):
        script = Script()
        script.walk(10, 48)
        script.count += 1  # the ID of the reading that only two of the histories have
        if made and linked:
            script.previous = str(uuid.UUID(int=script.count, version=4))
        histories.append(script.walk(55, 120))
    return histories, 52
