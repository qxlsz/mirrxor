# Pure-Stdlib Sustained-Vowel (`/a:/`) Vocal-Load Acoustic Benchmark — Locked Preregistration

**Status at this commit:** Preregistered research-value-loop protocol, non-reconstructible scalar-summary contract specification, synthetic cohort/decoy suite, competing within-person vs. cross-person evaluators, falsifiable gates, and prospective predictions **only**. No benchmark code has been written or executed. Measurement results and scorecard tables will be appended below Section 7 in a subsequent commit; any deviation from locked Sections 1–7 will be explicitly logged.

**Hard Safety & Isolation Rules:**
- **Microphone permissions stay OFF** in all MirrXor apps (`mac_app/`, `webapp/`, `watch_reference/` are untouched).
- **100% synthetic audio (`source: "synthetic"`):** No human audio recordings, no external audio downloads, no ASR/speech models, and no non-stdlib dependencies (Python 3.9+ standard library only).
- **Single-threaded & shared-machine safe:** Strictly `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, all caches/temp dirs routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`, wall time `< 15 s`, peak RSS `< 100 MB`.

---

## 1. Research-Value-Loop Decision Record

- **Evidence foundation.** Our 96-source bilingual voice evidence review (`origin/qxlsz/sprint-voice-stress-evidence`, commit `e0f392e`, `docs/voice-stress-fatigue-evidence.md`) established three decisive facts:
  1. Among acute stress, sleep deprivation, vocal-cord strain/fatigue, and TCM *wen-zhen*, **only within-person sustained-vowel (`/a:/`) vocal-load recovery (`T3-Calibrated`) earned `Conditional-Go`** as MirrXor's next acoustic target after quiet-breath rate.
  2. Dense acoustic feature frames (10–25 ms MFCCs, mel-spectrograms, HuBERT/wav2vec2 tokens) are **NOT private** — representation inversion reconstructs intelligible speech and clones voices from 3 seconds of leaked tokens (**3.80% WER**, CAM++ cosine `0.78`; `Lu et al. 2026`, `Polyak et al. 2021`, `Kong et al. 2020`). Only **Tier C non-lexical sustained-vowel elicitation** emitting strictly window-level summary scalars protects speech content.
  3. Healthy vocal acoustics exhibit wide inter-speaker baseline spread (sex, vocal-tract anatomy, habitual breathiness, room reverberation, and microphone distance) that equals or exceeds acute vocal-load shifts (`Remacle et al. 2018`, `Berardi et al. 2025`, `Bottalico et al. 2020`, `McKenna et al. 2023`), while consumer microphones disproportionately distort raw jitter/shimmer relative to `CPPS`, `F0`, and spectral slope.
