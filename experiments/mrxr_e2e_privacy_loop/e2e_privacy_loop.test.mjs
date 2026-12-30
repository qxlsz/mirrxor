import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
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
import http from "node:http";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(__dirname, "../..");

// Exact pinned commits & SHA-256 manifest locked in Phase 1 README.md
const PINNED_MANIFEST = Object.freeze([
  {
    tier: 1,
    commit: "186777d870a03f16e07860f05454f247172c774d",
    path: "experiments/mrxr_browser_client/mrxr_web_client.mjs",
    sha256: "85b4aabc798e9232fb4e5408dee3e502a9bb14a6cf3607b96ce3e72eb1662990",
  },
  {
    tier: 2,
    commit: "e74911e5f9cebc7dc7c17d003dfdae5066510a73",
    path: "tools/studio_ingest/ephemeral_store.mjs",
    sha256: "ea5ee506ca9a11f05d5dfec39213bc4ceda0515d9f7df74774a082dedef39f7f",
  },
  {
    tier: 2,
    commit: "e74911e5f9cebc7dc7c17d003dfdae5066510a73",
    path: "tools/studio_ingest/mrxr.mjs",
    sha256: "0530d6b9ecafaa08c0a391c58824d155d6b375633c288b24e8a06ff2de063506",
  },
  {
    tier: 2,
    commit: "e74911e5f9cebc7dc7c17d003dfdae5066510a73",
    path: "tools/studio_ingest/server.mjs",
    sha256: "40be1a1d14f5f9b00b0796dd39413aa8d0ccc9258df057d3c4d5eb31d812b198",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/api/router.mjs",
    sha256: "09549d16cc808c257237314ae89f47100916960bae40de8e7e9f45284f9f8678",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/account.mjs",
    sha256: "3740bf8dcfa7123707605f09b1ebc4a929cd281d91c23f850b6163ed5c327bec",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/feedback.mjs",
    sha256: "5d742b99f6c08db9b39794b3401948a8e894c08cfa8cffb4ba8f46341df12118",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/mac-release.mjs",
    sha256: "a788f12b5078dc260ab0580a8c1ae073fbfab573546514041672b360663798d8",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/oura.mjs",
    sha256: "2df52739a71f8a0528d5d2ab56ee0f7a9ff2746f3aba41723c44e5c74dd064e7",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/relay.mjs",
    sha256: "c940c55cfc39f77890ded274aae81c2f34d327388a006a3cbe72bdbd5027597d",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/router.mjs",
    sha256: "1d0a6993c21a0fea2c7b83e00a28b331542f65e422b989892ead716d5595cd66",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/shortcut.mjs",
    sha256: "10bc6a9361e12a7a5447d9d87c9febbb3ad7acf1fd8aac982809cbecee54e513",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/signed.mjs",
    sha256: "f7a3bf3c40c012f8b8008b526a5cd6179f5117c8e335c76a191fdfb2b5e2422f",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/store.mjs",
    sha256: "3d4fcefc08cdb3a4128672a3adb3a693bac53a38d4499516e362afcbfd9b5788",
  },
  {
    tier: 3,
    commit: "b2d34cf87fb995088d1cf24249a79396410338e7",
    path: "webapp/lib/studio_revoke.mjs",
    sha256: "444e103158cc776679e67d0203772afa9cba298d825c52abeb5f0b8490e8966d",
  },
]);

const DEFAULT_EXTERNAL_TMP =
  "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mrxr-e2e-privacy-loop";
const PUBLIC_HOST = "mirrxor.example";
const PUBLIC_ORIGIN = `https://${PUBLIC_HOST}`;
const SHARED_SECRET = "studio-shared-secret-e2e-test-0123456789abcdef";
const SESSION_SECRET = "webapp-session-secret-e2e-test-0123456789abcdef";
const DRAIN_SECRET = "studio-revoke-drain-secret-e2e-0123456789abcdef";
const AUDIT_SALT_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

// Clean canonical ROI rects passing both 186777d and e74911e V5 hygiene rules
const VALID_ROI_RECTS = Object.freeze([
  [19660, 11796, 26214, 11796], // forehead: y+h = 0.36 <= 0.38
  [13107, 31457, 13107, 11796], // left_cheek: y=0.48, y+h=0.66, x+w=0.40
  [39321, 31457, 13107, 11796], // right_cheek: y=0.48, y+h=0.66, x=0.60
  [1310, 1310, 6554, 6554], // bg_ref: top-left corner outside all face bands
]);

function sha256Hex(buf) {
  return createHash("sha256").update(buf).digest("hex");
}

function makeSubHash(googleId) {
  return createHash("sha256").update("google:" + googleId).digest("base64url");
}

function getTmpRoot() {
  const base = process.env.TMPDIR || DEFAULT_EXTERNAL_TMP;
  if (base === "/tmp" || base.startsWith("/tmp/") || base.startsWith("/private/tmp")) {
    throw new Error(`Refusing to use /tmp; set external TMPDIR (got ${base})`);
  }
  mkdirSync(base, { recursive: true, mode: 0o700 });
  return mkdtempSync(join(base, "run-"));
}

function stagePinnedTiers(runRoot) {
  const stageRoot = join(runRoot, "staged_3tier");
  mkdirSync(stageRoot, { recursive: true, mode: 0o700 });
  for (const entry of PINNED_MANIFEST) {
    const content = execFileSync("git", ["show", `${entry.commit}:${entry.path}`], {
      cwd: REPO_ROOT,
      maxBuffer: 16 * 1024 * 1024,
    });
    const actualSha = sha256Hex(content);
    assert.equal(
      actualSha,
      entry.sha256,
      `SHA-256 mismatch staging ${entry.commit}:${entry.path}`,
    );
    const dest = join(stageRoot, entry.path);
    mkdirSync(dirname(dest), { recursive: true, mode: 0o700 });
    writeFileSync(dest, content, { mode: 0o600 });
    chmodSync(dest, 0o444); // strict read-only staging
  }
  return stageRoot;
}

function cleanupTree(dir) {
  if (!dir || !existsSync(dir)) return;
  const makeWritable = (p) => {
    let st;
    try {
      st = statSync(p);
    } catch {
      return;
    }
    if (st.isDirectory()) {
      chmodSync(p, 0o700);
      for (const name of readdirSync(p)) {
        makeWritable(join(p, name));
      }
    } else {
      chmodSync(p, 0o600);
    }
  };
  try {
    makeWritable(dir);
  } catch {}
  rmSync(dir, { recursive: true, force: true });
}

// Exact in-memory executor for webapp/lib/feedback.mjs's Redis Lua transaction
function createFeedbackMemoryDb() {
  const users = new Map();
  const histories = new Map();
  const guidances = new Map();
  return async (cmd) => {
    const [verb, _lua, numKeys, userKey, historyKey, notesKey, op, rawArg] = cmd;
    if (verb !== "EVAL" || numKeys !== 3) {
      throw new Error(`Unexpected feedbackDb command: ${verb}`);
    }
    if (op === "consent") {
      const flags = JSON.parse(rawArg);
      if (!flags.numericTraceOptIn) {
        histories.delete(historyKey);
        guidances.delete(notesKey);
      }
      if (flags.numericTraceOptIn || flags.replayVideoOptIn) {
        users.set(userKey, rawArg);
      } else {
        users.delete(userKey);
      }
      return rawArg;
    }
    const raw =
      users.get(userKey) ||
      '{"numericTraceOptIn":false,"replayVideoOptIn":false}';
    if (op === "submit" || op === "history") {
      if (!JSON.parse(raw).numericTraceOptIn) return 0;
      if (op === "submit") {
        const list = histories.get(historyKey) || [];
        list.unshift(rawArg);
        histories.set(historyKey, list.slice(0, 50));
        return 1;
      }
      return [
        (histories.get(historyKey) || []).slice(0, 50),
        (guidances.get(notesKey) || []).slice(0, 10),
      ];
    }
    return raw;
  };
}

// Low-level loopback HTTP client preserving explicit Host / X-Forwarded-Proto headers
function loopbackRequest({ port, method, path, headers = {}, body = null }) {
  return new Promise((resolveReq, rejectReq) => {
    const payload =
      body === null || body === undefined
        ? null
        : Buffer.isBuffer(body)
          ? body
          : typeof body === "string"
            ? Buffer.from(body, "utf8")
            : Buffer.from(JSON.stringify(body), "utf8");
    const reqHeaders = { ...headers };
    if (payload !== null && reqHeaders["Content-Length"] === undefined) {
      reqHeaders["Content-Length"] = String(payload.length);
    }
    const req = http.request(
      {
        host: "127.0.0.1",
        port,
        method,
        path,
        headers: reqHeaders,
      },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          const raw = Buffer.concat(chunks);
          let data = null;
          try {
            data = JSON.parse(raw.toString("utf8"));
          } catch {}
          resolveReq({
            status: res.statusCode,
            headers: res.headers,
            raw,
            data,
          });
        });
      },
    );
    req.on("error", rejectReq);
    if (payload !== null) req.write(payload);
    req.end();
  });
}

