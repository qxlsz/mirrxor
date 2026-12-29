# Wearables for a five-minute Mirror recording

**Choose the Polar H10 for a local pulse reference.** Its electrical beat timing is independent of the camera’s optical signal. If an Apple Watch is already available, try it first for a coarse BPM comparison. Oura is useful for overnight context. None of these devices covers all seven measures while someone talks.

This is a documentation review for a consenting adult in the US, checked December 28, 2026. It assumes a compatible phone already owned. Prices are displayed USD before tax and shipping, exclude development costs, and can change by finish or promotion. No hardware or data path was tested. Mirror currently takes offline video. The capture and alignment steps below would require a separate recorder.

## What can reach a local app during 300 seconds of speech?

Count one per distinct measure available repeatedly through a documented live interface under these conditions. Counts describe capability, not guaranteed usable samples. **Live** assumes a connected recorder with permissions. **Spot**, **sleep**, **delayed** and **rest** are excluded. A dash means no qualifying output documented for that device in the interfaces reviewed.

| Measure | Polar H10 | Polar Verity Sense | Apple Watch Series 12 | Apple Watch SE 3 | Oura Ring 5 or 4 |
|---|---|---|---|---|---|
| Heart rate, BPM | Live | Live | Live in workout | Live in workout | Delayed or app spot |
| Beat intervals, ms | Live ECG R–R | Rest only, optical P–P | Opportunistic saved series | Opportunistic saved series | — |
| Respiratory rate, breaths/min | — | — | Sleep | Sleep | Sleep |
| SpO₂, % | — | — | Spot or intermittent background | — | Sleep |
| Temperature | — | — | Sleep, wrist skin | Sleep, wrist skin | Sleep, finger skin deviation |
| Blood pressure, systolic/diastolic mmHg | — | — | — | — | — |
| Spirometry, e.g. FEV₁ and FVC | — | — | — | — | — |
| **Live coverage** | **2/7** | **1/7** | **1/7** | **1/7** | **0/7** |

BPM and individual intervals are two requested outputs from one cardiac signal. HRV statistics cannot reconstruct the interval sequence. ECG and PPG waveforms are supporting data, never extra points. A respiratory estimate from beat modulation, a hypertension alert and blood oxygen do not supply airflow or lung volumes. No device here supplies core temperature. For pressure or spirometry, plan a separate cuff or spirometer protocol outside the conversation.

## Polar chest strap and optical armband

