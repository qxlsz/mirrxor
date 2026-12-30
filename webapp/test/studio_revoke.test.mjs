import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { readdirSync } from "node:fs";
import { dispatch } from "../lib/router.mjs";
import handler from "../api/router.mjs";
import { sign, verify } from "../lib/signed.mjs";
import {
  studioRevokeConfig,
  studioRevokeURL,
  issueStudioRevokeToken,
  computeRevokeIdempotencyKey,
  computeBackoffSec,
  propagateStudioRevocation,
  executeStudioRevokeQueueLua,
  createMemoryRevokeQueueStore,
  resetFallbackRevokeQueueStore,
  enqueueOrDeliverStudioRevocation,
  drainStudioRevocationQueue,
  STUDIO_REVOKE_QUEUE_KEYS,
} from "../lib/studio_revoke.mjs";

const origin = "https://mirrxor.com";
const studioSecret = "s".repeat(48);
const drainSecret = "d".repeat(48);
const cronSecret = "c".repeat(48);
const sessionSecret = "g".repeat(48);
const redisToken = "r".repeat(40);
const hash = (s) => createHash("sha256").update(s).digest("base64url");
const testSub = hash("google:private-id");
const testEmail = "tester@example.org";
const testName = "Tester";

const baseEnv = {
  PUBLIC_ORIGIN: origin,
  GOOGLE_CLIENT_ID: "client-id",
  GOOGLE_CLIENT_SECRET: sessionSecret,
  UPSTASH_REDIS_REST_URL: "https://redis.invalid",
  UPSTASH_REDIS_REST_TOKEN: redisToken,
  STUDIO_INGEST_URL: "https://studio.example/ingest",
  STUDIO_INGEST_REVOKE_URL: "https://studio.example/revoke",
  STUDIO_INGEST_SHARED_SECRET: studioSecret,
  STUDIO_REVOKE_DRAIN_SECRET: drainSecret,
};

async function listen(t, server, port = 0) {
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => {
      server.removeListener("error", reject);
      resolve();
    });
  });
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  return server.address().port;
}

function makeFeedbackAndQueueRedisDouble() {
  const feedbackDb = new Map();
  const queueState = { due: new Map(), items: new Map(), dlq: new Map() };
  const commands = [];

  function execute(command) {
    commands.push(JSON.stringify(command));
    const [verb, lua, count, key1, key2, key3, op, value] = command;
    if (
      verb === "EVAL" &&
      count === 3 &&
      key1 === STUDIO_REVOKE_QUEUE_KEYS.due &&
      key2 === STUDIO_REVOKE_QUEUE_KEYS.items &&
      key3 === STUDIO_REVOKE_QUEUE_KEYS.dlq
    ) {
      return executeStudioRevokeQueueLua(queueState, command);
    }
    assert.equal(verb, "EVAL");
    assert.equal(count, 3);
    const consent =
      feedbackDb.get(key1) ??
      JSON.stringify({ numericTraceOptIn: false, replayVideoOptIn: false });
    if (op === "consent") {
      const f = JSON.parse(value);
      if (!f.numericTraceOptIn) {
        feedbackDb.delete(key2);
        feedbackDb.delete(key3);
      }
      if (f.numericTraceOptIn || f.replayVideoOptIn)
        feedbackDb.set(key1, value);
      else feedbackDb.delete(key1);
      return value;
    }
    if (op === "submit") {
      if (!JSON.parse(consent).numericTraceOptIn) return 0;
      feedbackDb.set(key2, [value, ...(feedbackDb.get(key2) || [])].slice(0, 50));
      return 1;
    }
    if (op === "history") {
      if (!JSON.parse(consent).numericTraceOptIn) return 0;
      return [feedbackDb.get(key2) || [], feedbackDb.get(key3) || []];
    }
    return consent;
  }

  return { execute, feedbackDb, queueState, commands };
}

async function callRouter(
  url,
  { method = "POST", body, headers = {}, env = baseEnv, request = fetch, ...rest } = {},
) {
  let status;
  let data;
  let raw = "";
  const out = {};
  const res = {
    setHeader(k, v) {
      out[k] = v;
    },
    writeHead(code, h = {}) {
      status = code;
      Object.assign(out, h);
      return this;
    },
    end(s) {
      if (s !== undefined) {
        raw = String(s);
        if (raw.startsWith("{")) data = JSON.parse(raw);
      }
    },
  };
  const req = {
    url,
    method,
    body,
    headers: {
      host: "mirrxor.com",
      "x-forwarded-proto": "https",
      ...(body !== undefined ? { "content-type": "application/json" } : {}),
      ...headers,
    },
  };
  await dispatch(req, res, { env, request, ...rest });
  return { status, data, raw, out };
}

