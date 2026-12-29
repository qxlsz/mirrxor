"""Hand-written cases with literal answers, Swift against Python, simulated truth and a live TLS link.

Run from experiments/clock with: python3 -m unittest -v bridge.test_bridge
The Swift classes need the macOS command line tools. The TLS class also needs cryptography.
"""
import base64
import collections
import concurrent.futures
import functools
import importlib.util
import json
import math
import pathlib
import platform
import random
import shutil
import subprocess
import tempfile
import unittest

import clockmatch

from bridge import bounds, evaluate, loopback, simulate, walks, wire
from bridge.bounds import Provisional, Refused

HERE = pathlib.Path(__file__).resolve().parent
WALK, PHONE, MAC, UNIX = "aa" * 8, "bb" * 8, "cc" * 8, 1_767_323_045_000_000
VECTORS = json.loads((HERE / "vectors.json").read_text())


@functools.lru_cache(None)
def swift_binary():
    """Build the harness for Mac Catalyst, where the real Watch Connectivity types exist."""
    folder = tempfile.TemporaryDirectory()
    app = HERE.parents[2] / "watch_reference"
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
    support = f"{sdk}/System/iOSSupport"
    subprocess.run(["swiftc", "-swift-version", "5", "-target", f"{platform.machine()}-apple-ios17.0-macabi", "-sdk", sdk,
                    "-Fsystem", f"{support}/System/Library/Frameworks", "-I", f"{support}/usr/lib/swift",
                    "-L", f"{support}/usr/lib/swift", HERE / "TimedWire.swift", app / "Pairing.swift",
                    app / "WorkoutWire.swift", HERE / "main.swift", "-o", f"{folder.name}/bridge"], check=True)
    swift_binary.folder = folder  # keep it until the process ends
    return f"{folder.name}/bridge"


needs_swift = unittest.skipUnless(shutil.which("swiftc"), "needs swiftc")


def verdict(name, data):
    try:
        return wire.encode(name, wire.decode(name, data)).decode()
    except wire.WireError as error:
        return str(error)


class Codec(unittest.TestCase):
    def test_hand_written_vectors(self):
        for case in VECTORS["good"] + VECTORS["bad"]:
            with self.subTest(case.get("name") or case["note"]):
                self.assertEqual(verdict(case["type"], case["bytes"].encode()), case.get("why", case["bytes"]))

    def test_encoding_refuses_what_decoding_refuses(self):
        good = wire.decode("mac_reply", VECTORS["good"][6]["bytes"].encode())
        for change, why in (({"sent_us": 1.0}, "malformed"), ({"sent_us": True}, "malformed"), ({"mac": MAC.upper()}, "malformed"),
                            ({"v": 2}, "malformed"), ({"extra": 1}, "malformed"), ({"sent_us": 86_400_000_000}, "epoch")):
            with self.subTest(change), self.assertRaisesRegex(wire.WireError, why):
                wire.encode("mac_reply", {**good, **change})

    def test_times_say_which_clock_and_nothing_claims_accuracy(self):
        def names(spec):
            for field, rule in spec.items():
                yield field.rstrip("?")
                if isinstance(rule, dict):
                    yield from names(rule)
        found = {name for spec in wire.MESSAGES.values() for name in names(spec)}
        self.assertEqual({name for name in found if name.endswith("_us")},
                         {"at_unix_us", "wall_unix_us", "sent_us", "got_us"})
        self.assertEqual({name for name in found if not name.endswith("_us")},
                         {"v", "walk", "phone", "mac", "kind", "heard", "relay", "message", "sample", "id", "mbpm"})

    def test_largest_message_fits(self):
        clock, wall = 86_399_999_999, 2_524_607_999_999_999
        message = {"v": 1, "walk": WALK, "kind": "sample", "sent_us": clock, "wall_unix_us": wall,
                   "heard": {"phone": PHONE, "sent_us": clock, "got_us": clock},
                   "sample": {"id": 1_000_000, "at_unix_us": wall, "mbpm": 300_000}}
        line = {"v": 1, "phone": PHONE, "sent_us": clock, "wall_unix_us": wall,
                "heard": {"mac": MAC, "sent_us": clock, "got_us": clock}, "relay": {"got_us": clock, "message": message}}
        self.assertEqual((len(wire.encode("watch", message)), len(wire.encode("phone_line", line))), (251, 459))


