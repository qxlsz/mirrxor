# MirrXor · Pure-JS 30 Hz KLT Optical-Flow Forehead & Cheek ROI Tracker (Preregistration)

**Status:** Phase 1 Preregistration Lock (committed and pushed before any JavaScript implementation)  
**Branch:** `qxlsz/sprint-klt-roi-tracker` (atop `origin/main` @ `19f8449`)  
**Upstream Architecture Basis:** `origin/qxlsz/sprint-lightweight-face-roi:docs/lightweight-face-roi-tracking.md` (`c92813e`)  
**Scope:** Isolated, zero-dependency pure-JS ESM prototype under `experiments/klt_face_roi/` (zero production edits to `webapp/`).

---

## 1. Motivation & Alignment with `webapp/public/`

Item 466 (`docs/lightweight-face-roi-tracking.md`, `c92813e`) established that general-purpose browser ML runtimes (`@mediapipe/tasks-vision` ~3.3 MB gzip; `onnxruntime-web` ~2.5–3.5 MB gzip) exceed MirrXor's 2.0 MB browser payload budget, and recommended pairing a sparse **3–4 Hz** face detector (e.g. standalone YuNet-WASM or native `FaceDetector`) with a **30 Hz pure-JS pyramidal Lucas-Kanade (KLT) optical-flow ROI tracker**.

This prototype aligns directly with the coordinate and buffer conventions in `webapp/public/camera.js` and `webapp/public/face_tracker.mjs`:

- **Input frame layouts:**
  - `Uint8ClampedArray` / `Uint8Array` interleaved `RGBA` (`length === width * height * 4`), matching `ctx.getImageData(0, 0, width, height).data` in `webapp/public/camera.js` (`320×240` default analysis canvas, plus `640×480` full VGA support).
  - `Float32Array` / `Uint8Array` single-channel luma (`length === width * height`) for zero-overhead grayscale pipelines.
- **Anatomical ROI geometry (normalized `[0, 1]` coordinates relative to face bounding box `[fx, fy, fw, fh]`):**
  - `forehead`: `[0.28, 0.14, 0.44, 0.19]` (medial forehead / glabella above eyebrows, clear of hairline and top eyeglass rims).
  - `leftCheek`: `[0.15, 0.54, 0.26, 0.18]` (lower/lateral malar cheek below the eye/glasses band `0.33..0.54`).
  - `rightCheek`: `[0.59, 0.54, 0.26, 0.18]` (symmetric lower/lateral malar cheek).
  - Optional 5-point landmark initialization (`leftEye`, `rightEye`, `nose`, `leftMouth`, `rightMouth`) derives roll-compensated forehead and lower-malar cheek boxes per Section 5.2 of `docs/lightweight-face-roi-tracking.md`.
- **Outputs per 30 Hz frame:**
  - `forehead`, `leftCheek`, `rightCheek` objects each containing rotated 4-vertex `polygon`, axis-aligned `box: [x, y, w, h]`, `center: [cx, cy]`, and `inlierCount`.
  - Backward-compatible `rois: [forehead.box, leftCheek.box, rightCheek.box]` and `faceBox: [fx, fy, fw, fh]`.
  - Pose `{ cx, cy, scale, rollRad }`, `state` (`"idle" | "tracking" | "tracking_lost"`), fail-closed `reason`, `inlierCount`, `inlierRatio`, `motionPx`, and `confidence`.

---

## 2. Locked Algorithm Specification

### 2.1 Photometric Normalization & Padded ROI Pyramid
1. **Padded Face Crop:** Extract a padded grayscale crop around the current face pose (`pad = max(32, 0.45 * max(fwPx, fhPx))`, capped to frame bounds) into preallocated `Float32Array` buffers (zero per-frame heap allocation). At `width > 360`, if the padded crop exceeds `288 px` on an axis, downsample crop stride by `ds = 2`; otherwise operate at native `ds = 1` pixel resolution.
2. **Melanin-Fair Log-Luma Transform (G4):** Convert raw luminance `Y = 0.299 R + 0.587 G + 0.114 B` via a precomputed 256-entry lookup table:
   $$L(Y) = 255 \cdot \frac{\ln(1 + Y / 12)}{\ln(1 + 255 / 12)}$$
   This Weber-like log mapping compresses albedo-dependent gradient scaling between Fitzpatrick I–II (`Y ≈ 180–215`) and Fitzpatrick V–VI (`Y ≈ 40–70`) from `~4.4×` linear gradient disparity (`~20×` Shi-Tomasi eigenvalue disparity) down to `< 1.25×`, while turning multiplicative exposure/illumination scaling into an additive offset.