function makeSessionCookie(secret = sessionSecret) {
  const token = sign(
    secret,
    "session",
    { sub: testSub, name: testName, email: testEmail },
    86400,
  );
  return "mx_session=" + token;
}

test("studioRevokeURL and studioRevokeConfig enforce HTTPS, exact paths, secret length and fail-closed explicit config", () => {
  assert.equal(
    studioRevokeURL({
      STUDIO_INGEST_REVOKE_URL: "https://studio.example/revoke",
      STUDIO_INGEST_SHARED_SECRET: studioSecret,
    }),
    "https://studio.example/revoke",
  );
  assert.equal(
    studioRevokeURL({
      STUDIO_INGEST_URL: "https://studio.example/ingest",
      STUDIO_INGEST_SHARED_SECRET: studioSecret,
    }),
    "https://studio.example/revoke",
  );
  // Explicit STUDIO_INGEST_REVOKE_URL takes precedence over STUDIO_INGEST_URL
  assert.equal(
    studioRevokeURL({
      STUDIO_INGEST_REVOKE_URL: "https://revoke.example/revoke",
      STUDIO_INGEST_URL: "https://studio.example/ingest",
      STUDIO_INGEST_SHARED_SECRET: studioSecret,
    }),
    "https://revoke.example/revoke",
  );
  // Explicit malformed STUDIO_INGEST_REVOKE_URL fails closed and does NOT fall back to STUDIO_INGEST_URL
  const badExplicit = studioRevokeConfig({
    STUDIO_INGEST_REVOKE_URL: "http://studio.example/revoke",
    STUDIO_INGEST_URL: "https://studio.example/ingest",
    STUDIO_INGEST_SHARED_SECRET: studioSecret,
  });
  assert.deepEqual(badExplicit, { status: "invalid", url: null });
  // Loopback HTTP allowed ONLY with allowLoopbackHttp: true
  assert.equal(
    studioRevokeURL({
      STUDIO_INGEST_REVOKE_URL: "http://127.0.0.1:8787/revoke",
      STUDIO_INGEST_SHARED_SECRET: studioSecret,
    }),
    null,
  );
  assert.equal(
    studioRevokeURL(
      {
        STUDIO_INGEST_REVOKE_URL: "http://127.0.0.1:8787/revoke",
        STUDIO_INGEST_SHARED_SECRET: studioSecret,
      },
      { allowLoopbackHttp: true },
    ),
    "http://127.0.0.1:8787/revoke",
  );
  assert.equal(
    studioRevokeURL(
      {
        STUDIO_INGEST_REVOKE_URL: "http://evil.example/revoke",
        STUDIO_INGEST_SHARED_SECRET: studioSecret,
      },
      { allowLoopbackHttp: true },
    ),
    null,
  );
  // Wrong paths, query params, and short secrets are rejected
  for (const bad of [
    {
      STUDIO_INGEST_REVOKE_URL: "https://studio.example/ingest",
      STUDIO_INGEST_SHARED_SECRET: studioSecret,
    },
    {
      STUDIO_INGEST_REVOKE_URL: "https://studio.example/revoke?x=1",
      STUDIO_INGEST_SHARED_SECRET: studioSecret,
    },
    {
      STUDIO_INGEST_REVOKE_URL: "https://studio.example/revoke",
      STUDIO_INGEST_SHARED_SECRET: "short",
    },
  ]) {
    assert.deepEqual(studioRevokeConfig(bad), { status: "invalid", url: null });
  }
  assert.deepEqual(studioRevokeConfig({}), { status: "unconfigured", url: null });
});

test("token issuance, deterministic idempotency key and bounded exponential backoff", () => {
  const token = issueStudioRevokeToken(baseEnv, testSub, 30);
  const claims = verify(studioSecret, "studio-revoke", token, 30);
  assert.ok(claims);
  assert.equal(claims.sub, testSub);
  assert.throws(() => issueStudioRevokeToken(baseEnv, testSub, 31));
  assert.throws(() => issueStudioRevokeToken(baseEnv, "", 30));
  assert.throws(() =>
    issueStudioRevokeToken({ STUDIO_INGEST_SHARED_SECRET: "short" }, testSub),
  );

  const k1 = computeRevokeIdempotencyKey(testSub, 1700000000);
  const k2 = computeRevokeIdempotencyKey(testSub, 1700000000.9);
  const k3 = computeRevokeIdempotencyKey(testSub, 1700000001);
  assert.match(k1, /^[0-9a-f]{64}$/);
  assert.equal(k1, k2);
  assert.notEqual(k1, k3);

  assert.equal(computeBackoffSec(1), 30);
  assert.equal(computeBackoffSec(2), 60);
  assert.equal(computeBackoffSec(3), 120);
  assert.equal(computeBackoffSec(10), 3600);
  assert.equal(computeBackoffSec(20), 3600);
});

