/**
 * Single-threaded Loopback E2E & Adversarial Test Suite for MRXR v1 Browser Client (Gates G1-G6).
 * Tests live against UNMODIFIED tools/studio_ingest/server.mjs and OfflinePuller.
 *
 * Run single-threaded with external TMPDIR:
 *   OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
 *     node --test --test-concurrency=1 experiments/mrxr_browser_client/mrxr_web_client.test.mjs
 */

import assert from "node:assert/strict";
import { createHash, randomBytes } from "node:crypto";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { sign as signBearer } from "../../webapp/lib/signed.mjs";
import * as serverMrxr from "../../tools/studio_ingest/mrxr.mjs";
import { OfflinePuller } from "../../tools/studio_ingest/ephemeral_store.mjs";
import { createStudioIngest } from "../../tools/studio_ingest/server.mjs";

import {
  assertBrowserCapabilities,
  bytesToHex,
  deflateRawWeb,
  encodeMrxrWeb,
  evaluateRoiHygiene,
  inflateRawWebBounded,
  MRXR_MIME,
  MrxrBrowserClient,
  MrxrClientError,
  packRoiTilesToFrameBytes,
  PROFILES,
  sealMrxrEnvelope,
  STATES,
  verifyPullAckReceipt,
} from "./mrxr_web_client.mjs";

const CLIENT_MODULE_PATH = fileURLToPath(new URL("./mrxr_web_client.mjs", import.meta.url));
const ORIGIN = "https://mirrxor.com";
const SHARED_SECRET = "s".repeat(48);

// Canonical de-identified ROI rects (forehead above eyes, cheeks lateral to nose and above mouth, non-overlapping bg)
const VALID_RECTS = [
  [29163, 17039, 7209, 5570], // forehead: y+h <= 0.38
  [25100, 32440, 4915, 6881], // left_cheek: y>=0.46, y+h<=0.68, x+w<=0.48
  [35520, 32440, 4915, 6881], // right_cheek: y>=0.46, y+h<=0.68, x>=0.52
  [5243, 6554, 5243, 13107],  // bg_ref: disjoint
];
const FULL_FACE_RECTS = Array(4).fill([0, 0, 65535, 65535]);

function makeTmpDir(t, prefix = "mrxr-web-client-") {
  const base = process.env.TMPDIR || tmpdir();
  mkdirSync(base, { recursive: true });
  const dir = mkdtempSync(join(base, prefix));
  chmodSync(dir, 0o700);
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function makeSubHash(label = "browser-tester") {
  return createHash("sha256").update(label).digest("base64url");
}

function makeSyntheticFrameTiles(profileId, frameIdx, { asRgba = false } = {}) {
  const spec = PROFILES[profileId];
  const tiles = {};
  const pulse = Math.round(3 * Math.sin((2 * Math.PI * 1.2 * frameIdx) / 30));
  for (let ti = 0; ti < spec.tiles.length; ti++) {
    const t = spec.tiles[ti];
    const n = t.pixels;
    if (asRgba) {
      const rgba = new Uint8ClampedArray(n * 4);
      for (let i = 0; i < n; i++) {
        rgba[i * 4] = (175 + ((i + frameIdx * 3 + ti * 11) % 30)) & 0xff;
        rgba[i * 4 + 1] = (130 + pulse + ((i * 5 + ti * 7) % 25)) & 0xff;
        rgba[i * 4 + 2] = (105 + ((i * 3 + frameIdx) % 20)) & 0xff;
        rgba[i * 4 + 3] = 255;
      }
      tiles[t.name] = { rgba };
    } else {
      const r = new Uint8Array(n);
      const g = new Uint8Array(n);
      const b = new Uint8Array(n);
      for (let i = 0; i < n; i++) {
        r[i] = (175 + ((i + frameIdx * 3 + ti * 11) % 30)) & 0xff;
        g[i] = (130 + pulse + ((i * 5 + ti * 7) % 25)) & 0xff;
        b[i] = (105 + ((i * 3 + frameIdx) % 20)) & 0xff;
      }
      tiles[t.name] = { r, g, b };
    }
  }
  return tiles;
}

async function startStudioFixture(t) {
  const baseDir = makeTmpDir(t, "mrxr-e2e-");
  const ingestDir = join(baseDir, "ingest");
  const archiveDir = join(baseDir, "archive");
  mkdirSync(ingestDir, { mode: 0o700 });
  const puller = new OfflinePuller(archiveDir, {
    pullerKeyId: "studio-pull-2026q4",
    allowIgnoredOwnership: true,
  });
  const auditSalt = randomBytes(32);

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
    STUDIO_MRXR_AUDIT_SALT_HEX: auditSalt.toString("hex"),
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
  });
  const addrs = await studio.listen();
  t.after(() => studio.close());

  return {
    baseDir,
    ingestDir,
    clipsDir: join(ingestDir, "mrxr_staging", "clips"),
    statePath: join(ingestDir, "mrxr_staging", "state.json"),
    archiveDir,
    puller,
    studio,
    ingestUrl: `http://127.0.0.1:${addrs.ingestAddress.port}`,
    controlUrl: `http://127.0.0.1:${addrs.controlAddress.port}`,
  };
}

