# Offline Mac camera preflight, v2 camera UX status, and Apple primary sources

This document describes the pure preflight module
[`mac_app/preflight.py`](../mac_app/preflight.py), its v2 camera UX state
controller [`mac_app/camera_status.py`](../mac_app/camera_status.py), the
updated Swift bridge contract in [`mac_app/Camera.swift`](../mac_app/Camera.swift)
and [`mac_app/native.py`](../mac_app/native.py), deterministic synthetic decoder
test fixtures ([`macpulse/fixtures.py`](../macpulse/fixtures.py),
[`macpulse/test_fixtures.py`](../macpulse/test_fixtures.py)) with separate
owner-local real-model parity tests
([`mac_app/test_real_model_parity.py`](../mac_app/test_real_model_parity.py)),
and the offline synthetic test suites
([`mac_app/test_preflight.py`](../mac_app/test_preflight.py),
[`mac_app/test_camera_status.py`](../mac_app/test_camera_status.py),
[`mac_app/test_camera_resume.py`](../mac_app/test_camera_resume.py),
[`mac_app/test_camera_bridge.py`](../mac_app/test_camera_bridge.py), and
[`mac_app/test_app.py`](../mac_app/test_app.py)).

## Design boundary

`mac_app/preflight.py` and `mac_app/camera_status.py` accept **pure injected
states only** and import only Python standard-library modules (`dataclasses`,
`enum`, `typing`). They never call `AVFoundation`, `ctypes`, `subprocess`,
`platform`, `os`, `sys`, `PySide6`, or any hardware/camera enumeration or
permission-request API.

In the v2 desktop app (`mac_app/app.py`, `mac_app/capture.py`,
`mac_app/charts.py`), launch performs zero camera discovery and zero permission
prompts. Only explicit **Refresh** calls non-prompting `native.discover()` and
`native.auth_status()`, and only explicit **I consent · Start** triggers capture
or the one-time `AVCaptureDevice.requestAccess(for: .video)` prompt.

Run the offline verification suite and Swift typecheck/compile checks from the
repository root (no camera access, no prompting, no package rebuild):

```sh
python3.13 -m unittest mac_app.test_preflight mac_app.test_camera_status
QT_QPA_PLATFORM=offscreen <venv>/bin/python -m unittest macpulse.test_fixtures mac_app.test_app mac_app.test_pairing mac_app.test_camera_resume mac_app.test_camera_bridge mac_app.test_receiver mac_app.test_preflight mac_app.test_camera_status mac_app.test_loop mac_app.test_portability mac_app.test_offline calibration.test_baseline calibration.test_personal calibration.test_consent
python3.13 -m mac_app.portability --source .
python3.13 -m compileall -q macpulse mac_app calibration
swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift
swiftc -O -parse-as-library -emit-object -target arm64-apple-macos15.0 -o /dev/null mac_app/Camera.swift
```

## Permission state machine

`transition_permission(state, event, *, synced_status=None)` models macOS
`AVAuthorizationStatus` alongside two application-level flags that affect real
Mac camera recovery: explicit per-session consent (`user_consented`) and
post-Settings relaunch state (`relaunch_required`).

| State / Condition | Readiness | Can prompt (`requestAccess`) | Can open camera | Next step |
| --- | --- | --- | --- | --- |
| `not_determined`, `user_consented=False` | `needs_action` | No | No | Wait for explicit user consent (`I consent · Start`) before prompting. |
| `not_determined`, `user_consented=True` | `needs_action` | Yes (unless compatibility blocked) | No | Trigger one-time `AVCaptureDevice.requestAccess(for: .video)`. |
| `authorized`, `relaunch_required=True` | `needs_action` | No | No | Quit and reopen `Pulse` (or host `Terminal`/`Python` for source runs). |
| `authorized`, `relaunch_required=False`, `user_consented=False` | `needs_action` | No | No | Wait for explicit per-session consent before opening camera. |
| `authorized`, `relaunch_required=False`, `user_consented=True` | `ready` (if compat & selected camera ready) | No | Yes | Open selected camera (no audio input). |
| `denied` | `needs_action` | No | No | Open **System Settings → Privacy & Security → Camera**, enable `Pulse` (or host app for source runs), quit and reopen. |
| `restricted` | `blocked` | No | No | Blocked by Screen Time, parental controls, or MDM; cannot prompt or toggle in System Settings. |
| `unknown` | `blocked` | No | No | Fail closed on unrecognized status. |

