/**
 * Hardened Ephemeral MRXR v1 Staging Store, Split-Key Crypto-Shredding,
 * Signed Ed25519 Pull-Ack Receipts, Auto-Nuke & Zero-PII Audit Log.
 *
 * Zero third-party dependencies (Node.js built-ins only).
 * Carries forward every MRXR_AUDIT_GATE=1 security invariant from b44dae3:
 * - Per-clip 2-of-2 split-key DEK derivation (HKDF-SHA256(pullerShare || shredShare)):
 *   * pullerShare is wrapped to the offline puller's X25519 public key (<cid>.key)
 *     using ephemeral X25519 ECDH + HKDF-SHA256 + AES-256-GCM and zeroed immediately.
 *   * shredShare is sealed with AES-256-GCM inside HMAC-authenticated state.json under
 *     HKDF(auditSalt, "mirrxor/v2/shred-share") and wiped on nuke.
 *   * Plaintext MRXR bytes are validated in memory and NEVER written to disk.
 *   * Honest snapshot boundary (K5b): copies of <cid>.key + <cid>.enc alone cannot be
 *     decrypted after shredShare is wiped. Full-volume snapshots capturing both
 *     state.json and clips/ still require Time Machine / snapshot exclusion
 *     (`tmutil addexclusion`) or per-clip puller key rotation.
 * - Chunked 64 KiB AES-256-GCM envelope encryption with per-chunk random 12-byte IV,
 *   chunk-index AAD, and authenticated EOF sentinel.
 * - RFC 8032 Ed25519 signed pull-ack receipts and control-plane request auth with
 *   strict canonical & small-order public key rejection (8*A == identity), canonical
 *   unpadded base64url enforcement, strict ASCII/integer checks, and idempotent retries.
 * - Strict filesystem containment: canonical 32-hex ID allowlist, O_NOFOLLOW + O_EXCL
 *   randomized 0600 temp files, exclusive archive writes, store marker, single-writer
 *   lock, and macOS `noowners` volume refusal by default.
 * - Atomic revocation durability, monotonic clock rollback protection, strict TTL cap
 *   (<= 72 h), per-subject & disk-space quotas, and keyed zero-PII hash-chained audit.
 */

import { execFileSync } from "node:child_process";
import {
  createCipheriv,
  createDecipheriv,
  createHash,
  createHmac,
  createPrivateKey,
  createPublicKey,
  diffieHellman,
  generateKeyPairSync,
  hkdfSync,
  randomBytes,
  sign as cryptoSign,
  timingSafeEqual,
  verify as cryptoVerify,
} from "node:crypto";
import {
  chmodSync,
  closeSync,
  constants as fsConstants,
  existsSync,
  fstatSync,
  fsyncSync,
  ftruncateSync,
  futimesSync,
  linkSync,
  lstatSync,
  mkdirSync,
  openSync,
  readdirSync,
  readSync,
  realpathSync,
  renameSync,
  statfsSync,
  unlinkSync,
  writeSync,
} from "node:fs";
import { uptime } from "node:os";
import { basename, dirname, join, resolve } from "node:path";
import {
  decodeMrxr,
  MAX_MRXR_BYTES,
  MrxrError,
  validateMrxr,
} from "./mrxr.mjs";

export const DEFAULT_TTL_SEC = 24 * 3600; // 24 hours
export const MAX_TTL_SEC = 72 * 3600; // 72 hours hard fail-closed cap
export const DEFAULT_LEASE_TTL_SEC = 120; // 2 minutes
export const DEFAULT_MAX_STAGED_BYTES = 2 * 1024 * 1024 * 1024; // 2 GiB
export const DEFAULT_MAX_STAGED_CLIPS = 200;
export const ENVELOPE_CHUNK_BYTES = 64 * 1024; // 64 KiB chunks
export const GENESIS_HASH = "0".repeat(64);
export const CLOCK_BACKWARD_TOLERANCE_SEC = 5.0;
export const CONTROL_AUTH_SKEW_SEC = 60;

const GCM_NONCE_BYTES = 12;
const GCM_TAG_BYTES = 16;

const INGEST_ID_RE = /^[0-9a-f]{32}$/;
const HEX64_RE = /^[0-9a-f]{64}$/;
const STORE_CLIP_FILE_RE =
  /^(?:\.[0-9a-f]{16}\.)?[0-9a-f]{32}\.(?:enc|key)(?:\.part)?$/;
const STORE_ROOT_TEMP_FILE_RE =
  /^(?:\.[0-9a-f]{16}\.(?:state\.json|pending_archive_revocations\.json)\.(?:part|old)|\.lock\.[0-9a-f]{16}\.part|\.stale\.[0-9a-f]{16}\.lock)$/;
const STORE_MARKER_NAME = ".mrxr_store";
const STORE_LOCK_NAME = ".store.lock";
const ARCHIVE_INDEX_NAME = "archive_index.json";
const TOMBSTONE_RETENTION_SEC = 7 * 24 * 3600; // 7 days (P8a/P8b)
const O_NOFOLLOW = fsConstants.O_NOFOLLOW || 0;
const O_NONBLOCK = fsConstants.O_NONBLOCK || 0;
const PROCESS_START_MS = Date.now() - Math.floor(process.uptime() * 1000);

const X25519_SPKI_PREFIX = Buffer.from("302a300506032b656e032100", "hex");
const X25519_PKCS8_PREFIX = Buffer.from(
  "302e020100300506032b656e04220420",
  "hex",
);
const ED25519_SPKI_PREFIX = Buffer.from("302a300506032b6570032100", "hex");
const ED25519_PKCS8_PREFIX = Buffer.from(
  "302e020100300506032b657004220420",
  "hex",
);
const X25519_TEST_PRIV = Buffer.concat([Buffer.from([9]), Buffer.alloc(31)]);

const ACTIVE_LOCKS = new Set();

// ---------------------------------------------------------------------------
// Exceptions (explicit fail-closed HTTP status semantics)
// ---------------------------------------------------------------------------

export class EphemeralStoreError extends Error {
  constructor(status, code, message) {
    super(`[${status} ${code}] ${message}`);
    this.name = "EphemeralStoreError";
    this.status = status;
    this.code = code;
    this.detail = message;
  }
}

export class ConfigError extends EphemeralStoreError {
  constructor(message) {
    super(500, "INVALID_CONFIG", message);
    this.name = "ConfigError";
  }
}

export class InvalidClipError extends EphemeralStoreError {
  constructor(message, status = 400) {
    super(status, "INVALID_CLIP", message);
    this.name = "InvalidClipError";
  }
}

export class StorageQuotaError extends EphemeralStoreError {
  constructor(message) {
    super(507, "INSUFFICIENT_STORAGE", message);
    this.name = "StorageQuotaError";
  }
}

export class RevokedError extends EphemeralStoreError {
  constructor(message) {
    super(403, "USER_REVOKED", message);
    this.name = "RevokedError";
  }
}

export class ReceiptVerificationError extends EphemeralStoreError {
  constructor(message) {
    super(403, "INVALID_RECEIPT", message);
    this.name = "ReceiptVerificationError";
  }
}

export class LeaseError extends EphemeralStoreError {
  constructor(message, status = 409) {
    super(status, "LEASE_ERROR", message);
    this.name = "LeaseError";
  }
}

export class GoneError extends EphemeralStoreError {
  constructor(message, receiptHash = null) {
    super(410, "GONE", message);
    this.name = "GoneError";
    this.receiptHash = receiptHash;
  }
}

export class CryptoError extends EphemeralStoreError {
  constructor(message) {
    super(400, "CRYPTO_ERROR", message);
    this.name = "CryptoError";
  }
}

// ---------------------------------------------------------------------------
// Strict Input, Canonical JSON & Duplicate-Key Rejection Helpers
// ---------------------------------------------------------------------------

export function isValidIngestId(value) {
  return typeof value === "string" && INGEST_ID_RE.test(value);
}

export function requireValidIngestId(value, ErrClass = InvalidClipError) {
  if (!isValidIngestId(value)) {
    throw new ErrClass(
      "Invalid ingestId: must be exactly 32 lowercase hex characters",
    );
  }
  return value;
}

function isFiniteNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
}

function isAsciiString(value) {
  if (typeof value !== "string") return false;
  for (let i = 0; i < value.length; i++) {
    if (value.charCodeAt(i) > 0x7f) return false;
  }
  return true;
}

function asBuffer(input, label = "bytes") {
  if (Buffer.isBuffer(input)) return input;
  if (input instanceof Uint8Array) {
    return Buffer.from(input.buffer, input.byteOffset, input.byteLength);
  }
  throw new CryptoError(`Expected Buffer or Uint8Array for ${label}`);
}

function safeEqualHex(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const ba = Buffer.from(a, "utf8");
  const bb = Buffer.from(b, "utf8");
  if (ba.length !== bb.length) return false;
  return timingSafeEqual(ba, bb);
}

function sha256Hex(buf) {
  return createHash("sha256").update(buf).digest("hex");
}

function hmacSha256Hex(key, data) {
  return createHmac("sha256", key).update(data).digest("hex");
}

/**
 * Deterministic canonical JSON matching Python's
 * json.dumps(obj, separators=(",", ":"), sort_keys=True).
 */
export function canonicalJson(value) {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return "[" + value.map((item) => canonicalJson(item)).join(",") + "]";
  }
  const keys = Object.keys(value)
    .filter((k) => value[k] !== undefined)
    .sort();
  return (
    "{" +
    keys
      .map((k) => JSON.stringify(k) + ":" + canonicalJson(value[k]))
      .join(",") +
    "}"
  );
}

/**
 * Strict JSON parser that rejects duplicate keys at any object nesting depth.
 */
export function parseJsonStrict(text, errCode = "INVALID_JSON") {
  if (typeof text !== "string") {
    throw new EphemeralStoreError(400, errCode, "JSON input must be a string");
  }
  let pos = 0;
  const len = text.length;

  function skipWs() {
    while (pos < len) {
      const c = text.charCodeAt(pos);
      if (c === 0x20 || c === 0x09 || c === 0x0a || c === 0x0d) pos++;
      else break;
    }
  }

  function scanString() {
    const start = pos;
    if (text.charCodeAt(pos) !== 0x22) {
      throw new SyntaxError("Expected string");
    }
    pos++;
    while (pos < len) {
      const c = text.charCodeAt(pos);
      if (c === 0x22) {
        pos++;
        return JSON.parse(text.slice(start, pos));
      }
      if (c === 0x5c) {
        pos += 2;
        if (pos > len) throw new SyntaxError("Unterminated escape");
        continue;
      }
      if (c < 0x20) throw new SyntaxError("Unescaped control char");
      pos++;
    }
    throw new SyntaxError("Unterminated string");
  }

  function scanValue(depth) {
    if (depth > 64) {
      throw new EphemeralStoreError(400, errCode, "JSON nesting too deep");
    }
    skipWs();
    if (pos >= len) throw new SyntaxError("Unexpected end of JSON");
    const c = text.charCodeAt(pos);
    if (c === 0x7b) {
      // '{'
      pos++;
      skipWs();
      const seen = new Set();
      if (pos < len && text.charCodeAt(pos) === 0x7d) {
        pos++;
        return;
      }
      while (true) {
        skipWs();
        const key = scanString();
        if (seen.has(key)) {
          throw new EphemeralStoreError(
            500,
            errCode,
            `Duplicate JSON key detected: ${key}`,
          );
        }
        seen.add(key);
        skipWs();
        if (text.charCodeAt(pos) !== 0x3a) {
          throw new SyntaxError("Expected ':'");
        }
        pos++;
        scanValue(depth + 1);
        skipWs();
        if (pos >= len) throw new SyntaxError("Unterminated object");
        const next = text.charCodeAt(pos);
        if (next === 0x7d) {
          pos++;
          return;
        }
        if (next !== 0x2c) throw new SyntaxError("Expected ',' or '}'");
        pos++;
      }
    } else if (c === 0x5b) {
      // '['
      pos++;
      skipWs();
      if (pos < len && text.charCodeAt(pos) === 0x5d) {
        pos++;
        return;
      }
      while (true) {
        scanValue(depth + 1);
        skipWs();
        if (pos >= len) throw new SyntaxError("Unterminated array");
        const next = text.charCodeAt(pos);
        if (next === 0x5d) {
          pos++;
          return;
        }
        if (next !== 0x2c) throw new SyntaxError("Expected ',' or ']'");
        pos++;
      }
    } else if (c === 0x22) {
      scanString();
    } else if (text.startsWith("true", pos)) {
      pos += 4;
    } else if (text.startsWith("false", pos)) {
      pos += 5;
    } else if (text.startsWith("null", pos)) {
      pos += 4;
    } else {
      const start = pos;
      while (pos < len) {
        const ch = text[pos];
        if (
          ch === "," ||
          ch === "}" ||
          ch === "]" ||
          ch === " " ||
          ch === "\t" ||
          ch === "\n" ||
          ch === "\r"
        ) {
          break;
        }
        pos++;
      }
      if (pos === start) throw new SyntaxError("Unexpected token");
    }
  }

  try {
    scanValue(0);
    skipWs();
    if (pos !== len) throw new SyntaxError("Trailing content after JSON");
    return JSON.parse(text);
  } catch (err) {
    if (err instanceof EphemeralStoreError) throw err;
    throw new EphemeralStoreError(400, errCode, `Malformed JSON: ${err.message}`);
  }
}

// ---------------------------------------------------------------------------
// macOS `noowners` Volume Detection (N1)
// ---------------------------------------------------------------------------

export function isVolumeIgnoringOwnership(targetPath) {
  if (process.platform !== "darwin") return false;
  let probe = resolve(String(targetPath));
  while (!existsSync(probe)) {
    const parent = dirname(probe);
    if (parent === probe) break;
    probe = parent;
  }
  let realProbe;
  try {
    realProbe =
      typeof realpathSync.native === "function"
        ? realpathSync.native(probe)
        : realpathSync(probe);
  } catch {
    return true;
  }
  try {
    const out = execFileSync("/sbin/mount", [], {
      encoding: "utf8",
      timeout: 2000,
      stdio: ["ignore", "pipe", "ignore"],
    });
    let bestMount = "";
    let bestOpts = "";
    for (const line of out.split("\n")) {
      const m = /^.+? on (.+?) \(([^)]*)\)$/.exec(line.trim());
      if (!m) continue;
      const mountPoint = m[1];
      const opts = m[2];
      const matches =
        mountPoint === "/"
          ? realProbe.startsWith("/")
          : realProbe === mountPoint || realProbe.startsWith(mountPoint + "/");
      if (matches && mountPoint.length >= bestMount.length) {
        bestMount = mountPoint;
        bestOpts = opts;
      }
    }
    if (!bestMount) return true;
    const flags = bestOpts.split(",").map((s) => s.trim());
    return flags.includes("noowners");
  } catch {
    // S7b: Fail closed if /sbin/mount fails or times out
    return true;
  }
}

