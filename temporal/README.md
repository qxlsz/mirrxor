# Temporal ROI experiment

Research only. Follow the [consent and data restrictions](../pulse/README.md).
Do not use readings for decisions about people or for health monitoring.

The [v0.5 hybrid evaluation](HYBRID-RESULTS.md) stopped at grouped FIT.
Neither fixed-coverage rule reduced large misses.

The model sees 20 seconds of RGB means from three face regions at 30 Hz.
Average each triple of frames, normalize by channel mean, form G−R and G−B,
filter to 0.6–3.3 Hz and standardize within the window. Each prediction uses
nine adjacent 10 Hz samples per trace plus a constant. A shared 55 × 16
projection, elementwise square and 16 × 1 readout give 896 trainable scalars.
BloodTorch trains both matrices with 100 full-batch SGD steps at 0.025
on 8192 sampled patches. NumPy prepares inputs and performs inference.
Whole-window normalization and filtering make this an offline model.

## Synthetic pretraining

Only stage **main.blood, build.sh and run.py** from this folder for CUDA.
In an isolated working directory with NumPy, Blood 0.0.25 and the same
Zig 0.13, CUDA_DRIVER and CUBLAS setup as qxlsz/vast-benchmark, use the
pinned BloodTorch tarball (64da953a8965aefc2c86ad137e99f692e350aa66).

```sh
sh build.sh lib.tgz --zig
python -u run.py
```

The output is checkpoint.npz with float32 w and v. The generator uses
seed 1729 for training and 1730 for validation. Each produces 128 simulated
ROI sequences with a pulse, illumination drift, motion and sensor noise.
Targets are clean center-frame pulse samples. Loss is waveform MSE.

## Local CPU and development

From the repository root, use Blood 0.0.26, a checkout of the same
BloodTorch revision and [Python dependencies](../pulse/requirements.txt).
The CPU check compares all final weights with explicit NumPy gradients.

```sh
umask 077
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONPATH=pulse
sh temporal/cpu.sh /path/to/blood-torch
python temporal/check_cpu.py
```

Only after reviewing rights, prepare FIT locally in fresh private storage
with curl and FFmpeg. Keep all caches, logs and weights private and delete
participant artifacts after the experiment. Check the checksum of the
returned synthetic checkpoint against the originating run before use.

```sh
python temporal/prepare_fit.py
python temporal/develop.py fit .private/local --start .private/cpu.npz --consent
python temporal/develop.py score .private/local --consent
python temporal/develop.py fit .private/gpu --start .private/checkpoint.npz --consent
python temporal/develop.py score .private/gpu --consent
```

FIT uses ranks 1–22 except 3 and 5, plus 33–40. Fit four independent
rank-modulo folds and one full model. The training target is a sinusoid
at the frozen contact peak frequency with phase estimated from training
chroma. This proxy discards pulse morphology. Output BPM is the strongest
Hann peak from 30–210 BPM, accepted only within 55–165 BPM with ≥25%
power within ±3 BPM and both half-window peaks within 10 BPM.
Compare against [v0.4](../pulse/V04.md) with its frozen settings and
fold-specific weights. The 35-column features enter only this comparator.
Matched MAEs require at least five participants. Controls use the full
refit on development seeds 0–99. Prior test groups are replay only and
all replay and held-out groups are excluded here.

## CPU results

Native BloodTorch CPU pretraining reduced loss from 0.513424 to 0.186958.
Validation MSE was 0.205067. Native updates matched explicit gradients
(atol 2e−6, rtol 1e−5). Predictions were bit-identical after checkpoint
reload in pretraining, all four folds and the full development refit.
The full refit reduced training MSE from 0.487823 to 0.435236.

The 28 FIT participants contributed 518 usable windows across encodes.
Each row covers 224 attempts. Counts are accepted / within 5 / over 10 BPM.
Matched mean absolute errors use only windows accepted by both models.

| Encode | Structural failures | v0.4 | Temporal | Matched | Matched MAE v0.4 / temporal |
|---|---:|---:|---:|---:|---:|
| Original | 53 | 101 / 95 / 1 | 107 / 101 / 2 | 80 | 0.950 / 0.600 |
| CRF 28 | 53 | 53 / 49 / 3 | 49 / 43 / 5 | 24 | 2.208 / 2.375 |
| CRF 43 | 48 | 4 / 1 / 2 | 15 / 3 / 10 | 1 | suppressed |

The temporal network recovered all 300 positive control rates exactly.
False accepts per 100 were flat 0, white 8, smooth 11, shared 10,
36 BPM 5, 39 BPM 1 and 186 BPM 7. The increase in errors over 10 BPM
(17 versus 6), especially under compression, and false accepts rule out
advancement. These are development diagnostics only.
