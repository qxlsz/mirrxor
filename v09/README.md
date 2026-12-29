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

## Decision on FIT

**Stop.** Paired supervision did not increase CRF28 within-five yield.
It matched v08 and trailed v04 by 23 readings. Both rivals made two
more large errors there, but v09 accepted fewer windows. No jointly
accepted CRF28 reading had a large error for either side in either
comparison. The drop in gross errors therefore occurred outside the
jointly accepted sets. This does not establish improved recovery of pulse.

Each cell shows accepted / within 5 BPM / over 10 BPM. Coverage uses
224 scheduled attempts per encode including structural failures.

| Encode | Frozen single v04 | v08 midpoint | v09 student |
|---|---:|---:|---:|
| AVI | 101 / 95 / 1 | 100 / 95 / 1 | 90 / 85 / 3 |
| CRF28 | 53 / 49 / 3 | 31 / 26 / 3 | 27 / 26 / 1 |
| CRF43 | 4 / 1 / 2 | 9 / 3 / 6 | 7 / 3 / 4 |
| All 672 | 158 / 145 / 6 | 140 / 124 / 10 | 124 / 114 / 8 |
| Coverage | 23.5% | 20.8% | 18.5% |

On 86 joint accepts against v04, v09 reduced absolute error on nine
and increased it on nine. Large errors were one for v09 and two for v04.
Against v08, v09 improved seven and worsened two of 107 joint accepts.
Each had three large errors there. All remaining comparisons tied.
No within-five reading became a large error on joint accepts against
either rival on any encode. These comparisons exclude abstentions.

| Negative accepts per 1,000 | v04 | v08 | v09 |
|---|---:|---:|---:|
| Locked | 0 | 42 | 52 |
| Fresh supplemental | 0 | 56 | 74 |

All models recovered all 300 positives exactly in each suite. Fresh
controls use different seeds from the v08 report and do not affect the
ledger. Repeated FIT use, correlated windows and encodes, and selection
across trials limit interpretation to development.

Recipe f0125af, adapter fbaf8d7. All 40 reference, teacher and student
fits decreased training loss and reloaded successfully. Both compressed
encodes supplied eligible pairs in all ten student fits. The witnessed
ratchet run rejected v0.9 on audit checks, pooled yield gain, per-encode
yield, coverage, over-ten errors and noise. The matched regression
gate passed. Ledger entry
`903fbffaa5cd05a340fa6c282f74684b35890597b3053d53dcd402fdafbf685c`,
public evidence SHA-256
`af031140f22b2acfce05790a85385aff04b671fbfb0591784d2388d7d9a0964e`.
Frozen single v04 remains the baseline.

Independent audit at qxlsz/v09-audit 96296fe reproduced the public report
byte for byte and recomputed all locked estimates from frozen checkpoints.

## Reproduction

Use a fresh local source checkout at fbaf8d7 and a separate clean judge
worktree at 25d8e3b. Review consent and [v07](../v07/README.md) first.
Install pulse/requirements.txt with Python 3.9.6. Use FFmpeg 9.1 and
the same pinned BloodTorch CPU executable as [v08](../v08/README.md).
Run these commands from the source root, with python on PATH in that
environment. The example is for the original attempt only. Never reuse
an existing trial ID in a live ledger.

```sh
umask 077
export PYTHONPATH=pulse:v07:v08 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
sh v07/cpu.sh /path/to/pinned/blood-torch
python v07/test_v07.py
python v08/test_fit.py
python v09/test_adapter.py
python v07/prepare_fit.py --consent
git worktree add --detach .private/judge 25d8e3b
python .private/judge/ratchet/ratchet.py verify
sed "s/v0\.8/v0.9/g;s/v08-blood/v09-blood/g;s/441d1b69a22fb3ca824454bc31d11f6689938e35/$(git rev-parse HEAD)/" \
  .private/judge/ratchet/trials/v0.8.json > .private/judge/ratchet/trials/v0.9.json
python .private/judge/ratchet/ratchet.py run .private/judge/ratchet/trials/v0.9.json \
  --work .private/trial --source . -- python v09/adapter.py --consent
```

The adapter regenerates and verifies the synthetic start inside train.
The locked evaluator scores only v09 against v04. After audit, use
`PYTHONPATH=v08 python /path/to/later/v09/report.py` from the source root
for the additional matched v08 and fresh control counts. Preserve the
ledger and public report separately before cleaning private storage.
