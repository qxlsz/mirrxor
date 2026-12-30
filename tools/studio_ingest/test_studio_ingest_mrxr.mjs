/**
 * Comprehensive single-threaded unit, HTTP loopback dual-listener integration,
 * and adversarial security test suite for tools/studio_ingest/.
 *
 * Run single-threaded with external TMPDIR:
 *   OMP_NUM_THREADS=1 UV_THREADPOOL_SIZE=1 \
 *     node --single-threaded --test --test-isolation=none --test-concurrency=1 \
 *     tools/studio_ingest/test_studio_ingest_mrxr.mjs
 */

import assert from "node:assert/strict";
import { createHash, randomBytes } from "node:crypto";
import {
  appendFileSync,
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { request as httpRequest } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { createDeflateRaw } from "node:zlib";
import { sign as signBearer } from "../../webapp/lib/signed.mjs";
import {
  issueStudioRevokeToken,
  propagateStudioRevocation,
  studioRevokeURL,
} from "../../webapp/lib/studio_revoke.mjs";
import * as mrxr from "./mrxr.mjs";
import {
  ConfigError,
  CryptoError,
  decryptEnvelopeChunks,
  EphemeralStagingStore,
  EphemeralStoreError,
  encryptEnvelopeChunks,
  GoneError,
  InvalidClipError,
  isPathExcludedFromTimeMachine,
  isVolumeIgnoringOwnership,
  LeaseError,
  MAX_TTL_SEC,
  OfflinePuller,
  parseJsonStrict,
  ReceiptVerificationError,
  RevokedError,
  shredAndUnlink,
  StorageQuotaError,
  verifyAuditLog,
} from "./ephemeral_store.mjs";
import {
  controlServer,
  createStudioIngest,
  receiver,
  validateBindAddress,
} from "./server.mjs";

const MIB = 1024 * 1024;
const VALID_RECTS = [
  [29163, 17039, 7209, 5570],
  [25100, 32440, 4915, 6881],
  [35520, 32440, 4915, 6881],
  [5243, 6554, 5243, 13107],
];
const FULL_FACE_RECTS = Array(4).fill([0, 0, 65535, 65535]);
const ORIGIN = "https://mirrxor.com";
const SHARED_SECRET = "s".repeat(48);

function makeTmpDir(t, prefix = "mrxr-test-") {
  const base = process.env.TMPDIR || tmpdir();
  mkdirSync(base, { recursive: true });
  const dir = mkdtempSync(join(base, prefix));
  chmodSync(dir, 0o700);
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function makeTelemetry(frames, rects = VALID_RECTS) {
  return Array.from({ length: frames }, (_, i) => ({
    ptsUs: Math.round((i * 1e6) / 30),
    roiRectsNorm: rects,
    skinFracMilli: [950, 940, 960],
    clipFracMilli: 2,
    motionPxDeci: 3,
    aeStepFlag: 0,
    awbStepFlag: 0,
  }));
}

async function makeClip({ frames = 2, profile = 2, rects = VALID_RECTS, seed = 7 } = {}) {
  const size = frames * mrxr.PROFILES[profile].bytesPerFrame;
  const pixels = Uint8Array.from({ length: size }, (_, i) => (i * 31 + seed) & 0xff);
  const clip = await mrxr.encodeMrxr({
    profile,
    telemetry: makeTelemetry(frames, rects),
    pixels,
  });
  return { clip: Buffer.from(clip), pixels };
}

function wrapSingleChunk(payload, frames = 60) {
  const file = Buffer.alloc(40 + payload.length);
  file.set(mrxr.MRXR_MAGIC);
  file.set([1, 1, 1, 60], 4);
  file.writeUInt32LE(frames, 8);
  file.writeUInt32LE(30000, 12);
  file.writeUInt32LE(1, 16);
  file.writeUInt32LE(mrxr.crc32(file, 0, 20), 20);
  file.writeUInt16LE(frames, 28);
  file.writeUInt32LE(payload.length, 32);
  file.set(payload, 40);
  return file;
}

function withDeflateTail(clip, tail, totalLen = clip.length + tail.length) {
  const file = Buffer.alloc(totalLen, 0x5a);
  file.set(clip);
  file.set(tail, clip.length);
  file.writeUInt32LE(file.readUInt32LE(32) + totalLen - clip.length, 32);
  return file;
}

function makeSubHash(label = "user-a") {
  return createHash("sha256").update(label).digest("base64url");
}

function makeStoreFixture(t, opts = {}) {
  const baseDir = makeTmpDir(t, "mrxr-store-");
  const stageDir = join(baseDir, "stage");
  const archiveDir = join(baseDir, "archive");
  let nowSec = opts.startSec ?? 1_767_000_000;
  const clock = () => nowSec;
  const advance = (sec) => {
    nowSec += sec;
    return nowSec;
  };
  const setClock = (sec) => {
    nowSec = sec;
  };
  const auditSalt = opts.auditSalt ?? randomBytes(32);
  const puller = new OfflinePuller(archiveDir, {
    pullerKeyId: opts.pullerKeyId ?? "studio-pull-2026q4",
    allowIgnoredOwnership: opts.allowIgnoredOwnership ?? true,
    clock,
  });
  const store = new EphemeralStagingStore(stageDir, {
    pullerX25519Pub: puller.x25519Pub,
    pullerEd25519Pub: puller.ed25519Pub,
    pullerKeyId: puller.pullerKeyId,
    auditSalt,
    allowIgnoredOwnership: opts.allowIgnoredOwnership ?? true,
    clock,
    ...opts.storeOpts,
  });
  t.after(() => store.close());
  return { baseDir, stageDir, archiveDir, auditSalt, puller, store, clock, advance, setClock };
}

function unixRequest(socketPath, { method = "GET", path = "/", headers = {}, body = null }) {
  return new Promise((resolve, reject) => {
    const req = httpRequest(
      { socketPath, method, path, headers },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          const text = Buffer.concat(chunks).toString("utf8");
          let json = null;
          try {
            json = JSON.parse(text);
          } catch {}
          resolve({ status: res.statusCode, text, json });
        });
      },
    );
    req.on("error", reject);
    if (body) req.write(body);
    req.end();
  });
}

// ===========================================================================
// 1. MRXR v1 Codec Parity & Adversarial Audit Gates (b44dae3 parity)
// ===========================================================================

test("codec: lossless round-trip for Profile A and Profile B", async () => {
  for (const profile of [1, 2]) {
    const { clip, pixels } = await makeClip({ frames: 5, profile, seed: profile * 13 });
    const summary = await mrxr.validateMrxr(clip);
    assert.equal(summary.header.profile, profile);
    assert.equal(summary.header.frameCount, 5);
    const decoded = await mrxr.decodeMrxr(clip);
    assert.deepEqual(Buffer.from(decoded.pixels), Buffer.from(pixels));
    assert.equal(decoded.telemetry.length, 5);
  }
});

