"""Synthetic injected-transport and loopback retry/refusal test suite. Run on macOS from watch_reference.

Exercises the actual shared Swift Relay and Pairing code against injected transport failures
(zero real network probes) and loopback TLS against the real Python Receiver.
Verifies:
- Fast refusal (< 0.5 s vs baseline 20-25 s delay)
- Distinction across expired, reused, refused, unreachable, and transient links
- Bounded cancellation (connectTimeout + explicit stop + stale timer isolation)
- Clear user instructions to regenerate a fresh pairing link on Mac
- Zero private link disclosure in status or retained Relay memory
- Zero automatic sharing after failure, reuse, timeout, or cancellation
- Seeded broken Relay.swift mutations are all caught
"""
import argparse
import concurrent.futures
import json
import pathlib
import platform
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from watch_relay import Receiver, _context  # noqa: E402

PHONE = ("Reference", "HealthReader", "Relay", "WorkoutWire", "PhoneBridge")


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


def build_retry(source, work, mod, name="retry", relay_patch=None):
    folder = work / name
    folder.mkdir(exist_ok=True)
    pairing = swap((source / "Pairing.swift").read_text(), "octets[0] == 10 ||",
                   'host == "127.0.0.1" || octets[0] == 10 ||')
    (folder / "Pairing.swift").write_text(pairing)
    relay_path = source / "Relay.swift"
    if relay_patch is not None:
        relay_path = folder / "Relay.swift"
        relay_path.write_text(relay_patch((source / "Relay.swift").read_text()))
    phone = [n for n in (*PHONE, "WebRelay") if n != "Relay" and (source / f"{n}.swift").is_file()]
    sources = [*(source / f"{n}.swift" for n in phone),
               relay_path, folder / "Pairing.swift", HERE / "Retry/main.swift"]
    output = folder / "retry"
    subprocess.run([
        "swiftc", "-swift-version", "5", "-suppress-warnings",
        *map(str, sources),
        "-I", str(mod), "-L", str(mod), "-lHealthKit",
        "-Xlinker", "-rpath", "-Xlinker", str(mod),
        *sdk_flags(),
        "-o", str(output),
    ], check=True)
    return output


def synthetic_link(tag="1", host="192.168.42.17", port=54321):
    # Purely synthetic RFC 1918 link used with injected FakeTransport (never opens a socket).
    hex_digit = format(int(tag) % 16, "x")
    pin = f"{hex_digit * 60}{int(tag):04x}"
    token = f"{hex_digit * 28}{int(tag):04x}"
    return f"watchref://{host}:{port}/{pin}/{token}"


def link_secrets(link):
    url = urllib.parse.urlsplit(link.strip())
    parts = [p for p in url.path.split("/") if p]
    needles = ["watchref://"]
    if url.hostname:
        needles.append(url.hostname)
    if url.port:
        needles.append(str(url.port))
    for part in parts:
        needles.append(part)
        if len(part) >= 12:
            needles.append(part[:12])
            needles.append(part[-12:])
    return needles


def check_clear_regenerate(case, label, status):
    low = status.lower()
    ok = ("fresh" in low and "link" in low and "mac" in low)
    case.check(f"{label}: instructs user to generate a fresh link on Mac ({status!r})", ok)


def check_no_disclosure(case, label, status, link):
    leaked = [n for n in link_secrets(link) if n in status]
    case.check(f"{label}: status discloses no private link secrets ({leaked})", not leaked)


class BadTLSServer:
    """Loopback TLS server for drop_before_ok, bad_reply, and wrong_pin tests."""

    def __init__(self, mode):
        self.mode = mode
        context, pin = _context()
        self.token = "c" * 32
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(5)
        port = self.listener.getsockname()[1]
        used_pin = ("0" * 64) if mode == "wrong_pin" else pin
        self.pairing = f"watchref://127.0.0.1:{port}/{used_pin}/{self.token}"
        self.accepted = False
        import threading
        self.done = threading.Event()
        threading.Thread(target=self.run, args=(context,), daemon=True).start()

    def run(self, context):
        try:
            with self.listener:
                raw, _ = self.listener.accept()
                self.accepted = True
                with raw, context.wrap_socket(raw, server_side=True) as client:
                    client.settimeout(4)
                    _ = client.recv(64)
                    if self.mode == "drop_before_ok":
                        return
                    if self.mode == "bad_reply":
                        client.sendall(b"NO\n")
                        return
        except OSError:
            pass
        finally:
            self.done.set()

    def close(self):
        try:
            self.listener.close()
        except OSError:
            pass