test("live loopback 503 -> durable Upstash Redis queue -> exponential backoff -> Studio recovery -> authenticated drain clears queue with zero leaks", async (t) => {
  let clock = Math.floor(Date.now() / 1000);
  let studioMode = "503";
  const receivedRevokes = [];
  const redisDouble = makeFeedbackAndQueueRedisDouble();

  // Live loopback mock Studio server implementing e74911e POST /revoke wire contract
  const studioPort = await listen(
    t,
    createServer(async (req, res) => {
      let body = "";
      for await (const chunk of req) body += chunk;
      assert.equal(req.url, "/revoke");
      assert.equal(req.method, "POST");
      assert.equal(req.headers.origin, origin);
      assert.equal(req.headers["content-type"], "application/json");
      const bearer = /^Bearer (\S+)$/.exec(req.headers.authorization || "")?.[1];
      const claims = verify(studioSecret, "studio-revoke", bearer, 30);
      assert.ok(claims, "Bearer must be a valid <=30s studio-revoke token");
      const idempotencyKey = req.headers["idempotency-key"];
      assert.match(idempotencyKey || "", /^[0-9a-f]{64}$/);
      const parsed = JSON.parse(body);
      assert.deepEqual(Object.keys(parsed), ["revokedAt"]);

      receivedRevokes.push({
        sub: claims.sub,
        revokedAt: parsed.revokedAt,
        idempotencyKey,
        bearer,
        mode: studioMode,
      });

      if (studioMode === "503") {
        res.writeHead(503, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: false, code: "STORE_UNHEALTHY" }));
        return;
      }
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          ok: true,
          revoked: true,
          sub: claims.sub,
          idempotencyKey,
        }),
      );
    }),
  );

  // Live loopback mock Upstash Redis REST server
  const redisPort = await listen(
    t,
    createServer(async (req, res) => {
      assert.equal(req.method, "POST");
      assert.equal(req.headers.authorization, "Bearer " + redisToken);
      let body = "";
      for await (const chunk of req) body += chunk;
      const result = redisDouble.execute(JSON.parse(body));
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ result }));
    }),
  );

  const mockFetch = (url, init) => {
    const u = new URL(String(url));
    if (u.hostname === "redis.invalid") {
      return fetch("http://127.0.0.1:" + redisPort + "/", init);
    }
    if (u.hostname === "studio.example") {
      return fetch("http://127.0.0.1:" + studioPort + u.pathname, init);
    }
    throw new Error("Unexpected outbound request: " + url);
  };

  let logs = "";
  for (const stream of [process.stdout, process.stderr]) {
    const originalWrite = stream.write.bind(stream);
    t.mock.method(stream, "write", (chunk, ...rest) => {
      // Preserve Node's V8-serialized test-runner IPC frames under process isolation.
      if (
        Buffer.isBuffer(chunk) &&
        chunk.length >= 2 &&
        chunk[0] === 0xff &&
        chunk[1] === 0x0f
      ) {
        return originalWrite(chunk, ...rest);
      }
      logs += String(chunk);
      return true;
    });
  }

  const cookie = makeSessionCookie();
  const opts = {
    env: baseEnv,
    request: mockFetch,
    clockSec: () => clock,
    revokeOptions: {
      immediateAttempts: 2,
      immediateRetryDelayMs: 10,
      baseBackoffSec: 30,
      maxBackoffSec: 3600,
    },
  };

  // Opt in first -> MUST NOT call Studio /revoke
  const optIn = await callRouter("/api/feedback/consent", {
    ...opts,
    body: { numericTraceOptIn: true, replayVideoOptIn: true },
    headers: { cookie, origin },
  });
  assert.equal(optIn.status, 200);
  assert.equal(receivedRevokes.length, 0);

  // Store feedback + guidance to confirm atomic local deletion on withdrawal
  redisDouble.feedbackDb.set("mx:fb:" + testSub, [JSON.stringify({ id: "1" })]);
  redisDouble.feedbackDb.set("mx:guidance:" + testSub, ["Keep steady"]);

  // Withdraw consent while Studio returns 503 -> must delete local data AND durably enqueue!
  const withdraw = await callRouter("/api/feedback/consent", {
    ...opts,
    body: { numericTraceOptIn: false, replayVideoOptIn: false },
    headers: { cookie, origin },
  });
  assert.equal(withdraw.status, 202);
  assert.deepEqual(withdraw.data.consent, {
    numericTraceOptIn: false,
    replayVideoOptIn: false,
  });
  assert.equal(withdraw.data.studioRevocation.status, "queued");
  const key = withdraw.data.studioRevocation.idempotencyKey;
  assert.match(key, /^[0-9a-f]{64}$/);
  assert.equal(withdraw.data.studioRevocation.nextAttemptAt, clock + 30);
  assert.equal(redisDouble.feedbackDb.size, 0);
  assert.equal(redisDouble.queueState.due.size, 1);
  assert.equal(redisDouble.queueState.items.size, 1);
  assert.equal(receivedRevokes.length, 2); // 2 immediate attempts before enqueueing

  // Drain before nextAttemptAt -> respects backoff, claims 0
  const earlyDrain = await callRouter("/api/studio/revoke/drain", {
    ...opts,
    body: {},
    headers: { authorization: "Bearer " + drainSecret },
  });
  assert.equal(earlyDrain.status, 200);
  assert.deepEqual(earlyDrain.data, {
    ok: true,
    claimed: 0,
    delivered: 0,
    requeued: 0,
    deadLettered: 0,
    remaining: 1,
    deadLetterCount: 0,
  });

  // Advance clock +30s while Studio is still 503 -> requeued with 60s backoff
  clock += 30;
  const retryFailDrain = await callRouter("/api/studio/revoke/drain", {
    ...opts,
    body: { maxBatch: 10 },
    headers: { authorization: "Bearer " + drainSecret },
  });
  assert.equal(retryFailDrain.status, 200);
  assert.deepEqual(retryFailDrain.data, {
    ok: true,
    claimed: 1,
    delivered: 0,
    requeued: 1,
    deadLettered: 0,
    remaining: 1,
    deadLetterCount: 0,
  });
  const storedItem = JSON.parse(redisDouble.queueState.items.get(key));
  assert.equal(storedItem.attempts, 2);
  assert.equal(storedItem.nextAttemptAt, clock + 60);
  assert.equal(storedItem.lastStatus, 503);
  assert.equal(storedItem.lastError, "http_503");

  // Studio recovers! Advance clock +60s and drain -> idempotent delivery & queue cleared!
  studioMode = "200";
  clock += 60;
  const successDrain = await callRouter("/api/studio/revoke/drain", {
    ...opts,
    body: {},
    headers: { authorization: "Bearer " + drainSecret },
  });
  assert.equal(successDrain.status, 200);
  assert.deepEqual(successDrain.data, {
    ok: true,
    claimed: 1,
    delivered: 1,
    requeued: 0,
    deadLettered: 0,
    remaining: 0,
    deadLetterCount: 0,
  });
  assert.equal(redisDouble.queueState.due.size, 0);
  assert.equal(redisDouble.queueState.items.size, 0);
  assert.equal(redisDouble.queueState.dlq.size, 0);

  // Verify idempotency key matched across every attempt and final delivery succeeded
  assert.equal(receivedRevokes.length, 4);
  for (const r of receivedRevokes) {
    assert.equal(r.idempotencyKey, key);
    assert.equal(r.sub, testSub);
  }
  assert.equal(receivedRevokes.at(-1).mode, "200");

  // Subsequent drain is a clean no-op
  const noopDrain = await callRouter("/api/studio/revoke/drain", {
    ...opts,
    headers: { authorization: "Bearer " + drainSecret },
  });
  assert.equal(noopDrain.status, 200);
  assert.equal(noopDrain.data.claimed, 0);
  assert.equal(noopDrain.data.remaining, 0);

  t.mock.restoreAll();

  // Zero-leak verification: no secrets, tokens, emails, names, or cookies anywhere in Redis commands, responses, or logs
  const auditBlob = JSON.stringify([
    redisDouble.commands,
    withdraw,
    earlyDrain,
    retryFailDrain,
    successDrain,
    logs,
  ]);
  for (const secret of [
    studioSecret,
    drainSecret,
    sessionSecret,
    redisToken,
    cookie,
    testEmail,
    testName,
    "private-id",
    "Bearer ",
  ]) {
    assert.ok(
      !auditBlob.includes(secret),
      `Sensitive value leaked into Redis/responses/logs: ${secret.slice(0, 12)}`,
    );
  }
  assert.equal(logs, "");
});

