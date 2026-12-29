# GPU checkpoint comparison on grouped FIT

**Stop at development.** Both temporal runs produced 11 more errors over
10 BPM than frozen v0.4 for two additional readings within 5 BPM. They
also accepted 42 of 700 negative controls. No replay or holdout was used.

## Verification and scope

The returned synthetic checkpoint passed SHA-256 verification before load.

```text
7d3c8d9c8dcf43d70778f065202244fafca7f32df4d08bd15395ba4a58282e1e
```

Using [the documented procedure](README.md) at e6266d3, we fine-tuned the
GPU and CPU synthetic checkpoints separately on local CPU BloodTorch.
The largest absolute parameter difference between starts was 5.96e−8.
Across four fold refits and the full refit it was 1.19e−7. Both full refits
reduced training MSE from 0.487823 to 0.435236. All ten refits passed
prediction reload checks. GPU and CPU starts gave identical BPM or
abstention on every one of the 518 structurally usable windows.

Each of 28 FIT participants contributed eight attempts per encode. The
four rank-modulo folds kept all encodes and windows from one person
together. The single-window v0.4 comparator used frozen settings and
coefficients refitted on each training fold. Structural exclusions
(53 original, 53 CRF 28, 48 CRF 43) count as abstentions. Encodes repeat
content, so the 672 attempts are correlated.

## Grouped results

Coverage is accepted readings per scheduled attempt. Yield is readings
within 5 BPM per scheduled attempt. MAE uses only accepted readings and
is suppressed below five contributing people. Both temporal starts share
one row per encode.

| Encode | Model | Accepted / scheduled | Coverage | Within 5 | Yield | Over 10 | MAE (BPM) |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | v0.4 | 101 / 224 | 45.09% | 95 | 42.41% | 1 | 1.09 |
| Original | Temporal | 107 / 224 | 47.77% | 101 | 45.09% | 2 | 0.97 |
| CRF 28 | v0.4 | 53 / 224 | 23.66% | 49 | 21.88% | 3 | 3.34 |
| CRF 28 | Temporal | 49 / 224 | 21.88% | 43 | 19.20% | 5 | 4.98 |
| CRF 43 | v0.4 | 4 / 224 | 1.79% | 1 | 0.45% | 2 | Suppressed |
| CRF 43 | Temporal | 15 / 224 | 6.70% | 3 | 1.34% | 10 | 17.13 |
| All | v0.4 | 158 / 672 | 23.51% | 145 | 21.58% | 6 | — |
| All | Temporal | 171 / 672 | 25.45% | 147 | 21.88% | 17 | — |

On 80 shared original acceptances, MAE fell from 0.950 to 0.600 BPM.
On 24 shared CRF 28 acceptances, MAE rose from 2.208 to 2.375 BPM.
Only one CRF 43 acceptance was shared. Of 15 temporal readings at CRF 43,
10 missed by more than 10 BPM.

## Development controls

For all models we used full FIT refits and the same
[fixtures](../pulse/controls.py) with seeds 0–99. Each recovered all
300 positive controls exactly at 60, 90 and 120 BPM. Frozen v0.4 rejected
all 700 negatives. Each temporal run accepted 0 flat, 8 white noise,
11 smooth noise, 10 shared noise, 5 at 36 BPM, 1 at 39 BPM and 7 at
186 BPM out of 100 each. This comparison covers only these development
fixtures. It provides no evidence for deployment or clinical use.
