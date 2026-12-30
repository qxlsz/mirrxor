# MRXR v1 End-to-End 3-Tier Privacy Loop — Preregistered Verification Protocol

**Branch:** `qxlsz/sprint-mrxr-e2e-privacy-loop` (atop `origin/main` @ `462a6724d3aa4228cc5a432b31015515bfff7fde`)  
**Protocol Phase:** Phase 1 — Preregistration Lock (committed and pushed before any test code is written or executed)  
**Scope:** Strictly isolated under `experiments/mrxr_e2e_privacy_loop/`. Zero edits to `webapp/`, `tools/studio_ingest/`, or any other directory. All three tiers are staged verbatim read-only (`0444`) into `$TMPDIR` via `git show` so any cross-tier wire, header, HMAC, receipt, or endpoint mismatch is surfaced honestly rather than papered over.

---

## 1. Pinned Commits & Staged File SHA-256 Manifest

| Tier | Branch | Full Commit SHA | Short SHA | Role |
|---|---|---|---|---|
| **Base** | `origin/main` | `462a6724d3aa4228cc5a432b31015515bfff7fde` | `462a672` | Clean repository base for harness |
| **Tier 1 (Browser Client)** | `origin/qxlsz/sprint-mrxr-browser-client` | `186777d870a03f16e07860f05454f247172c774d` | `186777d` | Pure Web-API MRXR v1 ROI-tile client (`CompressionStream` + WebCrypto, 0 `node:*` imports) |
| **Tier 2 (Studio Ingest)** | `origin/qxlsz/sprint-mrxr-studio-ingest-hardened` | `e74911e5f9cebc7dc7c17d003dfdae5066510a73` | `e74911e` | Hardened split-key X25519/AES-256-GCM ephemeral staging server, Ed25519 control plane & `OfflinePuller` |
| **Tier 3 (Webapp / Revoke)** | `origin/qxlsz/sprint-web-studio-revoke` | `b2d34cf87fb995088d1cf24249a79396410338e7` | `b2d34cf` | Single-function Vercel router, Google/feedback consent API, HMAC token issuer, and durable Redis retry queue for `/revoke` |

### Exact Staged File SHA-256 Checksums (verified on every test run)

| Tier | Pinned Commit | Repo Path | SHA-256 |
|---|---|---|---|
| Tier 1 | `186777d` | `experiments/mrxr_browser_client/mrxr_web_client.mjs` | `85b4aabc798e9232fb4e5408dee3e502a9bb14a6cf3607b96ce3e72eb1662990` |
| Tier 2 | `e74911e` | `tools/studio_ingest/ephemeral_store.mjs` | `ea5ee506ca9a11f05d5dfec39213bc4ceda0515d9f7df74774a082dedef39f7f` |
| Tier 2 | `e74911e` | `tools/studio_ingest/mrxr.mjs` | `0530d6b9ecafaa08c0a391c58824d155d6b375633c288b24e8a06ff2de063506` |
| Tier 2 | `e74911e` | `tools/studio_ingest/server.mjs` | `40be1a1d14f5f9b00b0796dd39413aa8d0ccc9258df057d3c4d5eb31d812b198` |
| Tier 3 | `b2d34cf` | `webapp/api/router.mjs` | `09549d16cc808c257237314ae89f47100916960bae40de8e7e9f45284f9f8678` |
| Tier 3 | `b2d34cf` | `webapp/lib/account.mjs` | `3740bf8dcfa7123707605f09b1ebc4a929cd281d91c23f850b6163ed5c327bec` |
| Tier 3 | `b2d34cf` | `webapp/lib/feedback.mjs` | `5d742b99f6c08db9b39794b3401948a8e894c08cfa8cffb4ba8f46341df12118` |
| Tier 3 | `b2d34cf` | `webapp/lib/mac-release.mjs` | `a788f12b5078dc260ab0580a8c1ae073fbfab573546514041672b360663798d8` |
| Tier 3 | `b2d34cf` | `webapp/lib/oura.mjs` | `2df52739a71f8a0528d5d2ab56ee0f7a9ff2746f3aba41723c44e5c74dd064e7` |
| Tier 3 | `b2d34cf` | `webapp/lib/relay.mjs` | `c940c55cfc39f77890ded274aae81c2f34d327388a006a3cbe72bdbd5027597d` |
| Tier 3 | `b2d34cf` | `webapp/lib/router.mjs` | `1d0a6993c21a0fea2c7b83e00a28b331542f65e422b989892ead716d5595cd66` |
| Tier 3 | `b2d34cf` | `webapp/lib/shortcut.mjs` | `10bc6a9361e12a7a5447d9d87c9febbb3ad7acf1fd8aac982809cbecee54e513` |
| Tier 3 | `b2d34cf` | `webapp/lib/signed.mjs` | `f7a3bf3c40c012f8b8008b526a5cd6179f5117c8e335c76a191fdfb2b5e2422f` |
| Tier 3 | `b2d34cf` | `webapp/lib/store.mjs` | `3d4fcefc08cdb3a4128672a3adb3a693bac53a38d4499516e362afcbfd9b5788` |
| Tier 3 | `b2d34cf` | `webapp/lib/studio_revoke.mjs` | `444e103158cc776679e67d0203772afa9cba298d825c52abeb5f0b8490e8966d` |

