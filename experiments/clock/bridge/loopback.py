"""Carry timed messages through the Swift codec and the app's own pinned TLS to this process.

The Swift binary plays Watch and phone. Its radio is modelled, because Watch Connectivity needs
real devices. The certificate, pin and token are made and checked by the unchanged code in
watch_relay.py and Pairing.swift. Every side reads one kernel clock, so each true time is known.
"""
import hmac
import json
import pathlib
import secrets
import socket
import subprocess
import sys
import time

from bridge import bounds, wire

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "watch_reference"))


def session(binary, up, down, lead, step):
    """Relay twelve readings with these radio delays each way, a Watch clock `lead` seconds ahead
    and a jump of `step` seconds while reading 7 waits to be sent.

    Return the collected evidence, {id: true time on this Mac's session clock} and every line.
    """
    import watch_relay  # needs the cryptography package

    context, pin = watch_relay._context()
    token, mac = secrets.token_hex(16), secrets.token_hex(8)
    zero = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)

    def elapsed():
        return (time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - zero) // 1000

    bridge, lines = bounds.Bridge(mac), []
    with socket.create_server(("127.0.0.1", 0)) as listener:
        listener.settimeout(10)
        phone = subprocess.Popen([str(binary), "session", *map(str, (up, down, lead, step))],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            phone.stdin.write(f"watchref://127.0.0.1:{listener.getsockname()[1]}/{pin}/{token}\n")
            phone.stdin.flush()
            raw, _ = listener.accept()
            raw.settimeout(10)
            with context.wrap_socket(raw, server_side=True) as link, link.makefile("rb") as stream:
                if not hmac.compare_digest(stream.readline(64), f"{token}\n".encode()):
                    raise RuntimeError("wrong token")
                link.sendall(b"OK\n")
                try:
                    while True:
                        line = stream.readline(wire.LIMIT + 1)
                        received = elapsed()  # before anything else
                        if not line.endswith(b"\n"):
                            break
                        bridge.receive(line[:-1], received)
                        lines.append(line[:-1])
                        reply = wire.encode("mac_reply", {"v": 1, "mac": mac, "sent_us": elapsed()})
                        link.sendall(reply + b"\n")
                except OSError:  # the phone process leaves without closing TLS
                    pass
            output, _ = phone.communicate(timeout=10)
        finally:
            phone.kill()
    return bridge, {reading: (at - zero) * 1e-9 for reading, at in json.loads(output)}, lines
