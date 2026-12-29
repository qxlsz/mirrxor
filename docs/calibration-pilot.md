# Mirror · Does personal calibration improve pulse tracking on later days?

One consenting adult, one device setup, one prospective comparison. The primary
question is whether **five labeled minutes** improve both BPM and tracking of
change over raw POS and a constant personal prediction. This is a feasibility
experiment with engineering thresholds, with no clinical or population claims.

## Which recordings support a future-day test?

Require a stable person ID, ordered distinct dates or day indices, synchronized
reference and enough usable time on each side of the split. Reviewed primary
descriptions only. Access and file completeness remain untested.

| Source | Evidence and access | Use |
|---|---|---|
| [LADH paper](https://arxiv.org/pdf/2506.09718) and [author access instructions](https://github.com/McJackTang/FusionVitals) | Synchronized face RGB/IR and finger PPG. Authors report 11 people over 10 consecutive days and 10 single-day participants. Faculty must request access with an agreement via institutional email. | Genuine longitudinal candidate. The reported 240 videos do not transparently map to five daily states per person. Verify the manifest, synchronization and minutes before promising this split. |
| [AFRL / Estepp et al.](https://hero.epa.gov/reference/7215130/) | Nine synchronized cameras, stationary and motion trials, ECG and finger PPG. No access route or repeat dates verified in the abstract. | Trials alone cannot establish days. |
| [PURE](https://www.tu-ilmenau.de/neurob/data-sets-code/pulse-rate-detection-dataset-pure) | Ten people, six one-minute motion setups each with pulse reference. Academic requests only. | No documented day split and only six minutes each. |
| [MCD-rPPG](https://huggingface.co/datasets/kyegorov/mcd_rppg) | Hosted dataset, 600 people × two states × three views with synchronized PPG/ECG. | Views and rest/post-exercise pairs do not establish repeat dates. |
| [UBFC-rPPG](https://sites.google.com/view/ybenezeth/ubfcrppg) | Research links for eight simple and 42 shared game videos with oximeter waveforms and rates. | No documented person-by-day linkage across sets. |

## Minimal local alternative

1. Before recording, obtain explicit consent for the purpose, identifiable video,
   pulse, access, withdrawal and deletion. Allow stopping anytime. Disable audio,
   exclude bystanders, encrypt locally outside Git and cloud sync, restrict access
   to the operator and participant, delete recordings and derived personal data
   on withdrawal or within 30 days. Keep only nonidentifying summaries by agreement.
2. Schedule ten distinct dates at a similar time. On days 1–3 record two
   five-minute blocks per day. On days 4–10 record two one-minute blocks per
   day. A is seated quiet rest, B is seated immediately after an ordinary
   comfortable walk if already routine, otherwise another quiet block. Log which.
   Keep low-change days. Use the same camera, distance, diffuse light, fixed
   exposure and white balance. Log deviations. No activity target.
3. Capture 30 fps RGB with exposure timestamps and raw finger PPG at ≥100 Hz
   with sample timestamps, contact flags and a supported still hand. Use a
   shared monotonic clock or map device clocks by offset and drift from start
   and end triggers visible in video and logged on the reference channel.
   Check a third midpoint trigger independently. Reject blocks with >100 ms
   mismatch or missing timing evidence. Keep markers outside the face region.
   Never align by maximizing pulse agreement or rely on displayed rolling BPM.
4. Divide each block from onset into disjoint 30 s windows. Blind to POS,
   reject reference windows with contact loss, clipping, gaps >100 ms or
   ambiguous/missed beats on waveform review. Save reasons and peak times.
   For consecutive peaks inside the window use
   `y = 60 × (N−1)/(last−first)` in seconds, requiring ≥2 peaks.
   Replace lost calibration time only before test begins, in the same condition
   on calibration dates. If short, declare that budget unavailable. Never
   replace test failures.

## Lock before day 4

Freeze code, thresholds, day IDs and analysis. Fit only on the first 0, 2, 10
or 60 chronological usable paired windows (0/1/5/30 cumulative minutes).
Log elapsed time and rejects. The first five minutes target rest, so the 30 min
comparison also changes state and day diversity. Score every arm on exactly
the same seven future dates once, without updates or test-based selection.

- **0 min** — Track cheeks and forehead, average skin RGB, resample from
  timestamps to 30 Hz and run [POS](https://doi.org/10.1109/TBME.2016.2609282)
  with 1.6 s sliding normalization and overlap-add inside each window. Take
  60 times the strongest Hann-windowed spectral frequency in 0.7–3 Hz as
  `x`. Abstain for <90% usable face frames, gaps >200 ms or zero signal variance.
- **Each positive budget** — Compare constant `median(y_train)` and calibrated
  POS. Fit `y_hat = x + a + b × (x − mean_train(x))` by minimizing summed
  squared BPM residuals plus `400 × b²`. This shrinks the slope toward identity
  when pulse varies little. A pure offset cancels in differences. Inherit raw
  POS abstentions. The constant can predict even when video fails.

## Paired scoring and decision

Report counts per day and arm. Show valid reference / scheduled windows,
predictions / scheduled, and scorable / reference-valid windows. For changes
pair A with B at the same 30 s index on that date. Report complete scorable
pairs / scheduled pairs (14) and / reference-valid pairs. Never bridge gaps.
Score comparisons on common windows and common pairs, also showing the
constant on all valid references. Average errors within date then equally
across dates. Show each date and the number contributing to every estimate.

- Absolute MAE is mean `|prediction − y|` in BPM.
- Change MAE is mean `|(prediction_B − prediction_A) − (y_B − y_A)|` in BPM.
  Include **every** paired response, including zeros. The constant incurs
  `|Δy|`. Report flat predictions (|Δprediction| <2) when |Δy| ≥5 and false
  changes (|Δprediction| ≥5) when |Δy| <2, each with numerator and denominator.
- For each comparator report gain (comparator MAE minus calibrated MAE)
  and a descriptive 95% percentile interval from 10,000 paired resamples of
  whole test dates with replacement, seed 42. Keep all arms together. Show
  leave-one-date-out gains too. Seven dates give imprecise uncertainty,
  especially with serial dependence.

**Advance five minutes to replication** only with ≥90% reference validity,
≥80% scheduled pair coverage for each arm, ≥6 scorable dates and ≥4 dates
with a common |Δy| ≥5 pair. Require ≥1 BPM gain on both metrics against
both controls (raw and five-minute median), with all four lower bounds >0.
Insufficient coverage, variation or intervals spanning zero are inconclusive.
Otherwise retain raw POS if the gain target fails. Treat 1 and 30 minutes as
exploratory. Any revised rule needs fresh dates.

## First runnable check

Run this synthetic scoring check before building capture. It tests a flat
reference, a missed response and cancellation of a constant correction.

```sh
python3 -c '
from statistics import mean
y = [(70, 70), (70, 90)]
def errors(p):
    return (mean(abs(u-v) for pair, ref in zip(p,y) for u,v in zip(pair,ref)),
            mean(abs((b-a)-(d-c)) for (a,b),(c,d) in zip(p,y)))
assert errors([(70,70)]*2) == (5,10)
assert errors([(75,75),(75,95)]) == (5,0)
assert errors(y) == (0,0)
print("PASS")
'
```

Next bench-test timestamps with a pulsed LED and trigger log before human use.
Later, compare identical video encoders initialized randomly versus pretrained
on permitted unlabeled video from disjoint people. Match supervised source
training, compute for fine-tuning, seeds, calibration prefixes, masks and
metrics. Include zero personal labels and POS controls. Lock both models
before a fresh shared future-day holdout and exclude it from all pretraining.
