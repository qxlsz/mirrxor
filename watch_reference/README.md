# Watch Reference

A foreground iPhone companion for pulse-mac with two separate sources. **Desk · Health sync** is the default. It reads Watch heart rate synced to the phone with read-only permission. It starts no workout and needs no Watch app running. Readings can be minutes apart and arrive late. **Watch workout** is optional for genuine indoor walks. Both use the same paired Mac connection, without a cloud backend or app-owned measurement logs.

## Build and sign

1. Open `WatchReference.xcodeproj` in Xcode 16 or later with both iOS and watchOS platforms installed. Use iOS 17+ and watchOS 10+.
2. In project Build Settings, set the user-defined `PHONE_BUNDLE_ID` for both configurations to a unique ID. The embedded IndoorWalk app adds `.watchkitapp` and uses the same base ID for its companion reference. In Signing & Capabilities select the same HealthKit-enabled team for both targets. Keep automatic signing, HealthKit on both, and Workout processing background mode only on IndoorWalk.
3. Run WatchReference on the iPhone. For workouts, install the embedded IndoorWalk app on its paired Watch or run that target on the Watch from Xcode. Allow Local Network on the phone for pairing. Desk reads request heart rate on the phone. Only the explicit Watch action requests workout authorization and heart rate on Watch.

For an unsigned compile from this directory with full Xcode:

