# How often an Apple Watch gives heart rate and SpO₂ at a desk

**Status: finished December 29, 2026.** Section 1 was [locked and pushed](https://github.com/qxlsz/mirrxor/commit/f41664b) before any search and is unchanged. This is document research. Nothing was built or run on a Watch. Cited pages were opened the same day unless marked otherwise.

## Answer

**Conditional go for short sessions that the wearer starts. No-go for all-day readings, and for any promise of zero Fitness effect.** By the locked rule the go covers Series 12, Ultra 2 and Ultra 4. On other models it is my judgement, because no battery test without GPS exists for them.

| At a desk | Time between readings | Readings an hour | Reaches a Watch app |
|---|---|---:|---|
| Workout session | About 5 s, 8 to 10 s in one older study | up to 720 | As they come, screen on or off |
| Passive, Series 6 to 11 and Ultra 1 to 3 | About 5 min, only while still | about 12 | At most hourly in the background |
| Passive, Series 12 and Ultra 4 | 5 s on the Watch face, 30 s in HealthKit | about 120 stored | At most hourly in the background |
| Blood oxygen | About 30 min at best, only while still | 2 at most | At most hourly in the background |

- **Blood oxygen.** No app can start a measurement. Only the wearer can, in Apple's own app.
- **Battery.** The one controlled test without GPS used 8.6 to 9.4 points an hour, on an older Watch. I found no test of a seated session on Series 8, 9, 10 or Ultra.
- **Ending without saving is not clean.** No workout appears in Health, but Exercise minutes and Move energy still count. In the one measured case that was 60 minutes and about 216 kcal an hour, for someone who reports no exercise in that time.
- **Locked iPhone.** Apps lose access to Health 10 minutes after the phone locks. The Watch app keeps running, and Apple allows it to send by message to the iPhone app or by its own HTTPS. I found no test with a phone known to be locked.
- **Design.** Indoor sessions of 15 minutes, heart rate only, started by hand and never saved, with passive readings in between. The start screen has to say what Fitness will add. If zero Fitness effect is a must, use passive readings or the chest strap. Details are in [section 6](#6-recommended-design).
- **Test this first.** Which workout type adds least to Fitness. The measured case used `.mindAndBody`, which seems to earn a fixed brisk-walk credit. Yoga, cooldown and indoor walking have their own calorie models and may add less. So may a paused session.

Evidence starts in [section 2](#2-how-often-readings-come).

## 1. Locked before searching

Written December 29, 2026.

### Decision record

- **Claim and gap.** MirrXor compares webcam pulse with an Apple Watch while someone works at a MacBook. The companion has two modes. [Desk mode](https://github.com/qxlsz/mirrxor/blob/7948771/watch_reference/HealthReader.swift) reads what Health on the iPhone already holds. [Walk mode](https://github.com/qxlsz/mirrxor/blob/7948771/watch_reference/Watch/IndoorWalk.swift) runs a workout on the Watch, calls it indoor walking and ends after 15 minutes. Nobody here has checked how far apart readings are in either mode at a desk, what an hour of a session costs in battery, or what a discarded workout leaves in Fitness.
- **Closest rivals.** Passive readings with no session. Apple's own Mindfulness, ECG and Blood Oxygen apps as the trigger. A newer Watch that reads more often by itself. A Bluetooth chest strap, which [the wearables brief](wearables.md) already prefers as a pulse reference.
- **Value.** A pass gives one session design to build. A fail on battery or Fitness keeps MirrXor from promising all-day or "invisible" readings. An open answer names the device test that settles it.
- **Decisive evidence.** Apple's own text for what is allowed and stored, plus spacing measured on real Watches by people outside Apple.
- **Decision and bounds.** Documents and arithmetic only. No build, simulator, device, account, purchase or participant data, and no edit to production code. Nothing here can be a measurement of MirrXor.

### Terms

- **Spacing** is the time between the dates of two neighbouring readings. **Delay** is the time from a reading's date until our code holds it. They are reported apart.
- **Desk** means seated and typing, wrist mostly still, Watch screen mostly down.
- **Session** means an `HKWorkoutSession` run by our app. **Passive** means no app runs one.
- **Points** are percentage points of a full battery.
- **Fitness effects**: F1 saved workout, F2 Move energy, F3 Exercise minutes, F4 VO₂ max, F5 Training Load, F6 resting heart rate and heart rate variability.

### Questions

1. How far apart are heart-rate readings in a session, passively, during Mindfulness, and around ECG and AFib checks? Can an app start an SpO₂ measurement, and how often does the Watch take one by itself?
2. What does a session without GPS cost per hour on Series 8, 9, 10 and Ultra? Does discarding it leave F1 to F6 untouched?
3. With the iPhone locked in a pocket, what can still be read, and can the Watch keep sending through `WCSession` or its own `URLSession`?
4. Which design gives continuous heart rate for the least battery and the fewest Fitness effects?
5. Does anything in watchOS 26 or later, or in newer hardware, change answers 1 to 4?

### Claims handed to this sprint, and what settles each

| | Claim as given | Supported if | Refuted if |
|---|---|---|---|
| **C1** | Session readings are about 5 s apart | Two independent measurements have a typical spacing of 4 to 6 s | Two fall outside |
| **C2** | Passive readings are about 3 to 10 min apart and irregular | Two independent measurements in daily wear have a median of 3 to 10 min, and gaps at least twice the median are common (10% or more) | Two medians fall outside |
| **C3** | An app cannot start an SpO₂ measurement | Apple's pages show no such call and two developer reports agree | One documented call |
| **C4** | Passive SpO₂ is 15 to 60 min apart when still | An independent daytime median lies in that range | It lies outside |
| **C5** | A session without GPS is low-power | At most 5 points an hour on every listed model | More than 5 on any of them |
| **C6** | Discarding is clean | Apple text or two independent reports for every one of F1 to F6 | One Apple passage or two independent reports show an effect that stays |
| **C7** | Health on a locked iPhone cannot be read | Apple text says the store is closed to apps while locked | Apple text says an app can still read it |
| **C8** | The Watch can still send while the iPhone is locked | Apple text allows the call in that state, and one independent report covers 10 min or more | Apple text forbids it, or reports show it stops |

Anything else is **unresolved** and stays so in the verdict.

### Predictions

| | Prediction | Confidence |
|---|---|---:|
| P1 | Session spacing: median 5 s. Apple states no figure and promises none | 85% |
| P2 | Passive spacing on Series 8 to 11 and Ultra 1 to 3: median 5 min (4 to 7), with one gap in ten above 10 min. Apple says only that it varies | 70% |
| P3 | Series 12 and Ultra 4 take a background reading every 5 s, so C2 is wrong for them. Nothing documents how soon an app gets those readings | 75% |
| P4 | A Breathe session gives readings at most 10 s apart, but no other app can start one. A mindfulness `WKExtendedRuntimeSession` keeps our app awake and adds no readings | 60% |
| P5 | ECG lasts 30 s at about 512 Hz, needs a finger on the crown and cannot be started by our app. Rhythm checks record about one minute of pulse every 2 to 4 h, and about every 15 min with AFib History on | 65% |
| P6 | C3 holds | 97% |
| P7 | Apple gives no interval for passive SpO₂, and C4 ends refuted or unresolved | 60% |
| P8 | From Apple's published indoor workout hours: 10 points an hour on Series 8 and 9, 9 on Series 10, 5 to 8 on Ultra 1 and 2. On Series 8 and 9 that is 4 to 5 points above the all-day figure. C5 is refuted | 70% |
| P9 | No source compares `.mindAndBody` with `.other` on the same seated person | 80% |
| P10 | After a discard no workout exists (95%), heart-rate samples stay (85%), Move energy stays (75%) and Exercise minutes can be credited (55%). C6 is refuted | 75% |
| P11 | VO₂ max needs an outdoor walk, run or hike, so a seated session adds none | 97% |
| P12 | On a locked iPhone reads fail and writes are held until unlock. The store closes about 10 min after locking, not at once | 85% |
| P13 | `sendMessage` from a running session wakes the locked iPhone app. Apple promises no running time. One report of 10 min or more exists | 60% |
| P14 | The Watch may use `URLSession` during a session whatever the iPhone's lock state. WebSocket and Network framework sockets stay blocked | 90% |
| P15 | Background delivery on the Watch gives heart rate at most hourly. On the iPhone `.immediate` is accepted, yet nothing can be read while locked | 75% |
| P16 | Nothing public in watchOS 26 or 27 gives an app steady heart rate without a session | 75% |
| P17 | No Apple text bans a seated session outright. Apple ties the background mode to its purpose, so App Store approval stays open | 60% |
| P18 | Readings in a desk hour: about 720 in a session (600 to 900), about 12 passively (6 to 20), 0 to 4 for SpO₂ | 70% |
| P19 | Verdict: a bounded `.mindAndBody` session is usable with conditions, and "zero Fitness pollution" cannot be promised | 70% |

### Designs compared

| | Design |
|---|---|
| **S0** | Passive readings only |
| **S1** | Session as `.mindAndBody`, indoor, heart rate only, discarded |
| **S2** | The same as `.other` |
| **S3** | Session prepared but never started |
| **S4** | Short sessions with passive time between them |
| **S5** | `WKExtendedRuntimeSession` with no workout |

| Gate | Pass | Fail |
|---|---|---|
| **G1** Spacing | Two independent measurements typically at most 15 s apart, the companion's age limit for a live reading | Typically more than 15 s |
| **G2** Locked iPhone | Apple text covers a way to move each reading off the Watch within 15 s for 60 min | The sender or the reader is stopped with no permitted wake |
| **G3** Battery | At most 10 points an hour, so eight hours use at most 80 | More than 10 |
| **G4** Clean | F1 to F6 all untouched | Any one changes |
| **G5** Allowed | No Apple text bars it. Scored apart for the owner's own devices and for the App Store | Apple text bars it |
| **G6** Safe | High, low and irregular rhythm alerts keep working during the session | Apple text says one stops |

### Decision rule

1. A design is eligible if G1 and G3 pass, G5 passes for the owner's own devices, and G2 has not failed. An open G2 becomes a condition for the device test.
2. Among eligible designs take the lowest documented battery cost. If none is documented, take the fewest Fitness effects. If still tied, take the activity type whose Apple description fits someone sitting still.
3. "Zero Fitness pollution" may be written only if G4 passes. Otherwise the brief names what changes, and the app has to say so before it starts.
4. A failed G6 is shown to the user and limits the session length.
5. If no session design is eligible, recommend S0 and say that a live comparison at a desk is not supported.
6. If a newer Watch passes G1 and G2 passively, S0 wins on that Watch.

### Device test for a later sprint, limits fixed now

Not run here. One wearer, one Watch, same time of day, at least 90% charge, iPhone locked in a pocket. Three desk hours each for S0, S1 and S2 in random order on different days.

- **Spacing.** At least 95% of 15 s slots hold a reading and no gap exceeds 30 s.
- **Battery.** At most 10 points an hour. The extra over S0 is reported with its range.
- **Clean, compared with the S0 hours.** No workout, at most 1 Exercise minute and 5 kcal of Move energy more per hour, no new VO₂ max value and no change in Training Load.
- **Delivery.** The limits of [the transport brief](https://github.com/qxlsz/mirrxor/blob/ea338c3/docs/watch-stream-bonjour-wc.md): 95% of readings on the Mac within 10 s, no gap above 30 s, nothing touched after the start.

### Evidence grades

- **A**: Apple documentation, technote, SDK header, support page, security guide, white paper or a post signed by Apple staff, read live.
- **B**: a measurement or reproducible report from a real Watch by someone outside Apple, in English or Chinese, naming the Watch or watchOS version and the method. Open source code counts for what an app does, not for how often readings come.
- **C**: anything without that detail. A lead only.
- **Live** means the page was opened in this sprint and the quoted words were seen in it. Search summaries and memory are leads.
- Two pages that repeat one source count once. If sources conflict, both are reported and the less favourable one counts.

### Search plan and stop rule

- **Apple.** `HKWorkoutSession`, `HKLiveWorkoutBuilder`, `HKLiveWorkoutDataSource`, `discardWorkout`, activity rings, `HKObserverQuery`, `HKAnchoredObjectQuery`, `enableBackgroundDelivery`, `errorDatabaseInaccessible`, `NSFileProtectionComplete`, the security guide, `WKExtendedRuntimeSession`, `WCSession`, `URLSession` on watchOS, App Review Guidelines, support pages on heart rate, blood oxygen, VO₂ max and battery, and release notes for watchOS 10, 11, 26 and later.
- **English.** Papers that report sampling intervals, GitHub projects and issues, Stack Overflow and developer measurements.
- **Chinese.** Papers, CSDN, Juejin, Zhihu, SegmentFault, V2EX and GitHub, combining 苹果手表, 心率采样间隔, 血氧, 后台, 体能训练, 丢弃, 耗电, 活动圆环 and 锁屏 with the API names.
- A topic closes with Apple text plus one English and one Chinese look, or after four different searches per language bring nothing new. Then the brief says "not found", never "does not exist".

**Prior exposure.** These predictions are not blind. Read beforehand: [the wearables brief](wearables.md), which already says that Series 12 advertises five-second background readings and that Apple promises no callback period, the companion's code and README at `7948771`, which already say that Health can keep heart-rate and energy samples after a discard, and three sister plans (`ea338c3`, `70e91d4`, `f385416`). Other branches hold briefs on sparse Watch data. They were not opened before this commit. The rest comes from the author's general knowledge of these frameworks.

## 2. How often readings come

Page numbers refer to Apple's [heart rate paper of November 2024](https://www.apple.com/health/pdf/Heart_Rate_Calorimetry_Activity_on_Apple_Watch_November_2024.pdf) unless another source is named.

### Heart rate

| Situation | Apple | Independent |
|---|---|---|
| Session | The best reading of each 5 s window (p. 9). [All workout sessions](https://developer.apple.com/documentation/healthkit/hkworkoutsession) give "high-frequency heart rate samples" | About 5 s on a [Series 11](https://www.macworld.com/article/3264004/how-accurately-does-the-apple-watch-measure-your-heart-rate-we-put-it-to-the-test.html), a [Series 7](https://doi.org/10.7759/cureus.80232) and a [Series 3](https://doi.org/10.2196/45355). An older [overnight study](https://doi.org/10.1093/sleep/zsz180) on Series 2 and 3 reports 8 to 10 s |
| Passive, Series 6 to 11, Ultra 1 to 3 | One try per 5 min window, only "when the user is still" (p. 10). Series 12 is sold as [60 times more frequent than Series 11](https://www.apple.com/apple-watch-series-12/), which gives the same 5 min. Ultra 3 is my inference | Series 11, one night: [83 readings in 6.5 h](https://www.macworld.com/article/3264004/how-accurately-does-the-apple-watch-measure-your-heart-rate-we-put-it-to-the-test.html), 4 min 39 s apart on average, from 40 s to 16 min. Series 3, one person for 24 h: [144 of 535 seated minutes](https://doi.org/10.2196/10828) had a reading, one per 3.7 min |
| Passive, Series 12, Ultra 4 | ["As often as every five seconds"](https://support.apple.com/en-us/120277), also in motion. HealthKit gets a value [only every 30 s](https://www.apple.com/health/pdf/Heart_Rate_Accuracy_Study_2026.pdf) (p. 4 of the 2026 study) | The Series 11 reviewer also confirmed 5 s on a Series 12. One [forum user](https://developer.apple.com/forums/thread/849181) reports about 5 s in the Health app, but names no Watch and is discussing AirPods |

- **Nobody measured while typing.** Apple withholds readings when motion spoils the signal and calls finger and wrist movement "challenging" (p. 7). Its sedentary test, where people kept still, had a value 99% of the time (p. 10).
- **Session readings are also closer.** In Apple's tests 98% were within 5 bpm of a chest strap when sedentary, against 89% of passive readings (pp. 10 and 11).
- **[Low Power Mode](https://support.apple.com/en-us/108320)** turns background heart rate and blood oxygen off. In a Series 11 workout it gave 5 s bursts with [pauses of several minutes](https://www.macworld.com/article/3264004/how-accurately-does-the-apple-watch-measure-your-heart-rate-we-put-it-to-the-test.html).

### Mindfulness, ECG and rhythm checks

- **Breathe** records beat timing and gives one heart rate a minute. **Reflect** and Fitness+ meditations use the 5 s method (p. 12). I found no call that lets another app start them.
- **ECG** takes [30 s with a finger on the Digital Crown](https://support.apple.com/en-us/120278). HealthKit gives [read-only access](https://developer.apple.com/documentation/healthkit/hkelectrocardiogram).
- **Rhythm checks** record beat timing while the wearer is still: every 4 h by default, every 2 h with irregular rhythm notifications on, every 15 min with AFib History (p. 13). Series 12 and Ultra 4 measure heart rate variability [as often as every 5 min](https://www.apple.com/newsroom/2026/09/apple-advances-health-and-fitness-capabilities-using-apple-intelligence/).

### Blood oxygen

- HealthKit has a [sample type](https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/oxygensaturation) to read and write, and no call that starts a measurement. Two apps that display blood oxygen say they [do not measure it](https://apps.apple.com/us/app/spo2er/id6755498703) and [only read what Health holds](https://apps.apple.com/us/app/id6756411122).
- Apple's support page gives no interval. Passive readings come ["occasionally"](https://support.apple.com/en-us/120358), usually while the wearer is still. A paper on 33,080 wearers, written mostly by Apple employees, says the Watch tries ["at roughly 30-min cadence"](https://doi.org/10.1038/s41746-023-00851-6). I found no independent daytime measurement.
- On US Watches with part numbers ending in LW/A or LS/A the value is [calculated on the iPhone](https://support.apple.com/en-us/120358), so a Watch app cannot count on having it.

### What changed since watchOS 10

None of the 25 [release notes](https://developer.apple.com/documentation/watchos-release-notes) from watchOS 10 to the 27.4 beta announces a new sampling rate or delivery rule. [HealthKit's list of changes](https://developer.apple.com/documentation/updates/healthkit) has no new call for steady heart rate without a workout. The jump to 5 s came with the Series 12 and Ultra 4 sensors. Two points about watchOS 27 matter here.

- **Chest straps.** The [watchOS 27 notes](https://developer.apple.com/documentation/watchos-release-notes/watchos-27-release-notes) say that while a third-party heart rate monitor is active, the Watch "pauses background heart rate measurements and heart rate notifications". The line sits under resolved issues without the word "fixed", so it may describe the old fault. Until that is clear, connect the Polar strap to the Mac or iPhone and never to the Watch.
- **Missing readings.** One [Series 10 owner](https://developer.apple.com/forums/thread/849181) gets a single reading at the start of an "Other" workout and then none, on 27.0.1 and still on 27.2. A Series 12 owner in the same thread sees gaps of 1 to 2 min in a third-party workout app. Apple has not replied there.

## 3. What a session costs in battery

| Watch | Test | Points an hour |
|---|---|---:|
| Series 5, the model pictured in the paper | [Three 70-min strength workouts](https://doi.org/10.3390/s23104602) in Apple's Workout app, no GPS | 9.4 |
| The same Watch | Three more in the authors' app, made heavier on purpose | 8.6 |
| Series 11 | [71-min walk](https://www.tomsguide.com/wellness/smartwatches/i-tested-the-apple-watch-series-11-battery-life-and-im-shocked-by-the-results) with GPS | 9.3 |
| Series 11 | Outdoor run with GPS, from Apple's ["25 percent more than the previous model"](https://www.apple.com/newsroom/2026/09/introducing-apple-watch-series-12-with-the-all-new-health-sensing-system/) | 12.5 |
| Series 12 | Outdoor run with GPS, [Apple's 10 h](https://www.apple.com/watch/battery/) | 10.0 |
| Ultra 4 | Outdoor run with GPS, [Apple's 18 h](https://www.apple.com/watch/battery/) | 5.6 |
| Series 10 | GPS workout, [Apple's 7 h, about 8 h measured](https://www.dcrainmaker.com/2024/09/apple-watch-ultra-2-vs-apple-watch-series-10-detailed-differences.html) | 14.3 and 12.5 |
| Ultra 2 | GPS workout, [Apple's 12 h, 14 h measured](https://www.dcrainmaker.com/2024/09/apple-watch-ultra-2-vs-apple-watch-series-10-detailed-differences.html) | 8.3 and 7.1 |
| Series 11, no session | [One evening of wear](https://www.macworld.com/article/3248174/apple-watch-series-12-true-impact-new-sensors-on-battery-life.html) | 3.3 |
| Series 12, no session | The same evening, not paired to an iPhone | 2.4 |

- Only two Watches have both kinds of figure. There a session costs at least 2.8 times as much as passive wear on Series 11 and about 4 times on Series 12. Those sessions used GPS.
- Eight hours at 8.6 to 9.4 points would take 69 to 75% of a battery.
- During a workout the main chip stays awake, while all-day tracking runs on a low-power coprocessor (p. 16).
- Apple's battery page now covers outdoor runs on three current models only. The indoor hours I predicted from memory could not be confirmed.
- I found no comparison of `.mindAndBody` with `.other`.

## 4. What an unsaved session leaves in Fitness

| Effect | After ending without saving | Source |
|---|---|---|
| F1 Saved workout | None | [`discardWorkout()`](https://developer.apple.com/documentation/healthkit/hkworkoutbuilder/discardworkout%28%29) "stops the collection of data and discards the current results without saving the workout" |
| F2 Move energy | **Added, and stays** | The Watch ["automatically saves active energy-burned samples"](https://developer.apple.com/documentation/healthkit/running-workout-sessions) while a session runs. For some types the rate is "never lower than the brisk walk burn rate" |
| F3 Exercise minutes | **Added, and stay** | Sessions ["also contribute to the exercise time"](https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/appleexercisetime) |
| F4 VO₂ max | Untouched | It needs an [outdoor walk, run or hike](https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/vo2max). [Indoor workouts do not count](https://support.apple.com/en-us/108790) |
| F5 Training Load | Untouched, by inference | It compares [your workouts](https://support.apple.com/guide/watch/track-your-training-load-apde4c07a6cf/watchos), and none is saved |
| F6 Resting heart rate, variability | Unknown | Resting heart rate comes from passive readings in quiet periods (p. 13). No source says what a session does to it |

**The measured case, reported in Chinese.** An audio recorder kept itself awake with an indoor `.mindAndBody` session. The [version in question](https://github.com/Miri-Labs/MoMo-Agent/blob/d56724a0178d2a88bdeb3a8ced13b5bdf9068792/Apps/WatchApp/Platform/WatchContinuitySession.swift) has no workout builder, so nothing was saved and there was nothing to discard. A user with a Series 12 on watchOS 27.2.1 [recorded for about 4 h](https://github.com/Miri-Labs/MoMo-Agent/issues/343), screen off, with no exercise in that time. Health showed no workout for it. Fitness showed a block of 204 Exercise minutes and about 750 kcal. Twelve quarter hours in a row had 15 of 15 minutes and about 54 kcal each.

I measured those values from the bars in the posted screenshot. As a check, all bars of that day, including a real workout in the evening, add up to 298 of the 299 minutes displayed. The block runs from about 12:45 to 16:30, while the user wrote 12:00 to 16:00. The project then [removed the workout session](https://github.com/Miri-Labs/MoMo-Agent/commit/10ca4192a892df093fb190e43c17d66b282ca80d).

- **Leaving out the builder does not help.** The session alone was enough.
- **Others agree.** Apple recommends a different session type for gentle exercise because that keeps it ["from impacting the user's Move and Exercise rings"](https://developer.apple.com/documentation/watchkit/using-extended-runtime-sessions). The maker of [HeartCast](https://apps.apple.com/us/app/heartcast-heart-rate-monitor/id1499771124) tells a user who had saving switched off that rings fill "regardless of whether you save the workout data".
- **One Apple page points the other way.** [`HKWorkout`](https://developer.apple.com/documentation/healthkit/hkworkout) says that to affect the rings "you must associate one or more active energy burned samples with the workout", and that Exercise counts time spent "actually exerting themselves". The measured case fits neither sentence. The [Health Data Server](https://apps.apple.com/us/app/health-data-server/id1496042074) listing also says rings change only if calories are enabled. By the locked rule the less favourable report counts.
- **The workout type may matter.** Types without a calorie model of their own earn "at least the credit equivalent of a brisk walk while moving" (p. 19). Mind & Body is missing from Apple's table of modelled types, and the flat 54 kcal looks like that credit. Yoga, cooldown, tai chi and indoor walking are in the table (p. 20). One [forum user](https://developer.apple.com/forums/thread/849181) got roughly half the active calories by recording the same session as Indoor Walk instead of Other. That a modelled type adds less for someone sitting is my inference. I found no test of it.
- **An app cannot clean up.** It may delete [only what it saved itself](https://developer.apple.com/documentation/healthkit/hkhealthstore/delete%28_:withcompletion:%29-17hzm), and the Watch saves these samples.

## 5. iPhone locked in a pocket

On the Watch, a session gives our app each reading as it is stored. HealthKit calls the `HKLiveWorkoutBuilder` delegate ["whenever the builder receives a new sample"](https://developer.apple.com/documentation/healthkit/running-workout-sessions), also in the background. The open question is how the reading leaves the Watch.

**One premise needs correcting.** Health data is not stored as `NSFileProtectionComplete`. Apple's [security guide of August 2026](https://help.apple.com/pdf/security/en_US/apple-platform-security-guide.pdf) (p. 109) lists it as "Protected Unless Open", with access "relinquished 10 minutes after the device locks". After that a query fails with [`errorDatabaseInaccessible`](https://developer.apple.com/documentation/healthkit/hkerror/errordatabaseinaccessible). Saving still works and is merged at the next unlock.

**There is one exception.** Since iOS 26, Health data stays readable on a locked phone while an iPhone app runs its own `HKWorkoutSession`, once the user [has allowed it](https://developer.apple.com/videos/play/wwdc2025/322/). [One project](https://github.com/cagnulein/qdomyos-zwift/pull/6315) kept getting AirPods readings that way through a 165 s lock. That is shorter than 10 minutes, so it does not prove the exception. Apple does not say whether a workout mirrored from the Watch counts.

| Route during a Watch session | Apple | Independent | Live on a locked phone? |
|---|---|---|---|
| `sendMessage` to the iPhone app | It ["wakes up the corresponding iOS app in the background"](https://developer.apple.com/documentation/watchconnectivity/wcsession/sendmessage%28_:replyhandler:errorhandler:%29). Only a [restarted phone](https://developer.apple.com/documentation/watchconnectivity/wcsession/iosdeviceneedsunlockafterrebootforreachability) must be unlocked once | The [overnight study](https://doi.org/10.1093/sleep/zsz180) sent data in real time from a workout session on Series 2 and 3. Its [public code](https://github.com/ojwalch/sleep_accel/tree/013c6727219d2016f39e3181c41d0c205db03809) uses `sendMessage`, for motion data. It does not say whether the phone was locked | Allowed, unproven |
| Watch sends HTTPS itself with `URLSession` | [Open to every app](https://developer.apple.com/documentation/technotes/tn3135-low-level-networking-on-watchos). WebSocket and Network framework are blocked. The app ["continues to run"](https://developer.apple.com/documentation/healthkit/running-workout-sessions) for the whole session | A [hospital study](https://doi.org/10.3390/s20247313) uploaded batches of motion data from a session app on Series 3. It does not mention a phone | Allowed, unproven |
| Workout mirrored to the iPhone | If the iPhone app is suspended, ["there might be several minutes between delegate calls"](https://developer.apple.com/documentation/healthkit/hkworkoutsessiondelegate/workoutsession%28_:didreceivedatafromremoteworkoutsession:%29) | None found | No, not alone |
| `transferUserInfo` | [Queued](https://developer.apple.com/documentation/watchconnectivity/wcsession/transferuserinfo%28_:%29), also while the app is suspended | None needed | Only to fill gaps |

Apple names no delay for the first two routes. Its general page also says ordinary web requests last ["only" while the app is in the foreground](https://developer.apple.com/documentation/watchos-apps/making-default-and-ephemeral-requests), which fits badly with the workout page. Both routes need the device test.

Without a session nothing is live:

- On the Watch, [background delivery](https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery%28for:frequency:withcompletion:%29) is hourly at most for most types, and heart rate is not among the exceptions. All such wake-ups share four slots an hour, and only if our complication is on the active face. An [`HKObserverQuery`](https://developer.apple.com/documentation/healthkit/executing-observer-queries) reports only that something changed. An [`HKAnchoredObjectQuery`](https://developer.apple.com/documentation/healthkit/hkanchoredobjectquery) then fetches it.
- On the iPhone, readings come after a sync from the Watch. I found no Apple figure for that delay.
- An extended runtime session may not help. A Chinese developer [tested the alarm kind](https://zhaoxin.pro/technology/watchOS.html), which runs in the background. `sendMessage` failed there even with the iPhone app open. The post names no watchOS version. Mindfulness sessions stay in front and were not tested.

For a buffer file on the iPhone, use ["complete unless open"](https://developer.apple.com/documentation/uikit/encrypting-your-app-s-files). A file marked "complete" cannot be read or written while the phone is locked.

## 6. Recommended design

| Gate | Passive (S0) | `.mindAndBody` (S1) | `.other` (S2) | Prepared only (S3) | Short sessions (S4) | Extended runtime (S5) |
|---|---|---|---|---|---|---|
| G1 Spacing | Fail | Pass, judged by other workout types | Fail by the conflict rule: 5 s on a Series 3, one reading on a Series 10 | Fail, [no workout data yet](https://developer.apple.com/documentation/healthkit/hkworkoutsessionstate/prepared) | Pass inside a session, not over the hour | Fail, no faster readings documented |
| G2 Locked iPhone | Fail | Open | Open | Not scored | Open | Open |
| G3 Battery | Pass | Pass on Series 12, Ultra 2 and 4. Open elsewhere | Same as S1 | Not scored | Pass over the hour. Same as S1 inside a session | Open |
| G4 Clean | Pass | Fail, F2 and F3 | Fail, F2 and F3 | Open | Fail, in proportion | Pass, per Apple |
| G5 Own devices, then App Store | Pass, pass | Pass, open | Pass, open | Pass, open | Pass, open | Pass, open |
| G6 Alerts | Pass | Open | Open | Open | Open | Open |

**What the locked rule gives.** On Series 12, Ultra 2 and Ultra 4 even the GPS figure stays within 10 points an hour. There it picks S1, on condition that G2 passes the device test. On other models no session qualifies, because their battery gate is open. The rule then says passive readings only, with no live comparison.

**Where I go beyond it.** The lock does not say whether spacing and battery count per session or per hour, so S4 cannot be scored cleanly. I still recommend short sessions on every model. Fifteen minutes cost under 4 points even at the worst GPS figure above, and the false credit shrinks with the time they run.

**S1 over S2 is a thin call.** I found no `.mindAndBody` test that names its Watch, and the watchOS 27 fault may hit both types.

### The session

1. **Start by hand**, on the Watch or from the iPhone app with [`startWatchApp`](https://developer.apple.com/documentation/healthkit/hkhealthstore/startwatchapp%28with:completion:%29).
2. **Settings:** `.indoor`. Use `.mindAndBody` for a prototype and settle the type by the test below. Leave the companion's `.walking` mode as it is until then, because `.walking` may add less credit.
3. **Heart rate only.** Switch the other types off in the data source. This saves callbacks. It does not protect the rings.
4. **Keep each reading's own date interval.** Never use the arrival time.
5. **Send** by message, or by HTTPS from the Watch when that fails. Queue what was missed with `transferUserInfo`.
6. **End without saving:** `discardWorkout()` and never `finishWorkout()`. Apple's guide asks for automatic saving or ["a clear option to explicitly save or discard workout data"](https://developer.apple.com/documentation/healthkit/running-workout-sessions). Offering only Discard departs from that. Saving would record a workout that never happened, and [guideline 5.1.3](https://developer.apple.com/app-store/review/guidelines/) forbids writing false data to HealthKit.
7. **Length:** 15 min by default, the window the companion already has. Allow up to 60 min only on Series 12, Ultra 2 and Ultra 4. Going by the measured case, 15 min add 15 Exercise minutes and 54 kcal. That length also fits the [sync Shortcut](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/README.md), which sends at most 200 samples per type. Fifteen minutes make about 180.
8. **Show a gap after 30 s**, and stop after about 5 min without a reading. The Watch withholds readings during motion, so a short gap is normal. Refuse to start in Low Power Mode.
9. **Say this before the start:** "This runs as a workout. Fitness will add Exercise minutes and Move calories, and this app cannot remove them. It ends any workout you have running." The Watch [runs one at a time](https://developer.apple.com/documentation/healthkit/hkworkoutsession).
10. **In between, use passive readings** once the phone is unlocked, for example through that Shortcut. On Series 12 and Ultra 4 that is one every 30 s with no Fitness effect, which suits comparison after a session.
11. **Blood oxygen:** show the last value with its time. Never call it a stream.

### Still open

**App Store: more likely no than yes.** I found no Apple text that bans a seated heart-rate session. [Review guidelines](https://developer.apple.com/app-store/review/guidelines/) 2.5.1 and 2.5.4 want frameworks and background modes used for their intended purpose. An Apple engineer told the maker of a safety app that a workout session only to stay awake is ["not a valid use case"](https://developer.apple.com/forums/thread/778920) under 2.5.1. Ours measures heart rate, which is closer to the purpose. Still, Apple's WatchKit article sends [silent meditation](https://developer.apple.com/documentation/watchkit/using-extended-runtime-sessions) to an extended runtime session and not to a workout. Ask App Review before building for the store.

**Alerts.** Apple does not say whether high, low and irregular rhythm alerts keep working during our own session. They depend on the background methods (p. 13), and the watchOS 27 note above describes another session pausing them. The app should not suggest that they work.

**Arms to add to the locked device test.** They came up during the search, so they are exploratory and cannot be recommended yet.

- **Workout type.** S1 and S2 are already in the test. Add `.yoga`, `.cooldown` and indoor `.walking`, and keep the type that adds least.
- **Paused session.** Start S1, wait for the first reading, then pause. [One developer](https://developer.apple.com/forums/thread/851205) reports readings about every 5 s "for hours", with some gaps, and asks Apple what happens to the rings. Nobody has answered, and the post names no Watch.
- **Series 12 and Ultra 4 without a workout.** Keep the Watch app awake with an extended runtime session and read the 30 s values that HealthKit stores anyway. Apple limits these sessions to an hour or less and to named purposes. The values are too slow for the 15 s live limit, but they should leave the rings alone.

## 7. How the plan held up

| Claim | Result |
|---|---|
| **C1** Session about 5 s | **Supported.** About 5 s on Series 3, 7 and 11. The older sleep study gives 8 to 10 s |
| **C2** Passive 3 to 10 min, irregular | **Unresolved** by the locked test, which asked for medians. On older Watches the averages of 3.7 and 4.7 min and Apple's 5 min window fit the claim. On Series 12 and Ultra 4 Apple's own figures contradict it |
| **C3** No SpO₂ on demand | **Supported** |
| **C4** Passive SpO₂ 15 to 60 min | **Unresolved.** About 30 min fits, but it counts attempts and comes from Apple staff |
| **C5** Low-power | **Unresolved** on the listed models. Every session figure in section 3 is above 5 points |
| **C6** Discarding is clean | **Refuted** for Move and Exercise, by Apple's text on sessions and the measured case. One Apple page points the other way |
| **C7** Locked Health cannot be read | **Refuted as worded.** Apps can still read for 10 min after locking, and longer during an iPhone workout session. Otherwise it holds |
| **C8** Watch can still send | **Unresolved.** Apple allows both routes. No report names a locked phone |

- **Right:** P3, P5, P6, P7, P9, P10, P11, P12, P14, P16, P17, P18, P19. For P5 I did not confirm the 512 Hz. P18 holds for older Watches only.
- **Partly right:** P1 and P2, because the spacing was right but Apple does publish it. P15, because nothing I read confirms immediate delivery of heart rate on the iPhone.
- **Wrong:** P4, since Breathe gives one reading a minute.
- **Open:** P8. Also the last part of P13, since the overnight report does not say whether the phone was locked.

No locked line was changed. An AI reviewer that had not seen my reasoning checked the draft against the saved sources and found twelve problems. The largest were a wrong account of the measured case, the missing `HKWorkout` passage and several verdicts that went further than the lock allows. I confirmed the points it raised and corrected them here. No human has checked this brief yet.

## 8. Limits

- The ring numbers rest on one person, one recording, one workout type and one Series 12. Older Watches may credit less.
- No battery test here is a seated session, and the rows come from different Watches and conditions.
- The two transport studies used Series 2 and 3, long before watchOS 10.
- Chinese searches brought the ring report and one message test. Chinese battery posts on SMZDM and Zhihu were found but would not load.
- Four Apple forum threads opened, through a page-reading helper that returned quotes. Five more were refused for too many requests ([780220](https://developer.apple.com/forums/thread/780220), [810690](https://developer.apple.com/forums/thread/810690), [853054](https://developer.apple.com/forums/thread/853054), [770968](https://developer.apple.com/forums/thread/770968), [844497](https://developer.apple.com/forums/thread/844497)). In a search excerpt a developer says Apple confirmed that a session cannot be kept out of the rings. I did not count that. Someone should read them by hand.
- Papers were read as full text from PubMed Central.
- Older versions of Apple's battery page could not be reached.

## 9. Independent sources

Grades follow section 1. B names the Watch or software and the method. C does not, and counts only as a lead.

| Source | Watch | What was done | Grade |
|---|---|---|---|
| [Macworld, Nov 2026](https://www.macworld.com/article/3264004/how-accurately-does-the-apple-watch-measure-your-heart-rate-we-put-it-to-the-test.html), from the German Macwelt | Series 11 | Exported one night and one workout | B |
| [Macworld, Oct 2026](https://www.macworld.com/article/3248174/apple-watch-series-12-true-impact-new-sensors-on-battery-life.html) | Series 11, 12 | One day of battery telemetry | B |
| [Cureus 2025](https://doi.org/10.7759/cureus.80232) | Series 7 | Readings in indoor walking mode | B |
| [JMIR Formative Research 2023](https://doi.org/10.2196/45355) | Series 3 | "Other" workout during hospital visits | B |
| [Walch 2019](https://doi.org/10.1093/sleep/zsz180) | Series 2, 3 | Overnight workout session, sent in real time | B |
| [Nelson and Allen 2019](https://doi.org/10.2196/10828) | Series 3 | One person against ECG for 24 h | B |
| [LEAN, Sensors 2023](https://doi.org/10.3390/s23104602) | Series 5 pictured | Battery drop over six 70-min sessions | B |
| [Tom's Guide, Sept 2025](https://www.tomsguide.com/wellness/smartwatches/i-tested-the-apple-watch-series-11-battery-life-and-im-shocked-by-the-results) | Series 11 | One 48 h battery diary | B |
| [DC Rainmaker, Sept 2024](https://www.dcrainmaker.com/2024/09/apple-watch-ultra-2-vs-apple-watch-series-10-detailed-differences.html) | Series 10, Ultra 2 | Own GPS workouts against Apple's figures | B |
| [Auepanwiriyakul 2020](https://doi.org/10.3390/s20247313) | Series 3 | Session app uploading batches by HTTPS | B |
| [MoMo issue 343, Dec 2026](https://github.com/Miri-Labs/MoMo-Agent/issues/343), Chinese | Series 12, watchOS 27.2.1 | Rings after a 4 h session that saved nothing | B |
| [QZ pull request 6315, Dec 2026](https://github.com/cagnulein/qdomyos-zwift/pull/6315) | iPhone with AirPods Pro 3 | Heart rate through a 165 s lock | B |
| [Forum 849181, Oct 2026](https://developer.apple.com/forums/thread/849181) | Series 10, 12, watchOS 27 | Missing readings in workouts | B |
| [Forum 851205, Oct 2026](https://developer.apple.com/forums/thread/851205) | Not named | Paused `.mindAndBody` session | C |
| [Zhao Xin's blog, Aug 2026](https://zhaoxin.pro/technology/watchOS.html), Chinese | Not named | `sendMessage` from the background | C |
| [HeartCast](https://apps.apple.com/us/app/heartcast-heart-rate-monitor/id1499771124), [Health Data Server](https://apps.apple.com/us/app/health-data-server/id1496042074) | Not named | Makers' statements on rings | C |
