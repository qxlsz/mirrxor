# Can the streaming decoder tell new frames from old ones?

Sprint 01, trial 10/200. Synthetic only. Research use, no accuracy claims
about people.

**Not when old images loop.** If the last 11 to 60 images cycle with fresh
timestamps, the decoder reports a pulse set by the length of the loop. The
Mac freeze fix does not catch this. A small [guard](fresh.py) that remembers
which images it has already seen stops it in every test, and changed no
reading on valid video.

Uneven timing is not a problem. With correct capture times, variable frame
rate, 30% dropped frames and half-second holes produced no wrong number.

Two versions are compared. **Original** is the streaming decoder at
`39e2d83`. **Landed** is the Mac freeze fix at `77ecb4a`, which arrived
during this trial and is the closest baseline.

## Decisive test

The [plan](PLAN.md) was locked in `1bcea62` before the final seeds were run.
All four of its rules held. Each stream has 22 seconds of a drawn face with a
pulse, then a fault. A number shown more than 0.55 seconds into the fault
counts as a failure. Cells give failed streams and the median seconds that
such numbers stayed up.

| Fault | Original | Original + guard | Landed | Landed + guard |
|---|---|---|---|---|
| **Loop of 11 to 60 images** | 20/20, 17.4 s | **0/20** | 20/20, 17.4 s | **0/20** |
| 5-second loop, then live | 8/8, 4.4 s | 0/8 | 8/8, 4.4 s | 0/8 |
| Still image | 8/8, 2.4 s | 0/8 | 0/8 | 0/8 |
| Face frozen, background live | 8/8, 2.4 s | 8/8, 2.4 s | 0/8 | 0/8 |
| Still image, re-encoded | 7/7, 5.4 s | 7/7, 5.4 s | 6/7, 0.6 s | 6/7, 0.6 s |
| Loop, re-encoded | 7/7, 20.4 s | 7/7, 20.4 s | 7/7, 19.8 s | 7/7, 19.8 s |
| Someone else, elsewhere | 0/30 | 0/30 | 0/30 | 0/30 |
| Someone else, same place | 8/8, 6.9 s | 8/8, 6.9 s | 8/8, 6.9 s | 8/8, 6.9 s |

One re-encoded stream of each kind is left out because the original decoder
was not reading before the fault. After a 5-second loop the guard resumed
after 20 seconds of new images in all 8 streams. Full counts are in
[results.json](results.json).

## Frozen frames and the 42 BPM finding

**The 42 BPM reading belongs to the v0.1 estimator.** I rebuilt the clip from
`66bd73d` byte for byte and passed the same decoded frames to each version.
`mirror.py` reads 42 BPM. Neither current version ever shows a number. The
`stale_chroma` gate stops it, and that gate does not use the ranker weights.
The clip still passes the original decoder's `flat` gate (0.0001055 against
a limit of 0.0001), so `stale_chroma` should not be loosened. The finding is
narrow. Of CRF 26 to 30, only 28 and 29 trigger it, and only when ffmpeg
receives `rgb24`.

**Two different failures do exist on the current path.**

- *Old reading kept.* After a still image, the original decoder showed the
  previous rate for about 3 seconds. No window made only of the still image
  produced a number. The landed fix solves this.
- *New false reading.* Windows made only of looped images produced a number
  95% of the time. Twenty images at 30 fps read as 90 BPM for a true rate of
  72. The landed fix does not see it, because each image differs from the
  one before.

The landed app's own capture loop, driven by a synthetic source, passes these
numbers to the UI. From reading `app.py`, each window would also be stored
for Watch pairing. I added that test after the lock.

**A valid low-motion pulse still reads.** The original generator's live
72 BPM clip reads 72 at CRF 23 in all four arms. At CRF 28 both versions
withhold it, since a third of its frames are exact repeats. That agrees with
the skipped-block evidence in `2f8c602`. It also means a repeat alone does
not prove a freeze, so the guard never removes frames.

## Cadence

