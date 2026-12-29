"""Synthetic desk-mode HealthKit to iPhone Relay to Mac stress. Run on macOS from watch_reference.

Builds the actual shared Swift files in a temporary directory against a synthetic HealthKit
module and connects over loopback pinned TLS to the real Python Receiver.
"""
import argparse
import concurrent.futures
import datetime
import fcntl
import json
import pathlib
import platform
import random
import select
import socket
import ssl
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
from watch_relay import Receiver, _context  # noqa: E402

PHONE = ("Reference", "HealthReader", "Relay", "WorkoutWire", "PhoneBridge", "WebRelay")


def swap(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one match for: {old!r}")
    return text.replace(old, new)


def sdk_flags():
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
    support = sdk + "/System/iOSSupport"
    return [
        "-target", f"{platform.machine()}-apple-ios17.0-macabi",
        "-sdk", sdk,
        "-Fsystem", support + "/System/Library/Frameworks",
        "-I", support + "/usr/lib/swift",
        "-L", support + "/usr/lib/swift",
    ]


def build_fake_hk(work):
    mod = work / "hkmod"
    mod.mkdir(exist_ok=True)
    subprocess.run([
        "swiftc", "-swift-version", "5", "-suppress-warnings",
        "-module-name", "HealthKit", "-emit-module", "-emit-library",
        "-parse-as-library", str(HERE / "Desk/HealthKit.swift"),
        "-o", str(mod / "libHealthKit.dylib"),
        "-emit-module-path", str(mod / "HealthKit.swiftmodule"),
        *sdk_flags(),
    ], check=True)
    return mod


def build_desk(source, work, mod, name="desk", relay_patch=None):
    folder = work / name
    folder.mkdir(exist_ok=True)
    pairing = swap((source / "Pairing.swift").read_text(), "octets[0] == 10 ||",
                   'host == "127.0.0.1" || octets[0] == 10 ||')
    (folder / "Pairing.swift").write_text(pairing)
    relay_path = source / "Relay.swift"
    if relay_patch is not None:
        relay_text = relay_patch(relay_path.read_text())
        relay_path = folder / "Relay.swift"
        relay_path.write_text(relay_text)
    sources = [*(source / f"{n}.swift" for n in PHONE if n != "Relay"),
               relay_path, folder / "Pairing.swift", HERE / "Desk/main.swift"]
    output = folder / "desk"
    subprocess.run([
        "swiftc", "-swift-version", "5", "-suppress-warnings",
        *map(str, sources),
        "-I", str(mod), "-L", str(mod), "-lHealthKit",
        "-Xlinker", "-rpath", "-Xlinker", str(mod),
        *sdk_flags(),
        "-o", str(output),
    ], check=True)
    return output


class Link:
    """Loopback proxy supporting symmetric stalls and one-way Mac->Phone drops."""

    def __init__(self, pairing):
        url = urllib.parse.urlsplit(pairing)
        self.lock = threading.Lock()
        self.up = True
        self.drop_to_phone = False
        self.read = 0
        self.done = threading.Event()
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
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
                                drop = (ready is mac and self.drop_to_phone)
                            if not data:
                                return
                            if drop:
                                continue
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

    def set_drop_to_phone(self, drop):
        with self.lock:
            self.drop_to_phone = drop

    def departed(self):
        with self.lock:
            waiting = struct.unpack("i", fcntl.ioctl(self.phone, termios.FIONREAD, b"\0" * 4))[0]
            return self.read + waiting


class BadServer:
    """Minimal TLS receiver that misbehaves during handshake (drop before OK, bad reply, OK+FIN)."""

    def __init__(self, mode):
        self.mode = mode
        context, pin = _context()
        self.token = "a" * 32
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(5)
        port = self.listener.getsockname()[1]
        self.pairing = f"watchref://127.0.0.1:{port}/{pin}/{self.token}"
        self.accepted = threading.Event()
        threading.Thread(target=self.run, args=(context,), daemon=True).start()

    def run(self, context):
        try:
            with self.listener:
                raw, _ = self.listener.accept()
                with raw, context.wrap_socket(raw, server_side=True) as client:
                    client.settimeout(4)
                    _ = client.recv(64)
                    self.accepted.set()
                    if self.mode == "drop_before_ok":
                        return
                    if self.mode == "bad_reply":
                        client.sendall(b"NO\n")
                        return
                    if self.mode == "ok_then_close":
                        client.sendall(b"OK\n")
                        return
        except OSError:
            pass

    def close(self):
        try:
            self.listener.close()
        except OSError:
            pass


def utc(stamp):
    return datetime.datetime.fromisoformat(stamp[:-1] + "+00:00").timestamp()


def settle(receiver, seconds=0.4):
    rows, quiet = [], time.monotonic() + seconds
    while time.monotonic() < quiet:
        fresh = receiver.poll()
        if fresh:
            rows += fresh
            quiet = time.monotonic() + seconds
        time.sleep(0.02)
    return rows


def watch_sample(offset=0.0, bpm=72, bundle="com.apple.health.synthetic", product="Watch7,1",
                 manual=False, epoch=None):
    item = {"bpm": str(bpm), "bundle": bundle, "manual": manual}
    if epoch is not None:
        item["epoch"] = epoch
    else:
        item["offset"] = offset
    if product is None:
        item["product_nil"] = True
    else:
        item["product"] = product
    return item


class Case:
    def __init__(self, binary):
        self.process = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True)
        self.receivers = []
        self.failures = []
        self.notes = {}

    def cmd(self, op, **kwargs):
        payload = {"op": op, **kwargs}
        self.process.stdin.write(json.dumps(payload) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"Desk phone process exited unexpectedly on {op}")
        return json.loads(line)

    def mac(self, link=False, workout=False):
        receiver = Receiver("127.0.0.1")
        self.receivers.append(receiver)
        pairing = receiver.start()
        proxy = Link(pairing) if link else None
        res = self.cmd("pair", link=proxy.pairing if proxy else pairing, workout=workout)
        if workout:
            self.check("phone pairs in workout mode", res["status"].startswith("Mac connected"))
            return (receiver, proxy) if link else receiver
        self.check("phone pairs in desk mode", res["status"].startswith("Connected"))
        qid = res["health"]["queries"][-1]["id"] if res["health"]["queries"] else None
        self.check("HealthKit query opened", qid is not None)
        return (receiver, proxy, qid) if link else (receiver, qid)

    def check(self, claim, passed):
        if not passed:
            self.failures.append(claim)

    def close(self):
        self.process.kill()
        self.process.communicate()
        for receiver in self.receivers:
            receiver.close()


