# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, use Python 3 and Node with Playwright and Chromium installed.

```sh
export OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s scorecard
python3 scorecard/build.py
node scorecard/preview.cjs
```

The builder and tests read the following public aggregates directly from local Git history. Override the builder paths with the indicated options.

- `ratchet/ledger.jsonl` shared prefix from `657ffef` plus `v15_blood/evidence/ledger-entry.json` from `qxlsz/v15-blood` at `4926ed5`, cross-checked against `qxlsz/v15-audit` at `c7c8127`. Use `--ledger PATH` for a compatible continuation.
- `v08/README.md` from `qxlsz/v08-blood` at `b2ed581`. Use `--report PATH` for a local copy.
- Git commit `c5b5d19` containing `EMPD-RESULTS.md` and `empd-batch2-results.json`. Supply `--empd PATH` to read those files from a local directory instead.

The tests compare the v0.15 independent cross-model audit (`c7c8127`) with trainer results (`4926ed5`), and preserve prior v0.11 (`bc161fc`), v0.12 (`825e88a`), v0.13 (`39c55f5`), and v0.14 (`a716b6e`) verification. The v0.11, v0.12, v0.13, v0.14, and v0.15 ledgers branch from the same v0.10 entry (`657ffef`). The importer validates each chain independently, checks the shared prefix, and inserts the v0.11, v0.12, v0.13, and v0.14 display rows once without modifying any ledger. The table shows each independent ledger decision; the top badge reflects the v0.15 cross-model audit verdict (`REJECTED CONFIRMED`).

After independent verification of a later outcome, use the reviewed ledger and its independently confirmed final entry hash. The default build rejects a changed head. The hash binds the input to the reviewed snapshot and cannot establish independent verification by itself.

```sh
python3 scorecard/build.py --ledger "$REVIEWED_LEDGER" --verified-head "$REVIEWED_HEAD"
node scorecard/preview.cjs
```

The headline and both development tables follow the latest entry. The v0.15 findings, 60-seed Option B diagnosis, C8 & C5 wall-motion limits, and ratchet-pause summary come from `v15_audit/AUDIT_REPORT.md` and `v15_audit/counts.json` alongside `v15_blood/RESULTS.md` and `v15_blood/counts.json`. Locked controls come from the ledger. Fresh A comes from the pinned v0.8 report. Fresh B is quoted separately in the template from the aggregate table at `qxlsz/v09-blood` `90a28cd`, `v09/README.md`. The seed ranges match `v08/fit.py` and `v09/adapter.py` respectively. A dash means the version was absent from Fresh A. The preview script checks viewport widths and writes `pulse.png` locally. Set `CHROME` to a Chromium executable if needed.
