# MirrXor for Apple Silicon

**Built by Blood** · Public release 0.4.1 · macOS 15 or newer

**Research only.** The camera estimate can be wrong even when the window passes every check. Do not use it for health decisions, monitoring, or identifying anyone. Only run alone with informed consent. Face detection can miss a bystander. Stop before anyone enters the frame.

## Public DMG for Apple Silicon

The public build runs experimental local POS (plane-orthogonal-to-skin).
The spectrum shows normalized POS power. It shares camera quality checks
with the private build and ships the OpenCV face cascade, with no trained
pulse weights, MLX ranker or weight loader. Personalize stays paused.
During capture, **Link iPhone** opens the private LAN picker. Confirm the
network shared with Watch Reference on your iPhone to start the listener.
**End link** or **Pause / Stop** closes it. The loopback sandbox in
`offline.sb` is for automated tests only. Pair and Import CSV also work
offline. All Watch comparisons are provisional. Trace requires explicit
opt-in and nothing uploads automatically.
During brief signal dips, a muted last BPM with its age can stay visible for
up to 20 seconds from acceptance. It never supplies a new pair, Trace value
or Fresh time. Face loss, detected motion or replay and stopping clear it.
Face detection cannot guarantee detection of every person change.
See [first run](README-First-Run.txt) for SHA-256 verification and macOS 15+
Gatekeeper installation (macOS 15 Sequoia removed right-click → Open for
unnotarized apps; after trying to open, use **System Settings → Privacy &
Security → Open Anyway**). See the [MirrXor Privacy Policy](../docs/privacy-policy.md)
for the full local vs. off-device data breakdown and deletion controls.

### Settings & Consent

Click **Refresh**, choose a camera and select **I consent · Start**. Allow about
20 seconds for an estimate. **Settings & Consent** in the header separates
session controls from the update preference.

- **On this Mac.** Frames are processed in memory. No video or audio is saved.
  Estimates and comparison pairs you choose to add by typing, importing CSV or
  linking a phone stay in memory. **Comparison trace** is off by default.
  Before Start, choose a camera category and separately choose whether to include
  centered green signal samples. This adds numeric windows, quality, withheld
  reasons and provisional Watch comparisons for this session.
- **Saving.** Stop and open **Preview**. Review the JSON including relative
  capture boundaries, durations and interruption counts. The research checkbox
  starts clear every time. **Pairs UTC** separately saves a CSV with absolute
  dates. Choose a new filename in a private, unsynced folder. A synced folder
  can send your file to another service. MirrXor never uploads traces or
  feedback. Send a copy yourself only if you consent to sharing it.
- **Erasing.** Reset, hide, minimize or close to discard session data and turn
  off Trace. Delete saved JSON and CSV files in Finder and empty Trash. Manage
  backups, synced files and copies already shared separately.
- **Off this Mac.** Nothing by default. During capture, **Link iPhone** opens
  a local listener only after you choose a private network. On trusted local
  Wi-Fi the phone sends BPM and timestamps to the Mac. The Mac replies with
  connection acknowledgements. End link or stop capture to disconnect.
- **Updates.** Use **Check for updates** once or enable **Auto-check updates
  at launch** in Updates. Uncheck it to stop future automatic checks. Only
  this preference persists across sessions in MirrXor settings. The offline
  sandbox and `MIRRXOR_OFFLINE=1` disable both checks and downloads. Checks
  request `https://mirrxor.com/api/mac-release` over HTTPS. The server sees
  normal request metadata including your IP, never session data.

The manifest supplies a stable numeric `version` (major.minor.patch), a DMG
`url` and a 64-digit hexadecimal `sha256`. Only a newer version enables
**Download & install update**. Downloads and redirects require HTTPS on
`mirrxor.com`, `github.com` or `objects.githubusercontent.com`. Each contacted
host sees your IP address. MirrXor hashes the saved temporary image and opens
it in Finder only on an exact SHA-256 match. This relies on the HTTPS manifest
and does not provide independent publisher authentication. Quit MirrXor,
back up the old app, then drag the verified app into Applications. Restore
the backup to roll back.

