# Preregistered Seam-Fix Plan: `detect_awb_step` Forehead Quorum & Blue-Free `CG5`

> **Status:** PREREGISTERED LOCK (committed and pushed BEFORE any Python edits)
> **Base Commit:** `eeebd9d` (`origin/qxlsz/sprint-preflight-fusion-bench`)
> **Branch:** `qxlsz/sprint-preflight-seam-fixes`
> **Date:** 2026-12-29
> **Scope:** Strictly `experiments/preflight_fusion/` only (pure Python 3 stdlib, zero third-party deps, zero production edits, mic OFF, `Personalize` paused). Existing `results_primary.json` and `results_heldout.json` provenance remains completely untouched; all new evaluations run on strictly disjoint unseen seeds (`50000..50099`) saved to `experiments/preflight_fusion/results_v2_unseen.json`.

---

## 1. Problem Statement & Root-Cause Diagnosis

Item 516 (`eeebd9d`) established that `ordered_composite` outperforms `legacy_3roi_pos` and `naive_parallel_and` (`100.0%` recoverable yield, `0.00%` compound FAR, `0.00 pp` FST V–VI parity gap), while uncovering **two concrete cross-guard interaction seams** in the Stage 1b ↔ Stage 2 ↔ Stage 3 boundary:

1. **Seam 1 — `detect_awb_step` Talking-Quorum Seam:**
   - In `v1_ordered_composite`, Stage 1b unconditionally runs `detect_awb_step(coarse_masked)` using a legacy 2-of-3 quorum over `[ROI 0: forehead, ROI 1: left_cheek, ROI 2: right_cheek]`.
   - **Failure mode 1a (Talking-only false veto):** During expressive conversational speech (`lower_face_deformed(kin) == True`), synchronized bilateral lower-face cheek folding creates `~3.5–5.5%` chromatic shadow transitions (`U_JAW_SHADOW = (-0.38, +0.72, +0.20)`) on BOTH `ROI 1` and `ROI 2`, while the rigid upper forehead (`ROI 0`) has zero AWB jump. The legacy 2-of-3 quorum `(ROI 1 ∧ ROI 2)` misfires `awb_step` in Stage 1b, blocking Stage 2 P1 upper-forehead fallback and inflating talking-only FVR.
   - **Failure mode 1b (Talking + real AWB step leakage):** Conversely, a naive coarse-ROI patch requiring `(ROI 0 ∧ (ROI 1 ∨ ROI 2))`—as well as legacy 2-of-3 when both cheeks are degraded—**loses AWB-step detection** during genuine ISP AWB gain steps concurrent with talking: active speech cheek deformation elevates cheek temporal MAD (`sigma_cheek` rises `2–5x`) and/or introduces opposing cheek-fold transitions at `awb_t0`, pushing both `ROI 1` and `ROI 2` below `5.5 * sigma_cheek` so ONLY `ROI 0` triggers. If the step occurs near the Hann-window margins (`t0 in [95..140]` or `[460..505]`) or at moderate amplitude where `CG4`'s Hann-windowed `e_bg_cardiac < 0.0028`, the genuine AWB step leaks straight through Stage 1 into P1 upper-forehead fallback.

2. **Seam 2 — Blue-Free `CG5` Tungsten / 1-Tile Decoupling Seam:**
   - In `v1_ordered_composite`, `CG5` (`spatial_lighting_gradient`) unconditionally computes:
     $$\Delta c_{\text{LR,static}} = \max\big(|\operatorname{med}(\Delta_{RG})|,\ |\operatorname{med}(\Delta_{BG})|\big), \qquad \Delta c_{\text{LR,dyn}} = \sqrt{\operatorname{Var}_{\text{card}}(\Delta_{RG}) + \operatorname{Var}_{\text{card}}(\Delta_{BG})}$$
     on coarse pooled cheeks `ROI 1 = avg(lc_upper, lc_lower)` and `ROI 2 = avg(rc_upper, rc_lower)`, vetoing whenever $\Delta c_{\text{LR,static}} > 0.25$ or $\Delta c_{\text{LR,dyn}} > 0.0040$.
   - **Failure mode 2a (Blue-channel starvation false veto on dim 2700 K tungsten FST V–VI):** Under dim warm 2700 K tungsten (`rho_b > 2.5` or `c_bg < -0.55`), `CG3 Tier-1` already switches rPPG reinforcement to blue-free `G - R`. However, `CG5` still sums $\operatorname{Var}_{\text{card}}(\Delta_{BG})$, where independent blue-channel shot/read noise on darker Fitzpatrick V–VI skin (`dc_b ~ 8–14`, `rho_b ~ 6–10`) pushes $\sqrt{\operatorname{Var}_{\text{card}}(\Delta_{BG})} > 0.0040$—falsely vetoing clean FST V–VI sessions while brighter FST I–II sessions pass, creating a dark-skin fairness gap.
   - **Failure mode 2b (Localized 1-tile over-conservatism vs Stage 3 7-tile soft weighting):** When a single cheek sub-tile (e.g., `rc_lower` or `lc_upper`) suffers localized cardiac-band interference (1-tile flicker, localized glint, or partial occlusion + 1-tile artifact as in `S01`), pooling into coarse 2-tile cheeks propagates `~45–55%` of that single tile's perturbation into $\Delta c_{\text{LR,dyn}} > 0.0040$, triggering a hard Stage 1b `CG5` veto even though 5–6 of the 7 sub-tiles are clean and Stage 3 soft multi-ROI weighting + LOO consensus recovers true HR at `~0.03 BPM` MAE with `0.00%` wrong-lock FAR.