async function studioPullDecryptAndAck({ controlUrl, puller, ingestId }) {
  // 1. Lease specific clip
  const leaseBody = JSON.stringify({ ingestId });
  const leaseRes = await fetch(`${controlUrl}/control/lease`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...puller.signControlHeaders({ method: "POST", path: "/control/lease", body: leaseBody }),
    },
    body: leaseBody,
  });
  assert.equal(leaseRes.status, 200);
  const { lease } = await leaseRes.json();
  assert.ok(lease, "Expected active lease from control plane");
  assert.equal(lease.ingestId, ingestId);

  // 2. Pull encrypted key + ciphertext + wrapped shred share
  const pullPath = `/control/pull/${lease.ingestId}?leaseId=${lease.leaseId}`;
  const pullRes = await fetch(`${controlUrl}${pullPath}`, {
    headers: puller.signControlHeaders({ method: "GET", path: pullPath }),
  });
  assert.equal(pullRes.status, 200);
  const pulled = await pullRes.json();

  // 3. Offline decrypt and verify
  const decryptedMrxr = await puller.decryptAndVerify({
    ingestId: lease.ingestId,
    keyBytes: Buffer.from(pulled.keyBase64, "base64"),
    encBytes: Buffer.from(pulled.encBase64, "base64"),
    expectedCiphertextSha256: lease.ciphertextSha256,
    expectedPlaintextSha256: lease.plaintextSha256,
    shredShareWrapped: pulled.meta.shredShareWrapped,
  });

  // 4. Sign Ed25519 pull-ack receipt and submit to /control/ack-delete
  const receipt = puller.buildSignedReceipt({
    ingestId: lease.ingestId,
    leaseId: lease.leaseId,
    ciphertextSha256: lease.ciphertextSha256,
    plaintextSha256: lease.plaintextSha256,
  });
  const ackBody = JSON.stringify(receipt);
  const ackRes = await fetch(`${controlUrl}/control/ack-delete`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...puller.signControlHeaders({ method: "POST", path: "/control/ack-delete", body: ackBody }),
    },
    body: ackBody,
  });
  assert.equal(ackRes.status, 200);
  const ack = await ackRes.json();
  assert.equal(ack.state, "NUKED");

  return { lease, decryptedMrxr, receipt, ack };
}

// ===========================================================================
// G1: Lossless 0.00 dB Roundtrip (Profile A & Profile B over Loopback HTTP)
// ===========================================================================

