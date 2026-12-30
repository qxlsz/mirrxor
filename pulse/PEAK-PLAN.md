# Pulse peak error investigation

This follows [v0.4](RESULTS-v04.md). Preserve every prior freeze and
[use restriction](README.md). Use the same pinned after-exercise pairs,
29.9 Hz indexing, contact labels, structural failures, eight windows per
encode and packet checks. Ranks 23–32, 41–48 and 49–56 are replay.
Ranks 3 and 5 stay excluded. All settings use FIT only (28 people, four
rank-modulo folds, all encodes of each person together). No substitutions.

Diagnose the five original target errors and newly introduced original
errors separately, then all replay errors by model. Test reference
sensitivity to ±1 and ±2 s offsets where the entire interval exists.
Flag if any shifted reference brings the error within 5. Never replace a
label. Check video header rates against the assumed index rate. Neither
test establishes absolute synchronization. On remaining misses look for
a local maximum within 5 BPM of the reference among the five strongest
score peaks separated by more than 5 BPM. Distinguish lower-ranked local
maxima and absent peaks. Compare regional POS votes within 5 BPM of the
selected peak on misses and accurate estimates. Use replay diagnostics
only to choose a mechanism to investigate.

## Decision rules before testing the fix

Test one mechanism. Freeze implementation and search space before grouped
development scoring. Select on FIT only. A development win requires

* Fewer large misses in total than **each** prior candidate across all
  three encodes. No increase in original large misses versus the best
  prior original count. No new original miss on a v0.3 accurate reading.
* At least 90% of the highest prior accepted count and 95% of the highest
  prior within-five count separately on original and CRF 28. Include
  every abstention. Do not claim recovery from withholding alone.
* Reject all negative control inputs and exactly recover 60/90/120 BPM
  on development seeds 0–99.

Rank settings meeting the participant criteria by fewer large misses,
then more within five, then lower absolute error sum. If none qualify,
report the best retention-compliant setting as a failed diagnostic only.
Freeze the selected setting before paired replay, including synthetic
replay 9000–9099, 10000–10099 and 11000–11099. No follow-up tuning.
Only a development win can open untouched ranks 57–64 and seeds
12000–12099. Also require no increase in replay original large misses
versus v0.3 and fewer total replay misses than each comparator before
spending that holdout. Stop on failure. No claims of release readiness.
Suppress participant data and error magnitudes for fewer than five people.
