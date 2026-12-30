# MirrXor Wearable Bench Harness — Synthetic E2E Readiness Report

- **Schema:** `mirrxor-wearable-bench-report/1`
- **Suite Status:** **`PASS`** (8/8 scenarios matched locked expectations)
- **Canonical Suite JSON SHA-256:** `8a1d013a32003a65bd975daa8d7f44f7dca7a32c5d0355239478ac83029d966f`

## Scenario Matrix

| # | Scenario ID | Expected | Observed | Check | Key Outcome |
|---:|---|---|---|---|---|
| 1 | `S01_clean_mac_apple_watch_workout` | `GO` | `GO` | **PASS** | skew=+1200ms, yield=100.0%, MAE=0.096 BPM, wrong=0 |
| 2 | `S02_clean_web_chrome_ble_strap_hrv` | `GO` | `GO` | **PASS** | source=ble_hr:polar_h10, HRV=ok (RMSSD=17.4ms, ectopic=4), yield=100.0%, MAE=0.0521 BPM |
| 3 | `S03_clock_skew_violation` | `FAIL-CLOSED` | `FAIL-CLOSED` | **PASS** | skew=+7500ms (warn_skew), pairs=0 (blocked fail-closed) |
| 4 | `S04_guided_breathing_watch_dip` | `FAIL-CLOSED` | `FAIL-CLOSED` | **PASS** | accepted=0/19, wrong_accepts=0 (0.0%), reasons={'camera_abstain': 18, 'camera_tight_2p5_reject': 1} |
| 5 | `S05_overcompressed_crf28_capture` | `FAIL-CLOSED` | `FAIL-CLOSED` | **PASS** | bppf=0.009042, exit=2, rejections=['crf_hard_reject', 'heavy_compression'], pairs=0 |
| 6 | `S06_dual_ref_watch_vs_ble_strap` | `GO` | `GO` | **PASS** | watch MAE=0.0647, ble MAE=0.1012, overlap=19, cross_MAE=0.1112 BPM |
| 7 | `S07_uncalibrated_dark_skin_missing_ref_cohort` | `FAIL-CLOSED` | `FAIL-CLOSED` | **PASS** | people_not_scored=10, no_ref_win=40, without_cal=10, pii_leaked=False |
| 8 | `S08_malformed_shortcut_and_ble_packets` | `FAIL-CLOSED` | `FAIL-CLOSED` | **PASS** | shortcut_errs=['ERR_SHORTCUT_OUT_OF_ORDER', 'ERR_SHORTCUT_ROW_INVALID'], ble_errs=['ERR_ODD_RR_BYTES', 'ERR_OUT_OF_ORDER_TIMESTAMP', 'ERR_TRUNCATED_HR16'], pairs=0 |

---

# Device Bench Readiness Report — `S01_clean_mac_apple_watch_workout`