test("codec C1: 256 MiB zip-bomb stopped early on both Node zlib and Web Stream paths", async () => {
  const packer = createDeflateRaw({ level: 9 });
  const zeros = Buffer.alloc(MIB);
  const parts = [];
  packer.on("data", (part) => parts.push(part));
  for (let i = 0; i < 256; i++) {
    if (!packer.write(zeros)) await new Promise((r) => packer.once("drain", r));
  }
  await new Promise((done) => packer.end(done));
  const bomb = wrapSingleChunk(Buffer.concat(parts));
  assert.ok((256 * MIB) / bomb.length > 1000);

  const rssMiB = () => process.resourceUsage().maxRSS / 1024;
  const before = rssMiB();
  await assert.rejects(() => mrxr.validateMrxr(bomb), (e) => e instanceof mrxr.MrxrError && e.code === "DECOMPRESSION_BOMB");
  await assert.rejects(
    () => mrxr.inflateRawBounded(bomb.subarray(40), 60 * 13872, null, { useWebStream: true }),
    (e) => e instanceof mrxr.MrxrError && e.code === "DECOMPRESSION_BOMB",
  );
  assert.ok(rssMiB() - before < 32, `RSS grew by ${rssMiB() - before} MiB`);
});

test("codec C4: trailing foreign bytes after deflate EOF rejected on small and 16 MiB payloads", async () => {
  const { clip } = await makeClip({ frames: 1, profile: 2 });
  const foreign = Buffer.from("....ftypisom....moov....user@example.com");
  const smallTail = withDeflateTail(clip, foreign);
  const maxTail = withDeflateTail(clip, foreign, mrxr.MAX_MRXR_BYTES);

  await assert.rejects(
    () => mrxr.validateMrxr(smallTail),
    (e) => e instanceof mrxr.MrxrError && e.code === "CORRUPT_DEFLATE",
  );
  await assert.rejects(
    () => mrxr.validateMrxr(maxTail),
    (e) => e instanceof mrxr.MrxrError && e.code === "CORRUPT_DEFLATE",
  );
});

test("codec C8a/C8b: ROI hygiene rejects malformed and full-face/periocular rects on encode & validate", async () => {
  assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: VALID_RECTS }).ok, true);
  assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: FULL_FACE_RECTS }).ok, false);
  for (const bad of [[[], [], [], []], Array(4).fill([NaN, NaN, NaN, NaN]), Array(4).fill(["a", "b", "c", "d"])]) {
    assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: bad }).ok, false);
  }
  await assert.rejects(
    () => makeClip({ frames: 1, profile: 2, rects: FULL_FACE_RECTS }),
    (e) => e instanceof mrxr.MrxrError && e.code === "INVALID_ROI_RECTS",
  );
});

test("codec bounds: rejects bad magic, bad version, reserved flags, bad CRC, truncation, trailing file bytes", async () => {
  const { clip } = await makeClip({ frames: 2, profile: 2 });

  const badMagic = Buffer.from(clip);
  badMagic[0] = 0x58;
  await assert.rejects(() => mrxr.validateMrxr(badMagic), (e) => e.code === "BAD_MAGIC");

  const badVer = Buffer.from(clip);
  badVer[4] = 2;
  await assert.rejects(() => mrxr.validateMrxr(badVer), (e) => e.code === "UNSUPPORTED_VERSION");

  const badFlags = Buffer.from(clip);
  badFlags[6] = 0x11;
  badFlags.writeUInt32LE(mrxr.crc32(badFlags, 0, 20), 20);
  await assert.rejects(() => mrxr.validateMrxr(badFlags), (e) => e.code === "INVALID_FLAGS");

  const badCrc = Buffer.from(clip);
  badCrc[20] ^= 0xff;
  await assert.rejects(() => mrxr.validateMrxr(badCrc), (e) => e.code === "BAD_HEADER_CRC");

  await assert.rejects(() => mrxr.validateMrxr(clip.subarray(0, 12)), (e) => e.code === "TRUNCATED_HEADER");
  await assert.rejects(() => mrxr.validateMrxr(clip.subarray(0, clip.length - 3)), (e) => e.code === "TRUNCATED_CHUNK_PAYLOAD");
  await assert.rejects(() => mrxr.validateMrxr(Buffer.concat([clip, Buffer.from([0x00])])), (e) => e.code === "TRAILING_BYTES");
});

// ===========================================================================
// 2. Ephemeral Store Crypto, Split-Key Auto-Nuke & Adversarial Defenses
// ===========================================================================

test("store G5 & K5b: full lifecycle, zero plaintext on disk, split-key crypto-shredding, idempotent ack", async (t) => {
  const { stageDir, puller, store, clock } = makeStoreFixture(t);
  const { clip } = await makeClip({ frames: 3, profile: 2, seed: 41 });
  const sub = makeSubHash("alice@example.com");

  const staged = await store.stageClip(clip, { subHash: sub, tokenIat: clock() });
  assert.equal(staged.state, "STAGED");

  // Verify 0700 dirs, 0600 files, and zero plaintext on disk
  const encPath = join(stageDir, "clips", `${staged.ingestId}.enc`);
  const keyPath = join(stageDir, "clips", `${staged.ingestId}.key`);
  assert.equal(statSync(stageDir).mode & 0o777, 0o700);
  assert.equal(statSync(join(stageDir, "clips")).mode & 0o777, 0o700);
  assert.equal(statSync(encPath).mode & 0o777, 0o600);
  assert.equal(statSync(keyPath).mode & 0o777, 0o600);

  const savedEnc = readFileSync(encPath);
  const savedKey = readFileSync(keyPath);
  assert.equal(savedEnc.includes(Buffer.from("MRXR")), false);
  assert.equal(readFileSync(join(stageDir, "state.json")).includes(Buffer.from("MRXR")), false);

  // Pull, decrypt, verify, archive, and ack-delete
  const pulled = await puller.pullAndAck(store);
  assert.ok(pulled);
  assert.equal(pulled.ingestId, staged.ingestId);
  assert.equal(pulled.ack.state, "NUKED");
  assert.equal(pulled.ack.idempotent, false);

  // Archived plaintext matches bit-for-bit and is 0600
  assert.equal(statSync(pulled.archivePath).mode & 0o777, 0o600);
  assert.deepEqual(readFileSync(pulled.archivePath), clip);

  // Staging files are completely gone and shredShare is wiped from state.json
  assert.equal(existsSync(encPath), false);
  assert.equal(existsSync(keyPath), false);
  assert.deepEqual(readdirSync(join(stageDir, "clips")), []);
  assert.equal(store.getClipState(staged.ingestId).shredShareSealed, undefined);

  // K5b: Saved .enc + .key alone cannot be decrypted without the shredded share!
  await assert.rejects(
    () =>
      puller.decryptAndVerify({
        ingestId: staged.ingestId,
        keyBytes: savedKey,
        encBytes: savedEnc,
        expectedCiphertextSha256: staged.ciphertextSha256,
        expectedPlaintextSha256: staged.plaintextSha256,
        shredShareWrapped: null,
      }),
    CryptoError,
  );

  // Idempotent post-nuke retry returns 200-equivalent with identical receiptHash
  const retry = store.ackDelete(pulled.receipt);
  assert.equal(retry.ok, true);
  assert.equal(retry.idempotent, true);
  assert.equal(retry.receiptHash, pulled.ack.receiptHash);

  // Zero-PII audit verification passes with forbidden tokens check
  const audit = store.verifyAudit({
    now: clock(),
    forbiddenRawTokens: [sub, staged.ingestId, "alice@example.com"],
  });
  assert.equal(audit.ok, true);
  assert.equal(audit.openStaged, 0);
  assert.equal(audit.nukedCount, 1);
});

