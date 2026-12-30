# Shared-Noise & Shuffled-Decoy Guard Benchmark Results

- **Locked evaluation seed block:** `12000..12099` (`100` seeds × `17` scenarios = `1700` trials)
- **Runtime (single-threaded pure stdlib):** `21.992 s` wall time (cap `< 20.0 s`), `21.81 MiB` peak RSS (cap `< 150 MiB`).

## 1. Gate Summary Across Competing Discriminators

| Discriminator | All Gates | Legacy FA | Smoothed/Shared FA | Shuffled/Decoy FA | Clean / Mod Yield5 | Hi/Lo Common Yield5 | Low-SNR Recall | ROC-AUC (Hard Neg) |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|
| `D0_v04_proxy` | FAIL | 0/300 | 191/500 (38.2%) | 7/400 (1.8%) | 3% / 5% | 0% / 0% | 1% | 0.1823 |
| `D1_chrom_orthog` | FAIL | 23/300 | 308/500 (61.6%) | 209/400 (52.2%) | 100% / 100% | 100% / 100% | 97% | 0.9039 |
| `D2_bvp_vector_angle` | FAIL | 0/300 | 17/500 (3.4%) | 197/400 (49.2%) | 100% / 94% | 97% / 99% | 65% | 0.8450 |
| `D3_temporal_coherence` | FAIL | 0/300 | 8/500 (1.6%) | 170/400 (42.5%) | 100% / 100% | 100% / 100% | 99% | 0.9098 |
| `D4_harmonic_structure` | FAIL | 2/300 | 30/500 (6.0%) | 66/400 (16.5%) | 100% / 97% | 95% / 95% | 50% | 0.9443 |
| `D5_cross_roi_coherence` | FAIL | 12/300 | 286/500 (57.2%) | 177/400 (44.2%) | 100% / 100% | 100% / 100% | 99% | 0.8882 |
| `D6_multi_axis_guard` | FAIL | 0/300 | 1/500 (0.2%) | 5/400 (1.2%) | 100% / 94% | 97% / 99% | 65% | 0.9842 |
| `D7_multi_axis_plus_harmonic` | FAIL | 0/300 | 0/500 (0.0%) | 0/400 (0.0%) | 100% / 92% | 92% / 94% | 36% | 0.9780 |

## 2. Per-Scenario Breakdown (Accepted / 100)

| Scenario | Broadband `common` (mean) | `D0` | `D1` | `D2` | `D3` | `D4` | `D5` | `D6` | `D7` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `neg_flat` | 0.000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `neg_white_indep` | 0.346 | 0 | 13 | 0 | 0 | 2 | 2 | 0 | 0 |
| `neg_white_mix50` | 0.759 | 0 | 10 | 0 | 0 | 0 | 10 | 0 | 0 |
| `neg_smix30` | 0.581 | 31 | 75 | 4 | 1 | 8 | 49 | 1 | 0 |
| `neg_smix50` | 0.771 | 39 | 75 | 4 | 1 | 6 | 71 | 0 | 0 |
| `neg_smix60` | 0.857 | 31 | 70 | 7 | 0 | 4 | 70 | 0 | 0 |
| `neg_illum_shared_band` | 0.823 | 22 | 1 | 0 | 0 | 2 | 16 | 0 | 0 |
| `neg_ar2_narrow_noise` | 0.636 | 68 | 87 | 2 | 6 | 10 | 80 | 0 | 0 |
| `neg_block_shuffle_pulse` | 0.939 | 0 | 41 | 30 | 2 | 4 | 41 | 1 | 0 |
| `neg_phase_jump_bvp` | 0.923 | 7 | 67 | 67 | 4 | 1 | 67 | 4 | 0 |
| `neg_periodic_illum` | 0.977 | 0 | 1 | 0 | 66 | 30 | 69 | 0 | 0 |
| `neg_roi_phase_scrambled` | 0.822 | 0 | 100 | 100 | 98 | 31 | 0 | 0 | 0 |
| `pos_clean` | 0.936 | 3 (3 w5, 0.53) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) | 100 (100 w5, 0.04) |
| `pos_moderate_snr` | 0.930 | 5 (5 w5, 0.38) | 100 (100 w5, 0.09) | 94 (94 w5, 0.09) | 100 (100 w5, 0.09) | 97 (97 w5, 0.09) | 100 (100 w5, 0.09) | 94 (94 w5, 0.09) | 92 (92 w5, 0.09) |
| `pos_low_snr` | 0.943 | 1 (1 w5, 0.64) | 97 (97 w5, 0.19) | 65 (65 w5, 0.19) | 99 (99 w5, 0.19) | 50 (50 w5, 0.20) | 99 (99 w5, 0.19) | 65 (65 w5, 0.19) | 36 (36 w5, 0.20) |
| `pos_high_common_starved` | 0.997 | 0 (0 w5, —) | 100 (100 w5, 0.09) | 97 (97 w5, 0.09) | 100 (100 w5, 0.09) | 95 (95 w5, 0.09) | 100 (100 w5, 0.09) | 97 (97 w5, 0.09) | 92 (92 w5, 0.09) |
| `pos_low_common_starved` | 0.359 | 0 (0 w5, —) | 100 (100 w5, 0.09) | 99 (99 w5, 0.09) | 100 (100 w5, 0.09) | 95 (95 w5, 0.09) | 100 (100 w5, 0.09) | 99 (99 w5, 0.09) | 94 (94 w5, 0.09) |

## 3. Locked Gate Audit (`D6_multi_axis_guard` vs `D0_v04_proxy`)

| Gate | `D0_v04_proxy` | `D6_multi_axis_guard` | `D7_multi_axis_plus_harmonic` |
|---|:---:|:---:|:---:|
| `G1_legacy_zero_fa` | PASS | **PASS** | PASS |
| `G2_smoothed_shared_le_1pct` | FAIL | **PASS** | PASS |
| `G3_shuffled_decoys_le_1pct` | FAIL | **FAIL** | PASS |
| `G4_clean_mod_recall_ge_95pct` | FAIL | **FAIL** | FAIL |
| `G5_spatial_starved_ge_90pct` | FAIL | **PASS** | PASS |
| `G6_low_snr_ge_70pct` | FAIL | **FAIL** | FAIL |
| `G7_resource_budget` | FAIL | **FAIL** | FAIL |
