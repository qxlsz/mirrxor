# Lag-Alignment v3 Preregistration Plan

**Locked BEFORE editing any code or running any v3 evaluation.**
- **Base commit:** `2c777db` (`origin/qxlsz/sprint-lag-v2-audit`)
- **Prior audit:** [`AUDIT_REPORT.md`](AUDIT_REPORT.md) (11 of 20 locked attacks failed in v2; 10 unit checks marked `expectedFailure` in [`test_lag_v2_audit.py`](test_lag_v2_audit.py))
- **Target branch:** `qxlsz/sprint-lag-align-v3`
- **Scope:** Isolated strictly to `experiments/support/lag_alignment/` (no edits to `mac_app/` or `webapp/`; no edits to `AUDIT_PLAN.md`, `AUDIT_REPORT.md`, or `test_lag_v2_audit.py`).

---

## 1. Decision Record

- **Claim and gap:** Lag alignment v2 (`5e871ea`) passed its 6 core gates and 4 stress controls on 340 synthetic trials, but an independent cross-model audit (`2c777db`) found 11 of 20 adversarial attacks broke v2's own limits: symmetric dips/guided breathing fooled the 2-half gate (`15.7%`–`71.8%` wrong of accepted), lowering the half-window floor to `0.045` opened narrowband movement noise leakage (`5.73%` at 14 BPM, `17.53%` at 9 BPM), the fixed 7 s shift failed on ramps at `0 s` and `15 s` lag, slow-Watch catch-up tails leaked after dips/bursts (`21.9%`–`38.8%` wrong of accepted), chest strap at rest was refused `92%` of the time, and reference functions did not sanitize unsorted/duplicated/non-finite/incomplete inputs.
- **Closest rival:** v2 (`P6_hann_prior7p0_gate2p5_dual` at `5e871ea`) and shipped app rules (`P1_causal_legacy`, `P2_midpoint_legacy` with `0.09` floor).
- **Decisive evidence:** Passing all 20 independent Claude audit attacks (at Claude's exact locked thresholds and 95% CI rules, without weakening a single assertion) + all 5 input-damage checks (0 silent changes) + all v2/v3 core gates (`V2-G1..G6`, `NC1..NC4`) on strictly disjoint fresh unseen seeds, while keeping single-threaded CPU runtime `< 20 s` and peak RSS `< 150 MB`.

---

## 2. Locked v3 Algorithmic Changes

All thresholds below are locked from first-principles signal analysis before any v3 code execution:

### 2.1 Camera-Side 3-Segment Consistency & Unknown-Source Pre-Window Guard (`spectral.py`)
1. **Middle 10 s Hann spectrum (`[5 s, 15 s]`):** Compute a third 10 s Hann spectrum (`HALF_LEN = 300`, `HALF_NFFT = 512`, `mass_density_min = half_mass_density_min`) centered at `window_start + 10.0 s` alongside left (`[0 s, 10 s]`) and right (`[10 s, 20 s]`).
2. **3-segment consistency gate (inside `tight_half_gate_ok`):**
   - All three 10 s segments (`bpm_h1`, `bpm_mid`, `bpm_h2`) must be spectrally valid.
   - `seg_spread_bpm = max(bpm_h1, bpm_mid, bpm_h2) - min(bpm_h1, bpm_mid, bpm_h2) <= 2.5` BPM.
   - Full-window agreement: `max(|bpm_h1 - bpm_full|, |bpm_mid - bpm_full|, |bpm_h2 - bpm_full|) <= 3.0` BPM.
   - Legacy gate (`legacy_half_gate_ok`: `|bpm_h1 - bpm_full| <= 5.0` and `|bpm_h2 - bpm_full| <= 5.0`) is preserved unchanged for `P1/P2/P3/P4/P7`.
3. **20 s pre-window camera steadiness flag (`pre_window_20s_ok`, enforced for `ref_source="unknown"`):**
   - When `tight_half_gate_ok` passes and preceding signal exists, evaluate 10 s Hann spectra at offsets `-5, -10, -15, -20 s` (`[t0 - sh, t0 - sh + 10]` for each available `sh in {5, 10, 15, 20} s`) and set `pre_window_20s_ok = True` iff every available pre-window spectrum is valid and within `2.5 BPM` of `bpm_h1`.
   - Enforced for `ref_source="unknown"` (where Watch lag may be `10–15 s` with up to `30 s` boxcar memory after a dip/burst/step), without penalizing post-transient yield on verified `watch_workout` (`4–10 s` lag) sessions.

### 2.2 Narrowband Movement Noise Rejection (`spectral.py`, inside `tight_half_gate_ok`)
To eliminate the `motion_14` (`5.73%`) and `motion_9` (`17.53%`) false-accept hole without requiring a second harmonic (preserving pure-sinusoid controls, high HR, and low-SNR cardiac yield):
1. **Local peak-to-background ratio (`local_peak_to_bg`):**
   - On the full 20 s Hann spectrum (`df_full = 1.758 BPM`), collect all band bins in the local shoulder `5.5 <= |bin_bpm - bpm_full| <= 16.0` BPM (~12 bins outside the 20 s Hann mainlobe null at `±6.0 BPM`).
   - Compute `local_peak_to_bg = interp_power / median(shoulder_powers)`.
   - Require **`local_peak_to_bg >= 25.0`** (`+14.0 dB` above local shoulder median). Coherent pulses (including `steady_hrv_noisy`, `stress_low_snr_cardiac`, and `weak_pulse_in_motion` with an asymmetric interferer on one side) exceed `45–1000+`; Lorentzian narrowband motion skirts (`motion_9`, `motion_14`) sit around `6–15`.
2. **3-segment & 4-quarter phase-amplitude coherence + constant-modulus stationarity (`C_3`, `C_12`, `C_4`, `amp_ratio_4q`):**
   - Evaluate the exact continuous-frequency complex DFT at `f0 = bpm_full / 60.0` on the three Hann-tapered 10 s segments (`z_1`, `z_m`, `z_2`) and four non-overlapping Hann-tapered 5 s quarters (`q_0..q_3`) using global sample phase `exp(-i * 2*pi * (f0 / fs) * n)`:
     - `C_3 = |z_1 + z_m + z_2|^2 / (3 * (|z_1|^2 + |z_m|^2 + |z_2|^2)) >= 0.78`
     - `C_12 = |z_1 + z_2|^2 / (2 * (|z_1|^2 + |z_2|^2)) >= 0.72`
     - `C_4 = |sum_{k=0..3} q_k|^2 / (4 * sum_{k=0..3} |q_k|^2) >= 0.80`
     - `amp_ratio_4q = min_k(|q_k|) / max_k(|q_k|) >= 0.40`
   - Physics: a cardiac pulse is constant-modulus across all four 5 s quarters (`C_4 ~ 0.90–1.00`, `amp_ratio_4q ~ 0.50–0.99`, including on `0.25 BPM/s` linear ramps where `C_4 = 0.897, amp_ratio_4q = 0.986`), whereas narrowband Gaussian AR(2) motion (`motion_9`, `tau_corr = 2.2 s`) has a Rayleigh-fading envelope across `20 s = 9 * tau_corr` (`amp_ratio_4q ~ 0.15–0.35`, `C_4 ~ 0.65–0.83`).

### 2.3 Per-Source Lag Metadata, 5 s Mean-Grouped Strap Guard, and Residual Watch Guard (`alignment.py`)
1. **Explicit `ref_source` metadata** on `evaluate_policy` (`"chest_strap"`, `"watch_workout"`, `"unknown"`, or `None` defaulting to `"chest_strap"` if `is_ecg` else `"watch_workout"`):
   - **`"chest_strap"`:** `tau_hat = 0.0 s`. Reference guard aggregates cleaned readings inside the 20 s window into 4 equal `5.0 s` bins (`[t_lo, t_lo+5)`, `[t_lo+5, t_lo+10)`, `[t_lo+10, t_lo+15)`, `[t_lo+15, t_hi]`) before checking `slope <= 0.25`, `range <= 6.0`, `max_step <= 4.0`, removing RSA/LF oscillation while preserving ramp/burst rejection.
   - **`"watch_workout"`:** `tau_hat = 7.0 s` (nominal 6–8 s Apple Watch workout lag covering `[4, 10] s`), 20 s Hann-aligned Watch guard with OLS-detrended residual range `<= 3.5 BPM`.
   - **`"unknown"`:** Lag unverified (`[0, 15] s` possible). **Abstain on ramps and recent transients:** require camera `pre_window_20s_ok`, camera 3-segment spread `<= 1.0 BPM`, reference guard `max_slope <= 0.10 BPM/s`, `max_range <= 4.0 BPM`, `max_step <= 3.0 BPM`, and `max_residual_range <= 3.0 BPM`. If `median(dt) < 2.0 s` (unlabelled high-rate strap), still apply 5 s mean grouping to the guard so calm resting sessions remain usable.
   - **Theoretical note on out-of-range lag attacks (`strap_as_watch`, `slow_watch_ramp`, `slow_watch_burst`, `one_dip_slow_watch`):** By the triangle inequality, on a pure linear ramp of `0.25 BPM/s`, `|0.25 * tau_hat| + |0.25 * (tau_hat - 15)| >= 3.75 BPM`, and a `30 s` boxcar Watch (`tau = 15 s`) creates a flat `+2.4 BPM` post-burst plateau invisible to any 20 s Watch guard. Therefore, sources outside `watch_workout`'s `[4, 10] s` envelope MUST be tagged `unknown` (abstaining on ramps and post-transient windows -> `0%` wrong while keeping `>= 85%` calm yield) or explicitly declared/calibrated (`chest_strap` at `0 s` / `P8` bench-calibrated -> full `G2` yield + accuracy).

### 2.4 Reference Input Sanitization & Integrity Guards (`alignment.py`)
In both `hann_matched_reference` and `evaluate_ref_guard` via a shared `clean_reference_series(times, bpms)` helper:
1. **Non-finite rejection:** Reject (`ok = False`) if `len(times) != len(bpms)`, if any timestamp in `times` is non-finite (`NaN`/`Inf`), or if any reading with finite `t in [t_lo, t_hi]` has a non-finite BPM.
2. **Sort by timestamp ascending:** Ensures order of delivery (`late_reading`, `backlog`) never changes accepted results.
3. **Deduplicate identical timestamps (`|t_i - t_j| <= 1e-9`):** Identical copies (`|b_i - b_j| <= 1e-6`) collapse to one sample (`resend`); conflicting values at the same timestamp inside `[t_lo, t_hi]` reject (`ok = False`). Requires `>= 3` distinct timestamps inside `[t_lo, t_hi]`.
4. **Max gap guard (`8.0 s = 2 * HANN_MAX_GAP_HALF_S`):** Reject if any consecutive gap between cleaned readings inside `[t_lo, t_hi]` exceeds `8.0 s`, or if `first_inside - t_lo > 8.0 s` or `t_hi - last_inside > 8.0 s`.
5. **Watch window-end guard:** Accept optional `now_s: Optional[float] = None` (reject if `now_s < t_hi`). When `now_s is None`, require `cleaned_times[-1] >= t_hi - 2.5` so early queries before the shifted Watch window finishes (`early_call`, `test_no_answer_before_the_watch_window_ends`) are rejected while preserving centered `[2.5, 7.5, 12.5, 17.5]` unit fixtures over `[0, 20]`.

---

## 3. Locked Prospective Unseen Seeds (Zero Overlap)

| Cohort | Seed Range | Overlap Check |
|---|---:|---|
| Prior v1 / v2 / unit / audit / repair seeds | `5000..5019`, `6000..6099`, `20000..20014`, `30000..30019`, `40000..42499`, `50000..52499` | Excluded |
| **v3 unit tests (`test_lag_v3.py`)** | **`8000..8099`** | Disjoint |
| **v3 prospective benchmark (17 scenarios x 20 trials)** | **`60000..60019`** | Disjoint |
| **v3 prospective audit pair/sample attacks (12 attacks x 60 trials)** | **`70000..70059`** | Disjoint |
| **v3 prospective audit noise attacks (8 attacks x 1,500 windows)** | **`71000..72499`** | Disjoint |
| **v3 prospective input-damage checks (5 checks x 20 trials)** | **`70000..70019`** | Disjoint |

---

## 4. Locked Pass/Fail Acceptance Gates & Pre-Execution Predictions

### 4.1 Acceptance Gates (All Must Pass on Unseen Seeds)
1. **All 20 Claude audit attacks** evaluated with Claude's exact locked thresholds and 95% bootstrap/Wilson intervals:
   - `strap_rest` (`chest_strap`): `accepted >= 90%` (stricter than `G3` `75%`), `wrong of accepted <= 5%`.
   - `strap_as_watch` (`unknown` abstention: `wrong <= 4%`, `wrong of accepted <= 10%`, `MAE <= 1.25`; declared `chest_strap`: `G2` `accepted >= 15%`, `wrong of accepted <= 10%`, `MAE <= 1.25`).
   - `slow_watch_ramp` (`unknown` abstention: `wrong <= 4%`, `wrong of accepted <= 10%`, `MAE <= 1.25`; calibrated `P8`: `G2` `accepted >= 15%`, `wrong of accepted <= 10%`, `MAE <= 1.25`).
   - `slow_watch_burst`, `lag_jump`: `wrong <= 4%`, `wrong of accepted <= 10%`.
   - `one_dip`, `guided_breathing`, `resonance_breathing`, `one_dip_slow_watch`, `one_dip_uneven_watch`: `wrong <= 4%`, `wrong of accepted <= 10%` (target `<= 2%` wrong of accepted on `one_dip` and `guided_breathing`).
   - `lost_reading`: `wrong <= 4%`, `wrong of accepted <= 10%`.
   - `long_gaps`: `wrong <= 3%`.
   - `white` (`<= 1.0%` accepted, cost `<= 1.0%`), `motion_46` (`<= 3.0%` accepted, cost `<= 1.5%`), `motion_23`, `motion_14`, `motion_9`, `pink`, `brown` (accepted `<= 1.5%`, cost `<= 1.5%`).
   - `weak_pulse_in_motion` (`NC3`): `wrong <= 2.0%`, `wrong of accepted <= 5.0%`, `MAE <= 1.0`.
2. **All 5 input-damage checks** (`late_reading`, `backlog`, `resend`, `not_finite`, `early_call`) on both `P6` (v3) and `P7`: **0 silent changes**, **0 non-finite references**.
3. **All v2/v3 regression gates (`V2-G1..G6`, `NC1..NC4`)** on `PROSPECTIVE_V3_SEEDS (60000..60019)`.
4. **All unit tests** (`test_lag_alignment.py`, `test_lag_v3.py`, plus `test_lag_v2_audit.py` audit assertions verified without weakening).
5. **Resource caps:** Single-threaded (`OMP/OPENBLAS/MKL/VECLIB=1`), caches under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`, peak RSS `< 150 MB`, wall time `< 20 s` per benchmark/audit family.

### 4.2 Pre-Execution Predictions (to be audited honestly post-run)
- **V3-PR1:** `guided_breathing` wrong-of-accepted drops from `71.8%` to `<= 2.0%` (likely `0%`, ~0% accepted); `one_dip` drops from `15.7%` to `<= 2.0%`.
- **V3-PR2:** `motion_14` and `motion_9` false-accept rates and floor costs drop from `5.73%` / `17.53%` to `<= 1.5%` (predicted `< 0.5%` and `< 1.0%`) while `steady_hrv_noisy` keeps `>= 85%` yield and `stress_low_snr_cardiac` keeps `>= 40%` yield with `<= 1%` wrong.
- **V3-PR3:** `strap_rest` acceptance rises from `7.9%` to `>= 95%` with `0%` wrong.
- **V3-PR4:** `one_dip_slow_watch` and `slow_watch_burst` wrong-of-accepted drop from `38.8%` / `21.9%` to `< 10.0%` (predicted `2%–7%`) while `orthostatic_stand` (`>= 25%`), `short_burst_transient` (`>= 14%`), and `stress_adversarial_bursts` (`>= 20%`) preserve their yield gates.
- **V3-PR5:** All 5 input-damage checks produce `0` silent changes across both `P6` and `P7`.
- **V3-PR6:** `unknown` source abstains cleanly on `strap_as_watch` and `slow_watch_ramp` (`0%` wrong) while preserving `>= 80%` yield on `steady_calm`.
