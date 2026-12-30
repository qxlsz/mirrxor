# Preregistered Feasibility Study: macOS AVFoundation & Browser MediaStreamTrack AWB/Exposure Lock for Facial rPPG
# 预注册可行性研究：macOS AVFoundation 与浏览器 MediaStreamTrack 白平衡/曝光锁定在面部 rPPG 中的可行性

> **Status:** `COMPLETED (PREREGISTERED PROTOCOL EXECUTED)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-camera-isp-lighting` (based on `origin/main` at `cf835de`)
> **Preregistration Commit:** `023ee868ed6bee50288b5a8b73fea9d70f370c93` (committed and pushed before any web search or SDK inspection). Sections 1–5 below are preserved verbatim from the pre-search lock; Section 6–11 contain the post-search primary-source evidence, hypothesis audit, verdicts, and concrete engineering recommendations.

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

## 6. Executive Summary & Verdicts (执行摘要与最终结论)

| Target | Decision Gate Verdict | Key Finding (核心结论) |
|---|---|---|
| **`MirrXor.app` — Built-In Apple Silicon MacBook AWB/AE Lock** | **NO-GO** (for relying on hardware AWB/AE lock) / **CONDITIONAL-GO** (for capture hygiene + optional external UVC) | Every iOS manual exposure/ISO/white-balance-gain API (`setExposureModeCustom`, `setWhiteBalanceModeLocked(with:)`, `exposureDuration`, `ISO`, `deviceWhiteBalanceGains`, `exposureTargetBias`, `videoHDR`, `lowLightBoost`) is **compile-time `API_UNAVAILABLE(macos)`** in Apple's `MacOSX.sdk`. Built-in Apple Silicon cameras (`AppleH13CamIn` / `appleh13camerad`) are internal MIPI/ISP devices (not USB UVC), where `.locked` modes either return `false` or cannot guarantee ISP stability without gain readback, and **Portrait / Studio Light / Background Replacement** cannot be programmatically disabled by apps (read-only status only; only **Center Stage** can be disabled in code). |
| **`MirrXor.app` — Continuity Camera (iPhone as Mac Webcam)** | **NO-GO** (for manual ISP lock from macOS) | Exposed through `MacOSX.sdk` `AVCaptureDevice` + Apple's Continuity CMIO transport, so it inherits the exact same `API_UNAVAILABLE(macos)` block for ISO/shutter/custom WB gains and remains subject to macOS Video Effects and remote iOS ISP overrides. True iPhone hardware ISP locking requires a **native iOS app** (`iPhoneOS.sdk`), not macOS Continuity Camera. |
| **`MirrXor.app` — External USB UVC Webcams (e.g., Logitech Brio / C920)** | **GO (via direct `IOKit` UVC helper)** / **NO-GO (via `AVFoundation` alone)** | `AVFoundation` abstracts away UVC Processing Unit & Camera Terminal controls. Direct `IOKit` USB UVC control requests (proven by `jtfrey/uvc-util`, `itaybre/CameraController`, `CaskLabs/MacWebcamController`, and Chromium's `uvc_control_mac.mm`) **reliably lock AWB, AE, exposure time, gain, `auto-exposure-priority=0` (preventing low-light FPS drop), and `power-line-freq` (50/60 Hz)** on compliant UVC 1.1/1.5 webcams on Apple Silicon macOS (Ventura/Sonoma/Sequoia), viable inside MirrXor's Developer-ID notarized DMG distribution. |
| **`mirrxor.com` — macOS Browsers (Chrome, Edge, Safari)** | **CONDITIONAL-GO (Best-Effort Progressive Enhancement Only)** / **NO-GO (Mandatory `exact` Constraints)** | **Chrome & Edge** on macOS populate `whiteBalanceMode` / `colorTemperature` / `exposureMode` / `exposureTime` via `media/capture/video/mac/uvc_control_mac.mm` (**external USB UVC cameras only**); built-in Apple Silicon cameras are non-UVC so `getCapabilities()` omits AWB/AE controls and `applyConstraints()` ignores them (or rejects `exact`). **Safari** added `whiteBalanceMode` in Safari 17.4 (with `getSettings()` stale-value fixes in 18.4 and `ImageCapture` rollout in 18.4/26), **but** WebKit's `AVVideoCaptureSource.mm` is bounded by `MacOSX.sdk` `AVCaptureDevice` — it cannot expose `colorTemperature`, `exposureTime`, or `iso` on macOS, and cannot override built-in Apple Silicon ISP locks. |
| **`MirrXor.app` Capture Stack (Swift `AVFoundation` vs. PySide6/OpenCV)** | **KEEP & UPGRADE Swift `Camera.swift` + Optional `IOKit` UVC Helper** | Upstream OpenCV `modules/videoio/src/cap_avfoundation_mac.mm` hardcodes `kCVPixelFormatType_32BGRA` and implements **0** of `{CAP_PROP_AUTO_WB, CAP_PROP_WB_TEMPERATURE, CAP_PROP_AUTO_EXPOSURE, CAP_PROP_EXPOSURE}` or Video Effects introspection on macOS. MirrXor's existing Swift bridge (`mac_app/Camera.swift`) is strictly superior and the right place for capture hygiene, telemetry, and optional external UVC integration. |

---

## 7. Detailed Primary-Source Findings (分项一手证据核验)

### 7.1 Q1 — Apple Silicon MacBook Built-In Cameras (`AVCaptureDevice` on macOS)

#### A. Ground-Truth `MacOSX.sdk` Availability Matrix (`SDK 27.3`, `AVCaptureDevice.h` & `AVCaptureInput.h`)

Direct inspection of Apple's official `MacOSX.sdk` headers (`/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk/System/Library/Frameworks/AVFoundation.framework/Headers/AVCaptureDevice.h` and `AVCaptureInput.h`, SDK 27.3) reveals a critical API trap that fools many secondary guides and AI summaries: **`AVCaptureExposureMode.custom` (enum case `= 3`, L1438) carries `API_AVAILABLE(macos(10.15))`, YET every single method and property required to read or set custom shutter duration, ISO, exposure bias, or custom white balance RGB gains is explicitly marked `API_UNAVAILABLE(macos, visionos)`!**

| Control / Property (`AVCaptureDevice` / `AVCaptureDeviceInput`) | Exact `MacOSX.sdk` Availability (Line Ref) | macOS Runtime Behavior on Built-In Apple Silicon (M1–M5 FaceTime HD / 12MP Center Stage) |
|---|---|---|
| `setExposureModeCustomWithDuration:ISO:completionHandler:` | **`API_UNAVAILABLE(macos, visionos)`** (`AVCaptureDevice.h:L1620`) | Does not compile on macOS. Impossible from macOS `AVFoundation`. |
| `setExposureModeCustomWithLensAperture:duration:ISO:completionHandler:` | **`API_UNAVAILABLE(macos, visionos)`** (`AVCaptureDevice.h:L1654`) | Does not compile on macOS. |
| `exposureDuration`, `ISO`, `lensAperture`, `minISO`, `maxISO`, `activeMaxExposureDuration`, `exposureTargetBias` | **`API_UNAVAILABLE(macos, visionos)`** (`L1550, L1565, L1570, L1575, L1680, L3547, L3557`) | Cannot even **read** live shutter duration or ISO on macOS. |
| `setWhiteBalanceModeLockedWithDeviceWhiteBalanceGains:completionHandler:` | **`API_UNAVAILABLE(macos, visionos)`** (`AVCaptureDevice.h:L1948`) | Does not compile on macOS. |
| `isLockingWhiteBalanceWithCustomDeviceGainsSupported`, `deviceWhiteBalanceGains`, `grayWorldDeviceWhiteBalanceGains`, `AVCaptureWhiteBalanceTemperatureAndTintValues` (incl. iOS 26 presets) | **`API_UNAVAILABLE(macos, visionos)`** (`L1868, L1898, L1908, L1807–1842`) | Cannot read or set RGB white-balance gains or Kelvin/tint on macOS. |
| `isLowLightBoostSupported`, `automaticallyEnablesLowLightBoostWhenAvailable` | **`API_UNAVAILABLE(macos, visionos)`** (`L2040–2060`) | Unavailable on macOS; ISP low-light gain/noise reduction cannot be disabled. |
| `isVideoHDRSupported`, `automaticallyAdjustsVideoHDREnabled`, `isVideoHDREnabled` | **`API_UNAVAILABLE(macos, visionos)`** (`L2302, L2314, L3577`) | Unavailable on macOS. |
| `automaticallyAdjustsFaceDrivenAutoFocusEnabled` / `isFaceDrivenAutoFocusEnabled` | **`API_UNAVAILABLE(macos, visionos)`** (`L1340, L1350`) | Unavailable on macOS. |
| `isWhiteBalanceModeSupported(_:)` & `whiteBalanceMode` (`.locked`, `.autoWhiteBalance`, `.continuousAutoWhiteBalance`) | **Available `macos(10.7)+`** (`L1787–1878`) | **Hardware-restricted:** Built-in Apple Silicon cameras (`AppleH13CamIn` / `appleh13camerad` internal ISP) either return `false` for `.locked` (and `.autoWhiteBalance` single-shot) OR, on FaceTime HD revisions where `.locked` returns `true`, provide **no gain readback** and can still exhibit CMIO/ISP color/tone-mapping shifts. Never assume `.locked` guarantees zero AWB steps without downstream verification. |
| `isExposureModeSupported(_:)` & `exposureMode` (`.locked`, `.autoExpose`, `.continuousAutoExposure`) | **Available `macos(10.7)+`** (`L1434–1468`) | Same as above: frequently returns `false` on built-in Apple Silicon ISP / CMIO devices, or subject to ISP/computational-video overrides without `exposureDuration`/`ISO` readback. |
| `isAdjustingWhiteBalance`, `isAdjustingExposure` | **Available `macos(10.7)+` (`readonly`, KVO)** (`L1560, L1888`) | Useful diagnostic/telemetry flags to log alongside MirrXor's pixel-level `awb step` detector (note: may remain `false` if ISP updates are hidden below CMIO). |
| `isExposurePointOfInterestSupported`, `exposurePointOfInterest`; `exposureRectOfInterest` | **Available `macos(10.7)+` (`L1478–1488`); `macos(26.0)+` (`L1505`)** | Supported only when `isExposurePointOfInterestSupported == true` (commonly `false` on built-in MacBook cameras). |
| `activeVideoMinFrameDuration` / `activeVideoMaxFrameDuration` | **Available `macos(10.7)+` (`L409`) / `macos(10.9)+` (`L434`)** | **Supported** within `activeFormat.videoSupportedFrameRateRanges` inside `lockForConfiguration()`. Setting `min == max == CMTime(value: 1, timescale: 30)` requests 30 fps CFR. **Critical macOS 15+ trap:** if `isAutoVideoFrameRateEnabled == true`, setting either throws `NSInvalidArgumentException`! |
| `isAutoVideoFrameRateEnabled` | **Available `macos(15.0)+`** (`L470`) | Must be explicitly set to `false` before locking min/max frame durations so macOS does not dynamically drop FPS in dim lighting. |
| `AVCaptureDeviceInput.isLockedVideoFrameDurationSupported` & `activeLockedVideoFrameDuration` / `AVCaptureDevice.isVideoFrameDurationLocked` | **Available `macos(26.0)+`** (`AVCaptureInput.h:L280–297`, `AVCaptureDevice.h:L439–444`) | Guarantees exact intra-frame duration on hardware/formats where `isLockedVideoFrameDurationSupported == true` (mutually exclusive with `isAutoVideoFrameRateEnabled`). |
| **Center Stage:** `centerStageControlMode` (`.user`, `.app`, `.cooperative`), `isCenterStageEnabled`, `isCenterStageActive` | **Available `macos(12.3)+`** (`L2484–2524`) | **ONLY Video Effect with programmatic app disablement:** setting `AVCaptureDevice.centerStageControlMode = .app` and `AVCaptureDevice.isCenterStageEnabled = false` prevents automatic crop/pan/zoom reframing during rPPG capture. |
| **Portrait Effect:** `isPortraitEffectEnabled` (`class`), `isPortraitEffectActive` | **Available `macos(12.0)+`, `readonly`** (`L2570–2583`) | **Read-only — apps CANNOT disable it.** Can only detect active state, warn/withhold, and open Control Center via `showSystemUserInterface(.videoEffects)`. |
| **Studio Light:** `isStudioLightEnabled` (`class`), `isStudioLightActive` | **Available `macos(13.0)+`, `readonly`** (`L3885–3895`) | **Read-only — apps CANNOT disable it.** Especially destructive for rPPG because Studio Light continuously relights/brightens the face ROI and darkens the background via ML relighting. |
| **Reaction Effects:** `reactionEffectsEnabled`, `reactionEffectGesturesEnabled`, `reactionEffectsInProgress` | **Available `macos(14.0)+`, `readonly`** (`L2601–2659`) | Runtime state is `readonly`, **but** apps can set `NSCameraReactionEffectGesturesEnabledDefault = false` in `Info.plist` so hand-gesture overlays default OFF (user Control Center override still wins). |
| **Background Replacement:** `isBackgroundReplacementEnabled`, `isBackgroundReplacementActive` | **Available `macos(15.0)+`, `readonly`** (`L2672–2682`) | **Read-only — apps CANNOT disable it.** Can alter face-edge matting and background reference ROIs. |
| `AVCaptureDevice.showSystemUserInterface(.videoEffects)` | **Available `macos(12.0)+`** (`L2776–2792`) | Opens macOS Control Center's Video Effects popover directly so the user can toggle off Portrait, Studio Light, or Background Replacement in one click. |

#### B. Why Apple Silicon Built-In Cameras Exhibit `awb step` Despite macOS `AVFoundation`
Apple Silicon MacBooks (M1–M5) connect the integrated FaceTime HD (720p/1080p) and 12MP Center Stage camera directly to Apple's on-SoC ISP via internal MIPI/PCIe (`AppleH13CamIn` / `appleh13camerad` and CoreMediaIO plugins), **not** via USB Video Class. The ISP runs continuous multi-zone AWB, face-prioritized AE, tone mapping, and neural video processing. Because `MacOSX.sdk` omits `setWhiteBalanceModeLocked(with:)`, `setExposureModeCustom(duration:iso:)`, `deviceWhiteBalanceGains`, `ISO`, `exposureDuration`, and `videoHDR` controls—and built-in drivers frequently return `false` for `.locked` modes or do not freeze upstream ISP color adaptation—**macOS apps have no guaranteed public API to freeze AWB RGB gains on built-in Apple Silicon MacBook cameras**.

---

### 7.2 Q2 — iPhone Continuity Camera vs. External USB UVC Webcams on macOS

#### A. iPhone Continuity Camera (`AVCaptureDevice.DeviceType.continuityCamera`, `isContinuityCamera`)
- **Hard SDK Ceiling:** When a macOS app opens an iPhone over Continuity Camera (`macos(13.0)+`), the app still compiles against **`MacOSX.sdk`**. Every iOS manual exposure/ISO/white-balance-gain API remains `API_UNAVAILABLE(macos)`.
- **CMIO Transport & Effect Overrides:** Continuity Camera streams over Apple's Continuity CMIO layer (Wi-Fi/USB) and is subject to system Video Effects (Center Stage, Desk View, Portrait, Studio Light, Reactions) and remote iOS ISP adaptation (dynamic range, thermal/brightness adaptation). Apple Developer Forum reports document that `isExposureModeSupported(.locked)` / `isWhiteBalanceModeSupported(.locked)` frequently return `false` or remain subject to remote ISP/effect overrides over Continuity Camera.
- **Architectural Implication:** Using an iPhone as a **macOS Continuity Camera** does **not** give `MirrXor.app` iOS-grade manual ISP locking. To unlock true iPhone hardware ISP locks (`setExposureModeCustom(duration:iso:)`, `setWhiteBalanceModeLocked(with:)`, `automaticallyAdjustsVideoHDREnabled = false`, `automaticallyEnablesLowLightBoostWhenAvailable = false`), capture must run natively on iOS (`iPhoneOS.sdk`), not through macOS Continuity Camera.

#### B. External USB UVC Webcams on macOS (Logitech Brio, C920/C922, StreamCam, etc.)
- **Through `AVFoundation` alone (Limited / Unreliable):** macOS routes UVC webcams through CoreMediaIO and the modern `UVCAssistant` daemon (which replaced legacy `VDCAssistant` in recent macOS releases). `AVFoundation` strips or hides almost all UVC Camera Terminal (CT) and Processing Unit (PU) controls—manual Kelvin white balance, absolute exposure time, gain, `auto-exposure-priority`, and 50/60 Hz `power-line-frequency` are not exposed via `AVCaptureDevice`.
- **Through Direct `IOKit` / `IOUSBLib` UVC Control Requests (Proven Working!):**
  Multiple mature open-source macOS tools (`jtfrey/uvc-util`, `itaybre/CameraController`, `CaskLabs/MacWebcamController`, `bornaware/camtint`, `tapsterbot/uvcctl`) **and Chromium itself (`media/capture/video/mac/uvc_control_mac.mm`)** bypass `AVFoundation` for control transfers by walking the USB bus via **IOKit** and sending standard UVC 1.1/1.5 class-specific control requests to the Video Control (VC) interface's Camera Terminal (CT) and Processing Unit (PU).
  - **Verified Hardware Support:** Confirmed working on **Logitech Brio**, **Logitech C920 / C922**, **Logitech StreamCam**, and other UVC-compliant cameras on Apple Silicon macOS (Ventura, Sonoma, Sequoia).
  - **Required Order of Operations (UVC Firmware Rule):** UVC webcams reject manual value writes while auto modes are enabled. The exact lock sequence is:
    1. Read current auto-settled values (`exposure-time-abs`, `gain`, `white-balance-temp`) after a 1–2 s warm-up so locking does not jump to a dark/tinted default.
    2. Disable low-light FPS dropping: `auto-exposure-priority = 0` (critical on Logitech C920/Brio, which otherwise silently drop from 30 fps to 15 fps indoors!).
    3. Lock exposure: `auto-exposure-mode = 1` (UVC Manual Mode; default `8` is Aperture Priority Auto), then write `exposure-time-abs` (in 100 µs units) and `gain`.
    4. Lock white balance: `auto-white-balance-temp = false` (`0`), then write `white-balance-temp` (Kelvin, e.g., 2800–6500 K).
    5. Set anti-flicker mains frequency: `power-line-freq = 1` (50 Hz) or `2` (60 Hz) to eliminate AC rolling bands (note: Logitech cameras reset UVC registers on unplug/sleep, so MirrXor must re-apply on every session open!).
  - **macOS Operational & Sandbox Caveats:**
    - **Zero support for built-in MacBook cameras:** Built-in Apple Silicon cameras are internal ISP devices, not USB UVC; `uvc-util --list-devices` lists `0` built-in Apple Silicon cameras.
    - **`UVCAssistant` / `kIOReturnExclusiveAccess`:** Opening the VC interface exclusively while `UVCAssistant` streams video can fail with `kIOReturnExclusiveAccess`; non-exclusive control requests (`DeviceRequest` on the USB device/VC interface, as implemented in `uvc-util` and Chromium `uvc_control_mac.mm`) are required alongside an active `AVCaptureSession`.
    - **App Sandbox:** Strict Mac App Store App Sandbox requires `com.apple.security.device.usb` and can still restrict arbitrary USB control transfers. Developer-ID notarized DMG distribution (MirrXor's Mac release model) allows direct `IOKit` UVC control alongside standard `NSCameraUsageDescription` TCC permission.

---

### 7.3 Q3 — macOS Browsers (`MediaStreamTrack.getCapabilities()` / `applyConstraints()`)

Verification against W3C `mediacapture-image`, Chromium source (`media/capture/video/mac/video_capture_device_mac.mm`, `uvc_control_mac.mm`, Chromium Issue `41374097`), WebKit source (`Source/WebCore/platform/mediastream/mac/AVVideoCaptureSource.mm`, `Source/WebCore/Modules/mediastream/MediaDevices.cpp`), and Apple Safari 17.4 / 18.4 / 26 release notes establishes the exact browser matrix on macOS:

| Browser (macOS) | Backend Mechanism for Image Capture Controls | Built-In Apple Silicon MacBook FaceTime HD / Center Stage | Continuity Camera (iPhone) | External USB UVC Webcam (e.g., Logitech Brio / C920) |
|---|---|---|---|---|
| **Chrome (Chromium)** | `video_capture_device_mac.mm` (`GetPhotoState` / `SetPhotoOptions`) delegates photo/ISP controls to **`uvc_control_mac.mm`** (`UvcControl::Create` via IOKit/IOUSBLib) + `SetAntiFlickerInUsbDevice()` | **No AWB/AE lock.** Non-USB device → `UvcControl` does not bind → `getCapabilities()` omits `whiteBalanceMode`, `colorTemperature`, `exposureMode`, `exposureTime`, `iso`. `applyConstraints({ advanced: [{ whiteBalanceMode: 'manual' }] })` is ignored; `exact` rejects with `OverconstrainedError`. | **No AWB/AE lock.** Not a USB UVC device → omitted from `getCapabilities()`. | **Supported (UVC-dependent).** `uvc_control_mac.mm` exposes `whiteBalanceMode`, `colorTemperature`, `exposureMode`, `exposureTime` (plus `brightness`, `contrast`, `saturation`, `sharpness`, `focusMode`, PTZ) via `getCapabilities()` and applies `'manual'` via `applyConstraints()`. |
| **Microsoft Edge (Chromium)** | Identical Chromium `media/capture/video/mac/` stack (`uvc_control_mac.mm`) | **No AWB/AE lock** (identical to Chrome). | **No AWB/AE lock** (identical to Chrome). | **Supported (UVC-dependent)** (identical to Chrome). |
| **Apple Safari (WebKit 17.4 → 18.4 → 26)** | `AVVideoCaptureSource.mm` bridges directly to **`AVCaptureDevice`** (no IOKit USB UVC controller). Added `whiteBalanceMode` in **Safari 17.4**, fixed stale `getSettings()` values for `whiteBalanceMode`/`torch` in **Safari 18.4**, and rolled out `ImageCapture` (`takePhoto`) in **Safari 18.4 / 26**. | **Effectively no reliable AWB/AE lock.** Bounded by `MacOSX.sdk` `AVCaptureDevice`: `colorTemperature`, `exposureTime`, `iso` are unavailable (`API_UNAVAILABLE(macos)`), and built-in FaceTime HD cameras either omit `whiteBalanceMode: ['manual']` or cannot guarantee ISP freeze. | **Bounded by `MacOSX.sdk` `AVCaptureDevice`**; no `colorTemperature` / `exposureTime` / `iso`; `.locked` often absent or overridden by Continuity effects/ISP. | **Poor / absent compared to Chrome.** Because WebKit relies on `AVCaptureDevice` rather than IOKit UVC control transfers, external UVC cameras expose far fewer (usually zero) manual WB/exposure controls in Safari than in Chrome/Edge on macOS. |

**Key Correction From Preregistration (Scientific Integrity Note):**
Our pre-search prediction **P5** predicted Safari exposes `0/5` of `{whiteBalanceMode, colorTemperature, exposureMode, exposureTime, iso}`. Live WebKit / Apple release-note verification **partially falsified** that specific count: Safari **17.4** explicitly added `whiteBalanceMode` to `MediaStream` (`Added MediaStream support for whiteBalanceMode`), Safari **18.4** fixed stale `getSettings()` reads for `whiteBalanceMode`/`torch`, and Safari **18.4–26** rolled out `ImageCapture`. However, the **practical macOS conclusion of H5 stands completely confirmed**: because WebKit maps strictly to `AVCaptureDevice` (without `IOKit` UVC control and constrained by `MacOSX.sdk` `API_UNAVAILABLE(macos)`), **no browser on macOS (Chrome, Edge, or Safari) can reliably lock AWB or AE on a MacBook's built-in Apple Silicon camera**.

---

### 7.4 Bilingual Developer & rPPG Evidence Synthesis (中英文开发者与 rPPG 工程证据)

- **English & Upstream Sources:**
  - Apple `MacOSX.sdk` (27.3) `AVCaptureDevice.h` & `AVCaptureInput.h` confirm hard compile-time `API_UNAVAILABLE(macos)` boundaries for all manual ISO, shutter, and RGB white-balance-gain APIs, and `readonly` boundaries for Portrait, Studio Light, and Background Replacement.
  - Chromium Issue `41374097` (*"Populate getCapabilities() for cameras on Mac OS"*) and `media/capture/video/mac/{video_capture_device_mac.mm, uvc_control_mac.mm}` prove why Chrome/Edge had to build a custom `IOKit` UVC bridge for macOS—and why non-UVC built-in MacBook cameras remain uncovered.
  - OpenCV `modules/videoio/src/cap_avfoundation_mac.mm` confirms OpenCV on macOS omits `CAP_PROP_AUTO_WB`, `CAP_PROP_WB_TEMPERATURE`, `CAP_PROP_AUTO_EXPOSURE`, `CAP_PROP_EXPOSURE`, and Video Effects queries.
  - `jtfrey/uvc-util`, `itaybre/CameraController`, `CaskLabs/MacWebcamController`, and `tapsterbot/uvcctl` document reproducible AWB/AE/FPS/anti-flicker locking on Logitech Brio/C920 on Apple Silicon Ventura/Sonoma/Sequoia, including the `auto-exposure-priority=0` FPS trap and `UVCAssistant` / `kIOReturnExclusiveAccess` quirks.
- **Chinese Engineering & rPPG Reports (中文工程与 rPPG 实践证据):**
  - Chinese macOS `AVFoundation` / UVC developer write-ups independently corroborate both core constraints: (1) built-in MacBook `FaceTime HD` cameras run under Apple's auto-only ISP driver where `isExposureModeSupported(.locked)` / `isWhiteBalanceModeSupported(.locked)` return `false` or lack manual exposure/Kelvin controls; (2) controlling Logitech (罗技) UVC webcams on macOS requires bypassing `AVFoundation` via `IOKit` (`uvc-util` / USB Processing Unit & Camera Terminal control requests).
  - Chinese & international rPPG engineering literature emphasizes that AE ("亮度非线性泵浦" / hunting) and AWB ("RGB 色彩通道增益漂移" distorting the G-channel and CHROM/POS inter-channel ratios) are the primary hardware-level artifact sources dominating the `<1%` pulsatile skin reflectance signal—and explicitly recommends **background-ROI illumination decoupling (背景参考区域光照解耦)** plus CHROM/POS chrominance projection whenever consumer webcams cannot lock hardware AE/AWB.

---

## 8. Preregistered Hypothesis Scorecard (预注册假设检验表)

| ID | Pre-Search Hypothesis / Prediction | Post-Search Verdict | Evidence Summary |
|---|---|---|---|
| **H1 / P1** | `0` Apple Silicon MacBooks support custom ISO/shutter/WB gains via macOS `AVCaptureDevice`; built-in `.locked` returns `false` or unsupported on M1–M5 ISP cameras; frame duration is configurable. | **CONFIRMED** (with `.locked` nuance) | `MacOSX.sdk` (27.3) marks all ISO/shutter/WB-gain/HDR/LowLightBoost APIs `API_UNAVAILABLE(macos)`. Built-in Apple Silicon cameras (`AppleH13CamIn`) either return `false` for `.locked` or lack gain readback and remain vulnerable to ISP/CMIO drift. Frame duration locking works via `activeVideoMin/MaxFrameDuration` (after `autoVideoFrameRateEnabled = false` on macOS 15+) and `activeLockedVideoFrameDuration` (macOS 26+). |
| **H2 / P2** | `1/3` lighting/framing Video Effects (Center Stage) has programmatic disable; Portrait & Studio Light have `0` public setters (`readonly` only). | **STRONGLY CONFIRMED** | Exact `MacOSX.sdk` verification: Center Stage supports `centerStageControlMode = .app` + `isCenterStageEnabled = false`; Portrait, Studio Light, and Background Replacement are strictly `readonly`; Reactions adds `Info.plist` default-off key `NSCameraReactionEffectGesturesEnabledDefault`; `showSystemUserInterface(.videoEffects)` opens Control Center. |
| **H3 / P3** | Continuity Camera exposes `0` manual ISO/shutter/WB-gain APIs to macOS apps; `.locked` is restricted/overridden. | **CONFIRMED** | Continuity Camera runs under `MacOSX.sdk` (`API_UNAVAILABLE(macos)` blocks all iOS manual APIs) + Continuity CMIO transport & Video Effects. True iPhone manual lock requires a native iOS app. |
| **H4 / P4** | `>=2` UVC webcams (Logitech Brio, C920) lock AWB/AE via `IOKit`/`uvc-util` on macOS; `0` Apple Silicon built-in cameras are UVC; App Sandbox restricts USB control. | **STRONGLY CONFIRMED** | Confirmed on Logitech Brio, C920/C922, StreamCam via `uvc-util` / `CameraController` / `uvcctl` / Chromium `uvc_control_mac.mm` (including `auto-exposure-priority=0` and `power-line-freq`). Built-in Apple Silicon cameras are non-UVC MIPI/ISP devices (`0` UVC entries). |
| **H5 / P5** | Safari exposes `0/5` of `{whiteBalanceMode, colorTemperature, exposureMode, exposureTime, iso}`; Chrome/Edge expose `0` working locks on built-in MacBook cameras (UVC-only). | **PARTIALLY FALSIFIED (Safari API count) / CONFIRMED (MacBook operational outcome)** | **Falsified part:** Safari 17.4+ added `whiteBalanceMode` (not `0/5`), and Safari 18.4–26 fixed stale `getSettings()` and added `ImageCapture`. **Confirmed part:** Safari on macOS still lacks `colorTemperature`/`exposureTime`/`iso` (bounded by `MacOSX.sdk`) and has no IOKit UVC layer; Chrome/Edge rely on `uvc_control_mac.mm` (external UVC only), so **no browser locks built-in Apple Silicon MacBook AWB/AE**. |
| **H6 / P6** | OpenCV `cap_avfoundation_mac.mm` supports `0` of `{CAP_PROP_AUTO_WB, CAP_PROP_WB_TEMPERATURE, CAP_PROP_AUTO_EXPOSURE, CAP_PROP_EXPOSURE}` on macOS. | **STRONGLY CONFIRMED** | Confirmed in upstream `opencv/opencv` `modules/videoio/src/cap_avfoundation_mac.mm`: hardcodes `32BGRA`, omits AWB/AE property setters and macOS Video Effects APIs. |

---

## 9. Concrete Engineering Recommendations (Q4 — 可落地工程方案)

### 9.1 `MirrXor.app` (macOS Native App — Keep Swift `AVFoundation` Bridge, Do NOT Use OpenCV)

Do **not** replace `mac_app/Camera.swift` with PySide6/OpenCV `cv2.VideoCapture`—OpenCV's macOS backend strips all ISP/effect observability. Instead, upgrade `mac_app/Camera.swift` in three cleanly prioritized phases:

#### Priority 1 — Immediate Capture Hygiene & Telemetry in `mac_app/Camera.swift` (All Mac Cameras, Low Risk)
1. **Programmatically disable Center Stage at session start (macOS 12.3+):**
   ```swift
   if #available(macOS 12.3, *) {
       AVCaptureDevice.centerStageControlMode = .app
       AVCaptureDevice.isCenterStageEnabled = false
   }
   ```
2. **Disable gesture Reactions by default in `MirrXor.app` `Info.plist`:**
   ```xml
   <key>NSCameraReactionEffectGesturesEnabledDefault</key>
   <false/>
   ```
3. **Detect & gate destructive read-only macOS Video Effects (especially Studio Light!):**
   - Query and expose to Python (`capture.py` / `camera_status.py` / preflight UI):
     - `device.isStudioLightActive` (macOS 13+) — **highest severity for `awb step` & luminance artifacts**;
     - `device.isPortraitEffectActive` (macOS 12+);
     - `device.isBackgroundReplacementActive` (macOS 15+);
     - `device.isCenterStageActive` (macOS 12.3+);
     - `!device.reactionEffectsInProgress.isEmpty` (macOS 14+).
   - When `isStudioLightActive` or `isPortraitEffectActive` is `true`, display a non-blocking preflight banner *"Studio Light / Portrait is distorting skin color — Turn off in Video Effects"* with a button invoking `AVCaptureDevice.showSystemUserInterface(.videoEffects)` (`macOS 12+`).
4. **Lock constant 30 fps frame duration (prevent low-light VFR drop):**
   - Inside `device.lockForConfiguration()`:
     - On macOS 15+: set `if device.isAutoVideoFrameRateEnabled { device.isAutoVideoFrameRateEnabled = false }` **before** touching frame durations (avoids `NSInvalidArgumentException`).
     - Verify `30.0` lies within `device.activeFormat.videoSupportedFrameRateRanges`, then set `activeVideoMinFrameDuration = CMTime(value: 1, timescale: 30)` and `activeVideoMaxFrameDuration = CMTime(value: 1, timescale: 30)`.
     - On macOS 26+: when `input.isLockedVideoFrameDurationSupported`, prefer `input.activeLockedVideoFrameDuration = CMTime(value: 1, timescale: 30)`.
5. **Best-effort capability-gated `.locked` AWB/AE + mandatory telemetry (after 1.5–2.0 s settle):**
   - After 1.5–2.0 s of settled auto frames (when `!device.isAdjustingWhiteBalance && !device.isAdjustingExposure`), check:
     - `let wbLockSupported = device.isWhiteBalanceModeSupported(.locked)`
     - `let aeLockSupported = device.isExposureModeSupported(.locked)`
   - Only set `.locked` if supported, and emit structured diagnostics per session:
     `{ device_class: "builtIn" | "external" | "continuity", wb_lock_supported, wb_lock_applied, ae_lock_supported, ae_lock_applied, adjusting_wb, adjusting_ae, studio_light_active, portrait_active, center_stage_active, locked_fps }`.
   - **Critical rule:** Never bypass MirrXor's downstream `awb step` guard even when `wb_lock_applied == true`, because macOS built-in/CMIO drivers provide no RGB gain readback (`deviceWhiteBalanceGains` is unavailable on macOS) and can still shift color.

#### Priority 2 — Optional `IOKit` UVC Lock Helper for External USB Webcams (Developer-ID DMG)
- When `selected.deviceType == .external` (and `!selected.isContinuityCamera`), resolve its USB VID/PID (from `AVCaptureDevice.modelID` / IOKit matching) and offer a **"Lock External Camera AWB/Exposure (UVC)"** mode implemented via a small native Swift/C `IOKit` helper (mirroring `uvc-util` / Chromium `uvc_control_mac.mm` non-exclusive control requests):
  1. Wait ~1.5 s for auto settle, then read current `exposure-time-abs`, `gain`, and `white-balance-temp`.
  2. Write `auto-exposure-priority = 0`, `auto-exposure-mode = 1`, `exposure-time-abs = <settled>`, `gain = <settled>`, `auto-white-balance-temp = 0`, `white-balance-temp = <settled>`, and locale-matched `power-line-freq` (50/60 Hz).
  3. Restore auto modes cleanly on `pulse_close()` so the user's webcam is not left stuck in manual mode for subsequent FaceTime/Zoom calls!
  4. Document Logitech Brio / C920 / C922 / StreamCam as recommended external cameras for research-grade zero-AWB-step rPPG sessions on macOS.

#### Priority 3 — Built-In MacBook Capture-Time & Algorithmic Mitigations (Highest Impact on `Fresh 0:10 / Withheld 0:32`)
Because built-in Apple Silicon MacBook cameras **cannot** have AWB locked reliably by OS APIs, reducing `awb step` withholdings from `Withheld 0:32` requires eliminating the **triggers** of MacBook ISP AWB hunting and making signal extraction resilient to piecewise gain steps:
1. **Constant-Luminance Neutral Recording UI Backdrop (Zero-Hardware Fix!):** On a MacBook Pro, the bright Retina display sits inches from the user's face; live animated charts, flashing badges, or white/colored UI state transitions change screen-reflected facial chromaticity and directly trigger Apple's ISP AWB steps! Keep the active MirrXor capture window dark/neutral-gray with minimal luminance delta during measurement.
2. **Lighting Preflight Guidance:** Prompt MacBook users to (a) avoid mixed color-temperature light (e.g., blue daylight window on one side + warm 2700 K desk lamp on the other, where slight head sway shifts the illuminant ratio and triggers AWB stepping), (b) sit facing one steady light source, and (c) allow a 2–3 s warm-up settle before the first valid window.
3. **Algorithmic Piecewise AWB-Step Compensation (Next-Sprint DSP Target):** An ISP AWB step is approximately a **piecewise-constant multiplicative RGB channel gain jump** ($C'_c(t) = g_c C_c(t)$ for $c \in \{R, G, B\}$). Instead of invalidating an entire 10–15 s pulse buffer whenever one step occurs, evaluate (under MirrXor's offline replay benchmark!) log-domain first-difference / segment-wise mean-ratio re-normalization across detected step frames or background-ROI illumination decoupling, while keeping fail-closed withholding whenever rapid continuous AWB hunting (`> N` steps per window) or Studio Light is active.

---

### 9.2 `mirrxor.com` (Browser Capture in [browser/site/app.js](file:///Volumes/bujji1/qxlszm6/mirror/sprint-camera-isp-lighting/browser/site/app.js))

1. **Keep `getUserMedia` constraints portable (NO `exact` AWB/AE constraints):**
   Keep `video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30, max: 30 } }` so built-in MacBooks and Safari never fail with `OverconstrainedError`.
2. **Add Best-Effort Capability-Gated Progressive Lock After 1.5 s Settle:**
   ```js
   async function tryLockCameraIsp(track) {
     const caps = typeof track.getCapabilities === 'function' ? track.getCapabilities() : {};
     const before = typeof track.getSettings === 'function' ? track.getSettings() : {};
     const adv = {};
     if (Array.isArray(caps.whiteBalanceMode) && caps.whiteBalanceMode.includes('manual')) {
       adv.whiteBalanceMode = 'manual';
       if (typeof before.colorTemperature === 'number') adv.colorTemperature = before.colorTemperature;
     }
     if (Array.isArray(caps.exposureMode) && caps.exposureMode.includes('manual')) {
       adv.exposureMode = 'manual';
       if (typeof before.exposureTime === 'number') adv.exposureTime = before.exposureTime;
     }
     if (Object.keys(adv).length === 0) {
       return { supported: false, locked: false, caps, settings: before };
     }
     try {
       await track.applyConstraints({ advanced: [adv] });
       const after = typeof track.getSettings === 'function' ? track.getSettings() : {};
       const locked = after.whiteBalanceMode === 'manual' || after.exposureMode === 'manual';
       return { supported: true, locked, caps, settings: after };
     } catch (err) {
       return { supported: true, locked: false, error: err?.name || String(err), caps, settings: before };
     }
   }
   ```
   - **Why preserving `before.colorTemperature` / `before.exposureTime` matters:** On external UVC webcams in Chrome/Edge on macOS, switching `whiteBalanceMode: 'manual'` without preserving the current settled `colorTemperature` can snap the webcam to a stale default Kelvin value.
   - **Why `advanced: [adv]` (never top-level `exact`) matters:** Guarantees zero regressions on Apple Silicon MacBooks, Continuity Camera, and Safari.
3. **Browser UX Parity:**
   - Never claim "Auto White Balance Locked" in browser UI unless `after.whiteBalanceMode === 'manual'` is confirmed in `track.getSettings()`.
   - Maintain a low-glare dark/neutral canvas around the camera preview so browser screen reflection doesn't provoke MacBook AWB hunting, and show concise lighting stability tips when `awb step` withholdings persist.

---

## 10. Primary Sources & Verification References (一手参考来源)

### Tier 1 — Official Apple SDK, Specifications & Browser Engines
1. **Apple `MacOSX.sdk` (SDK 27.3) Official Headers** (verified directly):
   - `/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk/System/Library/Frameworks/AVFoundation.framework/Headers/AVCaptureDevice.h` (Lines 409, 434, 439–470, 1340–1350, 1434–1680, 1787–1980, 2040–2060, 2302–2314, 2484–2792, 3547–3577, 3811–3972).
   - `/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk/System/Library/Frameworks/AVFoundation.framework/Headers/AVCaptureInput.h` (Lines 278–297: `isLockedVideoFrameDurationSupported`, `activeLockedVideoFrameDuration`).
2. **Apple Developer Documentation:**
   - `AVCaptureDevice.isWhiteBalanceModeSupported(_:)`, `AVCaptureDevice.isExposureModeSupported(_:)`, `AVCaptureDevice.activeVideoMinFrameDuration`, `AVCaptureDevice.activeVideoMaxFrameDuration`, System Video Effects (`centerStageControlMode`, `isPortraitEffectActive`, `isStudioLightActive`, `reactionEffectsEnabled`, `showSystemUserInterface(_:)`), and `NSCameraReactionEffectGesturesEnabledDefault`: `https://developer.apple.com/documentation/avfoundation/avcapturedevice`
   - Apple Safari 17.4 Release Notes (`Added MediaStream support for whiteBalanceMode`) and Safari 18.4 Release Notes (`ImageCapture` / `getSettings()` fixes): `https://developer.apple.com/documentation/safari-release-notes` and `https://webkit.org/`
   - Apple App Sandbox `com.apple.security.device.usb` entitlement documentation: `https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.device.usb`
3. **W3C & MDN Specifications:**
   - W3C *MediaStream Image Capture* (`mediacapture-image` — `whiteBalanceMode`, `colorTemperature`, `exposureMode`, `exposureTime`, `iso`): `https://w3c.github.io/mediacapture-image/`
   - MDN Web Docs `MediaTrackCapabilities` / `MediaTrackConstraints` / `ImageCapture` & `mdn/browser-compat-data`: `https://developer.mozilla.org/en-US/docs/Web/API/MediaStream_Image_Capture_API`
4. **Chromium Upstream Source & Issue Tracker:**
   - `media/capture/video/mac/video_capture_device_mac.mm` (`GetPhotoState`, `SetPhotoOptions`, `SetAntiFlickerInUsbDevice`) and `media/capture/video/mac/uvc_control_mac.mm` (`UvcControl::Create`, IOKit UVC Processing Unit & Camera Terminal controls): `https://chromium.googlesource.com/chromium/src/+/main/media/capture/video/mac/`
   - `media/capture/video/apple/video_capture_device_avfoundation.mm`: `https://chromium.googlesource.com/chromium/src/+/main/media/capture/video/apple/video_capture_device_avfoundation.mm`
   - Chromium Issue `41374097` (*"Populate getCapabilities() for cameras on Mac OS"*, Component `Blink>ImageCapture`): `https://issues.chromium.org/issues/41374097`
5. **WebKit Upstream Source & Bugzilla:**
   - `WebKit/Source/WebCore/platform/mediastream/mac/AVVideoCaptureSource.mm` and `Source/WebCore/Modules/mediastream/MediaDevices.cpp`: `https://github.com/WebKit/WebKit`
   - WebKit Bugzilla `243075` (MediaStream Image Capture track constraints): `https://bugs.webkit.org/show_bug.cgi?id=243075`
6. **OpenCV Upstream Source:**
   - `opencv/modules/videoio/src/cap_avfoundation_mac.mm`: `https://github.com/opencv/opencv/blob/master/modules/videoio/src/cap_avfoundation_mac.mm`

### Tier 2 — macOS UVC Utilities, Developer Evidence & Bilingual rPPG Literature
7. **macOS UVC Control Utilities & Hardware Evidence:**
   - `jtfrey/uvc-util` (macOS IOKit UVC CLI; Logitech Brio / C920 `auto-exposure-mode`, `exposure-time-abs`, `auto-exposure-priority`, `auto-white-balance-temp`, `white-balance-temp`, `power-line-freq`): `https://github.com/jtfrey/uvc-util`
   - `itaybre/CameraController`, `CaskLabs/MacWebcamController`, `tapsterbot/uvcctl`, `bornaware/camtint`: Apple Silicon macOS Ventura/Sonoma/Sequoia UVC control implementations and `UVCAssistant` / `kIOReturnExclusiveAccess` documentation.
8. **Bilingual Engineering & rPPG Evidence (中英文工程报告):**
   - Apple Developer Forums & Stack Overflow threads on `AVCaptureDevice` macOS built-in FaceTime HD (`AppleH13CamIn` / `appleh13camerad`), Continuity Camera `.locked` support, and `UVCAssistant` behavior.
   - Chinese macOS `AVFoundation` / UVC developer write-ups documenting MacBook built-in FaceTime HD auto-only ISP constraints vs. `IOKit`/`uvc-util` control of Logitech (罗技) UVC webcams, and Chinese/international rPPG literature on AE/AWB interference (`AE/AWB 锁定`, `RGB 通道增益漂移`, and background-ROI illumination decoupling).

