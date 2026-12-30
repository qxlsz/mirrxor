# MRXR v1 3-Tier Interop Unification Plan (Phase 1 Lock)

**Branch:** `qxlsz/sprint-mrxr-3tier-unified`  
**Base:** `origin/qxlsz/sprint-web-studio-revoke` (`b2d34cf`, atop `origin/main` `462a672`)  
**Source Commits Unified:**
- **Tier 1 (Pure-Browser ROI Client):** `186777d870a03f16e07860f05454f247172c774d` (`experiments/mrxr_browser_client/`)
- **Tier 2 (Hardened Studio Ingest):** `e74911e5f9cebc7dc7c17d003dfdae5066510a73` (`tools/studio_ingest/`)
- **Tier 3 (Webapp Auth & Durable Revoke Queue):** `b2d34cf87fb995088d1cf24249a79396410338e7` (`webapp/`)
- **Wire-Audit Evidence:** `5b95b890d8f09fd9f482564a6ce8a12a0d6a020f` (`experiments/mrxr_e2e_privacy_loop/RESULTS.md`)

This document is committed and pushed **before any code edits** to lock the exact surgical fixes for all 5 cross-tier wire mismatches (`M1`–`M5`), strict immutability boundaries, and objective verification gates required to transition the 3-tier MRXR v1 privacy stack from `ADAPTER NEEDED` to `READY` with **zero adapter shims**.

---

## 1. Strict Immutability & Architecture Boundaries

1. **Unmodified Security Audit Harness:** `tools/studio_ingest/test_studio_ingest_security_audit.mjs` (from `e74911e`) MUST remain **byte-for-byte identical** to `e74911e:tools/studio_ingest/test_studio_ingest_security_audit.mjs`.
2. **Untouched Model & Benchmark Paths:** `webapp/public/model_runtime.mjs` and `bench/` MUST remain completely untouched.
3. **Single Vercel Hobby Serverless Function:** `webapp/api/` MUST contain strictly one file: `webapp/api/router.mjs`. All new Tier 3 routes live inside `webapp/lib/router.mjs` + `webapp/lib/account.mjs`.
4. **Zero New NPM Dependencies:** `webapp/package.json` and `webapp/package-lock.json` remain untouched.
5. **Pure-Browser Tier 1 Client:** `experiments/mrxr_browser_client/mrxr_web_client.mjs` MUST retain **zero** `node:*` imports, zero static `import`/`require`, zero `process.*` or `Buffer` references, and file size **strictly `< 22 KB`**.
6. **Zero Security Weakening:** Every fix preserves 100% of `e74911e` hardening invariants (E4 mandatory 2-share split-key, V5 `bg_ref` central-face exclusion, W2a signed withdrawal timestamp floor, W2b future/ms timestamp rejection, W1a/W1b/W3/W4/W5/W6, H1–H9, S1–S8, P1–P8, B1–B3).

---

## 2. Locked Surgical Fixes for All 5 Cross-Tier Wire Mismatches

### M1 — V5 `bg_ref` ROI Hygiene Parity (`Tier 1 <-> Tier 2`)
- **Root Cause (`probe_8_3`):** `e74911e:tools/studio_ingest/mrxr.mjs` enforces 3 central-face `bg_ref` exclusion bands (`bg_periocular_bleed`, `bg_oral_bleed`, `bg_nasal_bleed`), whereas `186777d:mrxr_web_client.mjs::evaluateRoiHygiene()` omitted them, allowing Tier 1 to encode a clip that Tier 2 then rejected with `HTTP 415`.
- **Locked Surgical Fix:**
  - In `experiments/mrxr_browser_client/mrxr_web_client.mjs::evaluateRoiHygiene()`, port the exact 3 `bg_ref` exclusion box overlap checks from `tools/studio_ingest/mrxr.mjs` using identical IEEE-754 bounds:
    - `[0.20, 0.38, 0.60, 0.08]` -> `'bg_periocular_bleed'`
    - `[0.20, 0.68, 0.60, 0.20]` -> `'bg_oral_bleed'`
    - `[0.45, 0.38, 0.10, 0.50]` -> `'bg_nasal_bleed'`
- **Security Guarantee:** Strictly strengthens Tier 1 validation to match Tier 2 V5 100%. No Tier 2 V5 check is relaxed.