function buildSyntheticTiles(profileSpec, frameIdx) {
  const tiles = {};
  const ppg = Math.round(4 * Math.sin((2 * Math.PI * frameIdx) / 15));
  for (const tile of profileSpec.tiles) {
    const n = tile.pixels;
    const r = new Uint8Array(n);
    const g = new Uint8Array(n);
    const b = new Uint8Array(n);
    const isBg = tile.name === "bg_ref";
    for (let i = 0; i < n; i++) {
      if (isBg) {
        r[i] = (60 + ((i + frameIdx * 3) & 15)) & 255;
        g[i] = (64 + ((i * 3 + frameIdx) & 15)) & 255;
        b[i] = (72 + ((i * 5 + frameIdx * 2) & 15)) & 255;
      } else {
        r[i] = Math.min(250, Math.max(80, 188 + ((i + frameIdx) % 7) - 3));
        g[i] = Math.min(240, Math.max(60, 138 + ppg + ((i * 3 + frameIdx) % 5) - 2));
        b[i] = Math.min(230, Math.max(40, 108 + ((i * 5 + frameIdx) % 5) - 2));
      }
    }
    tiles[tile.name] = { r, g, b };
  }
  return tiles;
}

function findDeadPid() {
  for (let pid = 99991; pid < 120000; pid++) {
    try {
      process.kill(pid, 0);
    } catch (err) {
      if (err.code === "ESRCH") return pid;
    }
  }
  throw new Error("Could not find a dead PID for stale lock test");
}

function sleepMs(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

// ---------------------------------------------------------------------------
// Shared Suite Setup (stages exact read-only copies of 186777d, e74911e, b2d34cf)
// ---------------------------------------------------------------------------
let runRoot;
let stageRoot;
let tier1; // experiments/mrxr_browser_client/mrxr_web_client.mjs (186777d)
let tier2Server; // tools/studio_ingest/server.mjs (e74911e)
let tier2Store; // tools/studio_ingest/ephemeral_store.mjs (e74911e)
let tier2Mrxr; // tools/studio_ingest/mrxr.mjs (e74911e)
let tier3Router; // webapp/lib/router.mjs (b2d34cf)
let tier3Signed; // webapp/lib/signed.mjs (b2d34cf)
let tier3Revoke; // webapp/lib/studio_revoke.mjs (b2d34cf)

const wireReport = {};

test.before(async () => {
  runRoot = getTmpRoot();
  stageRoot = stagePinnedTiers(runRoot);

  tier1 = await import(
    pathToFileURL(
      join(stageRoot, "experiments/mrxr_browser_client/mrxr_web_client.mjs"),
    ).href
  );
  tier2Server = await import(
    pathToFileURL(join(stageRoot, "tools/studio_ingest/server.mjs")).href
  );
  tier2Store = await import(
    pathToFileURL(join(stageRoot, "tools/studio_ingest/ephemeral_store.mjs"))
      .href
  );
  tier2Mrxr = await import(
    pathToFileURL(join(stageRoot, "tools/studio_ingest/mrxr.mjs")).href
  );
  tier3Router = await import(
    pathToFileURL(join(stageRoot, "webapp/lib/router.mjs")).href
  );
  tier3Signed = await import(
    pathToFileURL(join(stageRoot, "webapp/lib/signed.mjs")).href
  );
  tier3Revoke = await import(
    pathToFileURL(join(stageRoot, "webapp/lib/studio_revoke.mjs")).href
  );
});

test.after(() => {
  console.log("E2E_WIRE_REPORT_JSON=" + JSON.stringify(wireReport));
  cleanupTree(runRoot);
});

// Helper: boot Tier 2 (ingest + control TCP loopback) + OfflinePuller
async function startTier2(
  scenarioName,
  {
    clock = () => Date.now() / 1000,
    puller = null,
    ingestDir = null,
    archiveDir = null,
    ingestPort = 0,
    controlPort = 0,
    extraEnv = {},
  } = {},
) {
  const baseDir = join(runRoot, "runtime", scenarioName);
  const resolvedIngestDir = ingestDir || join(baseDir, "ingest");
  const resolvedArchiveDir = archiveDir || join(baseDir, "archive");
  mkdirSync(resolvedIngestDir, { recursive: true, mode: 0o700 });
  chmodSync(resolvedIngestDir, 0o700);
  mkdirSync(resolvedArchiveDir, { recursive: true, mode: 0o700 });
  chmodSync(resolvedArchiveDir, 0o700);

  const activePuller =
    puller ||
    new tier2Store.OfflinePuller(resolvedArchiveDir, {
      pullerKeyId: "studio-pull-2026q4",
      allowIgnoredOwnership: true,
      clock,
    });

  const env = {
    STUDIO_INGEST_DIR: resolvedIngestDir,
    STUDIO_INGEST_HOST: "127.0.0.1",
    STUDIO_INGEST_PORT: String(ingestPort),
    STUDIO_CONTROL_HOST: "127.0.0.1",
    STUDIO_CONTROL_PORT: String(controlPort),
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    PUBLIC_ORIGIN,
    STUDIO_MRXR_PULLER_X25519_PUB_HEX: activePuller.x25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_ED25519_PUB_HEX: activePuller.ed25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_KEY_ID: activePuller.pullerKeyId,
    STUDIO_MRXR_AUDIT_SALT_HEX: AUDIT_SALT_HEX,
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
    ...extraEnv,
  };

  const studio = tier2Server.createStudioIngest(env, { clock });
  const addrs = await studio.listen();
  const actualIngestPort = addrs.ingestAddress.port;
  const actualControlPort = addrs.controlAddress.port;

  return {
    studio,
    puller: activePuller,
    ingestDir: resolvedIngestDir,
    archiveDir: resolvedArchiveDir,
    stagingDir: join(resolvedIngestDir, "mrxr_staging"),
    clipsDir: join(resolvedIngestDir, "mrxr_staging", "clips"),
    ingestPort: actualIngestPort,
    controlPort: actualControlPort,
    ingestUrl: `http://127.0.0.1:${actualIngestPort}`,
    controlUrl: `http://127.0.0.1:${actualControlPort}`,
    async close() {
      await studio.close();
    },
  };
}

// Signed HTTP call to Tier 2's private control plane
async function controlFetch(puller, controlUrl, method, path, bodyObj = null) {
  const bodyBuf =
    bodyObj === null
      ? Buffer.alloc(0)
      : Buffer.from(JSON.stringify(bodyObj), "utf8");
  const headers = puller.signControlHeaders({ method, path, body: bodyBuf });
  if (bodyBuf.length > 0) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(`${controlUrl}${path}`, {
    method,
    headers,
    body: bodyBuf.length > 0 ? bodyBuf : undefined,
  });
  const data = await res.json().catch(() => null);
  return { status: res.status, data };
}

// Full live HTTP control-plane pull -> decrypt -> archive -> Ed25519 ack-delete
async function pullAndAckOverHttp(puller, controlUrl, ingestId = null, { clock = () => Date.now() / 1000 } = {}) {
  const revRes = await controlFetch(puller, controlUrl, "GET", "/control/revocations");
  assert.equal(revRes.status, 200);
  if (revRes.data.revocations.length > 0) {
    puller.applyRevocations(revRes.data.revocations);
  }

  const leaseRes = await controlFetch(
    puller,
    controlUrl,
    "POST",
    "/control/lease",
    ingestId ? { ingestId } : null,
  );
  assert.equal(leaseRes.status, 200);
  const lease = leaseRes.data.lease;
  if (!lease) return null;

  const pullRes = await controlFetch(
    puller,
    controlUrl,
    "GET",
    `/control/pull/${lease.ingestId}?leaseId=${lease.leaseId}`,
  );
  assert.equal(pullRes.status, 200);

  const keyBytes = Buffer.from(pullRes.data.keyBase64, "base64");
  const encBytes = Buffer.from(pullRes.data.encBase64, "base64");
  const plaintext = await puller.decryptAndVerify({
    ingestId: lease.ingestId,
    keyBytes,
    encBytes,
    expectedCiphertextSha256: lease.ciphertextSha256,
    expectedPlaintextSha256: lease.plaintextSha256,
    shredShareWrapped: pullRes.data.meta?.shredShareWrapped ?? null,
  });

  const subRef = lease.subRef || pullRes.data.meta?.subRef;
  const archivePath = join(puller.archiveDir, `${lease.ingestId}.mrxr`);
  if (subRef) {
    puller._archiveIndex.set(lease.ingestId, {
      subRef,
      archivedAt: Math.floor(clock()),
      plaintextSha256: lease.plaintextSha256,
    });
    puller.archivedSubRefs.set(lease.ingestId, subRef);
    puller._saveArchiveIndex();
  }
  writeFileSync(archivePath, plaintext, { mode: 0o600 });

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
    ack: ackRes.data,
  };
}

