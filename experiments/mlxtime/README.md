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
2. **Do not ship the single-miss reset unmeasured.** Restore the 0.55-second
   tolerance, or first measure detector misses on consented recordings.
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

## Run it

Use the versions in [DECODER.md](../../macpulse/DECODER.md) plus ffmpeg with
libx264. No weights are needed. The landed decoder is read from git, so fetch
`qxlsz/pulse-mac` first.

```sh
python -m unittest experiments.mlxtime.test_fresh
python -m experiments.mlxtime.trial 41000 20 loop
python -m experiments.mlxtime.trial latency
```

## Sources

Checked directly on 29 December 2026.

1. [Multi-subject heart rate from video](https://pmc.ncbi.nlm.nih.gov/articles/PMC6025486/). Tracking ends and detection restarts when the confidence flag falls.
2. [FDA draft guidance on pulse oximeters, January 2025](https://www.fda.gov/media/184896/download). Recommends showing when pulse rate data is not current. It covers oximeters and is not a claim about this prototype.
3. [Apple TN2445](https://developer.apple.com/library/archive/technotes/tn2445/_index.html). Discarding late frames stops latency from building up. After a discontinuity the next timestamp jumps.
4. [Mironenko et al., 2020](https://arxiv.org/abs/2004.12695). Irregular frame timing caused no significant spectral distortion in recordings from six smartphones.
5. [Timing correction for remote pulse, 2025](https://pmc.ncbi.nlm.nih.gov/articles/PMC11768942/). Missing samples can cause large errors without interpolation, which this decoder already does from capture times.

---

# Near-repeat detection for re-encoded loops (separate prototype)

Follow-up to trial 10/200 and `qxlsz/sprint-mac-loop` (`78abd65`,
`mac_app/LOOP.md`). Synthetic only, no app edits, no cameras, weights, or
participant files.

## Research-value-loop decision record

- **Claim and gap:** Exact CRC32 frame matching (`78abd65`) stops pixel-exact
  11-60 frame loops (`0/20` failed), but all `7/7` eligible re-encoded loops
  (`loop_cbr`, seeds `41000..41007`) evaded it and emitted false pulse readings
  for a median `17-20 s`, including completely fabricated post-onset-only
  windows. The unresolved objection is whether any near-repeat check can catch
  re-encoded, resized, and jittered loops in streaming video without falsely
  stopping on a stationary, low-motion, temporally periodic live pulse or on
  irregular frame timing.
- **Closest rival / alternative:**
  - *In-repo app comparator (read in full from git):* `78abd65` `RepeatGuard`
    (`mac_app/capture.py`, `mac_app/LOOP.md`) layered over `77ecb4a`
    `PulseDecoder` (which checks 0.6 s ROI brightness activity). Exact CRC32
    costs `0.022 ms` median with `0` false stops on controls, but breaks under
    any codec quantization, rescale, or pixel jitter.
  - *Published external alternatives (reviewed from public summaries/metadata
    only; full PDFs not downloaded):* Wang & Farid (2007, ACM MM&Sec, *Exposing
    Digital Forgeries in Video by Detecting Duplication*) detect cloned frame
    subsequences under lossy compression via pairwise spatial-temporal
    correlation matrices offline; Meta ThreatExchange PDQ / TMK+PDQF
    (`facebook/ThreatExchange/hashing/hashing.pdf`) use 256-bit DCT perceptual
    hashes and temporal match kernels for clip-level copy detection. Standard
    spatial perceptual hashes / raw frame similarity conflate a stationary
    periodic live face with a repeating loop (on dev seeds, raw downsampled
    frame similarity was higher on a low-noise periodic live face than on a
    300 kbit/s CBR loop). Remaining distinction: [near.py](near.py) operates
    causally per frame on edge-downweighted spatial-high-pass temporal second
    differences with local lag-sharpness subtraction
    `S(L) = R(L) - max(0, R(L-1), R(L+1))`, which cancels smooth 0.7-3.0 Hz
    cardiac periodicity while amplifying sharp integer-lag loop residuals.
- **Value:** A passing prototype proves re-encoded loops can be blocked before
  emitting fabricated readings (`new_s == 0`) at sub-millisecond cost without
  hurting periodic live pulse or irregular-timing controls, justifying a scoped
  follow-up integration decision after consented camera testing. A failing or
  high-false-stop result would keep the app on exact matching alone.
- **Decisive evidence:** Predeclared parameters and five pass rules locked in
  [PLAN.md](PLAN.md) and [near.py](near.py) at commit `05baea7` before running
  the retrospective `41000..41007` comparator set or the separate `51000+`
  prospective fresh set (`200` streams across faults, boundary probes, and `112`
  live controls).
- **Decision and bounds:** Keep as an isolated prototype; do not edit app code
  yet. Before app integration, validate false-stop rates on consented live
  camera recordings (real sensor noise, real codec/virtual-camera pipelines,
  and real v0.4 weights) and decide whether loops > 2 s (`> 60` frames) or
  loops with dropped frames matter operationally.

## Method and predeclared thresholds (`05baea7`)

[near.py](near.py) layers `NearRepeatGuard` around `78abd65` `RepeatGuard`
(loaded unmodified from git in [trial_near.py](trial_near.py)):

- Downsample BGR to `64x48` (`INTER_AREA`), apply `5x5` box spatial high-pass
  (`small - boxFilter`), then causal temporal second difference
  `hp[t] - 2*hp[t-1] + hp[t-2]` with per-channel mean removal.
- Downweight static sharp borders using a causal EMA (`alpha = 0.05`) gradient
  weight `1 / (1 + 0.25 * g2)` so subpixel spatial jitter does not dominate.
- L2-normalize each residual vector (vectors `<= 1e-6` zeroed), dot against a
  62-slot ring buffer covering lags `10..61`, clip per-frame cosines to
  `[-0.15, +0.15]` so isolated outliers or short hiccups cannot spike a window,
  and score `S(L) = R(L) - max(0, R(L-1), R(L+1))` for `L in [11, 60]`.
- Trigger if `max_L S_fast >= 0.056` (`W_FAST = 24` frames, `0.80 s`) or
  `max_L S_slow >= 0.042` (`W_SLOW = 45` frames, `1.50 s`). On trigger, reset
  the wrapped decoder, preserve monotonically non-decreasing `reading_id`, and
  return a blanked `status="near_repeat"` state.

## Retrospective comparator cases (`41000..41007`, exposed in prior trial)

Kept separate from prospective fresh seeds. Full outputs are in
[results_near.json](results_near.json). (`libx264` runs multi-threaded, so
re-encoding `41000..41007` shifts `77ecb4a` durations slightly vs `41641f7`.)

| Scenario (`41000..41007`) | Eligible | `78abd65` (`>0.55s` / `>2s`, med, `new_s`) | `78abd65+near` (`>0.55s` / `>2s`, med, max, `new_s`) |
|---|---:|---|---|
| **loop_cbr** | 7/8 | 7/7, 7/7, 17.40 s, `17.63 s` new | 3/7, **0/7**, **0.00 s**, **0.13 s**, **`0.00 s` new** |
| still_cbr | 7/8 | 4/7, 2/7, 0.07 s, `0.00 s` new | 4/7, 2/7, 0.07 s, 1.27 s, `0.00 s` new |

On all 7 eligible retrospective `loop_cbr` streams that evaded `78abd65`,
`78abd65+near` triggered on `7/7`, cut total `stale_s` from `90.30 s` to
`0.20 s` (`-99.8%`), eliminated all `17.63 s` of fabricated `new_s` windows,
and stopped every stream within `0.68 s` of onset (`0.13 s` past the `0.55 s`
grace; `4/7` stopped before `0.55 s`).

## Prospective fresh fault results (`51000+`, locked at `05baea7`)

| Scenario (`51000+`) | Eligible | `78abd65` (`>0.55s` / `>2s`, med, `new_s`) | `78abd65+near` (`>0.55s` / `>2s`, med, max, `new_s`) |
|---|---:|---|---|
| **loop_cbr** (`51000..51011`) | 11/12 | 11/11, 11/11, 19.37 s, `32.03 s` new | 6/11, **0/11**, **0.07 s**, **0.23 s**, **`0.00 s` new** |
| **loop_crf20** (`51000..51007`) | 8/8 | 8/8, 8/8, 7.35 s, `5.00 s` new | 7/8, **0/8**, **0.15 s**, **0.40 s**, **`0.00 s` new** |
| **loop_resize** (`51000..51007`) | 8/8 | 8/8, 8/8, 19.88 s, `23.93 s` new | 5/8, **0/8**, **0.03 s**, **0.20 s**, **`0.00 s` new** |
| **loop_up640** (`51000..51007`) | 8/8 | 8/8, 8/8, 17.90 s, `27.80 s` new | 6/8, **0/8**, **0.03 s**, **0.13 s**, **`0.00 s` new** |
| **loop_jitter** (`51000..51007`) | 7/8 | 7/7, 7/7, 17.36 s, `16.90 s` new | 6/7, **0/7**, **0.11 s**, **0.29 s**, **`0.00 s` new** |
| **loop_combo** (`51000..51011`) | 6/12 | 6/6, 6/6, 19.36 s, `15.12 s` new | 3/6, **0/6**, **0.10 s**, **0.35 s**, **`0.00 s` new** |
| **loop5_cbr** (`51000..51007`) | 7/8 | 7/7, 7/7, 4.40 s (7/7 rec @ 5.0 s) | 4/7, **0/7**, **0.03 s**, **0.10 s** (6/7 rec @ 25.78 s) |
| still_cbr (`51000..51007`) | 8/8 | 5/8, 2/8, 0.30 s, `0.00 s` new | 5/8, 2/8, 0.30 s, 1.40 s, `0.00 s` new |

Across all `48` eligible streams in the six core re-encoded loop scenarios,
`78abd65` failed `48/48` (`628.48 s` stale, `120.80 s` fabricated `new_s`).
`78abd65+near` triggered `48/48`, emitted **`0.00 s` fabricated `new_s`**,
reduced total `stale_s` to `4.73 s` (`-99.2%`), and stopped every stream within
`0.95 s` of loop onset (`0/48` past `2.0 s`, worst `0.40 s` past `0.55 s`).
Pre-onset eligibility was lower on `loop_combo` (`6/12`) because combined
CBR 300k + resize + brightness/spatial jitter already caused `77ecb4a` to
abstain pre-onset on 6 seeds.

On `loop5_cbr`, `78abd65+near` stopped all `7/7` eligible loops (`max_s = 0.10 s`,
`0.00 s` `new_s`) and recovered `6/7` (`85.7%`, median `25.78 s`). That fell
one stream short of the literal `7/8` count in predeclared Rule 4 because 1 of
8 streams was pre-onset ineligible under CBR 300k and a read-only post-hoc
check showed `NearRepeatGuard` released cleanly at `5.63-5.90 s` on all 8
seeds, while `77ecb4a`'s own `spatial_correlation` gate rejected the single
post-loop CBR window in the non-recovering stream.

## Prospective boundary probes (`51000..51007`, predeclared limits)

| Probe (`51000..51007`) | Eligible | `78abd65` (`>0.55s` / `>2s`, med, `new_s`) | `78abd65+near` (`>0.55s` / `>2s`, med, max, `new_s`) |
|---|---:|---|---|
| loop_drop10_cbr (10% post-onset drops) | 8/8 | 8/8, 7/8, 16.97 s, `12.67 s` new | 5/8, 2/8, 0.85 s, 4.73 s, `0.00 s` new (`8/8` trig) |
| loop_long_cbr (75-120 frame loops) | 8/8 | 8/8, 8/8, 9.37 s, `8.00 s` new | 8/8, 8/8, 9.37 s, 23.40 s, `8.00 s` new (`0/8` trig) |

Both structural limits behaved as predicted: random post-onset frame drops
warped integer lag `L` (cutting `new_s` to `0.00 s`, but `2/8` exceeded `2.0 s`,
up to `4.73 s`), and loops longer than `MAX_LAG = 60` frames (`> 2.0 s` at
30 fps) were completely invisible (`0/8` triggered).

## Prospective false stops on live controls (`51000..51007`, 112 streams)

| Control group | Scenarios (`8` seeds each) | `78abd65` mean `right_share` | `78abd65+near` false stops | Changed frames vs `78abd65` |
|---|---|---:|---:|---:|
| Temporally periodic live pulse | `periodic_exact`, `periodic_cbr`, `periodic_lownoise`, `steady`, `steady_cbr` | 1.000, 0.867, 0.308, 1.000, 0.876 | **0/40** | **0** |
| Low motion | `quiet`, `slow_drift`, `slow_drift_cbr` | 0.759, 1.000, 0.780 | **0/24** | **0** |
| Irregular frame timing | `vfr`, `drop`, `burst`, `jitter`, `hiccup`, `missed` | 1.000, 1.000, 0.930, 1.000, 0.870, 0.191 | **0/48** | **0** |
| **Total** | **14 scenarios (`112` streams)** | — | **0/112 (0.0%)** | **0** |

Zero false stops, zero triggers, and zero changed displayed frames occurred
across all `112` prospective live control streams (~78 minutes of synthetic
video), including exact-integer-period (`18, 20, 24, 25`-frame) stationary
sinusoidal pulses with and without CBR compression and low sensor noise.

## Runtime and memory (`640x480`, Apple Silicon, load average 28.8)

| Path | p50 ms | p95 ms | p99 ms | max ms |
|---|---:|---:|---:|---:|
| `NearRepeatDetector` standalone | **0.307** | **0.447** | 0.478 | 0.566 |
| `77ecb4a` (`PulseDecoder`) | 0.121 | 4.800 | 5.861 | 6.123 |
| `78abd65` (`RepeatGuard` + `77ecb4a`) | 0.146 | 4.959 | 5.708 | 6.296 |
| `78abd65+near` (full guarded push) | 0.443 | 5.032 | 5.925 | 6.897 |

The detector holds `2,354 KB` (`~2.3 MB`) of fixed float32 residual buffers
(`62 x 9216` normalized high-pass vectors plus rolling lag sums) and retains no
raw pixels.

## Near-repeat limitations

- **Detection delay (`0.55-0.95 s`):** Unlike exact CRC32, near-repeat
  detection accumulates 24-45 frames, so a pre-existing live reading lingers
  briefly (`0.03-0.40 s` past the `0.55 s` grace) before clearing, though no
  fabricated loop window (`new_s`) was emitted.
- **Horizon (`11-60` frames):** Loops longer than `60` frames (`> 2.0 s` at
  30 fps) evade the buffer (`0/8` caught on `loop_long_cbr`). Shorter loops
  (`2-10` frames) are caught via multiples `k*L in [11, 60]`.
- **Lag-warping drops:** Random frame drops *during* a re-encoded loop shift
  the integer frame lag and degrade speed (`loop_drop10_cbr`: `2/8` > `2.0 s`,
  max `4.73 s`).
- **Still re-encoded frames:** `still_cbr` carries no per-frame loop texture;
  `77ecb4a`'s ROI `_static` check remains necessary.
- **Heavy quantization / synthetic domain:** Extremely high CRF (e.g., CRF 28)
  or aggressive temporal denoising can erase broadband frame residuals; all
  fixtures here are synthetic drawn faces with a stand-in ranker, not real
  consented camera video or the frozen v0.4 weights.
- **External citations:** Wang & Farid (2007) and Meta ThreatExchange PDQ /
  TMK+PDQF were compared from public search summaries and repository metadata
  rather than full-text PDF inspection.

## Run near-repeat checks

```sh
python -m unittest experiments.mlxtime.test_near
python -m experiments.mlxtime.trial_near retro
python -m experiments.mlxtime.trial_near prospective
python -m experiments.mlxtime.trial_near latency
```

## Additional near-repeat sources

Checked via public web search on 29 December 2026 (summaries/metadata only;
full PDFs not downloaded).

6. Wang & Farid, *Exposing Digital Forgeries in Video by Detecting Duplication*, ACM MM&Sec 2007 (spatial-temporal correlation matrices for duplicated video subsequences under lossy compression).
7. Meta ThreatExchange, *PDQ & TMK+PDQF* ([facebook/ThreatExchange](https://github.com/facebook/ThreatExchange/blob/main/hashing/hashing.pdf)): DCT perceptual image hashing and temporal match kernels for near-duplicate video detection.

---

# Bounded multi-scale fingerprint detection for long loops and drop bursts

Follow-up to `a0e532b` (`near.py`, `results_near.json`). Synthetic only, no
production or app edits, no cameras, trained weights, or participant files.

## Research-value-loop decision record

- **Claim and gap:** `NearRepeatGuard` (`near.py`, `a0e532b`) stopped `48/48`
  short (`11-60` frame) re-encoded loops, but failed **`0/8`** on loops beyond
  `60` frames (`loop_long_cbr`, `75-120` frames, `8/8` failed with `8.00 s`
  fabricated `new_s`) and slowed under lag-warping frame drops
  (`loop_drop10_cbr`, `2/8` > `2.0 s`, max `4.73 s`). Expanding `near.py`'s
  `9216`-D float32 ring directly to the `600`-frame (`20 s`) `PulseDecoder`
  window would blow memory to `> 22 MB` and latency `~10x`, while its 3-frame
  second difference `hp[t] - 2*hp[t-1] + hp[t-2]` breaks across dropped frames,
  drop bursts, and VFR transitions. The unresolved question is whether a
  bounded multi-scale fingerprint detector can catch re-encoded loops across the
  full `11-600` frame (`0.37-20.0 s`) horizon and through drop bursts/VFR at
  equal false-stop constraints (`< 1%`) with smaller memory than `near.py` and
  sub-millisecond latency.
- **Closest rival / alternative:**
  - *In-repo closest comparator (read in full):* `NearRepeatGuard`
    ([near.py](near.py), `a0e532b`) layered over `78abd65` `RepeatGuard` and
    `77ecb4a` `PulseDecoder`. Holds `2,247 KB` init / `2,355 KB` post-run
    buffers (`0.268 ms` p50 standalone), catches `11-60` frame re-encoded loops
    in `0.6-0.95 s`, but has a hard `60`-frame (`2.0 s`) blind spot, breaks
    under frame-index lag warping, and suffered `3/16` live false stops under
    spatial+brightness jitter (`spatial_jitter_live`, `spatial_jitter_cbr`).
  - *Published external alternatives (checked from public web summaries and
    bibliographic metadata on 29 December 2026; full PDFs not downloaded):*
    Esmaeili, Fatourechi & Ward (*IEEE TIFS* 2011, TIRI-DCT) average short
    frame blocks into temporally informative representative images and apply 2D
    DCT for compact video copy fingerprints; Huang, Shen, Shao, Cui & Zhou
    (*IEEE TMM* 2010, *Practical Online Near-Duplicate Subsequence Detection
    for Continuous Video Streams*) compress streams into 1D video distance
    trajectories and linear smoothing functions for online subsequence
    matching. Both target general broadcast/clip copy detection rather than
    separating broadband replay residuals from smooth stationary periodic
    cardiac pulses (`0.7-3.0 Hz`) and periodic head motion.
  - *Remaining distinction:* [multiscale.py](multiscale.py) combines a
    drop- and VFR-invariant background-subtracted spatial high-pass residual
    (`hp - hp_ema`), dual static+moving edge downweighting
    `1 / (1 + 0.25 * max(|grad(ema)|^2, |grad(small)|^2))`, and a balanced
    orthogonal CountSketch (`9216 -> 512`) inside a single bounded `602`-slot
    ring (`1,924 KB` init / `1,996 KB` post-run) feeding three causal
    lag-sharpness scales (frame-index, neighbor-gated z-scaled 30 Hz time-lag,
    and zero-bias 2-slot overlapping time-lag).
- **Value:** A passing result closes the entire `20 s` `PulseDecoder` loop
  horizon and drop-burst/VFR failure modes at lower RAM than `near.py` and
  `0/136` false stops on fresh controls, establishing `MultiScaleRepeatGuard`
  as the stronger research candidate to carry into consented real-camera
  validation (while documenting the exact short-loop stale-time tradeoff vs
  `near.py`).
- **Decisive evidence:** Predeclared parameters, thresholds, scenarios, fresh
  `61000+` seeds, and six pass rules were locked in [PLAN.md](PLAN.md) and
  [multiscale.py](multiscale.py) at commit `5702b9f` before running any
  `51000+` retrospective comparator or `61000+` prospective seed. **All 6/6
  predeclared pass rules held** on the first run with no replacements.
- **Decision and bounds:** Keep as an isolated research prototype; do not edit
  production or app code yet. Next decision: validate false-stop rates, short-
  vs long-loop latency, and auto-exposure/autofocus sensitivity on consented
  real-camera recordings with the real v0.4 weights before deciding between
  shipping `MultiScaleRepeatGuard` standalone or adding a fast short-lag band.

## Method and predeclared thresholds (`5702b9f`)

[multiscale.py](multiscale.py) wraps `78abd65` `RepeatGuard` (loaded unmodified
from git in [trial_multiscale.py](trial_multiscale.py)) with
`MultiScaleRepeatGuard`:

- Downsample BGR to `64x48` (`INTER_AREA`), apply `5x5` box spatial high-pass
  `hp = small - boxFilter(small, (5, 5))`, and subtract a time-aware causal
  background EMA (`HP_EMA_TAU = 0.65 s`, `alpha in [0.02, 0.35]`). Because
  `hp - hp_ema` does not depend on `t-1` or `t-2`, dropped frames, drop bursts,
  and VFR transitions do not corrupt adjacent residuals.
- Suppress both static and moving borders via
  `w = 1 / (1 + 0.25 * max(|grad(ema)|^2, |grad(small)|^2))`.
- Compress the `9216`-D residual via a fixed balanced orthogonal CountSketch
  (`SKETCH_SEED = 20261229`, `9216 -> 512`, 18 disjoint inputs per bucket with
  `+/-1` signs), L2-normalize (`<= 1e-6` zeroed), and store `(vec, timestamp)`
  in one shared `602 x 512` float32 ring covering `11-600` frames
  (`0.37-20.0 s`).
- One `(602, 512) @ (512,)` dot product per frame (clipped to `+/-0.18`) feeds
  three causal lag-sharpness scales:
  - **Scale 1 (Frame-index, `11..600`):** `W_FAST = 24` (`>= 0.066`),
    `W_SLOW = 54` (`>= 0.048`).
  - **Scale 2 (Fine 30 Hz time-lag, `0.37..20.0 s`):** `W_FAST = 24`
    (`min_act = 16`, `>= 0.066`), `W_SLOW = 54` (`min_act = 20`, `>= 0.048`),
    neighbor-gated mean sharpness scaled by `sqrt(count / W)` after baseline
    subtraction.
  - **Scale 3 (Coarse 2-slot / `66.7 ms` overlapping time-lag mean):**
    `W_COARSE = 75` (`min_act = 24`, `>= 0.038`), neighbor-gated at `+/-2`
    slots with zero order-statistic bias.

## Retrospective comparator cases (`51000..51007`, exposed in `a0e532b`)

Kept strictly separate from prospective fresh seeds. Full structured output is
in [results_multiscale.json](results_multiscale.json).

| Scenario (`51000..51007`) | Eligible | `78abd65+near` (trig, `>2s`/`>3s`, med, max, `new_s`) | `78abd65+mscale` (trig, `>2s`/`>3s`, med, max, `new_s`) |
|---|---:|---|---|
| **loop_long_75_120_cbr** | 6/8 | **0/6**, 6/6 / 6/6, 13.85 s, 23.33 s, `16.10 s` new | **6/6**, **0/6 / 0/6**, **0.37 s**, **1.27 s**, **`0.00 s` new** |
| **loop_drop10_cbr** | 7/8 | 7/7, 2/7 / 1/7, 1.33 s, 4.73 s, `0.00 s` new | **7/7**, **1/7 / 0/7**, **1.27 s**, **1.70 s**, **`0.00 s` new** |
| loop_short_cbr | 6/8 | 6/6, 0/6 / 0/6, 0.03 s, 0.13 s, `0.00 s` new | 6/6, 1/6 / 0/6, 0.93 s, 2.33 s, `0.00 s` new |

On the exact `51000..51007` long-loop seeds where `near.py` missed `0/6`
eligible streams (`75.83 s` stale + `16.10 s` fabricated `new_s`), `mscale`
caught **`6/6`**, eliminated all `16.10 s` of fabricated `new_s`, and cut stale
time to `2.80 s` (`-96.3%`, `0/6` > `2.0 s`, max `1.27 s`).

## Prospective fresh fault results (`61000..61007`, locked at `5702b9f`)

| Scenario (`61000..61007`) | Eligible | `78abd65` (med, `new_s`) | `78abd65+near` (trig, `>2s`/`>3s`, med, max, `new_s`) | `78abd65+mscale` (trig, `>2s`/`>3s`, med, max, `new_s`) |
|---|---:|---|---|---|
| **loop_long_75_120_cbr** | 7/8 | 22.80 s, `15.87 s` | **0/7**, 7/7 / 7/7, 22.80 s, 23.40 s, `15.87 s` | **7/7**, 1/7 / **0/7**, **1.03 s**, 2.43 s, **`0.00 s`** |
| **loop_long_121_300_cbr** | 7/8 | 23.17 s, `24.10 s` | **0/7**, 7/7 / 7/7, 23.17 s, 23.43 s, `24.10 s` | **7/7**, **0/7 / 0/7**, **0.90 s**, 1.33 s, **`0.00 s`** |
| **loop_long_301_540_cbr** | 7/8 | 23.33 s, `28.10 s` | **0/7**, 7/7 / 7/7, 23.33 s, 23.40 s, `28.10 s` | **7/7**, **0/7 / 0/7**, **0.37 s**, 1.27 s, **`0.00 s`** |
| **loop_long_combo** | 7/8 | 23.44 s, `23.65 s` | 1/7, 6/7 / 6/7, 23.44 s, 23.45 s, `21.59 s` | **7/7**, 3/7 / **0/7**, **1.33 s**, 2.40 s, **`0.00 s`** |
| **loop_drop10_cbr** | 7/8 | 18.30 s, `18.67 s` | 7/7, 3/7 / 2/7, 0.93 s, 4.37 s, `0.00 s` | **7/7**, 3/7 / 1/7, 1.37 s, **2.70 s**, **`0.00 s`** |
| **loop_burst_short_cbr** | 8/8 | 17.77 s, `19.33 s` | 8/8, **0/8 / 0/8**, **0.55 s**, **0.73 s**, `0.00 s` | **8/8**, 7/8 / 1/8, 2.03 s, 2.87 s, **`0.00 s`** |
| **loop_burst_long_cbr** | 7/8 | 23.10 s, `23.40 s` | **0/7**, 7/7 / 7/7, 23.10 s, 23.37 s, `23.40 s` | **7/7**, 5/7 / **0/7**, **1.67 s**, 2.33 s, **`0.00 s`** |
| **loop_burst_jitter_cbr** | 8/8 | 22.43 s, `24.26 s` | 3/8, 8/8 / 8/8, 19.55 s, 23.46 s, `24.26 s` | **8/8**, 7/8 / 4/8, **2.58 s**, 8.96 s, **`0.00 s`** |
| **loop_vfr_long_cbr** | 7/8 | 23.30 s, `27.77 s` | 1/7, 7/7 / 7/7, 23.23 s, 23.40 s, `23.80 s` | **7/7**, **0/7 / 0/7**, **1.10 s**, 1.23 s, **`0.00 s`** |
| loop_short_cbr | 8/8 | 18.90 s, `27.80 s` | 8/8, **0/8 / 0/8**, **0.10 s**, **0.20 s**, `0.00 s` | **8/8**, **0/8 / 0/8**, 1.32 s, 1.40 s, **`0.00 s`** |
| loop_short_combo | 7/8 | 17.35 s, `21.13 s` | 7/7, **0/7 / 0/7**, **0.08 s**, **0.31 s**, `0.00 s` | **7/7**, 4/7 / **0/7**, 1.49 s, 2.35 s, **`0.00 s`** |
| **loop_vfr_framelock_cbr** | 7/8 | 11.43 s, `2.93 s` | **0/7**, 7/7 / 7/7, 11.43 s, 22.30 s, `2.93 s` | **7/7**, 4/7 / 1/7, **1.67 s**, 4.33 s, **`0.00 s`** |
| loop5_cbr (recovery) | 8/8 | 4.43 s, `0.00 s` | 8/8, 0/8, 0.12 s (8/8 rec @ 25.63 s) | **8/8**, 4/8 / **0/8**, 1.52 s (**7/8 rec @ 25.47 s**) |

Key prospective fault takeaways (all 6 predeclared pass rules met):

- Across the **9 core long-loop and drop-burst scenarios (`65` eligible
  streams)**, `78abd65+near` triggered on only `5/50` (`10.0%`) of the 7
  long-loop scenarios and emitted **`161.12 s`** of fabricated `new_s`
  (`1,048.84 s` total bad display time). `78abd65+mscale` triggered on
  **`65/65` (`100%`)**, emitted **`0.00 s` fabricated `new_s`**, and reduced
  total bad display time to **`99.89 s`** (**`-90.5%`** vs `near`, **`-88.7%`**
  stale-only, **`-92.4%`** vs `78abd65`'s `1,317.84 s`).
- On `loop5_cbr`, `mscale` triggered `8/8` (`0.00 s` `new_s`), released within
  `0.03-0.53 s` of live video returning (`5.03-5.53 s` post-onset on a read-only
  check across all 8 seeds), and recovered `7/8` (`87.5%`, median `25.47 s`).
- **Short-loop tradeoff:** inside `near.py`'s `11-60` frame window
  (`loop_short_cbr`, `loop_short_combo`, `loop_burst_short_cbr`), `near.py`
  triggers ~`1.2-1.5 s` faster (`0.08-0.55 s` median vs `1.32-2.03 s` for
  `mscale`), because `near.py` searches 12x fewer lags (`50` vs `590`) with
  `d2` residuals; both emit **`0.00 s`** fabricated `new_s`.

## Prospective boundary probes (`61000..61007`)

| Probe (`61000..61007`) | Eligible | `78abd65+near` (trig, med, `new_s`) | `78abd65+mscale` (trig, `>2s`/`>3s`, med, max, `new_s`) |
|---|---:|---|---|
| **loop_25fps_burst_cbr** | 7/8 | **0/7**, 23.11 s, `21.48 s` new | **7/7**, 4/7 / 1/7, **1.80 s**, 2.96 s, **`0.00 s` new** |
| loop_lowtex_cbr | 0/8 | — (`77ecb4a` abstained pre-onset) | — (read-only check: `0/8` pre, `8/8` post in `0.93-2.73 s`) |
| **loop_beyond20s_cbr** (`620-650f`) | 7/8 | 0/7, 23.33 s, `28.03 s` new | **0/7**, 7/7 / 7/7, 23.33 s, 23.37 s, `28.03 s` new |

`loop_25fps_burst_cbr` confirms the coarse overlapping time-lag scale catches
non-30-Hz clocks with drop bursts (`7/7`, `0.00 s` `new_s`). `loop_beyond20s_cbr`
confirms the hard `MAX_LAG = 600` (`20.0 s`) horizon limit (`0/7`).

## Prospective false stops on fresh live controls (`61000..61007`, 136 streams)

| Control group | Scenarios (`8` seeds each) | `78abd65+near` false stops (changed frames) | `78abd65+mscale` false stops (changed frames) | Max `right_share` drop (`mscale`) |
|---|---|---:|---:|---:|
| Periodic live pulse | `periodic_exact`, `periodic_cbr`, `periodic_lownoise`, `steady_cbr` | 0/32 (0) | **0/32 (0)** | 0.0000 |
| Motion | `slow_drift`, `slow_drift_cbr`, `fast_motion_cbr` | 0/24 (0) | **0/24 (0)** | 0.0000 |
| Jitter (temporal + spatial/brightness) | `jitter`, `spatial_jitter_live`, `spatial_jitter_cbr` | **3/24 (1,098)** | **0/24 (0)** | 0.0000 |
| Low texture | `quiet`, `low_texture`, `low_texture_cbr` | 0/24 (0) | **0/24 (0)** | 0.0000 |
| VFR, drops, bursts, hiccups | `vfr_cbr`, `drop_cbr`, `burst_cbr`, `hiccup` | 0/32 (0) | **0/32 (0)** | 0.0000 |
| **Total** | **17 scenarios (`136` streams)** | **3/136 (`2.2%`, 1,098 chg)** | **0/136 (`0.0%`, 0 chg)** | **0.0000** |

At equal false-stop constraints, `78abd65+mscale` achieved **`0/136` (`0.0%`)**
false stops and **`0`** changed displayed frames across every control category,
outperforming `78abd65+near` on live spatial+brightness jitter (`spatial_jitter_live`
`1/8`, `spatial_jitter_cbr` `2/8`, where `near` dropped `right_share` from
`0.8367` to `0.6437`).

## Memory and latency (`640x480`, Apple Silicon, load average 26.5)

| Metric / Path | `78abd65` | `78abd65+near` (`near.py`) | `78abd65+mscale` (`multiscale.py`) |
|---|---:|---:|---:|
| Detector fixed buffers (init / post-run KB) | — | 2,246.6 / 2,354.6 | **1,923.8 / 1,995.8** (`-15.2%`) |
| `tracemalloc` current / peak (KB, 650 frames) | — | 2,359.0 / 2,607.6 | **2,003.1 / 2,274.8** (`-12.8%`) |
| Standalone detector latency (p50 / p95 / p99 / max ms) | — | 0.268 / 0.302 / 0.335 / 0.361 | **0.371 / 0.379 / 0.385 / 0.502** |
| Full guarded push latency (p50 / p95 / p99 / max ms) | 0.198 / 6.138 / 6.571 / 7.014 | 0.623 / 6.650 / 7.072 / 7.247 | 0.786 / 6.997 / 7.594 / 26.502 |

## Multi-scale limitations

- **Short-loop stale-time tradeoff (`~1.0-2.0 s` vs `0.1-0.55 s` for `near.py`):**
  Searching 590 lags (10x horizon) requires higher sharpness thresholds
  (`0.066/0.048` vs `0.056/0.042`), so pre-existing live readings linger
  ~`1.2 s` longer on short `11-60` frame loops before clearing (though `new_s`
  is `0.00 s` across all scenarios).
- **Combined heavy drop bursts + spatial/brightness/timestamp jitter:**
  `loop_burst_jitter_cbr` still triggered `8/8` (`0.00 s` `new_s`), but `4/8`
  exceeded `3.0 s` stale time (median `2.58 s`, max `8.96 s`).
- **Hard 20-second (`600`-frame) horizon:** Loops longer than `600` frames
  (`loop_beyond20s_cbr`, `620-650` frames) evade detection (`0/7`), matching
  `RepeatGuard`'s 20-second boundary. At `> 30 fps` (e.g. `60 fps`), `600`
  frames covers proportionally less wall-clock time (`10 s`).
- **Still re-encoded frames and face swaps:** Neither `near.py` nor
  `multiscale.py` detects re-encoded still frames (`still_cbr`) or same-place
  face swaps; `77ecb4a`'s ROI freeze check remains necessary.
- **Synthetic-only domain and stand-in ranker:** All fixtures use drawn faces,
  synthetic noise/motion, and the amplitude-average stand-in ranker (not
  consented live cameras, real auto-exposure/autofocus, or frozen v0.4 weights).
  `loop_lowtex_cbr` had `0/8` pre-onset eligible streams in `77ecb4a`
  (raw detector caught `8/8` post-onset on a read-only check).
- **External citations:** Esmaeili et al. (2011) and Huang et al. (2010) were
  reviewed from public web summaries and metadata rather than full-text PDFs.

## Run multi-scale checks

```sh
python -m unittest experiments.mlxtime.test_multiscale
python -m experiments.mlxtime.trial_multiscale retro
python -m experiments.mlxtime.trial_multiscale prospective
python -m experiments.mlxtime.trial_multiscale latency
```

## Additional multi-scale sources

Checked via public web search on 29 December 2026 (summaries/metadata only;
full PDFs not downloaded).

8. Esmaeili, Fatourechi & Ward, *A Robust and Fast Video Copy Detection System Using Content-Based Fingerprinting*, IEEE Transactions on Information Forensics and Security, Vol. 6, No. 1, pp. 213-226, 2011 (TIRI-DCT temporally averaged representative images for compact video fingerprinting).
9. Huang, Shen, Shao, Cui & Zhou, *Practical Online Near-Duplicate Subsequence Detection for Continuous Video Streams*, IEEE Transactions on Multimedia, August 2010 (online video distance trajectories and linear smoothing functions for continuous streaming subsequence matching).
