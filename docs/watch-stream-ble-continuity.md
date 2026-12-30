# Hard limits for reading a wearable on a Mac or in a browser

STATUS: plan locked, no answer yet. No web page, search or SDK header was opened before this commit.

## 1. Locked plan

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
