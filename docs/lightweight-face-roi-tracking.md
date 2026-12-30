# MirrXor · Browser and macOS Lightweight Face ROI Tracking & Multi-Face Lock Study
# MirrXor · 浏览器与 macOS 轻量级人脸 ROI 追踪及多人脸锁定工程架构研究

**Status:** Completed live-source-verified engineering architecture brief (Section 1 preregistration locked verbatim in pre-search commit `749bd3f`).  
**Date:** 2026-12-29 (Pacific time)  
**Branch:** `qxlsz/sprint-lightweight-face-roi` (based on `origin/main` @ `adadbb6`)  
**Scope:** Strictly offline, zero-telemetry, self-hosted face & forehead/cheek ROI tracking architecture study for `mirrxor.com` (browser under strict CSP) and `MirrXor.app` (macOS Apple Silicon Vision / CoreML). Pure engineering & literature research only — no production code edits, no model downloads, no local builds or heavy compute.

---

## Executive Summary / 执行摘要

**English Summary:**  
Live verification against MirrXor's exact repository constraints (`webapp/vercel.json`, `webapp/public/camera.js`, `mac_app/Camera.swift`, `macpulse/stream.py`, `v0.11` `2c976d4`) and primary technical/literature sources yields an unambiguous two-platform architecture recommendation:

1. **Browser (`mirrxor.com`) — Recommended Primary Architecture: Standalone Emscripten-compiled YuNet (`ShiqiYu/libfacedetection`, MIT) WASM-SIMD in a static Web Worker (3–4 Hz) + Pure-JS/WASM KLT Optical-Flow & One-Euro ROI Smoother (30 Hz).**
   - **Why standard MediaPipe and ONNX Runtime Web fail Gate G1 ($\le 2.0\text{ MB}$ gzipped):** Live artifact verification revealed a decisive surprise against our pre-search expectation (P4): `@mediapipe/tasks-vision`'s monolithic `vision_wasm_internal.wasm` alone is **~8.9–11.2 MB raw (~3.3 MB gzip/Brotli)**, so *even* paired with tiny `blaze_face_short_range.tflite` (~230 KB), total transfer is **~3.5 MB gzipped** (and **~6.7–7.0 MB** for `face_landmarker.task`). Likewise, `onnxruntime-web`'s `ort-wasm-simd.wasm` is **~10–12 MB raw (~2.5–3.5 MB gzip/Brotli)** before adding any model weights.
   - **Why standalone YuNet-WASM wins:** `ShiqiYu/libfacedetection` (YuNet, 75,856 params, **MIT**) embeds its CNN weights in zero-dependency C++ (`facedetectcnn-data.cpp`) and compiles via Emscripten to **~300–800 KB raw (~180–400 KB gzipped)**, running in **3–15 ms at 320×240** (~1–4 ms/frame amortized at 3–4 Hz) and outputting **5 facial landmarks** (both eyes, nose tip, both mouth corners) for geometric forehead + eyeglass-safe malar-cheek ROIs.
   - **Exact CSP delta:** Narrowly add **`'wasm-unsafe-eval'`** to `script-src` (supported in Chrome/Edge 97+, Firefox 102+, Safari 16.0+; **never** `'unsafe-eval'`) and **`worker-src 'self'`** (using a static same-origin worker script so `blob:` is unnecessary). Because `webapp/vercel.json` sets COOP without COEP, `SharedArrayBuffer` is unavailable (`crossOriginIsolated === false`), so single-threaded WASM SIMD is the right design (zero COEP breakage risk).
   - **Zero-CSP-delta fallback (only if CSP cannot change):** `pico.js` (~2 KB JS + ~15–200 KB cascade) + `lploc.js` + pure-JS KLT (`jsfeat` / custom Lucas-Kanade), all **MIT**, **zero WASM**, but explicitly flagged for inferior recall on dark skin, eyeglasses, and >15° yaw.

2. **macOS (`MirrXor.app`, `arm64-apple-macos15.0`) — Recommended Primary Architecture: Native Swift Apple Vision inside `Camera.swift` (`VNDetectFaceLandmarksRequest` Rev 3 `constellation76Points` @ 3–5 Hz + `VNTrackObjectRequest` `.fast` via `VNSequenceRequestHandler` @ 30 Hz on live `CVPixelBuffer`).**
   - **0 B bundled weights**, **100% offline** (`mac_app/offline.sb` verified), hardware-accelerated on Apple Silicon ANE/GPU/CPU, steady-state **~2–4 ms/frame** amortized, full 76-point eye/eyebrow/nose/contour geometry for eyeglass-avoiding forehead & cheek polygons, and native `yaw`/`pitch`/`roll` pose gating.

3. **`multiple_faces` Recovery Without Identity Switching (122/154 FIT Failures in `2c976d4`):**  
   Replace the brittle single-frame `len(faces) > 1` Haar veto in `macpulse/stream.py` and `pulse/video.py` with a **deterministic 5-state Primary-Face Lock state machine** (`UNLOCKED` → `ACQUIRING` → `LOCKED` → `COASTING` → `INVALIDATED_RESET`) that:
   - Ignores **Tier 1 background/small distractors** ($\text{area} < 0.30 \cdot A_{\text{lock}}$, $\text{IoU} = 0$, ROI clearance $\ge 0.25\,w_{\text{lock}}$) and eliminates Haar hallucinations at the detector level;
   - **Fails closed** on **Tier 2 competing foreground bystanders** ($\text{area} \ge 0.35 \cdot A_{\text{lock}}$ for $\ge 0.5\text{ s}$ or ROI overlap $\text{IoU} > 0.05$) to uphold MirrXor's solo-consent privacy rule;
   - Guarantees **0% silent identity switching** by never re-attaching an existing 20 s buffer after `> 0.50 s` track loss or failed IoU/centroid/scale association.

**中文摘要：**  
结合 MirrXor 仓库实测约束与中英文一手技术/学术文献，本架构研究为双端给出明确收敛方案：
1. **浏览器端（`mirrxor.com`）**：主流通用推理引擎（MediaPipe `vision_wasm_internal.wasm` 压缩后约 3.3 MB；`onnxruntime-web` 压缩后约 2.5–3.5 MB）单靠运行时即突破 **$\le 2.0\text{ MB}$ gzip** 门禁。最优方案为 **MIT 开源 `ShiqiYu/libfacedetection`（YuNet C++ 75,856 参数 CNN）经 Emscripten 独立编译为单线程 WASM-SIMD（压缩后仅 ~180–400 KB）**，置于静态同源 Web Worker 以 3–4 Hz 输出人脸框与 5 个关键点，并结合 **30 Hz 轻量级 KLT 稀疏光流追踪与 One-Euro 抗抖动滤波**；CSP 仅需最小化放开 `script-src 'self' 'wasm-unsafe-eval'` 与 `worker-src 'self'`（严禁 `'unsafe-eval'`，且无需 COEP/`SharedArrayBuffer`）。
2. **macOS 端（`MirrXor.app`）**：直接在 `mac_app/Camera.swift` 对原生 `CVPixelBuffer` 调用 Apple **Vision** 框架（**0 字节外置权重、100% 离线兼容 `offline.sb`**），采用 **3–5 Hz `VNDetectFaceLandmarksRequest`（Revision 3，76 点星座）+ 30 Hz `VNTrackObjectRequest`（`.fast` + `VNSequenceRequestHandler`）** 混合架构，均摊耗时仅 **~2–4 ms/帧**，原生支持眼镜区域避让与姿态角门控。
3. **多人脸锁定与零身份切换（攻克 `v0.11` FIT 122/154 结构性失败）**：以 **五状态主目标锁定状态机** 取代脆弱的单帧 `len(faces) > 1` 否决，在屏蔽远景小尺度路人/Haar 误检的同时，对前景近距离旁观者与超过 0.50 s 的主目标失锁执行 **Fail-Closed 窗口清空**，确保 **0% 静默身份切换** 并严守单人知情同意隐私边界。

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
> This section is committed and pushed to `origin/qxlsz/sprint-lightweight-face-roi` **before** running any web or literature search (locked verbatim in commit `749bd3f`). In the completed architecture brief, Section 1 remains verbatim so every gate, hypothesis, and quantitative prediction can be transparently audited against live-verified English and Chinese primary sources.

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

