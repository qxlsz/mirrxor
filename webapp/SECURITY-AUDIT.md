# MirrXor Web Relay & Dashboard Security, Privacy & Pairing Protocol Audit

- **Audit target:** `origin/qxlsz/web-dashboard` at commit `833cd33` (integrating `8476dec` and `69175ae`)
- **Swift client cross-check (read-only):** `origin/qxlsz/web-watch` at commit `226a1b3` (`watch_reference/WebRelay.swift`, `Relay.swift`, `WatchReference.swift`, `PhoneInfo.plist`, `Tests/Web/Interop.swift`, `Tests/Web/interop.mjs`, `README.md`)
- **Mode:** Strictly offline, local loopback (`127.0.0.1`) only; no external network traffic, no Fly deployment, no Docker, no participant data, no physical cameras.
- **Branch discipline:** Audit-only branch (`qxlsz/sprint-web-relay-audit`). Production code under `webapp/server.mjs` and `webapp/public/` is **not modified** so every defect and reproducing test remains cleanly verifiable against `833cd33`. Hardening fixes belong in a separate follow-up PR.

---

## 1. Pre-Registered Audit Plan (Locked Before Running Probes)

Following the research-value-loop methodology, the attack vectors, security/privacy invariants, pass/fail thresholds, and source-based predictions below are locked prior to executing the independent audit suite (`webapp/test/security-audit.test.mjs`).

### 1.1 Claim, Threat Model & Scope

MirrXor's web relay (`webapp/server.mjs`) and browser dashboard (`webapp/public/{app,pair,manual,camera}.js`) claim:
1. **Zero-plaintext / zero-token relay logging & persistence:** Session state stays strictly in memory; the relay never logs tokens, keys, session IDs, or biometric readings to stdout, stderr, `/healthz`, or HTTP error responses.
2. **End-to-end encrypted, single-use ephemeral pairing:** 256-bit random token `t` and 256-bit AES-256-GCM key `k` carried in the URL fragment; first sender wins; per-frame AAD (`v1:<token>:<seq>`) and monotonic `seq` prevent replay and cross-session transplant.
3. **Origin, TLS-proxy, CSP & abuse boundaries:** Exact `PUBLIC_ORIGIN` / `Host` / `Origin` / `X-Forwarded-Proto` enforcement, strict CSP, no CORS exposure, no static path traversal, bounded message size (`1024` B), no WebSocket compression, bounded capacity (`128` sessions), and upgrade/frame rate limits (`30/min/IP`, `12/s/socket`).
4. **Prompt teardown & stale-reading suppression:** Expiry (`120s` invite / `30m` session), immediate stop/disconnect cleanup, no stale Watch values displayed after disconnect, and safe handling of phone-vs-laptop clock skew.
5. **Wire-contract consistency with iOS `WatchReference` (`origin/qxlsz/web-watch` `226a1b3`).**

### 1.2 Independent Attack Vectors

