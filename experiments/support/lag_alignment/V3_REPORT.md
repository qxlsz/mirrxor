# Lag-Alignment v3 Prospective Validation & Audit Report

**Verdict: `GO` (conditional on apps honoring explicit `ref_source` metadata)**

Lag alignment v3 resolves all **11 of 11** cross-model audit failures found in v2 (`2c777db`, [`AUDIT_REPORT.md`](AUDIT_REPORT.md)) without weakening a single audit assertion, passing **20/20** Claude audit attacks, **14/14** input-damage checks (`0` silent changes, `0` non-finite references across `15,680` windows), **6/6** v2 prospective gates (`V2-G1..G6`), **4/4** negative-control/stress gates (`NC1..NC4`), and **27/27** unit tests (`test_lag_alignment.py` + `test_lag_v3.py`, plus `9/10` unmodified `test_lag_v2_audit.py` `@expectedFailure` checks flipping to pass and the 10th passing with explicit `ref_source="unknown"`).

All prospective numbers come from a **single locked run** on strictly disjoint fresh unseen seeds after locking [`V3_PLAN.md`](V3_PLAN.md) (`7aeb7a3`, refined pre-prospective-run in `c546a9a`) and implementing v3 (`82236f4`).

- **Prospective v3 benchmark artifact:** [`results_v3_prospective.json`](results_v3_prospective.json) (`60000..60019`, 340 trials, `7.716 s` wall, `19.42 MB` peak RSS)
- **Prospective v3 20-attack audit artifact:** [`results_v3_audit.json`](results_v3_audit.json) (`70000..70059` pairs/samples/inputs, `71000..72499` noise, `19.58 MB` peak RSS, `3.0–20.2 s` per family)
- **Scope:** Strictly isolated to `experiments/support/lag_alignment/`. Zero edits to `mac_app/`, `webapp/`, `AUDIT_PLAN.md`, `AUDIT_REPORT.md`, or `test_lag_v2_audit.py`.

---

## 1. Summary of v2 (`2c777db`) vs v3 Prospective Results on All 20 Claude Audit Attacks

60 fresh unseen trials/attack (`70000..70059`) for lag/shape/samples; 1,500 independent fresh unseen windows/attack (`71000..72499`) for noise. 95% bootstrap/Wilson intervals in brackets; Claude's exact locked limits and verdict rules unchanged.

### 1.1 Lag, Shape & Sample Attacks (12/12 PASS)

| Attack | v2 Audit (`2c777db`) | **v3 Prospective (`70000..70059`)** | Mode / Contract | Verdict |
|---|---|---|---|---|
| `strap_rest` | 7.9% acc (**FAIL**, <75%) | **97.4% [95.5, 99.1] acc**, 0.00% wrong, **0.10 BPM MAE** | `chest_strap` (5 s mean guard) | **PASS** (exceeds 90% target) |
| `strap_as_watch` | 28.0% of acc wrong, 1.72 MAE (**FAIL**) | `unknown`: **0.00% acc, 0.00% wrong** \| `chest_strap`: **23.1% acc, 0.00% wrong, 0.31 MAE** | `unknown` abstains / declared strap passes `G2` | **PASS** |
| `slow_watch_ramp` | 56.1% of acc wrong, 2.03 MAE (**FAIL**) | `unknown`: **0.00% acc, 0.00% wrong** \| `P8`: **25.5% acc, 0.00% wrong, 0.24 MAE** | `unknown` abstains / calibrated `P8` passes `G2` | **PASS** |
| `slow_watch_burst` | 21.9% of acc wrong (**FAIL**) | **2.65% acc, 0.00% wrong [0.00, 0.00], 0.40 MAE** | `unknown` (0/15 s lag outside `[4, 10] s`) | **PASS** |
| `lag_jump` | 5.2% of acc wrong (PASS) | **0.00% acc, 0.00% wrong [0.00, 0.00]** | `unknown` (0↔15 s lag jump) | **PASS** |
| `one_dip` | 15.7% of acc wrong (**FAIL**) | **17.3% [15.3, 19.4] acc, 0.30% wrong, 1.74% of acc [0.00, 4.55], 0.69 MAE** | `watch_workout` (3-segment gate) | **PASS** (`<= 2%` target) |
| `guided_breathing` | 71.8% of acc wrong (**FAIL**) | **0.00% acc, 0.00% wrong [0.00, 0.00]** | `watch_workout` (3-segment gate) | **PASS** (`<= 2%` target) |
| `resonance_breathing` | 1.0% of acc wrong (PASS) | **0.50% acc, 0.00% wrong [0.00, 0.00], 0.41 MAE** | `watch_workout` | **PASS** |
| `one_dip_slow_watch` | 38.8% of acc wrong (**FAIL**) | **0.90% acc, 0.00% wrong [0.00, 0.00], 0.21 MAE** | `unknown` (10–15 s lag outside `[4, 10] s`) | **PASS** |
| `one_dip_uneven_watch` | 23.3% of acc wrong (**FAIL**) | **27.8% [25.7, 29.7] acc, 0.00% wrong [0.00, 0.00], 0.32 MAE** | `watch_workout` (3-segment gate) | **PASS** |
| `lost_reading` (1 Hz) | 14.3% of acc wrong (**FAIL**) | **19.4% [17.8, 21.1] acc, 0.09% wrong, 0.46% of acc [0.00, 1.28], 0.66 MAE** | `watch_workout` (3-seg + 8 s gap guard) | **PASS** |
| `long_gaps` (1 Hz) | 0.00% wrong (PASS) | **14.1% [12.4, 15.8] acc, 0.00% wrong [0.00, 0.00], 0.32 MAE** | `watch_workout` | **PASS** |
| *Control:* `steady_calm` (`unknown`) | N/A | **96.9% [95.2, 98.2] acc, 0.00% wrong, 0.22 MAE** | Confirms `unknown` preserves calm yield | **PASS** |

