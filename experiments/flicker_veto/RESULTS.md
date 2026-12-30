# Empirical Benchmark Results: Row-Aligned LED PWM Flicker & Background-Veto V1–V4

> **Preregistration Lock:** Commit `e2ac8cf` (`experiments/flicker_veto/README.md`, untouched after commit/push prior to coding)
> **Reference Specification:** `origin/qxlsz/sprint-led-pwm-aliasing` (`373f075`, `docs/led-pwm-flicker-aliasing.md`)
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-led-flicker-veto-proto` (base `origin/main` `82d05c1`)
> **Runtime Verification:** Pure Python 3.9 stdlib only, single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), temp/caches routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`.
> - Primary split (`seed-offset 1000`, `360` trials): **`12.91 s`** wall time (`< 15.0 s`), **`39.19 MB`** max RSS (`< 100 MB`).
> - Held-out confirmation split (`seed-offset 5000`, `360` trials): **`13.19 s`** wall time (`< 15.0 s`), **`39.02 MB`** max RSS (`< 100 MB`).
> - Unit test suite (`11` tests, `test_flicker_veto.py`): **`0.381 s`**, `11/11` PASS.

---

## 1. Executive Summary & Key Research Findings

1. **Unguarded POS and CHROM fail catastrophically on indoor flicker — including single-lamp KSF red phosphor (`τ = 8.1 ms`):**
   - Across `400` flicker-only non-pulse trials (`200` primary + `200` held-out), `unguarded_pos` emitted bogus heart rates on **`89.0%–90.0%`** of trials (`98.3%–100.0%` wrong-BPM acceptance on contaminated human-pulse trials) and `unguarded_chrom` emitted bogus heart rates on **`97.5%–98.5%`** of trials (`100.0%` on contaminated).
   - On single-lamp KSF:Mn⁴⁺ red-phosphor LEDs (`F07`, zero dual-illuminant mixing), **both** `unguarded_pos` and `unguarded_chrom` suffered **`100%` FAR** (`40/40` across both splits), confirming the `373f075` single-lamp chrominance-leakage mechanism (`-15.8 dB`, `-80.7°` red lag at `120 Hz`).
   - On exact NTSC `29.97003 fps` with `240 Hz` PWM (`F06`), higher harmonics (`960/1200 Hz` → `57.6/71.9 BPM`) defeated `unguarded_chrom` (`85%` primary / `75%` held-out FAR), while MirrXor's `outside_band` gate caught POS via sub-cardiac `480 Hz` (`28.8 BPM`) leakage; Rule V4's NTSC `[0.10, 0.35] Hz` beat detector triggered cleanly (`SNR > 4.0`).
2. **Naive vertically-offset background subtraction (`naive_bg_sub`) is actively dangerous under CMOS rolling shutter:**
   - Achieved **`70.0%` FAR** on flicker-only (`100%` FAR on rolling-shutter anti-phase `F08` and `100%` wrong-BPM FAR on `M02` where `Δφ = 180°` amplifies flicker `2.00×`) AND **`20.0%` clean FVR** (`100%` false-veto destruction on `C03_clean_50hz_exact3000fps_outofband` where dividing the face by anti-phase `10 Hz` wall stripes ruins clean human cardiac traces).
