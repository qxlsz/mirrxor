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
python3.13 -m unittest mac_app.test_lan mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality
QT_QPA_PLATFORM=offscreen <venv>/bin/python -m unittest macpulse.test_fixtures mac_app.test_lan mac_app.test_app mac_app.test_pairing mac_app.test_comparison mac_app.test_camera_resume mac_app.test_camera_bridge mac_app.test_receiver mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality mac_app.test_v4_interactions mac_app.test_loop mac_app.test_close mac_app.test_portability mac_app.test_offline calibration.test_baseline calibration.test_personal calibration.test_consent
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

## Session coverage

The Session card shows where capture time went.
[`session_quality.py`](../mac_app/session_quality.py) works it out from existing capture
events. It is read-only, so nothing it counts reaches capture, readings, Watch pairs or
the profile. It is kept in memory and cleared by Reset, hide, minimize, close and Erase.

| Part | Time spent |
| --- | --- |
| Fresh | With a reading on screen |
| Warm-up | Starting, or collecting a 20-second window |
| Withheld | With frames but no reading: no face, motion, a weak signal or another failed check |
| Lost | With looped, frozen, repeated or missing frames, or until a failure was noticed |
| Not ready | Waiting for permission, the camera or the model |
| Unknown | In a state the app cannot name |

29 December 2026, `qxlsz/sprint-quality-integration`. Adds 12e5ad1 and abc0f53 to 84c4340.

- **Claim and gap.** The parts add up to the session timer, and Fresh matches the screen.
  The two commits were written without the replay guard and provisional pairs. Ported as
  they were, all 152 tests passed, yet two things were wrong and one label had to change.
  - A looped camera counted as Unknown, because the guard's `stale` status was new.
  - If a busy window handled the permission message late, up to 0.55 seconds counted twice.
  - "Watch accuracy" headed the error figures. Every pair here is provisional.
