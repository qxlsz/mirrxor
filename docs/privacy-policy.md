# MirrXor Privacy Policy

**MirrXor — Built by Blood**<br>
**Effective date:** December 29, 2026<br>
**Applies to:** The MirrXor web dashboard (`https://mirrxor.com` and `/pair`), the MirrXor macOS app (`MirrXor.app` / `MirrXor-arm64.dmg`), the optional iPhone and Apple Watch companion (`WatchReference` / `IndoorWalk`), the signed **MirrXor Watch Sync** iOS Shortcut, and optional MirrXor Studio clip staging (`tools/studio_ingest`).

MirrXor is an experimental research platform that estimates pulse rate from facial skin color changes (POS, plane-orthogonal-to-skin) for comparison with wearable readings. **MirrXor is not a medical device** and must not be used for diagnosis, treatment, monitoring, or health decisions. Use MirrXor alone with informed consent.

---

## 1. Core Privacy Defaults

- **Zero camera video leaves your device by default.** Both the browser dashboard and the Mac app process webcam frames strictly in local memory and discard them immediately. MirrXor never records camera video.
- **Microphone stays OFF.** MirrXor requests no microphone permission and creates no audio input.
- **No account required for core use.** Camera pulse estimation, manual wearable entry, and local file import work without signing in to Google or any other service.
- **No advertising, no data resale, and no third-party ad or analytics trackers.** MirrXor serves no third-party advertising SDKs, behavioral trackers, or cross-site analytics scripts.

*Note on ordinary network traffic:* Loading `https://mirrxor.com` in a browser or opting into any off-device feature below creates standard HTTP/TLS network metadata (such as your IP address and browser headers) processed by our hosting infrastructure.

---

## 2. Recorded Locally (Stays on Your Device)

Unless you explicitly enable and trigger one of the off-device features in Section 3, all measurement data stays on your device:

| Component & Feature | What is stored locally | Retention & clearing |
| --- | --- | --- |
| **Web dashboard — Live camera** | Camera frames are processed in memory and never saved. Up to **30 minutes** of numeric camera and wearable readings stay in tab memory. | Cleared immediately when you click **Stop** or close/leave the tab. |
| **Web dashboard — Keep camera windows** | Opt-in before stopping: retains up to **30 minutes** of numeric camera intervals in tab memory for delayed wearable comparison. | Expires **30 minutes** after Stop, or earlier on a new camera run, **Clear comparison**, or page exit. |
| **Web dashboard — In this tab** | Opt-in under **04 · Account & feedback** (when signed in) before starting the camera: keeps a draft numeric summary (last camera estimate, matching Watch reading within 2 s if available, session duration, sample count, and fraction of seconds with estimates, covering up to 30 minutes) in tab memory. | Expires **30 minutes** after Stop, or earlier on **Discard summary**, turning off local retention, a new camera run, revocation, sign-out, or page exit. Sends nothing on its own. |
| **Web dashboard — Local imports, clipboard & Export CSV** | Uploaded/pasted CSV, JSON, Android Health Connect JSON, or flat Apple Health XML files (up to 4 MiB / 50,000 samples) and **MirrXor Clipboard** pastes are parsed entirely inside your browser tab. **Export CSV** writes a local file (`source`, Unix ms timestamp, `bpm`, provisional status) to your device. | Stays in tab memory until cleared/closed; exported CSV files stay on your disk until you delete them. |
| **Mac app (`MirrXor.app`) — Live session & Comparison trace** | Camera frames are processed in memory; no video or audio is saved. Live estimates and typed, CSV-imported, or LAN-linked Watch comparisons stay in memory. Opt-in **Comparison trace** (enabled before Start via **Settings & Consent**) records numeric windows, quality metrics, withheld reasons, camera category (never hardware device name or ID), and provisional pairs in memory; centered 10 Hz green signal samples (`green_ac_10hz`) require a separate checkbox. | **Pause / Stop** releases the camera and keeps numeric session results in memory for review/export. **Reset**, minimize, hide, or window close discards the in-memory session and turns off Trace. |
| **Mac app — Preview, Pairs UTC & Settings** | **Preview** saves local JSON (and separately offers a research-copy checkbox for manual delivery by you); **Pairs UTC** saves a local CSV with absolute UTC timestamps. Neither uploads data. Only the **Auto-check updates at launch** toggle (off by default) persists in local macOS preferences (`QSettings`). **Personalize** is paused and writes no new profiles; any legacy profile from an earlier version remains at `~/Library/Application Support/MirrXor Pulse` until erased. | Saved files remain where you put them until you delete them and empty Trash. Legacy profiles remain until you click **Erase profile**. |
| **iPhone & Apple Watch (`WatchReference` / `IndoorWalk`)** | **Desk · Health sync** reads Apple Watch heart-rate samples from Apple HealthKit with read-only permission. Only verified Apple Watch samples qualify; unknown and excluded sources are skipped, showing only aggregate non-identifying exclusion counts. **Recent interval preview** and **Share CSV** operate purely in memory via `CoreTransferable` with zero app-written temporary CSV files. Optional **Indoor Walk** on Apple Watch runs a temporary `HKWorkoutSession` only when started explicitly and discards the workout builder on stop without saving a workout (Apple Watch / Health may independently keep sensor samples recorded during a workout). | **Clear preview**, changing the interval, starting a relay, or backgrounding cancels in-flight reads, clears the preview, and revokes the share handle. |

