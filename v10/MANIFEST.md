# v0.10 BloodTorch prospective trial manifest

One development attempt, id and version v0.10, parent v0.4, author
qxlsz/v10-blood. The ratchet JSON references the clean adapter commit
containing this manifest, with null start digest (trained from scratch)
and evidence ratchet/evidence/v0.10.json. Use ratchet run at 96296fe
before any FIT training. Record even failure. No tuning or retries.

## Question and stop rule

On repeatedly used MCD FIT, v04 gets 145 of 158 accepted windows within
five BPM and six over ten. Its locked gates are valuable. Could consistent
local asymmetry and phase rotation indicate a small bias in its single
pick? A correction capped at two BPM can only rescue errors of six or
seven on the integer grid. No alternative peak is evaluated for selection.

The strongest rival is unchanged single v04. A cheaper explanation is
ordinary interpolation. Also evaluate a three-point parabola through
pooled POS power at pick ±3 BPM and center (one native 20 s bin apart).
Use vertex displacement 1.5*(right-left)/(2*center-left-right) when
concave, else zero. Apply the same bounds and rounding as the network.
This is diagnostic only, never a fallback or second ledger trial.

Require every ratchet gate, more pooled within-five readings than both
comparators, zero v04 within-five losses and no new over-ten errors.
Otherwise close this recipe. Report rescues and losses separately,
scheduled yield, accepted and gross counts per encode and pooled, locked
control accepts and exact positives. A technical block is inconclusive.
A win cannot establish mechanism, generalization or novelty. Windows and
encodes are correlated, labels quantized and opportunities scarce.

## Fixed method

* Use only pinned v07 development rows and locked paired controls under
  [MCD restrictions](../pulse/README.md#provenance-and-reproduction).
  Keep all windows and codecs of each rank together. For each outer
  test group rank mod 4 = k refit pulse/train.fit with v04.transform
  on all usable remaining rows. Repeat with all FIT for controls only.
  Within each training set, leave out each represented mod-4 group in
  turn and refit v04 from scratch on the rest. For every accepted
  left-out pick p collect target clip(contact minus p, ±2)/2.
  No outer test rows enter any fit. No inner selection.
* Seven signed inputs at p. Use (right-left)/(right+left+1e-12)
  at ±2 BPM on pooled POS, mean regional POS, mean CHROM, mean color
  differences (full columns 10 onward), and ±1 on pooled POS.
  For each of G-R and G-B average v07 center lag pixels spatially.
  Demodulate at p using absolute time and Hann windows of 100 samples
  at 10 Hz starting at 0, 50 and 100. Take the angle of the sum of
  adjacent complex products (later times conjugate of earlier),
  scaled by 60/(2π*5) BPM, clipped at ±2 and divided by two.
* Tile the seven inputs four times, zero pad to 216 and append one.
  Cycle through accepted training examples in inner group and v07 row
  order to 4096, append their sign mirrors (features and targets,
  keeping constant positive). BloodTorch v07 CPU binary as in v09,
  run.initial seed 73, no pretraining, 100 full-batch SGD steps at
  0.025, squared activation, MSE, last weights only.
* For an accepted outer v04 pick take network output on original
  minus output on reflected inputs in BPM (odd part times two).
  Clip displacement to ±2, round to nearest integer ties to even,
  add to p and clamp to 55–165. Preserve every abstention. No paired
  inputs at inference. Controls use v08 synthetic generation seeds
  0–99 only. Local private processing, retain minimal evidence for
  independent audit then clean up. No replay, holdout or release.
