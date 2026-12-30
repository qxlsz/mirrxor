# MRXR v1 Lossless ROI-Tile Replay Codec & Ephemeral Auto-Nuke Prototype

**Status:** Preregistration Lock (committed prior to implementation)  
**Branch:** `qxlsz/sprint-mrxr-roi-codec` (based cleanly on `origin/main` @ `cf835de`)  
**Source Architecture:** `origin/qxlsz/sprint-replay-privacy-design` (`9bbd38c`, `docs/replay-video-privacy-design.md`)  
**Scope:** Isolated, zero-dependency reference prototype under `experiments/mrxr_codec/` (no production edits to `webapp/`, `mac_app/`, or `tools/studio_ingest/`).

---

## 1. Preregistered Objectives & Deliverables

Advance the verified `MRXR v1` binary container and ephemeral download-and-nuke staging contract into an executable, cross-language tested reference prototype:

1. `experiments/mrxr_codec/mrxr.mjs` — Browser/Node zero-dependency `deflate-raw` (`CompressionStream` / `DecompressionStream`) encoder, decoder, header/chunk validator, and ROI hygiene helpers.
2. `experiments/mrxr_codec/mrxr.py` — Pure Python 3.9+ stdlib (`zlib`, `struct`, `math`) encoder, decoder, fail-closed validator, POS/SNR fidelity evaluator, and cross-language JS↔Python parity CLI/verifier.
3. `experiments/mrxr_codec/ephemeral_store.py` — Pure Python stdlib per-clip X25519 + chunked AEAD crypto-shredding store, RFC 8032 Ed25519 pull-ack receipt verifier, TTL auto-expiry sweeper, user revocation propagation, and hash-chained zero-PII `audit.ndjson` tombstone verifier.
4. Single-threaded forward + reverse test suites (`test_mrxr_js.mjs`, `test_mrxr_py.py`, `test_ephemeral_store.py`, `test_cross_language.py`) verifying Gates G1–G5 under strict shared-machine constraints (`OMP_NUM_THREADS=1`, single-threaded Node/Python, peak RAM `< 150 MiB`).

---

## 2. Locked Wire Format Specification (`MRXR v1`)

- **MIME Type:** `application/vnd.mirrxor.roi+deflate` (extension `.mrxr`)
- **Endianness:** Little-endian (`<`) for all multi-byte integers.
- **Hard Payload Cap:** `16 MiB` (`16,777,216` bytes) per clip; decoders and receivers fail closed on oversized streams.
- **Zero Residual Metadata Guarantee:** Fixed binary framing + raw RFC 1951 deflate chunks; no EXIF, XMP, GPS, audio tracks, muxer/browser strings, filenames, or wall-clock epoch timestamps exist in the schema.

### 2.1 File Header (`24 bytes`)

| Offset | Field | Type | Validation / Contract |
|---|---|---|---|
| `0..3` | `magic` | `4 × u8` | ASCII `"MRXR"` (`0x4D 0x52 0x58 0x52`) |
| `4` | `version` | `u8` | `0x01` (strictly required) |
| `5` | `profile` | `u8` | `0x01` = Profile A (`64×32, 32×32, 32×32, 32×16` = **4,608 px/frame**, `13,824 B/frame`); `0x02` = Profile B (`32×16, 24×24, 24×24, 16×16` = **1,920 px/frame**, `5,760 B/frame`) |
| `6` | `flags` | `u8` | Bit 0 (`0x01`): `colorSpace=sRGB` (MUST be `1`); Bit 1 (`0x02`): `sourceClass` (`0=web`, `1=mac`); Bit 2 (`0x04`): `aeLocked`; Bit 3 (`0x08`): `awbLocked`; Bits 4–7 (`0xF0`): MUST be `0` (fail closed if non-zero) |
| `7` | `keyframeInterval` | `u8` | `1 .. 60` (canonical default `60` = 2 s GOP @ 30 fps) |
| `8..11` | `frameCount` | `u32 LE` | `1 .. 1800` (hard max 60 s @ 30 fps) |
| `12..15` | `nominalFpsMilli` | `u32 LE` | `15000 .. 60000` (e.g. `30000`) |
| `16..19` | `chunkCount` | `u32 LE` | `1 .. 30`; MUST equal `ceil(frameCount / keyframeInterval)` |
| `20..23` | `headerCrc32` | `u32 LE` | IEEE 802.3 CRC-32 over header bytes `0..19` |

### 2.2 Chunk Framing (Repeated `chunkCount` Times, Zero Trailing Bytes)