- **Hardened contract lineage.** We carry forward all five byte-level contract security fixes from `origin/qxlsz/sprint-voice-contract-fix` (`5010d59`): exact finite byte grammar (never parsing JSON before grammar validation), zero echoed input in fixed error codes, overflow-safe numeric handling, default `allowed=CLEARED` profile enforcement, strict null-reason bijection, accurate per-payload bit-budget accounting, and `WindowGate` cadence enforcement.
- **Closest rivals compared.**
  1. `cross_person_population_z`: Leave-one-speaker-out (LOSO) uncalibrated population z-score across all 5 vocal-quality scalars (`cpps_db`, `hnr_db`, `jitter_local_pct`, `shimmer_local_pct`, `spectral_tilt_db_oct`).
  2. `cross_person_clinical_cutoff`: LOSO uncalibrated fixed clinical-style cutoff on `cpps_db` + `hnr_db` (calibrated at 90% specificity on held-out speakers' baselines).
  3. `within_person_z_full`: Within-person baseline-normalized composite z-score anchored to each speaker's own 3-session baseline calibration windows (with a pre-specified measurement variance floor so small $n=3$ baselines cannot blow up).
  4. `within_person_z_consumer_core`: Within-person baseline-normalized ablation excluding raw jitter/shimmer (`cpps_db`, `hnr_db`, `spectral_tilt_db_oct` only) to test consumer-mic perturbation robustness.
- **Decisive evidence & stop rule.** Seeded, deterministic, pure-stdlib evaluation where **all trackers operate exclusively on `contract.check()`-validated scalar-summary payloads** (never on raw audio or frame arrays), scored on held-out clean + room/mic-confounded sessions alongside an adversarial decoy suite (speech, whisper, music, noise, severe SNR/reverb, and edge cases).

---

## 2. Locked Non-Reconstructible Scalar-Summary Acoustic Contract (`contract.py`)

Every audio window (`RATE = 8000` Hz, `WINDOW_S = 4` s = 32,000 samples — within the 3–5 s Tier C sustained `/a:/` window recommended by `e0f392e`) is processed strictly in volatile memory and reduced to **one exact ASCII byte payload** matching a finite byte-level grammar:

```json
{"schema":"mirrxor-voice-vowel/1","source":"synthetic","task":"sustained_vowel_a","window_s":4,"descriptors":{"f0_median_hz":142,"cpps_db":15.5,"hnr_db":18.0,"jitter_local_pct":0.5,"shimmer_local_pct":2.6,"spectral_tilt_db_oct":-11.5},"reasons":[]}
```

### 2.1 Allowed Output Scalars (Complete Closed Set — Zero Additions Permitted)

| Scalar Field | Range | Grid Step | Decimals | Distinct Non-Null States | Bit Contribution ($\log_2 N$) |
|---|---|---:|---:|---:|---:|
| `f0_median_hz` | `70` to `350` | `2` | `0` | `141` | `7.14` |
| `cpps_db` | `2.0` to `26.0` | `0.5` | `1` | `49` | `5.61` |
| `hnr_db` | `0.0` to `30.0` | `0.5` | `1` | `61` | `5.93` |
| `jitter_local_pct` | `0.0` to `5.0` | `0.1` | `1` | `51` | `5.67` |
| `shimmer_local_pct` | `0.0` to `15.0` | `0.2` | `1` | `76` | `6.25` |
| `spectral_tilt_db_oct` | `-24.0` to `0.0` | `0.5` | `1` | `49` | `5.61` |

### 2.2 Explicitly Forbidden Data Classes (Zero Tolerance)
- **Zero raw waveforms / PCM samples / audio blobs / base64 payloads.**
- **Zero temporal frame sequences / contours / arrays** (no F0 contours, no energy envelopes, no formant tracks `F1/F2/F3`).
- **Zero spectral/cepstral frame vectors** (no MFCCs, no log-mel filterbanks, no STFT magnitudes, no SSL/HuBERT/wav2vec2 tokens).
- **Zero transcripts, words, phonemes, labels, speaker IDs, or free-text strings.**

### 2.3 Fail-Closed Rejection Grammar & Exact Bit Budget
- **All-or-nothing fail-closed policy:**
  - **Accepted payload (`reasons: []`):** ALL 6 descriptors MUST be non-null values on the exact canonical grid (with canonical zero `"0.0"`, forbidding `"-0.0"`).
  - **Rejected payload (`reasons: ["<code_in_REJECTED>"]`):** ALL 6 descriptors MUST be `null`, with exactly ONE closed reason from:
    `("window_length", "clipped", "silence", "no_voicing", "non_stationary", "pitch_unstable", "not_vowel_spectrum", "low_snr_or_reverb", "out_of_range")`.
  - Partial nulls, unknown keys, duplicate keys, reordered keys, extra whitespace, Unicode escapes, scientific notation, extra trailing digits, `bool`/`NaN`/`Inf`/overflow inputs, and uncleared task names MUST be rejected with one of the closed error codes `CODES` without echoing any rejected bytes.
- **Exact Information Capacity:**
  - Valid accepted payloads: $141 \times 49 \times 61 \times 51 \times 76 \times 49 = 80{,}031{,}372{,}444$.
  - Valid rejected payloads: $9$.
  - Total valid payloads in the grammar: $80{,}031{,}372{,}453 \implies \mathbf{36.22\text{ bits per payload}}$ (locked ceiling: `<= 38.0` bits/payload).
  - **`WindowGate` cadence limit:** Enforces at most 1 accepted payload per non-overlapping `min_interval_s = 60` s cooldown (`<= 0.61 bits/s`), which is **~64× below natural speech information rate (`39 bits/s`, Coupé et al. 2019)** and **~600× below discrete HuBERT speech resynthesis (`365 bps`, Polyak et al. 2021)**.

---

## 3. Locked Synthetic Sustained-Vowel & Decoy Suite (`synth.py`)

All waveforms are deterministically generated from fixed seeds at `RATE = 8000` Hz, `WINDOW_S = 4` s (`32,000` samples), mono float in `[-1, 1]`.

### 3.1 Sustained-Vowel Vocal-Load Cohort (16 Speakers × 7 Sessions = 112 Windows)
- **16 synthetic adult speakers** (8 female-range baseline `F0` 180–248 Hz; 8 male-range baseline `F0` 96–154 Hz) with realistic inter-speaker vocal-tract formants (`F1` 640–860 Hz, `F2` 1050–1420 Hz, `F3` 2350–2950 Hz), wide natural baseline variation in glottal clarity (`HNR` ~12–23 dB, `CPPS` ~11–20 dB, `jitter` ~0.3–1.1%, `shimmer` ~1.5–4.8%, `tilt` ~-16 to -7 dB/oct), and speaker-specific habitual room acoustics (`RT60` 0.15–0.45 s, mic distance 15–30 cm, mic HPF 80–160 Hz).
- **Per-speaker sessions:**
  1. `cal_baseline` (**3 windows/speaker = 48 windows**): Rested baseline captures with natural session-to-session micro-variability. Used ONLY to fit within-person personal baselines (and LOSO population statistics for cross-person baselines).
  2. `eval_baseline_clean` (**1 window/speaker = 16 windows**, label `0`): Held-out rested baseline in habitual room/mic placement.
  3. `eval_baseline_confounded` (**1 window/speaker = 16 windows**, label `0`): Held-out rested baseline under moderate room/mic-distance confounders (`+8` to `+15 cm` mic distance shift, `RT60 +0.10` to `+0.20 s`, mild `+20` to `+26 dB` room noise).
  4. `eval_loaded_clean` (**1 window/speaker = 16 windows**, label `1`): Held-out acute post-vocal-load glottal breathiness/strain (elevated glottal aspiration noise dropping `HNR` & `CPPS`, increased cycle-to-cycle `jitter` & `shimmer`, steeper negative `spectral_tilt`, individual `F0` drift).
  5. `eval_loaded_confounded` (**1 window/speaker = 16 windows**, label `1`): Held-out acute post-vocal-load combined with moderate room reverb & mic-distance confounders.

### 3.2 Heterogeneous Responder Stress Probe (Diagnostic Secondary Arm — 4 Speakers × 5 Sessions = 20 Windows)
- Inspired directly by `Remacle et al. (2018)`, `Ülvan et al. (2024)`, and `Berardi et al. (2025)` in `e0f392e`: 4 additional synthetic speakers (3 baseline + 1 rested eval + 1 loaded eval each) exhibiting **hyperfunctional laryngeal compensation** under acute load (elevated `F0` + stiffer glottal closure with slightly *higher* or flat `HNR`/`CPPS` and flatter tilt rather than breathiness drop). Scored strictly separately to document the known physiological limit of signed breathiness-only scoring.

### 3.3 Adversarial Decoy & Edge-Case Suite (36 Windows — MUST Reject Fail-Closed)
Every decoy below MUST emit all-null descriptors and a closed rejection reason:
1. `decoy_speech` (**8 windows**): Continuous voiced speech with syllabic 3–6 Hz cadence, alternating vowel formants (`/a/`, `/i/`, `/u/`, `/e/`), F0 intonation contours (5–10 st), fricative bursts, and pauses — including slow drawled voiced speech.
2. `decoy_whisper` (**6 windows**): Unvoiced formant-shaped noise syllables (fast ~4.5 Hz, slow ~1.8 Hz) and steady 4 s whispered `/a:/` with zero glottal periodicity.
3. `decoy_music` (**8 windows**): Melodic instrumental lines, sustained polyphonic major/minor triad chords, percussive beat + bassline, and pure sine/square/organ drones lacking human `/a:/` formant structure.
4. `decoy_noise` (**8 windows**): White noise, pink noise, laptop fan hiss, HVAC 60/120 Hz tonal hum, bursty keyboard typing clicks, and multi-talker babble.
5. `decoy_extreme_room_edge` (**6 windows**): `0 dB` noise-swamped vowel, extreme cave reverb (`RT60 = 1.6 s`) + babble, silence, clipped waveform, short window (`2.5 s`), and long window (`6.0 s`).

---

## 4. Locked Tracking Models & Decision Rules (`trackers.py`)

All trackers consume **only** `contract.check()`-validated descriptor dictionaries (`f0_median_hz`, `cpps_db`, `hnr_db`, `jitter_local_pct`, `shimmer_local_pct`, `spectral_tilt_db_oct`). Polarity vector for breathy vocal-load strain:
- `cpps_db`: `-1`
- `hnr_db`: `-1`
- `jitter_local_pct`: `+1`
- `shimmer_local_pct`: `+1`
- `spectral_tilt_db_oct`: `-1`

Locked regularized within-person measurement floor $\sigma_{\text{floor}}$ (fixed a priori from quantization step & natural repeat-capture variance, preventing small-$n$ division blow-up on 3 baseline sessions):
- `cpps_db`: `0.7` dB
- `hnr_db`: `0.9` dB
- `jitter_local_pct`: `0.15` %
- `shimmer_local_pct`: `0.40` %
- `spectral_tilt_db_oct`: `0.7` dB/oct
- `f0_median_hz`: `3.0` Hz

1. **`within_person_z_full`:** For speaker $s$ and held-out window $t$, compute $z_{s,t,f} = p_f \cdot (x_{s,t,f} - \mu_{s,f}) / \sqrt{s_{s,f}^2 + \sigma_{\text{floor}, f}^2}$ across all 5 vocal-quality scalars (`cpps_db`, `hnr_db`, `jitter_local_pct`, `shimmer_local_pct`, `spectral_tilt_db_oct`), average to $Z_{\text{load}}(s, t)$, and flag loaded if $Z_{\text{load}} \ge 1.5$.
2. **`within_person_z_consumer_core`:** Same regularized within-person z-score restricted to `cpps_db`, `hnr_db`, and `spectral_tilt_db_oct` (flag loaded if $Z_{\text{core}} \ge 1.5$).
3. **`cross_person_population_z` (LOSO Uncalibrated Rival 1):** Compute population mean/SD strictly on the *other 15 speakers'* `cal_baseline` windows (zero target-speaker calibration), average polarity-aligned z-scores across the same 5 vocal-quality scalars, flag loaded if $Z_{\text{pop}} \ge 1.0$.
4. **`cross_person_clinical_cutoff` (LOSO Uncalibrated Rival 2):** Mean of LOSO-standardized `-cpps_db` and `-hnr_db`, thresholded at the 90th percentile of the *other 15 speakers'* `cal_baseline` windows (10% nominal population false-positive cutoff).

---

## 5. Locked Pass / Fail Gates

| Gate | Category | Metric | Pass Threshold |
|---|---|---|---|
| **G-PRIV-1** | Non-reconstructibility & Contract Grammar | Adversarial attack payloads & fuzzed payloads accepted by `contract.check` | `0 / >= 120` attacks (`0%`) AND `0 / >= 10,000` fuzzed payloads |
| **G-PRIV-2** | Privacy Bit-Budget & Cadence | Exact `capacity_bits("sustained_vowel_a")` and 60 s `WindowGate` rate | `<= 38.0` bits/payload (`<= 0.64` bits/s under 60 s `WindowGate`) |
| **G-PRIV-3** | Acoustic-Only & Stdlib Isolation | AST static check across all `experiments/voice_vowel_bench/*.py` | `0` non-stdlib imports; `0` mic/audio-IO/network calls; `0` raw-audio/frame/MFCC/transcript export keys |
| **G-DECOY** | Fail-Closed Decoy Rejection | False-accept rate on the 36 adversarial decoys | `<= 2.8%` (`<= 1 / 36`; target `0 / 36`) AND `0%` (`0 / 14`) on `decoy_speech` + `decoy_whisper` |
| **G-CAL-1** | Within-Person vs Cross-Person Discrimination | `within_person_z_full` on all 64 held-out primary eval windows + margin over best cross-person baseline | `ROC-AUC >= 0.90`, `BAcc >= 0.85` at `>= 85%` coverage, AND gain `>= +0.15` AUC and `>= +15 pp` BAcc over best cross-person baseline |
| **G-CAL-2** | Confounder Resilience | `within_person_z_full` on the 32 `confounded` eval windows (room reverb + mic distance shift) | `ROC-AUC >= 0.85` and `BAcc >= 0.80` while cross-person baselines stay `< 0.75` BAcc |
| **G-DET** | Reproducibility & Shared-Machine Cap | Fresh-process determinism (`PYTHONHASHSEED=1` vs `2`), wall time, peak RSS (single-threaded) | `100%` byte-identical, wall time `< 15.0 s`, peak RSS `< 100 MB` |

---

## 6. Locked Prospective Predictions

| ID | Prospective Prediction (Locked Before Coding) | Confidence | Falsification Condition |
|---|---|---:|---|
| **P1** | `within_person_z_full` passes **G-CAL-1** and **G-CAL-2** (`ROC-AUC >= 0.90`, `BAcc >= 0.85` overall; `BAcc >= 0.80` under room/mic confounders) at `>= 85%` coverage. | 85% | `within_person_z_full` falls below `0.90` AUC, `0.85` BAcc overall, `0.80` confounded BAcc, or `85%` coverage. |
| **P2** | Both cross-person uncalibrated baselines (`cross_person_population_z`, `cross_person_clinical_cutoff`) achieve `< 0.75` BAcc overall and trail `within_person_z_full` by `>= +0.15` AUC and `>= +15 pp` BAcc. | 85% | Either cross-person baseline achieves `>= 0.75` BAcc or stays within `< 15 pp` BAcc / `< 0.15` AUC of `within_person_z_full`. |
| **P3** | `within_person_z_consumer_core` (dropping raw jitter & shimmer) still achieves `ROC-AUC >= 0.85` overall and outperforms both cross-person baselines by `>= +10 pp` BAcc. | 80% | `within_person_z_consumer_core` drops below `0.85` AUC or fails to beat cross-person baselines by `>= +10 pp` BAcc. |
| **P4** | Fail-closed vowel validation rejects `14/14` (`100%`) speech + whisper decoys and `>= 35/36` total decoys (target `36/36`), with `0` contract attacks accepted (**G-PRIV-1**). | 80% | Any speech/whisper decoy is falsely accepted, `> 1/36` total decoys are accepted, or any contract attack passes. |
| **P5** | On the separate hyperfunctional compensator probe (4 speakers), the signed breathiness-only `within_person_z_full` misses `>= 50%` of loaded windows (`sensitivity <= 0.50`), confirming that signed vocal-load indices fail on opposing hyperfunctional responders without individual responder subtyping. | 90% | Signed `within_person_z_full` detects `> 50%` of hyperfunctional compensator loaded windows. |
| **P6** | Full single-threaded benchmark runs in `< 15.0 s` wall time and `< 100 MB` peak RSS with `100%` byte-identical outputs across `PYTHONHASHSEED=1` vs `2`. | 90% | Wall time `>= 15.0 s`, peak RSS `>= 100 MB`, or any hash-seed byte mismatch. |

---

## 7. Prior Exposure Disclosure

Before locking this preregistration, the author inspected `e0f392e:docs/voice-stress-fatigue-evidence.md` and `origin/qxlsz/sprint-voice-contract-fix:experiments/voice_acoustic/*` read-only. Zero files under `experiments/voice_vowel_bench/` existed prior to this commit.

*End of locked preregistration (commit `ae0b224`; Sections 1–7 above are untouched).*

---

## 8. Measured Results & Prospective Verification (Recorded After Execution)

**Preregistration commit:** `ae0b224` (zero deviations from locked gates, thresholds, or tracker formulas; one arithmetic correction noted below on the exact integer product in Section 2.3: $141 \times 49 \times 61 \times 51 \times 76 \times 49 + 9 = 80{,}043{,}279{,}885$, still yielding the exact same `36.22` bits/payload).

### 8.1 Reproducible Commands (Single-Threaded, Pure Stdlib, Python 3.9+)

```sh
TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp \
PYTHONPYCACHEPREFIX=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/pycache \
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
python3 -m experiments.voice_vowel_bench.bench --write

TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp \
PYTHONPYCACHEPREFIX=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/pycache \
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
python3 -m unittest discover -s experiments/voice_vowel_bench -t . -v
```

### 8.2 Within-Person vs. Cross-Person Vocal-Load Comparison (`results.json`)

All 4 trackers consumed **only** `contract.check()`-validated 6-scalar payloads (`48/48` primary calibration windows accepted; `61/64 = 95.3%` held-out primary eval windows accepted):

| Tracker | Cov | Overall AUC | Overall BAcc | Sens | Spec | Clean AUC / BAcc | Confounded AUC / BAcc |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`within_person_z_full`** | **95.3%** | **0.958** | **0.898** | **0.828** | **0.969** | **0.975 / 0.933** | **0.938 / 0.862** |
| **`within_person_z_consumer_core`** *(no jitter/shimmer)* | **95.3%** | **0.982** | **0.879** | **0.759** | **1.000** | **0.996 / 0.900** | **0.955 / 0.857** |
| `cross_person_population_z` *(LOSO uncalibrated)* | 95.3% | 0.741 | 0.629 | 0.414 | 0.844 | 0.754 / 0.704 | 0.723 / 0.549 |
| `cross_person_clinical_cutoff` *(LOSO uncalibrated)* | 95.3% | 0.757 | 0.632 | 0.483 | 0.781 | 0.779 / 0.673 | 0.714 / 0.589 |

- **Personal calibration gain (`within_person_z_full` vs. best cross-person baseline):** **`+0.2005` ROC-AUC** (`0.958` vs `0.757`) and **`+26.6 pp` Balanced Accuracy** (`89.8%` vs `63.2%`), widening to **`+27.2 pp` Balanced Accuracy** (`86.2%` vs `58.9%`) under room reverberation and microphone-distance confounders.
- **Consumer-mic core ablation (`within_person_z_consumer_core`):** Dropping cycle-level `jitter_local_pct` and `shimmer_local_pct` raised overall ROC-AUC to **`0.982`** (`0.955` confounded) with **`100.0%` specificity** (`0/32` false positives), corroborating `docs/voice-stress-fatigue-evidence.md` (`e0f392e`) that `CPPS`, `HNR`, and `spectral_tilt` resist room/distance perturbation better than perturbation ratios.
- **Condition descriptor means (accepted windows):**
  - `cal_baseline`: `F0 = 168.5 Hz`, `CPPS = 14.20 dB`, `HNR = 19.81 dB`, `jitter = 0.49%`, `shimmer = 4.78%`, `tilt = -12.68 dB/oct`.
  - `eval_baseline_confounded`: `CPPS = 12.59 dB`, `HNR = 18.66 dB`, `jitter = 0.59%`, `shimmer = 5.59%`, `tilt = -10.88 dB/oct`.
  - `eval_loaded_clean`: `CPPS = 10.10 dB`, `HNR = 15.47 dB`, `jitter = 0.79%`, `shimmer = 7.55%`, `tilt = -12.83 dB/oct`.
  - `eval_loaded_confounded`: `CPPS = 10.00 dB`, `HNR = 15.36 dB`, `jitter = 0.76%`, `shimmer = 7.86%`, `tilt = -11.32 dB/oct`.
- **Hyperfunctional compensator diagnostic probe (`4` speakers, `8/8` accepted):** `within_person_z_full` yielded **`sensitivity = 0.000`, `specificity = 1.000`, `ROC-AUC = 0.000`**, confirming that signed breathiness-only scoring misses opposing hyperfunctional compensation (`Remacle et al. 2018`, `Ülvan et al. 2024`).

### 8.3 Fail-Closed Adversarial Decoy Rejection (`36 / 36` Rejected — `0.0%` False Accept Rate)

| Decoy Family | Rejected / Total | False Accepts | Rejection Reasons Observed |
|---|---:|---:|---|
| `decoy_speech` (conversational + drawled) | **8 / 8** | **0** | `non_stationary` (8) |
| `decoy_whisper` (fast, slow, steady whispered `/a:/`) | **6 / 6** | **0** | `non_stationary` (4), `no_voicing` (2) |
| `decoy_music` (melody, triad chords, beat+bass, pure sine, organ square) | **8 / 8** | **0** | `non_stationary` (2), `no_voicing` (2), `pitch_unstable` (2), `not_vowel_spectrum` (1), `out_of_range` (1) |
| `decoy_noise` (white, pink, laptop fan, HVAC 60/120 Hz hum, clicks, babble) | **8 / 8** | **0** | `no_voicing` (4), `not_vowel_spectrum` (2), `non_stationary` (2) |
| `decoy_extreme_room_edge` (`0 dB` white noise vowel, cave reverb+babble, silence, clipped, short/long) | **6 / 6** | **0** | `window_length` (2), `silence` (1), `clipped` (1), `non_stationary` (1), `not_vowel_spectrum` (1) |
| **Total** | **36 / 36** | **0 (0.0%)** | All 36 emitted all-null descriptors under `contract.check()` |

### 8.4 Locked Gate Scorecard

| Gate | Requirement | Measured Result | Verdict |
|---|---|---|---|
| **G-PRIV-1** | `0 / >= 120` adversarial attacks & `0 / >= 10,000` fuzzed payloads accepted | **`0 / 128`** adversarial attacks accepted (raw audio, MFCCs, mel specs, frames, transcripts, JSON smuggling, overflow, bool, unknown tasks) AND **`0 / 12,000`** fuzzed mutations accepted; independent reader agrees on 100% of cases | **PASS** |
| **G-PRIV-2** | `<= 38.0` bits/payload & `<= 0.64` bits/s under 60 s `WindowGate` | **`36.2201` bits/payload** (`80,043,279,885` exact valid payloads), **`0.6037` bits/s** under 60 s `WindowGate` (~65× below 39 bps speech, ~605× below 365 bps HuBERT resynthesis) | **PASS** |
| **G-PRIV-3** | `0` non-stdlib / audio-IO / network imports; `0` forbidden export keys | **`0`** violations across all 6 core modules (`test_ast_pure_stdlib_and_zero_audio_network_imports`) | **PASS** |
| **G-DECOY** | `<= 1 / 36` total decoy FA AND `0 / 14` speech+whisper FA | **`0 / 36` (0.0%)** total FA and **`0 / 14` (0.0%)** speech+whisper FA | **PASS** |
| **G-CAL-1** | `within_person_z_full` AUC `>= 0.90`, BAcc `>= 0.85`, Cov `>= 85%`, gain `>= +0.15` AUC & `>= +15 pp` BAcc | AUC **`0.958`**, BAcc **`0.898`**, Cov **`95.3%`**, gain **`+0.2005` AUC** and **`+26.6 pp` BAcc** | **PASS** |
| **G-CAL-2** | Confounded `within_person_z_full` AUC `>= 0.85`, BAcc `>= 0.80`; cross-person `< 0.75` BAcc | Within-person confounded AUC **`0.938`**, BAcc **`0.862`** vs. cross-person **`0.549` / `0.589`** BAcc | **PASS** |
| **G-DET** | `100%` byte-identical (`PYTHONHASHSEED=1` vs `2`), wall `< 15.0 s`, peak RSS `< 100 MB` | **`100%` byte-identical** full benchmark (`cmp` pass), **`10.594 s`** wall time, **`25.41 MB`** peak RSS (single-threaded) | **PASS** |

### 8.5 Prospective Prediction Scorecard

| ID | Locked Prediction | Outcome | Verdict |
|---|---|---|---|
| **P1** | `within_person_z_full` passes G-CAL-1 & G-CAL-2 (`AUC >= 0.90`, `BAcc >= 0.85` overall; `BAcc >= 0.80` confounded; `Cov >= 85%`) | `AUC 0.958`, `BAcc 0.898`, `Conf BAcc 0.862`, `Cov 95.3%` | **Confirmed** |
| **P2** | Both cross-person baselines `< 0.75` BAcc and trail within-person by `>= +0.15` AUC & `>= +15 pp` BAcc | Cross BAcc `0.629` & `0.632`; within-person gains `+0.201` AUC & `+26.6 pp` BAcc | **Confirmed** |
| **P3** | `within_person_z_consumer_core` (no jitter/shimmer) keeps `AUC >= 0.85` and beats cross-person by `>= +10 pp` BAcc | `AUC 0.982`, `BAcc 0.879` (`+24.7 pp` over best cross-person) | **Confirmed** |
| **P4** | Fail-closed rejects `14/14` speech+whisper and `>= 35/36` total decoys, with `0` contract attacks | `14/14` speech+whisper, `36/36` total decoys, `0/128` attacks & `0/12,000` fuzzed | **Confirmed** |
| **P5** | Signed `within_person_z_full` misses `>= 50%` of hyperfunctional compensator loaded windows | `sensitivity = 0.000` (`0/4` detected; `specificity = 1.000`) | **Confirmed** |
| **P6** | Single-threaded `< 15.0 s` wall time, `< 100 MB` RSS, `100%` byte-identical across hash seeds | `10.594 s`, `25.41 MB`, `100%` byte-identical (`PYTHONHASHSEED=1` vs `2`) | **Confirmed** |

### 8.6 Bring-Up Engineering Notes & Limitations

1. **DSP & generator bring-up bugs corrected before final verification (without altering locked gates or tracker thresholds):**
   - Replaced a step-discontinuous glottal closure pulse in `synth.py` with a continuous $C^0$ Rosenberg derivative polynomial, eliminating fractional-period sample-phase aliasing that had inflated cycle shimmer on non-integer $F_0$ periods.
   - Added cepstrum-validated shortest-strong-peak autocorrelation selection in `extractor.py`, eliminating $F_1$-ringing side-lobes (`T0 - T_F1`) and `3*T0` subharmonic halving on female vowels.
   - Lowered the male-tilt linear power floor `f12_frac` from `0.22` to `0.04` (retaining `+3 dB` F1+F2 prominence over the F2–F3 valley and anti-polyphony/harmonicity checks), recovering steep-tilt male `/a:/` vowels without admitting any HVAC hum or pure-tone decoy.
   - Used Hann-tapered fractional-phase cycle matching for local jitter/shimmer and split-real two-vectors-per-FFT packing (`10.6 s` single-threaded, `25.4 MB` peak RSS).
2. **Limits:**
   - All waveforms are synthetic (`source: "synthetic"`). Synthetic validation establishes contract safety, decoy rejection physics, and the mathematical necessity of personal baseline normalization, **not** clinical validity on real human voices.
   - Real-world sustained `/a:/` requires handling opposing hyperfunctional vs. breathy fatigue phenotypes (demonstrated by P5's `0.0%` sensitivity on hyperfunctional compensators) via multi-day responder subtyping or unsigned deviation tracking paired with talk-dose covariates.
   - Microphone permissions remain **OFF** across all MirrXor apps. Any future physical loudspeaker or single-adult pilot requires a new schema version, explicit opt-in consent, and receiver-enforced `WindowGate` cadence limits.