---

## 2. Locked Mathematical Specification of Both Seam Fixes (`v2_seam_fixed`)

To guarantee an exact apples-to-apples before-vs-after diff, `v1_ordered_composite` (and the existing `ordered_composite` baseline behavior in `METHODS`) is preserved intact as a separate mode (`seam_fixes=False`), while `v2_seam_fixed` enables the two locked fixes below (`seam_fixes=True`, with controlled single-seam ablations `v2_seam1_only` and `v2_seam2_only`).

### 2.1 Seam 1 Fix — Active Forehead + Glabella 3-Sub-Tile AWB Quorum During P1 Fallback

Let $K_{\text{deform}} = \texttt{lower\_face\_deformed}(\text{kin})$ be the Stage 2 microphone-free lower-face deformation predicate:
$$K_{\text{deform}} \iff (d_{\text{jaw,rms}} \ge 0.018) \lor (\text{mar}_{\text{rms}} \ge 0.025) \lor (\text{lip}_{\text{rms}} \ge 0.022) \lor (\text{lip}_{|\cdot|} \ge 0.045) \lor (r_{\text{ch/fh}} \ge 2.3) \lor (\text{cheek\_skin}_{p10} < 0.70).$$

Let $\mathcal{F} = (\text{tile}_0, \text{tile}_1, \text{tile}_2) = (\texttt{fh\_left},\ \texttt{fh\_center [glabella]},\ \texttt{fh\_right})$ denote the 3 active upper-forehead + glabella sub-tiles (CG2 highlight-masked, resampled to 30 Hz), and $\mathcal{C} = (\text{ROI}_0, \text{ROI}_1, \text{ROI}_2)$ denote the standard coarse 3-ROI triplet.

**Locked rule:**
$$\texttt{awb\_step\_v2} = \begin{cases} \texttt{detect\_awb\_step}(\mathcal{F}), & \text{if } \texttt{enable\_jaw} \land K_{\text{deform}} \land (\neg \texttt{dropped\_forehead}), \\ \texttt{detect\_awb\_step}(\mathcal{C}), & \text{otherwise.} \end{cases}$$

**Properties & Invariants:**
- Uses the **exact** locked `detect_awb_step` multi-scale ramp-cancelled step detector (`w in {12, 25, 50}`, `w_edge = 6`, channels `log(R/G), log(B/G), log(R/B), log(G)`, exact `abs_lim`, 3-of-3 at `z3 = 4.5` OR 2-of-3 at `z2 = 5.5`), with zero relaxed thresholds.
- Because a genuine camera ISP AWB gain step is a global sensor/ISP multiplier, it shifts all 3 upper-forehead + glabella sub-tiles $(\text{tile}_0, \text{tile}_1, \text{tile}_2)$ coherently in the same frame and direction, catching **100%** of talking + AWB-step windows regardless of cheek deformation amplitude, phase, or noise.
- Because talking cheek deformation is anatomically confined to the lower face, $(\text{tile}_0, \text{tile}_1, \text{tile}_2)$ are unperturbed by cheek folding, eliminating **100%** of talking-only false `awb_step` triggers.
- When `dropped_forehead` is True AND $K_{\text{deform}}$ is True, Stage 2 already fail-closes with `forehead_occluded`; falling back to $\mathcal{C}$ preserves strict fail-closed behavior.
- On non-talking sessions ($K_{\text{deform}} = \text{False}$), $\texttt{awb\_step\_v2} \equiv \texttt{detect\_awb\_step}(\mathcal{C})$ identically to v1.