3. **3-Level Anti-Aliased Image Pyramid:** Build levels `L0` (`1×`), `L1` (`1/2×`), and `L2` (`1/4×`) using separable `[1, 2, 1] / 4` strided-2 filtering.

### 2.2 Glare-Safe, Skin-Tone-Fair Shi-Tomasi Anchor Selection
1. **Specular & Saturation Mask:** Flag pixels with raw `max(R, G, B) >= 245` (or `Y >= 245`) or `Y <= 8` as invalid and dilate the mask by `4 px` so corners are never placed on specular eyeglass reflections or clipped highlights.
2. **Zone-Balanced Corner Extraction:** Compute the 2×2 structure tensor over a `3×3` window (`Ix, Iy` central differences) strictly inside the inset interiors of `forehead`, `leftCheek`, and `rightCheek` (inset by `12%` to avoid eyebrows, hairlines, and glasses frames).
3. **Adaptive Per-Zone Thresholding (G4):** Within each zone independently, retain local maxima of the minimum eigenvalue $\lambda_{\min}$ exceeding $\max(\lambda_{\text{floor}}, 0.05 \cdot \lambda_{\max,\text{zone}})$ with non-maximum suppression (`minDist = max(4, round(0.20 * minRoiDim))`), targeting an equal quota (`12` features per zone, `36` total). This guarantees balanced spatial leverage across all three zones on both high- and low-contrast skin tones.

### 2.3 3-Level Pyramidal Lucas-Kanade (KLT) with FB & ZNCC Verification
1. **Coarse-to-Fine Iterative KLT:** Track each feature from `prevPyr` to `currPyr` across levels `L2 → L1 → L0` using a `7×7` window (`winRadius = 3`), bilinear interpolation, inverse-compositional spatial gradient matrix $G$, **zero-mean (DC-removed) patch residual** (for illumination/AWB and pulsatile rPPG invariance), up to `6` Gauss-Newton iterations per level (`convergence < 0.03 px`), rejecting ill-conditioned patches (`det(G)` or `λ_min` below floor).
2. **Forward-Backward (FB) Consistency Check:** Track each converged candidate backward from `currPyr` to `prevPyr` and reject any feature with round-trip error $\|\mathbf{p}_{\text{back}} - \mathbf{p}_{\text{prev}}\|_2 > 1.5\text{ px}$.
3. **Zero-Mean NCC (ZNCC) & Glare Rejection:** Reject any feature whose `7×7` patch ZNCC between `L0` frames is `< 0.72`, whose current patch standard deviation is `< 0.6`, or whose destination falls inside the dilated specular/saturation mask.

### 2.4 Similarity Transform Estimation (RANSAC + Trimmed IRLS) & Keyframe Reconciliation
1. **4-DoF Similarity Model:** Fit translation, uniform scale, and in-plane roll:
   $$\mathbf{q} = \begin{bmatrix} a & -b \\ b & a \end{bmatrix} \mathbf{p} + \begin{bmatrix} t_x \\ t_y \end{bmatrix}, \quad s = \sqrt{a^2 + b^2}, \quad \theta = \operatorname{atan2}(b, a)$$
2. **Deterministic 2-Point RANSAC:** Evaluate deterministic cross-zone point pairs with baseline $\ge 10\text{ px}$ (zero RNG non-determinism), rejecting unphysical per-frame jumps ($|s - 1| > 0.08$, $|\theta| > 8^\circ$, or translation $> 0.25 \cdot w_{\text{face}}$). Select the hypothesis maximizing inliers within residual threshold $\tau = \max(1.5, 0.015 \cdot w_{\text{face}})\text{ px}$.
3. **Trimmed IRLS Refinement & Degenerate-Spread Guard:** Refine `(a, b, tx, ty)` with 2 Huber-weighted least-squares iterations on RANSAC inliers. If surviving inliers span only a narrow baseline (`< 0.22 * w_face`, e.g. heavy single-side occlusion), clamp to pure translation (`s = 1, θ = 0`) for that step to prevent scale/roll lever-arm amplification.
4. **Smooth 3–4 Hz Keyframe Reconciliation:** When a sparse detector keyframe arrives while `tracking`, verify continuity (`IoU >= 0.30`, scale ratio in `[0.70, 1.45]`). On match, blend residual KLT drift smoothly (`alpha = 0.35`, with optional roll/scale alignment) and top up depleted zones without discarding healthy tracks. On mismatch (abrupt swap/jump), fail closed to `tracking_lost`.

