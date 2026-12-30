# Preregistered Feasibility Study: macOS AVFoundation & Browser MediaStreamTrack AWB/Exposure Lock for Facial rPPG
# 预注册可行性研究：macOS AVFoundation 与浏览器 MediaStreamTrack 白平衡/曝光锁定在面部 rPPG 中的可行性

> **Status:** `PREREGISTERED (PRE-SEARCH)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-camera-isp-lighting` (based on `origin/main` at `cf835de`)
> **Protocol Lock:** This preregistration was authored, committed, and pushed **before any web search or external documentation lookup** was executed. All research questions, evidence tiers, falsifiable hypotheses, quantitative pre-search predictions, and Go / Conditional-Go / No-Go integration rules below are locked prior to evidence retrieval.

---

## 1. Motivation & Operational Context (背景与问题动机)

Real-world MacBook Pro testing of MirrXor (`MirrXor.app` and `mirrxor.com`) identified **`awb step`** (abrupt Auto White Balance color-temperature / RGB-gain transitions in the camera ISP) as a top cause of withheld pulse readings (e.g., `Fresh 0:10 / Withheld 0:32`). Because remote photoplethysmography (rPPG) extracts sub-percent pulsatile chrominance modulations across RGB channels, discrete ISP AWB/AE/tone-mapping steps inject step/impulse artifacts orders of magnitude larger than the cardiac pulse signal, forcing MirrXor's AWB step guard to withhold output.

