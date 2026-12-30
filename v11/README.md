# v0.11 release head for withheld v0.4 readings

**Every locked gate passed, by two readings.** v0.11 released two more
originals, both within 5 BPM, added no error over 10 BPM and accepted no more
noise than v0.4. That makes it a provisional development candidate for
independent audit and nothing more.

**Recommendation: do not advance it.** Two readings of 672 cannot establish
an improvement, the gain is below the range predicted before the run, and v0.11
inherits a noise problem in v0.4 that this trial exposed.

## Matched outcomes

One witnessed run on the 28 FIT participants. Cells give accepted / within 5
BPM / over 10 BPM. Every scheduled attempt stays in the denominator.

| Encode | Attempts | v0.4 | v0.11 | Coverage | People with a reading |
|---|---:|---:|---:|---:|---:|
| Original | 224 | 101 / 95 / 1 | 103 / 97 / 1 | 45.1% → 46.0% | 23 → 23 |
| CRF 28 | 224 | 53 / 49 / 3 | 53 / 49 / 3 | 23.7% | 17 → 17 |
| CRF 43 | 224 | 4 / 1 / 2 | 4 / 1 / 2 | 1.8% | 3 → 3 |
| All | 672 | 158 / 145 / 6 | 160 / 147 / 6 | 23.5% → 23.8% | 23 → 23 |

| Negative accepts | Inputs | v0.4 | v0.11 |
|---|---:|---:|---:|
| Locked, seeds 0–99 | 1,000 | 0 | 0 |
| Fresh, seeds 1110000–1110099 | 1,000 | 0 | 0 |
| Smoothed noise partly shared between regions | 300 | 143 | 143 |
| Shuffled copy of each usable FIT attempt | 518 | 109 | 109 |

All 300 positive tones were exact in both seed blocks. No v0.4 reading was
changed or lost. The two releases come from two people. The 20 s only
diagnostic, which could not be chosen, gave 159 / 146 / 6 and the same noise
accepts.

| Gate | Result |
|---|---|
| 1. More than 145 within 5 BPM | pass, 147 |
| 2. No loss of coverage or yield on any encode | pass, by construction |
| 3. At most 6 over 10 BPM, none more per encode | pass, 6 |
| 4. No more noise accepts in any of four suites | pass, 0 added |
| 5. v0.4 reproduced and unchanged | pass |

The ratchet's record says `eligible`. The locked audit says `no_improvement`,
decision `stop`, because errors over 10 BPM did not fall. Nothing was
reviewed, approved or advanced.

## Predictions

| Locked prediction | Outcome |
|---|---|
| 4 to 24 releases, about 12 | **missed**, 2 |
| 149 to 167 within 5 | **missed**, 147 |
| No new error over 10 | held |
| No extra noise accept | held |
| Most releases miss only the spatial gate | held, 2 of 2 |
| The 20 s only head does about as well | held, 1 release against 2 |

The sub-window claim needed more accurate releases than the 20 s only head.
It got one more. That is too little to count as support.

## Why so few

This part was written after the outcome was known (`explore.py`). It fits
nothing and tries no other rule.

* **Agreement between sub-windows works on real video.** The unchanged
  validity limits plus agreement of four sub-windows leave 29 right and 2
  wrong withheld rates on originals, 16 and 6 on CRF 28, 1 and 9 on CRF 43. Of
  the 42 windows that miss only v0.4's spatial gate they keep 31 of the 36
  with a right sub-window rate and 1 of the 6 with a wrong one.
* **The noise guard blocks almost all of them.** About 28% of the smoothed
  noise used in training passes the same rules, so only the score can reject
  it. That noise set the release level in four of five models. The median right
  withheld rate sits 6.2 score units below its level.
* Measured from each fold's level, the head ranks a right rate above a wrong
  one 69% of the time. Fourteen right rates rank above every wrong one, and
  twelve of them stay below the level.

The next useful step is therefore evidence that tells a pulse from smoothed or
partly shared noise, not another level or another way to combine windows.

