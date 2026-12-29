# One abstention experiment after 699bead

Local [MCD restrictions](../pulse/README.md) apply. Use only the pinned
28 [FIT](../pulse/V04.md) pairs on the independent tracks. No replay,
holdout, release, uploads or paid resources. Reproduce all nine grouped
v0.4 counts and the full refit digest. Use the BloodTorch CPU ranker
with exact NumPy parity. Keep every scheduled attempt. Count correct
(absolute error ≤5 BPM) usable withheld top choices before recovery,
both overall and in the eligible subset. Never replace a reading or
recover failed resampling. Keep flat, outside-band, stale chroma, edge,
temporal noise and spatial correlation gates, checking all six.

Fit one NumPy logistic regression on all hard-pass windows (including
accepted), predicting a within-five top choice. Use peak, margin,
phase, support, pooled mass, median and maximum local power, absolute
distance to raw POS and lag. Standardize on training data, use summed
log loss with L2 penalty 5/2 times squared slopes, unpenalized intercept.
No identifiers, encode, other windows, paired tracks or references as
features. Recover only eligible abstentions at or above threshold.

Group by rank modulo four throughout, keeping all intervals and encodes
together. For each outer training set, validate each remaining group
in turn. Fit the ranker on the inner training set. Fit confidence on
cross-fitted diagnostics within that same training set, excluding each
diagnosed group from its ranker. Pool inner validation additions and
maximize within-five gains with zero over-ten additions among thresholds
.90, .925, .95, .975, .99 or disabled, preferring stricter ties. Refit
the same pipeline on outer training and apply once to the excluded group.
Use all four groups for separate full training and threshold selection
for controls. Check all four outer models and full model on the 13 hybrid
control types × seeds 0–99. Require exact 60/90/120 and otherwise abstain.

Publish only suppressed counts per encode and pooled, including coverage,
paired within-five gains and losses, yield and errors >10. Require positive
pooled within-five gain with zero losses, no added large errors on any
encode and zero control failures. Stop on failure without further tuning.
Reused development data cannot establish generalization.

## Reproduction

Use a fresh worktree, pinned pulse requirements, FFmpeg and the native
CPU fit binary from the pulse-fit package at 0231ba431efcd6df83d1322e6d3ba0f324c68c47
(BloodTorch 0.5.0). Only run with dataset authorization. The private
directory must be new and removed after local verification.

```sh
umask 077
export PYTHONPATH=pulse:temporal VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
mkdir .private
python -m unittest temporal.test_confidence temporal.test_signal_fit
python temporal/prepare_fit.py > .private/log 2>&1
python temporal/confidence.py --consent --binary "$FIT_BINARY" > .private/counts.json
```

Use assertions. The scorer checks the pinned input digests and packet
counts, caches fits by exact training group set and checks every ranker
against the reference. The confidence solver uses Newton steps from
zero with a maximum absolute gradient cutoff of 1e-8. The disabled
option wins when no feasible threshold gains a correct prediction.
Control counts pool four outer applications separately from one full
refit. These repeat the same fixtures.