export function isPathExcludedFromTimeMachine(targetPath) {
  if (process.platform !== "darwin") return true;
  let probe = resolve(String(targetPath));
  while (!existsSync(probe)) {
    const parent = dirname(probe);
    if (parent === probe) break;
    probe = parent;
  }
  let realProbe;
  try {
    realProbe =
      typeof realpathSync.native === "function"
        ? realpathSync.native(probe)
        : realpathSync(probe);
  } catch {
    return false;
  }
  try {
    const out = execFileSync("/usr/bin/tmutil", ["isexcluded", realProbe], {
      encoding: "utf8",
      timeout: 2000,
      stdio: ["ignore", "pipe", "ignore"],
    });
    return /\[Excluded\]/i.test(out);
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// RFC 7748 X25519 (node:crypto) + Low-Order Public Key Rejection
// ---------------------------------------------------------------------------

function x25519PrivKeyObj(priv32) {
  const b = asBuffer(priv32, "x25519Priv");
  if (b.length !== 32) {
    throw new CryptoError("X25519 private key must be 32 bytes");
  }
  const der = Buffer.concat([X25519_PKCS8_PREFIX, b]);
  try {
    return createPrivateKey({
      key: der,
      format: "der",
      type: "pkcs8",
    });
  } finally {
    der.fill(0);
  }
}

function x25519PubKeyObj(pub32) {
  const b = asBuffer(pub32, "x25519Pub");
  if (b.length !== 32) {
    throw new CryptoError("X25519 public key must be 32 bytes");
  }
  return createPublicKey({
    key: Buffer.concat([X25519_SPKI_PREFIX, b]),
    format: "der",
    type: "spki",
  });
}

export function x25519Keygen() {
  const { publicKey, privateKey } = generateKeyPairSync("x25519");
  const spki = publicKey.export({ format: "der", type: "spki" });
  const pkcs8 = privateKey.export({ format: "der", type: "pkcs8" });
  try {
    return {
      priv: Buffer.from(pkcs8.subarray(pkcs8.length - 32)),
      pub: Buffer.from(spki.subarray(spki.length - 32)),
    };
  } finally {
    pkcs8.fill(0);
  }
}

export function x25519PublicKeyFromPrivate(priv32) {
  const pubObj = createPublicKey(x25519PrivKeyObj(priv32));
  const spki = pubObj.export({ format: "der", type: "spki" });
  return Buffer.from(spki.subarray(spki.length - 32));
}

export function x25519Shared(priv32, peerPub32) {
  let shared;
  try {
    shared = diffieHellman({
      privateKey: x25519PrivKeyObj(priv32),
      publicKey: x25519PubKeyObj(peerPub32),
    });
  } catch (err) {
    throw new CryptoError(`X25519 key agreement failed: ${err.message}`);
  }
  if (shared.length !== 32 || shared.every((v) => v === 0)) {
    throw new CryptoError(
      "Rejected low-order X25519 public key (all-zero shared secret)",
    );
  }
  return shared;
}

export function validateX25519PublicKey(pub32) {
  let b;
  try {
    b = asBuffer(pub32, "x25519Pub");
  } catch {
    throw new ConfigError("X25519 public key must be 32 bytes");
  }
  if (b.length !== 32) {
    throw new ConfigError("X25519 public key must be 32 bytes");
  }
  try {
    const shared = x25519Shared(X25519_TEST_PRIV, b);
    shared.fill(0);
  } catch (err) {
    throw new ConfigError(err.detail || err.message);
  }
}

// ---------------------------------------------------------------------------
// RFC 8032 Ed25519 (node:crypto + BigInt canonical & small-order check, K4b)
// ---------------------------------------------------------------------------

const ED_P = (1n << 255n) - 19n;
const ED_L = (1n << 252n) + 27742317777372353535851937790883648493n;
const ED_IDENTITY = Buffer.concat([Buffer.from([1]), Buffer.alloc(31)]);

function modP(n) {
  const r = n % ED_P;
  return r >= 0n ? r : r + ED_P;
}

function modPow(base, exp, mod) {
  let res = 1n;
  let b = ((base % mod) + mod) % mod;
  let e = exp;
  while (e > 0n) {
    if (e & 1n) res = (res * b) % mod;
    b = (b * b) % mod;
    e >>= 1n;
  }
  return res;
}

const ED_D = modP(-121665n * modPow(121666n, ED_P - 2n, ED_P));
const ED_I = modPow(2n, (ED_P - 1n) / 4n, ED_P);

function leBytesToBigInt(buf) {
  let acc = 0n;
  for (let i = buf.length - 1; i >= 0; i--) {
    acc = (acc << 8n) | BigInt(buf[i]);
  }
  return acc;
}

function bigIntToLe32(val) {
  const out = Buffer.alloc(32);
  let v = val;
  for (let i = 0; i < 32; i++) {
    out[i] = Number(v & 0xffn);
    v >>= 8n;
  }
  return out;
}

function edRecoverX(y, sign) {
  if (y >= ED_P) return null;
  const y2 = modP(y * y);
  const denom = modP(ED_D * y2 + 1n);
  const x2 = modP((y2 - 1n) * modPow(denom, ED_P - 2n, ED_P));
  if (x2 === 0n) {
    return sign ? null : 0n;
  }
  let x = modPow(x2, (ED_P + 3n) / 8n, ED_P);
  if (modP(x * x - x2) !== 0n) {
    x = modP(x * ED_I);
  }
  if (modP(x * x - x2) !== 0n) {
    return null;
  }
  if (Number(x & 1n) !== sign) {
    x = ED_P - x;
  }
  return x;
}

function edPointAdd(P1, P2) {
  const [X1, Y1, Z1, T1] = P1;
  const [X2, Y2, Z2, T2] = P2;
  const A = modP((Y1 - X1) * (Y2 - X2));
  const B = modP((Y1 + X1) * (Y2 + X2));
  const C = modP(2n * ED_D * T1 * T2);
  const D = modP(2n * Z1 * Z2);
  const E = modP(B - A);
  const F = modP(D - C);
  const G = modP(D + C);
  const H = modP(B + A);
  return [modP(E * F), modP(G * H), modP(F * G), modP(E * H)];
}

function edPointCompress(P) {
  const [X, Y, Z] = P;
  const zinv = modPow(Z, ED_P - 2n, ED_P);
  const x = modP(X * zinv);
  const y = modP(Y * zinv);
  const val = y | ((x & 1n) << 255n);
  return bigIntToLe32(val);
}

function edPointDecompress(buf) {
  if (buf.length !== 32) return null;
  const val = leBytesToBigInt(buf);
  const y = val & ((1n << 255n) - 1n);
  const sign = Number((val >> 255n) & 1n);
  const x = edRecoverX(y, sign);
  if (x === null) return null;
  return [x, y, 1n, modP(x * y)];
}

function edIsSmallOrder(P) {
  const p2 = edPointAdd(P, P);
  const p4 = edPointAdd(p2, p2);
  const p8 = edPointAdd(p4, p4);
  return edPointCompress(p8).equals(ED_IDENTITY);
}

function isValidEd25519PublicKeyBytes(pub32) {
  if (!Buffer.isBuffer(pub32) || pub32.length !== 32) return false;
  const A = edPointDecompress(pub32);
  if (!A) return false;
  if (!edPointCompress(A).equals(pub32)) return false;
  if (edIsSmallOrder(A)) return false;
  return true;
}

export function validateEd25519PublicKey(pub32) {
  let b;
  try {
    b = asBuffer(pub32, "ed25519Pub");
  } catch {
    throw new ConfigError("Ed25519 public key must be 32 bytes");
  }
  if (b.length !== 32) {
    throw new ConfigError("Ed25519 public key must be 32 bytes");
  }
  const A = edPointDecompress(b);
  if (!A || !edPointCompress(A).equals(b)) {
    throw new ConfigError("Invalid or non-canonical Ed25519 public key");
  }
  if (edIsSmallOrder(A)) {
    throw new ConfigError("Rejected small-order Ed25519 public key");
  }
}

function ed25519PrivKeyObj(seed32) {
  const b = asBuffer(seed32, "ed25519Seed");
  if (b.length !== 32) {
    throw new CryptoError("Ed25519 seed must be 32 bytes");
  }
  return createPrivateKey({
    key: Buffer.concat([ED25519_PKCS8_PREFIX, b]),
    format: "der",
    type: "pkcs8",
  });
}

function ed25519PubKeyObj(pub32) {
  const b = asBuffer(pub32, "ed25519Pub");
  if (b.length !== 32) {
    throw new CryptoError("Ed25519 public key must be 32 bytes");
  }
  return createPublicKey({
    key: Buffer.concat([ED25519_SPKI_PREFIX, b]),
    format: "der",
    type: "spki",
  });
}

export function ed25519Keygen() {
  const { publicKey, privateKey } = generateKeyPairSync("ed25519");
  const spki = publicKey.export({ format: "der", type: "spki" });
  const pkcs8 = privateKey.export({ format: "der", type: "pkcs8" });
  return {
    seed: Buffer.from(pkcs8.subarray(pkcs8.length - 32)),
    pub: Buffer.from(spki.subarray(spki.length - 32)),
  };
}

export function ed25519PublicKeyFromSeed(seed32) {
  const pubObj = createPublicKey(ed25519PrivKeyObj(seed32));
  const spki = pubObj.export({ format: "der", type: "spki" });
  return Buffer.from(spki.subarray(spki.length - 32));
}

export function ed25519Sign(seed32, message) {
  return cryptoSign(null, asBuffer(message, "message"), ed25519PrivKeyObj(seed32));
}

export function ed25519Verify(pub32, message, sig64) {
  let pubBuf;
  let sigBuf;
  let msgBuf;
  try {
    pubBuf = asBuffer(pub32, "ed25519Pub");
    sigBuf = asBuffer(sig64, "ed25519Sig");
    msgBuf = asBuffer(message, "message");
  } catch {
    return false;
  }
  if (pubBuf.length !== 32 || sigBuf.length !== 64) return false;
  if (!isValidEd25519PublicKeyBytes(pubBuf)) return false;
  const rBytes = sigBuf.subarray(0, 32);
  const R = edPointDecompress(rBytes);
  if (!R || !edPointCompress(R).equals(rBytes)) return false;
  const S = leBytesToBigInt(sigBuf.subarray(32, 64));
  if (S >= ED_L) return false;
  try {
    return cryptoVerify(null, msgBuf, ed25519PubKeyObj(pubBuf), sigBuf);
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// HKDF-SHA256 & AES-256-GCM Chunked Envelope + Split-Key Wrapping
// ---------------------------------------------------------------------------

export function hkdfSha256(ikm, salt, info, length) {
  const saltBuf =
    salt && salt.length > 0 ? asBuffer(salt, "salt") : Buffer.alloc(32);
  return Buffer.from(
    hkdfSync("sha256", asBuffer(ikm, "ikm"), saltBuf, asBuffer(info, "info"), length),
  );
}

export function aeadSeal(key, nonce, aad, plaintext) {
  const k = asBuffer(key, "key");
  const n = asBuffer(nonce, "nonce");
  const a = asBuffer(aad, "aad");
  const pt = asBuffer(plaintext, "plaintext");
  if (k.length !== 32 || n.length !== GCM_NONCE_BYTES) {
    throw new CryptoError("Invalid AES-256-GCM key or nonce size");
  }
  const cipher = createCipheriv("aes-256-gcm", k, n, {
    authTagLength: GCM_TAG_BYTES,
  });
  cipher.setAAD(a);
  const ct = Buffer.concat([cipher.update(pt), cipher.final()]);
  const tag = cipher.getAuthTag();
  return Buffer.concat([ct, tag]);
}

export function aeadOpen(key, nonce, aad, ctAndTag) {
  const k = asBuffer(key, "key");
  const n = asBuffer(nonce, "nonce");
  const a = asBuffer(aad, "aad");
  const buf = asBuffer(ctAndTag, "ctAndTag");
  if (k.length !== 32 || n.length !== GCM_NONCE_BYTES || buf.length < GCM_TAG_BYTES) {
    throw new CryptoError("Invalid AES-256-GCM input");
  }
  const ct = buf.subarray(0, buf.length - GCM_TAG_BYTES);
  const tag = buf.subarray(buf.length - GCM_TAG_BYTES);
  const decipher = createDecipheriv("aes-256-gcm", k, n, {
    authTagLength: GCM_TAG_BYTES,
  });
  decipher.setAAD(a);
  decipher.setAuthTag(tag);
  try {
    return Buffer.concat([decipher.update(ct), decipher.final()]);
  } catch {
    throw new CryptoError("AEAD authentication tag mismatch");
  }
}

export function deriveSplitDek(pullerShare, shredShare, ingestId) {
  const combined = Buffer.concat([
    asBuffer(pullerShare, "pullerShare"),
    asBuffer(shredShare, "shredShare"),
  ]);
  try {
    return hkdfSha256(
      combined,
      Buffer.alloc(0),
      Buffer.from(`mirrxor/v2/split-dek|${ingestId}`, "ascii"),
      32,
    );
  } finally {
    combined.fill(0);
  }
}

export function wrapDekX25519(dek, pullerX25519Pub, ingestId) {
  const pubBuf = asBuffer(pullerX25519Pub, "pullerX25519Pub");
  const { priv: ephemPriv, pub: ephemPub } = x25519Keygen();
  let shared = null;
  let kek = null;
  try {
    shared = x25519Shared(ephemPriv, pubBuf);
    kek = hkdfSha256(
      shared,
      Buffer.concat([ephemPub, pubBuf]),
      Buffer.from(`mirrxor/v2/dek-wrap|${ingestId}`, "ascii"),
      32,
    );
    const nonce = randomBytes(GCM_NONCE_BYTES);
    const aad = Buffer.from(`mirrxor/v2/dek|${ingestId}`, "ascii");
    const wrapped = aeadSeal(kek, nonce, aad, asBuffer(dek, "dek"));
    const payload = {
      v: 2,
      alg: "X25519-HKDF-SHA256-AES-256-GCM",
      ingestId,
      ephemPubHex: ephemPub.toString("hex"),
      nonceHex: nonce.toString("hex"),
      wrappedDekHex: wrapped.toString("hex"),
    };
    return Buffer.from(canonicalJson(payload), "utf8");
  } finally {
    ephemPriv.fill(0);
    if (shared) shared.fill(0);
    if (kek) kek.fill(0);
  }
}

export function unwrapDekX25519(keyFileBytes, pullerX25519Priv, ingestId) {
  let obj;
  try {
    obj = parseJsonStrict(
      asBuffer(keyFileBytes, "keyFileBytes").toString("utf8"),
      "CRYPTO_ERROR",
    );
  } catch (err) {
    throw new CryptoError(`Malformed key envelope: ${err.message}`);
  }
  if (
    !obj ||
    typeof obj !== "object" ||
    Array.isArray(obj) ||
    obj.v !== 2 ||
    obj.alg !== "X25519-HKDF-SHA256-AES-256-GCM" ||
    obj.ingestId !== ingestId ||
    typeof obj.ephemPubHex !== "string" ||
    typeof obj.nonceHex !== "string" ||
    typeof obj.wrappedDekHex !== "string" ||
    !/^[0-9a-f]{64}$/.test(obj.ephemPubHex) ||
    !/^[0-9a-f]{24}$/.test(obj.nonceHex) ||
    !/^[0-9a-f]+$/.test(obj.wrappedDekHex) ||
    obj.wrappedDekHex.length % 2 !== 0
  ) {
    throw new CryptoError("Key envelope metadata mismatch");
  }
  const ephemPub = Buffer.from(obj.ephemPubHex, "hex");
  const nonce = Buffer.from(obj.nonceHex, "hex");
  const wrapped = Buffer.from(obj.wrappedDekHex, "hex");
  const privBuf = asBuffer(pullerX25519Priv, "pullerX25519Priv");
  const pullerPub = x25519PublicKeyFromPrivate(privBuf);
  let shared = null;
  let kek = null;
  try {
    shared = x25519Shared(privBuf, ephemPub);
    kek = hkdfSha256(
      shared,
      Buffer.concat([ephemPub, pullerPub]),
      Buffer.from(`mirrxor/v2/dek-wrap|${ingestId}`, "ascii"),
      32,
    );
    const aad = Buffer.from(`mirrxor/v2/dek|${ingestId}`, "ascii");
    return aeadOpen(kek, nonce, aad, wrapped);
  } finally {
    if (shared) shared.fill(0);
    if (kek) kek.fill(0);
  }
}

export function encryptEnvelopeChunks(dek, ingestId, plaintext) {
  const pt = asBuffer(plaintext, "plaintext");
  const parts = [];
  let chunkIndex = 0;
  let pos = 0;

  while (pos < pt.length) {
    const chunk = pt.subarray(pos, pos + ENVELOPE_CHUNK_BYTES);
    pos += chunk.length;
    const nonce = randomBytes(GCM_NONCE_BYTES);
    const aad = Buffer.from(
      `mirrxor/v2/stage|${ingestId}|${chunkIndex}`,
      "ascii",
    );
    const ctTag = aeadSeal(dek, nonce, aad, chunk);
    const lenBuf = Buffer.allocUnsafe(4);
    lenBuf.writeUInt32LE(chunk.length, 0);
    parts.push(lenBuf, nonce, ctTag);
    chunkIndex++;
  }

  const eofNonce = randomBytes(GCM_NONCE_BYTES);
  const eofAad = Buffer.from(`mirrxor/v2/eof|${ingestId}|${chunkIndex}`, "ascii");
  const eofTag = aeadSeal(dek, eofNonce, eofAad, Buffer.alloc(0));
  const zeroLen = Buffer.alloc(4);
  parts.push(zeroLen, eofNonce, eofTag);
  return Buffer.concat(parts);
}

export function decryptEnvelopeChunks(dek, ingestId, encBytes) {
  const buf = asBuffer(encBytes, "encBytes");
  let pos = 0;
  let chunkIndex = 0;
  const outParts = [];
  let eofSeen = false;

  while (pos < buf.length) {
    if (pos + 4 + GCM_NONCE_BYTES + GCM_TAG_BYTES > buf.length) {
      throw new CryptoError("Truncated encrypted envelope chunk header");
    }
    const chunkLen = buf.readUInt32LE(pos);
    pos += 4;
    const nonce = buf.subarray(pos, pos + GCM_NONCE_BYTES);
    pos += GCM_NONCE_BYTES;
    if (chunkLen === 0) {
      const eofTag = buf.subarray(pos, pos + GCM_TAG_BYTES);
      pos += GCM_TAG_BYTES;
      const eofAad = Buffer.from(
        `mirrxor/v2/eof|${ingestId}|${chunkIndex}`,
        "ascii",
      );
      aeadOpen(dek, nonce, eofAad, eofTag);
      eofSeen = true;
      break;
    }
    if (
      chunkLen > ENVELOPE_CHUNK_BYTES ||
      pos + chunkLen + GCM_TAG_BYTES > buf.length
    ) {
      throw new CryptoError("Corrupt or truncated encrypted envelope chunk");
    }
    const ctTag = buf.subarray(pos, pos + chunkLen + GCM_TAG_BYTES);
    pos += chunkLen + GCM_TAG_BYTES;
    const aad = Buffer.from(
      `mirrxor/v2/stage|${ingestId}|${chunkIndex}`,
      "ascii",
    );
    outParts.push(aeadOpen(dek, nonce, aad, ctTag));
    chunkIndex++;
  }

  if (!eofSeen || pos !== buf.length) {
    throw new CryptoError(
      "Missing EOF sentinel or unexpected trailing bytes in envelope",
    );
  }
  return Buffer.concat(outParts);
}

// ---------------------------------------------------------------------------
// Base64url Strict Encoding, Receipt Canonicalization & Control-Plane Auth
// ---------------------------------------------------------------------------

export function b64urlEncode(data) {
  return asBuffer(data, "b64url")
    .toString("base64url");
}

export function b64urlDecodeStrict(text) {
  if (!isAsciiString(text) || text.length === 0 || text.includes("=")) {
    throw new ReceiptVerificationError("Non-canonical base64url signature");
  }
  if (!/^[A-Za-z0-9_-]+$/.test(text)) {
    throw new ReceiptVerificationError("Malformed base64url signature");
  }
  const raw = Buffer.from(text, "base64url");
  if (raw.toString("base64url") !== text) {
    throw new ReceiptVerificationError(
      "Non-canonical base64url signature encoding",
    );
  }
  return raw;
}

export function canonicalReceiptMessage(receipt) {
  const fields = [
    "mirrxor/v2/pull-ack",
    String(receipt.ingestId),
    String(receipt.leaseId),
    String(receipt.ciphertextSha256),
    String(receipt.plaintextSha256),
    String(receipt.ackedAt),
    String(receipt.pullerKeyId),
  ];
  return Buffer.from(fields.join("|"), "utf8");
}

export function computeReceiptHash(receipt) {
  const msg = Buffer.concat([
    canonicalReceiptMessage(receipt),
    Buffer.from("|" + String(receipt.sig), "ascii"),
  ]);
  return sha256Hex(msg);
}

export function canonicalControlRequestMessage({
  method,
  path,
  ts,
  nonce,
  bodySha256,
  pullerKeyId,
}) {
  return Buffer.from(
    [
      "mirrxor/v2/control",
      String(method).toUpperCase(),
      String(path),
      String(ts),
      String(nonce),
      String(bodySha256),
      String(pullerKeyId),
    ].join("|"),
    "utf8",
  );
}

export function signControlRequest({
  ed25519Seed,
  pullerKeyId,
  method,
  path,
  body = Buffer.alloc(0),
  ts = Math.floor(Date.now() / 1000),
  nonce = randomBytes(16).toString("hex"),
}) {
  const bodyBuf =
    typeof body === "string" ? Buffer.from(body, "utf8") : asBuffer(body, "body");
  const bodySha256 = sha256Hex(bodyBuf);
  const msg = canonicalControlRequestMessage({
    method,
    path,
    ts,
    nonce,
    bodySha256,
    pullerKeyId,
  });
  const sig = ed25519Sign(ed25519Seed, msg);
  return {
    "x-mrxr-key-id": pullerKeyId,
    "x-mrxr-ts": String(ts),
    "x-mrxr-nonce": nonce,
    "x-mrxr-sig": b64urlEncode(sig),
  };
}

export function verifyControlRequest({
  headers,
  method,
  path,
  body = Buffer.alloc(0),
  pullerEd25519Pub,
  pullerKeyId,
  nowSec = Math.floor(Date.now() / 1000),
  seenNonces = null,
}) {
  const keyId = headers["x-mrxr-key-id"];
  const tsRaw = headers["x-mrxr-ts"];
  const nonce = headers["x-mrxr-nonce"];
  const sigRaw = headers["x-mrxr-sig"];

  if (
    !isAsciiString(keyId) ||
    !isAsciiString(tsRaw) ||
    !isAsciiString(nonce) ||
    !isAsciiString(sigRaw)
  ) {
    return { ok: false, status: 401, code: "MISSING_CONTROL_AUTH" };
  }
  if (keyId !== pullerKeyId) {
    return { ok: false, status: 403, code: "UNKNOWN_PULLER_KEY_ID" };
  }
  if (!/^\d{1,12}$/.test(tsRaw)) {
    return { ok: false, status: 401, code: "INVALID_CONTROL_TIMESTAMP" };
  }
  const ts = Number(tsRaw);
  if (!Number.isSafeInteger(ts) || Math.abs(nowSec - ts) > CONTROL_AUTH_SKEW_SEC) {
    return { ok: false, status: 401, code: "STALE_CONTROL_TIMESTAMP" };
  }
  if (!INGEST_ID_RE.test(nonce)) {
    return { ok: false, status: 401, code: "INVALID_CONTROL_NONCE" };
  }
  let sigBytes;
  try {
    sigBytes = b64urlDecodeStrict(sigRaw);
  } catch {
    return { ok: false, status: 403, code: "INVALID_CONTROL_SIGNATURE" };
  }
  if (sigBytes.length !== 64) {
    return { ok: false, status: 403, code: "INVALID_CONTROL_SIGNATURE" };
  }

  const bodyBuf =
    typeof body === "string" ? Buffer.from(body, "utf8") : asBuffer(body, "body");
  const msg = canonicalControlRequestMessage({
    method,
    path,
    ts,
    nonce,
    bodySha256: sha256Hex(bodyBuf),
    pullerKeyId,
  });
  if (!ed25519Verify(pullerEd25519Pub, msg, sigBytes)) {
    return { ok: false, status: 403, code: "INVALID_CONTROL_SIGNATURE" };
  }

  if (seenNonces instanceof Map) {
    for (const [k, exp] of seenNonces) {
      if (exp <= nowSec) seenNonces.delete(k);
    }
    if (seenNonces.has(nonce)) {
      return { ok: false, status: 403, code: "REPLAYED_CONTROL_NONCE" };
    }
    seenNonces.set(nonce, Math.max(nowSec, ts) + CONTROL_AUTH_SKEW_SEC + 2);
  }

  return { ok: true };
}

// ---------------------------------------------------------------------------
// Safe Filesystem Primitives (O_NOFOLLOW, O_EXCL, 0600, Crypto-Shredding)
// ---------------------------------------------------------------------------

function writeAll(fd, data) {
  const buf = asBuffer(data, "writeData");
  let total = 0;
  while (total < buf.length) {
    const written = writeSync(fd, buf, total, buf.length - total);
    if (written <= 0) {
      const err = new Error("Short write returned 0 bytes");
      err.code = "EIO";
      throw err;
    }
    total += written;
  }
}

function fsyncDir(dirPath) {
  const fd = openSync(dirPath, fsConstants.O_RDONLY | O_NOFOLLOW);
  try {
    fsyncSync(fd);
  } finally {
    closeSync(fd);
  }
}

function readRegularBytes(filePath) {
  // S4: Verify regular file via lstat before open, and use O_NONBLOCK so FIFOs cannot hang
  const lst = lstatSync(filePath);
  if (lst.isSymbolicLink() || !lst.isFile()) {
    const err = new Error(`Refusing to read non-regular file: ${filePath}`);
    err.code = "EPERM";
    throw err;
  }
  const fd = openSync(
    filePath,
    fsConstants.O_RDONLY | O_NOFOLLOW | O_NONBLOCK,
  );
  try {
    const st = fstatSync(fd);
    if (!st.isFile()) {
      const err = new Error(`Refusing to read non-regular file: ${filePath}`);
      err.code = "EPERM";
      throw err;
    }
    const chunks = [];
    const buf = Buffer.allocUnsafe(65536);
    while (true) {
      const n = readSync(fd, buf, 0, buf.length, null);
      if (n === 0) break;
      chunks.push(Buffer.from(buf.subarray(0, n)));
    }
    return Buffer.concat(chunks);
  } finally {
    closeSync(fd);
  }
}

export function shredAndUnlink(filePath) {
  let st;
  try {
    st = lstatSync(filePath);
  } catch (err) {
    if (err.code === "ENOENT") return false;
    throw err;
  }

  if (st.isSymbolicLink()) {
    // Never follow or write through a symlink.
    return false;
  }
  if (st.isDirectory()) {
    const err = new Error(`Refusing to shred directory: ${filePath}`);
    err.code = "EISDIR";
    throw err;
  }
  if (!st.isFile()) {
    const err = new Error(`Refusing to shred non-regular file: ${filePath}`);
    err.code = "EPERM";
    throw err;
  }

  // S3: Only overwrite in-place when nlink === 1 so hard-linked foreign files are never clobbered
  if (st.size > 0 && st.nlink === 1) {
    let fd = -1;
    try {
      fd = openSync(filePath, fsConstants.O_WRONLY | O_NOFOLLOW);
    } catch {
      fd = -1;
    }
    if (fd >= 0) {
      try {
        const fst = fstatSync(fd);
        if (
          fst.isFile() &&
          fst.dev === st.dev &&
          fst.ino === st.ino &&
          fst.nlink === 1
        ) {
          let remaining = fst.size;
          const zeroBlock = Buffer.alloc(Math.min(remaining, 65536));
          while (remaining > 0) {
            const chunkLen = Math.min(remaining, zeroBlock.length);
            writeAll(fd, zeroBlock.subarray(0, chunkLen));
            remaining -= chunkLen;
          }
          fsyncSync(fd);
        }
      } catch {
        // Best-effort overwrite before unlink
      } finally {
        closeSync(fd);
      }
    }
  }

  try {
    unlinkSync(filePath);
    return true;
  } catch (err) {
    if (err.code === "ENOENT") return false;
    throw err;
  }
}

function writeAtomic(
  filePath,
  data,
  mode = 0o600,
  { shredReplaced = false, mtimeSec = null } = {},
) {
  const dir = dirname(filePath);
  const part = join(
    dir,
    `.${randomBytes(8).toString("hex")}.${basename(filePath)}.part`,
  );
  const flags =
    fsConstants.O_WRONLY |
    fsConstants.O_CREAT |
    fsConstants.O_EXCL |
    O_NOFOLLOW;
  const fd = openSync(part, flags, mode);
  try {
    writeAll(fd, data);
    if (mtimeSec !== null && Number.isFinite(mtimeSec)) {
      try {
        futimesSync(fd, mtimeSec, mtimeSec);
      } catch {}
    }
    fsyncSync(fd);
  } catch (err) {
    closeSync(fd);
    try {
      unlinkSync(part);
    } catch {}
    throw err;
  }
  closeSync(fd);

  let oldBackup = null;
  if (shredReplaced) {
    try {
      const existing = lstatSync(filePath);
      if (existing.isFile() && !existing.isSymbolicLink()) {
        const candidate = join(
          dir,
          `.${randomBytes(8).toString("hex")}.${basename(filePath)}.old`,
        );
        linkSync(filePath, candidate);
        oldBackup = candidate;
      }
    } catch {
      oldBackup = null;
    }
  }

  try {
    renameSync(part, filePath);
  } catch (err) {
    try {
      unlinkSync(part);
    } catch {}
    if (oldBackup) {
      try {
        unlinkSync(oldBackup);
      } catch {}
    }
    throw err;
  }
  fsyncDir(dir);

  // S6a/S6c: Overwrite and unlink the replaced inode (now nlink === 1)
  if (oldBackup) {
    try {
      shredAndUnlink(oldBackup);
      fsyncDir(dir);
    } catch {}
  }
}

function writeExclusive(filePath, data, mode = 0o600) {
  try {
    lstatSync(filePath);
    throw new InvalidClipError(
      `Refusing to overwrite existing archive file: ${basename(filePath)}`,
      409,
    );
  } catch (err) {
    if (err instanceof InvalidClipError) throw err;
    if (err.code !== "ENOENT") throw err;
  }

  const dir = dirname(filePath);
  const part = join(
    dir,
    `.${randomBytes(8).toString("hex")}.${basename(filePath)}.part`,
  );
  const flags =
    fsConstants.O_WRONLY |
    fsConstants.O_CREAT |
    fsConstants.O_EXCL |
    O_NOFOLLOW;
  const fd = openSync(part, flags, mode);
  try {
    writeAll(fd, data);
    fsyncSync(fd);
  } catch (err) {
    closeSync(fd);
    try {
      unlinkSync(part);
    } catch {}
    throw err;
  }
  closeSync(fd);
  try {
    linkSync(part, filePath);
  } catch (err) {
    try {
      unlinkSync(part);
    } catch {}
    if (err.code === "EEXIST") {
      throw new InvalidClipError(
        `Refusing to overwrite existing archive file: ${basename(filePath)}`,
        409,
      );
    }
    throw err;
  }
  try {
    unlinkSync(part);
  } catch {}
  fsyncDir(dir);
}

function isPidAlive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (err) {
    return err.code === "EPERM";
  }
}

function acquireStoreLock(rootRealPath) {
  if (ACTIVE_LOCKS.has(rootRealPath)) {
    throw new EphemeralStoreError(
      409,
      "STORE_LOCKED",
      "Staging directory is already locked by another store",
    );
  }
  const lockPath = join(rootRealPath, STORE_LOCK_NAME);
  const nonce = randomBytes(16).toString("hex");
  const payload = Buffer.from(
    canonicalJson({ pid: process.pid, nonce, createdAt: Date.now() }) + "\n",
    "utf8",
  );
  const flags =
    fsConstants.O_WRONLY |
    fsConstants.O_CREAT |
    fsConstants.O_EXCL |
    O_NOFOLLOW;

  // P3b: Write lock payload to a temporary file first, then atomically link into place
  const tmpLock = join(
    rootRealPath,
    `.lock.${randomBytes(8).toString("hex")}.part`,
  );
  let fd;
  try {
    fd = openSync(tmpLock, flags, 0o600);
  } catch (err) {
    if (err.code === "ENOSPC") {
      throw new StorageQuotaError("Disk full while creating store lock");
    }
    throw new ConfigError(`Cannot open staging lock file: ${err.message}`);
  }
  try {
    writeAll(fd, payload);
    fsyncSync(fd);
  } catch (err) {
    closeSync(fd);
    try {
      unlinkSync(tmpLock);
    } catch {}
    if (err.code === "ENOSPC") {
      throw new StorageQuotaError("Disk full while writing store lock");
    }
    throw new ConfigError(`Cannot write staging lock file: ${err.message}`);
  }
  closeSync(fd);

  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        linkSync(tmpLock, lockPath);
        try {
          unlinkSync(tmpLock);
        } catch {}
        fsyncDir(rootRealPath);
        ACTIVE_LOCKS.add(rootRealPath);
        return { lockPath, rootRealPath, nonce };
      } catch (err) {
        if (err.code !== "EEXIST") {
          throw new ConfigError(`Cannot link staging lock file: ${err.message}`);
        }
        // Inspect existing lockfile; reclaim ONLY if written before last boot,
        // from an earlier run of our own PID, or owning PID is demonstrably dead (P3a).
        let stale = false;
        let rawBefore = null;
        try {
          rawBefore = readRegularBytes(lockPath);
          const info = JSON.parse(rawBefore.toString("utf8").trim());
          if (info && typeof info === "object") {
            const bootTimeMs = Date.now() - uptime() * 1000;
            const beforeBoot =
              Number.isFinite(info.createdAt) &&
              info.createdAt < bootTimeMs - 1000;
            const ownPriorRun =
              info.pid === process.pid &&
              Number.isFinite(info.createdAt) &&
              info.createdAt < PROCESS_START_MS - 500;
            const pidDead =
              Number.isInteger(info.pid) && !isPidAlive(info.pid);
            stale = beforeBoot || ownPriorRun || pidDead;
          }
        } catch {
          stale = false;
        }
        if (!stale || !rawBefore || attempt === 1) {
          throw new EphemeralStoreError(
            409,
            "STORE_LOCKED",
            "Staging directory is already locked by another store",
          );
        }
        const retired = join(
          rootRealPath,
          `.stale.${randomBytes(8).toString("hex")}.lock`,
        );
        try {
          renameSync(lockPath, retired);
        } catch {
          throw new EphemeralStoreError(
            409,
            "STORE_LOCKED",
            "Staging directory is already locked by another store",
          );
        }
        // P3c: Verify the retired lockfile is the exact one judged stale; if another
        // starter raced and replaced it, put it back and fail closed.
        let sameLock = false;
        try {
          const rawRetired = readRegularBytes(retired);
          sameLock = rawRetired.equals(rawBefore);
        } catch {
          sameLock = false;
        }
        if (!sameLock) {
          try {
            linkSync(retired, lockPath);
          } catch {}
          try {
            unlinkSync(retired);
          } catch {}
          throw new EphemeralStoreError(
            409,
            "STORE_LOCKED",
            "Staging directory is already locked by another store",
          );
        }
        try {
          unlinkSync(retired);
        } catch {}
      }
    }
  } finally {
    try {
      unlinkSync(tmpLock);
    } catch {}
  }
  throw new EphemeralStoreError(
    409,
    "STORE_LOCKED",
    "Staging directory is already locked by another store",
  );
}

