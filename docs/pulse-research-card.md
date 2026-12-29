---
language:
- en
datasets:
- kyegorov/mcd_rppg
tags:
- rppg
- computer-vision
- research
- safetensors
---

# MirrXor Pulse · expanded v0.3

**Research draft. Publication on hold pending rights, privacy and owner review. No distribution license selected.** This local experiment estimates pulse rate from frontal video of one consenting person. It studies signal recovery and when to abstain. A returned number can be wrong by more than 10 BPM. Even a strong periodic signal can come from lighting or movement.

Do not use for clinical care, diagnosis, health monitoring, screening, identification, surveillance, or decisions about people. Never analyze bystanders or infer consent from face detection.

## What changed

A new fit and revised selection rules produced more usable estimates under moderate compression. On fresh CRF 28 video, the number within 5 BPM rose from 7 to 16 of 64 attempts. Three new readings missed by more than 10 BPM. Across all three conditions, all five fresh errors over 10 BPM occurred where the earlier model abstained. On jointly accepted windows, both versions had the same mean absolute error on original video (0.33 BPM, 21 windows) and CRF 28 (0.57 BPM, seven windows).

## Evaluation

Each person contributed eight consecutive 20-second slots per condition. Fresh evaluation used eight people. Replay used ten previously evaluated people. MAE measures absolute error in BPM on accepted windows only. The within-5 column counts successes over **all** scheduled windows, including abstentions in the denominator. The final column counts accepted errors strictly above 10 BPM.

| Group | Input | Accepted | Within 5 / all | MAE | Over 10 |
|---|---|---:|---:|---:|---:|
| Fresh | Original AVI | 28/64 | 26/64 | 1.04 | 1 |
| Fresh | H.264 CRF 28 | 20/64 | 16/64 | 4.10 | 3 |
| Fresh | H.264 CRF 43 | 2/64 | withheld | withheld | withheld |
| Replay | Original AVI | 42/80 | 40/80 | 1.74 | 2 |
| Replay | H.264 CRF 28 | 29/80 | 22/80 | 7.38 | 7 |
| Replay | H.264 CRF 43 | 3/80 | 1/80 | 15.00 | 2 |

Fresh CRF 43 readings came from only one person. Severe compression leaves too little evidence for an accuracy claim. Adjacent windows and repeated encodings are correlated. Results reflect a small, ordered, post-exercise subset from one dataset and camera view. Generalization across devices, resting states, skin tones and demographic groups remains untested. Structural and signal gates can systematically exclude people and rates.

In synthetic RGB tests, shared noise passed 0/100 fresh and 0/100 replay trials versus 12/100 and 21/100 previously. These tests bypass the face detector. They cannot establish real-world false acceptance rates or resistance to periodic interference.

## Method and provenance

The OpenCV Haar detector locates a face. The model uses forehead and cheek colors, [POS](https://doi.org/10.1109/TBME.2016.2609282), chrominance and green-channel features. A shared 35-coefficient ridge model scores 42–180 BPM with a square-root frequency adjustment. Temporal and spatial checks, signal strength and agreement gates restrict accepted estimates to 55–165 BPM. Face tracking can fail, miss other people or follow the wrong region.

Development used 28 participants with grouped four-fold selection. Structural checks left 518 examples from 27 people (171 original, 171 CRF 28, 176 CRF 43). BloodTorch fit the ranker from scratch against Gaussian targets centered on the dominant contact PPG spectral peak. The training code checks float32 agreement with NumPy. No pretrained pulse weights were used. The benchmark assumes 29.9 Hz for frame indices and synchronized contact samples despite inconsistent video headers. Packet counts alone cannot establish alignment or reference accuracy. Local inference uses presentation timestamps, so benchmark results may differ from CLI output.

Source freeze `21d2a306d88dd301e9beb934a55b049be224c752` precedes evaluation report `4b1502320c52a010da512e871faa747020bd3cec`. Checkpoint SHA-256 is `75dbc54d38d4ca1455b945a98c050fa95cf06a987107691b7cf8311087705940`.

Credit Konstantin Egorov, Stepan Botman, Pavel Blinov, Galina Zubkova, Anton Ivaschenko, Alexander Kolsanov and Andrey Savchenko, [Gaze into the Heart](https://doi.org/10.1145/3746027.3758255) (2025). [MCD-rPPG at the training revision](https://huggingface.co/datasets/kyegorov/mcd_rppg/blob/bf59b3cd1414c2a510d83c3125f16bb87d469ebb/README.md) declares [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes include selection, transcoding, color extraction, windowing, spectral labels and fitting. The [paper §2.1](https://arxiv.org/pdf/2508.17924#page=2) describes study and processing consent. Public distribution of fitted parameters remains under review. No participant recordings or contact signals belong in the package.

## Local research use

A complete verified package requires the expanded config and weights under `checkpoint/`. Source alone cannot run inference. Install the pinned requirements in an isolated environment. Use only trusted local video with explicit informed permission for pulse analysis, stable lighting and at least 20 seconds near 30 fps.

```sh
python candidate.py recording.mp4 --consent
```

The flag records an assertion of permission for this invocation. JSON reports window boundaries, estimated BPM, a same-window POS comparison, quality and rejection reasons. Both rates are null on rejection. Quality summarizes regional spectral power and has no calibrated probability interpretation. Keep inputs and outputs private and delete them according to the consent agreement.
