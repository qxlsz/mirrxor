# v0.6 stopped at grouped FIT

The [locked spectral trace](WAVEFORM.md) lost five readings within 5 BPM
at exactly the same 158 accepts. Large errors stayed at six. The independent
v0.5 audit returned **fail / stop**. No replay or holdout was opened.
[Aggregate counts and audit checks](waveform-counts.json) use the audit
field `hybrid` for the trace with v0.4 acceptance.

Each encode has 224 scheduled windows from the same 28 people. Columns
compare v0.4 → trace. Gain and loss count crossings of the 5 BPM threshold.

| Encode | Accepted | Within 5 | Over 10 | Gains / losses | Changed BPM |
|---|---:|---:|---:|---:|---:|
| Original | 101 | 95 → 95 | 1 → 0 | 2 / 2 | 22 |
| CRF 28 | 53 | 49 → 44 | 3 → 4 | 0 / 5 | 24 |
| CRF 43 | 4 | 1 → 1 | 2 → 2 | 0 / 0 | 4 |
| Pooled | 158 | 145 → 140 | 6 → 6 | 2 / 7 | 50 |

The original large miss moved within five. One CRF 28 large miss improved
to 6–10 BPM, two persisted and two previously accurate readings became
large misses. Both CRF 43 large misses persisted. Only counts are shown
for sparse groups. The encodes repeat content and FIT was used previously.

The auditor verified fold exclusions, fixed coverage and baseline reproduction.
Both models rejected all 1,000 negative controls and returned exact BPM
on all 300 positive controls. These tests use the v0.4 gate and provide no
standalone evidence that the filter detects pulse. Spectral supervision
also leaves phase and waveform morphology unvalidated. No release or
health use.