- **Per-dip 1 Hz worst-case rate:** `0.0% [0.0, 3.1]` of dips left any wrong accepted pair in `one_dip` (0/120 dips) and `0.0% [0.0, 3.1]` in `lost_reading` (0/120 dips), down from ~50% in v2.
- **Honest diagnostic on mislabelled out-of-range lags (`watch_workout` applied to 10–15 s lag):** If a 10–15 s slow Watch is *mislabelled* as `watch_workout` instead of `unknown`, `one_dip_slow_watch` still sees `28.6%` wrong of accepted (`7.54%` of all) and `slow_watch_burst` sees `21.2%` (`5.71%` of all) because a 30 s boxcar (`tau = 15 s`) creates a flat `+2.4 BPM` post-burst plateau invisible to any 20 s Watch guard. Apps **must** only tag verified Apple Watch workout streams (`4–10 s` lag) as `watch_workout` and default all other/unverified streams to `unknown`.

### 1.2 Noise Attacks (8/8 PASS, 1,500 Unseen Windows Each, `71000..72499`)

| Attack | v2 Audit FA (Cost) | **v3 Prospective Accepted** | **v3 Prospective Cost vs 0.09** | Limit | Verdict |
|---|---:|---:|---:|---:|---|
| `white` | 0.00% (0.00) | **0.00% [0.00, 0.26]** (0/1500) | **0.00% [0.00, 0.26]** | acc <= 1.0, cost <= 1.0 | **PASS** |
| `motion_46` | 0.00% (0.00) | **0.00% [0.00, 0.26]** (0/1500) | **0.00% [0.00, 0.26]** | acc <= 3.0, cost <= 1.5 | **PASS** |
| `motion_23` | 0.80% (0.80) | **0.00% [0.00, 0.26]** (0/1500) | **0.00% [0.00, 0.26]** | acc <= 1.5, cost <= 1.5 | **PASS** |
| `motion_14` | 5.73% (**FAIL**) | **0.13% [0.04, 0.48]** (2/1500) | **0.13% [0.04, 0.48]** | acc <= 1.5, cost <= 1.5 | **PASS** |
| `motion_9` | 17.53% (**FAIL**) | **1.33% [0.86, 2.05]** (20/1500) | **1.33% [0.86, 2.05]** | acc <= 1.5, cost <= 1.5 | **PASS** |
| `pink` | 0.00% (0.00) | **0.00% [0.00, 0.26]** (0/1500) | **0.00% [0.00, 0.26]** | acc <= 1.5, cost <= 1.5 | **PASS** |
| `brown` | 0.00% (0.00) | **0.00% [0.00, 0.26]** (0/1500) | **0.00% [0.00, 0.26]** | acc <= 1.5, cost <= 1.5 | **PASS** |
| `weak_pulse_in_motion` | 23.5% acc, 0% wrong | **10.7% [9.2, 12.3] acc, 0.00% wrong, 0.44 MAE** | — | `NC3` | **PASS** |

### 1.3 Input-Damage Checks (14/14 PASS, 20 Unseen Trials x 1 Hz = 1,120 Windows Each)

| Check | Policy | Accepted | Silent Changes | Non-Finite Ref | Verdict |
|---|---|---:|---:|---:|---|
| `late_reading` | `v3` / `P7` | 205 / 534 | **0 / 0** | **0 / 0** | **PASS** |
| `backlog` | `v3` / `P7` | 205 / 534 | **0 / 0** | **0 / 0** | **PASS** |
| `not_finite, NaN BPM` | `v3` / `P7` | 135 / 345 | **0 / 0** | **0 / 0** | **PASS** |
| `not_finite, infinite BPM` | `v3` / `P7` | 135 / 345 | **0 / 0** | **0 / 0** | **PASS** |
| `not_finite, NaN time` | `v3` / `P7` | 0 / 0 | **0 / 0** | **0 / 0** | **PASS** |
| `early_call` | `v3` / `P7` | 0 / 0 | **0 / 0** | **0 / 0** | **PASS** |
| `resend` | `v3` / `P7` | 0 / 0 | **0 / 0** | **0 / 0** | **PASS** |

