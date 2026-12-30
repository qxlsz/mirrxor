"""Synthetic Watch to iPhone to Mac lifecycle stress. Run on macOS from watch_reference.

Builds in a temporary directory and connects over loopback only. Drives the real
gate in virtual time, then the real phone relay against the real Mac receiver.
"""
import argparse
import collections
import concurrent.futures
import datetime
import fcntl
import json
import pathlib
import platform
import select
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from watch_relay import Receiver  # noqa: E402

PHONE = ("Reference", "HealthReader", "Relay", "WorkoutWire", "PhoneBridge", "WebRelay")

# Each edit breaks one rule of the gate. The stress must notice every one of them.
BROKEN = {
    "forgets an early stop": ("!finished.contains(message.id), ", ""),
    "ignores walk identity": ("guard message.id == id, let began else", "guard let began else"),
    "lets a second walk take over": ("guard id == nil, ", "guard "),
    "takes a start from before pairing": ("message.date >= opened,", "true,"),
    "takes readings from before the start": ("guard message.date >= began, ", "guard "),
    "takes readings of any age": ("began, (0...15).contains(age)", "began, age >= 0"),
    "takes readings from the future": ("began, (0...15).contains(age)", "began, age <= 15"),
    "repeats a reading": ("timestamp > $0", "timestamp >= $0"),
    "takes readings in any order": ("timestamp > $0", "timestamp != $0"),
    "reopens after a stop": ("guard !closed, ", "guard "),
    "never expires": ("!expired(at: now), ", ""),
}


def swap(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one match for: {old}")
    return text.replace(old, new)


def swift(output, sources, *flags):
    subprocess.run(["swiftc", "-swift-version", "5", "-suppress-warnings", *flags,
                    *map(str, sources), "-o", str(output)], check=True)
    return output


def stress(gate, seeds):
    return json.loads(subprocess.check_output([str(gate), str(seeds.start), str(len(seeds))]))


def broken(source, work, name):
    folder = work / name.replace(" ", "-")
    folder.mkdir()
    text = swap((source / "WorkoutWire.swift").read_text(), *BROKEN[name])
    (folder / "WorkoutWire.swift").write_text(text)
    report = stress(swift(folder / "gate", [folder / "WorkoutWire.swift", HERE / "Gate/main.swift"], "-O"), range(400))
    return name, sum(sum(tally["defects"].values()) for tally in report.values())


def build_phone(source, work):
    # The app accepts private LAN addresses only. This temporary copy also accepts loopback.
    text = swap((source / "Pairing.swift").read_text(), "octets[0] == 10 ||",
                'host == "127.0.0.1" || octets[0] == 10 ||')
    (work / "Pairing.swift").write_text(text)
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
    support = sdk + "/System/iOSSupport"
    return swift(work / "phone", [*(source / f"{name}.swift" for name in PHONE), work / "Pairing.swift",
                                  HERE / "Phone/main.swift"],
                 "-target", f"{platform.machine()}-apple-ios17.0-macabi", "-sdk", sdk,
                 "-Fsystem", support + "/System/Library/Frameworks",
                 "-I", support + "/usr/lib/swift", "-L", support + "/usr/lib/swift")


class Link:
    """Loopback stand-in for the network between phone and Mac.

    While down it reads nothing. Once loopback's buffer is full, the phone's own
    stack has to hold what the relay sends, as it would without Wi-Fi.
    """

    def __init__(self, pairing):
        url = urllib.parse.urlsplit(pairing)
        self.lock = threading.Lock()
        self.up = True
        self.read = 0
        self.done = threading.Event()
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)  # a fixed size stops automatic growth
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.pairing = pairing.replace(f":{url.port}/", f":{listener.getsockname()[1]}/")
        threading.Thread(target=self.run, args=(listener, (url.hostname, url.port)), daemon=True).start()

    def run(self, listener, target):
        with listener, socket.create_connection(target) as mac:
            self.phone, _ = listener.accept()
            try:
                with self.phone:
                    while True:
                        for ready in select.select([self.phone, mac], [], [], 0.02)[0]:
                            with self.lock:
                                if not self.up:
                                    continue
                                data = ready.recv(65536)
                                if ready is self.phone:
                                    self.read += len(data)
                            if not data:
                                return
                            (mac if ready is self.phone else self.phone).sendall(data)
                        if not self.up:
                            time.sleep(0.02)
            except OSError:
                pass
            finally:
                self.done.set()

    def set(self, up):
        with self.lock:
            self.up = up

    def departed(self):
        """Bytes that have left the phone, whether read here or waiting to be read."""
        with self.lock:
            waiting = struct.unpack("i", fcntl.ioctl(self.phone, termios.FIONREAD, b"\0" * 4))[0]
            return self.read + waiting


