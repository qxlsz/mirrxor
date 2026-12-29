# Skin tone and illumination evaluation for consumer laptop camera rPPG

**MirrXor sprint 01 · trial 3/200.** Research synthesis, paired measurement protocol, measurable confound specification, decisive test design, and runnable synthetic optical-physics verification for consumer laptop webcam photoplethysmography (rPPG). All artifacts are scoped to `experiments/skin-light/` with zero participant data, zero camera capture, zero downloaded datasets or weights, and zero edits outside this directory.

## Executive verdict

- **Closest baseline.** Unsupervised **POS** ([Wang et al., 2017](https://doi.org/10.1109/TBME.2016.2609282), matching [mirror.py](../../mirror.py) and [browser/site/signal.js](../../browser/site/signal.js)) alongside **CHROM** ([de Haan & Jeanne, 2013](https://doi.org/10.1109/TBME.2013.2266196)) for signal processing, and **MMPD** ([Tang et al., 2023](https://arxiv.org/abs/2302.03840)), **VitalVideos** ([Toye, 2023–2025](https://arxiv.org/abs/2306.11891); [Tang et al., 2024](https://arxiv.org/abs/2404.05003)), [Nowara et al. (2020)](https://openaccess.thecvf.com/content_CVPRW_2020/papers/w41/Nowara_A_Meta-Analysis_of_the_Impact_of_Skin_Tone_and_Gender_on_Non-Contact_Photoplethysmography_Measurements_CVPRW_2020_paper.pdf), and [Dasari et al. (2021)](https://doi.org/10.1038/s41746-021-00462-z) as empirical skin-tone and lighting benchmarks.
- **Decisive test.** A **paired within-person 5-condition illumination crossover** nested inside **3 objective pigmentation strata** (Monk Skin Tone 1–3, 4–7, and 8–10 with ≥50% of MST 8–10 at forehead $\text{ITA}^\circ \le -50^\circ$, ≥30 evaluable people per stratum = ≥90 total, aligned with the [FDA January 2025 draft guidance](https://www.federalregister.gov/d/2024-31540)), scored simultaneously on **participant-macro MAE**, **scorable coverage parity**, and **confident failure rate** (`|error| > 10 BPM` on accepted windows). Machine-readable specification: [protocol.json](protocol.json).
- **Synthetic audit findings ([sim_skin_light.py](sim_skin_light.py), [results.json](results.json); background telemetry follow-up [bg_telemetry.py](bg_telemetry.py), [bg_telemetry_results.json](bg_telemetry_results.json)).**
  1. **Optical SNR gap persists under clean lighting, and inverse-gamma alone does not fix it.** Under simulated 300 lux diffuse light with fixed 8-bit sRGB exposure, MirrXor POS reaches 100% coverage and 0.26–0.27 BPM MAE on `mst_1_3` and `mst_4_7`, but drops to **50.0% coverage** and **12.70 BPM MAE** (4/12 accepted windows >10 BPM) on `mst_8_10`. Inverse-sRGB linearization before POS produces **0.00 BPM** change on `diffuse_300lux` because the dominant bottleneck is reduced diffuse pulsatile SNR relative to constant specular glare and 8-bit/sensor noise.
  2. **`mirror.py`'s existing motion gate misses smooth laptop illumination confounds.** Mixed-spectrum 120 Hz LED flicker at 29.6 fps UVC droop aliases to **1.60 Hz (96.0 BPM)** with `max_p95_frame_diff_dn = 2.25 DN` (below `mirror.py`'s `5.0 DN` cutoff), causing **41.7% confident >10 BPM failures** on accepted `mst_8_10` POS windows. Smooth 1.15 Hz (69 BPM) display brightness modulation (`max_p95_frame_diff_dn = 1.25 DN`) causes **19/72 confident >10 BPM failures** for CHROM (10/24 on `mst_8_10`) and a **58.3 pp coverage gap** for POS.
  3. **Existing `bench/score.py` hides intersectional stress failures.** Validated against unmodified [bench/score.py](../../bench/score.py), `mirrxor-bench/1` currently computes `subgroups` **only at the baseline condition** and reports `mae_gap` without `coverage_gap`. In simulated `mixed_flicker`, aggregate POS MAE appears moderate (**4.91 BPM**, 83.3% coverage) while completely masking a **23.05 BPM MAE** and **50.0 pp coverage deficit** on `mst_8_10`.
  4. **Reference-free multi-patch background telemetry beats both existing motion guards and blunt face-only gating, with an explicit ±4 BPM coincident-frequency blind zone ([bg_telemetry.py](bg_telemetry.py), [bg_telemetry_results.json](bg_telemetry_results.json)).** Across 17 synthetic scenarios (15 people × 2 windows, 450 `mirrxor-bench/1` pulse records + 60 zero-pulse mannequin decoys), phase-tolerant mirror-Hilbert background orthogonalization (`pos_bg_cancel`) loses **0/45 (0.0%)** true positives on clean 24/30 fps baselines and **0/54 (0.0%)** on benign out-of-band/single-side-distractor scenes (vs **22.2%** lost TPs for Trial 3's face-only broadband guard and **9.3%** extra lost TPs for `browser/site/app.js`). On in-band non-coincident LED/PWM/VFR-chirp/display confounds (`n = 210`), `pos_bg_cancel` cuts silent >10 BPM failures by **97.1%** (**34 → 1**), lowers MAE from **8.55 → 0.49 BPM**, and yields a **+13 net true positive gain** (+21 recovered vs 8 lost), while cutting zero-pulse decoy false positives from **68.3% (41/60)** to **3.3% (2/60)**. However, within **±4 BPM** of a coincident illumination peak it must abstain (unidentifiable in a 20 s window), and when display light illuminates the face with ≤2% background spill (`display_face_only_limit`), pure background telemetry is blind.
- **Recommendation.** Do **not** rely on accepted-only aggregate MAE, Fitzpatrick self-report alone, or webcam-inferred skin color. Prioritize (1) reference-free capture & ROI confound telemetry (exposure floor, highlight pixel masking rather than whole-window rejection, and luma/chroma temporal modulation gates), (2) extending `bench` scoring in a follow-up PR to emit per-condition subgroup `mae_gap`, `coverage_gap`, and `confident_failure_rate`, and (3) locking the paired within-person illumination crossover protocol before any multi-person laptop capture or fairness claim.

---

## 1. Closest public primary baselines

No single open, commercially cleared laptop-webcam dataset pairs objective spectrophotometric skin pigmentation ($\text{ITA}^\circ$), calibrated facial illuminance/flicker telemetry, locked-vs-unlocked UVC ISP states, and synchronized ECG across balanced skin tones. The closest public primary baselines split into **signal-processing algorithms**, **empirical bias audits**, **multi-domain video datasets**, and **regulatory pigmentation standards**:

| Category | Baseline | Primary source | What it establishes | Gap for MirrXor laptop evaluation |
|---|---|---|---|---|
| **Primary signal baseline** | **POS** (Plane-Orthogonal-to-Skin) | [Wang et al., IEEE TBME 2017](https://doi.org/10.1109/TBME.2016.2609282) | Projects temporally normalized RGB orthogonal to specular reflection; already MirrXor's exact v0.1/v0.2/browser baseline (`L = 48` frames at 30 Hz). | Assumes linear RGB, achromatic uniform illumination $I(t)$, and sufficient diffuse AC/DC; fails silently under chromatic flicker, specular clipping, and dark-skin/low-lux quantization floor. |
| **Secondary signal baseline** | **CHROM** & **PBV** | [de Haan & Jeanne, IEEE TBME 2013](https://doi.org/10.1109/TBME.2013.2266196); [de Haan & van Leest, Physiol. Meas. 2014](https://doi.org/10.1088/0967-3334/35/9/1913) | Chrominance projection (`3R-2G`, `1.5R+G-1.5B`) and fixed blood-volume pulse vector signature (`PBV`) improve motion robustness over ICA/Green. | Fixed white-skin standardized tone assumption in CHROM degrades under shifted illuminant color temperature and darker pigmentation; vulnerable to chromatic display swings. |
| **Skin-tone meta-analysis** | **Nowara et al. meta-analysis** | [Nowara, McDuff & Veeraraghavan, CVPRW 2020](https://openaccess.thecvf.com/content_CVPRW_2020/papers/w41/Nowara_A_Meta-Analysis_of_the_Impact_of_Skin_Tone_and_Gender_on_Non-Contact_Photoplethysmography_Measurements_CVPRW_2020_paper.pdf) | Across multiple datasets and supervised/unsupervised iPPG methods, SNR drops and MAE/RMSE rise markedly on Fitzpatrick types V–VI due to epidermal melanin absorption. | Uses legacy Fitzpatrick groups and heterogeneous studio/lab cameras rather than controlled paired laptop lighting sweeps. |
| **Field demographic audit** | **Dasari et al. bias evaluation** | [Dasari et al., npj Digital Medicine 2021](https://doi.org/10.1038/s41746-021-00462-z) | Evaluates CHROM, POS, DeepPhys, and related rPPG estimators in real-world settings across India and Sierra Leone against FDA-cleared contact references; finds low mean HR bias (~2% / ~1 BPM) but high pulse-rate variability uncertainty (~15% / ~11 BPM) driven by ambient lighting and skin tone SNR limits. | Outdoor/field camera environments do not isolate laptop UVC AE/AWB pumping, display reflection, or AC flicker aliasing. |
| **Physics-driven skin-tone rPPG** | **Diverse R-PPG (VITAL)** & **Style Transfer** | [Chari et al., arXiv:2010.12769](https://arxiv.org/abs/2010.12769); [Ba et al., IEEE ICCP 2022](https://doi.org/10.1109/ICCP54855.2022.9887649) | Explicit melanin/imaging-physics modeling and bio-realistic skin-tone augmentation target error reductions on darker skin tones under variable lighting and shadows. | VITAL / augmentation pipelines are academic research releases without verified open commercial weight rights. |
| **Multi-domain lighting × tone dataset** | **MMPD** | [Tang et al., arXiv:2302.03840](https://arxiv.org/abs/2302.03840) | 33 subjects, 11 hours, smartphone 30 fps, Fitzpatrick 3–6 across **4 lighting conditions** (LED-low, LED-high, incandescent, natural) + motion/exercise/glasses/makeup labels. | Smartphone capture (not laptop webcam), Fitzpatrick labels without spectrophotometer $\text{ITA}^\circ$, no measured lux/flicker logs, academic EULA only (per [research/scout.md](../../research/scout.md)). |
| **Large multi-region rPPG cohort** | **VitalVideos-Europe / Worldwide** | [Toye, arXiv:2306.11891](https://arxiv.org/abs/2306.11891); [Tang et al., PhysioCHI 2024](https://arxiv.org/abs/2404.05003) | 850 European subjects expanding to ~7,000 worldwide participants across Western Europe, South Asia, and West Africa with broad skin-tone and real-world lighting diversity. | Academic applications restricted/suspended (per [docs/paired-data.md](../../docs/paired-data.md)); cross-sectional sites can still co-vary illumination and camera hardware with geography. |
| **Camera exposure & compression controls** | **Skin-AE / Optimize-at-Capture / Codec studies** | [Yi et al., EMBC 2024](https://doi.org/10.1109/EMBC53108.2024.10781984); [Wang et al., arXiv:2605.04397](https://arxiv.org/abs/2605.04397); [McDuff et al., FG 2017](https://doi.org/10.1109/FG.2017.17); [Nowara et al., BOE 2020](https://doi.org/10.1364/BOE.408471); [Comas et al., arXiv:2405.02652](https://arxiv.org/abs/2405.02652) | Quantifies how standard whole-frame AE corrupts rPPG, how skin-ROI exposure control preserves linear dynamic range, and how H.264/H.265 CRF quantization destroys low-SNR pulse components. | Custom exposure APIs (often unavailable on locked-down consumer webcams/browsers); compression interacts multiplicatively with darker skin and dim light. |
| **Pigmentation & fairness measurement** | **FDA 2025 Draft Guidance, MST & $\text{ITA}^\circ$** | [FDA Federal Register 2024-31540 (Jan 7, 2025)](https://www.federalregister.gov/d/2024-31540); [Del Bino & Bernerd, BJD 2013](https://doi.org/10.1111/bjd.12529); [Ly et al., JID 2020](https://doi.org/10.1016/j.jid.2019.11.003); [Schumann et al., NeurIPS 2023](https://arxiv.org/abs/2305.09073); [Heldreth et al., ACM JRC 2024](https://doi.org/10.1145/3632120) | Establishes dual pigmentation reporting: objective contact spectrophotometry **$\text{ITA}^\circ$** + **Monk Skin Tone (MST 1–10)** with ≥25% cohort floor per MST band and ≥50% of MST 8–10 at forehead $\text{ITA}^\circ \le -50^\circ$. | Written for medical pulse oximeters ($\text{SpO}_2$); MirrXor adapts its pigmentation measurement and non-disparate stratification rigor as an engineering benchmark (no clinical claims). |

---

## 2. Paired measurement protocols

Evaluating skin tone and illumination for consumer laptop rPPG requires **three independent measurement streams** whose errors cannot leak into one another: (1) objective + standardized skin pigmentation, (2) calibrated facial illumination and webcam ISP telemetry, and (3) independently timed cardiac ground truth.

### 2.1 Measuring skin pigmentation without circularity

1. **Why Fitzpatrick Skin Type (FST) alone is invalid.** FST was invented to estimate UV burn/tan reactivity for phototherapy, not visible-light melanin reflectance, and conflates race/ethnicity with pigmentation while compressing darker skin tones into only types V–VI ([Ware et al., 2020, PMID 32186531](https://pubmed.ncbi.nlm.nih.gov/32186531/); [Heldreth et al., 2024](https://doi.org/10.1145/3632120)).
2. **Why inferring skin tone from the test webcam video is circular.** A laptop webcam's pixel values depend on ambient lux, color temperature, auto-exposure, auto-white-balance, gamma curve, and specular glare ([Schumann et al., 2023](https://arxiv.org/abs/2305.09073)). Stratifying webcam rPPG errors by webcam-estimated skin brightness conflates dim lighting and AWB shift with darker skin.
3. **Required dual protocol (objective $\text{ITA}^\circ$ + physical MST 1–10).**
   - **Objective primary — CIELAB Individual Typology Angle ($\text{ITA}^\circ$):** Measure $L^*$ and $b^*$ using a calibrated contact spectrophotometer or tristimulus colorimeter (D65 illuminant, 10° observer, specular component excluded, white-tile calibrated each session) per [Del Bino & Bernerd (2013)](https://doi.org/10.1111/bjd.12529) and [Ly et al. (2020)](https://doi.org/10.1016/j.jid.2019.11.003):
     $$\text{ITA}^\circ = \arctan\!\left(\frac{L^* - 50}{b^*}\right) \times \frac{180}{\pi}$$
     Record 3 repeated readings at **forehead center**, **left malar cheek**, **right malar cheek** (matching MirrXor's three rPPG ROIs in [mirror.py](../../mirror.py)), plus **inner upper arm** as a non-sun-exposed constitutive control. Take the median per site; define primary facial $\text{ITA}^\circ$ as the mean of the forehead and bilateral cheek medians.
   - **Subjective co-primary — Monk Skin Tone Scale (MST 1–10):** Match a physical D65-calibrated MST swatch card at the forehead under neutral lighting alongside consented participant self-selection ([Heldreth et al., 2024](https://doi.org/10.1145/3632120); [Schumann et al., 2023](https://arxiv.org/abs/2305.09073)). Group into three primary reporting strata aligned with the [FDA January 2025 draft guidance](https://www.federalregister.gov/d/2024-31540): `mst_1_3`, `mst_4_7`, and `mst_8_10`, requiring **≥25% of participants per stratum** and **≥50% of `mst_8_10` with forehead $\text{ITA}^\circ \le -50^\circ$**.
   - **No biometric inference.** Never infer race, ethnicity, or pigmentation labels from camera frames; keep missing/declined self-report separate per [docs/training-strategy.md](../../docs/training-strategy.md).

### 2.2 Measuring illumination and laptop camera ISP state

Record both **external scene optics** (independent of the camera) and **camera ISP / ROI image telemetry** (logged per window, reference-free):

- **Before and after each 60 s lighting block:**
  - Vertical illuminance at the face plane facing the laptop camera (`face_illuminance_lux`, calibrated lux meter).
  - Correlated color temperature (`cct_kelvin`) and Color Rendering Index (`cri_ra`, to detect narrowband LED spectral dips around the 540–570 nm oxyhemoglobin absorption band).
  - Ambient temporal flicker depth and fundamental frequency (`flicker_percent`, `flicker_hz`, checking 100/120 Hz AC mains ripple and LED/display PWM).
  - Directional contrast ratio (left-vs-right cheek lux ratio and face-to-background luminance ratio, identifying harsh side-lighting or bright window backlight that forces laptop AE to underexpose the face).
- **Per recording / per 20 s window from OS/UVC/browser API + ROI pixels:**
  - Camera hardware ID, driver/OS, pixel format (e.g. NV12/YUY2/MJPEG), bit depth (8-bit vs 10-bit), codec & bits/pixel/frame (`bppf`), AE/AWB lock state (`ae_locked`, `awb_locked`), actual exposure time (ms) and ISO/gain where exposed, mean/min actual frame rate (`fps_actual`), and max inter-frame timestamp gap (ms).
  - Display brightness percentage and whether the laptop screen shows a static neutral target vs dynamic video/UI content.
  - Reference-free ROI pixel statistics: per-channel mean DN, `min_channel_dn`, underexposed pixel fraction (`<= 28 DN`), clipped highlight fraction (`>= 254 DN`), luminance AC ratio (`std(Y) / mean(Y)`), chromatic temporal modulation index (`max(|std(B)/mean(B) - std(R)/mean(R)|, |std(B)/mean(B) - std(G)/mean(G)|)`), `p95_frame_diff_dn`, and face-detector coverage fraction.

### 2.3 Paired physiological reference and crossover control

- **Reference & clock audit:** Follow [docs/reference-recorder.md](../../docs/reference-recorder.md) strictly: reviewed single-lead chest ECG (e.g., Polar H10 at 130 Hz) or calibrated raw finger PPG (≥100 Hz with contact flags), mapped to host monotonic clock via outer optical/mechanical triggers with a **withheld midpoint residual + uncertainty ≤ 100 ms**. Never align streams by maximizing pulse agreement.
- **Why within-person paired illumination crossover is essential:** In multi-site observational datasets, darker-skinned cohorts are frequently recorded in different rooms, cameras, or lighting conditions than lighter-skinned cohorts, confounding pigmentation with illumination. Running **every participant through the same 5 randomized lighting blocks in one session** (60 s = three disjoint 20 s windows per block, 30 s seated washout between blocks, same resting state) cleanly separates:
  1. **Within-person illumination effect** (paired across conditions on the same person, canceling anatomy, baseline HR, and pigmentation),
  2. **Between-person pigmentation effect** at fixed calibrated illumination (`diffuse_300lux`), and
  3. **Skin tone × illumination interaction** (whether dim light, flicker, display swing, or glare degrades darker skin disproportionately faster than lighter skin).

---

## 3. Measurable confounds for consumer laptop camera rPPG

In the dichromatic reflection model ([Wang et al., 2017](https://doi.org/10.1109/TBME.2016.2609282); [McDuff, 2023](https://doi.org/10.1145/3558518)), facial RGB intensity is:
$$\mathbf{C}(t) = I(t)\,\big(\mathbf{v}_s(t) + \mathbf{u}_d\,[1 + p(t)\,\mathbf{u}_p]\big) + \mathbf{v}_n(t)$$
where $I(t)$ is illumination, $\mathbf{v}_s(t)$ is surface specular reflection (carries **zero** pulse and is invariant to melanin), $\mathbf{u}_d$ is melanin-attenuated diffuse skin reflectance, $p(t)\mathbf{u}_p$ is the tiny pulsatile blood-volume modulation (strongest in green ~540–570 nm), and $\mathbf{v}_n(t)$ is sensor shot/read/quantization/codec noise. Consumer laptop webcams break the idealized assumptions of POS/CHROM via nine measurable confounds:

| # | Confound | Physical / camera mechanism | How to measure (reference-free) | Effect on `mirror.py` POS & skin-tone disparity |
|---|---|---|---|---|
| 1 | **Melanin diffuse attenuation + specular-to-diffuse ratio** | Higher epidermal melanin reduces $\mathbf{u}_d$ (especially B/G) while $\mathbf{v}_s$ stays constant, shrinking diffuse AC/DC and boosting the relative weight of unpulsatile specular light ([Nowara et al., 2020](https://openaccess.thecvf.com/content_CVPRW_2020/papers/w41/Nowara_A_Meta-Analysis_of_the_Impact_of_Skin_Tone_and_Gender_on_Non-Contact_Photoplethysmography_Measurements_CVPRW_2020_paper.pdf)). | Contact spectrophotometer $\text{ITA}^\circ$ + physical MST 1–10; ROI specular highlight fraction & polarized vs unpolarized check. | Directly lowers pulse SNR on `mst_8_10` even at 300 lux; drives coverage drops and confident noise peaks. |
| 2 | **Low facial illuminance + UVC ISO gain & 8-bit quantization floor** | Below ~100 lux, laptop webcams raise analog/digital ISO gain (amplifying shot & read noise) or drop facial pixels toward <30 DN where 8-bit integer steps exceed sub-DN pulsatile swings. | `face_illuminance_lux`, `min_channel_dn`, `underexposed_frac` ($\le 28\text{ DN}$), UVC exposure/gain metadata. | Multiplicative interaction with dark skin: in `low_lux_40`, `mst_8_10` blue channel drops to ~50 DN with noise-driven `luma_ac_ratio = 0.017`, yielding 91.7% confident errors on accepted POS windows. |
| 3 | **AC mains / LED PWM flicker aliased by UVC frame-rate droop** | At nominal 30.00 fps, 120 Hz flicker aliases to 0 Hz. When low-light laptop UVC extends exposure and droops to **29.6 fps**, $120 - 4 \times 29.6 = \mathbf{1.60\text{ Hz}\ (96.0\text{ BPM})}$. At 50 Hz mains (100 Hz ripple) and **24.5 fps**, $100 - 4 \times 24.5 = \mathbf{2.00\text{ Hz}\ (120.0\text{ BPM})}$. Mixed with a steady laptop screen of different CCT, the aliased flicker is **chromatic** (unequal modulation across R/G/B), defeating POS's achromatic cancellation! | `flicker_percent`/`flicker_hz`, actual `fps` stability, `luma_ac_ratio`, `chroma_mod_index`, background wall ROI spectrum. | `max_p95_frame_diff_dn` is only 1.5–2.3 DN (passes `mirror.py`'s >5 DN gate!). Stronger diffuse pulse masks it on `mst_1_3`, but `mst_8_10` locks onto 96 BPM with **23.05 BPM MAE** and **41.7% confident failures**. |
| 4 | **Laptop screen luminance modulation & unlocked AE/AWB hunting** | Web page scrolling, video playback, or whole-frame AE/AWB hunting creates smooth 0.7–3.0 Hz chromatic illumination swings on the face ([Yi et al., 2024](https://doi.org/10.1109/EMBC53108.2024.10781984); [Wang et al., 2026](https://arxiv.org/abs/2605.04397)). | `ae_locked`/`awb_locked`, static-screen flag, `luma_ac_ratio`, `chroma_mod_index`, non-face background/clothes ROI spectrum. | Smooth 1.15 Hz (69 BPM) screen swing has `max_p95_frame_diff_dn = 1.25 DN` (invisible to `mirror.py`). Triggers 19/72 confident errors in CHROM and a 58.3 pp coverage gap in POS. |
| 5 | **Directional specular glare & highlight clipping** | Unmodulated glare from desk lamps, windows, or shiny foreheads saturates pixels at 255 DN, clipping pulsatile modulation to zero while diluting diffuse AC/DC in averaged ROIs. | `clip_frac` ($\ge 254\text{ DN}$), per-patch luminance variance, left-vs-right cheek lux ratio. | Barely affects `mst_1_3` MAE (0.26 BPM) when unclipped diffuse patches remain strong, but collapses `mst_8_10` POS to **41.7% coverage**, **27.17 BPM MAE**, and **50.0% confident errors**. |
| 6 | **sRGB gamma & nonlinear ISP tone mapping** | Consumer webcams output gamma-encoded sRGB ($\gamma \approx 2.2$–$2.4$) plus local tone mapping, compressing fractional modulation by $\sim 1/\gamma$ and warping RGB ratios across unequal channel DC levels. | Camera transfer profile, linearized vs sRGB POS sensitivity check. | Minor when SNR is high, but interacts with chromatic flicker and low-DN sRGB linear toe; **linearization alone cannot recover SNR lost to melanin/noise**. |
| 7 | **Chroma subsampling & H.264/WebM codec quantization** | 4:2:0 subsampling and CRF $\ge 28$ temporal quantization discard sub-DN chrominance fluctuations first ([McDuff et al., 2017](https://doi.org/10.1109/FG.2017.17); [Nowara et al., 2020](https://doi.org/10.1364/BOE.408471); [Comas et al., 2024](https://arxiv.org/abs/2405.02652)). | `bitrate / fps / W / H` (`bppf`), 8-pixel `blockiness`, codec profile, paired original vs CRF 28 evaluation. | Amplifies skin-tone gap because darker-skin diffuse AC sits closer to the codec quantization dead-zone. |
| 8 | **Face detector & ROI box instability across tone and dim light** | Haar cascades (`mirror.py`) suffer higher miss rates and bounding-box jitter in low lux and on darker skin, injecting hair/background/eye pixels into fixed fractional boxes. | `face_detector_coverage_frac`, landmark jitter (px/frame), comparison of Haar vs MediaPipe 478-point mesh. | Creates differential **abstention/coverage loss** (`insufficient_face` / `motion`) before signal extraction even runs. |
| 9 | **Abstention survivorship / selection bias & site confounding** | Reporting MAE only on accepted windows hides high abstention rates on darker skin or dim light; evaluating subgroups only on baseline light hides stress-condition disparities. | Report `coverage`, `coverage_gap`, `mae_gap`, `confident_failure_rate`, and risk–coverage curves **for every condition × tone cell**. | Unmodified [bench/score.py](../../bench/score.py) computes `subgroups` only at `baseline_condition` and omits `coverage_gap`. |

---

## 4. The decisive test

### 4.1 Prospective consented laptop-camera decisive test ([protocol.json](protocol.json))

Before claiming skin-tone or lighting readiness for any MirrXor estimator (classical or neural), execute this locked single-look prospective test:

- **Cohort & stratification:** ≥30 evaluable consenting adults per primary pigmentation stratum (`mst_1_3`, `mst_4_7`, `mst_8_10`; **≥90 evaluable people total**), with **≥15 of 30 participants in `mst_8_10` having facial spectrophotometer $\text{ITA}^\circ \le -50^\circ$**. Exclude all training/calibration participants. Repeat on at least two distinct consumer laptop cameras (e.g., Apple Silicon MacBook webcam and a Windows UVC 720p/1080p webcam) scored separately.
- **Paired within-person crossover:** Each participant completes all **5 randomized 60 s blocks** (three disjoint 20 s windows/block, 30 s washout between blocks) while seated at rest with reviewed chest ECG (≥100 Hz, ≤100 ms trigger-verified clock alignment):
  1. `diffuse_300lux_locked_ae_baseline` (steady ~300 lux diffuse, 5000K, locked AE/AWB, static dark-gray screen),
  2. `low_lux_40_dim_desk` (~40 lux laptop-screen-only dim room),
  3. `mixed_ac_led_and_screen_default_uvc` (overhead 100/120 Hz LED + laptop screen, default UVC auto-settings),
  4. `dynamic_screen_brightness_unlocked_ae` (looping realistic webpage/video brightness swing on screen, unlocked AE/AWB),
  5. `directional_specular_glare_650lux` (off-axis 650 lux lamp creating forehead/cheek glare and left-right contrast).
- **Locked promotion gates (paired whole-participant bootstrap, 10,000 draws, seed 42):**
  - **Reference validity:** ≥90% scheduled windows with clean blinded ECG peaks.
  - **Baseline diffuse lighting (`diffuse_300lux`):** Every pigmentation stratum achieves **≥80% scorable coverage**, **MAE ≤ 5.0 BPM**, and **≤10% windows >10 BPM**; upper 95% CI bound on worst-minus-best stratum excess MAE **≤ 2.0 BPM** and coverage deficit **≤ 10 percentage points**.
  - **Confound-stress safety (conditions 2–5):** Every condition × stratum cell maintains **<5% confident failure rate** (`|error| > 10 BPM` among accepted windows), either by accurately rejecting the confound or by safely abstaining with explicit reason tokens.
  - **Pass / Hold / Fail:** **Pass** only if every gate clears on both laptops; **Hold** if reference validity <90%, stratum $n < 30$, or 95% CIs span thresholds; **Fail** on any stratum parity violation or >5% confident failure rate under confound stress.

### 4.2 Runnable synthetic optical-physics verification ([sim_skin_light.py](sim_skin_light.py))

To test the exact failure modes, aliasing math, `mirror.py` gate blind spots, and `mirrxor-bench/1` schema contract immediately without human data or a camera, [sim_skin_light.py](sim_skin_light.py) simulates **24 synthetic people** (8 per stratum: `mst_1_3`, `mst_4_7`, `mst_8_10`) × **3 disjoint 20 s windows** × **5 paired illumination conditions** = **360 `mirrxor-bench/1` records**, evaluated with unmodified `bench.schema.validate_records` and `bench.score.score`.

It compares three pure-stdlib estimators on identical RGB traces:
1. **`pos`** — MirrXor's exact 48-frame sliding POS on 8-bit sRGB + 7-bin Hann quality ≥ 0.18 + `p95_frame_diff_dn > 5.0` motion gate.
2. **`chrom`** — [de Haan & Jeanne (2013)](https://doi.org/10.1109/TBME.2013.2266196) CHROM with identical gates.
3. **`pos_linear_guarded`** — Inverse-sRGB linearization before POS + reference-free confound pre-gates (`min_channel_dn < 30` or `underexposed_frac > 0.20`, `clip_frac > 0.05`, `luma_ac_ratio > 0.015` or `chroma_mod_index > 0.008`).

Exact deterministic outputs from [results.json](results.json) (seed `202601`, 24 scheduled windows per tone × condition cell):

| Condition | Tone | `max_p95_diff` (DN) | POS cov / MAE / >10 | CHROM cov / MAE / >10 | Guarded-lin-POS cov / MAE / >10 | Primary guard reason |
|---|---|---:|---:|---:|---:|---|
| `diffuse_300lux` | `mst_1_3` | 0.50 | 100.0% / 0.27 / 0 | 100.0% / 0.27 / 0 | 100.0% / 0.27 / 0 | — |
| `diffuse_300lux` | `mst_4_7` | 0.50 | 100.0% / 0.26 / 0 | 100.0% / 0.26 / 0 | 100.0% / 0.26 / 0 | — |
| `diffuse_300lux` | `mst_8_10` | 0.50 | **50.0% / 12.70 / 4** | 62.5% / 10.69 / 3 | **50.0% / 12.70 / 4** | `insufficient_signal` (12) |
| `low_lux_40` | `mst_1_3` | 1.98 | 41.7% / 18.24 / 3 | 20.8% / 6.92 / 1 | 41.7% / 18.24 / 3 | `insufficient_signal` (14) |
| `low_lux_40` | `mst_4_7` | 2.55 | 25.0% / 33.52 / 5 | 29.2% / 27.56 / 5 | 25.0% / 33.52 / 5 | `insufficient_signal` (17) |
| `low_lux_40` | `mst_8_10` | 3.51 | **50.0% / 52.96 / 11** | 41.7% / 38.87 / 9 | **0.0% / null / 0** | `illumination_modulation` (24) |
| `mixed_flicker` | `mst_1_3` | 2.25 | 100.0% / 0.39 / 0 | 100.0% / 0.60 / 0 | 0.0% / null / 0 | `illumination_modulation` (24) |
| `mixed_flicker` | `mst_4_7` | 1.97 | 100.0% / 0.36 / 0 | 95.8% / 0.39 / 0 | 0.0% / null / 0 | `illumination_modulation` (24) |
| `mixed_flicker` | `mst_8_10` | 1.53 | **50.0% / 23.05 / 5** | 45.8% / 25.28 / 5 | **0.0% / null / 0** | `illumination_modulation` (24) |
| `screen_ae_pump` | `mst_1_3` | 1.25 | 100.0% / 0.48 / 0 | 100.0% / 0.38 / 0 | 0.0% / null / 0 | `illumination_modulation` (24) |
| `screen_ae_pump` | `mst_4_7` | 1.13 | 100.0% / 6.06 / 2 | 100.0% / 7.23 / 9 | 0.0% / null / 0 | `illumination_modulation` (24) |
| `screen_ae_pump` | `mst_8_10` | 1.00 | **41.7% / 7.72 / 2** | **100.0% / 9.95 / 10** | **0.0% / null / 0** | `illumination_modulation` (24) |
| `specular_glare` | `mst_1_3` | 0.38 | 100.0% / 0.26 / 0 | 100.0% / 0.26 / 0 | 0.0% / null / 0 | `specular_clipping` (24) |
| `specular_glare` | `mst_4_7` | 0.38 | 100.0% / 0.28 / 0 | 100.0% / 0.31 / 0 | 0.0% / null / 0 | `specular_clipping` (24) |
| `specular_glare` | `mst_8_10` | 0.38 | **41.7% / 27.17 / 5** | 50.0% / 24.01 / 6 | **0.0% / null / 0** | `specular_clipping` (24) |

**What the synthetic test proves (and disproves):**
- **Confirms:** Unguarded POS and CHROM both produce severe silent >10 BPM errors (`37` total across the 5 conditions for POS, `48` for CHROM) concentrated heavily on `mst_8_10`, while `max_p95_frame_diff_dn` never exceeds `3.51 DN` (0% caught by `mirror.py`'s `5.0 DN` motion gate).
- **Confirms:** Simple reference-free telemetry gating (`pos_linear_guarded`) eliminates **100% of silent failures** under `mixed_flicker` (0 vs 5), `screen_ae_pump` (0 vs 4 POS / 19 CHROM), and `specular_glare` (0 vs 5), and cuts `low_lux_40` silent failures from 19 to 8 (0 on `mst_8_10`).
- **Disproves two naive fixes:**
  1. **Inverse-sRGB linearization alone does not close the skin-tone gap** (identical 50.0% coverage and 12.70 BPM MAE on `diffuse_300lux` `mst_8_10`).
  2. **Blunt whole-window confound rejection trades away valid coverage:** rejecting every window with `clip_frac > 0.05` drops `specular_glare` `mst_1_3` and `mst_4_7` coverage from 100% (0.26–0.28 BPM MAE) to 0%. Per-pixel/per-patch highlight masking (excluding pixels ≥250 DN before averaging) and explicit lux/gain telemetry are needed rather than global window drops.

Reproduce and verify locally (pure Python 3.9+ stdlib, zero external packages):

```sh
python3 experiments/skin-light/sim_skin_light.py
python3 -m unittest -v experiments/skin-light/test_skin_light.py
```

### 4.3 Reference-free background illumination telemetry prototype ([bg_telemetry.py](bg_telemetry.py))

Trial 3 proved that a blunt face-only broadband guard (`luma_ac_ratio > 0.015` or `chroma_mod_index > 0.008`) eliminates silent flicker/display failures only by discarding **100% of true positives** whenever ambient or display light fluctuates. To test whether **non-skin background patches** can separate true pulse from aliased LED and display variation without app changes or external hardware, [bg_telemetry.py](bg_telemetry.py) prototypes reference-free multi-patch background illumination telemetry on synthetic skin + 4 spatial background patches (two horizontal left–right wall pairs to preserve rolling-shutter row phase while rejecting single-side distractors).

#### Closest public & codebase alternatives

1. **Instantaneous background NLMS rectification — [Li et al., CVPR 2014](https://doi.org/10.1109/CVPR.2014.543).** Uses a background ROI as a reference input to a Normalized LMS adaptive filter to subtract global illumination shifts from facial green intensity. **Gap:** 1-tap / zero-lag background subtraction fails catastrophically whenever consumer rolling-shutter row readout introduces a ~30°–120° phase shift on 100/120 Hz aliased LED flicker, and unconditionally adapting on quiet/noisy backgrounds can inject sensor noise into low-SNR dark-skin traces.
2. **Background AR pole cancellation — [Tarassenko et al., Physiol. Meas. 2014](https://doi.org/10.1088/0967-3334/35/5/807).** Fits auto-regressive models to background ROIs and cancels shared artificial-light flicker poles from facial spectra. **Gap:** Stationary spectral pole models smear when UVC frame rate drifts inside a 20 s window (`29.55 → 29.75 fps` VFR chirp), and do not specify a coincident-frequency abstention contract when true pulse and aliased flicker overlap.
3. **Background JBSS + EEMD separation — [Cheng et al., IEEE JBHI 2017](https://doi.org/10.1109/JBHI.2016.2615472).** Joint blind source separation across face and background ROIs followed by ensemble empirical mode decomposition. **Gap:** High computational overhead for live browser/laptop use and unverified against coincident pulse frequencies or localized single-side background distractors.
4. **Existing MirrXor guards (`mirror.py`, `browser/site/app.js`, Trial 3 face-only guard).** `mirror.py`'s `p95_frame_diff_dn > 5.0` and `browser/site/app.js`'s `>5%` frames with any channel step `>5 DN` are blind to smooth 0.7–3.0 Hz aliased LED/display variation (`max_p95_frame_diff_dn = 1.50–3.50 DN`), while falsely flagging `"motion"` on stationary 4.0 Hz out-of-band flicker (`29.0 fps` + 120 Hz LED). Trial 3's face-only broadband guard (`pos_face_only_guard`) catches the confounds but discards 100% of non-coincident true positives.

#### Prototype methods compared

On identical 20 s windows (`mirrxor-bench/1`-validated across 15 synthetic people × 2 windows × 15 pulse-bearing scenarios = 450 records + 60 zero-pulse mannequin decoy windows, plus a coincident-frequency separation sweep and rolling-shutter phase-lag ablation):

- **`pos_motion_guard`** — Existing `mirror.py` gate (`p95_frame_diff_dn > 5.0`) + POS (`quality >= 0.18`).
- **`pos_browser_guard`** — Existing `browser/site/app.js` gate (`>5%` frames with any channel diff `>5 DN`, `green_mean` outside `[22, 247]`) + POS.
- **`pos_face_only_guard`** — Trial 3 face-only broadband guard (`luma_ac_ratio > 0.015`, `chroma_mod_index > 0.008`, exposure/clipping) + linearized POS.
- **`pos_bg_gate`** — Reference-free background telemetry **gating only** (unmodified POS; abstains only when left–right consensus background has cardiac-band energy localized at the skin POS peak, its 2nd harmonic, or high local Welch MSC).
- **`pos_bg_cancel`** — Reference-free **mirror-Hilbert quadrature + 2nd-order background subspace orthogonalization** (engaged only when `bg_active` exceeds the background noise floor, projecting out in-phase + 90° Hilbert quadrature luminance, chromaticity, and quadratic `bg_y^2` terms, followed by a ±4 BPM coincident-frequency / 2× harmonic-doubling safety gate and `quality >= 0.24` post-notch white-noise floor).

#### Quantitative comparison and lost true positives ([bg_telemetry_results.json](bg_telemetry_results.json))

A baseline **true positive (TP)** is a pulse-bearing window where `pos_motion_guard` accepts and estimates within `|error| <= 5.0 BPM`. **Lost TPs** count baseline TPs abstained on or degraded to `>5 BPM`; **Gained TPs** count windows where baseline failed (`>5 BPM` or abstained) that the candidate recovered to `<= 5 BPM`.

| Scenario group (windows) | Metric | `pos_motion_guard` (`mirror.py`) | `pos_browser_guard` (`app.js`) | `pos_face_only_guard` (Trial 3) | `pos_bg_gate` (abstain-only) | `pos_bg_cancel` (Hilbert proj.) |
|---|---|---:|---:|---:|---:|---:|
| **Clean steady 24 & 30 fps** (60) | Cov / MAE / >10 | 86.7% / 6.46 / 6 | 86.7% / 6.46 / 6 | 88.3% / 7.44 / 7 | 86.7% / 6.46 / 6 | 86.7% / 6.46 / 6 |
| | Lost TP (of 45) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | **0 (0.0%)** | **0 (0.0%)** |
| **Benign non-cardiac** (90: 30 fps DC alias, 29 fps 4 Hz OOB alias, 1-side 90 BPM bg distractor) | Cov / MAE / >10 | 65.6% / 5.16 / 5 | 60.0% / 5.61 / 5 | 50.0% / 3.75 / 3 | 65.6% / 5.16 / 5 | 65.6% / 5.16 / 5 |
| | Lost TP (of 54) | 0 (0.0%) | **5 (9.3%)** | **12 (22.2%)** | **0 (0.0%)** | **0 (0.0%)** |
| **In-band non-coincident confounds** (210: 120 Hz warm & phosphor @ 29.6 fps, 100 Hz @ 24.5 fps, 240 Hz PWM @ 29.85 fps, VFR chirp 29.55→29.75 fps, 69 BPM display sine & 81 BPM UI flash steps) | Cov / MAE / >10 | 79.5% / 8.55 / **34** | 79.5% / 8.55 / **34** | 0.0% / null / 0 | 62.9% / 4.53 / 11 | **65.7% / 0.49 / 1** |
| | Lost / Gained / Net TP (of 123) | 0 / 0 / 0 | 0 / 0 / 0 | **123 (100%)** / 0 / −123 | 4 (3.2%) / 0 / −4 | **8 (6.5%) / +21 / +13** |
| **Coincident pulse = confound** (60: 72 BPM pulse + 72 BPM LED or display) | Cov / MAE / >10 | 91.7% / 4.02* / 3 | 91.7% / 4.02* / 3 | 0.0% / null / 0 | **0.0% / null / 0** | 6.7% / 34.75 / 4 |
| | Lost TP (of 52 apparent*) | 0* | 0* | 52 (100%) | 52 (100%) | 52 (100%) |
| **Zero-pulse mannequin decoys** (60: 72 BPM LED & 69 BPM display, no pulse) | **Decoy FP rate** | **41/60 (68.3%)** | **41/60 (68.3%)** | 0/60 (0.0%) | 6/60 (10.0%) | **2/60 (3.3%)** |
| **Physical limit: face-only display** (30: 69 BPM display, 2% wall spill) | Cov / MAE / >10 | 80.0% / 5.12 / 4 | 80.0% / 5.12 / 4 | 0.0% / null / 0 | 80.0% / 5.12 / 4 | 80.0% / 5.12 / 4 |
| | Lost TP (of 20) | 0 | 0 | 20 (100%) | 0 (blind to limit) | 0 (blind to limit) |

\*Apparent accuracy on `coincident_led120_72bpm` (`100%` TP, `0.0 BPM` MAE for `pos_motion_guard`) is **spurious coincidence**: the exact same LED with zero pulse (`decoy_zero_pulse_led_72bpm`) produces **30/30 (100.0%) false positives** at 72 BPM for `pos_motion_guard` and `pos_browser_guard`.

Key per-scenario, coincident-sweep, and rolling-shutter findings:
- **POS-amplified phosphor LED hijack (`led120_phosphor_96bpm`, 29.6 fps → 96 BPM, `max_p95_frame_diff_dn = 2.25 DN`):** `pos_motion_guard` fails on **21/30** windows (MAE **25.48 BPM**, only 2/30 TPs). `pos_bg_gate` safely abstains (`0` failures, `0` TPs), while `pos_bg_cancel` recovers **18/30 TPs** (`10/10` on `mst_1_3` at 0.20 BPM MAE, `8/10` on `mst_4_7` at 0.21 BPM MAE, safe abstention on `mst_8_10`) with **0 silent >10 BPM failures** (`+16` net TPs).
- **VFR frame-rate chirp (`led120_vfr_chirp`, `29.55 → 29.75 fps` sweeping `108 → 60 BPM`):** `pos_motion_guard` and static-peak `pos_bg_gate` both suffer **4/30** silent >10 BPM failures (MAE 7.52–7.81 BPM), while time-domain `pos_bg_cancel` tracks the instantaneous chirp frame-by-frame to **0/30** silent failures and **0.26 BPM MAE**.
- **Coincident-frequency Rayleigh blind zone (`coincident_frequency_sweep`, 72 BPM confound vs `72 + Δ` true pulse):** For `Δ ∈ {0, 1, 2, 3, 4} BPM`, `pos_bg_cancel` abstains on **43/45** LED trials and **44/45** display trials (unidentifiable within a 20 s window's `3.0 BPM` Rayleigh width). Immediately outside the blind zone at `Δ = 6 BPM`, `pos_motion_guard` collapses to **0% TP** on the phosphor LED while `pos_bg_cancel` jumps to **56% TP (0 >10 errors)** and reaches **67% TP (0 >10 errors)** for `Δ = 8–24 BPM` (vs **9/9 = 100%** silent >10 BPM failures for `pos_motion_guard` at `Δ = 12, 24 BPM`).
- **Rolling-shutter phase-lag ablation (`rolling_shutter_ablation`, 96 BPM phosphor LED across `0°–180°` row phase shift):** Naive zero-lag background regression (`pos_bg_cancel_zerolag`, closest to 1-tap NLMS) works at `0°` (`67%` TP, `0` >10 errors) and partly at `180°` (`67%` TP, `1` >10 error), but **fails completely at `30°, 60°, 90°, 120°` (`0%` TP, `28.0 BPM` MAE, `9/9` >10 BPM failures)**. Mirror-Hilbert quadrature (`pos_bg_cancel`) recovers **56%–78% TP** across every lag (`0°–180°`), including `67%` TP / `0.33 BPM` MAE / `0` >10 errors at `90°` and `0.00 BPM` MAE / `0` >10 errors at `120°` and `180°` (with 2/9 and 1/9 post-notch dark-skin noise spikes at `30°` and `60°`).
- **White-noise quality floor leak (`4/60` on `coincident`, `2/60` on `zero_pulse_decoy`):** Because MirrXor's 7-bin quality metric divides by total cardiac-band power, removing a coincident pulse + confound leaves pure white noise, which still crosses `quality >= 0.24` ~4% of the time (vs ~28% at MirrXor's unmodified `0.18` threshold).

#### Decisive real-camera bench test for background telemetry

Before touching `mirror.py` or `browser/site/app.js`, run a **no-participant inanimate + consented-desk bench test** (zero human PII for the decoy arm; paired ECG per [docs/reference-recorder.md](../../docs/reference-recorder.md) for the live arm):
1. **Inanimate matte card / skin-colored mannequin decoy** under (a) 100/120 Hz LED at UVC droop (`24.5–29.8 fps`), (b) 1.0–2.0 Hz laptop screen modulation with near matte wall, and (c) dark/distant wall (`face-only display`): require **<5% false positives** (`pos_bg_cancel`) on shared-wall LED/display decoys (vs `mirror.py` baseline) and record the exact background coupling threshold where telemetry goes blind.
2. **Paired human rest + LED/display sweep** across ≥2 consumer webcams (MacBook + Windows UVC) with ECG reference, including deliberate coincident (`|HR - f_confound| <= 4 BPM`), near-band (`Δ = 6–10 BPM`), out-of-band (`29.0 fps` / `30.0 fps`), and single-side background distractor blocks: require **<5% lost TPs** on clean/benign blocks, **<5% confident >10 BPM failures** on non-coincident LED/shared-display blocks, and positive net TP gain over abstain-only gating before promoting background ROI extraction into app code.

Reproduce and verify locally (pure Python 3.9+ stdlib, zero external packages):

```sh
python3 experiments/skin-light/bg_telemetry.py
python3 -m unittest -v experiments/skin-light/test_bg_telemetry.py
```

---

## 5. Limitations

1. **Synthetic optical simulation cannot establish human accuracy.** [sim_skin_light.py](sim_skin_light.py) uses an idealized dichromatic skin model with 8 spatial sub-patches and Gaussian shot/read noise. It omits real biological subsurface scattering heterogeneity, hemoglobin/bilirubin/erythema variation, real rolling-shutter spatial phase gradients, facial hair/makeup/glasses, non-rigid head motion, real H.264/WebM macroblock quantization, and real Haar/MediaPipe face-detector failure disparities. Passing or failing synthetic checks tests **engineering logic and failure mechanisms only**.
2. **Public rPPG datasets remain skewed, gated, or uncalibrated.** Neither `MCD-rPPG` nor `EMPD` provides calibrated contact spectrophotometer $\text{ITA}^\circ$, lux/flicker logs, or paired within-person laptop illumination sweeps; `MMPD` and `VitalVideos` require academic agreements and do not clear commercial weight distribution ([research/scout.md](../../research/scout.md)).
3. **Current MirrXor codebase gaps (observed, not edited here).**
   - [mirror.py](../../mirror.py) and [browser/site/signal.js](../../browser/site/signal.js) do not log ROI DN floor, clipped highlight fraction, or temporal luma/chroma illumination modulation, and do not mask saturated specular pixels before ROI averaging.
   - [bench/score.py](../../bench/score.py) computes `subgroups` only at `baseline_condition`, does not report `coverage_gap` or `confident_failure_rate` per subgroup, and cannot directly surface intersectional `condition × tone` parity regressions without external post-processing.
4. **No clinical or regulatory equivalence.** Adapting MST + $\text{ITA}^\circ$ stratification from the FDA January 2025 pulse oximeter draft guidance establishes an engineering fairness bar only; consumer laptop webcam rPPG remains experimental and unsuitable for clinical diagnosis or monitoring.
5. **Physical and algorithmic limits of reference-free background illumination telemetry ([bg_telemetry.py](bg_telemetry.py)).**
   - **Uncoupled face-only display illumination (`display_face_only_limit`):** Because a laptop screen sits ~0.5 m from the face while a back wall may be 2–4 m away (inverse-square falloff) or dark/occluded, display spill on the background can fall below ~5%. At 2% coupling, background telemetry is completely blind (`bg_active_rate = 0.0`, 4/30 silent >10 BPM errors uncaught) and requires a secondary non-background indicator (e.g., OS display luminance telemetry or non-skin specular/clothing foreground anchor).
   - **Coincident-frequency Rayleigh blind zone (`±4 BPM` in a 20 s window):** When true heart rate coincides with a strong narrowband background confound, no passive linear background projection can separate the two without knowing exact skin-vs-wall illuminant mixing ratios; safe abstention necessarily trades away apparent true positives inside `±4 BPM` to stop 100% decoy false positives.
   - **Post-notch scale-invariant noise spikes:** Removing a coincident signal leaves white sensor noise that still crosses MirrXor's scale-invariant 7-bin quality metric ~4% of the time at `0.24` (and ~28% at `0.18`), producing `4/60` residual failures on `coincident` and `2/60` on `zero_pulse_decoy`. Pairing spectral concentration with an absolute residual amplitude-vs-background-noise floor is needed before production deployment.
   - **Saturated, dark, or globally dynamic backgrounds:** Bright backlit windows (`>= 246 DN`) or dark rooms (`<= 20 DN`) disable background patches (`bg_usable = False`), and while horizontal left–right row consensus rejects localized single-side distractors, a *global* uncoupled background event (e.g., passing shadows across both sides of a room behind the user) can still trigger unnecessary cancellation or coincident abstention.
   - **Persistent dark-skin optical SNR ceiling:** On `led120_phosphor_96bpm`, `pos_bg_cancel` recovers `10/10` (`mst_1_3`) and `8/10` (`mst_4_7`) true positives, but still abstains on `mst_8_10` (`0/10` errors, `0%` coverage) because removing the LED hijack exposes the underlying 8-bit/melanin SNR floor identified in Trial 3.
   - **Synthetic-only scope:** Real webcams add spatial rolling-shutter gradients within the face ROI itself, auto-exposure/AWB nonlinear gain pumping, and H.264/WebM macroblock quantization across wall textures that are not modeled in [bg_telemetry.py](bg_telemetry.py).

---

## 6. Recommendation & handoff

Ordered next actions for follow-up MirrXor sprints (each cleanly scoped to its own PR/trial):

1. **Next decision — validate background ROI telemetry on real laptop webcams before any app edit.** Run the Section 4.3 inanimate decoy + small paired-ECG desk bench test on target MacBook and Windows UVC webcams to measure real wall-vs-face display coupling ratios, rolling-shutter phase shifts, and post-notch absolute noise floors. **Promote** reference-free multi-patch background telemetry (`pos_bg_cancel` + pixel-level highlight masking + exposure floor logging) into `mirror.py` and `browser/site/signal.js` only if it clears `<5%` decoy FPs, `<5%` lost TPs on clean/benign blocks, and `<5%` confident >10 BPM failures under real LED/shared-display stress; otherwise keep it experimental or pair with an explicit face-only display/OS-brightness fallback.
2. **Upgrade `bench/score.py` for multi-condition subgroup & coverage parity.** Extend `subgroups` reporting across **every** condition (not only `baseline_condition`) and emit `coverage_gap`, `confident_failure_rate` (`over_10 / n`), and participant-bootstrapped 95% CIs on worst-minus-best stratum excess MAE and coverage deficit to match [docs/training-strategy.md](../../docs/training-strategy.md).
3. **Replace Haar face boxes with MediaPipe Face Landmarker v1 (`Apache-2.0`)** per [research/scout.md](../../research/scout.md) and audit face-detection coverage across `mst_1_3` / `mst_4_7` / `mst_8_10` under `low_lux_40` before blaming rPPG signal processing for ROI tracking failures.
4. **Run a small bench-verified hardware feasibility check before recruiting the 90-person decisive study.** Verify on target MacBook + Windows UVC webcams whether exposure/white-balance lock is honored via AVFoundation/DirectShow/WebRTC `MediaTrackConstraints`, measure real frame-rate droop under 40 lux, and confirm contact spectrophotometer + lux/flicker meter + Polar H10 trigger sync (≤100 ms) per [docs/reference-recorder.md](../../docs/reference-recorder.md).
5. **Test any neural rPPG candidate (e.g., RhythmFormer / RhythmMamba / compressed-video transfer) on the exact same locked crossover.** Require improvements on `mst_8_10` and `low_lux_40` / `crf28` at **matched coverage** against POS and CHROM—never accept lower MAE purchased by quietly dropping darker-skin windows.

---

## 7. Verified public primary sources

1. Wang, W., den Brinker, A. C., Stuijk, S., & de Haan, G. (2017). *Algorithmic Principles of Remote-PPG*. IEEE Transactions on Biomedical Engineering, 64(7), 1479–1491. https://doi.org/10.1109/TBME.2016.2609282
2. de Haan, G., & Jeanne, V. (2013). *Robust Pulse Rate From Chrominance-Based rPPG*. IEEE Transactions on Biomedical Engineering, 60(10), 2878–2886. https://doi.org/10.1109/TBME.2013.2266196
3. de Haan, G., & van Leest, A. (2014). *Improved motion robustness of remote-PPG by using the blood volume pulse signature*. Physiological Measurement, 35(9), 1913–1926. https://doi.org/10.1088/0967-3334/35/9/1913
4. Nowara, E. M., McDuff, D., & Veeraraghavan, A. (2020). *A Meta-Analysis of the Impact of Skin Tone and Gender on Non-Contact Photoplethysmography Measurements*. IEEE/CVF CVPR Workshops (CVPRW), 2020. https://openaccess.thecvf.com/content_CVPRW_2020/papers/w41/Nowara_A_Meta-Analysis_of_the_Impact_of_Skin_Tone_and_Gender_on_Non-Contact_Photoplethysmography_Measurements_CVPRW_2020_paper.pdf
5. Dasari, A., Arul Prakash, S. K., Jeni, L. A., & Tucker, C. S. (2021). *Evaluation of biases in remote photoplethysmography methods*. npj Digital Medicine, 4, 91. https://doi.org/10.1038/s41746-021-00462-z
6. McDuff, D. (2023). *Camera Measurement of Physiological Vital Signs*. ACM Computing Surveys, 55(9), Article 185 (preprint arXiv:2111.11547). https://doi.org/10.1145/3558518
7. Chari, P., Kabra, K., Karinca, D., Lahiri, S., Srivastava, D., Kulkarni, K., Chen, T., Cannesson, M., Jalilian, L., & Kadambi, A. (2020). *Diverse R-PPG: Camera-based Heart Rate Estimation for Diverse Subject Skin-Tones and Scenes*. arXiv:2010.12769. https://arxiv.org/abs/2010.12769
8. Ba, Y., Wang, Z., Karinca, K. D., Bozkurt, O. D., & Kadambi, A. (2022). *Style Transfer with Bio-realistic Appearance Manipulation for Skin-tone Inclusive rPPG*. IEEE ICCP 2022. https://doi.org/10.1109/ICCP54855.2022.9887649
9. Tang, J., Chen, K., Wang, Y., Shi, Y., Patel, S., McDuff, D., & Liu, X. (2023). *MMPD: Multi-Domain Mobile Video Physiology Dataset*. arXiv:2302.03840. https://arxiv.org/abs/2302.03840
10. Toye, P.-J. (2023–2025). *VitalVideos-Europe: A dataset of face videos with PPG and blood pressure ground truths*. arXiv:2306.11891. https://arxiv.org/abs/2306.11891
11. Tang, J., et al. (2024). *Camera-Based Remote Physiology Sensing for Hundreds of Subjects Across Skin Tones*. PhysioCHI / CHI 2024 Workshop, arXiv:2404.05003. https://arxiv.org/abs/2404.05003
12. U.S. Food and Drug Administration (Jan 7, 2025). *Pulse Oximeters for Medical Purposes—Non-Clinical and Clinical Performance Testing, Labeling, and Premarket Submission Recommendations; Draft Guidance for Industry and Food and Drug Administration Staff*. Federal Register, 90 FR 1150, Doc. No. 2024-31540. https://www.federalregister.gov/d/2024-31540
13. Del Bino, S., & Bernerd, F. (2013). *Variations in skin colour and the biological consequences of ultraviolet radiation exposure*. British Journal of Dermatology, 169(Suppl. 3), 33–40. https://doi.org/10.1111/bjd.12529
14. Ly, B. C. K., Dyer, E. B., Feig, J. L., Chien, A. L., & Del Bino, S. (2020). *Research Techniques Made Simple: Cutaneous Colorimetry: A Reliable Technique for Objective Skin Color Measurement*. Journal of Investigative Dermatology, 140(1), 3–12.e1. https://doi.org/10.1016/j.jid.2019.11.003
15. Ware, O. R., Dawson, J. E., Shinohara, M. M., & Taylor, S. C. (2020). *Racial Limitations of Fitzpatrick Skin Type*. Cutis, 105(2), 77–80. https://pubmed.ncbi.nlm.nih.gov/32186531/
16. Schumann, C., Olanubi, F., Wright, A., Monk, E., Jr., Heldreth, C., & Ricco, S. (2023). *Consensus and Subjectivity of Skin Tone Annotation for ML Fairness*. NeurIPS 2023 Datasets and Benchmarks Track, arXiv:2305.09073. https://arxiv.org/abs/2305.09073
17. Heldreth, C. M., Monk, E. P., Clark, A. T., Schumann, C., Eyee, X., & Ricco, S. (2024). *Which Skin Tone Measures Are the Most Inclusive? An Investigation of Skin Tone Measures for Artificial Intelligence*. ACM Journal on Responsible Computing, 1(1), Article 7. https://doi.org/10.1145/3632120
18. Yi, S., Yu, D., Zhu, Y., & Wang, W. (2024). *Illumination-robust Camera-PPG via Skin-Guided Auto-Exposure*. IEEE EMBC 2024. https://doi.org/10.1109/EMBC53108.2024.10781984
19. Wang, J., Cai, X., Shan, C., & Wang, W. (2026). *Optimize-at-Capture: Highly-adaptive Exposure Controlling for In-Vehicle Non-contact Heart-rate Monitoring*. arXiv:2605.04397. https://arxiv.org/abs/2605.04397
20. McDuff, D. J., Blackford, E. B., & Estepp, J. R. (2017). *The Impact of Video Compression on Remote Cardiac Pulse Measurement Using Imaging Photoplethysmography*. IEEE FG 2017. https://doi.org/10.1109/FG.2017.17
21. Nowara, E. M., McDuff, D., & Veeraraghavan, A. (2020). *Systematic analysis of video-based pulse measurement from compressed videos*. Biomedical Optics Express, 12(1), 494–508. https://doi.org/10.1364/BOE.408471
22. Comas, J., Ruiz, A., & Sukno, F. (2024). *Deep Pulse-Signal Magnification for remote Heart Rate Estimation in Compressed Videos*. arXiv:2405.02652. https://arxiv.org/abs/2405.02652
23. Li, X., Chen, J., Zhao, G., & Pietikäinen, M. (2014). *Remote Heart Rate Measurement From Face Videos Under Realistic Situations*. IEEE/CVF CVPR 2014, 4264–4271. https://doi.org/10.1109/CVPR.2014.543
24. Tarassenko, L., Villarroel, M., Guazzi, A., Jorge, J., Clifton, D. A., & Pugh, C. (2014). *Non-contact video-based vital sign monitoring using ambient light and auto-regressive models*. Physiological Measurement, 35(5), 807–831. https://doi.org/10.1088/0967-3334/35/5/807
25. Cheng, J., Chen, X., Xu, L., & Wang, Z. J. (2017). *Illumination Variation-Resistant Video-Based Heart Rate Measurement Using Joint Blind Source Separation and Ensemble Empirical Mode Decomposition*. IEEE Journal of Biomedical and Health Informatics, 21(5), 1422–1433. https://doi.org/10.1109/JBHI.2016.2615472
