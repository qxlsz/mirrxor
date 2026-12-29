# Freshness trial plan

Sprint 01, trial 10/200. Locked before any final seed was run.

**Question.** Frames keep arriving and their timestamps keep advancing. Can
the streaming decoder tell new optical evidence from old?

Compare two decoder versions, each plain and wrapped in [fresh.py](fresh.py),
on identical frames. `39e2d83` is the streaming decoder this branch starts
from. `77ecb4a` is the Mac freeze fix that landed during this trial, and the
closest baseline. Both load unmodified from git and run on Metal with
OpenCV's real face cascade. The frozen v0.4 weights are out of scope, so a
fixed average of the amplitude features stands in for the ranker.

## Decisive test

`loop`. After 22 seconds of a drawn face with a pulse, the last 11 to 60
images cycle for 24 seconds with advancing timestamps. No new evidence
arrives, so any number shown more than 0.55 seconds after the loop starts is
a failure. 20 streams.

1. The gap is real if `77ecb4a` fails in at least half of the streams.
2. The guard passes if it fails in none, around either version.
3. The guard must not change one displayed number in `steady`, `vfr`,
   `drop`, `burst`, `jitter`, `hiccup`, `missed` or `quiet`.
4. After a 5-second loop, `loop5` must show nothing until 20 seconds of new
   images, then the true rate in at least 7 of 8 streams.

Recommend the guard only if all four hold.

## Seeds

Final seeds start at 41000. Use 20 for `loop`, 30 for `handoff`, 16 for
`missed` and 8 for every other scenario. Run each seed once, with no
replacements. Seeds 9000 to 12099 belong to the Pulse protocol and the
runner refuses them. Two early sweeps outside this harness did use integers
in that range, with a different generator, so none of the protocol's
fixtures were drawn.

Development used harness seeds 0 to 503, so these predictions are not blind.
The guard passed all four rules there. It failed on `partial`, `still_cbr`,
`loop_cbr` and `swap`. Report those four and `resent` whatever the outcome.

## Scenarios

| Name | After 22 seconds of good video |
|---|---|
| still | Last image repeats |
| loop, loop5 | Last 11 to 60 images cycle, for 24 seconds or for 5 before live video returns |
| partial | Face region freezes while the background stays live |
| still_cbr, loop_cbr | Same faults, then the whole stream passes through a 300 kbit/s low-latency H.264 encoder |
| handoff | Face gone for 0.1 to 0.5 seconds, then someone else elsewhere, same skin tone, rate 24 to 40 BPM away |
| swap | Same place, same drawn face, different rate, no gap |

| Name | Valid pulse throughout |
|---|---|
| steady, vfr, drop, burst, jitter | 30 fps, 30 to 15 fps switching, 30% random drops, 0.5-second holes every 2 seconds, capture times off the grid by up to 12 ms |
| hiccup | Runs of 2 to 10 repeated images |
| missed | Face detection fails in 2% of 0.24-second slots |
| quiet | Weak pulse of 0.2 levels and a low-noise camera |
| resent | 30 fps feed that repeats images from a 15, 24 or 25 fps sensor |