test("live loopback ECONNREFUSED with Redis env vars unset falls back to in-memory queue and drains when Studio starts", async (t) => {
  resetFallbackRevokeQueueStore();
  t.after(() => resetFallbackRevokeQueueStore());

  // Reserve a loopback port and close it immediately so fetch hits real ECONNREFUSED
  const probe = createServer();
  const deadPort = await new Promise((resolve) =>
    probe.listen(0, "127.0.0.1", () => resolve(probe.address().port)),
  );
  await new Promise((resolve) => probe.close(resolve));

  const noRedisEnv = {
    PUBLIC_ORIGIN: origin,
    STUDIO_INGEST_REVOKE_URL: `http://127.0.0.1:${deadPort}/revoke`,
    STUDIO_INGEST_SHARED_SECRET: studioSecret,
    CRON_SECRET: cronSecret,
  };

  let clock = Math.floor(Date.now() / 1000);
  const enq = await enqueueOrDeliverStudioRevocation(noRedisEnv, {
    sub: testSub,
    clockSec: () => clock,
    allowLoopbackHttp: true,
    immediateAttempts: 1,
    immediateRetryDelayMs: 0,
    immediateTimeoutMs: 1500,
    baseBackoffSec: 15,
  });
  assert.equal(enq.ok, true);
  assert.equal(enq.status, "queued");
  assert.equal(enq.httpStatus, 202);
  assert.equal(enq.nextAttemptAt, clock + 15);

  // Now bring Studio online on that exact same loopback port!
  const deliveredKeys = [];
  await listen(
    t,
    createServer(async (req, res) => {
      let body = "";
      for await (const c of req) body += c;
      const bearer = /^Bearer (\S+)$/.exec(req.headers.authorization || "")?.[1];
      const claims = verify(studioSecret, "studio-revoke", bearer, 30);
      assert.ok(claims);
      assert.equal(claims.sub, testSub);
      deliveredKeys.push(req.headers["idempotency-key"]);
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: true, revoked: true }));
    }),
    deadPort,
  );

  // Advance clock and drain via router.mjs using CRON_SECRET and unset Redis env vars (in-memory fallback!)
  clock += 15;
  const drain = await callRouter("/api/studio/revoke/drain", {
    env: noRedisEnv,
    clockSec: () => clock,
    allowLoopbackHttp: true,
    headers: { authorization: "Bearer " + cronSecret },
  });
  assert.equal(drain.status, 200);
  assert.deepEqual(drain.data, {
    ok: true,
    claimed: 1,
    delivered: 1,
    requeued: 0,
    deadLettered: 0,
    remaining: 0,
    deadLetterCount: 0,
  });
  assert.deepEqual(deliveredKeys, [enq.idempotencyKey]);
});

