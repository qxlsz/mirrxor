"""Fail-closed Green-only dataset license allowlist and denied corpus registry.

Grounded read-only in:
  - 85a8af6:docs/dataset-license-release-rights.md
  - 2db8a77:experiments/browser_v1/RESULTS.md

Pure Python standard library only (Python 3.9+ compatible).
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Mapping, Optional, Tuple

LICENSE_AUDIT_SOURCE = "85a8af6:docs/dataset-license-release-rights.md"
BROWSER_V1_REFERENCE = "2db8a77:experiments/browser_v1/RESULTS.md"

PERMISSIVE_DATA_LICENSES = frozenset(
    {
        "CC-BY-4.0",
        "CC0-1.0",
        "MIT",
        "Apache-2.0",
        "BSD-3-Clause",
        "CDLA-Permissive-2.0",
    }
)

# Canonical normalized forms of permissive data licenses accepted for Track 1.
_LICENSE_CANONICAL_MAP: Dict[str, str] = {
    "ccby40": "CC-BY-4.0",
    "ccby4": "CC-BY-4.0",
    "creativecommonsattribution40": "CC-BY-4.0",
    "creativecommonsattribution40international": "CC-BY-4.0",
    "cc010": "CC0-1.0",
    "cc0": "CC0-1.0",
    "mit": "MIT",
    "apache20": "Apache-2.0",
    "apache2": "Apache-2.0",
    "apachelicense20": "Apache-2.0",
    "bsd3clause": "BSD-3-Clause",
    "cdlapermissive20": "CDLA-Permissive-2.0",
}

_DISALLOWED_LICENSE_MARKERS: Tuple[str, ...] = (
    "nc",
    "noncommercial",
    "nd",
    "noderivatives",
    "sa",
    "sharealike",
    "ruda",
    "eula",
    "dua",
    "gpl",
    "agpl",
    "lgpl",
    "proprietary",
    "restricted",
    "academic",
    "internal",
    "none",
    "unknown",
)


class GreenRegistryError(ValueError):
    """Base error for Green-only split and provenance registry violations."""


class LicenseViolationError(GreenRegistryError):
    """Raised when a Red, Yellow, Reserved, unknown, or non-permissive source is requested."""


class ReservedSubjectError(GreenRegistryError):
    """Raised when a reserved FIT/holdout/pilot subject ID enters an active split."""


class LeakageError(GreenRegistryError):
    """Raised when participant or session leakage is detected across splits."""


class DuplicateParticipantError(LeakageError):
    """Raised when a canonical participant appears more than once."""


class SessionOverlapError(LeakageError):
    """Raised when a session ID is claimed by multiple participants or splits."""


class SealedTestAccessError(GreenRegistryError):
    """Raised when sealed_test is accessed without explicit audit guardrails or touched by train/dev."""


class ManifestIntegrityError(GreenRegistryError):
    """Raised when a split manifest fails schema or SHA-256 digest verification."""


class AttributionValidationError(GreenRegistryError):
    """Raised when a NOTICE or Apache-2.0 MODEL_CARD fails required license/provenance checks."""


@dataclass(frozen=True)
class GreenDatasetSpec:
    """Verified Track 1 Green permissive facial rPPG dataset metadata."""

    dataset_id: str
    display_name: str
    license_id: str
    license_url: str
    tier: str
    hf_card_slug: str
    source_url: str
    doi_or_record: str
    citation: str
    reported_subjects: int
    reported_clips: int
    signal_reference: str
    modifications_summary: str
    notes: str
    aliases: Tuple[str, ...]


@dataclass(frozen=True)
class DeniedDatasetSpec:
    """Explicitly refused Red, Yellow, or Internal-Reserved dataset metadata."""

    dataset_id: str
    tier: str  # "Red", "Yellow", or "Reserved"
    reason: str
    aliases: Tuple[str, ...]


GREEN_DATASETS: Mapping[str, GreenDatasetSpec] = {
    "MCD-rPPG": GreenDatasetSpec(
        dataset_id="MCD-rPPG",
        display_name="Multi-Camera Dataset for Remote Photoplethysmography (MCD-rPPG)",
        license_id="CC-BY-4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        tier="Green",
        hf_card_slug="kyegorov/mcd_rppg",
        source_url="https://huggingface.co/datasets/kyegorov/mcd_rppg",
        doi_or_record="arXiv:2508.17924",
        citation=(
            'K. Egorov et al., "Gaze into the Heart: A Multi-Camera Dataset for '
            'Remote Photoplethysmography" (ACM MM 2025, arXiv:2508.17924)'
        ),
        reported_subjects=600,
        reported_clips=3600,
        signal_reference="100 Hz synchronized contact PPG + ECG + RR",
        modifications_summary=(
            "Disjoint high-ID participant partitioning (strictly excluding reserved "
            "FIT/holdout ranks 1..64, patient_id <= 2110), facial ROI RGB mean extraction, "
            "30 Hz resampling, 20 s windowing, contact PPG spectral labeling, and "
            "clean-room parameter fitting without redistributing raw video or biometric IDs."
        ),
        notes=(
            "CC BY 4.0 verified live on Hugging Face (85a8af6). Do not redistribute raw "
            "face videos or perform biometric identification."
        ),
        aliases=(
            "mcd-rppg",
            "mcd_rppg",
            "mcdrppg",
            "kyegorov/mcd_rppg",
            "kyegorov/mcd-rppg",
            "mcd",
        ),
    ),
    "EMPD": GreenDatasetSpec(
        dataset_id="EMPD",
        display_name="EMPD: Event and Multi-Modal Photoplethysmography Dataset (Taiyuan Univ. of Technology)",
        license_id="CC-BY-4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        tier="Green",
        hf_card_slug="empd",
        source_url="https://zenodo.org/records/18765701",
        doi_or_record="zenodo:18765701",
        citation=(
            'Taiyuan University of Technology, "EMPD: Multi-Modal Facial RGB and '
            'Wrist Event-Camera Photoplethysmography Dataset" (Zenodo record 18765701; '
            "acquisition description record 18794932)"
        ),
        reported_subjects=83,
        reported_clips=193,
        signal_reference="60 Hz finger PPG + 30 Hz frontal RGB (640x480)",
        modifications_summary=(
            "Participant-grouped disjoint partitioning by metadata Participants column, "
            "facial ROI RGB mean extraction, 30 Hz alignment, 20 s windowing, and "
            "clean-room parameter fitting without redistributing raw video or subject IDs."
        ),
        notes=(
            "CC BY 4.0 verified live via Zenodo API (85a8af6). Face RGB is compressed "
            "640x480; event timestamps are wrist-only."
        ),
        aliases=(
            "empd",
            "epmd",
            "empd-rppg",
            "empd_rppg",
            "zenodo:18765701",
            "zenodo/18765701",
            "18765701",
        ),
    ),
    "UBFC-PHYS": GreenDatasetSpec(
        dataset_id="UBFC-PHYS",
        display_name="UBFC-PHYS Multimodal Psychophysiological Stress Dataset (Univ. de Bourgogne)",
        license_id="CC-BY-4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        tier="Green",
        hf_card_slug="ubfc-phys",
        source_url="https://ieee-dataport.org/open-access/ubfc-phys-2",
        doi_or_record="10.21227/5da0-7344",
        citation=(
            'R. Meziati Sabour, Y. Benezeth, P. De Oliveira, J. Chappe, and F. Yang, '
            '"UBFC-Phys: A Multimodal Database For Psychophysiological Studies of Social '
            'Stress" (IEEE Transactions on Affective Computing, 2021, DOI: 10.21227/5da0-7344)'
        ),
        reported_subjects=56,
        reported_clips=168,
        signal_reference="Empatica E4 wrist BVP/EDA + frontal RGB face video (T1/T2/T3)",
        modifications_summary=(
            "Participant-grouped disjoint partitioning across all T1/T2/T3 stress tasks, "
            "facial ROI RGB mean extraction, 30 Hz alignment, 20 s windowing, and "
            "clean-room parameter fitting without redistributing raw video or subject IDs."
        ),
        notes=(
            "CC BY 4.0 verified live on IEEE DataPort (85a8af6). Wrist E4 BVP is noisier "
            "than clinical finger PPG."
        ),
        aliases=(
            "ubfc-phys",
            "ubfc_phys",
            "ubfcphys",
            "ubfc-phys-2",
            "ubfc_phys_2",
            "10.21227/5da0-7344",
        ),
    ),
}


DENIED_DATASETS: Mapping[str, DeniedDatasetSpec] = {
    "FIT": DeniedDatasetSpec(
        dataset_id="FIT",
        tier="Reserved",
        reason=(
            "Internal MirrXor benchmark/holdout lock (FIT). Strictly barred from "
            "Green training splits and public weight lineage."
        ),
        aliases=("fit", "fit-holdout", "fit_holdout", "mirrxor-fit", "mirrxor_fit"),
    ),
    "PURE": DeniedDatasetSpec(
        dataset_id="PURE",
        tier="Red",
        reason=(
            "TU Ilmenau strict academic-only gate (companies categorically refused; "
            "no open license; public HF weight release barred)."
        ),
        aliases=("pure", "pure-rppg", "pure_rppg", "tu-ilmenau-pure"),
    ),
    "MMPD": DeniedDatasetSpec(
        dataset_id="MMPD",
        tier="Red",
        reason=(
            "Tsinghua/UW Code-vs-Data trap: GitHub MIT covers code only; "
            "MMPD_Release_Agreement.pdf Clause 4 restricts use to internal academic "
            "research and bars modification and commercialization."
        ),
        aliases=("mmpd", "mmpd-rppg", "mmpd_rppg"),
    ),
    "VIPL-HR": DeniedDatasetSpec(
        dataset_id="VIPL-HR",
        tier="Red",
        reason=(
            "ICT CAS strict IRB-bound academic EULA: excludes companies, bars "
            "dissemination in any form, and prohibits commercial use."
        ),
        aliases=("vipl-hr", "vipl_hr", "viplhr", "vipl", "vipl-hr-v2"),
    ),
    "COHFACE": DeniedDatasetSpec(
        dataset_id="COHFACE",
        tier="Red",
        reason=(
            "Idiap restricted Zenodo 4081054 non-commercial EULA (license: None; "
            "permanent institutional signatory required)."
        ),
        aliases=("cohface", "idiap-cohface", "zenodo:4081054"),
    ),
    "RLAP-rPPG": DeniedDatasetSpec(
        dataset_id="RLAP-rPPG",
        tier="Red",
        reason=(
            "CCNU CC BY-NC-ND 4.0 (NoDerivatives) + DUA prohibiting secondary "
            "distribution and commercial use."
        ),
        aliases=("rlap-rppg", "rlap_rppg", "rlaprppg", "rlap", "rlap-dataset"),
    ),
    "BP4D+": DeniedDatasetSpec(
        dataset_id="BP4D+",
        tier="Red",
        reason=(
            "Binghamton institutional TTO non-profit biometric agreement; commercial "
            "and public weight release barred without TTO license."
        ),
        aliases=("bp4d+", "bp4dplus", "bp4d", "mmse-hr", "mmse_hr", "mmsehr"),
    ),
    "HKBU-MARs": DeniedDatasetSpec(
        dataset_id="HKBU-MARs",
        tier="Red",
        reason=(
            "HKBU Release Agreement explicitly prohibits redistribution, modification, "
            "and commercial usage in any form."
        ),
        aliases=("hkbu-mars", "hkbu_mars", "hkbumars", "hkbu-rppg", "hkbu"),
    ),
    "M3PD": DeniedDatasetSpec(
        dataset_id="M3PD",
        tier="Red",
        reason=(
            "Tsinghua clinical cardiovascular patient DUA Clause 4 restricts use to "
            "internal academic research and bars modification/commercialization."
        ),
        aliases=("m3pd", "m³pd", "m3pd-rppg", "m3pd_rppg"),
    ),
    "CUHK-PWH": DeniedDatasetSpec(
        dataset_id="CUHK-PWH",
        tier="Red",
        reason="Closed clinical CVD patient cohort (IRB 2023.408); no public data release.",
        aliases=("cuhk-pwh", "cuhk_pwh", "cuhk-rppg", "cuhk"),
    ),
    "SCAMPS": DeniedDatasetSpec(
        dataset_id="SCAMPS",
        tier="Yellow",
        reason=(
            "Microsoft R-UDA v1.0 §§2.1 & 5.5 explicitly define trained AI models as "
            "Results and bar use in any commercial offering; incompatible with Track 1 Apache-2.0."
        ),
        aliases=("scamps", "scamps-dataset", "scamps_dataset", "scampsdataset"),
    ),
    "UBFC-rPPG": DeniedDatasetSpec(
        dataset_id="UBFC-rPPG",
        tier="Yellow",
        reason=(
            "No formal open license stated (informal research-only sharing on author page). "
            "Barred from Track 1 Apache-2.0/MIT/CC-BY release."
        ),
        aliases=("ubfc-rppg", "ubfc_rppg", "ubfcrppg", "ubfc", "ubfc1", "ubfc2"),
    ),
    "MR-NIRP": DeniedDatasetSpec(
        dataset_id="MR-NIRP",
        tier="Yellow",
        reason="No formal open license on Rice/MERL page; barred from Track 1 permissive release.",
        aliases=("mr-nirp", "mr_nirp", "mrnirp", "mr-nirp-car", "mr-nirp-indoor"),
    ),
    "PhyRec": DeniedDatasetSpec(
        dataset_id="PhyRec",
        tier="Yellow",
        reason=(
            "NJUST Code-vs-Data trap: Apache-2.0 repo code vs non-commercial academic "
            "EULA DOCX banning product development and redistribution."
        ),
        aliases=("phyrec", "phyrec-dataset", "phyrec_dataset"),
    ),
    "BUAA-MIHR": DeniedDatasetSpec(
        dataset_id="BUAA-MIHR",
        tier="Yellow",
        reason=(
            "Beihang CC BY-NC-SA 4.0 + university-only Release Agreement banning "
            "commercial use and dissemination."
        ),
        aliases=("buaa-mihr", "buaa_mihr", "buaamihr", "mihr"),
    ),
    "ICBHI-2017": DeniedDatasetSpec(
        dataset_id="ICBHI-2017",
        tier="Yellow",
        reason="No formal open license declared (research-only portal); barred from Track 1.",
        aliases=("icbhi", "icbhi-2017", "icbhi_2017", "icbhi2017"),
    ),
    "Emilia-NV": DeniedDatasetSpec(
        dataset_id="Emilia-NV",
        tier="Yellow",
        reason="CC BY-NC-SA 4.0 (NonCommercial + ShareAlike); barred from Track 1.",
        aliases=("emilia-nv", "emilia_nv", "emilianv", "nvspeech"),
    ),
    "Nonspeech7k": DeniedDatasetSpec(
        dataset_id="Nonspeech7k",
        tier="Yellow",
        reason=(
            "Author CC BY-NC-SA 4.0 text conflicts with Zenodo API tag plus unresolved "
            "YouTube/Aigei upstream rights; barred from Track 1."
        ),
        aliases=("nonspeech7k", "non-speech-7k"),
    ),
    "ShizhenGPT": DeniedDatasetSpec(
        dataset_id="ShizhenGPT",
        tier="Yellow",
        reason="Upstream TTS/shard provenance requires audit; not an approved rPPG Green corpus.",
        aliases=("shizhengpt", "tcm-instruction-tuning-shizhengpt"),
    ),
    "WCSUH-PEDIATRIC-COUGH": DeniedDatasetSpec(
        dataset_id="WCSUH-PEDIATRIC-COUGH",
        tier="Red",
        reason="Figshare 21176197 has license=None plus sensitive pediatric clinical audio.",
        aliases=("wcsuh-pediatric-cough", "figshare:21176197", "21176197"),
    ),
}

TAINTED_CHECKPOINT_TOKENS: Tuple[str, ...] = (
    "rhythmformer",
    "physformer",
    "purecrossrhythmformer",
    "pulsev04",
    "pulse04",
    "frozenpulse",
    "viplcheckpoint",
    "mmpdcheckpoint",
    "cohfacecheckpoint",
)


def normalize_token(value: str) -> str:
    """Normalize an identifier into an alphanumeric lowercase lookup key."""
    if not isinstance(value, str):
        raise LicenseViolationError(f"Expected string identifier, got {type(value).__name__}")
    # Preserve '+' distinction for BP4D+ by turning '+' into 'plus' before stripping punctuation.
    cleaned = value.strip().lower().replace("+", "plus").replace("³", "3")
    return re.sub(r"[^a-z0-9]+", "", cleaned)


def _build_lookup_tables() -> Tuple[Dict[str, GreenDatasetSpec], Dict[str, DeniedDatasetSpec]]:
    green_lookup: Dict[str, GreenDatasetSpec] = {}
    for spec in GREEN_DATASETS.values():
        keys = {normalize_token(spec.dataset_id), normalize_token(spec.hf_card_slug)}
        keys.update(normalize_token(alias) for alias in spec.aliases)
        for key in keys:
            if key in green_lookup and green_lookup[key].dataset_id != spec.dataset_id:
                raise RuntimeError(f"Ambiguous Green alias {key!r}")
            green_lookup[key] = spec

    denied_lookup: Dict[str, DeniedDatasetSpec] = {}
    for spec in DENIED_DATASETS.values():
        keys = {normalize_token(spec.dataset_id)}
        keys.update(normalize_token(alias) for alias in spec.aliases)
        for key in keys:
            if key in green_lookup:
                raise RuntimeError(f"Denied alias {key!r} collides with Green dataset")
            denied_lookup[key] = spec

    return green_lookup, denied_lookup


_GREEN_LOOKUP, _DENIED_LOOKUP = _build_lookup_tables()


def assert_permissive_license(license_id: str) -> str:
    """Validate that a license string is an approved Track 1 permissive data license."""
    if not isinstance(license_id, str) or not license_id.strip():
        raise LicenseViolationError("Missing or empty data license (fail-closed refusal)")
    norm = normalize_token(license_id)
    if norm in _LICENSE_CANONICAL_MAP:
        canonical = _LICENSE_CANONICAL_MAP[norm]
        if canonical in PERMISSIVE_DATA_LICENSES:
            return canonical
    # Explicitly report non-permissive markers if present.
    lower_tokens = re.findall(r"[a-z0-9]+", license_id.lower())
    matched = [tok for tok in lower_tokens if tok in _DISALLOWED_LICENSE_MARKERS]
    if matched:
        raise LicenseViolationError(
            f"Non-permissive license {license_id!r} refused for Track 1 Green release "
            f"(disallowed markers: {', '.join(sorted(set(matched)))})"
        )
    raise LicenseViolationError(
        f"Unapproved data license {license_id!r} refused fail-closed; "
        f"allowed Track 1 licenses: {', '.join(sorted(PERMISSIVE_DATA_LICENSES))}"
    )


def classify_dataset(dataset_id: str) -> Dict[str, str]:
    """Read-only lookup of a dataset ID's release tier without raising."""
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        return {
            "input": str(dataset_id),
            "canonical_id": "",
            "tier": "Unknown",
            "allowed_track1": "false",
            "reason": "Empty or non-string dataset identifier",
        }
    norm = normalize_token(dataset_id)
    if norm in _GREEN_LOOKUP:
        spec = _GREEN_LOOKUP[norm]
        return {
            "input": dataset_id,
            "canonical_id": spec.dataset_id,
            "tier": spec.tier,
            "license_id": spec.license_id,
            "allowed_track1": "true",
            "reason": f"Verified Green permissive dataset ({spec.license_id}) per {LICENSE_AUDIT_SOURCE}",
        }
    if norm in _DENIED_LOOKUP:
        spec = _DENIED_LOOKUP[norm]
        return {
            "input": dataset_id,
            "canonical_id": spec.dataset_id,
            "tier": spec.tier,
            "allowed_track1": "false",
            "reason": spec.reason,
        }
    return {
        "input": dataset_id,
        "canonical_id": "",
        "tier": "Unknown",
        "allowed_track1": "false",
        "reason": (
            f"Dataset {dataset_id!r} is not in the live-verified Track 1 Green allowlist "
            f"({', '.join(sorted(GREEN_DATASETS))}); fail-closed refusal."
        ),
    }