- **Overall Verdict:** **`GO`**
- **Platform:** `mac_native`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Clean Mac MRXR capture + Apple Watch Workout (steady 72 BPM, lag 7.0 s, clock skew +1.2 s)

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `pass` | 1 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `pass` | `mrxr_v1` · n/a (`pass`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `pass` | 19 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `skipped` | single-session mode |

## Stage 1 — Source Validation & Clock-Skew Details

### `watch_shortcut` (`ref_source=apple_watch_workout`)
- Status: `ok` · Clock Skew: `+1200 ms` (`ok`) · HR Samples: `24`
- Apple Watch Shortcut verified: 24 HR sample(s), phone clock skew +1200 ms (ok).

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

| Source | `ref_source` | `tau_hat` | Accepted / Total | Yield | MAE (BPM) | Bias (BPM) | Wrong (`>2 BPM`) |
|---|---|---:|---:|---:|---:|---:|---:|
| `watch_shortcut` | `apple_watch_workout` | 7.0 s | 19/19 | 100.0% | 0.10 | +0.07 | 0 (0.00%) |

---

# Device Bench Readiness Report — `S02_clean_web_chrome_ble_strap_hrv`

- **Overall Verdict:** **`GO`**
- **Platform:** `web_chrome`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Clean Web Chrome capture + BLE 0x180D Polar H10 chest strap (resting HRV + 2 ectopic beats rejected)

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `pass` | 1 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `pass` | `h264` · 0.21701 bppf (`pass`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `pass` | 19 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `skipped` | single-session mode |

## Stage 1 — Source Validation & Clock-Skew Details

### `ble_hr` (`ref_source=ble_chest_strap`)
- Status: `ok` · Normalized Source: `ble_hr:polar_h10` · Packets: `120` (gated: `0`)
- BLE RR-HRV (`rr_hrv_engine.mjs`): status=`ok`, RMSSD=`17.42 ms`, SDNN=`15.52 ms`, artifacts=`4` (`3.0%`, ectopic=`4`)
- BLE 0x180D (ble_hr:polar_h10) verified: 120/120 valid HR packets; HRV ok (RMSSD=17.4 ms, SDNN=15.5 ms, artifacts=4 [3.0%]).

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

| Source | `ref_source` | `tau_hat` | Accepted / Total | Yield | MAE (BPM) | Bias (BPM) | Wrong (`>2 BPM`) |
|---|---|---:|---:|---:|---:|---:|---:|
| `ble_hr` | `ble_chest_strap` | 0.0 s | 19/19 | 100.0% | 0.05 | +0.01 | 0 (0.00%) |

---

# Device Bench Readiness Report — `S03_clock_skew_violation`

- **Overall Verdict:** **`FAIL-CLOSED`**
- **Platform:** `mac_native`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Phone clock skewed +7.5 s (> 5 s gate) -> fail-closed with zero bogus pairs
- **Blocking Reasons:** `watch_clock_skew_exceeded`

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `fail_closed` | 1 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `pass` | `mrxr_v1` · n/a (`pass`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `blocked_by_preflight` | 0 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `skipped` | single-session mode |

## Stage 1 — Source Validation & Clock-Skew Details

### `watch_shortcut` (`ref_source=apple_watch_workout`)
- Status: `fail_closed` · Clock Skew: `+7500 ms` (`warn_skew`) · HR Samples: `24`
- Clock-skew gate failed (+7500 ms vs +/-5000 ms limit): Phone clock is about 7.5 s behind; turn on Set Automatically before comparing.
- Phone clock skew 7500 ms exceeds +/-5000 ms gate. Phone clock is about 7.5 s behind; turn on Set Automatically before comparing.

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

- Lag-v3 pairing halted fail-closed by Stage 1/2 gate; 0 paired windows emitted.

## Plain-English Remediation Steps

- Enable Settings -> General -> Date & Time -> Set Automatically on iPhone and re-run MirrXor Watch Sync.

---

# Device Bench Readiness Report — `S04_guided_breathing_watch_dip`

- **Overall Verdict:** **`FAIL-CLOSED`**
- **Platform:** `mac_native`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Guided breathing dip (+/-8.5 BPM, 12 s period) during Watch workout -> Lag-v3 3-segment gate blocks with 0% wrong accepts
- **Blocking Reasons:** `lag_v3_no_steady_pairs`

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `pass` | 1 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `pass` | `mrxr_v1` · n/a (`pass`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `fail_closed` | 0 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `skipped` | single-session mode |

## Stage 1 — Source Validation & Clock-Skew Details

### `watch_shortcut` (`ref_source=apple_watch_workout`)
- Status: `ok` · Clock Skew: `+800 ms` (`ok`) · HR Samples: `24`
- Apple Watch Shortcut verified: 24 HR sample(s), phone clock skew +800 ms (ok).

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

| Source | `ref_source` | `tau_hat` | Accepted / Total | Yield | MAE (BPM) | Bias (BPM) | Wrong (`>2 BPM`) |
|---|---|---:|---:|---:|---:|---:|---:|
| `watch_shortcut` | `apple_watch_workout` | 7.0 s | 0/19 | 0.0% | n/a | n/a | 0 (0.00%) |

## Plain-English Remediation Steps

- Zero steady camera+wearable windows passed Lag-v3 3-segment & reference guards (e.g., guided breathing or motion transient). Repeat steady resting capture.

---

# Device Bench Readiness Report — `S05_overcompressed_crf28_capture`

- **Overall Verdict:** **`FAIL-CLOSED`**
- **Platform:** `web_chrome`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Over-compressed H.264 CRF 28 & 0.009 bppf (< 0.015 bppf floor) -> bench compression-check blocks fail-closed
- **Blocking Reasons:** `compression_preflight_rejected`

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `pass` | 1 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `fail_closed` | `h264` · 0.00904 bppf (`reject`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `blocked_by_preflight` | 0 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `skipped` | single-session mode |

## Stage 1 — Source Validation & Clock-Skew Details

### `watch_shortcut` (`ref_source=apple_watch_workout`)
- Status: `ok` · Clock Skew: `+600 ms` (`ok`) · HR Samples: `24`
- Apple Watch Shortcut verified: 24 HR sample(s), phone clock skew +600 ms (ok).

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

- Lag-v3 pairing halted fail-closed by Stage 1/2 gate; 0 paired windows emitted.

## Plain-English Remediation Steps

- Record at lossless MRXR / ProRes or H.264 >= 0.08 bppf (CRF <= 22, >= 24 fps) before pairing.

---

# Device Bench Readiness Report — `S06_dual_ref_watch_vs_ble_strap`

- **Overall Verdict:** **`GO`**
- **Platform:** `mac_native`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Simultaneous Apple Watch Workout (tau=7.5 s) + BLE 0x180D Polar H10 chest strap (tau=0 s) with strict ref_source provenance separation

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `pass` | 2 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `pass` | `mrxr_v1` · n/a (`pass`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `pass` | 38 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `skipped` | single-session mode |

## Stage 1 — Source Validation & Clock-Skew Details

### `ble_hr` (`ref_source=ble_chest_strap`)
- Status: `ok` · Normalized Source: `ble_hr:polar_h10` · Packets: `120` (gated: `0`)
- BLE RR-HRV (`rr_hrv_engine.mjs`): status=`ok`, RMSSD=`15.78 ms`, SDNN=`14.31 ms`, artifacts=`0` (`0.0%`, ectopic=`0`)
- BLE 0x180D (ble_hr:polar_h10) verified: 120/120 valid HR packets; HRV ok (RMSSD=15.8 ms, SDNN=14.3 ms, artifacts=0 [0.0%]).

### `watch_shortcut` (`ref_source=apple_watch_workout`)
- Status: `ok` · Clock Skew: `+500 ms` (`ok`) · HR Samples: `24`
- Apple Watch Shortcut verified: 24 HR sample(s), phone clock skew +500 ms (ok).

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

| Source | `ref_source` | `tau_hat` | Accepted / Total | Yield | MAE (BPM) | Bias (BPM) | Wrong (`>2 BPM`) |
|---|---|---:|---:|---:|---:|---:|---:|
| `ble_hr` | `ble_chest_strap` | 0.0 s | 19/19 | 100.0% | 0.10 | -0.02 | 0 (0.00%) |
| `watch_shortcut` | `apple_watch_workout` | 7.0 s | 19/19 | 100.0% | 0.06 | +0.01 | 0 (0.00%) |

### Cross-Device Provenance Comparison (Apple Watch vs BLE Chest Strap)

- Provenance Strictly Separated: `True`
- Overlap Accepted Windows: `19`
- Mean Signed Delta (Watch − BLE): `-0.024 BPM`
- Cross-Device MAE: `0.111 BPM`
- Max Absolute Delta: `0.293 BPM`

---

# Device Bench Readiness Report — `S07_uncalibrated_dark_skin_missing_ref_cohort`

- **Overall Verdict:** **`FAIL-CLOSED`**
- **Platform:** `mac_native`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Multi-participant cohort with 10 uncalibrated dark-skin (V-VI) people & missing moving references -> e36c690 R1-R3 guards fire cleanly
- **Blocking Reasons:** `bench_cohort_gates_failed`

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `pass` | 0 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `pass` | `mrxr_v1` · n/a (`pass`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `skipped` | 0 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `fail_closed` | unscored=10, no_ref_win=40, uncal=10 |

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

- Lag-v3 pairing skipped (no camera+wearable stream pair declared).

## Stage 4 — Unified `bench` Cohort Gates (`change-gates` + `fairness-gates`)

- `e36c690` R1–R3 Guard Triggered: `True`
- Max `people_not_scored` (`change-gates`): `10`
- `test_windows_without_reference` (`change-gates`): `40`
- Max `people_without_calibration` (`fairness-gates`): `10`

- bench validate passed (240 records valid).
- bench change-gates surfaced release blockers: max people_not_scored=10, test_windows_without_reference=40, any_arm_failed=True.
- bench fairness-gates surfaced release blockers: max people_without_calibration=10, any_arm_failed=True.

## Plain-English Remediation Steps

- Resolve unified bench change-gates / fairness-gates blockers (check people_not_scored, test_windows_without_reference, and people_without_calibration).

---

# Device Bench Readiness Report — `S08_malformed_shortcut_and_ble_packets`

- **Overall Verdict:** **`FAIL-CLOSED`**
- **Platform:** `web_chrome`
- **Schema:** `mirrxor-wearable-bench-report/1`
- **Scenario:** Truncated/odd-RR/out-of-order BLE 0x2A37 packets + reversed/invalid-BPM Watch Shortcut -> fail-closed with plain-English diagnostics
- **Blocking Reasons:** `watch_shortcut_invalid`, `ble_packet_stream_invalid`

## Stage Summary

| Stage | Gate | Status | Key Metric |
|---|---|---|---|
| 1 | Clock-Skew (`<= 5 s`) & Packet Integrity | `fail_closed` | 2 source(s) checked |
| 2 | Compression Preflight (`bench compression-check`) | `pass` | `h264` · 0.21701 bppf (`pass`) |
| 3 | `ref_source`-Aware Lag-Alignment v3 | `blocked_by_preflight` | 0 accepted pair(s) |
| 4 | Unified `bench` (`change-gates` + `fairness-gates`) | `skipped` | single-session mode |

## Stage 1 — Source Validation & Clock-Skew Details

### `ble_hr` (`ref_source=ble_chest_strap`)
- Status: `fail_closed` · Normalized Source: `ble_hr:polar_h10` · Packets: `4` (gated: `0`)
- [ERR_TRUNCATED_HR16] Packet 1: 16-bit HR flag set but packet has only 2 bytes
- [ERR_ODD_RR_BYTES] Packet 2: RR-Interval payload has odd byte count (3)
- [ERR_OUT_OF_ORDER_TIMESTAMP] Packet 3 endMs (1767040001500) precedes previous packet (1767040003000)

### `watch_shortcut` (`ref_source=apple_watch_workout`)
- Status: `fail_closed` · Clock Skew: `+500 ms` (`ok`) · HR Samples: `2`
- Row 2: Heart rate sample out of plausible Shortcut range [25, 250] BPM or invalid unit (got 320.0)
- Sample 1 end timestamp (1767040008000 ms) precedes previous sample (1767040015000 ms)

## Stage 3 — Lag-Alignment v3 Pairing Breakdown

- Lag-v3 pairing halted fail-closed by Stage 1/2 gate; 0 paired windows emitted.

## Plain-English Remediation Steps

- Re-export Apple Watch Shortcut payload; fix malformed timestamps, ordering, or out-of-range BPM rows.
- Check BLE 0x180D strap connection and packet framing; truncated or out-of-order 0x2A37 frames were rejected fail-closed.

---