def generate(rng, spec):
    """A random valid message, leaning towards the edges of every range."""
    result = {}
    for field, rule in spec.items():
        if field.endswith("?") and rng.random() < .5:
            continue
        name = field.rstrip("?")
        if isinstance(rule, dict):
            result[name] = generate(rng, rule)
        elif isinstance(rule, range):
            result[name] = rng.choice((rule[0], rule[-1], rng.choice(rule), rng.choice(rule)))
        else:
            result[name] = "check" if name == "kind" else f"{rng.getrandbits(64):016x}"
    if "kind" in result:
        result["kind"] = "sample" if "sample" in result else rng.choice(("hello", "begin", "check", "end"))
    return result


def damage(rng, data):
    """Break a message the way a bug, another version or another JSON writer might."""
    numbers = [i for i in range(1, len(data)) if data[i:i + 1].isdigit() and data[i - 1:i] == b":"]
    start = rng.choice(numbers)
    end = next(i for i in range(start, len(data)) if not data[i:i + 1].isdigit())
    number, i, j = data[start:end], rng.randrange(len(data)), rng.randrange(len(data))
    fields = data[1:-1].split(b",")
    return rng.choice((
        lambda: data[:i] + bytes([rng.randrange(256)]) + data[i + 1:],
        lambda: data[:i] + data[i + 1:],
        lambda: data[:i] + bytes([rng.randrange(256)]) + data[i:],
        lambda: data[:i],
        lambda: data + rng.choice((b"\n", b" ", b"\0", b"{}", data)),
        lambda: rng.choice((b" ", b"\n", b"\xef\xbb\xbf")) + data,
        lambda: data[:min(i, j)] + data[max(i, j):],
        lambda: data.replace(b",", rng.choice((b", ", b",\t", b",,", b";")), 1),
        lambda: data.replace(b":", b": ", 1),
        lambda: data.replace(b'"v":1', b'"v":' + rng.choice((b"2", b"0", b"11", b"-1", b"1.0", b'"1"', b"true", b"01")), 1),
        lambda: data[:start] + rng.choice((
            number + b".0", number + b"e0", number + b"E+0", b"0" + number, b"-" + number, b"+" + number, b'"' + number + b'"',
            b"true", b"false", b"null", b"NaN", b"Infinity", b"-0", b"[" + number + b"]", b"{}", number + b"0", number + b"000",
            number[:-3] or b"0", b"9223372036854775807", b"9223372036854775808", b"1" * 40, b"0." + number)) + data[end:],
        lambda: b"{" + b",".join(fields + [rng.choice(fields)]) + b"}",
        lambda: b"{" + b",".join(rng.sample(fields, len(fields))) + b"}",
        lambda: data.replace(b"_us", rng.choice((b"_ms", b"Us", b"_Us", b"_u\\u0073", b"")), 1),
        lambda: data.replace(b'":"', b'":"' + rng.choice((b"A", b"\\u0061", b"\\/", "é".encode(), b"\xff")), 1),
        lambda: data[:-1] + rng.choice((b',"heard":null}', b',"extra":0}', b',"sample":null}', b"," + b'"x":' + b"[" * 60 + b"}")),
    ))()


@needs_swift
class SwiftAgrees(unittest.TestCase):
    def test_hand_written_vectors_and_live_format(self):
        output = subprocess.run([swift_binary(), "vectors", HERE / "vectors.json"], capture_output=True, text=True)
        self.assertEqual((output.returncode, output.stdout), (0, "9 good and 40 bad vectors agree\n"), output.stderr)

    def test_twenty_thousand_generated_messages(self):
        rng, cases = random.Random(82), []
        for index in range(20_000):
            name = rng.choice(tuple(wire.MESSAGES))
            data = wire.encode(name, generate(rng, wire.MESSAGES[name]))
            if index % 2:
                data = damage(rng, data)
                if rng.random() < .1:
                    name = rng.choice(tuple(wire.MESSAGES))  # delivered to the wrong decoder
            cases.append((name, data))
        rows = "".join(f"{name} {base64.b64encode(data).decode()}\n" for name, data in cases)
        output = subprocess.run([swift_binary(), "judge"], input=rows, capture_output=True, text=True, check=True)
        answers = output.stdout.splitlines()
        self.assertEqual(len(answers), len(cases))
        tally = collections.Counter()
        for (name, data), answer in zip(cases, answers):
            expected = verdict(name, data)
            tally[expected if expected in ("malformed", "version", "epoch") else "accepted"] += 1
            self.assertEqual(answer, expected, (name, data))
        self.assertGreaterEqual(tally["accepted"], 10_000)
        self.assertTrue(all(tally[why] > 100 for why in ("malformed", "version", "epoch")), tally)