test("partial consent withdrawal (replayVideoOptIn true -> false) triggers Studio revocation while opt-in does not", async () => {
  const queue = createMemoryRevokeQueueStore();
  const redisDouble = makeFeedbackAndQueueRedisDouble();
  let studioCalls = 0;
  const mockFetch = async (url) => {
    if (String(url).includes("/revoke")) {
      studioCalls++;
      return Response.json({ ok: true, revoked: true }, { status: 200 });
    }
    throw new Error("Unexpected URL: " + url);
  };
  const cookie = makeSessionCookie();
  const opts = {
    env: baseEnv,
    request: mockFetch,
    feedbackDb: async (cmd) => redisDouble.execute(cmd),
    revokeQueue: queue,
  };

  // Opt in to replay video -> no revoke
  assert.equal(
    (
      await callRouter("/api/feedback/consent", {
        ...opts,
        body: { numericTraceOptIn: true, replayVideoOptIn: true },
        headers: { cookie, origin },
      })
    ).status,
    200,
  );
  assert.equal(studioCalls, 0);

  // Disable replayVideoOptIn while keeping numericTraceOptIn -> triggers Studio revoke!
  const partial = await callRouter("/api/feedback/consent", {
    ...opts,
    body: { numericTraceOptIn: true, replayVideoOptIn: false },
    headers: { cookie, origin },
  });
  assert.equal(partial.status, 200);
  assert.equal(partial.data.studioRevocation.status, "confirmed");
  assert.equal(studioCalls, 1);

  // Re-submitting { true, false } when already { true, false } does not re-trigger revoke
  const unchanged = await callRouter("/api/feedback/consent", {
    ...opts,
    body: { numericTraceOptIn: true, replayVideoOptIn: false },
    headers: { cookie, origin },
  });
  assert.equal(unchanged.status, 200);
  assert.equal(unchanged.data.studioRevocation, undefined);
  assert.equal(studioCalls, 1);
});