def assert_green_dataset(
    dataset_id: str,
    declared_license: Optional[str] = None,
) -> GreenDatasetSpec:
    """Resolve and strictly enforce that dataset_id is in the Track 1 Green allowlist."""
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        raise LicenseViolationError("Empty dataset_id refused fail-closed")
    norm = normalize_token(dataset_id)
    if norm in _DENIED_LOOKUP:
        denied = _DENIED_LOOKUP[norm]
        raise LicenseViolationError(
            f"Refused non-Green dataset {dataset_id!r} (canonical={denied.dataset_id}, "
            f"tier={denied.tier}): {denied.reason}"
        )
    if norm not in _GREEN_LOOKUP:
        raise LicenseViolationError(
            f"Refused unknown/unverified dataset {dataset_id!r} (fail-closed). "
            f"Allowed Green datasets: {', '.join(sorted(GREEN_DATASETS))}"
        )
    spec = _GREEN_LOOKUP[norm]
    if declared_license is not None:
        canonical_lic = assert_permissive_license(declared_license)
        if canonical_lic != spec.license_id:
            raise LicenseViolationError(
                f"Declared license {declared_license!r} ({canonical_lic}) does not match "
                f"verified license {spec.license_id!r} for {spec.dataset_id}"
            )
    return spec


def canonicalize_dataset_id(dataset_id: str) -> str:
    """Return canonical Green dataset ID or raise LicenseViolationError."""
    return assert_green_dataset(dataset_id).dataset_id


