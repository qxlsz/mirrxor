# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, use Python 3 and Node with Playwright and Chromium installed.

```sh
export OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s scorecard
python3 scorecard/build.py
node scorecard/preview.cjs
```

The builder and tests read the following public aggregates directly from local Git history. Override the builder paths with the indicated options.

- `ratchet/ledger.jsonl` shared prefix from `657ffef` plus `v13_blood/evidence/ledger-entry.json` from `qxlsz/v13-blood` at `522c71d8`, cross-checked against `qxlsz/v13-audit` at `39c55f5`. Use `--ledger PATH` for a compatible continuation.
- `v08/README.md` from `qxlsz/v08-blood` at `b2ed581`. Use `--report PATH` for a local copy.
- Git commit `c5b5d19` containing `EMPD-RESULTS.md` and `empd-batch2-results.json`. Supply `--empd PATH` to read those files from a local directory instead.

The tests compare the v0.13 independent cross-model audit (`39c55f5`) with trainer results (`522c71d8`), and preserve prior v0.11 (`bc161fc`) and v0.12 (`825e88a`) verification. The v0.11, v0.12, and v0.13 ledgers branch from the same v0.10 entry (`657ffef`). The importer validates each chain independently, checks the shared prefix, and inserts the v0.11 and v0.12 display rows once without modifying any ledger. The table shows each independent ledger decision; the top badge reflects the v0.13 cross-model audit verdict (`REJECTED CONFIRMED`).

After independent verification of a later outcome, use the reviewed ledger and its independently confirmed final entry hash. The default build rejects a changed head. The hash binds the input to the reviewed snapshot and cannot establish independent verification by itself.

```sh
python3 scorecard/build.py --ledger "$REVIEWED_LEDGER" --verified-head "$REVIEWED_HEAD"
node scorecard/preview.cjs
```

The headline and both development tables follow the latest entry. The v0.13 findings, silent red-team note, and v0.14 diagnosis come from `v13_audit/AUDIT_REPORT.md` and `v13_audit/counts.json` alongside `v13_blood/RESULTS.md` and `v13_blood/counts.json`. Locked controls come from the ledger. Fresh A comes from the pinned v0.8 report. Fresh B is quoted separately in the template from the aggregate table at `qxlsz/v09-blood` `90a28cd`, `v09/README.md`. The seed ranges match `v08/fit.py` and `v09/adapter.py` respectively. A dash means the version was absent from Fresh A. The preview script checks viewport widths and writes `pulse.png` locally. Set `CHROME` to a Chromium executable if needed.
