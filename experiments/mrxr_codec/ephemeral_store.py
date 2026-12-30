"""Hardened Ephemeral MRXR v1 Staging Store, Split-Key Deletion, Pull-Ack Receipt & Auto-Nuke.

Pure Python 3.9+ stdlib reference prototype implementing Section 5 of
docs/replay-video-privacy-design.md with full security hardening for MRXR_AUDIT_GATE=1:
- RFC 7748 X25519 + 2-of-2 split-key DEK derivation:
  * puller_share is wrapped to the offline puller's X25519 public key (<ingestId>.key)
    and zeroed immediately (zero-knowledge staging: the server never holds puller_share
    in plaintext or the puller's X25519 private key).
  * shred_share is AEAD-sealed inside HMAC-authenticated state.json under a key
    derived from audit_salt (never stored in clips/) and wiped on nuke.
  * Honest boundary (K5b): copies of <ingestId>.key + <ingestId>.enc alone cannot be
    decrypted after shred_share is deleted. However, full-volume snapshots (such as
    APFS local snapshots or Time Machine backups) that capture state.json alongside
    clips/ before deletion can still be opened by a party holding BOTH puller_x25519_priv
    and audit_salt. Production deployments MUST exclude staging directories from
    backups/snapshots and/or pair this with per-clip ephemeral puller key rotation.
- Chunked 64 KiB authenticated envelope encryption (HKDF-SHA256 + BLAKE2b-CTR +
  HMAC-SHA256 Encrypt-then-MAC with per-chunk AAD and EOF trailer tag).
- RFC 8032 Ed25519 signed pull-ack receipts with strict small-order key rejection,
  canonical base64url checking, strict field typing, lease/hash verification, and
  crash-safe post-nuke idempotency.
- Strict filesystem containment: canonical 32-hex ID allowlist, O_NOFOLLOW + O_EXCL
  randomized atomic temp files, exclusive archive creation (no overwrite), store
  ownership marker, non-blocking BSD flock single-writer lock, and macOS `noowners`
  volume refusal by default (allow_ignored_ownership=False).
- Atomic revocation durability (archive order written first, mid-upload re-check,
  410 archive rollback on puller, startup revocation replay) and keyed tamper-evident
  zero-PII hash-chained audit log.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.util
from datetime import datetime, timezone
import errno
import fcntl
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from mrxr import MAX_MRXR_BYTES, MrxrError, decode_mrxr, validate_mrxr

DEFAULT_TTL_SEC = 24 * 3600  # 24 hours
MAX_TTL_SEC = 72 * 3600  # 72 hours hard fail-closed cap
DEFAULT_LEASE_TTL_SEC = 120  # 2 minutes
DEFAULT_MAX_STAGED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
DEFAULT_MAX_STAGED_CLIPS = 200
ENVELOPE_CHUNK_BYTES = 64 * 1024  # 64 KiB chunks
GENESIS_HASH = "0" * 64
CLOCK_BACKWARD_TOLERANCE_SEC = 5.0

_INGEST_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_STORE_CLIP_FILE_RE = re.compile(r"^(?:\.[0-9a-f]{16}\.)?[0-9a-f]{32}\.(?:enc|key)(?:\.part)?$")
_STORE_MARKER_NAME = ".mrxr_store"
_STORE_LOCK_NAME = ".store.lock"
_MNT_IGNORE_OWNERSHIP = 0x00200000
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


# ---------------------------------------------------------------------------
# Exceptions (explicit fail-closed status semantics)
# ---------------------------------------------------------------------------

class EphemeralStoreError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"[{status} {code}] {message}")
        self.status = status
        self.code = code
        self.message = message


class ConfigError(EphemeralStoreError):
    def __init__(self, message: str) -> None:
        super().__init__(500, "INVALID_CONFIG", message)


class InvalidClipError(EphemeralStoreError):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(status, "INVALID_CLIP", message)


class StorageQuotaError(EphemeralStoreError):
    def __init__(self, message: str) -> None:
        super().__init__(507, "INSUFFICIENT_STORAGE", message)


class RevokedError(EphemeralStoreError):
    def __init__(self, message: str) -> None:
        super().__init__(403, "USER_REVOKED", message)


class ReceiptVerificationError(EphemeralStoreError):
    def __init__(self, message: str) -> None:
        super().__init__(403, "INVALID_RECEIPT", message)


class LeaseError(EphemeralStoreError):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(status, "LEASE_ERROR", message)


class GoneError(EphemeralStoreError):
    def __init__(self, message: str, receipt_hash: Optional[str] = None) -> None:
        super().__init__(410, "GONE", message)
        self.receipt_hash = receipt_hash


class CryptoError(EphemeralStoreError):
    def __init__(self, message: str) -> None:
        super().__init__(400, "CRYPTO_ERROR", message)


# ---------------------------------------------------------------------------
# Strict Input & Volume Helpers
# ---------------------------------------------------------------------------

def _is_valid_ingest_id(value: object) -> bool:
    return isinstance(value, str) and bool(_INGEST_ID_RE.match(value))


def _require_valid_ingest_id(value: object, *, err_cls=InvalidClipError) -> str:
    if not _is_valid_ingest_id(value):
        raise err_cls("Invalid ingestId: must be exactly 32 lowercase hex characters")
    return str(value)


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_ascii_str(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        value.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _is_volume_ignoring_ownership(path: Path) -> bool:
    """Detect macOS MNT_IGNORE_OWNERSHIP (noowners) mount flag via statfs(2)."""
    if sys.platform != "darwin":
        return False
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        libc_path = ctypes.util.find_library("c")
        libc = ctypes.CDLL(libc_path or "libc.dylib", use_errno=True)
        statfs_fn = getattr(libc, "statfs$INODE64", None) or getattr(libc, "statfs", None)
        if statfs_fn is None:
            return False

        class _DarwinStatfs(ctypes.Structure):
            _fields_ = [
                ("f_bsize", ctypes.c_uint32),
                ("f_iosize", ctypes.c_int32),
                ("f_blocks", ctypes.c_uint64),
                ("f_bfree", ctypes.c_uint64),
                ("f_bavail", ctypes.c_uint64),
                ("f_files", ctypes.c_uint64),
                ("f_ffree", ctypes.c_uint64),
                ("f_fsid", ctypes.c_int32 * 2),
                ("f_owner", ctypes.c_uint32),
                ("f_type", ctypes.c_uint32),
                ("f_flags", ctypes.c_uint32),
                ("f_fssubtype", ctypes.c_uint32),
                ("f_fstypename", ctypes.c_char * 16),
                ("f_mntonname", ctypes.c_char * 1024),
                ("f_mntfromname", ctypes.c_char * 1024),
                ("f_flags_ext", ctypes.c_uint32),
                ("f_reserved", ctypes.c_uint32 * 7),
            ]

        buf = _DarwinStatfs()
        rc = statfs_fn(os.fsencode(str(probe)), ctypes.byref(buf))
        if rc != 0:
            return False
        return bool(buf.f_flags & _MNT_IGNORE_OWNERSHIP)
    except Exception:
        return False


def _zero_bytearray(buf: bytearray) -> None:
    for i in range(len(buf)):
        buf[i] = 0


# ---------------------------------------------------------------------------
# RFC 7748 X25519 (pure Python stdlib, mod 2^255 - 19)
# ---------------------------------------------------------------------------

_P = (1 << 255) - 19
_A24 = 121665  # (486662 - 2) // 4


def _clamp_x25519(scalar_bytes: bytes) -> int:
    b = bytearray(scalar_bytes)
    b[0] &= 248
    b[31] &= 127
    b[31] |= 64
    return int.from_bytes(b, "little")


def _decode_u_coord(u_bytes: bytes) -> int:
    b = bytearray(u_bytes)
    b[31] &= 0x7F
    return int.from_bytes(b, "little") % _P


def x25519_raw(scalar_bytes: bytes, u_bytes: bytes) -> bytes:
    """RFC 7748 X25519 Montgomery ladder (32-byte scalar, 32-byte u-coord)."""
    if len(scalar_bytes) != 32 or len(u_bytes) != 32:
        raise CryptoError("X25519 inputs must be 32 bytes")
    k = _clamp_x25519(scalar_bytes)
    u = _decode_u_coord(u_bytes)
    x_1 = u
    x_2, z_2 = 1, 0
    x_3, z_3 = u, 1
    swap = 0
    for t in range(254, -1, -1):
        k_t = (k >> t) & 1
        swap ^= k_t
        if swap:
            x_2, x_3 = x_3, x_2
            z_2, z_3 = z_3, z_2
        swap = k_t

        A = (x_2 + z_2) % _P
        AA = (A * A) % _P
        B = (x_2 - z_2) % _P
        BB = (B * B) % _P
        E = (AA - BB) % _P
        C = (x_3 + z_3) % _P
        D = (x_3 - z_3) % _P
        DA = (D * A) % _P
        CB = (C * B) % _P
        x_3 = pow(DA + CB, 2, _P)
        z_3 = (x_1 * pow(DA - CB, 2, _P)) % _P
        x_2 = (AA * BB) % _P
        z_2 = (E * (AA + _A24 * E)) % _P

    if swap:
        x_2, x_3 = x_3, x_2
        z_2, z_3 = z_3, z_2

    res = (x_2 * pow(z_2, _P - 2, _P)) % _P
    return res.to_bytes(32, "little")


_X25519_BASEPOINT = bytes([9]) + bytes(31)


def x25519_keygen() -> Tuple[bytes, bytes]:
    priv = secrets.token_bytes(32)
    pub = x25519_raw(priv, _X25519_BASEPOINT)
    return priv, pub


def x25519_shared(priv: bytes, peer_pub: bytes) -> bytes:
    shared = x25519_raw(priv, peer_pub)
    if shared == bytes(32):
        raise CryptoError("Rejected low-order X25519 public key (all-zero shared secret)")
    return shared


def validate_x25519_public_key(pub_bytes: bytes) -> None:
    if not isinstance(pub_bytes, (bytes, bytearray)) or len(pub_bytes) != 32:
        raise ConfigError("X25519 public key must be 32 bytes")
    try:
        x25519_shared(_X25519_BASEPOINT, bytes(pub_bytes))
    except CryptoError as exc:
        raise ConfigError(str(exc)) from exc


# ---------------------------------------------------------------------------
# RFC 8032 Ed25519 (pure Python stdlib, extended twisted Edwards coordinates)
# ---------------------------------------------------------------------------

_ED_L = (1 << 252) + 27742317777372353535851937790883648493
_ED_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_ED_I = pow(2, (_P - 1) // 4, _P)  # sqrt(-1) mod p
_ED_IDENTITY_BYTES = bytes([1]) + bytes(31)


def _ed_recover_x(y: int, sign: int) -> Optional[int]:
    if y >= _P:
        return None
    y2 = (y * y) % _P
    x2 = ((y2 - 1) * pow((_ED_D * y2 + 1) % _P, _P - 2, _P)) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = (x * _ED_I) % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


def _ed_point_add(
    P1: Tuple[int, int, int, int], P2: Tuple[int, int, int, int]
) -> Tuple[int, int, int, int]:
    X1, Y1, Z1, T1 = P1
    X2, Y2, Z2, T2 = P2
    A = ((Y1 - X1) * (Y2 - X2)) % _P
    B = ((Y1 + X1) * (Y2 + X2)) % _P
    C = (2 * _ED_D * T1 * T2) % _P
    D = (2 * Z1 * Z2) % _P
    E = (B - A) % _P
    F = (D - C) % _P
    G = (D + C) % _P
    H = (B + A) % _P
    return ((E * F) % _P, (G * H) % _P, (F * G) % _P, (E * H) % _P)


def _ed_scalar_mult(s: int, P: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    Q = (0, 1, 1, 0)
    R = P
    while s > 0:
        if s & 1:
            Q = _ed_point_add(Q, R)
        R = _ed_point_add(R, R)
        s >>= 1
    return Q


def _ed_point_compress(P: Tuple[int, int, int, int]) -> bytes:
    X, Y, Z, _ = P
    zinv = pow(Z, _P - 2, _P)
    x = (X * zinv) % _P
    y = (Y * zinv) % _P
    val = y | ((x & 1) << 255)
    return val.to_bytes(32, "little")


def _ed_point_decompress(buf: bytes) -> Optional[Tuple[int, int, int, int]]:
    if len(buf) != 32:
        return None
    val = int.from_bytes(buf, "little")
    y = val & ((1 << 255) - 1)
    sign = (val >> 255) & 1
    x = _ed_recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, (x * y) % _P)


def _ed_is_small_order(P: Tuple[int, int, int, int]) -> bool:
    p2 = _ed_point_add(P, P)
    p4 = _ed_point_add(p2, p2)
    p8 = _ed_point_add(p4, p4)
    return _ed_point_compress(p8) == _ED_IDENTITY_BYTES


def validate_ed25519_public_key(pub_bytes: bytes) -> None:
    if not isinstance(pub_bytes, (bytes, bytearray)) or len(pub_bytes) != 32:
        raise ConfigError("Ed25519 public key must be 32 bytes")
    raw = bytes(pub_bytes)
    A = _ed_point_decompress(raw)
    if A is None or _ed_point_compress(A) != raw:
        raise ConfigError("Invalid or non-canonical Ed25519 public key")
    if _ed_is_small_order(A):
        raise ConfigError("Rejected small-order Ed25519 public key")


_ED_BY = (4 * pow(5, _P - 2, _P)) % _P
_ED_BX = _ed_recover_x(_ED_BY, 0)
assert _ED_BX is not None
_ED_B = (_ED_BX, _ED_BY, 1, (_ED_BX * _ED_BY) % _P)


def _ed_expand_seed(seed: bytes) -> Tuple[int, bytes]:
    if len(seed) != 32:
        raise CryptoError("Ed25519 seed must be 32 bytes")
    h = hashlib.sha512(seed).digest()
    a_bytes = bytearray(h[:32])
    a_bytes[0] &= 248
    a_bytes[31] &= 127
    a_bytes[31] |= 64
    return int.from_bytes(a_bytes, "little"), h[32:]


def ed25519_public_key(seed: bytes) -> bytes:
    a, _ = _ed_expand_seed(seed)
    return _ed_point_compress(_ed_scalar_mult(a, _ED_B))


def ed25519_keygen() -> Tuple[bytes, bytes]:
    seed = secrets.token_bytes(32)
    return seed, ed25519_public_key(seed)


def ed25519_sign(seed: bytes, message: bytes) -> bytes:
    a, prefix = _ed_expand_seed(seed)
    A = _ed_point_compress(_ed_scalar_mult(a, _ED_B))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % _ED_L
    R = _ed_point_compress(_ed_scalar_mult(r, _ED_B))
    k = int.from_bytes(hashlib.sha512(R + A + message).digest(), "little") % _ED_L
    S = (r + k * a) % _ED_L
    return R + S.to_bytes(32, "little")


def ed25519_verify(pub_bytes: bytes, message: bytes, sig_bytes: bytes) -> bool:
    if len(pub_bytes) != 32 or len(sig_bytes) != 64:
        return False
    A = _ed_point_decompress(pub_bytes)
    R = _ed_point_decompress(sig_bytes[:32])
    if A is None or R is None:
        return False
    if _ed_point_compress(A) != pub_bytes or _ed_is_small_order(A):
        return False
    S = int.from_bytes(sig_bytes[32:], "little")
    if S >= _ED_L:
        return False
    k = int.from_bytes(hashlib.sha512(sig_bytes[:32] + pub_bytes + message).digest(), "little") % _ED_L
    lhs = _ed_scalar_mult(S, _ED_B)
    rhs = _ed_point_add(R, _ed_scalar_mult(k, A))
    return hmac.compare_digest(_ed_point_compress(lhs), _ed_point_compress(rhs))


# ---------------------------------------------------------------------------
# HKDF-SHA256 & Chunked AEAD (BLAKE2b-CTR + HMAC-SHA256, Encrypt-then-MAC)
# ---------------------------------------------------------------------------

def hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    prk = hmac.new(salt if salt else bytes(32), ikm, hashlib.sha256).digest()
    okm = bytearray()
    t = b""
    counter = 1
    while len(okm) < length:
        t = hmac.new(prk, t + info + bytes([counter]), hashlib.sha256).digest()
        okm.extend(t)
        counter += 1
    return bytes(okm[:length])


def _xor_keystream(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
    n = len(data)
    if n == 0:
        return b""
    blocks_needed = (n + 63) // 64
    pack = struct.Struct("<16sQ").pack
    blake2b = hashlib.blake2b
    ks = b"".join(
        blake2b(pack(nonce, ctr), key=enc_key, digest_size=64).digest()
        for ctr in range(blocks_needed)
    )[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(ks, "big")).to_bytes(n, "big")


def aead_seal(key: bytes, nonce: bytes, aad: bytes, plaintext: bytes) -> bytes:
    if len(key) != 32 or len(nonce) != 16:
        raise CryptoError("Invalid AEAD key or nonce size")
    enc_key = hkdf_sha256(key, nonce, b"mirrxor/v2/aead-enc", 32)
    mac_key = hkdf_sha256(key, nonce, b"mirrxor/v2/aead-mac", 32)
    ct = _xor_keystream(enc_key, nonce, plaintext)
    mac_input = struct.pack("<II", len(aad), len(ct)) + aad + nonce + ct
    tag = hmac.new(mac_key, mac_input, hashlib.sha256).digest()
    return ct + tag


def aead_open(key: bytes, nonce: bytes, aad: bytes, ct_and_tag: bytes) -> bytes:
    if len(key) != 32 or len(nonce) != 16 or len(ct_and_tag) < 32:
        raise CryptoError("Invalid AEAD input")
    ct = ct_and_tag[:-32]
    tag = ct_and_tag[-32:]
    enc_key = hkdf_sha256(key, nonce, b"mirrxor/v2/aead-enc", 32)
    mac_key = hkdf_sha256(key, nonce, b"mirrxor/v2/aead-mac", 32)
    mac_input = struct.pack("<II", len(aad), len(ct)) + aad + nonce + ct
    expected_tag = hmac.new(mac_key, mac_input, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise CryptoError("AEAD authentication tag mismatch")
    return _xor_keystream(enc_key, nonce, ct)


def _derive_split_dek(puller_share: bytes, shred_share: bytes, ingest_id: str) -> bytes:
    return hkdf_sha256(
        puller_share + shred_share,
        b"",
        f"mirrxor/v2/split-dek|{ingest_id}".encode("ascii"),
        32,
    )


def wrap_dek_x25519(dek: bytes, puller_x25519_pub: bytes, ingest_id: str) -> bytes:
    ephem_priv, ephem_pub = x25519_keygen()
    shared = x25519_shared(ephem_priv, puller_x25519_pub)
    kek = hkdf_sha256(
        shared,
        ephem_pub + puller_x25519_pub,
        f"mirrxor/v2/dek-wrap|{ingest_id}".encode("ascii"),
        32,
    )
    nonce = secrets.token_bytes(16)
    aad = f"mirrxor/v2/dek|{ingest_id}".encode("ascii")
    wrapped = aead_seal(kek, nonce, aad, dek)
    payload = {
        "v": 2,
        "alg": "X25519-HKDF-SHA256-BLAKE2B-HMAC",
        "ingestId": ingest_id,
        "ephemPubHex": ephem_pub.hex(),
        "nonceHex": nonce.hex(),
        "wrappedDekHex": wrapped.hex(),
    }
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def unwrap_dek_x25519(key_file_bytes: bytes, puller_x25519_priv: bytes, ingest_id: str) -> bytes:
    try:
        obj = json.loads(key_file_bytes.decode("utf-8"))
        if not isinstance(obj, dict) or obj.get("v") != 2 or obj.get("ingestId") != ingest_id:
            raise CryptoError("Key envelope metadata mismatch")
        ephem_pub = bytes.fromhex(obj["ephemPubHex"])
        nonce = bytes.fromhex(obj["nonceHex"])
        wrapped = bytes.fromhex(obj["wrappedDekHex"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise CryptoError(f"Malformed key envelope: {exc}") from exc

    puller_pub = x25519_raw(puller_x25519_priv, _X25519_BASEPOINT)
    shared = x25519_shared(puller_x25519_priv, ephem_pub)
    kek = hkdf_sha256(
        shared,
        ephem_pub + puller_pub,
        f"mirrxor/v2/dek-wrap|{ingest_id}".encode("ascii"),
        32,
    )
    aad = f"mirrxor/v2/dek|{ingest_id}".encode("ascii")
    return aead_open(kek, nonce, aad, wrapped)


def encrypt_envelope_chunks(dek: bytes, ingest_id: str, plaintext: bytes) -> bytes:
    parts: List[bytes] = []
    chunk_index = 0
    total_len = len(plaintext)
    pos = 0
    while pos < total_len:
        chunk = plaintext[pos : pos + ENVELOPE_CHUNK_BYTES]
        pos += len(chunk)
        nonce = secrets.token_bytes(16)
        aad = f"mirrxor/v2/stage|{ingest_id}|{chunk_index}".encode("ascii")
        ct_tag = aead_seal(dek, nonce, aad, chunk)
        parts.append(struct.pack("<I", len(chunk)) + nonce + ct_tag)
        chunk_index += 1

    eof_nonce = secrets.token_bytes(16)
    eof_aad = f"mirrxor/v2/eof|{ingest_id}|{chunk_index}".encode("ascii")
    eof_tag = aead_seal(dek, eof_nonce, eof_aad, b"")
    parts.append(struct.pack("<I", 0) + eof_nonce + eof_tag)
    return b"".join(parts)


def decrypt_envelope_chunks(dek: bytes, ingest_id: str, enc_bytes: bytes) -> bytes:
    mv = memoryview(enc_bytes)
    pos = 0
    chunk_index = 0
    out_parts: List[bytes] = []
    eof_seen = False

    while pos < len(mv):
        if pos + 4 + 16 + 32 > len(mv):
            raise CryptoError("Truncated encrypted envelope chunk header")
        chunk_len = struct.unpack_from("<I", mv, pos)[0]
        pos += 4
        nonce = bytes(mv[pos : pos + 16])
        pos += 16
        if chunk_len == 0:
            eof_tag = bytes(mv[pos : pos + 32])
            pos += 32
            eof_aad = f"mirrxor/v2/eof|{ingest_id}|{chunk_index}".encode("ascii")
            aead_open(dek, nonce, eof_aad, eof_tag)
            eof_seen = True
            break
        if chunk_len > ENVELOPE_CHUNK_BYTES or pos + chunk_len + 32 > len(mv):
            raise CryptoError("Corrupt or truncated encrypted envelope chunk")
        ct_tag = bytes(mv[pos : pos + chunk_len + 32])
        pos += chunk_len + 32
        aad = f"mirrxor/v2/stage|{ingest_id}|{chunk_index}".encode("ascii")
        out_parts.append(aead_open(dek, nonce, aad, ct_tag))
        chunk_index += 1

    if not eof_seen or pos != len(mv):
        raise CryptoError("Missing EOF sentinel or unexpected trailing bytes in envelope")
    return b"".join(out_parts)


# ---------------------------------------------------------------------------
# Receipt Canonicalization, Safe Filesystem Ops & Zero-PII Audit Log
# ---------------------------------------------------------------------------

def canonical_receipt_message(receipt: dict) -> bytes:
    fields = (
        "mirrxor/v2/pull-ack",
        str(receipt["ingestId"]),
        str(receipt["leaseId"]),
        str(receipt["ciphertextSha256"]),
        str(receipt["plaintextSha256"]),
        str(int(receipt["ackedAt"])),
        str(receipt["pullerKeyId"]),
    )
    return "|".join(fields).encode("utf-8")


def compute_receipt_hash(receipt: dict) -> str:
    canonical = canonical_receipt_message(receipt) + b"|" + str(receipt["sig"]).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * ((4 - (len(text) % 4)) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def _b64url_decode_strict(text: str) -> bytes:
    if not _is_ascii_str(text) or "=" in text:
        raise ReceiptVerificationError("Non-canonical base64url signature")
    try:
        raw = _b64url_decode(text)
    except Exception as exc:
        raise ReceiptVerificationError("Malformed base64url signature") from exc
    if _b64url_encode(raw) != text:
        raise ReceiptVerificationError("Non-canonical base64url signature encoding")
    return raw


def _coarse_utc_hour(ts: float) -> str:
    dt = datetime.fromtimestamp(ts, tz=timezone.utc).replace(minute=0, second=0, microsecond=0)
    return dt.strftime("%Y-%m-%dT%H:00Z")


def _write_all(fd: int, data: bytes) -> None:
    mv = memoryview(data)
    total = 0
    length = len(mv)
    while total < length:
        written = os.write(fd, mv[total:])
        if written <= 0:
            raise OSError(errno.EIO, "Short write returned 0 bytes")
        total += written


def _fsync_dir(path: Path) -> None:
    fd = os.open(str(path), os.O_RDONLY | _O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_regular_bytes(path: Path) -> bytes:
    fd = os.open(str(path), os.O_RDONLY | _O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(errno.EPERM, "Refusing to read non-regular file", str(path))
        chunks: List[bytes] = []
        while True:
            block = os.read(fd, 65536)
            if not block:
                break
            chunks.append(block)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _shred_and_unlink(path: Path) -> bool:
    """Zero-overwrite and unlink a regular file without ever following symlinks."""
    try:
        st = os.lstat(str(path))
    except FileNotFoundError:
        return False

    if stat.S_ISLNK(st.st_mode):
        # Never follow or write through a symlink.
        return False
    if stat.S_ISDIR(st.st_mode):
        raise OSError(errno.EISDIR, "Refusing to shred directory", str(path))
    if not stat.S_ISREG(st.st_mode):
        raise OSError(errno.EPERM, "Refusing to shred non-regular file", str(path))

    if st.st_size > 0:
        try:
            fd = os.open(str(path), os.O_WRONLY | _O_NOFOLLOW)
        except OSError:
            fd = -1
        if fd >= 0:
            try:
                fst = os.fstat(fd)
                if stat.S_ISREG(fst.st_mode) and (fst.st_dev, fst.st_ino) == (st.st_dev, st.st_ino):
                    remaining = fst.st_size
                    zero_block = bytes(min(remaining, 65536))
                    while remaining > 0:
                        chunk_len = min(remaining, len(zero_block))
                        _write_all(fd, zero_block[:chunk_len])
                        remaining -= chunk_len
                    os.fsync(fd)
            except OSError:
                pass
            finally:
                os.close(fd)

    try:
        os.unlink(str(path))
        return True
    except FileNotFoundError:
        return False


def _write_atomic(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Atomically write data via randomized O_EXCL|O_NOFOLLOW temp file and os.replace."""
    part = path.with_name(f".{secrets.token_hex(8)}.{path.name}.part")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW
    fd = os.open(str(part), flags, mode)
    try:
        _write_all(fd, data)
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            os.unlink(str(part))
        except OSError:
            pass
        raise
    os.close(fd)
    try:
        os.replace(str(part), str(path))
    except BaseException:
        try:
            os.unlink(str(part))
        except OSError:
            pass
        raise
    _fsync_dir(path.parent)


