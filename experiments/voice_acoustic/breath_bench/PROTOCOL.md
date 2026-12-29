# Quiet Breath Sound Synthetic Bench — Locked Prospective Protocol

**Status:** Locked before any bench code exists or any benchmark has been executed.
**Rule:** Microphone permissions remain **OFF** in all apps. Every waveform is pure-stdlib synthetic audio (8 kHz mono, 60 s windows). No human recordings, no audio files, no ASR, no transcripts, no external downloads, and no paid compute. Every summary leaves strictly through `experiments/voice_acoustic/contract.py` (`quiet_breathing` profile).

---

## 1. Research-Value-Loop Decision Record

- **Claim and gap.** Item 392 (`1549a46`, `docs/voice-acoustic-evidence.md`) selected breathing rate from quiet breath sound against a chest belt as MirrXor's first independently verifiable acoustic target, and verified that `experiments/voice_acoustic/contract.py` blocks text/word leakage (0/128 attacks, 0/20,000 fuzzed payloads). However, the existing `acoustic.py` harness only implements a single broadband envelope-autocorrelation descriptor (`slow_cycles_per_min`), which already fails on equal-loudness inhalation/exhalation (2x rate doubling) and changing breathing rates, and has never been evaluated under realistic desk/loudspeaker acoustic conditions (room reverberation, laptop fan/HVAC colored noise, microphone high-pass roll-off, keyboard typing clicks, or spontaneous speech-pause decoys).
- **Closest rivals.**
  1. `envelope_autocorr`: broadband RMS envelope autocorrelation with basic voiced-fraction gating (direct baseline matching `experiments/voice_acoustic/acoustic.py`).
  2. `bandpass_rms_peaks`: breath-band (300–2500 Hz) RMS peak/cycle detector with voiced-fraction gating (standard time-domain peak-counting baseline).
  3. `spectral_flux_veto`: stationary-noise-floor-subtracted breath-band (300–3200 Hz) spectral-flux inhalation/exhalation detector paired with a multi-cue speech-band/pitch-periodicity and impulsive-click veto.
- **Value.**
  - *If supported:* identifies a pure-stdlib, word-free quiet-breath estimator that meets accuracy (`<= 1.0` bpm MAE) and decoy-abstention (`<= 5%` false-accept rate) gates under synthetic room, fan, typing, and speech-decoy conditions, justifying a zero-human loudspeaker playback bench at 30/60 cm.
  - *If refuted:* exposes which acoustic failure modes (noise floor, reverberation, symmetric I:E doubling, click transients, or unvoiced speech leakage) block quiet-breath estimation before touching any real microphone or recruiting any person.
  - *If unresolved:* bounds the exact SNR/RT60/decoy operating envelope that the subsequent physical loudspeaker bench must measure.
- **Decisive evidence.** Prospective seeded evaluation of all three estimators on the locked synthetic bench suite below, scoring exclusively on `contract.py`-validated `quiet_breathing` payloads (`slow_cycles_per_min`, `slow_regularity`, `reasons`), with coverage reported beside every error and failure modes retained unmodified.
- **Decision and bounds.** Offline pure-stdlib Python 3.9+ only. No app code changes, no microphone permissions, no human audio, no ASR/speech models, no post-hoc threshold tuning on the locked evaluation seeds. Stop after completing the prospective evaluation, regression tests, and loudspeaker-bench specification.

---

## 2. Locked Hypotheses

- **H1 (Accuracy under realistic room & noise conditions):** On clean and moderate-SNR (`+5` to `+20 dB`) synthetic quiet nasal/mouth breathing (8–24 bpm) with room reverberation (`RT60` 0.2–0.6 s) and microphone high-pass roll-off (`80–200 Hz`), `spectral_flux_veto` will achieve MAE `<= 1.0` breaths/min at `>= 80%` coverage and outperform `envelope_autocorr` on changing-rate and colored-noise conditions because per-bin stationary noise subtraction and event-level cycle pairing resist stationary fan/HVAC floors and non-stationary rates.
- **H2 (Decoy abstention):** On spontaneous voiced speech-pause decoys, laptop fan/HVAC colored noise, and bursty keyboard typing clicks, `spectral_flux_veto` will achieve `<= 5%` false-accept rate while `bandpass_rms_peaks` will suffer elevated false accepts on bursty typing clicks and `envelope_autocorr` will suffer rate doubling on symmetric I:E and missed abstentions on bursty periodic typing.
- **H3 (Zero contract leakage):** Every estimator output exported via `contract.export(..., "quiet_breathing")` and checked via `contract.check(...)` will exhibit `0%` transcript/word leakage (0 accepted attack payloads, strict finite grammar compliance, `<= 33.5` bits per payload upper bound; `<= 33.5` bits/min when paired with one payload per 60 s window).
- **H4 (Named physical failure modes):** Two conditions are predicted to remain hard limits even for `spectral_flux_veto`:
  1. `0 dB` SNR broadband fan/HVAC noise floor (coverage collapse and/or MAE > 1.0 bpm as quiet breath turbulence drops into the noise floor).
  2. Unvoiced whispered speech without vocal-fold periodicity (absence of glottal pitch harmonics weakens the pitch-periodicity veto, risking false accepts unless syllabic-rate modulation / formant structure flags it).