test("store K4a/K4b/K4c: rejects small-order Ed25519 keys, low-order X25519 keys, non-canonical sigs, forged/replayed receipts", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-keys-");
  const salt = randomBytes(32);
  const puller = new OfflinePuller(join(baseDir, "arch"), { allowIgnoredOwnership: true });

  // K4b: Small-order Ed25519 identity point (0x01 || 0x00*31)
  const edIdentity = Buffer.concat([Buffer.from([1]), Buffer.alloc(31)]);
  assert.throws(
    () =>
      new EphemeralStagingStore(join(baseDir, "s1"), {
        pullerX25519Pub: puller.x25519Pub,
        pullerEd25519Pub: edIdentity,
        auditSalt: salt,
        allowIgnoredOwnership: true,
      }),
    ConfigError,
  );

  // K4b: Low-order X25519 all-zero key
  assert.throws(
    () =>
      new EphemeralStagingStore(join(baseDir, "s2"), {
        pullerX25519Pub: Buffer.alloc(32),
        pullerEd25519Pub: puller.ed25519Pub,
        auditSalt: salt,
        allowIgnoredOwnership: true,
      }),
    ConfigError,
  );

  // Receipt forgery, replay, non-canonical base64url, bad field types
  const { store, puller: p, clock } = makeStoreFixture(t);
  const { clip } = await makeClip({ frames: 1, profile: 2 });
  const staged = await store.stageClip(clip, { subHash: makeSubHash("u1"), tokenIat: clock() });
  const lease = store.leaseNext();
  const validReceipt = p.buildSignedReceipt({
    ingestId: lease.ingestId,
    leaseId: lease.leaseId,
    ciphertextSha256: lease.ciphertextSha256,
    plaintextSha256: lease.plaintextSha256,
  });

  // Non-canonical padded base64url (K4a)
  assert.throws(() => store.ackDelete({ ...validReceipt, sig: validReceipt.sig + "=" }), ReceiptVerificationError);
  // Malformed types (K4c)
  assert.throws(() => store.ackDelete({ ...validReceipt, v: true }), ReceiptVerificationError);
  assert.throws(() => store.ackDelete({ ...validReceipt, ackedAt: "123" }), ReceiptVerificationError);
  assert.throws(() => store.ackDelete({ ...validReceipt, pullerKeyId: "bad\u00e9" }), ReceiptVerificationError);
  // Wrong signer
  const rogue = new OfflinePuller(join(baseDir, "rogue"), { allowIgnoredOwnership: true });
  const forged = rogue.buildSignedReceipt({
    ingestId: lease.ingestId,
    leaseId: lease.leaseId,
    ciphertextSha256: lease.ciphertextSha256,
    plaintextSha256: lease.plaintextSha256,
  });
  assert.throws(() => store.ackDelete(forged), ReceiptVerificationError);
  // Wrong leaseId
  const wrongLease = p.buildSignedReceipt({
    ingestId: lease.ingestId,
    leaseId: "0".repeat(32),
    ciphertextSha256: lease.ciphertextSha256,
    plaintextSha256: lease.plaintextSha256,
  });
  assert.throws(() => store.ackDelete(wrongLease), ReceiptVerificationError);
  // Wrong ciphertext hash
  const wrongHash = p.buildSignedReceipt({
    ingestId: lease.ingestId,
    leaseId: lease.leaseId,
    ciphertextSha256: "a".repeat(64),
    plaintextSha256: lease.plaintextSha256,
  });
  assert.throws(() => store.ackDelete(wrongHash), ReceiptVerificationError);

  // Clip MUST still be leased and intact after all failed attempts
  assert.equal(store.getClipState(staged.ingestId).state, "LEASED");
  assert.equal(store.ackDelete(validReceipt).state, "NUKED");
});

test("store T2/T3a/T3b/T4 & Q2: TTL bounds, expiry auto-nuke, clock rollback fail-closed, FIFO rotation", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-ttl-");
  const puller = new OfflinePuller(join(baseDir, "arch"), { allowIgnoredOwnership: true });
  const salt = randomBytes(32);

  // T2: NaN, 0, negative, and > 72 h rejected fail-closed
  for (const badTtl of [NaN, Infinity, 0, -10, MAX_TTL_SEC + 1]) {
    assert.throws(
      () =>
        new EphemeralStagingStore(join(baseDir, `bad-${String(badTtl)}`), {
          pullerX25519Pub: puller.x25519Pub,
          pullerEd25519Pub: puller.ed25519Pub,
          auditSalt: salt,
          ttlSec: badTtl,
          allowIgnoredOwnership: true,
        }),
      ConfigError,
    );
  }

  // Lease timeout reverts to STAGED and moves clip behind unattempted clip (Q2)
  const fx = makeStoreFixture(t, { storeOpts: { ttlSec: 3600, leaseTtlSec: 60 } });
  const { clip } = await makeClip({ frames: 1, profile: 2 });
  const c1 = await fx.store.stageClip(clip, { subHash: makeSubHash("u1"), tokenIat: fx.clock() });
  fx.advance(5);
  const c2 = await fx.store.stageClip(clip, { subHash: makeSubHash("u2"), tokenIat: fx.clock() });

  const l1 = fx.store.leaseNext();
  assert.equal(l1.ingestId, c1.ingestId);
  fx.advance(61); // l1 expires
  const l2 = fx.store.leaseNext();
  assert.equal(l2.ingestId, c2.ingestId, "unattempted c2 should lease before failed c1");

  // TTL expiry auto-nukes remaining clips
  fx.advance(3600);
  const sweep = fx.store.sweepExpired();
  assert.equal(sweep.expiredNuked, 2);
  assert.deepEqual(readdirSync(join(fx.stageDir, "clips")), []);
  assert.equal(fx.store.getClipState(c1.ingestId).reason, "TTL_EXPIRED");
  assert.equal(fx.store.getClipState(c2.ingestId).reason, "TTL_EXPIRED");

  // T3a: Clock rollback > 5s nukes all live clips fail-closed
  const c3 = await fx.store.stageClip(clip, { subHash: makeSubHash("u3"), tokenIat: fx.clock() });
  fx.setClock(fx.clock() - 30);
  const rb = fx.store.sweepExpired();
  assert.equal(rb.expiredNuked, 1);
  assert.equal(fx.store.getClipState(c3.ingestId).reason, "CLOCK_ROLLBACK");
  assert.deepEqual(readdirSync(join(fx.stageDir, "clips")), []);
});

