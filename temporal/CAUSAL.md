# One-window history at fixed coverage

Lock before scoring. [Offline context](../pulse/CONTEXT.md) searched
bidirectional corroboration gates and could abstain. [Paired POS](SIGNAL.md)
used current-window power. Here test one causal reranker using the previous
raw score spectrum only. No search or recursive estimates.

Use [v0.4 FIT](../pulse/V04.md) only, under the [card](../pulse/README.md).
Verify pinned digests, packet counts, full refit hash and all nine grouped
baseline counts. Fit on usable independent crops outside rank modulo four,
keeping each person's windows and encodes together. Eight adjacent 20 s
slots per video per encode including structural failures. No replay or test.

Freeze the single-window acceptance mask. Extract up to five v0.4 local
peaks per usable slot with signal_fit.peaks. Retain 55–165 BPM peaks with
score at least half the positive maximum. Normalize each by that maximum.
For each current candidate add half the strongest retained score within
5 BPM from the immediately preceding usable slot (zero if absent). Break
ties in current rank order. Use raw peaks even for a signal abstention,
never emit on an abstention. Reset on missing slots, structural failures
(including flagged cuts and gaps), recording or encode changes. Never use
labels, participant features, future slots or previous decisions in ranking.

For baseline misses over 10 BPM count successive upper bounds by encode
on a rescue to within five inclusive. Require any current top-five hit,
then retained hit, then prior match, then enough combined score to beat
the unboosted winner. If none survive, stop for insufficient candidate
support. Otherwise compare both outputs per encode on all attempts, paired
within-five gains and losses and crossings of ten in both directions.

On adjacent usable slots with contact peak change over 10 BPM count
current accepts, within-five hits and stale outputs (within five of old
but outside five of new). Count delayed hits if stale then within five of
the new target next slot while contact stays within five of that target.
Report eligible follow-ups separately. These are proxies for lag at 20 s
resolution. Check resets on real structural breaks and synthetic gaps.
Across each fold and full refit run all 13 confidence controls, seeds
0–99 in order per kind, and every directed step between 60, 90 and 120
for those seeds with two post-step windows. Require exact tones immediately
and after gaps, zero false accepts and no stale outputs on steps.
Require a pooled reduction in large misses, no encode losing accurate yield,
adding large misses or increasing stale counts, and all controls passing
to continue. Publish counts only, no participant rows or private artifacts.
Reused development evidence only.
