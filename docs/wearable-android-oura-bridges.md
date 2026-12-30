# Oura Ring and Android wearables in the browser

**Verdict: Oura can be compared only after a session, never live. Android needs no app of ours. The one live path is
Bluetooth, straight from a chest strap or watch into Chrome.** Checked December 29, 2026 from documents, source code, store
pages and dated reports in English and Chinese. No ring, watch or phone was used, so everything here is documented or
reported, not tested. The [plan](#locked-plan) was pushed as
[`0328274`](https://github.com/qxlsz/mirrxor/commit/0328274f2236172e01502ae224837d7bf50b7e35) before the first search.

- **Oura is far denser during a workout.** At rest its API gets about one heart rate every 5 minutes. During workouts three
  independent sources saw one about every 5 seconds. So ask people to start an activity in the Oura app first.
- **Google already built the Android bridge.** Its free Google Health app copies Health Connect into Google's cloud. A web
  page can read it there after a sign-in, with the name of the app that wrote each reading.
- **No arrival time is proven.** No maker gives the whole time from finger or wrist to cloud, and reports run from minutes to several hours.
  The dashboard forgets its camera windows 30 minutes after Stop. Unproven counts as a fail under the locked rule, so no
  route is cleared for use after a session yet. One short test would settle it.
- **Oura's terms come before Oura code.** They restrict what its readings may be used for. [See below](#terms).
- **No oxygen comparison.** No source here shows dated oxygen readings from an awake wearer reaching us from any of these
  devices.

## What to build, in order (question 3)

1. **A Bluetooth heart-rate button, for live comparison.** $0, no install, no approval, no server.
   - Chrome reads the standard heart-rate signal on [Android, Mac, Windows and ChromeOS](https://github.com/WebBluetoothCG/web-bluetooth/blob/main/implementation-status.md).
     iPhone, Safari and Firefox [cannot](https://caniuse.com/web-bluetooth).
   - **Ready:** chest straps and [many newer Garmin watches](https://www.myzone.org/hubfs/Garmin%20Integration/myzone-Garmin-Device-Compatability-Overview.pdf).
     Someone runs a [Forerunner 965 in Chrome on a Mac](https://github.com/jillesme/live-heartrate/tree/b46ce75bec) (October 2026).
     A [Chinese receiver app](https://github.com/XiaochangXu/HeartRateMonitor) also lists Huawei, Xiaomi and Amazfit, once
     [their broadcast setting (心率广播)](https://consumer.huawei.com/cn/support/content/zh-cn15827504/) is on.
   - **Test first:** Pixel Watch 2 to 5 and Fitbit Charge 6, Air and Edge have it [built in](https://support.google.com/googlehealth/answer/14236705),
     but [ask for a Bluetooth pairing step](https://support.google.com/product-documentation/answer/16923066). I found no report of one
     in a browser, and a Pixel Watch 4 [kept dropping](https://forums.zwift.com/t/pixel-watch-4-wont-stay-connected-as-heart-rate-monitor/666747)
     on a Windows PC (March 2026).
   - **Needs a watch app:** Galaxy Watch, for example with the free [Heart for Bluetooth](https://play.google.com/store/apps/details?id=lukas.the.coder.heartforbluetooth).
   - The signal has [no time and no device type](https://github.com/WebBluetoothCG/demos/blob/gh-pages/heart-rate-sensor/heartRateSensor.js).
     Stamp it on arrival, keep the name of the chosen device, and call it provisional. The
     [RR-interval sprint](https://github.com/qxlsz/mirrxor/blob/9aa769e/experiments/ble_rr_hrv/README.md) covers the same signal.
2. **Longer memory for camera windows.** Opt-in, on the device only, for example 24 hours. Nothing can hurry a ring or a
   watch, but the [30-minute limit](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/public/correlation.js#L1) is ours.
   This helps every route below. The [Oura sign-in](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/lib/oura.mjs#L143)
   also ends after 30 minutes, so a later look needs a new one.
3. **Google Health sign-in, for Android after a session.** $0, and the page can read it without our server.
   - Start with Pixel and Fitbit. Galaxy, Garmin and Oura readings come along if their apps write to Health Connect. The
     same sign-in also covers [Apple Health on iPhone](https://developers.google.com/health/data-management/sync/local-datastores#ios).
   - The [only permission](https://developers.google.com/health/scopes#available-scopes) for heart rate covers all vitals. Say so
     before asking.
   - Use a **separate Google Cloud project**. A health scope that Google has not approved puts a
     [warning and possibly a user cap](https://developers.google.com/health/setup#production-scopes) on our existing sign-in.
   - It stops at [100 users](https://developers.google.com/health/app-verification) until Google's review. That page says
     the yearly outside assessment costs $500 to $4,500. Google's general rule asks for one only if data passes
     [through a server](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification#security-assessment),
     so ask whether a page that reads directly is exempt.
4. **A better Oura comparison, once Oura agrees in writing.**
   - Ask the user to start an activity in the Oura app with [Oura Ring as the source](https://support.ouraring.com/hc/en-us/articles/50433376859283-Live-Activity-Tracking),
     then to end it and leave the app open.
   - Ask the API every 30 seconds after Stop instead of once. Show how many readings came and how old they are.
   - Keep the `source` label, which [our proxy drops](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/lib/oura.mjs#L194).
     Read the workout record too, because its heart rate may come from a paired strap and not the ring.
   - One or two resting readings describe a session. They must never label a single 20-second camera window.
5. **The file import, with an honest label.** Health Connect's own export is a zipped database made at most once a day. Our
   import takes [CSV, JSON and XML](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/public/index.html#L284), so it cannot
   open it. [Another site](https://github.com/nip10/openvalens/pull/609) reads that file inside the page with about 450 KB
   of extra compressed code. That suits history, not a session.

**Do not build** an Android app, an Oura heart-rate webhook, an oxygen comparison, or the word "live" beside Oura or Health
Connect. An app of ours would still wait for the watch's own app to write, which is the unknown part.

**The test that settles it.** With consent, on the owner's own devices, ten 5-minute sessions per setup: Oura with and
without a recorded activity, a Pixel or Fitbit, and a Galaxy Watch with and without a recorded workout. Note three times:
Stop, when the maker's app was opened, and when the third reading from the session could be read. Proposed pass: 9 of 10
sessions within 30 minutes. This was not run.

## Oura (question 1)

### How often, and what reaches the API

| State | What Oura says the ring does | What people saw in the API |
|---|---|---|
| Awake and still | [One minute in every five](https://support.ouraring.com/hc/en-us/articles/4410656562579-Heart-Rate-Graph), gaps up to 30 minutes | Label `awake`. [174 scattered readings](https://www.lordofthesmartrings.com/oura-ring-5-accuracy-tested-chest-strap-vs-ring/) in one day. Elsewhere [22 of 30 waking hours](https://github.com/nekodas-neko/TrainingAi_Open/issues/3114) had a gap over 5½ minutes |
| Resting or asleep | The app shows [5-minute averages](https://cloud.ouraring.com/v2/static/json/openapi-1.44.json) of sleep | `rest`, [one every 5 minutes](https://www.lordofthesmartrings.com/oura-ring-5-accuracy-tested-chest-strap-vs-ring/) |
| Workout | A ["higher sampling rate"](https://support.ouraring.com/hc/en-us/articles/6321008135699-Activity-Heart-Rate), no figure | `workout`, about every 5 s: [4,096 readings in one day](https://www.lordofthesmartrings.com/oura-ring-5-accuracy-tested-chest-strap-vs-ring/), [a second account](https://github.com/nekodas-neko/TrainingAi_Open/issues/3078), [a third](https://github.com/BrianM0330/pi-oura-hr/blob/main/OURA-API.md) |
| Live check | [10 s, sitting still, by hand](https://support.ouraring.com/hc/en-us/articles/4410651298963-Live-Heart-Rate) | `live` [was seen](https://github.com/ethanopp/baseline/blob/ca501094de/docs/oura-field-note.md). Single readings, not a stream |
| Guided session | Not stated | Its own route with an [`interval`](https://cloud.ouraring.com/v2/static/json/openapi-1.44.json) field, value not documented |

- **The two sides disagree.** Oura's documentation states [5-minute increments](https://cloud.ouraring.com/v2/docs) and
  never mentions the workout rate, so it could change without notice.
- **Not every workout has it.** One developer saw [about 5 minutes throughout](https://github.com/ethanopp/baseline/blob/ca501094de/docs/oura-field-note.md)
  and no readings at all in "a substantial share" of workouts. Workouts recorded in another app got
  [one reading every 2 to 7 minutes](https://github.com/nekodas-neko/TrainingAi_Open/issues/3775).
- **No stream exists.** The ring [does not show live heart rate](https://support.ouraring.com/hc/en-us/articles/50433376859283-Live-Activity-Tracking)
  even in Oura's own app during an activity. That needs a separate sensor.
- **Each reading** has a UTC time, also in milliseconds, a whole BPM and a label. It has no end, ring or quality.
- **Whose heart rate is it?** A workout record can say `live_third_party_heart_rate` or `live_oura_heart_rate`
  ([schema 1.44](https://cloud.ouraring.com/v2/static/json/openapi-1.44.json)). The heart-rate reading itself cannot.
- **A correction.** Our [cadence study](https://github.com/qxlsz/mirrxor/blob/12d471e/docs/wearables.md) uses 60 s for Oura
  workouts. That matches what Oura writes to [Apple Health](https://support.ouraring.com/hc/en-us/articles/360025438734-Apple-Health-Integration), not its API.

### How late

The path is ring, phone, Oura's cloud, API. The slow steps come before the cloud.

- **Documented.** Heart rate ["updates periodically in the background"](https://cloud.ouraring.com/v2/docs), with no figure.
  Sleep waits until the user opens the app. Webhooks follow about 30 seconds after the phone has synced.
- **Reported.** Batches ["often hours late"](https://github.com/nekodas-neko/TrainingAi_Open/issues/3078) (October 2026). An upload
  that ["can lag hours"](https://github.com/BrianM0330/pi-oura-hr/blob/main/OURA-API.md), where opening the app did not always
  help (July 2026). A newest reading [30 minutes old](https://www.cryonicsmonitoring.org/research-posts/evaluating-the-oura-ring) with
  the phone nearby (October 2024).
- **In Chinese.** A [reviewer](https://sspai.com/post/119957) says data syncs only once the app is opened (点开 App 之后才能开始同步),
  and that an Android phone often lost the ring (频繁断连) while an iPhone did not (December 2026).

### Oxygen

One nightly average with a date, in `daily_spo2`. No time and no series. The ring measures it
[during sleep longer than three hours](https://support.ouraring.com/hc/en-us/articles/7328398760851-Blood-Oxygen-Sensing-SpO2).
The permission is [`spo2`](https://cloud.ouraring.com/docs/authentication) today. Older guides say `spo2Daily`, the name in [schema 1.34](https://github.com/nekodas-neko/TrainingAi_Open/blob/main/.claude/skills/oura-api/references/openapi-v1.34.json).

### Webhooks, limits and our server

- **Webhooks** cover [16 data types](https://cloud.ouraring.com/v2/static/json/openapi-1.44.json). Heart rate is not one.
  `workout` is, so a finished activity could trigger a read. Polling does the same with less to run.
- **Users:** [10 until Oura approves](https://cloud.ouraring.com/v2/docs) the app, then no limit. I found no published
  criteria or waiting time.
- **Requests:** [5,000 in 5 minutes](https://cloud.ouraring.com/docs/error-handling). One page asking every 30 seconds uses
  10, so about 500 pages fit at once. A newer text names two limits without figures.
- **Membership:** Ring 3 and later need [a paid one](https://support.ouraring.com/hc/en-us/articles/4415266939155-The-Oura-API).
- **For testing:** personal tokens ended in December 2025, and the sandbox serves [made-up data](https://cloud.ouraring.com/v2/docs).
- **A server is needed.** Oura documents a sign-in [without one](https://cloud.ouraring.com/docs/authentication). Its API still
  answered a test request from a neutral website address with "Disallowed CORS origin". Our proxy is the right design.
- **Oura's own export** can take [up to 10 days](https://support.ouraring.com/hc/en-us/articles/360025441594-Export-Share-Your-Oura-Data).

### Terms

Not in the locked gates. I found this after the lock, and it can block a route that passes them all. It is an engineer's
reading, not legal advice.

- **Oura.** Its [agreement of June 8, 2026](https://cloud.ouraring.com/legal/api-agreement) restricts evaluation, benchmark and
  model-training use without written consent, even if the user agrees. See sections 3(m), 4(a), 4(c) and 4(d).
- **Our rule until Oura answers:** its readings stay on the screen. They do not go into storage, feedback reports,
  calibration, training or our benchmarks. Ask Oura whether showing camera and ring side by side is allowed. Today's stored
  feedback takes [only readings labelled `watch`](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/public/account.mjs#L31),
  so no Oura value from the API reaches it. Treat Oura readings that arrive through Health Connect or Apple Health the same
  way until Oura answers.
- **Google** [allows](https://developers.google.com/health/policies/health-api-developer-user-data-policy) apps that let
  people monitor and analyze their own measurements, and limits use to features they can see. Health research needs an
  [ethics board](https://developers.google.com/health/policies/health-api-user-data-and-research-policy).

## Android (question 2)

### A web page cannot read Health Connect

It is [a store on the phone for Android apps](https://developer.android.com/health-and-fitness/health-connect/comparison-guide).
Google sends web apps to its cloud service instead. MDN's [list of web interfaces](https://developer.mozilla.org/en-US/docs/Web/API) has
nothing for it, and Chrome's [feature tracker](https://chromestatus.com/api/v0/features?q=%22health%20connect%22) returns no entry.
Installing the page as an app does not change that.

### Ways out without sideloading

| Route | What comes out | Soonest | Cost | Catch |
|---|---|---|---|---|
| **Google Health app, then its cloud** | JSON after a sign-in | [15 min in the background, at once after pulling down](https://developers.google.com/health/data-management/sync/local-datastores#android) | $0 | Google holds the readings |
| [HC Webhook](https://play.google.com/store/apps/details?id=com.hcwebhook.app) | JSON to any address, or over Wi-Fi | [15 min, or at a tap](https://github.com/mcnaveen/health-connect-webhook/blob/main/docs/usage.md) | $14.99 once | [One-minute averages](https://github.com/mcnaveen/health-connect-webhook/blob/main/docs/webhook.md) until set to Full. We have no address for it yet |
| [Life Dashboard](https://owen282000.com/life-dashboard/samsung-health-home-assistant/) | JSON to any address | 15 min, or at a tap | €4.99 once | Same |
| Health Connect's [own export](https://support.google.com/android/answer/15323271) | Zip with an SQLite file | Once a day, the first within about an hour, [only while charging and idle](https://android.googlesource.com/platform/packages/modules/HealthFitness/+/refs/heads/android17-release/service/java/com/android/server/healthconnect/exportimport/ExportImportJobs.java#131) | $0 | Goes through a cloud drive and holds every type of reading, not only heart rate |
| [Health Sync](https://play.google.com/store/apps/details?id=nl.appyhapps.healthsync) | CSV in Google Drive | In the background, no figure | One-week trial, then paid | Goes through Google Drive |
| [Home Assistant](https://companion.home-assistant.io/docs/core/sensors) | The latest value only | Not checked | $0 | Needs its own server. Too thin to compare |

**Not usable:** Tasker's Health Connect plugin is [an APK from GitHub](https://github.com/RafhaanShah/TaskerHealthConnect).
MacroDroid [lists no Health Connect trigger](https://wiki.macrodroid.com/wiki/index.php/Triggers). Google's Health Connect Toolbox is
a developer tool [installed with adb](https://developer.android.com/health-and-fitness/health-connect/test/health-connect-toolbox).

**Google's route works in practice.** One developer reads a Galaxy Watch and a Polar strap this way
([September and October 2026](https://github.com/vkorost/google-health-monitor)). Google's service also accepted the same test
request from a neutral website address that Oura's refused, so the page itself can fetch the readings.

### What the watch apps really write

| Device | Documented | Reported |
|---|---|---|
| Galaxy Watch | [Heart rate and oxygen](https://developer.samsung.com/health/blog/en/accessing-samsung-health-data-through-health-connect). Continuous heart rate is held back to save battery, with no figure | [One reading a minute, in one-hour records](https://github.com/DuarteSantos8/openGym/issues/1370). [None since February](https://github.com/fiddur/aurboda/issues/2712) on one phone. Oxygen [only as a daily summary](https://github.com/vkorost/google-health-monitor) |
| Pixel, Fitbit | [Heart rate, not oxygen](https://support.google.com/googlehealth/answer/14506680) | Google's cloud is richer: heart rate [to the second](https://developers.google.com/health/data-types/vitals), oxygen each minute but only asleep |
| Garmin | [Heart rate, one way](https://www.androidcentral.com/wearables/garmin/heres-everything-garmin-will-and-wont-share-with-google-health-connect), quoted from Garmin. Oxygen is not named | Garmin's own page refused my request |
| Oura | [Heart rate and variability, no oxygen](https://support.ouraring.com/hc/en-us/articles/10786105824531-Health-Connect-by-Android-Integration) ([same in Chinese](https://support.ouraring.com/hc/zh-cn/articles/10786105824531)) | Spacing unknown |
| Mainland Chinese apps | Not checked | Xiaomi's [does not write](https://github.com/Jack-082/mi-health-bridge). OPPO's [did not](https://github.com/bqj6666/OHSync), and [lately does in part](https://github.com/bqj6666/OHSync/issues/3). Some mainland phones may lack Health Connect |

Ask Galaxy users to record a workout for the session. Samsung lists workout heart rate separately, and the tester above saw
an extra entry with the workout's own times. Google advises writers to
[save in batches, up to 15 minutes apart](https://developer.android.com/health-and-fitness/health-connect/experiences/vitals#best-practices),
so expect nothing live from Health Connect.

### Who wrote a reading

- **The app is certain.** Android checks the calling app and
  [fills in its package name](https://android.googlesource.com/platform/packages/modules/HealthFitness/+/refs/heads/android17-release/service/java/com/android/server/healthconnect/HealthConnectServiceImpl.java#654)
  itself. Oura is [`com.ouraring.oura`](https://play.google.com/store/apps/details?id=com.ouraring.oura), Samsung Health
  [`com.sec.android.app.shealth`](https://play.google.com/store/apps/details?id=com.sec.android.app.shealth).
- **New since May 2026:** some hardware appears under [a name made by the system](https://developer.android.com/health-and-fitness/health-connect/device-data-sources)
  and not under an app. Never hard-code those names.
- **The device is a claim by that app.** Ring, watch and chest strap are [separate types](https://developer.android.com/health-and-fitness/health-connect/metadata).
  Google's current library demands a type for recorded values. The model stays optional.
- **Typed values** carry a manual-entry mark in the recording method, also set by the writing app.
- **All of this survives** in the [export](https://android.googlesource.com/platform/packages/modules/HealthFitness/+/refs/heads/main/service/java/com/android/server/healthconnect/storage/datatypehelpers/RecordHelper.java#93),
  in [Google's cloud](https://developers.google.com/health/reference/rest/v4/users.dataTypes.dataPoints#DataSource) and in HC Webhook.
- **We lose it ourselves.** Our [importer](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/public/correlation.js#L76) keeps
  only time and BPM. Fix that before mixing sources.
- **Two traps.** Oura also [imports heart rate from Health Connect](https://support.ouraring.com/hc/en-us/articles/10786105824531-Health-Connect-by-Android-Integration),
  so switch that off before comparing ring and watch. And Google's pages disagree on whether its `google-sources` filter
  includes Health Connect ([yes](https://developers.google.com/health/filters#filter-by-data-source),
  [no](https://developers.google.com/health/data-management/sync/local-datastores#android)), so check `platform` on each reading.

### What Google Play would ask of our own app

| Item | Rule |
|---|---|
| Fee | [$25 once](https://support.google.com/googleplay/android-developer/answer/6112435) |
| Account | Health apps must come from [an organization](https://support.google.com/googleplay/android-developer/answer/10788890), with a free D-U-N-S number. The rule names medical and research apps as examples. Its linked page [counts fitness apps too](https://support.google.com/googleplay/android-developer/answer/13996367). I found nobody refused for this |
| Testing | [12 testers for 14 days in a row](https://support.google.com/googleplay/android-developer/answer/14151465), only for personal accounts made after November 13, 2023 |
| Forms | [Health declaration](https://support.google.com/googleplay/android-developer/answer/14738291), also for closed tests. A reason [for each data type](https://developer.android.com/health-and-fitness/health-connect/publish). Data safety form. One privacy policy, in the app and in the store |
| Allowed use | [Fitness and wellness](https://support.google.com/googleplay/android-developer/answer/12991134), including companion apps that show wearable readings. Research needs an ethics board |
| Unclear for us | The same page bars apps "that sync data between incompatible devices or platforms". A bridge from phone to web page might count, so ask Google before writing code |
| Background reading | [Its own permission](https://developer.android.com/health-and-fitness/health-connect/read-data#background-read-example), with its own reason. Not needed if the user opens the app after the session |
| Store text | Must say it is [not a medical device](https://support.google.com/googleplay/android-developer/answer/16679511) |

**Outside Google Play** it is getting harder. [Developer checks](https://developer.android.com/developer-verification/guides) began on
September 30, 2026 in Brazil, Indonesia, Singapore and Thailand, for apps from the large stores. In 2027 they reach all apps
worldwide. A [free account](https://developer.android.com/developer-verification/guides/limited-distribution) covers up to 50 devices.

## Results against the locked gates

P pass, F fail, O open. Open never counts as a pass. A dash means not needed after a failure.

| Route | G1 No install | G2 No sideload | G3 Live | G3 After | G4 Dense | G5 Dated | G6 Named | G7 Direct | G8 Open to all |
|---|---|---|---|---|---|---|---|---|---|
| R1 Oura API, our server | P | P | F | O | F at rest, P in a workout | P | F | P | F, 10 users |
| R2 Oura webhook | P | P | F | O | As R1 | P | F | P | F. No heart-rate event |
| R3 Oura from the page alone | F, the API refuses other websites | – | – | – | – | – | – | – | – |
| R4 Oura's own export | P | P | F | F, up to 10 days | – | – | – | – | – |
| R5 Web page reads Health Connect | F, no interface | – | – | – | – | – | – | – | – |
| R6 Health Connect's export | P, Android 14 or later | P | F | F, once a day | As written | P | P | F, cloud drive | P |
| R7 HC Webhook | F | P | F | O | As written | P | P | P | P |
| R8 Our app on Google Play | F | P | F | O | As written | P | P | P | F |
| R9 Our app elsewhere | F | F | F | O | As written | P | P | P | F once the checks apply |
| R10 Bluetooth into Chrome | P, but F for Galaxy | P | **P**, Pixel on paper only | Not needed | P | F, stamped on arrival | F, known from the connection only | P | P |
| R11 Google, Pixel and Fitbit | P | P | F | O | P | P | P | P | F, 100 users |
| R11 Google, other makers | F | P | F | O | P for Galaxy, as reported | P | P | F, Google in between | F, 100 users |

Garmin's [cloud program](https://developer.garmin.com/gc-developer-program/overview/) offers businesses a push-only tier with limited
users. Samsung has [no cloud interface](https://owen282000.com/life-dashboard/samsung-health-home-assistant/) for this, two developers
say. Neither was scored.

**What the rule says**

1. **Live:** only R10 passes, so it ranks first. The page must not call Oura or Health Connect live.
2. **Oura:** R1 passes G1, G5 and G7, but its arrival time is open. Not cleared.
3. **Android without our app:** R11 for Pixel and Fitbit. For the others the rule picks HC Webhook, because Google would
   stand in between. I still put Google first: it is free, needs no typed address, and people already sign in with Google
   here. That is the owner's choice.
4. **Our own app:** not now. The open question is the wait before any app can read, and Google's rules leave our use unclear.
5. **Oxygen:** nothing passes. **6. No-go:** not triggered.

## Predictions against findings

| # | Result |
|---|---|
| P1, P3, P4 | **Held.** 5-minute documentation, nightly oxygen, no heart-rate webhook |
| P2 | **Held** for the documents. Real workout readings are far denser |
| P5, P6, P7 | **Held.** Personal tokens are already gone |
| P8, P9, P10 | **Held.** The export is even slower than I expected |
| P11, P13 | **Held** |
| P12 Organization account | **Likely.** The text says so. I found no case |
| P14 | **Held**, with the new system-made names as an exception |
| P15 No maker documents the delay | **Partly wrong.** Google gives 15 minutes for its own app. Samsung says when it syncs, but not how long it holds data back |
| P16 | **Partly wrong.** Pixel Watch 2 and later broadcast by themselves. For Galaxy I found only watch apps |
| P17 | **Held** |
| P18 | **Half held.** Oura writes heart rate. How densely is open |
| P19 Verdict | **Partly wrong.** The file is too slow, and a Google sign-in beats an app |

- **H1 is wrong in part.** Oura is too late for live use, but in a workout it is not too sparse.
- **H2, H3, H4 and H6 stand.** For H2, one report puts part of the wait between phone and cloud. For H3, Google's cloud copy
  is the way around.
- **H5 needs an edit.** The type of device is now demanded for recorded values. Its model is not.

## Limits of this review

- **Departures from the plan.** I added the terms. I split G4 for Oura, because rest and workout differ. R11 turned out to
  carry other makers' readings through Health Connect, so it has two rows.
- **Evidence is thin where it matters most.** The 5-second rate rests on three accounts, arrival times on a handful of remarks
  without a method, and Google's route on one developer. Several developer logs were written with AI help, so I used only
  what they report from real accounts. The ring test is partly behind a paywall.
- **Not found** after two searches in each language: a measured delay for any route, a Pixel Watch working in a browser, a
  fitness app refused for its account type, a built-in Galaxy broadcast, and how long Oura takes to approve an app.
- **Accuracy was not reviewed.** Dense readings from a ring are still not a reference like an ECG strap.
- **Web checks.** I sent both services a few requests without credentials, using `example.com` as the website address.
- **Sibling work.** [`f9f9dea`](https://github.com/qxlsz/mirrxor/blob/f9f9dea/docs/watch-stream-noxcode-bridges.md) reached the same
  basics separately. It calls Apple Health finer than Oura's API. That holds at rest and not in a workout.
- **The branch** starts at `cf835de`. Code links point to `adadbb6`, which reached main during this sprint.

## Locked plan

Written December 29, 2026, from memory and this repository. Results come in a later commit and will not change
this section. Any departure from it will be listed as one.

### Decision record

- **Claim and gap.** The owner wants pulse readings from an Oura Ring or an Android watch compared with the webcam
  pulse on mirrxor.com, in the browser first. The dashboard can already [sign in to Oura after Stop](https://github.com/qxlsz/mirrxor/blob/8003662/webapp/lib/oura.mjs)
  and [open a Health Connect file](https://github.com/qxlsz/mirrxor/blob/8003662/webapp/public/correlation.js).
  Nobody here has checked how late an Oura reading arrives, where an ordinary user gets such a file, or what Google
  demands before a small Android app may read heart rate.
- **Closest rivals.** (a) Live heart rate over Bluetooth straight into Chrome, from a strap or a watch that broadcasts
  it. (b) The watch makers' own cloud services. Either could make both Health Connect and an app of ours unnecessary.
- **Value.** A pass names the next thing to build. A fail stops the dashboard from promising what the ring or the phone
  cannot send, and saves an Android app and its review. An open answer names the one measurement that settles it.
- **Decisive evidence.** Oura's live schema and its documented sync, Google's written rules, Android's own source code,
  and dated reports by independent users and developers.
- **Bounds.** Reading only. No account, device, purchase, app, participant data or production code. Results will say
  "documented" or "reported", never "tested". Public web addresses may be asked, without credentials, what they allow.

### Read before the lock

- **This repository.** The [wearables brief](wearables.md) already says that Oura measures daytime heart rate for one minute in
  every five, that its live check is a manual 10 s reading, that webhooks come about 30 s after a sync, and that
  oxygen is measured in sleep. Those lines are re-checked here, not trusted. Also read: the
  [cadence study](https://github.com/qxlsz/mirrxor/blob/12d471e/docs/wearables.md), whose Oura workout reading every 60 s has no source
  yet, and the web app at `8003662` and `e1e43b3`.
- **A sibling plan.** [`f385416`](https://github.com/qxlsz/mirrxor/blob/f385416/docs/watch-stream-noxcode-bridges.md) asks a short form of question 2 below. Its results were not out.
- **Memory.** The author knows these interfaces in general, up to October 2026. The predictions are therefore not blind.

### Questions

1. **Oura API v2, nothing installed.**
   - a. How often is heart rate measured at rest, by day, in a workout and in a live check, and which of these reach the API?
   - b. How long does a reading take from ring to phone to cloud to API?
   - c. Is oxygen one nightly average, or dated readings?
   - d. Do webhooks announce new heart rate?
   - e. What limits apply to users, requests and approval, and is a server needed?
2. **Android Health Connect.**
   - a. Can Chrome or an installed web page read it?
   - b. What gets the data out without sideloading, in which format, and how soon?
   - c. What does Google Play require of a small companion app: fee, forms, testing, account type, background reading?
   - d. Do the records keep ring, watch and typed values apart? What do Samsung, Pixel or Fitbit, Garmin and Oura really write?
3. **Roadmap.** Which route comes first for a live comparison, which for one after a session, and what should not be built?

### Routes

| | Route |
|---|---|
| R1 | Oura API v2, sign-in in the browser, read through MirrXor's server after Stop |
| R2 | The same, announced by a webhook |
| R3 | Oura API v2 from the page alone, without a server |
| R4 | Oura's own data export, opened in the page |
| R5 | A web page or installed web app reading Health Connect |
| R6 | Health Connect's own export file, opened in the page |
| R7 | Apps already on Google Play that export or forward Health Connect |
| R8 | A small MirrXor app on Google Play, first reading only while open, then with background reading |
| R9 | The same app outside Google Play |
| R10 | Rival (a): Bluetooth heart rate straight into Chrome |
| R11 | Rival (b): cloud services of Google or Fitbit, Garmin and Samsung |

### Gates

Each gate is **pass**, **fail** or **open**. Open never counts as a pass. The time limits are the dashboard's own.

| Gate | Passes only if |
|---|---|
| G1 Nothing to install | The user needs only a browser and the wearable's own app |
| G2 No sideload | Whatever must be installed comes from Google Play |
| G3 In time | **Live**: on the page within 10 s of the measurement, when the dashboard drops a reading. **After**: within 30 min of Stop, when it forgets the camera windows |
| G4 Dense enough | At least 3 readings dated inside a 5-minute session, the fewest from which the cadence study judges a pulse steady |
| G5 Dated | Every reading has its own time with a time zone, good to 1 s |
| G6 Named | Ring, watch and typed values can be told apart from the record alone |
| G7 Direct | No company except the wearable's maker and MirrXor's own host handles the readings |
| G8 Open to others | Any number of people can connect without an approval that MirrXor does not hold |

Oxygen is judged on its own. It passes only with dated readings taken while awake.

### Hypotheses

| | Claim | Refuted by |
|---|---|---|
| H1 | Oura can only describe a session afterward. It is too sparse and too late to judge a 20 s camera window | A documented stream, or awake readings less than 60 s apart in the API |
| H2 | The slow step for Oura is ring to phone, which no document bounds. The webhook delay is small beside it | A documented bound on that sync |
| H3 | Health Connect is an on-device store for Android apps. A browser gets it only as a file or through an app | A browser interface |
| H4 | For a small companion app the review, testing and account rules cost more than the code | Rules that ask for no more than the fee and one form |
| H5 | The writing app is always known. The device behind it is not | A rule that forces every writer to name the device |
| H6 | The only live path without an app goes around both Oura and Health Connect | A live path through either |

### Predictions

| # | Expected | Confidence |
|---|---|---:|
| P1 | The API's heart rate has a time, a value and a source, documented every 5 min, with no end time, ring or quality | 90% |
| P2 | Its source labels include workout and live, so both can turn up after a sync. No denser cadence is documented for them | 75% |
| P3 | `daily_spo2` gives one nightly average with a date, no time and no series | 92% |
| P4 | Heart rate is missing from the webhook types | 75% |
| P5 | Nothing bounds the sync from ring to phone, and sleep data waits until the user opens the app | 85% |
| P6 | An unapproved Oura app stops at 10 users. The limit is 5,000 requests per 5 minutes. Personal tokens are being withdrawn | 80% |
| P7 | Oura documents sign-in without a server, but its API does not let other websites read the answer | 65% |
| P8 | No browser interface to Health Connect exists | 97% |
| P9 | Health Connect's own export is a zipped SQLite file, at best daily, with app and device in it | 75% |
| P10 | At least one Google Play app sends Health Connect readings to an address the user sets. None is shown to do it within 10 s | 70% |
| P11 | Google Play asks for a reason per data type, a privacy policy, the data safety and health forms, and from new personal accounts 12 testers for 14 days | 85% |
| P12 | Google Play accepts an app like ours only from an organization's account | 45% |
| P13 | Background reading is a separate permission. An app opened after the session does not need it | 90% |
| P14 | The system sets the package name, so a writer cannot fake it. The writer fills in the device, and may leave it out | 85% |
| P15 | Watch apps write to Health Connect in batches, and no maker documents the delay | 80% |
| P16 | Chrome on Android and desktop can read a standard Bluetooth heart-rate broadcast. Garmin watches send one by themselves, Galaxy and Pixel watches do not | 65% |
| P17 | Google has a cloud interface for Fitbit and Pixel Watch heart rate with browser sign-in, denser than Oura's, behind a stricter review | 60% |
| P18 | On Android, Oura writes heart rate to Health Connect, no denser than its API | 65% |
| P19 | Verdict: Oura after a session and never live, no oxygen comparison, Health Connect by file first, and an app only if the file proves too slow | 75% |

A prediction without evidence either way stays open and is reported as open.

### Decision rule

1. **Live** may be said only of a route that passes G3 live. If none through Oura or Health Connect does, the page must
   not call either one live. If only a rival does, it ranks first for live comparison.
2. **Oura.** If R1 passes G1, G3 after, G5 and G7, recommend it for comparison after a session. If it fails G4, its
   readings may describe the session as a whole and must never label a single camera window.
3. **Android without our app.** Among routes that pass G2, G5, G6 and G7, take the fewest installs, then the fewest steps per session.
4. **Our own app.** Build it only if rule 3 finds nothing that reaches G3 after in at most 3 taps per session, and
   Google's published rules allow this use. Ask for background reading only if an app opened after the session is not enough.
5. **Oxygen.** Offer a comparison only if it passes its gate. Otherwise the page says that these devices give none.
6. **No-go.** If neither rule 2 nor rule 3 finds a route, keep the file import and promise nothing for these devices.

### Evidence rules

- **A** is a page, schema or source file from the owner of the platform, opened in this sprint, with its own revision
  date where it has one. **B** is an independent first-hand report, code or measurement in English or Chinese, dated and
  opened. **C** is anything secondhand or undated, and only a lead. Search summaries and memory are leads too.
- What an interface offers needs A. What happens in practice, such as delays and gaps, needs B, and two of them if A says otherwise.
- If the schema and the prose differ, both are reported. If sources conflict, the worse one is used for ranking.
- "Not found" is written after two different searches in each language. "Does not exist" needs an official list that would have named it.
- A cadence is how often a value is stored. A delay is how long until it can be read. They are never merged into one figure.

### Search plan

Oura's API documentation, live schema, help centre and terms. Android's Health Connect guides, reference pages, release
notes and source code. Google Play's policy and console help. Chrome's platform status and the Web Bluetooth
documents. Maker pages from Samsung, Google or Fitbit, and Garmin. Then independent evidence in English (GitHub issues and code, forums,
developer posts) and Chinese (CSDN, Juejin, Zhihu, V2EX, SSPAI, GitHub and Gitee, combining Oura 戒指, 健康连接, 心率,
同步 延迟, 血氧, 心率广播, 蓝牙, 谷歌 应用 审核 with the interface names). Stop when each gate has evidence, or when two different searches in
each language bring nothing new.