# --- Desk mode stress cases ---

def undisturbed_filtering(case):
    """Qualifying, delayed, out-of-order, repeated, invalid, non-Watch, pre-start and future readings."""
    receiver, qid = case.mac()
    qinfo = case.cmd("state")["health"]["queries"][-1]
    case.check("predicate uses strictStartDate and 900 s window",
               qinfo["strict"] and abs(qinfo["duration"] - 900.0) < 0.5)
    time.sleep(0.25)
    # Empty initial/deletion batch changes nothing
    st = case.cmd("deliver", query_id=qid, samples=[])
    case.check("empty batch keeps waiting status",
               st["sent"] == 0 and st["skipped"] == 0 and st["status"].startswith("Connected · waiting"))

    # Batch 1: mix of valid Watch + rejected non-Watch/manual/invalid/pre-start/future
    b1 = case.cmd("deliver", query_id=qid, samples=[
        watch_sample(offset=-0.05, bpm=74.5),                  # valid #1
        watch_sample(offset=-5.0, bpm=68),                     # pre-start -> skip
        watch_sample(offset=5.0, bpm=69),                      # future -> skip
        watch_sample(offset=-0.04, bpm=70, product=None),      # nil product -> skip
        watch_sample(offset=-0.04, bpm=70, product="iPhone15,2"),  # iPhone -> skip
        watch_sample(offset=-0.04, bpm=70, product="Watch App"),   # display name -> skip
        watch_sample(offset=-0.04, bpm=70, bundle="org.example"),  # non-Apple -> skip
        watch_sample(offset=-0.04, bpm=70, manual=True),       # manual -> skip
        watch_sample(offset=-0.04, bpm=0),                     # <= 0 -> skip
        watch_sample(offset=-0.04, bpm=301),                   # > 300 -> skip
        watch_sample(offset=-0.04, bpm="nan"),                 # NaN -> skip
        watch_sample(offset=-0.04, bpm="inf"),                 # Inf -> skip
    ])
    latest_after_b1 = b1["latest_epoch"]
    # Batch 2: delayed in-session reading (older than b1 valid #1, still >= start) + repeated timestamp
    rep_epoch = qinfo["start"] + 0.12
    b2 = case.cmd("deliver", query_id=qid, samples=[
        watch_sample(epoch=rep_epoch, bpm=71),                 # delayed in-session valid #2
        watch_sample(epoch=rep_epoch, bpm=72),                 # repeated timestamp valid #3
    ])
    rows = settle(receiver)
    expected = [(utc(b1["utcs"][0]), 74.5), (utc(b2["utcs"][0]), 71.0), (utc(b2["utcs"][1]), 72.0)]
    case.check("only qualifying Watch readings reach Mac with exact timestamps", rows == expected)
    case.check("sent and skipped counts match", b2["sent"] == 3 and b2["skipped"] == 11)
    case.check("latest stays monotonic across delayed older arrival",
               abs(b2["latest_epoch"] - latest_after_b1) < 0.001)
    case.check("status becomes Connected once a valid sample is queued", b2["status"] == "Connected")


