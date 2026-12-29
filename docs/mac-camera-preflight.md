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

## Cross-device VFR, burst-drop, colorspace, and AWB step evaluation

29 December 2026, `qxlsz/sprint-vfr-colorspace` (based on `origin/qxlsz/sprint-mac-v3`
`b017d59`). Isolated offline benchmark and prototype preprocessing module in
[`experiments/vfr_colorspace/`](../experiments/vfr_colorspace/) importing
`macpulse.features` and `macpulse.fixtures` read-only (`mac_app/` and `macpulse/`
untouched). Zero external downloads, zero physical cameras, zero participant files,
and zero paid compute.

### Research-value-loop decision record

- **Claim and gap.** Primary-source inspection of `mac_app/Camera.swift`,
  `mac_app/native.py`, `mac_app/capture.py`, `macpulse/decoder.py`, and
  `macpulse/features.py` (`b017d59`) established that production Mac capture already
  uses monotonic-timestamp linear resampling (`np.interp` onto 600-point 30 Hz `GRID`)
  and a `0.55 s` single-gap cutoff, **not** uniform-index windowing. However, four
  cross-device gaps remained unquantified across MacBook FaceTime HD, USB UVC webcams,
  and iPhone Continuity Camera:
  1. `Camera.swift` validates `CMSampleBufferGetPresentationTimeStamp` (`pts`) for
     `<= 0.55 s` gaps internally, but forwards host callback `systemUptime` age
     (`native.py: time.monotonic() - age`) rather than sensor `pts`.
  2. `macpulse/features.py:resample` uses piecewise-linear `np.interp`, allows mean
     cadence down to 15 fps (`len(times) >= 300`), and has no cumulative budget for
     repeated sub-threshold (`<= 0.55 s`) burst drops.
  3. `Camera.swift` requests `kCVPixelFormatType_32BGRA` across `vga640x480` /
     `hd1280x720` presets without locking YCbCr-to-RGB matrix (BT.601 vs BT.709) or
     limited-vs-full range conversion.
  4. `resample`'s `color_jump` gate (`np.percentile(abs(np.diff(smooth, axis=0)), 95) > 3`)
     structurally ignores any abrupt step shorter than 5% of the window (`~30` samples
     = `1.0 s`), leaving mid-window AWB gain steps dependent on downstream
     `spatial_correlation` (`common > 0.90`) and spectral gates.
- **Closest rival.**
  1. Unmodified production preprocessing (`mac_linear`, direct read-only call to
     `macpulse.features.resample`).
  2. Naive 600-frame uniform-index windowing (`uniform_index`, timestamp-free baseline
     quantifying what monotonic resampling already buys).
  3. Monotone cubic Hermite / Fritsch-Carlson PCHIP resampling (`mono_cubic`),
     stricter gap-budget abstention (`gap_aware_linear`, `gap_aware_cubic`:
     `max_gap <= 0.35 s`, excess gap sum `<= 0.80 s`, max 2 bursts `> 0.20 s`),
     log-channel-ratio AWB step detection (`awb_guard_linear`, `awb_guard_cubic`), and
     static channel-mean normalization (`awb_guard_color_norm`).
- **Pre-registration.** Hypotheses H1–H6, all 8 candidate pipelines, the 16-scenario
  stress matrix (960 windows per pipeline), thresholds, and pass/fail integration
  criteria were locked and committed in
  [`experiments/vfr_colorspace/PROTOCOL.md`](../experiments/vfr_colorspace/PROTOCOL.md)
  (`e2a8c8f`) before running any benchmark. Six post-primary boundary probes (`B1`–`B6`,
  360 additional windows per pipeline in
  [`experiments/vfr_colorspace/boundary_probes.py`](../experiments/vfr_colorspace/boundary_probes.py))
  were then added explicitly as an adversarial objection check without modifying the
  locked primary protocol or primary numbers.
