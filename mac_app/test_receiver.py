import hashlib
import socket
import ssl
import subprocess
import threading
import time
import unittest
from unittest.mock import patch
import urllib.parse

from mac_app.lan import (
    InterfaceRecord,
    MultipleLanChoicesError,
    NoPrivateLanError,
    evaluate_inventory,
)
from mac_app.watch_relay import Receiver, _address, _sample


class _MockListenerSocket:
    """Mocked listener socket so non-loopback RFC1918 tests never touch OS sockets."""

    def __init__(self, port=54321, bind_error=None):
        self.bound = None
        self.listening = None
        self.timeout = None
        self.closed = False
        self._port = port
        self._bind_error = bind_error
        self._closed_event = threading.Event()

    def bind(self, addr):
        if self._bind_error is not None:
            raise self._bind_error
        self.bound = addr

    def listen(self, backlog):
        self.listening = backlog

    def settimeout(self, timeout):
        self.timeout = timeout

    def getsockname(self):
        return (self.bound[0], self._port)

    def accept(self):
        self._closed_event.wait(0.05)
        raise socket.timeout()

    def close(self):
        self.closed = True
        self._closed_event.set()


def _fake_tls_context():
    return object(), "a" * 64


class RelayTest(unittest.TestCase):
    def test_restrictions(self):
        for bad_host in (
            "0.0.0.0",
            "169.254.1.1",
            "100.64.0.1",
            "8.8.8.8",
            "127.0.0.2",
            "224.0.0.1",
            "255.255.255.255",
            "::1",
        ):
            sock_created = []
            tls_created = []
            with self.subTest(host=bad_host), self.assertRaises(ValueError):
                Receiver(
                    bad_host,
                    socket_factory=lambda: sock_created.append(1),
                    tls_context_factory=lambda: tls_created.append(1),
                ).start()
            self.assertEqual(sock_created, [])
            self.assertEqual(tls_created, [])
        with self.assertRaises(ValueError):
            _sample(b'{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":301}')

    def setUp(self):
        self.receiver = Receiver("127.0.0.1")
        self.addCleanup(self.receiver.close)
        url = urllib.parse.urlsplit(self.receiver.start())
        self.address = (url.hostname, url.port)
        _, self.pin, self.token = url.path.split("/")

    def connect(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # authenticate by leaf pin before writing
        client = context.wrap_socket(socket.create_connection(self.address, timeout=2))
        self.addCleanup(client.close)
        self.assertIn(client.version(), ("TLSv1.2", "TLSv1.3"))
        self.assertEqual(hashlib.sha256(client.getpeercert(True)).hexdigest(), self.pin)
        return client

    def login(self):
        client = self.connect()
        client.sendall((self.token + "\n").encode())
        self.assertEqual(client.recv(3), b"OK\n")
        return client

    def test_stream(self):
        with socket.create_connection(self.address, timeout=2) as plain:
            plain.sendall(b"plaintext\n")
        bad = self.connect()
        bad.sendall(b"wrong\n")
        self.assertFalse(bad.recv(3))
        self.assertEqual(self.receiver.poll(), [])
        client = self.login()
        self.assertEqual(self.receiver.status, "connected")
        client.sendall(b'{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":72.5}\nPING\n')
        self.assertEqual(client.recv(5), b"PONG\n")
        self.assertEqual(self.receiver.poll(), [(1767323045.125, 72.5)])
        self.assertEqual(self.receiver.poll(), [])
        client.sendall(b'{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":false}\n')
        self.assertFalse(client.recv(1))
        for _ in range(100):
            if self.receiver.status == "disconnected":
                break
            time.sleep(.01)
        self.assertEqual(self.receiver.status, "disconnected")
        self.assertEqual(self.receiver.poll(), [])
        with self.assertRaises(OSError):
            socket.create_connection(self.address, timeout=1)

    def test_stop(self):
        client = self.login()
        self.receiver.close()
        self.assertFalse(client.recv(1))
        self.assertEqual(self.receiver.status, "closed")

    def test_pairing_secrets_kept_out_of_receiver_diagnostics(self):
        diag = self.receiver.diagnostics()
        text = f"{repr(self.receiver)} {diag} {self.receiver.__dict__}"
        self.assertEqual(diag["host"], "127.0.0.1")
        self.assertNotIn("watchref://", text)
        self.assertNotIn(self.pin, text)
        self.assertNotIn(self.token, text)


class MockedLanRelayTest(unittest.TestCase):
    """Mocked interfaces and sockets: zero live discovery and zero non-loopback OS sockets."""

    def test_usb_ethernet_en5_binds_exact_private_ip(self):
        inv = evaluate_inventory([
            InterfaceRecord("en0", (), hardware_port="Wi-Fi", status="inactive"),
            InterfaceRecord("en5", ("10.0.20.15/24",), hardware_port="USB 10/100/1000 LAN"),
            InterfaceRecord("utun0", ("10.8.0.2",), is_point_to_point=True),
        ])
        sockets = []

        def make_sock():
            s = _MockListenerSocket(port=51234)
            sockets.append(s)
            return s

        with patch.object(subprocess, "run", side_effect=AssertionError("no live discovery")):
            rec = Receiver(
                inventory=inv,
                socket_factory=make_sock,
                tls_context_factory=_fake_tls_context,
            )
            self.addCleanup(rec.close)
            url = rec.start()

        self.assertEqual(len(sockets), 1)
        self.assertEqual(sockets[0].bound, ("10.0.20.15", 0))
        self.assertEqual(rec.interface, "en5")
        self.assertEqual(rec.bound_host, "10.0.20.15")
        parsed = urllib.parse.urlsplit(url)
        _, pin, token = parsed.path.split("/")
        self.assertEqual((parsed.scheme, parsed.hostname, parsed.port), ("watchref", "10.0.20.15", 51234))

        # Verify no secret leaks into repr, diagnostics, or instance attributes.
        dumped = f"{repr(rec)} {rec.diagnostics()} {rec.__dict__}"
        self.assertNotIn(url, dumped)
        self.assertNotIn(pin, dumped)
        self.assertNotIn(token, dumped)
        self.assertEqual(_address(inventory=inv), "10.0.20.15")

    def test_multiple_lans_refuse_implicit_bind_and_honor_explicit_choice(self):
        inv = evaluate_inventory([
            InterfaceRecord("en0", ("192.168.1.20/24",), hardware_port="Wi-Fi"),
            InterfaceRecord("en5", ("10.0.20.15/24",), hardware_port="USB 10/100/1000 LAN"),
            InterfaceRecord("utun0", ("10.8.0.2",), is_point_to_point=True),
        ])
        sockets = []

        with patch.object(subprocess, "run", side_effect=AssertionError("no live discovery")):
            # Implicit bind refuses and creates zero sockets.
            with self.assertRaises(MultipleLanChoicesError) as ctx:
                Receiver(
                    inventory=inv,
                    socket_factory=lambda: sockets.append("bad"),
                    tls_context_factory=_fake_tls_context,
                ).start()
            self.assertEqual(sockets, [])
            self.assertEqual([c.interface for c in ctx.exception.inventory.candidates], ["en0", "en5"])
            with self.assertRaises(MultipleLanChoicesError):
                _address(inventory=inv)

            # Excluded VPN RFC1918 IP and mismatched (interface, host) are rejected with zero sockets.
            for bad_host, bad_iface in (("10.8.0.2", "utun0"), ("10.0.20.15", "en0")):
                with self.assertRaises(ValueError):
                    Receiver(
                        host=bad_host,
                        interface=bad_iface,
                        inventory=inv,
                        socket_factory=lambda: sockets.append("bad"),
                        tls_context_factory=_fake_tls_context,
                    ).start()
            self.assertEqual(sockets, [])

            # Explicit choice of USB Ethernet en5 binds ONLY 10.0.20.15.
            def make_sock():
                s = _MockListenerSocket(port=55555)
                sockets.append(s)
                return s

            rec = Receiver(
                host="10.0.20.15",
                interface="en5",
                inventory=inv,
                socket_factory=make_sock,
                tls_context_factory=_fake_tls_context,
            )
            self.addCleanup(rec.close)
            url = rec.start()

        self.assertEqual(len(sockets), 1)
        self.assertEqual(sockets[0].bound, ("10.0.20.15", 0))
        self.assertTrue(url.startswith("watchref://10.0.20.15:55555/"))
        self.assertEqual(rec.diagnostics()["interface"], "en5")
        self.assertEqual(rec.diagnostics()["host"], "10.0.20.15")

    def test_no_private_lan_raises_without_creating_socket(self):
        inv = evaluate_inventory([
            InterfaceRecord("lo0", ("127.0.0.1",), is_loopback=True),
            InterfaceRecord("en0", ("169.254.1.9",), hardware_port="Wi-Fi"),
            InterfaceRecord("utun0", ("10.8.0.2",), is_point_to_point=True),
            InterfaceRecord("bridge100", ("192.168.2.1",)),
        ])
        sockets = []
        with patch.object(subprocess, "run", side_effect=AssertionError("no live discovery")):
            with self.assertRaises(NoPrivateLanError):
                Receiver(
                    inventory=inv,
                    socket_factory=lambda: sockets.append("bad"),
                    tls_context_factory=_fake_tls_context,
                ).start()
            self.assertEqual(sockets, [])
            with self.assertRaises(OSError):
                _address(inventory=inv)
