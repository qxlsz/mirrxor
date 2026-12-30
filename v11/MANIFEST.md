# v0.11 preregistration: release head for withheld v0.4 readings

One development attempt, id and version v0.11, parent v0.4, author
qxlsz/v11-blood, on the 28 repeatedly used MCD FIT participants. This file
is pushed before any v0.11 fit or score on FIT. Record the outcome either
way. No retries, no tuning on the outcome, no replay, holdout, release or
advancement.

## Why v0.4 withholds 514 of 672 attempts

`diagnose.py` reran only frozen v0.4 on its locked folds and reproduced
158 / 145 / 6 (accepted / within 5 BPM / over 10 BPM) with 23 participants.
Counts, all from FIT:

* **154 structural failures** (53, 53, 48 on originals, CRF 28, CRF 43).
  122 carry the `multiple_faces` flag, 44 only that one. The locked audit
  allows no reading there, so v0.11 leaves them alone.
* **360 quality abstentions.** The withheld v0.4 pick was already within 5
  of contact in 115, 6 to 10 off in 39 and over 10 off in 206.

| First missed gate | Originals | CRF 28 | CRF 43 | Withheld pick within 5 |
|---|---:|---:|---:|---:|
| spatial correlation | 37 | 32 | 6 | 49 of 75 |
| stale chroma | 0 | 21 | 112 | 31 of 133 |
| POS disagreement | 11 | 19 | 15 | 15 of 45 |
| unstable halves | 5 | 14 | 9 | 7 of 28 |
| outside band | 3 | 9 | 21 | 6 of 33 |
| edge | 4 | 12 | 3 | 1 of 19 |
| peak strength or rival | 10 | 11 | 6 | 6 of 27 |
| All | 70 | 118 | 172 | 115 of 360 |

* **The spatial gate costs the most.** Of the 42 windows that miss only this
  gate, 37 were within 5 and 5 over 10 (26 and 3 on originals). It compares
  regions on total colour variance, slow drift included. On originals 26 of
  its 39 misses are below 0.45, where regions vary separately. That says
  little about a pulse much smaller than the drift.
* **It is also the only defence against smoothed noise.** On fixtures
  outside every evaluation block, 64 of 200 smoothed-noise inputs miss
  nothing else. Dropping the gate would accept them. v0.4 judges peaks by
  their share of band power, which low-pass noise inflates.
* **That defence has a hole.** When smoothed noise is partly shared between
  regions, frozen v0.4 accepts 92, 103 and 108 of 200 inputs at shared
  fractions 0.3, 0.5 and 0.6, against 1 and 0 at 0 and 0.7. The locked
  mixtures are made of white noise and do not show this. v0.11 keeps every
  v0.4 reading, so it inherits these accepts and cannot repair them.
* **Brief disturbances are a smaller cause than expected.** The busiest 4 s
  held over half of the fast colour energy in 10 of 46 readable withheld
  originals, against 12 of 101 accepted ones.
* Harmonics explain 26 of the 206 wrong picks. An unclear contact peak
  explains few: none of the 5 above, 12 of 224 attempts overall.

Labels were used here to sort v0.4's own withheld picks. No v0.11 feature,
score or release was computed on FIT. The features and the rule below were
developed on generated fixtures, invented scores and rehearsals on cohorts of
28 invented participants. On three such cohorts the rule released 10, 52 and
6 right rates and no wrong one. The 20 s only diagnostic released 13, 56 and
10, also none wrong. Invented noise is not real video, so this checks the
code and the rule, not the claim. Earlier networks
already accepted 13 to 22 originals that v0.4 withholds, v0.8 with no large
error among them. They failed on noise and compressed video.

## Decision record

* **Claim and gap.** Evidence at the proposed rate that persists across
  sub-windows and stands above the *local* spectral floor can replace the
  spatial gate for withheld windows. Untested on FIT.
* **Closest rival.** Unchanged single-window v0.4. The cheaper explanation
  is that relearning the 20 s gates suffices. One diagnostic head tests it:
  same rows, seeds and rule, v0.4's own 20 s pick, no sub-window input. It
  can never be selected or promoted.
* **Value.** A pass shows some abstentions are recoverable without new large
  errors on FIT. A fail with new large errors points at the evidence, a fail
  with no releases at the calibration size. No novelty is claimed. The
  literature was not searched.
* **Decisive evidence.** The gates below, once.
* **Bounds.** Local CPU, two workers at most, pinned FIT only, no spending.
  Stop after this attempt.

## Fixed method

* **Anchor.** Every v0.4 reading stands unchanged. Only a usable v0.4
  abstention can be released.
* **Proposal.** Five 12 s sub-windows starting at 0, 2, 4, 6 and 8 s, each
  through the frozen v0.4 features (`evidence.features`, bit-identical at
  20 s) and frozen fold ranker. At every rate drop the lowest and highest of
  the five scores and average the rest. The peak is the released rate.
