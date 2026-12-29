# Exact replay check for Mac capture

This is a source-only experiment based on 77ecb4a and the synthetic timing
trial at 41641f7. The standalone package has not been rebuilt. Results use
generated frames, the OpenCV face cascade and a fixed average of amplitude
features in place of trained weights. They do not establish accuracy on people.

## Behavior

Capture checks each resized BGR frame before inference. It tracks only the
shape, CRC32 and last capture time for each distinct image in the last 20
seconds, with a hard cap of 2,400 entries. Replaying an image refreshes its
expiry so a short loop cannot become fresh simply by running for 20 seconds.
The guard is session-local. The earlier ROI and camera-stall checks remain.

A single repeat may occur on valid input. During a short hold, an existing
reading may remain visible, but the guard defers publishing new evaluations
until an unseen image arrives. After 0.55 seconds without a new image it
resets the decoder, preserves the last published sequence number and returns
an empty result. The UI clears the preview and personal estimate before
adding any window to history or calibration. Previously accepted historical
windows remain available for delayed Watch samples. Recovery requires a
fresh 20-second window. Clock gaps discard the fingerprint history too.

## Synthetic results

The capture regression inverts the old 20-frame replay assertion. A 72 BPM
positive control precedes the replay. The app no longer forwards 90 BPM.
The actual capture loop also passed seeds 41000–41019 with no new evaluation
during replay. A failure in the timing comparison means a wrong or stale
number displayed more than 0.55 seconds into the fault.

| Scenario | 77ecb4a | With repeat check |
|---|---:|---:|
| Exact 11–60 frame loops | 20/20 failed | 0/20 failed |
| Five-second loop and return | 8/8 failed | 0/8 failed, 8/8 recovered |
| Still frame | 0/8 failed | 0/8 failed |
| Steady pulse, correct display time | 100% | 100% |
| Weak low-motion pulse, correct display time | 78% | 78% |
| Detector misses in 2% of slots, correct display time | 22.1% | 22.1% |
| Re-encoded loops | 7/7 eligible failed | 7/7 eligible failed |
| Re-encoded still images | 5/7 eligible failed | 5/7 eligible failed |
| Face switches to a different location | 0/30 failed | 0/30 failed |
| Same-position face switches | 8/8 failed | 8/8 failed |

No displayed BPM changed in the 80 control streams (steady, variable rate,
drops, half-second gaps, jitter, short repeats, missed detections, quiet and
resent). Feeds repeating 15, 24 or 25 fps frames at 30 fps remained silent.
The comparison applied the trial's stream and scoring functions to identical
inputs through the 77ecb4a decoder with and without the capture guard.

Median recovery was 24.97 seconds from loop onset, including the five-second
fault. One of eight re-encoded streams lacked a pre-fault reading. Same-place
switches retained the wrong rate for a median 6.9 seconds. Missing detections
still reset the whole window. No face identity or detector policy changed.

CRC32 collisions can cause false holds. Image changes from codecs, overlays
or a moving background can evade exact matching. Loops lasting 20 seconds
or longer and loops beyond the entry cap are outside the guarantee. This
check cannot determine whether a novel image is live.

On this Studio, 1,800 timed 640×480 synthetic pushes after 200 warmups took
0.022 ms median and 0.025 ms p95 with a no-op decoder, excluding inference
and IPC. The input buffer was reused with a changing pixel. Python allocation
tracking measured about 128 kB at 600 entries and 695 kB at 2,400 entries.

## Reproduce

Use a local environment with the app dependencies and the trial commit
already present. The second command group extracts synthetic fixtures only.

```sh
python -m unittest mac_app.test_loop
fixtures=$(mktemp -d)
git archive 41641f7 experiments/mlxtime | tar -x -C "$fixtures"
PYTHONPATH="$fixtures" python -m mac_app.check_mlxtime
```
