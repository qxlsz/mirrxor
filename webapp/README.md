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

## LED PWM Flicker Veto V1–V4 Preflight (Preregistration Lock from `923f375`)

Locked in `webapp/README.md` prior to editing any JS/HTML files on `qxlsz/sprint-web-flicker-veto` (atop `origin/main` `19f8449`).

### Unified V1–V4 Decision Rules (`public/flicker_veto.mjs`, zero dependencies)
Exact pure-JS IEEE-754 float64 port of `923f375:experiments/flicker_veto/{dsp.py,veto.py}` using the Stage-2 `UNIFIED_FLOOR_CONFIG` (uniform AC/DC quantization floor `0.0015` nominal / `0.0010` `vfr_danger` across **all three** rules V1–V3, including V1 and V2 bilateral side checks):
- **Step B — Row-aligned patch hygiene (`L1, R1, L2, R2`):** Each patch must satisfy `20.0 <= median_y <= 235.0`, `clipped_frac < 0.05`, `sobel_max_grad <= 25.0`, `skin_frac <= 0.05`, `valid_pixel_count >= 256`, `valid_frame_frac >= 0.85`, `temporal_mad < 8.0`, and 95th-percentile 7-tap reflect-boxcar jump `< 3.0`. Failing patches are discarded; if zero patches pass, `bg_unavailable = true` (fail-open for V1/V2).
- **Rule V4 — Pre-resample VFR danger classifier:** Sets `vfr_danger = true` when overall median frame rate or any 5 s sub-window median frame rate enters the 46 locked aliasing danger bands (100/120/150/180/200/240/300 Hz harmonics plus 50 Hz asymmetric cinema/AE `23.826–24.150 fps`), when `IQR(dt) / median(dt) > 0.03`, or at NTSC `29.970 ± 0.02 fps` when background `[0.10, 0.35] Hz` (`6–21 BPM`) peak-to-median beat SNR exceeds `4.0`.
- **Rule V1 — Row-aligned background spectral peak (`flicker_bg_peak`):** Evaluated on `Y_bg` and `P_bg` (48-sample overlap-add POS) across forehead-aligned (`L1/R1`) and cheek-aligned (`L2/R2`) bands via 3x anti-aliased decimation (`[1,2,3,2,1]/9` to 10 Hz, 200-sample Hann zero-padded to 600). Triggers when `E_bg >= 0.18` (`0.12` VFR), `SNR_bg >= 8.0` (`5.0` VFR), `inband_rms >= 0.0015` (`0.0010` VFR), and (when both `L` and `R` are valid) either `lr_msc >= 0.45` or both sides independently clear `snr >= 4.0` and `inband_rms >= 0.0015` (`0.0010` VFR).
- **Rule V2 — Face-to-background Welch MSC (`flicker_bg_msc`):** 9-segment 4.0 s Hanning Welch coherence (`50%` overlap, 2x `[1,2,1]/4` decimated to 15 Hz, 60-sample segments zero-padded to 900) between face band POS and `Y_bg`/`P_bg` over `f1 ± 3 BPM` and `2*f1 ± 4 BPM`. Triggers when `max_msc >= 0.62` (`0.48` VFR) and `inband_rms >= 0.0015` (`0.0010` VFR), guarded bilaterally when both `L` and `R` are valid (`lr_msc >= 0.45` or both sides clear `msc` and `rms`).
- **Rule V3 — Bidirectional 2D rolling-shutter banding (`flicker_rs_banding`):** 32 vertical non-skin row bins evaluated over `target_bpm ± 3 BPM` and bidirectional spatial frequencies `±f_y` in `[0.5, 12.0]` cycles/frame (`0.5` step for target peak; 12 integer `±f_y` × 16 temporal bins = `384` independent background samples for median). Triggers when `rs_ratio >= 16.0` (`13.5` VFR) and `rs_inband_rms >= 0.0015` (`0.0010` VFR).

### Safe Non-Skin Background Sampling & Non-Intrusive UI Wiring
- **`public/camera.js`:** Samples left/right background strips (`L1, R1` aligned to the forehead ROI rows; `L2, R2` aligned to the cheek ROI rows) strictly outside the tracked face horizontal extent, excluding skin pixels via `skinProbability()` (`public/face_tracker.mjs`) and tracking per-patch hygiene plus 32-bin non-skin vertical luma profiles. If the face fills the frame or side strips are occluded, dark, clipped, or skin-contaminated, sampling fails open (`bg_unavailable = true` and/or `rsAvailable = false`) so clean faces are never dropped when background is occluded.
- **Settings drawer & CSV telemetry (`public/index.html`, `public/session_stats.mjs`, `public/dashboard.js`):** Surfaces a quiet **Ambient flicker** status tile inside `#sessionStatsPanel` and appends `flicker_*` summary rows to exported CSVs, while leaving the Option C Radial Instrument hero untouched, mapping flicker veto reasons to `"lighting"` in `SessionStats` (preserving the exact 11-key `validFeedback` stats contract), and keeping `webapp/api/router.mjs` as the sole Vercel function.

### Preregistered Parity & Regression Gates
1. **Python-vs-JS numerical parity:** `<= 1e-6` max absolute error against `923f375:experiments/flicker_veto/veto.py` across `>= 36` deterministic scenario vectors (`18` scenarios × `2` seeds covering mains/PWM aliasing, KSF `8.1 ms` red phosphor, NTSC/VFR danger, anti-phase rolling shutter, head tilt, `bg_unavailable` V3 rescue, and clean/unilateral-shadow controls).
2. **Classification parity:** `0%` FAR on flicker and contaminated vectors, `0%` FVR on clean pulse vectors.
3. **Unit & E2E verification:** All `100+` existing Node tests plus new `test/flicker_veto.test.mjs` pass serially (`OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1`, peak RSS `< 200 MB`); both Chromium E2E scripts (`dashboard.e2e.mjs` and `phone.e2e.mjs`) pass sequentially with zero console errors; `webapp/api/` contains only `router.mjs`; zero third-party npm dependencies added.
