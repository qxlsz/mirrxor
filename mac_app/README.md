# Pulse for Apple Silicon

**Research only.** The camera estimate can be wrong even when the window passes every check. Do not use it for health decisions, monitoring, or identifying anyone. Only run alone with informed consent. Face detection can miss a bystander. Stop before anyone enters the frame.

## Start on this Mac

Double-click **Launch.command** in this folder to open the private local build, or open **Pulse.app** directly from `.private/dist`. The build targets Apple Silicon with macOS 15 or newer. It includes Python, Qt, the native camera bridge and both pinned model files. No account, network or iPhone app is required for camera measurement, manual Watch entry or local CSV comparison.

1. Connect a USB camera or use the built-in camera. For a Mac Studio with an iPhone, follow [Apple’s Continuity Camera setup](https://support.apple.com/en-us/102546). Use the same Apple Account, enable Continuity Camera, Wi-Fi and Bluetooth, then lock and mount the phone nearby with its rear cameras facing you. For USB, trust the Mac first.
2. Click **Refresh** to list cameras. Choose the device by name. Refresh again after connecting or reconnecting. Choose **MLX** for safetensors or **GGUF** for the canonical local GGUF. Both run the same frozen ranker on Metal.
3. Click **I consent · Start** only when ready. Allow camera access for Pulse. If denied, open **System Settings → Privacy & Security → Camera**, enable Pulse, quit and reopen. For a source run check Terminal or Python instead. The app creates no audio input.
4. Stay in even light, facing forward. The mirrored preview marks the sampled forehead and cheek rectangles. The trace shows mean green intensity from valid frames. The lower chart shows model scores by candidate BPM, with an accepted peak highlighted. Scores are not probabilities. The first full window takes 20 seconds. New windows overlap and advance about once per second.
5. **Pause / Stop** releases the camera, closes the optional listener and discards frames, signal buffers and the current estimate. Numeric session results stay in memory for CSV import and export. Starting again collects a fresh window. **Reset**, minimize, hide or close clears the in-memory session. The app never records video. A detected second face or a disconnect stops capture. Motion, face loss, gaps, weak signal and other failed checks can leave a window blank. A failed sample can affect the next 20 seconds.

The private ZIP at `.private/Pulse-Mac-arm64.zip` is for transfer to another Mac of the same authorized owner only. AirDrop privately, extract with Archive Utility and open Pulse.app. The build is ad hoc signed and has no notarization. If macOS blocks a transferred app, verify the archive against the originating Mac and follow [Apple’s guidance for trusted apps](https://support.apple.com/guide/mac-help/mh40616/mac). Never publish or commit the archive or model files.

## Compare with Apple Watch

Synchronize clocks. Only enter independent readings from the same person.

- **Manual** – Type the current Watch BPM and press Return or **Pair**. The first keystroke anchors the approximate time. Input expires after eight seconds. The last matched pair remains labeled with local window and sample times, separate from the live estimate.
- **After Stop** – Keep the window open. Use **Import CSV** for a local UTF-8 file with header `timestamp_utc,bpm` and rows such as `2026-01-02T03:04:05.125Z,72.5`. This works when a locked iPhone was the camera. Use original sample timestamps. Invalid files are rejected before import.
- **Optional live relay** – With a separate camera, open the companion Watch Reference iPhone app on a trusted private LAN. Choose **Link iPhone**, consent to incoming connections, copy the private link and paste into Watch Reference within two minutes. Protect and clear the clipboard. The receiver uses a pinned TLS identity and single-use token. Keep the phone app in front. Link only with your own device. End the connection using the same button or Stop. Sparse Watch sync can delay or omit references. Live arrivals older than 15 seconds and future timestamps are skipped. Import delayed readings after Stop. The default workflow opens no listener.

Each sample targets the first window ending strictly after it, within 1.6 seconds. No interpolation or fallback to another window after rejection. One pair per window and timestamp. CSV favors the closest sample to a window end. Overlap counts include abstentions. Unlabeled counts cover usable windows without a matched Watch reading. The plot shows up to the latest 900 windows. Mean absolute error and signed bias use all session pairs, camera minus Watch. Overlapping windows are dependent. **Export pairs** explicitly saves only matched raw numeric values, times, differences and source to a new local file.

## Opt-in personal experiment

Before starting, open **Personalize** and opt in to local storage for one owner and setup. The profile records future numeric window summaries, abstentions and reference metadata in `~/Library/Application Support/MirrXor Pulse`. The camera process never sees labels. Use a private, unsynced, disk-encrypted account. SQLite has no additional encryption. Turn off to pause. Erase profile to remove local training files. Exports and backups are separate. After restarting the app, opt in again to resume a saved profile. Only a consented profile can match delayed imports to persisted observations after the dashboard session has been cleared.

Collect 10 usable nonoverlapping pairs, then import training labels before recording later days. Validation needs at least 20 usable pairs with five on each of at least three later UTC days. Use **Personalize** while stopped to review raw and corrected error, enable only a passing correction, roll back or erase. The raw estimate remains visible. Correction never fills missing readings. The [evaluation protocol](../docs/webcam-learning.md) describes the bounds, comparisons and withdrawal rules. Personal accuracy remains unknown until tested prospectively.

## Build and verify privately

From the repository root, provide the authorized files `.private/macpulse/model.safetensors` and `.private/macpulse/model.gguf` per the [decoder instructions](../macpulse/DECODER.md). Use Xcode command line tools and native Python 3.13. Double-click **Build.command** once, or run `PYTHON=/path/to/python3.13 mac_app/Build.command`. Setup installs pinned dependencies in `.private/package` and rebuilds the local app and ZIP. Runtime performs no installation. A newer host Python can raise the bundle’s deployment requirement.

Run `.private/package/bin/python -m unittest mac_app.test_app mac_app.test_receiver calibration.test_personal calibration.test_baseline` for synthetic and loopback tests. From `.private`, run `dist/Pulse.app/Contents/MacOS/Pulse --check` to generate `pulse-synthetic.png`. It uses generated color patches with a fixed detector, exercises both real model loaders and the display, and never enumerates cameras. Neither permission prompts, physical camera behavior, device-to-device pairing nor accuracy on people are verified by these tests.
