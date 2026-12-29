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

## Trace privacy audit

29 December 2026, `qxlsz/sprint-trace-privacy-audit`. An independent check of the comparison
trace from 5ba3b0e, as merged in 24a38e0. This branch changes no app code. It adds a test
module and this record, so that each defect can be fixed on a branch of its own.

### Threats, criteria and predictions

Written after reading the code and its tests, and committed before running any of it. The
one thing already looked up is that Git does not ignore `comparison.json` (C4).

- **Claim and gap.** The app says that a trace holds only relative, numeric measurements, that
  a research copy needs a separate yes, that Reset, hide and close discard the session, and
  that nothing is sent. The existing tests replace the dialogs with stand-ins, and every save
  in them works or finds the name taken. None of them tries a save that fails halfway, sleep
  while the camera is paused, or a session that lost time before its first window or after
  its last.
- **Closest alternative.** Rely on `mac_app.test_comparison` and on H1 to H5 of the
  [integration record](#mac-v4-integration-record). They already cover planted text in worker
  results, mode 0600, an existing file, the empty research box, and Reset during the preview.
  This audit is worth its cost only if it finds something they miss.
- **Value.** The result decides whether Trace goes into the one planned v4 rebuild, and
  whether anyone may hand over a research copy. A copy that was handed over cannot be
  called back.
- **Decisive test.** `mac_app/test_trace_privacy_audit.py` drives the real dialogs, dashboard,
  capture loop and decoder, and lets the real file system refuse. Each row below is one
  question. "Must hold" is the pass criterion. Anything else is a finding.
- **Bounds.** Synthetic frames, readings and clocks, temporary folders, and the
  [offline sandbox](#offline-test-sandbox). No camera, real weights, participant files or
  network. Nothing is fixed here.

**What gets into the file**

| | Threat | Must hold | Prediction |
| --- | --- | --- | --- |
| A1 | A camera name or ID, account, home folder, network address, link secret, CSV name or other text gets in | Every key and text value comes from a fixed list. Markers planted in every input are missing from both copies | Holds |
| A2 | Frames, face crops, face positions, model scores or the full-rate trace get in | Only documented numbers appear, and the 10 Hz signal only if its box was ticked | Holds |
| A3 | The file shows when it was recorded | The same session on another date, after another uptime, gives the same bytes | Holds |

**Consent**

| | Threat | Must hold | Prediction |
| --- | --- | --- | --- |
| B1 | Trace is on though nobody chose it | Off at launch and after Reset, hide, minimize, close, Erase and suspension. The next Start asks for no signal | Holds |
| B2 | The opt-in outlives sleep | After sleep or a clock change, Start begins a new session with Trace off, whether the camera was running or paused | Fails while paused. The clocks are compared only while the camera runs |
| B3 | The screen says Trace is on when it is not | After "Trace on for this session", the next Start collects it | Fails after a clock change. Start drops the new opt-in without saying so. Nothing extra is collected |
| B4 | A research copy without a yes | The box is empty every time. Only ticking it makes a research copy, unticking undoes that, and the file is exactly the text shown. Return, Escape and the close button never save | Holds |
| B5 | Something is saved after the person withdrew | Reset, hide, minimize, close, Erase and suspension leave no file and turn Trace off, whichever of the three dialogs is open | Holds. **Pairs UTC**, next to it, writes a file without rows |
| B6 | Hidden copies, uploads or helpers | From opt-in to save: no connection, no new process, and no write except to the chosen file | Holds |
| B7 | Data stays in memory after Reset | The session, the preview and its text are released once the dialog has closed | Unsure. They may wait for Python's garbage collector |
| B8 | Nobody can review what they agree to | With an hour of signal, the preview opens and the research box reacts, each within five seconds | Unsure |

**The file on disk**

| | Threat | Must hold | Prediction |
| --- | --- | --- | --- |
| C1 | A link or an existing file redirects the save or loses data | Links that work or not, files, hard links, pipes, folders and names that differ only in case are refused and left as they were | Holds |
| C2 | Other accounts can read it | Only the owner can, whatever the umask or the folder | Mode 0600 holds. Fails in a folder that passes its access list on to new files |
| C3 | A failed save leaves data behind | No file remains, the note says so, and the same name works again | Fails. The write goes straight to the final name, so a full disk leaves part of the trace |
| C4 | The suggested place gets shared | The dialog does not start in a folder that is published | Fails when run from source. It starts in the current folder, which is then this public repository, and `.gitignore` lists CSV but not this file |
| C5 | Something remembers where the copy went | No record of the folder remains after Reset and close | Fails. Qt keeps the last folder in its own preferences |

**What a reader can conclude**

| | Threat | Must hold | Prediction |
| --- | --- | --- | --- |
| D1 | A withheld window looks accepted | It has no BPM and gives a reason. The list names every reason the decoder can give | Holds |
| D2 | Looped, frozen or two-face time counts as a reading | No window in the file contains more than 0.55 seconds of it | Holds |
| D3 | The file hides lost time | A session that lost time never gives the same file as one that did not, and the cause is shown | Fails. Time before the first window and after the last is not recorded, and a gap has no cause |
| D4 | A Watch sample looks better than it is | Every pair says provisional and gives its source and doubt. Rejected samples never appear as pairs, and the file shows that there were some | The first two hold. The last fails |

**Severity**

- **High.** Identifying data gets out, or something is written or sent without consent.
- **Medium.** An ordinary situation breaks a promise that the app or its README makes about
  consent, deletion or what the file shows.
- **Low.** It needs an unusual setup, or costs convenience but no privacy.

**Ship rule, fixed now**

- Any High holds the rebuild while Trace is in it, and is reported at once.
- A Medium in A, B or C holds both kinds of copy. A Medium in D holds only the research copy,
  because a local copy stays with the person who saw the session.
- With only Low findings, Trace ships and the limits are listed.

### Verdict

**Hold both kinds of copy until B2 is fixed. Research copies also wait for D3.** That follows
from the ship rule above. Trace has no High, two Medium and six Low findings. **Pairs UTC**, next
to it, has one Medium and one Low.

Nothing that names a person, camera, account or network reached a file. No research copy was
made without its own tick, and nothing was sent.

B2 is older than Trace and also affects sessions without it. After the clock was set back, such
a session kept 2 of 62 readings.

**Correction.** 75dd714 rated C3 as Medium and said that a full disk leaves part of the trace.
That came from a stand-in, a kernel limit on file size. Really full disks leave an empty file.
**Pairs UTC** is the one that keeps readings.

### Findings

Each has at least one failing test marked `@finding`, which passes once the defect is fixed.

| | Severity | What happens | What a fix has to do |
| --- | --- | --- | --- |
| B2 | Medium | Sleep while paused goes unnoticed. The next Start keeps the old opt-in, asks for the signal and adds to the same trace. If the clock was set back instead, 60 readings appeared on the screen and none reached the file | At Start, compare the clocks with the last ones the session saw. If they jumped, begin a new session |
| D3 | Medium, research copy only | Time lost before the first window or after the last leaves no sign. Five minutes without a face and then 60 readings give the same file, byte for byte, as 60 readings alone. The dashboard shows "Fresh" for 60 of 360 seconds. Sleep that ends a capture leaves no sign either, and a gap in the middle gives no cause | Add the capture time and causes that the Session card already has. Include counts, because a stop by sleep lasts no time |
| C3, next to Trace | Medium | If the disk fills up while **Pairs UTC** is saved, the first rows stay there, with absolute dates. A full APFS disk kept 249,588 bytes. The app only says "Choose a new writable filename", so nobody knows that there is something to delete | Delete the file again when writing fails |
| C4 | Low | Run from source, the save dialog starts in this public repository and suggests `comparison.json`, which Git would take | Ignore that name, and suggest a private folder |
| C2 | Low | In a shared folder that passes its access list on, macOS gives the file the same entry. The mode says 0600, yet "everyone" may read it | Remove inherited entries from the new file |
| D4 | Low | A rejected Watch sample looks like none, whether it came from the future, had two values, or fell on a withheld window or on none. In one rare order, a value that conflicts with another is still exported as a pair | Count rejected samples by reason. Remember every value seen for a timestamp |
| B3 | Low | After a clock change before the first window, the app says "Trace on for this session", and Start then drops it. It collects less than it said, never more | Let a new opt-in clear the old clock change |
| C5 | Low | Qt keeps the folder of the copy in its own settings, even after Cancel. Reset and close leave it there | Remove the folder from those settings when the dialog closes |
| C3 | Low | A full disk leaves an empty trace file, which then blocks its name. A write that is cut short would leave part of the trace, but no full disk did that | As for **Pairs UTC** |
| B5, next to Trace | Low | **Pairs UTC** writes a file with only a header if Reset comes while its save panel is open | Check that the session is still the same, as Trace does |

Of the 18 predictions that took a side, 17 were right, which is what reading the code first should
give. C3 was half right. A file does stay behind, but an empty one. B7 and B8 were open, and
both hold. Four things were not predicted: the readings lost after the clock is set back, the
partial **Pairs UTC** file, the conflicting value in D4, and that Cancel stores the folder too.

C3 was tried by hand on full disk images, with APFS, HFS+ and ExFAT, four amounts of free space
and up to an hour of data. The app hands over a trace in one write, and the system took all of it
or nothing. It writes **Pairs UTC** in pieces. With about 200 KB free, an hour of pairs left
249,588 bytes on APFS and 204,800 on HFS+.

### What held

- **Contents (A1 to A3).** Markers in the camera name and ID, worker messages, Watch link and CSV
  name never reached a file. Nor did the account, computer or folder names, or any frames, face
  positions, scores or full-rate trace. The 10 Hz signal is there only if its box was ticked,
  with the real decoder as well. The same session on two dates gives the same bytes.
- **Consent (B1, B2, B4, B5).** Trace is off at launch, after each of eight ways to end a session,
  and after sleep during a capture. Ending a session in any of those eight ways while any of the
  three dialogs was open wrote nothing, in all 24 combinations. The research box starts empty
  every time, and the file is exactly the text shown.
- **No upload (B6).** The whole flow ran to its end under sandbox rules that kill the process at
  the first other write, program launch, name lookup or connection. So did the real capture loop
  and decoder, where only Metal wrote, to its own cache of compiled GPU programs. Settings that
  macOS stores for an app go through another process. C5 covers those.
- **Memory and review (B7, B8).** Reset frees the session and the preview at once. An hour with
  signal opened in 1.8 seconds.
- **The file (C1, C2, C3).** Links, existing files, hard links, pipes, folders and names in
  another case were refused and left alone. The mode was 0600 under every umask tried. Missing,
  locked and invalid places left nothing behind.
- **Provenance (D1 to D4).** Every reason that the decoder can give arrives by name, without
  a BPM. No window held more than 0.55 seconds of a loop, a still picture or a second face.
  Time lost between two windows shows as a gap. Every pair says provisional and gives its
  source and doubt.

### Why these tests can be trusted

- **They notice faults.** 49 faults were put into the app one at a time, such as a box that is
  ticked already, an upload on save or a video frame kept on disk. Each one failed at least one
  test that passes now. Without a fault, none failed.
- **They can be satisfied.** With small trial fixes in a temporary copy, all 13 finding tests
  passed and the other 22 still did. The trial fixes are not in this branch.
- **But a stand-in can mislead.** The first version of C3 passed all of this and was still wrong
  about what a full disk does.
- **They fail for the right reason.** unittest accepts any error as an expected failure, even a
  typo. The marker checks the reason, and any other error fails the run.
- **They disturb nothing.** Under `offline.sb`, 19 modules in one process ran 243 tests: 228
  passed, 12 failed as expected and 3 were skipped. Backwards gave the same. All 208 existing
  tests were among those that passed.
- **They carry over.** On the newer candidate `qxlsz/sprint-mac-v4-unified` at 724406c this module
  gives the same results, so the findings are there too.

| Run | Result |
| --- | --- |
| This module, under `offline.sb` | 35 run: 20 passed, 12 expected failures, 3 skipped |
| This module, outside, where `OwnSandbox` can run | 35 run: 22 passed, 13 expected failures |
| `mac_app.test_offline`, outside | 2 of 2 passed |
| `mac_app.test_soak`, under `offline.sb` | 5 of 5 passed |
| `mac_app.test_real_model_parity`, no weights here | 3 of 3 skipped |
| Without Qt, MLX or numpy | 106 of 106 passed |
| `mac_app.portability --source .` | 0 errors, 0 warnings |

```sh
QT_QPA_PLATFORM=offscreen sandbox-exec -D PRIVATE="$(pwd -P)/.private" -f mac_app/offline.sb \
  <venv>/bin/python -m unittest mac_app.test_trace_privacy_audit
<venv>/bin/python -m unittest mac_app.test_trace_privacy_audit.OwnSandbox
```

### Limits

- **Stand-ins.** Frames, readings, clocks, the camera list and the Watch link were synthetic, and
  Qt ran offscreen. For C2 the access list was read, not tried from a second account. The Mac's
  own save panel, a drive that goes away during a save, and the packaged app were not tested. C4
  and C5 were seen in Qt's own dialog, and C5 was read back from Qt's settings before they
  reached the disk.
- **Sleep was a moved clock.** Python uses `mach_absolute_time` here, which stands still while the
  system is asleep according to `man clock_gettime`. This Mac had not slept since it started, so
  that was not seen directly.
- **The file system adds a date.** Nothing in the file says when it was recorded, but its
  modification date shows when it was saved.
- **"Private, unsynced folder" is only advice.** The app does not notice a synced folder, or a
  disk that ignores owners and modes. On an ExFAT image the file came out as 0700, not 0600.
- **A preview is not a review.** That hour with signal is 760,000 lines long.
- **The app cannot tell who presses Start.** After a pause, a second person's readings join
  the first person's trace unless someone presses Reset.
- **The purpose line is a label.** Nothing stops anyone from editing it or handing over a local copy.
- **Accepted does not mean live.** Loops of 20 seconds or more can pass the
  [replay check](../mac_app/LOOP.md), and the file does not say so.

### Next decision

Whether to fix B2 before the one planned rebuild. That is better than rebuilding with Trace held,
because it also repairs ordinary sessions, and the other option needs a second build. **Pairs UTC**
belongs in the same change, since it can leave dated readings behind. D3 can follow, as long as
nobody hands over a research copy before then.

For the branch that fixes these:

- Delete the `@finding` marker in the same commit as each fix. The run fails while a marker is
  left on a test that passes.
- D3 and D4 add fields to the file. The fixed lists at the top of the audit module must name them.
- If both exports share one writer, `test_pairing.Provisional` has to follow. It replaces `open`
  inside `mac_app.session`.
- Keep a fix for C5 away from the settings of whoever runs the tests. macOS ignores a test's
  `HOME` there. The trial fix left an empty `com.qtproject.plist` in the real account, which
  has been removed.
- Add the audit module to `Build.command` once its markers are gone.
