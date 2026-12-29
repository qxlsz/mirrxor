# v0.5 hybrid development lock

Local research only under the [MCD attribution and restrictions](../pulse/README.md).
Retain the [temporal FIT protocol](README.md), fixed [single v0.4
settings](../pulse/V04.md) and [paired controls](../pulse/PAIR-PLAN.md).
No context, participant, codec or contact input to decisions. Preserve
pilot, replay and ranks 57–64, and all evaluation control seeds during FIT.

Use temporal if **both** accept, otherwise return v0.4 including its
abstentions. This tests whether the original-video matched advantage
transfers to fixed coverage. No hyperparameter search. Separately score
standalone temporal with its own gates and compare all three on identical
shared accepts. Include every structural abstention in scheduled yield.
Publish counts and rates only. A correction moves >10 BPM to ≤5 BPM.
A new large miss starts at ≤10 BPM and ends at >10 BPM for fixed coverage.

Require exact v0.4 mask, reproduced baseline counts, matching labels,
all scheduled rows and explicit exclusion of each validation participant
from both fits. Require no lower within-five yield and no higher count
over ten on **each** encode, fewer pooled misses over ten, no accurate
reading turning into a large miss, and perfect hybrid controls across
13 kinds × seeds 0–99. Use the full FIT refit only for controls. If this
fails, diagnose and lock one further nested grouped experiment before
running it. Neither analysis opens fresh test data. Freeze before any
conditional replay and keep ranks 57–64 sealed regardless.

From repository root in fresh mode-700 private storage, use the temporal
CPU build and FIT preparation instructions with PYTHONPATH=pulse:temporal.
Use the verified synthetic temporal-vast checkpoint as .private/checkpoint.npz.
Run with standard unoptimized Python and a clean committed tree.

```sh
umask 077
python temporal/hybrid.py --consent --lock "$AUDIT_LOCK" > .private/fit.json
```

The private audit export contains predictions, labels, split membership
and digests only. Digest each combined checkpoint as SHA-256 over the
versioned rule identifier, a zero byte and contiguous little-endian
float32 arrays (v0.4, projection, readout) in that order. Retain private
artifacts only until independent verification and delete them locally.

## Nested alternative lock after the primary failed

The [primary](hybrid-primary.json) traded one original correction for
one new large miss from an accurate original. Of six baseline large
misses, temporal accepted only two. Four were unreachable by substitution.
Blind replacement at temporal's 25% spectral concentration floor failed
the improvement and regression gates. Test whether a more concentrated
peak merits substitution. Keep all other estimation and acceptance rules.

Run `python temporal/nested.py --consent --lock "$AUDIT_LOCK"` under
the same conditions. On each outer training set, hold out one remaining
rank-modulo group at a time and train **both** models from scratch or
the verified synthetic start, excluding both outer and inner groups.
Pool inner validation predictions on v0.4 accepts. Require temporal
power within ±3 BPM as a percentage of 30–210 BPM power to reach
25, 35, 45, 55 or 65, or choose 100 to always retain single. Minimize
accurate-to-large regressions, then over-ten count, then outside-five
count, then summed absolute error, then prefer the higher threshold.
Apply the chosen threshold once on the outer fold. Use all four inner
groups for the full control model. Append a hyphen and the integer level
to the rule identifier before hashing. Same audit and gates. This is an
exploratory second use of FIT, even with nested threshold selection.