test("store R1b/R2/R3a/R3b/R4: revocation durability, 410 archive rollback, cross-subject refusal, salted revocations", async (t) => {
  const { stageDir, puller, store, clock, advance } = makeStoreFixture(t);
  const { clip } = await makeClip({ frames: 1, profile: 2 });
  const subA = makeSubHash("alice");
  const subB = makeSubHash("bob");

  // R1b: Missing revokedAt rejected
  assert.throws(() => store.revoke({ subHash: subA }), ConfigError);

  const cA = await store.stageClip(clip, { subHash: subA, tokenIat: clock() });
  const cB = await store.stageClip(clip, { subHash: subB, tokenIat: clock() });

  // R4: Subject B cannot revoke Subject A's clip
  assert.throws(
    () => store.revoke({ subHash: subB, revokedAt: clock(), ingestId: cA.ingestId }),
    RevokedError,
  );
  assert.equal(store.getClipState(cA.ingestId).state, "STAGED");

  // R3a: Puller leases & decrypts cA; revoke arrives before ackDelete -> 410 -> puller deletes archived file!
  const leaseA = store.leaseNext(cA.ingestId);
  const pulledRaw = store.pullClip(cA.ingestId, leaseA.leaseId);
  assert.ok(pulledRaw.encBytes.length > 0);
  // Simulate pullAndAck encountering revocation right before ack:
  // First release via lease expiry, then hook store.ackDelete to revoke mid-flight.
  advance(125);
  store.sweepExpired();
  const origAck = store.ackDelete.bind(store);
  store.ackDelete = (receipt) => {
    store.revoke({ subHash: subA, revokedAt: clock() });
    return origAck(receipt);
  };
  await assert.rejects(() => puller.pullAndAck(store, cA.ingestId), GoneError);
  store.ackDelete = origAck;
  assert.equal(existsSync(join(puller.archiveDir, `${cA.ingestId}.mrxr`)), false);
  assert.equal(existsSync(join(stageDir, "clips", `${cA.ingestId}.enc`)), false);

  // R3b: pending_archive_revocations.json contains salted subRef, NEVER raw subHash
  const revRaw = readFileSync(join(stageDir, "pending_archive_revocations.json"), "utf8");
  assert.equal(revRaw.includes(subA), false);
  assert.ok(JSON.parse(revRaw).some((e) => typeof e.subRef === "string" && e.subRef.length === 32));

  // Old token (iat <= revokedAt) refused with 403 RevokedError
  await assert.rejects(
    () => store.stageClip(clip, { subHash: subA, tokenIat: clock() }),
    RevokedError,
  );
  // Subject B's clip unaffected
  assert.equal(store.getClipState(cB.ingestId).state, "STAGED");
});

test("store F1/F2/X3/X4/K2/L1/N1: symlink refusal, path traversal, lock, state MAC, audit tamper, noowners", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-fs-");
  const puller = new OfflinePuller(join(baseDir, "arch"), { allowIgnoredOwnership: true });
  const salt = randomBytes(32);

  // N1 + S7c: On macOS /Volumes/bujji1 (noowners), default allowIgnoredOwnership=false refuses both store and puller
  if (isVolumeIgnoringOwnership(baseDir)) {
    assert.throws(
      () =>
        new EphemeralStagingStore(join(baseDir, "noowners-check"), {
          pullerX25519Pub: puller.x25519Pub,
          pullerEd25519Pub: puller.ed25519Pub,
          auditSalt: salt,
        }),
      ConfigError,
    );
    assert.throws(
      () => new OfflinePuller(join(baseDir, "noowners-arch-check")),
      ConfigError,
    );
  }

  // F2c: Symlinked root or clips/ refused
  const realTarget = join(baseDir, "real-target");
  mkdirSync(realTarget, { mode: 0o700 });
  const symRoot = join(baseDir, "sym-root");
  symlinkSync(realTarget, symRoot);
  assert.throws(
    () =>
      new EphemeralStagingStore(symRoot, {
        pullerX25519Pub: puller.x25519Pub,
        pullerEd25519Pub: puller.ed25519Pub,
        auditSalt: salt,
        allowIgnoredOwnership: true,
      }),
    ConfigError,
  );

  // F2d: Pre-existing non-empty clips/ without .mrxr_store marker refused
  const foreignRoot = join(baseDir, "foreign-root");
  mkdirSync(join(foreignRoot, "clips"), { recursive: true, mode: 0o700 });
  writeFileSync(join(foreignRoot, "clips", "precious.txt"), "do-not-delete");
  assert.throws(
    () =>
      new EphemeralStagingStore(foreignRoot, {
        pullerX25519Pub: puller.x25519Pub,
        pullerEd25519Pub: puller.ed25519Pub,
        auditSalt: salt,
        allowIgnoredOwnership: true,
      }),
    ConfigError,
  );
  assert.equal(readFileSync(join(foreignRoot, "clips", "precious.txt"), "utf8"), "do-not-delete");

  // F2a: shredAndUnlink never follows or writes through symlinks
  const victim = join(baseDir, "victim.txt");
  writeFileSync(victim, "secret-data");
  const symClip = join(baseDir, "link.enc");
  symlinkSync(victim, symClip);
  assert.equal(shredAndUnlink(symClip), false);
  assert.equal(readFileSync(victim, "utf8"), "secret-data");

  // X4: Concurrent second store on same directory refused with 409 STORE_LOCKED
  const fx = makeStoreFixture(t);
  assert.throws(
    () =>
      new EphemeralStagingStore(fx.stageDir, {
        pullerX25519Pub: fx.puller.x25519Pub,
        pullerEd25519Pub: fx.puller.ed25519Pub,
        auditSalt: fx.auditSalt,
        allowIgnoredOwnership: true,
      }),
    (e) => e instanceof EphemeralStoreError && e.status === 409 && e.code === "STORE_LOCKED",
  );

  // F1b/F1c: Traversal ingestId rejected
  assert.throws(() => fx.store.pullClip("../etc/passwd", "0".repeat(32)), LeaseError);
  await assert.rejects(
    () =>
      fx.puller.decryptAndVerify({
        ingestId: "../evil",
        keyBytes: Buffer.alloc(1),
        encBytes: Buffer.alloc(1),
        expectedCiphertextSha256: "0".repeat(64),
        expectedPlaintextSha256: "0".repeat(64),
      }),
    InvalidClipError,
  );

  // K2a/K2b: Tampering state.json fails closed with STATE_TAMPERED
  const { clip } = await makeClip({ frames: 1, profile: 2 });
  await fx.store.stageClip(clip, { subHash: makeSubHash("u1"), tokenIat: fx.clock() });
  fx.store.close();
  const statePath = join(fx.stageDir, "state.json");
  const origState = readFileSync(statePath, "utf8");
  const parsed = JSON.parse(origState);
  parsed.revokedSubAt.injected = 12345;
  writeFileSync(statePath, JSON.stringify(parsed));
  assert.throws(
    () =>
      new EphemeralStagingStore(fx.stageDir, {
        pullerX25519Pub: fx.puller.x25519Pub,
        pullerEd25519Pub: fx.puller.ed25519Pub,
        auditSalt: fx.auditSalt,
        allowIgnoredOwnership: true,
      }),
    (e) => e instanceof EphemeralStoreError && e.code === "STATE_TAMPERED",
  );
  // Restore valid state & test L1 duplicate-key / audit tamper rejection
  writeFileSync(statePath, origState);
  const reopened = new EphemeralStagingStore(fx.stageDir, {
    pullerX25519Pub: fx.puller.x25519Pub,
    pullerEd25519Pub: fx.puller.ed25519Pub,
    auditSalt: fx.auditSalt,
    allowIgnoredOwnership: true,
    clock: fx.clock,
  });
  t.after(() => reopened.close());
  assert.equal(reopened.verifyAudit().ok, true);
  // Corrupt a torn trailing line and verify recovery on restart (X3)
  reopened.close();
  appendFileSync(join(fx.stageDir, "audit.ndjson"), '{"v":2,"seq":99,"trun');
  const recovered = new EphemeralStagingStore(fx.stageDir, {
    pullerX25519Pub: fx.puller.x25519Pub,
    pullerEd25519Pub: fx.puller.ed25519Pub,
    auditSalt: fx.auditSalt,
    allowIgnoredOwnership: true,
    clock: fx.clock,
  });
  t.after(() => recovered.close());
  assert.equal(recovered.verifyAudit().ok, true);
  // Duplicate-key JSON rejected by parseJsonStrict (L1)
  assert.throws(() => parseJsonStrict('{"a":1,"a":2}'), EphemeralStoreError);

  // Q1a: Per-subject quota enforced fail-closed with 507
  const qfx = makeStoreFixture(t, { storeOpts: { maxStagedClips: 8, maxClipsPerSub: 2 } });
  const subQ = makeSubHash("spammer");
  await qfx.store.stageClip(clip, { subHash: subQ, tokenIat: qfx.clock() });
  await qfx.store.stageClip(clip, { subHash: subQ, tokenIat: qfx.clock() });
  await assert.rejects(
    () => qfx.store.stageClip(clip, { subHash: subQ, tokenIat: qfx.clock() }),
    StorageQuotaError,
  );
});

