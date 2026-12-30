# MirrXor Studio ingest

Run from the repository root with Node 22+ on a Mac or Linux host. No npm install is needed for the receiver. It uses the shared signing and validation modules under `webapp/lib`. Only the receiver needs access to the staging volume.

## Configure the app

Register a Google web OAuth client with redirect URI `https://mirrxor.com/api/auth/google/callback`. Configure the tester list in Google when restricting access to invited testers. In Vercel set these server variables.

- `PUBLIC_ORIGIN=https://mirrxor.com` without a trailing slash
- `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`
- `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` with Redis scripting access (or existing `KV_REST_API_URL` and `KV_REST_API_TOKEN`)
- Optional independent `SESSION_SECRET` from a secret manager. Without it, session signing derives its key from the Google secret.
- For uploads set `STUDIO_INGEST_SHARED_SECRET` to an independent random secret (32 random bytes encoded as hex) and `STUDIO_INGEST_URL` to the exact HTTPS URL ending in `/ingest` from the setup below. Without both, upload token issuance is disabled.

The default `connect-src 'self'` in `webapp/vercel.json` blocks direct uploads even when the URL environment variable is set. For this Studio Mac, first confirm the hostname in Serve or Funnel status, then set this Vercel variable.

```sh
STUDIO_INGEST_URL=https://rajs-mac-m5-ultra.tail14aa28.ts.net/ingest
```

Replace only the `connect-src` directive in the existing CSP with the following line and redeploy. Keep every other directive intact. Never allow a wildcard tailnet domain.

```text
connect-src 'self' https://rajs-mac-m5-ultra.tail14aa28.ts.net;
```

Use the same public web origin on Studio for CORS. Test from the actual browser and network before inviting users.

## Start locally

Inject the identical `STUDIO_INGEST_SHARED_SECRET` into the receiver environment from a secret manager. Use an encrypted, local, non-synced volume supporting POSIX permissions and hard links. The staging root must exist outside all Git worktrees and be owned by the receiver user.

```sh
export PUBLIC_ORIGIN=https://mirrxor.com
export STUDIO_INGEST_DIR=/Volumes/Private/MirrXorStaging
mkdir -m 700 "$STUDIO_INGEST_DIR"
node tools/studio_ingest/server.mjs
```

In another terminal check `curl -fsS http://127.0.0.1:8787/healthz`. Expect only `{"ok":true}`. Leave the receiver on loopback. Check existing Tailscale handlers before changing port 443. Choose one of the following modes at a time.

### Private MacBook or iPhone

Sign into the same tailnet on Studio and your client. Enable HTTPS and restrict tailnet access to the intended devices. Run on Studio and follow any enablement prompt from [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve).

```sh
tailscale serve --bg --https=443 http://127.0.0.1:8787
tailscale serve status
```

Append `/ingest` to the printed HTTPS origin. Keep Tailscale connected on the client while away. To disable this mapping run `tailscale serve --https=443 http://127.0.0.1:8787 off`.

### External Google testers