> **Shared-module equivalence note (checked via `git diff`):** `webapp/lib/signed.mjs` is byte-for-byte identical between `e74911e` and `b2d34cf`; `webapp/lib/feedback.mjs` preserves `validFeedback` verbatim while adding `withdrawn` detection in `feedback()`.

---

## 2. Live 3-Tier Loopback Architecture & Runtime Constraints

- **Loopback HTTP topology:**
  - **Tier 1 (`186777d`):** `MrxrBrowserClient` using Node's Web-standard `CompressionStream('deflate-raw')`, `DecompressionStream('deflate-raw')`, `crypto.subtle`, and live `fetch` (`allowLoopbackHttp: true`).
  - **Tier 2 (`e74911e`):** `createStudioIngest` running BOTH listeners live over loopback TCP (`STUDIO_INGEST_HOST=127.0.0.1`, `STUDIO_INGEST_PORT=0`, `STUDIO_CONTROL_HOST=127.0.0.1`, `STUDIO_CONTROL_PORT=0`, `STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP=1` because `/Volumes/bujji1` is mounted `noowners`), paired with `OfflinePuller` communicating strictly over signed HTTP control-plane requests (`/control/staged`, `/control/lease`, `/control/pull/:id`, `/control/ack-delete`, `/control/revocations`, `/control/audit/verify`).
  - **Tier 3 (`b2d34cf`):** Live loopback `http.createServer` invoking `webapp/lib/router.mjs::dispatch` with real `globalThis.fetch` for outbound Studio `/revoke` calls, `createMemoryRevokeQueueStore()` (which executes `studioRevokeQueueScript` verbatim), and an in-memory `feedbackDb` executing `feedback.mjs`'s exact Redis Lua transaction semantics.
- **Execution constraints:** Zero external npm dependencies; single-threaded `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 node --test --test-concurrency=1`; peak RSS `< 180 MiB`; external `$TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mrxr-e2e-privacy-loop` deleted completely on exit.

---

## 3. Preregistered E2E Scenarios (S1–S8)

Every scenario runs against the staged read-only commits over live loopback HTTP.

