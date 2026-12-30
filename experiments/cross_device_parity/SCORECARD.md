# MirrXor Cross-Device Reproducibility & Parity Scorecard

- **Base commit:** `19f8449` (`origin/main`)
- **Deterministic `scorecard.json` SHA-256:** `cff33d5a50a6e4773e3935f7da95ea973bb0c2c2720bad020dbf254bbd485e21`
- **Canonical fixture vectors:** `280` (`348` total policy/vector evaluations; preregistered floor `>= 250`)
- **Decision agreement (C1):** `4988/4988` (`100.0000%`) — **PASS**
- **Max scalar abs diff (C2):** `6.426e-08` (limit `<= 1.000e-06`, worst: `S2_flicker_veto:S2_F07_ksf_single_lamp_120hz_vfr2970_s1012.rs_band_snr_at_bpm`, NaN drift: `0`) — **PASS**
- **Single-threaded resource budget (C4):** total wall `6.431 s` (Python `5.390 s`, Node ESM `0.723 s`, limit `< 20.0 s`), peak RSS `131.66 MB` (Python `69.62 MB`, Node `131.66 MB`, limit `< 180.0 MB`) — **PASS**

## Per-Subsystem Parity Matrix

| Subsystem | Pinned Commit(s) | Vectors | Evals | Decision Checks | Agreement | Scalar Checks | Max Abs Diff | NaN Drift | Status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **S1_compression_guard** (0.015 bppf Compression & Capture Guard) | `057334f` | 54 | 54 | 535/535 | 100.00% | 192 | `0.000e+00` | 0 | **PASS** |
| **S2_flicker_veto** (Stage-2 LED PWM Flicker Veto (V1-V4)) | `923f375`, `04c2803` | 46 | 46 | 276/276 | 100.00% | 414 | `6.426e-08` | 0 | **PASS** |
| **S3_screen_glow_gate** (Fairness-Calibrated Screen-Glow & Low-CRI Gate (CG1-CG6)) | `48cfdd6` | 68 | 136 | 1886/1886 | 100.00% | 2745 | `3.635e-08` | 0 | **PASS** |
| **S4_detect_awb_step** (detectAwbStep Parity Guard (awb_coherent_v2_dual)) | `19f8449`, `48cfdd6`, `cc08cc9` | 52 | 52 | 1184/1184 | 100.00% | 2214 | `2.824e-13` | 0 | **PASS** |
| **S5_ble_rr_hrv_correlation** (Web Bluetooth 0x180D HR, RR-HRV & Correlation Engine) | `19f8449` | 60 | 60 | 1107/1107 | 100.00% | 286 | `0.000e+00` | 0 | **PASS** |

## Staged Git Provenance (Read-Only `git show <sha>:<path>`)

| Artifact | Commit | Bytes | SHA-256 (first 16 hex) |
| --- | --- | ---: | --- |
| `bench/compression_guard.py` | `057334f` | 48703 | `8c1623a2956c0b37` |
| `bench/fixtures/compression_guard_vectors.json` | `057334f` | 16881 | `b06da5c9ad22a49a` |
| `webapp/public/compression_guard.mjs` | `057334f` | 44582 | `7d4c9ac359e5b3a6` |
| `webapp/public/flicker_veto.mjs` | `04c2803` | 46294 | `38679bae35275fb1` |
| `experiments/flicker_veto/dsp.py` | `923f375` | 28584 | `5855d44ecb92e568` |
| `experiments/flicker_veto/simulator.py` | `923f375` | 25138 | `9772d8059cb79419` |
| `experiments/flicker_veto/veto.py` | `923f375` | 23594 | `ee137f1fecead57c` |
| `experiments/screen_glow_gate/cg_gate.mjs` | `48cfdd6` | 15993 | `b78c0ce74d4b6dfb` |
| `experiments/screen_glow_gate/dsp.py` | `48cfdd6` | 22867 | `770e77baa91ef121` |
| `experiments/screen_glow_gate/gates.py` | `48cfdd6` | 15540 | `424fd5ce9e9204b1` |
| `experiments/screen_glow_gate/scenarios.py` | `48cfdd6` | 22787 | `e0987fe666112e01` |
| `macpulse/features.py` | `19f8449` | 11237 | `e595e795bca22398` |
| `webapp/public/model_runtime.mjs` | `cc08cc9` | 57403 | `d13c410619e5eb03` |
| `webapp/public/ble_hr_parser.mjs` | `19f8449` | 27317 | `324c0749fd55170a` |
| `webapp/public/correlation.js` | `19f8449` | 5876 | `c8d784164e5ab076` |
| `webapp/public/rr_hrv_engine.mjs` | `19f8449` | 23984 | `21889a1f26b5d723` |