- **Decisive evidence.**
  - Primary benchmark ([`benchmark.py`](../experiments/vfr_colorspace/benchmark.py),
    [`results.json`](../experiments/vfr_colorspace/results.json)): 16 scenarios × 60
    windows (`HR_GRID = (60, 72, 84, 96, 114, 138)` BPM × 10 seeds) on public
    `synthetic_ranker_weights()` plus secondary balanced multi-channel ranker check
    (POS + regional POS + CHROM + color differences).
  - Post-primary boundary probes ([`boundary_probes.py`](../experiments/vfr_colorspace/boundary_probes.py),
    [`boundary_results.json`](../experiments/vfr_colorspace/boundary_results.json)):
    dim-room low-SNR VFR (`B1`), low-SNR 4× 420–530 ms burst drops (`B2`), single
    3%–8% AWB step with realistic independent per-ROI drift (`B3`), no-pulse periodic
    2.5%–5.5% R/B AWB hunting with realistic per-ROI drift (`B4`), severe 0–80 ms
    bursty host callback-clock jitter (`B5`), and low-SNR specular interference under
    BT.601 limited → BT.709 full range mismatch (`B6`).

### Measured results

*Primary locked benchmark (`synthetic_ranker_weights()`, 60 windows/scenario; cells show `MAE / unconditional within-5% / bad-accept%` or `FAR%` on no-pulse controls):*