class Case:
    def __init__(self, binary, mode="injected", connect_timeout=0.35):
        self.process = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True)
        self.receivers = []
        self.failures = []
        self.notes = {}
        self.cmd("init", mode=mode, connect_timeout=connect_timeout)

    def cmd(self, op, **kwargs):
        self.process.stdin.write(json.dumps({"op": op, **kwargs}) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"Retry harness exited unexpectedly on {op}")
        return json.loads(line)

    def check(self, claim, passed):
        if not passed:
            self.failures.append(claim)

    def close(self):
        self.process.kill()
        self.process.communicate()
        for r in self.receivers:
            r.close()


# --- 1. Injected transport failure cases (zero real network probes) ---

def injected_refused_links(case):
    """Injected .waiting and .failed ECONNREFUSED fail immediately in both desk and workout modes."""
    for idx, (state_kind, workout) in enumerate([
        ("waiting", False), ("failed", False), ("waiting", True), ("failed", True)
    ], start=1):
        link = synthetic_link(idx)
        st = case.cmd("start", link=link, workout=workout)
        tid = st["transport_count"]
        t0 = time.monotonic()
        st = case.cmd("emit_state", id=tid, state=state_kind, error="ECONNREFUSED")
        elapsed = time.monotonic() - t0
        label = f"refused-{state_kind}-{'walk' if workout else 'desk'}"
        case.check(f"{label}: stops immediately (< 0.25 s)", not st["active"] and elapsed < 0.25)
        case.check(f"{label}: classified as refused", st["last_failure"] == "refused")
        case.check(f"{label}: status mentions refused", "refused" in st["status"].lower())
        check_clear_regenerate(case, label, st["status"])
        check_no_disclosure(case, label, st["status"], link)
        case.check(f"{label}: forceCancel called once", st["transports"][tid - 1]["force_cancel_count"] == 1)
        case.check(f"{label}: no HealthKit query opened", st["health"]["query_calls"] == 0)

        # Late .ready after refusal must NOT resume or auto-share
        st = case.cmd("emit_state", id=tid, state="ready")
        case.check(f"{label}: late .ready ignored (no auto-sharing)",
                   not st["active"] and st["transports"][tid - 1]["sent_count"] == 0
                   and st["health"]["query_calls"] == 0)
        if workout:
            wp = case.cmd("workout_packet", walk=f"W{idx}", kind="begin", age=0)
            case.check(f"{label}: workout packet refused after refusal", wp["reply"] == 0)
    case.notes = {"variants": 4}


def injected_unreachable_links(case):
    """Injected unreachable POSIX and DNS errors fail fast with unreachable guidance."""
    codes = ["EHOSTUNREACH", "ENETUNREACH", "EHOSTDOWN", "ENETDOWN",
             "EADDRNOTAVAIL", "EPERM", "EACCES", "dns"]
    for idx, code in enumerate(codes, start=1):
        for state_kind in ("waiting", "failed"):
            link = synthetic_link(idx * 10 + (1 if state_kind == "waiting" else 2))
            st = case.cmd("start", link=link, workout=(idx % 2 == 0))
            tid = st["transport_count"]
            t0 = time.monotonic()
            st = case.cmd("emit_state", id=tid, state=state_kind, error=code)
            elapsed = time.monotonic() - t0
            label = f"unreachable-{state_kind}-{code}"
            case.check(f"{label}: stops immediately (< 0.25 s)", not st["active"] and elapsed < 0.25)
            case.check(f"{label}: classified as unreachable", st["last_failure"] == "unreachable")
            case.check(f"{label}: mentions unreachable and Wi-Fi/Local Network",
                       "unreachable" in st["status"].lower() and "local network" in st["status"].lower())
            check_clear_regenerate(case, label, st["status"])
            check_no_disclosure(case, label, st["status"], link)
            case.check(f"{label}: forceCancel called", st["transports"][tid - 1]["force_cancel_count"] == 1)
            case.check(f"{label}: no HealthKit query opened", st["health"]["query_calls"] == 0)
            # Late .ready ignored
            st = case.cmd("emit_state", id=tid, state="ready")
            case.check(f"{label}: late .ready ignored", not st["active"] and st["transports"][tid - 1]["sent_count"] == 0)
    case.notes = {"unreachable_codes_tested": len(codes) * 2}