| ID | Category | Attack Vector / Probe |
|---|---|---|
| **V1** | Zero-Leak Logging & Surface | Spawn `server.mjs` in a child process; exercise full create/join/reading, malformed JSON, binary frames, oversized frames, rate-limit trips, invalid HTTP methods, untrusted hosts, path traversal, and `/healthz`; assert 0 bytes on stdout/stderr and zero token/key/BPM/internal leaks in any HTTP body or header. |
| **V2** | Single-Use Join Race | Fire 20 simultaneous `join` frames from 20 concurrent WebSockets for one valid token; assert strictly 1 `connected` winner and 19 `4003` rejections. |
| **V3** | Crypto Integrity, Replay & Transplant | Test (a) frame replay (same `seq`), skipped `seq`, `seq=0`/`-1`/`"1"`/`1.5`; (b) cross-session ciphertext transplant (same key/different token, different key/same token); (c) nonce/IV/tag/ciphertext bit-flips; (d) plaintext JSON or non-canonical base64 inside `box`; (e) extra JSON keys, `__proto__` keys, invalid `source`/`bpm`/`timestampMs` types inside decrypted JSON. |
| **V4** | Malformed, Oversized & Compression Abuse | Test single-frame `>1024` B, multi-frame fragmented message `>1024` B, `box.length < 40` / `> 512`, binary frames, `permessage-deflate` negotiation offer, invalid upgrade without `Sec-WebSocket-Key`, viewer sending frames, second `join` after connect, and unsolicited WebSocket `pong` frame flood. |
| **V5** | Origin, CORS, CSP, Host & Proxy Spoofing | Test `PUBLIC_ORIGIN` startup validation matrix (`http://`, trailing `/`, `:443`, uppercase, path, userinfo, empty in prod); `Host` spoofing and CSP header-injection attempts; `X-Forwarded-Proto` bypasses; `Origin` spoofing (`null`, uppercase, suffix domain, missing); HTTP methods (`POST`/`PUT`/`DELETE`/`OPTIONS`) & absence of `Access-Control-Allow-Origin`; `sirv` path traversal (`/../server.mjs`, `/%2e%2e/server.mjs`, `/..%2fpackage.json`, `/.dockerignore`) and `Cache-Control: no-store` preservation; defense-in-depth headers (`HSTS`, `Permissions-Policy`, `COOP`, `X-Frame-Options`). |
| **V6** | Rate-Limit, Capacity & Memory Exhaustion | Test (a) single-IP global capacity exhaustion via paired 30-min sessions while staying under 30 upgrades/min; (b) `Fly-Client-IP` spoofing / IPv6 `/64` rotation against the 4,096-IP `attempts` map causing global new-user lockout; (c) slow-reader backpressure (`viewer.bufferedAmount > 8192`) revoking session instead of unbounded RAM growth; (d) idle post-upgrade sockets (`hello` 5s timeout) and missing HTTP server connection/timeout bounds. |
| **V7** | Teardown, Expiry Boundary & Stale Suppression | Test (a) unclaimed invite expiry (`4001`) & active session expiry (`4001`); (b) exact expiry-boundary `join` race (`Date.now() >= session.expiresAt` before `setTimeout` fires); (c) viewer/sender immediate disconnect cleanup; (d) async decryption race where socket closes mid-`openReading`; (e) `app.js` / `manual.js` DOM state cleanup, URL fragment stripping, and stale reading clearing. |
| **V8** | Phone-vs-Laptop Clock Skew | Test `openReading` + `app.js` freshness logic + `WebRelay.swift` contract across `-120s`, `-65s`, `-56s` (+5s skew), `-15s`, `-5s`, `0s`, `+0.5s`, `+5s`, `+30s`, `+65s` skew values, including continuous Watch streaming under positive skew and delayed resurrection of future-dated readings. |
| **V9** | Swift Wire-Contract Cross-Check | Verify byte-level compatibility between `WebRelay.swift` (`226a1b3`) and `server.mjs` + `pair.js` + `app.js` (`833cd33`): QR fragment schema, `WebRelayHost` vs `PUBLIC_ORIGIN`, `join`/`connected`/`reading` JSON, AES-GCM combined layout + AAD, BPM/timestamp bounds, pacing, heartbeat/timeouts, and QR expiry skew window. |

### 1.3 Security & Privacy Invariants and Pass/Fail Thresholds

- **INV-1 (Zero Plaintext/Token Leakage — Blocker):** 0 bytes of tokens, keys, BPMs, timestamps, or session IDs in server stdout, stderr, `/healthz`, HTTP error bodies, or untrusted responses. Any leak = **FAIL (Critical/High — Deploy Block)**.
- **INV-2 (Cryptographic & Single-Use Pairing Integrity — Blocker):** Exactly 1 winner out of 20 concurrent joins; 100% rejection of replayed/transplanted/tampered/plaintext frames and `permessage-deflate`. Any bypass = **FAIL (Critical/High — Deploy Block)**.
- **INV-3 (Origin, Host, Proxy & Static Boundary — Blocker):** 100% rejection of untrusted `Host`, `Origin`, `X-Forwarded-Proto`, unsafe `PUBLIC_ORIGIN`, CORS preflights, and path traversal; strict CSP and `Cache-Control: no-store` preserved on all app routes. Any bypass = **FAIL (High — Deploy Block)**; missing defense-in-depth headers (`HSTS`, `Permissions-Policy`) = **Low/Medium hardening finding**.
- **INV-4 (Resource & Rate-Limit Resilience — High/Medium):** No zombie sockets, no unbounded viewer memory buffering, no single-IP or spoofed-header global DoS of legitimate users. Unhandled zombie socket or trivial global DoS = **FAIL (Medium/High)**.
- **INV-5 (Clean Teardown & Clock-Skew Safety — Medium/High):** Disconnect/stop immediately clears displayed remote readings and drops late in-flight decrypts; realistic NTP phone-vs-laptop clock skew (e.g. ±1–5s) must not silently hide live readings or permanently break the session. Any silent suppression or zombie socket at expiry = **FAIL (Medium)**.
- **INV-6 (Swift Contract Alignment — Medium):** Every wire field, crypto parameter, and timing assumption in `origin/qxlsz/web-watch` (`226a1b3`) must align cleanly with `origin/qxlsz/web-dashboard` (`833cd33`); any boundary mismatch must be documented with exact failure thresholds.

