# Watch Reference

A foreground iPhone companion for pulse-mac. It reads Apple Watch heart rate already synced to Health on the phone. No Watch app, workout, Health writes, account service, background collection or cloud backend. Desk readings can be minutes apart and arrive late. This cannot force a measurement or guarantee continuous feedback.

## Build and sign

1. On a Mac with full Xcode 16 or later and an iOS SDK, open `WatchReference.xcodeproj`. Choose the WatchReference target and an iPhone running iOS 17 or later.
2. In Signing & Capabilities choose a team provisioned for HealthKit and replace `org.example.WatchReference` with your own unique bundle identifier. Keep automatic signing and the HealthKit capability. No background delivery, clinical records, Health update permission or other entitlements are needed. If provisioning fails, check HealthKit availability for your team and App ID before continuing.
3. Run on your trusted iPhone with its paired Apple Watch. Allow heart rate reading when you choose a read or relay action. For the relay also allow Local Network. A simulator or synthetic test cannot verify real Watch provenance, permissions or sync timing.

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

### Mac integration

`watch_relay.py` uses Python (3.11+ recommended) and `cryptography>=42`. Use the same module in the Mac app. Create a fresh `Receiver()` on opt-in, show the private string from `start()` locally, then call `poll()` for a list of (UTC epoch seconds, BPM) pairs. Check `status` for waiting, connected, disconnected or closed. Call `close()` when stopping, hiding or closing to drop queued samples and shut down. The default selects the first private IPv4 address on en0, en1 or en2. An explicit private address can be supplied to the constructor.

Each listener creates a new self-signed P-256 identity in a private temporary directory, removes the files before listening, and accepts one authenticated session. The pairing string contains its address, port, SHA-256 leaf certificate pin and random 128-bit bearer token. The app verifies the pin before sending the token over TLS 1.2 or later. After the receiver replies OK, each sample is a newline-delimited JSON object with the two CSV fields. Heartbeats carry no readings. No plaintext fallback or persistent sample logs. Anyone with the link can impersonate a sender until it expires or is consumed, so stop immediately if the link is exposed.

## Synthetic checks

Run from this directory on macOS. The integration test uses loopback only. No Health access is involved.

```sh
d=$(mktemp -d)
python3 -m venv "$d/venv"
"$d/venv/bin/python" -m pip install 'cryptography>=42'
swiftc Reference.swift Pairing.swift Tests/main.swift -o "$d/tests"
"$d/tests"
"$d/venv/bin/python" -m unittest discover -s Tests
PYTHONPATH=. "$d/venv/bin/python" Tests/interop.py "$d/tests"
```

Checks cover source and interval filtering, gaps, duplicates, byte-for-byte CSV, pairing validation, wrong certificate and token, malformed input, encrypted sample delivery and disconnect. Device signing, actual HealthKit results, local network permission and the Share sheet require separate on-device verification.