Evaluations came about once a second in all 40 unevenly or evenly timed
streams, and at most 1.33 seconds apart with half-second holes. The slowest push took 14 ms at 640x480 with
OpenCV's face detector on a busy M5 Max, against 33 ms per frame at 30 fps.

A 30 fps feed that repeats images from a 15, 24 or 25 fps sensor never
produced a reading in any arm. It is safe but silent.

If frames stop altogether, the decoder alone keeps its last number forever.
The landed app stops the session after 0.55 seconds. `guard.read(now)` blanks
the number instead, and also does so when frames arrive late or the two
clocks disagree. Unit tests cover those cases.

## What the landed fix costs

| Valid pulse, share of time shown correctly | Original | Landed |
|---|---|---|
| Face detection misses 2% of checks | 93% | **22%** |
| Short repeats of up to 0.33 seconds | 98%, 2 on/off changes | 94%, 92 changes |
| Weak pulse, low-noise camera | 83%, 3 changes | 78%, 338 changes |

The first row matters most. The landed decoder clears the whole 20-second
window after one missed detection. The evaluated v0.4 path accepted 15%
missing frames and gaps up to 0.55 seconds. The 2% rate is my assumption.
Real miss rates need consented recordings.

## Face switching

A person who appears elsewhere was caught in all 30 final streams. The old
face box samples the background until the next detection, which usually
trips an existing gate. One of 30 development streams did fail in the original
decoder, for 5 seconds. The guard has a rule for that, but this is thin
support and the landed decoder does not need it.

A person who appears in the same place keeps the previous rate on screen for
about 7 seconds, in every arm. This is the worst case, with an identical
drawn face and only the rate changed. A real change of rate in one person
looks the same to the decoder.

## Closest baseline

In this repository it is `77ecb4a`, which compares brightness in the face
regions over 0.6 seconds. It covers partial and re-encoded freezes that the
guard misses, so the two belong together. The nearest published approach
gives each person a track and restarts detection when tracking confidence
drops [1]. Its authors avoided occlusion during measurement.

## Limitations

- The v0.4 weights were out of scope. A fixed average of the amplitude
  features replaced the ranker. The exact numbers and durations may change
  with the real one.
- Images must match exactly. Re-encoding or a camera effect between repeats
  defeats the guard.
- I have no evidence of how often a real camera loops old buffers. Looping
  virtual cameras are the plausible source.
- Loops of 20 seconds or longer count as new video.
- Faces, pulses and noise are drawn. Development seeds were seen before the
  plan was locked.

## Recommendation

1. **Add the repeat check to the landed Mac decoder.** Keep its region check.
   (Implemented in `qxlsz/sprint-mac-loop` `78abd65` as `RepeatGuard`.)
2. **Keep the single-miss hard reset for now; do not ship bounded miss recovery
   under the zero-stale-switch gate.** See the tracking-gap follow-up below:
   bounded continuity lifts 2% miss availability from 22.1% to 90.7%, but
   reintroduces stale switch readings where hard reset achieves 0 failures.
   Measure real detector miss rates and causes on consented recordings first.
3. Leave `stale_chroma` as it is.
4. Do not tune a threshold for same-place switches on synthetic faces.

To integrate, wrap the decoder in `mac_app/capture.py` and send
`guard.read(now)`. Add `stale` to the statuses that blank the preview in
`accept()`. The guard passes the app fixture's frame order, keeps
`reading_id` rising across restarts, and adds under 0.1 ms per frame.

```python
guard = FreshDecoder(PulseDecoder(model))
guard.push(frame_bgr, captured_at)
state = guard.read(time.monotonic())  # Same clock as captured_at.
```

## Follow-up: bounded recovery from missed detections

Synthetic only. Isolated prototype in [recovery.py](recovery.py); locked plan
in [GAPS-PLAN.md](GAPS-PLAN.md) (`6acfc47`); fresh-seed output in
[gaps-results.json](gaps-results.json). No cameras, no participant files, no
identity recognition, no retained imagery (only the pre-miss 4-float face box,
3x3 scalar ROI RGB means and timestamps).

