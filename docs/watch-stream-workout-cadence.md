# How often an Apple Watch gives heart rate and SpO₂ at a desk

**Status at this commit: questions, predictions and pass/fail limits only.** No web page had been opened or searched for this brief. Findings go in a later commit. Any change to a locked line will be listed as a deviation.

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