Disable the private mapping first. Enable [Tailscale Funnel](https://tailscale.com/docs/reference/tailscale-cli/funnel) for this node and follow the CLI authorization prompt.

```sh
tailscale funnel --bg --https=443 http://127.0.0.1:8787
tailscale funnel status
```

Append `/ingest` to the printed HTTPS origin. Funnel makes the HTTP service publicly reachable. Testers use Google sign-in on the web app and need no tailnet membership. Studio checks the signed bearer on every upload. Disable public access with `tailscale funnel --https=443 http://127.0.0.1:8787 off`.

## Dashboard integration

The dashboard loads `/account.mjs` and hides account controls when Google is unconfigured, including in the local relay simulator. The shared API router dispatches `/api/feedback/consent`, `/api/feedback/report` and `/api/feedback/guidance` to the existing consent, submit and history handlers. A signed HttpOnly cookie lasts one day. Google identity comes from [UserInfo](https://developers.google.com/identity/openid-connect/openid-connect) using the server-exchanged access token. The session holds an opaque subject hash, name and email. Signing provides integrity only.

In **04 · Account & feedback**, enable local summary retention in this tab before starting the camera. Stop keeps the last estimate, a Watch reading within two seconds if available, sample count, duration and fraction of seconds with estimates from the last 30 minutes. Review the summary and send it explicitly within 30 minutes. Numeric and replay upload permissions are separate account settings. Starting a new camera session, discarding, revoking or leaving clears the draft. Synthetic demo readings are excluded. The dashboard never records video. Choose an existing clip and explicitly upload it before sending the summary to include its receipt. Sign out clears the cookie.

```js
import { submitFeedback, history, uploadToStudio } from "/account.mjs";

// In a user-initiated upload handler after both consents
const { ingestId } = await uploadToStudio(recordedBlob);
await submitFeedback({
  estimatedBpm: 72, wearableBpm: 75, source: "watch",
  trace: { durationSec: 30, samples: 120, coverage: 0.9 },
  note: "Reading drifted after walking", studioIngestId: ingestId
});
const { records, summary, guidance } = await history();
```

- Numeric-only reports omit the upload and receipt. Only estimated BPM (20–300) and source (1–40 characters) are required. Optional wearable BPM has the same range. Notes allow 280 characters. Exclude identifying details. Optional trace accepts only duration (0–86400 seconds, positive), samples (1–1000000) and coverage (0–1). The receipt is a client-provided reference, never proof of upload.
- Redis stores consent under `mx:user:<id>` and the latest 50 reports under `mx:fb:<id>`. History returns the paired fraction and mean absolute BPM error on paired rows. An authorized model operator can append plain text via `LPUSH mx:guidance:<id> "Check lighting"` and `LTRIM mx:guidance:<id> 0 9` while consent is active. Render notes as text. History reads ten notes of up to 500 characters each.
- Studio accepts raw MP4, WebM or QuickTime bodies up to 100 MiB, or numeric `application/json` serialized with `JSON.stringify` up to 1024 bytes. Use a matching Blob MIME type. No multipart. The upload helper obtains a 600-second bearer and sends it only to Studio. Finish before expiry. Success returns `{ok, ingestId, sha256}`. The receiver allows six authorized attempts per subject per 60-second window in memory, with at most 32 simultaneous connections.

## Retention and security checklist

- **Zero cloud retention for replay files in this application.** The browser sends replay bytes directly to Studio over HTTPS. Vercel and Upstash have no video upload or storage route. This guarantee excludes provider traffic metadata and any backups configured by the operator. The web feedback route accepts only the bounded JSON schema (1024 bytes). Google state and verifier expire after 600 seconds or first use.
- Turning numeric consent off deletes Redis history and guidance. Setting both flags false also deletes the consent key. Already issued offline upload tokens can remain usable for up to ten minutes. Rotate the shared secret at both ends for emergency invalidation. Revoking cloud consent does not remove existing local files. Provide a deletion contact and remove the corresponding subject directory on request.
- Enforce disk quotas and a local deletion schedule. Inspect stale `.part` files after outages. Stage directories are 0700 and files 0600. Treat every file as untrusted, even when its MIME type is allowed. Keep staging out of backups, web roots and automatic media processing.
- Disable request body, header and query logging across proxies and monitoring, including OAuth callback queries. Keep secrets out of client bundles and shell history. Review provider retention settings and restrict Redis operator access.
- Verify `/healthz`, missing bearer rejection (401), and a consenting test upload before sharing. Keep system clocks synchronized.

## Offline checks

After installing webapp dependencies and building the existing QR module, run from `webapp` with a Node version supporting test isolation flags.

```sh
OMP_NUM_THREADS=1 UV_THREADPOOL_SIZE=1 node --single-threaded --max-old-space-size=200 --test --test-isolation=none --test-concurrency=1
```

---

## Preregistered MRXR v1 Ephemeral Auto-Nuke Architecture & Threat-Model Lock (Phase 1)

**Status:** Locked prior to Phase 2 JS implementation on branch `qxlsz/sprint-mrxr-studio-ingest` (based on `origin/main` @ `19f8449`, carrying forward every `MRXR_AUDIT_GATE=1` defense verified in `origin/qxlsz/sprint-mrxr-hardening` @ `b44dae3`).  
**Scope Boundary:** Strictly isolated to `tools/studio_ingest/` with **zero third-party npm packages** (Node.js built-ins `node:crypto`, `node:zlib`, `node:fs`, `node:http`, `node:net`, `node:path`, `node:child_process`, `node:test` only). No edits to `webapp/`, `mac_app/`, `bench/`, or `watch_reference/`.

### 1. File Layout (`tools/studio_ingest/`)

| File | Responsibility |
|---|---|
| `tools/studio_ingest/README.md` | Operator runbook, preregistered architecture lock, API contract, bind-address rules, and acceptance gates. |
| `tools/studio_ingest/mrxr.mjs` | Zero-dependency hardened `MRXR v1` (`application/vnd.mirrxor.roi+deflate`) lossless 4:4:4 ROI-tile encoder, decoder, validator, and ROI hygiene gate ported directly from `b44dae3` (`experiments/mrxr_codec/mrxr.mjs`). |
| `tools/studio_ingest/ephemeral_store.mjs` | Hardened zero-dependency Node.js ephemeral auto-nuke staging store (`EphemeralStagingStore`), offline puller (`OfflinePuller`), split-key `X25519 + HKDF-SHA256 + AES-256-GCM` envelope crypto, strict `Ed25519` receipt & control-plane request verifier, single-writer lock, macOS `noowners` guard, TTL sweeper, revocation propagation, and keyed zero-PII hash-chained `audit.ndjson` verifier. |
| `tools/studio_ingest/server.mjs` | Dual-listener Studio ingest receiver preserving 100% of existing `receiver(env)` routes (`GET /healthz`, `POST /ingest` for `application/json`, `video/mp4`, `video/webm`, `video/quicktime`) while adding opt-in `MRXR v1` encrypted staging (`POST /ingest` with `application/vnd.mirrxor.roi+deflate`), `POST /revoke`, and an isolated `controlServer(store, env)` / `createStudioIngest(env)` control plane with strict bind-address enforcement. |
| `tools/studio_ingest/test_studio_ingest_mrxr.mjs` | Single-threaded unit, HTTP loopback dual-listener integration, and adversarial security test suite covering `mrxr.mjs` parity (`b44dae3`), `ephemeral_store.mjs` hardening, `server.mjs` isolation, and zero regressions to legacy `server.mjs` routes. |

### 2. Threat Model & Carried-Forward `b44dae3` Security Invariants

1. **Zero-Knowledge Staging & Split-Key Crypto-Shredding (K5b):**
   - Plaintext `MRXR v1` bytes (hard cap `16 MiB`) are validated strictly in RAM and NEVER written to disk in the staging store.
   - Per-clip 2-of-2 split-key DEK derivation: fresh random 32-byte `pullerShare` and 32-byte `shredShare` derive `DEK = HKDF-SHA256(pullerShare || shredShare, salt="", info="mirrxor/v2/split-dek|" + ingestId, 32)`.
   - `pullerShare` is wrapped to the offline puller's X25519 public key via ephemeral X25519 ECDH + `HKDF-SHA256(shared, ephemPub || pullerPub, "mirrxor/v2/dek-wrap|" + ingestId, 32)` + `AES-256-GCM` (12-byte random IV, AAD `"mirrxor/v2/dek|" + ingestId`) into `<ingestId>.key` (`0600`).
   - `shredShare` is sealed with `AES-256-GCM` under `HKDF-SHA256(auditSalt, "", "mirrxor/v2/shred-share", 32)` inside HMAC-authenticated `state.json` (never stored in `clips/`). When `state.json` is atomically replaced on nuke, the replaced `state.json` inode is zero-overwritten and unlinked before the directory sync. During `pullClip`, `shredShare` is re-wrapped to the puller's X25519 public key (`<ingestId>|shred`) and zeroed; `OfflinePuller` requires both shares fail-closed.
   - Plaintext `MRXR` bytes are encrypted in 64 KiB chunks with `AES-256-GCM` (unique 12-byte random IV per chunk, AAD `"mirrxor/v2/stage|" + ingestId + "|" + chunkIndex`) plus an authenticated EOF sentinel (`chunkLen = 0`, AAD `"mirrxor/v2/eof|" + ingestId + "|" + chunkIndex`) into `<ingestId>.enc` (`0600`).
   - All transient key material (`pullerShare`, `shredShare`, `dek`, ephemeral X25519 secret, and DER import/export buffers) is zeroed in `finally` blocks (`buf.fill(0)`).
   - **Honest erasure & snapshot boundary (K5b / S6a):** Overwriting `.enc`, `.key`, and replaced `state.json` inodes clears unallocated blocks on non-snapshot APFS/HFS+ images, but overwriting alone cannot reach APFS snapshots, Time Machine backups, clones, or SSD wear-leveled flash pages. Production deployments MUST use an encrypted ownership-enabled volume excluded from Time Machine (`tmutil addexclusion`, enforceable at startup via `STUDIO_MRXR_REQUIRE_TM_EXCLUSION=1`), and should consider one-time puller key pairs for cryptographic erasure across snapshots.
2. **Strict Codec & Decompression Guards (C1, C4, C8a, C8b, V5):**
   - Exact `zlib.inflateRawSync(input, { maxOutputLength: expectedLen, info: true })` verifying `engine.bytesWritten === input.byteLength` (blocks C4 trailing-byte smuggling) and bounded Web Stream decompression (`DECOMPRESSION_BOMB` on 256 MiB bombs with `< 32 MiB` RSS delta).
   - Strict magic (`"MRXR"`), version (`1`), profile (`1` or `2`), sRGB flag (`bit 0 = 1`), zero reserved flag bits (`0xF0 === 0`), keyframe interval (`1..60`), frame count (`1..1800`), FPS (`15000..60000`), chunk count (`ceil(frameCount/keyframeInterval)`), header & chunk CRC-32, monotonic `ptsUs <= 120_000_000`, and normalized ROI hygiene geometry checks (`forehead`, `left_cheek`, `right_cheek`, `bg_ref` non-overlap and periocular/oral/nasal exclusion across ALL four tiles including `bg_ref`) enforced on encode, validate, and decode.
3. **Key Validation & Signed Pull-Ack Anti-Replay (K4a, K4b, K4c):**
   - Startup and verification reject invalid/low-order X25519 public keys (all-zero shared secret) and non-canonical or small-order Ed25519 public keys (`8 * A == identity`).
   - Pull-ack receipts (`v: 2`) bind `(ingestId, leaseId, ciphertextSha256, plaintextSha256, ackedAt, pullerKeyId)` under `"mirrxor/v2/pull-ack|..."`, enforce strict ASCII/integer typing, strict canonical unpadded base64url signatures, canonical Ed25519 `S < L`, constant-time digest checks, durable `NUKING` intent before unlink, and idempotent post-nuke retry (`200`) vs. conflicting/revoked `410 Gone`.
   - Control-plane HTTP endpoints additionally require Ed25519-signed request headers (`x-mrxr-key-id`, `x-mrxr-ts`, `x-mrxr-nonce`, `x-mrxr-sig`) with `±60 s` timestamp skew bound and anti-replay nonce tracking.
4. **Filesystem Containment, Single-Writer Lock & Volume Isolation (F1b–F3, X1–X4, N1):**
   - Strict canonical ID allowlist `^[0-9a-f]{32}$` on every `ingestId` and `leaseId` across HTTP routes, store methods, `state.json` loads, and `OfflinePuller`.
   - Symlink refusal on `root`, `clips/`, and every file operation via `lstatSync` + `O_NOFOLLOW` + `fstatSync` `(dev, ino)` match.
   - Atomic `0600` writes via randomized `.{16hex}.{name}.part` opened with `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW`, `fsync`, atomic `rename`, and directory `fsync`; exclusive archive writes (`linkSync`, refusing `EEXIST`, F1d); zero-overwrite + `fsync` + `unlink` shredding without following symlinks.
   - Store ownership marker `.mrxr_store` rejecting pre-existing non-empty `clips/` (F2d); startup orphan sweep restricted solely to store-owned regular files matching `^(?:\.[0-9a-f]{16}\.)?[0-9a-f]{32}\.(?:enc|key)(?:\.part)?$`.
   - Exclusive single-writer lock on `<root>/.store.lock` (in-process registry + `O_CREAT | O_EXCL | O_NOFOLLOW` PID/nonce lockfile rejecting concurrent writers with `409 STORE_LOCKED`).
   - macOS `noowners` (`MNT_IGNORE_OWNERSHIP`) detection via `/sbin/mount`: refuses startup by default (`allowIgnoredOwnership: false`) with explicit `ConfigError` unless opted in for isolated single-user test volumes.
5. **Authenticated State, Time Bounds, Quotas, Revocation & Zero-PII Audit Log (K2a/b, L1/L2, R1–R4, T2–T4, Q1–Q2):**
   - Mandatory `auditSalt` (`>= 16` bytes) keying `stateMac` (HMAC-SHA256 over canonical `state.json`), per-line `lineMac` in `audit.ndjson`, salted `ingestRef`/`subRef`, and `shredShare` sealing. Rejects duplicate JSON keys.
   - Finite TTL bounds (`0 < ttlSec <= 259200` / 72 h hard cap; `0 < leaseTtlSec <= 3600`), monotonic `lastClockSeen` (fail-closed full nuke on `> 5 s` clock rollback), tighter TTL applied immediately on restart, startup sweep + `60 s` periodic sweeper, and per-clip `OSError` isolation (`deleteFailures`).
   - Free-disk check (`statfsSync`), total bytes/clip caps, and per-subject clip quota (`507 Insufficient Storage`), plus FIFO rotation of failing leases (`leaseAttempts`, `lastLeasedAt`).
   - Mandatory finite `revokedAt`, ownership check on single-clip revoke, salted `subRef`-only `pending_archive_revocations.json` written BEFORE `state.json`, mid-upload revocation re-check prior to commit, startup replay of saved revocations & `NUKING` records, and `410 Gone` archive rollback on `OfflinePuller`.
6. **Dual-Listener, Concurrency & Bind-Address Isolation:**
   - **Public Ingest Listener** (`127.0.0.1:8787` default; only loopback `127.0.0.1`/`::1`/`localhost` or Tailscale CGNAT `100.64.0.0/10` / `fd7a:115c:a1e0::/48` allowed — NEVER `0.0.0.0` or `::`): serves ONLY `GET /healthz` (503 `STORE_UNHEALTHY` on overdue clips or deletion failures), `POST /ingest`, and `OPTIONS`/`POST /revoke`. Enforces at most `2` concurrent uploads per account, `4` concurrent in-flight MRXR uploads (`<= 64 MiB` total RAM), `16` total concurrent uploads (reserving `16` of `32` connections for `/revoke` and `/healthz`), `60 s` MRXR upload timeout, and consent revocation across ALL upload formats (MRXR, raw video, JSON). Returns `404` for all `/control/*` routes.
   - **Private Control-Plane Listener** (`controlServer`): defaults to a `0600` Unix domain socket (`<STUDIO_INGEST_DIR>/control.sock`, refusing to unlink non-socket files) when neither `STUDIO_CONTROL_HOST` nor `STUDIO_CONTROL_PORT` is explicitly set; otherwise loopback/Tailscale-only TCP. Serves ONLY Ed25519-authenticated `/control/*` endpoints and releases `.store.lock` + socket cleanly on `SIGTERM`/`SIGINT`.
   - **End-to-End Withdrawal Propagation:** `OfflinePuller` persists an atomic `0600` `archive_index.json` (`ingestId -> { subRef, archivedAt, plaintextSha256 }`) before writing archived clips, applies all pending deletion orders on every cycle (`applyRevocations`), and recovers idempotently when a receipt is lost. `webapp/lib/studio_revoke.mjs` provides the signed `studio-revoke` token issuer and retry client; live Vercel `POST /api/feedback/consent` UI/Redis retry wiring remains a pre-production prerequisite before enabling `STUDIO_MRXR_*`.

### 3. API Contract

#### Public Ingest Listener (`receiver`)
- `GET /healthz` -> `200 { "ok": true }` (unchanged).
- `POST /ingest` (`Authorization: Bearer <studio token>`, max TTL `600 s`):
  - Legacy `application/json` (<= 1 KiB, `numericTraceOptIn: true`) and `video/mp4`, `video/webm`, `video/quicktime` (<= 100 MiB, `replayVideoOptIn: true`) preserved unchanged when MRXR-only mode is off.
  - Opt-in `application/vnd.mirrxor.roi+deflate` (<= 16 MiB, `replayVideoOptIn: true`, requires MRXR store configured): validates full `MRXR v1` container in memory, encrypts with per-clip split-key `X25519 + HKDF-SHA256 + AES-256-GCM`, writes `.enc` + `.key` (`0600`) with zero plaintext persistence, returns `201 { ok: true, ingestId, sha256, ciphertextSha256, state: "STAGED", expiresAt }`. Returns `403` if revoked, `413` if `> 16 MiB`, `415` if invalid `MRXR v1` / zip-bomb / trailing bytes / ROI hygiene failure, `507` if staging quota or free disk exceeded.
- `POST /revoke` (`Authorization: Bearer <studio-revoke token>`, max TTL `30 s`, `sub` from verified claims):
  - Canonical JSON body (`<= 1024` bytes, no duplicate keys): `{ "revokedAt": <finite unix sec>, "ingestId"?: "<32-hex>" }`.
  - Records revocation order (`subRef`-only), nukes matching `STAGED`/`LEASED` clips immediately, blocks `iat <= revokedAt` uploads, returns `200 { ok: true, nukedCount, nukedIngestIds }`.

#### Private Control-Plane Listener (`controlServer`, Ed25519 Request Auth Required)
- `GET /control/staged` -> `200 { ok: true, clips: [...] }` (zero-PII metadata).
- `POST /control/lease` (optional `{ "ingestId": "<32-hex>" }`) -> `200 { ok: true, lease: { ... } | null }`.
- `GET /control/pull/:ingestId?leaseId=<32-hex>` -> `200 { ok: true, ingestId, leaseId, meta, keyBase64, encBase64 }` (includes X25519-wrapped `shredShareWrapped`), or `404`/`409`/`410`.
- `POST /control/ack-delete` (signed `v: 2` Ed25519 receipt JSON) -> verifies signature + lease + SHA-256 hashes, crypto-shreds `.key`, `.enc`, and `shredShareSealed`, appends `NUKED` audit entry, returns `200 { ok: true, state: "NUKED", receiptHash, tombstoneChainHash, idempotent }`, or `403`/`410`.
- `GET /control/revocations` -> `200 { ok: true, revocations: [...] }` (salted `subRef` only).
- `POST /control/audit/verify` -> `200 { ok: true, audit: { ... } }`.

#### Opt-In MRXR Environment Variables
- `STUDIO_MRXR_PULLER_X25519_PUB_HEX` (64 hex chars = 32-byte raw X25519 public key)
- `STUDIO_MRXR_PULLER_ED25519_PUB_HEX` (64 hex chars = 32-byte raw Ed25519 public key)
- `STUDIO_MRXR_AUDIT_SALT_HEX` (>= 32 hex chars = >= 16 random bytes)
- Optional: `STUDIO_MRXR_PULLER_KEY_ID` (default `"studio-pull-2026q4"`), `STUDIO_INGEST_TTL_SEC` (default `86400`, max `259200`), `STUDIO_INGEST_LEASE_TTL_SEC` (default `120`, max `3600`), `STUDIO_INGEST_MAX_BYTES` (default `2 GiB`), `STUDIO_INGEST_MAX_CLIPS` (default `200`), `STUDIO_INGEST_MAX_CLIPS_PER_SUB`, `STUDIO_INGEST_HOST` (default `127.0.0.1`), `STUDIO_INGEST_PORT` (default `8787`), `STUDIO_CONTROL_SOCKET` (default `<STUDIO_INGEST_DIR>/control.sock`), `STUDIO_CONTROL_HOST` / `STUDIO_CONTROL_PORT` (optional explicit loopback/Tailscale TCP override), `STUDIO_MRXR_ONLY` (`"0"` or `"1"` strictly; any other non-empty value refuses startup), `STUDIO_MRXR_REQUIRE_TM_EXCLUSION` (`"0"` or `"1"` to enforce `tmutil isexcluded` at startup), `STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP` (`"0"` or `"1"` strictly; `"1"` only for isolated single-user test volumes).

### 4. Security & Parity Acceptance Gates (Phase 2 Ship Criteria)

1. **Codec Parity (`b44dae3`):** `tools/studio_ingest/mrxr.mjs` passes all ported `MRXR_AUDIT_GATE=1` checks (256 MiB C1 zip-bomb on both Node zlib & Web Stream paths `< 32 MiB` RSS delta, C4 trailing-byte rejection on small & 16 MiB payloads, C8a/C8b ROI geometry hygiene in `evaluateRoiHygiene` + `encodeMrxr` + `validateMrxr`, header/chunk/CRC/truncation bounds, round-trip encode↔decode).
2. **Store Adversarial Hardening:** `ephemeral_store.mjs` passes split-key crypto-shredding, zero-plaintext persistence, small-order Ed25519 & low-order X25519 key rejection, canonical base64url & receipt replay/forgery/mismatch rejection, crash-safe idempotent ack & `NUKING`/orphan recovery, TTL cap & clock-rollback nuke, revocation durability (`R1b`, `R2`, `R3a`, `R3b`, `R4`, `X1a`), symlink/traversal/non-empty-clips/single-writer-lock/`noowners` enforcement, authenticated `state.json` tamper rejection, and zero-PII keyed `audit.ndjson` verification.
3. **Dual-Listener & Bind-Address Isolation:** Public listener refuses `/control/*` (`404`); control listener rejects unsigned/forged/stale/replayed requests; bind validator rejects `0.0.0.0`, `::`, and LAN/WAN IPs while permitting loopback and Tailscale CGNAT/IPv6 ranges.
4. **Zero Regressions & Shared-Machine Politeness:** All tests in `tools/studio_ingest/test_studio_ingest_mrxr.mjs` AND existing `webapp/test/google.test.mjs` Studio ingest tests pass single-threaded (`--test-concurrency=1`, `OMP_NUM_THREADS=1`), peak RSS `< 180 MiB`, with zero residual files left in `$TMPDIR` or staging store after ack/revoke/expiry.
5. **Pre-Production Audit Gate:** Before enabling encrypted MRXR clip staging in production, an independent cross-model Claude security audit of `tools/studio_ingest/` MUST review the final implementation.

### 5. Phase 2 Verification Results (Single-Threaded, Zero External Dependencies)

All suites ran serially with `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 UV_THREADPOOL_SIZE=1` and external caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`:

| Suite | Pass / Total | Wall Time | Peak RSS (`/usr/bin/time -l`) | Scope |
|---|---:|---:|---:|---|
| `tools/studio_ingest/test_studio_ingest_mrxr.mjs` | **16 / 16** | `2.29 s` | `112.0 MiB` (`117,473,280 B`) | Codec parity, split-key X25519/AES-256-GCM/Ed25519 store, TTL/revoke/symlink/lock/`noowners`/audit, dual-listener HTTP & 0600 Unix socket, bind-address safety |
| `webapp/test/google.test.mjs` | **6 / 6** | `0.58 s` | `96.1 MiB` (`100,777,984 B`) | Zero regressions to legacy `tools/studio_ingest/server.mjs` routes & quiet logs |
| `b44dae3:experiments/mrxr_codec/test_mrxr_audit.mjs` (`MRXR_AUDIT_GATE=1`, `MRXR_AUDIT_TARGET=tools/studio_ingest`) | **10 / 10** | `1.02 s` | `135.1 MiB` (`141,688,832 B`) | Exact `b44dae3` adversarial codec audit parity (SHA-256 `51d0b757...`) |

**Status:** All 32/32 checks pass with peak RSS `< 136 MiB` (`< 180 MiB` limit) and zero residual files in `$TMPDIR` or staging directories after ack/revoke/expiry. **Pending before production cutover:** independent cross-model Claude security audit of `tools/studio_ingest/`.
