"""Single-use local receiver. Keep the pairing string private and out of logs."""
import collections
import datetime
import hmac
import ipaddress
import json
import math
import pathlib
import re
import secrets
import socket
import ssl
import tempfile
import threading
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .lan import (
    LanInventory,
    MultipleLanChoicesError,
    NoPrivateLanError,
    discover_lan_inventory,
    is_rfc1918_ipv4,
    resolve_selection,
    validate_bind_host,
)


def _private(host):
    address = ipaddress.IPv4Address(host)
    return is_rfc1918_ipv4(address)


def _address(inventory=None, *, selected=None, runner=None):
    inv = inventory if inventory is not None else discover_lan_inventory(runner=runner)
    decision = resolve_selection(inv, selected=selected, allow_single_auto=True)
    if decision.allowed and decision.candidate is not None:
        return decision.candidate.address
    if decision.reason == "no_private_lan":
        raise NoPrivateLanError("No LAN address available")
    if decision.reason == "explicit_choice_required":
        raise MultipleLanChoicesError(inv, decision.message)
    raise ValueError(decision.message)


def _context():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Watch Reference")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().issuer_name(name).subject_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(hours=1)).sign(key, hashes.SHA256()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.set_ciphers("ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384")
    context.options |= ssl.OP_NO_TICKET
    # SSLContext requires paths. Delete the private temporary directory before listening.
    with tempfile.TemporaryDirectory() as directory:
        path = pathlib.Path(directory) / "identity.pem"
        path.write_bytes(cert.public_bytes(serialization.Encoding.PEM) +
                         key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        context.load_cert_chain(str(path))
    return context, cert.fingerprint(hashes.SHA256()).hex()


def _sample(line):
    obj = json.loads(line)
    if not isinstance(obj, dict) or set(obj) != {"timestamp_utc", "bpm"}:
        raise ValueError
    stamp, bpm = obj["timestamp_utc"], obj["bpm"]
    if not isinstance(stamp, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", stamp):
        raise ValueError
    if type(bpm) not in (int, float) or not math.isfinite(bpm) or not 0 < bpm <= 300:
        raise ValueError
    return datetime.datetime.fromisoformat(stamp[:-1] + "+00:00").timestamp(), float(bpm)


class Receiver:
    def __init__(self, host=None, *, interface=None, inventory=None,
                 socket_factory=None, tls_context_factory=None):
        self._host = host
        self._interface = interface
        self._inventory = inventory
        self._socket_factory = socket_factory or socket.socket
        self._tls_context_factory = tls_context_factory or _context
        self.interface = interface
        self.bound_host = None
        self.status = "closed"
        self._lock = threading.Lock()
        self._queue = collections.deque(maxlen=4096)
        self._listener = self._client = None
        self._stop = threading.Event()

    def _resolve_target(self):
        if self._host is not None:
            host = validate_bind_host(self._host, allow_loopback=True)
            if self._inventory is not None and host != "127.0.0.1":
                key = f"{self._interface}:{host}" if self._interface else host
                decision = resolve_selection(self._inventory, selected=key)
                if not decision.allowed or decision.candidate is None:
                    raise ValueError(decision.message)
                return decision.candidate.address, decision.candidate.interface
            return host, self._interface
        inv = self._inventory if self._inventory is not None else discover_lan_inventory()
        if not isinstance(inv, LanInventory):
            raise TypeError("inventory must be a LanInventory")
        decision = resolve_selection(inv, selected=self._interface, allow_single_auto=True)
        if decision.allowed and decision.candidate is not None:
            return decision.candidate.address, decision.candidate.interface
        if decision.reason == "no_private_lan":
            raise NoPrivateLanError("No LAN address available")
        if decision.reason == "explicit_choice_required":
            raise MultipleLanChoicesError(inv, decision.message)
        raise ValueError(decision.message)

    def diagnostics(self):
        """Return safe connection metadata without pairing URI, TLS pin, or token."""
        with self._lock:
            return {
                "status": self.status,
                "interface": self.interface,
                "host": self.bound_host,
                "listening": self._listener is not None and not self._stop.is_set(),
            }

    def __repr__(self):
        info = self.diagnostics()
        return (
            f"Receiver(status={info['status']!r}, "
            f"interface={info['interface']!r}, host={info['host']!r})"
        )

    def start(self):
        if self._listener or self._stop.is_set():
            raise RuntimeError("Use a fresh Receiver for each session")
        host, interface = self._resolve_target()
        context, pin = self._tls_context_factory()
        token = secrets.token_hex(16)
        listener = self._socket_factory()
        try:
            listener.bind((host, 0))
            listener.listen(2)
            listener.settimeout(0.5)
            port = listener.getsockname()[1]
            self._listener = listener
            self.bound_host = host
            self.interface = interface
            self.status = "waiting"
            threading.Thread(target=self._run, args=(listener, context, token),
                             daemon=True).start()
        except Exception:
            listener.close()
            self.bound_host = None
            raise
        return f"watchref://{host}:{port}/{pin}/{token}"

    def _run(self, listener, context, token):
        deadline = time.monotonic() + 120
        try:
            while not self._stop.is_set() and time.monotonic() < deadline:
                authenticated = False
                try:
                    raw, _ = listener.accept()
                    with raw, context.wrap_socket(raw, server_side=True,
                                                  do_handshake_on_connect=False) as client:
                        with self._lock:
                            if self._stop.is_set():
                                return
                            self._client = client
                        client.settimeout(4)
                        client.do_handshake()
                        with client.makefile("rb") as stream:
                            if not hmac.compare_digest(stream.readline(64), (token + "\n").encode()):
                                continue
                            if time.monotonic() >= deadline:
                                break
                            authenticated = True
                            listener.close()
                            with self._lock:
                                if self._stop.is_set():
                                    return
                                self.status = "connected"
                            client.sendall(b"OK\n")
                            client.settimeout(20)
                            while not self._stop.is_set():
                                line = stream.readline(256)
                                if not line.endswith(b"\n"):
                                    break
                                if line == b"PING\n":
                                    client.sendall(b"PONG\n")
                                    continue
                                sample = _sample(line)
                                with self._lock:
                                    if not self._stop.is_set():
                                        self._queue.append(sample)
                except (OSError, ValueError, OverflowError, RecursionError):
                    pass
                finally:
                    with self._lock:
                        self._client = None
                if authenticated:
                    break
        finally:
            listener.close()
            with self._lock:
                if not self._stop.is_set():
                    self.status = "disconnected"

    def poll(self):
        with self._lock:
            rows = list(self._queue)
            self._queue.clear()
            return rows

    def close(self):
        with self._lock:
            self._stop.set()
            self.status = "closed"
            self._queue.clear()
            if self._listener:
                self._listener.close()
            if self._client:
                try:
                    self._client.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
