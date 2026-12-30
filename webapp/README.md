# MirrXor

**Built by Blood**

MirrXor estimates heart rate from changes in skin color in your browser. Start the camera, allow access and wait about 20 seconds for the first estimate. Pair a wearable or import readings to compare them. You can use the camera without a Google account. The estimates are experimental.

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

The signed workflow accepts only the exact production HTTPS push URL. Local and preview URLs work for synthetic HTTP tests only. It queries up to 200 samples per type from the last hour. The JSON body contains newline-separated rows in `samples` and optional `oxygen`, each with `start|end|value|unit|source`. The endpoint also accepts heart rate rows as plain text, arrays or individual JSON objects. Poll returns tuples of start and end in Unix milliseconds, bpm or percent, and source.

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
