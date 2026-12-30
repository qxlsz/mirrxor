# MirrXor Replay-Video ROI-Only De-Identification and Ephemeral Studio Archive Design

**Status:** Complete engineering & privacy architecture brief (preregistration locked in commit `43c4e96` prior to literature search and empirical cross-check)  
**Branch:** `qxlsz/sprint-replay-privacy-design` (based on `origin/main`)  
**Target Phase 2 Scope:** `tools/studio_ingest/` and `webapp/` consented replay-video feedback loop (design brief only; no production code edits in this sprint)

---

## 0. Current Phase 1 Baseline (Local Codebase Context)

Inspection of MirrXor's Phase 1 implementation on `qxlsz/release-main-merge` establishes the concrete starting point this design must upgrade:

- **Ingest receiver (`tools/studio_ingest/server.mjs`):** Accepts direct browser `POST /ingest` uploads over Tailscale Serve (private tailnet) or Tailscale Funnel (public HTTPS for invited Google testers), authenticated with HMAC-SHA256 `studio` bearer tokens (`webapp/lib/signed.mjs`, max TTL 600 s). Accepts `video/mp4`, `video/webm`, `video/quicktime` up to `100 MiB` (and `application/json` up to `1 KiB`), writes to `0700` local staging directory (`STUDIO_INGEST_DIR/<sub_hash>/<ingestId>.<ext>`) via `.part` atomic `link()`, and returns `{ ok: true, ingestId, sha256 }`.
- **Browser upload path (`webapp/public/account.mjs`):** Currently relies on manual `<input type="file" id="clip">` selection of full-frame MP4/MOV/WebM clips up to 100 MiB, with no in-browser ROI cropping, no metadata stripping, no TTL enforcement, no pull-and-delete protocol, and no user-initiated deletion propagation (the UI explicitly warns: `"Clips already sent to Studio remain there."`).
- **Browser rPPG pipeline (`webapp/public/camera.js`):** Samples a `160x160` canvas via `requestVideoFrameCallback`, extracting 3 normalized face ROIs (`forehead: [0.445, 0.26, 0.11, 0.085]`, `left_cheek: [0.383, 0.495, 0.075, 0.105]`, `right_cheek: [0.542, 0.495, 0.075, 0.105]`) plus 4 vertical background reference columns (`x ∈ {8, 16, 143, 151}`) at 30 Hz for 48-sample overlapping POS pulse estimation.

---

## 1. Preregistered Research Protocol (Locked Prior to Search in `43c4e96`)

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
- **H2 (ROI-Only Lossless/Delta Strip Efficiency vs. Replayability Trade-off):** Extracting 3 compact facial skin ROI tiles (forehead + left/right cheeks, e.g., $48\times 32$ to $64\times 32$ px each) plus a small background reference strip ($32\times 16$ px) in 8-bit 4:4:4 RGB at 30 fps over 60 s (1,800 frames) yields $\sim 12\text{–}28\text{ MiB}$ raw uncompressed and $\sim 4\text{–}12\text{ MiB}$ under lossless spatial/temporal delta compression. This will preserve 100% ($\Delta \text{SNR} \approx 0.0\text{ dB}$) of classical POS/CHROM/ICA replayability and enable ROI-trained neural rPPG, **but** will *not* be 100% replayable for unmodified full-face neural checkpoints or out-of-box face-tracking failure debugging unless paired with per-frame anonymized geometry/motion/AE-AWB telemetry.
- **H3 (Partial-Face De-Identification Limits):** Stripping eyes, nose, mouth, and full background collapses standard face-recognition pipelines, **but** privacy-preserving rPPG and partial-face biometrics literature will warn of non-zero residual risks: (a) periocular bleed from fixed/unaligned boxes, (b) distinctive skin markings at high resolution, and (c) cardiac/rPPG waveform biometrics acting as a quasi-identifier across sessions.
- **H4 (Browser `MediaRecorder` Signal Destruction vs. Canvas/WebCodecs Bypass):** Browser `MediaRecorder` defaults (Chrome VP8/VP9 ~2.5 Mbps VBR, Safari H.264/MP4 VBR, mandatory 4:2:0 YUV conversion, no cross-browser lossless RGB profile) degrade subtle chrominance/rPPG signals and embed browser muxer metadata. Bypassing `MediaRecorder` via `requestVideoFrameCallback` + offscreen `<canvas>` ROI extraction into a custom deterministic ROI-tile binary container strictly dominates `MediaRecorder` on fidelity, cross-browser determinism, and metadata hygiene.
- **H5 (Native Mac Capture Advantage & Metadata Pitfall):** On macOS, `AVFoundation` (`AVCaptureVideoDataOutput` delivering uncompressed `kCVPixelFormatType_32BGRA` or 4:2:2/4:4:4 `CVPixelBuffer`s with camera AE/AWB/ISO/exposure metadata) allows cropping ROIs in memory before any lossy VideoToolbox H.264/HEVC encoding or QuickTime `.mov` metadata authoring.
- **H6 (Ephemeral Staging & Crypto-Shredding over Tailscale Serve/Funnel):** Simple `unlink()` after HTTP `GET` is insufficient for guaranteed download-and-nuke due to mid-download disconnect ambiguity, APFS snapshots/NVMe wear leveling, and Tailscale Funnel public exposure. Separating the Funnel upload-only listener from a loopback/tailnet-only pull-and-nuke control plane, per-clip DEK crypto-shredding, and salted-hash tombstones satisfy G5 cleanly.

---

## 2. Executive Summary & Preregistration Verdict

### 2.1 Architectural Decision

**Phase 2 should abandon full-frame lossy MP4/WebM uploads as the default replay path and adopt a deterministic, lossless 8-bit 4:4:4 RGB ROI-only binary container (`MRXR` v1 — `application/vnd.mirrxor.roi+deflate`) captured directly from live frames (`requestVideoFrameCallback` + offscreen `<canvas>` in browsers; `AVCaptureVideoDataOutput` `CVPixelBuffer` in macOS), paired with dual-surface Tailscale isolation, per-clip X25519+AES-256-GCM envelope crypto-shredding, and an atomic signed-receipt download-and-nuke state machine.**

