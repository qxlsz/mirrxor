# MRXR v1 End-to-End 3-Tier Privacy Loop — Live Loopback Verification Results

**Branch:** `qxlsz/sprint-mrxr-e2e-privacy-loop` (base `origin/main` @ `462a672`, Phase 1 preregistration lock @ `655b122`)  
**Pinned Commits Staged Read-Only (`0444`) via `git show`:**
- **Tier 1 (Browser Client):** `186777d870a03f16e07860f05454f247172c774d` (`origin/qxlsz/sprint-mrxr-browser-client`)
- **Tier 2 (Studio Ingest):** `e74911e5f9cebc7dc7c17d003dfdae5066510a73` (`origin/qxlsz/sprint-mrxr-studio-ingest-hardened`)
- **Tier 3 (Webapp / Revoke):** `b2d34cf87fb995088d1cf24249a79396410338e7` (`origin/qxlsz/sprint-web-studio-revoke`)

**Runtime & Resource Measurements (`/usr/bin/time -l`, single-threaded `node --test --test-concurrency=1`):**
- **Node.js:** `v26.13.0` (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 UV_THREADPOOL_SIZE=1`)
- **Test Result:** **8 / 8 scenarios passed** (`0` failed, `0` skipped, all 15 staged file SHA-256 checksums verified)
- **Wall Time:** **`3.83 s`** (`3755.3 ms` test runner duration; `0.64 s` user, `0.29 s` sys)
- **Peak RSS (`maximum resident set size`):** **`109,903,872` bytes (`104.81 MiB`)** — well below the `< 180 MiB` cap (`peak memory footprint`: `17,893,968` bytes / `17.06 MiB`)
- **Temp Hygiene:** `$TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mrxr-e2e-privacy-loop` verified empty after test teardown and removed completely on exit.

---

## 1. 3-Tier Interop Verdict: **`ADAPTER NEEDED`**

### Bottom Line
- **Core live 3-tier privacy loop (S1–S7): 100% PASS, zero security or privacy bypasses.**
  - `webapp/lib/signed.mjs` is byte-for-byte identical between `e74911e` and `b2d34cf`.
  - Live Tier 1 `POST /ingest` (`MRXR v1`) -> Tier 2 split-key X25519/AES-256-GCM staging -> `OfflinePuller` Ed25519-signed HTTP control-plane pull & decrypt -> bit-exact **`0.00 dB`** lossless reconstruction (`maxAbsErr = 0`, `MSE = 0`) -> `v: 2` Ed25519 pull-ack verified by Tier 1 -> zero residual disk files works **unmodified**.
  - Live Tier 3 consent withdrawal -> Tier 2 `POST /revoke` (both while Tier 2 is **UP** `200 confirmed` and while **DOWN** `202 queued` -> authenticated `POST /api/studio/revoke/drain`) -> immediate staged wipe + `GET /control/revocations` -> `OfflinePuller` archive deletion + post-withdrawal `403 USER_REVOKED` / `415` refusal works **unmodified**.
- **Why `ADAPTER NEEDED` instead of `READY`:** S8 surfaced **5 concrete cross-branch wire / behavioral mismatches** between `186777d`, `e74911e`, and `b2d34cf`. Every mismatch is **fail-closed or privacy-conservative** (none leaks data or bypasses deletion), but small targeted fixes are needed before merging all three branches into unified production.

---

## 2. Scenario Scorecard (S1–S8)

| Scenario | Description | Result | Duration | Verified Live Evidence |
|---|---|---:|---:|---|
| **S1** | Happy-path lossless `0.00 dB` 3-tier roundtrip, Ed25519 receipt verification & zero residual files | **PASS** | `437.7 ms` | Profile A & Profile B synthetic 4:4:4 tiles encoded via Tier 1 Web `CompressionStream`, staged `0600` ciphertext-only (no `MRXR` magic on disk), pulled & decrypted via live signed HTTP control plane with `maxAbsErr = 0` & `MSE = 0` (`0.00 dB`), Ed25519 `v: 2` receipt verified by Tier 1 (`verified_nuked`, matching `receiptHash`), `clips/ = []`, `audit.openStaged = 0`, `/healthz = 200`. |
| **S2** | Consent withdrawal while Tier 2 is UP (staged + archived deletion & raw-video refusal) | **PASS** | `362.0 ms` | Tier 3 `POST /api/feedback/consent` (`false/false`) delivered live `POST /revoke` -> `200 confirmed`; staged clip immediately shredded (`clips/ = []`, `/control/pull` -> `410 GONE`); `OfflinePuller` fetched `/control/revocations` and shredded archived `.mrxr`; subsequent MRXR & raw `video/mp4` uploads rejected `403 USER_REVOKED` (`415` under `STUDIO_MRXR_ONLY=1`); Tier 3 `POST /api/auth/google/ingest-token` refused `403`. |
| **S3** | Consent withdrawal while Tier 2 is DOWN (durable retry queue & authenticated drain) | **PASS** | `344.9 ms` | Stopped Tier 2 -> Tier 3 returned `202 queued` with 64-hex `idempotencyKey`; queue snapshot verified **0 leakage** of email, raw Google ID, name, bearer tokens, or any shared/session/drain secrets; restarted Tier 2 -> authenticated `POST /api/studio/revoke/drain` delivered (`claimed=1, delivered=1, remaining=0, deadLetterCount=0`), wiped staged & archived clips; repeat drain idempotent (`claimed=0`). |
| **S4** | Stale PID lock recovery after simulated crash/reboot & startup TTL sweep | **PASS** | `140.9 ms` | Planted stale `.store.lock` (dead PID + pre-boot `createdAt: 1000`) and orphan `.enc.part` with clip aged past `ttlSec + leaseTtlSec`; Tier 2 reclaimed lock cleanly (`pid === process.pid`), shredded orphan & expired clip (`clips/ = []`, `/control/pull` -> `410`), `/healthz = 200`, `audit.openStaged = 0`. |
| **S5** | Zero-egress before `grantUploadConsent()` & instant single-clip revoke (`410 Gone`) | **PASS** | `153.3 ms` | Counting fetch spy confirmed `0` network calls and `bytesSent === 0` through recording, preview, and unconsented `uploadClip()` (`CONSENT_REQUIRED`); after consent & upload, `client.revokeClip()` wiped server ciphertext (`clips/ = []`), transitioned to `verified_nuked`, `/control/lease` returned `null`, `/control/pull` returned `410 GONE`. |
| **S6** | Tampered Ed25519 receipt, cross-clip receipt & replay attack rejection | **PASS** | `333.4 ms` | Bit-flipped Ed25519 sig rejected by Tier 2 `POST /control/ack-delete` (clip preserved on disk) and Tier 1 (`INVALID_SIGNATURE`); cross-clip receipt `R2` on `C1` rejected (`RECEIPT_MISMATCH`); wrong `pullerKeyId` rejected (`RECEIPT_MISMATCH`); padded base64url sig rejected (`INVALID_RECEIPT`); genuine `R1` accepted once, then replayed `R1` rejected (`RECEIPT_REPLAY`). |
| **S7** | Per-account concurrency flood limit & unauthenticated drain refusal | **PASS** | `195.8 ms` | With 2 slow uploads held open for Account A (`MAX_ACTIVE_UPLOADS_PER_SUB = 2`), 3rd upload immediately rejected `429 TOO_MANY_CONCURRENT_UPLOADS` while Account B upload (`201`) and Account A `/revoke` (`200`) still succeeded; Tier 3 `/api/studio/revoke/drain` rejected missing/wrong Bearer (`401`), non-HTTPS proto / untrusted Host / cross-site Origin (`403`), and `GET` (`405`), while valid authenticated `POST` returned `200`. |
| **S8** | Cross-tier wire-contract compatibility audit (6 targeted probes) | **PASS** *(5 mismatches surfaced)* | `1460.0 ms` | Core HMAC/header/receipt parity confirmed (`probe_8_1 = PASS`); 5 exact cross-branch mismatches reproduced live and cataloged below. |

---

## 3. Discovered Wire & Behavioral Mismatches + Exact Minimal Remediation List

Every item below was reproduced live against unmodified read-only copies of `186777d`, `e74911e`, and `b2d34cf` in `S8`.

| # | Probe | Tiers Involved | Severity | Observed Live Behavior | Minimal Remediation Before Unified Merge |
|---|---|---|---|---|---|
| **M1** | `probe_8_3` | Tier 1 (`186777d`) <-> Tier 2 (`e74911e`) | **Medium (UX rejection)** | `e74911e:tools/studio_ingest/mrxr.mjs` (V5 hardening) added 3 central-face `bg_ref` exclusion checks (`bg_periocular_bleed`, `bg_oral_bleed`, `bg_nasal_bleed`). `186777d:mrxr_web_client.mjs::evaluateRoiHygiene` does not check those 3 bands: a clip with `bg_ref` at `[16384, 25559, 6554, 3277]` passes Tier 1 local validation & encodes, then fails live `POST /ingest` with **`HTTP 415`**. | Port the 3 `bg_ref` exclusion box checks from `tools/studio_ingest/mrxr.mjs` (lines 768–778) into `experiments/mrxr_browser_client/mrxr_web_client.mjs::evaluateRoiHygiene()` (~3 lines; stays well under 20 KB). |
| **M2** | `probe_8_5` | Tier 3 (`b2d34cf`) <-> Tier 2 (`e74911e`) | **Medium (Fail-safe over-deletion)** | User withdraws at `t1` while Tier 2 is down (queued in Redis), then re-consents and uploads a new clip at `t2`. When `POST /api/studio/revoke/drain` fires at `t3 > t2`, Tier 3 signs a fresh 30 s `"studio-revoke"` token with `claims.iat = t3`, and Tier 2 W2a (`server.mjs` line 464) computes `effectiveRevokedAt = Math.max(parsed.revokedAt, claims.iat) = t3`, **retroactively nuking the post-re-consent clip `t2`** (`postReconsentClipSurvivedDelayedDrain = false`). Privacy-conservative (never under-deletes). | Include signed `revokedAt` inside the `"studio-revoke"` HMAC token claims in `webapp/lib/studio_revoke.mjs::issueStudioRevokeToken()` (`sign(secret, "studio-revoke", { sub, revokedAt }, 30)`), and in `tools/studio_ingest/server.mjs` compute `effectiveRevokedAt = Math.max(parsed.revokedAt, claims.revokedAt ?? claims.iat)`. |
| **M3** | `probe_8_6` | Tier 1 (`186777d`) <-> Tier 3 (`b2d34cf`) | **Medium (Missing route + over-revocation)** | (a) `186777d:MrxrBrowserClient.revokeClip()` requires a short-lived `"studio-revoke"` bearer token to revoke a single clip, but Tier 3 (`b2d34cf`) exposes no browser-facing single-clip revoke-token or proxy endpoint (`POST /api/auth/google/revoke-token` -> `404`). (b) `b2d34cf:webapp/lib/feedback.mjs` sets `withdrawn = true` even when dropping ONLY `numericTraceOptIn` while keeping `replayVideoOptIn: true`, triggering an account-wide Studio `/revoke` that nukes active replay clips (`replayClipSurvivedNumericOnlyDrop = false`). | (a) Either add an authenticated `POST /api/studio/revoke-clip` proxy in `webapp/lib/account.mjs` delegating `{ sub, ingestId }` to `enqueueOrDeliverStudioRevocation()` or point browser UI "delete clip" at it. (b) In `feedback.mjs` / `account.mjs`, separate `traceWithdrawn` from `replayWithdrawn` so Studio `/revoke` fires only when `replayVideoOptIn` transitions `true -> false` or both flags are `false`. |
| **M4** | `probe_8_2` | Tier 1 (`186777d`) <-> Tier 2 (`e74911e`) | **Low (Helper API mismatch; live upload unaffected)** | `186777d:sealMrxrEnvelope()` produces a 1-share X25519 envelope (which still decrypts bit-exact via `unwrapDekX25519` + `decryptEnvelopeChunks`), whereas `e74911e` E4 hardening made 2-share `shredShareWrapped` mandatory inside `OfflinePuller.decryptAndVerify()` (`CRYPTO_ERROR: Missing or malformed split-key shredShareWrapped`). Note: live `MrxrBrowserClient.uploadClip()` -> Tier 2 `POST /ingest` is **not affected** because Tier 2 generates the split-key envelope on ingest. | Keep `uploadClip()` -> Tier 2 split-key ingest as the sole production staging wire path, and mark `sealMrxrEnvelope()` in `mrxr_web_client.mjs` as a standalone 1-share direct-primitive helper (or remove/align it with 2-share if client-side pre-encryption is ever adopted). |
| **M5** | `probe_8_4` | Tier 3 (`b2d34cf`) internal | **Low (Test/dev ergonomics; production HTTPS unaffected)** | `b2d34cf:webapp/lib/studio_revoke.mjs::studioRevokeConfig()` honors `options.allowLoopbackHttp`, but `webapp/lib/account.mjs::studioURL()` hardcodes `url.protocol === "https:"`, so `POST /api/auth/google/ingest-token` returns `503` under loopback `http://127.0.0.1:<port>/ingest` while returning `200` with valid Tier-2-compatible tokens under production `https://` `STUDIO_INGEST_URL`. | Pass `options.allowLoopbackHttp` into `studioURL(env, { allowLoopbackHttp })` in `webapp/lib/account.mjs` (~3 lines) so loopback E2E tests can exercise `/api/auth/google/ingest-token` live without HTTPS termination. |

---

## 4. Scope & Hygiene Verification
- Modified/created files strictly under `experiments/mrxr_e2e_privacy_loop/` (`README.md`, `e2e_privacy_loop.test.mjs`, `RESULTS.md`); zero edits to `webapp/`, `tools/studio_ingest/`, or `experiments/mrxr_browser_client/`.
- Zero external npm dependencies; all 15 source files across `186777d`, `e74911e`, and `b2d34cf` staged read-only (`0444`) via `git show` into `$TMPDIR` with SHA-256 verification and deleted cleanly on exit.