def us(seconds):
    return round(seconds * 1e6)


class Session:
    """A bridge fed by hand, in seconds.

    At second t the Mac's clock reads t, the phone's t - 10, the Watch's t - 20, and the Watch wall
    clock UNIX + t. Delays are 20 ms on the radio and 5 ms on the LAN each way unless given.
    """

    def __init__(self, walk=WALK, phone=PHONE, mac=MAC, bridge=None):
        self.walk, self.phone, self.mac = walk, phone, mac
        self.bridge = bridge or bounds.Bridge(mac)
        self.lines, self.mac_said, self.phone_said, self.phone_zero = [], None, None, 10

    def line(self, t, relay=None, to_mac=.005, from_mac=.005):
        line = {"v": 1, "phone": self.phone, "sent_us": us(t - self.phone_zero), "wall_unix_us": UNIX + us(t)}
        if self.mac_said:
            line["heard"] = self.mac_said
        if relay:
            line["relay"] = relay
        self.lines.append((wire.encode("phone_line", line), us(t + to_mac)))
        self.bridge.receive(*self.lines[-1])
        self.mac_said = {"mac": self.mac, "sent_us": us(t + to_mac), "got_us": us(t + to_mac + from_mac - self.phone_zero)}

    def watch(self, t, sample=None, ahead=0, up=.02, down=.02, answered=True, **lan):
        message = {"v": 1, "walk": self.walk, "kind": "sample" if sample else "check", "sent_us": us(t - 20),
                   "wall_unix_us": UNIX + us(t + ahead)}
        if self.phone_said:
            message["heard"] = self.phone_said
        if sample:
            message["sample"] = sample
        self.line(t + up, {"got_us": us(t + up - self.phone_zero), "message": message}, **lan)
        if answered:
            self.phone_said = {"phone": self.phone, "sent_us": us(t + up - self.phone_zero), "got_us": us(t + up + down - 20)}

    def read(self, reading, t, handed=1, ahead=0, later=None, bpm=70, **delays):
        """Measure at t. The Watch wall clock is `ahead` then and `later` when the reading is sent."""
        sample = {"id": reading, "at_unix_us": UNIX + us(t + ahead), "mbpm": us(bpm / 1000)}
        self.watch(t + handed, sample, ahead if later is None else later, **delays)

    def filled(self, readings=range(1, 7), **options):
        """A check at 25 s, then reading n measured at second 5n + 25 and a check after each."""
        self.watch(25, **{k: v for k, v in options.items() if k not in ("handed", "later")})
        for n in readings:
            self.read(n, 5 * n + 25, **options)
            self.watch(5 * n + 27, **{k: v for k, v in options.items() if k not in ("handed", "later")})
        return self

    def result(self):
        return {key[1]: timing for key, timing in self.bridge.timings().items()}

    def why(self):
        return {n: timing.why if isinstance(timing, Refused) else "timed" for n, timing in self.result().items()}


