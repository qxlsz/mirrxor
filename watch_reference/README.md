# Watch Reference

A foreground iPhone companion for pulse-mac with two separate sources. **Desk · Health sync** is the default. It reads Watch heart rate synced to the phone with read-only permission. It starts no workout and needs no Watch app running. Readings can be minutes apart and arrive late. **Watch workout** is optional for genuine indoor walks. Both use the same paired Mac connection, without a cloud backend or app-owned measurement logs.

## Build, sign and first launch

### 1. MacBook SDK preflight (read-only, offline)

Before opening Xcode or connecting a device, run the read-only preflight from this directory (Python 3 stdlib only, no network or account access):

```sh
python3 preflight.py            # exit 0 = ready, 1 = project defect, 2 = MacBook SDKs missing
python3 preflight.py --mode project
```

If the MacBook has only Command Line Tools (`xcode-select -p` is `/Library/Developer/CommandLineTools`), install full Xcode 16 or later, switch the active developer directory (`sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`), and install both **iOS** and **watchOS** platforms in **Xcode > Settings > Components** (or `xcodebuild -downloadPlatform iOS` and `xcodebuild -downloadPlatform watchOS`, per [Apple's component guide](https://developer.apple.com/documentation/xcode/downloading-and-installing-additional-xcode-components)). Re-run `python3 preflight.py` until it exits `0`.

### 2. Unsigned simulator compile (no Apple Account or signing)

From this directory with full Xcode 16+ and both simulator SDKs installed:

```sh
xcodebuild -project WatchReference.xcodeproj -scheme WatchReference \
  -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
xcodebuild -project WatchReference.xcodeproj -scheme IndoorWalk \
  -destination 'generic/platform=watchOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

Both shared schemes live in `WatchReference.xcodeproj/xcshareddata/xcschemes/`. If Xcode rewrites scheme metadata on first open, `-target WatchReference` and `-target IndoorWalk` are equivalent build targets.

### 3. Signing prerequisites for physical iPhone + Apple Watch

1. **Paid Apple Developer Program team required for HealthKit on device.** Both `WatchReference` (`WatchReference.entitlements`) and `IndoorWalk` (`Watch/IndoorWalk.entitlements`) declare `com.apple.developer.healthkit`. Per [Apple's iOS capability matrix](https://developer.apple.com/help/account/reference/supported-capabilities-ios/) and Xcode signing rules, free Personal Teams do not support provisioning the HealthKit capability on physical devices. Sign into Xcode with a HealthKit-enabled Apple Developer Program team and select the **same** team on both targets under **Signing & Capabilities**. Keep `CODE_SIGN_STYLE = Automatic` (never commit `DEVELOPMENT_TEAM` or profile names).
2. **Change `PHONE_BUNDLE_ID` at the Project level, not only on one target.** In `WatchReference` **Project > Build Settings** (both Debug and Release), replace `org.example.WatchReference` with a globally unique reverse-DNS ID (for example `com.<your-handle>.WatchReference`). `WatchReference` uses `$(PHONE_BUNDLE_ID)`, `IndoorWalk` uses `$(PHONE_BUNDLE_ID).watchkitapp`, and `Watch/Info.plist` sets `WKCompanionAppBundleIdentifier = $(PHONE_BUNDLE_ID)`. Editing only the iPhone target's Bundle Identifier in Signing & Capabilities desynchronizes the Watch bundle prefix and companion pairing.
3. **Keep capabilities minimal.** Keep only **HealthKit** on `WatchReference` (no Background Modes, no HealthKit write description, no background delivery). Keep **HealthKit** and **Background Modes > Workout processing** (`WKBackgroundModes = ["workout-processing"]`) on `IndoorWalk`. Do not add Clinical Health Records, Background Delivery, or App Groups.

### 4. First launch on your own paired devices

1. **Enable Developer Mode on both devices.** Connect the unlocked iPhone to the Mac, tap **Trust This Computer**, then turn on **Settings > Privacy & Security > Developer Mode** on both iPhone and paired Apple Watch (each device restarts and asks for passcode confirmation; see [Apple Developer Mode docs](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)). Confirm both device UDIDs register with Xcode automatic signing.
2. **Install and verify desk mode first (no workout).** Select the `WatchReference` scheme and your iPhone run destination, then run. Verify the app opens to **Desk · Health sync**. Tap **Read heart rate from Health**, grant read-only Heart Rate access, and confirm no workout indicator appears on Apple Watch.
3. **Verify private LAN relay.** Start `Receiver` on the Mac on the same private IPv4 Wi-Fi, paste the private pairing link on iPhone, allow the one-time **Local Network** prompt (`NSLocalNetworkUsageDescription`; see [TN3179](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy)), confirm `Connected`, and tap **Stop sharing** to verify clean teardown.
4. **Install and verify optional Indoor Walk only when walking indoors.** Because `WatchReference` embeds `IndoorWalk.app` (`Embed Watch Content` -> `$(CONTENTS_FOLDER_PATH)/Watch`), install it via the Watch app or run the `IndoorWalk` scheme targeting your paired Apple Watch. Pair iPhone in **Watch workout** mode first, open **Indoor Walk** on Watch, tap **Indoor walk…** -> **Start & share**, grant Workout + Heart Rate access on Watch, confirm samples arrive, then tap **Stop & discard** and confirm no workout record was saved in Apple Health.

## Share a recent interval

Select 1, 5, 10 or 15 minutes and tap **Read heart rate from Health**. The end is fixed when you tap, before the permission sheet. Review sample count, longest gap (including edges), skipped sources and UTC rows. If sync is delayed, use **Retry same interval**. Empty results can also mean missing permission. HealthKit keeps denial private.

Use **Share CSV** and choose AirDrop to your Mac, then import the file into pulse-mac for the corresponding session. Share only with trusted recipients. The receiving app can retain a copy. **Clear preview** removes the in-memory preview.

[example.csv](example.csv) is synthetic. CSV is UTF-8 with LF endings and exactly `timestamp_utc,bpm`. Time is HealthKit sample start in ISO 8601 UTC at millisecond resolution. Repeated timestamps are preserved in the preview and CSV. There is no interpolation, averaging, or substitution of sync time. Only nonmanual, finite readings in the importer range (0, 300] with an Apple source bundle prefix and a product type such as `Watch7,1` qualify. This conservative heuristic can reject genuine readings with missing or different metadata. Display names alone never qualify.

## Pair a foreground desk session

1. Put the iPhone and Mac on the same trusted private IPv4 LAN. Keep device clocks synchronized. Enable the receiver in pulse-mac. If prompted, permit incoming connections for the Mac app on that network.
2. Transfer the complete private pairing link from your own Mac to the iPhone using a trusted channel, for example Universal Clipboard if already configured. Paste into the secure field and tap **Pair and share for 15 minutes** within two minutes. Treat the link as a secret. Avoid shared clipboards, screenshots, chat, logs and third-party QR services. Overwrite the clipboard after pairing.
3. Keep the iPhone app visible and unlocked. The session begins after authentication. An anchored HealthKit query forwards qualifying readings whose original starts fall within that session, as they arrive. A queued count does not guarantee receipt or matching on the Mac. Sparse data, delayed sync and clock differences can leave windows unmatched. For samples arriving after stop, try the recent CSV preview.
4. Tap **Stop sharing** or stop the Mac receiver. Backgrounding the phone, connection loss or the 15-minute limit also ends sharing. A stop drops readings the phone has not sent yet. A heartbeat checks connectivity every five seconds with a 20-second timeout. Pair afresh after disconnecting. If connection fails, check Local Network permission, the Mac firewall, Wi-Fi client isolation and the selected LAN interface.

## Optional indoor walking workout

Only use this when actually walking indoors. A workout increases sensor activity and battery use, can affect Activity rings, and may interrupt an existing workout. The Watch needs permission to share workouts to run the session. This app discards its workout builder on stop and never calls finish to save a workout. Apple Watch can independently retain samples including heart rate and energy in Health. Discarding does not erase those samples. See [Apple workout sessions](https://developer.apple.com/documentation/healthkit/running-workout-sessions).

1. Follow the Mac pairing steps above, choosing **Watch workout** on iPhone before pairing. Keep the phone open. Wait for the Mac connected prompt. The phone does not query Health history in this mode.
2. On Watch open **Indoor Walk**, read the effects, tap **Indoor walk…**, then **Start & share**. Grant permissions if requested. Only a positive reply from the paired phone with an active Mac session allows the workout to start. No automatic workout starts or restarts.
3. The live builder requests local Watch heart rate. Each update uses the most recent quantity and its measurement interval start. [Watch Connectivity](https://developer.apple.com/documentation/watchconnectivity/wcsession) carries interactive messages to iPhone. There is no offline queue on the Watch, no interpolation and no fixed sampling cadence. Updates may coalesce or never arrive. The relay rejects other session IDs, pre-start and future times, readings over 15 seconds old, duplicate UTC milliseconds and older out-of-order readings. Age is checked when the phone accepts a reading. After a short Wi-Fi outage the Mac can receive it later, with its original time. The five-second checks carry no heart rate. Late synced readings remain eligible for desk review.
4. Tap **Stop & discard** on Watch for immediate local stop. **Stop sharing** or backgrounding iPhone closes the relay. Mac disconnect can take up to the heartbeat timeout plus a timer tick to detect. The Watch stops on a rejected check, delivery failure, or 15 seconds without replies checked every five seconds. Watch stop requests phone disconnect and the phone also checks for missing Watch contact. The relay window is 15 minutes from Mac authentication. Check the workout indicator on Watch after interruptions and end any remaining session there.

### Mac integration

`watch_relay.py` uses Python (3.11+ recommended) and `cryptography>=42`. Use the same module in the Mac app. Create a fresh `Receiver()` on opt-in, show the private string from `start()` locally, then call `poll()` for a list of (UTC epoch seconds, BPM) pairs. Check `status` for waiting, connected, disconnected or closed. Call `close()` when stopping, hiding or closing to drop queued samples and shut down. The default selects the first private IPv4 address on en0, en1 or en2. An explicit private address can be supplied to the constructor.

Each listener creates a new self-signed P-256 identity in a private temporary directory, removes the files before listening, and accepts one authenticated session. The pairing string contains its address, port, SHA-256 leaf certificate pin and random 128-bit bearer token. The app verifies the pin before sending the token over TLS 1.2 or later. After the receiver replies OK, each sample is a newline-delimited JSON object with the two CSV fields. Heartbeats carry no readings. No plaintext fallback or persistent sample logs. Anyone with the link can impersonate a sender until it expires or is consumed, so stop immediately if the link is exposed.

## Synthetic checks

Run from this directory on macOS. The project preflight and its mutation suite use only the Python standard library and run offline without Xcode or `cryptography`. The relay integration test uses loopback only. No Health access is involved.

```sh
python3 preflight.py --mode project
python3 -m unittest -v Tests/test_preflight.py
d=$(mktemp -d)
python3 -m venv "$d/venv"
"$d/venv/bin/python" -m pip install 'cryptography>=42'
swiftc Reference.swift Pairing.swift WorkoutWire.swift Tests/main.swift -o "$d/tests"
"$d/tests"
"$d/venv/bin/python" dryrun.py --watch-ref 1b9a41d --mac-ref 77ecb4a --guide   # exit 0 = pass, 1 = contract defect, 2 = prerequisite missing
"$d/venv/bin/python" dryrun.py --watch-ref 2475354 --mac-ref 77ecb4a           # distinct original-baseline comparison (fails desk stop/timeout guard)
"$d/venv/bin/python" -m unittest -v Tests/test_dryrun.py
"$d/venv/bin/python" -m unittest discover -s Tests
PYTHONPATH=. "$d/venv/bin/python" Tests/interop.py "$d/tests"
"$d/venv/bin/python" Tests/lifecycle.py
```

If Mac v2's private runtime (`.private/package/bin/python`) already has `cryptography>=42`, you can run `dryrun.py` directly in one command with that interpreter instead of creating a temporary venv. `dryrun.py` extracts the exact Mac v2 (`--mac-ref 77ecb4a`) Python modules and, when `--watch-ref` is passed, the exact WatchReference Swift/receiver sources from local Git objects into an isolated temporary directory, records 40-char commit SHAs and file SHA-256 provenance, runs unmodified WatchReference Swift encoding, desk-cancellation, and loopback TLS checks, never enumerates cameras or modifies repo files, and exits `2` with an actionable diagnostic if `cryptography>=42`, `swiftc`, or a requested Git ref is unavailable. Its results and limits are in the [pairing rehearsal record](#first-installation-pairing-rehearsal-record).

Checks cover source and interval filtering, gaps, duplicates, byte-for-byte CSV, pairing validation, wrong certificate and token, malformed input, encrypted sample delivery and disconnect. The loopback test uses the actual Watch message encoder and iPhone session filter with synthetic times, then sends the accepted sample through pinned TLS to Python. It substitutes memory for the Watch Connectivity radio link. The synthetic tests also check stale samples, session mismatch, timeout and post-stop rejection. `lifecycle.py` takes about 40 seconds and covers repeats, delays, reordering, stops, outages and a second pairing. Its results and limits are in the [stress record](#lifecycle-stress-record).

Full iOS and watchOS compilation, signing, permission sheets, HealthKit source filtering, real measurement timing, wrist-down operation, pairing, disconnect behavior and Share sheet delivery need separate verification. On a trusted device pair check that desk mode creates no workout, authorization denial sends no readings, an explicit walk sends original timestamps only, and stopping each endpoint ends sharing. Confirm no workout record was saved by this app.

## Lifecycle stress record

Subject: commit 6f8d2db, synthetic events only. The next six points were committed in 7178ffc before any run and are unchanged.

- **Claim and gap.** One Mac pairing should carry readings from one Watch walk, once each, in time order and at most 15 seconds old when the phone accepts them. Nothing should leave the phone after a stop. The evidence so far is one scripted ordering of `WorkoutGate` and one loopback sample. `Relay.swift` and `PhoneBridge.swift` have never run in a test, and nothing pairs twice or stops with data in flight.
- **Closest alternative.** Apple's [workout session mirroring](https://developer.apple.com/documentation/healthkit/hkworkoutsession/startmirroringtocompaniondevice(completion:)) (iOS 17, watchOS 10) ties messages to a session the system owns, stops when the workout ends and invalidates the phone's copy on disconnect. Its header documentation states no rule for age, order or repeats, launches the phone app in the background and has no notion of the Mac session. A phone-side gate would still be needed there. Apple's sample project and behavior on devices were not examined.
- **Value.** The Mac app pairs readings with camera windows by timestamp and can use the pairs for calibration, so a foreign or withdrawn reading would look valid. A clean result supports a device test. A failure has to be fixed first.
- **Decisive test.** Random schedules drive the real gate in virtual time with duplicates, delays to 40 seconds, reordering, loss, radio outages to 30 seconds, quick stops and restarts, new pairings and Watch clock offsets to 5 seconds either way. Checks use the known origin of every message, never the gate's own state. The real phone path then runs over pinned TLS to the real Python receiver with a stalled link, stops and a switch to a second receiver.
- **Rules.** Any forwarded reading that is foreign, over age, future, repeated, out of order, or sent after a stop the phone has received is a defect. Fix it only in code that runs here and repeat the same seeds. The result is unresolved unless undisturbed schedules deliver every reading and deliberately broken gates are caught. Rates describe these schedules, not real use.
- **Predictions from reading the source.** No reading crosses sessions. Two failures: a Watch stop that overtakes its start leaves the phone bound to a finished walk, and readings held by a stalled Mac link still leave the phone after a stop.

**Outcome: no reading crossed a walk or a pairing. Both predicted failures were real and are fixed.**

| Same cases and seeds | 6f8d2db | Now |
|---|---|---|
| Stop on phone or Watch while the Mac link is stalled | 20 of 20 held readings still reached the Mac | 0 of 20 |
| Stop overtakes start, phone path | finished walk accepted, next walk refused | finished walk refused, next walk accepted |
| Stop overtakes start, 3,000 disordered schedules | 251 finished walks accepted, 161 starts refused | 0 and 0 |
| Watch that ignores replies, 3,000 schedules | 11 readings forwarded after a received stop | 0 |
| Packets in documented order, 3,000 schedules | no defect | no defect |

To repeat the 6f8d2db column, run `mkdir "$d/old" && git archive 6f8d2db | tar -x -C "$d/old"` from this directory, then add `--source "$d/old"` to the `lifecycle.py` command.

- **Fixes.** `Relay.stop` now uses [`forceCancel`](https://developer.apple.com/documentation/network/nwconnection/forcecancel()), which drops unsent data where `cancel` went on sending it. `WorkoutGate` remembers a stop that arrives before its start.
- **Can the test fail?** Undisturbed schedules delivered 68,336 of 68,336 readings, and all 11 deliberately broken gates were caught. One extra run of 112,000 new schedules forwarded 270,378 readings with no defect. The harness was corrected after its first runs: the stalled link now proves that readings are stuck before the stop, model readings no longer share a millisecond, the Watch that ignores replies also sends readings from before the start, and the clock case below counts as a limit.
- **Likelihood.** The stalled stop takes only a Wi-Fi drop. An overtaken stop would break [Apple's documented message order](https://developer.apple.com/documentation/watchconnectivity/wcsession/sendmessagedata(_:replyhandler:errorhandler:)), and 2,000 of 2,000 packets kept their order inside the phone code.

**Limits**

- **Not built for a device.** `Relay.swift`, `PhoneBridge.swift`, `WorkoutWire.swift` and `Pairing.swift` ran as a Mac Catalyst program. A temporary copy of `Pairing.swift` also accepts loopback. `HealthReader.swift` compiled but was never called, and `WatchReference.swift` was only type-checked against the Catalyst SDK. No iOS or watchOS build was made. `Watch/IndoorWalk.swift` was only parsed, so the Watch in these tests is a model written from its source.
- **Stand-ins.** Packets went straight to the Watch Connectivity delegate method, and a stalled loopback connection stood in for lost Wi-Fi. Desk mode shares the fixed stop but needs Health and was not run.
- **Late but not stale.** After a 16-second outage the Mac received readings up to 16 seconds old, with their original times.
- **Around a stop.** If the Watch's stop message is lost, readings already on the way are accepted until they are 15 seconds old. A reading queued directly before a stop may not arrive, as before the fix.
- **Clocks apart.** With Watch clocks up to 5 seconds off, a finished walk was still accepted 149 times in 56,000 schedules. Its stop had overtaken its start and arrived outside the current pairing. No reading followed.

**Next decision: how early may a start or check be?** The gate refuses one stamped later than the phone's clock, and the Watch then ends the walk. With modelled message delays of 20 to 300 ms and walks under a minute, every walk finished with the Watch clock 20 ms ahead, 54% at 50 ms and 21% at 100 ms. Longer walks would fare worse. Build with Xcode and measure clock offset and message delay on one device pair before choosing a tolerance. Readings can keep the strict rule. This record supports the relay rules only. It claims no novelty, accuracy or device behavior.

## Build preflight record

Subject: commit `68f110b` and the current Xcode project files, checked offline against Apple primary documentation with no account changes or device interaction.

- **Claim and gap.** `WatchReference.xcodeproj` is meant to build an iOS 17+ companion app (`WatchReference`) embedding a single-target watchOS 10+ app (`IndoorWalk`) with minimal HealthKit entitlements, clean source separation, and documented `xcodebuild` simulator compilation. Prior commits never compiled against iOS or watchOS SDKs, never checked whether the documented `xcodebuild -scheme WatchReference` command works on a clean checkout, and never checked host SDK or HealthKit team prerequisites systematically.
- **Closest alternative.** Running `xcodebuild` directly inside full Xcode 16+ with iOS and watchOS platforms installed (the authoritative check this preflight does not replace), or generating the project from a declarative spec such as XcodeGen. A generator adds a third-party dependency and still does not inspect a MacBook's installed SDKs or catch hand-edited plist, entitlement, or signing-prerequisite drift when full Xcode is absent.
- **Value.** Separates repo-side project defects that can be fixed and regression-tested offline now from host-side Xcode/SDK or Apple Developer Program signing prerequisites that block first launch on this MacBook.
- **Decisive test.** Audit target membership, single-target watchOS metadata ([watchOS apps](https://developer.apple.com/documentation/watchos-apps), [`WKCompanionAppBundleIdentifier`](https://developer.apple.com/documentation/bundleresources/information-property-list/wkcompanionappbundleidentifier), [`WKBackgroundModes`](https://developer.apple.com/documentation/bundleresources/information-property-list/wkbackgroundmodes)), HealthKit setup and entitlements ([Setting up HealthKit](https://developer.apple.com/documentation/healthkit/setting-up-healthkit), [`com.apple.developer.healthkit`](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.healthkit)), Local Network privacy ([TN3179](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy)), capability signing tiers ([Supported capabilities (iOS)](https://developer.apple.com/help/account/reference/supported-capabilities-ios/)), and [Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device). Encode all invariants in read-only offline `preflight.py`, verify it flags commit `68f110b`'s defects and passes after fixes without modifying any file, and run 28 single-fault project mutations, 1 Swift syntax mutation, and 7 synthetic MacBook SDK scenarios in `Tests/test_preflight.py`.

**Outcome: 3 repo/doc gaps found and fixed; host MacBook is blocked on missing full Xcode 16+ and iOS/watchOS SDKs.**

| Check | 68f110b | Now |
|---|---|---|
| Shared schemes for documented `xcodebuild -scheme` CLI | Missing (`WatchReference.xcscheme`, `IndoorWalk.xcscheme` absent; `xcuserdata/` gitignored) | Both shared schemes committed and validated against target IDs |
| Target entitlements isolation | Both iOS and watchOS pointed to `WatchReference.entitlements` | Separate `WatchReference.entitlements` and `Watch/IndoorWalk.entitlements` (`com.apple.developer.healthkit = true` only) |
| Target membership, `Embed Watch Content`, `Watch/Info.plist`, usage strings | Clean (7 iOS sources, 2 watchOS sources, `dstSubfolderSpec = 16`, `$(CONTENTS_FOLDER_PATH)/Watch`, `RemoveHeadersOnCopy` only, `WKApplication = true`, `SKIP_INSTALL = YES`, `workout-processing`) | Retained and locked by `preflight.py` |
| Signing prerequisites & first launch | Team tier and dual-device Developer Mode undocumented | Documented: paid Apple Developer Program team required for HealthKit on device (Personal Teams cannot provision `com.apple.developer.healthkit`), project-level `PHONE_BUNDLE_ID`, dual-device Developer Mode, Desk-first launch order |
| MacBook SDKs observed on this host (macOS 27.3, Swift 6.4.4) | Untested | Blocked (`exit 2`): active developer dir is `/Library/Developer/CommandLineTools`, no `Xcode*.app` in `/Applications`, no `xcodebuild`/`simctl`, only `MacOSX` SDKs installed |

To repeat the `68f110b` check, run `d=$(mktemp -d) && git archive 68f110b watch_reference | tar -x -C "$d" && python3 preflight.py --root "$d/watch_reference" --mode project; rm -rf "$d"` from this directory.

- **Can the test fail?** `Tests/test_preflight.py` passed 10 of 10 test methods: unmodified project passed with SHA-256 read-only invariance, all 28 single-fault project mutations and 1 Swift syntax mutation failed with the expected diagnostic, all 7 synthetic MacBook SDK scenarios (CLT-only, CLT with Xcode bundle present, Xcode 15.4, Xcode 16.2 missing watchOS, Xcode 16.2 missing runtimes, Xcode 16.2 ready, exit-code precedence) matched expected status, and `68f110b` failed with all 3 pre-fix findings (`exit 1`).
- **Observed CLT compiler limit.** All 8 Swift files pass `swiftc -parse -swift-version 5`. Six non-view iOS files (`Reference.swift`, `HealthReader.swift`, `Relay.swift`, `Pairing.swift`, `WorkoutWire.swift`, `PhoneBridge.swift`) typecheck against the Mac Catalyst SDK, whereas `WatchReference.swift` fails Mac Catalyst typecheck in Command Line Tools because the `SwiftUIMacros` plugin is absent from CLT.

**Limits**

- **Not compiled for iOS or watchOS.** Offline `plutil` and `swiftc -parse` checks cannot prove Swift typechecking, SwiftUI macro expansion, HealthKit/WatchConnectivity API availability, linking, or `Embed Watch Content` packaging/signing under real `xcodebuild`.
- **Hand-authored shared schemes.** `WatchReference.xcscheme` and `IndoorWalk.xcscheme` match Xcode's XML schema and target `BlueprintIdentifier`s, but have not been opened in Xcode 16 or checked with `xcodebuild -list`; `-target` commands remain documented fallbacks.
- **Doc-verified signing only.** No Apple ID, Keychain, provisioning profile, or physical iPhone/Watch was touched. Account policy details and Xcode UI labels must be confirmed on the actual developer account.
- **Device behavior unchanged.** Real HealthKit permission prompts, Watch Connectivity reachability, `HKWorkoutSession` discard side effects, and the clock-offset tolerance from the lifecycle stress record still require a real device pair.

**Next decision: install full Xcode 16+ with iOS and watchOS platforms on the MacBook and run the unsigned simulator build first.** Re-run `python3 preflight.py` until exit code `0`, then run both unsigned simulator `xcodebuild` commands (`CODE_SIGNING_ALLOWED=NO`). Only after both targets compile cleanly on iOS and watchOS simulators decide whether to configure a paid Apple Developer Program team and unique `PHONE_BUNDLE_ID` for a physical iPhone + Apple Watch test.

## First-installation pairing rehearsal record

Subject: `WatchReference` (`watch_reference/` at commit `2475354`+) rehearsed offline against exact Mac v2 (`origin/qxlsz/pulse-mac` commit `77ecb4a7085a`: `mac_app/watch_relay.py`, `mac_app/session.py`, `mac_app/app.py`, `mac_app/charts.py`) in an isolated temporary directory over `127.0.0.1` loopback only, using synthetic fixtures with no production changes, cameras, live connections, real keys, or mobile builds.

- **Claim and gap.** First installation pairs two separate implementations: `WatchReference` Swift on iPhone/Watch and Mac v2 (`77ecb4a`) Python/Qt on macOS. Prior checks (`interop.py`, `lifecycle.py`, `mac_app/test_app.py`) tested each side separately or sent one happy-path sample to `watch_reference/watch_relay.py`, without running `77ecb4a`'s `Session` matching tolerances, `Dashboard.tick()` freshness/stale display, frozen-camera window invalidation, Swift `Preview.csv` fallback import, and first-installation pairing config mistakes together across both real codebases.
- **Closest alternative.** Running the full Mac v2 GUI app (`Pulse.app`) with an Xcode-signed iPhone + Apple Watch pair on real Wi-Fi (the authoritative device check this rehearsal does not replace), or adding Python-mocked Watch tuples to `mac_app/test_app.py`. Mocking Watch tuples in Python never executes real Swift `Pairing.swift` URI/TLS pinning, `Reference.swift` source/CSV encoding, or `Relay.swift`/`WorkoutWire.swift` `NWConnection` state transitions, while real device installation on this MacBook remains blocked on missing full Xcode 16+ and iOS/watchOS SDKs (see [Build preflight record](#build-preflight-record)).
- **Value.** Verifies cross-repo contract parity (`77ecb4a` × `WatchReference`) in one repeatable offline command before Xcode installation and paid Apple Developer Program signing, and maps each first-installation failure mode to exact Mac/iPhone symptoms and corrective actions.
- **Decisive test.** `dryrun.py` extracts `mac_app/{__init__,watch_relay,session,app,charts}.py` verbatim from `git show 77ecb4a:...` into a private temporary directory (hard-blocking `native.py` so cameras can never be discovered, and running `app.py`/`charts.py` under a headless Qt stub), compiles unmodified `Reference.swift`, `Pairing.swift`, and `WorkoutWire.swift` plus a Mac Catalyst loopback harness of `Relay.swift` and `PhoneBridge.swift`, and executes 12 loopback scenarios covering parity, pairing mistakes, stale display, provisional comparison, CSV fallback, and clean teardown.

**Outcome: 12/12 pairing contract scenarios passed with 0 contract defects; 2 first-installation UX limits documented without modifying production code.**

| Scenario (12 total) | Real code exercised | Observed contract behavior |
|---|---|---|
| `mac_v2_receiver_parity` | `77ecb4a:mac_app/watch_relay.py` vs `watch_reference/watch_relay.py` | Byte-for-byte SHA-256 match (`2466762cf212`); `0.0.0.0`, `8.8.8.8`, `169.254.1.1` rejected; `127.0.0.1` emits valid lowercase `watchref://` URI |
| `pairing_uri_validation` | Unmodified `Pairing.swift` + `Relay.swift` | 4/4 RFC1918 (+ whitespace-trimmed) URIs accepted; 15/15 invalid URIs (including loopback `127.0.0.1` in production `Pairing`, public/link-local IP, hostname, port 0/65536, uppercase/truncated pin or token, query/scheme mistakes) rejected with `"Paste a fresh pairing link from a Mac on a private IPv4 network."` |
| `wrong_tls_pin` | `Relay.swift` + `Pairing.connection` -> `77ecb4a:Receiver` | TLS leaf SHA-256 pin mismatch fails before token transmission (`"Connection failed. Pair again."`); receiver stays `"waiting"` with 0 queued samples and still accepts a subsequent valid client |
| `wrong_bearer_token` | `Relay.swift` -> `77ecb4a:Receiver` | Pin passes, `hmac.compare_digest` rejects bad token without `OK\n`; iPhone stops with `"Disconnected. Pair again."`, receiver stays `"waiting"` |
| `plaintext_and_reused_link` | `Pairing.connection` + `Relay.swift` -> `77ecb4a:Receiver` | Plaintext probe ignored; first valid pair closes single-use listener; second client fails with `ECONNREFUSED` (POSIX 61); real `Relay.swift` stays `"Connecting securely…"` until its 20 s `tick()` timeout |
| `malformed_frame_and_invalid_bpm` | `Reference.swift` + `77ecb4a:Receiver` | Swift filters 9/9 manual, non-Watch, non-Apple, `0`, `301`, `NaN`, `Inf` readings; 4/4 corrupt JSON/BPM frames sent directly over TLS drop receiver to `"disconnected"` with 0 queued samples |
| `future_clock_skew` | `Reference.swift` -> `77ecb4a:Receiver` -> `Dashboard.tick` | `+5 s` Watch reading skipped (`"Future Watch sample skipped. Check device clocks."`); `watch_stamp` stays `None` (`"Connected · Waiting for measurement"`), 0 pairs |
| `first_provisional_comparison_workout` | `WorkoutMessage` -> `PhoneBridge` -> `WorkoutGate` -> `Relay` -> `77ecb4a:Receiver` -> `Dashboard` + `Session` | `Waiting` -> `Connected · Waiting` -> `Connected · Latest sample`; `74.0` camera vs `72.5` Watch yields `n=1`, `MAE=1.5`, `Bias=+1.5` (`Cam − Watch = +1.5`, `History … · Relay`); `PING`/`PONG` ok; duplicate ms skipped; second sample in same window returns `"Window already paired"` |
| `timing_and_abstention_boundaries` | `Reference.swift` -> `77ecb4a:Receiver` -> `Dashboard` + `Session` | Frozen camera frame clears live preview/BPM and appends no window; `lag > 1.6 s` and exact `stamp == w.end` hit `"Outside timing tolerance"`; abstained window records `"Camera abstained"` (1 overlap, 0 pairs); post-window sample expires to `"No matching camera window"` |
| `stale_freshness_and_historical_match` | `Reference.swift` -> `77ecb4a:Receiver` -> `Dashboard.watch_status` | Delayed `45 s` Desk reading displays `"Connected · Stale · 45 s ago"` and `"Historical pair"` (`Cam − Watch = +3.0`); unmatched `30 s` reading shows `"Delayed sample skipped"`; fresh `2 s` sample transitions from `"Connected · Latest sample"` to `"Connected · Stale"` when aged `+16 s` |
| `csv_fallback_and_private_export` | `Reference.swift` (`Preview.csv`) -> `77ecb4a:Session.load` & `export` | Swift UTC CSV loads directly in `77ecb4a:Session.load` (`2 matched, 1 skipped`, preferring closest-to-window-end reading `73.0` over `72.5`); `Session.export` writes `0o600` file with exact 7-column schema |
| `clean_teardown_and_history_retention` | `WorkoutMessage(.end)` -> `Relay` -> `77ecb4a:Receiver` -> `Dashboard` | Watch end stops `Relay` (`"Watch workout ended."`), transitions receiver to `"disconnected"`, unlinks Mac (`"Disconnected"`) while preserving matched history until `Reset` clears session to `"Offline"` |

Two empirically noted first-installation UX limits (documented in `dryrun.py --guide`; no production changes made):
1. **20-second wait on reused/expired/wrong-port links:** When the Mac listener is already closed (`ECONNREFUSED`, POSIX 61), `NWConnection` enters `.waiting(.posix(.ECONNREFUSED))` rather than `.failed`, so `Relay.swift` stays on `"Connecting securely…"` until the 20 s `tick()` timeout.
2. **Mac interface detection (`en0`–`en2`):** `77ecb4a:mac_app/watch_relay.py:_address()` inspects only `en0`, `en1`, and `en2` for private IPv4, so Macs connected only via a USB-C Ethernet adapter (`en3+`) report `"No private LAN available. Use manual entry or CSV."`

- **Can the test fail?** `Tests/test_dryrun.py` passed 5 of 5 test methods (in an offline local-cache venv with `cryptography 51.0.1`, Python 3.13.18, Apple Swift 6.4.4):
  - Baseline passed 12/12 with byte-for-byte SHA-256 read-only tree invariance across `watch_reference/`.
  - All 5 single-fault Swift contract mutations (`Pairing.swift` public-IP leak, `Pairing.swift` TLS pin bypass, `WorkoutWire.swift` JSON key mismatch, `Reference.swift` Watch product filter removal, `Reference.swift` CSV header drift) failed with `exit 1` on their exact target scenario.
  - All 6 single-fault Mac v2 Python contract mutations (`watch_relay.py` parity drift, `watch_relay.py` bearer auth bypass, `app.py` future-clock guard removal, `app.py` stale freshness label removal, `app.py` frozen-camera invalidation removal, `session.py` `MAX_LAG` widening to `10.0`) failed with `exit 1` on their exact target scenario.
  - Both host prerequisite checks (`cryptography>=42` absent and invalid `--mac-ref`) exited `2` with actionable recovery instructions.

**Limits**

- **Loopback and Mac Catalyst stand-ins.** All connections used `127.0.0.1`. `contract_swift` compiled unmodified `Pairing.swift` (confirming `127.0.0.1` is rejected in production), whereas `relay_swift` compiled a temporary loopback-enabled copy of `Pairing.swift` against the Mac Catalyst SDK. No iOS/watchOS binary, real private Wi-Fi LAN, macOS Firewall prompt, iOS Local Network privacy sheet, or Watch Connectivity radio link was exercised.
- **Headless Qt stub for Mac v2 UI logic.** `77ecb4a:mac_app/app.py` and `charts.py` executed their exact Python pairing, freshness, and invalidation methods under an in-memory `PySide6` stub without creating Cocoa/Qt windows, painting pixels, or running the MLX/GGUF camera decoder (`native.py` was hard-blocked).
- **Synthetic fixtures only.** Camera windows, frozen-frame statuses, HealthKit `Reading` values, and Watch `WorkoutMessage` timestamps were synthetic. Real HealthKit permission sheets, delayed Watch-to-iPhone Health sync latency, real NTP clock drift, and real camera/Watch BPM accuracy remain untested.
- **Host `cryptography` dependency.** Executing the unmodified `77ecb4a:mac_app/watch_relay.py` requires `cryptography>=42` in the active Python environment; `dryrun.py` exits `2` rather than mocking TLS when absent.

**Next decision: keep the pairing contract unchanged and proceed to full Xcode 16+ installation and unsigned simulator compilation.** After the first real device-pair smoke test on private Wi-Fi, decide whether to (1) treat `.waiting(.posix(.ECONNREFUSED))` as an immediate connection failure in `Relay.swift` to remove the 20 s hang on reused/expired links, and (2) choose a Watch-start clock-skew tolerance based on real device measurements (see [Lifecycle stress record](#lifecycle-stress-record)).

### Replacement WatchReference (`1b9a41d`) × Mac v2 (`77ecb4a`) verification & desk cancellation

The baseline comparison above remains pinned to original WatchReference `24753540ef87`. This follow-up rehearses the exact replacement WatchReference (`1b9a41df452c`, which includes commit `c39ae1c`'s desk-mode stop and timeout guards plus `1b9a41d`'s `preflight.py` synthetic HealthKit stub exclusion) against the exact same Mac v2 (`77ecb4a7085a`), both extracted directly from local Git objects into isolated temporary directories with zero production edits to this branch.

- **Verified version provenance.**
  - Replacement WatchReference: `1b9a41df452cf6afe6d06e24ff367b4aaf248fb5` (`Relay.swift` SHA-256 `bf55b5935158…`).
  - Original WatchReference: `24753540ef877f14f007010a9c288c4ef1b87832` (`Relay.swift` SHA-256 `13d8de5dc0f8…`).
  - Mac v2: `77ecb4a7085a0cc1878ced4c37cd178f12611803` (`mac_app/watch_relay.py` SHA-256 `2466762cf212…`, byte-identical to `watch_reference/watch_relay.py` on both `2475354` and `1b9a41d`; `session.py` `96b15f5a3083…`, `app.py` `6ab139d63f4f…`, `charts.py` `9a65f8d84aa3…`).
  - All other 6 WatchReference runtime files (`Reference.swift`, `HealthReader.swift`, `WorkoutWire.swift`, `PhoneBridge.swift`, `Pairing.swift`, `watch_relay.py`) are byte-identical between `2475354` and `1b9a41d`.
- **Distinct comparison (`2475354` vs `1b9a41d` against `77ecb4a`).** `dryrun.py` adds scenario 13 (`desk_cancellation_stop_and_timeout`), compiling the extracted WatchReference Swift files against an isolated in-temp synthetic `HealthKit` module over loopback pinned TLS + asymmetric `PONG`-loss proxy (`drop_to_phone=True`) into `77ecb4a:Receiver` and `77ecb4a:Dashboard`:

| Scenario / desk-cancellation check | Original `2475354` × `77ecb4a` | Replacement `1b9a41d` × `77ecb4a` |
|---|---|---|
| Core 12 pairing, stale-display, provisional comparison, CSV & teardown checks | 12/12 PASS | 12/12 PASS |
| Desk rapid `start -> stop` before auth Task executes | **FAIL:** `requestAuthorization` called `1` time after stop | **PASS:** `0` calls after stop |
| Desk rapid `stop` immediately on `OK\n` before query Task executes | **FAIL:** `1` HealthKit anchored query started after stop | **PASS:** `0` queries started after stop |
| Desk provisional comparison (`74.0` cam vs `72.5` Watch) + post-stop batch drop | **FAIL:** leaked query from prior stop ended the new session (`"Health stream ended."`, missing `connection === client` guard) | **PASS:** `(n=1, MAE=1.5, Bias=+1.5)`, `0` readings leaked after stop |
| Desk batch arriving past 20 s asymmetric `PONG` timeout (before `tick()`) | **FAIL:** `1` reading leaked to Mac (`sent=1`), Relay stayed `active=True` (`"Connected"`) | **PASS:** `0` readings leaked (`sent=0`), Relay stopped (`active=False`, `"Connection timed out. Pair again."`) |
| **Overall rehearsal exit code** | **`1` (12/13 passed, 1 failed)** | **`0` (13/13 passed, 0 failed)** |

- **Can the replacement test fail?** `Tests/test_dryrun.py` passed 7 of 7 test methods offline against local Git objects (`cryptography 51.0.1`, Python 3.13.18, Apple Swift 6.4.4):
  - Replacement `1b9a41d` × `77ecb4a` passed 13/13 with SHA-256 read-only invariance on `watch_reference/` and verified commit/file provenance.
  - Original `2475354` × `77ecb4a` stayed distinct: passed 12/12 core checks and failed scenario 13 on all pre-fix desk stop/timeout leaks.
  - All 8 single-fault Swift mutations on `1b9a41d` (the 5 core pairing/encoding/CSV mutations plus removing each of `1b9a41d`'s 3 `Relay.swift` desk cancellation guards: pre-auth `!Task.isCancelled`, pre-query `!Task.isCancelled, connection === client`, and in-loop `now.timeIntervalSince(lastResponse) < 20`) failed with `exit 1` on their exact target scenario.
  - All 6 single-fault Mac v2 (`77ecb4a`) mutations failed with `exit 1` against `1b9a41d`.
  - All 3 host prerequisite checks (missing `cryptography>=42`, invalid `--mac-ref`, invalid `--watch-ref`) exited `2` with actionable diagnostics.
- **Additional limit for desk cancellation.** Scenario 13 substitutes an in-temp synthetic `HealthKit` Swift module and loopback asymmetric proxy for real iOS HealthKit `HKAnchoredObjectQueryDescriptor` callbacks and real Wi-Fi packet loss; real HealthKit authorization UI and background scheduling still require a physical iPhone + Apple Watch test.
- **Updated next decision:** Use WatchReference **`1b9a41d` or later** (not `2475354`) as the installation candidate for the MacBook Xcode 16+ unsigned simulator compile and first device-pair smoke test, keeping `77ecb4a` unchanged on the Mac side; after the first device test, decide whether to make `Relay.swift` fail fast on `.waiting(.posix(.ECONNREFUSED))` for stale/reused links and whether to tune Watch-start clock-skew tolerance.

### User-facing recovery for stale links

Each Mac v2 pairing link (`watchref://<private-ipv4>:<port>/<64-hex-pin>/<32-hex-token>`) is **ephemeral, single-use, and expires after 120 seconds**. A link becomes stale as soon as it is used once, expires, or the Mac restarts **Link iPhone** with a new TLS certificate.

| What you see on iPhone or Mac | What happened | Recovery steps |
|---|---|---|
| iPhone immediately shows **`Connection failed. Pair again.`** | **Stale certificate pin.** You pasted an older link from a previous Mac **Link iPhone** session (new ephemeral cert/pin was generated), or the link points to a different host. Your bearer token was **not** sent. | 1. On Mac, click **End link** (if active) and click **Link iPhone** again to open a fresh single-use listener.<br>2. Copy the new complete link via Universal Clipboard.<br>3. Paste into Watch Reference within 2 minutes and tap **Pair and share for 15 minutes**.<br>4. Overwrite the clipboard immediately afterward. |
| iPhone stays on **`Connecting securely…`** for ~20 s, then shows **`Connection timed out. Pair again.`** | **Expired (>120 s), already-used single-use link, closed Mac listener, or blocked port.** `Relay.swift` waits on `NWConnection` `.waiting(ECONNREFUSED)` until its 20 s heartbeat timeout. | 1. Tap **Stop sharing** on iPhone immediately (no need to wait 20 s once you know the link is old).<br>2. On Mac, verify the session is running and click **Link iPhone** to generate a brand-new link (never reuse an earlier link after disconnecting).<br>3. If a brand-new link still times out after 20 s, confirm both devices share the same private Wi-Fi (no guest/client isolation), allow macOS Firewall for Pulse, and enable **Settings > Privacy & Security > Local Network** for Watch Reference on iPhone. |
| iPhone immediately shows **`Paste a fresh pairing link from a Mac on a private IPv4 network.`** or **`Disconnected. Pair again.`** | **Mangled/truncated link or corrupted token** (for example, partial copy-paste, uppercase hex, trailing slash, or non-private IP). | Re-copy the entire link from the open Mac dialog without manual edits, paste fresh, and clear the clipboard after pairing. |
| Mac shows **`No private LAN available. Use manual entry or CSV.`** | Mac has no RFC1918 IPv4 on `en0`, `en1`, or `en2` (for example Wi-Fi is off and Ethernet is on `en3+`). | Connect Mac and iPhone to the same private Wi-Fi (`10/8`, `172.16–31/12`, or `192.168/16`), or record without live relay and use Watch Reference **Share CSV** -> Mac **Import CSV** after Stop. |
| Mac Watch line shows **`Connected · Stale · N s ago`** (and note says **`Historical pair`** or **`Delayed sample skipped`**) | **Not a stale pairing link.** The TLS link is still connected, and the Watch sample itself is `>15 s` old (normal for sparse Desk Health sync). | Do **not** re-pair unless the link disconnects. Keep iPhone unlocked for Desk sync, use **Import CSV** after Stop for delayed readings, or switch to **Watch workout** mode only during an actual indoor walk. |
