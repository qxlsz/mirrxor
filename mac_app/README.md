# Pulse for Apple Silicon

**Research only.** The camera estimate can be wrong even when the window passes every check. Do not use it for health decisions, monitoring, or identifying anyone. Only run alone with informed consent. Face detection can miss a bystander. Stop before anyone enters the frame.

## Start on this Mac

Quit and delete every older copy first, since old builds do not notice that a profile was erased. Double-click **Launch.command** in this folder to open the private local build, or open **Pulse.app** directly from `.private/v2/dist`. The build targets Apple Silicon with macOS 15 or newer. It includes Python, Qt, the native camera bridge and both pinned model files. No account, network or iPhone app is required for camera measurement, manual Watch entry or local CSV comparison.

1. Connect a USB camera or use the built-in camera. For a Mac Studio with an iPhone, follow [Apple’s Continuity Camera setup](https://support.apple.com/en-us/102546). Use the same Apple Account, enable Continuity Camera, Wi-Fi and Bluetooth, then lock and mount the phone nearby with its rear cameras facing you. For USB, trust the Mac first.
2. Click **Refresh** to list cameras. Choose the device by name. Refresh again after connecting or reconnecting. Choose **MLX** for safetensors or **GGUF** for the canonical local GGUF. Both run the same frozen ranker on Metal.
3. Click **I consent · Start** only when ready. On first run the dashboard shows **Permission pending** while macOS prompts for camera access for Pulse. If denied, open **System Settings → Privacy & Security → Camera**, enable Pulse (or Terminal/Python for a source run), then quit and reopen—clicking **Refresh** after changing System Settings shows **Restart required** until the app is relaunched. If restricted by Screen Time, parental controls, or MDM, the dashboard shows **Camera restricted** because it cannot be toggled in System Settings. The app creates no audio input.
4. Stay in even light, facing forward. The mirrored preview marks the sampled forehead and cheek rectangles. The trace shows mean green intensity from valid frames. The lower chart shows model scores by candidate BPM, with an accepted peak highlighted. Scores are not probabilities. The first full window takes 20 seconds. New windows overlap and advance about once per second.
5. **Pause / Stop** releases the camera, closes the optional listener and discards frames, signal buffers and the current estimate. Numeric session results stay in memory for CSV import and export. Starting again collects a fresh window. **Reset**, minimize, hide or close clears the in-memory session. The app never records video. A detected second face or a disconnect stops capture. Motion, face loss, gaps, weak signal and other failed checks can leave a window blank. Repeated or nearly unchanged optical samples suppress output. A sustained freeze clears the window, including scores and trace. Recovery needs 20 fresh seconds. A camera clock jump or a stall longer than 0.55 seconds after the first frame stops the session. Reconnect if needed and click Start again. The guard is heuristic and cannot guarantee detection of all codec artifacts. Very weak signals can also be rejected.

The private ZIP at `.private/v2/Pulse-v2-Mac-arm64.zip` is for transfer to another Mac of the same authorized owner only. AirDrop privately, extract with Archive Utility and open Pulse.app. The build is ad hoc signed and has no notarization. If macOS blocks a transferred app, verify the archive against the originating Mac and follow [Apple’s guidance for trusted apps](https://support.apple.com/guide/mac-help/mh40616/mac). Never publish or commit the archive or model files.

## Where the time went

The **Session** card splits capture time into parts that add up to the session timer. It is kept in memory. Reset, hide, minimize, close and **Erase profile** clear it.

- **Fresh** – A reading was on screen.
- **Warm-up** – The app was starting, or collecting a full 20-second window again.
- **Withheld** – Frames arrived but gave no reading, for example with no face, motion or a weak signal.
- **Lost** – Frames were looped, frozen, repeated or missing, or capture stopped by itself.
- **Not ready** – The app was waiting for camera permission, the camera or the model.
- **Unknown** – The app was in a state it could not name.

**This is coverage, not accuracy.** Fresh does not mean live or correct. Loops of 20 seconds or more, and re-encoded ones, can pass the replay check and count as Fresh.

## Compare with Apple Watch

Synchronize clocks. Only enter independent readings from the same person. **Every pair is provisional.** It is for comparison and export, and never trains the personal profile, because the app cannot yet prove which window a reading was measured in.

- **Manual** – Type the current Watch BPM and press Return or **Pair**. The first keystroke anchors the approximate time. Input expires after eight seconds. Typing time is not measurement time, and the Watch may still show a reading you already typed. When Watch samples are present, typed pairs are drawn but left out of the errors. The last matched pair remains labeled with local window and sample times, separate from the live estimate.
- **After Stop** – Keep the window open. Use **Import CSV** for a local UTF-8 file with header `timestamp_utc,bpm` and rows such as `2026-01-02T03:04:05.125Z,72.5`. This works when a locked iPhone was the camera. Use original sample timestamps. Invalid files are rejected before import.
- **Optional live relay** – With a separate camera, open the companion Watch Reference iPhone app on a trusted private LAN. Choose **Link iPhone**, consent to incoming connections, copy the private link and paste into Watch Reference within two minutes. Protect and clear the clipboard. The receiver uses a pinned TLS identity and single-use token. Keep the phone app in front. Link only with your own device. End the connection using the same button or Stop. Sparse Watch sync can delay or omit references. The Watch line shows connection state separately from sample age. Samples older than 15 seconds are marked stale and can only match history by original timestamp. Future measurements are skipped. The comparison panel always shows history. Import delayed readings after Stop. The default workflow opens no listener.

Each sample targets the first window ending strictly after it, within 1.6 seconds. No interpolation or fallback to another window after rejection. One pair per window and timestamp. A copy from another source is skipped when its time agrees within a second, as when an export cuts times to whole seconds. Two BPM values for one timestamp cancel each other, even if one was paired earlier. CSV favors the closest sample to a window end. Overlap counts include abstentions. Unlabeled counts cover usable windows without a matched Watch reading. The plot shows up to the latest 900 windows. Mean absolute error and signed bias use Watch samples, or typed readings when there are no others, camera minus Watch. Overlapping windows are dependent. **Export pairs** explicitly saves only matched raw numeric values, times, differences, source and the reason each pair is provisional to a new local file.

## Opt-in personal experiment

**Personalize is paused.** You cannot opt in, nothing is saved and no saved correction is used. The comparisons above still work. A timestamp cannot show whether an old sample was delivered late or came from a slow Watch clock, and even a fresh sample can come from a fast one. Typed readings have no measurement time at all. So no typed, CSV or relayed reading can train a profile, whatever its age, and windows saved now could never be labeled later. The [matching review](../docs/webcam-learning.md#mac-matching-review) gives the evidence and what would reopen training.

A profile saved by an earlier version stays in `~/Library/Application Support/MirrXor Pulse` until you erase it. The app never deletes it by itself, and reads it only when you open **Personalize**. It holds window times, camera BPM and any matched Watch labels, without encryption of its own. Keep that folder on the internal disk, in a private, unsynced, disk-encrypted account. Earlier versions did not ask Time Machine to skip it. To do that, run `tmutil addexclusion "$HOME/Library/Application Support/MirrXor Pulse"`. The profile does not record where each label came from, so erase it before training resumes.

**Erase profile** in the same dialog still works and withdraws consent. It clears the session and deletes the profile files, even after a crash or when the file is unreadable. If a file is locked, unlock it in Finder and erase again. This is ordinary deletion, not secure erasure. Values can stay in unused disk blocks, local snapshots, earlier backups and exports. FileVault keeps leftover blocks from anyone without your login or recovery key. See [Consent, reset and deletion](../docs/webcam-learning.md#consent-reset-and-deletion).

Once readings can be bounded to one window, the [evaluation protocol](../docs/webcam-learning.md) applies. It needs 10 usable nonoverlapping training pairs, then at least 20 later pairs with five on each of at least three later UTC days, before a correction can be enabled. The raw estimate remains visible. Correction never fills missing readings. Personal accuracy remains unknown until tested prospectively.

## Build and verify privately

From the repository root, provide the authorized files `.private/macpulse/model.safetensors` and `.private/macpulse/model.gguf` per the [decoder instructions](../macpulse/DECODER.md). Use Xcode command line tools and native Python 3.13. Double-click **Build.command** once, or run `PYTHON=/path/to/python3.13 mac_app/Build.command`. Setup installs pinned dependencies in `.private/package` and rebuilds the local app and ZIP. Runtime performs no installation. A newer host Python can raise the bundle’s deployment requirement.

Run `.private/package/bin/python -m unittest macpulse.test_fixtures mac_app.test_app mac_app.test_pairing mac_app.test_receiver mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality mac_app.test_loop mac_app.test_portability calibration.test_personal calibration.test_baseline calibration.test_consent` for public-CI synthetic and loopback tests (decoder invalidation and freeze recovery tests generate deterministic runtime-only synthetic GGUF and safetensors fixtures that production loaders reject by default). Run `MIRRXOR_REQUIRE_REAL_MODELS=1 .private/package/bin/python -m unittest mac_app.test_real_model_parity` and `python -m macpulse.verify .private/macpulse` separately to verify owner-local frozen model parity. Pure offline camera-status and preflight tests also run without Qt or hardware via `python3.13 -m unittest mac_app.test_preflight mac_app.test_camera_status` (see [mac-camera-preflight.md](../docs/mac-camera-preflight.md) for the Swift bridge status codes, Apple primary sources, and research-value-loop record). From `.private/v2`, run `dist/Pulse.app/Contents/MacOS/Pulse --check` to generate `pulse-synthetic.png`. It uses generated color patches with a fixed detector, exercises both real model loaders and the display, and never enumerates cameras. Neither permission prompts, physical camera behavior, device-to-device pairing nor accuracy on people are verified by these tests.

## Offline portability check (`research-value-loop`)

Run the stdlib-only checker (`mac_app/portability.py`) and synthetic test suite (`mac_app/test_portability.py`) without `.private/`, real bundles, cameras, signing or network access:

```sh
python3 -m mac_app.portability --source .
python3 -m unittest -v mac_app.test_portability
# On an owner-local private build, relocate via ditto and audit the copy:
python3 -m mac_app.portability --source . --bundle .private/v2/dist/Pulse.app --relocate
```

### Decision record

- **Claim and gap:** Existing v2 packaging verification runs on the build Mac Studio in place, where `/Users/...`, `/opt/homebrew/...`, `/Volumes/...` and `.private/` still exist on disk and where `--check` never invokes camera TCC prompts. As a result, Studio absolute paths, bundle-escaping symlinks, unexercised `x86_64`-only Mach-O binaries, raised `LC_BUILD_VERSION` `minos` targets, missing `Info.plist` camera keys, or missing relocated model/runtime assets can pass locally and fail on a second Apple Silicon Mac.
- **Closest alternative (rivals):**
  1. **Existing in-repo checks alone (`codesign --verify --deep --strict` + in-place `Pulse --check` + `unittest`):** Already in `Build.command`, zero new code, but blind to host-present Studio paths, relocation-breaking symlinks, `Info.plist` TCC keys, unexercised wrong-arch slices and `minos > LSMinimumSystemVersion` mismatches.
  2. **Ad-hoc `otool -L` + `grep` shell checks:** Catches obvious direct `/opt/homebrew` or `/Users/` `LC_LOAD_DYLIB` entries, but misses `@rpath` resolution chains (broken `@rpath` or Studio `LC_RPATH`), extensionless framework Mach-O files, `LC_ID_DYLIB` leaks, `arm64`-slice validation, `minos` bounds, `Info.plist` keys, symlinks, text configs and model/Metal/Haar assets.
  3. **External macOS bundler/notarization tools (`macholib`, `dylibbundler`, `delocate`, `notarytool`/`spctl`):** `macholib` is PyInstaller's own internal dependency (circular as an independent verifier); `dylibbundler`/`delocate` mutate libraries rather than auditing a PyInstaller + Swift + MLX + GGUF bundle; `notarytool`/`spctl` require paid Developer ID signing and external upload and still do not verify MirrXor assets or Continuity Camera keys.
- **Decisive test (`mac_app/test_portability.py`):** Build a clean synthetic v2 `arm64` `Pulse.app` temporary bundle (real `clang -arch arm64` executable and dylibs, valid `MTLB` `mlx.metallib`, valid Haar cascade XML, structurally valid synthetic `model.safetensors` and `model.gguf`, complete `Info.plist`), archive and extract it into a fresh directory with `ditto -c -k --keepParent --norsrc` (matching `Build.command`), **delete the origin directory**, and verify that:
  1. The clean relocated bundle passes with 0 errors and 0 warnings (including valid in-bundle relative symlinks and universal `arm64`+`x86_64` dylibs).
  2. Every controlled single-defect mutation fails with the expected diagnostic code: Studio paths in `LC_LOAD_DYLIB` (`/opt/homebrew/...`, `/Users/...`), `LC_RPATH` (`/Volumes/...`), `LC_ID_DYLIB`, `Info.plist`, `qt.conf` and symlinks; bundle-escaping and dangling relative symlinks; unresolved `@rpath` and CWD-relative dependencies; missing `Camera.dylib`; `x86_64`-only executable, `Camera.dylib`, or `@rpath` dependency; `arm64` `minos` (`16.0`) exceeding `LSMinimumSystemVersion` (`15.0`); missing `NSCameraUsageDescription`, `NSCameraUseContinuityCameraDeviceType`, or `NSLocalNetworkUsageDescription`; and missing or corrupt `model.safetensors`, `model.gguf`, `mlx.metallib`, or `haarcascade_frontalface_default.xml`.
  3. Pure-Python Mach-O parsing matches Apple `lipo -archs` and `otool -arch <arch> -L` across thin `arm64`, thin `x86_64`, universal (`arm64`+`x86_64`) and real `swiftc`-compiled `mac_app/Camera.swift` output.
- **Source-level findings and `Build.command` wiring (`python3 -m mac_app.portability --source .`):**
  - 0 errors and 0 warnings across `Pulse.spec`, `Build.command`, `Launch.command`, `native.py`, `capture.py`, `app.py` and `Camera.swift`.
  - `Build.command` compiles `Camera.swift` with `-target arm64-apple-macos15.0 -Xlinker -install_name -Xlinker @rpath/Camera.dylib` (verified in a temporary directory via `swiftc`, `lipo -archs`, `otool -D`, and `parse_macho`: `arm64`, `minos 15.0`, `LC_ID_DYLIB = @rpath/Camera.dylib`, system-only dependencies and `/usr/lib/swift` RPATH).
  - `Build.command` runs `"$py" -m mac_app.portability --source . --bundle .private/v2/dist/Pulse.app --relocate` under `set -eu` right after PyInstaller and before `ditto` builds `Pulse-v2-Mac-arm64.zip`. `BuildCommandWiringTests` verifies both the passing path (ZIP created) and failing paths (Studio path, `x86_64` library, missing `NSCameraUsageDescription`, missing `model.gguf` all abort before `ditto` creates any ZIP) using temporary synthetic bundles. Existing v2 package contents (`Pulse.spec`, `codesign`, `Pulse --check`, `ditto`) remain unchanged.

### Comparison with existing checks

| Failure mode after relocation to another Mac | `unittest` (`test_app`, `test_receiver`, `calibration`) | `codesign --verify --deep --strict` | In-place `Pulse --check` | `macpulse.verify` / `package_pulse.py` | `mac_app.portability` (source + relocated bundle) |
| --- | --- | --- | --- | --- | --- |
| Studio absolute paths in Mach-O (`LC_LOAD_DYLIB`, `LC_RPATH`, `LC_ID_DYLIB`) | No | No | No (resolves on Studio) | No | **Yes** |
| Studio absolute paths in `Info.plist`, configs, or symlinks | No | No | No (resolves on Studio) | No | **Yes** |
| Bundle-escaping or broken symlinks after `ditto` relocation | No | No | No (origin still present) | No | **Yes** |
| Unresolved `@rpath` / `@loader_path` / CWD-relative native deps | No | No | Partial (loaded code paths only) | No | **Yes** |
| Wrong-architecture (`x86_64` / `i386` / `arm64e`) Mach-O binaries or plugins | No | No | Partial (unloaded plugins missed; Rosetta masks x86_64) | No | **Yes** |
| Mach-O `minos` > `LSMinimumSystemVersion` (`15.0`) | No | No | No (Studio runs newer macOS) | No | **Yes** |
| Missing `NSCameraUsageDescription` / `NSCameraUseContinuityCameraDeviceType` / `NSLocalNetworkUsageDescription` | No | No | No (never invokes TCC) | No | **Yes** |
| Missing or corrupt `model.safetensors`, `model.gguf`, `mlx.metallib`, Haar XML after relocation | Source `.private` only | No | In-place only | Source/v0.3 only | **Yes** |
| Runs without private weights or real `.app` build | Yes (synthetic fixtures) | No | No | No | **Yes** |

### What must still run on another Mac

Passing `mac_app.portability` is necessary but **not sufficient** to declare cross-Mac readiness. On a second, independent Apple Silicon Mac (ideally macOS 15 without Homebrew, Xcode CLT or Python installed), still verify:

1. **Quarantine and Gatekeeper override UX:** AirDrop / Archive Utility extraction adds `com.apple.quarantine` to an ad-hoc-signed, unnotarized app; confirm launch behavior under macOS Gatekeeper / Privacy & Security.
2. **Real TCC camera & Continuity Camera prompts:** Static `Info.plist` keys prevent guaranteed missing-key `SIGABRT`, but only a real Mac tests the system Camera prompt, deny-and-re-enable recovery, USB enumeration, and iPhone Continuity Camera over Wi-Fi/Bluetooth.
3. **Runtime dynamic loading (`dlopen`) and GUI/Metal launch:** Static Mach-O inspection cannot enumerate runtime `dlopen()` calls (Qt platform plugins like `libqcocoa.dylib`, OpenCV/MLX dynamic imports, hidden Python imports) or verify `mlx.metallib` shader execution on an older macOS 15 Metal driver / different Apple Silicon GPU generation.
4. **Local Network prompt and Watch Reference relay:** Static `NSLocalNetworkUsageDescription` does not test the macOS Local Network privacy dialog, firewall rules, or live TLS-pinned pairing with an iPhone on a private LAN.
5. **Physical camera timing and prospective accuracy:** Hardware frame cadence, exposure flicker, real face detection and personal Watch agreement remain untested by packaging checks.

### Limits and next decision

- **Limits:** Tested strictly on public source and synthetic temporary bundles (`clang` and `swiftc` stubs plus synthetic model/metallib/Haar payloads). No real `.private/v2/dist/Pulse.app`, private model weights, signing, cameras, or second Mac were touched. Optional `--verify-model-digests` checks real v0.4 SHA-256 digests when run on an owner-local private build, but is intentionally off in synthetic tests.
- **Next decision:** Run one owner-local private `Build.command` rebuild (with authorized `.private/macpulse/` weights) to confirm the wired relocated gate passes on the real bundle, then execute the second-Mac checklist above on an independent Apple Silicon Mac.