## A problem in the baseline

The locked suite reports that v0.4 accepts 0 of 1,000 negative inputs. That
does not mean it rejects input without a pulse.

* It accepts 143 of 300 smoothed-noise inputs that are partly shared
  between regions. The locked mixtures use white noise, which another v0.4
  check rejects, so they never show this.
* It accepts 46 of 171 originals whose fast colour changes were shuffled in
  blocks under 0.7 s, which leaves no sustained rhythm to read. On CRF 28 and
  CRF 43 it accepts 36 of 171 and 27 of 176. Shuffling also removes frozen
  chroma there, so those two counts may be inflated.
* Of the 109 readings on shuffled copies, 25 fall within 5 BPM of that
  window's contact rate and 70 are over 10 off. Against randomly drawn FIT
  labels the same readings would match 18% of the time.

Every candidate that keeps v0.4's readings inherits this. The next audit lock
should include both suites.

## Next cycle

1. Add shuffled copies and partly shared smoothed noise to the locked noise
   gate, and report v0.4 on them.
2. Look for evidence of a shared pulse that does not depend on band power,
   such as phase agreement over the twelve v0.7 face cells, and require it to
   separate real releases from those two suites before any new level is set.
3. Treat 122 of the 154 structural failures as a face detection question. They
   carry a `multiple_faces` flag, and the current lock allows no reading there.

## Record

The [preregistration](MANIFEST.md) and all code were pushed at bbf00d2 before
any v0.11 fit or score on FIT, and the run used exactly that commit. The judge
was an unmodified export of 657ffef with its own root, a copy of the ledger
and a separate evidence path. The tracked ledger, evidence and locks are
unchanged. The copy verified with 8 entries before the run and 9 after.

* [Trial](evidence/trial.json), [public audit report](evidence/v0.11.json)
  (SHA-256 `fcdc8b3fed7bfd0107106720996220a7c16b5c9a2b6f158bdbb61db596d039d8`),
  [ledger entry](evidence/ledger-entry.json)
  (`ab84e9f2884404ab77fb76689fabc8af208cf9cda3623ffd112bc0c9da8b3fc1`),
  [gate counts](evidence/results.json), [exploratory counts](evidence/explore.json).
* The judge can attach another trial's report. Its audit was repeated on these
  rows in an empty directory and gave the identical report.
* All 672 windows and 3,418 controls were scored again from the frozen files
  and matched byte for byte. That uses the same code. An independent
  implementation is left to the auditor.
* The fold and full v0.4 refits equal the digests recorded for v0.10.
* FIT was rebuilt with `local_fit.py` from the pinned revision. All 56 source
  files matched their recorded size and digest, and packet counts matched.
* The BloodTorch head (executable SHA-256
  `d3d097af21484908bc48f003d9307e78672e6fb39dfe4b22b42b7a9b7edb38a0`) matched
  an explicit NumPy version of its training on generated data.

FIT has been reused by every candidate and by the analysis above. Windows and
encodes of one person are correlated. This says nothing about new people,
other cameras or clinical use.

## Reproduce

Follow the [MCD attribution and restrictions](../pulse/README.md#provenance-and-reproduction).
Python 3.9.6 with pulse/requirements.txt, FFmpeg 9.1, Blood 0.0.26 and the
pinned BloodTorch checkout. Work in a fresh private clone at bbf00d2 with an
export of 657ffef next to it. The trial id has been used.

```sh
umask 077
export PYTHONPATH=pulse:v07:v11 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
sh v11/build.sh /path/to/pinned/blood-torch
python v11/test_v11.py
python v11/local_fit.py --consent
python v11/diagnose.py
sh v11/run.sh /new/private/root "$PWD" /path/to/657ffef python
python v11/report.py /new/private/root/.private/trial
python v11/recheck.py /new/private/root/.private/trial
python v11/explore.py /new/private/root/.private/trial   # from this commit
```
