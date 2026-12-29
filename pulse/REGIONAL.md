# Regional support experiment

On the original 41–48 diagnostic replay none of the five target errors
had two of three regional POS maxima within five of the selected rate.
Only 24 of 42 accurate expanded outputs had such a majority. Four misses
had a top-five score maximum near the reference, as did the two newly
introduced offline original misses. No ±1 or ±2 s reference shift resolved
those errors. A strict spatial vote would discard many accurate windows.

Test one soft regional support rule on the existing offline v0.4 ranker.
In each of the three POS spectra divide the best power within five of a
proposed rate by the region's strongest in-band power. Take the median
across the three regions. Blend that support with the original offline
corroboration from other windows. The spectra share imaging conditions
and are not statistically independent. Reorder up to five local maxima
with ranker score times blended support raised to a power. Check the
winning peak against the offline quality gates and minimum blended
support. The setting (0,0,.9) recovers offline v0.4 and is a parity check.

Search the grid in search_regional.py, blend 0.1, 0.25, 0.4, 0.55,
0.7, 0.85 or 1, power 0, 0.25, 0.5, 1 or 2, minimum support 0.25 to
0.95 in 0.05 steps. Follow [the decision rules](PEAK-PLAN.md) and use
lexicographic settings to break exact ties. If every setting fails
retention, report the best remaining setting by the same ordering as a
failed diagnostic. Run development controls only for the selected setting.