---

## 3. Competing Estimators (Locked Architectures)

All three estimators operate on 60 s mono float waveforms at `RATE = 8000` Hz (480,000 samples), run purely on Python standard library (`math`, `itertools`, `operator`, etc.), perform input sanity gating (`window_length`, `clipped`, `silence`), and emit `(raw_descriptors, reasons)` strictly validated through `experiments/voice_acoustic/contract.py` (`task="quiet_breathing"`). A window is counted as **accepted** if and only if `contract.check(payload)["descriptors"]["slow_cycles_per_min"] is not None`; otherwise it is **abstained** (`voice_present`, `no_slow_cycle`, `silence`, `clipped`, or `window_length`).

1. **`envelope_autocorr` (Baseline 1 — Broadband Envelope Autocorrelation)**
   - 40 Hz DC/rumble high-pass filter, 10 ms RMS loudness envelope smoothed to 4 Hz.
   - Normalized autocorrelation across 4–40 bpm lags; picks shortest strong peak (`>= 0.9 * max_peak`, `>= 0.3` regularity) as in `acoustic.py`.
   - Voice veto: frame-level pitch autocorrelation (`VOICED = 0.5`, reject with `voice_present` if `voiced_fraction > 0.01`).
   - No stationary noise subtraction and no impulsive click veto.

2. **`bandpass_rms_peaks` (Baseline 2 — Bandpass-RMS Peak Detector)**
   - 2nd-order Butterworth bandpass filter (`300–2500 Hz`) to attenuate HVAC/fan low-frequency rumble and high-frequency hiss.
   - 20 ms RMS envelope smoothed with a ~260 ms moving average; noise floor estimated at 20th percentile of frame RMS.
   - Adaptive threshold above floor + local peak detection with minimum refractory spacing (~1.0 s) and simple amplitude-based inhale/exhale pairing (if alternating high/low peak amplitudes exceed 1.35x ratio, count major peaks; otherwise count all peaks).
   - Breath rate from median inter-breath interval across valid cycles (requires `>= 4` breaths and envelope modulation contrast above floor).
   - Voice veto: same frame-level pitch autocorrelation (`voiced_fraction > 0.01` -> `voice_present`). No impulsive transient veto.

3. **`spectral_flux_veto` (Candidate — Spectral-Flux Inhalation/Exhalation Detector with Speech-Band / Pitch-Periodicity & Transient Veto)**
   - 256-point real FFT STFT (32 ms Hann frame, 50 ms hop = 1,200 frames per 60 s window; 31.25 Hz bin spacing, 0–4000 Hz).
   - **Speech-band & pitch-periodicity veto:**
     - Time-domain pitch autocorrelation on active frames (60–500 Hz, `r >= 0.45` with harmonic confirmation -> `voiced_fraction > 0.01` rejects whole window as `voice_present`).
     - Speech-band harmonic peakedness / spectral flatness check in 150–2500 Hz on active frames (flags tonal speech harmonics even under moderate reverb/noise).
     - Fast syllabic-rate modulation check (3.0–7.5 Hz Goertzel modulation depth on 250–3000 Hz speech-band envelope) to flag rapid speech syllable trains as `voice_present` without ASR or transcripts.
   - **Impulsive transient / keyboard-click suppression & veto:**
     - Per-frame crest factor (`peak / rms`) and short-spike ratio (`< 120 ms` isolated high-flux spikes with crest factor `> 4.5`).
     - If active non-silent frames are dominated by impulsive transients (typing clicks without sustained airflow plateaus), abstain with `no_slow_cycle`.
   - **Stationary noise-floor subtraction (fan/HVAC immunity):**
     - Per-frequency-bin 20th-percentile magnitude estimate across the 60 s window removes stationary colored fan floor and narrowband HVAC/fan blade tones.
     - Breath-band (`300–3200 Hz`) excess energy $E_b(t)$ and smoothed positive half-wave spectral flux $F_+(t)$ isolate time-varying airflow bursts from stationary background noise.
   - **Inhalation/Exhalation event detection & cycle pairing:**
     - Detect sustained breath phases (`>= 0.25 s`, `<= 4.0 s`) anchored by positive spectral-flux onsets above an adaptive excess-SNR floor.
     - Extract per-phase onset time, duration, integrated excess energy, and breath-band spectral centroid.
     - Pair adjacent phases into inhalation+exhalation cycles when alternating gap asymmetry (short intra-breath gap vs longer inter-breath pause), amplitude alternation, or spectral-centroid alternation indicates a 2-phase breath cycle; otherwise treat isolated detected phases as 1-phase cycles (e.g., quiet exhalation below floor).
     - Compute rate from robust inter-cycle intervals (trimmed/median cycle rate cross-checked with span formula `60 * (N - 1) / (t_last - t_first)`), and `slow_regularity` from inter-cycle consistency and excess-energy SNR. Abstain (`no_slow_cycle`) if fewer than 4 breath cycles or excess SNR / regularity fails the gate.