class Case:
    """One phone process, any number of Mac sessions, and the checks that failed."""

    def __init__(self, binary):
        self.process = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True)
        self.receivers = []
        self.failures = []
        self.notes = {}

    def phone(self, *words):
        self.process.stdin.write(json.dumps([*map(str, words)]) + "\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())

    def make(self, *packets):
        """Encode packets given as (name, walk, kind, age, bpm). Returns their UTC seconds by name."""
        return {packet[0]: utc(self.phone("make", *packet)["utc"]) for packet in packets}

    def send(self, *names):
        return self.phone("send", *names)["replies"]

    def mac(self, link=False):
        receiver = Receiver("127.0.0.1")
        self.receivers.append(receiver)
        pairing = receiver.start()
        link = Link(pairing) if link else None
        status = self.phone("pair", link.pairing if link else pairing)["status"]
        self.check("phone pairs with the Mac", status.startswith("Mac connected"))
        return (receiver, link) if link else receiver

    def check(self, claim, passed):
        if not passed:
            self.failures.append(claim)

    def close(self):
        self.process.kill()
        self.process.communicate()
        for receiver in self.receivers:
            receiver.close()


def utc(stamp):
    return datetime.datetime.fromisoformat(stamp[:-1] + "+00:00").timestamp()


def settle(receiver, seconds=0.5):
    """Everything the Mac has queued, once it has been quiet for a while."""
    rows, quiet = [], time.monotonic() + seconds
    while time.monotonic() < quiet:
        fresh = receiver.poll()
        if fresh:
            rows += fresh
            quiet = time.monotonic() + seconds
        time.sleep(0.02)
    return rows


def disorder(case):
    """Repeats, late and reordered packets, another walk and a stop inside one session."""
    receiver = case.mac()
    case.make(("early", "A", "sample", 0, 70), ("start", "A", "begin", 0))
    case.check("only a start opens a walk", case.send("early", "start") == [0, 1])
    time.sleep(1.2)
    at = case.make(("one", "A", "sample", 1.0, 71), ("two", "A", "sample", 0.6, 72),
                   ("three", "A", "sample", 0.2, 73), ("old", "A", "sample", 15.5, 98),
                   ("future", "A", "sample", -5, 97), ("other start", "B", "begin", 0),
                   ("other", "B", "sample", 0.1, 99), ("other stop", "B", "end", 0),
                   ("last", "A", "sample", 0, 74), ("stop", "A", "end", 0), ("after", "A", "sample", 0, 96))
    case.check("readings follow the documented rules",
               case.send("one", "one", "three", "two", "three", "old", "future", "last") == [1] * 8)
    case.check("another walk is refused", case.send("other start", "other", "other stop") == [0, 0, 0])
    case.check("Mac gets each eligible reading once and in order",
               settle(receiver) == [(at["one"], 71), (at["three"], 73), (at["last"], 74)])
    case.check("nothing is accepted after the stop",
               case.send("stop", "after", "stop", "start", "one") == [1, 0, 0, 0, 0])
    case.check("Mac gets nothing after the stop", settle(receiver) == [] and receiver.status == "disconnected")


def switch(case):
    """Stop, pair a second Mac session, and replay the first walk into it."""
    first = case.mac()
    case.make(("a start", "A", "begin", 0), ("a1", "A", "sample", 0, 71))
    case.check("first walk is accepted", case.send("a start", "a1") == [1, 1])
    rows = settle(first)
    case.make(("a2", "A", "sample", 0, 72), ("a check", "A", "check", 0), ("a stop", "A", "end", 0))
    case.phone("stop")
    case.check("nothing is accepted between sessions", case.send("a2", "a check", "a start") == [0, 0, 0])
    second = case.mac()
    case.check("second session refuses the first walk",
               case.send("a start", "a2", "a check", "a1") == [0, 0, 0, 0])
    at = case.make(("b start", "B", "begin", 0), ("b1", "B", "sample", 0, 81))
    time.sleep(0.01)
    at |= case.make(("b2", "B", "sample", 0, 82))
    case.check("second walk runs through replays of the first",
               case.send("b start", "a2", "b1", "a start", "a stop", "a1", "b2") == [1, 0, 1, 0, 0, 0, 1])
    case.check("second Mac has only its own readings", settle(second) == [(at["b1"], 81), (at["b2"], 82)])
    case.check("first Mac has only its own reading", [bpm for _, bpm in rows + settle(first)] == [71])


def overtaken(case):
    """A quick stop on the Watch reaches the phone before its start. Then a real walk begins."""
    receiver = case.mac()
    case.make(("a start", "A", "begin", 0), ("a1", "A", "sample", 0, 99), ("a stop", "A", "end", 0))
    case.check("finished walk is refused", case.send("a stop", "a start", "a1") == [0, 0, 0])
    case.make(("b start", "B", "begin", 0), ("b1", "B", "sample", 0, 81))
    case.check("next walk is accepted", case.send("b start", "b1") == [1, 1])
    case.check("Mac has only the next walk", [bpm for _, bpm in settle(receiver)] == [81])


def connecting(case):
    """Stop while the phone is still connecting, then pair again."""
    with socket.create_server(("127.0.0.1", 0)) as silent:
        pairing = f"watchref://127.0.0.1:{silent.getsockname()[1]}/{'a' * 64}/{'b' * 32}"
        case.check("phone is still connecting", case.phone("pair", pairing, 0.5)["status"].startswith("Connecting"))
        case.check("phone stops", not case.phone("stop")["active"])
        receiver = case.mac()
        at = case.make(("start", "A", "begin", 0), ("one", "A", "sample", 0, 71))
        case.check("next pairing works", case.send("start", "one") == [1, 1] and settle(receiver) == [(at["one"], 71)])


def mac_stop(case):
    """The Mac stops first."""
    receiver = case.mac()
    case.make(("start", "A", "begin", 0), ("one", "A", "sample", 0, 71), ("two", "A", "sample", 0, 72))
    case.send("start", "one")
    receiver.close()
    time.sleep(0.5)
    case.check("phone stops", not case.phone("state")["active"])
    case.check("phone refuses the walk", case.send("two", "start") == [0, 0])
    case.check("Mac keeps nothing", receiver.poll() == [])


def held(case, stop):
    """Readings are accepted while the network is down, then sharing stops and the network returns."""
    receiver, link = case.mac(link=True)
    case.make(("start", "A", "begin", 0), ("one", "A", "sample", 0, 71), ("stop", "A", "end", 0))
    case.send("start", "one")
    case.check("link carries a reading", len(settle(receiver)) == 1)
    link.set(False)
    case.phone("stream", "A", 2400)  # loopback still buffers over 100 KB, so fill that first
    time.sleep(0.5)
    departed = link.departed()
    stuck = case.phone("stream", "A", 20)
    time.sleep(0.5)
    case.check("20 more readings are accepted but stuck in the phone",
               sum(stuck["replies"]) == 20 and stuck["active"] and link.departed() == departed)
    if stop == "phone":
        case.phone("stop")
    else:
        case.send("stop")
    time.sleep(0.5)
    departed = link.departed()
    link.set(True)
    link.done.wait(10)
    arrived = {stamp for stamp, _ in settle(receiver)}
    late = sum(utc(stamp) in arrived for stamp in stuck["utc"])
    case.notes = {"bytes sent after stop": link.read - departed, "stuck readings reaching the Mac": f"{late} of 20"}
    case.check("nothing leaves the phone after a stop", link.read <= departed and not late)


def short_outage(case):
    """The network drops for less than the timeout and returns while sharing continues."""
    receiver, link = case.mac(link=True)
    case.make(("start", "A", "begin", 0))
    case.send("start")
    link.set(False)
    end, stamps, rows, oldest = time.monotonic() + 16, [], [], 0
    while time.monotonic() < end:
        stamps += case.make(("reading", "A", "sample", 0, 72)).values()
        case.send("reading")
        time.sleep(2)
        case.phone("tick")
    link.set(True)
    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        for row in receiver.poll():
            oldest = max(oldest, time.time() - row[0])
            rows.append(row[0])
        time.sleep(0.02)
    case.notes = {"oldest reading on arrival, seconds": round(oldest, 1)}
    case.check("every reading arrives once, in order, with its own time", rows == stamps)
    case.check("sharing continues", case.phone("tick")["active"])


def long_outage(case):
    """The network stays down past the timeout, then returns."""
    receiver, link = case.mac(link=True)
    case.make(("start", "A", "begin", 0))
    case.send("start")
    link.set(False)
    start = time.monotonic()
    while case.phone("tick")["active"] and time.monotonic() - start < 40:
        case.make(("reading", "A", "sample", 0, 72))
        case.send("reading")
        time.sleep(2.5)
    case.notes = {"phone stopped after seconds": round(time.monotonic() - start, 1)}
    case.make(("late", "A", "sample", 0, 73))
    case.check("phone stops", not case.phone("state")["active"])
    case.check("phone refuses the walk", case.send("late") == [0])
    link.set(True)
    link.done.wait(10)
    case.check("Mac gets nothing", settle(receiver) == [])


def silence(case):
    """The Watch goes quiet without a stop, then its last packets turn up."""
    receiver = case.mac()
    case.make(("start", "A", "begin", 0), ("one", "A", "sample", 0, 71))
    case.send("start", "one")
    rows = settle(receiver)
    time.sleep(10)
    case.phone("tick")
    case.make(("late", "A", "sample", 9, 72), ("check", "A", "check", 0))
    time.sleep(5)
    case.check("packets are refused after 15 quiet seconds", case.send("late", "check") == [0, 0])
    case.check("phone stops sharing", not case.phone("tick")["active"])
    case.check("Mac has only the first reading", [bpm for _, bpm in rows + settle(receiver)] == [71])


def order(case):
    """Packets handed over in order on the delegate queue stay in order on the main actor."""
    receiver = case.mac()
    case.make(("start", "A", "begin", 0))
    case.send("start")
    answer = case.phone("stream", "A", 2000)
    case.notes = {"kept in order": f"{answer['sent']} of 2000"}
    case.check("no packet overtakes another inside the phone", (answer["sent"], answer["skipped"]) == (2000, 0))
    case.check("Mac has them all in order", [stamp for stamp, _ in settle(receiver)] == [*map(utc, answer["utc"])])


def healthy(case, delay):
    """Cost of a stop on a working link: does a reading accepted just before it still arrive?"""
    accepted = arrived = 0
    for walk in range(40):
        receiver = case.mac()
        case.make(("start", walk, "begin", 0))
        case.send("start")
        time.sleep(0.005)
        case.make(("last", walk, "sample", 0, 70), ("stop", walk, "end", 0))
        if delay:
            replies = case.send("last")
            time.sleep(delay)
            case.send("stop")
        else:
            replies = case.send("last", "stop")
        accepted += replies[0]
        arrived += len(settle(receiver, 0.15))
        receiver.close()
    case.notes = {"last readings arriving": f"{arrived} of {accepted}"}
    case.check("last readings are accepted", accepted == 40)
    case.check("a reading 50 ms before the stop arrives", not delay or arrived == accepted)


CASES = {
    "disorder in one session": disorder,
    "switch to a second Mac session": switch,
    "stop overtakes start": overtaken,
    "stop while connecting": connecting,
    "stop on the Mac": mac_stop,
    "stop on the phone while offline": lambda case: held(case, "phone"),
    "stop on the Watch while offline": lambda case: held(case, "watch"),
    "short outage": short_outage,
    "long outage": long_outage,
    "silent Watch": silence,
    "order inside the phone": order,
    "healthy link, stop right behind a reading": lambda case: healthy(case, 0),
    "healthy link, stop 50 ms after a reading": lambda case: healthy(case, 0.05),
}


def run(binary, name):
    case = Case(binary)
    try:
        CASES[name](case)
    finally:
        case.close()
    return name, case


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=pathlib.Path, default=HERE.parent, help="directory with the Swift sources")
    parser.add_argument("--only", default="", help="run only phone cases whose name contains this")
    parser.add_argument("--schedules", type=int, default=3000, help="random schedules per kind")
    options = parser.parse_args()
    failed = 0

    def report(bad, text, notes=None):
        nonlocal failed
        failed += bool(bad)
        print(f"{'FAIL' if bad else 'ok':4} {text}{f'  {notes}' if notes else ''}", flush=True)

    with tempfile.TemporaryDirectory() as directory, concurrent.futures.ThreadPoolExecutor(6) as pool:
        work = pathlib.Path(directory)
        phone = pool.submit(build_phone, options.source, work)
        if not options.only:
            gate = pool.submit(swift, work / "gate",
                               [options.source / "WorkoutWire.swift", HERE / "Gate/main.swift"], "-O")
        phone = phone.result()
        cases = [pool.submit(run, phone, name) for name in CASES if options.only in name]
        if not options.only:
            gate, step = gate.result(), 250
            parts = [pool.submit(stress, gate, range(first, min(first + step, options.schedules)))
                     for first in range(0, options.schedules, step)]
            seeded = [pool.submit(broken, options.source, work, name) for name in BROKEN
                      if options.source == HERE.parent]
        for case in concurrent.futures.as_completed(cases):
            name, case = case.result()
            report(case.failures, "phone: " + name, case.notes)
            for failure in case.failures:
                print("       not met: " + failure)
        if not options.only:
            totals = collections.defaultdict(collections.Counter)
            for part in parts:
                for arm, tally in part.result().items():
                    for kind in ("defects", "limits"):
                        totals[arm].update({(kind, key): value for key, value in tally.pop(kind).items()})
                    totals[arm].update(tally)
            for arm, tally in totals.items():
                defects, limits = ({key[1]: value for key, value in tally.items() if key[0] == kind}
                                   for kind in ("defects", "limits"))
                report(defects, f"gate: {arm}, {tally['schedules']} schedules, "
                       f"{tally['forwarded']} of {tally['readings']} readings forwarded",
                       defects or (limits and f"documented limit {limits}"))
            for name, defects in (part.result() for part in seeded):
                report(not defects, f"seeded: a gate that {name} is caught", f"{defects} times")
    sys.exit(f"{failed} failed" if failed else None)


if __name__ == "__main__":
    main()
