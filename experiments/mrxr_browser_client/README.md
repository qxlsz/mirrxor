# MRXR v1 Zero-Dependency Browser ROI-Tile Client Prototype — Preregistration Lock (Phase 1)

**Status:** Phase 1 Preregistration Lock — committed and pushed **before** writing any JavaScript implementation.  
**Base Commit:** `origin/qxlsz/sprint-mrxr-studio-ingest` (`c420fb3`)  
**Branch:** `qxlsz/sprint-mrxr-browser-client`  
**Scope Boundary:** Strictly isolated to `experiments/mrxr_browser_client/`. **Zero edits** to `webapp/` or `tools/studio_ingest/` (`git diff c420fb3 -- tools/studio_ingest webapp` MUST remain empty). **Zero third-party dependencies.**

---

## 1. Mission & Privacy-First End-to-End Loop

This prototype completes the browser half of the consented `mirrxor.com` replay-capture loop against unmodified `tools/studio_ingest/server.mjs` (`c420fb3`):

1. **ROI-Tile-Only Local Capture:** Packs strictly the four canonical 8-bit 4:4:4 RGB ROI tiles (`forehead`, `left_cheek`, `right_cheek`, `bg_ref`) into a lossless `MRXR v1` container (`application/vnd.mirrxor.roi+deflate`) — **never** full recognizable faces, periocular/oral/nasal regions, EXIF/XMP/MP4/container metadata, or epoch timestamps.
2. **Pure Web-Standard APIs Only:** Uses only browser-standard APIs (`CompressionStream('deflate-raw')`, `DecompressionStream('deflate-raw')`, `globalThis.crypto.subtle` for `X25519`, `HKDF`, `AES-GCM`, `Ed25519`, `SHA-256`, `globalThis.crypto.getRandomValues`, `fetch`, `TextEncoder`/`TextDecoder`, `DataView`, `Uint8Array`). Runs identically in modern Chrome/Safari/Firefox and Node 22+ with **zero `node:*` imports** in `mrxr_web_client.mjs`.
3. **Explicit Consent-First State Machine:** Enforces zero network egress prior to explicit user preview and `grantUploadConsent()` opt-in.
4. **End-to-End Crypto & Crypto-Shred Verification:** Supports client-side WebCrypto `X25519 + HKDF-SHA256 + AES-256-GCM` envelope sealing (wire-compatible with `tools/studio_ingest/ephemeral_store.mjs` `OfflinePuller`), uploads consented `MRXR v1` clips to unmodified `tools/studio_ingest/server.mjs` over TLS (or explicit loopback HTTP for local testing only), and verifies either the signed `Ed25519` pull-ack crypto-shred receipt locally via WebCrypto OR an immediate user-triggered `POST /revoke` confirmation.

---

## 2. File Layout (`experiments/mrxr_browser_client/`)

| File | Responsibility |
|---|---|
| `experiments/mrxr_browser_client/README.md` | Phase 1 preregistered architecture, state machine, wire/crypto contract, and G1–G6 acceptance gates (locked prior to JS code). |
| `experiments/mrxr_browser_client/mrxr_web_client.mjs` | Self-contained pure-browser ESM module (`< 20 KB`, **zero `node:*` imports**): ROI hygiene gate, lossless `MRXR v1` Web Streams encoder/decoder, WebCrypto capability guard, WebCrypto `X25519 + HKDF-SHA256 + AES-256-GCM` envelope sealer, WebCrypto `Ed25519` receipt verifier, and `MrxrBrowserClient` consent state machine. |
| `experiments/mrxr_browser_client/mrxr_web_client.test.mjs` | Single-threaded loopback E2E and adversarial test suite verifying gates G1–G6 live against unmodified `tools/studio_ingest/server.mjs` and `OfflinePuller`. |
| `experiments/mrxr_browser_client/RESULTS.md` | Phase 2 measured results: exact test counts, payload sizes, SNR loss, latency, and peak RSS (`/usr/bin/time -l`). |

---

## 3. Wire, Codec & Cryptographic Compatibility Lock (`c420fb3`)

