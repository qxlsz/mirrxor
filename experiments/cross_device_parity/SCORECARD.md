# MirrXor Cross-Device Reproducibility & Parity Scorecard (v2 · 9 Contracts)

- **Base commit:** `462a672` (`origin/main`)
- **Deterministic `scorecard.json` SHA-256:** `c98a8590c2f8ad956dbaf3fe2f70881e40647f485fc7873d72fe3e13dc4c1e7b`
- **Canonical fixture vectors:** `540` (`856` total policy/vector evaluations across `9` contracts; preregistered floor `>= 500`)
- **Decision agreement (C1):** `8620/8620` (`100.0000%`) — **PASS**
- **Exact-contract scalar diff (C2 · S1–S7, S9):** `1.850e-07` (limit `<= 1.000e-06`, worst: `S7_jaw_veto:S7_E17_fast_ang_vel.kin.pose_peak_prom`, NaN drift: `0`) — **PASS**
- **Neural float32 scalar diff (C2 · S8 `temporal_conv1d`):** `2.468e-08` (limit `<= 1.000e-05`, backend: `pure_python_float32`, MLX checked: `False`, worst: `S8_mlx_temporal_conv1d:S8_RAMP_00.wave_max_abs_diff`) — **PASS**
- **Single-threaded resource budget (C4):** total wall `27.585 s` (Python `24.458 s`, Node ESM `2.148 s`, limit `< 30.0 s`), peak RSS `149.59 MB` (Python `87.27 MB`, Node `149.59 MB`, limit `< 200.0 MB`) — **PASS**

## Per-Subsystem Parity Matrix (9 Contracts)

| Subsystem | Pinned Commit(s) | Vectors | Evals | Decision Checks | Agreement | Scalar Checks | Max Abs Diff | Limit | NaN Drift | Status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **S1_compression_guard** (0.015 bppf Compression & Capture Guard) | `057334f` | 54 | 54 | 535/535 | 100.00% | 192 | `0.000e+00` | `<= 1e-06` | 0 | **PASS** |
| **S2_flicker_veto** (Stage-2 LED PWM Flicker Veto (V1-V4)) | `923f375`, `04c2803` | 46 | 46 | 276/276 | 100.00% | 414 | `6.426e-08` | `<= 1e-06` | 0 | **PASS** |
| **S3_screen_glow_gate** (Fairness-Calibrated Screen-Glow & Low-CRI Gate (CG1-CG6)) | `48cfdd6` | 68 | 136 | 1886/1886 | 100.00% | 2745 | `3.635e-08` | `<= 1e-06` | 0 | **PASS** |
| **S4_detect_awb_step** (detectAwbStep Parity Guard (awb_coherent_v2_dual)) | `19f8449`, `48cfdd6`, `cc08cc9` | 52 | 52 | 1184/1184 | 100.00% | 2214 | `2.824e-13` | `<= 1e-06` | 0 | **PASS** |
| **S5_ble_rr_hrv_correlation** (Web Bluetooth 0x180D HR, RR-HRV & Correlation Engine) | `19f8449` | 60 | 60 | 1107/1107 | 100.00% | 286 | `0.000e+00` | `<= 1e-06` | 0 | **PASS** |
| **S6_d7_noise_guard** (D7 Multi-Axis Noise Guard) | `3c4e57e`, `0692294` | 72 | 72 | 779/779 | 100.00% | 1817 | `2.482e-08` | `<= 1e-06` | 0 | **PASS** |
| **S7_jaw_veto** (Microphone-Free Jaw-Kinematics Spectral Veto & Forehead Fallback) | `1b43878`, `ab886c0` | 62 | 310 | 2173/2173 | 100.00% | 6636 | `1.850e-07` | `<= 1e-06` | 0 | **PASS** |
| **S8_mlx_temporal_conv1d** (Apple Silicon MLX Float32 NAX-TF32-Safe temporal_conv1d) | `028db10`, `462a672` | 60 | 60 | 276/276 | 100.00% | 74 | `2.468e-08` | `<= 1e-05` | 0 | **PASS** |
| **S9_main_builtin_pos_chrom_guard** (Hardened origin/main Builtin POS/CHROM + 0-255 RGB Guard) | `462a672`, `ff7b5dc`, `04641c2` | 66 | 66 | 404/404 | 100.00% | 90 | `0.000e+00` | `<= 1e-06` | 0 | **PASS** |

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
| `experiments/shared_noise_guard/d7_guard.mjs` | `0692294` | 23634 | `543cd92b02fbeb3c` |
| `experiments/shared_noise_guard/discriminators.py` | `3c4e57e` | 56173 | `e6fc87ea9e50c9d7` |
| `experiments/shared_noise_guard/dsp.py` | `3c4e57e` | 31939 | `ecfb1d4fe2c1c475` |
| `experiments/shared_noise_guard/scenarios.py` | `3c4e57e` | 19873 | `d80a50065311f02e` |
| `experiments/jaw_veto/scenarios.py` | `1b43878` | 25968 | `0a03f0f7f927f298` |
| `experiments/jaw_veto/veto.py` | `1b43878` | 44683 | `fdc7da09d72c2215` |
| `experiments/jaw_veto/jaw_veto.mjs` | `ab886c0` | 14923 | `ecd7266e24f35907` |
| `experiments/mlx_conv1d_parity/mlx_conv1d.py` | `028db10` | 62155 | `5a5c59ca0896716d` |
| `webapp/public/model_runtime.mjs` | `462a672` | 62263 | `33e7f3296cd5480c` |
| `macpulse/features.py` | `04641c2` | 18644 | `df2f791ff3ec7853` |