def injected_expired_links(case):
    """Expired/rejected handshake (EOF, bad reply, reset/EPIPE on token send, TLS pin mismatch)."""
    # 1. EOF before OK\n (e.g. Mac 120 s listener expired mid-handshake or rejected token)
    l1 = synthetic_link(31)
    st = case.cmd("start", link=l1, workout=False)
    tid = st["transport_count"]
    case.cmd("emit_state", id=tid, state="ready")
    st = case.cmd("deliver_receive", id=tid, text=None, ended=True)
    case.check("expired-eof: stops immediately", not st["active"] and st["last_failure"] == "expired")
    case.check("expired-eof: mentions expired", "expired" in st["status"].lower())
    check_clear_regenerate(case, "expired-eof", st["status"])
    check_no_disclosure(case, "expired-eof", st["status"], l1)
    case.check("expired-eof: no HealthKit query", st["health"]["query_calls"] == 0)

    # 2. Unexpected reply before OK\n
    l2 = synthetic_link(32)
    st = case.cmd("start", link=l2, workout=True)
    tid = st["transport_count"]
    case.cmd("emit_state", id=tid, state="ready")
    st = case.cmd("deliver_receive", id=tid, text="NO\n", ended=False)
    case.check("expired-bad-reply: stops immediately", not st["active"] and st["last_failure"] == "expired")
    check_clear_regenerate(case, "expired-bad-reply", st["status"])
    check_no_disclosure(case, "expired-bad-reply", st["status"], l2)

    # 3. ECONNRESET and EPIPE when sending bearer token before OK\n
    for idx, err in enumerate(("ECONNRESET", "EPIPE"), start=33):
        lk = synthetic_link(idx)
        case.cmd("hold_sends", hold=True)
        st = case.cmd("start", link=lk, workout=False)
        tid = st["transport_count"]
        case.cmd("emit_state", id=tid, state="ready")
        st = case.cmd("complete_send", id=tid, error=err)
        case.check(f"expired-send-{err}: stops as expired", not st["active"] and st["last_failure"] == "expired")
        check_clear_regenerate(case, f"expired-send-{err}", st["status"])
        check_no_disclosure(case, f"expired-send-{err}", st["status"], lk)
        # Late OK\n after failure must NOT start sharing
        st = case.cmd("deliver_receive", id=tid, text="OK\n", ended=False)
        case.check(f"expired-send-{err}: late OK ignored", not st["active"] and st["health"]["query_calls"] == 0)

    # 4. TLS certificate pin mismatch (.waiting(.tls) and .failed(.tls))
    for idx, sk in enumerate(("waiting", "failed"), start=35):
        lk = synthetic_link(idx)
        st = case.cmd("start", link=lk, workout=False)
        tid = st["transport_count"]
        st = case.cmd("emit_state", id=tid, state=sk, error="tls")
        case.check(f"expired-tls-{sk}: stops as expired", not st["active"] and st["last_failure"] == "expired")
        case.check(f"expired-tls-{sk}: mentions certificate", "certificate" in st["status"].lower())
        check_clear_regenerate(case, f"expired-tls-{sk}", st["status"])
        check_no_disclosure(case, f"expired-tls-{sk}", st["status"], lk)
        case.check(f"expired-tls-{sk}: token never sent", st["transports"][tid - 1]["sent_count"] == 0)


