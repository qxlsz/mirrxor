# Hard limits for reading a wearable on a Mac or in a browser

STATUS: finished December 29, 2026. Read only. No sensor, Watch, iPhone or Health data was used.
[The plan](#locked-plan) was pushed as [60ec67c](https://github.com/qxlsz/mirrxor/blob/60ec67c/docs/watch-stream-ble-continuity.md)
before the first search, and its text has not changed.

- **A Mac cannot read Apple Health.** Not with a Mac app, with Mac Catalyst, with an iPhone app running on the Mac or
  through iCloud. Up to macOS 27.3, Apple's own text settles it for apps, and iCloud simply offers no way.
- **Continuity never hands over a reading.** It shows the iPhone's picture on the Mac, or a person moves a file.
- **An Apple Watch can act as an ordinary Bluetooth heart rate sensor, with no iPhone app.** I predicted the opposite, and
  Apple's documentation says it is impossible. Yet Watch-only apps in the App Store do it, and one developer confirms it
  on watchOS 27.0.1. Apple does not support it and could end it.
- **Go for a heart rate sensor read by the page itself**, in Chrome or Edge. Nothing to install beyond the browser, about one
  packet a second, and the live site's headers already allow it. Safari cannot do it.
- **No route here gives live blood oxygen.** None of the sensors asked about sends it this way.

**One check comes first**, because it decides what the page may promise Watch owners: [does Chrome on a Mac see such a
Watch?](#the-check) I found no report either way. It takes 30 minutes and no build.

## 1. All 20 routes

The verdict words are [defined in the plan](#verdict-words). **Z0** needs nothing installed. **Z1** needs an app on the Mac or the
Watch only. **Z2** needs something on the iPhone, or a person moving a file. A dash means there is no working route.

| Route | | Verdict | What decides it |
|---|---|---|---|
| **A1** Mac app | – | **Blocked** | On macOS 13 and later ["your app can’t read or write HealthKit data"](https://developer.apple.com/documentation/healthkit/hkhealthstore/ishealthdataavailable%28%29). Apple's [40 capabilities for Mac apps](https://developer.apple.com/help/account/reference/supported-capabilities-macos) leave HealthKit out. Developers got `false` on [macOS 26](https://brtkwr.com/posts/2026-03-21-converting-apple-health-workouts-to-garmin/), [26.6.2](https://github.com/jnnabugwu/steady/issues/97) and [27](https://github.com/liyuankui/ikit/issues/24) (Chinese), and so did this Mac on 27.3 |
| **A2** Mac Catalyst, **A3** iPhone app on a Mac | – | **Blocked** | The limit is the machine, not the kind of app. Macs ["don’t have a copy of the HealthKit store"](https://developer.apple.com/documentation/healthkit/about-the-healthkit-framework). I opened no device report for these two |
| **A4** iCloud | – | **Not offered** | Health is [end-to-end encrypted](https://support.apple.com/en-us/102651), and Apple's [data export](https://support.apple.com/en-us/102208) leaves out what Apple cannot decrypt. An app reaches only [containers it holds entitlements for](https://developer.apple.com/documentation/cloudkit/ckcontainer). The [iCloud guide](https://support.apple.com/guide/icloud/welcome/icloud) never names Health |
| **A5** Encrypted iPhone backup on the Mac | Z2 | **Works**, as history | Apple lists ["Health data"](https://support.apple.com/en-us/108353) in it. An open tool [read the whole Health database](https://github.com/slammingprogramming/iOS-backup-explorer/releases/tag/v2.2.0) from a real iOS 26.6 backup. It takes the backup password and a copy of the whole phone |
| **B1** Watch as a built-in sensor | – | **Not offered** | Nothing in Apple's [feature list](https://support.apple.com/en-us/149077) up to watchOS 27.3.1. In Apple's own features the Watch [receives from a sensor](https://developer.apple.com/documentation/watchos-release-notes/watchos-27-release-notes) |
| **B2** Watch app that advertises | Z1 | **Blocked on paper, works in the field** | [Section 2](#2-the-watch-as-a-bluetooth-sensor) |
| **B3** Watch app that connects to an advertising Mac | Z1 | **Open** | Both halves are documented. A Watch app gets [two Bluetooth connections](https://developer.apple.com/videos/play/wwdc2022/10135/), and Macs [may advertise](https://developer.apple.com/documentation/corebluetooth/cbperipheralmanager). A developer [did it with an Android receiver](https://github.com/doudar/grupetto/pull/131). I found nobody who did it with a Mac |
| **B4** GymKit | – | **Not offered** | The Watch pairs at the machine's [contactless reader](https://support.apple.com/guide/watch/use-gym-equipment-apd15b0268fd/watchos). Apple's test app is ["For use by MFi Licensees only"](https://apps.apple.com/us/app/gymkit-certification-assistant/id1537439501) |
| **B5** Other Apple hardware | Z0 | **Works** for Powerbeats Pro 2 | Apple has you pick ["Powerbeats HR"](https://support.apple.com/guide/beats/devbce04ee52/web) on the equipment. [DC Rainmaker](https://www.dcrainmaker.com/2025/09/airpods-pro-3-in-depth-sports-fitness-review.html) finds a standard signal there and none from AirPods Pro 3. His first try [on a Mac failed](https://www.macrumors.com/2025/02/27/powebeats-pro-hr-tracking-gym-equipment-no-music/) |
| **C1** Handoff, Universal Clipboard | – | **Not offered** | The Watch's [Handoff list](https://support.apple.com/guide/watch/hand-off-tasks-apdc40081790/watchos) has neither Heart Rate nor Health. [Each app defines](https://developer.apple.com/documentation/foundation/nsuseractivity) its own activities. The clipboard holds what a person copied |
| **C2** iPhone Mirroring | Z0 | **Pixels only** | Health [opens in the window](https://healthapi.app/guides/view-apple-health-data-on-mac-pc). A program gets [the picture](https://developer.apple.com/documentation/screencapturekit), with permission. [Not in the EU](https://support.apple.com/en-us/120421) |
| **C3** Widgets, Live Activities, notifications | Z0 | **Pixels only** | iPhone widgets since [macOS 14, Live Activities since 26](https://support.apple.com/en-us/108046). I found no call that reads them |
| **C4** AirDrop | Z2 | **Not offered** | Mac apps can [send](https://developer.apple.com/documentation/appkit/nssharingservice/name/sendviaairdrop). Nothing documented receives. A person can AirDrop a Health export, but [one developer](https://brtkwr.com/posts/2026-03-21-converting-apple-health-workouts-to-garmin/) found 23 heart rates in it for a run with 513 in HealthKit |
| **C5** MultipeerConnectivity | – | **Not offered** | It needs our app at both ends, lists no watchOS and is [deprecated since 27.0](https://developer.apple.com/documentation/multipeerconnectivity/mcsession) in favour of Network framework |
| **C6** Watch unlock for the Mac | – | **Not offered** | The call [answers true or false](https://developer.apple.com/documentation/localauthentication/lacontext/evaluatepolicy%28_:localizedreason:reply:%29). WatchConnectivity works [only on Watch and iPhone](https://developer.apple.com/documentation/watchconnectivity/wcsession/issupported%28%29) |
| **C7** Shortcuts on the Mac | – | **Open** | Sources disagree. Apple's Mac guide [names "Find Health Samples"](https://support.apple.com/guide/shortcuts-mac/intro-to-find-and-filter-actions-apd3c845e881/mac). One developer [found no such action](https://educalvolopez.com/en/blog/datos-personales-en-tu-web-iphone-endpoint-firmado) on a Mac, another [broke a shortcut](https://github.com/akutishevsky/nutrition-mcp/pull/207) by saving a Health action there. Without a Health store there is nothing to find. Searching for the action in Shortcuts on a Mac settles it |
| **D1** Chrome or Edge with a sensor | Z0 | **Works** | [Section 3](#3-a-sensor-read-by-the-page) |
| **D2** Safari, Firefox, any browser on iPhone | – | **Blocked** | WebKit closed the request as [WONTFIX](https://bugs.webkit.org/show_bug.cgi?id=101034) and [cites](https://webkit.org/tracking-prevention/) fingerprinting and security. [Missing](https://caniuse.com/web-bluetooth) up to Safari 27.4, its preview and Firefox 165. Chrome on iPhone [uses WebKit](https://github.com/whatwg/bluetooth/blob/main/implementation-status.md#unsupported-platforms) |
| **D3** Pulse oximeter in Chrome | Z0 | **Open** | A standard service, `0x1822`, exists. One sensor, the c-med alpha, [is confirmed](https://github.com/XCSoar/XCSoar/pull/2972) to use it, while many cheap finger clips [use private formats](https://dev.to/lunacode/leer-un-pulsioximetro-nordic-uart-en-kotlin-basandose-solo-en-especificaciones-publicas-96f). I found no report of a browser reading one. One such device and Chrome would settle it |
| **D4** Mac app, for Safari users | Z1 | **Works** | It needs [a usage text](https://developer.apple.com/documentation/bundleresources/information-property-list/nsbluetoothalwaysusagedescription) and, if sandboxed, [one permission](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.device.bluetooth). A Polar H10 was [read this way on a MacBook](https://forums.zwift.com/t/polar-h9-h10-no-signal/659847/59) in December 2026 |

## 2. The Watch as a Bluetooth sensor

**On paper it is impossible.** "In watchOS, tvOS, and visionOS, you can’t advertise services using a CBPeripheralManager
object because support for doing so is unavailable" ([Apple](https://developer.apple.com/documentation/corebluetooth/cbperipheralmanager)). The 26.5 and 27.3 SDKs mark the normal calls for creating the
manager, and all calls for creating its services, as unavailable on watchOS. A normal build [stops with an error](https://github.com/mrnoh99/BikeCom/pull/3) (Korean).

**In the field it works.** The mark only stops the compiler. [Watch HR Bridge](https://github.com/andrewhdurnford/watch-hr-bridge/blob/bf84150/Watch/WatchBroadcaster.m#L32-L102), which is open source, creates the same objects through the
Objective-C runtime and publishes `0x180D` with `0x2A37`. The first three apps below have no iPhone app that could relay.

| App | Evidence |
|---|---|
| [HeartTX](https://matves.eu/hearttx/), Watch only, free | Its developer's test: Apple Watch Ultra on watchOS 27.0.1 to Zwift on Apple TV, "No iPhone relay". The page says other receivers are untested |
| [HeartBLE](https://apps.apple.com/us/app/heartble-heart-rate-monitor/id6758879454), Watch only, paid after 7 days | Since March 2026. Reviews from six countries name a Series 9, a Series 11 and an Ultra 3 with bike computers, Zwift and a PC. One says "no phone in the middle", another "可以连上码表单独使用" (connects to the bike computer and works on its own). One could not connect |
| [Watch HRM BLE](https://apps.apple.com/us/app/watch-hrm-ble/id6816242462), Watch only, free | Since October 2026. One reviewer feeds a Wahoo bike computer |
| [心率广播](https://apps.apple.com/cn/app/id6473728264), version 4.4 | October 10, 2026: "手表直连运动设备，无需手机，兼容部分设备", direct from the Watch, no phone, some devices |

I did not count [心率广播助手](https://apps.apple.com/cn/app/id6793928544). It claims the same, and a reviewer calls that false ("手表无法直连，假的"). Vendors that relay
through the iPhone [still say it cannot be done](https://bpm.watch/guides/apple-watch-heart-rate-on-mac).

**What a Watch owner would get, if the check passes**

- Nothing on the iPhone, and no code, link, relay or cloud.
- BPM only. The open source version sends no beat intervals and no contact flag.
- **One packet a second is not one reading a second.** In a workout the Watch attempts ["one heart rate measurement in beats
  per minute (bpm) every five seconds"](https://www.apple.com/health/pdf/Heart_Rate_Calorimetry_Activity_on_Apple_Watch_November_2024.pdf). Watch HR Bridge [repeats the last value every 2 s](https://github.com/andrewhdurnford/watch-hr-bridge/blob/bf84150/Watch/WorkoutManager.swift#L77-L81). A packet carries no time, so an
  old value looks new.
- A Watch changes its Bluetooth address, so expect to pick it again each time. Anyone nearby [can connect without a
  code](https://matves.eu/hearttx/) while it sends.

**What not to do.** App Review rule [2.5.1](https://developer.apple.com/app-store/review/guidelines/#software-requirements) allows public interfaces only, and on watchOS I read these as not public. The apps
above passed, but a watchOS update or a stricter review can end them. We can say "works with". We should not build this into our own Watch app.

### The check

On the owner's own devices, with their consent. The readings stay in Chrome's console.

1. Put HeartTX or Watch HRM BLE on the Watch, start it, then switch the iPhone off.
2. Open mirrxor.com in Chrome on the Mac, so that the live headers are tested too. Paste the lines below into the console
   (View, Developer, JavaScript Console) and pick the Watch. Chrome may want you to type `allow pasting` first.
3. Leave it for 30 minutes, the last 20 with the wrist down. Then type `[worst, (Date.now() - last) / 1000]`. It gives the
   longest gap and the time since the last packet, so a stream that quietly stopped shows up too.

```js
sensor = await navigator.bluetooth.requestDevice({ filters: [{ services: ["heart_rate"] }] });
service = await (await sensor.gatt.connect()).getPrimaryService("heart_rate");
pulse = await service.getCharacteristic("heart_rate_measurement");
last = worst = 0;
pulse.addEventListener("characteristicvaluechanged", () => {
  const now = Date.now(), gap = last ? (now - last) / 1000 : 0;
  last = now; worst = Math.max(worst, gap);
  console.log(gap.toFixed(1) + " s", pulse.value.getUint8(1) + " bpm");
});
await pulse.startNotifications();
```

**Pass:** the Watch is listed, the first line comes within 30 s, and both numbers are under 10. That is the age in seconds
at which the dashboard drops a reading. Note how often the BPM changes, too. If the Watch is not listed,
`about://bluetooth-internals` shows what it announces. One reviewer's bike computer first listed the Watch as a general
sensor, so a heart rate filter may miss it. Only the syntax of these lines has been checked.

## 3. A sensor read by the page

**Go.** All four conditions of [rule 3](#decision-rule) are met, on documents and other people's devices. It is on by default in Chrome
and Edge on a Mac and in Chrome on Android. All five kinds of sensor asked about have the standard service. No header
blocks it. Safari users get a named answer.

### Browsers

| Browser | Web Bluetooth |
|---|---|
| Chrome on macOS and Android | [On by default since 56](https://chromestatus.com/feature/5264933985976320), Android 6 or later. Today's stable is [159](https://chromiumdash.appspot.com/releases?platform=Mac) |
| Chrome on Windows | [Since 70](https://github.com/whatwg/bluetooth/blob/main/implementation-status.md#chrome), Windows 10 version 1703 or later. Linux only behind a flag |
| Edge on macOS and Windows | [Since 79](https://github.com/whatwg/bluetooth/blob/main/implementation-status.md#microsoft-edge) |
| Edge on Android | Microsoft's [policy page](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-browser-policies/defaultwebbluetoothguardsetting) covers it from 138. I found no support table |
| Pages opened inside other Android apps (WebView) | [No](https://github.com/whatwg/bluetooth/blob/main/implementation-status.md#unsupported-platforms) |

The [specification](https://bluetooth.spec.whatwg.org/) is still a draft community report, dated June 3, 2026, and says it is "not a W3C Standard". It now lives at
WHATWG, which [lists it among its own standards](https://github.com/whatwg/sg/blob/main/db.json).

### Sensors

| Sensor | Standard service `0x180D` | Beat intervals in the packet | Watch out for |
|---|---|---|---|
| Polar H10 | Yes, says its [manual](https://support.polar.com/e_manuals/h10-heart-rate-sensor/polar-h10-user-manual-english/manual.pdf) | Yes, [at 1 Hz](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarH10.md) | Asks to be paired, see trap 1 |
| Polar Verity Sense | Yes. Chrome's demo [read 53 BPM](https://forums.zwift.com/t/polar-verity-sense-connects-on-windows-11-but-sends-no-heart-rate-data-in-zwift-firmware-3-0-16/670113) on Windows 11 | [Polar lists](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarVeritySense.md) BPM only, with pulse intervals through its own SDK | Asks to be paired. Its contact flag is "very unreliable" |
| Garmin watch with Broadcast Heart Rate | Yes on [fēnix 7 and Instinct 2](https://www.samdjames.uk/projects/heartrate-sensor/), about every 0.6 s. [Older models](https://www.dcrainmaker.com/2020/01/bluetooth-running-broadcasting.html) broadcast over ANT+ only | Never, in that test | [Has to be switched on](https://www8.garmin.com/manuals/webhelp/GUID-0221611A-992D-495E-8DED-1DD448F7A066/EN-US/GUID-D8D363C2-0690-48D4-95E2-A3557E7D53C2.html) |
| Garmin HRM 600 strap | Yes, [in Chrome](https://github.com/pokle/heart-rate-display), with instructions for a Mac | Yes, same page | Choose the ["open" connection](https://www8.garmin.com/manuals-apac/webhelp/hrm600/EN-SG/GUID-8D1D35CF-B3F7-4A3C-A796-4E8A3160C396-9403.html) |
| Wahoo TICKR | Yes, [follows the standard](https://www.dcrainmaker.com/2020/05/wahoos-tickr-review.html) | Yes, same test | Its successor [TRACKR](https://www.wahoofitness.com/devices/running/heart-rate-monitors/trackr-heart-rate-buy) offers "HRV with a compatible app" |
| Coospo H808S | Yes, [worn beside an H10](https://autonomic.care/insights/hrv/best-hrv-chest-strap-polar-h10-coospo-h808s/) | Yes, same test | The maker promises HRV only in [its own app](https://www.coospo.com/products/h808s-chest-strap-heart-rate-monitor) |

A streaming service, [HypeRate](https://studio.hyperate.io/en/bluetooth-heart-rate-monitor/), lists the H10, Verity Sense, TICKR X, TICKR FIT and three Coospo straps as working in Chrome and Edge
on Windows and macOS.

### The packet

| | Number | Name in JavaScript |
|---|---|---|
| Heart Rate service | `0x180D` | `heart_rate` |
| Heart Rate Measurement, sent as notifications | `0x2A37` | `heart_rate_measurement` |
| Body Sensor Location, optional | `0x2A38` | `body_sensor_location` |
| Pulse Oximeter service | `0x1822` | `pulse_oximeter` |
| Continuous oxygen measurement | `0x2A5F` | `plx_continuous_measurement` |

The full form is `0000xxxx-0000-1000-8000-00805f9b34fb` with the four digits put in. The [Heart Rate Service text](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/HRS_v1.0/out/en/index-en.html) adds:

- **Rate.** Typically "approximately 1 time per second". It "may vary", and the page cannot set it.
- **No time.** The service "does not provide for a time stamp to identify the measurement time (and age) of the data".
- **Beat intervals** come in 1/1024 s, [oldest first](https://bitbucket.org/bluetooth-SIG/public/src/main/gss/org.bluetooth.characteristic.heart_rate_measurement.yaml), up to 9 in a small packet.
- **Not covered.** How a sensor averages its BPM. **Not required.** Any security for this value.

### Why it suits MirrXor

- **One clock.** The page can stamp each packet with the same `Date.now()` that [dates the camera's readings](https://github.com/qxlsz/mirrxor/blob/e1e43b3/webapp/public/camera.js#L127). Routes
  through a Watch or phone need clock evidence from two devices. Only the sensor's own delay stays unknown.
- **The same 20 seconds.** With beat intervals the page can average exactly the camera's window: 60,000 × beats ÷ the sum
  of their intervals in ms. The BPM number alone cannot offer that.
- **No header change.** The [live site](https://mirrxor.com/)'s permission policy names camera, microphone and geolocation. Bluetooth is absent,
  so its [default applies](https://bluetooth.spec.whatwg.org/#permissions-policy), which is the page itself. The content policy blocks inline scripts, so the code needs its own file.

### The 30 lines

```js
// webapp/public/sensor.js: one standard Bluetooth heart rate sensor. Nothing leaves this page.
export function parse(v) {
  const flags = v.getUint8(0);
  if ((flags & 6) === 4) return null; // the sensor can tell, and feels no skin
  const wide = flags & 1;
  const rr = []; // beat intervals in ms, oldest first
  let at = (wide ? 3 : 2) + (flags & 8 ? 2 : 0); // step over energy expended
  if (flags & 16) for (; at + 1 < v.byteLength; at += 2) rr.push(v.getUint16(at, true) / 1.024);
  return { bpm: wide ? v.getUint16(1, true) : v.getUint8(1), rr };
}
// Call from a click. Abort `signal` on Stop, on page exit and after any error.
export async function connectSensor({ signal, onReading, onState }) {
  const filters = [{ services: ["heart_rate"] }]; // 0x180D
  const device = await navigator.bluetooth.requestDevice({ filters });
  const leave = () => device.gatt.disconnect();
  signal.addEventListener("abort", leave, { once: true });
  device.addEventListener("gattserverdisconnected", () => onState("lost"), { signal });
  const server = await device.gatt.connect();
  const service = await server.getPrimaryService("heart_rate");
  const pulse = await service.getCharacteristic("heart_rate_measurement"); // 0x2A37
  const read = () => {
    const r = parse(pulse.value);
    if (!r || r.bpm < 25 || r.bpm > 250) return onState("no reading");
    onReading({ ...r, timestampMs: Date.now(), source: "ble" });
  };
  pulse.addEventListener("characteristicvaluechanged", read, { signal });
  await pulse.startNotifications();
  if (signal.aborted) return leave(); // Stop was pressed while connecting
  onState("connected");
}
```

It decodes the four packets [fixed in the plan](#limits-for-the-sample-design-fixed-now), checked with Node. The connecting half has not met a browser or a sensor.

**Wiring, for a later sprint.** A button next to Pair Watch, with its own `AbortController`. Each reading goes to `record("ble", r)` and
to `watchReading`, so the 10 s limit, the 2 s comparison and the CSV work as they are. "lost", Stop and any error clear
`watchReading`. The source label needs a third name beside Watch and Manual. Keep the last 20 s of `rr` for the average
above, and skip intervals outside 300 to 2,000 ms.

**Safari, Firefox and iPhone.** If `navigator.bluetooth` is missing, say so in one line and name Chrome or Edge. The Mac app
could read the same sensors (D4). It does not yet.

### Traps

1. **New straps ask to be paired.** Polar's H10 since [December 2025](https://support.polar.com/en/updates/polar-h10-firmware-update-404) and Verity Sense since [version 3.0.15](https://support.polar.com/en/updates/verity-sense-3015-update) want an encrypted
   connection, because of an EU rule. Several [Windows and Apple TV users](https://forums.zwift.com/t/polar-h9-h10-no-signal/659847) then saw "no signal". A Mac shows a pairing
   question, and with the newest H10 firmware [that worked](https://forums.zwift.com/t/polar-h9-h10-no-signal/659847/59). Another MacBook user [had no signal](https://forums.zwift.com/t/polar-h9-h10-no-signal/659847/9) in January. Since [November 18,
   2026](https://support.polar.com/en/updates/polar-h10-43-firmware-update) the H10 has a "Secure mode" switch in Polar's app. The [Verity Sense manual](https://support.polar.com/e_manuals/verity-sense/polar-verity-sense-user-manual-english/manual.pdf) shows none. Chrome on macOS has
   [paired with another encrypted device](https://github.com/zjs81/meshcore-open/pull/726).
2. **After three minutes a lost link is final.** Chrome on a Mac forgets a sensor that is not connected and has not been seen
   announcing itself for [180 s](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/device/bluetooth/bluetooth_adapter.cc#765). It listens only while its list is open, so from about three minutes after the pick the
   person has to pick again. [Another developer](https://github.com/zjs81/meshcore-open/pull/726) saw the same. The sample therefore reports "lost" and does not retry.
3. **A reload always asks again.** [Silent reconnecting](https://chromestatus.com/feature/4797798639730688) is behind a flag and marked for version 169.
4. **The first time asks twice.** macOS asks whether [Chrome may use Bluetooth](https://github.com/pokle/heart-rate-display#run-it). Chrome's own list then needs [a click](https://developer.chrome.com/docs/capabilities/bluetooth#user_gesture_required).
5. **Few connections.** The H10 accepts two at once. A sports watch and a phone can use them up.
6. **Managed computers** [can have it switched off](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-browser-policies/defaultwebbluetoothguardsetting).

## 4. What to do next

1. **Run [the check](#the-check).** If it passes, the same button serves Watch owners with a free store app and nothing on the iPhone.
2. **Approve the browser sensor** as one more live source. It does not depend on the check.
3. **Take a chest strap with beat intervals as the reference.** A Watch over Bluetooth is for display. New values come about
   every 5 s, repeats look new, and [which heartbeats a value covers](https://github.com/qxlsz/mirrxor/blob/12d471e/docs/wearables.md#pairing-watch-readings-with-20-s-webcam-windows) stays unknown.
4. **Close for good:** HealthKit on the Mac, reading Health from iCloud, Handoff as a data path, and MultipeerConnectivity.
5. **Correct one neighbour.** The [local network brief](https://github.com/qxlsz/mirrxor/blob/fed9d0a/docs/watch-stream-bonjour-wc.md) calls Bluetooth sent by the Watch "closed". Apple does not support it, yet it
   works. Its advice against building it ourselves stands. The [brief on routes without Xcode](https://github.com/qxlsz/mirrxor/blob/f9f9dea/docs/watch-stream-noxcode-bridges.md) found HeartTX and HeartBLE by itself.

## 5. How the predictions came out

16 of 20 held. One was refuted, two stay open, one held in part.

| | Outcome |
|---|---|
| H1, H2 | **Held.** So the neighbouring sprints need no change on this point |
| H3 | **Held** for iOS 26.6. I found no report for iOS 27 |
| H4 | **Held** up to watchOS 27.3.1 |
| **H5** | **Refuted in the field.** I was 90% sure that no Watch app could be a sensor. One detail was wrong too: `startAdvertising` and the bare `init` carry no mark, only creating the manager with a delegate and creating its services do |
| **H6** | **Open.** Shown with an Android receiver, not with a Mac |
| H7 to H11 | **Held** |
| H12 | **Held.** New to me: MultipeerConnectivity is deprecated since 27.0 |
| H13 | **Held**, as far as the frameworks I read |
| **H14** | **Open.** By its own test it fell, since Apple's Mac guide names the action. Two developers report the opposite |
| H15 | **Held.** New to me: the draft moved to WHATWG |
| H16, H17 | **Held** |
| H18 | **Held** for each device. Verity Sense rests on Polar's feature list, not on a capture |
| **H19** | **In part.** No named sensor sends oxygen, and a standard service exists. That most home oximeters avoid it rests on one developer's word |
| H20 | **Held**, checked against the live site |

## 6. Changes to the plan, and limits

- **A sixth verdict.** The plan had no word for "Apple says no, real devices say yes". B2 needed one. No other row uses it.
- **One local check too many.** I searched this Mac's Shortcuts files for Health actions, which the plan did not list. The same
  search missed an action that Macs do have, so it proves nothing and C7 does not rest on it.
- **Nothing was tested here.** "Works" means documented, plus somebody else's device. The local checks were the installed SDK
  headers and frameworks, one yes-or-no call to Apple's availability flag, and the sample code against four packets.
- **Weak spots.** Store reviews are anonymous, and three of the four Watch apps have 11 ratings or fewer. Nobody I found used
  Chrome on a Mac with such a Watch. For macOS 15 I have Apple's text but no device report.
- **Pages that refused.** Apple's developer forum, Garmin's and Wahoo's support sites, Zhihu, SMZDM, Bilibili and Nordic's forum. Nothing
  rests on them. One forum title says watchOS 27 workouts [record almost no heart rate](https://developer.apple.com/forums/thread/849181) on a Series 10. If true, it
  hits every Watch route, so look at the number during the check.
- **Chinese sources** that opened: the macOS 27 test, the release notes of 心率广播 and the store reviews. The rest refused or repeated others.

## Locked plan

Written December 29, 2026. The predictions come from memory. Memory is not evidence, so each one has to be
checked against a source opened during this sprint.

**Prior exposure.** Read beforehand, all from this repository: the wearables brief (12d471e), the web dashboard
(e1e43b3) and the locked plans of three neighbouring sprints, on [iCloud](https://github.com/qxlsz/mirrxor/blob/70e91d4/docs/watch-stream-cloudkit.md),
[local network](https://github.com/qxlsz/mirrxor/blob/ea338c3/docs/watch-stream-bonjour-wc.md) and
[routes without Xcode](https://github.com/qxlsz/mirrxor/blob/f385416/docs/watch-stream-noxcode-bridges.md). I also saw the title of the
iCloud result (0af0537), a No-Go, without reading it. This Mac runs macOS 27.3, so the plan covers macOS 27 next to
the 15 and 26 that were asked for.

### Decision record

- **Claim and gap.** A Mac or a browser tab might read heart rate or blood oxygen from a wearable with nothing
  installed on the iPhone. Nobody here has separated what Apple blocks from what nobody offers and from what was
  simply not found. No branch of this repository contains any Bluetooth code.
- **Closest rivals.** HealthKit on the Mac itself. The Watch acting as an ordinary Bluetooth heart rate sensor.
  Continuity passing Health data along. A chest strap read by Chrome with no Apple product involved.
- **Value.** A proven limit stops work on routes that cannot exist. One surviving route names what to build. An
  open one names the single device check that would settle it.
- **Decisive evidence.** Apple's documentation and headers for each route, the Bluetooth and Web Bluetooth
  specifications, the browser makers' own support tables, and each sensor maker's own statement. Then
  independent reports from real devices.
- **Bounds.** Reading only. No build, simulation, pairing, sensor, account, purchase, Health data or change to production
  code. Local checks are limited to reading the installed SDK headers, listing which system frameworks exist, one call
  to Apple's public availability flag (it answers yes or no and reads no Health data), and a syntax and fixed-example
  check of the sample code. Each is labelled as local and none is the only support for a claim. Transport over the
  local network, iCloud design and Shortcuts on the phone belong to the neighbouring sprints.

### Questions

1. **HealthKit and iCloud.** Does macOS 15, 26 or 27 give any app access to Health data, whether native, Mac
   Catalyst or an iPhone app running on an Apple silicon Mac? Can a Mac read what iCloud syncs?
2. **Watch over Bluetooth.** Does an Apple Watch ever offer the standard Heart Rate Service `0x180D`, by itself, through
   GymKit or through a Watch app? Does watchOS support `CBPeripheralManager`? Can the roles be reversed, with
   the Mac advertising and the Watch connecting to it?
3. **Continuity.** Can Handoff, iPhone Mirroring, widgets or Live Activities on the Mac, AirDrop, MultipeerConnectivity or
   Shortcuts on the Mac deliver Health data without a native iPhone or Watch app?
4. **Zero install.** Which browsers read `0x180D`, on which systems? Which sensors offer it, with which beat intervals?
   Does the dashboard need new headers? What is the smallest sound design?

### Routes to settle

| Group | Routes |
|---|---|
| Health data on the Mac | **A1** native Mac app · **A2** Mac Catalyst · **A3** iPhone or iPad app on a Mac · **A4** iCloud sync, iCloud.com or Apple's data export · **A5** an encrypted iPhone backup stored on the Mac |
| Watch over Bluetooth | **B1** built-in `0x180D` · **B2** Watch app that advertises · **B3** Watch app that connects to an advertising Mac · **B4** GymKit · **B5** other Apple hardware as a sensor |
| Continuity | **C1** Handoff and Universal Clipboard · **C2** iPhone Mirroring · **C3** iPhone widgets, Live Activities and notifications on the Mac · **C4** AirDrop · **C5** MultipeerConnectivity · **C6** Watch unlock for the Mac · **C7** Shortcuts on the Mac |
| No Apple Watch | **D1** Chrome or Edge with a standard sensor · **D2** Safari, Firefox and browsers on iPhone · **D3** a standard pulse oximeter in Chrome · **D4** a Mac app reading the sensor for Safari users |

Three levels of "zero" are kept apart. **Z0**: nothing to install beyond a browser. **Z1**: nothing on the iPhone, but an app on the
Mac or the Watch. **Z2**: something on the iPhone, or a person moving a file.

### Verdict words

| Word | Needs |
|---|---|
| **Works** | An official source that documents it, and one independent report from a real device |
| **Blocked** | An official text or header that says unavailable, prohibited or always false |
| **Not offered** | The official list of features or symbols was read in full and has nothing that fits, and a search for counterexamples in English and Chinese found none |
| **Pixels only** | A person can see the number on the Mac, but no documented call gives software its value and time |
| **Open** | Anything else, with the one check that would settle it |

"Definitive" is used only for **works** and **blocked**, and only for system versions the source covers.

### Hypotheses and predictions

Each row is the outcome I expect, how sure I am, and what would prove it wrong.

| # | Route | Prediction | Sure | Refuted by |
|---|---|---|---:|---|
| H1 | A1–A3 | The framework exists on the Mac since macOS 13, but `isHealthDataAvailable()` is false for all three kinds of app in 15, 26 and 27 | 95% | Apple text or a header that allows reading on any Mac version |
| H2 | A4 | Health sync is end-to-end encrypted, and neither CloudKit, iCloud.com nor Apple's data export hands it to a Mac | 93% | Any of the three documented as giving Health data |
| H3 | A5 | Apple states that encrypted backups contain Health data, and open tools read it on a Mac. That is history, never live | 85% | Apple's list without Health, or no working report for iOS 18 or later |
| H4 | B1 | No Watch model or watchOS version up to 27 advertises `0x180D` by itself. In Apple's own features it only connects to sensors | 93% | Apple text, or a scan showing it |
| H5 | B2 | watchOS lists the class `CBPeripheralManager` but prohibits creating it and `startAdvertising`, so no Watch app can be a sensor | 90% | A header without that mark, or a real Watch app seen by a scanner |
| H6 | B3 | A Watch app may connect to a Mac app that advertises and write readings to it. That is Z1, with no iPhone app | 70% | Apple text against it, or device reports that it fails |
| H7 | B4 | GymKit is licensed to equipment makers and documented for nobody else | 90% | A public specification or call |
| H8 | B5 | Powerbeats Pro 2 can act as a standard sensor for gym equipment. AirPods Pro 3 cannot | 70% | Apple's guides saying otherwise |
| H9 | C1 | Handoff carries only what a native app of the same developer puts in, and Health offers nothing to it | 95% | A documented Health activity |
| H10 | C2 | iPhone Mirroring has no public interface and is missing in the EU. It is pixels only | 90% | A documented call that returns content |
| H11 | C3 | Live Activities from the iPhone show on the Mac since macOS 26 and widgets since macOS 14, both pixels only | 80% | A documented call, or the feature missing |
| H12 | C4, C5 | AirDrop has a public call to send and none to receive, so a Health export is moved by hand. MultipeerConnectivity needs our app at both ends and is absent on watchOS | 92% | A receiving call, or watchOS in its list |
| H13 | C6 | The only public Mac call that reaches the user's own Watch is an unlock approval, and it answers yes or no | 80% | Another one that carries data |
| H14 | C7 | Shortcuts on the Mac cannot read Health samples | 80% | Apple listing that action for the Mac |
| H15 | D1, D2 | Web Bluetooth is on by default in Chrome and Edge for macOS, Windows and Android. Safari, Firefox and every browser on iPhone lack it. The specification is a community draft, not a W3C standard | 95% | The browser makers' tables |
| H16 | D1 | A page cannot reconnect silently after a reload in default Chrome. The person picks the sensor again | 80% | Chrome listing that ability as shipped |
| H17 | D1 | The packet `0x2A37` holds 8 or 16 bit BPM, contact state and beat intervals in 1/1024 s, but no time of its own. 1 Hz is customary, not guaranteed | 90% | The Bluetooth text |
| H18 | D1 | Beat intervals arrive in `0x2A37` from Polar H10, Wahoo TICKR and Coospo chest straps. Polar Verity Sense and Garmin watches send BPM alone | 75% | Maker text or a capture showing otherwise, counted per device |
| H19 | D3 | No sensor named in the task sends blood oxygen this way. A standard service `0x1822` exists, yet most home oximeters use private formats | 75% | A named sensor or several common oximeters documented with `0x1822` |
| H20 | D1 | The dashboard's present headers already allow Web Bluetooth, because its permission policy defaults to the page itself | 85% | The specification or Chrome's text |

**Expected verdict.** No public path leads from an Apple Watch or Apple Health to a Mac without an app on the Watch
or the iPhone, or a person moving a file. Live readings at about 1 Hz with nothing to install work with a standard
sensor in Chrome or Edge, and not in Safari.

### Decision rule

1. If H1 or H2 falls, report that first. It changes all three neighbouring sprints.
2. If B1 or B2 works, name one device check before any code. The Watch would then need no relay.
3. **Go** for browser Bluetooth needs all four: on by default in Chrome and Edge for macOS and in Chrome for Android,
   at least three of the named sensors documented with `0x180D`, no header that blocks it, and a named answer for Safari.
   Missing one is a **conditional go** with that condition named. Missing the first is a **no-go**.
4. B3 is reported as a candidate for the native apps and is not designed here.
5. A sensor counts as giving beat intervals only from its maker's text or an independent capture.

### Limits for the sample design, fixed now

At most 30 lines in one file that the present security policy accepts. It reuses the dashboard's reading shape
(`bpm`, `timestampMs`, `source`), stamps arrival on the same clock as the camera, rejects a reading when the sensor
reports no skin contact, clears on disconnect and Stop, and sends nothing over the network. These packets were worked
out by hand before opening the specification and must decode as shown.

| Bytes | Meaning |
|---|---|
| `00 48` | 72 BPM, contact unknown, no intervals |
| `16 48 55 03` | 72 BPM, contact, one interval of 853/1024 s = 833.0 ms |
| `04 48` | Contact lost, so no reading |
| `19 B4 00 10 00 55 01 55 01` | 180 BPM in 16 bits, energy skipped, two intervals of 341/1024 s = 333.0 ms |

### Evidence rules

- **A** is an official source read at the passage that carries the claim: Apple's documentation, headers, release notes,
  session transcripts or staff answers, the specifications, the browser makers' tables, and a sensor maker's own manual.
  **B** is an independent developer's evidence from a real device, in English or Chinese. **C** is a summary without device
  detail, which is only a lead. Pages that repeat Apple's text are not independent.
- **Look harder for the exception than for the rule.** Most predictions here say no, so a missed exception is the likelier mistake.
- **Stop** after four different searches per topic and language bring nothing new. Then write "not found", never "does not exist".
- Every cited page must have been opened live. A page that refused is named as refused.
- Predictions, verdict words, the decision rule and the design limits do not change after the first page is open.
  Corrections are listed as corrections.
