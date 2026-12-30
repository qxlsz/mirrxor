# MirrXor · Browser and macOS Lightweight Face ROI Tracking & Multi-Face Lock Study
# MirrXor · 浏览器与 macOS 轻量级人脸 ROI 追踪及多人脸锁定工程架构研究

**Status:** Preregistration locked prior to live web search (research-value-loop phase 1).  
**Date:** 2026-12-29 (Pacific time)  
**Branch:** `qxlsz/sprint-lightweight-face-roi` (based on `origin/main` @ `adadbb6`)  
**Scope:** Strictly offline, zero-telemetry, self-hosted face & forehead/cheek ROI tracking architecture study for `mirrxor.com` (browser under strict CSP) and `MirrXor.app` (macOS Apple Silicon Vision / CoreML). Pure engineering & literature research only — no production code edits, no model downloads, no local builds or heavy compute.

---

## 0. Verified Repository Baseline (Pre-Search Ground Truth)

Before conducting any external search, the following two MirrXor bottlenecks were directly verified in the repository at `adadbb6` and `v0.11` (`2c976d4`):

1. **Browser (`mirrxor.com`) static guide-box bottleneck (`webapp/public/camera.js`, `webapp/vercel.json`):**
   - `webapp/public/camera.js` performs **zero face detection** and samples three fixed static boxes in intrinsic video coordinates on a `160×160` 2D canvas: `rois = [[.445,.26,.11,.085], [.383,.495,.075,.105], [.542,.495,.075,.105]]` (forehead + left/right cheeks), forcing users to sit rigidly centered.
   - Its per-pixel validity heuristic (`r>=250 || g<25 || b<15 || r<=g || r<=b+5`, requiring $\ge 70\%$ passing pixels per box) cannot verify face presence and risks disproportionately rejecting darker skin tones (FST V–VI / MST 7–10) in dim indoor lighting.
   - Production CSP in `webapp/vercel.json` is strictly:
     `default-src 'self'; connect-src 'self'; script-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'`
     (with `Cross-Origin-Opener-Policy: same-origin`, **no** `Cross-Origin-Embedder-Policy`, **no** `'unsafe-eval'`, and currently **no** `'wasm-unsafe-eval'`).
   - By contrast, the legacy standalone prototype `browser/site/app.js` uses OpenCV.js Haar cascade (`haarcascade_frontalface_default.xml`), which requires `'unsafe-eval'` in `browser/site/index.html`, ships a multi-megabyte OpenCV WASM payload, and immediately aborts on `faces.size() > 1`.

2. **macOS (`MirrXor.app`) & offline pipeline `multiple_faces` bottleneck (`macpulse/stream.py`, `pulse/video.py`, `mac_app/Camera.swift`, `v11/README.md` @ `2c976d4`):**
   - `macpulse/stream.py` and `pulse/video.py` run OpenCV CPU Haar cascade (`haarcascade_frontalface_default.xml`, `scaleFactor=1.15`, `minNeighbors=5`, `minSize=(30,30)`) every `0.24 s` (~4.17 Hz) on a 360px-max grayscale frame, with fixed fractional face-box offsets `REGIONS = [(0.28,.13,.72,.30), (.15,.55,.41,.72), (.59,.55,.85,.72)]`.
   - Any single detection tick returning `len(faces) > 1` sets `flags.add("multiple_faces")`, clears `self.box = None`, and immediately invalidates the entire 20-second window (`_invalidate`).
   - In `v0.11` BloodTorch diagnostics (`2c976d4`, `v11/README.md`), **122 of 154 structural failures on FIT carried the `multiple_faces` flag** (`"Treat 122 of the 154 structural failures as a face detection question. They carry a multiple_faces flag, and the current lock allows no reading there."`).
   - `mac_app/Build.command` already compiles native Swift directly for Apple Silicon (`swiftc -O -emit-library -target arm64-apple-macos15.0 ... -o .private/Camera.dylib mac_app/Camera.swift`) and runs inside `mac_app/offline.sb` (zero network access). This gives `MirrXor.app` a direct native path to Apple's `Vision` framework on the live `CVPixelBuffer` with zero third-party weights.

---

## 1. Preregistered Protocol (Locked Before Search)
## 1. 预注册研究方案（检索前锁定）

