# Ephemeral pairing

Run `npm ci`, `npm test` and `npm start` in webapp with Node 22. The default listener is http://127.0.0.1:8080. Loopback QR links work on the same host only. For a physical phone use a trusted HTTPS origin shared with the companion app.

Build with the webapp Docker context. Run one machine and one process behind Fly Proxy, require HTTPS at the edge and set PUBLIC_ORIGIN to the exact HTTPS origin without a trailing slash. Keep the internal HTTP listener private. The server checks Host, Origin and X-Forwarded-Proto and uses Fly-Client-IP for throttling. GET /healthz on port 8080 is available to internal health checks. Restarts discard all sessions.

## Version 1

The QR encodes `https://HOST/pair#v=1&t=<token>&k=<key>&e=<expiryUnixMs>`. The token and key each 32 random bytes base64url unpadded. Allow only exact trusted HTTPS origin or debug http://localhost:8080 or http://127.0.0.1:8080.

Same origin wss (debug ws) /relay with Origin header exact HTTP(S) origin.

Text JSON {"type":"join","token":"..."} then wait {"type":"connected","expiresAt":unixMs} then {"type":"reading","seq":1,"box":"..."} seq increments by 1.

The box uses standard padded base64 of CryptoKit AES.GCM combined random 12-byte nonce + ciphertext + 16-byte tag, raw key k AES256, AAD UTF8 "v1:<token>:<seq>" decimal, plaintext UTF8 JSON {"bpm":72,"timestampMs":unixMs,"source":"watch"} bpm 25..250 finite, timestamp integer within 60s.

Send <=5/s. Close socket to revoke. QR expires 120s after creation, connected expires 30 minutes from join. 4001 expired, 4003 invalid, 1000 closed.

Dashboard sends {"type":"create"} gets {"type":"waiting","token":"...","expiresAt":unixMs} and connected then readings.

The browser generates the encryption key and QR locally. The relay sees the token during the handshake and then sequence numbers, timing, sizes and ciphertext. It keeps session state in memory and has no payload logging or persistence. Maximum 128 waiting or connected sessions, 30 upgrades per IP per minute, 12 incoming messages per socket per second and 1024 bytes per message. An unused or already consumed token is never sufficient to decrypt readings.

Treat the entire QR and any copied link as private. Clipboard history and scanner apps may retain links. The first sender to claim the invitation wins. Disconnect and generate a fresh code if an unexpected device connects. A source label is a sender assertion and provides no proof of device identity. Watch values are provisional. The browser fallback requires explicit connection and sends source `manual` only.

## Security audit

See [SECURITY-AUDIT.md](SECURITY-AUDIT.md) for the independent offline security, privacy, and pairing-protocol audit (verified invariants, reproduced defects, Swift client contract cross-check, and deployment-gating criteria).
