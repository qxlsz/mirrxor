# Watch & Wearable One-Setup Streaming Master Playbook

> **Status:** Complete Synthesis & Cross-Reconciliation (December 29, 2026)
> **Preregistration Commit:** `08c070f` (structure & contradiction checklist locked before reading any branch)
> **Base Commit:** `82d05c1` (`origin/main`) · **Branch:** `qxlsz/sprint-watch-stream-playbook`
> **Evidence Scope:** Reconciles all 8 verified, live-sourced sprint research briefs (`0af0537`, `fed9d0a`, `f9f9dea`, `38fd7ec`, `c6a897a`, `1f12d83`, `625896a`, `84b0311`) against `origin/main` (`82d05c1`). All findings are documented/derived from primary vendor docs, SDK headers, and independent field reports; **no physical Watch/phone/ring bench has run yet** (see [Section 6: Exact 3-Test Physical Hardware Bench Plan](#6-exact-3-test-physical-hardware-bench-plan)).

---

## 1. Executive Answer: The Fastest, Grandmom-Simple One-Setup Path

**Core Question:** *What is the fastest, grandmom-simple one-setup path to correlate Apple Watch, Oura Ring, BLE straps, and Android Health Connect with MirrXor webcam recordings?*

**Short Answer — There is no single silver bullet across all four wearables, because macOS has no HealthKit store, iOS locks Apple Health 10 minutes after screen lock, iCloud forbids health data, and Oura restricts benchmark/model use. The fastest grandmom-simple architecture combines one zero-install web dashboard (`mirrxor.com`) with one tailored path per device class:**

| Device Class | Fastest Grandmom-Simple Path ($0 Today — Phase 1) | Upgrade Path ($99/yr — Phase 2) | Live vs Post-Session | Hard Truth to State Up Front |
|---|---|---|---|---|
| **BLE Chest Straps & Broadcasting Watches** (Polar H10, Garmin HRM 600, Wahoo TICKR, Coospo H808S, Garmin/Huawei/Xiaomi/Amazfit broadcast) | **Chrome / Edge Web Bluetooth (`0x180D`)** right inside `mirrxor.com` — 0 installs, 2 clicks, ~1 Hz + R–R beat intervals on the exact camera clock. | Optional **CoreBluetooth in notarized `MirrXor.app`** so Safari users also get direct BLE. | **Live (~1 Hz)** — **Best ground-truth reference.** | Safari, Firefox, and all iOS browsers lack Web Bluetooth; H10/Verity Sense firmware asks for OS BLE pairing; Chrome forgets disconnected devices after 180 s. |
| **Apple Watch (Post-Session, $0)** | **Signed `MirrXor Watch Sync` Apple Shortcut** (already on `origin/main`) + **Conduit** (free open-source store app) for hands-off full metadata (`bundleId`, `Watch7,1`). | **Notarized Mac DMG + App Store / Unlisted Companion** using **iPhone Bonjour + Direct Watch HTTPS** (`HYB`) with iCloud Keychain key-only or 6-digit compare-once pairing. | **Post-session** in Phase 1; **Live (~5 s during workout)** in Phase 2. | **No live SpO₂** on any route. iPhone Health locks **10 min after screen lock** ("Allow Running When Locked" does **not** bypass this). Start a Watch workout for ~5 s cadence. |
| **Apple Watch (Opt-In Live Display, $0)** | **Watch-only BLE `0x180D` App Store app** (e.g. free **HeartTX** or **Watch HRM BLE**) -> **Chrome Web Bluetooth** on Mac. | Keep as third-party opt-in only; **do NOT build `CBPeripheralManager` into MirrXor's Watch app** (App Review `2.5.1` risk). | **Live display only** (~5 s Watch updates repeated ~2 s; no timestamps/RR). | Works in the field on watchOS 27.0.1 despite Apple docs blocking `CBPeripheralManager`, but Apple can patch it anytime. Unauthenticated BLE broadcast; **Test A must verify Mac Chrome first.** |
| **Android Wearables** (Pixel Watch, Fitbit, Galaxy Watch, Garmin via Health Connect) | **Live:** Chrome Web Bluetooth (`0x180D`) where supported (Garmin, Huawei/Xiaomi/Amazfit; Pixel Watch 2–5 pending pairing test; Galaxy Watch via free watch app). **Post-session:** **Google Health API v4** web OAuth (`<=100` test users, $0, separate GCP project) or **HC Webhook** ($14.99 once). | Budget **$500–$4,500/yr CASA Tier 2/3** audit for `>100` public Google Health API v4 users (or get written Trust & Safety SPA exemption). **Do not build an Android app** yet. | **Live** via BLE; **Post-session** (~15 min+ sync) via Google Health v4 / HC Webhook. | Web pages cannot read Health Connect directly. Galaxy Watch requires recording a workout for dense HR. **No awake SpO₂.** |
| **Oura Ring (Gen 3 / 4 / 5)** | **Display-only post-session via Oura API v2** (already proxied on `mirrxor.com`), starting an **Oura App Activity** for ~5 s workout cadence (else ~5 min rest = session-summary only). | **HOLD before expanding:** get **written Oura permission** before using Oura data for evaluation, benchmarks, calibration, or model training. | **Post-session only** (sync lags minutes to hours). | **Legal gate:** Oura API Terms (June 8, 2026) §§ 3(m), 4(a), 4(c), 4(d) restrict eval/benchmark/AI use; **§ 7(c)** prohibits public statements about the Agreement without prior written approval. |

### Five Non-Negotiable Ground Rules Across Every Route
1. **Never promise live SpO₂ or live breathing rate.** Apple Watch SpO₂ is a 15 s manual spot check or intermittent background sample (and iPhone-computed on US LW/A & LS/A models); Oura and Fitbit/Pixel SpO₂ are sleep-only; Watch/Oura breathing rate is sleep-only.
2. **Never promise background Health sync from a locked iPhone.** Apple Health encrypts (`NSFileProtectionCompleteUnlessOpen`) **10 minutes after lock**. Always phrase UX copy as *"syncs the next time you unlock your iPhone."*
3. **Never put health readings in iCloud (CloudKit or iCloud Drive).** Apple Developer Program License Agreement `3.3.3(D)` + `3.3.7(D)` and App Review Guideline `5.1.3(ii)` forbid storing or transmitting personal health information via iCloud — even encrypted, even in the private database. Put **only a random 256-bit pairing key** in iCloud Keychain.
4. **Never trust an unchecked phone wall clock, and never pair the first 1–3 minutes post-exertion.** 1 in 10 ordinary phones is `>20 s` off (20.8 s at p90); Apple Watch optical PPG lags ECG by **0–12 s (mean 8.4 s)**. Steady-state pairing is valid once clocks are proven within **5 s** (using a 3-timestamp HTTPS `Date`-header check), aiming the camera window center **6 s before** the Watch timestamp.
5. **Extend browser delayed-comparison window memory from 30 minutes to 24 hours (local-only, opt-in).** Nothing can speed up Watch-to-iPhone, Oura, or Health Connect sync, and `correlation.js`'s 30-minute window expiry (`limit = 1800000`) is self-imposed.

---

## 2. Unified 8-Route Comparison Matrix

Every route synthesized from the 8 sprint branches is scored on identical criteria. Action/tap counts follow the sprint accounting standard (documented minimum user interactions from first link to working readings, including OS permission prompts).

| # | Route & Source Branch | Setup Taps / Time | Cost | Live vs Post-Session | Cadence | Locked-Phone Behavior | `[start, end]` + Watch/Oura Provenance | Legal / Terms Gates | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| **1** | **iCloud CloudKit Health Stream** vs **iCloud Keychain Key-Only** (`origin/qxlsz/sprint-watch-cloudkit-stream`, `0af0537`) | CloudKit: 5–8 once, 0/session. Keychain key-only: 7–10 once, 0/session. | **$99/yr** (free Personal Team lacks CloudKit & APNs; ad-hoc Mac lacks keychain sync) | CloudKit polling (5 s timer): ~6–7 s Mac-side (Watch save unmeasured; silent push unreliable). Keychain: enables instant LAN pairing. | ~5 s in Watch workout; `<=1/hr` background wake. No live SpO₂. | Watch CloudKit saves work in workout (wrist-down unmeasured). iPhone Keychain item (`AfterFirstUnlock`) readable locked, but LAN relay locked is open. | All fields (`startDate`, `endDate`, `sourceRevision`, `device`) fit in `encryptedValues` (E2EE only if Advanced Data Protection is on; timestamps visible to Apple). | **CloudKit readings: HARD BLOCK** — License § 3.3.3(D) + 3.3.7(D) & Guideline `5.1.3(ii)` forbid health info in iCloud (even encrypted / private DB). **Keychain key-only:** Allowed (0 health data in iCloud). | **CloudKit Health: NO-GO.**<br>**Keychain Key-Only + LAN: CONDITIONAL GO (Phase 2).** |
| **2** | **Bonjour + Direct Watch HTTPS + iPhone Fallback (`HYB`)** (`origin/qxlsz/sprint-watch-bonjour-wc`, `fed9d0a`) | 6–10 once (compare 6 digits on both screens); **1 tap/session** to start Watch workout (0 QR codes, 0 typed IPs). | **$99/yr** (free team expires in 7 days; Mac needs Developer ID for stable Local Network permission) | **Live HR** (direct Watch `URLSession` HTTPS POST per reading; drop `>15 s` stale). **No live SpO₂.** | ~5 s in `HKWorkoutSession` (`HKLiveWorkoutBuilder`). | Watch `URLSession` routes via iOS system tunnel (works even before first unlock, though wrist-down & radio wake need benching). `WCSession.sendMessage` wakes locked iPhone but Apple warns it gets throttled eventually; mirrored workout wakes can lag minutes. | **Full** (`startDate`, `endDate`, `sourceRevision`, `HKDevice` Watch hardware, monotonic clock ping bounds offset `<50–100 ms`). | Allowed (`2.5.4` workout must be user-visible; App Store precedents HDS, HeartCast). Watch `NWBrowser`/`NWConnection`/WebSocket blocked by TN3135 (`ENETDOWN`). Must register `_mirrxor._tcp` with IANA before release. | **Live HR: CONDITIONAL GO (Phase 2, pending device bench).**<br>**Live SpO₂: NO-GO.** |
| **3** | **No-Xcode iPhone Bridges: Shared Shortcut (#1), Conduit (#2), HealthSave (#3), Health Auto Export (#4)** (`origin/qxlsz/sprint-watch-noxcode-bridges`, `f9f9dea` + `82d05c1` signed Shortcut) | **Shortcut:** ~6 taps / 75 s once + 1 tap/scan per session.<br>**Conduit:** ~110 s once (install + URL + token).<br>**HealthSave:** ~115 s (4 taps/sync).<br>**HAE:** ~125 s. | **Shortcut:** $0.<br>**Conduit:** $0 (OSS).<br>**HealthSave:** $0 manual / $24.99 bg.<br>**HAE:** $1.99/mo, $6.99/yr, or $24.99 once. | **Post-session only** (Watch->iPhone HealthKit sync is "not real-time", unmeasured delay; Conduit min bg 5 min, observed up to 24 min). | ~5 s if Watch workout ran; ~30 s (Series 12) or ~5 min (older) at rest. | **FAILS after 10 min locked.** Health store closes (`NSFileProtectionCompleteUnlessOpen`) 10 min after lock -> `errorDatabaseInaccessible`. iOS 27 "Allow Running When Locked" does **not** unlock HealthKit. | **Shortcut:** `start`, `end` (ms custom fmt), `source` name (no `HKDevice`/bundle ID).<br>**Conduit:** **Full** (`startUnixMs`, `endUnixMs`, `name`, `bundleId`, `Watch7,1`, still no `HKDevice` strap check).<br>**HealthSave:** `startDate`, `endDate`, `source` name.<br>**HAE:** **DROPS end time** (merges Min/Avg/Max by default). | Zero App Review, zero Xcode, allowed for anyone. Shortcut on `mirrxor.com` passes plaintext through TLS to Vercel/Redis (drains on poll/10 min TTL); posting to local Mac (e.g. Tailscale Serve) keeps readings off MirrXor's server. Conduit defaults all types ON — user must restrict to HR/SpO₂. | **Post-Session: CONDITIONAL GO (Phase 1 #1 Shortcut, #2 Conduit, pending Test B sync-delay check & >30 min window retention).**<br>**HAE: NO-GO** (paid + drops end time). |
| **4** | **Distribution & App Review Paths (Phase 1 $0 vs Phase 2 $99/yr)** (`origin/qxlsz/sprint-watch-distribution-path`, `38fd7ec`) | **Web:** 4.<br>**Shortcut:** 6.<br>**Notarized DMG:** 7.<br>**Ad-hoc DMG:** 13 (fails grandmom).<br>**App Store/Unlisted:** 6.<br>**TestFlight:** 10. | **$0** (Web + Shortcut + owner-only 7-day Xcode).<br>**$99/yr** (Notarized DMG + TestFlight + Unlisted/Public App Store). | Determines delivery wrapper for all native Mac & iOS/Watch routes above. | Inherits underlying transport. | Inherits underlying transport (free Xcode requires Developer Mode + rebuild every 7 days; TestFlight builds expire 90 days from upload; Notarized DMG & App Store never expire once installed). | Enables full `HKDevice` + monotonic clock provenance via native companion, plus persistent macOS Camera/Local Network permissions (ad-hoc resets permissions every update). | **Critical traps:** (1) Free Xcode build is **owner-only** (Xcode SLA § 2.2/2.4 — illegal to put on grandmom's/participants' phones). (2) **"Research study"** wording triggers Guideline `5.1.3` IRB approval + consent form. (3) **TestFlight bans studies & paid testers** (License § 7.4, Guideline `2.2`) — studies require **Unlisted App Store**. (4) New March 2026 regulated medical-device declaration; `5.1.1(iv)` pre-prompt screen trap; `5.1.1(ix)` org preference. | **Phase 1 ($0): Web + Shortcut GO.**<br>**Phase 2 ($99): PAY — Notarized DMG first, then Unlisted/Public App Store companion.** |
| **5** | **Direct BLE `0x180D` -> Chrome Web Bluetooth (Straps, Sports Watches, & Watch-Only BLE Apps)** (`origin/qxlsz/sprint-watch-ble-continuity`, `c6a897a`) | **Straps/Garmin:** 0 installs, 2 clicks (OS Bluetooth prompt + Chrome picker).<br>**Apple Watch BLE app (HeartTX / Watch HRM BLE):** ~70 s install once + 2 clicks/session (no iPhone). | **$0** (Chrome/Edge + free Watch apps HeartTX / Watch HRM BLE; strap hardware ~$89 for Polar H10). | **LIVE** (~1 Hz straps; ~0.6 s Garmin; Watch BLE sends packets every ~2 s repeating ~5 s workout BPM). **No live SpO₂.** | **Straps (H10, HRM 600, TICKR, H808S):** ~1 Hz + **R–R intervals** (`1/1024 s`).<br>**Watch BLE / Verity Sense / Garmin:** BPM only. | **Works with iPhone completely off / locked** (direct sensor -> Mac/Android Chrome). Note: Chrome forgets disconnected BLE devices after **180 s**; page reload requires re-picking. | **Single-clock advantage:** stamped with camera's own `Date.now()` (zero cross-device skew!). Straps give R–R intervals for exact 20 s window means. **Catch:** BLE `0x2A37` carries **no device timestamp, no `[start, end]`, no verified `HKDevice`**, and Watch BLE repeats stale BPM without flagging staleness. | **Straps/Garmin -> Chrome:** **Clean GO** (existing `mirrxor.com` Permissions-Policy already allows Web Bluetooth; Safari/Firefox/iOS unsupported).<br>**Watch-only BLE apps:** **Works in field on watchOS 27.0.1** (HeartTX/HeartBLE/Watch HRM BLE), but Apple docs block `CBPeripheralManager` — **never ship in MirrXor's own Watch app** (Guideline `2.5.1`). Unauthenticated BLE broadcast. | **BLE Straps in Chrome: GO (Phase 1 #1 Live Reference).**<br>**Watch BLE Apps -> Chrome: CONDITIONAL GO (opt-in live display only, pending Test A).**<br>**macOS HealthKit / Continuity: CLOSED / NO-GO.** |
| **6** | **Clock Synchronization & Lag Calibration Protocol** (`origin/qxlsz/sprint-watch-clock-drift`, `1f12d83`) | **Wall-clock check (Shortcut/Relay):** 0 extra taps (automatic HTTPS `Date` / `now` check).<br>**LAN 2+2 ping:** 0 extra taps (automatic). | **$0** (pure protocol / math). | Governs validity of **both Live and Post-Session** pairs. | Steady pairing requires Watch workout (~5 s) + `conservative_bracket_gate` over `[-25 s, +35 s]`. | `CACurrentMediaTime` (`mach_absolute_time`) **freezes in sleep** — MUST use `CLOCK_MONOTONIC_RAW` (Mac) and `ContinuousClock` / `mach_continuous_time` (Watch/iPhone). | Preserves UTC offset (`±HH:MM`) and `[start, end]` (required because HealthKit condenses older workouts and XML exports rewrite offsets at export time). | No legal gate; scientific validity gate. Unchecked wall clocks fail (p90 phone is **20.8 s off** -> 8–12% wrong post-effort labels). | **Steady pulse with clocks proven `<=5 s`: GO.**<br>**Unchecked wall clock: NO-GO for 20 s pairs.**<br>**First 1–3 min post-exertion (`>0.16 BPM/s`): NO-GO for any clock** (until Test C proves constant Watch lag `<=±1 s`). |
| **7** | **Oura Ring API v2 & Android Local/Webhook Bridges** (`origin/qxlsz/sprint-android-oura-bridges`, `625896a`) | **Oura OAuth:** ~80 s (sign-in + 4 taps).<br>**HC Webhook (Android):** ~155 s (install, buy, URL/token, 10 taps).<br>**HC Export Zip:** slow daily SQLite zip. | **Oura:** $0 MirrXor + user's Oura membership ($5.99/mo).<br>**HC Webhook:** $14.99 once.<br>**Life Dashboard:** €4.99 once. | **Post-session only.** Oura sync lags minutes to hours (often needs opening Oura app; Android disconnects frequently). HC Webhook min bg 15 min (or Wi-Fi pull). **No awake SpO₂.** | **Oura rest:** ~5 min (1 min in 5, gaps to 30 min).<br>**Oura active workout:** **~5 s** (3 field reports, undocumented).<br>**Galaxy Watch HC:** 1/min resting, denser in workout. | Oura cloud readable anytime, but ring->phone->cloud sync often waits for app open. HC background writes batched up to 15 min; HC export runs daily only while charging & idle. | **Oura API:** `timestamp` (ms UTC), `bpm`, `source` (`awake`/`rest`/`workout`/`live`), **no end time**, **no ring ID** (check workout record for `live_third_party_heart_rate`).<br>**HC Webhook:** `time`, OS-verified `data_origin` package + device type (no end time, native to HC). | **Oura HARD LEGAL GATE:** 10-user unapproved cap; Oura API Terms (June 8, 2026) **§§ 3(m), 4(a), 4(c), 4(d)** restrict storage/eval/benchmark/AI training without written consent; **§ 7(c)** bars public statements about the Agreement without prior written approval. Turn off Oura's HealthKit/HC HR *import* to avoid loop contamination. | **Oura API: HOLD / DISPLAY-ONLY** (ephemeral screen comparison only until written Oura consent; never store/train/benchmark).<br>**HC Webhook: CONDITIONAL GO** (paid Android fallback).<br>**Our own Android App: NO-GO now.** |
| **8** | **Google Health API v4 (Web OAuth for Android Health Connect + iOS HealthKit)** (`origin/qxlsz/sprint-google-health-web-api`, `84b0311` + `625896a`) | ~185 s once (install free Google Health app + link HC/HealthKit + browser Google OAuth sign-in). | **$0** for `<=100` test users.<br>**$500–$4,500/yr** CASA Tier 2/3 for `>100` public users. | **Post-session only.** Google Health app syncs Health Connect every 15 min in background or immediately on pull-to-refresh; live browser CORS works (`health.googleapis.com/v4/`). **SpO₂ sleep-only.** | **Fitbit/Pixel:** up to **1 s** HR.<br>**Galaxy/Garmin/Oura via HC:** as written by vendor app. | Syncs via Android `WorkManager` (15 min) / iOS `HKObserverQuery` (subject to iOS 10-min lock on Apple Health). Browser reads Google's cloud directly even if phone later locks. | **Full on `list`** (`GET .../dataPoints`): `sampleTime.physicalTime` (RFC 3339) + `utcOffset`, `beatsPerMinute` (JSON string `int64`), full `dataSource` (`platform`, `recordingMethod` incl. `MANUAL`, `application.packageName`, `device`). **WARNING:** `:reconcile` **strips `dataSource`**! Query `all-sources` URI. | **Separate GCP project MANDATORY** (protects existing `MIRRXOR` Google Sign-In). Restricted scope (`googlehealth.health_metrics_and_measurements.readonly`) bundles 17 vitals (prominent disclosure required). Personal Google Accounts only (no Workspace). **No automatic browser-only CASA exemption** for `>100` users; research needs IRB; no off-feature AI training. | **Owner / `<=100` Test Users (Separate GCP Project): CONDITIONAL GO ($0).**<br>**Public `>100` Users: HOLD (pending CASA budget or written Trust & Safety SPA exemption).** |

---

## 3. Grandmom-Simple Phase 1 ($0 Today) Architecture

**Goal:** Ship the simplest, legally clean, zero-Xcode, zero-$99 experience **today** using `https://mirrxor.com` (4 clicks to start webcam, zero Gatekeeper warnings) plus one tailored wearable route per device.

```mermaid
flowchart TB
    subgraph Browser["mirrxor.com (Chrome / Edge / Safari) — $0, 4 clicks, 0 install"]
        CAM["Webcam POS Engine<br/>20 s window · local only<br/>24 h opt-in local window memory"]
        BLE["Web Bluetooth Module (0x180D)<br/>Chrome / Edge only · Same Date.now() clock"]
        SC["Signed Shortcut Receiver<br/>/api/shortcut/push + 3-stamp Date clock check"]
        GH["Google Health v4 Direct Browser Client<br/>Separate GCP Project · <=100 test users"]
        OURA["Oura Proxy (Display-Only)<br/>HOLD on storage/benchmarks"]
        CORR["Correlation Engine<br/>Window center = Watch time - 6 s<br/>Steady gate (clock <=5 s) + Provenance tags"]
        CAM --> CORR
        BLE --> CORR
        SC --> CORR
        GH --> CORR
        OURA -.->|"ephemeral screen only"| CORR
    end

    STRAP["Polar H10 / Garmin / Coospo<br/>(1 Hz + R-R intervals)"] -->|"Direct BLE 0x180D<br/>0 install, 2 clicks"| BLE
    AW_BLE["Apple Watch + HeartTX / Watch HRM BLE<br/>(Opt-in live display · Pending Test A)"] -.->|"Direct BLE 0x180D<br/>No iPhone needed"| BLE
    AW_SC["Apple Watch (Workout) -> iPhone<br/>MirrXor Watch Sync Shortcut (1 tap/scan)<br/>or Conduit (OSS, full metadata)"] -->|"Unlocked iPhone HTTPS POST<br/>(after session)"| SC
    AND["Android Watch (Pixel/Fitbit/Galaxy)<br/>Health Connect -> Google Health App"] -->|"Direct browser CORS<br/>list + all-sources"| GH
    RING["Oura Ring (App Activity ON)<br/>-> Oura Cloud"] -.->|"OAuth2 proxy"| OURA
```

### Phase 1 User Journeys (Grandmom-Simple Check)
1. **Grandmom with a BLE Chest Strap or Garmin Watch (Best Live Reference — 0 installs):**
   - Open `mirrxor.com` in Chrome/Edge -> click **Start Camera** -> click **Connect Heart Rate Sensor** -> pick strap -> done. Same clock, ~1 Hz, R–R intervals give exact 20 s window averages.
2. **Grandmom with an Apple Watch (Post-Session, Zero Xcode — 6 taps once, 1 scan/tap per session):**
   - **Once:** Scan the `MirrXor Watch Sync` install QR on `mirrxor.com` -> tap **Add Shortcut** -> allow Health & `mirrxor.com` (6 taps).
   - **Each session:** Start a brief Watch workout (e.g. Indoor Walk / Other) so the Watch records ~5 s HR -> run MirrXor webcam -> after Stop, unlock iPhone and scan/tap **MirrXor Watch Sync** (1 tap).
   - **Power-user / hands-off alternative ($0):** Install **Conduit** (App Store, OSS), restrict permissions strictly to Heart Rate (+ optional SpO₂), and point it at MirrXor's webhook (preserves `bundleId` and `Watch7,1`).
   - **Opt-in live display ($0, pending Test A):** Install free **HeartTX** or **Watch HRM BLE** on the Watch only, start it, and click **Connect Heart Rate Sensor** in Chrome on Mac (no iPhone involved; label strictly as *"provisional live display"*).
3. **Grandmom with Android (Pixel, Fitbit, Galaxy Watch — $0 for `<=100` testers):**
   - **Live:** Use Chrome Web Bluetooth if the watch broadcasts `0x180D` (Garmin, Huawei/Xiaomi/Amazfit; Galaxy with free *Heart for Bluetooth*).
   - **Post-session:** Install free **Google Health** app -> link Health Connect -> sign in on `mirrxor.com` (isolated test-mode GCP project, `<=100` allowlisted personal Gmail testers) -> pull-to-refresh in Google Health app after session. (Paid $14.99 fallback without Google cloud: **HC Webhook** set to `Full` mode.)
4. **Grandmom with Oura Ring (Display-Only Until Written Terms Clearance):**
   - Start an Activity in the Oura app (with Oura Ring as source, and **disable** Oura's HealthKit/Health Connect HR import) -> record MirrXor -> end Activity and leave Oura app open -> poll `/api/oura/heartrate` every 30 s. Display side-by-side only; **never** save Oura readings into feedback reports, calibration, or training sets.

### Phase 1 Engineering Patches Required Before Broad Rollout (Pure Low-Risk Fixes)
1. **Fix two wrong docs on `origin/main` immediately:**
   - [`mac_app/README-First-Run.txt`](../mac_app/README-First-Run.txt): Replace broken *"right-click -> Open"* (removed in macOS 15) with *"double-click -> Done -> System Settings -> Privacy & Security -> Open Anyway (within 1 hour) -> password"*.
   - [`watch_reference/README.md`](../watch_reference/README.md) (lines 33 & 208): Correct false claim that free Personal Teams cannot provision HealthKit; state the true blockers (7-day expiry, 3-device cap, own-devices-only Xcode SLA § 2.2/2.4).
2. **Add 3-timestamp clock verification to `MirrXor-Watch-Sync.shortcut`:** Record `Current Date` before and after a lightweight HTTPS request to `mirrxor.com` (reading the `Date` header) and reject wall-clock pairing if `|phone - server| > 5 s` or round trip `> 5 s`. Also replace `repeat.each` with bulk `Get Details of Health Sample` if Test B shows loop lag.
3. **Preserve `[start, end]` + `source` provenance and extend local window retention in `webapp/public/correlation.js`:** Stop dropping `endDate` and `source` in `parseHealth`; aim camera window center **6 s before** Watch timestamps; add an opt-in **24-hour local-only** retention mode for delayed comparison windows (instead of dropping after 30 min).
4. **Ship the 30-line Chrome Web Bluetooth `0x180D` client (`webapp/public/sensor.js`)** behind an explicit *"Chrome/Edge live sensor"* button (one-line Safari/Firefox notice; never retry silently after 180 s disconnect; reject `no skin contact` flags; compute exact 20 s R–R averages where intervals exist).
5. **Isolate Google Health API v4 prototype (`experiments/google_health_web/`) in a dedicated GCP project:** Never attach `googlehealth.health_metrics_and_measurements.readonly` to the production `MIRRXOR` OAuth Web Client. Always call `GET .../dataPoints` (`list`, never `:reconcile`) with `users/me/dataSourceFamilies/all-sources` and AIP-160 `filter`, parsing stringified `int64` `beatsPerMinute` and excluding `recordingMethod == MANUAL`.
6. **Add Privacy Policy + Contact Address to `mirrxor.com`**, and remove/qualify *"Experimental · research only"* before any Phase 2 App Store review.

---

## 4. Phase 2 ($99/yr Apple Developer) Architecture

**When to pay the $99/yr fee:** Trigger Phase 2 **only** when at least one of these becomes true:
1. Anyone other than the owner needs to install **`MirrXor.app` on macOS** without failing the grandmom test (13-step System Settings Gatekeeper block -> 7-step double-click + Open).
2. The owner wants **private, zero-QR, local-LAN live Apple Watch streaming** (no readings touching `mirrxor.com`/Redis, persistent `HKDevice` provenance, no 7-day Xcode reinstalls, no reliance on fragile third-party Watch BLE hacks).
3. MirrXor needs to distribute the iOS/Watch companion to **relatives, volunteers, or formal study participants** (illegal under a free Personal Team).

```mermaid
flowchart LR
    subgraph Identity["One $99/yr Apple Developer Team (Org preferred over Individual)"]
        DMG["1. Notarized MirrXor-arm64.dmg<br/>Developer ID + Hardened Runtime<br/>+ com.apple.security.device.camera<br/>(Automated scan, NO App Review)"]
        APP["2. MirrXor Companion (iOS + watchOS)<br/>Unlisted App Store (studies) or Public App Store (wellness tool)<br/>(Internal TestFlight = owner; External TestFlight = unpaid beta ONLY)"]
    end

    subgraph Runtime["Zero-QR Private Local-LAN Runtime (HYB + Keychain Option)"]
        W["Apple Watch (IndoorWalk)<br/>HKWorkoutSession (~5 s HR)<br/>ContinuousClock timestamps"]
        M["Notarized MirrXor.app (Mac)<br/>NWListener Bonjour _mirrxor._tcp<br/>CLOCK_MONOTONIC_RAW + Local-Only"]
        P["iPhone Companion (may be locked)<br/>NWBrowser + Keychain (AfterFirstUnlock)<br/>Address resolver + Relay fallback"]
        KC[("iCloud Keychain<br/>256-bit Random Key ONLY<br/>ZERO Health Data")]

        W -->|"Direct short HTTPS POST (pinned TLS)<br/>per reading + 2+2 clock ping"| M
        W -.->|"Fallback after 4 s timeout"| P
        P -.->|"Bonjour resolve + short HTTPS relay"| M
        M -.-|"Same Apple Account:<br/>0-QR pairing secret"| KC
        P -.-|"Same Apple Account"| KC
        P -.->|"Different Apple Accounts:<br/>6-digit commit-reveal compare once"| M
    end
```

### Phase 2 Execution Order & Compliance Guardrails
1. **Decide Individual vs Organization enrollment first ($99/yr).** An Individual account exposes your legal name publicly on the DMG signature and App Store and risks `5.1.1(ix)` rejection for regulated/health apps (seen in `LibreBase` June–Nov 2026). Enroll as an **Organization** (D-U-N-S + domain email) if available; nonprofits/accredited universities qualify for a fee waiver.
2. **Ship Notarized `MirrXor-arm64.dmg` first (NO App Review, ~15 min automated scan):**
   - Lock final bundle ID (`local.mirrxor.pulse.public` or final reverse-DNS) before signing so macOS preserves Camera & Local Network grants across updates.
   - Add `codesign_identity` + `entitlements_file` with **`com.apple.security.device.camera`** in `Public.spec` (hardened runtime silently blocks the camera without it; avoid `disable-library-validation`).
   - Sign DMG, run `xcrun notarytool submit --wait`, `xcrun stapler staple`, **then** compute SHA-256 for the updater. Verify `spctl -a -vv` outputs `source=Notarized Developer ID` on a clean Mac download. One paid year creates a lasting notarized DMG even if membership later lapses.
3. **Choose the right iOS/Watch distribution lane for each audience:**
   - **Owner alone:** Internal TestFlight (no review, 90-day builds, no Developer Mode).
   - **Up to 100 known local people:** Direct Ad Hoc install (no review, up to 1 yr; requires Mac on-site) or TestFlight invite.
   - **Unpaid app beta testers (up to 10,000):** External TestFlight (first build reviewed, 90-day builds). **NEVER use TestFlight for a human-subjects research study or paid participants** (License § 7.4 & Guideline `2.2`).
   - **Formal research study participants (paid or unpaid):** **Unlisted App Store** (requires IRB/ethics approval + informed consent + full review; never expires).
   - **General public personal-wellness bridge:** **Public App Store** (full review; never expires).
4. **Upgrade transport to `HYB` (Direct Watch HTTPS + iPhone Bonjour Fallback) + Zero-QR Pairing:**
   - Add `NSBonjourServices = ["_mirrxor._tcp"]` on Mac & iPhone (register `_mirrxor._tcp` with IANA before release).
   - **Same Apple Account:** Sync a 256-bit random pairing secret via **iCloud Keychain** (`kSecAttrSynchronizable`, zero health data).
   - **Different Apple Accounts:** Use commit-reveal **6-digit visual comparison on both screens** (never hash a short PIN directly into a TLS PSK — offline GPU breaks 6 digits in ~70 s).
   - Watch posts short, standalone HTTPS requests with pinned TLS to the Mac's numeric LAN IP (`NSAllowsLocalNetworking`) with 2+2 ping clock sync (`CLOCK_MONOTONIC_RAW` / `ContinuousClock`); iPhone wakes only on 4 s timeout/IP change.
   - **Do NOT start building `HYB` transport before Step 0 hardware bench passes** (verify Watch direct LAN HTTPS with wrist down + locked iPhone fallback for 60 min).
5. **Pre-Submission App Review Checklist (closes every 2026 rejection trap caught in `38fd7ec`):**
   - Book Apple's free **30-minute App Review consultation call** to confirm whether a local HR bridge triggers `5.1.3` or `5.1.1(ix)`.
   - Add `NSHealthUpdateUsageDescription` on the iPhone target (and relax `watch_reference/preflight.py` line 476 which currently forbids it — prevents `ITMS-90683` upload rejection).
   - Display **"Apple Health"** (not just "Health") wherever Apple Health data appears (`2.5.1`), never in the app name/subtitle (`5.2.5`).
   - Fix pre-permission screens (`5.1.1(iv)` — 6 rejections in Nov–Dec 2026): put any study consent on an earlier screen, and make the screen right before Apple's Health prompt have **only a single neutral "Continue" button** (remove "Cancel"/"Skip" there).
   - Include a clear **"fitness tool, not a medical device; ask a doctor"** disclaimer (`1.4.1`), complete the **March 2026 Regulated Medical Device declaration** ("No"), publish a privacy policy covering data/retention/deletion/withdrawal, prepare **sample data + filmed physical hardware pairing video** (not a screen recording), and align `mirrxor.com` copy so reviewers do not find contradictory *"Experimental · research only"* banners on a wellness listing.

---

## 5. Clock Alignment, Lag & Ground-Truth Validity Rules

Synthesized from `1f12d83` (`sprint-watch-clock-drift`), these numeric gates govern **every** MirrXor wearable comparison (Phase 1 and Phase 2):

| Clock Verification State | Steady Pulse (Watch workout ~5 s + `conservative_bracket_gate` over `[-25 s, +35 s]`) | Changing Pulse / Recovery | Calibration (`100 ms` target) |
|---|---|---|---|
| **Live 2+2 LAN ping or Relay `now` exchange (`<=0.3 s` bound)** | **VALID** (clock removes only 3–6% of total pair error because Watch lag dominates) | Valid only when slope `<= 0.16 BPM/s` (1 BPM) or `<= 0.31 BPM/s` (2 BPM) | **VALID** (LAN 2+2 ping only; drop 1st radio-wake ping; store vs `CLOCK_MONOTONIC_RAW` / `ContinuousClock`) |
| **Wall clocks proven within `<= 5 s`** (Shortcut 3-stamp `Date`-header check) | **VALID** (`<= 0.64 BPM` worst error at `0.055 BPM/s` steady limit; `conservative_bracket_gate` passes `<2%` error up to `±7 s`) | Valid only when slope `<= 0.09 BPM/s` (1 BPM) or `<= 0.17 BPM/s` (2 BPM) | **NO-GO** |
| **Unchecked wall clock** (current Shortcut / CSV / Health export without clock check) | **NO-GO for 20 s pairs** (1 in 10 phones is `>20 s` off -> 8–12% wrong post-effort labels; whole-session mean only) | **NO-GO** | **NO-GO** |

- **Center the camera window 6 s before the Watch timestamp:** Roberts 2020 measured Apple Watch optical HR lagging ECG by **0–12 s (mean 8.4 s, SD 3.3 s)**. Centering the 20 s camera window on the Watch date (`correlation.js` today) is ~8.4 s too late; centering at `watch_timestamp - 6 s` halves worst-case lag uncertainty to `±6 s`.
- **Post-exertion blackout (first 1–3 minutes):** After exercise, heart rate drops at `0.35–1.84 BPM/s`. Even with a perfect 0 ms clock exchange, Watch lag invalidates 20 s pairs for **89–188 s** (at 1 BPM) or **44–105 s** (at 2 BPM). **Waiting beats a better clock.** Only if Bench Test C proves modern Watch lag is constant within `±1 s` can calibrated post-exertion pairing open up to `0.71 BPM/s`.
- **Timestamp hygiene:** Never strip UTC offsets (`±HH:MM`) or `endDate` (Apple Health XML exports rewrite offsets at export time; HealthKit condenses older workouts into multi-second spans). Never use CloudKit `creationDate` or server arrival time as measurement time.

---

## 6. Exact 3-Test Physical Hardware Bench Plan

**Objective:** Resolve every remaining open hardware gate in **one short (~45–60 min) consented session** on the owner's own MacBook + iPhone + Apple Watch (+ optional Polar H10 / BLE chest strap) **before writing production transport code or paying $99/yr**.

**Pre-flight checks (2 min before starting):**
- Verify iPhone & Mac have Automatic Time enabled (`Settings -> General -> Date & Time`) and record both OS versions (`macOS`, `iOS`, `watchOS`, Watch model — especially check if Series 10 on watchOS 27 hits Apple Forum `#849181` missing workout samples).
- Keep all raw logs local under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/bench_logs/` (never commit personal health traces to git).

### Test A — Watch BLE `0x180D` Broadcast -> Chrome Web Bluetooth (~30 min, $0, 0 Xcode)
*Resolves: `c6a897a` open Mac Chrome check + `f9f9dea`/`fed9d0a` watchOS 27 Series 10 workout HR cadence check.*

1. Install free **HeartTX** (or **Watch HRM BLE**) on the Apple Watch (no iPhone app).
2. Start HeartTX on the Watch, then **power off the iPhone** (or turn Airplane Mode ON with Bluetooth & Wi-Fi OFF on the iPhone) to prove zero phone relay.
3. Open `https://mirrxor.com` in **Chrome** on the Mac (tests live site Permissions-Policy headers simultaneously). Open DevTools Console (`View -> Developer -> JavaScript Console`, type `allow pasting` if prompted) and run:
   ```js
   sensor = await navigator.bluetooth.requestDevice({ filters: [{ services: ["heart_rate"] }] });
   service = await (await sensor.gatt.connect()).getPrimaryService("heart_rate");
   pulse = await service.getCharacteristic("heart_rate_measurement");
   let last = 0, worst = 0, changes = 0, prevBpm = null, total = 0;
   pulse.addEventListener("characteristicvaluechanged", () => {
     const now = Date.now(), gap = last ? (now - last) / 1000 : 0;
     const flags = pulse.value.getUint8(0);
     const bpm = (flags & 1) ? pulse.value.getUint16(1, true) : pulse.value.getUint8(1);
     last = now; worst = Math.max(worst, gap); total++;
     if (bpm !== prevBpm) { changes++; prevBpm = bpm; }
     console.log(new Date(now).toISOString(), gap.toFixed(1) + " s", bpm + " bpm");
   });
   await pulse.startNotifications();
   ```
   *(Fallback if the Watch does not appear in the picker: open `chrome://bluetooth-internals` to inspect advertised service UUIDs, as some receivers initially see the Watch as a generic BLE peripheral.)*
4. Run for **30 minutes** (first 10 min normal desk posture, last **20 min with wrist lowered/screen dimmed**). At minute 30, evaluate `[worst, (Date.now() - last) / 1000, total, changes]`.
5. **Pass/Fail Gates:**
   - **PASS:** Watch appears in Chrome picker, first packet arrives `<30 s`, `worst < 10 s`, `(Date.now() - last)/1000 < 10 s`, AND `changes` confirms fresh Watch BPM updates roughly every ~5 s (refuting watchOS 27 missing-sample bug).
   - **Decision if PASS:** Enable `sensor.js` Web Bluetooth in `mirrxor.com` and document *"Works with HeartTX / Watch HRM BLE (opt-in live display)"* alongside chest straps.
   - **Decision if FAIL:** Keep `sensor.js` for BLE chest straps & Garmin watches only; rely on Test B (Shortcut/Conduit) for Phase 1 Apple Watch.

### Test B — Apple Shortcut Watch-to-iPhone Sync Delay & Lock-Screen Behavior (~20 min, $0, 0 Xcode)
*Resolves: `f9f9dea` Gate G6 (Watch->iPhone delay vs 30 min window), Shortcut millisecond/prompt behavior, and `1f12d83` 3-timestamp `Date`-header clock check.*

1. Power iPhone back on. Install `MirrXor Watch Sync` from `https://mirrxor.com` (count total taps and permission sheets; verify whether `build-shortcut.py`'s `repeat.each` loop lags on 200 samples).
2. **Trial B1 (Unlocked iPhone):** Start a **5-minute Apple Watch workout** (e.g. Indoor Walk) while recording MirrXor webcam in Chrome. Record exact wall time `T_stop` when ending/discarding the Watch workout. With iPhone **unlocked**, tap the Shortcut at `T_stop + 1 min`, `+2 min`, `+5 min`, `+10 min` until all ~60 workout HR samples (at ~5 s cadence) appear. Record:
   - Exact delay `T_visible - T_stop` until `>=90%` of workout samples arrive in HealthKit.
   - Whether `start` and `end` carry real non-`.000` milliseconds (`yyyy-MM-dd'T'HH:mm:ss.SSSXXXXX`), matching list order, and exact `Source` string.
   - 3-timestamp clock check: compare iPhone `Current Date` (before & after request) against `mirrxor.com` HTTPS `Date` header (`|phone - server|` and round-trip latency).
3. **Trial B2 (Locked iPhone at 5 min vs 15 min):** Lock iPhone and run a personal time-based Shortcut automation (with *"Allow Running When Locked"* ON) at **+5 min locked** and **+15 min locked**, plus one click via **macOS iPhone Mirroring** while locked. Confirm whether +5 min succeeds, +15 min fails (`errorDatabaseInaccessible`), and whether Mirroring unlocks HealthKit reads.
4. **Pass/Fail Gates:**
   - **PASS (Phase 1 Shortcut Cleared):** Watch workout yields `>=10` samples/min (~5 s cadence), `T_visible - T_stop < 30 min` (ideally `<5 min`), clock check stays `<5 s`, and payload preserves `[start, end, bpm, source]` cleanly.
   - **Decision:** If `T_visible - T_stop` is `>15 min` (or variable), **ship 24-hour local window retention first** before promoting Shortcut/Conduit as Phase 1 default.

### Test C — ECG/Chest Strap vs Apple Watch Optical Lag & Clock-Skew Calibration (~15 min, can overlap Trial B1)
*Resolves: `1f12d83` open Watch lag constant (`0–12 s` Series 2 vs current Watch) and validates steady-state vs recovery pairing.*

1. Wear a **BLE chest strap** (e.g. Polar H10 streaming `0x180D` + R–R intervals directly into Chrome on Mac) **simultaneously** with the **Apple Watch** (running a workout) while facing the **MirrXor webcam** (Chrome on the same Mac).
2. Execute one structured **12-minute protocol**:
   - **Minutes 0–3:** Seated quiet rest (steady baseline).
   - **Minutes 3–5:** Brief step-up / squats to raise HR `+30 to +45 BPM` above rest (keep face framed on return).
   - **Minutes 5–12:** Seated quiet recovery (captures steep `0.3–1.8 BPM/s` drop through calm steady state).
3. Export both streams (Chrome BLE R–R + camera CSV on Mac's clock; Apple Watch workout samples via Shortcut / Apple Health XML export) plus the 3-timestamp `Date`-header clock check from Test B.
4. Compute cross-correlation lag `Δt` (Watch HR timestamp minus strap 20 s R–R mean timestamp) during the minute 5–8 recovery slope and verify residual error at minute 0–3 & 9–12 steady rest under both `window_center = watch_time` (`0 s`) and `window_center = watch_time - 6 s`.
5. **Pass/Fail Gates:**
   - **Steady validation:** At steady rest (`conservative_bracket_gate` passing), Watch vs strap vs camera bias stays within `<2 BPM` with `clock_skew <= 5 s`.
   - **Lag constancy decision:**
     - If measured Watch optical lag is **constant within `±1 s`** across rise and recovery, MirrXor can subtract that calibrated lag and unlock Phase 2 live LAN clock-exchanged pairing up to **`0.71 BPM/s`** (justifying building the 2+2 LAN clock exchange).
     - If Watch optical lag varies by **`>±2 s`** (matching Roberts 2020's 0–12 s spread), **do NOT invest in sub-second clock sync for Apple Watch**; lock Watch comparisons permanently to steady-state (`<=5 s` wall-clock check) and use **BLE chest straps** for dynamic/recovery calibration.

---

## 7. Contradictions Resolved Table

Every conflict uncovered across the 8 sprint branches and `origin/main` (`82d05c1`) is reconciled explicitly below.

| # | Conflict Topic | Conflicting Claim A | Conflicting Claim B / Authoritative Evidence | Authoritative Resolution & Action |
|---|---|---|---|---|
| **1** | **Apple Watch BLE `0x180D` broadcast** | `fed9d0a` (`sprint-watch-bonjour-wc`) called Watch BLE peripheral broadcast **"closed"** because watchOS/macOS 27.3 SDK marks `CBPeripheralManager` unavailable. | `c6a897a` (`sprint-watch-ble-continuity`, refuting H5) & `f9f9dea` proved **Watch-only App Store apps DO broadcast `0x180D` live without an iPhone** on watchOS 27.0.1 (**HeartTX**, **HeartBLE**, **Watch HRM BLE**, **心率广播** v4.4) via Obj-C runtime dispatch. | **Blocked on paper, works in the field (fragile).** MirrXor **must NOT** ship `CBPeripheralManager` in its own Watch app (App Review `2.5.1` + breakage risk), **but CAN** treat third-party Watch BLE apps as opt-in Chrome Web Bluetooth display inputs after **Test A** passes. |
| **2** | **Free Personal Team HealthKit signing** | `watch_reference/README.md` (lines 33 & 208 on `82d05c1`) states free Personal Teams **cannot** provision `com.apple.developer.healthkit` on physical devices. | `0af0537`, `fed9d0a`, and `38fd7ec` verified Apple's live iOS/watchOS capability matrices grant **HealthKit** (plus background modes & Bonjour) to free Personal Teams (confirmed by `stress_watch` and `pulse-on-mac`). | **`watch_reference/README.md` is wrong.** The real free-team blockers are **7-day expiry, 3-device limit, own-devices-only Xcode SLA § 2.2/2.4, and no CloudKit/Push/TestFlight/Notarization**. Correct `watch_reference/README.md`. |
| **3** | **Unnotarized Mac DMG first-run instructions** | `mac_app/README-First-Run.txt` (line 4 on `82d05c1`) instructs users to *"right-click MirrXor -> Open"*. | `38fd7ec` (`sprint-watch-distribution-path`) confirmed Apple **removed Control/right-click -> Open in macOS 15** (the oldest macOS MirrXor supports). | **`README-First-Run.txt` fails on every supported Mac.** Update immediately to the 13-step *System Settings -> Privacy & Security -> Open Anyway* path; pay $99/yr to notarize DMG for grandmom-simple 7-step install. |
| **4** | **MirrXor Shortcut push endpoint & payload** | `f9f9dea` (branched off `cf835de`) stated *"MirrXor has no address that accepts readings"*. | `adadbb6` landed on `origin/main` (`82d05c1`) shipping signed `MirrXor-Watch-Sync.shortcut` + `/api/shortcut/push` (up to 200 HR + 200 SpO₂ rows with `start|end|value|unit|source` in ms + UTC offset). | **Web Shortcut endpoint exists on `main`,** but **3 gaps remain:** (1) add `1f12d83`'s 3-timestamp `Date`-header clock check & test bulk `Get Details` vs `repeat.each`, (2) fix `correlation.js` `parseHealth` (still drops `end`/`source` on file/paste) + 30-min window limit, (3) **Mac app** still lacks a local webhook receiver. |
| **5** | **Oura cadence: API vs Apple Health** | `docs/wearables.md` and `f9f9dea` state Oura API is 5-min cadence and call Apple Health (1-min intervals) "finer" than Oura's API. | `625896a` (`sprint-android-oura-bridges`) and `1f12d83` (citing Apple 2026 HR Study Table 1 + 3 field logs) showed Oura API emits **`workout` readings every ~5 s** during an active Oura workout (while resting API is ~5 min). | **Split rest vs workout:** At rest, Apple Health (1 min) is finer than Oura API (~5 min) — session summary only. During an **Oura App Activity**, Oura API (~5 s) is finer than Apple Health (1 min), though undocumented and still delayed + terms-gated. |
| **6** | **Oura API Terms & Section 7(c) warning** | `origin/main` (`webapp/lib/oura.mjs`) ships Oura OAuth comparison with no Terms guardrails in `docs/wearables.md`. | `625896a` + live Oura API Agreement (June 8, 2026) §§ **3(m), 4(a), 4(c), 4(d)** restrict storage/caching, eval, benchmarking, and AI model training without written consent; **§ 7(c)** bars public statements regarding the Agreement without Oura's prior written approval. | **HOLD Oura to ephemeral on-screen display only** (zero feedback storage, calibration, training, or benchmarks, including Oura-sourced HealthKit/HC rows) until Oura consents in writing. **Do not make public statements about the Oura API Agreement (§ 7(c)).** |
| **7** | **Google Health API v4 `google-sources`, `:reconcile`, and CASA exemption** | `625896a` flagged conflicting Google docs on whether `google-sources` includes Health Connect, and left open whether a pure browser SPA is exempt from the $500–$4,500/yr CASA audit. | `84b0311` (`sprint-google-health-web-api`) checked live Discovery `rev 20261217` + Google Trust & Safety docs: (a) `:reconcile` **strips `dataSource`** (`list` preserves it), (b) `list` rejects `?startTime`/`endTime` (needs AIP-160 `filter`), (c) `beatsPerMinute` is JSON-stringified `int64`, (d) **no automatic SPA CASA exemption exists**. | Always call **`list`** (`GET .../dataPoints`) with **`users/me/dataSourceFamilies/all-sources`** + AIP-160 `filter`, parse string `int64` BPM, filter `dataSource.platform` client-side, isolate in a **separate GCP project**, and cap at **`<=100` test users ($0)** unless budgeting CASA ($500–$4,500/yr) or getting written Trust & Safety exemption. |
| **8** | **Clock skew limit (1 s vs 5 s) & camera window centering** | Repo trace contract (`experiments/clock`) and `steady_gate.py` required `<=1 s` clock accuracy; `webapp/public/correlation.js` centers the 20 s camera window at `watch_timestamp + 0 s`. | `1f12d83` simulated `conservative_bracket_gate` under real clock skew and Roberts 2020 Watch lag (0–12 s, mean 8.4 s): steady labels pass `<2%` error up to `±7 s` (safe gate: **`<=5 s`**), while unchecked phones fail (p90 = `20.8 s`). | Relax steady-state clock gate from `1 s` to **`5 s`** (keep `100 ms` for calibration only), **require** a clock-agreement check (never trust unchecked wall clocks), and shift camera window centering to **`watch_timestamp - 6 s`**. |
| **9** | **iOS HealthKit plist & pre-prompt screen (`preflight.py` vs App Review)** | `watch_reference/preflight.py` (line 476) forbids `NSHealthUpdateUsageDescription` on the iPhone target; Watch app shows Cancel before its Health prompt; `mirrxor.com` says *"Experimental · research only"*. | `38fd7ec` documented `ITMS-90683` upload rejection without `NSHealthUpdateUsageDescription`, 6 Nov–Dec 2026 rejections under `5.1.1(iv)` for Cancel/Skip on pre-permission screens, and `5.1.3`/`2.2` triggers on *"research study"* / *"experimental"* copy. | Before any Phase 2 App Store submission: add `NSHealthUpdateUsageDescription` (update `preflight.py`), use a single neutral **"Continue"** pre-prompt screen (study consent on an earlier screen if applicable), and align website copy with the store listing. |
| **10** | **iCloud CloudKit vs iCloud Keychain** | Temptation to stream Watch readings through private encrypted CloudKit (`0af0537` H2 initially expected Conditional Go for owner's own devices). | `0af0537` proved License `3.3.3(D)` + `3.3.7(D)` + Attachment 4 and Guideline `5.1.3(ii)` forbid health info in iCloud (even encrypted, even on private DB). Conversely, **iCloud Keychain** carrying only a random 256-bit key puts zero health data in iCloud. | **Hard No-Go** on any health readings in CloudKit or iCloud Drive. Use **iCloud Keychain (key-only)** + local-network Bonjour/HTTPS (`HYB`) for zero-QR Phase 2 pairing across devices on the same Apple Account. |

---

## 8. Source Branch Provenance Index

| # | Branch | Commit | Primary Deliverable Reviewed |
|---|---|---|---|
| 1 | `origin/qxlsz/sprint-watch-cloudkit-stream` | `0af0537` | `docs/watch-stream-cloudkit.md` |
| 2 | `origin/qxlsz/sprint-watch-bonjour-wc` | `fed9d0a` | `docs/watch-stream-bonjour-wc.md` |
| 3 | `origin/qxlsz/sprint-watch-noxcode-bridges` | `f9f9dea` | `docs/watch-stream-noxcode-bridges.md` |
| 4 | `origin/qxlsz/sprint-watch-distribution-path` | `38fd7ec` | `docs/watch-stream-distribution.md` |
| 5 | `origin/qxlsz/sprint-watch-ble-continuity` | `c6a897a` | `docs/watch-stream-ble-continuity.md` |
| 6 | `origin/qxlsz/sprint-watch-clock-drift` | `1f12d83` | `docs/watch-stream-clock-drift.md` |
| 7 | `origin/qxlsz/sprint-android-oura-bridges` | `625896a` | `docs/wearable-android-oura-bridges.md` |
| 8 | `origin/qxlsz/sprint-google-health-web-api` | `84b0311` | `experiments/google_health_web/README.md` |
