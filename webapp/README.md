# MirrXor

**Built by Blood**

MirrXor estimates heart rate from changes in skin color in your browser. Start the camera, allow access and wait about 20 seconds for the first estimate. Pair a wearable or import readings to compare them. You can use the camera without a Google account. The estimates are experimental. See the **[MirrXor Privacy Policy](../docs/privacy-policy.md)** for full details on local vs. off-device data, Google OAuth, Apple Health, and deletion controls.

## What stays in this tab

Camera frames stay on your device. MirrXor never records camera video. The dashboard keeps up to 30 minutes of numeric camera and wearable readings in memory while you measure. Stop clears those live readings. **Delayed comparison** in **Settings** separately retains windows for delayed comparison. **Export CSV** saves a file on your device. Your light or dark theme choice is the only thing the dashboard keeps in browser storage (`mx-theme`).

When signed in, open **Settings**. Under **Recorded locally**, turn on **Session summary** before starting the camera. This choice applies immediately in the current tab and sends nothing. Stop keeps the last estimate, a matching Watch reading if available, session duration, sample count and fraction of seconds with estimates. The summary covers up to 30 minutes. It expires 30 minutes after Stop. You can review it without enabling either upload permission.

## What leaves your device

Google sign-in supplies your account identity. Your email identifies the account for feedback and guidance only. A signed one-day session cookie contains your display name, email and opaque account ID. Reports and Studio uploads use that ID. Under **Sent from this device**, choose either permission independently and select **Save choices**. MirrXor saves these settings to your account. Saving sends no readings or clips.

- **Send feedback** sends the reviewed numeric summary, source, optional note and any linked Studio receipt to MirrXor. It excludes raw frames, the full trace and imported files. MirrXor keeps the latest 50 reports and shows your latest feedback, average error for matched reports and any guidance. Leave identifying details out of notes.
- **Upload clip to Studio** sends only the existing MP4, MOV or WebM file you select, up to 100 MiB, directly to Studio. Upload before sending feedback to link the receipt to the current summary. The video bypasses Vercel and Redis.
- Pairing and Oura are separate choices. Pairing sends encrypted readings through the relay. **Compare Oura** sends session times to the proxy to retrieve wearable samples. The local file and paste tools process your data in the tab.

## Revoke or delete

**Discard summary**, turning off local retention, starting another camera session, signing out or leaving the page clears your draft. Use **Clear comparison** for delayed windows. Delete exported files on your device.

Choose **Revoke and delete feedback** and confirm to disable both upload permissions, clear your local summary and delete stored feedback and guidance. Turning off numeric sharing and saving also deletes account reports and guidance. Signing out alone keeps saved account choices and reports. Already issued Studio tokens expire within ten minutes. Ask the Studio operator to delete uploaded clips separately. See the [Studio setup and retention guide](../tools/studio_ingest/README.md).

## Local setup