class Bounds(unittest.TestCase):
    def test_steady(self):
        for n, timing in Session().filled().result().items():
            self.assertAlmostEqual(timing.at, 5 * n + 25, delta=.002)
            # Half of 40 + 10 ms of round trips, 3 or 4 ms for the Watch clock pairs and 1 ms for drift.
            self.assertAlmostEqual(timing.error, .030 if n == 1 else .029, delta=.0002)
            self.assertEqual(timing.rule, "two-hop/2")

    def test_a_watch_clock_that_is_simply_wrong_changes_nothing(self):
        steady = Session().filled().result()
        for ahead in (-300, -5, -.1, .1, 5, 300):
            self.assertEqual(Session().filled(ahead=ahead).result(), steady, ahead)

    def test_lopsided_delays_never_escape_the_bounds(self):
        for slow in ({"up": .13}, {"down": .13}, {"to_mac": .13}, {"from_mac": .13}):
            for n, timing in Session().filled(**slow).result().items():
                self.assertLess(abs(timing.at - (5 * n + 25)), timing.error, slow)
                self.assertGreater(abs(timing.at - (5 * n + 25)), .05, slow)  # a midpoint is really that wrong

    def test_refuses_once_half_the_round_trips_could_pass_the_limit(self):
        # About 190 ms of round trips fit, once 5 ms of clock allowances are taken from the 100 ms.
        for slow in ("up", "down"):  # with 30 ms on the other legs
            self.assertEqual(set(Session().filled(**{slow: .155}).why().values()), {"timed"})
            self.assertEqual(set(Session().filled(**{slow: .165}).why().values()), {"delay"})
        for slow in ("to_mac", "from_mac"):  # with 45 ms on the other legs
            self.assertEqual(set(Session().filled(**{slow: .140}).why().values()), {"timed"})
            self.assertEqual(set(Session().filled(**{slow: .150}).why().values()), {"delay"})

    def test_watch_clock_steps(self):
        for size in (-3600, -30, -.3, .3, 30, 3600):
            with self.subTest("between measuring and sending", size=size):
                session = Session().filled([1, 2])
                session.read(3, 40, later=size)
                session.watch(43, ahead=size)
                session.read(4, 45, ahead=size)
                self.assertEqual(session.why(), {1: "timed", 2: "timed", 3: "stepped", 4: "timed"})
            with self.subTest("just before measuring", size=size):
                session = Session().filled([1, 2])
                session.read(3, 40, ahead=size)
                session.watch(43, ahead=size)
                session.read(4, 45, ahead=size)
                self.assertEqual(session.why(), {1: "timed", 2: "timed", 3: "stepped", 4: "timed"})

    def test_a_date_the_watch_showed_twice_is_refused(self):
        # Session 140 of the first scoring. The clock steps back 3 s at 41. Checks at 42 and 43.5 agree,
        # yet a reading sent at 44 and dated 40 was measured at 40, and one dated the same at 43 looks identical.
        def scene(measured, ahead):
            session = Session().filled([1, 2])
            session.watch(42, ahead=-3)
            session.watch(43.5, ahead=-3)
            session.read(3, measured, handed=44 - measured, ahead=ahead, later=-3)
            session.watch(47, ahead=-3)
            session.read(4, 50, ahead=-3)
            return session
        before, after = scene(40, 0), scene(43, -3)
        self.assertEqual(before.lines, after.lines)
        self.assertEqual(before.why(), {1: "timed", 2: "timed", 3: "stepped", 4: "timed"})

    def test_two_steps_between_checks_do_not_send_a_reading_into_the_past(self):
        # Found on development seeds. The clock is 10 s back only while measuring at 42, then 3 s back.
        # The date 32 fits just one moment the checks know of, ten seconds too early.
        session = Session().filled([1, 2])
        session.watch(43.5, ahead=-3)
        session.read(3, 42, handed=2, ahead=-10, later=-3)
        session.watch(47, ahead=-3)
        self.assertEqual(session.why(), {1: "timed", 2: "timed", 3: "stepped"})

    def test_a_step_forward_leaves_no_doubt(self):
        session = Session().filled([1, 2])
        session.watch(42, ahead=3)
        session.read(3, 43, ahead=3)
        session.watch(47, ahead=3)
        self.assertEqual(session.why(), {1: "timed", 2: "timed", 3: "timed"})

    def test_gradual_correction_is_followed(self):
        session = Session().filled([1, 2])
        session.read(3, 40, ahead=.015, later=.02)  # 20 ms gained since the check at 37 s
        session.watch(42, ahead=.02)
        timing = session.result()[3]
        self.assertLess(abs(timing.at - 40), timing.error)

    def test_a_reading_from_before_the_first_clock_pair_is_refused(self):
        session = Session()
        session.watch(25)
        session.read(1, 24, handed=3)
        session.watch(30)
        self.assertEqual(session.why(), {1: "stepped"})

    def test_a_reading_dated_after_it_was_sent_is_refused(self):
        session = Session().filled([1, 2])
        session.read(3, 45, handed=-3)
        session.watch(43)
        self.assertEqual(session.why()[3], "stepped")

    def test_no_reply_over_either_hop(self):
        self.assertEqual(set(Session().filled(answered=False).why().values()), {"unanswered"})
        deaf = Session(mac="dd" * 8, bridge=bounds.Bridge(MAC)).filled()  # every echo names another receiver
        self.assertEqual(set(deaf.why().values()), {"unanswered"})

    def test_a_phone_clock_only_the_watch_heard(self):
        session = Session()
        session.phone_said = {"phone": "ee" * 8, "sent_us": 1, "got_us": 1}  # the phone began again before this Mac did
        session.read(1, 26)
        self.assertEqual(session.why(), {1: "stepped"})  # and nothing crashes
        self.assertEqual(session.filled([2, 3]).why(), {1: "timed", 2: "timed", 3: "timed"})  # the check at 25 s settles it

    def test_phone_session_starts_again(self):
        for name, expected in (("ee" * 8, "timed"), (PHONE, "epoch")):  # a new ID, or wrongly the old one
            session = Session().filled([1, 2])
            session.phone, session.phone_zero, session.mac_said = name, 38, None
            session.watch(38.5)
            for n in (3, 4):
                session.read(n, 5 * n + 25)
                session.watch(5 * n + 27)
            self.assertEqual(session.why(), dict.fromkeys(range(1, 5), expected), name)

    def test_order_and_repeats_of_lines_do_not_matter(self):
        session, rng = Session().filled(), random.Random(3)
        for _ in range(5):
            again = bounds.Bridge(MAC)
            for line in rng.sample(session.lines * 2, 2 * len(session.lines)):
                again.receive(*line)
            self.assertEqual((again.timings(), again.readings, again.conflicts),
                             (session.bridge.timings(), session.bridge.readings, set()))

    def test_watch_lead_over_the_phone_is_measured(self):
        for ahead in (-5, -.1, 0, .1, 5):
            for low, high in Session().filled(ahead=ahead).bridge.watch_leads():
                self.assertTrue(low <= ahead <= high and high - low < .06, (ahead, low, high))

    def test_same_lines_feed_the_window_matcher(self):
        session, matcher = Session().filled(range(1, 20)), clockmatch.Matcher()
        for second in range(140):
            matcher.mac_clocks(second, second)
        session.bridge.feed(matcher)
        self.assertEqual([(w.status, [p.number for p in w.readings]) for w in matcher.match([(33, 63), (63, 93), (93, 133)])],
                         [("ok", [2, 3, 4, 5, 6, 7]), ("ok", [8, 9, 10, 11, 12, 13]), ("waiting", [])])


