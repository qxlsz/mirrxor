# MirrXor Replay-Video ROI-Only De-Identification and Ephemeral Studio Archive Design

**Status:** Preregistration locked (before external literature search or historical benchmark lookup)  
**Branch:** `qxlsz/sprint-replay-privacy-design` (based on `origin/main`)  
**Target Phase 2 Scope:** `tools/studio_ingest/` and `webapp/` consented replay-video feedback loop (design brief only; no production code edits in this sprint)

---

## 0. Current Phase 1 Baseline (Local Codebase Context)

Inspection of MirrXor's Phase 1 implementation on `qxlsz/release-main-merge` establishes the concrete starting point this design must upgrade:

- **Ingest receiver (`tools/studio_ingest/server.mjs`):** Accepts direct browser `POST /ingest` uploads over Tailscale Serve (private tailnet) or Tailscale Funnel (public HTTPS for invited Google testers), authenticated with HMAC-SHA256 `studio` bearer tokens (`webapp/lib/signed.mjs`, max TTL 600 s). Accepts `video/mp4`, `video/webm`, `video/quicktime` up to `100 MiB` (and `application/json` up to `1 KiB`), writes to `0700` local staging directory (`STUDIO_INGEST_DIR/<sub_hash>/<ingestId>.<ext>`) via `.part` atomic `link()`, and returns `{ ok: true, ingestId, sha256 }`.
- **Browser upload path (`webapp/public/account.mjs`):** Currently relies on manual `<input type="file" id="clip">` selection of full-frame MP4/MOV/WebM clips up to 100 MiB, with no in-browser ROI cropping, no metadata stripping, no TTL enforcement, no pull-and-delete protocol, and no user-initiated deletion propagation (the UI explicitly warns: `"Clips already sent to Studio remain there."`).
- **Browser rPPG pipeline (`webapp/public/camera.js`):** Samples a `160x160` canvas via `requestVideoFrameCallback`, extracting 3 normalized face ROIs (`forehead: [0.445, 0.26, 0.11, 0.085]`, `left_cheek: [0.383, 0.495, 0.075, 0.105]`, `right_cheek: [0.542, 0.495, 0.075, 0.105]`) plus 4 vertical background reference columns (`x ∈ {8, 16, 143, 151}`) at 30 Hz for 48-sample overlapping POS pulse estimation.

---

## 1. Preregistered Research Protocol (Locked Prior to Search)

### 1.1 Research Questions

- **Q1 — Full-Frame H.264 vs. Lossless/Near-Lossless ROI-Only Strips (Forehead + Cheeks + Background Reference Patch):**
  - How do file size per 60 s @ 30 fps clip, rPPG signal preservation (SNR, HR MAE, waveform correlation), and face re-identification risk compare between full-frame lossy H.264/VP9 and lossless/near-lossless ROI-only strips (e.g., uncompressed RGB, FFV1, PNG-delta, or Zstd/LZ4 temporal-delta tiles)?
  - Does storing 3 small skin ROI tiles + background reference patch + lighting/motion telemetry preserve 100% of rPPG replayability (both classical POS/CHROM and neural rPPG architectures) while reducing file size and stripping eyes, nose, mouth, and background identity cues? Where are the exact failure modes (e.g., landmark/tracking drift debugging, neural receptive-field loss, residual skin-biometric re-ID)?

- **Q2 — Browser `MediaRecorder` vs. Native Mac Capture Encoding Pitfalls:**
  - What empirically happens to the green-channel / chrominance cardiac pulse signal when Chrome and Safari `MediaRecorder` encode VP8/VP9 WebM or H.264 MP4 under default VBR, bitrate throttling, 4:2:0 chroma subsampling, and temporal GOP quantization?
  - How should browser capture (`MediaRecorder` constraints vs. WebCodecs vs. `requestVideoFrameCallback` + Canvas2D ROI tile extraction) and native macOS `AVFoundation` capture be configured so replayed clips preserve the pulse signal without hidden metadata or codec destruction?

- **Q3 — Ephemeral Staging & Download-and-Nuke Contract:**
  - What exact cryptographic receipt, envelope encryption (crypto-shredding), atomic pull-then-delete state machine, strict TTL auto-expiry, zero-PII audit log, and user-initiated deletion propagation protocol should govern `tools/studio_ingest/` over Tailscale Serve/Funnel?

- **Q4 — Phase 2 Concrete Implementation Blueprint:**
  - What exact container format, API contract, browser capture module, Studio ingest receiver state machine, pull CLI, and verification tests should Phase 2 implement across `tools/studio_ingest/` and `webapp/`?

