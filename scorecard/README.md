# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, use Python 3 and Node with Playwright and Chromium installed.

```sh
export OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s scorecard
python3 scorecard/build.py
node scorecard/preview.cjs
```

The builder and tests read the following public aggregates directly from local Git history. Override the builder paths with the indicated options.

- `ratchet/ledger.jsonl` from qxlsz/v12-audit at 825e88a. Use `--ledger PATH` for a compatible continuation.
- `v08/README.md` from qxlsz/v08-blood at b2ed581. Use `--report PATH` for a local copy.
- Git commit `c5b5d19` containing EMPD-RESULTS.md and empd-batch2-results.json. Supply `--empd PATH` to read those files from a local directory instead.

The tests compare the v0.12 audit evidence and stress tests at 825e88a with trainer results at 0b5ccb7. The v0.11 and v0.12 ledgers branch from the same v0.10 entry. The importer validates each chain independently, checks the shared prefix and inserts the v0.11 display row from bc161fc once. It never changes the ledger. The table shows the independent ledger decision. The HOLD badge reflects the separate lighting audit.

After independent verification of a later outcome, use the reviewed ledger and its independently confirmed final entry hash. The default build rejects a changed head. The hash binds the input to the reviewed snapshot and cannot establish independent verification by itself.

```sh
python3 scorecard/build.py --ledger "$REVIEWED_LEDGER" --verified-head "$REVIEWED_HEAD"
node scorecard/preview.cjs
```

The headline and both development tables follow the latest entry. The v0.12 lighting findings and head-only control counts come from v12_audit/AUDIT_REPORT.md and counts.json. Locked controls come from the ledger. Fresh A comes from the pinned v0.8 report. Fresh B is quoted separately in the template from the aggregate table at qxlsz/v09-blood 90a28cd, v09/README.md. The seed ranges match v08/fit.py and v09/adapter.py respectively. A dash means the version was absent from Fresh A. The preview script checks viewport widths and writes pulse.png locally. Set CHROME to a Chromium executable if needed.