```sh
xcodebuild -project WatchReference.xcodeproj -scheme WatchReference \
  -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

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

Run from this directory on macOS. The integration test uses loopback only. No Health access is involved.

```sh
d=$(mktemp -d)
python3 -m venv "$d/venv"
"$d/venv/bin/python" -m pip install 'cryptography>=42'
swiftc Reference.swift Pairing.swift WorkoutWire.swift Tests/main.swift -o "$d/tests"
"$d/tests"
"$d/venv/bin/python" -m unittest discover -s Tests
PYTHONPATH=. "$d/venv/bin/python" Tests/interop.py "$d/tests"
"$d/venv/bin/python" Tests/lifecycle.py
"$d/venv/bin/python" Tests/desk.py
```

Checks cover source and interval filtering, gaps, duplicates, byte-for-byte CSV, pairing validation, wrong certificate and token, malformed input, encrypted sample delivery and disconnect. The loopback test uses the actual Watch message encoder and iPhone session filter with synthetic times, then sends the accepted sample through pinned TLS to Python. It substitutes memory for the Watch Connectivity radio link. The synthetic tests also check stale samples, session mismatch, timeout and post-stop rejection. `lifecycle.py` takes about 40 seconds and covers repeats, delays, reordering, stops, outages and a second pairing. Its results and limits are in the [lifecycle stress record](#lifecycle-stress-record). `desk.py` takes about 35 seconds and stresses desk mode against a synthetic `HealthKit` Swift module over loopback pinned TLS, covering delayed authorization and query callbacks, queued arrivals after consent withdrawal, rapid stop and restart, idle and disconnected receivers, cross-mode isolation and seeded broken relays. Its results and limits are in the [desk mode stress record](#desk-mode-stress-record).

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

## Desk mode stress record

Subject: commit 68f110b, synthetic HealthKit callbacks and loopback TLS only. The next six points were committed in 5321276 before any run and are unchanged.

- **Claim and gap.** In default **Desk · Health sync** mode, one Mac pairing should forward only qualifying Watch heart-rate readings whose original `startDate` falls in `[sessionStart, now]` while `now < deadline` and the Mac heartbeat is alive (`< 20` s since last reply). Stopping, backgrounding, Mac disconnect, timeout, or the 15-minute limit must halt forwarding and drop unsent data; rapid stop and restart must neither leak readings across sessions nor start HealthKit requests after stop. At 68f110b, desk mode was never executed in any test (`HealthReader.swift` only compiled and `Relay.observe` desk branch was never entered).
- **Closest alternative.** Apple's [`HKObserverQuery`](https://developer.apple.com/documentation/healthkit/hkobserverquery) paired with [`enableBackgroundDelivery(for:frequency:withCompletion:)`](https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery(for:frequency:withcompletion:)) wakes the app on new HealthKit writes, but returns no samples (still requiring a follow-up anchored query) and conflicts with this app's foreground-only consent model. Periodic one-shot [`HKAnchoredObjectQueryDescriptor.result(for:)`](https://developer.apple.com/documentation/healthkit/hkanchoredobjectquerydescriptor) polling on the 5-second timer avoids a long-lived stream at the cost of extra latency and anchor management, while still requiring the exact same stop, timeout, pre-cancellation and `forceCancel` checks. Apple's sample projects and real iPhone HealthKit delivery timing were not examined.
- **Value.** Desk mode is the default path for pairing sparse Watch readings with Mac camera windows. Because HealthKit callbacks are asynchronous and arrive minutes late, a desk-only stop or timeout leak would send readings after consent withdrawal or after the Mac session ended, and those readings would look valid to the importer.
- **Decisive test.** Compile the actual shared Swift files (`Reference.swift`, `HealthReader.swift`, `Relay.swift`, `WorkoutWire.swift`, `PhoneBridge.swift`, plus loopback `Pairing.swift`) against a synthetic `HealthKit` Swift module and drive the real `Relay` over pinned TLS against the real Python `Receiver` (`watch_relay.py`) and stalled-link proxy. Stress: (1) delayed `requestAuthorization` callbacks (completing or failing after stop or after rapid stop+restart), (2) delayed `HKAnchoredObjectQueryDescriptor` batches (in-session late arrivals, pre-session, future, non-Watch, manual, invalid BPM, empty batches, out-of-order and repeated timestamps), (3) queued HealthKit arrivals delivered after consent withdrawal (explicit stop, background stop, buffered batch yielded with `Task.isCancelled == true`, post-stop stream end/error, and stalled-link `forceCancel`), (4) rapid stop and restart across auth, connect, post-`OK`, active streaming, and desk/workout mode switches, and (5) idle and disconnected Mac receivers (extended idle keepalive + late arrival, clean Mac close, already-closed receiver, silent/blackholed link past 20 s timeout with batches arriving both before and after `tick()`, short outage `< 20` s, and 15-minute expiry). Also run seeded broken `Relay.swift` mutations to verify the harness catches every defect class.
- **Rules.** Any qualifying reading dropped on an undisturbed healthy link, any non-Watch/manual/invalid/pre-start/future/post-deadline reading forwarded, any reading sent to the wrong session or after stop or past the 20-second heartbeat timeout, any stale callback stopping a newer session, or any HealthKit authorization/query started after consent withdrawal is a defect. Fix only desk-only leakage in shared Swift code without altering walk behavior, repeat the same scenarios, and verify all walk tests pass unchanged. The result is unresolved unless undisturbed runs deliver every qualifying reading and all seeded broken variants are caught.
- **Predictions from reading the source.** No reading crosses pairings, queued batches after `stop()` are dropped by `!Task.isCancelled && connection === client`, and stalled-link `forceCancel` already drops unsent desk readings. Three desk-only defects are predicted at 68f110b: (1) rapid `start -> stop` before the auth task executes still invokes `requestAuthorization` after stop, (2) rapid stop right after `OK\n` before the query task executes still starts `HKAnchoredObjectQueryDescriptor.results(for:)` after stop, and (3) a HealthKit batch arriving after 20 seconds without a Mac reply (before the next 5-second `tick()`) still queues and forwards readings past the documented heartbeat timeout.

**Outcome: no desk reading crossed pairings or leaked after stop on a stalled link. All three predicted desk-only defects were real and are fixed; all walk tests pass unchanged.**

| Same desk scenarios | 68f110b | Now |
|---|---|---|
| Rapid start and stop before auth task runs | `requestAuthorization` called 1 time after stop | 0 calls |
| Rapid stop on `OK` before query task runs | HealthKit query started 1 time after stop | 0 queries |
| HealthKit batch at 21.2 s without Mac reply (before `tick`) | 1 reading leaked to Mac, relay stayed active (`sent = 1`) | 0 readings leaked, relay stopped (`sent = 0`) |
| Randomized 20-session desk stress (seed 20261229) | 3 cancelled `requestAuthorization` entries | 0 cancelled entries, 14 of 14 expected readings matched |
| Stop while Mac link is stalled (20 stuck desk readings) | 0 bytes after stop, 0 of 20 reached Mac | 0 bytes after stop, 0 of 20 reached Mac |
| Queued arrivals after explicit or background stop | 0 readings leaked | 0 readings leaked |
| Idle receiver (24.2 s) keepalive and late arrival | stayed connected, late reading arrived intact | stayed connected, late reading arrived intact |
| Clean Mac close, handshake drops, short/long outages, deadline, cross-mode | no defect | no defect |

To repeat the 68f110b column, run `mkdir "$d/old" && git archive 68f110b watch_reference | tar -x -C "$d/old" --strip-components=1` from the repository root, then run `"$d/venv/bin/python" Tests/desk.py --source "$d/old" --no-seeded` from `watch_reference`.

- **Fixes.** Desk-only guards in `Relay.swift`: check `guard !Task.isCancelled else { return }` before `requestAuthorization`, check `guard !Task.isCancelled, connection === client else { return }` before starting `query.results(for: store)`, check `guard now.timeIntervalSince(lastResponse) < 20` inside the desk batch loop (stopping immediately on timeout instead of waiting up to 5 seconds for `tick()`), and guard stream exit and error stops with `connection === client`. Walk code paths in `Relay.swift` and `WorkoutWire.swift` were not touched.
- **Can the test fail?** All 17 desk scenarios pass, undisturbed filtering delivers every qualifying Watch reading while skipping all 11 invalid/non-Watch/out-of-window variants, and all 9 seeded broken `Relay.swift` mutations were caught (including `cancel` vs `forceCancel`, pre-auth and pre-query cancellation, queued post-stop batches, stale stream errors on restart, pre-start, future, post-deadline, and post-timeout batches). Three harness issues were corrected during development: (1) filler samples in the stalled-link case were initially stamped before `sessionStart` and skipped until stamped inside the active window and waited until loopback drained stably, (2) `ok_then_close` sends TLS `OK\n` and `close_notify` in separate records so it checks prompt stop and zero sent readings rather than zero transient query opens, and (3) the stale-stream-error case now queues an error concurrently with stop and immediate restart so the `catch` path actually runs while the next session is active.
- **Likelihood.** A 20-to-25-second silence window between `lastResponse + 20 s` and the 5-second `tick()` occurs on every silent network drop or asymmetric `PONG` loss if a Watch sync arrives in that 5-second window. Immediate stop/backgrounding before a newly scheduled `Task` runs is a standard SwiftUI/MainActor race when the user taps Stop or switches apps right after pairing.
- **Walk tests unchanged.** Full `Tests/main.swift`, `unittest`, `Tests/interop.py` and `Tests/lifecycle.py` (3,000 schedules per arm, 13 phone cases, 11 seeded broken gates) passed with zero failures, and all shared phone Swift files type-checked against the real macOS Catalyst HealthKit SDK.

**Limits**

- **Synthetic HealthKit module.** Desk tests compile `Reference.swift`, `HealthReader.swift`, `Relay.swift`, `WorkoutWire.swift` and `PhoneBridge.swift` against `Tests/Desk/HealthKit.swift` rather than live iOS HealthKit daemons. While the fake query models Apple's verified `HKAnchoredObjectQueryDescriptor` behavior (executing on pre-cancelled tasks and yielding already-buffered batches with `Task.isCancelled == true`), real iOS permission sheets, lock-screen HealthKit database unavailability (`HKError.errorDatabaseInaccessible`), Watch-to-iPhone Bluetooth sync delays, and real `HKSourceRevision` metadata on physical hardware are not exercised here.
- **Short-deadline substitution.** The 15-minute expiry test swaps `addingTimeInterval(900)` to `2` seconds in a temporary copy of `Relay.swift` (and verifies the unmodified build passes a 900-second `.strictStartDate` predicate to `HKQuery.predicateForSamples`).
- **One-shot CSV preview not stressed.** `HealthReader.load(_:)` (the manual CSV preview path) was not stress-tested under concurrent cancellation; only `HealthReader.reading(_:)` and live `Relay` desk streaming ran here.
- **Not built for iOS/watchOS devices.** No iOS or watchOS Xcode build, code signing, or physical iPhone/Watch test was run.
- **Clock and duplicate boundaries.** As documented, desk mode preserves repeated timestamps and accepts out-of-order delayed readings within `[sessionStart, now]`; if the iPhone system clock steps backward across a rapid stop and restart, a sample from the previous session could fall at or after the new `start`.

**Next decision: run an unsigned iOS Simulator build and a single paired iPhone + Apple Watch desk-mode smoke test.** With both walk and desk relay lifecycles now verified under synthetic stress, the remaining unverified risks are platform-specific: real `HKHealthStore` database lock/unlock behavior while the iPhone screen locks or backgrounds, actual `HKSourceRevision.productType` values emitted by the target Watch model, and real LAN firewall / Local Network behavior on physical hardware. Verify `xcodebuild ... CODE_SIGNING_ALLOWED=NO` first, then run one controlled desk-mode trial on a trusted personal pair before changing any filtering or timeout rules. This record supports the desk relay rules only and claims no device or clinical validation.
