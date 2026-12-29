# Pulse v0.3 expanded experiment

Compare the frozen 0cf6c2f model to a local candidate. Keep the original
[protocol](PROTOCOL.md), [attribution, consent limits and label caveats](README.md)
and all prior artifacts. Only the following groups enter this experiment.
Ranks refer to lexical order at the pinned MCD revision. Each participant
stays in one group across all eight windows and all three codecs.

* Development uses the original 20 training participants plus ranks 33–40.
  Use grouped four-fold diagnostics (rank modulo four), then refit on all
  development data including CRF 28 and 43 augmentation.
* Fresh evaluation uses ranks 41–48. Ranks 23–32 are replay only.
  No substitutions. Exclude unusable pairs with counts. Retain structural
  abstentions in denominators.
* Use synthetic seeds below 9000 for development. Replay the original
  controls (9000–9099) and test new seeds 10000–10099. Target fewer than
  five shared-noise accepts per 100. Report other negatives and positives.

Freeze candidate source and checkpoint checksum before scoring either
evaluation group. Compare accepted counts, coverage, accepted MAE, errors
over 10 BPM and estimates within 5 BPM inclusive per **all** scheduled
windows. Seek higher compressed yield without losing original coverage.
Keep codecs separate. Repeated windows and encodes are correlated.
No clinical, deployment or release claims.

To prepare in a fresh private directory, follow the environment and use
restrictions in the card and run `python expand.py` from pulse/ in place of
prepare and cache. Downloads only the pinned inventory and selected pairs.
Processing is local. Never commit recordings, derived signals or weights.