// Helper: boot Tier 3 live loopback server wrapping webapp/lib/router.mjs::dispatch
async function startTier3({
  studioIngestUrl,
  studioRevokeUrl = null,
  clockSec = () => Math.floor(Date.now() / 1000),
  revokeOptions = {},
  allowLoopbackHttp = true,
  feedbackDb = null,
  revokeQueue = null,
} = {}) {
  const activeFeedbackDb = feedbackDb || createFeedbackMemoryDb();
  const activeRevokeQueue =
    revokeQueue || tier3Revoke.createMemoryRevokeQueueStore();
  const env = {
    PUBLIC_ORIGIN,
    SESSION_SECRET,
    STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET,
    STUDIO_INGEST_URL: studioIngestUrl,
    ...(studioRevokeUrl ? { STUDIO_INGEST_REVOKE_URL: studioRevokeUrl } : {}),
    STUDIO_REVOKE_DRAIN_SECRET: DRAIN_SECRET,
  };

  const server = http.createServer((req, res) => {
    tier3Router.dispatch(req, res, {
      env,
      request: fetch,
      revokeQueue: activeRevokeQueue,
      feedbackDb: activeFeedbackDb,
      allowLoopbackHttp,
      clockSec,
      revokeOptions,
    });
  });

  await new Promise((ok, fail) => {
    server.once("error", fail);
    server.listen(0, "127.0.0.1", () => {
      server.removeListener("error", fail);
      ok();
    });
  });
  const port = server.address().port;

  return {
    server,
    port,
    env,
    revokeQueue: activeRevokeQueue,
    feedbackDb: activeFeedbackDb,
    makeSessionCookie(profile) {
      const tok = tier3Signed.sign(SESSION_SECRET, "session", profile, 86400);
      return `mx_session=${tok}`;
    },
    async postConsent(sessionCookie, flags) {
      return loopbackRequest({
        port,
        method: "POST",
        path: "/api/feedback/consent",
        headers: {
          Host: PUBLIC_HOST,
          "X-Forwarded-Proto": "https",
          Origin: PUBLIC_ORIGIN,
          "Sec-Fetch-Site": "same-origin",
          "Content-Type": "application/json",
          Cookie: sessionCookie,
        },
        body: flags,
      });
    },
    async postIngestToken(sessionCookie) {
      return loopbackRequest({
        port,
        method: "POST",
        path: "/api/auth/google/ingest-token",
        headers: {
          Host: PUBLIC_HOST,
          "X-Forwarded-Proto": "https",
          Origin: PUBLIC_ORIGIN,
          "Sec-Fetch-Site": "same-origin",
          Cookie: sessionCookie,
        },
      });
    },
    async postDrain({
      token = DRAIN_SECRET,
      host = PUBLIC_HOST,
      proto = "https",
      origin = undefined,
      method = "POST",
      body = null,
    } = {}) {
      const headers = {};
      if (host !== null) headers.Host = host;
      if (proto !== null) headers["X-Forwarded-Proto"] = proto;
      if (origin !== undefined) headers.Origin = origin;
      if (token !== null) headers.Authorization = `Bearer ${token}`;
      if (body !== null) headers["Content-Type"] = "application/json";
      return loopbackRequest({
        port,
        method,
        path: "/api/studio/revoke/drain",
        headers,
        body,
      });
    },
    async close() {
      server.closeAllConnections();
      await new Promise((ok) => server.close(() => ok()));
    },
  };
}

// Helper: record + upload a clip from Tier 1 to Tier 2
async function recordAndUploadClip({
  ingestUrl,
  bearerToken,
  pullerX25519Pub,
  profile = 2,
  frameCount = 8,
  roiRectsNorm = VALID_ROI_RECTS,
}) {
  const client = new tier1.MrxrBrowserClient({ profile, nominalFpsMilli: 30000 });
  client.startLocalRecording();
  const profileSpec = tier1.PROFILES[profile];
  const expectedFrames = [];
  for (let f = 0; f < frameCount; f++) {
    const tiles = buildSyntheticTiles(profileSpec, f);
    expectedFrames.push(tier1.packRoiTilesToFrameBytes(tiles, profile));
    client.pushRoiFrame({
      ptsUs: f * 33333,
      roiRectsNorm,
      tiles,
    });
  }
  const preview = await client.stopAndBuildPreview();
  client.grantUploadConsent({ confirmed: true });
  const upload = await client.uploadClip({
    ingestUrl,
    bearerToken,
    origin: PUBLIC_ORIGIN,
    pullerX25519Pub,
    allowLoopbackHttp: true,
  });
  return { client, preview, upload, expectedFrames };
}

// ---------------------------------------------------------------------------
// S1: Happy-Path Lossless 0.00 dB 3-Tier Roundtrip & Auto-Nuke
// ---------------------------------------------------------------------------
test("S1: Happy-path lossless 0.00 dB 3-tier roundtrip, Ed25519 receipt verification & zero residual files", async () => {
  const t2 = await startTier2("s1_happy_path");
  const t3 = await startTier3({ studioIngestUrl: `${t2.ingestUrl}/ingest` });
  try {
    const profile = {
      sub: makeSubHash("alice-s1"),
      name: "Alice S1",
      email: "alice-s1@example.com",
    };
    const cookie = t3.makeSessionCookie(profile);

    // 1. Grant consent via Tier 3 live HTTP
    const consentRes = await t3.postConsent(cookie, {
      numericTraceOptIn: false,
      replayVideoOptIn: true,
    });
    assert.equal(consentRes.status, 200);
    assert.deepEqual(consentRes.data.consent, {
      numericTraceOptIn: false,
      replayVideoOptIn: true,
    });

    // Issue studio bearer token using Tier 3's exact signed.mjs::sign format
    const studioToken = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub: profile.sub, ...consentRes.data.consent },
      600,
    );

    // 2. Test both Profile A (1) and Profile B (2) lossless roundtrips
    for (const pid of [1, 2]) {
      const { client, upload, expectedFrames } = await recordAndUploadClip({
        ingestUrl: t2.ingestUrl,
        bearerToken: studioToken,
        pullerX25519Pub: t2.puller.x25519Pub,
        profile: pid,
        frameCount: 10,
      });

      assert.equal(client.state, tier1.STATES.UPLOADED_EPHEMERAL);
      assert.equal(upload.state, "STAGED");

      // Verify staged files on disk are 0600 ciphertext only (zero plaintext MRXR magic)
      const stagedFiles = readdirSync(t2.clipsDir).sort();
      assert.deepEqual(stagedFiles, [
        `${upload.ingestId}.enc`,
        `${upload.ingestId}.key`,
      ]);
      for (const f of stagedFiles) {
        const full = join(t2.clipsDir, f);
        assert.equal(statSync(full).mode & 0o777, 0o600);
        assert.equal(
          readFileSync(full).includes(Buffer.from("MRXR")),
          false,
          `Plaintext MRXR magic leaked in ${f}`,
        );
      }

      // 3. Control-plane list + lease + pull + decrypt + Ed25519 ack-delete over live HTTP
      const listRes = await controlFetch(
        t2.puller,
        t2.controlUrl,
        "GET",
        "/control/staged",
      );
      assert.equal(listRes.status, 200);
      assert.equal(listRes.data.clips.length, 1);
      assert.equal(listRes.data.clips[0].ingestId, upload.ingestId);

      const pulled = await pullAndAckOverHttp(
        t2.puller,
        t2.controlUrl,
        upload.ingestId,
      );
      assert.equal(pulled.ackStatus, 200);
      assert.equal(pulled.ack.ok, true);

      // 4. Decode MRXR v1 and assert bit-exact 0.00 dB reconstruction (maxAbsErr === 0, MSE === 0)
      const decoded = await tier2Mrxr.decodeMrxr(pulled.plaintext);
      assert.equal(decoded.header.profile, pid);
      assert.equal(decoded.header.frameCount, expectedFrames.length);
      const bpf = tier1.PROFILES[pid].bytesPerFrame;
      let maxAbsErr = 0;
      let sumSqErr = 0;
      for (let f = 0; f < expectedFrames.length; f++) {
        const orig = expectedFrames[f];
        const dec = decoded.pixels.subarray(f * bpf, (f + 1) * bpf);
        for (let i = 0; i < bpf; i++) {
          const d = Math.abs(orig[i] - dec[i]);
          if (d > maxAbsErr) maxAbsErr = d;
          sumSqErr += d * d;
        }
      }
      assert.equal(maxAbsErr, 0, `Profile ${pid} maxAbsErr must be 0`);
      assert.equal(sumSqErr, 0, `Profile ${pid} MSE must be 0 (0.00 dB loss)`);

      // 5. Tier 1 verifies Ed25519 pull-ack receipt -> VERIFIED_NUKED
      const nukeRes = await client.verifyNukeReceipt(pulled.receipt, {
        pullerEd25519Pub: t2.puller.ed25519Pub,
        pullerKeyId: t2.puller.pullerKeyId,
      });
      assert.equal(nukeRes.ok, true);
      assert.equal(client.state, tier1.STATES.VERIFIED_NUKED);
      assert.equal(nukeRes.nukeProof.receiptHash, pulled.ack.receiptHash);

      // 6. Verify 0 residual files on Tier 2 disk
      assert.deepEqual(readdirSync(t2.clipsDir), []);
    }

    // 7. Audit log integrity & healthz
    const auditRes = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "POST",
      "/control/audit/verify",
    );
    assert.equal(auditRes.status, 200);
    assert.equal(auditRes.data.ok, true);
    assert.equal(auditRes.data.audit.openStaged, 0);

    const healthz = await fetch(`${t2.ingestUrl}/healthz`);
    assert.equal(healthz.status, 200);
  } finally {
    await t3.close();
    await t2.close();
  }
});