def injected_reused_links(case):
    """Re-pasting a previously authenticated link is rejected locally with 0 sockets and 0 secret retention."""
    l1 = synthetic_link(41, host="10.20.30.40", port=51234)
    st = case.cmd("start", link=l1, workout=False)
    tid1 = st["transport_count"]
    case.cmd("emit_state", id=tid1, state="ready")
    st = case.cmd("deliver_receive", id=tid1, text="OK\n", ended=False)
    case.check("first pairing succeeds", st["active"] and st["status"].startswith("Connected"))
    auth_after_first = st["health"]["auth_calls"]
    queries_after_first = st["health"]["query_calls"]
    case.cmd("stop")

    # Re-paste exact same link (with surrounding whitespace) in desk mode AND workout mode
    for mode_name, workout in (("desk", False), ("workout", True)):
        st = case.cmd("start", link=f"  {l1}\n", workout=workout)
        case.check(f"reused-{mode_name}: rejected immediately",
                   not st["active"] and st["last_failure"] == "reused")
        case.check(f"reused-{mode_name}: mentions already used", "already used" in st["status"].lower())
        check_clear_regenerate(case, f"reused-{mode_name}", st["status"])
        check_no_disclosure(case, f"reused-{mode_name}", st["status"], l1)
        case.check(f"reused-{mode_name}: opened 0 new transports", st["transport_count"] == tid1)
        case.check(f"reused-{mode_name}: triggered 0 new HealthKit auth/queries",
                   st["health"]["auth_calls"] == auth_after_first
                   and st["health"]["query_calls"] == queries_after_first)

    # Verify Relay holds NO raw host/port/pin/token in memory (only SHA-256 digest)
    sec = case.cmd("check_secrets", needles=link_secrets(l1))
    case.check(f"Relay retains no raw link secret in memory ({sec['leaked']})", sec["leaked"] == [])

    # Fresh link immediately afterward works cleanly
    l2 = synthetic_link(42, host="10.20.30.40", port=51235)
    st = case.cmd("start", link=l2, workout=True)
    tid2 = st["transport_count"]
    case.check("fresh link opens new transport", tid2 == tid1 + 1)
    case.cmd("emit_state", id=tid2, state="ready")
    st = case.cmd("deliver_receive", id=tid2, text="OK\n", ended=False)
    case.check("fresh link connects cleanly", st["active"] and st["status"].startswith("Mac connected"))


def injected_transient_recovery_and_timeout(case):
    """Transient .waiting recovers within bounded timeout, or cancels cleanly at connectTimeout."""
    # 1. Transient recovery across multiple transient POSIX codes + duplicate .ready guard
    for idx, code in enumerate(("EAGAIN", "ECONNABORTED", "ENOBUFS", "ETIMEDOUT"), start=51):
        lk = synthetic_link(idx)
        st = case.cmd("start", link=lk, workout=(idx % 2 == 0))
        tid = st["transport_count"]
        q_before = st["health"]["query_calls"]
        st = case.cmd("emit_state", id=tid, state="waiting", error=code)
        case.check(f"transient-recover-{code}: stays active waiting briefly",
                   st["active"] and "temporary" in st["status"].lower())
        case.check(f"transient-recover-{code}: does not open HealthKit query while waiting",
                   st["health"]["query_calls"] == q_before)
        case.check(f"transient-recover-{code}: not forceCancelled while waiting",
                   st["transports"][tid - 1]["force_cancel_count"] == 0)
        # Recovers to .ready before connectTimeout (0.35 s)
        st = case.cmd("emit_state", id=tid, state="ready")
        # Duplicate .ready must NOT resend token
        st = case.cmd("emit_state", id=tid, state="ready")
        case.check(f"transient-recover-{code}: token sent exactly once",
                   st["transports"][tid - 1]["sent_count"] == 1)
        st = case.cmd("deliver_receive", id=tid, text="OK\n", ended=False)
        case.check(f"transient-recover-{code}: authenticates cleanly",
                   st["active"] and st["last_failure"] is None
                   and (st["status"].startswith("Connected") or st["status"].startswith("Mac connected")))
        # Ensure connectTask was cancelled so session stays alive past connectTimeout!
        st = case.cmd("sleep", ms=450)
        case.check(f"transient-recover-{code}: stays connected past connectTimeout", st["active"])
        # Once connected, a brief .waiting(.posix) must not drop the active session
        st = case.cmd("emit_state", id=tid, state="waiting", error="EAGAIN")
        case.check(f"transient-recover-{code}: active session survives post-connect transient waiting",
                   st["active"])
        case.cmd("stop")

    # 2. Persistent transient .waiting -> bounded cancellation at connectTimeout (0.35 s)
    lk_to = synthetic_link(60)
    st = case.cmd("start", link=lk_to, workout=False)
    tid = st["transport_count"]
    t0 = time.monotonic()
    st = case.cmd("emit_state", id=tid, state="waiting", error="EAGAIN")
    case.check("transient-timeout: enters waiting state", st["active"])
    while st["active"] and time.monotonic() - t0 < 2.0:
        st = case.cmd("sleep", ms=40)
    elapsed = time.monotonic() - t0
    case.check(f"transient-timeout: bounded cancellation near 0.35 s (got {elapsed:.2f} s)",
               not st["active"] and 0.20 <= elapsed < 1.2)
    case.check("transient-timeout: classified as transient", st["last_failure"] == "transient")
    case.check("transient-timeout: forceCancel called", st["transports"][tid - 1]["force_cancel_count"] == 1)
    check_clear_regenerate(case, "transient-timeout", st["status"])
    check_no_disclosure(case, "transient-timeout", st["status"], lk_to)
    # Late .ready after bounded cancellation must NOT start sharing
    q_after = st["health"]["query_calls"]
    st = case.cmd("emit_state", id=tid, state="ready")
    case.check("transient-timeout: late .ready after timeout ignored",
               not st["active"] and st["transports"][tid - 1]["sent_count"] == 0
               and st["health"]["query_calls"] == q_after)

    # 3. Silent stalled .preparing -> bounded cancellation at connectTimeout
    lk_stall = synthetic_link(61)
    t0 = time.monotonic()
    st = case.cmd("start", link=lk_stall, workout=False)
    tid = st["transport_count"]
    case.cmd("emit_state", id=tid, state="preparing")
    while st["active"] and time.monotonic() - t0 < 2.0:
        st = case.cmd("sleep", ms=40)
    elapsed = time.monotonic() - t0
    case.check(f"stalled-preparing: bounded cancellation near 0.35 s (got {elapsed:.2f} s)",
               not st["active"] and 0.20 <= elapsed < 1.2)
    case.check("stalled-preparing: classified as transient", st["last_failure"] == "transient")
    case.check("stalled-preparing: forceCancel called", st["transports"][tid - 1]["force_cancel_count"] == 1)
    check_clear_regenerate(case, "stalled-preparing", st["status"])
    check_no_disclosure(case, "stalled-preparing", st["status"], lk_stall)

    # 4. Stalled after .ready (token sent, Mac never replies OK\n) -> bounded cancellation + late OK ignored
    lk_ok = synthetic_link(62)
    t0 = time.monotonic()
    st = case.cmd("start", link=lk_ok, workout=False)
    tid = st["transport_count"]
    q_before = st["health"]["query_calls"]
    case.cmd("emit_state", id=tid, state="ready")
    while st["active"] and time.monotonic() - t0 < 2.0:
        st = case.cmd("sleep", ms=40)
    case.check("stalled-awaiting-ok: bounded cancellation stops",
               not st["active"] and st["last_failure"] == "transient"
               and st["transports"][tid - 1]["force_cancel_count"] == 1)
    st = case.cmd("deliver_receive", id=tid, text="OK\n", ended=False)
    case.check("stalled-awaiting-ok: late OK after timeout ignored (no auto-sharing)",
               not st["active"] and st["health"]["query_calls"] == q_before)

    # 5. Fatal .failed(.posix(.ECONNRESET)) while connecting -> immediate transient failure
    lk_fail = synthetic_link(63)
    st = case.cmd("start", link=lk_fail, workout=True)
    tid = st["transport_count"]
    st = case.cmd("emit_state", id=tid, state="failed", error="ECONNRESET")
    case.check("transient-failed: stops immediately as transient",
               not st["active"] and st["last_failure"] == "transient")
    check_clear_regenerate(case, "transient-failed", st["status"])
    check_no_disclosure(case, "transient-failed", st["status"], lk_fail)


