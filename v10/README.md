# v0.10 bounded frequency correction

**Close this recipe on development FIT.** All 158 learned estimates
equaled the original v0.4 picks after integer rounding. The trained
regressor therefore never rescued a near miss. Neither method lost a
within-five reading or introduced an error over ten BPM. The unchanged
acceptance mask covers 158 of 672 scheduled attempts (23.5%).

## Matched outcomes

Each cell gives accepted / within five BPM / over ten BPM. All attempts
remain in the denominator, including structural failures. The
interpolation column is a diagnostic from the same run.

| Encode | Scheduled | Frozen single v0.4 | Parabolic POS | BloodTorch v0.10 |
|---|---:|---:|---:|---:|
| AVI | 224 | 101 / 95 / 1 | 101 / 95 / 1 | 101 / 95 / 1 |
| CRF28 | 224 | 53 / 49 / 3 | 53 / 49 / 3 | 53 / 49 / 3 |
| CRF43 | 224 | 4 / 1 / 2 | 4 / 1 / 2 | 4 / 1 / 2 |
| Pooled | 672 | 158 / 145 / 6 | 158 / 145 / 6 | 158 / 145 / 6 |

Across the same 1,300 locked controls, each method accepted zero of
1,000 negatives and recovered all 300 positives exactly. No supplemental
suite or alternate candidate was run.

Exploratory paired counts clarify the tie. Only four accepted baseline
errors were six or seven BPM, the only misses reachable with this cap.
Interpolation changed 28 readings. Absolute error fell on nine, rose on
18 and tied on one. No change crossed either threshold. All five network
fits reduced training loss and passed checkpoint reload checks. The
integer output rule left no observable learned intervention on FIT.
Whether the continuous predictions contained useful information was
not tested. Repeated use of FIT and correlated observations limit this
finding to this recipe on these development inputs.

## Record

The [manifest](MANIFEST.md) was pushed at 1857e41 before training.
The [trial](trial.json) identifies clean adapter 349484e. The witnessed
run under judge 96296fe failed only `overall_yield_gain`. The ledger
verified with eight entries and v0.4 unchanged. The ledger entry hash is
`07a43b15551ef5375a662adaf671ce1ab42619180dbfa8607ef91d26ef6227ee`.
The public evidence SHA-256 is
`3f99b6cd48a306b00b30989e433520b259f9797d54b9b1f8d55799359be82ceb`.

## Execution notes

Use the [MCD attribution and restrictions](../pulse/README.md#provenance-and-reproduction).
Local processing used revision bf59b3cd1414c2a510d83c3125f16bb87d469ebb,
the 28 v07 FIT ranks only, verified revision and digest for each source
file, packet and reference length checks, v07 extraction and FFmpeg 9.1.
No replay or holdout was opened. Weights, local rows and participant
data are excluded from this branch.

The original invocation used Python 3.9.6 with pulse/requirements.txt
and the v07 CPU binary with SHA-256
`f2c5e20b3e5fd2829650bfb44dcf44cc875dbe00407517429482c00a078f1d0c`.
The following records the original commands with the trial JSON staged
in the detached judge checkout. This trial ID has already been used.

```sh
umask 077
export PYTHONPATH=pulse:v07:v08:v10 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python v10/test_adapter.py
judge=.private/judge/ratchet
python "$judge/ratchet.py" verify
python "$judge/ratchet.py" run "$judge/trials/v0.10.json" --work .private/trial --source . -- python v10/adapter.py --consent
python "$judge/ratchet.py" verify
python v10/report.py
```

Independent audit on qxlsz/v10-audit at 657ffef confirmed the matched
counts and preserved the evidence, trial JSON and ledger. After clearance
the isolated trial directory was removed and its absence verified.