test("fail-closed gates: malformed revoke URL, unreachable Redis when configured, queue full, dead-lettering and lease protection", async () => {
  const cookie = makeSessionCookie();
  const redisDouble = makeFeedbackAndQueueRedisDouble();

  // 1. Malformed STUDIO_INGEST_REVOKE_URL fails closed with 503 (never silently succeeds)
  const badUrlRes = await callRouter("/api/feedback/consent", {
    env: {
      ...baseEnv,
      STUDIO_INGEST_REVOKE_URL: "http://insecure.example/revoke",
    },
    feedbackDb: async (cmd) => redisDouble.execute(cmd),
    body: { numericTraceOptIn: false, replayVideoOptIn: false },
    headers: { cookie, origin },
  });
  assert.equal(badUrlRes.status, 503);
  assert.equal(badUrlRes.data.studioRevocation.status, "misconfigured");

  // 2. When Redis env vars ARE configured but Redis fails, enqueue fails closed with 503 (no silent volatile fallback)
  const redisDown = await enqueueOrDeliverStudioRevocation(baseEnv, {
    sub: testSub,
    request: async () => {
      throw new Error("ECONNREFUSED");
    },
    immediateAttempts: 1,
    immediateRetryDelayMs: 0,
  });
  assert.equal(redisDown.ok, false);
  assert.equal(redisDown.status, "enqueue_failed");
  assert.equal(redisDown.httpStatus, 503);

  // 3. Queue full fails closed with 503
  const smallQueue = createMemoryRevokeQueueStore();
  let clock = 1700000000;
  const failFetch = async () => Response.json({ ok: false }, { status: 503 });
  const first = await enqueueOrDeliverStudioRevocation(baseEnv, {
    sub: testSub,
    request: failFetch,
    store: smallQueue,
    clockSec: () => clock,
    immediateAttempts: 1,
    immediateRetryDelayMs: 0,
    maxQueueSize: 1,
  });
  assert.equal(first.httpStatus, 202);
  const second = await enqueueOrDeliverStudioRevocation(baseEnv, {
    sub: testSub,
    request: failFetch,
    store: smallQueue,
    clockSec: () => clock + 1,
    immediateAttempts: 1,
    immediateRetryDelayMs: 0,
    maxQueueSize: 1,
  });
  assert.equal(second.ok, false);
  assert.equal(second.httpStatus, 503);
  assert.equal(second.status, "enqueue_failed");

  // 4. Exhausted maxRetryAttempts moves item to DLQ (never silently dropped)
  const dlqStore = createMemoryRevokeQueueStore();
  const enq2 = await enqueueOrDeliverStudioRevocation(baseEnv, {
    sub: testSub,
    request: failFetch,
    store: dlqStore,
    clockSec: () => clock,
    immediateAttempts: 1,
    immediateRetryDelayMs: 0,
    maxRetryAttempts: 2,
    baseBackoffSec: 10,
  });
  assert.equal(enq2.httpStatus, 202);
  clock += 10;
  const drained = await drainStudioRevocationQueue(baseEnv, {
    store: dlqStore,
    request: failFetch,
    clockSec: () => clock,
    baseBackoffSec: 10,
  });
  assert.deepEqual(drained, {
    ok: true,
    claimed: 1,
    delivered: 0,
    requeued: 0,
    deadLettered: 1,
    remaining: 0,
    deadLetterCount: 1,
  });
  const snap = dlqStore.snapshot();
  assert.equal(
    snap.dlq[enq2.idempotencyKey].reason,
    "max_attempts_exhausted",
  );
  assert.equal(snap.dlq[enq2.idempotencyKey].lastError, "http_503");

  // 5. Non-retryable 4xx (e.g. 400) goes straight to DLQ and returns 502
  const rejectStore = createMemoryRevokeQueueStore();
  const badReq = await enqueueOrDeliverStudioRevocation(baseEnv, {
    sub: testSub,
    request: async () => Response.json({ ok: false }, { status: 400 }),
    store: rejectStore,
    clockSec: () => clock + 5,
    immediateAttempts: 2,
    immediateRetryDelayMs: 0,
  });
  assert.equal(badReq.ok, false);
  assert.equal(badReq.httpStatus, 502);
  assert.equal(badReq.status, "dead_lettered");
  assert.equal((await rejectStore.stats()).deadLetter, 1);
  assert.equal(
    rejectStore.snapshot().dlq[badReq.idempotencyKey].reason,
    "non_retryable_4xx",
  );

  // 6. Lease prevents double-claim while in flight and recovers after lease expiry
  const leaseStore = createMemoryRevokeQueueStore();
  const t0 = 1700001000;
  await enqueueOrDeliverStudioRevocation(baseEnv, {
    sub: testSub,
    request: failFetch,
    store: leaseStore,
    clockSec: () => t0,
    immediateAttempts: 1,
    immediateRetryDelayMs: 0,
    baseBackoffSec: 10,
  });
  const claimed1 = await leaseStore.claim({
    nowSec: t0 + 10,
    limit: 10,
    leaseSec: 60,
  });
  assert.equal(claimed1.length, 1);
  // Overlapping worker within 60s lease sees 0 items
  const claimed2 = await leaseStore.claim({
    nowSec: t0 + 30,
    limit: 10,
    leaseSec: 60,
  });
  assert.equal(claimed2.length, 0);
  // After 60s lease expires without ack, item is claimable again!
  const claimed3 = await leaseStore.claim({
    nowSec: t0 + 70,
    limit: 10,
    leaseSec: 60,
  });
  assert.equal(claimed3.length, 1);
});

