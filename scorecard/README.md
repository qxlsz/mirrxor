# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, refresh with Python 3 and an existing Node Playwright installation with Chromium.

```sh
python3 scorecard/build.py --audit temporal_audit/v07-report.json --empd ../pulse-external
node scorecard/preview.cjs
```

The external directory must contain EMPD-RESULTS.md and empd-batch2-results.json (snapshot c5b5d19 on qxlsz/pulse-external). The included audit comes from 798efbd on qxlsz/v07-audit. The builder reads aggregate counts and the region constants in pulse/video.py. Review the narrative if protocols change. The preview script checks viewport widths and writes pulse.png locally. Set CHROME to a Chromium executable if needed.