Key transition invariants verified by `mac_app/test_preflight.py`:

1. `REQUEST_GRANTED` and `REQUEST_DENIED` are rejected unless
   `status == not_determined` **and** `user_consented == True`.
2. `SYSTEM_SETTINGS_ALLOWED` from `denied` sets `status = authorized` and
   `relaunch_required = True`; `APP_RELAUNCHED` clears `relaunch_required` and
   resets `user_consented = False` so fresh session consent is required.
3. `RESTRICTED` rejects prompt and System Settings toggle events until an
   administrative `RESTRICTION_REMOVED` event transitions out of `restricted`.
4. **Swift bridge and v2 UX integration (`Camera.swift`, `native.py`,
   `camera_status.py`, `capture.py`, `app.py`, `charts.py`)**:
   - `pulse_auth_status()` performs a non-prompting read of
     `AVCaptureDevice.authorizationStatus(for: .video)`: `0` (`.notDetermined`),
     `1` (`.authorized`), `-2` (`.denied`), `-3` (`.restricted`), `-5`
     (`@unknown default`). Legacy `Camera.dylib` builds without
     `pulse_auth_status` safely return `None` in `native.auth_status()`.
   - `pulse_open(uid)` checks authorization before creating any capture input
     and returns distinct codes: `1` (running), `-1` (device unavailable /
     session configuration failed), `-2` (`.denied`), `-3` (`.restricted`),
     `-4` (`.notDetermined` / prompt still pending), `-5` (`@unknown default`).
   - **Permission pending**: When `status == not_determined` and the user clicks
     **I consent · Start** (or when `capture.py` emits
     `{"permission": "pending"}` right before `requestAccess`), `Dashboard`
     displays **Permission pending** with prompt guidance (noting no microphone
     access is requested), distinguishes a 45-second prompt timeout from a
     normal camera timeout, and transitions via `REQUEST_GRANTED` on the first
     delivered frame.
   - **Denied vs. restricted**: `.denied` (`-2`) shows **Permission denied** and
     directs the user to **System Settings → Privacy & Security → Camera** for
     `Pulse` (or `Terminal or Python` for source runs) followed by quit and
     reopen. `.restricted` (`-3`) shows **Camera restricted** (Screen Time,
     parental controls, or MDM policy) without claiming the user can toggle it
     in System Settings, and rejects `SYSTEM_SETTINGS_ALLOWED` transitions.
   - **Restart guidance**: Transitioning from `denied` to `authorized` while
     running (via `SYSTEM_SETTINGS_ALLOWED` or **Refresh** syncing `1`) sets
     `relaunch_required = True`, displays **Restart required** with explicit
     quit-and-reopen instructions, and disables/blocks **Start** until
     `APP_RELAUNCHED` clears `relaunch_required` and resets session consent.
   - **Freeze and resume protections (`Camera.swift`, `native.py`,
     `capture.py`, `session.py`, `app.py`)**:
     - `Camera.swift` preserves `captureOutput` PTS monotonicity / `0.55` s
       discontinuity detection (`-2`) and adds session `generation` +
       `activeOutput` isolation and full input/output/observer teardown on
       `pulse_close` and reopen; observes
       `AVCaptureSession.wasInterruptedNotification`,
       `AVCaptureSession.runtimeErrorNotification`, and
       `AVCaptureDevice.wasDisconnectedNotification`, checks
       `device.isSuspended` (returning `-3` / `READ_INTERRUPTED`), checks
       wall-clock vs `systemUptime` offset drift (`> 1.0` s) to catch macOS
       sleep where uptime pauses, rejects stale buffered frame ages (`< 0` or
       `> 0.55` s), and calls `session.stopRunning()` on any interruption,
       disconnect, or discontinuity so AVFoundation cannot silently resume.
     - `native.py` preserves all negative `pulse_read` return codes (`-1`
       disconnect, `-2` discontinuity, `-3` interrupted) and rejects stale or
       non-finite frame ages (`> 0.55` s / `< 0`) and invalid frame dimensions.
     - `capture.py` immediately stops, releases the camera, resets the decoder,
       and emits a terminal error on wall-clock-vs-monotonic jumps (`> 1.0` s,
       flagged `clock_discontinuity: true`), non-monotonic or `> 0.55` s frame
       timestamp gaps, or decoder `"gap"` status—never silently continuing into
       post-gap frames.
     - `app.py` and `session.py` prevent pre-gap readings, silent restart, and
       mixed-session training: `accept()` ignores callbacks when stopped,
       rejects pre-start frames (`t < started`), stops on `"gap"`, and only
       passes newly appended windows (`Session.append() -> Window | None`) to
       `PersonalCalibration.observe()`; `Qt.ApplicationSuspended` and wall-clock
       discontinuities pause `PersonalCalibration` and require fresh explicit
       start; `closeEvent()` stops the watchdog timer and disconnects
       `applicationStateChanged`; `find()` preserves the user's selected camera
       when still present, never silently falls back to a different camera when
       the selected/session camera disappears (including across `[]` reconnects),
       and explicit device reselection blocks mixed-device session starts until
       `Reset` while pausing `PersonalCalibration` to prevent cross-device
       training.
     - The [exact replay guard](../mac_app/LOOP.md) adds a `stale` status, which
       clears the display and shows the same guidance as a freeze.

