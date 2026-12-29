# v0.6 contact spectrum development lock

Local pulse research only under the [MCD attribution and restrictions](../pulse/README.md).
Use only FIT as in [v0.5](HYBRID.md). This is another experiment on reused development
participants. No replay, holdout, release or clinical use.

## Preflight before fitting

The pinned MCD aligned vectors match original packet counts in 28/28 recordings.
Three header rates span 24–30 Hz. Use the shared benchmark packet clock
(index / 29.9 s), interpolating both streams to 30 Hz on corresponding
20 s intervals. The aligned vectors differ from the raw 100 Hz sensor stream.
Counts verify indexing, leaving absolute timing, latency and phase uncertain.
All 224 contact intervals have finite, nonzero demeaned Hann power at
42–180 BPM. In 220 the strongest bin ±3 BPM holds at least 25% of that
band. This screening measures concentration only. Require 180 intervals from
at least 24 people and train the trace on screened pairs with usable video.
Keep every scheduled interval for scoring, including weak references.

## One recipe

Replace the earlier peak-frequency sinusoid and chroma-derived phase
with **all 47 contact power bins** at 42, 45, …, 180 BPM normalized to
unit sum. Predict a continuous sequence at 10 Hz by one shared linear
filter on the existing six standardized regional chroma sequences with
nine centered taps each (offline, reflected padding). Initialize the center
taps at 1/6, other taps zero. Use a fixed random sample of 256 eligible
encoded windows without replacement per fit (NumPy seed 234).
Demean, Hann taper and Fourier transform each input column in advance.
Linearity gives the DFT of the predicted trace by applying the same filter
to real and imaginary components. BloodTorch minimizes mean per-window
summed squared spectral error, normalizing predicted power by its band
sum plus 1e-6. Run 100 full-batch SGD steps at 0.025, no pretraining.

Refit the frozen v0.4 ranker on its usual examples in each of four
participant rank-modulo training folds. Exclude the validation fold from
both fits across all encodes. Retain the exact v0.4 mask. Every accepted
reading uses the learned trace's maximum demeaned Hann power at integer
55–165 BPM, without selection or fallback. No reference information at
inference. The full refit scores synthetic controls only.

Require all [primary gates](HYBRID.md) and independent audit pass.
Stop on failure. Use the v0.5 paired schema with hybrid denoting this
fixed-mask trace and no standalone temporal arm. Hash the rule, NUL,
v0.4 and filter arrays as little-endian float32. Publish counts only.

## Reproduction

Follow [local dependencies and rights](README.md) with a clean tree,
fresh private directory, Blood 0.0.26 and pinned BloodTorch. Set AUDITOR
to temporal_audit/hybrid.py from qxlsz/hybrid-audit-v05 at
2cbe6b94843e9d3992c0adcd800834062437389d.

```sh
umask 077
export PYTHONPATH=pulse:temporal OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
sh temporal/cpu.sh /path/to/blood-torch spectral
python -m unittest temporal.test_spectral temporal.test_hybrid
python temporal/prepare_fit.py > .private/log 2>&1
python temporal/contact_fit.py --consent
lock=$(python "$AUDITOR" lock | python -c 'import json,sys; print(json.load(sys.stdin)["lock"])')
python temporal/waveform.py --consent --lock "$lock" > .private/counts.json
python "$AUDITOR" pairs .private/waveform-pairs.json --out .private/audit
```

Delete private downloads, derived rows, reports and caches after auditing.