---

## 3. Sent from This Device (Opt-In Off-Device Features)

Nothing leaves your device automatically. Each off-device feature requires a separate, explicit user action:

### 3.1 Local Wi-Fi iPhone-to-Mac Pairing (`Link iPhone`)
- **What is sent:** Apple Watch heart-rate BPM and UTC measurement timestamps sent directly from your iPhone (`WatchReference`) to your Mac (`MirrXor.app`) over the private RFC1918 local network interface you select.
- **Protection & lifetime:** Encrypted directly device-to-device with TLS 1.2+ using an ephemeral self-signed P-256 certificate pin and a single-use 128-bit bearer token carried in the private pairing link. Sessions end after at most **15 minutes**, or immediately on **Stop sharing**, **End link**, **Pause / Stop**, or backgrounding the iPhone app. No MirrXor cloud server is involved.

### 3.2 Live Encrypted Web QR Relay (`/pair`)
- **What is sent:** Heart-rate BPM, measurement timestamp, and source label (`watch` or `manual`) from your phone to your browser tab via `https://mirrxor.com`.
- **End-to-end encryption:** Readings are encrypted end-to-end with **AES-256-GCM** using a fresh 12-byte nonce per message and `v1:<invite>:<seq>` as associated authenticated data (AAD). The 32-byte encryption key stays exclusively in the private QR/link `#fragment` and is **never sent** to MirrXor servers or Redis.
- **What the relay sees & stores:** The relay (Vercel + Upstash Redis) stores only one-way hashes of credentials and rate-limit network identifiers (IPv4 or IPv6 `/64`), encrypted ciphertext frames (at most the latest 16 buffered frames), timestamps, and session state. Unclaimed invitations expire after **2 minutes**; active rooms expire after **25 seconds** of inactivity or at most **30 minutes** (phone sharing caps at **15 minutes**), and `POST /api/stop` deletes the room immediately.
- **Security note:** Anyone holding the full QR code or private link (including the `#fragment`) can claim an unused invitation or read/send in that session. Keep links private and clear your clipboard after pasting.

### 3.3 Signed Apple Watch Shortcut Sync (`MirrXor Watch Sync`)
- **What is sent:** When you scan **Show Apple Watch QR** (or tap **Run on this iPhone**) and approve Apple Health access and the HTTPS connection, the signed Shortcut queries Apple Health for up to **200 heart-rate samples** and up to **200 blood-oxygen samples** from the last hour (start time, end time, numeric value, unit, and source label; hard limits: 500 total samples, 10 pushes, and 256 KiB per request) and posts them over **TLS (HTTPS)** to `https://mirrxor.com/api/shortcut/push`.
- **Readability transparency:** Unlike the `/pair` relay, Shortcut payloads are **not end-to-end encrypted**. They are protected in transit by TLS and are **readable in plaintext by the MirrXor web service and its ephemeral Upstash Redis store** while queued for delivery to your dashboard tab.
- **10-minute ephemerality & active deletion:** The QR code contains a write-only capability; the separate read token stays in your browser tab. Session keys (`mx:sc:<id>`) have a hard **10-minute TTL** that is never extended. Polling immediately drains pending records, and the dashboard sends `DELETE` to erase the session key upon receipt, cancellation, **Stop**, or page exit (if page exit interrupts `DELETE`, the key expires automatically at 10 minutes). MirrXor application code logs zero query strings, tokens, or health payloads.

