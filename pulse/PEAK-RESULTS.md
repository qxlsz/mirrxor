# Pulse replay peak investigation

**Stop here. The proposed rule failed.** No new participants or new
synthetic seeds were tested. The offline baseline already withheld four
of the five target errors. The proposal did the same, corrected none
and retained the fifth. It retained all three additional original misses
introduced by offline v0.4, and two of three introduced by single-window
v0.4, withholding the third. The subsets can overlap.

## What failed

Use [the original plan](PEAK-PLAN.md) and [regional rule](REGIONAL.md).
All 26 previously evaluated people are replay. A miss means strictly more
than 10 BPM absolute error. A correction means an actual reading within
five of the unchanged contact label. Windows and encodes are correlated.

| Replay misses | Count | Within 5 after any offset | Top five near reference | Other local peak | No local peak | Wrong peak has regional majority |
|---|---:|---:|---:|---:|---:|---:|
| Expanded v0.3 | 23 | 0 | 18 | 4 | 1 | 1 |
| Single v0.4 | 20 | 0 | 10 | 10 | 0 | 1 |
| Offline v0.4 | 11 | 0 | 9 | 2 | 0 | 0 |
| Five target v0.3 errors | 5 | 0 | 4 | 1 | 0 | 0 |
| New original misses, single versus expanded | 3 | 0 | 3 | 0 | 0 | 0 |
| New original misses, offline versus expanded | 3 | 0 | 3 | 0 | 0 | 0 |

The last three rows are subsets. Stronger peaks displaced plausible
alternatives in most misses. The top five are score maxima separated by
more than 5 BPM. Other peaks include weaker or closely spaced local
maxima. A local maximum near the label can occur by chance. It does not
establish that the pulse was recoverable. Only one of 23 expanded misses
had two regional POS maxima near the reference itself. Requiring two votes
at the selected rate would also reject 74 of 147 accurate expanded readings.

All regenerated source pairs were checked against the contact vector by
packet count. At 29.9 Hz the original five reference peaks moved by at
most 5 BPM across complete windows shifted by ±1 or ±2 seconds. One of
those errors crossed below or onto the 10 BPM boundary. Across all replay,
20/23 expanded, 18/20 single and 8/11 offline errors stayed above ten for
every tested shift. A secondary check found video header rates differed
from the benchmark by over 1 Hz for 6, 7 and 5 misses respectively.
Applying the header frequency scale to both streams over identical sample
indices brought none within five. These checks cannot resolve clock drift,
contact artifacts or real capture cadence. No labels or inputs were retimed.

## Locked development and replay

None of 525 settings passed the [development criteria](PEAK-PLAN.md).
The best retention-compliant diagnostic blended 10% regional support
with 90% other-window evidence, used exponent 0.5 and required support
of 0.9. This setting was frozen in 9829944 before replay. It retained
three large development errors, tying offline. It had two original
misses versus one for single-window v0.4, including one previously
accurate v0.3 reading. It passed all development controls. See the
[grouped counts](regional-development.json).

Across replay the rule added three readings within five compared with
offline, at the cost of two additional large misses. Each cell below
gives accepted, within five and over ten out of **208** attempts.
The proposal abstained 95, 149 and 206 times respectively.

| Encode | Expanded | Single | Offline | Proposed |
|---|---|---|---|---|
| Original | 109, 100, 6 | 108, 101, 6 | 112, 103, 7 | 113, 104, 7 |
| CRF 28 | 61, 46, 13 | 57, 45, 11 | 52, 48, 3 | 59, 50, 5 |
| CRF 43 | 6, 1, 4 | 4, 1, 3 | 2, 0, 1 | 2, 0, 1 |

| Versus | Corrected | Withheld | Still over 10 | New over 10 |
|---|---:|---:|---:|---:|
| Expanded | 2 | 15 | 6 | 7 |
| Single | 0 | 13 | 7 | 6 |
| Offline | 0 | 1 | 10 | 3 |

No prior large miss became a 6–10 BPM error. Both corrections against
expanded occurred on original video. All three new misses versus offline
were CRF 28. The same original errors persisted versus offline.
[Paired counts](regional-replay.json) include each encode and cohort,
all abstentions, matched counts and new errors. Error magnitudes and
individual records are withheld. Full precision comparison used only
group counts. The regional score did not distinguish competing peaks
reliably enough to fix the original errors.

On replay controls the rule accepted one smoothed-noise input of 100
in the 11000 block versus zero for either v0.4 variant and one for
expanded. It rejected every other negative and recovered every positive
exactly across the three blocks of 100 per kind. See the
[prior control results](v04-results.json). Do not promote this rule.

## Reproduction in an authorized private checkout

Use the environment and original fit instructions in
[RESULTS-v04.md](RESULTS-v04.md) through prepare_v04.py. Existing verified
packages can be reused with fresh caches from expand.py and prepare_v04.py.
Do not run independent testing under the prior evaluation's terminology.
All of those groups are now replay. Use unoptimized Python from pulse/.

```sh
umask 077
shasum -a 256 -c freeze.sha256 expanded.sha256 v04.sha256 context.sha256 regional.sha256
python diagnose_peaks.py
python timing_check.py
python search_regional.py > .private/development.json
diff regional-development.json .private/development.json
python replay_regional.py > .private/replay.json
python peak_subsets.py
diff regional-replay.json .private/replay.json
python -m unittest check test_expanded test_aggregates test_v04 test_context test_regional test_peak_results
```

The scripts verify baseline counts for each replay and exact offline parity
with regional weighting disabled. Only group-level counts are exported.
Remove recordings, derived signals and logs after verification. Keep the
[existing card restrictions](README.md). Synthetic inputs bypass the face
detector and do not model all recurring motion and lighting artifacts.