### Building the public image

Use a native Python 3.13 environment with the pinned NumPy, OpenCV, cryptography and
PySide6 Essentials versions in requirements.txt and PyInstaller 6.22.3
already installed. With Apple developer command line tools installed, run
`PYTHON=/absolute/path/to/python mac_app/Build-Public-DMG.command` offline.
The separate public spec uses temporary build assets. The script verifies
the staged and read-only mounted copies, including ad hoc signatures,
weight and build path checks, the Python module inventory, and an offscreen
synthetic 90 BPM check. It prints the size and SHA-256 of
`.private/public-dmg/MirrXor-arm64.dmg` after ejecting.
Publish only that verified image and checksum. It is unnotarized.
Run `QT_QPA_PLATFORM=offscreen python -m unittest mac_app.test_public`
in the full development environment for additional synthetic regressions.

## Start on this Mac (private build)

Quit and delete every older copy first, since old builds do not notice that a profile was erased. Double-click **Launch.command** in this folder to open the private local build, or open **Pulse.app** directly from `.private/v2/dist`. The build targets Apple Silicon with macOS 15 or newer. It includes Python, Qt, the native camera bridge and both pinned model files. No account, network or iPhone app is required for camera measurement, manual Watch entry or local CSV comparison.

1. Connect a USB camera or use the built-in camera. For a Mac Studio with an iPhone, follow [Apple’s Continuity Camera setup](https://support.apple.com/en-us/102546). Use the same Apple Account, enable Continuity Camera, Wi-Fi and Bluetooth, then lock and mount the phone nearby with its rear cameras facing you. For USB, trust the Mac first.
2. Click **Refresh** to list cameras. Choose the device by name. Refresh again after connecting or reconnecting. Choose **MLX** for safetensors or **GGUF** for the canonical local GGUF. Both run the same frozen ranker on Metal.
3. Click **I consent · Start** only when ready. On first run the dashboard shows **Permission pending** while macOS prompts for camera access for MirrXor. If denied, open **System Settings → Privacy & Security → Camera**, enable MirrXor (or Terminal/Python for a source run), then quit and reopen—clicking **Refresh** after changing System Settings shows **Restart required** until the app is relaunched. If restricted by Screen Time, parental controls, or MDM, the dashboard shows **Camera restricted** because it cannot be toggled in System Settings. The app creates no audio input.
4. Stay in even light, facing forward. The mirrored preview marks the sampled forehead and cheek rectangles. The trace shows mean green intensity from valid frames. The lower chart shows model scores by candidate BPM, with an accepted peak highlighted. Scores are not probabilities. The experimental POS path may show an **Early · provisional** estimate from 10 seconds when signal quality is high (excluded from Watch pairing and calibration); the first full window takes 20 seconds. New windows overlap and advance about once per second.
5. **Pause / Stop** releases the camera, closes the optional listener and discards frames, signal buffers and the current estimate. Numeric session results and any opted-in window traces stay in memory for import and export. Starting again collects a fresh window. **Reset**, minimize, hide or close clears the in-memory session. The app never records video. Competing foreground faces, a bystander remaining after the primary face lock is lost, or a disconnect stop capture; small distant background passersby are ignored while the primary face lock holds. Motion, face loss, gaps, weak signal and other failed checks can leave a window blank. Repeated or nearly unchanged optical samples suppress output. A sustained freeze clears the window, including scores and trace. Recovery needs 20 fresh seconds. A camera clock jump or a stall longer than 0.55 seconds after the first frame stops the session. So do sleep, a closed lid and an unplugged or interrupted camera. The camera never starts again by itself. Reconnect if needed and click Start again. After sleep or a clock change, export your pairs first, because Start then begins a new session. To use a different camera, Reset first. The guard is heuristic and cannot guarantee detection of all codec artifacts. Very weak signals can also be rejected.

The private ZIP at `.private/v2/Pulse-v2-Mac-arm64.zip` is for transfer to another Mac of the same authorized owner only. AirDrop privately, extract with Archive Utility and open Pulse.app. The build is ad hoc signed and has no notarization. On macOS 15 Sequoia and newer, right-click → Open does not bypass Gatekeeper; if macOS blocks a transferred app, verify the archive against the originating Mac, click **Done**, then use **System Settings → Privacy & Security → Open Anyway** per [Apple’s guidance for trusted apps](https://support.apple.com/guide/mac-help/mh40616/mac). Never publish or commit the archive or model files.

## Where the time went

The **Session** card splits capture time into parts that add up to the session timer. It is kept in memory. Reset, hide, minimize, close and **Erase profile** clear it.

- **Fresh** – A current reading was available.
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
- **Optional live relay** – With a separate camera, open the companion Watch Reference iPhone app on a trusted private LAN. Choose **Link iPhone**, explicitly confirm or select the private LAN interface shared with your iPhone (including USB Ethernet on `en3+` when present; loopback, link-local, VPN, bridge, and non-LAN ports are excluded), copy the private link and paste into Watch Reference within two minutes. Protect and clear the clipboard. The receiver uses a pinned TLS identity and single-use token, binds only the chosen RFC1918 interface, and keeps pairing secrets out of status notes and diagnostics. Keep the phone app in front. Link only with your own device. End the connection using the same button or Stop. Sparse Watch sync can delay or omit references. The Watch line shows connection state separately from sample age. Samples older than 15 seconds are marked stale and can only match history by original timestamp. Future measurements are skipped. The comparison panel always shows history. Import delayed readings after Stop. The default workflow performs no LAN discovery and opens no listener.

Each sample targets the first window ending strictly after it, within 1.6 seconds. No interpolation or fallback to another window after rejection. One pair per window and timestamp. A copy from another source is skipped when its time agrees within a second, as when an export cuts times to whole seconds. Two BPM values for one timestamp cancel each other, even if one was paired earlier. CSV favors the closest sample to a window end. Overlap counts include abstentions. Unlabeled counts cover usable windows without a matched Watch reading. The plot shows up to the latest 900 windows. Mean absolute error and signed bias use Watch samples, or typed readings when there are no others, camera minus Watch. Overlapping windows are dependent. **Pairs UTC** writes a private CSV of matched values, absolute dates, differences, source and uncertainty. Keep it and the original Watch CSV private.

## Optional comparison trace

1. Before Start, choose **Trace…** and select the camera category yourself. The app never puts the device name or ID in the trace. Check the optional signal box only if you want the centered green signal. Choose **Collect locally this session**, then Start. Without this step the ordinary comparison ledger still works, but trace export is unavailable. Use Reset to begin again if you already have windows.
2. Check automatic time on both devices. With a **Mac webcam**, use **Link iPhone** as above and leave Watch Reference in the foreground. The connection can be healthy while samples are missing. For **Continuity Camera on that same iPhone**, keep it locked and skip the live link. Click **Pause / Stop** on the Mac before using the phone again. Wait for sync, then use **Import CSV** with original measurement timestamps while the dashboard stays open. This also works for late or missing relay samples. Do not substitute file creation times or fill gaps with the last BPM.
3. After Stop, choose **Preview…** even if no Watch samples matched. Review the complete JSON. The default saves a local-only copy. To prepare a research copy, explicitly check the separate handback box for that export and review again. Both actions write only to a new file you choose. Use a private unsynced folder. Nothing is sent. Measurements can still be sensitive or recognizable. Keep local copies private and use only a separately agreed process for any manual handback.
4. **Reset**, minimizing, hiding or closing discards the in-memory session and turns off collection. Stop alone preserves it for import. A restart after a clock discontinuity starts a new session, so preview first and use Reset to opt in again. Delete exported files in Finder, empty Trash and handle backups separately.

Schema 1 records the decoder version, purpose and camera category. Each completed evaluation has `start_s`, `end_s` (relative to the first window start, so a later longer window can have a negative `start_s`), and `window_seconds`. On the experimental POS path, `early` (10–19 s), `masked` (disturbance-bridged), and `provisional` flags mark provisional readings excluded from Watch pairing and calibration; optional `identity_epoch` and `active_distorting_effects` record lock-epoch boundaries and active macOS Video Effects without device names or IDs. A withheld window has null camera BPM and rejection reasons. Interruptions without a completed evaluation produce gaps. Quality is spectral consensus near the selected peak, unavailable when resampling failed. It is not a probability. Optional `green_ac_10hz` averages the three regions and each three consecutive 30 Hz samples, then subtracts the window mean. Adjacent windows repeat most samples.

A null `watch` means no retained pair. For a match, `observed_s` uses the reported timestamp or first keystroke. `end_minus_observed_s` measures alignment under the 1.6 s rule. `age_at_receipt_s` measures apparent delay at relay polling or CSV import and is unknown for typing. Clock offset and the Watch averaging interval remain unknown. Even a small delay cannot establish alignment. Keep typed comparisons separate and report coverage alongside errors. Run `QT_QPA_PLATFORM=offscreen python -m unittest mac_app.test_comparison` for synthetic examples of reading the export and calculating paired error.

## Opt-in personal experiment

**Personalize is paused.** You cannot opt in, nothing is saved and no saved correction is used. The comparisons above still work. A timestamp cannot show whether an old sample was delivered late or came from a slow Watch clock, and even a fresh sample can come from a fast one. Typed readings have no measurement time at all. So no typed, CSV or relayed reading can train a profile, whatever its age, and windows saved now could never be labeled later. The [matching review](../docs/webcam-learning.md#mac-matching-review) gives the evidence and what would reopen training.

A profile saved by an earlier version stays in `~/Library/Application Support/MirrXor Pulse` until you erase it. The app never deletes it by itself, and reads it only when you open **Personalize**. It holds window times, camera BPM and any matched Watch labels, without encryption of its own. Keep that folder on the internal disk, in a private, unsynced, disk-encrypted account. Earlier versions did not ask Time Machine to skip it. To do that, run `tmutil addexclusion "$HOME/Library/Application Support/MirrXor Pulse"`. The profile does not record where each label came from, so erase it before training resumes.

**Erase profile** in the same dialog still works and withdraws consent. It clears the session and deletes the profile files, even after a crash or when the file is unreadable. If a file is locked, unlock it in Finder and erase again. This is ordinary deletion, not secure erasure. Values can stay in unused disk blocks, local snapshots, earlier backups and exports. FileVault keeps leftover blocks from anyone without your login or recovery key. See [Consent, reset and deletion](../docs/webcam-learning.md#consent-reset-and-deletion).

Once readings can be bounded to one window, the [evaluation protocol](../docs/webcam-learning.md) applies. It needs 10 usable nonoverlapping training pairs, then at least 20 later pairs with five on each of at least three later UTC days, before a correction can be enabled. The raw estimate remains visible. Correction never fills missing readings. Personal accuracy remains unknown until tested prospectively.

## Build and verify privately

From the repository root, provide the authorized files `.private/macpulse/model.safetensors` and `.private/macpulse/model.gguf` per the [decoder instructions](../macpulse/DECODER.md). Use Xcode command line tools and native Python 3.13. Double-click **Build.command** once, or run `PYTHON=/path/to/python3.13 mac_app/Build.command`. Setup installs pinned dependencies in `.private/package` and rebuilds the local app and ZIP. Runtime performs no installation. A newer host Python can raise the bundle’s deployment requirement.

The build stops at the first step that fails, so nothing is packaged after a failed test. The MLX fail-closed guardrail tests (`mac_app.test_mlx_guardrails`), the smoothed log-ratio AWB step guard tests (`mac_app.test_awb_guard`), the replay guard tests (`mac_app.test_loop`), the window closing tests (`mac_app.test_close`), the session coverage tests (`mac_app.test_session_quality`), the comparison trace tests (`mac_app.test_comparison`), the LAN selection tests (`mac_app.test_lan`), the cross-feature v4 interaction tests (`mac_app.test_v4_interactions`), the bounded offline soak and MLX timing gate (`mac_app.test_soak`, run inside `sandbox-exec` under `mac_app/offline.sb` with `.private/macpulse` denied), and the parity tests on your real weights (`mac_app.test_real_model_parity`) are all required. Missing weights fail the parity tests here instead of skipping them.

Run `.private/package/bin/python -m unittest macpulse.test_fixtures mac_app.test_mlx_guardrails mac_app.test_awb_guard mac_app.test_lan mac_app.test_app mac_app.test_pairing mac_app.test_comparison mac_app.test_camera_resume mac_app.test_camera_bridge mac_app.test_receiver mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality mac_app.test_v4_interactions mac_app.test_loop mac_app.test_close mac_app.test_portability mac_app.test_offline calibration.test_personal calibration.test_baseline calibration.test_consent` for public-CI synthetic and loopback tests (decoder invalidation, fail-closed guardrail, AWB step guard, and freeze recovery tests generate deterministic runtime-only synthetic GGUF and safetensors fixtures that production loaders reject by default; `PulseDecoder` locks `float32`-only execution with deterministic `cpu_float32` fallback, disables periodic Metal cache clearing during streaming, normalizes non-contiguous/negative-stride slices via `np.ascontiguousarray`, fails closed on non-finite inputs or scores, and runs the smoothed dual-scale log-channel-ratio AWB step guard `awb_coherent_v2_dual` inside `macpulse/features.py:resample` emitting allowlisted `"awb_step"` withhold reasons). To run them with no way off this Mac, use the [offline test sandbox](../docs/mac-camera-preflight.md#offline-test-sandbox). For a wider comparison of the real weights with the original v0.4 code, run `python -m macpulse.verify .private/macpulse` separately. It needs two more packages, so the build does not include it. `mac_app.test_soak` runs automatically in `Build.command` under `mac_app/offline.sb`, and can also be run by itself with `sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb .private/package/bin/python -m unittest mac_app.test_soak` (because its real-`QProcess` stall test uses wall-clock timing, run builds on a reasonably idle Mac). Pure offline LAN, camera-status, preflight and session-coverage tests also run without Qt or hardware via `python3.13 -m unittest mac_app.test_lan mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality` (see [mac-camera-preflight.md](../docs/mac-camera-preflight.md) for the Swift bridge status codes, Apple primary sources, LAN selection record, session coverage record, incremental stats benchmarks, Mac v4 + perf-gate integration record, MLX fail-closed guardrail record, Mac v4 unified integration record, smoothed AWB step guard integration record, and research-value-loop record). From `.private/v2`, run `dist/Pulse.app/Contents/MacOS/Pulse --check` to generate `pulse-synthetic.png`. It uses generated color patches with a fixed detector, exercises both real model loaders and the display, and never enumerates cameras. Neither permission prompts, physical camera behavior, device-to-device pairing nor accuracy on people are verified by these tests.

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
- **Performance & soak build gate (`research-value-loop`):** `Session` (`mac_app/session.py`) and `charts.draw()` (`mac_app/charts.py`) maintain Shewchuk exact-expansion incremental Watch/typed statistics, O(1) `typed_count()`, and lazy `latest_pair()` invalidation alongside v4 Comparison Trace, Multi-LAN, and Session Coverage (`21,156×` p50 / `8,521×` p99 summary speedup at 12-hour dense load with `8.68 / 9.32 ms` offscreen `Dashboard.grab()` paint including v4 coverage, `14.66 MiB` heap with Trace metadata, `170.4 ms` 12-hour Trace JSON export, and bit-exact parity with linear `math.fsum` and Trace JSON), while `mac_app/Build.command` runs `mac_app.test_soak` under `mac_app/offline.sb` (`-D PRIVATE="$(pwd -P)/.private/macpulse"`) before real-model parity and packaging. See [mac-camera-preflight.md](../docs/mac-camera-preflight.md#mac-v4--incremental-stats--sandboxed-soak-gate-integration-research-value-loop) for the combined v4 + perf-gate decision record, conflicts resolved, rivals, benchmarks, and limits. **Decision: integrated and kept.**
- **Production MLX fail-closed guardrails (`research-value-loop`):** `PulseDecoder` (`macpulse/decoder.py`) enforces `float32`-only execution, deterministic `cpu_float32` fallback, disabled streaming Metal cache clearing (`PERIODIC_CACHE_CLEAR = False`), `np.ascontiguousarray` normalization for non-contiguous/negative-stride inputs, and strict finite input/score fail-closed checks eliminating `12/24 -> 0/24` raw `NaN`/`Inf` false accepts while routing fail-closed frames cleanly to `SessionQualityTracker` (`non_finite_input`/`non_finite_score`) and allowlisted Trace export without corrupting `ExactIncrementalSession` stats. See [Production MLX decoder fail-closed guardrails](../docs/mac-camera-preflight.md#production-mlx-decoder-fail-closed-guardrails-item-397) and [Mac v4 unified release-candidate integration](../docs/mac-camera-preflight.md#mac-v4-unified-release-candidate-integration-research-value-loop).
- **Smoothed log-channel-ratio AWB step guard (`research-value-loop`):** `macpulse/features.py:resample` runs `detect_awb_step` (`awb_coherent_v2_dual`, O(T) stacked `np.cumsum` dual-scale `W=6,10` + `W_edge=3` with ramp cancellation, VFR-safe MAD noise-adaptive gating, and 3-of-3/2-of-3 multi-ROI sign coherence) immediately after `color_jump`, adding `+0.449 ms` p50 single-threaded CPU overhead (`0.459 ms` guard-only, `0.556 ms` full `resample`), eliminating periodic AWB hunting false accepts (`0/60` `0.0%` FAR) with `0.0%` false abstention on noisy clean pulse (`σ = 0.65–1.50`), VFR low-SNR, slow flushing ramps, single-ROI glitches, and existing clean fixtures, and routing `"awb_step"` cleanly to `SessionQualityTracker` (`QUALITY_ABSTENTION`), allowlisted Trace export, and `ExactIncrementalSession` without disturbing NaN/Inf fail-closed checks. See [Mac v4 smoothed log-channel-ratio AWB step guard integration](../docs/mac-camera-preflight.md#mac-v4-smoothed-log-channel-ratio-awb-step-guard-integration-research-value-loop).
- **Next decision:** The unified Mac v4 + AWB release candidate (`qxlsz/sprint-mac-v4-awb`) passed all strictly single-threaded offline verification gates: combined sandboxed synthetic suite (`236` run, `234` passed, `2` skipped across all 21 modules forward; `230` run, `228` passed, `2` skipped across 20 non-soak modules forward and reverse), focused `test_awb_guard` forward/reverse (`6/6`), focused `test_mlx_guardrails` forward/reverse (`8/8`), standalone sandboxed soak forward/reverse (`6/6`, peak RSS `340.2–340.4 MiB`), unsandboxed offline+portability (`19/19`), `test_real_model_parity` skip (`3/3`) and fail-loud (`3/3` errors when required), pure-stdlib (`107/107`), portability (`0` errors / `0` warnings), `compileall`, and `swiftc`. **Verdict: Go — keep `awb_coherent_v2_dual` integrated and proceed to one owner-local private `Build.command` rebuild** (with authorized `.private/macpulse/` weights) to run the wired MLX guardrail, AWB guard, sandboxed soak, real-model parity, and relocated portability gates on the real bundle, followed by uncontrolled-lighting real MacBook/USB/Continuity camera verification and the second-Mac checklist above.