test("G1: lossless 0.00 dB SNR roundtrip for Profile A (planar) and Profile B (Canvas RGBA) live against unmodified server.mjs", async (t) => {
  const fx = await startStudioFixture(t);
  const sub = makeSubHash("g1-user");
  const token = signBearer(SHARED_SECRET, "studio", { sub, replayVideoOptIn: true }, 600);

  for (const { profile, frames, asRgba } of [
    { profile: 1, frames: 10, asRgba: false },
    { profile: 2, frames: 15, asRgba: true },
  ]) {
    const t0 = performance.now();
    const client = new MrxrBrowserClient({ profile, nominalFpsMilli: 30000, maxFrames: 60 });
    assert.equal(client.state, STATES.IDLE);
    client.startLocalRecording();
    assert.equal(client.state, STATES.RECORDING_LOCAL_ONLY);

    const expectedFrames = [];
    for (let f = 0; f < frames; f++) {
      const tiles = makeSyntheticFrameTiles(profile, f, { asRgba });
      expectedFrames.push(packRoiTilesToFrameBytes(tiles, profile));
      client.pushRoiFrame({
        ptsUs: Math.round((f * 1e6) / 30),
        roiRectsNorm: VALID_RECTS,
        tiles,
        skinFracMilli: [950, 940, 960],
        clipFracMilli: 1,
        motionPxDeci: 2,
      });
    }

    const preview = await client.stopAndBuildPreview();
    assert.equal(client.state, STATES.CONSENT_PREVIEW);
    assert.equal(preview.frameCount, frames);
    assert.equal(preview.rawRgbBytes, frames * PROFILES[profile].bytesPerFrame);
    assert.equal(preview.fullFaceRecorded, false);
    assert.equal(preview.fullFaceSent, false);
    assert.equal(preview.zeroMetadata, true);
    assert.equal(preview.bytesSent, 0);
    assert.equal(preview.tiles.length, 4);

    client.grantUploadConsent({ confirmed: true });
    const uploaded = await client.uploadClip({
      ingestUrl: fx.ingestUrl,
      bearerToken: token,
      origin: ORIGIN,
      pullerX25519Pub: fx.puller.x25519Pub,
      allowLoopbackHttp: true,
    });
    assert.equal(client.state, STATES.UPLOADED_EPHEMERAL);
    assert.equal(uploaded.bytesSent, preview.compressedMrxrBytes);

    const { decryptedMrxr, receipt } = await studioPullDecryptAndAck({
      controlUrl: fx.controlUrl,
      puller: fx.puller,
      ingestId: uploaded.ingestId,
    });

    // Decode with unmodified tools/studio_ingest/mrxr.mjs and verify bit-exact 0.00 dB RGB match
    const decoded = await serverMrxr.decodeMrxr(decryptedMrxr);
    assert.equal(decoded.header.profile, profile);
    assert.equal(decoded.header.frameCount, frames);
    const expectedFlat = Buffer.concat(expectedFrames.map((u) => Buffer.from(u)));
    const actualFlat = Buffer.from(decoded.pixels);
    assert.equal(actualFlat.length, expectedFlat.length);

    let maxAbsErr = 0;
    let sumSqErr = 0;
    for (let i = 0; i < expectedFlat.length; i++) {
      const diff = Math.abs(actualFlat[i] - expectedFlat[i]);
      if (diff > maxAbsErr) maxAbsErr = diff;
      sumSqErr += diff * diff;
    }
    assert.equal(maxAbsErr, 0, "Expected bit-exact 0 maxAbsErr");
    assert.equal(sumSqErr, 0, "Expected 0.00 dB SNR loss (MSE === 0)");

    // Client verifies signed Ed25519 pull-ack receipt locally via WebCrypto
    const nuked = await client.verifyNukeReceipt(receipt, {
      pullerEd25519Pub: fx.puller.ed25519Pub,
      pullerKeyId: fx.puller.pullerKeyId,
    });
    assert.equal(nuked.state, STATES.VERIFIED_NUKED);
    assert.equal(nuked.nukeProof.mode, "pull_ack");

    const elapsedMs = (performance.now() - t0).toFixed(1);
    t.diagnostic(
      `G1 Profile ${profile} (${frames}f): raw=${preview.rawRgbBytes}B mrxr=${preview.compressedMrxrBytes}B ratio=${preview.compressionRatio}x maxAbsErr=0 elapsed=${elapsedMs}ms`,
    );
  }

  // Realistic sensor-noise multi-chunk clip (Profile A, 25 frames, kf=10 -> 3 chunks)
  {
    const t0 = performance.now();
    const profile = 1, frames = 25;
    const client = new MrxrBrowserClient({ profile, nominalFpsMilli: 30000, keyframeInterval: 10 });
    client.startLocalRecording();
    let lcg = 0x13579bdf;
    const nextByte = () => ((lcg = (Math.imul(lcg, 1664525) + 1013904223) >>> 0) >>> 24);
    const base = new Uint8Array(PROFILES[profile].bytesPerFrame);
    for (let i = 0; i < base.length; i++) base[i] = 110 + (nextByte() % 70);
    const expectedFrames = [];
    for (let f = 0; f < frames; f++) {
      const frame = new Uint8Array(base.length);
      for (let i = 0; i < base.length; i++) {
        const noise = (nextByte() % 7) - 3; // +/-3 LSB realistic webcam sensor noise
        frame[i] = Math.max(0, Math.min(255, base[i] + noise));
      }
      expectedFrames.push(frame);
      client.pushRoiFrame({ ptsUs: Math.round((f * 1e6) / 30), roiRectsNorm: VALID_RECTS, pixels: frame });
    }
    const preview = await client.stopAndBuildPreview();
    client.grantUploadConsent({ confirmed: true });
    const uploaded = await client.uploadClip({
      ingestUrl: fx.ingestUrl,
      bearerToken: token,
      origin: ORIGIN,
      allowLoopbackHttp: true,
    });
    const { decryptedMrxr, receipt } = await studioPullDecryptAndAck({
      controlUrl: fx.controlUrl,
      puller: fx.puller,
      ingestId: uploaded.ingestId,
    });
    const decoded = await serverMrxr.decodeMrxr(decryptedMrxr);
    assert.equal(decoded.header.chunkCount, 3);
    assert.deepEqual(Buffer.from(decoded.pixels), Buffer.concat(expectedFrames.map((u) => Buffer.from(u))));
    await client.verifyNukeReceipt(receipt, {
      pullerEd25519Pub: fx.puller.ed25519Pub,
      pullerKeyId: fx.puller.pullerKeyId,
    });
    const elapsedMs = (performance.now() - t0).toFixed(1);
    t.diagnostic(
      `G1 Noisy Sensor Profile 1 (25f, 3 chunks): raw=${preview.rawRgbBytes}B mrxr=${preview.compressedMrxrBytes}B ratio=${preview.compressionRatio}x maxAbsErr=0 elapsed=${elapsedMs}ms`,
    );
  }

  // Also verify ring-buffer wrap rebases ptsUs cleanly to 0 and encodes valid MRXR v1
  const ringClient = new MrxrBrowserClient({ profile: 2, maxFrames: 4 });
  ringClient.startLocalRecording();
  for (let f = 0; f < 6; f++) {
    ringClient.pushRoiFrame({
      ptsUs: Math.round(((f + 10) * 1e6) / 30),
      roiRectsNorm: VALID_RECTS,
      tiles: makeSyntheticFrameTiles(2, f),
    });
  }
  const ringPreview = await ringClient.stopAndBuildPreview();
  assert.equal(ringPreview.frameCount, 4);
  ringClient.discardLocal();
  assert.equal(ringClient.state, STATES.IDLE);
});

