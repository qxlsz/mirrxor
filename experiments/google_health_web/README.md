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

**Final Verdict: CONDITIONAL-GO (Owner / `<=100` Test Users Only, Separate Google Cloud Project)**

- **Preregistration lock commit:** `b0f3248` (pushed before any live web search or prototype code).
- **Live verification date:** 2026-12-29 / 2026-12-30 UTC against live Google official documentation (`developers.google.com`, `support.google.com`), the live Google Health API v4 Discovery document (`https://health.googleapis.com/$discovery/rest?version=v4`, revision `20261217`), and a live unauthenticated CORS preflight check against `https://health.googleapis.com`.
- **Headline honesty check:** Item 440's core technical claim **holds** — Google has an active, non-deprecated **Google Health API v4** (`health.googleapis.com/v4/`) completely distinct from the sunsetting Google Fit REST API, its free Google Health mobile app syncs Android **Health Connect** (and iOS **Apple Health / HealthKit**) into Google's cloud, and `health.googleapis.com` returns live browser CORS headers for `https://mirrxor.com`. **However**, for **public launch (`>100` users)**, heart-rate access sits behind a **Restricted** OAuth scope requiring Google Trust & Safety app verification **and** an annual third-party **CASA Tier 2/3** security assessment (**$500–$4,500 USD/year**, 2–6 weeks) with **no automatic/self-certified client-side browser exemption**. Therefore, MirrXor should treat this route as **Conditional-Go (owner + `<=100` manually added personal-account test users in a separate Google Cloud project)** unless budgeting annual CASA certification or receiving written Google Trust & Safety confirmation of a pure browser-only exemption.

### 6.1 Gate Scorecard (Against Locked Criteria)

