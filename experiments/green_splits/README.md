# MirrXor `browser-v2` Green-Only Disjoint Split & Provenance Registry — Preregistration Lock

> **Status:** PREREGISTERED (committed and pushed prior to implementation or unit testing).  
> **Branch:** `qxlsz/sprint-green-dataset-registry`  
> **Base commit (`origin/main`):** `19f84499635ccd70deede070fec9a238de5d130d`  
> **Reference sources inspected read-only:**
> - `85a8af6:docs/dataset-license-release-rights.md` (`origin/qxlsz/sprint-bilingual-dataset-licenses`)
> - `2db8a77:experiments/browser_v1/RESULTS.md`, `NOTICE`, `MODEL_CARD.md`, `extract_mcd_green.py` (`origin/qxlsz/browser-v1-blood`)  
> **Scope:** Pure Python standard-library metadata, split registry, license/leakage guardrails, attribution generator (`NOTICE` + Apache-2.0 `MODEL_CARD.md` checks), and automated unit test suite under `experiments/green_splits/`. Zero raw video downloads, zero participant files committed, strictly single-threaded (`< 100 MB` peak RSS).

---

## 1. Motivation & Context

`mirrxor-browser-v1` (`2db8a77`) achieved **`1.35 BPM` accepted MAE** (`22/23 = 95.7%` within 5 BPM, `0/89 = 0.00%` real-clip shuffled false accepts) on 6 strictly held-out Green `MCD-rPPG` subjects (`3363, 3364, 3385, 3394, 3401, 3406`) using only 6 disjoint Green `MCD-rPPG` training subjects (`3220, 3235, 3254, 3315, 3345, 3348`) plus first-party synthetic optical physics.

Scaling clean-room **`mirrxor-browser-v2`** across all three live-verified Green permissive-license facial rPPG datasets (`MCD-rPPG`, `EMPD`, `UBFC-PHYS`) requires a fail-closed, deterministic **Green-Only Disjoint Split & Provenance Registry** that structurally prevents:
1. **License contamination** (any Red, Yellow, internal-reserved, or unknown dataset entering Track 1 Apache-2.0 / MIT / CC-BY training, dev, or sealed evaluation manifests, or any tainted pretrained checkpoint like `RhythmFormer` / `PhysFormer` entering lineage).
2. **Participant or session leakage** (duplicate participants, cross-split participant overlap, cross-split session reuse, or `browser-v1` evaluation subjects drifting into `browser-v2` training).
3. **Holdout contamination** (touching reserved `MCD-rPPG` FIT/pilot/replay/reserved ranks `1..64`, `patient_id <= 2110`, or unguarded reads of `sealed_test`).
4. **Attribution regressions** (missing CC BY 4.0 notices, missing Apache-2.0 `MODEL_CARD.md` license frontmatter, or unverified dataset slugs).

---

## 2. Preregistered Policy Locks

### 2.1 Strict Green-Only License Allowlist (Fail-Closed)

Only the three live-verified **Track 1 Green** facial rPPG datasets from `85a8af6:docs/dataset-license-release-rights.md` are permitted:

| Canonical ID | Official Source | Verified Data License | Scope & Notes |
|---|---|---|---|
| `MCD-rPPG` | Hugging Face `kyegorov/mcd_rppg` (Samara Univ. / Sber AI, ACM MM 2025) | `CC-BY-4.0` | 600 subjects, 3,600 multi-view videos, 100 Hz PPG + ECG + RR. `patient_id <= 2110` reserved/blocked. |
| `EMPD` | Zenodo `18765701` (Taiyuan Univ. of Technology) | `CC-BY-4.0` | 83 subjects, 193 frontal RGB 640×480 clips + 60 Hz finger PPG + wrist event stream. Grouped by `Participants`. |
| `UBFC-PHYS` | IEEE DataPort `10.21227/5da0-7344` (Univ. de Bourgogne, IEEE TAC 2021) | `CC-BY-4.0` | 56 subjects, 3 tasks (`T1`/`T2`/`T3`) RGB face video + Empatica E4 BVP/EDA. |

