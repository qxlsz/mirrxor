---
language:
- en
library_name: numpy
datasets:
- kyegorov/mcd_rppg
tags:
- rppg
- computer-vision
- research
- safetensors
---

# MirrXor Pulse 0.3

**Local research candidate. Publication on hold.** This small fitted model estimates
pulse rate from a single consenting person's frontal video. Use only to study
signal recovery and abstention. Never use for care, diagnosis, monitoring,
surveillance, identification, screening or decisions about people.

**False readings persist.** Spatially correlated random noise passed 21/100
times. H.264 CRF 28 turned three original abstentions into readings on the
new test set. Two missed by over 10 BPM, with a worst error of 44 BPM.
Even original accepted video had a 33 BPM error. Coverage dropped on the
pilot replay. Do not interpret an accepted window as evidence of a pulse.

## Local use

Use a complete model directory with `model.safetensors` and `config.json`.
The source branch excludes weights. Review the scripts before running.
Tested on macOS arm64 with Python 3.9.6. Install dependencies once, then
inference requires no network, account, service or remote code loader.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
shasum -a 256 -c SHA256SUMS
python check.py
python pulse.py recording.mp4 --consent
```

Use a trusted local MP4, AVI, MOV or WebM with explicit informed permission
for pulse analysis, stable light, minimal motion and at least 20 seconds at
approximately 30 fps. The flag confirms your authorization and cannot verify
it. PyAV decodes the first video stream using presentation times. No audio,
uploads or saved face crops. Keep JSON output private and delete it under
your consent agreement. Gaps in recording can skip entire intervals.

Each nonoverlapping 20 s window reports start and end seconds, integer
`bpm`, same-window `pos_bpm`, `quality` and rejection reasons. Both rates
are null on rejection. Quality measures median local power across six
regional POS and chrominance traces, or zero before spectral scoring.
It does not measure the probability of correctness.

## Held-out evaluation

Ten new MCD-rPPG participants, eight adjacent windows each. Each codec uses
the same slots and labels. Both methods use Pulse's acceptance mask, which
depends on both scores. POS takes the largest raw pooled [POS](https://doi.org/10.1109/TBME.2016.2609282)
Hann peak. Values below are accepted-window MAE / RMSE / signed bias in BPM
(estimate minus contact). Repeated windows within people are correlated.

| Input | Accepted | People with output | Pulse | POS | Pulse errors >10 |
|---|---:|---:|---:|---:|---:|
| Original AVI | 38/80 (47.5%) | 9/10 | 2.03 / 7.37 / −0.18 | 4.03 / 11.28 / −2.24 | 2 |
| H.264 CRF 28 | 17/80 (21.25%) | 5/10 | 6.53 / 13.57 / −3.94 | 7.94 / 14.88 / −5.47 | 4 |
| H.264 CRF 43 | 1/80 (1.25%) | 1/10 | withheld | withheld | withheld |

Within 5 BPM inclusive, Pulse scored 36/38 (94.7%) original and 13/17
(76.5%) CRF 28 among accepted windows. POS scored 33/38 and 12/17.
Counting all attempted windows, Pulse returned an estimate within 5 BPM
on 36/80 and 13/80, respectively.

On 14 windows accepted in both original and CRF 28, Pulse MAE rose from
2.57 to 3.57 BPM. POS MAE went from 5.93 to 5.29. Before signal gates,
structural checks alone left 69 original and 68 CRF 28 windows with Pulse
MAE 6.32 and 19.79 versus POS 9.64 and 19.21. Compression can erase any
advantage. See [aggregate results](results.json) for overlapping flags,
intersections and failures. Null error summaries indicate zero or one output.

On the two historical pilot subjects, Pulse and matched POS both averaged
1.80 BPM absolute error on 5/16 original windows. Neither returned any
CRF 28 or 43 readings. Remuxing CRF 28 without stream bitrate and encoding
it again at CRF 18 also yielded 0/16 each. This only tests abstentions.
The earlier pilot accepted 10/16 original and 10/16 CRF 28 windows.
Changes to frame clock, encoding, tracking and selection prevent direct
accuracy comparisons with that pilot.

[Stress tests](controls.json) bypass face detection. Seeds 9000–9099 gave
zero accepts per 100 each for independent white noise, nine-sample smoothed
noise, and 36, 39 and 186 BPM tones. A repeated flat input always abstained.
All 300 positive tones at 60, 90 and 120 BPM were exact. The additional
shared noise case mixes 80% of one region's noise with 20% independent
noise and exposes the false readings above. These are constructed RGB
traces. A synthetic three-stripe video in `check.py` must fail face detection.

## Model and limitations

35 float32 ridge coefficients from scratch, 212 bytes serialized. One local
CLI run including startup on an Apple M5 Max took 6.36 s for about 180 s
of 640×480 AVI. This excludes installation and is a single observation.
A fresh offline environment reproduced the full CLI JSON byte for byte.

OpenCV's installed Haar detector samples about every 240 ms. A smoothed
box gives forehead and two cheek means. Haar can miss other people or lose
track. Structural gates check usable duration, 15 fps minimum, 85% face
availability, gaps over 550 ms, cuts, multiple detections, resolution,
blocking, motion and rapid changes. Samples interpolate to 30 Hz.

After short smoothing, local normalization and clipping, the ranker uses
pooled and regional POS, CHROM, green and green differences. At each
42–180 BPM candidate it combines regional power statistics, agreement
between 10 s halves and harmonic power. The same weights score every bin.
Targets are Gaussian peaks (σ 2 BPM), ridge penalty 0.4, no intercept.
The [frozen implementation](pulse.py) checks amplitude, nearby out-of-band
energy, chroma variation, spatial agreement, temporal support and POS
concentration. Only 55–165 BPM predictions can pass. Bitrate is ignored.

Motion, flicker, scene changes, harmonics, repeated frames and shared color
artifacts can mimic a pulse. The sample is small, ordered, single-view and
post-exercise. No external validation, demographic or skin-tone analysis,
calibration, reference adjudication or deployment claim. Selection favors
certain people and rates. No evidence of fairness across cameras or people.

## Provenance and reproduction

Credit Egorov et al., [Gaze into the Heart](https://arxiv.org/pdf/2508.17924)
and [MCD-rPPG at the pinned revision](https://huggingface.co/datasets/kyegorov/mcd_rppg/blob/bf59b3cd1414c2a510d83c3125f16bb87d469ebb/README.md).
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) permits adaptation
with attribution and indication of changes. The authors describe study and
data processing consent. The card lists pulse research and excludes
identification, surveillance and unvalidated clinical use. Respect privacy
and personality rights separately. Changes comprise selection, transcoding,
color extraction, windowing, spectral labeling and fitting. No recordings,
contact traces, biometric embeddings, external pulse checkpoints or face
detector weights are included. OpenCV supplies its own licensed detector.

Publication requires owner approval, code and weight licensing, review of
consent scope, attribution, privacy and withdrawal procedures. No model
distribution license has been selected. False accepts and poor coverage
also block use beyond exploratory evaluation.

See [prespecified split](PROTOCOL.md) and [freeze hashes](freeze.sha256).
The 32 distinct frontal after-exercise pairs have one synchronized vector
entry per original video packet, verified by count. The raw sensor frequency
in the card is distinct from this aligned vector. Use index / 29.9 s for
both in the benchmark due to inconsistent headers, including 24 fps. Exact
alignment remains uncertain. Labels take the strongest 42–180 BPM Hann
peak of interpolated contact PPG. No subject crosses splits. Development
used only the first 20 designated training people, including grouped
four-fold diagnostics and separate noise seeds. Structural gates left 19
contributors, 126 original, 126 CRF 28 and 133 CRF 43 examples. These
385 examples include repeated content. Final quality gates apply at inference.

After reviewing rights, work in a **fresh private copy**. The commands below
download participant files, create private caches and replace model and
report files. Use curl and FFmpeg with libx264 (tested with 9.1, fast,
four threads). Delete caches and logs when done. Use standard Python without
optimization so integrity checks run. Numerical and codec differences can
change hashes. Evaluation checks the recorded freeze and stops on drift.

```sh
umask 077
python prepare.py
python cache.py train
python train.py
shasum -a 256 -c freeze.sha256
python cache.py test
python stress.py
python evaluate.py
python controls.py
python check.py
```

Training compares the saved and in-memory parameters and all development
predictions. The SHA256SUMS manifest covers the local package only.