def delayed_auth_after_stop(case):
    """Withdraw consent while HealthKit requestAuthorization is pending, then resolve and fail late."""
    case.cmd("auth_mode", hold=True)
    r1 = Receiver("127.0.0.1")
    case.receivers.append(r1)
    p1 = r1.start()
    st = case.cmd("start", link=p1)
    case.check("waiting for Health authorization", st["active"] and st["status"].startswith("Requesting"))
    auth_id = st["health"]["pending_auths"][-1]
    st = case.cmd("stop", reason="Stopped in background.")
    case.check("stopped while auth pending", not st["active"])
    st = case.cmd("auth_resolve", id=auth_id, ok=True)
    time.sleep(0.15)
    case.check("delayed auth grant after stop does not connect",
               not st["active"] and r1.status == "waiting" and st["health"]["query_calls"] == 0)

    # Repeat with delayed auth failure after stop
    r2 = Receiver("127.0.0.1")
    case.receivers.append(r2)
    p2 = r2.start()
    st = case.cmd("start", link=p2)
    auth2 = st["health"]["pending_auths"][-1]
    case.cmd("stop", reason="User stopped")
    st = case.cmd("auth_resolve", id=auth2, ok=False)
    time.sleep(0.1)
    case.check("delayed auth error after stop does not overwrite status",
               not st["active"] and st["status"] == "User stopped" and r2.status == "waiting")


def delayed_auth_rapid_restart(case):
    """Stop during auth 1, immediately start session 2, then resolve/fail auth 1 late."""
    case.cmd("auth_mode", hold=True)
    r1, r2 = Receiver("127.0.0.1"), Receiver("127.0.0.1")
    case.receivers.extend([r1, r2])
    p1, p2 = r1.start(), r2.start()

    st = case.cmd("start", link=p1)
    auth1 = st["health"]["pending_auths"][-1]
    case.cmd("stop")
    st = case.cmd("start", link=p2)
    auth2 = st["health"]["pending_auths"][-1]
    case.cmd("auth_resolve", id=auth2, ok=True)
    # Wait for session 2 to connect and open query
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        st = case.cmd("state")
        if st["status"].startswith("Connected") and st["health"]["query_calls"] == 1:
            break
        time.sleep(0.02)
    case.check("session 2 connected", st["status"].startswith("Connected") and st["health"]["query_calls"] == 1)
    qid2 = st["health"]["queries"][-1]["id"]

    # Now resolve auth 1 late! Must NOT hijack connection or connect to r1.
    st = case.cmd("auth_resolve", id=auth1, ok=True)
    time.sleep(0.15)
    case.check("late auth 1 does not touch Mac 1 or disrupt session 2",
               r1.status == "waiting" and st["active"] and st["health"]["query_calls"] == 1)
    time.sleep(0.05)
    d = case.cmd("deliver", query_id=qid2, samples=[watch_sample(offset=-0.01, bpm=77)])
    case.check("Mac 2 receives its reading and Mac 1 receives nothing",
               settle(r2) == [(utc(d["utcs"][0]), 77.0)] and settle(r1, 0.15) == [])

    # Repeat where stale auth fails while a new session is active
    case.cmd("stop")
    r3, r4 = Receiver("127.0.0.1"), Receiver("127.0.0.1")
    case.receivers.extend([r3, r4])
    st = case.cmd("start", link=r3.start())
    auth3 = st["health"]["pending_auths"][-1]
    case.cmd("stop")
    st = case.cmd("start", link=r4.start())
    auth4 = st["health"]["pending_auths"][-1]
    case.cmd("auth_resolve", id=auth4, ok=True)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        st = case.cmd("state")
        if st["status"].startswith("Connected") and st["health"]["query_calls"] == 2:
            break
        time.sleep(0.02)
    st = case.cmd("auth_resolve", id=auth3, ok=False)
    time.sleep(0.1)
    case.check("late auth 3 error does not stop active session 4",
               st["active"] and st["status"].startswith("Connected"))


def rapid_start_stop_before_auth(case):
    """Withdraw consent synchronously right after start() before the auth Task runs."""
    r = Receiver("127.0.0.1")
    case.receivers.append(r)
    st = case.cmd("start_and_stop", link=r.start(), reason="Stopped")
    case.notes = {"auth_calls_after_stop": st["health"]["auth_calls"]}
    case.check("requestAuthorization is not invoked after immediate stop",
               st["health"]["auth_calls"] == 0 and st["health"]["auth_cancelled_entries"] == 0)
    case.check("Mac never receives a connection", r.status == "waiting" and not st["active"])


def rapid_stop_before_query(case):
    """Withdraw consent synchronously when OK arrives before the HealthKit query Task runs."""
    r = Receiver("127.0.0.1")
    case.receivers.append(r)
    st = case.cmd("pair_and_stop_before_query", link=r.start(), reason="Stopped in background.")
    case.notes = {"query_calls_after_stop": st["health"]["query_calls"]}
    case.check("stop hook triggered on Connected transition", st["triggered"])
    case.check("HealthKit query is not started after immediate stop",
               st["health"]["query_calls"] == 0 and st["health"]["query_cancelled_entries"] == 0)
    case.check("relay is inactive and Mac received nothing", not st["active"] and settle(r, 0.2) == [])