class Identity(unittest.TestCase):
    """What was measured is settled by walk and ID alone. When it was measured is a separate answer."""

    def test_sent_again_with_new_stamps_is_one_measurement(self):
        once, again = Session().filled(), Session().filled()
        for handed in (4, 9, 40):
            again.read(5, 50, handed=handed)
        self.assertEqual(again.bridge.readings, once.bridge.readings)
        self.assertEqual((len(again.bridge.sends[WALK, 5]), again.bridge.conflicts), (4, set()))
        self.assertLess(abs(again.result()[5].at - 50), again.result()[5].error)

    def test_only_a_later_copy_arrives(self):
        session = Session().filled([1, 2, 3])
        session.read(4, 45, handed=20)
        self.assertEqual(session.bridge.readings[WALK, 4], (UNIX + us(45), 70_000))
        self.assertAlmostEqual(session.result()[4].at, 45, delta=.02)

    def test_the_id_survives_a_new_pairing(self):
        first, second = Session().filled([1, 2, 3]), Session(phone="ee" * 8, mac="dd" * 8)
        second.watch(43)
        second.read(3, 40, handed=5)
        self.assertEqual(first.bridge.readings[WALK, 3], second.bridge.readings[WALK, 3])

    def test_one_id_for_two_measurements_is_a_conflict_not_a_time(self):
        for change in ({"t": 51}, {"t": 50, "bpm": 71}):
            session = Session().filled()
            session.read(5, handed=30, **change)
            self.assertEqual(session.bridge.conflicts, {(WALK, 5)})
            self.assertNotIn((WALK, 5), session.bridge.readings)
            self.assertEqual(session.why(), dict.fromkeys((1, 2, 3, 4, 6), "timed"))
            matcher = clockmatch.Matcher()
            for second in range(100):
                matcher.mac_clocks(second, second)
            session.bridge.feed(matcher)
            self.assertEqual(matcher.match([(33, 53)])[0].status, "broken")

    def test_two_walks_may_use_the_same_numbers(self):
        session = Session().filled([1, 2])
        session.walk, session.phone_said = "ff" * 8, None
        session.watch(38)
        session.read(1, 40)
        session.watch(43)
        self.assertEqual((sorted(session.bridge.readings), session.bridge.conflicts),
                         ([(WALK, 1), (WALK, 2), ("ff" * 8, 1)], set()))

    def test_an_untimed_measurement_is_still_known(self):
        session = Session().filled(up=.5)
        self.assertEqual(set(session.why().values()), {"delay"})
        self.assertEqual(session.bridge.readings, Session().filled().bridge.readings)


