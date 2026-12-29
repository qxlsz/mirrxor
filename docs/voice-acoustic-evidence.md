# Nonverbal voice and breathing evidence for MirrXor

**Keep the microphone off in every app. Test one thing first: breathing rate from the sound of quiet breathing, against a chest belt.**

- **Speech should wait.** In spontaneous speech the best pause rule found 1,101 of 1,106 real inhalations and added 412 that never happened. The only trained model here that reports both missed and extra breaths gets 22.6% wrong, tested on a handful of readers.
- **Listening diagnosis (闻诊) cannot supply ground truth yet.** Twelve of 14 studies rest on practitioner patterns, questionnaires or theory. Some of those labels already include how the voice sounds.
- **The locked prediction was wrong.** Speech was expected to win at 80% confidence. Applying the locked rule selects quiet breath sound.
- **The export format holds.** On generated sound, 0 of 128 attack payloads got through. Shimmer and formants failed their accuracy check and are withheld.

Checked 2026-12-29 from public abstracts, open papers and registries. The comparison covers 54 studies, 7 of them in Chinese: 38 scored against an instrument or laboratory test, 15 resting on ratings, questionnaires or theory, and 1 that does not say. No participant file, health dataset, upload, paid service or model release was used.

<details>
<summary><b>1. Questions, criteria and predictions, locked in commit <code>b4c0a7b</code> before the search (unchanged)</b></summary>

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

</details>

## 2. What the search changed

