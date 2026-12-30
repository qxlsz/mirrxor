# Watch-to-Mac clock offsets and how far apart two readings may be

This is the plan, committed before any search or script. Results come in a later commit and will not change this section.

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
