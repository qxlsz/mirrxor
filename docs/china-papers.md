# Chinese studies of tongue, face, voice and breath measurement

Checked 2026-12-28 (Pacific time). This targeted review covers Chinese-language papers and Chinese teams publishing in English, beyond gastric cancer and diabetes. Chinese titles marked **译** are descriptive translations. English glosses describe the actual task. Some journal details were available only through indexed text from the linked primary papers. No participant files or weights were downloaded and no access requests were made.

**For Mirror**, start with the Shanghai anemia protocol for paired visual measurements and EasySpiro for testing audio plus motion against an instrument. Neither establishes a benefit from adding speech to facial video for [later-day pulse tracking](paired-data.md). No reviewed study verified that combination with a timed cardiac reference. Clinical labels below describe research endpoints, not validated home tests.

## 望诊 · Face and tongue together

### 贫血女性舌面图像特征分析及风险筛查模型构建（译）

*Anemia screening from face and tongue images.* Shanghai University of Traditional Chinese Medicine and Shuguang Hospital, 2025. [Paper, methods and Table 1](https://www.besjournal.com/en/article/doi/10.3967/bes2025.047) · [DOI 10.3967/bes2025.047](https://doi.org/10.3967/bes2025.047)

- **533 women**, 152 with anemia and 381 controls. Two sets of face and tongue images per participant on a TFDA-1 device. The retained image count and handling of repeats across partitions need confirmation. Same-day blood hemoglobin below 110 g/L defined a positive case in this study.
- Internal 70/30 split. The neural network using selected features achieved test AUC 0.849 and F1 0.533. The endpoint was binary, so this result does not establish continuous hemoglobin accuracy. No independent site test identified. Makeup, pregnancy and several conditions affecting color were excluded.
- **Replication priority** — compare face alone, tongue alone and both on identical participant splits. Keep both captures together. Check performance under different lighting and cameras before considering ordinary phone photos.

## 舌诊 · Clinical severity and thyroid function

### 基于舌象及深度学习构建冠状动脉病变严重程度的分类模型

*Deep learning classification of coronary lesion severity from tongue images.* Dongzhimen Hospital, Beijing University of Chinese Medicine, 2025. [Chinese paper](https://xb.bucm.edu.cn/cn/article/doi/10.3969/j.issn.1006-2157.2025.12.009) · [DOI 10.3969/j.issn.1006-2157.2025.12.009](https://doi.org/10.3969/j.issn.1006-2157.2025.12.009)

Prospective series of **147 inpatients with coronary disease**, mean age 73. Gensini coronary stenosis scores defined mild, moderate and severe groups of 44, 53 and 50. Standardized DS01-B tongue images underwent segmentation and ResNet classification. Total image count unclear. Patients were randomly divided into 103 training and 44 test cases. ResNet-50 test AUC 0.854, accuracy 0.778. Single hospital, no external test. There was no disease-free comparison group, so this cannot estimate detection in the general population.

### 机器学习辅助舌象分析诊断桥本甲状腺炎（译）

*Thyroid function classification among people with Hashimoto’s thyroiditis.* Liaoning Provincial People’s Hospital and Lixin County People’s Hospital, Anhui, 2025. [Full text, methods and performance table](https://www.frontiersin.org/journals/medicine/articles/10.3389/fmed.2025.1673891/full) · [DOI 10.3389/fmed.2025.1673891](https://doi.org/10.3389/fmed.2025.1673891)

**120 patients** in Liaoning, 60 euthyroid and 60 hypothyroid, with an 80/20 internal split. **40 additional patients, 80 images** in Anhui. The support vector machine had internal AUC 0.894 and external AUC 0.879 (95% CI 0.751–1.000). The cohort description and discussion narrow the abstract’s broader claim about identifying Hashimoto’s. Verify the thyroid lab cutoffs, development image count, grouping of multiple images and effective denominator for the external metrics before reuse. The paper directs inquiries to the corresponding authors and cites article/supplement materials without identifying a reusable patient archive.

## 面诊 · Facial photographs against coronary imaging

| Study and English gloss | Participants and reference | Test and limits |
|---|---|---|
| 基于面部照片深度学习检测冠心病的可行性（译） · Detecting coronary disease from four facial views, 2020. [Paper](https://academic.oup.com/eurheartj/article/41/46/4400/5895010) · [DOI 10.1093/eurheartj/ehaa640](https://doi.org/10.1093/eurheartj/ehaa640) | **5,796 development + 1,013 later test patients**. Four photos stacked per person. Radiologist reading of invasive or CT angiography, at least one stenosis ≥50%. | Test AUC 0.730, sensitivity 0.80, specificity 0.54. Eight of nine test sites also supplied development patients. The pooled result mixes later recruitment and one new site. Referral population and frequent false positives limit screening claims. |
| 基于面部照片的冠心病人工智能诊断模型（译，中文原题待核） · Facial AI for coronary disease, Beijing Anzhen and Daxing hospitals, 2024. [Indexed English abstract](https://pubmed.ncbi.nlm.nih.gov/39557525/) · [DOI 10.3760/cma.j.cn112148-20240705-00370](https://doi.org/10.3760/cma.j.cn112148-20240705-00370) | **5,974 people, 84,964 photos**, four view types. Coronary angiography, exact positive threshold unverified. The separate two million pretraining images carry no study labels. | MAE model AUC 0.841. The abstract describes a random 70/30 division but reports 79,140 development and 5,824 test photos. Those counts do not match a 70/30 image split. Verify patient IDs, augmentation and test denominator. No held-out hospital established. |

## 闻诊 · Voice, cough and exhalation

### 149例慢性阻塞性肺疾病患者的语音特征研究

*Voice characteristics of 149 people with COPD.* Shanghai University of Traditional Chinese Medicine and Huadong Hospital, 2024. [Chinese PDF, pp. 1–2](https://files.sciengine.com/pdfs/1674-3849/99E2843EFA3A4C23A8B66A66B4168B1B.pdf) · [DOI 10.11842/wst.20231019004](https://doi.org/10.11842/wst.20231019004)

**149 male COPD cases and 39 hospital controls** produced five prompted vowels. Retained clip count unverified. Cases required post-bronchodilator FEV1/FVC below 0.70. Severity used percent-predicted FEV1. Two clinicians separately assessed TCM patterns. This is an acoustic group comparison with no held-out predictor or external test. It provides a Chinese elicitation protocol and a clinical reference, with limited evidence for spontaneous speech.

### 基于咳嗽声与 ResNet50 和支持向量回归的肺功能评估（译）

*Estimating spirometry from cough and biological attributes.* Lishui, Zhejiang, 2023. [Full text and data statement](https://www.nature.com/articles/s41598-023-49334-4) · [DOI 10.1038/s41598-023-49334-4](https://doi.org/10.1038/s41598-023-49334-4)

**150 individuals, 371 cough segments**. The authors report 309 training and 62 test segments and fivefold cross-validation. Spirometry targets included forced expiratory volume in one second (FEV1), forced vital capacity (FVC) and their ratio. Reported R² was 0.94 for FEV1 and 0.68 for the ratio. No external cohort identified. Confirm participant separation before using these numbers as benchmarks and compare against biological attributes alone. Data restricted, available on reasonable request to the corresponding author.

### EasySpiro：利用普通耳机和不同用力程度的呼气评估肺功能（译）

*Earphone audio and inertial measurements against spirometry.* HKUST and collaborators, 2025. [Author PDF, §§5–6](https://ericxuchi.github.io/assets/files/EasySpiro.pdf) · [DOI 10.1145/3680207.3723489](https://doi.org/10.1145/3680207.3723489)

**50 people**, 36 with disease and 14 with unknown or no disease. Repeated exhalations at different effort levels, with a coached maximum-effort maneuver and spirometer reference. Overall leave-one-person-out mean percentage errors were 8.08% for FVC and 7.12% for FEV1. No external hospital test identified. Exhalation maneuvers and earphone movement differ from room-microphone speech.

**Best documented data lead** — the [author repository](https://github.com/ERICXUCHI/EasySpiroDataset) lists paired WAV and NPY samples, `Ground_Truth.csv`, recommended values and effort labels. Use measured values for evaluation. The README describes reference samples from 50 subjects, requests contact before use and lists CC BY-NC-SA 4.0. Confirm permitted use, participant mapping and the number of released trials. Repository coverage of the entire experiment is unverified.

### 基于呼气组学的肺癌分诊工具开发与多中心验证（译）

*Lung cancer triage from exhaled volatile compounds and clinical factors.* Tianjin Chest Hospital team, 2026. [CHEST paper](https://journal.chestnet.org/article/S0012-3692%2826%2906310-5/fulltext) · [DOI 10.1016/j.chest.2026.06.067](https://doi.org/10.1016/j.chest.2026.06.067)

This study addresses the odor component of 闻诊 through chemical measurement. **5,214 symptomatic patients with radiological abnormalities**, 4,669 development and 545 at a geographically separate campus. A locked model tested blind achieved external AUC 0.850. Clinical adjudication distinguished cancer from benign disease, with pathology for benign tumors and condition-specific criteria for infections. Verify the full malignant-case reference protocol and sample counts per person. The model requires mass spectrometry and clinical inputs. The result cannot be transferred to a microphone or a healthy screening population.

## Access and remaining gaps

Except for EasySpiro’s sample repository and the access statements above, no direct participant-data release was verified for these studies. No study-specific runnable training code or trained weights were verified for any entry. Generic ResNet weights would not reproduce a clinical model. The DOI and paper links are the starting points for supplements and author contacts. Absence of a verified link does not establish that materials are unavailable.

Before comparing results, obtain the person-to-capture mapping, acquisition protocol, timing of the clinical reference and site-specific partitions. For repeated captures, report uncertainty at participant level. For multimodal studies, require a comparison against each modality and clinical covariates alone. None of these cross-sectional results establishes sensitivity to changes within one person across days.