### Decision record (`research-value-loop`)

- **Claim and gap:** `77ecb4a` and `78abd65` (`qxlsz/sprint-mac-loop`,
  `mac_app/LOOP.md`) hard-reset the 20-second window on any single missed Haar
  detection, cutting 2% miss display time to 22.1% while still failing 8/8
  0-gap same-position switches (`swap`). We tested whether fail-closed bounded
  recovery (bridging <= 0.55 s misses with geometric and scalar ROI-color
  continuity) recovers 2% miss availability without stale pulse after face loss
  or same-location person switches.
- **Closest alternatives:**
  1. `77ecb4a` + `FreshDecoder` / `78abd65` `RepeatGuard` (hard reset on every
     miss; current baseline in `mac_app/LOOP.md`).
  2. `39e2d83` + `FreshDecoder` (unguarded 0.55 s missing-sample interpolation
     with coarse 0.35-width box jump check and no ROI presence check).
  3. Published rPPG tracking-loss methods: compressive tracking with confidence
     restart [1], and KLT/Kalman tracker-detector cascades (identified via
     public literature search only; primary KLT/Kalman papers beyond [1] were
     not read in full here).
- **Decisive test (locked in `6acfc47`):** Recommend bounded recovery only if
  all five hold on fresh seeds (`52000+`): (1) `missed` reaches >= 0.80 right
  share and beats `77ecb4a+guard` by >= +0.40 with 0.0 s wrong; (2) 0 failed
  streams on `loss`, `loss_long`, `miss_then_still`, `loop`, and `partial`;
  (3) 0 failed streams on every switch scenario (`handoff`, `same_place_gap`,
  `same_place_diff_miss`, `same_place_twin_miss`, `same_place_occluded`,
  `swap`); (4) 0 new switch failures where hard reset achieves 0; (5) no
  control regressions on `steady`, `hiccup`, `quiet`, `drop`.
- **Outcome:** **Do not recommend bounded recovery.** Rules 1, 2 and 5 passed,
  but Rules 3 and 4 failed decisively.

### Fresh-seed results (`52000+`) vs `78abd65` (`mac_app/LOOP.md`)

All arms share one OpenCV Haar cascade per stream on identical synthetic frames
and the stand-in mean amplitude ranker.

| Control (share of time within 5 BPM, 0.0 s wrong in all arms) | `78abd65` `LOOP.md` (`41000+`) | `77ecb4a+guard` | `39e2d83+guard` | `77ecb4a+recovery+guard` |
|---|---:|---:|---:|---:|
| `missed` (2% slots, 24 fresh streams) | 22.1% | **22.1%** | 88.0% | **90.7%** |
| `missed_5pct` (5% slots, 16 streams) | — | 0.0% | 52.7% | 56.3% |
| `steady` (8 streams) | 100% | 100.0% | 100.0% | 100.0% |
| `hiccup` (8 streams) | — | 89.2% | 96.5% | 89.2% |
| `quiet` (8 streams) | 78% | 82.2% | 86.6% | 82.2% |
| `drop` (8 streams) | — | 99.9% | 100.0% | 99.9% |