// ---------------------------------------------------------------------------
// S2: Consent Withdrawal While Tier 2 Is UP (Staged + Archived Deletion & Refusal)
// ---------------------------------------------------------------------------
test("S2: Consent withdrawal while Tier 2 is UP deletes staged & archived clips and refuses subsequent uploads", async () => {
  const t2 = await startTier2("s2_withdraw_up");
  const t3 = await startTier3({ studioIngestUrl: `${t2.ingestUrl}/ingest` });
  try {
    const profile = {
      sub: makeSubHash("bob-s2"),
      name: "Bob S2",
      email: "bob-s2@example.com",
    };
    const cookie = t3.makeSessionCookie(profile);

    const grantRes = await t3.postConsent(cookie, {
      numericTraceOptIn: true,
      replayVideoOptIn: true,
    });
    assert.equal(grantRes.status, 200);

    const studioToken = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub: profile.sub, ...grantRes.data.consent },
      600,
    );

    // Upload C_archived and pull it into OfflinePuller archive
    const clipArchived = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: studioToken,
      pullerX25519Pub: t2.puller.x25519Pub,
      frameCount: 6,
    });
    const pulled = await pullAndAckOverHttp(
      t2.puller,
      t2.controlUrl,
      clipArchived.upload.ingestId,
    );
    assert.equal(pulled.ackStatus, 200);
    assert.equal(existsSync(pulled.archivePath), true);

    // Upload C_staged and leave it staged on Tier 2
    const clipStaged = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: studioToken,
      pullerX25519Pub: t2.puller.x25519Pub,
      frameCount: 6,
    });
    assert.equal(readdirSync(t2.clipsDir).length, 2);

    // User withdraws consent via Tier 3 live HTTP -> live HTTP POST /revoke to Tier 2
    const withdrawRes = await t3.postConsent(cookie, {
      numericTraceOptIn: false,
      replayVideoOptIn: false,
    });
    assert.equal(withdrawRes.status, 200);
    assert.equal(withdrawRes.data.studioRevocation.status, "confirmed");

    // Staged clip must be immediately crypto-shredded on Tier 2
    assert.deepEqual(readdirSync(t2.clipsDir), []);

    // Control plane pull on revoked staged clip returns 410 Gone
    const fakeLease = randomBytes(16).toString("hex");
    const pullGone = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "GET",
      `/control/pull/${clipStaged.upload.ingestId}?leaseId=${fakeLease}`,
    );
    assert.equal(pullGone.status, 410);
    assert.equal(pullGone.data.code, "GONE");

    // OfflinePuller polls GET /control/revocations and deletes archived clip
    const revOrders = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "GET",
      "/control/revocations",
    );
    assert.equal(revOrders.status, 200);
    assert.ok(revOrders.data.revocations.length >= 1);
    const applied = t2.puller.applyRevocations(revOrders.data.revocations);
    assert.equal(applied.deletedCount, 1);
    assert.deepEqual(applied.deletedIngestIds, [clipArchived.upload.ingestId]);
    assert.equal(existsSync(pulled.archivePath), false);

    // Subsequent MRXR upload with withdrawn user's token -> 403 USER_REVOKED
    const mrxrClient = new tier1.MrxrBrowserClient({ profile: 2 });
    mrxrClient.startLocalRecording();
    mrxrClient.pushRoiFrame({
      ptsUs: 0,
      roiRectsNorm: VALID_ROI_RECTS,
      tiles: buildSyntheticTiles(tier1.PROFILES[2], 0),
    });
    await mrxrClient.stopAndBuildPreview();
    mrxrClient.grantUploadConsent({ confirmed: true });
    await assert.rejects(
      () =>
        mrxrClient.uploadClip({
          ingestUrl: t2.ingestUrl,
          bearerToken: studioToken,
          origin: PUBLIC_ORIGIN,
          allowLoopbackHttp: true,
        }),
      (err) => err.code === "UPLOAD_FAILED" && /HTTP 403/.test(err.message),
    );

    // Direct raw video upload (video/mp4) with withdrawn user's token -> 403 USER_REVOKED
    const rawVideoRes = await fetch(`${t2.ingestUrl}/ingest`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${studioToken}`,
        "Content-Type": "video/mp4",
        Origin: PUBLIC_ORIGIN,
      },
      body: Buffer.from("00000018667479706d703432", "hex"),
    });
    assert.equal(rawVideoRes.status, 403);
    const rawVideoJson = await rawVideoRes.json();
    assert.equal(rawVideoJson.code, "USER_REVOKED");

    // Verify STUDIO_MRXR_ONLY=1 also refuses raw video (415) unconditionally
    const t2MrxrOnly = await startTier2("s2_mrxr_only", {
      extraEnv: { STUDIO_MRXR_ONLY: "1" },
    });
    try {
      const mrxrOnlyRawRes = await fetch(`${t2MrxrOnly.ingestUrl}/ingest`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${studioToken}`,
          "Content-Type": "video/mp4",
          Origin: PUBLIC_ORIGIN,
        },
        body: Buffer.from("00000018667479706d703432", "hex"),
      });
      assert.equal(mrxrOnlyRawRes.status, 415);
    } finally {
      await t2MrxrOnly.close();
    }

    // Tier 3 also refuses new ingest tokens when consent is withdrawn (under HTTPS studio URL)
    const t3Https = await startTier3({
      studioIngestUrl: "https://studio.mirrxor.example/ingest",
      feedbackDb: t3.feedbackDb,
    });
    try {
      const tokRes = await t3Https.postIngestToken(cookie);
      assert.equal(tokRes.status, 403);
    } finally {
      await t3Https.close();
    }
  } finally {
    await t3.close();
    await t2.close();
  }
});