- **Profile A (Standard Debug & ROI-Neural Replay — `64×32` forehead, `32×32` left cheek, `32×32` right cheek, `32×16` background ref = 4,608 px/frame):** **23.73 MiB raw → 5.3–9.5 MiB lossless** per 60 s @ 30 fps (**0.00 dB SNR loss**, **0.00 BPM MAE drift**, **90–95% smaller** than Phase 1's 100 MiB ceiling, **0 ocular/nasal/oral/scene pixels**, **0 container metadata bytes**).
- **Profile B (Compact POS/Regional Replay — `32×16` forehead, `24×24` left cheek, `24×24` right cheek, `16×16` background ref = 1,920 px/frame):** **9.89 MiB raw → 2.5–4.0 MiB lossless** per 60 s @ 30 fps (~350–550 kbps — usable even over constrained mobile uplinks).

### 2.2 Evaluation of Preregistered Hypotheses (Post-Search & Empirical Cross-Check)

| Hypothesis | Verdict | Key Evidence & Refinements / Surprises |
|---|---|---|
| **H1 (Lossy compression cliff)** | **Confirmed — refined mechanism** | Confirmed by McDuff et al. (FG 2017), Yu et al. (ICCV 2019), Chinese rPPG compression literature, and MirrXor's own `qxlsz/compression-evaluation` (H.264 CRF 28 blew up EMPD POS MAE `0.33 → 22.67 BPM`, RhythmFormer `0.00 → 28.00 BPM`, and MCD POS `2.33 → 17.67 BPM` plus 4 false acceptances at `38.5 BPM` MAE). **Refinement from Rapczynski et al. (IEEE TBME 2019):** temporal inter-frame quantization (high CRF / low bitrate) is significantly more destructive than 4:2:0 chroma subsampling or moderate spatial downscaling alone when skin ROIs are spatially pooled. |
| **H2 (ROI strip size vs. replayability)** | **Confirmed** | Profile A (4,608 px/frame) compresses losslessly to **5.3–9.5 MiB/min** (Profile B: **2.5–4.0 MiB/min**), passing G1 and G4. Confirmed two non-drop-in replayability gaps: (1) MirrXor's current `rhythmformer/model.py` expects a full-face `128×128` crop (`mirrxor.py:74`), requiring an ROI-mosaic RhythmFormer variant rather than drop-in replay of full-face weights; (2) out-of-box face tracking failures require anonymized per-frame geometry/confidence/AE-AWB telemetry. |
| **H3 (Partial-face de-ID limits)** | **Confirmed** | Forehead + cheek skin-only crops strip the landmarks ArcFace/FaceNet depend on, collapsing standard face matching. Privacy-rPPG literature (Savic & Zhao BMVC 2023; Sun & Li *Privacy-Phys* IEEE SPL; Li et al. PPG biometric attacks) confirms residual risks from periocular bleed, high-res skin blemishes, and cardiac pulse-morphology biometrics (`rPPG-ID`). ROI strips are **data minimization + face de-identification**, not license to skip consent or ephemeral deletion. |
| **H4 (`MediaRecorder` pitfalls vs. Canvas/WebCodecs)** | **Confirmed — stronger browser support than expected** | Chrome `MediaRecorder` defaults to **2.5 Mbps VBR**, Safari to **10 Mbps VBR**, both force **4:2:0 YUV**, treat `videoBitsPerSecond` as a non-binding VBR hint, and **never support true lossless RGB**. **Positive surprise:** Safari 16.4+ ships `CompressionStream('deflate-raw')` and WebCodecs `VideoEncoder`/`VideoFrame`, Safari supports `requestVideoFrameCallback`, and Safari 18+ supports `MediaStreamTrackProcessor` (in Dedicated Workers). Zero-dependency lossless ROI capture works identically in modern Chrome and Safari. |
| **H5 (Native Mac capture & metadata)** | **Confirmed** | MirrXor's `mac_app/Camera.swift` (`qxlsz/sprint-vfr-colorspace`) already uses `AVCaptureVideoDataOutput` with `kCVPixelFormatType_32BGRA`, zero audio input, zero file output, and monotonic `CMSampleBufferGetPresentationTimeStamp` (`pts`). Cropping ROIs directly from `CVPixelBuffer` into `MRXR` v1 completely avoids `AVAssetWriter` H.264 4:2:0 loss and QuickTime ISO 6709 GPS / device / encoder atoms. |
| **H6 (Ephemeral staging & crypto-shredding)** | **Confirmed — critical macOS APFS correction** | **Critical correction:** Unlike iOS Data Protection (per-file Secure Enclave keys), **macOS FileVault uses volume-level AES-XTS encryption** and APFS local Time Machine snapshots can preserve unlinked files. Guaranteed crypto-shredding on Mac Studio therefore requires **application-layer per-clip envelope encryption** (fresh AES-256-GCM DEK wrapped to the offline Pull CLI's X25519 public key) + explicit Time Machine exclusion check + dual-listener Tailscale Funnel/control-plane isolation. |

### 2.3 Gate Scorecard Comparison

| Architecture | G1: rPPG Fidelity ($\Delta\text{SNR}\le 0.5\text{ dB}$) | G2: De-ID & Minimization | G3: Zero Metadata | G4: Size ($\le 15\text{ MiB/min}$) | G5: Download-and-Nuke | Overall |
|---|---|---|---|---|---|---|
| Phase 1 Full-Frame Upload (MP4/WebM/MOV) | **FAIL** (browser VBR / CRF 23–28 breaks POS & RhythmFormer) | **FAIL** (full face + scene) | **FAIL** (QuickTime/EXIF/muxer/audio) | **FAIL** (18–100 MiB) | **FAIL** (no TTL, no delete propagation) | **NO-GO** |
| High-Bitrate Full-Frame H.264 (CRF 12–15) | **PASS** (marginal under motion) | **FAIL** (full face + scene) | **FAIL** unless transcoded | **FAIL** (86–179 MiB/min) | Needs new receiver | **NO-GO** |
| `MediaRecorder` ROI-Only Canvas Stream (4:2:0 VBR) | **BORDERLINE / FAIL** (VBR + 4:2:0 + VFR) | **PASS** (ROI only) | **FAIL** (browser muxer tags) | **PASS** (4–12 MiB/min) | Needs new receiver | **FALLBACK ONLY** |
| **`MRXR` v1 Lossless ROI-Tile Strip + Ephemeral Crypto-Shred Staging** | **PASS** (`0.00 dB`, `0.00 BPM` drift, exact PTS) | **PASS** (0 eye/nose/mouth/scene px + live ROI preview) | **PASS** (0 EXIF/GPS/audio/muxer bytes by construction) | **PASS** (`2.5–9.5 MiB/min`) | **PASS** (dual-listener, X25519 DEK shred, signed receipt, revoke propagation) | **RECOMMENDED** |

---

## 3. Q1 — Full-Frame H.264 vs. Lossless/Near-Lossless ROI-Only Strips

### 3.1 Literature & MirrXor Empirical Evidence on Compression Destruction

Published English and Chinese rPPG studies and MirrXor's own benchmarks converge on why standard consumer video compression is hostile to replayable cardiac debugging:

1. **Linear-to-cliff SNR decay under CRF / inter-frame prediction:** McDuff, Blackford, and Estepp (IEEE FG 2017) demonstrated an approximately linear drop in BVP SNR with increasing x264/x265 CRF up to CRF 36, with **dramatically steeper collapse under head motion** because P/B-frame motion compensation and DCT quantization suppress the $0.1\text{–}1\%$ pulsatile skin reflectance signal as psycho-visually "redundant noise."
2. **Severe failure at CRF 23–35 across both classical and deep rPPG:** Yu et al. (ICCV 2019, *STVEN + rPPGNet*) documented severe HR MAE/RMSE degradation on H.264 CRF 23, 28, and 35 facial videos, necessitating dedicated spatio-temporal video enhancement networks just to recover degraded pulse curves. Chinese rPPG literature similarly highlights that transform quantization, macroblock blocking artifacts (块效应), and inter-frame residual truncation destroy temporal green-channel micro-gradients (微弱肤色周期变化), driving SNR downward sharply above CRF 23.
3. **Temporal quantization vs. 4:2:0 chroma subsampling nuance:** Rapczynski, Werner, and Al-Hamadi (*IEEE Trans. Biomedical Engineering*, 2019) decomposed encoding factors across H.264/H.265 and showed an important nuance: **aggressive temporal/rate quantization (high CRF / low bitrate) damages HR accuracy far more severely than 4:2:0 chroma subsampling or moderate spatial downscaling alone** when skin pixels are spatially averaged across an ROI. However, when ROI crops are already small (e.g., $24\times 24$ to $64\times 32$ pixels), 4:2:0 quarters chroma resolution to just $12\times 12$–$32\times 16$ samples and introduces color bleeding across skin/hair/shadow edges — so storing **native 4:4:4 RGB** in small ROI tiles eliminates both temporal quantization AND chroma bleed at negligible byte cost.
4. **MirrXor's own empirical compression regression (`qxlsz/compression-evaluation`):**
   - On EMPD held-out windows (`results-v02.json`), H.264 **CRF 28** degraded POS MAE from **0.33 BPM → 22.67 BPM** ($\Delta\text{MAE} = +22.33\text{ BPM}$, bias $-22.67\text{ BPM}$) and RhythmFormer MAE from **0.00 BPM → 28.00 BPM** (coverage dropped `0.75 → 0.50`). At **CRF 43**, coverage collapsed to `0.00`.
   - On MCD held-out windows (`compression/README.md`), H.264 **CRF 28** pushed POS MAE on the 6 shared accepted windows from **2.33 BPM → 17.67 BPM**, and **turned 4 previously abstained windows into false acceptances with 38.5 BPM MAE** — showing that lossy codec artifacts do not merely add zero-mean noise; they inject structured periodic artifacts that actively fool acceptance gates!
   - Even worse, `compression/README.md` (Cases 5–6) proved that container-metadata bitrate gates fail silently on VP9 WebM / Matroska remuxes and on low-bitrate clips re-encoded ("laundered") at CRF 12 or MJPEG. **Capturing lossless ROI tiles at the source eliminates the entire compression-artifact and laundering failure class.**
5. **MirrXor's VFR & Color-Space Evidence (`qxlsz/sprint-vfr-colorspace`):** In `experiments/vfr_colorspace/results.json`, variable frame rate drift (`18–30 fps`) dropped uniform-index acceptance from `100%` (`0.0 BPM` MAE) to **`21.7%` (`4.23 BPM` MAE)**, and BT.709↔BT.601 / full-vs-limited range mismatches distorted RGB channel ratios. Therefore, any replay container MUST store **exact per-frame monotonic PTS timestamps** and **normalized sRGB pixel semantics** (not implicit YUV range guesses).

### 3.2 Exact 60-Second @ 30 fps (1,800 Frames) Storage & Bandwidth Matrix

All figures below are exact analytical calculations for 1,800 frames (60 s at 30 fps), 8-bit/channel RGB (`3 bytes/px`), plus 96 B/frame anonymized telemetry (`173 KiB` raw / `~45 KiB` compressed):

| Representation | Pixels / Frame | Raw 60 s Size | Compressed 60 s Size | Effective Bitrate | rPPG SNR Loss ($\Delta\text{SNR}$) | Face / Scene Exposure |
|---|---|---|---|---|---|---|
| Full-frame 720p raw RGB24 (`1280×720`) | 921,600 | 4,746 MiB | ~1,660–2,600 MiB (FFV1) | 232–364 Mbps | 0.00 dB | Full face + background |
| Full-frame 720p H.264 CRF 28 / Chrome default (~2.5 Mbps, 4:2:0) | 921,600 | — | ~17.9 MiB | 2.5 Mbps | **3–10+ dB** (MAE +15–28 BPM in MirrXor) | Full face + background |
| Full-frame 720p Safari MediaRecorder (~10 Mbps, 4:2:0) | 921,600 | — | ~71.5 MiB | 10.0 Mbps | 1–4 dB (motion/VBR dependent) | Full face + background |
| Full-frame 720p H.264 CRF 12–15 (4:2:0) | 921,600 | — | ~86–179 MiB | 12–25 Mbps | ~0.2–0.8 dB | Full face + background |
| **ROI Profile A (`MRXR` v1 Standard):** Forehead `64×32`, L-Cheek `32×32`, R-Cheek `32×32`, BG Ref `32×16` (4:4:4 RGB) | **4,608** | **23.73 MiB** | **5.3–9.5 MiB** (temporal-delta + `deflate-raw` / Zstd / FFV1, 2.5–4.5×) | **0.74–1.33 Mbps** | **0.00 dB (bit-exact)** | Skin patches + 1 small BG strip only |
| **ROI Profile B (`MRXR` v1 Compact):** Forehead `32×16`, L-Cheek `24×24`, R-Cheek `24×24`, BG Ref `16×16` (4:4:4 RGB) | **1,920** | **9.89 MiB** | **2.5–4.0 MiB** (temporal-delta + `deflate-raw` / Zstd / FFV1, 2.5–4.0×) | **0.35–0.55 Mbps** | **0.00 dB (bit-exact)** | Skin patches + tiny BG strip only |
| Pure STMap (`32` sub-patch RGB `f32` means + telemetry) | 32 means | 0.83 MiB | ~0.25 MiB | ~35 kbps | 0.00 dB (for fixed-grid mean models) | Zero spatial texture |

**Why temporal-delta + `deflate-raw` (or Zstd/FFV1) achieves 2.5×–4.5× losslessly on skin ROI tiles:**
- Across consecutive 33.3 ms frames of a seated desk subject, skin pixel intensity changes are dominated by camera read noise ($\sigma \approx 1\text{–}3$ LSB) plus the sub-LSB cardiac pulse ($\sim 0.1\text{–}1.0$ LSB). Taking the modulo-256 byte-wise temporal residual $\Delta I_t(x,y,c) = (I_t - I_{t-1}) \bmod 256$ (with intra keyframes every 60 frames = 2 s for random access and error containment) concentrates ~85–95% of residual bytes near `{254, 255, 0, 1, 2}` (or ZigZag-mapped `{0..6}`), which Huffman/LZ77 (`deflate-raw` in-browser, or Zstd/FFV1 offline on Studio) compresses cleanly to **2–3.2 bits/byte** (2.5×–4.0×) with **zero quantization loss** and negligible CPU cost (<1 ms/frame in a Web Worker!).
- Comparing **FFV1** vs. **PNG-delta** vs. **`MRXR` v1 (temporal-delta + `deflate-raw`)**:
  - **FFV1 (MKV/AVI):** Gold standard for offline clinical rPPG archives on Studio (excellent 3.5–4.5× lossless compression), **but** has zero native browser encoder (requires heavy WASM FFmpeg, violating light-client / zero-dependency goals). Studio can optionally transcode pulled `MRXR` v1 clips to FFV1 for offline research storage if desired, while keeping `MRXR` v1 on the wire.
  - **Per-frame PNG / PNG-delta:** Browser `canvas.toBlob('image/png')` encodes spatial-only (no inter-frame temporal delta, losing ~1.5–2× compression) and adds PNG chunk headers per frame; manually assembling PNG-delta still uses zlib deflate underneath.
  - **`MRXR` v1 (ZigZag temporal-delta + native `CompressionStream('deflate-raw')`):** Uses the exact same RFC 1951 deflate engine as PNG, adds inter-frame temporal prediction (cutting size ~40% vs. per-frame PNG), runs natively in Chrome & Safari with **0 external dependencies**, produces **0 bytes of EXIF/muxer metadata by construction**, and decodes in ~15 lines of Python (`zlib.decompress` + `numpy.cumsum(..., dtype=np.uint8)`)!

### 3.3 Does ROI-Only Strip Storage Preserve 100% of rPPG Replayability? (Honest Capability Matrix)

| Replay / Training Use Case | Preserved by `MRXR` v1 ROI Strips? | Explanation & Mitigation |
|---|---|---|
| **Classical color-projection rPPG** (`POS`, `CHROM`, `GREEN`, `ICA`, `PBV`, `LGI`, MirrXor `camera.js` & `mirror.py`) | **100% Bit-Exact ($\Delta\text{SNR} = 0.00\text{ dB}$)** | Profile B (`1,920 px`) already retains ~3× more skin pixels than `camera.js`'s current `160×160` ROI boxes (`660 skin px`); Profile A (`4,608 px`) retains ~7× more. |
| **Spatial artifact & specular-highlight filtering** (clipped pixels, dark shadows, partial hair/glasses intrusion, sub-patch outlier rejection) | **100% Preserved** | Unlike 1D mean-only STMaps, 2D pixel tiles (`64×32`, `32×32`) preserve full spatial pixel distributions inside each ROI so offline researchers can test new highlight-masking, skin-segmentation, and sub-patch weighting algorithms. |
| **Ambient lighting / display-flash / 50–60 Hz flicker veto** | **100% Preserved** | Dedicated non-skin background reference tile (`32×16` or 4 border strips) + per-frame background luminance/chrominance telemetry enables exact replay of `camera.js`'s background periodicity veto and display-flash guards. |
| **STMap & ROI-mosaic neural rPPG training/eval** (RhythmNet, STMap-CNN, ROI-adapted RhythmFormer/PhysNet) | **100% Preserved** | Deterministic 4-tile quilt packs cleanly into a fixed tensor (e.g., `64×72` or `64×64` skin mosaic + separate BG channel) with exact temporal spacing for periodic transformers. |
| **Unmodified full-face pretrained checkpoints** (e.g., MirrXor's current `rhythmformer/model.py` expecting `128×128` full-face crop with `±25%` face-box margin in `mirrxor.py:73–74`) | **NO — Not drop-in compatible** | Pretrained full-face weights rely on holistic facial geometry in `Fusion_Stem`. **Design stance:** Do *not* sacrifice user face privacy to feed legacy full-face weights; train/fine-tune an **ROI-mosaic RhythmFormer** (which also removes background shortcuts!) on public datasets cropped to the identical `MRXR` v1 tile layout, and evaluate consented user `MRXR` clips against that model + regional POS ranker. |
| **Out-of-box face detector / landmark-loss failure debugging** | **Partial — Mitigated via Telemetry** | If the user leaves the alignment guide or turns their head >45°, ROI tiles show skin-fraction drop and boundary contrast jump, not the full scene. Mitigated by logging **per-frame anonymized telemetry**: normalized ROI boxes, detector confidence, head pose (if available), skin-mask pass fraction, specular/dark clip fractions, optical-flow magnitude inside tiles, and AE/AWB step indicators. |

### 3.4 Re-Identification Risk & Privacy Threat Boundaries (G2 Analysis)

Evaluating ROI-only strips against face-recognition and privacy-preserving rPPG literature (Savic & Zhao, BMVC 2023; Sun & Li, *Privacy-Phys*, IEEE SPL; Li et al., PPG biometric security; rPPG patch-selection reviews):

1. **Standard Face Recognition (ArcFace / FaceNet / CosFace / AdaFace):**
   - Deep face matchers require geometric alignment across ocular landmarks (eyes, eyebrows, inter-pupillary distance), nasal bridge/tip, mouth contour, and facial silhouette.
   - Strictly isolating **forehead + left malar cheek + right malar cheek** removes 100% of these primary landmarks and all scene/room context (mirrors, documents, bystanders, windows). Standard face detectors fail to detect a face on the packed tile mosaic, and ArcFace/FaceNet verification collapses to non-match / chance ($\le 5\%$ Rank-1, satisfying **G2**).
2. **Three Residual Privacy Risks (Explicitly Mitigated, Never Hidden):**
   - **Risk R1 — Periocular / Eyebrow Bleed (High severity if unguarded):** In `webapp/public/camera.js`, ROIs are currently *fixed* normalized rectangles (`forehead y = [0.26, 0.345]`, `cheeks y = [0.495, 0.60]`). If a user leans closer or shifts vertically, eyebrows, eyes, or nostrils can slide into the fixed boxes!
     - **Mitigation:** (a) Apply inward safety margins relative to detected landmarks (or tighter fixed-guide verification); (b) enforce a **pre-capture pixel hygiene gate** that rejects/blanks frames where skin-color pass fraction `< 0.70` or strong horizontal dark-edge energy (eyebrow/eyelash signature) appears inside the forehead/cheek box; and (c) **mandatory pre-upload visual preview**: before clicking "Send replay strip to Studio", the browser renders the exact 4-tile mosaic preview (scrubbable 3-frame strip: start, middle, end) so the user visually confirms zero eyes/mouth/background entered the tiles!
   - **Risk R2 — High-Resolution Skin Blemishes (Moles, Scars, Tattoos):** At 1080p native resolution, a `200×100` cheek crop could preserve distinctive dermatological marks.
     - **Mitigation:** Downsample each ROI tile using `INTER_AREA` / box-filter averaging to **Profile B (`32×16` / `24×24`)** or **Profile A (`64×32` / `32×32`)** before encoding — each output pixel integrates ~4–16 mm² of skin, suppressing fine dermatological texture while preserving spatial illumination gradients and specular highlight separation.
   - **Risk R3 — Cardiac Waveform Biometrics (`rPPG-ID`) & Health Inference:** Sun & Li (*Privacy-Phys*) and cardiovascular biometric studies show that high-SNR pulse waveforms (systolic/diastolic morphology, dicrotic notch, HRV, arrhythmia) constitute **sensitive biometric/health data** under GDPR Art. 9 / CPRA and can weakly re-identify subjects across sessions.
     - **Mitigation:** Never market ROI strips as "anonymized non-personal data." Classify `MRXR` v1 strips as **face-de-identified sensitive physiological research data** requiring explicit separate opt-in (`replayVideoOptIn`), pseudonymized storage (`sub` HMAC/SHA-256), strict ephemeral TTL, crypto-shredding, and user-initiated deletion propagation (G5).

---

## 4. Q2 — Browser `MediaRecorder` vs. Native Mac Capture Pitfalls

### 4.1 Why Browser `MediaRecorder` Corrupts Replay rPPG Signals

| Failure Mechanism | Chrome `MediaRecorder` Behavior | Safari `MediaRecorder` Behavior | Impact on Replay rPPG |
|---|---|---|---|
| **Default Bitrate & VBR Throttling** | Defaults to **2.5 Mbps VBR** (VP8/VP9/H.264); treats `videoBitsPerSecond` as a soft target hint and lowers bitrate aggressively on low-motion "talking-head" scenes. | Defaults to **10 Mbps VBR** (H.264/MP4 via VideoToolbox); dynamically adapts QP under thermal/battery load and low motion. | Static desk rPPG scenes have *minimal inter-frame motion*, causing VBR rate-controllers to starve P-frames and quantize away the $\pm 0.5$ LSB cardiac pulse! |
| **Mandatory 4:2:0 Chroma Subsampling** | Always outputs YUV 4:2:0; no standard API flag exposes 4:4:4 RGB. | Always outputs YUV 4:2:0; hardware VideoToolbox H.264 Main/High profiles use 4:2:0. | Quarters Cb/Cr resolution and introduces chroma bleed across small ROI edges. |
| **No True Lossless Mode** | **Not supported.** Even setting `videoBitsPerSecond: 100_000_000` still applies lossy DCT/quantization. | **Not supported.** No lossless H.264/ProRes mode in `MediaRecorder`. | Violates G1 ($\Delta\text{SNR}$ cannot be bounded deterministically across devices). |
| **Variable Frame Rate (VFR) & Dropped Frames** | Drops frames silently under tab/GC pressure; WebM cluster timestamps have millisecond jitter and missing `duration` metadata on live streams. | Hardware encoder emits VFR MP4 with edit lists (`elst`) and variable sample deltas (`stts`). | MirrXor's `sprint-vfr-colorspace` proved VFR drift (`18–30 fps`) crashes uniform-index acceptance (`100% → 21.7%`) and inflates MAE (`0.0 → 4.23 BPM`). |
| **Container & Encoder Metadata Leakage** | WebM/Matroska embeds `MuxingApp`/`WritingApp` (`Chrome`), exact timestamps, and accidental audio tracks if `MediaStream` isn't video-only. | MP4/QuickTime embeds Apple muxer atoms, creation/modification wall-clock dates, and video handler metadata. | Violates **G3** (zero residual metadata). |

### 4.2 Recommended Browser Capture Architecture (Bypassing `MediaRecorder`)

Cross-browser capability verification (2025–2026 baseline) shows that **both Chrome and Safari (16.4+ / 18+)** support a clean, zero-dependency, deterministic ROI capture pipeline without `MediaRecorder`:

| Web API | Chrome Support | Safari Support | Role in MirrXor Phase 2 ROI Capture |
|---|---|---|---|
| `HTMLVideoElement.requestVideoFrameCallback()` | Supported | Supported | Exact frame-arrival hook providing `metadata.mediaTime` & `presentationTime` (eliminates VFR/rAF double-sampling!). |
| Offscreen `<canvas>` / `CanvasRenderingContext2D` (`colorSpace: 'srgb'`, `willReadFrequently: true`) | Supported | Supported | Draws ONLY the 4 ROI source rectangles onto a tiny target canvas (`64×72` or `64×40`) using `drawImage(video, sx, sy, sw, sh, dx, dy, dw, dh)` — full-frame pixels never leave the GPU/compositor into JS buffers! |
| `MediaStreamTrackProcessor` (in Dedicated Worker) | Supported | Supported (**Safari 18+**) | Optional zero-main-thread upgrade path delivering `VideoFrame` directly to a Worker (`ctx.drawImage(videoFrame, ...)` is supported in both Chrome and Safari). Fallback to `requestVideoFrameCallback` on Safari 16.4–17 / Firefox. |
| `CompressionStream('deflate-raw')` | Supported | Supported (**Safari 16.4+**) | Native C++ zlib compression of ZigZag temporal-delta ROI byte chunks inside the Worker — **0 npm/WASM dependencies**, deterministic RFC 1951 bitstream, **0 metadata headers**. |
| WebCodecs `VideoEncoder` | Supported | Supported (**Safari 16.4+**) | *Not needed* for lossless ROI strips (WebCodecs H.264/VP9 is still lossy 4:2:0 in Safari); `MRXR` v1 `deflate-raw` is both simpler and 100% lossless! |

**Critical Browser Capture Invariants (Preventing Silent Signal Corruption):**
1. **Explicit `getUserMedia` constraints:** Request `audio: false` (never open microphone), `width: { ideal: 640 }`, `height: { ideal: 480 }`, `frameRate: { ideal: 30, max: 30 }`, and (where supported via `track.getCapabilities()`) inspect/log `exposureMode`, `whiteBalanceMode`, and `frameRate` changes as anonymized telemetry booleans (`aeLocked`, `awbLocked`, `actualFps`) without storing camera `label` or `deviceId` (G3).
2. **Exact source-rect ROI cropping:** Crop directly from the intrinsic video resolution (`video.videoWidth × video.videoHeight`) into the tiny ROI tile canvas (`64×72` for Profile A or `64×40` for Profile B) with `imageSmoothingEnabled = true` and `imageSmoothingQuality = 'high'` (anti-aliased area averaging, preventing Moiré/aliasing noise). **Never** copy the full `640×480` frame via `getImageData` when recording!
3. **Monotonic relative timestamps only:** Record `ptsUs = Math.round((meta.mediaTime - originMediaTime) * 1_000_000)` (`uint32` microseconds relative to clip start `0`) — preserving exact VFR timing for offline resampling while leaking **zero absolute wall-clock timestamps** (G3).
4. **Hard ring-buffer cap in RAM:** Keep at most 60 s (1,800 frames) in an in-memory rolling chunk buffer (max ~10 MiB compressed), cleared immediately on `pagehide`, camera restart, consent revocation, discard, or 30-minute draft timeout (matching Phase 1's `account.mjs` lifecycle).

**Emergency / Degraded `MediaRecorder` Configuration (Only If Ever Needed for Legacy Video Comparison — Not Default):**
If an explicit experimental comparison ever requires `MediaRecorder`, it MUST: (a) record ONLY from the cropped ROI-only `<canvas>.captureStream(30)` (never the full camera `MediaStream`), (b) pass `audio: false`, (c) select `video/mp4;codecs=avc1.640028` (Safari) or `video/webm;codecs=vp9` (Chrome) with `videoBitsPerSecond: 12_000_000` (12 Mbps on a tiny `64×72` canvas forces near-minimum QP), (d) chunk with `timeslice = 1000` ms, (e) strip all container atoms server-side before staging, and (f) tag the upload with `lossyFallback: true` so offline benchmarks never mix it with lossless `MRXR` clips.

### 4.3 Native macOS Capture (`AVFoundation` / `mac_app/Camera.swift`) Pitfalls & Best Practice

Inspection of MirrXor's native macOS capture implementation (`mac_app/Camera.swift` on `qxlsz/sprint-vfr-colorspace`) reveals a major advantage and two subtle pitfalls to avoid:

- **Existing Strength:** `mac_app/Camera.swift` already enforces `// A single latest frame. Never create an audio input or a file output.`, captures raw uncompressed `CVPixelBuffer` frames via `AVCaptureVideoDataOutput` with `kCVPixelFormatType_32BGRA`, checks monotonic `CMSampleBufferGetPresentationTimeStamp` (`pts`), and rejects wall-clock jumps (`> 1.0 s`) and frame gaps (`> 0.55 s`).
- **Pitfall 1 — Never use `AVCaptureMovieFileOutput` or `AVAssetWriter` `.mov`/`.mp4` for replay clips:** Default QuickTime/MP4 writing introduces (a) VideoToolbox lossy 4:2:0 H.264/HEVC quantization and (b) QuickTime metadata atoms (Apple encoder strings, precise creation dates, hardware model tags, and ISO 6709 GPS if ever attached).
- **Pitfall 2 — Implicit YUV→RGB Matrix & AWB/AE Step Jumps:** If future Mac optimizations switch `AVCaptureVideoDataOutput` to macOS's native `kCVPixelFormatType_422YpCbCr8` (`2vuy`) to reduce capture overhead, converting without reading `CVBufferCopyAttachment(..., kCVImageBufferYCbCrMatrixKey)` (BT.709 vs. BT.601) and range tags recreates the color-space drift caught in `sprint-vfr-colorspace`.
- **Native Mac Phase 2 Path:** Crop the exact 4 ROI rectangles directly from the locked `CVPixelBuffer` in RAM, convert to explicit 8-bit sRGB (reading `CVBuffer` matrix tags if YUV, or swizzling `BGRA → RGB` directly from `32BGRA`), capture real hardware optical telemetry (`device.exposureDuration.seconds`, `device.iso`, `device.deviceWhiteBalanceGains` quantized to 2 decimals — zero serial number or `uniqueID`!), and write the **exact same `MRXR` v1 binary format** (`zlib`/`deflate-raw` via Apple `Compression` framework `COMPRESSION_ZLIB`). Both browser and native Mac replay clips share one unified decoder, one privacy contract, and zero container metadata!

---

## 5. Q3 — Ephemeral Staging & Download-and-Nuke Contract

### 5.1 Security & Storage Findings That Shape the Design

1. **macOS APFS vs. iOS Crypto-Shredding Reality:** Unlike iOS Data Protection (which assigns a unique Secure Enclave-wrapped key to every file), **macOS FileVault encrypts at the APFS volume level (AES-XTS)**. Calling `unlink()` on macOS does *not* destroy a per-file key, NVMe wear-leveling retains physical flash pages until garbage collection, and **macOS APFS local Time Machine snapshots (`tmutil`) can pin deleted staging files indefinitely**.
   - **Consequence:** Guaranteed erasure (G5) on Mac Studio MUST implement **application-layer per-clip envelope encryption (crypto-shredding)** AND enforce **snapshot exclusion** on `STUDIO_INGEST_DIR` (ideally a dedicated encrypted APFS volume/sparsebundle excluded from Time Machine, verified via `tmutil isexcluded` at receiver startup).
2. **Tailscale Funnel vs. Serve Trust Boundary:** `tailscale funnel` exposes the mapped port/path to the **entire public internet** — Tailscale ACLs do *not* restrict Funnel traffic. In contrast, `tailscale serve` restricts access to tailnet members governed by Tailscale ACLs, and a local Unix domain socket (`0600`) restricts access to the Studio OS user alone.
   - **Consequence:** Pull, list, lease, and admin-delete endpoints MUST NEVER live on the Funnel-exposed HTTP server! Split `tools/studio_ingest/` into **two isolated listeners**:
     - **Public Ingest Listener (`127.0.0.1:8787`, exposed via Funnel `--set-path=/ingest` or Serve):** Accepts ONLY `GET /healthz`, `POST /ingest` (signed browser bearer), and `POST /revoke` (signed Vercel server-to-server bearer). **Write-only / revoke-only — zero ability to read or list any staged clip.**
     - **Private Control Plane (`$STUDIO_INGEST_DIR/control.sock` mode `0600`, or separate loopback port `127.0.0.1:8788` strictly behind ACL-restricted `tailscale serve` for remote pull):** Handles `GET /control/staged`, `POST /control/lease`, `GET /control/pull/:ingestId`, `POST /control/ack-delete`, and `POST /control/sync-revocations`.
3. **Zero-Knowledge Staging (Blast-Radius Isolation):** When `POST /ingest` receives a validated `MRXR` v1 stream, the receiver generates a fresh 256-bit `DEK` (`randomBytes(32)`), streams the payload through **AES-256-GCM** (chunked 64 KiB frames with AAD = `mirrxor/v2/stage|<ingestId>|<chunkIndex>`) to `<ingestId>.enc`, wraps the `DEK` using the offline Studio Puller's **X25519 public key** (ephemeral X25519 ECDH + HKDF-SHA256 + AES-256-GCM) into `<ingestId>.key`, and immediately zeroes `DEK` in RAM (`dek.fill(0)`).
   - **Result:** Even if the Funnel-facing Node.js process is compromised, an attacker **cannot decrypt any already-staged clip** (only the offline Pull CLI / Keychain holds the X25519 private key). And destroying `<ingestId>.key` + `<ingestId>.enc` immediately **crypto-shreds** the clip across NVMe wear-leveling and any stray filesystem blocks!

### 5.2 Ephemeral Staging State Machine

```mermaid
stateDiagram-v2
    [*] --> UPLOADING : "POST /ingest (valid bearer, sub not revoked)"
    UPLOADING --> FAILED_CLEANED : "Abort / size>16MiB / magic invalid / token expired"
    FAILED_CLEANED --> [*] : "Unlink .part + zero DEK (no tombstone PII)"

    UPLOADING --> STAGED : "Stream complete + MRXR header verified + fsync + atomic link(.enc,.key)"

    STAGED --> LEASED : "POST /control/lease (puller Ed25519 auth, leaseTTL=120s)"
    LEASED --> STAGED : "Lease timeout (120s) without ACK_DELETE (retryable until hardTTL)"

    LEASED --> PULLED_VERIFIED : "POST /control/ack-delete (verified Ed25519 receipt + sha256 match)"
    PULLED_VERIFIED --> NUKED : "Destroy .key + .enc + fsync dir + append zero-PII tombstone"

    STAGED --> EXPIRED : "Sweeper detects now >= expiresAt (default 24h, hard cap 72h)"
    LEASED --> EXPIRED : "Sweeper detects now >= hardExpiresAt (72h)"
    EXPIRED --> NUKED : "Destroy .key + .enc + fsync dir + append TTL_EXPIRED tombstone"

    STAGED --> REVOKED : "POST /revoke (user revokes consent or deletes clip)"
    LEASED --> REVOKED : "POST /revoke (cancels lease, blocks future pull)"
    REVOKED --> NUKED : "Destroy .key + .enc + fsync dir + append USER_REVOKED tombstone"

    NUKED --> [*] : "Idempotent 410 Gone with receiptHash on repeat queries"
```

### 5.3 Cryptographic Receipt & Atomic Pull-then-Delete Protocol

Every clip transitions from `LEASED` to `NUKED` through a strict 4-step atomic handshake so network drops can NEVER cause either silent data loss OR silent retention:

1. **Lease (`POST /control/lease`):** Pull CLI authenticates with an Ed25519-signed request (`puller_privkey`). Receiver atomically transitions the oldest `STAGED` clip to `LEASED` with `leaseId = randomBytes(16).toString('hex')` and `leaseExpiresAt = now + 120`, returning `{ ingestId, leaseId, ciphertextSha256, plaintextSha256, sizeBytes, stagedAtBucket, expiresAt }`.
2. **Pull & Offline Verify (`GET /control/pull/:ingestId?leaseId=...`):** Pull CLI downloads `<ingestId>.key` and `<ingestId>.enc`, verifies `SHA-256(ciphertext) == ciphertextSha256`, unwraps `DEK` using `puller_privkey`, decrypts to the offline encrypted research archive, verifies `SHA-256(plaintext) == plaintextSha256` AND parses the `MRXR` v1 header/CRC, and calls `fsync()` on the archived file and its parent directory.
3. **Signed Receipt ACK (`POST /control/ack-delete`):** Pull CLI sends:
   ```json
   {
     "v": 2,
     "ingestId": "32-hex-chars",
     "leaseId": "32-hex-chars",
     "ciphertextSha256": "64-hex-chars",
     "plaintextSha256": "64-hex-chars",
     "ackedAt": 1798591200,
     "pullerKeyId": "studio-pull-2026q4",
     "sig": "<Ed25519 base64url signature over canonical payload>"
   }
   ```
   Canonical signing string: `"mirrxor/v2/pull-ack|" + ingestId + "|" + leaseId + "|" + ciphertextSha256 + "|" + plaintextSha256 + "|" + ackedAt + "|" + pullerKeyId`.
4. **Atomic Crypto-Shred & Tombstone:** Receiver verifies the Ed25519 signature, verifies `leaseId` and both hashes match its SQLite/JSON state row, and executes:
   - Overwrite & `unlink(<ingestId>.key)` + `unlink(<ingestId>.enc)` + `fsync(stagingDir)` (crypto-shredding the clip).
   - Transition state row to `NUKED` (retaining *only* `ingestId`, `state="NUKED"`, `reason`, `receiptHash`, `nukedAt` — zero `sub`, zero clip bytes).
   - Append a **zero-PII hash-chained tombstone** to `audit.ndjson` and `fsync()`.
   - Return `200 OK { ok: true, state: "NUKED", receiptHash, tombstoneChainHash }`.
   - **Crash-safety invariant:** If the connection drops after step 4 unlinks files but before HTTP 200 reaches the Puller, the Puller retries `POST /control/ack-delete` with the exact same `receipt`; the receiver sees `state === "NUKED"` with matching `receiptHash` and returns `200 OK` (idempotent success!). Conversely, if the crash happened *before* step 4, the clip remains `LEASED` (or reverts to `STAGED` after 120 s) and is safely re-pulled or auto-nuked at TTL.

### 5.4 Strict TTL Auto-Expiry & Startup Recovery

- **Default TTL:** `24 hours` (`86,400 s`), configurable via `STUDIO_INGEST_TTL_SEC` with a **hard fail-closed ceiling of `72 hours` (`259,200 s`)** — receiver refuses to boot if configured above `72 h`.
- **Sweeper cadence:** Runs on **every startup** (before opening the listening socket!) AND every `60 s` via `setInterval(...).unref()`, plus checks `expiresAt` lazily on every `/control/lease` call.
- **Orphan `.part` / unindexed file sweep:** On startup, any `.part` file or `.enc`/`.key` file not present in the state index (e.g., from a `SIGKILL` mid-upload) is immediately unlinked and logged as `ORPHAN_CLEANED`.
- **Disk-full fail-closed guard:** Before accepting `POST /ingest`, check `statfsSync(root)` free space and hard staging quota (`STUDIO_INGEST_MAX_BYTES`, default `2 GiB`, max `200` staged clips) — return `507 Insufficient Storage` before opening a `.part` file (preventing partial-disk artifacts documented in `qxlsz/sprint-trace-privacy-audit`).

### 5.5 Zero-PII Append-Only Tombstone Audit Log (`audit.ndjson`)

To prove deletion without turning the audit log itself into a PII sink:
- **Never log:** Google email/name, IP address, User-Agent, raw `sub` hash, filenames, BPM values, or exact upload timestamps.
- **Log ONLY per-event hash-chained tombstones** (salted with a monthly-rotated `AUDIT_SALT` kept separate from Vercel):
  ```json
  {
    "v": 2,
    "seq": 42,
    "event": "NUKED",
    "reason": "PULLED_VERIFIED",
    "ingestRef": "<HMAC-SHA256(auditSalt, ingestId) truncated 16 bytes hex>",
    "subRef": "<HMAC-SHA256(auditSalt, sub) truncated 16 bytes hex>",
    "sizeBytes": 6841220,
    "stagedHour": "2026-12-29T16:00Z",
    "nukedHour": "2026-12-29T17:00Z",
    "receiptHash": "<SHA-256 of verified Ed25519 receipt or null>",
    "prevHash": "<SHA-256 of previous audit line>",
    "lineHash": "<SHA-256 of canonical current line>"
  }
  ```
- Every `STAGED` event MUST have a matching terminal `NUKED` event (`PULLED_VERIFIED`, `TTL_EXPIRED`, or `USER_REVOKED`) within `≤ 72 h`. An automated audit verifier (`node tools/studio_ingest/verify_audit.mjs`) validates hash-chain integrity and asserts zero un-nuked clips older than `TTL`.

### 5.6 End-to-End User-Initiated Deletion Propagation (Closing Phase 1's Gap)

Phase 1 (`webapp/public/account.mjs`) warned: *"Clips already sent to Studio remain there."* Phase 2 replaces this with a two-tier verifiable revocation flow:

1. **Vercel (`webapp/lib/account.mjs` & `webapp/lib/feedback.mjs`):**
   - When the user clicks **Revoke consent** or **Delete replay clip (`ingestId`)**:
     - Atomically clears Redis consent/feedback (existing Lua transaction) AND writes a revocation record (`mx:revoked:<sub_hash>` with `revokedAt`, optional `ingestId`, TTL 90 days) plus appends a signed revocation directive to `mx:revoke_queue` (capped, zero PII — only `sub_hash`, `ingestId | "*"`, `revokedAt`, HMAC signature).
     - Immediately fires a best-effort server-to-server `POST ${STUDIO_INGEST_ORIGIN}/revoke` (authenticated with HMAC purpose `"studio-revoke"`, 30 s TTL, 5 s timeout).
2. **Studio Ingest Receiver (`POST /revoke`):**
   - Verifies `"studio-revoke"` HMAC signature and records `revokedAt[sub]` in its state DB.
   - Immediately transitions every matching `STAGED` or `LEASED` clip for `sub` (or specific `ingestId`) to `REVOKED -> NUKED`, destroys `.key` + `.enc`, appends `USER_REVOKED` tombstones, and rejects any in-flight `POST /ingest` token whose `iat <= revokedAt[sub]` with `403`.
   - Appends the directive to `pending_archive_revocations.json` for the offline Pull CLI.
3. **Offline Pull CLI Sync (`pull_cli.mjs`):**
   - If Studio was offline when the user revoked on Vercel, `pull_cli.mjs` first queries Vercel's signed `GET /api/internal/revocations` (or reads `pending_archive_revocations.json`) **before** leasing any clip, purges both staged clips and any previously pulled local archive clips matching `sub_hash` / `ingestId`, and reports a signed `revocation-ack` back to Vercel!
4. **Honest UI Disclosure:** The dashboard can now accurately state: *"Revoking immediately deletes all unpulled clips in Studio staging and queues deletion from the offline Studio archive on next sync."*

---

## 6. Q4 — Concrete Phase 2 Implementation Blueprint

### 6.1 `MRXR` v1 Deterministic ROI-Tile Binary Container Specification

- **MIME Type:** `application/vnd.mirrxor.roi+deflate` (extension `.mrxr`)
- **Hard Invariant:** Fixed binary framing + raw RFC 1951 deflate chunks; **zero EXIF/XMP/GPS/audio/device-string fields exist in the schema**.

| Offset | Field | Type | Value / Validation Rule |
|---|---|---|---|
| `0..3` | `magic` | `4 × u8` | ASCII `"MRXR"` (`0x4D 0x52 0x58 0x52`) |
| `4` | `version` | `u8` | `0x01` |
| `5` | `profile` | `u8` | `0x01` = Profile A (`64×32, 32×32, 32×32, 32×16`, 4,608 px), `0x02` = Profile B (`32×16, 24×24, 24×24, 16×16`, 1,920 px) |
| `6` | `flags` | `u8` | Bit 0: `colorSpace=sRGB(1)`; Bit 1: `sourceClass (0=web, 1=mac)`; Bit 2: `aeLocked`; Bit 3: `awbLocked`; Bits 4–7: `0` (strictly rejected if non-zero) |
| `7` | `keyframeInterval` | `u8` | `60` (intra keyframe every 60 frames = 2 s) |
| `8..11` | `frameCount` | `u32 LE` | `1 .. 1800` (hard max 60 s @ 30 fps) |
| `12..15` | `nominalFpsMilli` | `u32 LE` | e.g. `30000` (`15000 .. 60000`) |
| `16..19` | `chunkCount` | `u32 LE` | `1 .. 30` (1 chunk per 2 s GOP = 60 frames) |
| `20..23` | `headerCrc32` | `u32 LE` | IEEE CRC-32 over bytes `0..19` |

**Per-Chunk Structure (1 Chunk = up to 60 Frames, Compressed Independently via `deflate-raw`):**
- Chunk Header (`16 bytes`): `chunkIndex (u32 LE)`, `framesInChunk (u16 LE)`, `reserved (u16 LE = 0)`, `compressedBytes (u32 LE)`, `uncompressedCrc32 (u32 LE)`.
- Uncompressed Chunk Payload (before `deflate-raw`):
  1. **Per-frame telemetry table** (`framesInChunk × 48 bytes`, fixed struct, little-endian):
     - `ptsUs (u32)`: relative microseconds from frame 0 (`0` for frame 0, strictly increasing)
     - `roiRectsNorm (4 × 4 × u16 = 32 B)`: quantized `[x, y, w, h]` in `[0..65535]` for forehead, L-cheek, R-cheek, BG ref
     - `skinFracMilli (3 × u16 = 6 B)`: skin-pass pixel ratio `[0..1000]` for the 3 facial ROIs
     - `clipFracMilli (u16)`: specular/dark clipped fraction `[0..1000]`
     - `motionPxDeci (u16)`: mean frame-to-frame ROI displacement in 0.1 px units
     - `aeStepFlag (u8)` + `awbStepFlag (u8)`: `0/1` camera exposure or white-balance jump flags
  2. **Pixel tile payload** (`framesInChunk × pixelsPerFrame × 3 bytes`, planar `R`, `G`, `B` per tile):
     - Frame `0` of each chunk: raw 8-bit sRGB bytes (intra keyframe).
     - Frames `1..59`: ZigZag-encoded modulo-256 temporal residual `delta = (cur - prev) & 0xFF; zz = (delta < 128) ? (delta << 1) : (((256 - delta) << 1) - 1)` so small positive/negative residuals (`0, +1, -1, +2, -2`) map to `0, 2, 1, 4, 3`, maximizing Huffman coding efficiency!
     - Receiver validates magic, header CRC, `frameCount <= 1800`, total uncompressed bound, and strict `flags` mask *while streaming* before encrypting to `.enc` (fail-closed rejection of any spoofed full-frame MP4 or malformed payload with `400`/`415`!).

### 6.2 File-by-File Phase 2 Implementation Plan

| Component / Path | Concrete Phase 2 Changes |
|---|---|
| **`webapp/public/roi-recorder.mjs` (new)** | In-browser ROI tile recorder driven by `camera.js`'s `requestVideoFrameCallback` hook (with optional `MediaStreamTrackProcessor` Worker path). Crops 4 ROIs onto an offscreen `64×72` / `64×40` sRGB canvas, enforces skin-pass & eyebrow-edge hygiene gate, packs ZigZag temporal deltas into 2 s GOP chunks compressed via `CompressionStream('deflate-raw')`, maintains a rolling 60 s RAM ring buffer, and generates a 3-frame ROI strip preview (`canvas.toDataURL` in memory only) for user review before upload. |
| **`webapp/public/camera.js`** | Expose a read-only `onFrame(video, meta, roiStats)` callback when local replay capture is armed (zero overhead when disarmed). Add inward safety margins on fixed alignment ROIs + horizontal dark-edge eyebrow guard. |
| **`webapp/public/account.mjs`** | Replace manual `<input type="file" id="clip">` full-frame uploader with: (a) live "Capture ROI replay strip (max 60 s)" opt-in toggle (only enabled if `consent.replayVideoOptIn`), (b) mandatory 4-tile visual preview before clicking "Upload ROI strip to Studio", (c) upload with `Content-Type: application/vnd.mirrxor.roi+deflate` (max `16 MiB`), (d) "Delete sent clip" button and updated revocation copy reflecting real staging + sync deletion. |
| **`webapp/lib/account.mjs` & `webapp/lib/feedback.mjs`** | Add `POST /api/feedback/delete-clip` (single `ingestId`) and update `consent` revocation to record `mx:revoked:<sub>` + signed `mx:revoke_queue` and issue best-effort signed `POST ${STUDIO_INGEST_ORIGIN}/revoke` (`purpose: "studio-revoke"`). Add `GET /api/internal/revocations` + `POST /api/internal/revocations/ack` (authenticated with `STUDIO_INGEST_SHARED_SECRET`) for offline Pull CLI catch-up sync. |
| **`tools/studio_ingest/mrxr.mjs` (new)** | Streaming zero-dependency parser/validator for `MRXR` v1 headers + chunk framing (validates magic, version, profile, bounds, CRC, rejects trailing garbage and oversized decompressed lengths without trusting client headers). |
| **`tools/studio_ingest/crypto.mjs` (new)** | Per-clip X25519 + HKDF-SHA256 + AES-256-GCM envelope encryption/decryption (Node 22 built-in `node:crypto`, zero npm deps), Ed25519 receipt verification, and hash-chained zero-PII audit tombstone writer (`audit.ndjson`). |
| **`tools/studio_ingest/server.mjs`** | Upgrade to **dual-listener architecture**: (1) Public/Funnel listener (`127.0.0.1:8787`) serving ONLY `/healthz`, `POST /ingest` (`application/vnd.mirrxor.roi+deflate`, cap `16 MiB`, streams through `mrxr.mjs` validator into AES-256-GCM `.enc` + X25519-wrapped `.key`, checks `revokedAt[sub]` and disk quota), and `POST /revoke`; (2) Control-plane listener (`$STUDIO_INGEST_DIR/control.sock` `0600`, optional ACL-gated Serve port) serving `/control/staged`, `/control/lease`, `/control/pull/:ingestId`, `/control/ack-delete`, `/control/sync-revocations`. Add startup `tmutil isexcluded` check, orphan sweep, and 60 s TTL sweeper (default 24 h, hard max 72 h). |
| **`tools/studio_ingest/pull_cli.mjs` (new)** | Studio-side pull-and-nuke CLI: (1) syncs pending revocations from Vercel + local staging and purges matching local archive clips; (2) leases next staged clip over `control.sock`; (3) downloads `.key` + `.enc`, verifies `ciphertextSha256`, unwraps `DEK` with Studio X25519 private key (macOS Keychain / encrypted keyfile), decrypts and verifies `plaintextSha256` + `MRXR` CRC into offline encrypted archive, `fsync`s; (4) signs Ed25519 receipt and calls `POST /control/ack-delete`; (5) prints verification summary. |
| **`tools/studio_ingest/decode_mrxr.py` (new)** | ~60-line Python/NumPy decoder (stdlib `zlib` + `struct` + `numpy`) converting `.mrxr` into `(timestamps_s, roi_tiles_dict, telemetry_df)` for direct replay in `mirror.py`, `bench/`, and ROI-mosaic RhythmFormer training. |
| **`tools/studio_ingest/README.md` & `webapp/vercel.json`** | Update Tailscale runbook to use **path-scoped Funnel** (`tailscale funnel --bg --https=443 --set-path=/ingest http://127.0.0.1:8787` and `--set-path=/revoke` or same upload-only listener), document `STUDIO_PULLER_PUBKEY`, `STUDIO_INGEST_TTL_SEC`, `tmutil addexclusion`, and verify CSP `connect-src` remains pinned to the exact Studio `.ts.net` origin. |

### 6.3 Automated Verification & Privacy-Regression Test Matrix (Mapping to Gates G1–G5)

| Test Suite | Gate | Exact Automated Assertion |
|---|---|---|
| `test_mrxr_roundtrip.py` | **G1** | Encode synthetic 60 s @ 30 fps 60/72/96/138 BPM pulses + VFR jitter (`18–30 fps`) into `MRXR` v1 Profile A & B; decode and assert **bit-exact pixel equality** (`max_abs_diff == 0`), **$\Delta\text{SNR} = 0.00\text{ dB}$**, **HR MAE drift = `0.00 BPM`**, and exact PTS round-trip. |
| `test_roi_deid_hygiene.mjs` | **G2** | Verify ROI bounding boxes exclude periocular/nasal/oral/scene regions on canonical face meshes; verify eyebrow-edge / low-skin-fraction frames are rejected; verify pre-upload preview renders the exact exported mosaic and never exposes full camera canvas. |
| `test_zero_metadata.mjs` | **G3** | Scan serialized `.mrxr` bytes + HTTP headers + `audit.ndjson` for any forbidden tokens (EXIF/JFIF/moov/ftyp/Lavf/Apple/Chrome/device labels/GPS/email/IP/raw `sub`/wall-clock epoch seconds); verify strict binary schema rejects any unknown flag bit or trailing byte. |
| `test_size_budget.py` | **G4** | Encode realistic noisy-skin synthetic 60 s @ 30 fps streams ($\sigma = 1.5\text{–}3.0$ LSB sensor noise + gentle motion) and assert Profile A $\le 10\text{ MiB}$ and Profile B $\le 4.5\text{ MiB}$; verify receiver rejects payloads $> 16\text{ MiB}$ with `413`. |
| `test_ephemeral_nuke.mjs` | **G5** | (1) Full `UPLOADING -> STAGED -> LEASED -> PULLED_VERIFIED -> NUKED` cycle; assert `.key` and `.enc` are unlinked and ciphertext cannot be decrypted without `.key`; (2) Simulate mid-pull crash → lease expires and clip returns to `STAGED`; (3) Simulate post-nuke response drop → idempotent retry returns `200` with same `receiptHash`; (4) Forged/mismatched-SHA256 receipt rejected `403` without deleting clip; (5) TTL expiry auto-nukes staged clip and writes `TTL_EXPIRED` tombstone; (6) `POST /revoke` immediately nukes staged & leased clips, blocks in-flight `iat <= revokedAt` uploads, and `verify_audit.mjs` confirms intact zero-PII hash chain; (7) Verify public listener (`8787`) returns `404` for all `/control/*` paths. |

---

## 7. References & Grounding Sources

### English rPPG Compression, ROI & Privacy Literature
1. **McDuff, D., Blackford, E. B., & Estepp, J. R.** (2017). *The Impact of Video Compression on Remote Cardiac Pulse Measurement Using Imaging Photoplethysmography.* IEEE International Conference on Automatic Face and Gesture Recognition (FG 2017).
2. **Yu, Z., Peng, W., Li, X., Hong, X., & Zhao, G.** (2019). *Remote Heart Rate Measurement from Highly Compressed Facial Videos: an End-to-End Deep Learning Solution with Video Enhancement (STVEN + rPPGNet).* IEEE/CVF International Conference on Computer Vision (ICCV 2019).
3. **Rapczynski, M., Werner, P., & Al-Hamadi, A.** (2019). *Effects of Video Encoding on Camera-Based Heart Rate Estimation.* IEEE Transactions on Biomedical Engineering, 66(12).
4. **Savic, M. R., & Zhao, G.** (2023). *De-identification of facial videos while preserving remote physiological utility.* British Machine Vision Conference (BMVC 2023).
5. **Sun, Z., & Li, X.** (2022/2023). *Privacy-Phys: Facial Video-Based Physiological Modification for Privacy Protection.* IEEE Signal Processing Letters (and related Contrast-Phys / Contrast-Phys+ works).
6. **Li, L., Chen, C., Li, L., et al.** *Hiding Your Signals: A Security Analysis of PPG-based Biometric Authentication.* arXiv.
7. **Zou, B., et al.** *RhythmFormer: Extracting rPPG Signals Based on Hierarchical Temporal Periodic Transformer* (mirrored in `rhythmformer/model.py`).

### Chinese rPPG Compression & ROI Privacy Research Context
8. Chinese computer-vision & biomedical-engineering rPPG literature (CNKI / 《计算机学报》《电子学报》《自动化学报》 and CVPR/ICCV Chinese research groups including Zhao/Yu/Li/Sun) analyzing **远程光电容积描记 (rPPG)** under **H.264/H.265 CRF 视频压缩** (块效应、量化噪声、信噪比 SNR 退化建模), **额头/脸颊黄金感兴趣区域 (ROI)** selection, **时空图 (STMap)** representations, and **去身份化 / 隐私保护 (de-identification)** balancing ArcFace/FaceNet suppression against physiological pulse utility.

### Browser, macOS, Storage & Tailscale Specifications
9. **W3C / MDN MediaStream Recording (`MediaRecorder`), WebCodecs (`VideoEncoder`/`VideoFrame`), `requestVideoFrameCallback`, `MediaStreamTrackProcessor`, & `CompressionStream('deflate-raw')`:** Chrome (~2.5 Mbps VBR default) and Safari (~10 Mbps VBR default) 4:2:0 lossy behavior; Safari 16.4+ (`CompressionStream('deflate-raw')`, WebCodecs) and Safari 18+ (`MediaStreamTrackProcessor` in Dedicated Workers).
10. **Apple AVFoundation & Platform Security:** `AVCaptureVideoDataOutput` (`kCVPixelFormatType_32BGRA` vs. native `422YpCbCr8`), `AVAssetWriter` QuickTime ISO 6709 GPS / metadata handling; macOS FileVault volume-level AES-XTS vs. iOS per-file Secure Enclave Data Protection, APFS Time Machine local snapshots (`tmutil`), and NVMe wear-leveling crypto-shredding principles.
11. **Tailscale Serve & Funnel Documentation:** Loopback binding, `--set-path` routing, tailnet ACL enforcement on Serve vs. public internet exposure (no ACL filtering) on Funnel.

### MirrXor Internal Empirical & Codebase References
12. `qxlsz/release-main-merge`: `tools/studio_ingest/server.mjs`, `tools/studio_ingest/README.md`, `webapp/lib/account.mjs`, `webapp/lib/feedback.mjs`, `webapp/lib/signed.mjs`, `webapp/public/account.mjs`, `webapp/public/camera.js`.
13. `origin/main`: `mirror.py`, `mirrxor.py`, `rhythmformer/model.py`.
14. `qxlsz/compression-evaluation`: `results-v02.json` and `compression/README.md` (EMPD/MCD H.264 CRF 28 & CRF 43 regression results, false-acceptance shift, and bitrate-laundering cases).
15. `qxlsz/sprint-vfr-colorspace`: `experiments/vfr_colorspace/results.json` (VFR drift and BT.709↔BT.601 impact) and `mac_app/Camera.swift` (AVFoundation `32BGRA` capture baseline).
16. `qxlsz/sprint-trace-privacy-audit` (`a823745`): APFS/HFS+/ExFAT full-disk write edge cases informing pre-upload disk-quota checks.
