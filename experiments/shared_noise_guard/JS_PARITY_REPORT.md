# D7 Multi-Axis Noise Guard — Pure-JS Browser Parity Report

> **Verdict:** **PASS (ALL 4 PREREGISTERED GATES P1–P4 CLEARED WITH LARGE MARGIN).**  
> **Preregistration commit:** `0bdfe9a` ([JS_PARITY_PLAN.md](JS_PARITY_PLAN.md)), committed and pushed prior to writing any JavaScript or parity code.  
> **Python baseline:** `3c4e57e` (`origin/qxlsz/sprint-d7-noise-guard`), verified byte-identical (`0` diff bytes across `dsp.py`, `discriminators.py`, and `test_d6_audit.py`).  
> **Environment:** Node `v26.13.0`, Python `3.9.6`, macOS arm64, single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`), external caches only.

---

## 1. Gate Summary (P1–P4)

| Gate | Locked Criterion (`JS_PARITY_PLAN.md`) | Measured Result | Margin / Notes | Status |
|---|---|---|---|:---:|
| **P1 Decision & Axis Parity** | `100.0%` identical `accept/reject`, `reason`, `failReasons`, per-axis `axes`, and throw behavior across `>= 200` vectors | **`243 / 243` (`100.0%`)** (`230` valid + `9` invalid-throw + `4` NaN-evidence; `0` decision, `0` reason, `0` axes, `0` throw, `0` `d7_bg_present` mismatches) | Covers all 12 locked spoofs (`S1..S12`), `S0/S13`, 9 `HARD` + `F4`, `WEAK_LIGHT`, `P0..P11`, single/multi-patch `bg_rgb`, 60/25/45 fps, 2nd harmonic, flat/clipped, NaN/Inf | **PASS** |
| **P2 Numerical Parity** | Max `|JS - Py| <= 1e-6` across all 31 scalar D7 diagnostic features & `score` | **Max `3.067e-8`** (`bpm` max diff `4.121e-13`, `score` max diff `5.440e-14`) | **32.6× tighter** than `1e-6` gate (`~1e-14` relative IEEE-754 precision) | **PASS** |
| **P3 Speed, Footprint & Purity** | Median latency `< 2.0 ms`, peak RSS `< 150 MB`, bundle `< 24 KB`, zero `node:*` imports | **Median `0.653 ms`** (`mean 0.708 ms`, `p95 1.011 ms`, `p99 1.279 ms`), peak RSS **`<= 87.50 MiB`** across all steps, bundle **`23,634 B`** (`23.08 KiB`, 385 lines), zero `node:*` imports / zero external deps | **3.06× faster** than `2.0 ms` cap; clears both `24,000 B` and `24,576 B` | **PASS** |
| **P4 Python `3c4e57e` Immutability** | `D6_AUDIT_GATE=1` passes `30/30` unchanged; `git diff 3c4e57e` on Python files empty | **`30/30 OK` (0 failures, 3 audit-skipped)** in `13.59 s`, peak RSS `30.19 MiB`; `git diff 3c4e57e` = **`0 bytes`** | Zero Python source or test files modified | **PASS** |

---

## 2. Sequential Resource & Runtime Profile (`/usr/bin/time -l`)

Each stage ran sequentially in a single-threaded process with external `$TMPDIR` streaming NDJSON:

| Stage | Command | Result | Wall Time | Peak RSS (`/usr/bin/time -l`) |
|---|---|---|---:|---:|
| **Node unit & purity tests** | `node --test --test-concurrency=1 d7_guard.test.mjs` | **5/5 PASS** | `0.22 s` | `61.75 MiB` (`64,749,568 B`) |
| **Python parity export** | `python3 verify_d7_js_parity.py --mode export` | `243` vectors exported | `5.37 s` | `31.41 MiB` (`32,931,840 B`) |
| **Node parity runner** | `node $TMPDIR/d7_parity_runner.mjs ...` | `243` vectors evaluated (`230` timed) | `0.31 s` | `87.50 MiB` (`91,750,400 B`) |
| **Cross-language diff** | `python3 verify_d7_js_parity.py --mode diff` | `0` mismatches, max `3.067e-8` | `0.08 s` | `25.70 MiB` (`26,951,680 B`) |
| **Unmodified `D6_AUDIT_GATE=1`** | `D6_AUDIT_GATE=1 python3 test_d6_audit.py -v` | **30/30 OK** (`skipped=3`) | `13.59 s` | `30.19 MiB` (`31,653,888 B`) |

### Single-Window JS Latency Distribution (`n = 230` timed vectors after 8-vector V8 warm-up)
- **Median (`p50`):** `0.653 ms` *(gate `< 2.0 ms`)*
- **Mean:** `0.708 ms`
- **`p95`:** `1.011 ms`
- **`p99`:** `1.279 ms`
- **Max (incl. 1200-frame 60 fps + multi-patch BG):** `2.094 ms`
- **Module size (`d7_guard.mjs`):** `23,634 bytes` (`23.08 KiB`, 385 lines, unminified pure ESM)

---

## 3. Cross-Language Vector Coverage (`243` Deterministic Vectors)

| Vector Group | Count | Included Scenarios | Decision/Axis Parity |
|---|---:|---|---:|
| **Locked spoofs (`S1..S12` + `S0`, `S13`)** | 56 | Green-tilted (`S1`), magenta-tilted (`S2`), random screen (`S3`), nod shading (`S4`), nod redder skin (`S5`), breathing harmonics (`S6`), codec staircase (`S7`), keyframe pumping (`S8`), delayed smoothed noise (`S9`), AR(2) narrowband (`S10`), live face + green (`S11`), live face + screen (`S12`), `S0`, `S13` | `56 / 56` (`100%`) |
| **Hard negatives + `F4` shifts** | 33 | `neg_smix30/50/60`, `neg_illum_shared_band`, `neg_ar2_narrow_noise`, `neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, `neg_periodic_illum`, `neg_roi_phase_scrambled`, `F4 jump×1.2`, `F4 96° step` | `33 / 33` (`100%`) |
| **Weak ambient light (face-only)** | 15 | Pulse-strength `S1`, `S2`, `S3`, `S11`, `S12` | `15 / 15` (`100%`) |
| **Stressed real pulses** | 64 | `P0` clean/moderate, `pos_low_snr`, `P1 (57°)`, `P2a` UBFC-Phys, `P2b` CMU India, `P2c` CMU Sierra Leone, `P3` brightness any phase, `P4` `/3`, `P5` `/5`, `P6` uneven times, `P7` 2 s move, `P8` `0.5 BPM/s`, `P9` `1.0 BPM/s` ramp, `P10` 1-ROI occlusion, `P11` breathing swing | `64 / 64` (`100%`) |
| **Background-patch (`bg_rgb`, single & multi-patch)** | 40 | `BG_S0`, `BG_S1`, `BG_S2`, `BG_S3`, `BG_WEAK_S1`, `BG_S11/S12/S0` live-face HR recovery, `BG_pos_clean/low_snr` (including `K=2` multi-patch averaging) | `40 / 40` (`100%`) |
| **Frame rates & harmonics** | 16 | `140 BPM @ 60 fps` (`fs=60`, 1200 frames), `70 BPM` 2nd-harmonic-heavy (`0.75×`), non-integer resampling `25 fps` & `45 fps` | `16 / 16` (`100%`) |
| **Degenerate valid traces** | 6 | Constant flat (`128`), saturated clipped (`255`), clipped R/B webcam channels, `allowDechirp=false` | `6 / 6` (`100%`) |
| **Invalid inputs (must throw)** | 9 | Unstated 60 fps (`1200` frames at `fs=30`), 300 frames, 2 ROIs, `fs=10`, `fs=NaN`, `rgb` `NaN`/`+Inf`/`-Inf`, `bg_rgb` `NaN` | `9 / 9` (`100%`) |
| **NaN/Inf injected into `Evidence`** | 4 | `d7_snr=NaN`, `d7_a_nb=NaN`, `bpm=Inf`, `d7_c_pair=NaN` (all fail closed with `"nonfinite"`) | `4 / 4` (`100%`) |
| **Total** | **243** | | **`243 / 243` (`100.0%`)** |

