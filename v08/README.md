# v0.8 local FIT protocol

Development research only. Follow [MCD attribution and restrictions](../pulse/README.md#provenance-and-reproduction).
Use only the 28 pinned FIT participants with [v07](../v07/README.md)
preparation, original AVI and matched CRF28/43 windows. No replay or holdout.
Keep all inputs, weights, individual rows and logs local until audit, then delete.

## Predeclared comparison

Use the v07 CPU synthetic start (SHA-256
`507e51df34ccaf23fccc04771a07877370882f52bf1c36e0f45a807b55b1579b`)
and unchanged BloodTorch training binary for both endpoints in each inner
and outer fit. Each gets 100 full batch steps on 8192 examples. Use v07
participant splits, label, phase, signal transform and quality checks throughout.

* Clean reproduces the v07 CPU batch across all three encodes.
* Robust duplicates CRF43 windows once before v07 batch sampling. Add
  independent Gaussian noise (SD 0.08) to the 216 signal features of the
  first 7168 samples. Replace the final 1024 with 16 random steps per
  synthetic no-pulse clip, target zero, using 64 seeds from 808000 cycling
  white, smooth, shared and mix50. Use RNG seed 808 for perturbation and steps.
* v08 is the fixed 50/50 elementwise mean of both parameter tensors
  from those two runs within the same split. Never pool folds or starts.
* Separately tune each network's spectral minimum on the same inner validation
  participants with v07 utility, grid and tie rule. Refit on outer training
  participants. Refit v04 with frozen settings on identical usable training rows.
  Preserve abstentions and every scheduled test row.
* Use full FIT refits only for the independent synthetic control suite with
  fresh audit seeds. Compare midpoint against both endpoints and v04 by
  codec for coverage, within-five yield, over-ten errors and paired accuracy.
  Report regressions and noise accepts even when coverage improves.

## Run locally

Use the pinned v07 CPU environment and a clean checkout. Review consent
scope first. Run from the repository root in a fresh private directory.

```sh
umask 077
export PYTHONPATH=pulse:v07 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
sh v07/cpu.sh /path/to/blood-torch
python v07/check_cpu.py
python v07/test_v07.py
python v08/test_fit.py
python v07/prepare_fit.py --consent
python v08/fit.py --consent --lock cc0c6f55dfffc853120279a33dfcc814c5a996b256cffe58b3aecda5053abc49
```

All 15 checkpoints are frozen and reloaded before outer scoring.
Each private audit directory under `.private/audit/{clean,robust,v08}`
contains five checkpoints and one v07-pairs/1 file. The locked v07
column names the trial estimate. The lock requires the original seeds
0–99. A separate fresh suite uses seeds 880000–880099 with the same
13 fixtures, outside training and the locked audit.

## FIT results

**Stop.** All three trials failed the locked v07 development audit.
Replay and holdout remain closed. These 28 participants have been used
repeatedly for development. Windows from the same person and their three
encodes are correlated. Counts do not establish performance on new people.

Each cell shows accepted / within 5 BPM / over 10 BPM, out of 224 scheduled
attempts per encode. Denominators include structural failures and abstentions.

| Encode | Frozen v04 | Clean | Robust | v08 midpoint |
|---|---:|---:|---:|---:|
| AVI | 101 / 95 / 1 | 102 / 98 / 1 | 83 / 81 / 1 | 100 / 95 / 1 |
| CRF 28 | 53 / 49 / 3 | 32 / 27 / 3 | 20 / 18 / 1 | 31 / 26 / 3 |
| CRF 43 | 4 / 1 / 2 | 11 / 3 / 7 | 4 / 2 / 2 | 9 / 3 / 6 |
| All 672 | 158 / 145 / 6 | 145 / 128 / 11 | 107 / 101 / 4 | 140 / 124 / 10 |
| Coverage | 23.5% | 21.6% | 15.9% | 20.8% |

Against v04, the midpoint lost 23 within-five readings on CRF 28.
It gained two on CRF 43 while adding four large errors there. One accurate
v04 reading became a large error on AVI. Robust reduced pooled large
errors by two relative to v04 while losing 44 within-five readings.
Compared with clean, the midpoint lost four within-five readings and
removed one large error. Against robust it gained 23 and added six large errors.

On jointly accepted attempts the midpoint had smaller / larger absolute
error on 7 / 17 of 98 versus v04, 2 / 5 of 137 versus clean, and 4 / 3 of
106 versus robust. All remaining paired errors tied.

| Negative accepts per 1,000 | Frozen v04 | Clean | Robust | v08 midpoint |
|---|---:|---:|---:|---:|
| Locked | 0 | 46 | 38 | 42 |
| Fresh supplemental | 1 | 24 | 27 | 25 |

Every model recovered all 300 positives exactly in each suite. The robust
endpoint's lower locked false-accept count versus clean did not carry over
to the fresh controls. No model selection used the supplemental suite.

### Provenance

Protocol 83ae81d, training and export 441d1b6. The local v07 BloodTorch
CPU executable (SHA-256
`f2c5e20b3e5fd2829650bfb44dcf44cc875dbe00407517429482c00a078f1d0c`)
reproduced the declared synthetic start byte for byte and passed the NumPy
gradient comparison. Used FFmpeg 9.1 and pulse/requirements.txt. The pinned
MCD revision was `bf59b3cd1414c2a510d83c3125f16bb87d469ebb`.
All 20 inner and refit runs decreased training loss. The locked evaluator
at qxlsz/ratchet 798efbd verified the start, all 15 saved checkpoints,
fold declarations, matched encodes, frozen full v04 digest and 154 structural
abstentions. Repeated trials on this development set trigger a selection warning.
Run `python v08/counts.py` locally after audit and before deleting private files
to reproduce the counts. Only aggregate counts and coverage are reported.

The independent ratchet worker verified the clean training checkout and
recorded v0.8-clean, v0.8-robust and v0.8 as rejected. v0.4 remains the
baseline. Supplemental controls were excluded from the ledger.