| Gate | Verdict | Primary-Source Evidence |
|---|---|---|
| **V1: Active Non-Deprecated REST API (Not Google Fit)** | **PASS** | Live **Google Health API v4** (`https://health.googleapis.com/v4/`, Discovery rev `20261217`, docs updated Dec 2026) is the active successor to the Fitbit Web API and the official migration target from Google Fit. Conversely, [`developers.google.com/fit/rest`](https://developers.google.com/fit/rest) (updated `2026-12-18 UTC`) explicitly warns that Google Fit API new sign-ups closed **May 1, 2024** and Google Fit APIs (including Fit REST) will be deprecated during 2027. Self-serve GCP enablement is documented at [`developers.google.com/health/setup`](https://developers.google.com/health/setup) (`2026-12-17 UTC`). Local datastore cloud sync (Android Health Connect via `WorkManager` 15-min baseline + immediate on app-open/pull-to-refresh; iOS HealthKit via `HKObserverQuery`) is officially documented at [`developers.google.com/health/data-management/sync/local-datastores`](https://developers.google.com/health/data-management/sync/local-datastores) (`2026-12-02 UTC`). Live `OPTIONS` preflight on `https://health.googleapis.com/v4/users/me/dataTypes/heart-rate/dataPoints` with `Origin: https://mirrxor.com` returned `HTTP/2 200` with `access-control-allow-origin: https://mirrxor.com` and `access-control-allow-headers: authorization`. |
| **V2: Exact OAuth 2.0 Scopes & Separate-Project Isolation** | **PASS** | Exact scope URI for both `heart-rate` and `oxygen-saturation` (confirmed in [`scopes`](https://developers.google.com/health/scopes) `2026-11-10 UTC`, [`filters`](https://developers.google.com/health/filters) `2026-12-16 UTC`, [`vitals`](https://developers.google.com/health/data-types/vitals) `2026-12-17 UTC`, and live Discovery JSON `rev 20261217`): **`https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly`**. No heart-rate-only scope exists — this scope bundles **17 vitals/measurement data types** (requiring prominent pre-consent disclosure). Both [`health/setup`](https://developers.google.com/health/setup) and [`support.google.com/cloud/answer/13464018`](https://support.google.com/cloud/answer/13464018) confirm that adding unverified restricted scopes to an existing production GCP project (`MIRRXOR`, which uses only non-sensitive `openid email profile`) triggers an unverified-app warning and 100-user cap on production sign-in — making a **separate Google Cloud project mandatory**. Google Workspace accounts are **not** supported by the Google Health mobile app; OAuth must use `User type = External` with personal Google Accounts, and apps should call `GET /v4/users/me/identity` to detect `400 ACCOUNT_NOT_LINKED`. |
| **V3: Verification, User Cap & CASA Tier 2/3 Audit** | **CONDITIONAL-GO (<=100 Test Users Only)** | Most Google Health scopes are **Restricted** ([`app-verification`](https://developers.google.com/health/app-verification), `2026-11-04 UTC`). **Testing mode (`<=100` test users):** Free ($0), no verification and no CASA required ([`restricted-scope-verification`](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification), `2026-11-18 UTC`), but requires manually listing up to 100 personal Google Account emails, clicking through Google's tester warning screen, 7-day refresh token expiration (`~1 h` access tokens), and 250 QPS total cap (`2.5 QPS/user`, [`rate-limits`](https://developers.google.com/health/rate-limits)). **Public launch (`>100` users):** Requires Google Trust & Safety OAuth verification (verified domain, privacy policy with exact Limited Use statement, YouTube demo video, prominent in-app disclosure) **plus annual CASA Tier 2 (AL1, 2–3 weeks) or Tier 3 (AL2, 4–6 weeks) security assessment ($500–$4,500 USD/year)** ([`app-verification`](https://developers.google.com/health/app-verification), [`support.google.com/cloud/answer/13465431`](https://support.google.com/cloud/answer/13465431)). Although Google's general OAuth guide and Health Data Policy phrase CASA around server transit / transferring data off the user's device, `health/app-verification` states CASA as a mandatory second step for restricted Health scopes and Google provides **no automatic client-side/SPA exemption** — any exemption must be adjudicated by Trust & Safety and is forfeited immediately if tokens or readings touch MirrXor's backend. Policy ([`health-api-developer-user-data-policy`](https://developers.google.com/health/policies/health-api-developer-user-data-policy), `2026-03-24 UTC`) permits user-facing personal health monitoring/comparison, prohibits medical-device/HIPAA/ad uses, and restricts human-subjects research (IRB required) and off-feature AI/model training; readings must stay local for user-facing display. |
| **V4: `[start, end, bpm, source]` Provenance & SpO2 Fidelity** | **PASS (with 3 critical schema catches)** | Verified directly against live Discovery JSON (`rev 20261217`): `heart-rate` is a Sample type with storage resolution up to **1 second** (Fitbit/Pixel Watch), carrying `sampleTime.physicalTime` (RFC 3339 `google-datetime`), `sampleTime.utcOffset` (`google-duration`, e.g. `"-28800s"`), `beatsPerMinute` (`int64` `[1, 300]` serialized as a **JSON string**, e.g. `"72"`), optional `metadata.{motionContext, sensorLocation}`, and (on `list`) full `dataSource` (`platform`: `FITBIT`/`HEALTH_CONNECT`/`HEALTH_KIT`/etc., `recordingMethod`: `ACTIVELY_MEASURED`/`PASSIVELY_MEASURED`/`DERIVED`/`MANUAL`/`UNKNOWN`, `application.packageName` e.g. `com.sec.android.app.shealth` or `com.ouraring.oura`, `device.{formFactor, manufacturer, displayName}`). `oxygen-saturation` (`sampleTime`, `percentage` `[0, 100]`) is **sleep-only** (1-min cadence with `<50%` confidence / motion artifacts filtered server-side) on Fitbit/Pixel Watch; `daily-oxygen-saturation` is a daily sleep summary. |

### 6.2 Three Critical Schema & Documentation Discrepancies Caught Live

1. **Use `list`, NOT `:reconcile`, for provenance:** In the live Discovery JSON (`rev 20261217`), `DataPoint` (returned by `GET .../dataPoints`) contains `dataSource`, whereas `ReconciledDataPoint` (returned by `GET .../dataPoints:reconcile`) **omits `dataSource` completely**. MirrXor must query `list` whenever source/device/manual-entry attribution matters.
2. **Prose vs Discovery query parameter mismatch:** Example URLs in [`vitals.md`](https://developers.google.com/health/data-types/vitals) erroneously show `?startTime=...&endTime=...`, whereas the authoritative Discovery JSON (`users.dataTypes.dataPoints.list`), REST reference (`2026-12-03 UTC`), and [`filters`](https://developers.google.com/health/filters) (`2026-12-16 UTC`) prove `list` only accepts `filter`, `pageSize` (default 1440, max 10000), `pageToken`, and `dataSourceFamily`. Time bounds must use AIP-160 snake_case filters (`heart_rate.sample_time.physical_time >= "..." AND heart_rate.sample_time.physical_time < "..."`) with only `>=`, `<`, and `AND`.
3. **Live contradiction on `google-sources` vs Health Connect + `int64` string BPM:** `filters` (`2026-12-16 UTC`) and `list` REST ref (`2026-12-03 UTC`) state `users/me/dataSourceFamilies/google-sources` includes Health Connect, while `local-datastores` (`2026-12-02 UTC`) states `google-sources` excludes Health Connect and only `all-sources` includes it. Safe rule: always query `users/me/dataSourceFamilies/all-sources` (full resource URI — short strings return `400 INVALID_ARGUMENT`) and filter `dataSource.platform` client-side. Also note `beatsPerMinute` is protobuf `int64`, serialized as a **JSON string** (`"72"`), not guaranteed to be a JSON number.

### 6.3 Pre-Search Prediction Calibration

| # | Prediction | Outcome |
|---|---|---|
| P1 | Active Google Health API v4 distinct from sunsetting Google Fit REST API | **Held.** Live v4 Discovery `rev 20261217`; Fit REST sign-ups closed May 2024, deprecation slated for 2027. |
| P2 | Bundled Restricted vitals read scope (no HR-only scope) | **Held.** `.health_metrics_and_measurements.readonly` bundles 17 data types and is Restricted. |
| P3 | Testing mode (`<=100` users, free, no CASA, 7-day refresh tokens) vs public CASA Tier 2/3 ($500–$4,500/yr) | **Held.** Confirmed verbatim across `health/setup`, `health/app-verification`, and `restricted-scope-verification`. |
| P4 | Separate GCP project mandatory to protect existing `MIRRXOR` Google Sign-In | **Held.** Confirmed in `health/setup` and `support.google.com/cloud/answer/13464018`. |
| P5 | Live v4 schema preserves RFC 3339 timestamps, BPM, `DataSource` provenance; SpO2 sleep-only | **Held (with key catches).** `dataSource` exists only on `list` (not `:reconcile`), and `beatsPerMinute` is JSON-stringified `int64`. |
| P6 | Verdict: Conditional-Go (owner / `<=100` test users only) | **Held.** |

### 6.4 Isolated Prototype & Single-Threaded Verification

All prototype files live strictly under `experiments/google_health_web/` with **zero edits to `webapp/`**:

- [`oauth.mjs`](oauth.mjs): Exact verified scope constants, mandatory separate-GCP-project & CASA production-gate guard (`assertSeparateProjectConfig`), PKCE `S256` auth URL builder (`buildAuthorizationUrl`), browser-direct GIS Token Model config (`buildGisTokenClientConfig`), and policy-compliant pre-consent disclosure generator (`buildConsentDisclosure`).
- [`query.mjs`](query.mjs): Live Discovery-faithful `list` URL & AIP-160 snake_case physical-time filter builder (`buildDataPointsListUrl`, `buildTimeRangeFilter`), `all-sources` full-URI default (`formatDataSourceFamily`), `/v4/users/me/identity` helper (`buildIdentityUrl`), and structured error classifier (`classifyGoogleHealthError`).
- [`parser.mjs`](parser.mjs): Strict fail-closed HR & SpO2 response parser (`parseHeartRateResponse`, `parseOxygenSaturationResponse`, `parseDailyOxygenSaturationResponse`) handling stringified `int64` `beatsPerMinute`, RFC 3339 + `google-duration` `utcOffset`, full `DataSource` provenance normalization (`platform`, `appId`, `deviceFormFactor`/`Manufacturer`/`DisplayName`, `recordingMethod`, `isManual`), default exclusion of `MANUAL` entries, `[start, end, bpm, source]` projection (`toHrTuple`), and provenance-preserving MirrXor correlation adapter (`toCorrelationSamples`).
- [`test/google_health_web.test.mjs`](test/google_health_web.test.mjs): 12 unit tests covering OAuth guards, AIP-160 query generation, error classification, multi-source HR fixtures (Fitbit/Pixel Watch, Galaxy Watch via Health Connect, Oura Ring via Health Connect, Apple Watch via HealthKit, manual entry exclusion, missing-provenance reconciled fallback), and SpO2 sleep-sample + daily-summary parsing.

#### Reproducing Unit Tests (Single-Threaded, `<80 MB` RAM)

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 \
  experiments/google_health_web/test/google_health_web.test.mjs
```

Measured run (Node `v26.13.0`): **12/12 tests passed** in `27.7 ms`, peak RSS `52.3 MB` (`54,788,096` bytes, peak memory footprint `19.6 MB`, well under the `80 MB` cap).

