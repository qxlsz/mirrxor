# JS Parity Verification Report — Facial rPPG Respiration & Background/Multi-ROI Strict Veto

**Branch:** `qxlsz/sprint-breath-bg-veto-js` (atop `origin/qxlsz/sprint-breath-bg-veto`, commit `e46adf2`)
**Preregistration lock commit:** `4f645a0` (`experiments/ppg_respiration/JS_PARITY_PLAN.md`)
**Core browser-pure module:** `experiments/ppg_respiration/breath_veto.mjs`
**Node / Python environment:** Node `v26.13.0`, Python `3.9.6` (pure stdlib, single-threaded)

---

## 1. Gate Summary (All Locked Gates Passed)

| Gate | Requirement (Locked in `JS_PARITY_PLAN.md`) | Observed Result | Status |
|---|---|---|---|
| **P1 Decision Parity** | `100.0%` identical accept/veto/abstain decisions & ordered `reasons` across all locked scenarios + `>= 30` adversarial edge cases | **`2,856 / 2,856` (`100.0%`)** identical decisions & reason codes across **288 cases** (`132` `bg_veto` + `120` `base` + `36` adversarial) | **PASS** |
| **P2 Numerical Parity** | Max absolute diff `<= 1e-6` on BrPM, quality, HR/SNR, background-veto, and multi-ROI coherence scores | **`max_abs_diff = 0.0`**, **`max_bpm_diff = 0.0`**, **`max_veto_score_diff = 0.0`** across **`30,157`** numeric checks (`0` mismatches) | **PASS** |
| **P3 Bundle Size & Purity** | `< 20 KB` (`< 20,480 B`) pure browser ESM, zero `node:*` imports, zero external deps | **`19,973` bytes (`19.50 KiB`)**, zero `node:*` imports, zero `import`/`require`/`process`/`Buffer` | **PASS** |
| **P3 Median Latency** | `< 2.0 ms` median per 60 s (1,801-frame @ 30 fps) window in single-threaded Node | BG+Multi-ROI active veto **`0.8409 ms`** median (`0.7763 ms` overall); full `rppg_consensus` + BG/multi-ROI strict veto **`1.7915 ms`** median | **PASS** |
| **P3 Peak RSS** | `< 150 MB` peak RSS via `/usr/bin/time -l` | Node unit tests **`73.45 MiB`** (`77,021,184 B`); 288-case streaming parity verifier **`99.91 MiB`** (`104,759,296 B`); Python unit tests **`40.59 MiB`** (`42,565,632 B`) | **PASS** |
| **P4 Python Immutability** | Zero edits to pre-existing files on `origin/qxlsz/sprint-breath-bg-veto`; all 24 existing Python tests pass | `git diff origin/qxlsz/sprint-breath-bg-veto` touches **0** pre-existing files; **24 / 24** Python tests pass | **PASS** |

---

## 2. Verification Corpus Breakdown (288 Total Cases)

All data exchanged cleanly via newline-delimited JSON (`$TMPDIR/parity_cases.jsonl`) with lossless tags for non-finite IEEE-754 floats (`NaN`, `+Infinity`, `-Infinity`) and zero interactive stdio pipes:

1. **Locked `bg_veto` Suite — 132 trials** (`11` scenarios × `3` fresh seeds × `4` trials):
   - Clean resting `8–24` BrPM under normal, static dim (`B0 ~ 35–55`), and static bright + uneven-DC (`B0 ~ 205–230`) walls
   - Whole-torso sway/heave decoy & symmetric shoulder shrug decoy
   - Low-SNR facial pulse (`< 0 dB` cardiac POS SNR)
   - Shared sway-chromatic wall spill dose-response (`30%`, `10%`, `2%`)
   - Static uneven lighting + sway (`0%` wall spill; both lateral/yaw phase-divergence and overhead specular-gradient subtypes)
   - `0%` spill spatially uniform face-only illumination + sway (exact identifiability limit)
2. **Locked Base `ppg_respiration` Suite — 120 trials** (`10` scenarios × `3` fresh seeds × `4` trials):
   - Clean resting `8–24` BrPM, torso heave & shoulder shrug decoys, `0.25 Hz` achromatic & chromatic screen flicker, low-SNR facial pulse, suppressed RSA, bradycardic beat-Nyquist cardiac-harmonic aliasing, low-SNR pulse + torso decoy, and shared sway-chromatic limit.
