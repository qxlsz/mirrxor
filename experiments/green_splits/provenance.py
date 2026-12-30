"""Attribution manifest generator & validator (NOTICE + Apache-2.0 MODEL_CARD.md).

Pure Python standard library only. Enforces Track 1 clean-room release gates per:
  - 85a8af6:docs/dataset-license-release-rights.md
  - 2db8a77:experiments/browser_v1/NOTICE & MODEL_CARD.md
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .catalog import (
    LICENSE_AUDIT_SOURCE,
    AttributionValidationError,
    GreenDatasetSpec,
    LicenseViolationError,
    assert_clean_base_checkpoint,
    assert_green_dataset,
    normalize_token,
)
from .splits import SplitManifest, validate_manifest

REQUIRED_CARD_LICENSE = "apache-2.0"

# Distinctive citation anchors verified per Green dataset in NOTICE / MODEL_CARD audits.
_DATASET_CITATION_ANCHORS: Dict[str, Tuple[str, ...]] = {
    "MCD-rPPG": ("egorov", "2508.17924", "kyegorov/mcd_rppg"),
    "EMPD": ("18765701", "taiyuan"),
    "UBFC-PHYS": ("10.21227/5da0-7344", "benezeth", "meziati"),
}

_EXCLUDED_SUMMARY_DATASETS = (
    "FIT, PURE, MMPD, VIPL-HR, SCAMPS, COHFACE, RLAP-rPPG, BP4D+, "
    "HKBU-MARs, M3PD, UBFC-rPPG, MR-NIRP, PhyRec, BUAA-MIHR"
)


def _resolve_green_specs(dataset_ids: Sequence[str]) -> Tuple[GreenDatasetSpec, ...]:
    if not dataset_ids:
        raise AttributionValidationError("At least one verified Green dataset ID is required")
    resolved: Dict[str, GreenDatasetSpec] = {}
    for ds_id in dataset_ids:
        spec = assert_green_dataset(ds_id)
        resolved[spec.dataset_id] = spec
    return tuple(resolved[k] for k in sorted(resolved.keys()))


def generate_notice(
    model_name: str,
    dataset_ids: Sequence[str],
    *,
    copyright_holder: str = "MirrXor Contributors (qxlsz)",
    year: int = 2026,
    include_first_party_physics: bool = True,
) -> str:
    """Generate a deterministic Apache-2.0 + CC BY 4.0 NOTICE manifest."""
    if not isinstance(model_name, str) or not model_name.strip():
        raise AttributionValidationError("model_name must be a non-empty string")
    specs = _resolve_green_specs(dataset_ids)

    lines: List[str] = [
        f"{model_name.strip()} Clean-Room Temporal rPPG Model",
        f"Copyright (c) {year} {copyright_holder}",
        "Licensed under the Apache License, Version 2.0 (Apache-2.0).",
        "",
        "THIRD-PARTY DATASET ATTRIBUTION (GREEN PERMISSIVE TIER ONLY)",
        "",
        f"License audit reference: {LICENSE_AUDIT_SOURCE}",
        "This clean-room model was trained from scratch from random initialization using:",
    ]

    idx = 1
    if include_first_party_physics:
        lines.append(
            f"{idx}. First-party MirrXor synthetic optical physics and negative-control generators"
        )
        lines.append("   (Apache-2.0; no external rights encumbrance).")
        idx += 1

    for spec in specs:
        lines.append(
            f"{idx}. {spec.display_name} [{spec.dataset_id}], licensed under "
            f"Creative Commons Attribution 4.0 International ({spec.license_id}):"
        )
        lines.append(f"   - Canonical ID / Slug: {spec.dataset_id} ({spec.hf_card_slug})")
        lines.append(f"   - Source: {spec.source_url} ({spec.doi_or_record})")
        lines.append(f"   - Citation: {spec.citation}")
        lines.append(f"   - License: {spec.license_url}")
        lines.append(f"   - Modifications: {spec.modifications_summary}")
        idx += 1

    lines.extend(
        [
            "",
            "NO RAW BIOMETRIC DATA REDISTRIBUTION",
            "No raw video frames, face crops, contact PPG waveforms, subject IDs, or",
            "biometric embeddings are included in the distributed model artifact.",
            "",
            "ZERO RESTRICTED OR NON-COMMERCIAL DATASETS USED",
            f"No Red-tier, Yellow-tier, or internal reserved datasets (including {_EXCLUDED_SUMMARY_DATASETS})",
            "and no external pretrained checkpoints (including RhythmFormer, PhysFormer,",
            "or frozen Pulse v0.4) were used in pretraining, fine-tuning, distillation,",
            "or threshold selection.",
            "",
        ]
    )
    return "\n".join(lines)


def generate_model_card(
    model_name: str,
    dataset_ids: Sequence[str],
    *,
    split_manifest: Optional[SplitManifest] = None,
    license_id: str = REQUIRED_CARD_LICENSE,
    base_model: Optional[str] = None,
    status_note: str = (
        "Draft Model Card — Pending Independent Verification & Owner Release Sign-Off. "
        "Not yet published to Hugging Face."
    ),
) -> str:
    """Generate a deterministic Apache-2.0 Hugging Face MODEL_CARD.md with YAML frontmatter."""
    if not isinstance(model_name, str) or not model_name.strip():
        raise AttributionValidationError("model_name must be a non-empty string")
    if normalize_token(license_id) != normalize_token(REQUIRED_CARD_LICENSE):
        raise AttributionValidationError(
            f"Track 1 MODEL_CARD license must be {REQUIRED_CARD_LICENSE!r}, got {license_id!r}"
        )
    assert_clean_base_checkpoint(base_model)
    specs = _resolve_green_specs(dataset_ids)

    summary: Optional[Dict[str, Any]] = None
    if split_manifest is not None:
        validate_manifest(split_manifest, verify_digest=True)
        manifest_ds = set(split_manifest.datasets)
        requested_ds = {spec.dataset_id for spec in specs}
        if manifest_ds != requested_ds:
            raise AttributionValidationError(
                f"SplitManifest datasets {sorted(manifest_ds)} do not match requested "
                f"MODEL_CARD datasets {sorted(requested_ds)}"
            )
        summary = split_manifest.public_summary()

    yaml_slugs = sorted(spec.hf_card_slug for spec in specs)
    lines: List[str] = [
        "---",
        f"license: {REQUIRED_CARD_LICENSE}",
        "language:",
        "- en",
        "library_name: custom",
        "tags:",
        "- rppg",
        "- pulse",
        "- signal-processing",
        "- browser-ml",
        "- float32",
        "- clean-room",
        "- wellness-research",
        "datasets:",
    ]
    for slug in yaml_slugs:
        lines.append(f"- {slug}")
    if base_model and base_model.strip():
        lines.append(f"base_model: {base_model.strip()}")
    lines.extend(
        [
            "---",
            "",
            f"# {model_name.strip()} (Clean-Room Apache-2.0 rPPG Model)",
            "",
            f"> **{status_note}**",
            "",
            "## Intended Use & Safety Notice",
            "",
            "- **Intended use:** Experimental, non-clinical wellness and signal-processing research "
            "for one consenting adult sitting still in even lighting. Runs locally in client-side RAM "
            "with zero server video uploads.",
            "- **Out-of-scope / Prohibited use:** **NOT a medical device.** Do **not** use for clinical "
            "diagnosis, patient monitoring, triage, emergency care, biometric identification, "
            "surveillance, or health decisions.",
            "- **Privacy & Raw Data Boundary:** Zero raw video frames, face crops, contact PPG waveforms, "
            "or raw participant IDs are bundled in model artifacts or this card.",
            "",
            "## Clean-Room Provenance & Release Rights",
            "",
            f"`{model_name.strip()}` follows MirrXor's **Track 1 Clean-Room Public Permissive Release "
            f"Policy (`Apache-2.0`)**, audited against `{LICENSE_AUDIT_SOURCE}`:",
            "",
            "1. **Zero external pretrained weights:** Trained from scratch from random initialization. "
            "No `RhythmFormer`, `PhysFormer`, or frozen `Pulse v0.4` weights were used.",
            f"2. **Zero Red, Yellow, or Reserved datasets:** Strictly excludes {_EXCLUDED_SUMMARY_DATASETS}.",
            "3. **Zero holdout contamination:** Strictly excludes reserved MCD-rPPG FIT/pilot/replay/holdout "
            "ranks and keeps all `browser-v1` held-out evaluation participants strictly outside training "
            "(enforced by `experiments/green_splits` without disclosing raw subject IDs).",
            "",
            "## Verified Green Dataset Attribution (`CC-BY-4.0`)",
            "",
            "| Dataset | License | Source / DOI | Citation |",
            "|---|---|---|---|",
        ]
    )
    for spec in specs:
        lines.append(
            f"| **{spec.dataset_id}** (`{spec.hf_card_slug}`) | "
            f"[{spec.license_id}]({spec.license_url}) | "
            f"[{spec.doi_or_record}]({spec.source_url}) | "
            f"{spec.citation} |"
        )

    if summary is not None:
        lines.extend(
            [
                "",
                "## Disjoint Split Registry Provenance (Aggregate Counts Only)",
                "",
                f"- **Registry schema:** `{summary['schema_version']}`",
                f"- **Deterministic seed:** `{summary['seed']}`",
                f"- **Split manifest SHA-256:** `{summary['manifest_digest']}`",
                "",
                "| Dataset | Train Subjects (Sessions) | Dev Subjects (Sessions) | Sealed-Test Subjects (Sessions) |",
                "|---|---:|---:|---:|",
            ]
        )
        for ds in summary["datasets"]:
            row = summary["per_dataset"][ds]
            lines.append(
                f"| `{ds}` | "
                f"{row['train']['participants']} ({row['train']['sessions']}) | "
                f"{row['dev']['participants']} ({row['dev']['sessions']}) | "
                f"{row['sealed_test']['participants']} ({row['sealed_test']['sessions']}) |"
            )
        tot = summary["totals"]
        lines.append(
            f"| **Total** | "
            f"**{tot['train']['participants']} ({tot['train']['sessions']})** | "
            f"**{tot['dev']['participants']} ({tot['dev']['sessions']})** | "
            f"**{tot['sealed_test']['participants']} ({tot['sealed_test']['sessions']})** |"
        )

    lines.append("")
    return "\n".join(lines)


def _strip_yaml_scalar(raw: str) -> str:
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1].strip()
    # Strip trailing unquoted YAML comment.
    if " #" in text:
        text = text.split(" #", 1)[0].strip()
    return text


def parse_yaml_frontmatter(markdown_text: str) -> Tuple[Dict[str, Any], str]:
    """Pure-stdlib parser for Hugging Face YAML frontmatter (scalars and simple lists)."""
    if not isinstance(markdown_text, str):
        raise AttributionValidationError("MODEL_CARD content must be a string")
    lines = markdown_text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise AttributionValidationError("MODEL_CARD missing opening '---' YAML frontmatter fence")
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise AttributionValidationError("MODEL_CARD missing closing '---' YAML frontmatter fence")

    frontmatter: Dict[str, Any] = {}
    current_list_key: Optional[str] = None
    for raw_line in lines[1:end_idx]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- "):
            if current_list_key is None:
                raise AttributionValidationError(
                    f"Malformed YAML list item without parent key: {raw_line!r}"
                )
            frontmatter[current_list_key].append(_strip_yaml_scalar(stripped[2:]))
            continue
        if ":" not in stripped:
            raise AttributionValidationError(f"Malformed YAML frontmatter line: {raw_line!r}")
        key, rest = stripped.split(":", 1)
        key = key.strip()
        val = rest.strip()
        if not key:
            raise AttributionValidationError(f"Empty YAML key in line: {raw_line!r}")
        if not val:
            frontmatter[key] = []
            current_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            items = [_strip_yaml_scalar(part) for part in inner.split(",") if part.strip()]
            frontmatter[key] = items
            current_list_key = None
        else:
            frontmatter[key] = _strip_yaml_scalar(val)
            current_list_key = None

    body = "\n".join(lines[end_idx + 1 :])
    return frontmatter, body


def validate_notice(notice_text: str, dataset_ids: Sequence[str]) -> Dict[str, Any]:
    """Validate that a NOTICE file satisfies Apache-2.0 and CC BY 4.0 attribution rules."""
    specs = _resolve_green_specs(dataset_ids)
    if not isinstance(notice_text, str) or not notice_text.strip():
        raise AttributionValidationError("NOTICE text is empty")

    errors: List[str] = []
    lower = notice_text.lower()

    if "apache license, version 2.0" not in lower and "apache-2.0" not in lower:
        errors.append("NOTICE missing Apache License, Version 2.0 declaration")

    if "no raw video" not in lower and "no raw biometric" not in lower:
        errors.append("NOTICE missing statement prohibiting raw video/biometric redistribution")

    if "zero restricted" not in lower and "no red-tier" not in lower:
        errors.append("NOTICE missing explicit zero Red/Yellow dataset clean-room declaration")

    for spec in specs:
        if spec.license_url.lower() not in lower:
            errors.append(
                f"NOTICE missing license URL {spec.license_url!r} for {spec.dataset_id}"
            )
        has_id = (
            spec.dataset_id.lower() in lower
            or spec.hf_card_slug.lower() in lower
        )
        if not has_id:
            errors.append(f"NOTICE missing dataset identifier for {spec.dataset_id}")
        anchors = _DATASET_CITATION_ANCHORS.get(spec.dataset_id, ())
        if anchors and not any(anchor in lower for anchor in anchors):
            errors.append(
                f"NOTICE missing citation/source anchor for {spec.dataset_id} "
                f"(expected one of {anchors})"
            )

    if errors:
        raise AttributionValidationError("NOTICE validation failed:\n- " + "\n- ".join(errors))

    return {
        "valid": True,
        "datasets_verified": [spec.dataset_id for spec in specs],
        "license": "Apache-2.0",
    }


def validate_model_card(
    card_text: str,
    dataset_ids: Sequence[str],
    *,
    require_apache2: bool = True,
    expected_manifest_digest: Optional[str] = None,
    forbidden_raw_pids: Iterable[str] = (),
) -> Dict[str, Any]:
    """Validate an Apache-2.0 Hugging Face MODEL_CARD.md against Track 1 clean-room rules."""
    specs = _resolve_green_specs(dataset_ids)
    expected_ds = {spec.dataset_id for spec in specs}
    frontmatter, body = parse_yaml_frontmatter(card_text)

    errors: List[str] = []
    lower_body = body.lower()

    # 1. License frontmatter check.
    raw_license = frontmatter.get("license")
    if not isinstance(raw_license, str) or not raw_license.strip():
        errors.append("YAML frontmatter missing required 'license' field")
    elif require_apache2 and normalize_token(raw_license) != normalize_token(REQUIRED_CARD_LICENSE):
        errors.append(
            f"YAML frontmatter license must be {REQUIRED_CARD_LICENSE!r}, found {raw_license!r}"
        )

    # 2. Tainted base_model check.
    if "base_model" in frontmatter:
        raw_base = frontmatter["base_model"]
        base_values = raw_base if isinstance(raw_base, list) else [raw_base]
        for bm in base_values:
            try:
                assert_clean_base_checkpoint(str(bm))
            except LicenseViolationError as exc:
                errors.append(str(exc))

    # 3. YAML datasets allowlist & completeness check.
    raw_datasets = frontmatter.get("datasets")
    if not isinstance(raw_datasets, list) or not raw_datasets:
        errors.append("YAML frontmatter missing non-empty 'datasets' list")
        found_ds: Set[str] = set()
    else:
        found_ds = set()
        for item in raw_datasets:
            try:
                spec = assert_green_dataset(str(item))
                found_ds.add(spec.dataset_id)
            except LicenseViolationError as exc:
                errors.append(f"Disallowed dataset in YAML frontmatter: {exc}")
        missing_ds = sorted(expected_ds - found_ds)
        if missing_ds:
            errors.append(
                f"YAML frontmatter 'datasets' missing expected Green dataset(s): {missing_ds}"
            )
        extra_ds = sorted(found_ds - expected_ds)
        if extra_ds:
            errors.append(
                f"YAML frontmatter 'datasets' includes undeclared dataset(s): {extra_ds}"
            )

    # 4. Required body attributions and safety notices.
    if "not a medical device" not in lower_body and "non-clinical" not in lower_body:
        errors.append("MODEL_CARD body missing non-clinical / NOT a medical device disclaimer")
    if "biometric" not in lower_body:
        errors.append("MODEL_CARD body missing biometric identification prohibition notice")

    for spec in specs:
        if spec.license_url.lower() not in lower_body:
            errors.append(
                f"MODEL_CARD body missing CC BY 4.0 URL {spec.license_url!r} for {spec.dataset_id}"
            )
        anchors = _DATASET_CITATION_ANCHORS.get(spec.dataset_id, ())
        if anchors and not any(anchor in lower_body for anchor in anchors):
            errors.append(
                f"MODEL_CARD body missing citation/source anchor for {spec.dataset_id}"
            )

    if expected_manifest_digest is not None and expected_manifest_digest not in body:
        errors.append(
            f"MODEL_CARD body missing expected split manifest SHA-256 {expected_manifest_digest!r}"
        )

    for raw_pid in forbidden_raw_pids:
        token = str(raw_pid).strip()
        if not token:
            continue
        if re.search(rf"(?<![a-zA-Z0-9]){re.escape(token)}(?![a-zA-Z0-9])", card_text):
            errors.append(f"MODEL_CARD leaks forbidden raw participant identifier {token!r}")

    if errors:
        raise AttributionValidationError("MODEL_CARD validation failed:\n- " + "\n- ".join(errors))

    return {
        "valid": True,
        "license": str(raw_license),
        "datasets_verified": sorted(found_ds),
        "manifest_digest_verified": expected_manifest_digest is not None,
    }
