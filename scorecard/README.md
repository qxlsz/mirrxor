# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, use Python 3 and Node with Playwright and Chromium installed.

```sh
python3 -m unittest discover -s scorecard
python3 scorecard/build.py
node scorecard/preview.cjs
```

The builder and tests expect these public aggregate inputs in sibling worktrees. Override the builder paths with the indicated options.

- `--ledger "$REVIEWED_LEDGER"` from qxlsz/v10-audit at 657ffef or a compatible continuation
- `--report ../v08-blood/v08/README.md` from qxlsz/v08-blood at b2ed581
- Git commit `c5b5d19` containing EMPD-RESULTS.md and empd-batch2-results.json. Supply `--empd PATH` to read those files from a local directory instead.

The tests also compare the v0.10 counts to `../v10-audit/ratchet/evidence/v0.10.json`. The importer checks the hash chain, pins the first eight entries and accepts additional versioned outcomes on the same v0.4 baseline with matched counts and compatible gates. It reads the ratchet verdict without rerunning the audit. Review the narrative and importer on a baseline, protocol or supplemental report change.

After independent verification of a later outcome, use the reviewed ledger and its independently confirmed final entry hash. The default build rejects a changed head. The hash binds the input to the reviewed snapshot and cannot establish independent verification by itself.

```sh
python3 scorecard/build.py --ledger ../v10-audit/ratchet/ledger.jsonl --verified-head "$REVIEWED_HEAD"
node scorecard/preview.cjs
```

The headline and both development tables follow the latest entry. The v0.10 explanation stays historical. Locked controls come from the ledger. Fresh A comes from the pinned v0.8 report. Fresh B is quoted separately in the template from the aggregate table at qxlsz/v09-blood 90a28cd, v09/README.md. The seed ranges match v08/fit.py and v09/adapter.py respectively. A dash means the version was absent from Fresh A. The preview script checks viewport widths and writes pulse.png locally. Set CHROME to a Chromium executable if needed.
