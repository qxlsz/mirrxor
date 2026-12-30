# Bilingual Review: Talking, Jaw-Motion, and Desk-Activity rPPG Artifact Suppression

> **Status:** Preregistration locked before literature search (2026-12-29).  
> **Scope:** Pure bilingual (English & Chinese) literature and engineering review supporting MirrXor's passive hands-free desk-work heart-rate estimation (*"while I'm working, you should be able to see my face and guess my heart rate... it doesn't matter if the user is paying attention or not"*). No production code edits; no heavy local compute.

---

## 0. Engineering Baseline in MirrXor

Before reviewing external evidence, we anchor our hypotheses to MirrXor's current on-device pipeline (`macpulse/stream.py`, `macpulse/features.py`, `README.md`):

- **Privacy & sensor contract:** Camera-only, in-memory processing, **no microphone access**, no video recording, and no "hold still" prompts. Any talking, smiling, chewing, sipping, or head-turn detector must therefore be **purely visual**.
- **Current ROI extraction (`macpulse/stream.py`):** OpenCV Haar frontal face cascade (`haarcascade_frontalface_default.xml`, re-detected every `0.24 s`, EMA-smoothed `0.88 * prev + 0.12 * new`) yielding three fixed bounding-box-relative rectangles:
  - Forehead: `x ∈ [0.28, 0.72]`, `y ∈ [0.13, 0.30]`
  - Left cheek: `x ∈ [0.15, 0.41]`, `y ∈ [0.55, 0.72]`
  - Right cheek: `x ∈ [0.59, 0.85]`, `y ∈ [0.55, 0.72]`
- **Current signal & abstention path (`macpulse/features.py`):** 20 s windows resampled to 30 Hz (`42–180 BPM` = `0.70–3.00 Hz`), pooled POS (`pos(x.mean(1))`), per-ROI POS and CHROM, a 35-feature linear ranker, and fail-closed quality gates (`motion` only when box shifts `> 0.35 * box_width`, `gap > 0.55 s`, `color_jump`, `awb_step`, `spatial_correlation` `common ∈ [0.45, 0.90]`, `phase >= 0.4`, `support`, `pos_disagreement`, `weak_consensus`, `weak_peak`, `competing_peak`).
- **Baseline structural vulnerability:** The bilateral cheek boxes extend to `y = 0.72`, overlapping zygomatic/buccinator/nasolabial skin that deforms during speech, smiling, and chewing. Moreover, because pooled POS averages all three ROIs equally and `phase`/`common`/`quality` require cross-ROI agreement, MirrXor currently has **no upper-forehead-only fallback** when the lower face deforms, and **no explicit jaw/mouth oscillation veto** if bilateral rhythmic chewing/speech (1–3 Hz) produces phase-coherent specular/shadow modulation across ROIs.

---

## 1. Preregistered Research Protocol (Locked Prior to Search)

### 1.1 Research Questions

