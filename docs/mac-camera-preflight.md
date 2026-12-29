# Offline Mac camera preflight, v2 camera UX status, and Apple primary sources

This document describes the pure preflight module
[`mac_app/preflight.py`](../mac_app/preflight.py), its v2 camera UX state
controller [`mac_app/camera_status.py`](../mac_app/camera_status.py), the
standalone in-memory session quality summary
[`mac_app/session_quality.py`](../mac_app/session_quality.py), the
updated Swift bridge contract in [`mac_app/Camera.swift`](../mac_app/Camera.swift)
and [`mac_app/native.py`](../mac_app/native.py), deterministic synthetic decoder
test fixtures ([`macpulse/fixtures.py`](../macpulse/fixtures.py),
[`macpulse/test_fixtures.py`](../macpulse/test_fixtures.py)) with separate
owner-local real-model parity tests
([`mac_app/test_real_model_parity.py`](../mac_app/test_real_model_parity.py)),
and the offline synthetic test suites
([`mac_app/test_preflight.py`](../mac_app/test_preflight.py),
[`mac_app/test_camera_status.py`](../mac_app/test_camera_status.py),
[`mac_app/test_session_quality.py`](../mac_app/test_session_quality.py), and
[`mac_app/test_app.py`](../mac_app/test_app.py)).

## Design boundary

`mac_app/preflight.py`, `mac_app/camera_status.py`, and
`mac_app/session_quality.py` accept **pure injected states/events only** and
import only Python standard-library modules (`dataclasses`, `enum`, `math`,
`typing`). They never call `AVFoundation`, `ctypes`, `subprocess`, `platform`,
`os`, `pathlib`, `sqlite3`, `time`, `datetime`, `sys`, `PySide6`, or any
hardware/camera, persistence, or permission-request API.

In the v2 desktop app (`mac_app/app.py`, `mac_app/capture.py`,
`mac_app/charts.py`), launch performs zero camera discovery and zero permission
prompts. Only explicit **Refresh** calls non-prompting `native.discover()` and
`native.auth_status()`, and only explicit **I consent · Start** triggers capture
or the one-time `AVCaptureDevice.requestAccess(for: .video)` prompt.

Run the offline verification suite and Swift typecheck/compile checks from the
repository root (no camera access, no prompting, no package rebuild):

```sh
python3.13 -m unittest mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality
QT_QPA_PLATFORM=offscreen <venv>/bin/python -m unittest macpulse.test_fixtures mac_app.test_app mac_app.test_pairing mac_app.test_receiver mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality mac_app.test_loop mac_app.test_portability calibration.test_baseline calibration.test_personal calibration.test_consent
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
   - **Freeze protections preserved**: `Camera.swift` `captureOutput` PTS
     monotonicity / `0.55` s discontinuity detection and `pulse_read` `-2`
     return code, `capture.py` `"Camera time jumped. Restart for a fresh
     window."`, `app.py` `frozen` / `repeated_frame` / `gap` frame invalidation,
     and the `0.55` s post-first-frame watchdog remain untouched. The
     [exact replay guard](../mac_app/LOOP.md) adds a `stale` status, which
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

## Standalone in-memory session quality summary & read-only UI wiring

[`mac_app/session_quality.py`](../mac_app/session_quality.py) provides an
ephemeral, pure-stdlib `SessionQualityTracker` and immutable
`SessionQualitySummary` built strictly from **existing Mac capture events**
(`PulseDecoder.push` result dicts, `capture.py` IPC JSON headers, `app.py`
lifecycle/stop reasons, and `CameraUxSnapshot` / `PreflightReport` states),
wired **read-only** into [`mac_app/app.py`](../mac_app/app.py) (`Dashboard`)
and rendered in [`mac_app/charts.py`](../mac_app/charts.py) (`coverage_view`
and `draw`) with zero changes to capture, inference, Watch pairing, or personal
calibration behavior.