## Hardware, OS, and bundle compatibility gates

Matches the existing build constraints in `mac_app/Pulse.spec`,
`mac_app/Build.command`, and `macpulse/DECODER.md`:

- **Apple Silicon (`arm64`)**: Intel (`x86_64`) and Rosetta 2 translation are
  blocked with distinct guidance (`unsupported_architecture` vs
  `rosetta_translation`).
- **macOS version**: Requires `>= 15.0` (`LSMinimumSystemVersion: 15.0` and
  `swiftc -target arm64-apple-macos15.0`). Malformed or missing versions fail
  closed (`macos_version_unknown`). Notes that macOS versions prior to `14.0`
  also lack `.external` and `.continuityCamera` device types.
- **Metal GPU & native bridge**: Missing Metal (`metal_unavailable`) or missing
  `Camera.dylib` (`camera_bridge_missing`) blocks capture and prompting.
- **Bundle metadata vs source run**:
  - Bundled `Pulse.app` requires `NSCameraUsageDescription` (blocker if absent,
    since macOS terminates apps checking/requesting camera access without it)
    and checks `NSCameraUseContinuityCameraDeviceType` (warning if absent).
  - Source runs emit an `info` finding attributing macOS TCC camera permissions
    to the launching host app (e.g., `Terminal` or `Python`).

## Camera-choice guidance: built-in, USB, and Continuity

| Camera option | AVFoundation `DeviceType` | Primary operational strengths | Key constraints and rPPG caveats |
| --- | --- | --- | --- |
| **Built-in Mac camera** | `.builtInWideAngleCamera` | Zero cabling on MacBook / iMac; compatible with iPhone Watch live relay. | Unavailable on Mac Studio / Mac mini / Mac Pro; clamshell mode suspends capture; disable macOS Video Effects. |
| **USB external camera** | `.external` (macOS 14.0+) | Wired stability; works on desktop Macs; frees iPhone for Watch live relay. | Apple silicon laptops may require approving new USB accessories; legacy DAL plugins stopped working in macOS 14.1+ (use UVC or CoreMediaIO Camera Extensions). |
| **Continuity Camera (iPhone)** | `.continuityCamera` (macOS 14.0+ / iOS 17.0+; Continuity introduced macOS 13 / iOS 16) | High-quality rear camera for Mac Studio / Mac mini when no USB webcam is present; supports USB tethering (charges phone) or wireless. | Requires iPhone XR+, same Apple Account with 2FA, Continuity Camera enabled, locked & stably mounted with rear cameras facing user; wireless requires Wi-Fi + Bluetooth, proximity (~10 m), and **no** Personal Hotspot or Mac Internet Sharing; USB requires tapping **Trust** on iPhone. **Watch conflict:** a locked iPhone acting as Continuity Camera cannot simultaneously run foreground Watch Reference live relay—use manual entry, post-stop CSV, or a separate camera. |

