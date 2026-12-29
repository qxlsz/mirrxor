# MirrXor Web Relay & Dashboard Security, Privacy & Pairing Protocol Audit

- **Original audit target:** `origin/qxlsz/web-dashboard` at commit `833cd33` (audit-only snapshot: `origin/qxlsz/sprint-web-relay-audit` at `00cc9ba`)
- **Hardening branch:** `qxlsz/sprint-web-relay-hardening` (implements fixes for D1, D2, D3, D4, and the JS half of D5; flips all 7 defect reproductions into strict passing security assertions + 3 edge-case regressions)
- **Swift client cross-check (read-only):** `origin/qxlsz/web-watch` at commit `226a1b3` (`watch_reference/WebRelay.swift`, `Relay.swift`, `WatchReference.swift`, `PhoneInfo.plist`, `Tests/Web/Interop.swift`, `Tests/Web/interop.mjs`, `README.md`)
- **Mode:** Strictly offline, local loopback (`127.0.0.1`) only; no external network traffic, no Fly deployment, no Docker, no participant data, no physical cameras.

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

## 2. Observed Results & Concrete Findings

Executed offline on `127.0.0.1` loopback via `cd webapp && npm test` (Node `v26.13.0`, zero network requests, zero external binaries):

- **Total tests executed:** **40** (`40 pass / 0 fail / 0 skipped`, ~8.15 s)
  - **23 baseline tests** (`8` in `webapp/relay.test.mjs` + `15` in `webapp/test/camera.test.mjs`): **23/23 PASS**
  - **10 independent security & privacy invariant tests** (`webapp/test/security-audit.test.mjs`, Part A): **10/10 PASS**
  - **7 confirmed defect reproduction tests** (`webapp/test/security-audit.test.mjs`, Part B): **7/7 REPRODUCED** cleanly against unmodified `833cd33`

### 2.1 Passing Invariants Summary

