# Can a webcam or phone camera measure blood oxygen or blood pressure?

**Result, 29 December 2026: NO-GO for both.** No MirrXor build should show blood oxygen (SpO₂) or blood pressure (BP) from a camera, whether as a number, a trend, a colour band or a wellness score. This is a research review, not medical or legal advice.

- **Blood oxygen.** One study comes close to our use. An ordinary colour camera watched 19 people from 0.6 m while their saturation was lowered from 100% to 70%. On people the model had not seen, its typical error was 6.6 points. For the three people with the darkest skin it was 9.7 ([Zhu 2026](https://doi.org/10.21203/rs.3.rs-9053537/v1), a preprint). Finger oximeters are held to 3 to 3.5 ([FDA 2013](https://www.fda.gov/media/72470/download)).
- **Blood pressure.** We found no camera study that follows systolic changes in new people better than a guess made without the camera. [Sahl 2025](https://doi.org/10.1109/EMBC58623.2025.11252987) beat such a guess for diastolic and pulse pressure and does not claim it for systolic.
- **Why small errors still get published.** Most tests happen at rest, where readings barely move. A model that only remembers a typical value then looks accurate.
- **What we built.** A [synthetic audit](../experiments/spo2_bp_audit/README.md) that rejects every such model in all 200 invented cohorts of 60 people, and passes a working tracker in 199.
- **What to do next.** Reuse the same change tests for pulse rate, which needs no new data. See [section 10](#10-what-mirrxor-should-do).

Section 1 was [committed before any search](https://github.com/qxlsz/mirrxor/commit/d77658dd6f679e47009f047373e44dadbd7e3caf) and is unchanged. Everything after it was written later.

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

## 2. How the locked gates came out

| Gate | Blood oxygen | Blood pressure |
|---|---|---|
| **E1** Reference | **Fail.** No camera study we could read states arterial blood as its reference | **Fail.** No camera study joins a standard cuff protocol or a stated arterial line to an induced change or a later retest |
| **E2** Hardware | Pass. Zhu 2026, Chan 2023, Guazzi 2015 | Pass. Most studies |
| **E3** Error | **Fail.** 6.6 points on new people across 70–100%. Lower figures came from two people, after calibrating on the person being tested, or with the split unstated | **Fail.** Chen 2026 prints an error for the change, 7.7 mmHg, without a no-camera comparison. Sahl 2025 has the comparison and claims no systolic gain |
| **E4** New people | Pass. Zhu 2026 | Pass. Sahl 2025, Akamatsu 2026 |
| **E5** Time | — | **Fail.** No camera study retests a fixed personal calibration after seven days |
| **E6** Skin | **Unsettled.** Two preprints disagree. Error was highest for type VI in Zhu 2026 (three people) and lowest for tones 5–6 in Tang 2025 (23 recordings, scale and head count not stated) | **Fail.** Kapoor 2024 enrolled 17 people with types V–VI and prints no separate pressure error |

More than E2 fails for both targets, so the rule gives NO-GO and not HOLD. The work nearest to HOLD adds optical parts to the camera ([van Gastel 2022](https://doi.org/10.1364/BOE.471332), [Verkruysse 2017](https://doi.org/10.1213/ANE.0000000000001381)), which MirrXor does not have.

## 3. What was searched

PubMed, Crossref, OpenAlex, Europe PMC, DataCite, arXiv, FDA, NMPA and Chinese publisher pages, on 29 December 2026. The widest PubMed queries returned 304 records for cameras and SpO₂, 405 for cameras and BP, 119 Chinese-language records for BP, 114 for SpO₂ and 103 for pulse diagnosis. One reviewer chose from titles and abstracts, so this is a targeted review and not a systematic one.

| Verified source | Count |
|---|---:|
| English-language papers | **81** (66 journal, 13 conference, 2 preprints) |
| — from teams in mainland China or Hong Kong | 20 |
| Chinese-language papers | **21** (all journal) |
| Regulators, standards records and reference data | 10 |

Every paper matched a live registry or publisher record. For 30 of them we read the relevant passages of the full text. The rest are abstracts, so a detail we call unstated may still be in the paper.

## 4. Blood oxygen

### Saturation lowered on purpose, contact oximeter as reference (tier 1b)

No camera study reached tier 1a. A_rms and RMSE are both root-mean-square errors in points of saturation. MAE is the mean absolute error.

| Study | Camera | People and range | Error | What it leaves open |
|---|---|---|---|---|
| [Zhu 2026](https://doi.org/10.21203/rs.3.rs-9053537/v1), preprint | Unmodified RGB, 0.6 m, room light | 19, skin types II–VI, 70–100% | A_rms **6.6** on people left out (95% CI 5.6–7.9). 5.8 for types II–V, 9.7 for type VI. 4.2 after one reading from the person | Reference converted from a finger oximeter |
| [Tang 2025](https://doi.org/10.48550/arXiv.2503.01699), preprint | RGB with ring light | 15, breathing 11% oxygen | RMSE **3.2** when half of the tested person's own frames were used for calibration. **5.9** with five frames | Range not stated in the text |
| [Amouri 2026](https://doi.org/10.1109/EMBC60369.2026.11837267) | Visible light | 39, 72–100% | MAE 2.9 | Abstract does not say whether the tested people were new |
| [Chan 2023](https://doi.org/10.1109/EMBC40787.2023.10340025) | RGB, automatic settings off | Down to 81% | RMSE 1.9 in the best of four lights | Cross-validated between **two** people |
| [Shao 2024](https://doi.org/10.1109/ICASSP48485.2024.10446435) | Facial video | 70–100% | RMSE 2.8 | Each person is first aligned to a known saturation |
| [Guazzi 2015](https://doi.org/10.1364/BOE.6.003320) | RGB, 1.5 m | 5, types II–IV, 80–100% | Median R² 0.85 | Follows change, no absolute error in the abstract |
| [Nishidate 2022](https://doi.org/10.3389/fphys.2022.933397) | RGB | Volunteers, inhaled oxygen varied | Precision ±4.3 | Formula fitted to a contact oximeter, then checked against one |
| [van Gastel 2022](https://doi.org/10.1364/BOE.471332) | RGB **plus added optical parts** | Calibrated over 70–100% | Under 4 in seated spot checks | Full text not readable. Reference unconfirmed |
| [Verkruysse 2017](https://doi.org/10.1213/ANE.0000000000001381) | **Filtered** cameras at 660 and 840 nm, lamps | 41, of whom 26 set the calibration, about 83–100% | 1.2 for slow error, 2.5 with short-term error | 5 of 7 dark-skinned people were dropped from the calibration |
| [Moço 2021](https://doi.org/10.1007/s10877-019-00449-y) | **Filtered** at 580, 675 and 840 nm | 46, 85–100% | 2.9 with red and green, lower with red and infrared | Cooling moved readings by −1.7 points, measuring the cheek by −3.6 |

[Shao 2016](https://doi.org/10.1109/TBME.2015.2481896) reports r = 0.94 over 83–98% with orange and infrared light. [Wu 2023](https://doi.org/10.1109/JSEN.2023.3284196) tested 60 people at 3,150 m and near sea level with a phone, a webcam and an industrial camera. On people left out, MAE was 4.2 to 4.5 points.

### Rest, breath-holding or a narrow range (tier 2)

**Error grows as soon as the range does.** One team reported 1.2 points in 30 people doing breathing tasks ([Zhu 2022](https://doi.org/10.1109/BSN56160.2022.9928509)) and 6.6 across 70–100% (Zhu 2026). On a public resting set, MAE was 0.98 at 95% and above and 3.08 below it ([Cheng 2024](https://doi.org/10.3390/bioengineering11030251)). In [Talukdar 2022](https://doi.org/10.7759/cureus.31649) all 28 readings at 95% or lower came out too high, by 3.6 points on average.

**A constant would pass on these sets.** Answering with the cohort mean errs by the spread of the readings. That spread is at most RMSE ÷ √(1 − r²), or half the range where only the range is printed.

| Study | Printed error | Most a constant answer could score, RMSE | Split |
|---|---|---:|---|
| [Kim 2021](https://doi.org/10.3390/s21186120), 10 people | RMSE 0.69, r 0.86 | 1.4 | No held-out people mentioned |
| [齐林 2026](https://doi.org/10.12068/j.issn.1005-3026.2026.20250067), PURE, 10 people | RMSE 0.53, r 0.96 | 1.9 | Random 6:2:2, people not mentioned |
| 齐林 2026, VIPL-HR, 107 people | RMSE 0.84, r 0.82 | 1.5 | Same |
| [Lan 2022](https://doi.org/10.1016/j.infrared.2022.104421), 8 people, 24 bands | RMSE 0.99, r 0.64 | 1.3 | Figures are for the fitted set |
| [Petersen 2023](https://doi.org/10.1109/EMBC40787.2023.10340995), 10 people, 92–99% | A_rms 1.34 | 3.5 | Not stated in the abstract |
| [Peng 2024](https://doi.org/10.3390/bioengineering11020113), 93–100% | — | 3.5 | — |

All of these sit inside the 4-point ISO limit with no camera at all. 齐林 2026 compares its 0.84 with that standard and calls it well below the clinical requirement. The models did beat a constant. The limit cannot show that on such data.

[Mathew 2023](https://doi.org/10.1109/JBHI.2023.3236631) says it directly about one method on 14 people. It got a low error "by simply predicting a nearly constant SpO₂". Other tier 2 work: [Pirzada 2022](https://doi.org/10.3390/s22134974) (RMSE 2.3 at home, sessions stopped below 90%), [Liao 2026](https://doi.org/10.1364/BOE.595711) (colour plus infrared, 2.0 overall and 2.6 during breath-hold drops), [Ye 2024](https://doi.org/10.1364/BOE.510925) (22 preterm infants, added filter, MAE under 4), [Kong 2013](https://doi.org/10.1364/OE.21.017464) (two filtered cameras) and [Wei 2021](https://doi.org/10.1364/BOE.423508) (webcam, no error in the abstract). A review of consumer cameras up to September 2020 found no SpO₂ study at all ([Pham 2022](https://doi.org/10.1007/s10877-021-00734-9)). A 2025 survey counts 81 papers ([Wuyart 2025](https://doi.org/10.1016/j.bspc.2025.108069)).

### Finger on the phone lens

Touching does not rescue the phone. With flash, across 70–100%, [Hoffman 2022](https://doi.org/10.1038/s41746-022-00665-y) got an MAE of 5.0 points in six people. In an emergency department, two camera apps detected 0% and 7% of patients with low oxygen ([Jordan 2020](https://doi.org/10.1016/j.ajem.2019.07.020)).

## 5. Blood pressure

### Pressure changed on purpose, camera only (tier 1b)

| Study | Design | Result | Compared with no camera? |
|---|---|---|---|
| [Sahl 2025](https://doi.org/10.1109/EMBC58623.2025.11252987) | 43 healthy people, several stimuli, each person left out | Median MAE 12.8 systolic, 8.8 diastolic. Median correlation 0.25 and 0.70 | **Yes.** Better for diastolic and pulse pressure |
| [Chen 2026](https://doi.org/10.1109/EMBC60369.2026.11837435) | 28 people, treadmill, pulse delay from face to palm | MAE of the change 7.7 systolic, 5.2 diastolic | No. The average rise was not scored |
| [Shirbani 2018](https://doi.org/10.1109/EMBC.2018.8513058) | 15 people, handgrip, webcam and ECG | Delay fell as diastolic pressure rose, with high variability between people | No |
| [Shirbani 2021](https://doi.org/10.1109/EMBC46164.2021.9629489) | 10 people, handgrip and leg occlusion | Expected link in at most 80% of people. The authors call BP from video challenging | No |
| [Sugita 2015](https://doi.org/10.1109/EMBC.2015.7319325) | 20 people, Valsalva | Correlation about 0.6 | No |
| [Sugita 2019](https://doi.org/10.1109/EMBC.2019.8856362) | 5 people, cycling, hands at two heights | RMSE 25.7 mmHg | No |
| [Akamatsu 2026](https://doi.org/10.1109/TIM.2026.3687304) | 1,094 people, one raised-BP session each, pooled with rest | Systolic MAE 11.1 on new people | Cohort mean only, 14.3. Change not scored |

### At rest (tier 2)

| Study | People | Systolic error, mmHg | What the number hides |
|---|---|---|---|
| [Heiden 2022](https://doi.org/10.2196/36340), two cohorts | 5,303 and 125 | 3.5 ± 16.8 and 2.8 ± 14.5 | Error SD is **0.87 and 0.91** of the cohort's own SD |
| [Kapoor 2024](https://doi.org/10.2196/57241), ISO 81060-2 at an outside laboratory | 65 of 85 | 6.5 ± 12.9 | Outside 5 ± 8. Age, sex and height are inputs, and the camera's share is not tested |
| [Yang 2020](https://doi.org/10.1097/MBP.0000000000000467), ISO 81060-2 | 85 | −0.4 ± 6.7 | Best result under a standard protocol. Shares authors with Luo 2019. Rest only |
| [Andersson 2026](https://doi.org/10.2196/70370), same app | Pregnancy, 539 pairs | 3.0 ± 7.7 in normal pregnancy | **About 17 mmHg too low in preeclampsia**, the group that needs it |
| [Pham 2024](https://doi.org/10.1007/s10877-023-01074-6) | 216 surgical patients | −8.2 ± 16.4 | Authors call it not accurate for BP |
| [Talukdar 2022](https://doi.org/10.7759/cureus.31649) | 463 | MAE 18.2 | All 65 diastolic readings above 90 came out low, by 20.7 on average |
| [Luo 2019](https://doi.org/10.1161/CIRCIMAGING.119.008857) | 1,328 | 0.4 ± 7.3 | Normotensive adults only |
| [Tan 2025](https://doi.org/10.2196/60455) | 200 | 2.7 ± 7.9 as printed | Not an error SD. See below |
| [Jang 2026](https://doi.org/10.1109/EMBC60369.2026.11836645) | 90 | SD 7.3 | Two cuff readings per person used first |
| [Yang 2025](https://doi.org/10.1007/s13246-025-01645-8) | Not in abstract | 4.9 ± 6.6 | Split not in abstract |
| [Xing 2023](https://doi.org/10.1016/j.compbiomed.2023.107112), Chinese medicine face regions | 652 videos | — | "90%" correct, no error in mmHg |

**The error spread in Tan 2025 cannot be right.** The printed ± 7.86 equals the reference SD minus the predicted SD (19.54 − 11.68). That is not the spread of the errors. The diastolic row fails a simple check. A mean error of 7.52% on readings above 60 mmHg is at least 4.5 mmHg, but the printed bias and SD allow at most 3.2. Its 10-second clips were also shuffled before splitting, so people can appear on both sides.

**Null check.** Only Heiden 2022 prints both spreads in usable form. The app explained about 25% and 17% of the systolic variance there. In Akamatsu 2026 the camera cut the cohort-mean error by 23%, and seven published methods it retested by 4 to 18%. That model also reads the face image, which carries age and body weight. No comparison with those facts alone is given.

[Schrumpf 2021](https://doi.org/10.3390/s21186022) and [Cheng 2025](https://doi.org/10.1109/WACV61041.2025.00415) worked on patients in intensive care. Systolic MAE was 14.1 on new people and 12.7 after personal tuning in the first, and 8.7 after transfer learning in the second. One of the networks in the second did worse than the training mean.

### What a sensor that touches the skin manages

A camera is unlikely to do better than this.

| Study | Test | Finding |
|---|---|---|
| Aurora, [Mieloszyk 2022](https://doi.org/10.1109/JBHI.2022.3153259) and [Mukkamala 2023](https://doi.org/10.1161/HYPERTENSIONAHA.122.20410) | 1,125 people, next day and 24 hours | Four waveform models were **no better than the calibration reading plus time of day** |
| [Lee 2026](https://doi.org/10.3390/diagnostics16223713) | Arterial line, new people | 13.0 against 14.2 mmHg for a constant. No gain on outside data. After one cuff reading it followed 38 to 52% of the true change |
| [Natarajan 2022](https://doi.org/10.1109/TBME.2021.3087105) | 32 people, four interventions | The best features cut the error of the systolic change by 6–7% |
| [Tan 2023](https://doi.org/10.1097/HJH.0000000000003428) | Wrist device, 41 people | After stronger medication it showed −1 mmHg where the cuff showed −20 (three patients) |
| [Falter 2022](https://doi.org/10.3389/fcvm.2022.958212) | Watch, 40 people, 24 hours | Pulled toward the calibration value |
| [Mehta 2024](https://doi.org/10.1038/s41598-024-68862-1) | One network, three splits | Error SD 23.1 with new people, 16.2 with shared people, 8.0 with overlapping data |

**How long does a calibration last?** Weeks at rest, and much less once pressure moves. A watch drifted by 0.2 mmHg over 28 days, yet missed 34% of any systolic move away from its calibration point and 51% of any diastolic move ([Walzel 2026](https://doi.org/10.1177/20552076261415923)). Two seated studies held for a month ([Vybornova 2021](https://doi.org/10.1097/MBP.0000000000000531)) and six weeks ([Proença 2026](https://doi.org/10.1080/08037051.2026.2707794), error of the change ± 12.8). [Ding 2016](https://doi.org/10.1088/0967-3334/37/2/227) found accuracy falling from 15 minutes to two weeks to a month. After one year only one of several models still beat the old cuff average ([Yavarimanesh 2022](https://doi.org/10.1109/TBME.2021.3136492), ten people). For cameras the question is untested.

Two reviews reach the same place. There is "no compelling evidence" that pulse-wave methods add accuracy beyond the calibration cuff or demographics ([Mukkamala 2025](https://doi.org/10.1161/HYPERTENSIONAHA.125.24822)), and current devices may be inappropriate for clinical use ([Cohen 2026](https://doi.org/10.1161/HYP.0000000000000254), American Heart Association). The one phone method with its own physical scale asks the user to press a finger while the device measures the force. It reached 3.3 ± 8.8 mmHg against a cuff ([Chandrasekhar 2018](https://doi.org/10.1126/scitranslmed.aap8674)).

## 6. Chinese-language evidence and pulse diagnosis

### Oxygen and pressure (all tier 2)

| Paper | Sensor and reference | Result | Gap |
|---|---|---|---|
| 齐林等 2026 基于面部视频的非接触式血氧饱和度估计方法 | Facial video, public sets | See section 4 | Resting range, random split |
| 周运梁等 2026 EBP-Net 人脸视频血压预测 | Facial video, two sets | MAE 6.8 and 5.2 mmHg | Its own BHS grades are C and B |
| Yan 等 2023 基于视频流的非接触式连续血压检测算法研究 | Facial video | 4.9 ± 5.9 systolic | Number of people and split not in the abstract |
| Liu Y 等 2017 | Android phone camera, SpO₂ | "High reliability" | No figure in the abstract |
| 凌力等 2026 | Belt with ECG and optical sensor, stethoscope reference | 0.02 ± 4.7 systolic, 11 people, three days | No fixed calibration tested later |
| 李明月等 2024 · Miao C 等 2015 · 邹雪等 2024 | ECG or heart sound with a pulse sensor, optical fibre | "Meets the standards", 1.6 mmHg, ± 1.1 mmHg | Contact. No held-out people stated |
| Fang W 等 2011 | Raises and lowers the wrist for calibration | "Promising" | No figure in the abstract |
| Zhang J 等 2022 | Radar, 15 seated people | 94% "accuracy" | Not a camera |
| Cheng W 等 2018 | Arterial line against cuff, 197 patients in intensive care | Differ by 14.5 ± 11.9 systolic | Shows that the choice of reference matters |

None of the three Chinese-language camera papers mentions arterial blood or an arterial line in what we read. Two further entries are background: a review of imaging photoplethysmography (孔令琴等 2023) and a summary of IEEE 1708 (Zhou X 等 2015).

### 脉诊 · Pulse diagnosis

**One study matches the question and does not pass the gate.** 樊骏等 2025 read the radial pulse at the wrist with an optical fibre that does not touch the skin, and recorded a clinical hemodynamic analyzer at the same time. The waveforms are described as consistent. The abstract gives no agreement figure and no pressure.

| Compared with an instrument (counts) | Finding |
|---|---|
| [Song 2024](https://doi.org/10.3390/s24072086), ultrasound, 20 people, cold hand test | The "tight pulse" score followed artery narrowing and **not** the change in BP |
| [Moura 2016](https://doi.org/10.1016/S2095-4964%2816%2960233-9), pulse wave analysis, 45 people with hypertension | "Strong" pulses went with systolic pressure of about 150 mmHg and above |
| [Kumar 2025](https://doi.org/10.1038/s41598-025-98488-w), acoustic, optical and pressure sensors, 30 people | Same pulse variability from all three. The pressure sensor kept the most waveform detail. No BP reference in the abstract |
| [Ma 2024](https://doi.org/10.1016/j.heliyon.2024.e28652), wrist pressure plus finger optics against coronary angiography | 79% accuracy for lesion severity |
| [Cui 2022](https://doi.org/10.1016/j.cmpb.2021.106550), acoustic wrist pulse, coronary disease against healthy | 91% "identification". Compares groups, not a measurement |
| [Luo 2018](https://doi.org/10.1155/2018/2964816), pulse instrument, 450 people with hypertension and 479 without | Classifies groups, no pressure estimate |
| [Zuo 2016](https://doi.org/10.1109/JBHI.2014.2369821), pressure, optical and ultrasound | Each suits different diseases |
| Li S 等 2011, pulse graph against catheter | Mean cardiac output 5.4 and 5.5 L/min. Agreement within people not given |
| Chen SY 1992 · Zhang T 等 1994 · 王丽婷等 2021 | Pulse shape against circulation tests, cuff BP in stroke, and an instrument design |

[Zhang 2018](https://doi.org/10.1155/2018/4187349) (laser speckle) and [Malinauskas 2013](https://doi.org/10.3390/s130405368) (camera and projected pattern, on a model artery) show that optics can see the wrist pulse. Both need laboratory optics.

| Compared with a practitioner or questionnaire (does not count) | Finding |
|---|---|
| Li XY 等 2010 | Two clinicians agreed on the pulse only moderately, kappa 0.56 in 55 patients. The label itself is noisy |
| Zhou H 2021 | Force sensor matched experts in 92% of cases |
| Chu GX 等 2012 | 1,275 people sorted by health questionnaire |

**Decision.** No pulse-diagnosis method enters the roadmap. The best lead is optical reading of the wrist pulse for timing, and it still needs a published agreement figure.

## 7. Why cameras fail here

### Colour filters blur the oxygen signal

A clip oximeter compares two narrow bands, usually 660 and 940 nm. From measured [haemoglobin absorption](https://omlc.org/spectra/hemoglobin/summary.html) we computed how much the two-band ratio rises when saturation falls from 98% to 80%.

| Bands | Rise in the ratio |
|---|---:|
| 660 and 940 nm | 159% |
| 660 and 530 nm, both narrow | 140% |
| Same, with 10% of the red channel's light leaking in from green | 59% |
| Broad red and green filters, assumed shapes | 18% |

**Green light is not the problem. Overlap is.** The green pulse is about ten times stronger than the red one, so a small leak swamps the red channel. Our simple model gives a red-to-green pulse ratio of 0.08. The measured value in seated adults is 0.100 ± 0.025 ([Moço 2019](https://doi.org/10.1088/1361-6579/ab051a)), which supports the model. Ye 2024 says ordinary colour cameras depend strongly on the room light for this reason, and adds a filter that removes 580–605 nm. Lying down instead of sitting also moved the ratio, to 0.123.

### Skin tone

- Hospital oximeters already miss low oxygen more often in Black patients, 11.7% against 3.6% ([Sjoding 2020](https://doi.org/10.1056/NEJMc2029240)). Laboratory work agrees ([Feiner 2007](https://doi.org/10.1213/01.ane.0000285988.35174.d9)). Nine of 11 fingertip models did worse in the darkest group ([Leeb 2024](https://doi.org/10.1016/j.ebiom.2024.105051)). The problem is not limited to dark skin. Hidden low oxygen appeared in 20% of a mostly Han Chinese group of sick children ([Chen 2024](https://doi.org/10.1016/j.heliyon.2024.e28336)).
- Cameras lose more, because they rely on visible light, which melanin absorbs. See Zhu 2026 and Verkruysse 2017 above. Tang 2025 found the opposite, after calibrating on half of each person's own recording.
- Thin samples hide it. Heiden 2022 concludes that skin type did not affect accuracy. Only 28 of its 5,303 people had types V–VI. Across 100 facial pulse studies darker skin is under-represented ([Bondarenko 2025](https://doi.org/10.1038/s41746-025-01973-9)). [Dasari 2021](https://doi.org/10.1038/s41746-021-00462-z) measured pulse rate in India and Sierra Leone and found a mean difference of about 1 beat per minute. That says nothing about SpO₂ or BP.

### Room light and automatic white balance

White-balance gains cancel out of the oximetry ratio, until the camera mixes its colour channels. Most cameras mix them. In one worked example with a mild colour matrix, switching from a warm to a cool setting moved the ratio by 21%. A real fall of about 2.7 points of saturation does the same.

The studies agree. In Zhu 2026 the blue white-balance setting tracked each person's error (r = −0.57, p = 0.03). Chan 2023 turned automatic settings off, and its best result came under warm light. Hoffman 2022 shows automatic settings clipping the green channel. Tang 2025 trained on one camera and light setup and gained nothing on another.

### Memorized baselines

| Sign | Where it shows |
|---|---|
| Readings pulled to the middle | Talukdar 2022, Falter 2022, Andersson 2026 |
| Error close to the cohort's own spread | Heiden 2022, Lee 2026 |
| Accuracy that needs shared people | Mehta 2024. Schrumpf 2021, contact sensor: 16.4 mmHg with new people, 7.7 with shared people |
| Personal facts used as inputs, camera's share untested | Kapoor 2024 |
| Users reassured by low readings | [Plante 2018](https://doi.org/10.1038/s41746-018-0039-z), an app that under-reported high BP and was well liked |

### Regulation and safety

- **United States, wellness route.** FDA's [January 2026 policy](https://www.fda.gov/media/90652/download) lets optical BP and SpO₂ outputs count as wellness only if they do not guide medical decisions, do not stand in for a cleared device, and do not show clinical-looking values "unless validated". Nothing above would let MirrXor say validated.
- **United States, device route.** FDA's [January 2026 draft](https://www.fda.gov/media/190675/download) for cuffless BP asks for a resting test, a stability test over the labelled period and an induced-change test of at least 15 mmHg systolic, with 85 or more adults and at least 25% in each of three skin-tone groups. The [January 2025 draft](https://www.fda.gov/regulatory-information/search-fda-guidance-documents/pulse-oximeters-medical-purposes-non-clinical-and-clinical-performance-testing-labeling-and) for oximeters asks for A_rms below 3 and small gaps between skin-tone groups. FDA's website lists both as drafts.
- **Warnings.** In September 2025 FDA told the public not to use unauthorized BP devices, [software features included](https://www.fda.gov/medical-devices/safety-communications/do-not-use-unauthorized-devices-measuring-blood-pressure-fda-safety-communication). A [July 2025 letter](https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/warning-letters/whoop-inc-709755-07142025) treated a wearable's BP estimate as a medical device.
- **China.** NMPA's [2023 standards list](https://www.nmpa.gov.cn/directory/web/nmpa/images/1706780584890096340.docx) puts YY 9706.261—2023 for oximeters and YY 9706.230—2023 for automatic BP monitors in force from 15 January 2026. We found no NMPA guidance on camera or cuffless BP. That search is inconclusive.
- **Standards.** Intermittent cuffless devices still lack a finished ISO standard (Cohen 2026). The European Society of Hypertension proposes six tests, including recalibration and exercise ([Stergiou 2023](https://doi.org/10.1097/HJH.0000000000003483)). [IEEE 1708](https://doi.org/10.1109/IEEESTD.2014.6882122) and its [2019 amendment](https://doi.org/10.1109/IEEESTD.2019.8859685) cover wearables. We read none of the ISO or IEEE texts, only documents that quote them.
- **Safety.** A false normal reading delays care. Never lower anyone's oxygen for MirrXor, and never ask for breath-holding.

## 8. What the synthetic audit shows

[The harness](../experiments/spo2_bp_audit/README.md) invents people, gives each simulated model the same data, and applies the locked gates. Counts are out of 200 cohorts of 60 people. **These numbers describe the generator and say nothing about any real camera.**

| Simulated BP model | Resting MAE | Usual resting grade | Within 5 ± 8 at rest | Passes all gates | Caught by |
|---|---:|---|---:|---:|---|
| Repeats the calibration reading | 3.3 | A | 200 | **0** | G2, G3, G4 |
| Age, sex and body mass index | 5.7 | B | 197 | **0** | G2, G3, G4 |
| Looks up the nearest face, people shared | 4.1 | A | 200 | **0** | G2, G3, G4 |
| Same lookup, new people | 8.8 | D | 0 | **0** | G2, G3, G4 |
| Heart rate only | 4.7 | A or B | 200 | **0** | G2, G3, G4 |
| Usual response to each maneuver | 3.3 | A | 200 | **0** | Within-maneuver slope only |
| Tracker whose calibration ages | 4.1 | A | 200 | **0** | G5 |
| Tracker weak on dark skin | 4.2 | A | 200 | **0** | G6, and G2 in nine cohorts |
| Working tracker | 4.1 | A | 200 | **199** | — |

| Simulated SpO₂ model | A_rms at rest | A_rms over 70–100% | Passes all gates | Caught by |
|---|---:|---:|---:|---|
| Always 97% | 1.2 | 15.9 | **0** | G2, G3, G4, G7. G1 blocks a resting-only test |
| Personal resting value | 0.9 | 16.3 | **0** | Same |
| Ratio with a skin-tone offset | 2.0 | 3.2 | **0** | G6 only |
| Working ratio | 2.0 | 2.2 | **200** | — |

**The locked success rule holds from 45 people**, 15 per skin-tone group. The working BP tracker passed 172 of 200 cohorts at 30 people, 191 at 45, 199 at 60 and 200 at 90. Each faulty model was rejected in at least 199 of 200 at every size.

Four points for anyone designing a test:

1. **Rest proves nothing.** By arithmetic alone, a model with no camera earns grade A when a person's pressure wanders by less than 5.9 mmHg SD around the calibration reading, and grade B below 7.4. A wide range of pressures, as ISO 81060-2 demands, exposed the demographic model (grade D in 99 of 100 cohorts). It did not expose the repeated calibration reading, which kept grade A in all 100.
2. **Pooling hides it.** With 5% of windows taken during a real change, the repeated calibration reading still scored grade A and stayed inside 5 ± 8. Report change windows separately.
3. **FDA's draft change test can be gamed by a camera.** A model that recognises the maneuver and returns its usual response passed that test in 148 of 200 cohorts. It passed in every cohort when people responded alike (SD 6 mmHg or less) and in none when they differed more (SD 10). Only the slope across people inside one maneuver caught it. A wrist sensor cannot see the maneuver. A camera can.
4. **Ageing shows at the next visit.** Personal drift with an SD of 0.35 mmHg per day failed at day 28 in 98 of 100 cohorts, 0.6 at day 14 in all, and 1.0 at day 7 in 87.

## 9. Predictions scored

| ID | Outcome |
|---|---|
| P1, P2 | **Held.** NO-GO for both |
| P3 | **Held.** Filtered cameras scored 1.2 to 2.9 in 26 to 46 people. RGB came close only in two people (Chan 2023), after aligning each person (Shao 2024) or with the split unstated (Amouri 2026) |
| P4 | **Wrong.** We expected at least 70% never to test below 85%. Of 14 contactless studies with a known lower limit, nine went below it. The field has moved on, and error grew with the range |
| P5 | **Held.** None of 22 camera BP studies was confirmed to compare with demographics or a personal mean. Three used the cohort mean, and Sahl 2025 does not name its baseline in the abstract |
| P6 | **Held on thin evidence.** One paper with two cohorts prints both spreads, 0.87 and 0.91 |
| P7 | **Held.** Aurora, Lee 2026, Tan 2023 |
| P8 | **Probably wrong.** Tang 2025 prints an error for skin tones 5–6 from 23 recordings. The number of people and the scale are not stated |
| P9 | **Held**, for only three papers |
| P10 | **Held.** 樊骏 2025, Song 2024 |

Eight of ten held. The author knew this field beforehand, so that is weak support.

## 10. What MirrXor should do

1. **Ship no SpO₂ or BP output.** Keep both rows in [reference-recorder.md](reference-recorder.md) as deferred. Section 1 now says what would reopen them.
2. **Port the change gates to pulse rate. This is the next task.** [The bench](../bench/README.md) lists tracking of pulse change as unscored. Move G2, G3 and G4 from `gates.py` into it, with a carried-forward personal median as the rival. It needs no new recordings.
3. **Add a sham block to the [calibration pilot](calibration-pilot.md).** Include a visible movement that barely changes the pulse, so a model cannot score by recognising the activity.
4. **Keep cuff and finger-oximeter readings as spot labels for people.** Do not train a camera model on them.
5. **Screen outside models first.** Any checkpoint that claims SpO₂ or BP must pass G1 to G6 on its own predictions before we spend time on it.
6. **If BP is ever reopened, test one thing.** Use pulse delay between face and palm to detect change, the design in Chen 2026. Plan at least 45 people with 15 per skin-tone group, three maneuvers in random order plus a sham, visits on days 14 and 28, and four rivals: carried-forward cuff, demographics, heart rate and usual response. Stop at the first failed gate. This needs a clinical partner and ethics approval, and it is only a screen. FDA's draft asks for 85.

## 11. Limits and changes to the plan

- **One reader.** Nobody else checked the tiers or the choice of papers.
- **Unread texts.** Full text was not available to us for van Gastel 2022, Guazzi 2015, Luo 2019 or Yang 2020. Van Gastel 2022 matters most, because its reference could lift one camera study to tier 1a. It would still fail E2.
- **Invented data.** The working tracker's noise of 4 mmHg and the spread of responses are assumptions. No camera has shown that performance. The sample sizes above depend on them.
- **Limits quoted from memory in section 1** were checked. ISO's 4 points is quoted in Verkruysse 2017. The skin-tone gaps of 1.5 and 3.5 points match FDA's 2025 draft. The 15 mmHg change matches its 2026 draft.
- **Added after locking:** the comparison with FDA's draft test, the sweeps of drift and response, the mixing test, the wide-BP cohort and the optics calculation. Treat them as exploratory.
- **Changed after the first trial cohort and before the full run:** the oxygen session went from six resting windows to three, because G1 correctly rejected the padded version. The dark-skin tracker was made milder, because G4 caught the first version before G6 could. No threshold changed.

## 12. Sources

◆ marks teams based in mainland China or Hong Kong writing in English. **Full text** means we read the relevant passages there. Everything else was read as an abstract.

**Blood oxygen from cameras and phones**

- Amouri S, Rivest-Hénault D, Vaughan T, et al. [Regression Models for Non-Contact Blood Oxygen Saturation Estimation from Facial rPPG Signals Using Hypoxic Data](https://doi.org/10.1109/EMBC60369.2026.11837267). EMBC 2026.
- Chan M, Zhu L, Vatanparvar K, et al. [Estimating SpO₂ with Deep Oxygen Desaturations from Facial Video Under Various Lighting Conditions: A Feasibility Study](https://doi.org/10.1109/EMBC40787.2023.10340025). EMBC 2023.
- Cheng CH, Yuen Z, Chen S, et al. [Contactless Blood Oxygen Saturation Estimation from Facial Videos Using Deep Learning](https://doi.org/10.3390/bioengineering11030251). Bioengineering 2024;11(3):251. **Full text.** ◆
- Guazzi AR, Villarroel M, Jorge J, et al. [Non-contact measurement of oxygen saturation with an RGB camera](https://doi.org/10.1364/BOE.6.003320). Biomedical Optics Express 2015;6(9):3320.
- Hoffman JS, Viswanath VK, Tian C, et al. [Smartphone camera oximetry in an induced hypoxemia study](https://doi.org/10.1038/s41746-022-00665-y). npj Digital Medicine 2022;5(1):146. **Full text.**
- Jordan TB, Meyers CL, Schrading WA, et al. [The utility of iPhone oximetry apps: A comparison with standard pulse oximetry measurement in the emergency department](https://doi.org/10.1016/j.ajem.2019.07.020). The American Journal of Emergency Medicine 2020;38(5):925–928.
- Kim NH, Yu SG, Kim SE, et al. [Non-Contact Oxygen Saturation Measurement Using YCgCr Color Space with an RGB Camera](https://doi.org/10.3390/s21186120). Sensors 2021;21(18):6120. **Full text.**
- Kong L, Zhao Y, Dong L, et al. [Non-contact detection of oxygen saturation based on visible light imaging device using ambient light](https://doi.org/10.1364/OE.21.017464). Optics Express 2013;21(15):17464. ◆
- Lan T, Li G, Lin L. [A non-contact oxygen saturation detection method based on dynamic spectrum](https://doi.org/10.1016/j.infrared.2022.104421). Infrared Physics & Technology 2022;127:104421. ◆
- Liao W, Liang F, Zhang C, et al. [Towards generalizable contactless oximetry from multispectral video via deep domain-adaptive learning strategy](https://doi.org/10.1364/BOE.595711). Biomedical Optics Express 2026;17(7):3474. **Full text.**
- Mathew J, Tian X, Wong CW, et al. [Remote Blood Oxygen Estimation From Videos Using Neural Networks](https://doi.org/10.1109/JBHI.2023.3236631). IEEE Journal of Biomedical and Health Informatics 2023;27(8):3710–3720. **Full text.**
- Moço A, Verkruysse W. [Pulse oximetry based on photoplethysmography imaging with red and green light](https://doi.org/10.1007/s10877-019-00449-y). Journal of Clinical Monitoring and Computing 2021;35(1):123–133.
- Moço A, Stuijk S, de Haan G. [Posture effects on the calibratability of remote pulse oximetry in visible light](https://doi.org/10.1088/1361-6579/ab051a). Physiological Measurement 2019;40(3):035005.
- Nishidate I, Yasui R, Nagao N, et al. [RGB camera-based simultaneous measurements of percutaneous arterial oxygen saturation, tissue oxygen saturation, pulse rate, and respiratory rate](https://doi.org/10.3389/fphys.2022.933397). Frontiers in Physiology 2022;13:933397.
- Peng J, Su W, Chen H, et al. [CL-SPO2Net: Contrastive Learning Spatiotemporal Attention Network for Non-Contact Video-Based SpO₂ Estimation](https://doi.org/10.3390/bioengineering11020113). Bioengineering 2024;11(2):113. **Full text.** ◆
- Petersen AG, Kjær MR, Sørensen HBD. [Remote Estimation of Peripheral Oxygen Saturation and Pulse Rate From Facial Analysis Using a Smartphone Camera](https://doi.org/10.1109/EMBC40787.2023.10340995). EMBC 2023.
- Pham C, Poorzargar K, Nagappa M, et al. [Effectiveness of consumer-grade contactless vital signs monitors: a systematic review and meta-analysis](https://doi.org/10.1007/s10877-021-00734-9). Journal of Clinical Monitoring and Computing 2022;36(1):41–54. **Full text.**
- Pirzada P, Morrison D, Doherty G, et al. [Automated Remote Pulse Oximetry System (ARPOS)](https://doi.org/10.3390/s22134974). Sensors 2022;22(13):4974. **Full text.**
- Shao D, Liu C, Tsow F, et al. [Noncontact Monitoring of Blood Oxygen Saturation Using Camera and Dual-Wavelength Imaging System](https://doi.org/10.1109/TBME.2015.2481896). IEEE Transactions on Biomedical Engineering 2016;63(6):1091–1098.
- Shao Q, Zhu L, Ahmed M, et al. [Normalization is All You Need: Robust Full-Range Contactless SpO₂ Estimation Across Users](https://doi.org/10.1109/ICASSP48485.2024.10446435). ICASSP 2024.
- Talukdar D, De Deus LF, Sehgal N. [Evaluation of a Camera-Based Monitoring Solution Against Regulated Medical Devices to Measure Heart Rate, Respiratory Rate, Oxygen Saturation, and Blood Pressure](https://doi.org/10.7759/cureus.31649). Cureus 2022. **Full text.**
- Tang J, Liu X, McDuff D, et al. [Camera Measurement of Blood Oxygen Saturation](https://doi.org/10.48550/arXiv.2503.01699). arXiv, preprint 2025. **Full text.** ◆
- van Gastel M, Verkruysse W. [Contactless SpO₂ with an RGB camera: experimental proof of calibrated SpO₂](https://doi.org/10.1364/BOE.471332). Biomedical Optics Express 2022;13(12):6791.
- Verkruysse W, Bartula M, Bresch E, et al. [Calibration of Contactless Pulse Oximetry](https://doi.org/10.1213/ANE.0000000000001381). Anesthesia & Analgesia 2017;124(1):136–145. **Full text.**
- Wei B, Wu X, Zhang C, et al. [Analysis and improvement of non-contact SpO₂ extraction using an RGB webcam](https://doi.org/10.1364/BOE.423508). Biomedical Optics Express 2021;12(8):5227. ◆
- Wu BJ, Wu BF, Dong YC, et al. [Peripheral Oxygen Saturation Measurement Using an RGB Camera](https://doi.org/10.1109/JSEN.2023.3284196). IEEE Sensors Journal 2023;23(21):26551–26563.
- Wuyart A, Abensur Vuillaume L, Maaoui C, et al. [A survey of blood oxygen saturation assessment from video](https://doi.org/10.1016/j.bspc.2025.108069). Biomedical Signal Processing and Control 2025;110:108069.
- Ye Y, Pan L, Yu D, et al. [Notch RGB-camera based SpO₂ estimation: a clinical trial in neonatal intensive care unit](https://doi.org/10.1364/BOE.510925). Biomedical Optics Express 2024;15(1):428. ◆
- Zhu L, Gwak M, Vatanparvar K, et al. [Contactless Human Oxygen Saturation Detection Using RGB Camera in an Induced Hypoxemia Study with Varied Skin Types](https://doi.org/10.21203/rs.3.rs-9053537/v1). Research Square, preprint 2026. **Full text.**
- Zhu L, Vatanparvar K, Gwak M, et al. [Contactless SpO₂ Detection from Face Using Consumer Camera](https://doi.org/10.1109/BSN56160.2022.9928509). IEEE BSN 2022.

**Skin tone and reference error**

- Bondarenko M, Menon C, Elgendi M. [Demographic bias in public remote photoplethysmography datasets](https://doi.org/10.1038/s41746-025-01973-9). npj Digital Medicine 2025;8(1):593.
- Chen QC, Shen JJ, Huang YL, et al. [Discrepancy between arterial oxygen saturation and pulse oximetry measurement in a Chinese pediatric patient cohort](https://doi.org/10.1016/j.heliyon.2024.e28336). Heliyon 2024;10(7):e28336. ◆
- Dasari A, Prakash SKA, Jeni LA, et al. [Evaluation of biases in remote photoplethysmography methods](https://doi.org/10.1038/s41746-021-00462-z). npj Digital Medicine 2021;4(1):91. **Full text.**
- Feiner JR, Severinghaus JW, Bickler PE. [Dark Skin Decreases the Accuracy of Pulse Oximeters at Low Oxygen Saturation: The Effects of Oximeter Probe Type and Gender](https://doi.org/10.1213/01.ane.0000285988.35174.d9). Anesthesia & Analgesia 2007;105(6):S18–S23.
- Leeb G, Auchus I, Law T, et al. [The performance of 11 fingertip pulse oximeters during hypoxemia in healthy human participants with varied, quantified skin pigment](https://doi.org/10.1016/j.ebiom.2024.105051). EBioMedicine 2024;102:105051.
- Sjoding MW, Dickson RP, Iwashyna TJ, et al. [Racial Bias in Pulse Oximetry Measurement](https://doi.org/10.1056/NEJMc2029240). New England Journal of Medicine 2020;383(25):2477–2478. **Full text.**

**Blood pressure from cameras**

- Akamatsu Y, Ebihara AF, Umematsu T. [U-FaceBP: Uncertainty-Aware Bayesian Ensemble Deep Learning for Face Video-Based Blood Pressure Estimation](https://doi.org/10.1109/TIM.2026.3687304). IEEE Transactions on Instrumentation and Measurement 2026;75:4008515–4008515. **Full text.**
- Andersson ME, Rubertsson C, Psouni E, et al. [Evaluating a Smartphone App to Monitor Blood Pressure in Normotensive Pregnancies, High-Risk Pregnancies, and Women With Preeclampsia: Prospective Longitudinal Feasibility Study](https://doi.org/10.2196/70370). JMIR Human Factors 2026;13:e70370–e70370. **Full text.**
- Chen W, Zhang J, Chen S, et al. [Contactless Screening of Exercise-Induced Blood Pressure Changes Based on Face-Palm Pulse Transit Time](https://doi.org/10.1109/EMBC60369.2026.11837435). EMBC 2026. ◆
- Cheng CH, Chin JW, Wong KL, et al. [Remote Blood Pressure Estimation from Facial Videos Using Transfer Learning: Leveraging PPG to rPPG Conversion](https://doi.org/10.1109/WACV61041.2025.00415). WACV 2025. **Full text.** ◆
- Heiden E, Jones T, Brogaard Maczka A, et al. [Measurement of Vital Signs Using Lifelight Remote Photoplethysmography: Results of the VISION-D and VISION-V Observational Studies](https://doi.org/10.2196/36340). JMIR Formative Research 2022;6(11):e36340. **Full text.**
- Jang J, Ryu S, Park K, et al. [Personalized Blood Pressure Estimation via Smartphone-based Remote Photoplethysmography Using Transfer Learning and Linear Calibration](https://doi.org/10.1109/EMBC60369.2026.11836645). EMBC 2026.
- Kapoor M, Holman B, Cohen C. [Contactless and Calibration-Free Blood Pressure and Pulse Rate Monitor for Screening and Monitoring of Hypertension: Cross-Sectional Validation Study](https://doi.org/10.2196/57241). JMIR Cardio 2024;8:e57241. **Full text.**
- Luo H, Yang D, Barszczyk A, et al. [Smartphone-Based Blood Pressure Measurement Using Transdermal Optical Imaging Technology](https://doi.org/10.1161/CIRCIMAGING.119.008857). Circulation: Cardiovascular Imaging 2019;12(8):e008857. ◆
- Pham C, Poorzargar K, Panesar D, et al. [Video plethysmography for contactless blood pressure and heart rate measurement in perioperative care](https://doi.org/10.1007/s10877-023-01074-6). Journal of Clinical Monitoring and Computing 2024;38(1):121–130.
- Sahl F, Woyczyk A, Fleischhauer V, et al. [Non-contact blood pressure estimation by imaging photoplethysmography](https://doi.org/10.1109/EMBC58623.2025.11252987). EMBC 2025.
- Schrumpf F, Frenzel P, Aust C, et al. [Assessment of Non-Invasive Blood Pressure Prediction from PPG and rPPG Signals Using Deep Learning](https://doi.org/10.3390/s21186022). Sensors 2021;21(18):6022. **Full text.**
- Shirbani F, Blackmore C, Kazzi C, et al. [Sensitivity of Video-Based Pulse Arrival Time to Dynamic Blood Pressure Changes](https://doi.org/10.1109/EMBC.2018.8513058). EMBC 2018.
- Shirbani F, Moriarty A, Hui N, et al. [Contactless video-based photoplethysmography technique comparison investigating pulse transit time estimation of arterial blood pressure](https://doi.org/10.1109/EMBC46164.2021.9629489). EMBC 2021.
- Sugita N, Obara K, Yoshizawa M, et al. [Techniques for estimating blood pressure variation using video images](https://doi.org/10.1109/EMBC.2015.7319325). EMBC 2015.
- Sugita N, Noro T, Yoshizawa M, et al. [Estimation of Absolute Blood Pressure Using Video Images Captured at Different Heights from the Heart](https://doi.org/10.1109/EMBC.2019.8856362). EMBC 2019.
- Tan SYL, Chai JX, Choi M, et al. [Remote Photoplethysmography Technology for Blood Pressure and Hemoglobin Level Assessment in the Preoperative Assessment Setting: Algorithm Development Study](https://doi.org/10.2196/60455). JMIR Formative Research 2025;9:e60455–e60455. **Full text.**
- Xing W, Shi Y, Wu C, et al. [Predicting blood pressure from face videos using face diagnosis theory and deep neural networks technique](https://doi.org/10.1016/j.compbiomed.2023.107112). Computers in Biology and Medicine 2023;164:107112. ◆
- Yang D, Xiao G, Wei J, et al. [Preliminary assessment of video-based blood pressure measurement according to ANSI/AAMI/ISO81060-2:2013 guideline accuracy criteria: Anura smartphone app with transdermal optimal imaging technology](https://doi.org/10.1097/MBP.0000000000000467). Blood Pressure Monitoring 2020;25(5):295–298. ◆
- Yang L, Gu S, Liu B, et al. [A non-contact blood pressure measurement method based on face video](https://doi.org/10.1007/s13246-025-01645-8). Physical and Engineering Sciences in Medicine 2025;48(4):2059–2067. ◆

**Cuffless blood pressure from contact sensors**

- Chandrasekhar A, Kim CS, Naji M, et al. [Smartphone-based blood pressure monitoring via the oscillometric finger-pressing method](https://doi.org/10.1126/scitranslmed.aap8674). Science Translational Medicine 2018;10(431):eaap8674.
- Cohen JB, Byfield RL, Hardy ST, et al. [Cuffless Devices for the Measurement of Blood Pressure: A Scientific Statement From the American Heart Association](https://doi.org/10.1161/HYP.0000000000000254). Hypertension 2026;83(3). **Full text.**
- Ding X, Zhang Y, Tsang HK. [Impact of heart disease and calibration interval on accuracy of pulse transit time–based blood pressure estimation](https://doi.org/10.1088/0967-3334/37/2/227). Physiological Measurement 2016;37(2):227–237. ◆
- Falter M, Scherrenberg M, Driesen K, et al. [Smartwatch-Based Blood Pressure Measurement Demonstrates Insufficient Accuracy](https://doi.org/10.3389/fcvm.2022.958212). Frontiers in Cardiovascular Medicine 2022;9:958212.
- Lee S, Al-antari MA, Lee G. [Lightweight Calibration-Based Blood Pressure Tracking from Photoplethysmography Features for Smart Devices: Accuracy, Model Size and Recalibration Interval](https://doi.org/10.3390/diagnostics16223713). Diagnostics 2026;16(22):3713. **Full text.**
- Mehta S, Kwatra N, Jain M, et al. [Examining the challenges of blood pressure estimation via photoplethysmogram](https://doi.org/10.1038/s41598-024-68862-1). Scientific Reports 2024;14(1):18318. **Full text.**
- Mieloszyk R, Twede H, Lester J, et al. [A Comparison of Wearable Tonometry, Photoplethysmography, and Electrocardiography for Cuffless Measurement of Blood Pressure in an Ambulatory Setting](https://doi.org/10.1109/JBHI.2022.3153259). IEEE Journal of Biomedical and Health Informatics 2022;26(7):2864–2875.
- Mukkamala R, Shroff SG, Landry C, et al. [The Microsoft Research Aurora Project: Important Findings on Cuffless Blood Pressure Measurement](https://doi.org/10.1161/HYPERTENSIONAHA.122.20410). Hypertension 2023;80(3):534–540. **Full text.**
- Mukkamala R, Shroff SG, Kyriakoulis KG, et al. [Cuffless Blood Pressure Measurement: Where Do We Actually Stand?](https://doi.org/10.1161/HYPERTENSIONAHA.125.24822). Hypertension 2025;82(6):957–970. **Full text.**
- Natarajan K, Block RC, Yavarimanesh M, et al. [Photoplethysmography Fast Upstroke Time Intervals Can Be Useful Features for Cuff-Less Measurement of Blood Pressure Changes in Humans](https://doi.org/10.1109/TBME.2021.3087105). IEEE Transactions on Biomedical Engineering 2022;69(1):53–62.
- Plante TB, O’Kelly AC, Urrea B, et al. [User experience of instant blood pressure: exploring reasons for the popularity of an inaccurate mobile health app](https://doi.org/10.1038/s41746-018-0039-z). npj Digital Medicine 2018;1(1):31.
- Proença M, Rigon PA, Bonnier G, et al. [Long-term stability and blood pressure change tracking with a cuffless wearable device in hypertensive patients](https://doi.org/10.1080/08037051.2026.2707794). Blood Pressure 2026;35(1):2707794.
- Stergiou GS, Avolio AP, Palatini P, et al. [European Society of Hypertension recommendations for the validation of cuffless blood pressure measuring devices: European Society of Hypertension Working Group on Blood Pressure Monitoring and Cardiovascular Variability](https://doi.org/10.1097/HJH.0000000000003483). Journal of Hypertension 2023;41(12):2074–2087.
- Tan I, Gnanenthiran SR, Chan J, et al. [Evaluation of the ability of a commercially available cuffless wearable device to track blood pressure changes](https://doi.org/10.1097/HJH.0000000000003428). Journal of Hypertension 2023;41(6):1003–1010. **Full text.**
- Vybornova A, Polychronopoulou E, Wurzner-Ghajarzadeh A, et al. [Blood pressure from the optical Aktiia Bracelet: a 1-month validation study using an extended ISO81060-2 protocol adapted for a cuffless wrist device](https://doi.org/10.1097/MBP.0000000000000531). Blood Pressure Monitoring 2021;26(4):305–311.
- Walzel S, Sebestova H, Rafl-Huttova V, et al. [Long-term accuracy and stability of blood pressure measurements from a smartwatch: Prospective validation study](https://doi.org/10.1177/20552076261415923). Digital Health 2026;12:20552076261415923. **Full text.**
- Yavarimanesh M, Block RC, Natarajan K, et al. [Assessment of Calibration Models for Cuff-Less Blood Pressure Measurement After One Year of Aging](https://doi.org/10.1109/TBME.2021.3136492). IEEE Transactions on Biomedical Engineering 2022;69(6):2087–2093.

**Pulse diagnosis sensors**

- Cui J, Song L. [Wrist pulse diagnosis of stable coronary heart disease based on acoustics waveforms](https://doi.org/10.1016/j.cmpb.2021.106550). Computer Methods and Programs in Biomedicine 2022;214:106550. ◆
- Kumar S, Tayade A, Shrivastava A, et al. [Quantitative comparison of the performance of acoustic, optical and pressure sensors for pulse wave analysis](https://doi.org/10.1038/s41598-025-98488-w). Scientific Reports 2025;15(1):14006. **Full text.**
- Luo ZY, Cui J, Hu XJ, et al. [A Study of Machine-Learning Classifiers for Hypertension Based on Radial Pulse Wave](https://doi.org/10.1155/2018/2964816). BioMed Research International 2018;2018:1–12. ◆
- Ma X, Guo R, Zhang C, et al. [An innovative approach for assessing coronary artery lesions: Fusion of wrist pulse and photoplethysmography using a multi-sensor pulse diagnostic device](https://doi.org/10.1016/j.heliyon.2024.e28652). Heliyon 2024;10(7):e28652. ◆
- Malinauskas K, Palevicius P, Ragulskis M, et al. [Validation of Noninvasive MOEMS-Assisted Measurement System Based on CCD Sensor for Radial Pulse Analysis](https://doi.org/10.3390/s130405368). Sensors 2013;13(4):5368–5380.
- Ribeiro de Moura NG, Cordovil I, de Sá Ferreira A. [Traditional Chinese medicine wrist pulse-taking is associated with pulse waveform analysis and hemodynamics in hypertension](https://doi.org/10.1016/S2095-4964%2816%2960233-9). Journal of Integrative Medicine 2016;14(2):100–113.
- Song J, Choi JY, Lee BW, et al. [Visualizing a Cold Stress-Specific Pulse Wave in Traditional Pulse Diagnosis (‘Tight Pulse’) Correlated with Vascular Changes in the Radial Artery Induced by a Cold Pressor Trial](https://doi.org/10.3390/s24072086). Sensors 2024;24(7):2086.
- Zhang H, Wu S, Li W, et al. [Precise Detection of Wrist Pulse Using Digital Speckle Pattern Interferometry](https://doi.org/10.1155/2018/4187349). Evidence-Based Complementary and Alternative Medicine 2018;2018(1):4187349. ◆
- Zuo W, Wang P, Zhang D. [Comparison of Three Different Types of Wrist Pulse Signals by Their Physical Meanings and Diagnosis Performance](https://doi.org/10.1109/JBHI.2014.2369821). IEEE Journal of Biomedical and Health Informatics 2016;20(1):119–127. ◆

**Chinese-language papers**

Titles appear in Chinese where the publisher or registry page shows them. The others carry the English title registered in PubMed, in brackets.

- 齐林, 高启赫, 关舒月, 李永春. [基于面部视频的非接触式血氧饱和度估计方法](https://doi.org/10.12068/j.issn.1005-3026.2026.20250067). 东北大学学报（自然科学版） 2026;47(1):42–51. **Full text.**
- 周运梁, 何源夏, 冯子麒, 等. [EBP-Net: 多尺度注意力约束的人脸视频血压预测](https://doi.org/10.19678/j.issn.1000-3428.0070243). 计算机工程 2026;52(6):403–413.
- Yan H, Li X, Zhu T, et al. [基于视频流的非接触式连续血压检测算法研究](https://doi.org/10.7507/1001-5515.202211071). 生物医学工程学杂志 2023;40(2):249–256.
- 凌力, 李昱旻, 李建清, 刘澄玉. [基于腰带式心电脉搏同步监测的动态血压预测](https://doi.org/10.3969/j.issn.1005-202X.2026.08.010). 中国医学物理学杂志 2026;43(8).
- 李明月, 袁智颖, 李若薇, 等. [基于多特征参数的无创连续血压测量系统的研制](https://doi.org/10.12455/j.issn.1671-7104.230417). 中国医疗器械杂志 2024;48(6):670–677.
- 邹雪, 范俊豪, 罗彬彬, 等. [基于双通道反射式微纳光纤耦合器膜片的精准连续血压监测](https://doi.org/10.3788/AOS231738). 光学学报 2024;44(7):0728001.
- 樊骏, 郑泽希, 项华中, 陶嘉庆. [非接触光纤探头法测量人体腕部桡动脉脉搏波](https://doi.org/10.3788/CJL250479). 中国激光 2025;52(15):1507201.
- 王丽婷, 刘长松, 赵亚楠, 等. [一种血液容积脉搏波测量仪及其辅助针灸应用](https://doi.org/10.13702/j.1000-0607.20210126). 针刺研究 2021;46(6):480–485.
- 孔令琴, 赵跃进, 董立泉, 等. [基于成像光电容积描记技术的非接触式生理参数检测及其应用](https://doi.org/10.3788/AOS230755). 光学学报 2023;43(15):1512002. Review.
- Liu Y, Wu S, Zhuang C, et al. [[Research on Pulse Oximetry Method Based on Android Smartphone]](https://pubmed.ncbi.nlm.nih.gov/29862722/). 中国医疗器械杂志 2017;41(5):346–348.
- Miao C, Mu D, Zhang C, et al. [[Research on the Method of Blood Pressure Monitoring Based on Multiple Parameters of Pulse Wave]](https://pubmed.ncbi.nlm.nih.gov/26964321/). 生物医学工程学杂志 2015;32(5):1113–1117.
- Fang W, Dou J, Hu X, et al. [[Cuffless blood pressure acquisition system based on a novel calibration method]](https://pubmed.ncbi.nlm.nih.gov/21553528/). 中国医疗器械杂志 2011;35(1):6–10.
- Zhang J, Zhang X, Mu W, et al. [[Non-contact Blood Pressure Measurement Method Using Frequency Modulated Continuous Wave Radar]](https://pubmed.ncbi.nlm.nih.gov/36254472/). 中国医疗器械杂志 2022;46(5):481–484.
- Zhou X, Wu W, Bao S. [[Mobile Health: IEEE Standard for Wearable Cuffless Blood Pressure Measuring Devices]](https://pubmed.ncbi.nlm.nih.gov/26665952/). 中国医疗器械杂志 2015;39(4):285–287.
- Cheng W, He HW, Liu DW, et al. [[Comparison of invasive and non-invasive blood pressure in critically ill patients]](https://pubmed.ncbi.nlm.nih.gov/30392257/). 中华医学杂志 2018;98(37):3005–3008.
- Li S, Zhang X. [[The research and design of non-invasive cardiac output detector based on pulse graph theory]](https://pubmed.ncbi.nlm.nih.gov/22242381/). 中国医疗器械杂志 2011;35(5):344–347.
- Zhou H. [[Full-information Force Sensor for Pulse Condition Diagnose]](https://pubmed.ncbi.nlm.nih.gov/33825371/). 中国医疗器械杂志 2021;45(2):141–144.
- Li XY, Wen ZH, Liang WX, et al. [[Evaluation of consistency of tongue and pulse signs observed by traditional Chinese medicine clinicians]](https://pubmed.ncbi.nlm.nih.gov/21144458/). 中西医结合学报 2010;8(12):1153–1158.
- Chu GX, Chen QG, Xu JT, et al. [[Analysis on pulse diagram characteristics of subjects with subhealth state]](https://pubmed.ncbi.nlm.nih.gov/23073193/). 中西医结合学报 2012;10(10):1099–1105.
- Zhang T, Huang ZF, Zhu YL. [[Observation on cunkou pulse picture, sphygomogram and forearm rheohemogram of acute stroke patients]](https://pubmed.ncbi.nlm.nih.gov/8044012/). 中国中西医结合杂志 1994;14(2):77–79.
- Chen SY. [[Relation between cardiac function and the pulse condition, sphygmogram in patients with hemopathy]](https://pubmed.ncbi.nlm.nih.gov/1504532/). 中国中西医结合杂志 1992;12(3):148–150.

**Regulators, standards records and reference data**

- FDA. [Pulse Oximeters. Premarket Notification Submissions](https://www.fda.gov/media/72470/download). Final guidance, 2013.
- FDA. [Pulse Oximeters for Medical Purposes](https://www.fda.gov/regulatory-information/search-fda-guidance-documents/pulse-oximeters-medical-purposes-non-clinical-and-clinical-performance-testing-labeling-and). Draft guidance, January 2025.
- FDA. [Cuffless Non-invasive Blood Pressure Measuring Devices](https://www.fda.gov/media/190675/download). Draft guidance, January 2026.
- FDA. [General Wellness: Policy for Low Risk Devices](https://www.fda.gov/media/90652/download). Final guidance, 6 January 2026.
- FDA. [Do Not Use Unauthorized Devices for Measuring Blood Pressure](https://www.fda.gov/medical-devices/safety-communications/do-not-use-unauthorized-devices-measuring-blood-pressure-fda-safety-communication). Safety communication, 16 September 2025.
- FDA. [Warning letter to WHOOP, Inc.](https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/warning-letters/whoop-inc-709755-07142025) 14 July 2025.
- 国家药监局. [2023 年发布的医疗器械行业标准清单](https://www.nmpa.gov.cn/directory/web/nmpa/images/1706780584890096340.docx). YY 9706.230—2023 and YY 9706.261—2023.
- IEEE. [Std 1708-2014, Wearable Cuffless Blood Pressure Measuring Devices](https://doi.org/10.1109/IEEESTD.2014.6882122). Registry record only.
- IEEE. [Std 1708a-2019, Amendment 1](https://doi.org/10.1109/IEEESTD.2019.8859685). Registry record only.
- Prahl S. [Tabulated Molar Extinction Coefficient for Hemoglobin in Water](https://omlc.org/spectra/hemoglobin/summary.html). Oregon Medical Laser Center.
