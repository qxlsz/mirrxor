# Preregistration Lock: Pure-JS ESM Parity Module for CG1–CG6 Capture Gates

> **Status:** PREREGISTRATION LOCK (committed and pushed **prior** to writing any JS module or parity harness code)
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-screen-glow-js-parity` (base `origin/qxlsz/sprint-screen-glow-gate` `2746812`)
> **Python Reference:** `experiments/screen_glow_gate/{dsp.py,gates.py,scenarios.py,benchmark.py,test_screen_glow_gate.py}` at commit `2746812`
> **Scope & Runtime Contract:** All new files strictly under `experiments/screen_glow_gate/`; zero modifications to `webapp/`, `mac_app/`, `bench/`, or existing Python benchmark semantics from `2746812`; strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`); all caches/temp dirs routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`; peak RSS `< 150 MB`.

---

## 1. Objective

Port the validated, fairness-calibrated Capture Gates **CG1–CG6** and legacy `detect_awb_step` from the Python 3 reference (`2746812`, which passed `7/7` benchmark gates with `0.00%` FAR, `0.00%` FVR across FST I–VI, `0.045 BPM` clean MAE, and `100.0%` CG6 dark-room recall) into a **zero-dependency pure-JS ESM module** (`experiments/screen_glow_gate/cg_gate.mjs`) ready for future `webapp/public/` integration, and prove exact cross-language parity against Python across all **400 locked synthetic trials** plus **>= 50 fresh adversarial edge cases**.

---

## 2. Locked Pure-JS ESM API (`experiments/screen_glow_gate/cg_gate.mjs`)

### 2.1 Primary Entry Point

```js
export function evaluateCaptureGates(windowData, options = {})
```

#### Input `windowData`

| Field | Type | Description |
|---|---|---|
| `roisMasked` *(or alias `rois`)* | `Array<RGBSeries>` (length 3) | Masked diffuse skin ROI time series in order `[forehead, leftCheek, rightCheek]`. Each `RGBSeries` is `[r, g, b]` (or `{ r, g, b }`) where each channel is an `Array<number>` or `TypedArray` of equal finite length `N` (`48 <= N <= 2048`; standard capture window `N = 600` at `30.0 Hz`). |
| `bgPatches` | `Array<RGBSeries>` (length 2) | Row-aligned bilateral non-skin periphery / background patches `[bgLeft, bgRight]`, each of length `N`. |
| `fClip` *(optional)* | `Array<Array<number> \| TypedArray \| number>` (length 3) | Per-ROI specular clipped-pixel fraction (`max(R,G,B) >= 248/255`) in `[0, 1]`, either as length-`N` series (median taken) or pre-aggregated scalar per ROI. Defaults to `[0, 0, 0]`. |
| `fps` *(optional)* | `number` | Sampling rate in Hz. Defaults to `30.0` (must be finite and `> 0`). |

#### Input `options`

| Field | Type | Default | Description |
|---|---|---|---|
| `policy` | `'calibrated' \| 'verbatim'` | `'calibrated'` | `'calibrated'` uses fairness- and physics-calibrated CG1–CG6 thresholds (`2746812`); `'verbatim'` uses exact `ee6c68f` §10.1 thresholds for parity auditing. |
| `thresholds` | `Partial<ThresholdConfig>` | `undefined` | Optional shallow threshold overrides merged onto the selected policy defaults. |

#### Return Value

```js
{
  policy: 'calibrated' | 'verbatim',
  accepted: boolean,
  bpm: number | null,                 // null when accepted === false
  snrDb: number,                      // finite narrowband spectral SNR in dB (0.0 on invalid_input)
  reasons: string[],                  // ordered blocking reason tags, exact match to Python CGResult.reasons
  adaptiveMode: 'standard_pos' | 'cg3_tier1_pos_plus_gr',
  droppedForehead: boolean,
  uxAdvisories: string[],             // exact match to Python CGResult.ux_advisories
  invalidInput: boolean,              // true only on malformed/non-finite/short inputs (fail-closed)
  invalidReason: string | null,       // machine-readable validation failure tag or null
  gates: {
    awbStep: { pass: boolean, triggered: boolean, reason: 'awb_step' | null },
    cg1: { pass: boolean, triggered: boolean, reason: 'low_light' | null, hardHits: number, jointHits: number },
    cg2: { pass: boolean, triggered: boolean, reason: 'specular_clip' | null, clipHits: number, droppedForehead: boolean },
    cg3: { pass: boolean, triggered: boolean, reason: 'spectral_tilt' | null, tier: 0 | 1 | 2, adaptiveMode: string },
    cg4: { pass: boolean, triggered: boolean, reason: 'monitor_glow' | null, bgHit: boolean, skinCeilingHit: boolean, cheekGlareHit: boolean },
    cg5: { pass: boolean, triggered: boolean, reason: 'spatial_lighting_gradient' | null, staticHit: boolean, dynamicHit: boolean },
    cg6: { pass: true, active: boolean, frontLitDark: boolean, advisories: string[] },
  },
  observables: {
    muR: [number, number, number],
    muG: [number, number, number],
    muB: [number, number, number],
    yRoi: [number, number, number],
    muMin: [number, number, number],
    yFace: number,
    yBg: number,
    fClip: [number, number, number],
    sigmaHfG: [number, number, number],
    sigmaHfB: [number, number, number],
    rhoB: number,
    cRg: number,
    cBg: number,
    eBgCardiac: number,
    rSkinBg: number,
    fPeakBgBpm: number,
    fPeakSkinBpm: number,
    kappaBg: number,
    eSkinCardiac: number,
    deltaCLrStatic: number,
    deltaCLrDyn: number,
    awbStepMasked: boolean,
    activePosBpm: number,
    activePosSnr: number,
    activeTier1Bpm: number,
    activeTier1Snr: number,
  },
  thresholds: ThresholdConfig,        // frozen snapshot of active skin-tone-safe thresholds
  coachingHint: {
    severity: 'ok' | 'info' | 'warn' | 'block',
    headline: string,                 // concise plain-English banner for Settings drawer UI
    message: string,                  // actionable plain-English guidance (zero skin-tone assumptions)
    tags: string[],                   // union of blocking reasons + UX advisories
  },
}
```

### 2.2 Secondary Named Exports

- `CG_THRESHOLDS_CALIBRATED`, `CG_THRESHOLDS_VERBATIM`: Deeply frozen threshold tables documenting all skin-tone-safe CG1–CG6 bounds.
- `extractObservables(windowData)`: Returns the exact `observables` dictionary (or throws/returns structured error only via `evaluateCaptureGates` fail-closed wrapper; `extractObservables` itself returns `{ ok, observables, invalidReason }` or computes directly when valid).
- `detectAwbStep(roisRgb)`: Exact pure-JS port of `dsp.py:detect_awb_step` (`macpulse/features.py:61–115`).
- `posTrace(r, g, b, win = 48)`: Exact `O(T)` prefix-sum overlap-add POS (`dsp.py:pos_trace`).
- `gMinusRTrace(r, g)`: Exact 44-frame reflection-padded moving-average `g - r` trace (`dsp.py:g_minus_r_trace`).
- `estimateHrAndSnr(trace, extraTrace = null, fps = 30.0)`: Exact 2048-point Hann-windowed radix-2 FFT peak + parabolic interpolation + `±5`-bin SNR (`dsp.py:estimate_hr_and_snr`).
- `buildCoachingHint({ accepted, reasons, uxAdvisories, adaptiveMode, droppedForehead, invalidInput })`: Deterministic plain-English coaching hint generator for future Settings drawer UI.

### 2.3 Locked Skin-Tone-Safe Thresholds (`CG_THRESHOLDS_CALIBRATED`)

Matches `experiments/screen_glow_gate/gates.py` (`2746812`) verbatim:

| Gate | Parameter | Calibrated (Default) | Verbatim (`ee6c68f` §10.1) |
|---|---|---:|---:|
| **CG1** (`low_light`) | Hard floor (`>=2` ROIs): `yRoi / muG / muMin` | `< 26.0 / < 22.0 / < 10.0` | `< 45.0 / < 40.0 / < 18.0` |
| **CG1** (`low_light`) | Joint band (`>=2` ROIs): `yRoi / muG / muMin` AND `sigmaHfG` | `(< 50.0 / < 44.0 / < 20.0) && > 0.0028` | *(disabled)* |
| **CG2** (`specular_clip`) | Abstain (`>=2` ROIs) / Forehead-only drop | `> 0.20` / `> 0.35` | `> 0.20` / `> 0.35` |
| **CG3** (`spectral_tilt`) | Tier 2 abstain: `cRg` / `cBg` / `med(sigmaHfG)` | `> 0.85, < -0.10` / `> 0.30, < -1.10` / `> 0.0055` | `> 0.85, < -0.10` / `> 0.30, < -1.10` / *(disabled)* |
| **CG3** (`spectral_tilt`) | Tier 1 warm adapt: `cRg` / `cBg` / `rhoB` | `(0.45, 0.85]` / `< -0.55` / `> 2.5` | `(0.45, 0.85]` / `< -0.55` / `> 2.5` |
| **CG4** (`monitor_glow`) | BG gate: `eBgCardiac` & (`rSkinBg` OR (`|df|<=3` & `kappaBg`)) | `> 0.0028` & (`> 0.30` OR (`<= 3.0` & `>= 0.18`)) | `> 0.0035` & (`> 0.35` OR `<= 3.0`) |
| **CG4** (`monitor_glow`) | Skin ceiling / Cheek-glare ceiling | `> 0.015` / (`max(fClip[1..2]) > 0.10` & `> 0.0085`) | `> 0.015` / *(disabled)* |
| **CG5** (`spatial_lighting_gradient`) | Static / Dynamic L-R cheek divergence | `> 0.25` / `> 0.0040` | `> 0.25` / `> 0.0040` |
| **CG6** (UX advisory) | Front-lit dark room: `yFace` / `yBg` / `yFace/max(yBg,1)` | `>= 28.0` / `< 25.0` / `> 2.5` | `>= 45.0` / `< 25.0` / `> 2.5` |

### 2.4 Fail-Closed Input Validation Contract

On any malformed input (missing `roisMasked`/`bgPatches`, wrong ROI count `!= 3` or BG count `!= 2`, zero-length or `N < 48` or `N > 2048`, mismatched channel lengths, non-finite `fps <= 0`, or any `NaN`/`±Infinity` in ROI, BG, or `fClip` series), `evaluateCaptureGates`:
1. **Never throws** an uncaught exception.
2. **Fails closed** with `accepted: false`, `bpm: null`, `snrDb: 0.0`, `reasons: ['invalid_input']`, `invalidInput: true`, `gates.cg1..cg5.pass === false`, `gates.awbStep.pass === false`, and a clear plain-English `coachingHint` (`severity: 'block'`).
3. Finite boundary pixel values (including clipped `0` and `255` channels, flat constant signals, and extreme saturation) are **valid inputs** and MUST execute the full exact CG1–CG6 numerical pipeline with exact Python parity.

---

## 3. Locked Parity, Adversarial & Performance Acceptance Gates (P1–P4)

| Gate | Criterion | Verification Method |
|---|---|---|
| **P1 — Exact Decision Parity** | **400 / 400 (100.0%)** identical `accepted`, `reasons`, per-gate CG1–CG6 flags, `adaptiveMode`, `droppedForehead`, and `uxAdvisories` between JS and Python across all 400 locked synthetic trials (checked under **both** `calibrated` and `verbatim` policies = 800 policy evaluations), **PLUS >= 50 fresh adversarial edge cases** covering: `NaN`/`±Inf`, clipped `0`/`255` channels, zero-length & short windows (`N = 0, 1, 5, 47`), FST V–VI dark-room dim vs. well-lit static XDR boundary sweeps, `0.5%` chromatic screen swings, eyeglasses specular glare (`fClip` across `0.10 / 0.20 / 0.35` boundaries), split-screen gradients, extreme red/blue RGB tilt, warm 2700 K Tier 1 boundaries, and discrete AWB jumps. | `verify_js_python_parity.py` executing Python reference and Node sequentially (single-threaded) |
| **P2 — Numerical Parity** | Maximum absolute difference **`<= 1e-6`** between Python and JS across **every scalar CG1–CG6 observable** (`muR`, `muG`, `muB`, `yRoi`, `muMin`, `yFace`, `yBg`, `fClip`, `sigmaHfG`, `sigmaHfB`, `rhoB`, `cRg`, `cBg`, `eBgCardiac`, `rSkinBg`, `fPeakBgBpm`, `fPeakSkinBpm`, `kappaBg`, `eSkinCardiac`, `deltaCLrStatic`, `deltaCLrDyn`, `activePosBpm`, `activePosSnr`, `activeTier1Bpm`, `activeTier1Snr`, output `bpm`, and `snrDb`) across all 400 locked trials and all finite 600-frame adversarial edge cases. | Exact float64 diff accumulator in `verify_js_python_parity.py` |
| **P3 — Bundle Size & Latency** | `experiments/screen_glow_gate/cg_gate.mjs` strictly **`< 16 KB` (`< 16,384` bytes)**, zero external dependencies (pure standard ESM JS, no Node-only APIs so browser `webapp/public/` can import directly), and **median evaluation latency `< 0.5 ms`** per 20 s (`600`-frame) window in single-threaded Node, with peak RSS `< 150 MB`. | `wc -c`, static import check, warm per-window `performance.now()` percentile benchmark (`p50`, `p95`, `p99`), and `/usr/bin/time -l` |
| **P4 — Python Reference Immutability** | Existing `11 / 11` Python unit & regression tests in `test_screen_glow_gate.py` from `2746812` still pass unchanged (`git diff 2746812` confirms zero edits to any existing file from `2746812`). | `python3 -m unittest discover -s experiments/screen_glow_gate -p 'test_*.py' -v` + `git diff 2746812 --stat` |

---

## 4. Planned Deliverables (Phase 2 — After Lock Commit)

1. `experiments/screen_glow_gate/cg_gate.mjs` — Zero-dependency browser- and Node-compatible pure-ESM CG1–CG6 module (`< 16 KB`).
2. `experiments/screen_glow_gate/cg_gate.test.mjs` — Native Node test runner (`node --test --test-concurrency=1`) unit, boundary, adversarial, coaching-hint, and latency/size tests.
3. `experiments/screen_glow_gate/verify_js_python_parity.py` — Deterministic single-threaded cross-language parity runner executing Python vs. Node sequentially across all 400 locked trials (both calibrated & verbatim) + >= 50 adversarial edge cases, verifying P1–P3.
4. `experiments/screen_glow_gate/JS_PARITY_REPORT.md` — Final audit report with exact P1–P4 metrics, per-feature max abs diff table, adversarial suite breakdown, bundle byte size, latency percentiles, wall time, and `/usr/bin/time -l` peak RSS.