def injected_cancel_restart_and_privacy(case):
    """Explicit cancel during waiting, stale connectTask isolation on restart, invalid link privacy, no auto-retry."""
    # 1. User stops during transient wait; late .ready ignored; immediate restart survives old timeout
    l1 = synthetic_link(71)
    l2 = synthetic_link(72)
    st = case.cmd("start", link=l1, workout=False)
    t1 = st["transport_count"]
    case.cmd("emit_state", id=t1, state="waiting", error="EAGAIN")
    st = case.cmd("stop", reason="Stopped")
    case.check("user cancel during wait stops cleanly",
               not st["active"] and st["last_failure"] is None
               and st["transports"][t1 - 1]["force_cancel_count"] == 1)
    # Late .ready on cancelled t1 must do nothing
    st = case.cmd("emit_state", id=t1, state="ready")
    case.check("late .ready on user-cancelled transport ignored",
               not st["active"] and st["transports"][t1 - 1]["sent_count"] == 0)

    # Immediately start l2, let it connect, then wait past l1's connectTimeout (0.35 s)
    st = case.cmd("start", link=l2, workout=False)
    t2 = st["transport_count"]
    case.cmd("emit_state", id=t2, state="ready")
    st = case.cmd("deliver_receive", id=t2, text="OK\n", ended=False)
    case.check("session 2 connects after session 1 cancel", st["active"] and st["status"].startswith("Connected"))
    st = case.cmd("sleep", ms=450)
    case.check("stale connectTask from session 1 does not stop session 2", st["active"])
    case.cmd("stop")

    # 2. Invalid links never disclose pasted content and open 0 transports
    count_before = case.cmd("state")["transport_count"]
    for idx, bad in enumerate([
        "watchref://8.8.8.8:54321/" + "a" * 64 + "/" + "b" * 32,
        "watchref://192.168.1.9:0/" + "c" * 64 + "/" + "d" * 32,
        "https://secret-host.example/token-1234567890abcdef",
    ]):
        st = case.cmd("start", link=bad, workout=False)
        case.check(f"invalid-{idx}: rejected with active=False", not st["active"])
        case.check(f"invalid-{idx}: no transport opened", st["transport_count"] == count_before)
        for secret in ("8.8.8.8", "54321", "192.168.1.9", "secret-host", "token-1234567890", "a" * 12, "c" * 12):
            case.check(f"invalid-{idx}: no disclosure of {secret}", secret not in st["status"])

    # 3. No automatic background retry after failure (wait > 2 * connectTimeout)
    q_before = case.cmd("state")["health"]["query_calls"]
    l3 = synthetic_link(73)
    st = case.cmd("start", link=l3, workout=False)
    t3 = st["transport_count"]
    st = case.cmd("emit_state", id=t3, state="waiting", error="ECONNREFUSED")
    case.check("refused stops", not st["active"])
    st = case.cmd("sleep", ms=800)
    case.check("no automatic retry transport opened after refusal",
               st["transport_count"] == t3 and not st["active"]
               and st["health"]["query_calls"] == q_before)


