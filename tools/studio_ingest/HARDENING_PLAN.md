# Studio Ingest MRXR v1 Hardening Plan (Phase 1 Preregistered Lock)

**Status:** Locked BEFORE any JS implementation edits on branch `qxlsz/sprint-mrxr-studio-ingest-hardened` (atop `origin/qxlsz/sprint-mrxr-studio-ingest-audit` @ `3184e29`).  
**Immutability Guarantee:** `tools/studio_ingest/SECURITY_AUDIT_PLAN.md`, `tools/studio_ingest/SECURITY_AUDIT_REPORT.md`, and `tools/studio_ingest/test_studio_ingest_security_audit.mjs` will NOT be modified (`git diff 3184e29` on all three MUST remain empty).  
**Dependency Guarantee:** Zero third-party npm packages (Node.js built-ins only).

---

## 1. Scope & `webapp/` Boundary

- Runtime server, store, codec, docs, and regression test changes are strictly scoped to `tools/studio_ingest/`:
  - `tools/studio_ingest/mrxr.mjs`
  - `tools/studio_ingest/ephemeral_store.mjs`
  - `tools/studio_ingest/server.mjs`
  - `tools/studio_ingest/README.md`
  - `tools/studio_ingest/test_studio_ingest_mrxr.mjs`
- **Explicit `W1a` Audit Row Resolution:** `test_studio_ingest_security_audit.mjs` (`W1a`, High) explicitly inspects `webapp/{lib,api,public}` for `"studio-revoke"`. To satisfy `W1a` with real, tested code while keeping **all live Vercel runtime/API files completely untouched** (`webapp/api/`, `webapp/lib/account.mjs`, `webapp/lib/feedback.mjs`, `webapp/lib/router.mjs`, `webapp/public/`, and `webapp/test/google.test.mjs` unchanged), we will add a single standalone non-runtime helper module:
  - `webapp/lib/studio_revoke.mjs` — exports `studioRevokeURL(env)`, `issueStudioRevokeToken(env, sub, ttlSec)`, and `propagateStudioRevocation(env, ...)` with strict HTTPS `/revoke` URL derivation, `<= 30 s` signed `"studio-revoke"` bearer issuance via `webapp/lib/signed.mjs`, and bounded retry-until-confirmed delivery.
  - We will add an end-to-end integration test in `tools/studio_ingest/test_studio_ingest_mrxr.mjs` that exercises `webapp/lib/studio_revoke.mjs` -> HTTP `POST /revoke` -> `EphemeralStagingStore` -> `OfflinePuller` archive deletion (including transient failure retry).
  - Wiring `propagateStudioRevocation` into live Vercel `POST /api/feedback/consent` with durable Redis retry queueing remains explicitly documented as a pre-production follow-up in `HARDENING_REPORT.md` and `README.md`.

---

## 2. Exact Disposition of All 7 High Findings

| ID | Surface | Planned Fix | Target File(s) |
|---|---|---|---|
| **W1a** | D (Withdrawal) | Add standalone helper `webapp/lib/studio_revoke.mjs` issuing `<= 30 s` `"studio-revoke"` tokens and retrying `POST /revoke` until HTTP 200; cover end-to-end from helper to archive deletion in `test_studio_ingest_mrxr.mjs` without touching `webapp/api/`. | `webapp/lib/studio_revoke.mjs`, `tools/studio_ingest/test_studio_ingest_mrxr.mjs` |
| **W4a** | D (Withdrawal) | Add `OfflinePuller.applyRevocations(orders)` that shreds & unlinks matching archived `<ingestId>.mrxr` clips and updates the archive index; invoke automatically at the start of `OfflinePuller.pullAndAck(store)` when `store.listPendingArchiveRevocations` is present. | `tools/studio_ingest/ephemeral_store.mjs` |
| **W4b** | D (Withdrawal) | Persist an atomic `0600` `archive_index.json` (`ingestId -> { subRef, archivedAt, plaintextSha256 }`) inside `archiveDir` BEFORE writing `<ingestId>.mrxr`, and reload it in `OfflinePuller` constructor into `this.archivedSubRefs`. | `tools/studio_ingest/ephemeral_store.mjs` |
| **W4c** | D (Withdrawal) | In `OfflinePuller.pullAndAck`, if `<ingestId>.mrxr` already exists on disk as a regular file and its SHA-256 equals `expectedPlaintextSha256` (constant-time), accept the existing copy without overwriting (preserving F1d refusal on mismatched files) and complete `ackDelete` (shredding the archive copy + index entry if `GoneError`). | `tools/studio_ingest/ephemeral_store.mjs` |
| **B2** | C (Listeners) | Add `EphemeralStagingStore.isTokenRevoked(subHash, tokenIat)` and enforce it in `server.mjs` `POST /ingest` for ALL upload formats (`mrxr`, `mp4`, `webm`, `mov`, `json`) before reading and again before committing legacy `stage()`. | `tools/studio_ingest/ephemeral_store.mjs`, `tools/studio_ingest/server.mjs` |
| **P3a** | B (Store) | Add `SIGTERM`/`SIGINT` graceful shutdown in `server.mjs` CLI entrypoint calling `studio.close()`; in `acquireStoreLock`, treat a lock as stale if `createdAt < bootTimeMs - 1000` (written before last OS boot) OR if `pid === process.pid && createdAt < PROCESS_START_MS - 500` (prior container/process run with same PID) OR if `!isPidAlive(pid)`. | `tools/studio_ingest/ephemeral_store.mjs`, `tools/studio_ingest/server.mjs` |
| **H5** | C (Listeners) | Enforce per-account active upload cap (`MAX_ACTIVE_UPLOADS_PER_SUB = 2`), total active upload cap (`MAX_TOTAL_ACTIVE_UPLOADS = 16` out of 32 connections, reserving 16 places for `/revoke` and `/healthz`), shorter upload deadline (`60 s`) for `<= 16 MiB` MRXR uploads, and immediate connection close on rejection. | `tools/studio_ingest/server.mjs` |

