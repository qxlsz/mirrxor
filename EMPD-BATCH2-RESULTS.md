# EMPD second external batch

Single-window v0.4 produced five readings within five BPM on source
and two on CRF 28. Standalone POS produced eight and one, respectively.
**Coverage limits interpretation.** Single v0.4 abstained on 20 of 22
compressed windows. Its zero large misses there reflect only two readings.
Only one compressed window had both outputs.

The [predeclared plan, attribution and sample lock](EMPD-BATCH2-PLAN.md)
cover this batch alone. We verified the prior selection digest, excluded
all 16 previously selected people including the timing exclusion, and
locked 24 additional people. All passed contact checks. Two failed timing
and were excluded from both encodes without replacement. Each of the 22
eligible people contributed one matched 20 s window per encode. The
remaining 43 people were left unscored. No model or gate changes.

## Participant-level results

Each proportion uses all 22 eligible people, including abstentions.
Brackets give 95% Wilson intervals in percent. A large miss is an
accepted absolute error above 10 BPM.

| Encode | Method | Coverage | Within 5 BPM yield | Large misses | Abstentions |
|---|---|---|---|---:|---:|
| Source | Single v0.4 | 5/22 · 22.7% [10.1, 43.4] | 5/22 · 22.7% [10.1, 43.4] | 0 | 17 |
| Source | POS | 8/22 · 36.4% [19.7, 57.0] | 8/22 · 36.4% [19.7, 57.0] | 0 | 14 |
| CRF 28 | Single v0.4 | 2/22 · 9.1% [2.5, 27.8] | 2/22 · 9.1% [2.5, 27.8] | 0 | 20 |
| CRF 28 | POS | 3/22 · 13.6% [4.7, 33.3] | 1/22 · 4.5% [0.8, 21.8] | 2 | 19 |

Across all 24 selected people, including timing exclusions, within-five
counts were 5/24 and 8/24 on source and 2/24 and 1/24 on CRF 28 for
single v0.4 and POS respectively.

| Comparison | Joint outputs | First MAE (BPM) | Second MAE (BPM) |
|---|---:|---:|---:|
| Source, single vs POS | 5 | 1.80 | 1.80 |
| CRF 28, single vs POS | 1 | withheld | withheld |
| Single, source vs CRF 28 | 1 | withheld | withheld |
| POS, source vs CRF 28 | 3 | 0.00 | 16.67 |

## Why readings were withheld

Gaps in usable face observations and insufficient face coverage were
frequent for both methods. Each flag counts once per abstaining person
per row. A person can have multiple flags. Thresholds differ by method.
Only flags observed in at least three people in that row are shown.

| Encode | Method | Rejection flags and counts |
|---|---|---|
| Source | Single v0.4 | gap 13, face 11, spatial_correlation 3 |
| Source | POS | insufficient_face 11, gap 10, motion 3 |
| CRF 28 | Single v0.4 | gap 12, face 11, stale_chroma 3 |
| CRF 28 | POS | insufficient_face 11, gap 10, compression 4, motion 4 |

The [aggregate file](empd-batch2-results.json) uses null for MAEs
supported by fewer than three people. The intervals describe binomial
uncertainty in each endpoint. They cannot account for archive-order
selection, exclusions, shared acquisition conditions or an unknown
absolute clock offset. Sparse paired outputs and one early window per
person limit comparisons. These data do not establish a reliable
compression advantage or support clinical use.

Protocol e0f87a0 and lock c6f5b91 preceded scoring. The run verified
the frozen manifests, single checkpoint, configuration and POS source.
Only the locked new pairs were scored locally. Checked range downloads
were prefetched to temporary storage, with three local decoding workers.