- **Closest alternative.** The card's count of usable windows, or
  [freeze time in WebRTC](https://www.w3.org/TR/webrtc-stats/#dom-rtcinboundrtpstreamstats-freezecount),
  which looks only at the time between frames. Each row is 56 synthetic seconds through
  the real capture loop, six of them with the fault.

  | Fault | Usable windows | WebRTC freeze time | Reading on screen | Coverage |
  | --- | --- | --- | --- | --- |
  | None | 37 of 37 | 0 s | 36.0 s | Fresh 36.0 s |
  | Loop of 20 frames | 11 of 11 | 0 s | 10.5 s | Fresh 10.5 s, Lost 5.5 s |
  | Still picture | 11 of 11 | 0 s | 10.0 s | Fresh 10.0 s, Lost 6.0 s |
  | No face | 12 of 12 | 0 s | 10.2 s | Fresh 10.2 s, Withheld 5.9 s |
  | Two frames a second | 33 of 37 | 4.5 s | 32.0 s | Fresh 32.0 s, Withheld 4.0 s |

  Neither alternative notices the loop, the still picture or the missing face.
- **Decisive test.** Compare coverage with two things it does not use: the dashboard's own
  timer and the reading on screen. If they disagreed, coverage would have to be measured
  from the display instead. `SessionQualityUI.test_random_sessions_match_the_timer_and_the_screen`
  covers 160 random runs with late messages, stalls, crashes, hides and clock jumps of an
  hour. `WorkerToDashboard` covers every message of a replay in both synthetic model formats,
  and of a still picture, a missing face and half-second gaps, through the real decoder.
- **Result.** They agree. All 159 synthetic tests pass, forwards and backwards. Sixteen
  faults added on purpose, one at a time, each fail a test. Switching the tracker off
  changes nothing else on the dashboard. Personalize stays paused, and Erase clears
  coverage too.
- **Coverage is not accuracy.**
  [El-Yaniv and Wiener](https://www.jmlr.org/papers/volume11/el-yaniv10a/el-yaniv10a.pdf)
  (2010, definitions 1 and 2) define coverage as how often a classifier answers, and risk
  as its average loss on those answers. This measures only the first. The pair row and the
  coverage row both say "(not accuracy)".
- **Limits.**
  - Synthetic input only. No camera, person or real weights, and the app was not rebuilt.
  - Fresh does not mean live or correct. Loops of 20 seconds or more, and re-encoded ones,
    can pass the [replay check](../mac_app/LOOP.md) and count as Fresh. So do the first
    0.55 seconds of any loop, while the old reading is still on screen.
  - Gaps of up to 0.55 seconds do not show. The bridge does not use Apple's
    [dropped-frame callback](https://developer.apple.com/documentation/avfoundation/avcapturevideodataoutputsamplebufferdelegate/captureoutput(_:diddrop:from:)),
    so the app sees only the time between frames.
  - When capture fails, the time since the last frame counts as Lost, although the old
    reading was still on screen.
  - Time before Start is not counted. abc0f53 also counted blocked attempts. That measured
    clicks, not time, so it is gone.
- **Merging.** While this was tested, `qxlsz/sprint-mac-integration` took in camera-resume.
  The telemetry only adds lines to `app.py`, so a trial merge with that branch at db59867
  leaves two small conflicts, both in lists of test commands. The telemetry tests then fail
  until two things are added, and pass with them unchanged.
  1. Where Start begins a new session after a clock change, also call `self.quality.reset()`.
  2. Name the two new stop reasons, an interrupted camera and an interrupted stream, in
     `classify_capture_error`.
- **Next decision.** Whether to merge this into `qxlsz/sprint-mac-integration` before the
  one rebuild proposed [below](#integration-record). Merging first is better. Otherwise the
  rebuilt app has no coverage, and showing it needs a second build and check on the Mac.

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

## Private LAN interface selection

29 December 2026, `qxlsz/sprint-lan-choice`. Fixes the `en0`–`en2` receiver limitation
documented at `e97d679` by replacing the hardcoded `en0..en2` `ipconfig getifaddr` loop in
[`mac_app/watch_relay.py`](../mac_app/watch_relay.py) with a pure stdlib interface
inventory model ([`mac_app/lan.py`](../mac_app/lan.py)) and an explicit modal consent and
LAN choice dialog ([`mac_app/lan_ui.py`](../mac_app/lan_ui.py),
[`mac_app/app.py`](../mac_app/app.py)).

- **Claim and gap.** Prior `watch_relay.py:_address()` probed only `en0`, `en1`, and `en2`
  and bound the first RFC1918 IPv4 it found. Macs connected only via a USB-C or
  Thunderbolt Ethernet adapter at `en3+` failed with `"No private LAN available. Use
  manual entry or CSV."`, while multi-LAN Macs silently bound the first interface without
  confirming which network was exposed.
- **Closest alternative.**
  1. *Widening the `ipconfig getifaddr` loop to `en0..en15` and returning the first RFC1918
     match:* unblocks `en3+` on single-LAN Macs, but silently chooses the wrong interface on
     multi-LAN Macs, cannot exclude `iPhone USB`, `Bluetooth PAN`, `Thunderbolt 1`, or
     inactive `en*` ports, and opens a listener without confirming the bind target.
  2. *Enumerating all OS interfaces and filtering by RFC1918 alone:* exposes VPN tunnels
     (`utun*`, `ipsec*`, `wg*`), VM/container bridges (`vmenet*`, `vmnet*`, `bridge100`,
     `docker*`), and Apple internal interfaces that routinely hold `10/8`, `172.16/12`, or
     `192.168/16` addresses.
  3. *Binding `0.0.0.0`:* violates single-interface isolation and exposes the listener on
     every interface simultaneously.
- **Design invariants.**
  - *Injected inventories and on-demand discovery:* `mac_app/lan.py` imports stdlib only
    (no `socket`, `ssl`, `cryptography`, `PySide6`, or `ctypes`), accepts injected
    `InterfaceRecord` inventories or a mocked runner, and performs zero discovery during
    app launch, camera `Refresh`, `Start`, `Stop`, or `Reset`.
  - *Strict allowlist and exclusions:* only active, running, up `en<N>` interfaces
    (excluding `iPhone USB`, `iPad USB`, `Bluetooth PAN`, `Thunderbolt Bridge`, bare
    `Thunderbolt <N>`, VPN/tunnel/bridge/VM/internal/loopback interfaces) with canonical
    RFC1918 host IPv4 addresses are eligible. `0.0.0.0`, `127.0.0.0/8`, `169.254.0.0/16`,
    CGNAT `100.64.0.0/10`, public, multicast/reserved, IPv6, network/broadcast, and
    duplicate addresses are excluded. `Receiver("127.0.0.1")` remains allowed solely for
    explicit loopback testing.
  - *Explicit user choice and no automatic exposure:* clicking **Link iPhone** inspects
    local interfaces on demand and opens `LanChoiceDialog` with **Cancel** as the default
    button. With multiple eligible LANs, **Open listener** stays disabled until the user
    explicitly selects an interface, and `Receiver.start()` raises
    `MultipleLanChoicesError` without creating a socket if called without an explicit
    selection. Cancelling, stopping, or hiding closes dialogs and leaves zero listeners.
  - *Pairing secrets out of diagnostics:* `Receiver` never stores the pairing URI, TLS
    pin, or bearer token on instance attributes, `repr()`, or `diagnostics()`; `Dashboard`
    wipes `QMessageBox.informativeText` on close or `unlink()` and keeps all secrets out
    of `note`, status text, and `LanInventory.diagnostic_summary()`.
- **Decisive test.** Verified offline in an isolated temporary Python 3.13 venv built from
  cached wheels (`--no-index`), with mocked interfaces/sockets (no live discovery, no
  cameras, no non-loopback OS sockets), under `mac_app/offline.sb`:
  - `mac_app.test_lan` (**10/10**, pure stdlib): USB Ethernet `en5`/`en12` discovery with
    `en0`–`en2` inactive, multi-LAN natural ordering and forced explicit choice, 19
    inappropriate address cases, 23 inappropriate interface cases (including RFC1918 VPN,
    VM/bridge, `iPhone USB`, `Bluetooth PAN`, bare `Thunderbolt 1` vs eligible
    `Thunderbolt Ethernet Slot 1`), mocked `ifconfig -a` + `networksetup` parsing and
    fallback, strict `validate_bind_host`, secret-free diagnostics/sanitizer, and AST
    stdlib purity check.
  - `mac_app.test_receiver` (**7/7**): mocked-socket binding to USB Ethernet `en5`
    (`10.0.20.15`), refusal to bind implicitly on multi-LAN or excluded/mismatched
    interface/host pairs with zero sockets created, `NoPrivateLanError` with zero sockets,
    rejection of 8 inappropriate explicit hosts before socket/TLS creation, secret-free
    `Receiver` diagnostics/`__dict__`, plus existing loopback TLS authentication and stream
    checks.
  - `mac_app.test_app` (`LanChoiceUI`, **4/4** real offscreen PySide6): zero LAN discovery
    or listener creation during init/`Refresh`/`Start`/`tick`/`Stop`/`Reset`; USB Ethernet
    `en5` cancel-then-confirm flow with offscreen `grab()` render and immediate link text
    clearing; multi-LAN dialog with **Open listener** disabled until explicit pick,
    unselected `accept()` rejection, and excluded VPN/`iPhone USB` hidden; no-LAN guidance,
    bind-error cleanup, stop-during-choice-dialog abort, and stop-during-link-dialog secret
    wipe.
  - Full sandboxed public-CI suite (`macpulse.test_fixtures`, `mac_app.test_lan`,
    `mac_app.test_receiver`, `mac_app.test_app`, `mac_app.test_pairing`,
    `mac_app.test_preflight`, `mac_app.test_camera_status`, `mac_app.test_loop`,
    `mac_app.test_portability`, `calibration.test_baseline`, `calibration.test_personal`,
    `calibration.test_consent`): **151/151** passed in both forward and reverse order inside
    `mac_app/offline.sb`; unsandboxed `mac_app.test_offline` passed **2/2** (**153/153**
    total); `mac_app.test_real_model_parity` skipped cleanly (**3/3**); pure-stdlib suite
    passed **89/89**; `mac_app.portability --source .` reported `0` errors / `0` warnings;
    `compileall` and `swiftc -typecheck` passed.
- **Limits.**
  - Tested strictly on synthetic interface inventories, mocked `ifconfig`/`networksetup`
    outputs, mocked sockets for non-loopback RFC1918 addresses, and `127.0.0.1` loopback
    TLS. No physical USB-C Ethernet dongle, real multi-LAN router, macOS Local Network
    privacy prompt, macOS Firewall dialog, or real iPhone WatchReference connection ran here.
  - Hardware-port labeling and non-LAN port exclusion rely on macOS
    `networksetup -listallhardwareports` naming conventions; unrecognized active `en<N>`
    USB adapters fall back to generic `Ethernet (enN)` / `Private LAN (enN)` labels and
    still require explicit user confirmation.
  - `watch_reference/watch_relay.py` on the separate `qxlsz/sprint-watch-dryrun` branch
    was not modified in this branch.
- **Next decision.** Verify on a physical Apple Silicon Mac with a USB-C Ethernet adapter
  (`en3+`) and active Wi-Fi (`en0`) against WatchReference `1b9a41d`+ over a private LAN
  (confirming real `ifconfig`/`networksetup` output, macOS Local Network prompt, and
  explicit selection of the iPhone's subnet), then decide whether to mirror the updated
  receiver contract into `watch_reference/watch_relay.py` when integrating branches.

## Mac v4 integration record

29 December 2026, `qxlsz/sprint-mac-v4-merge`. Combines three independently verified Mac
deliverables onto `origin/qxlsz/sprint-mac-v3` (`b017d59`):

- `origin/qxlsz/mac-trace-kit` (`5ba3b0e`): per-session Trace opt-in, post-session
  Preview, separate local vs. research-handback consent, 10 Hz centered green AC export,
  and `mac_app.test_comparison`.
- `origin/qxlsz/sprint-lan-choice` (`63ec546`): pure-stdlib `mac_app/lan.py`, explicit
  multi-LAN selection modal `mac_app/lan_ui.py`, multi-LAN-safe `mac_app/watch_relay.py`,
  and `mac_app.test_lan`.
- `origin/qxlsz/sprint-quality-integration` (`0fd1d26..bff312a`): read-only in-memory
  session coverage (`mac_app/session_quality.py`, `charts.coverage`) with looped-frame
  (`stale`) and late-permission double-count fixes, and `mac_app.test_session_quality`.

### Pre-test risks, hypotheses, and pass/fail criteria

- **Claim and gap.** Each branch passed in isolation on its own base (`db59867`, `a74f1be`,
  `84c4340`), but none ran together on `b017d59`. Merging them creates six cross-feature
  surfaces where stale state, silent regressions, or broken v3 safety invariants can slip
  past branch-local unit tests:
  1. **Trace + Coverage + Loop detection (`H1`):** Arming Trace (`include_signal=True`),
     streaming synthetic frames through replay/loop (`stale`), frozen, and repeated-frame
     faults, and recovering must (a) forward `include_signal=True` to the worker, (b) record
     fault time under `Lost` without `Unknown` buckets or double-counting, (c) exclude
     looped/frozen frames from `Session.windows` and Trace JSON, (d) keep Trace JSON
     allowlisted with relative times and `provisional: true` Watch matches, and (e) render
     both `Capture coverage (not accuracy)` and `Trace in memory · Reset clears` cleanly.
  2. **Multi-LAN switch + Watch Relay + Trace + Coverage (`H2`):** On a multi-LAN host,
     **Link iPhone** must perform discovery only on demand, default to Cancel with **Open
     listener** disabled until explicit interface selection, bind only the selected RFC1918
     interface, propagate relay `received` timestamps into Trace `age_at_receipt_s`, allow
     switching interfaces (End link -> Link iPhone -> second interface, or cancelling)
     without mutating `Session.windows`, Trace opt-in/signal state, or `SessionQualityTracker`
     coverage, and keep `watchref://`, TLS pins, and tokens out of `ui.note`,
     `Receiver.diagnostics()`, `quality_summary()`, and Trace JSON.
  3. **Clock discontinuity / sleep restart + Trace + Coverage (`H3`):** Restarting via
     **Start** after a wall-clock jump or sleep (`_clock_discontinuity=True`) must clear
     `Session` (including Trace opt-in and 10 Hz signal collection so the next worker gets
     `include_signal=False`), reject any open `trace_dialog`, and call `quality.reset()` so
     `elapsed` and `quality_summary().active_seconds` both restart from `0`.
  4. **Erase profile + paused Personalize + Trace + Coverage + Multi-LAN (`H4`):**
     `profile_ui.PAUSED` stays `True` (no opt-in, no writes, no saved correction).
     Confirming **Erase profile** while Trace is armed/populated, Coverage is non-zero, and
     a multi-LAN relay listener is open must delete profile files, close the relay listener
     and wipe link secrets, reject open dialogs, clear `Session` (windows, provisional
     pairs, `camera_category`, `include_signal`), and reset Coverage to zero.
  5. **Window-close finality + Trace + Coverage + Multi-LAN (`H5`):** Calling `close()`
     during active capture with Trace armed, Coverage non-zero, and a multi-LAN relay open
     must stop the worker, close the relay and wipe link text, reject open dialogs, reset
     `Session` and Coverage, ignore all subsequent `find()`, `toggle()`, `link()`,
     `comparison()`, `accept()`, `tick()`, and `applicationStateChanged` calls, and allow
     `Dashboard` garbage collection with zero `RuntimeWarning`s.
  6. **Build gates, sandbox, portability, and v3 invariants (`H6`):** `mac_app/Build.command`
     must stop at the first failed step, include all v4 synthetic suites and the mandatory
     `MIRRXOR_REQUIRE_REAL_MODELS=1` parity gate while keeping `mac_app.test_soak` out of
     the build, preserve `mac_app/Pulse.spec` CI-inventory omission (`b017d59`), pass
     `mac_app.portability --source .` with 0 errors and 0 warnings, pass `compileall` and
     `swiftc` (`-typecheck` and `-emit-object`), and pass full forward and reverse runs
     inside `mac_app/offline.sb` plus unsandboxed `mac_app.test_offline`.
- **Closest rival.** Resolving textual merge conflicts and running only the three
  branches' existing tests without cross-feature interaction tests (`H1`–`H5`), or
  performing three separate owner-local app rebuilds instead of one integrated v4 rebuild.
- **Pass/fail criteria (fixed prior to testing):**
  - *Pass (ready for single owner-local Pulse v4 rebuild):* All existing suites plus
    `mac_app.test_v4_interactions` pass 100% forward and reverse under `mac_app/offline.sb`
    (`0` failures, `0` errors, `0` unexpected skips), unsandboxed `mac_app.test_offline`
    passes `2/2`, `mac_app.test_soak` passes cleanly, `mac_app.test_real_model_parity`
    skips cleanly without `.private/macpulse` and fails when `MIRRXOR_REQUIRE_REAL_MODELS=1`,
    `Build.command` dry step-failure checks pass, `mac_app.portability --source .` reports
    `0` errors and `0` warnings, `compileall` and `swiftc` succeed, and every commit on
    `qxlsz/sprint-mac-v4-merge` carries `qxlsz <qxlsz@users.noreply.github.com>` as both
    author and committer.
  - *Fail (hold rebuild):* Any failure in `H1`–`H6`, any cross-feature state leakage or
    secret exposure, any broken v3 invariant, or any build/portability regression.
- **Status:** Pre-test hypotheses and pass/fail criteria were committed at `cebda7b` before
  adding `mac_app/test_v4_interactions.py` or executing the combined offline suite.

### Conflict resolutions and integration adjustments

1. **Merge of `origin/qxlsz/mac-trace-kit` (`5ba3b0e`):** Clean merge onto `b017d59`.
   Pure-stdlib verification (`python3.13 -m unittest mac_app.test_camera_status`) caught
   two Qt-free compatibility regressions introduced by `5ba3b0e`: top-level
   `from .comparison_ui import comparison` in `mac_app/app.py` imported extra
   `PySide6.QtWidgets` classes outside the Qt-free stub set (moved to a lazy import inside
   `Dashboard.comparison()`, matching `personalize()` and `link()`), and `_FakeWidget` in
   `mac_app/test_camera_status.py` needed a `setToolTip` stub for `self.save.setToolTip(...)`.
2. **Merge of `origin/qxlsz/sprint-lan-choice` (`63ec546`):** Resolved 4 textual conflicts:
   - `mac_app/app.py`: kept all v3 camera-resume/close-finality fields alongside
     `lan_choice_dialog`, `lan_inventory_provider`, and `receiver_factory`, and extended
     close finality (`self._closed`) to `link()`, `accept()`, and `tick()`.
   - `mac_app/Build.command`, `mac_app/README.md`, `docs/mac-camera-preflight.md`: combined
     all v3 and v4 offline test lists and preserved both `Closing the window` / soak records
     and `Private LAN interface selection`.
3. **Merge of `origin/qxlsz/sprint-quality-integration` (`0fd1d26..bff312a`):** Resolved
   3 textual conflicts (`mac_app/test_app.py` keeping both `LanChoiceUI` and
   `SessionQualityUI`, plus test-command lists in `mac_app/README.md` and
   `docs/mac-camera-preflight.md`) and applied the two integration fixes noted at `bff312a`
   plus trace hygiene:
   - `mac_app/app.py`: inside `Dashboard.toggle()` on `self._clock_discontinuity`, added
     `self.quality.reset()` and defensive `self.trace_dialog.reject()` alongside
     `self.session = Session()` and `self.elapsed = 0`.
   - `mac_app/session_quality.py`: added `"camera interrupted"` (`camera_interrupted`) and
     `"capture stream interrupted"` (`capture_stream_interrupted`) under
     `QualityCategory.CAMERA_LOSS` in `classify_capture_error`.
   - `mac_app/Build.command`: added `mac_app.test_comparison`, `mac_app.test_lan`,
     `mac_app.test_session_quality`, and `mac_app.test_v4_interactions` to the required
     pre-packaging test line while preserving the mandatory real-weight parity step
     (`MIRRXOR_REQUIRE_REAL_MODELS=1 MIRRXOR_REAL_MODEL_DIR=.private/macpulse`) and keeping
     `mac_app.test_soak` out of the build.

### Verification results

Executed offline in an isolated temporary Python 3.13.18 venv populated strictly from local
cached pip wheels (`--no-index`, pinned `mac_app/requirements.txt`, removed after testing),
with `QT_QPA_PLATFORM=offscreen`, zero cameras, zero private weights, and zero external
network access:

- **Cross-feature v4 interactions (`mac_app.test_v4_interactions`, under `mac_app/offline.sb`):**
  **6/6 passed** (`H1` Trace + Coverage + loop/frozen/repeated recovery + charts render;
  `H2` Multi-LAN choice/switch + Watch relay receipt ages + Coverage isolation + secret
  hygiene; `H3` Sleep/clock-discontinuity restart clearing Trace + Coverage +
  interruption classification; `H4` Erase + paused Personalize clearing profile, Trace,
  Coverage, and active multi-LAN relay; `H5` Window-close finality + weakref GC with zero
  `RuntimeWarning`s; `H6` `Build.command` & `Pulse.spec` v3/v4 gates).
- **Combined sandboxed synthetic suite (`mac_app/offline.sb`, 18 modules):**
  - **Forward order:** **208 run** (**207 passed**, **1 skipped** for optional `gguf`
    package not in `mac_app/requirements.txt`, `0` failures, `0` errors) in 38.6 s.
  - **Reverse order:** **208 run** (**207 passed**, **1 skipped** for optional `gguf`,
    `0` failures, `0` errors) in 38.6 s.
  - Per-module counts: `macpulse.test_fixtures` (10: 9 passed, 1 skipped optional `gguf`),
    `mac_app.test_lan` (10), `mac_app.test_app` (37), `mac_app.test_pairing` (12),
    `mac_app.test_comparison` (6), `mac_app.test_camera_resume` (10),
    `mac_app.test_camera_bridge` (6), `mac_app.test_receiver` (7),
    `mac_app.test_preflight` (18), `mac_app.test_camera_status` (13),
    `mac_app.test_session_quality` (19), `mac_app.test_v4_interactions` (6),
    `mac_app.test_loop` (6), `mac_app.test_close` (2), `mac_app.test_portability` (16),
    `calibration.test_baseline` (6), `calibration.test_personal` (10),
    `calibration.test_consent` (14).
- **Unsandboxed sandbox-verification suite (`mac_app.test_offline`):** **2/2 passed**.
- **Bounded offline soak & MLX timing suite (`mac_app.test_soak`, under `mac_app/offline.sb`):**
  **5/5 passed** (9.8 s).
- **Pure-stdlib suite (no Qt/MLX/numpy, `python3.13`):** **106/106 passed** across
  `mac_app.test_lan` (10), `mac_app.test_preflight` (18), `mac_app.test_camera_status` (13),
  `mac_app.test_session_quality` (19), `mac_app.test_portability` (16),
  `calibration.test_baseline` (6), `calibration.test_personal` (10), and
  `calibration.test_consent` (14).
- **Real-weight parity gate (`mac_app.test_real_model_parity`, under `mac_app/offline.sb`):**
  skips cleanly (**3/3 skipped**) when `.private/macpulse` is absent and fails loudly
  (**3/3 errors**) when `MIRRXOR_REQUIRE_REAL_MODELS=1`.
- **`Build.command` dry step-failure & wiring checks (`BuildCommandWiringTests`):**
  **4/4 passed** (`zsh -n`, all 11 step-failure cutoffs, `swiftc` `@rpath/Camera.dylib`
  metadata, and relocation gate pass/fail before `ditto`).
- **Portability, compilation, and Swift checks:** `mac_app.portability --source .`
  passed with **0 errors, 0 warnings**; full scan of all non-test source files in
  `mac_app/`, `macpulse/`, and `calibration/` found **0** host/CI path leaks;
  `compileall -q macpulse mac_app calibration`,
  `swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift`, and
  `swiftc -O -parse-as-library -emit-object -target arm64-apple-macos15.0 -o /dev/null mac_app/Camera.swift`
  all exited `0`.

### Limits and rebuild-readiness decision

- **Limits:** All tests above used synthetic fixtures, injected clocks/inventories, mocked
  sockets for RFC1918 LAN interfaces (real TLS only on `127.0.0.1` loopback), and offscreen
  Qt. No real frozen Pulse v0.4 weights, real-weight parity execution, physical camera
  capture, macOS sleep/wake or Continuity Camera transitions, physical USB-C Ethernet
  multi-LAN pairing with iPhone WatchReference, PyInstaller `.app` rebuild, code signing,
  or second-Mac Gatekeeper verification ran here.
- **Decision (ready for single owner-local Pulse v4 rebuild):** **Go for one owner-local
  Pulse v4 rebuild** on the owner's Mac using `mac_app/Build.command` with authorized
  `.private/macpulse/model.{safetensors,gguf}`. Every pre-declared `H1`–`H6` pass criterion
  met, all v3 safety invariants remain intact, and the only remaining gates require real
  weights, signing, and physical Apple Silicon / iPhone hardware.

## Incremental provisional stats integration and sandboxed soak build gate

29 December 2026, `qxlsz/sprint-mac-perf-gate` (based on `origin/qxlsz/sprint-mac-v3`
`b017d59`). Integrates `ExactIncrementalSession` (from `origin/qxlsz/sprint-stats-latency`
`e361063`) directly into [`mac_app/session.py`](../mac_app/session.py) and
[`mac_app/charts.py`](../mac_app/charts.py), and wires `mac_app.test_soak` (from
`origin/qxlsz/sprint-mlx-soak` / `db59867`) into
[`mac_app/Build.command`](../mac_app/Build.command) under
[`mac_app/offline.sb`](../mac_app/offline.sb). Real-model weights, consent flows, Erase
behavior, paused Personalize (`PAUSED = True`), and provisional pairing labels are
untouched.

- **Claim and gap.** On `b017d59`, every Qt paint runs three O(N) scans over
  `Session.pairs` (`Session.stats()`, `max(ui.session.pairs, key=lambda w: w.end)`, and
  `sum(w.typed for w in s.pairs)`), adding linear per-paint overhead on dense multi-hour
  Watch sessions, while `mac_app/Build.command` did not run `mac_app.test_soak` under
  `mac_app/offline.sb`, leaving multi-hour memory/paint/stall/MLX-timing regressions
  ungated before packaging.
- **Closest alternatives (rivals evaluated before editing):**
  1. *Unmodified `b017d59` baseline*: zero integration risk, but keeps O(N) per-paint
     scans (`3.39 ms` p50 / `4.52 ms` p99 summary scan; `9.65 ms` p50 / `13.45 ms` p99
     offscreen Qt paint at 12 h dense load) and leaves `test_soak` outside `Build.command`.
  2. *Lazy dirty-flag cache over linear recomputation* (`DirtyCacheSession` from
     `e361063`): preserves exact baseline arithmetic, but fails the 30 Hz paint + 1 Hz
     arrival p99 tail-latency gate (`1.0×` p99 speedup, every Watch arrival triggers a
     full O(N) scan). Rejected.
  3. *Naive float64 running sums* (`NaiveFloatIncrementalSession` from `e361063`): O(1)
     read/write and O(1) memory, but drifts under subtraction/cancellation (`>1e-12` to
     `2.5e-10` under catastrophic 2,000-pair conflict cancellation). Rejected.
  4. *O(N)-indexed exact incremental* (`IndexedExactIncrementalSession` from `e361063`):
     adds O(1) conflict removal and O(log N) cancel-of-latest recovery, but adds `+50.6%`
     (`+6.16 MiB`) heap overhead at 12 h, failing the `≤5%` memory-overhead cap. Rejected.
  5. *Wire `test_soak` unsandboxed, or pass `-D PRIVATE="$(pwd -P)/.private"` to
     `offline.sb`*: unsandboxed drops camera/network/weight isolation during soak;
     denying all of `.private` blocks executing `.private/package/bin/python` itself inside
     `Build.command`. Passing `-D PRIVATE="$(pwd -P)/.private/macpulse"` denies real model
     weights while letting `.private/package/bin/python` and Metal GPU run cleanly under
     unmodified `mac_app/offline.sb`.
- **Locked hypotheses, predictions, and pass/fail criteria (fixed prior to editing/testing):**
  - *H1 (Bit-exact parity)*: `ExactSum` (Shewchuk adaptive exact floating-point expansion)
    Watch/typed buckets, O(1) `typed_count()`, and lazy `_latest_pair` invalidation match
    a `math.fsum` linear scan with `0` mismatches across delayed arrivals, duplicates,
    whole-second cross-source cancellation, typed→Watch overwrites, typed/Watch conflicts,
    Watch-to-typed fallback, cancel-of-latest + insert-while-dirty, 2,000-pair
    catastrophic cancellation, CSV import/export, resets, 50-seed fuzzing (>50k ops), and
    12-hour dense load.
  - *H2 (12-hour latency & memory)*: `≥10×` speedup (predicted `≥100×`) on BOTH p50 and
    p99 for 30 Hz paint summary + 1 Hz Watch arrivals at 12 h (`43,200` windows, `~32.9k`
    pairs); measurable drop in offscreen `Dashboard.grab()` paint latency well inside the
    `33.3 ms` 30 fps budget; normal `pair()` write p50 `<20 µs`; 12 h heap delta `≤+5%`
    (predicted `<+64 KiB`) with `>95%` reclamation on `reset()`.
  - *H3 (Sandboxed soak build gate)*: `mac_app.test_soak` passes under `mac_app/offline.sb`
    within the 768 MiB RSS / 90 s caps, and a simulated soak failure stops
    `mac_app/Build.command` cleanly before `test_real_model_parity`, `swiftc`, `PyInstaller`,
    and `ditto`.
  - *Integration gate*: Keep only if H1, H2, H3, and 100% of forward/reverse sandboxed
    synthetic tests + unsandboxed `test_offline`/`test_portability` + portability source
    audit + `compileall` + `swiftc -typecheck` pass with zero safety/privacy regressions.
- **Measured BEFORE vs AFTER integration (12-hour dense load: `43,200` windows, `32,854`
  pairs, `34,560` usable, `41,324` overlap, `205` disputed, `36` typed; Python 3.13.18,
  MLX 0.29.3, PySide6 6.8.3, `arm64` macOS, latency timed with `tracemalloc` off under
  `mac_app/offline.sb`):**

  | Metric | BEFORE (`b017d59` linear scan) | AFTER (`Session` Shewchuk incremental + `charts.py`) | Delta / Speedup |
  | --- | ---: | ---: | ---: |
  | 12 h `stats()` exact value | `(32818, 4.897612590651472, 1.6264565177646415)` | `(32818, 4.897612590651472, 1.6264565177646415)` | **Bit-exact (`0` err)** |
  | 30 Hz + 1 Hz summary p50 / p99 | `3.3865 ms` / `4.5223 ms` | `0.000208 ms` / `0.000375 ms` | **`16,281×` / `12,059×`** |
  | 30 Hz + 1 Hz summary max / 20 s CPU | `5.5667 ms` / `2,143.83 ms` | `0.002042 ms` / `0.1367 ms` | **`2,726×` / `15,683×`** |
  | Qt offscreen `Dashboard.grab()` p50 / p99 | `9.6520 ms` / `13.4530 ms` | `5.2167 ms` / `7.2955 ms` | **`-46.0%` (`1.85×`) / `-45.8%` (`1.84×`)** |
  | Qt offscreen `Dashboard.grab()` max / 5 s CPU | `13.7275 ms` / `1,517.33 ms` | `7.4599 ms` / `801.40 ms` | **`-45.7%` / `-47.2%`** |
  | Post-stop 5,000-row CSV load / first read | `58.697 ms` / `3.4239 ms` | `59.270 ms` / `0.006208 ms` | `+1.0%` / **`552×`** |
  | 12 h Watch insert / typed→Watch overwrite p50 | `0.958 µs` / `1.000 µs` | `1.458 µs` / `1.875 µs` | `+0.50 µs` / `+0.88 µs` (`<20 µs`) |
  | 12 h conflict mid / cancel-latest + summary p50 | `400.83 µs` / `4,638.79 µs` | `401.67 µs` / `1,974.17 µs` | `+0.2%` / **`2.35×` faster** |
  | 12 h `Session` Python heap (`tracemalloc`) | `12,749,304 B` (`12.1587 MiB`) | `12,750,192 B` (`12.1595 MiB`) | **`+888 B` (`+0.87 KiB`, `+0.0070%`)** |
  | `reset()` heap reclamation | `99.99%` | `99.99%` | Unchanged |

- **Decisive tests and verification counts:**
  - `mac_app/test_pairing.py` (`IncrementalStatsParity`): verifies `ExactSum` extreme-scale
    cancellation (`1e-9` surviving 5,000 adds/subs of ~250), 2,000-pair catastrophic
    cancellation (where naive float64 drifts `>1e-12` while `Session` matches linear
    `math.fsum` exactly), delayed/overwrite/typed-conflict/Watch-to-typed-fallback/
    dirty-latest-insert edge cases, `charts.draw()` rendered label parity, `reset()`
    boundaries, and 50-seed randomized differential fuzzing (`>50,000` operations).
  - `mac_app/test_soak.py` (`test_12h_dense_watch_pairing_30hz_paint_parity_and_latency`):
    verifies 12-hour dense parity, `>50×` p50 and `>20×` p99 summary speedup, `<33.3 ms`
    median offscreen `Dashboard.grab()` paint, `<16 MiB` heap, and clean `reset()`.
  - `mac_app/test_portability.py` (`BuildCommandWiringTests`): verifies all 12 steps in
    `mac_app/Build.command` stop cleanly on first failure (including `mac_app.test_soak`
    at step 3 before `test_real_model_parity`, `swiftc`, `PyInstaller`, and `ditto`), plus
    `test_build_command_soak_line_runs_under_real_offline_sandbox_and_halts_on_failure`
    executing the real `sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb`
    line against a staged `.private/package/bin/python` to prove `.private/macpulse` is
    denied and a simulated soak failure stops the build before downstream commands.
  - Full verification run (all 0 failures, 0 errors):
    - Forward 15-module synthetic suite under `mac_app/offline.sb`: **163 tests** (`161 passed, 2 skipped` — optional `gguf` reader test and nested-sandbox test).
    - Reverse 15-module synthetic suite under `mac_app/offline.sb`: **163 tests** (`161 passed, 2 skipped`).
    - Standalone `mac_app.test_soak` under `mac_app/offline.sb`: **6/6 passed** (`8.8 s`).
    - `mac_app.test_real_model_parity` under `mac_app/offline.sb`: **3/3 skipped cleanly** (real weights inaccessible).
    - Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`: **19/19 passed** (`2` offline sandbox rules + `17` portability/wiring checks including the real `sandbox-exec` soak-gate test, `0` skipped).
    - `mac_app.portability --source .`: **PASS (0 errors, 0 warnings)**; `compileall` (`mac_app`, `macpulse`, `calibration`): pass; `swiftc -typecheck mac_app/Camera.swift`: pass.
- **Limits.**
  - All benchmarks and soak runs used synthetic windows, synthetic 35-float MLX fixtures,
    mocked camera/permissions, and offscreen Qt (`QT_QPA_PLATFORM=offscreen`); live macOS
    WindowServer compositing, physical camera cadence, and real trained weights were not
    exercised.
  - Incremental `Session` invariants require pair mutations to pass through `pair()`,
    `load()`, or `reset()`; external direct mutation of `Session.pairs` or `Window.watch`
    would desynchronize the accumulators (unused by production code, documented on
    `Session`).
  - Keeping O(1) memory preserves O(N) `list.remove(w)` (`~402 µs`) on mid-session
    conflicts and a single lazy `max(self.pairs)` (`~1.97 ms`) only when a conflict
    cancels the highest-`end` pair.
  - Because `mac_app.test_soak` includes wall-clock real-`QProcess` stall assertions
    (`sub_250` must not exceed the 550 ms watchdog), severe concurrent CPU contention on
    the build host can still cause a transient soak failure during `Build.command` (an
    intentional fail-closed tradeoff; rerun `Build.command` on an idle Mac if triggered by
    host load).
- **Integration decision.** **Integrate and keep.** All pre-locked parity, latency, heap,
  sandboxed soak-gate, and non-regression gates passed with wide margin. Next step is one
  owner-local private `Build.command` run with authorized `.private/macpulse/` weights and
  the second-Mac relocation/camera checklist.

## Mac v4 + incremental stats & sandboxed soak gate integration (`research-value-loop`)

29 December 2026, `qxlsz/sprint-mac-v4-perf`. Integrates
`origin/qxlsz/sprint-mac-perf-gate` (`f74916d`: Shewchuk `ExactSum` / `_ExactBucket`
incremental provisional statistics, O(1) `typed_count()`, lazy `latest_pair()` in
`mac_app/session.py` and `mac_app/charts.py`, plus the sandboxed `mac_app.test_soak`
build gate under `mac_app/offline.sb` in `mac_app/Build.command`) cleanly onto
`origin/qxlsz/sprint-mac-v4-merge` (`24a38e0`: Pulse v3 + Comparison Trace export +
Multi-LAN Watch relay selection + Session coverage).

### Pre-test risks, closest rivals, hypotheses, and pass/fail criteria

- **Claim and gap.** `f74916d` was verified on `origin/qxlsz/sprint-mac-v3` (`b017d59`),
  before `mac-trace-kit` (`5ba3b0e`), `sprint-lan-choice` (`63ec546`), and
  `sprint-quality-integration` (`bff312a`) were merged in `24a38e0`. Combining both
  branches introduces five concrete integration risks that neither branch tested alone:
  1. **Incremental stats vs. comparison trace serialization (`H1`):** `24a38e0` extended
     `Session.__init__` with `(camera_category, include_signal)`, `Window` with
     `(quality, status, signal, received)`, and `Session.pair`/`load` with
     `*, received=None`. Merging `f74916d`'s `ExactSum` buckets and overwrite/conflict
     branches risks dropping `w.received` on typed→Watch overwrites or conflicts,
     desynchronizing `Session.stats()` from errors recomputed from
     `comparison.snapshot(session)` JSON, or leaving stale `w.received` after conflict
     cancellation.
  2. **Erase / reset / clock-discontinuity / close clearing incremental accumulators +
     coverage + traces together (`H2`):** Direct `Session.reset()` (introduced by
     `f74916d`), `Dashboard.reset()`, `profile_ui.erase_profile()` (with paused
     Personalize `PAUSED = True`), clock-discontinuity restart (`_clock_discontinuity`),
     hide/minimize, and window-close finality (`closeEvent`) must atomically clear
     `_watch`/`_typed` `ExactSum` partials, `_latest_pair`/`_latest_dirty`, `windows`,
     `pairs`, `disputed`, `overlap`, `camera_category`, `include_signal`, `quality`
     (`SessionQualityTracker`), and any active multi-LAN relay listener with zero
     leftover state or secret leaks.
  3. **Dense 12-hour synthetic load with v4 coverage rendering and Trace export (`H3`):**
     `24a38e0` added `charts.coverage(p, ui.quality_summary())` and the trace privacy
     footer inside `charts.draw()`. Under a dense 12-hour 1 Hz Watch + 30 Hz paint load
     (`43,200` windows, `>34k` pairs) with coverage telemetry active and Trace export
     exercised, incremental stats must remain bit-exact against `math.fsum` linear scan
     (and exported Trace paired errors), maintain `>50×` p50 / `>20×` p99 summary
     speedup (`<1 ms` p99), keep offscreen `Dashboard.grab()` p50 well under `33.3 ms`,
     stay under `<16 MiB` session heap, and reclaim memory cleanly on `reset()`.
  4. **Sandboxed `mac_app.test_soak` gate under the full v4 test matrix (`H4`):**
     `mac_app/Build.command` must run all v4 unit suites (`test_comparison`, `test_lan`,
     `test_session_quality`, `test_v4_interactions`, plus all v3 suites), then run
     `sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb "$py" -m unittest mac_app.test_soak`
     before `MIRRXOR_REQUIRE_REAL_MODELS=1 ... mac_app.test_real_model_parity`, `swiftc`,
     `PyInstaller`, `portability`, and `ditto`. A simulated soak failure under real
     `mac_app/offline.sb` must halt `Build.command` cleanly while keeping
     `.private/macpulse` denied. `test_v4_interactions.py` (`H6`) and
     `test_portability.py` (`BuildCommandWiringTests`) must enforce this combined build
     contract rather than contradicting each other.
  5. **Zero regression across all v4 and v3 features (`H5`):** Trace export
     (`test_comparison`), Multi-LAN selection (`test_lan`, `test_receiver`), Session
     coverage (`test_session_quality`), v4 cross-feature interactions
     (`test_v4_interactions`), camera resume/status/bridge/preflight, replay loop guard
     (`test_loop`), window-close finality (`test_close`), paused Personalize
     (`calibration.test_*`), and offline sandbox rules (`test_offline`) must remain
     100% intact in both forward and reverse test module orders.
- **Closest rivals evaluated:**
  1. *Ship `24a38e0` without `f74916d`*: avoids merge work, but leaves O(N) per-paint
     scans over `Session.pairs` in v4 (especially heavier now that `charts.draw()` also
     paints `coverage()`) and leaves `mac_app.test_soak` outside `Build.command`.
  2. *Port `ExactSum` without wiring `mac_app.test_soak` into `Build.command`*: fixes
     paint scaling, but leaves multi-hour memory/paint/stall/MLX-timing regressions
     ungated before owner-local packaging.
  3. *Replace `Session.stats()` with naive float64 sums or dirty-flag linear cache*:
     already refuted on `e361063` / `f74916d` (naive float64 drifts `>1e-12` under
     catastrophic conflict cancellation; dirty-flag cache gives `1.0×` p99 speedup on
     1 Hz Watch arrivals).
- **Value:** Confirms whether the Mac v4 feature set (Trace + Multi-LAN + Coverage) and
  the performance/soak gate compose cleanly into a single owner-local rebuild candidate
  with exact numerical guarantees and fail-closed soak gating, or exposes a concrete
  cross-feature defect that must be fixed before rebuilding `Pulse.app`.
- **Decisive evidence and fixed pass/fail criteria (locked prior to editing/testing):**
  - *Pass (ready for single owner-local Pulse v4-perf rebuild):*
    - `H1`–`H5` all pass with `0` failures and `0` errors across:
      - Full combined synthetic suite forward AND reverse under `mac_app/offline.sb`;
      - Unsandboxed `mac_app.test_offline` (`2/2`) and `mac_app.test_portability`
        (including real `sandbox-exec` simulated soak-failure halt test);
      - Standalone `mac_app.test_soak` under `mac_app/offline.sb` (`6/6`, verifying 12 h
        dense parity, `>50×` p50 / `>20×` p99 summary speedup, `<33.3 ms` offscreen paint
        p50 with v4 coverage drawn, `<16 MiB` heap, and clean `reset()`);
      - Pure-stdlib Qt-free test suite (`python3.13`), `mac_app.test_real_model_parity`
        skip-without-weights / fail-when-required checks, `mac_app.portability --source .`
        (`0` errors, `0` warnings), `compileall`, and `swiftc` (`-typecheck` and
        `-emit-object`).
    - Every commit on `qxlsz/sprint-mac-v4-perf` has both Git author and committer equal
      to `qxlsz <qxlsz@users.noreply.github.com>`.
  - *Fail (hold rebuild):* Any bit-exact parity mismatch against linear `math.fsum` or
    Trace JSON, any stale accumulator/coverage/trace state after Erase/reset/close/restart,
    any soak-gate bypass or failure to halt under `offline.sb`, any v4/v3 regression, or
    any portability/compile/Swift failure.
- **Status:** Pre-test risks, rivals, hypotheses, and pass/fail criteria were locked at
  `483c4b7` before merging `f74916d` (`3b7712d`) or running any verification suite.

### Conflicts resolved and integration adjustments

1. **`mac_app/session.py` (`Session` + Trace fields + deterministic `__repr__`):**
   - Preserved `Session.__init__(self, camera_category=None, include_signal=False)` by
     calling `self.reset()` first and then setting `camera_category` and
     `include_signal`; extended `Session.reset()` to clear `camera_category = None` and
     `include_signal = False` alongside `_watch`, `_typed`, `_latest_pair`,
     `_latest_dirty`, `windows`, `pairs`, `disputed`, `overlap`, `usable`, and `imports`.
   - In `Session.pair(..., *, received=None)`, kept `w.received = None` on conflict
     cancellation alongside `_latest_pair` dirtying and `_ExactBucket.remove(old_delta)`,
     and kept `if self.camera_category: w.received = received` after both new pairing and
     typed→Watch overwrite so Trace `age_at_receipt_s` updates accurately.
   - Combined suite testing caught a real cross-feature interaction in
     `mac_app.test_app.SessionQualityUI.test_coverage_only_watches`, which compares
     `repr(vars(ui.session))` across blinded vs. active coverage runs: default object
     `<... object at 0x...>` reprs on `ExactSum` and `_ExactBucket` varied by heap
     address. Added deterministic value-based `__repr__` to both classes so
     `test_coverage_only_watches` strictly verifies exact internal accumulator parity.
2. **`mac_app/charts.py`:** Auto-merged cleanly onto v4 `charts.draw()`, replacing both
   remaining O(N) scans (`max(ui.session.pairs, ...)` and `sum(w.typed for w in s.pairs)`)
   with `ui.session.latest_pair()` and `s.typed_count()` while preserving v4
   `charts.coverage(p, ui.quality_summary())` and the `Trace in memory · Reset clears`
   footer.
3. **`mac_app/Build.command`, `mac_app/test_portability.py`, `mac_app/test_v4_interactions.py`:**
   - Kept the complete v4 unit suite line (`test_comparison`, `test_lan`,
     `test_session_quality`, `test_v4_interactions`, plus all v3 suites) and placed
     `sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb "$py" -m unittest mac_app.test_soak`
     immediately after it and before `MIRRXOR_REQUIRE_REAL_MODELS=1 ... mac_app.test_real_model_parity`.
   - Updated `BuildCommandWiringTests` in `mac_app/test_portability.py` to verify all v4
     modules on step 2 and `mac_app.test_soak` halt-before-parity on step 3, plus the
     real `sandbox-exec` simulated soak-failure halt test.
   - Updated `H6` in `mac_app/test_v4_interactions.py` to assert the combined v4 +
     sandboxed soak gate ordering, extended `H3`/`H4`/`H5` to assert empty incremental
     accumulators after clock-discontinuity restart, Erase, and window close, and added
     `test_incremental_stats_parity_with_trace_export_conflicts_reset_and_coverage`.
4. **`mac_app/test_soak.py`:** Extended `test_12h_dense_watch_pairing_30hz_paint_parity_and_latency`
   to run with v4 `Session(CAMERAS[0], include_signal=False)`, realistic multi-category
   v4 `SessionQualityTracker` telemetry painted by `charts.coverage()`, 12-hour
   `comparison.snapshot()` JSON parity verification against `Session.stats()`, and
   combined `ui.reset()` verification clearing incremental accumulators, Trace opt-in,
   and coverage together.
5. **`mac_app/README.md` & `docs/mac-camera-preflight.md`:** Preserved all v3, v4, and
   perf-gate decision records in chronological order.

### Verification results

Executed offline in an isolated temporary Python 3.13.18 venv populated strictly from local
cached pip wheels (`--no-index`, pinned `mac_app/requirements.txt`, removed after testing),
with `QT_QPA_PLATFORM=offscreen`, zero cameras, zero private weights, and zero external
network access:

- **Combined sandboxed synthetic suite (`mac_app/offline.sb`, 18 modules):**
  - **Forward order:** **215 run** (**213 passed**, **2 skipped** — optional `gguf`
    package not in `mac_app/requirements.txt` and nested-`sandbox-exec` test, `0`
    failures, `0` errors) in 26.2 s.
  - **Reverse order:** **215 run** (**213 passed**, **2 skipped**, `0` failures, `0`
    errors) in 22.5 s.
  - Per-module counts (`215` total): `macpulse.test_fixtures` (10), `mac_app.test_lan`
    (10), `mac_app.test_app` (37), `mac_app.test_pairing` (17, including 5
    `IncrementalStatsParity` tests), `mac_app.test_comparison` (6),
    `mac_app.test_camera_resume` (10), `mac_app.test_camera_bridge` (6),
    `mac_app.test_receiver` (7), `mac_app.test_preflight` (18),
    `mac_app.test_camera_status` (13), `mac_app.test_session_quality` (19),
    `mac_app.test_v4_interactions` (7, including incremental+Trace+coverage+reset),
    `mac_app.test_loop` (6), `mac_app.test_close` (2), `mac_app.test_portability` (17),
    `calibration.test_baseline` (6), `calibration.test_personal` (10),
    `calibration.test_consent` (14).
- **Standalone sandboxed soak & MLX timing gate (`mac_app.test_soak`, under
  `sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb`):**
  **6/6 passed** (`12.2 s`, `0` skipped, `0` failures, `0` errors).
- **Unsandboxed sandbox & Build.command wiring suite (`mac_app.test_offline` +
  `mac_app.test_portability`):** **19/19 passed** (`18.8 s`, `0` skipped — `2/2`
  `offline.sb` rules + `17/17` portability/wiring checks including all 12 `Build.command`
  step-failure cutoffs and real `sandbox-exec` simulated soak-failure halt with
  `.private/macpulse` denied).
- **Real-weight parity gate (`mac_app.test_real_model_parity`, under `mac_app/offline.sb`):**
  skips cleanly (**3/3 skipped**) when `.private/macpulse` is absent and fails loudly
  (**3/3 errors**, exit code `1`) when `MIRRXOR_REQUIRE_REAL_MODELS=1`.
- **Pure-stdlib Qt-free suite (`python3.13`, 8 modules):** **107/107 passed** (`16.0 s`,
  `0` skipped).
- **Portability, compilation, and Swift checks:** `python3.13 -m mac_app.portability --source .`
  reported **`[PASS] source: . (0 errors, 0 warnings)`**;
  `python3.13 -m compileall -q macpulse mac_app calibration`,
  `swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift`, and
  `swiftc -O -parse-as-library -emit-object -target arm64-apple-macos15.0 -o /dev/null mac_app/Camera.swift`
  all exited `0`.
- **12-hour dense v4 + perf latency & memory verification (under `mac_app/offline.sb`,
  `43,200` windows, `34,342` pairs, Trace `camera_category` enabled + v4 coverage
  rendered in `charts.draw()`, latency timed with `tracemalloc` off):**
  - Bit-exact parity against linear `math.fsum` (`stats()`, `latest_pair()`,
    `typed_count()`): **0 mismatches** (`exact_ok = True`).
  - 12-hour `comparison.snapshot()` JSON export (`43,200` windows): **`170.4 ms`**,
    exact paired count and error parity with `Session.stats()` (`trace_ok = True`).
  - 30 Hz paint summary + 1 Hz Watch arrival latency (300 frames): incremental
    **`0.000208 ms` p50 / `0.000583 ms` p99** vs. linear `4.4011 ms` p50 / `4.9675 ms`
    p99 (**`21,155.6×` p50 / `8,520.5×` p99 speedup**).
  - Offscreen `Dashboard.grab()` paint latency with v4 `charts.coverage()` + Trace footer
    at 12-hour depth: **`8.679 ms` p50 / `9.319 ms` p99** (well under `33.3 ms` 30 fps
    budget).
  - 12-hour `Session` Python heap (`tracemalloc`, including Trace `quality`/`status`/
    `received` fields on all 43,200 windows): **`14.662 MiB`** (`<16 MiB` cap), and
    `ui.reset()` cleared incremental accumulators, Trace opt-in, and coverage together
    (`reset_cleared = True`).

### Remaining limits and rebuild-readiness decision

- **Remaining limits:**
  - All checks ran on synthetic windows, synthetic 35-float MLX fixtures, injected
    clocks/inventories, mocked RFC1918 sockets (real TLS only on `127.0.0.1` loopback),
    and offscreen Qt (`QT_QPA_PLATFORM=offscreen`). No real frozen Pulse v0.4 weights,
    real-weight parity execution, physical USB/Continuity camera capture, live WindowServer
    compositing, macOS sleep/wake transitions, physical USB-C Ethernet multi-LAN pairing
    with iPhone WatchReference, PyInstaller `.app` rebuild, code signing, or second-Mac
    Gatekeeper verification ran here.
  - Incremental `Session` invariants require pair mutations to go through `pair()`,
    `load()`, or `reset()`; mid-session conflicts retain O(N) `list.remove(w)` and
    cancel-of-latest triggers one lazy `max(self.pairs)` scan to keep memory overhead
    O(1).
  - `mac_app.test_soak` retains a wall-clock real-`QProcess` stall test (`sub_250` <
    550 ms watchdog), so severe CPU contention during an owner-local `Build.command` run
    can trigger a fail-closed soak stop (rerun on an idle Mac if triggered by host load).
- **Decision (ready for single owner-local Pulse v4-perf rebuild):** **Go — integrate and
  keep, ready for one owner-local `Build.command` rebuild** on the owner's Apple Silicon
  Mac with authorized `.private/macpulse/model.{safetensors,gguf}`. All pre-locked
  `H1`–`H5` pass criteria met with wide margin and zero v3/v4 regressions; only real
  weights, signing, and physical Mac/iPhone hardware gates remain.


## Production MLX decoder fail-closed guardrails (item 397)

29 December 2026, `qxlsz/sprint-mlx-failclosed` (based on `origin/qxlsz/sprint-mac-v4-merge`,
`24a38e0`, implementing the four production recommendations from item 397 / commit `8fa5833`
on `origin/qxlsz/sprint-mlx-precision`).

### Pre-edit hypotheses, regression cases, and pass/fail criteria

- **Claim and gap.** Commit `8fa5833` (`origin/qxlsz/sprint-mlx-precision`) established four
  production numerical safety requirements in an isolated benchmark harness while leaving
  `macpulse/decoder.py` untouched: (1) reduced-precision Metal (`float16`, `bfloat16`)
  breaks score parity, candidate ranking, dynamic range (`float16` overflows to `NaN`
  `> 65,504` and flushes `<= 6e-8`), and is ~2× slower than `float32`, while `mx.cpu`
  `float32` matches `mx.gpu` `float32` within `<= 5.96e-8` with `0` flips; (2) periodic
  `mx.clear_cache()` during streaming adds post-clear tail latency with `0 B` memory gain;
  (3) raw `mx.array()` on non-contiguous views crashes MLX 0.33.0+ with `ValueError` on
  negative-stride slices and introduces `1.49e-8..4.47e-8` Fortran-order GEMV drift; and
  (4) unmodified `PulseDecoder.estimate()` / `decide()` accepts `12/24` direct `NaN`/`±Inf`
  matrix-injection cases (confirmed pre-edit on `24a38e0` under MLX 0.29.3: `12/24` raw
  false accepts across `nan_at_bpm90_peak -> 90`, `pos_inf_at_bpm90_peak -> 90`,
  `neg_inf_at_bpm90_peak -> 91` on `canonical_fixture` and `dense_signed` × `.safetensors`
  and `.gguf`) because Python `nan < threshold` evaluates to `False`.
- **Closest rival.**
  1. *Leaving `macpulse/decoder.py` unmodified and relying solely on upstream `resample()`
     and `RepeatGuard`:* fails closed on bulk RGB `NaN`/`Inf` frames, but leaves `rank()`,
     `estimate()`, and `_evaluate()` exposed to direct non-finite matrix/score propagation,
     non-JSON-safe `NaN`/`Inf` reading payloads (`capture.send(..., allow_nan=False)`),
     MLX 0.33.0+ negative-stride `ValueError` crashes, and hard `RuntimeError` crashes when
     Metal is unavailable or returns non-finite scores.
  2. *Enabling `float16`/`bfloat16` or periodic `mx.clear_cache()` during streaming:*
     refuted by `8fa5833` (worse accuracy, worse dynamic range, worse latency, zero memory
     benefit).
  3. *Guarding only `decide()` without `np.ascontiguousarray` or deterministic `cpu_float32`
     fallback:* blocks `NaN`/`Inf` false accepts, but leaves negative-stride DLPack crashes,
     Fortran-order rounding drift, and Metal-unavailable/Metal-fault failures unaddressed.
- **Pre-edit hypotheses (`G1`–`G5`, locked before editing `macpulse/decoder.py`):**
  - **`G1` (`float32` lock + deterministic `cpu_float32` fallback):** Locking `PulseDecoder`
    to `mx.float32` rejects reduced-precision dtypes (`float16`, `bfloat16`, `np.float16`)
    and non-`float32`/non-finite weights with `ValueError`; defaults to `mx.gpu`
    (`metal_float32`) when Metal is available; deterministically falls back to `mx.cpu`
    (`cpu_float32`) when Metal is unavailable, Metal init fails, or Metal `rank()` raises
    or emits non-finite scores on a finite input; and keeps `metal_float32` vs.
    `cpu_float32` parity `<= 1e-6` with `0` BPM/abstention/reason flips and bitwise
    `.safetensors`-vs-`.gguf` identity (`0.0` diff).
  - **`G2` (Streaming cache policy):** Steady-state streaming (`push`, `rank`, `estimate`,
    `estimate_from_data`, `_evaluate`) never invokes `mx.clear_cache()` (`0` calls during
    streaming, flat Metal active/cache memory); cache reclamation runs strictly on explicit
    session stop/reset (`reset()`) and teardown (`close()`).
  - **`G3` (Contiguity & negative-stride normalization):** Materializing weights and ranker
    inputs via `np.ascontiguousarray(..., dtype=np.float32)` before `mx.array()` guarantees
    every NumPy array crossing into MLX is C-contiguous, positive-stride, `float32`, and
    finite—achieving `0.0` bitwise equality across strided `[::2, ::2]`, negative-stride
    `[::-1, ::-1]`, Fortran-order, strided weights `[::3]`, and reversed weights `[::-1]`,
    even under a strict MLX 0.33.0+ negative-stride DLPack guard.
  - **`G4` (Strict finite input & finite score fail-closed checks):** Across all **24**
    `NaN`/`+Inf`/`-Inf` adversarial matrix-injection cases (`6` injection loci
    `nan_at_bpm90_peak`, `nan_at_bpm60`, `nan_at_bpm42_edge`, `pos_inf_at_bpm90_peak`,
    `neg_inf_at_bpm90_peak`, `pos_inf_at_bpm72` × `4` configurations:
    `{canonical_fixture, dense_signed} × {.safetensors, .gguf}`, tested on both
    `metal_float32` and `cpu_float32`), plus RGB `NaN`/`±Inf` injection, float64-to-float32
    overflow (`1e300`), extreme finite score overflow (`1e38`), and non-finite `values`
    diagnostics, `PulseDecoder` produces **0/24 false accepts** (down from **12/24** raw
    before editing), returns `bpm=None` with explicit `non_finite_input` /
    `non_finite_score` reasons, and `_evaluate()` emits strictly JSON-safe (`allow_nan=False`)
    reading dicts (`bpm=None`, `scores=[]`, `bpm_axis=[]`).
  - **`G5` (Mac v4 preservation & build gates):** All Mac v4 invariants (mandatory
    `MIRRXOR_REQUIRE_REAL_MODELS=1` real-weight parity gate in `Build.command`,
    Trace/Coverage/Multi-LAN/Close/Erase behavior, `profile_ui.PAUSED is True`, zero
    real-weight modification, `Pulse.spec` CI-inventory omission, `mac_app.test_soak` kept
    out of `Build.command`) remain intact with zero regressions across the full Mac v4
    synthetic suite forward and reverse under `mac_app/offline.sb`.
- **Pass/fail criteria (fixed before editing):**
  - *Pass:* `G1`–`G5` all pass; `0/24` NaN/Inf false accepts on both `metal_float32` and
    `cpu_float32` (vs. `12/24` before); `0.0` bitwise equality on all non-contiguous and
    negative-stride slices; `<= 1e-6` Metal-vs-CPU `float32` parity with `0` decision flips;
    `0` streaming `mx.clear_cache()` calls; `mac_app.test_mlx_guardrails` wired into
    `mac_app/Build.command`; full Mac v4 synthetic suite passes 100% forward and reverse
    under `mac_app/offline.sb` plus unsandboxed `mac_app.test_offline`, `mac_app.test_soak`,
    `mac_app.portability --source .` (`0` errors, `0` warnings), `compileall`, and `swiftc`.
  - *Fail:* Any false accept (`> 0/24`), any negative-stride crash or non-contiguous drift,
    any `float16`/`bfloat16` acceptance, any streaming cache clear, any Metal/CPU parity
    violation, or any Mac v4 regression.
- **Status:** Pre-edit hypotheses, regression cases, and pass/fail criteria were locked at
  `6a5bb00` prior to editing `macpulse/decoder.py`.

### Implementation summary

- **`macpulse/decoder.py`:**
  - Locked `float32`-only execution (`DTYPE = mx.float32`, rejecting `float16`/`bfloat16`/
    non-`float32`/non-finite weights and runtime dtype tampering with `ValueError`).
  - Added deterministic `cpu_float32` fallback (`mx.cpu`): defaults to `mx.gpu`
    (`metal_float32`) when Metal is available, and falls back deterministically to
    `cpu_float32` when Metal is unavailable, Metal init fails, or Metal `rank()` raises or
    emits non-finite scores on a finite input.
  - Disabled periodic Metal cache clearing during streaming (`PERIODIC_CACHE_CLEAR = False`;
    `0` cache clears during `push`/`rank`/`estimate`/`_evaluate`); cache reclamation runs
    strictly on explicit `reset()` / `close()` when running on `mx.gpu`.
  - Normalized weights and ranker inputs via `np.ascontiguousarray(..., dtype=np.float32)`
    before `mx.array()`, eliminating negative-stride DLPack `ValueError` crashes on MLX
    0.33.0+ and Fortran-order GEMV rounding drift.
  - Enforced strict finite input (`rgb`, `matrix`, float64→float32 cast) and finite output
    (`scores`, `peak`, `margin`, `values`) fail-closed checks in `rank()`,
    `estimate_from_data()`, `estimate()`, and `_evaluate()`, returning `bpm=None`,
    `reasons=["non_finite_input"]` or `["non_finite_score"]`, and JSON-safe (`allow_nan=False`)
    reading dicts (`scores=[]`, `bpm_axis=[]`).
- **`mac_app/session_quality.py` & `mac_app/test_session_quality.py`:** Registered
  `non_finite_input` and `non_finite_score` explicitly under
  `QualityCategory.QUALITY_ABSTENTION` so coverage classifies fail-closed numerical
  abstentions under **Withheld** instead of `unknown_abstention` (**Unknown**).
- **`mac_app/test_mlx_guardrails.py` & `mac_app/Build.command`:** Added 8 focused offline
  guardrail regression tests and wired `mac_app.test_mlx_guardrails` into the required
  pre-packaging unittest gate in `mac_app/Build.command` alongside all Mac v4 suites and
  the mandatory `MIRRXOR_REQUIRE_REAL_MODELS=1` real-weight parity gate.

### Before / after verification results

Executed offline in an isolated temporary Python 3.13.18 venv populated strictly from local
cached pip wheels (`--no-index`, pinned `mac_app/requirements.txt`: `mlx==0.29.3`,
`numpy==2.6.0`, `PySide6-Essentials==6.8.3`, removed after testing), with
`QT_QPA_PLATFORM=offscreen`, zero private weights, zero cameras, and zero network access:

| Check | Before (`24a38e0`) | After (`qxlsz/sprint-mlx-failclosed`) | Verdict |
| --- | --- | --- | --- |
| 24 `NaN`/`±Inf` matrix-injection cases (`6` loci × `4` configs: `{canonical, dense_signed} × {.safetensors, .gguf}`) | **12/24 raw false accepts** (`nan_at_bpm90_peak -> 90`, `pos_inf_at_bpm90_peak -> 90`, `neg_inf_at_bpm90_peak -> 91`) | **0/24 false accepts** on `metal_float32` AND **0/24 false accepts** on `cpu_float32` (`bpm=None`, `reasons=["non_finite_input"]`) | **Pass (`G4`)** |
| Direct RGB `NaN`/`±Inf`, `1e300` f64→f32 cast overflow, `3e38` f32 score overflow, non-finite `values`, `_evaluate()` strict JSON | Emitted `RuntimeWarning`s and non-finite `scores` (unsafe for `json.dumps(..., allow_nan=False)`) | `0` `RuntimeWarning`s, `bpm=None`, `scores=[]`, `bpm_axis=[]`, valid `json.dumps(..., allow_nan=False)` | **Pass (`G4`)** |
| Non-contiguous & negative-stride slices (`[::2, ::2]`, `[::-1, ::-1]`, Fortran, weights `[::3]`, `[::-1]`, both) | Raw views passed directly to `mx.array()` (crashes MLX 0.33.0+ on negative strides; Fortran GEMV drift) | `0.0` bitwise diff across all 6 view cases × `gpu`/`cpu`; strict `mx.array` boundary guard confirms C-contiguous, positive-stride, `float32`, finite inputs only | **Pass (`G3`)** |
| `float32` lock & deterministic `cpu_float32` fallback | Hard `RuntimeError` if Metal unavailable; no dtype rejection | Rejects `float16`/`bfloat16`/`None`/non-f32/non-finite weights; auto-falls back to `cpu_float32` on Metal unavailable, Metal runtime error, or Metal non-finite score | **Pass (`G1`)** |
| Metal vs. CPU `float32` parity (10-window synthetic corpus × 2 formats × 2 regimes) | N/A (CPU path absent) | `canonical_fixture`: `max_diff = 0.000e+00`, `0` flips; `dense_signed`: `max_diff = 2.980e-08` (`<= 1e-6`), `0` flips; `.safetensors` vs. `.gguf`: `0.0` on both devices | **Pass (`G1`)** |
| Periodic Metal cache clearing during streaming | Not enforced | `0` cache clears across 60 `rank()` calls and 640-frame streaming `push()`; `reset()`/`close()` reclaims Metal cache to `0 B` | **Pass (`G2`)** |

- **Focused guardrail suite (`mac_app.test_mlx_guardrails`, under `mac_app/offline.sb`):**
  **8/8 passed** in forward method order (1.13 s) and **8/8 passed** in reverse method
  order (1.17 s).
- **Combined sandboxed Mac v4 synthetic suite (`mac_app/offline.sb`, 19 modules):**
  - **Forward order:** **216 run** (**215 passed**, **1 skipped** optional `gguf` package
    not in `mac_app/requirements.txt`, `0` failures, `0` errors) in 26.1 s.
  - **Reverse order:** **216 run** (**215 passed**, **1 skipped** optional `gguf`, `0`
    failures, `0` errors) in 22.9 s.
- **Unsandboxed sandbox-verification suite (`mac_app.test_offline`):** **2/2 passed**.
- **Bounded offline soak & MLX timing suite (`mac_app.test_soak`, under `mac_app/offline.sb`):**
  **5/5 passed** (8.6 s).
- **Pure-stdlib suite (`python3.13`, no Qt/MLX/numpy):** **106/106 passed** (10.4 s).
- **Real-weight parity gate (`mac_app.test_real_model_parity`, under `mac_app/offline.sb`):**
  **3/3 skipped** cleanly when `.private/macpulse` is absent and **3/3 errors**
  (`FileNotFoundError`) when `MIRRXOR_REQUIRE_REAL_MODELS=1`.
- **Portability, compilation, and Swift checks:** `python3.13 -m mac_app.portability --source .`
  passed with **0 errors, 0 warnings**; `python3.13 -m compileall -q macpulse mac_app calibration`,
  `swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift`, and
  `swiftc -O -parse-as-library -emit-object -target arm64-apple-macos15.0 -o /dev/null mac_app/Camera.swift`
  all exited `0`.

### Limits and integration decision

- **Limits:**
  - Verified strictly offline with synthetic fixtures (`canonical_fixture` and isolated
    `dense_signed`), synthetic RGB/feature windows, and pinned `mlx==0.29.3` on a single
    Apple Silicon host. Negative-stride MLX 0.33.0+ DLPack protection is proven at the
    `mx.array()` call boundary (asserting C-contiguous positive-stride `float32` finite
    arrays before `mx.array()`), while live runtime execution on MLX 0.33.0+ was verified
    in item 397 (`8fa5833`).
  - No owner-local frozen Pulse v0.4 weights (`.private/macpulse/model.{safetensors,gguf}`),
    real-weight parity (`macpulse/verify.py` or `MIRRXOR_REQUIRE_REAL_MODELS=1` with real
    weights), physical cameras, app rebuilds, or code signing were executed here.
- **Integration decision:** **Integrate into the Mac v4 candidate prior to the owner-local
  Pulse v4 rebuild.** All five pre-declared `G1`–`G5` criteria passed with zero regressions
  across the entire Mac v4 synthetic suite (216 run, 215 passed, 1 optional `gguf` skip in
  both forward and reverse order), eliminating all `12/24 -> 0/24` raw `NaN`/`Inf` false
  accepts and enforcing `float32`-only execution, deterministic `cpu_float32` fallback,
  C-contiguous input normalization, and zero streaming cache clears. The next gate remains
  the single owner-local `Build.command` rebuild with authorized `.private/macpulse/`
  weights (which now also runs `mac_app.test_mlx_guardrails` before real-weight parity and
  packaging).

## Mac v4 unified release-candidate integration (`research-value-loop`)

29 December 2026, `qxlsz/sprint-mac-v4-unified`. Unifies the two Go-verified Mac v4
branches onto a single clean release-candidate branch starting from
`origin/qxlsz/sprint-mac-v4-perf` (`5adc1e2`: Pulse v3 + Trace export + Multi-LAN +
Session coverage + Shewchuk `ExactIncrementalSession` + sandboxed `Build.command` soak
gate) and merging `origin/qxlsz/sprint-mlx-failclosed` (`5c975dc`: MLX `float32`-only
lock, deterministic `cpu_float32` fallback, disabled streaming Metal cache clearing,
`np.ascontiguousarray` normalization, and strict finite input/score fail-closed checks
eliminating `12/24` NaN/Inf false accepts).

### Pre-merge risks, closest rivals, hypotheses, and pass/fail criteria

- **Claim and gap.** `5adc1e2` and `5c975dc` each diverged from `24a38e0`
  (`qxlsz/sprint-mac-v4-merge`) and passed their own Go gates independently, but neither
  branch verified six concrete cross-feature unification risks:
  1. **NaN/Inf fail-closed × `SessionQualityTracker` × Trace export × `ExactIncrementalSession` (`U1`):**
     When `PulseDecoder` fails closed on non-finite RGB/features (`non_finite_input`) or
     non-finite scores/diagnostics (`non_finite_score`), `Dashboard.accept()` routes the
     reading to both `SessionQualityTracker` and `Session.append()`. Without explicit
     allowlisting in `mac_app/comparison.py` (`REASONS`), Trace export collapses both
     fail-closed causes to `"other"`. Additionally, fail-closed windows must be counted
     under `QUALITY_ABSTENTION` with exact causes (`0` `unknown_abstention`), exported as
     `status="withheld"` in strictly finite `allow_nan=False` Trace JSON (omitting
     non-finite `green_ac_10hz`), and rejected from `Session.pair()` (`"Camera abstained"`)
     without corrupting `ExactSum` `_watch`/`_typed` accumulators, `stats()`,
     `latest_pair()`, or `typed_count()` (including a defensive non-finite `bpm` guard in
     `Session.append()`).
  2. **MLX streaming guardrails × `mac_app.test_soak` under `mac_app/offline.sb` (`U2`):**
     `5c975dc` disabled periodic streaming Metal cache clearing (`PERIODIC_CACHE_CLEAR = False`),
     added `np.ascontiguousarray` normalization on every `rank()` call, and bound Metal
     cache reclamation to `PulseDecoder.reset()`/`close()`. Combining these changes with
     `5adc1e2`'s wired `mac_app.test_soak` gate must keep MLX Metal memory flat across 41
     streaming evaluations (`mem_eval_1 == mem_eval_last`), median `rank()` well below
     `20 ms`, and 12-hour dense v4+perf parity/paint/heap metrics within all pre-locked caps.
  3. **Unified `Build.command` step ordering and cutoff contracts (`U3`):**
     `5adc1e2` wired sandboxed `mac_app.test_soak` between the unit suite and real-weight
     parity, whereas `5c975dc` wired `mac_app.test_mlx_guardrails` on the unit suite line
     and explicitly asserted `mac_app.test_soak` absent (`assertNotIn`) in
     `test_mlx_guardrails.py`. The unified `Build.command` must enforce BOTH
     `mac_app.test_mlx_guardrails` (in the unit suite line) AND sandboxed
     `mac_app.test_soak` (under `mac_app/offline.sb` with `-D PRIVATE="$(pwd -P)/.private/macpulse"`)
     strictly before `MIRRXOR_REQUIRE_REAL_MODELS=1 ... mac_app.test_real_model_parity`,
     `swiftc`, `PyInstaller`, `portability --relocate`, `codesign`, `Pulse --check`, and
     `ditto`, with all three wiring tests (`test_mlx_guardrails.py`,
     `test_v4_interactions.py`, `test_portability.py`) enforcing the exact unified order
     and halt-on-first-failure semantics.
  4. **Preservation of every Mac v3/v4 safety invariant (`U4`):** Mandatory real-weight
     parity gate (`skip` by default when `.private/macpulse` is absent, fail loudly when
     `MIRRXOR_REQUIRE_REAL_MODELS=1`), `mac_app/offline.sb` loopback-only sandbox, camera
     interruption/sleep/clock-discontinuity recovery, window-close finality, paused
     Personalize (`PAUSED = True`), Erase clearing coverage + traces + incremental
     accumulators + provisional pairs, no automatic upload, and portability clean of
     CI/Studio paths must remain 100% intact.
  5. **Zero regression across the full combined synthetic verification matrix (`U5`):**
     Complete combined synthetic suite forward AND reverse under `mac_app/offline.sb`
     (including `test_mlx_guardrails`, `test_v4_interactions`, `test_comparison`,
     `test_lan`, `test_session_quality`, `test_close`, `test_loop`, `test_soak`),
     unsandboxed `test_offline` + `test_portability`, `Build.command` step-failure dry
     checks, `test_real_model_parity` skip/fail-loud checks, pure-stdlib suite,
     `portability --source .` (`0` errors / `0` warnings), `compileall`, and `swiftc`
     (`-typecheck` and `-emit-object`) must all pass with `0` failures and `0` errors.
  6. **Git lineage and attribution (`U6`):** Preserve merge lineage from both `5adc1e2`
     and `5c975dc` on `qxlsz/sprint-mac-v4-unified` with BOTH Git author and committer
     verified as `qxlsz <qxlsz@users.noreply.github.com>` on every commit.
- **Closest rivals evaluated:**
  1. *Ship `sprint-mac-v4-perf` (`5adc1e2`) without `sprint-mlx-failclosed` (`5c975dc`)*:
     leaves `12/24` raw NaN/Inf false accepts unguarded, lacks `float32`-only dtype
     enforcement, lacks deterministic `cpu_float32` fallback, and passes raw/strided
     views directly to `mx.array()`. Rejected.
  2. *Ship `sprint-mlx-failclosed` (`5c975dc`) without `sprint-mac-v4-perf` (`5adc1e2`)*:
     leaves O(N) per-paint scans over `Session.pairs` in v4 and leaves `mac_app.test_soak`
     ungated in `Build.command`. Rejected.
  3. *Keep `non_finite_input` / `non_finite_score` out of `comparison.REASONS`*:
     causes Trace exports to emit `["other"]` for NaN/Inf fail-closed windows even though
     `session_quality.py` already names both exact abstention causes. Rejected in favor
     of allowlisting both exact decoder reasons in `mac_app/comparison.py`.
- **Value:** Produces a single verified release-candidate branch (`qxlsz/sprint-mac-v4-unified`)
  ready for one owner-local Pulse v4 `Build.command` rebuild (instead of rebuilding twice
  or choosing between performance/soak gating and MLX fail-closed safety), or exposes any
  concrete cross-feature regression before real-weight packaging.
- **Decisive evidence and fixed pass/fail criteria (locked prior to merge/testing):**
  - *Pass (Go for one owner-local Pulse v4 rebuild):* `U1`–`U6` all pass with `0` failures
    and `0` errors across the complete forward/reverse sandboxed matrix, standalone
    sandboxed `test_soak`, unsandboxed `test_offline` + `test_portability`,
    `test_real_model_parity` skip/fail-loud checks, pure-stdlib suite, portability
    (`0` errors / `0` warnings), `compileall`, and `swiftc`, with a new focused
    cross-feature interaction test verifying `U1` end to end and zero temp venvs left
    behind.
  - *Fail (No-Go / hold rebuild):* Any NaN/Inf false accept or `ExactSum`/Trace/Coverage
    corruption, any `test_soak` timing/memory/parity regression, any `Build.command`
    gate omission or cutoff failure, any safety/privacy invariant regression, or any
    portability/compile/Swift/attribution failure.
- **Status:** Pre-merge risks, rivals, hypotheses, and pass/fail criteria were locked at
  `5c9b41c` before merging `origin/qxlsz/sprint-mlx-failclosed` (`5c975dc`) in `c0c6eaf`
  or running any verification suite.

### Conflicts resolved and cross-feature unification adjustments

1. **`mac_app/Build.command` (text conflict + unified gate contract):**
   - Merged both required gates in strict fail-closed order: kept `mac_app.test_mlx_guardrails`
     on the main unit suite line alongside all Mac v4 and v3 suites (`test_comparison`,
     `test_lan`, `test_session_quality`, `test_v4_interactions`, `test_loop`, `test_close`,
     `calibration.test_*`), followed immediately by
     `sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb "$py" -m unittest mac_app.test_soak`,
     followed immediately by the mandatory
     `MIRRXOR_REQUIRE_REAL_MODELS=1 MIRRXOR_REAL_MODEL_DIR=.private/macpulse "$py" -m unittest mac_app.test_real_model_parity`,
     `swiftc`, `icon.py`, `iconutil`, `PyInstaller`, `mac_app.portability --relocate`,
     `codesign --verify --deep --strict`, `Pulse --check`, and `ditto`.
2. **`mac_app/test_mlx_guardrails.py`, `mac_app/test_v4_interactions.py`, and
   `mac_app/test_portability.py` (semantic conflict on `test_soak` wiring):**
   - `5c975dc`'s `test_build_command_wires_mlx_guardrails_and_preserves_v4_gates` asserted
     `mac_app.test_soak` absent (`assertNotIn`). Replaced that branch-local assertion with
     unified ordering assertions verifying `mac_app.test_mlx_guardrails` +
     `mac_app.test_v4_interactions` on the unit line `<` sandboxed `mac_app.test_soak`
     (`-D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb`) `<`
     `MIRRXOR_REQUIRE_REAL_MODELS=1 ... mac_app.test_real_model_parity`.
   - Extended `BuildCommandWiringTests.test_build_command_stops_on_first_failure` in
     `mac_app/test_portability.py` and `test_build_command_and_spec_preserve_v3_and_v4_gates`
     in `mac_app/test_v4_interactions.py` to require `mac_app.test_mlx_guardrails` on step 2
     alongside all v4 suites and step 3 sandboxed `mac_app.test_soak`.
3. **`mac_app/comparison.py` & `mac_app/session.py` (cross-feature Trace + `ExactSum` alignment):**
   - Added `"non_finite_input"` and `"non_finite_score"` to `comparison.REASONS` so Trace
     exports record exact allowlisted fail-closed decoder reasons (`status="withheld"`,
     `reasons=["non_finite_input"]` / `["non_finite_score"]`) matching
     `mac_app/session_quality.py` instead of collapsing them to `"other"`, while continuing
     to redact arbitrary/unrecognized strings to `"other"`.
   - Added a defensive non-finite `bpm` guard (`isinstance(bpm, bool) or not math.isfinite(bpm)`)
     in `Session.append()` so `ExactSum` accumulators can never be poisoned even if a
     synthetic or external caller bypasses `PulseDecoder`.
4. **`mac_app/test_v4_interactions.py` (new focused cross-feature interaction test `U1`):**
   - Added `test_nan_inf_fail_closed_frames_count_in_coverage_export_withheld_and_preserve_incremental_stats`,
     exercising a real `PulseDecoder` (`include_signal=True`, synthetic weights) end-to-end
     through `Dashboard.accept()`, `SessionQualityTracker`, `Session` (`ExactSum`),
     `comparison.snapshot()`, and offscreen `ui.grab()` across clean Metal `float32`
     acceptance (90 BPM), NaN RGB input (`non_finite_input`, `green_ac` omitted), `3e38`
     score overflow (`non_finite_score`, triggering deterministic `cpu_float32` fallback),
     `+Inf` BPM-90 peak feature injection on `cpu_float32` (`non_finite_input`, `0` false
     accept), clean `cpu_float32` acceptance (72 BPM), Watch pairing attempts on all
     withheld windows (`"Camera abstained"`), defensive NaN/±Inf `Session.append()` inputs,
     and atomic `ui.reset()`.
5. **`docs/mac-camera-preflight.md` & `mac_app/README.md` (text conflicts):**
   - Preserved all v3, v4, perf-gate, and MLX fail-closed decision records in chronological
     order and unified the build/test documentation and next-decision summary.

### Verification results

Executed offline in an isolated temporary Python 3.13.18 venv populated strictly from local
cached pip wheels (`--no-index`, pinned `mac_app/requirements.txt`: `mlx==0.29.3`,
`numpy==2.6.0`, `opencv-python-headless==4.14.0.94`, `safetensors==0.8.0`,
`PySide6-Essentials==6.8.3`, `cryptography==51.0.1`, removed after testing), with
`QT_QPA_PLATFORM=offscreen`, zero private weights, zero cameras, no app rebuild/signing,
and zero external network access:

- **Complete combined sandboxed synthetic suite (`mac_app/offline.sb`, all 20 modules):**
  - **Forward order:** **230 run** (**228 passed**, **2 skipped** — optional `gguf`
    package not in `mac_app/requirements.txt` and nested-`sandbox-exec` test, `0`
    failures, `0` errors) in 63.1 s.
  - **Reverse order:** **230 run** (**228 passed**, **2 skipped**, `0` failures, `0`
    errors) in 57.3 s. *(An initial back-to-back reverse run under transient host CPU
    contention hit `82.1 ms` vs. the `80.0 ms` single-shot `ui.grab()` cap while
    `tracemalloc` was active in `test_8h_session_accounting_stop_retention_and_reset_cleanup`,
    confirming the existing host-load sensitivity note for `test_soak`; standalone soak
    and the idle reverse re-run both passed 100%.)*
  - Per-module counts (`230` total): `macpulse.test_fixtures` (10),
    `mac_app.test_mlx_guardrails` (8), `mac_app.test_lan` (10), `mac_app.test_app` (37),
    `mac_app.test_pairing` (17), `mac_app.test_comparison` (6),
    `mac_app.test_camera_resume` (10), `mac_app.test_camera_bridge` (6),
    `mac_app.test_receiver` (7), `mac_app.test_preflight` (18),
    `mac_app.test_camera_status` (13), `mac_app.test_session_quality` (19),
    `mac_app.test_v4_interactions` (8), `mac_app.test_loop` (6), `mac_app.test_close` (2),
    `mac_app.test_soak` (6), `mac_app.test_portability` (17),
    `calibration.test_baseline` (6), `calibration.test_personal` (10),
    `calibration.test_consent` (14).
- **Focused MLX guardrail suite (`mac_app.test_mlx_guardrails`, under `mac_app/offline.sb`):**
  **8/8 passed** in forward method order (1.16 s) and **8/8 passed** in reverse method
  order (1.12 s), re-confirming `0/24` NaN/Inf false accepts (vs. `12/24` raw) on both
  `metal_float32` and `cpu_float32`, `float32`-only lock, deterministic `cpu_float32`
  fallback, `0` streaming Metal cache clears, C-contiguous normalization, and unified
  `Build.command` ordering.
- **Standalone sandboxed soak & MLX timing gate (`mac_app.test_soak`, under
  `sandbox-exec -D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb`):**
  **6/6 passed** (20.4 s, `0` skipped, `0` failures, `0` errors), confirming flat MLX
  Metal memory and timing across 41 real Metal evaluations in both formats alongside
  12-hour dense v4+perf parity, latency, heap, and `QProcess` stall recovery.
- **Unsandboxed sandbox & `Build.command` step-failure dry checks (`mac_app.test_offline` +
  `mac_app.test_portability`):** **19/19 passed** (12.2 s, `0` skipped — `2/2`
  `offline.sb` loopback-only/denial rules + `17/17` portability and `Build.command`
  12-step cutoff checks including `mac_app.test_mlx_guardrails` on step 2 and real
  `sandbox-exec` simulated soak-failure halt with `.private/macpulse` denied on step 3).
- **Real-weight parity gate (`mac_app.test_real_model_parity`, under `mac_app/offline.sb`):**
  **3/3 skipped** cleanly by default when `.private/macpulse` is absent (exit `0`) and
  **3/3 errors** (`FileNotFoundError`, exit `1`) when
  `MIRRXOR_REQUIRE_REAL_MODELS=1 MIRRXOR_REAL_MODEL_DIR=.private/macpulse`.
- **Pure-stdlib Qt-free suite (`python3.13`, 8 modules):** **107/107 passed** (12.3 s,
  `0` skipped).
- **Portability, compilation, and Swift checks:**
  - `python3.13 -m mac_app.portability --source .`:
    **`[PASS] source: . (0 errors, 0 warnings)`** (exit `0`).
  - `python3.13 -m compileall -q macpulse mac_app calibration`: exit `0`.
  - `swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift`: exit `0`.
  - `swiftc -O -parse-as-library -emit-object -target arm64-apple-macos15.0 -o /dev/null mac_app/Camera.swift`: exit `0`.

### Remaining limits and rebuild-readiness verdict

- **Remaining limits:**
  - All checks ran strictly offline on synthetic windows, synthetic 35-float MLX fixtures
    (`canonical_fixture` and isolated `dense_signed`), injected clocks/inventories, mocked
    RFC1918 sockets (real TLS only on `127.0.0.1` loopback), and offscreen Qt
    (`QT_QPA_PLATFORM=offscreen`) with pinned `mlx==0.29.3` on a single Apple Silicon host.
  - No owner-local frozen Pulse v0.4 weights (`.private/macpulse/model.{safetensors,gguf}`),
    live real-weight parity (`MIRRXOR_REQUIRE_REAL_MODELS=1` with real weights or
    `macpulse/verify.py`), physical USB/Continuity camera capture, live WindowServer
    compositing, macOS sleep/wake transitions, physical USB-C Ethernet multi-LAN pairing
    with iPhone WatchReference, PyInstaller `.app` rebuild, code signing, or second-Mac
    Gatekeeper verification were executed here.
  - Incremental `Session` invariants require pair mutations to pass through `pair()`,
    `load()`, or `reset()`; mid-session conflicts retain O(N) `list.remove(w)` and
    cancel-of-latest triggers one lazy `max(self.pairs)` scan to keep memory overhead O(1).
  - `mac_app.test_soak` retains wall-clock checks (`sub_250` real-`QProcess` stall test
    and `80.0 ms` single-shot 8-hour offscreen paint under `tracemalloc`), so heavy host
    CPU load during an owner-local `Build.command` run can trigger a fail-closed soak stop
    (rerun `Build.command` on an idle Mac if triggered by host load).
- **Verdict (rebuild readiness):** **Go — ready for one owner-local Pulse v4 rebuild**
  from `qxlsz/sprint-mac-v4-unified` via `mac_app/Build.command` with authorized
  `.private/macpulse/model.{safetensors,gguf}`. Every pre-locked `U1`–`U6` pass criterion
  and every Mac v3/v4 safety invariant passed with zero failures and zero errors; only
  owner-local real weights, app bundling/signing, and physical Apple Silicon / iPhone
  hardware verification remain.

## Mac v4 smoothed log-channel-ratio AWB step guard integration (`research-value-loop`)

29 December 2026, `qxlsz/sprint-mac-v4-awb` (based on `origin/qxlsz/sprint-mac-v4-unified`
`724406c`). Integrates the winning smoothed log-channel-ratio AWB step guard
`awb_coherent_v2_dual` validated on `origin/qxlsz/sprint-awb-step-guard` (`acd5fb3`,
inspected read-only via `git show`) directly into production Mac v4 preprocessing
(`macpulse/features.py:resample`) and wires its withhold reason (`"awb_step"`) across
session coverage, allowlisted Trace export, and `mac_app/Build.command`.

### Pre-integration risks, closest rivals, hypotheses, and pass/fail criteria

- **Claim and gap.** `origin/qxlsz/sprint-awb-step-guard` (`acd5fb3`) proved in an
  isolated offline benchmark (`1,200` primary + `2,400` unseen held-out + `120` Item 394
  `b1`/`b4` windows) that `awb_coherent_v2_dual` cuts periodic AWB hunting false-accept
  rate from `50/780` (`6.4%`, `13.3%` on Item 394 `b4`) to `0/780` (`0.0%`) and single-step
  no-pulse FAR from `4/180` (`2.2%`) to `0/180` (`0.0%`) with `0.0%` false abstention on
  noisy clean pulse (`σ = 0.65–1.50`), low-SNR VFR, slow flushing trends, and single-ROI
  glitches at `0.602–0.754 ms` p50 preprocessing CPU. However, `acd5fb3` never touched
  production `macpulse/` or `mac_app/`, leaving six concrete integration risks on top of
  the unified Mac v4 release candidate (`724406c`):
  1. **Periodic AWB hunting FAR & single-step rejection (`A1`):** Porting
     `awb_coherent_v2_dual` (O(T) single shared `np.cumsum` over stacked
     `ln(R/G), ln(B/G), ln(R/B), ln(G)` × 3 ROIs, dual-scale `W = 6` / `W = 10` +
     `W_edge = 3`, symmetric same-sign flanking ramp cancellation, VFR-safe
     `max(lag-1, lag-2)` MAD noise-adaptive SNR gating, branchless 3-of-3 / 2-of-3
     multi-ROI sign coherence) into `macpulse/features.py:resample` (right after the
     existing `p95 color_jump` check, preserving linear monotonic resampling unchanged)
     must preserve `0%` FAR on periodic AWB hunting with per-ROI drift (square, ramped,
     wideband, and VFR) as well as severe single-step and edge-margin AWB jumps.
  2. **Zero false abstentions on noisy clean pulse, slow flushing, and existing fixtures (`A2`):**
     Production `detect_awb_step` must produce `0%` false `awb_step` abstentions across
     noisy clean pulse streams (`σ = 0.65–1.50`), slow perfusion and fast ambient flushing
     ramps, single-ROI glitches, and every existing clean synthetic fixture across
     `macpulse`, `mac_app`, and `calibration` (`synthetic_frames`, `test_soak`,
     `test_mlx_guardrails`, `test_v4_interactions`, `test_comparison`, `test_app`,
     `test_loop`).
  3. **Withhold reason `"awb_step"` wiring into coverage, Trace export, `ExactIncrementalSession`, and `Erase` (`A3`):**
     Without explicit registration, `mac_app/session_quality.py` would bucket `"awb_step"`
     under `unknown_abstention` (**Unknown**) and fail its AST completeness invariant
     (`test_all_existing_decoder_and_feature_statuses_classify_explicitly`), while
     `mac_app/comparison.py` (`REASONS`) would collapse `"awb_step"` to `"other"`.
     Registering `"awb_step"` in both modules must route AWB-withheld windows to
     `QualityCategory.QUALITY_ABSTENTION` (`cause="awb_step"`, `0` `unknown_abstention`),
     export `status="withheld"`, `reasons=["awb_step"]`, `camera_bpm=None`, `quality=None`
     (with `green_ac_10hz` omitted / `None`) in `allow_nan=False` Trace JSON, reject Watch
     pairing (`"Camera abstained"`) without disturbing `ExactSum` accumulators (`stats()`,
     `latest_pair()`, `typed_count()`), and clear cleanly on `Reset` / `Erase`.
  4. **Interaction with `NaN`/`Inf` fail-closed guardrails (`A4`):**
     Because IEEE-754 comparisons with `NaN` evaluate to `False`, non-finite values
     reaching `detect_awb_step` could silently bypass AWB gating or emit `RuntimeWarning`s.
     `resample()` must fail closed with `non_finite_input` if `times[valid]` or the
     interpolated `(600, 3, 3)` RGB array contains any non-finite value before running
     `color_jump` or `detect_awb_step`; direct calls to `detect_awb_step()` on non-finite
     RGB must fail closed (`True`) with zero `RuntimeWarning`s; and all MLX `float32`-only,
     `cpu_float32` fallback, contiguity, and `0/24` NaN/Inf fail-closed invariants must
     remain intact.
  5. **Per-window CPU overhead & 12-hour soak / paint latency impact (`A5`):**
     Running strictly single-threaded (`OMP/OPENBLAS/MKL/VECLIB=1`), `detect_awb_step`
     must stay `< 1.0 ms` p50 (`< 2.0 ms` p95) per 20 s window, keep peak process RSS
     under `500 MiB`, and leave `mac_app.test_soak` under `mac_app/offline.sb` (41 real
     MLX Metal evaluations per format + 12-hour dense v4+perf parity, paint, and heap caps)
     green with zero timing or memory regressions.
  6. **Preservation of all Mac v4 unified safety invariants, `Build.command` wiring, and attribution (`A6`):**
     Wire `mac_app.test_awb_guard` into `mac_app/Build.command` (on the pre-packaging unit
     gate strictly before sandboxed `mac_app.test_soak` and mandatory
     `MIRRXOR_REQUIRE_REAL_MODELS=1` real-weight parity), preserve `mac_app/offline.sb`
     loopback-only isolation, Multi-LAN, Session coverage, window-close finality, paused
     Personalize (`PAUSED = True`), `Erase`, `portability --source .` (`0` errors / `0`
     warnings), `compileall`, `swiftc`, and `qxlsz <qxlsz@users.noreply.github.com>` as
     both Git author and committer on every commit.
- **Closest rivals evaluated:**
  1. *Ship `qxlsz/sprint-mac-v4-unified` (`724406c`) without an AWB step guard*: leaves
     the `13.3%` Item 394 `b4` (`50/780` pooled) periodic AWB-hunting false-accept path
     open under uncontrolled lighting. Rejected.
  2. *Port `awb_proto_1sample` (Item 394) or fixed-threshold `awb_median_short` / `awb_dual_scale_box`*:
     causes `88–100%` false abstentions under noisy clean streams (`σ = 1.50`) or `50%`
     false abstentions on slow flushing trends (`acd5fb3`). Rejected.
  3. *Port `awb_coherent_v2_single` (`W = 7`) instead of `awb_coherent_v2_dual` (`W = 6, 10`)*:
     saves only `~0.04 ms` per window while dropping `0.40–0.60 s` AWB convergence ramp
     capture from `60/60` (`100%`) to `19/60` (`31.7%`) and `+3%` single-channel step
     capture from `59/60` (`98.3%`) to `53/60` (`88.3%`). Rejected in favor of
     `awb_coherent_v2_dual`.
- **Value:** Closes the remaining verified periodic AWB-hunting false-accept path directly
  inside the unified Mac v4 release candidate before the owner-local `Build.command`
  rebuild, while keeping all v4 safety/perf/fail-closed invariants and sub-1 ms CPU
  overhead verified end-to-end.
- **Decisive evidence and fixed pass/fail criteria (locked prior to editing):**
  - *Pass (Go — integrate into Mac v4 RC prior to owner-local rebuild):* `A1`–`A6` all pass
    with `0` failures and `0` errors across: standalone `mac_app.test_awb_guard` forward &
    reverse under `mac_app/offline.sb`; full combined synthetic suite forward & reverse
    under `mac_app/offline.sb`; standalone sandboxed `mac_app.test_soak`; unsandboxed
    `mac_app.test_offline` + `mac_app.test_portability`; `mac_app.test_real_model_parity`
    skip (`3/3`) and fail-loud (`3/3` errors when required); pure-stdlib suite;
    `mac_app.portability --source .` (`0` errors / `0` warnings); `compileall`; and
    `swiftc` (`-typecheck` and `-emit-object`), all run strictly single-threaded with peak
    RSS `< 500 MiB` and zero leftover temp venvs.
  - *Fail (No-Go / revert or narrow):* Any periodic AWB hunting false accept (`> 0%` FAR),
    any false abstention on noisy clean pulse (`σ = 0.65–1.50`), slow flushing, or existing
    synthetic fixtures, any NaN/Inf bypass or `RuntimeWarning`, any `SessionQualityTracker`
    / Trace / `ExactSum` / `Erase` accounting defect, `>= 1.0 ms` p50 per-window guard CPU
    overhead, or any regression in `test_soak`, `Build.command`, portability, Swift, or
    attribution.
- **Status:** Pre-integration risks, rivals, hypotheses, and pass/fail criteria were locked
  at `573ad2d` before editing `macpulse/` or `mac_app/`.

### Implementation summary

- **`macpulse/features.py`:**
  - Added `detect_awb_step(rgb)` implementing the exact winning `awb_coherent_v2_dual`
    algorithm from `origin/qxlsz/sprint-awb-step-guard` (`acd5fb3`): O(T) single shared
    `np.cumsum` over stacked `ln(R/G), ln(B/G), ln(R/B), ln(G)` × 3 ROIs, dual-scale
    `W = 6` (`0.022, 0.022, 0.035, 0.035`) and `W = 10` (`0.020, 0.020, 0.032, 0.030`)
    with symmetric same-sign flanking ramp cancellation (`_ramp_cancelled_step_3d`),
    outer edge-margin `W_edge = 3` (`0.040, 0.040, 0.065`), VFR-safe `max(lag-1, lag-2)`
    MAD noise-adaptive SNR gating (`z_3roi = 3.8`, `z_2roi = 4.6`), and branchless
    3-of-3 / 2-of-3 multi-ROI sign coherence (`_coherent_quorum_triggered`).
  - Wired `detect_awb_step(x)` into `resample()` immediately after the existing
    `p95 color_jump` check (preserving linear monotonic resampling unchanged), setting
    `flags.add('awb_step')` and returning `None` when triggered.
  - Hardened non-finite fail-closed behavior: `resample()` checks `np.all(np.isfinite(times))`
    and `np.all(np.isfinite(x))` before `color_jump` / `detect_awb_step` (emitting
    `non_finite_input` with zero `RuntimeWarning`s), and direct calls to `detect_awb_step()`
    on non-finite or malformed arrays fail closed (`True`).
- **`mac_app/session_quality.py` & `mac_app/test_session_quality.py`:** Registered
  `"awb_step"` explicitly under `QUALITY_ABSTENTION_CAUSES` and `_DECODER_PRIORITY`
  (immediately after `"color_jump"`) so AWB-withheld windows classify under
  `QualityCategory.QUALITY_ABSTENTION` (`cause="awb_step"`, `0` `unknown_abstention`) and
  preserve the AST completeness invariant.
- **`mac_app/comparison.py`:** Allowlisted `"awb_step"` in `REASONS` so Trace exports emit
  `status="withheld"`, `reasons=["awb_step"]`, `camera_bpm=None`, `quality=None`, and
  `green_ac_10hz=None` (omitted when `include_signal=False`) in strict `allow_nan=False`
  JSON instead of collapsing to `"other"`.
- **`mac_app/test_awb_guard.py`, `mac_app/Build.command`, `mac_app/test_portability.py`,
  and `mac_app/test_v4_interactions.py`:** Added 6 focused offline regression tests and
  wired `mac_app.test_awb_guard` into the required pre-packaging unit gate in
  `mac_app/Build.command` (strictly before sandboxed `mac_app.test_soak` and mandatory
  `MIRRXOR_REQUIRE_REAL_MODELS=1` real-weight parity), updating the `Build.command`
  step-failure and wiring assertions accordingly.

### Verification results

Executed strictly single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`,
`MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`) in an isolated temporary Python 3.13.18
venv populated strictly from local cached pip wheels (`--no-index`, pinned
`mac_app/requirements.txt`: `mlx==0.29.3`, `numpy==2.6.0`,
`opencv-python-headless==4.14.0.94`, `safetensors==0.8.0`, `PySide6-Essentials==6.8.3`,
`cryptography==51.0.1`, removed cleanly after testing), with `QT_QPA_PLATFORM=offscreen`,
zero private weights, zero cameras, no app rebuild/signing, and zero external network
access:

| Check | Measured result | Pass/Fail (`A1`–`A6`) |
| --- | --- | --- |
| Periodic AWB hunting FAR (`b4_square`, `ramped`, `wideband`, `vfr` with per-ROI drift) | **`0/60` (`0.0%` FAR)**; `60/60` withheld as `awb_step` (`green_ac` omitted, `allow_nan=False`) | **Pass (`A1`)** |
| Dual-scale `0.40–0.60 s` 6% AWB convergence ramps & edge-margin steps (`0.15 s`, `19.85 s`) | **`15/15` (`100%`)** ramps + **`2/2` (`100%`)** edge steps withheld as `awb_step` | **Pass (`A1`)** |
| Noisy clean pulse (`σ = 0.65, 0.85, 1.00, 1.50`), VFR low-SNR (`σ = 0.65`), flushing ramps, single-ROI glitches, existing `synthetic_frames(60/72/90/120)` | **`0/100` (`0.0%`)** noisy, **`0/30` (`0.0%`)** VFR low-SNR, **`0/40` (`0.0%`)** flushing/ambient ramps, **`0/20` (`0.0%`)** single-ROI glitches, **`4/4`** `synthetic_frames` accepted accurately | **Pass (`A2`)** |
| Coverage, Trace export, `ExactIncrementalSession`, `Erase`, paused Personalize | `SessionQualityTracker` records `awb_step` (`0` `unknown_abstention`); Trace exports `reasons=["awb_step"]`, `green_ac_10hz=None`; `Session.pair()` returns `"Camera abstained"` preserving exact `ExactSum` MAE/bias; `Reset`/`Erase` clears all state; `profile_ui.PAUSED == True` | **Pass (`A3`, `A6`)** |
| `NaN`/`±Inf` fail-closed interaction | `0` `RuntimeWarning`s; non-finite `times` intercepted as `non_finite_input` in `resample()`; direct `detect_awb_step` on `NaN`/`±Inf`/malformed fails closed (`True`); `mac_app.test_mlx_guardrails` **`8/8`** forward & reverse (`0/24` raw NaN/Inf false accepts) | **Pass (`A4`)** |
| Single-threaded CPU overhead (300 clean windows, GC-isolated, under `offline.sb`) | `base_resample_no_awb`: `0.107 / 0.113 / 0.122 ms` (p50/p95/p99); `detect_awb_step` alone: **`0.459 / 0.478 / 0.491 ms`** (`< 1.0 ms`); `full_resample_with_awb`: **`0.556 / 0.590 / 0.621 ms`** (`+0.449 ms` p50 net); benchmark peak RSS `116.9 MiB` | **Pass (`A5`)** |

- **Focused AWB guard suite (`mac_app.test_awb_guard`, under `mac_app/offline.sb`):**
  **6/6 passed** forward (`1.46 s`) and **6/6 passed** reverse (`1.41 s`).
- **Focused MLX guardrail suite (`mac_app.test_mlx_guardrails`, under `mac_app/offline.sb`):**
  **8/8 passed** forward (`1.11 s`) and **8/8 passed** reverse (`1.15 s`).
- **Combined sandboxed synthetic suite (`mac_app/offline.sb`, strictly single-threaded):**
  - **All 21 modules forward:** **236 run** (**234 passed**, **2 skipped** — optional
    `gguf` package not in `mac_app/requirements.txt` and nested `sandbox-exec` check, `0`
    failures, `0` errors) in `38.95 s`.
  - **20 non-soak modules forward:** **230 run** (**228 passed**, **2 skipped**, `0`
    failures, `0` errors) in `30.80 s`.
  - **20 non-soak modules reverse:** **230 run** (**228 passed**, **2 skipped**, `0`
    failures, `0` errors) in `25.49 s`.
  - **Standalone sandboxed soak & MLX timing gate (`mac_app.test_soak`, under
    `mac_app/offline.sb`):** **6/6 passed** forward (`9.82 s`, peak RSS `340.2 MiB`) and
    **6/6 passed** reverse (`9.87 s`, peak RSS `340.4 MiB`), confirming zero regression in
    12-hour dense v4+perf parity/paint/heap caps and 41-evaluation MLX Metal memory
    flatness/timing across both synthetic formats.
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed**
  (`11.55 s`, `0` skipped, peak RSS `30.8 MiB` — verifying `offline.sb` loopback-only
  rules and `Build.command` 12-step cutoff including `mac_app.test_awb_guard` on step 2
  and real `sandbox-exec` soak cutoff on step 3).
- **Real-weight parity gate (`mac_app.test_real_model_parity`, under `mac_app/offline.sb`):**
  **3/3 skipped** cleanly when `.private/macpulse` is absent (exit `0`) and **3/3 errors**
  (`FileNotFoundError`, exit `1`) when
  `MIRRXOR_REQUIRE_REAL_MODELS=1 MIRRXOR_REAL_MODEL_DIR=.private/macpulse`.
- **Pure-stdlib Qt-free suite (`python3.13`, 8 modules):** **107/107 passed** (`11.31 s`,
  `0` skipped).
- **Portability, compilation, and Swift checks:**
  - `python3.13 -m mac_app.portability --source .`:
    **`[PASS] source: . (0 errors, 0 warnings)`** (exit `0`).
  - `python3.13 -m compileall -q macpulse mac_app calibration`: exit `0`.
  - `swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift`: exit `0`.
  - `swiftc -O -parse-as-library -emit-object -target arm64-apple-macos15.0 -o /dev/null mac_app/Camera.swift`: exit `0`.

### Remaining limits and integration decision

- **Remaining limits:**
  1. *Owner-local real-weight parity:* No frozen private Pulse v0.4 weights
     (`.private/macpulse/model.{safetensors,gguf}`) were present; `macpulse/verify.py` and
     `MIRRXOR_REQUIRE_REAL_MODELS=1 ... mac_app.test_real_model_parity` must still run
     owner-locally during the `Build.command` rebuild (to verify zero false abstentions and
     exact score parity against the real weights).
  2. *Uncontrolled-lighting real camera verification:* All AWB, flushing, and noisy-clean
     tests used synthetic 3-ROI RGB traces, synthetic ranker weights, and offscreen Qt — not
     physical MacBook/USB/Continuity cameras with real Haar-cascade ROI jitter, H.264/HEVC
     codec compression, or uncontrolled room/window lighting. Real-camera field testing
     should verify (a) whether isolated 1-frame AE/AWB flashes occur on clean sessions
     (known O(T) box-mean sensitivity documented in `acd5fb3`) and (b) actual incidence of
     mild `3–8%` single AWB steps.
  3. *Multi-module single-process RSS note:* Standalone `test_soak` (`340.2–340.4 MiB`),
     unsandboxed `test_offline + test_portability` (`30.8 MiB`), and the latency benchmark
     (`116.9 MiB`) all stayed well under `500 MiB`; running all 20–21 PySide6 + MLX +
     OpenCV suites in one single Python process reached `566.9–746.8 MiB` lifetime
     `ru_maxrss` due to cumulative Qt/Metal shared-library allocations across suites.
- **Integration decision:** **Go — keep `awb_coherent_v2_dual` integrated in Mac v4
  (`qxlsz/sprint-mac-v4-awb`) for the owner-local `Build.command` rebuild.** All pre-locked
  `A1`–`A6` pass criteria and every Mac v4 unified safety invariant passed with `0`
  failures and `0` errors at `+0.449 ms` p50 (`0.459 ms` guard-only, `0.556 ms` full
  `resample`) single-threaded CPU overhead. Next gates are strictly owner-local: run one
  private `Build.command` rebuild with `.private/macpulse/` weights, verify real-weight
  parity (`test_real_model_parity` + `macpulse.verify`), and run short uncontrolled-lighting
  real MacBook/USB/Continuity camera checks.

## Mac `CameraISPGuard` integration: Center Stage disable, CFR lock, and quiet Video Effects hint (`research-value-loop`)

> **Phase:** `PREREGISTRATION INTEGRATION LOCK (PRE-IMPLEMENTATION)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-mac-isp-integration` (based cleanly on `origin/main` at `adadbb6`)
> **Verified prototype basis:** `origin/qxlsz/sprint-mac-camera-isp-guard` (`4c961d1`, 32/32 Swift/JS/Python tests pass, `swiftc -typecheck -warnings-as-errors` clean)

### Hypothesis and scope

Integrating the verified `CameraISPGuard.swift` + `isp_guard_bridge.py` prototype into `mac_app/` removes two concrete macOS Apple Silicon capture failure modes without breaking any MirrXor 0.4.1 privacy, packaging, or offline-verification invariant:

1. **Center Stage framing drift:** Programmatically taking app control of Center Stage (`centerStageControlMode = .app`, `isCenterStageEnabled = false`) during active capture prevents macOS from panning/cropping away from tracked forehead/cheek ROIs, while cleanly restoring the user's prior mode and toggle on teardown.
2. **VFR jitter:** Locking constant frame duration (30 fps CFR, with safe fallback to the active format's supported range and macOS 15+ guarded `isAutoVideoFrameRateEnabled = false` clearing) reduces variable frame-rate jitter before downstream resampling, while restoring `.invalid` durations on teardown.
3. **Portrait Effect / Studio Light chroma-luminance distortion:** Because macOS exposes Portrait Effect and Studio Light read-only (`isPortraitEffectActive`, `isStudioLightActive`), `Camera.swift` exposes a read-only `pulse_isp_status` C-ABI JSON snapshot, `capture.py` attaches `isp_guard` telemetry to frame metadata on start and on change (zero extra stdout lines), `isp_guard_bridge.py` evaluates it fail-closed in pure stdlib, and `Dashboard` / `charts.py` render a single quiet, non-nagging status hint beneath the camera preview **only** when Portrait Effect or Studio Light is active.

**Strict scope boundary:**
- **In scope:** `docs/mac-camera-preflight.md`, `mac_app/CameraISPGuard.swift`, `mac_app/Camera.swift`, `mac_app/isp_guard_bridge.py`, `mac_app/native.py`, `mac_app/capture.py`, `mac_app/app.py`, `mac_app/charts.py`, `mac_app/Build.command`, `mac_app/Build-Public-DMG.command`, `mac_app/Public.spec`, `mac_app/Pulse.spec`, `mac_app/portability.py`, `mac_app/test_camera_bridge.swift`, `mac_app/test_portability.py`, and new `mac_app/test_camera_isp_guard.py`.
- **Out of scope (zero edits):** `webapp/`, `watch_reference/`, locked benchmark/judge scripts, private weights, and binary `.dmg` artifacts.

### Pre-locked acceptance criteria (`I1`–`I6`)

| ID | Criterion | Verification method |
| --- | --- | --- |
| `I1` | **Center Stage disable & restore:** Opening a camera session disables Center Stage (`centerStageControlMode = .app`, `isCenterStageEnabled = false`) and teardown (`pulse_close`, stop, or failed start) restores the user's prior mode/enabled state idempotently. | `mac_app/test_camera_isp_guard.py` (compiled Swift + synthetic AVFoundation stand-ins) and `mac_app/test_camera_bridge.py` |
| `I2` | **Safe CFR lock & restore:** Active format's `videoSupportedFrameRateRanges` is checked before locking; `isAutoVideoFrameRateEnabled = false` is written **only** when `isAutoVideoFrameRateSupported && isAutoVideoFrameRateEnabled`; macOS 26+ `activeLockedVideoFrameDuration` is preferred when supported & valid, else `activeVideoMin/MaxFrameDuration`; unsupported 30 fps falls back cleanly; teardown resets frame durations to `.invalid`. | `mac_app/test_camera_isp_guard.py` (exact 30 fps, auto-VFR unsupported guard, 24 fps fallback, lock failure fail-safe, teardown restore) |
| `I3` | **Quiet, non-nagging Portrait / Studio Light hint:** `pulse_isp_status` -> `native.py` -> `capture.py` -> `isp_guard_bridge.py` -> `Dashboard.isp_hint()` -> `charts.py` surfaces a single calm hint beneath the preview frame **only** when Portrait Effect or Studio Light is active. Never blocks capture, never pops modals or auto-invokes Control Center, never mutates `ui.note`, `status_headline()`, `guidance()`, `previous_estimate()`, `Session`, `SessionQualityTracker`, or `Trace`, and adds zero extra stdout messages. | `mac_app/test_camera_isp_guard.py` + `mac_app/test_camera_bridge.py` + `mac_app/test_app.py` + `mac_app/test_public.py` |
| `I4` | **Strict macOS SDK & safety invariants:** `swiftc -typecheck -warnings-as-errors -target arm64-apple-macos15.0 mac_app/Camera.swift mac_app/CameraISPGuard.swift` exits `0` with zero iOS-only APIs; built-in MacBook and Continuity Camera never claim guaranteed hardware AWB lock (`hardware_awb_lock_claimed == False`, `downstream_awb_step_guard_required == True`); zero audio inputs or file outputs; `isp_guard_bridge.py` uses pure stdlib only. | `swiftc -typecheck -warnings-as-errors`, AST purity test, `mac_app/test_camera_status.py`, `mac_app/test_camera_isp_guard.py` |
| `I5` | **MirrXor 0.4.1 preservation & packaging:** Preserves `Built by Blood`, `Settings & Consent`, SHA-256 `updater.py`, `Link iPhone`, passive 20s aged display, `B2`/`D3`/`C3` trace fixes, `0.4.1` metadata, zero private weights; `Build.command` & `Build-Public-DMG.command` compile both `Camera.swift` and `CameraISPGuard.swift` into `@rpath/Camera.dylib` (`arm64-apple-macos15.0`); `mac_app.portability --source .` passes with `0` errors and `0` warnings. | `mac_app/test_public.py`, `mac_app/test_v4_interactions.py`, `mac_app/test_portability.py`, `python3.13 -m mac_app.portability --source .` |
| `I6` | **Offline sandboxed & single-threaded verification:** All suites run serially (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`) with caches/temp venv strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` (removed after testing): `mac_app` offline sandboxed suite (forward & reverse) under `mac_app/offline.sb`, unsandboxed `mac_app.test_offline` + `mac_app.test_portability`, and `mac_app.test_camera_isp_guard`. | Direct verification run recorded in post-verification addendum below |

### Post-verification addendum (`qxlsz/sprint-mac-isp-integration`)

Executed strictly single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, `OPENCV_FOR_THREADS_NUM=1`, `QT_THREAD_COUNT=1`, `QT_QPA_PLATFORM=offscreen`) with all caches, temp files, and an isolated temporary Python 3.13.18 venv routed strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` (venv removed cleanly after testing), zero physical camera access, zero external network access, zero `.dmg` builds, and zero edits outside `mac_app/` and `docs/mac-camera-preflight.md`:

- **Production Swift adapter lifetime fix discovered during integration:** In `CameraISPGuard.applySessionGuards(avDevice:avInput:)`, the temporary `AVFoundationDeviceAdapter` / `AVFoundationDeviceInputAdapter` wrappers were previously held only via `weak` references (`guardedDevice` / `guardedInput`), which would deallocate immediately on return and skip resetting `activeVideoMinFrameDuration` / `activeVideoMaxFrameDuration` / `activeLockedVideoFrameDuration` to `.invalid` on teardown. `mac_app/CameraISPGuard.swift` now retains `ownedDeviceAdapter` and `ownedInputAdapter` until `restoreOnTeardown()`, verified end-to-end by `CompiledSwiftISPGuardTests.test_open_disables_center_stage_locks_cfr_and_close_restores_both`.
- **Swift typecheck & static audit:**
  - `swiftc -typecheck -warnings-as-errors -target arm64-apple-macos15.0 mac_app/Camera.swift mac_app/CameraISPGuard.swift`: **exit `0`** (`0` warnings, `0` errors).
  - `python3.13 -m mac_app.portability --source .`: **`[PASS] source: . (0 errors, 0 warnings)`** (exit `0`).
  - `python3.13 -m compileall -q mac_app macpulse`: **exit `0`**.
- **Focused ISP guard suite (`mac_app.test_camera_isp_guard`, under `mac_app/offline.sb`):**
  - **14/14 passed** (`0` skipped, `0` failures, `0` errors) both forward and reverse — covering pure-stdlib AST purity, forbidden iOS/audio API checks, `Public.spec`/`Pulse.spec`/`Build.command`/`Build-Public-DMG.command` contracts, quiet Portrait/Studio Light hint filtering, fail-closed malformed JSON parsing, all 6 compiled Swift synthetic scenarios, Center Stage `.user` + `.cooperative` disable/restore with zero illegal `.user` writes, CFR 30 fps lock/restore, macOS 15+ auto-VFR unsupported safety guard, 24 fps fallback, non-fatal `lockForConfiguration()` failure, mid-session Portrait/Studio Light toggle propagation, `capture.py` zero-extra-message metadata attachment, and `Dashboard` (`public=True` & `public=False`) quiet hint rendering.
- **Full `mac_app` offline sandboxed suite (22 modules serially under `mac_app/offline.sb`):**
  - **Forward:** **229 run (223 passed, 6 skipped** — 3 nested `sandbox-exec` tests in `test_offline`/`test_portability` and 3 owner-local private-weight tests in `test_real_model_parity`, **0 failures, 0 errors)**.
  - **Reverse:** **229 run (223 passed, 6 skipped, 0 failures, 0 errors)** across all 22 modules (note: `test_awb_guard`'s wall-clock p95 timing check saw a transient shared-host CPU spike on the initial reverse pass and passed `6/6` on immediate re-run alongside `test_app` `37/37`).
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed** (`0` skipped, `0` failures, `0` errors), confirming `offline.sb` loopback-only isolation, `Build.command` 12-step cutoff gating `mac_app.test_camera_isp_guard` on step 2, and real `swiftc` `Camera.dylib` metadata (`arm64`, `@rpath/Camera.dylib`, `min_macos 15.0`, Apple system dylibs only).
- **Integration decision:** **Go (`I1`–`I6` all passed).** Ready for review and owner-local MacBook/Continuity/USB real-camera verification and DMG/ZIP rebuild when scheduled.

## Mac 5-state primary-face lock integration (`research-value-loop`)

> **Phase:** `PREREGISTRATION INTEGRATION LOCK (PRE-IMPLEMENTATION)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-mac-multiface-integration` (based cleanly on `origin/qxlsz/sprint-mac-isp-integration` at `4f54e2b`)
> **Verified prototype basis:** `origin/qxlsz/sprint-multiface-lock-proto` (`9db7b8e`, 6/6 gates passed, 92.5% passerby recovery, 100% persistent 35%-area background face recovery, 100% occlusion coast/reset recovery, 0/100 silent identity-mixed windows, deterministic SHA-256)

### Hypothesis and scope

Porting the verified pure-stdlib 5-state primary-face lock (`UNLOCKED`, `ACQUIRING`, `LOCKED`, `OCCLUDED_COAST`, `REACQUIRE_OR_RESET`) from `9db7b8e:experiments/multiface_lock/lock.py` into `mac_app/face_lock.py` and wiring it into `mac_app/capture.py` (with epoch-reset propagation into `mac_app/session_quality.py` and `mac_app/app.py`) closes the dominant real-world `multiple_faces` capture dropout path without introducing any silent identity-mixed rPPG windows or breaking MirrXor 0.4.1 privacy, ISP guard, or offline-verification invariants:

1. **Recover harmless background faces:** While `LOCKED` in a confirmed `identity_epoch`, Tier-1 small/distant non-overlapping background passersby and persistent smaller background faces (`<= 42%` primary area, clear of primary ROI by `>= 0.15 * primary_w`, `IoU <= 0.05`) are ignored in `capture.py` so `StreamingDecoder` receives only the locked primary box and never wipes out the seated user's 20 s window.
2. **Brief occlusion coasting with strict ceiling:** Brief `< 0.50 s` occlusions / hand waves enter `OCCLUDED_COAST` with velocity-bounded exponentially damped prediction in the same `identity_epoch`; any occlusion `> 0.50 s` (`t_coast_max`) fails closed into `REACQUIRE_OR_RESET` with an `identity_epoch` bump.
3. **Fail-closed identity protection & epoch-reset cleanliness:** Any `identity_epoch` bump (from `REACQUIRE_OR_RESET` on overlapping faces `IoU > 0.05`, imminent path crossings, peer foreground intrusion `>= 75%` area, sustained Tier-2 foreground bystander, multi-match ambiguity, abrupt box jump, primary scale drift, coast timeout, pixel `"cut"`, or fresh lock acquisition) immediately resets the optical buffer (`decoder.reset()` while preserving monotonic `reading_id`) and cleanly resets `SessionQualityTracker` and aged display state (`_last_display`, `personal`) with **0 silent identity-mixed windows**. Foreground multi-face conflicts still surface `"multiple_faces"` so `Dashboard` pauses for privacy.

**Closest rivals rejected:**
- *Keep strict `len(faces) > 1` immediate veto on every Haar tick:* Leaves 122/154 structural FIT `multiple_faces` failures wiping out seated recordings on harmless background passersby and posters/coworkers (`0–10%` recovery in `9db7b8e`).
- *Naive largest-face selection:* Recovers background faces but fails catastrophically with `99/100` silent identity-mixed windows on seat swaps and path crossings (`9db7b8e`).

**Strict scope boundary:**
- **In scope:** `docs/mac-camera-preflight.md`, `mac_app/face_lock.py`, `mac_app/capture.py`, `mac_app/session_quality.py`, `mac_app/app.py`, `mac_app/portability.py`, `mac_app/Build.command`, `mac_app/test_portability.py`, and new `mac_app/test_face_lock.py`.
- **Out of scope (zero edits):** `webapp/`, `watch_reference/`, `macpulse/` (existing direct decoder invalidation and real-model parity tests stay intact), `Camera.swift` / `CameraISPGuard.swift`, private weights, and binary `.dmg` artifacts.

### Pre-locked acceptance criteria (`F1`–`F6`)

| ID | Criterion | Verification method |
| --- | --- | --- |
| `F1` | **Pure-stdlib 5-state lock port:** `mac_app/face_lock.py` imports pure Python stdlib only (no OpenCV, NumPy, PySide6, OS, network, or file I/O), preserves all 5 states and locked `9db7b8e` thresholds verbatim, and exposes privacy-safe (coordinate-free) metadata builders. | AST purity check & unit state-machine tests in `mac_app/test_face_lock.py` |
| `F2` | **Background passerby & persistent smaller background face recovery:** Through `capture.py`'s `FaceLockGuard` + `RepeatGuard` + real `PulseDecoder` / `POSDecoder` (`synthetic` weights), seated subjects sustain continuous 20 s accepted BPM windows across Tier-1 background passersby, persistent 35%-area background faces, and brief `< 0.50 s` occlusions without emitting `"multiple_faces"` or resetting `identity_epoch`. | End-to-end synthetic `capture.run` tests in `mac_app/test_face_lock.py` |
| `F3` | **Zero silent identity-mixed windows & clean epoch-bump reset:** Across seat swaps, overlapping faces (`IoU > 0.05`), imminent crossings, peer foreground intrusions (`>= 75%` area), sustained Tier-2 foreground bystanders, coast timeouts (`> 0.50 s`), and pixel cuts, every `identity_epoch` bump immediately resets the optical buffer (`decoder.batch` emptied, monotonic `reading_id` preserved), clears `Dashboard._last_display` / `personal`, and cleanly resets `SessionQualityTracker` state with exact partition invariants and `0` mixed-identity windows. Foreground multi-face conflicts still emit `"multiple_faces"` and pause `Dashboard` for privacy. | Adversarial identity-swap, crossing, intrusion, coast-timeout, and `Dashboard` / `SessionQualityTracker` tests in `mac_app/test_face_lock.py` |
| `F4` | **MirrXor 0.4.1 & ISP guard preservation:** Keeps `Personalize` paused (`PAUSED = True`), `Settings & Consent`, SHA-256 `updater.py`, `Built by Blood`, `CameraISPGuard` (Center Stage disable, CFR lock, quiet Portrait/Studio Light hint), `B2`/`D3`/`C3` trace fixes, zero private weights, and all existing `test_loop`, `test_camera_resume`, `test_camera_bridge`, `test_app`, `test_public`, `test_session_quality`, `test_v4_interactions`, and `test_camera_isp_guard` contracts intact. | Full `mac_app` offline sandboxed suite (forward & reverse) + `swiftc -typecheck -warnings-as-errors` |
| `F5` | **Build & portability gate:** `mac_app/face_lock.py` is scanned in `mac_app/portability.py` (`SOURCE_FILES_TO_SCAN`), `mac_app.test_face_lock` is gated in `mac_app/Build.command` (verified by `mac_app/test_portability.py`), `python3.13 -m mac_app.portability --source .` passes with `0` errors and `0` warnings, and `compileall` passes cleanly. | `mac_app/test_portability.py`, `python3.13 -m mac_app.portability --source .`, `compileall` |
| `F6` | **Serial offline verification & attribution:** All tests run serially/single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`) with caches/temp venv strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` (removed after testing), `mac_app/offline.sb` forward & reverse, unsandboxed `test_offline` + `test_portability`, and `qxlsz <qxlsz@users.noreply.github.com>` as both Git author and committer on every commit pushed to `origin/qxlsz/sprint-mac-multiface-integration`. | Direct verification run recorded in post-verification addendum below |

### Post-verification addendum (`qxlsz/sprint-mac-multiface-integration`)

Executed strictly serially/single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, `OPENCV_FOR_THREADS_NUM=1`, `QT_THREAD_COUNT=1`, `QT_QPA_PLATFORM=offscreen`) with all caches, temp files, and an isolated temporary Python 3.13 venv routed strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` (temp venv removed cleanly after testing), zero physical camera access, zero external network access, zero `.dmg` builds, and zero edits outside `mac_app/` and `docs/mac-camera-preflight.md`:

- **Implementation summary:**
  - Ported the verified pure-stdlib 5-state `PrimaryFaceLock` (`UNLOCKED`, `ACQUIRING`, `LOCKED`, `OCCLUDED_COAST`, `REACQUIRE_OR_RESET`) verbatim from `9db7b8e:experiments/multiface_lock/lock.py` into `mac_app/face_lock.py`, adding fail-closed box conversion (`detections_from_boxes`, `box_to_scaled_tuple`), coordinate-free IPC metadata (`face_lock_summary_payload`), active frame-size-change reset (`set_frame_size`), and pixel-cut reset (`make_cut_reset_output`).
  - Wired `FaceLockGuard` into `mac_app/capture.py` (wrapping real `StreamingDecoder`s inside `RepeatGuard` at the 0.24 s detector cadence while leaving `FixedFace` full-frame crop unit fixtures and `Mock` decoders untouched), filtering out Tier-1 background passersby and persistent smaller background faces while `LOCKED`, coasting brief `< 0.50 s` occlusions in-epoch, and immediately resetting the decoder's optical buffer (preserving monotonic `reading_id`) on every `identity_epoch` bump or pixel `"cut"`.
  - Wired `SessionQualityTracker.record_identity_epoch_reset(t)` (`mac_app/session_quality.py`) and `Dashboard._apply_face_lock()` (`mac_app/app.py`) so every `identity_epoch` bump cleanly resets session quality state and clears aged display state (`_last_display`, `personal`), while foreground multi-face conflicts (`MULTI_FACE_RESET_REASONS`) still emit `"multiple_faces"` and pause capture for privacy.
  - Added `mac_app/face_lock.py` to `mac_app/portability.py` (`SOURCE_FILES_TO_SCAN`) and gated `mac_app.test_face_lock` in `mac_app/Build.command` (verified by `mac_app/test_portability.py`).
- **Swift typecheck & static audit:**
  - `swiftc -typecheck -warnings-as-errors -target arm64-apple-macos15.0 mac_app/Camera.swift mac_app/CameraISPGuard.swift`: **exit `0`** (`0` warnings, `0` errors).
  - `python3.13 -m mac_app.portability --source .`: **`[PASS] source: . (0 errors, 0 warnings)`** (exit `0`).
  - `python3.13 -m compileall -q mac_app macpulse`: **exit `0`**.
- **Focused primary-face lock suite (`mac_app.test_face_lock`, under `mac_app/offline.sb`):**
  - **13/13 passed** forward (`6.20 s`, peak RSS `149.3 MiB`) and **13/13 passed** reverse (`6.39 s`, peak RSS `148.2 MiB`), `0` skipped, `0` failures, `0` errors — covering pure-stdlib AST purity, 5-state transitions & determinism, Tier-1 background passerby & persistent 35%-area background face recovery through both `POSDecoder` and synthetic `PulseDecoder`, brief `< 0.50 s` occlusion coasting, seat-swap optical-buffer reset with `0` silent identity-mixed windows and strictly monotonic `reading_id`, overlapping-face & pixel-cut fail-closed resets, `SessionQualityTracker` epoch-bump reset & privacy canary isolation, `Dashboard` aged-display clearing & foreground `multiple_faces` privacy pause, and MirrXor 0.4.1 preservation (`profile_ui.PAUSED == True`, `Built by Blood`, `Build.command`, `portability.py`).
- **Full `mac_app` offline sandboxed suite (23 modules serially under `mac_app/offline.sb`):**
  - **Forward:** **242 run (236 passed, 6 skipped** — 3 nested `sandbox-exec` checks in `test_offline`/`test_portability` and 3 owner-local private-weight tests in `test_real_model_parity`, **0 failures, 0 errors)**.
  - **Reverse:** **242 run (236 passed, 6 skipped, 0 failures, 0 errors)** across all 23 `mac_app` modules, plus `macpulse.test_fixtures` **10 run (9 passed, 1 skipped, 0 failures, 0 errors)**.
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed** (`0` skipped, `0` failures, `0` errors, peak RSS `31.8 MiB`), verifying `offline.sb` loopback-only rules and `Build.command` 12-step cutoff gating `mac_app.test_face_lock` on step 2.
- **Integration decision:** **Go (`F1`–`F6` all passed).** Ready for review and owner-local MacBook/Continuity/USB real-camera verification alongside `CameraISPGuard` when scheduled.

## Mac 10 s early POS, brief-disturbance masking & seat-swap guard integration (`research-value-loop`)

> **Phase:** `PREREGISTRATION INTEGRATION LOCK (PRE-IMPLEMENTATION)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-mac-short-window-pos` (based cleanly on `origin/qxlsz/sprint-mac-multiface-integration` at `56220c1`)
> **Verified prototype basis:** `origin/qxlsz/sprint-short-window-pos` (`25bc13c`, Conditional-Go for Mac POS lifting simulated `owner_like` live time-with-reading from `12%` to `58%` (`47.7 s / 83 s`) with `0/937` added `> 10 BPM` errors, `0` added harmonics, `0.2%` decoy strict-gate acceptance, and `G1`–`G11` passed under `A10C`; No-Go for `webapp/`)

### Hypothesis and scope

Integrating the verified `A10C` short-window POS policy from `25bc13c:experiments/short_window/{estimator.py,policies.py}` cleanly inside `mac_app/` (pure-stdlib `mac_app/short_window_pos.py`, wired into `mac_app/capture.py`, `mac_app/session.py`, `mac_app/session_quality.py`, `mac_app/comparison.py`, `mac_app/camera_status.py`, `mac_app/app.py`, `mac_app/charts.py`, `mac_app/portability.py`, `mac_app/Build.command`) lifts Mac POS time-with-reading on seated sessions with brief glitches while maintaining strict fail-closed seat-swap and noise-decoy safety:

1. **POS path only (additive `A10C` ladder):** Runs strictly on `POSDecoder` (`public` / experimental POS path); `PulseDecoder` (trained 20 s MLX/GGUF ranker) stays untouched at 20 s. A clean full 20 s window always uses the shipped 20 s gate; otherwise the longest admissible window in `(20, 16, 12, 10)` s is judged once per second by the strict gate (`m(T) = 0.35`, half-rate harmonic ratio `<= 0.5`, equal-clean-support halves agreement within `100 / T` BPM, `>= 2/3` regions agreeing within `100 / T` BPM, plus scaled raw/spectral/chroma checks) with no retry on shorter windows.
2. **Brief-disturbance masking + mandatory 5 s seat-swap confirmation + `identity_epoch` reset:** Drops 1.6 s POS blocks straddling detected AWB/exposure steps (`W = 6, 10`, edge `W = 3`) or block POS/brightness spread outliers (`> 2.5 × median`), keeping the time axis intact when `>= 10 s` stay clean, `<= 40%` lost, max hole `<= 4 s`, and newest block kept. Every masked window MUST pass the 5 s post-disturbance confirmation rule (post-disturbance stretch alone peaks within `max(5, 50 / s)` BPM with `>= 0.35` signal share and `>= 2/3` regional agreement). `PrimaryFaceLock.identity_epoch` is wired directly from `FaceLockGuard` into `ShortWindowPOSGuard` so any `identity_epoch` bump (seat swap with lost face, coast timeout, overlapping faces, intrusion, cut, or frame-size change) immediately wipes the optical buffer, mask history, and confirmation state—lost faces are NEVER bridged and seat swaps NEVER carry over the previous person's BPM.
3. **Clear `Early · provisional` labeling & strict exclusion from calibration / Personalize:** Early 10–19 s estimates are labeled `Early · provisional` in UI (`camera_status.py` / `charts.py`) and tracked separately from full 20 s `Fresh` in `SessionQualityTracker` / `SessionQualitySummary` (preserving exact 7-category partition invariants) and Trace export (`comparison.py`, dropping non-200-sample `green_ac_10hz`). Early and masked estimates are strictly excluded from Watch pairing error accumulators (`Session.pair`) and from any calibration / `Personalize` buffers (`Dashboard.accept` never passes them to `profile.observe()`, and `profile_ui.PAUSED` stays `True`).

**Closest rivals rejected:**
- *Shortening `WINDOW = 10` directly in `macpulse/stream.py`:* Silently disables `outside_band`, leaks 7.5% false readings on noise decoys, and breaks the 20 s trained `PulseDecoder` ranker (`25bc13c`).
- *Masking without confirmation (`A10M` / `M20`):* Bridges same-box seat swaps without a lost face and carries over the previous person's BPM in `12/12` final (`70/72` pooled) swap sessions (`25bc13c`, failed `G11`).
- *Bridging lost faces (`A10X`):* Carries over the previous person's BPM in `8/8` switch sessions (`25bc13c`, failed `G8`).

**Strict scope boundary:**
- **In scope:** `docs/mac-camera-preflight.md`, `mac_app/short_window_pos.py`, `mac_app/capture.py`, `mac_app/session.py`, `mac_app/session_quality.py`, `mac_app/comparison.py`, `mac_app/camera_status.py`, `mac_app/app.py`, `mac_app/charts.py`, `mac_app/portability.py`, `mac_app/Build.command`, `mac_app/test_portability.py`, and new `mac_app/test_short_window_pos.py`.
- **Out of scope (zero edits):** `webapp/`, `watch_reference/`, `macpulse/` (preserving `PulseDecoder` 20 s ranker, `verify.py`, and real-model parity untouched), `Camera.swift` / `CameraISPGuard.swift`, private weights, and binary `.dmg` artifacts.

### Pre-locked acceptance criteria (`S1`–`S6`)

| ID | Criterion | Verification method |
| --- | --- | --- |
| `S1` | **Pure-stdlib `A10C` POS engine & POS-only scope:** `mac_app/short_window_pos.py` imports pure Python stdlib only (no OpenCV, NumPy, PySide6, OS, network, or file I/O), implements the exact `25bc13c` `(20, 16, 12, 10)` s ladder, strict gate (`m = 0.35`, harmonic `<= 0.5`, equal-support halves, `>= 2/3` regions), `2.5×` outlier + AWB step masking, and 5 s post-disturbance confirmation. `PulseDecoder` is never wrapped by `ShortWindowPOSGuard`. | AST purity check & unit tests in `mac_app/test_short_window_pos.py` |
| `S2` | **10 s early reading & brief-disturbance recovery:** Clean synthetic POS streams emit an accurate `Early · provisional` reading by `10–11 s` and transition seamlessly to full 20 s unmasked `Fresh` at `20 s`. After a 1–3 s AWB step or tracked brightness/expression disturbance on the same seated person, confirmed masking restores the accurate BPM ~5 s after the disturbance ends instead of withholding for 20 s. | End-to-end `ShortWindowPOSGuard` & `capture.run` tests in `mac_app/test_short_window_pos.py` |
| `S3` | **Seat-swap confirmation & `identity_epoch` hard reset (0 old-person carry-overs):** (a) Any `PrimaryFaceLock` `identity_epoch` bump (lost-face swap, coast timeout `> 0.50 s`, overlapping intruder, cut) immediately resets `ShortWindowPOSGuard`'s buffer, mask, and confirmation state (`0` mixed/old-person windows, strictly monotonic `reading_id`). (b) Seamless same-box seat swaps without a lost face (new person at different BPM or static photo) fail the 5 s post-disturbance confirmation rule and NEVER carry over the previous person's BPM. | Seat-swap & `identity_epoch` adversarial tests in `mac_app/test_short_window_pos.py` |
| `S4` | **0/N decoy false accepts & `Early · provisional` calibration exclusion:** Across no-pulse noise, static-photo, coloured-noise, periodic AWB-hunting, and non-finite decoys, the strict gate + confirmation rule produces `0/N` false accepts. Early 10–19 s estimates render as `Early · provisional` in UI and `SessionQualitySummary`, are excluded from `Session.pair()` Watch error stats and `PersonalCalibration.observe()`, keep `profile_ui.PAUSED == True`, and omit non-200-sample `green_ac_10hz` in Trace JSON. | Decoy, UI, `Session`, `SessionQualityTracker`, `comparison`, and `Dashboard` tests in `mac_app/test_short_window_pos.py` |
| `S5` | **MirrXor 0.4.1, `CameraISPGuard`, `PrimaryFaceLock` & build/portability preservation:** `swiftc -typecheck -warnings-as-errors` passes (`0` warnings/errors); `mac_app/short_window_pos.py` is scanned in `mac_app/portability.py` (`0` errors/warnings); `mac_app.test_short_window_pos` is gated in `mac_app/Build.command` (verified by `mac_app/test_portability.py`); and all existing `mac_app` tests (`test_face_lock`, `test_camera_isp_guard`, `test_app`, `test_public`, `test_session_quality`, `test_comparison`, `test_loop`, `test_camera_resume`, `test_camera_bridge`, `test_v4_interactions`, `test_awb_guard`, `test_mlx_guardrails`, `test_updater`, etc.) pass with zero regressions. | `swiftc`, `mac_app.portability --source .`, `compileall`, and full offline `mac_app` suite |
| `S6` | **Serial offline verification, shared-machine cap & attribution:** All tests run serially/single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`) with ALL caches/temp dirs/venv strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` (temp venv removed after testing), all sandboxed `mac_app` modules forward & reverse under `mac_app/offline.sb`, unsandboxed `test_offline` + `test_portability`, and `qxlsz <qxlsz@users.noreply.github.com>` as both Git author and committer on every commit pushed to `origin/qxlsz/sprint-mac-short-window-pos`. | Direct verification run recorded in post-verification addendum below |

### Post-verification addendum (`qxlsz/sprint-mac-short-window-pos`)

Executed strictly serially/single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, `OPENCV_FOR_THREADS_NUM=1`, `QT_THREAD_COUNT=1`, `QT_QPA_PLATFORM=offscreen`) with all caches, temp files, and an isolated temporary Python 3.12 venv routed strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` (temp venv removed cleanly after testing), zero physical camera access, zero external network access during sandboxed runs, zero `.dmg` builds, and zero edits outside `mac_app/` and `docs/mac-camera-preflight.md`:

- **Implementation summary:**
  - Implemented the preregistered pure-stdlib `A10C` short-window POS engine in `mac_app/short_window_pos.py` (strictly pure stdlib AST-verified; `(20, 16, 12, 10)` s ladder, strict gate `m = 0.35`, half-rate harmonic `<= 0.5`, equal-clean-support halves & `>= 2/3` region consensus within `100 / T` BPM, dual-scale `W = 6, 10` + edge `W = 3` AWB step localization + `2.5×` POS/brightness block outlier masking, mandatory 5 s post-disturbance seat-swap confirmation, and `ShortWindowPOSGuard` with `sync_identity_epoch()`).
  - Wired `ShortWindowPOSGuard` into `mac_app/capture.py` strictly on the local `POSDecoder` path (never `PulseDecoder`), receiving `PrimaryFaceLock.identity_epoch` & `epoch_reset` directly from `FaceLockGuard` (including `"cut"` resets) so any `identity_epoch` change immediately wipes optical buffer, mask history, and confirmation state while preserving strictly monotonic `reading_id`.
  - Wired `Early · provisional` labeling and calibration/Personalize exclusion across `mac_app/camera_status.py` (`Early · provisional` for 10–19 s, `Bridged · provisional` for 20 s masked+confirmed), `mac_app/charts.py` (distinct gold provisional headline/timeline marker and separate `Early · provisional` vs `Full` coverage readout), `mac_app/session_quality.py` (`early_provisional_seconds`, `full_fresh_reading_seconds`, `masked_reading_seconds` preserving the exact 7-category partition and clearing on `record_identity_epoch_reset`), `mac_app/session.py` (`Session.pair` excludes early/masked windows with `"Early provisional window"`, separating `early_usable` from `usable`), `mac_app/comparison.py` (exports `window_seconds`/`early`/`masked`/`provisional`, drops non-200-sample `green_ac_10hz`), and `mac_app/app.py` (strictly excludes early/masked rows from `profile.observe()` and aged `_last_display`, keeping `profile_ui.PAUSED = True`).
  - Added `mac_app/short_window_pos.py` to `mac_app/portability.py` (`SOURCE_FILES_TO_SCAN`) and gated `mac_app.test_short_window_pos` in `mac_app/Build.command` (verified by `mac_app/test_portability.py`).
- **Swift typecheck & static audit:**
  - `swiftc -typecheck -warnings-as-errors -target arm64-apple-macos15.0 mac_app/Camera.swift mac_app/CameraISPGuard.swift`: **exit `0`** (`0` warnings, `0` errors).
  - `python3.12 -m mac_app.portability --source .`: **`[PASS] source: . (0 errors, 0 warnings)`** (exit `0`).
  - `python3.12 -m compileall -q mac_app macpulse`: **exit `0`**.
- **Focused short-window POS suite (`mac_app.test_short_window_pos`, under `mac_app/offline.sb`):**
  - **11/11 passed** forward (`5.12 s`) and **11/11 passed** reverse (`5.09 s`, `285.7 MiB` RSS), `0` skipped, `0` failures, `0` errors — covering pure-stdlib AST purity, POS-only scope (`PulseDecoder` unwrapped), 10 s early reading & seamless 20 s handoff with monotonic `reading_id`, 5 s confirmed AWB-step & brightness-glance recovery (withholding when `< 5 s` remain), **0/12** old-person BPM carry-overs on seamless same-box seat swaps without a lost face (while unconfirmed A10M reproduces the leak), immediate `identity_epoch` reset & end-to-end `FaceLockGuard` seat swap with **0** mixed windows, **0/135** decoy false accepts across white noise / static photo / coloured noise / periodic AWB hunting / non-finite batches, `Early · provisional` UI rendering & `SessionQualitySummary` sub-accounting, `Session.pair` & `profile.observe()` exclusion, Trace JSON allowlist, and MirrXor 0.4.1 / `Build.command` / portability preservation.
- **Full `mac_app` offline sandboxed suite (24 modules serially under `mac_app/offline.sb`):**
  - **Forward:** **253 run (247 passed, 6 skipped** — 3 nested `sandbox-exec` checks in `test_offline`/`test_portability` and 3 owner-local private-weight tests in `test_real_model_parity`, **0 failures, 0 errors)**.
  - **Reverse:** **253 run (247 passed, 6 skipped, 0 failures, 0 errors)** across all 24 `mac_app` modules, plus `macpulse.test_fixtures` **10 run (9 passed, 1 skipped, 0 failures, 0 errors)**.
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed** (`0` skipped, `0` failures, `0` errors), verifying `offline.sb` loopback-only rules and `Build.command` 12-step cutoff gating `mac_app.test_short_window_pos` on step 2.
- **Integration decision:** **Go (`S1`–`S6` all passed).** Ready for review and owner-local consented real-camera validation alongside `CameraISPGuard` and `PrimaryFaceLock` before any default-on rollout or DMG rebuild.

## Mac lag-alignment v3 trace-pairing integration (`research-value-loop`)

> **Phase:** `PREREGISTRATION INTEGRATION LOCK (PRE-IMPLEMENTATION)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-mac-lag-align-v3` (based cleanly on `origin/qxlsz/sprint-mac-short-window-pos` at `d8fefff`)
> **Verified prototype basis:** `origin/qxlsz/sprint-lag-align-v3` (`29b4a37`, Conditional-Go on apps honoring explicit `ref_source`: 20/20 Claude audit attacks passed on unseen seeds, `guided_breathing` 0.00% wrong, `strap_rest` 97.4% yield / 0.00% wrong, 14/14 input-damage checks with 0 silent changes / 0 non-finite references, 6/6 V2 gates, 4/4 NC controls, 27/27 unit tests in 19.6 MB RSS)

### Hypothesis and scope

Porting the verified pure-stdlib lag-alignment v3 algorithm (`29b4a37:experiments/support/lag_alignment/{spectral.py,alignment.py}`) into `mac_app/lag_align_v3.py` and wiring it cleanly into `mac_app/comparison.py` (with optional `ref_source` metadata on `Session`, packaging/portability registration in `mac_app/portability.py` and `mac_app/Build.command`, and full unit/parity regression coverage in `mac_app/test_lag_align_v3.py`) upgrades offline/trace reference pairing for Mac sessions while staying 100% backward-compatible with existing Watch CSV / Relay / Shortcut / BLE / chest-strap traces and preserving all MirrXor invariants:

1. **Exact new module (`mac_app/lag_align_v3.py`, pure Python stdlib, zero external deps):**
   - Imports strictly Python stdlib (`__future__`, `bisect`, `cmath`, `dataclasses`, `math`, `typing`) — zero NumPy, OpenCV, MLX, PySide6, OS, subprocess, network, or disk I/O.
   - Preserves verbatim algorithmic parity with `29b4a37`:
     - **Camera spectral & coherence gates:** 20 s Hann-windowed radix-2 FFT + three 10 s segments (`[0, 10]`, `[5, 15]`, `[10, 20] s`), 3-segment spread (`<= 2.5` BPM; `<= 1.0` BPM for `unknown`), segment-to-full agreement (`<= 3.0` BPM), local peak-to-background ratio (`>= 25.0` over `[5.5, 16.0]` BPM shoulders), 3-segment & disjoint-half phase coherence (`C3 >= 0.78`, `C12 >= 0.72`), 4-quarter envelope coherence & stationarity (`C4 >= 0.80`, `amp_ratio_4q >= 0.40`), and lazy 20 s pre-window steadiness (`pre_window_20s_ok`, enforced for `unknown`). Provides both exact 30 Hz `estimate_camera_window` (bit-exact `29b4a37` parity) and 10 Hz `estimate_camera_window_10hz` for `mac_app`'s 200-sample `green_ac_10hz` trace windows.
     - **Reference sanitization, Hann quadrature & guards:** `clean_reference_series` (length check, non-finite timestamp global fail-closed, non-finite BPM local poisoning, chronological sort, duplicate deduplication within `1e-9` s, conflicting-BPM interval rejection), `hann_matched_reference` (`HANN_MAX_INTERNAL_GAP_S = 8.0`, `HANN_MAX_GAP_HALF_S = 4.0`, `HANN_MIN_SAMPLES = 3`, `HANN_MIN_MASS = 0.75`, `now_s` / `HANN_END_SETTLE_MARGIN_S = 2.5` settle guard), `group_strap_means` (`STRAP_BIN_S = 5.0` s), and `evaluate_ref_guard` (OLS slope, range, step, and detrended residual-range guards aligned to `[t_start + tau, t_end + tau]`).
   - **Explicit `ref_source` mapping with fail-closed defaults:**
     - `apple_watch_workout` (maps to v3 `"watch_workout"`): `tau_hat = 7.0 s` (or calibrated `tau_bench_cal` in `P8`), Watch guard (`max_slope = 0.25`, `max_range = 6.0`, `max_step = 4.0`, `max_residual_range = 3.5`), 3-segment `seg_spread <= 2.5` BPM.
     - `ble_chest_strap` (maps to v3 `"chest_strap"`): `tau_hat = 0.0 s`, 5 s mean-grouped chest-strap guard (`group_bin_s = 5.0`, `max_residual_range = None`), 3-segment `seg_spread <= 2.5` BPM.
     - `unknown_legacy` (maps to v3 `"unknown"`): fail-closed default whenever `ref_source` is omitted (`None` / `""`) or comes from unverified legacy transport labels (`"Relay"`, `"CSV"`, `"Shortcut"`, `"Manual ≈"`, `"typed"`): `tau_hat = 7.0 s`, strict `seg_spread <= 1.0` BPM, 20 s pre-window steadiness (`pre_window_20s_ok`), stricter reference limits (`max_slope = 0.10`, `max_range = 4.0`, `max_step = 3.0`, `max_residual_range = 3.0`), and automatic 5 s mean grouping when `median_dt < 2.0 s`. Unrecognized explicit `ref_source` strings fail closed with `ValueError`.
2. **Backward-compatible `mac_app/comparison.py` wiring:**
   - Adds `align_trace_v3(session_or_trace, *, ref_source=None, ref_samples=None, now_s=None, tau_bench_cal=None)` accepting either a live `Session` or a parsed legacy/current Trace JSON dict (`snapshot()` output), defaulting `ref_source` fail-closed to `unknown_legacy`, excluding manual/typed entries (`TYPED` / `"typed"`) from reference series, using full v3 waveform gates when 200-sample `green_ac_10hz` is present (and recording `camera_spectral_verified=False` with strict BPM-steadiness + v3 reference-guard fallback when `green_ac_10hz` is absent), and marking every aligned pair `provisional=True` with relative times only (`allow_nan=False` safe, zero UTC timestamps or device IDs).
   - Extends `snapshot(session, *, research=False, public=False, ref_source=None, ref_samples=None, include_lag_alignment=False, now_s=None, tau_bench_cal=None)` so legacy callers (`snapshot(session)` with `session.ref_source is None` and `include_lag_alignment=False`) emit byte-identical schema-v1 JSON with zero added overhead (preserving the 43,200-window soak test and all existing Trace tests), while opting in via `include_lag_alignment=True`, `ref_source=...`, `ref_samples=...`, or `Session(..., ref_source=...)` embeds the privacy-safe allowlisted `"lag_alignment_v3"` block.
3. **Strict exclusion of `Early` provisional readings from `short_window_pos.py`:**
   - Both `Session.pair()` (`"Early provisional window"`) and `lag_align_v3` / `comparison.align_trace_v3()` (`"early_provisional_excluded"`) strictly exclude any window with `early=True`, `masked=True`, `provisional=True`, or `window_seconds < 20` from calibration, Watch pairing stats, and v3 lag-aligned pairs. `profile_ui.PAUSED` remains `True`, mic stays OFF, and `Built by Blood` / MirrXor branding stays intact.

**Strict scope boundary:**
- **In scope:** `docs/mac-camera-preflight.md`, `mac_app/lag_align_v3.py`, `mac_app/comparison.py`, `mac_app/session.py`, `mac_app/portability.py`, `mac_app/Build.command`, `mac_app/test_portability.py`, and new `mac_app/test_lag_align_v3.py` (plus `mac_app/session_quality.py` only if needed; zero edits to `webapp/`, `bench/`, `watch_reference/`, `macpulse/`, `Camera.swift`, `CameraISPGuard.swift`, or private weights).

### Pre-locked verification gates (`L1`–`L6`)

| ID | Criterion | Verification method |
| --- | --- | --- |
| `L1` | **Pure-stdlib AST purity & exact `29b4a37` algorithmic parity:** `mac_app/lag_align_v3.py` imports pure Python stdlib only and matches `29b4a37` on core v3 cases: `guided_breathing` (`0` wrong accepted), `one_dip` rejection, `strap_rest` (`>= 90%` yield, `0` wrong, 5 s mean-grouped guard still rejecting bursts), `unknown_legacy` ramp rejection (`0 s` & `15 s` lag) vs declared `ble_chest_strap` / calibrated `P8` acceptance, narrowband `motion_9` / `motion_14` rejection (`<= 1.5%`), and strict input validation (`late_reading` order invariance, `resend` dedup, conflicting-BPM rejection, `> 8 s` internal hole rejection, `now_s < t_hi` early-call refusal, `NaN`/`±Inf` refusal with `0` non-finite outputs). | `mac_app/test_lag_align_v3.py` (forward & reverse) |
| `L2` | **Explicit `ref_source` mapping & 100% backward-compatible `comparison.py`:** `apple_watch_workout`, `ble_chest_strap`, and `unknown_legacy` map cleanly; omitted/legacy Watch CSV / Relay / Shortcut / BLE traces fail closed to `unknown_legacy`; unrecognized explicit `ref_source` raises `ValueError`; legacy `snapshot(session)` calls stay 100% backward-compatible; opted-in `snapshot(..., include_lag_alignment=True)` and `align_trace_v3(...)` produce strict `allow_nan=False`, privacy-safe relative-time JSON with `provisional=True`. | `mac_app/test_lag_align_v3.py` + `mac_app/test_comparison.py` + `mac_app/test_v4_interactions.py` |
| `L3` | **Strict `Early` / `masked` exclusion & MirrXor invariants:** `Early` (10–19 s) and `masked` provisional windows from `short_window_pos.py` are strictly excluded (`"early_provisional_excluded"` in `align_trace_v3`, `"Early provisional window"` in `Session.pair`) and never enter calibration/pairing pairs; manual `TYPED` entries are excluded from Hann reference series; `Built by Blood`, `Personalize` paused (`PAUSED == True`), and mic OFF invariants stay intact. | `mac_app/test_lag_align_v3.py` + `mac_app/test_short_window_pos.py` + `mac_app/test_pairing.py` |
| `L4` | **Portability, Swift & packaging gate:** `mac_app/lag_align_v3.py` and `mac_app/comparison.py` are scanned in `mac_app/portability.py` (`0` errors, `0` warnings); `mac_app.test_lag_align_v3` is wired into `mac_app/Build.command` (verified by `mac_app/test_portability.py`); `swiftc -typecheck -warnings-as-errors -target arm64-apple-macos15.0 mac_app/Camera.swift mac_app/CameraISPGuard.swift` exits `0`; `compileall` exits `0`. | `mac_app.portability --source .`, `swiftc`, `compileall`, `mac_app/test_portability.py` |
| `L5` | **Full offline sandboxed & unsandboxed verification:** All `25+` `mac_app` modules pass in BOTH forward and reverse order under `mac_app/offline.sb` (`0` failures, `0` errors), plus unsandboxed `mac_app.test_offline` + `mac_app.test_portability` passing (`0` skipped). | Serial single-threaded test runs recorded in post-verification addendum |
| `L6` | **Machine politeness, cache hygiene & Git attribution:** Strictly single-threaded (`OMP/OPENBLAS/MKL/VECLIB=1`), peak RSS `< 180 MB` for pure-stdlib v3 suite, ALL temp dirs/caches/venv strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` and removed on exit, and `qxlsz <qxlsz@users.noreply.github.com>` verified as both author and committer on every new commit pushed to `origin/qxlsz/sprint-mac-lag-align-v3`. | Process measurements, cleanup check & `git log` verification |

### Post-verification addendum (`qxlsz/sprint-mac-lag-align-v3`)

Executed strictly serially/single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, `OPENCV_FOR_THREADS_NUM=1`, `QT_THREAD_COUNT=1`, `QT_QPA_PLATFORM=offscreen`) with all caches, temp files, and the temporary Python 3.12 venv routed strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mac-lag-align-v3` (deleted cleanly on exit), zero physical camera access, zero external network access during sandboxed runs, zero `.dmg` builds, and zero edits outside `mac_app/` and `docs/mac-camera-preflight.md`:

- **Implementation summary:**
  - Ported the verified pure-stdlib lag-alignment v3 engine verbatim from `29b4a37` into `mac_app/lag_align_v3.py` (AST-verified pure Python stdlib only: `__future__`, `bisect`, `cmath`, `dataclasses`, `math`, `typing`; exact 30 Hz `estimate_camera_window` plus native 10 Hz `estimate_camera_window_10hz` for `mac_app`'s 200-sample `green_ac_10hz` traces; 3-segment consistency, local peak-to-background `>= 25.0`, 3-segment & 4-quarter envelope coherence/stationarity, lazy 20 s pre-window steadiness, 5 s mean-grouped chest-strap guard, strict input sanitization, and explicit `ref_source` mapping `apple_watch_workout` / `ble_chest_strap` / `unknown_legacy` with fail-closed defaults).
  - Wired `align_trace_v3(...)` and optional `lag_alignment_v3` snapshot embedding into `mac_app/comparison.py` (plus optional `Session(..., ref_source=None)` cleared on `reset()` in `mac_app/session.py`), keeping legacy `snapshot(session)` calls 100% backward-compatible with zero added overhead on the 43,200-window soak test, excluding manual `TYPED` entries from Hann reference series, strictly excluding `Early` (10–19 s) and `masked` / `provisional` windows from `short_window_pos.py` (`"early_provisional_excluded"` in `align_trace_v3` and `"Early provisional window"` in `Session.pair`), and emitting privacy-safe relative-time `allow_nan=False` JSON with `provisional=True`.
  - Registered `mac_app/lag_align_v3.py` and `mac_app/comparison.py` in `mac_app/portability.py` (`SOURCE_FILES_TO_SCAN`) and gated `mac_app.test_lag_align_v3` in `mac_app/Build.command` (verified by `mac_app/test_portability.py`).
- **Swift typecheck & static audit:**
  - `swiftc -typecheck -warnings-as-errors -target arm64-apple-macos15.0 mac_app/Camera.swift mac_app/CameraISPGuard.swift`: **exit `0`** (`0` warnings, `0` errors).
  - `python3.12 -m mac_app.portability --source .`: **`[PASS] source: . (0 errors, 0 warnings)`** (exit `0`).
  - `python3.12 -m compileall -q mac_app macpulse`: **exit `0`**.
- **Focused lag-alignment v3 suite (`mac_app.test_lag_align_v3`, pure Python 3.12 stdlib):**
  - **13/13 passed** forward (`0.643 s` / `0.73 s` wall, **31.7 MiB** peak RSS) and **13/13 passed** reverse (`0.584 s` / `0.68 s` wall, **32.1 MiB** peak RSS), `0` skipped, `0` failures, `0` errors — covering AST stdlib purity, `guided_breathing` (`0` wrong), `one_dip`, `unknown_legacy` ramp rejection (`0 s` & `15 s` lag) vs `ble_chest_strap` / calibrated `P8`, `strap_rest` (`>= 90%` yield, `0` wrong, 5 s mean-grouped burst rejection), narrowband `motion_9` & `motion_14` rejection, strict input validation (`> 8 s` hole, duplicate/conflicting BPM, early call `now_s < t_hi`, delivery order invariance, `NaN`/`±Inf`/bool refusal), explicit `ref_source` mapping, 100% backward-compatible `snapshot()`, 10 Hz `green_ac_10hz` & BPM-only fallback alignment, `TYPED` exclusion, strict `Early`/`masked` exclusion, and MirrXor / `Build.command` / portability preservation.
- **Full `mac_app` offline sandboxed suite (25 modules serially under `mac_app/offline.sb`):**
  - **Forward:** **266 run (260 passed, 6 skipped** — 3 nested `sandbox-exec` checks in `test_offline`/`test_portability` and 3 owner-local private-weight tests in `test_real_model_parity`, **0 failures, 0 errors)**, plus `macpulse.test_fixtures` **10 run (9 passed, 1 skipped, 0 failures, 0 errors)**.
  - **Reverse (reversed module & test-method order):** **266 run (260 passed, 6 skipped, 0 failures, 0 errors)** across all 25 `mac_app` modules, plus `macpulse.test_fixtures` **10 run (9 passed, 1 skipped, 0 failures, 0 errors)**.
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed** (`0` skipped, `0` failures, `0` errors, `21.15 s` wall), verifying `offline.sb` loopback-only rules and `Build.command` 12-step cutoff gating `mac_app.test_lag_align_v3` on step 2.
- **Integration decision:** **Go (`L1`–`L6` all passed).** Ready for review and owner-local real-session validation alongside `CameraISPGuard`, `PrimaryFaceLock`, and `ShortWindowPOSGuard`.

## Mac Apple Vision 76-point ROI & jaw-kinematics opt-in integration (`research-value-loop`)

> **Phase:** `PREREGISTRATION INTEGRATION LOCK (PRE-IMPLEMENTATION)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-mac-vision-integration` (based cleanly on `origin/qxlsz/sprint-mac-lag-align-v3` at `001fad4`)
> **Verified prototype basis:** `origin/qxlsz/sprint-mac-vision-roi` (`4dd2674`, `swiftc -typecheck -warnings-as-errors` clean on macOS 15 + default host SDK, `18/18` offline Swift tests, `12/12` Python C-ABI parity tests within `1e-6`, zero `API_UNAVAILABLE(macos)` symbols)

### Hypothesis and scope

Integrating the verified Apple Vision Revision 3 76-point landmark + `VNTrackObjectRequest` fast-tracker + jaw-kinematics + row-aligned non-skin background-strip prototype (`4dd2674`) into `mac_app/` behind an explicit opt-in environment flag (**`MIRRXOR_VISION_ROI=1`, OFF by default**) enables offline-verified Apple Vision ROI tracking, multi-face candidate handoff into `PrimaryFaceLock`, and privacy-safe jaw-aperture / background-strip telemetry for owner camera bench testing while preserving 100% of current default capture behavior and all 260 existing sandboxed + 19 unsandboxed tests:

1. **Exact files in scope (strictly under `mac_app/` and `docs/mac-camera-preflight.md`; zero edits to `webapp/`, `bench/`, `watch_reference/`, `macpulse/`, `Camera.swift`, or private weights):**
   - `docs/mac-camera-preflight.md` — this preregistration lock and post-verification addendum.
   - `mac_app/VisionFaceROI.swift` — Apple Vision Revision 3 76-point landmark geometry engine, `VisionFaceROIPipeline` (4 Hz keyframe / 30 Hz `.fast` `VNTrackObjectRequest`), `LiveAppleVisionProvider`, existing C-ABI parity entrypoints (`vision_roi_abi_version`, `vision_roi_evaluate_frame_json`, `vision_roi_run_sequence_json`), plus lazy, lock-protected live BGRA/reset C-ABI entrypoints (`vision_roi_process_bgra`, `vision_roi_reset`) that allocate zero Vision runtime state when unused.
   - `mac_app/vision_roi_bridge.py` — pure-stdlib Python reference engine, `SwiftVisionROIBridge` ctypes wrapper, explicit opt-in flag parser (`VISION_ROI_ENV_FLAG = "MIRRXOR_VISION_ROI"`, `is_vision_roi_enabled`, OFF by default), `LiveVisionROIProvider` (loads `Camera.dylib` / `VISION_ROI_DYLIB` only when opted in and fails closed cleanly if unavailable), fail-closed `PrimaryFaceLock` candidate adapter, and coordinate-free, `allow_nan=False`-safe `vision_roi_telemetry_payload` + `sample_background_strip_rgb` helpers.
   - `mac_app/capture.py` — minimal opt-in hook in `FaceLockGuard` and `capture.run`: when `MIRRXOR_VISION_ROI` is OFF (`0` / unset), executes the exact existing Haar + `PrimaryFaceLock` + `ShortWindowPOSGuard` + `RepeatGuard` path with zero behavior change and zero `vision_roi` metadata overhead; when `MIRRXOR_VISION_ROI=1` (or an explicit `vision_roi_provider` is injected), routes Vision multi-face candidates cleanly into `PrimaryFaceLock`, attaches coordinate-free `meta["vision_roi"]` jaw-aperture & background-strip metrics, resets the Vision pipeline on gap / `"cut"` / session teardown, and fails closed cleanly whenever Vision returns empty, malformed, or invalid landmarks.
   - `mac_app/portability.py`, `mac_app/Build.command`, `mac_app/Build-Public-DMG.command`, `mac_app/test_portability.py` — scan `mac_app/VisionFaceROI.swift` and `mac_app/vision_roi_bridge.py` in `SOURCE_FILES_TO_SCAN` (0 errors, 0 warnings), compile `mac_app/VisionFaceROI.swift` alongside `mac_app/Camera.swift` and `mac_app/CameraISPGuard.swift` into `@rpath/Camera.dylib` (`arm64-apple-macos15.0`), and gate `mac_app.test_vision_roi_integration` in `Build.command`.
   - `mac_app/test_vision_roi_integration.py` — comprehensive offline integration, C-ABI parity, default-OFF invariance, opt-in `PrimaryFaceLock` handoff, jaw-aperture & background-strip telemetry, fail-closed empty/invalid landmark handling, `Early` / calibration isolation, and packaging/build-gate verification suite (zero physical camera access).
2. **Default-OFF vs opt-in (`MIRRXOR_VISION_ROI=1`) behavior contract:**
   - **Default (`MIRRXOR_VISION_ROI=0` or unset):** Zero Vision objects instantiated, zero `vision_roi` metadata attached, 100% identical Haar + `PrimaryFaceLock` + `ShortWindowPOSGuard` + `RepeatGuard` capture path.
   - **Opt-in (`MIRRXOR_VISION_ROI=1`):**
     - Valid Vision keyframes (`valid == True`, 4 Hz cadence) pass sanitized multi-face candidates `(box, confidence, yaw, pitch)` directly into `PrimaryFaceLock.step(t, detections, is_detector_tick=True)` so Tier-1 distant background passersby are ignored while seated and overlapping/competing foreground intruders still trigger fail-closed `REACQUIRE_OR_RESET` + `"multiple_faces"` + `identity_epoch` bump.
     - Valid Vision tracked frames (`mode == "tracked"`, `valid == True`, 30 Hz cadence) advance `PrimaryFaceLock` smoothly between keyframes (`is_detector_tick=False`) while still attaching per-frame jaw-aperture & background-strip telemetry.
     - Empty, malformed, or invalid Vision landmarks (`valid == False`, missing/NaN landmarks, low IOD, excessive pose, invalid ROI, or provider error) **fail closed**: never allow acquisition/locking on invalid landmarks (`detections = ()`, except immediate multi-face overlap refusal when already locked), emit fail-closed `valid: False` telemetry with `jaw_kinematics: None` and `valid_count: 0`, and never emit `NaN`/`Inf` into IPC JSON.
     - Frame metadata `meta["vision_roi"]` carries scalar jaw kinematics (`jaw_aperture`, `mar`, `lip_strain`, `d_jaw`, `brow_height`, `interocular_distance_px`, `roll_deg`, `yaw_deg`, `pitch_deg`) and background-strip metrics (`valid_count`, `left_valid`, `right_valid`, `left_area_px`, `right_area_px`, `left_mean_rgb`, `right_mean_rgb`) with zero raw landmark/box coordinates persisted, never mutating calibration (`PersonalCalibration`), `Session`, or leaking `Early · provisional` readings.

### Pre-locked verification gates (`V1`–`V6`)

| ID | Criterion | Verification method |
| --- | --- | --- |
| `V1` | **Swift typecheck & C-ABI parity:** `swiftc -typecheck -warnings-as-errors` exits `0` across ALL `mac_app/*.swift` files (`Camera.swift`, `CameraISPGuard.swift`, `VisionFaceROI.swift`) for both `-target arm64-apple-macos15.0` and default host SDK using `-module-cache-path` strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`; compiled `Camera.dylib` matches `vision_roi_bridge.py` within `1e-6` on single-frame & multi-frame C-ABI parity and preserves `arm64`, `@rpath/Camera.dylib`, `min_macos 15.0`, and Apple system dylibs only. | `swiftc -typecheck -warnings-as-errors`, `mac_app/test_vision_roi_integration.py`, `mac_app/test_portability.py` |
| `V2` | **Default-OFF invariance (`MIRRXOR_VISION_ROI=0`):** Unset / `0` / empty / false values keep Vision completely inactive in `capture.run` (zero Vision calls, zero `vision_roi` metadata, identical Haar + `PrimaryFaceLock` path) and preserve all 260 existing sandboxed + 19 unsandboxed tests with zero regressions. | `mac_app/test_vision_roi_integration.py` + full `mac_app` suite |
| `V3` | **Opt-in `MIRRXOR_VISION_ROI=1` `PrimaryFaceLock` handoff & telemetry:** Valid Vision multi-face streams feed `PrimaryFaceLock` cleanly (ignoring Tier-1 background passersby, failing closed with `multiple_faces` + `identity_epoch` bump on overlapping/competing foreground intruders), attach coordinate-free `allow_nan=False` jaw-aperture & background-strip RGB telemetry to `meta["vision_roi"]`, and reset Vision pipeline state on gaps / `"cut"` / teardown. | `mac_app/test_vision_roi_integration.py` |
| `V4` | **Fail-closed empty/invalid landmarks & calibration / `Early` isolation:** Empty landmarks, `NaN`/non-finite coordinates, low IOD, excessive pose, malformed JSON, and provider exceptions fail closed without acquiring/locking or leaking non-finite telemetry; `Early · provisional` POS readings remain strictly excluded from `Session.pair()` and `PersonalCalibration.observe()`, and `profile_ui.PAUSED` stays `True`. | `mac_app/test_vision_roi_integration.py` |
| `V5` | **Portability & build gates:** `python3 -m mac_app.portability --source .` passes with `0` errors and `0` warnings; `mac_app/Build.command` & `mac_app/Build-Public-DMG.command` compile `Camera.swift`, `CameraISPGuard.swift`, and `VisionFaceROI.swift`; `Build.command` gates `mac_app.test_vision_roi_integration`; `compileall` exits `0`; `vision_roi_bridge.py` imports pure Python stdlib only. | `mac_app.portability --source .`, `compileall`, `mac_app/test_portability.py`, AST purity test |
| `V6` | **Serial offline verification, external cache hygiene & Git attribution:** Run serially (`OMP/OPENBLAS/MKL/VECLIB=1`), all caches/temp dirs/venv strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` (deleted on exit), recording exact test counts, wall time, and peak RSS (`/usr/bin/time -l`) for: `test_vision_roi_integration` (forward & reverse), ALL `26+` sandboxed `mac_app` modules under `mac_app/offline.sb` (forward & reverse), and unsandboxed `test_offline` + `test_portability`; verify `qxlsz <qxlsz@users.noreply.github.com>` as both Git author and committer before pushing to `origin/qxlsz/sprint-mac-vision-integration`. | Direct verification run recorded in post-verification addendum below |

### Post-verification addendum (`qxlsz/sprint-mac-vision-integration`)

Executed strictly serially/single-threaded (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, `OPENCV_FOR_THREADS_NUM=1`, `QT_THREAD_COUNT=1`, `QT_QPA_PLATFORM=offscreen`) with all caches, Swift module caches, and the isolated temporary Python 3.12 venv strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mac-vision-integration` (deleted cleanly on exit), zero physical camera access, zero external network access during sandboxed runs, zero `.dmg` builds, and zero edits outside `mac_app/` and `docs/mac-camera-preflight.md`:

- **Implementation summary:**
  - Ported `VisionFaceROI.swift` (`4dd2674`) into `mac_app/VisionFaceROI.swift`, adding lazy, lock-protected `@_cdecl("vision_roi_process_bgra")` and `@_cdecl("vision_roi_reset")` entrypoints (allocating zero Vision runtime objects when `MIRRXOR_VISION_ROI` is OFF, zero `API_UNAVAILABLE(macos)` symbols, zero camera/audio APIs).
  - Ported `vision_roi_bridge.py` (`4dd2674`) into `mac_app/vision_roi_bridge.py` (AST-verified pure Python stdlib only: `__future__`, `ctypes`, `functools`, `json`, `math`, `os`, `pathlib`, `typing`), adding explicit opt-in flag parsing (`MIRRXOR_VISION_ROI`, OFF by default), `LiveVisionROIProvider` (fail-closed when dylib is absent/unavailable), hardened `to_primary_face_lock_detections`, and coordinate-free, `allow_nan=False`-safe `vision_roi_telemetry_payload`.
  - Wired minimal opt-in hooks into `mac_app/capture.py` (`FaceLockGuard` + `capture.run`): default `MIRRXOR_VISION_ROI=0` executes the exact existing Haar + `PrimaryFaceLock` + `ShortWindowPOSGuard` + `RepeatGuard` path with zero Vision calls and zero `vision_roi` metadata; opt-in `MIRRXOR_VISION_ROI=1` feeds Vision 76-pt multi-face candidates into `PrimaryFaceLock` (4 Hz keyframes / 30 Hz `.fast` tracked frames), attaches coordinate-free jaw-aperture & sampled background-strip RGB metrics to `meta["vision_roi"]`, resets Vision state on gap / `"cut"` / teardown, and fails closed on empty/invalid/NaN landmarks or provider errors without mutating calibration or leaking `Early · provisional` readings.
  - Registered `mac_app/VisionFaceROI.swift` and `mac_app/vision_roi_bridge.py` in `mac_app/portability.py` (`SOURCE_FILES_TO_SCAN`), wired `mac_app/VisionFaceROI.swift` into the `swiftc` `Camera.dylib` build lines of `mac_app/Build.command` and `mac_app/Build-Public-DMG.command`, and gated `mac_app.test_vision_roi_integration` in `mac_app/Build.command` (verified by `mac_app/test_portability.py`).
- **Swift typecheck & static audit:**
  - `swiftc -j 1 -num-threads 1 -typecheck -warnings-as-errors -target arm64-apple-macos15.0` across `Camera.swift`, `CameraISPGuard.swift`, `VisionFaceROI.swift`: **exit `0`** (`0` warnings, `0` errors; `1.01 s` warm / `43.31 s` cold, `173.6 MiB` warm RSS).
  - `swiftc -j 1 -num-threads 1 -typecheck -warnings-as-errors` (default host SDK) across all 3 Swift files: **exit `0`** (`0` warnings, `0` errors; `0.97 s` real, `173.6 MiB` RSS).
  - `python3.12 -m mac_app.portability --source .`: **`[PASS] source: . (0 errors, 0 warnings)`** (exit `0`).
  - `python3.12 -m compileall -q mac_app macpulse`: **exit `0`**.
- **Focused Vision ROI integration suite (`mac_app.test_vision_roi_integration`, under `mac_app/offline.sb`):**
  - **Forward:** **16/16 passed** (`0` skipped, `0` failures, `0` errors; `8.91 s` real, `290.6 MiB` max RSS).
  - **Reverse (reversed test-method order):** **16/16 passed** (`0` skipped, `0` failures, `0` errors; `9.95 s` real, `289.1 MiB` max RSS).
- **Full `mac_app` offline sandboxed suite (26 modules serially under `mac_app/offline.sb`):**
  - **Forward:** **282 run (276 passed, 6 skipped** — 3 nested `sandbox-exec` checks in `test_offline`/`test_portability` and 3 owner-local private-weight tests in `test_real_model_parity`, **0 failures, 0 errors; `91.83 s` wall, `449.9 MiB` peak single-process RSS)**.
  - **Reverse (reversed module & test-method order):** **282 run (276 passed, 6 skipped, 0 failures, 0 errors; `91.99 s` wall, `439.2 MiB` peak single-process RSS)**.
  - `macpulse.test_fixtures` (under `mac_app/offline.sb`): **10 run (9 passed, 1 skipped, 0 failures, 0 errors; `1.59 s` wall, `98.6 MiB` max RSS)**.
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed** (`0` skipped, `0` failures, `0` errors; `33.88 s` wall, `290.0 MiB` max RSS / `29.7 MiB` peak footprint), verifying `offline.sb` loopback-only isolation, `Build.command` 12-step cutoff gating `mac_app.test_vision_roi_integration`, and compiled `Camera.dylib` (`Camera.swift` + `CameraISPGuard.swift` + `VisionFaceROI.swift`) Mach-O metadata (`arm64`, `@rpath/Camera.dylib`, `min_macos 15.0`, Apple system frameworks only).
- **Integration decision:** **Go (`V1`–`V6` all passed).** Ready for owner camera bench testing under `MIRRXOR_VISION_ROI=1` while keeping default production capture (`MIRRXOR_VISION_ROI=0`) 100% preserved.

---

## v0.4.2 Hardening Lock (`qxlsz/sprint-mac-v042-hardened`)

Preregistered BEFORE editing any production `mac_app/` Swift or Python file, atop `origin/qxlsz/sprint-mac-vision-integration` (`03e395d`) cleanly merged with `origin/main` (`ff7b5dc`, preserving Pentagram Mirror MX `mac_app/assets/MirrXor-icon.svg`, `mac_app/icon.py`, and `mac_app/test_icon.py`), with Claude Opus 5.6's adversarial audit suite `mac_app/test_v042_audit.py` imported byte-identically from `origin/qxlsz/sprint-mac-v042-audit` (`02d06e3`, SHA-256 `5dfad707680f16ae8ba681234d1570bb41e9208c278f5380501f6ade23205941`).

### Scope & Non-Goals
- **Strict scope:** Only touch `mac_app/` and `docs/mac-camera-preflight.md`. Keep `mac_app/test_v042_audit.py` byte-identical to `02d06e3` (zero weakened assertions).
- **Non-goals / held items:** Do NOT bump version from `0.4.1` to `0.4.2` (`P3`) or build a `.dmg` until cross-model re-audit completes. Keep `Personalize` paused (`PAUSED = True`), microphone input OFF, and `MIRRXOR_VISION_ROI` OFF by default.

### Locked Fixes — All 7 High Release Blockers (`MAC_V042_AUDIT_GATE=1`)
1. **S1 — USB webcam discrete frame rates (`mac_app/CameraISPGuard.swift`, `mac_app/test_camera_bridge.swift`, `mac_app/test_camera_isp_guard.py`):**
   - Add `func listedFrameDuration(closestTo duration: CMTime) -> CMTime` to `CameraISPDeviceControlling`.
   - On `AVFoundationDeviceAdapter`, clamp `duration` into each `videoSupportedFrameRateRanges` `[minFrameDuration, maxFrameDuration]` interval and return the nearest listed `CMTime`.
   - In `applyCFRLock`, set `targetDuration = device.listedFrameDuration(closestTo: cmTimeForFPS(selectedFPS))` so USB webcams listing discrete rates such as `30.000030 fps` (`333333/10_000_000`, e.g. Logitech C920) never trigger an uncaught `NSInvalidArgumentException`.
   - Upgrade `mac_app/test_camera_bridge.swift` stand-in `FrameRateRange` to carry real `minFrameDuration`/`maxFrameDuration` and validate written frame durations against listed ranges; add a C920 `333333/10_000_000` test in `mac_app/test_camera_isp_guard.py`.
2. **F1 — Lone user leaning sideways falsely triggers `"multiple_faces"` (`mac_app/capture.py`):**
   - Track `_last_detect_count` in `FaceLockGuard` on each detector tick.
   - When `PrimaryFaceLock` enters `REACQUIRE_OR_RESET` with a multi-face reset reason (e.g. `unmatched_foreground_replacement`), emit `"multiple_faces"` ONLY when `_last_detect_count > 1`; otherwise emit `"motion"` so a lone user leaning sideways only restarts the window and never stops capture or blames other people.
3. **F2 — Two people present at startup missed (`mac_app/capture.py`, `mac_app/face_lock.py`):**
   - Add helper `is_multi_face_acquisition_reason(reason)` covering `acq_overlapping_faces`, `acq_insufficient_clearance`, and `acq_competing_foreground_face` (including `acq_aborted:*`).
   - When `_last_detect_count > 1` and `lock_state == UNLOCKED` with a multi-face acquisition refusal, emit `"multiple_faces"` immediately instead of `"face"`.
4. **F3 — Bystander measured after locked user looks away (`mac_app/capture.py`):**
   - Track `_seen_second_face` in `FaceLockGuard` (set when `len(detections) > 1` on any detector tick; cleared on `reset()`).
   - Once `_seen_second_face` is True and `lock.identity_epoch > 0`, losing the primary lock while any face remains in view (`_last_detect_count > 0`) emits `"multiple_faces"` and halts capture rather than acquiring and measuring the bystander.
5. **L1 & L2 — Coverage totals erased on every epoch bump (`mac_app/session_quality.py`, `mac_app/test_face_lock.py`, `mac_app/test_short_window_pos.py`):**
   - Change `SessionQualityTracker.record_identity_epoch_reset(t)` to clear ONLY active-reading freshness/provisional cursors (`_fresh_age = None`, `_stale_counted_for_reading = False`, `_active_is_early_provisional = False`, `_active_is_masked = False`) instead of calling `self.reset()`.
   - Cumulative session durations, event counts, and missed-detection totals persist across lock acquisitions, resets, and multi-face stops so Session card parts and exported trace JSON `capture` totals add up to the session timer.
   - Update the 3 existing tests (`test_face_lock.py`, `test_short_window_pos.py`) that demanded erasure on epoch reset to verify preservation of cumulative totals while active reading freshness/aged display clears.
6. **W1 — Smoothed noise false early reading (`mac_app/short_window_pos.py`, `mac_app/test_short_window_pos.py`):**
   - Raise `STRICT_SHARE` for short windows (`< 20 s`) from `0.35` to `0.50`: `{20: 0.35, 16: 0.50, 12: 0.50, 10: 0.50}`.
   - Update `test_short_window_pos.py` locked constant assertion accordingly.

### Locked Safe Medium & Low Hardening Fixes
- **S2 (`mac_app/CameraISPGuard.swift`, `mac_app/test_camera_isp_guard.py`):** In `restoreOnTeardown()`, restore `systemEffects.isCenterStageEnabled = saved.enabled` BEFORE switching `systemEffects.centerStageControlMode = .user` so the user's Center Stage switch is preserved without illegal writes; verify in `test_camera_isp_guard.py`.
- **S5 (`mac_app/CameraISPGuard.swift`):** In `evaluateStatus(device:avLockOverride:)`, re-verify live device frame-duration validity (`activeVideoMinFrameDuration.isValid && activeVideoMaxFrameDuration.isValid`, or locked input duration when active) so `cfr.is_locked` flips to `false` if macOS drops the frame-rate lock.
- **S8 (`mac_app/isp_guard_bridge.py`):** Guard `severity` and `device_class` with `isinstance(..., str)` before set membership checks (preventing `TypeError` on unhashable JSON values) and reject `bool`/non-finite `applied_fps` while keeping pure stdlib imports unchanged.
- **F7 (`mac_app/face_lock.py`):** Clear `_last_t = None` and `_reset_start_t = None` in `PrimaryFaceLock.reset()` so reset forgets the previous monotonic clock.
- **F9 (`mac_app/capture.py`, `mac_app/camera_status.py`, `mac_app/session_quality.py`):** Emit `"move_to_center"` (instead of `"face"`) when `PrimaryFaceLock` declines acquisition strictly due to `acq_near_frame_edge` / `acq_aborted:acq_near_frame_edge`, surfacing `"Move to the center of the frame."` in UI guidance.
- **L4 (`mac_app/session.py`):** In `Session.append()`, infer `early = True` and `provisional = True` whenever `window_seconds < 20` or `(end - start) < 19.95`, even if flags were stripped.
- **L6 (`mac_app/session.py`, `mac_app/app.py`, `mac_app/comparison.py`):** Record `identity_epoch` on `Window` rows whenever `Dashboard._apply_face_lock` tracks an active face-lock epoch, and export `"identity_epoch"` on trace window rows when set (never in `SessionQualityTracker` summaries) so person changes are auditable in exported traces.
- **L7 (`mac_app/app.py`):** Pause an active `self.profile` if `identity_epoch` advances after a previously established lock (`prev_epoch > 0`), adding defense-in-depth alongside `profile_ui.PAUSED = True`.
- **L9 (`mac_app/app.py`, `mac_app/session.py`, `mac_app/comparison.py`):** Attach allowlisted, device-ID-free `active_distorting_effects` tokens (strictly filtered to `{"studio_light", "portrait_effect", "background_replacement", "reaction_in_progress", "center_stage"}`) to trace window rows when active during capture (zero device name/ID leakage, preserving `L8`).
- **F4, L5, P9 (`mac_app/README.md`, `mac_app/README-First-Run.txt`):** Update documentation for multi-face privacy stops vs distant background passersby (`F4`), Schema 1 `early`/`masked`/`provisional`/`window_seconds` and relative `start_s` fields (`L5`), and the 10 s early provisional estimate (`P9`), while keeping version `0.4.1`.
- **Deferred items:** `P3` (version bump held at `0.4.1` per sprint scope), `P7` (consented human check pending owner sessions), `S6` (`isp_guard_evaluate_synthetic_json` retained for offline Swift↔Python contract test coverage), and `F5`/`W8`/`W14` (deferred pending dedicated coast/masked-BPM follow-up).

### Required Verification Gates (Phase 2)
1. `MAC_V042_AUDIT_GATE=1` on UNMODIFIED `mac_app/test_v042_audit.py` (byte-identical to `02d06e3`): **50/50 pass**.
2. `swiftc -j 1 -num-threads 1 -typecheck -warnings-as-errors` on all 3 Swift files (`Camera.swift`, `CameraISPGuard.swift`, `VisionFaceROI.swift`) for both `arm64-apple-macos15.0` and host SDK: **exit 0, 0 warnings**.
3. `mac_app.portability --source .`: **0 errors, 0 warnings**; `mac_app.test_icon`: **pass**.
4. Full `mac_app` sandboxed suite under `mac_app/offline.sb` (forward & reverse) + unsandboxed `mac_app.test_offline` + `mac_app.test_portability`: **0 failures, 0 errors**.

### Phase 2 Verification Record (`qxlsz/sprint-mac-v042-hardened`)
All checks were executed serially with single-threaded caps (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, `OPENCV_FOR_THREADS_NUM=1`, `QT_THREAD_COUNT=1`, `QT_QPA_PLATFORM=offscreen`), external caches strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mac-v042-hardened` (deleted on exit), zero physical camera access, zero `.dmg` builds, version held at `0.4.1`, `Personalize` paused, mic OFF, and `MIRRXOR_VISION_ROI` OFF by default:

- **Adversarial audit gate (`MAC_V042_AUDIT_GATE=1 python -m unittest mac_app.test_v042_audit`):**
  - **50/50 passed (`OK (skipped=2)`** — `test_f1_the_app_stops_and_blames_other_people` skipped because F1 no longer reports `multiple_faces`, `test_p10_reviewed_files_are_unchanged` skipped under `GATE=1`; **0 failures, 0 errors; `45.99 s` wall, `227.4 MiB` max RSS / `224.9 MiB` peak footprint**).
  - Byte-identity check (`cmp` vs `02d06e3:mac_app/test_v042_audit.py`): **exact match** (SHA-256 `5dfad707680f16ae8ba681234d1570bb41e9208c278f5380501f6ade23205941`).
  - **Closed all 7 High blockers (`23/23` H rows `safe`):** `S1` (`0/6` USB cameras crash), `F1`/`F1R` (`0.0%` false `multiple_faces` across `0.3`/`0.5`/`0.8` lean widths), `F2` (startup two-face stops immediately), `F3` (bystander never measured on user turn-away), `L1`/`L2` (Session card `33.0/33.0 s` and exported JSON `33.0/33.0 s` + `27.0/27.0 s` after multi-face stop), `W1` (`0/100` smoothed noise, `0/100` white, `0/135` photo false early accepts).
  - **Also closed 12 Medium/Low rows (`safe`):** `S2`, `S5`, `S8`, `F4`, `F7`, `F9`, `L4`, `L5`, `L6`, `L7`, `L9`, `P9`. Deferred non-H items remain documented (`P3` held at `0.4.1`, `P7`, `S6`, `F5`, `W8`, `W14`).
- **Swift typecheck & static checks:**
  - `swiftc -j 1 -num-threads 1 -typecheck -warnings-as-errors -target arm64-apple-macos15.0` across `Camera.swift`, `CameraISPGuard.swift`, `VisionFaceROI.swift`: **exit `0`** (`0` warnings, `0` errors; `0.96 s` warm / `30.41 s` cold, `173.5 MiB` warm / `1542.7 MiB` cold RSS).
  - `swiftc -j 1 -num-threads 1 -typecheck -warnings-as-errors` (host SDK) across all 3 Swift files: **exit `0`** (`0` warnings, `0` errors; `0.96 s` warm, `173.7 MiB` warm RSS).
  - `python -m mac_app.portability --source .`: **`[PASS] source: . (0 errors, 0 warnings)`**.
  - `python -m unittest mac_app.test_icon`: **3/3 passed**.
  - `python -m compileall -q mac_app macpulse`: **exit `0`**.
- **Full `mac_app` offline sandboxed suite (27 modules serially under `mac_app/offline.sb`):**
  - **Forward:** **286 run (280 passed, 6 skipped, 0 failures, 0 errors; `75.80 s` wall, `442.7 MiB` peak single-process RSS)**. (Note: `@dataclass(slots=True)` on `Window` kept 12-hour dense heap comfortably below the `16.0 MiB` soak limit.)
  - **Reverse (reversed module & test-method order):** **286 run (280 passed, 6 skipped, 0 failures, 0 errors; `78.16 s` wall, `439.9 MiB` peak single-process RSS)**.
  - `macpulse.test_fixtures` (sandboxed): **10/10 passed (`1.23 s` wall, `104.0 MiB` peak RSS)**.
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed (`0` skipped, `0` failures, `0` errors; `25.88 s` wall, `286.8 MiB` peak RSS)**.
- **Decision:** **Ready for cross-model re-audit** before bumping version to `0.4.2` or building any DMG.

## macpulse MLX temporal_conv1d Lock

29 December 2026, `qxlsz/sprint-macpulse-mlx-conv1d` (based on `origin/main` `462a672`,
porting the verified Apple Silicon NAX-TF32-safe float32 runner from
`origin/qxlsz/sprint-mlx-conv1d-parity` `028db10`).

### Preregistered Scope & Invariants (Locked Prior to Code Edits)

- **Opt-in scope only:** Add `macpulse/mlx_conv1d.py` and `macpulse/test_mlx_conv1d.py`
  only (leaving `macpulse/decoder.py`, `macpulse/weights.py`, `macpulse/features.py`,
  `webapp/`, `bench/`, `PulseDecoder` v0.4, and default `mac_app` runtime behavior
  completely untouched; `mac_app/portability.py` and `mac_app/Build.command` remain
  untouched unless required to keep `mac_app.portability --source .` at `0` errors / `0`
  warnings).
- **Hardware hazard mitigated:** On Apple M5 Max (`applegpu_g17s`) with `mlx 0.33.0`,
  raw `mx.conv1d(..., stream=mx.gpu)` silently dispatches non-8-aligned `temporal_conv1d`
  layers to Metal implicit-GEMM Neural Accelerator (NAX) kernels that truncate float32
  operands to ~10-bit TF32 (`2.72e-4` error on synthetic `temporal_conv1d`, `2.41e-2` on
  clean-room `mirrxor-browser-v1`). `macpulse/mlx_conv1d.py` executes dilated 1D
  convolutions via exact IEEE-754 float32 Metal elementwise multiply-reduce
  (`mx.sum(hp_tap * w_tap, axis=-1)` in `mx.float32`), eliminating NAX TF32 truncation
  while keeping sub-2 ms Apple Silicon inference.

### Locked API (`macpulse/mlx_conv1d.py`)

Matches `webapp/public/model_runtime.mjs` `mirrxor-browser-weights-v1` (`manifest.json` +
`weights.bin`) schema so `mac_app` can opt into upcoming `mirrxor-browser-v2` weights
natively on Apple Silicon with exact browser parity:

- **Schema constants & runtime probe:** `FORMAT_ID = "mirrxor-browser-weights-v1"`,
  `ARCH_ID = "temporal_conv1d"`, `WINDOW_SAMPLES = 600`, `NUM_ROIS = 3`,
  `NUM_RGB_CHANNELS = 3`, `INPUT_CHANNELS = 9`, `FFT_SIZE = 1800`, `BPM_MIN = 42`,
  `BPM_MAX = 180`, `MAX_BUNDLE_BYTES = 16 * 1024 * 1024`, `LAYER_SPECS`,
  `EXPECTED_TENSOR_SHAPES`, `EXPECTED_TOTAL_PARAMS = 1832`,
  `EXPECTED_WEIGHTS_BYTES = 7328`, `MLX_AVAILABLE`, `MLX_VERSION`, `NUMPY_AVAILABLE`,
  and `get_runtime_metadata()`.
- **Validated bundle loader & serializer:** `WeightBundle`,
  `parse_weight_bundle(manifest, binary_bytes=None, *, strict_architecture_shapes=False)`,
  `load_weight_bundle(manifest_path, *, strict_architecture_shapes=False)`,
  `serialize_weight_bundle(...)`, and `build_synthetic_weight_bundle(...)`. Enforces
  16 MiB size cap, `weights_sha256` verification, strict `float32`-only dtype lock
  (rejecting `float16`, `bfloat16`, `float64`, `int8`), aligned/in-bounds slices,
  finite non-overflow non-subnormal non-all-zero weights, layer channel/bias consistency,
  and required `freq_head` (with `strict_architecture_shapes=True` additionally pinning
  the canonical v1 7-layer 1,832-param tensor table).
- **Float32-locked runners & transparent fallback:**
  - `MLXTemporalConv1DRunner(bundle, *, device="auto", dtype="float32")`: NAX-TF32-safe
    `mx.float32` Metal execution (`conv1d` with optional bias/stride/padding/dilation,
    `gelu`, `relu`, `silu`, `tanh`, `freq_head` waveform mode), automatic fail-closed
    `mx.gpu -> mx.cpu` fallback on Metal errors or non-finite output, `forward_waveform`,
    `estimate(..., dtype="float32")`, `info()`, `clear_cache()`, and
    `forward_raw_mx_conv1d_diagnostic`.
  - `PurePythonConv1DRunner(bundle, *, dtype="float32")`: zero-dependency pure-Python
    float32 (`array("f")`, 1800-pt mixed-radix FFT, exact AWB step guard) runner for
    stock Python 3.9.6 and environments without `mlx` or `numpy`.
  - `create_runner(bundle, *, backend="auto", dtype="float32")`: selects MLX when
    installed and falls back gracefully to `PurePythonConv1DRunner` when `mlx` is absent.
- **Fail-closed input/output guardrails:** Enforces exact `(600, 3, 3)` shape
  (`invalid_shape`), non-bool numeric types (`invalid_input_type`), finite values
  (`non_finite_input` on `NaN`/`±Inf`), explicit `0..255` RGB bounds
  (`out_of_bounds_input`), float32 subnormal rejection (`subnormal_input` for
  `0 < |v| < 2^-126`), all-zero input rejection (`all_zero_input`), exact AWB step guard
  (`awb_step`), and strict float32 dtype locks rejecting `float16`/`bfloat16` at
  manifest, constructor, and `estimate()` boundaries.

### Locked Verification Gates (Pass/Fail Criteria)

1. **Stock Python 3.9.6 zero-dependency fallback:** `/usr/bin/python3 -m unittest macpulse.test_mlx_conv1d`
   passes with `0` failures and `0` errors (`mlx_available=False`,
   `backend="pure_python_float32"`), `<= 1e-5` waveform parity vs Node
   `webapp/public/model_runtime.mjs`, and `30/30` fail-closed attacks with `0.0` canary
   drift.
2. **Apple Silicon `mlx 0.33.0` NAX-TF32-safe parity & guardrails:**
   `macpulse.test_mlx_conv1d` passes both unsandboxed and under `mac_app/offline.sb` with
   `0` failures and `0` errors, achieving `<= 1e-5` max abs diff across MLX Metal GPU vs
   MLX CPU vs pure-Python vs Node `webapp/public/model_runtime.mjs` (`120/120` identical
   accept/reject decisions on the deterministic corpus), `30/30` fail-closed attacks with
   `0.0` canary drift, `0.0` repeated-window drift, and verified Metal-to-CPU fallback.
3. **Zero regression & portability:** `mac_app.portability --source .` reports `0` errors
   and `0` warnings; `macpulse.test_fixtures` passes unchanged; all sandboxed `mac_app`
   tests under `mac_app/offline.sb` plus unsandboxed `mac_app.test_offline` and
   `mac_app.test_portability` pass with `0` failures and `0` errors; `compileall -q macpulse mac_app calibration`
   exits `0`.
4. **Hygiene & attribution:** `$TMPDIR` (`/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/macpulse-mlx-conv1d`)
   and any temporary artifacts deleted on exit; both Git author and committer verified as
   `qxlsz <qxlsz@users.noreply.github.com>` on every commit.

- **Status:** Phase 1 preregistration locked at `52305bc` before implementing
  `macpulse/mlx_conv1d.py` and `macpulse/test_mlx_conv1d.py`.

### Phase 2 Verification Results

Executed serially and single-threaded (`OMP/OPENBLAS/MKL/VECLIB=1`), strictly offline
with external caches only (deleted after verification) and zero changes to `PulseDecoder`
v0.4, `mac_app/portability.py`, `mac_app/Build.command`, `webapp/`, or `bench/`:

| Check | Result | Timing & Peak RSS |
| --- | --- | --- |
| Stock `/usr/bin/python3` 3.9.6 (`macpulse.test_mlx_conv1d`, no `mlx`/`numpy`, unsandboxed) | **17 run** (`15` passed, `2` MLX-only skipped, `0` failures) | `8.41 s` wall, `79.6 MiB` RSS |
| Stock `/usr/bin/python3` 3.9.6 (`macpulse.test_mlx_conv1d`, under `mac_app/offline.sb`) | **17 run** (`15` passed, `2` MLX-only skipped, `0` failures) | `8.85 s` wall, `78.9 MiB` RSS |
| Apple Silicon `mlx 0.33.0` (`macpulse.test_mlx_conv1d`, unsandboxed) | **17/17 passed** (`0` skipped) | `5.22 s` wall, `168.3 MiB` RSS |
| Apple Silicon `mlx 0.33.0` (`macpulse.test_mlx_conv1d`, under `mac_app/offline.sb`) | **17/17 passed** (`0` skipped) | `4.81 s` wall, `164.7 MiB` RSS |
| 120-window 3-way parity (`mlx 0.33.0` GPU/CPU vs pure-Python vs Node `v26.13.0` `model_runtime.mjs`) | **`120/120` decisions** (`42` acc / `78` rej); max diff **`7.357e-8`** (`GPU vs Py: 2.887e-8`, `GPU vs Node: 7.357e-8`, `Py vs Node: 6.240e-8`, `GPU vs CPU: 4.284e-8`; raw `mx.conv1d` diagnostic: `2.724e-4`); `2.078 ms` p50 / `3.048 ms` p95; clean-room `v1` 40-pulse check **`40/40`** at **`1.729e-6`** (vs `8.855e-3` raw) | `13.02 s` wall, `166.6 MiB` RSS |
| 30-case fail-closed adversarial suite (bounds, NaN/±Inf, subnormals, all-zero, corrupt bundles, `float16`/`bfloat16` locks) | **`30/30` passed**, **`0.0` canary drift** | included above |
| `macpulse.test_fixtures` (under `mac_app/offline.sb`, `mlx 0.33.0`) | **10/10 passed** (unchanged) | `2.03 s` wall, `106.7 MiB` RSS |
| `mac_app.portability --source .` + `compileall -q macpulse mac_app calibration` | **`[PASS] source: . (0 errors, 0 warnings)`**; compileall exit `0` | `< 1 s` |
| Sandboxed `mac_app` + `macpulse` + `calibration` suite (21 non-soak modules, `mac_app/offline.sb`) | **247 run** (`246` passed, `1` skipped — nested `sandbox-exec`, `0` failures) | `48.38 s` wall, `784.2 MiB` RSS |
| Standalone sandboxed `mac_app.test_soak` (`-D PRIVATE="$(pwd -P)/.private/macpulse" -f mac_app/offline.sb`) | **6/6 passed** (`0` skipped) | `14.48 s` wall, `335.8 MiB` RSS |
| Unsandboxed `mac_app.test_offline` + `mac_app.test_portability` | **19/19 passed** (`0` skipped) | `11.72 s` wall, `191.4 MiB` RSS |

- **Verdict:** **PASS** — all preregistered gates cleared with zero regressions to
  `PulseDecoder` v0.4 or default `mac_app` runtime. Opt-in `macpulse/mlx_conv1d.py` is
  ready for upcoming `mirrxor-browser-v2` weights on Apple Silicon with exact browser
  parity and zero-dependency pure-Python fallback.

## macpulse Respiration & Sway-Lighting Veto Lock

29 December 2026, `qxlsz/sprint-macpulse-respiration` (based on `origin/main` `462a672`).
Preregistration lock committed **before** writing `macpulse/respiration.py` or
`macpulse/test_respiration.py`, porting the verified pure-stdlib facial rPPG breathing-rate
(`rRR`, 6–30 BrPM) estimator and background/multi-ROI sway-lighting strict vetoes from
`origin/qxlsz/sprint-breath-bg-veto` and `origin/qxlsz/sprint-breath-bg-veto-js`
(`a7d6cc2:experiments/ppg_respiration/breath_veto.mjs`) as a standalone, opt-in helper
module with **zero** changes to `PulseDecoder` v0.4, `macpulse/features.py`, `webapp/`,
`bench/`, or default `mac_app` capture/UI (`mic` OFF, `Personalize` paused).

### Locked pure-stdlib API (`macpulse/respiration.py`)

- **Runtime boundary:** Pure Python standard library only (`dataclasses`, `math`,
  `statistics`, `typing` — zero `numpy`, `mlx`, `cv2`, `PySide6`, or third-party deps).
  Runs cleanly on stock macOS Python 3.9.6 and inside `mac_app/offline.sb`.
- **Non-diagnostic research-only labeling:**
  - `RESEARCH_ONLY_LABEL = "non_diagnostic_research_only"`
  - `RESEARCH_ONLY_NOTICE = "Research-only optical respiration estimate (6-30 BrPM); not a medical or diagnostic measurement."`
  - `FACIAL_ROI_NAMES = ("forehead", "left_cheek", "right_cheek")`
- **Frozen configuration & result dataclasses (exact `a7d6cc2` thresholds):**
  - `RPPGRespirationConfig` (`resp_min_bpm=6.0`, `resp_max_bpm=30.0`, `bpm_step=0.25`,
    `cardiac_min_hz=0.60`, `cardiac_max_hz=3.20`, `pos_window_s=1.6`,
    `min_pulse_snr_db=3.0`, `min_cardiac_concentration=0.22`, `min_valid_beats=28`,
    `max_ibi_outlier_frac=0.15`, `min_riiv_rms=0.0004`, `min_riav_cv=0.015`,
    `min_rsa_rms_ms=5.0`, `resample_hz=4.0`, `min_resp_concentration=0.22`,
    `rppg_consensus_tol_bpm=2.0`, `max_gap_s=0.25`, `min_duration_s=55.0`)
  - `FusionConfig` (`disagreement_veto_tol_bpm=2.0`, `motion_weight=0.50`,
    `rppg_weight=0.50`, `beat_nyquist_safety_ratio=0.48`)
  - `BackgroundReferenceVetoConfig` (`resp_min_bpm=6.0`, `resp_max_bpm=30.0`,
    `bpm_step=0.25`, `decimate_factor=6`, `candidate_match_tol_bpm=1.5`,
    `noise_exclude_tol_bpm=2.5`, `min_bg_mean_rgb=8.0`, `max_bg_mean_rgb=250.0`,
    `max_frozen_frac=0.80`, `veto_min_snr_db=8.5`, `veto_min_abs_corr=0.35`,
    `standalone_veto_min_snr_db=12.0`, `standalone_veto_min_conc=0.35`)
  - `MultiROICoherenceConfig` (`resp_min_bpm=6.0`, `resp_max_bpm=30.0`,
    `min_roi_mean_rgb=8.0`, `max_roi_mean_rgb=250.0`, `max_frozen_frac=0.80`,
    `max_spatial_phase_spread_deg=35.0`, `min_pairwise_corr=0.55`,
    `max_spatial_gradient_ratio=0.85`, `max_chromatic_dispersion=0.28`)
  - `CardiacExtractionResult` (POS cardiac waveform, HR/SNR, peaks, valid IBIs, QC flags)
- **Signal primitives:** `mean_val`, `std_val`, `zero_phase_bandpass`, `resample_linear`,
  `goertzel_hann_spectrum`, `spectral_concentration`, `estimate_cardiac_hr_and_snr`,
  `detect_systolic_peaks_and_troughs`, `filter_valid_ibis`.
- **rPPG respiration & veto functions:**
  - `extract_pos_cardiac`, `estimate_rppg_riiv`, `estimate_rppg_riav`, `estimate_rppg_rsa`,
    `combine_rppg_consensus`, `estimate_rppg_consensus`
  - `fuse_with_disagreement_veto` (strict default `allow_single_cue_fallback=False`)
  - `evaluate_background_reference_veto`, `evaluate_multi_roi_coherence`
  - `fuse_with_bg_ref_veto`, `fuse_with_multi_roi_veto`, `fuse_with_bg_multi_roi_strict_veto`
  - `evaluate_respiration_window` (opt-in end-to-end helper returning strictly finite
    `allow_nan=False` JSON-compatible dict tagged with `label`, `notice`,
    `non_diagnostic=True`, `research_only=True`, per-stage results, and `final`).
- **Fail-closed safety contract:**
  - Short windows (`< 55.0 s`), `< 60` frames, `< 12.0 Hz` FPS, non-monotonic timestamps,
    `> 0.25 s` gaps, frozen streams (`> 80%` identical consecutive frames), missing facial
    sub-ROIs, dark (`<= 1.0` face / `< 8.0` BG or sub-ROI), and clipped/saturated
    (`> 250.0` BG or sub-ROI; `> 254.0` face in BG veto; `> 250.0` or clipped-at-rails in
    `evaluate_respiration_window`) all fail closed (`bpm=None`).
  - **Non-finite (`NaN`/`+Inf`/`-Inf`) hardening:** Any non-finite timestamp, RGB value,
    candidate BPM, or upstream BPM/quality fails closed immediately (`bpm=None`,
    `valid=False`, `usable=False`, `veto=True`, `non_finite_input` / `*_non_finite`) with
    strictly finite outputs (`json.dumps(..., allow_nan=False)` guaranteed), closing the
    IEEE-754 `NaN` comparison bypasses present in experimental `a7d6cc2` (`nan_timestamp`,
    `nan_forehead_g`, `nan_bg_g`).

### Locked verification gates (must all pass in Phase 2)

1. **Unit & adversarial test suite (`macpulse.test_respiration`):** `>= 20` deterministic
   pure-stdlib tests covering 6–30 BrPM clean estimation, POS/RIIV/RIAV/RSA consensus,
   suppressed RSA, bradycardic beat-Nyquist aliasing, torso/shrug disagreement veto,
   background spill dose-response (30%/10%/2% blocked, 0% spatially uniform identifiability
   limit documented), off-frequency achromatic wall flicker invariance, static uneven
   lighting + sway (both phase-divergence and specular-gradient/chromaticity subtypes),
   dark/saturated/clipped/frozen/short-window/gap/low-fps/missing-ROI guards, `NaN`/`±Inf`
   fail-closed `allow_nan=False` verification, and non-diagnostic research-only labeling —
   passing in **both forward and reverse** order on stock Python 3.9.6 and under
   `mac_app/offline.sb`.
2. **Exact JS parity against `a7d6cc2:experiments/ppg_respiration/breath_veto.mjs`:**
   File-based `$TMPDIR` JSONL cross-check (never interactive stdio pipe) across all `252`
   locked benchmark trials (`132` `bg_veto` + `120` `base`) plus `23` finite adversarial
   edge cases (`275` finite cases total) achieving **`100.0%` decision & ordered-reason
   parity** and **`<= 1e-6` max absolute numeric diff**, plus separate confirmation that
   all `13` `NaN`/`±Inf` cases strictly fail closed with zero non-finite output fields.
3. **Zero regressions & portability:**
   - `mac_app.portability --source .` reports `0 errors, 0 warnings`.
   - `macpulse.test_fixtures` passes unchanged (`PulseDecoder` v0.4 untouched).
   - Sandboxed `mac_app` suite under `mac_app/offline.sb` + unsandboxed
     `mac_app.test_offline` and `mac_app.test_portability` pass cleanly.
   - Single-threaded execution (`OMP/OPENBLAS/MKL/VECLIB=1`), wall time and peak RSS
     measured via `/usr/bin/time -l`, `$TMPDIR` cleaned up on exit, and Git author &
     committer verified as `qxlsz <qxlsz@users.noreply.github.com>`.

### Phase 2 verification record (`macpulse/respiration.py`, `macpulse/test_respiration.py`)

Executed serially (single-threaded, `OMP/OPENBLAS/MKL/VECLIB=1`, external caches only,
temporary Python 3.12 venv and `$TMPDIR` deleted cleanly afterward; zero edits to
`PulseDecoder` v0.4, `macpulse/features.py`, `webapp/`, `bench/`, or default `mac_app`
capture; `mic` OFF; `Personalize` paused):

| Check | Result | Wall / Peak RSS |
| --- | --- | --- |
| `macpulse.test_respiration` forward (Python 3.9.6, `offline.sb`) | **25/25 passed** (AST stdlib-only check included) | `1.58 s` / `27.34 MiB` |
| `macpulse.test_respiration` reverse (Python 3.9.6, `offline.sb`) | **25/25 passed** | `1.58 s` / `26.47 MiB` |
| File-based `$TMPDIR` JS parity vs `a7d6cc2:breath_veto.mjs` (`275` finite cases: `132` `bg_veto` + `120` `base` + `23` finite adversarial) | **`2,700/2,700` (`100.0%`)** decisions & ordered reasons; **`28,756/28,756`** numeric checks at **`0.0` max abs diff** (`<= 1e-6`) | Py export `63.63 s` / `71.22 MiB`; Node `1.43 s` / `206.44 MiB` |
| Non-finite (`NaN`/`±Inf`) adversarial cases (`13` cases) | **`13/13`** strictly fail closed (`bpm=None`, `valid=False`, `usable=False`, `veto=True`, `allow_nan=False` JSON clean) | Verified inside parity export |
| `mac_app.portability --source .` (Python 3.9.6) | **`[PASS] source: . (0 errors, 0 warnings)`** | `0.08 s` / `21.36 MiB` |
| Unsandboxed `mac_app.test_offline` + `mac_app.test_portability` (Python 3.12) | **19/19 passed** (`0` skipped) | `17.16 s` / `191.73 MiB` |
| Sandboxed pure-stdlib suite (`macpulse.test_respiration`, 4 `mac_app`, 3 `calibration`, `offline.sb`) | **115/115 passed** (`0` skipped) | `2.04 s` / `40.64 MiB` |
| Sandboxed `macpulse.test_fixtures` + `macpulse.test_respiration` (`offline.sb`) | **35 run, 34 passed, 1 skipped** (optional `gguf` pkg) | `5.60 s` / `99.39 MiB` |
| Sandboxed `mac_app` + `calibration` non-soak suite (21 modules, `offline.sb`, `QT_QPA_PLATFORM=offscreen`) | **220/220 passed** (`0` skipped) | `25.47 s` / `662.84 MiB` |
| Sandboxed `mac_app.test_soak` (`offline.sb`, `QT_QPA_PLATFORM=offscreen`) | **6/6 passed** | `15.11 s` / `331.31 MiB` |

- **Remaining limits:** Synthetic fixtures and offline sandboxed tests only (no physical
  camera, respiratory belt, or real participant recordings); the `0%` background spill +
  spatially uniform face-only illumination + coupled sway scenario remains the exact
  camera-only identifiability limit.

## Unified Opt-In macpulse Libraries Lock (MLX conv1d + Respiration atop `main`)

29 December 2026, `qxlsz/sprint-macpulse-libs-on-main` (fast-forward ready atop
`origin/main` `462a672`), combining both standalone, strictly opt-in `macpulse/` library
modules:

1. `macpulse/mlx_conv1d.py` + `macpulse/test_mlx_conv1d.py` verbatim from
   `origin/qxlsz/sprint-macpulse-mlx-conv1d` (`1e41ed7`).
2. `macpulse/respiration.py` + `macpulse/test_respiration.py` verbatim from
   `origin/qxlsz/sprint-macpulse-respiration` (`b877529`).

### Phase 1 Unification Lock (Committed & Pushed Prior to Porting Python Modules)

- **Strict 5-file scope:** `git diff --name-only origin/main..HEAD` MUST touch ONLY
  `docs/mac-camera-preflight.md`, `macpulse/mlx_conv1d.py`, `macpulse/test_mlx_conv1d.py`,
  `macpulse/respiration.py`, and `macpulse/test_respiration.py` — zero edits to
  `PulseDecoder` v0.4, `mac_app/`, `webapp/`, or `bench/`.
- **Exact FF-merge ancestry:** `origin/main` (`462a672`) MUST remain an exact ancestor of
  `HEAD`.
- **Locked Phase 2 unified verification gates (all run serially, single-threaded):**
  1. `macpulse.test_respiration` forward & reverse under `mac_app/offline.sb` on stock
     Python 3.9.6 (`25/25` each).
  2. `macpulse.test_mlx_conv1d` on stock Python 3.9.6 fallback (`15` passed, `2` MLX
     skipped) AND local Apple Silicon `mlx 0.33.0` (`17/17` passed, both unsandboxed and
     under `mac_app/offline.sb`).
  3. `macpulse.test_fixtures`, `mac_app.portability --source .` (`0` errors, `0` warnings),
     unsandboxed `mac_app.test_offline` + `mac_app.test_portability` (`19/19`), sandboxed
     `mac_app` suite + `mac_app.test_soak` under `mac_app/offline.sb`, and `bench/` unit
     suite (`0` failures, `0` errors).
  4. External caches only (`TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/macpulse-libs-on-main`,
     cleaned up on exit) and verified Git author & committer
     `qxlsz <qxlsz@users.noreply.github.com>` on every commit.

### Phase 2 Unified Verification Results

Phase 1 lock committed & pushed at `5d26cb5` prior to porting the 4 Python files verbatim
from `1e41ed7` and `b877529`. All checks executed serially, single-threaded
(`OMP/OPENBLAS/MKL/VECLIB=1`), strictly offline with external caches only (cleaned up on
exit), and zero modifications outside the 5 locked files:

| Check | Result | Wall / Peak RSS |
| --- | --- | --- |
| `macpulse.test_respiration` forward (stock `/usr/bin/python3` 3.9.6, `offline.sb`) | **25/25 passed** (`0` skipped) | `1.34 s` / `24.87 MiB` |
| `macpulse.test_respiration` reverse (stock `/usr/bin/python3` 3.9.6, `offline.sb`) | **25/25 passed** (`0` skipped) | `1.33 s` / `24.56 MiB` |
| `macpulse.test_mlx_conv1d` unsandboxed (stock `/usr/bin/python3` 3.9.6 fallback) | **17 run** (`15` passed, `2` MLX-only skipped, `0` failures) | `8.66 s` / `79.05 MiB` |
| `macpulse.test_mlx_conv1d` sandboxed (stock `/usr/bin/python3` 3.9.6, `offline.sb`) | **17 run** (`15` passed, `2` MLX-only skipped, `0` failures) | `9.59 s` / `79.13 MiB` |
| `macpulse.test_mlx_conv1d` unsandboxed (local `mlx 0.33.0`, Python 3.12.16) | **17/17 passed** (`0` skipped) | `4.48 s` / `164.14 MiB` |
| `macpulse.test_mlx_conv1d` sandboxed (local `mlx 0.33.0`, `offline.sb`) | **17/17 passed** (`0` skipped) | `4.71 s` / `164.16 MiB` |
| `macpulse.test_fixtures` (`mlx 0.33.0` + `gguf 0.19.0`, `offline.sb`) | **10/10 passed** (`0` skipped) | `3.06 s` / `117.23 MiB` |
| `macpulse.test_fixtures` (`mac_app` venv + `gguf 0.19.0`, `offline.sb`) | **10/10 passed** (`0` skipped) | `3.03 s` / `114.91 MiB` |
| Combined `macpulse` suite (`test_fixtures` + `test_mlx_conv1d` + `test_respiration`, `mlx 0.33.0`, `offline.sb`) | **52/52 passed** (`0` skipped) | `7.03 s` / `194.80 MiB` |
| `mac_app.portability --source .` + `compileall -q macpulse mac_app calibration bench` (Python 3.9.6) | **`[PASS] source: . (0 errors, 0 warnings)`**; compileall exit `0` | `0.23 s` / `25.56 MiB` |
| Unsandboxed `mac_app.test_offline` + `mac_app.test_portability` (`mac_app` venv) | **19/19 passed** (`0` skipped) | `21.42 s` / `191.39 MiB` |
| Sandboxed `mac_app` + `calibration` non-soak suite (22 modules, `offline.sb`, `QT_QPA_PLATFORM=offscreen`) | **223 run** (`220` passed, `3` owner-local real-weight parity skipped, `0` failures) | `23.70 s` / `557.64 MiB` |
| Standalone sandboxed `mac_app.test_soak` (`offline.sb`, `QT_QPA_PLATFORM=offscreen`) | **6/6 passed** (`0` skipped) | `17.06 s` / `340.41 MiB` |
| Official `bench/` 7-module suite (stock Python 3.9.6, `offline.sb`) | **129/129 passed** (`0` skipped) | `23.87 s` / `47.36 MiB` |

- **Verdict:** **PASS (FF-merge ready onto `origin/main` `462a672`)** — all unified gates
  cleared with `0` failures and `0` errors across stock Python 3.9.6, local `mlx 0.33.0`,
  `mac_app/offline.sb`, `mac_app.portability`, `mac_app`, `calibration`, and `bench/`.

## Mac v0.4.2 Final GO Lock

> **Phase:** `PREREGISTRATION FINAL GO LOCK (PRE-IMPLEMENTATION)`
> **Date:** 2026-12-29
> **Branch:** `qxlsz/sprint-mac-v042-go` (merging `origin/main` `0d17bbd` into `origin/qxlsz/sprint-mac-v042-hardened` `9826489`, excluding the held `04641c2` POS noise rule)
> **Audit inputs:** `origin/qxlsz/sprint-mac-v042-reaudit` (`da0bdd8`, `mac_app/REAUDIT_V042_REPORT.md`) and `origin/qxlsz/sprint-mac-pos-noise-audit` (`23ab0b8`, `macpulse/AUDIT_POS_REPORT.md`)

### Locked Invariants

- `webapp/`, `bench/`, `macpulse/features.py`, `macpulse/pos_decoder.py`, `macpulse/mlx_conv1d.py`, and `macpulse/respiration.py` remain **100% byte-identical** to `origin/main` (`0d17bbd`).
- `mac_app/test_v042_audit.py` remains **100% byte-identical** to `02d06e3`.
- App version stays at `0.4.1` (no bump to `0.4.2` and no DMG build until final merge and owner-local USB webcam / consented checks); `Personalize` stays paused (`PAUSED = True`); microphone stays OFF; `MIRRXOR_VISION_ROI` stays OFF by default.

### Re-Audit Conditions Closed Now (Phase 1 & Phase 2)

| Condition | Scope & Locked Repair |
| --- | --- |
| **Fast-forward (`R1`, High)** | Merge `origin/main` (`0d17bbd`) cleanly into `qxlsz/sprint-mac-v042-go` preserving all `origin/main` `bench/`, `webapp/`, and `macpulse/` files byte-identical and preserving both preflight doc histories. |
| **`04641c2` HOLD (`X3`, `X4b`, `X4d`, `X6`)** | Settled by keeping `origin/main`'s `macpulse/features.py` & `pos_decoder.py` intact (no real-face `6/179` or dark-skin `0/600` starvation, no 30%-green light `29% -> 100%` regression, and no `stale_chroma` color-rejection mislabeling). |
| **`B3` (`mac_app/capture.py`)** | Replace sticky `_seen_second_face` with time-bounded `_second_face_t` (`SECOND_FACE_MEMORY_S = 10.0`) so a passer-by 30 s earlier never triggers a later false `"multiple_faces"` stop when the user leans or looks away alone. |
| **`B7` (`mac_app/capture.py`)** | Preserve `_second_face_t` across `FaceLockGuard.reset()` (clearing only on init and timestamp gaps) so a ~1 s freeze during user departure does not forget a recently seen second face and measure a bystander. |
| **`B5` (`mac_app/capture.py`)** | Treat `no_eligible_primary` with `_last_detect_count > 1` in `UNLOCKED` state as `"multiple_faces"` so two distant faces stop immediately instead of remaining in `"Waiting for a face"`. |
| **`X11` (`mac_app/capture.py`)** | Count `(self.last_vision_telemetry or {}).get("candidate_count", 0)` alongside `len(detections)` so a turned larger face beside a second face under `MIRRXOR_VISION_ROI=1` still triggers `"multiple_faces"`. |
| **`X23` (`mac_app/capture.py`)** | Convert Apple Vision's brow-to-chin face box to Haar forehead-to-chin proportions (`x - 0.075*w/0.85`, `y - 0.17*h/0.85`, `w/0.85`, `h/0.85`) in `_vision_candidates_to_face_detections` so the forehead ROI sits above the eyebrows. |
| **`X15` (`mac_app/Camera.swift`)** | Invoke `ispGuard.restoreOnTeardown()` before `session.stopRunning()` in `teardown()` so Center Stage and CFR durations are restored even if a slow camera exceeds the dashboard's 350 ms stop timeout. |
| **`X16` (`mac_app/CameraISPGuard.swift`)** | Track `appliedDuration` (`CMTime.invalid` when unlocked/restored) and verify `CMTimeCompare` against `appliedDuration` in `evaluateStatus()` so OS-released CFR locks report `is_locked = false` even when macOS returns valid default format durations. |
| **`X8` (`mac_app/comparison.py`, `mac_app/lag_align_v3.py`)** | Pass `identity_epoch` into `align_windows_v3` and reject subsequent windows from any new `identity_epoch` (`new_identity_epoch`) so lag alignment never mixes two people across a seat swap. |
| **Build test hygiene (Low)** | Add `mac_app.test_icon` to `mac_app/Build.command`'s pre-build unittest line. |

### Explicit Post-Merge / Real-Camera Items (Deferred Until Owner-Local Sign-Off)

1. **Real USB webcam check (e.g., Logitech C920):** Verify real hardware CFR lock, teardown stop latency (`X15`), and real-face Vision box placement (`X23`) on physical cameras.
2. **Consented Early POS check (`P7`, `W8`):** Verify `short_window_pos` on consenting human recordings before bumping version to `0.4.2` (`P3`) or building/releasing a public DMG.
3. **Real-video POS noise calibration (`23ab0b8`, `X1b`, `X2b`, `X3`, `X4b`/`X4d`):** Calibrate a replacement 20 s POS noise/coherence gate (and background-strip illumination check, plus matched short-window checks) on unseen real human recordings before replacing `origin/main`'s `macpulse/features.py` rule.
4. **Known non-blocking deferred items:** `B8` (unseen bystander appearing only after user departs; requires UX decision on prompting a fresh Start after prolonged absence), `F5` (3–8 s decay after quick swap), `S6` (unused exported Swift helpers), and `W14` (12 s looped clip).

### Verification Plan (Phase 2)

- `MAC_V042_AUDIT_GATE=1` on byte-identical `mac_app/test_v042_audit.py` (50/50 pass).
- Non-`04641c2` checks from `da0bdd8:mac_app/test_v042_reaudit.py` (staged read-only in `$TMPDIR`) proving zero regressions and closing `B3`, `B5`, `B7`, `X8`, `X11`, `X15`, `X16`, `X23`.
- `swiftc -typecheck -warnings-as-errors` on all 3 `mac_app/*.swift` files (`arm64-apple-macos15.0` and host SDK).
- `mac_app.portability --source .` (0 errors, 0 warnings) and `mac_app.test_icon` (3/3).
- `macpulse` suite (52/52 on MLX or stock fallback + `test_respiration` 25/25), all 27 sandboxed `mac_app` modules forward & reverse under `mac_app/offline.sb`, unsandboxed `test_offline` + `test_portability` (19/19), and unified `bench` (129/129).
- Clean fast-forward ancestry (`git merge-base --is-ancestor origin/main HEAD`) and empty `git diff origin/main -- webapp bench macpulse`.

### Verified Results (Phase 2 — `qxlsz/sprint-mac-v042-go`)

- **Ancestry & invariants:** `origin/main` (`0d17bbd`) is an ancestor of `HEAD`; `git diff origin/main -- webapp bench macpulse` is empty; `mac_app/test_v042_audit.py` is byte-identical to `02d06e3`; version remains `0.4.1`, `Personalize` paused, mic OFF, `MIRRXOR_VISION_ROI` OFF by default.
- **`MAC_V042_AUDIT_GATE=1` (`mac_app.test_v042_audit`):** **50/50 OK** (`48` passed, `2` skipped by design, `0` failures; `55.62 s`, `239.5 MiB` peak RSS).
- **Staged non-`04641c2` re-audit gate (`da0bdd8:mac_app/test_v042_reaudit.py`, `MAC_V042_REAUDIT_GATE=2`):** All repaired conditions (`B3`, `B5`, `B7`, `X8`, `X11`, `X15`, `X16`, `X23` with `forehead_on_brows_or_eyes_on=0.11` vs `0.12` off) and all remaining non-`04641c2` checks (`B1`, `B2`, `B4`, `B6`, `B9`, `B10`, `B11`, `X2a`, `X2b`, `X3`, `X7`, `X9`, `X10`, `X12`, `X13`, `X14`, `X17`, `X18`, `X19`, `X20`, `X21` with `10/10` + `7/7` web tests) **safe** (`284.27 s`, `626.4 MiB` peak RSS); `X5` full 24-session `59.940` fps check `91.7%` within 22 s (`worst=1.4 BPM`, `0` over 10 BPM).
- **Swift typecheck (`-warnings-as-errors` across `Camera.swift`, `CameraISPGuard.swift`, `VisionFaceROI.swift`):**
  - `arm64-apple-macos15.0`: **exit `0`** (`34.62 s`, `1537.2 MiB` cold RSS).
  - Host SDK: **exit `0`** (`4.68 s`, `405.0 MiB` warm RSS).
- **Portability & icon:** `mac_app.portability --source .` **`[PASS] source: . (0 errors, 0 warnings)`**; `mac_app.test_icon` **3/3 passed**.
- **`macpulse` suite (sandboxed under `mac_app/offline.sb`):** Combined MLX 0.33.0 (`test_fixtures` + `test_mlx_conv1d` + `test_respiration`) **52/52 passed** (`6.24 s`, `195.2 MiB` peak RSS); stock Python 3.9.6 `test_respiration` **25/25 forward** (`1.21 s`, `25.0 MiB` RSS) and **25/25 reverse** (`1.10 s`).
- **Full sandboxed `mac_app` + `calibration` suite (28 modules serially under `mac_app/offline.sb`):**
  - **Forward:** **300 run (`297` passed, `3` owner-local real-weight parity skipped, `0` failures; `60.15 s`, `447.3 MiB` peak single-process RSS)**.
  - **Reverse (reversed module & test-method order):** **300 run (`297` passed, `3` skipped, `0` failures; `56.16 s`, `445.1 MiB` peak single-process RSS)**.
- **Unsandboxed `mac_app.test_offline` + `mac_app.test_portability`:** **19/19 passed** (`26.37 s`, `289.4 MiB` peak RSS).
- **Official 7-module `bench` suite (stock Python 3.9.6, `mac_app/offline.sb`):** **129/129 passed** (`22.05 s`, `47.5 MiB` peak RSS).
- **Decision:** **GO for fast-forward merge onto `origin/main` (`0d17bbd`)**, with version `0.4.1` held pending owner-local USB webcam check, consented Early POS check, and real-video POS noise calibration (`23ab0b8`).