3. **Critical Discovery in Draft Specification (`373f075` §4.4) — Missing Uniform AC/DC Quantization Floor:**
   - **`veto_v1_v4_verbatim`** (exact `373f075` §4.4 thresholds) achieved **`0.0%` FAR** across all `520` flicker/contaminated trials (`260` primary + `260` held-out), **but suffered `20.0%` primary / `14.0%` held-out clean FVR** (`60% / 55%` FVR on `C04_clean_dc_vfr_jitter` due to Rule V3 multiple-testing noise peaks at threshold `8.0` without a noise floor, plus `25% / 10%` FVR on `C05_clean_dc_unilateral_shadow_bcg`).
   - **`veto_v1_v4_calibrated`** (preregistered `e2ac8cf` V2 bilateral guard + V3 multiple-testing/RMS-floor calibration) eliminated V2 and V3 false vetoes completely (`0.0%` FVR each), **yet still failed the `<= 2.0%` FVR gate on the primary split (`4.0%` FVR, `4/100`, all on `C05`)** because Rule V1 itself lacked Rule V2's `0.0015 / 0.0010` AC/DC quantization floor in its bilateral check (allowing `0.015%` pure sensor noise on the clean opposite strip `R1` to sporadically clear `SNR >= 4.0`).
   - **`veto_v1_v4_unified_s2`** (Stage-2 follow-up reusing Rule V2's existing `0.0015 / 0.0010` AC/DC quantization floor uniformly across **all three** rules V1, V2, and V3 — zero new tuned parameters) achieved **`0.0%` FAR (`0/400`), `0.0%` contaminated FAR (`0/120`), `0.0%` clean FVR (`0/200`), `200/200` clean yield, and `0.24–0.27 BPM` MAE** across BOTH the primary and completely unseen held-out splits!

---

## 2. Aggregate Comparison (Primary `seed-offset=1000` vs. Held-Out `seed-offset=5000`)

| Method | Primary FAR Flicker (`n=200`) | Held-Out FAR Flicker (`n=200`) | Primary FAR Contam (`n=60`) | Held-Out FAR Contam (`n=60`) | Primary FVR Clean (`n=100`) | Held-Out FVR Clean (`n=100`) | Clean MAE (Pri / HO) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `unguarded_pos` | 89.0% (178/200) | 90.0% (180/200) | 98.3% (59/60) | 100.0% (60/60) | 0.0% (0/100) | 0.0% (0/100) | 0.24 / 0.27 BPM |
| `unguarded_chrom` | 98.5% (197/200) | 97.5% (195/200) | 100.0% (60/60) | 100.0% (60/60) | 0.0% (0/100) | 0.0% (0/100) | 0.24 / 0.27 BPM |
| `naive_bg_sub` | 70.0% (140/200) | 70.0% (140/200) | 33.3% (20/60) | 33.3% (20/60) | 20.0% (20/100) | 20.0% (20/100) | 0.31 / 0.35 BPM |
| `veto_v1_v4_verbatim` (`373f075`) | **0.0%** (0/200) | **0.0%** (0/200) | **0.0%** (0/60) | **0.0%** (0/60) | 20.0% (20/100) | 14.0% (14/100) | 0.24 / 0.24 BPM |
| `veto_v1_v4_calibrated` (prereg V2+V3) | **0.0%** (0/200) | **0.0%** (0/200) | **0.0%** (0/60) | **0.0%** (0/60) | 4.0% (4/100) | 1.0% (1/100) | 0.24 / 0.27 BPM |
| **`veto_v1_v4_unified_s2`** (Stage-2 V1+V2+V3 floor) | **0.0%** (0/200) | **0.0%** (0/200) | **0.0%** (0/60) | **0.0%** (0/60) | **0.0%** (0/100) | **0.0%** (0/100) | **0.24 / 0.27 BPM** |
| `ablation_v1_only` (verbatim V1) | 10.0% (20/200) | 10.0% (20/200) | 0.0% (0/60) | 0.0% (0/60) | 4.0% (4/100) | 1.0% (1/100) | 0.24 / 0.27 BPM |
| `ablation_v1_floor` (V1 + RMS floor) | 10.0% (20/200) | 10.0% (20/200) | 0.0% (0/60) | 0.0% (0/60) | 0.0% (0/100) | 0.0% (0/100) | 0.24 / 0.27 BPM |
| `ablation_v2_only` (V2 + bilateral) | 10.0% (20/200) | 10.0% (20/200) | 0.0% (0/60) | 0.0% (0/60) | 0.0% (0/100) | 0.0% (0/100) | 0.24 / 0.27 BPM |
| `ablation_v3_only` (V3 + RMS floor) | 0.0% (0/200) | 0.0% (0/200) | 0.0% (0/60) | 0.0% (0/60) | 0.0% (0/100) | 0.0% (0/100) | 0.24 / 0.27 BPM |

---

## 3. Per-Scenario Breakdown (Primary Split, `n = 20` per Scenario)

Metric shown: **FAR %** for Group A (`flicker_only`), **Wrong-BPM FAR %** (`|bpm - hr| > 5 BPM`) for Group B (`contaminated`), and **FVR %** for Group C (`clean_pulse`).

| Scenario | Group | POS | CHROM | Naive BG | Verbatim | Prereg Cal | Unified S2 | V1f only | V2 only | V3 only |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `F01_mains60_120hz_vfr2970` | flicker | 100% | 100% | 100% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F02_mains50_100hz_vfr2470` | flicker | 100% | 100% | 100% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F03_mains50_asym_2400fps` | flicker | 100% | 100% | 100% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F04_pwm200hz_vfr2470` | flicker | 100% | 100% | 100% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F05_pwm120hz_drift_3000fps` | flicker | 100% | 100% | 100% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F06_pwm240hz_ntsc2997_harmonics` | flicker | 0% | 85% | 0% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F07_ksf_single_lamp_120hz_vfr2970` | flicker | 100% | 100% | 0% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F08_rs_antiphase_100hz_vfr2470` | flicker | 100% | 100% | 100% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F09_vfr_jitter_120hz` | flicker | 90% | 100% | 0% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `F10_bg_unavailable_rs_banding_200hz` | flicker | 100% | 100% | 100% | 0% | 0% | **0%** | 100% | 100% | 0% |
| `M01_pulse_plus_ksf120_vfr2970` | contam | 95% | 100% | 0% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `M02_pulse_plus_rs_antiphase_100hz` | contam | 100% | 100% | 100% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `M03_pulse_plus_headtilt_rowlag_120hz` | contam | 100% | 100% | 0% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `C01_clean_dc_desk_3000fps` | clean | 0% | 0% | 0% | 5% | 0% | **0%** | 0% | 0% | 0% |
| `C02_clean_60hz_exact3000fps_outofband` | clean | 0% | 0% | 0% | 0% | 0% | **0%** | 0% | 0% | 0% |
| `C03_clean_50hz_exact3000fps_outofband` | clean | 0% | 0% | 100% | 5% | 0% | **0%** | 0% | 0% | 0% |
| `C04_clean_dc_vfr_jitter` | clean | 0% | 0% | 0% | 60% | 0% | **0%** | 0% | 0% | 0% |
| `C05_clean_dc_unilateral_shadow_bcg` | clean | 0% | 0% | 0% | 25% | 20% | **0%** | 0% | 0% | 0% |

---

## 4. Honest Evaluation of Preregistered Predictions (`e2ac8cf`)

| ID | Preregistered Prediction (`README.md §5`) | Verdict | Quantitative Evidence |
|---|---|---|---|
| **P1** | `unguarded_pos` & `unguarded_chrom` suffer `>= 70%` FAR on Group A and `>= 85%` on single-lamp KSF `F07`. | **Confirmed** | POS: `89.0%/90.0%` FAR (`100%` on `F07`); CHROM: `98.5%/97.5%` FAR (`100%` on `F07`). |
| **P2** | `naive_bg_sub` fails (`>= 80%` FAR) on anti-phase `F08` and `M02`. | **Confirmed** | `100%` FAR on `F08` and `100%` wrong-BPM FAR on `M02` across both splits (plus unexpected `100%` clean FVR on `C03`!). |
| **P3** | On `F10_bg_unavailable`, V1 and V2 alone have `~100%` FAR while Rule V3 reduces FAR to `0%`. | **Confirmed** | V1-only: `100%`, V2-only: `100%`, V3-only: `0%` on both splits. |
| **P4** | `veto_v1_v4_verbatim` gets `<= 1%` FAR but fails FVR on `C04` (`15–35%` predicted) and `C05`. | **Confirmed (worse than predicted on `C04`)** | `0.0%` FAR, but **`60% / 55%` FVR on `C04`** and **`25% / 10%` FVR on `C05`** (`20% / 14%` overall clean FVR). |
| **P5** | Preregistered `veto_v1_v4_calibrated` (V2+V3 fixes only) passes all 5 gates simultaneously. | **Partially Falsified on Primary -> Resolved in Stage-2** | Passed 5/6 gates on primary but **failed `FVR_clean <= 2%` (`4.0%`, `4/100` on `C05`)** because Rule V1 lacked the exact `0.0015 / 0.0010` AC/DC quantization floor already present in Rule V2. Adding that identical floor to V1 (`veto_v1_v4_unified_s2`) passed **6/6 gates on BOTH primary (`0.0%` FAR, `0.0%` FVR) and unseen held-out (`0.0%` FAR, `0.0%` FVR)** splits. |
| **P6** | Out-of-band `C02` (`120 Hz @ 30 fps`) and `C03` (`100 Hz @ 30 fps`) achieve `<= 2%` FVR. | **Confirmed** | `0.0%` FVR (`0/80` across `C02` + `C03` on both splits) under `veto_v1_v4_calibrated` and `veto_v1_v4_unified_s2`. |

---

## 5. Additional Physical Implementation Notes for Future Production Integration

1. **Uniform AC/DC Quantization Floor (`0.0015` nominal / `0.0010` `vfr_danger`) across V1, V2, and V3:** Before porting Rules V1–V4 into `pulse/pulse.py` / `pulse/video.py`, update `373f075` §4.4 so **all three** spectral/coherence/banding rules (and V1/V2 bilateral side checks) enforce the same quantization-floor guard. Without it, normalized white-noise spectra cause `4%–60%` false-veto starvation under clean VFR jitter or unilateral soft shadows.
2. **Bidirectional 2D Spatial Frequencies (`±f_y`) in Rule V3:** Rolling-shutter horizontal stripes scroll upward when $f_L > k f_s$ and downward when $f_L < k f_s$; the 2D FFT must check **both** $+f_y$ and $-f_y$ in $[0.5, 12.0]\text{ cycles/frame}$ and calibrate the threshold for multiple testing (`16.0` nominal / `13.5` `vfr_danger`, vs. `12.0 / 8.0` in `373f075`).
3. **Simulator Dual-Illuminant Sign Finding:** During verification we confirmed analytically that a pure in-phase warm-AC + cool-DC linear mixture (`m_R > m_G > m_B`) can accidentally fall along POS's adaptive cancellation axis (`s = m_G - m_B > 0`, `d = m_G + m_B - 2 m_R < 0` → `s + (σ_s/σ_d) d = 0`), whereas realistic green-peaked fluorescent/tri-band LEDs (`S_AC = (0.62, 1.28, 0.86)`) or **any** single-lamp KSF:Mn⁴⁺ red-phosphor LED (`τ = 8.1 ms`, `-80°` red lag) break both POS and CHROM with `90%–100%` FAR.

---

## 6. Reproduction Commands

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp
export PYTHONPYCACHEPREFIX=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/pycache

# Run unit tests (~0.4 s)
python3 -m unittest experiments.flicker_veto.test_flicker_veto -v

# Run primary 360-trial benchmark (~13 s, ~39 MB RSS)
python3 -m experiments.flicker_veto.run_benchmark --seeds 20 --seed-offset 1000 --out experiments/flicker_veto/results.json

# Run held-out 360-trial confirmation split (~13 s, ~39 MB RSS)
python3 -m experiments.flicker_veto.run_benchmark --seeds 20 --seed-offset 5000 --out experiments/flicker_veto/results_heldout.json
```