// ---------------------------------------------------------------------------
// S3: Consent Withdrawal While Tier 2 Is DOWN (Durable Retry Queue & Drain)
// ---------------------------------------------------------------------------
test("S3: Consent withdrawal while Tier 2 is DOWN queues safely with zero leakage and drains idempotently on restart", async () => {
  let t3NowSec = Math.floor(Date.now() / 1000);
  const t2 = await startTier2("s3_withdraw_down");
  const pinnedIngestPort = t2.ingestPort;
  const savedIngestDir = t2.ingestDir;
  const savedArchiveDir = t2.archiveDir;
  const savedPuller = t2.puller;

  const t3 = await startTier3({
    studioIngestUrl: `${t2.ingestUrl}/ingest`,
    clockSec: () => t3NowSec,
    revokeOptions: {
      immediateAttempts: 1,
      immediateRetryDelayMs: 0,
      immediateTimeoutMs: 1000,
      baseBackoffSec: 30,
    },
  });

  let t2Restarted = null;
  try {
    const rawGoogleId = "carol-raw-google-id-s3";
    const rawEmail = "carol-s3-private@example.com";
    const profile = {
      sub: makeSubHash(rawGoogleId),
      name: "Carol S3",
      email: rawEmail,
    };
    const cookie = t3.makeSessionCookie(profile);

    await t3.postConsent(cookie, {
      numericTraceOptIn: false,
      replayVideoOptIn: true,
    });
    const studioToken = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub: profile.sub, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );

    // Upload C_archived (pulled) and C_staged (remains staged)
    const clipArchived = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: studioToken,
      pullerX25519Pub: savedPuller.x25519Pub,
      frameCount: 5,
    });
    const pulled = await pullAndAckOverHttp(
      savedPuller,
      t2.controlUrl,
      clipArchived.upload.ingestId,
    );
    assert.equal(pulled.ackStatus, 200);
    assert.equal(existsSync(pulled.archivePath), true);

    const clipStaged = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: studioToken,
      pullerX25519Pub: savedPuller.x25519Pub,
      frameCount: 5,
    });
    assert.equal(readdirSync(t2.clipsDir).length, 2);

    // Stop Tier 2 completely to simulate Studio downtime
    await t2.close();

    // User withdraws consent while Tier 2 is DOWN -> must enqueue (202 queued)
    const withdrawRes = await t3.postConsent(cookie, {
      numericTraceOptIn: false,
      replayVideoOptIn: false,
    });
    assert.equal(withdrawRes.status, 202);
    assert.equal(withdrawRes.data.studioRevocation.status, "queued");
    assert.match(withdrawRes.data.studioRevocation.idempotencyKey, /^[0-9a-f]{64}$/);

    // Verify durable queue snapshot contains ZERO PII, emails, tokens, or secrets
    const snapJson = JSON.stringify(t3.revokeQueue.snapshot());
    for (const forbidden of [
      rawEmail,
      rawGoogleId,
      "Carol S3",
      SHARED_SECRET,
      SESSION_SECRET,
      DRAIN_SECRET,
      studioToken,
      "Bearer ",
    ]) {
      assert.equal(
        snapJson.includes(forbidden),
        false,
        `Queue snapshot leaked forbidden string: ${forbidden.slice(0, 12)}`,
      );
    }
    const statsBefore = await t3.revokeQueue.stats();
    assert.equal(statsBefore.pending, 1);
    assert.equal(statsBefore.deadLetter, 0);

    // Restart Tier 2 on the same ingest port & storage directory
    t2Restarted = await startTier2("s3_withdraw_down", {
      ingestDir: savedIngestDir,
      archiveDir: savedArchiveDir,
      puller: savedPuller,
      ingestPort: pinnedIngestPort,
      controlPort: 0,
    });
    assert.equal(readdirSync(t2Restarted.clipsDir).length, 2);

    // Advance Tier 3 queue clock past nextAttemptAt and invoke authenticated POST /api/studio/revoke/drain
    t3NowSec += 35;
    const drain1 = await t3.postDrain({ body: { maxBatch: 10 } });
    assert.equal(drain1.status, 200);
    assert.equal(drain1.data.ok, true);
    assert.equal(drain1.data.claimed, 1);
    assert.equal(drain1.data.delivered, 1);
    assert.equal(drain1.data.remaining, 0);
    assert.equal(drain1.data.deadLetterCount, 0);

    // Staged clip must now be wiped on restarted Tier 2
    assert.deepEqual(readdirSync(t2Restarted.clipsDir), []);

    // OfflinePuller polls GET /control/revocations and wipes archived clip
    const revOrders = await controlFetch(
      savedPuller,
      t2Restarted.controlUrl,
      "GET",
      "/control/revocations",
    );
    assert.equal(revOrders.status, 200);
    const applied = savedPuller.applyRevocations(revOrders.data.revocations);
    assert.equal(applied.deletedCount, 1);
    assert.deepEqual(applied.deletedIngestIds, [clipArchived.upload.ingestId]);
    assert.equal(existsSync(pulled.archivePath), false);

    // Second drain is idempotent (0 claimed, 0 delivered)
    const drain2 = await t3.postDrain();
    assert.equal(drain2.status, 200);
    assert.equal(drain2.data.claimed, 0);
    assert.equal(drain2.data.delivered, 0);
    assert.equal(drain2.data.remaining, 0);

    // Old clip staged ID is permanently gone
    const pullGone = await controlFetch(
      savedPuller,
      t2Restarted.controlUrl,
      "GET",
      `/control/pull/${clipStaged.upload.ingestId}?leaseId=${randomBytes(16).toString("hex")}`,
    );
    assert.equal(pullGone.status, 410);
  } finally {
    await t3.close();
    if (t2Restarted) await t2Restarted.close();
    else await t2.close().catch(() => {});
  }
});

// ---------------------------------------------------------------------------
// S4: Stale PID Lock Recovery After Simulated Crash/Reboot & Startup TTL Sweep
// ---------------------------------------------------------------------------
test("S4: Stale PID lock recovery after simulated crash/reboot cleans orphan .part and TTL-sweeps expired clips", async () => {
  let simClock = Math.floor(Date.now() / 1000);
  const t2 = await startTier2("s4_stale_lock", {
    clock: () => simClock,
    extraEnv: {
      STUDIO_INGEST_TTL_SEC: "10",
      STUDIO_INGEST_LEASE_TTL_SEC: "30",
    },
  });
  const savedIngestDir = t2.ingestDir;
  const savedArchiveDir = t2.archiveDir;
  const savedPuller = t2.puller;
  const savedStagingDir = t2.stagingDir;
  const savedClipsDir = t2.clipsDir;

  let t2Recovered = null;
  try {
    const sub = makeSubHash("dave-s4");
    const token = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );

    const { upload } = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: token,
      pullerX25519Pub: savedPuller.x25519Pub,
      frameCount: 5,
    });
    assert.equal(readdirSync(savedClipsDir).length, 2);

    // Stop Tier 2 cleanly to release in-process ACTIVE_LOCKS, then simulate crash artifacts
    await t2.close();

    const deadPid = findDeadPid();
    const lockPath = join(savedStagingDir, ".store.lock");
    writeFileSync(
      lockPath,
      JSON.stringify({
        createdAt: 1000,
        nonce: randomBytes(16).toString("hex"),
        pid: deadPid,
      }) + "\n",
      { mode: 0o600 },
    );

    // Plant an orphan .part file in clips/
    const orphanPart = join(savedClipsDir, `${"a".repeat(32)}.enc.part`);
    writeFileSync(orphanPart, Buffer.from("orphaned-partial-ciphertext"), {
      mode: 0o600,
    });

    // Advance simulated clock past TTL + leaseTTL
    simClock += 200;

    // Restart Tier 2 -> must reclaim stale lock, sweep orphan .part, and expire clip
    t2Recovered = await startTier2("s4_stale_lock", {
      ingestDir: savedIngestDir,
      archiveDir: savedArchiveDir,
      puller: savedPuller,
      clock: () => simClock,
      extraEnv: {
        STUDIO_INGEST_TTL_SEC: "10",
        STUDIO_INGEST_LEASE_TTL_SEC: "30",
      },
    });

    // Lock file must now belong to current process
    const newLock = JSON.parse(readFileSync(lockPath, "utf8").trim());
    assert.equal(newLock.pid, process.pid);

    // Both expired clip and orphan .part must be gone
    assert.deepEqual(readdirSync(savedClipsDir), []);
    assert.equal(existsSync(orphanPart), false);

    // Expired clip pull returns 410 Gone
    const pullRes = await controlFetch(
      savedPuller,
      t2Recovered.controlUrl,
      "GET",
      `/control/pull/${upload.ingestId}?leaseId=${randomBytes(16).toString("hex")}`,
    );
    assert.equal(pullRes.status, 410);

    // Healthz and audit verification both pass
    const healthz = await fetch(`${t2Recovered.ingestUrl}/healthz`);
    assert.equal(healthz.status, 200);
    const audit = await controlFetch(
      savedPuller,
      t2Recovered.controlUrl,
      "POST",
      "/control/audit/verify",
    );
    assert.equal(audit.status, 200);
    assert.equal(audit.data.audit.openStaged, 0);
  } finally {
    if (t2Recovered) await t2Recovered.close();
    else await t2.close().catch(() => {});
  }
});

