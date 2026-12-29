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
QT_QPA_PLATFORM=offscreen <venv>/bin/python -m unittest macpulse.test_fixtures mac_app.test_app mac_app.test_pairing mac_app.test_camera_resume mac_app.test_camera_bridge mac_app.test_receiver mac_app.test_preflight mac_app.test_camera_status mac_app.test_loop mac_app.test_close mac_app.test_portability mac_app.test_offline calibration.test_baseline calibration.test_personal calibration.test_consent
# Long sessions, memory and timing. Depends on the machine, so run it by itself.
QT_QPA_PLATFORM=offscreen <venv>/bin/python -m unittest mac_app.test_soak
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

`mac_app/Build.command` stops at the first step that fails. These checks were missing, and
now have to pass before anything is compiled or packaged.

- **Replay guard.** `mac_app.test_loop` was not part of the build. With the guard removed,
  the build's other 102 tests still passed.
- **Real weights.** Up to ca2207b the build ran decoder tests on the real weights. 4a3c5fd
  moved them to `mac_app.test_real_model_parity` and the build did not follow, so it tested
  only synthetic weights before packaging. Adding the module alone would not have fixed
  that. Its tests skip when weights are missing, and a skip counts as success. The build
  now makes missing weights a failure, and fixes the folder to the one it packages.