| Fault (failed streams > 0.55 s past onset, median stale s) | `78abd65` `LOOP.md` (`41000+`) | `77ecb4a+guard` | `39e2d83+guard` | `77ecb4a+recovery+guard` |
|---|---:|---:|---:|---:|
| `loss` (permanent loss, 12 streams) | — | 0/12 | 0/12 | 0/12 |
| `loss_long` (0.8–2.0 s loss, 12 streams) | — | 0/12 | 0/12 | 0/12 |
| `loss_short_return` (0.1–0.5 s wall, 12 streams; premature) | — | 0/12 (1 prem.) | 0/12 (1 prem.) | 0/12 (0 prem.) |
| `miss_then_still` (0.24 s miss then freeze, 8 streams) | — | 0/8 | 0/8 | 0/8 |
| `loop` (exact 11–60 frame loop, 12 streams) | 0/20 | 0/12 | 0/12 | 0/12 |
| `partial` (face frozen, background live, 8 streams) | — | 0/8 | 8/8, 2.4 s | 0/8 |
| `handoff` (different location, 0.1–0.5 s gap, 20 streams) | 0/30 | 0/20 | 0/20 | 0/20 |
| `same_place_gap` (same place, 0.1–0.5 s empty wall, 20 streams) | — | 2/20, max 0.4 s | 2/20, max 0.4 s | **0/20** |
| `same_place_diff_miss` (different person during 0.24 s miss, 20 streams) | — | **0/20** | 5/20, max 7.0 s | **2/20**, max 7.0 s |
| `same_place_occluded` (skin-toned occluder 0.28–0.48 s, 12 streams) | — | **0/12** | 7/12, 6.0 s | **7/12**, 6.0 s |
| `same_place_twin_miss` (same appearance during 0.24 s miss, 16 streams) | — | **0/16** | 16/16, 6.5 s | **16/16**, 7.0 s |
| `swap` (0-gap identical face, 16 streams) | 8/8, 6.9 s | **16/16**, 7.4 s | 16/16, 7.4 s | **16/16**, 7.4 s |

Plain `77ecb4a` and `77ecb4a+recovery` (without `FreshDecoder`) matched their
guarded counterparts on every scenario except `loop`, where both unguarded arms
failed 12/12 (median 17.93 s). Median push time at 640x480 was 0.216 ms for
`77ecb4a+recovery+guard` vs 0.204 ms for `77ecb4a+guard` (p95 6.337 vs 6.153 ms
at load average 63.8).

### What the evidence separates

1. **Fail-closed continuity beats naive gap tolerance and closes a sub-0.24 s
   empty-gap leak in `77ecb4a`.** Checking per-frame scalar ROI shifts
   (`|colors - saved_colors| <= 6.0`) immediately invalidated empty gaps shorter
   than Haar's 0.24 s check cadence (`same_place_gap`: 0/20 vs 2/20 in
   `77ecb4a+guard`; `loss_short_return` premature windows: 0/12 vs 1/12) and
   cut `same_place_diff_miss` from 5/20 (`39e2d83+guard`) to 2/20 while
   lifting `missed` to 90.7%.
2. **Hard reset strictly dominates non-identity continuity on gapped same-place
   switches.** Any rule without identity recognition or retained imagery that
   bridges a missed detection must pass a replacement subject whose box and
   scalar ROI luminance fall within stationary drift tolerance
   (`same_place_diff_miss` 2/20, `same_place_occluded` 7/12,
   `same_place_twin_miss` 16/16; all 0 failures under hard reset).
3. **No tested arm solves 0-gap `swap` (16/16 failed, median 7.4 s).** Without
   a detection gap, identity signal, or several cardiac cycles (~7 s) for the
   half-window gate to trip, a 0-gap same-place rate jump is indistinguishable
   from one person's heart rate changing.

### Additional limits of the tracking-gap study

- Synthetic faces are stationary; real head motion, lighting drift, or
  auto-exposure could trigger false resets from the `ROI_DELTA = 6.0` check or
  change the miss-recovery trade-off.
- The stand-in mean amplitude ranker replaced the frozen v0.4 weights, so exact
  durations (e.g., 7.0–7.4 s on `swap`) may shift with real weights.
- Synthetic 2% and 5% Haar miss rates are assumptions; real stationary miss
  rates and the share of misses caused by head turns/occlusions vs detector
  flicker remain unmeasured without consented recordings.

### Next decision

Keep `77ecb4a` hard reset + `78abd65` `RepeatGuard` as the default. Do not
merge `BoundedRecovery` into `macpulse/` or `mac_app/`. Before revisiting miss
recovery:

1. Measure real Haar miss rates and causes (stationary flicker vs head
   turn/occlusion) on consented recordings.
2. If stationary detector flicker is the real bottleneck, prefer reducing
   flicker at the detector itself (e.g., evaluating a steadier non-identity
   face detector rather than bridging missed detections) so hard reset on true
   loss stays intact.
