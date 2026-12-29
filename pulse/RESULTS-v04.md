# Pulse v0.4 evaluation

**Keep release on hold.** Four of the five target failures became
abstentions with offline corroboration. The original-video failure remained
and two other large errors appeared on originals. All five v0.3 failures
also had pooled POS errors above 10 BPM. Four had regional consensus below
.065 and two had POS mass below .16. All references were within the output
range. Weak regional evidence and a misleading shared peak are consistent
with these failures. This analysis cannot identify a physical cause.

The first [single-window freeze](V04.md) db17e90 left all five in place
and added two. Replay informed the decision to investigate context.
The [offline freeze](CONTEXT.md) 01f5f0c uses another window in the same
recording to corroborate a peak. Both used the same BloodTorch ranker.
Settings were selected on FIT only. Independent pairs were prepared after
the first freeze and first scored after the offline freeze. The original
freeze was additionally evaluated in full during audit. Neither model was
changed in response to independent results. Both met development retention
targets. This is a comparison of two fixed candidates on the same people.

## Results

Columns show expanded v0.3 / single-window v0.4 / offline v0.4. Counts
use all attempts per encode. Abstentions include every structural failure.
The last column gives offline versus v0.3 intersection size and prior →
offline matched MAE in BPM. A dash withholds an unsupported comparison.

| Group | Encode | Attempts | Accepted | Abstained | Within 5 | Over 10 | Matched, MAE |
|---|---|---:|---|---|---|---|---|
| Independent 49–56 | Original | 64 | 39/35/38 | 25/29/26 | 34/33/34 | 3/1/2 | 37, 2.27 → 1.30 |
| | CRF 28 | 64 | 12/9/10 | 52/55/54 | 8/9/9 | 3/0/1 | 7, — |
| | CRF 43 | 64 | 1/0/0 | 63/64/64 | 0/0/0 | 1/0/0 | 0, — |
| Replay 41–48 | Original | 64 | 28/29/30 | 36/35/34 | 26/26/27 | 1/3/3 | 27, 1.07 → 3.19 |
| | CRF 28 | 64 | 20/19/15 | 44/45/49 | 16/15/14 | 3/3/0 | 15, 1.07 → 0.87 |
| | CRF 43 | 64 | 2/1/1 | 62/63/63 | 0/0/0 | 1/1/0 | 1, — |
| Replay 23–32 | Original | 80 | 42/44/44 | 38/36/36 | 40/42/42 | 2/2/2 | 41, 1.78 → 1.80 |
| | CRF 28 | 80 | 29/29/27 | 51/51/53 | 22/21/25 | 7/8/2 | 24, 2.25 → 2.29 |
| | CRF 43 | 80 | 3/3/1 | 77/77/79 | 1/1/0 | 2/2/1 | 0, — |

On independent originals offline coverage was 59.4% versus 60.9% for
v0.3. On CRF 28 it fell to 15.6% from 18.8%. All seven shared CRF 28
readings were within five for both models. Two of the three offline
large errors came on prior abstentions, one per usable encode. Complete
CRF 43 rejection supplies no evidence of accurate recovery. The
[filtered counts and comparisons](v04-results.json) include both variants,
new accepts, dropped readings and matched errors. MAE requires five
contributing participants in that subset. Counts stay at group level.

Both v0.4 variants rejected all flat, white, smooth, shared and
30/50/60% mixed noise, and 36/39/186 BPM inputs. Expanded v0.3 accepted one of 100 independent smoothed-noise
inputs and rejected all other negatives. All recovered 60/90/120
BPM exactly. Each kind used 100 seeds per group. Seeds 9000–9099 and
10000–10099 are replay, 11000–11099 independent. The first replay seed
block was added during audit. Controls bypass face detection. Repeated
artifacts can corroborate one another. Offline inference needs up to
160 seconds of context and can miss genuine changes in rate.

The isolated audit at 1a8a18f passed 48 tests. Each model supplied 624
paired attempts and 3,900 controls. Split separation, matching labels,
encode completeness and noise checks passed. **Secondary** default audit
gates failed for both versions across the combined groups on large misses,
coverage and all-window yield. The integrity warning concerned a one-person
prior MAE, suppressed here. All 54 video/contact pairs passed packet checks,
zero exclusions. Rank assignment relies on the pinned inventory. Counts
cannot establish alignment or independence of adjacent windows and
re-encodes. Eight independent participants from one post-exercise dataset
cannot establish generalization. Keep all [card restrictions](README.md).

## Reproduce in a new authorized private checkout

Use the pinned environment and fitter in [EXPANDED.md](EXPANDED.md).
Fetch the audit and packaging commits into the local Git object store
before running. From pulse/ with the virtual environment active and
FIT_BINARY pointing to the BloodTorch CPU executable, run

```sh
umask 077
python expand.py
python verify_pairs.py
python train.py
python fit_expanded.py "$FIT_BINARY"
python fit_v04.py --validate
python fit_v04.py "$FIT_BINARY"
python select_context.py
cp context_v04.py .private/v04/
shasum -a 256 -c freeze.sha256 expanded.sha256 v04.sha256 context.sha256
python -m unittest check test_expanded test_aggregates test_v04 test_context
python prepare_v04.py
python evaluate_context.py > .private/report.json
python compare_v04.py > .private/first.json
shasum -a 256 .private/report.json .private/first.json
python export_audit.py
mkdir .private/audit-run
git -C .. archive 1a8a18f audit pulse | tar -x -C .private/audit-run
(cd .private/audit-run && python -m unittest discover -s audit)
PYTHONPATH=.private/audit-run/audit python run_audit.py
python publish_v04.py > .private/filtered.json
diff v04-results.json .private/filtered.json
```

Use [first-record.json](first-record.json) for compare_v04.py and
[report-record.json](report-record.json) for evaluate_context.py. These
digests refer to exact private evaluation JSON bytes. Local offline
build and separate verification with the [41972e0 packaging instructions](https://github.com/qxlsz/mirrxor/blob/41972e09eb2d301ce0dfdffa9934bd6166d5632a/docs/pulse-v04-packaging.md)
passed for both real reports. SHA256SUMS digests in the same order were
`e623b903a567364c3afe71bceb5005e7288ef5d33fd99f605a3c9111b06bd4f4`
and `7d33a2af6fb5bc2650804ee9060bf9d7b0855e9c39a1f3ebc440d550f043acee`.
Run the staged entry point with an authorized local file and --consent.
The CLI uses timestamps, the benchmark fixed-rate indexing. Keep private
files out of Git and remove recordings, caches, row exports and logs after
verification. No Hub upload or weight distribution.
