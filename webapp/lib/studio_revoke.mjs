import { createHash, timingSafeEqual } from "node:crypto";
import { setTimeout as delay } from "node:timers/promises";
import { sign, now } from "./signed.mjs";
import { redis } from "./store.mjs";
import { trusted } from "./relay.mjs";

const MAX_REVOKE_TTL_SEC = 30;
const INGEST_ID_RE = /^[0-9a-f]{32}$/;
const IDEMPOTENCY_KEY_RE = /^[0-9a-f]{64}$/;

export const STUDIO_REVOKE_QUEUE_KEYS = Object.freeze({
  due: "mx:studio:revoke:due",
  items: "mx:studio:revoke:items",
  dlq: "mx:studio:revoke:dlq",
});

export const DEFAULT_MAX_QUEUE_SIZE = 10000;
export const DEFAULT_MAX_DLQ_SIZE = 10000;
export const DEFAULT_MAX_RETRY_ATTEMPTS = 12;
export const DEFAULT_BASE_BACKOFF_SEC = 30;
export const DEFAULT_MAX_BACKOFF_SEC = 3600;
export const DEFAULT_LEASE_SEC = 60;
export const DEFAULT_MAX_BATCH = 20;
export const HARD_MAX_BATCH = 50;

// Atomic Redis Lua queue transaction for durable Studio consent-withdrawal retries.
// Stores ONLY opaque idempotency keys, hashed account subjects (sub), timestamps,
// attempt counters, and safe status codes. Never stores tokens, secrets, or emails.
export const studioRevokeQueueScript = `
local due, items, dlq = KEYS[1], KEYS[2], KEYS[3]
local op = ARGV[1]
local p = cjson.decode(ARGV[2])

if op == 'enqueue' then
  local item = p.item
  local key = item.idempotencyKey
  if redis.call('HEXISTS', items, key) == 1 then
    return '{"status":"duplicate"}'
  end
  if redis.call('ZCARD', due) >= p.maxQueueSize then
    return '{"status":"queue_full"}'
  end
  redis.call('HSET', items, key, cjson.encode(item))
  redis.call('ZADD', due, item.nextAttemptAt, key)
  return '{"status":"enqueued"}'
end

if op == 'claim' then
  local keys = redis.call('ZRANGEBYSCORE', due, '-inf', p.nowSec, 'LIMIT', 0, p.limit)
  local claimed = {}
  for _, k in ipairs(keys) do
    local raw = redis.call('HGET', items, k)
    if not raw then
      redis.call('ZREM', due, k)
    else
      redis.call('ZADD', due, p.nowSec + p.leaseSec, k)
      table.insert(claimed, raw)
    end
  end
  if #claimed == 0 then
    return '{"items":[]}'
  end
  return cjson.encode({ items = claimed })
end

if op == 'ack' then
  local removed = redis.call('ZREM', due, p.idempotencyKey)
  redis.call('HDEL', items, p.idempotencyKey)
  return cjson.encode({ removed = removed })
end

if op == 'nack' then
  local item = p.item
  local key = item.idempotencyKey
  if redis.call('HEXISTS', items, key) == 0 then
    return '{"status":"missing"}'
  end
  redis.call('HSET', items, key, cjson.encode(item))
  redis.call('ZADD', due, item.nextAttemptAt, key)
  return '{"status":"requeued"}'
end

if op == 'dead_letter' then
  local item = p.item
  local key = item.idempotencyKey
  redis.call('ZREM', due, key)
  redis.call('HDEL', items, key)
  if redis.call('HEXISTS', dlq, key) == 0 and redis.call('HLEN', dlq) >= p.maxDlqSize then
    return '{"status":"dlq_full"}'
  end
  redis.call('HSET', dlq, key, cjson.encode(item))
  return '{"status":"dead_lettered"}'
end

if op == 'stats' then
  return cjson.encode({
    pending = redis.call('ZCARD', due),
    deadLetter = redis.call('HLEN', dlq)
  })
end

return '{"error":"unknown_op"}'
`;

function validSchemeForURL(url, allowLoopbackHttp) {
  return (
    url.protocol === "https:" ||
    (allowLoopbackHttp &&
      url.protocol === "http:" &&
      (url.hostname === "127.0.0.1" ||
        url.hostname === "::1" ||
        url.hostname === "[::1]"))
  );
}