| Scenario | `uniform_index` | `mac_linear` (current) | `mono_cubic` (PCHIP) | `gap_aware_linear` | `awb_guard_linear` | `awb_guard_color_norm` |
| --- | --- | --- | --- | --- | --- | --- |
| `control_30fps` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `vfr_drift_18_30` | `4.23 / 20% / 1.7%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `vfr_low_steady_20` | `39.00 / 0% / 66.7%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `jitter_periodic` (±12 ms) | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `jitter_random` (±10 ms) | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `jitter_callback_clock` (0–25 ms) | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `burst_drop_sub_200_500ms` (3× 300–480 ms) | `3.95 / 78.3% / 13.3%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `-- / 0% / 0%` (`burst_gap`) | `-- / 0% / 0%` | `-- / 0% / 0%` |
| `burst_drop_severe_600_800ms` | `1.32 / 96.7% / 1.7%` (59/60 acc) | `-- / 0% / 0%` (`gap`) | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` |
| `color_bt709_to_bt601` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `color_bt601_to_bt709_range` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `awb_step_mild_moderate` (3–12% R/B) | `-- / 0% / 0%` (`spatial_corr`) | `-- / 0% / 0%` (`spatial_corr`) | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` (`awb_step`) | `-- / 0% / 0%` |
| `awb_step_severe` (15–30% R/B) | `-- / 0% / 0%` (`spatial_corr`) | `-- / 0% / 0%` (`spatial_corr`) | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` (`awb_step`) | `-- / 0% / 0%` |
| `device_composite_usb_iphone` | `5.62 / 21.7% / 13.3%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` | `0.00 / 100% / 0%` |
| `neg_awb_step_noise` (no pulse) | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` |
| `neg_burst_drop_corrupted` (no pulse) | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` | `FAR 0.0%` |
| `neg_awb_plus_burst_severe` | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` | `-- / 0% / 0%` |

*(Secondary balanced multichannel ranker reproduced identical `0.00` MAE / `100%` within-5 / `0.0%` FAR across all primary scenarios.)*

*Post-primary adversarial boundary probes (60 windows/scenario, `synthetic_ranker_weights()` unless noted):*

| Boundary Probe | `uniform_index` | `mac_linear` (current) | `mono_cubic` (PCHIP) | `awb_guard_linear` | Key Mechanism |
| --- | --- | --- | --- | --- | --- |
| `b1_low_snr_vfr_18_30` (dim room, σ=0.65) | `0.0%` w5 (`0/60`) | `6.7%` w5 (`4/60`, MAE `0.00`) | `1.7%` w5 (`1/60`) | `6.7%` w5 (`4/60`, 3 `awb_step` false triggers on high white noise) | Linear smoothing preserves higher `common` than PCHIP; 1-sample `instant_ratio_limit=0.025` is sensitive to σ=0.65 noise. |
| `b2_low_snr_sub_burst_420_530ms` (4× drops) | `0.0%` (`0/60`) | `0.0%` (`0/60`, 0% bad) | `0.0%` (`0/60`) | `0.0%` (`0/60`, `burst_gap`) | Existing downstream gates already abstain `60/60` at low SNR. |
| `b3_awb_step_with_roi_drift` (3–8% step + ROI drift) | `88.3%` w5 (`53/60`, MAE `0.00`) | `88.3%` w5 (`53/60`, MAE `0.00`) | `88.3%` w5 (`53/60`) | `0.0%` (`60/60` `awb_step`) | Independent ROI drift keeps `common <= 0.90` on `53/60`; `color_jump` catches `0/60`, but winsorization survives a single mild step on strong pulse. |
| `b4_neg_awb_hunting_roi_drift` (**no pulse**, 2.5–5.5% periodic AWB) | **`FAR 13.3%` (`8/60`)** | **`FAR 13.3%` (`8/60`)** | **`FAR 13.3%` (`8/60`)** | **`FAR 0.0%` (`0/60`, `awb_step`)** | `color_jump` catches `0/60` and `spatial_correlation` catches only `23/60`; `37/60` reach the ranker, causing `13.3%` FAR on public synthetic weights (`0.0%` on secondary balanced weights). |
| `b5_severe_callback_jitter_80ms` (0–80 ms delivery bursts) | `20.0%` w5 (`12/60`, MAE `0.08`) | `86.7%` w5 (`52/60`, MAE `0.08`, 0% bad) | `65.0%` w5 (`39/60`, MAE `0.05`) | `86.7%` w5 (`52/60`, MAE `0.08`) | PCHIP amplifies high-frequency jitter noise (`20` `spatial_correlation` rejects vs `7` for linear). |
| `b6_low_snr_specular_color_range` | `0.0%` (`60/60` `spatial_corr`) | `0.0%` (`60/60` `spatial_corr`) | `0.0%` (`60/60`) | `0.0%` (`60/60`) | Strong common specular interference cleanly rejected by `common > 0.90`. |

*Per-window compute latency (120 control+VFR windows, Apple Silicon, GC-isolated process CPU time p50 / p95):*

| Pipeline | Preprocessing CPU p50 / p95 (ms) | Full Window CPU p50 / p95 (ms) | Delta vs `mac_linear` (p50) |
| --- | ---: | ---: | ---: |
| `uniform_index` | `0.113 / 0.182` | `3.601 / 4.577` | `-0.042 ms` |
| `mac_linear` (current `mac_app`) | `0.155 / 0.222` | `3.511 / 4.296` | `0.000 ms` |
| `mono_cubic` (PCHIP) | `0.220 / 0.340` | `3.529 / 4.181` | `+0.065 ms` |
| `gap_aware_linear` | `0.148 / 0.196` | `3.427 / 3.801` | `-0.007 ms` |
| `gap_aware_cubic` | `0.204 / 0.288` | `3.423 / 4.049` | `+0.049 ms` |
| `awb_guard_linear` | `0.278 / 0.387` | `3.647 / 4.280` | `+0.123 ms` |
| `awb_guard_cubic` | `0.335 / 0.465` | `3.702 / 4.356` | `+0.180 ms` |
| `awb_guard_color_norm` | `0.292 / 0.396` | `3.678 / 4.329` | `+0.137 ms` |

### Hypothesis outcomes, limits, and integration decision

- **Hypothesis scorecard.**
  - **H1 (Supported):** `uniform_index` fails catastrophically under steady 20 fps (`39.00` MAE, `0%` within-5, `66.7%` bad-accept) and 18–30 fps VFR drift (`4.23` MAE, `20%` within-5), while `mac_linear` achieves `0.00` MAE / `100%` within-5.
  - **H2 (Supported and sharpened):** Cubic Hermite (`mono_cubic`) adds `+42%` preprocessing CPU (`0.220` vs `0.155 ms`) with **zero** MAE benefit on clean/VFR streams and **worse** coverage under severe jitter (`b5`: `65.0%` vs `86.7%`) and low SNR (`b1`: `1.7%` vs `6.7%`) because piecewise-linear interpolation mildly low-passes white sensor noise while PCHIP preserves it.
  - **H3 (Refined):** Mild 0–25 ms callback-clock jitter caused zero loss (`100%` within-5, `0.00` MAE); extreme 0–80 ms bursty host queueing (`b5`) reduced `mac_linear` coverage to `86.7%` (`0.08` MAE, `0.0%` bad-accept).
  - **H4 (Refuted for sub-threshold tightening; confirmed for >0.55 s):** Existing `0.55 s` gap rejection already blocks `100%` of `600–800 ms` burst drops (`0.0%` FAR). Tightening to `0.35 s` / max-2-bursts discarded `60/60` clean sub-threshold burst windows that `mac_linear` decoded at `0.00` MAE, while low-SNR multi-burst windows (`b2`) already abstained `60/60` in `mac_linear`.
  - **H5 (Supported):** Static BT.709→BT.601 and limited-range BT.601→BT.709 shifts produced `0.00` MAE / `100%` within-5 in `mac_linear` under both rankers; static channel-mean normalization (`awb_guard_color_norm`) produced `0.00` delta.
  - **H6 (Partially confirmed in primary; confirmed in boundary probe `B4`):** `color_jump` (`p95`) caught `0/120` primary AWB steps and `0/120` boundary AWB windows. Under clean primary noise, `spatial_correlation` (`common > 0.90`) caught `100%`, but under realistic per-ROI slow drift + periodic AWB hunting (`b4`), `37/60` bypassed both gates and `mac_linear` suffered **`13.3%` FAR (`8/60`)** on the public synthetic ranker, whereas `awb_guard_linear` achieved **`0.0%` FAR (`0/60`)** at `+0.123 ms` CPU overhead.
- **Limits.**
  - All evaluations used synthetic 3-ROI RGB traces and public analytic ranker weights (`synthetic_ranker_weights()` + secondary balanced multichannel ranker), not private trained `v0.4` weights, Haar cascade box jitter on real faces, H.264/HEVC codec macroblocking, or physical MacBook/USB/iPhone camera hardware.
  - On `b1_low_snr_vfr_18_30` (zero AWB step, σ=0.65 noise), the pre-registered single-sample `instant_ratio_limit = 0.025` caused `3/60` false `awb_step` rejections in `awb_guard_linear` (`10/60` in `awb_guard_cubic`); any production integration should smooth the margin diff over 3 samples or raise the instantaneous margin threshold to `>= 0.04`.
  - Rejecting single mild AWB steps (`b3`) trades away `88.3%` accurate recovery on strong-pulse windows (`53/60` at `0.00` MAE), whereas periodic/repeated AWB hunting (`b4`) is the true false-accept risk; real-camera recordings are needed to calibrate whether single-step vs multi-step / larger-step (`>= 3%`–`5%`) thresholds give the best field operating point.
- **Integration recommendation (clear go/no-go before cross-device testing).**
  1. **Timestamp-based resampling:** **Do NOT replace `mac_app`'s existing linear monotonic resampling (`macpulse/features.py:resample`).** Monotonic linear resampling is already implemented, recovers `100%` within-5 at `0.00` MAE across 18–30 fps VFR and jitter, and outperforms cubic/Hermite (`mono_cubic`) on noisy/jittered feeds. Forwarding `CMSampleBuffer` `pts` from `Camera.swift` (instead of `systemUptime`) is a clean optional follow-up for busy Continuity/USB hosts, **not** a prerequisite for initial cross-device testing.
  2. **Burst-drop & static color-matrix normalization:** **Do NOT tighten the `0.55 s` gap cutoff and do NOT add static BT.601/BT.709 color-matrix normalization** — neither improves accuracy or safety over current `mac_app`.
  3. **AWB step rejection:** **Safe to begin controlled-lighting cross-device testing now; add a smoothed log-channel-ratio AWB step guard before uncontrolled-lighting / multi-device field testing** (after validating threshold calibration against the frozen real `v0.4` weights and real MacBook/USB/iPhone camera traces) to close the `b4` periodic AWB-hunting false-accept path (`13.3%` → `0.0%` FAR at `+0.123 ms` p50 CPU).

## Smoothed log-channel-ratio AWB step guard evaluation

29 December 2026, `qxlsz/sprint-awb-step-guard` (based on `origin/qxlsz/sprint-vfr-colorspace`
`e4b77f1`). Prospective two-iteration offline study in
[`experiments/vfr_colorspace/`](../experiments/vfr_colorspace/) (`AWB_GUARD_PROTOCOL.md`,
`awb_guards.py`, `awb_streams.py`, `awb_benchmark.py`, `test_awb_guards.py`) importing
`macpulse.features` and `macpulse.fixtures` strictly read-only (`mac_app/` and `macpulse/`
untouched; zero physical cameras, private weights, external downloads, or paid compute).

### Research-value-loop decision record

- **Claim and gap.** Item 394 (`e4b77f1`) showed production `mac_linear`
  (`macpulse.features.resample`) suffers `13.3%` FAR (`8/60`) on periodic AWB hunting with
  per-ROI drift (`b4_neg_awb_hunting_roi_drift`), while its 1-sample `awb_guard_linear`
  closed that FAR to `0.0%` at the cost of `3/60` (`5.0%`) false `awb_step` abstentions on
  `b1_low_snr_vfr_18_30` (`σ = 0.65`) because `W = 24` (`0.80 s`) averaged out fast
  periodic hunting and forced reliance on an unsmoothed 1-sample `|diff| > 0.025` check.
- **Closest rival & candidate space.** Baseline `mac_linear` and Item 394's
  `awb_proto_1sample` compared against five Iteration 1 smoothed guards (`awb_median_short`,
  `awb_trimmed_ramp`, `awb_dual_scale_box`, `awb_multi_roi_coherent`, `awb_hunting_tiered`)
  and two prospectively locked Iteration 2 vectorized refinements (`awb_coherent_v2_dual`
  and `awb_coherent_v2_single`). Every candidate runs purely on the `(600, 3, 3)` RGB array
  returned by read-only `macpulse.features.resample`.
- **Pre-registration.** Iteration 1 hypotheses, candidate formulas, 20-scenario expanded
  stress matrix (`1,200` windows/pipeline), and pass/fail gates (`0.0%` periodic hunting
  FAR, `<= 1.0%` false abstention on `σ = 0.65–1.00` noisy clean streams, clean/flushing/
  single-ROI preservation, and `< 1.0 ms` p50 / `< 2.0 ms` p95 preprocessing CPU) were
  locked in [`AWB_GUARD_PROTOCOL.md`](../experiments/vfr_colorspace/AWB_GUARD_PROTOCOL.md)
  before running Iteration 1 (`awb_results.json`). Iteration 2's fixes (`W_med = 18 -> 10`
  and stacked branchless vectorization) plus an unseen `2,400`-window held-out validation
  split (`seeds 100..119`, `120` windows/scenario) were pre-registered in a second commit
  before running Iteration 2 (`awb_results_v2.json`).

### Measured results

*Iteration 1 locked benchmark (`seeds 0..9`, `1,200` windows/pipeline, primary `synthetic_ranker_weights()`, GC-isolated CPU p50 / p95 ms):*

| Pipeline | Hunting FAR (`0/240` req.) | Noisy `σ=0.65–1.00` False Abst. (`<=1%` req.) | Extreme `σ=1.50` False Abst. | Low-SNR VFR (`E01`) False Abst. | Flushing (`C01+C02`) False Abst. | Single-ROI Glitch (`F02`) | Clean `30 fps` MAE / w5 | Prep CPU p50 / p95 (ms) | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `mac_linear` (baseline) | `15/240` (`6.2%`) | `0/180` (`0.0%`) | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.00 / 100%` | `0.195 / 0.259` | Baseline |
| `awb_proto_1sample` (Item 394) | `0/240` (`0.0%`) | `171/180` (`95.0%`) | `100.0%` | `3.3%` | `50.0%` | `0.0%` | `0.00 / 100%` | `0.314 / 0.428` | FAIL (noise, flush) |
| `awb_median_short` (`W=7`) | `0/240` (`0.0%`) | `3/180` (`1.7%`) | `91.7%` | `0.0%` | `0.8%` | `0.0%` | `0.00 / 100%` | `0.783 / 0.975` | FAIL (noise `σ=1.0`) |
| `awb_trimmed_ramp` (`W=7,15`) | `0/240` (`0.0%`) | `0/180` (`0.0%`) | `83.3%` | `0.0%` | `0.0%` | `0.0%` | `0.00 / 100%` | `1.296 / 1.470` | FAIL (CPU > 1 ms) |
| `awb_dual_scale_box` (`W=6,18`) | `0/240` (`0.0%`) | `1/180` (`0.6%`) | `88.3%` | `0.0%` | `6.7%` | `0.0%` | `0.00 / 100%` | `0.546 / 0.716` | FAIL (flush `W=18`) |
| `awb_multi_roi_coherent` (`W=6,18`, MAD) | `0/240` (`0.0%`) | `0/180` (`0.0%`) | **`0.0%`** | **`0.0%`** | `7.5%` | `0.0%` | `0.00 / 100%` | `1.939 / 2.140` | FAIL (flush `W=18`, CPU) |
| `awb_hunting_tiered` (MAD) | `0/240` (`0.0%`) | `0/180` (`0.0%`) | **`0.0%`** | **`0.0%`** | `4.2%` | `0.0%` | `0.00 / 100%` | `1.943 / 2.335` | FAIL (flush, single-step FAR, CPU) |