def queued_arrivals_after_consent_withdrawal(case):
    """Batches already queued on stop, late arrivals after stop, background stop, and denied/empty Health."""
    # Sub-case A: explicit stop with batch already queued in stream + delayed callback + late error
    r1, q1 = case.mac()
    time.sleep(0.05)
    d1 = case.cmd("deliver", query_id=q1, samples=[watch_sample(offset=-0.01, bpm=71)])
    rows1 = settle(r1)
    case.check("initial valid reading arrives", rows1 == [(utc(d1["utcs"][0]), 71.0)])
    st = case.cmd("deliver_and_stop", query_id=q1,
                  samples=[watch_sample(offset=-0.005, bpm=91), watch_sample(offset=-0.002, bpm=92)],
                  reason="Stopped")
    # Delayed callback + error well after stop
    case.cmd("deliver", query_id=q1, samples=[watch_sample(offset=0, bpm=93)])
    case.cmd("fail_query", query_id=q1)
    st = case.cmd("state")
    case.check("no queued or late arrival sent after explicit stop",
               st["sent"] == 1 and not st["active"] and settle(r1, 0.25) == [])
    case.check("query stopped and status preserved",
               st["health"]["queries"][-1]["stopped"] and st["status"] == "Stopped")

    # Sub-case B: background stop with queued arrival
    r2, q2 = case.mac()
    time.sleep(0.05)
    st = case.cmd("deliver_and_stop", query_id=q2,
                  samples=[watch_sample(offset=-0.005, bpm=88)],
                  reason="Stopped in background.")
    case.cmd("deliver", query_id=q2, samples=[watch_sample(offset=0, bpm=89)])
    case.cmd("finish_query", query_id=q2)
    st = case.cmd("state")
    case.check("no queued arrival sent after background stop",
               st["sent"] == 0 and not st["active"] and settle(r2, 0.25) == [])
    case.check("background stop status preserved", st["status"] == "Stopped in background.")

    # Sub-case C: HealthKit read denial (auth succeeds silently, empty stream, no crash)
    r3, q3 = case.mac()
    st = case.cmd("deliver", query_id=q3, samples=[])
    case.check("denied/empty HealthKit keeps waiting cleanly with 0 readings",
               st["active"] and st["sent"] == 0 and settle(r3, 0.2) == [])
    case.cmd("stop")


def stop_while_link_stalled(case):
    """Desk readings buffered in NWConnection while link is down must be dropped on stop."""
    receiver, link, qid = case.mac(link=True)
    time.sleep(0.05)
    case.cmd("deliver", query_id=qid, samples=[watch_sample(offset=-0.01, bpm=71)])
    case.check("link carries initial desk reading", len(settle(receiver)) == 1)
    link.set(False)
    case.cmd("stream_watch", query_id=qid, count=3000, batch_size=500, distinct=False)
    # Wait until the phone has queued all filler samples and loopback's buffer has stopped draining.
    deadline = time.monotonic() + 5.0
    prev, stable_since = -1, time.monotonic()
    while time.monotonic() < deadline:
        cur = link.departed()
        st = case.cmd("state")
        if st["sent"] >= 3001 and cur == prev:
            if time.monotonic() - stable_since >= 0.25:
                break
        else:
            prev, stable_since = cur, time.monotonic()
        time.sleep(0.05)
    departed = link.departed()
    stuck = case.cmd("stream_watch", query_id=qid, count=20, batch_size=20, distinct=True)
    time.sleep(0.3)
    case.check("20 desk readings queued in phone while link stalled",
               stuck["active"] and stuck["sent"] >= 3021 and link.departed() == departed)
    case.cmd("stop", reason="Stopped")
    time.sleep(0.4)
    departed = link.departed()
    link.set(True)
    link.done.wait(10)
    arrived = {stamp for stamp, _ in settle(receiver)}
    late = sum(utc(stamp) in arrived for stamp in stuck["utcs"])
    case.notes = {"bytes_sent_after_stop": link.read - departed, "stuck_desk_readings_reaching_mac": f"{late} of 20"}
    case.check("nothing leaves phone after desk stop", link.read <= departed and late == 0)


def rapid_stop_restart_streaming(case):
    """Rapidly cycle 5 desk sessions; late batches, finishes and errors from old queries never leak."""
    sessions = []
    for idx in range(5):
        r, q = case.mac()
        time.sleep(0.04)
        d = case.cmd("deliver", query_id=q, samples=[watch_sample(offset=-0.005, bpm=70 + idx)])
        # Inject stale batches on ALL earlier queries while session idx is live!
        for old_r, old_q, _, _ in sessions:
            case.cmd("deliver", query_id=old_q, samples=[watch_sample(offset=-0.002, bpm=199)])
        sessions.append((r, q, utc(d["utcs"][0]), float(70 + idx)))
        if idx < 4:
            case.cmd("stop")

    # While session 5 is still active, finish/fail all earlier queries AND deliver a session-1 timestamp into session 5
    for idx, (_, old_q, _, _) in enumerate(sessions[:-1]):
        if idx % 2 == 0:
            case.cmd("finish_query", query_id=old_q)
        else:
            case.cmd("fail_query", query_id=old_q)
    last_r, last_q, last_t, last_bpm = sessions[-1]
    s1_t = sessions[0][2]
    st = case.cmd("deliver", query_id=last_q, samples=[watch_sample(epoch=s1_t, bpm=188)])
    case.check("session 5 stays active after old queries finish/fail", st["active"])
    case.check("session 1 timestamp is rejected by session 5", st["skipped"] == 1 and st["sent"] == 1)

    # Also queue an error on session 5's query simultaneously with stop + immediate restart into session 6.
    r6 = Receiver("127.0.0.1")
    case.receivers.append(r6)
    st6 = case.cmd("fail_and_restart", query_id=last_q, link=r6.start())
    case.check("queued error on stopped query does not stop immediately restarted session 6",
               st6["active"] and st6["status"].startswith("Connected"))
    q6 = st6["health"]["queries"][-1]["id"]
    time.sleep(0.04)
    d6 = case.cmd("deliver", query_id=q6, samples=[watch_sample(offset=-0.005, bpm=79)])
    case.check("session 6 delivers its own reading cleanly", settle(r6, 0.25) == [(utc(d6["utcs"][0]), 79.0)])

    for idx, (r, _, expected_t, expected_bpm) in enumerate(sessions):
        rows = settle(r, 0.25)
        case.check(f"Mac {idx + 1} received only its own reading", rows == [(expected_t, expected_bpm)])