> [!IMPORTANT]
> This section is committed and pushed to `origin/qxlsz/sprint-lightweight-face-roi` **before** running any web or literature search. In the completed architecture brief, Section 1 will remain verbatim so every gate, hypothesis, and quantitative prediction can be transparently audited against live-verified English and Chinese primary sources.

### 1.1 Preregistered Research Questions / 预注册研究问题

- **RQ1 — Browser (`mirrxor.com`) Offline Face & ROI Tracking Stack under Strict CSP:**  
  Among strictly self-hosted, zero-telemetry browser options — (a) Web Shape Detection API `FaceDetector`, (b) self-hosted MediaPipe Tasks Vision (`FaceDetector` BlazeFace & `FaceLandmarker` WASM), (c) tiny self-hosted ONNX/WASM detectors (**YuNet**, **UltraFace**, **BlazeFace-TFLite/ONNX**, **pico.js / LBF**), and (d) hybrid detect-then-track pipelines (sparse face/landmark detection at 2–5 Hz paired with per-frame KLT optical flow / NCC template / skin-ROI tracking at 30 Hz) — which options satisfy MirrXor's payload ($\le 2\text{ MB}$), latency ($\le 8\text{ ms/frame}$), cross-browser compatibility (Chrome/Edge, Safari macOS/iOS, Firefox), and strict CSP constraints? Specifically, what is the exact CSP delta required for WebAssembly (`'wasm-unsafe-eval'` vs. `'unsafe-eval'`), Web Workers (`worker-src 'self'`), and single-threaded vs. SIMD/multi-threaded WASM (COOP/COEP `SharedArrayBuffer` constraints)?

- **RQ2 — macOS (`MirrXor.app`) Native Apple Vision / CoreML Pipeline:**  
  On Apple Silicon Macs running macOS 15+ (`arm64-apple-macos15.0`), how do Apple Vision's built-in requests — `VNDetectFaceRectanglesRequest`, `VNDetectFaceLandmarksRequest` (constellation 65 vs. 76 points, latest Vision revisions, `VNSequenceRequestHandler` vs. `VNImageRequestHandler`), and `VNTrackObjectRequest` (fast vs. accurate tracking level) — compare in latency (ms/frame on M-series Neural Engine/GPU/CPU), forehead/cheek ROI precision, memory footprint, offline-sandbox (`mac_app/offline.sb`) compatibility, and failure modes against OpenCV Haar and lightweight CoreML detectors (e.g., YuNet / BlazeFace CoreML)?

- **RQ3 — Deterministic Single-Subject Primary-Face Lock & `multiple_faces` Recovery Without Identity Switching:**  
  What deterministic tracking and state-machine architecture (combining IoU association, area/scale dominance, centroid-velocity gating, landmark/pose consistency, and hysteresis) can cleanly recover the 122/154 FIT `multiple_faces` failures caused by Haar false positives, wall portraits, or distant background passersby — while **provably preventing silent identity switching** (e.g., primary user leaves and another person sits down) and preserving MirrXor's informed-consent / solo-session privacy guarantee?