### M2 — Delayed Consent-Withdrawal Drain Preserves Post-Re-Consent Clips (`Tier 3 <-> Tier 2`)
- **Root Cause (`probe_8_5`):** When a user withdraws at `t1` while Tier 2 is down (queued in Redis), re-consents and uploads a new clip at `t2 > t1`, and the queue drains at `t3 > t2`, two compounding behaviors caused over-deletion:
  1. Tier 3 signed a fresh 30 s `"studio-revoke"` bearer token carrying only `{ sub }` (`claims.iat = t3`), so Tier 2 W2a (`Math.max(parsed.revokedAt, claims.iat)`) clamped `effectiveRevokedAt` up to `t3`.
  2. `EphemeralStagingStore.revoke()` nuked all staged clips for `subHash` without comparing `clipIat <= ts` (unlike `_enforceStoredRevocations()` and `OfflinePuller.applyRevocations()`, which already enforce `<= revokedAt`).
- **Locked Surgical Fix:**
  1. **`webapp/lib/studio_revoke.mjs`:** Extend `issueStudioRevokeToken(env, sub, ttlSec = MAX_REVOKE_TTL_SEC, { revokedAt } = {})` so when `revokedAt` is provided (always passed by `propagateStudioRevocation()` using the authoritative queued/withdrawal `Math.floor(revokedAt)` timestamp), it embeds `revokedAt: Math.floor(revokedAt)` inside the HMAC-signed `"studio-revoke"` token claims (`sign(secret, "studio-revoke", { sub, revokedAt }, ttlSec)`).
  2. **`tools/studio_ingest/server.mjs` (`POST /revoke`):** Validate `claims.revokedAt` fail-closed when present (must be a finite non-negative integer `<= nowSec + 60` and `<= claims.iat + 60`, else `400 INVALID_REVOKED_AT`). Compute:
     ```js
     const signedFloor = claims.revokedAt !== undefined ? claims.revokedAt : claims.iat;
     const effectiveRevokedAt = Math.max(parsed.revokedAt, signedFloor);
     ```
     - When `claims.revokedAt` is absent (e.g., direct caller or `W2a` audit test), `signedFloor === claims.iat`, preserving `W2a` (`Math.max(parsed.revokedAt, claims.iat)`) 100% verbatim.
     - When `claims.revokedAt` is present (HMAC-signed by Tier 3 at `t1`), `parsed.revokedAt` still cannot undercut the signed `t1` floor, while a delayed drain at `t3 > t2 > t1` preserves `effectiveRevokedAt = t1`.
  3. **`tools/studio_ingest/ephemeral_store.mjs` (`EphemeralStagingStore.revoke()`):** For account-wide revocations (`ingestId == null`), match `_enforceStoredRevocations()` by skipping clips whose `clipIat = isFiniteNumber(rec.tokenIat) ? Number(rec.tokenIat) : Number(rec.stagedAt || 0)` is strictly greater than `ts` (`if (clipIat > ts) continue;`). Single-clip revocations (`ingestId != null`) still nuke that exact clip unconditionally after ownership verification.
- **Security Guarantee:** Zero weakening of W2a or W2b. Unauthenticated/client callers cannot forge `claims.revokedAt` (HMAC-SHA256 protected by `STUDIO_INGEST_SHARED_SECRET`), slow-clock unsigned bodies are still clamped to the signed floor, every clip with `tokenIat <= t1` is nuked immediately and from archive, and post-re-consent clips (`tokenIat = t2 > t1`) survive delayed drain.

### M3 — Authenticated Single-Clip Revoke Route & Scoped Partial Withdrawal (`Tier 1 <-> Tier 3`)
- **Root Cause (`probe_8_6`):**
  - **(a)** Tier 3 exposed no authenticated browser-facing single-clip revocation route, forcing browser code to somehow obtain a broad `"studio-revoke"` bearer token.
  - **(b)** `webapp/lib/feedback.mjs` collapsed both `numericTraceOptIn` and `replayVideoOptIn` drops into a single `withdrawn` boolean, causing `POST /api/feedback/consent` to fire an account-wide Studio `/revoke` even when a user dropped ONLY `numericTraceOptIn` while keeping `replayVideoOptIn: true`.