- **Distinct accuracy vs. coverage display**: `mac_app/charts.py` separates the
  `Watch accuracy` row (`pairs`, `MAE`, `Bias`) from the `Capture coverage (not
  accuracy)` section, showing duration with a fresh reading (`Fresh`), `Warmup`,
  `Capture loss` / `Loss` (camera loss + lost frames), `Withheld` (known missed
  detections + quality abstentions), `Unavail` when pre-capture blockers occur,
  and explicit `Unknown` / `Unknown cause` callouts whenever `unknown_abstention`,
  `unknown_unavailable`, or `permission_unknown` occurs.
- **Privacy & lifecycle semantics**: `Pause / Stop` preserves the in-memory
  coverage summary alongside `Session` (and stops advancing its clock), while
  `Reset`, `hide()`, minimize, `ApplicationHidden`, `ApplicationSuspended`, and
  `close()` wipe `SessionQualityTracker` completely in memory with zero disk
  persistence.

- **Zero persistence / privacy boundary**: Never writes to disk and never
  stores or exposes frames, pixel buffers, ROIs, optical traces, model scores,
  device UIDs, device names, host names, user IDs, BPM values, reading IDs, or
  timestamps in `SessionQualitySummary` or `to_dict()`. Unknown status or error
  strings fail closed into fixed canonical codes (`unknown_abstention`,
  `unknown_unavailable`) so raw text cannot leak.
- **Exact seven-category active-time partition**: Active capture time
  (`active_seconds`) is integrated over actual monotonic inter-event intervals
  (never approximated by frame count × `1/30` or 1 Hz window count) and sums
  exactly across seven mutually exclusive buckets:
  1. `fresh_reading`: `status == "accepted"` (with non-null BPM when present)
     within `MAX_FRAME_GAP_SECONDS = 0.55` s and `MAX_FRESH_AGE_SECONDS = 1.6` s
     (`session.MAX_LAG`) of the latest fresh `reading_id` update.
  2. `warmup`: `status == "collecting"` (initial 20 s window and post-invalidation
     recovery warmups) plus successful pre-first-frame startup wait.
  3. `camera_loss`: mid-stream feed failures (`frozen`, `camera_disconnected`,
     `camera_stalled`, `camera_time_jumped`, `clock_changed`, mid-stream
     `capture_failed`, `camera_permission_revoked`).
  4. `missed_detection`: `face` (missing face / `< 85%` valid ROIs) and
     `multiple_faces` (bystander privacy pause).
  5. `lost_frames`: `gap` (explicit or implicit `dt > 0.55` s),
     `repeated_frame`, `low_fps`, `short`, and `non_monotonic_timestamp`, plus a
     separate `estimated_dropped_frames` diagnostic counter for irregular live
     intervals (`dt > 1.5 / nominal_fps`).
  6. `quality_abstention`: signal/quality-gate abstentions (`cut`, `motion`,
     `compression_or_low_resolution`, `color_jump`, `flat`, `outside_band`,
     `stale_chroma`, `edge`, `temporal_noise`, `spatial_correlation`,
     `unstable`, `pos_disagreement`, `weak_consensus`, `weak_peak`,
     `competing_peak`), plus `stale_reading` when the same `reading_id` is held
     past `1.6` s without refreshing.
  7. `unavailable`: pre-capture / blocking causes (`permission_pending`,
     `permission_denied`, `permission_restricted`, `permission_unknown`,
     `permission_timeout`, `relaunch_required`, `camera_bridge_missing`,
     preflight compatibility blockers such as `rosetta_translation` /
     `metal_unavailable`, `no_camera`, `camera_unavailable`,
     `model_unavailable`, `startup_timeout`, pre-frame `capture_failed`).
- **Multi-run & reset semantics**: Voluntary pauses
  (`paused_between_runs_seconds`) and involuntary reconnect outages
  (`outage_between_runs_seconds`) between runs are tracked separately from
  `active_seconds`; per-run `reading_id` tracking resets cleanly on `start()` /
  `stop()` so a resumed run starting at `reading_id = 1` is credited as fresh;
  `reset()` zeroes every cumulative metric, cause tally, and transient cursor.

