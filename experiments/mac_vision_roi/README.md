# Preregistration Lock: macOS Apple Vision 76-Point ROI & Jaw-Kinematics Prototype

> **Status:** PHASE 1 PREREGISTRATION LOCK (committed and pushed **prior** to writing any Swift or Python code)  
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-mac-vision-roi` (base `origin/main` `19f8449`)  
> **Reference Architecture:** `origin/qxlsz/sprint-lightweight-face-roi:docs/lightweight-face-roi-tracking.md` (`c92813e`)  
> **Downstream Contracts:** `PrimaryFaceLock` (`56220c1`), microphone-free `jaw_veto` (`1b43878`), LED PWM `flicker_veto` (`923f375`)  
> **Scope:** Strictly isolated prototype under `experiments/mac_vision_roi/`. Zero edits to `mac_app/`, `webapp/`, or `bench/`. Zero physical webcam access and zero participant video reads.

---

## 1. Mission & Motivation

Item 466 (`c92813e`) established that **122 of 154 FIT structural failures** in the legacy CPU Haar detector stem from multi-face/Haar-box instability and recommended replacing OpenCV Haar on macOS with zero-weight, 100% offline **Apple Vision Revision 3 76-point facial landmarks (at 3–5 Hz)** paired with **`VNTrackObjectRequest` fast tracking (at 30 Hz)** over `VNSequenceRequestHandler` inside `Camera.dylib`.

This sprint builds an isolated, compile-verified Swift + Python prototype that:
1. Compiles cleanly against both `arm64-apple-macos15.0` and the host SDK (`MacOSX.sdk 27.3`, Swift `6.4.4`) with `-warnings-as-errors` and zero `API_UNAVAILABLE(macos)` symbols.
2. Cleanly separates a **pure deterministic geometry & cadence engine** from live Apple Vision hardware calls via protocol dependency injection (`VisionFrameProvider`) so 100% of coordinate conversion, ROI polygon derivation, jaw kinematics, non-skin background strips, multi-face candidate formatting, and keyframe/tracker cadence logic can be deterministically verified offline in Swift and cross-checked bit-for-bit (within `1e-6`) in Python over the C ABI (`@_cdecl`).

---

## 2. Verified Apple Vision macOS SDK API Surface

All Vision symbols below were verified directly against `/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk/System/Library/Frameworks/Vision.framework/Headers/` (SDK `27.3`, target floor `arm64-apple-macos15.0`); **zero** `API_UNAVAILABLE(macos)` symbols are used:

| Symbol | Header | Availability | Role in Prototype |
|---|---|---|---|
| `VNDetectFaceRectanglesRequest` + `VNDetectFaceRectanglesRequestRevision3` | `VNDetectFaceRectanglesRequest.h` | `macos(12.0)` | Keyframe multi-face detection + contiguous `roll`, `yaw`, `pitch` extraction |
| `VNDetectFaceLandmarksRequest` + `VNDetectFaceLandmarksRequestRevision3` | `VNDetectFaceLandmarksRequest.h` | `macos(10.15)` | Primary-face 76-point landmark localization |
| `VNRequestFaceLandmarksConstellation.constellation76Points` | `VNDetectFaceLandmarksRequest.h` | `macos(10.15)` | 76-point constellation (`leftEye`, `rightEye`, `leftPupil`, `rightPupil`, `leftEyebrow`, `rightEyebrow`, `nose`, `noseCrest`, `outerLips`, `innerLips`, `faceContour`) |
| `VNDetectFaceCaptureQualityRequest` + `VNDetectFaceCaptureQualityRequestRevision3` | `VNDetectFaceCaptureQualityRequest.h` | `macos(14.0)` | Optional per-face `faceCaptureQuality` (`[0, 1]`) |
| `VNTrackObjectRequest` + `VNTrackObjectRequestRevision2` | `VNTrackObjectRequest.h` | `macos(10.15)` | 30 Hz inter-keyframe primary-face box tracking |
| `VNRequestTrackingLevel.fast` | `VNTrackingRequest.h` | `macos(10.13)` | Low-latency tracking level configuration |
| `VNSequenceRequestHandler` | `VNRequestHandler.h` | `macos(10.13)` | Stateful inter-frame `CVPixelBuffer` tracking (explicitly reset on keyframe/discontinuity to prevent unbounded cache growth) |
| `VNImageRequestHandler` | `VNRequestHandler.h` | `macos(10.13)` | Keyframe `CVPixelBuffer` face + landmark evaluation |
| `VNFaceObservation` (`boundingBox`, `confidence`, `roll`, `yaw`, `pitch`, `faceCaptureQuality`, `landmarks`) | `VNObservation.h` | `macos(10.13)`–`macos(12.0)` | Raw observation extraction |

---

## 3. Coordinate Conversion & Pure Geometry Specification

### 3.1 Vision Bottom-Left Normalized → Image Top-Left Pixel Coordinates

Apple Vision emits `VNFaceObservation.boundingBox` in normalized `[0, 1] × [0, 1]` coordinates with **bottom-left origin** (`+y` upward), and `VNFaceLandmarkRegion2D.normalizedPoints` in `[0, 1] × [0, 1]` **relative to `boundingBox`** (also bottom-left origin). `mac_app/Camera.swift`, `mac_app/capture.py`, and `PrimaryFaceLock` (`56220c1`) operate in **top-left pixel coordinates** (`[0, W] × [0, H]`, `+y` downward).

For image size `(W, H)` (`W > 0, H > 0`, finite):
- **Bounding box `(bx, by, bw, bh)` → `PixelRect(x, y, width, height)`:**
  - `x = bx * W`, `y = (1.0 - (by + bh)) * H`, `width = bw * W`, `height = bh * H`
  - Clipped to `[0, W] × [0, H]` with `width >= 0, height >= 0`.
- **Landmark `(lx, ly)` relative to `boundingBox` → `Point2D(x, y)`:**
  - `x = (bx + lx * bw) * W`
  - `y = (1.0 - (by + ly * bh)) * H`

**Fail-closed input sanitization:** Any non-finite image dimension, non-finite/non-positive bounding box, or non-finite scalar (`NaN`, `±Inf`) is rejected immediately. Non-finite landmark points are discarded before region statistics; missing required eye, eyebrow, nose, or lip landmarks fail closed (`status = "insufficient_landmarks"`, empty ROIs).

### 3.2 Roll-Compensated Interocular Basis

- Eye anchors: `E_L` = centroid of `leftPupil` (fallback `leftEye`), `E_R` = centroid of `rightPupil` (fallback `rightEye`), ordered left-to-right in image space (`E_left.x <= E_right.x`).
- Interocular distance: `IOD = hypot(E_right.x - E_left.x, E_right.y - E_left.y)`. Fails closed if `IOD < max(8.0, 0.12 * faceBox.width)`.
- Eye midpoint: `E_mid = 0.5 * (E_left + E_right)`.
- Orthonormal basis in top-left image coordinates:
  - `u_x = (E_right - E_left) / IOD` (along interocular line, viewer-left → viewer-right)
  - `u_y = (-u_x.y, u_x.x)` (downward facial midline toward nose/chin)
- Face-local IOD-normalized coordinates for any image point `P`:
  - `s(P) = dot(P - E_mid, u_x) / IOD`, `t(P) = dot(P - E_mid, u_y) / IOD`
  - Inverse: `P(s, t) = E_mid + (s * IOD) * u_x + (t * IOD) * u_y`
- Pose fail-closed gate (matching `jaw_veto` `G02`): fails closed with `status = "pose_out_of_range"` when `|yaw_deg| > 30.0°`, `|pitch_deg| > 25.0°`, or `|roll_deg| > 35.0°`.

### 3.3 Anatomically-Safe rPPG ROI Polygons

All polygons are defined in face-local `(s, t)` coordinates, transformed to image space, and clipped to `[0, W] × [0, H]` via deterministic Sutherland-Hodgman clipping:

1. **Forehead + Glabella ROI (`forehead_glabella`):**
   - Lower boundary clears both eyebrows and eyeglass top rims: `t_fh_bot = min(t_brow_top - 0.10, t_eye_top - 0.24)`.
   - Upper boundary clears hairline/bangs at the upper face-box edge: `t_hair_limit = max(t_box_top + 0.14, -1.02)`, `t_fh_top = max(t_fh_bot - 0.36, t_hair_limit)`.
   - Horizontal span derived from eyebrows & face contour with temple/glasses-arm inset:
     - `s_fh_left = max(s_brow_left + 0.08, s_contour_left + 0.15, -0.52)`
     - `s_fh_right = min(s_brow_right - 0.08, s_contour_right - 0.15, +0.52)`
   - Valid iff `(s_fh_right - s_fh_left) >= 0.25`, `(t_fh_bot - t_fh_top) >= 0.14`, and clipped pixel area `>= 24.0` px².

2. **Left & Right Malar Cheek ROIs (`left_cheek`, `right_cheek`):**
   - Upper boundary clears lower eyelids and eyeglass lower rims: `t_cheek_top = max(t_eye_bot + 0.26, 0.34)`.
   - Lower boundary clears upper lip / mouth border and lower jaw: `t_cheek_bot = min(t_mouth_top - 0.10, t_nose_bot + 0.14, 0.78)`.
   - Viewer-left cheek horizontal span clears left face contour and left nostril:
     - `s_lc_left = max(s_jaw_left + 0.14, -0.88)`, `s_lc_right = min(s_nose_left - 0.12, -0.26)`.
   - Viewer-right cheek horizontal span clears right nostril and right face contour:
     - `s_rc_left = max(s_nose_right + 0.12, +0.26)`, `s_rc_right = min(s_jaw_right - 0.14, +0.88)`.
   - Valid iff horizontal span `>= 0.18`, vertical span `>= 0.16`, and clipped pixel area `>= 24.0` px².

### 3.4 Microphone-Free Jaw-Aperture & Kinematics Export (`jaw_veto` `1b43878`)

Exported per frame on the primary face (strictly microphone-free, scale- and roll-invariant):
- `jaw_aperture = mouth_height / IOD` (`max(t) - min(t)` across `innerLips`, fallback `outerLips`)
- `mar = mouth_height / max(mouth_width, 1e-6)` (Mouth Aspect Ratio)
- `lip_strain = mouth_width` (`max(s) - min(s)` across `outerLips`, already normalized by `IOD`)
- `d_jaw = ||p_chin - p_nasion|| / IOD` (when `faceContour` is present)
- `brow_height = mean(-t(p))` across `leftEyebrow ∪ rightEyebrow`
- `interocular_distance_px = IOD`
- `roll_deg`, `yaw_deg`, `pitch_deg`

### 3.5 Row-Aligned Non-Skin Background Strips (`flicker_veto` `923f375` & `D7`)

- Vertical row span `[y_bg_top, y_bg_bot]` equals the union vertical pixel span of valid facial rPPG ROIs (fallback: `[faceBox.y + 0.13*h, faceBox.y + 0.72*h]`), ensuring exact rolling-shutter row alignment.
- Horizontal clearance from primary face box: `margin_x = max(0.18 * faceBox.width, 16.0)` px; target strip width `strip_w = clamp(0.22 * faceBox.width, 20.0, 0.18 * W)`.
- `left_bg` sits strictly left of `faceBox.x - margin_x`; `right_bg` sits strictly right of `faceBox.x2 + margin_x`, clipped to `[0, W]`.
- Fail-closed non-skin check: any strip with width `< 12.0` px, height `< 16.0` px, or positive overlap with **any** detected face candidate box is marked `valid = false`.

### 3.6 Multi-Face Candidate List (`PrimaryFaceLock` `56220c1`)

- Every valid finite face observation is converted to top-left pixel coordinates matching `mac_app/face_lock.py:FaceDetection`: `{box: {x, y, width, height}, confidence, yaw_deg, pitch_deg, roll_deg, capture_quality, area_px}`.
- Deterministically sorted by descending `area_px`, then descending `confidence`, then ascending `box.x`, then ascending `box.y`.

### 3.7 Keyframe (3–5 Hz) + `VNTrackObjectRequest` (30 Hz) Cadence & Reset Policy

- Default keyframe interval: `0.25 s` (`4 Hz`, within `3–5 Hz` target) and `maxTrackedFramesWithoutKeyframe = 8`.
- Forces a fresh keyframe + `resetSequenceHandler()` on:
  1. Initial frame or lost track (`trackedBox == nil`)
  2. Keyframe interval elapsed (`timestamp - lastKeyframeTimestamp >= keyframeIntervalSeconds - 1e-9`) or tracked frame cap reached
  3. Timestamp discontinuity (`timestamp <= lastTimestamp` or `timestamp - lastTimestamp > 0.55 s`, matching `Camera.swift` / `capture.py`)
  4. `VNTrackObjectRequest` failure, non-finite box, or `confidence < 0.40` (immediate fail-closed reset & keyframe re-detection)
- On tracked frames, cached relative 76-point landmarks project onto the tracked bounding box with deterministic box smoothing (`alpha = 0.35`) to avoid discrete 4 Hz ROI steps.

---

## 4. Planned Files (Strictly Under `experiments/mac_vision_roi/`)

| File | Purpose |
|---|---|
| `experiments/mac_vision_roi/README.md` | Preregistration lock (Phase 1), followed by exact verification results & `Camera.swift` integration checklist (Phase 2) |
| `experiments/mac_vision_roi/VisionFaceROI.swift` | Pure deterministic geometry engine, `VisionFrameProvider` protocol, live Apple Vision `LiveAppleVisionProvider` (`VNDetectFaceRectanglesRequest` Rev 3 + `VNDetectFaceLandmarksRequest` Rev 3 76-pt + `VNTrackObjectRequest` `.fast` + `VNSequenceRequestHandler`), cadence pipeline, and `@_cdecl` C-ABI JSON bridge |
| `experiments/mac_vision_roi/test_vision_roi.swift` | Standalone offline Swift deterministic test suite (`>= 15` tests, zero camera access) |
| `experiments/mac_vision_roi/vision_roi_bridge.py` | Pure-stdlib Python reference implementation + `ctypes` bridge matching `mac_app/native.py` |
| `experiments/mac_vision_roi/test_vision_roi_bridge.py` | Python bridge & Swift C-ABI/JSON cross-language parity test suite (`>= 10` tests, `<= 1e-6` tolerance) |

---

## 5. Locked Verification Gates

| Gate | Requirement | Pass Criterion |
|---|---|---|
| **G1 — Dual-Target Strict Typecheck** | `swiftc -typecheck -warnings-as-errors` on `VisionFaceROI.swift` for BOTH `-target arm64-apple-macos15.0` and default host SDK, with `-module-cache-path` strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` | Exit code `0`, `0` warnings, `0` `API_UNAVAILABLE(macos)` usages |
| **G2 — Swift Offline Deterministic Suite** | Compiled Swift test executable (`VisionFaceROI.swift` + `test_vision_roi.swift`, built in `$TMPDIR`) | `>= 15` passing tests covering coordinate flip, roll rotation, glasses exclusion, hairline/nostril/mouth exclusion, extreme yaw/pitch fail-closed, multi-face deterministic sorting, NaN/empty landmark guard, keyframe-to-tracker reset cadence, discontinuity reset, background strip row-alignment & bystander exclusion, and jaw-aperture scale & roll invariance |
| **G3 — Python Bridge & C-ABI/JSON Parity** | `python3 -B -m unittest -v experiments/mac_vision_roi/test_vision_roi_bridge.py` against compiled `libvision_face_roi.dylib` | `>= 10` passing tests matching Swift C-ABI JSON output within `<= 1e-6` across geometry, kinematics, background strips, multi-face candidates, fail-closed edge cases, and multi-frame cadence sequences |
| **G4 — Politeness & Hygiene** | Single-threaded execution (`OMP_NUM_THREADS=1 ...`), external caches only under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`, peak RSS `< 180 MB` (`/usr/bin/time -l`), `$TMPDIR` deleted before commit, zero changes outside `experiments/mac_vision_roi/` | All metrics logged verbatim in Phase 2 results |
