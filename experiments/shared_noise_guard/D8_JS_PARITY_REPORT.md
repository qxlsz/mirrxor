# D8 Multi-Axis Noise Guard — Pure-JS Browser Parity Verification Report

> **Verdict:** **PASS (ALL P1–P4 GATES CLEARED)** — `experiments/shared_noise_guard/d8_guard.mjs` (`27,599 B`, zero `node:*` imports, zero dependencies) closes the `d7_guard.mjs` (`0692294`) blind-wall-patch & slow-heart holes and achieves **100.0% decision/fail-reason/axis/throw parity (0/334 mismatches)** and **`3.051e-8` max scalar diff** (33× tighter than `1e-6`) against Python `D8_multi_axis_guard` (`b140bf8`) via file-based `$TMPDIR` JSONL exchange, at **`0.716 ms` median single-window latency** in single-threaded Node.  
> **Preregistration commit:** `79e4553` ([D8_JS_PARITY_PLAN.md](D8_JS_PARITY_PLAN.md)), committed and pushed prior to writing any JS or parity code.  
> **Base Python commit:** `b140bf8` (`origin/qxlsz/sprint-d8-noise-guard`); all Python source and audit/prospective test files verified **byte-identical** (`0` diff bytes).

---

## 1. Executive Summary & Locked Gate Results (`P1`–`P4`)

| Gate | Requirement (Locked in `79e4553`) | Measured Result | Status |
|---|---|---|---:|
| **P1 Decision & Validation Parity** | `100.0%` exact `accepted`, `reason`, `failReasons`, `axes`, `d7_bg_present`, and throw parity across `>= 300` canonical vectors spanning all D6 & D7 audit attacks | **334 / 334 (100.0%)** (`306` valid, `20` invalid-throw, `8` poisoned-`Evidence`; `0` mismatches across all categories) | **PASS** |
| **P2 Numerical Parity** | `max |JS - Py| <= 1e-6` across all 37 scalar `D8Evidence` fields, `decision.bpm`, and `decision.score` | **`3.051e-8`** overall (`d7_illum_snr`); `decision.bpm <= 2.842e-14`; `score <= 4.846e-14`; raw angle `<= 4.519e-12` | **PASS** |
| **P3 Speed, Footprint & Purity** | `< 28 KB` (`< 28,672 B`), zero `node:*` imports/globals, `< 2.0 ms` median latency, `< 150 MiB` peak RSS | **`27,599 B` (`26.95 KiB`)**, zero `node:*` imports (`7/7` unit tests), **median `0.716 ms`** (mean `0.856 ms`, p95 `1.517 ms`, p99 `2.070 ms`), peak RSS `<= 91.73 MiB` | **PASS** |
| **P4 Immutability & Audit Gates** | Zero diff vs `b140bf8` on Python source & tests; unmodified `D6_AUDIT_GATE=1` (`30/30`) & `D7_AUDIT_GATE=1` (`31/31`) pass | **`0` diff bytes**; `D6_AUDIT_GATE=1` **30/30 OK** (`3` audit-skipped); `D7_AUDIT_GATE=1` **31/31 OK** (`8` audit-skipped) | **PASS** |

---

## 2. Suite Execution, Wall Time & Peak RSS (`/usr/bin/time -l`)

All runs executed sequentially (one single-threaded process at a time) under `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1` with Node `v26.13.0` and Python `3.9.6`.

| Step | Command / Suite | Result | Wall Time | Peak RSS (`/usr/bin/time -l`) |
|---|---|---|---:|---:|
| **1. Node unit & purity tests** | `node --test --test-concurrency=1 d8_guard.test.mjs` | **7/7 PASS** | `0.31 s` | `60.50 MiB` (`63,438,848 B`) |
| **2. Python JSONL batch export** | `python3 export_d8_parity_batch.py --out-dir "$TMPDIR"` | **334 vectors** (`36.36 MiB` JSONL) | `11.95 s` (`11.71 s` export) | `38.84 MiB` (`40,730,624 B`) |
| **3. Node file-based parity & bench** | `node verify_d8_js_parity.mjs --batch "$TMPDIR/d8_parity_batch.jsonl"` | **0/334 mismatches**, P1–P3 PASS | `0.68 s` (`0.563 s` inner) | `91.73 MiB` (`96,190,464 B`) |
| **4. P4 `D6_AUDIT_GATE=1`** | `D6_AUDIT_GATE=1 python3 test_d6_audit.py` | **30/30 OK** (`3` audit-skipped) | `17.51 s` | `35.78 MiB` (`37,519,360 B`) |
| **5. P4 `D7_AUDIT_GATE=1`** | `D7_AUDIT_GATE=1 python3 test_d7_audit.py` | **31/31 OK** (`8` audit-skipped) | `130.16 s` | `41.14 MiB` (`43,139,072 B`) |

### Node Single-Window Latency Distribution (`runD8Guard`, `n = 306` Valid Windows After 12-Window JIT Warm-Up)