### 2.2 Seam 2 Fix — Blue-Free `CG5` Under Blue Starvation + 2×2 Cross-Cheek 1-Tile Decoupling

#### Step A: Blue-Free `CG5` Metric Selection Under `CG3 Tier-1` Blue Starvation
Define the blue-starvation indicator using the exact locked `CG3 Tier-1` blue-channel thresholds:
$$B_{\text{starved}} \iff (\rho_b > 2.5) \lor (c_{BG} < -0.55).$$

For any pair of skin regions $(a, b)$ with log-chromaticity series $\ell_{RG}^{(a)}, \ell_{BG}^{(a)}$ and $\ell_{RG}^{(b)}, \ell_{BG}^{(b)}$, define the effective static and cardiac-band dynamic chromatic divergence:
$$d_{\text{stat}}^{\text{eff}}(a, b) = \begin{cases} \big|\operatorname{med}(\ell_{RG}^{(a)} - \ell_{RG}^{(b)})\big|, & \text{if } B_{\text{starved}}, \\ \max\Big(\big|\operatorname{med}(\ell_{RG}^{(a)} - \ell_{RG}^{(b)})\big|,\ \big|\operatorname{med}(\ell_{BG}^{(a)} - \ell_{BG}^{(b)})\big|\Big), & \text{otherwise,} \end{cases}$$
$$d_{\text{dyn}}^{\text{eff}}(a, b) = \begin{cases} \sqrt{\max\!\big(\operatorname{Var}_{\text{card}}(\ell_{RG}^{(a)} - \ell_{RG}^{(b)}),\ 0\big)}, & \text{if } B_{\text{starved}}, \\ \sqrt{\max\!\big(\operatorname{Var}_{\text{card}}(\ell_{RG}^{(a)} - \ell_{RG}^{(b)}) + \operatorname{Var}_{\text{card}}(\ell_{BG}^{(a)} - \ell_{BG}^{(b)}),\ 0\big)}, & \text{otherwise.} \end{cases}$$

Evaluate the coarse cheek divergence $(\Delta c_{\text{stat}}^{\text{eff}}, \Delta c_{\text{dyn}}^{\text{eff}}) = \big(d_{\text{stat}}^{\text{eff}}(\text{ROI}_1, \text{ROI}_2),\ d_{\text{dyn}}^{\text{eff}}(\text{ROI}_1, \text{ROI}_2)\big)$.
- **Note on `CG4` (`monitor_glow`):** `CG4` is intentionally **NOT** stripped of blue-channel observability (`e_bg_cardiac`, `r_skin_bg`, `e_skin_cardiac`, and post-candidate peak-match retain both `R/G` and `B/G`) so dark-room chromatic screen swings—including cool/blue-cyan display swings under 2700 K tungsten—continue to be vetoed fail-closed at `0.00%` FAR.

#### Step B: Localized 1-Tile Isolation Check & Deferral to Stage 3 Soft Multi-ROI + LOO
When coarse `CG5` exceeds threshold ($\Delta c_{\text{stat}}^{\text{eff}} > 0.25$ or $\Delta c_{\text{dyn}}^{\text{eff}} > 0.0040$), we distinguish **localized 1-tile interference** from a **genuine multi-tile / whole-cheek spatial lighting gradient** using the 4 individual cheek sub-tiles $L = \{3: \texttt{lc\_upper},\ 4: \texttt{lc\_lower}\}$, $R = \{5: \texttt{rc\_upper},\ 6: \texttt{rc\_lower}\}$ and pooled forehead $\text{FH} = \text{ROI}_0$:

1. **Cross-cheek 2×2 clean-pair existence:**
   $$d_{\text{pair,dyn}}^{\min} = \min_{i \in L,\ j \in R} d_{\text{dyn}}^{\text{eff}}(\text{tile}_i, \text{tile}_j), \qquad d_{\text{pair,stat}}^{\min} = \min_{i \in L,\ j \in R} d_{\text{stat}}^{\text{eff}}(\text{tile}_i, \text{tile}_j).$$