# --- 2. Real loopback NWConnection + watch_relay.Receiver cases ---

def loopback_refused_and_reused(case):
    """Real NWConnection to closed/consumed loopback Receiver fails in < 0.5 s (fixing 20 s delay)."""
    # 1. Closed Receiver (desk and workout)
    latencies = {}
    for mode_name, workout in (("desk", False), ("workout", True)):
        r = Receiver("127.0.0.1")
        link = r.start()
        r.close()
        t0 = time.monotonic()
        st = case.cmd("start", link=link, workout=workout, wait_ms=0)
        while st["active"] and time.monotonic() - t0 < 5.0:
            time.sleep(0.02)
            st = case.cmd("state")
        elapsed = time.monotonic() - t0
        latencies[f"refused_{mode_name}_s"] = round(elapsed, 3)
        case.check(f"loopback-refused-{mode_name}: fails fast (< 1.0 s, was 20 s)",
                   not st["active"] and elapsed < 1.0)
        case.check(f"loopback-refused-{mode_name}: classified as refused", st["last_failure"] == "refused")
        check_clear_regenerate(case, f"loopback-refused-{mode_name}", st["status"])
        check_no_disclosure(case, f"loopback-refused-{mode_name}", st["status"], link)
        case.check(f"loopback-refused-{mode_name}: 0 HealthKit queries", st["health"]["query_calls"] == 0)

    # 2. Authenticate once, then reuse on SAME Relay (0 ms local reject) AND on a SECOND Relay (fast refused)
    r2 = Receiver("127.0.0.1")
    case.receivers.append(r2)
    link2 = r2.start()
    st = case.cmd("start", link=link2, workout=False, wait_ms=0)
    limit = time.monotonic() + 5.0
    while st["active"] and not st["status"].startswith("Connected") and time.monotonic() < limit:
        time.sleep(0.02)
        st = case.cmd("state")
    case.check("loopback initial pairing succeeds", st["active"] and st["status"].startswith("Connected"))
    case.cmd("stop")

    t0 = time.monotonic()
    st = case.cmd("start", link=link2, workout=False, wait_ms=0)
    elapsed = time.monotonic() - t0
    latencies["reused_same_relay_s"] = round(elapsed, 3)
    case.check("loopback-reused-same-relay: rejected instantly (< 0.2 s)",
               not st["active"] and st["last_failure"] == "reused" and elapsed < 0.2)
    check_clear_regenerate(case, "loopback-reused-same-relay", st["status"])
    check_no_disclosure(case, "loopback-reused-same-relay", st["status"], link2)

    # Second fresh Relay instance trying the already-consumed Receiver port -> fast refused (< 1.0 s)
    case.cmd("init", mode="loopback", connect_timeout=5.0)
    t0 = time.monotonic()
    st = case.cmd("start", link=link2, workout=False, wait_ms=0)
    while st["active"] and time.monotonic() - t0 < 5.0:
        time.sleep(0.02)
        st = case.cmd("state")
    elapsed = time.monotonic() - t0
    latencies["reused_fresh_relay_s"] = round(elapsed, 3)
    case.check("loopback-reused-fresh-relay: fails fast (< 1.0 s, was 20 s)",
               not st["active"] and st["last_failure"] == "refused" and elapsed < 1.0)
    check_clear_regenerate(case, "loopback-reused-fresh-relay", st["status"])
    check_no_disclosure(case, "loopback-reused-fresh-relay", st["status"], link2)
    case.notes = latencies