| Metric | Value | Gate |
|---|---:|---|
| **Median (p50)** | **`0.716 ms`** | `< 2.0 ms` (**PASS**) |
| **Mean** | `0.856 ms` | — |
| **p95** | `1.517 ms` | — |
| **p99** | `2.070 ms` | — |
| **Max** | `3.218 ms` | — |
| **Bundle size (`d8_guard.mjs`)** | **`27,599 B` (`26.95 KiB`)** | `< 28,672 B` (**PASS**) |

---

## 3. Parity Vector Coverage (`334` Canonical Deterministic Vectors)

| Category | Vectors | Scope Covered | Mismatches |
|---|---:|---|---:|
| `wall_blind` (`W1`, `W2`, `W5`) | 33 | `S3` bare & `S12` live + unlit (0%), black, white, laptop 6% share, weak-lamp mismatch, `S0` unlit | **0** |
| `wall_lit` + `wall_lit_multi` (`W3`, `W4`, `W6`–`W9`) | 55 | `BG_S0/S1/S2/S3/WEAK_S3(15%)/S11/S12/S0_live` (0 lag, row lag, arbitrary lag, tinted lag, multi-patch), `W6` two lights, `W7` 20% skin in patch, `W8` moving wall, `W9` dark skin + dark 8-bit wall | **0** |
| `d7_audit` second-order attacks | 54 | `H1` slow hearts (`34–44` & `45 BPM`), `H3` (`170–190 BPM`), `H4` paced breathing (bare & live), `L4` turning hue (face & laptop wall), `L5` screen at double, `J1`/`J2`/`J3` breathing RSA, `N1`–`N6` glides, covered regions & chewing | **0** |
| `d6_spoof` (`S0`–`S13`) | 42 | All 14 locked D6 audit spoofs | **0** |
| `d6_hard` + `d6_weak` | 32 | All 9 `HARD` negatives + `F4` (`jump=1.2`, `step=96°`) + all 5 weak ambient light variants | **0** |
| `pulse` (`P0`–`P11` + low SNR + common-starved) | 54 | Clean, moderate, low SNR, high/low common-starved, `P1 57°`, `P2a/b/c`, `P3`–`P7`, `P8 (0.5 BPM/s)`, `P9 (1.0 BPM/s)`, `P10` (1-ROI occlusion), `P11` | **0** |
| `fps`, `harmonic`, `resample` | 16 | `H2` `160 BPM` @ `24 / 30 / 60 fps`, `70 BPM` 2nd-harmonic-heavy, `25 fps` & `45 fps` resampling | **0** |
| `option` + `ablation` | 12 | `allowDechirp=false`, `allowBgRetime=false`, plus 10 `evaluateD8` ablation switches (`unconditional_limits`, `bg_residual_veto`, `turning_hue`, `sub55_harmonic`, `rsa_twin_exempt`, `thin_dechirp`, `thin_two_roi`, `codec_sawtooth`, `temporal_coherence`, `roi_rgb_consistency`) | **0** |
| `edge` (flat & clipped) | 8 | Constant `128`, clipped `255`, clipped `0`, flat face + lit wall (preserving `d8_bg_peak_*`), per-channel clipped pulses | **0** |
| `invalid` (strict `R0` refusal) | 20 | Unstated 60 fps, wrong shapes, out-of-range/NaN/bool/str `fs`, empty/short `bg_rgb`, `NaN`/`±Inf`/`true`/`false`/`"122.0"`/`null` in `rgb` & `bg_rgb` (all throw `ValueError` in Python & `RangeError` in JS) | **0** |
| `nan_evidence` (fail-closed) | 8 | `NaN`/`+Inf` injected into `d7_snr`, all 6 `d8_*` fields, and `cos_bvp2` (all fail closed with `reason === "nonfinite"`, `axes.integrity === false`) | **0** |
| **Total** | **334** | **All D6 & D7 audit attacks + edge & integrity vectors** | **0 / 334** |

---

## 4. Per-Field Numerical Parity (`max |JS - Py|` Across All 306 Valid Vectors)

All 37 scalar `D8Evidence` fields, `decision.bpm`, and `decision.score` are well below the locked `1e-6` gate (maximum across all fields is `3.051e-8` on high-magnitude `d7_illum_snr` > 10⁴):