test("crypto envelope: AES-256-GCM rejects tampered chunk, reordered chunk, truncated EOF, wrong ingestId", () => {
  const dek = randomBytes(32);
  const cid = "a".repeat(32);
  const pt = randomBytes(70_000); // spans 2 chunks
  const enc = encryptEnvelopeChunks(dek, cid, pt);
  assert.deepEqual(decryptEnvelopeChunks(dek, cid, enc), pt);

  // Wrong ingestId AAD
  assert.throws(() => decryptEnvelopeChunks(dek, "b".repeat(32), enc), CryptoError);
  // Bit flip
  const flipped = Buffer.from(enc);
  flipped[40] ^= 0x01;
  assert.throws(() => decryptEnvelopeChunks(dek, cid, flipped), CryptoError);
  // Truncated EOF
  assert.throws(() => decryptEnvelopeChunks(dek, cid, enc.subarray(0, enc.length - 5)), CryptoError);
  // Trailing bytes
  assert.throws(() => decryptEnvelopeChunks(dek, cid, Buffer.concat([enc, Buffer.from([1])])), CryptoError);
});

// ===========================================================================
// 3. HTTP Dual-Listener Integration, Bind Safety & Legacy Regression
// ===========================================================================

test("server bind-address validator: allows loopback & Tailscale only, refuses 0.0.0.0 / :: / LAN / WAN", () => {
  for (const ok of ["127.0.0.1", "127.0.0.2", "::1", "localhost", "100.64.0.1", "100.127.255.254", "fd7a:115c:a1e0::1"]) {
    assert.equal(validateBindAddress(ok), ok);
  }
  for (const bad of [
    "",
    "0.0.0.0",
    "::",
    "::ffff:127.0.0.1",
    "192.168.1.10",
    "10.0.0.1",
    "172.16.0.1",
    "8.8.8.8",
    "100.63.255.255",
    "100.128.0.0",
    "example.com",
    " 127.0.0.1",
  ]) {
    assert.throws(() => validateBindAddress(bad), ConfigError, `Expected refusal for ${bad}`);
  }
  assert.throws(() => validateBindAddress("100.64.0.1", { allowTailscale: false }), ConfigError);
});