- **RQ4 — Skin-Tone Fairness, Low-Light, Eyeglasses, & rPPG-Specific ROI Stability:**  
  How do the candidate browser and macOS detectors/landmarkers perform across skin tones (Fitzpatrick I–VI / Monk 1–10), dim indoor lighting, eyeglasses (frame occlusion + specular glare on nose bridge/cheeks), bangs/beards, and non-frontal yaw/pitch? Furthermore, how does bounding-box/landmark jitter interact with 0.7–3.0 Hz pulsatile rPPG extraction (including periodic detector-cadence aliasing like Haar at 4.17 Hz and `webapp/public/camera.js`'s RGB skin mask)?

- **RQ5 — License, Model-Weight Redistribution, & Supply-Chain Audit:**  
  What are the exact SPDX licenses and redistribution terms for **both** the inference runtime and the pre-trained model weights of every candidate (MediaPipe BlazeFace & FaceLandmarker, OpenCV Zoo YuNet, UltraFace, ONNX Runtime Web, TensorFlow.js / TFLite WASM, pico.js)? Specifically, which weights satisfy a strict **Apache-2.0 / MIT (or OS-provided Apple Vision)** gate, and which carry hidden training-dataset or non-commercial (CC-BY-NC / research-only) restrictions?

---

### 1.2 Preregistered Engineering Gates (Pass/Fail Acceptance Criteria) / 预注册工程门禁

| Gate ID | Dimension / 维度 | Hard Acceptance Criterion / 硬性通过标准 |
|---|---|---|
| **G1** | **Self-Hosted Payload Size** | Browser: Total self-hosted transfer payload (JS glue + WASM + model weights) **$\le 2.0\text{ MB}$ gzipped** (stretch: $\le 1.0\text{ MB}$). macOS: **$0\text{ B}$** extra bundled weights for Apple Vision (or $\le 2.0\text{ MB}$ if CoreML fallback). |
| **G2** | **Per-Frame Latency** | Steady-state per-frame ROI tracking **$\le 8.0\text{ ms/frame}$** (p95) on Apple Silicon Mac (macOS native + Safari/Chrome) and modern mobile Safari/Chrome (amortized detection + 30 Hz tracking). |
| **G3** | **Privacy, Zero-Telemetry & Strict CSP** | **Zero** third-party CDN calls (`connect-src 'self'`), zero external model fetches, zero frame storage/upload. Browser must **never** require `'unsafe-eval'`; any required `'wasm-unsafe-eval'` or `worker-src 'self'` CSP addition must be narrowly scoped and audited. macOS must pass under `mac_app/offline.sb` with zero network/DNS lookups. |
| **G4** | **Skin-Tone, Low-Light & Eyeglass Fairness** | Must avoid raw RGB lightness/redness cutoffs that drop FST V–VI / MST 7–10 in dim indoor light; must provide landmark- or sub-ROI-guided forehead/cheek placement resilient to eyeglasses glare/frames and head yaw/pitch; target detection-recall gap **$\le 3\text{ pp}$** between FST I–III and FST IV–VI under indoor lighting ($\ge 80\text{ lux}$). |
| **G5** | **Deterministic Primary-Face Lock (`multiple_faces`)** | Must sustain uninterrupted tracking on the primary seated participant when distant/small background passersby or static false-positive faces appear, while enforcing **fail-closed window invalidation** (0% silent identity switch) on primary track loss ($> 0.5\text{ s}$), abrupt bounding-box/scale jump, or a second face reaching comparable foreground scale/overlap. |
| **G6** | **License & Redistribution Rights** | Both runtime **and** pre-trained weights must be verified **Apache-2.0 / MIT** (or OS-provided Apple Vision framework). Any GPL, AGPL, CC-BY-NC, or unclear/non-commercial weight license is an automatic **FAIL**. |
| **G7** | **rPPG Signal Continuity & Non-Aliasing** | ROI coordinate updates must not inject step discontinuities or periodic detector-cadence aliasing into the 0.7–3.0 Hz (42–180 BPM) cardiac band; forehead/cheek ROIs must maintain $\ge 85\%$ spatial overlap across consecutive frames during normal seated micro-motion. |

---

### 1.3 Preregistered Hypotheses & Falsifiable Predictions / 预注册假设与可证伪预测

#### Hypotheses
- **H1 (Browser Shape Detection API):** The W3C Shape Detection `FaceDetector` API is **not viable** as a primary browser solution for `mirrxor.com` because it remains behind experimental flags in Chromium, lacks Safari/Firefox production support, and returns only coarse boxes (no reliable landmarks across browsers).
- **H2 (Browser WASM Payload & CSP Trade-off):** Standard full MediaPipe `FaceLandmarker` (478 landmarks + blendshapes) + its WASM runtime will **exceed** the 2.0 MB gzipped payload gate (or come dangerously close while exceeding 8 ms/frame on mobile Safari without SIMD/threads), whereas either (a) a self-hosted **BlazeFace short-range** or **YuNet (int8/fp16)** tiny detector (~100–350 KB weights) paired with a lightweight custom/minimal WASM or WebGL/Canvas KLT optical-flow tracker, or (b) a slimmed MediaPipe BlazeFace + sparse KLT tracker, will be the only browser path that comfortably clears both G1 ($\le 2\text{ MB}$) and G2 ($\le 8\text{ ms/frame}$) — at the explicit CSP cost of adding `'wasm-unsafe-eval'` (not `'unsafe-eval'`) if WASM is used.
- **H3 (ONNX Runtime Web Overhead):** Full `onnxruntime-web` WASM binaries (`ort-wasm-simd-threaded.wasm` etc.) will blow past the 2.0 MB gzipped budget on their own (even when YuNet or UltraFace model weights are only 200–400 KB), making raw ONNX Runtime Web fail G1 unless a custom minimal runtime, pruned build, or pure-JS/WebGL/tiny-WASM engine is used.
- **H4 (macOS Apple Vision Dominance):** For `MirrXor.app` (`arm64-apple-macos15.0`), native Swift **Apple Vision** (`VNDetectFaceRectanglesRequest` / `VNDetectFaceLandmarksRequest` run at 3–5 Hz + `VNTrackObjectRequest` or lightweight Kalman/IoU box propagation at 30 Hz directly inside `Camera.swift` on `CVPixelBuffer`) will dominate OpenCV Haar and bundled CoreML models on every gate: $0\text{ B}$ bundled weights, $\le 2\text{–}5\text{ ms}$ on Apple Silicon, 76-point eye/eyebrow/nose/contour landmarks for eyeglass-safe cheek/forehead ROIs, and full `mac_app/offline.sb` compliance.
- **H5 (Multi-Face Lock Design):** Recovering the 122/154 FIT `multiple_faces` failures without identity switching requires separating **background/small/transient distractor faces** (area $< 25\text{–}35\%$ of primary face or zero IoU overlap with locked track) from **competing foreground faces** (comparable area or overlapping primary ROI), locking onto the primary face via a high-IoU + low-displacement state machine with strict fail-closed reset on track loss or sudden scale/position swap.
- **H6 (License Traps in Tiny Detectors):** While MediaPipe (Apache-2.0) and OpenCV Zoo YuNet (MIT) have permissive code/weight licenses, several popular lightweight face/landmark models (e.g., some UltraFace forks, InsightFace non-commercial models, or 300W-trained landmarkers) carry non-commercial or ambiguous dataset-derived redistribution caveats that must be explicitly screened under G6.

#### Concrete Falsifiable Predictions (Audited in Section 7 After Search)

| ID | Quantitative / Factual Prediction (Locked Before Search) | Falsification Condition |
|---|---|---|
| **P1** | W3C Shape Detection `FaceDetector` has **0% default-enabled support** in stable Firefox and Safari (macOS/iOS), and remains flag-gated (`#enable-experimental-web-platform-features`) on stable desktop Chrome/Edge. | Live MDN / CanIUse / Chromium status shows default-enabled support in Safari or Firefox or unflagged Chrome desktop. |
| **P2** | Adding WebAssembly compilation to `mirrxor.com`'s strict CSP (`script-src 'self'`) requires **`'wasm-unsafe-eval'`** (supported across modern Chrome, Safari 16+, and Firefox 102+) rather than `'unsafe-eval'`; without `'wasm-unsafe-eval'`, `WebAssembly.compile` / `instantiate` throws `CompileError` under `script-src 'self'`. | Live W3C CSP / MDN docs show `script-src 'self'` allows `WebAssembly.instantiate` without `'wasm-unsafe-eval'`, OR Safari/Firefox lack `'wasm-unsafe-eval'` support. |
| **P3** | Full `onnxruntime-web` prebuilt WASM binary exceeds **2.0 MB gzipped** (typically ~3–6 MB gzipped, ~10–24 MB uncompressed), failing G1 before adding any model weights, even though YuNet weights themselves are **$< 350\text{ KB}$**. | Verified npm/CDN release artifacts of `onnxruntime-web` standard WASM binary are $\le 1.5\text{ MB}$ gzipped. |
| **P4** | MediaPipe `FaceLandmarker` (float16 `.task` bundle + `@mediapipe/tasks-vision` WASM runtime) totals **$> 3.0\text{ MB}$ gzipped** (exceeding G1 = 2.0 MB), whereas MediaPipe `FaceDetector` (`blaze_face_short_range.tflite`, ~230 KB) + vision WASM runtime totals **$\approx 1.5\text{–}2.5\text{ MB}$ gzipped** (borderline on G1). | Live verified artifact sizes of `face_landmarker.task` + `vision_wasm_internal.wasm` are $\le 2.0\text{ MB}$ gzipped combined. |
| **P5** | OpenCV Zoo **YuNet** (`face_detection_yunet_2023mar.onnx`, ~230 KB) is licensed under **MIT** (both code and model weights in `opencv/opencv_zoo`) and outputs 5 facial landmarks (2 eyes, nose tip, 2 mouth corners), enabling geometric forehead + cheek ROI derivation without a 468-point mesh. | Live repo license audit shows non-MIT/Apache license or absence of 5-point landmarks. |
| **P6** | Apple Vision `VNDetectFaceLandmarksRequest` (Revision 3, `constellation76Points`) on Apple Silicon M-series executes in **$< 6\text{ ms}$** on 640×480 / 720p `CVPixelBuffer` (and `VNTrackObjectRequest` `.fast` in **$< 2\text{ ms}$**), with **zero** bundled model bytes and zero network access. | Live Apple docs / verified M-series benchmarks show latency $> 15\text{ ms}$ or network dependency for face landmarks. |
| **P7** | Both English and Chinese rPPG literature confirm that OpenCV **Haar cascades** suffer significantly higher miss rates on darker skin tones (FST V–VI), eyeglasses, and moderate yaw ($> 15^\circ$) than CNN/Vision detectors (BlazeFace, YuNet, MediaPipe, Apple Vision), AND that naive fixed-box / Haar jitter degrades rPPG SNR unless paired with landmark-anchored ROI polygons + temporal smoothing / optical flow. | Verified bilingual literature finds Haar matches CNN/Vision detectors on dark skin and eyeglasses without ROI jitter penalty. |
| **P8** | In `mirrxor.com`'s strict CSP without COEP (`Cross-Origin-Embedder-Policy`), `SharedArrayBuffer` is **unavailable** (`crossOriginIsolated === false`), forcing any browser WASM runtime to run single-threaded (with WASM SIMD still available on Chrome/Safari/Firefox). | Live browser specs show `SharedArrayBuffer` works with COOP alone without COEP. |

---

### 1.4 Planned Bilingual Search Strategy / 双语检索策略

After committing and pushing Section 1:
1. **Browser APIs, CSP & WASM Constraints:** MDN Web Docs, W3C CSP Level 3 / WebAssembly CSP (`'wasm-unsafe-eval'`), CanIUse / Chromium Platform Status (`FaceDetector`), COOP/COEP `SharedArrayBuffer` rules.
2. **Browser Lightweight Detectors & Trackers (Sizes, Latency, Licenses):** Google MediaPipe Tasks Vision (`@mediapipe/tasks-vision`, `blaze_face_short_range`, `face_landmarker.task` Apache-2.0), OpenCV Zoo **YuNet** (MIT, `libfacedetection`), **UltraFace** (MIT/Apache audit), `onnxruntime-web` binary sizes, **pico.js** (MIT, ~2 KB JS + ~120 KB cascade — pure JS, zero WASM/CSP delta!), **tfjs / human / face-api** footprints, and browser KLT optical-flow / Lucas-Kanade ROI tracking for rPPG.
3. **macOS Apple Vision & CoreML:** Apple Developer Documentation (`VNDetectFaceRectanglesRequest`, `VNDetectFaceLandmarksRequest`, `VNFaceLandmarks2D`, `VNTrackObjectRequest`, `VNSequenceRequestHandler`, Vision Swift APIs in macOS 15), M-series benchmarks, offline sandbox behavior.
4. **Bilingual (English + Chinese) rPPG ROI Tracking, Fairness & Multi-Face Literature:** English papers (IEEE TBME / JBHI / CVPR / *Biomedical Optics Express* / rPPG-Toolbox / pyVHR / Face2PPG / eyeglass & skin-tone ROI tracking) and Chinese literature (CNKI / 计算机学报 / 自动化学报 / 光学学报 / 生物医学工程学杂志 — e.g., 人脸检测 ROI 跟踪 rPPG 光流 KLT 眼镜反光 深肤色 多人脸).

*(Sections 2–8 will be populated after live bilingual verification in subsequent commits.)*
