# Respiratory rate from shoulder and upper-chest video during speech

**Recommendation: Hold as an unvalidated hypothesis and run one local Mac + respiratory-belt gate before building models or UI.** Zero open, permissively licensed datasets pair frontal shoulder/upper-chest RGB video, an independent respiratory belt, and spontaneous adult speech. Quiet-rest video baselines achieve sub-1 breath/min error when seated still, but speech introduces asymmetric sawtooth breathing, non-stationary rates (6–16 breaths/min), torso/head sway, and gestures that break standard spectral baselines. Before training any neural estimator or shipping a breathing readout, run the smallest credible Mac + belt feasibility test below using a zero-weight **rigid-motion-compensated inspiratory-onset estimator** on **60 s** windows against an uncompensated **vertical-profile FFT baseline** and a **constant personal median**.

Verified **2026-12-29** using public primary pages, API manifests, READMEs, and license texts only. **No participant media, raw datasets, camera recordings, physical sensors, private data, or model weights were downloaded or accessed.** Machine-readable inventory: [benchmarks.json](benchmarks.json). Runnable pure-Python synthetic stress tests: [estimator.py](estimator.py), [synthetic_eval.py](synthetic_eval.py), [synthetic_results.json](synthetic_results.json), [test_respiration.py](test_respiration.py), the offline asynchronous belt-reference adapter and sync benchmark in [belt_adapter.py](belt_adapter.py), [sync_eval.py](sync_eval.py), [sync_results.json](sync_results.json), and [test_belt_adapter.py](test_belt_adapter.py), plus the new-seed symmetric shoulder-bobbing abstention benchmark in [decoy_eval.py](decoy_eval.py), [decoy_results.json](decoy_results.json), and [test_decoy_abstention.py](test_decoy_abstention.py).

---

## 1. Why speech breaks quiet-rest shoulder and upper-chest video RR

