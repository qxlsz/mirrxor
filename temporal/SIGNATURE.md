# Covariance-weighted pulse signature lock

The frozen [features](../pulse/pulse.py) include pooled and regional POS,
CHROM, green and fixed color differences. Earlier FIT work also tested
tracking, temporal RGB learning, spectrum regression and peak selection.
I found no prior constrained minimum variance RGB filter in this tree.
Try it once to suppress high variance colors while preserving a fixed
green-dominant direction. No background or previous interval needed.

Use only pinned MCD FIT as in [SIGNAL](SIGNAL.md), all 224 slots per
encode, four excluded participant folds, original digest and count checks.
Keep exactly the v0.4 mask including structural failures. Never use labels
to generate candidates or decide readings.

For each usable interval pool the three regions, divide each channel by
its temporal mean and subtract one. Hann FFT at 1800 points. Form the
real RGB covariance from bins 42–180 BPM, add 5% of mean diagonal to
each diagonal (floor 1e-12). Solve against (.33, .77, .53), a fixed
assumed relative pulse signature. Normalize to unit response along that
direction. Use the projected power normalized over the band.

Compare v0.4 scores to a blend of 75% v0.4 and 25% projected power,
each divided by its band maximum absolute value (zero stays zero).
In each arm use SIGNAL local maxima and >10 BPM spacing. If short,
fill to exactly five with highest remaining spaced bins, stable lower
BPM ties. No union. For actual accepted readings use the blended winner
if in 55–165, otherwise retain the baseline reading. No other tuning.

Report paired within-five top-five oracle hits on usable slots and on
the six baseline accepted errors over ten, including rescues of the
four previously unsupported errors. Distinguish any fallback effects.
Compare oracle and actual within-five counts against all 27 nonidentity
participant rotations at identical slot. Report changed readings, paired
accurate and over-ten gains/losses per encode. Check flat, white, smooth
and shared noise fixtures seeds 9000–9099 with full refit in both arms.
Publish counts only for groups under ten people.

Stop unless pooled actual within-five increases, each encode preserves
or improves accurate yield and over-ten count, and noise acceptance
does not increase. Reused development only. No replay or holdout.