### 1.4 Predictions Locked From Source Inspection

Before running `webapp/test/security-audit.test.mjs`, source review predicts:
1. **PASS on core crypto, zero-logging, single-use join race, CSP/Origin/Host/traversal, and viewer backpressure:** `server.mjs` has no `console.*`/disk I/O, enforces atomic synchronous `invites.get`/`invites.delete`, validates strict canonical base64 + monotonic `seq`, disables `perMessageDeflate`, bounds `maxPayload: 1024` and `bufferedAmount > 8192`, and enforces exact `PUBLIC_ORIGIN` / `Host` / `Origin` / `X-Forwarded-Proto`.
2. **FAIL (Defect D1 — Medium/High) — Immortal zombie sender socket at exact invite-expiry boundary (`server.mjs:162-165`):** When `join` arrives with `Date.now() >= session.expiresAt` before the `setTimeout` fires, `session = invite` is set *before* `if (Date.now() >= session.expiresAt) return stop(4001)`, while `session.sender = ws` is set *after*. `revoke(session, 4001)` closes `session.viewer` but skips `ws` (`session.sender` is `undefined`), `hello` was already cleared, and every future `stop()` call on `ws` returns early because `sessions.delete(session)` is `false`. The sender socket stays open indefinitely and ignores malformed JSON, binary frames, and the 12/s rate limit.
3. **FAIL (Defect D2 — Medium) — Positive phone-vs-laptop clock skew silently hides live Watch/Manual readings and allows delayed resurrection (`app.js:140-144` vs `pair.js:31`):** `openReading` accepts `|now - timestampMs| <= 60_000`, but `app.js` `fresh()` requires `age(r) = now - r.timestampMs >= 0`. Even `+500 ms` of phone-ahead skew hides live readings behind `"No fresh reading"` (permanently during 1–5s Watch streaming), while a `+30s` reading stays hidden then materializes 30s later. Additionally, a sample whose age crosses `60s` due to phone-behind skew + transit tears down the entire session via `pair.js:77` `.catch(() => finish("error"))`.
4. **FAIL (Defect D3 — Medium) — Single-IP global capacity exhaustion & IPv6 `/64` (or unprotected `Fly-Client-IP`) `attempts` map lockout (`server.mjs:72,77-84,143`):** Because there is no per-IP concurrent-session cap, one IP staying under 30 upgrades/min can exhaust all 128 global paired sessions (30-min TTL) in ~9 minutes (or 30 waiting rooms/min). Additionally, `attempts` keys by raw IP with a hard global cap of 4,096 IPs (`!attempts.has(ip) && attempts.size >= 4096 -> destroy`), so either an IPv6 `/64` attacker (even behind Fly Proxy) or spoofed `Fly-Client-IP` headers (if listener is misconfigured/exposed) can globally lock out all new users for up to 60s.
5. **FAIL (Defect D4 — Low/Medium) — Missing production defense-in-depth HTTP headers & unsolicited WebSocket `pong` rate limiting (`server.mjs:43-59,111`):** `server.mjs` omits `Strict-Transport-Security`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `X-Frame-Options`, and explicit HTTP timeout tightening; `ws.on("pong")` does not invoke `rate()`, allowing unlimited unsolicited Pong frames on an open socket.
6. **FAIL (Defect D5 — Low/Medium, Cross-Check with `226a1b3`) — Tight 5-second negative clock-skew cliff on Swift QR acceptance (`WebRelay.swift:36`):** `server.mjs` issues `expiresAt = now + 120s`, while `WebPairing.init` rejects `expires.timeIntervalSince(now) > 125`, so an iPhone >5s behind server time rejects brand-new QR codes. Also minor `manual.js:52` `pair.close()` microtask window and `pair.js:125` non-canonical base64url trailing-bit tolerance.

---

## 2. Observed Results & Audit Verdict

*(Pending execution of `webapp/test/security-audit.test.mjs` — locked pre-registration ends here.)*
