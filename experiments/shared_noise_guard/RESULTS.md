# Shared-Noise & Shuffled-Decoy Guard Benchmark Results

- **Locked evaluation seed block:** `13000..13099` (`100` seeds × `17` scenarios = `1700` trials)
- **Runtime (single-threaded pure stdlib):** `19.680 s` wall time (`17.232 s` CPU time; cap `< 20.0 s`), `22.36 MiB` peak RSS (cap `< 150 MiB`).

## 1. Gate Summary Across Competing Discriminators

| Discriminator | All Gates | Legacy FA | Smoothed/Shared FA | Shuffled/Decoy FA | Clean / Mod Yield5 | Hi/Lo Common Yield5 | Low-SNR Recall | ROC-AUC (Hard Neg) |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|
| `D0_v04_proxy` | FAIL | 0/300 | 182/500 (36.4%) | 50/400 (12.5%) | 90% / 98% | 0% / 1% | 76% | 0.5575 |
| `D1_chrom_orthog` | FAIL | 22/300 | 304/500 (60.8%) | 217/400 (54.2%) | 100% / 100% | 100% / 100% | 95% | 0.9057 |
| `D2_bvp_vector_angle` | FAIL | 4/300 | 68/500 (13.6%) | 214/400 (53.5%) | 100% / 99% | 100% / 100% | 90% | 0.9047 |
| `D3_temporal_coherence` | FAIL | 0/300 | 1/500 (0.2%) | 140/400 (35.0%) | 100% / 100% | 100% / 100% | 88% | 0.9351 |
| `D4_harmonic_structure` | FAIL | 2/300 | 33/500 (6.6%) | 76/400 (19.0%) | 100% / 93% | 95% / 93% | 56% | 0.9366 |
| `D5_cross_roi_coherence` | FAIL | 11/300 | 290/500 (58.0%) | 185/400 (46.2%) | 100% / 100% | 100% / 100% | 99% | 0.8867 |
| `D6_multi_axis_guard` | **PASS** | 0/300 | 0/500 (0.0%) | 0/400 (0.0%) | 100% / 99% | 100% / 100% | 81% | 0.9977 |
| `D7_multi_axis_plus_harmonic` | FAIL | 0/300 | 0/500 (0.0%) | 0/400 (0.0%) | 100% / 92% | 95% / 93% | 46% | 0.9859 |

## 2. Per-Scenario Breakdown (Accepted / 100)

| Scenario | Broadband `common` (mean) | `D0` | `D1` | `D2` | `D3` | `D4` | `D5` | `D6` | `D7` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `neg_flat` | 0.000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `neg_white_indep` | 0.345 | 0 | 11 | 2 | 0 | 0 | 0 | 0 | 0 |
| `neg_white_mix50` | 0.759 | 0 | 11 | 2 | 0 | 2 | 11 | 0 | 0 |
| `neg_smix30` | 0.586 | 28 | 73 | 20 | 0 | 8 | 54 | 0 | 0 |
| `neg_smix50` | 0.773 | 28 | 73 | 24 | 0 | 8 | 70 | 0 | 0 |
| `neg_smix60` | 0.857 | 38 | 73 | 12 | 0 | 9 | 73 | 0 | 0 |
| `neg_illum_shared_band` | 0.830 | 20 | 0 | 1 | 0 | 2 | 13 | 0 | 0 |
| `neg_ar2_narrow_noise` | 0.640 | 68 | 85 | 11 | 1 | 6 | 80 | 0 | 0 |
| `neg_block_shuffle_pulse` | 0.871 | 46 | 50 | 48 | 0 | 3 | 51 | 0 | 0 |
| `neg_phase_jump_bvp` | 0.924 | 4 | 66 | 66 | 0 | 3 | 65 | 0 | 0 |
| `neg_periodic_illum` | 0.978 | 0 | 1 | 0 | 52 | 30 | 69 | 0 | 0 |
| `neg_roi_phase_scrambled` | 0.816 | 0 | 100 | 100 | 88 | 40 | 0 | 0 | 0 |
| `pos_clean` | 0.856 | 90 (90 w5, 0.45) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) |
| `pos_moderate_snr` | 0.840 | 98 (98 w5, 0.47) | 100 (100 w5, 0.09) | 99 (99 w5, 0.09) | 100 (100 w5, 0.09) | 93 (93 w5, 0.08) | 100 (100 w5, 0.09) | 99 (99 w5, 0.09) | 92 (92 w5, 0.08) |
| `pos_low_snr` | 0.870 | 76 (76 w5, 0.46) | 95 (95 w5, 0.17) | 90 (90 w5, 0.18) | 88 (88 w5, 0.17) | 56 (56 w5, 0.16) | 99 (99 w5, 0.17) | 81 (81 w5, 0.18) | 46 (46 w5, 0.17) |
| `pos_high_common_starved` | 0.997 | 0 (0 w5, —) | 100 (100 w5, 0.09) | 100 (100 w5, 0.09) | 100 (100 w5, 0.09) | 95 (95 w5, 0.09) | 100 (100 w5, 0.09) | 100 (100 w5, 0.09) | 95 (95 w5, 0.09) |
| `pos_low_common_starved` | 0.357 | 1 (1 w5, 0.07) | 100 (100 w5, 0.10) | 100 (100 w5, 0.10) | 100 (100 w5, 0.10) | 93 (93 w5, 0.09) | 100 (100 w5, 0.10) | 100 (100 w5, 0.10) | 93 (93 w5, 0.09) |

## 3. Locked Gate Audit (`D6_multi_axis_guard` vs `D0_v04_proxy`)

| Gate | `D0_v04_proxy` | `D6_multi_axis_guard` | `D7_multi_axis_plus_harmonic` |
|---|:---:|:---:|:---:|
| `G1_legacy_zero_fa` | PASS | **PASS** | PASS |
| `G2_smoothed_shared_le_1pct` | FAIL | **PASS** | PASS |
| `G3_shuffled_decoys_le_1pct` | FAIL | **PASS** | PASS |
| `G4_clean_mod_recall_ge_95pct` | FAIL | **PASS** | FAIL |
| `G5_spatial_starved_ge_90pct` | FAIL | **PASS** | PASS |
| `G6_low_snr_ge_70pct` | PASS | **PASS** | FAIL |
| `G7_resource_budget` | PASS | **PASS** | PASS |