### 1.2 Preregistered Privacy, Fidelity & Lifecycle Gates

| Gate ID | Dimension | Pass Criterion (Target) | Fail / Disqualifier Condition |
|---|---|---|---|
| **G1** | **rPPG Signal Fidelity** | Replay format introduces $\Delta \text{SNR} \le 0.5\text{ dB}$, HR MAE drift $\le 0.5\text{ BPM}$, and waveform Pearson $r \ge 0.99$ vs. uncompressed RGB source over 60 s @ 30 fps. | Any default codec/mode causing $\Delta \text{SNR} > 1.0\text{ dB}$ or HR MAE drift $> 1.0\text{ BPM}$ on static/mild-motion clips. |
| **G2** | **Identity & Biometric Minimization** | 0 pixels of eyes/eyebrows, nasal bridge/tip, mouth/lips, ears/hairline, or non-patch scene background; off-the-shelf face recognition (ArcFace/FaceNet) Rank-1 re-ID $\le 5\%$ (near chance) on exported ROI strips, with explicit threat documentation for residual skin-mark/pulse biometrics. | Full-face pixels retained, or ROI crops wide enough to include periocular/mouth landmarks enabling standard face embedding matching. |
| **G3** | **Zero Residual Metadata** | 0 residual EXIF, XMP, GPS, device make/model, OS/browser version strings, encoder muxer tags (`Lavf`/`Apple`/`Chrome`), audio tracks, or absolute wall-clock timestamps finer than coarse session bucket in stored clip payloads. | Any unstripped container atom, audio stream, filename PII, or device fingerprint surviving into the staged artifact. |
| **G4** | **Upload Bandwidth & Footprint** | $\le 15\text{ MiB}$ per 60 s @ 30 fps clip (stretch target $\le 10\text{ MiB}$ lossless/near-lossless ROI strips), reducing transfer size by $\ge 85\%$ vs. the current 100 MiB ceiling while eliminating upload timeouts over Funnel. | Format exceeds 25 MiB per 60 s clip or requires bitrates impractical over mobile/home uplinks. |
| **G5** | **Guaranteed Download-and-Nuke Lifecycle** | Fail-closed TTL auto-expiry ($\le 24\text{ h}$ default, $\le 72\text{ h}$ hard cap), atomic pull-verify-ack-delete state machine with cryptographic receipt, APFS/NVMe crypto-shredding via per-clip DEK destruction, zero-PII append-only tombstone log, and user-initiated revocation/delete propagation for all staged clips. | Any race allowing silent retention after pull/expiry/revocation, unverified deletion, or PII leakage in audit logs. |

### 1.3 Preregistered Hypotheses & Falsifiable Predictions

- **H1 (Lossy Compression Cliff in rPPG):** Literature (English and Chinese) will confirm that standard H.264/VP8/VP9 lossy compression at default CRF $\ge 23$ or typical web video bitrates ($\le 2\text{–}4\text{ Mbps}$ full-frame) degrades rPPG SNR by $> 3\text{ dB}$ (increasing steeply at CRF $\ge 28$) due to 4:2:0 chroma subsampling, intra-block quantization, and inter-frame P/B motion compensation attenuating the $0.1\text{–}1\%$ pulsatile reflectance signal.
  - *Falsification criterion:* If published benchmarks show H.264 CRF 23–28 maintains $\Delta \text{SNR} \le 0.5\text{ dB}$ and HR MAE drift $\le 0.5\text{ BPM}$ across POS, CHROM, and neural rPPG without specialized compression-aware retraining, H1 is refuted.

- **H2 (ROI-Only Lossless/Delta Strip Efficiency vs. Replayability Trade-off):** Extracting 3 compact facial skin ROI tiles (forehead + left/right cheeks, e.g., $48\times 32$ to $64\times 32$ px each) plus a small background reference strip ($32\times 16$ px) in 8-bit 4:4:4 RGB at 30 fps over 60 s (1,800 frames) yields $\sim 12\text{–}28\text{ MiB}$ raw uncompressed and $\sim 4\text{–}12\text{ MiB}$ under lossless spatial/temporal delta compression (FFV1, PNG-delta, or Zstd/Deflate temporal-residual encoding). This will preserve 100% ($\Delta \text{SNR} \approx 0.0\text{ dB}$) of classical POS/CHROM/ICA replayability and enable ROI-trained neural rPPG, **but** will *not* be 100% replayable for full-face neural models expecting uncropped facial geometry or for debugging face-detector / landmark-alignment failures unless paired with per-frame anonymized geometry/motion/AE-AWB telemetry.
  - *Falsification criterion:* If lossless ROI strips exceed 25 MiB/min at standard skin-patch resolutions OR if literature demonstrates that 3-patch ROI strips achieve lossless parity on unmodified full-face neural rPPG checkpoints (e.g., RhythmFormer/PhysNet) without re-architecture.