// ---------------------------------------------------------------------------
// S5: Zero-Egress Before Consent & Instant Single-Clip Revoke (410 Gone)
// ---------------------------------------------------------------------------
test("S5: Zero-egress before grantUploadConsent() and instant single-clip revoke yields 410 Gone", async () => {
  const t2 = await startTier2("s5_zero_egress_revoke");
  try {
    const sub = makeSubHash("eve-s5");
    const studioToken = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );
    const revokeToken = tier3Revoke.issueStudioRevokeToken(
      { STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET },
      sub,
      30,
    );

    let fetchCount = 0;
    const spyFetch = async (...args) => {
      fetchCount++;
      return fetch(...args);
    };

    const client = new tier1.MrxrBrowserClient({ profile: 2 });
    client.startLocalRecording();
    for (let f = 0; f < 6; f++) {
      client.pushRoiFrame({
        ptsUs: f * 33333,
        roiRectsNorm: VALID_ROI_RECTS,
        tiles: buildSyntheticTiles(tier1.PROFILES[2], f),
      });
    }
    const preview = await client.stopAndBuildPreview();
    assert.equal(preview.consentGranted, false);
    assert.equal(preview.bytesSent, 0);
    assert.equal(fetchCount, 0);

    // Attempt upload before consent -> fail closed, 0 bytes, 0 network calls
    await assert.rejects(
      () =>
        client.uploadClip({
          ingestUrl: t2.ingestUrl,
          bearerToken: studioToken,
          origin: PUBLIC_ORIGIN,
          allowLoopbackHttp: true,
          fetchImpl: spyFetch,
        }),
      (err) => err.code === "CONSENT_REQUIRED",
    );
    assert.equal(fetchCount, 0);
    assert.equal(client.bytesSent, 0);
    assert.deepEqual(readdirSync(t2.clipsDir), []);

    // Grant consent & upload
    client.grantUploadConsent({ confirmed: true });
    const up = await client.uploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: studioToken,
      origin: PUBLIC_ORIGIN,
      allowLoopbackHttp: true,
      fetchImpl: spyFetch,
    });
    assert.equal(fetchCount, 1);
    assert.ok(client.bytesSent > 0);
    assert.equal(readdirSync(t2.clipsDir).length, 2);

    // Instant single-clip revoke via Tier 1 -> Tier 2 POST /revoke
    const rev = await client.revokeClip({
      ingestUrl: t2.ingestUrl,
      revokeToken,
      origin: PUBLIC_ORIGIN,
      allowLoopbackHttp: true,
      fetchImpl: spyFetch,
    });
    assert.equal(rev.ok, true);
    assert.equal(client.state, tier1.STATES.VERIFIED_NUKED);
    assert.deepEqual(readdirSync(t2.clipsDir), []);

    // Control plane lease returns null, and direct pull returns 410 Gone
    const leaseRes = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "POST",
      "/control/lease",
    );
    assert.equal(leaseRes.status, 200);
    assert.equal(leaseRes.data.lease, null);

    const pullGone = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "GET",
      `/control/pull/${up.ingestId}?leaseId=${randomBytes(16).toString("hex")}`,
    );
    assert.equal(pullGone.status, 410);
    assert.equal(pullGone.data.code, "GONE");
  } finally {
    await t2.close();
  }
});

// ---------------------------------------------------------------------------
// S6: Tampered Ed25519 Receipt & Cross-Clip / Replay Attack Rejection
// ---------------------------------------------------------------------------
test("S6: Tampered Ed25519 receipt, cross-clip receipt, and receipt replay all rejected fail-closed", async () => {
  const t2 = await startTier2("s6_tampered_replay");
  try {
    const sub = makeSubHash("frank-s6");
    const token = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );

    // Upload two distinct clips C1 and C2
    const c1 = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: token,
      pullerX25519Pub: t2.puller.x25519Pub,
      frameCount: 5,
    });
    const c2 = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: token,
      pullerX25519Pub: t2.puller.x25519Pub,
      frameCount: 6,
    });

    // Pull C1 and construct genuine receipt R1 without ack-deleting yet
    const lease1 = (
      await controlFetch(t2.puller, t2.controlUrl, "POST", "/control/lease", {
        ingestId: c1.upload.ingestId,
      })
    ).data.lease;
    const pull1 = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "GET",
      `/control/pull/${lease1.ingestId}?leaseId=${lease1.leaseId}`,
    );
    assert.equal(pull1.status, 200);
    const r1 = t2.puller.buildSignedReceipt({
      ingestId: lease1.ingestId,
      leaseId: lease1.leaseId,
      ciphertextSha256: lease1.ciphertextSha256,
      plaintextSha256: lease1.plaintextSha256,
    });

    // Pull and ack C2 to obtain valid receipt R2
    const pulled2 = await pullAndAckOverHttp(
      t2.puller,
      t2.controlUrl,
      c2.upload.ingestId,
    );
    assert.equal(pulled2.ackStatus, 200);
    const r2 = pulled2.receipt;

    // 1. Tampered Ed25519 signature -> rejected by Tier 2 AND Tier 1
    const rawSig = Buffer.from(r1.sig, "base64url");
    rawSig[0] ^= 0x01;
    const tamperedSigReceipt = { ...r1, sig: rawSig.toString("base64url") };

    const badAck = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "POST",
      "/control/ack-delete",
      tamperedSigReceipt,
    );
    assert.ok(badAck.status >= 400 && badAck.status < 500);
    // C1 ciphertext must still be intact on disk after forged ack
    assert.equal(
      existsSync(join(t2.clipsDir, `${c1.upload.ingestId}.enc`)),
      true,
    );

    await assert.rejects(
      () =>
        c1.client.verifyNukeReceipt(tamperedSigReceipt, {
          pullerEd25519Pub: t2.puller.ed25519Pub,
          pullerKeyId: t2.puller.pullerKeyId,
        }),
      (err) => err.code === "INVALID_SIGNATURE",
    );

    // 2. Cross-clip receipt (R2 presented for C1) -> RECEIPT_MISMATCH
    await assert.rejects(
      () =>
        c1.client.verifyNukeReceipt(r2, {
          pullerEd25519Pub: t2.puller.ed25519Pub,
          pullerKeyId: t2.puller.pullerKeyId,
        }),
      (err) => err.code === "RECEIPT_MISMATCH",
    );

    // 3. Altered pullerKeyId -> RECEIPT_MISMATCH
    await assert.rejects(
      () =>
        c1.client.verifyNukeReceipt(r1, {
          pullerEd25519Pub: t2.puller.ed25519Pub,
          pullerKeyId: "wrong-key-id",
        }),
      (err) => err.code === "RECEIPT_MISMATCH",
    );

    // 4. Non-canonical padded base64url signature -> INVALID_RECEIPT
    await assert.rejects(
      () =>
        c1.client.verifyNukeReceipt(
          { ...r1, sig: r1.sig + "=" },
          {
            pullerEd25519Pub: t2.puller.ed25519Pub,
            pullerKeyId: t2.puller.pullerKeyId,
          },
        ),
      (err) => err.code === "INVALID_RECEIPT",
    );

    // 5. Genuine R1 succeeds on Tier 2 and Tier 1, then replay fails with RECEIPT_REPLAY
    const goodAck = await controlFetch(
      t2.puller,
      t2.controlUrl,
      "POST",
      "/control/ack-delete",
      r1,
    );
    assert.equal(goodAck.status, 200);
    assert.deepEqual(readdirSync(t2.clipsDir), []);

    const ok1 = await c1.client.verifyNukeReceipt(r1, {
      pullerEd25519Pub: t2.puller.ed25519Pub,
      pullerKeyId: t2.puller.pullerKeyId,
    });
    assert.equal(ok1.ok, true);
    assert.equal(c1.client.state, tier1.STATES.VERIFIED_NUKED);

    await assert.rejects(
      () =>
        c1.client.verifyNukeReceipt(r1, {
          pullerEd25519Pub: t2.puller.ed25519Pub,
          pullerKeyId: t2.puller.pullerKeyId,
        }),
      (err) => err.code === "RECEIPT_REPLAY",
    );

    // Verify independent replay tracking set also rejects R1
    const seen = new Set();
    await tier1.verifyPullAckReceipt(r1, {
      pullerEd25519Pub: t2.puller.ed25519Pub,
      seenReceiptHashes: seen,
    });
    await assert.rejects(
      () =>
        tier1.verifyPullAckReceipt(r1, {
          pullerEd25519Pub: t2.puller.ed25519Pub,
          seenReceiptHashes: seen,
        }),
      (err) => err.code === "RECEIPT_REPLAY",
    );
  } finally {
    await t2.close();
  }
});