### S1 — Happy-Path Lossless `0.00 dB` 3-Tier Roundtrip & Auto-Nuke
- **Flow:**
  1. User grants `replayVideoOptIn: true` via Tier 3 (`POST /api/feedback/consent`) and obtains a signed `"studio"` upload bearer token (verifying token format & HMAC parity with Tier 3's `signed.mjs`).
  2. Tier 1 (`MrxrBrowserClient`, Profile A & Profile B) packs synthetic 4:4:4 ROI tiles, builds preview, explicitly calls `grantUploadConsent()`, and uploads MRXR v1 over live HTTP `POST /ingest` to Tier 2.
  3. Verify Tier 2 stores only `0600` encrypted `.enc`/`.key` ciphertext on disk (no plaintext `MRXR` magic).
  4. `OfflinePuller` queries `GET /control/staged`, acquires lease via `POST /control/lease`, downloads encrypted bundle via `GET /control/pull/:id`, decrypts split-key envelope, decodes MRXR v1, and verifies **bit-exact `0.00 dB` lossless RGB reconstruction (`maxAbsErr === 0`, `MSE === 0`)** against original Tier 1 tiles.
  5. `OfflinePuller` signs a `v: 2` Ed25519 pull-ack receipt and submits `POST /control/ack-delete` to Tier 2.
  6. Tier 1 calls `verifyNukeReceipt(receipt, { pullerEd25519Pub, pullerKeyId })` and transitions to `verified_nuked`.
- **Pass criteria:** Bit-exact `0.00 dB` pixel match; `receiptHash` matches between Tier 1 and Tier 2; `clips/` has **0 residual files**; `POST /control/audit/verify` passes with `openStaged === 0`; `GET /healthz` returns `200`.

### S2 — Consent Withdrawal While Tier 2 Is UP (Staged + Archived Deletion & Refusal)
- **Flow:**
  1. User uploads two clips (`C_archived`, `C_staged`) from Tier 1 to Tier 2. `OfflinePuller` pulls, archives, and ack-deletes `C_archived`; `C_staged` remains staged on Tier 2.
  2. User withdraws consent via Tier 3 live HTTP `POST /api/feedback/consent` (`{ numericTraceOptIn: false, replayVideoOptIn: false }`).
  3. Tier 3 delivers live HTTP `POST /revoke` to Tier 2 and returns `200` with `studioRevocation.status === "confirmed"`.
  4. Verify `C_staged` is immediately crypto-shredded from Tier 2 `clips/` (and `GET /control/pull/:id` returns `410 Gone`).
  5. `OfflinePuller` polls `GET /control/revocations` and applies revocations -> `C_archived.mrxr` is shredded from archive disk and removed from `archive_index.json`.
  6. Subsequent upload attempts using the withdrawn user's previously issued `"studio"` token fail closed:
     - MRXR upload (`POST /ingest`, `application/vnd.mirrxor.roi+deflate`) -> `403 { ok: false, code: "USER_REVOKED" }`.
     - Raw video upload (`POST /ingest`, `video/mp4`) -> `403 { ok: false, code: "USER_REVOKED" }` (and `415` under `STUDIO_MRXR_ONLY=1`).
     - Tier 3 `POST /api/auth/google/ingest-token` after withdrawal -> `403`.
- **Pass criteria:** Both staged and archived clips deleted; zero residual clip files; all post-withdrawal uploads and new token requests refused fail-closed.

### S3 — Consent Withdrawal While Tier 2 Is DOWN (Durable Retry Queue & Authenticated Drain)
- **Flow:**
  1. Upload `C_archived` (pulled into archive) and `C_staged` (remains staged on Tier 2).
  2. Stop Tier 2 completely (close both ingest and control listeners).
  3. User withdraws consent via Tier 3 `POST /api/feedback/consent` (`{ numericTraceOptIn: false, replayVideoOptIn: false }`).
  4. Verify Tier 3 returns `202` with `studioRevocation.status === "queued"` (withdrawal never silently dropped!).
  5. Inspect the durable retry queue snapshot: verify **zero leakage** of user email, raw Google sub, bearer tokens, HMAC signatures, `STUDIO_INGEST_SHARED_SECRET`, `SESSION_SECRET`, or `STUDIO_REVOKE_DRAIN_SECRET`.
  6. Restart Tier 2 against the same storage directory.
  7. Advance Tier 3 drain clock past `nextAttemptAt` and invoke authenticated `POST /api/studio/revoke/drain` (Bearer `STUDIO_REVOKE_DRAIN_SECRET`).
  8. Verify drain delivers withdrawal (`claimed === 1`, `delivered === 1`, `remaining === 0`), Tier 2 immediately nukes `C_staged`, `OfflinePuller` fetches `GET /control/revocations` and deletes `C_archived`, and a second `POST /api/studio/revoke/drain` is an idempotent no-op (`claimed === 0`, `delivered === 0`).
- **Pass criteria:** Zero silent drop during downtime; zero PII/secret leakage in queue; idempotent delivery after restart wipes both staged and archived clips.

### S4 — Stale PID Lock Recovery After Simulated Crash/Reboot & Startup TTL Sweep
- **Flow:**
  1. Stage a clip `C_exp` on Tier 2 with short TTL (`STUDIO_INGEST_TTL_SEC=10`), then stop Tier 2 cleanly.
  2. Simulate a hard crash/reboot by planting:
     - a stale `.store.lock` containing a dead PID (`!isPidAlive`) and pre-boot `createdAt`, AND
     - an orphaned `.part` file in `clips/`.
  3. Restart Tier 2 with clock advanced past `ttlSec + leaseTtlSec` (`+200 s`).
- **Pass criteria:** Tier 2 reclaims the stale `.store.lock` without throwing `STORE_LOCKED`; startup recovery shreds the orphan `.part` and expires/crypto-shreds `C_exp`; `clips/` is empty; `GET /healthz` returns `200`; `POST /control/audit/verify` passes with `openStaged === 0`.

### S5 — Zero-Egress Before Consent & Instant Single-Clip Revoke (`410 Gone`)
- **Flow:**
  1. Attach a counting fetch spy to Tier 1 `MrxrBrowserClient`. Record frames, call `stopAndBuildPreview()`, inspect preview, and attempt `uploadClip()` BEFORE `grantUploadConsent()`.
  2. Verify `uploadClip()` throws `CONSENT_REQUIRED` with **0 fetch calls** and `bytesSent === 0`.
  3. Call `grantUploadConsent()`, upload clip to Tier 2, then invoke `client.revokeClip({ ingestUrl, revokeToken, allowLoopbackHttp: true })` (using a short-lived `"studio-revoke"` token minted by `issueStudioRevokeToken`).
  4. Verify Tier 2 immediately shreds ciphertext (`clips/` empty), `client.state === "verified_nuked"`, `POST /control/lease` returns `lease: null`, and `GET /control/pull/:ingestId` returns `410 Gone` (`code: "CLIP_GONE"`).
- **Pass criteria:** Strictly zero bytes egressed before consent; instant clip revoke wipes disk ciphertext and yields `410 Gone` on subsequent control-plane pull.

### S6 — Tampered Ed25519 Receipt & Cross-Clip / Replay Attack Rejection
- **Flow:**
  1. Complete a real Tier 1 -> Tier 2 upload and `OfflinePuller` pull to obtain a valid signed `v: 2` Ed25519 receipt `R1` for clip `C1`, and a second valid receipt `R2` for clip `C2`.
  2. Verify Tier 1 `verifyNukeReceipt()` fails closed against:
     - bit-flipped Ed25519 signature (`INVALID_SIGNATURE`),
     - cross-clip receipt (`R2` presented for `C1` -> `RECEIPT_MISMATCH`),
     - altered `plaintextSha256`, `ciphertextSha256`, or `pullerKeyId` (`RECEIPT_MISMATCH`),
     - replaying `R1` after `C1` is already verified (`RECEIPT_REPLAY`),
     - non-canonical padded base64url signature (`INVALID_RECEIPT`).
  3. Also verify Tier 2 `POST /control/ack-delete` rejects tampered receipts fail-closed (`400`/`403`) without deleting the staged clip until the genuine receipt arrives.
- **Pass criteria:** Every forged, cross-clip, and replayed receipt is rejected fail-closed by both Tier 1 and Tier 2.

### S7 — Per-Account Concurrency Flood Limit & Unauthenticated Drain Refusal
- **Flow:**
  1. Open 2 concurrent in-flight slow HTTP `POST /ingest` streams on Tier 2 for Account A (`MAX_ACTIVE_UPLOADS_PER_SUB = 2`).
  2. Send a 3rd concurrent `POST /ingest` for Account A -> verify Tier 2 rejects immediately with `429 { ok: false, code: "TOO_MANY_CONCURRENT_UPLOADS" }`.
  3. While Account A's 2 uploads are still held open, verify Account B can still upload (`201`) and Account A's `POST /revoke` still succeeds (`200`).
  4. Send `POST /api/studio/revoke/drain` to Tier 3 with:
     - missing `Authorization` header -> `401`,
     - wrong bearer secret -> `401`,
     - untrusted `Host` / missing `X-Forwarded-Proto: https` -> `403`,
     - cross-site `Origin` -> `403`,
     - `GET` instead of `POST` -> `405`.
- **Pass criteria:** Per-account concurrency cap blocks Account A's flood without starving Account B or `/revoke`; every unauthenticated or untrusted `/api/studio/revoke/drain` request is rejected fail-closed (`401`/`403`/`405`).

### S8 — Cross-Tier Wire-Contract Compatibility Audit (Honest Mismatch Probe)
Explicitly exercises every subtle boundary across `186777d`, `e74911e`, and `b2d34cf` and records exact live results (pass vs mismatch + minimal production adapter needed):
1. **Token & HMAC wire contract (`signed.mjs` across `b2d34cf` <-> `e74911e`):** Verify `"studio"` and `"studio-revoke"` tokens, 43-char base64url `sub`, TTL caps (`600s` / `30s`), `Origin`, and `Idempotency-Key` header handling live.
2. **Client-side `sealMrxrEnvelope()` (`186777d`) vs Hardened `OfflinePuller.decryptAndVerify()` (`e74911e` E4 split-key):** Probe whether `186777d`'s 1-share client-sealed envelope is accepted or rejected by `e74911e`'s `OfflinePuller.decryptAndVerify` (vs `unwrapDekX25519` + `decryptEnvelopeChunks`), and record exact status.
3. **ROI hygiene drift (`186777d` vs `e74911e` V5 `bg_ref` facial-band rules):** Probe a frame whose `bg_ref` sits in the central facial periocular/oral/nasal exclusion band without overlapping the 3 skin tiles — record whether Tier 1 accepts and Tier 2 rejects (`415`).
4. **Loopback `ingest-token` URL scheme asymmetry (`b2d34cf` `account.mjs::studioURL` vs `studio_revoke.mjs::studioRevokeConfig`):** Probe `POST /api/auth/google/ingest-token` under loopback `http://127.0.0.1:<port>/ingest` vs HTTPS `STUDIO_INGEST_URL` and record exact HTTP responses (`503` vs `200`).
5. **Delayed drain + re-consent timestamp clamping (`b2d34cf` `drainStudioRevocationQueue` <-> `e74911e` W2a `Math.max(parsed.revokedAt, claims.iat)`):** Probe withdraw at `t1` while Tier 2 is down -> re-consent and upload new clip at `t2` -> delayed drain at `t3 > t2` — record honestly whether Tier 2's W2a clamp retroactively revokes the post-re-consent clip `t2`.
6. **Single-clip browser `revokeToken` provisioning gap & partial consent withdrawal (`numericTraceOptIn`-only drop):** Probe whether Tier 3 exposes a browser single-clip `"studio-revoke"` token route and whether withdrawing only `numericTraceOptIn` while keeping `replayVideoOptIn: true` triggers an account-wide Studio `/revoke`.

---

## 4. Verdict Criteria (Locked for `RESULTS.md`)
- **`READY`:** All S1–S7 pass AND S8 finds **zero** production-blocking wire mismatches between `186777d`, `e74911e`, and `b2d34cf`.
- **`ADAPTER NEEDED`:** All S1–S7 core loop behaviors pass, AND S8 identifies one or more concrete cross-branch wire or behavioral mismatches requiring a small targeted fix/adapter before unified production merge (with exact file, line, reproduction, and minimal remediation documented in `RESULTS.md`).