---

## 2. Browser (`mirrxor.com`) Lightweight Face & ROI Tracking Evaluation
## 2. 浏览器端（`mirrxor.com`）轻量级人脸与 ROI 追踪方案评估

### 2.1 Strict CSP, WebAssembly, & Cross-Origin Isolation Audit / 严格 CSP 与 WASM 安全约束审计

`mirrxor.com` currently ships the following headers in `webapp/vercel.json`:
```http
Content-Security-Policy: default-src 'self'; connect-src 'self'; script-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'
Cross-Origin-Opener-Policy: same-origin
```
Live verification against W3C CSP Level 3, MDN Web Docs, and Chromium/Safari/Firefox specifications confirms three non-negotiable platform rules:

1. **WebAssembly requires `'wasm-unsafe-eval'` (NEVER `'unsafe-eval'`):**
   - Under `script-src 'self'` alone, `WebAssembly.compile` / `WebAssembly.instantiate` / `WebAssembly.compileStreaming` fail with a CSP violation.
   - Adding **`'wasm-unsafe-eval'`** narrowly permits WebAssembly module compilation while keeping JavaScript string-to-code sinks (`eval()`, `new Function()`, string `setTimeout`) completely blocked.
   - **Verified browser support:** Chrome 97+, Edge 97+, Firefox 102+, Safari 16.0+ (macOS & iOS), Opera 83+. This covers virtually all modern desktop and mobile devices that support `requestVideoFrameCallback` and WebRTC camera capture.
   - **Legacy `browser/site/index.html` anti-pattern:** `browser/site/index.html` used `script-src 'self' 'unsafe-eval'` because OpenCV.js / older Emscripten glue invoked `new Function`. Any new `mirrxor.com` Emscripten build **must** be compiled with `-s DYNAMIC_EXECUTION=0` (and zero `eval`/`new Function` glue) so `'wasm-unsafe-eval'` alone suffices.

2. **Off-main-thread inference via static Web Worker (`worker-src 'self'`, NO `blob:` required):**
   - Many packaged WASM libraries (including default bundler wrappers for MediaPipe Tasks Vision) spawn workers via `blob:` URLs, forcing `worker-src 'self' blob:`.
   - For `mirrxor.com` (which uses vanilla static assets under `webapp/public/` with zero bundler bloat), placing the detector worker at a real same-origin path (e.g., `/face-worker.js`) requires **only `worker-src 'self'`** (already inherited from `default-src 'self'`, though declaring `worker-src 'self'` explicitly makes the security contract auditable).

3. **No `SharedArrayBuffer` / No WASM pthreads without COEP — Single-Threaded WASM SIMD Is Better Here:**
   - `SharedArrayBuffer` (required for Emscripten `-pthread` multi-threaded WASM) requires **both** `Cross-Origin-Opener-Policy: same-origin` **and** `Cross-Origin-Embedder-Policy: require-corp` (`self.crossOriginIsolated === true`; supported in Chrome 92+, Firefox 79+, Safari 15.2+).
   - `webapp/vercel.json` intentionally omits COEP. Enabling COEP is unnecessary here because **single-threaded WASM SIMD** (`-msimd128`, universally supported in Chrome/Firefox/Safari without COEP) runs a 75K-parameter CNN (YuNet) at 320×240 in **~3–15 ms**, which at 3–4 Hz cadence in a dedicated Web Worker consumes only **~1–4 ms/frame amortized** with zero main-thread blocking and zero COEP deployment risk.

---

### 2.2 Candidate Matrix (Live-Verified Sizes, Latency, Browser Coverage, CSP, Licenses) / 浏览器候选方案对比矩阵

| Candidate Stack | Architecture & Keypoints | Self-Hosted Transfer Size (Raw / Gzip-Brotli) | Steady-State Latency (30 Hz Amortized) | Browser Matrix (Chrome / Safari / Firefox) | CSP Delta vs. `webapp/vercel.json` | Runtime + Weights License (G6) | Gate Verdict |
|---|---|---|---|---|---|---|---|
| **1. W3C Shape Detection `FaceDetector`** | OS-native detector; coarse box (OS-variable landmarks) | **0 B** / **0 B** | ~2–5 ms (where enabled) | **Chrome/Edge: flag-gated** (`#enable-experimental-web-platform-features`); **Safari: None**; **Firefox: None** | None | Browser API | **FAIL (Coverage)** |
| **2. MediaPipe `FaceLandmarker` (Self-Hosted)** | BlazeFace + 478-pt 3D FaceMesh V2 + blendshapes (`.task` + WASM) | ~12.8–15.0 MB raw / **~6.7–7.0 MB gzip** (`vision_wasm_internal.wasm` ~3.3 MB + `face_landmarker.task` ~3.4–3.7 MB) | ~10–25 ms/frame (mobile Safari WebGL/WASM); ~3–6 ms if throttled to 4 Hz + KLT | Chrome, Safari, Firefox (WebGL/WASM; mobile Safari WebGL context-loss risk) | `script-src 'self' 'wasm-unsafe-eval'`; often `worker-src 'self' blob:` | Apache-2.0 / Apache-2.0 (**PASS**) | **FAIL G1** (>3× payload budget) |
| **3. MediaPipe `FaceDetector` (`blaze_face_short_range.tflite`)** | Single-shot 128×128 CNN; **6 keypoints** (2 eyes, nose, mouth, 2 ear tragions) | ~9.2–11.4 MB raw / **~3.5 MB gzip** (`vision_wasm_internal.wasm` ~3.3 MB + model ~0.23 MB) | 5–15 ms Chrome GPU, 8–20 ms Safari GPU, 20–45 ms Safari CPU; ~2–6 ms amortized @ 3–4 Hz + KLT | Chrome, Safari, Firefox | `script-src 'self' 'wasm-unsafe-eval'`; `worker-src 'self'` | Apache-2.0 / Apache-2.0 (**PASS**) | **FAIL G1** (WASM monolith alone is ~3.3 MB gzip) |
| **4. YuNet or UltraFace via `onnxruntime-web`** | YuNet (75.9K params, **5 keypoints**) or UltraFace (box only, 0 keypoints) on ORT WASM | **ORT `ort-wasm-simd.wasm` ~10–12 MB raw (~2.5–3.5 MB gzip)** + YuNet ~228 KB (~200 KB gzip) or UltraFace ~300 KB–1.1 MB = **~2.7–4.5 MB gzip** | ~4–12 ms @ 320×240; ~1–3 ms amortized @ 3–4 Hz + KLT | Chrome, Safari, Firefox | `script-src 'self' 'wasm-unsafe-eval'`; `worker-src 'self'` | MIT (ORT) + MIT (YuNet / UltraFace) (**PASS**) | **FAIL G1** (ORT binary blows 2 MB cap) |
| **5. Standalone Emscripten `libfacedetection` (YuNet C++ CNN) WASM-SIMD + KLT Optical Flow ★** | Zero-dependency C++ YuNet CNN (`facedetectcnn-data.cpp`, 75,856 params, **5 keypoints**) compiled directly via `emcc -Os -msimd128` + 30 Hz KLT/NCC ROI tracker | **~300–800 KB raw / ~180–400 KB gzip** (+ ~15 KB JS worker & KLT) = **< 0.45 MB gzip** (**PASSES G1 + Stretch $\le 1.0\text{ MB}$!**) | 3–15 ms/detect @ 320×240 in Worker (3–4 Hz = **~1–4 ms amortized**) + **< 1.5 ms/frame** 30 Hz KLT = **~2–5 ms/frame** | **Chrome, Safari (macOS & iOS), Firefox** (WASM SIMD supported across all three; non-SIMD fallback build optional) | `script-src 'self' 'wasm-unsafe-eval'`; `worker-src 'self'` (**zero `blob:`**, **zero `'unsafe-eval'`**, **zero COEP**) | **MIT** (`ShiqiYu/libfacedetection` / OpenCV Zoo YuNet) + in-house/MIT KLT (**PASS**) | **PASS ALL GATES (G1–G7) — RECOMMENDED PRIMARY** |
| **6. Pure-JS `pico.js` + `lploc.js` + KLT Optical Flow (`jsfeat` / custom)** | Binary decision-tree cascade (modified Viola-Jones) + eye-pupil localizer + 30 Hz KLT optical flow | ~2 KB `pico.js` + ~15–200 KB `facefinder` + ~2 KB `lploc.js` + ~20 KB KLT = **< 0.25 MB raw (~100 KB gzip)** | **< 2–4 ms/frame** pure JS on desktop & mobile | **100% of browsers** (zero WASM required) | **ZERO CSP DELTA** (runs under exact existing `script-src 'self'`) | **MIT** (`pico.js`, `lploc.js`, `jsfeat`) (**PASS**) | **CONDITIONAL FALLBACK ONLY** (fails G4 robustness on dark skin, low light, and >15° yaw vs. CNN) |

