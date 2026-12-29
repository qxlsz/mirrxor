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

- **During speech.** With permission, a watch app can use [HKWorkoutSession](https://developer.apple.com/documentation/healthkit/hkworkoutsession) and [HKLiveWorkoutBuilder](https://developer.apple.com/documentation/healthkit/running-workout-sessions) for high-frequency derived HR during an explicitly started workout. No fixed callback period is promised. Record on the watch or implement forwarding. [Series 12](https://www.apple.com/apple-watch-series-12/) advertises five-second background measurements, nominally 60 in five minutes, and HRV as often as every five minutes. Those figures do not guarantee live delivery or apply to SE 3.
- **Afterward.** Preserve [HealthKit sample dates](https://developer.apple.com/documentation/healthkit/hksample/enddate) and source device, or use [Health’s XML export](https://support.apple.com/en-ca/guide/iphone/iph5ede58c3d/ios). If a [heartbeat series](https://developer.apple.com/documentation/healthkit/hkheartbeatseriesquery/init%28heartbeatseries%3Adatahandler%3A%29) exists, difference consecutive offsets from its start, skipping gaps. There is no promised session-long series. [SensorKit PPG](https://developer.apple.com/documentation/sensorkit/srsensor/photoplethysmogram) requires [approved research access](https://developer.apple.com/documentation/sensorkit/configuring-your-project-for-sensor-reading) and has a [24-hour hold](https://developer.apple.com/documentation/sensorkit/srfetchrequest).
- **Series 12 only among these two.** In supported regions including the US, [ECG](https://support.apple.com/en-us/120278) requires 30 seconds still with a finger on the crown, intended for ages 22+. Read saved voltage using the record’s [sampling frequency](https://developer.apple.com/documentation/healthkit/hkelectrocardiogram/samplingfrequency). [Blood Oxygen](https://support.apple.com/en-us/120358) requires age 18+, a steady 15-second spot check or intermittent background sampling. For US purchases from January 18, 2024 with part numbers ending LW/A or LS/A, use current watchOS and iOS. The paired iPhone computes and displays results in Health. SE lacks both apps. [Hypertension notifications](https://www.apple.com/apple-watch-series-12/) assess 30-day patterns without providing pressure readings.
- **Both watches.** [Respiratory rate](https://support.apple.com/en-us/guide/watch/crpxel1lvun9/watchos) is a sleep measure. [Wrist temperature](https://support.apple.com/en-us/102674) is sampled every five seconds during sleep and summarized nightly. Establishing baseline takes about five nights of at least four hours in Sleep Focus.

## Oura Ring

[Ring 5 Silver or Black](https://ouraring.com/store/rings/oura-ring-5/silver) starts at **$399**. [Ring 4 Silver or Stealth and US membership](https://ouraring.com/blog/oura-ring-what-to-know-2026/) start at **$349** for hardware and **$5.99/month or $69.99/year**, first month free for new members. Use the correct generation’s sizing kit. [Phone requirements](https://support.ouraring.com/hc/en-us/articles/4408961184147-General-FAQs) are Bluetooth 5.0 and iOS 16+ or Android 12+ with Google Play services.

- **During speech.** [Automatic daytime HR](https://support.ouraring.com/hc/en-us/articles/4410656562579-Heart-Rate-Graph) measures for one minute every five minutes under favorable conditions. Expect roughly one opportunity and potentially no reading. [Live Heart Rate](https://support.ouraring.com/hc/en-us/articles/4410651298963-Live-Heart-Rate) is a manual 10-second still check in the app.
- **Access.** The [partner API](https://support.ouraring.com/hc/en-us/articles/4415266939155-The-Oura-API) requires active membership for Gen3 and later. [Cloud API v2](https://cloud.ouraring.com/v2/docs) uses OAuth and sync. Webhooks arrive about 30 seconds after app sync, which itself can lag. Sleep sync requires opening the app. The [published schema](https://cloud.ouraring.com/v2/static/json/openapi-1.44.json) returns timestamp, BPM and source at `/v2/usercollection/heartrate`. Sleep HR and HRV arrays carry start timestamp and interval. Neither raw optical samples nor beat lists are documented. [Membership Hub downloads](https://support.ouraring.com/hc/en-us/articles/360025441594-Export-Share-Your-Oura-Data) work even without membership and are retrospective cloud exports.
- **Overnight.** Sleep `average_breath` is [derived from pulse timing](https://support.ouraring.com/hc/en-us/articles/360025443174-Respiratory-Rate). Daily readiness reports [finger skin temperature relative to baseline](https://support.ouraring.com/hc/en-us/articles/360025587493-Body-Temperature). [Average SpO₂](https://support.ouraring.com/hc/en-us/articles/7328398760851-Blood-Oxygen-Sensing-SpO2) requires sleep longer than three hours and the app shows the longest qualifying period.

## Comparing with Mirror

Capture a short lead-in and tail. Record phone monotonic receipt times, UTC anchors at both ends, sensor timestamps, units, device identity and gaps. Tie video presentation timestamps to the same clock with a shared start and end marker. Estimate offset and drift, retain packet batches and flag dropouts. Compare reference BPM over the same valid video windows and report missing coverage. Electrical R peaks precede peripheral optical pulses, so avoid treating their peaks as simultaneous. Keep files local and obtain explicit consent for both recordings. This is a research comparison, unsuitable for health decisions.

## Pairing Watch readings with 20 s webcam windows

**Locked before any code was written.** Synthetic pulse and public sources only. Every clock is
exact, so no error below comes from a clock.

### Decision record

- **Claim and gap.** The [clock trials](../experiments/clock/README.md) decide which window a
  reading's date falls in. They [left open](../experiments/clock/README.md#limitations) which
  heartbeats its value describes, called its support here. A webcam window gives one rate for
  20 s. If a Watch value looks back over an unknown stretch, a perfectly dated reading can still
  be a wrong label.
- **Closest alternative.** Point matching. The live rule at
  [e6fb166](https://github.com/qxlsz/mirrxor/blob/e6fb166/mac_app/session.py) gives a reading to
  the first window that ends within 1.6 s after it. Two variants are tested as well: the reading
  nearest the middle of the window, and the mean of all readings dated inside it, which is what
  the clock trials' labels would feed. Apple's own
  [2026 study](https://www.apple.com/health/pdf/Heart_Rate_Accuracy_Study_2026.pdf) (p. 5) pairs
  each reading with the nearest chest-strap timestamp.
- **Value.** If exact dates are enough, finishing the clock work makes Watch labels usable. If
  not, no clock work can, and the Watch itself is the next thing to measure.
- **Decisive test.** Build two pulse histories that give the same readings with the same dates
  and arrival times. In one the Watch reads the instant. In the other it averages the last 20 s.
  If their window means differ by over 2 BPM, no clock and no matching rule can pick the label.
- **Bounds.** No cameras, devices or participant files. The clock trials, the live app and its
  pairing rule are not touched. Every label stays provisional.

### What the sources say

| Question | Published | Status |
|---|---|---|
| Is the date a point in time? | HealthKit calls workout readings ["instantaneous in time"](https://developer.apple.com/documentation/healthkit/accessing-condensed-workout-samples). After a few months it merges equal neighbours into intervals, and a merged sample returns [an average](https://developer.apple.com/documentation/healthkit/hkquantitysample/quantity) | Stated |
| How often is there a value? | Workouts give the best of several measurements in each 5 s window. In the background there is one per 5 minutes while still ([2024 paper](https://www.apple.com/health/pdf/Heart_Rate_Calorimetry_Activity_on_Apple_Watch_November_2024.pdf), pp. 9–10). Series 12 shows one every 5 s but writes them to HealthKit every 30 s (2026 study, p. 4) | Stated |
| Is the value an average? | "A single value (not an average)" in the 2026 study, 单次测量值（而非平均值） in its [Chinese edition](https://www.apple.com.cn/health/Heart_Rate_Accuracy_Study_2026.pdf) (both p. 4). A reading gives the average "over a five-second period" at [WWDC 2019](https://developer.apple.com/videos/play/wwdc2019/218/) | **Conflicting** |
| How many seconds of pulse make one value? | Nothing for a shipped Watch. An [Apple patent](https://patents.google.com/patent/US10201286B2/en) gets a value every second from a sliding 8 s window, adjustable from 4 to 20 s, and says this adds delay | **Unknown** |
| Which moment does the date mark? | Nothing. It could be the start, middle or end of that stretch, or the time of publication | **Unknown** |
| How late are readings against an ECG? | 0 to 43 s with synchronised clocks, across six wearables including Apple Watch 4. The paper does not say which device lagged ([Bent 2020](https://doi.org/10.1038/s41746-020-0226-6)). Latency explained 2% of the Apple Watch 2's error ([Støve 2020](https://doi.org/10.1080/03091902.2020.1753836), abstract only) | **Unknown for current models** |
| Chinese measurements | Three searches found none beyond Apple's Chinese edition | **Unresolved** |

### Locked test

The true label is the mean pulse rate over the window, as in the
[calibration pilot](calibration-pilot.md). A label is wrong when it is over 2 BPM off, the
pilot's limit for calling a pulse flat.

| Part | Settings |
|---|---|
| Pulse | Ramps of 0.1, 0.3 and 1 BPM per second for 60 s. Steps of 5, 10 and 20 BPM. Recovery from 40 BPM above rest with time constants of 30, 60 and 120 s, which lose 35, 25 and 16 BPM in the first minute. Steady |
| Support of a value dated `s` | The instant `s`, or the mean over the 5, 8 or 20 s before it, or the 5 s after it |
| Readings | Every 5 s at ten offsets from the windows, none missing. Also every 30 s |
| Windows | 20 s long, one ending every second, as in the app |
| Not gated | Breathing at 12 per minute, ±5 BPM. Bursts of 20 BPM for 4 and 10 s. Supports beyond the documented range: 30 s, and 5 s dated 40 s late. A noise-free camera |

**Interval support.** Average the readings over the window at every delay the sources allow, from
5 s early to 20 s late in 1 s steps. Each reading holds until the next. At the last delay also use
each following reading. If all these averages fit within ±2 BPM, their middle is the label.
Otherwise, or with a gap over 35 s between readings, there is none.

The recovery sizes follow published values. In [2,428 adults](https://doi.org/10.1056/NEJM199910283411804)
74% lost over 12 BPM in the first minute after an exercise test, and Apple caps its own one-minute
figure at 55 BPM (2024 paper, p. 12).

**Gates**

1. **Need.** The two histories exist, with identical lines and window means over 2 BPM apart. If
   not, exact clocks are enough.
2. **Point matching.** If any point rule stays within 2 BPM on every ramp, step and recovery for
   every support, keep it.
3. **Interval safety.** On the same runs, and on 2,000 random rises or falls with random weights
   and uneven readings, the range always holds the true mean and no label is over 2 BPM off.
4. **Transport.** Delivering the same readings 0, 2, 15 or 60 s late changes no label matched by
   date. If it does, the simulator confuses lag with support.
5. **Availability.** With a steady pulse and the error Apple publishes for sitting still, 98% of
   readings within 5 BPM, interval support labels at least 90% of windows and at least 95% of
   those labels are within 2 BPM.
6. **Power.** Dropping the early delays, or the delays past 8 s, breaks gate 3.

**Predictions.** The live rule reads about 10 s ahead of the window's middle. It is off by 9 to
10 s of change if readings are instantaneous and nearly right if they average 20 s. The in-window
mean is the reverse, off by up to 12.5 s of change. Both fail once the pulse changes faster than
about 0.2 BPM per second. Interval support stays safe here but goes silent for about a minute per
step. Two cases should defeat it: a change shorter than the gap between readings, and breathing
that repeats every 5 s if readings really are instantaneous.

**Decision.** If gate 1 passes and gate 2 fails, exact clocks are not enough. Then also estimate
the smallest measurement that would settle the support: how many seated recoveries beside a chest
strap place the middle of what a reading describes within 2 s in 95% of 200 simulated sessions.
Apple used the same idea to work out an undocumented Samsung value (2026 study, p. 5). If gate 3
fails, reject interval support. If gate 5 fails, it is an offline check only. No live rule changes
here whatever the result.
