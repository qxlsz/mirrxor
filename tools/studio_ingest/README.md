# MirrXor Studio ingest

Run from the repository root with Node 22+ on a Mac or Linux host. No npm install is needed for the receiver. It uses the shared signing and validation modules under `webapp/lib`. Only the receiver needs access to the staging volume.

## Configure the app

Register a Google web OAuth client with redirect URI `https://mirrxor.com/api/auth/google/callback`. Configure the tester list in Google when restricting access to invited testers. In Vercel set these server variables.

- `PUBLIC_ORIGIN=https://mirrxor.com` without a trailing slash
- `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`
- `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` with Redis scripting access (or existing `KV_REST_API_URL` and `KV_REST_API_TOKEN`)
- Optional independent `SESSION_SECRET` from a secret manager. Without it, session signing derives its key from the Google secret.
- For uploads set `STUDIO_INGEST_SHARED_SECRET` to an independent random secret (32 random bytes encoded as hex) and `STUDIO_INGEST_URL` to the exact HTTPS URL ending in `/ingest` from the setup below. Without both, upload token issuance is disabled.

The default `connect-src 'self'` in `webapp/vercel.json` blocks direct uploads even when the URL environment variable is set. For this Studio Mac, first confirm the hostname in Serve or Funnel status, then set this Vercel variable.

```sh
STUDIO_INGEST_URL=https://rajs-mac-m5-ultra.tail14aa28.ts.net/ingest
```

Replace only the `connect-src` directive in the existing CSP with the following line and redeploy. Keep every other directive intact. Never allow a wildcard tailnet domain.

```text
connect-src 'self' https://rajs-mac-m5-ultra.tail14aa28.ts.net;
```

Use the same public web origin on Studio for CORS. Test from the actual browser and network before inviting users.

## Start locally

Inject the identical `STUDIO_INGEST_SHARED_SECRET` into the receiver environment from a secret manager. Use an encrypted, local, non-synced volume supporting POSIX permissions and hard links. The staging root must exist outside all Git worktrees and be owned by the receiver user.

```sh
export PUBLIC_ORIGIN=https://mirrxor.com
export STUDIO_INGEST_DIR=/Volumes/Private/MirrXorStaging
mkdir -m 700 "$STUDIO_INGEST_DIR"
node tools/studio_ingest/server.mjs
```

In another terminal check `curl -fsS http://127.0.0.1:8787/healthz`. Expect only `{"ok":true}`. Leave the receiver on loopback. Check existing Tailscale handlers before changing port 443. Choose one of the following modes at a time.

### Private MacBook or iPhone

Sign into the same tailnet on Studio and your client. Enable HTTPS and restrict tailnet access to the intended devices. Run on Studio and follow any enablement prompt from [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve).

```sh
tailscale serve --bg --https=443 http://127.0.0.1:8787
tailscale serve status
```

Append `/ingest` to the printed HTTPS origin. Keep Tailscale connected on the client while away. To disable this mapping run `tailscale serve --https=443 http://127.0.0.1:8787 off`.

### External Google testers