- **Closing.** `mac_app.test_close` checks that a closed window ends everything it started.
  See [Closing the window](#closing-the-window).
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

## Closing the window

f402f62 found closed dashboards still in memory with their timers running. 65101e6 had
already fixed that on this branch. What f402f62 adds here is a window that can be closed
twice, and the soak tests below. The review found three more problems.

- **Crash.** The callbacks of a capture held the closed dashboard, which owned the process
  they belonged to. Deleting that process could delete the dashboard, and then the process
  a second time. Python crashed if nothing else held the dashboard. The app does hold it
  until it quits, but only by chance. The callbacks now hold it weakly.
- **Leak after opting in.** The Time Machine helper held the dashboard the same way. This
  could not happen yet, because Personalize is paused.
- **Start after closing.** A late click could still start the camera, with no window, timer
  or hide check left to stop it. Start and Refresh now do nothing after closing.

- **Closest alternative.** Run all of `mac_app.test_soak` in the build, which f402f62 left
  open. It has limits on memory, paint time and total time, so a busy Mac could fail it
  for no good reason. It stays out of the build.
- **Decisive test.** `mac_app.test_close` gives the same answer on any Mac, and the build
  requires it. It closes a dashboard in seven situations, one of them during a capture in a
  real child process, and each has to be released. Then it sends every callback that can
  still arrive, and nothing may change. `mac_app.test_camera_bridge` closes the window
  while the real worker is still sending, with both model formats. The close test caught
  all eight mistakes we tried.
- **Limits.** Qt ran offscreen with stand-ins for the camera. Nobody has yet closed the
  window during a real capture with these changes.

## Offline soak, GUI stall, and MLX timing record

Recorded on its own branch, before the changes above. The close test it names has moved to
`mac_app.test_close`.

29 December 2026, `qxlsz/sprint-mlx-soak` (based on `84c4340`). Bounded offline
accelerated multi-hour session accounting, GUI stall vs. stable delivery comparisons,
and short real MLX Metal timing/memory runs using only the deterministic synthetic
fixtures from `84c4340`, cached Python 3.13 wheels (`--no-index`, no live network),
mocked camera/permissions before `Dashboard()` init, and explicit single-process RSS
(768 MiB) and runtime (90 s) caps.

- **Claim and gap.** Short 20–60 s unit tests on `84c4340` did not quantify multi-hour
  in-memory session growth (`Session.windows`, `pairs`, `overlap`, `disputed`),
  bounded queue/history churn (`RepeatGuard.seen`, `Receiver._queue`,
  `PulseDecoder.batch`/`green`/`activity`), MLX Metal cache/active memory stability
  over repeated evaluations, stop/reset/close reclamation, or how GUI event-loop
  stalls compare with steady 30 fps frame delivery.
- **Closest alternative.**
  1. *Short unit tests plus manual inspection of `reset()`/`stop()`*: misses PySide6
     signal-closure retention (`Dashboard.closeEvent`), linear `Session.stats()` paint
     scaling under multi-hour dense Watch pairing, and real `QProcess` pipe backpressure
     behavior across sub-threshold vs. over-threshold GUI stalls.
  2. *Unbounded wall-clock multi-hour live camera soak*: violates offline/no-camera
     constraints, risks unbounded RSS/runtime on CI hosts, and cannot deterministically
     isolate GUI stalls from hardware cadence jitter.
  3. *Broad refactors of `Session` / `charts.py` (capping window history or rewriting
     stats)*: would alter documented full-session CSV export/metrics semantics without
     evidence of a retention bug. Instead, fixes were strictly isolated to the single
     tested retention issue found in `Dashboard.closeEvent` / `Dashboard.__init__`.
- **Decisive test.** `mac_app/test_soak.py` (6 tests, ~8 s wall time, peak RSS
  ~336 MiB < 768 MiB cap, mocked `native.bridge`/`discover`/`auth_status`/`Camera`
  before `Dashboard()` init):
  - `DashboardCloseRetentionTests.test_closed_dashboards_stop_timers_detach_app_state_and_collect`:
    fails on unmodified `84c4340` (`10/10` closed `Dashboard` widgets retained,
    `10/10` 100 ms `QTimer`s still active after `close()`, and closed widgets still
    handling `QApplication.applicationStateChanged`), and passes after the isolated fix
    (`0/10` retained, `0/10` active timers, `applicationStateChanged` detached, zero
    `RuntimeWarning` on double `close()`).
  - `AcceleratedMultiHourSessionSoakTests`: drives 8-hour (28,800-window) session
    accounting with Watch pairing, disputes, typed entries, offscreen `ui.grab()` paint,
    `stop()`/`reset()`/`hide()` verification, plus 1-hour (108,000-frame) `RepeatGuard`
    churn and `Receiver._queue` `maxlen=4096` / `close()` cleanup.
  - `GuiStallVsStableDeliveryTests`: compares stable 30 fps 640×480 delivery against
    sub-threshold (250–400 ms) and over-threshold (650 ms) GUI stalls across both
    synthetic wire bursts and a real `QProcess` child over an OS pipe, verifying
    `QProcess` collection after `DeferredDelete`.
  - `RealMlxTimingAndMemoryTests`: streams 1,800 unique synthetic frames (41 real MLX
    Metal evaluations per format) through `RepeatGuard` + `PulseDecoder` for both
    `synthetic-fixture.safetensors` and `synthetic-fixture.gguf`, checking format
    parity, flat Metal active/cache/peak memory, `reset()`/`del`/`clear_cache()`
    reclamation, and 5 create/eval/reset/destroy cycles.
- **Measured results (Apple Silicon Metal `Device(gpu, 0)`, MLX 0.29.3, PySide6 6.8.3):**

  *Accelerated 12-hour session accounting (`43,200` 1-second windows, ~80% accepted,
  Mock-free stub relay, offscreen Qt paint):*

  | Checkpoint | Windows | Pairs (sparse 1/6s / dense 1/1s) | Overlap | Disputed | Python heap (`tracemalloc`) | Offscreen paint p50 | `Session.stats()` p50 |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
  | 0 h | 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0.08 / 0.08 MiB | 1.11 / 1.18 ms | 0.001 / 0.001 ms |
  | 1 h | 3,600 | 476 / 2,856 | 600 / 3,600 | 4 / 24 | 1.87 / 1.00 MiB | 8.53 / 15.63 ms | 0.11 / 0.69 ms |
  | 4 h | 14,400 | 1,904 / 11,424 | 2,400 / 14,400 | 16 / 96 | 4.13 / 3.76 MiB | 9.22 / 18.44 ms | 0.46 / 2.71 ms |
  | 8 h | 28,800 | 3,808 / 22,849 | 4,800 / 28,800 | 32 / 191 | 7.00 / 8.41 MiB | 10.60 / 22.18 ms | 0.99 / 5.72 ms |
  | 12 h | 43,200 | 5,712 / 34,274 | 7,200 / 43,200 | 48 / 286 | 10.21 / 11.54 MiB | 10.83 / 25.23 ms | 1.51 / 8.38 ms |
  | After `stop()` | 43,200 | 5,712 / 34,274 | 7,200 / 43,200 | 48 / 286 | 10.21 / 11.54 MiB | 11.65 / 25.78 ms | 1.67 / 8.41 ms |
  | After `reset()` | 0 | 0 / 0 | 0 / 0 | 0 / 0 | 1.16* / 0.10 MiB | 1.52 / 1.57 ms | 0.001 / 0.001 ms |

  *\*First run includes ~1.0 MiB of one-time stdlib/numpy/font lazy imports; second run
  (`dense_1s`) reclaimed `11.44` of `11.54 MiB` (99.8%) on `reset()`. `stop()` clears
  live capture/relay state (`proc`, `receiver`, `image`, `result`, `header`, `personal`,
  `pending`, `edit_time`, `entry`, `watch_stamp`) while intentionally retaining
  `Session` for post-stop CSV import and export.*

  *Histories, queues, and lifecycle cleanup:*
  - `RepeatGuard.seen` (4 simulated hours, 432,000 frames at 30 fps in 2.44 s): pinned at
    `600` entries and flat Python heap (`179.9 KiB` at 20 min → `180.7 KiB` at 4 h →
    `1.8 KiB` after delete); hard cap `2,400` enforced at 200 Hz.
  - `Receiver._queue`: strictly capped at `4,096` entries (oldest dropped) and cleared
    to `0` on `close()`.
  - `QProcess` child objects: `0/5` retained after `stop()` + `DeferredDelete`; even
    when the worker is blocked mid-write on a 921.6 KiB frame, `ui.stop()` finishes in
    `~17.7 ms` with `NormalExit (0)` and runs the worker `finally` block.
  - `Dashboard.closeEvent` (isolated fix in `mac_app/app.py`): replaced the
    `devices.currentIndexChanged` closure lambda with bound method `_select_camera`,
    stopped `self.timer`, and disconnected `QApplication.applicationStateChanged` once
    in `closeEvent`. Reduced closed `Dashboard` retention from `20/20` alive (with
    `20/20` active timers) to `0/10` alive (`0/10` active timers).

  *GUI stalls vs. stable delivery (640×480 BGR, 921.6 KiB/frame):*

  | Scenario (real `QProcess` OS pipe / synthetic burst) | Frames delivered | Stopped by watchdog? | Max frame age / gap | Cleanup / exit |
  | --- | ---: | --- | ---: | --- |
  | Stable 30 fps (0 ms stall) | 44 (real) / 120 (synth) | No | 0.84 ms age / 42.8 ms dt | Manual `stop()` 13.4 ms, `NormalExit (0)` |
  | Sub-threshold stall (150–450 ms) | 40–43 (real) / 120 (synth) | No | 126–427 ms age/dt (< 550 ms) | Catches up in 2–3 frames; `NormalExit (0)` |
  | Over-threshold stall (650 ms / 1500 ms) | Stops at stall onset | Yes (`Camera stalled` / `Frame gap`) | Aborts on first >550 ms frame | `image`/`result`/`pending` cleared; `NormalExit (0)` |

  *Short real MLX Metal timing & memory runs (3,600 frames = 120 s simulated, 101 real
  Metal evaluations per format, `FixedFace`, synthetic fixtures from `84c4340`):*

  | Metric | `synthetic-fixture.safetensors` | `synthetic-fixture.gguf` |
  | --- | ---: | ---: |
  | Wall time (3,600 frames / 101 evals) | 2.40 s | 2.39 s |
  | Non-eval `RepeatGuard.push` p50 / p95 | 0.39 / 0.58 ms | 0.37 / 0.59 ms |
  | Eval `RepeatGuard.push` p50 / p95 | 9.07 / 12.58 ms | 9.31 / 10.38 ms |
  | MLX Metal `rank()` p50 / p95 | 0.65 / 1.85 ms | 0.68 / 0.74 ms |
  | MLX Metal `estimate()` p50 / p95 | 7.26 / 10.90 ms | 7.42 / 8.30 ms |
  | MLX active / cache / peak (eval 1 → 100) | 0.69 / 32.5 / 33.2 KiB (flat) | 0.69 / 32.5 / 33.2 KiB (flat) |
  | `batch` / `green` / `activity` / `seen` | 600 / 600 / 19 / 600 → 0 on `reset()` | 600 / 600 / 19 / 600 → 0 on `reset()` |
  | 10-cycle create/eval/reset/del RSS delta | flat after Metal init (`+0.05 MiB` on GGUF) | active `0.008 KiB` after `del`; cache `0 KiB` after `clear_cache()` |

- **Verification.** Full synthetic suite passes **138/138** in both forward and reverse
  module orders (`mac_app.test_soak` 6/6 + 132 existing tests, 0 failures, 0 errors, 0
  `RuntimeWarning`s); `mac_app.test_real_model_parity` skips cleanly (3/3);
  `python3.13 -m mac_app.portability --source .` reports 0 errors and 0 warnings;
  `compileall` and `swiftc` (`-typecheck` and `-emit-object`) succeed cleanly.
- **Limits.**
  - Accelerated session runs compress wall-clock timestamps and use synthetic 1×1 /
    640×480 frames, `FixedFace`, and offscreen Qt (`QT_QPA_PLATFORM=offscreen`); they
    do not exercise real macOS WindowServer/CoreAnimation compositing, Haar cascade
    face detection jitter, or multi-hour thermal throttling on a physical camera feed.
  - Real MLX runs use the tiny 35-float synthetic ranker fixtures (`84c4340`), which
    match the production ranker tensor shape (`(35,)` F32 on Metal) but carry no
    trained weights and do not establish rPPG accuracy or real-model parity.
  - `charts.timeline` caps rendered points to the latest 900 windows, but
    `Session.stats()` and `charts.draw()` still scan all `Session.pairs` linearly on
    every paint; under extreme 12-hour dense 1 Hz Watch pairing (34,274 pairs),
    offscreen paint reached `25.2 ms` p50 (`28.8 ms` max), approaching a 33.3 ms
    30 fps frame budget (recorded as an architectural limit, not modified since it is
    not a retention leak).
  - No private model weights, real cameras, participant files, network sockets, app
    rebuilds, or code signing were touched.
- **Next decision.** Whether dense multi-hour Watch pairing (>10k pairs) warrants
  incremental `Session` statistics caching in a future UI-performance pass.

## Offline MLX numerical precision, edge-case safety, and long-run stability record

29 December 2026, `qxlsz/sprint-mlx-precision` (based on `origin/qxlsz/sprint-mac-v3`,
`b017d59`). Pre-registered hypotheses, 4-backend × 2-format × 2-regime matrix,
pass/fail thresholds, and directional predictions were locked in commit `846e9a9`
([`experiments/mlx_precision/PLAN.md`](../experiments/mlx_precision/PLAN.md),
[`experiments/mlx_precision/protocol.py`](../experiments/mlx_precision/protocol.py),
`protocol_sha256 = 637a7e4f53d946ee16ad0f8bafa9593b187d3204f8cf4952f790d8deba7c9e35`)
**before** running any benchmark. Production `mac_app/` and `macpulse/` were left
completely untouched; all benchmarks and tests run offline under
`experiments/mlx_precision/` using synthetic weights and synthetic inputs only (zero
private weights, zero physical cameras, zero downloads/network, zero paid compute).

- **Claim and gap.** Prior Mac MLX checks (`macpulse/DECODER.md` and
  `mac_app/test_soak.py`) tested only `metal_float32` over 41–101 evaluations and
  260 windows. They did not quantify whether reduced-precision Metal (`float16`,
  `bfloat16`) degrades score parity, rank order, or abstention decisions on dense
  signed 35-element rankers and boundary/near-tie windows; whether Metal active/cache
  memory and tail latency stay flat over 2,000+ consecutive window evaluations with
  periodic vs. disabled `mx.clear_cache()`; how MLX CPU `float32` compares as a
  deterministic fallback; or how all four backends handle adversarial numerical
  inputs (flat/near-zero variance, saturated/high-gain, subnormals, `NaN`/`Inf`
  injection, and non-contiguous slices).
- **Closest rival.** (a) Adopting `float16` or `bfloat16` on Metal based only on
  the 2-nonzero dyadic CI fixture (`w[0]=0.5, w[4]=0.5`) or easy physiological
  windows; (b) extrapolating 101-eval soak tests to long sessions or blindly calling
  `mx.clear_cache()` periodically without measuring memory/tail-latency impact;
  (c) assuming `mx.array()` safely imports arbitrary NumPy views and that `decide()`
  fails closed on non-finite ranker scores.
- **Decisive test.** [`experiments/mlx_precision/runner.py`](../experiments/mlx_precision/runner.py)
  and [`experiments/mlx_precision/test_mlx_precision.py`](../experiments/mlx_precision/test_mlx_precision.py)
  on Apple M5 Max (`applegpu_g17s`, 48 GiB unified memory, macOS 27.3, Python 3.12.16,
  MLX 0.33.0, NumPy 2.6.0, OpenCV 4.14.0, safetensors 0.8.0; full output in
  [`experiments/mlx_precision/results.json`](../experiments/mlx_precision/results.json)):
  1. **Parity & decision agreement (360 synthetic windows × 4 backends × 2 formats
     `.safetensors`/`.gguf` × 2 weight regimes `canonical_fixture` and
     `dense_signed`):** 135 clean physiological windows (`55–165` BPM), 30 out-of-band
     (`36, 39, 186` BPM), 70 controls (`flat`, `white`, `smooth`, `shared`,
     `mix30`/`50`/`60`), 65 near-tie dual-peak windows, and 60 gate-boundary windows,
     referenced against `cpu_float32` (and cross-checked against NumPy `float64` and
     unmodified live `PulseDecoder.estimate()`).
  2. **Long-run sequential stability (`2,400` consecutive window evaluations per run):**
     all 4 backends × 2 formats × 2 cache policies (`none` vs. `periodic_250`), plus
     2,400 consecutive `PulseDecoder.rank()` calls on both canonical `.safetensors`
     and `.gguf`.
  3. **Adversarial numerical inputs (all 5 categories):** flat/near-zero variance
     (`sigma = 0, 1e-6, 1e-4, 1e-2`), saturated/high-gain (`0`/`255` clipped frames
     and unit-normalized matrices scaled `1e3..1e5`), subnormal/denormal inputs
     (`1e-6` down to `1e-42` plus timed slowdown check), `NaN`/`+Inf`/`-Inf`
     injection (RGB resample + direct ranker matrix raw vs. finite-guarded), and
     non-contiguous slices (strided `[::2, ::2]`, reversed `[::-1, ::-1]`,
     Fortran-order, strided weights `[::3]`).

### Measured parity & decision agreement (360 windows per regime, vs. `cpu_float32`)

Live unmodified `PulseDecoder.estimate()` matched `metal_float32` bit-for-bit
(`0.0` max abs diff) on both `.safetensors` and `.gguf` in both regimes. Within every
backend, `.safetensors` and `.gguf` were bitwise identical (`0.0` diff).

| Regime | Backend | Max abs diff vs CPU f32 | p99 abs diff | Max diff vs NumPy f64 | Max BPM drift | Top-1 rank flips (of 350) | Top-5 rank flips (of 350) | Abstention agree | Reason agree | Fmt diff (st vs gguf) | Prod pass (`<=1e-5`) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `canonical_fixture` | `cpu_float32` (ref) | `0.000e+00` | `0.000e+00` | `5.153e-08` | `0.0` | `0` (0.00%) | `0` (0.00%) | 100.00% | 100.00% | `0.0` | **PASS** |
| `canonical_fixture` | `metal_float32` | `0.000e+00` | `0.000e+00` | `5.153e-08` | `0.0` | `0` (0.00%) | `0` (0.00%) | 100.00% | 100.00% | `0.0` | **PASS** |
| `canonical_fixture` | `metal_float16` | `4.196e-04` | `9.368e-05` | `4.196e-04` | `0.0` | `0` (0.00%) | `6` (1.71%) | 100.00% | 100.00% | `0.0` | **FAIL** |
| `canonical_fixture` | `metal_bfloat16` | `2.666e-03` | `7.882e-04` | `2.666e-03` | `0.0` | `9` (2.57%) | `46` (13.14%) | **99.72%** (1 false accept) | 99.44% | `0.0` | **FAIL** |
| `dense_signed` | `cpu_float32` (ref) | `0.000e+00` | `0.000e+00` | `4.926e-08` | `0.0` | `0` (0.00%) | `0` (0.00%) | 100.00% | 100.00% | `0.0` | **PASS** |
| `dense_signed` | `metal_float32` | `5.960e-08` | `1.490e-08` | `5.263e-08` | `0.0` | `0` (0.00%) | `0` (0.00%) | 100.00% | 100.00% | `0.0` | **PASS** |
| `dense_signed` | `metal_float16` | `4.229e-04` | `7.679e-05` | `4.229e-04` | `0.0` | `0` (0.00%) | `4` (1.14%) | 100.00% | 100.00% | `0.0` | **FAIL** |
| `dense_signed` | `metal_bfloat16` | `2.679e-03` | `5.423e-04` | `2.679e-03` | `0.0` | `11` (3.14%) | `44` (12.57%) | 100.00% | 99.72% | `0.0` | **FAIL** |

*(Diagnostic note: on the 135 clean physiological windows alone, both `metal_float16`
and `metal_bfloat16` showed 0 top-1 flips and 100% abstention agreement; the `bfloat16`
false accept (`near_tie`) and 9–11 top-1 rank flips surfaced specifically in the
`near_tie`, `gate_boundary`, `out_of_band`, and `control` slices.)*

### Measured long-run sequential stability (2,400 consecutive evals, post-warmup evals 100→2,400)

Every run had `0` non-finite scores, `0.0` temporal replay drift between eval 1 and
eval 2,400, `0 B` active memory after object deletion, and `0 B` cache memory after
`mx.clear_cache()`.

| Backend | Format | Cache policy | Steady p50 (ms) | Steady p99 (ms) | Steady max (ms) | Post-clear p50 / max (ms) | Creep ratio | Active / drift (B) | Cache / drift (B) | Peak (B) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `cpu_float32` | `.safetensors` | `none` | 0.0241 | 0.0723 | 0.1822 | — | 1.02 | 696 / 0 | 33,324 / 0 | 34,020 |
| `cpu_float32` | `.safetensors` | `periodic_250` | 0.0314 | 0.1706 | 0.4695 | 0.0572 / 0.1168 | 1.37 | 696 / 0 | 33,324 / 0 | 34,020 |
| `cpu_float32` | `.gguf` | `none` | 0.0373 | 0.1268 | 0.8784 | — | 0.97 | 696 / 0 | 33,324 / 0 | 34,020 |
| `cpu_float32` | `.gguf` | `periodic_250` | 0.0387 | 0.1140 | 0.8274 | 0.0715 / 0.0958 | 1.00 | 696 / 0 | 33,324 / 0 | 34,020 |
| `metal_float32` | `.safetensors` | `none` | 0.1604 | 0.2496 | 0.4871 | — | 1.00 | 696 / 0 | 33,324 / 0 | 34,020 |
| `metal_float32` | `.safetensors` | `periodic_250` | 0.1565 | 0.2549 | 0.3573 | 0.2008 / 0.2604 | 0.95 | 696 / 0 | 33,324 / 0 | 34,020 |
| `metal_float32` | `.gguf` | `none` | 0.1728 | 0.9571 | 2.5015 | — | 1.03 | 696 / 0 | 33,324 / 0 | 34,020 |
| `metal_float32` | `.gguf` | `periodic_250` | 0.1754 | 0.9215 | 2.8283 | 0.2254 / 1.7854 | 0.96 | 696 / 0 | 33,324 / 0 | 34,020 |
| `metal_float16` | `.safetensors` | `none` | 0.3319 | 0.4685 | 0.7584 | — | 0.95 | 348 / 0 | 10,564 / 0 | 10,912 |
| `metal_float16` | `.safetensors` | `periodic_250` | 0.3108 | 0.4291 | 0.5475 | 0.3543 / 0.4377 | 0.96 | 348 / 0 | 10,564 / 0 | 10,912 |
| `metal_float16` | `.gguf` | `none` | 0.3485 | 1.0789 | 2.4567 | — | 1.04 | 348 / 0 | 10,564 / 0 | 10,912 |
| `metal_float16` | `.gguf` | `periodic_250` | 0.3263 | 0.4787 | 1.0307 | 0.3630 / 0.4716 | 0.90 | 348 / 0 | 10,564 / 0 | 10,912 |
| `metal_bfloat16` | `.safetensors` | `none` | 0.3242 | 0.4500 | 0.8129 | — | 1.04 | 348 / 0 | 10,564 / 0 | 10,912 |
| `metal_bfloat16` | `.safetensors` | `periodic_250` | 0.3121 | 0.7305 | 2.0456 | 0.3316 / 0.4558 | 1.09 | 348 / 0 | 10,564 / 0 | 10,912 |
| `metal_bfloat16` | `.gguf` | `none` | 0.3110 | 0.5990 | 1.9511 | — | 0.99 | 348 / 0 | 10,564 / 0 | 10,912 |
| `metal_bfloat16` | `.gguf` | `periodic_250` | 0.3086 | 0.5264 | 2.6868 | 0.3059 / 0.5438 | 0.93 | 348 / 0 | 10,564 / 0 | 10,912 |
| Live `PulseDecoder` (`metal_float32`) | `.safetensors` | `none` | 0.1511 | 0.2763 | 0.6128 | — | — | drift `0 B` | drift `556 B` | 66,788 |
| Live `PulseDecoder` (`metal_float32`) | `.gguf` | `none` | 0.1546 | 0.3025 | 1.4793 | — | — | drift `0 B` | drift `556 B` | 66,788 |

Key long-run findings:
- **Zero memory leak without cache clearing:** Active memory drift was `0 B` across all
  18 runs (16 matrix runs + 2 live `PulseDecoder` runs), and cache memory stayed flat at
  `33.3 KiB` (`0 B` drift) for `float32` without periodic cache clearing (peak `34.0–66.8 KiB`,
  >240× below the `16 MiB` cap). Periodic `mx.clear_cache()` every 250 evals provided
  zero steady-state cache reduction while adding re-allocation latency on post-clear
  evaluations (`0.201–0.225 ms` vs. `0.157–0.175 ms` steady p50 on `metal_float32`).
- **Reduced precision is ~2× slower, not faster:** `metal_float16` (`0.31–0.35 ms`) and
  `metal_bfloat16` (`0.31–0.32 ms`) ran **~2× slower** than `metal_float32`
  (`0.16–0.17 ms`) because of host-readback `float32` widening overhead on this tiny
  `(139, 35)` tensor.
- **MLX CPU `float32` is ~4.5–6.6× faster than Metal `float32`** (`0.024–0.037 ms` vs.
  `0.160–0.173 ms` steady p50) because GPU command-buffer dispatch outweighs `139 × 35`
  multiply-adds.

### Measured adversarial numerical safety (all 5 categories)

| Category | Measured behavior across backends | Guardrail implication |
| --- | --- | --- |
| **1. Near-zero / flat frames** | 100% abstention across all 4 backends on exact flat and `sigma = 1e-6, 1e-4, 1e-2` RGB windows with all finite scores; `PulseDecoder.push` returns `status = "frozen"` on both formats. | Existing CPU freeze/`flat`/`stale_chroma` checks suffice. |
| **2. Saturated / high-gain** | All 4 backends abstain 100% on clipped `0`/`255`, clipped-pulse, and full-swing RGB windows (`flat`, `stale_chroma`, `spatial_correlation`). On unit-normalized high-gain matrices: `cpu_float32` and `metal_float32` stay finite through `1e5` (`max_rel_err <= 1.45e-7`); **`metal_float16` overflows to `NaN`** at `7e4` (`1` NaN) and `1e5` (`5` NaNs), caught 100% by `guard_non_finite=True` (`reasons = ["non_finite_score"]`). | Prohibit `float16` (dynamic range ceiling `65,504`); keep finite-score output check. |
| **3. Subnormal / denormal** | Zero `NaN`/`Inf` and zero slowdown (`0.97×–1.02×` ratio vs. normal) on all 4 backends. `metal_float16` flushes `91.4%` of outputs to `0.0` at `1e-6` and `100%` at `<= 6e-8`. **Hardware finding:** Apple Silicon Metal GPU flushes `float32` subnormals (`1e-40`, `1e-42`) to `0.0` (`100%` zero) in `metal_float32` and `metal_bfloat16`, whereas `cpu_float32` preserves them (`0.0%` zero at `1e-40`, `0.72%` at `1e-42`). | Benign for normalized rPPG features (`~1e-7..1.0`), but documents exact Metal FTZ vs. CPU IEEE-754 subnormal semantics. |
| **4. `NaN` / `+Inf` / `-Inf` injection** | RGB burst injection (110/600 frames) is rejected 100% by `resample()` (`None`); single-frame injection is linearly interpolated to finite values. **Concrete hazard exposed on direct ranker-matrix injection:** raw unguarded `estimate()`/`decide()` produced **12/24 false accepts** across all 4 backends (`nan_at_bpm90_peak -> bpm=90`, `pos_inf_at_bpm90_peak -> bpm=90`, `neg_inf_at_bpm90_peak -> bpm=91`) because `nan < minimum` (`0.15`) and `nan < separation` (`0.03`) evaluate to `False` in Python. With `guard_non_finite=True`, **24/24 (100%)** fail closed (`bpm = None`, `reasons = ["non_finite_input"]`). | **Mandatory finite-input and finite-score guardrail** before `measurements()`/`decide()` in any future `macpulse/decoder.py` hardening pass. |
| **5. Non-contiguous slices** | Positive-stride views (`[::2, ::2]`, weights `[::3]`) matched contiguous copies bit-for-bit (`0.0` diff) raw on all 4 backends. **Two raw hazards discovered (refuting H4's raw-materialization assumption):** (a) Fortran-order views shifted `float32` GEMV rounding by `1.49e-8` (Metal) and `4.47e-8` (CPU) via transposed kernel reduction order; (b) **negative-stride views (`[::-1, ::-1]`) crashed all 4 backends** with `ValueError: Cannot convert DLPack arrays with negative strides to mlx array.`. Materializing via `np.ascontiguousarray(..., dtype=np.float32)` achieved exact `0.0` bitwise equality on 100% (`20/20`) of view × backend cells. | **Mandatory `np.ascontiguousarray(..., dtype=np.float32)` guardrail** at the NumPy→MLX boundary before `mx.array()`. |

### Pre-registered hypothesis verdicts (`H1`–`H4`)

- **`H1_METAL_FP32_PARITY` — SUPPORTED:** `metal_float32` passed every production
  parity gate (`max_abs_diff = 0.0` on `canonical_fixture`, `5.96e-8` on
  `dense_signed`, `0` BPM drift, `0.0%` top-1 and top-5 flips, `100%` abstention and
  reason agreement, `0.0` `.safetensors`-vs-`.gguf` diff).
- **`H2_REDUCED_PRECISION_FAILURE` — SUPPORTED:** Both `metal_float16` (`max_abs_diff = 4.23e-4`,
  high-gain `NaN` overflow `> 65,504`, `100%` underflow flush at `<= 6e-8`, ~2× slower)
  and `metal_bfloat16` (`max_abs_diff = 2.68e-3`, `2.57–3.14%` top-1 flips,
  `12.57–13.14%` top-5 flips, `1` false accept on `near_tie`, ~2× slower) failed
  production parity eligibility.
- **`H3_LONG_RUN_STABILITY_AND_CACHE` — SUPPORTED:** Over 2,400 consecutive evals,
  active drift was `0 B` and cache drift was `0 B` without periodic clearing; periodic
  clearing added post-clear latency with no memory benefit; `cpu_float32` beat
  `metal_float32` on median rank latency (`0.024 ms` vs. `0.160 ms`).
- **`H4_ADVERSARIAL_AND_NAN_GUARDRAIL` — PARTIALLY REFUTED (new guardrail discovered):**
  The `NaN`/`Inf` false-accept hazard (`12/24` raw false accepts; `24/24` blocked by
  finite guard) was confirmed, while the prediction that raw `mx.array()` would
  bitwise-match all non-contiguous slices was refuted by MLX 0.33.0's `ValueError` on
  negative-stride views and `1.49e-8..4.47e-8` Fortran-order GEMV rounding drift—both
  eliminated (`0.0` diff) by `np.ascontiguousarray(..., dtype=np.float32)`.

### Explicit Apple Silicon dtype, cache, fallback, and safety guardrail recommendation

1. **Dtype lock (`float32` only):** Keep MirrXor's Mac pulse ranker strictly in
   `float32`. Explicitly **prohibit `float16` and `bfloat16`**—neither provides a speed
   benefit on `(139, 35)` tensors (both are ~2× slower due to readback widening), while
   `bfloat16` flips candidate rankings and abstention gates and `float16` violates both
   precision (`4.2e-4`) and dynamic-range safety (`NaN` overflow `> 65,504`, total
   underflow `<= 6e-8`).
2. **Primary device & deterministic fallback:** Keep `mx.gpu` (`metal_float32`) as the
   verified primary Mac path (bitwise identical across `.safetensors` and `.gguf`,
   `<= 5.96e-8` vs. `cpu_float32`). If Metal is unavailable, reset fails, or Metal
   produces a non-finite output, **MLX `mx.cpu` (`cpu_float32`) is a verified
   deterministic fallback** (`<= 5.96e-8` parity, `0` flips, `0.024–0.037 ms` median
   latency—4.5–6.6× faster than Metal for this tiny ranker—and exact IEEE-754 subnormal
   preservation).
3. **Cache clearing policy:** Do **not** call `mx.clear_cache()` periodically during
   steady-state streaming; keep cache clearing strictly at session stop/reset and
   decoder teardown where it reclaims cache to `0 B`.
4. **Input contiguity & finite-score fail-closed guardrails (recommended for next
   `macpulse/decoder.py` hardening PR; not applied here to keep `mac_app/`/`macpulse/`
   untouched):**
   - Materialize ranker input with `np.ascontiguousarray(matrix, dtype=np.float32)`
     before `mx.array()` so negative-stride slices cannot raise `ValueError` and
     Fortran views stay bitwise deterministic.
   - Check `np.all(np.isfinite(matrix))` and `np.all(np.isfinite(scores))` before
     `measurements()` / `decide()`, failing closed (`bpm=None`, `status="non_finite"`)
     so `NaN`/`±Inf` can never bypass Python `nan < threshold` gates.

- **Verification.** Offline tests pass **100/100** in both forward and reverse module
  order (`experiments.mlx_precision.test_mlx_precision` **11/11** — also verified
  **11/11** in reverse method order, `macpulse.test_fixtures` **10/10**,
  `mac_app.test_preflight` **18/18**, `mac_app.test_camera_status` **13/13**,
  `mac_app.test_portability` **16/16**, `mac_app.test_offline` **2/2**,
  `calibration.test_baseline` **6/6**, `calibration.test_personal` **10/10**,
  `calibration.test_consent` **14/14**; `mac_app.test_real_model_parity` **3/3**
  skips cleanly without owner-local weights). `mac_app.portability --source .` reports
  `0` errors and `0` warnings; `compileall` compiles cleanly.
- **Limits.**
  - All runs used deterministic synthetic ranker weights (`canonical_fixture` and
    isolated `dense_signed`) and synthetic RGB/feature windows on a single Apple M5 Max
    (`macOS 27.3`, `MLX 0.33.0`). They do not measure owner-local frozen Pulse v0.4
    weights (`.private/macpulse/model.*`), live camera feeds, Haar detector jitter, or
    older Apple Silicon generations (M1/M2/M3/M4) / earlier MLX releases.
  - The 2,400-eval long-run suite exercises sequential ranker + `measurements()`/`decide()`
    evaluations on a 64-window bank with per-step perturbations rather than 40 minutes
    of wall-clock 30 fps video capture; extreme host CPU/GPU contention can still cause
    transient OS scheduling spikes in `max` single-eval latency on shared machines
    (observed during an earlier busy-host trial before the quiet run).
  - Recommended finite-score and contiguity guardrails are validated in the isolated
    experiment harness only; applying them to `macpulse/decoder.py` remains a separate
    production PR subject to owner-local real-model parity verification.
- **Next decision.** Whether to open a small follow-up PR adding the two-line
  `np.ascontiguousarray` + `np.all(np.isfinite(...))` guardrails (and optional explicit
  `cpu_float32` fallback path) to `macpulse/decoder.py`, gated by owner-local
  `macpulse/verify.py` and `MIRRXOR_REQUIRE_REAL_MODELS=1`.
