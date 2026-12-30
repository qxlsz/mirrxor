# Zero-QR streaming from Apple Watch to Mac

**Status at this commit: questions, gates and predictions only.** Nothing had been browsed or searched for this brief. Findings go in a later commit. Any change to a locked line will be listed as a deviation.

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