Disable the private mapping first. Enable [Tailscale Funnel](https://tailscale.com/docs/reference/tailscale-cli/funnel) for this node and follow the CLI authorization prompt.

```sh
tailscale funnel --bg --https=443 http://127.0.0.1:8787
tailscale funnel status
```

Append `/ingest` to the printed HTTPS origin. Funnel makes the HTTP service publicly reachable. Testers use Google sign-in on the web app and need no tailnet membership. Studio checks the signed bearer on every upload. Disable public access with `tailscale funnel --https=443 http://127.0.0.1:8787 off`.

## Dashboard integration

The dashboard loads `/account.mjs` and hides account controls when Google is unconfigured, including in the local relay simulator. The shared API router dispatches `/api/feedback/consent`, `/api/feedback/report` and `/api/feedback/guidance` to the existing consent, submit and history handlers. A signed HttpOnly cookie lasts one day. Google identity comes from [UserInfo](https://developers.google.com/identity/openid-connect/openid-connect) using the server-exchanged access token. The session holds an opaque subject hash, name and email. Signing provides integrity only.

In **04 · Account & feedback**, enable local summary retention in this tab before starting the camera. Stop keeps the last estimate, a Watch reading within two seconds if available, sample count, duration and fraction of seconds with estimates from the last 30 minutes. Review the summary and send it explicitly within 30 minutes. Numeric and replay upload permissions are separate account settings. Starting a new camera session, discarding, revoking or leaving clears the draft. Synthetic demo readings are excluded. The dashboard never records video. Choose an existing clip and explicitly upload it before sending the summary to include its receipt. Sign out clears the cookie.

```js
import { submitFeedback, history, uploadToStudio } from "/account.mjs";

// In a user-initiated upload handler after both consents
const { ingestId } = await uploadToStudio(recordedBlob);
await submitFeedback({
  estimatedBpm: 72, wearableBpm: 75, source: "watch",
  trace: { durationSec: 30, samples: 120, coverage: 0.9 },
  note: "Reading drifted after walking", studioIngestId: ingestId
});
const { records, summary, guidance } = await history();
```

- Numeric-only reports omit the upload and receipt. Only estimated BPM (20–300) and source (1–40 characters) are required. Optional wearable BPM has the same range. Notes allow 280 characters. Exclude identifying details. Optional trace accepts only duration (0–86400 seconds, positive), samples (1–1000000) and coverage (0–1). The receipt is a client-provided reference, never proof of upload.
- Redis stores consent under `mx:user:<id>` and the latest 50 reports under `mx:fb:<id>`. History returns the paired fraction and mean absolute BPM error on paired rows. An authorized model operator can append plain text via `LPUSH mx:guidance:<id> "Check lighting"` and `LTRIM mx:guidance:<id> 0 9` while consent is active. Render notes as text. History reads ten notes of up to 500 characters each.
- Studio accepts raw MP4, WebM or QuickTime bodies up to 100 MiB, or numeric `application/json` serialized with `JSON.stringify` up to 1024 bytes. Use a matching Blob MIME type. No multipart. The upload helper obtains a 600-second bearer and sends it only to Studio. Finish before expiry. Success returns `{ok, ingestId, sha256}`. The receiver allows six authorized attempts per subject per 60-second window in memory, with at most 32 simultaneous connections.

## Retention and security checklist

- **Zero cloud retention for replay files in this application.** The browser sends replay bytes directly to Studio over HTTPS. Vercel and Upstash have no video upload or storage route. This guarantee excludes provider traffic metadata and any backups configured by the operator. The web feedback route accepts only the bounded JSON schema (1024 bytes). Google state and verifier expire after 600 seconds or first use.
- Turning numeric consent off deletes Redis history and guidance. Setting both flags false also deletes the consent key. Already issued offline upload tokens can remain usable for up to ten minutes. Rotate the shared secret at both ends for emergency invalidation. Revoking cloud consent does not remove existing local files. Provide a deletion contact and remove the corresponding subject directory on request.
- Enforce disk quotas and a local deletion schedule. Inspect stale `.part` files after outages. Stage directories are 0700 and files 0600. Treat every file as untrusted, even when its MIME type is allowed. Keep staging out of backups, web roots and automatic media processing.
- Disable request body, header and query logging across proxies and monitoring, including OAuth callback queries. Keep secrets out of client bundles and shell history. Review provider retention settings and restrict Redis operator access.
- Verify `/healthz`, missing bearer rejection (401), and a consenting test upload before sharing. Keep system clocks synchronized.

## Offline checks

After installing webapp dependencies and building the existing QR module, run from `webapp` with a Node version supporting test isolation flags.

```sh
OMP_NUM_THREADS=1 UV_THREADPOOL_SIZE=1 node --single-threaded --max-old-space-size=200 --test --test-isolation=none --test-concurrency=1
```