- **RQ1 (Desk-Activity Error Inflation):** Across bilingual English and Chinese rPPG benchmarks with ground-truth PPG/ECG (including VIPL-HR talking/head-movement scenarios, UBFC-PHYS speech tasks, MMPD talking/exercise subsets, PURE talking/head-motion tasks, and Chinese non-rigid facial expression/talking rPPG studies), what is the quantitative error inflation ($\Delta\text{MAE}$, $\Delta\text{RMSE}$, Pearson $r$ drop) during **speaking/video calls**, **smiling/facial expressions**, **chewing/sipping**, and **frequent desk head turns** relative to silent seated rest?
- **RQ2 (Forehead-vs-Cheek Motion Separation & Upper-Forehead Fallback):** How strongly does non-rigid motion decouple anatomically between the upper face (glabella / upper forehead) and lower face (cheeks / jaw / perioral region) during speech, smiling, and chewing? Does switching to an **upper-forehead-only fallback** (dynamically excluding deforming cheeks/mouth when jaw landmarks deform) recover usable pulse accuracy during calls, or do forehead-specific confounds (frontalis/eyebrow raising during expressive speech, hair bangs, specular glare, smaller pixel area/perfusion) cap recovery?
- **RQ3 (Lightweight Algorithmic & ROI Suppression Strategies):** Among lightweight, real-time CPU/browser-viable methods (chrominance/projection baselines POS, CHROM, PBV, OMIT, LGI; landmark-anchored ROI exclusion/sub-patch quality weighting; optical-flow or landmark-velocity adaptive noise cancellation such as NLMS/RLS; spectral/blind-source separation ICA/PCA/SSA; lightweight temporal/spatial networks), which techniques demonstrably suppress non-rigid talking/expression artifacts on standard benchmarks without requiring heavy GPU video transformers?
- **RQ4 (Hard Physical & Aliasing Limits Requiring Fail-Closed Abstention):** Under what kinematic and spectral conditions do desk activities—specifically **rhythmic chewing/mastication (1.0–2.5 Hz)**, **syllabic/prosodic speech modulation and jaw oscillation (1–3 Hz fundamental or subharmonics)**, **laughing/head-bobbing**, **rapid yaw/pitch head turns**, and **hand/cup occlusion during sipping**—alias directly into the cardiac band (`0.70–3.00 Hz` / `42–180 BPM`) and defeat both chrominance orthogonality and forehead-only fallback, thereby strictly mandating fail-closed abstention?
- **RQ5 (Microphone-Free Detection & Integration Contract):** Which visual-only kinematic cues (e.g., mouth aspect ratio / MAR, jaw-to-interocular distance ratio, cheek-vs-forehead optical-flow divergence, facial Action Units AU12/AU25/AU26, landmark 3D head-pose angular velocity) reliably separate recoverable mild-speech windows from mandatory-abstention windows without audio capture?

### 1.2 Inclusion & Exclusion Criteria

**Include:**
1. Peer-reviewed English and Chinese journal articles, major computer vision / biomedical engineering / signal processing conference papers (CVPR, ICCV, ECCV, IEEE TBME, IEEE TIP, IEEE TIFS, IEEE JBHI, Sensors, Biomedical Optics Express, Optics Express, 电子学报, 计算机学报, 自动化学报, 中国图象图形学报, 生物医学工程学杂志, 仪器仪表学报, 光学学报, etc.), and authoritative benchmark dataset papers with live-verifiable primary URLs or DOIs.
2. Studies evaluating camera-based rPPG / iPPG heart-rate estimation against contact reference PPG or ECG under at least one target desk-activity disturbance: **talking/speech**, **facial expressions (smiling/frowning/micro-expressions)**, **chewing/drinking/occlusion**, or **rigid/non-rigid head movement**.
3. Studies reporting quantitative HR accuracy metrics (MAE, RMSE, SD, Pearson $r$, SNR, or coverage/abstention trade-offs) and/or anatomical ROI comparisons (forehead vs. cheeks vs. full-face vs. multi-patch adaptive weighting).

