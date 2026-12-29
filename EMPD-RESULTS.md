# Single-window Pulse v0.4 transfer to EMPD

**No evidence for release.** On the source clips, standalone POS produced
two more readings within five BPM than frozen v0.4. After recompression,
all four POS outputs missed by more than ten BPM. Single v0.4 abstained
on ten of eleven eligible windows, leaving too little overlap to compare
CRF 28 mean errors.

The [locked protocol and attribution](EMPD-PLAN.md) cover Feng et al.,
[EMPD Part 1](https://zenodo.org/records/18765701) and
[Part 2](https://zenodo.org/records/18766031), CC BY 4.0. Among 29 archive
entries we skipped the four distinct v0.2 pilot people and 13 repeats.
All 12 new people passed contact checks. One failed timing (the source
packet clock also failed the 600-frame boundary). No replacement.
Each of the remaining 11 people contributed one matched 20 s window
per encode. No MCD evaluation, training or gate changes.

| Encode | Method | Coverage | Within 5 / all eligible | Over 10 | Abstentions |
|---|---|---:|---:|---:|---:|
| Source | Single v0.4 | 4/11 (36%) | 4/11 (36%) | 0 | 7 |
| Source | POS | 6/11 (55%) | 6/11 (55%) | 0 | 5 |
| CRF 28 | Single v0.4 | 1/11 (9%) | 1/11 (9%) | 0 | 10 |
| CRF 28 | POS | 4/11 (36%) | 0/11 (0%) | 4 | 7 |

For a denominator including the timing exclusion, within-five counts
per 12 selected are 4/12 and 6/12 on source, 1/12 and 0/12 on CRF 28,
respectively. The exclusion is separate from method abstentions.

| Paired comparison | Joint outputs | First MAE (BPM) | Second MAE (BPM) |
|---|---:|---:|---:|
| Source, single vs POS | 4 | 0.50 | 0.75 |
| CRF 28, single vs POS | 1 | withheld | withheld |
| Single, source vs CRF 28 | 1 | withheld | withheld |
| POS, source vs CRF 28 | 4 | 1.00 | 34.75 |

Only joint outputs enter each row. Counts are shown and magnitudes
withheld below three people. A small archive-order sample, a single
early window per person and differing gates limit interpretation.
Contact spectral checks and relative video clocks cannot establish
absolute hardware synchronization. Source means the published AVI.
The re-encode is one local stress test, with no claim about other codecs,
devices, populations or clinical performance.

Protocol dab802e, sample lock 6b5c456, packet handling 281a432 and
evaluation 903f9ab preceded scoring. Verified frozen scorer, configuration
and weights against the manifests. Used pulse/requirements.txt versions,
FFmpeg 9.1, checked byte ranges prefetched into private temporary storage
and three local decoding workers. Removed temporary selection, waveforms,
videos and helper files after aggregation.
