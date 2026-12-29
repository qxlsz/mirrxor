# MirrXor pulse monitor

From this directory with Node 22, run `npm ci`, `npm test`, then `npm start`. Open [the dashboard](http://127.0.0.1:8080). Try synthetic demo without granting camera access. Demo disables export and pairing. Stop clears both sources, closes the relay and discards the in-memory history. Previously saved files and copied links can remain on the device.

## Vercel Hobby and Upstash Free

Set the Vercel project root to `webapp/`, framework Other, Node 22 or newer. The build copies the pinned QR library into public/. Keep the framework preset at Other (`framework: null`) and the output directory at `public`. Only the six files under `api/*.mjs` are Node functions. The dashboard loads `/dashboard.js` as a browser module. No persistent process or WebSocket service is required.

Configure server-only environment variables before running `vercel deploy` from this directory.

- `PUBLIC_ORIGIN=https://mirrxor.com` must exactly match the canonical HTTPS host without trailing slash or explicit default port. Use a separate exact origin for a preview.
- Set `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` for a dedicated Upstash Free database with write and EVAL access. Alternatively set `KV_REST_API_URL` and `KV_REST_API_TOKEN`. Use the HTTPS REST origin and a write token. The Upstash pair takes priority.

Keep the functions behind the Vercel edge, which must overwrite forwarded client address and protocol headers. Do not expose the development listener. Do not enable request body or authorization logging, analytics on pairing pages or third-party scripts. Check the deployed headers, health route and a synthetic manual roundtrip before real use. GET `/healthz` and `/api/healthz` return HTTP 200 with `{"ok":true,"relay_configured":false}` when Redis credentials are absent. The flag checks configuration syntax only and makes no Redis request.

Use free plans with paid upgrades disabled. Check current Hobby eligibility and provider quotas before use. Each active viewer makes about 40 polls per minute, each manual sender about eight, plus sends and setup. Each valid relay operation uses one Redis REST EVAL with multiple internal commands. Idle dashboards do not poll. Quota exhaustion can interrupt sharing. This is suited to limited private experiments.

A network can create four concurrent rooms, with 128 total. Session and join limits are each 30 per minute per IPv4 or IPv6 /64. Send, poll and stop limits are 720, 600 and 120 respectively. The local server binds only 127.0.0.1 and uses an in-memory store without cloud credentials.

## Pairing

Choose **Pair Watch** and scan the private code within two minutes. For manual entry, scan with the phone camera, open the link in Safari and tap **Connect for manual entry**. If the scanner drops the code, use **Copy private link** on the dashboard and paste the full link into the phone’s `/pair` page. The page clears the private fragment immediately. Reloading requires scanning or pasting again. The existing WebSocket companion needs the [HTTPS migration](PAIRING.md) first. Use the same exact host in WEB_RELAY_HOST without scheme or path. A copied link grants the ability to claim the invite and send either source label. Keep it private and clear clipboard copies.

## Interpreting the display

Align forehead and cheeks with the fixed boxes. The experimental POS (plane orthogonal to skin) estimate uses the last 20 seconds of color changes and updates about once a second. The plot shows the normalized waveform with an adaptive vertical scale. There is no face detection. Movement, lighting and other objects can cause missed or incorrect estimates.

Camera values disappear after 3 seconds without an update or on signal loss. Remote readings expire on screen after 10 seconds. The difference is the absolute difference of the displayed rounded BPM values when the camera window end and a Watch timestamp are within 2 seconds. This assumes synchronized device clocks. The Watch aggregation window may differ. Manual values are excluded. All estimates and comparisons are provisional and unvalidated.

Export CSV saves up to 30 minutes of received readings locally, including delayed samples. Columns contain the source, Unix time in milliseconds (camera window end or sender timestamp), BPM and provisional status. Stop before switching users.

## Synthetic browser check

Install the existing Playwright dependency in `../browser` and its Chromium binary. Run `node dashboard.e2e.mjs` here. Run `node --single-threaded phone.e2e.mjs` for a mobile-sized rendered QR, paste and reused-tab check. The test uses a temporary loopback server, synthetic canvas video, an isolated clipboard stub and an encrypted synthetic sender. Set `PREVIEWS` to an owned output directory for standby and synthetic screenshots. It never requests hardware access.

## Security audit

[The original audit](SECURITY-AUDIT.md) describes the retired WebSocket implementation. Run `npm test` for the current HTTPS regressions. Tests use synthetic inputs and loopback only. The mock REST server executes the in-memory equivalent of the Lua transaction. Live Redis execution, edge routing and Swift integration require separate checks.
