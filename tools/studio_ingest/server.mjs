import { createServer } from "node:http";
import { createHash, randomBytes } from "node:crypto";
import {
  chmodSync,
  existsSync,
  lstatSync,
  mkdirSync,
  realpathSync,
  unlinkSync,
} from "node:fs";
import { open, link, unlink } from "node:fs/promises";
import { isIPv4, isIPv6 } from "node:net";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { verify, now } from "../../webapp/lib/signed.mjs";
import { validFeedback } from "../../webapp/lib/feedback.mjs";
import { MAX_MRXR_BYTES, MRXR_MIME } from "./mrxr.mjs";
import {
  ConfigError,
  DEFAULT_LEASE_TTL_SEC,
  DEFAULT_MAX_STAGED_BYTES,
  DEFAULT_MAX_STAGED_CLIPS,
  DEFAULT_TTL_SEC,
  EphemeralStagingStore,
  EphemeralStoreError,
  GoneError,
  isValidIngestId,
  parseJsonStrict,
  verifyControlRequest,
} from "./ephemeral_store.mjs";

const maxVideo = 100 * 1024 * 1024;
const maxControlBody = 64 * 1024;
const MAX_ACTIVE_UPLOADS_PER_SUB = 2;
const MAX_ACTIVE_MRXR_UPLOADS = 4;
const MAX_TOTAL_ACTIVE_UPLOADS = 16;
const MRXR_UPLOAD_TIMEOUT_MS = 60_000;
const types = new Map([
  ["application/json", "json"],
  ["video/mp4", "mp4"],
  ["video/webm", "webm"],
  ["video/quicktime", "mov"],
  [MRXR_MIME, "mrxr"],
]);

function privateDir(path) {
  const stat = lstatSync(path);
  if (
    stat.isSymbolicLink() ||
    !stat.isDirectory() ||
    stat.uid !== process.getuid() ||
    (stat.mode & 0o777) !== 0o700
  )
    throw Error("Expected an owner-only 0700 directory");
}

function storage(path) {
  if (!path || !isAbsolute(path))
    throw Error("Set an absolute STUDIO_INGEST_DIR");
  const root = realpathSync(path);
  privateDir(root);
  for (let p = root; ; p = dirname(p)) {
    if (
      existsSync(join(p, ".git")) ||
      p === fileURLToPath(new URL("../../", import.meta.url)).slice(0, -1)
    )
      throw Error("Storage must be outside Git");
    if (dirname(p) === p) break;
  }
  return root;
}

/**
 * Enforce loopback-only or Tailscale-only bind addresses.
 * Explicitly refuses 0.0.0.0, ::, wildcard, LAN, and public IP bindings.
 */
export function validateBindAddress(host, { allowTailscale = true } = {}) {
  if (typeof host !== "string" || host.length === 0 || host !== host.trim()) {
    throw new ConfigError("Bind host must be a non-empty trimmed address");
  }
  const lower = host.toLowerCase();
  if (lower === "localhost" || lower === "::1") {
    return host;
  }
  if (isIPv4(lower)) {
    const octets = lower.split(".").map(Number);
    if (octets[0] === 127) {
      return host;
    }
    // Tailscale CGNAT range: 100.64.0.0/10 (100.64.0.0 - 100.127.255.255)
    if (allowTailscale && octets[0] === 100 && octets[1] >= 64 && octets[1] <= 127) {
      return host;
    }
    throw new ConfigError(
      `Refusing to bind to non-loopback/non-Tailscale IPv4 address: ${host}`,
    );
  }
  if (isIPv6(lower)) {
    // Reject IPv4-mapped IPv6 and unspecified ::
    if (lower.includes(".")) {
      throw new ConfigError(`Refusing IPv4-mapped IPv6 bind address: ${host}`);
    }
    if (allowTailscale && lower.startsWith("fd7a:115c:a1e0:")) {
      return host;
    }
    throw new ConfigError(
      `Refusing to bind to non-loopback/non-Tailscale IPv6 address: ${host}`,
    );
  }
  throw new ConfigError(`Refusing to bind to disallowed host: ${host}`);
}

function parseHexBytes(raw, expectedBytes, minBytes, name) {
  if (typeof raw !== "string" || !/^[0-9a-fA-F]+$/.test(raw) || raw.length % 2 !== 0) {
    throw new ConfigError(`${name} must be a valid even-length hex string`);
  }
  const buf = Buffer.from(raw, "hex");
  if (expectedBytes !== null && buf.length !== expectedBytes) {
    throw new ConfigError(`${name} must be exactly ${expectedBytes} bytes`);
  }
  if (minBytes !== null && buf.length < minBytes) {
    throw new ConfigError(`${name} must be at least ${minBytes} bytes`);
  }
  return buf;
}