At quiet rest, camera respiratory rate from upper-torso/chest motion is well established: [Bae et al. (2022, *Communications Medicine*)](https://doi.org/10.1038/s43856-022-00102-x) reported **0.78 ± 0.61 breaths/min MAE** across 50 still seated participants using front-facing smartphone upper-torso video, and [Massaroni et al. (2019)](https://doi.org/10.3390/s19122758), [Romano et al. (2021)](https://doi.org/10.3390/s21155126), [Massaroni et al. (2021 review)](https://doi.org/10.1109/JSEN.2020.3023486), [Janssen et al. (2016)](https://doi.org/10.1088/0967-3334/37/1/100), and [Boccignone et al. (`resPyre`, *ACM Computing Surveys* 2025/2026)](https://dl.acm.org/doi/10.1145/3771763) ([GitHub](https://github.com/phuselab/resPyre)) show that simple vertical motion profiles and optical flow work reliably on stationary subjects.

Speech breaks four assumptions of those pipelines simultaneously:

1. **Asymmetric, non-stationary biomechanics.** As reviewed by [Fuchs & Rochet-Capellan (2021, *Annual Review of Linguistics*)](https://doi.org/10.1146/annurev-linguistics-031720-103907), quiet breathing is roughly symmetric (~40% inspiration / ~60% expiration), whereas speech breathing shifts to rapid, brisk inspirations (~0.3–0.6 s) followed by prolonged, controlled, phrase-locked expirations (2–9 s). Breath-group intervals vary widely with syntax and turn-taking, smearing FFT peaks and concentrating energy in 2nd/3rd harmonics.
2. **Window length floor.** MirrXor's 20 s pulse window spans only 2–4 speech breaths at 6–12 breaths/min and gives a 0.05 Hz (**3.0 breaths/min**) Rayleigh spectral resolution. Speech respiration requires **60 s** windows (1.0 breath/min resolution; 6–16 cycles).
3. **In-band conversational motion.** Head nods, torso lean/sway, shoulder shrugs, and gesturing during speech generate 1–15 px vertical shifts inside the 0.10–0.50 Hz respiratory band—5×–50× larger than sub-pixel (~0.1–0.6 px) clavicular/shoulder elevation on a laptop webcam.
4. **Compression & clothing attenuation.** Loose garments hide chest expansion, smooth fabrics lack vertical luminance gradient, and inter-frame H.264/HEVC skip-macroblocks quantize away sub-pixel respiratory ramps (analogous to MirrXor's CRF 28 rPPG collapse in [results-v02.json](../../results-v02.json)).

---

## 2. Paired respiratory-belt benchmarks and terms

**Key finding:** Across public primary sources checked on 2026-12-29, **0 open permissive datasets** (`CC0`/`CC BY 4.0`/`ODC-By`) deliver paired frontal shoulder/upper-chest RGB video + respiratory belt + spontaneous adult speech.

| Dataset | Video & framing | Belt reference | Speech? | Access & commercial/weight terms | Verdict for this question |
|---|---|---|---|---|---|
| **[BP4D+ / V4V](https://www.cs.binghamton.edu/~lijun/Research/3DFE/3DFE_Analysis.html)** · [V4V](https://vision4vitals.github.io/) | 140 (BP4D+) / 179 (V4V; 1,358 clips); 25 fps `1040×1392` Di3D portrait; upper shoulders vary by posture | Biopac MP150 respiration transducer (1,000 Hz in BP4D+; frame-aligned RR in V4V) | **Yes** (spontaneous interview, conversation, joke tasks) | Non-profit academic EULA signed by permanent faculty/researcher; commercial dev & redistribution banned | **Closest gated benchmark** (academic research only; verify chest/shoulder framing & speech task splits) |
| **[StressID](https://project.inria.fr/stressid/)** · [Sensors](https://project.inria.fr/stressid/sensors/) · [Details](https://project.inria.fr/stressid/dataset-composition-details/) · [License](https://project.inria.fr/stressid/files/2025/02/License_StressID_Academic_final.pdf) · [Paper](https://papers.nips.cc/paper_files/paper/2023/file/5f09bfe6730e9627a9f800d01a8ad5cd-Paper-Datasets_and_Benchmarks.pdf) | 720p Logitech QuickCam Pro 9000 upper-body/face RGB; **site says 5 fps / 54 video vs paper §3.2 says 15 fps / 62 video** | BioSignalsPlux piezoelectric chest belt (500 Hz, 16-bit, 65 subjects) | **Yes** (7 × 1-min tasks: Speaking, Reading, Counting, Stroop, Math) | Permanent academic signatory via Inria; excludes commercial model training | **Strong gated benchmark** (5 fps still satisfies Nyquist for 0.1–0.5 Hz; resolve fps/count discrepancy & chest crop if licensed) |
| **[COHFACE](https://www.idiap.ch/en/dataset/cohface/)** · [Zenodo 4081054](https://zenodo.org/records/4081054) | 40 subjects, 160 × 1-min `640×480` 20 fps compressed frontal head-and-shoulders | Thought Technologies BioGraph Infiniti belt (256 Hz) | **No** (quiet seated rest) | Idiap research-only EULA; Zenodo API verified `restricted`, `0` public files | Quiet-rest & compression control only |
| **[MAHNOB-HCI](https://mahnob-db.eu/)** | 27–30 subjects, 61 fps frontal face & upper torso | BioSemi chest respiration belt (256 Hz) | **No** sustained speech (passive viewing) | Academic-only signed EULA; no commercial use or redistribution | Quiet-affect control only |
| **[PhyRec](https://github.com/xizimi/PhyRec-dataset)** | 17 subjects, 30 fps 1080p front/side/top/hand AVI | 50 Hz respiratory belt (`Respi-COM5_sig.npy`) + 50 Hz PPG | **No** (spontaneous quiet & metronome-paced) | Reviewed research-only EULA (repo Apache tag does not cover participant media) | Paced vs spontaneous quiet control only |
| **[LADH](https://github.com/McJackTang/FusionVitals)** · [Paper](https://arxiv.org/pdf/2506.09718) | 21 subjects (11 × 10 consecutive days), 30 fps RGB/IR | 50 Hz abdominal belt + 20 Hz PPG | **No** documented speech | Faculty institutional agreement; commercial needs written permission; deletion clause | Multi-day quiet control only |
| **[MPSC-RR](https://huggingface.co/datasets/justchugh/MPSC-RR)** · [RRPIPs](https://github.com/mxahan/RRPIPS) | 24 adults, 31 clips (5.18 GB; only 6 `front`, 16 `side`, 4 `back`, 5 `lying`), 24–30.1 fps | **Verification catch:** card cites Vernier belt ground truth, but **HF tree & `metadata.json` contain 0 belt/label files** | **No** (regular/slow/fast breathing) | Ungated HF `CC BY 4.0` (human video privacy separate from copyright) | **Excluded as hosted** (missing belt ground truth + no speech) |
| **[SCAMPS](https://github.com/danmcduff/scampsdataset)** · [License](https://raw.githubusercontent.com/danmcduff/scampsdataset/main/LICENSE.txt) | 2,800 synthetic 20 s (600-frame) head-and-shoulders renders | Exact synthetic respiratory waveform | **No** human speech kinematics | `R-UDA v1.0` §§2.1 & 5.5 ban commercial use of trained models ("Results") | Research-only synthetic; 20 s too short & lacks real speech motion/clothing |
| *Boundary checks:* [Columbia ICSL](https://github.com/Columbia-ICSL/data_after_cardio) & [AIR-400](https://github.com/michaelwwan/air-400) | Columbia: **no video** (speech + belt only). AIR-400 ([arXiv:2512.06888](https://arxiv.org/abs/2512.06888)): infant RGB video | Columbia: belt force/rate. AIR-400: visual infant annotations | Columbia: yes. AIR-400: infants | Columbia: MIT repo, recording scope unconfirmed. AIR-400: MIT code | Excluded (missing video or out-of-domain infants) |

---

## 3. Closest baseline and synthetic fixture stress test

### Closest zero-weight baseline vs speech-aware comparator

- **Closest baseline (`vertical_profile_fft` in [estimator.py](estimator.py)):** Mirrors the `profile1D` / Massaroni-style vertical intensity-gradient shift baseline from [resPyre](https://github.com/phuselab/resPyre). Extracts sub-pixel 1D vertical optical-flow displacement across left/right shoulder + upper-chest strips, applies a 0.10–0.50 Hz (6–30 breaths/min) bandpass filter, selects the Hann-windowed DFT peak (0.25 bpm grid), and abstains on low ROI contrast, frozen video, timestamp gaps, excessive frame-step velocity, or spectral concentration < 0.14. Zero weights, milliseconds on Mac CPU.
- **Speech-aware comparator (`compensated_onset_hybrid` in [estimator.py](estimator.py)):** Keeps zero weights, adds (1) subtraction of a rigid common-mode vertical reference ROI (canceling camera shake and rigid head/torso sway), (2) transient unilateral spike clamping + bilateral shoulder Pearson coherence gating (`r ≥ 0.35`), and (3) **asymmetric inspiratory-onset counting** (`60 × (N − 1) / (t_last − t_first)` on brisk positive-slope inspiratory bursts) instead of assuming a stationary sinusoid.
- **Sanity controls:** (1) Constant median predictor (`15.0` bpm quiet / `12.06` bpm speech) and (2) shuffled-reference pairing across trials (verifies the estimator tracks rate variation rather than outputting a narrow constant).

### Synthetic benchmark results (`seed=20261229`, 15 fps, 12 trials/condition, 8 null trials)

Reproduce locally with Python 3.9+ standard library only:

```sh
python3 experiments/respiration/synthetic_eval.py
python3 -m unittest discover -s experiments/respiration -v
```

| Synthetic condition | Window | Const MAE | `vertical_profile_fft` Cov / MAE (>2 bpm) | `compensated_onset_hybrid` Cov / MAE (>2 bpm) | Hybrid Shuffled MAE | What it isolates |
|---|---:|---:|---:|---:|---:|---|
| `quiet_rest` | 60 s | 3.67 | 100% / **0.00** (0%) | 100% / **0.03** (0%) | 5.34 | Both solve stationary quiet sinusoids |
| `quiet_20s_window` | 20 s | 3.67 | 100% / **0.04** (0%) | 100% / **0.10** (0%) | 4.39 | 20 s works only on clean stationary rest |
| `speech_20s_window` | 20 s | 2.73 | 100% / **2.25** (33%) | 100% / **0.18** (0%) | 3.21 | 20 s FFT loses spectral resolution on slow speech |
| `speech_clean` | 60 s | 2.29 | 100% / **1.33** (33%) | 100% / **0.37** (0%) | 3.23 | Pure sawtooth asymmetry degrades FFT; onset tracking fixes it |
| `speech_rigid_sway` | 60 s | 2.18 | 100% / **7.69** (92%) | 100% / **0.40** (0%) | 3.22 | 3× common-mode sway hijacks FFT; rigid subtraction recovers RR |
| `speech_gestures_mild` | 60 s | 2.47 | 100% / **1.66** (33%) | 100% / **1.34** (25%) | 3.27 | Brief unilateral gestures still cause −1.34 bpm undercount bias |
| `speech_heavy_motion` | 60 s | 1.35 | **0% / abstain** | **0% / abstain** | n/a | Honest 100% rejection under continuous erratic shrugs |
| `speech_quantized_codec` | 60 s | 2.13 | 100% / **2.32** (50%) | 92% / **2.47** (73%) | 2.07 | **Failure mode:** coarse quantization/deadzone breaks both (< constant control) |
| `null_rejection` | 60 s | n/a | **0% / abstain** | **0% / abstain** | n/a | 100% rejection on flat, frozen, gap, and zero-motion scenes |

All errors are in breaths/min from [synthetic_results.json](synthetic_results.json). **Important epistemic boundary:** Synthetic patches confirm algorithmic failure modes only—they do not model loose clothing folds, 3D torso rotation, neck-muscle phonation artifacts, or real auto-exposure flicker.

---

## 3b. Offline belt-reference adapter & asynchronous clock-sync stress test (`research-value-loop`)

### Decision record

- **Claim and gap:** Prior synthetic checks in Section 3 evaluated video estimators against an exact analytical BPM on one shared, ideal clock. Real offline belt-plus-video recordings run on **asynchronous device and host clocks** subject to initial epoch offsets, oscillator/nominal-rate drift, mid-session BLE clock resets, missed/ambiguous sync triggers, dropped/frozen/clipped belt spans, and silent nod decoys (Block D). No physical hardware, firmware, Bluetooth/USB transport, or human recordings are tested here; this iteration tests whether an offline gated affine event-clock adapter (`affine_trigger_gated` in [belt_adapter.py](belt_adapter.py)) rejects invalid sync and corrupted belt spans while eliminating drift-induced timing and rate bias relative to naive alignment.
- **Closest alternative (rivals):**
  1. **External open-source prior — Lab Streaming Layer (LSL) / XDF (`pyxdf`):** [Kothe et al. (2025, *Imaging Neuroscience* 3: IMAG.a.136)](https://doi.org/10.1162/IMAG.a.136) and [`xdf-modules/pyxdf`](https://github.com/xdf-modules/pyxdf) synchronize streams via NTP-style UDP clock-offset exchanges and offline linear regression. LSL removes linear *host/computer* clock drift cleanly, **but** requires live LSL outlets and does not bound end-to-end physical sensor-to-camera lag (BLE batch buffering, transducer delay, camera exposure latency), which still requires co-registered physical markers seen by both sensors; exact `pyxdf` piecewise-dejitter internals on specific belt firmware remain untested here.
  2. **Direct naive alignment baselines implemented in [belt_adapter.py](belt_adapter.py):**
     - `naive_start_offset`: anchors belt to video using a single start timestamp/first trigger assuming nominal unit slope (`b = 1.0`), with no withheld-midpoint residual check and no belt gap/span QC.
     - `naive_xcorr_align`: searches a constant lag maximizing Pearson cross-correlation between pooled video motion and belt waveform (explicitly prohibited in [docs/reference-recorder.md](../../docs/reference-recorder.md) because it breaks blinded reference independence and fails under decoys and drift).
- **Value:** Proving rejection precision/recall, rate-error behavior, and decoy interactions offline *before* hardware purchase prevents two costly errors: (1) mistaking dropped-belt undercount bias (`−2.0 bpm`) or nominal-rate skew for video estimator error, and (2) running a 15 fps or 5 fps capture that cannot satisfy a conservative `<= 100 ms` quantization-plus-residual midpoint gate.
- **Decisive evidence (synthetic gate + next physical gate):**
  - *Synthetic gate (tested now, [sync_results.json](sync_results.json)):* `affine_trigger_gated` must achieve 100% rejection on missed triggers and clock resets, 100% clean-window acceptance and 100% corrupt-window rejection on dropped/flat/clipped belt spans, `< 100 ms` midpoint bound and `< 0.1 bpm` belt reference MAE on linear drift up to nominal-rate mismatch, and unbiased belt reference under Block D silent nod decoys.
  - *Next physical gate (untested dependency):* Run the off-body 30 fps Mac + PLUX PZT bench trial (3 × 5 min trials, withheld midpoint bound `<= 100 ms`, 0 gaps `> 100 ms`) before any human recording. If non-rigid symmetric shoulder bobbing cannot be distinguished from breathing on real video without exceeding the Block D `<= 10%` decoy-lock cap, narrow or gate off video RR during active shoulder motion.
- **Decision and bounds:** **Continue to offline decoy-gating refinement or off-body 30 fps Mac + belt bench verification; hold all human, hardware, and model-training claims.** Scope is strictly synthetic fixtures and public sources; zero cameras, participant files, hardware tests, external transfers, paid services, or training.

### Synthetic asynchronous sync benchmark results (`seed=20261229`, 30 fps capture / 15 fps estimator / 50 Hz belt, 4 trials/condition)

Reproduce locally with Python 3.9+ standard library only:

```sh
python3 experiments/respiration/sync_eval.py
python3 -m unittest discover -s experiments/respiration -v
```

| Synthetic condition | `affine_trigger_gated` Rej / Max Timing / Ref MAE / Hyb MAE | `naive_start_offset` Rej / Max Timing / Ref MAE | `naive_xcorr_align` Rej / Max Timing / Ref MAE | What it isolates |
|---|---:|---:|---:|---|
| `clean_async_baseline` (35–65 ppm) | 0% / **8.2 ms** / **0.03** / **0.19** | 0% / 17.8 ms / 0.02 | 0% / 10.4 ms / 0.02 | Clean control: midpoint bound `52.2 ms <= 100 ms`; drift error `18.4 ppm` |
| `clock_drift_moderate_gate` (480–705 ppm, 5×60 s) | 0% / **9.4 ms** / **0.03** / **0.07** | 0% / **194.7 ms** / 0.03 | 0% / **178.9 ms** / 0.04 | Moderate drift breaches 100 ms gate under naive alignment (`5.4 ppm` adapter error); small BPM error hides timing failure |
| `clock_drift_severe_rate_shift` (14k–23k ppm, 6×60 s) | 0% / **12.1 ms** / **0.02** / **0.02** | 0% / **8,075 ms** / **0.43** | 0% / **14,784 ms** / **0.83** (16.7% >2 bpm) | Nominal-rate skew across 8↔24 bpm steps causes multi-second window shift and 24×–46× larger reference MAE under naive sync |
| `clock_reset_nonlinear_jump` (+2.4/+3.8 s or −3.5/−5.0 s) | **100% reject** (2 midpoint, 2 nonmonotonic) | 0% / **5,024 ms** / **0.20** | 0% / **12,005 ms** / **0.38** | Withheld midpoint (`1,553 ms` max residual) + monotonicity gates catch forward and backward clock resets |
| `missed_triggers` (4 distinct trigger faults) | **100% reject** (all 4 fault types caught) | 0% / **143.0 ms** / 0.02 | 0% / **167.7 ms** / 0.02 | Missing midpoint/end burst, dropped tap, or stray tap rejected honestly; naive baselines emit unverified sessions |
| `dropped_belt_spans` (4 clean + 12 corrupt windows) | **75% reject** (**100%** clean kept, **100%** corrupt rejected) / **9.9 ms** / **0.03** / **0.01** | 0% / 80.6 ms / **2.06** (−2.04 bias, 56% >2 bpm) | 0% / 72.3 ms / **2.06** (−2.05 bias, 56% >2 bpm) | Unflagged 250 ms gaps, 14 s dropouts, 12 s frozen ADC spans, and rail clipping induce **−2.0 bpm** reference undercount bias under naive sync |
| `silent_nod_decoy_rigid` (Block D common-mode nods) | 0% / **10.0 ms** / **0.02** / **0.02** (`0%` hyb / `100%` fft decoy lock) | 0% / **103.4 ms** / 0.02 | 0% / **5,900 ms** / **0.12** | Cross-correlation sync fails by **5.9 s** under 0.25–0.28 Hz nods; `vertical_profile_fft` hits `100%` decoy lock (`6.01 bpm` MAE) while `compensated_onset_hybrid` hits `0%` lock (`0.02 bpm`) |
| `silent_nod_decoy_nonrigid_limit` (Block D shoulder bob) | 0% / **11.4 ms** / **0.03** / **5.09** (`16.7%` hyb / `100%` fft decoy lock) | 0% / **101.3 ms** / 0.02 | 0% / 99.5 ms / 0.02 | **Honest limit:** belt adapter remains exact (`0.03 bpm`), but symmetric non-rigid shoulder bobbing absent from the rigid reference ROI breaks `compensated_onset_hybrid` (`5.09 bpm` MAE, `16.7% > 10%` Block D decoy-lock cap) |

All timing values are in ms and all rate errors are in breaths/min from [sync_results.json](sync_results.json).

### Quantified adapter & protocol limits discovered

1. **Camera frame-rate floor for the `<= 100 ms` midpoint gate:** Because `midpoint_bound_ms = max_midpoint_residual_ms + (0.5 / video_fps + 0.5 / belt_hz) * 1000 + marker_uncertainty_ms`, a **5 fps** camera alone carries `115.0 ms` of quantization + marker uncertainty (`> 100 ms`, guaranteed rejection in [test_belt_adapter.py](test_belt_adapter.py)), and a **15 fps** camera (`48.3 ms` uncertainty + up to `~52 ms` realized single-tap quantization residual) sits right on the `100 ms` cliff (`~100.6 ms` false rejections on clean sessions). Capture at **30 fps** (`31.7 ms` uncertainty, `52–63 ms` observed midpoint bounds across all clean conditions) before running the off-body bench gate.
2. **Non-rigid bilateral shoulder decoy blind spot:** `compensated_onset_hybrid` rejects rigid common-mode head/torso nods (`0%` decoy lock, `0.02 bpm` MAE), **but** fails Block D on smooth symmetric non-rigid shoulder bobbing absent from the rigid reference ROI (`5.09 bpm` MAE, `16.7%` decoy lock > `10%` cap). Only an independently trigger-aligned belt reference guarantees Block D exposes this failure instead of masking it.
3. **No hardware, BLE/USB, or human claims:** Synthetic BLE batch jitter (`18–45 ms`), oscillator drift, gaps, and tap impulses verify offline adapter math and rejection logic only. Real belt sensor hysteresis, strap slip, macOS camera exposure-to-PTS offset, USB/BLE packet loss bursts, and human anatomy remain untested until the off-body bench trial runs.

---

## 3c. Symmetric shoulder-bobbing motion abstention & identifiability limits (`research-value-loop`)

### Decision record

- **Claim and gap:** Commit `08b9e43` exposed an honest Block D failure of `compensated_onset_hybrid`: while rigid common-mode head/torso nods were canceled cleanly (`0%` decoy lock, `0.02 bpm` MAE), smooth non-rigid symmetric shoulder bobbing absent from the rigid reference ROI bypassed step/asymmetry clamping and bilateral coherence checks (`5.09 bpm` MAE, `16.7%` decoy lock `> 10%` cap). This iteration evaluates a **predeclared, frozen zero-weight motion-abstention prototype** (`motion_abstention_hybrid` in [estimator.py](estimator.py), frozen `MotionAbstentionConfig`) against `compensated_onset_hybrid` and closest rivals across **3 brand-new synthetic seeds** (`20270107`, `20270214`, `20270321`), comparing matched decoys and genuine breathing at overlapping frequencies (`10–19 bpm`) and quantifying exact accuracy, retained coverage, and identifiability boundaries.
- **Closest alternative (rivals):**
  1. **External literature prior — Periodic ROI scoring & spectral-SNR gating** ([Janssen et al. 2016](https://doi.org/10.1088/0967-3334/37/1/100), [Massaroni et al. 2019](https://doi.org/10.3390/s19122758)/[2021](https://doi.org/10.1109/JSEN.2020.3023486), [`resPyre` Boccignone et al. 2025/2026](https://dl.acm.org/doi/10.1145/3771763)): selects torso/shoulder blocks maximizing periodicity or spectral SNR in `0.10–0.50 Hz`. Because smooth periodic shoulder bobbing exhibits *higher* narrowband periodicity than irregular speech breathing, periodicity-maximizing selection actively locks onto the decoy rather than abstaining.
  2. **Direct implemented comparators in [estimator.py](estimator.py) and [decoy_eval.py](decoy_eval.py):**
     - `compensated_onset_hybrid` (`08b9e43` 3-ROI baseline): rigid-ref subtraction + transient step/asymmetry clamping + bilateral shoulder coherence + onset counting.
     - `amplitude_cap_only` (naive single-gate 3-ROI ablation): adds only a predeclared `0.45 px` bilateral RMS ceiling to `compensated_onset_hybrid`. Catches large-amplitude `08b9e43` bobbing (`0.78 px`) but misses matched-amplitude dual-tone/near-frequency bobbing (`5.16` and `4.77 bpm` MAE) and drops genuine high-amplitude deep breathing to `25%` coverage.
     - `chest_coupled_abstention_hybrid` (closest 4-ROI spatial-coupling rival): extends `motion_abstention_hybrid` with an optional central `upper_chest` (sternum/manubrium) ROI enforcing shoulder-to-chest coherence (`r >= 0.78`) and RMS ratio (`<= 1.65`) instead of a camera-distance-dependent pixel amplitude ceiling. Closes isolated matched-amplitude single-tone and speech-mimic shrug blind spots and preserves `100%` deep-breathing coverage, but collapses to `0%` coverage on attenuated-sternum / apical breathing and still fails on whole-torso coupled heaving.
- **Value:** Proving *both* where predeclared abstention succeeds and where single-camera video becomes mathematically unidentifiable prevents over-trusting a pixel amplitude cap, justifies recording an upper-sternum ROI alongside both shoulders in the Mac bench/pilot framing, and confirms why an independent respiratory belt remains mandatory for Block D verification.
- **Decisive evidence (synthetic gate + next physical gate):**
  - *Synthetic gate (tested now on 3 new seeds `20270107`, `20270214`, `20270321`, [decoy_results.json](decoy_results.json)):* Frozen `motion_abstention_hybrid` must block `100%` of `08b9e43` non-rigid bobbing (quiet and speech) and matched-amplitude dual-tone/near-frequency interference (`0%` decoy lock, `0%` bad emissions `> 2.5 bpm`), retain `100%` coverage and `< 1.0 bpm` MAE on normal genuine quiet/speech breathing at overlapping `10–19 bpm` frequencies and rigid-nod controls, outperform `amplitude_cap_only` on matched-amplitude interference, and verify its exact 3-ROI and 4-ROI identifiability failure boundaries.
  - *Next physical gate (untested dependency):* Pass the off-body 30 fps Mac + PLUX PZT sync bench gate (`<= 100 ms` withheld midpoint bound, `0` gaps `> 100 ms`), then score frozen 3-ROI `motion_abstention_hybrid` and 4-ROI `chest_coupled_abstention_hybrid` side by side on real Block A–D captures (fitted shirt vs loose sweater, normal vs post-walk deep breathing, and deliberate shoulder-bobbing decoys) before any model training or UI work.
- **Decision and bounds:** **Promote `motion_abstention_hybrid` (with optional 4-ROI `upper_chest` logging) over `compensated_onset_hybrid` as the frozen video candidate for the Mac + belt feasibility gate; hold all human, hardware, UI, and model-training claims.** Scope is strictly synthetic fixtures and public sources; zero cameras, participant media, physical sensors, external transfers, paid services, or training.

### Predeclared abstention rules (frozen before new-seed evaluation)

`MotionAbstentionConfig` in [estimator.py](estimator.py) freezes all thresholds from the webcam clavicular kinematics in Section 1.3 (`0.1–0.6 px` normal breathing vs `>= 0.75–15 px` shrugs/bobbing) and first-principles two-tone/correlation geometry:

- **Gate 1 (3-ROI physiological excursion & expiratory speed ceiling):** Abstain if bandpassed pooled shoulder `rms > 0.45 px` or `P95 - P05 > 1.35 px` (`excess_shoulder_excursion`), or 90th-percentile downward (expiratory) velocity `> 1.05 px/s` (`excess_downward_velocity`). Using *downward* speed preserves genuine speech breathing (brisk upward inspiration, slow controlled expiration) while rejecting smooth symmetric bobbing.
- **Gate 2 (symmetric non-harmonic competing periodic motion):** On symmetric waveforms (`up_p90 / down_p90 < 1.55`), abstain (`competing_periodic_motion`) if a non-harmonic secondary Hann spectral peak (`|f2 - f1| >= 3.0 bpm`, excluding `±2.0 bpm` around `2f1, 3f1, f1/2, f1/3`) has power ratio `P2 / P1 >= 0.20` and two-peak concentration `C1 + C2 >= 0.72`.
- **Gate 3 (narrowband onset-vs-spectrum consistency):** On symmetric narrowband signals (`C1 >= 0.45`), abstain (`onset_spectrum_mismatch`) if `|bpm_onset - f1| > 2.0 bpm`, catching beating-induced onset drift even when decoy and breathing frequencies sit within the 60 s Hann mainlobe (`< 3 bpm`).
- **Optional 4-ROI spatial coupling (`upper_chest` provided):** Replaces the pixel amplitude ceiling (Gate 1) with rigid-compensated shoulder-to-chest Pearson coherence `>= 0.78` (`shoulder_chest_decoherence`) and `rms_shoulders / rms_chest <= 1.65` (`shoulder_chest_ratio_excess`), while keeping Gates 2–3.

### New-seed matched-decoy & overlapping-frequency benchmark (`seeds=20270107, 20270214, 20270321`, 12 trials/condition, 60 s, 15 fps)

Reproduce locally with Python 3.9+ standard library only:

```sh
python3 experiments/respiration/decoy_eval.py
python3 -m unittest discover -s experiments/respiration -v
```

| Synthetic condition (new seeds) | `compensated_onset_hybrid` Cov / MAE (Lock) | `amplitude_cap_only` Cov / MAE (Lock) | `motion_abstention_hybrid` (3-ROI) Cov / MAE (Lock) | `chest_coupled_abstention_hybrid` (4-ROI) Cov / MAE (Lock) | What it isolates |
|---|---:|---:|---:|---:|---|
| `genuine_quiet_overlap_freq` (`13.6–18.8` bpm) | 100% / **0.02** | 100% / **0.02** | 100% / **0.02** | 100% / **0.02** | Zero coverage/MAE loss on genuine quiet breathing at decoy frequencies |
| `genuine_speech_overlap_freq` (`9.9–17.1` bpm + sway) | 100% / **0.78** | 100% / **0.78** | 100% / **0.78** | 100% / **0.78** | Zero coverage/MAE loss on asymmetric speech breathing at overlapping frequencies |
| `genuine_rigid_nod_control` (`10.2–22.5` vs `14.7–17.4`) | 100% / **0.02** (0%) | 100% / **0.02** (0%) | 100% / **0.02** (0%) | 100% / **0.02** (0%) | Rigid common-mode head/torso nods remain accurately recovered (`0%` lock) |
| `genuine_deep_breathing_high_amp` (`0.64–0.80` px) | 100% / **0.03** | **25%** / 0.03 | **25%** / 0.03 | **100%** / **0.03** | **Tradeoff 1:** pixel-amplitude ceiling falsely abstains on deep/close-camera breathing; 4-ROI retains `100%` |
| `genuine_apical_weak_chest` (`0.25–0.35×` chest) | 100% / **0.02** | 100% / **0.02** | **100%** / **0.02** | **0%** / abst | **Tradeoff 2:** attenuated sternum / loose sweater breaks 4-ROI coverage; 3-ROI retains `100%` |
| `decoy_08b9e43_nonrigid_bob` (`0.78` px, quiet) | 100% / **4.83** (8%) | **0%** / abst (0%) | **0%** / abst (0%) | **0%** / abst (0%) | Directly fixes `08b9e43` non-rigid bobbing across all 3 new seeds |
| `decoy_speech_nonrigid_bob` (`0.78` px, speech) | 100% / **4.71** (**75%**) | **0%** / abst (0%) | **0%** / abst (0%) | **0%** / abst (0%) | Blocks non-rigid shoulder bobbing during active speech (`75% -> 0%` lock) |
| `decoy_matched_amp_distinct_freq` (`0.38` px bob) | 100% / **5.16** (0%) | 100% / **5.16** (0%) | **0%** / abst (0%) | **0%** / abst (0%) | Gate 2/3 separates 3-ROI prototype from naive `amplitude_cap_only` (`5.16 bpm` fail) |
| `decoy_matched_amp_near_freq` (`1.6–2.4` bpm apart) | 100% / **4.77** | 100% / **4.77** | **0%** / abst | **0%** / abst | Gate 3 catches beating drift inside `< 3 bpm` frequency overlap; `amplitude_cap_only` fails |
| `decoy_matched_amp_dominant_overlap` (`0.38` vs `0.10` px) | 100% / **6.81** (**50%**) | 100% / **6.81** (**50%**) | **58%** / **5.72** (**50%**) | **0%** / abst (0%) | **3-ROI limit:** dominant matched-amp isolated bob looks like a clean sinusoid; 4-ROI catches `100%` |
| `decoy_asymmetric_shrug_speech_mimic` (sawtooth shrug) | 100% / **6.53** (**58%**) | 100% / **6.53** (**58%**) | **100%** / **6.53** (**58%**) | **0%** / abst (0%) | **3-ROI limit:** asymmetric shrugs mimic speech kinematics; 4-ROI catches `100%` via sternum decoupling |
| `decoy_coupled_torso_heave_limit` (`0.92×` chest coupled) | 100% / **6.04** (**75%**) | 100% / **6.04** (**75%**) | **83%** / **5.64** (**75%**) | **83%** / **5.64** (**75%**) | **Fundamental 4-ROI limit:** matched-amp whole-torso heave fools **all** camera-only estimators |

All errors are in breaths/min from [decoy_results.json](decoy_results.json). Per-seed audit confirms identical retention (`100%` on `genuine_quiet_overlap_freq` and `genuine_speech_overlap_freq`) and `100%` abstention on `decoy_08b9e43_nonrigid_bob` and `decoy_matched_amp_distinct_freq` independently on each of the 3 new seeds (`20270107`, `20270214`, `20270321`).

### Explicit identifiability limits

1. **3-ROI single-tone & waveform-mimic non-identifiability:** Observing only `(left_shoulder, right_shoulder, rigid_ref)` after rigid subtraction yields $\tilde{y}_L = r + b + \epsilon_L$, $\tilde{y}_R = \alpha r + \beta b + \epsilon_R$. Whenever an isolated non-rigid shoulder bob $b(t)$ matches genuine breathing in amplitude (`~0.35–0.42 px`), bilateral symmetry, and in-band frequency (`13–19 bpm`) while breathing is shallow (`decoy_matched_amp_dominant_overlap`: `50%` lock, `5.72 bpm` MAE), or uses sawtooth shrug kinematics matching speech breathing (`decoy_asymmetric_shrug_speech_mimic`: `58%` lock, `6.53 bpm` MAE), **no 3-ROI estimator can separate decoy from genuine breathing above chance without collapsing genuine coverage.**
2. **3-ROI pixel-amplitude vs deep-breathing coverage tradeoff:** Pixel displacement scales inversely with camera distance and rises during deep post-walk breathing (`genuine_deep_breathing_high_amp`, `0.64–0.80 px`). Fixed pixel ceilings (`rms <= 0.45 px`) cut retained coverage to `25%` on genuine deep breathing; calibrating in normalized inter-ocular / shoulder-width units on real video may reduce camera-distance sensitivity but cannot resolve true deep clavicular effort from large shrugs.
3. **4-ROI sternum-attenuation / loose-garment tradeoff:** Adding a central `upper_chest` ROI closes isolated single-tone and speech-mimic shoulder decoys (`0%` lock) and restores `100%` coverage on deep breathing, **but** collapses to `0%` coverage when clothing hides sternum motion or breathing is predominantly apical (`genuine_apical_weak_chest`).
4. **Fundamental single-camera 4-ROI non-identifiability:** When a voluntary motion decoy couples shoulders and upper chest together (`decoy_coupled_torso_heave_limit`, `0.92×` coupling, matched amplitude, overlapping frequency), **even 4-ROI spatial coupling fails identically to 3-ROI (`75%` decoy lock, `5.64 bpm` MAE).** Passive monocular RGB video cannot verify pulmonary airflow against coordinated voluntary ribcage/torso heaving; an independent respiratory belt (or airflow sensor) remains mandatory for Block D ground truth and real-world feasibility gating.

---

## 3d. Facial rPPG-derived respiratory modulation & cross-cue disagreement veto (`research-value-loop`)

> **Prospective protocol & execution audit:** Hypotheses (H1–H6), candidate estimators, 10 synthetic belt-aligned scenarios, frozen thresholds, and predictions were locked in Commit `fbf51e5` ([../ppg_respiration/protocol.py](../ppg_respiration/protocol.py)) **prior** to running any benchmark. All results below come from running the frozen protocol unchanged (`seeds=20270405, 20270512, 20270619`, 120 trials) in [../ppg_respiration/results.json](../ppg_respiration/results.json).

### Decision record

- **Claim and gap:** Prior sprints (`08b9e43` and `2bd6e83`) showed that zero-weight optical motion breathing estimators (`compensated_onset_hybrid`, 3-ROI `motion_abstention_hybrid`, and 4-ROI `chest_coupled_abstention_hybrid`) lock onto whole-torso coupled heaving and matched-amplitude/sawtooth symmetric shoulder decoys in up to **75% of synthetic cases** (`5.09–6.53 breaths/min` MAE). Passive optical motion cannot distinguish voluntary coupled ribcage/shoulder motion from pulmonary airflow. This iteration prospectively tests whether **facial rPPG-derived respiratory modulations** — **RIIV** (respiratory-induced intensity variation), **RIAV** (pulse amplitude variation), and **RSA / RIFV** (pulse-interval / respiratory sinus arrhythmia modulation) — extracted from the same frontal camera feed can break optical motion decoy non-identifiability via a **cross-cue disagreement-veto fusion estimator**, and maps exact failure boundaries where rPPG modulation itself fails (ambient/screen flicker at 0.25 Hz, low-SNR facial pulse, suppressed RSA, bradycardic beat-Nyquist cardiac-harmonic aliasing, and shared sway-coupled chromatic lighting).
- **Closest rival:**
  1. **External literature priors:**
     - **PPG-derived respiration taxonomy & Smart Fusion:** [Charlton et al. (2016, *Physiological Measurement* 37:610)](https://doi.org/10.1088/0967-3334/37/4/610) and [Charlton et al. (2018, *IEEE Rev. Biomed. Eng.* 11:2–20)](https://doi.org/10.1109/RBME.2017.2763681) formalize RIIV, RIAV, and RIFV (RSA) extraction from PPG; [Karlen et al. (2013, *IEEE TBME* 60:1946–1953)](https://doi.org/10.1109/TBME.2013.2246160) introduced Smart Fusion combining RIIV/RIAV/RIFV with inter-cue agreement gating; [Wang et al. (2017, *IEEE TBME* 64:1479–1491)](https://doi.org/10.1109/TBME.2016.2609282) introduced Plane-Orthogonal-to-Skin (POS) chrominance pulse extraction for webcam rPPG; [Poh et al. (2011)](https://doi.org/10.1109/TBME.2010.2086456), [Tarassenko et al. (2014)](https://doi.org/10.1093/bja/aeu124), and [van Gastel et al. (2016)](https://doi.org/10.1088/0967-3334/37/12/2085) evaluated non-contact camera rPPG respiration. *Primary-source boundary:* Literature citations frame the mechanism and taxonomy; no external datasets, codebases, or participant media are imported or evaluated here.
     - **Remaining contribution tested here:** No claim of inventing RIIV/RIAV/RSA or Smart Fusion; this study tests a specific engineering question for MirrXor's offline feasibility gate — whether adding a zero-weight cross-cue disagreement veto between facial rPPG consensus and `2bd6e83` optical motion closes whole-torso and symmetric-shoulder Block D decoy locks on belt-aligned synthetic fixtures, and quantifies its exact failure modes (0.25 Hz chromatic flicker, low pulse SNR, suppressed RSA, bradycardic beat-Nyquist aliasing, and shared sway-coupled lighting).
  2. **Direct implemented comparators (8 pure-stdlib estimators locked in [../ppg_respiration/protocol.py](../ppg_respiration/protocol.py)):**
     - `optical_motion_3roi` (`2bd6e83` frozen 3-ROI `motion_abstention_hybrid`) and `optical_motion_4roi` (`2bd6e83` frozen 4-ROI `chest_coupled_abstention_hybrid`, strongest prior motion-only rival).
     - `rppg_riiv`, `rppg_riav`, `rppg_rsa` (individual facial rPPG respiratory cues).
     - `rppg_consensus` (Charlton/Karlen-style rPPG-only 2-of-3 consensus rival, `|f_i - f_j| <= 2.0 bpm`).
     - `fusion_strict_veto` (primary cross-cue disagreement-veto fusion: requires `optical_motion_3roi` AND `rppg_consensus` valid and agreeing within `<= 2.0 bpm`).
     - `fusion_fallback_veto` (secondary ablation: vetoes disagreement when both are valid, otherwise falls back to the surviving single cue).
- **Value:** Facial rPPG is already extracted on the same frontal camera feed in MirrXor. Determining *before* any Mac/Watch integration or hardware capture whether rPPG + disagreement veto breaks coupled-torso decoy non-identifiability — and quantifying the exact coverage drop under low-SNR pulse and failure under 0.25 Hz chromatic flicker or shared sway-lighting — prevents shipping a brittle heuristic or misattributing rPPG failure modes during the Mac + belt pilot.
- **Decisive evidence (evaluated prospectively against Commit `fbf51e5` locked gates):**
  - **6 of 7 predeclared gates PASSED (`H1`, `H2`, `H3`, `H5`, `H6`, and `runtime_budget`); 1 sub-check of `H4` (`suppressed_rsa_fails_or_abstains`) revealed a genuine signal-processing mechanism** rather than a failure of the consensus/fusion pipeline (details below).
  - **Integration decision:** **HOLD production Mac/Watch integration; promote `fusion_strict_veto` (offline prototype only, strictly NO fallback-to-motion) as a shadow-logged candidate alongside `motion_abstention_hybrid` for the upcoming local Mac + PLUX respiratory-belt feasibility gate.** Rationale:
    1. On synthetic belt-aligned fixtures, `fusion_strict_veto` cuts whole-torso coupled-heave decoy false-accept from **66.7% -> 0.0%** (both 3-ROI and 4-ROI motion locked 66.7%, `5.71 bpm` MAE) and symmetric shoulder shrug false-accept from **83.3% -> 0.0%** (3-ROI motion locked 83.3%, `6.52 bpm` MAE), while retaining **100% coverage and 0.021 bpm MAE** across clean resting `8–24 bpm` breathing and blocking **100%** of 0.25 Hz chromatic flicker and bradycardic beat-Nyquist aliasing errors.
    2. However, **three hard real-world barriers prohibit production Mac/Watch integration before physical Mac + belt validation**: (a) `fusion_strict_veto` drops to **0% coverage** whenever webcam facial rPPG SNR falls below `3.0 dB` (which happens frequently under H.264 compression, dim lighting, or facial motion — and `low_snr_pulse_plus_torso_decoy` proves falling back to motion immediately re-opens `83.3%` decoy lock!), (b) **shared-frequency sway-coupled chromatic lighting** still defeats even `fusion_strict_veto` (**91.7% false-accept**, `6.31 bpm` MAE) because 2-of-3 rPPG consensus (RIIV + RIAV) locks onto the same frequency as optical motion, and (c) real webcam facial pulse SNR, skin-tone/auto-exposure interaction, and human respiratory-cardiac coupling remain untested without real Mac + belt data.
- **Bounds:** Strictly isolated pure-stdlib prototype under [../ppg_respiration/](../ppg_respiration/); zero modifications to production Mac/Watch code or locked ratchet files (`freeze-v02.sha256`); zero physical cameras, participant data, external transfers, paid compute, or Hub releases.

### Synthetic belt-aligned benchmark results (`seeds=20270405, 20270512, 20270619`, 12 trials/scenario, 120 trials, 60 s, 30 fps RGB / 15 fps motion / 50 Hz belt)

Reproduce locally with Python 3.9+ standard library only (numpy-free):

```sh
python3 experiments/ppg_respiration/benchmark.py
python3 -m unittest discover -s experiments/ppg_respiration -v
```

| Synthetic scenario (belt-aligned) | `optical_motion_3roi` Cov / MAE (FA) | `optical_motion_4roi` Cov / MAE (FA) | `rppg_riiv` Cov / MAE (FA) | `rppg_riav` Cov / MAE (FA) | `rppg_rsa` Cov / MAE (FA) | `rppg_consensus` Cov / MAE (FA) | `fusion_strict_veto` Cov / MAE (FA) | `fusion_fallback_veto` Cov / MAE (FA) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `clean_resting_8_24_bpm` | 100% / **0.015** | 100% / **0.015** | 100% / **0.067** | 100% / **0.068** | 100% / **0.062** | 100% / **0.049** | 100% / **0.021** | 100% / **0.021** |
| `whole_torso_sway_heave_decoy` | 67% / **5.705** (**67%**) | 67% / **5.705** (**67%**) | 100% / **0.049** (0%) | 100% / **0.073** (0%) | 100% / **0.049** (0%) | 100% / **0.034** (0%) | **0%** / abst (**0%**) | 33% / 0.043 (0%) |
| `symmetric_shoulder_shrug_decoy` | 100% / **6.521** (**83%**) | 0% / abst (0%) | 100% / **0.081** (0%) | 100% / **0.085** (0%) | 100% / **0.080** (0%) | 100% / **0.054** (0%) | **0%** / abst (**0%**) | 0% / abst (0%) |
| `screen_flicker_025hz_achromatic` | 100% / **0.010** (0%) | 100% / **0.010** (0%) | 100% / **5.480** (**100%**) | 100% / **0.078** (0%) | 100% / **0.073** (0%) | 100% / **0.059** (0%) | 100% / **0.036** (**0%**) | 100% / **0.036** (0%) |
| `screen_flicker_025hz_chromatic` | 100% / **0.008** (0%) | 100% / **0.008** (0%) | 100% / **5.211** (**100%**) | 100% / **5.211** (**100%**) | 100% / **0.065** (0%) | 100% / **5.210** (**100%**) | **0%** / abst (**0%**) | 0% / abst (0%) |
| `low_snr_facial_pulse` (`−5.57 dB`) | 100% / **0.012** | 100% / **0.012** | 75% / **5.168** | **0%** / abst | **0%** / abst | **0%** / abst | **0%** / abst | 100% / 0.012 |
| `suppressed_rsa_clean_breathing` | 100% / **0.021** | 100% / **0.021** | 100% / **0.061** | 100% / **0.063** | 83% / **1.100** | 100% / **0.056** | 100% / **0.029** | 100% / **0.029** |
| `cardiac_harmonic_aliasing_bradycardia` | 100% / **0.014** (0%) | 100% / **0.014** (0%) | 100% / **0.064** (0%) | 100% / **6.071** (**100%**) | 100% / **6.008** (**100%**) | 100% / **6.039** (**100%**) | **0%** / abst (**0%**) | 0% / abst (0%) |
| `low_snr_pulse_plus_torso_decoy` (`−6.08 dB`) | 83% / **5.708** (**83%**) | 83% / **5.708** (**83%**) | 100% / **4.857** (**42%**) | **0%** / abst (0%) | **0%** / abst (0%) | **0%** / abst (0%) | **0%** / abst (**0%**) | 83% / **5.708** (**83%**) |
| `shared_sway_chromatic_lighting_limit` | 92% / **6.356** (**92%**) | 92% / **6.356** (**92%**) | 100% / **6.396** (**100%**) | 100% / **6.417** (**100%**) | 100% / **0.097** (0%) | 100% / **6.406** (**100%**) | 92% / **6.314** (**92%**) | 100% / **6.443** (**100%**) |

All rates are in breaths/min and `FA` is decoy/artifact false-accept rate (`decoy_false_accept_rate` in [../ppg_respiration/results.json](../ppg_respiration/results.json)). Per-seed audit across all 3 fresh seeds (`20270405`, `20270512`, `20270619`) confirms `100%` clean coverage (`< 0.25 bpm` MAE) and `0%` false-accept for `fusion_strict_veto` on whole-torso heave, symmetric shoulder shrugs, chromatic 0.25 Hz flicker, and bradycardic aliasing independently on every seed.

**Measured pure-stdlib runtime per 60 s window (Python 3.9.6, numpy-free, 120 windows):**

| Estimator | Mean runtime (ms) | P95 runtime (ms) | Budget (`<= 250 ms`) |
|---|---:|---:|---|
| `rppg_riiv` | **17.39** | 82.77 | PASS |
| `rppg_rsa` | **58.46** | 256.51 | PASS |
| `rppg_riav` | **59.12** | 256.22 | PASS |
| `rppg_consensus` | **77.50** | 290.65 | PASS |
| `optical_motion_3roi` | **78.01** | 293.62 | PASS |
| `optical_motion_4roi` | **84.42** | 287.24 | PASS |
| `fusion_strict_veto` | **155.52** | 519.46 | PASS |
| `fusion_fallback_veto` | **155.52** | 519.46 | PASS |

### Explicit rPPG-derived respiratory failure modes & limits discovered

1. **Ambient/screen flicker at 0.25 Hz (achromatic vs chromatic hierarchy):**
   - **Raw green `rppg_riiv` fails 100%** under *both* uniform achromatic flicker (`5.48 bpm` MAE, `100%` false-accept) and RGB-imbalanced chromatic flicker (`5.21 bpm` MAE, `100%` false-accept) at 0.25 Hz.
   - Under uniform achromatic flicker, Wang et al. (2017) POS chrominance projection cancels common-mode luminance shift on the cardiac pulse, so `rppg_riav` (`0.078 bpm`), `rppg_rsa` (`0.073 bpm`), `rppg_consensus` (`0.059 bpm`), and `fusion_strict_veto` (`0.036 bpm`) all succeed.
   - Under **chromatic + auto-exposure gain flicker** at 0.25 Hz, RGB imbalance and multiplicative gain corrupt `rppg_riav` (`5.21 bpm`, `100%` false-accept), causing RIIV + RIAV to outvote clean `rppg_rsa` (`0.065 bpm`) inside 2-of-3 `rppg_consensus` (`5.21 bpm`, `100%` false-accept). `fusion_strict_veto` blocks **100%** of those false emissions by detecting cross-cue disagreement with optical motion.
2. **Low-SNR facial pulse (`−5.57` to `−6.08 dB` cardiac POS SNR):**
   - Without a cardiac SNR gate, raw `rppg_riiv` emits noise peaks on `75–100%` of windows (`4.86–5.17 bpm` MAE, `41.7–83.3%` bad emissions).
   - Cardiac-SNR-gated `rppg_riav`, `rppg_rsa`, and `rppg_consensus` honestly abstain (`0%` coverage, `0%` bad emissions).
   - `fusion_strict_veto` also drops to `0%` coverage — a deliberate safety cost proved necessary by `low_snr_pulse_plus_torso_decoy`, where `fusion_fallback_veto` fell back to optical motion and suffered **83.3% decoy lock (`5.71 bpm` MAE)** while `fusion_strict_veto` stayed at **0% false-accept**.
3. **Suppressed RSA — honest H4 falsification (`30 fps` quantization floor + AM-to-PM leakage):**
   - Predeclared gate `H4.suppressed_rsa_fails_or_abstains` predicted `rppg_rsa` would abstain (`<= 35%` coverage) or exceed `2.5 bpm` MAE when physiological RSA is suppressed (`<= 2.5 ms` IBI swing). Instead, `rppg_rsa` degraded 18× vs baseline (`0.062 -> 1.100 bpm` MAE, `83.3%` coverage, `16.7%` bad emissions `> 2.5 bpm`) without triggering our `5.0 ms` RMS abstention gate.
   - Root-cause diagnosis verified in unit tests ([../ppg_respiration/test_ppg_respiration.py](../ppg_respiration/test_ppg_respiration.py)): (a) on a 30 fps asymmetric (dicrotic-notch) pulse wave, beat-to-frame parabolic peak quantization produces an apparent `~7–8 ms` IBI RMS floor (`> 5.0 ms`), so when RIAV is absent (`riav_depth = 0`) and RSA is suppressed, `rppg_rsa` still passes the `5.0 ms` gate and emits a spurious frame-to-HR beat frequency (`> 3 bpm` error); (b) when RIAV is intact (`24%` depth), respiratory amplitude slope $A'(t)$ physically shifts systolic peak locations (AM-to-PM coupling), leaking respiratory phase into peak timing. Meanwhile, `rppg_consensus` (`100%` cov, `0.056 bpm` MAE) and `fusion_strict_veto` (`100%` cov, `0.029 bpm` MAE) both passed cleanly via RIIV + RIAV.
4. **Bradycardic cardiac-harmonic / beat-rate Nyquist aliasing (`HR = 40.5–45.5 bpm`, `RR = 23.5–25.5 bpm > HR/2`):**
   - Beat-sampled `rppg_riav` (`6.07 bpm` MAE) and `rppg_rsa` (`6.01 bpm` MAE) fold across $f_{\text{HR}}/2$ onto $f_{\text{HR}} - f_{\text{resp}}$ (`100%` aliased false-accept), outvoting unaliased 30 fps `rppg_riiv` (`0.064 bpm`) inside `rppg_consensus` (`6.04 bpm` MAE, `100%` false-accept). `fusion_strict_veto` catches the disagreement against 15 fps optical motion (`0.014 bpm`) and blocks **100%** of aliased emissions (`0%` false-accept).
5. **Fundamental shared-confounder failure boundary (`shared_sway_chromatic_lighting_limit`):**
   - When a voluntary whole-torso sway decoy (`14.5–17.3 bpm`) simultaneously induces chromatic + exposure-gain lighting shift on the face at the exact same frequency, optical motion (`91.7%` lock) and 2-of-3 `rppg_consensus` (RIIV + RIAV, `100%` lock) agree on the wrong frequency — defeating even `fusion_strict_veto` (**91.7% false-accept**, `6.31 bpm` MAE). Notably, standalone `rppg_rsa` remained anchored to true breathing (`0.097 bpm` MAE, `0%` lock) because chromatic illumination does not directly alter cardiac beat timing, revealing a fundamental design tension: requiring RSA agreement would close chromatic shared-mode confounders but collapse coverage in older/low-HRV subjects with suppressed RSA.
6. **Epistemic boundary:** All numbers above are synthetic belt-aligned fixtures only. Real facial rPPG under macOS auto-exposure, H.264 compression, varied skin tones, facial expression/speech motion, and true cardiopulmonary phase variability remains untested until the local Mac + PLUX respiratory-belt feasibility gate runs.

---

## 3e. Background/ambient spill reference veto & multi-ROI spatial coherence (`research-value-loop`)

> **Prospective protocol & execution audit:** Hypotheses (`BG-H1`–`BG-H5`), candidate mitigations (`fusion_bg_ref_veto`, `fusion_multi_roi_veto`, `fusion_bg_multi_roi_strict_veto`), 11 synthetic belt-aligned scenarios (132 new trials on fresh seeds `20270703`, `20270810`, `20270917`, extending the frozen 120-trial `865f6cf` suite to 252 trials), frozen thresholds, and prospective predictions were locked in Commit `88ccd67` ([../ppg_respiration/bg_veto_protocol.py](../ppg_respiration/bg_veto_protocol.py)) **before** implementing estimators or running any benchmark. All results below come from running the frozen Commit-1 protocol unchanged in [../ppg_respiration/bg_veto_results.json](../ppg_respiration/bg_veto_results.json).

### Decision record

- **Claim and gap:** Commit `865f6cf` (§3d) achieved **0% false-accept** on whole-torso sway/heave decoys and symmetric shoulder shrugs via `fusion_strict_veto`, **but** exposed a **91.7% false-accept failure mode** under shared sway-chromatic lighting (`shared_sway_chromatic_lighting_limit`), where torso sway co-oscillating with flickering or spatially uneven chromatic light drives both optical torso motion and 2-of-3 facial rPPG consensus (`RIIV + RIAV`) to the identical decoy frequency. This iteration prospectively tests whether two complementary pure-stdlib camera-only mitigations — (1) a **candidate-locked static background/wall spill reference veto** and (2) a **3-ROI (`forehead`, `left_cheek`, `right_cheek`) facial spatial phase & specular-gradient coherence check**, plus their **combined strict veto** — close this shared sway-lighting failure mode across background spill levels (`0%`, `2%`, `10%`, `30%`) and static uneven lighting with sway, without degrading clean `8–24 bpm` coverage/MAE, `0%` torso/shrug decoy safety, low-SNR abstention, or pure-stdlib runtime.
- **Closest rival:**
  1. **External literature priors:** Background/ambient ROI reference subtraction and adaptive illumination cancellation for rPPG are established in [Li et al. (2014, *CVPR*, NLMS background illumination rectification)](https://doi.org/10.1109/CVPR.2014.543), [de Haan & Jeanne (2013, *IEEE TBME*, CHROM)](https://doi.org/10.1109/TBME.2013.2266196), and [Wang et al. (2017, *IEEE TBME*, POS & spatial subspace rotation / multi-ROI rPPG)](https://doi.org/10.1109/TBME.2016.2609282); multi-ROI facial spatial coherence and SNR weighting appear in [Kumar et al. (2015, *Biomed. Opt. Express*, DistancePPG)](https://doi.org/10.1364/BOE.6.001565) and [Lam & Kuno (2015, *ICCV*, multi-patch rPPG)](https://doi.org/10.1109/ICCV.2015.415). *Primary-source boundary:* Literature citations anchor the illumination-cancellation and multi-ROI coherence mechanisms; no external datasets, codebases, or participant media are imported or evaluated here.
  2. **Remaining contribution tested here:** No claim of inventing background illumination referencing or multi-ROI rPPG; this study resolves a specific engineering validity gap in MirrXor's offline feasibility prototype — quantifying the exact dose-response (`0%`, `2%`, `10%`, `30%` wall spill), static-uneven-lighting separation, clean dim/bright wall invariance, runtime overhead, and fundamental `0%`-spill uniform-illumination identifiability limit when adding background spill veto and multi-ROI spatial coherence strictly on top of `fusion_strict_veto`.
  3. **Direct implemented comparators (7 pure-stdlib estimators locked in [../ppg_respiration/bg_veto_protocol.py](../ppg_respiration/bg_veto_protocol.py)):**
     - `optical_motion_3roi`, `optical_motion_4roi`, `rppg_consensus`, and `fusion_strict_veto` (frozen `865f6cf` baselines).
     - `fusion_bg_ref_veto` (`fusion_strict_veto` + candidate-locked background/wall spill SNR & zero-lag face correlation veto).
     - `fusion_multi_roi_veto` (`fusion_strict_veto` + 3-ROI `forehead`/`left_cheek`/`right_cheek` spatial phase spread, pairwise correlation, spatial-gradient ratio, and chromatic-dispersion veto).
     - `fusion_bg_multi_roi_strict_veto` (combined strict veto enforcing both checks).
- **Value:** Distinguishing ambient wall spill (flickering display/lamp) from static uneven lighting with sway — and proving exactly where camera-only cues still collapse (`0%` spill spatially uniform face-only illumination + sway) — prevents over-claiming shared-confounder immunity before the Mac + PLUX respiratory-belt bench gate and specifies exact camera framing requirements (including a static background wall patch and 3 facial sub-ROIs).
- **Decisive evidence (evaluated prospectively against Commit `88ccd67` locked gates):**
  - **All 6 of 6 predeclared Commit-1 gates PASSED (`BG_H1`, `BG_H2`, `BG_H3`, `BG_H4`, `BG_H5`, and `runtime_overhead_budget`)** on the very first run without altering any locked threshold.
  - **Integration decision:** **HOLD production Mac/Watch integration; promote `fusion_bg_multi_roi_strict_veto` (offline shadow logging only, requiring a static background wall ROI + 3 facial sub-ROIs, strictly no single-cue fallback) over `fusion_strict_veto` alongside `motion_abstention_hybrid` for the upcoming local Mac + PLUX respiratory-belt feasibility gate.** Rationale:
    1. On synthetic belt-aligned fixtures, `fusion_bg_multi_roi_strict_veto` closes shared sway-chromatic lighting FAR from **91.7% -> 0.0%** at `30%` wall spill, **83.3% -> 0.0%** at `10%` spill, and **83.3% -> 0.0%** at `2%` spill, and closes static uneven lighting + sway (`0%` wall spill) from **91.7% -> 0.0%**, while preserving **100% coverage (`0.022–0.034 bpm` MAE)** across clean `8–24 bpm` breathing under normal, static dim (`B0 = 35–55`), and static bright + uneven-DC (`B0 = 205–230`) walls, **0.0% FAR** on torso heave and symmetric shoulder shrug decoys, and **0.0% coverage** (honest abstention) on low-SNR facial pulse, adding only **`+16.22 ms` overall (`+23.79 ms` active-window) mean overhead** (`85.25 ms` total mean runtime vs `250 ms` budget).
    2. However, **hard real-world and physical barriers still prohibit production Mac/Watch integration before physical Mac + belt validation**: (a) **0% background spill + spatially uniform face-only illumination + coupled sway** remains **100.0% unidentifiable** to all camera-only strict vetoes, (b) real webcam auto-exposure/AWB, H.264 compression, non-rigid facial expression/speech motion, real wall texture/occlusion (people/shadows moving in the background), and real facial rPPG SNR remain untested without Mac + PLUX belt captures, and (c) low-SNR facial pulse still imposes a deliberate `0%` strict-veto coverage floor.
- **Bounds:** Strictly isolated pure-stdlib prototype under [../ppg_respiration/](../ppg_respiration/); zero modifications to production Mac/Watch code, locked ratchet files (`freeze-v02.sha256`), or existing 120-trial assertions; zero physical cameras, participant data, external transfers, paid compute, or Hub releases.

### Synthetic belt-aligned BG-veto & multi-ROI benchmark (`seeds=20270703, 20270810, 20270917`, 12 trials/scenario, 132 new trials; 252 combined with `865f6cf`)

Reproduce locally with Python 3.9+ standard library only (numpy-free):

```sh
python3 experiments/ppg_respiration/bg_veto_benchmark.py
python3 -m unittest discover -s experiments/ppg_respiration -v
```

| Synthetic scenario (belt-aligned) | Spill | `optical_motion_3roi` Cov / MAE (FA) | `rppg_consensus` Cov / MAE (FA) | `fusion_strict_veto` (865f6cf) Cov / MAE (FA) | `fusion_bg_ref_veto` Cov / MAE (FA) | `fusion_multi_roi_veto` Cov / MAE (FA) | `fusion_bg_multi_roi_strict_veto` Cov / MAE (FA) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `clean_resting_8_24_bpm_static_normal` | 0% | 100% / **0.014** | 100% / **0.043** | 100% / **0.023** | 100% / **0.023** | 100% / **0.023** | 100% / **0.023** |
| `clean_resting_8_24_bpm_static_dim_bg` | 0% | 100% / **0.012** | 100% / **0.067** | 100% / **0.034** | 100% / **0.034** | 100% / **0.034** | 100% / **0.034** |
| `clean_resting_8_24_bpm_static_bright_bg` | 0% | 100% / **0.010** | 100% / **0.038** | 100% / **0.022** | 100% / **0.022** | 100% / **0.022** | 100% / **0.022** |
| `whole_torso_sway_heave_decoy` | 0% | 83% / **6.117** (**83%**) | 100% / **0.051** (0%) | **0%** / abst (**0%**) | **0%** / abst (**0%**) | **0%** / abst (**0%**) | **0%** / abst (**0%**) |
| `symmetric_shoulder_shrug_decoy` | 0% | 100% / **6.724** (**58%**) | 100% / **0.052** (0%) | **0%** / abst (**0%**) | **0%** / abst (**0%**) | **0%** / abst (**0%**) | **0%** / abst (**0%**) |
| `low_snr_facial_pulse` (`−5.34 dB`) | 0% | 100% / **0.015** | **0%** / abst | **0%** / abst | **0%** / abst | **0%** / abst | **0%** / abst |
| `shared_sway_chromatic_spill_30pct` | 30% | 92% / **6.405** (**92%**) | 100% / **6.167** (**100%**) | 92% / **6.307** (**92%**) | **0%** / abst (**0%**) | 92% / **6.307** (**92%**) | **0%** / abst (**0%**) |
| `shared_sway_chromatic_spill_10pct` | 10% | 83% / **6.220** (**83%**) | 100% / **6.048** (**100%**) | 83% / **6.053** (**83%**) | **0%** / abst (**0%**) | 83% / **6.053** (**83%**) | **0%** / abst (**0%**) |
| `shared_sway_chromatic_spill_2pct` | 2% | 83% / **5.730** (**83%**) | 100% / **5.842** (**100%**) | 83% / **5.672** (**83%**) | **0%** / abst (**0%**) | 83% / **5.672** (**83%**) | **0%** / abst (**0%**) |
| `static_uneven_lighting_with_sway` | 0% | 92% / **5.556** (**92%**) | 100% / **5.364** (**100%**) | 92% / **5.495** (**92%**) | 92% / **5.495** (**92%**) | **0%** / abst (**0%**) | **0%** / abst (**0%**) |
| `shared_sway_chromatic_spill_0pct_limit` | 0% | 100% / **5.287** (**100%**) | 100% / **5.108** (**100%**) | 100% / **5.199** (**100%**) | 100% / **5.199** (**100%**) | 100% / **5.199** (**100%**) | 100% / **5.199** (**100%**) |

All rates are in breaths/min and `FA` is decoy/artifact false-accept rate (`decoy_false_accept_rate` in [../ppg_respiration/bg_veto_results.json](../ppg_respiration/bg_veto_results.json)). Per-seed audit across all 3 fresh seeds (`20270703`, `20270810`, `20270917`) confirms `100%` clean coverage (`< 0.25 bpm` MAE) under normal/dim/bright walls, `0.0%` FAR at `30%`, `10%`, `2%` spill and static uneven lighting + sway, and `100.0%` FAR at the `0%`-spill uniform limit independently on every seed.

**Measured pure-stdlib runtime & overhead per 60 s window (132 trials, 90 active strict-emitted windows):**

| Estimator | Mean runtime (ms) | P95 runtime (ms) | Mean overhead vs `fusion_strict_veto` (overall / active ms) | Budget (`<= 250 ms` / `<= 50 ms`) |
|---|---:|---:|---:|---|
| `optical_motion_3roi` | **35.97** | 86.74 | — | PASS |
| `optical_motion_4roi` | **41.30** | 93.31 | — | PASS |
| `rppg_consensus` | **33.06** | 76.02 | — | PASS |
| `fusion_strict_veto` (baseline) | **69.03** | 167.11 | baseline | PASS |
| `fusion_bg_ref_veto` | **78.11** | 177.41 | **+9.07** / **+13.31** | PASS |
| `fusion_multi_roi_veto` | **77.15** | 175.68 | **+8.12** / **+11.90** | PASS |
| `fusion_bg_multi_roi_strict_veto` | **85.25** | 195.79 | **+16.22** / **+23.79** | PASS |

### Explicit remaining identifiability limits

1. **0% background spill + spatially uniform face-only illumination + coupled sway (`shared_sway_chromatic_spill_0pct_limit`: 100.0% FAR across all camera-only strict vetoes):**
   - When a flickering chromatic illumination source hits all facial ROIs (`forehead`, `left_cheek`, `right_cheek`) uniformly in phase while casting **0% spill** onto any visible static background wall (e.g., narrow-beam monitor/light facing only the user in front of a distant dark/unlit background), background narrowband SNR drops to noise (`~4–10 dB` without coherent face correlation) and facial inter-ROI phase spread (`0.1–0.4°`), spatial gradient ratio (`0.00–0.01`), and chromaticity dispersion (`0.00–0.01`) are indistinguishable from genuine cardiopulmonary modulation. No camera-only motion + intensity + spatial-coherence veto can identify this regime without either requiring `rppg_rsa` timing agreement (which breaks coverage on suppressed-RSA subjects) or adding an independent physical reference (respiratory belt or ambient photodiode).
2. **Sub-2% spill noise-floor transition:** At `2%` wall spill on an indoor wall (`B0 = 110–145`, `sigma_bg = 0.18`), background chromatic SNR is `9.3–18.5 dB` (`|r| = 0.56–0.86`, `0.0%` FAR). As spill drops below `~1%` or background wall noise rises on very dark/noisy walls, background SNR smoothly crosses below the `8.5 dB` gate and converges to the `0%`-spill identifiability limit.
3. **Unusable/occluded background ROI (`bg_roi_dark`, `bg_roi_saturated`, `bg_roi_frozen`) or moving background clutter:** If the background patch is unlit (`< 8`), clipped (`> 250`), frozen, or obscured by moving bystanders/shadows, the background reference veto cannot provide spill protection (`usable=False`), leaving only multi-ROI spatial coherence and motion-vs-rPPG disagreement veto.
4. **Epistemic boundary:** All numbers above are synthetic belt-aligned fixtures only. Real Mac webcam H.264 compression, auto-exposure/AWB coupling, realistic wall reflectance/noise, non-rigid facial expression/speech motion, and human cardiopulmonary coupling remain untested until the local Mac + PLUX respiratory-belt feasibility gate runs.

---

## 4. Smallest credible Mac experiment

### Hardware & terms (avoiding the Vernier compliance trap)

1. **Mac station:** Existing Apple Silicon MacBook (built-in 1080p camera or fixed USB webcam at 30 fps, locked exposure/white balance where supported, desk stand at ~60 cm framed from top of head through mid-sternum so **both shoulders, clavicles, and a rigid background/head reference** remain in frame). Local offline recording only (uncompressed or high-bitrate ProRes/H.264 ≥ 10 Mbps to avoid the CRF 28 deadzone shown above).
2. **Independent respiratory belt (choose by licensing scope):**
   - **Preferred (commercially clearable prototyping):** **[PLUX BITalino BLE / PsychoBIT](https://www.pluxbiosignals.com/products/psychobit)** (€195–€395 hub; confirm BLE variant in writing) + **[PLUX Piezo-Electric Respiration (PZT) Sensor](https://www.pluxbiosignals.com/products/respiration-pzt)** (€140) streamed via macOS OpenSignals or [open-source Python API](https://github.com/BITalinoWorld/revolution-python-api). Raw data collection for internal commercial R&D is permitted upon hardware ownership (separate OEM agreement only if redistributing PLUX software/SDKs); not a medical device.
   - **Educational/noncommercial feasibility only:** **[Vernier Go Direct Respiration Belt (GDX-RB)](https://www.vernier.com/product/go-direct-respiration-belt/)** ($149) connects natively to macOS over USB HID or BLE via [`godirect-py`](https://github.com/VernierST/godirect-py), **but Vernier's manuals and terms restrict it to educational use and prohibit commercial, industrial, or medical processes.** Do not use Vernier recordings to train or validate commercial models.
   - **Excluded:** **Polar H10** ($104.95, 130 Hz ECG + 100 Hz 3-axis accel) is **not** an independent respiratory belt; chest accelerometry and ECG-derived respiration are confounded by speech-related postural motion and vocal-tract vibration.

### Clock synchronization & off-body bench gate

- Use macOS `time.monotonic_ns()` as the master session clock for both camera frame arrival/PTS timestamps and belt packet arrivals, logging raw device counters/timestamps and dropped frames.
- **Off-body bench test before wear:** Perform three 5-minute bench trials with three uneven mechanical/optical sync bursts at start, midpoint, and end (tapping the belt transducer visibly inside the camera frame). Fit `mac_s = a + b × belt_s` on the outer bursts, verify residual + frame quantization uncertainty on the withheld midpoint burst is **≤ 100 ms**, and log packet-loss rate (require 0 gaps > 100 ms). Never align clocks by maximizing respiratory-rate agreement.

### Minimal 1-person, 4-condition seated protocol (~30 min total capture)

One consenting adult, fitted patterned shirt (plus one loose-sweater sensitivity block if the fitted block passes), seated at normal desk posture, no bystanders, audio recorded **only if separately consented** solely to verify speech-activity timestamps (no transcription, no cloud upload, encrypted local storage outside Git/cloud sync, deleted within 30 days or on request):

| Block | Duration | Condition | Disjoint 60 s windows | Purpose |
|---|---:|---|---:|---|
| A | 5 min | Quiet seated rest (spontaneous breathing) | 5 | Positive control (must replicate ≤ 1.5 bpm MAE) |
| B | 6 min | Metronome-paced quiet breathing (2 min each at 8, 14, 20 breaths/min) | 6 | Dynamic range & slope calibration check |
| C | 10 min | Spontaneous conversational speech (neutral prompts, natural posture; 5 min normal pace + 5 min after brisk 2-min walk to induce rate shift) | 10 | **Primary speech test** (absolute MAE + within-person rate change) |
| D | 4 min | **Silent confounder decoy:** quiet breathing while performing periodic head nods (~0.25 Hz) and shoulder gestures | 4 | **Negative/confounder control** (must either recover true belt RR or abstain, never lock onto nod rate) |

**Blinded reference scoring:** Review the belt force waveform blind to video predictions. Mark unambiguous inspiratory onsets, reject windows with belt slip/clipping/gaps > 100 ms, and compute window reference rate as `60 × (N − 1) / (t_last − t_first)` requiring `N ≥ 3` breaths inside each 60 s window.

---

## 5. Decisive test (pre-registered pass/fail and stop rules)

Freeze ROI geometry, estimator code, and abstention thresholds before opening Block C/D belt labels. Score `vertical_profile_fft`, `compensated_onset_hybrid`, `motion_abstention_hybrid` (3-ROI and 4-ROI `upper_chest` variants), and `constant_median` (median of Block A + B) on identical scorable 60 s windows:

1. **Structural & null gate (hard stop):** 100% abstention on static, occluded, frozen, gap (>250 ms), and low-bitrate (CRF 43) rejection fixtures. Any emission fails the candidate immediately.
2. **Quiet positive control (Block A + B):** ≥ 80% coverage and MAE **≤ 1.5 breaths/min** across 8–20 breaths/min. If quiet rest fails, stop and fix framing/clock/ROI before testing speech.
3. **Primary speech test (Block C):**
   - Coverage **≥ 60%** of reference-valid 60 s speech windows (speech gestures justify abstention, but < 60% coverage makes passive desk monitoring impractical).
   - Accepted speech MAE **≤ 2.0 breaths/min**, fraction > 3.0 breaths/min **≤ 15%**, and improvement of **≥ 1.0 breath/min** over both `constant_median` and shuffled-reference pairing on matched windows.
   - **Within-person rate change:** Correctly tracks the direction and magnitude of post-walk vs normal speech RR shift (change MAE < constant-prediction `|Δy|` by ≥ 1.0 breath/min).
4. **Confounder decoy gate (Block D):** On silent nod/gesture windows, the estimator must **either** achieve MAE ≤ 2.5 breaths/min against the belt **or** abstain; emitting estimates within ±1.5 breaths/min of the decoy nod frequency (when belt RR differs by ≥ 3 bpm) on > 10% of windows is an **immediate fail**.
5. **Progression decision:**
   - **Pass all 4 gates** -> replicate across ≥ 10 diverse consenting adults (clothing, skin/lighting, loose sweaters, multi-day sessions) and test H.264 CRF 28 codec degradation before any model training.
   - **Pass Block A/B only, fail Block C/D** -> scope video RR strictly to **silent/non-speaking pauses** (gating video RR off during active speech/motion) or defer to the separate nonlexical-audio S1 track in [docs/training-strategy.md](../../docs/training-strategy.md).

---

## 6. Limitations and handoff

- **No human data or physical hardware tested here:** All quantitative numbers in Sections 3, 3b, 3c, 3d, and 3e come from deterministic synthetic patches, synthetic facial/background RGB rPPG optics, and synthetic asynchronous event clocks ([synthetic_results.json](synthetic_results.json), [sync_results.json](sync_results.json), [decoy_results.json](decoy_results.json), [../ppg_respiration/results.json](../ppg_respiration/results.json), [../ppg_respiration/bg_veto_results.json](../ppg_respiration/bg_veto_results.json)); real clothing folds, non-rigid ribcage/abdominal coupling, neck phonation motion, macOS auto-exposure flicker, camera exposure-to-PTS lag, real facial rPPG SNR, real wall reflectance/occlusion, and physical BLE/USB belt transport remain untested until the off-body Mac + belt bench trial runs.
- **No dataset downloads or EULA filings performed:** Benchmark framing, belt rates, and terms in [benchmarks.json](benchmarks.json) reflect public primary pages and API manifests verified on 2026-12-29, not local archive inspection.
- **Compression fragility & camera-only identifiability ceiling:** Coarse quantization + motion deadzones broke zero-weight estimators (`2.32–2.47` breaths/min MAE), mirroring MirrXor's rPPG compression bottleneck. Predeclared motion abstention (`motion_abstention_hybrid`) eliminates the `08b9e43` non-rigid symmetric shoulder-bobbing failure (`100%` abstention, `0%` decoy lock across 3 new seeds) and matched-amplitude dual-tone/near-frequency interference, but single-camera video retains hard identifiability limits: 3-ROI fails on dominant single-tone (`50%` lock) and speech-mimic sawtooth (`58%` lock) isolated shrugs and loses coverage on deep breathing (`25%`), 4-ROI loses coverage on weak-sternum/apical breathing (`0%`), and coordinated whole-torso heaving breaks all camera-only estimators (`75%` lock). Adding facial rPPG consensus with strict cross-cue disagreement veto (`fusion_strict_veto` in `experiments/ppg_respiration/`) drops whole-torso (`66.7% -> 0%`) and symmetric-shoulder (`83.3% -> 0%`) decoy locks to `0%` and blocks 0.25 Hz chromatic flicker and bradycardic aliasing, at the cost of `0%` coverage when facial pulse SNR falls below `3.0 dB` and continued failure (`91.7%` lock) under shared-frequency sway-coupled chromatic lighting.
- **Not medical advice or clinical monitoring:** Any future Mac pilot is an engineering feasibility gate only, not a diagnostic or clinical respiratory monitor.
- **Handoff artifacts in `experiments/respiration/` and `experiments/ppg_respiration/`:**
  - [README.md](README.md) — full assessment, `research-value-loop` decision records (Sections 3b, 3c & 3d), benchmark audit, synthetic respiration, async-sync, decoy-abstention & rPPG disagreement-veto findings, identifiability limits, Mac experiment protocol, decisive test, and recommendation.
  - [benchmarks.json](benchmarks.json) — machine-readable registry of 10 datasets, 3 Mac belt options, and primary literature DOIs/URLs.
  - [estimator.py](estimator.py) — pure-Python stdlib `vertical_profile_fft`, `compensated_onset_hybrid`, `amplitude_cap_only`, and predeclared `motion_abstention_hybrid` (3-ROI kinematic/spectral and 4-ROI `upper_chest` spatial-coupling modes) with frozen `MotionAbstentionConfig`.
  - [synthetic_eval.py](synthetic_eval.py) & [synthetic_results.json](synthetic_results.json) — deterministic 9-condition synthetic video benchmark and pinned aggregate output.
  - [test_respiration.py](test_respiration.py) — 7 passing unit tests verifying schema integrity, determinism, abstention gates, and failure modes.
  - [belt_adapter.py](belt_adapter.py) — offline asynchronous belt-reference adapter (`affine_trigger_gated`) plus `naive_start_offset` and `naive_xcorr_align` comparators, tap-event detector, and waveform-free JSON serialization.
  - [sync_eval.py](sync_eval.py) & [sync_results.json](sync_results.json) — deterministic 8-condition asynchronous clock-sync, missed-trigger, dropped-belt-span, and Block D decoy benchmark and pinned output.
  - [test_belt_adapter.py](test_belt_adapter.py) — 12 passing unit and regression tests verifying clock-domain/quantization gates, drift recovery, honest rejection, dropped-span isolation, and decoy limits.
  - [decoy_eval.py](decoy_eval.py) & [decoy_results.json](decoy_results.json) — deterministic 12-condition new-seed (`20270107`, `20270214`, `20270321`) matched-decoy, overlapping-frequency, and identifiability-limit benchmark and pinned output.
  - [test_decoy_abstention.py](test_decoy_abstention.py) — 9 passing unit and regression tests verifying exact `08b9e43` recovery, Gate 2/3 separation from `amplitude_cap_only`, genuine retention, pinned new-seed determinism, and 3-ROI/4-ROI identifiability limits.
  - [../ppg_respiration/README.md](../ppg_respiration/README.md), [protocol.py](../ppg_respiration/protocol.py), [signal_ops.py](../ppg_respiration/signal_ops.py), [estimators.py](../ppg_respiration/estimators.py), [fixtures.py](../ppg_respiration/fixtures.py), [benchmark.py](../ppg_respiration/benchmark.py), [results.json](../ppg_respiration/results.json), and [test_ppg_respiration.py](../ppg_respiration/test_ppg_respiration.py) — isolated pure-stdlib facial rPPG respiration (RIIV/RIAV/RSA + consensus) vs optical motion disagreement-veto prototype, 10-scenario × 3-seed (120-trial) belt-aligned benchmark, and 13 passing unit/regression tests.
  - [../ppg_respiration/bg_veto_protocol.py](../ppg_respiration/bg_veto_protocol.py), [bg_veto_estimators.py](../ppg_respiration/bg_veto_estimators.py), [bg_veto_fixtures.py](../ppg_respiration/bg_veto_fixtures.py), [bg_veto_benchmark.py](../ppg_respiration/bg_veto_benchmark.py), [bg_veto_results.json](../ppg_respiration/bg_veto_results.json), and [test_bg_veto.py](../ppg_respiration/test_bg_veto.py) — isolated pure-stdlib background/wall spill reference veto + 3-ROI spatial phase/specular-gradient coherence extension, 11-scenario × 3-seed (132-trial; 252 combined) benchmark, and 11 passing unit/regression tests.
