# MirrXor pulse monitor

From this directory with Node 22, run `npm ci`, `npm test`, then `npm start`. Open [the dashboard](http://127.0.0.1:8080). Try synthetic demo without granting camera access. Demo disables export and pairing. Stop clears both sources, closes the relay and discards the in-memory history. Previously saved files and copied links can remain on the device.

## Pairing on a trusted host

For a MirrXor.com installation, set the relay’s `PUBLIC_ORIGIN=https://mirrxor.com` and the companion iPhone target’s `WEB_RELAY_HOST=mirrxor.com`. These are configuration examples. The server needs a trusted HTTPS proxy, one machine and one process as described in [pairing](PAIRING.md). Keep the exact host and any non-default port identical, without scheme or path in the iPhone setting. A blank build setting disables release pairing. Loopback on a physical phone refers to the phone.

Choose **Pair Watch**. In the companion app choose **Destination → Web dashboard**, scan the QR, verify the origin and confirm sharing within two minutes. Keep the app visible. The app shares for up to 15 minutes. A browser on the phone can send manual values for up to 30 minutes. Anyone with the link can claim the invitation and label a value as Watch. Keep it private and clear any clipboard copy.

## Interpreting the display

Align forehead and cheeks with the fixed boxes. The experimental POS (plane orthogonal to skin) estimate uses the last 20 seconds of color changes and updates about once a second. The plot shows the normalized waveform with an adaptive vertical scale. There is no face detection. Movement, lighting and other objects can cause missed or incorrect estimates.

Camera values disappear after 3 seconds without an update or on signal loss. Remote readings expire on screen after 10 seconds. The difference is the absolute difference of the displayed rounded BPM values when the camera window end and a Watch timestamp are within 2 seconds. This assumes synchronized device clocks. The Watch aggregation window may differ. Manual values are excluded. All estimates and comparisons are provisional and unvalidated.

Export CSV saves up to 30 minutes of received readings locally, including delayed samples. Columns contain the source, Unix time in milliseconds (camera window end or sender timestamp), BPM and provisional status. Stop before switching users.

## Synthetic browser check

Install the existing Playwright dependency in `../browser` and its Chromium binary. Run `node dashboard.e2e.mjs` here. The test uses a temporary loopback server, synthetic canvas video, an isolated clipboard stub and an encrypted synthetic sender. Set `PREVIEWS` to an owned output directory for standby and synthetic screenshots. It never requests hardware access.

## Security audit

See [SECURITY-AUDIT.md](SECURITY-AUDIT.md) for the independent offline security, privacy, and pairing-protocol audit, reproducing test suite (`test/security-audit.test.mjs`), and `mirrxor.com` deployment-gating verdict.