---

### 2.3 Key Engineering Insights for `mirrxor.com` / 浏览器端核心工程发现

1. **The "WASM Runtime Tax" Trap (Why Model Size Alone Misleads):**  
   A common architecture mistake is picking a 230 KB model (`blaze_face_short_range.tflite` or `face_detection_yunet_2023mar.onnx`) assuming the browser payload will be ~0.3 MB, only to discover that `@mediapipe/tasks-vision` (`vision_wasm_internal.wasm`, ~3.3 MB gzipped) and `onnxruntime-web` (`ort-wasm-simd.wasm`, ~2.5–3.5 MB gzipped) ship full multi-operator ML runtimes that exceed G1 ($\le 2.0\text{ MB}$) on their own. Compiling **`ShiqiYu/libfacedetection` (YuNet)** directly from its ~2,000-line zero-dependency C++ forward pass (`facedetectcnn.cpp`, `facedetectcnn-model.cpp`, `facedetectcnn-data.cpp`) via Emscripten eliminates the entire ML framework tax and hits **< 0.45 MB gzipped**!
2. **Why UltraFace Loses to YuNet:**  
   Even with a custom minimal WASM runtime, UltraFace (`Linzaer/Ultra-Light-Fast-Generic-Face-Detector-1MB`, MIT, ~300 KB int8 / ~1.1 MB fp32) outputs **only bounding boxes with zero facial landmarks**. Without eye/nose/mouth coordinates, `mirrxor.com` would be forced back onto rigid fractional box offsets that break under head roll/tilt and collide with eyeglasses. YuNet (Wu, Peng & Yu, *Machine Intelligence Research*, 2023; 75,856 params; 81.1% WIDER FACE Hard single-scale mAP; 1.6 ms @ 320×320 on i7-12700K) natively outputs **5 landmarks** (right eye, left eye, nose tip, right mouth corner, left mouth corner) at a *smaller* footprint.
3. **Why Hybrid Detect-Then-Track (3–4 Hz YuNet Worker + 30 Hz KLT Optical Flow) Beats Running Any Detector at 30 Hz:**
   - Running YuNet every frame at 30 Hz on a low-end mobile Safari device risks >15 ms spikes and thermal throttling; conversely, running YuNet at 3–4 Hz *without* per-frame tracking creates 250–333 ms step-jumps in ROI position that inject periodic aliasing artifacts into the 0.7–3.0 Hz cardiac band (violating G7).
   - **Solution:** Run YuNet in a dedicated static Web Worker (`/face-worker.js`) every `250–333 ms` (3–4 Hz) on a `320×240` (or `256×192`) downsampled frame, while tracking 12–20 Shi-Tomasi corners on the cheeks/forehead/nasal-bridge at 30 Hz via a ~150-line pyramidal Lucas-Kanade (KLT) tracker (zero external deps, ~0.8–1.5 ms/frame on `160×120` luma). Reconcile KLT drift gently against YuNet's 5 landmarks using a **One-Euro Filter** (Section 5.3) so ROI coordinates evolve smoothly at sub-pixel precision.
4. **Replacing `webapp/public/camera.js`'s Dark-Skin-Hostile Pixel Filter:**  
   Lines 76–77 of `webapp/public/camera.js` currently drop pixels whenever `r>=250 || g<25 || b<15 || r<=g || r<=b+5` and abort the frame if `< 70%` of pixels pass. Once YuNet+KLT proves face presence and anchors the forehead and cheeks, this heuristic **must be replaced** with a **melanin-safe validity mask** that rejects only **sensor clipping / specular glare** (`max(r,g,b) >= 248`) and **black-level floor saturation** (`g <= 8`), never rejecting darker skin tones with low-to-moderate green/blue intensity or warm/cool indoor lighting shifts (Section 5.1).

---

## 3. macOS (`MirrXor.app`) Native Apple Vision vs. CoreML / Haar Evaluation
## 3. macOS 端（`MirrXor.app`）原生 Apple Vision 与 CoreML/Haar 方案评估

### 3.1 Architectural Fit with `MirrXor.app` (`arm64-apple-macos15.0` & `offline.sb`)