## Research-value-loop record

- **Closest alternative**:
  - *Standalone session quality summary*: (a) Deriving session quality from
    `mac_app/session.py` window counts (`s.usable / len(s.windows)`) and
    `Dashboard.elapsed` (lumps warmup, camera loss, missed detections, lost
    frames, quality abstentions, and unavailable waits together, mismeasures
    irregular cadences, and misses pre-window/invalidation events); (b)
    approximating category durations by multiplying frame counts by `1/30` s
    (breaks on irregular USB/Continuity frame spacing and stalls); or (c)
    wiring new custom telemetry fields directly into `app.py` / `capture.py` /
    `decoder.py` or persisting per-frame event logs to SQLite (violates the
    non-persistence privacy boundary and expands app-code surface before the
    accounting rules are proven). Instead, `mac_app/session_quality.py` is a
    pure-stdlib, strictly in-memory integrator over existing Mac capture events
    that enforces the exact seven-category duration partition, freshness/gap
    boundaries (`1.6` s / `0.55` s), multi-run `reading_id` resets, and zero
    retention of frames, IDs, BPM, or timestamps—without modifying app code.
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
- **Decisive test**:
  1. *Read-only UI wiring & session quality summary (completed offline using an
     isolated temporary Python 3.13 venv built strictly from local cached pip
     wheels with `--no-index`, mocked camera/bridge/permissions before
     `Dashboard()` init, `QT_QPA_PLATFORM=offscreen`, MLX Metal `Device(gpu, 0)`,
     no private inputs, no disk writes)*:
     - Full offline public CI + offscreen Qt suite passes **96/96** (`0`
       failures, `0` errors, `0` skips) across `macpulse.test_fixtures` (10/10),
       `mac_app.test_app` (**19/19**, including `SessionQualityUI` 3/3 verifying
       exact monotonic-clock bucket timing across all 7 categories, explicit
       `Unknown cause` rendering without echoing raw unknown strings, Watch
       accuracy vs. capture coverage label separation, `Pause / Stop` retention
       vs. `reset`/`hide`/minimize/`ApplicationHidden`/`ApplicationSuspended`/`close`
       wiping, zero widget/card overlap at `1080×724` and `960×644`, worst-case
       `QFontMetrics` width fit within `508` px, plus `CameraStatusUI` 4/4, `UI`
       6/6, and `Pairing` 6/6), `mac_app.test_receiver` (3/3),
       `mac_app.test_preflight` (18/18), `mac_app.test_camera_status` (13/13),
       `mac_app.test_session_quality` (17/17, also passing on Python 3.9.6), and
       `calibration` (16/16).
     - Offscreen Qt synthetic preview rendered at `1080×724` and inspected
       visually: confirms `Watch accuracy` vs. `Capture coverage (not accuracy)`
       separation, 6-segment stacked bar, explicit `Unknown cause` detail line,
       and zero clipping or widget overlap.
     - Pure-stdlib run (`python3.13 -m unittest mac_app.test_preflight mac_app.test_camera_status mac_app.test_session_quality calibration.test_baseline calibration.test_personal`)
       passes **64/64** (reverse order **48/48**); `compileall -q mac_app macpulse calibration`
       and `swiftc -typecheck -target arm64-apple-macos15.0 mac_app/Camera.swift`
       succeed cleanly.
  2. *Prior sprint offline verification (isolated temporary Python 3.13 venv
     built strictly from local cached pip wheels with `--no-index`, no private
     model files, mocked camera/permissions before `Dashboard()` init,
     `QT_QPA_PLATFORM=offscreen`, MLX Metal `Device(gpu, 0)`)*:
     - Full public CI suite passes **76/76** (`0` failures, `0` errors, `0`
       skips) across `macpulse.test_fixtures` (**10/10**: byte-for-byte
       determinism, valid safetensors + GGUF v3 container structure, independent
       `gguf.GGUFReader` validation, bit-flip/truncation/extension tamper
       rejection, synthetic GGUF-vs-safetensors MLX Metal score parity, AST
       proof that zero production modules import `fixtures` and
       `macpulse/weights.py` exposes no synthetic/env-var bypass, default
       production-loader rejection proofs across `load_weights`, `export`,
       `PulseDecoder`, `capture.run` without opening camera, `v04.load_model`,
       and `RealModelParityTests` separation/spoof rejection),
       `mac_app.test_app` (**16/16**, including `test_decoder_invalidations`,
       `test_freeze_noise_recovery_and_clock`,
       `test_production_loaders_reject_synthetic_fixtures`, `CameraStatusUI`
       4/4 real offscreen PySide6 paint, `UI` 6/6, and `Pairing` 6/6),
       `mac_app.test_receiver` (3/3 real `cryptography` TLS loopback),
       `mac_app.test_preflight` (18/18), `mac_app.test_camera_status` (13/13,
       verified in both forward and reverse order with `test_app` and
       `test_fixtures`), and `calibration` (16/16).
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
       executing or accessing any camera.
  3. *Next on-device gate (not run here)*: On an Apple Silicon Mac (macOS 15+)
     with owner-local frozen `.private/macpulse/model.{safetensors,gguf}`, run
     explicit real-model parity (`python -m macpulse.verify .private/macpulse`
     and `MIRRXOR_REQUIRE_REAL_MODELS=1 python -m unittest mac_app.test_real_model_parity`),
     rebuild `Camera.dylib` and the private `Pulse.app` bundle locally via
     `mac_app/Build.command`, run the packaged Qt suite and `Pulse --check`,
     and verify live macOS TCC behavior plus live coverage display across
     built-in, USB, and Continuity cameras.