| Vector | Invariant | Observed Result |
|---|---|---|
| **V1** | Zero-plaintext / zero-token logging | **PASS.** Child `node server.mjs` emitted `0` bytes to stdout and `0` bytes to stderr across `/healthz`, full create/join/encrypted-reading flow, malformed JSON, binary frames, oversized frames, untrusted `Host`, `POST` 405, and path traversal. `/healthz` returned strictly `"ok\n"`; 403/404/405 bodies contained zero tokens, keys, BPMs, or stack traces. |
| **V2** | Single-use join race | **PASS.** 20 simultaneous WebSocket `join` frames for one token yielded strictly `1` `connected` winner and `19` `4003` rejections; viewer received exactly 1 `connected` + 1 `reading`. |
| **V3** | Crypto integrity, replay & transplant | **PASS.** AES-256-GCM combined format (`12 B IV || CT || 16 B tag`) with AAD `v1:<token>:<seq>` rejected cross-session transplant (different key+token, same key+different token), `seq` tamper, IV/ciphertext/tag single-bit flips, truncated boxes, invalid UTF-8, extra/`__proto__` keys, and invalid BPM/timestamp/source types. Relay rejected `seq` replay/skip/0/-1/float/string, extra/`__proto__` keys, prototype-key token lookups, viewer-sent frames, post-join `join`, plaintext JSON in `box`, base64url, unpadded/whitespace base64, and `box.length < 40` or `> 512`. |
| **V4** | Oversized, fragmented & compression abuse | **PASS.** `permessage-deflate` was not negotiated when offered; single frames `> 1024 B` and 3-part fragmented messages `> 1024 B` closed sender with `1009` and revoked viewer with `4003`; malformed upgrade missing `Sec-WebSocket-Key` returned `400` without crashing; idle post-upgrade socket closed at `5001 ms` with `4003`. Viewer send backpressure (`bufferedAmount > 8192`) bounds per-session RAM to 8 KiB (~1 MiB across 128 sessions). |
| **V5** | Origin, CORS, CSP, Host, proxy & static isolation | **PASS.** `PUBLIC_ORIGIN` rejected empty/missing in prod, `http://`, trailing `/`, `:443`, uppercase, path, userinfo, and malformed URLs. Untrusted `Host`, CSP-injection `Host`, missing/wrong `X-Forwarded-Proto`, and spoofed `Origin`/`Fly-Client-IP`/query-string upgrades were rejected (`403` / socket destroy). `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, and strict CSP were preserved across `/`, `/pair`, `/app.js`, `/pair.js`, `/qr.mjs` (not overwritten by `sirv`). `POST`/`PUT`/`DELETE`/`PATCH`/`OPTIONS` returned `405` with no `Access-Control-Allow-Origin`. Raw path traversals (`/../server.mjs`, `/%2e%2e/server.mjs`, `/..%2fpackage.json`, `/.dockerignore`, `/relay.test.mjs`) returned `404`. Static `webapp/public/*` audit found 0 DOM XSS sinks (`innerHTML`, `eval`, etc.), 0 external URLs, and CSV export is immune to formula injection (strict finite number + enum validation). |
| **V7** | Teardown, late decrypt suppression & fragment hygiene | **PASS.** Unclaimed and active expiry closed with `4001`; viewer/sender stop closed peers with `1000`; closing viewer mid-`crypto.subtle.decrypt` suppressed `onReading` (`0` callbacks); `manual.js` stripped `#v=1...` immediately on load via `history.replaceState(null, "", "/pair")`; `app.js` `disconnect()` immediately cleared displayed Watch BPM to `"—"` and `stop()` cleared `history`. |
| **V9** | Swift wire-contract round-trip | **PASS (core wire format).** Exact `WebRelay.swift` (`226a1b3`) JSON + AES-256-GCM combined format + AAD round-tripped cleanly through `server.mjs` and `pair.js` `openReading`. (See Section 3 for clock-skew boundary cliffs.) |

---

### 2.2 Severity-Ranked Confirmed Defects (Reproduced on `833cd33`)

#### D1 — [Medium-High] Immortal Zombie Sender Socket at Invite-Expiry Boundary (`webapp/server.mjs:162-165`)

- **Mechanism:** On `join`, `server.mjs` assigns `session = invite` and deletes the invite *before* checking `if (Date.now() >= session.expiresAt) return stop(4001)`, while `session.sender = ws` is assigned *after* line 164:
  ```js
  session = invite;
  invites.delete(m.token);
  if (Date.now() >= session.expiresAt) return stop(4001); // session.sender is still undefined!
  session.sender = ws;
  ```
  `stop(4001)` calls `revoke(session, 4001)`, which deletes `session` from `sessions`, closes `session.viewer` with `4001`, and evaluates `session.sender?.close(4001)` as a no-op. Because `clearTimeout(hello)` already ran on line 141 and `session` remains truthy in the closure, every subsequent `stop()` call (malformed JSON, binary frames, expired check, `>12/s` rate limit) hits `if (!sessions.delete(session)) return;` and returns without closing `ws`.
- **Repro:** `webapp/test/security-audit.test.mjs` (`[DEFECT D1]`) — viewer closes `4001`, sender remains `WebSocket.OPEN`, and survives malformed JSON, binary frames, and a 25-frame burst.
- **Recommended fix (follow-up PR):** Assign `session.sender = ws` before the expiry check (or explicitly call `ws.close(code)` in `stop()` even if `revoke()` already deleted `session`).

#### D2 — [Medium] Clock-Skew Fragility: Silent Live-Reading Suppression, Future Resurrection & Session Teardown (`webapp/public/app.js:140-144`, `webapp/public/pair.js:31,77`)

- **D2a — Positive phone-vs-laptop skew (`+100 ms` to `+60 s`):** `pair.js` `openReading` accepts readings with `Math.abs(Date.now() - timestampMs) <= 60000`, and `app.js` records them into CSV `history` and updates `watchReading`. However, `app.js` `fresh()` requires `age(r) = now - r.timestampMs >= 0`. Any positive phone clock skew (even `+500 ms` of normal NTP drift) causes the Watch/Manual card to display `"—"` and `"No fresh reading"` while continuously streaming readings overwrite `watchReading` with newer future timestamps. Conversely, a future-dated reading (e.g. `+30 s`) stays invisible and then materializes on screen 30 seconds later once the laptop clock catches up.
- **D2b — Negative skew + delayed HealthKit sample crossing `60 s`:** `WebRelay.swift:63` checks `now.timeIntervalSince(date) < 60` against the *phone* clock. A 56 s-old HealthKit sample that passes the phone check + 5 s of phone-behind skew/transit arrives at `61 s` on the laptop clock, causing `openReading` to throw `Error("Invalid reading")`, which triggers `pair.js:77` `.catch(() => finish("error"))` and **terminates the entire pairing session**.
- **Repro:** `webapp/test/security-audit.test.mjs` (`[DEFECT D2a]`, `[DEFECT D2b]`).
- **Recommended fix (follow-up PR):**
  1. In `app.js`, allow small negative age tolerance (e.g., `age(r) >= -5000 && age(r) <= limit`, clamping displayed relative age `Math.max(0, Math.floor(age(r) / 1000))`), and reject/ignore readings further than e.g. `+5 s` in the future from live display instead of letting them resurrect 30–60 s later.
  2. In `pair.js`, separate cryptographic/schema failure (fatal -> close session) from timestamp staleness (`|now - timestampMs| > 60000` -> drop/skip stale reading without tearing down an authenticated Watch session).

#### D3 — [Medium] Global Availability DoS: Single-IP Capacity Exhaustion & 4,096-IP `attempts` Lockout (`webapp/server.mjs:72,77-84,143`)

- **D3a — Single-IP global capacity exhaustion:** `server.mjs` caps upgrade rate at `30/min/IP` and global sessions at `128`, but imposes **no per-IP cap on concurrent open sockets or sessions**. One IP staying strictly within `30 upgrades/min` can create 30 waiting rooms/min (60 over 2 min) or 15 paired 30-min sessions/min, exhausting all 128 global sessions in ~9 minutes and denying service (`4003`) to all other users for 30 minutes.
- **D3b — Global 4,096-IP `attempts` lockout via IPv6 `/64` rotation or spoofed `Fly-Client-IP`:** `attempts` keys by raw IP string (`req.headers["fly-client-ip"]`) and hard-rejects all new IPs once `attempts.size >= 4096` (and increments `attempts` *before* `sockets.handleUpgrade` validates `Sec-WebSocket-Key`). Behind Fly Proxy, a single residential IPv6 `/64` holder has $2^{64}$ addresses and can fill 4,096 slots in `< 0.5 s` (even with malformed upgrades lacking `Sec-WebSocket-Key`), globally locking out all new legitimate users for up to 60 s. Furthermore, if port 8080 is ever exposed without Fly Proxy stripping/overwriting `Fly-Client-IP` and `X-Forwarded-Proto` (or deployed behind a non-Fly proxy), spoofed headers trivially trigger the same lockout and bypass per-IP throttling.
- **Repro:** `webapp/test/security-audit.test.mjs` (`[DEFECT D3a]`, `[DEFECT D3b]` — 4,096 IPv6 `/64` probes locked out a victim IP in ~450–770 ms).
- **Recommended fix (follow-up PR):**
  1. Add a per-IP concurrent active-socket/session cap (e.g., max 4 sessions / 8 sockets per IP/subnet).
  2. Normalize IPv6 keys to `/64` prefix in `attempts`, validate basic WebSocket upgrade headers (`sec-websocket-key`, `sec-websocket-version === "13"`) before charging `attempts`, and evict oldest entries (LRU / bounded ring) or shorten window instead of globally rejecting all new IPs at 4,096.
  3. Lock Fly deployment config (`fly.toml`) to private internal port 8080 with `force_https = true` and document that non-Fly proxies are unsupported without changing the client-IP header source.

#### D4 — [Low-Medium] Missing Production Defense-in-Depth Headers, HTTP Timeouts & Unsolicited WS Pong Throttling (`webapp/server.mjs:43-59,111`)

- **Details:**
  - In production (`origin` set), `server.mjs` does not emit `Strict-Transport-Security`, `Permissions-Policy` (e.g., `microphone=(), geolocation=()`, and `camera=()` on `/pair`), `Cross-Origin-Opener-Policy: same-origin`, or legacy `X-Frame-Options: DENY`.
  - HTTP server leaves Node default `headersTimeout` (60 s), `requestTimeout` (300 s), and unlimited `maxConnections` untightened.
  - `ws.on("pong", () => { alive = true; })` does not call `rate()` (unlike `ws.on("ping", rate)` on line 133), allowing an open client to flood unsolicited Pong frames without tripping the 12/s limiter.
- **Repro:** `webapp/test/security-audit.test.mjs` (`[DEFECT D4]` — 50 unsolicited Pong frames leave socket open while 15 Pings close with `4003`).
- **Recommended fix (follow-up PR):** Emit HSTS (`max-age=31536000`), `Permissions-Policy`, `COOP: same-origin`, and `X-Frame-Options: DENY` when `origin` is set; tighten `server.headersTimeout = 10_000`, `server.requestTimeout = 15_000`, `server.maxConnections = 512`; call `rate()` inside `ws.on("pong")`.

#### D5 — [Low-Medium] Swift QR Negative Clock-Skew Cliff & Manual Client Hygiene (`WebRelay.swift:36`, `webapp/public/pair.js:125,129-149`, `webapp/public/manual.js:52`)

- **Details:**
  - `server.mjs` mints QR invites with `expiresAt = serverNow + 120_000`, while `origin/qxlsz/web-watch:watch_reference/WebRelay.swift:36` enforces `expires > now && expires.timeIntervalSince(now) <= 125`. If an iPhone's clock is `> 5 s` behind server time, a freshly generated QR code is rejected immediately as invalid.
  - `pair.js` `joinManual` calls `ready(...)` (resolving its Promise on the microtask queue) and then synchronously calls `onState("connected")` (unhiding `#stop` and `<form>` in `manual.js`) before `pair = await joinManual(...)` completes; `manual.js:52` calls `pair.close()` without optional chaining (`pair?.close()`).
  - `pair.js:125` regex `/^#v=1&t=([\w-]{43})&k=([\w-]{43})&e=(\d{13})$/` does not verify canonical zero trailing bits in base64url `k` (unlike `WebRelay.swift:48`).
- **Repro:** `webapp/test/security-audit.test.mjs` (`[DEFECT D5]`).
- **Recommended fix (follow-up PRs):** Widen `WebRelay.swift:36` upper bound (e.g., `<= 180`), use `pair?.close()` in `manual.js:52`, and order `onState("connected")` safely or check `pair` before calling `close()`.

---

## 3. Swift Client Wire-Contract Cross-Check (`origin/qxlsz/web-watch` `226a1b3`)

| Contract Element | `web-dashboard` (`833cd33`) | `web-watch` (`226a1b3`) | Alignment |
|---|---|---|---|
| QR URL & fragment | `<origin>/pair#v=1&t=<43>&k=<43>&e=<13-digit ms>` | Same (`value.utf8.count <= 512`, exact `v=1`, `t`, `k`, `e`) | **Aligned** |
| Trusted origin config | `PUBLIC_ORIGIN` exact `https://...` (no `:443`, no trailing `/`) | `WebRelayHost` regex `\A[a-z0-9-]+(?:\.[a-z0-9-]+)+(?::[0-9]{1,5})?\z` | **Minor config footgun** (`:443` accepted by Swift regex, rejected by `server.mjs`; docs warn "non-default port") |
| WebSocket endpoint & headers | `/relay`, exact `Origin` header, `maxPayload: 1024` | `ws(s)://<host>/relay`, exact `Origin`, `NoRedirect`, ephemeral `URLSessionConfiguration`, `maximumMessageSize = 1024` | **Aligned** |
| Handshake JSON | `{"type":"join","token":"..."}` -> `{"type":"connected","expiresAt":int}` | Identical (`Reply { type, expiresAt: Int64 }`) | **Aligned** |
| Encryption & AAD | AES-256-GCM combined (`12 B IV \|\| CT \|\| 16 B tag`), standard padded base64, AAD `v1:<token>:<seq>` | CryptoKit `AES.GCM.seal` `.combined.base64EncodedString()`, AAD `v1:\(token):\(seq)` | **Aligned** (verified end-to-end in V9) |
| Plaintext schema | `{"bpm":25..250,"timestampMs":safeInt,"source":"watch"\|"manual"}` | `{"bpm":25...250,"timestampMs":Int64,"source":"watch"}` | **Aligned** |
| Pacing & heartbeat | Server allows `<= 12/s`, pings every `15 s` (drop at ~30 s) | Swift sends `<= 4.76/s` (`>= 210 ms`), pings every `5 s`, drops at `>= 20 s` without pong | **Aligned** |
| Session duration | Invite `120 s`, session `30 min` | Invite accepted if `0 < expires - now <= 125 s`, session capped at `min(serverEnd, 15 min)` | **Skew cliff (D5)**: only 5 s negative phone-vs-server skew tolerated on QR scan |
| Reading timestamp skew | `pair.js` `\|now - ts\| <= 60 s` (fatal on reject); `app.js` `0 <= now - ts <= 10 s` | `date <= now && now - date < 60 s` (phone clock) | **Mismatch (D2a, D2b)**: positive skew hides live readings; borderline negative skew kills session |
| Background teardown | `pagehide` closes socket & stops camera | `scenePhase == .background` wipes `link` & stops `Relay` | **Aligned** |

---

## 4. Audit & Hardening Limits and Trust Boundaries

1. **Offline loopback only:** No live Fly Proxy TLS termination, `fly.toml` verification, real CDN/edge HSTS config, Docker container run, or real network packet loss/reordering was exercised. `Fly-Client-IP`, `X-Forwarded-Proto`, and private-peer proxy gating were verified directly against `server.mjs` over loopback (`127.0.0.1`).
2. **Node runtime version:** Local offline verification ran on **Node `v26.13.0`** (Node 22 was not installed on this host). `webapp/package.json` specifies `"engines": { "node": ">=22" }` and `webapp/Dockerfile` uses `node:22-alpine`; run `npm test` under Node 22 during Docker/CI build for strict runtime parity.
3. **No physical iOS/Watch runtime & remaining Swift D5 follow-up:** `origin/qxlsz/web-watch` (`226a1b3`) was audited read-only via `git show` plus a Node byte-level wire test; `swiftc` execution of `watch_reference/Tests/Web/interop.mjs` and real iOS HealthKit/VisionKit QR scanning were not run. The 1-line Swift negative clock-skew fix (`WebRelay.swift:36`) remains pending on `qxlsz/web-watch` (exact spec in Section 5.2).
4. **No real Chromium run in this suite:** Browser DOM behavior (`app.js`, `manual.js`, `pair.js`) was verified using Node `node:test` with an isolated DOM harness against the real unmodified served JS sources; real Chromium CSP enforcement and `dashboard.e2e.mjs` remain separate checks.
5. **Symmetric shared-secret trust boundary (documented in `PAIRING.md` / `README.md`):** Anyone holding the QR code or copied private link holds both `t` and `k`, can claim an unclaimed invite first, and can forge readings labeled `source: "watch"`. Clipboard managers and OS screenshot/QR history are outside browser control. The relay necessarily observes metadata (IP, timing, frame sizes, sequence numbers) and can drop/delay frames or serve modified JS if the host itself is compromised.

---

## 5. Post-Fix Hardening Verification (`qxlsz/sprint-web-relay-hardening`)

### 5.1 Pre-Registered Hardening Verification Results

Before flipping tests, all 7 pre-fix `[DEFECT]` reproductions were executed against the hardened code to confirm every defect stopped reproducing while all 23 baseline tests and 10 passing invariants remained green (`33 pass / 7 defect reproductions eliminated`). All 7 defect tests were then flipped into strict post-fix security assertions and supplemented with 3 edge-case regressions.

Executed strictly offline on `127.0.0.1` loopback via `cd webapp && npm test` (**Node `v26.13.0`**, zero external network traffic):

- **Total tests executed:** **43** (`43 pass / 0 fail / 0 skipped`, ~7.24 s)
  - **23/23 PASS** — baseline tests (`8` in `webapp/relay.test.mjs` + `15` in `webapp/test/camera.test.mjs`)
  - **10/10 PASS** — original security & privacy invariants (`webapp/test/security-audit.test.mjs`, Part A: V1–V5, V7, V9)
  - **7/7 PASS** — flipped D1–D5 hardened security assertions (`webapp/test/security-audit.test.mjs`, Part B)
  - **3/3 PASS** — additional edge-case regressions (per-IP quota reclamation on invite/active expiry; synchronous `joinManual` close suppressing late `"connected"` + `+65 s` future sample drop without session teardown; `HEAD` and `/pair.html` security headers)

### 5.2 Defect Disposition Matrix (D1–D5)

| ID | Severity | Status | Hardening Implementation & Verification |
|---|---|---|---|
| **D1** | Medium-High | **FIXED** | `webapp/server.mjs`: assigns `session.sender = ws` before the `Date.now() >= session.expiresAt` check and guarantees `stop(code)` closes any open/connecting `ws` even if `session` was already removed. Verified both viewer and sender close with `4001` at invite-expiry and active-expiry boundaries (zero zombie sockets). |
| **D2a** | Medium | **FIXED** | `webapp/public/app.js`: tolerates up to `+5 s` positive phone-vs-laptop clock skew (`watchFutureSkewMs = 5000`) with clamped relative timing (`Math.max(0, ...)` -> `"0s ago"`), drops far-future readings (`> +5 s`) before `watchReading`/`history` so they never resurrect later or block live readings, bounds live freshness by wall-clock `receivedAt <= 10 s`, and preserves immediate disconnect clearing. |
| **D2b** | Medium | **FIXED** | `webapp/public/pair.js`: separates timestamp-window rejection (`|now - timestampMs| > 60000`, throwing `Error("Invalid reading")` tagged with `code: "STALE_READING"` so `openReading` baseline contract is preserved) from crypto/schema failures; `createPair` drops `STALE_READING` frames without tearing down the authenticated session while keeping crypto/schema errors fatal. |
| **D3a** | Medium | **FIXED** | `webapp/server.mjs`: enforces per-IP/per-IPv6-`/64` concurrent quotas (`maxSessionsPerIp = 4`, `maxSocketsPerIp = 12` in prod / `32` in local dev) with leak-free reclamation on close and `4001` expiry; prevents a single IP or `/64` from exhausting global `capacity`. |
| **D3b** | Medium | **FIXED** | `webapp/server.mjs`: normalizes IPv6 addresses to `/64` prefixes and IPv4-mapped IPv6 (`::ffff:...`) to IPv4; validates RFC 6455 upgrade headers (`GET`, `Sec-WebSocket-Version: 13`, canonical 24-char `Sec-WebSocket-Key`) before counting in `attempts` (returning `400` without slot pollution); replaces the hard 4,096-IP global lockout with bounded 4,096-entry LRU eviction + per-entry 60 s expiry; gates `Fly-Client-IP` / `X-Forwarded-Proto` behind private/proxy peer checks (`isPrivatePeer`) and configurable `trustFlyProxy` (`TRUST_FLY_PROXY=0` disables header trust). |
| **D4** | Low-Medium | **FIXED** | `webapp/server.mjs`: emits production `Strict-Transport-Security: max-age=31536000` (HTTPS `origin` only), route-scoped `Permissions-Policy` (`camera=(self), microphone=(), geolocation=()` on `/`, `camera=(), microphone=(), geolocation=()` on `/pair` and `/pair.html`), `Cross-Origin-Opener-Policy: same-origin`, and `X-Frame-Options: DENY` on `GET` and `HEAD`; tightens HTTP `headersTimeout = 10_000`, `requestTimeout = 15_000`, `keepAliveTimeout = 5_000`, `maxConnections = max(512, capacity * 4)`; passes `ws.on("pong")` through `rate()` so unsolicited pong floods close with `4003`. |
| **D5** | Low-Medium | **JS FIXED / SWIFT FOLLOW-UP** | **JS half fixed:** `webapp/public/pair.js` defers `onState("connected")` in `joinManual` until after Promise resolution assigns `pair` (and suppresses it on immediate close) and rejects non-canonical base64url trailing bits on `k` and `t` (matching `WebRelay.swift:48`); `webapp/public/manual.js` guards `pair?.close()` and `!pair` in submit/stop handlers.<br>**Swift follow-up (1 line on `origin/qxlsz/web-watch`):** In `watch_reference/WebRelay.swift:36`, change `guard expires > now, expires.timeIntervalSince(now) <= 125 else { return nil }` to `guard expires > now, expires.timeIntervalSince(now) <= 180 else { return nil }` (widens negative iPhone-vs-server QR clock-skew tolerance from 5 s to 60 s to match the 60 s reading skew window) and add corresponding `WebPairing(link, now: ...)` boundary assertions in `watch_reference/Tests/Web/Interop.swift`. |

---

## 6. Updated Deployment-Gating Verdict for `mirrxor.com`

**Verdict: GO FOR `mirrxor.com` WEB RELAY DEPLOYMENT** (subject to standard Fly.io edge configuration and the non-blocking 1-line Swift client follow-up).

- **Prior `833cd33` verdict (`CONDITIONAL HOLD`) cleared:** All required web relay and dashboard blockers (**D1**, **D2a/D2b**, **D3a/D3b**, **D4**, and **D5-JS**) are fixed and verified offline (`43/43` tests passing; `23/23` baseline + `10/10` invariants + `7/7` flipped defect assertions + `3/3` edge-case regressions; zero stdout/stderr leakage preserved).
- **Operational deployment preconditions (Fly.io config, outside `webapp/`):**
  1. Keep Fly.io `fly.toml` on a single machine / single process with `force_https = true`, private internal port `8080` (never directly internet-exposed), and `PUBLIC_ORIGIN=https://mirrxor.com`.
  2. Run `npm test` inside the `node:22-alpine` Docker build (or CI on Node 22) and `node dashboard.e2e.mjs` with Chromium before tagging the release image.
- **Tracked follow-up on `qxlsz/web-watch` (non-blocking for web relay launch, recommended before broad iPhone Watch Companion rollout):** Apply the exact 1-line negative clock-skew tolerance fix in `watch_reference/WebRelay.swift:36` (`<= 125` -> `<= 180`).