test("server HTTP dual-listener: MRXR upload -> encrypted staging -> signed control pull/ack -> nuke + revoke + isolation", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-http-");
  const ingestDir = join(baseDir, "ingest");
  const archiveDir = join(baseDir, "archive");
  mkdirSync(ingestDir, { mode: 0o700 });
  const puller = new OfflinePuller(archiveDir, { allowIgnoredOwnership: true });
  const auditSalt = randomBytes(32);

  const env = {
    PUBLIC_ORIGIN: ORIGIN,
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    STUDIO_INGEST_DIR: ingestDir,
    STUDIO_INGEST_HOST: "127.0.0.1",
    STUDIO_INGEST_PORT: "0",
    STUDIO_CONTROL_HOST: "127.0.0.1",
    STUDIO_CONTROL_PORT: "0",
    STUDIO_MRXR_PULLER_X25519_PUB_HEX: puller.x25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_ED25519_PUB_HEX: puller.ed25519Pub.toString("hex"),
    STUDIO_MRXR_AUDIT_SALT_HEX: auditSalt.toString("hex"),
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
  };

  // Partial MRXR env config must fail closed
  assert.throws(
    () =>
      receiver({
        PUBLIC_ORIGIN: ORIGIN,
        STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
        STUDIO_INGEST_DIR: ingestDir,
        STUDIO_MRXR_PULLER_X25519_PUB_HEX: puller.x25519Pub.toString("hex"),
      }),
    ConfigError,
  );
  // Disallowed bind address must fail closed
  assert.throws(() => createStudioIngest({ ...env, STUDIO_CONTROL_HOST: "0.0.0.0" }), ConfigError);

  const studio = createStudioIngest(env);
  const addrs = await studio.listen();
  t.after(() => studio.close());

  const ingestUrl = `http://127.0.0.1:${addrs.ingestAddress.port}`;
  const controlUrl = `http://127.0.0.1:${addrs.controlAddress.port}`;

  // 1. Healthz & strict public-listener isolation (all /control/* return 404)
  assert.deepEqual(await (await fetch(`${ingestUrl}/healthz`)).json(), { ok: true });
  for (const p of ["/control/staged", "/control/lease", "/control/revocations", `/control/pull/${"a".repeat(32)}`]) {
    assert.equal((await fetch(`${ingestUrl}${p}`)).status, 404);
  }

  // 2. Legacy video/mp4 & application/json routes still work with zero regressions
  const sub = makeSubHash("tester-1");
  const token = signBearer(SHARED_SECRET, "studio", { sub, numericTraceOptIn: true, replayVideoOptIn: true }, 600);
  const legacyRes = await fetch(`${ingestUrl}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${token}`, "Content-Type": "video/mp4" },
    body: "legacy-mp4-bytes",
  });
  assert.equal(legacyRes.status, 201);
  const legacyJson = await legacyRes.json();
  assert.equal(legacyJson.ok, true);
  assert.equal(readFileSync(join(ingestDir, sub, `${legacyJson.ingestId}.mp4`), "utf8"), "legacy-mp4-bytes");

  // 3. Adversarial MRXR uploads rejected on public listener with zero residual files
  const { clip, pixels } = await makeClip({ frames: 3, profile: 2, seed: 99 });
  const badC4 = withDeflateTail(clip, Buffer.from("smuggled-mp4"));
  const badC4Res = await fetch(`${ingestUrl}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${token}`, "Content-Type": mrxr.MRXR_MIME },
    body: badC4,
  });
  assert.equal(badC4Res.status, 415);
  assert.deepEqual(readdirSync(join(ingestDir, "mrxr_staging", "clips")), []);

  // 4. Valid MRXR upload -> encrypted at rest, zero plaintext on disk
  const upRes = await fetch(`${ingestUrl}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${token}`, "Content-Type": mrxr.MRXR_MIME },
    body: clip,
  });
  assert.equal(upRes.status, 201);
  const upData = await upRes.json();
  assert.equal(upData.ok, true);
  assert.equal(upData.state, "STAGED");
  const encDisk = readFileSync(join(ingestDir, "mrxr_staging", "clips", `${upData.ingestId}.enc`));
  assert.equal(encDisk.includes(Buffer.from("MRXR")), false);

  // 5. Control plane rejects unauthenticated, forged, stale, and replayed requests
  assert.equal((await fetch(`${controlUrl}/control/staged`)).status, 401);
  const signedHeaders = puller.signControlHeaders({ method: "GET", path: "/control/staged" });
  const stagedRes = await fetch(`${controlUrl}/control/staged`, { headers: signedHeaders });
  assert.equal(stagedRes.status, 200);
  const stagedList = await stagedRes.json();
  assert.equal(stagedList.clips.length, 1);
  assert.equal(stagedList.clips[0].ingestId, upData.ingestId);
  // Exact replay of same nonce MUST be rejected 403
  assert.equal((await fetch(`${controlUrl}/control/staged`, { headers: signedHeaders })).status, 403);

  // 6. Control plane lease -> pull -> offline decrypt & MRXR decode -> signed ack-delete -> verify gone
  const leaseHeaders = puller.signControlHeaders({ method: "POST", path: "/control/lease" });
  const leaseRes = await fetch(`${controlUrl}/control/lease`, { method: "POST", headers: leaseHeaders });
  assert.equal(leaseRes.status, 200);
  const { lease } = await leaseRes.json();
  assert.equal(lease.ingestId, upData.ingestId);

  const pullPath = `/control/pull/${lease.ingestId}?leaseId=${lease.leaseId}`;
  const pullRes = await fetch(`${controlUrl}${pullPath}`, {
    headers: puller.signControlHeaders({ method: "GET", path: pullPath }),
  });
  assert.equal(pullRes.status, 200);
  const pulledPayload = await pullRes.json();
  const decrypted = await puller.decryptAndVerify({
    ingestId: lease.ingestId,
    keyBytes: Buffer.from(pulledPayload.keyBase64, "base64"),
    encBytes: Buffer.from(pulledPayload.encBase64, "base64"),
    expectedCiphertextSha256: lease.ciphertextSha256,
    expectedPlaintextSha256: lease.plaintextSha256,
    shredShareWrapped: pulledPayload.meta.shredShareWrapped,
  });
  assert.deepEqual(decrypted, clip);
  const decoded = await mrxr.decodeMrxr(decrypted);
  assert.deepEqual(Buffer.from(decoded.pixels), Buffer.from(pixels));

  const receipt = puller.buildSignedReceipt({
    ingestId: lease.ingestId,
    leaseId: lease.leaseId,
    ciphertextSha256: lease.ciphertextSha256,
    plaintextSha256: lease.plaintextSha256,
  });
  const receiptBody = JSON.stringify(receipt);
  const ackRes = await fetch(`${controlUrl}/control/ack-delete`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...puller.signControlHeaders({ method: "POST", path: "/control/ack-delete", body: receiptBody }),
    },
    body: receiptBody,
  });
  assert.equal(ackRes.status, 200);
  const ackData = await ackRes.json();
  assert.equal(ackData.state, "NUKED");
  assert.deepEqual(readdirSync(join(ingestDir, "mrxr_staging", "clips")), []);

  // Idempotent retry over HTTP
  const ackRetry = await fetch(`${controlUrl}/control/ack-delete`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...puller.signControlHeaders({ method: "POST", path: "/control/ack-delete", body: receiptBody }),
    },
    body: receiptBody,
  });
  assert.equal(ackRetry.status, 200);
  assert.equal((await ackRetry.json()).idempotent, true);

  // 7. End-to-end POST /revoke immediately nukes staged clip and blocks old token
  const up2 = await fetch(`${ingestUrl}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${token}`, "Content-Type": mrxr.MRXR_MIME },
    body: clip,
  });
  assert.equal(up2.status, 201);
  const up2Data = await up2.json();
  const revokeToken = signBearer(SHARED_SECRET, "studio-revoke", { sub }, 30);
  const revRes = await fetch(`${ingestUrl}/revoke`, {
    method: "POST",
    headers: { Authorization: `Bearer ${revokeToken}`, "Content-Type": "application/json" },
    body: JSON.stringify({ revokedAt: Math.floor(Date.now() / 1000) + 1 }),
  });
  assert.equal(revRes.status, 200);
  const revData = await revRes.json();
  assert.equal(revData.nukedCount, 1);
  assert.deepEqual(revData.nukedIngestIds, [up2Data.ingestId]);
  assert.deepEqual(readdirSync(join(ingestDir, "mrxr_staging", "clips")), []);

  // Old upload token now rejected 403
  const afterRev = await fetch(`${ingestUrl}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${token}`, "Content-Type": mrxr.MRXR_MIME },
    body: clip,
  });
  assert.equal(afterRev.status, 403);

  // Control plane revocations & audit verification endpoints
  const revsRes = await fetch(`${controlUrl}/control/revocations`, {
    headers: puller.signControlHeaders({ method: "GET", path: "/control/revocations" }),
  });
  assert.equal(revsRes.status, 200);
  const revsJson = await revsRes.json();
  assert.equal(revsJson.revocations.length, 1);
  assert.equal(JSON.stringify(revsJson).includes(sub), false);

  const auditRes = await fetch(`${controlUrl}/control/audit/verify`, {
    method: "POST",
    headers: puller.signControlHeaders({ method: "POST", path: "/control/audit/verify" }),
  });
  assert.equal(auditRes.status, 200);
  const auditJson = await auditRes.json();
  assert.equal(auditJson.audit.ok, true);
  assert.equal(auditJson.audit.openStaged, 0);
  assert.equal(auditJson.audit.nukedCount, 2);
});

test("server control plane: supports 0600 Unix domain socket inside STUDIO_INGEST_DIR", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-sock-");
  const ingestDir = join(baseDir, "ingest");
  mkdirSync(ingestDir, { mode: 0o700 });
  const sockPath = join(ingestDir, "control.sock");
  const puller = new OfflinePuller(join(baseDir, "arch"), { allowIgnoredOwnership: true });
  const salt = randomBytes(32);

  const studio = createStudioIngest({
    PUBLIC_ORIGIN: ORIGIN,
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    STUDIO_INGEST_DIR: ingestDir,
    STUDIO_INGEST_HOST: "127.0.0.1",
    STUDIO_INGEST_PORT: "0",
    STUDIO_CONTROL_SOCKET: sockPath,
    STUDIO_MRXR_PULLER_X25519_PUB_HEX: puller.x25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_ED25519_PUB_HEX: puller.ed25519Pub.toString("hex"),
    STUDIO_MRXR_AUDIT_SALT_HEX: salt.toString("hex"),
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
  });
  await studio.listen();
  t.after(() => studio.close());

  assert.equal(statSync(sockPath).mode & 0o777, 0o600);
  const res = await unixRequest(sockPath, {
    method: "GET",
    path: "/control/staged",
    headers: puller.signControlHeaders({ method: "GET", path: "/control/staged" }),
  });
  assert.equal(res.status, 200);
  assert.deepEqual(res.json, { ok: true, clips: [] });
});

