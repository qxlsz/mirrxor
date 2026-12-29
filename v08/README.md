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