/**
 * Inspect Studio revocation configuration with explicit fail-closed distinction:
 * - "configured": valid URL + >=32-char STUDIO_INGEST_SHARED_SECRET
 * - "invalid": STUDIO_INGEST_REVOKE_URL was explicitly set but malformed, insecure,
 *   or missing a >=32-char STUDIO_INGEST_SHARED_SECRET (never falls back silently)
 * - "unconfigured": neither STUDIO_INGEST_REVOKE_URL nor valid STUDIO_INGEST_URL is set
 */
export function studioRevokeConfig(
  env = process.env,
  { allowLoopbackHttp = false } = {},
) {
  const hasSecret =
    typeof env?.STUDIO_INGEST_SHARED_SECRET === "string" &&
    env.STUDIO_INGEST_SHARED_SECRET.length >= 32;
  const rawRevoke =
    typeof env?.STUDIO_INGEST_REVOKE_URL === "string"
      ? env.STUDIO_INGEST_REVOKE_URL.trim()
      : "";
  if (rawRevoke.length > 0) {
    try {
      const url = new URL(rawRevoke);
      if (
        hasSecret &&
        validSchemeForURL(url, allowLoopbackHttp) &&
        url.href === url.origin + "/revoke"
      ) {
        return { status: "configured", url: url.href };
      }
    } catch {}
    return { status: "invalid", url: null };
  }

  const rawIngest =
    typeof env?.STUDIO_INGEST_URL === "string"
      ? env.STUDIO_INGEST_URL.trim()
      : "";
  if (rawIngest.length > 0) {
    try {
      const url = new URL(rawIngest);
      if (
        hasSecret &&
        validSchemeForURL(url, allowLoopbackHttp) &&
        url.href === url.origin + "/ingest"
      ) {
        return { status: "configured", url: url.origin + "/revoke" };
      }
    } catch {}
  }
  return { status: "unconfigured", url: null };
}

/**
 * Derive the Studio /revoke endpoint from STUDIO_INGEST_REVOKE_URL (preferred)
 * or STUDIO_INGEST_URL (e74911e compatible).
 */
export function studioRevokeURL(
  env = process.env,
  { allowLoopbackHttp = false } = {},
) {
  return studioRevokeConfig(env, { allowLoopbackHttp }).url;
}

/**
 * Deterministic, opaque 64-hex idempotency key for a Studio withdrawal order.
 */
export function computeRevokeIdempotencyKey(sub, revokedAt, ingestId = null) {
  if (typeof sub !== "string" || sub.length === 0 || sub.length > 128) {
    throw new Error("sub must be a non-empty string up to 128 characters");
  }
  if (!Number.isFinite(revokedAt) || revokedAt < 0) {
    throw new Error(
      "revokedAt must be a non-negative finite unix timestamp in seconds",
    );
  }
  if (ingestId !== null && ingestId !== undefined && !INGEST_ID_RE.test(ingestId)) {
    throw new Error("ingestId must be 32 lowercase hex characters");
  }
  return createHash("sha256")
    .update(
      "mirrxor/studio-revoke/v1:" +
        sub +
        ":" +
        Math.floor(revokedAt) +
        ":" +
        (ingestId || "*"),
    )
    .digest("hex");
}

/**
 * Bounded exponential backoff in seconds: base * 2^(attempts - 1), capped at max.
 */
export function computeBackoffSec(
  attempts,
  {
    baseBackoffSec = DEFAULT_BASE_BACKOFF_SEC,
    maxBackoffSec = DEFAULT_MAX_BACKOFF_SEC,
  } = {},
) {
  const n = Math.max(1, Math.floor(Number(attempts) || 1));
  const exp = Math.min(20, n - 1);
  const raw = baseBackoffSec * Math.pow(2, exp);
  return Math.min(maxBackoffSec, Math.max(1, Math.floor(raw)));
}

/**
 * Issue a short-lived (<= 30 s) signed "studio-revoke" bearer token for a subject hash.
 * Optional authoritative `revokedAt` (unix seconds) is embedded inside the HMAC-signed
 * claims so delayed queue drains preserve the original withdrawal timestamp (M2).
 */