*Iteration 1 diagnostic findings:* (1) Fixed-threshold guards all collapsed at `σ = 1.50`
(`83.3–91.7%` false abstention), whereas VFR-safe `max(lag-1, lag-2)` MAD noise-adaptive
gating (`awb_multi_roi_coherent`) achieved `0/360` (`0.0%`) false abstention across every
noise tier `σ = 0.50–1.50` and `low_snr_vfr_clean`. (2) Every `flush_fast_ambient_ramp`
trigger in `awb_multi_roi_coherent` (`9/60`) came exclusively from `W_med = 18` (`2.4 s`
flanking span exceeding the `1.8 s` raised-cosine ramp), with `0/60` from `W_short = 6`.
(3) Per-channel `np.sort` calls (`44` sorts/window) caused the `1.939 ms` CPU overhead.

*Iteration 2 prospectively validated vectorized candidates (primary `1,200` windows + unseen held-out `2,400` windows + Item 394 `b1`/`b4` `120` windows):*

| Split & Pipeline | Hunting FAR | Single-Step No-Pulse FAR | Noisy `σ=0.65–1.00` False Abst. | Extreme `σ=1.50` False Abst. | Low-SNR VFR (`E01`/`b1`) | Flushing (`C01+C02`) | Clean `30 fps` / `σ=0.65` MAE & w5 | Prep CPU p50 / p95 (ms) | Full CPU p50 / p95 (ms) | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **Primary (`1,200` win)** `mac_linear` | `15/240` (`6.2%`) | `2/60` (`3.3%`) | `0/180` (`0.0%`) | `0.0%` | `0.0%` | `0.0%` | `0.00 / 100%` | `0.136 / 0.167` | `3.329 / 3.436` | Baseline |
| **Primary** `awb_coherent_v2_dual` (`W=6,10`) | **`0/240` (`0.0%`)** | **`0/60` (`0.0%`)** | **`0/180` (`0.0%`)** | **`0.0%`** | **`0.0%`** | **`0.0%`** | `0.00 / 100%` | **`0.602 / 0.657`** | `3.799 / 3.997` | **PASS** |
| **Primary** `awb_coherent_v2_single` (`W=7`) | **`0/240` (`0.0%`)** | **`0/60` (`0.0%`)** | **`0/180` (`0.0%`)** | **`0.0%`** | **`0.0%`** | **`0.0%`** | `0.00 / 100%` | **`0.558 / 0.600`** | `3.801 / 3.918` | **PASS** |
| **Held-out (`2,400` unseen)** `mac_linear` | `27/480` (`5.6%`) | `2/120` (`1.7%`) | `0/360` (`0.0%`) | `0.0%` | `0.0%` | `0.0%` | `0.00–0.01 / 100%` | `0.137 / 0.165` | `3.330 / 3.476` | Baseline |
| **Held-out** `awb_coherent_v2_dual` (`W=6,10`) | **`0/480` (`0.0%`)** | **`0/120` (`0.0%`)** | **`0/360` (`0.0%`)** | **`0.0%`** | **`0.0%`** | **`0.0%`** | `0.00–0.01 / 100%` | **`0.754 / 0.901`** | `4.638 / 5.095` | **PASS** |
| **Held-out** `awb_coherent_v2_single` (`W=7`) | **`0/480` (`0.0%`)** | **`0/120` (`0.0%`)** | **`0/360` (`0.0%`)** | **`0.0%`** | **`0.0%`** | **`0.0%`** | `0.00–0.01 / 100%` | **`0.686 / 0.772`** | `4.620 / 5.041` | **PASS** |
| **Item 394 `b4`/`b1`** `mac_linear` | `8/60` (`13.3%`) | — | — | — | `0/60` (`b1`) | — | — | — | — | Baseline |
| **Item 394 `b4`/`b1`** `awb_proto_1sample` | `0/60` (`0.0%`) | — | — | — | `3/60` (`5.0%` `b1`) | — | — | — | — | Prior proto |
| **Item 394 `b4`/`b1`** `awb_coherent_v2_dual` | **`0/60` (`0.0%`)** | — | — | — | **`0/60` (`0.0%` `b1`)** | — | — | — | — | **PASS** |
| **Item 394 `b4`/`b1`** `awb_coherent_v2_single` | **`0/60` (`0.0%`)** | — | — | — | **`0/60` (`0.0%` `b1`)** | — | — | — | — | **PASS** |

