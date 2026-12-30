# MRXR v1 Browser Client Prototype — Phase 2 Verification Results

**Branch:** `qxlsz/sprint-mrxr-browser-client` (based on `origin/qxlsz/sprint-mrxr-studio-ingest` @ `c420fb3`, Phase 1 preregistration lock @ `5531e66`)  
**Runtime:** Node `v26.13.0` (pure Web APIs only inside `mrxr_web_client.mjs`: `CompressionStream('deflate-raw')`, `DecompressionStream('deflate-raw')`, `globalThis.crypto.subtle` `X25519`/`HKDF`/`AES-GCM`/`Ed25519`/`SHA-256`, `fetch`)  
**Execution Mode:** Strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 UV_THREADPOOL_SIZE=1`, `node --test --test-concurrency=1`), external caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`, `$TMPDIR` deleted cleanly on exit.

---

## 1. Summary Scorecard (Gates G1–G6)

| Gate | Requirement | Status | Measured Evidence |
|---|---|---:|---|
| **G1** | Lossless `0.00 dB` roundtrip (live loopback vs. unmodified `tools/studio_ingest/server.mjs`) | **PASS** | Bit-exact RGB match (`maxAbsErr = 0`, `MSE = 0`, `0.00 dB` SNR loss) across Profile A planar RGB, Profile B Canvas RGBA, and 25-frame 3-chunk noisy sensor clips (`419.7 ms` total). |
| **G2** | Zero plaintext on wire / disk & zero residual files | **PASS** | Browser WebCrypto `X25519 + HKDF-SHA256 + AES-256-GCM` envelopes (single-chunk and `> 64 KiB` multi-chunk) fail all plaintext magic checks (`MRXR`, `ftyp`, `moov`, `Exif`, `JFIF`, `\x89PNG`, `BM`) and decrypt bit-exact in Node `OfflinePuller`; non-HTTPS non-loopback rejected (`INSECURE_TRANSPORT`); live `POST /ingest` body has `0` forbidden metadata hits; disk store holds `0600` ciphertext only (no `MRXR` in `.enc`, `.key`, `state.json`); `0` residual files after pull-ack or revoke; `audit.ndjson` passes `POST /control/audit/verify` (`openStaged = 0`). |
| **G3** | Receipt authenticity (`Ed25519` WebCrypto & anti-replay) | **PASS** | Valid `v: 2` `Ed25519` pull-ack verified locally (`verified_nuked`); tampered signature, padded base64url, wrong `ingestId`/`plaintextSha256`/`ciphertextSha256`/`pullerKeyId`, rogue signer, small-order/non-canonical keys, non-canonical `S >= L`, bad field types, and replayed receipts all fail closed (`115.8 ms`). |
| **G4** | Explicit consent gate & instant revoke | **PASS** | `0` network calls and `0` bytes sent during recording, preview, or unconsented `uploadClip()` (`CONSENT_REQUIRED`); full-face ROI rects rejected before buffering (`INVALID_ROI_RECTS`); `revokeClip()` shreds server ciphertext immediately (`clips/ = []`), transitions to `verified_nuked`, and causes subsequent studio lease (`null`) and pull (`410 Gone`) to fail closed (`112.2 ms`). |
| **G5** | Strict browser-only purity & `< 20 KB` cap | **PASS** | `experiments/mrxr_browser_client/mrxr_web_client.mjs` = **`18,229` bytes (`17.80 KiB`)**, **zero `node:*` imports**, zero static `import`/`require`, zero `process.*`, zero `Buffer` (`0.45 ms`). |
| **G6** | Cross-browser fallback check (no silent downgrade) | **PASS** | Simulated environments missing `CompressionStream`, `DecompressionStream`, `deflate-raw`, `crypto.subtle`, `X25519`, or `Ed25519` fail closed with `MrxrClientError('UNSUPPORTED_BROWSER')` and `0` network attempts; bounded decompression rejects bombs with `DECOMPRESSION_BOMB` (`4.32 ms`). |

---

## 2. Measured Payload Sizes, Latency & Peak RSS

### Test Suite Totals (`experiments/mrxr_browser_client/mrxr_web_client.test.mjs`)
- **Tests:** **6 / 6 passed** (`0` failed, `0` skipped)
- **Test Duration:** `874.9 ms` (`0.94 s` wall time, `0.42 s` user, `0.08 s` sys)
- **Peak RSS (`/usr/bin/time -l` `maximum resident set size`):** **`106,315,776` bytes (`101.39 MiB`)** — well below the `< 180 MiB` cap (`peak memory footprint`: `17,140,160` bytes / `16.35 MiB`)
- **Client Bundle Size:** **`18,229` bytes (`17.80 KiB`)** (`< 20 KB` gate)

### Per-Clip E2E Loopback Roundtrip Measurements (Encode -> Upload -> Server Encrypt -> Pull -> Decrypt -> Decode -> Ack -> Local Verify)

| Clip Case | Profile | Frames (Chunks) | Raw RGB Bytes | Compressed `MRXR v1` Bytes | Ratio | Max Abs RGB Error / SNR Loss | End-to-End Latency |
|---|---|---:|---:|---:|---:|---:|---:|
| Synthetic structured (planar RGB) | Profile A (`1`) | 10 (1) | `138,240 B` | `1,074 B` | `128.72x` | `0` / `0.00 dB` | `137.7 ms` |
| Synthetic structured (Canvas RGBA) | Profile B (`2`) | 15 (1) | `86,400 B` | `1,118 B` | `77.28x` | `0` / `0.00 dB` | `116.3 ms` |
| Realistic noisy sensor (`±3 LSB`) | Profile A (`1`) | 25 (3) | `345,600 B` | `191,144 B` | `1.81x` | `0` / `0.00 dB` | `136.4 ms` |

---

## 3. Scope & Hygiene Verification

- **Upstream Isolation:** `git diff c420fb3 -- tools/studio_ingest webapp` is **empty** (zero edits to `tools/studio_ingest/` or `webapp/`).
- **Temp / Cache Hygiene:** `$TMPDIR` (`/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mrxr-browser-client`) removed on exit and verified absent; zero writes to `/tmp`, `~/.cache`, or `~/Library/Caches`.
- **Dependencies:** Zero third-party packages (`package.json` untouched).