test("store R2/X1b/X3/F1d/F3: mid-upload revoke race, orphan & truncated state recovery, archive no-overwrite, deleteFailures", async (t) => {
  // R2: Revocation arrives while stageClip awaits async MRXR validation -> rejected 403 & zero files
  const fx = makeStoreFixture(t);
  const { clip } = await makeClip({ frames: 2, profile: 2 });
  const sub = makeSubHash("race-user");
  const iat = fx.clock();
  const stagePromise = fx.store.stageClip(clip, { subHash: sub, tokenIat: iat });
  // Trigger revocation immediately on the same tick while validateMrxr is pending
  fx.store.revoke({ subHash: sub, revokedAt: iat });
  await assert.rejects(() => stagePromise, RevokedError);
  assert.deepEqual(readdirSync(join(fx.stageDir, "clips")), []);

  // F1d: Exclusive archive creation refuses to overwrite an existing <cid>.mrxr
  const sub2 = makeSubHash("archive-user");
  const staged = await fx.store.stageClip(clip, { subHash: sub2, tokenIat: fx.clock() });
  const existingArchive = join(fx.archiveDir, `${staged.ingestId}.mrxr`);
  writeFileSync(existingArchive, "existing-archived-clip", { mode: 0o600 });
  await assert.rejects(
    () => fx.puller.pullAndAck(fx.store, staged.ingestId),
    (e) => e instanceof InvalidClipError && e.status === 409,
  );
  assert.equal(readFileSync(existingArchive, "utf8"), "existing-archived-clip");

  // X1b & orphan sweep: stray store-owned .part and unindexed .enc are shredded on recoverOnStartup
  const orphanPart = join(fx.stageDir, "clips", `${"1".repeat(32)}.enc.part`);
  const orphanEnc = join(fx.stageDir, "clips", `${"2".repeat(32)}.enc`);
  writeFileSync(orphanPart, "partial-crash-data", { mode: 0o600 });
  writeFileSync(orphanEnc, "unindexed-crash-data", { mode: 0o600 });
  const rec = fx.store.recoverOnStartup();
  assert.equal(rec.orphansCleaned, 2);
  assert.equal(existsSync(orphanPart), false);
  assert.equal(existsSync(orphanEnc), false);

  // F3: Undeletable clip reports deleteFailures without blocking expiry of other clips
  const f3 = makeStoreFixture(t, { storeOpts: { ttlSec: 60 } });
  const a = await f3.store.stageClip(clip, { subHash: makeSubHash("f3a"), tokenIat: f3.clock() });
  const b = await f3.store.stageClip(clip, { subHash: makeSubHash("f3b"), tokenIat: f3.clock() });
  // Replace a.enc with a directory to force EISDIR during shred
  const aEnc = join(f3.stageDir, "clips", `${a.ingestId}.enc`);
  rmSync(aEnc);
  mkdirSync(aEnc, { mode: 0o700 });
  f3.advance(61);
  const sw = f3.store.sweepExpired();
  assert.equal(sw.deleteFailures, 1);
  assert.equal(sw.expiredNuked, 1);
  assert.equal(f3.store.getClipState(b.ingestId).state, "NUKED");
  assert.equal(existsSync(join(f3.stageDir, "clips", `${b.ingestId}.enc`)), false);
  rmSync(aEnc, { recursive: true, force: true });

  // X3: Truncated state.json fails closed by purging all staged store clips cleanly
  const x3 = makeStoreFixture(t);
  const s3 = await x3.store.stageClip(clip, { subHash: makeSubHash("x3"), tokenIat: x3.clock() });
  x3.store.close();
  writeFileSync(join(x3.stageDir, "state.json"), '{"v":2,"clips":{"trunc');
  const reopened = new EphemeralStagingStore(x3.stageDir, {
    pullerX25519Pub: x3.puller.x25519Pub,
    pullerEd25519Pub: x3.puller.ed25519Pub,
    auditSalt: x3.auditSalt,
    allowIgnoredOwnership: true,
    clock: x3.clock,
  });
  t.after(() => reopened.close());
  assert.equal(existsSync(join(x3.stageDir, "clips", `${s3.ingestId}.enc`)), false);
  assert.deepEqual(readdirSync(join(x3.stageDir, "clips")), []);
});

test("server HTTP adversarial: rejects zip-bomb (415) and oversized MRXR >16 MiB (413) with zero residual files", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-adv-http-");
  const ingestDir = join(baseDir, "ingest");
  mkdirSync(ingestDir, { mode: 0o700 });
  const puller = new OfflinePuller(join(baseDir, "arch"), { allowIgnoredOwnership: true });
  const salt = randomBytes(32);

  const studio = createStudioIngest({
    PUBLIC_ORIGIN: ORIGIN,
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    STUDIO_INGEST_DIR: ingestDir,
    STUDIO_INGEST_HOST: "127.0.0.1",
    STUDIO_INGEST_PORT: "0",
    STUDIO_CONTROL_HOST: "127.0.0.1",
    STUDIO_CONTROL_PORT: "0",
    STUDIO_MRXR_PULLER_X25519_PUB_HEX: puller.x25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_ED25519_PUB_HEX: puller.ed25519Pub.toString("hex"),
    STUDIO_MRXR_AUDIT_SALT_HEX: salt.toString("hex"),
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
  });
  const addrs = await studio.listen();
  t.after(() => studio.close());

  const ingestUrl = `http://127.0.0.1:${addrs.ingestAddress.port}`;
  const sub = makeSubHash("adv-user");
  const token = signBearer(SHARED_SECRET, "studio", { sub, replayVideoOptIn: true }, 600);

  // Build 64 MiB deflate bomb (fast, tiny compressed size)
  const packer = createDeflateRaw({ level: 9 });
  const zeros = Buffer.alloc(MIB);
  const parts = [];
  packer.on("data", (p) => parts.push(p));
  for (let i = 0; i < 64; i++) {
    if (!packer.write(zeros)) await new Promise((r) => packer.once("drain", r));
  }
  await new Promise((done) => packer.end(done));
  const bomb = wrapSingleChunk(Buffer.concat(parts));

  const bombRes = await fetch(`${ingestUrl}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${token}`, "Content-Type": mrxr.MRXR_MIME },
    body: bomb,
  });
  assert.equal(bombRes.status, 415);
  assert.deepEqual(readdirSync(join(ingestDir, "mrxr_staging", "clips")), []);

  // Oversized Content-Length > 16 MiB rejected 413 immediately
  const oversizeStatus = await new Promise((resolve, reject) => {
    const req = httpRequest(
      `${ingestUrl}/ingest`,
      {
        method: "POST",
        headers: {
          origin: ORIGIN,
          Authorization: `Bearer ${token}`,
          "Content-Type": mrxr.MRXR_MIME,
          "Content-Length": mrxr.MAX_MRXR_BYTES + 1,
        },
      },
      (res) => {
        res.resume();
        resolve(res.statusCode);
      },
    );
    req.on("error", reject);
    req.end();
  });
  assert.equal(oversizeStatus, 413);
  assert.deepEqual(readdirSync(join(ingestDir, "mrxr_staging", "clips")), []);
});

