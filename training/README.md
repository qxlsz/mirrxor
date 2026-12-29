# Transfer between MCD-rPPG and EMPD

This exploratory replay uses the [eligible fixtures](DATASETS.md) from both previous benchmarks. The participants were previously evaluated. Treat these as regression tests. They cannot establish accuracy on new populations, future days, or clinical use.

## Reproduce

Review the [MCD](../README.md) and [EMPD](../MODEL-v02.md) terms first. From the repository root with FFmpeg and curl available, use the v0.2 Python environment. Torch is imported by the timing utilities. No neural checkpoint is needed. Keep all logs and input files private.

```sh
umask 077
mkdir -p .private
python3 -m venv .private/env
. .private/env/bin/activate
python -m pip install -r requirements-v02.txt
python -m unittest training.test_transfer test_mirror check_v02
sh prepare.sh transfer
python prepare_v02.py
python -m training.transfer > .private/transfer/run.log
```

The script checks the ordered input digests and writes only aggregate metrics to `training/results.json`. Coefficients stay in memory. Re-encoding replaces the local derived clips. Use a fresh private working directory for downloaded fixtures.

## Split and evaluation

Keep the v0.1 MCD split of three training participants (four recordings, including both states for one person) and two test participants. Use the first two distinct EMPD subjects in the canonical v0.2 order for training and the remaining two for testing. Group by dataset and participant before extracting windows. No subject within either release crosses splits. The independent cohorts are assumed disjoint across releases. No identity matching was attempted.

Each MCD clip supplies eight disjoint 20 s windows and each EMPD excerpt supplies one. Follow the original model cards for label alignment and MCD clock overrides. Fit three versions of the six-feature ridge combiner on accepted original windows only, using the same penalty and target as v0.1. Each window has equal weight. Use unchanged POS gates for all methods. Evaluate original video and H.264 fast CRF 28 and 43 on identical time slots. Gate counts can overlap. MAE and RMSE in BPM use accepted windows. Matched comparisons restrict both encodes to common accepted windows. Null indicates no accepted windows or a withheld singleton error.

## Observed results

Only 16 of 34 training windows passed. One MCD participant supplied all 14 accepted MCD windows. Both EMPD training participants contributed one window each. The pooled fit is dominated by a single participant.

| MCD test video | Accepted | POS MAE | MCD fit MAE | EMPD fit MAE | Pooled MAE |
|---|---:|---:|---:|---:|---:|
| Original | 10/16 | 10.3 | 13.9 | 12.9 | 13.9 |
| CRF 28 | 10/16 | 26.0 | 26.1 | 24.4 | 26.1 |
| CRF 43 | 0/16 | — | — | — | — |

MCD-only and POS results reproduce v0.1. Pooling supplied no MAE gain over the MCD fit. Only six MCD windows passed on both original and CRF 28. On that intersection POS MAE rose from 2.33 to 17.67 BPM and pooled MAE rose from 1.33 to 18.50 BPM. The smaller EMPD-only fit had the lowest overall CRF 28 MAE in this tiny sample. The ranking is too unstable to justify deployment.

On EMPD, face coverage excluded one of two test windows in each condition. One passed on original and CRF 28 and neither passed on CRF 43. Singleton errors are withheld. See [aggregate results](results.json) for reasons and matched counts.