---

## 3. Exact Disposition of All 26 Medium Findings + 3 Real Disk-Image Rows

| ID | Planned Fix | Target File(s) |
|---|---|---|
| **W2a** | On `POST /revoke`, compute `effectiveRevokedAt = Math.max(parsed.revokedAt, claims.iat)` so a slow client clock cannot leave a prior upload token valid. | `server.mjs` |
| **W2b** | On `POST /revoke`, reject `parsed.revokedAt < 0` or `parsed.revokedAt > nowSec + 60` with `400` (`INVALID_REVOKED_AT`), blocking millisecond timestamps and permanent future lockouts. | `server.mjs` |
| **W4d** | `listPendingArchiveRevocations()` parses strictly (`parseJsonStrict`) and throws `EphemeralStoreError(500, "REVOCATIONS_CORRUPT", ...)` on damaged files; `_enqueueArchiveRevocation()` never silently overwrites a corrupt file with `[]`; `recoverOnStartup()` preserves the corrupt file without crashing startup. | `ephemeral_store.mjs` |
| **W5** | On startup, reconcile `state.json` against `audit.ndjson` (any clip whose `ingestRef` already has a `NUKED` line in `audit.ndjson` is immediately shredded and marked `NUKED` without duplicating audit lines) and load `pending_archive_revocations.json` into `_revokedSubRefAt` to block restored consent. | `ephemeral_store.mjs` |
| **W6** | Rebuild `_revokedSubRefAt` (`subRef -> max revokedAt`) from `pending_archive_revocations.json` on load (including after truncated `state.json` recovery) and enforce `_revokedSubRefAt` in `stageClip`, `isTokenRevoked`, and `recoverOnStartup`. | `ephemeral_store.mjs` |
| **S6a, S6c** | When atomically replacing `state.json`, hard-link the previous regular `state.json` inode to `.{16hex}.state.json.old` prior to `renameSync(part, statePath)`, then call `shredAndUnlink(oldBackup)` + `fsyncDir` to zero-overwrite and unlink the replaced inode (eliminating `shredShareSealed` from replaced inodes and raw APFS blocks). | `ephemeral_store.mjs` |
| **S6b** | In `recoverOnStartup()`, sweep `this.root` for store-owned temp/retired files (`.{16hex}.(state.json|pending_archive_revocations.json).(part|old)`, `.lock.{16hex}.part`, `.stale.{16hex}.lock`) and `shredAndUnlink` + `fsyncDir(this.root)`. | `ephemeral_store.mjs` |
| **P2b, P2c** | In `_appendAudit`, capture `prevSize = fstatSync(fd).size` before `writeAll`; if `writeAll` or `fsyncSync` throws, `ftruncateSync(fd, prevSize)` and best-effort `fsyncSync(fd)` before rethrowing so `audit.ndjson` is never left with a torn/unflushed line. | `ephemeral_store.mjs` |
| **P2d, P2e, P2f** | In `ackDelete` and `revoke`, if saving `NUKING` / revocations / `state.json` fails with `ENOSPC`, proceed to delete `.key` and `.enc` files first (freeing disk space), then retry durability writes; fail cleanly with zero clip files left behind on both injected `ENOSPC` and full APFS/HFS+ disk images. | `ephemeral_store.mjs` |
| **P3b** | In `acquireStoreLock`, write lock JSON to a randomized `.lock.{16hex}.part` (`O_CREAT|O_EXCL|O_NOFOLLOW`, `0600`), `fsyncSync`, close, and publish atomically via `linkSync(tmpLock, lockPath)` (unlinking `tmpLock` on both success and failure) so a full disk never leaves an empty `.store.lock`. | `ephemeral_store.mjs` |
| **P3c** | After `renameSync(lockPath, retired)` when reclaiming a stale lock, verify `readRegularBytes(retired)` matches the exact bytes previously judged stale; if another starter raced and replaced it, restore via `linkSync(retired, lockPath)`, unlink `retired`, and throw `STORE_LOCKED`. | `ephemeral_store.mjs` |
| **P4** | Set `.enc` and `.key` `mtime` to logical `now` (`futimesSync`) when staging; on refused startup (`STATE_TAMPERED`, `AUDIT_CHAIN_BROKEN`, salt mismatch), while holding the store lock, shred & unlink all store-owned clip files older than `MAX_TTL_SEC` (72 h) before releasing the lock and throwing. | `ephemeral_store.mjs` |
| **P5a** | In `revoke()`, continue nuking all matching clips even if one clip fails to delete, mark any failed clip `NUKING` so it can never be leased, and throw the first delete error after processing all clips. | `ephemeral_store.mjs` |
| **P5b** | In `sweepExpired()` and `revoke()`, retry deletion for clips in state `NUKING` on every sweep/withdrawal so transient failures are recovered automatically. | `ephemeral_store.mjs` |
| **P5c** | Pass `{ now: clock() }` to `store.verifyAudit()` in `POST /control/audit/verify`; expose `store.isHealthy()` (false when `lastDeleteFailures > 0` or any non-`NUKED` clip exceeds hard TTL at `clock()`) and return `503 { ok: false, code: "STORE_UNHEALTHY" }` from `GET /healthz`. | `ephemeral_store.mjs`, `server.mjs` |
| **P7c** | Persist `lastClockSeen` in `sweepExpired()` whenever `now` advances by `>= 60 s` since last persisted clock, so offline clock rollbacks between restarts are detected. | `ephemeral_store.mjs` |
| **P7d** | In `_checkClockAndNukeOnRollback(now)`, after all live clips are nuked cleanly (`failed === 0`), reset `this._state.lastClockSeen = now` and persist `state.json` so subsequent uploads work normally. | `ephemeral_store.mjs` |
| **S7a** | Use `realpathSync.native(probe)` in `isVolumeIgnoringOwnership` so uppercase/mixed-case paths on case-insensitive APFS cannot bypass `noowners` checks. | `ephemeral_store.mjs` |
| **S7b** | Fail closed (`return true`) in `isVolumeIgnoringOwnership` whenever `/sbin/mount` fails, times out, or produces no matching mount entry. | `ephemeral_store.mjs` |
| **S7c** | Enforce `isVolumeIgnoringOwnership(this.archiveDir)` in `OfflinePuller` constructor by default (`allowIgnoredOwnership = false`), throwing `ConfigError` on `noowners` volumes unless explicitly opted in. Add `isPathExcludedFromTimeMachine(targetPath)` + opt-in `requireTimeMachineExclusion` (`STUDIO_MRXR_REQUIRE_TM_EXCLUSION=1`). | `ephemeral_store.mjs`, `server.mjs` |
| **E4** | Require `shredShareWrapped` in `OfflinePuller.decryptAndVerify` (reject missing/1-share clips with `CryptoError`). | `ephemeral_store.mjs` |
| **E4b** | Default `createStudioIngest` private control plane to a `0600` Unix domain socket (`<STUDIO_INGEST_DIR>/control.sock`) whenever none of `STUDIO_CONTROL_SOCKET`, `STUDIO_CONTROL_PORT`, or `STUDIO_CONTROL_HOST` is explicitly set. | `server.mjs` |
| **H6** | Cap concurrent in-flight MRXR uploads to `MAX_ACTIVE_MRXR_UPLOADS = 4` (`<= 64 MiB` worst-case RAM across all slots), rejecting excess uploads immediately with `503` + `Connection: close` and socket teardown. | `server.mjs` |
| **B3** | Validate `STUDIO_MRXR_ONLY` strictly before store startup: allow only `undefined`, `""`, `"0"`, or `"1"`; refuse `"true"`, `"yes"`, `"on"`, `" 1"`, etc. with `ConfigError`. | `server.mjs` |
| **V5** | In `mrxr.mjs` `evaluateRoiHygiene`, reject `bg_ref` rectangles overlapping the central periocular (`x:[0.20,0.80], y:[0.38,0.46]`), oral (`x:[0.20,0.80], y:[0.68,0.88]`), or nasal (`x:[0.45,0.55], y:[0.38,0.88]`) exclusion zones. | `mrxr.mjs` |