- **Chunk Header (`16 bytes`):**
  - `0..3`: `chunkIndex (u32 LE)` — strictly `0 .. chunkCount - 1`
  - `4..5`: `framesInChunk (u16 LE)` — `1 .. keyframeInterval`; non-final chunks MUST equal `keyframeInterval`; sum MUST equal `frameCount`
  - `6..7`: `reserved (u16 LE)` — MUST be `0`
  - `8..11`: `compressedBytes (u32 LE)` — raw RFC 1951 deflate payload length (`>= 2`, bounded by remaining bytes)
  - `12..15`: `uncompressedCrc32 (u32 LE)` — IEEE 802.3 CRC-32 over exact uncompressed chunk payload
- **Decompression Bomb Guard:** Uncompressed chunk size is uniquely determined by `expectedBytes = framesInChunk * (48 + pixelsPerFrame * 3)`. Both JS and Python decoders enforce an exact upper bound during decompression and reject streams whose output length differs from `expectedBytes` or leaves trailing bytes.
- **Uncompressed Chunk Payload Layout:**
  1. **Per-Frame Telemetry Table (`framesInChunk × 48 bytes`, little-endian):**
     - `ptsUs (u32 LE)`: relative microseconds from clip start (`0` at global frame `0`, strictly increasing across the clip, bounded `<= 120_000_000` so wall-clock epoch values are rejected)
     - `roiRectsNorm (16 × u16 LE = 32 B)`: 4 tiles × `[x, y, w, h]` quantized in `[0..65535]` for `[forehead, left_cheek, right_cheek, bg_ref]` (`w > 0`, `h > 0`, `x + w <= 65535`, `y + h <= 65535`)
     - `skinFracMilli (3 × u16 LE = 6 B)`: `[0..1000]` for the 3 facial skin ROIs
     - `clipFracMilli (u16 LE = 2 B)`: `[0..1000]` specular/dark clipped fraction
     - `motionPxDeci (u16 LE = 2 B)`: mean inter-frame ROI displacement in `0.1 px` units
     - `aeStepFlag (u8)` + `awbStepFlag (u8)`: `{0, 1}` boolean flags (fail closed if `> 1`)
  2. **Planar Pixel Tile Payload (`framesInChunk × pixelsPerFrame × 3 bytes`):**
     - Fixed tile order per frame: `forehead`, `left_cheek`, `right_cheek`, `bg_ref`.
     - Within each tile of `W × H` (`N = W * H` pixels): planar `R[N]`, `G[N]`, `B[N]` in row-major order.
     - Local frame `0` of each chunk: raw 8-bit sRGB bytes (intra keyframe).
     - Local frames `1 .. framesInChunk - 1`: byte-wise ZigZag-encoded modulo-256 temporal residual relative to local frame `f - 1`:
       - `delta = (cur - prev) & 0xFF`
       - `zz = (delta << 1) if delta < 128 else (((256 - delta) << 1) - 1)`
       - Inverse: `delta = (zz >> 1) if (zz & 1) == 0 else ((256 - ((zz + 1) >> 1)) & 0xFF)`; `cur = (prev + delta) & 0xFF`.

---

## 3. Locked Ephemeral Staging & Auto-Nuke Contract

Implemented in `experiments/mrxr_codec/ephemeral_store.py` (pure Python stdlib, matching `docs/replay-video-privacy-design.md` Section 5):

- **Zero-Knowledge Envelope Crypto-Shredding:** Fresh 256-bit `DEK` per clip, chunked 64 KiB authenticated encryption with `AAD = "mirrxor/v2/stage|<ingestId>|<chunkIndex>"` (`HKDF-SHA256` + `BLAKE2b-CTR` + `HMAC-SHA256` in this zero-dependency Python 3.9 prototype; production Node 22+ `tools/studio_ingest/crypto.mjs` uses native `node:crypto` AES-256-GCM under the same envelope/AAD contract). `DEK` is wrapped to the offline Puller's **RFC 7748 X25519** public key (`<ingestId>.key`) and immediately zeroed in memory so the staging process never possesses the decryption private key.
- **State Machine:** `UPLOADING -> STAGED -> LEASED -> PULLED_VERIFIED -> NUKED`, plus `EXPIRED -> NUKED`, `REVOKED -> NUKED`, and `FAILED_CLEANED`.
- **Signed Pull-Ack Receipts:** **RFC 8032 Ed25519** signature over canonical string `"mirrxor/v2/pull-ack|" + ingestId + "|" + leaseId + "|" + ciphertextSha256 + "|" + plaintextSha256 + "|" + ackedAt + "|" + pullerKeyId`.
- **Crash-Safety & Idempotency:** Mid-pull crash reverts `LEASED -> STAGED` after `leaseTtlSec` (`120 s`); post-nuke retry with identical `receiptHash` returns idempotent `200`-equivalent success; forged/mismatched/replayed receipts fail closed without deleting the staged clip.
- **Strict TTL & Startup Recovery:** Default TTL `24 h` (`86,400 s`), hard fail-closed ceiling `72 h` (`259,200 s`); startup recovery purges orphan `.part` and unindexed `.enc`/`.key` files before serving.
- **User Revocation Propagation:** `revoke(sub_hash, revoked_at, ingest_id=None)` immediately nukes matching `STAGED` and `LEASED` clips, blocks future uploads with `token_iat <= revoked_at`, and queues an archive revocation directive for the offline Puller.
- **Zero-PII Hash-Chained Tombstones (`audit.ndjson`):** Monthly-salted `HMAC-SHA256` truncated references (`ingestRef`, `subRef`), coarse UTC hour buckets (`YYYY-MM-DDTHH:00Z`), `prevHash`/`lineHash` SHA-256 chain, zero raw `sub`/email/IP/filenames/wall-clock seconds.

