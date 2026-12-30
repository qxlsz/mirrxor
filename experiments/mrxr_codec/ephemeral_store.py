"""Ephemeral MRXR v1 Staging Store, Crypto-Shredding, Pull-Ack Receipt & Auto-Nuke.

Pure Python 3.9+ stdlib reference prototype implementing Section 5 of
docs/replay-video-privacy-design.md:
- RFC 7748 X25519 per-clip DEK wrapping (zero-knowledge staging: receiver holds
  only the offline puller's X25519 public key and zeroes DEK immediately).
- Chunked 64 KiB authenticated envelope encryption (HKDF-SHA256 + BLAKE2b-CTR +
  HMAC-SHA256 Encrypt-then-MAC with per-chunk AAD and EOF trailer tag).
- RFC 8032 Ed25519 signed pull-ack receipts with strict lease/hash verification
  and post-nuke idempotency.
- Strict fail-closed TTL auto-expiry (default 24h, hard ceiling 72h), startup
  orphan sweep, user revocation propagation, and zero-PII hash-chained audit log.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import struct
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


# ---------------------------------------------------------------------------
# RFC 8032 Ed25519 (pure Python stdlib, extended twisted Edwards coordinates)
# ---------------------------------------------------------------------------

_ED_L = (1 << 252) + 27742317777372353535851937790883648493
_ED_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_ED_I = pow(2, (_P - 1) // 4, _P)  # sqrt(-1) mod p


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
    S = int.from_bytes(sig_bytes[32:], "little")
    if S >= _ED_L:
        return False
    k = int.from_bytes(hashlib.sha512(sig_bytes[:32] + pub_bytes + message).digest(), "little") % _ED_L
    lhs = _ed_scalar_mult(S, _ED_B)
    rhs = _ed_point_add(R, _ed_scalar_mult(k, A))
    # Constant-time encoded comparison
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
        if obj.get("v") != 2 or obj.get("ingestId") != ingest_id:
            raise CryptoError("Key envelope metadata mismatch")
        ephem_pub = bytes.fromhex(obj["ephemPubHex"])
        nonce = bytes.fromhex(obj["nonceHex"])
        wrapped = bytes.fromhex(obj["wrappedDekHex"])
    except (ValueError, KeyError, UnicodeDecodeError) as exc:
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

    # Authenticated EOF sentinel protects against trailing chunk truncation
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
# Receipt Canonicalization & Zero-PII Audit Log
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


def _coarse_utc_hour(ts: float) -> str:
    dt = datetime.fromtimestamp(ts, tz=timezone.utc).replace(minute=0, second=0, microsecond=0)
    return dt.strftime("%Y-%m-%dT%H:00Z")


def _fsync_dir(path: Path) -> None:
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _shred_and_unlink(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        size = path.stat().st_size
        if size > 0:
            with open(path, "r+b") as fh:
                fh.write(bytes(size))
                fh.flush()
                os.fsync(fh.fileno())
    except OSError:
        pass
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


def _write_atomic(path: Path, data: bytes, mode: int = 0o600) -> None:
    part = path.with_name(path.name + ".part")
    fd = os.open(str(part), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(part, path)
    _fsync_dir(path.parent)


def _audit_line_hash(entry_without_hash: dict) -> str:
    canonical = json.dumps(entry_without_hash, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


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
) -> Dict[str, object]:
    """Verify hash-chain integrity, zero-PII invariants, and TTL compliance of audit.ndjson."""
    if not audit_path.exists():
        return {"ok": True, "entries": 0, "openStaged": 0, "lastHash": GENESIS_HASH}

    prev_hash = GENESIS_HASH
    expected_seq = 1
    open_staged: Dict[str, str] = {}
    nuked_refs = set()
    entries = 0

    raw_text = audit_path.read_text(encoding="utf-8")
    if forbidden_raw_tokens:
        for tok in forbidden_raw_tokens:
            if tok and tok in raw_text:
                raise EphemeralStoreError(500, "AUDIT_PII_LEAK", f"Forbidden raw token leaked in audit log")

    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        if not raw_line.strip():
            continue
        if _EMAIL_RE.search(raw_line) or _IPV4_RE.search(raw_line):
            raise EphemeralStoreError(500, "AUDIT_PII_LEAK", f"PII pattern detected on audit line {line_no}")
        entry = json.loads(raw_line)
        if any(k in entry for k in _FORBIDDEN_AUDIT_KEYS):
            raise EphemeralStoreError(500, "AUDIT_PII_LEAK", f"Forbidden key on audit line {line_no}")
        if entry.get("v") != 2 or entry.get("seq") != expected_seq:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"Unexpected version/seq at line {line_no}")
        if entry.get("prevHash") != prev_hash:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"prevHash mismatch at line {line_no}")

        for ts_field in ("stagedHour", "nukedHour"):
            val = entry.get(ts_field)
            if val is not None and not _HOUR_BUCKET_RE.match(val):
                raise EphemeralStoreError(500, "AUDIT_TIMESTAMP_LEAK", f"Non-coarse timestamp in {ts_field}")

        stored_line_hash = entry.get("lineHash")
        body = {k: v for k, v in entry.items() if k != "lineHash"}
        computed = _audit_line_hash(body)
        if stored_line_hash != computed:
            raise EphemeralStoreError(500, "AUDIT_CHAIN_BROKEN", f"lineHash tampered at line {line_no}")

        prev_hash = stored_line_hash
        expected_seq += 1
        entries += 1

        ev = entry.get("event")
        ref = entry.get("ingestRef")
        if ev == "STAGED" and ref:
            open_staged[ref] = entry["stagedHour"]
        elif ev == "NUKED" and ref:
            open_staged.pop(ref, None)
            nuked_refs.add(ref)

    # Check if any staged clip exceeded max_ttl_sec without a terminal NUKED event
    if now is not None:
        for ref, staged_hour in open_staged.items():
            staged_dt = datetime.strptime(staged_hour, "%Y-%m-%dT%H:00Z").replace(tzinfo=timezone.utc)
            # Coarse bucket can be up to 3600s earlier than exact staging time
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
    """Atomic ephemeral staging & auto-nuke state machine."""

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
        clock: Callable[[], float] = time.time,
    ) -> None:
        if ttl_sec <= 0 or ttl_sec > MAX_TTL_SEC:
            raise ConfigError(f"ttl_sec={ttl_sec} violates fail-closed bounds (1..{MAX_TTL_SEC}s)")
        if lease_ttl_sec <= 0 or lease_ttl_sec > 3600:
            raise ConfigError(f"lease_ttl_sec={lease_ttl_sec} out of bounds (1..3600s)")
        if len(puller_x25519_pub) != 32 or len(puller_ed25519_pub) != 32:
            raise ConfigError("Puller X25519 and Ed25519 public keys must be 32 bytes")

        self.root = Path(root_dir)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        self.clips_dir = self.root / "clips"
        self.clips_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.clips_dir, 0o700)

        self.state_path = self.root / "state.json"
        self.audit_path = self.root / "audit.ndjson"
        self.revocations_path = self.root / "pending_archive_revocations.json"

        self.puller_x25519_pub = bytes(puller_x25519_pub)
        self.puller_ed25519_pub = bytes(puller_ed25519_pub)
        self.puller_key_id = puller_key_id
        self.audit_salt = bytes(audit_salt) if audit_salt is not None else secrets.token_bytes(32)
        self.ttl_sec = ttl_sec
        self.lease_ttl_sec = lease_ttl_sec
        self.max_staged_bytes = max_staged_bytes
        self.max_staged_clips = max_staged_clips
        self._clock = clock

        self._state = self._load_state()
        self._audit_seq, self._audit_last_hash = self._load_audit_tail()

    def _load_state(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {
            "v": 2,
            "clips": {},
            "revokedSubAt": {},
            "revokedClips": {},
        }

    def _save_state(self) -> None:
        raw = json.dumps(self._state, separators=(",", ":"), sort_keys=True).encode("utf-8")
        _write_atomic(self.state_path, raw, mode=0o600)

    def _load_audit_tail(self) -> Tuple[int, str]:
        if not self.audit_path.exists():
            return 0, GENESIS_HASH
        lines = [ln for ln in self.audit_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            return 0, GENESIS_HASH
        last = json.loads(lines[-1])
        return int(last["seq"]), str(last["lineHash"])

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
        self._audit_seq += 1
        body = {
            "v": 2,
            "seq": self._audit_seq,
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
        line_hash = _audit_line_hash(body)
        body["lineHash"] = line_hash
        line = (json.dumps(body, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(str(self.audit_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
        self._audit_last_hash = line_hash
        return line_hash

    def _clip_paths(self, ingest_id: str) -> Tuple[Path, Path]:
        return self.clips_dir / f"{ingest_id}.enc", self.clips_dir / f"{ingest_id}.key"

    def _active_usage(self) -> Tuple[int, int]:
        count = 0
        total_bytes = 0
        for rec in self._state["clips"].values():
            if rec["state"] in ("STAGED", "LEASED"):
                count += 1
                total_bytes += int(rec["sizeBytes"])
        return count, total_bytes

    def recover_on_startup(self) -> Dict[str, int]:
        """Sweep orphan .part / unindexed .enc/.key files and expired clips before serving."""
        active_ids = {
            cid for cid, rec in self._state["clips"].items()
            if rec["state"] in ("STAGED", "LEASED")
        }
        orphans_cleaned = 0
        for path in sorted(self.clips_dir.iterdir()):
            if not path.is_file():
                continue
            name = path.name
            is_orphan = False
            if name.endswith(".part"):
                is_orphan = True
            elif name.endswith(".enc") or name.endswith(".key"):
                cid = name.rsplit(".", 1)[0]
                if cid not in active_ids:
                    is_orphan = True
            else:
                is_orphan = True

            if is_orphan:
                size = path.stat().st_size
                _shred_and_unlink(path)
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
    ) -> Dict[str, object]:
        """Validate MRXR v1 payload, envelope-encrypt with fresh X25519-wrapped DEK, and stage atomically."""
        now = self._clock()
        self.sweep_expired()

        # Check revocation BEFORE accepting upload
        revoked_at = self._state["revokedSubAt"].get(sub_hash)
        if revoked_at is not None and token_iat <= float(revoked_at):
            raise RevokedError("Upload token issued at or before user consent revocation")

        if len(mrxr_bytes) > MAX_MRXR_BYTES:
            raise InvalidClipError(
                f"Payload {len(mrxr_bytes)} exceeds 16 MiB limit", status=413
            )

        active_count, active_bytes = self._active_usage()
        if active_count >= self.max_staged_clips or (active_bytes + len(mrxr_bytes)) > self.max_staged_bytes:
            raise StorageQuotaError("Staging quota exceeded; refusing upload fail-closed")

        # Strict MRXR v1 fail-closed validation prior to encryption/staging
        try:
            summary = validate_mrxr(mrxr_bytes)
        except MrxrError as exc:
            raise InvalidClipError(f"Rejected invalid MRXR v1 clip: {exc}", status=415) from exc

        ingest_id = secrets.token_hex(16)
        enc_path, key_path = self._clip_paths(ingest_id)
        dek = bytearray(secrets.token_bytes(32))
        try:
            plaintext_sha256 = hashlib.sha256(mrxr_bytes).hexdigest()
            enc_bytes = encrypt_envelope_chunks(bytes(dek), ingest_id, mrxr_bytes)
            ciphertext_sha256 = hashlib.sha256(enc_bytes).hexdigest()
            key_bytes = wrap_dek_x25519(bytes(dek), self.puller_x25519_pub, ingest_id)

            _write_atomic(enc_path, enc_bytes, mode=0o600)
            _write_atomic(key_path, key_bytes, mode=0o600)
        except Exception:
            # FAILED_CLEANED: ensure no partial files survive
            _shred_and_unlink(enc_path.with_name(enc_path.name + ".part"))
            _shred_and_unlink(key_path.with_name(key_path.name + ".part"))
            _shred_and_unlink(enc_path)
            _shred_and_unlink(key_path)
            raise
        finally:
            # Zero DEK in RAM immediately (zero-knowledge staging)
            for i in range(len(dek)):
                dek[i] = 0

        expires_at = now + self.ttl_sec
        hard_expires_at = min(now + MAX_TTL_SEC, expires_at + self.lease_ttl_sec)
        self._state["clips"][ingest_id] = {
            "ingestId": ingest_id,
            "state": "STAGED",
            "subHash": sub_hash,
            "sizeBytes": len(mrxr_bytes),
            "ciphertextBytes": len(enc_bytes),
            "plaintextSha256": plaintext_sha256,
            "ciphertextSha256": ciphertext_sha256,
            "profile": summary["header"].profile,
            "frameCount": summary["header"].frame_count,
            "stagedAt": now,
            "expiresAt": expires_at,
            "hardExpiresAt": hard_expires_at,
            "leaseId": None,
            "leaseExpiresAt": None,
            "reason": None,
            "receiptHash": None,
            "tombstoneChainHash": None,
            "nukedAt": None,
        }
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
        return {
            "ok": True,
            "ingestId": ingest_id,
            "state": "STAGED",
            "plaintextSha256": plaintext_sha256,
            "ciphertextSha256": ciphertext_sha256,
            "stagedHour": _coarse_utc_hour(now),
            "expiresAt": expires_at,
        }

    def _nuke_clip(self, rec: dict, *, reason: str, receipt_hash: Optional[str]) -> str:
        now = self._clock()
        ingest_id = rec["ingestId"]
        sub_hash = rec.get("subHash")
        enc_path, key_path = self._clip_paths(ingest_id)

        _shred_and_unlink(key_path)
        _shred_and_unlink(enc_path)
        _fsync_dir(self.clips_dir)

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

        # Retain minimal tombstone metadata only; strip subHash and active lease fields
        self._state["clips"][ingest_id] = {
            "ingestId": ingest_id,
            "state": "NUKED",
            "reason": reason,
            "receiptHash": receipt_hash,
            "tombstoneChainHash": chain_hash,
            "nukedAt": now,
            "sizeBytes": int(rec["sizeBytes"]),
        }
        self._save_state()
        return chain_hash

    def sweep_expired(self) -> Dict[str, int]:
        """Enforce TTL auto-expiry and lease timeout recovery."""
        now = self._clock()
        expired_nuked = 0
        leases_reverted = 0
        state_dirty = False

        for ingest_id in list(self._state["clips"].keys()):
            rec = self._state["clips"][ingest_id]
            st = rec["state"]
            if st == "STAGED" and now >= float(rec["expiresAt"]):
                self._nuke_clip(rec, reason="TTL_EXPIRED", receipt_hash=None)
                expired_nuked += 1
            elif st == "LEASED":
                if now >= float(rec["hardExpiresAt"]):
                    self._nuke_clip(rec, reason="TTL_EXPIRED", receipt_hash=None)
                    expired_nuked += 1
                elif now >= float(rec["leaseExpiresAt"]):
                    if now >= float(rec["expiresAt"]):
                        self._nuke_clip(rec, reason="TTL_EXPIRED", receipt_hash=None)
                        expired_nuked += 1
                    else:
                        rec["state"] = "STAGED"
                        rec["leaseId"] = None
                        rec["leaseExpiresAt"] = None
                        leases_reverted += 1
                        state_dirty = True

        if state_dirty:
            self._save_state()
        return {"expiredNuked": expired_nuked, "leasesReverted": leases_reverted}

    def list_staged(self) -> List[Dict[str, object]]:
        self.sweep_expired()
        rows = []
        for rec in self._state["clips"].values():
            if rec["state"] in ("STAGED", "LEASED"):
                rows.append(
                    {
                        "ingestId": rec["ingestId"],
                        "state": rec["state"],
                        "sizeBytes": rec["sizeBytes"],
                        "stagedAt": rec["stagedAt"],
                        "expiresAt": rec["expiresAt"],
                    }
                )
        rows.sort(key=lambda r: r["stagedAt"])
        return rows

    def lease_next(self, ingest_id: Optional[str] = None) -> Optional[Dict[str, object]]:
        """Atomically lease the oldest STAGED clip (or a specific ingest_id)."""
        self.sweep_expired()
        now = self._clock()
        candidates = [
            rec for rec in self._state["clips"].values()
            if rec["state"] == "STAGED" and (ingest_id is None or rec["ingestId"] == ingest_id)
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda r: r["stagedAt"])
        rec = candidates[0]
        lease_id = secrets.token_hex(16)
        rec["state"] = "LEASED"
        rec["leaseId"] = lease_id
        rec["leaseExpiresAt"] = now + self.lease_ttl_sec
        self._save_state()
        return {
            "ingestId": rec["ingestId"],
            "leaseId": lease_id,
            "ciphertextSha256": rec["ciphertextSha256"],
            "plaintextSha256": rec["plaintextSha256"],
            "sizeBytes": rec["sizeBytes"],
            "stagedAtBucket": _coarse_utc_hour(rec["stagedAt"]),
            "expiresAt": rec["expiresAt"],
            "leaseExpiresAt": rec["leaseExpiresAt"],
        }

    def pull_clip(self, ingest_id: str, lease_id: str) -> Tuple[bytes, bytes, Dict[str, object]]:
        """Return encrypted (.key, .enc) bytes for an actively leased clip."""
        self.sweep_expired()
        rec = self._state["clips"].get(ingest_id)
        if rec is None:
            raise LeaseError(f"Unknown ingestId: {ingest_id}", status=404)
        if rec["state"] == "NUKED":
            raise GoneError("Clip already nuked", receipt_hash=rec.get("receiptHash"))
        if rec["state"] != "LEASED" or rec.get("leaseId") != lease_id:
            raise LeaseError("Clip is not actively leased with this leaseId", status=409)
        enc_path, key_path = self._clip_paths(ingest_id)
        if not enc_path.exists() or not key_path.exists():
            raise GoneError("Encrypted clip files missing")
        return (
            key_path.read_bytes(),
            enc_path.read_bytes(),
            {
                "ingestId": ingest_id,
                "leaseId": lease_id,
                "ciphertextSha256": rec["ciphertextSha256"],
                "plaintextSha256": rec["plaintextSha256"],
            },
        )

    def ack_delete(self, receipt: dict) -> Dict[str, object]:
        """Verify Ed25519 pull-ack receipt and atomically crypto-shred the clip."""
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
        if receipt["v"] != 2:
            raise ReceiptVerificationError(f"Unsupported receipt version: {receipt['v']}")

        ingest_id = str(receipt["ingestId"])
        try:
            sig_bytes = _b64url_decode(str(receipt["sig"]))
        except Exception as exc:
            raise ReceiptVerificationError("Malformed base64url signature") from exc

        msg = canonical_receipt_message(receipt)
        if not ed25519_verify(self.puller_ed25519_pub, msg, sig_bytes):
            raise ReceiptVerificationError("Ed25519 receipt signature verification failed")
        if receipt["pullerKeyId"] != self.puller_key_id:
            raise ReceiptVerificationError("Unknown pullerKeyId")

        receipt_hash = compute_receipt_hash(receipt)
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

        self.sweep_expired()
        rec = self._state["clips"][ingest_id]
        if rec["state"] == "NUKED":
            raise GoneError(
                f"Clip expired before ack ({rec.get('reason')})", receipt_hash=rec.get("receiptHash")
            )
        if rec["state"] != "LEASED":
            raise ReceiptVerificationError(f"Clip is in state {rec['state']}, not LEASED")
        if not hmac.compare_digest(str(receipt["leaseId"]), str(rec["leaseId"])):
            raise ReceiptVerificationError("Receipt leaseId does not match active lease")
        if not hmac.compare_digest(str(receipt["ciphertextSha256"]), str(rec["ciphertextSha256"])):
            raise ReceiptVerificationError("Receipt ciphertextSha256 mismatch")
        if not hmac.compare_digest(str(receipt["plaintextSha256"]), str(rec["plaintextSha256"])):
            raise ReceiptVerificationError("Receipt plaintextSha256 mismatch")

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
        """Immediately nuke matching STAGED/LEASED clips and propagate archive revocation."""
        now = self._clock()
        ts = now if revoked_at is None else float(revoked_at)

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

        # Queue directive for offline Pull CLI sync (salted ref + ingestId only; no PII)
        queue: List[dict] = []
        if self.revocations_path.exists():
            queue = json.loads(self.revocations_path.read_text(encoding="utf-8"))
        queue.append(
            {
                "subHash": sub_hash,
                "ingestId": ingest_id if ingest_id is not None else "*",
                "revokedAt": ts,
            }
        )
        _write_atomic(
            self.revocations_path,
            json.dumps(queue, separators=(",", ":"), sort_keys=True).encode("utf-8"),
            mode=0o600,
        )

        return {"ok": True, "nukedCount": len(nuked_ids), "nukedIngestIds": nuked_ids}

    def get_clip_state(self, ingest_id: str) -> Optional[dict]:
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
        os.chmod(self.archive_dir, 0o700)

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
    ) -> bytes:
        actual_ct_hash = hashlib.sha256(enc_bytes).hexdigest()
        if not hmac.compare_digest(actual_ct_hash, expected_ciphertext_sha256):
            raise CryptoError("Downloaded ciphertext SHA-256 mismatch")
        dek = unwrap_dek_x25519(key_bytes, self._x25519_priv, ingest_id)
        plaintext = decrypt_envelope_chunks(dek, ingest_id, enc_bytes)
        actual_pt_hash = hashlib.sha256(plaintext).hexdigest()
        if not hmac.compare_digest(actual_pt_hash, expected_plaintext_sha256):
            raise CryptoError("Decrypted plaintext SHA-256 mismatch")
        # Full MRXR v1 decode verification prior to acknowledging delete
        decode_mrxr(plaintext)
        return plaintext

    def pull_and_ack(self, store: EphemeralStagingStore, ingest_id: Optional[str] = None) -> Optional[dict]:
        """Execute full atomic lease -> pull -> decrypt/verify -> archive fsync -> ack-delete cycle."""
        lease = store.lease_next(ingest_id=ingest_id)
        if lease is None:
            return None
        cid = lease["ingestId"]
        key_bytes, enc_bytes, _ = store.pull_clip(cid, lease["leaseId"])
        plaintext = self.decrypt_and_verify(
            ingest_id=cid,
            key_bytes=key_bytes,
            enc_bytes=enc_bytes,
            expected_ciphertext_sha256=lease["ciphertextSha256"],
            expected_plaintext_sha256=lease["plaintextSha256"],
        )
        out_path = self.archive_dir / f"{cid}.mrxr"
        _write_atomic(out_path, plaintext, mode=0o600)
        receipt = self.build_signed_receipt(
            ingest_id=cid,
            lease_id=lease["leaseId"],
            ciphertext_sha256=lease["ciphertextSha256"],
            plaintext_sha256=lease["plaintextSha256"],
        )
        ack = store.ack_delete(receipt)
        return {
            "ingestId": cid,
            "archivePath": str(out_path),
            "receipt": receipt,
            "ack": ack,
        }
