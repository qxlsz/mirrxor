# Pure-JS Multi-ROI v2.1 Parity Validation Report (`multi_roi_v2.mjs`)

> **Verdict:** **GO — All four preregistered parity & performance gates (`P1`–`P4`) PASS unconditionally.**
> **Branch:** `qxlsz/sprint-multi-roi-v2-js` · **Base Commit:** `5f53f5c` (`origin/qxlsz/sprint-multi-roi-v2`) · **Preregistration Lock:** `2b80fe3` (`JS_PARITY_PLAN.md`)
> **Headline Result:** Browser-pure ES2022 module [`experiments/multi_roi_weight/multi_roi_v2.mjs`](multi_roi_v2.mjs) (`25,852` bytes / `25.25 KiB`, **0** imports, **0** `node:*` references, **0** npm dependencies) achieves **100.0% exact decision, BPM-bucket, and veto-reason parity (`0 / 323` mismatches)** against Python `estimators_v2.py` (`5f53f5c`) across **323 deterministic vectors** (274 scenario vectors spanning all 56 Claude audit rows, `half_lit`, `S01..S09`, and optional `bg_rgb`/`jaw_trace` hooks + 49 adversarial/boundary edge cases covering **19 distinct veto reason codes**). Overall maximum numerical difference across every scalar output and tile weight is **`7.37e-11`** (`bpm` max diff **`2.84e-14`**, `weights` max diff **`2.06e-14`**), more than **13,500× tighter** than the locked `<= 1e-6` gate. Single-threaded Node median latency is **`0.707 ms`** per 20 s 7-tile window (**5.7× faster** than the `< 4.0 ms` gate and **~21× faster** than Python).

---

## 1. Preregistered Gate Scorecard (`P1`–`P4`)

| Gate ID | Locked Criterion (`JS_PARITY_PLAN.md`, `2b80fe3`) | Measured Result | Verdict |
|---|---|---|---|
| **P1 — Decision Parity** | 100.0% identical accept/reject, BPM buckets, reason codes & integer/boolean veto diagnostics across `>= 250` scenario vectors + `>= 25` adversarial cases | **323 / 323 (100.0%)** (`274` scenario + `49` adversarial; `149` accepted, `174` refused across `19` unique reason codes; `0` decision, `0` bucket, `0` exact-field mismatches) | **PASS** |
| **P2 — Numerical Parity** | Max abs diff `<= 1e-6` on `bpm`, `candidateBpm`, `snrDb`, `halfAgree`, `weights[]`, `looSnrDb`, `peakRivalRatio`, `localAnnulusRatio`, `autocorrLong`, `bvpChrPurity`, `bvpLumPolarity`, `halfAmpRatio` | Overall max abs diff **`7.37e-11`** (`bpm` **`2.84e-14`**, `weights` **`2.06e-14`**, `0` numeric mismatches) | **PASS** |
| **P3 — Speed, Purity & Footprint** | `< 26 KB` (`< 26,000` B), `0` `node:*` or external imports, `< 4.0 ms` median latency per 20 s 7-tile window (single-threaded Node), peak RSS `< 150 MB` | **`25,852` B (`25.25 KiB`)**, `0` imports, `0` `node:*`, `0` `require()`, median **`0.707 ms`** (`p95 1.487 ms`, `p99 2.207 ms`, `max 4.321 ms`), peak RSS **`139.2 MiB`** (`145.97 MB`) on parity verifier & **`69.0 MiB`** on Node unit suite | **PASS** |
| **P4 — Immutability & Existing Python Suites** | Zero edits to any `5f53f5c` / `be95f65` file; `test_multi_roi_weight.py` (`9/9`) and `test_multi_roi_v2.py` (`12/12`) pass untouched | `git diff 5f53f5c` on all 15 pre-existing files is **empty**; `test_multi_roi_weight.py` **9 / 9 PASS**; `test_multi_roi_v2.py` **12 / 12 PASS** (via `qex`) | **PASS** |

---

## 2. Serial Verification Suite Summary (`/usr/bin/time -l`, Single-Threaded, File-Based `$TMPDIR` JSONL)

