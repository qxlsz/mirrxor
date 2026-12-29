# Offline Pulse v0.4 amendment before independent scoring

The first frozen single-window model at db17e90 failed diagnostic replay
41–48. All five large misses persisted and two appeared on original video.
Pooled POS also missed all five. That replay motivated testing an offline
context requirement. It is exploratory. Do not use the replay to estimate
generalization. Independent pairs were prepared under the first freeze,
without scoring. Retain the groups, targets and score in [V04.md](V04.md).
Freeze the second candidate here before scoring ranks 49–56. Evaluate this
candidate once, regardless of replay results.

Use the same BloodTorch weights. Select settings using only the 28 FIT
participants and their grouped out-of-fold outputs. The highest development
score was 125.62 versus 114.36 for the first candidate. For originals,
CRF 28 and CRF 43 respectively, development counts (accepted, within five,
over ten) were (98,90,2), (53,51,0), (2,1,1). The grid in select_context.py
selected tilt .5, mass .04, consensus .025, peak .09 and margin zero.
Require a second structurally valid window with a score within 5 BPM of
the proposed rate reaching 90% of its own maximum (denominator floor .2).
Use blocks of up to eight windows within the same recording and encode.
The supporting window need not pass the final gates. A lone window always
abstains. For synthetic controls group consecutive seeds of one kind in
blocks of eight, with a final block of four. No independent control results
were used for selection.