class Simulated(unittest.TestCase):
    """Development seeds. results.json covers the locked ones."""

    def test_decisive_pairs(self):
        (sat, slow), (out, back) = simulate.twins()
        self.assertEqual(sat[1], slow[1])     # the same view without a phone clock
        self.assertNotEqual(sat[0], slow[0])
        self.assertEqual(out[0], back[0])     # the same bytes even with one
        for pair, gap in (((sat, slow), 2), ((out, back), .4)):
            bridges = []
            for lines, _, truth in pair:
                bridge = evaluate.NoLimit(MAC)
                for line in lines:
                    bridge.receive(*line)
                bridges.append(bridge)
                for key, timing in bridge.timings().items():
                    self.assertLessEqual(abs(timing.at - truth[key]), timing.error)
            self.assertTrue(all(abs(abs(pair[0][2][key] - pair[1][2][key]) - gap) < 1e-6 for key in pair[0][2]))
            for bridge in bridges:
                bridge.limit = bounds.LIMIT
            self.assertEqual({isinstance(t, Provisional) for b in bridges for t in b.timings().values()}, {gap == 2})

    def test_no_wrong_time_window_or_identity(self):
        for scenario in simulate.SCENARIOS:
            for seed in (10000, 10001):
                with self.subTest(scenario, seed=seed):
                    _, count, _, _, _ = evaluate.session((scenario, seed, None))
                    self.assertEqual((count["wrong two-hop"], count["windows wrong"], count["identity errors"]), (0, 0, 0))
                    self.assertEqual(count["delivered"], count["conflicts"] + count["timed two-hop"]
                                     + count["safe refusal"] + count["lost availability"])

    def test_ahead_repeats_steady(self):
        steady, ahead = (evaluate.session((name, 10002, None))[4] for name in ("steady", "ahead"))
        self.assertGreater(len(steady), 100)
        self.assertTrue(evaluate.same_times(steady, ahead))
        self.assertFalse(evaluate.same_times(steady, ahead[1:]))


