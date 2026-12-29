# MirrXor HTTPS pairing and WatchReference migration

This replaces the WebSocket transport in `qxlsz/web-watch` at `226a1b3`. That client needs the following changes in `WebRelay.swift` before it can share with this dashboard. Manual entry works in a browser today.

## Invite and clock handling

The dashboard creates a fresh random 32-byte AES key locally. The private QR or copied link has the form `https://HOST/pair#v=1&t=INVITE&k=KEY&e=EXPIRY`. Only the fragment contains the invitation and key. Each is 32 bytes encoded as exactly 43 characters of canonical unpadded base64url. Decode and re-encode both to check the trailing bits. EXPIRY is 13 decimal Unix milliseconds. Require the exact configured HTTPS origin, path, field order and version, without userinfo, query, extra fields or redirects. Never request the full scanned string from the relay. The manual page immediately clears its fragment with replaceState.

In WebPairing.init remove the phone-clock gate `0 < expires.timeIntervalSince(now) <= 125`. A phone six seconds behind Redis would reject a new 120-second invitation. Validate the expiry syntax and use the server's atomic join decision. Never extend the actual invite TTL. After join use a monotonic timer for `min(900000, expiresAt - now)` milliseconds using both values from the response. Keep HealthKit sample eligibility on the phone clock, with sample age in [0, 60) seconds. Do not adjust sample timestamps to match the viewer clock.

## Requests

Use an ephemeral URLSession with cache, cookies, redirects and credential storage disabled. Send the exact HTTPS Origin on every request, including native POSTs. Use fixed paths, no query parameters. POST bodies are uncompressed UTF-8 application/json up to 1024 bytes. GETs have no body. After pairing send both `X-Session-Id: SESSION_ID` and `Authorization: Bearer ROLE_TOKEN`. Do not print requests, headers, responses, QR contents, exceptions containing them, or samples. Keep secrets in memory only.

All successful JSON replies except stopped and health contain `status` (waiting or connected), `seq` (latest accepted integer, initially zero), `now` and `expiresAt` (Unix milliseconds from Redis). Fields below are additional.

| Method and path | Input | Result |
| --- | --- | --- |
| POST /api/session | `{}` | 200 waiting, `sessionId`, `viewerToken`, `invite`. Viewer only. |
| POST /api/join | `{"invite":"INVITE"}` | 200 connected, `sessionId`, `senderToken`. First valid claim wins. |
| POST /api/send | Sender headers and `{"seq":1,"box":"BASE64"}` | 200 with accepted seq. Serialize sends and check acknowledgement before advancing. |
| GET /api/poll | Role headers and optional `X-Cursor` decimal, initially 0 | 200 with `frames` in ascending order after the cursor. Each has seq, box and server arrival time `at` in ms. Sender receives an empty array. A missing, expired or revoked room yields `{"status":"stopped","frames":[]}` for well-formed credentials. |
| POST /api/stop | Either role and `{}` | 204 empty after deletion. |
| GET /api/healthz | No auth | 200 `{"ok":true,"relay_configured":false}` without Redis configuration. The flag becomes true for valid configuration syntax, independent of connectivity. |

HTTP 400 indicates invalid input, 403 origin or proxy rejection, 405 wrong method, 409 sequence conflict, 410 unavailable credentials or room, 429 quota and 503 backend failure. Error bodies contain only a generic error. Stop on errors, ambiguous send acknowledgements or stopped status. Discard pending callbacks and credentials, then require fresh pairing. Do not retry a join or reuse a sequence number.

## Crypto and lifetime

Keep the existing CryptoKit format. Encrypt UTF-8 JSON with exactly `{"bpm":72,"timestampMs":1700000000000,"source":"watch"}`. BPM is finite in [25,250], timestamp is a safe integer and the browser fallback uses source manual. Use AES-256-GCM with raw KEY, fresh 12-byte random nonce per send, 16-byte tag and UTF-8 AAD `v1:INVITE:SEQ` using the original invitation string and decimal sequence starting at 1. Encode AES.GCM.SealedBox.combined (nonce, ciphertext, tag) as standard padded base64, 40–512 characters. The relay checks exact next sequence and role. The viewer authenticates the invitation and sequence during decryption, including when a ring overflow skips older messages.

Send at most five readings per second. Poll every eight seconds on the phone even when idle and every 1.5 seconds on the dashboard. Either side missing for 25 seconds expires the room. Sending also renews sender presence. The hard session deadline is 30 minutes from join. On background, page hide, disconnect or stop, immediately clear live state and POST stop best effort. A peer observes revocation on its next request. Failed network delivery falls back to TTL. The ring retains only the latest 16 encrypted envelopes.

The viewer drops authenticated samples over 60 seconds from local time without breaking pairing. It rejects samples more than five seconds ahead once, keeps delayed samples over ten seconds old out of the live card, and ages accepted readings by monotonic arrival adjusted for queue residence. Sender timestamps remain original in CSV and in the card tooltip. Cross-device end-time comparison still assumes synchronized clocks.

A QR holder can claim an unused invitation and forge either source label. Clipboard managers and scanner history may retain private links. The server observes metadata and ciphertext. Redis receives hashed credentials and network identifiers, timing and ciphertext. TTL and deletion govern active keys, not provider backups. Hosting integrity and correct TLS termination remain essential.