*(Secondary balanced multichannel ranker reproduced `0/240` primary and `0/480` held-out
hunting FAR across all pipelines, with `0.00` MAE / `0.0 pp` within-5 regression on all
clean, noisy, flushing, and single-ROI glitch controls.)*

*Adversarial boundary probes separating `awb_coherent_v2_dual` vs `awb_coherent_v2_single` (`60` windows each):*
- Single-channel `+3%` R-only step (`0–3` frame ramp): `v2_dual` **`59/60` (98.3%)** vs `v2_single` `53/60` (88.3%).
- Slower `6%` R/B AWB convergence ramp over `0.40–0.60 s` (`12–18` frames): `v2_dual` **`60/60` (100.0%)** vs `v2_single` `19/60` (31.7%).
- High-frequency periodic AWB hunting (`2.3–2.9 Hz` / `138–174 BPM`): both `v2_dual` and `v2_single` **`60/60` (100.0%)**.
- Single 1-frame `10%` multi-ROI impulse flash on clean pulse: `v2_dual` triggers `54/60` (`v2_single` `14/60`), whereas `awb_trimmed_ramp` ignores `100%` (`0/60`) — documenting the exact impulse-flash sensitivity trade-off of O(T) box-mean smoothing.

### Remaining limits and integration recommendation

