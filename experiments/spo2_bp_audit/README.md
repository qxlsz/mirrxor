# Baseline-memorization audit for blood pressure and oxygen claims

**Would a model that ignores the camera pass your test?** This harness invents people, runs nine blood pressure and four oxygen models on them, and applies gates fixed in advance. It uses the Python standard library only. It opens no recording, dataset or network connection.

**Every number here describes the generator.** Nothing is evidence that a camera can measure either quantity. The [evidence review](../../docs/contactless-spo2-bp-evidence.md) concludes that it cannot yet, and holds the locked gates in section 1.

## Run

Python 3.9 or later, from the project root:

```sh
python3 -m unittest experiments.spo2_bp_audit.test_audit
python3 -m experiments.spo2_bp_audit --seeds 20 --sizes 60
python3 -m experiments.spo2_bp_audit --json experiments/spo2_bp_audit/results.json
```

The tests take a few seconds. The last line rebuilds the pinned results in about two minutes of CPU time. It uses two processes unless you pass `--workers`. The answer does not depend on that number.

## Result

200 invented cohorts of 60 people, 20 per skin-tone group. BP is systolic.

| Simulated BP model | Resting MAE, mmHg | Usual resting BHS grade | Cohorts passing every gate |
|---|---:|---|---:|
| `resting_mean`, repeats the calibration reading | 3.3 | A | **0** |
| `demographics`, age, sex and body mass index | 5.7 | B | **0** |
| `face_lookup_shared_people`, windows split at random | 4.1 | A | **0** |
| `face_lookup_new_people`, split by person | 8.8 | D | **0** |
| `heart_rate` | 4.7 | A or B | **0** |
| `maneuver_average`, usual response to each maneuver | 3.3 | A | **0** |
| `tracker_aging`, calibration drifts | 4.1 | A | **0** |
| `tracker_weak_on_dark_skin` | 4.2 | A | **0** |
| `tracker_working` | 4.1 | A | **199** |

Oxygen works the same way. A constant 97% scores 1.2 points at rest and 15.9 once saturation falls to 70%. The working models pass at least 90% of cohorts from 45 people upward. [`results.json`](results.json) has all sizes and sweeps.

## Gates

| Gate | Asks |
|---|---|
| G1 | Did the reference move enough, in enough people? A resting-only set stops here |
| G2 | Does the predicted change follow the real one, overall **and** between people inside each maneuver? |
| G3 | Does it beat predicting no change by 30%? |
| G4 | How many large changes were called flat, the wrong way or, for oxygen, normal? |
| G5 | Which later visit is the first to fail without a new cuff reading? |
| G6 | Does every skin-tone group pass G2 to G4 alone, with a small gap between groups? |
| G7 | Is the oxygen error (A_rms) at most 3.5 points over 70–100%? |

A gate that cannot be evaluated counts as failed. G2 needs its second half because a camera can see the maneuver. A model that returns the usual response passes everything else.

## Files

| File | Holds |
|---|---|
| `cohort.py` | Invented people, visits and maneuvers, with every assumed spread |
| `models.py` | The simulated models |
| `metrics.py` | MAE, BHS grade, 5 ± 8 rule and closed forms for normal errors |
| `gates.py` | G1 to G7 |
| `optics.py` | How colour filters and white balance change the oxygen ratio |
| `study.py` | Repeats over cohorts, plus exploratory sweeps |

To audit real predictions, call `gates.bp_gates(people, windows, predictions)`. People need a `tone`. Windows need `person`, `state`, `visit` and `reference`, with the state names used in `cohort.py`. Keep real inputs in the Git-ignored `.private/` folder.

## Limits

- The working tracker has a noise of 4 mmHg by construction. No camera has shown that.
- The change gates need people to respond differently. With a between-person spread of 4 mmHg, the working tracker passed only 65 of 100 cohorts.
- Errors are normal and independent. Real faults come in runs.
- Skin tone only scales the signal here. Real effects also shift it.
- Thresholds are engineering choices. They are not a clinical or regulatory standard.