---

## 4. Per-Field Numerical Parity (`max |JS - Py|` Across All 230 Valid Vectors)

| Feature | Max `|JS - Py|` | Worst-Case Vector | Feature | Max `|JS - Py|` | Worst-Case Vector |
|---|---:|---|---|---:|---|
| `bpm` | `4.121e-13` | `spoof_S7_51003` | `d7_a_norm` | `3.435e-16` | `spoof_S2_51002` |
| `amp` | `1.114e-14` | `edge_clipped_ch_51091` | `d7_zp_norm` | `1.266e-16` | `spoof_S12_51003` |
| `d7_bpm` | `4.121e-13` | `spoof_S7_51003` | `d7_angle_deg` | `8.953e-12` | `spoof_S6_51000` |
| `d7_slope_bpm_s` | `4.408e-14` | `hard_neg_smix60_51011` | `d7_c_pair` | `3.708e-14` | `spoof_S6_51000` |
| `d7_chrom_amp` | `2.168e-17` | `hard_neg_illum_shared_band_51012` | `d7_min_pair_snr` | `3.183e-10` | `spoof_S3_51003` |
| `d7_snr` | `3.965e-09` | `spoof_S3_51003` | `d7_third_roi_snr` | `2.059e-09` | `spoof_S3_51003` |
| `d7_lsnr` | `7.050e-09` | `spoof_S1_51000` | `d7_third_amp_ratio` | `9.281e-14` | `BG_S3_screen_51001` |
| `d7_sub_agree` | `0.000e+00` | *(exact)* | `d7_third_cos` | `1.699e-13` | `BG_S0_bare_51001` |
| `d7_sub_snr_2nd` | `5.613e-09` | `spoof_S3_51003` | `d7_min_chrom_cos` | `3.220e-14` | `spoof_S7_51003` |
| `d7_plv8` | `1.749e-12` | `BG_S1_green_51002` | `d7_min_rgb_cos` | `5.196e-14` | `spoof_S7_51003` |
| `d7_ecoh8` | `3.697e-14` | `hard_neg_smix60_51011` | `d7_bg_snr` | `3.565e-10` | `BG_S3_screen_51001` |
| `d7_a_nb` | `7.766e-14` | `hard_neg_illum_shared_band_51012` | `d7_bg_coh_raw` | `7.019e-14` | `BG_S2_magenta_51002` |
| `d7_h34` | `1.249e-13` | `hard_neg_illum_shared_band_51010` | `d7_bg_coh_post` | `7.172e-14` | `BG_S2_magenta_multi_51003` |
| `d7_max_q_crest` | `7.168e-13` | `spoof_S9_51002` | `d7_bg_eta` | `1.115e-13` | `BG_S3_screen_51002` |
| `d7_rho_chrom` | `2.442e-14` | `hard_neg_smix30_51012` | `d7_rival_snr` | `1.698e-11` | `spoof_S12_51001` |
| `d7_illum_snr` | `3.067e-08` | `spoof_S2_51003` *(SNR `~1e6`)* | `score` | `5.440e-14` | `hard_neg_smix60_51011` |

