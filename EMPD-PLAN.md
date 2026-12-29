# Frozen single-window EMPD transfer check

Research only. Qian Feng et al., Taiyuan University of Technology,
[EMPD Part 1](https://doi.org/10.5281/zenodo.18765701) and
[Part 2](https://doi.org/10.5281/zenodo.18766031), both open under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Local excerpting,
remuxing, recompression and aggregate analysis only. Do not redistribute faces,
traces, identities, contact rates, individual predictions or logs.

Before scoring, traverse those two TARs in order using the v0.2 metadata
digest and matching CSV, RAW and AVI stems. Skip the first four distinct
Participants and every recurrence (the [pilot](protocol-v02.md) and transfer
reuse). Take the first recording per next distinct person up to 12.
Bind the ordered archive locations by one SHA-256. No replacements.
No MCD access, context, fitting, replay, threshold changes or model selection.
Use code at 133cc04 and the v04.sha256 single checkpoint and config.

One [0,20) window per person. Download up to 256 MiB of AVI prefix, remux
21 seconds without transcoding, then libx264 fast CRF 28 passthrough.
Require 600 frames before 20 s and a following frame, finite increasing
relative decoded timestamps, gaps <=50 ms, deviation from 30 Hz <50 ms,
and corresponding times within 40 ms through the boundary across prefix,
remux and encode. No rate correction. Assume simultaneous starts as documented.
Require Count 0..4079, finite 60 Hz contact PPG and nonflat first 1200 samples.
Use v0.2 Hann power peak on 42..180 BPM at 1 BPM spacing. Require >=20%
of in-band power within three bins either side of peak and both 10 s Hann
peaks within 10 BPM of full peak. These are prospective quality screens,
not evidence of absolute sync. Exclude invalid reference or timing for both
encodes. Stop on acquisition, pairing or execution errors.

Use v04.predict and the independent v0.2 POS comparator (mirror.windows,
mirror.analyze and argmax of first column). Keep structural and signal
abstentions in each eligible denominator. Per encode report output coverage,
absolute error <=5 per eligible window, count >10 and both MAEs only on
joint outputs. Also compare source and CRF on each method's intersection.
Report total counts, suppress MAEs below three distinct people. No subgroup
breakdowns, individual magnitudes or claims of clinical or population validity.

## Selection lock

The first 29 archive entries contained 16 distinct people. Four pilot
people and 13 repeat recordings were skipped, leaving 12 new people.
SHA-256 over Python default JSON serialization of the ordered list of
(part, CSV header offset, CSV length, video data offset, video length)
is 916401e1f9b2cd84813b766a016039b523d4376e841243fb6acca9e0bfe2e2f5.
The frozen weights SHA-256 is
bb462c2e874836ea2586222c3cbe80c4e6b9f4c6714c86438db1c4b128d1531a.

For authorized local replication use pulse/requirements.txt, FFmpeg and
curl supporting content-range output. Run from the repository root with
the Part 1 EPMD_metadata.csv and frozen single checkpoint directory.

```
python -m unittest test_empd_external
python empd_external.py /private/EPMD_metadata.csv /private/checkpoint
```

Before scoring, a prefix test showed FFmpeg can abort on a partial
trailing packet even beyond 20 s. Require the first 601 packets free
of corruption, discard corrupt tails during remux and retain all
three decoded clock checks. The 21 s remux is an upper bound.