3. Optionally evaluate the per-frame scalar ROI-jump check *without* miss
   bridging on consented lighting-drift recordings if closing sub-0.24 s empty
   gaps is needed.

## Follow-up: per-frame discontinuity reset on zero-gap same-location swaps

Synthetic only. Isolated prototype in [discontinuity.py](discontinuity.py);
locked plan in [SWAP-PLAN.md](SWAP-PLAN.md) (`01e2586`); fresh-seed output in
[swap-results.json](swap-results.json). No cameras, no participant files, no
face recognition, no stored templates, no retained imagery (only 16 transient
previous-frame scalar floats: 3x3 ROI RGB means, 3 non-face background RGB
means, and 4 unsmoothed Haar box floats, overwritten every frame and cleared on
every reset), and **no weakening of any existing `77ecb4a` or `FreshDecoder`
reset**.

### Decision record (`research-value-loop`)

- **Claim and gap:** At `8ae9da4`, all five tested arms—including the
  recommended default `77ecb4a+guard` (`78abd65` `RepeatGuard` full reset on
  misses)—failed 16/16 on zero-gap same-location swaps (`swap`, median 7.4 s
  stale), and `77ecb4a+guard` also leaked 2/20 on `same_place_gap` when empty
  gaps fell between `0.24` s Haar checks. We tested whether a strictly additive
  per-frame discontinuity reset using transient non-identifying signal changes
  (`DiscontinuityReset`: background-compensated ROI step `REL_DELTA = 8.0`,
  normalized ROI chromatic/regional step `CHROMA_DELTA = 0.045`, and unsmoothed
  Haar box step `BOX_STEP = 0.16`) reduces stale seconds on zero-gap swaps
  without weakening base resets or losing coverage under lighting and motion,
  and quantified the remaining stale-seconds-versus-coverage boundary.
