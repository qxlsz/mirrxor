# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, use Python 3 and Node with Playwright and Chromium installed.

```sh
export OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s scorecard
python3 scorecard/build.py
node scorecard/preview.cjs
```

The builder and tests read the following public aggregates directly from local Git history. Override the builder paths with the indicated options.

- `ratchet/ledger.jsonl` shared prefix from `657ffef` plus `v14_blood/evidence/ledger-entry.json` from `qxlsz/v14-blood` at `b276673`, cross-checked against `qxlsz/v14-audit` at `a716b6e`. Use `--ledger PATH` for a compatible continuation.
- `v08/README.md` from `qxlsz/v08-blood` at `b2ed581`. Use `--report PATH` for a local copy.
- Git commit `c5b5d19` containing `EMPD-RESULTS.md` and `empd-batch2-results.json`. Supply `--empd PATH` to read those files from a local directory instead.

The tests compare the v0.14 independent cross-model audit (`a716b6e`) with trainer results (`b276673`), and preserve prior v0.11 (`bc161fc`), v0.12 (`825e88a`), and v0.13 (`39c55f5`) verification. The v0.11, v0.12, v0.13, and v0.14 ledgers branch from the same v0.10 entry (`657ffef`). The importer validates each chain independently, checks the shared prefix, and inserts the v0.11, v0.12, and v0.13 display rows once without modifying any ledger. The table shows each independent ledger decision; the top badge reflects the v0.14 cross-model audit verdict (`REJECTED CONFIRMED`).

After independent verification of a later outcome, use the reviewed ledger and its independently confirmed final entry hash. The default build rejects a changed head. The hash binds the input to the reviewed snapshot and cannot establish independent verification by itself.

```sh
python3 scorecard/build.py --ledger "$REVIEWED_LEDGER" --verified-head "$REVIEWED_HEAD"
node scorecard/preview.cjs
```

The headline and both development tables follow the latest entry. The v0.14 findings, background patch verification, and post-lock v0.15 direction come from `v14_audit/AUDIT_REPORT.md` and `v14_audit/counts.json` alongside `v14_blood/RESULTS.md` and `v14_blood/counts.json`. Locked controls come from the ledger. Fresh A comes from the pinned v0.8 report. Fresh B is quoted separately in the template from the aggregate table at `qxlsz/v09-blood` `90a28cd`, `v09/README.md`. The seed ranges match `v08/fit.py` and `v09/adapter.py` respectively. A dash means the version was absent from Fresh A. The preview script checks viewport widths and writes `pulse.png` locally. Set `CHROME` to a Chromium executable if needed.