### 3.4 Optional Oura Ring Comparison (`Compare Oura`)
- **What is sent:** Uses OAuth 2.0 with PKCE requesting only the **`heartrate`** scope. When you click **Compare Oura**, MirrXor's HTTPS proxy receives your session `[start, end]` timestamps (at most 30 minutes) and retrieves your authorized Oura heart-rate samples (up to 5 pages) in memory to return to your tab. Webcam readings and local imports are never sent to the Oura proxy or to Oura.
- **Storage & lifetime:** The one-time OAuth PKCE flow seed in Redis expires in **5 minutes** (deleted on first use). Your Oura access token is held only in a browser `HttpOnly; Secure; SameSite=Lax` cookie scoped to `/api/oura` for at most **30 minutes** and is never stored in a MirrXor database.

### 3.5 Optional Google Sign-In (`openid`, `email`, `profile`)
- **Purpose:** Strictly optional and used **only** to authenticate your account for consented feedback submission, saved consent preferences, and receiving operator guidance. Signing in alone sends **no** camera or wearable readings.
- **Data accessed:** MirrXor uses OAuth 2.0 with PKCE and requests only the minimal standard OpenID Connect scopes: **`openid`**, **`email`**, and **`profile`**, retrieved from Google's authenticated `openidconnect.googleapis.com/v1/userinfo` endpoint (verified email required).
- **Storage & lifetime:** Your Google subject identifier (`sub`) is immediately hashed (`SHA-256("google:" + sub)`) into an opaque account ID. Your display name, verified email address, and opaque account ID are stored in a signed `HttpOnly; Secure; SameSite=Lax` session cookie (`mx_session`) valid for **24 hours (1 day)**. The temporary OAuth PKCE state in Redis (`mx:gauth:<state>`) expires after **10 minutes** or on first use. MirrXor does **not** retain Google OAuth access tokens or refresh tokens after retrieving your profile, and does **not** request or access Gmail, Google Drive, Calendar, Contacts, Photos, or any other Google account data.

### 3.6 Optional Numeric Feedback Summaries (`Send feedback`)
- **Consent gate:** Off by default. Requires signing in with Google, explicitly enabling numeric sharing (`numericTraceOptIn`) and clicking **Save choices** (stored in Upstash Redis under `mx:user:<id>`), and then explicitly clicking **Send feedback** on a reviewed summary. Saving permissions alone sends no readings.
- **What is sent:** A bounded JSON summary (maximum **2,048 bytes**) containing `estimatedBpm` (20–300), optional `wearableBpm` (20–300), `source` label, optional aggregate trace counts (`durationSec`, `samples`, `coverage`), optional plain-text `note` (maximum 280 characters—do not enter personally identifying details), any linked `studioIngestId` receipt, and optional numeric `stats` session statistics covering:
  - **Core session statistics:** `freshSec`, `warmupSec`, `withheldSec`, `lostSec`, `topWithholdCause`, `snrDb`, `watchPairs`, `maeBpm`, `biasBpm`, `modelName`, and `fps`.
  - **Camera capture & frame resolution:** `captureMode`, `captureVerdict`, `captureWidth`, `captureHeight`, and `captureBppf`.
  - **Ambient flicker preflight:** `flickerStatus`, `flickerVetoCount`, `flickerVfrDanger`, and `flickerBgPatches`.
  - **Lighting & screen glow preflight:** `cgPolicy`, `cgStatus`, `cgReason`, `cgBgVisible`, `cgWindows`, `cgFlaggedWindows`, and `cgGlowWindows`.
  - **ROI tracker telemetry:** `trackerMode` and `trackerResets`.
  Raw camera frames, full traces, and imported files are **never included**.
- **Retention:** Stored in Upstash Redis under `mx:fb:<id>`, capped at your **latest 50 reports**, alongside up to **10** operator guidance notes (`mx:guidance:<id>`, maximum 500 characters each) displayed back to you.

### 3.7 Optional Separately-Consented Replay Clips (`Upload clip to Studio`)
- **Consent gate:** Off by default and gated by an independent permission (`replayVideoOptIn`). Because MirrXor never records video itself, uploading requires manually selecting an existing local MP4, MOV, or WebM file (up to **100 MiB**) and clicking **Upload clip to Studio**.
- **Direct staging & zero cloud retention:** MirrXor mints a short-lived signed bearer token valid for **10 minutes (600 seconds)**. Your browser uploads the selected file **directly over HTTPS** to the configured MirrXor Studio ingest server (`tools/studio_ingest`), completely bypassing Vercel and Upstash Redis (**zero video retention in Vercel or Redis**).
- **Ephemeral staging & operator deletion:** Clips are written to owner-only (`0700` directory / `0600` file) encrypted local storage outside Git and are intended for temporary staging to be **deleted by the Studio operator after download** or upon your deletion request. *Honest limitation:* The ingest receiver does not automate or cryptographically attest to post-download deletion; confirm the Studio operator's identity, contact details, and retention schedule before uploading, and keep your `ingestId` receipt.

