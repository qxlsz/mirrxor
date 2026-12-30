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

*End of locked preregistration. Results and scorecard will be appended below after implementation and verification.*