| Prediction | Outcome |
|---|---|
| P1 Speech rate or speech timing is selected (80%) | **Wrong.** Quiet breath sound is selected, see [section 5](#5-which-target-first) |
| P2 Best speech error is 1–3 breaths/min (75%) | Supported. 1.0 on 20 people and 1.9 on 335 unseen people |
| P3 At least three quarters of 闻诊 studies rest on R3 or R4, none on R1 (85%) | Supported. 12 of 14, and none is R1 |
| P4 Under half of lung function studies test age, sex and body size alone (70%) | Supported where the full text was open, 1 of 4. Three more were read as abstracts only |
| P5 A device change moves jitter or shimmer as much as a disease does (70%) | Supported, see [section 4](#4-what-else-could-explain-a-result) |
| P6 Mandarin belt studies give no error for a sound-only estimate (60%) | Supported for the two studies read. Two more were not open |
| P7 No study tests later days with locked processing (60%) | Unresolved. [Ren 2015](https://doi.org/10.1109/infocom.2015.7218494) followed six sleepers for six months, but its abstract names no reference |

**The locked direction change applies.** Pause counting invented 37% extra breaths in spontaneous speech, above the 20% limit. Pauses stay a descriptor and may not be reported as breathing.

## 3. Sources, separated by reference

R1 is an instrument recorded during the same sound. R2 is an instrument or laboratory value from the same visit or night. R3 only decides who enrols. R4 is a practitioner, listener or questionnaire. **Only R1 and R2 count as physiological validation.** † means only the abstract was open. For the rest, the open text was checked for its reference, data split and error.

### 3a. Instrument reference, English-language studies

| Study | Sound | Reference | Result | Caution |
|---|---|---|---|---|
| [Wang 2010](https://doi.org/10.3758/BRM.42.3.791) | Reading, 16 adults | R1 airflow mask | Pauses of 250 ms or more found all 273 inhalations and added 43 | Threshold chosen on the same data |
| [Wang 2012](https://doi.org/10.3758/s13428-012-0194-0) | Spontaneous speech, same setup | R1 airflow mask | Pauses of 300 ms or more found 1,101 of 1,106 and added 412. Two of three listeners agreeing found 1,068 and added 12 | Mask held to the face |
| [Nallanthighal 2019](https://doi.org/10.21437/interspeech.2019-1796) | Speech, 20 adults | R1 chest and abdomen belts | 1.0 breaths/min error on held-out people, 91.2% of breaths found | Extra breaths not reported |
| [Nallanthighal 2020](https://doi.org/10.1109/icassp40776.2020.9053753)† | Speech, 40 people | R1 belt signal | 5.6% rate error, 88% of breaths found | Same laboratory |
| [Schuller 2020](https://doi.org/10.21437/interspeech.2020-32) | Spontaneous speech, 49 people | R1 piezoelectric belt | Correlation 0.731 with the belt signal | No error in breaths/min |
| [Pessanha 2026](https://doi.org/10.1145/3776574.3831208)† | Same recordings | R1 belt | Correlation 0.806 | Reports that earlier work is hard to repeat without open code or data |
| [Mitra 2024](https://arxiv.org/abs/2407.13035), workshop paper | Reading, 26 people | R1 belts, corrected by hand | 1.6 breaths/min. 22.6% of inhalations missed or invented | Held-out groups of 3 and 4 people. The split for this table is not stated |
| [Abrol 2025](https://doi.org/10.1159/000544913) | Conversation and reading, 1,005 adults | R1 chest and abdomen belts | 1.86 breaths/min on 335 unseen people, 82% within 3 | Uses speech encoders. No comparison with a constant guess |
| [Wang 2025](https://doi.org/10.1145/3737901.3768369) | Speech after exercise | R1 belt, read by three annotators | Detected 89% of grammar pauses and 55% of breath-only pauses | Small public dataset |
| [Nam 2016](https://doi.org/10.1109/JBHI.2015.2480838)† | Quiet breathing, phone or headset under the nose, 10 people | R1 chest and abdomen bands | Median error under 1% from 6 to 90 breaths/min, usable at 30 cm | Blocked noses often doubled the rate. Neck placement was poor |
| [Dafna 2015](https://doi.org/10.1109/EMBC.2015.7319754)† | Sleep, room microphone, 204 people | R1 belts in a sleep laboratory | 2.44% mean error per 30 s | Correlation per 30 s only 0.68. Sleeping breath is louder |
| [Romano 2023](https://doi.org/10.3390/bios13060637) | Breath sound in a face mask, 10 people | R1 flowmeter | At most 0.5 breaths/min error at rest, 1.7 overall, 3.8 running | Mask microphone |
| [Orlikoff 1989](https://doi.org/10.1121/1.397560)† | Sustained vowel | R1 heart cycle | Pitch moves 0.5–1.0% with each beat | No heart rate estimate |
| [Hafkamp 2026](https://doi.org/10.1121/10.0047650)† | Sustained vowel, 17 people | R1 ECG | Loudness follows the heartbeat | No heart rate estimate |
| [Schuller 2013](https://doi.org/10.1109/icassp.2013.6639064)† | Vowels and breathing, 19 people | R1 heart rate | 8.1 BPM error for known speakers | Worse for new speakers |
| [Xu 2022](https://doi.org/10.1145/3560905.3568508)† | Speech, 43 people | R1 heart events | Under 11.1% timing error | Split not stated in the abstract |
| [Saleheen 2020](https://doi.org/10.1145/3379503.3403543)† | "Aaaa" vowel, 201 people | R2 lung function | 7.4–11.35% error | No body-size comparison in the abstract |
| [Chun 2020](https://doi.org/10.1109/percom45495.2020.9127380)† | Speech, 201 people | R2 FEV₁/FVC | 8.6% error | Same count of 201 in all three of these studies, so probably one group of people |
| [Vatanparvar 2021](https://doi.org/10.1109/EMBC46164.2021.9630077)† | Reading, 201 people | R2 lung function | 12% normalized error | As above, no body-size comparison in the abstract |
| [Alam 2022](https://doi.org/10.3389/fdgth.2022.750226) | Reading during an airway challenge, 26 people with asthma | R2 FEV₁ | About 11 points of percent predicted | Split by recording. No single feature correlated strongly |
| [Elshebl 2025](https://doi.org/10.1055/s-0045-1811696) | Voice, 40 people with COPD | R2 spirometry | Jitter and shimmer rise as FEV₁ falls (r −0.76) | No held-out test |
| [Espinoza-Cuadros 2016](https://doi.org/10.1186/s12938-016-0138-5) | Speech, 426 men | R2 sleep study | Correlation 0.30 with apnea severity, 0.63 with age | Traces earlier strong results to weak methods |
| [Ben Or 2016](https://doi.org/10.1109/EMBC.2016.7591411)† | Speech before sleep, 198 men | R2 sleep study | 10.8 events/h error | Men only |
| [Gauy 2025](https://doi.org/10.1016/j.ibmed.2025.100331) | Ward speech, 566 recordings | R1 pulse oximeter | Correlation with SpO₂ at most 0.3. Authors call it unfeasible | Respiratory insufficiency scored 99.9%, but patients were recorded on wards and controls online, with ward noise added to both |
| [Van Puyvelde 2020](https://doi.org/10.3357/AMHP.5390.2020)† | Speech in a low-pressure chamber, 8 people | R1 set altitude | Pitch and voice onset shift | No SpO₂ estimate |

### 3b. Instrument reference, Chinese-language studies and Chinese cohorts

| Study | Sound | Reference | Result | Caution |
|---|---|---|---|---|
| [Li 2018, in Chinese · 基于呼吸音的呼吸率监测方法研究](https://zgylqxzz.xml-journal.net/article/doi/10.3969/j.issn.1671-7104.2018.06.001)† *(Breathing rate from breath sound)* | Breath sound | R1 nasal airflow pressure | Feasible while the rate is steady | **Could not follow a changing rate.** Sample size not in the abstract |
| [杨锋、孔江平 2017 · 汉语普通话不同文体朗读时的胸腹呼吸特性](http://jst.tsinghuajournals.com/CN/rhhtml/20170211.htm) *(Chest and abdomen breathing while reading Mandarin)* | 90 texts read by 4 announcers | R1 chest and abdomen belts | Breathing resets follow paragraph, sentence and clause | No sound-only estimate |
| [Che 2011](https://doi.org/10.1159/000324211)† | Mandarin reading, 40 adolescents, 20 with hearing loss | R1 airflow mask | Breath positions differ between groups | No sound-only estimate |
| [侯丽敏等 2019 · 基于鼾声的声学特征估计睡眠呼吸暂停指数](https://doi.org/10.12066/j.issn.1007-2861.1942)† *(Apnea index from snoring)* | Snoring, 120 people | R2 sleep study | Correlation 0.956, severity right in 80% | One centre |
| [Hou 2021](https://doi.org/10.3389/fdgth.2020.613725)† | Snoring, 93 to fit and 120 to test | R2 sleep study | Severity right in 87.5% | Same group |
| [叶自强、彭健新 2024 · 基于鼾声特征的呼吸暂停低通气指数预测](https://search.napstic.cn/literature/periodical/010sxjs202406016)† *(Apnea index from snoring features)* | Whole-night snoring | R2 sleep study | Correlation 0.813 | Sample size not in the abstract |
| [Yang 2012, in Chinese](https://pubmed.ncbi.nlm.nih.gov/22730820/)† *(Snoring in sleep apnea)* | Snoring, 31 people | R1 sleep study | Snores after an apnea are higher in frequency | Group comparison |
| [Ding 2021](https://doi.org/10.1007/s11325-020-02168-0)† | Mandarin vowels and nasals, 151 men | R2 sleep study | Severity class right in 78.8% | No covariate baseline in the abstract |
| [Zhou 2026](https://doi.org/10.3389/fdgth.2026.1986782) | Repeated Mandarin phrase, 74 healthy adults | R2 spirometry | Adding speech raised R² for FEV₁ from 0.298 to 0.397 | **Age, sex and BMI alone did better for FVC and MVV** |
| [Xu 2022](https://doi.org/10.3389/fpubh.2022.1015876) | Cough, 133 people | R2 spirometry | R² 0.86 for FEV₁ | 309 coughs split 247 to 62, so people can repeat. Age, sex, height and weight are inputs |
| [Xu 2023](https://doi.org/10.1038/s41598-023-49334-4) | Cough, 150 people | R2 spirometry | R² 0.94 for FEV₁ | 371 coughs split 309 to 62. Same inputs |
| [Zhou 2026, cough](https://doi.org/10.1038/s41533-026-00486-6)† | Cough, 722 people at four other hospitals | R2 spirometry and diagnosis | AUC 0.94 for COPD | Diagnosis class, not a measurement over time |

### 3c. 闻诊 and constitution studies

| Study | Sound | Reference | Result | Caution |
|---|---|---|---|---|
| [Lu 2025](https://doi.org/10.3389/fmed.2025.1507546), Shanghai University of TCM | Voice, 350 people | **R2** pathology | Test AUC 0.650 for sound, 0.654 for clinical data, 0.714 for both | Intervals overlap. No external site |
| [沙娇娇等 2024 · 149例慢性阻塞性肺疾病患者的语音特征研究](https://doi.org/10.11842/wst.20231019004) *(Voice of 149 people with COPD)* | Five vowels, 149 patients and 39 controls | R3 spirometry, then **R4** two senior practitioners | Group differences | One pattern is defined partly by 声低气怯, a low, timid voice. Many comparisons |
| [Chiu 2000](https://doi.org/10.1016/s0169-2607%2800%2900055-9)† | Voice | **R4** qi and yin deficiency | Zero crossings separate groups | Label source not in the abstract |
| [Wang 2006, in Chinese](https://doi.org/10.3736/jcim20060103)† *(Female age and the theory of five tones)* | Voice, 84 healthy women | **R4** theory only | Tone frequencies differ by age | No health measurement |
| [de Barros 2007](https://doi.org/10.3727/036012907815844039)† | Vowel pitch | **R4** tones assigned with an O-ring grip test | Suggested as a complement | No instrument for the organ claim |
| [Yan 2009](https://doi.org/10.1504/IJFIPM.2009.030831)† | Vowel | **R4** patterns | Groups separated | Label source not in the abstract |
| [Chen 2010](https://doi.org/10.3736/jcim20101005)† | 308 voice samples | **R4** deficiency and excess | Groups separated | As above |
| [Yan 2012](https://doi.org/10.1155/2012/247012) | One second of /a/ | **R4** patterns | Over 90% accuracy | Qi deficiency is described partly by a "small voice" |
| [Su 2013](https://doi.org/10.1089/acm.2012.0478)† | One second of /a/, 281 people | **R4** constitution score | Qi deficiency had higher pitch | Theory expects a lower voice |
| [Yan 2014](https://doi.org/10.1155/2014/502348) | One second of /a/, 229 people | **R4** patterns within chronic bronchitis | 79.5% accuracy | Yin deficiency is described partly by a "hoarse voice" |
| [Lai 2022](https://doi.org/10.3389/fpsyg.2022.1043955) | Vowels and words, 48 students | **R4** questionnaire | 81.5% accuracy | 720 clips. A split by person is not stated |
| [Chen 2023](https://doi.org/10.1145/3634875.3634891)† | Voice, 34 people | **R4** questionnaire | 82.7% accuracy | 700 clips |
| [Wang 2024](https://doi.org/10.1186/s13020-024-00973-3) | Read characters, 2,791 recordings | **R4** questionnaire, reviewed by two investigators | Validation accuracy 84–87% | A split by person is not stated |
| [Shen 2024](https://doi.org/10.1016/j.jtcms.2024.03.008)† | Voice with tongue and face data | **Unclear** source of pulse labels | 92.7% accuracy | Not counted as R1 to R4 |

**Why these labels cannot be ground truth.** The voice is part of the label. Three pattern studies describe their groups partly by how people sound. The standard [60-item constitution questionnaire](https://doi.org/10.1186/s13020-024-00992-0) asks "Was your voice weak when talking?". A voice model trained on such a label partly relearns that answer. This does not show that 闻诊 is wrong. It shows that these studies cannot tell.

Two items were read and not counted. A [Taiwanese government report](https://mohw.gov.tw/dl-28632-3d62b937-2da1-4bbe-b726-97dcd7b2351a.html) (邱創乾, 中醫藥年報 27(6)) compared 16 people with normal and 10 with low vital capacity, and separately graded qi deficiency by at least three physicians. Mean age rose with grade from 38 to 48. A registered trial at the same hospital, [NCT05739266](https://clinicaltrials.gov/study/NCT05739266), plans vital capacity, a step test and qi deficiency together. It has posted no results.

### 3d. English studies that look instrument-based and are not

| Study | Reference actually used | Result |
|---|---|---|
| [Kumar 2021](https://doi.org/10.1109/EMBC46164.2021.9629661) | R4 breaths counted by ear in 3,003 clips from 21 people | Concordance 0.76 |
| [Harvill 2025](https://doi.org/10.1109/JTEHM.2024.3418345) | R4 breaths marked by people watching video of 19 emergency patients | 3.7 breaths/min from sound, 2.5 from video |
| [Arafath K. 2019](https://doi.org/10.23919/eusipco.2019.8902730)† | R4 listening and thermal video | 4.5 breaths/min |

## 4. What else could explain a result

| Confounder | Evidence | Control for any MirrXor test |
|---|---|---|
| **Phone and microphone** | Jitter differs by 0.17 points between Apple and Samsung phones in a [meta-analysis](https://doi.org/10.1044/2025_AJSLP-25-00140)†. Sleep apnea patients and controls differed by [0.12](https://doi.org/10.1007/s11325-014-1092-8)† | One fixed device per comparison. Never pool devices silently |
| **Room** | Clinic rooms moved shimmer by [5.9–8.5 points](https://doi.org/10.1016/j.jvoice.2018.10.016) against a 2.8% studio value. The apnea difference was 0.28 | Same room and distance. Measure background noise first |
| **Codec** | MP3 compression changed noise ratio and shimmer. Pitch and jitter [held](https://doi.org/10.1016/j.jvoice.2020.12.005)† | Lossless sound, no noise suppression or automatic gain |
| **Loudness and vowel** | Voice level had the [largest effect](https://doi.org/10.1016/j.jvoice.2009.07.002)† on jitter and shimmer | Do not read them without a level reference |
| **Age and sex** | Speech breathing changes with age in [men](https://doi.org/10.1044/jshr.3003.351)† and [women](https://doi.org/10.1044/jshr.3202.353)†. Voice predicts age better than apnea (0.63 against 0.30) | Within-person change first. Otherwise report age, sex and body size alone on the same split |
| **Speaking task** | Pause counting added 16% extra breaths in reading and 37% in spontaneous speech. Abrol found about 14 breaths/min in speech and 18 at rest | Never compare a speaking rate with a resting rate |
| **Nose and mouth** | Blocked noses often doubled the estimate (Nam). [Four days of recordings](https://doi.org/10.1121/10.0047481)† show stable personal habits | Log congestion. Report doubling and halving |
| **Shared people** | Clip splits in Xu 2022, Xu 2023 and Alam 2022. No person split stated in Lai 2022 or Wang 2024 | Split by person, day and device |
| **Identity** | Ten people were recognized from breath sound with [over 94% accuracy](https://doi.org/10.1145/3081333.3081355)† within a session. A [50-person study](https://doi.org/10.1109/tdsc.2017.2767587)† reports 0.04% false identification, with recordings over eight months in English and Chinese. Speech re-identification [falls as the search pool grows](https://doi.org/10.2196/52054)† | Treat breath sound as biometric. Never call it anonymous |

**Two studies disagree on direction.** Elshebl found shimmer rising as COPD worsens. 沙娇娇 found it lower in severe than in mild cases for the vowel [u].

**Acoustic does not mean wordless.** A replica made of three changing tones is [understood as speech](https://doi.org/10.1126/science.7233191)†. So is noise shaped by [three loudness bands](https://doi.org/10.1126/science.270.5234.303)†. In Mandarin the loudness envelope alone gives [about 80% of tones](https://doi.org/10.1121/1.423251)† correctly. A pitch, formant or loudness **contour** can therefore leak words. Only coarse numbers per minute may leave the device.

## 5. Which target first

| Target | E1 two teams | E2 units | E3 new people | E4 air mic | E5 varies in session | E6 cheap reference | E7 listed cues only |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| **Rate from quiet breath sound** | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Inhalation or pause timing in speech | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ pauses only |
| Breathing rate in speech | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ |
| Heart rate from voice | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ |
| Lung function | ✓ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ |
| Sleep apnea severity | ✓ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ |
| Oxygen saturation | ✗ | ✓ | ? | ✓ | ✓ | ✓ | ✗ |
| Chinese medicine pattern | ✗ | ✗ | ✗ | ✓ | ✗ | ✗ | ✗ |

Lung function changes within a session only under a drug challenge. Speech rate fails E7 because its best results use speech encoders or full spectra, which carry words. Heart rate fails it because the study with an error in BPM used about 4,000 audio features. Speech timing passes the list but is stopped by the direction change. **Quiet breath sound is the only target left**, and no speech is recorded at all. The criteria set no accuracy floor, which was an omission. It does not change the choice, since this target also has the smallest published errors.

## 6. Benchmark specification

**Target.** Breaths per minute over 60 s from the sound of quiet breathing. One seated, awake, consenting adult who is not talking. This is an engineering test, with no diagnosis and no health decision.

**Capture.** One phone or headset microphone within 30 cm of the nose. Lossless mono at 16 kHz or more, noise suppression and automatic gain off. Record device, distance, room noise and nasal congestion.

**Reference.** A chest belt from the [recorder plan](reference-recorder.md), read by someone who has not seen the sound. Use at least three breaths per window and `60 × (breaths − 1) / (last − first)` in seconds. Use the [belt adapter](https://github.com/qxlsz/mirrxor/blob/08b9e43781fe86bc4952c9f7cf3f878c2f4b67c1/experiments/respiration/README.md) for clock alignment, at most 100 ms on a held-out marker. Never align by maximizing agreement.

| Block | Length | Purpose |
|---|---:|---|
| Quiet rest | 5 min | Natural breathing |
| Paced at 8, 14 and 20 per minute | 2 min each | Range |
| Rate changing inside each minute, 8 to 14 and 14 to 20 in turn | 6 min | The failure Li 2018 reported and the harness reproduces. The averages sit below and above rest, so a constant guess cannot pass |
| Empty room, fan noise, humming | 1 min each | Must return no value |

**Compare against** the median rate of the rest block, shuffled pairing, loudness repetition as in the harness, and counting inhalations.

**Pass rules, fixed before belt values are opened**

1. Every empty, fan and humming window returns no value.
2. Rest and paced blocks reach 80% coverage with a mean error of at most 1.5 breaths/min.
3. The changing block has a mean error of at most 2.0 and beats the rest median by at least 1.0 on the same windows.
4. At most 10% of windows are doubled or halved, meaning within 10% of twice or half the belt rate.
5. Report coverage beside every error. A window without a value counts as missing, never as correct.

These limits are engineering choices. Published resting errors are 0.5 breaths/min or less, so rule 2 is lenient. Passing on one person permits a repeat with at least ten adults on two days, including blocked noses and a second phone. It permits no claim about people in general.

**After that, speech.** Score inhalation events against the belt using only the listed cues. Continue only if missed plus extra events stay under 20%.

## 7. Data and consent

- **Collect only** the breath sound, belt signal, clock markers, device, distance, noise level and congestion. No conversation, name or video.
- **Ask separately** for recording, linking to the belt, keeping derived numbers, and publishing group results. Declining one must not cost anything.
- **Treat breath sound as biometric health data.** China's Personal Information Protection Law lists biometric and medical information as sensitive in [Article 28 and requires separate consent in Article 29](https://www.cac.gov.cn/2021-08/20/c_1631050028355286.htm). Check local law before recruiting anyone.
- **Record alone in a room.** A window that contains a voice is rejected and its sound deleted.
- **Keep raw sound** encrypted on the device, outside Git and cloud sync. Delete it after belt review, on request, or within 30 days.
- **Export only** the breathing profile of the [word-free summary](../experiments/voice_acoustic/README.md): five numbers, at most 33.5 bits per minute.
- **Pace gently.** Adults only, 8 to 20 breaths/min, no breath holding, stop at any discomfort. Obtain ethics review before including anyone beyond the operator.

## 8. What the harness shows

[experiments/voice_acoustic](../experiments/voice_acoustic/README.md) checks the export format on generated sound, with 21 tests.

- **Words cannot enter as text.** A payload must match a finite list of byte strings. It refused 128 of 128 attacks and all 20,000 fuzzed payloads. A check that parses first let 10 through, and a list of forbidden names let 96 through.
- **Numbers can still hide a message on purpose**, up to 33.5 bits per minute. Speech carries about [39 bits per second](https://doi.org/10.1126/sciadv.aaw2594)†.
- **Failed locked gates stay failed.** Shimmer missed in 3 of 12 cases, first formant in 4 of 18 and second formant in 2 of 18. Rising and falling glides matched in 9 of 12 pairs. Only the breathing profile is cleared.
- **It repeats two published failures.** Equal inhalation and exhalation doubled the rate. A rate moving from 10 to 20 was reported as a confident 10.

**Deviations from the lock.** The slow cycle got its own tolerance of 0.5 per minute before the run. The test signals were chosen after the lock and the extractor was debugged on them, so the accuracy gate is not a blind test. Loudness depth was withdrawn after it changed with syllable order. The first fuzz run counted 24 payloads that were identical to a valid original, so the generator now skips those.

## 9. Integration decision and limits

**Decision.** Merge this brief, the harness, and the offline synthetic quiet-breath bench (`experiments/voice_acoustic/breath_bench/`) as research. Keep microphone permissions **OFF** and add no audio capture path to any app.

### 9a. Offline synthetic quiet-breath bench (`9b15d87` lock -> `breath_bench/results.json`)

Before running any physical loudspeaker or human test, three pure-stdlib quiet-breath estimators were evaluated prospectively across 94 seeded 60 s synthetic windows (8 kHz mono, room `RT60` 0.2–0.6 s, microphone high-pass roll-off 80–200 Hz, laptop fan/HVAC colored noise `0` to `+20 dB` SNR, keyboard typing clicks, spontaneous voiced speech-pause decoys, and unvoiced whispered speech), with all summaries strictly validated through `experiments/voice_acoustic/contract.py` (`quiet_breathing` profile, `0/282` leaks, `0/128` contract attacks accepted, `33.5` bits/min capacity).

| Estimator | Primary MAE (40 windows, 8–24 bpm) | Primary MAE excl. 2 strict 1:1 | Primary coverage | Changing rate MAE / cov | Primary decoys FA (36 windows) | Whisper probe FA (6 unvoiced) | 0 dB fan/HVAC MAE / max / cov | Locked primary gates |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `envelope_autocorr` | 1.454 | 0.573 | 87.5% | 17.289 / 25.0% | 13.9% (5/36; 5/10 clicks) | 100.0% (6/6) | 0.043 / 0.072 / 83.3% | **Fail** (G-ACC, G-ABST) |
| `bandpass_rms_peaks` | 1.998 | 1.248 | 95.0% | 0.155 / 100.0% | 22.2% (8/36; 8/10 clicks) | 100.0% (6/6) | 1.114 / 3.025 / 83.3% | **Fail** (G-ACC, G-ABST) |
| `spectral_flux_veto` | **0.846** | **0.060** | **95.0%** | **0.136 / 100.0%** | **0.0% (0/36)** | **100.0% (6/6)** | 0.743 / 2.025 / 83.3% | **Pass** (G-ACC, G-ABST, G-CONT) |

- **Predictions checked against `9b15d87`:** P1 (`spectral_flux_veto` passes G-ACC `<=1.0` bpm, G-ABST `<=5%`, G-CONT `0%`), P2 (`envelope_autocorr` fails changing-rate/1:1), P3 (`bandpass_rms_peaks` beats autocorrelation on changing-rate but fails `typing_clicks` at `80%` FA), P5 (unvoiced whispered speech leaks past pitch vetoes), and P6 (strict 1:1 inhale/exhale doubles in all three estimators) were **supported**. P4 (`0 dB` degrades all three past primary thresholds) was **partially refuted**: `bandpass_rms_peaks` degraded to `1.114` bpm MAE (max `3.025`), while `spectral_flux_veto` held `0.743` bpm MAE (max `2.025` at 16 bpm fan) and `envelope_autocorr` held `0.043` bpm on steady-rate `0 dB` windows via 60 s averaging (both at `83.3%` coverage because 120 Hz HVAC hum caused `voice_present` abstention on `snr00_20_hvac`).
- **Confirmed failure modes to carry into physical testing:**
  1. **Whispered speech without vocal-fold periodicity:** `6/6` (`100%`) false accepts across all three estimators (`spectral_flux_veto` overall decoy FA rises from `0.0%` to `14.3%` if whisper is included). Pitch-periodicity vetoes alone cannot reject unvoiced whispers without ASR; sessions must remain explicitly non-speaking.
  2. **`0 dB` and sub-`0 dB` fan/HVAC noise floor:** Single-window errors reached `2.025` bpm (`spectral_flux_veto`) and `3.025` bpm (`bandpass_rms_peaks`) at `0 dB`; real desk breath sound at 30–60 cm can fall below `0 dB` in-band SNR.
  3. **Strict 1:1 inhale/exhale symmetry:** `2/2` (`100%`) doubled in every estimator; equal-loudness asymmetric I:E (`1:1.6–1:2.0`) is resolved by `spectral_flux_veto` (`0.076` bpm MAE vs `13.24` bpm in `bandpass_rms_peaks`).
  4. **Strong 60/120 Hz HVAC tonal hum:** Triggered fail-safe `voice_present` abstention on `3/3` pure-HVAC breathing windows at `<= +10 dB` SNR, reducing `moderate_snr_fan_hvac` coverage to `83.3%`.
  5. **Pre-finalization audit:** Synthetic-generator validity bugs (artificial narrowband 350 Hz whisper resonator, 220–420 Hz click sinusoid, and pink-only fan noise) were corrected before finalizing `results.json` without changing estimator thresholds; a latent infinite loop in `acoustic._cycles` on jittered speech was also discovered and bypassed in `estimate_envelope_autocorr` without editing `acoustic.py`.

### 9b. Next steps and loudspeaker-bench protocol

1. **Next, without a person (physical loudspeaker bench):** Play the seeded synthetic quiet-breath, fan/HVAC, typing-click, and speech/whisper waveforms through a loudspeaker at 30 cm and 60 cm in a real room (SPL calibrated against a sound-level meter reading of real quiet breathing; lossless mono `>= 16 kHz` downsampled to 8 kHz with OS noise suppression, echo cancellation, and AGC disabled). Run `spectral_flux_veto` strictly through `contract.py`. **Stop rule:** do not advance to any human test if 30 cm clean/moderate-SNR MAE exceeds `0.5` breaths/min, if `> 10%` of 30 cm windows exceed `0.5` bpm error, or if real-room speech/fan/typing decoy false-accept rate exceeds `5%`.
2. **Then one consenting adult** with the chest-belt protocol in Section 6, only after the loudspeaker bench passes and separate approval is granted.
3. **Reorder track S1** in the [training strategy](training-strategy.md) so quiet breath sound comes before speech, and drop pause fraction as a stand-in for breathing. That file is not edited here.
4. **Give breathing its own record.** `mirrxor-bench/1` accepts 20 to 300 per minute and refuses normal breathing rates.

**Limits**

- This is a targeted review by one reader, not a systematic review. Nobody has checked the selection independently.
- Of the 54 studies, 30 were read as abstracts only. CNKI, Wanfang and VIP full texts were not open.
- Published studies favour positive results. About half of the instrument studies have under 50 people, and few test at another site.
- No result here covers an awake person breathing quietly at desk distance. Nam's 30 cm is the closest.
- Nothing was tested on a person or through a real room/microphone chain. Synthetic Schroeder reverb, biquad HPF, and Gaussian turbulence cannot prove real-room SPL margins, real nasal/mouth jet spectra, or real microphone noise floors.
- No novelty is claimed for the export format or DSP blocks. They combine a finite payload grammar, coarse rounding, capacity counting, spectral-floor subtraction, and classical onset/periodicity cues.

## 10. Search record

PubMed, Europe PMC, Crossref, OpenAlex, arXiv, the ISCA Archive and web search were queried on 2026-12-29 with the locked terms. Chinese pages came from SciEngine, 清华大学学报, 上海大学学报 and 国家学术搜索. The 中国医疗器械杂志 page asked for a visitor check, so the Li 2018 abstract was read in PubMed. Every DOI cited here was resolved against its registry and its title compared.

- **Not open, so not counted.** 谭晶晶等 2008 on breathing resets in Mandarin reading (清华大学学报 48(4)), 张锦玉等 2012 on narration and reading (南开语言学刊 2012(1)), [Doheny 2023](https://doi.org/10.1016/j.bspc.2022.104318) on breathing rate from phone microphones, and [Huang 2019](https://doi.org/10.1016/j.eujim.2019.04.001) on constitution from tongue, sound and pulse.
- **Correction for another file.** [china-signal-data.md](china-signal-data.md) credits that last study to Su et al. The registry lists Huang as first author.
- **Excluded.** Stethoscope and neck sensors, active sonar, word-based features, self-reported infection labels and reviews.
