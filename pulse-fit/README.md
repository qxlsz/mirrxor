# Pulse 0.3 CPU training in Blood

Local consented signal research only. Keep all recordings, caches, checkpoints,
CSV coefficients and logs private. Shared noise produces false readings.
Never use this for care, screening, surveillance or decisions about people.

## Boundaries

The frozen [Python reference](../pulse/PROTOCOL.md) handles decoding, face
regions, flags, 29.9 Hz indexing, interpolation to 600 samples, contact labels
and feature extraction. Only structural failures are excluded from training.
For each of 139 BPM bins (42 through 180), the columns are ordered by group

1. Smoothed pooled POS
2. Regional POS
3. Chrominance
4. Green
5. Green minus red
6. Green minus blue
7. Green minus half the sum of red and blue

Each contributes square root of mean power, square root of minimum power,
maximum power, square root of mean geometric agreement between halves, then
mean second harmonic power. The raw pooled POS baseline is separate.

The native executable reads a concatenation of fixed records from stdin
(up to 32 MiB), each a little-endian uint64 contact peak followed by 139 × 35
row-major little-endian float64 values. It constructs a unit-height Gaussian
target with sigma 2 BPM and fits one shared vector without intercept by
minimizing the sum of squared errors plus 0.4 times squared coefficient norm.
BloodTorch CPU tensor matmul forms the per-window Gram matrices and right
sides in float32. Blood accumulates in float64, solves by Cholesky and reuses
that factor to correct against the float64 residual until its largest absolute
component is below 1e-10. It fails on nonconvergence. No autograd or GPU.

Stdout is one 35-value float32 CSV row. Save it privately as ranker.csv.
Python packs and reloads the same vector as Hugging Face model.safetensors
(key ranker, shape [35], F32) with checksummed config.json. No Hub access.
The pinned native scorer reloads the row over stdin followed by 600 rows of
nine RGB values. It independently reconstructs features and applies quality
gates. Structural failures stay upstream. Comparison checks the entire JSON
including abstention reason, pooled POS and six-decimal quality.

## Reproduction on macOS arm64

Use a fresh checkout with a private .private directory. Use Python 3.9.6,
[Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26)
(macOS arm64 archive SHA-256
`d057a989731a975d68da322a5cee546b72dff5a0553ae9a7df0bf3cdbe2bf028`),
FFmpeg 9.1 with libx264 and the pinned Python requirements. Verify the
release digest before extraction. Put the extracted compiler on PATH.
The build script checks out BloodTorch 0.5.0 at
`64da953a8965aefc2c86ad137e99f692e350aa66` in private storage and builds
the scorer from a Git archive of `967bde041196558c43c8fbd2262fb5f800494df3`.
Run from repository root.

```sh
umask 077
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r pulse/requirements.txt
git fetch origin qxlsz/pulse-blood
sh pulse-fit/build.sh
python -B pulse-fit/test_fit.py
```

The next commands require separate authorization for the MCD data and terms.
They download participant files. Use only with appropriate permission and
delete the private run directory and checkpoints after verification. Use a
fresh directory for each reproduction. Keep Python assertions enabled.

```sh
mkdir .private/run
cd .private/run
python -B ../../pulse/prepare.py
python -B ../../pulse/cache.py train
python -B ../../pulse-fit/run.py fit --consent
# Record the freeze digest before opening the evaluation splits.
python -B ../../pulse/cache.py test
python -B ../../pulse/stress.py
python -B ../../pulse-fit/run.py check --consent
```

Fit requires exactly the reference development counts and frozen safetensors
digest. Check revalidates the local freeze manifest, including both binaries,
the adapter, model and evaluation code. This detects accidental drift in a
trusted workspace. Rebuilding a binary can change its hash. The strict
comparison may fail across different codecs or numeric libraries.

## CPU run

All 35 coefficients were exactly equal to the local Python refit on each
of three runs. The safetensors bytes matched the SHA-256 in the reference
config. Training used 385 windows from 19 of the 20 development people
(126 AVI, 126 CRF 28, 133 CRF 43). The exported row also reproduced full
Python JSON on all 385 development windows in the pinned Blood CLI.
95 other development windows failed upstream. The local freeze SHA-256
recorded before holdout feature extraction was
`5b396066dfbb46567fa5ec210416b3aa7cf00a04c60c3d2fed31ad9a25706058`.

| Process | Wall seconds, three launches | Maximum RSS, bytes |
| --- | --- | ---: |
| Blood + BloodTorch | 0.0273, 0.0240, 0.0258 | 47,972,352 |
| Python reference | 0.5090, 0.5734, 0.5647 | 118,423,552 |

These are subprocess measurements with macOS time -l over identical packed
input, including startup, imports and I/O. Python also imports the video
stack. Neither row includes the parent or Python preprocessing, which took
1.51 s from cached development regions and aligned contact signals through
packing. Video acquisition, encoding, detection and evaluation are separate.
For context, four separate in-process calls to train.fit on already unpacked
rows took 44.9, 23.0, 5.5 and 10.3 ms. Process totals cannot establish a
solver speedup.

### Locked comparison

The pinned CLI and Python agreed on all 205 structurally valid new windows
and 67 replay windows, including rejection reasons and rounded quality.
35 new and 13 replay windows abstained upstream. The Python aggregates
recomputed with the Blood checkpoint matched the complete frozen results.
Coverage uses every scheduled window, including upstream failures.

| Split and encoding | Accepted by both | Accepted MAE for both, BPM |
| --- | ---: | ---: |
| New AVI | 38/80 | 2.03 |
| New CRF 28 | 17/80 | 6.53 |
| New CRF 43 | 1/80 | suppressed for singleton |
| Replay AVI | 5/16 | 1.80 |
| Replay CRF 28, CRF 43, remux, repeat | 0/16 each | undefined |

All 1,000 control JSON outputs matched across the two implementations for
seeds 9000–9099. Both accepted 21/100 shared-noise windows, zero of 100
each for flat, white, smoothed noise and 36/39/186 BPM interference, and
100/100 each for 60/90/120 BPM with zero MAE. Exact implementation parity
preserves the reference failure modes, including false readings and large
errors under compression. These data do not establish physiological validity.