Across all camera types, `preflight.py` warns when injected state reports active
macOS Video Effects (`Center Stage`, `Portrait`, `Studio Light`, `Reactions`,
`Desk View`), since automated panning, blurring, or relighting can disturb the
forehead/cheek RGB sampling used by rPPG. Camera ranking reflects connection and
workflow stability only—it makes **no claim** about pulse accuracy on people.

## Apple primary sources

Every source ID emitted by `mac_app/preflight.py` resolves in `APPLE_SOURCES` to
one of these primary Apple documents:

| Source ID | Apple Primary Document | Scope Verified |
| --- | --- | --- |
| `av_auth_status` | [AVAuthorizationStatus](https://developer.apple.com/documentation/avfoundation/avauthorizationstatus) | Four authorization cases (`notDetermined`, `restricted`, `denied`, `authorized`), macOS 10.14+. |
| `av_auth_for_media` | [AVCaptureDevice.authorizationStatus(for:)](https://developer.apple.com/documentation/avfoundation/avcapturedevice/authorizationstatus(for:)) | Non-prompting read of current capture authorization state. |
| `av_request_access` | [AVCaptureDevice.requestAccess(for:completionHandler:)](https://developer.apple.com/documentation/avfoundation/avcapturedevice/requestaccess(for:completionhandler:)) | One-time prompt behavior from `notDetermined`. |
| `av_auth_request_macos` | [Requesting authorization for media capture on macOS](https://developer.apple.com/documentation/avfoundation/requesting-authorization-for-media-capture-on-macos) | macOS camera authorization lifecycle and `Info.plist` crash behavior when omitted. |
| `plist_camera_usage` | [NSCameraUsageDescription](https://developer.apple.com/documentation/bundleresources/information-property-list/nscamerausagedescription) | Mandatory `Info.plist` camera usage description string. |
| `av_device_builtin` | [AVCaptureDevice.DeviceType.builtInWideAngleCamera](https://developer.apple.com/documentation/avfoundation/avcapturedevice/devicetype/builtinwideanglecamera) | Built-in wide-angle camera discovery constant. |
| `av_device_external` | [AVCaptureDevice.DeviceType.external](https://developer.apple.com/documentation/avfoundation/avcapturedevice/devicetype/external) | External/USB camera discovery constant (macOS 14.0+, replacing deprecated `externalUnknown`). |
| `av_device_continuity` | [AVCaptureDevice.DeviceType.continuityCamera](https://developer.apple.com/documentation/avfoundation/avcapturedevice/devicetype/continuitycamera) | Dedicated Continuity Camera discovery constant (macOS 14.0+ / iOS 17.0+) and `NSCameraUseContinuityCameraDeviceType` opt-in. |
| `av_supporting_continuity` | [Supporting Continuity Camera in your macOS app](https://developer.apple.com/documentation/avfoundation/supporting-continuity-camera-in-your-macos-app) | macOS Continuity Camera discovery, opt-in key, and video effects guidance. |
| `support_camera_privacy` | [Control access to the camera on Mac](https://support.apple.com/guide/mac-help/mchlf6d108da/mac) | **System Settings → Privacy & Security → Camera** toggle, quit-and-reopen prompt, and hardware privacy indicator. |
| `support_apple_silicon` | [Mac computers with Apple silicon](https://support.apple.com/en-us/116943) | Apple silicon (arm64) Mac identification. |
| `support_continuity_camera` | [Continuity Camera: Use iPhone as a webcam for Mac](https://support.apple.com/en-us/102546) | Requirements (macOS 13+, iOS 16+, iPhone XR+, same Apple Account with 2FA, Wi-Fi/Bluetooth, proximity, Personal Hotspot / Internet Sharing conflict, locked/mounted rear camera, USB cable + Trust, Video Effects). |
| `support_allow_accessories` | [Allow accessories to connect to your Mac](https://support.apple.com/en-us/102282) | Apple silicon Mac laptop USB/Thunderbolt accessory approval settings (**Privacy & Security → Security → Allow accessories to connect**). |
| `support_legacy_camera` | [If you can't use your camera or video output device after updating to macOS Sonoma 14.1](https://support.apple.com/en-us/108387) | Removal of legacy DAL camera plugins in macOS 14.1+ in favor of CoreMediaIO Camera Extensions that preserve the green camera indicator. |

## Research-value-loop record

- **Closest alternative**:
  - *Camera preflight & v2 UX*: Keeping `preflight.py` standalone with ad hoc
    post-failure strings in `capture.py` / `app.py` (which collapse `.denied`
    and `.restricted` into `-2`, show generic `"Starting"` / `"Hold still"`
    while the macOS camera prompt is blocking, and lack post-Settings restart
    gating), or calling `AVCaptureDevice` directly inside `Dashboard` widgets at
    launch (which breaks no-discovery-before-refresh and
    no-request-before-consent invariants and prevents deterministic offline
    testing).
  - *Public CI decoder weight dependencies*: (a) Skipping
    `test_decoder_invalidations` and `test_freeze_noise_recovery_and_clock` in
    public CI whenever `.private/macpulse/model.*` are absent (leaves real
    `PulseDecoder` invalidation, freeze/noise detection, recovery, and MLX Metal
    execution untested in public CI); (b) mocking `PulseDecoder.rank()` /
    `estimate()` (bypasses real safetensors/GGUF container loading and Metal GPU
    execution); or (c) adding an `allow_synthetic` flag or environment variable
    bypass inside `macpulse/weights.py` (weakens production weight-integrity
    guarantees). Instead, `macpulse/fixtures.py` deterministically generates
    valid canonical safetensors and GGUF v3 test fixtures on the fly in
    temporary directories using a tiny analytic non-learned ranker (`w[0]=0.5`,
    `w[4]=0.5`), a disjoint architecture (`mirrxor_pulse_synthetic_fixture`),
    explicit `fixture_only`/`not_for_production` metadata, and disjoint SHA-256
    digests—loaded only via explicit keyword-only
    `PulseDecoder(path, weight_loader=load_synthetic_weights)` while leaving
    `macpulse/weights.py` completely unchanged and keeping owner-local
    real-model parity separate in `mac_app/test_real_model_parity.py` and
    `macpulse/verify.py`.
  - *Camera resume, sleep/wake, disconnect/reconnect, clock-jump, delayed-callback,
    and device-reselection resilience*: (a) Auto-restarting `AVCaptureSession`
    or `QProcess` on wake/reconnect/Refresh (violates explicit per-session
    consent and risks silently resuming capture when the user is no longer
    alone or ready); (b) relying solely on `PulseDecoder`'s internal 20 s
    invalidation while letting `capture.py`, `Camera.swift`, `Session`, and
    `PersonalCalibration` continue across sleep/wake, wall-clock jumps,
    disconnects, or camera swaps (reproduced 9 concrete failures: `capture.run`
    continuing past >0.55 s timestamp gaps, `native.Camera.read` accepting
    5 s stale buffered frames and dropping negative codes, `find()` clobbering
    user-selected cameras and silently switching to another camera on
    disconnect, non-monotonic `Session.append()` re-observing the previous
    pre-gap window and destroying `PersonalCalibration`, delayed `accept()`
    mutating UI/session while stopped, `ApplicationSuspended` leaving
    `PersonalCalibration` active, stale `consume_labels` `QTimer.singleShot`
    callbacks firing on a later session's label queue, and camera swaps mixing
    two devices into one `Session` and `PersonalCalibration` profile); or (c)
    triggering real macOS sleep/wake or `pmset` power changes during tests
    (unsafe and non-deterministic). Instead, we fail closed and stop at every
    boundary (`Camera.swift`, `native.py`, `capture.py`, `session.py`,
    `app.py`), require explicit consent + fresh 20 s window on restart, and
    guard callbacks and device/profile bindings with generation tokens and
    explicit device UIDs.
- **Decisive test**:
  1. *Completed offline (isolated temporary Python 3.13 venv built strictly
     from local cached pip wheels with `--no-index`, no private model files,
     no system power changes, mocked camera/permissions/bridge/QProcess before
     `Dashboard()` init, `QT_QPA_PLATFORM=offscreen`, MLX Metal
     `Device(gpu, 0)`)*:
     - Full public CI suite passes **86/86** (`0` failures, `0` errors, `0`
       skips) in both forward and reverse module order across
       `macpulse.test_fixtures` (**10/10**), `mac_app.test_app` (**16/16**),
       `mac_app.test_camera_resume` (**10/10**: native read code preservation
       and stale-age/invalid-dimension rejection; `capture.run` synthetic 30-min
       sleep/wake wall-clock jump with real synthetic `PulseDecoder` on MLX
       Metal; `READ_INTERRUPTED` / disconnect / discontinuity stop & decoder
       reset; forward/equal/backward/NaN timestamp discontinuity immediate stop
       with no silent restart; real `PulseDecoder` GGUF + safetensors gap
       requiring full fresh 20 s with zero pre-gap readings; real offscreen Qt
       `Dashboard` `ApplicationSuspended` -> `ApplicationActive` clearing
       session/outputs/receiver and pausing `PersonalCalibration` with no silent
       restart; delayed old `proc1` stdout/finished/error callbacks, delayed
       stopped `accept()`, pre-start frames, truncated JSON, stale
       `consume_labels` `QTimer.singleShot` callbacks across reset/re-import,
       and post-close timer/signal cleanup; mid-capture disconnect + two-step
       unplug/reconnect Refresh with no silent restart; forward/backward
       wall-clock discontinuities, worker `clock_discontinuity`, non-monotonic
       `Session.append()` no-duplicate-observe guard, and `"gap"` stop; and
       device reselection preserving selected camera on Refresh, blocking silent
       fallback on disconnect, blocking mixed-device `Session` starts until
       `Reset`, and pausing `PersonalCalibration` so zero cross-device rows mix
       into SQLite training data), `mac_app.test_receiver` (**3/3** real
       `cryptography` TLS loopback), `mac_app.test_preflight` (**18/18**),
       `mac_app.test_camera_status` (**13/13**, including Swift contract checks
       for interruption/disconnect/suspend/wall-clock/generation guards and
       `READ_INTERRUPTED = -3`), and `calibration` (**16/16**).
     - Separate real-model parity module `mac_app.test_real_model_parity` skips
       cleanly (**3/3 skipped**) when owner-local
       `.private/macpulse/model.{gguf,safetensors}` are absent, fails loudly
       under `MIRRXOR_REQUIRE_REAL_MODELS=1`, and raises `ValueError` if pointed
       at synthetic fixtures renamed to `model.{gguf,safetensors}`.
     - Pure-stdlib run (`python3.13 -m unittest mac_app.test_preflight mac_app.test_camera_status calibration.test_baseline calibration.test_personal`)
       passes **47/47**.
     - `compileall -q macpulse mac_app calibration` compiles all modules cleanly.
     - `swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift`
       and `swiftc -O -parse-as-library -emit-object -target arm64-apple-macos15.0 -o /dev/null mac_app/Camera.swift`
       typecheck and compile `Camera.swift` for arm64 macOS 15+ without
       executing or accessing any camera (verifying macOS 15 availability of
       `AVCaptureDevice.isSuspended`,
       `AVCaptureSession.wasInterruptedNotification`,
       `AVCaptureSession.runtimeErrorNotification`, and
       `AVCaptureDevice.wasDisconnectedNotification`).
  2. *Next on-device gate (not run here)*: On an Apple Silicon Mac (macOS 15+)
     with owner-local frozen `.private/macpulse/model.{safetensors,gguf}`, run
     explicit real-model parity (`python -m macpulse.verify .private/macpulse`
     and `MIRRXOR_REQUIRE_REAL_MODELS=1 python -m unittest mac_app.test_real_model_parity`),
     rebuild `Camera.dylib` and the private `Pulse.app` bundle locally via
     `mac_app/Build.command`, run the packaged Qt suite and `Pulse --check`,
     then verify live macOS behavior: TCC flows (`Permission pending`, Deny ->
     System Settings -> `Restart required` -> relaunch, `.restricted`), real
     clamshell/sleep-wake and Continuity Camera lock/unlock interruption (`-3`),
     and physical USB unplug/replug + device swap without silent restart or
     mixed-session training.
- **Limits**:
  - Synthetic fixture weights (`w[0]=0.5, w[4]=0.5` analytic spectral selector)
    validate container parsing, MLX Metal execution, ROI resampling, and
    decoder invalidation/freeze/gap/recovery mechanics only—they carry **no**
    trained Pulse v0.4 parameters and do not prove real-model accuracy,
    gate-boundary tie-breaking, or frozen GGUF-vs-safetensors parity (those
    remain separately verified by owner-local `macpulse/verify.py` and
    `mac_app/test_real_model_parity.py`).
  - Offline verification uses synthetic fixtures, injected clocks/events, and
    mocked camera/permissions/bridge/QProcess only; it never opens a camera,
    enumerates hardware, triggers `requestAccess`, triggers real macOS power
    state transitions, executes compiled `Camera.dylib` against live
    `AVCaptureSession` notifications, reads private model weights, distributes
    model files, or rebuilds/signs `.private/Camera.dylib` or `Pulse.app`.
  - Wall-clock discontinuity detection uses a `1.0` s drift threshold between
    UTC wall time and monotonic uptime (sub-second NTP slewing is intentionally
    tolerated); live driver-specific quirks during real macOS sleep/wake,
    Continuity Camera reconnection latency, ad hoc code-signing TCC identity
    persistence across rebuilds, and rPPG accuracy on people remain unverified
    until the on-device gate runs.

## Integration record

29 December 2026, `qxlsz/sprint-mac-integration`. Added to 4a3c5fd: the exact replay
guard (78abd65), the portability gate (bcde81c, 59c9df0), the consent fixes (86fce4b,
6489be3) and provisional Watch pairs (11621e8). Personalize is then
[paused](webcam-learning.md#mac-matching-review). Test counts in the record above are
from before this work.

- **Claim and gap.** Each part passed on its own branch. None had run with the others,
  and Git only reports text that overlaps.
- **Closest alternative.** Merge the text, then run each branch's own tests. Five
  plausible wrong merges show where that falls short. In the two it missed, the
  wording had moved to `camera_status.py` after the other branch split off.

  | Wrong merge | Branches' own tests | With the tests added here |
  | --- | --- | --- |
  | Replay guidance lost | Missed | Caught |
  | Note that pairs are provisional lost | Missed | Caught |
  | Camera permission no longer gates Start | Caught | Caught |
  | `@rpath` install name lost | Caught | Caught |
  | Guard tests patch a loader this branch no longer looks up | Caught | Caught |

- **Decisive test.** `mac_app.test_loop.WorkerToDashboard` runs the real capture loop
  into the real offscreen dashboard, on Metal, with each synthetic model format. It
  starts at the first camera prompt and uses a temporary profile. A replay has to clear
  the screen within 0.55 seconds and store nothing, and the next reading may use only
  new frames. Removing the guard, its status, its guidance, the prompt handling or the
  decoder reset makes it fail.
- **Result.** All 132 synthetic tests pass, forwards and backwards. That includes the
  two decoder tests that used to need private weights. The 21 replay streams in
  [LOOP.md](../mac_app/LOOP.md) pass, and all 21 fail without the guard. The source gate
  reports no errors or warnings, and the Swift bridge compiles. `Pulse --check` passes
  from source with synthetic weights in a temporary copy. The three real-model parity
  tests stay separate and skip without private weights.
- **Limits.**
  - Synthetic input and cached packages only. The tests ran in a sandbox that denied
    the camera, microphone, private folders and outside connections. It did not yet
    block name lookups. The [corrected rules](#offline-test-sandbox) do.
  - The app was not rebuilt or signed. Existing copies have none of these changes.
  - The gate reads a fixed list of seven files, chosen on a branch without
    `camera_status.py` and `preflight.py`. A separate scan of all 17 bundled modules found
    no host paths.
- **Next decision.** Whether to rebuild once on the owner's Mac with the real weights.
  That runs the real-model parity tests, then the relocated gate and `Pulse --check` on
  the real bundle.

## Camera interruption review

65101e6 stops the camera after sleep, a clock change, a gap in the frames, or an unplugged
or interrupted camera. It is ported here with the replay guard, build checks, consent and
provisional pairing kept. Its label queue code is left out, because that queue is gone.
The review changed three things.

- **False stops.** The Swift reader read the clock and then waited for the lock. A frame
  that arrived in between seemed to come from the future. That counted as a time jump and
  stopped the camera. With synthetic frames it happened 88 times in about 375,000. At 30
  frames a second that is about once every two and a half minutes. The clock is now read
  after taking the lock. Under the same load, 185,000 frames gave no false stop.
- **Sleep.** After sleep, the app told people to check time synchronization. It did not
  say that the next Start clears the session, along with any pairs not yet exported. One
  message now covers sleep and clock changes and says to export first.
- **Another camera.** The note offered "Export pairs or Reset", but only Reset lets a
  different camera start. The note now says so.

- **Closest alternative.** Keep the original Swift checks, which look for certain lines in
  the source. They passed with the false stops in place, and that commit's tests missed
  five of the seven Swift mistakes we tried.
- **Decisive test.** `mac_app/test_camera_bridge.py` compiles `Camera.swift` unchanged,
  next to stand-ins for the camera classes and the clock. It then runs it with the real
  worker and dashboard. Nine kinds of interruption have to give the same reason in Swift
  and in Python, and the worker may not read again after any of them. The camera may start
  again only when Start is pressed, and the next reading may use only new frames. That was
  checked with both model formats. It caught all 13 mistakes we tried in the Swift, worker
  and dashboard code.
- **Limits.** The stand-ins do what we expect of the camera classes, which real hardware
  might not. Sleep, a closed lid, Continuity Camera and unplugging still need a person with
  a camera. So does stopping the session from inside one of Apple's own notifications.

## Required build checks

`mac_app/Build.command` stops at the first step that fails. Two checks were missing. Both
now have to pass before anything is compiled or packaged.

- **Replay guard.** `mac_app.test_loop` was not part of the build. With the guard removed,
  the build's other 102 tests still passed.
- **Real weights.** Up to ca2207b the build ran decoder tests on the real weights. 4a3c5fd
  moved them to `mac_app.test_real_model_parity` and the build did not follow, so it tested
  only synthetic weights before packaging. Adding the module alone would not have fixed
  that. Its tests skip when weights are missing, and a skip counts as success. The build
  now makes missing weights a failure, and fixes the folder to the one it packages.
- **Closest alternative.** Rely on `Pulse --check`, which loads both real models. It runs
  only once the app is built, and never compares the scores of the two formats.
- **Decisive test.** `test_build_command_stops_at_the_first_failed_step` runs the whole
  script with a stand-in for every tool and fails each of the 11 steps in turn. Nothing
  after a failed step may run. The real tests were then run inside the real script, with
  every other tool still replaced. Removing the guard stopped it at `mac_app.test_loop`.
  Synthetic weights stopped it at the parity tests.
- **Limits.** The real weights were not available here, so the parity step has never been
  seen to pass inside the build.

## Offline test sandbox

[`mac_app/offline.sb`](../mac_app/offline.sb) runs tests with the camera, the microphone and
the private folder closed, and no way off this Mac except loopback.

```sh
HOME="$(mktemp -d)" QT_QPA_PLATFORM=offscreen sandbox-exec -D PRIVATE="$(pwd -P)/.private" \
  -f mac_app/offline.sb <venv>/bin/python -m unittest mac_app.test_app mac_app.test_loop
```

**What was wrong.** The first rule was `(allow network* (local ip "localhost:*"))`. While
it was being tried out, it let one empty connection through to an outside address. It
judges a connection by its local address. There `0.0.0.0` counts as `localhost`, and that
is the address of every socket that has not connected yet.

**What changed.** Connections are now judged by destination. Name lookups are closed too,
because a system service sends those queries itself. `(deny network*)` covers that
service's Unix socket but not its Mach port, so the port has its own rule.

**How it is checked.** `mac_app/test_offline.py` uses loopback, a temporary Unix socket and
permission queries, and no outside address. It allows one loopback port and requires a
second one to be refused. That port stands in for the rest of the network. Putting the
first rule back opens it again.

**Limits.** This catches mistakes in our own tests. It does not contain hostile code, since
a process can still ask other apps and services to act for it. A test could also listen on
every network interface, for the same `0.0.0.0` reason. A sandbox cannot start another
one, so `test_offline` skips when it is already inside.