def idle_receiver_keepalive_and_late_arrival(case):
    """Idle desk session stays alive past 20 s via PING/PONG, then delivers a delayed reading."""
    receiver, qid = case.mac()
    q_start = case.cmd("state")["health"]["queries"][-1]["start"]
    delayed_stamp = q_start + 1.0
    t0 = time.monotonic()
    while time.monotonic() - t0 < 22.0:
        st = case.cmd("tick")
        if not st["active"]:
            break
        time.sleep(4.0)
    st = case.cmd("state")
    case.notes = {"idle_seconds": round(time.monotonic() - t0, 1)}
    case.check("idle desk session stays connected past 20 s",
               st["active"] and st["sent"] == 0 and receiver.status == "connected")
    d = case.cmd("deliver", query_id=qid, samples=[watch_sample(epoch=delayed_stamp, bpm=66.5)])
    rows = settle(receiver)
    case.check("delayed reading arrives after 22 s idle with original timestamp",
               rows == [(utc(d["utcs"][0]), 66.5)])


def disconnected_receiver_clean_close(case):
    """Mac closes cleanly while idle, while streaming, and before pairing."""
    # 1. Clean close while idle
    r1, q1 = case.mac()
    time.sleep(0.05)
    d1 = case.cmd("deliver", query_id=q1, samples=[watch_sample(offset=-0.01, bpm=73)])
    case.check("initial reading arrives before Mac close", settle(r1) == [(utc(d1["utcs"][0]), 73.0)])
    r1.close()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        st = case.cmd("state")
        if not st["active"]:
            break
        time.sleep(0.05)
    case.check("phone stops when Mac closes", not st["active"])
    case.check("HealthKit query stopped on Mac close", st["health"]["queries"][-1]["stopped"])
    st = case.cmd("deliver", query_id=q1, samples=[watch_sample(offset=0, bpm=95)])
    case.check("delayed batch after Mac close is dropped", st["sent"] == 1 and r1.poll() == [])

    # 2. Already-closed receiver before pairing
    r2 = Receiver("127.0.0.1")
    case.receivers.append(r2)
    closed_link = r2.start()
    r2.close()
    st = case.cmd("start", link=closed_link)
    time.sleep(0.2)
    st = case.cmd("state")
    case.check("closed receiver never opens HealthKit query", st["health"]["query_calls"] == 1)
    case.cmd("stop")


def receiver_disconnect_during_handshake(case):
    """Receiver drops before OK, sends wrong reply, or closes right with OK."""
    for mode in ("drop_before_ok", "bad_reply", "ok_then_close"):
        bad = BadServer(mode)
        try:
            case.cmd("start", link=bad.pairing)
            bad.accepted.wait(3)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                st = case.cmd("state")
                if not st["active"]:
                    break
                time.sleep(0.03)
            case.check(f"{mode}: phone stops cleanly", not st["active"])
            if mode == "ok_then_close":
                case.check(f"{mode}: any opened query is stopped and nothing sent",
                           st["sent"] == 0 and all(q["stopped"] for q in st["health"]["queries"]))
            else:
                case.check(f"{mode}: HealthKit query never opened", st["health"]["query_calls"] == 0)
        finally:
            bad.close()


def short_outage_desk(case):
    """Network drops for < 20 s while desk batches arrive, then recovers."""
    receiver, link, qid = case.mac(link=True)
    time.sleep(0.05)
    link.set(False)
    stamps = []
    t0 = time.monotonic()
    while time.monotonic() - t0 < 14.0:
        d = case.cmd("deliver", query_id=qid, samples=[watch_sample(offset=-0.01, bpm=74)])
        stamps.append((utc(d["utcs"][0]), 74.0))
        time.sleep(2.5)
        case.cmd("tick")
    link.set(True)
    rows = settle(receiver, 1.0)
    case.notes = {"recovered_readings": f"{len(rows)} of {len(stamps)}"}
    case.check("all short-outage desk readings arrive intact", rows == stamps)
    case.check("desk session stays active after short outage", case.cmd("tick")["active"])


