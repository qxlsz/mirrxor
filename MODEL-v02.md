# MirrXor v0.2 · pretrained facial video pulse benchmark

Local research prototype for one consenting, stationary adult in frontal
video. No diagnosis, monitoring, identification, surveillance, covert
analysis or health decisions. Use only authorized, consented recordings.
Outputs and derived data are sensitive. Keep them private and delete them
when research or permission ends. The consent flag is a user assertion.

## Run offline after setup

From the project root on macOS arm64, tested with Python 3.9.6, CPU PyTorch
2.8.0 and FFmpeg 9.1 with libx264. Reserve about 3 GB for the separate
environment and private benchmark files. Review rights below before fetching.

```sh
umask 077
mkdir -p .private
python3 -m venv .private/env
. .private/env/bin/activate
python -m pip install -r requirements-v02.txt
base=https://raw.githubusercontent.com/zizheng-guo/RhythmFormer/7c9cea2284cecc50e267abefce711a0eb6d72b6e
curl -fSL "$base/PreTrainedModels/PURE_cross_RhythmFormer.pth" -o .private/PURE_cross_RhythmFormer.pth
python -m unittest -v test_mirror check_v02
python mirrxor.py recording.mp4 --consent
```

The separate CLI preserves v0.1. It processes local video only, emits JSON,
and never uploads, downloads, analyzes audio or saves face crops. Each row
has seconds relative to first decoded frame, RhythmFormer `bpm`, `quality`
and `reasons`, with `pos_` fields for the baseline. Null BPM means abstention.
Use at least 20 s at 30 fps. Quality is spectral concentration, not confidence.
A 20 s flat gray clip triggered insufficient_face for both methods.

## Reproduce the benchmark

```sh
python prepare_v02.py
python benchmark_v02.py
```

Preparation retrieves metadata and TAR ranges from a fixed Zenodo record
(about 896 MiB of video prefixes). It skips wrist streams and retains
private caches under ignored `.private/`. Use a private nonsynced directory.
The first 21 s are remuxed without recompression to provide a complete 20 s
window. The benchmark uses only the first window, writes private per-window
records to `.private/records.json` and replaces only `results-v02.json`
among published-format files. Keep console logs local. The published
[plan](protocol-v02.md) and inference files are checked by SHA-256.

The public plan omits prior participant codes. Its checksum was refreshed
after redaction. The original plan SHA-256 was
`7971fbc8a6df3a3f53d3c0a7f6a2fe0bf5128dcb65f11ecffa1bd45affff45d3`.
Both inference file hashes are unchanged.

## Provenance and implementation

