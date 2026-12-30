# Google Health Connect Web OAuth HR Read API — Verification & Prototype

> **Status:** Preregistration lock (committed and pushed before any live web search or prototype coding).
> **Date locked:** 2026-12-29
> **Branch:** `qxlsz/sprint-google-health-web-api` (based cleanly on `origin/main` @ `adadbb6`)
> **Triggering claim:** Item 440 (`origin/qxlsz/sprint-android-oura-bridges:docs/wearable-android-oura-bridges.md`, commit `625896a`)

---

## 1. Claim Under Independent Verification

Item 440 (`docs/wearable-android-oura-bridges.md`, commit `625896a`) reports that:

1. Google provides an active cloud REST API (`developers.google.com/health/...`, referenced at `v4/users.dataTypes.dataPoints`) backed by the free Google Health mobile app syncing Android Health Connect (and iOS Apple Health) into Google's cloud.
2. A web page can sign in with Google OAuth 2.0 and read heart-rate data directly from a browser without shipping an Android app or routing readings through MirrXor's server.
3. Each reading preserves provenance (`DataSource` / `platform` / writing app package / device metadata), Pixel/Fitbit heart rate reaches 1-second cadence, and oxygen saturation (`SpO2`) is sleep-only (1-minute cadence).
4. The heart-rate permission bundles all vitals, requires a **separate Google Cloud project** to avoid degrading MirrXor's existing Google Sign-In (`openid email profile`), caps unverified apps at 100 users, and may require a yearly outside security assessment ($500–$4,500) unless a pure browser-direct client is exempt.

**Objective:** Independently verify every part of this claim against **live official Google developer documentation** (confirming it is an active, non-deprecated API — explicitly NOT the deprecated Google Fit REST API), resolve the exact OAuth verification / CASA Tier 2/3 requirement for public launch vs `<=100` test users, verify exact `[start, end, bpm, source]` provenance fidelity in the live REST schema, and — if verified active — build an isolated pure-JS OAuth scope + HR/SpO2 parser prototype under `experiments/google_health_web/`.

---

## 2. Locked Verification Criteria (Gates)

Every criterion requires **primary-source live documentation** from Google (`developers.google.com`, `support.google.com`, Google API Discovery / REST reference). Secondary summaries or prior sprint claims are treated as leads only, never proof.

| Gate | Criterion | Pass Condition | Fail / Conditional Condition |
|---|---|---|---|
| **V1: Active Non-Deprecated REST API** | Confirm an active Google Health REST API distinct from the deprecated Google Fit REST API (`fitness.googleapis.com`), with live official reference docs and documented Health Connect cloud-sync path. | Active (GA or open developer preview), non-deprecated, self-serve enablement in Google Cloud Console (at least for testing), and officially documents Health Connect sync readable via REST. | **Fail** if deprecated/sunset, non-existent, or closed behind partner/enterprise allowlist with no individual developer testing access. |
| **V2: Exact OAuth 2.0 Scopes & Client Isolation** | Lock exact official scope URI(s) for reading HR and SpO2, confirm whether HR is bundled with other vitals, confirm browser/CORS vs server-proxy token flow, and check impact on MirrXor's existing `MIRRXOR` OAuth Web Client (`openid email profile`). | Exact live scope URI(s) confirmed; clear OAuth flow (PKCE / GIS token or server code exchange); clear ruling on separate Google Cloud project isolation. | **Fail** if no web OAuth 2.0 scope exists for reading HR from third-party web apps. |
| **V3: Verification, User Cap & CASA Tier 2/3 Audit** | Determine exact scope tier (Restricted / Sensitive), exact Testing-mode cap (`<=100` test users, token lifetime, consent warning), and Public-launch requirements: OAuth verification + CASA Tier 2 or Tier 3 security audit (cost, recurrence, and whether a browser-only client with no backend server is genuinely exempt or still subject to CASA). | **Full Go** only if public launch requires no paid CASA audit (or has an explicitly documented browser-only exemption applicable to MirrXor) and no blocking policy restriction. | **Conditional-Go (owner / <=100 test users only)** if active for testing (`<=100` test users, no CASA in Testing mode) but public launch requires paid CASA Tier 2/3, enterprise approval, or lacks a confirmed browser-only exemption. **No-Go** if even Testing mode is blocked or policy forbids MirrXor's use case. |
| **V4: `[start, end, bpm, source]` Provenance & SpO2 Fidelity** | Verify exact JSON schema for HR and SpO2 `DataPoint` / `DataSource` records in the live REST reference. | HR records explicitly carry exact start timestamp (with timezone/offset or RFC 3339 UTC + offset), end timestamp or instant semantics, numeric BPM, and structured provenance (`source`: platform/origin, writing app/package, device type/model where present, manual-entry flag where present). SpO2 schema & awake-vs-sleep availability verified honestly. | **Fail** if timestamps lack timezone/precision, BPM cannot be parsed unambiguously, or third-party Health Connect / manual-entry provenance is stripped. |