// ===========================================================================
// G2: Zero Plaintext on Wire / Disk & Zero Residual Files
// ===========================================================================

test("G2: zero plaintext on wire/disk (WebCrypto X25519/AES-GCM envelope interop + loopback server store + zero residuals)", async (t) => {
  const fx = await startStudioFixture(t);
  const sub = makeSubHash("g2-user");
  const token = signBearer(SHARED_SECRET, "studio", { sub, replayVideoOptIn: true }, 600);

  const client = new MrxrBrowserClient({ profile: 2 });
  client.startLocalRecording();
  for (let f = 0; f < 5; f++) {
    client.pushRoiFrame({
      ptsUs: Math.round((f * 1e6) / 30),
      roiRectsNorm: VALID_RECTS,
      tiles: makeSyntheticFrameTiles(2, f),
    });
  }
  await client.stopAndBuildPreview();

  // G2a: Client-side WebCrypto X25519 + HKDF-SHA256 + AES-256-GCM envelope sealing
  const clipId = randomBytes(16).toString("hex");
  const sealed = await client.sealPreviewForPuller(fx.puller.x25519Pub, clipId);
  const encBuf = Buffer.from(sealed.encBytes);
  const keyBuf = Buffer.from(sealed.keyBytes);

  // Intercepted sealed ciphertext MUST fail every plaintext magic check
  for (const magic of ["MRXR", "ftyp", "moov", "Exif", "JFIF", "\x89PNG", "BM"]) {
    assert.equal(encBuf.includes(Buffer.from(magic, "latin1")), false, `Sealed ciphertext leaked magic ${magic}`);
    assert.equal(keyBuf.includes(Buffer.from(magic, "latin1")), false, `Sealed key envelope leaked magic ${magic}`);
  }
  // Cross-runtime interop: browser WebCrypto E4 2-share ciphertext decrypts bit-for-bit in Node OfflinePuller!
  assert.match(sealed.shredShareWrapped, /^[0-9a-f]+$/);
  await assert.rejects(
    () =>
      fx.puller.decryptAndVerify({
        ingestId: clipId,
        keyBytes: keyBuf,
        encBytes: encBuf,
        expectedCiphertextSha256: sealed.ciphertextSha256,
        expectedPlaintextSha256: sealed.plaintextSha256,
        shredShareWrapped: null,
      }),
    /shredShareWrapped/i,
  );
  const decryptedByPuller = await fx.puller.decryptAndVerify({
    ingestId: clipId,
    keyBytes: keyBuf,
    encBytes: encBuf,
    expectedCiphertextSha256: sealed.ciphertextSha256,
    expectedPlaintextSha256: sealed.plaintextSha256,
    shredShareWrapped: sealed.shredShareWrapped,
  });
  const decodedInterOp = await serverMrxr.decodeMrxr(decryptedByPuller);
  assert.equal(decodedInterOp.header.frameCount, 5);

  // Multi-chunk (> 64 KiB) WebCrypto X25519 + AES-256-GCM envelope interop with Node OfflinePuller
  const multiChunkMrxr = await encodeMrxrWeb({
    profile: 1,
    keyframeInterval: 10,
    telemetry: Array.from({ length: 12 }, (_, i) => ({
      ptsUs: Math.round((i * 1e6) / 30),
      roiRectsNorm: VALID_RECTS,
      skinFracMilli: [950, 950, 950],
      clipFracMilli: 0,
      motionPxDeci: 0,
      aeStepFlag: 0,
      awbStepFlag: 0,
    })),
    pixels: randomBytes(12 * PROFILES[1].bytesPerFrame),
  });
  assert.ok(multiChunkMrxr.byteLength > 65536, `Expected > 64 KiB clip, got ${multiChunkMrxr.byteLength}`);
  const mcId = randomBytes(16).toString("hex");
  const mcSealed = await sealMrxrEnvelope(multiChunkMrxr, fx.puller.x25519Pub, mcId);
  assert.equal(Buffer.from(mcSealed.encBytes).includes(Buffer.from("MRXR")), false);
  const mcDecrypted = await fx.puller.decryptAndVerify({
    ingestId: mcId,
    keyBytes: Buffer.from(mcSealed.keyBytes),
    encBytes: Buffer.from(mcSealed.encBytes),
    expectedCiphertextSha256: mcSealed.ciphertextSha256,
    expectedPlaintextSha256: mcSealed.plaintextSha256,
    shredShareWrapped: mcSealed.shredShareWrapped,
  });
  assert.deepEqual(mcDecrypted, Buffer.from(multiChunkMrxr));

  // Reject low-order all-zero X25519 key fail-closed
  await assert.rejects(
    () => client.sealPreviewForPuller(new Uint8Array(32), clipId),
    (e) => e instanceof MrxrClientError && e.code === "INVALID_KEY",
  );

  // G2b: Non-HTTPS non-loopback upload MUST fail closed (never cleartext over internet)
  client.grantUploadConsent({ confirmed: true });
  await assert.rejects(
    () =>
      client.uploadClip({
        ingestUrl: "http://mirrxor.com/ingest",
        bearerToken: token,
        allowLoopbackHttp: true,
      }),
    (e) => e instanceof MrxrClientError && e.code === "INSECURE_TRANSPORT",
  );

  // Capture live loopback HTTP upload body & inspect both wire body and disk store
  let interceptedBody = null;
  const spyFetch = async (url, init) => {
    interceptedBody = Buffer.from(init.body);
    return globalThis.fetch(url, init);
  };
  const uploaded = await client.uploadClip({
    ingestUrl: fx.ingestUrl,
    bearerToken: token,
    origin: ORIGIN,
    allowLoopbackHttp: true,
    fetchImpl: spyFetch,
  });
  assert.ok(interceptedBody && interceptedBody.length > 0);
  // Wire MRXR payload contains zero forbidden media/EXIF/container/browser metadata tokens
  assert.deepEqual(serverMrxr.scanForbiddenMetadata(interceptedBody), []);

  // Disk store holds ciphertext ONLY (0600 permissions, zero "MRXR" magic on disk)
  const encPath = join(fx.clipsDir, `${uploaded.ingestId}.enc`);
  const keyPath = join(fx.clipsDir, `${uploaded.ingestId}.key`);
  assert.equal(statSync(encPath).mode & 0o777, 0o600);
  assert.equal(statSync(keyPath).mode & 0o777, 0o600);
  assert.equal(readFileSync(encPath).includes(Buffer.from("MRXR")), false);
  assert.equal(readFileSync(keyPath).includes(Buffer.from("MRXR")), false);
  assert.equal(readFileSync(fx.statePath).includes(Buffer.from("MRXR")), false);

  // G2c: Pull + Ack leaves ZERO residual files in staging clips/ and valid zero-PII audit log
  const { receipt } = await studioPullDecryptAndAck({
    controlUrl: fx.controlUrl,
    puller: fx.puller,
    ingestId: uploaded.ingestId,
  });
  assert.equal(existsSync(encPath), false);
  assert.equal(existsSync(keyPath), false);
  assert.deepEqual(readdirSync(fx.clipsDir), []);

  await client.verifyNukeReceipt(receipt, {
    pullerEd25519Pub: fx.puller.ed25519Pub,
    pullerKeyId: fx.puller.pullerKeyId,
  });

  const auditRes = await fetch(`${fx.controlUrl}/control/audit/verify`, {
    method: "POST",
    headers: fx.puller.signControlHeaders({ method: "POST", path: "/control/audit/verify" }),
  });
  assert.equal(auditRes.status, 200);
  const auditJson = await auditRes.json();
  assert.equal(auditJson.audit.ok, true);
  assert.equal(auditJson.audit.openStaged, 0);
  assert.equal(auditJson.audit.nukedCount, 1);
});