test("POST /api/studio/revoke/drain strictly enforces auth, methods, trust headers, body schema and single Vercel router", async (t) => {
  // Verify webapp/api/ still contains strictly router.mjs
  assert.deepEqual(readdirSync("api", { recursive: true }), ["router.mjs"]);

  const queue = createMemoryRevokeQueueStore();
  const opts = { env: baseEnv, revokeQueue: queue };

  // Method enforcement
  for (const method of ["GET", "PUT", "DELETE", "OPTIONS"]) {
    assert.equal(
      (await callRouter("/api/studio/revoke/drain", { ...opts, method })).status,
      405,
    );
  }
  // Query string rejected
  assert.equal(
    (
      await callRouter("/api/studio/revoke/drain?batch=1", {
        ...opts,
        headers: { authorization: "Bearer " + drainSecret },
      })
    ).status,
    400,
  );
  // Host / proto / cross-site / foreign origin rejected with 403
  for (const badHeaders of [
    { host: "evil.example" },
    { "x-forwarded-proto": "http" },
    { "sec-fetch-site": "cross-site" },
    { origin: "https://evil.example" },
  ]) {
    assert.equal(
      (
        await callRouter("/api/studio/revoke/drain", {
          ...opts,
          headers: { authorization: "Bearer " + drainSecret, ...badHeaders },
        })
      ).status,
      403,
    );
  }
  // Missing / wrong / malformed bearer secret rejected with 401
  for (const authHeader of [
    undefined,
    "",
    "Basic " + drainSecret,
    "Bearer wrong-secret",
    "Bearer " + drainSecret.slice(0, -1) + "x",
    "Bearer " + drainSecret + "extra",
  ]) {
    const headers = authHeader === undefined ? {} : { authorization: authHeader };
    assert.equal(
      (await callRouter("/api/studio/revoke/drain", { ...opts, headers })).status,
      401,
    );
  }
  // Unconfigured or weak (<32-char) drain secret fails closed with 503
  for (const badSecretEnv of [
    { ...baseEnv, STUDIO_REVOKE_DRAIN_SECRET: "", CRON_SECRET: "" },
    { ...baseEnv, STUDIO_REVOKE_DRAIN_SECRET: "too-short", CRON_SECRET: cronSecret },
  ]) {
    assert.equal(
      (
        await callRouter("/api/studio/revoke/drain", {
          ...opts,
          env: badSecretEnv,
          headers: { authorization: "Bearer " + cronSecret },
        })
      ).status,
      503,
    );
  }
  // Invalid JSON body parameters rejected with 400
  for (const badBody of [
    { maxBatch: 0 },
    { maxBatch: 51 },
    { maxBatch: "10" },
    { unknown: true },
    [1],
  ]) {
    assert.equal(
      (
        await callRouter("/api/studio/revoke/drain", {
          ...opts,
          body: badBody,
          headers: { authorization: "Bearer " + drainSecret },
        })
      ).status,
      400,
    );
  }
  // Unconfigured Studio revocation endpoint fails closed with 503
  assert.equal(
    (
      await callRouter("/api/studio/revoke/drain", {
        ...opts,
        env: {
          PUBLIC_ORIGIN: origin,
          STUDIO_REVOKE_DRAIN_SECRET: drainSecret,
        },
        headers: { authorization: "Bearer " + drainSecret },
      })
    ).status,
    503,
  );
  // Valid call through default api/router.mjs handler works cleanly
  const prevOrigin = process.env.PUBLIC_ORIGIN;
  const prevSecret = process.env.STUDIO_REVOKE_DRAIN_SECRET;
  const prevRevoke = process.env.STUDIO_INGEST_REVOKE_URL;
  const prevShared = process.env.STUDIO_INGEST_SHARED_SECRET;
  process.env.PUBLIC_ORIGIN = origin;
  process.env.STUDIO_REVOKE_DRAIN_SECRET = drainSecret;
  process.env.STUDIO_INGEST_REVOKE_URL = "https://studio.example/revoke";
  process.env.STUDIO_INGEST_SHARED_SECRET = studioSecret;
  t.after(() => {
    for (const [k, v] of [
      ["PUBLIC_ORIGIN", prevOrigin],
      ["STUDIO_REVOKE_DRAIN_SECRET", prevSecret],
      ["STUDIO_INGEST_REVOKE_URL", prevRevoke],
      ["STUDIO_INGEST_SHARED_SECRET", prevShared],
    ]) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
    resetFallbackRevokeQueueStore();
  });
  let code;
  let body;
  await handler(
    {
      url: "/api/studio/revoke/drain",
      method: "POST",
      headers: {
        host: "mirrxor.com",
        "x-forwarded-proto": "https",
        authorization: "Bearer " + drainSecret,
      },
    },
    {
      setHeader() {},
      writeHead(s) {
        code = s;
        return this;
      },
      end(d) {
        body = JSON.parse(d);
      },
    },
  );
  assert.equal(code, 200);
  assert.equal(body.ok, true);
  assert.equal(body.remaining, 0);
});

