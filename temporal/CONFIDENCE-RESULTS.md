# Stop abstention recovery on grouped FIT

**Keep frozen v0.4.** All four outer training sets and the full refit
selected disabled. No tested threshold in any selection gained a correct
reading on inner validation without adding a large error. The required
positive accurate yield gain failed. No further tuning or release.

[Predeclared protocol at 417e982](CONFIDENCE.md) · [Counts](confidence-counts.json)

## Where a correct top choice was available

A hit is within five BPM of contact. Each row covers 224 scheduled
intervals. Eligible windows pass all six hard signal checks
and structural screening. Counts use the entire schedule,
so CRF 28 has 43 usable withheld hits versus 42 in the previous diagnostic
on jointly usable tracks.

| Video | Structural failures | Hits / usable withheld | Hits / eligible withheld |
|---|---:|---:|---:|
| Original | 53 | 46 / 70 | 14 / 26 |
| CRF 28 | 53 | 43 / 118 | 11 / 44 |
| CRF 43 | 48 | 26 / 172 | 3 / 30 |
| Total | 154 | 115 / 360 | 28 / 100 |

Only 28 of 115 correct withheld predictions could be considered by the
model. Identifying those 28 requires reference labels for this analysis.
The model saw only single-window inference evidence at prediction time.

## Paired results

Baseline and candidate were identical on every interval. Coverage counts
all readings and accurate yield counts those within five per scheduled
attempt. Large errors exceed ten BPM.

| Video | Coverage | Accurate yield | Within-five gains / losses | Large errors before / after |
|---|---:|---:|---:|---:|
| Original | 101/224 (45.1%) | 95/224 (42.4%) | 0 / 0 | 1 / 1 |
| CRF 28 | 53/224 (23.7%) | 49/224 (21.9%) | 0 / 0 | 3 / 3 |
| CRF 43 | 4/224 (1.8%) | 1/224 (0.4%) | 0 / 0 | 2 / 2 |
| Total | 158/672 (23.5%) | 145/672 (21.6%) | 0 / 0 | 6 / 6 |

Both rules rejected all 5,000 negative applications across flat, white,
smooth, shared, mix30/50/60 and 36/39/186 BPM. Both returned the exact
rate on all 1,500 positive applications at 60/90/120 BPM. The outer
models and full refit reused the same 1,300 fixtures. Because recovery
was disabled, this gives no safety evidence for active recovery.

All 56 pinned digests, 28 packet/vector checks, 15 BloodTorch versus
NumPy ranker comparisons, full checkpoint digest and nine baseline counts
passed. Repeated windows and encodes on previously studied FIT participants
limit interpretation. The result applies to this rule and threshold grid.
No replay, holdout or clinical validation.
