import hashlib
import socket
import ssl
import time
import unittest
import urllib.parse

from mac_app.watch_relay import Receiver, _sample


class RelayTest(unittest.TestCase):
    def test_restrictions(self):
        with self.assertRaises(ValueError):
            Receiver("0.0.0.0").start()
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