def long_outage_desk(case):
    """Network stays down past 20 s timeout; phone stops, drops buffered readings, and stops query."""
    receiver, link, qid = case.mac(link=True)
    time.sleep(0.05)
    link.set(False)
    t0 = time.monotonic()
    while time.monotonic() - t0 < 35.0:
        st = case.cmd("tick")
        if not st["active"]:
            break
        case.cmd("deliver", query_id=qid, samples=[watch_sample(offset=-0.01, bpm=75)])
        time.sleep(2.5)
    case.notes = {"stopped_after_seconds": round(time.monotonic() - t0, 1)}
    st = case.cmd("state")
    case.check("phone timed out and stopped", not st["active"])
    case.check("HealthKit query stopped on timeout", st["health"]["queries"][-1]["stopped"])
    case.cmd("deliver", query_id=qid, samples=[watch_sample(offset=0, bpm=96)])
    link.set(True)
    link.done.wait(10)
    case.check("Mac receives nothing after long outage", settle(receiver, 0.4) == [])


def post_timeout_batch_before_tick(case):
    """Asymmetric PONG loss: >20 s without Mac reply, then HealthKit batch arrives BEFORE tick()."""
    receiver, link, qid = case.mac(link=True)
    time.sleep(0.05)
    # Drop Mac->Phone replies (PONG) while keeping Phone->Mac open so Mac's 20 s timeout stays alive.
    link.set_drop_to_phone(True)
    t0 = time.monotonic()
    # Keep ticking at 4, 8, 12, 16 s (all < 20 s, so phone sends PING keeping Mac alive, never gets PONG).
    for _ in range(4):
        time.sleep(4.0)
        st = case.cmd("tick")
        case.check("still active before 20 s timeout", st["active"])
    # Wait past 20.5 s since lastResponse WITHOUT calling tick()!
    remaining = 20.6 - (time.monotonic() - t0)
    if remaining > 0:
        time.sleep(remaining)
    # Now deliver a delayed HealthKit batch BEFORE tick() fires!
    st = case.cmd("deliver", query_id=qid, samples=[watch_sample(offset=-0.01, bpm=84)])
    rows = settle(receiver, 0.5)
    case.notes = {"elapsed_s": round(time.monotonic() - t0, 1), "leaked_readings": len(rows),
                  "phone_active": st["active"], "phone_sent": st["sent"]}
    case.check("post-timeout batch stops desk session", not st["active"])
    case.check("post-timeout batch is not counted or forwarded", st["sent"] == 0 and rows == [])


def cross_mode_isolation(case):
    """Switch workout -> desk -> workout and verify neither mode leaks into the other."""
    # Workout first (activates PhoneBridge)
    r_walk1 = case.mac(workout=True)
    case.check("workout begin accepted", case.cmd("workout_packet", walk="W1", kind="begin", age=0)["reply"] == 1)
    case.cmd("stop")

    # Switch to desk mode; Watch workout packets must be refused
    r_desk, q_desk = case.mac()
    r1 = case.cmd("workout_packet", walk="W2", kind="begin", age=0)["reply"]
    r2 = case.cmd("workout_packet", walk="W2", kind="sample", age=0, bpm=99.0)["reply"]
    r3 = case.cmd("workout_packet", walk="W1", kind="end", age=0)["reply"]
    case.check("Watch workout packets refused during desk session", [r1, r2, r3] == [0, 0, 0])
    time.sleep(0.04)
    d = case.cmd("deliver", query_id=q_desk, samples=[watch_sample(offset=-0.01, bpm=68)])
    case.check("desk Mac receives only desk reading", settle(r_desk) == [(utc(d["utcs"][0]), 68.0)])
    case.cmd("stop")

    # Switch back to workout mode; stale desk HealthKit arrivals/errors must not leak or stop walk
    r_walk2 = case.mac(workout=True)
    case.check("second workout begins", case.cmd("workout_packet", walk="W3", kind="begin", age=0)["reply"] == 1)
    case.cmd("deliver", query_id=q_desk, samples=[watch_sample(offset=-0.005, bpm=185)])
    case.cmd("fail_query", query_id=q_desk)
    case.check("workout stays active after stale desk query error", case.cmd("state")["active"])
    case.check("workout sample accepted", case.cmd("workout_packet", walk="W3", kind="sample", age=0, bpm=112.0)["reply"] == 1)
    case.check("workout Mac receives only workout reading",
               [bpm for _, bpm in settle(r_walk2)] == [112.0])
    case.check("first walk Mac still empty", settle(r_walk1, 0.15) == [])


def session_deadline_expiry(case):
    """Short-deadline (2.0 s) build: verify expiry via batch arrival AND via tick()."""
    # Path 1: HealthKit batch arrives at t >= deadline
    r1, q1 = case.mac()
    time.sleep(2.15)
    st = case.cmd("deliver", query_id=q1, samples=[watch_sample(offset=-1.0, bpm=79)])
    case.check("batch after deadline stops session",
               not st["active"] and "ended" in st["status"].lower())
    case.check("batch after deadline forwards nothing", st["sent"] == 0 and settle(r1, 0.25) == [])

    # Path 2: tick() expires idle session at t >= deadline, late batch dropped
    r2, q2 = case.mac()
    time.sleep(2.15)
    st = case.cmd("tick")
    case.check("tick after deadline stops session", not st["active"] and "ended" in st["status"].lower())
    case.check("HealthKit query stopped on deadline", st["health"]["queries"][-1]["stopped"])
    st = case.cmd("deliver", query_id=q2, samples=[watch_sample(offset=-1.0, bpm=80)])
    case.check("late batch after tick deadline forwards nothing", st["sent"] == 0 and settle(r2, 0.25) == [])