function releaseStoreLock(lockHandle) {
  if (!lockHandle) return;
  const { lockPath, rootRealPath, nonce } = lockHandle;
  ACTIVE_LOCKS.delete(rootRealPath);
  try {
    const raw = readRegularBytes(lockPath).toString("utf8").trim();
    const info = JSON.parse(raw);
    if (info && info.nonce === nonce) {
      unlinkSync(lockPath);
    }
  } catch {
    // Best-effort cleanup
  }
}

// ---------------------------------------------------------------------------
// Zero-PII Keyed Hash-Chained Audit Log
// ---------------------------------------------------------------------------

const FORBIDDEN_AUDIT_KEYS = new Set([
  "email",
  "name",
  "ip",
  "userAgent",
  "filename",
  "sub",
  "subHash",
  "ingestId",
  "bpm",
]);
const HOUR_BUCKET_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:00Z$/;
const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const IPV4_RE = /\b(?:\d{1,3}\.){3}\d{1,3}\b/;

function coarseUtcHour(tsSec) {
  const d = new Date(Math.floor(tsSec) * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:00Z`;
}

function auditMacKey(auditSalt) {
  return hkdfSha256(
    auditSalt,
    Buffer.alloc(0),
    Buffer.from("mirrxor/v2/audit-mac", "ascii"),
    32,
  );
}

function auditLineHash(entryWithoutHash) {
  return sha256Hex(Buffer.from(canonicalJson(entryWithoutHash), "utf8"));
}

function auditLineMac(macKey, entryWithoutHashAndMac) {
  return hmacSha256Hex(
    macKey,
    Buffer.from(canonicalJson(entryWithoutHashAndMac), "utf8"),
  );
}

export function verifyAuditLog(
  auditPath,
  {
    maxTtlSec = MAX_TTL_SEC,
    now = null,
    forbiddenRawTokens = null,
    auditSalt = null,
    expectedSeq = null,
    expectedLastHash = null,
  } = {},
) {
  if (!existsSync(auditPath)) {
    if (expectedSeq !== null && expectedSeq > 0) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_CHAIN_BROKEN",
        "Audit log file is missing",
      );
    }
    if (
      expectedLastHash !== null &&
      !safeEqualHex(expectedLastHash, GENESIS_HASH)
    ) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_CHAIN_BROKEN",
        "Audit log missing for non-genesis anchor",
      );
    }
    return {
      ok: true,
      entries: 0,
      openStaged: 0,
      nukedCount: 0,
      lastHash: GENESIS_HASH,
    };
  }

  let prevHash = GENESIS_HASH;
  let seqCursor = 1;
  const openStaged = new Map();
  const nukedRefs = new Set();
  let entries = 0;
  const macKey = auditSalt ? auditMacKey(asBuffer(auditSalt, "auditSalt")) : null;

  let rawText;
  try {
    rawText = new TextDecoder("utf8", { fatal: true }).decode(
      readRegularBytes(auditPath),
    );
  } catch (err) {
    throw new EphemeralStoreError(
      500,
      "AUDIT_CHAIN_BROKEN",
      `Unreadable audit log: ${err.message}`,
    );
  }

  if (Array.isArray(forbiddenRawTokens)) {
    for (const tok of forbiddenRawTokens) {
      if (tok && rawText.includes(tok)) {
        throw new EphemeralStoreError(
          500,
          "AUDIT_PII_LEAK",
          "Forbidden raw token leaked in audit log",
        );
      }
    }
  }

  const lines = rawText.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    const lineNo = i + 1;
    if (!rawLine.trim()) continue;
    if (EMAIL_RE.test(rawLine) || IPV4_RE.test(rawLine)) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_PII_LEAK",
        `PII pattern detected on audit line ${lineNo}`,
      );
    }
    let entry;
    try {
      entry = parseJsonStrict(rawLine, "AUDIT_CHAIN_BROKEN");
    } catch (err) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_CHAIN_BROKEN",
        `Malformed JSON on audit line ${lineNo}: ${err.detail || err.message}`,
      );
    }
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_CHAIN_BROKEN",
        `Non-object entry on audit line ${lineNo}`,
      );
    }
    for (const k of Object.keys(entry)) {
      if (FORBIDDEN_AUDIT_KEYS.has(k)) {
        throw new EphemeralStoreError(
          500,
          "AUDIT_PII_LEAK",
          `Forbidden key on audit line ${lineNo}`,
        );
      }
    }
    if (entry.v !== 2 || entry.seq !== seqCursor) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_CHAIN_BROKEN",
        `Unexpected version/seq at line ${lineNo}`,
      );
    }
    if (entry.prevHash !== prevHash) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_CHAIN_BROKEN",
        `prevHash mismatch at line ${lineNo}`,
      );
    }
    for (const tsField of ["stagedHour", "nukedHour"]) {
      const val = entry[tsField];
      if (
        val !== null &&
        val !== undefined &&
        (typeof val !== "string" || !HOUR_BUCKET_RE.test(val))
      ) {
        throw new EphemeralStoreError(
          500,
          "AUDIT_TIMESTAMP_LEAK",
          `Non-coarse timestamp in ${tsField}`,
        );
      }
    }

    const storedLineHash = entry.lineHash;
    const body = { ...entry };
    delete body.lineHash;
    const computed = auditLineHash(body);
    if (
      typeof storedLineHash !== "string" ||
      !safeEqualHex(storedLineHash, computed)
    ) {
      throw new EphemeralStoreError(
        500,
        "AUDIT_CHAIN_BROKEN",
        `lineHash tampered at line ${lineNo}`,
      );
    }

    if (macKey) {
      const storedMac = entry.lineMac;
      const bodyNoMac = { ...body };
      delete bodyNoMac.lineMac;
      const expectedMac = auditLineMac(macKey, bodyNoMac);
      if (
        typeof storedMac !== "string" ||
        !safeEqualHex(storedMac, expectedMac)
      ) {
        throw new EphemeralStoreError(
          500,
          "AUDIT_CHAIN_BROKEN",
          `lineMac tampered at line ${lineNo}`,
        );
      }
    }

    prevHash = storedLineHash;
    seqCursor++;
    entries++;

    const ev = entry.event;
    const ref = entry.ingestRef;
    if (ev === "STAGED" && ref) {
      openStaged.set(ref, entry.stagedHour);
    } else if (ev === "NUKED" && ref) {
      openStaged.delete(ref);
      nukedRefs.add(ref);
    }
  }

  if (expectedSeq !== null && entries !== expectedSeq) {
    throw new EphemeralStoreError(
      500,
      "AUDIT_CHAIN_BROKEN",
      `Audit log entry count ${entries} != anchored seq ${expectedSeq}`,
    );
  }
  if (expectedLastHash !== null && !safeEqualHex(prevHash, expectedLastHash)) {
    throw new EphemeralStoreError(
      500,
      "AUDIT_CHAIN_BROKEN",
      "Audit log tail hash does not match anchor",
    );
  }

  if (now !== null) {
    for (const [ref, stagedHour] of openStaged) {
      const stagedSec = Date.parse(stagedHour) / 1000;
      if (now - stagedSec > maxTtlSec + 3600) {
        throw new EphemeralStoreError(
          500,
          "AUDIT_TTL_VIOLATION",
          `Clip ref ${ref} remained un-nuked beyond TTL`,
        );
      }
    }
  }

  return {
    ok: true,
    entries,
    openStaged: openStaged.size,
    nukedCount: nukedRefs.size,
    lastHash: prevHash,
  };
}

// ---------------------------------------------------------------------------
// EphemeralStagingStore (Zero-Knowledge Server Side)
// ---------------------------------------------------------------------------

export class EphemeralStagingStore {
  constructor(
    rootDir,
    {
      pullerX25519Pub,
      pullerEd25519Pub,
      pullerKeyId = "studio-pull-2026q4",
      auditSalt,
      ttlSec = DEFAULT_TTL_SEC,
      leaseTtlSec = DEFAULT_LEASE_TTL_SEC,
      maxStagedBytes = DEFAULT_MAX_STAGED_BYTES,
      maxStagedClips = DEFAULT_MAX_STAGED_CLIPS,
      maxClipsPerSub = null,
      allowIgnoredOwnership = false,
      requireTimeMachineExclusion = false,
      clock = () => Date.now() / 1000,
    } = {},
  ) {
    this._lockHandle = null;
    this._closed = false;
    this._lastDeleteFailures = 0;
    this._controlSeenNonces = new Map();
    this._revokedSubRefAt = Object.create(null);
    this._revokedClipIdsFromOrders = Object.create(null);

    if (!isFiniteNumber(ttlSec) || !(ttlSec > 0 && ttlSec <= MAX_TTL_SEC)) {
      throw new ConfigError(
        `ttlSec=${ttlSec} violates fail-closed bounds (1..${MAX_TTL_SEC}s)`,
      );
    }
    if (!isFiniteNumber(leaseTtlSec) || !(leaseTtlSec > 0 && leaseTtlSec <= 3600)) {
      throw new ConfigError(
        `leaseTtlSec=${leaseTtlSec} out of bounds (1..3600s)`,
      );
    }
    if (!Number.isInteger(maxStagedBytes) || maxStagedBytes <= 0) {
      throw new ConfigError("maxStagedBytes must be a positive integer");
    }
    if (!Number.isInteger(maxStagedClips) || maxStagedClips <= 0) {
      throw new ConfigError("maxStagedClips must be a positive integer");
    }
    if (!isAsciiString(pullerKeyId) || pullerKeyId.length === 0) {
      throw new ConfigError("pullerKeyId must be a non-empty ASCII string");
    }
    let saltBuf;
    try {
      saltBuf = asBuffer(auditSalt, "auditSalt");
    } catch {
      throw new ConfigError(
        "auditSalt (>= 16 bytes) is required for deterministic zero-PII refs and state MAC",
      );
    }
    if (saltBuf.length < 16) {
      throw new ConfigError(
        "auditSalt (>= 16 bytes) is required for deterministic zero-PII refs and state MAC",
      );
    }

    validateX25519PublicKey(pullerX25519Pub);
    validateEd25519PublicKey(pullerEd25519Pub);

    this.root = resolve(String(rootDir));

    if (!allowIgnoredOwnership && isVolumeIgnoringOwnership(this.root)) {
      throw new ConfigError(
        "Staging directory resides on a volume mounted with 'noowners' (ownership ignored); " +
          "OS 0700 multi-user isolation is not enforced. Use an ownership-enabled volume or pass " +
          "allowIgnoredOwnership: true explicitly for isolated single-user development.",
      );
    }
    if (requireTimeMachineExclusion && !isPathExcludedFromTimeMachine(this.root)) {
      throw new ConfigError(
        "Staging directory is not excluded from Time Machine backups; run `tmutil addexclusion` first.",
      );
    }

    // Validate root is not a symlink
    let rootStat = null;
    try {
      rootStat = lstatSync(this.root);
    } catch (err) {
      if (err.code !== "ENOENT") throw err;
    }
    if (rootStat === null) {
      mkdirSync(this.root, { recursive: true, mode: 0o700 });
      chmodSync(this.root, 0o700);
    } else {
      if (rootStat.isSymbolicLink() || !rootStat.isDirectory()) {
        throw new ConfigError(
          "Staging root must be a real directory, not a symlink",
        );
      }
      chmodSync(this.root, 0o700);
    }

    const rootReal = realpathSync(this.root);
    this._lockHandle = acquireStoreLock(rootReal);

    try {
      this.clipsDir = join(this.root, "clips");
      this.markerPath = join(this.root, STORE_MARKER_NAME);
      this.statePath = join(this.root, "state.json");
      this.auditPath = join(this.root, "audit.ndjson");
      this.revocationsPath = join(this.root, "pending_archive_revocations.json");

      let hasMarker = false;
      try {
        hasMarker = lstatSync(this.markerPath).isFile();
      } catch (err) {
        if (err.code !== "ENOENT") throw err;
      }

      let clipsStat = null;
      try {
        clipsStat = lstatSync(this.clipsDir);
      } catch (err) {
        if (err.code !== "ENOENT") throw err;
      }
      if (clipsStat === null) {
        mkdirSync(this.clipsDir, { mode: 0o700 });
        chmodSync(this.clipsDir, 0o700);
      } else {
        if (clipsStat.isSymbolicLink() || !clipsStat.isDirectory()) {
          throw new ConfigError(
            "clips path must be a real directory, not a symlink",
          );
        }
        if (!hasMarker && readdirSync(this.clipsDir).length > 0) {
          throw new ConfigError(
            "Refusing to initialize on a pre-existing non-empty clips directory",
          );
        }
        chmodSync(this.clipsDir, 0o700);
      }

      if (!hasMarker) {
        const mfd = openSync(
          this.markerPath,
          fsConstants.O_WRONLY | fsConstants.O_CREAT | O_NOFOLLOW,
          0o600,
        );
        try {
          writeAll(mfd, Buffer.from("mrxr-staging-v2\n", "ascii"));
          fsyncSync(mfd);
        } finally {
          closeSync(mfd);
        }
        fsyncDir(this.root);
      }

      this.pullerX25519Pub = Buffer.from(asBuffer(pullerX25519Pub));
      this.pullerEd25519Pub = Buffer.from(asBuffer(pullerEd25519Pub));
      this.pullerKeyId = pullerKeyId;
      this.auditSalt = Buffer.from(saltBuf);
      this.ttlSec = ttlSec;
      this.leaseTtlSec = leaseTtlSec;
      this.maxStagedBytes = maxStagedBytes;
      this.maxStagedClips = maxStagedClips;
      if (maxClipsPerSub === null || maxClipsPerSub === undefined) {
        this.maxClipsPerSub =
          maxStagedClips >= 4
            ? Math.max(1, Math.min(10, Math.floor(maxStagedClips / 4)))
            : maxStagedClips;
      } else {
        if (!Number.isInteger(maxClipsPerSub) || maxClipsPerSub <= 0) {
          throw new ConfigError("maxClipsPerSub must be a positive integer");
        }
        this.maxClipsPerSub = maxClipsPerSub;
      }
      this._clock = clock;

      this._stateMacKey = hkdfSha256(
        this.auditSalt,
        Buffer.alloc(0),
        Buffer.from("mirrxor/v2/state-mac", "ascii"),
        32,
      );
      this._shredWrapKey = hkdfSha256(
        this.auditSalt,
        Buffer.alloc(0),
        Buffer.from("mirrxor/v2/shred-share", "ascii"),
        32,
      );
      this._auditMacKey = auditMacKey(this.auditSalt);

      const tail = this._loadAuditTail();
      this._auditSeq = tail.seq;
      this._auditLastHash = tail.lastHash;
      this._state = this._loadState();
      this._lastPersistedClockSeen = Number(
        this._state.lastClockSeen ?? this._clock(),
      );

      if (this._auditSeq >= Number(this._state.auditSeq || 0)) {
        this._state.auditSeq = this._auditSeq;
        this._state.auditLastHash = this._auditLastHash;
      } else {
        this._auditSeq = Number(this._state.auditSeq);
        this._auditLastHash = String(this._state.auditLastHash);
      }

      // W5/W6: Reconcile state against audit log and pending revocation orders
      this._syncRevokedSubRefsFromOrders();
      this._reconcileStateWithAuditAndRevocations(tail.nukedRefs);

      // Immediate expiry & clock-rollback check on startup (T4, T3a)
      this.sweepExpired();
    } catch (err) {
      // P4: Before giving up on a damaged store or changed salt, shred clip files older than 72 h
      if (
        this.clipsDir &&
        typeof this._clock === "function" &&
        err instanceof EphemeralStoreError &&
        (err.code === "STATE_TAMPERED" ||
          err.code === "AUDIT_CHAIN_BROKEN" ||
          err.code === "STATE_UNREADABLE")
      ) {
        try {
          this._purgeExpiredClipFilesByMtime(this._clock());
        } catch {}
      }
      this.close();
      throw err;
    }
  }

  close() {
    if (this._closed) return;
    this._closed = true;
    const handle = this._lockHandle;
    this._lockHandle = null;
    releaseStoreLock(handle);
  }

  _freshState() {
    return {
      v: 2,
      clips: {},
      revokedSubAt: {},
      revokedClips: {},
      lastClockSeen: this._clock(),
      auditSeq: this._auditSeq,
      auditLastHash: this._auditLastHash,
    };
  }

  _computeStateMac(stateWithoutMac) {
    return hmacSha256Hex(
      this._stateMacKey,
      Buffer.from(canonicalJson(stateWithoutMac), "utf8"),
    );
  }

  _purgeAllStoreClipFiles() {
    let purged = 0;
    for (const name of readdirSync(this.clipsDir).sort()) {
      const full = join(this.clipsDir, name);
      let st;
      try {
        st = lstatSync(full);
      } catch {
        continue;
      }
      if (!st.isFile()) continue;
      if (!STORE_CLIP_FILE_RE.test(name)) continue;
      try {
        if (shredAndUnlink(full)) purged++;
      } catch {}
    }
    fsyncDir(this.clipsDir);
    return purged;
  }

  _purgeExpiredClipFilesByMtime(nowSec) {
    let purged = 0;
    let entries;
    try {
      entries = readdirSync(this.clipsDir).sort();
    } catch {
      return 0;
    }
    for (const name of entries) {
      if (!STORE_CLIP_FILE_RE.test(name)) continue;
      const full = join(this.clipsDir, name);
      let st;
      try {
        st = lstatSync(full);
      } catch {
        continue;
      }
      if (!st.isFile() || st.isSymbolicLink()) continue;
      const ageSec = nowSec - st.mtimeMs / 1000;
      if (ageSec >= MAX_TTL_SEC) {
        try {
          if (shredAndUnlink(full)) purged++;
        } catch {}
      }
    }
    try {
      fsyncDir(this.clipsDir);
    } catch {}
    return purged;
  }

  _loadState() {
    if (!existsSync(this.statePath)) {
      return this._freshState();
    }
    let rawBytes;
    try {
      rawBytes = readRegularBytes(this.statePath);
    } catch (err) {
      throw new EphemeralStoreError(
        500,
        "STATE_UNREADABLE",
        `Cannot read state.json: ${err.message}`,
      );
    }

    let data;
    try {
      const rawText = new TextDecoder("utf8", { fatal: true }).decode(rawBytes);
      data = parseJsonStrict(rawText, "STATE_TAMPERED");
    } catch (err) {
      if (
        err instanceof EphemeralStoreError &&
        err.detail.includes("Duplicate JSON key")
      ) {
        throw err;
      }
      // X3: Truncated/corrupt state.json -> fail closed by purging all staged clips
      this._purgeAllStoreClipFiles();
      const fresh = this._freshState();
      this._state = fresh;
      this._saveState();
      return fresh;
    }

    if (!data || typeof data !== "object" || Array.isArray(data)) {
      throw new EphemeralStoreError(
        500,
        "STATE_TAMPERED",
        "state.json root must be a JSON object",
      );
    }

    const storedMac = data.stateMac;
    const body = { ...data };
    delete body.stateMac;
    const expectedMac = this._computeStateMac(body);
    if (
      typeof storedMac !== "string" ||
      !safeEqualHex(storedMac, expectedMac)
    ) {
      throw new EphemeralStoreError(
        500,
        "STATE_TAMPERED",
        "state.json MAC verification failed",
      );
    }

    if (
      !body.clips ||
      typeof body.clips !== "object" ||
      Array.isArray(body.clips) ||
      !body.revokedSubAt ||
      typeof body.revokedSubAt !== "object" ||
      Array.isArray(body.revokedSubAt) ||
      !body.revokedClips ||
      typeof body.revokedClips !== "object" ||
      Array.isArray(body.revokedClips)
    ) {
      throw new EphemeralStoreError(
        500,
        "STATE_TAMPERED",
        "state.json missing required sections",
      );
    }

    // Strict canonical ID allowlist on every loaded entry (F1b)
    for (const [cid, rec] of Object.entries(body.clips)) {
      if (
        !isValidIngestId(cid) ||
        !rec ||
        typeof rec !== "object" ||
        rec.ingestId !== cid
      ) {
        throw new EphemeralStoreError(
          500,
          "STATE_TAMPERED",
          `Invalid clip ID in state.json: ${cid}`,
        );
      }
    }
    for (const cid of Object.keys(body.revokedClips)) {
      if (!isValidIngestId(cid)) {
        throw new EphemeralStoreError(
          500,
          "STATE_TAMPERED",
          `Invalid revoked clip ID in state.json: ${cid}`,
        );
      }
    }

    if (body.lastClockSeen === undefined) body.lastClockSeen = this._clock();
    if (body.auditSeq === undefined) body.auditSeq = 0;
    if (body.auditLastHash === undefined) body.auditLastHash = GENESIS_HASH;
    return body;
  }

  _saveState() {
    this._state.auditSeq = this._auditSeq;
    this._state.auditLastHash = this._auditLastHash;
    const payload = { ...this._state };
    delete payload.stateMac;
    payload.stateMac = this._computeStateMac(payload);
    writeAtomic(
      this.statePath,
      Buffer.from(canonicalJson(payload), "utf8"),
      0o600,
      { shredReplaced: true },
    );
    this._lastPersistedClockSeen = Number(this._state.lastClockSeen ?? 0);
  }

  _loadAuditTail() {
    const nukedRefs = new Set();
    if (!existsSync(this.auditPath)) {
      return { seq: 0, lastHash: GENESIS_HASH, nukedRefs };
    }
    const rawBytes = readRegularBytes(this.auditPath);
    if (rawBytes.length === 0) {
      return { seq: 0, lastHash: GENESIS_HASH, nukedRefs };
    }

    let validOffset = 0;
    let prevHash = GENESIS_HASH;
    let seq = 0;
    let truncated = false;

    // Split preserving byte offsets
    let cursor = 0;
    while (cursor < rawBytes.length) {
      const nlIdx = rawBytes.indexOf(0x0a, cursor);
      const end = nlIdx === -1 ? rawBytes.length : nlIdx + 1;
      const lineBytes = rawBytes.subarray(cursor, end);
      const isLast = end === rawBytes.length;
      cursor = end;

      const trimmed = lineBytes.toString("utf8").trim();
      if (!trimmed) {
        validOffset += lineBytes.length;
        continue;
      }

      try {
        const text = new TextDecoder("utf8", { fatal: true })
          .decode(lineBytes)
          .trim();
        const entry = parseJsonStrict(text, "AUDIT_CHAIN_BROKEN");
        if (
          !entry ||
          typeof entry !== "object" ||
          entry.v !== 2 ||
          entry.seq !== seq + 1 ||
          entry.prevHash !== prevHash
        ) {
          throw new Error("bad chain header");
        }
        const storedHash = entry.lineHash;
        const body = { ...entry };
        delete body.lineHash;
        if (
          typeof storedHash !== "string" ||
          !safeEqualHex(storedHash, auditLineHash(body))
        ) {
          throw new Error("bad lineHash");
        }
        const storedMac = entry.lineMac;
        const bodyNoMac = { ...body };
        delete bodyNoMac.lineMac;
        if (
          typeof storedMac !== "string" ||
          !safeEqualHex(storedMac, auditLineMac(this._auditMacKey, bodyNoMac))
        ) {
          throw new Error("bad lineMac");
        }
        seq = entry.seq;
        prevHash = storedHash;
        if (entry.event === "NUKED" && typeof entry.ingestRef === "string") {
          nukedRefs.add(entry.ingestRef);
        }
        validOffset += lineBytes.length;
      } catch {
        if (isLast) {
          // X3: Drop incomplete/torn trailing line written before a crash
          truncated = true;
          break;
        }
        throw new EphemeralStoreError(
          500,
          "AUDIT_CHAIN_BROKEN",
          "Corrupt audit line in middle of audit.ndjson",
        );
      }
    }

    if (truncated) {
      const fd = openSync(this.auditPath, fsConstants.O_WRONLY | O_NOFOLLOW);
      try {
        ftruncateSync(fd, validOffset);
        fsyncSync(fd);
      } finally {
        closeSync(fd);
      }
    }

    return { seq, lastHash: prevHash, nukedRefs };
  }

  verifyAudit({ now = null, forbiddenRawTokens = null } = {}) {
    return verifyAuditLog(this.auditPath, {
      maxTtlSec: MAX_TTL_SEC,
      now,
      forbiddenRawTokens,
      auditSalt: this.auditSalt,
      expectedSeq: this._auditSeq,
      expectedLastHash: this._auditLastHash,
    });
  }

  _saltedRef(value) {
    if (!value) return null;
    return hmacSha256Hex(this.auditSalt, Buffer.from(String(value), "utf8")).slice(
      0,
      32,
    );
  }

  _appendAudit({
    event,
    reason,
    ingestId,
    subHash,
    sizeBytes,
    stagedAt,
    nukedAt,
    receiptHash,
  }) {
    const nextSeq = this._auditSeq + 1;
    const body = {
      v: 2,
      seq: nextSeq,
      event,
      reason: reason ?? null,
      ingestRef: this._saltedRef(ingestId),
      subRef: this._saltedRef(subHash),
      sizeBytes: Math.trunc(sizeBytes),
      stagedHour: stagedAt != null ? coarseUtcHour(stagedAt) : null,
      nukedHour: nukedAt != null ? coarseUtcHour(nukedAt) : null,
      receiptHash: receiptHash ?? null,
      prevHash: this._auditLastHash,
    };
    body.lineMac = auditLineMac(this._auditMacKey, body);
    const lineHash = auditLineHash(body);
    body.lineHash = lineHash;
    const line = Buffer.from(canonicalJson(body) + "\n", "utf8");
    const fd = openSync(
      this.auditPath,
      fsConstants.O_WRONLY |
        fsConstants.O_CREAT |
        fsConstants.O_APPEND |
        O_NOFOLLOW,
      0o600,
    );
    const prevSize = fstatSync(fd).size;
    try {
      writeAll(fd, line);
      fsyncSync(fd);
    } catch (err) {
      // P2b/P2c: Roll back any torn or unflushed trailing bytes immediately
      try {
        ftruncateSync(fd, prevSize);
      } catch {}
      try {
        fsyncSync(fd);
      } catch {}
      throw err;
    } finally {
      closeSync(fd);
    }
    // X2b: Advance sequence & tail hash ONLY after durable write + fsync
    this._auditSeq = nextSeq;
    this._auditLastHash = lineHash;
    this._state.auditSeq = nextSeq;
    this._state.auditLastHash = lineHash;
    return lineHash;
  }

  _clipPaths(ingestId) {
    const cid = requireValidIngestId(ingestId);
    return {
      encPath: join(this.clipsDir, `${cid}.enc`),
      keyPath: join(this.clipsDir, `${cid}.key`),
    };
  }

  _activeUsage(subHash = null) {
    let count = 0;
    let totalBytes = 0;
    let subCount = 0;
    for (const rec of Object.values(this._state.clips)) {
      if (rec.state === "STAGED" || rec.state === "LEASED") {
        count++;
        totalBytes += Number(rec.sizeBytes);
        if (subHash !== null && rec.subHash === subHash) {
          subCount++;
        }
      }
    }
    return { count, totalBytes, subCount };
  }

  _checkClockAndNukeOnRollback(now) {
    const lastSeen = Number(this._state.lastClockSeen ?? now);
    if (now < lastSeen - CLOCK_BACKWARD_TOLERANCE_SEC) {
      // T3a: Wall clock moved backwards -> fail closed by nuking all live clips
      let nuked = 0;
      let failed = 0;
      for (const cid of Object.keys(this._state.clips)) {
        const rec = this._state.clips[cid];
        if (
          rec.state === "STAGED" ||
          rec.state === "LEASED" ||
          rec.state === "NUKING"
        ) {
          try {
            this._nukeClip(rec, { reason: "CLOCK_ROLLBACK", receiptHash: null });
            nuked++;
          } catch {
            failed++;
          }
        }
      }
      // P7d: Once every live clip is gone, reset high-water mark to current time
      if (failed === 0) {
        this._state.lastClockSeen = now;
        try {
          this._saveState();
        } catch {}
      }
      return { nuked, failed };
    }
    if (now > lastSeen) {
      this._state.lastClockSeen = now;
    }
    return { nuked: 0, failed: 0 };
  }

  _loadRevocationOrdersStrict() {
    if (!existsSync(this.revocationsPath)) return [];
    let rawText;
    try {
      rawText = new TextDecoder("utf8", { fatal: true }).decode(
        readRegularBytes(this.revocationsPath),
      );
    } catch (err) {
      throw new EphemeralStoreError(
        500,
        "REVOCATIONS_CORRUPT",
        `Unreadable pending_archive_revocations.json: ${err.message}`,
      );
    }
    let loaded;
    try {
      loaded = parseJsonStrict(rawText, "REVOCATIONS_CORRUPT");
    } catch (err) {
      throw new EphemeralStoreError(
        500,
        "REVOCATIONS_CORRUPT",
        `Corrupt pending_archive_revocations.json: ${err.detail || err.message}`,
      );
    }
    if (!Array.isArray(loaded)) {
      throw new EphemeralStoreError(
        500,
        "REVOCATIONS_CORRUPT",
        "pending_archive_revocations.json must be a JSON array",
      );
    }
    for (const item of loaded) {
      if (
        !item ||
        typeof item !== "object" ||
        Array.isArray(item) ||
        typeof item.subRef !== "string" ||
        item.subRef.length === 0 ||
        typeof item.ingestId !== "string" ||
        (item.ingestId !== "*" && !isValidIngestId(item.ingestId)) ||
        !isFiniteNumber(item.revokedAt)
      ) {
        throw new EphemeralStoreError(
          500,
          "REVOCATIONS_CORRUPT",
          "Invalid entry in pending_archive_revocations.json",
        );
      }
    }
    return loaded;
  }

  _syncRevokedSubRefsFromOrders() {
    this._revokedSubRefAt = Object.create(null);
    this._revokedClipIdsFromOrders = Object.create(null);
    for (const [subHash, revTs] of Object.entries(this._state.revokedSubAt)) {
      const subRef = this._saltedRef(subHash);
      if (subRef && isFiniteNumber(Number(revTs))) {
        const prev = this._revokedSubRefAt[subRef];
        this._revokedSubRefAt[subRef] =
          prev !== undefined ? Math.max(prev, Number(revTs)) : Number(revTs);
      }
    }
    for (const [cid, revTs] of Object.entries(this._state.revokedClips)) {
      if (isValidIngestId(cid) && isFiniteNumber(Number(revTs))) {
        this._revokedClipIdsFromOrders[cid] = Number(revTs);
      }
    }
    // W6/W5: Recover withdrawals from pending_archive_revocations.json without
    // crashing startup or overwriting a damaged order file (W4d).
    try {
      const orders = this._loadRevocationOrdersStrict();
      for (const order of orders) {
        if (order.ingestId === "*") {
          const prev = this._revokedSubRefAt[order.subRef];
          this._revokedSubRefAt[order.subRef] =
            prev !== undefined
              ? Math.max(prev, Number(order.revokedAt))
              : Number(order.revokedAt);
        } else if (isValidIngestId(order.ingestId)) {
          const prev = this._revokedClipIdsFromOrders[order.ingestId];
          this._revokedClipIdsFromOrders[order.ingestId] =
            prev !== undefined
              ? Math.max(prev, Number(order.revokedAt))
              : Number(order.revokedAt);
        }
      }
    } catch {
      // Keep damaged file untouched so listPendingArchiveRevocations() reports REVOCATIONS_CORRUPT
    }
  }

  _reconcileStateWithAuditAndRevocations(nukedRefs) {
    let stateChanged = false;
    const now = this._clock();
    if (nukedRefs && nukedRefs.size > 0) {
      for (const cid of Object.keys(this._state.clips)) {
        const rec = this._state.clips[cid];
        if (!rec || rec.state === "NUKED") continue;
        const ingestRef = this._saltedRef(cid);
        if (ingestRef && nukedRefs.has(ingestRef)) {
          // W5: Audit log already proved this clip was nuked; shred restored backup files immediately
          const { encPath, keyPath } = this._clipPaths(cid);
          try {
            shredAndUnlink(keyPath);
          } catch {}
          try {
            shredAndUnlink(encPath);
          } catch {}
          this._state.clips[cid] = {
            ingestId: cid,
            state: "NUKED",
            reason: rec.pendingReason || "RECONCILED_NUKE",
            receiptHash: rec.pendingReceiptHash ?? null,
            tombstoneChainHash: this._auditLastHash,
            nukedAt: now,
            sizeBytes: Number(rec.sizeBytes || 0),
            subRef: rec.subRef || this._saltedRef(rec.subHash),
          };
          stateChanged = true;
        }
      }
      if (stateChanged) {
        try {
          fsyncDir(this.clipsDir);
        } catch {}
        this._saveState();
      }
    }

    // Reconcile any live clip against revocations recovered from pending_archive_revocations.json
    for (const cid of Object.keys(this._state.clips)) {
      const rec = this._state.clips[cid];
      if (!rec || (rec.state !== "STAGED" && rec.state !== "LEASED")) continue;
      const subRef = rec.subRef || this._saltedRef(rec.subHash);
      const clipIat = Number(rec.tokenIat ?? rec.stagedAt ?? 0);
      const subRevTs = subRef ? this._revokedSubRefAt[subRef] : undefined;
      const clipRevTs = this._revokedClipIdsFromOrders[cid];
      if (
        (subRevTs !== undefined && clipIat <= subRevTs) ||
        clipRevTs !== undefined
      ) {
        try {
          this._nukeClip(rec, { reason: "USER_REVOKED", receiptHash: null });
        } catch {}
      }
    }
  }

  isTokenRevoked(subHash, tokenIat) {
    if (typeof subHash !== "string" || subHash.length === 0) return false;
    if (!isFiniteNumber(Number(tokenIat))) return true;
    const iat = Number(tokenIat);
    const revokedAt = this._state.revokedSubAt[subHash];
    if (revokedAt !== undefined && iat <= Number(revokedAt)) {
      return true;
    }
    const subRef = this._saltedRef(subHash);
    const subRefRevokedAt = subRef ? this._revokedSubRefAt[subRef] : undefined;
    if (subRefRevokedAt !== undefined && iat <= Number(subRefRevokedAt)) {
      return true;
    }
    return false;
  }

  _enqueueArchiveRevocation({ subRef, ingestId, revokedAt }) {
    // W4d: Never silently replace a corrupted order file with an empty array
    const queue = this._loadRevocationOrdersStrict();
    const entry = { subRef, ingestId, revokedAt };
    const existsAlready = queue.some(
      (q) =>
        q &&
        q.subRef === subRef &&
        q.ingestId === ingestId &&
        q.revokedAt === revokedAt,
    );
    if (!existsAlready) {
      queue.push(entry);
      writeAtomic(
        this.revocationsPath,
        Buffer.from(canonicalJson(queue), "utf8"),
        0o600,
      );
    }
    if (ingestId === "*") {
      const prev = this._revokedSubRefAt[subRef];
      this._revokedSubRefAt[subRef] =
        prev !== undefined ? Math.max(prev, Number(revokedAt)) : Number(revokedAt);
    } else if (isValidIngestId(ingestId)) {
      this._revokedClipIdsFromOrders[ingestId] = Number(revokedAt);
    }
  }

  listPendingArchiveRevocations() {
    return this._loadRevocationOrdersStrict();
  }

  _nukeClip(rec, { reason, receiptHash }) {
    const now = this._clock();
    const ingestId = requireValidIngestId(rec.ingestId);
    const subHash = rec.subHash ?? null;
    const subRef = rec.subRef || this._saltedRef(subHash);
    const { encPath, keyPath } = this._clipPaths(ingestId);

    const deleteErrors = [];
    for (const p of [keyPath, encPath]) {
      try {
        shredAndUnlink(p);
      } catch (err) {
        deleteErrors.push(err);
      }
    }
    fsyncDir(this.clipsDir);

    if (deleteErrors.length > 0) {
      throw deleteErrors[0];
    }

    const chainHash = this._appendAudit({
      event: "NUKED",
      reason,
      ingestId,
      subHash,
      sizeBytes: Number(rec.sizeBytes),
      stagedAt: rec.stagedAt ?? null,
      nukedAt: now,
      receiptHash,
    });

    // Retain minimal tombstone only; strip subHash, shredShareSealed, and lease fields
    this._state.clips[ingestId] = {
      ingestId,
      state: "NUKED",
      reason,
      receiptHash: receiptHash ?? null,
      tombstoneChainHash: chainHash,
      nukedAt: now,
      sizeBytes: Number(rec.sizeBytes),
      subRef,
    };
    this._saveState();
    return chainHash;
  }

  recoverOnStartup() {
    const now = this._clock();
    this._checkClockAndNukeOnRollback(now);

    // 1. Finalize any in-flight NUKING records (X1b)
    for (const cid of Object.keys(this._state.clips)) {
      const rec = this._state.clips[cid];
      if (rec.state === "NUKING") {
        try {
          this._nukeClip(rec, {
            reason: String(rec.pendingReason || "RECOVERY_NUKE"),
            receiptHash: rec.pendingReceiptHash ?? null,
          });
        } catch {}
      }
    }

    // 2. Complete any saved revocations interrupted by a crash (X1a)
    for (const [subHash, revTs] of Object.entries(this._state.revokedSubAt)) {
      const subRef = this._saltedRef(subHash);
      if (subRef) {
        try {
          this._enqueueArchiveRevocation({
            subRef,
            ingestId: "*",
            revokedAt: Number(revTs),
          });
        } catch {}
      }
      for (const cid of Object.keys(this._state.clips)) {
        const rec = this._state.clips[cid];
        if (
          (rec.state === "STAGED" ||
            rec.state === "LEASED" ||
            rec.state === "NUKING") &&
          rec.subHash === subHash
        ) {
          const clipIat = Number(rec.tokenIat ?? rec.stagedAt ?? 0);
          if (clipIat <= Number(revTs)) {
            try {
              this._nukeClip(rec, { reason: "USER_REVOKED", receiptHash: null });
            } catch {}
          }
        }
      }
    }

    for (const cid of Object.keys(this._state.revokedClips)) {
      const rec = this._state.clips[cid];
      if (rec && (rec.state === "STAGED" || rec.state === "LEASED")) {
        try {
          this._nukeClip(rec, { reason: "USER_REVOKED", receiptHash: null });
        } catch {}
      }
    }

    // 3. Close any STAGED/LEASED entries whose clip files disappeared (X1b, Q2)
    for (const cid of Object.keys(this._state.clips)) {
      const rec = this._state.clips[cid];
      if (rec.state === "STAGED" || rec.state === "LEASED") {
        const { encPath, keyPath } = this._clipPaths(cid);
        let encOk = false;
        let keyOk = false;
        try {
          encOk = lstatSync(encPath).isFile();
        } catch {}
        try {
          keyOk = lstatSync(keyPath).isFile();
        } catch {}
        if (!encOk || !keyOk) {
          try {
            this._nukeClip(rec, { reason: "MISSING_FILES", receiptHash: null });
          } catch {}
        }
      }
    }

    // 4. Sweep ONLY store-owned regular orphan files in clips/ (F2a, F2c, F2d)
    const activeIds = new Set(
      Object.entries(this._state.clips)
        .filter(([, rec]) => rec.state === "STAGED" || rec.state === "LEASED")
        .map(([cid]) => cid),
    );
    let orphansCleaned = 0;
    for (const name of readdirSync(this.clipsDir).sort()) {
      const full = join(this.clipsDir, name);
      let st;
      try {
        st = lstatSync(full);
      } catch {
        continue;
      }
      if (!st.isFile()) continue;
      if (!STORE_CLIP_FILE_RE.test(name)) continue;
      let isOrphan = false;
      if (name.endsWith(".part")) {
        isOrphan = true;
      } else if (name.endsWith(".enc") || name.endsWith(".key")) {
        const cid = name.slice(0, name.lastIndexOf("."));
        if (!activeIds.has(cid)) isOrphan = true;
      }
      if (isOrphan) {
        try {
          if (shredAndUnlink(full)) {
            this._appendAudit({
              event: "ORPHAN_CLEANED",
              reason: "STARTUP_SWEEP",
              ingestId: name,
              subHash: null,
              sizeBytes: st.size,
              stagedAt: null,
              nukedAt: this._clock(),
              receiptHash: null,
            });
            orphansCleaned++;
          }
        } catch {}
      }
    }

    fsyncDir(this.clipsDir);

    // 5. S6b: Sweep orphaned temporary/retired state & lock files from root folder
    let rootCleaned = false;
    for (const name of readdirSync(this.root).sort()) {
      if (!STORE_ROOT_TEMP_FILE_RE.test(name)) continue;
      const full = join(this.root, name);
      let st;
      try {
        st = lstatSync(full);
      } catch {
        continue;
      }
      if (!st.isFile() || st.isSymbolicLink()) continue;
      try {
        if (shredAndUnlink(full)) {
          orphansCleaned++;
          rootCleaned = true;
        }
      } catch {}
    }
    if (rootCleaned) {
      fsyncDir(this.root);
    }

    const sweepRes = this.sweepExpired();
    return {
      orphansCleaned,
      expiredNuked: sweepRes.expiredNuked,
      leasesReverted: sweepRes.leasesReverted,
    };
  }

  async stageClip(
    mrxrBytes,
    { subHash, tokenIat, consentScope = "rppg_replay_v1" } = {},
  ) {
    if (this._closed) {
      throw new EphemeralStoreError(409, "STORE_CLOSED", "Staging store is closed");
    }
    if (!isFiniteNumber(tokenIat)) {
      throw new InvalidClipError("tokenIat must be a finite timestamp");
    }
    if (typeof subHash !== "string" || subHash.length === 0) {
      throw new InvalidClipError("subHash must be a non-empty string");
    }
    if (typeof consentScope !== "string" || consentScope.length === 0) {
      throw new InvalidClipError("consentScope must be a non-empty string");
    }

    const bytes = asBuffer(mrxrBytes, "mrxrBytes");
    this.sweepExpired();

    // Fast-path revocation check BEFORE expensive validation/encryption
    if (this.isTokenRevoked(subHash, tokenIat)) {
      throw new RevokedError(
        "Upload token issued at or before user consent revocation",
      );
    }

    if (bytes.length > MAX_MRXR_BYTES) {
      throw new InvalidClipError(
        `Payload ${bytes.length} exceeds 16 MiB limit`,
        413,
      );
    }

    const usageBefore = this._activeUsage(subHash);
    if (usageBefore.subCount >= this.maxClipsPerSub) {
      throw new StorageQuotaError(
        "Per-subject staging quota exceeded; refusing upload fail-closed",
      );
    }
    if (
      usageBefore.count >= this.maxStagedClips ||
      usageBefore.totalBytes + bytes.length > this.maxStagedBytes
    ) {
      throw new StorageQuotaError(
        "Staging quota exceeded; refusing upload fail-closed",
      );
    }

    // Q1b: Check available filesystem free space before writing
    try {
      const sfs = statfsSync(this.clipsDir);
      const freeBytes = Number(sfs.bavail) * Number(sfs.bsize);
      if (Number.isFinite(freeBytes) && freeBytes < bytes.length + 4096) {
        throw new StorageQuotaError(
          "Insufficient free disk space for staging clip",
        );
      }
    } catch (err) {
      if (err instanceof StorageQuotaError) throw err;
    }

    // Strict MRXR v1 fail-closed validation in memory (zero plaintext written to disk!)
    let summary;
    try {
      summary = await validateMrxr(bytes);
    } catch (err) {
      if (err instanceof MrxrError) {
        throw new InvalidClipError(
          `Rejected invalid MRXR v1 clip: [${err.code}] ${err.message}`,
          415,
        );
      }
      throw new InvalidClipError(
        `Rejected invalid MRXR v1 clip: ${err.message}`,
        415,
      );
    }

    // P3d: Reject if store was closed while awaiting async MRXR validation
    if (this._closed) {
      throw new EphemeralStoreError(409, "STORE_CLOSED", "Staging store is closed");
    }

    const ingestId = randomBytes(16).toString("hex");
    const { encPath, keyPath } = this._clipPaths(ingestId);
    const pullerShare = randomBytes(32);
    const shredShare = randomBytes(32);
    const dek = deriveSplitDek(pullerShare, shredShare, ingestId);
    const stageTs = this._clock();

    let plaintextSha256;
    let ciphertextSha256;
    let encBytes;
    let shredShareSealed;

    try {
      plaintextSha256 = sha256Hex(bytes);
      encBytes = encryptEnvelopeChunks(dek, ingestId, bytes);
      ciphertextSha256 = sha256Hex(encBytes);
      const keyBytes = wrapDekX25519(
        pullerShare,
        this.pullerX25519Pub,
        ingestId,
      );
      const shredNonce = randomBytes(GCM_NONCE_BYTES);
      const shredCt = aeadSeal(
        this._shredWrapKey,
        shredNonce,
        Buffer.from(`mirrxor/v2/shred|${ingestId}`, "ascii"),
        shredShare,
      );
      shredShareSealed = Buffer.concat([shredNonce, shredCt]).toString("hex");

      writeAtomic(encPath, encBytes, 0o600, { mtimeSec: stageTs });
      writeAtomic(keyPath, keyBytes, 0o600, { mtimeSec: stageTs });
    } catch (err) {
      try {
        shredAndUnlink(encPath);
      } catch {}
      try {
        shredAndUnlink(keyPath);
      } catch {}
      if (err.code === "ENOSPC") {
        throw new StorageQuotaError("Disk full while staging clip");
      }
      if (err instanceof EphemeralStoreError) throw err;
      throw new EphemeralStoreError(
        500,
        "IO_ERROR",
        `Failed writing staged clip: ${err.message}`,
      );
    } finally {
      pullerShare.fill(0);
      shredShare.fill(0);
      dek.fill(0);
    }

    const now = this._clock();
    // P3d + R2: Re-check closed state and revocation atomically right before committing!
    if (this._closed) {
      shredAndUnlink(encPath);
      shredAndUnlink(keyPath);
      fsyncDir(this.clipsDir);
      throw new EphemeralStoreError(409, "STORE_CLOSED", "Staging store is closed");
    }
    if (this.isTokenRevoked(subHash, tokenIat)) {
      shredAndUnlink(encPath);
      shredAndUnlink(keyPath);
      fsyncDir(this.clipsDir);
      throw new RevokedError("Upload revoked before commit");
    }

    const usageAfter = this._activeUsage(subHash);
    if (
      usageAfter.subCount >= this.maxClipsPerSub ||
      usageAfter.count >= this.maxStagedClips ||
      usageAfter.totalBytes + bytes.length > this.maxStagedBytes
    ) {
      shredAndUnlink(encPath);
      shredAndUnlink(keyPath);
      fsyncDir(this.clipsDir);
      throw new StorageQuotaError(
        "Staging quota exceeded; refusing upload fail-closed",
      );
    }

    const expiresAt = now + this.ttlSec;
    const hardExpiresAt = Math.min(now + MAX_TTL_SEC, expiresAt + this.leaseTtlSec);
    const subRef = this._saltedRef(subHash);

    this._state.clips[ingestId] = {
      ingestId,
      state: "STAGED",
      subHash,
      subRef,
      consentScope,
      tokenIat: Number(tokenIat),
      sizeBytes: bytes.length,
      ciphertextBytes: encBytes.length,
      plaintextSha256,
      ciphertextSha256,
      shredShareSealed,
      profile: summary.header.profile,
      frameCount: summary.header.frameCount,
      stagedAt: now,
      expiresAt,
      hardExpiresAt,
      leaseId: null,
      leaseExpiresAt: null,
      leaseAttempts: 0,
      lastLeasedAt: 0,
      reason: null,
      receiptHash: null,
      tombstoneChainHash: null,
      nukedAt: null,
    };
    if (now > Number(this._state.lastClockSeen ?? 0)) {
      this._state.lastClockSeen = now;
    }

    try {
      this._saveState();
      this._appendAudit({
        event: "STAGED",
        reason: null,
        ingestId,
        subHash,
        sizeBytes: bytes.length,
        stagedAt: now,
        nukedAt: null,
        receiptHash: null,
      });
    } catch (err) {
      // X2a/X2b: Roll back in-memory state and staged files cleanly on ENOSPC/IO error
      delete this._state.clips[ingestId];
      try {
        shredAndUnlink(encPath);
        shredAndUnlink(keyPath);
        fsyncDir(this.clipsDir);
      } catch {}
      try {
        this._saveState();
      } catch {}
      if (err.code === "ENOSPC") {
        throw new StorageQuotaError("Disk full while committing clip state");
      }
      throw new EphemeralStoreError(
        500,
        "IO_ERROR",
        `Failed committing clip state: ${err.message}`,
      );
    }

    try {
      this._saveState();
    } catch {}

    return {
      ok: true,
      ingestId,
      state: "STAGED",
      subRef,
      consentScope,
      plaintextSha256,
      ciphertextSha256,
      stagedHour: coarseUtcHour(now),
      expiresAt,
    };
  }

  sweepExpired() {
    const now = this._clock();
    const rb = this._checkClockAndNukeOnRollback(now);
    let expiredNuked = rb.nuked;
    let leasesReverted = 0;
    let deleteFailures = rb.failed;
    let stateDirty = false;

    for (const ingestId of Object.keys(this._state.clips)) {
      const rec = this._state.clips[ingestId];
      const st = rec.state;

      // P5b: Always retry clips stuck in NUKING from an earlier deletion error
      if (st === "NUKING") {
        try {
          this._nukeClip(rec, {
            reason: String(rec.pendingReason || "RECOVERY_NUKE"),
            receiptHash: rec.pendingReceiptHash ?? null,
          });
          expiredNuked++;
        } catch {
          deleteFailures++;
        }
        continue;
      }

      // P8a: Prune old NUKED tombstones after retention window
      if (st === "NUKED") {
        if (
          Number.isFinite(Number(rec.nukedAt)) &&
          now - Number(rec.nukedAt) > TOMBSTONE_RETENTION_SEC
        ) {
          delete this._state.clips[ingestId];
          stateDirty = true;
        }
        continue;
      }

      if (st !== "STAGED" && st !== "LEASED") continue;

      // T3b: Apply tighter configured ttlSec to already-staged clips as well
      const stagedAt = Number(rec.stagedAt);
      const effExpires = Math.min(Number(rec.expiresAt), stagedAt + this.ttlSec);
      const effHardExpires = Math.min(
        Number(rec.hardExpiresAt),
        stagedAt + MAX_TTL_SEC,
        effExpires + this.leaseTtlSec,
      );

      if (st === "STAGED" && now >= effExpires) {
        try {
          this._nukeClip(rec, { reason: "TTL_EXPIRED", receiptHash: null });
          expiredNuked++;
        } catch {
          // F3: Never let one undeletable file block expiry of other clips
          deleteFailures++;
        }
      } else if (st === "LEASED") {
        if (now >= effHardExpires) {
          try {
            this._nukeClip(rec, { reason: "TTL_EXPIRED", receiptHash: null });
            expiredNuked++;
          } catch {
            deleteFailures++;
          }
        } else if (now >= Number(rec.leaseExpiresAt)) {
          if (now >= effExpires) {
            try {
              this._nukeClip(rec, { reason: "TTL_EXPIRED", receiptHash: null });
              expiredNuked++;
            } catch {
              deleteFailures++;
            }
          } else {
            rec.state = "STAGED";
            rec.leaseId = null;
            rec.leaseExpiresAt = null;
            leasesReverted++;
            stateDirty = true;
          }
        }
      }
    }

    // P8b: Prune expired raw subHash revocation entries from state.json
    // (salted zero-PII subRef remains in _revokedSubRefAt & pending_archive_revocations.json)
    for (const [subHash, revTs] of Object.entries(this._state.revokedSubAt)) {
      if (now - Number(revTs) > TOMBSTONE_RETENTION_SEC) {
        delete this._state.revokedSubAt[subHash];
        stateDirty = true;
      }
    }
    for (const [cid, revTs] of Object.entries(this._state.revokedClips)) {
      if (now - Number(revTs) > TOMBSTONE_RETENTION_SEC) {
        delete this._state.revokedClips[cid];
        stateDirty = true;
      }
    }

    // P7c: Persist lastClockSeen at least once a minute so offline rollbacks are caught
    if (
      Number(this._state.lastClockSeen ?? 0) -
        Number(this._lastPersistedClockSeen ?? 0) >=
      60
    ) {
      stateDirty = true;
    }

    this._lastDeleteFailures = deleteFailures;

    if (stateDirty) {
      try {
        this._saveState();
      } catch (err) {
        if (err.code !== "ENOSPC") throw err;
      }
    }
    return { expiredNuked, leasesReverted, deleteFailures };
  }

  isHealthy() {
    if (this._closed || this._lastDeleteFailures > 0) return false;
    const now = this._clock();
    for (const rec of Object.values(this._state.clips)) {
      if (!rec) continue;
      if (rec.state === "NUKING") return false;
      if (rec.state === "STAGED" || rec.state === "LEASED") {
        const stagedAt = Number(rec.stagedAt);
        const effHardExpires = Math.min(
          Number(rec.hardExpiresAt),
          stagedAt + MAX_TTL_SEC,
        );
        if (now >= effHardExpires) return false;
      }
    }
    return true;
  }

  listStaged() {
    this.sweepExpired();
    const rows = [];
    for (const rec of Object.values(this._state.clips)) {
      if (rec.state === "STAGED" || rec.state === "LEASED") {
        rows.push({
          ingestId: rec.ingestId,
          state: rec.state,
          subRef: rec.subRef || this._saltedRef(rec.subHash),
          consentScope: rec.consentScope || "rppg_replay_v1",
          sizeBytes: rec.sizeBytes,
          stagedAt: rec.stagedAt,
          expiresAt: rec.expiresAt,
        });
      }
    }
    rows.sort((a, b) => a.stagedAt - b.stagedAt);
    return rows;
  }

  leaseNext(ingestId = null) {
    if (ingestId !== null && ingestId !== undefined && !isValidIngestId(ingestId)) {
      return null;
    }
    this.sweepExpired();
    const now = this._clock();
    const candidates = Object.values(this._state.clips).filter(
      (rec) =>
        rec.state === "STAGED" &&
        (ingestId === null || ingestId === undefined || rec.ingestId === ingestId),
    );
    if (candidates.length === 0) return null;

    // Q2: Prioritize unattempted clips; push failing clips to the back
    candidates.sort((a, b) => {
      const aAtt = Number(a.leaseAttempts || 0);
      const bAtt = Number(b.leaseAttempts || 0);
      if (aAtt !== bAtt) return aAtt - bAtt;
      const aLast = Number(a.lastLeasedAt || 0);
      const bLast = Number(b.lastLeasedAt || 0);
      if (aLast !== bLast) return aLast - bLast;
      return Number(a.stagedAt) - Number(b.stagedAt);
    });

    const rec = candidates[0];
    const leaseId = randomBytes(16).toString("hex");
    rec.state = "LEASED";
    rec.leaseId = leaseId;
    rec.leaseExpiresAt = now + this.leaseTtlSec;
    rec.leaseAttempts = Number(rec.leaseAttempts || 0) + 1;
    rec.lastLeasedAt = now;
    this._saveState();

    return {
      ingestId: rec.ingestId,
      leaseId,
      subRef: rec.subRef || this._saltedRef(rec.subHash),
      consentScope: rec.consentScope || "rppg_replay_v1",
      ciphertextSha256: rec.ciphertextSha256,
      plaintextSha256: rec.plaintextSha256,
      sizeBytes: rec.sizeBytes,
      stagedAtBucket: coarseUtcHour(rec.stagedAt),
      expiresAt: rec.expiresAt,
      leaseExpiresAt: rec.leaseExpiresAt,
    };
  }

  pullClip(ingestId, leaseId) {
    if (!isValidIngestId(ingestId)) {
      throw new LeaseError("Invalid ingestId", 404);
    }
    this.sweepExpired();
    const rec = this._state.clips[ingestId];
    if (!rec) {
      throw new LeaseError(`Unknown ingestId: ${ingestId}`, 404);
    }
    if (rec.state === "NUKED") {
      throw new GoneError("Clip already nuked", rec.receiptHash ?? null);
    }
    if (
      rec.state !== "LEASED" ||
      typeof leaseId !== "string" ||
      !safeEqualHex(String(rec.leaseId), leaseId)
    ) {
      throw new LeaseError(
        "Clip is not actively leased with this leaseId",
        409,
      );
    }

    const { encPath, keyPath } = this._clipPaths(ingestId);
    let keyBytes;
    let encBytes;
    try {
      keyBytes = readRegularBytes(keyPath);
      encBytes = readRegularBytes(encPath);
    } catch {
      try {
        this._nukeClip(rec, { reason: "MISSING_FILES", receiptHash: null });
      } catch {}
      throw new GoneError("Encrypted clip files missing");
    }

    const meta = {
      ingestId,
      leaseId,
      subRef: rec.subRef || this._saltedRef(rec.subHash),
      consentScope: rec.consentScope || "rppg_replay_v1",
      ciphertextSha256: rec.ciphertextSha256,
      plaintextSha256: rec.plaintextSha256,
    };

    if (typeof rec.shredShareSealed === "string" && rec.shredShareSealed.length > 0) {
      const sealed = Buffer.from(rec.shredShareSealed, "hex");
      const shredShare = aeadOpen(
        this._shredWrapKey,
        sealed.subarray(0, GCM_NONCE_BYTES),
        Buffer.from(`mirrxor/v2/shred|${ingestId}`, "ascii"),
        sealed.subarray(GCM_NONCE_BYTES),
      );
      try {
        meta.shredShareWrapped = wrapDekX25519(
          shredShare,
          this.pullerX25519Pub,
          `${ingestId}|shred`,
        ).toString("hex");
      } finally {
        shredShare.fill(0);
      }
    }

    return { keyBytes, encBytes, meta };
  }

  ackDelete(receipt) {
    const requiredKeys = [
      "v",
      "ingestId",
      "leaseId",
      "ciphertextSha256",
      "plaintextSha256",
      "ackedAt",
      "pullerKeyId",
      "sig",
    ];
    const allowedKeys = new Set(requiredKeys);
    if (
      !receipt ||
      typeof receipt !== "object" ||
      Array.isArray(receipt) ||
      requiredKeys.some((k) => !(k in receipt)) ||
      !Object.keys(receipt).every((k) => allowedKeys.has(k))
    ) {
      throw new ReceiptVerificationError(
        "Missing required receipt fields or unexpected extra fields",
      );
    }
    if (receipt.v !== 2) {
      throw new ReceiptVerificationError(
        `Unsupported receipt version: ${receipt.v}`,
      );
    }
    if (!Number.isSafeInteger(receipt.ackedAt)) {
      throw new ReceiptVerificationError("Receipt ackedAt must be an integer");
    }
    for (const field of [
      "ingestId",
      "leaseId",
      "ciphertextSha256",
      "plaintextSha256",
      "pullerKeyId",
      "sig",
    ]) {
      if (!isAsciiString(receipt[field])) {
        throw new ReceiptVerificationError(
          `Receipt field ${field} must be an ASCII string`,
        );
      }
    }
    const ingestId = receipt.ingestId;
    if (!isValidIngestId(ingestId)) {
      throw new ReceiptVerificationError("Invalid ingestId format in receipt");
    }
    if (!INGEST_ID_RE.test(receipt.leaseId)) {
      throw new ReceiptVerificationError("Invalid leaseId format in receipt");
    }
    if (
      !HEX64_RE.test(receipt.ciphertextSha256) ||
      !HEX64_RE.test(receipt.plaintextSha256)
    ) {
      throw new ReceiptVerificationError("Invalid SHA-256 hex in receipt");
    }

    // K4a: Strict canonical unpadded base64url signature check
    const sigBytes = b64urlDecodeStrict(receipt.sig);
    const msg = canonicalReceiptMessage(receipt);
    if (!ed25519Verify(this.pullerEd25519Pub, msg, sigBytes)) {
      throw new ReceiptVerificationError(
        "Ed25519 receipt signature verification failed",
      );
    }
    if (receipt.pullerKeyId !== this.pullerKeyId) {
      throw new ReceiptVerificationError("Unknown pullerKeyId");
    }

    const receiptHash = computeReceiptHash(receipt);
    let rec = this._state.clips[ingestId];
    if (!rec) {
      throw new ReceiptVerificationError("Unknown ingestId");
    }

    // Crash-safety idempotency
    if (rec.state === "NUKED") {
      if (
        rec.reason === "PULLED_VERIFIED" &&
        rec.receiptHash === receiptHash
      ) {
        return {
          ok: true,
          state: "NUKED",
          receiptHash,
          tombstoneChainHash: rec.tombstoneChainHash,
          idempotent: true,
        };
      }
      throw new GoneError(
        `Clip already nuked (${rec.reason})`,
        rec.receiptHash ?? null,
      );
    }

    if (rec.state === "NUKING") {
      if (
        rec.pendingReason === "PULLED_VERIFIED" &&
        rec.pendingReceiptHash === receiptHash
      ) {
        const chainHash = this._nukeClip(rec, {
          reason: "PULLED_VERIFIED",
          receiptHash,
        });
        return {
          ok: true,
          state: "NUKED",
          receiptHash,
          tombstoneChainHash: chainHash,
          idempotent: false,
        };
      }
      throw new GoneError(`Clip is already being nuked (${rec.pendingReason})`);
    }

    this.sweepExpired();
    rec = this._state.clips[ingestId];
    if (rec.state === "NUKED") {
      throw new GoneError(
        `Clip expired before ack (${rec.reason})`,
        rec.receiptHash ?? null,
      );
    }
    // E5b: Enforce reasonable ackedAt timestamp bounds on active clips
    const nowSec = Math.floor(this._clock());
    if (
      receipt.ackedAt <= 0 ||
      receipt.ackedAt < Math.floor(Number(rec.stagedAt)) - 300 ||
      receipt.ackedAt > nowSec + 300
    ) {
      throw new ReceiptVerificationError("Receipt ackedAt out of allowed bounds");
    }
    if (rec.state !== "LEASED") {
      throw new ReceiptVerificationError(
        `Clip is in state ${rec.state}, not LEASED`,
      );
    }
    if (!safeEqualHex(receipt.leaseId, String(rec.leaseId))) {
      throw new ReceiptVerificationError(
        "Receipt leaseId does not match active lease",
      );
    }
    if (!safeEqualHex(receipt.ciphertextSha256, String(rec.ciphertextSha256))) {
      throw new ReceiptVerificationError("Receipt ciphertextSha256 mismatch");
    }
    if (!safeEqualHex(receipt.plaintextSha256, String(rec.plaintextSha256))) {
      throw new ReceiptVerificationError("Receipt plaintextSha256 mismatch");
    }

    // X1b + P2d/P2e/P2f: Persist durable NUKING intent BEFORE unlinking files,
    // but on ENOSPC proceed to delete clip files first to reclaim disk space!
    rec.state = "NUKING";
    rec.pendingReason = "PULLED_VERIFIED";
    rec.pendingReceiptHash = receiptHash;
    try {
      this._saveState();
    } catch (err) {
      if (err.code !== "ENOSPC") throw err;
    }

    const chainHash = this._nukeClip(rec, {
      reason: "PULLED_VERIFIED",
      receiptHash,
    });
    return {
      ok: true,
      state: "NUKED",
      receiptHash,
      tombstoneChainHash: chainHash,
      idempotent: false,
    };
  }

  revoke({ subHash, revokedAt, ingestId = null } = {}) {
    // R1b: Require explicit finite revocation timestamp
    if (!isFiniteNumber(revokedAt)) {
      throw new ConfigError(
        "revokedAt timestamp is required and must be a finite number",
      );
    }
    if (typeof subHash !== "string" || subHash.length === 0) {
      throw new InvalidClipError("subHash must be a non-empty string");
    }
    if (ingestId !== null && ingestId !== undefined) {
      requireValidIngestId(ingestId);
    }

    const ts = Number(revokedAt);
    const subRef = this._saltedRef(subHash);

    // R4: Verify ownership before revoking or queueing deletion of a specific clip
    if (ingestId !== null && ingestId !== undefined) {
      const target = this._state.clips[ingestId];
      if (!target) {
        throw new LeaseError(`Unknown ingestId: ${ingestId}`, 404);
      }
      const ownerRef = target.subRef || this._saltedRef(target.subHash);
      if (typeof ownerRef !== "string" || !safeEqualHex(ownerRef, subRef)) {
        throw new RevokedError("Cannot revoke clip owned by another subject");
      }
    }

    if (ingestId === null || ingestId === undefined) {
      const prev = this._state.revokedSubAt[subHash];
      this._state.revokedSubAt[subHash] =
        prev !== undefined ? Math.max(ts, Number(prev)) : ts;
      const prevRef = this._revokedSubRefAt[subRef];
      this._revokedSubRefAt[subRef] =
        prevRef !== undefined ? Math.max(ts, prevRef) : ts;
    } else {
      this._state.revokedClips[ingestId] = ts;
      this._revokedClipIdsFromOrders[ingestId] = ts;
    }

    // X1a + R3b + P2d/P2e/P2f: Persist archive revocation & state first when space
    // allows, but on ENOSPC proceed to delete clip files first (freeing space) and retry.
    let deferredEnospc = null;
    let revEnqueued = false;
    let stateSaved = false;
    try {
      this._enqueueArchiveRevocation({
        subRef,
        ingestId: ingestId ?? "*",
        revokedAt: ts,
      });
      revEnqueued = true;
    } catch (err) {
      if (err.code === "ENOSPC") {
        deferredEnospc = err;
      } else {
        throw err;
      }
    }
    try {
      this._saveState();
      stateSaved = true;
    } catch (err) {
      if (err.code === "ENOSPC") {
        deferredEnospc = deferredEnospc || err;
      } else {
        throw err;
      }
    }

    // P5a + P5b: Delete every matching clip (including stuck NUKING); never stop on first failure
    const nukedIngestIds = [];
    const deleteErrors = [];
    for (const cid of Object.keys(this._state.clips)) {
      const rec = this._state.clips[cid];
      if (
        rec.state !== "STAGED" &&
        rec.state !== "LEASED" &&
        rec.state !== "NUKING"
      ) {
        continue;
      }
      if (rec.subHash !== subHash) continue;
      if (ingestId !== null && ingestId !== undefined) {
        if (cid !== ingestId) continue;
      } else {
        const clipIat = isFiniteNumber(rec.tokenIat)
          ? Number(rec.tokenIat)
          : Number(rec.stagedAt || 0);
        if (clipIat > ts) continue;
      }
      try {
        this._nukeClip(rec, { reason: "USER_REVOKED", receiptHash: null });
        nukedIngestIds.push(cid);
      } catch (err) {
        deleteErrors.push(err);
        // Prevent any failed clip from ever being leased again; sweepExpired will retry (P5a/P5b)
        rec.state = "NUKING";
        rec.pendingReason = "USER_REVOKED";
        rec.pendingReceiptHash = null;
        rec.leaseId = null;
        rec.leaseExpiresAt = null;
        try {
          this._saveState();
        } catch {}
      }
    }

    // Retry deferred ENOSPC writes now that clip deletion has freed disk space
    if (deferredEnospc) {
      let retryErr = null;
      if (!revEnqueued) {
        try {
          this._enqueueArchiveRevocation({
            subRef,
            ingestId: ingestId ?? "*",
            revokedAt: ts,
          });
          revEnqueued = true;
        } catch (err) {
          retryErr = retryErr || err;
        }
      }
      if (!stateSaved) {
        try {
          this._saveState();
          stateSaved = true;
        } catch (err) {
          retryErr = retryErr || err;
        }
      }
      deferredEnospc = retryErr;
    }

    if (deleteErrors.length > 0) {
      throw deleteErrors[0];
    }
    if (deferredEnospc) {
      throw deferredEnospc;
    }

    return {
      ok: true,
      nukedCount: nukedIngestIds.length,
      nukedIngestIds,
    };
  }

  getClipState(ingestId) {
    return this._state.clips[ingestId] ?? null;
  }
}

// ---------------------------------------------------------------------------
// OfflinePuller (Holds Private X25519 + Ed25519 Keys; Never Shared With Server)
// ---------------------------------------------------------------------------

export class OfflinePuller {
  constructor(
    archiveDir,
    {
      x25519Priv = null,
      ed25519Seed = null,
      pullerKeyId = "studio-pull-2026q4",
      allowIgnoredOwnership = false,
      requireTimeMachineExclusion = false,
      clock = () => Date.now() / 1000,
    } = {},
  ) {
    this.archiveDir = resolve(String(archiveDir));

    // S7c: Refuse noowners volumes for plain archived clips unless explicitly opted in
    if (!allowIgnoredOwnership && isVolumeIgnoringOwnership(this.archiveDir)) {
      throw new ConfigError(
        "Archive directory resides on a volume mounted with 'noowners' (ownership ignored); " +
          "OS 0700 multi-user isolation is not enforced. Use an ownership-enabled volume or pass " +
          "allowIgnoredOwnership: true explicitly for isolated single-user development.",
      );
    }
    if (
      requireTimeMachineExclusion &&
      !isPathExcludedFromTimeMachine(this.archiveDir)
    ) {
      throw new ConfigError(
        "Archive directory is not excluded from Time Machine backups; run `tmutil addexclusion` first.",
      );
    }

    mkdirSync(this.archiveDir, { recursive: true, mode: 0o700 });
    chmodSync(this.archiveDir, 0o700);

    if (x25519Priv === null) {
      const kp = x25519Keygen();
      this._x25519Priv = kp.priv;
      this.x25519Pub = kp.pub;
    } else {
      this._x25519Priv = Buffer.from(asBuffer(x25519Priv, "x25519Priv"));
      this.x25519Pub = x25519PublicKeyFromPrivate(this._x25519Priv);
    }

    if (ed25519Seed === null) {
      const kp = ed25519Keygen();
      this._ed25519Seed = kp.seed;
      this.ed25519Pub = kp.pub;
    } else {
      this._ed25519Seed = Buffer.from(asBuffer(ed25519Seed, "ed25519Seed"));
      this.ed25519Pub = ed25519PublicKeyFromSeed(this._ed25519Seed);
    }

    this.pullerKeyId = pullerKeyId;
    this._clock = clock;
    this._indexPath = join(this.archiveDir, ARCHIVE_INDEX_NAME);
    this._archiveIndex = new Map();
    this.archivedSubRefs = new Map();
    this._loadArchiveIndex();
  }

  _loadArchiveIndex() {
    if (!existsSync(this._indexPath)) return;
    let parsed;
    try {
      const text = new TextDecoder("utf8", { fatal: true }).decode(
        readRegularBytes(this._indexPath),
      );
      parsed = parseJsonStrict(text, "ARCHIVE_INDEX_CORRUPT");
    } catch (err) {
      throw new EphemeralStoreError(
        500,
        "ARCHIVE_INDEX_CORRUPT",
        `Corrupt archive index: ${err.detail || err.message}`,
      );
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new EphemeralStoreError(
        500,
        "ARCHIVE_INDEX_CORRUPT",
        "archive_index.json must be a JSON object",
      );
    }
    for (const [cid, entry] of Object.entries(parsed)) {
      if (!isValidIngestId(cid) || !entry || typeof entry !== "object") continue;
      if (typeof entry.subRef === "string" && entry.subRef.length > 0) {
        this._archiveIndex.set(cid, {
          subRef: entry.subRef,
          archivedAt: isFiniteNumber(entry.archivedAt) ? entry.archivedAt : 0,
          plaintextSha256:
            typeof entry.plaintextSha256 === "string"
              ? entry.plaintextSha256
              : null,
        });
        this.archivedSubRefs.set(cid, entry.subRef);
      }
    }
  }

  _saveArchiveIndex() {
    const obj = {};
    for (const [cid, entry] of this._archiveIndex) {
      obj[cid] = entry;
    }
    writeAtomic(
      this._indexPath,
      Buffer.from(canonicalJson(obj), "utf8"),
      0o600,
      { shredReplaced: true },
    );
  }

  applyRevocations(orders) {
    if (!Array.isArray(orders) || orders.length === 0) {
      return { deletedCount: 0, deletedIngestIds: [] };
    }
    const toDelete = new Set();
    for (const order of orders) {
      if (!order || typeof order !== "object") continue;
      const { subRef, ingestId, revokedAt } = order;
      if (typeof subRef !== "string" || subRef.length === 0) continue;
      if (ingestId === "*") {
        for (const [cid, entry] of this._archiveIndex) {
          if (
            safeEqualHex(entry.subRef, subRef) &&
            (!isFiniteNumber(revokedAt) ||
              Math.floor(entry.archivedAt) <= Math.ceil(Number(revokedAt)))
          ) {
            toDelete.add(cid);
          }
        }
      } else if (isValidIngestId(ingestId)) {
        const entry = this._archiveIndex.get(ingestId);
        if (entry && safeEqualHex(entry.subRef, subRef)) {
          toDelete.add(ingestId);
        }
      }
    }

    const deletedIngestIds = [];
    for (const cid of toDelete) {
      const clipPath = join(this.archiveDir, `${cid}.mrxr`);
      shredAndUnlink(clipPath);
      this._archiveIndex.delete(cid);
      this.archivedSubRefs.delete(cid);
      deletedIngestIds.push(cid);
    }
    if (deletedIngestIds.length > 0) {
      this._saveArchiveIndex();
      fsyncDir(this.archiveDir);
    }
    return {
      deletedCount: deletedIngestIds.length,
      deletedIngestIds,
    };
  }

  signControlHeaders({ method, path, body = Buffer.alloc(0), nonce }) {
    return signControlRequest({
      ed25519Seed: this._ed25519Seed,
      pullerKeyId: this.pullerKeyId,
      method,
      path,
      body,
      ts: Math.floor(this._clock()),
      nonce,
    });
  }

  buildSignedReceipt({
    ingestId,
    leaseId,
    ciphertextSha256,
    plaintextSha256,
    ackedAt = null,
  }) {
    const receipt = {
      v: 2,
      ingestId,
      leaseId,
      ciphertextSha256,
      plaintextSha256,
      ackedAt: ackedAt === null ? Math.floor(this._clock()) : Math.trunc(ackedAt),
      pullerKeyId: this.pullerKeyId,
    };
    const sig = ed25519Sign(this._ed25519Seed, canonicalReceiptMessage(receipt));
    receipt.sig = b64urlEncode(sig);
    return receipt;
  }

  async decryptAndVerify({
    ingestId,
    keyBytes,
    encBytes,
    expectedCiphertextSha256,
    expectedPlaintextSha256,
    shredShareWrapped = null,
  }) {
    const cid = requireValidIngestId(ingestId);
    const encBuf = asBuffer(encBytes, "encBytes");
    const actualCtHash = sha256Hex(encBuf);
    if (!safeEqualHex(actualCtHash, expectedCiphertextSha256)) {
      throw new CryptoError("Downloaded ciphertext SHA-256 mismatch");
    }

    const pullerShare = unwrapDekX25519(keyBytes, this._x25519Priv, cid);
    let shredShare = null;
    let dek = null;
    try {
      // E4: Second key share is mandatory; refuse 1-share clips fail-closed
      if (
        typeof shredShareWrapped !== "string" ||
        shredShareWrapped.length === 0 ||
        !/^[0-9a-f]+$/.test(shredShareWrapped) ||
        shredShareWrapped.length % 2 !== 0
      ) {
        throw new CryptoError("Missing or malformed split-key shredShareWrapped");
      }
      shredShare = unwrapDekX25519(
        Buffer.from(shredShareWrapped, "hex"),
        this._x25519Priv,
        `${cid}|shred`,
      );
      dek = deriveSplitDek(pullerShare, shredShare, cid);

      const plaintext = decryptEnvelopeChunks(dek, cid, encBuf);
      const actualPtHash = sha256Hex(plaintext);
      if (!safeEqualHex(actualPtHash, expectedPlaintextSha256)) {
        throw new CryptoError("Decrypted plaintext SHA-256 mismatch");
      }
      // Full MRXR v1 decode verification prior to acknowledging delete
      await decodeMrxr(plaintext);
      return plaintext;
    } finally {
      pullerShare.fill(0);
      if (shredShare) shredShare.fill(0);
      if (dek) dek.fill(0);
    }
  }

  async pullAndAck(store, ingestId = null) {
    // W4a: Carry out all pending archive revocation orders at every pull cycle
    if (typeof store.listPendingArchiveRevocations === "function") {
      try {
        this.applyRevocations(store.listPendingArchiveRevocations());
      } catch (err) {
        if (!(err instanceof EphemeralStoreError && err.code === "REVOCATIONS_CORRUPT")) {
          throw err;
        }
      }
    }

    const lease = store.leaseNext(ingestId);
    if (!lease) return null;
    // F1c: Reject any receiver-supplied ID that is not strictly 32 lowercase hex chars
    const cid = requireValidIngestId(lease.ingestId);
    const { keyBytes, encBytes, meta } = store.pullClip(cid, lease.leaseId);
    const plaintext = await this.decryptAndVerify({
      ingestId: cid,
      keyBytes,
      encBytes,
      expectedCiphertextSha256: lease.ciphertextSha256,
      expectedPlaintextSha256: lease.plaintextSha256,
      shredShareWrapped:
        meta && typeof meta.shredShareWrapped === "string"
          ? meta.shredShareWrapped
          : null,
    });

    const subRef = lease.subRef || (meta ? meta.subRef : null);
    const outPath = join(this.archiveDir, `${cid}.mrxr`);

    // W4c + F1d: If outPath already exists, accept ONLY if it is a regular file with
    // the exact expected plaintext SHA-256 (retry after lost receipt); refuse any other file!
    let alreadyArchived = false;
    let existingStat = null;
    try {
      existingStat = lstatSync(outPath);
    } catch (err) {
      if (err.code !== "ENOENT") throw err;
    }
    if (existingStat !== null) {
      if (existingStat.isSymbolicLink() || !existingStat.isFile()) {
        throw new InvalidClipError(
          `Refusing to overwrite existing archive file: ${basename(outPath)}`,
          409,
        );
      }
      const existingBytes = readRegularBytes(outPath);
      if (!safeEqualHex(sha256Hex(existingBytes), lease.plaintextSha256)) {
        throw new InvalidClipError(
          `Refusing to overwrite existing archive file: ${basename(outPath)}`,
          409,
        );
      }
      alreadyArchived = true;
    }

    // W4b: Persist clip -> subRef ownership index BEFORE writing the plain clip
    if (typeof subRef === "string" && subRef.length > 0) {
      if (!this._archiveIndex.has(cid)) {
        this._archiveIndex.set(cid, {
          subRef,
          archivedAt: Math.floor(this._clock()),
          plaintextSha256: lease.plaintextSha256,
        });
        this.archivedSubRefs.set(cid, subRef);
        this._saveArchiveIndex();
      }
    }

    if (!alreadyArchived) {
      // F1d: Never overwrite an existing archived clip
      writeExclusive(outPath, plaintext, 0o600);
    }

    const receipt = this.buildSignedReceipt({
      ingestId: cid,
      leaseId: lease.leaseId,
      ciphertextSha256: lease.ciphertextSha256,
      plaintextSha256: lease.plaintextSha256,
    });
    let ack;
    try {
      ack = store.ackDelete(receipt);
    } catch (err) {
      if (err instanceof GoneError) {
        // R3a: Clip was revoked or expired while held by puller -> delete archived copy immediately
        shredAndUnlink(outPath);
        fsyncDir(this.archiveDir);
        this._archiveIndex.delete(cid);
        this.archivedSubRefs.delete(cid);
        this._saveArchiveIndex();
      }
      throw err;
    }
    return {
      ingestId: cid,
      archivePath: outPath,
      subRef,
      receipt,
      ack,
    };
  }
}
