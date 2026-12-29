# Stop the covariance-weighted blend

**Fourteen accepted readings changed. None gained or lost accuracy
within 5 BPM or crossed the 10 BPM error boundary.** Both arms produced
145 accurate readings and six large errors among 158 accepted attempts.
The [locked rule](SIGNATURE.md) at 2d928b9 required an actual gain.
Stop here and retain v0.4 for comparison.

The 56 pinned file digests, 28 packet/vector pairs, full model digest and
nine baseline counts matched. All 672 decisions had identical acceptance.
Both arms produced exactly five spaced local peaks on every usable slot.
Neither list filling nor out-of-range reading fallback was needed.

| Encode | Usable / scheduled | Oracle hits before → after | Oracle gained / lost | Accepted | Changed | Accurate both | Accurate gained / lost | Over 10 both | Over 10 added / removed |
|---|---|---|---|---|---|---|---|---|---|
| Original | 171 / 224 | 158 → 162 | 4 / 0 | 101 | 5 | 95 | 0 / 0 | 1 | 0 / 0 |
| CRF 28 | 171 / 224 | 139 → 137 | 2 / 4 | 53 | 8 | 49 | 0 / 0 | 3 | 0 / 0 |
| CRF 43 | 176 / 224 | 81 → 91 | 17 / 7 | 4 | 1 | 1 | 0 / 0 | 2 | 0 / 0 |

An oracle hit means any candidate within five of contact, including
abstentions on usable video. Among the six baseline large errors, hits
went from 1 to 1 on original, 1 to 1 on CRF 28 and 0 to 1 on CRF 43.
Only one of four previously unsupported errors acquired a close peak.
The inference rule had no contact input and did not correct that error.

## Controls

Each cell gives the sum of hit counts across 27 same-slot participant
rotations and the maximum count in any one rotation. Divide the sum by
27 for the average. Reading counts use the identical acceptance mask.

| Encode | Oracle v0.4 | Oracle blend | Accurate v0.4 | Accurate blend |
|---|---|---|---|---|
| Original | 2142 / 96 | 2190 / 99 | 441 / 27 | 439 / 27 |
| CRF 28 | 2132 / 99 | 2112 / 103 | 215 / 15 | 210 / 14 |
| CRF 43 | 2490 / 110 | 2509 / 105 | 24 / 2 | 23 / 2 |

The 91 CRF 43 oracle hits fell below the rotated average. The extra
candidate support there could be accidental. Original and CRF 28
exceeded every rotation in both arms. These are descriptive comparisons
on reused FIT with repeated participants and encodes. They establish
neither generalization nor a limit on recoverability. The fixed color
direction may vary in suitability with camera and lighting.

The full refit accepted zero of 100 fixtures per noise type in both
arms (flat, white, smooth, shared). Mask equality is by construction.
These fixtures cannot establish safety on other artifacts.

## Reproduce

Follow the [MCD terms and attribution](../pulse/README.md) in a fresh
authorized checkout with pinned pulse dependencies, FFmpeg and Python
assertions enabled. Delete the private directory after checking results.
No replay, holdout or model release.

```sh
umask 077
export PYTHONPATH=pulse:temporal VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m unittest temporal.test_signature temporal.test_signal_fit temporal.test_causal
mkdir .private
python temporal/prepare_fit.py > .private/log 2>&1
python temporal/signature.py --consent
```

Output arm order is baseline then blend. The three columns of
`actual`, `gains` and `losses` are oracle hits, accurate readings and
large errors. Rotations use the first two columns. `supported` counts
oracle hits on baseline large errors and `rescued` counts newly
supported ones.
