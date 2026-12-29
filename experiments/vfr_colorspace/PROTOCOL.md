# Pre-Registered Protocol: Cross-Device VFR, Burst-Drop, Color-Matrix, and AWB Step Evaluation

Status: **Locked prior to benchmark execution** (branch `qxlsz/sprint-vfr-colorspace`, base `origin/qxlsz/sprint-mac-v3` `b017d59`).

## Research-Value-Loop Decision Record

- **Claim and gap.** Production `mac_app/` + `macpulse/` (`b017d59`) already enforces monotonic timestamp ordering, a `0.55 s` single-gap cutoff, linear resampling onto a 600-point 30 Hz grid (`macpulse/features.py:resample`), a 95th-percentile 7-tap smoothed `color_jump` check (`> 3.0`), and downstream `spatial_correlation` (`0.45 <= common <= 0.90`) plus POS/CHROM consensus gates. However, primary-source inspection reveals four untested cross-device gaps across MacBook FaceTime HD, USB UVC webcams, and iPhone Continuity Camera:
  1. `mac_app/Camera.swift` validates `CMSampleBufferGetPresentationTimeStamp` (`pts`) internally for `<= 0.55 s` gaps, but forwards host callback `systemUptime` age (`native.py: time.monotonic() - age`) rather than `pts`, exposing timestamps to host/USB/Wi-Fi delivery jitter.
  2. `macpulse/features.py:resample` uses piecewise-linear `np.interp` and permits down to 15 fps (`len(times) >= 300`) and multiple sub-threshold burst drops (`<= 0.55 s` each) without a cumulative gap budget or tighter single-gap cutoff.
  3. `Camera.swift` requests `32BGRA` across `vga640x480` / `hd1280x720` presets without locking YCbCr-to-RGB color matrix (BT.601 vs BT.709) or full/limited range conversion.
  4. `resample`'s `color_jump` check (`np.percentile(abs(np.diff(smooth, axis=0)), 95) > 3`) mathematically ignores any transient step shorter than 5% of the window (`~30` samples = `1.0 s`), so single abrupt AWB gain steps mid-window bypass `color_jump` and rely solely on downstream `common > 0.90` or spectral gates.
- **Closest rival.**
  1. Keeping `mac_app`'s existing `macpulse.features.resample` unchanged (`mac_linear`): zero code risk, already handles steady VFR via monotonic linear interpolation and rejects single gaps `> 0.55 s`.
  2. Naive uniform-index windowing (`uniform_index`): standard timestamp-free 600-frame rPPG baseline (measures how much monotonic resampling already protects `mac_app`).
  3. Cubic/Hermite resampling (`mono_cubic`, Fritsch-Carlson PCHIP) vs piecewise linear (`mac_linear`), and static blind color normalization (`awb_guard_color_norm`) vs relying on POS/CHROM's built-in temporal mean normalization.
- **Value.** Determines with falsifiable synthetic evidence—before touching production `mac_app/` or running multi-device human sessions—which preprocessing upgrades (if any) materially improve cross-device reproducibility or close false-accept holes, and which (e.g., cubic interpolation or static color-matrix normalization) add complexity without measurable benefit.
- **Decisive evidence.** Offline deterministic benchmark over 14 synthetic scenarios (11 positive pulse stress scenarios × 60 windows + 3 severe-artifact/no-pulse controls × 60 windows = 840 windows per candidate pipeline) evaluated through the exact read-only `macpulse.features` scoring and gating contract (`synthetic_ranker_weights()` primary, plus a balanced multi-channel POS+CHROM+color analytic ranker sensitivity check).
- **Decision and bounds.** Isolated entirely inside `experiments/vfr_colorspace/` with read-only imports from `macpulse/`. Production `mac_app/` and `macpulse/` remain untouched. Zero external downloads, zero physical cameras, zero participant files, zero paid compute.

## Candidate Preprocessing Pipelines

All candidates feed their `(600, 3, 3)` RGB array into the identical read-only `macpulse.features.{features, transform, measurements, decide}` pipeline:

