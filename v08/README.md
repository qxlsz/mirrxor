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