Current baseline capture pipelines in the MirrXor codebase:
- **`mirrxor.com` ([browser/site/app.js](file:///Volumes/bujji1/qxlszm6/mirror/sprint-camera-isp-lighting/browser/site/app.js))**: Calls `navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30, max: 30 } }, audio: false })` without querying `MediaStreamTrack.getCapabilities()` or calling `applyConstraints()` for `whiteBalanceMode`, `exposureMode`, `colorTemperature`, `exposureTime`, or `iso`.
- **`MirrXor.app` (sibling Mac branches, e.g., `mac_app/Camera.swift`)**: Uses a native Swift `AVFoundation` bridge (`AVCaptureSession` + `AVCaptureVideoDataOutput`, `kCVPixelFormatType_32BGRA`, `AVCaptureDevice.DiscoverySession` for `[.builtInWideAngleCamera, .external, .continuityCamera]`) without calling `lockForConfiguration()`, locking AWB/AE/FPS, or inspecting/disabling macOS Video Effects (Center Stage, Portrait, Studio Light).

Before investing engineering effort in capture-time ISP locking (native AVFoundation, USB UVC control, or browser `MediaStreamTrack` constraints), we must determine definitively what macOS hardware, Apple's OS/ISP stack, and macOS web browsers actually permit vs. silently ignore or disallow.

---

## 2. Preregistered Research Questions (预注册研究问题)

1. **Q1 — Apple Silicon MacBook Built-In Cameras (`AVCaptureDevice` on macOS):**
   On Apple Silicon MacBooks (M1–M5 built-in FaceTime HD 720p/1080p and 12MP Center Stage cameras), which `AVCaptureDevice` controls are genuinely supported vs. unavailable in the macOS SDK or silently returning `false` at runtime? Specifically:
   - `isWhiteBalanceModeSupported(.locked)` and custom RGB gains (`setWhiteBalanceModeLocked(with:)`, `isLockingWhiteBalanceWithCustomDeviceGainsSupported`, `deviceWhiteBalanceGains`);
   - `isExposureModeSupported(.locked)` and custom shutter/ISO (`setExposureModeCustom(duration:iso:)`, `exposureDuration`, `iso`, `exposureTargetBias`);
   - Frame-rate / duration locking (`activeVideoMinFrameDuration`, `activeVideoMaxFrameDuration`, `isLowLightBoostEnabled` / automatic low-light FPS reduction);
   - macOS Video Effects: Center Stage (`centerStageControlMode`, `isCenterStageEnabled`, `isCenterStageActive`), Portrait (`isPortraitEffectActive`), Studio Light (`isStudioLightActive`), Background Replacement, and Reaction Effects (`reactionEffectsEnabled`).

2. **Q2 — iPhone Continuity Camera vs. External USB UVC Webcams on macOS:**
   - Does **iPhone Continuity Camera** (`AVCaptureDevice.DeviceType.continuityCamera`) expose locked AWB/AE or custom ISO/shutter/WB gains to macOS `AVFoundation`, or does macOS restrict it to the same macOS `AVCaptureDevice` / CMIO subset?
   - What do external **USB UVC webcams** (e.g., Logitech Brio, Logitech C920/C922, Elgato Facecam, OBSBOT) allow on macOS via:
     (a) `AVFoundation` (`AVCaptureDevice` `.locked` modes), vs.
     (b) Direct USB UVC Processing Unit / Camera Terminal control transfers (`uvc-util`, `libuvc`, `IOKit` / `IOUSBHost`, macOS `UVCAssistant` / `CMIOExtension` behavior on Sonoma/Sequoia/Tahoe, and App Sandbox / entitlement constraints)?

3. **Q3 — macOS Browsers (`MediaStreamTrack.getCapabilities()` / `applyConstraints()`):**
   In **Chrome**, **Edge** (Chromium), and **Safari** (WebKit) on macOS, verified against the W3C MediaCapture-Image specification (`whiteBalanceMode`, `colorTemperature`, `exposureMode`, `exposureTime`, `iso`), Chromium/WebKit source code, and bug trackers:
   - Do `whiteBalanceMode: "manual"` and `exposureMode: "manual"` actually exist in `getCapabilities()` and lock ISP white balance/exposure on **MacBook built-in cameras**, **Continuity Camera**, and **external UVC webcams**, or are they unimplemented, omitted, or silently ignored?

4. **Q4 — Concrete Engineering Recommendations for `MirrXor.app` and `mirrxor.com`:**
   Based strictly on verified hardware/OS/browser behavior, provide a concrete, prioritized engineering architecture for:
   - **`MirrXor.app`**: Native Swift `AVFoundation` bridge (`Camera.swift`) vs. PySide6/OpenCV (`cv2.VideoCapture`), optional UVC control path, macOS Video Effects detection/gating, CFR frame-duration locking, and capture-time + algorithmic mitigations for un-lockable built-in MacBook ISP AWB steps.
   - **`mirrxor.com`**: Exact browser constraint strategy, capability-probing telemetry, Safari vs. Chromium parity, lighting/camera UX guidance, and failure-mode avoidance.

---

## 3. Evidence Tiers & Bilingual Verification Standard (证据分级与双语核验标准)

- **Tier 1 (Authoritative Primary Sources):**
  - Official Apple Developer Documentation (`AVCaptureDevice`, macOS vs. iOS SDK availability annotations, `AVCaptureDevice.WhiteBalanceMode`, `AVCaptureDevice.ExposureMode`, Video Effects APIs, WWDC session transcripts/docs, CoreMediaIO / UVC documentation).
  - W3C `MediaStream Image Capture` (`mediacapture-image`) specification and MDN compatibility tables cross-checked against actual engine code.
  - Upstream source code and official issue trackers: Chromium (`media/capture/video/apple/`, `video_capture_device_avfoundation.mm`, `video_capture_device_darwin.mm`, `uvc_control`, Chromium Issue Tracker), WebKit (`Source/WebCore/platform/mediastream/mac/`, WebKit Bugzilla), and OpenCV (`modules/videoio/src/cap_avfoundation_mac.mm`).
- **Tier 2 (Reproducible Engineering & Hardware Telemetry):**
  - Open-source macOS camera/UVC utilities and their hardware test matrices / issue trackers (`uvc-util`, `libuvc`, `CameraController`, OBS Studio macOS AVFoundation/UVC issues, FFmpeg `avfoundation`, GStreamer).
  - Reproducible English and Chinese engineering reports (Apple Developer Forums, GitHub issues/gists dumping `isWhiteBalanceModeSupported` / `getCapabilities()` on M1–M5 MacBooks, 知乎, 掘金, CSDN, 博客园, V2EX, and Chinese rPPG / OpenCV / macOS AVFoundation engineering write-ups).
- **Tier 3 (Corroborating Notes Only):**
  - Q&A threads or blog posts without code/capability dumps; used only to corroborate Tier 1/2 findings and never as sole proof of API support.

All claims must cite live-verified URLs/identifiers, explicitly distinguishing **SDK availability** (compiles on macOS) from **runtime hardware support** (`is*Supported(...) == true` and verified effect on pixel output).

---

## 4. Falsifiable Hypotheses & Quantitative Pre-Search Predictions (可证伪假设与预注册定量预测)

| ID | Hypothesis (假设) | Quantitative Pre-Search Prediction (定量预测) | Falsification Criterion (证伪条件) |
|---|---|---|---|
| **H1** | **Apple Silicon Built-In FaceTime HD / Center Stage `AVCaptureDevice` Lock Support:** On macOS, iOS-style custom manual exposure/ISO (`setExposureModeCustom`) and custom RGB white balance gains (`setWhiteBalanceModeLocked(with:)`) are unavailable on macOS SDK, AND on built-in Apple Silicon MacBook cameras `isWhiteBalanceModeSupported(.locked)` / `isExposureModeSupported(.locked)` either return `false` or are unsupported by the built-in ISP, while frame duration (`activeVideoMinFrameDuration` / `activeVideoMaxFrameDuration`) is configurable within the active format's supported ranges. | **P1:** `0` Apple Silicon MacBook built-in models (M1–M5) support custom ISO + shutter duration + manual RGB WB gains via public macOS `AVCaptureDevice`. On M1–M5 built-in cameras, `isWhiteBalanceModeSupported(.locked)` and `isExposureModeSupported(.locked)` are predicted to return `false` on built-in Apple Silicon ISP cameras (contrast with older Intel MacBooks or certain UVC cameras). | Falsified if official Apple docs or reproducible M1–M5 hardware dumps confirm `isWhiteBalanceModeSupported(.locked) == true` and `isExposureModeSupported(.locked) == true` holding WB/AE flat on built-in Apple Silicon cameras, OR if macOS SDK exposes `setWhiteBalanceModeLocked(with:)` / `setExposureModeCustom` for built-in cameras. |
| **H2** | **macOS Video Effects (Center Stage, Portrait, Studio Light, Reactions):** Apple exposes programmatic app control for **Center Stage** (`centerStageControlMode = .app` / `.cooperative`, `isCenterStageEnabled = false`), whereas **Portrait** (`isPortraitEffectActive`) and **Studio Light** (`isStudioLightActive`) are read-only user-controlled Control Center states that apps can observe (to warn/withhold) but cannot programmatically disable. | **P2:** `1` of the 3 lighting/framing Video Effects (Center Stage) supports programmatic app-level disablement via public `AVCaptureDevice` class properties; Portrait and Studio Light have `0` public setters to force them off (read-only status observation + optional system UI invocation only). | Falsified if macOS 13–26 `AVCaptureDevice` provides public writable APIs that disable Portrait Mode or Studio Light without user interaction in Control Center, OR if Center Stage lacks `.app` disable control. |
| **H3** | **iPhone Continuity Camera via macOS `AVFoundation`:** Continuity Camera (`AVCaptureDevice.DeviceType.continuityCamera`) exposes the macOS `AVCaptureDevice` surface (not iOS manual camera controls), so it does NOT unlock iOS `setExposureModeCustom` / `setWhiteBalanceModeLocked(with:)` from a macOS host app, and `.locked` AWB/AE support is either `false` or restricted by Apple's Continuity Camera CMIO layer. | **P3:** Continuity Camera exposes `0` manual ISO/shutter/custom-WB-gain APIs to macOS host apps via `AVFoundation`; `.locked` WB/AE mode support is predicted `false` (or unverified/ignored compared to running an iOS app natively on the iPhone). | Falsified if macOS `AVCaptureDevice` targeting `.continuityCamera` returns `true` for `isWhiteBalanceModeSupported(.locked)` and `isExposureModeSupported(.locked)` and demonstrably freezes WB/AE on the iPhone stream. |
| **H4** | **External USB UVC Webcams on macOS (`AVFoundation` vs. Direct USB UVC):** `AVFoundation` provides limited/inconsistent `.locked` WB/AE support across external UVC cameras, whereas direct USB UVC control transfers (`uvc-util` / `IOKit` `IOUSBDeviceInterface` / `IOUSBHost`) reliably lock AWB (`auto-white-balance-temp = false`, fixed `white-balance-temp`) and AE (`auto-exposure-mode = 1` manual, fixed `exposure-time-abs`, `gain`) on UVC-compliant cameras (e.g., Logitech Brio, C920) — while built-in Apple Silicon cameras are non-UVC ISP devices and cannot be controlled via UVC. | **P4:** `>= 2` mainstream UVC webcams (including Logitech C920 and Brio) are documented as supporting AWB + AE manual lock on macOS via `uvc-util` / USB UVC control requests, while `0` Apple Silicon built-in MacBook cameras appear as UVC devices to `uvc-util`. Direct USB UVC control requires non-sandboxed execution or explicit USB entitlements on macOS. | Falsified if macOS Sonoma/Sequoia/Tahoe `UVCAssistant` blocks third-party UVC control transfers even outside App Sandbox, OR if `AVFoundation` itself reliably locks WB & AE across standard UVC cameras without needing `IOKit`/UVC. |
| **H5** | **macOS Browser `MediaStreamTrack` Image Capture (Chrome/Edge vs. Safari):** W3C `mediacapture-image` (`whiteBalanceMode`, `colorTemperature`, `exposureMode`, `exposureTime`, `iso`) is NOT implemented in Safari/WebKit on macOS. In Chrome/Edge on macOS, Chromium's capture backend only exposes AWB/AE Image Capture controls for UVC devices (if implemented via macOS UVC backend) and exposes NO working `whiteBalanceMode` / `exposureMode` lock on built-in Apple Silicon MacBook cameras. | **P5:** Safari on macOS exposes `0/5` of `{whiteBalanceMode, colorTemperature, exposureMode, exposureTime, iso}` in `track.getCapabilities()`. Chrome & Edge on macOS expose `0` working `whiteBalanceMode`/`exposureMode` locks on built-in Apple Silicon FaceTime HD cameras; any support is restricted to external USB UVC webcams (exact Chromium macOS backend status to be verified in source). | Falsified if Safari/WebKit on macOS implements `whiteBalanceMode`/`exposureMode` constraints, OR if Chrome/Edge on macOS demonstrably locks built-in Apple Silicon FaceTime HD AWB via `applyConstraints({ whiteBalanceMode: 'manual' })`. |
| **H6** | **MirrXor Capture Stack (`Camera.swift` AVFoundation vs. PySide6/OpenCV):** OpenCV's macOS AVFoundation backend (`cap_avfoundation_mac.mm`) does not implement `CAP_PROP_AUTO_WB`, `CAP_PROP_WB_TEMPERATURE`, `CAP_PROP_AUTO_EXPOSURE`, `CAP_PROP_EXPOSURE`, or Video Effects introspection, making OpenCV strictly worse than MirrXor's native Swift `AVFoundation` bridge (`Camera.swift`) for ISP control and diagnostics. | **P6:** OpenCV `cap_avfoundation_mac.mm` supports `0` of `{CAP_PROP_AUTO_WB, CAP_PROP_WB_TEMPERATURE, CAP_PROP_AUTO_EXPOSURE, CAP_PROP_EXPOSURE}` on macOS, confirming that MirrXor must stay on its native Swift bridge (and optionally add a macOS UVC helper for external cameras) rather than using OpenCV for capture control. | Falsified if upstream OpenCV `cap_avfoundation_mac.mm` implements working macOS AWB/AE lock properties. |

---

## 5. Preregistered Go / Conditional-Go / No-Go Integration Rules (预注册集成决策规则)

### Decision Gate A — `MirrXor.app` Built-In Apple Silicon Hardware AWB/AE Lock
- **GO:** Official Apple docs + verified Apple Silicon (M1–M5) runtime evidence confirm `isWhiteBalanceModeSupported(.locked) == true` AND `isExposureModeSupported(.locked) == true` (or custom gain/exposure APIs) on built-in MacBook cameras with demonstrated WB/AE hold.
- **CONDITIONAL-GO:** Built-in MacBook cameras support only a subset of capture hygiene controls (e.g., CFR `activeVideoMinFrameDuration`/`MaxFrameDuration`, Center Stage programmatic disable, Portrait/Studio Light status detection, or `.locked` on specific hardware/OS versions only), while full AWB/AE lock requires an external USB UVC camera via a UVC control helper (or an iOS companion app running native iOS `AVFoundation`).
- **NO-GO (for relying on built-in MacBook ISP lock to cure `awb step`):** Built-in Apple Silicon MacBook cameras return `false` / ignore `.locked` AWB/AE in macOS `AVFoundation` and cannot be controlled via UVC. Action: DO NOT promise or depend on built-in AWB lock; instead combine `Camera.swift` capture hygiene (FPS lock, Center Stage off, Portrait/Studio Light warning/gating, optional capability-gated lock for external UVC cameras) with algorithmic AWB-step resilience and lighting UX guidance.

### Decision Gate B — `mirrxor.com` Browser `MediaStreamTrack` AWB/AE Lock
- **GO:** Both Chromium (Chrome/Edge) and Safari on macOS expose and honor `whiteBalanceMode: "manual"` and `exposureMode: "manual"` on MacBook built-in cameras.
- **CONDITIONAL-GO (Best-Effort Progressive Enhancement Only):** Chromium exposes working controls only on external UVC cameras (or non-MacBook platforms) while built-in MacBook cameras and Safari lack/ignore them. Action: Feature-detect via `track.getCapabilities()`, apply non-fatal `advanced` constraints only when advertised (never `exact`), log effective `getSettings()` for diagnostics, and rely on lighting UX + algorithmic AWB-step handling for MacBook/Safari users.
- **NO-GO (for mandatory browser AWB/AE lock):** Browser AWB/AE constraints are unimplemented or ignored across MacBook built-in cameras and Safari; mandatory locking would break capture or give false assurance.

---

## 6. Evidence Findings & Verification (To Be Populated Post-Preregistration)

*Locked pre-search. Live evidence retrieval begins only after this preregistration commit is pushed to `origin/qxlsz/sprint-camera-isp-lighting`.*
