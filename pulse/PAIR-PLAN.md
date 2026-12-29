# Pairwise peak reranking plan

Continue [the replay diagnosis](PEAK-RESULTS.md). Preserve the previous
freezes and [card restrictions](README.md). The v0.3 and v0.4 linear
rankers learn a Gaussian target at **every frequency**, with shared
coefficients. They already use regional power, phase agreement across
regions and first/last-half power. The failed regional rule blended
within-region power with evidence from other windows.

Here learn signed differences between **competing maxima in one window**.
Use short-block phase progression, local frequency drift and harmonic
ambiguity on projected color traces alongside the v0.4 score. Use up to
five separated v0.4 score maxima, then exclude rates outside 55–165.
An accepted winner is always available. Keep the single-window v0.4
acceptance mask exactly, with no new accepts, abstentions or context.
Never use contact, rank, other windows, codec or future information in
inference. Train on structurally usable windows across encodes. Pair
the closest maximum within 5 BPM of the label against every rival more
than 10 BPM away. Exclude windows without such a pair from fitting only.
Minimize squared error of the signed preference against unit margin with
BloodTorch ridge 0.4 and no intercept. Check against float32 NumPy results.

## Locks

Use the existing 28 FIT participants, encodes, contact labels and eight
windows. Four outer folds by rank modulo four. Within each outer training
set form pairs with base rankers trained excluding both the held-out fold
and the pair supplier's fold. Validation uses the corresponding outer
base, fitted only on the other three folds. Final refit uses out-of-fold
pairs from FIT and the original frozen single v0.4 base for replay.

Try replacement margins 0, .05, .1, .2, .3, .5. Replace the base winner
only if the learned preference exceeds that margin. Choose a participant
gate passer first, then fewer large misses, more within-five readings,
lower total absolute error, then larger margin. If none passes, use the
same order to describe a failed diagnostic. Freeze before replay.
Report counts against expanded v0.3 and both v0.4 freezes for each encode
on the same inputs. Suppress error magnitudes and individual details.

For development and pooled replay separately require

* Identical acceptance to single v0.4 on every attempt. At least one
  actual correction from >10 to within 5, fewer total >10 misses than
  single and expanded, and at most the offline count.
* No decrease in within-five yield on **any** encode versus single.
  No increase in original-video >10 count versus single and no new
  original >10 from a previously accurate single reading.
* Reject every negative and recover 60/90/120 BPM exactly in the prior
  13 controls. Development seeds 0–99, replay 9000–9099, 10000–10099
  and 11000–11099. Never tune on replay.

Treat 23–32, 41–48 and 49–56 as replay. Exclude pilot 3 and 5. Check
packet counts, paired labels and prior counts. Open ranks 57–64 and
seeds 12000–12099 only after both stages pass with candidate frozen.
Otherwise stop and report. No substitution or post-hoc search.
