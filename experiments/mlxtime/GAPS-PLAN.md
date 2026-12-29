# Tracking-gap recovery trial plan

Locked before any fresh final seed (`52000+`) is run. Follows `research-value-loop`.

## Decision record

- **Claim and gap:** In `77ecb4a` (`qxlsz/pulse-mac`) and `78abd65` (`qxlsz/sprint-mac-loop`,
  `mac_app/LOOP.md`), any single missed Haar detection clears the 20-second window. On the
  synthetic 2% detector-miss scenario (`missed`), correct display time drops from 93.1%
  (`39e2d83`) to 22.1% (`77ecb4a`, `78abd65`). Meanwhile, 0-gap same-position switches
  (`swap`) failed 8/8 (median 6.9 s stale output) in `77ecb4a` and `78abd65`. Can a
  fail-closed continuity rule without identity recognition or retained imagery recover
  from brief missed detections (<= 0.55 s) without producing stale pulse readings after
  face loss or same-location person switches?
- **Closest rival:**
  1. **Hard reset + exact-loop guard (`77ecb4a` / `78abd65` `RepeatGuard`):** Resets the
     20-second window on every missed detection; 0 stale outputs after any loss or
     gap-accompanied switch, at the cost of 22.1% display availability at 2% misses.
  2. **Unguarded 0.55 s interpolation (`39e2d83` + `FreshDecoder`):** Retains the buffer
     across <= 0.55 s misses with only a coarse `0.35` face-width box check on re-acquisition
     and no ROI presence check during the miss.
  3. **Published rPPG tracking-loss handling:** Compressive tracking with per-track
     confidence restart (PMC6025486, already cited in `README.md`) and KLT/Kalman
     tracker-detector cascades (search-level only; full primary papers beyond PMC6025486
     not read here).
- **Value:** Resolves Recommendation #2 of `experiments/mlxtime/README.md` before changing
  the shipping Mac decoder. Distinguishes three mechanisms on fresh synthetic streams:
  (a) whether fail-closed ROI + box continuity recovers 2% miss availability without
  breaking freeze/loop/loss/empty-gap safety, (b) where hard reset strictly dominates any
  non-identity continuity rule, and (c) whether any switch failure blocks recommending
  recovery under the no-stale-switch gate.
- **Decisive evidence:** Compare five arms on identical synthetic frames and a shared
  OpenCV Haar cascade across 18 scenarios on fresh locked seeds starting at `52000`.
- **Decision and bounds:** Isolated prototype in `experiments/mlxtime/recovery.py` only.
  Synthetic frames only, no cameras, no participant data, no identity recognition, no
  retained imagery (only 4 box floats, 3x3 scalar ROI RGB means, timestamps), no v0.4
  weights (stand-in mean amplitude ranker).

## Arms

| Arm | Mechanism |
|---|---|
| `77ecb4a` | Unmodified Mac freeze fix (hard reset on single miss) |
| `77ecb4a+guard` | Hard reset + `FreshDecoder` exact-loop guard (matches `78abd65` `LOOP.md` controls) |
| `39e2d83+guard` | Unguarded 0.55 s gap tolerance + `FreshDecoder` (naive alternative) |
| `77ecb4a+recovery` | `BoundedRecovery` fail-closed continuity rule around `77ecb4a` |
| `77ecb4a+recovery+guard` | `BoundedRecovery` + `FreshDecoder` (candidate) |

Continuity thresholds locked from physical / decoder invariants before final seeds (not
tuned on switch outcomes): `MAX_GAP = 0.55` s, `MAX_MISSING = 0.15` (matching
`signal.resample`), `BOX_JUMP = 0.12` of face width (vs `0.35` motion flag; dev stationary
Haar jitter max `0.022`), `ROI_DELTA = 6.0` RGB levels (checked on every frame and during
misses; dev stationary 0.55 s drift max `2.91`, empty-wall jump min `67.4`).

## Decisive test

Recommend adopting bounded recovery into the Mac decoder **only if all five hold** on
fresh locked seeds (`52000+`):

1. **Availability gain:** In `missed` (24 streams), `77ecb4a+recovery+guard` reaches at
   least `0.80` mean correct display share, exceeds `77ecb4a+guard` by at least `+0.40`,
   and emits `0.0` s of wrong (>10 BPM off) readings.
2. **Loss and freeze safety:** `0` failed streams (wrong or stale output > 0.55 s past
   onset) in `loss` (0/12), `loss_long` (0/12, with no premature recovery overlapping the
   loss), `miss_then_still` (0/8), `loop` (0/12), and `partial` (0/8).
3. **Zero stale outputs on switches (hard gate):** `0` failed streams in every switch
   scenario: `handoff` (0/20), `same_place_gap` (0/20), `same_place_diff_miss` (0/20),
   `same_place_twin_miss` (0/16), `same_place_occluded` (0/12), and `swap` (0/16).
4. **No regression vs hard reset on gapped switches:** Bounded recovery introduces `0`
   switch failures on any scenario where `77ecb4a+guard` achieves `0` failures.
5. **Control safety:** `0.0` s wrong readings and no meaningful degradation in `steady`,
   `hiccup`, `quiet`, or `drop`.

If Rule 3 or Rule 4 fails, **do not recommend shipping bounded recovery**; keep hard reset
as the default, record the exact failure boundary, and state the real-data / policy
dependency for the next decision.

## Fresh seeds

Final seeds start at `52000` (disjoint from Trial 10 dev `0-503`, Pulse protocol
`9000-12099`, Trial 10 final and `78abd65` `41000-41029`, and this trial's dev checks
`600-607`). Run each seed once with no replacements:

- Controls: `missed` (24), `missed_5pct` (16), `steady` (8), `hiccup` (8), `quiet` (8),
  `drop` (8).
- Loss / freeze: `loss` (12), `loss_long` (12), `loss_short_return` (12),
  `miss_then_still` (8), `loop` (12), `partial` (8).
- Switches: `handoff` (20), `same_place_gap` (20), `same_place_diff_miss` (20),
  `same_place_twin_miss` (16), `same_place_occluded` (12), `swap` (16).
