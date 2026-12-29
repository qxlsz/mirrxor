# v0.9 prospective FIT trial

Single attempt v0.9. On repeatedly exposed development data, does paired
supervision recover CRF28 within-five yield without adding gross errors?
The strongest rival is frozen single v04 (49 within five versus 26 for
v08 on 224 CRF28 attempts). A mere change in acceptance can raise yield.
Require strictly higher CRF28 within-five counts than both, no lower
coverage, no higher over-ten count and zero within-five to over-ten
regressions against either there. Require all ratchet gates at 25d8e3b
for eligibility. Report all three encodes and negative accepts regardless.
Even a pass cannot isolate pairing from masking or sampling, or authorize
replay, holdout or release.

Use [MCD attribution and terms](../pulse/README.md#provenance-and-reproduction)
and v07 pinned local FIT regeneration only. Use v07 rows, features and
contact labels. Group by participant, keeping all recordings, windows and
encodes together. Outer test ranks equal k modulo four for k=0..3.
Reserve every fourth remaining sorted rank starting at zero for validation.
Repeat without test ranks for a full model used only for synthetic controls.

For each inner fit and outer refit independently start both networks from
the v07 CPU synthetic start (seed 1729, initialization 73, SHA-256
507e51df34ccaf23fccc04771a07877370882f52bf1c36e0f45a807b55b1579b).
Use unchanged BloodTorch v07, 100 full-batch steps at 0.025 on 8192
examples, always the last step. No retries or tuning beyond v07 spectral
minimum selection on inner validation (0.25, 0.40, 0.55, v07 utility and ties).

* Train a teacher on usable AVI only with v07 batch (seed 234, unit
  sinusoid at contact frequency with phase from that video's pixels).
* Student uses ordinary v07 sinusoid targets on usable AVI. Join usable
  compressed rows to usable AVI by participant and 20-second window.
  Mask compressed supervision entirely unless the frozen teacher's AVI
  estimate passes v07 at minimum 0.25 and lies within five BPM of contact.
  Require identical paired labels. For retained compressed rows use equal
  squared losses against the compressed v07 sinusoid and the aligned
  teacher AVI waveform (center and scale to RMS sqrt(0.5)). Equivalently
  regress on their mean up to a parameter-independent constant.
  Sample 7168 steps uniformly without replacement from this combined pool,
  seed 909. Append 16 random distinct steps each from 64 zero-target
  synthetic negatives, seeds 909000–909063 cycling white, smooth, shared,
  mix50 with the same sampling RNG.
* Only the student and selected minimum enter candidate checkpoints.
  v07 inference takes one video alone, with no paired features or teacher.
  v08/fit.py instead mixes weights from two unpaired training batches,
  including CRF43 duplication and Gaussian augmentation. Reproduce its
  frozen midpoint recipe and frozen single v04 on the same folds for
  matched comparisons. Neither affects candidate fitting or selection.
* Run under ratchet run in an isolated 25d8e3b copy. Lock seeds 0–99,
  supplemental seeds 990000–990099 per v08 suite. Record even failure.
  Keep private inputs, checkpoints and rows locally through independent
  audit, then delete. Only suppressed aggregate outcomes may leave.
