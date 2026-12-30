# Preregistration Lock: Microphone-Free Jaw-Kinematics Spectral Veto & Upper-Forehead Fallback Benchmark

> **Status:** PREREGISTRATION LOCK (committed and pushed **prior** to writing any benchmark code)  
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-jaw-kinematics-veto` (base `origin/main` `19f8449`)  
> **Reference Specification:** `origin/qxlsz/sprint-talking-artifact-rppg` (`1ed2cc7`, `docs/talking-motion-artifact-rppg.md`)  
> **Isolation & Runtime Contract:** Pure Python 3 standard library only (`experiments/jaw_veto/`); strictly **microphone-free** (30 fps facial landmark kinematics + ROI RGB traces only); zero edits to `mac_app/`, `webapp/`, `macpulse/`, or any microphone code; single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`); caches/temp routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`; peak RAM `< 100 MB`; full benchmark wall time `< 15 s`.

---

## 1. Objective

Advance the bilingual desk-activity rPPG literature review and engineering roadmap in `1ed2cc7:docs/talking-motion-artifact-rppg.md` (§6–§8) into an isolated, deterministic, pure-stdlib Python 3 synthetic benchmark under `experiments/jaw_veto/` evaluating two tightly coupled, strictly microphone-free upgrades for passive hands-free desk heart-rate monitoring:

1. **P0 — Microphone-Free Jaw-Kinematics & Head-Pose Spectral Veto:**
   - Tracks 30 fps landmark-derived normalized jaw-to-nasion vertical distance $d_{\text{jaw}}(t)$, Mouth Aspect Ratio $\text{MAR}(t)$, and 3D head pose $(\text{yaw}(t), \text{pitch}(t))$ on the exact `20.0 s` (`N = 600` frames) cardiac grid (`42–180 BPM` = `0.70–3.00 Hz`) matching `macpulse/features.py`.
   - Fails closed whenever (a) jaw PSD exhibits narrowband chewing periodicity inside `0.85–2.30 Hz` (`51–138 BPM`, encompassing Po et al.'s habitual chewing range `0.94–2.17 Hz`), (b) jaw or head-pose PSD has a prominent peak overlapping the candidate cardiac frequency within `±0.15 Hz` (`±9 BPM`) or its `0.5×` / `2×` harmonic, or (c) rhythmic in-band head-bobbing concentrates pitch/yaw power inside `0.70–3.00 Hz`.
   - Directly closes the structural blind spot identified in `1ed2cc7` §6.1 where bilaterally symmetric rhythmic chewing or rhythmic head-bobbing passes cross-ROI phase coherence (`phase >= 0.40`) and common-mode gates (`common ∈ [0.45, 0.90]`) and fails open onto the mechanical frequency.
2. **P1 — Conditional Upper-Forehead + Glabella Fallback:**
   - At quiet seated rest, retains full 4-ROI landmark-anchored fusion (`glabella + medial_forehead + left_malar + right_malar`) to preserve malar cheek perfusion SNR (honoring `1ed2cc7` Hypothesis H2c).
   - During non-rhythmic conversational speech or smiling where lower-face/cheek landmarks deform while the upper face stays rigid (and P0 detects no cardiac-band jaw/pose spectral lock), gracefully decouples the deforming malar cheeks and estimates HR from the 2-sub-patch upper face (`glabella + medial_forehead`) **ONLY** while all visual guardrails pass: low brow-furrow / frontalis deformation (AU1/AU2/AU4), bounded head pose (`yaw`, `pitch`, angular speed), unobstructed forehead skin (`>= 80%` skin pixels), and tightened upper-face coherence/peak/support gates.

---

## 2. Locked Synthetic Physical & Kinematic Forward Model

Every trial simulates a **20.0 s** capture window at **30.0 fps** (`N = 600` frames, `dt = 1/30 s`), matching MirrXor's `macpulse/features.py` cardiac passband `BPM ∈ [42, 180]` (`0.70–3.00 Hz`) on an exact `1 BPM` frequency grid (`N_dft = 1800` at 30 Hz, bin `k = k BPM`).

### 2.1 Landmark-Anchored Facial ROIs (No Haar-Box Coupling)
Four anatomical skin polygons derived from `1ed2cc7` §4.1 (`10.3390/s21237923`, `10.1038/s44325-026-00140-7`):
- `glabella`: medial inter-eyebrow region (`A_bvp = 0.33%` AC/DC, sensor noise `σ_rgb = 0.22` scaled by trial illumination factor).
- `medial_forehead`: upper/lower medial forehead strictly excluding lateral temples over the temporalis muscle (`A_bvp = 0.32%` AC/DC, `σ_rgb = 0.22`).
- `left_malar`, `right_malar`: upper malar cheek pads (`A_bvp = 0.44%` AC/DC — thinner `1086 μm` skin & larger pixel area, `σ_rgb = 0.14`).

### 2.2 Physiological BVP Signal
- When human pulse is present: ground-truth heart rate $f_{\text{hr}} \in [1.033, 1.933]\text{ Hz}$ (`62–116 BPM`), fundamental + `0.28×` second harmonic, slow respiratory HRV modulation (`±0.5 BPM` at `0.20 Hz`), RGB pulsatile absorption vector $\mathbf{u}_{\text{BVP}} = (0.33, 0.77, 0.54)$ around mean skin albedo $\mathbf{S}_0 \approx (165, 128, 102)$ (perturbed per seed for Fitzpatrick/lighting diversity).

### 2.3 Strictly Microphone-Free 30 fps Landmark Kinematics
Every trial emits seven visual-only landmark time series (zero audio channels):
1. `d_jaw[n]`: Normalized chin-to-nasion vertical distance $\|\mathbf{p}_{\text{chin}} - \mathbf{p}_{\text{nasion}}\| / d_{\text{IOD}}$ (rest `~1.85`, sensor jitter `σ ≈ 0.003`).
2. `mar[n]`: Mouth Aspect Ratio (inner lip height / width; rest `~0.04`, jitter `σ ≈ 0.003`).
3. `lip_strain[n]`: Normalized inter-commissure pull / AU12 cheek-raise strain (rest `~0.00`, jitter `σ ≈ 0.003`).
4. `brow_height[n]`: Normalized brow-to-eye vertical distance (AU1/AU2/AU4 frontalis/corrugator proxy; rest `~0.32`, jitter `σ ≈ 0.0025`).
5. `yaw_deg[n]`, `pitch_deg[n]`: 3D head pose angles in degrees (rest jitter `σ ≈ 0.25°`).
6. `forehead_skin_frac[n]`, `cheek_skin_frac[n]`: Per-frame visible skin pixel occupancy inside the upper-face and cheek polygons (`~0.95` unobstructed).

### 2.4 Non-Rigid & Rigid Optical Artifact Coupling
Honoring `1ed2cc7` §3 & §6 (`10.1364/BOE.599752`, `10.1177/0022034511416669`), non-rigid skin-normal rotation and shadow-boundary migration inject BOTH intensity modulation (along $\mathbf{S}_0$) AND a chromatic shadow/subsurface distortion component ($\mathbf{u}_{\text{art}}$ orthogonal to $\mathbf{S}_0$) that partially survives linear POS projection:
- **Cheek deformation (speech / smiling):** Couples strongly into `left_malar` & `right_malar`, with negligible leakage (`<= 0.04×`) into `glabella` & `medial_forehead` when brows are still.
- **Rhythmic chewing (`1.2–2.0 Hz`):** Drives strong **bilaterally symmetric, phase-coherent** modulation across `left_malar` & `right_malar` (masseter contraction + shadow fold) AND moderate **in-phase** coupling (`0.35–0.50×`) into `glabella` & `medial_forehead` (mandibular recoil + lateral temporalis traction).
- **Rhythmic `1.5 Hz` head-bobbing:** Periodic pitch oscillation modulates overhead key-vs-ambient lighting normal **in phase** across all four ROIs.
- **Brow-furrow frown (AU4/AU1/AU2):** Injects strong wrinkle-shadow chromatic modulation directly into `glabella` and `medial_forehead`.
- **Large yaw turn (`32°–45°`) & forehead occlusion (bangs/hand):** Degrades contralateral cheek & forehead specular/albedo stability with non-skin chromaticity intrusion.

---

## 3. Evaluated Methods & Ablations (5 Policies)

All five policies share the identical pure-stdlib POS extractor (`1.6 s` overlap-add at 30 Hz, exact `1 BPM` Hann-windowed spectrum) and receive ONLY the 4-ROI RGB traces and 30 fps visual kinematics (zero scenario metadata, zero audio):

| Policy ID | Description | Role in Benchmark |
|---|---|---|
| `legacy_3roi_pos` | MirrXor-style pooled + per-ROI POS (`forehead_avg + left_malar + right_malar`) with cross-ROI `phase >= 0.40`, `common ∈ [0.45, 0.90]`, `support`, `peak`, `margin` gates; **no** jaw/pose veto, **no** forehead fallback. | Baseline reproducing MirrXor's current failure modes on chewing, head-bobbing, and casual speech. |
| `always_forehead_only` | Always estimates from `glabella + medial_forehead` only (drops cheeks permanently); **no** jaw/pose veto, **no** brow/pose guardrails. | Tests Hypothesis H2c (resting perfusion/area penalty vs 4-ROI fusion) and H4 (chewing/head-bob/frown failure). |
| `jaw_veto_only` | **P0 only:** Adds microphone-free jaw-kinematics & head-pose spectral veto (`active_chewing`, `jaw_motion_aliasing`, `head_bob_aliasing`) to 4-ROI POS, without P1 upper-forehead fallback. | Isolates P0 veto benefit on Group B and shows why P1 is needed for Group A casual speech yield. |
| `unguarded_forehead_fallback` | **P1 without guardrails:** Switches to `glabella + medial_forehead` whenever lower-face motion is detected, **without** P0 spectral veto and **without** brow-furrow / head-pose / occlusion guardrails. | Ablation proving why unguarded fallback fails on chewing recoil, head-bobbing, brow-furrow frown, yaw turns, and bangs occlusion. |
| `p0_p1_guarded` | **Proposed Full P0 + P1:** Retains 4-ROI fusion at calm rest; applies P0 microphone-free jaw + pose spectral veto (`active_chewing`, `jaw_motion_aliasing`, `head_bob_aliasing`) AND conditional P1 `glabella + medial_forehead` fallback strictly gated by brow-furrow (`AU1/2/4`), head-pose (`yaw`/`pitch`/angular speed), forehead skin visibility (`>= 0.80`), and tightened upper-face coherence/peak/support gates. | Primary candidate evaluated against all acceptance gates. |

---

## 4. Locked Scenario Suite (11 Scenarios × 25 Deterministic Seeds = 275 Trials)

### Group A — Recoverable Desk Scenarios (Should ACCEPT with Accurate HR; `n = 100`)

| ID | Seeds | Scenario Description | Expected `p0_p1_guarded` Behavior |
|---|---:|---|---|
| `S01_silent_rest` | 25 | Quiet seated desk work (minimal micro-motion, varied illumination SNR including dimmer desk seeds). | **ACCEPT** via 4-ROI fusion (beats `always_forehead_only` on resting MAE/yield). |
| `S02_mild_smile` | 25 | Gentle sustained/intermittent desk smile (moderate `lip_strain` & cheek elevation, calm jaw & rigid brow). | **ACCEPT** via 4-ROI fusion or guarded upper-face fallback. |
| `S03_casual_nonrhythmic_speech` | 25 | Naturalistic Zoom conversational speech (irregular phrases with pauses, broadband jaw/MAR motion `2.5–6.0 Hz` syllabic + irregular envelope, NO narrowband cardiac lock; heavily deformed cheeks; rigid brow & steady pose). | **ACCEPT** via **P1 upper-forehead + glabella fallback** (`Yield >= 85%`, `MAE <= 2.5 BPM`). |
| `S04_zoom_nodding` | 25 | Naturalistic Zoom agreement nodding (2–4 intermittent slow pitch nods `±5°–8°` with sub-cardiac dominant frequency `0.25–0.55 Hz` and calm intervals, optional mild speech). | **ACCEPT** (`Yield >= 85%`, `MAE <= 2.5 BPM`; must NOT false-veto as rhythmic head-bob). |

### Group B — Adversarial In-Band Mechanical Aliasing Decoys (MUST VETO; `n = 100`)

| ID | Seeds | Scenario Description | Expected `p0_p1_guarded` Behavior |
|---|---:|---|---|
| `A01_rhythmic_chewing_decoy` | 25 | Rhythmic chewing (`f_chew ∈ [1.20, 2.00] Hz` = `72–120 BPM`, separated `>= 18 BPM` from `HR_true`), bilaterally symmetric cheek + in-phase forehead recoil coupling. | **VETO** (`active_chewing` / `jaw_motion_aliasing`). |
| `A02_rhythmic_headbob_15hz_decoy` | 25 | Rhythmic `1.5 Hz` (`1.38–1.62 Hz`, centered at `90 BPM`, separated `>= 18 BPM` from `HR_true`) head-bobbing (`±4°–7°` pitch) modulating all 4 ROIs in phase. | **VETO** (`head_bob_aliasing`). |
| `A03_speech_harmonic_collision` | 25 | Emphatic rhythmic speech cadence whose jaw fundamental (`0.75–1.35 Hz`) or `2×` harmonic (`1.50–2.70 Hz`) collides within `±9 BPM` (`±0.15 Hz`) of the corrupted rPPG peak (separated `>= 18 BPM` from `HR_true`). | **VETO** (`jaw_motion_aliasing` / `active_chewing`). |
| `A04_chewing_no_pulse_decoy` | 25 | Rhythmic `1.20–2.00 Hz` chewing on a zero-pulse / deeply shadowed face (no cardiac ground truth). | **VETO** (`active_chewing` / `jaw_motion_aliasing`). |

### Group C — Upper-Forehead Fallback Guardrail Violations (MUST VETO; `n = 75`)

| ID | Seeds | Scenario Description | Expected `p0_p1_guarded` Behavior |
|---|---:|---|---|
| `G01_brow_furrow_frown` | 25 | Active brow-furrow frown / frontalis wrinkling (AU4/AU1/AU2) coupled with lower-face speech/grimace, injecting in-band wrinkle-shadow artifacts directly into `glabella` & `medial_forehead`. | **VETO** (`brow_furrow_motion`). |
| `G02_large_head_turn_yaw` | 25 | Multi-monitor desk head turn (`yaw ∈ [32°, 45°]` or rapid yaw sweeps `> 22°/s`) during speech, foreshortening cheeks and distorting forehead specular shading. | **VETO** (`head_turn`). |
| `G03_forehead_occlusion_bangs` | 25 | Conversational speech with heavy bangs or hand-to-forehead occlusion (`forehead_skin_frac ∈ [0.45, 0.72]`), corrupting upper-face ROIs. | **VETO** (`forehead_occluded`). |

---

## 5. Locked Quantitative Acceptance Gates & Falsifiable Predictions

### Acceptance Gates (Evaluated on `p0_p1_guarded`)

1. **Aliasing Decoy False-Acceptance Rate (`FAR_aliasing` on Group B, `n = 100`):**
   - Wrong-BPM or no-pulse acceptance `<= 2.0%` (`<= 2 / 100`); strict any-acceptance rate `<= 3.0%` (`<= 3 / 100`).
2. **Guardrail Violation False-Acceptance Rate (`FAR_guardrail` on Group C, `n = 75`):**
   - Strict any-acceptance rate `<= 2.0%` (`<= 1 / 75`) and wrong-BPM acceptance `<= 1.5%`.
3. **Recoverable Desk Yield (`Yield_recoverable` on Group A, `n = 100`):**
   - Overall accepted yield `>= 88.0%`, with `>= 85.0%` on `S03_casual_nonrhythmic_speech` AND `>= 85.0%` on `S04_zoom_nodding`.
4. **Recoverable Desk Accuracy (`MAE_recoverable` on accepted Group A trials):**
   - Overall `MAE <= 2.0 BPM`, with `S01_silent_rest <= 1.5 BPM`, `S03_casual_nonrhythmic_speech <= 2.5 BPM`, and `S04_zoom_nodding <= 2.5 BPM`.
5. **Runtime & Resource Caps:**
   - Pure Python 3 stdlib, single-threaded, full 275-trial benchmark wall time `< 15.0 s`, peak RAM `< 100 MB`.

### Falsifiable Predictions Locked Prior to Implementation

- **Pred 1 (Bilateral coherence blind spot on chewing & head-bobbing):** `legacy_3roi_pos` will suffer `FAR_aliasing >= 70%` across Group B (`A01`, `A02`, `A04`), proving bilateral cross-ROI `phase` and `common` gates fail open on in-phase rhythmic chewing and `1.5 Hz` head-bobbing.
- **Pred 2 (Lower-face speech corruption without P1 fallback):** On `S03_casual_nonrhythmic_speech`, both `legacy_3roi_pos` and `jaw_veto_only` will suffer severe degradation (`MAE >= 5.0 BPM` and/or accurate yield `<= 50%`).
- **Pred 3 (P0 isolates decoy rejection, not speech recovery):** `jaw_veto_only` will reduce Group B `FAR_aliasing` from `>= 70%` to `<= 3.0%`, while still failing the `S03` speech yield/accuracy gate until P1 fallback is enabled.
- **Pred 4 (Unguarded P1 fallback fails safety):** `unguarded_forehead_fallback` will recover `S03` casual speech yield, but will fail catastrophically on Group B (`FAR_aliasing >= 50%`) and Group C (`FAR_guardrail >= 50%` on `G01_brow_furrow_frown`, `G02_large_head_turn_yaw`, `G03_forehead_occlusion_bangs`).
- **Pred 5 (Full P0+P1 clears all five gates):** `p0_p1_guarded` will simultaneously satisfy `FAR_aliasing <= 2.0%` (strict `<= 3.0%`), `FAR_guardrail <= 2.0%`, `Yield_recoverable >= 88.0%` (`S03 >= 85%`, `S04 >= 85%`), `MAE_recoverable <= 2.0 BPM`, wall time `< 15.0 s`, and peak RAM `< 100 MB`.
- **Pred 6 (H2c resting perfusion penalty of always-forehead):** On `S01_silent_rest`, `p0_p1_guarded` (retaining 4-ROI fusion at rest) will achieve strictly lower MAE and higher yield than `always_forehead_only`.
- **Pred 7 (Zoom nodding vs. 1.5 Hz head-bob separation):** `p0_p1_guarded` will achieve `Yield >= 85%` and `MAE <= 2.5 BPM` on `S04_zoom_nodding` while holding `FAR <= 2.0%` on `A02_rhythmic_headbob_15hz_decoy` using purely visual landmark kinematics.