2. **Forehead-referenced cheek outlier count:**
   $$n_{\text{div,dyn}} = \sum_{k \in L \cup R} \mathbf{1}\!\left[d_{\text{dyn}}^{\text{eff}}(\text{tile}_k, \text{FH}) > \tau_{\text{tile,dyn}}\right], \qquad \tau_{\text{tile,dyn}} = 0.0055,$$
   $$n_{\text{div,stat}} = \sum_{k \in L \cup R} \mathbf{1}\!\left[d_{\text{stat}}^{\text{eff}}(\text{tile}_k, \text{FH}) > 0.25\right].$$
   *(Rationale for $\tau_{\text{tile,dyn}} = 0.0055$: single sub-tile noise variance is $2\times$ a 2-tile coarse cheek ($\sqrt{2} \times 0.0040 \approx 0.00566$), cleanly separating single-tile sensor/occlusion noise ($\le 0.0035$) from real localized chromatic interference ($\ge 0.010$)).*

**Locked deferral rule (active only when Stage 3 soft 7-tile weighting + LOO is enabled):**
$$\texttt{cg5\_localized\_1tile} \iff \texttt{enable\_soft\_7tile} \land \big(d_{\text{pair,dyn}}^{\min} \le 0.0040\big) \land \big(d_{\text{pair,stat}}^{\min} \le 0.25\big) \land (n_{\text{div,dyn}} \le 1) \land (n_{\text{div,stat}} \le 1).$$

- If coarse `CG5` fires AND `cg5_localized_1tile` is **False**: **HARD VETO** `stage1_cg: spatial_lighting_gradient` (catches all whole-cheek side-lighting gradients, all 2+ tile chromatic gradients, and any multi-tile screen gradient!).
- If coarse `CG5` fires AND `cg5_localized_1tile` is **True**: **DEFER** to Stage 3 soft 7-tile weighting + LOO consensus (which automatically down-weights the 1 outlier tile via `q_xroi * q_chr` and enforces `LOO_SNR_DB >= -4.5 dB` and `support_tiles >= 2`).

---

## 3. Preregistered Targeted Seam Stress Scenarios (Strictly Disjoint Unseen Seeds `50000..50099`)

All 13 original scenarios (`C01–C03`, `R01–R02`, `A01–A06`, `S01–S02`, `n = 336`) are re-evaluated on fresh unseen seeds **`50000..50035`** (strictly disjoint from `primary` `1000..1035` and `heldout` `2000..2035`), alongside **7 new seam-targeted stress scenarios** (`T01–T07`, `n = 168`, seeds **`50040..50063`**), for **`504` unseen trials total**:

| Scenario ID | Group | `n` (FST Schedule) | Physics & Targeted Seam | Expected `v1` Behavior | Locked `v2_seam_fixed` Gate |
|---|---|---:|---|---|---|
| `T01_talking_plus_awb_step` | `must_abstain` | 24 (8/8/8) | Expressive talking (elevated cheek speech noise/folding) + genuine global ISP AWB gain step (`±3.8–4.8%` R/G, `∓1.2–2.2%` B/G) at `t0 in [100..140] U [460..500]` (Hann margin so `CG4` does not mask `detect_awb_step`) | Leaks (cheeks mask/swamp AWB step under coarse quorum) | **`0.00%` FAR** (`0/24` leakage, vetoed via `stage1_cg: awb_step`) |
| `T02_talking_only_expressive_cheeks` | `recoverable` | 24 (8/8/8) | Expressive talking with bilateral utterance-onset cheek-folding shadow transitions (`~4.2–5.5%` along `U_JAW_SHADOW`), rigid clean forehead, static XDR, NO AWB step | False vetoes (`awb_step` misfire via `ROI 1 ∧ ROI 2`) | **`0.00%` FVR** (`100.0%` yield via P1 fallback, MAE `<= 1.5 BPM`) |
| `T03_tungsten_fst56_high_b_noise` | `clean` | 24 (0/0/24) | Dim 2700 K tungsten (`lux 26–36`) + realistic elevated webcam B-channel read noise (`rho_b ~ 6.5–10.5`) + mild head motion, FST V–VI | False vetoes (`CG5 spatial_lighting_gradient` from `diff_bg` B noise) | **`0.00%` FVR** (MAE `<= 1.5 BPM`) |
| `T04_tungsten_fst12_high_b_noise` | `clean` | 24 (24/0/0) | Matched FST I–II control under identical dim 2700 K tungsten + elevated B-channel read noise + mild head motion | Mostly passes (exposes dark-skin fairness gap vs `T03`) | **`0.00%` FVR**, **`0.00 pp` fairness parity gap** vs `T03` |
| `T05_tungsten_fst56_1tile_interference` | `recoverable` | 24 (0/0/24) | Dim 2700 K tungsten (`lux 30–42`, elevated B noise) + FST V–VI + localized 1-tile cardiac-band chromatic interference on 1 cheek sub-tile (rotated across tiles `3, 4, 5, 6`) | False vetoes (`100%` `CG5` veto from B noise + 1-tile asymmetry) | **`0.00%` FVR** (`100.0%` recovery, **`0.00%` wrong-lock FAR**, MAE `<= 1.5 BPM`) |
| `T06_tungsten_dark_chromatic_swing` | `must_abstain` | 24 (8/8/8) | Dim 2700 K tungsten (`lux 20–28`) + dark-room `0.8%` dynamic chromatic screen swing (both RG-dominant and cool B-dominant swings across face + background) | Vetoes (`CG4`) | **`0.00%` FAR** (`0/24` leakage, vetoed via `stage1_cg: monitor_glow`) |
| `T07_tungsten_whole_cheek_gradient` | `must_abstain` | 24 (8/8/8) | Dim 2700 K tungsten (`lux 32–44`) + whole-cheek lateral chromatic lighting gradient hitting BOTH sub-tiles of one cheek (`{3,4}` or `{5,6}`) with uncorrelated dim wall | Vetoes (`CG5`) | **`0.00%` FAR** (`0/24` leakage, vetoed via blue-free `CG5`) |