export function issueStudioRevokeToken(
  env,
  sub,
  ttlSec = MAX_REVOKE_TTL_SEC,
  { revokedAt = undefined } = {},
) {
  if (
    typeof env?.STUDIO_INGEST_SHARED_SECRET !== "string" ||
    env.STUDIO_INGEST_SHARED_SECRET.length < 32
  ) {
    throw new Error(
      "STUDIO_INGEST_SHARED_SECRET must be at least 32 characters",
    );
  }
  if (typeof sub !== "string" || sub.length === 0) {
    throw new Error("sub must be a non-empty string");
  }
  if (!Number.isInteger(ttlSec) || ttlSec < 1 || ttlSec > MAX_REVOKE_TTL_SEC) {
    throw new Error(`ttlSec must be an integer in 1..${MAX_REVOKE_TTL_SEC}`);
  }
  const claims = { sub };
  if (revokedAt !== undefined && revokedAt !== null) {
    if (!Number.isFinite(revokedAt) || revokedAt < 0) {
      throw new Error(
        "revokedAt must be a non-negative finite unix timestamp in seconds",
      );
    }
    claims.revokedAt = Math.floor(revokedAt);
  }
  return sign(env.STUDIO_INGEST_SHARED_SECRET, "studio-revoke", claims, ttlSec);
}

export function isRetryableRevokeFailure(result) {
  const s = result?.status ?? 0;
  return s === 0 || s === 408 || s === 429 || (s >= 500 && s <= 599);
}

export function sanitizeRevokeErrorCode(result) {
  const s = result?.status ?? 0;
  if (Number.isInteger(s) && s >= 100 && s <= 599) return "http_" + s;
  if (result?.error === "timeout") return "timeout";
  if (result?.error === "unconfigured") return "unconfigured";
  if (result?.error === "network_error") return "network_error";
  return "studio_unavailable";
}

function sanitizeQueueItem(item) {
  const key = item.idempotencyKey;
  if (typeof key !== "string" || !IDEMPOTENCY_KEY_RE.test(key)) {
    throw new Error("Invalid idempotencyKey");
  }
  if (
    typeof item.sub !== "string" ||
    item.sub.length === 0 ||
    item.sub.length > 128
  ) {
    throw new Error("Invalid sub");
  }
  const ingestId = item.ingestId ?? null;
  if (ingestId !== null && !INGEST_ID_RE.test(ingestId)) {
    throw new Error("Invalid ingestId");
  }
  const out = {
    idempotencyKey: key,
    sub: item.sub,
    revokedAt: Math.floor(item.revokedAt),
    ingestId,
    attempts: Math.max(0, Math.floor(item.attempts)),
    maxAttempts: Math.max(1, Math.floor(item.maxAttempts)),
    nextAttemptAt: Math.floor(item.nextAttemptAt),
    createdAt: Math.floor(item.createdAt),
    lastAttemptAt: Math.floor(item.lastAttemptAt),
    lastStatus: Number.isInteger(item.lastStatus) ? item.lastStatus : 0,
    lastError:
      typeof item.lastError === "string" &&
      /^[a-z0-9_]{1,40}$/.test(item.lastError)
        ? item.lastError
        : "studio_unavailable",
  };
  if (item.deadLetteredAt !== undefined) {
    out.deadLetteredAt = Math.floor(item.deadLetteredAt);
  }
  if (
    item.reason === "max_attempts_exhausted" ||
    item.reason === "non_retryable_4xx"
  ) {
    out.reason = item.reason;
  }
  return out;
}

/**
 * Send a signed consent withdrawal to Studio POST /revoke and retry transient failures
 * until Studio confirms HTTP 200 or maxAttempts is exhausted.
 */