def _write_exclusive(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Atomically create a new file without ever overwriting an existing target."""
    try:
        os.lstat(str(path))
    except FileNotFoundError:
        pass
    else:
        raise InvalidClipError(f"Refusing to overwrite existing archive file: {path.name}", status=409)

    part = path.with_name(f".{secrets.token_hex(8)}.{path.name}.part")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW
    fd = os.open(str(part), flags, mode)
    try:
        _write_all(fd, data)
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            os.unlink(str(part))
        except OSError:
            pass
        raise
    os.close(fd)
    try:
        os.link(str(part), str(path))
    except FileExistsError as exc:
        try:
            os.unlink(str(part))
        except OSError:
            pass
        raise InvalidClipError(f"Refusing to overwrite existing archive file: {path.name}", status=409) from exc
    except BaseException:
        try:
            os.unlink(str(part))
        except OSError:
            pass
        raise
    try:
        os.unlink(str(part))
    except OSError:
        pass
    _fsync_dir(path.parent)


def _reject_duplicate_keys(pairs: List[Tuple[str, object]]) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"Duplicate JSON key detected: {k}")
        out[k] = v
    return out


def _audit_line_hash(entry_without_hash: dict) -> str:
    canonical = json.dumps(entry_without_hash, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _audit_mac_key(audit_salt: bytes) -> bytes:
    return hkdf_sha256(audit_salt, b"", b"mirrxor/v2/audit-mac", 32)


def _audit_line_mac(mac_key: bytes, entry_without_hash_and_mac: dict) -> str:
    canonical = json.dumps(entry_without_hash_and_mac, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hmac.new(mac_key, canonical, hashlib.sha256).hexdigest()


_FORBIDDEN_AUDIT_KEYS = {
    "email",
    "name",
    "ip",
    "userAgent",
    "filename",
    "sub",
    "subHash",
    "ingestId",
    "bpm",
}
_HOUR_BUCKET_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:00Z$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def verify_audit_log(
    audit_path: Path,
    *,
    max_ttl_sec: int = MAX_TTL_SEC,
    now: Optional[float] = None,
    forbidden_raw_tokens: Optional[List[str]] = None,
    audit_salt: Optional[bytes] = None,
    expected_seq: Optional[int] = None,
    expected_last_hash: Optional[str] = None,
) -> Dict[str, object]:
    """Verify hash-chain, optional keyed MAC, external tail anchor, zero-PII, and TTL compliance."""
    if not audit_path.exists():
        if expected_seq is not None and expected_seq > 0:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", "Audit log file is missing")
        if expected_last_hash is not None and not hmac.compare_digest(expected_last_hash, GENESIS_HASH):
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", "Audit log missing for non-genesis anchor")
        return {"ok": True, "entries": 0, "openStaged": 0, "nukedCount": 0, "lastHash": GENESIS_HASH}

    prev_hash = GENESIS_HASH
    seq_cursor = 1
    open_staged: Dict[str, str] = {}
    nuked_refs = set()
    entries = 0
    mac_key = _audit_mac_key(audit_salt) if audit_salt is not None else None

    try:
        raw_text = _read_regular_bytes(audit_path).decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"Unreadable audit log: {exc}") from exc

    if forbidden_raw_tokens:
        for tok in forbidden_raw_tokens:
            if tok and tok in raw_text:
                raise EphemeralStoreError(500, "AUDIT_PII_LEAK", "Forbidden raw token leaked in audit log")

    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        if not raw_line.strip():
            continue
        if _EMAIL_RE.search(raw_line) or _IPV4_RE.search(raw_line):
            raise EphemeralStoreError(500, "AUDIT_PII_LEAK", f"PII pattern detected on audit line {line_no}")
        try:
            entry = json.loads(raw_line, object_pairs_hook=_reject_duplicate_keys)
        except json.JSONDecodeError as exc:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"Malformed JSON on audit line {line_no}") from exc
        if not isinstance(entry, dict):
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"Non-object entry on audit line {line_no}")
        if any(k in entry for k in _FORBIDDEN_AUDIT_KEYS):
            raise EphemeralStoreError(500, "AUDIT_PII_LEAK", f"Forbidden key on audit line {line_no}")
        if entry.get("v") != 2 or entry.get("seq") != seq_cursor:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"Unexpected version/seq at line {line_no}")
        if entry.get("prevHash") != prev_hash:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"prevHash mismatch at line {line_no}")

        for ts_field in ("stagedHour", "nukedHour"):
            val = entry.get(ts_field)
            if val is not None and (not isinstance(val, str) or not _HOUR_BUCKET_RE.match(val)):
                raise EphemeralStoreError(500, "AUDIT_TIMESTAMP_LEAK", f"Non-coarse timestamp in {ts_field}")

        stored_line_hash = entry.get("lineHash")
        body = {k: v for k, v in entry.items() if k != "lineHash"}
        computed = _audit_line_hash(body)
        if not isinstance(stored_line_hash, str) or not hmac.compare_digest(stored_line_hash, computed):
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"lineHash tampered at line {line_no}")

        if mac_key is not None:
            stored_mac = entry.get("lineMac")
            body_no_mac = {k: v for k, v in body.items() if k != "lineMac"}
            expected_mac = _audit_line_mac(mac_key, body_no_mac)
            if not isinstance(stored_mac, str) or not hmac.compare_digest(stored_mac, expected_mac):
                raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"lineMac tampered at line {line_no}")

        prev_hash = stored_line_hash
        seq_cursor += 1
        entries += 1

        ev = entry.get("event")
        ref = entry.get("ingestRef")
        if ev == "STAGED" and ref:
            open_staged[ref] = entry["stagedHour"]
        elif ev == "NUKED" and ref:
            open_staged.pop(ref, None)
            nuked_refs.add(ref)

    if expected_seq is not None and entries != expected_seq:
        raise EphemeralStoreError(
            500, "AUDIT_CHAIN_BROKEN", f"Audit log entry count {entries} != anchored seq {expected_seq}"
        )
    if expected_last_hash is not None and not hmac.compare_digest(prev_hash, expected_last_hash):
        raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", "Audit log tail hash does not match anchor")

    if now is not None:
        for ref, staged_hour in open_staged.items():
            staged_dt = datetime.strptime(staged_hour, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)
            if (now - staged_dt.timestamp()) > (max_ttl_sec + 3600):
                raise EphemeralStoreError(
                    500, "AUDIT_TTL_VIOLATION", f"Clip ref {ref} remained un-nuked beyond TTL"
                )

    return {
        "ok": True,
        "entries": entries,
        "openStaged": len(open_staged),
        "nukedCount": len(nuked_refs),
        "lastHash": prev_hash,
    }


# ---------------------------------------------------------------------------
# Ephemeral Staging Store (Zero-Knowledge Server Side)
# ---------------------------------------------------------------------------

class EphemeralStagingStore:
    """Hardened atomic ephemeral staging & auto-nuke state machine."""

    def __init__(
        self,
        root_dir: Path | str,
        *,
        puller_x25519_pub: bytes,
        puller_ed25519_pub: bytes,
        puller_key_id: str = "studio-pull-2026q4",
        audit_salt: Optional[bytes] = None,
        ttl_sec: int = DEFAULT_TTL_SEC,
        lease_ttl_sec: int = DEFAULT_LEASE_TTL_SEC,
        max_staged_bytes: int = DEFAULT_MAX_STAGED_BYTES,
        max_staged_clips: int = DEFAULT_MAX_STAGED_CLIPS,
        max_clips_per_sub: Optional[int] = None,
        allow_ignored_ownership: bool = False,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._lock_fd: Optional[int] = None
        self._thread_lock = threading.RLock()

        if not _is_finite_number(ttl_sec) or not (0 < ttl_sec <= MAX_TTL_SEC):
            raise ConfigError(f"ttl_sec={ttl_sec} violates fail-closed bounds (1..{MAX_TTL_SEC}s)")
        if not _is_finite_number(lease_ttl_sec) or not (0 < lease_ttl_sec <= 3600):
            raise ConfigError(f"lease_ttl_sec={lease_ttl_sec} out of bounds (1..3600s)")
        if not isinstance(max_staged_bytes, int) or isinstance(max_staged_bytes, bool) or max_staged_bytes <= 0:
            raise ConfigError("max_staged_bytes must be a positive integer")
        if not isinstance(max_staged_clips, int) or isinstance(max_staged_clips, bool) or max_staged_clips <= 0:
            raise ConfigError("max_staged_clips must be a positive integer")
        if audit_salt is None or not isinstance(audit_salt, (bytes, bytearray)) or len(audit_salt) < 16:
            raise ConfigError("audit_salt (>= 16 bytes) is required for deterministic zero-PII refs and state MAC")

        validate_x25519_public_key(puller_x25519_pub)
        validate_ed25519_public_key(puller_ed25519_pub)

        self.root = Path(root_dir)

        # Refuse volumes mounted with MNT_IGNORE_OWNERSHIP (macOS `noowners`) unless explicitly allowed.
        if not allow_ignored_ownership and _is_volume_ignoring_ownership(self.root):
            raise ConfigError(
                "Staging directory resides on a volume mounted with 'noowners' (ownership ignored); "
                "OS 0700 multi-user isolation is not enforced. Use an ownership-enabled volume or pass "
                "allow_ignored_ownership=True explicitly for isolated single-user development."
            )

        # Validate root is not a symlink
        try:
            root_st = os.lstat(str(self.root))
        except FileNotFoundError:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(str(self.root), 0o700)
        else:
            if stat.S_ISLNK(root_st.st_mode) or not stat.S_ISDIR(root_st.st_mode):
                raise ConfigError("Staging root must be a real directory, not a symlink")
            os.chmod(str(self.root), 0o700)

        # Acquire exclusive non-blocking BSD flock on the staging root (single-writer lock)
        lock_path = self.root / _STORE_LOCK_NAME
        try:
            lfd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | _O_NOFOLLOW, 0o600)
        except OSError as exc:
            raise ConfigError(f"Cannot open staging lock file: {exc}") from exc
        try:
            fcntl.flock(lfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(lfd)
            raise EphemeralStoreError(409, "STORE_LOCKED", "Staging directory is already locked by another store") from exc
        self._lock_fd = lfd

        try:
            self.clips_dir = self.root / "clips"
            self.marker_path = self.root / _STORE_MARKER_NAME
            self.state_path = self.root / "state.json"
            self.audit_path = self.root / "audit.ndjson"
            self.revocations_path = self.root / "pending_archive_revocations.json"

            # Verify clips/ is never a symlink and never a pre-existing foreign folder
            has_marker = False
            try:
                mst = os.lstat(str(self.marker_path))
                has_marker = stat.S_ISREG(mst.st_mode)
            except FileNotFoundError:
                has_marker = False

            try:
                cst = os.lstat(str(self.clips_dir))
            except FileNotFoundError:
                self.clips_dir.mkdir(mode=0o700)
                os.chmod(str(self.clips_dir), 0o700)
            else:
                if stat.S_ISLNK(cst.st_mode) or not stat.S_ISDIR(cst.st_mode):
                    raise ConfigError("clips path must be a real directory, not a symlink")
                if not has_marker and any(self.clips_dir.iterdir()):
                    raise ConfigError("Refusing to initialize on a pre-existing non-empty clips directory")
                os.chmod(str(self.clips_dir), 0o700)

            if not has_marker:
                mfd = os.open(str(self.marker_path), os.O_WRONLY | os.O_CREAT | _O_NOFOLLOW, 0o600)
                try:
                    _write_all(mfd, b"mrxr-staging-v2\n")
                    os.fsync(mfd)
                finally:
                    os.close(mfd)
                _fsync_dir(self.root)

            self.puller_x25519_pub = bytes(puller_x25519_pub)
            self.puller_ed25519_pub = bytes(puller_ed25519_pub)
            self.puller_key_id = puller_key_id
            self.audit_salt = bytes(audit_salt)
            self.ttl_sec = ttl_sec
            self.lease_ttl_sec = lease_ttl_sec
            self.max_staged_bytes = max_staged_bytes
            self.max_staged_clips = max_staged_clips
            if max_clips_per_sub is None:
                self.max_clips_per_sub = max(1, min(10, max_staged_clips // 4)) if max_staged_clips >= 4 else max_staged_clips
            else:
                if not isinstance(max_clips_per_sub, int) or isinstance(max_clips_per_sub, bool) or max_clips_per_sub <= 0:
                    raise ConfigError("max_clips_per_sub must be a positive integer")
                self.max_clips_per_sub = max_clips_per_sub
            self._clock = clock

            self._state_mac_key = hkdf_sha256(self.audit_salt, b"", b"mirrxor/v2/state-mac", 32)
            self._shred_wrap_key = hkdf_sha256(self.audit_salt, b"", b"mirrxor/v2/shred-share", 32)
            self._audit_mac_key = _audit_mac_key(self.audit_salt)

            self._audit_seq, self._audit_last_hash = self._load_audit_tail()
            self._state = self._load_state()

            # Sync audit anchor if a crash happened right after audit append before state save
            if self._audit_seq >= int(self._state.get("auditSeq", 0)):
                self._state["auditSeq"] = self._audit_seq
                self._state["auditLastHash"] = self._audit_last_hash
            else:
                # Audit file was truncated/deleted behind our back; keep anchored values so verify_audit catches it
                self._audit_seq = int(self._state["auditSeq"])
                self._audit_last_hash = str(self._state["auditLastHash"])

            # Run immediate expiry & clock-rollback check on startup (T4, T3a)
            self.sweep_expired()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        fd = self._lock_fd
        if fd is not None:
            self._lock_fd = None
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def __enter__(self) -> "EphemeralStagingStore":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _fresh_state(self) -> dict:
        return {
            "v": 2,
            "clips": {},
            "revokedSubAt": {},
            "revokedClips": {},
            "lastClockSeen": self._clock(),
            "auditSeq": self._audit_seq,
            "auditLastHash": self._audit_last_hash,
        }

    def _compute_state_mac(self, state_without_mac: dict) -> str:
        canonical = json.dumps(state_without_mac, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return hmac.new(self._state_mac_key, canonical, hashlib.sha256).hexdigest()

    def _purge_all_store_clip_files(self) -> int:
        purged = 0
        for path in sorted(self.clips_dir.iterdir()):
            try:
                st = os.lstat(str(path))
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if not _STORE_CLIP_FILE_RE.match(path.name):
                continue
            try:
                if _shred_and_unlink(path):
                    purged += 1
            except OSError:
                pass
        _fsync_dir(self.clips_dir)
        return purged

    def _load_state(self) -> dict:
        if not self.state_path.exists():
            return self._fresh_state()
        try:
            raw_bytes = _read_regular_bytes(self.state_path)
            raw_text = raw_bytes.decode("utf-8")
            data = json.loads(raw_text, object_pairs_hook=_reject_duplicate_keys)
        except (UnicodeDecodeError, json.JSONDecodeError):
            # X3: Unreadable/truncated state.json -> fail closed by purging all staged store clips
            self._purge_all_store_clip_files()
            fresh = self._fresh_state()
            self._state = fresh
            self._save_state()
            return fresh
        except OSError as exc:
            raise EphemeralStoreError(500, "STATE_UNREADABLE", f"Cannot read state.json: {exc}") from exc

        if not isinstance(data, dict):
            raise EphemeralStoreError(500, "STATE_TAMPERED", "state.json root must be a JSON object")

        stored_mac = data.get("stateMac")
        body = {k: v for k, v in data.items() if k != "stateMac"}
        expected_mac = self._compute_state_mac(body)
        if not isinstance(stored_mac, str) or not hmac.compare_digest(stored_mac, expected_mac):
            raise EphemeralStoreError(500, "STATE_TAMPERED", "state.json MAC verification failed")

        clips = body.get("clips")
        revoked_sub = body.get("revokedSubAt")
        revoked_clips = body.get("revokedClips")
        if not isinstance(clips, dict) or not isinstance(revoked_sub, dict) or not isinstance(revoked_clips, dict):
            raise EphemeralStoreError(500, "STATE_TAMPERED", "state.json missing required sections")

        # Strict canonical ID allowlist on every loaded entry (defense-in-depth for F1b)
        for cid, rec in clips.items():
            if not _is_valid_ingest_id(cid) or not isinstance(rec, dict) or rec.get("ingestId") != cid:
                raise EphemeralStoreError(500, "STATE_TAMPERED", f"Invalid clip ID in state.json: {cid!r}")
        for cid in revoked_clips.keys():
            if not _is_valid_ingest_id(cid):
                raise EphemeralStoreError(500, "STATE_TAMPERED", f"Invalid revoked clip ID in state.json: {cid!r}")

        body.setdefault("lastClockSeen", self._clock())
        body.setdefault("auditSeq", 0)
        body.setdefault("auditLastHash", GENESIS_HASH)
        return body

    def _save_state(self) -> None:
        self._state["auditSeq"] = self._audit_seq
        self._state["auditLastHash"] = self._audit_last_hash
        payload = {k: v for k, v in self._state.items() if k != "stateMac"}
        payload["stateMac"] = self._compute_state_mac(payload)
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        _write_atomic(self.state_path, raw, mode=0o600)

    def _load_audit_tail(self) -> Tuple[int, str]:
        if not self.audit_path.exists():
            return 0, GENESIS_HASH
        raw_bytes = _read_regular_bytes(self.audit_path)
        if not raw_bytes:
            return 0, GENESIS_HASH

        raw_lines = raw_bytes.splitlines(keepends=True)
        valid_offset = 0
        prev_hash = GENESIS_HASH
        seq = 0
        truncated = False

        for idx, line_bytes in enumerate(raw_lines):
            stripped = line_bytes.strip()
            if not stripped:
                valid_offset += len(line_bytes)
                continue
            is_last = idx == len(raw_lines) - 1
            try:
                entry = json.loads(stripped.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
                if not isinstance(entry, dict) or entry.get("v") != 2 or entry.get("seq") != seq + 1:
                    raise ValueError("bad seq")
                if entry.get("prevHash") != prev_hash:
                    raise ValueError("bad prevHash")
                stored_hash = entry.get("lineHash")
                body = {k: v for k, v in entry.items() if k != "lineHash"}
                if not isinstance(stored_hash, str) or not hmac.compare_digest(stored_hash, _audit_line_hash(body)):
                    raise ValueError("bad lineHash")
                stored_mac = entry.get("lineMac")
                body_no_mac = {k: v for k, v in body.items() if k != "lineMac"}
                if not isinstance(stored_mac, str) or not hmac.compare_digest(
                    stored_mac, _audit_line_mac(self._audit_mac_key, body_no_mac)
                ):
                    raise ValueError("bad lineMac")
                seq = int(entry["seq"])
                prev_hash = stored_hash
                valid_offset += len(line_bytes)
            except Exception:
                if is_last:
                    # X3: Drop incomplete/torn trailing line written before a crash
                    truncated = True
                    break
                raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"Corrupt audit line {idx + 1}")

        if truncated:
            fd = os.open(str(self.audit_path), os.O_WRONLY | _O_NOFOLLOW)
            try:
                os.ftruncate(fd, valid_offset)
                os.fsync(fd)
            finally:
                os.close(fd)

        return seq, prev_hash

    def verify_audit(
        self,
        *,
        now: Optional[float] = None,
        forbidden_raw_tokens: Optional[List[str]] = None,
    ) -> Dict[str, object]:
        """Verify audit log integrity against keyed MACs and the authenticated state anchor."""
        with self._thread_lock:
            return verify_audit_log(
                self.audit_path,
                max_ttl_sec=MAX_TTL_SEC,
                now=now,
                forbidden_raw_tokens=forbidden_raw_tokens,
                audit_salt=self.audit_salt,
                expected_seq=self._audit_seq,
                expected_last_hash=self._audit_last_hash,
            )

    def _salted_ref(self, value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        return hmac.new(self.audit_salt, value.encode("utf-8"), hashlib.sha256).hexdigest()[:32]

    def _append_audit(
        self,
        *,
        event: str,
        reason: Optional[str],
        ingest_id: Optional[str],
        sub_hash: Optional[str],
        size_bytes: int,
        staged_at: Optional[float],
        nuked_at: Optional[float],
        receipt_hash: Optional[str],
    ) -> str:
        next_seq = self._audit_seq + 1
        body = {
            "v": 2,
            "seq": next_seq,
            "event": event,
            "reason": reason,
            "ingestRef": self._salted_ref(ingest_id),
            "subRef": self._salted_ref(sub_hash),
            "sizeBytes": int(size_bytes),
            "stagedHour": _coarse_utc_hour(staged_at) if staged_at is not None else None,
            "nukedHour": _coarse_utc_hour(nuked_at) if nuked_at is not None else None,
            "receiptHash": receipt_hash,
            "prevHash": self._audit_last_hash,
        }
        body["lineMac"] = _audit_line_mac(self._audit_mac_key, body)
        line_hash = _audit_line_hash(body)
        body["lineHash"] = line_hash
        line = (json.dumps(body, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(str(self.audit_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND | _O_NOFOLLOW, 0o600)
        try:
            _write_all(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
        # X2b: Advance sequence & tail hash ONLY after durable write + fsync succeed
        self._audit_seq = next_seq
        self._audit_last_hash = line_hash
        self._state["auditSeq"] = next_seq
        self._state["auditLastHash"] = line_hash
        return line_hash

    def _clip_paths(self, ingest_id: str) -> Tuple[Path, Path]:
        cid = _require_valid_ingest_id(ingest_id)
        return self.clips_dir / f"{cid}.enc", self.clips_dir / f"{cid}.key"

    def _active_usage(self, sub_hash: Optional[str] = None) -> Tuple[int, int, int]:
        count = 0
        total_bytes = 0
        sub_count = 0
        for rec in self._state["clips"].values():
            if rec["state"] in ("STAGED", "LEASED"):
                count += 1
                total_bytes += int(rec["sizeBytes"])
                if sub_hash is not None and rec.get("subHash") == sub_hash:
                    sub_count += 1
        return count, total_bytes, sub_count

    def _check_clock_and_nuke_on_rollback(self, now: float) -> int:
        last_seen = float(self._state.get("lastClockSeen", now))
        if now < (last_seen - CLOCK_BACKWARD_TOLERANCE_SEC):
            # T3a: Wall clock moved backwards -> fail closed by nuking all live clips
            nuked = 0
            for cid in list(self._state["clips"].keys()):
                rec = self._state["clips"][cid]
                if rec["state"] in ("STAGED", "LEASED", "NUKING"):
                    try:
                        self._nuke_clip(rec, reason="CLOCK_ROLLBACK", receipt_hash=None)
                        nuked += 1
                    except OSError:
                        pass
            return nuked
        if now > last_seen:
            self._state["lastClockSeen"] = now
        return 0

    def _enqueue_archive_revocation(self, *, sub_ref: str, ingest_id: str, revoked_at: float) -> None:
        queue: List[dict] = []
        if self.revocations_path.exists():
            try:
                loaded = json.loads(_read_regular_bytes(self.revocations_path).decode("utf-8"))
                if isinstance(loaded, list):
                    queue = loaded
            except (OSError, ValueError):
                queue = []
        entry = {
            "subRef": sub_ref,
            "ingestId": ingest_id,
            "revokedAt": revoked_at,
        }
        if entry not in queue:
            queue.append(entry)
            _write_atomic(
                self.revocations_path,
                json.dumps(queue, separators=(",", ":"), sort_keys=True).encode("utf-8"),
                mode=0o600,
            )

    def _nuke_clip(self, rec: dict, *, reason: str, receipt_hash: Optional[str]) -> str:
        now = self._clock()
        ingest_id = _require_valid_ingest_id(rec["ingestId"])
        sub_hash = rec.get("subHash")
        sub_ref = rec.get("subRef") or self._salted_ref(sub_hash)
        enc_path, key_path = self._clip_paths(ingest_id)

        delete_errors: List[OSError] = []
        for path in (key_path, enc_path):
            try:
                _shred_and_unlink(path)
            except OSError as exc:
                delete_errors.append(exc)
        _fsync_dir(self.clips_dir)

        if delete_errors:
            raise delete_errors[0]

        chain_hash = self._append_audit(
            event="NUKED",
            reason=reason,
            ingest_id=ingest_id,
            sub_hash=sub_hash,
            size_bytes=int(rec["sizeBytes"]),
            staged_at=rec.get("stagedAt"),
            nuked_at=now,
            receipt_hash=receipt_hash,
        )

        # Retain minimal tombstone metadata only; strip subHash, shredShareSealed, and active lease fields
        self._state["clips"][ingest_id] = {
            "ingestId": ingest_id,
            "state": "NUKED",
            "reason": reason,
            "receiptHash": receipt_hash,
            "tombstoneChainHash": chain_hash,
            "nukedAt": now,
            "sizeBytes": int(rec["sizeBytes"]),
            "subRef": sub_ref,
        }
        self._save_state()
        return chain_hash

    def recover_on_startup(self) -> Dict[str, int]:
        """Replay pending revocations/nukes, close missing-file entries, sweep store orphans, and expire TTLs."""
        with self._thread_lock:
            now = self._clock()
            self._check_clock_and_nuke_on_rollback(now)

            # 1. Finalize any in-flight NUKING records from a crash during ack_delete (X1b)
            for cid in list(self._state["clips"].keys()):
                rec = self._state["clips"][cid]
                if rec["state"] == "NUKING":
                    try:
                        self._nuke_clip(
                            rec,
                            reason=str(rec.get("pendingReason") or "RECOVERY_NUKE"),
                            receipt_hash=rec.get("pendingReceiptHash"),
                        )
                    except OSError:
                        pass

            # 2. Complete any saved revocations interrupted by a crash (X1a)
            for sub_hash, rev_ts in list(self._state["revokedSubAt"].items()):
                sub_ref = self._salted_ref(sub_hash)
                if sub_ref:
                    self._enqueue_archive_revocation(sub_ref=sub_ref, ingest_id="*", revoked_at=float(rev_ts))
                for cid in list(self._state["clips"].keys()):
                    rec = self._state["clips"][cid]
                    if rec["state"] in ("STAGED", "LEASED") and rec.get("subHash") == sub_hash:
                        clip_iat = float(rec.get("tokenIat", rec.get("stagedAt", 0.0)))
                        if clip_iat <= float(rev_ts):
                            try:
                                self._nuke_clip(rec, reason="USER_REVOKED", receipt_hash=None)
                            except OSError:
                                pass

            for cid, rev_ts in list(self._state["revokedClips"].items()):
                rec = self._state["clips"].get(cid)
                if rec and rec["state"] in ("STAGED", "LEASED"):
                    try:
                        self._nuke_clip(rec, reason="USER_REVOKED", receipt_hash=None)
                    except OSError:
                        pass

            # 3. Close any STAGED/LEASED entries whose clip files are missing on disk (X1b, Q2)
            for cid in list(self._state["clips"].keys()):
                rec = self._state["clips"][cid]
                if rec["state"] in ("STAGED", "LEASED"):
                    enc_path, key_path = self._clip_paths(cid)
                    enc_ok = False
                    key_ok = False
                    try:
                        enc_ok = stat.S_ISREG(os.lstat(str(enc_path)).st_mode)
                    except FileNotFoundError:
                        enc_ok = False
                    try:
                        key_ok = stat.S_ISREG(os.lstat(str(key_path)).st_mode)
                    except FileNotFoundError:
                        key_ok = False
                    if not (enc_ok and key_ok):
                        try:
                            self._nuke_clip(rec, reason="MISSING_FILES", receipt_hash=None)
                        except OSError:
                            pass

            # 4. Sweep ONLY store-owned regular orphan files in clips/ (F2a, F2c, F2d)
            active_ids = {
                cid for cid, rec in self._state["clips"].items()
                if rec["state"] in ("STAGED", "LEASED")
            }
            orphans_cleaned = 0
            for path in sorted(self.clips_dir.iterdir()):
                try:
                    st = os.lstat(str(path))
                except FileNotFoundError:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                name = path.name
                if not _STORE_CLIP_FILE_RE.match(name):
                    continue
                is_orphan = False
                if name.endswith(".part"):
                    is_orphan = True
                elif name.endswith(".enc") or name.endswith(".key"):
                    cid = name.rsplit(".", 1)[0]
                    if cid not in active_ids:
                        is_orphan = True
                if is_orphan:
                    size = st.st_size
                    try:
                        if _shred_and_unlink(path):
                            self._append_audit(
                                event="ORPHAN_CLEANED",
                                reason="STARTUP_SWEEP",
                                ingest_id=name,
                                sub_hash=None,
                                size_bytes=size,
                                staged_at=None,
                                nuked_at=self._clock(),
                                receipt_hash=None,
                            )
                            orphans_cleaned += 1
                    except OSError:
                        pass

            _fsync_dir(self.clips_dir)
            sweep_res = self.sweep_expired()
            return {
                "orphansCleaned": orphans_cleaned,
                "expiredNuked": sweep_res["expiredNuked"],
                "leasesReverted": sweep_res["leasesReverted"],
            }

    def stage_clip(
        self,
        mrxr_bytes: bytes,
        *,
        sub_hash: str,
        token_iat: float,
        consent_scope: str = "rppg_replay_v1",
    ) -> Dict[str, object]:
        """Validate MRXR v1 payload, split-key envelope-encrypt, and stage atomically."""
        if not _is_finite_number(token_iat):
            raise InvalidClipError("token_iat must be a finite timestamp")
        if not isinstance(sub_hash, str) or not sub_hash:
            raise InvalidClipError("sub_hash must be a non-empty string")
        if not isinstance(consent_scope, str) or not consent_scope:
            raise InvalidClipError("consent_scope must be a non-empty string")

        with self._thread_lock:
            now = self._clock()
            self.sweep_expired()

            # Fast-path revocation check BEFORE expensive validation/encryption
            revoked_at = self._state["revokedSubAt"].get(sub_hash)
            if revoked_at is not None and float(token_iat) <= float(revoked_at):
                raise RevokedError("Upload token issued at or before user consent revocation")

            if len(mrxr_bytes) > MAX_MRXR_BYTES:
                raise InvalidClipError(
                    f"Payload {len(mrxr_bytes)} exceeds 16 MiB limit", status=413
                )

            active_count, active_bytes, sub_count = self._active_usage(sub_hash=sub_hash)
            if sub_count >= self.max_clips_per_sub:
                raise StorageQuotaError("Per-subject staging quota exceeded; refusing upload fail-closed")
            if active_count >= self.max_staged_clips or (active_bytes + len(mrxr_bytes)) > self.max_staged_bytes:
                raise StorageQuotaError("Staging quota exceeded; refusing upload fail-closed")

            # Q1b: Check available filesystem free space before writing
            try:
                free_bytes = shutil.disk_usage(self.clips_dir).free
            except OSError:
                free_bytes = len(mrxr_bytes) + 4096
            if free_bytes < len(mrxr_bytes) + 4096:
                raise StorageQuotaError("Insufficient free disk space for staging clip")

        # Strict MRXR v1 fail-closed validation outside state lock (allows concurrent/re-entrant revoke)
        try:
            summary = validate_mrxr(mrxr_bytes)
        except MrxrError as exc:
            raise InvalidClipError(f"Rejected invalid MRXR v1 clip: {exc}", status=415) from exc

        ingest_id = secrets.token_hex(16)
        enc_path, key_path = self._clip_paths(ingest_id)
        puller_share = bytearray(secrets.token_bytes(32))
        shred_share = bytearray(secrets.token_bytes(32))
        dek = bytearray(_derive_split_dek(bytes(puller_share), bytes(shred_share), ingest_id))
        try:
            plaintext_sha256 = hashlib.sha256(mrxr_bytes).hexdigest()
            enc_bytes = encrypt_envelope_chunks(bytes(dek), ingest_id, mrxr_bytes)
            ciphertext_sha256 = hashlib.sha256(enc_bytes).hexdigest()
            key_bytes = wrap_dek_x25519(bytes(puller_share), self.puller_x25519_pub, ingest_id)
            shred_nonce = secrets.token_bytes(16)
            shred_ct = aead_seal(
                self._shred_wrap_key,
                shred_nonce,
                f"mirrxor/v2/shred|{ingest_id}".encode("ascii"),
                bytes(shred_share),
            )
            shred_share_sealed = (shred_nonce + shred_ct).hex()

            _write_atomic(enc_path, enc_bytes, mode=0o600)
            _write_atomic(key_path, key_bytes, mode=0o600)
        except OSError as exc:
            _shred_and_unlink(enc_path)
            _shred_and_unlink(key_path)
            if exc.errno == errno.ENOSPC:
                raise StorageQuotaError("Disk full while staging clip") from exc
            raise EphemeralStoreError(500, "IO_ERROR", f"Failed writing staged clip: {exc}") from exc
        except Exception:
            _shred_and_unlink(enc_path)
            _shred_and_unlink(key_path)
            raise
        finally:
            _zero_bytearray(puller_share)
            _zero_bytearray(shred_share)
            _zero_bytearray(dek)

        with self._thread_lock:
            now = self._clock()
            # R2: Re-check revocation atomically right before committing clip state!
            revoked_at = self._state["revokedSubAt"].get(sub_hash)
            if revoked_at is not None and float(token_iat) <= float(revoked_at):
                _shred_and_unlink(enc_path)
                _shred_and_unlink(key_path)
                _fsync_dir(self.clips_dir)
                raise RevokedError("Upload revoked before commit")

            active_count, active_bytes, sub_count = self._active_usage(sub_hash=sub_hash)
            if (
                sub_count >= self.max_clips_per_sub
                or active_count >= self.max_staged_clips
                or (active_bytes + len(mrxr_bytes)) > self.max_staged_bytes
            ):
                _shred_and_unlink(enc_path)
                _shred_and_unlink(key_path)
                _fsync_dir(self.clips_dir)
                raise StorageQuotaError("Staging quota exceeded; refusing upload fail-closed")

            expires_at = now + self.ttl_sec
            hard_expires_at = min(now + MAX_TTL_SEC, expires_at + self.lease_ttl_sec)
            sub_ref = self._salted_ref(sub_hash)
            self._state["clips"][ingest_id] = {
                "ingestId": ingest_id,
                "state": "STAGED",
                "subHash": sub_hash,
                "subRef": sub_ref,
                "consentScope": consent_scope,
                "tokenIat": float(token_iat),
                "sizeBytes": len(mrxr_bytes),
                "ciphertextBytes": len(enc_bytes),
                "plaintextSha256": plaintext_sha256,
                "ciphertextSha256": ciphertext_sha256,
                "shredShareSealed": shred_share_sealed,
                "profile": summary["header"].profile,
                "frameCount": summary["header"].frame_count,
                "stagedAt": now,
                "expiresAt": expires_at,
                "hardExpiresAt": hard_expires_at,
                "leaseId": None,
                "leaseExpiresAt": None,
                "leaseAttempts": 0,
                "lastLeasedAt": 0.0,
                "reason": None,
                "receiptHash": None,
                "tombstoneChainHash": None,
                "nukedAt": None,
            }
            if now > float(self._state.get("lastClockSeen", 0.0)):
                self._state["lastClockSeen"] = now

            try:
                self._save_state()
                self._append_audit(
                    event="STAGED",
                    reason=None,
                    ingest_id=ingest_id,
                    sub_hash=sub_hash,
                    size_bytes=len(mrxr_bytes),
                    staged_at=now,
                    nuked_at=None,
                    receipt_hash=None,
                )
            except OSError as exc:
                # X2a/X2b: Roll back in-memory state and staged files cleanly on ENOSPC/IO error
                self._state["clips"].pop(ingest_id, None)
                try:
                    _shred_and_unlink(enc_path)
                    _shred_and_unlink(key_path)
                    _fsync_dir(self.clips_dir)
                except OSError:
                    pass
                try:
                    self._save_state()
                except OSError:
                    pass
                if exc.errno == errno.ENOSPC:
                    raise StorageQuotaError("Disk full while committing clip state") from exc
                raise EphemeralStoreError(500, "IO_ERROR", f"Failed committing clip state: {exc}") from exc

            # Best-effort anchor update for the newly appended STAGED audit line
            try:
                self._save_state()
            except OSError:
                pass

            return {
                "ok": True,
                "ingestId": ingest_id,
                "state": "STAGED",
                "subRef": sub_ref,
                "consentScope": consent_scope,
                "plaintextSha256": plaintext_sha256,
                "ciphertextSha256": ciphertext_sha256,
                "stagedHour": _coarse_utc_hour(now),
                "expiresAt": expires_at,
            }

    def sweep_expired(self) -> Dict[str, int]:
        """Enforce clock-rollback fail-closed nuke, TTL auto-expiry, and lease timeout recovery."""
        with self._thread_lock:
            now = self._clock()
            expired_nuked = self._check_clock_and_nuke_on_rollback(now)
            leases_reverted = 0
            delete_failures = 0
            state_dirty = False

            for ingest_id in list(self._state["clips"].keys()):
                rec = self._state["clips"][ingest_id]
                st = rec["state"]
                if st not in ("STAGED", "LEASED"):
                    continue

                # T3b: Apply tighter configured ttl_sec to already-staged clips as well
                staged_at = float(rec["stagedAt"])
                eff_expires = min(float(rec["expiresAt"]), staged_at + self.ttl_sec)
                eff_hard_expires = min(
                    float(rec["hardExpiresAt"]),
                    staged_at + MAX_TTL_SEC,
                    eff_expires + self.lease_ttl_sec,
                )

                if st == "STAGED" and now >= eff_expires:
                    try:
                        self._nuke_clip(rec, reason="TTL_EXPIRED", receipt_hash=None)
                        expired_nuked += 1
                    except OSError:
                        # F3: Never let one undeletable file block expiry of other clips
                        delete_failures += 1
                elif st == "LEASED":
                    if now >= eff_hard_expires:
                        try:
                            self._nuke_clip(rec, reason="TTL_EXPIRED", receipt_hash=None)
                            expired_nuked += 1
                        except OSError:
                            delete_failures += 1
                    elif now >= float(rec["leaseExpiresAt"]):
                        if now >= eff_expires:
                            try:
                                self._nuke_clip(rec, reason="TTL_EXPIRED", receipt_hash=None)
                                expired_nuked += 1
                            except OSError:
                                delete_failures += 1
                        else:
                            rec["state"] = "STAGED"
                            rec["leaseId"] = None
                            rec["leaseExpiresAt"] = None
                            leases_reverted += 1
                            state_dirty = True

            if state_dirty:
                self._save_state()
            return {
                "expiredNuked": expired_nuked,
                "leasesReverted": leases_reverted,
                "deleteFailures": delete_failures,
            }

    def list_staged(self) -> List[Dict[str, object]]:
        with self._thread_lock:
            self.sweep_expired()
            rows = []
            for rec in self._state["clips"].values():
                if rec["state"] in ("STAGED", "LEASED"):
                    rows.append(
                        {
                            "ingestId": rec["ingestId"],
                            "state": rec["state"],
                            "subRef": rec.get("subRef") or self._salted_ref(rec.get("subHash")),
                            "consentScope": rec.get("consentScope", "rppg_replay_v1"),
                            "sizeBytes": rec["sizeBytes"],
                            "stagedAt": rec["stagedAt"],
                            "expiresAt": rec["expiresAt"],
                        }
                    )
            rows.sort(key=lambda r: r["stagedAt"])
            return rows

    def lease_next(self, ingest_id: Optional[str] = None) -> Optional[Dict[str, object]]:
        """Atomically lease the next STAGED clip, moving previously failing clips to the back."""
        if ingest_id is not None and not _is_valid_ingest_id(ingest_id):
            return None
        with self._thread_lock:
            self.sweep_expired()
            now = self._clock()
            candidates = [
                rec for rec in self._state["clips"].values()
                if rec["state"] == "STAGED" and (ingest_id is None or rec["ingestId"] == ingest_id)
            ]
            if not candidates:
                return None
            # Q2: Prioritize unattempted clips; push clips whose prior lease failed/timed out to the back
            candidates.sort(
                key=lambda r: (
                    int(r.get("leaseAttempts", 0)),
                    float(r.get("lastLeasedAt", 0.0)),
                    float(r["stagedAt"]),
                )
            )
            rec = candidates[0]
            lease_id = secrets.token_hex(16)
            rec["state"] = "LEASED"
            rec["leaseId"] = lease_id
            rec["leaseExpiresAt"] = now + self.lease_ttl_sec
            rec["leaseAttempts"] = int(rec.get("leaseAttempts", 0)) + 1
            rec["lastLeasedAt"] = now
            self._save_state()
            return {
                "ingestId": rec["ingestId"],
                "leaseId": lease_id,
                "subRef": rec.get("subRef") or self._salted_ref(rec.get("subHash")),
                "consentScope": rec.get("consentScope", "rppg_replay_v1"),
                "ciphertextSha256": rec["ciphertextSha256"],
                "plaintextSha256": rec["plaintextSha256"],
                "sizeBytes": rec["sizeBytes"],
                "stagedAtBucket": _coarse_utc_hour(rec["stagedAt"]),
                "expiresAt": rec["expiresAt"],
                "leaseExpiresAt": rec["leaseExpiresAt"],
            }

    def pull_clip(self, ingest_id: str, lease_id: str) -> Tuple[bytes, bytes, Dict[str, object]]:
        """Return encrypted (.key, .enc) bytes and wrapped split-key share for an actively leased clip."""
        if not _is_valid_ingest_id(ingest_id):
            raise LeaseError("Invalid ingestId", status=404)
        with self._thread_lock:
            self.sweep_expired()
            rec = self._state["clips"].get(ingest_id)
            if rec is None:
                raise LeaseError(f"Unknown ingestId: {ingest_id}", status=404)
            if rec["state"] == "NUKED":
                raise GoneError("Clip already nuked", receipt_hash=rec.get("receiptHash"))
            if rec["state"] != "LEASED" or rec.get("leaseId") != lease_id:
                raise LeaseError("Clip is not actively leased with this leaseId", status=409)
            enc_path, key_path = self._clip_paths(ingest_id)
            try:
                key_bytes = _read_regular_bytes(key_path)
                enc_bytes = _read_regular_bytes(enc_path)
            except OSError as exc:
                # X1b/Q2: Close broken entry whose files disappeared so it cannot block the queue
                try:
                    self._nuke_clip(rec, reason="MISSING_FILES", receipt_hash=None)
                except OSError:
                    pass
                raise GoneError("Encrypted clip files missing") from exc

            meta: Dict[str, object] = {
                "ingestId": ingest_id,
                "leaseId": lease_id,
                "subRef": rec.get("subRef") or self._salted_ref(rec.get("subHash")),
                "consentScope": rec.get("consentScope", "rppg_replay_v1"),
                "ciphertextSha256": rec["ciphertextSha256"],
                "plaintextSha256": rec["plaintextSha256"],
            }

            sealed_hex = rec.get("shredShareSealed")
            if isinstance(sealed_hex, str) and sealed_hex:
                sealed = bytes.fromhex(sealed_hex)
                shred_share = bytearray(
                    aead_open(
                        self._shred_wrap_key,
                        sealed[:16],
                        f"mirrxor/v2/shred|{ingest_id}".encode("ascii"),
                        sealed[16:],
                    )
                )
                try:
                    meta["shredShareWrapped"] = wrap_dek_x25519(
                        bytes(shred_share), self.puller_x25519_pub, f"{ingest_id}|shred"
                    ).hex()
                finally:
                    _zero_bytearray(shred_share)

            return key_bytes, enc_bytes, meta

    def ack_delete(self, receipt: dict) -> Dict[str, object]:
        """Verify Ed25519 pull-ack receipt and atomically delete the staged clip and shred share."""
        required_keys = (
            "v",
            "ingestId",
            "leaseId",
            "ciphertextSha256",
            "plaintextSha256",
            "ackedAt",
            "pullerKeyId",
            "sig",
        )
        if not isinstance(receipt, dict) or any(k not in receipt for k in required_keys):
            raise ReceiptVerificationError("Missing required receipt fields")
        if receipt["v"] != 2 or isinstance(receipt["v"], bool):
            raise ReceiptVerificationError(f"Unsupported receipt version: {receipt['v']}")

        # K4c: Strict type and ASCII validation before touching canonicalization or crypto
        acked_at = receipt["ackedAt"]
        if isinstance(acked_at, bool) or not isinstance(acked_at, int):
            raise ReceiptVerificationError("Receipt ackedAt must be an integer")
        for field in ("ingestId", "leaseId", "ciphertextSha256", "plaintextSha256", "pullerKeyId", "sig"):
            if not _is_ascii_str(receipt[field]):
                raise ReceiptVerificationError(f"Receipt field {field} must be an ASCII string")

        ingest_id = receipt["ingestId"]
        if not _is_valid_ingest_id(ingest_id):
            raise ReceiptVerificationError("Invalid ingestId format in receipt")

        # K4a: Reject non-canonical base64url encodings of the signature
        sig_bytes = _b64url_decode_strict(receipt["sig"])

        msg = canonical_receipt_message(receipt)
        if not ed25519_verify(self.puller_ed25519_pub, msg, sig_bytes):
            raise ReceiptVerificationError("Ed25519 receipt signature verification failed")
        if receipt["pullerKeyId"] != self.puller_key_id:
            raise ReceiptVerificationError("Unknown pullerKeyId")

        receipt_hash = compute_receipt_hash(receipt)

        with self._thread_lock:
            rec = self._state["clips"].get(ingest_id)
            if rec is None:
                raise ReceiptVerificationError("Unknown ingestId")

            # Crash-safety idempotency: duplicate retry after successful nuke returns 200-equivalent
            if rec["state"] == "NUKED":
                if rec.get("reason") == "PULLED_VERIFIED" and rec.get("receiptHash") == receipt_hash:
                    return {
                        "ok": True,
                        "state": "NUKED",
                        "receiptHash": receipt_hash,
                        "tombstoneChainHash": rec["tombstoneChainHash"],
                        "idempotent": True,
                    }
                raise GoneError(
                    f"Clip already nuked ({rec.get('reason')})", receipt_hash=rec.get("receiptHash")
                )

            if rec["state"] == "NUKING":
                if rec.get("pendingReason") == "PULLED_VERIFIED" and rec.get("pendingReceiptHash") == receipt_hash:
                    chain_hash = self._nuke_clip(rec, reason="PULLED_VERIFIED", receipt_hash=receipt_hash)
                    return {
                        "ok": True,
                        "state": "NUKED",
                        "receiptHash": receipt_hash,
                        "tombstoneChainHash": chain_hash,
                        "idempotent": False,
                    }
                raise GoneError(f"Clip is already being nuked ({rec.get('pendingReason')})")

            self.sweep_expired()
            rec = self._state["clips"][ingest_id]
            if rec["state"] == "NUKED":
                raise GoneError(
                    f"Clip expired before ack ({rec.get('reason')})", receipt_hash=rec.get("receiptHash")
                )
            if rec["state"] != "LEASED":
                raise ReceiptVerificationError(f"Clip is in state {rec['state']}, not LEASED")
            if not hmac.compare_digest(receipt["leaseId"], str(rec["leaseId"])):
                raise ReceiptVerificationError("Receipt leaseId does not match active lease")
            if not hmac.compare_digest(receipt["ciphertextSha256"], str(rec["ciphertextSha256"])):
                raise ReceiptVerificationError("Receipt ciphertextSha256 mismatch")
            if not hmac.compare_digest(receipt["plaintextSha256"], str(rec["plaintextSha256"])):
                raise ReceiptVerificationError("Receipt plaintextSha256 mismatch")

            # X1b: Persist durable NUKING intent BEFORE unlinking files so crash recovery preserves receiptHash
            rec["state"] = "NUKING"
            rec["pendingReason"] = "PULLED_VERIFIED"
            rec["pendingReceiptHash"] = receipt_hash
            self._save_state()

            chain_hash = self._nuke_clip(rec, reason="PULLED_VERIFIED", receipt_hash=receipt_hash)
            return {
                "ok": True,
                "state": "NUKED",
                "receiptHash": receipt_hash,
                "tombstoneChainHash": chain_hash,
                "idempotent": False,
            }

    def revoke(
        self,
        *,
        sub_hash: str,
        revoked_at: Optional[float] = None,
        ingest_id: Optional[str] = None,
    ) -> Dict[str, object]:
        """Durably propagate archive revocation, record cutoff, and nuke matching STAGED/LEASED clips."""
        # R1b: Require explicit finite revocation timestamp from authoritative source
        if revoked_at is None or not _is_finite_number(revoked_at):
            raise ConfigError("revoked_at timestamp is required and must be a finite number")
        if not isinstance(sub_hash, str) or not sub_hash:
            raise InvalidClipError("sub_hash must be a non-empty string")
        if ingest_id is not None:
            _require_valid_ingest_id(ingest_id)

        ts = float(revoked_at)

        with self._thread_lock:
            sub_ref = self._salted_ref(sub_hash)
            assert sub_ref is not None

            # R4: Verify ownership before revoking or queueing deletion of a specific clip ID
            if ingest_id is not None:
                target = self._state["clips"].get(ingest_id)
                if target is None:
                    raise LeaseError(f"Unknown ingestId: {ingest_id}", status=404)
                owner_ref = target.get("subRef") or self._salted_ref(target.get("subHash"))
                if not isinstance(owner_ref, str) or not hmac.compare_digest(owner_ref, sub_ref):
                    raise RevokedError("Cannot revoke clip owned by another subject")

            # X1a + R3b: Write salted zero-PII archive deletion order FIRST (before state.json)
            self._enqueue_archive_revocation(
                sub_ref=sub_ref,
                ingest_id=ingest_id if ingest_id is not None else "*",
                revoked_at=ts,
            )

            if ingest_id is None:
                prev = self._state["revokedSubAt"].get(sub_hash)
                self._state["revokedSubAt"][sub_hash] = max(ts, float(prev)) if prev is not None else ts
            else:
                self._state["revokedClips"][ingest_id] = ts
            self._save_state()

            nuked_ids: List[str] = []
            for cid in list(self._state["clips"].keys()):
                rec = self._state["clips"][cid]
                if rec["state"] not in ("STAGED", "LEASED"):
                    continue
                if rec.get("subHash") != sub_hash:
                    continue
                if ingest_id is not None and cid != ingest_id:
                    continue
                self._nuke_clip(rec, reason="USER_REVOKED", receipt_hash=None)
                nuked_ids.append(cid)

            return {"ok": True, "nukedCount": len(nuked_ids), "nukedIngestIds": nuked_ids}

    def get_clip_state(self, ingest_id: str) -> Optional[dict]:
        with self._thread_lock:
            return self._state["clips"].get(ingest_id)


# ---------------------------------------------------------------------------
# Offline Puller (Holds Private X25519 + Ed25519 Keys; Never Shared With Server)
# ---------------------------------------------------------------------------

class OfflinePuller:
    """Offline Studio Puller holding X25519 decrypt key and Ed25519 receipt signing key."""

    def __init__(
        self,
        archive_dir: Path | str,
        *,
        x25519_priv: Optional[bytes] = None,
        ed25519_seed: Optional[bytes] = None,
        puller_key_id: str = "studio-pull-2026q4",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.archive_dir = Path(archive_dir)
        self.archive_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(str(self.archive_dir), 0o700)

        if x25519_priv is None:
            self._x25519_priv, self.x25519_pub = x25519_keygen()
        else:
            self._x25519_priv = bytes(x25519_priv)
            self.x25519_pub = x25519_raw(self._x25519_priv, _X25519_BASEPOINT)

        if ed25519_seed is None:
            self._ed25519_seed, self.ed25519_pub = ed25519_keygen()
        else:
            self._ed25519_seed = bytes(ed25519_seed)
            self.ed25519_pub = ed25519_public_key(self._ed25519_seed)

        self.puller_key_id = puller_key_id
        self._clock = clock
        self.archived_sub_refs: Dict[str, str] = {}

    def build_signed_receipt(
        self,
        *,
        ingest_id: str,
        lease_id: str,
        ciphertext_sha256: str,
        plaintext_sha256: str,
        acked_at: Optional[int] = None,
    ) -> dict:
        receipt = {
            "v": 2,
            "ingestId": ingest_id,
            "leaseId": lease_id,
            "ciphertextSha256": ciphertext_sha256,
            "plaintextSha256": plaintext_sha256,
            "ackedAt": int(self._clock()) if acked_at is None else int(acked_at),
            "pullerKeyId": self.puller_key_id,
        }
        sig = ed25519_sign(self._ed25519_seed, canonical_receipt_message(receipt))
        receipt["sig"] = _b64url_encode(sig)
        return receipt

    def decrypt_and_verify(
        self,
        *,
        ingest_id: str,
        key_bytes: bytes,
        enc_bytes: bytes,
        expected_ciphertext_sha256: str,
        expected_plaintext_sha256: str,
        shred_share_wrapped: Optional[str] = None,
    ) -> bytes:
        cid = _require_valid_ingest_id(ingest_id)
        actual_ct_hash = hashlib.sha256(enc_bytes).hexdigest()
        if not hmac.compare_digest(actual_ct_hash, expected_ciphertext_sha256):
            raise CryptoError("Downloaded ciphertext SHA-256 mismatch")

        puller_share = unwrap_dek_x25519(key_bytes, self._x25519_priv, cid)
        if shred_share_wrapped is not None:
            try:
                wrapped_bytes = bytes.fromhex(shred_share_wrapped)
            except ValueError as exc:
                raise CryptoError("Malformed shredShareWrapped hex") from exc
            shred_share = unwrap_dek_x25519(wrapped_bytes, self._x25519_priv, f"{cid}|shred")
            dek = _derive_split_dek(puller_share, shred_share, cid)
        else:
            dek = puller_share

        plaintext = decrypt_envelope_chunks(dek, cid, enc_bytes)
        actual_pt_hash = hashlib.sha256(plaintext).hexdigest()
        if not hmac.compare_digest(actual_pt_hash, expected_plaintext_sha256):
            raise CryptoError("Decrypted plaintext SHA-256 mismatch")
        # Full MRXR v1 decode verification prior to acknowledging delete
        decode_mrxr(plaintext)
        return plaintext

    def pull_and_ack(self, store: EphemeralStagingStore, ingest_id: Optional[str] = None) -> Optional[dict]:
        """Execute full atomic lease -> pull -> decrypt/verify -> exclusive archive fsync -> ack-delete cycle."""
        lease = store.lease_next(ingest_id=ingest_id)
        if lease is None:
            return None
        # F1c: Reject any receiver-supplied ID that is not strictly 32 lowercase hex characters
        cid = _require_valid_ingest_id(lease.get("ingestId"))
        key_bytes, enc_bytes, meta = store.pull_clip(cid, lease["leaseId"])
        shred_share_wrapped = meta.get("shredShareWrapped") if isinstance(meta, dict) else None
        plaintext = self.decrypt_and_verify(
            ingest_id=cid,
            key_bytes=key_bytes,
            enc_bytes=enc_bytes,
            expected_ciphertext_sha256=lease["ciphertextSha256"],
            expected_plaintext_sha256=lease["plaintextSha256"],
            shred_share_wrapped=shred_share_wrapped if isinstance(shred_share_wrapped, str) else None,
        )
        out_path = self.archive_dir / f"{cid}.mrxr"
        # F1d: Never overwrite an existing archived clip
        _write_exclusive(out_path, plaintext, mode=0o600)
        receipt = self.build_signed_receipt(
            ingest_id=cid,
            lease_id=lease["leaseId"],
            ciphertext_sha256=lease["ciphertextSha256"],
            plaintext_sha256=lease["plaintextSha256"],
        )
        try:
            ack = store.ack_delete(receipt)
        except GoneError:
            # R3a: Clip was revoked or expired while held by puller -> delete archived copy immediately
            _shred_and_unlink(out_path)
            _fsync_dir(self.archive_dir)
            self.archived_sub_refs.pop(cid, None)
            raise

        sub_ref = lease.get("subRef") or (meta.get("subRef") if isinstance(meta, dict) else None)
        if isinstance(sub_ref, str):
            self.archived_sub_refs[cid] = sub_ref
        return {
            "ingestId": cid,
            "archivePath": str(out_path),
            "subRef": sub_ref,
            "receipt": receipt,
            "ack": ack,
        }
