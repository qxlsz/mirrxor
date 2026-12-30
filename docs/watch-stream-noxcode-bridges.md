# Watch readings without Xcode

**Verdict: usable after a session once one number is measured. Live fails the rules set beforehand. Nothing that goes
through the iPhone's Health store works once the phone has been locked for 10 minutes.** Checked December 29, 2026 from
documents, source code and store pages. Nothing ran on a phone, so everything here is documented, not tested. The
[plan](#plan-locked-before-browsing) was pushed as `f385416` before the first search.

- **Missing number.** Apple does not say how long Watch readings take to reach the iPhone. Its engineer calls the sync
  ["not real-time"](https://developer.apple.com/forums/thread/774953), with no way to speed it up. The dashboard forgets
  its camera windows 30 minutes after Stop. By the locked rule an unproven gate counts as a fail, so no route is cleared
  yet. One short session would settle it. So would keeping the windows longer, because that limit is ours.
- **Best one-tap route:** a shared Shortcut. $0, about 75 s to set up, one tap after each session.
- **Best hands-off route:** [Conduit](https://apps.apple.com/us/app/id6786544769), a free open-source store app. It sends
  start, end and the Watch's hardware code.
- **Our side is not ready.** MirrXor has no address that accepts readings, and its importer keeps only time and BPM. Our
  current source rule would also mark every Watch reading from these routes as unknown.

## What a locked iPhone allows

1. **Health closes 10 minutes after locking** and opens again at the next unlock. It is stored as Protected Unless Open
   (`NSFileProtectionCompleteUnlessOpen`), not as Complete Protection
   ([Apple](https://support.apple.com/guide/security/protecting-access-to-users-health-data-sec88be9900f/web)).
2. **Readings that arrive while it is locked wait in a temporary file** until that unlock. Apps that ask get
   [an error](https://developer.apple.com/documentation/healthkit/hkerror/code/errordatabaseinaccessible).
3. **"Allow Running When Locked" does not change this.** The [iOS 27 switch](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/10.0/ios/27)
   lets a Shortcut start without asking. It
   [does not let it read Health](https://help.healthyapps.dev/en/health-auto-export/automations/schedule-automations-using-shortcuts/).
4. **Users hit it.** Timed runs reached one server
   [twice in three days](https://dev.to/rudratosh/apple-wont-give-you-an-api-for-your-health-data-a-free-shortcut-will-heres-the-whole-pipeline-1j9k)
   (October 2026). A log from iOS 27.0 says
   ["Protected health data is inaccessible"](https://github.com/noebrito/conduit/issues/33) (December 2026). A
   [Chinese guide](https://github.com/Aimee1129/apple-health-shortcuts-mcp/blob/main/GUIDE.zh-CN.md) warns of it (July 2026).

**Ways around it.** The same Apple page lets an app that runs a workout session on the phone read Health while it is
locked. That could help our companion, not a Shortcut. iPhone Mirroring
[unlocks the phone's keys](https://help.apple.com/pdf/security/en_US/apple-platform-security-guide.pdf) (p. 67) while a Mac
uses it, so a Mac user may be able to click the Shortcut without touching the phone. That is derived, not documented for
Health, and Mirroring is [not offered in the EU](https://support.apple.com/en-us/120421). The Watch can also broadcast
without the phone.

**Triggers.** Apple lists
[20 that can run without asking](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/10.0/ios/27),
among them time of day, Wi-Fi, charger, NFC, message, Apple Watch workout and app. The three
[new in iOS 27](https://support.apple.com/en-us/149045) (notification, keyboard, screenshot) are not on the list. Opening
an app is the useful one, because the phone is then unlocked.

## Comparison

| Route | Setup, s | Cost | Xcode or developer account | Works locked | Start, end, Watch or Oura | Delay | Best for |
|---|---:|---|---|---|---|---|---|
| **Shortcut, one tap** | 75 | $0 | No | No | Start, end, source name | At the tap | **After a session** |
| **Shortcut when an app opens** | 125 | $0 | No | No | Same | At the next opening | After a session, hands-off |
| **Conduit** | 110 | $0 | No | No | **Full:** start, end, name, bundle ID, `Watch7,1` | 5 min or more. One user waited 24 min | After a session, hands-off |
| [HealthSave](https://apps.apple.com/us/app/id6759843047) | 115 | $0 by hand, $24.99 once in background | No | No | Start, end, source name | At the tap, 4 taps | After a session, to a Mac |
| [Health Auto Export](https://apps.apple.com/us/app/health-auto-export-json-csv/id1115567069) | 125 | $1.99 a month, $6.99 a year or $24.99 once | No | No | **Short:** no end | 5 min setting, not guaranteed | Not this |
| Bluetooth from the Watch ([HeartTX](https://matves.eu/hearttx/)) | 70 | $0 | No | **Yes**, no phone involved | **Short:** BPM only | Under 10 s | Live display |
| Bluetooth through the phone ([HeartCast](https://apps.apple.com/us/app/id1499771124)) | 75 | $0 | No | Not documented | **Short:** BPM only | Live, no figure | Live display |
| Oura API | 80 | Oura membership | No | Reading the cloud, yes. The ring's own sync, not documented | **Short:** time, always the ring | After the ring syncs, no figure | Ring only, any phone |
| Google Health API | 185 | $0 | No | Not documented | **Short:** time, app, device type | No figure | Fallback |
| [HC Webhook](https://play.google.com/store/apps/details?id=com.hcwebhook.app), Android | 155 | $14.99 once | No | No rule found | Time, app, device type | 15 min or more, or on request over Wi-Fi | Android |
| [Health's XML export](https://support.apple.com/guide/iphone/share-your-health-data-iph5ede58c3d/ios) | 0 | $0 | No | No | **Full** | By hand, about 30 s and a wait | Checking the others |
| Our companion, `7948771` | Not on this scale | Not checked | **Yes** | Not today | **Full** | Under 15 s in a workout | Live and private |

"At the tap" covers only readings that have already reached the phone.

**How setup was counted.** 5 s a tap, 15 s a typed value, 30 s an install, 60 s a purchase or sign-in, as locked.
Shortcut from a ready-made link: 12 taps and a token, 25 s more for the Action button. Built by hand it takes minutes.
App trigger: 10 more taps. Conduit: install, 2 values, 10 taps. HealthSave: install, 2 values, 11 taps. Health Auto
Export: install, purchase, 7 taps with a
[setup link](https://help.healthyapps.dev/en/health-auto-export/automations/deep-link/). HeartTX: install, 8 taps.
HeartCast: one more. Oura: sign-in, 4 taps. Google: install, 2 sign-ins, 7 taps. HC Webhook: install, purchase, 1 value,
10 taps.

**Shortest background setting.** Conduit 5 minutes, Health Auto Export whole minutes, HealthSave Pro and HC Webhook 15
minutes, Health Data Export hourly. The phone decides the real time in every case.

### Gates

`?` means no evidence found, which counts as a fail.

| Route | G1 no build | G2 fields | G3 locked | G4 hands-free | G5 direct | G6 in time | G7 $0 | G8 120 s |
|---|---|---|---|---|---|---|---|---|
| Shortcut, one tap | yes | yes | no | no | yes | **?** | yes | yes |
| Shortcut when an app opens | yes | yes | no | once unlocked | yes | **?** | yes | no |
| Conduit | yes | full | no | once unlocked | yes | **?** | yes | yes |
| HealthSave by hand | yes | yes | no | no | yes | **?** | yes | yes |
| Health Auto Export | yes | short | no | once unlocked | yes | ? | no | no |
| HeartTX | yes | short | yes | yes | **no secret** | **live** | yes | yes |
| HeartCast | yes | short | ? | no | no secret | ? | yes | yes |
| Oura API | yes | short | ? | yes | no | ? | no | yes |
| Google Health API | yes | short | ? | ? | no | ? | yes | no |
| HC Webhook | yes | yes, see Android | ? | yes | yes | ? | no | no |
| Health's XML export | yes | full | no | no | no | ? | yes | yes |

## Ranking

**After a session.** No route meets the rule today, so by rule 5 the companion stays the only cleared path. If the
delay turns out to be under 30 minutes, this is the order:

1. **Shared Shortcut.** One tap, like Conduit's own Shortcuts action, and quicker to set up.
2. **Conduit.** Better fields, and often no tap at all. Its button "Sync now"
   [only sends what is already queued](https://github.com/noebrito/conduit/blob/v1.10.3/ios/Conduit/ViewModels/HomeViewModel.swift).
   A fresh read needs its Shortcuts action. **Almost every data type
   [is on at first](https://github.com/noebrito/conduit/blob/v1.10.3/docs/webhook/SUPPORTED_TYPES.md)**, including workout
   routes, so users must allow only heart rate, SpO₂ and breathing rate.
3. **HealthSave.** Four taps. Accepts plain http to a Mac at home.
4. **Health Auto Export.** Paid, and saves no action over Conduit.

**Live.** The rule asks for a secret, and Bluetooth heart rate has none. HeartTX says nearby devices
[can connect without a code](https://matves.eu/hearttx/). So private live comparison needs the companion. My own view,
outside the rule: offer Bluetooth as an opt-in display and never as a label.
[Chrome on a Mac](https://developer.chrome.com/docs/capabilities/bluetooth) can read it after a click,
[Safari cannot](https://github.com/WebBluetoothCG/web-bluetooth/blob/main/implementation-status.md).

**Oura.** Ring only: use the API. Ring and iPhone: Apple Health is finer. **Android:** HC Webhook, or a small signed app if
it has to be free.

**Wording.** Never promise sending from a locked phone. Say "the next time you unlock your iPhone".

## What each route sends

| Route | Start and end | Precision | Source | SpO₂, breathing rate |
|---|---|---|---|---|
| Shortcut | [Start Date, End Date](https://matthewcassinelli.com/actions/get-details-of-health-sample/) | [Seconds](https://support.apple.com/guide/shortcuts/technical-standards-apdfd459e13d/10.0/ios/27) in ISO 8601, finer only with a [custom format](https://support.apple.com/guide/shortcuts/custom-date-formats-apd8d9b19184/10.0/ios/27) | `Source`, a name. No device, model or bundle ID | Most Health types |
| [Conduit 1.10.3](https://github.com/noebrito/conduit/blob/v1.10.3/docs/webhook/PAYLOADS.md) | `startUnixMs`, `endUnixMs` | Milliseconds | `source.name`, `bundleId`, `productType` | Yes |
| [HealthSave](https://github.com/umutkeltek/healthsave-observatory/blob/main/API.md) | `startDate`, `endDate` | Milliseconds | `source`, a name. `device` is the iPhone that sent it | Yes |
| [Health Auto Export](https://help.healthyapps.dev/en/health-auto-export/export-format/health-metrics/) | `date` only, with `Min`, `Avg`, `Max` | Seconds | `source`, a name | `qty`, `date`, `source` |
| [Actually Free Health Data 1.0](https://github.com/elijahmurray/actually-free-health-data) | `date`, and `end` if different | Seconds | `source`, a name | No |
| [Health's XML export](https://github.com/dogsheep/healthkit-to-sqlite/blob/main/tests/export.xml) | `startDate`, `endDate` | Seconds | `sourceName`, `sourceVersion`, `device` with maker, model and `hardware:Watch…` | Yes |
| [Oura API](https://cloud.ouraring.com/v2/static/json/openapi-1.44.json) | `timestamp`, `timestamp_unix` | Millisecond field | `source` is awake, rest, sleep, workout, live or session | Nightly SpO₂ average |
| [HC Webhook](https://github.com/mcnaveen/health-connect-webhook/blob/main/docs/webhook.md) | `time` | Not stated | `metadata.data_origin` and `device` maker, model, type | Yes |
| [Google Health API](https://developers.google.com/health/reference/rest/v4/users.dataTypes.dataPoints) | `sampleTime` | Not stated | `platform`, app, device type | Not checked |
| [Bluetooth heart rate](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/HRS_v1.0/out/en/index-en.html) | None | None | None | No |

- **Watch or Oura: yes. The Watch's own sensor: no.** Conduit's bundle ID and product type prove that a Watch saved the
  reading. They cannot show whether a chest strap paired with that Watch measured it. That takes `HKDevice`, and
  [our companion's rule](https://github.com/qxlsz/mirrxor/blob/7948771/watch_reference/Reference.swift) calls a reading
  without it unknown. Among routes open to new users, only exports made by hand contain it.
- **Source names** tell "Oura" from "Jane's Apple Watch" only while nobody renames anything. They often hold the owner's
  name, so treat them as personal data.
- **SpO₂ and breathing rate add little.** The Watch tracks breathing rate
  [during sleep](https://support.apple.com/guide/watch/crpxel1lvun9/watchos) and SpO₂
  [on demand or now and then](https://support.apple.com/en-us/120358). A five-minute session has neither, unless the user
  takes a 15-second SpO₂ reading.
- **Start a workout on the Watch first.** Without one, Health gets a heart rate every 30 s on a Series 12 and about every
  5 minutes on older models ([cadence brief](https://github.com/qxlsz/mirrxor/blob/12d471e/docs/wearables.md#what-the-sources-say)).
  That is too sparse for 20 s windows.

### Other apps from the plan and found on the way

- **HealthFit** ($6.99) sends workouts to fitness services and files. Its store page names no webhook.
- **QS Access** is not in the US store.
- **Simple Health Export CSV** is free, works by hand and was last updated in October 2022. An independent
  [parser](https://github.com/Chen-Lim/Apple-Health-Resonator-CLI/blob/HEAD/src/parser/csv_reader.rs) expects start, end,
  source name and device.
- **[Health Data Export](https://apps.apple.com/us/app/id6758620223)** is free and posts to an https address by itself. Its
  fields are not published.
- **[Hozz](https://github.com/brandomoore/Hozz)** sends source and device in full, but its beta takes no new testers.
- **[Health Data Relay](https://health-data-relay.lgtm.page/reference/schema/)** sends heart rate as daily statistics.

By their makers' own statements, none of the bridge apps in these tables keeps readings on a server. They post to the
address the user types. Oura and Google hold them in their own clouds.

## Oura

- **API.** Heart rate comes at [5-minute steps](https://cloud.ouraring.com/v2/docs). The ring measures one minute in every
  five while still, and can [skip up to 30 minutes](https://support.ouraring.com/hc/en-us/articles/4410656562579-Heart-Rate-Graph).
  Background data "may update periodically", with no figure. Heart rate is not among the notification types, so MirrXor has
  to ask again. A separate workout rate is not documented. Personal tokens ended in December 2025, and an app may have
  10 users before Oura approves it.
- **Apple Health.** Oura writes heart rate [in one-minute intervals](https://support.ouraring.com/hc/en-us/articles/360025438734-Apple-Health-Integration)
  and a nightly average breathing rate. SpO₂ is not on the list.
- **Health Connect.** It writes [heart rate and HRV](https://support.ouraring.com/hc/en-us/articles/10786105824531-Health-Connect-by-Android-Integration).
  SpO₂ and breathing rate are not on the list.
- **Trap.** Oura also imports heart rate from both stores. Turn that off before comparing ring and Watch.

## Android

- **No web page can do it.** Health Connect lives on the phone and is read by
  [Android apps with a permission](https://developer.android.com/health-and-fitness/health-connect/read-data). I found no web interface.
- **HC Webhook does it from the Play Store.** It sends one-minute averages until the user picks Full. The Mac can also
  [ask it over Wi-Fi](https://github.com/mcnaveen/health-connect-webhook/blob/main/docs/local-http.md). Turn on its token.
  A Health Connect heart-rate sample has a time and no end, so I count the fields as complete.
- **Free options fall short.** Home Assistant's app sends [only the last value](https://companion.home-assistant.io/docs/core/sensors/).
  [Health.md](https://play.google.com/store/apps/details?id=com.healthmd.android) can post to a user's address, with limits I did not check.
- **Google Health API.** Google's free app collects [Apple Health and Health Connect](https://support.google.com/googlehealth/answer/14236613),
  so a sign-in alone could work on both phones. Google then holds the readings, and an app is
  [limited to 100 users](https://developers.google.com/health/app-verification) until a security review.

## What MirrXor needs first

1. **Keep the fields.** [`parseHealth`](https://github.com/qxlsz/mirrxor/blob/b7c3094/webapp/public/correlation.js) drops the
   end and the source. The [source rules](https://github.com/qxlsz/mirrxor/blob/12d471e/docs/wearables.md) need both devices kept apart.
2. **Decide about readings without `HKDevice`.** I would show them as provisional pairs with their source named, and leave
   the companion's rule for labels as it is.
3. **Add a receiver.** At `e1e43b3` no web address takes readings. `/api/send` allows 1,024 bytes and wants an exact Origin
   header and an encrypted box, which these tools cannot make. A new one needs a revocable token per user, 1 MB, repeats
   dropped by `uuid` or by start, source and value, and success only after storing. Conduit's
   [test message](https://github.com/noebrito/conduit/blob/main/docs/webhook/HTTP_CONTRACT.md) has no readings and must pass.
4. **Start with the Mac.** [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) gives it an https
   address, and the phone can [connect on demand](https://tailscale.com/docs/features/client/ios-vpn-on-demand). Posting to
   mirrxor.com would put readable Apple Health data on a server, which the dashboard avoids today.
5. **Keep camera windows longer** than 30 minutes, on the device only.

### The Shortcut

1. `Find Health Samples`: Heart Rate, start date in the last 1 day, latest first, limit 1000.
2. `Get Details of Health Sample` on the whole list, once each for Start Date, End Date, Value and Source. A loop
   [is slow](https://github.com/mm/heartbridge#shortcuts-data-format).
3. `Format Date`, custom `yyyy-MM-dd'T'HH:mm:ss.SSSXXX`.
4. `Get Contents of URL`: [POST with JSON](https://support.apple.com/guide/shortcuts/request-your-first-api-apd58d46713f/10.0/ios/27) and the token in a header.

```json
{"v":1,"type":"HeartRate","unit":"count/min","start":["2026-12-29T16:00:05.120-08:00"],"end":["2026-12-29T16:00:05.120-08:00"],"value":["71"],"source":["Apple Watch"]}
```

- **Sharing.** One [iCloud link](https://support.apple.com/guide/shortcuts/share-shortcuts-apdf01f8c054/10.0/ios/27) installs it, and an
  [import question](https://support.apple.com/guide/shortcuts/add-import-questions-to-shared-shortcuts-apdf330fd3a0/10.0/ios/27) asks for the token. Since iOS 27 a
  shared shortcut [carries its automation](https://support.apple.com/en-us/149045). Whether it arrives switched on is not documented.
- **Starting it.** [Action button](https://support.apple.com/guide/shortcuts/run-shortcuts-with-the-action-button-apdfea15680b/10.0/ios/27),
  [Back Tap](https://support.apple.com/guide/shortcuts/run-shortcuts-tapping-iphone-apd897693606/10.0/ios/27), Control Center or a Home Screen widget. The dashboard
  can also [open it by link](https://support.apple.com/guide/shortcuts/run-a-shortcut-from-a-url-apd624386f42/10.0/ios/27) with the session times. I found no Apple
  page that puts a Shortcut on the Lock Screen.
- **Large results** may need [Allow Sharing Large Amounts of Data](https://support.apple.com/guide/shortcuts/adjust-privacy-settings-apd961a4fc65/10.0/ios/27).
- **A day of overlap** repairs a failed run, if the receiver drops repeats.

## Predictions, scored

| # | Result |
|---|---|
| P1 Shortcut fields | **Held.** Start, end, value, unit, source name, also type, name and duration |
| P2 Whole seconds | **Held** for ISO 8601. Whether a custom format gets real fractions is open |
| P3 Locked phone | **Mostly held.** The delay is 10 minutes. Refuted in one point: apps with a workout session may read |
| P4 Triggers | **Held** for those that matter |
| P5 Not live through Health | **Held** |
| P6 Health Auto Export | **Held.** Paid, direct, merged by default, no end |
| P7 Only Bluetooth is live, without a time | **Held** |
| P8 Shortcut on the Watch | **Open** after two searches |
| P9 Oura | **Held** |
| P10 Android | **Held** |
| P11 Mac starts it by a shared Focus | **Open.** Apple says a Focus [follows to other devices](https://support.apple.com/guide/mac-help/mchl74e8c77b/mac). Nothing says that starts an automation. The lock rule would still apply |

I did not expect the free apps with full fields, automations inside shared Shortcuts, or Oura being finer through Apple
Health than through its own API.

## Limits

- **Shortcut field names** are not in Apple's guide. They come from an action directory and users' shortcuts. Apple's label
  file in macOS 27.3 has the same words, without saying which action they belong to.
- **Pages I could not read.** Five Apple forum threads were rate-limited and three sites refused, so nothing here rests on
  them. One title says watchOS 27 workouts [record almost no heart rate](https://developer.apple.com/forums/thread/849181) on a
  Series 10. If that is right, it hits every route here. Check it first.
- **A conflict.** Apple says a Watch app [cannot advertise over Bluetooth](https://developer.apple.com/documentation/corebluetooth/cbperipheralmanager).
  HeartTX and [HeartBLE](https://apps.apple.com/us/app/id6758879454) ($14.99 after a trial) do, and HeartBLE's reviewers say
  it works. Apple could stop it. I found no report of a Mac browser as the receiver.
- **Small apps.** Conduit has two US ratings. Any of them can change or disappear.
- **Changes to the plan.** Conduit, HealthSave, HC Webhook and the Google Health API were not in it. By the letter HC Webhook
  fails G2 because it sends no end. I counted it as passed, since Health Connect has none to send.

## Next decision

**Approve one consented session on the owner's own devices, about 20 minutes, before any code.** It should answer, in order:

1. Does a Watch workout still save a reading about every 5 s, and how long until the phone shows them, locked and unlocked?
2. What does the Shortcut return: fractions of a second, matching list order, how many prompts?
3. Does it read 5 and 15 minutes after locking, through iPhone Mirroring, and on the Watch itself?

If readings arrive within 30 minutes, build the Mac receiver and the shared Shortcut, then add Conduit. If not, keep the
windows longer first.

## Plan, locked before browsing

Written from memory and from this repository only. No web page was opened for this sprint before this commit.
Read beforehand: the dashboard at `b7c3094`, its delayed comparison at `8003662`, the source rules at `12d471e`,
the trace contract at `ebd0115` and the native companion at `7948771`.

### Decision record

- **Claim and gap.** Someone with a Mac, an iPhone and an Apple Watch can send heart rate, SpO₂ and breathing rate to
  MirrXor after one setup, without Xcode, a developer account or an app of ours. Today the dashboard takes readings only
  by paste or file, and the companion has to be built in Xcode. Nobody here has checked what a Shortcut or a store app
  really sends, or what iOS lets it read while the phone is locked.
- **Closest rivals.** The native companion. The paste Shortcut at `8003662`. Health's own XML export, which should have
  every field but no automation.
- **Value.** A pass gives testers a path today. A fail shows that only a signed companion will do, and why.
- **Decisive evidence.** The documented fields of each route, and Apple's rule for Health data on a locked phone.
- **Bounds.** Documents only. No phone, purchase, account, participant data or production code. Every result will be
  "documented", never "tested".

### Questions

1. **Shortcuts.** Which fields does `Find Health Samples` give, and to what precision? Which automations run without asking,
   and what happens to a Health read while the phone is locked? What is the shortest one-tap path to a URL?
2. **Store apps.** Price, exact JSON, shortest interval, behaviour while locked, and who sees the data.
3. **Oura and Android.** Oura's own API against Apple Health and Health Connect. Can a Play Store app or a web page
   forward Health Connect, or does Android need a small signed app?
4. **Choice.** Which route for live comparison, and which for comparison after a session?

### Routes

| | Route |
|---|---|
| R1 | Shortcut started by one tap, posting to a URL |
| R2 | The same Shortcut started by an automation |
| R3 | The same Shortcut run on the Watch |
| R4 | Health Auto Export, free and paid |
| R5 | HealthFit, QS Access, Simple Health Export CSV and similar apps |
| R6 | Store apps that pass on live Watch heart rate over Bluetooth or the local network |
| R7 | Oura API v2 |
| R8 | Android: store bridges for Health Connect, or a web page |
| R9 | Health's own XML export, as the reference for fields |

### Gates

A gate passes only on evidence. Without it the entry reads "unverified" and counts as a fail in the ranking.

| Gate | Passes only if |
|---|---|
| G1 No build | No step needs Xcode, a developer account, a certificate or sideloading |
| G2 Fields | Every reading arrives with start, end, value and a source that tells Watch from Oura, with times good to 1 s. **Full** if a model or bundle identifier comes too. **Short** if end or source is missing or readings are merged |
| G3 Locked | New readings can still be read an hour after the iPhone was locked |
| G4 Hands-free | After setup, a session needs no action on the phone |
| G5 Direct | It posts to an address the user sets, with a secret, and no vendor server sees the readings |
| G6 In time | **Live**: within 10 s of the reading, when the dashboard drops it. **Soon**: within 5 min, the limit of the steady gate. **Later**: within 30 min of Stop, when the dashboard forgets the camera windows |
| G7 Free | $0, with any subscription the route needs |
| G8 Quick | At most 120 s to set up |

Setup time is an estimate from the documented steps, on a scale fixed now: 5 s per tap or switch, 15 s per value typed or
pasted, 30 s per app install, 60 s per account, purchase or sign-in.

### Evidence rule

- **A** is a live official page, read itself. **B** is a vendor's schema, source code or published payload. **C** is a dated
  first-hand report from a user or developer, in English or Chinese.
- Field names need A or B. Prices need the live store page. The lock rule needs A and at least one C.
- Search summaries and memory are leads, not evidence. If sources conflict, both are reported and the worse one counts.
- Stop when each gate has evidence, or after two separate attempts to find it have failed.

### Predictions

| # | Expected | Confidence | Refuted if |
|---|---|---:|---|
| P1 | `Find Health Samples` gives start, end, value, unit and the name of the source. No device, model or bundle identifier | 85% | A documented detail shows one |
| P2 | ISO 8601 dates from Shortcuts stop at whole seconds. Fractions need a custom format | 75% | Default output carries fractions, or no format can |
| P3 | Neither Shortcuts nor any app can read Health on a locked iPhone. Access ends some minutes after locking, not at once | 90%, delay 70% | Apple documents a way to read it |
| P4 | Any automation can be set to run without asking. The lock is the limit, not the trigger. Only opening an app implies an unlocked phone | 75% | A trigger that matters here always asks |
| P5 | No route through the iPhone's Health store is live. Watch readings arrive there in batches, with no delay documented by Apple | 80% | A documented bound of 10 s or less |
| P6 | Health Auto Export charges for REST automation, posts straight to the user's URL, and by default merges heart rate into minimum, average and maximum without an end | 80% | Its schema shows single readings with an end by default, or REST is free |
| P7 | Only R6 is live, and it loses the time of the reading | 65% | Another route passes G6 live, or R6 carries the time |
| P8 | A Shortcut on the Watch can read Health while the phone is locked | 35% | The action is missing on the Watch, or needs the phone |
| P9 | Oura's API gives a time without an end, every 5 min in daytime, and only after the ring has synced | 85% | An end time, or delivery before a sync, is documented |
| P10 | No web page can read Health Connect. At least one Play Store app can forward it to a user's own server | 70% | A browser interface exists, or no such app is in the store |
| P11 | The Mac can start the phone's Shortcut without a touch, by switching a Focus that both devices share | 50% | A shared Focus does not start automations |

A prediction without evidence either way stays open and is reported as open.

### Decision rule

1. **Live.** Recommend the route that passes G1, G5 and G6 live. If none does, live comparison needs the signed companion.
2. **After a session.** Among routes that pass G1, G2, G5, G7 and at least G6 later, take the one with the fewest seconds
   per session, then the shorter setup. Name a paid route only if it saves an action.
3. **Wording.** If P3 holds, MirrXor must not promise sending from a locked phone. It may promise "the next time you
   unlock it".
4. **Oura and Android** get their own answer. If no store route passes G1, G2 and G5 on Android, recommend a small signed app.
5. **No-go.** If no route meets rule 1 or rule 2, the companion stays the only path.
