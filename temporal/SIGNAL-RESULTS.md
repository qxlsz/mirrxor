# Paired FIT diagnostic after waveform regression

**Stop the pooled POS reranker.** At CRF 28, investigate whether
independent evidence can distinguish correct abstentions from wrong
peaks before considering wider coverage. Keep the gate in place.
At CRF 43 these features showed little separation from shuffled labels.
This experiment cannot establish a recoverability limit.

[Locked plan and field definitions](SIGNAL.md) · [Suppressed aggregates](signal-counts.json)

## Matched intervals and source-region controls

All 56 pinned input digests and 28 packet/vector checks passed. The
independent crops and flags reproduced exactly. All five arms could be
resampled on 164 of 224 intervals from 24 of 28 people. The table uses
only these intervals. Mass is mean percent of pooled POS band power
within 3 BPM of contact. Parentheses show the 27-shift mean. Hits count
windows with a peak within 5 BPM before gates.

| Video | Track | Mass % | Top 1 | Top 3 | Top 5 |
|---|---|---:|---:|---:|---:|
| Original | Source | 28.71 (7.41) | 137 (24.9) | 152 (53.2) | 154 (75.9) |
| CRF 28 | Independent | 13.95 (6.03) | 90 (21.1) | 123 (51.5) | 132 (76.0) |
| CRF 28 | Source | 13.92 (6.08) | 93 (22.6) | 119 (53.3) | 137 (80.0) |
| CRF 43 | Independent | 5.65 (5.69) | 26 (25.0) | 56 (64.4) | 75 (86.4) |
| CRF 43 | Source | 5.58 (5.55) | 25 (24.8) | 67 (60.7) | 85 (86.3) |

- **Tracking affects individual readings.** Of 133,952 frames per video
  condition, the source had boxes on 125,402. Independent CRF 28 and
  43 tracks had 125,549 and 126,806. Mean box IoU when both were present
  was 0.990 and 0.981. Switching to source regions gained/lost 14/11
  and 19/20 common top-one hits respectively. At CRF 28 the net three
  fell below the five-hit smoothing trigger.
- **Signal concentration declined even with identical regions.** Mean
  reference mass declined for all 24 contributors at both compression
  levels versus source, with either track. Shared boxes left CRF 28
  well above even the maximum shifted mass (7.47%). CRF 43 remained
  close to the shifted mean for reference mass. Box drift
  alone poorly explains the changes. Normalized mass measures relative
  concentration and cannot isolate absolute attenuation from added noise.
- **Selection and abstention both matter.** Of 74 independent CRF 28
  top-one errors, 42 had a lower-ranked hit and 32 lacked a top-five
  hit. Only one of those 42 was accepted. Another 42 correct first
  choices were rejected. The 49 lower-ranked CRF 43 hits are weak
  evidence for reranking given the high shifted hit count at five.
  Reference-assisted selection is unavailable at inference.

## Full schedule and inference-only test

Grouped v0.4 reproduced the full-refit digest and all nine baseline
counts. Every arm has 224 attempts. Source tracks are diagnostic and
include source flags, so changes in usable counts can reflect quality
flags as well as face detection. At CRF 28 source tracks recovered
four structurally unusable windows and lost four. At CRF 43 they
recovered four and lost nine.

| Video | Track | Usable | Accepted | Within 5 | Over 10 |
|---|---|---:|---:|---:|---:|
| Original | Source | 171 | 101 | 95 | 1 |
| CRF 28 | Independent | 171 | 53 | 49 | 3 |
| CRF 28 | Source | 171 | 52 | 42 | 6 |
| CRF 43 | Independent | 176 | 4 | 1 | 2 |
| CRF 43 | Source | 171 | 5 | 2 | 3 |

The CRF 28 top-five count exceeded shifts with 42 potential corrections,
triggering the locked POS multiplier. On independently tracked inputs
it changed 3 original, 3 CRF 28 and 0 CRF 43 accepted readings. Every
encode had zero gains and zero losses across both error thresholds.
Coverage stayed fixed by design. The strict improvement criterion failed
with 145 within five and 6 over ten in 158 accepts before and after.

This is reused grouped development data. Windows and encodes repeat
people and content. Common usability selects a subset and shuffled
labels can coincide with actual rates. The packet clock does not verify
absolute synchronization. No independent audit, replay, holdout or
clinical validation. No release.