From this directory with Node 22, run `npm ci`, `npm test`, then `npm start`. Open [the dashboard](http://127.0.0.1:8080). Try synthetic demo without granting camera access. Demo disables export and pairing. Stop clears both sources, closes the relay and discards the in-memory history. Previously saved files and copied links can remain on the device.

## Vercel Hobby and Upstash Free

Set the Vercel project root to `webapp/`, framework Other, Node 22 or newer. The build copies the pinned QR library into public/. Keep the framework preset at Other (`framework: null`) and the output directory at `public`. Vercel routes `/healthz` and all `/api/` requests to one Node function, `api/router.mjs`. Register new endpoints in `lib/router.mjs` so they share that function. Both `/api/session` and `/api/create` create a relay session. The dashboard loads `/dashboard.js` as a browser module. No persistent process or WebSocket service is required.

Configure server-only environment variables before running `vercel deploy` from this directory.

- `PUBLIC_ORIGIN=https://mirrxor.com` must exactly match the canonical HTTPS host without trailing slash or explicit default port. Use a separate exact origin for a preview.
- Set `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` for a dedicated Upstash Free database with write and EVAL access. Alternatively set `KV_REST_API_URL` and `KV_REST_API_TOKEN`. Use the HTTPS REST origin and a write token. The Upstash pair takes priority.

Keep the functions behind the Vercel edge, which must overwrite forwarded client address and protocol headers. Do not expose the development listener. Do not enable request body or authorization logging, analytics on pairing pages or third-party scripts. Check the deployed headers, health route and a synthetic manual roundtrip before real use. GET `/healthz` and `/api/healthz` return HTTP 200 with `{"ok":true,"relay_configured":false}` when Redis credentials are absent. The flag checks configuration syntax only and makes no Redis request.

Use free plans with paid upgrades disabled. Check current Hobby eligibility and provider quotas before use. Each active viewer makes about 40 polls per minute, each manual sender about eight, plus sends and setup. Each valid relay operation uses one Redis REST EVAL with multiple internal commands. Idle dashboards do not poll. Quota exhaustion can interrupt sharing. This is suited to limited private experiments.

A network can create four concurrent rooms, with 128 total. Session and join limits are each 30 per minute per IPv4 or IPv6 /64. Send, poll and stop limits are 720, 600 and 120 respectively. The local server binds only 127.0.0.1 and uses an in-memory store without cloud credentials.

## Pairing

Open **Watch QR**, expand **Native QR pairing**, choose **Pair Watch** and scan the private code within two minutes. For manual entry, scan with the phone camera, open the link in Safari and tap **Connect for manual entry**. If the scanner drops the code, use **Copy private link** on the dashboard and paste the full link into the phone’s `/pair` page. The page clears the private fragment immediately. Reloading requires scanning or pasting again. The existing WebSocket companion needs the [HTTPS migration](PAIRING.md) first. Use the same exact host in WEB_RELAY_HOST without scheme or path. A copied link grants the ability to claim the invite and send either source label. Keep it private and clear clipboard copies.

## Bluetooth HR / Watch BLE (`0x180D`)

In Chrome or Edge over HTTPS (or `localhost` / `127.0.0.1`), open **Watch QR**, expand **Bluetooth HR / Watch BLE (0x180D)** and choose **Connect Bluetooth HR**. The page requests only the standard Bluetooth SIG Heart Rate service (`0x180D`, `0x2A37`, optional `0x2A38`) with zero third-party dependencies, zero external requests and zero cloud relay; all packets stay in tab memory and clear on **Stop**, **Disconnect** or page exit.

- Standard BLE chest straps and armbands stream live ~1 Hz HR directly into the dashboard’s **Watch / Δ** comparison, **Export CSV** and optional **Session summary**.
- Apple Watch broadcast apps that advertise standard `0x180D` HR (verified on watchOS 27.0.1) work as BPM-only sources without an iPhone relay; Apple does not officially support Watch BLE advertising and watchOS updates could change it.
- **Fail-closed HRV:** RMSSD and SDNN remain withheld (`—`) until at least 60 s of clean RR intervals accumulate with at most 10% artifacts. Sensor-contact loss packets (`contactOk === false`) and out-of-range BPM are gated out of live HR, export and HRV; BPM-only devices stream HR without unlocking HRV.
- **Safari / unsupported browsers:** Display a single-line notice directing to the Apple Watch Shortcut QR above.

### Integration Lock (Preregistered)

Locked prior to editing `webapp/public/`:
1. Port `ble_hr_parser.mjs`, `rr_hrv_engine.mjs` and `ble_session_controller.mjs` cleanly from verified commit `5958f55` into `webapp/public/` with zero third-party dependencies and zero external requests.
2. Wire **Bluetooth HR / Watch BLE (0x180D)** inside `#watch`'s collapsible `.more` reference list alongside **Native QR pairing** and **Oura Ring**, preserving the Radial Instrument hero, Light/Dark theme and `webapp/api/router.mjs` as the sole Vercel Hobby function.
3. Gate acceptance on: single-threaded Node unit/mock-GATT suite (`OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1`, peak RAM `< 200 MB`) plus both Chromium E2E scripts (`dashboard.e2e.mjs` and `phone.e2e.mjs`) passing with zero console errors, covering Chrome mock-GATT HR + fail-closed `< 60 s` / `>= 60 s` HRV unlock + contact-loss gating and Safari/unsupported 1-line fallback.

## Interpreting the display

Align forehead and cheeks with the fixed boxes. The experimental POS (plane orthogonal to skin) estimate uses the last 20 seconds of color changes and updates about once a second. The plot shows the normalized waveform with an adaptive vertical scale. There is no face detection. Movement, lighting and other objects can cause missed or incorrect estimates.

Camera values disappear after 3 seconds without an update or on signal loss. Remote readings expire on screen after 10 seconds. The difference is the absolute difference of the displayed rounded BPM values when the camera window end and a Watch timestamp are within 2 seconds. This assumes synchronized device clocks. The Watch aggregation window may differ. Manual values are excluded. All estimates and comparisons are provisional and unvalidated.

Export CSV saves up to 30 minutes of received readings locally, including delayed samples. Columns contain the source, Unix time in milliseconds (camera window end or sender timestamp), BPM and provisional status. Clear any retained comparison and disconnect Oura before switching users.

## Interface

One centered dial holds the camera lens. The reading sits inside the lens while the camera is off and beneath it while your face is in view. Watch pairing, the Mac download and consent choices open from the dock as sheets. The dashboard and `/pair` load one self-hosted font, Questrial (SIL Open Font License 1.1, `public/fonts/OFL.txt`), as the fallback for Century Gothic, so no font request leaves the site.

## Synthetic browser check

Install the existing Playwright dependency in `../browser` and its Chromium binary. Run `node dashboard.e2e.mjs` here. Run `node --single-threaded phone.e2e.mjs` for a mobile-sized rendered QR, paste and reused-tab check. The test uses a temporary loopback server, synthetic canvas video, an isolated clipboard stub and an encrypted synthetic sender. Set `PREVIEWS` to an owned output directory for standby and synthetic screenshots. It never requests hardware access.

## Easy Apple Watch Sync

On **https://mirrxor.com**, open **Watch QR**. Under **1 · First time**, scan the install code once or tap **Install on this iPhone**. Open the downloaded file and tap **Add Shortcut**. If you built the older clipboard shortcut, rename that one **MirrXor Clipboard** first. Allow Health and the connection to mirrxor.com when iOS asks. iOS may require extra confirmations. If the file stays in Downloads, open it from Files.

Each time, under **2 · Scan to send**, choose **Show Apple Watch QR**. Scan and tap the banner, or tap **Run on this iPhone** in the same dashboard tab. Wait for the receipt. If Camera does not offer a banner, use the iPhone button. If Health has no recent samples, check access and wait for the Watch to sync. Manual pairing and local file import remain available. For comparison, scan during a camera session or retain the windows before stopping. The dashboard compares the midpoint of each heart rate interval overlapping the camera session, clipped to its bounds. It shows available blood oxygen separately.

The signed workflow accepts only the exact production HTTPS push URL. Local and preview URLs work for synthetic HTTP tests only. It queries up to 200 samples per type from the last hour. Before sending the request, it captures the iPhone's `Current Date` in ISO 8601 format with milliseconds and UTC offset (`yyyy-MM-dd'T'HH:mm:ss.SSSXXXXX`) and includes it in the `X-MirrXor-Phone-Time` HTTP header and `phoneTime` JSON field. The JSON body contains newline-separated rows in `samples` and optional `oxygen`, each with `start|end|value|unit|source`. The endpoint also accepts heart rate rows as plain text (with an optional `PHONE_TIME|<iso>` line), arrays or individual JSON objects. Poll returns tuples of start and end in Unix milliseconds, bpm or percent, source, `clockSkewMs`, and `clockSkewStatus`.

**Clock-skew check (preregistered contract).** Prior to code changes, the phone-to-server clock-skew contract is locked as follows:
- When a valid `phoneTime` is supplied via `X-MirrXor-Phone-Time`, JSON `phoneTime`, or a `PHONE_TIME|<iso>` line, `/api/shortcut/push` measures `clockSkewMs = serverNowMs - phoneNowMs` at server receipt:
  - `|clockSkewMs| <= 5000` ms → `clockSkewStatus: "ok"`
  - `|clockSkewMs| > 5000` ms → `clockSkewStatus: "warn_skew"`
- When `phoneTime` is omitted (older Shortcut versions), `/api/shortcut/push` remains backward-compatible and `/api/shortcut/poll` reports `clockSkewMs: null` and `clockSkewStatus: "unknown"`.
- Malformed `phoneTime` values fail closed with HTTP `400`.
- `/api/shortcut/poll` exposes `clockSkewMs` and `clockSkewStatus`; when `clockSkewStatus === "warn_skew"`, the Watch QR modal status line displays a quiet plain-English notice without altering the Radial Instrument layout.

**Privacy.** The native companion relay uses end-to-end AES-256-GCM. Shortcut transfers use TLS and are readable by the service and Redis. The QR grants write access. The separate read token stays in the dashboard. Session keys under `mx:sc:` expire after ten minutes, polling drains pending records, and the dashboard sends DELETE to the poll URL on receipt, cancellation, Stop or page exit. Closing the page can interrupt deletion. Keep query strings, bodies, Redis commands and responses out of access logs, traces and analytics. Verify provider redaction before real use. Application code logs none of these. A session accepts up to 500 total samples, ten pushes and 256 KiB per request. IP limits per minute are 10 creations, 30 pushes, 180 polls and 30 deletes.

From `webapp/` on macOS run `sh scripts/sign-shortcut.sh` to regenerate, sign for anyone and verify. Direct signing into this checkout exited 1 with “The file ‘MirrXor-Watch-Sync.shortcut’ couldn’t be saved in the folder ‘shortcuts’.” Staging on the local volume succeeded. Only the signed file belongs under public. The download filename preserves spaces so iOS can match the launch name. Python 3.9+ and macOS archive tools check the signed workflow against the generator output. Signing does not exercise iOS Health permissions, sample units or Camera handoff. Check those on an iPhone after deployment.

## Security audit

[The original audit](SECURITY-AUDIT.md) describes the retired WebSocket implementation. Run `npm test` for the current HTTPS regressions. Tests use synthetic inputs and loopback only. The mock REST server executes the in-memory equivalent of the Lua transaction. Live Redis execution, edge routing and Swift integration require separate checks.

## Delayed comparison

Turn on **Delayed comparison** in **Settings** before stopping. The latest camera run keeps up to 30 minutes of valid windows in tab memory for another 30 minutes, until a new run, Clear comparison or page exit. Demo and QR pairing never start a camera interval. Timestamps use the local wall clock and monotonic clock. A discrepancy over one second between session durations invalidates comparison. Each distinct in-range wearable timestamp uses the nearest midpoint of a containing 20-second window. Results show signed camera minus wearable bpm and the mean across pairs. Treat them as provisional steady-state comparisons. Sparse or unsynchronized sources can have no matches.

- For optional clipboard import follow the dashboard builder for **MirrXor Clipboard**. The launcher carries two UTC lines. Its optional return link contains no measurements. Paste the result in the original tab using the clipboard or Universal Clipboard. Clear clipboard copies. The Shortcut requires Health read permission and prior source sync.
- Local imports support single-source extracts up to 4 MiB and 50,000 samples. Use CSV with timestamp,bpm columns, JSON arrays or Health Connect records with samples containing time and beatsPerMinute, or flat Apple Health XML Record elements. Use Unix seconds or milliseconds or ISO datetimes with offsets. Extract a heart-rate subset from large archives first. Select the source profile manually.
- For Oura register `https://mirrxor.com/api/oura/callback` with the [Oura authorization service](https://cloud.ouraring.com/docs/authentication). Add `OURA_CLIENT_ID` and `OURA_CLIENT_SECRET` to Vercel alongside the origin and Redis variables. Redis needs SET EX NX and GETDEL for five-minute flow seeds. Without credentials the dashboard offers local import. Authorization uses a new tab and only the heartrate scope. Return to the original dashboard. Link status checks the cookie, and comparison detects provider rejection. The access cookie lasts at most 30 minutes. Disconnect clears cookies locally. Revoke provider access separately through Oura.
- The HTTPS Oura proxy receives session bounds and sees Oura responses in memory. It never receives webcam readings or local imports. It requests at most the last 30 minutes and five pages. Keep callback query strings, cookies, request and response bodies and authorization headers out of logs and analytics. OAuth uses top-level redirects, so the existing self-only CSP remains in force.
- Optional `PUBLIC_MAC_DMG_URL` must be a public HTTPS installer URL. Set `PUBLIC_MAC_DMG_SHA256` to its 64-character hex digest. Otherwise the card points to GitHub Releases and labels missing verification information. Installing a helper does not imply a live connection. Link status reflects connected QR relay, Oura cookie or matching local import.
- `GET /api/mac-release` returns this URL and digest with `PUBLIC_MAC_DMG_VERSION` (default `0.4.1`) and `PUBLIC_MAC_DMG_NOTES`. Publish these four values together. The Mac client should skip updates when the URL or digest is missing and verify the downloaded DMG against the exact SHA-256 before offering it.

When the camera signal dips, the dashboard keeps the last valid camera estimate dimmed with its age for up to 60 seconds. This is display only. The difference, the CSV export and delayed comparison use fresh readings alone. The page gives no instruction to stay motionless.

For constrained offline verification, build the QR module with `npm run build`, then run `OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1` and both Chromium scripts sequentially with `node --single-threaded`. In this mode the relay logging test captures the same streams in process. Standard test runs still exercise the isolated server fixture.

## Browser ROI Tracking, Float32 Model Runtime, and Session Stats

- **Automatic face/forehead/cheek ROI tracking (`public/face_tracker.mjs`)**: Runs locally in the browser with zero external CDNs. Uses `window.FaceDetector` when exposed by the browser and falls back to a pure-JS YCbCr/CrCg skin-ellipse detector with neck-pinch head isolation, glasses-band bridging, and temporal luma template smoothing, gracefully returning to centered guides when no face is detected.
- **Browser float32 rPPG runtime (`public/model_runtime.mjs`)**: Defaults to the built-in multi-ROI POS/CHROM baseline with AWB step guarding, and runs exported float32 `v04_ranker` (Pulse v0.4) or `temporal_conv1d` (BloodTorch Conv1D / Norm / Linear / FreqHead) bundles strictly in browser RAM with fail-closed NaN/Inf and optional SHA-256 checks. Convert local `.safetensors` or `.npz` checkpoints with `python3 tools/export_browser_weights.py SRC DEST` (never commit private weights). Load bundles locally in **Settings → MirrXor model**, or configure `PUBLIC_MODEL_URL` (exposed via `/api/model-config` on the same single Vercel router) pointing to same-origin `/models/...` under default `connect-src 'self'`, or an allowlisted Hugging Face raw `.json` URL after opting into that host in `Content-Security-Policy` `connect-src`.
- **Live session stats (`public/session_stats.mjs`)**: Tracks `Fresh / Warm-up / Withheld / Lost` seconds, top withhold cause (`awb step`, `motion`, `outside band`, `weak signal`, `no face`), live SNR, frame rate, evaluation Watch pair count, provisional MAE/bias, and active model name. Surfaced via the clickable stats pill below the waveform, the expandable **Session stats** panel in Settings, exported CSV summaries, and consented `POST /api/feedback/report` payloads.

## 20 s POS Gate Starvation Diagnosis and Preregistration (`25bc13c` → `42749b4`)

### Root cause
`25bc13c:experiments/short_window/README.md` found that the browser 20 s POS gate (originally in `public/camera.js`, refactored unchanged into `ModelRuntime._estimateBuiltinPosChrom()` in `public/model_runtime.mjs` at `42749b4`, invoked by `camera.js` on every 20 s resampled window) starved clean synthetic faces (`2/258` windows in `25bc13c`; `2/40 = 5.0%` on realistic `still` RGB windows and `0/30 = 0.0%` on rendered face ovals through `startCamera()`).

The exact mathematical cause is an **unscaled single-bin concentration threshold applied to both 20 s and 10 s Hann windows**:
- `peakOf(wave, hann)` evaluates an 1800-pt FFT at 30 Hz (1 BPM bin spacing over 30–210 BPM) and requires `best >= 0.09 * total` and `best >= 1.6 * rival` (`|k - bestK| > 10`) on the 20 s pooled wave (`HANN_600`), **both** 10 s halves (`HANN_300`), and at least 2 of 3 individual 20 s ROIs.
- A Hann window of duration $T$ seconds has Equivalent Noise Bandwidth $\text{ENBW} = 90/T\text{ BPM}$ and main-lobe null-to-null half-width $120/T\text{ BPM}$. A noiseless steady sinusoid peaks at single-bin share **0.221** for $T = 20\text{ s}$ and only **0.110** for $T = 10\text{ s}$.
- Requiring `0.09` in a single 1 BPM bin on each 10 s half demands $0.09 / 0.110 = 81.8\%$ of a pure tone's power in one bin. Normal respiratory sinus arrhythmia (±1–4 BPM HRV), half-integer BPM scalloping, harmonics, and modest sensor/colour drift spread the 10 s single-bin peak to `0.044–0.085`, causing `35/38` clean-face rejections at the half-window check. In addition, the fixed `±10 BPM` rival exclusion radius is narrower than the 10 s Hann main-lobe half-width (`12 BPM`).

### Locked fix (before editing runtime code)
Replace only the unscaled single-bin concentration test in `ModelRuntime._estimateBuiltinPosChrom()` (`public/model_runtime.mjs`) with a **Hann-scaled main-lobe local power share** (`local = sum(p[bestK - halfW .. bestK + halfW])` over `30..210` BPM, with `halfW = 3 BPM` for 20 s `HANN_600` and `halfW = 6 BPM` for 10 s `HANN_300`, and rival exclusion radius `10 BPM` for 20 s / `14 BPM` for 10 s):
- **Full 20 s pooled wave (`HANN_600`, `±3 BPM`, rival `> 10 BPM`)**: `local >= 0.30 * total`, `best >= 1.6 * rival`, peak `bpm` in `[55, 165]` (outer search `30..210` preserved for `outside_band`).
- **Ambient background flicker guard (`HANN_600`, `±3 BPM`, rival `> 10 BPM`)**: when `std(background) > 0.1`, reject as `lighting` if background peak (`local >= 0.25 * total`, `best >= 1.4 * rival`) is within `±5 BPM` of `bpm`.
- **Half-window stationarity (`HANN_300`, `±6 BPM`, rival `> 14 BPM`)**: both 10 s halves must pass `local >= 0.32 * total`, `best >= 1.4 * rival`, and stay within `±6 BPM` of `bpm`.
- **Multi-ROI consensus (`HANN_600`, `±3 BPM`, rival `> 10 BPM`)**: at least 2 of 3 ROIs must pass `local >= 0.24 * total`, `best >= 1.4 * rival`, and stay within `±5 BPM` of `bpm`.

All existing safety guards remain unchanged: 20 s warm-up, `amp` in `[0.0001, 0.04]` and `amp >= 0.65 * meanRegAmp`, `detectBuiltinAwbStep()`, `camera.js` replay/static hash (`loop`), clock-drift guard, and hard resets on `no_face`, `multiple_faces`, `motion`, or single-frame RGB jumps `> 20`.

### Preregistered acceptance gates (held-out seeds `>= 5000`)
- **Clean-face yield**: `>= 80%` accepted windows on held-out realistic synthetic webcam faces (`still` with natural HRV ±1–4 BPM, slow drift, realistic skin-pulse amplitude, and sensor/colour noise) with MAE `<= 2.0 BPM` and `0%` errors `> 5 BPM`, plus `>= 80%` end-to-end reading yield on realistic rendered face ovals via `startCamera()`.
- **Adversarial decoy false accepts (`0%`)**: `0%` accepted on pure white noise, static-photo codec noise, correlated AR(1) coloured noise, in-band broadband noise, periodic ambient flicker, periodic AWB hunting, heavy motion, static frame / replay loop, flat, out-of-band (`39`/`186` BPM), mid-window frequency change (`60 → 120` BPM), equal-amplitude ambiguous (`60 + 120` BPM), and clock drift.
- **Regression & browser checks**: all 84+ unit tests pass under `OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1`, and both Chromium E2E scripts (`dashboard.e2e.mjs` and `phone.e2e.mjs`) pass with zero console errors.

### Held-out verification results (seeds `5000+` / `6000+`)
- **Clean synthetic faces (`ModelRuntime._estimateBuiltinPosChrom`)**: `still` `56/60` (**93.3%**, MAE `0.31 BPM`, `0` errors `> 5 BPM`, up from `5.0%` baseline); `breathing` `24/30` (**80.0%**, MAE `0.34 BPM`, `0` errors `> 5 BPM`); `restless` `27/30` (**90.0%**, MAE `0.57 BPM`, `0` errors `> 5 BPM`).
- **End-to-end rendered face ovals (`startCamera()`)**: `>= 80%` reading yield across 5 held-out 25 s sessions (`6000–6004`, up from `0/30 = 0.0%` baseline), MAE `<= 2.0 BPM`.
- **Adversarial decoys**: `0/280` (**0.0%**) false accepts across `n_noise`, `n_photo`, `n_coloured`, `n_bandpass_noise`, `n_flicker`, `n_hunting`, and `heavy_motion` (40 held-out seeds each), plus `0` false accepts on `startCamera()` static-photo (`loop`), heavy head motion (`motion`), pure noise, ambient flicker, flat, out-of-band (`39`/`186` BPM), changing (`60 → 120` BPM), ambiguous (`60 + 120` BPM), and clock-drift tests.
- **Verification**: `88/88` unit tests pass under `OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1`; `phone.e2e.mjs` and `dashboard.e2e.mjs` pass in Chromium with zero console errors.

## Built-in Negative-Control Hardening, AWB Parity & RGB Bounds Lock (`19f8449`)

### Diagnostic reproduction on `origin/main` (`19f8449`)
Reproducing the 13,000-control audit suite (`b6e6284` `physics_sim.py` `ALL_NEGATIVES`, seeds `91000..91999`, 1,000/family) against `ModelRuntime._estimateBuiltinPosChrom()` on `19f8449` yields **603 / 13,000 (4.64%)** false accepts:
- `neg_periodic_illum`: **496 / 1,000** (slight ±8% tint around `[1, 1, 1]` escapes POS cancellation when `S1` and `S2` share sign)
- `neg_phase_jump_bvp`: **95 / 1,000** (random 1–2 s phase jumps occasionally align in 10 s Hann halves without checking shorter-scale phase continuity)
- `neg_ar2_narrow_noise`: **10 / 1,000** (narrowband independent-channel AR(2) noise)
- `neg_illum_shared_band`: **2 / 1,000** (bandlimited tinted illumination)
- All other 9 families (`neg_flat`, `neg_white_indep`, `neg_white_mix50`, `neg_oob_36_39_186`, `neg_smix30`, `neg_smix50`, `neg_smix60`, `neg_block_shuffle_pulse`, `neg_roi_phase_scrambled`): **0 / 9,000**

Additionally, on `b6e6284` flicker probes, `19f8449` yields `0/720` on `N1a` (white/blue flicker, no pulse), `31 right / 0 wrong` on `N1c` (267 real held-out face windows with weak white flicker), `164/180` FA on `N1d` (red accent flicker), and `14/100` FA on `N1e` (site red halo).

### Locked repair (prior to editing `model_runtime.mjs`)
1. **AWB parity (`cc08cc9`)**: Fold in `detectAwbStep(rgb)` on the `temporal_conv1d` path (eliminating the 6/32 parity gap against `macpulse/features.py::detect_awb_step`), export `computeAwbStepMetrics(rgb)`, and add `webapp/test/awb_parity.test.mjs`. Preserve `detectBuiltinAwbStep(rgb)` on the built-in POS/CHROM path.
2. **Camera `0–255` RGB bounds guard**: Reject any scalar `< 0` or `> 255` (in addition to non-finite / non-numeric values) in `isValidRgbWindow(rgb)` so `ModelRuntime.estimate()` fails closed (`reason: "non_finite_input"`) across `pos_chrom`, `v04_ranker`, and `temporal_conv1d`.
3. **Narrowband Beer-Lambert chromatic signature gate (`_estimateBuiltinPosChrom`, `reason: "lighting"`)**: Evaluate the Hann-windowed normalized mean-ROI RGB DFT vector `[Z_R, Z_G, Z_B]` summed in power over `bpm ± 2 BPM` (`[max(30, bpm - 2), min(210, bpm + 2)]`). Reject if `P_tot <= 0`, achromatic illumination fraction `P_illum > 0.95 * P_tot` (where `P_illum = sum(|Z_R + Z_G + Z_B|^2 / 3)`), green-over-red power `P_G < 1.69 * P_R` (`|Z_G|/|Z_R| < 1.30`, multiplication-only so pure-green synthetic fixtures pass), or green share `P_G < 0.42 * P_tot`.
4. **Zero-overlap 2-second sliding phase coherence gate (`_estimateBuiltinPosChrom`, `reason: "unstable"`)**: Parabolically refine `bpm` on log-power (`±0.5 BPM`), demodulate the pooled POS wave across 19 Hann-windowed 2.0 s (`L = 60`) blocks at 1.0 s step (`step = 30`), and require energy-normalized zero-overlap lag-2 coherence `Re(sum(z[m+2] * conj(z[m]))) / (0.5 * sum(|z[m+2]|^2 + |z[m]|^2)) >= 0.55`.

### Preregistered pass gates on fresh disjoint unseen seeds
- **13,000-control negative suite** (`physics_sim.py` `ALL_NEGATIVES`, unseen seeds `191000..191999`, disjoint from `91000..91999`): total FA `<= 20 / 13,000` (`<= 0.15%`), with `0 / 1,000` on `neg_periodic_illum`, `neg_illum_shared_band`, `neg_flat`, `neg_white_indep`, `neg_white_mix50`, `neg_oob_36_39_186`, `neg_smix30`, `neg_smix50`, `neg_smix60`, `neg_block_shuffle_pulse`, `neg_roi_phase_scrambled`, and `<= 2 / 1,000` on `neg_ar2_narrow_noise`.
- **Flicker & bounds probes** (unseen synthetic seeds `1000+` for `N1a`/`N1d`/`N1e`, cached `HELD_OUT` for `N1c`): `0/720` FA on `N1a` (white/blue), `0/180` FA on `N1d` (red accent), `0/100` FA on `N1e` (site red halo), `>= 31 right / 0 wrong` on `N1c` (real faces + weak white flicker), and `0` readings on out-of-range (`< 0` or `> 255`) RGB inputs across all architectures.
- **Clean-face yield** (unseen seeds `15000..15059` `still`, `15100..15129` `breathing`, `15200..15229` `restless`, plus `ff241d9` `5000..5229`): `still >= 85%` (MAE `<= 1.0 BPM`, `0` errors `> 5 BPM`), `breathing >= 75%` (`0` errors `> 5 BPM`), `restless >= 80%` (`0` errors `> 5 BPM`).
- **Verification**: Full single-threaded `webapp/test/` Node suite (`110+` tests, peak RSS `< 200 MB`), sequential Chromium `dashboard.e2e.mjs` and `phone.e2e.mjs` with zero console errors, and `webapp/api/` containing strictly `router.mjs`.

### Unseen-seed verification results
- **13,000 negative controls (`physics_sim.py` `ALL_NEGATIVES`)**: diagnostic `b6e6284` seeds (`91000..91999`) dropped from **603 / 13,000 (4.64%)** to **13 / 13,000 (0.10%)** (`0/1,000` on 12 of 13 families, `13/1,000` on `neg_phase_jump_bvp`); fresh disjoint unseen seeds (`191000..191999`) achieved **8 / 13,000 (0.06%)** (`0/1,000` on 11 of 13 families including `neg_periodic_illum`, `neg_illum_shared_band`, `neg_smix30/50/60`, `neg_block_shuffle_pulse`, and `neg_roi_phase_scrambled`; `2/1,000` on `neg_ar2_narrow_noise`; `6/1,000` on `neg_phase_jump_bvp`).
- **Flicker & RGB bounds probes**: unseen `N1a` white/blue no-pulse `0/720` FA, unseen `N1b` pulse + white/blue `354 right / 0 wrong` (of 360), unseen `N1d` red accent `0/180` FA (down from `164/180`), unseen `N1e` site red halo `0/100` FA (down from `14/100`), cached real-face `N1c` + weak white flicker `31 right / 0 wrong` (of 267, matching baseline), and `0` readings on `< 0` / `> 255` RGB across `pos_chrom`, `v04_ranker`, and `temporal_conv1d`.
- **Clean-face yield**: unseen seeds (`15000+`) achieved `still` `55/60` (**91.7%**, MAE `0.31 BPM`, `0` errors `> 5 BPM`), `breathing` `27/30` (**90.0%**, MAE `0.36 BPM`, `0` errors `> 5 BPM`), `restless` `27/30` (**90.0%**, MAE `0.43 BPM`, `0` errors `> 5 BPM`); `ff241d9` held-out seeds (`5000+`) achieved `still` `56/60` (**93.3%**, MAE `0.31 BPM`), `breathing` `24/30` (**80.0%**), `restless` `24/30` (**80.0%**), `0` errors `> 5 BPM`.
- **Test suites & E2E**: `110/110` Node tests pass (including `32/32` Python-vs-Node `temporal_conv1d` AWB parity and `builtin_controls.test.mjs`), both sequential Chromium E2Es (`phone.e2e.mjs` and `dashboard.e2e.mjs`) pass with zero console errors, and `webapp/api/` contains strictly `router.mjs`.

## Studio Consent-Withdrawal Durable Queue Lock

Locked prior to editing any JS files on branch `qxlsz/sprint-web-studio-revoke` (atop `origin/main` `462a672`, porting `webapp/lib/studio_revoke.mjs` from `e74911e`):

### 1. Revocation Propagation Trigger
- Triggered inside `webapp/lib/account.mjs` on authenticated `POST /api/feedback/consent` and `POST /api/auth/google/consent` whenever consent is withdrawn:
  - Full withdrawal (`!numericTraceOptIn && !replayVideoOptIn`), OR
  - Partial withdrawal where either `replayVideoOptIn` or `numericTraceOptIn` transitions from `true` to `false`.
- Local consent state and stored feedback/guidance (`mx:user:<sub>`, `mx:fb:<sub>`, `mx:guidance:<sub>`) are deleted atomically first, then Studio revocation is propagated if configured.
- Studio revoke endpoint resolution (`studioRevokeURL(env, { allowLoopbackHttp })`):
  - If `STUDIO_INGEST_REVOKE_URL` is set, require exact `https://<host>/revoke` (or loopback `http://` only when `allowLoopbackHttp: true` in tests) and `STUDIO_INGEST_SHARED_SECRET` length `>= 32`; if explicitly set but invalid/malformed, fail closed (`503`) without falling back.
  - Otherwise, if `STUDIO_INGEST_URL` is set (`https://<host>/ingest` + `>= 32`-char secret), derive `<origin>/revoke` matching `e74911e`.
  - If neither is set, local revocation completes normally (`200`) with `studioRevocation: { status: "unconfigured" }`.

### 2. Wire Contract & Idempotency Key (Matching `e74911e`)
- `POST <revokeUrl>` with:
  - `Authorization: Bearer <token>` where `<token>` is a freshly minted `<= 30 s` HMAC-SHA256 `"studio-revoke"` bearer (`sign(STUDIO_INGEST_SHARED_SECRET, "studio-revoke", { sub }, 30)`), matching `e74911e:tools/studio_ingest/server.mjs` `verify(secret, "studio-revoke", bearer, 30)`.
  - `Idempotency-Key: <hex64>` computed deterministically as `sha256("mirrxor/studio-revoke/v1:" + sub + ":" + Math.floor(revokedAt) + ":" + (ingestId || "*"))`.
  - `Content-Type: application/json` and optional `Origin: PUBLIC_ORIGIN` (when `https://`).
  - Strict JSON body `{ revokedAt }` (plus optional 32-hex `ingestId` only when present), with no extra keys so `e74911e`'s strict `server.mjs` schema accepts it verbatim.
- Immediate delivery performs bounded fast attempts (`maxAttempts: 2`, short delay) within the request timeout:
  - HTTP `2xx` confirms immediately (`200`, `studioRevocation.status === "confirmed"`, zero queue writes).
  - Transient failures (`ECONNREFUSED` / network error / timeout / `408` / `429` / `5xx`) fail closed into the durable retry queue and return `202` (`studioRevocation.status === "queued"`). If enqueueing itself fails, return `503`.
  - Non-retryable `4xx` (`400..499` excluding `408`/`429`) are recorded in the dead-letter queue and return `502` (`studioRevocation.status === "dead_lettered"`).

### 3. Durable Upstash Redis Retry Queue Schema, Backoff & Authenticated Drain Route
- **Store selection:** Uses Upstash Redis REST (`UPSTASH_REDIS_REST_*` or `KV_REST_API_*`) via atomic `EVAL` Lua scripts when configured; gracefully falls back to an atomic in-memory counterpart in local/test runs when Redis env vars are unset.
- **Redis keys** (zero tokens, secrets, cookies, raw OAuth IDs, names, or user emails ever stored):
  - `mx:studio:revoke:due` (ZSET): member = `idempotencyKey`, score = `nextAttemptAt` (Unix seconds); bounded capacity (`10,000`, fails closed when full).
  - `mx:studio:revoke:items` (HASH): field = `idempotencyKey`, value = sanitized JSON `{ idempotencyKey, sub, revokedAt, ingestId, attempts, maxAttempts, nextAttemptAt, createdAt, lastAttemptAt, lastStatus, lastError }` where `sub` is the opaque SHA-256 account hash and `lastError` is a short safe code.
  - `mx:studio:revoke:dlq` (HASH): field = `idempotencyKey`, value = sanitized JSON plus `deadLetteredAt` and `reason` (`"max_attempts_exhausted"` or `"non_retryable_4xx"`).
- **Bounded exponential backoff & lease:**
  - Claiming due items (`score <= nowSec`, up to `maxBatch <= 50`) atomically advances each claimed item's score to `nowSec + 60` (60 s lease) for crash-safe at-least-once delivery.
  - Exponential backoff on retryable failures: `min(maxBackoffSec, baseBackoffSec * 2^(attempts - 1))` (default `baseBackoffSec = 30`, `maxBackoffSec = 3600`, `maxAttempts = 12`), moving exhausted items to `mx:studio:revoke:dlq`.
- **Drain endpoint (inside existing single `webapp/api/router.mjs`):**
  - `POST /api/studio/revoke/drain` registered in `webapp/lib/router.mjs` (zero new files in `webapp/api/`).
  - Rejects non-POST (`405`), query strings (`400`), untrusted host/proto or cross-site/origin mismatch (`403`), and missing/invalid `Authorization: Bearer <secret>` (`401`) checked via constant-time SHA-256 `timingSafeEqual` against `STUDIO_REVOKE_DRAIN_SECRET || CRON_SECRET` (`>= 32` chars; `503` if unconfigured).
  - Returns aggregate counts only (`{ ok, claimed, delivered, requeued, deadLettered, remaining, deadLetterCount }`).

### 4. Preregistered Verification Gates
- **Live loopback failure & recovery test**: mock `studio_ingest` returning `503` and real `ECONNREFUSED` (closed loopback port) during consent withdrawal -> verifies durable queue enqueue (both Upstash Redis REST mock and in-memory fallback) -> Studio comes back online -> authenticated `POST /api/studio/revoke/drain` delivers withdrawal idempotently with a fresh `<= 30 s` `"studio-revoke"` bearer token and matching `Idempotency-Key`, verifies Studio accepts it, and clears the queue (`remaining: 0`).
- **Backoff, dead-letter & auth gates**: exponential backoff scheduling (`nextAttemptAt`), dead-letter transition after `maxAttempts` or non-retryable `4xx`, invalid/missing drain secret refused (`401`), untrusted host/cross-origin refused (`403`), unconfigured secret refused (`503`), malformed `STUDIO_INGEST_REVOKE_URL` fails closed (`503`).
- **Zero-leak gate**: assert zero bearer tokens, shared secrets, Redis tokens, session cookies, or user emails appear in Redis commands, queue records, DLQ records, HTTP responses, or stdout/stderr.
- **Full regression & invariant gates**: all existing `110+` Node tests plus new `webapp/test/studio_revoke.test.mjs` pass single-threaded (`--test-concurrency=1`, peak RSS `< 200 MB`); both sequential Chromium E2Es (`phone.e2e.mjs` and `dashboard.e2e.mjs`) pass with zero console errors; `webapp/api/` contains strictly `router.mjs`; zero new npm dependencies; `webapp/public/model_runtime.mjs` and `bench/` untouched.
