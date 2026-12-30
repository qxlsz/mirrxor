# Zero-QR streaming from Apple Watch to Mac

**Verdict, 29 December 2026: SpO₂ cannot be streamed, and each session still needs one tap to start. For heart rate the answer is a conditional go.** After one pairing, the Mac can be found with no QR code and no typed address. Two conditions remain: paid Apple signing, and a device test that has not been run.

- **The Watch cannot search for the Mac or hold a socket to it.** Apple blocks Bonjour and Network framework for ordinary Watch apps and lists no exception for workouts. HTTPS requests are allowed.
- **Recommended design.** The iPhone pairs once, finds the Mac by Bonjour and gives the Watch an address and keys. The Watch then posts each reading to the Mac itself. The iPhone steps in only when the address changes or a direct request fails.
- **A steady relay through a locked iPhone is not promised.** Each Watch message wakes the iPhone app, but an Apple engineer has said such messages get limited eventually.
- **Pair by comparing six digits on both screens.** Apple's sample turns a short code into the encryption key, which lets an eavesdropper guess it offline. Apple ships no public interface for the safer kind of password exchange.
- **Free signing breaks "one-time setup".** Apps signed with a Personal Team stop after 7 days.
- **Better clocks will not fix the labels.** Pings bound the clock offset to half a round trip. How many seconds of pulse one Watch value covers is unpublished, and an Apple patent describes 4 to 20 s.

