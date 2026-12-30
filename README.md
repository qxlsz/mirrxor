# MirrXor

**Built by Blood**

MirrXor is an experimental research platform for comparing webcam heart-rate estimates with wearable readings. The browser and public Mac app use POS (plane-orthogonal-to-skin) to isolate small changes in facial skin color and estimate beats per minute (BPM) from the strongest pulse rhythm. Allow about 20 seconds for a first estimate.

Motion, lighting and camera processing can produce false readings. A wearable may sync late or average over a different interval. Even a close timestamp match is provisional. Use only with informed consent, never for diagnosis or health decisions.

## Where to start

- **[Web dashboard](https://mirrxor.com) · [Web guide](webapp/README.md)** — The radial dashboard uses self-hosted Questrial and remembers your light or dark theme on this device. Start the camera without an account. Pair live at [`/pair`](https://mirrxor.com/pair) using the dashboard QR code, or choose **Settings → Delayed comparison** before measuring. After sync, compare readings in the inclusive `[start, end]` interval using the Apple Health Shortcut, Oura Ring OAuth2 or Android Health Connect exports. Paste or import CSV, JSON or XML locally. Google sign-in with PKCE lets you submit feedback and read guidance.
- **[Mac guide](mac_app/README.md)** — Open `MirrXor.app` from `MirrXor-arm64.dmg` on Apple Silicon. Select a camera and choose **I consent · Start**. The passive display gives no hold-still prompts. During brief signal dips, a muted reading shows its age for up to 20 seconds. It never counts as a fresh comparison. **Personalize** remains paused.
- **[iPhone and Apple Watch guide](watch_reference/README.md)** — **Desk · Health sync** reads heart rate from HealthKit with permission. Only readings identified as Apple Watch samples qualify. Unknown and excluded sources are skipped. Use **Link iPhone** on trusted Wi-Fi for the Mac. For the optional HTTPS relay, build the phone app with `WEB_RELAY_HOST=mirrxor.com` and select the web destination. Release builds leave the host blank by default.

### One-scan Apple Watch sync

On [mirrxor.com](https://mirrxor.com), install the signed **MirrXor Watch Sync** Shortcut once on your iPhone. For each sync, select **Show Apple Watch QR**, scan once and tap the banner, or choose **Run on this iPhone**. Approve Health access and the connection when prompted. Wait for the receipt. Run during capture or keep camera windows for later comparison. The dashboard compares overlapping heart-rate intervals and displays available blood oxygen separately.

## What is recorded and what is sent

See the full **[MirrXor Privacy Policy](docs/privacy-policy.md)** for complete details, HealthKit / Google API Limited Use guarantees, and data deletion instructions.

**By default, nothing is uploaded.** Camera frames stay on the device and are processed in memory. MirrXor does not save camera video or use the microphone. Live estimates need temporary memory. Loading the website still makes ordinary web requests.

### Local choices

| Choice | What stays on the device |
| --- | --- |
| Web camera | Up to 30 minutes of numeric readings in memory until **Stop**. **Delayed comparison** keeps camera windows in the tab for 30 minutes after Stop. **Export CSV** writes a local file. |
| Web **Recorded locally → Session summary** | Opt in before starting to review a summary after stopping. It includes the last estimate, a matching Watch reading if available, duration, sample count and coverage. It expires 30 minutes after Stop. |
| Mac **Settings & Consent** | Typed, imported or linked wearable comparisons stay in memory. Enable **Comparison trace** before capture to record numeric windows, quality, withheld reasons and provisional pairs. Centered green samples are a separate choice. |
| Mac **Preview** | After stopping, review and save local JSON. Preparing a research copy requires a separate checkbox and manual delivery. **Pairs UTC** exports a CSV with absolute times. Neither action uploads data. |

### Off-device choices

Each feature requires a separate action. In **Settings → Sent from this device**, saving permissions updates the account without submitting a summary or clip.

| When you choose | What leaves the device |
| --- | --- |
| **Link iPhone** and start sharing | The phone sends BPM and timestamps directly to the Mac over local Wi-Fi with pinned TLS. |
| Apple Watch Shortcut sync | The Shortcut sends up to 200 samples per type from the last hour, including times, values, units and sources, over HTTPS. **MirrXor and Redis can read these samples.** The QR grants write access. The dashboard holds the read token and requests deletion after receipt, cancellation, Stop or page exit. Session keys expire after ten minutes if cleanup is interrupted. |
| Live web QR sharing via `/pair` | The phone encrypts readings end to end with AES-256-GCM. The key stays in the private link’s `#fragment` and is never sent to the relay. The relay sees ciphertext, timing and connection metadata. Anyone with the link can claim an unused invitation. |
| **Compare Oura** | The HTTPS proxy receives session bounds and handles authorized Oura readings in memory. Camera readings and local imports stay in the tab. |
| Google sign-in | Account identity associates consented feedback with you and returns guidance. Signing in sends no readings. |
| Enable numeric sharing and select **Send feedback** | MirrXor receives the reviewed summary, source, optional note and any linked clip receipt. It retains the latest 50 reports. Raw frames, full traces and imported files are excluded. |
| Enable replay sharing and select **Upload clip to Studio** | An existing MP4, MOV or WebM you select goes directly to [MirrXor Studio](tools/studio_ingest/README.md) for temporary staging. The operator must delete the staged file after download. The service does not automate or attest to deletion. |
| **Check for updates** or enable **Auto-check updates at launch** | The Mac requests `GET https://mirrxor.com/api/mac-release`. Hosts see normal request metadata including IP, with no session measurements. Download requires another action. The app refuses Finder handoff unless the DMG matches the HTTPS manifest’s SHA-256. Installation is manual. |

## Stop sharing and delete data

- **Web** — Stop capture, **Discard summary** and **Clear comparison**. Disconnect Oura and revoke access at Oura. Clear copied links and clipboard data.
- **Account** — Turn off permissions and **Save choices**. **Revoke and delete feedback** disables both uploads and deletes reports and guidance. Signing out alone leaves them intact. Issued Studio upload tokens can remain valid for ten minutes.
- **Clips** — Keep the upload receipt. Give the Studio operator the ingest ID and request deletion. Ask them to check staging and confirm removal in writing, including the status of downloaded copies and backups. Account deletion controls do not erase clips. Confirm the operator’s contact and retention terms before uploading.
- **Mac and phone** — Use **Stop sharing** or **End link**. Reset, hide, minimize or close the Mac window to discard the session and turn off Trace. Clear the phone preview and revoke Health access in system settings. Uncheck automatic update checks to stop future requests.
- **Files** — Delete exported CSV, JSON and research copies, empty Trash and remove any synced or backed-up copies separately. Stopping a link cannot recall data already delivered.

## Research archive

No private weights are included. The [Pulse research model](pulse/README.md) remains on hold. See the [expanded comparison](pulse/EXPANDED.md), [roadmap](ROADMAP.md), [v0.2 benchmark](MODEL-v02.md), [v0.1 model card and reproduction steps](MODEL-v01.md) and [transfer results](training/README.md).