---

## 5. Browser Integration Readiness & Reproducibility

`experiments/shared_noise_guard/d7_guard.mjs` exports `D7_VERSION`, `D7_CONSTANTS`, `D7_THRESHOLDS`, `extractD7Evidence(rgb, options)`, `evaluateD7(ev, options)`, and `runD7Guard(rgb, options)`. It accepts standard JS arrays or `Float64Array`/`Float32Array` channels, requires zero Node or bundler shims, and is ready to be imported directly in `webapp/public/` alongside `mirrxor-browser-v1`/`browser-v2` once real-face camera calibration is completed.

### Reproducibility
```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/d7-js-parity \
       XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache \
       NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm \
       OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
       PYTHONDONTWRITEBYTECODE=1
mkdir -p "$TMPDIR"

# 1. Node unit & browser-purity tests
/usr/bin/time -l node --test --test-concurrency=1 experiments/shared_noise_guard/d7_guard.test.mjs

# 2. Sequential cross-language parity verification (243 vectors)
/usr/bin/time -l python3 experiments/shared_noise_guard/verify_d7_js_parity.py --mode export --tmp-dir "$TMPDIR"
/usr/bin/time -l node "$TMPDIR/d7_parity_runner.mjs" "$TMPDIR/vectors.ndjson" "$TMPDIR/js_results.ndjson" "$TMPDIR/js_timing.json"
/usr/bin/time -l python3 experiments/shared_noise_guard/verify_d7_js_parity.py --mode diff --tmp-dir "$TMPDIR"

# 3. Unmodified Python 3c4e57e audit gate & immutability verification
D6_AUDIT_GATE=1 /usr/bin/time -l python3 experiments/shared_noise_guard/test_d6_audit.py -v
git diff 3c4e57e -- experiments/shared_noise_guard/dsp.py experiments/shared_noise_guard/discriminators.py experiments/shared_noise_guard/test_d6_audit.py

rm -rf "$TMPDIR"
```
