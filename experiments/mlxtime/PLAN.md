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

---

# Near-repeat trial plan (re-encoded loops)

Sprint 01 follow-up to trial 10/200 and `qxlsz/sprint-mac-loop` (`78abd65`,
`mac_app/LOOP.md`). Locked before running any `41000+` comparator or `51000+`
prospective seed with [near.py](near.py).

**Question.** Exact CRC32 frame matching (`78abd65`) stops exact 11-60 frame
loops, but all 7/7 eligible re-encoded loops (`loop_cbr`, seeds `41000..41007`)
evaded it. Can a separate streaming near-repeat guard stop re-encoded loops
under compression, resize and jitter without false stops on temporally periodic
live pulses, low-motion faces, or irregular frame timing?

Compare three arms on identical synthetic frames, all loaded unmodified from
git with no app edits:
1. `77ecb4a`: landed Mac ROI freeze fix alone.
2. `78abd65`: `RepeatGuard` wrapping `77ecb4a` (closest app comparator).
3. `78abd65+near`: `NearRepeatGuard` ([near.py](near.py)) layered around
   `78abd65`.

## Predeclared parameters and thresholds

Locked in [near.py](near.py) after inspecting development seeds `1000..1025`
only:

- Downsample: `64x48` BGR (`cv2.INTER_AREA`), spatial high-pass via `5x5` box
  filter (`small - boxFilter(small, (5, 5))`).
- Temporal filter: causal second difference `d2[t] = hp[t] - 2*hp[t-1] + hp[t-2]`,
  per-channel spatial mean removed.
- Static-edge downweighting: causal EMA (`alpha = 0.05`) gradient weight
  `w = 1 / (1 + 0.25 * g2)`.
- Normalization and lag matching: unit L2 norm (vectors `<= 1e-6` zeroed),
  lags `L in [11, 60]` (buffered `10..61` for immediate neighbors), per-frame
  cosine clipped to `[-0.15, +0.15]`.
- Local lag sharpness: `S(L) = R(L) - max(0, R(L-1), R(L+1))` over two rolling
  windows:
  - Fast window `W_FAST = 24` frames (`0.80 s` at 30 fps), `THRESH_FAST = 0.056`.
  - Slow window `W_SLOW = 45` frames (`1.50 s` at 30 fps), `THRESH_SLOW = 0.042`.
- Trigger: `max_L S_fast(L) >= 0.056` or `max_L S_slow(L) >= 0.042`.

## Decisive test

Two strictly separated evaluation sets:
- **Retrospective comparator set (`41000..41007`):** existing `loop_cbr` and
  `still_cbr` cases from `41641f7` / `78abd65` (8 streams each; already exposed
  in the prior trial, reported separately from prospective fresh cases).
- **Prospective fresh set (`51000+`):** never-before-run seeds, run once with
  no replacements. Reserved Pulse protocol seeds `9000..12099` remain blocked.

Pass rules for recommending near-repeat integration (all five must hold on the
prospective `51000+` set):

1. **Gap confirmed:** on prospective `loop_cbr` (12) + `loop_combo` (12),
   `78abd65` fails (`> 0.55 s`) in at least 75% of eligible streams with median
   false-display duration `>= 5.0 s` and nonzero fabricated post-onset-only
   readings (`new_s > 0`).
2. **Re-encoded loops stopped without fabricated windows:** across all six core
   prospective re-encoded loop scenarios (`loop_cbr` 12, `loop_crf20` 8,
   `loop_resize` 8, `loop_up640` 8, `loop_jitter` 8, `loop_combo` 12),
   `78abd65+near` emits `0.0 s` of post-onset-only loop readings (`new_s == 0`)
   and stops every eligible stream within `2.0 s` of loop onset
   (`failed_2s == 0`). Report both `0.55 s` and `2.0 s` metrics.
3. **False stops bounded on live controls:** across all 112 prospective live
   control streams (14 scenarios x 8 seeds: `periodic_exact`, `periodic_cbr`,
   `periodic_lownoise`, `steady`, `steady_cbr`, `quiet`, `slow_drift`,
   `slow_drift_cbr`, `vfr`, `drop`, `burst`, `jitter`, `hiccup`, `missed`),
   `78abd65+near` has at most `1/112` false-stop streams (`< 1%`) and reduces
   mean `right_share` vs `78abd65` by at most `0.01` in every control scenario.
4. **Recovery:** on prospective `loop5_cbr` (8 streams), `78abd65+near` emits
   `new_s == 0` and recovers within 5 BPM of truth in at least 7 of 8 eligible
   streams after live video returns.
5. **Runtime budget:** standalone `NearRepeatDetector` overhead on `640x480`
   frames has median `<= 1.0 ms` and p95 `<= 2.0 ms`.

## Boundary probes (reported whatever the outcome)

Two prospective stress probes (`51000..51007`, 8 streams each) test predeclared
structural limits of fixed-integer lag matching and are reported separately:

- `loop_drop10_cbr`: 11-60 frame CBR loop with 10% random frame drops after
  onset (warps integer frame lag `L`).
- `loop_long_cbr`: 75-120 frame (`2.5-4.0 s`) CBR loop beyond `MAX_LAG = 60`.
- `still_cbr` (`51000..51007`): re-encoded still image (relies on `77ecb4a`'s
  ROI freeze check rather than loop lag matching).