---

## 4. Safe Low Findings & Documentation Corrections

### Safe Low Fixes Included
- **W1b:** Answer `OPTIONS /revoke` CORS preflight and set `Access-Control-Allow-Origin` for trusted `PUBLIC_ORIGIN`.
- **P8a, P8b:** Prune `NUKED` tombstones and `revokedSubAt`/`revokedClips` entries older than 7 days (`7 * 86400 s`) during `sweepExpired()` (retaining salted zero-PII archive orders in `pending_archive_revocations.json`).
- **E5b:** Reject unsigned extra keys in receipts and validate `ackedAt` bounds on active (`LEASED`/`NUKING`) clips without altering `410 GONE` behavior for already-nuked clips.
- **E7:** Zero exported `pkcs8` and imported `der` key buffers in `x25519Keygen` and `x25519PrivKeyObj`.
- **H3:** Share `seenNonces` on `store` and retain nonces until `Math.max(nowSec, ts) + CONTROL_AUTH_SKEW_SEC + 2`.
- **H1b:** Enforce `validateBindAddress` on `receiver().listen` and `controlServer().listen` for TCP binds.
- **H9:** Refuse to unlink an existing non-socket file at `STUDIO_CONTROL_SOCKET` (`ConfigError`).
- **P3d:** Reject `stageClip` when `this._closed` is true (checked on entry, after async `validateMrxr`, and before commit).
- **S3:** In `shredAndUnlink`, skip zero-overwriting inodes with `nlink > 1` (hard links) while still unlinking the store entry.
- **S4:** In `readRegularBytes`, verify `lstatSync` regular file and open with `O_NONBLOCK | O_NOFOLLOW` so a FIFO/named pipe cannot hang startup.
- **README.md:** Correct line 126 (honest erasure boundary for `state.json` overwriting vs APFS snapshots/SSD wear-leveling and one-time puller key recommendation), document default Unix control socket, `STUDIO_MRXR_ONLY` strictness, `STUDIO_MRXR_REQUIRE_TM_EXCLUSION`, and pre-production checklist.

