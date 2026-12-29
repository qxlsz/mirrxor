# Respiratory rate from shoulder and upper-chest video during speech

**Recommendation: Hold as an unvalidated hypothesis and run one local Mac + respiratory-belt gate before building models or UI.** Zero open, permissively licensed datasets pair frontal shoulder/upper-chest RGB video, an independent respiratory belt, and spontaneous adult speech. Quiet-rest video baselines achieve sub-1 breath/min error when seated still, but speech introduces asymmetric sawtooth breathing, non-stationary rates (6–16 breaths/min), torso/head sway, and gestures that break standard spectral baselines. Before training any neural estimator or shipping a breathing readout, run the smallest credible Mac + belt feasibility test below using a zero-weight **rigid-motion-compensated inspiratory-onset estimator** on **60 s** windows against an uncompensated **vertical-profile FFT baseline** and a **constant personal median**.

Verified **2026-12-29** using public primary pages, API manifests, READMEs, and license texts only. **No participant media, raw datasets, camera recordings, physical sensors, private data, or model weights were downloaded or accessed.** Machine-readable inventory: [benchmarks.json](benchmarks.json). Runnable pure-Python synthetic stress tests: [estimator.py](estimator.py), [synthetic_eval.py](synthetic_eval.py), [synthetic_results.json](synthetic_results.json), [test_respiration.py](test_respiration.py), plus the offline asynchronous belt-reference adapter and sync benchmark in [belt_adapter.py](belt_adapter.py), [sync_eval.py](sync_eval.py), [sync_results.json](sync_results.json), and [test_belt_adapter.py](test_belt_adapter.py).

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

Freeze ROI geometry, estimator code, and abstention thresholds before opening Block C/D belt labels. Score `vertical_profile_fft`, `compensated_onset_hybrid`, and `constant_median` (median of Block A + B) on identical scorable 60 s windows:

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

- **No human data or physical hardware tested here:** All quantitative numbers in Sections 3 and 3b come from deterministic 2D synthetic patches and synthetic asynchronous event clocks ([synthetic_results.json](synthetic_results.json), [sync_results.json](sync_results.json)); real clothing folds, non-rigid ribcage/abdominal coupling, neck phonation motion, macOS auto-exposure flicker, camera exposure-to-PTS lag, and physical BLE/USB belt transport remain untested until the off-body Mac + belt bench trial runs.
- **No dataset downloads or EULA filings performed:** Benchmark framing, belt rates, and terms in [benchmarks.json](benchmarks.json) reflect public primary pages and API manifests verified on 2026-12-29, not local archive inspection.
- **Compression fragility & non-rigid shoulder decoys:** Even on synthetic data, coarse quantization + motion deadzones broke both zero-weight estimators (`2.32–2.47` breaths/min MAE), mirroring MirrXor's rPPG compression bottleneck, and symmetric non-rigid shoulder bobbing absent from the rigid reference ROI broke `compensated_onset_hybrid` (`5.09` breaths/min MAE, `16.7%` decoy lock > `10%` Block D cap).
- **Not medical advice or clinical monitoring:** Any future Mac pilot is an engineering feasibility gate only, not a diagnostic or clinical respiratory monitor.
- **Handoff artifacts in `experiments/respiration/`:**
  - [README.md](README.md) — full assessment, `research-value-loop` decision record, benchmark audit, synthetic respiration & async-sync findings, Mac experiment protocol, decisive test, limits, and recommendation.
  - [benchmarks.json](benchmarks.json) — machine-readable registry of 10 datasets, 3 Mac belt options, and primary literature DOIs/URLs.
  - [estimator.py](estimator.py) — pure-Python stdlib `vertical_profile_fft` baseline and `compensated_onset_hybrid` comparator.
  - [synthetic_eval.py](synthetic_eval.py) & [synthetic_results.json](synthetic_results.json) — deterministic 9-condition synthetic video benchmark and pinned aggregate output.
  - [test_respiration.py](test_respiration.py) — 7 passing unit tests verifying schema integrity, determinism, abstention gates, and failure modes.
  - [belt_adapter.py](belt_adapter.py) — offline asynchronous belt-reference adapter (`affine_trigger_gated`) plus `naive_start_offset` and `naive_xcorr_align` comparators, tap-event detector, and waveform-free JSON serialization.
  - [sync_eval.py](sync_eval.py) & [sync_results.json](sync_results.json) — deterministic 8-condition asynchronous clock-sync, missed-trigger, dropped-belt-span, and Block D decoy benchmark and pinned output.
  - [test_belt_adapter.py](test_belt_adapter.py) — 12 passing unit and regression tests verifying clock-domain/quantization gates, drift recovery, honest rejection, dropped-span isolation, and decoy limits.