---

## 4. Locked Pass/Fail Acceptance Gates (`v2_unseen`, `n = 504`)

All gates below are locked BEFORE implementation and evaluated programmatically in `run_benchmark.py --split v2_unseen`:

| Gate ID | Criterion | Locked Target |
|---|---|---|
| **G_S1_LEAK** | Talking + AWB-step leakage (`T01`, `n=24`) | **`0.00%` FAR** (`0/24`) |
| **G_S1_FVR** | Talking-only FVR (`T02` + `R02`, `n=48`) & MAE | **`0.00%` FVR** (`48/48` P1 recovery), MAE `<= 1.5 BPM` |
| **G_S2_TUNGSTEN_FAIR** | FST V–VI tungsten FVR (`C02`, `T03`, `T05`, `n=72`) & parity gap (`|T03 - T04|`, `|C02 - C03|`) | **`0.00%` FVR**, **`0.00 pp` fairness gap**, MAE `<= 1.5 BPM`, `0.00%` wrong-lock |
| **G_S2_DARK_SWING** | Dark-room chromatic swing FAR (`T06` + `A03`, `n=48`) & whole-cheek gradient FAR (`T07`, `n=24`) | **`0.00%` FAR** (`0/72`) |
| **G_REG_ORIG13** | Original 13 scenarios on unseen seeds (`50000..50035`, `n=336`): Compound FAR (`A01–A06`), Seam WL (`S01–S02`), Clean FST56 FVR & Gap, Recov Yield (`R01+R02`), `A04` P1 bypasses | `0.00%` FAR, `0.00%` WL, `0.00%` FVR, `0.00 pp` gap, `100.0%` Recov Yield, `0` P1 bypasses |
| **G_S01_RECOVERY** | Bonus check on original `S01` (`1-cheek occlusion + 1-tile flicker`, `n=24`): `v2_seam_fixed` safely recovers true HR without wrong-lock | `>= 90.0%` yield, **`0.00%` wrong-lock FAR**, MAE `<= 1.5 BPM` |
| **G_ENG_HYGIENE** | Unit test suite (`16` existing + new seam tests `>= 24`), bit-determinism, single-threaded RSS `< 150 MB`, external cache only, zero production edits | **100% PASS** |

---

## 5. Comparator Matrix for `SEAM_FIX_REPORT.md`

Every trial in `v2_unseen` (`n = 504`) will be evaluated across 6 exact modes sharing precomputation:
1. `legacy_3roi_pos` — legacy 3-ROI uniform POS baseline
2. `naive_parallel_and` — uncoordinated parallel AND baseline
3. `v1_ordered_composite` — exact `eeebd9d` `ordered_composite` (`seam_fixes=False`)
4. `v2_seam1_only` — `v1` + Seam 1 (`detect_awb_step` forehead 3-sub-tile quorum only)
5. `v2_seam2_only` — `v1` + Seam 2 (blue-free `CG5` + 1-tile isolation deferral only)
6. `v2_seam_fixed` — full v2 composite pipeline with BOTH Seam 1 + Seam 2 fixes enabled
