# Home Chat pulse scorecard

Open pulse.html offline. From the repository root, use Python 3 and Node with Playwright and Chromium installed.

```sh
python3 -m unittest discover -s scorecard
python3 scorecard/build.py
node scorecard/preview.cjs
```

The builder and tests expect these public aggregate inputs in sibling worktrees. Override the builder paths with the indicated options.

- `--ledger ../ratchet/ratchet/ledger.jsonl` from qxlsz/ratchet at 25d8e3b or a compatible continuation
- `--report ../v08-blood/v08/README.md` from qxlsz/v08-blood at b2ed581
- `--empd ../pulse-external` containing EMPD-RESULTS.md and empd-batch2-results.json from c5b5d19

Refresh by rerunning the commands after the ratchet records outcomes. The importer checks the hash chain, pins the first six entries and accepts additional versioned outcomes on the same v0.4 baseline with matched counts and compatible gates. It reads the ratchet verdict without rerunning the audit. Review the narrative and importer on a baseline, protocol or supplemental report change.

Locked controls come from the ledger. The supplemental results come from the pinned report, whose seed ranges match v08/fit.py. A dash means no supplemental evidence for that version. The preview script checks viewport widths and writes pulse.png locally. Set CHROME to a Chromium executable if needed.