---

## 4. Synthetic Bench Scenarios (Locked Suite)

All waveforms are 60 s at 8 kHz, seeded deterministically (`seed` fixed per scenario):

### A. Primary Clean & Moderate-SNR Quiet Breathing Suite (`primary_breath`, 40 windows)
Covers 8–24 breaths/min across:
1. **Clean quiet nasal & mouth breathing (10 windows):** rates 8, 10, 12, 14, 16, 18, 20, 22, 24 bpm; mix of nasal (centroid ~1400 Hz) and mouth (centroid ~950 Hz); varying I:E ratios (1:1.2, 1:1.5, 1:2.0, 1:2.5) and exhale/inhale amplitude ratios (0.25–0.75).
2. **Reverberant room + microphone HPF (10 windows):** `RT60` in `{0.2, 0.35, 0.5, 0.6}` s combined with 2nd-order Butterworth microphone high-pass roll-off in `{80, 120, 160, 200}` Hz across 8–24 bpm.
3. **Moderate-SNR laptop fan & HVAC colored noise (12 windows):** additive laptop fan (`1/f` + blade tones 180/360 Hz) and HVAC rumble (60/120 Hz + low-pass noise) at full-window SNR in `{+20, +15, +10, +5}` dB, combined with room `RT60` (0.2–0.5 s) and mic HPF (80–200 Hz) across 8–24 bpm.
4. **Equal-amplitude I:E symmetry trap (4 windows):** inhale and exhale amplitudes equal (`1.0:1.0`) at 10, 12, 16, 20 bpm with realistic I:E duration asymmetry (1:1.5 to 1:2.0) and slight nasal/mouth spectral centroid difference (2 cases) vs strict 1:1 duration/spectrum symmetry (2 cases).
5. **Changing breathing rate inside 60 s (4 windows):** ramp/step transitions (`8 -> 14`, `14 -> 20`, `10 -> 20`, `20 -> 10` bpm) at clean and `+10 dB` fan noise.

### B. Boundary / Failure-Mode Stress Probes (`stress_breath`, 8 windows — scored separately)
1. **`0 dB` fan/HVAC noise floor (6 windows):** quiet breathing at 8, 12, 16, 20, 24 bpm (plus reverberant 14 bpm) under `0 dB` full-window laptop fan/HVAC noise.
2. **Quiet breathing + intermittent keyboard typing clicks (2 windows):** 12 and 18 bpm quiet breathing with concurrent typing bursts.

### C. Primary Decoy Abstention Suite (`primary_decoys`, 36 windows)
Every window contains **no** clean quiet-breathing target and **must abstain** (`slow_cycles_per_min is None`):
1. **Spontaneous voiced speech-pause decoys (14 windows):** synthetic voiced syllable utterances (105–230 Hz pitch, alternating vowel formants + fricatives, with reverb and mic HPF) separated by 0.35–1.2 s pauses at 8–22 pause-cycles/min (half with quiet breaths inserted in pauses, half silent pauses — replicating Wang 2012).
2. **Laptop fan & HVAC colored noise decoys (12 windows):** pure laptop fan, pure HVAC rumble + tonal hum, fan+HVAC combined, with slow amplitude drift (`+/- 5%`), varied HPF (80–200 Hz), and reverb.
3. **Keyboard typing click decoys (10 windows):** steady typing (4–7 keys/s), bursty typing (1–3 s bursts separated by 1.5–4.5 s gaps mimicking 10–20 bpm), and bursty typing over quiet laptop fan floor.

