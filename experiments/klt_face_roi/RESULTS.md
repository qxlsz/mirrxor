# MirrXor · Pure-JS 30 Hz KLT Face ROI Tracker — Benchmark Results (`RESULTS.md`)

**Preregistration Lock Commit:** `ae351ce` (`experiments/klt_face_roi/README.md`)  
**Branch:** `qxlsz/sprint-klt-roi-tracker` (atop `origin/main` @ `19f8449`)  
**Runtime:** Node.js `v26.13.0`, macOS Apple Silicon, strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`).

---

## 1. Preregistered Gate Scorecard (G1–G6)

| Gate | Criterion (Locked in `README.md`) | Measured Result | Verdict |
|---|---|---|---|
| **G1 Size** | `< 20 KB` pure JS unminified & minified, `0` external deps | **`19,997 B`** raw (`19.53 KiB`), **`14,814 B`** minified (`14.47 KiB`), **`7,586 B`** gzip (`7.41 KiB`), **`0`** external imports | **PASS** |
| **G2 Speed & RSS** | Median `< 2.0 ms`, p95 `< 4.0 ms` at `320×240` & `640×480` ROI crop; peak RSS `< 180 MB` | `320×240` RGBA: **`1.274 ms`** med / **`2.586 ms`** p95; `640×480` RGBA: **`1.258 ms`** med / **`2.355 ms`** p95; `640×480` Float32 luma: **`1.146 ms`** med / **`2.047 ms`** p95; peak RSS **`116.7 MiB`** (bench) / **`129.0 MiB`** (test suite) | **PASS** |
| **G3 Tracking Accuracy** | Median center error `< 2.0 px`, median IoU `>= 0.85` across 30 Hz `±25 px` / `±15%` scale / `±12°` roll with 3 Hz keyframes; beat hold & luma-box baselines | **KLT:** **`0.273 px`** median error (`0.565 px` p95), **`0.9742`** polygon IoU vs. **Hold:** `9.053 px` / `0.4702` IoU vs. **Luma-box SAD:** `6.462 px` / `0.5740` IoU | **PASS** |
| **G4 Skin-Tone Fairness** | FST I–II vs V–VI: `|ΔIoU| <= 0.03`, both `>= 0.85` IoU & `< 2.0 px`, `0` false-loss disparity | FST I–II: **`0.273 px`**, **`0.9742`** IoU, **`0`** losses; FST V–VI: **`0.297 px`**, **`0.9708`** IoU, **`0`** losses; `|ΔIoU|` = **`0.0034`**, false-loss disparity = **`0`** | **PASS** |
| **G5 Glare & Partial Occlusion** | Continuity `>= 95%`, forehead error `< 2.5 px`, unoccluded ROI IoU `>= 0.80` under glasses glare + sweeping 1-cheek occluder | Continuity **`100.0%`** (`1.0000`), forehead median error **`0.277 px`** (`0.781 px` p95), unoccluded median IoU **`0.9728`** | **PASS** |
| **G6 Fail-Closed Loss & Seat Swap** | Full occlusion, blank black/white, and seat swap detected in `<= 2` frames; `0` post-loss background drift frames | Full occlusion: **`1 frame`**, blank black: **`1 frame`**, blank white: **`1 frame`**, adversarial same-chair seat swap: **`1 frame`**, drift frames: **`0`**, clean re-acquisitions: **`20/20`** | **PASS** |

---

## 2. Detailed Measurements

### 2.1 Bundle Footprint (`experiments/klt_face_roi/klt_tracker.mjs`)
- **Raw unminified ESM:** `19,997` bytes (`19.53 KiB`)
- **Whitespace/comment-stripped minified:** `14,814` bytes (`14.47 KiB`)
- **Gzipped:** `7,586` bytes (`7.41 KiB`)
- **External imports / npm dependencies:** `0`

### 2.2 Per-Frame Latency & Peak Memory (`/usr/bin/time -l`)
Measured over 120 post-warmup frames (frames 20..139) under 30 Hz simultaneous translation/scale/roll motion with 3 Hz keyframe reconciliation:

| Input Mode | Resolution | Median (ms) | Mean (ms) | p95 (ms) | p99 (ms) |
|---|---|---:|---:|---:|---:|
| `Uint8ClampedArray` RGBA | `320×240` | `1.274` | `1.424` | `2.586` | `3.492` |
| `Float32Array` Luma | `320×240` | `1.100` | `1.230` | `1.855` | `3.898` |
| `Uint8ClampedArray` RGBA | `640×480` | `1.258` | `1.460` | `2.355` | `4.454` |
| `Float32Array` Luma | `640×480` | `1.146` | `1.265` | `2.047` | `2.920` |

- **Benchmark peak RSS (`/usr/bin/time -l`):** `122,404,864` bytes (**`116.7 MiB`**), peak memory footprint `89,789,576` bytes (`85.6 MiB`), wall time `6.08 s`.
- **Unit + benchmark test suite (`node --test --test-concurrency=1`):** `6/6` tests passed in `5.32 s`, peak RSS `135,315,456` bytes (**`129.0 MiB`**).

### 2.3 Multi-Seed 30 Hz Tracking Comparison (G3 & G4, 5 Seeds × 90 Frames)

| Tracker / Skin Preset | Median Center Error (px) | p95 Center Error (px) | Median Polygon IoU | False Tracking Losses |
|---|---:|---:|---:|---:|
| **KLT Tracker (FST I–II)** | **`0.273`** | **`0.565`** | **`0.9742`** | **`0`** |
| **KLT Tracker (FST V–VI)** | **`0.297`** | **`0.726`** | **`0.9708`** | **`0`** |
| Luma-Box 16×16 SAD Baseline (FST I–II) | `6.462` | — | `0.5740` | — |
| Hold-Between-Keyframes Baseline (FST I–II) | `9.053` | — | `0.4702` | — |

Key design drivers verified during development:
1. **1024-entry Weber log-luma LUT (`ln(1 + Y/12)`) + separable `[1, 2, 1]/4` L0 pre-smoothing:** Compressed albedo-driven Shi-Tomasi disparity while attenuating additive sensor read noise on dark skin (FST V–VI), narrowing the FST I–II vs V–VI IoU gap to **`0.0034`** with zero false losses in either group.
2. **Achromatic specular mask (`Y >= 242` or `max(RGB) >= 250 && chroma < 30`) + 4 px dilation + specular-masked `8×8` zone templates:** Prevented pale Fitzpatrick I–II diffuse skin peaks from triggering false glare masking while rejecting white glasses reflections from both KLT anchors and zone appearance templates.
3. **Occlusion-aware per-zone re-seeding:** Passing per-zone template health (`refZncc >= 0.55`) into `_seed()` prevented keyframe refreshes from seeding new corners onto a hand sweeping across a cheek, raising G5 continuity from `80.7%` to **`100.0%`** and cutting forehead error to **`0.277 px`**.

---

## 3. Honest Limitations (Synthetic Faces vs. Real Webcams)

While this prototype clears all preregistered synthetic gates (G1–G6), several real-world webcam effects are **not** captured by the deterministic 2D textured-face generator and must be validated on real video before production promotion into `webapp/public/`:

1. **Out-of-plane 3D yaw & pitch:** The synthetic face is a planar-warped 2D oval with 4-DoF similarity motion (translation, scale, in-plane roll). Real `> 15°` out-of-plane yaw/pitch causes perspective foreshortening, nose-bridge self-occlusion, and cheek contour appearance changes that can reduce KLT inlier longevity faster than in 2D synthetic tests.
2. **Motion blur, rolling shutter & low-light ISO noise:** Real laptop/phone webcams under dim indoor light (`< 80 lux`) exhibit longer exposure times, directional motion blur during rapid head turns, rolling-shutter skew, and spatially correlated ISP denoising/sharpening (plus H.264/MJPEG blockiness), which can degrade fine skin-pore corner repeatability relative to our additive uniform read noise (`σ = 1.2`).
3. **Complex real-world eyeglasses & reflections:** Real glasses introduce refractive distortion through curved lenses, thin metallic frames that sit close to brow/malar edges, and extended non-saturated room reflections (monitor glow) that may fall below the `Y >= 242` specular threshold.
4. **Auto-exposure / Auto-white-balance (AE/AWB) step shifts:** Although log-luma and zero-mean KLT residuals are invariant to multiplicative gain changes, abrupt camera AWB chromatic shifts could affect the `(Cb, Cr)` seat-swap guard (`maxChromaShift = 16`) unless coordinated with MirrXor's existing `awb_step` reset in `webapp/public/camera.js`.
5. **Non-rigid facial expressions & talking:** Speaking, smiling, or frowning deforms lower-cheek skin non-rigidly relative to the forehead. While RANSAC rejects localized outliers, sustained talking can reduce cheek inlier counts and should be paired with MirrXor's jaw-kinematics / motion quality gates.
6. **Detector-keyframe latency & jitter:** In the benchmark, 3 Hz keyframes arrive synchronously with zero pipeline latency; in a real browser Web Worker (e.g., YuNet-WASM at 3–4 Hz), detector results arrive `5–15 ms` behind the latest video frame and should be timestamp-aligned (propagated by KLT delta since the detector frame) before reconciliation.

---

## 4. Reproducibility Commands

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/klt-roi-tracker
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$TMPDIR"

/usr/bin/time -l node experiments/klt_face_roi/synthetic_face_bench.mjs
/usr/bin/time -l node --test --test-concurrency=1 experiments/klt_face_roi/klt_tracker.test.mjs
rm -rf "$TMPDIR"
```
