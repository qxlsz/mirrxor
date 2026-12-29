# Word-free acoustic summary, checked on generated sound

This harness turns one minute of sound into a few numbers and checks that words, samples and contours cannot leave with them. **Every sound is generated.** Nothing here reads an audio file or has been tested on a person. The evidence behind the choices is in [voice-acoustic-evidence.md](../../docs/voice-acoustic-evidence.md).

Python 3.9 or later, standard library only. From the project root:

```sh
python3 -m unittest discover -s experiments/voice_acoustic -t .
python3 -m experiments.voice_acoustic.verify            # print every gate
python3 -m experiments.voice_acoustic.verify --write    # also replace results.json
```

## Gates

The rules were fixed in commit `b4c0a7b`, before any code existed. Measured values are in [results.json](results.json).

| Gate | Result | Detail |
|---|---|---|
| G1 Same bytes in fresh processes | Pass | Two hash seeds, Python 3.9, 3.12 and 3.15 |
| G2 Accuracy on known signals | **Fails for shimmer and formants** | Shimmer misses in 3 of 12 cases, F1 in 4 of 18, F2 in 2 of 18. Pitch, pitch spread, jitter, noise ratio, tilt, loudness cycles and pauses pass every case |
| G3 Order blindness | **Partial** | Five shuffles of 124 syllables give one payload. A rising and a falling glide match in 9 of 12 pairs. The other three differ by one step in one pitch field |
| G4 Refusal | Pass | 0 of 128 attack payloads accepted |
| G5 No echo | Pass | Errors hold one fixed code and no chained parser error |
| G6 Fuzzing | Pass | 0 of 20,000 payloads with inserted text accepted |
| G7 Capacity | Pass | At most 32.1 bits per payload for breathing (exact 25.6; locked ceiling 33.5), 52.7 for voice (exact 43.7). `WindowGate` caps emission to one payload per 60 s window |
| G8 Null behavior | Pass | Silence, clipping, steady noise and short input give nulls and a reason |
| G9 Imports | Pass | Standard library only, no file, network or audio access in the extractor |

**Only the breathing profile is cleared.** The voice profile stays experimental until a pitch field stops separating rising from falling glides.

## What leaves

```json
{"schema":"mirrxor-voice-acoustic/1","source":"synthetic","task":"quiet_breathing","window_s":60,"descriptors":{"unvoiced_fraction":0.60,"pause_count":23,"pause_median_s":1.0,"slow_cycles_per_min":12.0,"slow_regularity":1.0},"reasons":[]}
```

`source` can only be `synthetic`. Real sound needs a new schema version and a review.

| Field | Profile | Meaning | Step |
|---|---|---|---:|
| `unvoiced_fraction` | both | Share of the minute with sound and no pitch | 0.05 |
| `pause_count` | both | Silent gaps of 0.3 s or longer | 1 |
| `pause_median_s` | both | Median length of those gaps | 0.1 |
| `slow_cycles_per_min` | both | Shortest strong repeat of the loudness curve, 4–40 | 0.5 |
| `slow_regularity` | both | How closely the curve repeats, 0–1 | 0.1 |
| `voiced_fraction` | voice | Share of the minute with pitch | 0.05 |
| `pitch_median_hz` | voice | Median over voice cycles | 10 |
| `pitch_spread_st` | voice | 5th to 95th percentile in semitones | 1 |
| `fast_cycles_hz` | voice | Strongest loudness cycle, 1–12 Hz | 0.5 |

These are measured and tested but never exported:

| Withheld | Reason |
|---|---|
| `shimmer_pct`, `f1_hz`, `f2_hz` | Failed the accuracy gate. Formant tracks can also carry words |
| `fast_depth` | Changed with syllable order in the first run |
| `jitter_pct` | Accurate here. Phone brands differ by more than a published patient group |
| `hnr_db`, `tilt_db_per_octave` | Accurate here. Both shift with room and microphone |

A breathing window that contains voice is rejected whole, with every value null.

## Why bytes are checked and not a parsed object

The contract is a finite grammar: fixed names, closed lists, and each number written one way on a fixed grid. No rule accepts free text. The same 128 attacks against two common alternatives:

| Check | Attacks accepted |
|---|---:|
| Forbidden field names | 96 |
| Parse, then require known keys and finite numbers | 10 |
| Finite grammar on the bytes | **0** |

The ten that survive parsing hide a message in places such as a repeated key, an escape, extra digits, spacing or field order. For example `130.104101108112` is a valid number that spells "help".

## Independent audit and contract hardening