### 3.8 Optional Mac App Update Checks (`/api/mac-release`)
- **Consent gate:** Off by default. Runs only when you click **Check for updates** or opt into **Auto-check updates at launch** in **Settings & Consent → Updates…** (disabled automatically when `MIRRXOR_OFFLINE=1` or inside the offline sandbox).
- **What is sent:** A plain `GET https://mirrxor.com/api/mac-release` request over HTTPS containing **no session measurements, health data, or device identifiers**. Contacted hosts see standard HTTP metadata including your IP address.
- **Verified download:** Downloading a newer release requires a separate click and permits HTTPS only on `mirrxor.com`, `github.com`, or `objects.githubusercontent.com`. MirrXor verifies the downloaded DMG against the manifest's exact **64-character SHA-256** digest before opening it in Finder. Installation is manual.

---

## 4. HealthKit, Apple Health & Google User Data Guarantees

### 4.1 Apple HealthKit and Apple Health (Apple App Review Guideline 5.1.3)
- **Strict purpose limitation:** Health data read from Apple HealthKit or the Apple Health Shortcut is used solely to display and compare your heart-rate (and, via Shortcut, blood-oxygen) readings with your own MirrXor camera estimates or to export a local CSV at your explicit request.
- **No advertising, marketing, or data mining:** MirrXor **never** uses HealthKit or Apple Health data for advertising, marketing, data mining, or cross-app profiling.
- **No sale or third-party brokerage:** MirrXor **never** sells, rents, or transfers HealthKit or Apple Health data to third parties, data brokers, or ad networks.
- **No iCloud / CloudKit storage:** In compliance with Apple App Review Guideline 5.1.3(ii) and the Apple Developer Program License Agreement, MirrXor **never** stores or transmits HealthKit or Apple Health readings in **iCloud** or **CloudKit**.
- **Minimal permissions:** `WatchReference` requests read-only Heart Rate access (no HealthKit write permission on iPhone, no Background Delivery, no Clinical Health Records); `IndoorWalk` requests only the permissions needed when you explicitly start an indoor walking workout.

### 4.2 Google API Services User Data Policy (Limited Use) & Google Health / Health Connect
- **Limited Use compliance:** MirrXor's use and transfer to any other app of information received from Google APIs adheres strictly to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including its **Limited Use** requirements.
- **Google OAuth identity data (`openid`, `email`, `profile`):** Used exclusively to authenticate your MirrXor feedback account, persist your explicit consent flags, store your submitted feedback summaries, and show operator guidance to you. It is **never** sold, rented, used for advertising, shared with data brokers, or used to train generalized AI/ML models.
- **Google Health / Android Health Connect data:** Health Connect files imported into the web dashboard are processed **100% locally in your browser tab**, are never uploaded automatically, and are never used for advertising, marketing, resale, or third-party sharing. If MirrXor adds direct Google Health API integration in the future, this policy will be updated before launch and the same strict Limited Use, non-advertising, non-resale, and explicit-consent guarantees will apply.

---

## 5. Infrastructure & Service Providers

Only the providers required for the features you actively choose process network traffic or ephemeral state:

- **Vercel** — Hosts `https://mirrxor.com` and serverless API routes.
- **Upstash Redis** — Stores ephemeral `/pair` relay rooms (max 30 min / 25 s idle), ephemeral Shortcut buffers (hard 10-min TTL), one-time OAuth PKCE flow seeds (5–10 min), and—only if you opt in—account consent flags, up to 50 numeric feedback reports, and up to 10 guidance notes.
- **Google** — Handles OAuth 2.0 authentication only if you choose **Sign in with Google**.
- **Oura** — Handles OAuth 2.0 authentication and authorized `heartrate` queries only if you choose **Compare Oura**.
- **GitHub** — Serves release DMGs only if you manually download a Mac update hosted on `github.com` / `objects.githubusercontent.com`.
- **MirrXor Studio operator host** — Receives separately-consented replay clips directly over HTTPS only if you enable replay sharing and click **Upload clip to Studio**.

