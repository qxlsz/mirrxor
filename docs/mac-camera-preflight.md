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
[`mac_app/test_camera_status.py`](../mac_app/test_camera_status.py), and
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
QT_QPA_PLATFORM=offscreen <venv>/bin/python -m unittest macpulse.test_fixtures mac_app.test_app mac_app.test_pairing mac_app.test_receiver mac_app.test_preflight mac_app.test_camera_status mac_app.test_loop mac_app.test_portability mac_app.test_soak calibration.test_baseline calibration.test_personal calibration.test_consent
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
- **Decisive test**:
  1. *Completed offline (isolated temporary Python 3.13 venv built strictly
     from local cached pip wheels with `--no-index`, no private model files,
     mocked camera/permissions before `Dashboard()` init,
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
  2. *Next on-device gate (not run here)*: On an Apple Silicon Mac (macOS 15+)
     with owner-local frozen `.private/macpulse/model.{safetensors,gguf}`, run
     explicit real-model parity (`python -m macpulse.verify .private/macpulse`
     and `MIRRXOR_REQUIRE_REAL_MODELS=1 python -m unittest mac_app.test_real_model_parity`),
     rebuild `Camera.dylib` and the private `Pulse.app` bundle locally via
     `mac_app/Build.command`, run the packaged Qt suite and `Pulse --check`,
     then verify live macOS TCC behavior: first-run `Permission pending` prompt,
     Deny → System Settings toggle → `Refresh` showing `Restart required` →
     quit & reopen, and Screen Time / MDM `.restricted` (`-3`) handling across
     built-in, USB, and Continuity cameras.
- **Limits**:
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

## Offline soak, GUI stall, and MLX timing record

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
- **Next decision.** Whether to include `mac_app.test_soak` alongside `mac_app.test_loop`
  in `Build.command` before the owner-local private rebuild with real weights, and
  whether dense multi-hour Watch pairing (>10k pairs) warrants incremental `Session`
  statistics caching in a future UI-performance pass.

## Incremental provisional comparison statistics prototype

29 December 2026, `qxlsz/sprint-stats-latency` (based on `f402f62`). Isolated
pure-stdlib prototype and synthetic benchmark
([`experiments/stats_latency/incremental.py`](../experiments/stats_latency/incremental.py),
[`experiments/stats_latency/benchmark.py`](../experiments/stats_latency/benchmark.py),
[`experiments/stats_latency/test_incremental_stats.py`](../experiments/stats_latency/test_incremental_stats.py),
[`experiments/stats_latency/results.json`](../experiments/stats_latency/results.json))
evaluating incremental provisional comparison statistics against the unmodified
production baseline (`mac_app/session.py` + `charts.draw()` pair scans) at dense
12-hour synthetic load. **No changes to calibration semantics or production
integration.**

- **Claim and gap.** In `f402f62`, 12-hour dense 1 Hz Watch pairing (~34k pairs) pushed
  linear `Session.stats()` to `8.38 ms` p50 and full offscreen paint to `25.23 ms` p50
  (`28.8 ms` max), because every paint runs three O(N) passes over `Session.pairs`:
  `Session.stats()`, `max(s.pairs, key=lambda w: w.end)`, and `sum(w.typed for w in s.pairs)`.
  Maintaining incremental statistics looks simple, but provisional Watch pairing has
  non-monotone mutations (delayed out-of-order arrivals, cross-source whole-second
  duplicate cancellation, typed→Watch overwrites on the same window, typed-stamp and
  Watch-stamp conflicts, Watch conflicts falling back to typed pairs, conflicts cancelling
  the highest-`end` pair, and resets/session boundaries) that can silently corrupt counts
  or introduce IEEE-754 floating-point drift on subtraction.
- **Closest alternatives (rivals benchmarked head-to-head):**
  1. **Unmodified baseline (`BaselineFullSession`)**: exact existing `mac_app.session.Session`
     + `charts.draw()` pair scans. Zero code risk, but burns `9.86 ms` p50 / `10.66 ms` p99
     (`11.15 ms` max; `5,961 ms` total CPU over 20 s at 30 Hz paint) at 12-hour depth.
  2. **Lazy dirty-flag cache over full recomputation (`DirtyCacheSession`)**: wraps
     unmodified `Session.pair()`/`stats()` with a boolean dirty flag. Preserves 100%
     baseline arithmetic with ~0 KiB overhead and drops clean-frame p50 to `0.00025 ms`,
     **but fails the tail-latency gate**: under 30 Hz paint + 1 Hz dense Watch arrivals,
     every arrival invalidates the cache so **p99 stays `10.50 ms` (`1.0×` speedup)** and
     post-CSV first read stays `10.57 ms`. **Discarded.**
  3. **Naive float64 incremental sums (`NaiveFloatIncrementalSession`)**: O(1) read/write
     and `+0.12 KiB` memory, **but fails exact equality**: drifts by `2.31e-14` on 12-hour
     dense load MAE, fails post-CSV equality, and drifts by `2.52e-10` under adversarial
     2,000-pair conflict cancellation. **Discarded.**
  4. **Indexed exact incremental (`IndexedExactIncrementalSession`)**: adds an O(N)
     `_pair_index` dict (swap-pop O(1) conflict removal) and a lazy max-heap (amortized
     O(log N) cancel-of-latest recovery) on top of Shewchuk exact sums. Drops mid-session
     conflict latency from `395 µs` → `6.75 µs` and cancel-of-latest + summary from
     `2,128 µs` → `8.0 µs`, **but fails the 5% memory-overhead gate** by adding
     `+6,309 KiB` (`+6.16 MiB`, `+50.65%` of the 12-hour `Session` heap). **Discarded.**
- **Selected prototype (`ExactIncrementalSession`).** Maintains separate Watch and typed
  buckets with Shewchuk adaptive exact floating-point expansion (`ExactSum`, typically
  1–3 non-overlapping float64 partials summed via `math.fsum`, zero rounding loss on add
  or subtract), O(1) `typed_count()`, and a single cached `_latest_pair` pointer that
  recomputes `max(self.pairs)` lazily only when a conflict cancels the single highest-`end`
  pair. Keeps `self.pairs` ordering and `Session` semantics unchanged with O(1) memory.
- **Decisive tests (`experiments/stats_latency/test_incremental_stats.py` & `benchmark.py`):**
  1. *Edge-case & adversarial equality*: delayed out-of-order arrivals and reverse-order
     CSV batches; exact duplicate and whole-second cross-source cancellation; typed→Watch
     overwrites on the same window; typed-stamp conflicts; Watch conflict cancelling the
     last Watch pair and falling back cleanly to typed-only stats; conflict-cancel then
     re-pair of the same window with a new timestamp; cascading cancel-of-latest down to
     empty and insert-while-dirty; stop → post-stop CSV → resume → export byte-for-byte
     parity → `reset()` and fresh-instance session boundaries; and adversarial 2,000-pair
     catastrophic cancellation (where `ExactIncrementalSession` has `0.0` error while
     `NaiveFloatIncrementalSession` drifts by `2.52e-10`).
  2. *50-seed randomized differential fuzzing* (`>50,000` operations across appends,
     abstentions, fresh/delayed Watch, typed, duplicates, whole-second truncations,
     conflicts, CSV `load()`, and mid-stream `reset()`): asserts exact `==` equality of
     return status, `stats()`, `math.fsum` reference, `latest_pair()`, `typed_count()`,
     `len(pairs)`, `disputed`, `overlap`, and `usable` after every step.
  3. *Dense 12-hour latency & memory gate* (`43,200` 1-second windows, `34,560` usable,
     `32,854` pairs, `36` typed, `205` disputed; Python 3.13.18 on `arm64` macOS, peak
     process RSS `78.34 MiB`, pre-declared thresholds: `0` equality errors across all
     scenarios, `≥10×` speedup on both p50 and p99 under 30 Hz paint + 1 Hz arrivals,
     `≤5%` heap overhead, `<20 µs` normal `pair()` p50):

  | Candidate | 30 Hz + 1 Hz p50 | 30 Hz + 1 Hz p99 | 30 Hz + 1 Hz max | 20 s CPU total | 12 h heap Δ | Watch insert p50 | Cancel-latest + read p50 | 12 h / Cancel err | Gate verdict |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
  | `baseline_full` | 9.863 ms | 10.655 ms | 11.151 ms | 5,961.3 ms | 0.00 KiB (`12.165 MiB`) | 6.33 µs | 11,258 µs | 0 / 0 | Baseline |
  | `dirty_cache` | 0.00025 ms | 10.497 ms | 10.614 ms | 209.3 ms | -0.06 KiB (-0.00%) | 5.88 µs | 11,948 µs | 0 / 0 | **Discard** (p99 `1.0×`) |
  | `naive_float_inc` | 0.00054 ms | 0.00067 ms | 0.00083 ms | 0.32 ms | +0.12 KiB (+0.001%) | 6.83 µs | 2,053 µs | `2.3e-14` / `2.5e-10` | **Discard** (drift) |
  | `exact_inc` | **0.00063 ms** | **0.00108 ms** | **0.00175 ms** | **0.38 ms** | **+0.80 KiB (+0.006%)** | **9.88 µs** | **2,128 µs** | **0 / 0** | **Keep prototype** |
  | `indexed_exact_inc` | 0.00063 ms | 0.00129 ms | 0.00367 ms | 0.39 ms | +6,309 KiB (+50.65%) | 10.50 µs | 8.0 µs | 0 / 0 | **Discard** (+50.6% mem) |

  At 12 hours, `ExactIncrementalSession` delivers a **`15,781×` p50** and **`9,829×` p99**
  speedup on the per-paint comparison summary (cutting 20 s of 30 Hz paint-summary CPU
  from `5,961.3 ms` to `0.38 ms`, and post-5,000-row CSV first read from `10.23 ms` to
  `0.0070 ms`) for **`+820 bytes` (`+0.0064%`)** extra heap (`99.91%` reclaimed on
  `reset()`) and `+3.54 µs` on normal Watch inserts (`9.88 µs` vs `6.33 µs`).
- **Reproduce (pure Python 3.13 stdlib, offline, no camera or Qt required):**

  ```sh
  python3.13 -m unittest -v experiments.stats_latency.test_incremental_stats
  python3.13 -m experiments.stats_latency.benchmark --output experiments/stats_latency/results.json
  ```

- **Limits.**
  - Pure-Python synthetic benchmark only; `mac_app/session.py`, `mac_app/charts.py`,
    `mac_app/app.py`, and `calibration/` were intentionally not modified. Projected
    offscreen paint reduction removes only the linear `~10 ms` `Session.pairs` scans
    (leaving the fixed `~14.9 ms` 900-point Qt timeline drawing floor from `f402f62`
    unchanged); live macOS WindowServer/CoreAnimation paint latency was not re-measured.
  - Incremental invariants assume all pair mutations pass through `Session.pair()`,
    `Session.load()`, and `reset()`; external direct mutation of `Session.pairs` or
    `Window.watch` would desynchronize the accumulators (not used by production code,
    but any future integration should document or guard this invariant).
  - On Python 3.13, built-in `sum()` uses compensated summation and matched `ExactSum`
    (`math.fsum`) with `0.0` error across all 50 fuzz seeds and 12-hour runs; on older
    Python `<3.12` (uncompensated `sum()`) or extreme ill-conditioned floats outside
    BPM ranges, `sum()` can differ from exact `math.fsum()` by 1 ULP, where `ExactSum`
    gives the exact IEEE-754 rounded result.
  - Keeping O(1) memory retains O(N) `list.remove(w)` (`~395 µs` mid-session) and a
    one-time lazy `max(self.pairs)` (`~2.1 ms` at 12 h) only when a conflict cancels the
    single highest-`end` pair; adversarial high-frequency conflict storms would require
    the indexed variant at a `+50%` memory cost.
- **Next decision.** Whether to integrate `ExactIncrementalSession` (exposing `stats()`,
  `latest_pair()`, and `typed_count()` on `mac_app/session.py` and consuming them in
  `mac_app/charts.py`) in a dedicated future UI-performance PR alongside `mac_app.test_soak`,
  or defer integration until real multi-hour desk sessions (>10k pairs) are observed in
  practice.
