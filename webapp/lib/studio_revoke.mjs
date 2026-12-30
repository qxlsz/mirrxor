import { setTimeout as delay } from "node:timers/promises";
import { sign, now } from "./signed.mjs";

const MAX_REVOKE_TTL_SEC = 30;
const INGEST_ID_RE = /^[0-9a-f]{32}$/;

/**
 * Derive the Studio /revoke endpoint from STUDIO_INGEST_URL.
 * Enforces the same HTTPS + /ingest path + >=32-char shared secret constraints as studioURL().
 */
export function studioRevokeURL(env = process.env, { allowLoopbackHttp = false } = {}) {
  try {
    const url = new URL(env.STUDIO_INGEST_URL);
    const validScheme =
      url.protocol === "https:" ||
      (allowLoopbackHttp &&
        url.protocol === "http:" &&
        (url.hostname === "127.0.0.1" || url.hostname === "::1" || url.hostname === "[::1]"));
    if (
      validScheme &&
      url.href === url.origin + "/ingest" &&
      typeof env.STUDIO_INGEST_SHARED_SECRET === "string" &&
      env.STUDIO_INGEST_SHARED_SECRET.length >= 32
    ) {
      return url.origin + "/revoke";
    }
  } catch {}
  return null;
}

/**
 * Issue a short-lived (<= 30 s) signed "studio-revoke" bearer token for a subject hash.
 */
export function issueStudioRevokeToken(env, sub, ttlSec = MAX_REVOKE_TTL_SEC) {
  if (
    typeof env?.STUDIO_INGEST_SHARED_SECRET !== "string" ||
    env.STUDIO_INGEST_SHARED_SECRET.length < 32
  ) {
    throw new Error("STUDIO_INGEST_SHARED_SECRET must be at least 32 characters");
  }
  if (typeof sub !== "string" || sub.length === 0) {
    throw new Error("sub must be a non-empty string");
  }
  if (!Number.isInteger(ttlSec) || ttlSec < 1 || ttlSec > MAX_REVOKE_TTL_SEC) {
    throw new Error(`ttlSec must be an integer in 1..${MAX_REVOKE_TTL_SEC}`);
  }
  return sign(env.STUDIO_INGEST_SHARED_SECRET, "studio-revoke", { sub }, ttlSec);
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
    request = fetch,
    maxAttempts = 3,
    retryDelayMs = 200,
    timeoutMs = 8000,
    allowLoopbackHttp = false,
  } = {},
) {
  const revokeUrl = studioRevokeURL(env, { allowLoopbackHttp });
  if (!revokeUrl) {
    return { ok: false, confirmed: false, status: 0, attempts: 0, error: "unconfigured" };
  }
  if (!Number.isFinite(revokedAt) || revokedAt < 0) {
    throw new Error("revokedAt must be a non-negative finite unix timestamp in seconds");
  }
  if (ingestId !== null && ingestId !== undefined && !INGEST_ID_RE.test(ingestId)) {
    throw new Error("ingestId must be 32 lowercase hex characters");
  }

  const payload = { revokedAt: Math.floor(revokedAt) };
  if (ingestId) payload.ingestId = ingestId;
  const body = JSON.stringify(payload);
  const attemptsLimit = Math.max(1, Math.min(10, Math.trunc(maxAttempts)));

  let lastStatus = 0;
  let lastError = null;
  for (let attempt = 1; attempt <= attemptsLimit; attempt++) {
    const bearer = issueStudioRevokeToken(env, sub, MAX_REVOKE_TTL_SEC);
    const headers = {
      Authorization: "Bearer " + bearer,
      "Content-Type": "application/json",
    };
    if (typeof env.PUBLIC_ORIGIN === "string" && env.PUBLIC_ORIGIN.startsWith("https://")) {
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
        return { ok: true, confirmed: true, status: res.status, attempts: attempt, result };
      }
      // Do not retry deterministic 4xx client rejections (except 429)
      if (res.status >= 400 && res.status < 500 && res.status !== 429) {
        return { ok: false, confirmed: false, status: res.status, attempts: attempt, result };
      }
    } catch (err) {
      lastError = err?.message || "network_error";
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
    error: lastError || "studio_unavailable",
  };
}