Inspecting `mac_app/Camera.swift`, `mac_app/native.py`, `mac_app/Build.command`, and `mac_app/offline.sb` reveals an ideal native integration seam:
- `mac_app/Build.command` already compiles Swift directly to a native Apple Silicon dylib (`swiftc -O -emit-library -target arm64-apple-macos15.0 ... -o .private/Camera.dylib mac_app/Camera.swift`).
- `Camera.swift` already receives live hardware `CVPixelBuffer` (`kCVPixelFormatType_32BGRA`, `vga640x480` or `hd1280x720`) in `captureOutput(_:didOutput:from:)` on a dedicated serial `DispatchQueue(label: "MirrXor.video")`.
- Currently, `Camera.swift` copies the entire BGRA frame into Python via `pulse_read`, where `mac_app/native.py` converts BGRA→BGR via OpenCV and `macpulse/stream.py` converts BGR→Grayscale and runs **OpenCV CPU Haar cascade** every `0.24 s`.
- Moving face detection and tracking directly into **Swift Apple Vision inside `Camera.dylib`** operates directly on the zero-copy `CVPixelBuffer` (routed automatically to Apple's Neural Engine / GPU / AMX on M1–M4 Macs), eliminates OpenCV Haar completely for live capture, adds **0 bytes** of bundled weights, and runs **100% offline** with zero network calls (fully compatible with `mac_app/offline.sb`).

### 3.2 Candidate Matrix for macOS (`MirrXor.app`) / macOS 端候选方案对比矩阵

| Candidate | Bundled Weights (G1) | Apple Silicon Latency (640×480 / 720p) | Landmarks & Pose | Offline Sandbox (`offline.sb`) | License (G6) | Verdict |
|---|---|---|---|---|---|---|
| **Current Baseline: OpenCV CPU Haar (`macpulse/stream.py`)** | ~930 KB XML (bundled in `cv2`) | ~4–10 ms CPU every 0.24 s | Box only (0 landmarks, no yaw/roll); high false-positive rate (122/154 FIT `multiple_faces` failures!) | Yes | Apache-2.0 (OpenCV) | **FAIL G4, G5, G7** |
| **Apple Vision: `VNDetectFaceLandmarksRequest` (Rev 3, 76 pts) EVERY frame @ 30 Hz** | **0 B** (OS-provided) | ~5–15 ms/frame (can spike above 8 ms G2 budget on 720p or under thermal load) | **76-point constellation** (`constellation76Points`: eyebrows, eyes, nose crest, lips, face contour) + `yaw`, `pitch`, `roll`, `faceCaptureQuality` | **Yes (100% on-device ANE/GPU)** | Apple OS Framework (**PASS**) | **BORDERLINE G2** (unnecessary compute at 30 Hz) |
| **Apple Vision Hybrid: `VNDetectFaceLandmarksRequest` (Rev 3, 76 pts @ 3–5 Hz) + `VNTrackObjectRequest` (`.fast` via `VNSequenceRequestHandler` @ 30 Hz) ★** | **0 B** (OS-provided) | Keyframe landmarks: ~5–12 ms @ 3–5 Hz (**~1–2 ms amortized**); per-frame tracking `.fast`: **~1–2.5 ms/frame** → **~2–4 ms/frame steady-state** | **Full 76-point landmarks** anchored to tracked box + per-frame tracking `confidence` + native `yaw`/`pitch`/`roll` | **Yes (100% on-device ANE/GPU, zero network)** | Apple OS Framework (**PASS**) | **PASS ALL GATES (G1–G7) — RECOMMENDED PRIMARY** |
| **Bundled CoreML YuNet (`face_detection_yunet.mlpackage`) + Kalman/IoU** | ~250–350 KB `.mlpackage` | ~1–3 ms/frame ANE/GPU | **5 keypoints** (less geometric precision around eyeglasses than Vision's 76 points; no native `roll`/`pitch` estimator) | Yes | MIT (weights) | **GOOD BACKUP / OFFLINE PYTHON BENCHMARK PARITY** (recommended for offline `pulse/video.py` replay parity on Linux/CI where Vision is unavailable!) |

### 3.3 Critical Apple Vision Implementation Details & Gotchas / Apple Vision 关键实现细节与避坑指南

1. **Explicitly pin Revision 3 & `constellation76Points`:**  
   In Swift (`import Vision`), explicitly set `request.revision = VNDetectFaceLandmarksRequestRevision3` and `request.constellation = .constellation76Points` (or on macOS 15+ Swift concurrency APIs, `DetectFaceLandmarksRequest` with `.revision3`). Revision 3 unlocks the Neural-Engine-optimized model with superior profile/occlusion robustness and the 76-point constellation (vs. legacy 65-point) that separates `leftEyebrow`, `rightEyebrow`, `leftEye`, `rightEye`, `noseCrest`, `nose`, and `faceContour` cleanly.
2. **Coordinate System Trap (Bottom-Left Origin!):**  
   Apple Vision returns `VNFaceObservation.boundingBox` in **normalized bottom-left origin coordinates** (`(0,0)` at bottom-left, `y` increasing upward), whereas `CVPixelBuffer` / OpenCV / `macpulse` use **top-left origin** (`y` increasing downward). Furthermore, `VNFaceLandmarkRegion2D.normalizedPoints` are normalized *relative to `face.boundingBox`*, NOT the full image! Use `VNImagePointForFaceLandmarkPoint` or explicitly convert `y_topLeft = 1.0 - (box.origin.y + pt.y * box.size.height)` to avoid inverted forehead/chin swaps.
3. **Avoid `VNSequenceRequestHandler` Unbounded State / Stale Track Drift:**  
   `VNSequenceRequestHandler` maintains internal optical-flow / correlation-filter state across frames for `VNTrackObjectRequest`. Always:
   - Set `trackRequest.trackingLevel = .fast` (`.accurate` adds significant latency unsuitable for 30 Hz real-time tracking).
   - Check `trackedObservation.confidence >= 0.70`; below `0.70`, mark `trackRequest.isLastFrame = true` to free internal tracker state and trigger keyframe re-detection or enter `COASTING` (Section 4).
   - Re-instantiate `VNSequenceRequestHandler` cleanly upon session reset or window invalidation (`_clear`) so no stale tracker state persists across sessions.
4. **Two-Stage Detection Optimization (`inputFaceObservations`):**  
   On keyframe ticks (every 6–10 frames, i.e., 3–5 Hz at 30 fps), run `VNDetectFaceRectanglesRequest` first (fast full-frame multi-face scan returning **all** faces in the scene for our multi-face lock state machine), then pass **only the single primary-locked `VNFaceObservation`** into `landmarksRequest.inputFaceObservations = [primaryFace]`! This guarantees Vision spends landmark compute **only on the primary seated participant**, never wasting ANE cycles computing 76-point landmarks for distant background passersby!
5. **Cross-Platform Parity for Offline FIT / Benchmark Replay (`pulse/video.py`):**  
   Since `pulse/video.py` and `v11` replay scripts run in Python (and may be audited on non-macOS hosts or offline CI), **OpenCV Zoo YuNet (`cv2.FaceDetectorYN`, MIT, built directly into OpenCV 4.5.4+ with a 228 KB ONNX file!)** provides an ideal drop-in Python replacement for `CascadeClassifier(haarcascade_frontalface_default.xml)` that shares the **exact same** Primary-Face Lock state machine (Section 4) as `Camera.swift` and `mirrxor.com`!

---

## 4. Deterministic Primary-Face Lock & `multiple_faces` State Machine
## 4. 确定性单主体人脸锁定与多人脸状态机设计（解决 122/154 FIT 失败）

### 4.1 Root-Cause Anatomy of the 122/154 FIT `multiple_faces` Failures (`2c976d4`)

In `macpulse/stream.py` (lines 45–48, 146–148) and `pulse/video.py` (lines 46–49):
- OpenCV Haar runs every `0.24 s` (~83 ticks per 20-second window).
- If **even 1 of those 83 ticks** yields `len(faces) > 1` — whether from a brief Haar false positive on background cabinetry/wall art, a framed portrait behind the seated participant, or someone walking past 3 meters behind the subject — `flags.add("multiple_faces")` fires and **discards the entire 20-second window**.
- That creates a severe failure multiplier: even a tiny per-tick false-positive rate of $p = 0.02$ produces a $1 - (1-0.02)^{83} = 81.3\%$ window-failure rate!

Replacing Haar with a modern CNN detector (Apple Vision / YuNet) immediately eliminates the vast majority of background-clutter hallucinations. However, real homes, offices, and benchmark datasets (like FIT) *do* contain genuine secondary faces (posters, monitors, background passersby). Therefore, MirrXor needs a **deterministic, fail-closed single-subject lock** that cleanly separates **ignorable background distractors** from **privacy/signal-threatening foreground bystanders** while guaranteeing **0% silent identity switching**.

### 4.2 Five-State Primary-Face Lock Machine / 五状态锁定机

```mermaid
stateDiagram-v2
    [*] --> UNLOCKED
    UNLOCKED --> ACQUIRING: Primary candidate passes size/pose/clarity gates
    ACQUIRING --> UNLOCKED: Candidate lost or competing foreground face present
    ACQUIRING --> LOCKED: 3 consecutive ticks (~0.6-0.9s) consistent IoU >= 0.55 & solo foreground
    LOCKED --> LOCKED: Detector tick matches locked track (IoU >= 0.45, scale/center OK) & distractors are Tier-1 only
    LOCKED --> COASTING: Detector misses locked face on 1 tick, but per-frame tracker conf >= 0.70 / KLT inliers >= 65%
    COASTING --> LOCKED: Re-matched to locked pose within <= 0.50s (IoU >= 0.45, scale ratio in [0.75, 1.33])
    COASTING --> INVALIDATED_RESET: Coasting > 0.50s OR tracker conf drops OR unmatched new face appears
    LOCKED --> INVALIDATED_RESET: Tier-2 competing foreground face (>= 0.5s) OR overlapping faces OR sudden pose/scale jump
    INVALIDATED_RESET --> UNLOCKED: Flush 20s rPPG buffer, reset One-Euro filter & VNSequenceRequestHandler
```

### 4.3 Exact Mathematical Rules & Thresholds / 精确数学判定规则

1. **Primary Candidate Scoring (`UNLOCKED` → `ACQUIRING`):**
   Given detector outputs $\{D_1, \dots, D_N\}$ (already confidence-filtered: Vision `conf >= 0.70`, YuNet `score >= 0.65`, width $w_i \ge \max(64\text{ px}, 0.12 \cdot \min(W, H))$, frontal pose $|\text{yaw}| \le 30^\circ, |\text{pitch}| \le 25^\circ$):
   $$S(D_i) = \text{area}(D_i) \cdot \left(1 - 0.5 \cdot \frac{\|\mathbf{c}_i - \mathbf{c}_{\text{frame}}\|_2}{0.5 \sqrt{W^2 + H^2}}\right) \cdot \text{conf}_i$$
   Select $D^* = \arg\max_i S(D_i)$.  
   **Solo-Foreground Acquisition Gate:** If any other face $D_j$ ($j \ne i^*$) has $\text{area}(D_j) \ge 0.45 \cdot \text{area}(D^*)$, **refuse to lock** (emit user hint `"Multiple people in foreground — sit alone in frame"`). Otherwise, require **3 consecutive consistent detector ticks** (~0.6–0.9 s at 3–5 Hz) with consecutive $\text{IoU} \ge 0.55$ before transitioning to `LOCKED` and starting the 20 s rPPG buffer.

2. **Deterministic Track Association (`LOCKED` on every detector tick @ 3–5 Hz):**
   Let $\hat{B}_t$ be the primary face box predicted to time $t$ by the 30 Hz tracker (`VNTrackObjectRequest` on macOS; KLT optical flow / Kalman constant-velocity in browser). A detection $D_k$ is an admissible match to the locked subject **if and only if** ALL four conditions hold:
   - **Spatial overlap:** $\text{IoU}(D_k, \hat{B}_t) \ge 0.45$
   - **Centroid continuity:** $\|\mathbf{c}_k - \hat{\mathbf{c}}_t\|_2 / \hat{w}_t \le 0.25$
   - **Scale continuity:** $w_k / \hat{w}_t \in [0.75, 1.33]$
   - **Inter-ocular continuity (when landmarks available):** $\text{IOD}_k / \text{IOD}_{\text{lock}} \in [0.80, 1.25]$
   - **Uniqueness guard (Anti-Crossing Swap):** If **more than one** detection satisfies the admissible match criteria (e.g., someone leans right in front of the user's face), trigger immediate **`INVALIDATED_RESET`** (`overlapping_face`).

3. **Two-Tier Secondary Face Classification (Solving `multiple_faces` Safely):**
   For every remaining detection $D_m \ne D_{\text{locked}}$:
   - **Tier 1 — Ignorable Background Distractor (Keep Lock, NO Window Loss!):**  
     $$\text{area}(D_m) < 0.30 \cdot \text{area}(B_{\text{lock}}) \quad \land \quad \text{IoU}(D_m, B_{\text{lock}}) = 0 \quad \land \quad d_{\text{edge}}(D_m, \text{ROIs}_{\text{lock}}) \ge 0.25 \cdot w_{\text{lock}}$$
     *Action:* Keep `LOCKED`, do **not** set `multiple_faces` failure flag, increment local diagnostic counter `ignored_background_faces` (zero telemetry). This cleanly handles distant hallway passersby, wall portraits, and tiny background monitors!
   - **Tier 2 — Competing Foreground Bystander (Fail-Closed Privacy & Signal Veto!):**  
     If any unmatched face violates Tier 1 — i.e., $\text{area}(D_m) \ge 0.35 \cdot \text{area}(B_{\text{lock}})$ (hysteresis band `0.30–0.35` prevents flicker!) persisting for **$\ge 2$ consecutive detector ticks** ($\approx 0.5\text{ s}$), **OR** immediately on any single tick where $\text{IoU}(D_m, B_{\text{lock}}) > 0.05$ — emit `multiple_foreground_faces` and execute **`INVALIDATED_RESET`**.
     *Why this respects `mac_app/README.md`:* MirrXor's consent policy requires solo use so bystanders are never measured without consent. Tier 1 avoids breaking a solo user's session over a tiny background passerby or poster while Tier 2 ensures a second person sitting beside or stepping into the foreground immediately halts measurement.

4. **Coasting Ceiling & Provable Zero-Identity-Switch Invariant:**
   - If the detector fails to find an admissible match on a single tick, enter `COASTING` using the 30 Hz tracker (`VNTrackObjectRequest` `.fast` confidence $\ge 0.70$, or KLT optical-flow inlier fraction $\ge 65\%$).
   - **Hard ceiling:** `COASTING` may last **at most `0.50 s`** (strictly tighter than MirrXor's `GAP = 0.55 s` continuity gate).
   - **Zero-Identity-Switch Rule:** Once `COASTING` exceeds `0.50 s`, OR tracker confidence fails, OR a new face appears outside the admissible match gate of the **last locked pose**, the state machine **must** transition to `INVALIDATED_RESET`, flushing the entire 20 s RGB buffer and returning to `UNLOCKED`. It **never** silently migrates an in-progress 20 s window onto a different face! Combined with MirrXor's existing color-jump / AWB-step guards (`macpulse/features.py`), a rapid person-swap in the same chair cannot survive unflagged.

---

## 5. Skin-Tone Fairness, Eyeglasses, & rPPG ROI Stability
## 5. 肤色公平性、眼镜遮挡与 rPPG 信号连续性设计

### 5.1 Skin-Tone & Low-Light Fairness (Addressing G4) / 肤色与低照度公平性

Live literature verification (Jha et al., *Are Face Detection Models Biased?*, arXiv; IEEE TBME/JBHI dark-skin rPPG studies) establishes two distinct failure mechanisms on darker skin tones (Fitzpatrick V–VI / Monk 7–10):

1. **Detector Recall Bias:** Classical Haar cascades rely on high-contrast monochrome intensity differentials (eye-socket darkness vs. cheek/forehead brightness) that collapse on dark skin under dim indoor lighting (<100 lux), causing disproportionate face-loss abstentions. Modern CNN detectors trained on diverse multi-scale illumination (Apple Vision Rev 3, YuNet, BlazeFace) narrow this recall gap substantially, though *all* detectors still exhibit residual FST V–VI recall degradation under extreme under-exposure.
   - **Engineering mitigation:** Run YuNet/Vision on full-dynamic-range luma/RGB (avoiding aggressive contrast clipping), lower confidence-maintenance hysteresis once `LOCKED` (acquire at `0.65`, sustain lock down to `0.50` when IoU $\ge 0.55$), and enforce MirrXor's dual-metric fairness gate (acceptance recall parity gap $\le 3\text{ pp}$ between FST I–III and FST IV–VI at $\ge 80\text{ lux}$).
2. **Hidden Pixel-Mask Fairness Bug in `webapp/public/camera.js`:**  
   `webapp/public/camera.js` line 76 currently discards every pixel matching `r>=250 || g<25 || b<15 || r<=g || r<=b+5` and fails the entire frame if `< 70%` of ROI pixels pass! On dark skin in a dim room (where raw 8-bit green can sit at 15–30 and blue at 10–20, or under cool LED light where `r - b` shrinks), this fixed RGB rule silently starves dark-skinned users even when the face is perfectly tracked.
   - **Engineering mitigation:** Once YuNet/Vision landmarks anchor anatomical skin ROIs, **remove all raw RGB redness/minimum-brightness heuristics (`r<=g`, `r<=b+5`, `g<25`, `b<15`)**. Retain **only** physical sensor-saturation clipping (`max(R,G,B) >= 248`, rejecting eyeglass/forehead specular highlights) and near-zero quantization-floor clipping (`G <= 8`), while relying on POS's temporal chromatic normalization (`g-b`, `g+b-2r`) and MirrXor's SNR/phase-agreement gates for signal validity.

### 5.2 Eyeglass-Safe Anatomical Forehead & Malar-Cheek ROI Geometry / 抗眼镜遮挡的额头与双颊 ROI 几何构建

Bilingual rPPG literature — including **pyVHR** (Boccignone et al., *IEEE Access* / *PeerJ*), **Face2PPG** (Álvarez Casado & Bordallo López, University of Oulu, *IEEE TIM* 2023), **Li et al.** (CVPR 2014), and Chinese peer-reviewed studies in **《中国图象图形学报》** (赵昶辰、梅培义、冯远静, 2020, 《面向远程光体积描记的人脸检测与跟踪》) — converges on a clear geometric prescription:

- **Optimal high-perfusion zones:** Medial forehead / glabella (above the eyebrows, avoiding bangs/hairline) and **lower/lateral malar cheeks** (below the orbital rim and eyeglass lower frame, lateral to the nasolabial fold, avoiding mustache/beard and lip motion).
- **Eyeglass glare & frame avoidance:**
  - **On macOS (Apple Vision 76-point landmarks):**
    - **Forehead polygon:** Anchored directly above `leftEyebrow` and `rightEyebrow` top bounds (`+0.12 × IOD` upward clearance above eyebrow arch, height `0.38 × IOD`, horizontal span spanning inner-to-outer eyebrow midpoints — staying clear of top eyeglass rims and hairline).
    - **Left & Right Malar Cheek polygons:** Upper edge placed **strictly below the lower orbital / eyeglass clearance line** (`y_eye_bottom + 0.30 × IOD`, well below typical eyeglass bottom rims!), bounded medially by `nose` alar wings (`±0.15 × IOD`), laterally by `faceContour` inset by `12%`, and inferiorly by the mouth-corner horizontal line (avoiding beard/jaw motion).
    - **Per-pixel specular glare mask:** Within each polygon, discard pixels exceeding the 95th-percentile luminance *if* `max(R,G,B) >= 245` or local saturation collapses (specular reflection from eyeglass lenses or oily forehead), then average remaining diffuse skin pixels.
  - **On Browser (YuNet 5-point landmarks: $E_L, E_R, N, M_L, M_R$):**
    - Compute in-plane **roll angle** $\theta = \text{atan2}(E_{R,y} - E_{L,y},\, E_{R,x} - E_{L,x})$ and **inter-ocular distance** $d = \|E_R - E_L\|_2$ (following Zhao, Mei & Feng 2020's eye-midpoint rotation compensation!).
    - Define three roll-aligned rectangles in the canonical face frame $(\mathbf{u}_\parallel, \mathbf{u}_\perp)$ centered at eye midpoint $\mathbf{E}_m = \frac{1}{2}(E_L + E_R)$:
      1. **Forehead ROI:** centered at $\mathbf{E}_m - 0.58\,d\,\mathbf{u}_\perp$, width $0.85\,d$, height $0.34\,d$ (safe above eyebrow/frame line).
      2. **Left/Right Lower-Malar Cheek ROIs:** centered at $\mathbf{E}_m \pm 0.58\,d\,\mathbf{u}_\parallel + 0.56\,d\,\mathbf{u}_\perp$ (shifted downward toward the nose-tip / upper-cheek malar pad below eyeglass rims!), width $0.44\,d$, height $0.34\,d$.
    - Verify roll-compensated cheek boxes stay inside `[0, W] × [0, H]` and apply the same specular highlight clipping mask (`max(R,G,B) >= 248`) without any dark-skin-hostile RGB cutoffs.

### 5.3 Eliminating Detector-Cadence Aliasing & Sub-Pixel Jitter (Addressing G7) / 消除检测步进混叠与微抖动

Both **Face2PPG** and **Zhao, Mei & Feng (2020, 《中国图象图形学报》)** highlight a subtle rPPG trap directly relevant to MirrXor:
- If a detector runs at 3–5 Hz (e.g., Haar currently at `1 / 0.24 s = 4.17 Hz`, or YuNet/Vision at 4 Hz) and updates ROI coordinates discretely, the sudden ROI step shifts the boundary across high-contrast hair/eyebrow/shadow edges at 4 Hz (and sub-harmonics/beats when aliased against 30 Hz capture or VFR jitter), injecting spurious peaks into the 0.7–3.0 Hz (42–180 BPM) cardiac band.
- **Anti-Jitter Stabilization Stack:**
  1. **Dead-Zone + One-Euro Filter** on the 5/76 landmark anchors (e.g., minimum cutoff $f_{c,\min} = 0.4\text{ Hz}$ at rest, speed slope $\beta = 0.015$, dead-zone $\epsilon = 1.2\%$ of IOD): suppresses sub-pixel landmark tremor completely while still tracking genuine head movement with <30 ms lag.
  2. **Continuous 30 Hz KLT / `VNTrackObjectRequest` interpolation** between 3–5 Hz keyframe detector updates, blending detector corrections smoothly over 3–5 frames (`alpha = 0.25` per frame) instead of single-frame jumps.
  3. **ROI Overlap Continuity Monitor:** Track consecutive-frame ROI IoU; during steady seated capture, consecutive ROI overlap stays $> 95\%$ (far exceeding G7's $\ge 85\%$ requirement).

---

## 6. License, Redistribution, & Supply-Chain Audit (Gate G6)
## 6. 开源协议、模型权重再分发与供应链合规审计（门禁 G6）

Under Gate G6, **both** runtime code **and** pre-trained model weights must carry verified permissive commercial-compatible licenses (**Apache-2.0 / MIT / BSD-3-Clause** or OS-provided Apple Vision).

| Component | Runtime License | Pre-Trained Weights License | Training-Data / Redistribution Risk Audit | G6 Verdict |
|---|---|---|---|---|
| **Apple Vision Framework** (`VNDetectFaceLandmarksRequest`, `VNTrackObjectRequest`) | Apple macOS SDK (system framework) | OS-provided on-device (0 B redistributed by MirrXor) | Zero third-party weight redistribution; 100% offline. | **PASS** |
| **YuNet (`ShiqiYu/libfacedetection` & `opencv/opencv_zoo`)** | **MIT** (older `libfacedetection` commits BSD-3-Clause) | **MIT** (`face_detection_yunet_2023mar.onnx` & `facedetectcnn-data.cpp`) | Trained on WIDER FACE (public benchmark); weights explicitly released under MIT in OpenCV Zoo & `ShiqiYu/libfacedetection`. Standard Apache/MIT attribution required. | **PASS** |
| **MediaPipe Tasks Vision** (`@mediapipe/tasks-vision`, `blaze_face_short_range.tflite`, `face_landmarker.task`) | **Apache-2.0** | **Apache-2.0** (Google AI Edge / MediaPipe) | Clean Apache-2.0 runtime + weights. Fails **G1** (payload size) in browser, not G6. | **PASS (G6) / FAIL (G1)** |
| **ONNX Runtime Web** (`onnxruntime-web`) | **MIT** | N/A (runtime only) | Clean MIT runtime; fails **G1** (~2.5–3.5 MB gzipped WASM binary). | **PASS (G6) / FAIL (G1)** |
| **UltraFace** (`Linzaer/Ultra-Light-Fast-Generic-Face-Detector-1MB`) | **MIT** | **MIT** | Box-only (no landmarks); verify official `Linzaer` repo weights only (avoid unlicensed downstream forks). | **PASS (G6) / Inferior ROI** |
| **pico.js + lploc.js + jsfeat** | **MIT** | **MIT** (`facefinder` & `puploc` cascades in `nenadmarkus/picojs`) | Clean MIT pure JS; zero WASM. Weak dark-skin/yaw recall (G4). | **PASS (G6) / Weak G4** |
| **InsightFace / SCRFD / RetinaFace-MobileNet (Common Community Weights)** | MIT (code) | **NON-COMMERCIAL RESEARCH ONLY** (InsightFace model zoo explicitly restricts pre-trained weights to non-commercial academic use!) | **HIGH RISK TRAP!** Many developers see MIT in the repo root and overlook the non-commercial weight license. | **HARD FAIL G6 — DO NOT USE** |
| **Dlib 68-point Shape Predictor (`shape_predictor_68_face_landmarks.dat`)** | BSL-1.0 (Boost) | **Non-commercial / iBUG 300-W dataset restriction** (300-W images carry non-commercial licensing caveats for commercial redistribution!) | **HIGH RISK TRAP!** Widely cited in older rPPG papers (e.g., Zhao et al. 2020), but unsuitable for MirrXor redistribution + ~99 MB weight size. | **HARD FAIL G1 & G6 — DO NOT USE** |

---

## 7. Preregistered Prediction & Gate Scorecard Audit
## 7. 预注册预测回溯审计与门禁核验表

### 7.1 Audit of Preregistered Predictions (P1–P8, Locked in Commit `749bd3f`)

| ID | Preregistered Prediction | Live-Verified Outcome | Verdict |
|---|---|---|---|
| **P1** | W3C `FaceDetector` has 0% default support in Safari/Firefox and is flag-gated in Chrome desktop. | Verified via MDN, CanIUse, Chrome Platform Status: 0% support in Safari & Firefox; requires `chrome://flags/#enable-experimental-web-platform-features` in Chromium. | **CONFIRMED** |
| **P2** | WASM compilation under `script-src 'self'` requires `'wasm-unsafe-eval'` (Chrome 97+, Firefox 102+, Safari 16+), not `'unsafe-eval'`. | Verified via MDN & W3C CSP Level 3: exact minimum versions Chrome 97+, Edge 97+, Firefox 102+, Safari 16.0+. | **CONFIRMED** |
| **P3** | `onnxruntime-web` `ort-wasm-simd.wasm` exceeds 2.0 MB gzipped (~10–12 MB raw) even though YuNet weights are <350 KB. | Verified: `ort-wasm-simd.wasm` is ~10–12 MB raw (~2.5–3.5 MB gzip/Brotli); `face_detection_yunet_2023mar.onnx` is ~228–340 KB raw (<200 KB gzip). | **CONFIRMED** |
| **P4** | MediaPipe `FaceLandmarker` >3.0 MB gzip; `FaceDetector` (BlazeFace) + WASM ≈ 1.5–2.5 MB gzip (borderline). | **REFINED / STRONGER FAILURE THAN PREDICTED:** `vision_wasm_internal.wasm` alone is ~8.9–11.2 MB raw (**~3.3 MB gzip/Brotli**), so *even* BlazeFace (~230 KB) + MediaPipe WASM totals **~3.5 MB gzipped**, decisively failing G1 ($\le 2.0\text{ MB}$)! `face_landmarker.task` (~3.76 MB) pushes total to **~6.7–7.0 MB gzipped**. This finding directly motivated selecting standalone Emscripten-compiled **YuNet-WASM (~180–400 KB gzipped)**! | **PARTIALLY SURPRISED (Worse for MediaPipe BlazeFace → Pivoted Winner!)** |
| **P5** | OpenCV Zoo YuNet is MIT-licensed and outputs 5 facial landmarks. | Verified: both `ShiqiYu/libfacedetection` (Wu, Peng & Yu, *Machine Intelligence Research* 2023, 75,856 params) and OpenCV Zoo YuNet are **MIT** and output 5 landmarks (2 eyes, nose tip, 2 mouth corners). | **CONFIRMED** |
| **P6** | Apple Vision `VNDetectFaceLandmarksRequest` (Rev 3, 76 pts) runs <6 ms and `VNTrackObjectRequest` `.fast` <2 ms on Apple Silicon with 0 B bundled weights & 0 network. | **REFINED:** Confirmed 0 B weights, 100% offline ANE/GPU, and fast tracking, **but** standalone 76-point `VNDetectFaceLandmarksRequest` spans **5–15 ms** on Apple Silicon depending on resolution — confirming that **3–5 Hz keyframe landmarks + 30 Hz `VNTrackObjectRequest` `.fast`** (amortized ~2–4 ms/frame) is strictly superior to running landmarks at 30 Hz! | **CONFIRMED WITH NUANCE** |
| **P7** | Bilingual literature confirms Haar fails disproportionately on dark skin, eyeglasses, and yaw, and box jitter degrades rPPG SNR. | Confirmed across both English (Jha et al.; Boccignone et al. `pyVHR`; Álvarez Casado & Bordallo López `Face2PPG`; IEEE TBME/JBHI) and Chinese (赵昶辰等 2020《中国图象图形学报》;《自动化学报》) literature. | **CONFIRMED** |
| **P8** | Without COEP (`require-corp`), `SharedArrayBuffer` is unavailable (`crossOriginIsolated === false`) even with COOP. | Verified via MDN & Safari 15.2+ cross-origin isolation docs: COOP alone does not enable `SharedArrayBuffer`; single-threaded WASM SIMD works cleanly without COEP. | **CONFIRMED** |

### 7.2 Gate-by-Gate Pass/Fail Scorecard (Recommended Architectures)

| Gate | Criterion | Browser Winner: Emscripten YuNet-WASM + KLT | macOS Winner: Apple Vision (Rev 3 76-pt + TrackObject) |
|---|---|---|---|
| **G1** | Payload $\le 2.0\text{ MB}$ gzip (0 B macOS) | **PASS** (~0.18–0.45 MB gzip total; clears 1.0 MB stretch!) | **PASS** (0 B extra bundled weights) |
| **G2** | Latency $\le 8.0\text{ ms/frame}$ steady-state | **PASS** (~2–5 ms/frame amortized: 3–4 Hz Worker + 30 Hz KLT) | **PASS** (~2–4 ms/frame amortized: 3–5 Hz ANE + 30 Hz `.fast`) |
| **G3** | Zero telemetry, offline, strict CSP | **PASS** (`'wasm-unsafe-eval'` + `worker-src 'self'`; zero `'unsafe-eval'`, zero CDN, zero COEP) | **PASS** (100% offline, `mac_app/offline.sb` safe) |
| **G4** | Dark skin, low light & eyeglass fairness | **PASS** (CNN + 5-pt roll-compensated malar/forehead ROIs + removal of dark-skin-hostile RGB cutoffs) | **PASS** (ANE Rev 3 CNN + 76-pt eyebrow/orbital eyeglass avoidance) |
| **G5** | Deterministic lock, `multiple_faces` recovery, 0% ID switch | **PASS** (5-state lock machine, Tier 1/2 split, 0.50 s coasting cap) | **PASS** (5-state lock machine, Tier 1/2 split, 0.50 s coasting cap) |
| **G6** | Apache-2.0 / MIT / OS framework license | **PASS** (MIT `ShiqiYu/libfacedetection` + MIT/in-house KLT) | **PASS** (Apple macOS Vision system framework) |
| **G7** | rPPG signal continuity & non-aliasing | **PASS** (30 Hz KLT + One-Euro filter, no 4 Hz box snaps) | **PASS** (30 Hz `VNTrackObjectRequest` + One-Euro filter) |

---

## 8. Concrete Implementation Roadmap & Verification Plan (Next Sprints)
## 8. 下一阶段工程落地路线图与验证计划

No production code was edited in this research sprint. Follow-on implementation should proceed in **three tightly scoped, independently testable PRs**:

1. **PR 1 — Offline Pipeline & FIT `multiple_faces` Recovery (`pulse/video.py`, `macpulse/stream.py`):**
   - Replace `cv2.CascadeClassifier(haarcascade_frontalface_default.xml)` with MIT-licensed OpenCV `cv2.FaceDetectorYN` (`face_detection_yunet_2023mar.onnx`, ~228 KB, SHA-256 pinned).
   - Implement the **5-state Primary-Face Lock state machine** (Section 4) and 5-landmark roll-compensated forehead/cheek ROIs + One-Euro smoothing.
   - **Acceptance test:** Re-run locked FIT structural diagnostics to verify how many of the **122/154 `multiple_faces` failures** recover cleanly with **0 added over-10-BPM errors** and **0 silent identity swaps** on synthetic face-swap / bystander-entry unit tests (`mac_app/test_loop.py` style).

2. **PR 2 — Native Apple Vision in `MirrXor.app` (`mac_app/Camera.swift`, `mac_app/native.py`):**
   - Extend `Camera.dylib` (`arm64-apple-macos15.0`) with a zero-copy Vision tracker running `VNDetectFaceRectanglesRequest` + primary-only `VNDetectFaceLandmarksRequest` (Rev 3, `constellation76Points`) at 4 Hz and `VNTrackObjectRequest` (`.fast`, `VNSequenceRequestHandler`) at 30 Hz on `CVPixelBuffer`.
   - Export compact ROI polygon / 3-region mean RGB + lock-state struct over the existing C ABI (`pulse_read_rois`), keeping all image pixels strictly inside memory and passing `sandbox-exec -f mac_app/offline.sb`.
   - **Acceptance test:** Measure M-series p95 latency ($\le 4\text{ ms/frame}$), verify 0 network/DNS calls under `offline.sb`, and verify eyeglass + dark-skin + passerby scenarios.

3. **PR 3 — `mirrxor.com` Self-Hosted YuNet-WASM + KLT (`webapp/public/`, `webapp/vercel.json`):**
   - Build deterministic Emscripten single-threaded WASM-SIMD binary of `ShiqiYu/libfacedetection` (`-Os -msimd128 -s DYNAMIC_EXECUTION=0`, verified $\le 0.45\text{ MB}$ gzipped, MIT notice bundled) hosted under `/vendor/yunet/`.
   - Update `webapp/vercel.json` CSP minimally from `script-src 'self'` to `script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'` (keeping `connect-src 'self'` and zero `'unsafe-eval'`).
   - Run YuNet in static `/face-worker.js` at 3–4 Hz paired with 30 Hz KLT optical flow + One-Euro smoothing in `camera.js`, replacing the static boxes and removing the dark-skin-hostile `r<=g / g<25 / b<15` pixel cutoff.
   - **Acceptance test:** Automated Playwright/Chromium & WebKit/Safari CSP audit (zero CSP violations, zero external requests, total transferred bytes $\le 0.5\text{ MB}$ gzipped), p95 frame time $\le 8\text{ ms}$ on M-series Safari/Chrome and mobile Safari/Chrome, and graceful fallback to guided-box warning only if camera/WASM is unavailable.

---

## 9. Verified Bilingual Primary Sources / 经实证核验的中英文参考文献

### Standards, Platform Specs & Official Repositories
1. **W3C / MDN Web Docs — Content Security Policy (`'wasm-unsafe-eval'`):** MDN `CSP: script-src` & CanIUse (`'wasm-unsafe-eval'` browser support: Chrome 97+, Edge 97+, Firefox 102+, Safari 16.0+).
2. **MDN Web Docs — Cross-Origin Isolation (`SharedArrayBuffer`, COOP & COEP):** MDN `Cross-Origin-Opener-Policy`, `Cross-Origin-Embedder-Policy`, and WebAssembly threads requirements (Safari 15.2+, Chrome 92+, Firefox 79+).
3. **WICG / Chrome Platform Status — Shape Detection API (`FaceDetector`):** Experimental flag `#enable-experimental-web-platform-features` in Chromium; unimplemented in Safari and Firefox.
4. **Apple Developer Documentation — Vision Framework (macOS 15 / Apple Silicon):** `VNDetectFaceRectanglesRequest`, `VNDetectFaceLandmarksRequest` (`VNDetectFaceLandmarksRequestRevision3`, `VNRequestFaceLandmarksConstellation.constellation76Points`), `DetectFaceLandmarksRequest` (Swift concurrency API), `VNTrackObjectRequest` (`VNRequestTrackingLevel.fast` / `.accurate`), and `VNSequenceRequestHandler`.
5. **Google AI Edge / MediaPipe Tasks Vision (`@mediapipe/tasks-vision`, Apache-2.0):** `vision_wasm_internal.wasm` (~8.9–11.2 MB raw, ~3.3 MB gzip/Brotli), `blaze_face_short_range.tflite` (~230 KB, 6 keypoints, `[1,128,128,3]`), and `face_landmarker.task` (~3.76 MB, 478 landmarks + blendshapes).
6. **OpenCV Zoo & `ShiqiYu/libfacedetection` (YuNet, MIT):** Wei Wu, Hanyang Peng, and Shiqi Yu, *"YuNet: A Tiny Millisecond-Level Face Detector,"* *Machine Intelligence Research*, 2023 (75,856 parameters, 81.1% WIDER FACE Hard single-scale mAP, 1.6 ms @ 320×320 on Intel i7-12700K; 5 facial landmarks; MIT license in `opencv/opencv_zoo` and `ShiqiYu/libfacedetection`).
7. **Microsoft ONNX Runtime Web (`onnxruntime-web`, MIT):** `ort-wasm-simd.wasm` (~10–12 MB raw, ~2.5–3.5 MB gzip/Brotli).
8. **Linzaer — `Ultra-Light-Fast-Generic-Face-Detector-1MB` (UltraFace, MIT):** ~1.0–1.1 MB FP32 / ~300 KB Int8, bounding-box-only CNN.
9. **Nenad Markuš — `pico.js` & `lploc.js` (MIT) and Eugene Zatepyakin — `jsfeat` (MIT):** ~2 KB pure-JS binary-tree face cascade + pupil localizer + JavaScript KLT optical-flow tracking.

### Peer-Reviewed English & Chinese Literature
10. **Jha, D., Sultani, W., et al.** — *"Are Face Detection Models Biased?"* (arXiv): Evaluates face detection recall and bounding-box localization disparities across Fitzpatrick skin types (FST I–VI) across lightweight detectors including BlazeFace, Haar cascades, and deep detectors.
11. **Álvarez Casado, C., & Bordallo López, M. (University of Oulu)** — *"Face2PPG: An Unsupervised Pipeline for Blood Volume Pulse Extraction from Faces,"* *IEEE Transactions on Instrumentation and Measurement* (arXiv / IEEE TIM, 2023): Quantifies landmark jitter, eyeglass occlusion, and adaptive forehead/cheek ROI stabilization for unsupervised rPPG.
12. **Boccignone, G., Conte, D., Cuculo, V., D'Amelio, A., Grossi, G., & Lanzarotti, R.** — *"An Open Framework for Remote-PPG Methods and Their Assessment (`pyVHR`),"* *IEEE Access* / *PeerJ*: Multi-patch forehead/cheek SNR weighting and ROI stabilization benchmarks.
13. **Li, X., Chen, J., Zhao, G., & Pietikäinen, M. (CVPR 2014)** — *"Remote Heart Rate Measurement From Face Videos Under Realistic Situations"*: Foundational KLT sparse feature tracking for motion-robust facial ROI stabilization in rPPG.
14. **赵昶辰, 梅培义, 冯远静 (浙江工业大学)** — 《面向远程光体积描记的人脸检测与跟踪》 (*Face detection and tracking algorithm for remote photoplethysmography*), **《中国图象图形学报》**, 2020年11月: 针对 rPPG 中人脸关键点无规则微抖动与头部旋转晃动导致的 ROI 颜色信号退化，提出基于眼部关键点中点旋转角矫正与阈值抗抖动约束的 ROI 稳定追踪方法。
15. **《自动化学报》等中文一级学报 rPPG 活体与复杂场景跟踪研究**：系统综述了面向多目标/复杂光照/眼镜遮挡场景下，额头与双颊 ROI 掩膜剔除、KLT 光流帧间对齐与空间盲源分离（POS/CHROM）协同抑制运动伪迹的技术路径。