class Walks(unittest.TestCase):
    @staticmethod
    def message(kind, made, ahead=0, heard=None, walk=1):
        return walks.Message(walk, kind, made, made + ahead, heard)

    def test_watch_running_ahead(self):
        for ahead, taken in ((0, True), (.049, True), (.051, False), (5, False)):
            start = self.message("begin", 10, ahead, heard=(7, 9.9))
            self.assertEqual(walks.Live(7, 0).takes(start, 10.05), taken, ahead)
            self.assertTrue(walks.Echo(7, 0).takes(start, 10.05))

    def test_stop_overtakes_its_start_outside_the_pairing(self):
        # The walk ended before this pairing opened at 20. Its start, made at 18, turns up at 24.
        late = self.message("begin", 18, ahead=5, heard=(1, 17))
        self.assertTrue(walks.Live(2, 20).takes(late, 24))       # the fast Watch clock hides it
        self.assertFalse(walks.Live(2, 20).takes(late._replace(date=18), 24))
        self.assertFalse(walks.Echo(2, 20).takes(late, 24))      # it repeats the old pairing's clock
        self.assertTrue(walks.EchoWithoutID(2, 20).takes(late, 24))

    def test_stop_overtakes_its_start_inside_the_pairing(self):
        for rule in (walks.Live, walks.Echo):
            gate = rule(1, 0)
            self.assertFalse(gate.takes(self.message("end", 12, heard=(1, 11)), 13))
            self.assertFalse(gate.takes(self.message("begin", 11, heard=(1, 11)), 14))
            self.assertTrue(gate.takes(self.message("begin", 15, heard=(1, 14.9), walk=2), 15.1))

    def test_candidate_keeps_the_fifteen_second_limit(self):
        for now, taken in ((25, True), (25.001, False)):
            self.assertEqual(walks.Echo(1, 0).takes(self.message("begin", 10.1, heard=(1, 10)), now), taken)
        self.assertFalse(walks.Echo(1, 0).takes(self.message("begin", 10), 10.1))  # no hello was answered

    def test_model_matches_the_relay_trial_and_candidate_ignores_the_offset(self):
        for ahead, finished in ((.02, 1), (.05, .54), (.1, .21)):
            live, echo = (sum((walks.schedule(rule, seed, ahead, True) for seed in range(9000, 9500)), collections.Counter())
                          for rule in (walks.Live, walks.Echo))
            self.assertAlmostEqual(live["finished"] / live["walks"], finished, delta=.05)
            self.assertEqual(live["unsafe"] + live["safe refusal"], 0)  # every refusal cost a good walk
            self.assertEqual(echo["finished"], echo["walks"])

    def test_disorder(self):
        total = sum((walks.schedule(walks.Echo, seed) for seed in range(90000, 91500)), collections.Counter())
        self.assertEqual(total["unsafe"], 0)
        self.assertGreater(total["overtaken outside the pairing"], 5)


@unittest.skipUnless(shutil.which("swiftc") and importlib.util.find_spec("cryptography"), "needs swiftc and cryptography")
class Loopback(unittest.TestCase):
    """Real clocks, the Swift codec and the app's own pinned TLS. Only the radio is modelled."""

    def test_watch_ahead_with_clock_steps_and_a_slow_return(self):
        binary, jobs = swift_binary(), ((.03, .03, .1, .7), (.03, .03, .1, -.5), (.005, .27, .1, 0))
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            ahead, repeated, slow = pool.map(lambda job: loopback.session(binary, *job), jobs)
        bridge, truth, lines = ahead
        timings = {key[1]: timing for key, timing in bridge.timings().items()}
        self.assertEqual((len(bridge.readings), sum(map(len, bridge.sends.values())), bridge.conflicts), (12, 16, set()))
        self.assertEqual({n for n, timing in timings.items() if isinstance(timing, Refused)}, {7})
        self.assertEqual(timings.pop(7), Refused("stepped"))
        for n, timing in timings.items():
            self.assertLessEqual(abs(timing.at - truth[n]), timing.error)
        leads = bridge.watch_leads()
        self.assertTrue(leads[2][0] <= .1 <= leads[2][1] and leads[-1][0] <= .8 <= leads[-1][1], leads)
        self.assertLessEqual(max(map(len, lines)), 459)

        # A step back by 0.5 s makes the Watch show that half second again, so those dates are doubtful.
        bridge, truth, _ = repeated
        timings = {key[1]: timing for key, timing in bridge.timings().items()}
        self.assertEqual({timings[n] for n in (7, 8, 9)}, {Refused("stepped")})
        self.assertIsInstance(timings[12], Provisional)
        for n, timing in timings.items():
            self.assertTrue(isinstance(timing, Refused) or abs(timing.at - truth[n]) <= timing.error)

        bridge, truth, _ = slow
        self.assertEqual(set(bridge.timings().values()), {Refused("delay")})
        bridge.limit = math.inf
        self.assertTrue(all(timing.error > abs(timing.at - truth[key[1]]) > .1 for key, timing in bridge.timings().items()))

    def test_live_receiver_refuses_a_timed_line(self):
        import watch_relay
        for case in VECTORS["good"]:
            with self.assertRaises(ValueError):
                watch_relay._sample(case["bytes"].encode() + b"\n")


if __name__ == "__main__":
    unittest.main()