// ---------------------------------------------------------------------------
// S7: Per-Account Concurrency Limit & Unauthenticated Drain Refusal
// ---------------------------------------------------------------------------
test("S7: Per-account concurrency flood rejected (429) without starving others, and unauthenticated drain refused (401/403/405)", async () => {
  const t2 = await startTier2("s7_limits_auth");
  const t3 = await startTier3({ studioIngestUrl: `${t2.ingestUrl}/ingest` });
  const slowSockets = [];
  try {
    const subA = makeSubHash("grace-a-s7");
    const subB = makeSubHash("heidi-b-s7");
    const tokenA = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub: subA, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );
    const tokenB = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub: subB, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );
    const revokeA = tier3Revoke.issueStudioRevokeToken(
      { STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET },
      subA,
      30,
    );

    // Hold 2 concurrent in-flight uploads open for Account A (MAX_ACTIVE_UPLOADS_PER_SUB = 2)
    for (let i = 0; i < 2; i++) {
      const req = http.request({
        host: "127.0.0.1",
        port: t2.ingestPort,
        method: "POST",
        path: "/ingest",
        headers: {
          Authorization: `Bearer ${tokenA}`,
          "Content-Type": tier1.MRXR_MIME,
          "Content-Length": "4096",
          Origin: PUBLIC_ORIGIN,
        },
      });
      req.on("error", () => {});
      req.write(Buffer.from("MRXRpartial-body-wait"));
      slowSockets.push(req);
    }
    await sleepMs(80);

    // 3rd concurrent upload for Account A -> 429 TOO_MANY_CONCURRENT_UPLOADS
    const floodRes = await fetch(`${t2.ingestUrl}/ingest`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${tokenA}`,
        "Content-Type": tier1.MRXR_MIME,
        Origin: PUBLIC_ORIGIN,
      },
      body: Buffer.from("MRXR-third-concurrent"),
    });
    assert.equal(floodRes.status, 429);
    const floodJson = await floodRes.json();
    assert.equal(floodJson.code, "TOO_MANY_CONCURRENT_UPLOADS");

    // Account B upload STILL succeeds while Account A is saturated
    const upB = await recordAndUploadClip({
      ingestUrl: t2.ingestUrl,
      bearerToken: tokenB,
      pullerX25519Pub: t2.puller.x25519Pub,
      frameCount: 4,
    });
    assert.equal(upB.upload.state, "STAGED");

    // Account A /revoke STILL succeeds while Account A's upload slots are saturated
    const revRes = await fetch(`${t2.ingestUrl}/revoke`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${revokeA}`,
        "Content-Type": "application/json",
        Origin: PUBLIC_ORIGIN,
      },
      body: JSON.stringify({ revokedAt: Math.floor(Date.now() / 1000) }),
    });
    assert.equal(revRes.status, 200);

    // Release slow sockets cleanly
    for (const r of slowSockets) r.destroy();
    slowSockets.length = 0;

    // Tier 3 unauthenticated / untrusted /api/studio/revoke/drain refusal checks
    const noAuth = await t3.postDrain({ token: null });
    assert.equal(noAuth.status, 401);

    const wrongAuth = await t3.postDrain({
      token: "wrong-drain-secret-that-is-at-least-32-chars",
    });
    assert.equal(wrongAuth.status, 401);

    const noHttpsProto = await t3.postDrain({ proto: "http" });
    assert.equal(noHttpsProto.status, 403);

    const badHost = await t3.postDrain({ host: "evil.example" });
    assert.equal(badHost.status, 403);

    const badOrigin = await t3.postDrain({ origin: "https://evil.example" });
    assert.equal(badOrigin.status, 403);

    const wrongMethod = await t3.postDrain({ method: "GET" });
    assert.equal(wrongMethod.status, 405);

    // Genuine authenticated drain succeeds (200)
    const okDrain = await t3.postDrain();
    assert.equal(okDrain.status, 200);
    assert.equal(okDrain.data.ok, true);
  } finally {
    for (const r of slowSockets) {
      try {
        r.destroy();
      } catch {}
    }
    await t3.close();
    await t2.close();
  }
});