// ===========================================================================
// 4. Hardening Regression Tests (W1a end-to-end, W4a-d, B2/B3, V5, E4b, TM)
// ===========================================================================

test("hardening W1a + W4a/W4b/B2: end-to-end withdrawal from webapp/lib/studio_revoke.mjs to archive deletion with retry", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-w1a-e2e-");
  const ingestDir = join(baseDir, "ingest");
  const archiveDir = join(baseDir, "archive");
  mkdirSync(ingestDir, { mode: 0o700 });
  const puller = new OfflinePuller(archiveDir, { allowIgnoredOwnership: true });
  const auditSalt = randomBytes(32);

  // Verify strict HTTPS URL derivation for production config
  assert.equal(
    studioRevokeURL({
      STUDIO_INGEST_URL: "https://studio.example/ingest",
      STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    }),
    "https://studio.example/revoke",
  );
  assert.equal(
    studioRevokeURL({
      STUDIO_INGEST_URL: "http://studio.example/ingest",
      STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    }),
    null,
  );
  assert.throws(
    () => issueStudioRevokeToken({ STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET }, "sub", 31),
    /ttlSec/,
  );

  const studio = createStudioIngest({
    PUBLIC_ORIGIN: ORIGIN,
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    STUDIO_INGEST_DIR: ingestDir,
    STUDIO_INGEST_HOST: "127.0.0.1",
    STUDIO_INGEST_PORT: "0",
    // Omit STUDIO_CONTROL_PORT/HOST/SOCKET -> E4b defaults to 0600 Unix socket!
    STUDIO_MRXR_PULLER_X25519_PUB_HEX: puller.x25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_ED25519_PUB_HEX: puller.ed25519Pub.toString("hex"),
    STUDIO_MRXR_AUDIT_SALT_HEX: auditSalt.toString("hex"),
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
  });
  const addrs = await studio.listen();
  t.after(() => studio.close());

  assert.equal(studio.controlSocket, join(studio.store.root, "..", "control.sock").replace(/\/mrxr_staging\/\.\./, ""));
  assert.equal(statSync(studio.controlSocket).mode & 0o777, 0o600);

  const ingestBase = `http://127.0.0.1:${addrs.ingestAddress.port}`;
  const sub = makeSubHash("e2e-withdraw-user");
  const uploadToken = signBearer(
    SHARED_SECRET,
    "studio",
    { sub, numericTraceOptIn: true, replayVideoOptIn: true },
    600,
  );

  // Stage two clips: pull clip #1 to archive, leave clip #2 staged
  const { clip } = await makeClip({ frames: 2, profile: 2, seed: 55 });
  const up1 = await fetch(`${ingestBase}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${uploadToken}`, "Content-Type": mrxr.MRXR_MIME },
    body: clip,
  });
  assert.equal(up1.status, 201);
  const pulled1 = await puller.pullAndAck(studio.store);
  assert.ok(existsSync(pulled1.archivePath));

  const up2 = await fetch(`${ingestBase}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${uploadToken}`, "Content-Type": mrxr.MRXR_MIME },
    body: clip,
  });
  assert.equal(up2.status, 201);

  // Propagate consent withdrawal via webapp/lib/studio_revoke.mjs with a simulated transient 503 on attempt 1
  let seenAttempts = 0;
  const flakyFetch = async (url, init) => {
    seenAttempts++;
    if (seenAttempts === 1) {
      return new Response(JSON.stringify({ ok: false }), { status: 503 });
    }
    return fetch(url, init);
  };
  const revOutcome = await propagateStudioRevocation(
    {
      PUBLIC_ORIGIN: ORIGIN,
      STUDIO_INGEST_URL: `${ingestBase}/ingest`,
      STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    },
    {
      sub,
      request: flakyFetch,
      maxAttempts: 3,
      retryDelayMs: 5,
      allowLoopbackHttp: true,
    },
  );
  assert.equal(revOutcome.ok, true);
  assert.equal(revOutcome.confirmed, true);
  assert.equal(revOutcome.attempts, 2);
  assert.equal(revOutcome.result.nukedCount, 1);

  // Staged clip #2 is immediately gone; old upload token is rejected on BOTH MRXR and legacy raw video (B2)
  assert.deepEqual(readdirSync(join(ingestDir, "mrxr_staging", "clips")), []);
  const rawAfterRevoke = await fetch(`${ingestBase}/ingest`, {
    method: "POST",
    headers: { origin: ORIGIN, Authorization: `Bearer ${uploadToken}`, "Content-Type": "video/mp4" },
    body: "raw-video-after-revoke",
  });
  assert.equal(rawAfterRevoke.status, 403);

  // Restarted puller (fresh instance loading archive_index.json, W4b) executes deletion order from studio (W4a)
  const restartedPuller = new OfflinePuller(archiveDir, {
    x25519Priv: puller._x25519Priv,
    ed25519Seed: puller._ed25519Seed,
    allowIgnoredOwnership: true,
  });
  const revsRes = await unixRequest(studio.controlSocket, {
    method: "GET",
    path: "/control/revocations",
    headers: restartedPuller.signControlHeaders({ method: "GET", path: "/control/revocations" }),
  });
  assert.equal(revsRes.status, 200);
  const applied = restartedPuller.applyRevocations(revsRes.json.revocations);
  assert.equal(applied.deletedCount, 1);
  assert.equal(existsSync(pulled1.archivePath), false);
});

test("hardening V5 + B3 + Time Machine helper: bg_ref eye/mouth exclusion, strict flags, TM exclusion guard", async (t) => {
  // V5: Background tile over eyes or mouth rejected
  const eyeRect = [16384, 25232, 32768, 4587];
  const mouthRect = [19660, 45875, 26214, 6553];
  assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: [...VALID_RECTS.slice(0, 3), eyeRect] }).ok, false);
  assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: [...VALID_RECTS.slice(0, 3), mouthRect] }).ok, false);
  assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: VALID_RECTS }).ok, true);

  // B3: Non-0/1 STUDIO_MRXR_ONLY fails closed
  const baseDir = makeTmpDir(t, "mrxr-b3-tm-");
  const ingestDir = join(baseDir, "ingest");
  mkdirSync(ingestDir, { mode: 0o700 });
  for (const bad of ["true", "yes", "on", " 1"]) {
    assert.throws(
      () =>
        receiver({
          PUBLIC_ORIGIN: ORIGIN,
          STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
          STUDIO_INGEST_DIR: ingestDir,
          STUDIO_MRXR_ONLY: bad,
        }),
      ConfigError,
    );
  }

  // Time Machine exclusion helper returns boolean and requireTimeMachineExclusion enforces it
  const tmExcluded = isPathExcludedFromTimeMachine(baseDir);
  assert.equal(typeof tmExcluded, "boolean");
  if (!tmExcluded) {
    const puller = new OfflinePuller(join(baseDir, "arch"), { allowIgnoredOwnership: true });
    assert.throws(
      () =>
        new EphemeralStagingStore(join(baseDir, "tm-stage"), {
          pullerX25519Pub: puller.x25519Pub,
          pullerEd25519Pub: puller.ed25519Pub,
          auditSalt: randomBytes(32),
          allowIgnoredOwnership: true,
          requireTimeMachineExclusion: true,
        }),
      ConfigError,
    );
  }
});