def loopback_expired_and_tls(case):
    """Real loopback TLS servers for drop_before_ok, bad_reply, and wrong_pin."""
    latencies = {}
    for mode in ("drop_before_ok", "bad_reply", "wrong_pin"):
        srv = BadTLSServer(mode)
        try:
            t0 = time.monotonic()
            st = case.cmd("start", link=srv.pairing, workout=False, wait_ms=0)
            while st["active"] and time.monotonic() - t0 < 5.0:
                time.sleep(0.02)
                st = case.cmd("state")
            elapsed = time.monotonic() - t0
            latencies[f"{mode}_s"] = round(elapsed, 3)
            case.check(f"loopback-{mode}: fails fast (< 1.5 s)", not st["active"] and elapsed < 1.5)
            case.check(f"loopback-{mode}: classified as expired", st["last_failure"] == "expired")
            check_clear_regenerate(case, f"loopback-{mode}", st["status"])
            check_no_disclosure(case, f"loopback-{mode}", st["status"], srv.pairing)
            case.check(f"loopback-{mode}: 0 HealthKit queries", st["health"]["query_calls"] == 0)
        finally:
            srv.close()
    case.notes = latencies


def loopback_bounded_silent_timeout(case):
    """Real loopback silent TCP server hits the default 5-second bounded connect timeout (not 20 s)."""
    with socket.create_server(("127.0.0.1", 0)) as silent:
        link = f"watchref://127.0.0.1:{silent.getsockname()[1]}/{'e' * 64}/{'f' * 32}"
        t0 = time.monotonic()
        st = case.cmd("start", link=link, workout=False, wait_ms=0)
        time.sleep(0.5)
        mid = case.cmd("state")
        case.check("loopback-silent: still Connecting at 0.5 s",
                   mid["active"] and mid["status"].startswith("Connecting"))
        while st["active"] and time.monotonic() - t0 < 10.0:
            time.sleep(0.05)
            st = case.cmd("state")
        elapsed = time.monotonic() - t0
        case.notes = {"silent_timeout_s": round(elapsed, 2)}
        case.check(f"loopback-silent: cancels cleanly near 5 s (got {elapsed:.2f} s, not 20 s)",
                   not st["active"] and 4.5 <= elapsed < 7.0)
        case.check("loopback-silent: classified as transient", st["last_failure"] == "transient")
        check_clear_regenerate(case, "loopback-silent", st["status"])
        check_no_disclosure(case, "loopback-silent", st["status"], link)
        case.check("loopback-silent: 0 HealthKit queries", st["health"]["query_calls"] == 0)


CASES = {
    "injected: refused links (waiting/failed, desk/workout)": (injected_refused_links, "injected", 0.35),
    "injected: unreachable links (all POSIX/DNS codes)": (injected_unreachable_links, "injected", 0.35),
    "injected: expired/rejected handshake and TLS mismatch": (injected_expired_links, "injected", 0.35),
    "injected: reused links and secret non-retention": (injected_reused_links, "injected", 0.35),
    "injected: transient recovery and bounded timeout": (injected_transient_recovery_and_timeout, "injected", 0.35),
    "injected: explicit cancel, restart isolation, privacy, no auto-retry": (injected_cancel_restart_and_privacy, "injected", 0.35),
    "loopback: refused and reused links (< 1 s vs 20 s)": (loopback_refused_and_reused, "loopback", 5.0),
    "loopback: expired handshake and TLS pin mismatch": (loopback_expired_and_tls, "loopback", 5.0),
    "loopback: silent server bounded 5 s cancellation": (loopback_bounded_silent_timeout, "loopback", 5.0),
}