---

## 4. Preregistered Gates (G1–G5) & Falsifiable Predictions

| Gate | Target Metric | Pass Criterion | Preregistered Prediction |
|---|---|---|---|
| **G1 (rPPG Signal Fidelity)** | Bit-exact roundtrip & POS replay fidelity on synthetic 60 s @ 30 fps clips (60/72/96/138 BPM + VFR 18–30 fps jitter) | `max_abs_pixel_diff == 0`, `ΔSNR == 0.00 dB`, `ΔHR_MAE == 0.00 BPM`, waveform Pearson `r == 1.0`, exact `ptsUs` & telemetry roundtrip | Exact bit-level bijection across all 1,800 frames and all 256 byte transitions (`0x00..0xFF`), yielding strictly `0.00 dB` SNR loss. |
| **G2 (Cross-Language & ROI Hygiene)** | JS (`mrxr.mjs`) ↔ Python (`mrxr.py`) byte-exact interoperability + ROI hygiene guard | JS-encoded `.mrxr` decodes bit-identically in Python AND Python-encoded `.mrxr` decodes bit-identically in JS (including 60 s streams and all edge-case byte deltas); ROI validator rejects out-of-bounds/periocular-overlapping boxes and low-skin / eyebrow-edge frames | Zero byte discrepancy between `CompressionStream('deflate-raw')` (Node 26) and Python `zlib` (`wbits=-15`) on decoded frames and headers; all 10+ adversarial/corruption cases fail closed in both implementations. |
| **G3 (Zero Residual Metadata & Fail-Closed Parsing)** | Metadata scan + adversarial corruption / replay / zip-bomb rejection | `0` forbidden tokens (`EXIF`, `JFIF`, `moov`, `ftyp`, `Lavf`, `Apple`, `Chrome`, GPS, email, IP, raw `sub`, wall-clock epoch) in `.mrxr` and `audit.ndjson`; fail-closed rejection on bad magic, header CRC, chunk CRC, reserved/unknown flags, non-monotonic `ptsUs`, truncated stream, trailing bytes, oversized payloads (`> 16 MiB`), and decompression bombs | 100% of malformed/tampered inputs rejected with explicit errors before returning pixels or staging ciphertext. |
| **G4 (Compression & Size Budget)** | Compressed 60 s @ 30 fps synthetic realistic noisy-skin streams (`σ = 1.5–2.5` LSB read noise + pulsatile signal + gentle illumination/motion drift) | Profile A (`23.73 MiB` raw) compresses to `<= 10.0 MiB` (`>= 2.37×`); Profile B (`9.89 MiB` raw) compresses to `<= 4.5 MiB` (`>= 2.20×`); peak RSS during single-threaded encode+decode `< 150 MiB` | Profile A will land around **5.5–9.0 MiB** (~2.6×–4.3×) and Profile B around **2.4–3.8 MiB** (~2.6×–4.1×), comfortably below the 10 MiB / 4.5 MiB stretch targets, with peak RAM `< 90 MiB`. |
| **G5 (Atomic Pull-Ack & Auto-Nuke Lifecycle)** | State machine, crypto-shredding, crash recovery, TTL expiry, revocation, and zero-PII audit chain | All 8 lifecycle invariants pass: (1) full `STAGED->LEASED->PULLED_VERIFIED->NUKED` unlinks `.key`/`.enc` and renders saved ciphertext undecryptable without `.key`; (2) mid-pull lease expiry returns clip to `STAGED`; (3) post-nuke duplicate receipt returns idempotent success with identical `receiptHash`; (4) forged/wrong-hash/wrong-lease/replayed receipts rejected without deleting clip; (5) TTL expiry (`24 h`) auto-nukes with `TTL_EXPIRED` tombstone and startup rejects `TTL > 72 h`; (6) `revoke()` immediately nukes `STAGED` & `LEASED` clips and blocks `iat <= revokedAt` uploads; (7) startup orphan sweep purges stray `.part`/unindexed files; (8) `verify_audit_log()` validates intact zero-PII hash chain and detects tampering. | All 8 invariants pass deterministically under injected clock without `sleep()` or external packages. |

---

## 5. Verification Results (To Be Populated After Implementation)

*Pending implementation and single-threaded test execution.*