[Zou et al., RhythmFormer](https://doi.org/10.1016/j.patcog.2025.111511),
[pinned repository](https://github.com/zizheng-guo/RhythmFormer/tree/7c9cea2284cecc50e267abefce711a0eb6d72b6e).
The repository provides pretrained inference examples and a
[MIT notice](rhythmformer/LICENSE.txt). The vendored model, video_bra and
rrsda modules use local imports, Torch initialization and inference-only
identity drop paths in place of timm. No remote Python execution at runtime.
The PURE-cross checkpoint SHA-256 is
`42a7afdcd711dace8730981f8e5712477717bf1031ea404831915457892e4f7e`.
The CLI checks size and hash, uses CPU weights_only loading, strips the
DataParallel prefix and strictly matches parameters. No fine-tuning.
Used locally following upstream's explicit pretrained inference example.
No independent checkpoint license or training-corpus redistribution
clearance verified. Do not redistribute weights or assume commercial rights.

The [PURE to UBFC configuration](https://github.com/zizheng-guo/RhythmFormer/blob/7c9cea2284cecc50e267abefce711a0eb6d72b6e/configs/infer_configs/PURE_UBFC-rPPG_RHYTHMFORMER.yaml)
indicates PURE training. Checkpoint contents alone cannot establish the
complete training population. [TU Ilmenau's PURE page](https://www.tu-ilmenau.de/en/university/departments/department-of-computer-science-and-automation/profile/institutes-and-groups/institute-of-computer-and-systems-engineering/group-for-neuroinformatics-and-cognitive-robotics/data-sets-code/pulse-rate-detection-dataset-pure)
lists academic access by request. No PURE participant files were requested
or used. EMPD is a distinct dataset from PURE, UBFC
and all prior MCD-rPPG development and test recordings. No identity matching
or cross-dataset person-level verification was performed.

Fixed first detected frontal Haar box per window, enlarged 1.5× and clipped
to the image. Resize RGB to 128×128, nearest-frame resample to 30 Hz,
global z-score within each 20 s window. Four 160-frame BTCHW chunks at
offsets 0, 147, 293 and 440. Standardize each predicted waveform, linearly
crossfade overlaps and take the Hann peak on the same grid as POS.
These windowing and stitching choices differ from upstream evaluation.
The shared structural and POS amplitude screens make the model pipeline
dependent on POS. Both methods may lock onto motion, flicker or harmonics.
A fixed box can lose the face and there is no identity continuity check.

[Feng et al., EMPD Part 1](https://doi.org/10.5281/zenodo.18765701),
Taiyuan University of Technology, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Used excerpts, remuxes, transcodes and derived rates only for local rPPG
research. No participant files bundled. The record describes synchronized
30 Hz RGB and 60 Hz finger oximeter PPG. Video is already compressed.
Counts and container timestamps check nominal alignment only. No independent
capture-clock offset, skipped exposure or physiological lag verification.
Wrist event timing is irrelevant. Contact spectral peaks can also be wrong.

## Audit details

The pinned metadata had 193 unique recording names and 83 distinct participant
IDs. Selection uses the first four **distinct** IDs encountered in Part 1,
one recording per ID. Canonical order stays fixed across all conditions.
This is a convenience sample, with no balancing or randomization.
The benchmark verifies a single ordered digest of the metadata, references
and first 600 demuxed video packets per person. This extra replay check was
added and verified against the actual inputs during the run. The full
46 GB archive hash was not checked. No thresholds were changed.

The gray control and a lossless 20 s repetition of the first face frame
were tested through the CLI. The latter triggered insufficient_signal on
both pipelines. To repeat locally after preparing EMPD, run the following
in the same private environment.

```sh
ffmpeg -v error -y -f lavfi -i color=gray:s=160x120:r=30 -t 20 -c:v libx264 .private/blank-v02.mp4
ffmpeg -v error -y -i .private/sample1.avi -an -vf 'select=eq(n\,0),loop=loop=599:size=1:start=0,setpts=N/(30*TB)' -frames:v 600 -c:v libx264 -crf 0 -preset ultrafast .private/frozen.mp4
python mirrxor.py .private/blank-v02.mp4 --consent
python mirrxor.py .private/frozen.mp4 --consent
```

These checks do not establish abstention under all noise, movement or
compression conditions. The model-only stage on a synthetic window took
3.35 s with four CPU threads. End-to-end cost includes two video decodes
for independent baseline and fixed-crop processing. See the results for
mean first-window inference time, excluding timing validation, model
loading and transcoding. No GPU or external compute was needed.

## Results on four held-out people

**Compression caused large errors even when the gates accepted the window.**
One independent 20 s window per person, repeated across encodes. MAE and
signed estimate minus contact bias are in BPM on accepted windows only.

| Input | POS accepted | POS MAE / bias | RhythmFormer accepted | RhythmFormer MAE / bias |
|---|---:|---:|---:|---:|
| Source AVI | 3/4 (75%) | 0.33 / −0.33 | 3/4 (75%) | 0 / 0 |
| H.264 CRF 28 | 3/4 (75%) | 22.67 / −22.67 | 2/4 (50%) | 28 / +28 |
| H.264 CRF 43 | 0/4 (0%) | undefined | 0/4 (0%) | undefined |

On the three matched source windows, RhythmFormer MAE was 0.33 BPM lower.
The two jointly accepted CRF 28 windows had MAE 34 for POS and 28 for
RhythmFormer (difference −6 BPM). **Both methods missed by more than
10 BPM on both windows.** On those same two people, compression increased
MAE by 33.5 for POS and 28 for RhythmFormer. POS also accepted a third,
accurate CRF 28 window where RhythmFormer abstained for weak signal.
One person failed face coverage on all encodes. The bitrate gate rejected
all four CRF 43 windows. There were no jointly accepted windows across all
three conditions. Reasons can overlap.

[Aggregate metrics](results-v02.json) include coverage, pairwise changes and joint intersections.
Each contact CSV had 4,080 consecutive 60 Hz samples. Maximum timestamp
deviation from nominal 30 Hz over the first 600 frames was 6.66 ms.
Maximum gap was 33.35 ms rounded up. No measurable relative timestamp
shift appeared after encoding. Mean first-window runtime was 28.23 s on
source, 5.98 s at CRF 28 and 4.17 s at CRF 43, including early rejection.
Fourteen tests passed locally. These few spectral peak comparisons on a
1 BPM grid cannot establish superiority, generalization, beat accuracy or
robustness on other people, devices, skin tones or online video.