# Seeded broken Relay.swift variants: each breaks one requirement and must be caught.
SEEDED = {
    "ignores ECONNREFUSED in waiting (reintroduces 20 s delay)": (
        "injected: refused links (waiting/failed, desk/workout)",
        "case .posix(.ECONNREFUSED):\n            return .refused",
        "case .posix(.ECONNREFUSED):\n            return .transient",
    ),
    "ignores unreachable POSIX errors in waiting": (
        "injected: unreachable links (all POSIX/DNS codes)",
        "case .posix(let code) where isUnreachable(code):\n            return .unreachable",
        "case .posix(let code) where isUnreachable(code):\n            return .transient",
    ),
    "skips local reused-link check": (
        "injected: reused links and secret non-retention",
        "if usedLinks.contains(fingerprint) {",
        "if false && usedLinks.contains(fingerprint) {",
    ),
    "misclassifies pre-OK EOF as generic disconnect": (
        "injected: expired/rejected handshake and TLS mismatch",
        "                    } else {\n                        self.fail(.expired)\n                    }",
        "                    } else {\n                        self.stop(\"Disconnected.\")\n                    }",
    ),
    "disables bounded connectTask cancellation": (
        "injected: transient recovery and bounded timeout",
        "self.fail(.transient, detail: self.sawTransientWait ? \"timeout\" : \"stalled\")",
        "break_placeholder",
    ),
    "uses cancel instead of forceCancel on refusal": (
        "injected: refused links (waiting/failed, desk/workout)",
        "connection?.forceCancel()",
        "connection?.cancel()",
    ),
    "allows late .ready after cancel (auto-sharing)": (
        "injected: refused links (waiting/failed, desk/workout)",
        "guard let self, let client, self.connection === client else { return }",
        "guard let self, let client else { return }",
    ),
    "omits regenerate-fresh-link guidance on refusal": (
        "injected: refused links (waiting/failed, desk/workout)",
        'return "Mac refused the connection. The link may have expired, already been used, or the Mac receiver stopped. Generate a fresh link on your Mac and pair again."',
        'return "Connection refused."',
    ),
    "discloses host IP in refusal status": (
        "injected: refused links (waiting/failed, desk/workout)",
        'status = "Connecting securely…"',
        'status = "Connecting securely… \\(pairing.host)"',
    ),
}


def patch_seeded(label, old, new):
    if label == "disables bounded connectTask cancellation":
        return lambda text: swap(
            text,
            'guard !Task.isCancelled, let self, let client,\n                  self.connection === client, !self.connected else { return }\n            self.fail(.transient, detail: self.sawTransientWait ? "timeout" : "stalled")',
            'return',
        )
    if label == "discloses host IP in refusal status":
        return lambda text: swap(
            text,
            'case .refused, .unreachable, .reused:\n                        self.fail(kind)',
            'case .refused, .unreachable, .reused:\n                        self.stop("Mac refused at \\(pairing.host). Generate a fresh link on your Mac.")\n                        self.lastFailure = kind',
        )
    if label == "allows late .ready after cancel (auto-sharing)":
        return lambda text: text.replace(old, new, 1)
    return lambda text: swap(text, old, new)


def run_case(binary, name, spec):
    fn, mode, timeout = spec
    case = Case(binary, mode=mode, connect_timeout=timeout)
    try:
        fn(case)
    finally:
        case.close()
    return name, case


def run_seeded(source, work, mod, label, spec):
    target_case, old, new = spec
    safe = "".join(c if c.isalnum() else "-" for c in label).strip("-")
    try:
        binary = build_retry(source, work, mod, name="seed-" + safe[:40],
                             relay_patch=patch_seeded(label, old, new))
    except Exception as exc:
        return label, f"patch/build failed: {exc}", 0
    _, case = run_case(binary, target_case, CASES[target_case])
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

    with tempfile.TemporaryDirectory(prefix="watch-retry-") as directory, concurrent.futures.ThreadPoolExecutor(8) as pool:
        work = pathlib.Path(directory)
        mod = build_fake_hk(work)
        retry_bin = build_retry(options.source, work, mod, "retry")

        futures = [pool.submit(run_case, retry_bin, name, spec)
                   for name, spec in CASES.items() if options.only in name]

        seeded_futures = []
        if not options.only and not options.no_seeded and options.source.resolve() == HERE.parent.resolve():
            seeded_futures = [pool.submit(run_seeded, options.source, work, mod, label, spec)
                              for label, spec in SEEDED.items()]

        for fut in concurrent.futures.as_completed(futures):
            name, case = fut.result()
            report(case.failures, name, case.notes)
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
