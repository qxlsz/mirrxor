# Can a webcam or phone camera measure blood oxygen or blood pressure?

**Status at this commit: questions, criteria and predictions only.** No literature search had been run for this brief and no harness code existed. Results go in a later commit. Any change to a locked line will be listed as a deviation.

## 1. Locked before the search

### Decision record

- **Claim and gap.** Published camera studies report small errors for oxygen saturation (SpO₂) and cuffless blood pressure (BP). [reference-recorder.md](reference-recorder.md) already defers both targets, citing three studies, without a rule that would ever lift the deferral. It also has no test that separates a camera signal from a remembered resting value.
- **Closest rivals.** For SpO₂, a constant near 97%. For BP, the person's own last cuff reading, or a regression on age, sex and body mass index. None of these needs a camera.
- **Value.** Support gives one target, one reference and one protocol. Refutation keeps two unsafe numbers out of MirrXor and gives any later proposal a test it must pass. An unresolved answer names the missing measurement.
- **Decisive evidence.** Error during a change. For SpO₂ that means induced desaturation against arterial blood. For BP it means a move away from the person's own baseline, in people the method was not fitted to.
- **Decision and bounds.** Public metadata, abstracts, open papers and standards pages only. No participant files, health data downloads, uploads, paid compute or Hub releases. Stop searching when each question below has its best English and Chinese candidates read at abstract level or better, or a documented empty search.

### Questions

1. Has any estimator using an unmodified RGB webcam or phone at a distance met a standard error limit for SpO₂ during controlled desaturation, on people it was not calibrated on?
2. Has any camera-only BP estimator followed a change from a person's own baseline better than repeating that baseline?
3. How long does a personal cuff calibration last?
4. How much do skin tone, light and automatic white balance move either estimate?
5. Does Chinese medicine pulse research (脉诊) offer an optical or acoustic measurement that agrees with a clinical instrument?
6. Which evaluation gates reject a model that has only memorized resting values, and how many people do they need?

### Evidence tiers

| Tier | SpO₂ | Blood pressure |
|---|---|---|
| **1a** Instrument-validated | Controlled hypoxia with arterial blood co-oximetry | Arterial line, or a cuff protocol under IEEE 1708, ISO 81060-2, AAMI or ESH, **and** an induced BP change or a retest at least one week after calibration |
| **1b** Partly validated | Controlled hypoxia with a contact oximeter as the only reference | Induced change against a cuff or volume clamp, outside those protocols |
| **2** Static or subjective | Rest, breath-holding or ordinary clinical range | One sitting, resting only, unclear split, or intensive care records without a per-person split |
| **2t** Practitioner label | — | Pulse type or pattern named by a practitioner |

Tier 1b never counts toward a go decision. Contact methods (finger on lens, watch, clip) are tabulated apart from contactless ones.

### Competing modelling paradigms

| ID | Paradigm | What it assumes | What would refute it here |
|---|---|---|---|
| **N0** | No camera: constant, personal resting value, or demographics | Values barely move | Loses to a camera model on change from baseline |
| **O1** | SpO₂ from the ratio of pulse strengths in two colour bands | The two bands differ enough in haemoglobin absorption | Error above the limit once saturation falls below 85% |
| **O2** | SpO₂ learned from RGB video | The network finds colour change and not identity or light | Fails on new people, new light or darker skin |
| **B1** | BP from pulse travel time between two skin sites | Vessel stiffness tracks BP, one calibration holds | Slope varies by person or drifts over weeks |
| **B2** | BP from the shape of one facial pulse wave | Shape carries pressure information | No gain over heart rate and demographics |
| **B3** | BP learned from facial video | Same as O2 | Same as O2, or gain vanishes under a split by person |
| **B4** | BP from a deliberate pressure change, such as pressing or raising a finger | A known force or height supplies the scale | Needs contact or a sensor MirrXor lacks |

### Go or no-go criteria

A target gets **GO** only if every line passes.

| Gate | SpO₂ | Blood pressure |
|---|---|---|
| **E1** Reference | Two tier 1a studies from different teams, reaching 80% or lower | Two tier 1a studies from different teams, with a systolic change of 15 mmHg or more |
| **E2** Hardware | Unmodified RGB camera at a distance, ordinary or screen light. No infrared, no flash contact | Same |
| **E3** Error | Root-mean-square error (A_rms) of 4 points or less | Error of the change from baseline is reported and beats repeating the baseline |
| **E4** New people | Nobody in both calibration and test | Same, apart from a declared personal cuff calibration |
| **E5** Time | — | Retest 7 days or more after calibration, with no new cuff reading |
| **E6** Skin | Error shown separately for at least ten people with dark skin (Fitzpatrick V–VI or equivalent) | Same |

- **HOLD** if E2 is the only failure. Name the added hardware and keep the target in private research.
- **NO-GO** in every other case. No number, trend, colour band or wellness score for that target appears in any MirrXor build.
- **What would reverse a NO-GO.** One qualifying study moves it to HOLD. Two from different teams, with E6 met, move it to a supervised pilot.
- **Pulse diagnosis.** A 脉诊 method enters the roadmap only with a stated optical or acoustic sensor, a clinical instrument measured on the same people, and an agreement figure. Practitioner labels never count as validation.

### Null check on published numbers

A model that always answers with the cohort mean has an error spread equal to the cohort's own standard deviation. For each static study that prints both, I will divide the reported error SD by the reference SD. A ratio near 1 means the camera added little. This uses published summary tables only.

### Other explanations to rule out

