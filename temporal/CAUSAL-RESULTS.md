# Stop at the candidate support check

**Zero of six large misses could reach within 5 BPM under the locked
rule.** Four lacked a hit among the current top five. The CRF 28 hit
failed the current range or relative strength filter. The original hit
survived that filter but had no matching retained peak from an
uninterrupted previous slot. Increasing the history bonus alone could
therefore rescue none of these misses.

[Plan](CAUSAL.md) committed at 8181837 before scoring.
All 56 pinned input hashes, 28 packet/vector counts, full refit digest
and nine single-window v0.4 grouped counts matched. Each encode had
224 scheduled windows. The mask stayed identical on all 672 attempts.

| Encode | Accepted | Within 5 | Over 10 | Top-five hit | Retained hit | Previous match | Can beat 1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 101 | 95 | 1 | 1 | 1 | 0 | 0 |
| CRF 28 | 53 | 49 | 3 | 1 | 0 | 0 | 0 |
| CRF 43 | 4 | 1 | 2 | 0 | 0 | 0 | 0 |

The first three counts describe the baseline. The last four are nested
counts among its errors over ten. They use contact only to check whether
a current candidate within five could survive each requirement and
strictly beat the normalized, unboosted winner. The winner can also
receive a bonus, so this is an upper bound.

The prespecified stop skipped paired outcome and lag summaries, step
sweeps and negative controls. Public fixture tests exercise resets,
current support, ties and lag accounting. No evidence here about smaller
improvements, other candidate generators or performance outside reused
FIT. Encodes and windows repeat participants. No replay, holdout or
release.

## Reproduce locally

Follow the [MCD terms and attribution](../pulse/README.md). In a fresh
authorized checkout with pinned pulse dependencies and FFmpeg, run with
assertions enabled and remove the private directory afterward.

```sh
umask 077
export PYTHONPATH=pulse:temporal VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m unittest temporal.test_causal temporal.test_signal_fit
mkdir .private
python temporal/prepare_fit.py > .private/log 2>&1
python temporal/causal.py --consent
```

The output gives the first three counts as `baseline` and the last four
as `bounds` in table order.