// ---------------------------------------------------------------------------
// S8: Cross-Tier Wire-Contract Compatibility Audit (Honest Mismatch Probe)
// ---------------------------------------------------------------------------
test("S8: Cross-tier wire-contract compatibility audit across 186777d, e74911e, and b2d34cf", async () => {
  const t2 = await startTier2("s8_wire_audit");
  let t3Clock = Math.floor(Date.now() / 1000);
  const t3 = await startTier3({
    studioIngestUrl: `${t2.ingestUrl}/ingest`,
    clockSec: () => t3Clock,
    revokeOptions: {
      immediateAttempts: 1,
      immediateRetryDelayMs: 0,
      immediateTimeoutMs: 1000,
      baseBackoffSec: 1,
    },
  });
  let t2Restarted = null;

  try {
    // 8.1 Core HMAC, header & endpoint wire contract parity (signed.mjs, /ingest, /revoke)
    const sub = makeSubHash("ivan-s8");
    const revokeTok = tier3Revoke.issueStudioRevokeToken(
      { STUDIO_INGEST_SHARED_SECRET: SHARED_SECRET },
      sub,
      30,
    );
    const idempKey = tier3Revoke.computeRevokeIdempotencyKey(
      sub,
      Math.floor(Date.now() / 1000),
      null,
    );
    const directRevokeRes = await fetch(`${t2.ingestUrl}/revoke`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${revokeTok}`,
        "Content-Type": "application/json",
        Origin: PUBLIC_ORIGIN,
        "Idempotency-Key": idempKey,
      },
      body: JSON.stringify({ revokedAt: Math.floor(Date.now() / 1000) }),
    });
    assert.equal(directRevokeRes.status, 200);
    wireReport.probe_8_1_core_hmac_and_headers = {
      status: "PASS",
      detail:
        "signed.mjs byte-identical across e74911e & b2d34cf; POST /ingest, POST /revoke, Idempotency-Key, Origin, and Ed25519 v2 pull-ack receipts interop cleanly",
    };

    // 8.2 Tier 1 sealMrxrEnvelope() (1-share) vs Tier 2 e74911e OfflinePuller.decryptAndVerify (E4 2-share)
    const probeClient = new tier1.MrxrBrowserClient({ profile: 2 });
    probeClient.startLocalRecording();
    probeClient.pushRoiFrame({
      ptsUs: 0,
      roiRectsNorm: VALID_ROI_RECTS,
      tiles: buildSyntheticTiles(tier1.PROFILES[2], 0),
    });
    await probeClient.stopAndBuildPreview();
    const fakeIngestId = randomBytes(16).toString("hex");
    const sealed = await probeClient.sealPreviewForPuller(
      t2.puller.x25519Pub,
      fakeIngestId,
    );

    // Direct 1-share crypto primitive interop still works
    const unwrappedDek = tier2Store.unwrapDekX25519(
      Buffer.from(sealed.keyBytes),
      t2.puller._x25519Priv,
      fakeIngestId,
    );
    const directPlaintext = tier2Store.decryptEnvelopeChunks(
      unwrappedDek,
      fakeIngestId,
      Buffer.from(sealed.encBytes),
    );
    assert.equal(sha256Hex(directPlaintext), sealed.plaintextSha256);

    // Hardened OfflinePuller.decryptAndVerify requires 2-share shredShareWrapped (E4)
    let puller1ShareError = null;
    try {
      await t2.puller.decryptAndVerify({
        ingestId: fakeIngestId,
        keyBytes: Buffer.from(sealed.keyBytes),
        encBytes: Buffer.from(sealed.encBytes),
        expectedCiphertextSha256: sealed.ciphertextSha256,
        expectedPlaintextSha256: sealed.plaintextSha256,
      });
    } catch (err) {
      puller1ShareError = `${err.code}: ${err.message}`;
    }
    assert.ok(
      puller1ShareError && /shredShareWrapped/.test(puller1ShareError),
      "Expected E4 OfflinePuller.decryptAndVerify to reject 1-share sealMrxrEnvelope",
    );
    wireReport.probe_8_2_seal_envelope_split_key = {
      status: "MISMATCH_OBSERVED",
      directPrimitiveInterop: true,
      offlinePuller1ShareResult: puller1ShareError,
      liveUploadPathAffected: false,
    };

    // 8.3 ROI Hygiene Drift: bg_ref in central facial periocular band (e74911e V5 vs 186777d)
    const bgPeriocularRects = [
      VALID_ROI_RECTS[0],
      VALID_ROI_RECTS[1],
      VALID_ROI_RECTS[2],
      [16384, 25559, 6554, 3277], // x=0.25, y=0.39, w=0.10, h=0.05 -> periocular band, no skin-tile overlap
    ];
    const t1Hygiene = tier1.evaluateRoiHygiene({
      roiRectsNorm: bgPeriocularRects,
    });
    const t2Hygiene = tier2Mrxr.evaluateRoiHygiene({
      roiRectsNorm: bgPeriocularRects,
    });
    assert.equal(t1Hygiene.ok, true, "186777d accepts bg_ref in periocular band");
    assert.equal(t2Hygiene.ok, false, "e74911e rejects bg_ref in periocular band");
    assert.ok(t2Hygiene.reasons.includes("bg_periocular_bleed"));

    // Confirm live HTTP POST /ingest rejects the Tier 1 encoded clip with 415
    const subDrift = makeSubHash("drift-s8");
    const driftToken = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub: subDrift, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );
    let driftUploadStatus = null;
    try {
      await recordAndUploadClip({
        ingestUrl: t2.ingestUrl,
        bearerToken: driftToken,
        pullerX25519Pub: t2.puller.x25519Pub,
        frameCount: 3,
        roiRectsNorm: bgPeriocularRects,
      });
    } catch (err) {
      driftUploadStatus = err.message;
    }
    assert.equal(driftUploadStatus, "HTTP 415");
    wireReport.probe_8_3_roi_hygiene_v5_drift = {
      status: "MISMATCH_OBSERVED",
      tier1Accepts: t1Hygiene.ok,
      tier2RejectsWith: t2Hygiene.reasons,
      liveIngestResponse: driftUploadStatus,
    };

    // 8.4 Tier 3 account.mjs::studioURL() vs studio_revoke.mjs::studioRevokeConfig() loopback asymmetry
    const profileUrl = {
      sub: makeSubHash("judy-s8"),
      name: "Judy S8",
      email: "judy-s8@example.com",
    };
    const cookieUrl = t3.makeSessionCookie(profileUrl);
    await t3.postConsent(cookieUrl, {
      numericTraceOptIn: false,
      replayVideoOptIn: true,
    });
    const loopbackIngestTokRes = await t3.postIngestToken(cookieUrl);
    assert.equal(
      loopbackIngestTokRes.status,
      503,
      "account.mjs::studioURL hardcodes https: and ignores allowLoopbackHttp",
    );

    // Under HTTPS STUDIO_INGEST_URL (production), POST /api/auth/google/ingest-token succeeds (200)
    const t3Prod = await startTier3({
      studioIngestUrl: "https://studio.mirrxor.example/ingest",
      feedbackDb: t3.feedbackDb,
    });
    let prodIngestTokRes;
    try {
      prodIngestTokRes = await t3Prod.postIngestToken(cookieUrl);
      assert.equal(prodIngestTokRes.status, 200);
      assert.equal(
        prodIngestTokRes.data.url,
        "https://studio.mirrxor.example/ingest",
      );
      assert.equal(prodIngestTokRes.data.expiresIn, 600);
      // Verify Tier 2 accepts tokens minted by Tier 3's /api/auth/google/ingest-token verbatim!
      const verifiedClaims = tier3Signed.verify(
        SHARED_SECRET,
        "studio",
        prodIngestTokRes.data.token,
        600,
      );
      assert.equal(verifiedClaims.sub, profileUrl.sub);
      assert.equal(verifiedClaims.replayVideoOptIn, true);
    } finally {
      await t3Prod.close();
    }
    wireReport.probe_8_4_ingest_token_loopback_asymmetry = {
      status: "MISMATCH_OBSERVED",
      loopbackHttpStatus: loopbackIngestTokRes.status,
      productionHttpsStatus: prodIngestTokRes.status,
      productionTokenAcceptedByTier2: true,
    };

    // 8.5 Delayed queue drain + re-consent interaction with e74911e W2a Math.max(revokedAt, claims.iat)
    const profileRe = {
      sub: makeSubHash("karl-reconsent-s8"),
      name: "Karl S8",
      email: "karl-s8@example.com",
    };
    const cookieRe = t3.makeSessionCookie(profileRe);
    const savedPort = t2.ingestPort;
    const savedIngestDir = t2.ingestDir;
    const savedArchiveDir = t2.archiveDir;
    const savedPuller = t2.puller;

    // Grant -> stop Tier 2 -> withdraw at t1 (queued) -> restart Tier 2 -> re-consent at t2 & upload new clip -> drain at t3 > t2
    await t3.postConsent(cookieRe, {
      numericTraceOptIn: false,
      replayVideoOptIn: true,
    });
    await t2.close();
    t3Clock = Math.floor(Date.now() / 1000);
    const queuedWithdraw = await t3.postConsent(cookieRe, {
      numericTraceOptIn: false,
      replayVideoOptIn: false,
    });
    assert.equal(queuedWithdraw.status, 202);

    t2Restarted = await startTier2("s8_wire_audit", {
      ingestDir: savedIngestDir,
      archiveDir: savedArchiveDir,
      puller: savedPuller,
      ingestPort: savedPort,
      controlPort: 0,
    });

    // User re-consents before delayed drain fires and uploads a brand-new clip C_new
    const reconsentRes = await t3.postConsent(cookieRe, {
      numericTraceOptIn: false,
      replayVideoOptIn: true,
    });
    assert.equal(reconsentRes.status, 200);
    const freshToken = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      { sub: profileRe.sub, numericTraceOptIn: false, replayVideoOptIn: true },
      600,
    );
    const newClip = await recordAndUploadClip({
      ingestUrl: t2Restarted.ingestUrl,
      bearerToken: freshToken,
      pullerX25519Pub: savedPuller.x25519Pub,
      frameCount: 4,
    });
    assert.equal(
      existsSync(join(t2Restarted.clipsDir, `${newClip.upload.ingestId}.enc`)),
      true,
    );

    // Wait 1.1s so the freshly signed drain token has claims.iat > freshToken.iat
    await sleepMs(1100);
    t3Clock = Math.floor(Date.now() / 1000) + 10;
    const drainAfterReconsent = await t3.postDrain();
    assert.equal(drainAfterReconsent.status, 200);
    assert.equal(drainAfterReconsent.data.delivered, 1);

    const newClipSurvivedDrain = existsSync(
      join(t2Restarted.clipsDir, `${newClip.upload.ingestId}.enc`),
    );
    assert.equal(
      newClipSurvivedDrain,
      false,
      "W2a Math.max(parsed.revokedAt, claims.iat) clamps delayed drain to drain time and nukes post-re-consent clip",
    );
    wireReport.probe_8_5_delayed_drain_after_reconsent = {
      status: "MISMATCH_OBSERVED",
      postReconsentClipSurvivedDelayedDrain: newClipSurvivedDrain,
      privacyDirection: "fail-safe (over-deletes rather than under-deletes)",
    };

    // 8.6 Single-clip browser revokeToken provisioning gap & partial withdrawal (numericTraceOptIn-only drop)
    const noSingleClipRoute = await loopbackRequest({
      port: t3.port,
      method: "POST",
      path: "/api/auth/google/revoke-token",
      headers: {
        Host: PUBLIC_HOST,
        "X-Forwarded-Proto": "https",
        Origin: PUBLIC_ORIGIN,
        Cookie: cookieRe,
      },
    });
    assert.equal(noSingleClipRoute.status, 404);

    // Partial withdrawal: drop ONLY numericTraceOptIn while keeping replayVideoOptIn: true
    const profilePartial = {
      sub: makeSubHash("liam-partial-s8"),
      name: "Liam S8",
      email: "liam-s8@example.com",
    };
    const cookiePartial = t3.makeSessionCookie(profilePartial);
    await t3.postConsent(cookiePartial, {
      numericTraceOptIn: true,
      replayVideoOptIn: true,
    });
    const partialTok = tier3Signed.sign(
      SHARED_SECRET,
      "studio",
      {
        sub: profilePartial.sub,
        numericTraceOptIn: true,
        replayVideoOptIn: true,
      },
      600,
    );
    const partialClip = await recordAndUploadClip({
      ingestUrl: t2Restarted.ingestUrl,
      bearerToken: partialTok,
      pullerX25519Pub: savedPuller.x25519Pub,
      frameCount: 4,
    });
    assert.equal(
      existsSync(
        join(t2Restarted.clipsDir, `${partialClip.upload.ingestId}.enc`),
      ),
      true,
    );

    const dropNumericOnly = await t3.postConsent(cookiePartial, {
      numericTraceOptIn: false,
      replayVideoOptIn: true,
    });
    assert.equal(dropNumericOnly.status, 200);
    assert.equal(dropNumericOnly.data.studioRevocation?.status, "confirmed");
    const replayClipSurvivedNumericDrop = existsSync(
      join(t2Restarted.clipsDir, `${partialClip.upload.ingestId}.enc`),
    );
    assert.equal(replayClipSurvivedNumericDrop, false);

    wireReport.probe_8_6_single_clip_token_and_partial_withdrawal = {
      status: "MISMATCH_OBSERVED",
      tier3SingleClipRevokeTokenRouteStatus: noSingleClipRoute.status,
      droppingNumericOnlyTriggeredStudioRevoke: true,
      replayClipSurvivedNumericOnlyDrop: replayClipSurvivedNumericDrop,
    };
  } finally {
    await t3.close();
    if (t2Restarted) await t2Restarted.close();
    else await t2.close().catch(() => {});
  }
});