export async function propagateStudioRevocation(
  env,
  {
    sub,
    revokedAt = now(),
    ingestId = null,
    idempotencyKey = null,
    request = fetch,
    maxAttempts = 3,
    retryDelayMs = 200,
    timeoutMs = 8000,
    allowLoopbackHttp = false,
  } = {},
) {
  const revokeUrl = studioRevokeURL(env, { allowLoopbackHttp });
  if (!revokeUrl) {
    return {
      ok: false,
      confirmed: false,
      status: 0,
      attempts: 0,
      error: "unconfigured",
    };
  }
  if (!Number.isFinite(revokedAt) || revokedAt < 0) {
    throw new Error(
      "revokedAt must be a non-negative finite unix timestamp in seconds",
    );
  }
  if (ingestId !== null && ingestId !== undefined && !INGEST_ID_RE.test(ingestId)) {
    throw new Error("ingestId must be 32 lowercase hex characters");
  }

  const key =
    idempotencyKey ?? computeRevokeIdempotencyKey(sub, revokedAt, ingestId);
  if (typeof key !== "string" || !IDEMPOTENCY_KEY_RE.test(key)) {
    throw new Error("idempotencyKey must be 64 lowercase hex characters");
  }

  const payload = { revokedAt: Math.floor(revokedAt) };
  if (ingestId) payload.ingestId = ingestId;
  const body = JSON.stringify(payload);
  const attemptsLimit = Math.max(1, Math.min(10, Math.trunc(maxAttempts)));

  let lastStatus = 0;
  let lastError = null;
  for (let attempt = 1; attempt <= attemptsLimit; attempt++) {
    const bearer = issueStudioRevokeToken(env, sub, MAX_REVOKE_TTL_SEC, {
      revokedAt: payload.revokedAt,
    });
    const headers = {
      Authorization: "Bearer " + bearer,
      "Content-Type": "application/json",
      "Idempotency-Key": key,
    };
    if (
      typeof env.PUBLIC_ORIGIN === "string" &&
      env.PUBLIC_ORIGIN.startsWith("https://")
    ) {
      headers.Origin = env.PUBLIC_ORIGIN;
    }
    try {
      const res = await request(revokeUrl, {
        method: "POST",
        redirect: "error",
        signal: AbortSignal.timeout(timeoutMs),
        headers,
        body,
      });
      lastStatus = res.status;
      let result = null;
      try {
        result = await res.json();
      } catch {}
      if (res.ok) {
        return {
          ok: true,
          confirmed: true,
          status: res.status,
          attempts: attempt,
          idempotencyKey: key,
          result,
        };
      }
      // Do not retry deterministic 4xx client rejections (except 408 / 429)
      if (
        res.status >= 400 &&
        res.status < 500 &&
        res.status !== 408 &&
        res.status !== 429
      ) {
        return {
          ok: false,
          confirmed: false,
          status: res.status,
          attempts: attempt,
          idempotencyKey: key,
          result,
        };
      }
    } catch (err) {
      lastStatus = 0;
      lastError =
        err?.name === "TimeoutError" || err?.name === "AbortError"
          ? "timeout"
          : "network_error";
    }
    if (attempt < attemptsLimit && retryDelayMs > 0) {
      await delay(retryDelayMs * attempt);
    }
  }
  return {
    ok: false,
    confirmed: false,
    status: lastStatus,
    attempts: attemptsLimit,
    idempotencyKey: key,
    error: lastError || "studio_unavailable",
  };
}

/**
 * Synchronous atomic in-memory executor mirroring studioRevokeQueueScript verbatim.
 * Used both as local/test fallback when Redis env vars are unset and inside offline
 * Upstash REST test fixtures.
 */