- **Limits**:
  - Session quality UI verification uses injected synthetic events, mocked
    cameras/permissions, and offscreen Qt only—it does not run live camera
    hardware or verify real USB/Continuity frame-rate stability or pulse
    accuracy on people.
  - `estimated_dropped_frames` assumes `nominal_fps = 30.0` (matching
    `macpulse/features.py` and `decoder.py`) and is a diagnostic count only;
    cameras natively delivering lower FPS (e.g., 15–24 fps in low light) will
    increment `estimated_dropped_frames` even when `fresh_reading_seconds`
    remains unaffected and exact.
  - Synthetic fixture weights (`w[0]=0.5, w[4]=0.5` analytic spectral selector)
    validate container parsing, MLX Metal execution, ROI resampling, and
    decoder invalidation/freeze/recovery mechanics only—they carry **no**
    trained Pulse v0.4 parameters and do not prove real-model accuracy,
    gate-boundary tie-breaking, or frozen GGUF-vs-safetensors parity (those
    remain separately verified by owner-local `macpulse/verify.py` and
    `mac_app/test_real_model_parity.py`).
  - Offline verification uses synthetic fixtures, injected states, and mocked
    camera/permissions only; it never opens a camera, enumerates hardware,
    triggers `requestAccess`, reads private model weights, distributes model
    files, or rebuilds/signs `.private/Camera.dylib` or `Pulse.app`.
  - Cannot verify live macOS TCC prompt timing, ad hoc code-signing TCC
    identity persistence across rebuilds, physical USB/Continuity frame
    stability, or rPPG accuracy on people.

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
    the camera, microphone, outside network and private folders.
  - The app was not rebuilt or signed. Existing copies have none of these changes.
  - The gate reads a fixed list of seven files, chosen on a branch without
    `camera_status.py` and `preflight.py`. A separate scan of all 17 bundled modules found
    no host paths.
  - `Build.command` does not run `mac_app.test_loop`.
- **Next decision.** Whether to rebuild once on the owner's Mac with the real weights.
  That runs the relocated gate and `Pulse --check` on the real bundle, and allows the
  real-model parity check. Decide at the same time whether the build should run
  `mac_app.test_loop`.