### 3.1 `MRXR v1` Binary Container (`application/vnd.mirrxor.roi+deflate`)
Matches `tools/studio_ingest/mrxr.mjs` bit-for-bit:
- **24-byte Header:** `"MRXR"` magic (`4 B`), `version = 1` (`1 B`), `profile` (`1` = Profile A `64x32 + 32x32 + 32x32 + 32x16` = `4608 px`, `13824 B/frame`; `2` = Profile B `32x16 + 24x24 + 24x24 + 16x16` = `1920 px`, `5760 B/frame`), `flags` (bit 0 `FLAG_SRGB = 1`, reserved bits `0xF0 === 0`), `keyframeInterval` (`1..60`), `frameCount` (`1..1800`, u32le), `nominalFpsMilli` (`15000..60000`, u32le), `chunkCount = ceil(frameCount / keyframeInterval)` (`1..30`, u32le), IEEE 802.3 `headerCrc32` over bytes `0..19` (u32le).
- **Chunk Stream:** Each chunk starts with a 16-byte header (`chunkIndex` u32le, `framesInChunk` u16le, `reserved = 0` u16le, `compressedBytes` u32le, `uncompressedCrc32` u32le), followed by raw deflate (`CompressionStream('deflate-raw')`) over `[framesInChunk * 48 B telemetry][keyframe RGB planar tiles][framesInChunk - 1 ZigZag modulo-256 temporal deltas]`.
- **48-byte Per-Frame Telemetry:** `ptsUs` (u32le, frame 0 = 0, strictly monotonic `<= 120_000_000`), `roiRectsNorm[4][4]` (16 × u16le), `skinFracMilli[3]` (3 × u16le, `0..1000`), `clipFracMilli` (u16le, `0..1000`), `motionPxDeci` (u16le), `aeStepFlag` (u8, `0|1`), `awbStepFlag` (u8, `0|1`).
- **ROI De-Identification Hygiene Gate (C8a/C8b):** Enforced at frame capture AND encode:
  - Forehead strictly above periocular band (`y + h <= 0.38`).
  - Cheeks strictly below periocular band (`y >= 0.46`), above mouth band (`y + h <= 0.68`), and lateral to nasal bridge (`left_cheek.x + w <= 0.48`, `right_cheek.x >= 0.52`).
  - `bg_ref` non-overlapping with facial ROIs.
- **Hard Ceiling:** `MAX_MRXR_BYTES = 16 MiB`; bounded decompression rejects decompression bombs fail-closed.

### 3.2 Pure WebCrypto Envelope Sealing (`sealMrxrEnvelope`)
Matches `tools/studio_ingest/ephemeral_store.mjs` (`wrapDekX25519` + `encryptEnvelopeChunks`) so browser-sealed envelopes decrypt bit-for-bit in `OfflinePuller.decryptAndVerify`:
- Fresh 32-byte random `dek` + ephemeral WebCrypto `X25519` keypair (`ephemPriv`, `ephemPub`).
- `shared = X25519(ephemPriv, pullerX25519Pub)` — rejects all-zero shared secret / low-order public keys fail-closed.
- `kek = HKDF-SHA256(shared, salt = ephemPub || pullerX25519Pub, info = "mirrxor/v2/dek-wrap|" + ingestId, 32)`.
- `wrappedDek = AES-256-GCM(kek, 12B random nonce, aad = "mirrxor/v2/dek|" + ingestId, dek)`.
- Canonical JSON key envelope (`v: 2`, `alg: "X25519-HKDF-SHA256-AES-256-GCM"`, `ingestId`, `ephemPubHex`, `nonceHex`, `wrappedDekHex`).
- Chunked 64 KiB `AES-256-GCM` ciphertext: `[u32le chunkLen][12B random nonce][ct || 16B tag]` with AAD `"mirrxor/v2/stage|" + ingestId + "|" + chunkIndex`, terminated by EOF sentinel `[u32le 0][12B random nonce][16B tag]` with AAD `"mirrxor/v2/eof|" + ingestId + "|" + chunkIndex`.

### 3.3 Studio Ingest & Revoke Wire Contract (Unmodified `tools/studio_ingest/server.mjs`)
- **Transport Guard:** Client refuses non-HTTPS `ingestUrl` by default (`INSECURE_TRANSPORT`). Plain HTTP is permitted **only** when `allowLoopbackHttp: true` is explicitly passed AND the host is strictly loopback (`127.0.0.1`, `[::1]`, `localhost`) for local E2E testing behind Tailscale Serve/Funnel.
- **Upload (`POST /ingest`):**
  - Headers: `Authorization: Bearer <studio token>`, `Content-Type: application/vnd.mirrxor.roi+deflate` (plus `Origin` when configured in non-browser harnesses).
  - Body: `MRXR v1` binary bytes (`<= 16 MiB`). Server validates in RAM (never writing plaintext to disk), encrypts with split-key `X25519 + HKDF-SHA256 + AES-256-GCM` into `0600` `.enc` + `.key`, and responds `201 { ok: true, ingestId, sha256, ciphertextSha256, state: "STAGED", expiresAt }`.
  - Client verifies `response.sha256 === localPlaintextSha256` before accepting upload completion, then zeroes in-memory plaintext buffers.
- **Instant Revoke (`POST /revoke`):**
  - Headers: `Authorization: Bearer <studio-revoke token>`, `Content-Type: application/json`.
  - Body: `{"revokedAt":<unix_sec>,"ingestId":"<32-hex>"}`.
  - Expects `200 { ok: true, nukedCount, nukedIngestIds }` including the clip's `ingestId`.

