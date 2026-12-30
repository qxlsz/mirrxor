"""Pure-stdlib CLI for the Green-Only Disjoint Split & Provenance Registry."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import List, Optional, Sequence

from .catalog import (
    GreenRegistryError,
    catalog_summary,
    classify_dataset,
)
from .provenance import (
    generate_model_card,
    generate_notice,
    validate_model_card,
    validate_notice,
)
from .splits import (
    DEFAULT_SPLIT_RATIOS,
    DEFAULT_SPLIT_SEED,
    ParticipantRecord,
    SplitManifest,
    SplitRatios,
    build_split_manifest,
    filter_reserved_records,
    validate_manifest,
)


def _cmd_verify_catalog(args: argparse.Namespace) -> int:
    if args.check:
        results = [classify_dataset(item) for item in args.check]
        print(json.dumps({"results": results}, indent=2, sort_keys=True))
        if any(item["allowed_track1"] != "true" for item in results):
            return 2
        return 0
    print(json.dumps(catalog_summary(), indent=2, sort_keys=True))
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "participants" in raw:
        raw_records = raw["participants"]
    elif isinstance(raw, list):
        raw_records = raw
    else:
        raise ValueError("Input JSON must be a list of participant records or {'participants': [...]}")

    records = [ParticipantRecord.from_dict(item) for item in raw_records]
    dropped_reserved = 0
    if args.drop_reserved:
        records, reserved = filter_reserved_records(records)
        dropped_reserved = len(reserved)

    ratios = SplitRatios(train=args.train_ratio, dev=args.dev_ratio, sealed_test=args.sealed_test_ratio)
    manifest = build_split_manifest(
        records,
        seed=args.seed,
        ratios=ratios,
        require_non_empty_splits=args.require_non_empty,
    )
    manifest.save_json(Path(args.output))
    summary = manifest.public_summary()
    summary["dropped_reserved_count"] = dropped_reserved
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    manifest = SplitManifest.load_json(Path(args.manifest), verify_digest=True)
    validate_manifest(manifest, verify_digest=True)
    print(json.dumps({"valid": True, "summary": manifest.public_summary()}, indent=2, sort_keys=True))
    return 0


def _cmd_generate_attribution(args: argparse.Namespace) -> int:
    manifest: Optional[SplitManifest] = None
    if args.manifest:
        manifest = SplitManifest.load_json(Path(args.manifest), verify_digest=True)
        dataset_ids: Sequence[str] = manifest.datasets
    else:
        dataset_ids = args.datasets

    notice_text = generate_notice(args.model_name, dataset_ids)
    card_text = generate_model_card(
        args.model_name,
        dataset_ids,
        split_manifest=manifest,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    notice_path = out_dir / "NOTICE"
    card_path = out_dir / "MODEL_CARD.md"
    notice_path.write_text(notice_text, encoding="utf-8")
    card_path.write_text(card_text, encoding="utf-8")

    # Immediately self-verify generated files.
    validate_notice(notice_text, dataset_ids)
    validate_model_card(
        card_text,
        dataset_ids,
        expected_manifest_digest=(None if manifest is None else manifest.manifest_digest),
    )
    print(
        json.dumps(
            {
                "notice_path": str(notice_path),
                "model_card_path": str(card_path),
                "datasets": list(dataset_ids),
                "verified": True,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _cmd_verify_attribution(args: argparse.Namespace) -> int:
    notice_text = Path(args.notice).read_text(encoding="utf-8")
    card_text = Path(args.model_card).read_text(encoding="utf-8")
    notice_res = validate_notice(notice_text, args.datasets)
    card_res = validate_model_card(
        card_text,
        args.datasets,
        expected_manifest_digest=args.manifest_digest,
    )
    print(
        json.dumps(
            {"notice": notice_res, "model_card": card_res},
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m experiments.green_splits",
        description="MirrXor Green-Only Disjoint Split & Provenance Registry CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_cat = sub.add_parser("verify-catalog", help="Inspect Green allowlist or classify dataset IDs")
    p_cat.add_argument("--check", nargs="*", default=[], help="Dataset IDs to classify")
    p_cat.set_defaults(func=_cmd_verify_catalog)

    p_build = sub.add_parser("build", help="Build deterministic disjoint Green split manifest")
    p_build.add_argument("--input", required=True, help="Input JSON of participant records")
    p_build.add_argument("--output", required=True, help="Output split manifest JSON path")
    p_build.add_argument("--seed", default=DEFAULT_SPLIT_SEED)
    p_build.add_argument("--train-ratio", type=float, default=DEFAULT_SPLIT_RATIOS.train)
    p_build.add_argument("--dev-ratio", type=float, default=DEFAULT_SPLIT_RATIOS.dev)
    p_build.add_argument(
        "--sealed-test-ratio", type=float, default=DEFAULT_SPLIT_RATIOS.sealed_test
    )
    p_build.add_argument(
        "--drop-reserved",
        action="store_true",
        help="Explicitly filter out reserved MCD-rPPG PIDs (<= 2110) before building",
    )
    p_build.add_argument(
        "--require-non-empty",
        action="store_true",
        help="Fail if any of train/dev/sealed_test is empty",
    )
    p_build.set_defaults(func=_cmd_build)

    p_audit = sub.add_parser("audit", help="Audit an existing split manifest for integrity & leakage")
    p_audit.add_argument("--manifest", required=True, help="Split manifest JSON path")
    p_audit.set_defaults(func=_cmd_audit)

    p_gen = sub.add_parser("generate-attribution", help="Generate NOTICE and Apache-2.0 MODEL_CARD.md")
    p_gen.add_argument("--model-name", required=True, help="Model name (e.g. mirrxor-browser-v2)")
    p_gen.add_argument("--datasets", nargs="+", default=["MCD-rPPG", "EMPD", "UBFC-PHYS"])
    p_gen.add_argument("--manifest", default=None, help="Optional split manifest JSON")
    p_gen.add_argument("--out-dir", required=True, help="Directory to write NOTICE and MODEL_CARD.md")
    p_gen.set_defaults(func=_cmd_generate_attribution)

    p_ver = sub.add_parser("verify-attribution", help="Validate NOTICE and Apache-2.0 MODEL_CARD.md")
    p_ver.add_argument("--notice", required=True)
    p_ver.add_argument("--model-card", required=True)
    p_ver.add_argument("--datasets", nargs="+", required=True)
    p_ver.add_argument("--manifest-digest", default=None)
    p_ver.set_defaults(func=_cmd_verify_attribution)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (GreenRegistryError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
