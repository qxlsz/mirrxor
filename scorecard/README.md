# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, use Python 3 and Node with Playwright and Chromium installed.

```sh
export OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s scorecard
python3 scorecard/build.py
node scorecard/preview.cjs
```

The builder and tests read the following public aggregates directly from local Git history. Override the builder paths with the indicated options.

- `ratchet/ledger.jsonl` from qxlsz/v11-audit at bc161fc. Use `--ledger PATH` for a compatible continuation.
- `v08/README.md` from qxlsz/v08-blood at b2ed581. Use `--report PATH` for a local copy.
- Git commit `c5b5d19` containing EMPD-RESULTS.md and empd-batch2-results.json. Supply `--empd PATH` to read those files from a local directory instead.

The tests also compare the v0.11 counts to `ratchet/evidence/v0.11.json` at bc161fc. The importer checks the hash chain, pins the first nine entries and accepts additional versioned outcomes on the same v0.4 baseline with matched counts and compatible gates. It reads the ratchet verdict without rerunning the audit. Review the narrative and importer on a baseline, protocol or supplemental report change.

After independent verification of a later outcome, use the reviewed ledger and its independently confirmed final entry hash. The default build rejects a changed head. The hash binds the input to the reviewed snapshot and cannot establish independent verification by itself.

```sh
python3 scorecard/build.py --ledger "$REVIEWED_LEDGER" --verified-head "$REVIEWED_HEAD"
node scorecard/preview.cjs
```

The headline and both development tables follow the latest entry. The historical v0.11 commentary, participant coverage and supplemental noise counts come from ratchet/README.md at bc161fc and v11/README.md at 2c976d4. Locked controls come from the ledger. Fresh A comes from the pinned v0.8 report. Fresh B is quoted separately in the template from the aggregate table at qxlsz/v09-blood 90a28cd, v09/README.md. The seed ranges match v08/fit.py and v09/adapter.py respectively. A dash means the version was absent from Fresh A. The preview script checks viewport widths and writes pulse.png locally. Set CHROME to a Chromium executable if needed.
