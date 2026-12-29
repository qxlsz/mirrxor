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