[test_contract_audit.py](test_contract_audit.py) attacks the contract with a second reader of the format that shares no code with it. **No bypass was found**, and 0 of 128 attacks, 0 of 20,000 fuzzed payloads, and 0 of 115 rebuilt valid-byte attacks hold under both default `CLEARED` and opt-in `TASKS` (72 tests total across Python 3.9, 3.12, and 3.15 single-threaded). All five contract gaps pinned in [section 11g](../../docs/voice-acoustic-evidence.md#11g-open-gaps-and-fixes) are now closed in `contract.py` and verified as strict passing assertions ([section 12](../../docs/voice-acoustic-evidence.md#12-contract-hardening-and-branch-unification)):

- **Uncleared profiles rejected by default.** `check` and `export` default to `allowed=CLEARED` (`("quiet_breathing",)`). `speech` and `sustained_vowel` payloads (including the legacy `"chest pain"` numeric-encoding payload) raise `ContractError("task_not_allowed")`.
- **Per-payload bit budget and 60 s cadence gate.** Capacity is stated accurately per payload (`<= 32.1` bits/payload upper bound, exact `25.6` bits/payload for `quiet_breathing`; 6 letters no longer fit, max 5 letters over 27 symbols). `WindowGate` enforces at most one accepted payload per non-overlapping 60 s window (`ContractError("rate_limited")` otherwise).
- **No overflow and no echoed task names in `export`.** `±sys.float_info.max` and `±10**400` cleanly become `null` + `"out_of_range"` (no `OverflowError`). Unknown task names raise `ContractError("unknown_task")` with no `KeyError` and no echoed input.
- **Strict null-reason consistency and physical 60 s windows.** Task-invalid reasons are excluded from the grammar; partial reasons must match their exact null fields; impossible pause durations (>86% of `(pause_count, pause_median_s)` pairs), >100% sound, and contradictory sound+pause totals raise `ContractError("impossible_window")`.
- **Remaining operational rules.** Store the raw payload bytes (parsing and re-serializing turns `0.60` into `0.6`, which is refused). Enforce `WindowGate` or receiver-side rate limiting across processes, because stateless `check` cannot bound send frequency alone.

## What it gets wrong

| Generated minute | True breaths | `slow_cycles_per_min` | `pause_count` |
|---|---:|---:|---:|
| Inhalation and exhalation equally loud | 12 | 24.0 | 23 |
| Rate changes from 10 to 20 per minute | 15 | 10.0 at regularity 0.91 | 29 |
| Speech where half of the pauses hold no breath | 10 | 23.1 | 19 |

So no field is called a breathing rate. The second row is a confident wrong answer, and a [Chinese airflow study](https://zgylqxzz.xml-journal.net/article/doi/10.3969/j.issn.1671-7104.2018.06.001) reported the same weakness.

## Limits

- Accuracy on generated signals says nothing about people, rooms or microphones.
- A hostile extractor can still hide up to 32.1 bits per payload (exact 25.6 bits/payload, at most 5 letters over 27 symbols) in valid breathing numbers — less than one second of speech at [39 bits per second](https://doi.org/10.1126/sciadv.aaw2594) when gated to one payload per 60 s window via `WindowGate`. Recomputing from the sound exposes a changed number, but only for someone who holds the sound.
- The contract limits what leaves. It does not anonymize, `source="synthetic"` is a schema label rather than hardware provenance, `WindowGate` is per-instance (cross-process rate limiting requires receiver/transport enforcement), and sound still exists in memory before it is summarized.

## Synthetic quiet-breath bench (`breath_bench/`)

Following [voice-acoustic-evidence.md](../../docs/voice-acoustic-evidence.md), [`breath_bench/`](breath_bench/PROTOCOL.md) prospectively evaluates three pure-stdlib quiet-breath estimators across 94 seeded 60 s synthetic scenarios (8 kHz mono, no recordings, no ASR, microphone permissions OFF in all apps), exporting every summary strictly through `contract.py` (`quiet_breathing` profile).

Run from the project root (single-process by default; `MIRRXOR_WORKERS=1`):

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 python3 -m unittest discover -s experiments/voice_acoustic -t .
OMP_NUM_THREADS=1 python3 -m experiments.voice_acoustic.breath_bench.bench
OMP_NUM_THREADS=1 python3 -m experiments.voice_acoustic.breath_bench.bench --write
```

### Prospective comparison (protocol locked in `9b15d87`, measured in [breath_bench/results.json](breath_bench/results.json))

Locked pass thresholds: **G-ACC** `<= 1.0` breaths/min MAE at `>= 80%` coverage on `primary_breath` (40 windows, 8–24 bpm clean + moderate SNR `+5` to `+20 dB`, room `RT60` 0.2–0.6 s, mic HPF 80–200 Hz, equal-amplitude I:E, changing rates); **G-ABST** `<= 5.0%` false-accept rate on `primary_decoys` (36 windows: 14 spontaneous voiced speech-pause, 12 laptop fan/HVAC, 10 keyboard typing clicks); **G-CONT** `0%` transcript/word leakage through `contract.py`.

| Estimator | Primary MAE (all 40) | Primary MAE (excl. 2 strict 1:1) | Primary coverage | Changing rate MAE / cov | Primary decoys FA | Typing clicks FA | Whisper probe FA (6 unvoiced) | 0 dB fan/HVAC MAE / max / cov | Contract leaks | Primary gates |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `envelope_autocorr` | 1.454 | 0.573 | 87.5% (35/40) | 17.289 / 25.0% | 13.9% (5/36) | 50.0% (5/10) | 100.0% (6/6) | 0.043 / 0.072 / 83.3% | 0 / 282 | **Fail** (G-ACC, G-ABST) |
| `bandpass_rms_peaks` | 1.998 | 1.248 | 95.0% (38/40) | 0.155 / 100.0% | 22.2% (8/36) | 80.0% (8/10) | 100.0% (6/6) | 1.114 / 3.025 / 83.3% | 0 / 282 | **Fail** (G-ACC, G-ABST) |
| `spectral_flux_veto` | **0.846** | **0.060** | **95.0% (38/40)** | **0.136 / 100.0%** | **0.0% (0/36)** | **0.0% (0/10)** | **100.0% (6/6)** | 0.743 / 2.025 / 83.3% | **0 / 282** | **Pass** (G-ACC, G-ABST, G-CONT) |

All three estimators rejected `14/14` spontaneous voiced speech-pause decoys as `voice_present`, `12/12` pure fan/HVAC decoys (`no_slow_cycle` or `voice_present`), and `4/4` edge cases (`silence`, `clipped`, `window_length`, `no_slow_cycle`), with `0/128` contract attacks accepted and `32.1` bits per payload upper bound (exact `25.6` bits/payload; locked ceiling `<= 33.5`). On `breath_plus_clicks` (2 windows), `spectral_flux_veto` achieved `0.067` bpm MAE at `100%` coverage.

### Failure modes and limits discovered

1. **Unvoiced whispered speech without vocal-fold periodicity (`6/6` = `100%` false accepts across all estimators):** Even `spectral_flux_veto`'s 3.0–7.5 Hz syllabic-modulation check missed fast whispered speech because random syllable durations smeared the narrowband Goertzel peak. Including whispered speech raises `spectral_flux_veto`'s decoy false-accept rate from `0.0%` (`0/36`) to `14.3%` (`6/42`). Quiet-breath monitoring must therefore still require an explicit non-speaking quiet session; pitch-periodicity vetoes alone cannot block unvoiced whispers without ASR.
2. **`0 dB` fan/HVAC noise floor:** At `0 dB` full-window SNR, `bandpass_rms_peaks` degraded to `1.114` bpm MAE (max `3.025` bpm), and `spectral_flux_veto` saw single-window errors up to `2.025` bpm (`snr00_16_fan`) and `1.572` bpm (`snr00_24_both`). Real desk breathing at 30–60 cm can fall below `0 dB` in-band SNR, where coverage will drop sharply.
3. **Strict 1:1 symmetric inhalation/exhalation (`2/2` = `100%` doubled in all estimators):** When inhalation and exhalation are identical in loudness, duration, gap, and spectrum, every acoustic estimator doubles the rate (`12 -> 24`, `20 -> 38–40` bpm). When amplitudes are equal (`1.0:1.0`) but I:E duration (`1:1.6–1:2.0`) or spectral centroid differs (`equal_amp_ie_asymmetric`), `spectral_flux_veto` avoids doubling (`0.076` bpm MAE) while `bandpass_rms_peaks` still doubles (`13.24` bpm MAE).
4. **Strong 60/120 Hz HVAC tonal hum triggering `voice_present`:** All three estimators abstained (`voice_present`) on `3/3` pure-HVAC breathing windows at `<= +10 dB` SNR (`snr10_10_hvac`, `snr05_18_hvac`, `snr00_20_hvac`) because the 120 Hz blower tone falls inside the 60–500 Hz pitch range during breath pauses. This fails safe (0% false accept) but costs coverage (`83.3%` on `moderate_snr_fan_hvac`).
5. **Pre-finalization audit notes:** During initial bring-up, (a) calling `acoustic.describe` directly on jittered spontaneous speech exposed a latent infinite loop in `acoustic._cycles` when parabolic `bend` is tiny negative; `estimate_envelope_autocorr` therefore short-circuits on `voice_present` before `_cycles` (keeping `acoustic.py` unchanged), and (b) three synthetic-generator bugs in `synth.py` (narrowband 350 Hz whisper resonator and 220–420 Hz click sinusoid accidentally triggering `voice_present`, and pink-only fan noise lacking broadband exit hiss) were corrected before the final benchmark run without changing estimator thresholds.

### Next step: zero-human loudspeaker bench protocol

Keep microphone permissions **OFF** in all MirrXor apps. Before any single-adult recording, run a physical loudspeaker bench playing these synthetic waveforms in a real room:

- **SPL calibration:** Match loudspeaker playback level at 30 cm to a sound-level meter reading of real quiet nasal/mouth breathing (typically 25–35 dB SPL above noise floor, never boosted artificially).
- **Distances and conditions:** 30 cm and 60 cm desk microphone placement; lossless mono `>= 16 kHz` downsampled to 8 kHz with OS noise suppression, echo cancellation, and AGC turned **off**; test quiet room, real laptop fan/HVAC, real keyboard typing, and played-back speech/whisper decoys.
- **Stop / gate rules (fixed before playback):** Stop before any human recording if 30 cm quiet/moderate-SNR MAE exceeds `0.5` breaths/min or `> 10%` of windows exceed `0.5` bpm error, or if real-room speech/fan/typing decoy false-accept rate exceeds `5%`.