// ===========================================================================
// G3: Receipt Authenticity (WebCrypto Ed25519 & Anti-Replay)
// ===========================================================================

test("G3: WebCrypto Ed25519 receipt verification accepts valid receipt and fails closed on tamper/mismatch/small-order/replay", async (t) => {
  const fx = await startStudioFixture(t);
  const sub = makeSubHash("g3-user");
  const token = signBearer(SHARED_SECRET, "studio", { sub, replayVideoOptIn: true }, 600);

  const client = new MrxrBrowserClient({ profile: 2 });
  client.startLocalRecording();
  client.pushRoiFrame({ ptsUs: 0, roiRectsNorm: VALID_RECTS, tiles: makeSyntheticFrameTiles(2, 0) });
  await client.stopAndBuildPreview();
  client.grantUploadConsent({ confirmed: true });
  const uploaded = await client.uploadClip({
    ingestUrl: fx.ingestUrl,
    bearerToken: token,
    origin: ORIGIN,
    allowLoopbackHttp: true,
  });

  const { receipt } = await studioPullDecryptAndAck({
    controlUrl: fx.controlUrl,
    puller: fx.puller,
    ingestId: uploaded.ingestId,
  });

  const opts = { pullerEd25519Pub: fx.puller.ed25519Pub, pullerKeyId: fx.puller.pullerKeyId };

  // 1. Tampered signature (flip 1 bit) -> INVALID_SIGNATURE
  const rawSig = Buffer.from(receipt.sig, "base64url");
  rawSig[0] ^= 0x01;
  await assert.rejects(
    () => client.verifyNukeReceipt({ ...receipt, sig: rawSig.toString("base64url") }, opts),
    (e) => e instanceof MrxrClientError && e.code === "INVALID_SIGNATURE",
  );

  // 2. Non-canonical padded base64url -> INVALID_RECEIPT
  await assert.rejects(
    () => client.verifyNukeReceipt({ ...receipt, sig: `${receipt.sig}=` }, opts),
    (e) => e instanceof MrxrClientError && e.code === "INVALID_RECEIPT",
  );

  // 3. Wrong ingestId -> RECEIPT_MISMATCH
  await assert.rejects(
    () => client.verifyNukeReceipt({ ...receipt, ingestId: "f".repeat(32) }, opts),
    (e) => e instanceof MrxrClientError && e.code === "RECEIPT_MISMATCH",
  );

  // 4. Wrong plaintextSha256 & ciphertextSha256 & pullerKeyId -> RECEIPT_MISMATCH
  await assert.rejects(
    () => client.verifyNukeReceipt({ ...receipt, plaintextSha256: "a".repeat(64) }, opts),
    (e) => e instanceof MrxrClientError && e.code === "RECEIPT_MISMATCH",
  );
  await assert.rejects(
    () => client.verifyNukeReceipt({ ...receipt, ciphertextSha256: "b".repeat(64) }, opts),
    (e) => e instanceof MrxrClientError && e.code === "RECEIPT_MISMATCH",
  );
  await assert.rejects(
    () => client.verifyNukeReceipt({ ...receipt, pullerKeyId: "other-key" }, opts),
    (e) => e instanceof MrxrClientError && e.code === "RECEIPT_MISMATCH",
  );

  // 5. Forged receipt from rogue Ed25519 key -> INVALID_SIGNATURE
  const rogue = new OfflinePuller(join(fx.baseDir, "rogue"), {
    allowIgnoredOwnership: true,
  });
  const forged = rogue.buildSignedReceipt({
    ingestId: receipt.ingestId,
    leaseId: receipt.leaseId,
    ciphertextSha256: receipt.ciphertextSha256,
    plaintextSha256: receipt.plaintextSha256,
  });
  await assert.rejects(
    () => client.verifyNukeReceipt(forged, opts),
    (e) => e instanceof MrxrClientError && e.code === "INVALID_SIGNATURE",
  );

  // 6. Small-order & non-canonical Ed25519 public keys + malformed field types
  const edIdentity = new Uint8Array(32);
  edIdentity[0] = 1;
  const edOrder2 = Buffer.from(`ec${"ff".repeat(30)}7f`, "hex");
  const edNonCanonY = Buffer.from("ff".repeat(31) + "7f", "hex");
  for (const badPub of [edIdentity, edOrder2, edNonCanonY]) {
    await assert.rejects(
      () => client.verifyNukeReceipt(receipt, { ...opts, pullerEd25519Pub: badPub }),
      (e) => e instanceof MrxrClientError && e.code === "INVALID_KEY",
    );
  }
  for (const badRec of [
    { ...receipt, v: true },
    { ...receipt, ackedAt: 1.5 },
    { ...receipt, pullerKeyId: "bad\u00e9" },
  ]) {
    await assert.rejects(
      () => client.verifyNukeReceipt(badRec, opts),
      (e) => e instanceof MrxrClientError && e.code === "INVALID_RECEIPT",
    );
  }

  // 7. Non-canonical signature scalar S >= L -> INVALID_RECEIPT
  const highSSig = Buffer.from(receipt.sig, "base64url");
  highSSig.fill(0xff, 32, 64);
  await assert.rejects(
    () => client.verifyNukeReceipt({ ...receipt, sig: highSSig.toString("base64url") }, opts),
    (e) => e instanceof MrxrClientError && e.code === "INVALID_RECEIPT",
  );

  // Client MUST still be uploaded_ephemeral after all failed attempts
  assert.equal(client.state, STATES.UPLOADED_EPHEMERAL);

  // 8. Valid receipt passes and transitions to verified_nuked
  const verified = await client.verifyNukeReceipt(receipt, opts);
  assert.equal(verified.ok, true);
  assert.equal(client.state, STATES.VERIFIED_NUKED);

  // 9. Replayed receipt fails closed (both on client state AND standalone seenReceiptHashes guard)
  await assert.rejects(
    () => client.verifyNukeReceipt(receipt, opts),
    (e) => e instanceof MrxrClientError && e.code === "RECEIPT_REPLAY",
  );
  const seen = new Set();
  await verifyPullAckReceipt(receipt, { ...opts, seenReceiptHashes: seen });
  await assert.rejects(
    () => verifyPullAckReceipt(receipt, { ...opts, seenReceiptHashes: seen }),
    (e) => e instanceof MrxrClientError && e.code === "RECEIPT_REPLAY",
  );
});

