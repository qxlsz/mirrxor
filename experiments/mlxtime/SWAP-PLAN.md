# Zero-gap same-location swap discontinuity reset plan

Locked before any fresh final seed (`63000+`) is run. Follows `research-value-loop`.

## Decision record

- **Claim and gap:** At `8ae9da4` (`experiments/mlxtime/README.md`, `gaps-results.json`),
  all five tested arms—including the recommended default `77ecb4a+guard` (`78abd65`
  `RepeatGuard` hard reset on misses)—missed zero-gap same-location person swaps
  (`swap`: 16/16 failed, median 7.4 s stale output), and `77ecb4a+guard` also leaked
  2/20 on `same_place_gap` when empty-wall gaps fell between `0.24` s Haar checks.
  Without any face recognition, identity classifier, or stored visual template, can a
  strictly transient per-frame discontinuity reset layered on top of `77ecb4a` hard
  resets (never weakening any existing reset) sharply cut stale seconds on observable
  zero-gap same-location swaps without degrading coverage under global lighting shifts
  or head motion—and what exact stale-seconds-versus-coverage boundary remains for
  face-only lighting flashes and optically indistinguishable swaps?
- **Closest alternatives:**
  1. **Full reset on misses + exact-loop guard (`77ecb4a+guard` / `78abd65` `RepeatGuard`):**
     Current default. Hard-resets on any missed Haar detection, `> 0.35` face-width box
     jump (every `0.24` s), whole-frame `64x48` cut `> 26`, freeze, or exact loop; no
     per-frame ROI discontinuity check.
  2. **Raw per-frame ROI jump reset without miss bridging (`77ecb4a+raw_roi+guard`):**
     Directly isolates the `|colors[t] - colors[t-1]| > 6.0` check from `recovery.py`
     (`8ae9da4` Recommendation #3) on top of `77ecb4a` hard resets. Retains only the
     previous frame's 9 ROI RGB floats, with no background illumination compensation
     and no unsmoothed box-velocity check.
  3. **Published rPPG subject-switch / discontinuity handling:** Per-track identity
     isolation or tracking-confidence restart (PMC6025486, cited in `README.md`) and
     sliding-window buffer flushing on spatial/IoU loss or signal-quality drops
     (public literature survey; identity-based re-identification is out of scope here).
- **Value:** Isolates Recommendation #3 and the zero-gap `swap` failure left open at
  `8ae9da4` before touching `macpulse/` or `mac_app/`. Quantifies the exact trade-off
  between stale seconds on zero-gap swaps (different person, skin-only, position-only,
  scale-only, and optically indistinguishable swaps) and display coverage across steady,
  missed-detection, global/gradient/face-only lighting, and slow/brisk/jolt motion
  controls.
- **Decisive evidence:** Compare five arms on identical synthetic frames and a shared
  OpenCV Haar cascade across 23 scenarios (300 streams) on fresh locked seeds starting
  at `63000`, plus 640x480 push-latency timing.
- **Decision and bounds:** Isolated prototype in `experiments/mlxtime/discontinuity.py`
  only. Synthetic fixtures only; no cameras, no participant files, no face recognition,
  no stored templates or retained imagery (only 16 transient previous-frame scalar
  floats: 3x3 ROI RGB means, 3 non-face background RGB means, 4 unsmoothed box floats),
  no weakening of any existing `77ecb4a` or `FreshDecoder` reset, stand-in mean
  amplitude ranker (no v0.4 weights).

## Arms

| Arm | Mechanism |
|---|---|
| `77ecb4a` | Unmodified Mac freeze fix (hard reset on every miss) |
| `77ecb4a+guard` | Full reset on misses + `FreshDecoder` exact-loop guard (primary baseline) |
| `77ecb4a+raw_roi+guard` | Closest per-frame alternative: raw `\|colors[t] - colors[t-1]\| > 6.0` on top of `77ecb4a` + `FreshDecoder` |
| `77ecb4a+discontinuity` | `DiscontinuityReset` on top of `77ecb4a` (without `FreshDecoder`) |
| `77ecb4a+discontinuity+guard` | `DiscontinuityReset` + `FreshDecoder` (predeclared candidate) |

### Predeclared discontinuity rule (`DiscontinuityReset`)

Wraps an unmodified `77ecb4a` `PulseDecoder`. Every frame runs `decoder.push()` first;
any base invalidation (`gap`, `face`, `cut`, `motion`, `multiple_faces`,
`compression_or_low_resolution`, `frozen`) clears transient state and returns unchanged,
so no existing reset can ever be weakened. On valid frames, triggers
`decoder._invalidate("discontinuity")` (clearing `activity` and transient state, preserving
monotonic `reading_id`) if any of three transient consecutive-frame changes exceeds its
predeclared limit:

1. **Background-compensated ROI step (`REL_DELTA = 8.0` RGB levels):**
   `max(|colors[t] - colors[t-1] * clip(bg[t] / bg[t-1], 0.5, 2.0)|) > 8.0`, where `bg`
   is the mean RGB of pixels outside the current face box. Cancels multiplicative global
   illumination steps/blips while remaining sensitive to local face-only ROI jumps.
   Set >3x above stationary dev noise (`2.58`) and above brisk continuous head sway
   (`6.65` on dev seeds `700–703`).
2. **Normalized ROI chromatic/regional structure step (`CHROMA_DELTA = 0.045`):**
   `max(|colors[t]/mean(colors[t]) - colors[t-1]/mean(colors[t-1])|) > 0.045`. Invariant
   to uniform face brightness scaling; catches regional/structural shifts. Set >3x above
   stationary dev noise (`0.014`) and above brisk head sway (`0.033`).
3. **Unsmoothed Haar box step (`BOX_STEP = 0.16` face widths):**
   On Haar check frames when `decoder.box` updates, algebraically recover the unsmoothed
   detection `raw_box = old_box + (cur_box - old_box) / 0.12` (eliminating EMA lag) and
   trigger if `max(|raw_box[k] - raw_box[k-1]|) / raw_box[k-1].w > 0.16`. Set >3.5x above
   stationary Haar jitter (`0.044`), above brisk 0.35 Hz head sway (`0.141`), and under
   half of `77ecb4a`'s `0.35` motion threshold.

## Decisive test

Recommend adopting `DiscontinuityReset` into `macpulse/` / `mac_app/` (layered on top of
`77ecb4a` hard reset + `78abd65` `RepeatGuard`) **only if all five hold** on fresh locked
seeds (`63000+`):

1. **Observable zero-gap swap reduction:** Across observable zero-gap swaps (`swap_diff`,
   `swap_skin`, `swap_geom`, `swap_scale`), `77ecb4a+discontinuity+guard` cuts total
   stale seconds by at least **80%** vs `77ecb4a+guard`, achieves `0` failed streams on
   `swap_skin` and `swap_geom`, and cuts `same_place_gap` to `0/20` failures.
2. **Zero weakening of existing resets:** `0` failed streams on `loss`, `loop`,
   `partial`, `handoff`, and `same_place_twin_miss`; `missed` mean coverage does not
   exceed `77ecb4a+guard`; and `0.0` s wrong readings (`> 10` BPM off) across all
   controls.
3. **Global lighting and motion coverage preservation:** On `steady`, `quiet`, `hiccup`,
   `drop`, `light_gradient`, `light_blip_global`, `light_step_global`, `motion_slow`,
   `motion_brisk`, and `motion_jolt`, `77ecb4a+discontinuity+guard` loses at most
   `0.020` (2.0 percentage points) mean coverage vs `77ecb4a+guard` on every scenario,
   and strictly outperforms `77ecb4a+raw_roi+guard` on `light_blip_global` and
   `motion_brisk`.
4. **Face-only lighting coverage gate:** On `screen_flash` (1-frame +10% face-only
   display flash), mean coverage loss vs `77ecb4a+guard` must be at most `0.050` (5.0
   percentage points). If Rule 4 fails while Rules 1–3 pass, **hold** shipping until
   consented real-camera recordings measure real face-only display-flash / auto-exposure
   false-reset frequency.
5. **Indistinguishable-swap honesty gate:** Report `swap_indistinguishable` explicitly.
   Because optically identical faces differing only in cardiac phase change by `<= 1.1`
   green levels at onset (inside normal frame-to-frame noise), any failures on
   `swap_indistinguishable` are recorded as an unresolvable non-identifying limit—never
   claim zero-gap swaps are universally solved.

## Fresh seeds

Final seeds start at `63000` (disjoint from Trial 10 dev `0–503`, Pulse protocol
`9000–12099`, Trial 10 final and `78abd65` `41000–41029`, tracking-gap dev `600–607`,
tracking-gap final `52000–52023`, and this trial's dev checks `700–703`). Run each seed
once with no replacements:

- **Controls (12 scenarios, 132 streams):** `steady` (8), `missed` (16), `quiet` (8),
  `hiccup` (8), `drop` (8), `light_gradient` (12), `light_blip_global` (12),
  `light_step_global` (12), `screen_flash` (12), `motion_slow` (12), `motion_brisk` (12),
  `motion_jolt` (12).
- **Zero-gap same-location swaps (5 scenarios, 100 streams):** `swap_diff` (24),
  `swap_skin` (20), `swap_geom` (20), `swap_scale` (16), `swap_indistinguishable` (20).
- **Gapped switch & safety checks (6 scenarios, 68 streams):** `same_place_gap` (20),
  `same_place_twin_miss` (12), `loss` (8), `loop` (8), `partial` (8), `handoff` (12).