### 3.4 Signed `Ed25519` Pull-Ack Receipt Verification (WebCrypto)
Matches `ephemeral_store.mjs` `v: 2` pull-ack schema:
- Required fields: `v === 2`, 32-hex `ingestId`, 32-hex `leaseId`, 64-hex `ciphertextSha256`, 64-hex `plaintextSha256`, safe integer `ackedAt`, ASCII `pullerKeyId`, strict canonical unpadded base64url 64-byte `sig`.
- Canonical signed message: `"mirrxor/v2/pull-ack|" + ingestId + "|" + leaseId + "|" + ciphertextSha256 + "|" + plaintextSha256 + "|" + ackedAt + "|" + pullerKeyId`.
- Fail-closed checks:
  - Rejects non-canonical / small-order `Ed25519` public keys (`8 * A == identity`) and non-canonical `S >= L` signatures.
  - Verifies signature via `globalThis.crypto.subtle.verify('Ed25519', ...)`.
  - Binds `ingestId`, `plaintextSha256`, `ciphertextSha256`, and `pullerKeyId` to the uploaded clip.
  - Rejects replayed receipts via `receiptHash = SHA-256(canonicalMessage + "|" + sig)` tracking and single-use terminal state transition.

---

## 4. Explicit Consent-First State Machine

```text
idle
  │ startLocalRecording({ profile, nominalFpsMilli, maxFrames })
  ▼
recording_local_only        [Memory-only ROI ring buffer; ZERO network calls]
  │ pushRoiFrame(...)       [ROI hygiene gate enforced on every frame]
  │ stopAndBuildPreview()
  ▼
consent_preview             [Exact byte counts, tile dims, fullFaceSent=false, bytesSent=0]
  │ grantUploadConsent({ confirmed: true })
  │ uploadClip(...)         [Fails closed if consent not granted or capabilities missing]
  ▼
uploaded_ephemeral          [Plaintext zeroed locally; holds ingestId + hashes only]
  │ verifyNukeReceipt(...)  ──► verified_nuked (mode: "pull_ack", Ed25519 verified)
  │ revokeClip(...)         ──► verified_nuked (mode: "user_revoked", POST /revoke confirmed)
```

Additional transitions:
- `discardLocal()` from `recording_local_only` or `consent_preview` zeroes all in-memory buffers and returns to `idle` with **zero** network activity.
- `revokeClip()` from `recording_local_only` or `consent_preview` zeroes local buffers and returns to `idle` with **zero** network activity.

---

## 5. Preregistered E2E Acceptance Gates (G1–G6)

All six gates MUST pass in single-threaded execution (`OMP_NUM_THREADS=1`, `node --test --test-concurrency=1`, peak RSS `< 180 MiB`) live over loopback HTTP against unmodified `tools/studio_ingest/server.mjs`:

| Gate | Requirement | Verification Method |
|---|---|---|
| **G1** | **Lossless 0.00 dB roundtrip** | Browser client packs synthetic 4:4:4 RGB ROI tiles (Profile A & Profile B) -> uploads to unmodified `server.mjs` -> `OfflinePuller` leases, pulls, decrypts, and decodes -> bit-exact RGB match (`maxAbsErr === 0`, `0.00 dB` SNR loss) against original tiles. |
| **G2** | **Zero plaintext on wire / disk** | (a) Client-side WebCrypto `X25519 + HKDF-SHA256 + AES-256-GCM` sealed envelope fails plaintext magic checks (`MRXR`, `ftyp`, `moov`, `Exif`, `JFIF`, `\x89PNG`, raw pixel runs) and decrypts bit-exact in `OfflinePuller`; (b) live loopback `POST /ingest` body contains zero raw media/EXIF/metadata tokens, refuses non-loopback cleartext HTTP, and disk store holds ciphertext only (`MRXR` absent from `.enc`, `.key`, `state.json`); (c) zero residual files remain in staging `clips/` after signed pull-ack OR revoke. |
| **G3** | **Receipt authenticity** | Valid `Ed25519` pull-ack passes local WebCrypto verification and transitions client to `verified_nuked`; tampered signature, wrong `ingestId`, wrong `plaintextSha256`/`ciphertextSha256`, wrong `pullerKeyId`, non-canonical base64url, small-order key, or replayed receipt all fail closed. |
| **G4** | **Consent & instant revoke** | Zero bytes leave client during recording, preview, or unconsented `uploadClip()` attempt before explicit `grantUploadConsent()`; `revokeClip()` calls `POST /revoke`, deletes server ciphertext immediately, transitions client to `verified_nuked`, and causes subsequent studio `POST /control/lease` (`null`) and `GET /control/pull/:id` (`410 Gone`) to fail closed. |
| **G5** | **Strict browser-only purity** | Static inspection of `experiments/mrxr_browser_client/mrxr_web_client.mjs` confirms **zero `node:*` imports** (and zero Node-only globals/imports) and total file size **`< 20 KB` (`< 20,480` bytes)**. |
| **G6** | **Cross-browser fallback check** | Simulated older browser environments missing `CompressionStream`, `DecompressionStream`, or WebCrypto `X25519`/`Ed25519` fail closed with typed `MrxrClientError('UNSUPPORTED_BROWSER', ...)` and **zero** silent downgrade to plaintext or unencrypted upload. |

---

## 6. Resource & Hygiene Rules

- Single-threaded execution only: `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`, peak RSS `< 180 MiB`.
- External scratch/cache directories ONLY under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`; `$TMPDIR` cleaned completely on exit.
- Unmodified upstream check: `git diff c420fb3 -- tools/studio_ingest webapp` MUST be empty.
