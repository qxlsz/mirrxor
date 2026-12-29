# v0.5 hybrid stopped at development

Neither [locked rule](HYBRID.md) improved single-window v0.4. The
primary traded one corrected original-video miss for one newly wrong
reading. The nested alternative only introduced a miss. No replay or
holdout was scored. Preserve ranks 57–64 and seeds 12000–12099. No
release or health use.

## Matched development

Each cell shows **accepted / within 5 / over 10** in BPM and within-five
yield per 224 scheduled attempts per encode. The 28 FIT participants
each contributed eight windows per encode. Encodes repeat content and
the 672 attempts are correlated. Structural abstentions were 53, 53 and
48 respectively. Both hybrids retained every single-window acceptance
and abstention. Standalone temporal shows its native mask.

| Encode | Single v0.4 | Temporal | Primary hybrid | Nested hybrid |
|---|---|---|---|---|
| Original | 101 / 95 / 1 · 42.41% | 107 / 101 / 2 · 45.09% | 101 / 95 / 1 · 42.41% | 101 / 94 / 2 · 41.96% |
| CRF 28 | 53 / 49 / 3 · 21.88% | 49 / 43 / 5 · 19.20% | 53 / 49 / 3 · 21.88% | 53 / 49 / 3 · 21.88% |
| CRF 43 | 4 / 1 / 2 · 0.45% | 15 / 3 / 10 · 1.34% | 4 / 1 / 2 · 0.45% | 4 / 1 / 2 · 0.45% |
| Pooled | 158 / 145 / 6 · 21.58% | 171 / 147 / 17 · 21.88% | 158 / 145 / 6 · 21.58% | 158 / 144 / 7 · 21.43% |

On the 105 attempts accepted by both standalone methods each got 101
within five and two over ten. Of 16 new temporal large misses relative
to single, 15 arose on single abstentions. The fixed mask prevented
those 15, but could not prevent the regression on an accurate original.
Temporal abstained on four of six single large misses, so substitution
could correct at most two. All five compressed misses persisted in both
hybrids. Four CRF 43 outputs provide very little evidence.

The primary changed 20 accepted readings, correcting one >10 to ≤5,
leaving five >10 and adding one >10 from ≤5. Nested selection chose
unconditional fallback in three outer folds and the original 25% floor
in one. It changed seven readings, left six >10 and added one >10 from
≤5. Its full refit selected unconditional fallback. Sparse discordant
outcomes gave unstable selection. The second experiment reused FIT
after observing the first failure. Its inner fits exclude the validation
participants, but the experiment choice itself is exploratory.

## Controls and verification

Each model recovered all 300 positives exactly. Single and both hybrids
accepted zero of 1,000 negatives. The nested full refit simply returned
single on controls. Temporal accepted 78 negatives. Counts per 100 were
flat 0, white 8, smooth 11, shared 10, mix30 11, mix50 13, mix60 12,
36 BPM 5, 39 BPM 1 and 186 BPM 7.

[Primary](hybrid-primary.json) and [nested](hybrid-nested.json) include
paired counts, coverage, yield, control results and SHA-256 provenance.
The training commits were ff72436 and bcde146 respectively. The audit
lock came from qxlsz/hybrid-audit-v05 at 51a8fec. The independent
[paired audit](https://github.com/qxlsz/mirrxor/blob/2cbe6b9/temporal_audit/hybrid-report.json)
confirmed both failures, fixed coverage, declared fold exclusions and
control results. Both worktrees deleted the private audit records.
The local CPU BloodTorch
executable from the temporal worktree passed check_cpu.py against
explicit gradients. Each temporal fit started from the verified synthetic
temporal-vast checkpoint and passed reload parity. The full NumPy v0.4
refit reproduced the frozen safetensors digest. FIT regeneration used
the pinned MCD revision, FFmpeg 9.1 and the pulse dependency versions.
See [attribution and privacy restrictions](../pulse/README.md).