- **Narrow range.** Resting values cluster, so a constant scores well.
- **Shared people.** Clips of one person sit in both training and test sets.
- **Repeated cuff.** Frequent recalibration supplies the answer.
- **Heart rate.** Pulse rate rises with BP in exercise, and a camera reads pulse rate well.
- **Visible maneuver.** A model sees the handgrip or breath-hold and returns the usual response.
- **Colour chain.** White balance, tone curves and compression change the colours that carry the signal.

### Predictions

| ID | Prediction | Confidence |
|---|---|---:|
| P1 | SpO₂ from ordinary RGB cameras ends as NO-GO or HOLD | 95% |
| P2 | Camera-only BP ends as NO-GO | 95% |
| P3 | The lowest errors under controlled hypoxia come from filtered or infrared cameras with added light, not from phones | 85% |
| P4 | At least 70% of included contactless SpO₂ studies never test below 85% | 80% |
| P5 | Fewer than a quarter of included camera BP studies report a demographic or personal-mean comparator | 80% |
| P6 | Among static BP studies that print both figures, at least half have an error SD above 0.8 of the reference SD | 60% |
| P7 | At least one contact cuffless study shows accuracy no better than the carried-forward cuff reading, or a clear loss within a year of calibration | 80% |
| P8 | No contactless SpO₂ or BP study reports a separate error for ten or more people with Fitzpatrick V–VI skin | 80% |
| P9 | No Chinese-language camera study of either target uses arterial blood or an arterial line | 85% |
| P10 | At least one 脉诊 sensor study is compared with a clinical instrument, and none validates a contactless optical pulse image for absolute BP on new people | 80% |

**Prior exposure.** These predictions are not blind. The author had read the repository's notes and has general knowledge of this literature, including several of the best-known papers. Limits quoted from standards here and below are from memory and will be checked against the source.

### Search plan

PubMed, Europe PMC, Crossref, OpenAlex, arXiv, FDA, ISO, IEEE, NMPA and Chinese publisher or index pages that answer without an account. English terms combine camera, webcam, smartphone, video, imaging photoplethysmography, contactless, oxygen saturation, hypoxia, desaturation, co-oximetry, cuffless, blood pressure, pulse transit time, calibration, drift, skin pigmentation and white balance. Chinese terms combine 非接触, 摄像头, 智能手机, 人脸视频, 成像式光电容积描记, 血氧饱和度, 低氧, 无袖带, 血压, 脉搏波传导时间, 脉诊, 脉图, 桡动脉, 肤色 and 白平衡.

Include primary human studies that state their reference, plus standards and regulator documents. Every citation must match a live registry or publisher record for title, authors, year and DOI or URL. Count Chinese-language papers separately from Chinese teams writing in English. Count preprints and conference papers separately from journal papers. Reviews are leads unless they report their own analysis.

### Harness gates

The harness invents every person and every number. It reads no recording and no published participant data. These thresholds are engineering choices.

| Gate | Pass rule |
|---|---|
| **Scoreboard** | Reported, not a gate. BP mean absolute error (MAE), mean error ± SD against 5 ± 8 mmHg, and BHS letter grade. SpO₂ A_rms against 4 points |
| **G1** Range | BP: every maneuver has ten or more people whose systolic reference moved at least 15 mmHg. SpO₂: each of 70–80, 80–90 and 90–100% holds at least 20% of windows and ten people. Otherwise the result is "not evaluable", which blocks release |
| **G2** Slope | Predicted change against reference change has a slope of 0.7 to 1.3 overall. BP also needs at least 0.5 inside every maneuver after that maneuver's average change is removed |
| **G3** Skill | Error of the predicted change is at least 30% below the error of predicting no change, and the lower 95% bound from resampling people is above zero |
| **G4** Missed change | BP: at most 10% of reference moves of 15 mmHg or more are predicted as under 5 mmHg or in the wrong direction. SpO₂: at most 5% of windows at 88% or lower are shown as 92% or higher |
| **G5** Calibration age | At every later visit without a new cuff reading, mean error stays within 5 mmHg and SD within 8 mmHg. The first failing visit is the expiry date |
| **G6** Skin tone | Every group has ten or more people and passes G2 to G4 alone. The gap between best and worst group is at most 3 mmHg in change error. For SpO₂ the bias gap is at most 1.5 points at 85–100% and 3.5 points at 70–85% |
| **G7** SpO₂ error | A_rms of 3.5 points or less over 70–100% |

| Simulated model | Expected on a resting cohort | Expected first failure |
|---|---|---|
| BP, personal resting mean | Grade A, inside 5 ± 8 | G2, G3 and G4 |
| BP, age, sex and body mass index | Grade B or C in a narrow healthy cohort | G2, G3 and G4 |
| BP, nearest-face lookup with windows split at random | Grade A | G2, G3 and G4 |
| Same lookup split by person | Grade C or D | G2, G3 and G4 |
| BP, heart-rate proxy | Grade A or B | G2 in the maneuver where heart rate and BP separate |
| BP, average response per maneuver | Grade A | **Only** the within-maneuver part of G2 |
| BP, tracker with an ageing calibration | Grade A on day 0 | G5 at the first visit where the injected drift exceeds the limit |
| BP, tracker that is weak on dark skin | Grade A | G6 |
| BP, working tracker | Grade A | None |
| SpO₂, constant 97% or personal resting value | A_rms under 2 | G1 on the resting cohort. G2, G3, G4 and G7 under desaturation |
| SpO₂, colour ratio with a skin-dependent offset | Passes overall | G6 |
| SpO₂, working tracker | Passes | None |

**Success rule.** Over 200 seeded cohorts, each faulty model is rejected in at least 95% and the working trackers pass in at least 90%. I will report the cohort size at which that first holds, and any row above that comes out differently. A separate arithmetic check compares the simulated scores with closed-form values for normally distributed errors.
