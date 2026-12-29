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

---

# Bounded multi-scale fingerprint trial plan (long loops and drop bursts)

Sprint 01 follow-up to `a0e532b` (`near.py`, `results_near.json`). Locked before
running any `51000+` retrospective comparator or `61000+` prospective seed with
[multiscale.py](multiscale.py).

**Question.** In `a0e532b`, `NearRepeatGuard` (`near.py`) caught `48/48` short
re-encoded loops (`11-60` frames), but missed **`0/8`** long loops beyond `60`
frames (`loop_long_cbr`, `75-120` frames, `8/8` failed with `8.00 s` fabricated
`new_s`) and degraded on lag-warping frame drops (`loop_drop10_cbr`, `2/8` >
`2.0 s`, max `4.73 s`). Can a bounded multi-scale fingerprint detector covering
`11-600` frames (`0.37-20.0 s`) and drop bursts close those failures at equal
false-stop constraints (`< 1%` false stops on fresh live controls) with smaller
or comparable memory and sub-millisecond latency?

Compare three arms on identical synthetic frames, all loaded unmodified from
git with no production or app edits:
1. `78abd65`: exact CRC32 `RepeatGuard` wrapping `77ecb4a` `PulseDecoder`.
2. `78abd65+near`: `NearRepeatGuard` ([near.py](near.py), closest prior
   prototype from `a0e532b`) wrapping `78abd65`.
3. `78abd65+mscale`: `MultiScaleRepeatGuard` ([multiscale.py](multiscale.py))
   wrapping `78abd65`.

## Predeclared parameters and thresholds

Locked in [multiscale.py](multiscale.py) after inspecting development seeds
`2000..2025` only:

- Downsample & spatial filter: `64x48` BGR (`cv2.INTER_AREA`), `5x5` box
  spatial high-pass `hp = small - boxFilter(small, (5, 5))`.
- Drop/VFR-invariant temporal residual: `r = hp - hp_ema` with per-channel
  spatial mean removed, where `hp_ema` adapts causally with time constant
  `HP_EMA_TAU = 0.65 s` (`alpha = clip(1 - exp(-dt/0.65), 0.02, 0.35)`).
- Dual static + moving edge downweighting:
  `w = 1 / (1 + 0.25 * max(|grad(ema)|^2, |grad(small)|^2))`.
- Compact fingerprint: deterministic balanced orthogonal CountSketch
  (`SKETCH_SEED = 20261229`, `9216 -> 512`, 18 disjoint inputs per bucket with
  Rademacher `+/-1` signs), L2-normalized (`<= 1e-6` zeroed), stored in a
  single bounded ring of `602 x 512` float32 vectors + timestamps (`~1.9 MB`
  total including rolling accumulators, smaller than `near.py`'s `~2.35 MB`).
- Three temporal scales fed by one `(602, 512) @ (512,)` dot product per frame
  (cosine clip `+/-0.18`):
  - **Scale 1 (Frame-index, lags `11..600`):** `W_FAST = 24` (`THRESH = 0.066`)
    and `W_SLOW = 54` (`THRESH = 0.048`), sharpness
    `S(L) = R(L) - max(0, R(L-1), R(L+1))`.
  - **Scale 2 (Fine 30 Hz time-lag, `0.37..20.0 s`):** `W_FAST = 24`
    (`MIN_ACT = 16`, `THRESH = 0.066`) and `W_SLOW = 54` (`MIN_ACT = 20`,
    `THRESH = 0.048`), neighbor-gated unweighted-mean sharpness scaled by
    `sqrt(count / W)` AFTER subtracting immediate neighbors.
  - **Scale 3 (Coarse 2-slot / `66.7 ms` overlapping time-lag mean):**
    `W_COARSE = 75` (`MIN_ACT = 24`, `THRESH = 0.038`), neighbor-gated at
    `+/-2` slots (`+/-66.7 ms`) with zero order-statistic bias.

## Decisive test

Two strictly separated evaluation sets:
- **Retrospective comparator set (`51000..51007`):** reproduces `a0e532b`'s
  `loop_long_75_120_cbr` (`0/8` failure), `loop_drop10_cbr`, and
  `loop_short_cbr` on the exact prior seeds (reported separately from fresh
  prospective seeds).
- **Prospective fresh set (`61000..61007`):** never-before-run seeds, run once
  with no replacements. Reserved Pulse protocol seeds `9000..12099` remain
  blocked.

Pass rules for recommending `MultiScaleRepeatGuard` over `NearRepeatGuard`
(all six must hold on the prospective `61000+` set):

1. **Long-loop & drop-burst gap confirmed on `near`:** across prospective
   long-loop (`loop_long_75_120_cbr`, `loop_long_121_300_cbr`,
   `loop_long_301_540_cbr`, `loop_long_combo`, `loop_burst_long_cbr`,
   `loop_burst_jitter_cbr`, `loop_vfr_long_cbr`), `78abd65+near` triggers on
   `<= 10%` of eligible streams and emits nonzero fabricated `new_s`.
2. **Long loops & drop bursts stopped without fabricated windows:** across all
   9 core prospective long-loop and drop-burst scenarios (`72` streams:
   `loop_long_75_120_cbr`, `loop_long_121_300_cbr`, `loop_long_301_540_cbr`,
   `loop_long_combo`, `loop_drop10_cbr`, `loop_burst_short_cbr`,
   `loop_burst_long_cbr`, `loop_burst_jitter_cbr`, `loop_vfr_long_cbr`),
   `78abd65+mscale` triggers on `100%` of eligible streams, emits **`0.0 s`**
   of fabricated `new_s`, and cuts stale display time by `>= 75%` vs
   `78abd65+near` (report `0.55 s`, `2.0 s`, `3.0 s`, median and max stale
   time).
3. **Short loops, frame-locked VFR, and recovery preserved:** across
   `loop_short_cbr`, `loop_short_combo`, and `loop_vfr_framelock_cbr`,
   `78abd65+mscale` triggers on `100%` of eligible streams with `0.0 s`
   fabricated `new_s`; on `loop5_cbr`, emits `0.0 s` `new_s` and recovers
   within 5 BPM of truth in at least `75%` of eligible streams.
4. **Equal false-stop constraint on fresh live controls:** across all `136`
   prospective live control streams (`17` scenarios x `8` seeds covering
   periodic live pulse, slow/fast motion, temporal+spatial jitter, low texture,
   VFR, drops, drop bursts, and hiccups), `78abd65+mscale` has at most `1/136`
   false-stop streams (`< 1%`, matching `near`'s equal-constraint bar) and
   reduces mean `right_share` vs `78abd65` by at most `0.01` in every control
   scenario.
5. **Memory bounded:** fixed `MultiScaleFingerprintDetector` buffer memory is
   strictly smaller than `NearRepeatDetector` (`< 2,354 KB`).
6. **Latency budget:** standalone `MultiScaleFingerprintDetector` overhead on
   `640x480` frames has median `<= 1.0 ms` and p95 `<= 2.0 ms`.

## Boundary probes (reported whatever the outcome)

Three prospective boundary probes (`61000..61007`, 8 streams each) test
non-30-Hz clocks, weak texture, and the hard 20-second horizon limit:

- `loop_25fps_burst_cbr`: 25 fps long loop (`3-8 s`) with `0.35 s` drop bursts.
- `loop_lowtex_cbr`: 75-180 frame CBR loop with weak texture (`grain * 0.25`,
  `region_noise = 0.0`).
- `loop_beyond20s_cbr`: 620-650 frame (`> 20 s`) CBR loop beyond `MAX_LAG = 600`
  (expected structural limit: `0/8` triggered).
