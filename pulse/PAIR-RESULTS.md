# Pairwise peak reranking results

**Stop. No development improvement.** The [locked plan](PAIR-PLAN.md)
required an actual correction with the first v0.4 acceptance mask fixed.
None of the six replacement margins passed. Leave ranks 57–64 and
seeds 12000–12099 untouched. Preserve both previous candidates and the
existing release hold.

## How the test differs from the original ranker

The original fits regress a Gaussian target over 139 frequency bins.
The additional BloodTorch fit learns a preference between a peak near
the reference and a strong wrong peak in the **same window**. It receives
only a 32-column difference vector and fits a unit response without an
intercept. Each eligible rival contributes a pair. The native CPU program
in pair-fit/ accepts signed values and uses the same ridge penalty and
mixed-precision refinement as the [earlier fitter](EXPANDED.md).

Four traces supply seven features each. Use pooled POS, green minus red,
green minus blue and chrominance. Measure phase concentration, successive
phase agreement and amplitude consistency in five four-second blocks.
Measure local winner agreement and frequency spread in five overlapping
eight-second intervals. Compare power at the peak, half and twice the
frequency. Include the base score, relative score, pooled POS power and
half-window support. Phase uses the original sample offset for each
short block. Only inference-time color and base-model features enter the
preference function. No adjacent windows or labels enter inference.

## Grouped development

The four outer models used 825, 795, 818 and 936 training comparisons.
Each pair supplier and outer validation fold were excluded from the
base fit that generated that training pair. The final refit used 1,131
out-of-fold comparisons. Native coefficients passed NumPy comparison
and checkpoint reload checks. These are repeated comparisons across
correlated windows and encodes, not independent participants.

Three of six single-window misses had an eligible top-five alternative
within five of the label. The remaining three cannot be corrected under
this candidate set. Margins 0 and .05 produced seven large misses and
143 within-five estimates. Margins .1, .2, .3 and .5 each produced six
large misses and 145 within five. No margin corrected a large miss.
The tie rule chose .5, which changed zero readings. Original, CRF 28
and CRF 43 retained 101, 53 and 4 outputs from 224 attempts each. The
offline comparator had three large misses in all. See [development
metrics](pair-development.json) for paired counts and control results.

Freeze commit ff1c44e86704717d24f6ec8d0e0b4f35571a1e64 pins the source
and [checkpoint checksum](pair.sha256). The private preference checkpoint
SHA-256 is `86a88983cde62838117cda26f129c2dda1b2a8d1ba2c384544c7a8a676ae2f87`.

## Paired replay

The frozen scorer changed **zero of 169 accepted readings** and retained
455 abstentions across 26 previously seen participants. Nine of 20 large
misses had an eligible top-five peak near the reference. The learned
preference could not move any past the locked margin. Eleven lacked an
alternative within five. Some could still move into the 6–10 BPM range. A nearby peak
alone does not prove that the pulse is present.

All five original target errors persisted. The three original-video
errors newly introduced by single v0.4 also persisted. Of the three
original-video errors introduced by offline v0.4, two persisted and one
was already withheld by the fixed single-window mask.

Each cell gives accepted / within five / over ten out of 208 attempts.
The proposal abstained on 100 original, 151 CRF 28 and 204 CRF 43 attempts.

| Encode | Expanded v0.3 | Single v0.4 | Offline v0.4 | Pairwise |
|---|---|---|---|---|
| Original | 109/100/6 | 108/101/6 | 112/103/7 | 108/101/6 |
| CRF 28 | 61/46/13 | 57/45/11 | 52/48/3 | 57/45/11 |
| CRF 43 | 6/1/4 | 4/1/3 | 2/0/1 | 4/1/3 |

| Comparator | Both accepted | Corrected to within 5 | Withheld | Persistent >10 | New >10 |
|---|---:|---:|---:|---:|---:|
| Expanded v0.3 | 161 | 0 | 8 | 15 | 5 |
| Single v0.4 | 169 | 0 | 0 | 20 | 0 |
| Offline v0.4 | 149 | 0 | 4 | 7 | 13 |

No large miss became a 6–10 BPM reading. All differences from expanded
and offline arose from using the existing single-window model. The
[published counts](pair-replay.json) include matched errors, new misses
and abstentions by cohort and encode. No participant rows or error
magnitudes are published. All 54 source pairs passed packet-count checks,
paired labels agreed, and prior replay counts matched. A second nested
training run reproduced the development counts and checkpoint bytes.
Thirty local tests passed.

Across development and the three replay seed groups, each of the ten
negative kinds had zero pairwise accepts and each positive had 100/100
exact recoveries per group. Both v0.4 baselines matched this. Expanded
v0.3 accepted one smoothed-noise sample in the 11000 block. Generated
controls bypass face detection. These correlated replay observations
cannot establish generalization. No new participant testing was performed.

## Reproduction

Follow [the existing private setup](RESULTS-v04.md) through prepare_v04.py,
including approved data use and the pinned CPU compiler. All prior groups
are replay here. Use a local BloodTorch checkout containing the 0.5.0
commit pinned in pair-fit/build.sh. From pulse/ with the Python environment
active, Blood 0.0.26 on PATH, and BLOODTORCH pointing to that checkout,
run these commands. Use a fresh authorized copy. The fit writes a private
checkpoint. Never commit it or the recordings, rows or derived signals.

```sh
umask 077
sh pair-fit/build.sh "$BLOODTORCH"
python fit_pairs.py > .private/fit.json
python - <<'PY'
import json
from pathlib import Path
expected = json.loads(Path('pair-development.json').read_text())
expected.pop('controls')
assert json.loads(Path('.private/fit.json').read_text()) == expected
PY
shasum -a 256 -c freeze.sha256 expanded.sha256 v04.sha256 context.sha256 regional.sha256 pair.sha256
python evaluate_pairs.py development > .private/development.json
diff pair-development.json .private/development.json
python evaluate_pairs.py replay > .private/replay.json
diff pair-replay.json .private/replay.json
python -m unittest check test_expanded test_aggregates test_v04 test_context test_regional test_peak_results test_pairs test_pair_results
```

Remove regenerated participant files, private caches and logs after
verification. The [research restrictions](README.md) still apply.