def randomized_desk_stress(case):
    """20 deterministic randomized desk sessions: auth delays, early stops, stale arrivals, Mac closes."""
    rng = random.Random(20261229)
    history = []  # list of (receiver, expected_rows, query_id_or_None)
    pending_auths = []
    sent_total = 0

    for step in range(20):
        hold = rng.random() < 0.4
        case.cmd("auth_mode", hold=hold)
        r = Receiver("127.0.0.1")
        case.receivers.append(r)
        link = r.start()
        expected = []
        qid = None

        mode = rng.choice(["normal", "normal", "immediate_stop", "stop_during_auth", "mac_close"])
        if mode == "immediate_stop":
            case.cmd("start_and_stop", link=link, reason="Stopped")
        elif mode == "stop_during_auth" and hold:
            st = case.cmd("start", link=link)
            if st["health"]["pending_auths"]:
                pending_auths.append(st["health"]["pending_auths"][-1])
            case.cmd("stop", reason="Stopped")
        else:
            if hold:
                st = case.cmd("start", link=link)
                aid = st["health"]["pending_auths"][-1]
                case.cmd("auth_resolve", id=aid, ok=True)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    st = case.cmd("state")
                    if st["status"].startswith("Connected") and st["health"]["queries"]:
                        break
                    time.sleep(0.01)
            else:
                st = case.cmd("pair", link=link)
            case.check(f"step {step}: connected", st["status"].startswith("Connected"))
            qid = st["health"]["queries"][-1]["id"]
            time.sleep(0.03)
            # Mix valid and invalid samples
            bpm = float(60 + (step % 40))
            d = case.cmd("deliver", query_id=qid, samples=[
                watch_sample(offset=-0.005, bpm=bpm),
                watch_sample(offset=-0.004, bpm=bpm, manual=True),
                watch_sample(offset=-10.0, bpm=bpm),
                watch_sample(offset=5.0, bpm=bpm),
                watch_sample(offset=-0.003, bpm=bpm, product="iPhone15,2"),
            ])
            expected.append((utc(d["utcs"][0]), bpm))
            sent_total += 1

            # Inject stale callbacks on previous sessions while this session is active
            for _, _, old_q in history[-3:]:
                if old_q is not None:
                    case.cmd("deliver", query_id=old_q, samples=[watch_sample(offset=-0.002, bpm=199)])
                    if rng.random() < 0.3:
                        case.cmd("fail_query" if rng.random() < 0.5 else "finish_query", query_id=old_q)

            # Resolve any stale pending auth from an earlier stopped session
            if pending_auths and rng.random() < 0.5:
                aid = pending_auths.pop(0)
                case.cmd("auth_resolve", id=aid, ok=(rng.random() < 0.5))

            if mode == "mac_close":
                settle(r, 0.15)  # wait for expected reading before Mac closes
                r.close()
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline and case.cmd("state")["active"]:
                    time.sleep(0.02)
                case.cmd("deliver", query_id=qid, samples=[watch_sample(offset=0, bpm=177)])
                expected = []  # Receiver.close() clears its own queue
            else:
                case.cmd("deliver_and_stop", query_id=qid,
                         samples=[watch_sample(offset=-0.001, bpm=188)],
                         reason="Stopped")

        history.append((r, expected, qid))

    # Flush any remaining stale pending auths
    for aid in pending_auths:
        case.cmd("auth_resolve", id=aid, ok=True)

    st = case.cmd("state")
    case.notes = {"sessions": 20, "expected_readings": sent_total,
                  "auth_cancelled_entries": st["health"]["auth_cancelled_entries"],
                  "query_cancelled_entries": st["health"]["query_cancelled_entries"]}
    case.check("no auth or query started after cancellation",
               st["health"]["auth_cancelled_entries"] == 0 and st["health"]["query_cancelled_entries"] == 0)
    for idx, (r, expected, _) in enumerate(history):
        rows = settle(r, 0.2)
        case.check(f"step {idx}: Mac received exact expected rows", rows == expected)


CASES = {
    "undisturbed filtering and delayed in-session arrivals": undisturbed_filtering,
    "delayed auth callback after stop": delayed_auth_after_stop,
    "delayed auth callback across rapid restart": delayed_auth_rapid_restart,
    "rapid start and stop before auth runs": rapid_start_stop_before_auth,
    "rapid stop on OK before query runs": rapid_stop_before_query,
    "queued arrivals after consent withdrawal": queued_arrivals_after_consent_withdrawal,
    "stop while Mac link is stalled": stop_while_link_stalled,
    "rapid stop and restart across 5 sessions": rapid_stop_restart_streaming,
    "idle receiver keepalive and late arrival": idle_receiver_keepalive_and_late_arrival,
    "disconnected receiver clean close": disconnected_receiver_clean_close,
    "receiver disconnect during handshake": receiver_disconnect_during_handshake,
    "short outage in desk mode": short_outage_desk,
    "long outage in desk mode": long_outage_desk,
    "post-timeout batch before tick": post_timeout_batch_before_tick,
    "cross-mode workout and desk isolation": cross_mode_isolation,
    "randomized 20-session desk stress": randomized_desk_stress,
}

