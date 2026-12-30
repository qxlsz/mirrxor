# Watch-to-Mac clock offsets and how far apart two readings may be

**Verdict: pairing by wall clock is good enough for a steady pulse, once both clocks are shown to agree within 5 s. While the pulse is
still falling after effort, no clock is good enough.** Checked December 29, 2026 from documents, papers, source code and two small
calculations. No clock, phone, Watch, ring or person was measured.

- **The Watch is the larger doubt, not the clock.** The one direct measurement I found puts Apple Watch heart rate 0–12 s behind an ECG,
  8.4 s on average. For three quarters of ordinary phones, a good clock exchange removes only 3–6% of the timing error.
- **An unchecked clock is still dangerous.** One phone check in ten was over 20 s off. With an error that large, 8–12% of the labels our
  steadiness rule gives after effort are wrong in simulation. The exchange is insurance against a bad clock, not extra precision.
- **Our Shortcut never sends the phone's own time**, so nothing in it shows whether the clocks agree. One extra request would.

The [plan](#plan-locked-before-searching-or-computing) was pushed as `34c595c` before the first search, and its
[amendment](#amendment-1-locked-after-reading-sources-and-before-any-calculation) as `8b6834d` before the first calculation. Three of the
21 predictions were wrong. [All scores](#predictions-scored) are listed.

## The rule

| What is known about the clocks | Steady pulse | Changing pulse |
|---|---|---|
| Exchange during the session, good to 0.3 s | Pair | Pair below 0.16 BPM/s for a 1 BPM limit, 0.31 for 2 BPM |
| Shown to agree within 5 s | Pair | Pair below 0.09 BPM/s for 1 BPM, 0.17 for 2 BPM |
| Nothing shown | No 20 s pairs. Compare means of a whole steady session at most. A clock 20.8 s off moves those by 1 BPM at 0.05 BPM/s | No |

**Steady** means two things. The Watch ran a workout, so it saved a reading about every 5 s. And those readings pass
[`conservative_bracket_gate`](https://github.com/qxlsz/mirrxor/blob/2d04dd0/experiments/support/steady_gate.py) from 25 s before the camera
window to 35 s after it.

**A live exchange is required** when the slope lies between the first two rows, when agreement within 5 s cannot be shown, when someone
wants to measure the Watch's lag, or when a time goes into calibration, where the repository asks for 100 ms.

**No clock helps** above the first row. After effort that means roughly the first one to three minutes.

This follows the decision rules fixed in the plan. By rule 4 an unchecked wall clock is out, by rule 6 neither LAN nor relay is preferred for accuracy, and rule 5
waits for a better lag measurement.

### What to change

1. **Shortcut.** The [signed Shortcut on main](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/scripts/build-shortcut.py) sends start,
   end, value, unit and source, to the millisecond and with an offset. Before the upload, let it note `Current Date`, fetch the server's
   time, note `Current Date` again and send all three. Any HTTPS reply has that time in its [`Date` header](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.6.1),
   in whole seconds, which is enough here. Let the page do the same. Each side is then known to half its round trip. If the
   two phone times lie over 5 s apart, for example because iOS asked for permission, treat the clock as not shown. Shortcuts has these
   actions. Nothing was run.
2. **Relay.** Compare each side with the `now` that the
   [relay](https://github.com/qxlsz/mirrxor/blob/8003662/webapp/PAIRING.md) already returns with every successful reply. The phone adds its result to the
   encrypted message. Do not send an echo through the relay.
3. **LAN.** Send two messages each way, not two and one. Drop the first, which wakes the radio, and keep the fastest. Store the result
   against clocks that run through sleep and ignore corrections, `CLOCK_MONOTONIC_RAW` on the Mac and `ContinuousClock` on the Watch.
4. **Window.** Aim the middle of the camera window 6 s before the reading's date. The
   [web page](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/public/correlation.js#L153) centres it on the date, which is 8.4 s too
   late if today's Watches lag like the measured one. The Mac app's live rule lands within 1.6 s of that average.
5. **Steadiness rule.** It asks for a clock known to 1 s. For steady labels 5 s will do. Keep 100 ms for calibration.
6. **Dates.** Keep the UTC offset and the end date, and export a workout within weeks. [Why](#dates-time-zones-and-daylight-saving).

These are proposals. No code was changed.

## 1. How far apart are the clocks?

| State | Likely | Worst found |
|---|---|---|
| Online, automatic time | **Watch** within [0.05 s of UTC](https://www.apple.com/newsroom/2015/03/09Apple-Watch-Available-in-Nine-Countries-on-April-24/), "depends on regular syncing with iPhone". **iPhone** 8 [about 0.001 s](https://patents.google.com/patent/US11722834B2/en) off on Wi-Fi, one sentence in a patent. **Mac** no figure. **Ordinary phones** [0.72 s](https://arxiv.org/abs/1904.09755) in the median | Same phones: 1.59 s at the 75th and 20.8 s at the 90th percentile. [8% of Internet clients](https://www.potaroo.net/ispcol/2018-11/time.pdf) over a minute |
| 8 h asleep or offline | 0.6 s at 20 ppm | 2.9 s at 100 ppm, then up to 1.5 s of correction within five minutes |
| A week offline | 12 s | 60 s |
| Mac just started | – | The log clock was [set back 5.8 s](https://eclecticlight.co/2026/01/29/how-does-an-apple-silicon-mac-tell-the-time/) ten seconds after a cold start, before any network time. One Mac |
| Set by hand | No bound | 1.7% of clients over an hour off. [8.7% of certificate warnings](https://acmccs.github.io/papers/p1407-acerA.pdf) on Macs came from a wrong clock |

The rows for 8 h and a week are arithmetic, from the [20 ppm of a common crystal](https://doi.org/10.3389/fcomp.2026.1873283) and the −50 to
+100 ppm [seen on a university network](https://www.scitepress.org/Papers/2014/50485/50485.pdf).

- **Where the time comes from.** Apple devices ask [`time.apple.com`, `time-ios.apple.com` or `time-macos.apple.com`](https://support.apple.com/en-us/101555). One
  company saw those answers [spread by about 100 ms](https://fsmlabs.com/apple-watch-time-technology/) over the Internet. A Mac's log
  [rated an NTP answer](https://eclecticlight.co/2025/05/21/system-time-clocks-and-their-syncing-in-macos/) at ±0.01 s and a second Apple source at ±35 s.
- **Cellular time does not explain good phone clocks.** The [NITZ standard](https://www.etsi.org/deliver/etsi_ts/122000_122099/122042/18.00.01_60/ts_122042v180001p.pdf)
  sends whole seconds and expects accuracy "in the order of minutes". An iPhone on iOS 9.3.2
  [ignored new NITZ messages](https://doi.org/10.1145/2994459.2994465) for some time after its clock was set. The manual page of `timed` says it merges NTP
  and other inputs and works out an uncertainty. It gives no accuracy.
- **Sleep by itself does not make the clock jump.** On Apple silicon the
  [kernel](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/kern/clock.c) moves the wall clock on by a counter that runs through
  sleep, scaled by the last network correction. A later correction through `adjtime` runs at
  [0.5 ms per second, or 5 ms per second](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_ntptime.c) if the clock is
  over 1 s off. Whether `timed` does that or sets the clock at once is not documented.
- **`CACurrentMediaTime` stops in sleep.** It is
  [`mach_absolute_time`](https://developer.apple.com/documentation/quartzcore/cacurrentmediatime()) in seconds, which
  [does not count sleep](https://developer.apple.com/documentation/driverkit/mach_absolute_time).
  [`mach_continuous_time`](https://developer.apple.com/documentation/driverkit/mach_continuous_time) does. An offset kept on the first is wrong
  by the whole sleep. One kept on the wall clock moves with every correction.
- **A step can be noticed.** Log the wall clock together with `CLOCK_MONOTONIC_RAW`, and listen for
  [`NSSystemClockDidChange`](https://developer.apple.com/documentation/foundation/nsnotification/name-swift.struct/nssystemclockdidchange). The
  web page already refuses a session in which its two clocks part by over 1 s.
- **Setting the Watch face ahead does no harm.** Alarms and other times [still match the actual time](https://support.apple.com/en-us/105035).
- **Bluetooth hop.** On other hardware, an exchange over Bluetooth was [over 25 ms off in 28% of cases](https://doi.org/10.1145/3131672.3131681)
  and 183 ms at worst. For Apple's Watch link I found no measurement.
- **Other wearables are worse.** Against a chest strap, a Galaxy Watch 5 was [−7.8 to +1.9 s](https://www.mdpi.com/1424-8220/26/24/7901) off, with
  a real step of 2.3 s between two sessions, and an Empatica E4 −3.2 to +0.8 s. A Fitbit and a sleep laboratory were
  [1.9 to 7.5 minutes](https://doi.org/10.2196/26476) apart.
- **Oura.** Its clock accuracy is undocumented. Ring 5 saves a reading about every 300 s, and every 5 s in an Oura workout
  ([Apple](https://www.apple.com/health/pdf/Heart_Rate_Accuracy_Study_2026.pdf), table 1). A background reading covers
  [about a minute](wearables.md#oura-ring). For 1 BPM it needs a slope under 0.03 BPM/s, and no exchange changes that.

### Dates, time zones and daylight saving

- A HealthKit [date](https://developer.apple.com/documentation/foundation/nsdate) is an instant counted in UTC. The
  [time zone](https://developer.apple.com/documentation/healthkit/hkmetadatakeytimezone) is optional metadata.
- Health's XML export prints whole seconds with the UTC offset of the moment of **export**. One user's walk read `05:51:58 -0400` in an October
  export and [`04:51:58 -0500`](https://www.r-bloggers.com/2020/02/apple-health-export-part-i/) in a winter one. Both are the same instant.
- So daylight saving only hurts code that drops the offset, by exactly one hour. Both importers on main refuse dates without one. The mistake is
  real elsewhere: 0.5% of Internet clients ran exactly one hour behind.
- Shortcuts writes whole seconds in ISO 8601 and finer ones with a custom format. Other routes are compared in the
  [brief on readings without Xcode](https://github.com/qxlsz/mirrxor/blob/f9f9dea/docs/watch-stream-noxcode-bridges.md).
- HealthKit [rewrites workouts](https://developer.apple.com/documentation/healthkit/accessing-condensed-workout-samples) that are a few months old. Equal
  neighbouring heart rates become one sample with a start and an end. Paired by its start alone, it is dated too early.

## 2. What does an exchange buy?

| Path | Doubt left about the clock | RMS timing error of a pair |
|---|---|---:|
| Shortcut or export, ordinary phone | 0.72 s in the median, 1.59 s at the 75th percentile. Whole seconds in the XML export add up to 1 s, or 0.5 s if half a second is added back | 2.3 to 3.4 s for the best 75% of phones, 5.6 to 6.1 s for the best 90% |
| The same, if Apple's 0.05 s holds | 0.05 s and the stamp | 2.2 to 3.3 s |
| LAN, three messages per hop | Half a round trip. Wi-Fi 1 ms awake or 51 ms dozing, Bluetooth 25 ms, at worst 265 ms. The budget takes 0.3 s | 2.2 to 3.3 s |
| Relay, each side against `now` | 0.10 s in the median, 0.27 s at 95% | 2.2 to 3.3 s |
| Relay, one echo at today's polling | 2.5 s in the median, 4.4 s at 95%. The best of 37 in five minutes: 0.2 and 0.4 s | – |

The first figure of each pair uses the task's 5–20 s average for the Watch, the second the measured lag.

- **For the clock alone the gain is large.** 0.72 s falls to about 0.02 s over the LAN and 0.10 s through the relay, 36 and 7 times less.
- **For the whole pair it is small.** 3–6% for the best three quarters of phones, 0–1% if Apple's figures hold. It reaches 46–61% only when phones up
  to the 90th percentile count.
- **LAN and relay are equally good here.** With the server's clock as the common reference the relay needs no echo, so its polling does not matter.
- **The third message.** If delays vary randomly (exponentially), it narrows the guaranteed interval by 25% and the RMS error by 13%. It also pulls the
  estimate off by a quarter of the average delay, because one direction got two tries. Two messages each way halve both numbers and remove the pull.
- **A constant difference between the directions stays hidden.** Half of it remains as error. Over Bluetooth, with 42 ms one way and 8 ms
  the other in the median, that is 17 ms.
- **Phones doze.** A sleeping radio answers at the next beacon, [102 ms later](https://doi.org/10.1145/2999572.2999595). A warm-up packet and
  light traffic kept the extra delay under 3 ms.
- **It does not last.** The clocks of ordinary phones moved 0.015 s in the median over 1–10 minutes, and 0.5 s at the 90th percentile of all gaps.
- **Not measured anywhere I looked:** a round trip between an iPhone app and a Mac, or over Watch Connectivity.
  [One study](https://arxiv.org/abs/2508.01110) reports 70 ms from iPhone to Mac, after subtracting its own median.
- **Apple pairs by wall clock too.** In its [2026 study](https://www.apple.com/health/pdf/Heart_Rate_Accuracy_Study_2026.pdf) (p. 5, also in
  [Chinese](https://www.apple.com.cn/health/Heart_Rate_Accuracy_Study_2026.pdf)) every device had its own phone on Wi-Fi for NTP. Staff checked the alignment before
  recording and again when the data came off, and each reading was matched to the nearest strap reading. No lag correction is mentioned.

## 3. The error budget

| Part | Unknown, s | At 0.1 BPM/s | At 1 BPM/s | At 3 BPM/s |
|---|---:|---:|---:|---:|
| **Clock:** exchange | 0.3 | 0.03 | 0.3 | 0.9 |
| or shown within 5 s | 5 | 0.50 | 5.0 | 15 |
| or ordinary phone, 90th percentile | 20.8 | 2.08 | 21 | 62 |
| Whole-second stamp | 0.5 | 0.05 | 0.5 | 1.5 |
| **Watch:** plain average of 5–20 s, as given | 3.75 | 0.38 | 3.8 | 11 |
| or lag as measured, 0–12 s | 6 | 0.60 | 6.0 | 18 |
| **Camera** delay, assumed | 0.1 | 0.01 | 0.1 | 0.3 |
| **Sum with an exchange,** as given / as measured | 4.2 / 6.4 | 0.42 / 0.64 | 4.2 / 6.4 | 12 / 19 |
| **Sum within 5 s** | 9.4 / 11.6 | 0.94 / 1.16 | 9.4 / 12 | 28 / 35 |
| **Sum with an unchecked phone** | 25 / 27 | 2.5 / 2.7 | 25 / 27 | 75 / 82 |

Errors in BPM. The camera's own 8–20 s average adds no offset if the window's middle is aimed. With today's rules the two middles can lie 10 s (Mac) or 12 s
(web page) apart instead of 6, even with perfect clocks.

- **At rest** the clock is not what limits a pair. Even perfectly aligned, a 20 s camera mean and a Watch value differ by 2.5 BPM RMS, mostly the Watch's own
  [reading error](https://www.apple.com/health/pdf/Heart_Rate_Calorimetry_Activity_on_Apple_Watch_November_2024.pdf) and
  [normal variation](https://doi.org/10.3389/fpubh.2017.00258). Doubt about the lag and the clock raises that by 3% with an exchange, 5% within 5 s and 9% for the
  best 90% of ordinary phones. All stay under the 10% I had set.
- **After effort** the error does not average out. A lag repeats from pair to pair, so more pairs only repeat it. Under the web page's rule the Watch reads high.
- **The steep part is short.** In a UK cohort of [40,727 adults](https://doi.org/10.1161/JAHA.117.008341) after submaximal cycling, the pulse fell by 1.84 BPM/s
  for 10 s, then by 0.58, 0.44, 0.33 and 0.24. In [200 Chinese adults](https://doi.org/10.3389/fphys.2024.1437962) after a maximal test it fell by 0.35 BPM/s in the first minute and 0.34 in the second.
- **Waiting works better than a clock.** Seconds after stopping until a pair is within 1 BPM / 2 BPM, for a modelled exponential recovery and the measured lag:

| Pulse at the end, time constant | Exchange | Clocks within 2 s | Clocks within 5 s |
|---|---:|---:|---:|
| 40 BPM above rest, [65.5 s](https://doi.org/10.25259/IJPP_122_2022) | 89 / 44 | 109 / 63 | 128 / 83 |
| 90 BPM above rest, 65.5 s | 142 / 97 | 162 / 116 | 181 / 136 |
| 90 BPM above rest, 120 s | 188 / 105 | 224 / 141 | 260 / 176 |

- **A flag worth testing.** Apple marks a heart rate [`sedentary`](https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/heartrate) after five
  minutes without movement. By then these recoveries are down to 0.01–0.06 BPM/s, slow enough for a clock error of 10 to 64 s at 1 BPM. I do not know whether workout
  readings carry it.

## 4. How far apart may the two readings be?

Aim the window's middle 6 s before the reading's date. If the best window misses that point by `g` seconds, the pair is valid while

`g ≤ limit in BPM ÷ slope in BPM/s − T`

| Clocks | T, s | Steepest slope for 1 / 2 / 5 BPM, BPM/s | `g` at 0.02 BPM/s | at 0.05 | at 0.1 | at 0.2 |
|---|---:|---:|---:|---:|---:|---:|
| Exchange, LAN or relay | 6.4 (4.2) | 0.16 / 0.31 / 0.78 | 44 / 94 s | 14 / 34 s | 3.6 / 14 s | – / 3.6 s |
| Shown within 2 s | 8.6 (6.4) | 0.12 / 0.23 / 0.58 | 41 / 91 s | 11 / 31 s | 1.4 / 11 s | – / 1.4 s |
| Shown within 5 s | 11.6 (9.4) | 0.09 / 0.17 / 0.43 | 38 / 88 s | 8.4 / 28 s | – / 8.4 s | – / – |
| Unchecked, 90th percentile | 27.4 (25.2) | 0.04 / 0.07 / 0.18 | 23 / 73 s | – / 13 s | – / – | – / – |

`g` is given for a limit of 1 BPM and of 2 BPM, the point at which the repository calls a label wrong. A dash means no pairing. `T` is half the width of everything
unknown. In brackets it uses the task's 5–20 s average. The steadiness rule stops at 0.055 BPM/s, where clocks within 5 s cost at most 0.64 BPM.

Showing from camera readings alone that a pulse is this steady takes 60 to 120 s. It depends on their noise, which I assumed to be 2–3 BPM.

### Does the steadiness rule survive a wrong clock?

Yes, up to about 7 s either way. I gave the rule at `2d04dd0` its own simulated recoveries, ramps and steps, shifted the reading dates and told it the clock was fine.
Share of its labels that were over 2 BPM off, first run and then fresh seeds:

| Watch clock against the Mac | Recoveries | Ramps and steps |
|---|---:|---:|
| 30 s behind | 25.7% | 6.0% |
| 15 s behind | 2.6%, 2.4% | 0.3%, 0.4% |
| 10 s behind | 0.7%, 0.4% | 0.2%, 0.2% |
| 5 s behind | 0.2%, 0.0% | 0.1%, 0.2% |
| Right | 0.0%, 0.3% | 0.1%, 0.2% |
| 5 s ahead | 0.7%, 0.4% | 0.3%, 0.3% |
| 7 s ahead | 0.8% | 0.3% |
| 10 s ahead | 1.5%, **2.1%** | 0.4%, 0.3% |
| 20 s ahead | **11.6%** | 1.2%, 1.3% |
| 30 s ahead | **92.9%** | 7.1% |

The rule's own limit is 2%. A clock that is behind shows it later, calmer readings, so it accepts windows too early. A clock that is ahead still shows the calm before the change.
I take 5 s as the limit because 10 s passed once and failed once.

## What this changes in the repository's own notes

| Note | With this review |
|---|---|
| [Window study](https://github.com/qxlsz/mirrxor/blob/05e79bd/docs/wearables.md#pairing-watch-readings-with-20-s-webcam-windows): how late readings are is unknown, 0–43 s [across six wearables](https://doi.org/10.1038/s41746-020-0226-6) | [Roberts 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7355403/) gives the Apple Watch alone: 0–12 s, mean 8.4, SD 3.3. The Oura ring there: −2 to 4 s |
| Same study: exact clocks do not settle labels while the pulse changes | Agrees. The budget reaches the same limit from published slopes |
| [Trace contract](https://github.com/qxlsz/mirrxor/blob/84e2530/experiments/clock/trace_contract/README.md): a label needs a time known to 1 s | 5 s is enough for steady labels |
| [Clock trials](https://github.com/qxlsz/mirrxor/blob/b11345b/experiments/clock/README.md): clocks drift under 500 ppm | Fine for elapsed clocks. A Mac's wall clock could run 5,000 ppm off while it is corrected |
| [`wearables.md`](wearables.md#oura-ring): Oura measures one minute in five | True in the background. In an Oura workout it saves every 5 s |

## Predictions, scored

| Result | Predictions |
|---|---|
| **Held (9)** | P2 only the Watch has an accuracy figure. P3 NITZ. P6 clocks in sleep. P7 dates, with the twist that the printed offset is the one at export. P9 third message, 25.0% and 13.4%. P13 no path meets 2 BPM at 1 BPM/s. P14 slopes, and the steep part is shorter than I thought. P15 lag of 3–15 s, on one study. P19 all five studies that report raw offsets or lags found more than 1 s |
| **Partly (7)** | P10 0.10 s in the median but 0.27 s at 95%, above my line of 0.2. P11 3–6% of the whole error, where I said under 5%, and 7 to 36 times less clock error, where I said at least ten. P12 0.64 BPM as given but 0.86 as measured, within 2 s. P16 the limit held for clocks within 2 s, but is 0.09 BPM/s for the 5 s I ended up using, and the time is 60–120 s and not 40–90. P17 saves 0.30–0.43 time constants, but 19 s in the shortest case. P18 fails in Oura workouts. P21 true for one echo, false for the best of many |
| **Wrong (3)** | P1 ordinary phones are off by 0.72 s and not 0.1 s. P4 real clocks exceed 50 ppm, and the E4's median was 92. P20 the rule failed once at 10 s |
| **Open (2)** | P5 the size of steps after waking. P8 the round trip between iPhone and Mac |

## Limits, and the measurement that would settle it

- **The lag rests on one study.** Eight people, 27 nights, asleep, an Apple Watch Series 2. Readings were stamped "as collected", so the figure includes the difference between
  the clocks and perhaps some delivery delay. The laboratory's clock does not explain it, because the same nights and ECG put the Oura ring at only −2 to 4 s. Apple now calls each value "a single value (not an average)", which does not say how far back it looks.
- **No Apple clock was measured with published data.** The phone data are from 2016 and 2017, do not name the models, and include phones whose owners may have set the time by hand.
- **The simulation is kind.** One change per run and independent reading errors. The [contract trial](https://github.com/qxlsz/mirrxor/blob/84e2530/experiments/clock/README.md) found
  1.4% wrong labels with perfect clocks when the pulse keeps changing.
- **One departure from the plan.** It allowed camera readings only for the steadiness check. The repository's rule uses the Watch's readings, so I tested that one. Neither looks at agreement.
- **Nothing found.** Five searches in Chinese and one of PubMed's Chinese-language papers gave no measured phone clock error and no Watch lag. A Chinese validation of a
  [worn monitor](https://doi.org/10.7507/1001-5515.201903061) recorded both devices "synchronously" and names no offset in its open text. No second Apple Watch lag turned up in either language.
- **Not read.** Støve 2020 on Watch latency beyond its abstract, a December 2026 lag article that refused access, and Apple's developer forum.

**Next.** The [chest strap session](https://github.com/qxlsz/mirrxor/blob/05e79bd/docs/wearables.md#next-decision-on-watch-labels) already proposed, about 35 minutes with one consenting person. Log the three times from
step 1 at every sync as well. If a current Watch's lag proves constant to within 1 s, `T` falls to 1.4 s with an exchange and only to 6.6 s with clocks within 5 s. Pairs up to 0.71 BPM/s
instead of 0.15 would then be valid, and the exchange would become worth building.

## Sources behind the budget

| Read in full or in the part used | Used for |
|---|---|
| Apple: man pages on macOS 27.3, kernel source, developer and support pages, 2015 press release, 2024 and 2026 heart rate papers | Clocks, dates, reading error, cadence |
| 3GPP TS 22.042 V18.0.1. Park 2016, SPSM | Cellular time, iOS behaviour |
| Kong, MyShake, arXiv 1904.09755, table 1. Huston 2018. Polčák 2014. Acer 2017, table 1 | Clock errors and drift in the field |
| Yan 2017, TouchSync. Li 2016, CoNEXT. Zhang, arXiv 2501.04886 | Bluetooth and Wi-Fi delays |
| Roberts 2020, *Sleep*. Bent 2020. Ago 2026, *Sensors*. Stucky 2021. Guo 2026, *JMIR Biomed Eng* | Lag and offsets of wearables |
| van de Vegte 2018. Miao 2024. Joseph 2023, abstract and results. Shaffer 2017, table 6, quoting Nunan 2010 | Pulse slopes and resting variation |
| **Weaker.** Patent US11722834B2, one sentence. Oakley 2025 and 2026, one Mac. FSMLabs, a vendor. R-bloggers 2020, one export | Marked where used |

---

<!-- LOCK BEGIN -->
## Plan, locked before searching or computing

Written on December 29, 2026 from memory, hand arithmetic and this repository. No web page was opened, no search was run and
no script was started for this sprint before this commit.

**Already seen, so these predictions are not blind.** The task supplied the ranges 5–20 s for the Watch, 8–20 s for the camera,
below 0.1 BPM/s at rest and 1–3 BPM/s after effort. Read on `cf835de`: `docs/wearables.md`, `docs/reference-recorder.md`,
`docs/calibration-pilot.md` and the start of `bench/README.md`. Read on other branches: the plan in `f385416`, the list of last commit
titles, and the full commit message of `origin/qxlsz/sprint-watch-window`. That message already reports that exact clocks leave
Watch labels unsettled while the pulse changes. It shaped P11, P13 and P15. The clock branches themselves were not opened.

### Decision record

- **Claim and gap.** With automatic time on, the clock difference between a Mac and a Watch is a minor part of the pairing error. The
  Watch's unpublished averaging window is the main part. Nobody here has put numbers with sources on either, or said when a
  Shortcut or Health export may be paired by wall clock alone.
- **Closest rivals.** Network time theory already gives the exact bound for a message exchange. Studies that align wearables with video by
  shared motion avoid clocks altogether. If the Watch's lag is large but constant, it can be measured once and removed, and then
  the clock would matter after all.
- **Value.** If the claim holds, Shortcut and export comparisons can ship behind a steadiness check without a clock exchange. If it
  fails, they must stay out of pairing. If it stays open, the missing measurement gets named.
- **Decisive evidence.** An independent measurement of phone, laptop or Watch clock error. Any document or study that dates a Watch reading
  against ECG. The error budget below, filled with those numbers.
- **Bounds.** Documents and one small calculation. No clock, phone, Watch, ring, camera or participant is measured. No production code changes.
  Every result is "documented" or "derived", never "tested".

### Questions

1. **Skew.** How far apart are the wall clocks of a MacBook and an iPhone or Watch, typically and at worst? Four states: both online with
   automatic time, after sleep or up to a day offline, a week or more offline, and set by hand.
2. **Paths.** What clock error remains after three messages over the LAN, after a round trip through an HTTPS relay, and with no exchange at all
   (Shortcut, Health export, CSV)? How much does each cut the total pairing error?
3. **Budget.** Clock, Watch averaging and camera window together, at rest and after effort.
4. **Rule.** When is pairing by wall clock valid, when is a live exchange required, and when is no pairing valid?

### Model

Times in seconds, pulse in BPM. `s` is the Watch stamp, `m` the end of a camera window on the Mac.

- `θ` is Watch clock minus Mac clock, after whatever correction the path offers. `q` is the resolution of the stamp.
- A Watch value is a plain average over `Ww` in 5–20 s that ends at its stamp, so its middle is `Ww/2` = 2.5–10 s old.
- A camera value is a plain average over a known `Wc` in 8–20 s. Its middle is `Wc/2` = 4–10 s old. Camera delay adds up to 0.1 s.
- With pulse slope `r`, a pair whose middles lie `L` apart is wrong by `r × L`.
- **End rule:** use the camera window that ends at the stamp. The middles then differ by −6 to +7.5 s even with perfect clocks.
- **Centre rule:** use the camera window whose middle lies 6.25 s before the stamp. The unknown part shrinks to ±3.75 s.
- Half-width `T = |θ|max + q/2 + 3.75 + 0.1` under the centre rule. Steepest valid slope is `r_max = ε / T`. If the best available camera
  window misses the wanted middle by `g`, then `g ≤ ε / r − T`. A negative result means no pairing.
- Three messages, stamped at sending and receipt: Mac to phone (`t1`, `t2`), phone to Mac (`t3`, `t4`), Mac to phone (`t5`, `t6`). No message arrives before it
  was sent, so `t3 − t4 ≤ θ ≤ min(t2 − t1, t6 − t5)`. The estimate is the middle of that interval.

**Valid** means all three hold. **V1:** the worst alignment error `r × T` is at most ε = 1 BPM, with 2 and 5 BPM also reported. **V2:** alignment
adds at most 10% to the RMS difference between Watch and camera. **V3:** the slope is shown to be small by the upper end of a one-sided
95% interval, not by its best estimate. The check may use camera readings only, never how well they agree with the Watch.

### Starting values, to be replaced by evidence

| Path | `θ` bound, s | `q`, s | `T`, s | `r_max` at 1 BPM, BPM/s |
|---|---:|---:|---:|---:|
| LAN, three messages, Watch behind the phone | 0.1 | 0.001 | 3.95 | 0.25 |
| HTTPS relay that reports how long it held each message | 0.1 | 0.001 | 3.95 | 0.25 |
| HTTPS relay polled every 2 s, holding time unknown | 1.1 | 0.001 | 4.95 | 0.20 |
| Wall clocks, automatic time, synced within a day | 2 | 1 | 6.35 | 0.16 |
| Wall clock 30 days without network time, 20 ppm | 52 | 1 | 56 | 0.02 |
| Wall clock set by hand | none | 1 | none | 0 |

### Predictions

| # | Expected | Confidence | Refuted if |
|---|---|---:|---|
| P1 | With automatic time and a sync within a day, clocks differ by at most 0.1 s in the median and 0.5 s at the 95th percentile | 60% | A measurement of Apple devices, or else of other phones and laptops, shows more |
| P2 | Apple publishes one accuracy figure, 50 ms for the Watch, and none for macOS or iOS | 75% | Another Apple figure exists, or the Watch figure is absent |
| P3 | Cellular time (NITZ) has whole-second steps, and its standard expects accuracy in minutes. It cannot explain sub-second phone time | 70% | The standard promises a second or better |
| P4 | A free-running phone, laptop or Watch drifts 1–20 ppm and never more than 50 ppm. Ten minutes add at most 0.03 s | 85% | A measured consumer device exceeds 50 ppm |
| P5 | Waking can step the wall clock, usually by less than 0.5 s, and no Apple document bounds the step | 60% | A bound is documented, or typical steps exceed 0.5 s |
| P6 | `CACurrentMediaTime` stops while the Mac sleeps and `mach_continuous_time` does not. An offset kept on the first is wrong by the whole sleep | 95% | Apple documents otherwise |
| P7 | HealthKit stores absolute instants. The time zone is optional metadata. The XML export prints local time with its UTC offset in whole seconds, so daylight saving can only cause errors of exactly one hour, and only where the offset is dropped | 80% | A document or real export shows otherwise |
| P8 | One Wi-Fi round trip between phone and Mac takes 5–20 ms in the median with a tail above 100 ms from power saving. The best of several exchanges bounds the phone to ±10 ms and a Watch behind it to ±100 ms | 65% | Measured medians or bounds fall outside |
| P9 | The third message narrows the random part of the interval by 25% and cuts the RMS error by about 13%, if delays are exponential | 80% | The calculation differs by more than 2 points |
| P10 | A relay that reports its holding time bounds the offset to ±0.1 s. Otherwise the bound is about half the polling period | 70% | Measured delays give more than ±0.2 s, or holding time does not matter |
| P11 | Against healthy wall clocks, the LAN exchange cuts the clock error at least tenfold, but the total RMS timing error by less than 5% and `T` by less than half | 75% | Any of the three fails |
| P12 | At 0.1 BPM/s the alignment error stays below 0.7 BPM with healthy wall clocks. Natural fluctuation adds 1–2.5 BPM RMS, so it is the larger part | 65% | Either range is missed |
| P13 | At 1–3 BPM/s the error reaches 4–12 BPM with perfect clocks. No path meets 2 BPM | 85% | Some path meets 2 BPM at 1 BPM/s |
| P14 | In most adults the pulse falls by less than 1 BPM/s on average over the first minute after effort. 1–3 BPM/s is limited to about the first 30 s after hard effort | 65% | Published recovery curves show 1 BPM/s or more for a full minute as typical |
| P15 | Apple publishes no averaging window or lag for Watch heart rate. Studies against ECG show a lag of 3–15 s | 60% | Apple publishes one, or measured lags fall outside |
| P16 | Wall-clock pairing is valid at 1 BPM if the upper bound of the slope is at most about 0.15 BPM/s. Showing that takes 40–90 s of camera readings | 60% | The final limit is outside 0.10–0.20 BPM/s, or the time is outside that range |
| P17 | After effort, a live exchange lets valid pairing start 0.3–0.7 recovery time constants sooner, about 20–60 s. It never opens the first minute | 65% | The gain is outside that range, or the first minute opens |
| P18 | An Oura reading covers about a minute, so at 1 BPM it needs a slope below 0.03 BPM/s, and no clock exchange helps it | 75% | Documented averaging is shorter than 20 s |
| P19 | At least half of the wearable studies that report raw time offsets against a reference found more than 1 s | 60% | Fewer than half did |

A prediction without evidence either way is reported as open.

### Evidence rule

- **A** is the vendor's or standard's own text, read live. **B** is an independent measurement read in full. **C** is an abstract, a press report or a blog.
  **R** is a result from this repository, cited by commit and marked as simulated where it is.
- A number may enter the budget from A or B. C can only support a range, and is marked. Search summaries and memory are leads.
- Search in English and Chinese. If sources conflict, both are reported and the budget takes the worse one.
- Stop when each question has one A and one independent B or C source, or after two separate failed attempts. What is missing is named.

### Calculation

One script with the Python standard library, one thread, fixed seeds, under 100 MB. It computes the exchange formulas, the error and tolerance
tables, the effect of natural pulse fluctuation from a published spectrum, how long the steadiness check must run, and when pairing may start after
effort. It is printed at the end of this file so anyone can run it.

### Decision rule

1. **Wall clock is enough** where V1–V3 hold with `T` from the evidence, and both devices are known to use automatic time.
2. **A live exchange is required** where the slope lies between the two limits `r_max`, where clock health cannot be shown, or where someone wants to
   measure lag itself.
3. **No pairing** where the slope exceeds `r_max` of the LAN exchange. A better clock does not repair that.
4. If healthy clocks turn out to differ by more than 2 s at the 95th percentile, wall-clock pairing is rejected unless the steady stretch covers the
   larger bound.
5. If the Watch window is documented, or measured to ±1 s, the budget is recomputed. The exchange may then become necessary after effort.
6. If the relay's `T` is within 10% of the LAN's, neither is preferred for accuracy.
<!-- LOCK END -->

<!-- AMENDMENT 1 BEGIN -->
## Amendment 1, locked after reading sources and before any calculation

No script had run when this was committed. The predictions above stay as written and will be scored as written. P1 already looks refuted by
source 1 below.

**Values that replace the starting values**

| Term | Value for the budget | Source |
|---|---|---|
| Wall clock of an ordinary phone | off by 0.72 s in the median, 1.59 s at the 75th and 20.8 s at the 90th percentile | [1] 6.4 million checks by the MyShake app, 2016–2017 |
| Watch wall clock | 0.05 s from UTC, if it syncs regularly with its iPhone | Apple, March 2015 |
| Drift between checks | 0.015 s in the median over 1–10 minutes, 0.5 s at the 90th percentile of all intervals | [1] |
| Phone to a server and back | 0.081, 0.131 and 0.251 s at the 50th, 75th and 90th percentile | [1] |
| Bluetooth hop, one way | 42 ms up and 8 ms down in the median, at most 376 and 153 ms | TouchSync 2017, not Apple hardware |
| Wi-Fi hop, round trip | 2 ms on an awake radio, over 100 ms on a dozing one | arXiv 2501.04886, CoNEXT 2016 |
| How old a Watch value is at its stamp | **As given:** 2.5–10 s. **As measured:** 0–12 s, mean 8.4, SD 3.3 | Roberts 2020, Apple Watch Series 2 against ECG in sleep |
| Resting pulse variation | mean interval 926 ms, SDNN 50 ms, LF 519 ms², HF 657 ms² | Nunan 2010, as tabulated by Shaffer 2017 |
| Pulse after effort | falls 18.4, 24.2, 28.6, 31.9 and 34.3 BPM by 10, 20, 30, 40 and 50 s | UK Biobank, van de Vegte 2018 |
| Recovery time constant | 65.5 ± 12.1 s after a maximal treadmill test | 36 men, single exponential |
| Watch reading error at rest | 98% within 5 BPM, so SD 2.15 BPM | Apple, November 2024 |

Tables use both versions of the Watch's age. Under "as measured" the centre rule aims 6 s before the stamp, with ±6 s unknown.

**Added check.** The repository already has a steadiness rule, `conservative_bracket_gate` at `2d04dd0`. It asks for a clock known to 1 s, which no Shortcut
or export can show. The check feeds it readings whose dates are wrong by a fixed amount it is not told about, from −60 to +60 s, on its own
recoveries, ramps, steps and steady pulse with Apple's reading error. It fails at a given error once more than 2% of its labels are over
2 BPM off in either the recoveries or the ramps and steps, which is its own gate A.

| # | Expected | Confidence | Refuted if |
|---|---|---:|---|
| P20 | The rule still passes gate A when the clock is wrong by up to 10 s either way, and fails at 30 s | 65% | It fails within 10 s, or passes at 30 s both ways |
| P21 | Sending an echo through the relay at today's polling (phone every 8 s, page every 1.5 s) bounds the offset only to about ±5 s, worse than an ordinary wall clock. Comparing each side with the relay's own `now` gives ±0.3 s or better | 75% | The echo is better than ±2 s, or `now` is worse than ±0.3 s at the 90th percentile |
<!-- AMENDMENT 1 END -->

## Calculation

Both ran on Python 3.9.6 with one thread each. The first takes 2 seconds and 29 MB. The second takes about 30 seconds and 19 MB in all, and its two halves can
run side by side.

<details>
<summary>Timing budget, sections 1 to 4</summary>

```python
"""Watch-to-Mac timing budget. Python 3.9+, standard library, one thread, about 3 seconds."""
import math
import random

rng = random.Random(20261229)
CAMERA = .1                                          # camera delay, s
AGE = {"given": (3.75, 7.5 / math.sqrt(12)), "measured": (6, 3.31)}  # half-range and SD of a value's age, s
PATHS = (("exchange, LAN or relay", .3, .001), ("wall clocks within 2 s", 2, 1),
         ("wall clocks within 5 s", 5, 1), ("wall clocks unchecked", 20.8, 1))  # clock bound, stamp step, s
PHONES = ((0, 0), (.5, .723), (.75, 1.59), (.9, 20.8))                 # MyShake, quantile and clock error
TRIP = ((0, .04), (.5, .081), (.75, .131), (.9, .251), (1, .5))        # MyShake, quantile and round trip


def width(age, path):
    """Half-width T of everything unknown about one pair."""
    return path[1] + path[2] / 2 + AGE[age][0] + CAMERA


def draw(marks, top=1):
    u = rng.random() * top
    for (p, a), (r, b) in zip(marks, marks[1:]):
        if u <= r:
            return a + (b - a) * (u - p) / (r - p)


def rms(xs):
    return math.sqrt(sum(x * x for x in xs) / len(xs))


print("1 Exchange with exponential delays of mean 1: interval width, bias and RMS error of its middle")
for up, down in ((1, 1), (2, 1), (2, 2), (4, 4)):
    pairs = [(min(rng.expovariate(1) for _ in range(up)), min(rng.expovariate(1) for _ in range(down)))
             for _ in range(50_000)]
    error = [(b - a) / 2 for a, b in pairs]
    exact = math.sqrt((1 / up ** 2 + 1 / down ** 2 + (1 / down - 1 / up) ** 2) / 4)
    print(f"  {up}+{down}  width {1 / up + 1 / down:.2f} (drawn {sum(map(sum, pairs)) / 50_000:.2f})  "
          f"bias {(1 / down - 1 / up) / 2:+.2f}  RMS {exact:.3f} (drawn {rms(error):.3f})")

print("2 Half-width T, steepest slope at 1 / 2 / 5 BPM, error at 0.1 / 1 / 3 BPM/s, largest miss g at 1 / 2 BPM")
for age in AGE:
    for path in PATHS:
        t = width(age, path)
        gaps = "  ".join(f"{r}: " + "/".join(f"{e / r - t:.1f}" if e / r > t else "none" for e in (1, 2))
                         for r in (.02, .05, .1, .2, .35))
        print(f"  {age:8} {path[0]:23} T {t:5.2f}  " + " / ".join(f"{e / t:.3f}" for e in (1, 2, 5)) + "   "
              + " / ".join(f"{r * t:.2f}" for r in (.1, 1, 3)) + "   " + gaps)

print("3 RMS timing error, s: clock alone, whole pair, whole pair after an exchange")
CLOCKS = {"Apple's 0.05 s": [rng.uniform(-.05, .05) for _ in range(50_000)],
          "phones, best 75%": [draw(PHONES, .75) for _ in range(50_000)],
          "phones, best 90%": [draw(PHONES, .9) for _ in range(50_000)]}
for age, (_, sd) in AGE.items():
    after = math.hypot(sd, .3 / math.sqrt(3), CAMERA / math.sqrt(12))
    for name, xs in CLOCKS.items():
        before = math.hypot(sd, rms(xs), 1 / math.sqrt(12), CAMERA / math.sqrt(12))
        print(f"  {age:8} {name:17} {rms(xs):.2f}  {before:.2f}  {after:.2f}  {100 * (after / before - 1):+.0f}%")

print("4 At rest: RMS difference between camera and Watch means whose middles lie L s apart, BPM")
BPM = 60000 / 926 ** 2                               # BPM per ms at the mean interval
BANDS = ((.0033, .04, 50 ** 2 - 519 - 657, True), (.04, .15, 519, False), (.15, .4, 657, False))
GRID = [(lo + (hi - lo) * (i + .5) / 400, power, lo, hi, pink) for lo, hi, power, pink in BANDS for i in range(400)]


def sinc(x):
    return math.sin(math.pi * x) / (math.pi * x)


def apart(camera, watch, gap):
    total = 0
    for f, power, lo, hi, pink in GRID:
        share = power / 400 * ((hi - lo) / (f * math.log(hi / lo)) if pink else 1)
        c, w = sinc(f * camera), sinc(f * watch)
        total += share * (c * c + w * w - 2 * c * w * math.cos(2 * math.pi * f * gap))
    return BPM * math.sqrt(total)


for camera, watch in ((8, 5), (8, 20), (20, 5), (20, 20)):
    print(f"  camera {camera:2}, Watch {watch:2}: " + "  ".join(f"L {g}: {apart(camera, watch, g):.2f}" for g in (0, 2, 4, 6, 8, 12, 3000)))
READ = 5 / 2.3263                                    # Watch reading error, 98% within 5 BPM
still = math.hypot(READ, apart(20, 5, 0))
print(f"  with the Watch's reading error {READ:.2f}: aligned {still:.2f}, then " + ", ".join(
    f"{name} {math.hypot(READ, rms([apart(20, 5, rng.gauss(0, 3.31) + clock()) for _ in range(400)])) / still - 1:+.0%}"
    for name, clock in (("exchange", lambda: rng.uniform(-.3, .3)), ("within 2 s", lambda: rng.uniform(-2, 2)),
                        ("within 5 s", lambda: rng.uniform(-5, 5)),
                        ("unchecked, best 90%", lambda: rng.choice((-1, 1)) * draw(PHONES, .9)))))

print("5 Seconds of camera readings that prove a flat pulse flat, one-sided 95%, in 80% of attempts")
for limit in (.12, .16, .24):
    row = []
    for span, noise in ((10, 2), (20, 2), (20, 3)):
        n = 3
        while noise / (span * math.sqrt(n * (n * n - 1) / 12)) > limit / (1.645 + 1.282):
            n += 1
        row.append(f"{n * span} s ({span} s windows, SD {noise})")
    print(f"  slope limit {limit}: " + ", ".join(row))

print("6 After effort: seconds until the slope allows pairing at 1 BPM and at 2 BPM")
for age in AGE:
    for above, tau in ((40, 65.5), (90, 65.5), (90, 120)):
        wait = [[max(0, tau * math.log(above * width(age, p) / (tau * e))) for p in PATHS[:3]] for e in (1, 2)]
        print(f"  {age:8} {above} BPM above rest, time constant {tau}: exchange, 2 s, 5 s = "
              + "   ".join("/".join(f"{w:.0f}" for w in row) for row in wait)
              + f"   exchange saves {wait[0][1] - wait[0][0]:.0f} s ({(wait[0][1] - wait[0][0]) / tau:.2f} constants)")
for tau in (65.5, 120):
    slope = 90 / tau * math.exp(-300 / tau)
    print(f"  after 5 still minutes, constant {tau}: {slope:.3f} BPM/s, so 1 BPM allows a clock error of {1 / slope - 6.6:.0f} s")

print("7 Relay: phone polls every 8 s, page every 1.5 s. Half-width of the offset, s: median, 95%")
for times in (1, 10, 37):
    half = sorted((min(draw(TRIP) + rng.uniform(0, 8) for _ in range(times))
                   + min(draw(TRIP) + rng.uniform(0, 1.5) for _ in range(times))) / 2 for _ in range(10_000))
    print(f"  best of {times:2} echoes {half[5_000]:.2f} {half[9_500]:.2f}")
half = sorted((draw(TRIP) + draw(TRIP)) / 2 for _ in range(10_000))
print(f"  each side against the server's clock {half[5_000]:.2f} {half[9_500]:.2f}")

print("8 Today's rules, 20 s windows: middle of the window minus middle of the value, s")
for name, early, late in (("Mac, window ends 0-1.6 s after the date", -10, -8.4), ("web page, window centred on the date", 0, 0),
                          ("window centred 6 s before the date", -6, -6)):
    print(f"  {name}: age 2.5-10 s gives {early + 2.5:+.1f} to {late + 10:+.1f}, age 0-12 s gives {early:+.1f} to {late + 12:+.1f},"
          f" mean age 8.4 s gives {early + 8.4:+.1f} to {late + 8.4:+.1f}")
```

</details>

<details>
<summary>Steadiness rule with a wrong clock, added by the amendment</summary>

Fetch the rule and its simulator, save the script beside them as `skew.py`, and run it.

```sh
mkdir skew && for f in support steady_gate evaluate_steady_gate; do git show 2d04dd0:experiments/support/$f.py > skew/$f.py; done
cd skew && python3 skew.py recoveries & python3 skew.py ramps           # first run
python3 skew.py recoveries " -15,-10,0,10" 60 fresh                     # fresh seeds, also 20 for ramps
python3 skew.py recoveries " -5,5,7" 150 third                          # smaller errors
```

```python
"""How much undetected clock error the steadiness rule at 2d04dd0 survives. Run beside its three files.

python3 skew.py [first word of a set] [skews, comma separated] [seeds] [seed name]
"""
import random
import sys
import evaluate_steady_gate as e, steady_gate as sg, support as s

SETS = {"recoveries": ({f"tau {t}": s.recovery(70, 40, t) for t in e.RECOVERY_TAUS}, range(20, 121), 30),
        "ramps and steps": (e.RAMP_AND_STEP, range(0, 121), 12)}
SKEWS = [0] + [sign * k for k in (1, 2, 5, 10, 15, 20, 30, 45, 60) for sign in (-1, 1)]

def score(histories, ends, seeds, skew, series="skew"):
    """Watch clock `skew` seconds ahead of the Mac. The rule is told the clock is fine."""
    bucket, bad, sessions, worst = e._Bucket(), 0, 0, {}
    windows = [sg.WindowSpec(x - 20.0, float(x)) for x in ends]
    for name, pulse in histories.items():
        for support in s.ALLOWED:
            for seed in range(seeds):
                rng = random.Random(f"{series}/{name}/{support.name}/{seed}")
                times = e._sample_times(-170 + rng.uniform(0, 5), 310, 5.0, rng, .25)
                read = e._synth_samples(pulse, support, times, sigma=e.SITTING_SIGMA, rng=rng)
                read = [sg.WatchSample(r.timestamp_s + skew, r.bpm, r.source) for r in read]
                one = e._Bucket()
                one.update(sg.classify_windows(windows, read, policy=sg.POLICY_CONSERVATIVE_BRACKET, clock=e.OK_CLOCK), pulse)
                bucket.merge(one)
                sessions += 1
                bad += one.wrong_gt2 > 0
                worst[name] = worst.get(name, 0) + one.wrong_gt2
    return bucket, bad, sessions, worst

if __name__ == "__main__":
    given = sys.argv[1:] + [None] * 4
    for title, (histories, ends, seeds) in SETS.items():
        if given[0] and not title.startswith(given[0]):
            continue
        print(title)
        for skew in sorted(map(int, given[1].split(",")) if given[1] else SKEWS):
            b, bad, sessions, worst = score(histories, ends, int(given[2] or seeds), skew, given[3] or "skew")
            share = b.wrong_gt2 / b.labelled if b.labelled else 0
            print(f"  {skew:+4d} s  labels {b.labelled:6d} of {b.total}  over 2 BPM {100 * share:5.2f}%  over 5 BPM "
                  f"{100 * b.wrong_gt5 / max(b.labelled, 1):5.2f}%  worst {b.worst_abs_err:5.2f}  sessions with one {bad} of {sessions}  "
                  + " ".join(f"{k}:{v}" for k, v in worst.items() if v))
```

</details>