def assert_clean_base_checkpoint(base_model: Optional[str]) -> None:
    """Refuse tainted pretrained checkpoints (e.g., RhythmFormer / PhysFormer / Pulse v0.4)."""
    if base_model is None:
        return
    if not isinstance(base_model, str):
        raise LicenseViolationError(
            f"base_model must be None or str, got {type(base_model).__name__}"
        )
    stripped = base_model.strip()
    if not stripped or stripped.lower() in {"none", "scratch", "random_init", "random-init"}:
        return
    norm = normalize_token(stripped)
    for token in TAINTED_CHECKPOINT_TOKENS:
        if token in norm:
            raise LicenseViolationError(
                f"Refused tainted pretrained checkpoint {base_model!r} "
                f"(matched {token!r}): Track 1 clean-room models must train from "
                "random initialization without Red/Yellow pretrained weights."
            )
    # Also refuse if any denied dataset name appears in the checkpoint name.
    for denied in DENIED_DATASETS.values():
        denied_tok = normalize_token(denied.dataset_id)
        if len(denied_tok) >= 4 and denied_tok in norm:
            raise LicenseViolationError(
                f"Refused base checkpoint {base_model!r} referencing non-Green dataset "
                f"{denied.dataset_id} ({denied.tier})"
            )


def catalog_summary() -> Dict[str, object]:
    """Return a JSON-serializable summary of Green allowlist and denied registries."""
    return {
        "audit_source": LICENSE_AUDIT_SOURCE,
        "browser_v1_reference": BROWSER_V1_REFERENCE,
        "green_allowlist": [
            {
                "dataset_id": spec.dataset_id,
                "license_id": spec.license_id,
                "tier": spec.tier,
                "hf_card_slug": spec.hf_card_slug,
                "source_url": spec.source_url,
                "doi_or_record": spec.doi_or_record,
                "reported_subjects": spec.reported_subjects,
                "reported_clips": spec.reported_clips,
            }
            for spec in GREEN_DATASETS.values()
        ],
        "denied_counts": {
            tier: sum(1 for spec in DENIED_DATASETS.values() if spec.tier == tier)
            for tier in ("Reserved", "Red", "Yellow")
        },
        "denied_ids": sorted(DENIED_DATASETS.keys()),
    }