export function executeStudioRevokeQueueLua(state, command) {
  const [verb, lua, numKeys, dueKey, itemsKey, dlqKey, op, rawPayload] = command;
  if (
    verb !== "EVAL" ||
    lua !== studioRevokeQueueScript ||
    numKeys !== 3 ||
    dueKey !== STUDIO_REVOKE_QUEUE_KEYS.due ||
    itemsKey !== STUDIO_REVOKE_QUEUE_KEYS.items ||
    dlqKey !== STUDIO_REVOKE_QUEUE_KEYS.dlq
  ) {
    throw new Error("Invalid studio revoke queue command");
  }
  const p = JSON.parse(rawPayload);
  if (op === "enqueue") {
    const key = p.item.idempotencyKey;
    if (state.items.has(key)) return JSON.stringify({ status: "duplicate" });
    if (state.due.size >= p.maxQueueSize)
      return JSON.stringify({ status: "queue_full" });
    state.items.set(key, JSON.stringify(p.item));
    state.due.set(key, p.item.nextAttemptAt);
    return JSON.stringify({ status: "enqueued" });
  }
  if (op === "claim") {
    const candidates = [...state.due.entries()]
      .filter(([, score]) => score <= p.nowSec)
      .sort((a, b) => a[1] - b[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
      .slice(0, p.limit);
    const claimed = [];
    for (const [k] of candidates) {
      const raw = state.items.get(k);
      if (!raw) {
        state.due.delete(k);
      } else {
        state.due.set(k, p.nowSec + p.leaseSec);
        claimed.push(raw);
      }
    }
    return JSON.stringify({ items: claimed });
  }
  if (op === "ack") {
    const removed = state.due.delete(p.idempotencyKey) ? 1 : 0;
    state.items.delete(p.idempotencyKey);
    return JSON.stringify({ removed });
  }
  if (op === "nack") {
    const key = p.item.idempotencyKey;
    if (!state.items.has(key)) return JSON.stringify({ status: "missing" });
    state.items.set(key, JSON.stringify(p.item));
    state.due.set(key, p.item.nextAttemptAt);
    return JSON.stringify({ status: "requeued" });
  }
  if (op === "dead_letter") {
    const key = p.item.idempotencyKey;
    state.due.delete(key);
    state.items.delete(key);
    if (!state.dlq.has(key) && state.dlq.size >= p.maxDlqSize) {
      return JSON.stringify({ status: "dlq_full" });
    }
    state.dlq.set(key, JSON.stringify(p.item));
    return JSON.stringify({ status: "dead_lettered" });
  }
  if (op === "stats") {
    return JSON.stringify({
      pending: state.due.size,
      deadLetter: state.dlq.size,
    });
  }
  return JSON.stringify({ error: "unknown_op" });
}

/**
 * Create a queue store backed by an Upstash Redis REST command runner (store.mjs::redis).
 */
export function createRedisRevokeQueueStore(db) {
  const exec = async (op, payload) => {
    const raw = await db([
      "EVAL",
      studioRevokeQueueScript,
      3,
      STUDIO_REVOKE_QUEUE_KEYS.due,
      STUDIO_REVOKE_QUEUE_KEYS.items,
      STUDIO_REVOKE_QUEUE_KEYS.dlq,
      op,
      JSON.stringify(payload),
    ]);
    return JSON.parse(raw);
  };
  return {
    backend: "redis",
    async enqueue(item, { maxQueueSize = DEFAULT_MAX_QUEUE_SIZE } = {}) {
      return exec("enqueue", { item: sanitizeQueueItem(item), maxQueueSize });
    },
    async claim({
      nowSec = now(),
      limit = DEFAULT_MAX_BATCH,
      leaseSec = DEFAULT_LEASE_SEC,
    } = {}) {
      const res = await exec("claim", {
        nowSec: Math.floor(nowSec),
        limit: Math.max(1, Math.min(HARD_MAX_BATCH, Math.trunc(limit))),
        leaseSec: Math.max(1, Math.trunc(leaseSec)),
      });
      return Array.isArray(res.items) ? res.items.map((s) => JSON.parse(s)) : [];
    },
    async ack(idempotencyKey) {
      return exec("ack", { idempotencyKey });
    },
    async nack(item) {
      return exec("nack", { item: sanitizeQueueItem(item) });
    },
    async deadLetter(item, { maxDlqSize = DEFAULT_MAX_DLQ_SIZE } = {}) {
      return exec("dead_letter", { item: sanitizeQueueItem(item), maxDlqSize });
    },
    async stats() {
      return exec("stats", {});
    },
  };
}

/**
 * Create an atomic in-memory queue store (fallback when Redis env vars are unset).
 */
export function createMemoryRevokeQueueStore() {
  const state = {
    due: new Map(),
    items: new Map(),
    dlq: new Map(),
  };
  const db = async (cmd) => executeStudioRevokeQueueLua(state, cmd);
  const store = createRedisRevokeQueueStore(db);
  return {
    ...store,
    backend: "memory",
    snapshot() {
      return {
        due: Object.fromEntries(state.due.entries()),
        items: Object.fromEntries(
          [...state.items.entries()].map(([k, v]) => [k, JSON.parse(v)]),
        ),
        dlq: Object.fromEntries(
          [...state.dlq.entries()].map(([k, v]) => [k, JSON.parse(v)]),
        ),
      };
    },
    clear() {
      state.due.clear();
      state.items.clear();
      state.dlq.clear();
    },
  };
}

const fallbackMemoryStore = createMemoryRevokeQueueStore();

export function resetFallbackRevokeQueueStore() {
  fallbackMemoryStore.clear();
}

export function isRedisEnvConfigured(env = process.env) {
  return Boolean(
    (typeof env?.UPSTASH_REDIS_REST_URL === "string" &&
      env.UPSTASH_REDIS_REST_URL.trim().length > 0) ||
      (typeof env?.KV_REST_API_URL === "string" &&
        env.KV_REST_API_URL.trim().length > 0),
  );
}

/**
 * Resolve the queue store:
 * 1. Explicit injected store (tests)
 * 2. Upstash Redis REST when UPSTASH_REDIS_REST_URL or KV_REST_API_URL is set (fails closed on bad Redis config!)
 * 3. Graceful in-memory fallback when Redis env vars are unset
 */
export function resolveRevokeQueueStore(
  env = process.env,
  request = fetch,
  injectedStore = null,
) {
  if (injectedStore) return injectedStore;
  if (isRedisEnvConfigured(env)) {
    return createRedisRevokeQueueStore(redis(env, request));
  }
  return fallbackMemoryStore;
}

/**
 * Attempt immediate Studio consent-withdrawal delivery; on transient failure
 * fail closed into the durable retry queue so withdrawal is NEVER silently dropped.
 */
export async function enqueueOrDeliverStudioRevocation(
  env,
  {
    sub,
    ingestId = null,
    request = fetch,
    store = null,
    clockSec = now,
    allowLoopbackHttp = false,
    immediateAttempts = 2,
    immediateRetryDelayMs = 150,
    immediateTimeoutMs = 3000,
    maxRetryAttempts = DEFAULT_MAX_RETRY_ATTEMPTS,
    baseBackoffSec = DEFAULT_BASE_BACKOFF_SEC,
    maxBackoffSec = DEFAULT_MAX_BACKOFF_SEC,
    maxQueueSize = DEFAULT_MAX_QUEUE_SIZE,
    maxDlqSize = DEFAULT_MAX_DLQ_SIZE,
    deadLetterOn4xx = true,
  } = {},
) {
  const cfg = studioRevokeConfig(env, { allowLoopbackHttp });
  if (cfg.status === "unconfigured") {
    return { ok: true, status: "unconfigured", httpStatus: 200 };
  }
  if (cfg.status === "invalid") {
    return { ok: false, status: "misconfigured", httpStatus: 503 };
  }

  const revokedAt = Math.floor(clockSec());
  const idempotencyKey = computeRevokeIdempotencyKey(sub, revokedAt, ingestId);

  const delivery = await propagateStudioRevocation(env, {
    sub,
    revokedAt,
    ingestId,
    idempotencyKey,
    request,
    maxAttempts: immediateAttempts,
    retryDelayMs: immediateRetryDelayMs,
    timeoutMs: immediateTimeoutMs,
    allowLoopbackHttp,
  });

  if (delivery.ok) {
    return {
      ok: true,
      status: "confirmed",
      httpStatus: 200,
      idempotencyKey,
      revokedAt,
      result: delivery.result,
    };
  }

  let queueStore;
  try {
    queueStore = resolveRevokeQueueStore(env, request, store);
  } catch {
    return {
      ok: false,
      status: "enqueue_failed",
      httpStatus: 503,
      idempotencyKey,
    };
  }

  const safeError = sanitizeRevokeErrorCode(delivery);
  if (isRetryableRevokeFailure(delivery)) {
    const backoff = computeBackoffSec(1, { baseBackoffSec, maxBackoffSec });
    const item = sanitizeQueueItem({
      idempotencyKey,
      sub,
      revokedAt,
      ingestId,
      attempts: 1,
      maxAttempts: maxRetryAttempts,
      nextAttemptAt: revokedAt + backoff,
      createdAt: revokedAt,
      lastAttemptAt: revokedAt,
      lastStatus: delivery.status,
      lastError: safeError,
    });
    try {
      const enq = await queueStore.enqueue(item, { maxQueueSize });
      if (enq.status === "enqueued" || enq.status === "duplicate") {
        return {
          ok: true,
          status: "queued",
          httpStatus: 202,
          idempotencyKey,
          revokedAt,
          nextAttemptAt: item.nextAttemptAt,
        };
      }
    } catch {}
    return {
      ok: false,
      status: "enqueue_failed",
      httpStatus: 503,
      idempotencyKey,
    };
  }

  if (!deadLetterOn4xx) {
    return {
      ok: false,
      status: "rejected",
      httpStatus:
        Number.isInteger(delivery.status) &&
        delivery.status >= 400 &&
        delivery.status < 500
          ? delivery.status
          : 502,
      idempotencyKey,
      revokedAt,
      result: delivery.result,
    };
  }

  // Deterministic non-retryable 4xx: record in DLQ so it is never silently dropped.
  const dlqItem = sanitizeQueueItem({
    idempotencyKey,
    sub,
    revokedAt,
    ingestId,
    attempts: 1,
    maxAttempts: maxRetryAttempts,
    nextAttemptAt: revokedAt,
    createdAt: revokedAt,
    lastAttemptAt: revokedAt,
    lastStatus: delivery.status,
    lastError: safeError,
    deadLetteredAt: revokedAt,
    reason: "non_retryable_4xx",
  });
  try {
    await queueStore.deadLetter(dlqItem, { maxDlqSize });
  } catch {
    return {
      ok: false,
      status: "enqueue_failed",
      httpStatus: 503,
      idempotencyKey,
    };
  }
  return {
    ok: false,
    status: "dead_lettered",
    httpStatus: 502,
    idempotencyKey,
  };
}

/**
 * Drain due Studio revocation items from the durable retry queue.
 */
export async function drainStudioRevocationQueue(
  env,
  {
    store = null,
    request = fetch,
    maxBatch = DEFAULT_MAX_BATCH,
    clockSec = now,
    allowLoopbackHttp = false,
    timeoutMs = 5000,
    baseBackoffSec = DEFAULT_BASE_BACKOFF_SEC,
    maxBackoffSec = DEFAULT_MAX_BACKOFF_SEC,
    leaseSec = DEFAULT_LEASE_SEC,
    maxDlqSize = DEFAULT_MAX_DLQ_SIZE,
  } = {},
) {
  const cfg = studioRevokeConfig(env, { allowLoopbackHttp });
  if (cfg.status !== "configured") {
    throw new Error("Studio revocation not configured");
  }
  const queueStore = resolveRevokeQueueStore(env, request, store);
  const nowSec = Math.floor(clockSec());
  const limit = Math.max(1, Math.min(HARD_MAX_BATCH, Math.trunc(maxBatch)));
  const claimed = await queueStore.claim({ nowSec, limit, leaseSec });

  let delivered = 0;
  let requeued = 0;
  let deadLettered = 0;

  for (const item of claimed) {
    const attemptAt = Math.floor(clockSec());
    const res = await propagateStudioRevocation(env, {
      sub: item.sub,
      revokedAt: item.revokedAt,
      ingestId: item.ingestId,
      idempotencyKey: item.idempotencyKey,
      request,
      maxAttempts: 1,
      retryDelayMs: 0,
      timeoutMs,
      allowLoopbackHttp,
    });

    if (res.ok) {
      await queueStore.ack(item.idempotencyKey);
      delivered++;
      continue;
    }

    const nextAttempts = (item.attempts || 0) + 1;
    const safeError = sanitizeRevokeErrorCode(res);
    const maxAttempts = item.maxAttempts || DEFAULT_MAX_RETRY_ATTEMPTS;

    if (isRetryableRevokeFailure(res) && nextAttempts < maxAttempts) {
      const backoff = computeBackoffSec(nextAttempts, {
        baseBackoffSec,
        maxBackoffSec,
      });
      await queueStore.nack({
        ...item,
        attempts: nextAttempts,
        nextAttemptAt: attemptAt + backoff,
        lastAttemptAt: attemptAt,
        lastStatus: res.status,
        lastError: safeError,
      });
      requeued++;
    } else {
      await queueStore.deadLetter(
        {
          ...item,
          attempts: nextAttempts,
          nextAttemptAt: attemptAt,
          lastAttemptAt: attemptAt,
          lastStatus: res.status,
          lastError: safeError,
          deadLetteredAt: attemptAt,
          reason: isRetryableRevokeFailure(res)
            ? "max_attempts_exhausted"
            : "non_retryable_4xx",
        },
        { maxDlqSize },
      );
      deadLettered++;
    }
  }

  const counts = await queueStore.stats();
  return {
    ok: true,
    claimed: claimed.length,
    delivered,
    requeued,
    deadLettered,
    remaining: counts.pending,
    deadLetterCount: counts.deadLetter,
  };
}

function constantTimeSecretEqual(provided, expected) {
  if (typeof provided !== "string" || typeof expected !== "string") return false;
  const a = createHash("sha256").update(provided).digest();
  const b = createHash("sha256").update(expected).digest();
  return timingSafeEqual(a, b);
}

function configuredDrainSecret(env) {
  const explicit =
    typeof env?.STUDIO_REVOKE_DRAIN_SECRET === "string"
      ? env.STUDIO_REVOKE_DRAIN_SECRET
      : "";
  if (explicit.length > 0) {
    return explicit.length >= 32 ? explicit : null;
  }
  const cron = typeof env?.CRON_SECRET === "string" ? env.CRON_SECRET : "";
  if (cron.length > 0) {
    return cron.length >= 32 ? cron : null;
  }
  return null;
}

async function readOptionalDrainBody(req) {
  const h = req.headers || {};
  if (req.body !== undefined) {
    if (req.body === null || req.body === "") return {};
    if (typeof req.body !== "object" || Array.isArray(req.body)) {
      throw new Error("Invalid body");
    }
    if (Buffer.byteLength(JSON.stringify(req.body)) > 1024) {
      throw new Error("Body too large");
    }
    return req.body;
  }
  if (h["content-encoding"]) throw new Error("Content-Encoding unsupported");
  const cl = h["content-length"];
  if (cl !== undefined && Number(cl) > 1024) throw new Error("Body too large");
  if (typeof req[Symbol.asyncIterator] !== "function") return {};
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 1024) throw new Error("Body too large");
    chunks.push(chunk);
  }
  if (size === 0) return {};
  if (!/^application\/json(?:;\s*charset=utf-8)?$/i.test(h["content-type"] || "")) {
    throw new Error("Unsupported media type");
  }
  const parsed = JSON.parse(
    new TextDecoder("utf8", { fatal: true }).decode(Buffer.concat(chunks)),
  );
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Invalid body");
  }
  return parsed;
}

