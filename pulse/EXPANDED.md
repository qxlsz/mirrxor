# Pulse v0.3 expanded experiment

Compare the frozen 0cf6c2f model to a local candidate. Keep the original
[protocol](PROTOCOL.md), [attribution, consent limits and label caveats](README.md)
and all prior artifacts. Only the following groups enter this experiment.
Ranks refer to lexical order at the pinned MCD revision. Each participant
stays in one group across all eight windows and all three codecs.

* Development uses the original 20 training participants plus ranks 33–40.
  Use grouped four-fold diagnostics (rank modulo four), then refit on all
  development data including CRF 28 and 43 augmentation.
* Fresh evaluation uses ranks 41–48. Ranks 23–32 are replay only.
  No substitutions. Exclude unusable pairs with counts. Retain structural
  abstentions in denominators.
* Use synthetic seeds below 9000 for development. Replay the original
  controls (9000–9099) and test new seeds 10000–10099. Target fewer than
  five shared-noise accepts per 100. Report other negatives and positives.

Freeze candidate source and checkpoint checksum before scoring either
evaluation group. Compare accepted counts, coverage, accepted MAE, errors
over 10 BPM and estimates within 5 BPM inclusive per **all** scheduled
windows. Seek higher compressed yield without losing original coverage.
Keep codecs separate. Repeated windows and encodes are correlated.
No clinical, deployment or release claims.

To prepare in a fresh private directory, follow the environment and use
restrictions in the card and run `python expand.py` from pulse/ in place of
prepare and cache. Downloads only the pinned inventory and selected pairs.
Processing is local. Never commit recordings, derived signals or weights.

## Locked results

**Research only. Keep release on hold.** On eight fresh participants the two
compressed conditions together yielded 16/128 within 5 BPM versus 7/128
previously, counting all attempts. All successes came at CRF 28. The candidate
produced four compressed errors over 10 BPM versus zero, plus one on original
video. Every such fresh error was a prior abstention. The additional coverage
carries risk. Both CRF 43 readings came from one person and both missed by
more than 5 BPM.

Each cell compares **prior → candidate**. MAE in BPM uses each model's
accepted windows. The next column counts absolute errors strictly above
10 BPM. The final column includes abstentions in the denominator.

| Group | Input | Accepted | Coverage | MAE | >10 | Within 5 / all |
|---|---|---|---|---|---|---|
| Fresh | Original | 25 → 28 | 39.1% → 43.8% | 0.36 → 1.04 | 0 → 1 | 25/64 → 26/64 |
| Fresh | CRF 28 | 7 → 20 | 10.9% → 31.3% | 0.57 → 4.10 | 0 → 3 | 7/64 → 16/64 |
| Fresh | CRF 43 | 0 → 2 | 0% → 3.1% | — → 22.50 | 0 → 1 | 0/64 → 0/64 |
| Replay | Original | 38 → 42 | 47.5% → 52.5% | 2.03 → 1.74 | 2 → 2 | 36/80 → 40/80 |
| Replay | CRF 28 | 17 → 29 | 21.3% → 36.3% | 6.53 → 7.38 | 4 → 7 | 13/80 → 22/80 |
| Replay | CRF 43 | 1 → 3 | 1.3% → 3.8% | withheld → 15.00 | 1 → 2 | 0/80 → 1/80 |

On the seven fresh CRF 28 windows both models accepted, both had 0.57 BPM
MAE. On the 21 common originals both had 0.33. Gains in yield reflect
changed selection. [Aggregate results](expanded-results.json) include
participant coverage and matched scores. Singleton MAE is suppressed.
All 46 pairs passed packet-count checks. No exclusions. Paired variants and
adjacent windows are dependent. This small, single-dataset sample cannot
establish robustness on other devices, resting subjects or population groups.

Shared noise false accepts fell from **12 to 0 of 100 fresh**, and **21 to
0 of 100 replay**. For additional 30%, 50%, 60% shared-region mixtures of
white noise, prior counts were 15, 13, 11 fresh and 13, 12, 17 replay.
Candidate counts were zero throughout. Both models rejected all flat,
white, smoothed and 36/39/186 BPM controls and recovered every 60/90/120
BPM control exactly (100 each per seed group). These generated signals
bypass face detection. Zero observed failures cannot certify a real-world
rate or exclude correlated motion, periodic lighting or replay attacks.

## Reproduce privately

The prior checkpoint must already be present or regenerated per the original
card, then verified against freeze.sha256. Use the local Blood 0.0.26
[Pulse fitter](https://github.com/qxlsz/mirrxor/tree/0231ba431efcd6df83d1322e6d3ba0f324c68c47/pulse-fit)
with BloodTorch 0.5.0. The measured run reused that worktree's CPU binary.
From pulse/ after preparation, with the pinned Python environment active
and FIT_BINARY set to that executable's absolute path, run

```sh
umask 077
python verify_pairs.py
python fit_expanded.py --validate
python fit_expanded.py "$FIT_BINARY"
python -m unittest check test_expanded
shasum -a 256 -c expanded.sha256
python compare_expanded.py > .private/metrics.json
python publish_aggregates.py < .private/metrics.json > .private/public.json
diff expanded-results.json .private/public.json
```

The development search scored each correct-within-5 result as +1, each
error over 10 as −1.5 and each absolute BPM error as −0.015 per BPM.
The selected square-root frequency tilt reduces low-frequency preference.
The revised gates require temporal autocorrelation and limit spatial
correlation. Weakly shared white noise passed the spatial gate alone in
development. The final temporal check and spatial limits used development
data only. Four-fold selected results gave 98, 48 and 2 within 5 out of 224
attempts per codec in table order. These counts reflect model selection.

The final ranker used 518 structurally valid examples from 27 of 28
development participants (171 original, 171 CRF 28 and 176 CRF 43).
BloodTorch fit the shared ridge coefficients, exactly matching the NumPy
float32 vector. Python handled preprocessing, gate selection and inference.
All training predictions matched after safetensors reload. The local
package at .private/expanded/ uses candidate.py as its entry point with
the checkpoint subdirectory. Run only on authorized private video using
`python .private/expanded/candidate.py recording.mp4 --consent`. The
benchmark uses fixed-rate indexing, whereas the CLI uses presentation
timestamps. No distribution of weights or participant data.
