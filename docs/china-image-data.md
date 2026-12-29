# Chinese tongue and facial image data for Mirror

Verified **2026-12-28 Pacific time** using Chinese and English primary records, public documentation, file metadata and HTTP headers. No participant files or weights downloaded, no applications submitted. Archive contents and actual access after login remain untested. Counts are from publishers unless marked as calculated.

**Start with [TonguExpert](https://www.biosino.org/TonguExpert/index) for tongue appearance and [ACNE04](https://github.com/xpwu95/LDL) for facial lesion annotation, pending rights review.** For clinical outcomes, pursue the gastric cancer study below. I could not verify an open Chinese release linking the same person's face and tongue to dated laboratory results or pathology, or an explicit grant to distribute commercial model weights trained on any candidate.

## Tongue appearance and segmentation

### TonguExpert — strongest documented release

The [Chinese Fudan announcement](https://klca.fudan.edu.cn/53/50/c11975a742224/page.htm), [study](https://pmc.ncbi.nlm.nih.gov/articles/PMC12209108/) and [BioSino portal](https://www.biosino.org/TonguExpert/index) describe 5,992 Chinese individuals and 5,992 quality-controlled, de-identified photographs. The paper reports ethics review, written informed consent and approval to publish. Secondary training, commercial use and weight sharing remain unspecified.

* The public [ZIP](https://www.biosino.org/TonguExpert/download/TonguExpertDatabase.zip) returned HTTP 200 to HEAD with 316,962,578 bytes. The [v1.1 README](https://www.biosino.org/TonguExpert/download/README.txt) lists `TongueImage/Raw`, `Mask`, `Phenotypes/L1_Labels_Manual.txt`, `L2_Labels_Predict.txt` and feature tables keyed by sample ID. Confirm mask origin before using masks as independent ground truth.
* The paper's two-expert subsets total **467 coating color, 431 body color, 786 fissure and 808 tooth-mark ratings** by summing the reported classes per task. These sets may overlap. Verify missing labels and agreement per sample. Greasiness uses a separate 1,486-image modeling source. Keep all five predicted labels and probabilities out of human-rated test targets.
* Version 1.1 lists 1,353 phenotypes including 580 added subregion features beyond the paper's 773. These are image-derived measurements. The manifest shows no blood values, pathology reports or matched facial photos.

### Other tongue sources

| Source and access | Evidence and limits |
| --- | --- |
| [BioHit TongeImageDataset](https://github.com/BioHit/TongeImageDataset) · [file metadata](https://api.github.com/repos/BioHit/TongeImageDataset/contents) | 300 device images at 576 × 768 with manual segmentations. All five parts together total 508,653,133 bytes, four 104,857,600-byte volumes `.z01`–`.z04` plus an 89,222,733-byte `.zip`. The similarly named [TongueImageDataset](https://github.com/BioHit/TongueImageDataset) master tree has only Git configuration. |
| [Chengdu University of TCM, TongueImage v1](https://data.mendeley.com/datasets/ch5j8c8vg3/1) · [file listing](https://data.mendeley.com/public-api/datasets/ch5j8c8vg3/files?folder_id=root&version=1) | Download All lists one `tongue data.zip`, 216,685,792 bytes, CC BY-NC 3.0. Description refers to segmentation models. Image count, mask pairs and checkpoint contents unverified. Treat as noncommercial. |
| [FDU/SHUTCM FDU-TCMSU](https://github.com/FDUXilly/FDU-TCMSU) | 5,600 manually segmented JPGs, many captured without guidance. Relevant for home capture. Access section says “Updating” without a working release route. Noncommercial research only, with explicit restrictions on commercial exploitation of derived data. |
| [BTBU detection v3](https://github.com/btbuIntelliSense/Intelligent-tongue-diagnosis-detection-dataset) | 6,719 images across 5,594 train, 572 validation and 553 test. 21 detection categories. Use one Baidu format, [COCO](https://pan.baidu.com/s/1H2PYhz3ObAmXUHKu25TuDw) code `b02g`, [TXT](https://pan.baidu.com/s/1ioQgU6rQ0KNqHndPyURd3w) `xh4d` or [XML](https://pan.baidu.com/s/1NAgA5AiVI2Gt9zoBDxbiHg) `qv55`. Cloud inventory, sizes and access requirements unverified. Category names alone cannot establish a lab diagnosis. |

For these four sources, unique people and consent scope remain unverified. No specific dataset license was evident for BioHit or BTBU. Confirm rights with maintainers before use.

## Facial images

* **Visible skin findings.** The [ACNE04 paper, §4 and Table 1](https://openaccess.thecvf.com/content_ICCV_2019/papers/Wu_Joint_Acne_Image_Grading_and_Counting_via_Label_Distribution_Learning_ICCV_2019_paper.pdf#page=5) reports patient consent for photography, 1,457 images (1,165 train, 292 test), 18,983 lesion boxes and expert severity grades. Distinct people, geographic composition, permission for downstream sharing and dataset license remain unclear. The [authors](https://github.com/xpwu95/LDL) link a [Drive folder](https://drive.google.com/drive/folders/18yJcHXhzOv7H89t-Lda6phheAicLqMuZ?usp=sharing) listing `Classification.tar` (1.05 GB) and `Detection.tar` (5.8 MB), plus [Baidu](https://pan.baidu.com/s/15JQlymnhnEmEt8Q5zpJQDw) code `fbrm`. Check image-to-box mapping. Do not count the two archives as separate cohorts.
* **TCM facial inspection (面诊).** The [TCM-FD authors](https://pubmed.ncbi.nlm.nih.gov/42340921/) describe facial regions and TCM syndrome elements. I found no verified public file manifest, subject count, rater protocol, consent statement or reuse terms in the abstract. Seek a deposit identifier and annotation guide from the authors before planning a benchmark.

## Clinical reference labels

* **Tongue and gastric cancer.** The [17-center study, Methods and Data sharing statement](https://pmc.ncbi.nlm.nih.gov/articles/PMC9941057/) reports 937 cancer and 1,911 comparison participants for development and internal validation, plus 294 and 521 externally. These are people. Healthy, superficial gastritis and atrophic gastritis groups had gastroscopy and pathology confirmation. The study also reports tumor markers and a separate 328/304 tongue and microbiome comparison. Do not add cohorts without checking overlap. [PRJNA752841](https://www.ncbi.nlm.nih.gov/bioproject/PRJNA752841) covers sequencing reads. **Request supporting data from the corresponding authors** and confirm availability of photos, case confirmation, numeric marker values, dates and join keys. Written consent covers investigator publication. No public image manifest, byte count or reuse license verified.
* **Face and coronary imaging.** The [nine-site Chinese study](https://academic.oup.com/eurheartj/article/41/46/4400/5895010) used four photos per patient, 5,796 development and 1,013 test patients (27,236 views calculated). Radiologists assessed ≥50% stenosis by angiography or coronary CT angiography. This is an imaging endpoint. Participants consented to photo research. No public image archive, file sizes, downstream license or established application process verified. Contact investigators about controlled access.

## Search gaps and release decision

Searched 舌象数据集, 舌苔, 舌诊, 面诊, 面色, 数据开放 and English equivalents. [ScienceDB](https://www.scidb.cn/), [Gitee](https://gitee.com/ai-tongue/) and [ModelScope](https://modelscope.cn/datasets) searches yielded no additional verifiable image release with paired clinical labels. [PolyU's repository](https://ira.lib.polyu.edu.hk/handle/10397/1250) documents tongue biometrics. A paper record alone does not establish image access.

On Hugging Face, [tongue-images-384 metadata](https://huggingface.co/api/datasets/ping5688/tongue-images-384) lists [five Parquet shards](https://huggingface.co/datasets/ping5688/tongue-images-384/tree/main/data), 466,925,495 bytes, 746/214/106 rows and three floats per label. Chinese provenance, label meaning, people, consent and license are unresolved. [TCM diagnostics](https://huggingface.co/datasets/wangekxy/tcm-diagnostics) is a text compilation.

Before training, obtain the holder's terms for the intended research or commercial use, participant permissions for secondary processing, and explicit answers on redistribution of images, annotations, supplied checkpoints and newly trained or fine-tuned weights separately. Record these against the exact release. Split by person and site, keep repeated views together and check camera and lighting differences. For clinical evaluation require dated reference measurements with units and a documented matching window. None of the inspected listings establishes repeat-day calibration for Mirror.