---

## 3. Locked Decision Rule

1. **Go (Public-ready):** V1, V2, V3 (Full Go), and V4 all pass. Prototype is built under `experiments/google_health_web/`.
2. **Conditional-Go (Owner / `<=100` test users only):** V1, V2, and V4 pass, and Testing mode (`<=100` test users) is self-serve and free, **but** V3 finds that public launch requires restricted-scope verification + paid annual CASA Tier 2/3 (or lacks a verified browser-only exemption), OR requires partner/production enrollment. Prototype is built under `experiments/google_health_web/` and explicitly gated as **owner / test-user mode only** with a separate Google Cloud project.
3. **No-Go:** V1 fails (deprecated, closed/partner-only even for testing, or no Health Connect cloud read via web OAuth), V2 fails, V3 forbids MirrXor's wellness/comparison use case even in testing, or V4 fails. No misleading integration prototype is recommended; exact primary evidence is documented.

---

## 4. Pre-Search Predictions (Recorded Before Live Lookup)

| # | Prediction | Confidence |
|---|---|---:|
| P1 | The Google Health API (`developers.google.com/health`, v4 REST) is real, active, and distinct from the deprecated Google Fit REST API (which sunset/deprecated earlier), unifying Fitbit + Health Connect cloud sync. | 80% |
| P2 | Reading heart rate requires a bundled vitals read scope (not a heart-rate-only scope) classified as a **Restricted** OAuth scope. | 85% |
| P3 | Testing mode allows up to 100 explicitly added test users without CASA or verification (with an "unverified app" warning and short-lived refresh tokens), whereas public launch (>100 users) requires Google OAuth verification AND CASA Tier 2 (or Tier 3) unless a narrow local-only/no-server exemption applies — and Google's Health API policy likely still enforces strict review or CASA for web apps. | 80% |
| P4 | Adding a restricted health scope to MirrXor's existing `MIRRXOR` Google Cloud project would trigger unverified-app warnings / user caps on existing `openid email profile` sign-in, making a separate GCP project mandatory. | 90% |
| P5 | Live v4 `DataPoint` schema includes RFC 3339 timestamps (instant or interval `[start, end]`), numeric BPM, and a `DataSource` reference carrying `platform`, application/package identifier, and device info, while SpO2 is sleep-only (not continuous awake daytime readings). | 80% |
| P6 | Final verdict will be **Conditional-Go (owner / `<=100` test users only)** rather than unrestricted public Go. | 75% |

---

## 5. Planned Prototype Scope (Executed Only If V1–V2 & V4 Pass)

All code stays strictly isolated inside `experiments/google_health_web/` (zero edits to `webapp/`):

- `oauth.mjs`: Pure-JS ESM Google Health OAuth 2.0 scope registry, separate-project config validation, PKCE/state authorization URL builder (and GIS token-client descriptor), plus user-facing scope-breadth disclosures.
- `parser.mjs`: Pure-JS ESM strict REST response parser for Google Health HR and SpO2 responses, normalizing to canonical `{ start, end, bpm, source }` (and SpO2 `{ start, end, spo2Pct, source }`) records with full provenance preservation (`platform`, `appId`, `deviceType`, `deviceManufacturer`, `deviceModel`, `recordingMethod`, `isManual`, `dataSourceId`) and fail-closed validation.
- `query.mjs`: Pure-JS ESM query URL/body builder matching the exact live REST endpoint, pagination token handling, and time-window/source-filtering guards.
- `test/google_health_web.test.mjs`: Schema-faithful single-threaded Node test suite (`OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1`, `<80 MB` RAM).

---

## 6. Verification Findings

*Pending live verification against official Google developer documentation (to be populated in the next commit after this preregistration lock is pushed).*