**Automated Fail-Closed Refusals:**
- **Internal Reserved (Refused):** `FIT` (MirrXor internal benchmark/holdout lock).
- **Red — Public HF Weights Barred (Refused):** `PURE`, `MMPD`, `VIPL-HR`, `COHFACE`, `RLAP-rPPG`, `BP4D+` / `MMSE-HR`, `HKBU-MARs`, `M3PD` (`M³PD`), `CUHK-PWH`, `WCSUH-PEDIATRIC-COUGH`.
- **Yellow — NC / ShareAlike / Unlicensed / Clearance Needed (Refused for Track 1 Permissive):** `SCAMPS` (`R-UDA v1.0` commercial-offering ban on `Results`), `UBFC-rPPG`, `MR-NIRP`, `PhyRec`, `BUAA-MIHR`, `ICBHI-2017`, `Emilia-NV`, `Nonspeech7k`, `ShizhenGPT`.
- **Unknown Datasets (Refused):** Any dataset ID not explicitly listed in the verified Green allowlist raises `LicenseViolationError` fail-closed.
- **Tainted Pretrained Checkpoints (Refused in Provenance / Model Card Checks):** `RhythmFormer`, `PhysFormer`, `PURE_cross_RhythmFormer`, and frozen `Pulse v0.4` weights.

### 2.2 Deterministic Hash-Seeded Participant-Grouped Partitions

- **Pure stdlib hashing:** Partition assignment uses deterministic `SHA-256(f"{seed}|{canonical_dataset_id}|{canonical_participant_id}")` mapped to `[0, 1)` (first 64 bits / `2**64`), with default lock seed `mirrxor-browser-v2-green-splits-v1` and default ratios `train=0.70`, `dev=0.15`, `sealed_test=0.15`.
- **Order-independence & monotonic growth invariance:** Independent SHA-256 bucketing guarantees that shuffling input records produces bit-for-bit identical partitions and adding new participants never moves an already-assigned `sealed_test` or `dev` participant into `train`.
- **Strict participant grouping:** Every session belonging to a `(dataset_id, participant_id)` is assigned atomically to that participant's single partition.
- **Exact `browser-v1` Disjoint Compatibility & Reserved Holdout Locks (`MCD-rPPG`):**
  1. **Reserved FIT/pilot/replay/reserved ranks `1..64` (`patient_id <= 2110`):** Strictly **blocked** from `train`, `dev`, and `sealed_test` (`ReservedSubjectError`).
  2. **`browser-v1` exact held-out eval PIDs (`3363, 3364, 3385, 3394, 3401, 3406`):** Pinned strictly to `sealed_test` (NEVER in `train` or `dev`) so `browser-v2` remains directly apples-to-apples comparable with `browser-v1`'s `1.35 BPM MAE` benchmark.
  3. **`browser-v1` eval ID span (`3363..3406` inclusive):** Strictly forbidden from `train` (any non-pinned `MCD-rPPG` PID in `3363..3406` is deterministically routed outside `train` to `dev` or `sealed_test`).
  4. **`browser-v1` training anchor PIDs (`3220, 3235, 3254, 3315, 3345, 3348`):** Pinned strictly to `train` (NEVER leaked into `dev` or `sealed_test`).

### 2.3 Required Attribution Manifest Generator & Checks

- **`NOTICE` generator & verifier:** Emits Apache-2.0 header, per-dataset CC BY 4.0 attribution (official URL/DOI, Creative Commons URL, citation, modification summary, no raw video/biometric redistribution statement), and explicit zero-taint non-Red/non-Yellow declaration.
- **`MODEL_CARD.md` generator & verifier:** Emits valid Hugging Face YAML frontmatter (`license: apache-2.0`, canonical `datasets:` list), clean-room provenance summary, split manifest SHA-256 digest & aggregate counts (zero raw subject IDs embedded in public card), non-clinical wellness/research disclaimer, and CC BY 4.0 attribution table. Validator rejects missing `license: apache-2.0`, Red/Yellow `datasets:` entries, tainted `base_model:` entries, or missing attributions/safety disclosures.

### 2.4 Leakage, License & Sealed-Test Guardrails (`test_green_splits.py`)

