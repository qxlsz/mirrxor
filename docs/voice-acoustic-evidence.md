# Nonverbal voice and breathing evidence for MirrXor

**Status at this commit: questions, criteria and predictions only.** No literature search had been run for this brief and no harness code existed. Results go below this section in a later commit. Any change to a locked line will be listed as a deviation.

## 1. Locked before the search

### Decision record

- **Claim and gap.** Track S1 in the [training strategy](training-strategy.md) assumes that nonlexical sound can estimate breaths per minute against an effort belt. The repository has not tested that assumption against the literature. The 闻诊 entries in [china-papers.md](china-papers.md) place spirometry next to clinician pattern labels without a rule for telling them apart.
- **Closest rivals.** A constant personal median for rate. Age, sex and height for lung function. Shoulder and chest video on branch `qxlsz/sprint-belt-sync` for breathing. Any sound estimate has to beat these to be worth recording a voice.
- **Value.** Support gives one target, one reference and one protocol. Refutation keeps the microphone off and avoids a recording that is hard to anonymize. An unresolved answer names the missing measurement.
- **Decisive evidence.** Published error in physical units against an instrument, from an air microphone, on people the method was not fitted to.
- **Decision and bounds.** Public metadata, abstracts and open papers only. No participant files, health data downloads, uploads, paid compute or Hub releases. Stop searching when every target below has its best English and Chinese candidates read at abstract level or better, or a documented empty search.

### Questions

1. Which nonverbal sound cues have been scored against an independent instrument, and with what error?
2. What does Chinese medicine listening research (闻诊) use as ground truth?
3. Which single target should MirrXor test first?
4. Can a summary format keep words and raw audio from leaving the extractor, and how much could still leak through its numbers?

### Reference classes

| Class | Reference | Counts as physiological validation |
|---|---|---|
| R1 | Instrument recorded during the same sound | Yes |
| R2 | Instrument or laboratory value from the same visit or night, recorded separately | Yes, for between-person claims only |
| R3 | Instrument or laboratory test decides who enrols. Sound is then compared between groups | No |
| R4 | Practitioner pattern, listener rating or questionnaire | No |

### Candidate targets

T1 breathing rate during speech. T2 inhalation or pause timing during speech. T3 breathing rate from quiet breath sound. T4 heart rate from voice. T5 lung function from voice, breath or cough. T6 sleep apnea severity from voice or snoring. T7 oxygen saturation from voice. T8 Chinese medicine pattern or constitution from voice.

### Eligibility criteria

- **E1** Two or more peer-reviewed studies from different teams compare a sound-derived value with an R1 or R2 instrument.
- **E2** At least one reports error or agreement in the units of the target.
- **E3** At least one tests people who were not used for fitting, or uses no fitting.
- **E4** At least one uses an air microphone such as a phone, headset or desk microphone. Stethoscopes and neck contact sensors do not count.
- **E5** The quantity changes within one person during one session, so age, sex, height and microphone cannot produce the right answer.
- **E6** The reference costs under US$500 and needs no clinic and no forced maneuver.
- **E7** Every input is on the acoustic-only list: pitch, jitter, shimmer, harmonics-to-noise ratio, spectral tilt, formants, amplitude modulation, voiced and unvoiced pause intervals. No words and no recognizer.

**Decision rule.** Choose the target that passes E1–E4 and the most of E5–E7. Ties go to the lower consent burden. If nothing passes E1–E4, recommend no target.

**Direction change.** If published pause detection scored against airflow or a belt misses or invents 20% or more of breaths, pause intervals may not be reported as breathing. The target then becomes inhalation events, and pauses stay a descriptor.

### Other explanations to rule out

- **Covariates.** Age, sex, height or body mass predicts the label without sound.
- **Recording chain.** Microphone, room, codec or site separates the groups.
- **Grammar.** Pauses follow sentences and turns, with or without a breath.
- **Narrow range.** A constant scores well because rates cluster near the mean.
- **Circular labels.** The practitioner listened to the voice before labelling it.
- **Shared people.** Clips of one person sit in both training and test sets.

### Predictions

| ID | Prediction | Confidence |
|---|---|---:|
| P1 | T1 or T2 is selected | 80% |
| P2 | The best person-separated speech result has a mean rate error of 1–3 breaths/min or 5–15% | 75% |
| P3 | At least three quarters of included 闻诊 studies rest on R3 or R4, and none is R1 | 85% |
| P4 | Under half of the studies estimating lung function from voice or cough report a baseline of age, sex and body size on the same split | 70% |
| P5 | At least one measurement study shows a microphone or codec change moving jitter or shimmer by as much as a reported disease difference | 70% |
| P6 | Chinese phonetics work records belts during Mandarin speech but gives no error for a sound-only estimate | 60% |
| P7 | No included study tests the same people on later days with locked processing | 60% |

**Prior exposure.** These predictions are not blind. The author had read the repository's existing notes and has general knowledge of this literature.

### Search plan

PubMed, Europe PMC, Crossref, OpenAlex, arXiv, the ISCA Archive, and Chinese publisher or index pages that answer without an account. English terms combine speech breathing, breath sound, respiratory rate, respiratory belt, pneumotachograph, spirometry, polysomnography, oximetry, ECG, jitter, shimmer and microphone. Chinese terms combine 闻诊, 声诊, 语音, 嗓音, 声学特征, 呼吸带, 呼吸重置, 肺功能, 鼾声, 多导睡眠, 气虚 and 体质. Include primary human studies that state their reference. Count preprints separately. Exclude word-based features, stethoscope-only classification and self-reported infection labels. Reviews are leads only.

### Harness gates

The harness generates every waveform. It reads no audio file.

| Gate | Pass rule |
|---|---|
| G1 Determinism | Byte-identical payloads across two processes with different hash seeds |
| G2 Accuracy | Pitch within 1%. Pitch spread within 0.5 semitone. Jitter within 0.3 points. Shimmer within 1 point. Harmonics-to-noise within 2 dB from 5 to 20 dB. Tilt within 1 dB per octave. First two formants within 10%. Modulation rate within 0.25 Hz and depth within 0.1. Pause count exact and median pause within 50 ms |
| G3 Order blindness | A rising and a falling pitch glide give the same payload. So do two orders of the same vowel-like segments |
| G4 Refusal | Every raw audio, transcript, word, phoneme, timing list, path and identity field is refused, in keys or values, at any depth |
| G5 No echo | A refusal message never repeats refused content |
| G6 Fuzzing | None of 20,000 seeded payloads with inserted text is accepted |
| G7 Capacity | The number of distinct valid payloads is finite and at most 2^128 per 60 s window |
| G8 Null behavior | Silence, noise, clipping and short input give nulls with a reason, never NaN |
| G9 Imports | Standard library only, with no audio, network or speech module |

**Expected weak points.** Formants at high pitch, harmonics-to-noise near 20 dB, and jitter at a low sample rate. A gate that fails stays in the report as a failure.