- **Locked Surgical Fix:**
  1. **(a) Tier 3 single-clip proxy (`webapp/lib/router.mjs`, `webapp/lib/account.mjs`, `webapp/lib/studio_revoke.mjs`):**
     - Register `POST /api/studio/revoke-clip` -> `[account, "revoke-clip"]` inside `webapp/lib/router.mjs` (stays inside the single `webapp/api/router.mjs` Vercel function).
     - Enforce identical session cookie (`mx_session`), CSRF (`trusted`, `origin`, `sec-fetch-site: same-origin`), `x-mx-account`, no-query, and strict JSON body validation (`{ ingestId }` only, `/^[0-9a-f]{32}$/`).
     - Delegate `{ sub: user.sub, ingestId }` to `enqueueOrDeliverStudioRevocation()` with `deadLetterOn4xx: false` (so deterministic Studio `403`/`404` on unknown/foreign clip IDs returns `403`/`404` without allowing DLQ flooding, while transient Studio outages still durably queue into Redis with `202 queued`; unconfigured Studio fails closed with `503`).
     - Return `200 { ok: true, ingestId, revokedAt, nukedCount, nukedIngestIds, studioRevocation }` on confirmation, or `202 { ok: true, ingestId, revokedAt, studioRevocation }` when queued.
     - In `experiments/mrxr_browser_client/mrxr_web_client.mjs::MrxrBrowserClient.revokeClip()`, retain full backward compatibility for direct `{ ingestUrl, revokeToken }` calls and add first-class `{ revokeProxyUrl, headers, credentials }` support targeting Tier 3 `POST /api/studio/revoke-clip` (transitioning to `VERIFIED_NUKED` on `200` with `nukedIngestIds.includes(ingestId)`, and reporting `{ ok: true, queued: true, studioRevocation }` without prematurely claiming `VERIFIED_NUKED` on `202 queued`).
  2. **(b) Scoped partial withdrawal (`webapp/lib/feedback.mjs`, `webapp/lib/account.mjs`):**
     - In `webapp/lib/feedback.mjs`, compute `traceWithdrawn` and `replayWithdrawn` distinctly:
       - `allOff = !input.numericTraceOptIn && !input.replayVideoOptIn`
       - `traceWithdrawn = allOff || (prevValid && prev.numericTraceOptIn && !input.numericTraceOptIn)`
       - `replayWithdrawn = allOff || (prevValid && prev.replayVideoOptIn && !input.replayVideoOptIn)`
       - Return `{ consent, withdrawn: traceWithdrawn || replayWithdrawn, traceWithdrawn, replayWithdrawn }`.
     - Local Redis Lua deletion of `mx:fb:<sub>` and `mx:guidance:<sub>` continues whenever `!input.numericTraceOptIn`.
     - In `webapp/lib/account.mjs`, invoke `enqueueOrDeliverStudioRevocation()` if and only if `replayWithdrawn` is `true` (i.e., `replayVideoOptIn` transitioned `true -> false`, or both flags are `false`). Dropping ONLY `numericTraceOptIn` while keeping `replayVideoOptIn: true` deletes local numeric history without nuking active replay video clips.
- **Security Guarantee:** Browser never receives an account-wide `studio-revoke` bearer token, respects `CSP connect-src 'self'`, inherits durable Redis queueing on Studio downtime, and never leaves revoked replay clips alive on `replayVideoOptIn: true -> false` or full withdrawal `{ false, false }`.

