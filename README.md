---
language:
- en
datasets:
- kyegorov/mcd_rppg
tags:
- rppg
- computer-vision
- numpy
- research
---

# MirrXor

See the [expanded Pulse v0.3 comparison](pulse/EXPANDED.md) for the latest
local candidate. CRF 28 yield improved, with more large errors on fresh video.
Release remains on hold.

**Current research model** — [MirrXor Pulse 0.3](pulse/README.md) is a
local Python model for consented facial video. The Git branch carries the
source and aggregate evaluation only. To reproduce, change into `pulse/`,
install its requirements and follow the private training steps in the card.
Weights are held locally pending review. Shared noise and compressed video
can still produce false readings. The browser and Space study is deprecated
and retained for historical reference.

After reproducing the frozen run, use the same Python environment from the
repository root and run `python package_pulse.py`. It builds and tests
`.private/MirrXor-Pulse/` locally and refuses to overwrite a prior package.

## Historical experiments

See the [topic roadmap](ROADMAP.md), [v0.2 benchmark](MODEL-v02.md) and [transfer results](training/README.md).
No weights are bundled. Run the training steps below before v0.1 inference.

## Mirror v0.1 model card

Offline experimental pulse estimation from one consenting person's frontal video.
**Raw POS outperformed the fitted model in this small test.** Neither is reliable
for health decisions. Do not use for diagnosis, monitoring, surveillance,
identity recognition or analysis of other people without their informed consent.

## Local inference

Tested on macOS arm64 with Python 3.9.6. Use Python 3.9–3.12 and a trusted
local recording. An authorized local YouTube export works like any other
supported MP4 or WebM. Check rights to the recording and obtain explicit consent
for pulse analysis before passing `--consent`. The flag records no evidence
of permission. The CLI processes only video, with no downloads, uploads, audio,
transcripts, identity matching or stored face crops. Protect the output as
sensitive data and delete it according to your consent agreement.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python mirror.py recording.mp4 --consent > pulse.json
python mirror.py recording.webm --consent --format csv > pulse.csv
```

Use one stationary, well-lit, unobstructed face for at least 20 seconds, ideally
30 fps with minimal compression. The first video stream is decoded by PyAV.
Timestamps are seconds relative to its first presentation timestamp. A trailing
partial window shorter than 19.9 s abstains. End times for the last window
approximate the final frame duration with 1/30 s.
`--weights` defaults to the adjacent `weights.json`.

Illustrative CSV format in beats per minute.

```csv
start_s,end_s,bpm,pos_bpm,quality,reasons
0,20,75,74,0.25,
```

A flat gray WebM produced the following JSON. Abstention leaves both rates
null (empty CSV fields). Multiple reasons are pipe-separated.

```json
[{"start_s":0,"end_s":20,"bpm":null,"pos_bpm":null,"quality":0.0,"reasons":"insufficient_face"}]
```

## Method

OpenCV's bundled frontal Haar cascade redetects faces about every 120 ms.
Exponential box smoothing tracks the forehead and two cheeks between detections.
Fixed rectangles can include hair, eyes and background. The detector can miss
brief appearances or falsely detect another face. No identity continuity is checked.
Each independent 20 s window interpolates regional mean RGB to 30 Hz.
[POS](https://doi.org/10.1109/TBME.2016.2609282) uses 1.6 s sliding
normalization, projection and overlap-add. The baseline takes the strongest
Hann spectral peak at 42–180 BPM on a zero-padded 1 BPM grid.

The fitted model combines six unit-sum power spectra in the order in
`weights.json` (pooled POS, green, green minus red, then three regional POS
signals). Ridge regression with penalty 0.1 and no intercept targets a Gaussian
of width σ = 2 BPM at the reference peak. The highest weighted score wins.
Weights are shared across frequency bins. No pretrained pulse model is used.

Both estimators share gates. Quality is the largest fraction of pooled POS
band power in seven adjacent bins, zero when early gates prevent scoring.
It is **not a probability of accuracy**. Rejections include quality below 0.18,
POS standard deviation below 0.0001, fewer than 15 fps, under 90% face coverage,
gaps over 210 ms, multiple detections, large box shifts or rapid color changes,
abrupt grayscale changes, tiny images or faces, 8-pixel block artifacts and
reported video bitrate below 0.005 bits/pixel/frame. Missing bitrate metadata
disables that last test. Lighting flicker can trigger motion or cut flags.
Periodic motion, edits and compression can still generate confident errors.

## Reproduce training and evaluation

Review the data terms below first. Use private storage outside cloud sync.
The optional preparation step uses curl and FFmpeg with libx264 and libvpx
(tested with FFmpeg 9.1). It downloads six paired recordings from a pinned
dataset revision into ignored `.private/` and creates local transcodes.
Use a fresh directory for those inputs. Delete the private data after testing.
The experiment overwrites `weights.json` and `results.json`. Its console output
contains per-recording values and should stay private.

```sh
. .venv/bin/activate
sh prepare.sh
python experiment.py
python mirror.py .private/demo.mp4 --consent --format csv
python mirror.py .private/blank.webm --consent
```

Letters a–e denote the first five distinct frontal subjects sorted by source key.
Each recording contributes its first eight disjoint 20 s windows. Training
candidates were frontal after-exercise videos a, b, d and b before
exercise. Motion/color gates excluded all windows of a and d. **Only 14
of 32 windows, all from participant b, contributed to fitting.** Held-out
after-exercise participants c and e contributed 16 windows per condition.
The same windows recur across conditions. No personal calibration or future-day
experiment was performed.

Labels are the strongest Hann spectral peak of the independently measured
synchronized contact PPG from `ppg_sync_npy`, interpolated at 30 Hz.
The supplied vectors match video frame counts. We assume 29.9 samples/s
over approximately 180 s. The b before and d AVI headers say 24 fps
despite roughly 5,380 frames over 180 s in capture metadata. The experiment
uses frame index / 29.9 for those two only. Alignment is approximate, with no
manual waveform adjudication. Harmonics or unreliable reference peaks can bias
these errors. The CLI trusts presentation timestamps.

| Held-out input | Accepted | Coverage | POS MAE / RMSE (BPM) | Fitted MAE / RMSE (BPM) |
|---|---:|---:|---:|---:|
| Original AVI | 10/16 | 62.5% | 10.30 / 19.27 | 13.90 / 25.24 |
| H.264 CRF 28 | 10/16 | 62.5% | 26.00 / 29.78 | 26.10 / 29.89 |
| H.264 CRF 43 | 0/16 | 0% | undefined | undefined |

Errors use accepted windows only. See `results.json` for gate counts, which
can overlap. The low bitrate gate was added after seeing failures on CRF 43
(11/16 accepted before gating, fitted MAE 37 BPM). That condition is a
regression check. These exploratory results cannot establish generalization,
fairness across skin tones or cameras, or accuracy on platform exports.
Detector, codec and platform differences may change coverage and weights.

## Rights and provenance

Data credit goes to Egorov et al. (2025),
[Gaze into the Heart](https://arxiv.org/pdf/2508.17924),
[MCD-rPPG dataset and restrictions](https://huggingface.co/datasets/kyegorov/mcd_rppg),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The authors describe consent for study participation and processing.
Their card lists rPPG research and excludes identification and surveillance.
Changes include local re-encoding, windowing, spectral label extraction and
training. No source recordings or reference traces are bundled. Dataset terms
do not confer unrestricted rights to identifiable images. No separate
distribution license for Mirror code or weights has been selected. Obtain
rights clearance before publication. OpenCV provides the face detector under
its bundled third-party terms.