[Section 1](#1-locked-before-browsing) was [committed before any browsing](https://github.com/qxlsz/mirrxor/commit/ea338c3af909803c17120d110519af1008417d12) and is unchanged. Everything after it was written later. The findings start in [section 2](#2-results-against-the-gates) and the design is in [section 4](#4-blueprint). Nothing was built, and no device, account or health data was used.

## 1. Locked before browsing

### Decision record

- **Claim and gap.** The wanted behaviour is one setup, then Watch heart rate and SpO₂ on the Mac with no QR, no typed address and no further action, over shared Wi-Fi, a USB-C cable or a personal hotspot. Today's path ([relay at 7948771](https://github.com/qxlsz/mirrxor/tree/7948771/watch_reference), [Mac app at 986246e](https://github.com/qxlsz/mirrxor/tree/986246e/mac_app)) needs a fresh private link per session. It [stops when the iPhone app leaves the foreground](https://github.com/qxlsz/mirrxor/blob/7948771/watch_reference/WatchReference.swift#L181), [ends after 15 minutes](https://github.com/qxlsz/mirrxor/blob/7948771/watch_reference/Relay.swift#L367), sends heart rate only and listens on [one chosen IPv4 address](https://github.com/qxlsz/mirrxor/blob/986246e/mac_app/watch_relay.py#L148). Unknown is which hop Apple permits, which one survives a locked iPhone, and what replaces the link as proof of identity.
- **Closest rivals.** Today's link. A Watch app that posts HTTPS straight to the Mac. A workout mirrored to the iPhone. Bluetooth LE from Watch or iPhone to the Mac. The existing web relay.
- **Value.** A go names one path to build. A no-go stops a rewrite that would fail on a real Watch or behind a locked screen. An unresolved answer names the device test that settles it.
- **Decisive evidence.** Apple's own text permitting or forbidding each hop on a device, plus an independent report from real hardware. Success in a simulator counts for nothing.
- **Decision and bounds.** Documentation and design only. No build, device, account, paid service or participant data, and no edit to `watch_reference/` or `mac_app/`. Stop when every gate has Apple text plus an English and a Chinese search behind it, or a documented empty search.

### Questions

1. **Direct or relayed.** Can a watchOS 10, 11, 26 or later app find a Mac by Bonjour and hold a TLS socket to it on the same Wi-Fi during an `HKWorkoutSession`, or must an iPhone relay it?
2. **Locked iPhone.** With the phone locked in a pocket, what happens to `sendMessage`, `transferUserInfo` and the relay app when a reading arrives every 5 s? Does a workout keep the Watch side streaming?
3. **Discovery and trust.** Does Bonjour find the Mac across Wi-Fi, USB-C Ethernet, VPNs and Tailscale, under free and paid signing? What should the first pairing prove, so that later sessions need no action?
4. **Clocks.** How tightly can a ping over that connection bound the clock offset, and what doubt about the Watch's own averaging remains?
5. **Verdict and migration plan.**

### Hypotheses

| | Claim | Refuted by |
|---|---|---|
| **H1** Phone needed for sockets | watchOS refuses Network framework connections to this kind of app, workout or not | Apple text allowing them during a workout |
| **H2** Phone app avoidable | The Watch may still use `URLSession`, so it can post HTTPS to the Mac and the iPhone matters only for setup | Apple text against local addresses, or device reports that it fails |
| **H3** Messages are not enough | `WCSession` wakes a locked iPhone app only briefly, so a steady link needs a second background reason | Apple text promising running time, or two device reports of an hour on messages alone |
| **H4** The clock is not the limit | Pings bound the offset to tens of milliseconds, while the Watch's averaging leaves seconds | A published averaging length under 1 s |

### Evidence grades

- **A** Apple documentation, technote, SDK header, session transcript or a post by an Apple engineer, read live.
- **B** An independent developer's evidence from a real device: open source code, a reproducible report or a measurement, in English or Chinese.
- **C** A blog or summary without device detail. A lead only.
- "Allowed" and "forbidden" need grade A. "Reliable" needs A, or two independent B. Conflicts and empty searches are marked unresolved.

### Routes and gates

Routes: **W-NW** Watch to Mac with Network framework. **W-HTTPS** Watch to Mac with `URLSession`. **P-MSG** Watch messages to iPhone, then `NWConnection` to Mac. **P-MIR** the same with a mirrored workout. **BLE** Watch or iPhone to Mac by Bluetooth LE.

| Gate | Pass | Fail |
|---|---|---|
| **G1** Allowed | Apple text permits the API on a real device for this kind of app | Apple text forbids it |
| **G2** Locked iPhone | A documented mechanism keeps or wakes the sender at least every 15 s for 60 minutes, or the route needs no iPhone app. One grade B report shows 10 minutes or more | The sender is suspended with no permitted wake |
| **G3** No address, no choice | The Mac is found by service name with Wi-Fi and Ethernet both up, and with Tailscale or a VPN installed | A documented common setup makes the user pick or type |
| **G4** First pairing | One code comparison or entry. An active attacker succeeds at most once in 1,000,000 tries, and captured traffic cannot be used to test guesses offline | The code can be guessed offline |
| **G5** Unattended return | Keys and permissions last, so 90 days pass without a prompt or reinstall | A prompt or reinstall is needed sooner |
| **G6** Signing | Works without a managed entitlement. Scored apart for free Personal Team, TestFlight and App Store | A needed capability is refused |
| **G7** SpO₂ stream | Apple gives apps a new value at least every 60 s | Spot or occasional background values only |
| **G8** No start action | A 5 s heart-rate feed can begin without a touch on Watch or iPhone | Apple requires a user start |

### Decision rule

- **Go.** One route passes G1 to G6 under a named signing type.
- **Conditional go.** One route passes G1, G3 and G4, and fails none of G2, G5 and G6 under a named signing type. Every unresolved gate is covered by the device test below.
- **No-go.** Every route fails at least one of G1 to G4.
- **The literal promise is judged apart.** If G7 or G8 fails, the first sentence of the verdict says so, whatever the transport result.

### Predictions

| ID | Prediction | Confidence |
|---|---|---:|
| P1 | W-NW fails G1. A workout is no exception | 97% |
| P2 | Apple text allows W-HTTPS, and at least one independent project posts Watch heart rate to a LAN address that way | 65% |
| P3 | `sendMessage` from the Watch wakes a locked iPhone app, and no Apple text promises it steady running time | 90% |
| P4 | A mirrored workout gives the locked iPhone app a documented background path, with no promised cadence | 60% |
| P5 | The iPhone's Health store cannot be read while locked, so today's desk mode fails G2 | 95% |
| P6 | Bonjour service endpoints handle Wi-Fi plus Ethernet without a choice. Bonjour does not cross Tailscale | 85% |
| P7 | Personal Team signing allows HealthKit and Bonjour but expires after 7 days, so it fails G5 | 90% |
| P8 | A 6-digit code used directly as a TLS pre-shared key fails G4 | 90% |
| P9 | Apple ships a public password-authenticated key exchange usable for this by SDK 26 or 27 | 45% |
| P10 | The LAN hop bounds the offset within 50 ms. The averaging doubt stays at 5 s or more | 90% |
| P11 | G7 fails | 97% |
| P12 | G8 fails | 85% |
| P13 | Verdict: conditional go for heart rate, no-go for the literal promise | 75% |

**Prior exposure.** These are not blind. The repository's [clock notes](https://github.com/qxlsz/mirrxor/blob/b11345b/experiments/clock/README.md) and [window study](https://github.com/qxlsz/mirrxor/blob/05e79bd/docs/wearables.md#pairing-watch-readings-with-20-s-webcam-windows) were read first. They already cite Apple on blocked Watch sockets, reachability during a workout and mirrored data that can wait for minutes. The author also knows these frameworks in general. All of it will be checked again at the source.

### Device test for a later sprint, limits fixed now

Not run here. A signed build, iPhone locked in a pocket, Watch on the wrist in a workout, Mac in normal use.

- **Steady.** Three runs of 60 minutes. At least 95% of readings reach the Mac within 10 s of their date, no gap exceeds 30 s, and nothing is touched after the start.
- **Return.** After a Mac sleep of 10 minutes, a Wi-Fi change, a VPN switched on, a restart of each device, a hotspot and a USB-C cable, the stream is back within 30 s without a touch.

### Search plan

Apple technotes, framework pages, release notes, session transcripts, membership tables and engineer posts. English: open source projects that stream Watch heart rate, bug reports and device measurements. Chinese: the same on GitHub, Gitee, CSDN, Juejin, Zhihu, SegmentFault, Cnblogs and V2EX, combining 苹果手表, 实时心率, 局域网, 推流, 锁屏, 后台, 本地网络权限, 蓝牙广播 and 免费签名 with the API names. Every cited page must have been opened live, with its date or revision noted where it has one.

## 2. Results against the gates

**HYB** is a route added after reading, so it is listed as a deviation. The iPhone app pairs and finds the Mac. The Watch posts HTTPS straight to the Mac. The iPhone relays only when that fails.

The other routes are defined in section 1. In short, W-NW is a Watch socket to the Mac, and W-HTTPS is a Watch request to the Mac with no help from a phone. P-MSG sends Watch messages through the iPhone app, P-MIR adds a mirrored workout to that, and BLE is Bluetooth.

| Gate | W-NW | W-HTTPS | P-MSG | P-MIR | BLE | HYB |
|---|---|---|---|---|---|---|
| **G1** Allowed | **Fail** | Pass, contested | Pass | Pass | Pass | Pass, contested |
| **G2** Locked iPhone | Not scored | Unresolved | Unresolved | Unresolved | Unresolved | Unresolved |
| **G3** No address, no choice | Not scored | **Fail** | Pass | Pass | Pass | Pass |
| **G4** First pairing | Not scored | Not scored | Pass | Pass | Pass | Pass |

W-HTTPS fails G3 on its own because the Watch cannot browse, so a person has to type the address. G4 passes for the pairing in [section 3.5](#35-how-should-the-first-pairing-work), whatever the route. Every G3 and G4 pass rests on documents, not on a device. The remaining gates do not depend on the route.

| Gate | Result |
|---|---|
| **G5** Unattended return | Personal Team **fails** at 7 days. TestFlight reaches exactly 90 days per build. App Store passes. The Mac app also needs an Apple-issued signature |
| **G6** Signing | Pass for all three. Free accounts get HealthKit, background modes and Keychain sharing, and Bonjour with a declared service type needs no entitlement |
| **G7** SpO₂ stream | **Fail.** Apple describes a [15 s spot check and occasional background readings](https://support.apple.com/en-us/120358), usually when still. An Apple engineer said apps [cannot ask for more](https://github.com/emin-grbo/WWDCLounges/blob/c4ecea0/docs/wwdc22/watchos-lounge.md?plain=1#L581). HealthKit wakes a Watch app [at most hourly for most types](https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery(for:frequency:withcompletion:)) |
| **G8** No start action | **Not met.** The iPhone app can [start the Watch workout](https://developer.apple.com/documentation/healthkit/hkhealthstore/startwatchapp(with:completion:)) without a touch on the Watch. I found no documented way for a Mac to wake a suspended iPhone app over the network to do so. Starting a body sensor unasked would also be wrong |

**By the locked rule,** no route earns a go, because G2 is unresolved everywhere. P-MSG, P-MIR, BLE and HYB each earn a conditional go under paid signing. HYB is recommended because it asks the least of a locked iPhone and keeps P-MSG as its fallback.

**What could change that.** "Contested" marks the forum reply in [section 3.1](#31-can-the-watch-reach-the-mac-directly). I could not open it, so under the lock it counts as a lead and not as evidence. If someone opens it and confirms it, G1 for HYB becomes unresolved. The verdict would then rest on P-MSG, and the same bench test would still decide.

**One rival is closed.** Reading Watch data from HealthKit on the Mac fails, because [macOS has no HealthKit store](https://developer.apple.com/documentation/healthkit/about-the-healthkit-framework).

**One neighbour arrived meanwhile.** While this was being written, main gained a [signed Health Shortcut](https://github.com/qxlsz/mirrxor/blob/adadbb6/README.md#one-scan-apple-watch-sync). It sends up to 200 heart rate and blood oxygen samples each from the last hour to the web dashboard, after a QR scan or a tap per sync. So delayed SpO₂ values already have a path. It is not a live feed, it does not reach the Mac app, and its server can read the samples. A Shortcut that posts to the Mac instead would avoid app signing. I did not research that.

## 3. Answers

### 3.1 Can the Watch reach the Mac directly?

**Not by socket.** [TN3135](https://developer.apple.com/documentation/technotes/tn3135-low-level-networking-on-watchos) names `NWBrowser`, `NWConnection` and `URLSessionWebSocketTask` as low-level networking. It allows them only during audio streaming, a CallKit call or a tvOS pairing. Anywhere else a connection waits with `ENETDOWN`. The rule has been enforced since watchOS 9, so it covers 10, 11, 26 and 27. The note was last edited on 16 July 2026. The simulator allows everything, so success there proves nothing.

**Yes by HTTPS, over a route the app cannot see.** The same note says all apps may use `URLSession` equally. The system sends each request [through the iPhone, known Wi-Fi or cellular](https://developer.apple.com/documentation/watchos-apps/keeping-your-watchos-app-s-content-up-to-date). A [peer-reviewed study](https://doi.org/10.56553/popets-2025-0121) of the protocol found that the Watch prefers the iPhone even when it has Wi-Fi. A system service on the phone forwards the traffic, not our app, and its tunnel works even before the phone is first unlocked.

| Device report | What happened |
|---|---|
| [HDS Desktop](https://github.com/Rexios80/hds_desktop/blob/04ff4fc/README.md), with an App Store app for watchOS 10+ | The Watch sends HTTP requests to a typed LAN address. A Chinese [chart tool](https://github.com/javatoai/apple-watch-hds-heart-rate/blob/6d45584/README.md) and [VS Code extension](https://github.com/FlippySun/Heart-Socket/blob/9589d32/README.md) rely on it |
| [pulse-on-mac](https://github.com/aaryanvani-PM/pulse-on-mac/blob/ffeea01/Docs/HOW-IT-WORKS.md), November 2026 | Watch to Mac over Wi-Fi, no iPhone app, free Apple ID. The Mac's address has to be typed as part of an 11-digit number |
| [Heart-Socket](https://github.com/FlippySun/Heart-Socket/blob/9589d32/README.md?plain=1#L108) (Chinese) | `.local` names need the Watch on Wi-Fi itself, with the phone's Bluetooth off |
| [Home Assistant #5867](https://github.com/home-assistant/iOS/issues/5867), September 2026 | Through a phone on the home network, the first request worked and later ones timed out. The maintainer could not reproduce it, then [shipped a relay through the phone app](https://github.com/home-assistant/iOS/pull/5871) with direct sending as the fallback |
| [OpenClaw #217804](https://github.com/openclaw/openclaw/issues/217804), December 2026, watchOS 27.3 | Long-lived sessions restarted about every 25 to 30 s unless the phone's Wi-Fi and Bluetooth were off |

**One conflict.** An Apple engineer's forum reply is [quoted](https://github.com/alexey1312/reachy-mini-swift/blob/d3f679e/docs/research/watchos.md?plain=1#L25) as saying that a Watch request to a LAN address "won't work by default". Apple's forum shows scripts a human check, so I saw only that quotation and a search excerpt. The reports above show it can work. They also show why the design uses short requests to a numeric address and never depends on one lasting connection.

### 3.2 What happens when the iPhone is locked?

**The Watch side should keep sending. The phone side may stop.** Neither has a measured hour behind it.

| Path | Apple's text | At one reading per 5 s |
|---|---|---|
| `sendMessage` | [Wakes the iPhone app in the background](https://developer.apple.com/documentation/watchconnectivity/wcsession/sendmessage(_:replyhandler:errorhandler:)). An Apple engineer in the [2022 watchOS lounge](https://github.com/emin-grbo/WWDCLounges/blob/c4ecea0/docs/wwdc22/watchos-lounge.md?plain=1#L1104): "you can't due this forever, as the messaging will be limited eventually" | Works at first, with no promised duration |
| `transferUserInfo` | Queued, in order, and [possibly delayed](https://developer.apple.com/documentation/watchconnectivity/wcsession). ["Like posting a letter"](https://developer.apple.com/videos/play/wwdc2021/10003/) | Good for keys, wrong for live readings |
| Mirrored workout | A suspended phone app is woken periodically, with perhaps ["several minutes between delegate calls"](https://developer.apple.com/documentation/healthkit/hkworkoutsessiondelegate/workoutsession(_:didreceivedatafromremoteworkoutsession:)) | Not a 5 s feed on paper |
| Health data on the phone | [Encrypted when the phone locks](https://developer.apple.com/documentation/healthkit/protecting-user-privacy) | Today's desk mode cannot run behind a locked screen |
| `URLSession` on the Watch | [Does not rely on an iPhone app](https://developer.apple.com/videos/play/wwdc2021/10003/) | Not tied to the phone's lock in anything I read |

**On the Watch.** A workout [keeps the app running](https://developer.apple.com/documentation/healthkit/running-workout-sessions) with the wrist down, unless it uses too much CPU. One gap remains. Apple describes [ordinary requests](https://developer.apple.com/documentation/watchos-apps/making-default-and-ephemeral-requests) only for an app in the foreground. Shipping apps send during workouts anyway, so the test must include a lowered wrist.

**Device reports about the phone disagree.** None states a locked run of 10 minutes or more on current software, so G2 stays unresolved.

- **It held.** [goldeneye-vr](https://github.com/MrSco/goldeneye-vr/blob/dba5dfbd48/docs/apple-watch.md?plain=1#L737) relayed through a locked iPhone 16 Pro Max while a mirrored workout ran, and went silent when it ended. [HRBridge](https://github.com/RaphaelTravnicek/HRBridge/blob/5ea3e0c/README.md?plain=1#L177) says the phone can be pocketed and locked. It also declares a Bluetooth background mode.
- **It did not.** [phobos](https://github.com/aikhanjum/phobos/blob/0b67114/phobos-watch-bridge/README.md?plain=1#L69) says Watch messages drop once the phone app is suspended. [PulseCast](https://github.com/daniel-weih/wrist-pulse-cast/blob/049cc87/README.md?plain=1#L116) (Chinese) calls the link most stable with the iPhone app in front. [hr-relay](https://github.com/fent700/hr-relay/blob/ea5e295/README.md?plain=1#L18) adds an iPhone workout and location updates to stay alive.

A suspended app can also [lose its open sockets](https://developer.apple.com/library/archive/technotes/tn2277/_index.html). The phone should make one short request per wake and hold nothing open.

### 3.3 Does discovery work on every network?

The iPhone browses, because the Watch may not. `NWBrowser` [reports every interface](https://developer.apple.com/documentation/network/nwbrowser/result) a service was seen on, and Apple's interfaces [connect by name](https://developer.apple.com/documentation/technotes/tn3151-choosing-the-right-networking-api) and choose the address themselves. A Mac with Wi-Fi and Ethernet therefore needs no choice from the user. The app must connect to the service and not to a saved address. One paired phone [stayed on "Reconnecting"](https://github.com/milad-alizadeh/argo-universal/issues/2351) because it kept dialling an old address, probably one from its charging cable.

| Link | Expect | Basis |
|---|---|---|
| Same Wi-Fi, or Mac on Ethernet in the same network | Works | Apple documentation and the reports above |
| USB-C cable, hotspot off | The phone app should work. The Watch cannot post directly | All 41 of an iPad's cable sessions in [sill's log](https://github.com/Saffsanity/sill/blob/4bb0e6e/docs/home-pairing-plan.md?plain=1#L150) used a link-local address, which means nothing to a third device |
| iPhone hotspot | Must be tested | A name served by the phone [resolved for a client](https://github.com/viktor-svirsky/tether/pull/506). Another developer says the hotspot [drops Bonjour](https://github.com/ustacode/moblin/pull/1), without a device test |
| Tailscale installed | LAN path should be unaffected, which is my inference | [Bonjour does not cross Tailscale](https://github.com/tailscale/tailscale/issues/1013), an open request since 2020 |
| Full-tunnel VPN on the Mac | May block all local traffic | macOS [does not exempt local networks by default](https://developer.apple.com/documentation/networkextension/nevpnprotocol/excludelocalnetworks), iOS does |
| VPN on the iPhone | Usually fine | It leaves [the phone-to-Watch link](https://developer.apple.com/documentation/networkextension/nevpnprotocol/includeallnetworks) alone. Requests the phone forwards for the Watch can still go through it, as [one server log](https://github.com/home-assistant/iOS/issues/5984) shows |

### 3.4 Which permissions and signing does it need?

- **Declarations.** Both apps give a reason in `NSLocalNetworkUsageDescription` and list `_mirrxor._tcp` in `NSBonjourServices`. Today both have the first and neither has the second.
- **Prompts.** [TN3179](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy) says the iPhone asks once for Local Network access and remembers the answer. The app must be in front at that moment, because an undecided app is refused silently in the background. watchOS has no such prompt.
- **The Mac gains a prompt.** Registering a Bonjour service needs the same permission. Today's plain listener does not.
- **The Mac app needs a stable identity.** macOS ties that permission to the code signature. Apple advises an Apple-issued identity, and our builds are signed ad hoc. It also needs a unique executable UUID, which [PyInstaller has provided since 6.13](https://github.com/pyinstaller/pyinstaller/blob/develop/doc/CHANGES.rst). We pin 6.22.3.
- **Store rules.** Apps that stream workout heart rate are on sale ([HDS](https://apps.apple.com/us/app/id1496042074), [HeartCast](https://apps.apple.com/us/app/heartcast-heart-rate-monitor/id1499771124)). The [guidelines](https://developer.apple.com/app-store/review/guidelines/) limit background services to their intended purpose (2.5.4) and forbid health data in iCloud (5.1.3). iCloud may carry keys, never readings.

| Signing | HealthKit, background modes, Bonjour | How long an install lasts |
|---|---|---|
| Personal Team, free | [Yes](https://developer.apple.com/help/account/reference/supported-capabilities-ios/). No iCloud or push | [7 days](https://developer.apple.com/help/account/basics/about-your-developer-account), then rebuild and reinstall. 3 devices |
| TestFlight, paid | Yes | [90 days per build](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview/) |
| App Store, paid | Yes, after review | Neither limit applies |

### 3.5 How should the first pairing work?

**Do not use the code as the key.** [Apple's sample](https://developer.apple.com/documentation/network/building-a-custom-peer-to-peer-protocol) hashes a 4-digit code into a TLS pre-shared key, on a cipher suite without Diffie-Hellman. Anyone who records one handshake can then [test guesses offline](https://www.rfc-editor.org/rfc/rfc4279.html#section-7.2). The standard remedy is a [password-authenticated exchange](https://www.rfc-editor.org/rfc/rfc9257.html#section-4.2).

**Apple offers none publicly.** I searched Apple's documentation indexes for Security, CryptoKit and Network, and the headers of the macOS 27.3 SDK. Both list pre-shared keys and neither lists a password exchange. [sill](https://github.com/Saffsanity/sill/blob/4bb0e6e/docs/home-pairing-plan.md?plain=1#L115), another iPhone-to-Mac app, reached the same finding. It estimated that one graphics card breaks six digits in about 70 s, and it uses twelve.

**Compare digits instead of entering them.** Derive six digits from the key exchange and show them on both screens. If one side must commit before it sees the other's random number, an attacker gets [only one guess](https://www.rfc-editor.org/rfc/rfc6189.html#section-4.4.1.1). That is 1 in 1,000,000 per attempt. The digits are not secret, so there is nothing to guess offline.

**Later sessions need no action.** Both sides keep their keys in the Keychain. The class Apple recommends for [background apps](https://developer.apple.com/documentation/security/ksecattraccessibleafterfirstunlockthisdeviceonly) stays readable behind a locked screen, once the phone has been unlocked after a restart.

### 3.6 How well can the clocks be aligned?

**A ping bounds the offset to half the round trip.** The Watch notes on its own elapsed clock when it sends (w1) and when the answer arrives (w2). The Mac notes arrival (m1) and reply (m2). Mac time minus Watch time lies between m2 − w2 and m1 − w1. That range is as wide as the round trip less the Mac's handling time. Overlapping many such ranges narrows it, after an allowance for drift.

- **Posting directly removes a hop.** The [clock trial](https://github.com/qxlsz/mirrxor/blob/b11345b/experiments/clock/README.md) found that round trips must total under about 190 ms to place a reading within 100 ms. A direct request has that whole allowance for its one round trip and needs no phone clock.
- **I found no usable measurement of a real round trip.** For WatchConnectivity I found nothing. One [iPhone-to-Mac study](https://arxiv.org/html/2508.01110v1) reports 70.4 ms one way, but it subtracts its own median offset, so that is not an absolute delay. The bench has to measure it.
- **It still beats today's path.** Health sync can arrive minutes late and compares two wall clocks unchecked. Apple [claimed 50 ms from UTC](https://www.macrumors.com/2015/12/30/apple-watch-precise-time-keeping/) for the Watch in 2015, which a session cannot verify. A ping gives every reading a bound and exposes a clock that jumps.
- **The larger doubt stays.** Apple says the Watch reports [one value every 5 s, "not an average"](https://www.apple.com/health/pdf/Heart_Rate_Accuracy_Study_2026.pdf), chosen as [the best measurement in each 5 s window](https://www.apple.com/health/pdf/Heart_Rate_Calorimetry_Activity_on_Apple_Watch_November_2024.pdf). Its [patent](https://patents.google.com/patent/US10201286B2/en) computes each measurement from 8 s of signal, adjustable from 4 to 20 s. Nothing is published for a shipped Watch. Even 4 s is 40 times the 100 ms target, so labels stay provisional under the [steady-pulse rule](https://github.com/qxlsz/mirrxor/blob/2d04dd0/docs/wearables.md).

## 4. Blueprint

```mermaid
flowchart LR
    W["Apple Watch<br/>workout running"] -->|"one HTTPS request per reading"| M["Mac app<br/>_mirrxor._tcp"]
    W -.->|"only if that fails"| P["iPhone app<br/>may be locked"]
    P -.->|"finds the Mac, relays, returns the address"| M
```

### Pair once, with both apps open

1. **Link iPhone** on the Mac opens a 2-minute window and advertises `_mirrxor._tcp`.
2. The iPhone app lists Macs with an open window. The user taps one. The app connects by TLS and notes the Mac's public key without trusting it yet.
3. The iPhone sends the hash of a 32-byte random number. The Mac answers with its own random number. Only then does the iPhone reveal its number, and the Mac checks it against the hash.
4. Both sides hash the Mac's public key and the two random numbers into six digits. The user compares them and confirms **on both screens**. The Mac shows one request at a time, and three failures close the window.
5. The Mac issues one random 256-bit key for the iPhone and another for the Watch, so either can be revoked. The iPhone pins the Mac's public key and passes address, port, pin and Watch key to the Watch.

The exchange is a standard construction, but this is a sketch. Someone who did not write it should review it before release.

### Send each reading

- **Direct first.** The Watch posts to the last address that worked. After 4 s without an answer it hands the same reading to the iPhone, and tries its other addresses and the `.local` name meanwhile. The bench should tune the 4 s, since a sleeping Watch radio [can take several seconds](https://github.com/aaryanvani-PM/pulse-on-mac/blob/ffeea01/Watch/LinkClient.swift#L52) to wake.
- **Every request stands alone.** No WebSocket, no long poll and no reliance on a reused connection.
- **Repeats are harmless.** Each request carries the reading's ID, date, value and clock stamps, authenticated with the Watch key inside pinned TLS. The Mac counts each ID once, whichever way it came.
- **Late readings are dropped** after 15 s, as today. A gap is shown as a gap.
- **A woken iPhone does three things.** It browses for a few seconds, relays the reading and returns the current addresses. It never passes on link-local ones.
- **The service name is random at each launch.** Anyone on the network [can read Bonjour names](https://developer.apple.com/documentation/technotes/tn3213-moving-from-multipeer-connectivity-to-network-framework), so a short tag made with the pairing key lets only the paired iPhone recognise its Mac.
- **Sharing stays visible.** The Watch and Mac both show it, with Stop in one tap. The time limit remains, but the user picks it.

### What changes

Compared with the [relay at 7948771](https://github.com/qxlsz/mirrxor/tree/7948771/watch_reference) and the [Mac app at 986246e](https://github.com/qxlsz/mirrxor/tree/986246e/mac_app). Nothing here was edited. Main at adadbb6 has the same relay files, and only the name, version and updater entries in `Public.spec` differ.

| Part | Today | Change |
|---|---|---|
| `mac_app/watch_relay.py` | One IPv4 address, random port, 1-hour certificate, one client, 2 minutes to connect | Lasting key in the Keychain, fixed port, several clients, HTTPS requests, repeats dropped by ID |
| New Swift bridge, loaded like `Camera.dylib` | None | `NWListener` with Bonjour on every interface, limited to the [local link](https://developer.apple.com/documentation/network/nwparameters/acceptlocalonly) |
| `Public.spec`, `Pulse.spec` | Usage text only, ad hoc signature | Add `NSBonjourServices`. Sign with an Apple-issued identity. [Register the service type with IANA](https://developer.apple.com/documentation/technotes/tn3213-moving-from-multipeer-connectivity-to-network-framework) before release |
| iPhone `Info.plist` | Usage text only | Add `NSBonjourServices` |
| `lan.py`, `lan_ui.py` | User picks a network | Fallback only |
| `WatchReference.swift`, `Relay.swift` | Pasted link, stops in the background | Find, pair, and answer the Watch in the background |
| `PhoneBridge.swift` | Runs while the screen is open | Activates at launch and works when woken |
| `Watch/IndoorWalk.swift` | Messages only, stops if the phone is away | Adds the direct sender and keeps going without the phone |
| Wire format | Date and BPM | The [timed format](https://github.com/qxlsz/mirrxor/blob/b11345b/experiments/clock/README.md#message-format-version-1), with a new clock ID per run |

The Watch app needs [`NSAllowsLocalNetworking`](https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsallowslocalnetworking) to reach an IP address. One project already [checks a pinned self-signed certificate on the Watch](https://github.com/Rylan-Meilutis/Seds-Ground-Station-Frontend/blob/dbd04be/docs/watch-companion.md?plain=1#L673), though it switches off more of Apple's transport checks. If the narrower setting refuses the pin, seal each reading with the Watch key instead, as pulse-on-mac does.

### Order of work

| Step | Build | Leave only when |
|---|---|---|
| **0 Bench** | A throwaway signed app that logs reading IDs and times, never BPM. Compare direct sending, message relay, and message relay with a mirrored workout. Repeat direct sending with the phone's radios off | One way meets the [limits fixed in section 1](#device-test-for-a-later-sprint-limits-fixed-now). Round trips, routes, gaps and builder updates per minute are recorded |
| **1 Mac** | Lasting identity, Bonjour, HTTPS intake | A test client reconnects by itself after an app restart, sleep and an address change. An unpaired client is refused |
| **2 iPhone** | Pairing and address service | A fake Mac in the middle produces different digits. A locked phone answers an address question |
| **3 Watch** | Direct sender with the iPhone as fallback | A reading sent twice counts once. A wrong pin is refused. Stop ends the sensor session |
| **4 Clocks** | Offset bounds beside each reading | Bounds survive an app relaunch on each device. Labels remain provisional |

**Expect one line of the locked return test to fail.** It restarts each device and asks for the stream back without a touch. I expect a restarted Watch to have no running workout, so that line would need the one tap from G8. Decide before the bench whether to accept that.

**Do not start step 1 before step 0 passes.** If direct sending passes alone, leave out the relay and keep the iPhone for pairing and addresses only.

**If nothing passes,** keep today's link and an open iPhone app, and test Bluetooth next. Apple lets a Watch app hold a Bluetooth connection [during a background session](https://developer.apple.com/videos/play/wwdc2021/10005/), with the Mac as the accessory. A search excerpt of a forum report mentions a drop after about 3 minutes with the wrist down. The reverse is closed, because the macOS 27.3 SDK marks creating a `CBPeripheralManager` as unavailable on watchOS. One project [calls it anyway](https://github.com/andrewhdurnford/watch-hr-bridge/blob/bf84150/Watch/WatchBroadcaster.m), which store rule 2.5.1 forbids.

**The owner needs to decide:**

1. Paid Apple Developer Program membership, or a reinstall every 7 days.
2. One signed bench session on their own iPhone, Watch and Mac.
3. Whether one tap per session, with a time limit they choose, is acceptable.

## 5. Blockers and risks

| Item | Kind | What to do |
|---|---|---|
| No SpO₂ stream | Permanent | Drop it from the promise. Do not show old spot values as live |
| No Bonjour or sockets on the Watch | Permanent | The iPhone finds the Mac |
| Free signing lasts 7 days | Permanent for free accounts | Paid signing |
| Relay through a locked iPhone is not promised | Open | Step 0 |
| The Watch's network route is hidden and sometimes stalls | Open | Short requests, several addresses, step 0 |
| Readings every 5 s need a workout | Permanent | One tap to start. Apple rates workout tracking at [up to 10 hours on Series 12 and 18 on Ultra 4](https://www.apple.com/watch/battery/). It [ends another app's workout](https://developer.apple.com/documentation/healthkit/hkworkoutsession) and may affect Activity rings, on which reports differ |
| Mac permission follows the signature | Fixable | Apple-issued identity before Bonjour ships |
| A VPN on the Mac can capture local traffic | Outside our control | Say so in the app |
| watchOS 27 may lose workout heart-rate samples on some Series 10 | Unconfirmed, seen only in search excerpts | Count updates in step 0. One project still got [live values from the workout builder](https://github.com/CodeWithCJ/SparkyFitness/pull/2575) on that hardware, and our app reads the same source |

## 6. How the predictions did

Ten of 13 held. P9 did not come true, P10 is unresolved and P12 did not fit its gate.

| ID | Confidence | Outcome |
|---|---:|---|
| P1 | 97% | Held. Sockets are blocked and no workout exception exists |
| P2 | 65% | Held. HDS and pulse-on-mac both post to a LAN address |
| P3 | 90% | Held. Apple documents the wake and promises no running time |
| P4 | 60% | Held. Deliveries may be minutes apart |
| P5 | 95% | Held. The phone's Health store is encrypted while locked |
| P6 | 85% | Held on documentation. Not tested on a device |
| P7 | 90% | Held |
| P8 | 90% | Held. Two standards and one developer's estimate agree |
| P9 | 45% | Did not come true. The 27.3 SDK has no such interface |
| P10 | 90% | Unresolved. No usable round trip was found, and the averaging length is unpublished |
| P11 | 97% | Held |
| P12 | 85% | Not met, but Apple's text stops short of requiring a touch, so the gate's fail wording does not fit |
| P13 | 75% | Held |

**Hypotheses.** H1 stands. H2 stands in part. The iPhone app can be left out of sending, but not out of finding the Mac. H3 stands on Apple's words, while one device report suggests a mirrored workout is the second reason a phone app needs. H4 is likely and unproven.

## 7. What was read, and what changed after the lock

- **Apple.** Six technotes, the framework pages linked above, six session transcripts, three sample projects, the macOS 27.3 SDK headers, and release notes from watchOS 26 to the 27.4 beta. Those notes list no change to the Watch networking rule. All were opened on 29 December 2026.
- **Independent, English.** Project code, documents and issue threads on GitHub, linked at the commit read. Most are single reports from one developer's devices.
- **Independent, Chinese.** Four project documents, three of them cited. Six web searches in Chinese returned no article from CSDN, Juejin, Zhihu, SegmentFault, Cnblogs or V2EX that tested any of this. That gap is real.
- **Not opened.** Apple's developer forum, which asks scripts for a human check. Three threads matter here: 785846 on LAN requests, 844843 on Bluetooth during workouts and 849181 on watchOS 27 heart rate. The text marks each place that rests on an excerpt. A person should read them before step 0.

Quotations and links were checked against the saved pages. No second reader has reviewed this brief.

**Deviations from the lock.**

1. HYB was added after reading and scored on the same gates. The verdict is the same without it, because P-MSG also earns a conditional go.
2. G8 is recorded as "not met" instead of "fail", for the reason given at P12.
3. The 2022 lounge answers come from an archive kept by attendees, so they are weaker than a page on Apple's own site. It shows hosts by first name and attendees by an ID, so I take the two speakers quoted here to be Apple staff.
4. The task named watchOS 10, 11 and 26. watchOS 27 is current, so it is covered too.
5. Main moved during the sprint. This branch starts at cf835de and still merges cleanly. It was not rebased, because that would replace the pushed lock commit.