### M4 — E4 2-Share Split-Key Upgrade for `sealMrxrEnvelope()` (`Tier 1 <-> Tier 2`)
- **Root Cause (`probe_8_2`):** `186777d:mrxr_web_client.mjs::sealMrxrEnvelope()` sealed clips under a single X25519-wrapped DEK, whereas `e74911e` E4 hardening made 2-share `shredShareWrapped` mandatory in `OfflinePuller.decryptAndVerify()`.
- **Locked Surgical Fix:**
  - Upgrade `experiments/mrxr_browser_client/mrxr_web_client.mjs::sealMrxrEnvelope(mrxrBytes, pub, id, { env })` to generate TWO independent 32-byte shares (`pullerShare`, `shredShare`), derive the 256-bit AES-GCM DEK via WebCrypto HKDF-SHA256 (`ikm = concat(pullerShare, shredShare)`, `salt = empty`, `info = "mirrxor/v2/split-dek|" + id`), wrap `pullerShare` under `id` -> `keyBytes`, wrap `shredShare` with an independent ephemeral X25519 keypair under `${id}|shred` -> `shredShareWrapped` (hex-encoded JSON envelope), zeroize both shares and both X25519 shared secrets in `finally`, and return `{ ingestId: id, keyBytes, encBytes, shredShareWrapped, plaintextSha256, ciphertextSha256 }`.
  - Update `experiments/mrxr_browser_client/mrxr_web_client.test.mjs` G2 to pass `shredShareWrapped: sealed.shredShareWrapped` to `OfflinePuller.decryptAndVerify()` and assert that omitting `shredShareWrapped` fails closed under E4.
- **Security Guarantee:** 100% E4 2-share split-key compliance in both Tier 1 WebCrypto and Tier 2 Node `OfflinePuller` — zero 1-share downgrade.

### M5 — Loopback HTTP Support for `account.mjs::studioURL()` (`Tier 3` Internal)
- **Root Cause (`probe_8_4`):** `webapp/lib/studio_revoke.mjs::studioRevokeConfig()` already honored `options.allowLoopbackHttp`, while `webapp/lib/account.mjs::studioURL()` hardcoded `url.protocol === "https:"`, causing `POST /api/auth/google/ingest-token` to return `503` on loopback `http://127.0.0.1:<port>/ingest`.
- **Locked Surgical Fix:**
  - Update `studioURL(env, { allowLoopbackHttp = false } = {})` in `webapp/lib/account.mjs` to allow `http:` ONLY when `allowLoopbackHttp === true` AND `url.hostname` is strictly loopback (`127.0.0.1`, `::1`, or `[::1]`), passing `{ allowLoopbackHttp: Boolean(options.allowLoopbackHttp) }` from `account()`.
- **Security Guarantee:** Production default (`allowLoopbackHttp = false`) remains strictly `https:`-only; non-loopback `http://` URLs are rejected even when `allowLoopbackHttp: true`.

---

## 3. Locked Verification Gates (All Must Pass Sequentially)

All test suites run sequentially (one single-threaded process at a time, `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`, external caches only under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`):

| Gate | Command / Suite | Required Outcome |
|---|---|---|
| **G-E2E** | `experiments/mrxr_browser_client/test_3tier_live.mjs` | **8 / 8** live 3-tier E2E scenarios PASS with **ZERO adapter shims** (`READY`), proving all 5 mismatches (`M1`–`M5`) fixed live over loopback HTTP |
| **G-AUDIT** | `STUDIO_INGEST_AUDIT_GATE=1 STUDIO_INGEST_AUDIT_IMAGES=1 node --test --test-concurrency=1 tools/studio_ingest/test_studio_ingest_security_audit.mjs` | **73 / 73 PASS**, 0 High, 0 Medium, byte-for-byte unmodified vs `e74911e` |
| **G-INGEST** | `node --test --test-concurrency=1 tools/studio_ingest/test_studio_ingest_mrxr.mjs` | **100% PASS** (0 failures, 0 skipped) |
| **G-CLIENT** | `node --test --test-concurrency=1 experiments/mrxr_browser_client/mrxr_web_client.test.mjs` | **100% PASS**, zero `node:*` / `import` / `require` / `process.` / `Buffer`, file size `< 22 KB` |
| **G-WEBAPP** | `cd webapp && node --test --test-concurrency=1 test/*.test.mjs relay.test.mjs` | **127+ tests PASS**, 0 failures |
| **G-CHROMIUM** | Sequential `webapp/phone.e2e.mjs` then `webapp/dashboard.e2e.mjs` | Both **PASS** with **zero console/page errors** |
| **G-HYGIENE** | Structural & Git invariants | `webapp/api/` strictly `router.mjs` only; `webapp/public/model_runtime.mjs` & `bench/` untouched; `test_studio_ingest_security_audit.mjs` SHA-256 matches `e74911e`; `$TMPDIR` deleted cleanly; every commit authored & committed by `qxlsz <qxlsz@users.noreply.github.com>` |
