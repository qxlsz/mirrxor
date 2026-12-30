# Wearable Bench Harness — Verification Results

> **Verdict:** **`GO`** (6 / 6 locked verification gates passed)
> **Preregistration Lock Commit:** `23ab474` (`experiments/wearable_bench_harness/README.md`)
> **Base Commit:** `462a672` (`origin/main`) · **Branch:** `qxlsz/sprint-wearable-bench-harness`
> **Generated Sample Report:** [`SAMPLE_BENCH_REPORT.md`](SAMPLE_BENCH_REPORT.md)

---

## 1. Locked Verification Gates Summary

| Gate ID | Requirement | Measured Result | Verdict |
|---|---|---|---|
| **G-E2E** | 100% pass across all 8 synthetic E2E scenarios (`S01`–`S08`) | **8 / 8 (100%) PASS** | **PASS** |
| **G-DET** | Byte-identical canonical JSON across 2 sequential runs | **BYTE-IDENTICAL** (`report_sha256 = 8a1d013a32003a65bd975daa8d7f44f7dca7a32c5d0355239478ac83029d966f`; full JSON file SHA-256 `7c1d3ac7c176646a15fbc6a50d61aca93209f53c54f816f99c058547757ec5ed`) | **PASS** |
| **G-UNIT** | `>= 12` unit & integration tests, 100% pass | **16 / 16 (100%) PASS** (`14.17 s` wall, `47.78 MiB` peak RSS) | **PASS** |
| **G-PERF** | `< 15.0 s` wall time & `< 180 MB` peak RSS (single-threaded `/usr/bin/time -l`) | Single 8-scenario E2E suite: **`3.57 s` wall**, **`47.66 MiB` (`49,971,200 B`) peak RSS**; 2-run determinism suite: **`6.35 s` wall**, **`47.73 MiB` (`50,053,120 B`) peak RSS** | **PASS** |
| **G-SCOPE** | Zero edits outside `experiments/wearable_bench_harness/`, external `$TMPDIR` deleted on exit | **0 files modified outside `experiments/wearable_bench_harness/`**; read-only invocation of `bench/` (`-B`) and `webapp/public/{ble_hr_parser,rr_hrv_engine}.mjs`; `$TMPDIR` removed cleanly | **PASS** |
| **G-GIT** | Author and Committer both `qxlsz <qxlsz@users.noreply.github.com>` | Verified via `git log` on every commit on branch | **PASS** |

---

## 2. End-to-End Synthetic Scenario Matrix (8 / 8 PASS)

| # | Scenario ID | Expected | Observed | Key Verified Metrics |
|---:|---|---|---|---|
| 1 | `S01_clean_mac_apple_watch_workout` | `GO` | `GO` | Clock skew `+1200 ms` (`ok`), `mrxr_v1` `pass`, `apple_watch_workout` (`tau=7.0 s`): `19/19` (`100.0%`) yield, `0.096 BPM` MAE, `0` wrong accepts |
| 2 | `S02_clean_web_chrome_ble_strap_hrv` | `GO` | `GO` | Node bridge decoded `120/120` `0x2A37` packets (`ble_hr:polar_h10`), `rr_hrv_engine.mjs` `status=ok` (`RMSSD=17.42 ms`, `SDNN=15.52 ms`, `4` ectopic/compensatory artifacts rejected = `3.0%`), `ble_chest_strap` 5 s grouped Lag-v3: `19/19` (`100.0%`) yield, `0.052 BPM` MAE, `0` wrong accepts |
| 3 | `S03_clock_skew_violation` | `FAIL-CLOSED` | `FAIL-CLOSED` | Phone clock skewed `+7500 ms` (`warn_skew > 5000 ms`), Stage 1 halted pairing, `0` paired windows emitted, plain-English `Set Automatically` remediation emitted |
| 4 | `S04_guided_breathing_watch_dip` | `FAIL-CLOSED` | `FAIL-CLOSED` | Guided breathing `±8.5 BPM` (12 s period) blocked `19/19` windows (`camera_abstain`: 18, `camera_tight_2p5_reject`: 1), **`0` wrong accepts (`0.0%`)** |
| 5 | `S05_overcompressed_crf28_capture` | `FAIL-CLOSED` | `FAIL-CLOSED` | `python3 -B -m bench compression-check --strict` exited `2` (`0.009042 bppf < 0.015`, `rejections=['crf_hard_reject', 'heavy_compression']`), `0` paired windows emitted |
| 6 | `S06_dual_ref_watch_vs_ble_strap` | `GO` | `GO` | Strict `ref_source` provenance separation (`apple_watch_workout` MAE `0.065 BPM`, `ble_chest_strap` MAE `0.101 BPM`, `0` wrong accepts each), `19` overlap windows, cross-device MAE `0.111 BPM` |
| 7 | `S07_uncalibrated_dark_skin_missing_ref_cohort` | `FAIL-CLOSED` | `FAIL-CLOSED` | `bench validate` passed (`240` records); `change-gates` surfaced `people_not_scored=10` & `test_windows_without_reference=40`; `fairness-gates` surfaced `people_without_calibration=10` for `arm@60s`; zero PII (`SUBJ0*`) echoed |
| 8 | `S08_malformed_shortcut_and_ble_packets` | `FAIL-CLOSED` | `FAIL-CLOSED` | Shortcut flagged `ERR_SHORTCUT_OUT_OF_ORDER` & `ERR_SHORTCUT_ROW_INVALID`; Node BLE bridge flagged `ERR_TRUNCATED_HR16`, `ERR_ODD_RR_BYTES`, & `ERR_OUT_OF_ORDER_TIMESTAMP`; `0` paired windows emitted |

---

## 3. Single-Threaded Resource Measurements (`/usr/bin/time -l`)

Environment locked to `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1` with external `$TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/wearable-bench-harness`:

| Command | Real Wall Time | User + Sys CPU | Peak RSS (macOS `ru_maxrss`) | Peak Memory Footprint |
|---|---:|---:|---:|---:|
| Unit + integration suite (`16` tests) | `14.17 s` | `9.51 s` | `47.78 MiB` (`50,102,272 B`) | `22.00 MiB` |
| E2E 8-scenario suite (1 run) | `3.57 s` | `2.64 s` | `47.66 MiB` (`49,971,200 B`) | `20.38 MiB` |
| E2E 8-scenario suite (`--determinism-check`, 2 sequential runs) | `6.35 s` | `5.13 s` | `47.73 MiB` (`50,053,120 B`) | `20.53 MiB` |

---

## 4. Reproducibility Commands

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/wearable-bench-harness
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
export PIP_CACHE_DIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/pip
export PYTHONPYCACHEPREFIX="$TMPDIR/pyc"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$TMPDIR"

# 1. Run 16 unit & integration tests
/usr/bin/time -l python3 -B -m unittest -v experiments.wearable_bench_harness.test_harness

# 2. Run all 8 synthetic E2E scenarios twice sequentially (determinism verification)
/usr/bin/time -l python3 -B -m experiments.wearable_bench_harness run-suite \
  --determinism-check \
  --out-md experiments/wearable_bench_harness/SAMPLE_BENCH_REPORT.md \
  --out-json "$TMPDIR/suite_det.json"

# 3. Clean up temporary directory completely
rm -rf "$TMPDIR"
```