// ===========================================================================
// G4: Consent Gate (Zero Egress Before Opt-In) & Instant Revoke
// ===========================================================================

test("G4: zero bytes leave client before grantUploadConsent(); revokeClip() deletes server ciphertext and blocks pull (410 Gone)", async (t) => {
  const fx = await startStudioFixture(t);
  const sub = makeSubHash("g4-user");
  const uploadToken = signBearer(SHARED_SECRET, "studio", { sub, replayVideoOptIn: true }, 600);
  const revokeToken = signBearer(SHARED_SECRET, "studio-revoke", { sub }, 30);

  let fetchCalls = 0;
  const spyFetch = async (url, init) => {
    fetchCalls++;
    return globalThis.fetch(url, init);
  };

  const client = new MrxrBrowserClient({ profile: 2 });
  client.startLocalRecording();

  // Full-face ROI rects MUST be rejected immediately before buffering
  assert.throws(
    () =>
      client.pushRoiFrame({
        ptsUs: 0,
        roiRectsNorm: FULL_FACE_RECTS,
        tiles: makeSyntheticFrameTiles(2, 0),
      }),
    (e) => e instanceof MrxrClientError && e.code === "INVALID_ROI_RECTS",
  );

  // Record valid ROI tiles only
  for (let f = 0; f < 4; f++) {
    client.pushRoiFrame({
      ptsUs: Math.round((f * 1e6) / 30),
      roiRectsNorm: VALID_RECTS,
      tiles: makeSyntheticFrameTiles(2, f),
    });
  }
  const preview = await client.stopAndBuildPreview();
  assert.equal(fetchCalls, 0);
  assert.equal(client.bytesSent, 0);
  assert.equal(preview.consentGranted, false);

  // Attempting upload before explicit grantUploadConsent() fails closed with ZERO bytes sent
  await assert.rejects(
    () =>
      client.uploadClip({
        ingestUrl: fx.ingestUrl,
        bearerToken: uploadToken,
        origin: ORIGIN,
        allowLoopbackHttp: true,
        fetchImpl: spyFetch,
      }),
    (e) => e instanceof MrxrClientError && e.code === "CONSENT_REQUIRED",
  );
  assert.equal(fetchCalls, 0, "Zero network calls allowed before consent");
  assert.equal(client.bytesSent, 0);

  // confirmed: false is rejected
  assert.throws(
    () => client.grantUploadConsent({ confirmed: false }),
    (e) => e instanceof MrxrClientError && e.code === "CONSENT_REQUIRED",
  );

  // Explicit opt-in -> upload succeeds
  client.grantUploadConsent({ confirmed: true });
  const uploaded = await client.uploadClip({
    ingestUrl: fx.ingestUrl,
    bearerToken: uploadToken,
    origin: ORIGIN,
    allowLoopbackHttp: true,
    fetchImpl: spyFetch,
  });
  assert.equal(fetchCalls, 1);
  assert.equal(client.state, STATES.UPLOADED_EPHEMERAL);
  assert.equal(readdirSync(fx.clipsDir).length, 2); // .enc + .key present

  // Instant user revoke -> server immediately shreds ciphertext
  const revoked = await client.revokeClip({
    ingestUrl: fx.ingestUrl,
    revokeToken,
    origin: ORIGIN,
    revokedAt: Math.floor(Date.now() / 1000) + 1,
    allowLoopbackHttp: true,
    fetchImpl: spyFetch,
  });
  assert.equal(revoked.state, STATES.VERIFIED_NUKED);
  assert.equal(revoked.nukeProof.mode, "user_revoked");
  assert.equal(revoked.nukeProof.nukedCount, 1);
  assert.deepEqual(readdirSync(fx.clipsDir), [], "Server clips/ must be empty immediately after revoke");

  // Subsequent studio control-plane lease returns null & pull returns 410 Gone
  const leaseBody = JSON.stringify({ ingestId: uploaded.ingestId });
  const leaseRes = await fetch(`${fx.controlUrl}/control/lease`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...fx.puller.signControlHeaders({ method: "POST", path: "/control/lease", body: leaseBody }),
    },
    body: leaseBody,
  });
  assert.equal(leaseRes.status, 200);
  assert.equal((await leaseRes.json()).lease, null);

  const pullPath = `/control/pull/${uploaded.ingestId}?leaseId=${"0".repeat(32)}`;
  const pullRes = await fetch(`${fx.controlUrl}${pullPath}`, {
    headers: fx.puller.signControlHeaders({ method: "GET", path: pullPath }),
  });
  assert.equal(pullRes.status, 410);

  // Local-only revokeClip() from consent_preview wipes local state with zero network traffic
  const localClient = new MrxrBrowserClient({ profile: 2 });
  localClient.startLocalRecording();
  localClient.pushRoiFrame({ ptsUs: 0, roiRectsNorm: VALID_RECTS, tiles: makeSyntheticFrameTiles(2, 0) });
  await localClient.stopAndBuildPreview();
  const prevCalls = fetchCalls;
  const localRev = await localClient.revokeClip({ fetchImpl: spyFetch });
  assert.equal(localRev.localOnly, true);
  assert.equal(localClient.state, STATES.IDLE);
  assert.equal(fetchCalls, prevCalls);
});