Automated pure-stdlib unit tests verifying:
1. Green allowlist acceptance (`MCD-rPPG`, `EMPD`, `UBFC-PHYS` + canonical aliases) and fail-closed refusal of all Red/Yellow/Reserved (`FIT`, `PURE`, `MMPD`, `VIPL-HR`, `SCAMPS`, `COHFACE`, `RLAP-rPPG`, `UBFC-rPPG`, etc.) and unknown datasets.
2. Duplicate participant detection (including leading-zero / whitespace / case collisions).
3. Cross-split participant overlap refusal and cross-split session overlap refusal (including distinct participants claiming the same session ID).
4. Reserved `MCD-rPPG` PID (`<= 2110`) refusal and `browser-v1` eval PID (`3363..3406`) non-train + exact eval PID (`3363, 3364, 3385, 3394, 3401, 3406`) `sealed_test` pinning.
5. `SealedTestGuard` enforcement (default read refusal, empty audit-reason refusal, explicit training-batch contamination refusal, and SHA-256 manifest tamper detection).
6. `NOTICE` and Apache-2.0 `MODEL_CARD.md` generation + negative validation tests.
7. Single-threaded pure-stdlib execution with peak RSS strictly `< 100 MB` and temp scratch strictly under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`.

---

## 3. Preregistered Acceptance Gates

| Gate | Requirement |
|---|---|
| **G1 (License Fail-Closed)** | 100% of Red, Yellow, Reserved (`FIT`), and unknown dataset IDs rejected; only `MCD-rPPG`, `EMPD`, `UBFC-PHYS` accepted for Track 1 Green. |
| **G2 (Determinism & Grouping)** | Bit-for-bit identical partitions across repeated runs and input permutations; zero participant or session overlap across `train` / `dev` / `sealed_test`. |
| **G3 (`browser-v1` & Holdout Lock)** | Zero `MCD-rPPG` `patient_id <= 2110` in any active split; `3363..3406` strictly outside `train` with `{3363, 3364, 3385, 3394, 3401, 3406}` pinned to `sealed_test`; `{3220, 3235, 3254, 3315, 3345, 3348}` pinned to `train`. |
| **G4 (Sealed-Test Guardrails)** | Default access to `sealed_test` raises `SealedTestAccessError`; manifest tamper breaks SHA-256 digest verification. |
| **G5 (Attribution & License Checks)** | Generated `NOTICE` and Apache-2.0 `MODEL_CARD.md` pass all validation checks; tampered cards (missing Apache-2.0, smuggled Red/Yellow dataset, tainted `base_model`, missing citation) fail closed. |
| **G6 (Resource & Stdlib Cap)** | Zero third-party Python dependencies; single-threaded; peak RSS `< 100 MB`; zero bulk data downloads or committed participant files. |

---

## 4. Implementation & Verification Record

- **Preregistration commit:** `3465a8e` (pushed prior to implementation).
- **Modules:**
  - `experiments/green_splits/catalog.py`: Fail-closed Green allowlist (`MCD-rPPG`, `EMPD`, `UBFC-PHYS`), explicit Red/Yellow/Reserved denied catalog (`20` corpus families incl. `FIT`, `PURE`, `MMPD`, `VIPL-HR`, `SCAMPS`, `COHFACE`, `RLAP-rPPG`, `UBFC-rPPG`), permissive license verifier, and tainted pretrained checkpoint guard (`RhythmFormer`, `PhysFormer`, `Pulse v0.4`).
  - `experiments/green_splits/splits.py`: Deterministic SHA-256 participant-grouped Train / Dev / Sealed-Test engine (`SplitManifest`, `SealedTestGuard`), MCD-rPPG reserved FIT exclusion (`patient_id <= 2110`), `browser-v1` eval compatibility locks (`{3363, 3364, 3385, 3394, 3401, 3406}` pinned to `sealed_test`, span `3363..3406` forbidden in `train`, `{3220, 3235, 3254, 3315, 3345, 3348}` pinned to `train`), duplicate participant & session overlap detection, and SHA-256 manifest digest verification.
  - `experiments/green_splits/provenance.py`: Deterministic `NOTICE` and Apache-2.0 `MODEL_CARD.md` generator and pure-stdlib YAML/body validator (verified compatible with `2db8a77:experiments/browser_v1/NOTICE` and `MODEL_CARD.md`).
  - `experiments/green_splits/cli.py` & `__main__.py`: Pure-stdlib CLI (`verify-catalog`, `build`, `audit`, `generate-attribution`, `verify-attribution`).
  - `experiments/green_splits/test_green_splits.py`: `15` automated leakage, license, sealed-test, attribution, CLI, and `< 100 MB` RSS unit tests.

### CLI Usage

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python3 -m experiments.green_splits verify-catalog
python3 -m experiments.green_splits build --input participants.json --output /Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/splits.json --drop-reserved --require-non-empty
python3 -m experiments.green_splits audit --manifest /Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/splits.json
python3 -m experiments.green_splits generate-attribution --model-name mirrxor-browser-v2 --manifest /Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/splits.json --out-dir /Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/attr
python3 -m unittest experiments/green_splits/test_green_splits.py -v
```

### Gate Outcome

All 6 preregistered gates (**G1–G6**) **PASS**: `15 / 15` unit tests passing in `~0.37 s`, pure Python 3.9+ stdlib verified via AST import check, peak RSS `~19.7 MB` (`< 100 MB`), zero bulk video downloads, zero participant files committed.

