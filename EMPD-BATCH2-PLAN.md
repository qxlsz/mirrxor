# EMPD second external batch

This is one additional, separate evaluation. Apply the [first protocol](EMPD-PLAN.md)
at 0209165 unchanged to the next 24 distinct participants in numeric part
and TAR order. Check the pinned global metadata and first-batch selection
digest before accepting any new selection. Skip the four pilot people,
all twelve first-batch people including the timing exclusion, and every
recurrence. Lock the first recording of each distinct person numbered
17 through 40 with the same ordered SHA-256 convention before scoring.
No replacements. Leave the remaining 43 of 83 people unscored. Stop
after this batch. No fitting, tuning, MCD access, prior scoring or pooling.

Apply the frozen checkpoint and standalone POS independently to source
and CRF 28 on the same eligible [0,20) windows. Check contact first, then
timing, excluding failures from both encodes. Report exclusions against
24, then count all eligible people including abstentions in each coverage
and within-five yield denominator. Include 95% Wilson score intervals
without continuity correction for those proportions, one binary trial
per person per endpoint. Intervals describe binomial uncertainty only.
No independence assumption between encodes or methods, no significance
claims or post-hoc tests. Count accepted absolute errors above 10 BPM.
Compute paired MAE on common outputs by encode and by method across
encodes. Suppress magnitudes for fewer than three people. Count each
rejection flag once per abstaining person per method and encode, allowing
overlap. Show only reason names supported by at least three people in
that cell. No participant-level exports or demographic breakdowns.

Use only open CC BY 4.0 parts of Feng et al., EMPD, Taiyuan University
of Technology. Header traversal can run independently across archives.
Only selected new pairs enter local excerpting, recompression and
measurement. Retry failed byte transfers for the same ranges only.
Clean private working files after aggregate verification.

## Batch lock

The first 84 archive entries contained 40 people and 44 repeat
recordings. Both earlier selections were excluded, with the 12-person
digest matching the first lock. The 24 new locations have SHA-256
`df157ae729b115d07f268cc93f30c39c0d24098be27d317de09df469411c810d`.
Only these locations are eligible for scoring. Header-only lookahead
in later parts does not enter the batch.

Qian Feng et al., [Part 1](https://doi.org/10.5281/zenodo.18765701),
[Part 2](https://doi.org/10.5281/zenodo.18766031),
[Part 3](https://doi.org/10.5281/zenodo.18767005),
[Part 4](https://doi.org/10.5281/zenodo.18794932),
[Part 5](https://doi.org/10.5281/zenodo.18774420) and
[Part 6](https://doi.org/10.5281/zenodo.18794936), with header
lookahead into [Part 7](https://doi.org/10.5281/zenodo.18794938).
All listed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
For authorized replication with the first protocol's environment run

```
python -m unittest test_empd_external test_empd_batch2
python empd_batch2.py /private/EPMD_metadata.csv /private/checkpoint
```