MirrXor application code logs zero health readings, bearer tokens, query strings, or session payloads, and sets `Cache-Control: no-store` and `Referrer-Policy: no-referrer` on API responses.

---

## 6. How to Revoke Access & Delete Your Data

### Web Dashboard (Current Tab & Oura)
1. Click **Stop** to clear live camera and wearable readings in memory.
2. Click **Discard summary** to erase any local draft summary and **Clear comparison** to erase retained camera windows.
3. Click **Disconnect** on Oura to clear Oura cookies immediately, then revoke MirrXor's authorization separately in your Oura account settings.
4. Overwrite or clear your clipboard if you copied a private pairing link.

### Google Account, Consent Preferences & Stored Feedback / Guidance
1. In **04 · Account & feedback**, click **Revoke and delete feedback** and confirm. This atomically disables both numeric and replay upload permissions (deleting `mx:user:<id>`), clears your local draft summary, and permanently deletes all stored feedback reports (`mx:fb:<id>`) and operator guidance (`mx:guidance:<id>`) from Upstash Redis.
2. Turning off numeric sharing and clicking **Save choices** also immediately deletes stored feedback reports and guidance (turning both flags off deletes the consent record as well).
3. **Important:** Clicking **Sign out** alone only clears your 1-day `mx_session` cookie and leaves stored feedback and consent preferences intact. Use **Revoke and delete feedback** first if you want server-side records deleted.
4. To revoke Google OAuth access directly at Google, visit [Google Account → Third-party apps & services](https://myaccount.google.com/permissions) and remove **MirrXor**.

### Staged Studio Replay Clips
1. Revoking replay permission in the web dashboard stops new upload tokens from being issued (already-issued upload tokens expire within **10 minutes**), but **does not** automatically erase clips already uploaded to the Studio host.
2. Keep your upload receipt (`ingestId`). Contact the Studio operator with your `ingestId` (and your account email or opaque account ID) to request deletion of the staged clip and your subject staging directory, and ask for written confirmation of removal including the status of any downloaded copies or backups.

### Mac App (`MirrXor.app`)
1. Click **End link** or **Pause / Stop** to close the local iPhone listener and release the camera.
2. Click **Reset**, or minimize, hide, or close the window to discard in-memory session data and turn off **Comparison trace**.
3. Open **Settings & Consent → Updates…** and uncheck **Auto-check updates at launch** to stop future update checks.
4. If you used an older build with **Personalize**, open **Personalize** and click **Erase profile** to delete `~/Library/Application Support/MirrXor Pulse`.
5. Revoke macOS permissions anytime in **System Settings → Privacy & Security → Camera** and **Local Network**.

### iPhone, Apple Watch & MirrXor Watch Sync Shortcut
1. Tap **Stop sharing** (or background the app) on iPhone to end live sharing; tap **Stop & discard** on Apple Watch to stop an Indoor Walk.
2. Tap **Clear preview** in `WatchReference` to erase in-memory heart-rate previews and revoke the CSV share handle.
3. Revoke Apple Health access anytime in iOS **Settings → Health → Data Access & Devices** (or **Settings → Privacy & Security → Health**) for **Watch Reference** and **Shortcuts**, and revoke Camera or Local Network permissions in iOS **Settings → Watch Reference**.
4. Delete the **MirrXor Watch Sync** Shortcut anytime in the Apple **Shortcuts** app.

### Local Exported Files & Backups
Delete any exported CSV, JSON, or research-copy files in Finder / Files, empty Trash / Recently Deleted, and separately remove copies from synced cloud folders or backups (such as Time Machine). Stopping a link or revoking consent cannot recall copies already delivered to another recipient.

---

## 7. Adults Only, Policy Updates & Contact

- **Intended audience:** MirrXor is intended for consenting adults and is not directed to children under 13 (or the applicable age of digital consent in your jurisdiction).
- **Changes to this policy:** Updates are published in this repository at `docs/privacy-policy.md` with an updated effective date and public Git history.
- **Questions & deletion requests:** Open an issue or contact the maintainer via the official repository at [https://github.com/qxlsz/mirrxor](https://github.com/qxlsz/mirrxor). If you use a self-hosted deployment or an operator-managed MirrXor Studio ingest server, confirm that operator's direct privacy and deletion contact before uploading clips or submitting feedback.