function parseStrictPositiveInt(raw, fallback, name) {
  if (raw === undefined || raw === null || raw === "") return fallback;
  if (typeof raw === "number") {
    if (!Number.isInteger(raw) || raw <= 0) {
      throw new ConfigError(`${name} must be a positive integer`);
    }
    return raw;
  }
  if (typeof raw !== "string" || !/^\d+$/.test(raw.trim())) {
    throw new ConfigError(`${name} must be a positive integer, got ${raw}`);
  }
  const n = Number(raw.trim());
  if (!Number.isSafeInteger(n) || n <= 0) {
    throw new ConfigError(`${name} must be a positive integer, got ${raw}`);
  }
  return n;
}

function parseStrictFlag(raw, name) {
  if (raw === undefined || raw === null || raw === "") return false;
  if (raw === "0") return false;
  if (raw === "1") return true;
  throw new ConfigError(`${name} must be '0' or '1'`);
}

function attachBindAddressGuard(server, { allowTailscale = true } = {}) {
  const origListen = server.listen.bind(server);
  server.listen = function guardedListen(...args) {
    if (args.length > 0) {
      const first = args[0];
      if (typeof first === "number" && typeof args[1] === "string") {
        validateBindAddress(args[1], { allowTailscale });
      } else if (
        first &&
        typeof first === "object" &&
        first.path === undefined &&
        first.host !== undefined
      ) {
        validateBindAddress(first.host, { allowTailscale });
      }
    }
    return origListen(...args);
  };
  return server;
}

export function createMrxrStoreFromEnv(env, root, { clock } = {}) {
  const xPubHex = env.STUDIO_MRXR_PULLER_X25519_PUB_HEX;
  const edPubHex = env.STUDIO_MRXR_PULLER_ED25519_PUB_HEX;
  const saltHex = env.STUDIO_MRXR_AUDIT_SALT_HEX;

  const configuredCount = [xPubHex, edPubHex, saltHex].filter(
    (v) => v !== undefined && v !== "",
  ).length;
  if (configuredCount === 0) {
    return null;
  }
  if (configuredCount !== 3) {
    throw new ConfigError(
      "MRXR staging requires all of STUDIO_MRXR_PULLER_X25519_PUB_HEX, " +
        "STUDIO_MRXR_PULLER_ED25519_PUB_HEX, and STUDIO_MRXR_AUDIT_SALT_HEX",
    );
  }

  const pullerX25519Pub = parseHexBytes(
    xPubHex,
    32,
    null,
    "STUDIO_MRXR_PULLER_X25519_PUB_HEX",
  );
  const pullerEd25519Pub = parseHexBytes(
    edPubHex,
    32,
    null,
    "STUDIO_MRXR_PULLER_ED25519_PUB_HEX",
  );
  const auditSalt = parseHexBytes(
    saltHex,
    null,
    16,
    "STUDIO_MRXR_AUDIT_SALT_HEX",
  );

  let stagingDir;
  if (env.STUDIO_MRXR_STAGING_DIR) {
    stagingDir = storage(env.STUDIO_MRXR_STAGING_DIR);
  } else {
    stagingDir = join(root, "mrxr_staging");
    if (!existsSync(stagingDir)) {
      mkdirSync(stagingDir, { mode: 0o700 });
      chmodSync(stagingDir, 0o700);
    }
    privateDir(stagingDir);
  }

  const ttlSec = parseStrictPositiveInt(
    env.STUDIO_INGEST_TTL_SEC,
    DEFAULT_TTL_SEC,
    "STUDIO_INGEST_TTL_SEC",
  );
  const leaseTtlSec = parseStrictPositiveInt(
    env.STUDIO_INGEST_LEASE_TTL_SEC,
    DEFAULT_LEASE_TTL_SEC,
    "STUDIO_INGEST_LEASE_TTL_SEC",
  );
  const maxStagedBytes = parseStrictPositiveInt(
    env.STUDIO_INGEST_MAX_BYTES,
    DEFAULT_MAX_STAGED_BYTES,
    "STUDIO_INGEST_MAX_BYTES",
  );
  const maxStagedClips = parseStrictPositiveInt(
    env.STUDIO_INGEST_MAX_CLIPS,
    DEFAULT_MAX_STAGED_CLIPS,
    "STUDIO_INGEST_MAX_CLIPS",
  );
  const maxClipsPerSub =
    env.STUDIO_INGEST_MAX_CLIPS_PER_SUB !== undefined &&
    env.STUDIO_INGEST_MAX_CLIPS_PER_SUB !== ""
      ? parseStrictPositiveInt(
          env.STUDIO_INGEST_MAX_CLIPS_PER_SUB,
          1,
          "STUDIO_INGEST_MAX_CLIPS_PER_SUB",
        )
      : null;

  const allowIgnoredOwnership = parseStrictFlag(
    env.STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP,
    "STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP",
  );
  const requireTimeMachineExclusion = parseStrictFlag(
    env.STUDIO_MRXR_REQUIRE_TM_EXCLUSION,
    "STUDIO_MRXR_REQUIRE_TM_EXCLUSION",
  );

  const store = new EphemeralStagingStore(stagingDir, {
    pullerX25519Pub,
    pullerEd25519Pub,
    pullerKeyId: env.STUDIO_MRXR_PULLER_KEY_ID || "studio-pull-2026q4",
    auditSalt,
    ttlSec,
    leaseTtlSec,
    maxStagedBytes,
    maxStagedClips,
    maxClipsPerSub,
    allowIgnoredOwnership,
    requireTimeMachineExclusion,
    clock,
  });
  store.recoverOnStartup();
  return store;
}

