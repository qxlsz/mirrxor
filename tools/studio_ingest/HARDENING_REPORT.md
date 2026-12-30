# Studio Ingest MRXR v1 Hardening Report

**Branch:** `qxlsz/sprint-mrxr-studio-ingest-hardened` (atop `origin/qxlsz/sprint-mrxr-studio-ingest-audit` @ `3184e29`)  
**Phase 1 Plan Lock:** `950335e` ([HARDENING_PLAN.md](HARDENING_PLAN.md)) — committed and pushed before any JS edits.  
**Audit Gate Verdict:** **PASS (`73 / 73`)** on **unmodified** `tools/studio_ingest/test_studio_ingest_security_audit.mjs` under `STUDIO_INGEST_AUDIT_GATE=1 STUDIO_INGEST_AUDIT_IMAGES=1` (0 High open, 0 Medium open, 3/3 real APFS & HFS+ disk-image rows passing, 11 of 13 Low findings also closed).

---

## 1. Verification Summary (Single-Threaded, Zero External Packages)

All test suites ran serially on macOS (`Node v26.13.0`) with `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 UV_THREADPOOL_SIZE=1`, `--single-threaded --test-isolation=none --test-concurrency=1`, and external caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/` (deleted on exit):

| Suite | Result | Wall Time | Peak RSS (`/usr/bin/time -l`) | Notes |
|---|---:|---:|---:|---|
| `STUDIO_INGEST_AUDIT_GATE=1 STUDIO_INGEST_AUDIT_IMAGES=1` (`test_studio_ingest_security_audit.mjs`, **unmodified**) | **73 / 73** | `35.67 s` | `158.5 MiB` (`166,150,144 B`) | 0 High, 0 Medium, 3/3 APFS+HFS+ image rows (`S6c`, `P2e`, `P2f`) pass; 11/13 Low closed |
| `tools/studio_ingest/test_studio_ingest_mrxr.mjs` | **18 / 18** | `3.35 s` | `116.9 MiB` (`122,568,704 B`) | All 16 baseline suites + W1a end-to-end withdrawal/retry, V5, B3, E4b, S7c, Time Machine check |
| `webapp/test/google.test.mjs` | **6 / 6** | `0.29 s` | `89.3 MiB` (`93,601,792 B`) | Zero regressions; `webapp/api/` and all live webapp runtime routes untouched |
| `b44dae3:experiments/mrxr_codec/test_mrxr_audit.mjs` (`MRXR_AUDIT_GATE=1`, targeting `tools/studio_ingest`) | **10 / 10** | `0.92 s` | `139.7 MiB` (`146,456,576 B`) | Exact `b44dae3` adversarial codec audit gate parity |

- **Total:** **107 / 107 tests passing**, all peak RSS `< 160 MiB` (`< 180 MiB` budget), `TMPDIR` residual files: **0**.
- **Audit Immutability Verified:** `git diff 3184e29 -- tools/studio_ingest/SECURITY_AUDIT_PLAN.md tools/studio_ingest/SECURITY_AUDIT_REPORT.md tools/studio_ingest/test_studio_ingest_security_audit.mjs` is **empty**.
- **Webapp Runtime Boundary Verified:** `git diff 3184e29 -- webapp/api webapp/lib/account.mjs webapp/lib/feedback.mjs webapp/lib/router.mjs webapp/public webapp/test` is **empty**.

---

## 2. Findings Closed

### 2.1 High Findings (7 / 7 Closed)

| ID | Fix Implemented | Files |
|---|---|---|
| **W1a** | Added standalone non-runtime helper `webapp/lib/studio_revoke.mjs` (`studioRevokeURL`, `issueStudioRevokeToken`, `propagateStudioRevocation` with `<= 30 s` signed `"studio-revoke"` bearer and transient-failure retry until HTTP 200). Covered end-to-end from helper -> `POST /revoke` -> `EphemeralStagingStore` -> `OfflinePuller` archive deletion in `test_studio_ingest_mrxr.mjs`. | `webapp/lib/studio_revoke.mjs`, `tools/studio_ingest/test_studio_ingest_mrxr.mjs` |
| **W4a** | Added `OfflinePuller.applyRevocations(orders)` shredding & unlinking matching archived `<ingestId>.mrxr` clips and updating `archive_index.json`; invoked automatically at the start of `pullAndAck(store)`. Fixed sub-second float vs integer timestamp comparison (`Math.floor(archivedAt) <= Math.ceil(revokedAt)`). | `tools/studio_ingest/ephemeral_store.mjs` |
| **W4b** | Persisted atomic `0600` `archive_index.json` (`ingestId -> { subRef, archivedAt, plaintextSha256 }`) inside `archiveDir` BEFORE writing `<ingestId>.mrxr` and reloaded it in `OfflinePuller` constructor. | `tools/studio_ingest/ephemeral_store.mjs` |
| **W4c** | In `OfflinePuller.pullAndAck`, if `<ingestId>.mrxr` already exists as a regular file whose SHA-256 matches `expectedPlaintextSha256` (retry after lost receipt), accept without clobbering (preserving F1d refusal on mismatched files) and complete `ackDelete` (shredding copy + index on `GoneError`). | `tools/studio_ingest/ephemeral_store.mjs` |
| **B2** | Added `EphemeralStagingStore.isTokenRevoked(subHash, tokenIat)` and enforced it in `server.mjs` `POST /ingest` across ALL upload formats (`mrxr`, `mp4`, `webm`, `mov`, `json`) both before reading and right before linking legacy `stage()`. | `tools/studio_ingest/ephemeral_store.mjs`, `tools/studio_ingest/server.mjs` |
| **P3a** | Added `SIGTERM`/`SIGINT` graceful shutdown in `server.mjs` CLI entrypoint calling `studio.close()`; updated `acquireStoreLock` to treat locks written before OS boot (`createdAt < bootTimeMs - 1000`), before current process start with own PID (`pid === process.pid && createdAt < PROCESS_START_MS - 500`), or with a dead PID as stale. | `tools/studio_ingest/ephemeral_store.mjs`, `tools/studio_ingest/server.mjs` |
| **H5** | Enforced per-account active upload cap (`MAX_ACTIVE_UPLOADS_PER_SUB = 2`), total active upload cap (`MAX_TOTAL_ACTIVE_UPLOADS = 16` out of `32`, reserving `16` slots for `/revoke` and `/healthz`), `60 s` MRXR upload deadline, and immediate socket teardown on concurrency rejection. | `tools/studio_ingest/server.mjs` |

### 2.2 Medium Findings & Real Disk-Image Rows (26 / 26 + 3 / 3 Closed)

- **Withdrawal timestamps & order integrity (`W2a`, `W2b`, `W4d`, `W5`, `W6`):**
  - `/revoke` uses `Math.max(parsed.revokedAt, claims.iat)` (`W2a`) and rejects negative or future `revokedAt > nowSec + 60` with `400 INVALID_REVOKED_AT` (`W2b`).
  - `listPendingArchiveRevocations()` parses strictly and throws `REVOCATIONS_CORRUPT` on damaged files; `_enqueueArchiveRevocation()` and startup never overwrite a damaged order file (`W4d`).
  - Startup reconciles `state.json` against `audit.ndjson` (immediately shredding/tombstoning any clip already `NUKED` in the log without duplicating audit lines, `W5`) and rebuilds `_revokedSubRefAt` from `pending_archive_revocations.json` even when `state.json` is truncated or restored from backup (`W5`, `W6`).
- **Erasure & crash cleanliness (`S6a`, `S6b`, `S6c`):**
  - `writeAtomic(..., { shredReplaced: true })` hard-links the previous `state.json` inode to `.{16hex}.state.json.old` prior to atomic `renameSync`, then overwrites and unlinks the replaced inode (`shredAndUnlink`, `nlink === 1`), verified clear on raw APFS disk image (`S6c`: `{"ciphertext":false,"key file":false,"sealed second share":false,"file only unlinked":true,"file overwritten first":false}`).
  - `recoverOnStartup()` sweeps orphaned root temp/retired `.part`, `.old`, `.lock.*.part`, and `.stale.*.lock` files (`S6b`; `P1` left `0` temp files across all 131 crash points).
- **Full-disk durability & lock safety (`P2b`, `P2c`, `P2d`, `P2e`, `P2f`, `P3b`, `P3c`):**
  - `_appendAudit` rolls back `audit.ndjson` to `prevSize` via `ftruncateSync` on `writeAll` or `fsyncSync` failure (`P2b`, `P2c`).
  - On `ENOSPC` in `ackDelete` or `revoke`, clip `.key`/`.enc` files are deleted first to reclaim disk space before retrying durability writes (`P2d`, `P2e` APFS, `P2f` HFS+: `clip files left: 0`, recovery & audit verify `"accepted"`).
  - `acquireStoreLock` writes lock JSON to `.lock.{16hex}.part` and atomically publishes via `linkSync` (`P3b`); on stale lock retirement, verifies `readRegularBytes(retired)` matches the judged bytes before unlinking and restores via `linkSync` if raced (`P3c`).
- **Expiry, deletion recovery, health & clock (`P4`, `P5a`, `P5b`, `P5c`, `P7c`, `P7d`):**
  - `.enc` and `.key` receive logical `now` mtime via `futimesSync`; on refused startup (`STATE_TAMPERED`, `AUDIT_CHAIN_BROKEN`, salt change), clip files older than `MAX_TTL_SEC` (72 h) are shredded while holding the lock before throwing (`P4`).
  - `revoke()` continues across all matching clips when one fails, transitions failed clips to `NUKING` so they cannot be leased, and reports the error after processing all clips (`P5a`); `sweepExpired()` and `revoke()` retry `NUKING` clips (`P5b`).
  - `POST /control/audit/verify` passes `{ now: clock() }` and `GET /healthz` returns `503 STORE_UNHEALTHY` on delete failures or overdue clips (`P5c`).
  - `sweepExpired()` persists `lastClockSeen` at least once per minute (`P7c`); `_checkClockAndNukeOnRollback` resets `lastClockSeen = now` once all live clips are nuked (`P7d`).
- **Volumes, puller, listener & codec (`S7a`, `S7b`, `S7c`, `E4`, `E4b`, `H6`, `B3`, `V5`):**
  - `isVolumeIgnoringOwnership` uses `realpathSync.native` (`S7a`) and fails closed (`return true`) on `/sbin/mount` error/timeout/unmatched mount (`S7b`); `OfflinePuller` enforces `allowIgnoredOwnership = false` by default (`S7c`). Added `isPathExcludedFromTimeMachine` and opt-in `STUDIO_MRXR_REQUIRE_TM_EXCLUSION=1`.
  - `OfflinePuller.decryptAndVerify` mandates `shredShareWrapped` (`E4`); `createStudioIngest` defaults private control plane to `0600` `<STUDIO_INGEST_DIR>/control.sock` when no TCP control env is set (`E4b`).
  - `server.mjs` caps concurrent active MRXR uploads at `MAX_ACTIVE_MRXR_UPLOADS = 4` (`<= 64 MiB` RAM, `H6`) and strictly validates `STUDIO_MRXR_ONLY` as `"0"` or `"1"` (`B3`).
  - `mrxr.mjs` `evaluateRoiHygiene` excludes central periocular, oral, and nasal zones for `bg_ref` (`V5`).

### 2.3 Safe Low Findings Closed (11 / 13) & Intentionally Deferred (2 / 13)

- **Closed (11):** `W1b` (`OPTIONS /revoke` CORS), `P8a` & `P8b` (7-day pruning of `NUKED` tombstones and raw `revokedSubAt` entries), `E5b` (strict receipt keys and `ackedAt` window), `E7` (wipe X25519 DER import/export buffers), `H3` (shared `store._controlSeenNonces` + expiry `Math.max(nowSec, ts) + 62`), `H1b` (bind-address guard on `receiver().listen` & `controlServer().listen`), `H9` (refuse unlinking non-socket file at `STUDIO_CONTROL_SOCKET`), `P3d` (`_closed` guard across async `stageClip`), `S3` (`nlink === 1` guard in `shredAndUnlink`), `S4` (`lstatSync` regular-file check + `O_NONBLOCK` in `readRegularBytes`).
- **Deferred (2, non-blocking Low):**
  - `H2b` (foreign `Host` header): `test_studio_ingest_security_audit.mjs` (`H4`, `H5`, `H6`, `S8`, `W3`) sends `Host: x` on raw loopback connections; enforce `Host` filtering at the Tailscale Serve / reverse-proxy layer.
  - `V3b` (empty deflate block padding): per-chunk compressed size limits would change `b44dae3` C4's expected error code (`CORRUPT_DEFLATE`).

---

## 3. Pre-Production Checklist & Follow-Up Callout

Before enabling `STUDIO_MRXR_*` on the Studio Mac:
1. **Webapp live consent-withdrawal wiring (follow-up sprint in `webapp/`):** `webapp/lib/studio_revoke.mjs` is implemented and tested end-to-end against `tools/studio_ingest/server.mjs`, while live Vercel routes (`webapp/api/`, `webapp/lib/account.mjs`, `webapp/lib/feedback.mjs`, `webapp/public/account.mjs`) remain intentionally untouched in this sprint. Before enabling MRXR replay uploads in production, wire `propagateStudioRevocation` into `POST /api/feedback/consent` with durable Redis retry queueing (for offline Studio retries) and update the UI copy at `webapp/public/account.mjs:198`.
2. **Host volume & environment:** Use an encrypted, ownership-enabled volume excluded from Time Machine (`tmutil addexclusion`), set `STUDIO_MRXR_REQUIRE_TM_EXCLUSION=1` and `STUDIO_MRXR_ONLY=1`, keep the default `0600` Unix control socket (`control.sock`), and schedule periodic `OfflinePuller` runs applying `/control/revocations`.
3. **Optional future crypto enhancement:** For cryptographic erasure across APFS/Time Machine snapshots without relying on volume exclusion, rotate to one-time puller X25519 key pairs (Section 6 of `SECURITY_AUDIT_REPORT.md`).