- **H3 (Partial-Face De-Identification Limits):** Stripping eyes, nose, mouth, and full background will collapse standard face-recognition pipelines (detection fails or Rank-1 accuracy drops to chance), **but** privacy-preserving rPPG and partial-face biometrics literature will warn of non-zero residual risks: (a) periocular bleed from fixed/unaligned forehead boxes, (b) unique skin marks (moles, scars, freckles) at high resolution, and (c) cardiac/rPPG waveform biometrics themselves acting as a quasi-identifier across sessions.
  - *Falsification criterion:* If literature shows off-the-shelf face recognition still achieves $> 20\%$ Rank-1 on strictly forehead+cheek skin-only strips (which would fail G2), OR conversely shows zero residual linkability of skin patches/rPPG waveforms.

- **H4 (Browser `MediaRecorder` Signal Destruction vs. Canvas/WebCodecs Bypass):** Browser `MediaRecorder` defaults (Chrome VP8/VP9 ~2.5 Mbps VBR, Safari H.264/MP4 variable bitrate, mandatory 4:2:0 YUV conversion, no cross-browser lossless RGB profile) will be documented to degrade subtle chrominance/rPPG signals and embed browser muxer metadata. Bypassing `MediaRecorder` for ROI capture via `requestVideoFrameCallback` + offscreen `<canvas>` pixel extraction (or WebCodecs `VideoFrame` where supported) into a custom deterministic ROI-tile binary container (e.g., delta-coded RGB + `CompressionStream('deflate-raw')` or Zstd/FFV1) will strictly dominate `MediaRecorder` on fidelity (0 dB loss), cross-browser determinism (Chrome + Safari), and zero-metadata guarantee.
  - *Falsification criterion:* If both Chrome and Safari `MediaRecorder` natively support lossless 4:4:4 RGB recording with deterministic metadata stripping and $\Delta \text{SNR} \le 0.5\text{ dB}$.

- **H5 (Native Mac Capture Advantage & Metadata Pitfall):** On macOS, `AVFoundation` (`AVCaptureVideoDataOutput` delivering uncompressed `kCVPixelFormatType_32BGRA` or 4:2:2/4:4:4 `CVPixelBuffer`s with camera AE/AWB/ISO/exposure-duration metadata) allows cropping ROIs in memory before any lossy VideoToolbox H.264/HEVC encoding or QuickTime `.mov` container metadata authoring—avoiding both H.264 pulse attenuation and QuickTime/EXIF/device-model/GPS atom leakage.
  - *Falsification criterion:* If macOS `AVCaptureMovieFileOutput` / `AVAssetWriter` H.264 preserves $\Delta \text{SNR} \le 0.5\text{ dB}$ and emits zero device/timing metadata by default.

- **H6 (Ephemeral Staging & Crypto-Shredding over Tailscale Serve/Funnel):** Simple `unlink()` after HTTP `GET` is insufficient for guaranteed download-and-nuke because (a) network disconnects during download create ambiguity between "not received" and "delete now", (b) APFS snapshots/copy-on-write and NVMe wear leveling can retain deleted blocks, and (c) Tailscale Funnel exposes the receiver's HTTPS port publicly so pull/delete endpoints must never be exposed on the Funnel surface. Separating the Funnel-exposed upload-only listener from a loopback/tailnet-only pull-and-nuke control plane, encrypting each staged clip at rest with a per-clip ephemeral DEK (enabling instant crypto-shredding on `ACK_DELETE`, `TTL_EXPIRE`, or `USER_REVOKE`), and logging only salted-hash tombstones will satisfy G5 cleanly.
  - *Falsification criterion:* If Tailscale Funnel natively supports per-path ACL isolation making dual-listener separation unnecessary, or if APFS guarantees synchronous physical block zeroing on `unlink()`.

---

## 2. Literature & Engineering Evidence (To Be Populated Post-Preregistration)

*Reserved for post-preregistration synthesis of English & Chinese rPPG compression/ROI/privacy literature, browser/macOS capture specifications, MirrXor empirical cross-checks, and Phase 2 architecture blueprint.*