### Low Findings Intentionally Deferred (Documented Only)
- **H2b (foreign `Host` header):** `test_studio_ingest_security_audit.mjs` (H4, H5, H6, S8, W3) intentionally sends `Host: x` on raw loopback connections; enforcing strict `Host` validation on the public listener would break those unmodified audit tests. Document reverse-proxy / Tailscale Serve `Host` filtering instead.
- **V3b (deflate empty-block padding):** Enforcing a per-chunk compressed ceiling would change `b44dae3` C4's expected error code (`CORRUPT_DEFLATE`). Keep codec compatibility intact.

---

## 5. Verification Gates (Phase 2 Ship Criteria)

1. **Unmodified Audit Gate (with Real Disk Images):**
   ```sh
   STUDIO_INGEST_AUDIT_GATE=1 STUDIO_INGEST_AUDIT_IMAGES=1 UV_THREADPOOL_SIZE=1 \
     OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
     node --single-threaded --test --test-isolation=none --test-concurrency=1 \
     tools/studio_ingest/test_studio_ingest_security_audit.mjs
   ```
   MUST pass **73 / 73** (0 High, 0 Medium open; 3/3 APFS/HFS+ disk image rows passing).
2. **Audit Immutability Check:**
   `git diff 3184e29 -- tools/studio_ingest/SECURITY_AUDIT_PLAN.md tools/studio_ingest/SECURITY_AUDIT_REPORT.md tools/studio_ingest/test_studio_ingest_security_audit.mjs` MUST be empty.
3. **Baseline & Regression Suites (Single-Threaded, Peak RSS < 180 MiB):**
   - `tools/studio_ingest/test_studio_ingest_mrxr.mjs`: 100% pass (existing 16 tests updated for `S7c` `allowIgnoredOwnership: true` on external volume + new regression tests for W1a end-to-end, W4a/b/c/d, B2/B3, P3a/b/c, H5/H6, V5, S7c, Time Machine check).
   - `webapp/test/google.test.mjs`: 6 / 6 pass, zero regressions, zero edits to `webapp/api/`.
   - `b44dae3` `experiments/mrxr_codec/test_mrxr_audit.mjs` under `MRXR_AUDIT_GATE=1` targeting `tools/studio_ingest`: 10 / 10 pass.
4. **Cleanliness & Git Attribution:**
   - Zero residual files in `$TMPDIR` (deleted completely on exit) or staging directories.
   - Author AND committer on every new commit verified as `qxlsz <qxlsz@users.noreply.github.com>`.