3. **Adversarial & Boundary Edge Cases — 36 cases**:
   - Breathing band extremes (`6.25`, `29.5`, out-of-band `4.5` and `36.0` BrPM)
   - Dark-skin low-SNR & borderline dark (`~8.5` DC) ROIs
   - Static / frozen frame boundaries (`100%` face frozen, `100%` bg frozen, `81%` vs `79%` frozen threshold)
   - Mixed cardiac + respiratory stress (bradycardia `42 bpm` + `24.5 BrPM`, tachycardia `135 bpm` + `8.5 BrPM`, suppressed RSA)
   - Off-frequency `16 BrPM` achromatic wall flicker, quadrature standalone BG SNR trigger, missing facial sub-ROI
   - `NaN` injections (face R/G/B, BG G, forehead G, timestamp, all-`NaN` RGB)
   - `+Inf` / `-Inf` injections (face G, BG R/G, timestamp, all-`+Inf` RGB)
   - Clipped / saturated (`~255`) and near-black (`~0`, `< 8` BG) signals
   - Structural window violations (`54 s` short window, `10 Hz` low fps, `600 ms` timestamp gap, empty `n = 0`)

---

## 3. Latency, Memory & Runtime Benchmarks

All runs executed sequentially (one single-threaded process at a time, `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), measured via `performance.now()` and `/usr/bin/time -l`:

### Per-Window JS Latency (132 × 60 s windows, 1,801 frames @ 30 fps)

| Stage | Windows | Median (ms) | Mean (ms) | p95 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|
| `rppg_consensus` (RIIV + POS + RIAV + RSA + consensus) | 132 | `1.0475` | `1.2775` | `2.3216` | `6.6743` |
| `fuseWithBgMultiRoiStrictVeto` (overall, incl. short-circuit abstentions) | 132 | `0.7763` | `0.5987` | `1.1019` | `1.6004` |
| `fuseWithBgMultiRoiStrictVeto` (active windows only) | 90 | `0.8409` | `0.8774` | `1.2499` | `1.6004` |
| **Full end-to-end window (`rppg_consensus` + BG/multi-ROI strict veto)** | **132** | **`1.7915`** | **`1.8761`** | **`2.8489`** | **`8.0316`** |

### Sequential Suite Wall Time & Peak RSS (`/usr/bin/time -l`)

| Command | Result | Wall Time | Max RSS | Peak Footprint |
|---|---|---:|---:|---:|
| `python3 -m unittest discover -s experiments/ppg_respiration -v` | 24/24 OK | `77.37 s` | `40.59 MiB` (`42,565,632 B`) | `36.78 MB` |
| `node --test --test-concurrency=1 experiments/ppg_respiration/breath_veto.test.mjs` | 8/8 OK | `0.23 s` | `73.45 MiB` (`77,021,184 B`) | `17.44 MB` |
| `python3 experiments/ppg_respiration/export_parity_batch.py` | 288 cases exported | `55 s` | — | — |
| `node --max-old-space-size=48 --max-semi-space-size=4 experiments/ppg_respiration/verify_js_parity.mjs` | 288/288 PASS (all gates) | `1.53 s` | `99.91 MiB` (`104,759,296 B`) | `75.79 MB` |

---

## 4. Key Implementation Notes for Exact Python Parity

- **4-way parallel Goertzel inner loop:** Evaluates 4 frequency bins per scan of the Hann-windowed `Float64Array`, preserving exact scalar recurrence `s = w[i] + c * s1 - s2` (0 ULP deviation vs Python) while eliminating Apple Silicon FMADD pipeline stalls (~2x speedup).
- **Exact Python `round(x, ndigits)` banker's rounding:** Matches CPython half-to-even decimal tie-breaking on IEEE-754 doubles, avoiding `0.01` rounding flips on exact half-way values.
- **Exact Python `%` positive angle wrapping & NaN-safe `min`/`max`:** Ensures identical behavior to Python across all `[-pi, pi]` phase wraps and all adversarial `NaN`/`±Inf` inputs without throwing.

---

## 5. Added Files (Strictly Scoped to `experiments/ppg_respiration/`)

- `experiments/ppg_respiration/JS_PARITY_PLAN.md` — Phase 1 preregistration lock (commit `4f645a0`).
- `experiments/ppg_respiration/breath_veto.mjs` — `19,973`-byte browser-pure zero-dependency ESM module.
- `experiments/ppg_respiration/breath_veto.test.mjs` — Single-threaded Node unit, browser-purity, size, and edge-case test suite.
- `experiments/ppg_respiration/export_parity_batch.py` — File-based `$TMPDIR` JSONL exporter for all 288 parity cases.
- `experiments/ppg_respiration/verify_js_parity.mjs` — Streaming `$TMPDIR` JSONL cross-language parity & latency verifier.
- `experiments/ppg_respiration/JS_PARITY_REPORT.md` — This verification report.
