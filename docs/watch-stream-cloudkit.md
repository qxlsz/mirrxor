# Watch readings on the Mac through iCloud

STATUS: finished December 29, 2026. Read and calculated only. No Watch, iPhone, account or build was used.
[The plan](#locked-plan) was pushed as [70e91d4](https://github.com/qxlsz/mirrxor/blob/70e91d4/docs/watch-stream-cloudkit.md) before the first search and has not changed.

**No-Go for sending heart rate or blood oxygen through iCloud, even between the owner's own devices.** The
technology could do it. Apple's rules forbid it. The developer license bars using CloudKit to "create, receive,
maintain or transmit" health information that identifies a person, and the review guidelines say apps "may not store
personal health information in iCloud". For apps given to other people the text is plain. For the owner's own devices it
is [my reading of the license](#the-rule-and-the-exceptions-i-looked-for).

**Conditional Go for the goal behind it, one setup and no QR code.** iCloud Keychain can carry a random pairing key
while the readings stay on the local network. No health data enters iCloud. [Agent
Keyring](https://github.com/opentrawl/agent-keyring) already lets its Mac and iPhone apps find each other this way.

- **Free Xcode signing cannot use CloudKit or push.** A $99 membership can, also for a Mac app downloaded outside the
  store. Today's ad hoc signed Mac app cannot.
- **Speed was not the obstacle.** In another developer's test, a Mac that asked every 5 s got every record within
  5.6 s of its save. Silent pushes mostly came late or not at all.
- **The Watch can save by itself.** The iPhone is not more reliable, but desk readings need it, and so does blood
  oxygen from many US watches.
- **Blood oxygen cannot be a stream.** Apps only receive the readings that the user or the system takes.

## How the gates came out

| Gate | Result | Reason |
|---|---|---|
| 1 Signing | Free build **fail**, paid or store **pass** | Apple's tables leave CloudKit and push empty for free teams on all three systems |
| 2 Rules | **Fail for everyone** | The license covers any use of CloudKit, the guidelines cover TestFlight and the stores |
| 3 Live | Push alone **fail**, asking on a timer **open** | The Mac half is measured and fast. I found no published time for a save from a Watch |
| 4 Nothing lost | **Pass** | [Change tokens](https://developer.apple.com/documentation/cloudkit/remote-records) return everything since the last fetch, so a lost push costs time only |
| 5 Watch alone | **Pass** on documents | CloudKit runs on watchOS, and a workout keeps the app running |
| 6 Private and complete | **Pass** | Every field fits in encrypted values the developer cannot see |
| 7 Clock | **Open** | A server time exists. The bound comes out at ±0.5 to ±1.5 s against a limit of ±1.0 s |
| 8 One setup | **Pass** | 5 to 8 actions once, none to pair |
| 9 Oxygen stream | **Fail** | No call that starts a measurement was found |

Rule 3 of the plan makes a failed gate 1 or 2 a No-Go. Free builds fail the first, everyone else the second. HealthKit
on the Mac is no way around it, since Macs [have no copy of the Health store](https://developer.apple.com/documentation/healthkit/about-the-healthkit-framework).

## 1. Signing and rules

| | Free Personal Team | Paid membership, own devices or TestFlight | App Store and Mac App Store | Mac app today |
|---|---|---|---|---|
| CloudKit (`icloud-services`) and push (`aps-environment`), by system: [iOS](https://developer.apple.com/help/account/reference/supported-capabilities-ios/), [watchOS](https://developer.apple.com/help/account/reference/supported-capabilities-watchos/), [macOS](https://developer.apple.com/help/account/reference/supported-capabilities-macos/) | **No** | Yes. Developer ID downloads too | Yes | No. These permissions [need a provisioning profile](https://developer.apple.com/documentation/technotes/tn3125-inside-code-signing-provisioning-profiles) |
| HealthKit on iPhone and Watch | **Yes** | Yes | Yes | None on macOS |
| Limits | [7 days, 3 devices](https://developer.apple.com/help/account/basics/about-your-developer-account) | TestFlight builds last 90 days | – | – |
| Apple's review | None | [First build for outside testers](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview/) | Always | None |
| Health readings in CloudKit | Not possible | **Forbidden** by the license, and on TestFlight by the guidelines too | **Forbidden** by both | Not possible |
| Cost | $0 | [$99 a year](https://developer.apple.com/programs/whats-included/) | $99 a year | $0 |

A real test confirms the paid column. A notarized Developer ID Mac app and an iPhone app [used CloudKit and
push](https://github.com/sudoHG/AskKey/issues/281#issuecomment-6744230914) on Apple's Production servers.

**This corrects our Watch companion.** Its [README](https://github.com/qxlsz/mirrxor/blob/7948771/watch_reference/README.md)
says HealthKit on a device needs a paid team and cites the same Apple table. The table grants HealthKit to free teams.
[One Watch project](https://github.com/MomentSeeker/stress_watch) says its Personal Team build works. A [Chinese
project](https://github.com/Skzzz123/fitstate) found HealthKit missing from a package signed by a sideloading tool, so
build from Xcode and check the first build.

### The rule, and the exceptions I looked for

- **License, [section 3.3.3(D)](https://developer.apple.com/support/terms/apple-developer-program-license-agreement/), October 29, 2026.** "Unless
  otherwise expressly permitted by Apple in writing, You will not use the Apple Software or Services (including iCloud,
  the iCloud Storage APIs, CloudKit APIs, …) to create, receive, maintain or transmit any sensitive,
  individually-identifiable health information". Section 3.3 opens by speaking of apps for distribution, which seems to
  spare a private build. But 3.3.7(D) binds all use of CloudKit to these terms, and Attachment 4 names development and
  testing. I therefore read it as covering one's own devices too.
- **Guidelines, [5.1.3(ii)](https://developer.apple.com/app-store/review/guidelines/#health-and-health-research), October 16, 2026.** The sentence quoted at the top. It also applies to
  TestFlight (2.2) and is marked for the notarization review that other app marketplaces need.
- **Encryption or quick deletion does not help.** Neither text exempts them, and "transmit" is enough.
- **Closest thing to an exception.** CloudKit's [encryption guide](https://developer.apple.com/documentation/cloudkit/encrypting-user-data) mentions "CloudKit-based apps, such as Photos,
  Notes, Health, Home". Those are Apple's own apps, and the guide does not mention the rule.
- **In practice.** Five searches in English and Chinese found developers who [removed CloudKit](https://github.com/johnarleyburns/parso-workout-ios-app/pull/814) because of this sentence.
  They found nobody with written permission, and no published rejection.

This is my reading, not legal advice. "Sensitive" is not defined in the license, but the guidelines call health and
fitness data "especially sensitive". The only way back is the one the sentence names, permission in writing.

## 2. Speed and limits

| One reading every | 5 s | 30 s | 60 s |
|---|---:|---:|---:|
| Saves an hour, one per reading | 720 | 120 | 60 |
| Times over Apple's advice for silent pushes, [2 to 3 an hour](https://developer.apple.com/documentation/usernotifications/pushing-background-updates-to-your-app) | 240–360 | 40–60 | 20–30 |
| Share of time the newest reading is under 15 s old, arriving 6 s late | 100% | 30% | 15% |

**Only the 5 s stream can look live, whatever carries it.** The Mac app calls a reading stale after 15 s, and only a
workout gives readings that often.

**Pushes are a hint.** CloudKit sends silent ones [at lower priority](https://developer.apple.com/documentation/cloudkit/cksubscription/notificationinfo-swift.class) and [merges them](https://developer.apple.com/documentation/cloudkit/ckdatabasesubscription). For a device that
cannot take them at once, Apple [keeps only one per app](https://developer.apple.com/documentation/usernotifications/sending-notification-requests-to-apns).

| Published timing | Setup | Result |
|---|---|---|
| [AskKey](https://github.com/sudoHG/AskKey/issues/430#issuecomment-8189999310), Dec 29, 2026 | Two virtual Macs, Production, asking every 5 s | 100 of 100 arrived. 95% within 4.6–5.4 s, slowest 5.6 s |
| | Asking every 2 s for 8 hours | 400 of 400. 95% within 2.2–2.5 s, slowest 2.8 s |
| | Silent pushes | 5 for 27 saves. One in about 1 s, the rest after 18 s to over 5 min |
| [AskKey](https://github.com/sudoHG/AskKey/issues/281#issuecomment-6744230914), Nov 9, 2026 | Silent pushes from iPhone to Mac, Production | 0 of 5 with the Mac app idle, 8 of 8 in about 1 s while it was in use |
| Quill, Oct 2026 | Pushes between two Macs, macOS 27 | [Production](https://github.com/woosublee/quill/issues/509#issuecomment-6228421996) usually within 10 s. [Development](https://github.com/woosublee/quill/pull/514) 6 in 3 hours of frequent edits |
| [Moments](https://github.com/OA-Creation/moments-photo-memory/pull/398), Dec 6, 2026 | Two Macs, Development | Pushes after 3 s to 20 min, or none in 5 min. Asking at most every 15 s took 11.7–21.7 s for 5 changes |
| [肘子的 Swift 记事本](https://fatbobman.com/zh/posts/coredatawithcloudkit-2/), 2021 | Core Data sync between devices | "通常都会在 10-30 秒左右", usually 10 to 30 s |
| Apple | [`CKSyncEngine`](https://developer.apple.com/videos/play/wwdc2023/10188/), [Core Data](https://developer.apple.com/documentation/coredata/syncing-a-core-data-store-with-cloudkit) | "usually within a few seconds or so", "within about a minute" |
| Saving from a Watch | | **Not found** in either language |

AskKey counts from the moment the server saved the record. Saving took a Mac and an iPhone 0.5 to 1.5 s. **At one question
every 5 s a reading would reach the Mac about 6 to 7 s at worst after the Watch app gets it, if a Watch saves as fast.**
That is unproven, and HealthKit's own delay comes on top. Builds from Xcode use the Development servers by default,
where pushes fared worst.

- **Requests.** [Apple names no limit](https://developer.apple.com/documentation/technotes/tn3162-understanding-cloudkit-throttles). Its server refuses and says how long to wait. A session needs 0.4 requests a second.
  AskKey sent up to 3.3 a second for 50 minutes without a refusal. An app that re-read over 2,000 records on every sync was
  [shut out for about 80 s at a time](https://github.com/dongdongbh/Mindwtr/issues/1667).
- **Size.** [400 records or 2 MB](https://developer.apple.com/documentation/cloudkit/ckerror/limitexceeded) per request, [250 records](https://developer.apple.com/documentation/cloudkit/cksyncengine-5sie5) with `CKSyncEngine`. Batching is not a problem at any of these rates.
- **Battery.** CloudKit work is ["discretionary"](https://developer.apple.com/documentation/cloudkit/ckoperation) unless the app raises its priority. A Watch low on battery may hold it back.
- **A trap on the Mac.** Three projects ([Quill](https://github.com/woosublee/quill/issues/509), [CodexBar](https://github.com/steipete/CodexBar/issues/4132), [Moments](https://github.com/OA-Creation/moments-photo-memory/pull/402)) saw `CKSyncEngine.fetchChanges()` return
  without asking the server unless a push had arrived. Apple describes it as immediate. Fetching the zone directly works.
- **The other iCloud stores.** Key-value storage is [not for sensitive data](https://developer.apple.com/documentation/foundation/nsubiquitouskeyvaluestore) and stops at 1 MB. iCloud Drive falls under the same rule,
  and I found no timing for it worth trusting.

## 3. Watch or iPhone

| | Watch saves itself | Through the iPhone |
|---|---|---|
| Apple's advice | CloudKit is ["a potential replacement for Watch Connectivity"](https://developer.apple.com/documentation/watchos-apps/keeping-your-watchos-app-s-content-up-to-date) | Same page: use Watch Connectivity as an extra, "rather than the primary means" |
| Route | iPhone, known Wi-Fi or cellular, chosen by watchOS | Only within Bluetooth range or on the same Wi-Fi |
| iPhone locked | Does not matter | Messages [wake the app](https://developer.apple.com/videos/play/wwdc2021/10003/) in the background. The [Health store cannot be read](https://developer.apple.com/documentation/healthkit/protecting-user-privacy) |
| During a workout | The app [runs throughout](https://developer.apple.com/documentation/healthkit/running-workout-sessions), wrist down included | One more hop, by message or [mirrored workout](https://developer.apple.com/documentation/healthkit/hkworkoutsession/startmirroringtocompaniondevice%28completion:%29) |
| No workout | Heart rate wakes the app [once an hour at most](https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery%28for:frequency:withcompletion:%29) | Health brings Watch readings over, with no stated delay |
| Blood oxygen | Not on US models ending LW/A or LS/A, where the [iPhone does the analysis](https://support.apple.com/en-us/120358) | Yes, after the fact |

**The iPhone path is not more reliable.** A Chinese developer [moved to direct uploads from the
Watch](https://github.com/KKarsyline/Collar_watch) because locking the phone got in the way, and then saw one round every 10 to 20 minutes outside workouts.
No failure rates were found for either path. No page says outright that CloudKit saves continue with the wrist down.

## 4. Privacy and clocks

- **Encryption.** `encryptedValues` takes [numbers, dates and text](https://developer.apple.com/documentation/cloudkit/encrypting-user-data), so value, `startDate`, `endDate`, `sourceRevision` and `device`
  all fit. It is end-to-end encrypted [only with Advanced Data Protection on](https://developer.apple.com/documentation/cloudkit/ckrecord/encryptedvalues). Otherwise Apple keeps keys in its data
  centers ([security guide](https://help.apple.com/pdf/security/en_US/apple-platform-security-guide.pdf), August 2026, pp. 133–134).
- **Who can read it.** Private data sits in the user's own iCloud storage and ["isn't visible in the developer
  portal"](https://developer.apple.com/documentation/cloudkit/ckcontainer/privateclouddatabase). No MirrXor server is involved. Unencrypted fields and save times are not protected this way (p. 136).
- **What a wrong clock does.** `startDate` and `endDate` come from the Watch's clock, and iCloud passes them on
  unchanged. A Watch 2 s ahead puts every reading 2 s late against the camera. Late delivery alone moves nothing when
  readings are matched by date, as [our own simulation](https://github.com/qxlsz/mirrxor/blob/12d471e/docs/wearables.md#label-error-is-not-transport-lag) showed for 2 to 60 s.
- **The Mac cannot tell the two apart.** A slow clock and a late delivery look the same in one-way messages, which is the [twin case](https://github.com/qxlsz/mirrxor/blob/ebd0115/experiments/clock/README.md#decisive-test)
  from the clock trials. Never use the record's [creation date](https://developer.apple.com/documentation/cloudkit/ckrecord/creationdate) as the time of the reading.
- **What iCloud could add.** Each save brings back a server time. A save from the Watch and one from the Mac bound the
  offset between them to half the sum of both round trips. With saves of 0.5 to 1.5 s that is ±0.5 to ±1.5 s. The
  steady gate allows ±1.0 s. Calibration needs ±0.1 s, which is out of reach.

## 5. What to build instead

**Put the key in iCloud and keep the readings at home.**

1. Sign the Mac, iPhone and Watch apps with one team. The Mac app needs an [embedded profile](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains) instead of its ad hoc
   signature. Its Swift library can then use the keychain.
2. Only the Mac creates the key, 256 random bits in a [synchronizable keychain item](https://developer.apple.com/documentation/security/ksecattrsynchronizable). Nothing about health goes in it.
   Apple recommends this for ["small pieces of data that don't change frequently"](https://developer.apple.com/videos/play/wwdc2021/10003/).
3. The Mac announces itself with Bonjour. Both ends prove they hold the key before any reading is sent. This replaces the pasted
   link, which stays as the fallback.
4. The iPhone stays in the middle, because watchOS [blocks sockets and Bonjour](https://developer.apple.com/documentation/technotes/tn3135-low-level-networking-on-watchos) for ordinary apps. Readings and clock
   evidence travel as in the [trace contract](https://github.com/qxlsz/mirrxor/blob/ebd0115/experiments/clock/trace_contract/README.md).
5. The Mac shows which device is sending. Anyone signed in to the same Apple Account would be paired too.

| | Readings in iCloud | **Key in iCloud, readings local** | Local network today | Shortcut today |
|---|---|---|---|---|
| Allowed | **No** | Yes, by my reading | Yes | Yes |
| Signing | Paid team | One team. Free on paper, paid for other people | Xcode build for iPhone and Watch | None |
| Actions once | 5–8 | 7–10 | 6–7 | 2, one is building it by hand |
| Actions to pair, each session | 0 | 0 | **5** | 3, after the session |
| Live | About 6–7 s, if the Watch saves fast enough | Not measured on devices | Not measured on devices | No |
| Different networks | Yes | No | No | Yes |
| iPhone locked | Not needed in a workout | Open | No, the app has to stay in front | No |
| Clock | ±0.5–1.5 s | ±0.1 s in simulation, on a fast network | Nothing sent yet | Nothing sent |

**Counting.** Installing, or opening an app and answering its prompts, counts as one action. iPhone app, its Health
prompt, Watch app, Mac app and its first launch make 5. The Local Network prompt adds one on the iPhone, and
[Bonjour adds one on the Mac](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy). TestFlight adds 2, a Watch that does not install companion apps by itself adds 1. Today's 5 are Link
iPhone, confirm the network, copy the link, paste it, pair. A 5 s stream also needs a workout started and stopped,
whichever way the readings travel.

**Check against the plan.** Gate 1 passes once the Mac app has a team signature. Gate 2 passes by my reading, since only a random key
enters iCloud. The license names Apple's software in general, but its HealthKit terms, 3.3.3(H), allow health use and
sharing with consent. Gate 8 passes with the App Store or an own build. TestFlight testers need 9 or 10 actions,
over my limit of 8.

**Conditions.** iCloud Keychain has to be on, and it can be switched off and is not offered everywhere. Both devices must share a
network. A signed Mac app [can hold such an item](https://github.com/devot-notes/devot/issues/612#issuecomment-6651943630). I found no measured time for it to reach an iPhone, and no report
that it syncs under a free team. Whether the iPhone can keep relaying while locked is the question of
`qxlsz/sprint-watch-bonjour-wc`.

**A variant of the Shortcut for the no-Xcode sprint.** It can save a file to the user's own iCloud Drive, where the Mac reads it.
[HealthNative](https://github.com/fulln/health-native) (Chinese) and [Multimeter](https://multimeterapp.com/guides/apple-health-steps) work this way with nothing but a Shortcut on the iPhone. It only works after a session,
and a locked phone [may return nothing](https://github.com/a1150534468/apple-health-pipeline). The plan kept readings in iCloud out of a public release, so I do not recommend it here.

### If Apple ever agrees in writing

Use a custom zone in the private database, since the default zone sends no database notifications. Save each reading at once
at user-initiated priority, with every field encrypted. Let the Mac fetch the zone every 5 s while a session is open,
wait whenever the server says so, and treat pushes as a hint. Keep unsent readings on the Watch and delete records once the Mac
has them. Measure first how long a Watch takes to save with the wrist down.

## What stays open

1. **Next step, without health data.** Write a random key on the Mac and time its arrival on the iPhone, installing
   either app first, with iCloud Keychain off, and under a free team.
2. **The rule.** Only Apple can say whether a private build for oneself is an exception.
3. **The Watch.** I found no published time for a save to CloudKit, and no failure rate for either path. A forum post
   titled "CloudKit on Apple Watch super slow" exists, but I could not open it.

**Limits.** Nothing here was tested on a device. The timings come from other projects' own logs, most of them written up
with AI help, and I did not repeat them. AskKey used virtual Macs and small records. The step counts follow documented prompts and were not
watched. Apple's developer forum asks for a human check, so no thread was opened and nothing rests on one.

## Predictions

| # | Outcome |
|---|---|
| H1 | Held |
| H2 | Held, but understated. The license extends the rule to the owner's own devices |
| H3 | Held |
| H4 | **Wrong** that no timing would be found. One covers the Mac half. Right that no published limit is broken |
| H5 | Held on documents. New: blood oxygen from many US watches needs the iPhone |
| H6 | Held for `CKSyncEngine` and key-value storage. **Wrong** that iCloud Drive may be missing, watchOS [has the call](https://developer.apple.com/documentation/foundation/filemanager/url%28forubiquitycontaineridentifier:%29) |
| H7 | Held |
| H8 | Half held. The server time exists, but the bound lies around the limit and not clearly under it |
| H9 | Close. 5 to 8 counted, 6 to 8 predicted |
| H10 | Held. No such call was found |
| Verdict | **Wrong for the owner's own devices.** I expected a Conditional Go there |

No gate, limit or rule was changed. Gate 3 stays open and not passed, because the published test covers only the Mac half.

## Locked plan

Written December 29, 2026. Read beforehand: only this repository's own branches, namely the Mac app
(986246e), the Watch companion (7948771), the web dashboard (8003662), the clock work (ebd0115) and the
wearables brief (12d471e). The predictions come from memory. Memory is not evidence, so each one has to be
checked against a page read during this sprint.

### Decision record

- **Claim and gap.** One adult's Apple Watch, iPhone and Mac share an Apple Account. iCloud could carry
  heart rate and blood oxygen readings from Watch to Mac after one setup, with no QR code. Nothing in this
  repository has examined that. Today the phone app must stay open, a private link is pasted for every
  session, and sharing ends after 15 minutes.
- **Closest rivals.** (a) HealthKit on the Mac itself. If a Mac app can read synced Health data, no CloudKit
  design is needed. (b) The present local network relay, with automatic discovery added. (c) An iPhone
  Shortcut, which needs no Xcode. (d) iCloud carrying only a pairing secret while readings stay on the
  local network.
- **Value.** A pass removes the pairing step that every session repeats now. A failure on signing or rules
  saves a paid membership and a build. An open answer on speed names the one measurement worth making.
- **Decisive evidence.** Apple's capability tables and written rules, then published end-to-end timings.
- **Bounds.** Reading and arithmetic only. No device, account, build, paid service, participant data or
  change to production code. Nothing here can be a measurement of MirrXor itself.

### Questions

1. Which signing works: a free Personal Team, a paid membership, or the stores?
2. How late do readings arrive at one every 5, 30 and 60 seconds, and which limits apply?
3. Should the Watch write to CloudKit itself, or go through the iPhone?
4. What is encrypted, who can read it, and what happens to `[startDate, endDate]` when clocks differ?
5. Go, Conditional Go or No-Go? How many steps, and how does it compare with rivals (b) and (c)?

### Gates

Each gate is **pass**, **fail** or **open**. Open means no source read here settles it, and never counts as a pass.
Signing, rules and setup are judged separately for a free local build, the owner's own devices under a paid
membership, and other people through TestFlight, the App Store or a Developer ID download.

| Gate | Passes only if | Fails if |
|---|---|---|
| 1 Signing | Apple's capability tables grant that team iCloud and push on watchOS, iOS and macOS | A table withholds either one on any of the three |
| 2 Rules | No written Apple rule for that way of distributing bars health readings from iCloud | A rule bars it, whether or not it is enforced |
| 3 Live | A published measurement puts 95% of readings on the Mac within 15 s, at one every 5 s. The Mac app already calls anything older stale | A measurement shows worse, or Apple documents holding back delivery at that rate and offers no way to ask for the data instead |
| 4 Nothing lost | Apple documents catching up on every missed change, so a late or dropped push costs time and never a reading | A dropped push can lose a reading for good |
| 5 Watch alone | Private database saves are documented for watchOS and allowed while a workout keeps the app running | Either is missing |
| 6 Private and complete | Value, both dates, `sourceRevision` and `device` all fit in encrypted fields that the developer cannot read, with no MirrXor server | Any of them has to be stored in clear, or the developer can read it |
| 7 Clock | A documented server time on each record can bound the Watch-to-Mac offset to 1.0 s, the limit of the existing steady gate | No such time exists, or it cannot be tied to both clocks |
| 8 One setup | No QR code, link or code at any time, at most 8 actions once, and no pairing action per session | Any of these is exceeded |
| 9 Oxygen stream | A third-party app can request repeated blood oxygen readings during a session | It can only pass on readings that the system happens to take |

The 100 ms needed for calibration is reported next to gate 7 and is not expected to be met.

### Hypotheses and predictions

| # | Prediction | Refuted by |
|---|---|---|
| H1 | A free team gets neither iCloud nor push on any platform. It does get HealthKit, which would contradict our Watch companion's README. A paid team passes, also for a Developer ID download outside the store. Today's ad hoc signed Mac app cannot use iCloud | The capability tables |
| H2 | Apple's review guidelines forbid apps to store personal health information in iCloud. Gate 2 then fails for the App Store and for TestFlight with outside testers | No such sentence, or a written exception |
| H3 | Apple calls silent pushes best effort and advises a few per hour. One push per reading needs 720, 120 or 60 an hour at 5, 30 or 60 s, so push alone fails at all three | A documented allowance of 60 or more an hour |
| H4 | A Mac that also asks on a timer breaks no published limit, and usually shows a reading after 2 to 15 s. No end-to-end measurement will be found, so gate 3 stays open | A limit below 12 saves a minute, or a published timing |
| H5 | The Watch can save directly during a workout. The phone is not more reliable, since it adds a hop and cannot read Health data while locked. It stays necessary for desk readings, when no Watch app runs | CloudKit or its saves missing on watchOS, or published failure rates the other way |
| H6 | `CKSyncEngine` picks its own moments, which suits catching up and not live display. `NSUbiquitousKeyValueStore` and iCloud Drive are too small, too slow or missing on watchOS | Documented timing or availability |
| H7 | All fields fit in `encryptedValues`. Apple can still hold the keys unless the user has turned on Advanced Data Protection. Record names and save times stay visible to Apple | Apple's security guide |
| H8 | A save from each device bounds its clock against the server. The sum stays under 1 s on a normal connection and misses 100 ms. Without that exchange a slow clock and a late delivery look the same | No server time on records |
| H9 | 6 to 8 actions once and none per session, except starting the workout that any 5 s stream needs | A count from the documented prompts |
| H10 | No third-party app can start a blood oxygen measurement, so gate 9 fails | A documented call |

**Expected verdict.** No-Go for a free build. No-Go for other people while the rule in H2 stands. Conditional
Go for the owner's own devices under a paid membership, for comparison after a session and not for live
display. Rival (d) then looks best for other people.

### Decision rule

1. **Go** for a group of users needs gates 1 to 8 to pass for at least one way they can get the app.
2. **Conditional Go** needs gates 1, 2, 4, 6 and 8, and either 5 or a documented iPhone path. Any other
   gate that is not a pass becomes a named condition. Without gate 3 the use is limited to comparison afterward.
3. **No-Go** if gate 1, 2 or 6 fails for every way they can get the app.
4. Gate 9 only decides whether oxygen may be called a stream.
5. If gate 2 fails for other people, no reading goes through iCloud in a public release. Rival (d) is then
   checked against gates 1, 2 and 8, and nothing else is added to the scope.
6. If a Mac app can read synced Health data directly, stop designing a CloudKit stream and report that first.

### Evidence rules

- **Order of trust.** Apple's documentation, rules and security guide, read in full at the passage that carries
  the claim. Then answers signed by Apple staff. Then independent developers in English and Chinese who report
  something they observed themselves. A page that repeats Apple's text is not independent.
- **Timings count only with a described setup.** Anything else is listed as an anecdote.
- **Look as hard for exceptions as for the rule in H2.** I expect that rule, so a missed exception is the likelier mistake.
- **Stop** after four different searches per topic and language bring nothing new. Then write "not found", never "does not exist".
- Gates, limits and this rule do not change once the first page is open. Corrections are listed as corrections.