# Seeded broken Relay.swift variants (each breaks one desk rule and targets the case that must catch it).
SEEDED = {
    "runs auth after immediate stop": (
        "rapid start and stop before auth runs",
        "guard !Task.isCancelled else { return }\n            let store = HKHealthStore()",
        "let store = HKHealthStore()",
    ),
    "starts query after immediate stop": (
        "rapid stop on OK before query runs",
        "guard !Task.isCancelled, connection === client else { return }\n            do {",
        "do {",
    ),
    "forwards readings past 20 s heartbeat timeout": (
        "post-timeout batch before tick",
        "guard web != nil || now.timeIntervalSince(lastResponse) < 20 else {\n                        stop(\"Connection timed out. Pair again.\"); return\n                    }",
        "",
    ),
    "forwards queued batch after stop": (
        "queued arrivals after consent withdrawal",
        "guard !Task.isCancelled, connection === client else { return }\n                    let now = Date()",
        "let now = Date()",
    ),
    "forwards pre-start samples": (
        "undisturbed filtering and delayed in-session arrivals",
        "guard reading.start >= start, reading.start <= now,",
        "guard reading.start <= now,",
    ),
    "forwards future samples": (
        "undisturbed filtering and delayed in-session arrivals",
        "guard reading.start >= start, reading.start <= now,",
        "guard reading.start >= start,",
    ),
    "forwards readings after deadline": (
        "session deadline expiry",
        'guard now < deadline else { stop("15-minute session ended."); return }',
        "",
    ),
    "uses cancel instead of forceCancel": (
        "stop while Mac link is stalled",
        "connection?.forceCancel()",
        "connection?.cancel()",
    ),
    "lets stale stream error stop a newer session": (
        "rapid stop and restart across 5 sessions",
        'if !Task.isCancelled, connection === client { stop("Health stream unavailable.") }',
        'stop("Health stream unavailable.")',
    ),
}


def run_case(binary, name, fn):
    case = Case(binary)
    try:
        fn(case)
    finally:
        case.close()
    return name, case


def run_seeded(source, work, mod, label, spec):
    target_case, old, new = spec
    safe = label.replace(" ", "-")
    try:
        if target_case == "session deadline expiry":
            patch = lambda text: swap(swap(text, old, new), "addingTimeInterval(900)", "addingTimeInterval(2)")
            fn = session_deadline_expiry
        else:
            patch = lambda text: swap(text, old, new)
            fn = CASES[target_case]
        binary = build_desk(source, work, mod, name="seed-" + safe, relay_patch=patch)
    except Exception as exc:
        return label, f"patch/build failed: {exc}", 0
    _, case = run_case(binary, target_case, fn)
    return label, None, len(case.failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=pathlib.Path, default=HERE.parent, help="directory with Swift sources")
    parser.add_argument("--only", default="", help="run only cases whose name contains this")
    parser.add_argument("--no-seeded", action="store_true", help="skip seeded broken Relay checks")
    options = parser.parse_args()
    failed = 0

    def report(bad, text, notes=None):
        nonlocal failed
        failed += bool(bad)
        print(f"{'FAIL' if bad else 'ok':4} {text}{f'  {notes}' if notes else ''}", flush=True)

    with tempfile.TemporaryDirectory() as directory, concurrent.futures.ThreadPoolExecutor(8) as pool:
        work = pathlib.Path(directory)
        mod = build_fake_hk(work)
        desk_bin = pool.submit(build_desk, options.source, work, mod, "desk")
        short_bin = pool.submit(
            build_desk, options.source, work, mod, "desk-short",
            lambda text: swap(text, "addingTimeInterval(900)", "addingTimeInterval(2)"),
        )
        desk_bin = desk_bin.result()
        short_bin = short_bin.result()

        futures = [pool.submit(run_case, desk_bin, name, fn)
                   for name, fn in CASES.items() if options.only in name]
        if options.only in "session deadline expiry":
            futures.append(pool.submit(run_case, short_bin, "session deadline expiry", session_deadline_expiry))

        seeded_futures = []
        if not options.only and not options.no_seeded and options.source.resolve() == HERE.parent.resolve():
            seeded_futures = [pool.submit(run_seeded, options.source, work, mod, label, spec)
                              for label, spec in SEEDED.items()]

        for fut in concurrent.futures.as_completed(futures):
            name, case = fut.result()
            report(case.failures, "desk: " + name, case.notes)
            for failure in case.failures:
                print("       not met: " + failure)

        for fut in concurrent.futures.as_completed(seeded_futures):
            label, err, caught = fut.result()
            if err:
                report(True, f"seeded: {label}", err)
            else:
                report(not caught, f"seeded: Relay that {label} is caught", f"{caught} check(s) failed")

    sys.exit(f"{failed} failed" if failed else None)


if __name__ == "__main__":
    main()