test("M2/M3/M5 unification regressions: signed revokedAt, single-clip revoke proxy, numeric-only drop, loopback ingest-token", async () => {
  // M2: signed revokedAt embedded in studio-revoke bearer token
  const t1 = 1700000500;
  const tokWithRev = issueStudioRevokeToken(baseEnv, testSub, 30, { revokedAt: t1 });
  const revClaims = verify(studioSecret, "studio-revoke", tokWithRev, 30);
  assert.ok(revClaims);
  assert.equal(revClaims.revokedAt, t1);

  // M3b: dropping ONLY numericTraceOptIn while keeping replayVideoOptIn: true does NOT fire Studio /revoke
  const queue = createMemoryRevokeQueueStore();
  const redisDouble = makeFeedbackAndQueueRedisDouble();
  let revokeCalls = [];
  const mockFetch = async (url, init) => {
    const parsed = JSON.parse(init.body);
    revokeCalls.push({ url: String(url), body: parsed, headers: init.headers });
    return Response.json(
      {
        ok: true,
        revoked: true,
        nukedCount: parsed.ingestId ? 1 : 0,
        nukedIngestIds: parsed.ingestId ? [parsed.ingestId] : [],
      },
      { status: 200 },
    );
  };
  const cookie = makeSessionCookie();
  const opts = {
    env: baseEnv,
    request: mockFetch,
    feedbackDb: async (cmd) => redisDouble.execute(cmd),
    revokeQueue: queue,
  };
  await callRouter("/api/feedback/consent", {
    ...opts,
    body: { numericTraceOptIn: true, replayVideoOptIn: true },
    headers: { cookie, origin },
  });
  const dropNumeric = await callRouter("/api/feedback/consent", {
    ...opts,
    body: { numericTraceOptIn: false, replayVideoOptIn: true },
    headers: { cookie, origin },
  });
  assert.equal(dropNumeric.status, 200);
  assert.equal(dropNumeric.data.studioRevocation, undefined);
  assert.equal(revokeCalls.length, 0);

  // M3a: POST /api/studio/revoke-clip authenticates, validates ingestId, and proxies single-clip revoke
  const clipId = "a".repeat(32);
  assert.equal(
    (
      await callRouter("/api/studio/revoke-clip", {
        ...opts,
        method: "GET",
        headers: { cookie, origin },
      })
    ).status,
    405,
  );
  assert.equal(
    (
      await callRouter("/api/studio/revoke-clip", {
        ...opts,
        body: { ingestId: clipId },
        headers: { origin },
      })
    ).status,
    401,
  );
  assert.equal(
    (
      await callRouter("/api/studio/revoke-clip", {
        ...opts,
        body: { ingestId: "not-hex" },
        headers: { cookie, origin },
      })
    ).status,
    400,
  );
  const singleRev = await callRouter("/api/studio/revoke-clip", {
    ...opts,
    body: { ingestId: clipId },
    headers: { cookie, origin },
  });
  assert.equal(singleRev.status, 200);
  assert.equal(singleRev.data.ok, true);
  assert.deepEqual(singleRev.data.nukedIngestIds, [clipId]);
  assert.equal(singleRev.data.studioRevocation.status, "confirmed");
  assert.equal(revokeCalls.length, 1);
  assert.equal(revokeCalls[0].body.ingestId, clipId);

  // M5: /api/auth/google/ingest-token honors allowLoopbackHttp for loopback only
  const loopbackEnv = {
    ...baseEnv,
    STUDIO_INGEST_URL: "http://127.0.0.1:45555/ingest",
  };
  assert.equal(
    (
      await callRouter("/api/auth/google/ingest-token", {
        ...opts,
        env: loopbackEnv,
        allowLoopbackHttp: false,
        body: {},
        headers: { cookie, origin },
      })
    ).status,
    503,
  );
  const lbOk = await callRouter("/api/auth/google/ingest-token", {
    ...opts,
    env: loopbackEnv,
    allowLoopbackHttp: true,
    body: {},
    headers: { cookie, origin },
  });
  assert.equal(lbOk.status, 200);
  assert.equal(lbOk.data.url, "http://127.0.0.1:45555/ingest");
  assert.equal(
    (
      await callRouter("/api/auth/google/ingest-token", {
        ...opts,
        env: { ...baseEnv, STUDIO_INGEST_URL: "http://studio.example/ingest" },
        allowLoopbackHttp: true,
        body: {},
        headers: { cookie, origin },
      })
    ).status,
    503,
  );
});