* **Hard rules.** v0.4's flat, outside-band, stale-chroma, edge and
  temporal-noise limits, unchanged. At least 4 of 5 sub-window picks within
  5 BPM of the proposal. On fixtures of pure noise that rule alone passes
  about a quarter by chance, so it decides nothing alone.
* **Evidence.** The 16 values in `evidence.NAMES`, eight across sub-windows
  (second lowest of five where one bad sub-window should be tolerated) and
  eight over 20 s. Contrast is the log peak over the mean local floor.
  Colour is the phase agreement of G−R and G−B at the rate, which blood
  volume moves together. The spatial gate's own quantity is not used: among
  withheld windows a violation goes with being right, so a monotone head
  would punish the windows it should release. No rate, encode, participant
  or neighbouring window enters.
* **Head.** `head.blood` in BloodTorch, 161 parameters. Weights enter
  squared, so more evidence never lowers the score, and min(h, 0) units let
  one weak value veto. Cross entropy, 400 full-batch AdamW steps on 4,096
  rows, seed 1111, last weights.
* **Contrastive rows, training participants only.** Rows that pass the hard
  rules, v0.4 accepts included: 1,024 right and 1,024 wrong (over 10) FIT
  proposals, 1,024 implanted pulses, 512 shuffled windows, 512 smoothed
  noise, each kind resampled to size. Each usable attempt gives three matched
  pairs: its fast colour changes shuffled in 0.27 to 0.67 s blocks, with and
  without a known pulse. Half the pairs carry one brief disturbance.
  Smoothed noise uses seeds 1100000–1100999, odd seeds partly shared.
  Errors of 6 to 10 and attempts with a rival contact peak of at least half
  power teach nothing and are still scored.
* **Folds.** Rank modulo four, all windows and encodes of a person together.
  v0.4 is refitted without the scored group and, for training rows, also
  without the row's own group. The full refit scores fixtures only.
* **Release level.** Heads fitted without each remaining training group give
  cross-fitted scores. For wrong FIT proposals, shuffled windows and smoothed
  noise that v0.4 withholds, extend an exponential tail (top 15%, at least 8)
  to 0.03 expected releases per scoring pool. Take the highest of the three.
  The best wrong training score alone is not usable as a level: the most
  pulse-like wrong pick always lies in some held-out fold and would pass.
  0.03 came from simulated scores. Fewer than five calibration scores in a
  pool means that model releases nothing.

## Controls

| Suite | Inputs | Model |
|---|---|---|
| Locked | seeds 0–99, 13 kinds, 1,000 negative | full |
| Fresh | seeds 1110000–1110099, same kinds | full |
| Hard | the fresh seeds, smoothed noise shared 0.3, 0.5, 0.6, 300 negative | full |
| Paired | one shuffled copy of each of the 518 usable attempts | its fold |

## Gates

All must hold, else REJECT. `report.py` computes them from the rows.

1. More than 145 of 672 within 5 BPM.
2. On originals, CRF 28 and CRF 43 separately, accepted and within-5 counts
   at least those of v0.4 (101 / 95, 53 / 49, 4 / 1).
3. At most 6 over 10 BPM in all, and at most 1, 3 and 2 per encode.
4. In each of the four suites, no more negative accepts than v0.4 on the same
   inputs. All 300 positives exact in the locked and fresh suites.
5. v0.4 reproduces its tracked counts and no v0.4 reading is changed or lost.

A pass is a provisional development candidate for independent audit and
nothing more. With v0.4 kept, gates 2 and 5 hold by construction, so the
trial is decided by gates 1, 3 and 4. The run is also scored by the
unchanged ratchet at 657ffef in its own root, ledger copy and evidence path.
Its known defect can attach another trial's report, so the audit is repeated
in an empty directory and must agree. Nothing is approved or promoted.

If the run stops before `pairs.json` exists, that is a technical failure. It
is recorded, only the defect is fixed, and the fix is pushed before one run
under a new trial id. Once `pairs.json` exists nothing changes.

## Predictions

* 12 releases, plausible range 4 to 24, at least two thirds on originals and
  at most two on CRF 43. Within 5 rises from 145 to 156, range 149 to 167.
* New errors over 10: none, with probability 0.7. No extra noise accept in
  any suite, with probability 0.75. All gates pass with probability 0.5.
* Participants with a reading rise from 23 by 0 to 2.
* Most releases come from windows whose only missed gate is the spatial one.
* The 20 s only head does about as well, as it did on invented cohorts. The
  sub-window claim survives only if consensus gives more accurate releases,
  or as many with fewer large errors. Otherwise relearning the 20 s gates is
  the better explanation, whatever the gates above say.

## Limits

FIT has been reused by every candidate and by the diagnosis above, so this
cannot estimate performance on new people. Windows and encodes of one person
are correlated. Labels are quantised contact peaks. No clinical claim.
[MCD attribution and restrictions](../pulse/README.md#provenance-and-reproduction)
apply. The loader reads the public file index in memory to map FIT ranks to
file names. Nothing outside FIT is requested, stored or printed.