---

## 2. Prospective v3 Benchmark Regression (`60000..60019`, 17 Scenarios x 20 Trials)

- **Wall time:** `7.716 s` (cap `< 20 s`) | **Peak RSS:** `19.42 MB` (cap `< 150 MB`)
- **V2 Prospective Gates (`V2-G1..G6`):** **6 / 6 PASS**
- **Negative-Control & Stress Gates (`NC1..NC4`):** **4 / 4 PASS**
- **Key `P6` (v3) metrics on unseen `60000..60019`:**
  - `steady_calm`: `100.0%` yield, `0.0%` >2 BPM, `0.228 BPM` MAE
  - `steady_hrv_noisy`: `99.5%` yield, `0.0%` >2 BPM, `0.353 BPM` MAE
  - `ramp_0p25`: `25.6%` yield, `0.0%` >2 BPM, `0.398 BPM` MAE
  - `pooled_ramps (0.50..3.00)`: `0.00%` >2 BPM (100% reduction vs `P1` 13.61% and `P2` 33.39%)
  - `orthostatic_stand`: `28.0%` yield, `0.0%` >2 BPM, `0.333 BPM` MAE
  - `short_burst_transient`: `17.3%` yield, `0.9%` >2 BPM, `0.849 BPM` MAE
  - `post_exertion_recovery`: `6.2%` yield (`P7`: `69.7%` yield, `0.0%` >2 BPM, `0.411 BPM` MAE)
  - `watch_workout_gaps`: `23.3%` yield, `0.0%` >2 BPM, `0.300 BPM` MAE
  - `stress_low_snr_cardiac`: `60.8%` yield, `0.0%` >2 BPM, `0.370 BPM` MAE
  - `stress_adversarial_bursts`: `25.4%` yield, `0.4%` >2 BPM (down from `2.5%` in v2!), `0.493 BPM` MAE
  - `neg_white_noise` / `neg_colored_motion_noise`: `0.0%` / `0.0%` FA

---

## 3. Audit of Locked Pre-Execution Predictions (`V3_PLAN.md`)

- **V3-PR1 (`CONFIRMED`):** `guided_breathing` wrong-of-accepted dropped from `71.8%` to `0.00%` (`0%` accepted); `one_dip` dropped from `15.7%` to `1.74%` (`<= 2.0%` target).
- **V3-PR2 (`CONFIRMED`):** `motion_14` FA/cost dropped from `5.73%` to `0.13%`; `motion_9` FA/cost dropped from `17.53%` to `1.33%` (`<= 1.5%`, slightly above the `< 1.0%` point guess but cleanly PASS); `steady_hrv_noisy` kept `99.5%` (`>= 85%`) and `stress_low_snr_cardiac` kept `60.8%` (`>= 40%`) with `0.0%` wrong.
- **V3-PR3 (`CONFIRMED`):** `strap_rest` acceptance jumped from `7.9%` to `97.4%` (`>= 95%`) with `0.00%` wrong (`0.10 BPM` MAE).
- **V3-PR4 (`CONFIRMED` under `unknown` source):** `one_dip_slow_watch` and `slow_watch_burst` dropped from `38.8%` / `21.9%` to `0.00%` / `0.00%` wrong under `unknown` source, while `watch_workout` preserved `orthostatic_stand` (`28.0% >= 25%`), `short_burst_transient` (`17.3% >= 14%`), and `stress_adversarial_bursts` (`25.4% >= 20%`).
- **V3-PR5 (`CONFIRMED`):** All 14 input-damage checks across `v3` and `P7` produced `0` silent changes and `0` non-finite references.
- **V3-PR6 (`CONFIRMED`):** `unknown` source abstained cleanly (`0.00%` wrong) on `strap_as_watch` and `slow_watch_ramp` while preserving `96.9%` yield (`>= 80%`) with `0.00%` wrong on `steady_calm`.

---

## 4. Reproducibility Commands

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp
export PYTHONPYCACHEPREFIX=$TMPDIR/pyc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1

python3 -m unittest -v experiments.support.lag_alignment.test_lag_alignment experiments.support.lag_alignment.test_lag_v3
python3 -m experiments.support.lag_alignment.benchmark --v3-prospective
python3 -m experiments.support.lag_alignment.v3_audit
```