/**
 * Authenticated HTTP handler for POST /api/studio/revoke/drain inside the single
 * Vercel serverless function (webapp/api/router.mjs -> webapp/lib/router.mjs).
 */
export function studioRevokeDrain(
  _op,
  env = process.env,
  request = fetch,
  options = {},
) {
  return async (req, res) => {
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("Referrer-Policy", "no-referrer");
    const reply = (status, data = { error: "Request rejected" }) =>
      res
        .writeHead(status, { "Content-Type": "application/json" })
        .end(JSON.stringify(data));
    try {
      if (req.method !== "POST") return reply(405);
      const origin = env.PUBLIC_ORIGIN;
      const h = req.headers || {};
      if (
        !trusted(req, origin) ||
        (h.origin !== undefined && h.origin !== origin) ||
        (h["sec-fetch-site"] &&
          !["same-origin", "none"].includes(h["sec-fetch-site"]))
      ) {
        return reply(403);
      }
      if (req.url.includes("?")) return reply(400);

      const expectedSecret = configuredDrainSecret(env);
      if (!expectedSecret) {
        return reply(503, { error: "Drain endpoint unconfigured" });
      }
      const provided = /^Bearer (\S+)$/.exec(h.authorization || "")?.[1];
      if (!provided || !constantTimeSecretEqual(provided, expectedSecret)) {
        return reply(401, { error: "Unauthorized" });
      }

      let bodyData;
      try {
        bodyData = await readOptionalDrainBody(req);
      } catch {
        return reply(400);
      }
      const keys = Object.keys(bodyData);
      if (!keys.every((k) => k === "maxBatch")) return reply(400);
      let maxBatch = DEFAULT_MAX_BATCH;
      if (bodyData.maxBatch !== undefined) {
        if (
          !Number.isInteger(bodyData.maxBatch) ||
          bodyData.maxBatch < 1 ||
          bodyData.maxBatch > HARD_MAX_BATCH
        ) {
          return reply(400);
        }
        maxBatch = bodyData.maxBatch;
      }

      const allowLoopbackHttp = Boolean(options.allowLoopbackHttp);
      const cfg = studioRevokeConfig(env, { allowLoopbackHttp });
      if (cfg.status !== "configured") {
        return reply(503, { error: "Studio revocation unconfigured" });
      }

      const result = await drainStudioRevocationQueue(env, {
        store: options.revokeQueue ?? null,
        request,
        maxBatch,
        clockSec: options.clockSec ?? now,
        allowLoopbackHttp,
        ...(options.revokeOptions || {}),
      });
      return reply(200, result);
    } catch {
      return reply(503, { error: "Service unavailable" });
    }
  };
}
