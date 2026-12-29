# Pulse v0.4 private offline staging

**Publication on hold.** Use this tool only with trusted, reviewed source and an existing evaluation record. It runs code from the staged directory. It performs no download, training, evaluation on recordings, upload or dependency installation. It leaves the training tree intact. Keep all generated artifacts outside Git.

## Select the evaluated version

The ranker alone cannot identify the scorer. Both freezes use the same 35 float32 weights. For the amended evaluation at `01f5f0c`, supply a **separately retained** JSON record with the following keys. Replace the placeholder with the SHA-256 of the exact aggregate JSON bytes produced by `evaluate_context.py`, confirmed by the evaluator for this freeze.

```json
{
  "candidate_sha256": "bb462c2e874836ea2586222c3cbe80c4e6b9f4c6714c86438db1c4b128d1531a",
  "freeze_sha256": "6c5195137508f09addab3763e69819ac798249f35797470951d7deec3b9ff158",
  "context_sha256": "577b77eddb244dcbff44a3b89326d729a5c9060e49f93c548ee5f797bac77e38",
  "metrics_sha256": "<reviewed 64 lowercase hex digits>"
}
```

The first freeze at `db17e90` uses `compare_v04.py` and omits `context_sha256`. Its diagnostic replay motivated the amendment. Do not claim an independent evaluation for it without a matching full run. The builder rejects mismatched report shapes, missing splits, exclusions and stale digests. The evaluator's JSON does not authenticate its origin. The external record is a trust input. Recomputing it from an unverified folder would defeat that check. If it is missing, resolve provenance with the evaluator before staging. Never substitute the synthetic test metrics for an evaluation.

## Run locally

Use Python 3.9+ in an isolated environment with the exact `pulse/requirements.txt` packages already installed. Supply physical paths without symlinks. Set `SOURCE` to the frozen pulse/ directory containing the existing private v04 fit. Set `METRICS` and `RECORD` to the vetted files. Set `STAGE` to a **new** private directory outside the source tree with an existing parent. From the directory containing the builder run

```sh
umask 077
CANDIDATE=bb462c2e874836ea2586222c3cbe80c4e6b9f4c6714c86438db1c4b128d1531a
python -B package_v04.py build "$STAGE" --source "$SOURCE" \
  --record "$RECORD" --metrics "$METRICS" --candidate-sha256 "$CANDIDATE"
```

Retain the printed SHA-256 of SHA256SUMS independently as `MANIFEST`. To verify a copy, use that trusted value and the same approved checker files.

```sh
python -B package_v04.py verify "$STAGE" --candidate-sha256 "$CANDIDATE" \
  --manifest-sha256 "$MANIFEST"
```

The builder checks the source manifests and fit copies, stages only runtime files, checkpoint, filtered aggregates, control expectations, digests and manifest, and removes a failed new build. For context it updates only the staged config entry point to `context_v04.py`. That scorer processes blocks of up to eight windows and requires another window for support. Running `v04.py` directly gives the earlier behavior. The historical `controls.py` CLI stays out of the package.

Verification checks exact inventory and hashes before execution, checks installed dependency versions, reloads from a clean temporary working directory with isolated Python, exercises CLI consent and rejection of synthetic stripes, and recomputes 13 RGB controls across each of two 100-seed groups. The child clears inherited credentials and paths, disables bytecode, sets Hub offline mode and denies Python socket and subprocess audit events. This is an offline regression test. Native code requires OS network isolation for a hard network boundary.

## Tests and publication decisions

```sh
python -B -m unittest -v test_package_v04
PULSE_V04_SOURCE="$SOURCE" PULSE_V04_SHA256="$CANDIDATE" \
  python -B -m unittest -v test_package_v04
```

The first command skips the two integration cases without the environment variables. The second exercises both frozen scorers with synthetic metrics, noise, tones and video. No participant inputs are needed.

The filtered report emits only v0.4 scheduled counts and, when eligible, acceptance, coverage and rounded MAE. It requires at least five people with readings and at least 33 abstentions, which require at least five people at eight attempts each. Smaller cells retain only scheduled count and a suppression marker. No per-reason, matched, transition or rare error breakdown survives. These are conservative local reporting choices. Review linkage across reports and explain severe errors qualitatively before publication. Synthetic controls are separate. No anonymity guarantee follows.

Resolve [license, consent and privacy items](pulse-release-checklist.md) for this specific version. The [dataset card](https://huggingface.co/datasets/kyegorov/mcd_rppg/blob/bf59b3cd1414c2a510d83c3125f16bb87d469ebb/README.md) lists CC BY 4.0. The [study paper §2.1](https://arxiv.org/pdf/2508.17924#page=2) describes study and data-processing consent. Public redistribution of fitted parameters still needs a documented privacy basis, withdrawal and takedown process, owner authorization and explicit code and weight terms. Keep dependencies and detector files external. Prepare a v0.4-specific card and notices before any release. The v0.3 draft is inapplicable.