| Field | Max `|JS - Py|` | Worst-Case Vector |
|---|---:|---|
| **`score`** | `4.846e-14` | `d6_spoof_S6_81010` |
| **`decision.bpm`** | `2.842e-14` | `BG_S12_rowlag_81010` |
| `bpm` / `d7_bpm` | `2.842e-13` | `BG_S1_green_0lag_81001` |
| `amp` | `3.160e-15` | `edge_clipped_ch_81020` |
| `d7_slope_bpm_s` | `1.684e-13` | `H4_paced_bare_81010` |
| `d7_chrom_amp` | `2.082e-17` | `d6_spoof_S13_81010` |
| `d7_snr` | `3.209e-9` | `W1_S3_unlit_81010` |
| `d7_lsnr` | `1.120e-8` | `d6_spoof_S13_81011` |
| `d7_sub_agree` | `0.000e+0` | *(exact)* |
| `d7_sub_snr_2nd` | `2.176e-9` | `J1_strong_3x_81012` |
| `d7_plv8` | `9.581e-14` | `H4_paced_bare_81010` |
| `d7_ecoh8` | `9.592e-14` | `W2_S3_laptop6_81012` |
| `d7_a_nb` | `4.763e-14` | `d6_hard_neg_illum_shared_band_81001` |
| `d7_h34` | `9.628e-13` | `H3_fast_170_190_81011` |
| `d7_max_q_crest` | `8.247e-13` | `d6_spoof_S9_81012` |
| `d7_rho_chrom` | `4.496e-14` | `H4_paced_bare_81010` |
| **`d7_illum_snr` *(overall max)*** | **`3.051e-8`** | `d6_spoof_S1_81012` |
| `d7_a_norm` / `d7_zp_norm` | `6.124e-16` / `3.504e-16` | `d6_spoof_S5_81012` / `W1_S12_black_81011` |
| `d7_angle_deg` *(raw & circular)* | `4.519e-12` | `d6_spoof_S6_81011` |
| `d7_c_pair` / `d7_min_pair_snr` | `2.776e-14` / `1.412e-9` | `H4_paced_bare_81010` / `W1_S3_black_81010` |
| `d7_third_roi_snr` / `amp_ratio` / `cos` | `4.384e-10` / `1.523e-13` / `3.484e-13` | `W1_S3_black_81011` / `S5_81012` / `BG_S1_81001` |
| `d7_min_chrom_cos` / `d7_min_rgb_cos` | `8.554e-14` / `5.485e-14` | `d6_spoof_S5_81012` / `W9_dark_no_pulse_81010` |
| `d7_bg_snr` / `coh_raw` / `coh_post` / `eta` | `1.095e-9` / `1.671e-13` / `1.474e-13` / `2.194e-13` | `BG_S3_anylag_81010` / `BG_S0` / `BG_S1` / `BG_S3` |
| `d7_rival_snr` | `2.271e-11` | `d6_spoof_S11_81010` |
| **`d8_roundness` *(R4)*** | **`1.119e-13`** | `H1_edge_45_81011` |
| **`d8_sub55_ratio` *(R5)*** | **`8.811e-13`** | `H1_edge_45_81012` |
| **`d8_rival_twin_ratio` *(R6)*** | **`6.537e-12`** | `H1_edge_45_81012` |
| **`d8_bg_peak_snr` *(R2)*** | **`5.341e-9`** | `W6_two_lights_81012` |
| **`d8_bg_peak_bpm` *(R2)*** | **`0.000e+0`** | *(exact)* |
| **`d8_bg_lag_s` *(R3)*** | **`3.206e-15`** | `W5_2ndlight_live_81010` |

---

## 5. Deliverables & Reproducibility

### Added Files (Strictly Under `experiments/shared_noise_guard/`)
- [D8_JS_PARITY_PLAN.md](D8_JS_PARITY_PLAN.md) — Preregistered API & P1–P4 gates (`79e4553`).
- [d8_guard.mjs](d8_guard.mjs) — Browser-pure, zero-dependency ESM port (`27,599 B`, zero `node:*` imports).
- [d8_guard.test.mjs](d8_guard.test.mjs) — Single-threaded Node unit & browser-purity tests (`7/7 PASS`).
- [export_d8_parity_batch.py](export_d8_parity_batch.py) — Streaming `$TMPDIR` JSONL exporter (`334` vectors + Python `b140bf8` reference outputs).
- [verify_d8_js_parity.mjs](verify_d8_js_parity.mjs) — Streaming `$TMPDIR` JSONL verifier & latency bench.
- [D8_JS_PARITY_REPORT.md](D8_JS_PARITY_REPORT.md) — This report.

### Reproducibility Commands

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/d8-js-parity
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
mkdir -p "$TMPDIR"

/usr/bin/time -l node --test --test-concurrency=1 experiments/shared_noise_guard/d8_guard.test.mjs
/usr/bin/time -l python3 experiments/shared_noise_guard/export_d8_parity_batch.py --out-dir "$TMPDIR"
/usr/bin/time -l node experiments/shared_noise_guard/verify_d8_js_parity.mjs \
  --batch "$TMPDIR/d8_parity_batch.jsonl" \
  --summary-out "$TMPDIR/d8_parity_summary.json"
D6_AUDIT_GATE=1 /usr/bin/time -l python3 experiments/shared_noise_guard/test_d6_audit.py
D7_AUDIT_GATE=1 /usr/bin/time -l python3 experiments/shared_noise_guard/test_d7_audit.py

rm -rf "$TMPDIR"
```