- **Remaining limits.**
  1. All benchmarks use synthetic 3-ROI RGB traces and public analytic rankers (`synthetic_ranker_weights()` + secondary balanced multichannel ranker), not frozen private `v0.4` model weights, real Haar-cascade ROI box jitter, H.264/HEVC codec compression, or physical MacBook/USB/Continuity cameras.
  2. Box-mean `awb_coherent_v2_dual` triggers on large single-frame camera-wide flashes (`54/60` on a 1-frame `10%` R/B impulse); if real cameras produce isolated 1-frame AE/AWB glitches on otherwise clean sessions, substituting a 3-tap median prefilter or trimmed-mean short window would be needed (at modest CPU cost).
  3. Rejecting isolated mild `3–8%` single AWB steps trades away `mac_linear`'s `81.7–88.3%` accurate recovery on strong-pulse single-step windows in order to eliminate both periodic AWB hunting FAR (`50/780` → `0/780`) and single-step no-pulse FAR (`4/180` → `0/180`); real-camera uncontrolled-lighting traces should verify mild single-step incidence before locking production thresholds.
- **Integration recommendation (clear go/no-go for `mac_app` / `macpulse`).**
  - **Recommended winning guard: `awb_coherent_v2_dual`** (`detect_awb_coherent_v2_dual` in [`experiments/vfr_colorspace/awb_guards.py`](../experiments/vfr_colorspace/awb_guards.py): O(T) stacked `np.cumsum` dual-scale `W = 6` / `W = 10` + `W_edge = 3` on `ln(R/G), ln(B/G), ln(R/B), ln(G)`, symmetric same-sign flanking ramp cancellation, VFR-safe `max(lag-1, lag-2)` MAD noise-adaptive SNR gating, and branchless 3-of-3 / 2-of-3 multi-ROI sign coherence).
  - **Why `v2_dual` over `v2_single`:** Identical `0.0%` FAR (`0/780` hunting, `0/180` single-step no-pulse) and `0.0%` false abstention (`0/540` `σ = 0.65–1.00`, `0/180` `σ = 1.50`, `0/240` `low_snr_vfr`/`b1`, `0/360` flushing, `0/360` clean/single-ROI glitch), `0.00 BPM` MAE / `0.0 pp` within-5 regression vs `mac_linear`, AND markedly better capture of realistic `0.40–0.60 s` AWB convergence ramps (`60/60` vs `19/60`) and `+3%` single-channel steps (`59/60` vs `53/60`) for only `+0.044 ms` extra CPU (`0.602 / 0.657 ms` p50/p95 primary, `0.754 / 0.901 ms` held-out; `+0.47 ms` over `mac_linear`, well inside `< 1.0 ms` / `< 2.0 ms`).
  - **Integration path (not applied in this sprint):** Ready to integrate as a ~35-line pure-NumPy `"awb_step"` guard inside `macpulse/features.py:resample` (right after the existing `p95 color_jump` check, preserving `mac_linear` resampling unchanged) **after** one owner-local parity/calibration check against the frozen private `v0.4` weights and short real MacBook/USB/Continuity uncontrolled-lighting recordings (with an explicit regression check confirming `macpulse/verify.py` and `mac_app/test_real_model_parity.py` remain green).