// ===========================================================================
// G5: Strict Browser-Only Purity (< 20 KB, Zero node:* Imports)
// ===========================================================================

test("G5: mrxr_web_client.mjs has ZERO node:* imports / Node globals and size < 20 KB", () => {
  const src = readFileSync(CLIENT_MODULE_PATH, "utf8");
  const sizeBytes = Buffer.byteLength(src, "utf8");
  assert.ok(sizeBytes < 20 * 1024, `Expected < 20480 bytes, got ${sizeBytes}`);
  assert.ok(sizeBytes < 20000, `Expected < 20000 bytes, got ${sizeBytes}`);
  assert.equal(/node:/i.test(src), false, "Must have zero node:* references");
  assert.equal(/\bimport\s+/.test(src), false, "Must have zero static imports");
  assert.equal(/\brequire\s*\(/.test(src), false, "Must have zero require() calls");
  assert.equal(/\bprocess\./.test(src), false, "Must have zero process.* references");
  assert.equal(/\bBuffer\b/.test(src), false, "Must have zero Node Buffer references");
  assert.equal(evaluateRoiHygiene({ roiRectsNorm: VALID_RECTS }).ok, true);
  assert.equal(evaluateRoiHygiene({ roiRectsNorm: FULL_FACE_RECTS }).ok, false);
});

// ===========================================================================
// G6: Cross-Browser Fallback Check (Fail-Closed, Zero Silent Downgrade)
// ===========================================================================

test("G6: missing CompressionStream or WebCrypto X25519/Ed25519 fails closed cleanly without silent downgrade", async () => {
  let networkAttempts = 0;
  const spyFetch = async () => {
    networkAttempts++;
    throw new Error("Should never reach network on unsupported browser");
  };

  // 1. Missing CompressionStream (older Safari / WebView)
  const noCsEnv = {
    CompressionStream: undefined,
    DecompressionStream: globalThis.DecompressionStream,
    crypto: globalThis.crypto,
    fetch: spyFetch,
  };
  await assert.rejects(
    () => assertBrowserCapabilities(noCsEnv),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );
  const cNoCs = new MrxrBrowserClient({ profile: 2, env: noCsEnv });
  cNoCs.startLocalRecording();
  cNoCs.pushRoiFrame({ ptsUs: 0, roiRectsNorm: VALID_RECTS, tiles: makeSyntheticFrameTiles(2, 0) });
  await assert.rejects(
    () => cNoCs.stopAndBuildPreview(),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );

  // 2. Missing DecompressionStream
  await assert.rejects(
    () =>
      assertBrowserCapabilities({
        CompressionStream: globalThis.CompressionStream,
        DecompressionStream: undefined,
        crypto: globalThis.crypto,
      }),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );

  // 3. Browser where WebCrypto X25519 throws NotSupportedError (older Chrome/Safari/Firefox)
  const noX25519Env = {
    CompressionStream: globalThis.CompressionStream,
    DecompressionStream: globalThis.DecompressionStream,
    fetch: spyFetch,
    crypto: {
      getRandomValues: (arr) => globalThis.crypto.getRandomValues(arr),
      subtle: {
        ...globalThis.crypto.subtle,
        generateKey: async (alg, ...rest) => {
          if (alg?.name === "X25519") {
            const err = new Error("X25519 not supported in this browser");
            err.name = "NotSupportedError";
            throw err;
          }
          return globalThis.crypto.subtle.generateKey(alg, ...rest);
        },
        digest: (...a) => globalThis.crypto.subtle.digest(...a),
      },
    },
  };
  await assert.rejects(
    () => assertBrowserCapabilities(noX25519Env),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );
  await assert.rejects(
    () => sealMrxrEnvelope(new Uint8Array([1, 2, 3]), new Uint8Array(32), "a".repeat(32), { env: noX25519Env }),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );
  const cNoX = new MrxrBrowserClient({ profile: 2, env: noX25519Env });
  cNoX.startLocalRecording();
  cNoX.pushRoiFrame({ ptsUs: 0, roiRectsNorm: VALID_RECTS, tiles: makeSyntheticFrameTiles(2, 0) });
  await assert.rejects(
    () => cNoX.stopAndBuildPreview(),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );

  // 4. Missing crypto.subtle (non-secure HTTP context in browser)
  await assert.rejects(
    () =>
      assertBrowserCapabilities({
        CompressionStream: globalThis.CompressionStream,
        DecompressionStream: globalThis.DecompressionStream,
        crypto: { getRandomValues: (a) => globalThis.crypto.getRandomValues(a), subtle: undefined },
      }),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );

  // 4b. Browser where deflate-raw format is rejected or Ed25519 is unsupported
  await assert.rejects(
    () =>
      assertBrowserCapabilities({
        CompressionStream: class { constructor() { throw new TypeError("deflate-raw unsupported"); } },
        DecompressionStream: globalThis.DecompressionStream,
        crypto: globalThis.crypto,
      }),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );
  await assert.rejects(
    () =>
      assertBrowserCapabilities({
        CompressionStream: globalThis.CompressionStream,
        DecompressionStream: globalThis.DecompressionStream,
        crypto: {
          getRandomValues: (a) => globalThis.crypto.getRandomValues(a),
          subtle: {
            ...globalThis.crypto.subtle,
            generateKey: async (alg, ...rest) => {
              if (alg?.name === "Ed25519") throw new Error("Ed25519 unsupported");
              return globalThis.crypto.subtle.generateKey(alg, ...rest);
            },
            deriveBits: (...a) => globalThis.crypto.subtle.deriveBits(...a),
          },
        },
      }),
    (e) => e instanceof MrxrClientError && e.code === "UNSUPPORTED_BROWSER",
  );

  // 5. Bounded Web Stream decompression rejects decompression bombs cleanly
  const bigZeros = new Uint8Array(128 * 1024);
  const compBomb = await deflateRawWeb(bigZeros);
  await assert.rejects(
    () => inflateRawWebBounded(compBomb, 1024),
    (e) => e instanceof MrxrClientError && e.code === "DECOMPRESSION_BOMB",
  );

  assert.equal(networkAttempts, 0, "Unsupported browser must NEVER downgrade to network upload");
});