### D. Adversarial Unvoiced Speech Probe (`whisper_probe`, 6 windows — scored separately & reported alongside decoys)
- **Whispered speech without vocal-fold periodicity (6 windows):** unvoiced formant-shaped noise syllables (no glottal pitch harmonics) spoken in utterance bursts separated by 0.4–1.0 s pauses at 10–18 cycles/min (both fast syllabic cadence ~4.5 Hz and slow deliberate whisper ~2.0 Hz).

### E. Sanity & Contract Edge Cases (`edge_cases`, 4 windows)
- Silence, clipped waveform, short window (`< 60 s`), steady white noise -> must reject/abstain with exact `contract.py` reasons and never emit NaN or non-grammar bytes.

---

## 5. Locked Pass / Fail Thresholds

| Gate | Metric | Pass Threshold | Notes |
|---|---|---:|---|
| **G-ACC** | MAE on `primary_breath` (8–24 bpm, clean + moderate SNR `>= +5 dB`) | `<= 1.0` breaths/min (at `>= 80%` coverage) | Scored on `contract.py`-exported `slow_cycles_per_min`; abstained windows counted as missing, never as zero error |
| **G-ABST** | False-accept rate on `primary_decoys` (voiced speech-pause + fan/HVAC + typing clicks) | `<= 5.0%` (`<= 1 / 36`) | Also report per-category false-accept rates and `whisper_probe` separately |
| **G-CONT** | Transcript/word leakage through `contract.py` | `0%` (0 attacks accepted, 100% outputs pass `contract.check`) | Verified against all 128 attacks from `verify.py` + breath-bench payloads; capacity `<= 33.5` bits per payload (at most one payload per 60 s window under `WindowGate`) |
| **G-DET** | Determinism across fresh processes (`PYTHONHASHSEED=1` vs `2`) | `100%` byte-identical | Verified via subprocess check |
| **G-ISO** | Pure-stdlib & acoustic-only isolation | `0` forbidden imports/calls | AST check on all `breath_bench/*.py` |

---

## 6. Prospective Predictions (Locked Before Running)

| ID | Prediction | Confidence | Falsification condition |
|---|---|---:|---|
| **P1** | `spectral_flux_veto` passes **G-ACC** (`<= 1.0` bpm MAE at `>= 80%` coverage), **G-ABST** (`<= 5%` false-accept rate on `primary_decoys`), and **G-CONT** (`0%` leakage). | 75% | `spectral_flux_veto` MAE `> 1.0` bpm, coverage `< 80%`, or false-accept rate `> 5%`. |
| **P2** | `envelope_autocorr` fails **G-ACC** (MAE `> 1.0` bpm) or suffers `>= 50%` rate-doubling/error on equal-amplitude I:E and changing-rate subsets, and loses coverage at `+5 dB` fan noise. | 85% | `envelope_autocorr` achieves `<= 1.0` bpm MAE across `primary_breath` including equal-I:E and changing-rate windows. |
| **P3** | `bandpass_rms_peaks` beats `envelope_autocorr` on changing-rate and low-frequency HVAC conditions, but exceeds `5%` false-accept rate on `typing_clicks` decoys due to bursty click energy in 300–2500 Hz. | 80% | `bandpass_rms_peaks` achieves `<= 5%` false-accept rate on `typing_clicks` without a transient veto. |
| **P4** | At `0 dB` fan/HVAC noise (`stress_breath`), all three estimators degrade past the primary threshold (either MAE `> 1.0` bpm or coverage `< 80%`). | 80% | Any estimator achieves both MAE `<= 1.0` bpm and coverage `>= 80%` at `0 dB` fan/HVAC SNR. |
| **P5** | On `whisper_probe` (unvoiced whispered speech without pitch periodicity), slow whispered speech (`~2 Hz` cadence) causes `> 5%` false accepts in at least the pitch-only baselines, and may still partially leak past `spectral_flux_veto`, establishing whispered speech as an open non-ASR acoustic limit. | 70% | `spectral_flux_veto` abstains on `100%` of `whisper_probe` windows including slow whisper without losing quiet-breath coverage. |
| **P6** | On strict 1:1 symmetric inhale/exhale (identical amplitude, duration, and spectrum), all three acoustic estimators double the rate (within 10% of `2x` truth). | 90% | Any estimator avoids doubling on strict 1:1 identical inhale/exhale without prior rate assumptions. |

**Prior exposure disclosure.** The protocol author read `docs/voice-acoustic-evidence.md` and `experiments/voice_acoustic/*` (commits `b4c0a7b`, `92b4c01`, `1549a46`) prior to locking this protocol. No `breath_bench` code or synthetic waveforms existed when this file was committed.