**Exclude:**
1. Unverified secondary blog posts, press releases, or papers whose primary text/abstract/tables cannot be verified via live sources.
2. Studies relying exclusively on contact sensors, radar, thermal/NIR-only cameras without RGB comparison (unless cited strictly for physiological/kinematic rates such as human mastication frequency).
3. Audio-assisted talking-artifact suppression requiring a live microphone (may be noted as out-of-scope contrast only; cannot inform MirrXor's microphone-free design).
4. Pure synthetic-only results with no human subject validation (except analytical signal-processing proofs of specular/motion-aliasing geometry).

### 1.3 Preregistered Hypotheses (Forehead-vs-Cheek Motion Separation & Aliasing)

- **H1 (Asymmetric Error Inflation by Activity Class):** Error inflation relative to silent rest will follow an ordered hierarchy: $\text{silent rest} < \text{steady slow speech (forehead visible)} \approx \text{mild static smile} < \text{expressive/animated speech \& frequent head turns} < \text{rhythmic chewing / rapid head rotation / sipping occlusion}$, with full-face or fixed-cheek ROIs degrading by $\ge 2\times$–$4\times$ MAE during talking/speech tasks compared to rest.
- **H2a (Anatomical Decoupling in Speech):** During conversational speech with neutral/moderate upper-face affect, non-rigid tissue deformation and illumination-normal changes concentrate heavily in the mandible, perioral, nasolabial, and lower-cheek regions, leaving the upper forehead (above eyebrows, excluding hairline) comparatively rigid.
- **H2b (Upper-Forehead-Only Fallback Recovery):** Dynamically dropping lower-face/cheek ROIs and falling back to an upper-forehead-only ROI (anchored via facial landmarks rather than a jittering Haar box) will recover substantial accuracy over full-face/fixed-cheek ROIs during talking, **provided** that (i) forehead skin is unobstructed (no heavy bangs/glasses glare), (ii) eyebrow/frontalis wrinkling (AU1/AU2/AU4) is low, and (iii) rigid head pitch/yaw motion remains small.
- **H2c (Forehead Perfusion & Area Penalty):** During *silent rest*, forehead-only ROI will exhibit slightly lower pulse SNR and marginally higher MAE than multi-ROI forehead+cheeks fusion (due to smaller pixel area and slightly lower superficial microvascular density than malar cheeks); therefore, forehead-only should be a **conditional fallback or soft-downweighting mode**, not the unconditional default at rest.
- **H3 (Algorithmic Suppression Ceiling):** Chrominance-based linear projections (POS, CHROM, PBV, OMIT) suppress intensity-only specular/rigid translation artifacts better than raw Green/ICA, **but fail on non-rigid skin-normal rotation and shadow-boundary motion** (where the distortion vector is no longer purely proportional to the DC illumination vector or specular reflection vector), requiring spatial ROI pruning/weighting and/or landmark-guided motion-reference subtraction.
- **H4 (In-Band Rhythmic Aliasing Hard Limit):** Rhythmic chewing (typically `1.0–2.2 Hz`, i.e., `60–132 BPM`) and sustained rhythmic jaw/head motion or vigorous speech bursts whose mechanical energy falls inside `0.70–3.00 Hz` (`42–180 BPM`) induce broadband and harmonic optical modulation across **both cheeks and forehead** (via mandible-driven skull/scalp recoil, temporal muscle/temporalis contraction extending to the lateral forehead, and global camera-frame/face-box coupling). When the visual jaw/head kinematic spectrum overlaps the proposed cardiac peak (within $\pm 0.15\text{ Hz}$ / $\pm 9\text{ BPM}$ or its harmonics), purely linear rPPG projection cannot reliably disambiguate cardiac pulse from mechanical aliasing and **must trigger fail-closed abstention**.
- **H5 (Haar-Box Coupling Failure):** Fixed bounding-box ROIs (such as MirrXor's current Haar box) suffer secondary coupling during talking/chewing because jaw opening alters face aspect ratio and shifts the bounding box vertically, injecting jaw motion into the *forehead* box even when the forehead skin itself is stationary. Landmark-anchored ROI tracking is therefore a prerequisite for forehead-vs-cheek separation.

### 1.4 Preregistered Go / Conditional-Go / No-Go Suppression Gates

Every candidate suppression strategy and operating regime reviewed in Section 4 will be judged against these pre-committed engineering gates for MirrXor's passive desk-work mode:

| Decision Gate | Criterion (Operational & Quantitative Thresholds) | Action for MirrXor |
|---|---|---|
| **GO (Deployable Passive Mode)** | Verified literature/benchmark evidence shows: (1) MAE $\le 3.0\text{ BPM}$ (or within $+1.5\text{ BPM}$ of silent-rest baseline) and $r \ge 0.85$ under the target desk activity; (2) lightweight CPU/on-device runtime (no heavy GPU video backbone, microphone-free); (3) low false-lock rate under in-band mechanical interference (no systematic locking onto jaw/head oscillation frequency). | Adopt as default active estimation strategy (e.g., landmark-anchored multi-ROI adaptive weighting during rest and micro-expressions). |
| **CONDITIONAL-GO (Degraded Fallback + Strict Guardrails)** | Verified evidence shows: (1) MAE in $(3.0, 6.0]\text{ BPM}$ (or $+1.5$ to $+4.0\text{ BPM}$ inflation over rest) when cheeks are excluded and forehead-only or motion-compensated ROI is used; (2) requires explicit visual prerequisites—landmark anchoring (not Haar box), forehead visibility/unobstructed skin, low eyebrow/frontalis deformation, low head angular velocity, and active jaw-frequency cross-check against the proposed BPM peak. | Allow estimation **only** when all visual guardrails pass (e.g., upper-forehead-only fallback during mild/moderate seated Zoom speech); otherwise fall through to fail-closed abstention and preserve MirrXor's stale-reading aging behavior without inventing a fresh reading. |
| **NO-GO (Mandatory Fail-Closed Abstention)** | Verified evidence shows: (1) MAE $> 6.0\text{ BPM}$ or $r < 0.70$, **OR** (2) mechanical kinematic spectrum (jaw/mouth/chewing/head-nodding) exhibits concentrated power within `0.70–3.00 Hz` (`42–180 BPM`) overlapping the candidate HR peak or its 2× harmonic, **OR** (3) sustained rigid head rotation (large yaw/pitch causing cheek/forehead foreshortening or detector dropout), **OR** (4) hand/cup/hair occlusion of forehead + cheeks, **OR** (5) method requires microphone audio or heavy server-class GPU inference. | **Strict fail-closed abstention** (withhold fresh BPM, emit explicit visual rejection reason such as `jaw_motion_aliasing`, `active_chewing`, `head_turn`, `forehead_occluded`, rather than outputting a corrupted cardiac estimate). |

### 1.5 Preregistered Bilingual Search Strategy

After committing and pushing this preregistration, searches will be executed across English and Chinese sources covering:
1. **Benchmarks & Protocols:** VIPL-HR (v1/v2 talking & head-movement scenarios), UBFC-PHYS (T2 speech/talking stress task vs T1 rest), MMPD (talking & exercise subsets), PURE (talking, small/medium head rotation, slow/fast translation), COHFACE / LGI-PPGI / MAHNOB-HCI / Face2PPG / BUAA-MIHR / MR-NIRP / VicarPPG-2.
2. **ROI Separation & Forehead Fallback:** Forehead vs. cheek rPPG SNR and speech robustness; MediaPipe/landmark-guided ROI selection; non-rigid motion adaptive ROI weighting; frontalis/temporalis motion artifacts during chewing and speaking.
3. **Lightweight Motion-Artifact Suppression:** POS, CHROM, PBV, OMIT, LGI, adaptive multi-patch/superpixel/grid rPPG, optical-flow / landmark motion-reference adaptive filtering (RLS/NLMS/ANC), ICA/PCA/EEMD/VMD/SSA.
4. **Chinese-Language & Chinese-Team Literature:** 非刚性运动 (non-rigid motion), 说话/讲话 (talking/speaking), 面部表情 (facial expression), 咀嚼 (chewing/mastication), 头部运动 (head motion), 远程光电容积描记 (rPPG) / 成像式光电容积描记 (iPPG), 额头/脸颊 ROI 选择 (forehead/cheek ROI selection), 运动伪影抑制 (motion artifact suppression).

---

*Preregistration complete. Literature retrieval and quantitative synthesis will be appended in subsequent commits on `qxlsz/sprint-talking-artifact-rppg`.*