async function readBoundedBody(req, limit, timeoutMs = null) {
  const chunks = [];
  let size = 0;
  let timer = null;
  let timedOut = false;
  if (timeoutMs !== null && timeoutMs > 0) {
    timer = setTimeout(() => {
      timedOut = true;
      try {
        req.socket?.destroy();
      } catch {}
    }, timeoutMs);
    timer.unref();
  }
  try {
    for await (const chunk of req.iterator({ destroyOnReturn: false })) {
      if (timedOut) return { status: 408, body: null };
      size += chunk.length;
      if (size > limit) return { status: 413, body: null };
      chunks.push(chunk);
    }
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (timedOut) return { status: 408, body: null };
  if (!req.complete) return { status: 400, body: null };
  return { status: 200, body: Buffer.concat(chunks) };
}

async function stage(req, dir, ext, limit, expires, isRevoked = null) {
  const ingestId = randomBytes(16).toString("hex");
  const temp = join(dir, ingestId + ".part");
  const file = await open(temp, "wx", 0o600);
  try {
    const hash = createHash("sha256");
    let size = 0,
      json = [];
    for await (const chunk of req.iterator({ destroyOnReturn: false })) {
      size += chunk.length;
      if (size > limit) return [413];
      hash.update(chunk);
      if (ext === "json") json.push(chunk);
      else await file.writeFile(chunk);
    }
    if (!size || !req.complete) return [400];
    if (ext === "json") {
      const bytes = Buffer.concat(json);
      try {
        const text = new TextDecoder("utf8", { fatal: true }).decode(bytes);
        const value = JSON.parse(text);
        // Reject duplicate keys and any bytes the schema did not inspect.
        if (
          !validFeedback(value) ||
          !Buffer.from(JSON.stringify(value)).equals(bytes)
        )
          return [400];
      } catch {
        return [400];
      }
      await file.writeFile(bytes);
    }
    if (now() >= expires) return [401];
    if (isRevoked && isRevoked()) return [403, { ok: false, code: "USER_REVOKED" }];
    await file.sync();
    await file.close();
    // Publish only complete files, without replacing any existing receipt.
    await link(temp, join(dir, ingestId + "." + ext));
    return [201, { ok: true, ingestId, sha256: hash.digest("hex") }];
  } finally {
    await file.close();
    await unlink(temp);
  }
}

export function receiver(env = process.env, options = {}) {
  const { STUDIO_INGEST_SHARED_SECRET: secret, PUBLIC_ORIGIN: origin } = env;
  if (
    !secret ||
    secret.length < 32 ||
    new URL(origin).protocol !== "https:" ||
    new URL(origin).origin !== origin
  )
    throw Error("Configure secret and HTTPS origin");
  // B3: Strictly validate STUDIO_MRXR_ONLY before acquiring the store lock
  const mrxrOnly = parseStrictFlag(env.STUDIO_MRXR_ONLY, "STUDIO_MRXR_ONLY");
  const root = storage(env.STUDIO_INGEST_DIR);
  const ownedStore = !options.mrxrStore;
  const mrxrStore =
    options.mrxrStore ||
    createMrxrStoreFromEnv(env, root, { clock: options.clock });
  const clockSec = () =>
    options.clock ? Math.floor(options.clock()) : now();

  const rates = new Map();
  function allowed(sub) {
    const time = now();
    for (const [key, bucket] of rates)
      if (bucket.until <= time) rates.delete(key);
    if (!rates.has(sub)) rates.set(sub, { until: time + 60, count: 0 });
    return ++rates.get(sub).count <= 6;
  }

  let activeTotalUploads = 0;
  let activeMrxrUploads = 0;
  const activeUploadsBySub = new Map();

  let sweepTimer = null;
  if (mrxrStore) {
    sweepTimer = setInterval(() => {
      try {
        mrxrStore.sweepExpired();
      } catch {}
    }, 60_000);
    sweepTimer.unref();
  }

  const server = createServer(
    {
      requestTimeout: mrxrOnly ? MRXR_UPLOAD_TIMEOUT_MS : 600000,
      headersTimeout: 10000,
    },
    async (req, res) => {
      const reply = (status, value = { ok: false }, { dropSocket = false } = {}) => {
        res.writeHead(status, {
          "Content-Type": "application/json",
          "Cache-Control": "no-store",
          Connection: "close",
        });
        if (dropSocket) {
          res.once("finish", () => {
            try {
              req.socket?.end();
            } catch {}
            const t = setTimeout(() => {
              try {
                req.socket?.destroy();
              } catch {}
            }, 25);
            t.unref();
          });
        }
        res.end(JSON.stringify(value));
      };
      try {
        if (req.method === "GET" && req.url === "/healthz") {
          // P5c: Report unhealthy if any clip failed deletion or outlived hard TTL
          if (mrxrStore && !mrxrStore.isHealthy()) {
            return reply(503, { ok: false, code: "STORE_UNHEALTHY" });
          }
          return reply(200, { ok: true });
        }

        // Strictly isolate control plane: public listener NEVER serves /control/*
        if (req.url === "/revoke") {
          if (!mrxrStore) return reply(404);
          const h = req.headers;
          if (h.origin && h.origin !== origin) return reply(403);
          // W1b: Support browser CORS preflight for /revoke
          if (h.origin === origin) {
            res.setHeader("Access-Control-Allow-Origin", origin);
            res.setHeader("Vary", "Origin");
            if (req.method === "OPTIONS") {
              res.setHeader("Access-Control-Allow-Methods", "POST");
              res.setHeader(
                "Access-Control-Allow-Headers",
                "Authorization, Content-Type",
              );
              return reply(204);
            }
          }
          if (req.method !== "POST") return reply(405);
          const claims = verify(
            secret,
            "studio-revoke",
            /^Bearer (\S+)$/i.exec(h.authorization)?.[1],
            30,
          );
          if (!claims) return reply(401);
          const ctype = h["content-type"]?.split(";")[0].trim().toLowerCase();
          if (ctype !== "application/json" || h["content-encoding"]) {
            return reply(415);
          }
          if (Number(h["content-length"]) > 1024) return reply(413);
          const read = await readBoundedBody(req, 1024);
          if (read.status !== 200 || !read.body || read.body.length === 0) {
            return reply(read.status === 413 ? 413 : 400);
          }
          let parsed;
          try {
            const text = new TextDecoder("utf8", { fatal: true }).decode(
              read.body,
            );
            parsed = parseJsonStrict(text, "INVALID_JSON");
          } catch {
            return reply(400);
          }
          if (
            !parsed ||
            typeof parsed !== "object" ||
            Array.isArray(parsed) ||
            !Object.keys(parsed).every(
              (k) => k === "revokedAt" || k === "ingestId",
            ) ||
            typeof parsed.revokedAt !== "number" ||
            !Number.isFinite(parsed.revokedAt) ||
            (parsed.ingestId !== undefined &&
              parsed.ingestId !== null &&
              !isValidIngestId(parsed.ingestId))
          ) {
            return reply(400);
          }
          // W2b: Refuse negative or future timestamps (e.g. Date.now() ms lockout)
          const nowSec = clockSec();
          if (parsed.revokedAt < 0 || parsed.revokedAt > nowSec + 60) {
            return reply(400, { ok: false, code: "INVALID_REVOKED_AT" });
          }
          // W2a + M2: Enforce signed revocation floor. If Tier 3 embeds an
          // HMAC-signed claims.revokedAt (e.g. delayed drain after user re-consent),
          // validate it fail-closed; otherwise fall back to claims.iat (W2a).
          let signedFloor = claims.iat;
          if (claims.revokedAt !== undefined) {
            if (
              typeof claims.revokedAt !== "number" ||
              !Number.isInteger(claims.revokedAt) ||
              claims.revokedAt < 0 ||
              claims.revokedAt > nowSec + 60 ||
              claims.revokedAt > claims.iat + 60
            ) {
              return reply(400, { ok: false, code: "INVALID_REVOKED_AT" });
            }
            signedFloor = claims.revokedAt;
          }
          const effectiveRevokedAt = Math.max(parsed.revokedAt, signedFloor);
          try {
            const out = mrxrStore.revoke({
              subHash: claims.sub,
              revokedAt: effectiveRevokedAt,
              ingestId: parsed.ingestId ?? null,
            });
            return reply(200, out);
          } catch (err) {
            if (err instanceof EphemeralStoreError) {
              return reply(err.status, { ok: false, code: err.code });
            }
            return reply(500);
          }
        }

        if (req.url !== "/ingest") return reply(404);
        const h = req.headers;
        if (h.origin && h.origin !== origin) return reply(403);
        if (h.origin === origin) {
          res.setHeader("Access-Control-Allow-Origin", origin);
          res.setHeader("Vary", "Origin");
          if (req.method === "OPTIONS") {
            res.setHeader("Access-Control-Allow-Methods", "POST");
            res.setHeader(
              "Access-Control-Allow-Headers",
              "Authorization, Content-Type",
            );
            return reply(204);
          }
        }
        if (req.method !== "POST") return reply(405);
        const claims = verify(
          secret,
          "studio",
          /^Bearer (\S+)$/i.exec(h.authorization)?.[1],
          600,
        );
        if (!claims) return reply(401);
        const ext = types.get(
          h["content-type"]?.split(";")[0].trim().toLowerCase(),
        );
        if (!ext || h["content-encoding"]) return reply(415);
        if (ext === "mrxr" && !mrxrStore) return reply(415);
        if (mrxrOnly && ext !== "mrxr" && ext !== "json") return reply(415);
        if (
          (ext === "json"
            ? claims.numericTraceOptIn
            : claims.replayVideoOptIn) !== true
        )
          return reply(403);
        // B2: Enforce consent withdrawal across ALL upload formats (MRXR, raw video, JSON)
        if (mrxrStore && mrxrStore.isTokenRevoked(claims.sub, claims.iat)) {
          return reply(403, { ok: false, code: "USER_REVOKED" });
        }

        // H5 & H6: Enforce per-account, total, and MRXR upload concurrency caps
        // so one account cannot fill all 32 slots, /revoke keeps reserved capacity,
        // and in-memory MRXR buffering stays <= 64 MiB.
        const currentSubActive = activeUploadsBySub.get(claims.sub) || 0;
        if (currentSubActive >= MAX_ACTIVE_UPLOADS_PER_SUB) {
          return reply(
            429,
            { ok: false, code: "TOO_MANY_CONCURRENT_UPLOADS" },
            { dropSocket: true },
          );
        }
        if (activeTotalUploads >= MAX_TOTAL_ACTIVE_UPLOADS) {
          return reply(
            503,
            { ok: false, code: "INGEST_BUSY" },
            { dropSocket: true },
          );
        }
        if (ext === "mrxr" && activeMrxrUploads >= MAX_ACTIVE_MRXR_UPLOADS) {
          return reply(
            503,
            { ok: false, code: "MRXR_INGEST_BUSY" },
            { dropSocket: true },
          );
        }

        if (!allowed(claims.sub)) {
          return reply(429, { ok: false }, { dropSocket: true });
        }

        activeTotalUploads++;
        activeUploadsBySub.set(claims.sub, currentSubActive + 1);
        if (ext === "mrxr") activeMrxrUploads++;
        let released = false;
        const releaseUploadSlot = () => {
          if (released) return;
          released = true;
          activeTotalUploads = Math.max(0, activeTotalUploads - 1);
          if (ext === "mrxr") {
            activeMrxrUploads = Math.max(0, activeMrxrUploads - 1);
          }
          const left = (activeUploadsBySub.get(claims.sub) || 1) - 1;
          if (left <= 0) activeUploadsBySub.delete(claims.sub);
          else activeUploadsBySub.set(claims.sub, left);
        };
        res.once("close", releaseUploadSlot);

        try {
          if (ext === "mrxr") {
            if (Number(h["content-length"]) > MAX_MRXR_BYTES) return reply(413);
            const read = await readBoundedBody(
              req,
              MAX_MRXR_BYTES,
              MRXR_UPLOAD_TIMEOUT_MS,
            );
            if (read.status === 413) return reply(413);
            if (read.status === 408) return reply(408);
            if (read.status !== 200 || !read.body || read.body.length === 0) {
              return reply(400);
            }
            if (now() >= claims.exp) return reply(401);
            try {
              const staged = await mrxrStore.stageClip(read.body, {
                subHash: claims.sub,
                tokenIat: claims.iat,
                consentScope: "rppg_replay_v1",
              });
              return reply(201, {
                ok: true,
                ingestId: staged.ingestId,
                sha256: staged.plaintextSha256,
                ciphertextSha256: staged.ciphertextSha256,
                state: staged.state,
                expiresAt: staged.expiresAt,
              });
            } catch (err) {
              if (err instanceof EphemeralStoreError) {
                return reply(err.status, { ok: false, code: err.code });
              }
              return reply(500);
            }
          }

          const limit = ext === "json" ? 1024 : maxVideo;
          if (Number(h["content-length"]) > limit) return reply(413);
          const dir = join(root, claims.sub);
          mkdirSync(dir, { recursive: true, mode: 0o700 });
          privateDir(dir);
          // Finish staging cleanup before acknowledging success or rejection.
          const checkRevoked = mrxrStore
            ? () => mrxrStore.isTokenRevoked(claims.sub, claims.iat)
            : null;
          return reply(
            ...(await stage(req, dir, ext, limit, claims.exp, checkRevoked)),
          );
        } finally {
          releaseUploadSlot();
        }
      } catch {
        if (!res.headersSent) reply(500);
      }
    },
  );
  attachBindAddressGuard(server, { allowTailscale: true });
  server.maxConnections = 32;
  server.setTimeout(30000, (socket) => socket.destroy());
  server.mrxrStore = mrxrStore;
  server.on("close", () => {
    if (sweepTimer) {
      clearInterval(sweepTimer);
      sweepTimer = null;
    }
    if (ownedStore && mrxrStore) {
      mrxrStore.close();
    }
  });
  return server;
}

/**
 * Private Control-Plane HTTP listener (loopback / Tailscale / 0600 Unix socket ONLY).
 * Requires Ed25519 signed puller request headers on every route.
 */
export function controlServer(store, { clock = () => Math.floor(Date.now() / 1000) } = {}) {
  if (!(store instanceof EphemeralStagingStore)) {
    throw new ConfigError("controlServer requires an EphemeralStagingStore instance");
  }
  const seenNonces =
    store._controlSeenNonces instanceof Map
      ? store._controlSeenNonces
      : new Map();

  const server = createServer(
    { requestTimeout: 30000, headersTimeout: 10000 },
    async (req, res) => {
      const reply = (status, value = { ok: false }) => {
        res.writeHead(status, {
          "Content-Type": "application/json",
          "Cache-Control": "no-store",
          Connection: "close",
        });
        res.end(JSON.stringify(value));
      };
      try {
        const rawUrl = req.url || "";
        if (!rawUrl.startsWith("/control/") || rawUrl.includes("..")) {
          return reply(404);
        }
        if (Number(req.headers["content-length"]) > maxControlBody) {
          return reply(413);
        }
        const read = await readBoundedBody(req, maxControlBody);
        if (read.status === 413) return reply(413);
        if (read.status !== 200 || !read.body) return reply(400);

        const auth = verifyControlRequest({
          headers: req.headers,
          method: req.method || "",
          path: rawUrl,
          body: read.body,
          pullerEd25519Pub: store.pullerEd25519Pub,
          pullerKeyId: store.pullerKeyId,
          nowSec: Math.floor(clock()),
          seenNonces,
        });
        if (!auth.ok) {
          return reply(auth.status, { ok: false, code: auth.code });
        }

        const parsedUrl = new URL(rawUrl, "http://127.0.0.1");
        const pathname = parsedUrl.pathname;

        if (req.method === "GET" && pathname === "/control/staged") {
          return reply(200, { ok: true, clips: store.listStaged() });
        }

        if (req.method === "POST" && pathname === "/control/lease") {
          let ingestId = null;
          if (read.body.length > 0) {
            let bodyObj;
            try {
              const text = new TextDecoder("utf8", { fatal: true }).decode(
                read.body,
              );
              bodyObj = parseJsonStrict(text, "INVALID_JSON");
            } catch {
              return reply(400);
            }
            if (
              !bodyObj ||
              typeof bodyObj !== "object" ||
              Array.isArray(bodyObj) ||
              !Object.keys(bodyObj).every((k) => k === "ingestId")
            ) {
              return reply(400);
            }
            if (bodyObj.ingestId !== undefined && bodyObj.ingestId !== null) {
              if (!isValidIngestId(bodyObj.ingestId)) return reply(400);
              ingestId = bodyObj.ingestId;
            }
          }
          const lease = store.leaseNext(ingestId);
          return reply(200, { ok: true, lease });
        }

        const pullMatch = /^\/control\/pull\/([0-9a-f]{32})$/.exec(pathname);
        if (pullMatch) {
          if (req.method !== "GET") return reply(405);
          const ingestId = pullMatch[1];
          const leaseId = parsedUrl.searchParams.get("leaseId");
          if (!leaseId || !isValidIngestId(leaseId)) {
            return reply(400, { ok: false, code: "INVALID_LEASE_ID" });
          }
          try {
            const { keyBytes, encBytes, meta } = store.pullClip(
              ingestId,
              leaseId,
            );
            return reply(200, {
              ok: true,
              ingestId,
              leaseId,
              meta,
              keyBase64: keyBytes.toString("base64"),
              encBase64: encBytes.toString("base64"),
            });
          } catch (err) {
            if (err instanceof GoneError) {
              return reply(410, {
                ok: false,
                code: err.code,
                receiptHash: err.receiptHash,
              });
            }
            if (err instanceof EphemeralStoreError) {
              return reply(err.status, { ok: false, code: err.code });
            }
            return reply(500);
          }
        }

        if (req.method === "POST" && pathname === "/control/ack-delete") {
          if (read.body.length === 0) return reply(400);
          let receipt;
          try {
            const text = new TextDecoder("utf8", { fatal: true }).decode(
              read.body,
            );
            receipt = parseJsonStrict(text, "INVALID_RECEIPT");
          } catch {
            return reply(400, { ok: false, code: "INVALID_JSON" });
          }
          try {
            const ack = store.ackDelete(receipt);
            return reply(200, ack);
          } catch (err) {
            if (err instanceof GoneError) {
              return reply(410, {
                ok: false,
                code: err.code,
                receiptHash: err.receiptHash,
              });
            }
            if (err instanceof EphemeralStoreError) {
              return reply(err.status, { ok: false, code: err.code });
            }
            return reply(500);
          }
        }

        if (req.method === "GET" && pathname === "/control/revocations") {
          return reply(200, {
            ok: true,
            revocations: store.listPendingArchiveRevocations(),
          });
        }

        if (req.method === "POST" && pathname === "/control/audit/verify") {
          try {
            // P5c: Pass current clock so overdue clips trigger AUDIT_TTL_VIOLATION
            const audit = store.verifyAudit({ now: Math.floor(clock()) });
            return reply(200, { ok: true, audit });
          } catch (err) {
            if (err instanceof EphemeralStoreError) {
              return reply(err.status, { ok: false, code: err.code });
            }
            return reply(500);
          }
        }

        return reply(404);
      } catch {
        if (!res.headersSent) reply(500);
      }
    },
  );
  attachBindAddressGuard(server, { allowTailscale: true });
  server.maxConnections = 16;
  server.setTimeout(30000, (socket) => socket.destroy());
  return server;
}

/**
 * Dual-listener factory enforcing strict bind-address separation.
 */
export function createStudioIngest(env = process.env, options = {}) {
  const ingestHost = validateBindAddress(
    env.STUDIO_INGEST_HOST || "127.0.0.1",
    { allowTailscale: true },
  );
  const ingestPort =
    env.STUDIO_INGEST_PORT !== undefined && env.STUDIO_INGEST_PORT !== ""
      ? Number(env.STUDIO_INGEST_PORT)
      : 8787;
  if (!Number.isInteger(ingestPort) || ingestPort < 0 || ingestPort > 65535) {
    throw new ConfigError(`Invalid STUDIO_INGEST_PORT: ${env.STUDIO_INGEST_PORT}`);
  }

  const ingestServer = receiver(env, options);
  const store = ingestServer.mrxrStore;
  const ownedStore = !options.mrxrStore;
  let ctrlServer = null;
  let controlHost = null;
  let controlPort = null;
  let controlSocket = null;

  try {
    if (store) {
      const explicitTcpControl =
        (env.STUDIO_CONTROL_PORT !== undefined &&
          env.STUDIO_CONTROL_PORT !== "") ||
        (env.STUDIO_CONTROL_HOST !== undefined &&
          env.STUDIO_CONTROL_HOST !== "");
      if (env.STUDIO_CONTROL_SOCKET || !explicitTcpControl) {
        // E4b: Default to a 0600 Unix domain socket inside 0700 STUDIO_INGEST_DIR
        const root = realpathSync(env.STUDIO_INGEST_DIR);
        const sockPath = env.STUDIO_CONTROL_SOCKET
          ? resolve(env.STUDIO_CONTROL_SOCKET)
          : join(root, "control.sock");
        const sockDir = realpathSync(dirname(sockPath));
        if (sockDir !== root && !sockDir.startsWith(root + "/")) {
          throw new ConfigError(
            "STUDIO_CONTROL_SOCKET must reside inside STUDIO_INGEST_DIR",
          );
        }
        controlSocket = sockPath;
      } else {
        controlHost = validateBindAddress(
          env.STUDIO_CONTROL_HOST || "127.0.0.1",
          { allowTailscale: true },
        );
        controlPort =
          env.STUDIO_CONTROL_PORT !== undefined && env.STUDIO_CONTROL_PORT !== ""
            ? Number(env.STUDIO_CONTROL_PORT)
            : 8788;
        if (
          !Number.isInteger(controlPort) ||
          controlPort < 0 ||
          controlPort > 65535
        ) {
          throw new ConfigError(
            `Invalid STUDIO_CONTROL_PORT: ${env.STUDIO_CONTROL_PORT}`,
          );
        }
      }
      ctrlServer = controlServer(store, { clock: options.clock });
    }
  } catch (err) {
    if (ownedStore && store) store.close();
    try {
      ingestServer.close();
    } catch {}
    throw err;
  }

  return {
    ingestServer,
    controlServer: ctrlServer,
    store,
    ingestHost,
    ingestPort,
    controlHost,
    controlPort,
    controlSocket,
    async listen() {
      await new Promise((ok, fail) => {
        ingestServer.once("error", fail);
        ingestServer.listen(ingestPort, ingestHost, () => {
          ingestServer.removeListener("error", fail);
          ok();
        });
      });
      if (ctrlServer) {
        if (controlSocket) {
          // H9: Refuse to remove a pre-existing regular file/directory/symlink at socket path
          let existingSock = null;
          try {
            existingSock = lstatSync(controlSocket);
          } catch (err) {
            if (err.code !== "ENOENT") throw err;
          }
          if (existingSock !== null) {
            if (!existingSock.isSocket()) {
              throw new ConfigError(
                "Refusing to remove existing non-socket file at STUDIO_CONTROL_SOCKET",
              );
            }
            unlinkSync(controlSocket);
          }
          await new Promise((ok, fail) => {
            ctrlServer.once("error", fail);
            ctrlServer.listen(controlSocket, () => {
              ctrlServer.removeListener("error", fail);
              chmodSync(controlSocket, 0o600);
              ok();
            });
          });
        } else {
          await new Promise((ok, fail) => {
            ctrlServer.once("error", fail);
            ctrlServer.listen(controlPort, controlHost, () => {
              ctrlServer.removeListener("error", fail);
              ok();
            });
          });
        }
      }
      return {
        ingestAddress: ingestServer.address(),
        controlAddress: ctrlServer ? ctrlServer.address() : null,
      };
    },
    async close() {
      if (ctrlServer) {
        ctrlServer.closeAllConnections();
        await new Promise((ok) => ctrlServer.close(() => ok()));
        if (controlSocket) {
          try {
            if (lstatSync(controlSocket).isSocket()) {
              unlinkSync(controlSocket);
            }
          } catch {}
        }
      }
      ingestServer.closeAllConnections();
      await new Promise((ok) => ingestServer.close(() => ok()));
    },
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const studio = createStudioIngest(process.env);
  let shuttingDown = false;
  const shutdown = async () => {
    if (shuttingDown) return;
    shuttingDown = true;
    try {
      await studio.close();
    } catch {}
    process.exit(0);
  };
  process.on("SIGTERM", shutdown);
  process.on("SIGINT", shutdown);
  await studio.listen();
}