- **Closest alternatives:**
  1. **Full reset on misses + exact-loop guard (`77ecb4a+guard` / `78abd65`):**
     Current default. Hard-resets on any missed Haar detection, `> 0.35` box
     jump (every `0.24` s), whole-frame `64x48` cut `> 26`, freeze, or exact
     loop; no per-frame ROI discontinuity check.
  2. **Raw per-frame ROI jump reset without miss bridging
     (`77ecb4a+raw_roi+guard`, `RawRoiReset`):** Directly isolates the
     `|colors[t] - colors[t-1]| > 6.0` check from [recovery.py](recovery.py)
     (`8ae9da4` Recommendation #3) on top of `77ecb4a` hard resets, with no
     background compensation and no unsmoothed box-velocity check.
  3. **Published rPPG discontinuity / multi-subject approaches:** Per-track
     confidence restart [1] and sliding-window buffer flushing on spatial/IoU
     loss or signal-quality drops (public literature survey only; identity-based
     re-identification is explicitly out of scope).
- **Decisive test (locked in `01e2586`):** Recommend adopting
  `DiscontinuityReset` into `macpulse/` / `mac_app/` only if all five hold on
  fresh locked seeds (`63000+`, 300 streams): (1) >= 80% total stale-second
  reduction across observable zero-gap swaps (`swap_diff`, `swap_skin`,
  `swap_geom`, `swap_scale`), with `0` failures on `swap_skin`, `swap_geom`,
  and `same_place_gap`; (2) `0` failed streams on `loss`, `loop`, `partial`,
  `handoff`, and `same_place_twin_miss`, `missed` coverage `<= 77ecb4a+guard`,
  and `0.0` s wrong across all controls; (3) `<= 2.0` pp coverage loss vs
  `77ecb4a+guard` on every global-lighting, motion, and standard control while
  beating `77ecb4a+raw_roi+guard` on `light_blip_global` and `motion_brisk`;
  (4) `<= 5.0` pp coverage loss on face-only `screen_flash`; (5) report
  `swap_indistinguishable` explicitly as a non-identifying ceiling.
- **Outcome:** **Hold (do not merge unconditionally into `macpulse/` or
  `mac_app/`).** Rules 1 and 3 passed decisively (`-99.8%` stale seconds on
  observable zero-gap swaps with `0.0` pp loss on all 10 global-lighting,
  motion, and standard controls), but **Rule 4 failed decisively**
  (`screen_flash` lost `-16.5` pp vs the `<= 5.0` pp gate). In addition, Rule 2
  recorded a shared single-frame (`0.03` s) `partial` boundary event in
  `77ecb4a` itself (seed `63000`, identical across all five arms; zero
  weakening), and Rule 5 confirmed `20/20` failures (`7.40` s median) on
  optically indistinguishable swaps across every arm.

### Fresh-seed stale seconds vs coverage (`63000+`, 300 streams)

All five arms share one OpenCV Haar cascade per stream on identical synthetic
frames and the stand-in mean amplitude ranker (`0.0` s wrong in all 132 control
streams across all arms).

| Control (mean coverage within 5 BPM, Δ vs `77ecb4a+guard`) | `77ecb4a+guard` | `77ecb4a+raw_roi+guard` | `77ecb4a+discontinuity+guard` |
|---|---:|---:|---:|
| `steady` (8 streams) | 100.0% | 100.0% (0.0 pp) | **100.0% (0.0 pp)** |
| `missed` (2% slots, 16 streams — hard-reset invariant) | 22.8% | 22.8% (0.0 pp) | **22.8% (0.0 pp)** |
| `quiet` (8 streams) | 81.9% | 81.9% (0.0 pp) | **81.9% (0.0 pp)** |
| `hiccup` (8 streams) | 86.1% | 86.1% (0.0 pp) | **86.1% (0.0 pp)** |
| `drop` (8 streams) | 100.0% | 100.0% (0.0 pp) | **100.0% (0.0 pp)** |
| `light_gradient` (±8% lateral wave, 12 streams) | 58.3% | 58.3% (0.0 pp) | **58.3% (0.0 pp)** |
| `light_blip_global` (1-frame +8% ambient flash, 12 streams) | 87.2% | 25.6% (**-61.6 pp**) | **87.2% (0.0 pp)** |
| `light_step_global` (+10% room-light step, 12 streams) | 43.3% | 40.3% (-3.0 pp) | **43.3% (0.0 pp)** |
| `screen_flash` (1-frame +10% face-only flash, 12 streams) | 42.1% | 25.6% (-16.5 pp) | **25.6% (-16.5 pp)** |
| `motion_slow` (±12 px x / ±6 px y sway, 12 streams) | 79.5% | 71.7% (-7.8 pp) | **79.5% (0.0 pp)** |
| `motion_brisk` (±18 px x / ±10 px y sway, 12 streams) | 87.6% | 63.3% (**-24.3 pp**) | **87.6% (0.0 pp)** |
| `motion_jolt` (12 px sudden posture shift, 12 streams) | 66.6% | 65.1% (-1.5 pp) | **66.6% (0.0 pp)** |

| Swap or fault (failed streams > 0.55 s past onset; median s; total stale s) | `77ecb4a+guard` | `77ecb4a+raw_roi+guard` | `77ecb4a+discontinuity+guard` |
|---|---:|---:|---:|
| `swap_diff` (0-gap different person, 24 streams) | 24/24, 0.40 s (30.60 s) | 1/24, 0.00 s (0.40 s) | **1/24, 0.00 s (0.40 s)** |
| `swap_skin` (0-gap skin/tint shift only, 20 streams) | 20/20, 0.40 s (8.00 s) | 0/20, 0.00 s (0.00 s) | **0/20, 0.00 s (0.00 s)** |
| `swap_geom` (0-gap sub-0.35 position shift, 20 streams) | 19/20, 4.40 s (82.83 s) | 0/20, 0.00 s (0.00 s) | **0/20, 0.00 s (0.00 s)** |
| `swap_scale` (0-gap sub-0.35 face-size change, 16 streams) | 16/16, 7.40 s (71.40 s) | 0/16, 0.00 s (0.00 s) | **0/16, 0.00 s (0.00 s)** |
| **Subtotal observable 0-gap swaps (80 streams)** | **79/80 (192.83 s)** | **1/80 (0.40 s, -99.8%)** | **1/80 (0.40 s, -99.8%)** |
| `swap_indistinguishable` (0-gap identical face, 20 streams) | 20/20, 7.40 s (145.00 s) | 20/20, 7.40 s (145.00 s) | **20/20, 7.40 s (145.00 s)** |
| **All 0-gap swaps combined (100 streams)** | **99/100 (337.83 s)** | **21/100 (145.40 s, -57.0%)** | **21/100 (145.40 s, -57.0%)** |
| `same_place_gap` (0.1–0.5 s empty wall, 20 streams) | 2/20, max 0.40 s (0.80 s) | 0/20 (0.00 s) | **0/20 (0.00 s)** |
| `same_place_twin_miss` (identical face during 0.24 s miss, 12 streams) | 0/12 (0.00 s) | 0/12 (0.00 s) | **0/12 (0.00 s)** |
| `loss` (permanent loss, 8 streams) | 0/8 (0.00 s) | 0/8 (0.00 s) | **0/8 (0.00 s)** |
| `loop` (exact 11–60 frame loop, 8 streams) | 0/8 (0.00 s) | 0/8 (0.00 s) | **0/8 (0.00 s)** |
| `partial` (face frozen, background live, 8 streams) | 1/8, max 0.03 s (0.03 s) | 1/8, max 0.03 s (0.03 s) | **1/8, max 0.03 s (0.03 s)** |
| `handoff` (different location, 0.1–0.5 s gap, 12 streams) | 0/12 (0.00 s) | 0/12 (0.00 s) | **0/12 (0.00 s)** |

Plain `77ecb4a` and `77ecb4a+discontinuity` (without `FreshDecoder`) matched
their guarded counterparts on every scenario except `loop`, where both
unguarded arms failed 8/8 (median 21.43 s, 165.47 s total), confirming
`FreshDecoder` / `RepeatGuard` remains mandatory. On `partial` seed `63000`,
all five arms emitted one 30 Hz frame (`0.033` s) past `ONSET + 0.55` s at the
exact boundary of `77ecb4a._static()`. At 640x480 (load average `41.5`), median
push time was `0.447` ms for `77ecb4a+discontinuity+guard` vs `0.216` ms for
`77ecb4a+guard` and `0.214` ms for `77ecb4a+raw_roi+guard` (p95 `6.589` vs
`9.424` vs `6.360` ms).

### What the evidence separates

1. **Transient non-identifying discontinuity checks eliminate 99.8% of stale
   time on observable zero-gap swaps without weakening any existing reset.**
   `DiscontinuityReset` cut total stale seconds across the 80 observable
   zero-gap streams from `192.83` s (`79/80` failed in `77ecb4a+guard`,
   especially `swap_geom` `82.83` s and `swap_scale` `71.40` s where shifts stay
   below Haar's `0.35` motion gate) to `0.40` s (`1/80` failed), closed the
   sub-`0.24` s `same_place_gap` leak (`2/20 -> 0/20`), and preserved `22.8%`
   `missed` and `0/12` `same_place_twin_miss` identically.
2. **Background ratio compensation and unsmoothed box velocity strictly
   dominate raw per-frame ROI resets under lighting and motion.** `RawRoiReset`
   (`|ΔRGB| > 6.0`) paid `-61.6` pp on `light_blip_global`, `-24.3` pp on
   `motion_brisk`, `-7.8` pp on `motion_slow`, `-3.0` pp on
   `light_step_global`, and `-1.5` pp on `motion_jolt`. `DiscontinuityReset`
   achieved the exact same `0.40` s swap residual while paying **0.0 pp** on
   all ten of those controls.
3. **Two hard non-identifying limits remain.**
   - *Face-only display flashes (`screen_flash`: `-16.5` pp):* when illumination
     jumps on the face alone while the background stays constant, a 1-frame
     luminance-sensitive rule cannot separate a uniform screen flash from a
     uniform-skin-brightness swap (`swap_skin`).
   - *Optically indistinguishable zero-gap swaps (`swap_indistinguishable`:
     `20/20`, median `7.40` s, `145.00` s total in all arms):* accounting for
     `99.7%` (`145.00 / 145.40` s) of remaining stale time, two identical faces
     differing only in cardiac rate/phase change by `<= 1.1` green levels at
     onset (inside stationary noise `2.58`), so no causal non-identifying
     per-frame rule can detect them before the half-window gate trips.

### Limits of the zero-gap swap study

- Synthetic faces, lighting, and planar translations are stylized; real 3D head
  rotations, specular highlights, non-uniform monitor reflections, camera
  auto-exposure ramps, and real skin-tone distributions are unmeasured without
  consented recordings.
- The stand-in mean amplitude ranker replaced the frozen v0.4 weights, so exact
  stale durations (e.g., `7.40` s on `swap_indistinguishable`) and control
  coverage rates may shift with the real ranker.
- The 1-frame `screen_flash` control tests an immediate single-frame reset;
  real desktop screen flashes and swaps may differ in duration and magnitude.
- Development seeds `700–703` were inspected before locking `01e2586`; final
  results come strictly from fresh unseen seeds `63000+` run once with no
  replacements.

### Next decision (zero-gap swaps)

Keep `77ecb4a` hard reset + `78abd65` `RepeatGuard` as the default; do not
merge `DiscontinuityReset` into `macpulse/` or `mac_app/` yet. Before deciding:

1. Measure real face-only display-flash and auto-exposure step rates on
   consented desktop recordings to quantify real coverage loss against the
   `-99.8%` observable zero-gap swap stale-second reduction.
2. If brief face-only display flashes are common in consented desktop use,
   predeclare and test a strictly transient **sustained-step** variant (e.g.,
   comparing frame `t` against `t-2` across 2 consecutive shifted frames so a
   1-frame display flash passes while a persistent swap still resets within
   `<= 0.1` s, still with zero templates or identity recognition).
3. Document optically indistinguishable zero-gap swaps (~`7.4` s stale until
   half-window rejection) as an explicit system limit rather than introducing
   face recognition or stored templates.

## Run it

Use the versions in [DECODER.md](../../macpulse/DECODER.md) plus ffmpeg with
libx264. No weights are needed. The landed decoder is read from git, so fetch
`qxlsz/pulse-mac` first.

```sh
python -m unittest experiments.mlxtime.test_fresh experiments.mlxtime.test_recovery experiments.mlxtime.test_swap_reset
python -m experiments.mlxtime.trial 41000 20 loop
python -m experiments.mlxtime.gaps_trial fresh
python -m experiments.mlxtime.gaps_trial latency
python -m experiments.mlxtime.swap_trial fresh
python -m experiments.mlxtime.swap_trial latency
```

## Sources

Checked directly on 29 December 2026.

1. [Multi-subject heart rate from video](https://pmc.ncbi.nlm.nih.gov/articles/PMC6025486/). Tracking ends and detection restarts when the confidence flag falls.
2. [FDA draft guidance on pulse oximeters, January 2025](https://www.fda.gov/media/184896/download). Recommends showing when pulse rate data is not current. It covers oximeters and is not a claim about this prototype.
3. [Apple TN2445](https://developer.apple.com/library/archive/technotes/tn2445/_index.html). Discarding late frames stops latency from building up. After a discontinuity the next timestamp jumps.
4. [Mironenko et al., 2020](https://arxiv.org/abs/2004.12695). Irregular frame timing caused no significant spectral distortion in recordings from six smartphones.
5. [Timing correction for remote pulse, 2025](https://pmc.ncbi.nlm.nih.gov/articles/PMC11768942/). Missing samples can cause large errors without interpolation, which this decoder already does from capture times.
