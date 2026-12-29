"""Check offline.sb with loopback, a temporary Unix socket and permission queries.

No outside address is used, so a broken rule cannot send anything while it is being tested.
"""
import ctypes
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest

RULES = Path(__file__).with_name("offline.sb").read_text(encoding="utf-8")
OUTBOUND = '(allow network-outbound (remote ip "localhost:*"))'

# Runs inside the sandbox and reports what it was allowed to do.
CHILD = """
import ctypes, json, os, socket, sys
first, second, unix, private, public = sys.argv[1:]

def allowed(action):
    try:
        action()
        return True
    except PermissionError:
        return False

def connect(family, address):
    with socket.socket(family) as s:
        s.settimeout(2)
        s.connect(address)

check = ctypes.CDLL(None).sandbox_check  # Asks for a verdict. Opens nothing.
check.argtypes = ctypes.c_int, ctypes.c_char_p, ctypes.c_int  # A service name is variadic.
service = ctypes.c_char_p(b"com.apple.dnssd.service")
print(json.dumps(dict(
    first=allowed(lambda: connect(socket.AF_INET, ("127.0.0.1", int(first)))),
    second=allowed(lambda: connect(socket.AF_INET, ("127.0.0.1", int(second)))),
    listen=allowed(lambda: socket.create_server(("127.0.0.1", 0)).close()),
    unix=allowed(lambda: connect(socket.AF_UNIX, unix)),
    names=not check(os.getpid(), b"mach-lookup", 2, service),
    camera=not check(os.getpid(), b"device-camera", 0),
    microphone=not check(os.getpid(), b"device-microphone", 0),
    private=allowed(lambda: open(private).close()),
    public=allowed(lambda: open(public).close()))))
"""


def sandboxed():
    return bool(ctypes.CDLL(None).sandbox_check(os.getpid(), None, 0))


@unittest.skipUnless(shutil.which("sandbox-exec"), "needs macOS")
class OfflineRules(unittest.TestCase):
    def setUp(self):
        if sandboxed():
            self.skipTest("already in a sandbox, which cannot start another")
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name).resolve()
        (self.root/"private").mkdir()
        for name in ("private/file", "file"):
            (self.root/name).touch()
        self.ports = [self.listen(socket.AF_INET, ("127.0.0.1", 0)).getsockname()[1] for _ in range(2)]
        self.listen(socket.AF_UNIX, str(self.root/"unix"))

    def listen(self, family, address):
        s = socket.socket(family)
        self.addCleanup(s.close)
        s.bind(address)
        s.listen()
        return s

    def run_under(self, rules):
        r = subprocess.run(
            ["sandbox-exec", "-D", f"PRIVATE={self.root/'private'}", "-p", rules, sys.executable, "-I", "-c", CHILD,
             *map(str, self.ports), *(str(self.root/n) for n in ("unix", "private/file", "file"))],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_only_loopback_stays_open(self):
        self.assertEqual(self.run_under(RULES), dict(
            first=True, second=True, listen=True, public=True,
            unix=False, names=False, camera=False, microphone=False, private=False))
        # The control: every one of these works without the rules.
        self.assertEqual(set(self.run_under("(version 1)(allow default)").values()), {True})

    def test_connections_are_judged_by_destination(self):
        """Name one loopback port. The other then stands in for any place the rules do not name."""
        self.assertEqual(RULES.count(OUTBOUND), 1)
        narrow = RULES.replace(OUTBOUND, OUTBOUND.replace("*", str(self.ports[0])))
        seen = self.run_under(narrow)
        self.assertEqual((seen["first"], seen["second"]), (True, False))
        # The rule we first used looks at the local address, and lets the other port through.
        seen = self.run_under(narrow + '(allow network* (local ip "localhost:*"))')
        self.assertEqual((seen["first"], seen["second"]), (True, True))


if __name__ == "__main__":
    unittest.main()