[H10 Black with chest strap](https://www.polar.com/us-en/sensors/h10-heart-rate-sensor) and [Verity Sense Black](https://www.polar.com/us-en/products/accessories/polar-verity-sense) each displayed **$89.21**. No subscription or Polar cloud sync is needed for direct Bluetooth LE capture. The [Polar BLE SDK setup](https://github.com/polarofficial/polar-ble-sdk#readme) lists Android API 33+ and iOS 14+ for the current integration. These are SDK requirements. A basic Bluetooth heart-rate reader may expose fewer channels.

- **H10.** Moisten the electrodes and fit snugly against the chest. The [H10 SDK capabilities](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarH10.md) specify 1 Hz HR and R–R reporting, about 300 updates in five minutes. Each [HR record](https://github.com/polarofficial/polar-ble-sdk/blob/master/sources/Android/android-communications/library/src/sdk/java/com/polar/sdk/api/model/PolarHrData.kt) can carry a list of intervals in 1/1024 s units or converted ms. Check availability and keep every interval. The list has no absolute beat times. Separate raw ECG at 130 Hz in µV yields about 39,000 samples without losses. The documented internal HR recording holds one session at one-second cadence. Stream for waveform capture.
- **Verity Sense.** Use the arm sensor in ordinary mode for live optical HR. [Polar’s device table](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarVeritySense.md) gives default raw PPG at 55 Hz, about 16,500 samples per channel. Special SDK mode on firmware 1.1.5+ enables other rates but disables HR and PPI. With PPI enabled in ordinary mode, expect about 25 seconds to the first batch, HR refreshed every five seconds and potentially frozen during motion. [Polar limits PPI to complete rest](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/PPIData.md). Do not score speech or gestures as rest. Offline recording is supported from 2.1.0. Return to sensor mode before fetching files.
- **Local timing.** Save BLE callbacks directly to a phone file. [ECG](https://github.com/polarofficial/polar-ble-sdk/blob/master/sources/Android/android-communications/library/src/sdk/java/com/polar/sdk/api/model/PolarEcgData.kt) and [PPG](https://github.com/polarofficial/polar-ble-sdk/blob/master/sources/Android/android-communications/library/src/sdk/java/com/polar/sdk/api/model/PolarPpgData.kt) samples have nanosecond timestamps with a 2000-01-01 epoch. Verify the device clock offset before using it. Timestamp resolution says nothing about synchronization accuracy.

## Apple Watch

[US starting prices](https://www.apple.com/us/shop/buy-watch) are **$399 for Series 12** and **$249 for SE 3**. GPS models suffice with the paired iPhone. No cellular plan or Fitness+ membership is needed. [Apple’s pairing table](https://support.apple.com/en-us/118490) lists iPhone 11 or later with iOS 27 for Series 12 and iOS 26 for SE 3 at launch. Match the installed watchOS version. [Series 12 specs](https://www.apple.com/apple-watch-series-12/specs/) also list iPhone SE 2nd generation or later. Neither watch pairs with Android.

- **During speech.** With permission, a watch app can use [HKWorkoutSession](https://developer.apple.com/documentation/healthkit/hkworkoutsession) and [HKLiveWorkoutBuilder](https://developer.apple.com/documentation/healthkit/running-workout-sessions) for high-frequency derived HR during an explicitly started workout. No fixed callback period is promised. Record on the watch or implement forwarding. [Series 12](https://www.apple.com/apple-watch-series-12/) advertises five-second background measurements, nominally 60 in five minutes, and HRV as often as every five minutes. Apps get fewer, because background readings reach HealthKit [only every 30 seconds](https://www.apple.com/health/pdf/Heart_Rate_Accuracy_Study_2026.pdf). Those figures do not guarantee live delivery or apply to SE 3.
- **Afterward.** Preserve [HealthKit sample dates](https://developer.apple.com/documentation/healthkit/hksample/enddate) and source device, or use [Health’s XML export](https://support.apple.com/en-ca/guide/iphone/iph5ede58c3d/ios). If a [heartbeat series](https://developer.apple.com/documentation/healthkit/hkheartbeatseriesquery/init%28heartbeatseries%3Adatahandler%3A%29) exists, difference consecutive offsets from its start, skipping gaps. There is no promised session-long series. [SensorKit PPG](https://developer.apple.com/documentation/sensorkit/srsensor/photoplethysmogram) requires [approved research access](https://developer.apple.com/documentation/sensorkit/configuring-your-project-for-sensor-reading) and has a [24-hour hold](https://developer.apple.com/documentation/sensorkit/srfetchrequest).
- **Series 12 only among these two.** In supported regions including the US, [ECG](https://support.apple.com/en-us/120278) requires 30 seconds still with a finger on the crown, intended for ages 22+. Read saved voltage using the record’s [sampling frequency](https://developer.apple.com/documentation/healthkit/hkelectrocardiogram/samplingfrequency). [Blood Oxygen](https://support.apple.com/en-us/120358) requires age 18+, a steady 15-second spot check or intermittent background sampling. For US purchases from January 18, 2024 with part numbers ending LW/A or LS/A, use current watchOS and iOS. The paired iPhone computes and displays results in Health. SE lacks both apps. [Hypertension notifications](https://www.apple.com/apple-watch-series-12/) assess 30-day patterns without providing pressure readings.
- **Both watches.** [Respiratory rate](https://support.apple.com/en-us/guide/watch/crpxel1lvun9/watchos) is a sleep measure. [Wrist temperature](https://support.apple.com/en-us/102674) is sampled every five seconds during sleep and summarized nightly. Establishing baseline takes about five nights of at least four hours in Sleep Focus.

## Oura Ring

[Ring 5 Silver or Black](https://ouraring.com/store/rings/oura-ring-5/silver) starts at **$399**. [Ring 4 Silver or Stealth and US membership](https://ouraring.com/blog/oura-ring-what-to-know-2026/) start at **$349** for hardware and **$5.99/month or $69.99/year**, first month free for new members. Use the correct generation’s sizing kit. [Phone requirements](https://support.ouraring.com/hc/en-us/articles/4408961184147-General-FAQs) are Bluetooth 5.0 and iOS 16+ or Android 12+ with Google Play services.

- **During speech.** [Automatic daytime HR](https://support.ouraring.com/hc/en-us/articles/4410656562579-Heart-Rate-Graph) measures for one minute every five minutes under favorable conditions. Expect roughly one opportunity and potentially no reading. [Live Heart Rate](https://support.ouraring.com/hc/en-us/articles/4410651298963-Live-Heart-Rate) is a manual 10-second still check in the app.
- **Access.** The [partner API](https://support.ouraring.com/hc/en-us/articles/4415266939155-The-Oura-API) requires active membership for Gen3 and later. [Cloud API v2](https://cloud.ouraring.com/v2/docs) uses OAuth and sync. Webhooks arrive about 30 seconds after app sync, which itself can lag. Sleep sync requires opening the app. The [published schema](https://cloud.ouraring.com/v2/static/json/openapi-1.44.json) returns timestamp, BPM and source at `/v2/usercollection/heartrate`. Sleep HR and HRV arrays carry start timestamp and interval. Neither raw optical samples nor beat lists are documented. [Membership Hub downloads](https://support.ouraring.com/hc/en-us/articles/360025441594-Export-Share-Your-Oura-Data) work even without membership and are retrospective cloud exports.
- **Overnight.** Sleep `average_breath` is [derived from pulse timing](https://support.ouraring.com/hc/en-us/articles/360025443174-Respiratory-Rate). Daily readiness reports [finger skin temperature relative to baseline](https://support.ouraring.com/hc/en-us/articles/360025587493-Body-Temperature). [Average SpO₂](https://support.ouraring.com/hc/en-us/articles/7328398760851-Blood-Oxygen-Sensing-SpO2) requires sleep longer than three hours and the app shows the longest qualifying period.

## Comparing with Mirror

Capture a short lead-in and tail. Record phone monotonic receipt times, UTC anchors at both ends, sensor timestamps, units, device identity and gaps. Tie video presentation timestamps to the same clock with a shared start and end marker. Estimate offset and drift, retain packet batches and flag dropouts. Compare reference BPM over the same valid video windows and report missing coverage. An exact timestamp does not show which heartbeats a Watch value describes, so [read this before pairing](#pairing-watch-readings-with-20-s-webcam-windows). Electrical R peaks precede peripheral optical pulses, so avoid treating their peaks as simultaneous. Keep files local and obtain explicit consent for both recordings. This is a research comparison, unsuitable for health decisions.

## Pairing Watch readings with 20 s webcam windows

**Exact clocks are not enough while the pulse is changing.** They settle when a reading is dated,
not which heartbeats it describes, and nothing published says that for a shipped Watch. In
simulation a perfectly dated reading was up to 11 BPM off as a window's label soon after sitting
down. A cautious rule mostly avoids that by refusing unclear windows, which is most of the first
two minutes. Synthetic pulse and public sources only, checked December 29, 2026. No Watch, camera
or person was involved.

### Decision record

[Locked at 703aa39](https://github.com/qxlsz/mirrxor/blob/703aa39/docs/wearables.md#pairing-watch-readings-with-20-s-webcam-windows)
before any code, with every setting and prediction. [Later changes](#reproduce-the-pairing-test) are listed below.

- **Claim and gap.** The [clock trials](../experiments/clock/README.md) decide which window a
  reading's date falls in. They [left open](../experiments/clock/README.md#limitations) which
  heartbeats its value describes, called its support here. A webcam window gives one rate for 20 s.
- **Closest alternative.** Point matching. The live rule at
  [e6fb166](https://github.com/qxlsz/mirrxor/blob/e6fb166/mac_app/session.py) gives a reading to
  the first window that ends within 1.6 s after it. Others take the reading nearest the middle, or
  the mean of all readings dated inside, which is what the clock trials' labels would feed. Apple
  pairs each reading with the nearest chest-strap timestamp
  ([2026 study](https://www.apple.com/health/pdf/Heart_Rate_Accuracy_Study_2026.pdf), p. 5).
- **Decisive test.** Two pulse histories that give identical readings, dates and arrivals, one from
  a Watch that reads the instant and one from a Watch that averages the last 20 s.
- **Value.** A pass would have made finishing the clock work the last step to usable labels.
- **Decision.** It is not the last step. Keep Watch pairs provisional and measure the support next.
- **Bounds.** The clock trials, the live app and its pairing rule were not changed.

### What the sources say

| Question | Published | Status |
|---|---|---|
| Is the date a point in time? | HealthKit calls workout readings ["instantaneous in time"](https://developer.apple.com/documentation/healthkit/accessing-condensed-workout-samples). Once a workout is a few months old it merges equal neighbours into intervals, and a sample holding several values returns [their average](https://developer.apple.com/documentation/healthkit/hkquantitysample/quantity) | Stated |
| How often is there a value? | Workouts give the best of several measurements in each 5 s window. In the background there is one per 5 minutes while still ([2024 paper](https://www.apple.com/health/pdf/Heart_Rate_Calorimetry_Activity_on_Apple_Watch_November_2024.pdf), pp. 9–10). Series 12 shows one every 5 s but writes them to HealthKit every 30 s (2026 study, p. 4) | Stated |
| Is the value an average? | "A single value (not an average)" in the 2026 study, 单次测量值（而非平均值） in its [Chinese edition](https://www.apple.com.cn/health/Heart_Rate_Accuracy_Study_2026.pdf) (both p. 4). A reading gives the average "over a five-second period" at [WWDC 2019](https://developer.apple.com/videos/play/wwdc2019/218/) | **Conflicting** |
| How many seconds of pulse make one value? | Nothing for a shipped Watch. An [Apple patent](https://patents.google.com/patent/US10201286B2/en) gets a value every second from a sliding 8 s window, adjustable from 4 to 20 s, and says this adds delay. So one value can be "not an average" of readings and still look back 20 s | **Unknown** |
| Which moment does the date mark? | Nothing. It could be the start, middle or end of that stretch, or the time of publication | **Unknown** |
| How late are readings against an ECG? | 0 to 43 s with synchronised clocks, across six wearables including Apple Watch 4. The paper does not say which device lagged ([Bent 2020](https://doi.org/10.1038/s41746-020-0226-6)). Latency made up 2% of the explained difference for an Apple Watch 2 ([Støve 2020](https://doi.org/10.1080/03091902.2020.1753836), abstract only) | **Unknown for current models** |
| Chinese measurements | Four searches found none beyond Apple's Chinese edition | **Unresolved** |

### One record, two right answers

The two histories exist. After sitting down from 40 BPM above rest, their lines match byte for
byte while the true window means differ by up to 8.4 BPM in a fast recovery and 5.1 BPM in a
medium one. Any label is then over 2 BPM off for one of them. If the Watch never looked back more
than 8 s, the gap in these recoveries would stay below 3.7 BPM and a label halfway between would
do. So the length of the look-back is the missing fact, not the clock.

The clock trials' matcher does not contradict this. Fed exact clocks and unchanged, it put every
reading in its right window, and the mean of those readings was still over 2 BPM off after
sitting down. It vouches for dates, not for what the values describe.

### Label error is not transport lag

On a steady climb each rule is ahead (+) or behind (−) by a fixed number of seconds of change.
Multiply by the slope to get BPM.

| A reading describes | Live rule | Mean of readings inside | Live rule by arrival, 15 s late |
|---|---:|---:|---:|
| The instant | +9.0 to +9.5 | −2.5 to +2.0 | −6.0 to −5.5 |
| The 5 s before | +6.5 to +7.0 | −5.0 to −0.5 | −8.5 to −8.0 |
| The 8 s before | +5.0 to +5.5 | −6.5 to −2.0 | −10.0 to −9.5 |
| The 20 s before | −1.0 to −0.5 | −12.5 to −8.0 | −16.0 to −15.5 |
| The 5 s after | +11.5 to +12.0 | 0 to +4.5 | −3.5 to −3.0 |

- **Transport lag is harmless when pairing by date.** Delivering the same readings 2, 15 or 60 s
  late changed no label. It only delayed the answer.
- **Support is not.** It shifts the value itself, so no exchange of clock times can show it.
- **The two can hide each other.** Paired by arrival, 15 s of transport turns 9 s ahead into 6 s
  behind. A small lag in a plot does not show that either part is small.

Point matching can be over 2 BPM off once the pulse changes faster than about 0.17 BPM per second.
In [2,428 adults](https://doi.org/10.1056/NEJM199910283411804), 74% changed faster than 0.2 on
average over the first minute after an exercise test.

### Point matching against interval support

**Interval support** averages the readings over the window at every delay the sources allow, from
5 s early to 20 s late. If all these averages fit within ±2 BPM, their middle is the label.
Otherwise there is none. While the pulse only rises or only falls, that range must hold the true
mean, however the Watch weighs the beats within those delays.

Worst error in BPM across the five supports, with exact readings every 5 s:

| Pulse | Live rule | Mean inside | Interval support | Windows it refuses |
|---|---:|---:|---:|---:|
| Climb of 0.1 BPM/s for 60 s | 1.2 | 1.3 | 1.1 | 0 |
| Climb of 0.3 BPM/s | 3.6 | 3.8 | 2.0 | 64 |
| Climb of 1 BPM/s | 12.0 | 12.5 | 2.0 | 88 |
| Step of 10 BPM | 9.5 | 6.3 | 2.0 | 34 |
| Step of 20 BPM | 19.0 | 12.5 | 2.0 | 46 |
| Sitting down, time constant 30 s | 10.9 | 10.3 | 2.0 | 86 |
| Sitting down, 60 s | 6.5 | 6.3 | 2.0 | 108 |
| Sitting down, 120 s | 3.6 | 3.6 | 2.0 | 113 |

A window ends every second, as in the app. The reading nearest the middle did no better than the
mean. After sitting down the last refused window ended 83 to 123 s later.

Real readings have errors. With the spread Apple publishes for sitting still, 98% within 5 BPM:

| Share of labels within 2 BPM | Live rule | Mean inside | Interval support |
|---|---:|---:|---:|
| Steady pulse, readings every 5 s | 65% | 94% | **99%**, labels 97% of windows |
| Two minutes after sitting down | 50% | 75% | **96%**, labels 23% |
| Steady pulse, every 30 s as in HealthKit | 65% | 65%, labels 67% | 90%, labels 74% |

- **A simpler guard is not enough.** Refusing any window whose own readings differ by over 1 BPM
  still left the in-window mean up to 5.8 BPM off and kept 1% of steady windows. A change near
  the end of a window shows only in later readings.
- **The result does not depend on plain averaging.** With readings made from spectral peaks, as in
  the patent, interval support mislabelled none of 11,674 windows. The live rule, nearly right
  for a plain 20 s average, was then up to 10 BPM off.

| Gate | Result |
|---|---|
| 1 Need | **Pass**, also at the stricter 4 BPM limit it should have had |
| 2 Point matching | **Fail.** No rule stayed within 2 BPM. The best was 12.5 BPM off at worst |
| 3 Interval safety | **Pass** with exact readings. 0 wrong of 270,256 labels from overlapping windows, and the range always held the true mean |
| 4 Transport | **Pass.** No label changed at any delay |
| 5 Availability | **Pass every 5 s, fail every 30 s** |
| 6 Power | **Pass.** Dropping either end of the delays breaks the guarantee, though the early end only just |

### Limits of the pairing test

- **Breathing can fool it.** If readings are truly instantaneous, one every 5 s meets 12 breaths a
  minute at the same point of each breath. All readings agree and are up to 4.8 BPM off.
- **So can a short burst.** A 20 BPM rise for 4 s can fall between readings and cost 4 BPM.
- **It trusts the published range.** With readings dated 40 s late, inside Bent's range, 15% of its
  labels were wrong, by up to 20 BPM.
- **Reading errors are taken as independent.** If they persist from one reading to the next,
  averaging gains nothing and every rule falls back to 65%.
- **Some windows have no fair label.** With a 20 BPM step inside, a noise-free camera itself lands up
  to 9 BPM from the window's mean, though within 2 BPM on every climb and recovery.
- **It is not live.** An answer comes 20 to 25 s after the window closes. Nothing is wired into the
  app. The sizes and speeds of change are invented. The recoveries lose 16 to 35 BPM in the first
  minute, where Apple caps its own figure at 55 (2024 paper, p. 12).

### Next decision on Watch labels

1. **Decide whether the Watch must label a changing pulse.** If steady stretches will do, use
   interval support offline on workout readings only. Desk readings from HealthKit miss the bar
   even with a steady pulse.
2. **If it must, approve one consented session beside a chest strap.** In simulation 8 to 12 seated
   recoveries, about 25 to 35 minutes, place the middle of what a reading describes within 2 s
   in 95% of sessions. Interval support would then refuse 0 to 40 windows per recovery instead
   of 86 to 113. Apple used the same comparison to work out an undocumented Samsung value (2026
   study, p. 5).
3. **Keep what the app drops.** The [desk reader](../watch_reference/HealthReader.swift) and the
   [walk app](../watch_reference/Watch/IndoorWalk.swift) send only a reading's start date. When the
   line format next changes, add the end date, `count`, Watch model and watchOS version.

### Reproduce the pairing test

Python 3.9 or later, standard library only. Results are byte-identical on 3.9, 3.13 and 3.15.

```sh
cd experiments/support
python3 -m unittest -v   # 27 tests, a few seconds
python3 evaluate.py      # writes results.json, under 20 s on a busy Mac
```

One test compares the live rule with the app's own code at e6fb166. It is skipped before Python
3.10 or in a clone without that commit.

**Changes after the lock.** Gate 1 first asked for 2 BPM between the two histories, but a halfway
label suits both up to 4 BPM, so the limit was doubled. Added the simpler guard, the spectral-peak
Watch, reading errors during recovery and longer sessions in the estimate for step 2. Predictions
held, except that a step silences interval support for 18 to 46 s and not about a minute.

## Steady-state Watch pairing gate for comparison traces

**Decision: adopt `conservative_bracket_gate` as the offline steady-state annotator for verified
5 s workout streams; keep all labels provisional until chest-strap calibration bounds real Watch
latency.** Locked at `c39ebec` before any implementation or benchmarks, then evaluated in
`experiments/support/steady_gate.py` and `experiments/support/evaluate_steady_gate.py` (results in
`experiments/support/steady_gate_results.json`). Live clock code (`experiments/clock/`), `mac_app/`,
and Watch apps remain untouched.

### Decision record

- **Claim and gap.** Item 381 proved exact clocks do not settle changing Watch labels and showed
  raw interval support (`back=20 s`, `ahead=5 s`, `max_gap=35 s`, half-range `<= 2.0 BPM`) still
  mislabels 4% of accepted windows during noisy post-activity recoveries and accepts 74% of 30 s
  HealthKit desk-mode windows (10% wrong > 2 BPM). It left open whether an offline steady-state
  gate on verified 5 s workout streams can hold wrong-label rate `<= 2%` (> 2 BPM) across
  recoveries, ramps, and 30 s desk-mode streams while keeping `>= 85%` yield on true steady 5 s
  workout segments and matching the non-silent provisional contract of `mac_app` comparison traces.
- **Closest rivals.** (1) `naive_point_match`: the live `mac_app/session.py` rule (`MAX_LAG=1.6 s`).
  (2) `raw_interval_support`: Item 381's unmodified `support.interval` (`back=20 s`, `ahead=5 s`,
  `max_gap=35 s`, half-range `<= 2.0 BPM`). Both are evaluated identically on the same seeded
  synthetic suite alongside two stricter offline steady gates.
- **Value.** If a conservative offline gate meets both safety (`<= 2%` wrong > 2 BPM) and yield
  (`>= 85%` on steady 5 s workouts) with explicit non-silent status tags, Mirror has an audited,
  zero-dependency annotator ready for `mac_app` comparison traces on steady workout segments while
  keeping changing segments and real-device look-back calibration cleanly gated. If no policy
  clears both bars, offline Watch pairing must remain blocked until real chest-strap calibration
  narrows the look-back interval.
- **Decisive evidence.** Seeded synthetic evaluation comparing four competing policies across
  steady 5 s workout segments, post-activity seated recoveries, sudden HR ramps/steps, 30 s
  desk-mode streams, unknown look-back durations (5 s to 60 s), Apple's published reading errors
  (`SITTING` and `MOVING`), adversarial breathing/burst/correlated-noise stress cases, provenance
  and clock-staleness fault injection, and 12-hour session runtime.
- **Decision and bounds.** Live clock code (`experiments/clock/`), `mac_app/`, and Watch apps
  remain untouched. Implementation is pure Python 3.9+ standard library under
  `experiments/support/`. Synthetic pulse and published Apple error figures only; real Watch
  behavior still requires a consented chest-strap calibration session before dropping provisional
  warnings.

### Locked competing policies

Every policy evaluates 20 s windows `[start, end]` and emits one explicit non-silent per-window
status tag (`steady_provisional`, `withheld_unverified_source`, `withheld_stale_clock`,
`withheld_insufficient_context`, `withheld_sparse_cadence`, or `withheld_transient_hr`). Existing
rows and live `watch` fields in `mac_app` comparison traces are never silently dropped or
overwritten; offline annotations attach alongside under `watch_steady_gate` with `provisional=True`.

| Policy | Provenance & clock gates | Cadence & span | Steadiness rule | Label estimator |
|---|---|---|---|---|
| `naive_point_match` | None (mirrors `mac_app/session.py`) | Reading in `(end - 1.6, end]` | None | Matched reading BPM |
| `raw_interval_support` | None (mirrors Item 381 `support.interval`) | `[-5, +20]` s, `max_gap <= 35 s` | Interval half-range `<= 2.0 BPM` | `(low + high) / 2` |
| `steady_workout_interval` | Verified workout source (`workout_relay`, `workout_csv`); `clock_status == "ok"`, uncertainty `<= 1.0 s`, age `<= 300 s` | `[-5, +20]` s, `>= 6` readings, `max_gap <= 12 s`, `median_gap <= 7.5 s` | Interval half-range `<= 1.65 BPM`, `\|slope\| <= 0.11 BPM/s`, sample std `<= 3.5 BPM` | `(low + high) / 2` |
| `conservative_bracket_gate` | Same verified source & fresh clock gates | Two-sided bracket `[start - 25, end + 35]` s (`>= 12` readings; `>= 3` pre, `>= 3` core, `>= 5` post), `max_gap <= 12 s`, `median_gap <= 7.5 s` | Interval half-range (`[-5, +20]` s) `<= 1.75 BPM`, full-bracket `\|slope\| <= 0.055 BPM/s`, `\|pre - post\| <= 2.8 BPM`, `\|pre - core\| <= 3.2 BPM`, `\|post - core\| <= 3.0 BPM`, bracket std `<= 3.3 BPM` | Full-bracket mean clamped to `[low, high]` |

### Locked synthetic scenario suite and pass/fail gates

All error rates are measured against true window mean BPM (`> 2.0 BPM` primary, `> 5.0 BPM` severe).
Published Apple reading error uses Table 2 of the 2024 paper: `SITTING` (`sigma = 2.149 BPM`, 98%
within 5 BPM) and `MOVING` (`sigma = 2.950 BPM`, 91% within 5 BPM).

| Suite | Scenarios |
|---|---|
| S1 Steady workout | Steady 70 BPM, 5 s cadence + jitter, 5 allowed supports (`0`, `5`, `8`, `20 s before`, `5 s after`), `SITTING` (primary) and `MOVING` (sensitivity) reading error; interior and full-block yields |
| S2 Seated recoveries | `recovery(70, 40, tau)` for `tau in (30, 60, 120)` s, 2-minute post-sit transition (`t = 20..120 s`), 5 s workout cadence, 5 allowed supports, noiseless and `SITTING` error |
| S3 Sudden HR ramps & steps | `ramp(70, slope, 60)` (`0.1`, `0.3`, `1.0 BPM/s`) and `stairs(70, [(0, step)])` (`5`, `10`, `20 BPM`), 5 s workout cadence, 5 allowed supports, noiseless and `SITTING` error |
| S4 30 s desk mode | Steady 70 BPM and `recovery(70, 40, 60)` sampled every 30 s + jitter, `SITTING` error, with valid source/clock metadata so cadence alone must abstain |
| S5 Look-back sensitivity | Unknown look-backs `5, 8, 15, 20, 30, 45, 60 s before` on recoveries and ramps, noiseless and `SITTING` error |
| S6 Error sensitivity & stress | `sigma = 0`, `SITTING`, `MOVING`, plus AR(1) persistent error (`rho = 0.7`, `sigma = 2.149 BPM`), 5 s breathing aliasing (`±5 BPM`), and 4 s / 10 s 20 BPM bursts |
| S7 Transparency & fault injection | Unverified/typed sources, stale/unbounded clocks, mixed camera-withheld rows, existing live `watch` fields, and causal arrival invariance on `mac_app` schema v1 traces |
| S8 12-hour runtime | 43,200 overlapping 1 Hz windows and 2,160 non-overlapping 20 s windows with 8,640 5 s readings |

**Locked pass/fail thresholds (gates):**

- **Gate A (Safety):** `<= 2.0%` wrong-label rate (`> 2.0 BPM`) among labelled (`steady_provisional`)
  windows across each of S2 (post-activity seated recoveries), S3 (sudden HR ramps & steps), and S4
  (30 s desk-mode streams), as well as pooled across S2–S4, under allowed supports (`[-5, +20]` s)
  and `SITTING` reading error.
- **Gate B (Steady yield):** `>= 85.0%` steady-state yield (`steady_provisional`) on interior windows
  of true steady 5 s workout segments (S1, `SITTING` error), with `<= 2.0%` wrong-label rate on
  those steady windows.
- **Gate C (Desk-mode abstention):** `>= 99.0%` abstention (tagged `withheld_sparse_cadence`) on S4
  30 s desk-mode streams even when source and clock metadata are marked valid.
- **Gate D (Transparency):** Zero silent row drops, zero silent relabeling of live `watch` fields,
  100% explicit status tags on unverified source (`withheld_unverified_source`) and stale clock
  (`withheld_stale_clock`), and zero retroactive label changes after trailing context arrives.
- **Gate E (Runtime):** Pure-stdlib processing of a 12-hour session (`43,200` 1 Hz windows) under
  `10.0 s` on a single core.

### Locked predictions (before running benchmarks)

1. `naive_point_match` will fail Gates A, B (steady wrong-label ~35% under `SITTING` error), and C.
2. `raw_interval_support` will pass Gate B (~97% steady yield, ~1% wrong) but fail Gate A (~4% wrong
   on noisy recoveries) and Gate C (accepting ~74% of 30 s desk-mode windows at ~10% wrong).
3. `steady_workout_interval` will pass Gates B (~88–92% steady yield), C (100% desk-mode
   abstention), D, and E, and cut recovery/ramp wrong-label rates sharply relative to raw interval
   support, but may still approach or slightly exceed 2% wrong on noisy slow recoveries (`tau=120 s`)
   because a 45 s span has slope standard error `~0.056 BPM/s`.
4. `conservative_bracket_gate` will pass all five gates (A–E): `<= 1.0%` wrong-label rate across
   S1–S4 (near 0% severe `> 5 BPM` errors), `~86–92%` interior steady yield, and 100% desk-mode
   abstention, at the cost of `~60 s` of edge abstention per isolated steady block (`25 s` pre +
   `35 s` post).
5. Beyond the documented 20 s look-back (45–60 s), `conservative_bracket_gate` will still outperform
   all rivals thanks to its 35 s post-bracket, but wrong-label rates on sharp ramps/recoveries will
   rise above 2% at 60 s look-back — confirming that a real chest-strap calibration session remains
   mandatory to bound the actual Watch look-back.
6. Persistent correlated reading error (`rho = 0.7`), 5 s aliased breathing under instantaneous
   sampling, and 4 s inter-sample bursts will remain unblocked limits and must stay disclosed in
   provisional uncertainty strings.

### Results across the four locked policies

All numbers below come from `experiments/support/steady_gate_results.json` (pure Python 3.9.6
stdlib, seeded deterministic runs, Apple's published `SITTING` error `sigma = 2.149 BPM` unless
noted).

| Metric | `naive_point_match` | `raw_interval_support` | `steady_workout_interval` | `conservative_bracket_gate` |
|---|---:|---:|---:|---:|
| S1 Steady 5 s interior yield (`SITTING`) | 37.42% | 97.61% | 89.63% | **88.45%** |
| S1 Steady 5 s wrong >2 BPM (>5 BPM) | 35.84% (2.03%) | 0.71% (0.00%) | 0.71% (0.00%) | **0.03% (0.00%)** |
| S1 Isolated 5-min steady block yield | 20.06% | 87.44% | 80.66% | **69.04%** |
| S2 Seated recoveries wrong >2 BPM (>5 BPM) | 50.76% (10.75%) | 4.12% (0.00%) | 3.43% (0.00%) | **0.00% (0.00%)** |
| S3 Sudden ramps & steps wrong >2 BPM (>5 BPM) | 43.01% (10.30%) | 1.41% (0.00%) | 1.05% (0.00%) | **0.27% (0.00%)** |
| S4 30 s desk-mode abstention (wrong >2 BPM) | 96.22% (33.22%) | 63.71% (11.36%) | **100.00% (0.00%)** | **100.00% (0.00%)** |
| Pooled S2–S4 wrong >2 BPM (>5 BPM) | 45.69% (10.26%) | 2.70% (0.00%) | 1.36% (0.00%) | **0.26% (0.00%)** |
| Worst error across S2–S4 (BPM) | 21.77 | 4.92 | 3.87 | **2.45** |
| S8 12-hour runtime, 43,200 1 Hz windows (20 s grid) | 0.255 s (0.035 s) | 1.023 s (0.115 s) | 0.740 s (0.076 s) | **0.770 s (0.065 s)** |
| **Gates A / B / C / D / E** | F / F / F / F / P | F / P / F / F / P | F / P / P / P / P | **P / P / P / P / P** |

- **Why `steady_workout_interval` failed Gate A.** Even with 100% desk-mode abstention and
  `1.36%` pooled S2–S4 wrong rate, its 45 s slope estimator (`SE ≈ 0.056 BPM/s`) let noisy slow
  recoveries slip through: `4.87%` wrong >2 BPM at `tau = 60 s` and `10.93%` at `tau = 120 s`
  (`3.43%` pooled across S2). The two-sided 80 s bracket (`SE ≈ 0.023 BPM/s`) eliminated those
  false accepts (`0 / 1,297` wrong across S2, `0 / 0` accepted during still-falling `tau = 120 s`).
- **Look-back duration sensitivity (S5, 5 s to 60 s, `SITTING` error):**

| True Watch support | `naive_point_match` (>2 / >5) | `raw_interval_support` (>2 / >5) | `steady_workout_interval` (>2 / >5) | `conservative_bracket_gate` (>2 / >5) |
|---|---:|---:|---:|---:|
| `5 s before` | 51.49% / 14.51% | 0.87% / 0.00% | 0.65% / 0.00% | **0.00% / 0.00%** |
| `8 s before` | 48.59% / 10.22% | 1.13% / 0.00% | 0.90% / 0.00% | **0.00% / 0.00%** |
| `15 s before` | 38.35% / 3.19% | 0.49% / 0.00% | 0.28% / 0.00% | **0.00% / 0.00%** |
| `20 s before` | 34.68% / 1.70% | 1.93% / 0.00% | 1.72% / 0.00% | **0.00% / 0.00%** |
| `30 s before` | 49.28% / 10.57% | 3.63% / 0.00% | 2.23% / 0.00% | **0.08% / 0.00%** |
| `45 s before` | 65.25% / 29.21% | 14.41% / 0.12% | 7.90% / 0.00% | **0.00% / 0.00%** |
| `60 s before` | 76.59% / 48.97% | 27.00% / 1.84% | 16.04% / 1.05% | **0.43% / 0.00%** |
| *Post-lock stress: `5 s, dated 40 s late` (noiseless)* | 77.93% / 67.27% | 56.28% / 42.42% | 54.19% / 41.19% | **39.25% / 11.78%** |
| *Post-lock stress: `5 s, dated 60 s late` (noiseless)* | 86.79% / 80.93% | 79.29% / 70.87% | 78.74% / 69.94% | **78.07% / 65.40%** |

- **Reading-error sensitivity (S1/S6):** Under Apple's `MOVING` error (`sigma = 2.950 BPM`, 91%
  within 5 BPM), `conservative_bracket_gate` fails safe on steady 5 s segments (`0.71%` wrong >2 BPM,
  `0.00%` >5 BPM) while yield drops from `88.45%` to `54.29%`. Under persistent correlated error
  (`AR(1)`, `rho = 0.7`, `sigma = 2.149 BPM`), averaging loses power and wrong >2 BPM rises to
  `9.00%` (`62.02%` yield; `16.59%` for `raw_interval_support`).
- **Prediction scorecard & post-lock additions.** Predictions 1, 2, 3, 4, and 6 held. Prediction 5
  was refined by the data: for trailing-average look-backs up to `60 s before`, readings begin
  drifting immediately at onset so `conservative_bracket_gate` stayed at `0.43%` wrong >2 BPM
  instead of crossing 2%; however, an added post-lock stress test of *pure publication delay*
  (`5 s, dated 40 s` and `60 s late`, within Bent 2020's range) broke the 35 s post-bracket at
  `39.25%` and `78.07%` wrong >2 BPM (worst `12.0` and `29.98 BPM`). No locked threshold or gate
  was modified after the lock.

### Remaining limits

- **Real chest-strap calibration is still required.** Synthetic tests cannot bound the actual
  Watch look-back or publication delay on shipped hardware; a pure delay `>= 40 s` defeats the
  35 s post-bracket. Run one consented chest-strap session (Item 381: 8–12 seated recoveries,
  25–35 min) before removing provisional labels or relying on Watch pairs during HR changes.
- **Persistent reading bias (`AR(1)`), 5 s breathing aliasing, and 4 s bursts** still bypass all
  four policies (`9.00%`, `100%` under instantaneous 5 s sampling, and `18.81%` wrong >2 BPM).
- **Offline latency & short-segment edge cost.** `conservative_bracket_gate` requires `25 s` of
  pre-window and `35 s` of post-window workout readings (`~60 s` of edge abstention per isolated
  steady block, lowering isolated 5-minute block yield from `88.45%` to `69.04%`).
- **Moving-mode noise lowers yield.** Higher independent error (`MOVING`, `sigma = 2.950 BPM`)
  reduces steady yield to `54.29%` (safe abstention, not mislabeling).

### Integration contract for `mac_app` comparison traces (`5ba3b0e`)

`experiments/support/steady_gate.py` exposes `annotate_comparison_trace(trace, samples, *, policy="conservative_bracket_gate", source="unverified", clock=None, origin_s=0.0, config=None)`:

- **Input:** A `mac_app/comparison.py` `schema_version == 1` dict plus dated `WatchSample(timestamp_s, bpm, source)` readings (`origin_s` shifts epoch seconds onto the trace's relative `start_s`/`end_s` axis).
- **Fail-closed defaults:** Calling with default `source="unverified"` or `clock=None` (matching current `mac_app` traces that lack workout-mode provenance and verified clock sync) emits `withheld_unverified_source` or `withheld_stale_clock` on every row rather than silently promoting unverified pairs.
- **Zero silent drops or relabeling:** Input `trace` is never mutated. Output `windows` has exact 1-to-1 length and ordering with input `windows`; existing `status`, `reasons`, `camera_bpm`, `quality`, and live `watch` fields stay intact.
- **Per-window sibling payload (`row["watch_steady_gate"]`):** Explicit `status` (`steady_provisional`, `withheld_unverified_source`, `withheld_stale_clock`, `withheld_insufficient_context`, `withheld_sparse_cadence`, or `withheld_transient_hr`), `reasons`, `label_bpm` (`None` unless `steady_provisional`), `interval_low_bpm`, `interval_high_bpm`, `provisional: true`, `uncertainty`, `sample_count`, `max_gap_s`, `median_gap_s`, `slope_bpm_s`, `spread_bpm`, `source`, `clock_status`, `camera_minus_steady_bpm`, and `live_watch_minus_steady_bpm`. Top-level `watch_steady_gate_meta` records policy, config, status counts, `provisional: true`, and `calibration_note`. Output is strictly finite (`json.dumps(..., allow_nan=False)`).

### Reproduce the steady-gate benchmark

Python 3.9+, standard library only:

```sh
cd experiments/support
python3 -m unittest discover -v      # 49 tests (27 Item 381 + 22 steady-gate)
python3 evaluate_steady_gate.py      # writes steady_gate_results.json (~35-45 s)
```

## Multi-source wearable cadence, deduplication, and delayed session correlation

**Decision: adopt `stratified_tiered_correlator` as the multi-source wearable correlation and
deduplication policy for `mirrxor.com` delayed `[session_start, session_end]` correlation; keep all
labels provisional until real simultaneous Apple Watch + Oura Ring hardware verification against an
ECG chest strap.** Locked at `460e72f` before any code or benchmarks, then evaluated in
`experiments/support/multisource/correlator.py` and
`experiments/support/multisource/evaluate_multisource.py` (results in
`experiments/support/multisource/results.json`). Live Mac/Watch apps, `experiments/clock/`,
`experiments/support/steady_gate.py`, and all prior results above remain untouched. All new
benchmark code uses pure Python 3.9+ standard library only, single-threaded, with zero external
network calls, no participant data, and no physical devices.

### Decision record

- **Claim and gap.** The steady-state Watch gate (`2d04dd0`) audited single-source Apple Watch 5 s
  workout and 30 s desk streams on 20 s camera windows. Real `mirrxor.com` users frequently wear
  an Apple Watch and an Oura Ring simultaneously—both writing heart-rate samples into the same
  Apple Health (`HKQuantityTypeIdentifierHeartRate`) or Google Health Connect (`HeartRateRecord`)
  store with different cadences (Watch 5 s workout or 30 s desk vs. Oura 60 s workout or ~300 s
  daytime), different undocumented averaging windows, 1–4 BPM inter-device optical offsets,
  overlapping duplicate exports, and delayed cloud sync arrival minutes to hours after a 5-minute
  Mirror recording ends. It is currently unmeasured how severely naive mixed-stream merging
  inflates window and session label error, whether applying `conservative_bracket_gate` directly to
  an unstratified mixed Health store stream still degrades accuracy/yield, and what exact
  non-silent status contract separates window-eligible 5 s Watch workout streams from coarse
  `>= 30 s` / `>= 60 s` / `300 s` streams (such as Oura daytime) during delayed
  `[session_start, session_end]` correlation.
- **Hypotheses.**
  - **H1 (Naive merge inflation):** Naively merging Apple Watch (5 s) and Oura Ring (300 s daytime
    or 60 s workout) from a shared Apple Health / Health Connect export without `source`
    provenance stratification materially inflates label error (MAE, >2 BPM, and >5 BPM rates) on
    Oura-coincident windows, Watch-dropout windows, and transient recoveries, and silently flips
    settled labels when delayed Oura cloud records arrive after session end.
  - **H2 (Unstratified bracket vulnerability):** Even the locked `conservative_bracket_gate`
    suffers measurable error inflation and steady-yield loss when fed an unstratified mixed
    Watch + Oura stream (1–4 BPM offset), and fails closed-provenance transparency when export
    provenance is stripped or staggered sync arrives late.
  - **H3 (Stratified provenance invariance):** Stratifying Health store records by `source_id`,
    deduplicating exact record replays, withholding unseparated/conflicting mixed exports
    (`withheld_mixed_sources`), and gating delayed cloud arrival (`withheld_pending_sync`) restores
    exact `0.000 BPM` error inflation and `0.0%` yield loss on mixed Watch 5 s + Oura exports while
    holding 20 s window wrong-label rate `<= 2.0%` (>2 BPM) and `0.0%` coarse promotion across all
    four device modes.
  - **H4 (Coarse session-mean-only boundary):** For `>= 30 s` / `>= 60 s` / `300 s` single-source
    streams (Watch 30 s desk, Oura 60 s workout, Oura 300 s daytime), withholding all 20 s window
    labels (`withheld_sparse_cadence`) while emitting an explicit session-level
    `coarse_session_mean_only` tag (`window_labels_eligible: false`) provides honest coarse context
    for steady sessions—catching post-walk transients via `withheld_transient_hr` on multi-sample
    streams (`30 s`, `60 s`)—while exposing that single-sample Oura 300 s daytime cannot verify
    intra-session steadiness and retains high single-reading noise and transient error.
- **Closest rivals.** Four competing multi-source correlation policies evaluated identically on the
  same seeded synthetic suite (`naive_mixed_merge`, `unstratified_steady_bracket`,
  `source_stratified_steady_bracket`, and `stratified_tiered_correlator`).
- **Value.** Produces concrete, audited multi-source deduplication rules, exact error-inflation
  numbers, and an unambiguous non-silent status tag specification for `mirrxor.com` delayed
  `[session_start, session_end]` correlation before integrating Apple Health, Health Connect, or
  Oura Cloud v2 imports.
- **Bounds.** Synthetic pulse histories, published Apple reading-error distributions (`SITTING`
  `sigma = 2.149 BPM`, `MOVING` `sigma = 2.950 BPM`), documented Watch/Oura cadences, and modeled
  1–4 BPM inter-device offsets only. Real Oura Ring + Apple Watch simultaneous hardware validation
  alongside an ECG chest strap remains mandatory before removing `provisional: true` tags.

### Locked non-silent status contract for `mirrxor.com` `[session_start, session_end]` correlation

Every 20 s window decision and every `[session_start, session_end]` session decision emits exactly
one explicit status tag (zero silent drops, zero silent relabeling, strictly finite JSON):

| Status tag | Scope | Meaning & `mirrxor.com` contract |
|---|---|---|
| `steady_window_provisional` | 20 s window & session | Verified single fine-cadence workout source (`median_gap <= 7.5 s`, `max_gap <= 12 s`) passing conservative two-sided steady bracket; `provisional: true` until chest-strap calibration |
| `coarse_session_mean_only` | Session only (`window_labels_eligible: false`) | Verified single coarse source (`>= 30 s` desk, `>= 60 s` Oura workout, or `300 s` Oura daytime) with `>= 1` sample in `[session_start, session_end]`; multi-sample (`n >= 3`) streams must pass intra-session steadiness, while `n < 3` (e.g. Oura 300 s) sets `steadiness_verified: false` with explicit disclosure |
| `withheld_pending_sync` | Window & session | Evaluation time `as_of_s` precedes sync settlement horizon for expected delayed cloud/Health store arrival; prevents premature empty/partial labels that would silently flip later |
| `withheld_mixed_sources` | Window & session | Unseparated mixed Health store export (missing/generic store `source_id`), cross-source same-timestamp collision without provenance, or same-tier verified sources disagreeing by `> 2.0 BPM` |
| `withheld_unverified_source` | Window & session | Missing/unknown provenance or same-source conflicting duplicate timestamps with distinct BPM values |
| `withheld_stale_clock` | Window & session | Clock status `!= "ok"`, uncertainty `> 1.0 s`, or sync age `> 300 s` |
| `withheld_sparse_cadence` | Window (and fine-only session) | Measured cadence too sparse for 20 s window bracket (`apple_watch_desk_30s`, `oura_ring_workout_60s`, `oura_ring_daytime_300s`, or workout gaps `> 12 s`) |
| `withheld_transient_hr` | Window & session | Changing HR detected by conservative two-sided window bracket or multi-sample coarse session steadiness gate (`|slope| > 0.032 BPM/s`, `std > 3.8 BPM`, `|half_diff| > 4.8 BPM`, or `range > 12.0 BPM`) |
| `withheld_insufficient_context` | Window & session | Sync settled, but pre/post bracket context is missing at stream edges or 0 readings fell inside `[session_start, session_end]` |

### Locked competing multi-source correlation policies

| Policy | Provenance & dedup | 20 s window-level rule | `[session_start, session_end]` session-level rule |
|---|---|---|---|
| `naive_mixed_merge` | None; pools all records chronologically across sources without filtering `source_id` or sync settlement | Mean of merged samples in `[w_start, w_end]`, else nearest merged sample in session (`<= 150 s`), emitted as `steady_window_provisional` | Arithmetic mean of all merged samples in `[session_start, session_end]` |
| `unstratified_steady_bracket` | None; passes pooled Health store stream directly into `conservative_bracket_gate` | Runs locked two-sided steady bracket on merged stream without separating sources or checking sync settlement | Session summary only when merged stream produces `>= 1` accepted window (no coarse-tier separation) |
| `source_stratified_steady_bracket` | Stratifies by `source_id`, deduplicates exact record replays, enforces `withheld_pending_sync` and `withheld_mixed_sources` on unseparated/conflicting exports | Selects strictly highest verified fine-cadence workout source (`Tier 1`) and runs locked two-sided steady bracket -> `steady_window_provisional`; withholds all coarse `>= 30 s` / `>= 60 s` / `300 s` streams (`withheld_sparse_cadence`) | Session summary from verified fine-cadence steady windows only; withholds coarse-only sessions (`withheld_sparse_cadence`) |
| `stratified_tiered_correlator` | Same strict stratification, exact dedup, sync settlement (`withheld_pending_sync`), and `withheld_mixed_sources` guard | Identical strict window-level contract to `source_stratified_steady_bracket` (`steady_window_provisional` for verified 5 s workout only; `withheld_sparse_cadence` for all coarse streams) | Tiered session label: `steady_window_provisional` if verified Tier 1 5 s workout qualifies; else `coarse_session_mean_only` (`window_labels_eligible: false`) for highest qualifying verified coarse tier (`Tier 2a` 30 s desk > `Tier 2b` 60 s Oura workout > `Tier 3` 300 s Oura daytime), gated by multi-sample intra-session steadiness (`n >= 3`) or tagged `steadiness_verified: false` (`n < 3`) |

### Locked synthetic scenarios and pass/fail gates

All benchmarks run single-threaded (`OMP_NUM_THREADS=1`, peak RSS `< 500 MB`) on deterministic
seeded streams over 5-minute sessions `[0, 300]` s (20 s windows at 1 Hz / 20 s grid) with Apple's
published `SITTING` reading error (`sigma = 2.149 BPM`) unless noted:

| Suite | Scenarios |
|---|---|
| M1 Clean steady sitting | Steady `70 BPM` across all 4 single-source device modes: `apple_watch_workout_5s` (5 s ± 0.4 s, `ALLOWED` supports), `apple_watch_desk_30s` (30 s ± 0.5 s, `ALLOWED`), `oura_ring_workout_60s` (60 s ± 1.0 s, 10/30/60 s supports), `oura_ring_daytime_300s` (300 s ± 15 s, 15% missed-window dropout, 60 s support) |
| M2 Seated recovery & transients | `recovery(70, 40, tau)` (`tau in {30, 60, 120}` s), `ramp(70, 0.3, 60)`, and `stairs(70, [(60, 15)])` across all 4 device modes (`SITTING` error and noiseless) |
| M3 Mixed Watch 5 s + Oura Apple Health / Health Connect export | Simultaneous Watch 5 s workout + Oura 300 s daytime (and Oura 60 s workout) with inter-device offset `delta in {1, 2, 3, 4} BPM`: (M3a) steady sitting, (M3b) seated recovery, (M3c) Watch 5 s with 20 s motion dropout + Oura 300 s and Watch 5 s + Oura 60 s, (M3d) provenance-stripped mixed export, exact-duplicate replay, and same-tier conflict |
| M4 Mixed Watch 30 s desk + Oura export | Simultaneous Watch 30 s desk + Oura 300 s daytime (and Oura 60 s workout) with 1–4 BPM offset under steady sitting and recovery |
| M5 Delayed cloud sync arrival | Progressive evaluation checkpoints `as_of_s in {300, 315, 340, 390, 600, 1800, 3600}` s with Watch 5 s arriving at 15–45 s lag and Oura Cloud arriving at 600–1800 s lag; audits `withheld_pending_sync` and zero retroactive label flips on staggered arrival |
| M6 Dedup, fault injection & transparency | Exact duplicate replay dedup, same-source timestamp conflict, cross-source same-timestamp separation, stale clock, unverified source, non-finite BPM filtering, zero silent row drops, and `allow_nan=False` JSON cleanliness |
| M7 Single-threaded runtime & RSS | 100 5-minute mixed Watch + Oura sessions (28,100 1 Hz windows), measuring wall-clock seconds and `ru_maxrss` peak memory |

**Locked pass/fail gates (M-A through M-F):**

- **Gate M-A (Window safety):** Among windows tagged `steady_window_provisional`, wrong-label rate
  `> 2.0 BPM <= 2.0%` and `> 5.0 BPM <= 0.1%` across M1, M2, M3a/b/c, and M4.
- **Gate M-B (Zero coarse window promotion):** `0.0%` of 20 s windows from `apple_watch_desk_30s`,
  `oura_ring_workout_60s`, or `oura_ring_daytime_300s` emitted as `steady_window_provisional`.
- **Gate M-C (Watch 5 s yield & zero mixed-source inflation):** On M1 Watch 5 s interior steady
  windows, `>= 85.0%` yield and `<= 2.0%` wrong `> 2.0 BPM`; on M3a mixed Watch 5 s + Oura 300 s
  (1–4 BPM offset, provenance preserved), exact `0.000 BPM` error inflation and `0.0%` yield drop
  relative to Watch 5 s alone.
- **Gate M-D (Coarse session-mean-only coverage & transient guard):** On M1 steady 300 s sessions,
  `coarse_session_mean_only` (`window_labels_eligible: false`) covers `>= 90%` of Watch 30 s desk
  (`<= 2.0%` wrong >2 BPM), `>= 85%` of Oura 60 s workout (`<= 5.0%` wrong >2 BPM, `<= 0.5%` >5 BPM),
  and `100%` of Oura 300 s daytime sessions having `>= 1` sample (with `steadiness_verified: false`
  when `n < 3`); on M2 transient sessions, `>= 90%` of Watch 30 s desk and Oura 60 s workout
  sessions are withheld as `withheld_transient_hr` (holding accepted wrong `> 5.0 BPM <= 1.0%`).
- **Gate M-E (Delayed sync stability & provenance transparency):** `100%` `withheld_pending_sync`
  before settlement, `0` retroactive label flips when delayed Oura samples arrive after Watch 5 s
  settles, `100%` `withheld_mixed_sources` on provenance-stripped mixed exports and same-tier
  conflicts, `100%` exact-duplicate dedup, and `0` silent drops or mutations.
- **Gate M-F (Single-threaded resource cap):** M7 wall-clock `< 5.0 s` and peak RSS `< 500 MB`.

### Locked predictions (before running benchmarks)

1. `naive_mixed_merge` will fail Gates M-A, M-B, M-C, M-D, and M-E: on single-sample Oura 300 s
   daytime it will emit ~35% wrong >2 BPM window labels even during clean steady sitting and
   ~60–85% wrong >2 BPM (~40–65% >5 BPM) during post-walk recovery; mixing Watch 5 s + Oura 300 s
   or Oura 60 s (1–4 BPM offset) will inflate error on Oura-coincident, Watch-dropout, and recovery
   windows; and staggered Oura arrival will silently flip previously computed Watch 5 s labels.
2. `unstratified_steady_bracket` will pass Gates M-B and M-F but fail Gates M-C, M-D, and M-E:
   unstratified Oura 300 s (+1 to +4 BPM) samples landing inside 80 s brackets will inflate error
   and depress Watch 5 s steady yield on Oura-hit windows (and even more severely for Watch 5 s +
   Oura 60 s), while late Oura arrival will retroactively flip settled Watch 5 s bracket decisions.
3. `source_stratified_steady_bracket` will pass Gates M-A, M-B, M-C, M-E, and M-F with exact
   `0.000 BPM` mixed-source error inflation and `0` retroactive sync flips, but fail Gate M-D
   because it yields `0%` coarse session coverage for Watch 30 s desk and Oura-only users.
4. `stratified_tiered_correlator` will pass all six gates (M-A through M-F), matching
   `source_stratified_steady_bracket`'s exact 20 s window safety and mixed-source invariance while
   delivering honest `coarse_session_mean_only` session coverage on steady Watch 30 s desk
   (`< 1%` wrong >2 BPM), steady Oura 60 s workout (`~3–4%` >2 BPM, `~0%` >5 BPM), and Oura 300 s
   daytime (`~35%` >2 BPM single-sample noise, explicitly flagged `steadiness_verified: false`), and
   withholding `>= 90%` of transient Watch 30 s / Oura 60 s sessions via `withheld_transient_hr`.
5. Single-sample Oura 300 s daytime under transient HR (M2) will remain an unblocked physical
   limit (`~60–85%` >2 BPM and `~40–65%` >5 BPM session-mean error), proving that `mirrxor.com`
   must never display Oura daytime readings as steady ground truth or window-level labels.

### Results across the four locked policies

All numbers below come from `experiments/support/multisource/results.json` (pure Python 3.9.6
stdlib, strictly single-threaded `OMP_NUM_THREADS=1`, peak RSS `23.84 MB`, Apple's published
`SITTING` reading error `sigma = 2.149 BPM`).

#### 1. Gate scorecard and delayed-sync stability (M5, M6, M7)

| Metric | `naive_mixed_merge` | `unstratified_steady_bracket` | `source_stratified_steady_bracket` | `stratified_tiered_correlator` |
|---|---:|---:|---:|---:|
| M5 Pre-ready `withheld_pending_sync` rate (120 checks) | 0.00% | 0.00% | **100.00%** | **100.00%** |
| M5 Retroactive window / session flips on late Oura arrival | 159 / 120 | 306 / 152 | **0 / 0** | **0 / 0** |
| M5 Oura-only pending-then-settled rate | 0.00% | 0.00% | **100.00%** | **100.00%** |
| M3d Provenance-stripped mixed export -> `withheld_mixed_sources` | No | No | **Yes (100%)** | **Yes (100%)** |
| M3d Same-tier conflict -> `withheld_mixed_sources` | No (0 win) | No (0 win) | **Yes (14 win)** | **Yes (14 win)** |
| M3d Exact duplicate replay removed (of 20) | 20 | 20 | **20** | **20** |
| M7 100 × 5-min mixed sessions (28,100 1 Hz windows) | 0.104 s | 0.548 s | 0.550 s | **0.578 s** (5.78 ms/sess) |
| M7 Peak RSS (single-threaded) | 23.84 MB | 23.84 MB | 23.84 MB | **23.84 MB** |
| **Gates M-A / M-B / M-C / M-D / M-E / M-F** | F/F/F/F/F/P | P/P/F/F/F/P | P/P/P/F/P/P | **P/P/P/P/P/P** |

#### 2. Wrong-label rate (`>2 BPM` / `>5 BPM`) and coverage across all four device modes (M1 steady vs M2 changing HR)

**20 s window granularity (`steady_window_provisional`):**

| Device mode | Condition | `naive_mixed_merge` cov (`>2` / `>5` / worst) | `stratified_tiered_correlator` cov (`>2` / `>5` / worst) | Window status under `stratified_tiered_correlator` |
|---|---|---:|---:|---|
| Apple Watch 5 s workout | Steady (M1) | 100.00% (5.63% / 0.00% / 3.88) | **88.50% (0.04% / 0.00% / 2.32)** | `steady_window_provisional` / `withheld_transient_hr` |
| Apple Watch 5 s workout | Changing (M2) | 100.00% (13.13% / 1.27% / 8.85) | **50.47% (0.00% / 0.00% / 1.70)** | Late steady windows only; early `withheld_transient_hr` |
| Apple Watch 30 s desk | Steady (M1) | 100.00% (34.43% / 1.60% / 8.21) | **0.00% (0.00% / 0.00% / —)** | 100% `withheld_sparse_cadence` |
| Apple Watch 30 s desk | Changing (M2) | 100.00% (43.53% / 7.47% / 19.21) | **0.00% (0.00% / 0.00% / —)** | 100% `withheld_sparse_cadence` |
| Oura Ring 60 s workout | Steady (M1) | 100.00% (35.30% / 1.63% / 6.67) | **0.00% (0.00% / 0.00% / —)** | 100% `withheld_sparse_cadence` |
| Oura Ring 60 s workout | Changing (M2) | 100.00% (52.63% / 17.93% / 30.05) | **0.00% (0.00% / 0.00% / —)** | 100% `withheld_sparse_cadence` |
| Oura Ring 300 s daytime | Steady (M1) | 67.80% (35.00% / 2.36% / 7.17) | **0.00% (0.00% / 0.00% / —)** | `withheld_sparse_cadence` / `withheld_insufficient_context` |
| Oura Ring 300 s daytime | Changing (M2) | 65.83% (65.27% / 41.22% / 41.46) | **0.00% (0.00% / 0.00% / —)** | `withheld_sparse_cadence` / `withheld_insufficient_context` |

**`[session_start, session_end]` (300 s) session granularity:**

| Device mode | Condition | `naive_mixed_merge` cov (`>2` / `>5` / MAE) | `source_stratified_steady_bracket` cov | `stratified_tiered_correlator` cov (`>2` / `>5` / MAE) | Session tag under `stratified_tiered_correlator` |
|---|---|---:|---:|---:|---|
| Apple Watch 5 s workout | Steady (M1) | 100.00% (0.00% / 0.00% / 0.209) | 69.50% | **69.50% (0.00% / 0.00% / 0.212)** | `steady_window_provisional` (30.5% `withheld_transient_hr` at strict 15% window-fraction cap; 88.5% windows still labelled) |
| Apple Watch 5 s workout | Changing (M2) | 100.00% (0.50% / 0.00% / 0.485) | 0.00% | **0.00% (200/200 `withheld_transient_hr`)** | `withheld_transient_hr` (note: `unstratified_steady_bracket` averaged late-only windows and hit **68.34% >2 / 39.70% >5**, worst 12.12 BPM) |
| Apple Watch 30 s desk | Steady (M1) | 100.00% (0.50% / 0.00% / 0.489) | 0.00% | **100.00% (0.50% / 0.00% / 0.489)** | `coarse_session_mean_only` (`steadiness_verified: true`) |
| Apple Watch 30 s desk | Changing (M2) | 100.00% (11.50% / 0.00% / 0.966) | 0.00% | **1.50% (0.00% / 0.00% / 0.217)** | 98.50% (197/200) `withheld_transient_hr` |
| Oura Ring 60 s workout | Steady (M1) | 100.00% (3.50% / 0.00% / 0.777) | 0.00% | **98.50% (3.55% / 0.00% / 0.780)** | `coarse_session_mean_only` (`steadiness_verified: true`) |
| Oura Ring 60 s workout | Changing (M2) | 100.00% (48.50% / 10.00% / 2.294) | 0.00% | **1.50% (0.00% / 0.00% / 0.509)** | 98.50% (197/200) `withheld_transient_hr` |
| Oura Ring 300 s daytime | Steady (M1) | 89.00% (33.15% / 2.25% / 1.714) | 0.00% | **89.00% (33.15% / 2.25% / 1.714)** | `coarse_session_mean_only` (`steadiness_verified: false`; 11% `withheld_insufficient_context`) |
| Oura Ring 300 s daytime | Changing (M2) | 85.00% (77.06% / 48.82% / 6.961) | 0.00% | **85.00% (77.06% / 48.82% / 6.961)** | `coarse_session_mean_only` (`steadiness_verified: false`; unblocked single-sample limit, worst 37.74 BPM) |

#### 3. Error inflation when Apple Watch (5 s) and Oura Ring (300 s / 60 s) are naively mixed from Apple Health (M3, offsets +1 to +4 BPM)

| Mixed Apple Health scenario (20 s windows) | `naive_mixed_merge` (MAE / `>2` / `>5` / cov) | `unstratified_steady_bracket` (MAE / `>2` / cov) | `stratified_tiered_correlator` (MAE / `>2` / `>5` / cov) | Inflation vs clean Watch 5 s alone |
|---|---:|---:|---:|---|
| M3a Steady Watch 5 s + Oura 300 s (all windows) | 0.857 / 6.36% / 0.00% / 100% | 0.425 / 0.00% / 88.14% | **0.421 / 0.00% / 0.00% / 88.67%** | Naive: +0.0045 BPM, +0.17 pp `>2`; Unstrat bracket: +0.0036 BPM, −0.53 pp cov; **Stratified: exact 0.0000 BPM / 0.00 pp** |
| M3a Steady Watch 5 s + Oura 300 s (**Oura-in-20s-window hits**) | 0.857 / 6.67% / 0.00% / 100% | 0.449 / 0.00% / 87.08% | **0.437 / 0.00% / 0.00% / 90.83%** | Naive: **+0.0681 BPM MAE (+0.297 BPM at +4 BPM), +2.50 pp `>2`** (`1.96×` stratified MAE); Unstrat bracket: +0.0123 BPM, −1.98 pp cov on 80 s brackets (−4.17 pp at +4 BPM); **Stratified: exact 0.0000 BPM / 0.00 pp** |
| M3b Recovery (`tau=60 s`) Watch 5 s + Oura 300 s (all windows) | 1.199 / 16.62% / 1.25% / 100% | 0.442 / 0.11% / 39.33% | **0.441 / 0.10% / 0.00% / 39.92%** | Naive: +0.074 BPM MAE, +2.37 pp `>2`, `>5` up 50% (0.83%→1.25%); **Stratified: exact 0.0000 BPM** |
| M3b Recovery Watch 5 s + Oura 300 s (**Oura-in-20s-window hits**) | **2.477 / 58.13% / 8.12% / 100%** (worst 7.75) | 0.000 / 0.00% / 0.00% | **0.000 / 0.00% / 0.00% / 0.00%** (withheld) | Naive Oura 60 s lag + 1–4 BPM offset drives **58.13% `>2` and 8.12% `>5`**; Stratified withholds transient cleanly |
| M3c Watch 5 s (20 s wrist dropout) + Oura 300 s (**dropout window**) | **2.894 / 61.25% / 16.88% / 100%** (worst 7.93) | 0.000 / 0.00% / 0.00% (all-win cov falsely +2.17 pp) | **0.000 / 0.00% / 0.00% / 0.00%** (all-win cov exact 58.75%) | Naive grabs lone offset Oura sample (**61.25% `>2`, 16.88% `>5`**); Unstrat bracket falsely bridges adjacent brackets (+2.17 pp); **Stratified: exact invariance** |
| M3c Watch 5 s + Oura 60 s workout (all windows) | 0.872 / 6.62% / 0.00% / 100% | 0.447 / 0.00% / 88.12% | **0.434 / 0.00% / 0.00% / 88.67%** | Naive `2.01×` stratified MAE; Unstrat bracket +0.013 BPM, −0.55 pp cov; **Stratified: exact 0.0000 BPM / 0.00 pp** |

- **Mixed Watch 30 s desk + Oura 300 s (M4):** Under steady sitting, `stratified_tiered_correlator`
  selects verified `apple_watch_desk` (Tier 2a) over `oura_ring_daytime` (Tier 3), recording the
  inter-source offset in audit metadata and delivering `99.17%` `coarse_session_mean_only` session
  coverage with `0.00%` wrong `>2 BPM` (`0.540 BPM` MAE vs `naive_mixed_merge` `0.578 BPM` session
  MAE and `36.28%` wrong `>2 BPM` at window level). Under recovery, `stratified_tiered_correlator`
  withholds `100.00%` as `withheld_transient_hr` while `naive_mixed_merge` emits `46.50%` wrong
  `>2 BPM` (`9.56% >5 BPM`, worst `20.16 BPM`) at window level and `24.17%` wrong `>2 BPM` at
  session level.
- **Prediction scorecard.** All five locked predictions held without changing any locked gate or
  threshold. One notable empirical nuance: for Tier 1 Watch 5 s at the *session* level, the strict
  15% transient-window fraction cap (`>= 3` noisy windows out of 15) caused `30.5%` of steady M1
  sessions to be tagged `withheld_transient_hr` at session level even while `88.50%` of their
  individual 20 s windows cleanly received `steady_window_provisional` (`0.04%` wrong `>2 BPM`).
  Conversely, `unstratified_steady_bracket` revealed a sharp pitfall: averaging only the late
  steady windows of a post-walk recovery session as a session mean yielded `68.34%` wrong `>2 BPM`
  (`39.70%` >5 BPM, worst `12.12 BPM`), proving session-level steadiness must gate the full
  `[session_start, session_end]` span.

### Concrete UI and labeling rules for `mirrxor.com` `[session_start, session_end]` correlation

1. **Always ingest and preserve per-record `source_id` + `sample_id` + `store` provenance.**
   - Apple Health XML / HealthKit: map `(sourceName, device)` into distinct `source_id` values and
     preserve sample UUIDs for exact replay deduplication.
   - Google Health Connect: map `(metadata.dataOrigin.packageName, metadata.device)` and record UID.
   - Never collapse Apple Watch and Oura Ring records into a single generic `"apple_health"` or
     `"health_connect"` stream; if an uploaded export lacks per-device provenance, fail closed with
     **`withheld_mixed_sources`** and instruct the user to export with device metadata intact.
2. **Never trust declared cadence hints over empirical measured cadence.**
   - Compute `empirical_median_gap_s` and `empirical_max_gap_s` per stratified source stream. Only
     a verified workout source with empirical `median_gap <= 7.5 s` and `max_gap <= 12.0 s` across
     the conservative two-sided bracket (`[start - 25, end + 35]` s) qualifies for Tier 1
     **`steady_window_provisional`**.
3. **Render non-silent UI badges directly from the 9-tag contract (never drop rows or silently fall back):**
   - `steady_window_provisional`: Show per-20 s window wearable reference AND session mean with a
     **"Provisional (5 s Watch workout)"** badge and tooltip noting unpublished Watch look-back
     calibration is still required.
   - `coarse_session_mean_only` (`window_labels_eligible: false`): **Hide/lock 20 s window pairing**
     (mark each 20 s window `withheld_sparse_cadence`) and display ONLY a session-level card labeled
     **"Coarse session mean only"** showing device, sample count, and empirical cadence:
     - When `steadiness_verified: true` (`n >= 3`, e.g., Watch 30 s desk or Oura 60 s workout):
       note *"Steady multi-sample coarse average; not valid for 20 s window alignment."*
     - When `steadiness_verified: false` (`n < 3`, e.g., Oura 300 s daytime): display an explicit
       caution badge — *"Single-reading daytime context (~5 min cadence); HR stability during the
       recording cannot be verified and readings can differ from true session mean by >5 BPM during
       recovery or movement."*
   - `withheld_pending_sync`: Display **"Waiting for wearable sync"** until `as_of_s >= sync_settlement_s`
     (or until a verified Tier 1 5 s Watch stream has received its trailing `session_end + 35 s`
     bracket). Never display an empty "no data" or premature coarse Oura label before settlement
     that would silently flip once Watch HealthKit arrives.
   - `withheld_mixed_sources`: Display **"Multiple wearable sources could not be separated /
     disagreed (>2 BPM)"** with the detected source list and measured inter-source BPM offset.
   - `withheld_transient_hr`: Display **"Heart rate changing during session"** (at session level,
     while still allowing late settled 20 s Watch 5 s windows to display `steady_window_provisional`).
   - `withheld_sparse_cadence` / `withheld_stale_clock` / `withheld_unverified_source` /
     `withheld_insufficient_context`: Show the exact reason string from `reasons` so every withheld
     window and session is auditable.
4. **Disclose secondary sources in the audit drawer.** When both Apple Watch and Oura Ring exist in
   the same Health export and stratification cleanly selects the higher-resolution tier, keep
   `audit.mixed_sources_detected: true`, `audit.excluded_sources`, and
   `audit.inter_source_offsets_bpm` visible in session diagnostics rather than silently discarding
   Oura records.

### Remaining limits

- **Real Oura Ring and Apple Watch hardware verification is still required.** All results above use
  synthetic pulse histories, published Apple reading-error sigmas (`SITTING` `2.149 BPM`), and
  modeled 1–4 BPM inter-device offsets with zero physical devices or participant data. Real
  simultaneous Apple Watch + Oura Ring + ECG chest-strap recordings are mandatory to verify true
  Oura daytime/workout look-back support, real Apple Health / Google Health Connect timestamp
  semantics, actual inter-device bias distributions, and cloud webhook timing before dropping
  `provisional: true` warnings.
- **Single-sample Oura 300 s daytime cannot verify steadiness.** With 1 reading in a 5-minute
  recording, single-sample noise causes `33.15%` >2 BPM error even while sitting still, and
  post-walk transients cause `77.06%` >2 BPM (`48.82%` >5 BPM, worst `37.74 BPM`) error. Only
  external context (e.g. a verified steady camera trace or user rest protocol) can flag a transient
  session when Oura daytime is the sole wearable.
- **Persistent correlated reading error (`AR(1)`), 5 s breathing aliasing, short inter-sample
  bursts, and pure publication delays `>= 40 s`** remain unblocked limits inherited from
  `steady_gate.py`.

### Reproduce the multi-source benchmark

Python 3.9+, standard library only, strictly single-threaded (`< 1 s` benchmark runtime, `< 30 MB`
peak RSS):

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python3 experiments/support/multisource/evaluate_multisource.py   # writes experiments/support/multisource/results.json
python3 -m unittest discover -s experiments/support -v            # 66 tests (27 Item 381 + 22 steady-gate + 17 multi-source)
```