All suites ran strictly sequentially (one single-threaded process at a time, `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`, external caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`, `$TMPDIR` deleted completely on exit). Cross-language verification exchanged a strict RFC 8259 JSONL file (`49.94 MB`, `allow_nan=False` with `"__NaN__"`, `"__Inf__"`, `"__-Inf__"` sentinels for adversarial vectors) via `$TMPDIR` with zero interactive stdio pipes.

| Suite | Command | Result | Wall Time | CPU User | Peak RSS |
|---|---|---|---:|---:|---:|
| 1. Existing v1 unit tests | `python3 -m unittest experiments.multi_roi_weight.test_multi_roi_weight -v` | **9 / 9 PASS** | `2.45 s` | `1.26 s` | `24.5 MiB` (`25.69 MB`) |
| 2. Parity batch export (Python) | `python3 experiments/multi_roi_weight/export_v2_parity_batch.py --out "$TMPDIR/v2_parity_batch.jsonl"` | **323 vectors** (`49.94 MB` JSONL) | `12.79 s` | `8.49 s` | `36.7 MiB` (`38.47 MB`) |
| 3. Cross-language parity & latency (Node) | `node experiments/multi_roi_weight/verify_v2_js_parity.mjs --batch "$TMPDIR/v2_parity_batch.jsonl"` | **P1/P2/P3 PASS** (`0 / 323` fails) | `1.02 s` | `0.71 s` | `139.2 MiB` (`145.97 MB`) |
| 4. JS unit & adversarial tests (Node) | `node --test --test-concurrency=1 experiments/multi_roi_weight/multi_roi_v2.test.mjs` | **5 / 5 PASS** | `0.56 s` | `0.21 s` | `69.0 MiB` (`72.38 MB`) |
| 5. Existing v2.1 prospective & ablation suite (`qex`) | `~/.local/bin/qex run --cpu 1 --mem 1G -- /usr/bin/time -l python3 -m unittest experiments.multi_roi_weight.test_multi_roi_v2 -v` | **12 / 12 PASS** | `782.36 s` | `586.07 s` | `132.6 MiB` (`139.00 MB`) |

---

## 3. Numerical Parity Breakdown (`P2`, Locked Tolerance `<= 1e-6`)

Measured across all **323 deterministic vectors** (`274` scenario + `49` adversarial/boundary):

| Output Field | Max Absolute Difference (`|JS - Python|`) | Margin vs `1e-6` Gate |
|---|---:|---:|
| `bpm` (accepted windows) | **`2.84e-14`** | `3.5 × 10^7×` tighter |
| `candidateBpm` | **`8.53e-14`** | `1.2 × 10^7×` tighter |
| `weights[0..K-1]` | **`2.06e-14`** | `4.8 × 10^7×` tighter |
| `snrDb` | **`2.55e-13`** | `3.9 × 10^6×` tighter |
| `halfAgree` | **`1.59e-14`** | `6.3 × 10^7×` tighter |
| `looSnrDb` | **`3.68e-13`** | `2.7 × 10^6×` tighter |
| `peakRivalRatio` | **`1.46e-11`** | `6.8 × 10^4×` tighter |
| `localAnnulusRatio` | **`7.37e-11`** | `1.4 × 10^4×` tighter |
| `autocorrLong` | **`3.22e-15`** | `3.1 × 10^8×` tighter |
| `bvpChrPurity` | **`3.22e-15`** | `3.1 × 10^8×` tighter |
| `bvpLumPolarity` | **`7.66e-15`** | `1.3 × 10^8×` tighter |
| `halfAmpRatio` | **`3.93e-14`** | `2.5 × 10^7×` tighter |
| `reason`, `supportTiles`, `votesFor`, `votesAgainst`, `votesAbstain`, `bgVetoTriggered`, `jawVetoTriggered` | **Exact (`0` mismatches)** | 100.0% |

---

## 4. Scenario & Veto-Reason Coverage (`P1`, 323 Deterministic Vectors)

- **Scenario vectors (`274`):**
  - All **56** Claude audit attack rows (`audit.ATTACKS`, 4 seeds `85000..85003` each = `224` vectors): 1/2/3-tile stray light, soft-edge dose (`edge_0_5..10`), matched FST I–II vs V–VI dark/light pairs (`one`, `pair`, `glasses`, `jaw_mild`, `yaw`), smoothed/shared/AR(2)/pink noise (`smix30/50/60`, `smooth_3of7/5of7`, `ar2_shared`, `pink_shared`), camera degradations, pulse dynamics (`wide_hr`, `ramps`, `hrv`, `breathing`, `moving_dark`), occlusion (`two_clean`, `two_clean_shared`, `three_clean`), assumption breaks (`s02/06_shared`, `lag/ticks/fading_dark`), and photo/screen (`photo_drift`, `photo_tint`, `screen_walk`, `screen_all`).
  - `half_lit` (`4` vectors, seeds `85000..85003`).
  - Original 9 benchmark scenarios `S01..S09` (`18` vectors, seeds `0` & `85000`).
  - Optional external hook scenarios (`28` vectors, seeds `85000..85003` each): `screen_all + bg_rgb`, `S01 + static bg_rgb`, `S05 + static bg_rgb`, `jaw_mild_dark + jaw_trace`, `chew_temples + jaw_trace`, `S01 + resting jaw_trace`, `S05 + resting jaw_trace`.
- **Adversarial & boundary edge cases (`49`):**
  - Single/multi/all-tile `NaN`, `+Inf`, `-Inf`, all-zero black, zero-variance constant tiles; clipped `0`/`255` square flicker & sub-`1.0` POS branch; `tile_clip_fracs` hook; mismatched tile/channel lengths, empty channel, 2-channel tile; window-length boundaries (`300`, `450`, `539`, `540`, `599`, `601`, `660`, `661`); tile-count boundaries (`0`, `3`, `4`, `6`, `8`); sampling-rate boundaries (`fs = 25.0`, `15.0`, `14.9`, `120.1`, `NaN`, `Inf`); `excessive_amplitude`; rare `14 × 10%` step jumps; malformed `bg_rgb`/`jaw_trace` hooks; `ablation` toggles; and targeted primary-reason triggers (`bg_light_veto`, `spillover_veto`, `weak_peak_rival`, `jaw_kinematics_veto`, `half_amp_imbalance`, `ramps`).
- **19 distinct veto reason codes verified with 100.0% parity:**
  `anti_bvp_polarity` (4), `bad_window_length` (4), `bg_light_veto` (1), `edge_bpm` (1), `excessive_amplitude` (1), `half_amp_imbalance` (1), `insufficient_tiles` (2), `invalid_fs` (4), `invalid_input` (3), `jaw_kinematics_veto` (1), `loo_decoy_veto` (20), `low_snr` (91), `non_bvp_chrominance` (4), `single_tile_only` (1), `spectral_persistence_veto` (6), `spillover_veto` (1), `unscaled_vote_veto` (26), `unstable_half` (2), `weak_peak_rival` (1).

---

## 5. Speed, Latency Distribution & Browser Purity (`P3`)

Measured in single-threaded Node (`v26.13.0`) across all **274** standard 20 s (`600`-frame, `30 Hz`) 7-tile windows after 5 warm-up calls:

| Metric | Value | Locked Gate |
|---|---:|---:|
| Module source size (`multi_roi_v2.mjs`) | **`25,852` B (`25.25 KiB`)** | `< 26 KB` (`< 26,000` B) |
| `import` / `node:*` / `require()` count | **`0` / `0` / `0`** | `0` |
| Median latency (20 s 7-tile window) | **`0.707 ms`** | `< 4.0 ms` |
| Mean latency | **`0.827 ms`** | — |
| p95 latency | **`1.487 ms`** | — |
| p99 latency | **`2.207 ms`** | — |
| Max latency | **`4.321 ms`** | — |
| Peak RSS (`verify_v2_js_parity.mjs` / `multi_roi_v2.test.mjs`) | **`139.2 MiB` / `69.0 MiB`** | `< 150 MB` |

---

## 6. Immutability & Reproduction (`P4`)

- **Zero pre-existing files modified:** `git diff 5f53f5c` across all 15 files from `5f53f5c` and `be95f65` under `experiments/multi_roi_weight/` (and all production directories `webapp/`, `mac_app/`, `macpulse/`, `pulse/`) is strictly empty.
- **New files added under `experiments/multi_roi_weight/`:** `JS_PARITY_PLAN.md`, `multi_roi_v2.mjs`, `multi_roi_v2.test.mjs`, `export_v2_parity_batch.py`, `verify_v2_js_parity.mjs`, `JS_PARITY_REPORT.md`.
- **Browser integration readiness:** `multi_roi_v2.mjs` accepts both Python-style `[r, g, b]` tuples and browser-friendly `{ r, g, b }` objects (plain `Array` or `Float64Array`/`Float32Array`), exposes optional `bgRgb`, `jawTrace`, and `tileClipFracs` hooks, and is ready for drop-in ES module import in `webapp/public/` once real-video shadow replay completes.

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/multi-roi-v2-js
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
export PYTHONPYCACHEPREFIX="$TMPDIR/pyc"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$TMPDIR"

python3 -m unittest experiments.multi_roi_weight.test_multi_roi_weight -v
python3 experiments/multi_roi_weight/export_v2_parity_batch.py --out "$TMPDIR/v2_parity_batch.jsonl"
node experiments/multi_roi_weight/verify_v2_js_parity.mjs --batch "$TMPDIR/v2_parity_batch.jsonl"
node --test --test-concurrency=1 experiments/multi_roi_weight/multi_roi_v2.test.mjs
~/.local/bin/qex run --cpu 1 --mem 1G -- python3 -m unittest experiments.multi_roi_weight.test_multi_roi_v2 -v
rm -rf "$TMPDIR"
```