### 2.5 Fail-Closed Loss, Occlusion & Scene-Cut / Seat-Swap Detection (G6)
Transition immediately (`<= 2 frames`) to `state = "tracking_lost"`, clear active tracks, and refuse to update ROIs until a new valid keyframe arrives whenever any of the following hold:
1. **Blank / Flat / Clipped Frame (`reason: "blank_frame"`):** Raw luma standard deviation inside the tracked face crop `< 2.5` or non-saturated pixel fraction `< 0.20`.
2. **Inlier Collapse (`reason: "low_inliers"` / `"occlusion"`):** Surviving RANSAC inliers `< 6` or `inlierRatio < 0.28` (note: losing 1 of 3 zones leaves ~60–67% inliers, keeping single-cheek occlusion safely tracked under G5).
3. **Warped Multi-Zone Appearance Verification (`reason: "scene_cut"`):** Maintain per-zone `8×8` zero-mean log-luma appearance templates (and normalized `(Cb, Cr)` chromaticity when RGBA is available) captured at lock and updated gently only on high-confidence frames. Evaluate the **second-highest** zone ZNCC across the 3 zones (immune to single-cheek occlusion in G5!): if the 2-of-3 consensus appearance ZNCC drops below `0.55` (or frame-to-frame full-crop correlation collapses alongside low inliers), trigger `tracking_lost` within `<= 2 frames`, preventing silent seat swaps or background drift.

---

## 3. Preregistered Quantitative Gates (G1–G6)

All gates below are locked prior to implementation and will be evaluated verbatim in `experiments/klt_face_roi/RESULTS.md`:

| Gate | Dimension | Locked Pass Criterion |
|---|---|---|
| **G1** | **Pure-JS Bundle Size** | `klt_tracker.mjs` total size **< 20 KB** unminified (and well under 20 KB minified), **zero external dependencies**, pure ESM JS. |
| **G2** | **Single-Threaded Speed** | Median per-frame update **< 2.0 ms** and **p95 < 4.0 ms** at both `320×240` and `640×480` grayscale ROI crop in single-threaded Node (`OMP_NUM_THREADS=1`), peak RSS **< 180 MB**. |
| **G3** | **30 Hz Tracking Accuracy** | Across deterministic multi-seed synthetic 30 Hz head motion (**translation ±25 px**, **scale ±15%**, **roll ±12°**) with **3 Hz keyframe cadence**: median ROI center error **< 2.0 px** and median ROI **IoU >= 0.85** across `forehead`, `leftCheek`, and `rightCheek`, decisively beating both (a) **hold-between-keyframes** and (b) **luma-box template shift** baselines. |
| **G4** | **Skin-Tone Fairness (FST I–II vs V–VI)** | Across synthetic Fitzpatrick I–II (high-albedo) vs Fitzpatrick V–VI (low-albedo, low linear contrast) skin textures under identical motion: **|IoU(I–II) − IoU(V–VI)| <= 0.03**, both >= 0.85 IoU and < 2.0 px median center error, and **0% false tracking-loss disparity** (`0` false losses in both groups). |
| **G5** | **Specular Glasses Glare & Partial Occlusion** | When synthetic bright specular glasses glare (`RGB >= 250`) flashes across the eye/glasses rim AND an opaque occluder sweeps across 1 cheek (`leftCheek` or `rightCheek`): tracker remains `tracking` on remaining anchors (`>= 95%` frame continuity), forehead center error stays **< 2.5 px** (never dragged onto the glasses rim), and unoccluded ROI IoU stays **>= 0.80**. |
| **G6** | **Fail-Closed Loss, Blank Frame & Scene-Cut / Seat-Swap** | Detects (a) sudden full-face occlusion, (b) blank/black/saturated frame, and (c) abrupt face/seat swap within **<= 2 frames**, transitions cleanly to `tracking_lost`, and exhibits **0 frames of background drift** after loss. |

---

## 4. Planned Files & Verification Protocol

After locking this `README.md` in Git and pushing to `origin/qxlsz/sprint-klt-roi-tracker`:
1. `experiments/klt_face_roi/klt_tracker.mjs` — Pure-JS zero-dependency ESM KLT tracker module.
2. `experiments/klt_face_roi/synthetic_face_bench.mjs` — Deterministic multi-seed synthetic textured-face video generator & G1–G6 benchmark harness (comparing KLT vs hold-between-keyframes and luma-box template baselines).
3. `experiments/klt_face_roi/klt_tracker.test.mjs` — Node built-in `node:test` verification suite (`node --test --test-concurrency=1`).
4. `experiments/klt_face_roi/RESULTS.md` — Exact measured G1–G6 metrics, latency percentiles, byte sizes, peak RSS (`/usr/bin/time -l`), and honest limitations (synthetic faces vs real webcam lenses/motion blur).