1. `uniform_index`: First 600 observed frames assuming constant 30 fps spacing (`dt = 1/30`), no timestamp resampling, no gap check, retains `macpulse`'s `p95 color_jump` gate.
2. `mac_linear`: Exact read-only `macpulse.features.resample(times, colors, flags, duration=20.0)` contract (monotonic linear `np.interp`, `len >= 300`, `max_gap <= 0.55 s`, `p95 color_jump <= 3.0`).
3. `mono_cubic`: Same gates as `mac_linear`, replacing linear `np.interp` with shape-preserving monotone cubic Hermite (Fritsch-Carlson PCHIP) interpolation.
4. `gap_aware_linear`: `mac_linear` plus tighter gap-aware abstention (`max_gap <= 0.35 s`, cumulative excess gap above `0.12 s` `<= 0.80 s`, and at most 2 burst drops `> 0.20 s` per 20 s window).
5. `gap_aware_cubic`: `mono_cubic` plus the identical gap-aware abstention rules.
6. `awb_guard_linear`: `gap_aware_linear` plus log-channel-ratio AWB step detector: flags `awb_step` if the maximum 0.8 s (`W = 24` samples) two-sided mean step in `ln(R/G)` or `ln(B/G)` exceeds `0.015` (1.5% gain step) with consistent sign in at least 2 of 3 ROIs, OR single-step `|diff(ln(R/G))|` / `|diff(ln(B/G))|` exceeds `0.025` (catches steps within the outer 0.8 s window margins), OR 0.8 s mean log-luminance `ln(G)` step exceeds `0.030` across at least 2 of 3 ROIs (catches abrupt AE brightness steps).
7. `awb_guard_cubic`: `gap_aware_cubic` plus the identical AWB step detector.
8. `awb_guard_color_norm`: `awb_guard_linear` plus blind static channel-gain normalization (scaling each channel's window mean to the canonical `[165, 122, 95]` reference skin whitepoint after black-level centering check) to isolate whether static color-ratio normalization changes BT.601/BT.709 accuracy.

## Synthetic Stress Matrix

Every positive scenario spans `HR_GRID = (60, 72, 84, 96, 114, 138)` BPM × `10` deterministic seeds = `60` windows (`36.0 s` stream length so `uniform_index` has `>= 600` frames even at 18 fps, while timestamp pipelines evaluate `[0.0, 20.0] s`). Base skin model matches `pulse/controls.py` (`[165, 122, 95]` mean RGB with small static inter-ROI offsets, `[0.12, 0.55, 0.08]` pulsatile vector + 15% 2nd harmonic, `sigma = 0.25` per-ROI sensor noise).

| ID | Scenario | Device Analog | Target Mechanism |
| --- | --- | --- | --- |
| S01 | `control_30fps` | MacBook ideal | Constant 30.0 fps, matched BT.709, zero drops/steps |
| S02 | `vfr_drift_18_30` | MacBook low-light / Continuity Wi-Fi | Continuous VFR drift between 18 and 30 fps |
| S03 | `vfr_low_steady_20` | USB UVC low-light | Constant 20.0 fps (400 frames / 20 s) |
| S04 | `jitter_periodic` | USB isochronous / 3:2 pulldown | 30 fps nominal + ±12 ms periodic timestamp jitter (accurate PTS) |
| S05 | `jitter_random` | Continuity wireless | 30 fps nominal + ±10 ms random monotonic jitter (accurate PTS) |
| S06 | `jitter_callback_clock` | `Camera.swift` `systemUptime` vs `pts` | Steady 30 fps sensor, 0–25 ms random host delivery latency added to reported timestamp |
| S07 | `burst_drop_sub_200_500ms` | USB/Wi-Fi sub-threshold stalls | 2–3 burst drops of 250–500 ms (`max_gap <= 0.50 s`, total drop 0.9–1.4 s) |
| S08 | `burst_drop_severe_600_800ms` | Severe USB/Continuity stall | 1–2 burst drops of 600–800 ms (`max_gap in [0.60, 0.80] s`) |
| S09 | `color_bt709_to_bt601` | HD Continuity decoded as SD | Exact ITU-R `M_601^{-1} M_709` conversion mismatch |
| S10 | `color_bt601_to_bt709_range` | USB UVC range + matrix mismatch | Limited-range [16..235] BT.601 decoded as full-range BT.709 |
| S11 | `awb_step_mild_moderate` | MacBook/USB mid-window AWB shift | Abrupt 3%–12% R/B gain step mid-window (1–5 frames), mild realistic ROI noise |
| S12 | `awb_step_severe` | Severe color-temp jump | Abrupt 15%–30% R/B (+4% G) gain step mid-window (1–8 frames) |
| S13 | `device_composite_usb_iphone` | Realistic USB/Continuity combo | 20–30 fps VFR + ±8 ms jitter + BT.709→601 shift + one 200 ms hiccup |
| N01 | `neg_awb_step_noise` | No-pulse AWB artifact control | No cardiac signal; skin noise + 1–3 abrupt 3%–20% AWB gain steps |
| N02 | `neg_burst_drop_corrupted` | No-pulse burst-drop control | No cardiac signal; correlated slow/flicker noise + periodic 400–800 ms burst drops |
| N03 | `neg_awb_plus_burst_severe` | Combined severe degradation | Pulse + simultaneous 400–750 ms burst drops + 8%–22% AWB step |

*(Note: 13 positive/mixed-stress scenarios + 3 negative/severe-artifact controls = 16 scenarios × 60 windows = 960 windows per pipeline.)*

## Pre-Registered Hypotheses & Falsifiable Predictions

- **H1 (VFR Drift & Low FPS):** `uniform_index` fails catastrophically on `vfr_low_steady_20` (MAE `> 25 BPM`) and `vfr_drift_18_30` (MAE `> 10 BPM`), whereas `mac_linear` and `mono_cubic` both achieve MAE `<= 1.5 BPM` and unconditional within-5-BPM `>= 95%`.
- **H2 (Linear vs Cubic Hermite):** On `control_30fps`, `vfr_drift_18_30`, `vfr_low_steady_20`, `jitter_periodic`, and `jitter_random`, `|MAE(mac_linear) - MAE(mono_cubic)| <= 0.5 BPM` and within-5-BPM difference `<= 2.0 pp`, while `mono_cubic` increases resampling latency `>= 2×` over `np.interp`.
- **H3 (Callback Clock vs Sensor PTS):** Under `jitter_callback_clock` (0–25 ms host latency jitter), `mac_linear` retains MAE `<= 2.0 BPM`, but shows measurable coverage/SNR loss at high HR (114–138 BPM) compared to `control_30fps`.
- **H4 (Burst Frame Drops):** On `burst_drop_severe_600_800ms`, `uniform_index` exhibits bad-accept rate `> 20%`, whereas `mac_linear` and `gap_aware_*` achieve `0.0%` accept. On `burst_drop_sub_200_500ms`, `mac_linear` accepts windows across missing cycles with elevated MAE/bad-accept rate, whereas `gap_aware_*` reduces bad-accept rate to `<= 2.0%`.
- **H5 (BT.601 vs BT.709 Matrix & Range Mismatch):** Because POS/CHROM normalize temporally by channel mean, `mac_linear` maintains MAE `<= 1.5 BPM` and within-5-BPM `>= 90%` on `color_bt709_to_bt601` and `color_bt601_to_bt709_range`; `awb_guard_color_norm` changes MAE by `<= 0.5 BPM`.
- **H6 (Abrupt AWB Gain Steps):** `mac_linear`'s `p95 color_jump` gate misses single mid-window AWB steps; mild/moderate steps (`awb_step_mild_moderate`) or steps under realistic ROI noise slip past `common <= 0.90`, yielding nonzero bad-accepts or inconsistent abstention, whereas `awb_guard_linear` achieves `<= 2.0%` bad-accept rate on `awb_step_mild_moderate`, `awb_step_severe`, and `neg_awb_plus_burst_severe`, `<= 1.0%` false-accept rate on `neg_awb_step_noise`, `>= 95%` within-5-BPM on `control_30fps`/`vfr_drift_18_30`, and `< 1.0 ms` preprocessing latency.

## Pre-Registered Pass/Fail Criteria for Integration Recommendation

A prototype upgrade is recommended for future `mac_app`/`macpulse` integration only if ALL four hold:

1. **Clean & VFR Preservation:** Unconditional within-5-BPM `>= 90%` and conditional MAE `<= 1.5 BPM` across `control_30fps`, `vfr_drift_18_30`, `vfr_low_steady_20`, `jitter_periodic`, `jitter_random`, and `device_composite_usb_iphone` (and no `> 3 pp` coverage regression vs `mac_linear` on clean/VFR controls).
2. **Severe-Artifact Safety:** No-pulse false-accept rate `<= 2.0%` on `neg_awb_step_noise` and `neg_burst_drop_corrupted`, AND severe-degradation bad-accept rate (`bpm is not None and |err| > 5`) `<= 2.0%` on `burst_drop_sub_200_500ms`, `burst_drop_severe_600_800ms`, `awb_step_mild_moderate`, `awb_step_severe`, and `neg_awb_plus_burst_severe`.
3. **Material Delta over Current `mac_app` (`mac_linear`):** Reduces severe-artifact bad-accept/false-accept rate by `>= 5 pp` OR reduces VFR/jitter/color-matrix MAE by `>= 1.0 BPM` (or within-5-BPM by `>= 5 pp`).
4. **Latency Budget:** Preprocessing + resampling + guard median latency `< 1.0 ms/window` (`p95 < 2.0 ms/window`).
