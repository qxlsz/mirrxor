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
4. Tap **Stop sharing** or stop the Mac receiver. Backgrounding the phone, connection loss or the 15-minute limit also ends sharing. A heartbeat checks connectivity every five seconds with a 20-second timeout. Pair afresh after disconnecting. If connection fails, check Local Network permission, the Mac firewall, Wi-Fi client isolation and the selected LAN interface.

## Optional indoor walking workout

Only use this when actually walking indoors. A workout increases sensor activity and battery use, can affect Activity rings, and may interrupt an existing workout. The Watch needs permission to share workouts to run the session. This app discards its workout builder on stop and never calls finish to save a workout. Apple Watch can independently retain samples including heart rate and energy in Health. Discarding does not erase those samples. See [Apple workout sessions](https://developer.apple.com/documentation/healthkit/running-workout-sessions).

1. Follow the Mac pairing steps above, choosing **Watch workout** on iPhone before pairing. Keep the phone open. Wait for the Mac connected prompt. The phone does not query Health history in this mode.
2. On Watch open **Indoor Walk**, read the effects, tap **Indoor walk…**, then **Start & share**. Grant permissions if requested. Only a positive reply from the paired phone with an active Mac session allows the workout to start. No automatic workout starts or restarts.
3. The live builder requests local Watch heart rate. Each update uses the most recent quantity and its measurement interval start. [Watch Connectivity](https://developer.apple.com/documentation/watchconnectivity/wcsession) carries interactive messages to iPhone. No offline queue, interpolation or fixed sampling cadence. Updates may coalesce or never arrive. The relay rejects other session IDs, pre-start and future times, readings over 15 seconds old, duplicate UTC milliseconds and older out-of-order readings. The five-second checks carry no heart rate. Late synced readings remain eligible for desk review.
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
```

Checks cover source and interval filtering, gaps, duplicates, byte-for-byte CSV, pairing validation, wrong certificate and token, malformed input, encrypted sample delivery and disconnect. The loopback test uses the actual Watch message encoder and iPhone session filter with synthetic times, then sends the accepted sample through pinned TLS to Python. It substitutes memory for the Watch Connectivity radio link. The synthetic tests also check stale samples, session mismatch, timeout and post-stop rejection.

Full iOS and watchOS compilation, signing, permission sheets, HealthKit source filtering, real measurement timing, wrist-down operation, pairing, disconnect behavior and Share sheet delivery need separate verification. On a trusted device pair check that desk mode creates no workout, authorization denial sends no readings, an explicit walk sends original timestamps only, and stopping each endpoint ends sharing. Confirm no workout record was saved by this app.
