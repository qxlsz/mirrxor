/**
 * Live Zero-Shim 3-Tier MRXR v1 E2E Privacy Loop Test Suite (S1-S8).
 *
 * Exercises all three unified tiers directly over real loopback HTTP with ZERO adapter shims:
 *   - Tier 1: experiments/mrxr_browser_client/mrxr_web_client.mjs (pure browser Web APIs)
 *   - Tier 2: tools/studio_ingest/{server,ephemeral_store,mrxr}.mjs (E4/V5/W2a hardened)
 *   - Tier 3: webapp/lib/{router,account,feedback,studio_revoke,signed}.mjs (single Vercel router)
 *
 * Run single-threaded with external TMPDIR:
 *   OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
 *     node --test --test-concurrency=1 experiments/mrxr_browser_client/test_3tier_live.mjs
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
  writeFileSync,
} from "node:fs";
import { createServer, request as httpRequest } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import * as tier1 from "./mrxr_web_client.mjs";
import * as serverMrxr from "../../tools/studio_ingest/mrxr.mjs";
import { OfflinePuller } from "../../tools/studio_ingest/ephemeral_store.mjs";
import { createStudioIngest } from "../../tools/studio_ingest/server.mjs";
import { dispatch } from "../../webapp/lib/router.mjs";
import { sign as signBearer } from "../../webapp/lib/signed.mjs";
import { createMemoryRevokeQueueStore } from "../../webapp/lib/studio_revoke.mjs";

const PUBLIC_HOST = "mirrxor.com";
const PUBLIC_ORIGIN = `https://${PUBLIC_HOST}`;
const SHARED_SECRET = "s".repeat(48);
const SESSION_SECRET = "g".repeat(48);
const DRAIN_SECRET = "d".repeat(48);

const VALID_RECTS = [
  [29163, 17039, 7209, 5570], // forehead: y+h <= 0.38
  [25100, 32440, 4915, 6881], // left_cheek: y>=0.46, y+h<=0.68, x+w<=0.48
  [35520, 32440, 4915, 6881], // right_cheek: y>=0.46, y+h<=0.68, x>=0.52
  [5243, 6554, 5243, 13107], // bg_ref: disjoint and outside V5 central facial bands
];

function makeSubHash(label) {
  return createHash("sha256").update(`google:${label}`).digest("base64url");
}

function makeTmpDir(t, prefix = "mrxr-3tier-live-") {
  const base = process.env.TMPDIR || tmpdir();
  mkdirSync(base, { recursive: true });
  const dir = mkdtempSync(join(base, prefix));
  chmodSync(dir, 0o700);
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function sleepMs(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function makeSyntheticFrameTiles(profileId, frameIdx, { asRgba = false } = {}) {
  const spec = tier1.PROFILES[profileId];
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

function makeFeedbackRedisDouble() {
  const db = new Map();
  async function exec([verb, _script, count, key1, key2, key3, op, value]) {
    assert.equal(verb, "EVAL");
    assert.equal(count, 3);
    const consent =
      db.get(key1) ??
      JSON.stringify({ numericTraceOptIn: false, replayVideoOptIn: false });
    if (op === "consent") {
      const f = JSON.parse(value);
      if (!f.numericTraceOptIn) {
        db.delete(key2);
        db.delete(key3);
      }
      if (f.numericTraceOptIn || f.replayVideoOptIn) db.set(key1, value);
      else db.delete(key1);
      return value;
    }
    if (op === "submit") {
      if (!JSON.parse(consent).numericTraceOptIn) return 0;
      db.set(key2, [value, ...(db.get(key2) || [])].slice(0, 50));
      return 1;
    }
    if (op === "history") {
      if (!JSON.parse(consent).numericTraceOptIn) return 0;
      return [db.get(key2) || [], db.get(key3) || []];
    }
    return consent;
  }
  return { exec, db };
}

function loopbackHttp({ port, method = "GET", path, headers = {}, body = null }) {
  return new Promise((resolve, reject) => {
    const req = httpRequest(
      {
        host: "127.0.0.1",
        port,
        method,
        path,
        agent: false,
        headers,
      },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          const buf = Buffer.concat(chunks);
          const text = buf.toString("utf8");
          let data = null;
          try {
            data = JSON.parse(text);
          } catch {}
          resolve({ status: res.statusCode, headers: res.headers, buf, text, data });
        });
      },
    );
    req.on("error", reject);
    if (body !== null && body !== undefined) {
      req.write(typeof body === "string" || Buffer.isBuffer(body) ? body : Buffer.from(body));
    }
    req.end();
  });
}

async function startTier2(
  t,
  {
    baseDir = null,
    ingestDir = null,
    archiveDir = null,
    puller = null,
    auditSalt = null,
    ingestPort = 0,
    controlPort = 0,
    extraEnv = {},
    clock = null,
    registerCleanup = true,
  } = {},
) {
  const dir = baseDir ?? makeTmpDir(t, "mrxr-t2-");
  const iDir = ingestDir ?? join(dir, "ingest");
  const aDir = archiveDir ?? join(dir, "archive");
  mkdirSync(iDir, { recursive: true, mode: 0o700 });
  const p =
    puller ??
    new OfflinePuller(aDir, {
      pullerKeyId: "studio-pull-2026q4",
      allowIgnoredOwnership: true,
      ...(clock ? { clock } : {}),
    });
  const salt = auditSalt ?? randomBytes(32);

  const env = {
    PUBLIC_ORIGIN,
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    STUDIO_INGEST_DIR: iDir,
    STUDIO_INGEST_HOST: "127.0.0.1",
    STUDIO_INGEST_PORT: String(ingestPort),
    STUDIO_CONTROL_HOST: "127.0.0.1",
    STUDIO_CONTROL_PORT: String(controlPort),
    STUDIO_MRXR_PULLER_X25519_PUB_HEX: p.x25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_ED25519_PUB_HEX: p.ed25519Pub.toString("hex"),
    STUDIO_MRXR_AUDIT_SALT_HEX: salt.toString("hex"),
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
    ...extraEnv,
  };
  const studio = createStudioIngest(env, clock ? { clock } : {});
  const addrs = await studio.listen();
  let closed = false;
  const close = async () => {
    if (closed) return;
    closed = true;
    await studio.close();
  };
  t.after(close);

  return {
    dir,
    ingestDir: iDir,
    clipsDir: join(iDir, "mrxr_staging", "clips"),
    stagingDir: join(iDir, "mrxr_staging"),
    archiveDir: aDir,
    puller: p,
    auditSalt: salt,
    studio,
    ingestPort: addrs.ingestAddress.port,
    controlPort: addrs.controlAddress.port,
    ingestUrl: `http://127.0.0.1:${addrs.ingestAddress.port}/ingest`,
    baseUrl: `http://127.0.0.1:${addrs.ingestAddress.port}`,
    controlUrl: `http://127.0.0.1:${addrs.controlAddress.port}`,
    close,
  };
}

async function startTier3(
  t,
  {
    studioIngestUrl,
    allowLoopbackHttp = true,
    clockSec = () => Math.floor(Date.now() / 1000),
    revokeQueue = createMemoryRevokeQueueStore(),
    feedbackDouble = makeFeedbackRedisDouble(),
    revokeOptions = {
      immediateAttempts: 1,
      immediateRetryDelayMs: 0,
      immediateTimeoutMs: 2500,
      baseBackoffSec: 1,
      maxBackoffSec: 60,
    },
    extraEnv = {},
  } = {},
) {
  const env = {
    PUBLIC_ORIGIN,
    GOOGLE_CLIENT_ID: "test-client",
    GOOGLE_CLIENT_SECRET: "test-google-secret",
    SESSION_SECRET,
    STUDIO_INGEST_URL: studioIngestUrl,
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    STUDIO_REVOKE_DRAIN_SECRET: DRAIN_SECRET,
    ...extraEnv,
  };

  const server = createServer((req, res) => {
    dispatch(req, res, {
      env,
      revokeQueue,
      allowLoopbackHttp,
      clockSec,
      revokeOptions,
      feedbackDb: feedbackDouble.exec,
    });
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;
  const close = () =>
    new Promise((resolve) => {
      server.closeAllConnections?.();
      server.close(resolve);
    });
  t.after(close);

  const makeSessionCookie = (profile) =>
    "mx_session=" + signBearer(SESSION_SECRET, "session", profile, 86400);

  const authHeaders = (cookie) => ({
    Host: PUBLIC_HOST,
    "X-Forwarded-Proto": "https",
    Origin: PUBLIC_ORIGIN,
    "Sec-Fetch-Site": "same-origin",
    Cookie: cookie,
  });

  return {
    port,
    baseUrl: `http://127.0.0.1:${port}`,
    env,
    revokeQueue,
    feedbackDouble,
    makeSessionCookie,
    authHeaders,
    close,
    postConsent(cookie, flags) {
      return loopbackHttp({
        port,
        method: "POST",
        path: "/api/feedback/consent",
        headers: {
          ...authHeaders(cookie),
          "Content-Type": "application/json",
        },
        body: JSON.stringify(flags),
      });
    },
    postIngestToken(cookie) {
      return loopbackHttp({
        port,
        method: "POST",
        path: "/api/auth/google/ingest-token",
        headers: {
          ...authHeaders(cookie),
          "Content-Type": "application/json",
        },
        body: "{}",
      });
    },
    postSubmitFeedback(cookie, payload) {
      return loopbackHttp({
        port,
        method: "POST",
        path: "/api/feedback/submit",
        headers: {
          ...authHeaders(cookie),
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });
    },
    getHistory(cookie) {
      return loopbackHttp({
        port,
        method: "GET",
        path: "/api/feedback/history",
        headers: authHeaders(cookie),
      });
    },
    postRevokeClip(cookie, body) {
      return loopbackHttp({
        port,
        method: "POST",
        path: "/api/studio/revoke-clip",
        headers: {
          ...authHeaders(cookie),
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      });
    },
    postDrain(body = {}, headers = {}) {
      return loopbackHttp({
        port,
        method: "POST",
        path: "/api/studio/revoke/drain",
        headers: {
          Host: PUBLIC_HOST,
          "X-Forwarded-Proto": "https",
          Origin: PUBLIC_ORIGIN,
          Authorization: `Bearer ${DRAIN_SECRET}`,
          "Content-Type": "application/json",
          ...headers,
        },
        body: JSON.stringify(body),
      });
    },
  };
}

async function controlFetch(puller, controlUrl, method, path, bodyObj = null) {
  const bodyStr = bodyObj === null ? "" : JSON.stringify(bodyObj);
  const headers = puller.signControlHeaders({ method, path, body: bodyStr });
  if (bodyStr) headers["Content-Type"] = "application/json";
  const res = await fetch(`${controlUrl}${path}`, {
    method,
    headers,
    ...(bodyStr ? { body: bodyStr } : {}),
  });
  const text = await res.text();
  let data = null;
  try {
    data = JSON.parse(text);
  } catch {}
  return { status: res.status, data, text };
}

async function pullAndAckOverHttp(puller, controlUrl, ingestId = null) {
  const leaseRes = await controlFetch(
    puller,
    controlUrl,
    "POST",
    "/control/lease",
    ingestId ? { ingestId } : {},
  );
  if (leaseRes.status !== 200 || !leaseRes.data?.lease) {
    return { leaseStatus: leaseRes.status, lease: null };
  }
  const lease = leaseRes.data.lease;
  const pullRes = await controlFetch(
    puller,
    controlUrl,
    "GET",
    `/control/pull/${lease.ingestId}?leaseId=${lease.leaseId}`,
  );
  assert.equal(pullRes.status, 200);
  const encBytes = Buffer.from(pullRes.data.encBase64, "base64");
  const keyBytes = Buffer.from(pullRes.data.keyBase64, "base64");
  const plaintext = await puller.decryptAndVerify({
    ingestId: lease.ingestId,
    keyBytes,
    encBytes,
    expectedCiphertextSha256: lease.ciphertextSha256,
    expectedPlaintextSha256: lease.plaintextSha256,
    shredShareWrapped: pullRes.data.meta.shredShareWrapped,
  });

  // Archive locally and record in puller's persistent archive index
  const archivePath = join(puller.archiveDir, `${lease.ingestId}.mrxr`);
  writeFileSync(archivePath, plaintext, { mode: 0o600 });
  puller._archiveIndex.set(lease.ingestId, {
    subRef: lease.subRef,
    archivedAt: Math.floor(puller._clock()),
  });
  puller._saveArchiveIndex();

  const receipt = puller.buildSignedReceipt({
    ingestId: lease.ingestId,
    leaseId: lease.leaseId,
    ciphertextSha256: lease.ciphertextSha256,
    plaintextSha256: lease.plaintextSha256,
  });
  const ackRes = await controlFetch(
    puller,
    controlUrl,
    "POST",
    "/control/ack-delete",
    receipt,
  );
  return {
    lease,
    plaintext,
    archivePath,
    receipt,
    ackStatus: ackRes.status,
    ackData: ackRes.data,
  };
}

async function recordAndUploadClip({
  ingestUrl,
  bearerToken,
  pullerX25519Pub,
  profile = 2,
  frameCount = 5,
  asRgba = false,
}) {
  const client = new tier1.MrxrBrowserClient({ profile });
  client.startLocalRecording();
  const originalFrames = [];
  for (let f = 0; f < frameCount; f++) {
    const tiles = makeSyntheticFrameTiles(profile, f, { asRgba });
    originalFrames.push(tier1.packRoiTilesToFrameBytes(tiles, profile));
    client.pushRoiFrame({
      ptsUs: Math.round((f * 1e6) / 30),
      roiRectsNorm: VALID_RECTS,
      tiles,
    });
  }
  const preview = await client.stopAndBuildPreview();
  client.grantUploadConsent({ confirmed: true });
  const upload = await client.uploadClip({
    ingestUrl,
    bearerToken,
    pullerX25519Pub,
    origin: PUBLIC_ORIGIN,
    allowLoopbackHttp: true,
  });
  return { client, preview, upload, originalFrames };
}

// ===========================================================================
// S1: Happy-Path Lossless 0.00 dB 3-Tier Roundtrip (Zero Shims, Live Token)
// ===========================================================================
test("S1: Happy-path lossless 0.00 dB 3-tier roundtrip with live Tier 3 ingest-token, Ed25519 receipt & zero residuals", async (t) => {
  const t2 = await startTier2(t);
  const t3 = await startTier3(t, { studioIngestUrl: t2.ingestUrl });

  const profile = {
    sub: makeSubHash("alice-s1"),
    name: "Alice S1",
    email: "alice-s1@example.com",
  };
  const cookie = t3.makeSessionCookie(profile);

  // Grant replay consent in Tier 3, then fetch a REAL live ingest token (M5 verified!)
  const consentRes = await t3.postConsent(cookie, {
    numericTraceOptIn: false,
    replayVideoOptIn: true,
  });
  assert.equal(consentRes.status, 200);
  const tokRes = await t3.postIngestToken(cookie);
  assert.equal(tokRes.status, 200);
  assert.equal(tokRes.data.url, t2.ingestUrl);

  for (const [profileId, asRgba] of [
    [1, false], // Profile A planar
    [2, true], // Profile B RGBA
  ]) {
    const rec = await recordAndUploadClip({
      ingestUrl: tokRes.data.url,
      bearerToken: tokRes.data.token,
      pullerX25519Pub: t2.puller.x25519Pub,
      profile: profileId,
      frameCount: 6,
      asRgba,
    });
    assert.equal(rec.client.state, tier1.STATES.UPLOADED_EPHEMERAL);

    // Ciphertext-only on disk, 0600 permissions, zero MRXR magic leakage
    const encPath = join(t2.clipsDir, `${rec.upload.ingestId}.enc`);
    const keyPath = join(t2.clipsDir, `${rec.upload.ingestId}.key`);
    assert.equal(statSync(encPath).mode & 0o777, 0o600);
    assert.equal(statSync(keyPath).mode & 0o777, 0o600);
    assert.equal(readFileSync(encPath).includes(Buffer.from("MRXR")), false);

    // Signed control-plane pull, decrypt, archive & ack-delete
    const pulled = await pullAndAckOverHttp(
      t2.puller,
      t2.controlUrl,
      rec.upload.ingestId,
    );
    assert.equal(pulled.ackStatus, 200);
    assert.equal(pulled.ackData.state, "NUKED");

    // Bit-exact 0.00 dB lossless reconstruction
    const decoded = await serverMrxr.decodeMrxr(pulled.plaintext);
    assert.equal(decoded.header.profile, profileId);
    assert.equal(decoded.header.frameCount, 6);
    const bpf = tier1.PROFILES[profileId].bytesPerFrame;
    let maxAbsErr = 0;
    let sqErr = 0;
    for (let f = 0; f < 6; f++) {
      const orig = rec.originalFrames[f];
      const recon = decoded.pixels.subarray(f * bpf, (f + 1) * bpf);
      for (let i = 0; i < bpf; i++) {
        const d = Math.abs(orig[i] - recon[i]);
        if (d > maxAbsErr) maxAbsErr = d;
        sqErr += d * d;
      }
    }
    assert.equal(maxAbsErr, 0);
    assert.equal(sqErr, 0);

    // Tier 1 verifies Ed25519 v2 pull-ack receipt -> VERIFIED_NUKED
    const verified = await rec.client.verifyNukeReceipt(pulled.receipt, {
      pullerEd25519Pub: t2.puller.ed25519Pub,
      pullerKeyId: t2.puller.pullerKeyId,
    });
    assert.equal(verified.ok, true);
    assert.equal(rec.client.state, tier1.STATES.VERIFIED_NUKED);
    assert.equal(verified.nukeProof.receiptHash, pulled.ackData.receiptHash);
  }

  // Zero residual staged files + healthy store + valid audit chain
  assert.deepEqual(readdirSync(t2.clipsDir), []);
  const health = await fetch(`${t2.baseUrl}/healthz`);
  assert.equal(health.status, 200);
  const auditRes = await controlFetch(
    t2.puller,
    t2.controlUrl,
    "POST",
    "/control/audit/verify",
  );
  assert.equal(auditRes.status, 200);
  assert.equal(auditRes.data.audit.openStaged, 0);
});

// ===========================================================================
// S2: Consent Withdrawal While Tier 2 Is UP
// ===========================================================================
test("S2: Consent withdrawal while Tier 2 is UP shreds staged & archived clips and refuses subsequent uploads", async (t) => {
  const t2 = await startTier2(t, { extraEnv: { STUDIO_MRXR_ONLY: "1" } });
  const t3 = await startTier3(t, { studioIngestUrl: t2.ingestUrl });

  const profile = {
    sub: makeSubHash("bob-s2"),
    name: "Bob S2",
    email: "bob-s2@example.com",
  };
  const cookie = t3.makeSessionCookie(profile);
  await t3.postConsent(cookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  const tokRes = await t3.postIngestToken(cookie);
  assert.equal(tokRes.status, 200);

  // Clip 1: pull & archive; Clip 2: leave staged on Tier 2
  const c1 = await recordAndUploadClip({
    ingestUrl: tokRes.data.url,
    bearerToken: tokRes.data.token,
    pullerX25519Pub: t2.puller.x25519Pub,
  });
  const pulled1 = await pullAndAckOverHttp(t2.puller, t2.controlUrl, c1.upload.ingestId);
  assert.equal(existsSync(pulled1.archivePath), true);

  const c2 = await recordAndUploadClip({
    ingestUrl: tokRes.data.url,
    bearerToken: tokRes.data.token,
    pullerX25519Pub: t2.puller.x25519Pub,
  });
  assert.equal(existsSync(join(t2.clipsDir, `${c2.upload.ingestId}.enc`)), true);

  // Withdraw consent via Tier 3 -> live POST /revoke -> 200 confirmed
  const wd = await t3.postConsent(cookie, {
    numericTraceOptIn: false,
    replayVideoOptIn: false,
  });
  assert.equal(wd.status, 200);
  assert.equal(wd.data.studioRevocation.status, "confirmed");
  assert.deepEqual(readdirSync(t2.clipsDir), []);

  // Puller fetches /control/revocations and deletes archived clip 1
  const revOrders = await controlFetch(
    t2.puller,
    t2.controlUrl,
    "GET",
    "/control/revocations",
  );
  assert.equal(revOrders.status, 200);
  const applied = t2.puller.applyRevocations(revOrders.data.revocations);
  assert.equal(applied.deletedCount, 1);
  assert.equal(existsSync(pulled1.archivePath), false);

  // Subsequent MRXR upload with old token -> 403 USER_REVOKED; raw mp4 -> 415 under STUDIO_MRXR_ONLY=1
  const retryMrxr = await fetch(t2.ingestUrl, {
    method: "POST",
    headers: {
      Origin: PUBLIC_ORIGIN,
      Authorization: `Bearer ${tokRes.data.token}`,
      "Content-Type": tier1.MRXR_MIME,
    },
    body: Buffer.from("MRXR"),
  });
  assert.equal(retryMrxr.status, 403);
  const retryMp4 = await fetch(t2.ingestUrl, {
    method: "POST",
    headers: {
      Origin: PUBLIC_ORIGIN,
      Authorization: `Bearer ${tokRes.data.token}`,
      "Content-Type": "video/mp4",
    },
    body: "raw-video",
  });
  assert.equal(retryMp4.status, 415);

  // Tier 3 refuses new ingest-token after withdrawal
  assert.equal((await t3.postIngestToken(cookie)).status, 403);
});

// ===========================================================================
// S3: Consent Withdrawal While Tier 2 Is DOWN (Durable Queue & Drain)
// ===========================================================================
test("S3: Consent withdrawal while Tier 2 is DOWN queues cleanly with zero PII leakage and drains idempotently", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-s3-");
  const t2 = await startTier2(t, { baseDir, registerCleanup: false });
  let clock = Math.floor(Date.now() / 1000);
  const t3 = await startTier3(t, {
    studioIngestUrl: t2.ingestUrl,
    clockSec: () => clock,
  });

  const profile = {
    sub: makeSubHash("carol-s3"),
    name: "Carol Private Name",
    email: "carol-secret-s3@example.com",
  };
  const cookie = t3.makeSessionCookie(profile);
  await t3.postConsent(cookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  const tokRes = await t3.postIngestToken(cookie);
  const c1 = await recordAndUploadClip({
    ingestUrl: tokRes.data.url,
    bearerToken: tokRes.data.token,
    pullerX25519Pub: t2.puller.x25519Pub,
  });
  assert.equal(existsSync(join(t2.clipsDir, `${c1.upload.ingestId}.enc`)), true);

  // Stop Tier 2 cleanly
  const savedPort = t2.ingestPort;
  await t2.close();

  // Withdraw while Tier 2 is DOWN -> 202 queued
  const wd = await t3.postConsent(cookie, {
    numericTraceOptIn: false,
    replayVideoOptIn: false,
  });
  assert.equal(wd.status, 202);
  assert.equal(wd.data.studioRevocation.status, "queued");
  assert.match(wd.data.studioRevocation.idempotencyKey, /^[0-9a-f]{64}$/);

  // Zero PII / secret leakage in durable queue snapshot
  const snapJson = JSON.stringify(t3.revokeQueue.snapshot());
  for (const forbidden of [
    profile.email,
    profile.name,
    "carol-s3",
    SHARED_SECRET,
    SESSION_SECRET,
    DRAIN_SECRET,
    tokRes.data.token,
  ]) {
    assert.equal(snapJson.includes(forbidden), false, `Queue leaked ${forbidden}`);
  }

  // Restart Tier 2 on the exact same port & storage dir
  const t2Up = await startTier2(t, {
    baseDir,
    ingestDir: t2.ingestDir,
    archiveDir: t2.archiveDir,
    puller: t2.puller,
    auditSalt: t2.auditSalt,
    ingestPort: savedPort,
    controlPort: 0,
  });

  // Advance Tier 3 clock past 1s backoff & drain
  clock += 5;
  const drain1 = await t3.postDrain();
  assert.equal(drain1.status, 200);
  assert.deepEqual(drain1.data, {
    ok: true,
    claimed: 1,
    delivered: 1,
    requeued: 0,
    deadLettered: 0,
    remaining: 0,
    deadLetterCount: 0,
  });
  assert.deepEqual(readdirSync(t2Up.clipsDir), []);

  // Repeat drain is idempotent
  const drain2 = await t3.postDrain();
  assert.equal(drain2.status, 200);
  assert.equal(drain2.data.claimed, 0);
});

// ===========================================================================
// S4: Stale PID Lock Recovery & Startup TTL Sweep
// ===========================================================================
test("S4: Stale PID lock recovery after simulated crash cleans orphan .part and TTL-sweeps expired clips", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-s4-");
  let storeClock = Math.floor(Date.now() / 1000);
  const t2 = await startTier2(t, {
    baseDir,
    clock: () => storeClock,
    extraEnv: { STUDIO_INGEST_TTL_SEC: "60", STUDIO_INGEST_LEASE_TTL_SEC: "30" },
    registerCleanup: false,
  });
  const t3 = await startTier3(t, { studioIngestUrl: t2.ingestUrl });

  const profile = {
    sub: makeSubHash("dave-s4"),
    name: "Dave S4",
    email: "dave-s4@example.com",
  };
  const cookie = t3.makeSessionCookie(profile);
  await t3.postConsent(cookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  const tokRes = await t3.postIngestToken(cookie);
  const c1 = await recordAndUploadClip({
    ingestUrl: tokRes.data.url,
    bearerToken: tokRes.data.token,
    pullerX25519Pub: t2.puller.x25519Pub,
  });

  await t2.close();

  // Plant dead PID lock + orphan .enc.part + advance clock past TTL
  writeFileSync(
    join(t2.stagingDir, ".store.lock"),
    JSON.stringify({ pid: 999999, createdAt: 1000, nonce: "dead" }),
    { mode: 0o600 },
  );
  writeFileSync(
    join(t2.clipsDir, `${randomBytes(16).toString("hex")}.enc.part`),
    randomBytes(128),
    { mode: 0o600 },
  );
  storeClock += 300;

  const t2Recovered = await startTier2(t, {
    baseDir,
    ingestDir: t2.ingestDir,
    archiveDir: t2.archiveDir,
    puller: t2.puller,
    auditSalt: t2.auditSalt,
    clock: () => storeClock,
    extraEnv: { STUDIO_INGEST_TTL_SEC: "60", STUDIO_INGEST_LEASE_TTL_SEC: "30" },
  });
  const lockObj = JSON.parse(readFileSync(join(t2.stagingDir, ".store.lock"), "utf8"));
  assert.equal(lockObj.pid, process.pid);
  assert.deepEqual(readdirSync(t2Recovered.clipsDir), []);

  const pullGone = await controlFetch(
    t2Recovered.puller,
    t2Recovered.controlUrl,
    "GET",
    `/control/pull/${c1.upload.ingestId}?leaseId=${"0".repeat(32)}`,
  );
  assert.equal(pullGone.status, 410);
});

// ===========================================================================
// S5: Zero-Egress Pre-Consent & Live Single-Clip Revoke via Tier 3 Proxy (M3a)
// ===========================================================================
test("S5: Zero-egress before consent and live single-clip revoke via Tier 3 POST /api/studio/revoke-clip (UP & DOWN)", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-s5-");
  const t2 = await startTier2(t, { baseDir, registerCleanup: false });
  let clock = Math.floor(Date.now() / 1000);
  const t3 = await startTier3(t, {
    studioIngestUrl: t2.ingestUrl,
    clockSec: () => clock,
  });

  const alice = {
    sub: makeSubHash("alice-s5"),
    name: "Alice S5",
    email: "alice-s5@example.com",
  };
  const bob = {
    sub: makeSubHash("bob-s5"),
    name: "Bob S5",
    email: "bob-s5@example.com",
  };
  const aliceCookie = t3.makeSessionCookie(alice);
  const bobCookie = t3.makeSessionCookie(bob);

  await t3.postConsent(aliceCookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  await t3.postConsent(bobCookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  const aliceTok = (await t3.postIngestToken(aliceCookie)).data;

  // Verify zero network egress before grantUploadConsent()
  let networkCalls = 0;
  const spyFetch = async (...args) => {
    networkCalls++;
    return fetch(...args);
  };
  const client1 = new tier1.MrxrBrowserClient({ profile: 2 });
  client1.startLocalRecording();
  for (let f = 0; f < 4; f++) {
    client1.pushRoiFrame({
      ptsUs: Math.round((f * 1e6) / 30),
      roiRectsNorm: VALID_RECTS,
      tiles: makeSyntheticFrameTiles(2, f),
    });
  }
  await client1.stopAndBuildPreview();
  await assert.rejects(
    () =>
      client1.uploadClip({
        ingestUrl: aliceTok.url,
        bearerToken: aliceTok.token,
        fetchImpl: spyFetch,
        allowLoopbackHttp: true,
      }),
    (e) => e instanceof tier1.MrxrClientError && e.code === "CONSENT_REQUIRED",
  );
  assert.equal(networkCalls, 0);
  assert.equal(client1.bytesSent, 0);

  // Grant consent & upload two clips C1 and C2 for Alice
  client1.grantUploadConsent({ confirmed: true });
  const up1 = await client1.uploadClip({
    ingestUrl: aliceTok.url,
    bearerToken: aliceTok.token,
    pullerX25519Pub: t2.puller.x25519Pub,
    origin: PUBLIC_ORIGIN,
    allowLoopbackHttp: true,
  });
  const c2 = await recordAndUploadClip({
    ingestUrl: aliceTok.url,
    bearerToken: aliceTok.token,
    pullerX25519Pub: t2.puller.x25519Pub,
    frameCount: 4,
  });

  // Bob CANNOT revoke Alice's clip via /api/studio/revoke-clip -> 403 fail-closed, 0 DLQ pollution
  const crossUser = await t3.postRevokeClip(bobCookie, { ingestId: up1.ingestId });
  assert.equal(crossUser.status, 403);
  assert.equal((await t3.revokeQueue.stats()).deadLetter, 0);
  assert.equal(existsSync(join(t2.clipsDir, `${up1.ingestId}.enc`)), true);

  // Standard fetch adapter over loopback http.request so Host & X-Forwarded-Proto
  // are transmitted verbatim (mirroring Vercel's HTTPS edge proxy in production).
  const proxyFetch = async (url, init = {}) => {
    const u = new URL(url);
    const res = await loopbackHttp({
      port: Number(u.port),
      method: init.method || "GET",
      path: u.pathname + u.search,
      headers: init.headers || {},
      body: init.body ?? null,
    });
    return {
      status: res.status,
      ok: res.status >= 200 && res.status < 300,
      async json() {
        if (res.data === null) throw new Error("Not JSON");
        return res.data;
      },
      async text() {
        return res.text;
      },
    };
  };

  // Alice revokes ONLY C1 directly via Tier 1 MrxrBrowserClient.revokeClip -> Tier 3 /api/studio/revoke-clip
  const rev1 = await client1.revokeClip({
    revokeProxyUrl: `${t3.baseUrl}/api/studio/revoke-clip`,
    headers: t3.authHeaders(aliceCookie),
    fetchImpl: proxyFetch,
    allowLoopbackHttp: true,
  });
  assert.equal(rev1.ok, true);
  assert.equal(client1.state, tier1.STATES.VERIFIED_NUKED);
  assert.equal(rev1.studioRevocation.status, "confirmed");
  assert.equal(existsSync(join(t2.clipsDir, `${up1.ingestId}.enc`)), false);
  // C2 (same user!) MUST remain untouched
  assert.equal(existsSync(join(t2.clipsDir, `${c2.upload.ingestId}.enc`)), true);

  // Now stop Tier 2 -> revoke C2 via Tier 1 -> Tier 3 proxy -> 202 queued -> restart Tier 2 & drain!
  const savedPort = t2.ingestPort;
  await t2.close();

  const rev2Queued = await c2.client.revokeClip({
    revokeProxyUrl: `${t3.baseUrl}/api/studio/revoke-clip`,
    headers: t3.authHeaders(aliceCookie),
    fetchImpl: proxyFetch,
    allowLoopbackHttp: true,
  });
  assert.equal(rev2Queued.ok, true);
  assert.equal(rev2Queued.queued, true);
  assert.equal(rev2Queued.studioRevocation.status, "queued");
  // Client honestly stays UPLOADED_EPHEMERAL until confirmed (never fakes VERIFIED_NUKED)
  assert.equal(c2.client.state, tier1.STATES.UPLOADED_EPHEMERAL);

  const t2Up = await startTier2(t, {
    baseDir,
    ingestDir: t2.ingestDir,
    archiveDir: t2.archiveDir,
    puller: t2.puller,
    auditSalt: t2.auditSalt,
    ingestPort: savedPort,
    controlPort: 0,
  });
  clock += 5;
  const drain = await t3.postDrain();
  assert.equal(drain.status, 200);
  assert.equal(drain.data.delivered, 1);
  assert.deepEqual(readdirSync(t2Up.clipsDir), []);
});

// ===========================================================================
// S6: Tampered Receipt, Cross-Clip Receipt, Non-Canonical Base64url & Replay
// ===========================================================================
test("S6: Tampered Ed25519 receipt, cross-clip receipt, non-canonical sig, and replay all rejected fail-closed", async (t) => {
  const t2 = await startTier2(t);
  const t3 = await startTier3(t, { studioIngestUrl: t2.ingestUrl });

  const profile = {
    sub: makeSubHash("eve-s6"),
    name: "Eve S6",
    email: "eve-s6@example.com",
  };
  const cookie = t3.makeSessionCookie(profile);
  await t3.postConsent(cookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  const tok = (await t3.postIngestToken(cookie)).data;

  const c1 = await recordAndUploadClip({
    ingestUrl: tok.url,
    bearerToken: tok.token,
    pullerX25519Pub: t2.puller.x25519Pub,
    frameCount: 4,
  });
  const c2 = await recordAndUploadClip({
    ingestUrl: tok.url,
    bearerToken: tok.token,
    pullerX25519Pub: t2.puller.x25519Pub,
    frameCount: 5,
  });

  const lease1 = (
    await controlFetch(t2.puller, t2.controlUrl, "POST", "/control/lease", {
      ingestId: c1.upload.ingestId,
    })
  ).data.lease;
  const r1 = t2.puller.buildSignedReceipt({
    ingestId: lease1.ingestId,
    leaseId: lease1.leaseId,
    ciphertextSha256: lease1.ciphertextSha256,
    plaintextSha256: lease1.plaintextSha256,
  });
  const pulled2 = await pullAndAckOverHttp(t2.puller, t2.controlUrl, c2.upload.ingestId);
  const r2 = pulled2.receipt;

  // 1. Tampered signature rejected by Tier 2 AND Tier 1
  const rawSig = Buffer.from(r1.sig, "base64url");
  rawSig[0] ^= 1;
  const tampered = { ...r1, sig: rawSig.toString("base64url") };
  const badAck = await controlFetch(t2.puller, t2.controlUrl, "POST", "/control/ack-delete", tampered);
  assert.ok(badAck.status >= 400 && badAck.status < 500);
  assert.equal(existsSync(join(t2.clipsDir, `${c1.upload.ingestId}.enc`)), true);
  await assert.rejects(
    () =>
      c1.client.verifyNukeReceipt(tampered, {
        pullerEd25519Pub: t2.puller.ed25519Pub,
        pullerKeyId: t2.puller.pullerKeyId,
      }),
    (e) => e.code === "INVALID_SIGNATURE",
  );

  // 2. Cross-clip receipt & wrong keyId -> RECEIPT_MISMATCH
  await assert.rejects(
    () =>
      c1.client.verifyNukeReceipt(r2, {
        pullerEd25519Pub: t2.puller.ed25519Pub,
        pullerKeyId: t2.puller.pullerKeyId,
      }),
    (e) => e.code === "RECEIPT_MISMATCH",
  );
  await assert.rejects(
    () =>
      c1.client.verifyNukeReceipt(r1, {
        pullerEd25519Pub: t2.puller.ed25519Pub,
        pullerKeyId: "wrong-key-id",
      }),
    (e) => e.code === "RECEIPT_MISMATCH",
  );

  // 3. Non-canonical padded base64url -> INVALID_RECEIPT
  await assert.rejects(
    () =>
      c1.client.verifyNukeReceipt(
        { ...r1, sig: r1.sig + "=" },
        {
          pullerEd25519Pub: t2.puller.ed25519Pub,
          pullerKeyId: t2.puller.pullerKeyId,
        },
      ),
    (e) => e.code === "INVALID_RECEIPT",
  );

  // 4. Genuine R1 succeeds, then replay fails with RECEIPT_REPLAY
  const okAck = await controlFetch(t2.puller, t2.controlUrl, "POST", "/control/ack-delete", r1);
  assert.equal(okAck.status, 200);
  await c1.client.verifyNukeReceipt(r1, {
    pullerEd25519Pub: t2.puller.ed25519Pub,
    pullerKeyId: t2.puller.pullerKeyId,
  });
  await assert.rejects(
    () =>
      c1.client.verifyNukeReceipt(r1, {
        pullerEd25519Pub: t2.puller.ed25519Pub,
        pullerKeyId: t2.puller.pullerKeyId,
      }),
    (e) => e.code === "RECEIPT_REPLAY",
  );
});

// ===========================================================================
// S7: Per-Account Concurrency Isolation & Auth Refusals on Drain/Revoke-Clip
// ===========================================================================
test("S7: Per-account concurrency flood yields 429 without starving others, and unauthenticated drain/revoke-clip refused", async (t) => {
  const t2 = await startTier2(t);
  const t3 = await startTier3(t, { studioIngestUrl: t2.ingestUrl });

  const floodProfile = { sub: makeSubHash("flood-s7"), name: "Flood", email: "f@example.com" };
  const otherProfile = { sub: makeSubHash("other-s7"), name: "Other", email: "o@example.com" };
  const floodCookie = t3.makeSessionCookie(floodProfile);
  const otherCookie = t3.makeSessionCookie(otherProfile);
  await t3.postConsent(floodCookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  await t3.postConsent(otherCookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  const floodTok = (await t3.postIngestToken(floodCookie)).data;
  const otherTok = (await t3.postIngestToken(otherCookie)).data;

  // Hold 4 slow in-flight uploads from flood account (per-account cap is 4)
  const slowReqs = [];
  for (let i = 0; i < 4; i++) {
    const req = httpRequest({
      host: "127.0.0.1",
      port: t2.ingestPort,
      method: "POST",
      path: "/ingest",
      agent: false,
      headers: {
        Origin: PUBLIC_ORIGIN,
        Authorization: `Bearer ${floodTok.token}`,
        "Content-Type": tier1.MRXR_MIME,
        "Content-Length": 4096,
      },
    });
    req.on("error", () => {});
    req.write(Buffer.from("MRXR"));
    slowReqs.push(req);
  }
  await sleepMs(60);

  try {
    // 5th upload from same flood account -> 429
    const fifth = await fetch(t2.ingestUrl, {
      method: "POST",
      headers: {
        Origin: PUBLIC_ORIGIN,
        Authorization: `Bearer ${floodTok.token}`,
        "Content-Type": tier1.MRXR_MIME,
      },
      body: Buffer.from("MRXR"),
    });
    assert.equal(fifth.status, 429);

    // Other account uploads cleanly without starvation
    const otherUpload = await recordAndUploadClip({
      ingestUrl: otherTok.url,
      bearerToken: otherTok.token,
      pullerX25519Pub: t2.puller.x25519Pub,
      frameCount: 3,
    });
    assert.equal(otherUpload.client.state, tier1.STATES.UPLOADED_EPHEMERAL);
  } finally {
    for (const r of slowReqs) r.destroy();
  }

  // Unauthenticated/wrong-method drain & revoke-clip refused fail-closed
  assert.equal((await t3.postDrain({}, { Authorization: "" })).status, 401);
  assert.equal((await t3.postDrain({}, { Authorization: "Bearer wrong" })).status, 401);
  assert.equal(
    (
      await loopbackHttp({
        port: t3.port,
        method: "GET",
        path: "/api/studio/revoke/drain",
        headers: { Host: PUBLIC_HOST, "X-Forwarded-Proto": "https" },
      })
    ).status,
    405,
  );
  assert.equal(
    (
      await loopbackHttp({
        port: t3.port,
        method: "GET",
        path: "/api/studio/revoke-clip",
        headers: { Host: PUBLIC_HOST, "X-Forwarded-Proto": "https" },
      })
    ).status,
    405,
  );
  assert.equal((await t3.postRevokeClip("", { ingestId: "a".repeat(32) })).status, 401);
  assert.equal((await t3.postRevokeClip(otherCookie, { ingestId: "../bad" })).status, 400);
  assert.equal(
    (await t3.postRevokeClip(otherCookie, { ingestId: "a".repeat(32), extra: 1 })).status,
    400,
  );
});

// ===========================================================================
// S8: Zero-Shim Verification of ALL 5 Fixed Cross-Tier Mismatches (M1-M5 -> READY)
// ===========================================================================
test("S8: All 5 cross-tier wire mismatches (M1-M5) resolved live with zero shims and zero security regressions", async (t) => {
  const baseDir = makeTmpDir(t, "mrxr-s8-");
  const t2 = await startTier2(t, { baseDir, registerCleanup: false });
  let t3Clock = Math.floor(Date.now() / 1000);
  const t3 = await startTier3(t, {
    studioIngestUrl: t2.ingestUrl,
    clockSec: () => t3Clock,
  });

  // --- M1: V5 bg_ref central-face ROI hygiene 100% parity between Tier 1 and Tier 2 ---
  const v5Cases = [
    ["bg_periocular_bleed", [16384, 25559, 6554, 3277]],
    ["bg_oral_bleed", [19660, 45875, 26214, 6553]],
    ["bg_nasal_bleed", [31000, 30000, 3277, 6554]],
  ];
  for (const [expectedReason, badBg] of v5Cases) {
    const rects = [...VALID_RECTS.slice(0, 3), badBg];
    const t1Eval = tier1.evaluateRoiHygiene({ roiRectsNorm: rects });
    const t2Eval = serverMrxr.evaluateRoiHygiene({ roiRectsNorm: rects });
    assert.equal(t1Eval.ok, false, `Tier 1 must reject ${expectedReason}`);
    assert.equal(t2Eval.ok, false, `Tier 2 must reject ${expectedReason}`);
    assert.ok(t1Eval.reasons.includes(expectedReason), `Tier 1 missing ${expectedReason}`);
    assert.deepEqual(t1Eval.reasons, t2Eval.reasons);

    // MrxrBrowserClient.pushRoiFrame fails closed locally before encoding/uploading
    const c = new tier1.MrxrBrowserClient({ profile: 2 });
    c.startLocalRecording();
    assert.throws(
      () =>
        c.pushRoiFrame({
          ptsUs: 0,
          roiRectsNorm: rects,
          tiles: makeSyntheticFrameTiles(2, 0),
        }),
      (e) => e instanceof tier1.MrxrClientError && e.code === "INVALID_ROI_RECTS",
    );
  }

  // --- M4: E4 2-share sealMrxrEnvelope direct interop with unmodified OfflinePuller ---
  const multiFrame = await tier1.encodeMrxrWeb({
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
    pixels: randomBytes(12 * tier1.PROFILES[1].bytesPerFrame),
  });
  const sealId = randomBytes(16).toString("hex");
  const sealed = await tier1.sealMrxrEnvelope(multiFrame, t2.puller.x25519Pub, sealId);
  assert.match(sealed.shredShareWrapped, /^[0-9a-f]+$/);
  // Direct bit-exact decrypt in Tier 2 E4 OfflinePuller with ZERO shims
  const plainDecrypted = await t2.puller.decryptAndVerify({
    ingestId: sealId,
    keyBytes: Buffer.from(sealed.keyBytes),
    encBytes: Buffer.from(sealed.encBytes),
    expectedCiphertextSha256: sealed.ciphertextSha256,
    expectedPlaintextSha256: sealed.plaintextSha256,
    shredShareWrapped: sealed.shredShareWrapped,
  });
  assert.deepEqual(plainDecrypted, Buffer.from(multiFrame));
  // E4 security invariant intact: omitting shredShareWrapped STILL fails closed
  await assert.rejects(
    () =>
      t2.puller.decryptAndVerify({
        ingestId: sealId,
        keyBytes: Buffer.from(sealed.keyBytes),
        encBytes: Buffer.from(sealed.encBytes),
        expectedCiphertextSha256: sealed.ciphertextSha256,
        expectedPlaintextSha256: sealed.plaintextSha256,
        shredShareWrapped: null,
      }),
    /shredShareWrapped/i,
  );

  // --- M5: studioURL allowLoopbackHttp symmetry (production HTTPS still strict) ---
  const prodProfile = { sub: makeSubHash("m5-user"), name: "M5", email: "m5@example.com" };
  const t3Strict = await startTier3(t, {
    studioIngestUrl: t2.ingestUrl,
    allowLoopbackHttp: false, // production default
  });
  const strictCookie = t3Strict.makeSessionCookie(prodProfile);
  await t3Strict.postConsent(strictCookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  assert.equal((await t3Strict.postIngestToken(strictCookie)).status, 503);

  const t3BadHost = await startTier3(t, {
    studioIngestUrl: "http://studio.example/ingest",
    allowLoopbackHttp: true, // non-loopback HTTP MUST STILL fail closed!
  });
  const badHostCookie = t3BadHost.makeSessionCookie(prodProfile);
  await t3BadHost.postConsent(badHostCookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  assert.equal((await t3BadHost.postIngestToken(badHostCookie)).status, 503);

  // --- M2: Delayed consent-withdrawal drain preserves post-re-consent clip while nuking pre-withdrawal clip ---
  const reProfile = { sub: makeSubHash("reconsent-m2"), name: "Re M2", email: "re-m2@example.com" };
  const reCookie = t3.makeSessionCookie(reProfile);
  await t3.postConsent(reCookie, { numericTraceOptIn: false, replayVideoOptIn: true });
  const oldTok = (await t3.postIngestToken(reCookie)).data;
  const oldClip = await recordAndUploadClip({
    ingestUrl: oldTok.url,
    bearerToken: oldTok.token,
    pullerX25519Pub: t2.puller.x25519Pub,
    frameCount: 4,
  });

  // Stop Tier 2, withdraw at t1 (queued in Redis with signed revokedAt = t1)
  const savedPort = t2.ingestPort;
  await t2.close();
  t3Clock = Math.floor(Date.now() / 1000);
  const queuedWd = await t3.postConsent(reCookie, {
    numericTraceOptIn: false,
    replayVideoOptIn: false,
  });
  assert.equal(queuedWd.status, 202);

  // Restart Tier 2, wait >1s so fresh re-consent token has iat = t2 > t1
  const t2Up = await startTier2(t, {
    baseDir,
    ingestDir: t2.ingestDir,
    archiveDir: t2.archiveDir,
    puller: t2.puller,
    auditSalt: t2.auditSalt,
    ingestPort: savedPort,
    controlPort: 0,
  });
  await sleepMs(1100);
  const reconsent = await t3.postConsent(reCookie, {
    numericTraceOptIn: false,
    replayVideoOptIn: true,
  });
  assert.equal(reconsent.status, 200);
  const freshTok = (await t3.postIngestToken(reCookie)).data;
  const newClip = await recordAndUploadClip({
    ingestUrl: freshTok.url,
    bearerToken: freshTok.token,
    pullerX25519Pub: t2Up.puller.x25519Pub,
    frameCount: 4,
  });

  // Wait >1s more and drain at t3 > t2 > t1
  await sleepMs(1100);
  t3Clock = Math.floor(Date.now() / 1000) + 10;
  const drainRes = await t3.postDrain();
  assert.equal(drainRes.status, 200);
  assert.equal(drainRes.data.delivered, 1);

  // Pre-withdrawal clip MUST be nuked; post-re-consent clip MUST survive & pull cleanly!
  assert.equal(existsSync(join(t2Up.clipsDir, `${oldClip.upload.ingestId}.enc`)), false);
  assert.equal(existsSync(join(t2Up.clipsDir, `${newClip.upload.ingestId}.enc`)), true);
  const pulledNew = await pullAndAckOverHttp(
    t2Up.puller,
    t2Up.controlUrl,
    newClip.upload.ingestId,
  );
  assert.equal(pulledNew.ackStatus, 200);

  // W2a invariant still holds: direct slow-clock revoke token WITHOUT claims.revokedAt clamps to claims.iat!
  const w2aSub = makeSubHash("w2a-check");
  const w2aUploadTok = signBearer(
    SHARED_SECRET,
    "studio",
    { sub: w2aSub, numericTraceOptIn: false, replayVideoOptIn: true },
    600,
  );
  const w2aRevokeTok = signBearer(SHARED_SECRET, "studio-revoke", { sub: w2aSub }, 30);
  const w2aRev = await fetch(`${t2Up.baseUrl}/revoke`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${w2aRevokeTok}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ revokedAt: Math.floor(Date.now() / 1000) - 5 }),
  });
  assert.equal(w2aRev.status, 200);
  const w2aRetry = await fetch(t2Up.ingestUrl, {
    method: "POST",
    headers: {
      Origin: PUBLIC_ORIGIN,
      Authorization: `Bearer ${w2aUploadTok}`,
      "Content-Type": tier1.MRXR_MIME,
    },
    body: Buffer.from("MRXR"),
  });
  assert.equal(w2aRetry.status, 403);

  // --- M3b: Partial withdrawal (numeric-only drop) deletes numeric history WITHOUT nuking replay clips ---
  const partialProfile = {
    sub: makeSubHash("liam-partial-m3"),
    name: "Liam M3",
    email: "liam-m3@example.com",
  };
  const partialCookie = t3.makeSessionCookie(partialProfile);
  await t3.postConsent(partialCookie, { numericTraceOptIn: true, replayVideoOptIn: true });
  assert.equal(
    (
      await t3.postSubmitFeedback(partialCookie, {
        estimatedBpm: 72,
        wearableBpm: 74,
        source: "watch",
        note: "baseline",
      })
    ).status,
    201,
  );
  const partialTok = (await t3.postIngestToken(partialCookie)).data;
  const replayClip = await recordAndUploadClip({
    ingestUrl: partialTok.url,
    bearerToken: partialTok.token,
    pullerX25519Pub: t2Up.puller.x25519Pub,
    frameCount: 4,
  });

  // Drop ONLY numericTraceOptIn while keeping replayVideoOptIn: true
  const dropNumeric = await t3.postConsent(partialCookie, {
    numericTraceOptIn: false,
    replayVideoOptIn: true,
  });
  assert.equal(dropNumeric.status, 200);
  assert.equal(dropNumeric.data.studioRevocation, undefined);
  // Local numeric feedback history MUST be deleted (403)
  assert.equal((await t3.getHistory(partialCookie)).status, 403);
  // Active replay clip on Studio MUST SURVIVE!
  assert.equal(existsSync(join(t2Up.clipsDir, `${replayClip.upload.ingestId}.enc`)), true);

  // Now drop replayVideoOptIn -> Studio /revoke fires & nukes the replay clip!
  const dropReplay = await t3.postConsent(partialCookie, {
    numericTraceOptIn: false,
    replayVideoOptIn: false,
  });
  assert.equal(dropReplay.status, 200);
  assert.equal(dropReplay.data.studioRevocation.status, "confirmed");
  assert.equal(existsSync(join(t2Up.clipsDir, `${replayClip.upload.ingestId}.enc`)), false);
});
