#!/usr/bin/env python3
"""Automated leakage, license, sealed-test, and attribution guard test suite.

Runs purely on Python 3.9+ stdlib, single-threaded, < 100 MB RSS, with any scratch
files routed strictly under /Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import random
import resource
import shutil
import subprocess
import sys
import unittest
import uuid

# Enforce single-threaded execution before anything else.
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SCRATCH_ROOT = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp")

from experiments.green_splits import (
    BROWSER_V1_EVAL_PIDS,
    BROWSER_V1_TRAIN_PIDS,
    DEFAULT_SPLIT_SEED,
    MCD_RESERVED_MAX_PID,
    AssignedParticipant,
    AttributionValidationError,
    DuplicateParticipantError,
    LeakageError,
    LicenseViolationError,
    ManifestIntegrityError,
    ParticipantRecord,
    ReservedSubjectError,
    SealedTestAccessError,
    SealedTestGuard,
    SessionOverlapError,
    SplitManifest,
    SplitRatios,
    assert_clean_base_checkpoint,
    assert_green_dataset,
    assert_permissive_license,
    assign_participant_split,
    build_split_manifest,
    canonicalize_dataset_id,
    canonicalize_participant_id,
    classify_dataset,
    compute_manifest_digest,
    filter_reserved_records,
    generate_model_card,
    generate_notice,
    validate_manifest,
    validate_model_card,
    validate_notice,
)


def _make_sample_green_records() -> list[ParticipantRecord]:
    """Synthetic metadata-only cohort spanning all 3 verified Green datasets (zero real files)."""
    records: list[ParticipantRecord] = []
    # MCD-rPPG: browser-v1 train anchors, browser-v1 eval PIDs, extra span PIDs, and general high-IDs.
    mcd_pids = sorted(
        set(BROWSER_V1_TRAIN_PIDS)
        | set(BROWSER_V1_EVAL_PIDS)
        | {3365, 3370, 3380, 3400, 3405}
        | set(range(2200, 2260))
    )
    for pid in mcd_pids:
        records.append(
            ParticipantRecord(
                dataset_id="MCD-rPPG",
                participant_id=str(pid),
                sessions=(f"{pid}_front_before", f"{pid}_front_after"),
                declared_license="CC-BY-4.0",
                site="samara",
            )
        )
    # EMPD: 83 synthetic participant slots matching reported cohort size.
    for i in range(1, 84):
        records.append(
            ParticipantRecord(
                dataset_id="EMPD",
                participant_id=f"p{i:03d}",
                sessions=(f"empd_p{i:03d}_clip1", f"empd_p{i:03d}_clip2"),
                declared_license="CC-BY-4.0",
                site="taiyuan",
            )
        )
    # UBFC-PHYS: 56 synthetic participant slots (s1..s56, tasks T1/T2/T3).
    for i in range(1, 57):
        records.append(
            ParticipantRecord(
                dataset_id="UBFC-PHYS",
                participant_id=f"s{i}",
                sessions=(f"s{i}_t1", f"s{i}_t2", f"s{i}_t3"),
                declared_license="CC-BY-4.0",
                site="dijon",
            )
        )
    return records


class TestLicenseAllowlist(unittest.TestCase):
    def test_green_allowlist_and_aliases_accepted(self) -> None:
        self.assertEqual(canonicalize_dataset_id("MCD-rPPG"), "MCD-rPPG")
        self.assertEqual(canonicalize_dataset_id("kyegorov/mcd_rppg"), "MCD-rPPG")
        self.assertEqual(canonicalize_dataset_id("mcd_rppg"), "MCD-rPPG")
        self.assertEqual(canonicalize_dataset_id("EMPD"), "EMPD")
        self.assertEqual(canonicalize_dataset_id("epmd"), "EMPD")
        self.assertEqual(canonicalize_dataset_id("zenodo:18765701"), "EMPD")
        self.assertEqual(canonicalize_dataset_id("UBFC-PHYS"), "UBFC-PHYS")
        self.assertEqual(canonicalize_dataset_id("ubfc_phys"), "UBFC-PHYS")
        self.assertEqual(canonicalize_dataset_id("10.21227/5da0-7344"), "UBFC-PHYS")

        for ds in ("MCD-rPPG", "EMPD", "UBFC-PHYS"):
            spec = assert_green_dataset(ds, declared_license="CC-BY-4.0")
            self.assertEqual(spec.tier, "Green")
            self.assertEqual(spec.license_id, "CC-BY-4.0")

    def test_red_yellow_reserved_and_unknown_refused(self) -> None:
        refused_ids = [
            "FIT",
            "fit_holdout",
            "PURE",
            "pure-rppg",
            "MMPD",
            "VIPL-HR",
            "vipl",
            "SCAMPS",
            "COHFACE",
            "RLAP-rPPG",
            "rlap",
            "BP4D+",
            "MMSE-HR",
            "HKBU-MARs",
            "M3PD",
            "M³PD",
            "CUHK-PWH",
            "UBFC-rPPG",
            "UBFC",  # bare UBFC must never silently map to UBFC-PHYS
            "MR-NIRP",
            "PhyRec",
            "BUAA-MIHR",
            "ICBHI-2017",
            "Emilia-NV",
            "Nonspeech7k",
            "ShizhenGPT",
            "UNKNOWN-CORPUS-2026",
            "",
        ]
        for bad_id in refused_ids:
            with self.subTest(dataset_id=bad_id):
                with self.assertRaises(LicenseViolationError):
                    assert_green_dataset(bad_id)
                info = classify_dataset(bad_id)
                self.assertEqual(info["allowed_track1"], "false")

    def test_non_permissive_licenses_and_tainted_checkpoints_refused(self) -> None:
        for bad_lic in (
            "CC-BY-NC-4.0",
            "CC-BY-NC-ND-4.0",
            "CC-BY-NC-SA-4.0",
            "R-UDA v1.0",
            "Academic EULA",
            "GPL-3.0",
            "None",
            "",
        ):
            with self.subTest(license_id=bad_lic):
                with self.assertRaises(LicenseViolationError):
                    assert_permissive_license(bad_lic)

        # License mismatch on an otherwise Green dataset must fail closed.
        with self.assertRaises(LicenseViolationError):
            assert_green_dataset("MCD-rPPG", declared_license="MIT")

        for tainted in (
            "RhythmFormer",
            "PURE_cross_RhythmFormer.pth",
            "PhysFormer-VIPL",
            "frozen_pulse_v0.4",
            "checkpoints/mmpd_pretrained.pt",
        ):
            with self.subTest(base_model=tainted):
                with self.assertRaises(LicenseViolationError):
                    assert_clean_base_checkpoint(tainted)

        # Scratch/random initialization passes cleanly.
        assert_clean_base_checkpoint(None)
        assert_clean_base_checkpoint("scratch")
        assert_clean_base_checkpoint("random-init")


class TestDeterministicSplitsAndBrowserV1Lock(unittest.TestCase):
    def test_determinism_permutation_and_monotonic_stability(self) -> None:
        records = _make_sample_green_records()
        m1 = build_split_manifest(records, require_non_empty_splits=True)

        shuffled = list(records)
        random.Random(12345).shuffle(shuffled)
        m2 = build_split_manifest(shuffled, require_non_empty_splits=True)

        self.assertEqual(m1.manifest_digest, m2.manifest_digest)
        self.assertEqual(m1.to_dict(), m2.to_dict())

        # Adding new participants never shifts existing dev/sealed_test subjects into train.
        expanded = list(records) + [
            ParticipantRecord("MCD-rPPG", str(pid), (f"{pid}_front_after",))
            for pid in range(3500, 3540)
        ]
        m3 = build_split_manifest(expanded, require_non_empty_splits=True)

        m1_map = {
            (e.dataset_id, e.participant_id): split
            for split, entries in m1.partitions.items()
            for e in entries
        }
        m3_map = {
            (e.dataset_id, e.participant_id): split
            for split, entries in m3.partitions.items()
            for e in entries
        }
        for key, prev_split in m1_map.items():
            self.assertEqual(m3_map[key], prev_split)

        # Verify all 3 datasets are populated across train, dev, and sealed_test.
        summary = m1.public_summary()
        self.assertEqual(summary["datasets"], ["EMPD", "MCD-rPPG", "UBFC-PHYS"])
        for ds in ("EMPD", "MCD-rPPG", "UBFC-PHYS"):
            for split in ("train", "dev", "sealed_test"):
                self.assertGreater(summary["per_dataset"][ds][split]["participants"], 0)

    def test_browser_v1_eval_and_train_locks_across_seeds(self) -> None:
        for seed in (DEFAULT_SPLIT_SEED, "alt-seed-alpha", "alt-seed-beta", "seed-9999"):
            for eval_pid in BROWSER_V1_EVAL_PIDS:
                split, _, pin = assign_participant_split("MCD-rPPG", eval_pid, seed=seed)
                self.assertEqual(split, "sealed_test")
                self.assertEqual(pin, "browser_v1_exact_eval_lock")
            for span_pid in range(3363, 3407):
                split, _, _ = assign_participant_split("MCD-rPPG", span_pid, seed=seed)
                self.assertNotEqual(split, "train", f"PID {span_pid} leaked into train")
            for train_pid in BROWSER_V1_TRAIN_PIDS:
                split, _, pin = assign_participant_split("MCD-rPPG", train_pid, seed=seed)
                self.assertEqual(split, "train")
                self.assertEqual(pin, "browser_v1_train_anchor_lock")

    def test_reserved_mcd_fit_pids_hard_blocked(self) -> None:
        for reserved_pid in (0, 1, 42, 1000, MCD_RESERVED_MAX_PID):
            with self.subTest(pid=reserved_pid):
                with self.assertRaises(ReservedSubjectError):
                    assign_participant_split("MCD-rPPG", reserved_pid)
                with self.assertRaises(ReservedSubjectError):
                    build_split_manifest(
                        [ParticipantRecord("MCD-rPPG", str(reserved_pid), (f"{reserved_pid}_s1",))]
                    )

        # Boundary pid 2111 is eligible.
        split, _, _ = assign_participant_split("MCD-rPPG", MCD_RESERVED_MAX_PID + 1)
        self.assertIn(split, ("train", "dev", "sealed_test"))

        # filter_reserved_records explicitly separates reserved vs eligible records.
        mixed = [
            ParticipantRecord("MCD-rPPG", "105", ("105_a",)),
            ParticipantRecord("MCD-rPPG", "2110", ("2110_a",)),
            ParticipantRecord("MCD-rPPG", "3363", ("3363_a",)),
            ParticipantRecord("EMPD", "p01", ("empd_1",)),
        ]
        eligible, reserved = filter_reserved_records(mixed)
        self.assertEqual(len(reserved), 2)
        self.assertEqual(len(eligible), 2)


class TestLeakageAndOverlapGuards(unittest.TestCase):
    def test_duplicate_participant_detection(self) -> None:
        # Exact duplicate
        with self.assertRaises(DuplicateParticipantError):
            build_split_manifest(
                [
                    ParticipantRecord("MCD-rPPG", "3363", ("3363_a",)),
                    ParticipantRecord("MCD-rPPG", "3363", ("3363_b",)),
                ]
            )
        # Leading-zero & whitespace collision on MCD-rPPG
        with self.assertRaises(DuplicateParticipantError):
            build_split_manifest(
                [
                    ParticipantRecord("MCD-rPPG", "3363", ("3363_a",)),
                    ParticipantRecord("MCD-rPPG", " 003363 ", ("3363_b",)),
                ]
            )
        # Formatting collision on UBFC-PHYS ("S01" vs "s1")
        with self.assertRaises(DuplicateParticipantError):
            build_split_manifest(
                [
                    ParticipantRecord("UBFC-PHYS", "S01", ("s1_t1",)),
                    ParticipantRecord("UBFC-PHYS", " s1 ", ("s1_t2",)),
                ]
            )
        # Formatting collision on EMPD ("P001" vs "p1")
        with self.assertRaises(DuplicateParticipantError):
            build_split_manifest(
                [
                    ParticipantRecord("EMPD", "P001", ("c1",)),
                    ParticipantRecord("EMPD", "p1", ("c2",)),
                ]
            )

    def test_session_overlap_within_and_across_participants_refused(self) -> None:
        # Duplicate session on same participant
        with self.assertRaises(SessionOverlapError):
            build_split_manifest(
                [ParticipantRecord("EMPD", "p1", ("./Clip_01.avi", "clip_01.avi"))]
            )
        # Same session claimed by two distinct participants
        with self.assertRaises(SessionOverlapError):
            build_split_manifest(
                [
                    ParticipantRecord("UBFC-PHYS", "s1", ("shared_clip.avi",)),
                    ParticipantRecord("UBFC-PHYS", "s2", ("./SHARED_CLIP.AVI",)),
                ]
            )

    def test_cross_split_participant_and_session_overlap_and_eval_leak_in_manifest(self) -> None:
        def _build_raw_manifest(train_entries, dev_entries, sealed_entries) -> SplitManifest:
            ds = sorted(
                {e.dataset_id for e in (*train_entries, *dev_entries, *sealed_entries)}
            )
            parts = {
                "train": tuple(train_entries),
                "dev": tuple(dev_entries),
                "sealed_test": tuple(sealed_entries),
            }
            payload = {
                "schema_version": "green-splits-v1",
                "seed": DEFAULT_SPLIT_SEED,
                "ratios": SplitRatios().to_dict(),
                "datasets": ds,
                "partitions": {k: [p.to_dict() for p in v] for k, v in parts.items()},
            }
            return SplitManifest(
                schema_version="green-splits-v1",
                seed=DEFAULT_SPLIT_SEED,
                ratios=SplitRatios(),
                datasets=tuple(ds),
                partitions=parts,
                manifest_digest=compute_manifest_digest(payload),
            )

        # 1. Cross-split participant overlap
        bad_part = _build_raw_manifest(
            [AssignedParticipant("EMPD", "p1", ("c1",), "train", 0.1)],
            [AssignedParticipant("EMPD", "p1", ("c2",), "dev", 0.1)],
            [],
        )
        with self.assertRaises(LeakageError):
            validate_manifest(bad_part)

        # 2. Cross-split session overlap (different participants, same session)
        bad_sess = _build_raw_manifest(
            [AssignedParticipant("EMPD", "p1", ("clip_shared",), "train", 0.1)],
            [],
            [AssignedParticipant("EMPD", "p2", ("clip_shared",), "sealed_test", 0.9)],
        )
        with self.assertRaises(SessionOverlapError):
            validate_manifest(bad_sess)

        # 3. Attempting to smuggle browser-v1 eval PID 3363 into train
        bad_v1_eval = _build_raw_manifest(
            [AssignedParticipant("MCD-rPPG", "3363", ("3363_a",), "train", 0.1)],
            [],
            [],
        )
        with self.assertRaises(LeakageError):
            validate_manifest(bad_v1_eval)

        # 4. Attempting to smuggle browser-v1 train anchor 3220 into sealed_test
        bad_v1_train = _build_raw_manifest(
            [],
            [],
            [AssignedParticipant("MCD-rPPG", "3220", ("3220_a",), "sealed_test", 0.9)],
        )
        with self.assertRaises(LeakageError):
            validate_manifest(bad_v1_train)

        # 5. Attempting to smuggle Red dataset PURE into a serialized manifest
        bad_red = _build_raw_manifest(
            [AssignedParticipant("PURE", "p1", ("s1",), "train", 0.1)],
            [],
            [],
        )
        with self.assertRaises(LicenseViolationError):
            validate_manifest(bad_red)


class TestSealedTestGuardrails(unittest.TestCase):
    def test_sealed_test_access_and_batch_guards(self) -> None:
        manifest = build_split_manifest(_make_sample_green_records(), require_non_empty_splits=True)

        # Unguarded read refused by default.
        with self.assertRaises(SealedTestAccessError):
            manifest.get_partition("sealed_test")

        # Missing or short audit reason refused.
        with self.assertRaises(SealedTestAccessError):
            manifest.get_partition("sealed_test", allow_sealed_test=True, audit_reason="short")

        # Guarded wrapper allows train/dev, blocks training batches touching sealed_test.
        guard = SealedTestGuard(manifest, max_unlocks=1)
        self.assertGreater(len(guard.train_participants()), 0)
        self.assertGreater(len(guard.dev_participants()), 0)

        # Training batch containing a sealed_test participant (even with leading zero!) is blocked.
        with self.assertRaises(SealedTestAccessError):
            guard.guard_batch(
                [ParticipantRecord("MCD-rPPG", "03363", ("fresh_session",))],
                context="browser_v2_training",
            )

        # Training batch containing a sealed_test session under another PID is blocked.
        with self.assertRaises(SealedTestAccessError):
            guard.guard_batch(
                [ParticipantRecord("MCD-rPPG", "3220", ("./3363_FRONT_AFTER",))],
                context="browser_v2_training",
            )

        # Clean training batch passes.
        guard.guard_batch(
            [ParticipantRecord("MCD-rPPG", "3220", ("3220_front_after",))],
            context="browser_v2_training",
        )

        # Single-shot unlock succeeds once, then refuses repeated unlock.
        sealed = guard.unlock_sealed_test("final_locked_browser_v2_evaluation")
        self.assertTrue(
            any(e.dataset_id == "MCD-rPPG" and e.participant_id == "3363" for e in sealed)
        )
        with self.assertRaises(SealedTestAccessError):
            guard.unlock_sealed_test("accidental_second_peek")

        self.assertEqual(guard.audit_log[-2]["action"], "approved")
        self.assertEqual(guard.audit_log[-1]["action"], "denied_max_unlocks")

    def test_manifest_digest_tamper_detection(self) -> None:
        manifest = build_split_manifest(_make_sample_green_records(), require_non_empty_splits=True)
        raw = manifest.to_dict()
        # Flip a single character in manifest_digest.
        raw["manifest_digest"] = ("0" if raw["manifest_digest"][0] != "0" else "1") + raw["manifest_digest"][1:]
        with self.assertRaises(ManifestIntegrityError):
            SplitManifest.from_dict(raw, verify_digest=True)


class TestAttributionGeneratorAndValidator(unittest.TestCase):
    def test_generate_and_validate_notice_and_apache2_model_card(self) -> None:
        manifest = build_split_manifest(_make_sample_green_records(), require_non_empty_splits=True)
        datasets = ["MCD-rPPG", "EMPD", "UBFC-PHYS"]

        notice = generate_notice("mirrxor-browser-v2", datasets)
        card = generate_model_card("mirrxor-browser-v2", datasets, split_manifest=manifest)

        notice_res = validate_notice(notice, datasets)
        self.assertTrue(notice_res["valid"])
        self.assertEqual(notice_res["datasets_verified"], ["EMPD", "MCD-rPPG", "UBFC-PHYS"])

        card_res = validate_model_card(
            card,
            datasets,
            expected_manifest_digest=manifest.manifest_digest,
            forbidden_raw_pids=("3220", "3363", "p001", "s1"),
        )
        self.assertTrue(card_res["valid"])
        self.assertEqual(card_res["license"], "apache-2.0")
        self.assertTrue(card_res["manifest_digest_verified"])

    def test_negative_attribution_and_license_checks(self) -> None:
        datasets = ["MCD-rPPG", "EMPD", "UBFC-PHYS"]
        good_notice = generate_notice("mirrxor-browser-v2", datasets)
        good_card = generate_model_card("mirrxor-browser-v2", datasets)

        # Generating with Red/Yellow dataset fails closed.
        with self.assertRaises(LicenseViolationError):
            generate_notice("bad-model", ["MCD-rPPG", "SCAMPS"])
        with self.assertRaises(LicenseViolationError):
            generate_model_card("bad-model", ["MCD-rPPG", "PURE"])
        with self.assertRaises(LicenseViolationError):
            generate_model_card("bad-model", ["MCD-rPPG"], base_model="RhythmFormer")

        # Non-Apache-2.0 license in YAML frontmatter refused.
        bad_lic_card = good_card.replace("license: apache-2.0", "license: cc-by-nc-4.0")
        with self.assertRaises(AttributionValidationError):
            validate_model_card(bad_lic_card, datasets)

        # Red dataset smuggled into YAML datasets refused.
        smuggled_card = good_card.replace("- ubfc-phys", "- ubfc-phys\n- mmpd")
        with self.assertRaises(AttributionValidationError):
            validate_model_card(smuggled_card, datasets)

        # Yellow dataset smuggled into YAML datasets refused.
        smuggled_yellow = good_card.replace("- ubfc-phys", "- ubfc-phys\n- scamps")
        with self.assertRaises(AttributionValidationError):
            validate_model_card(smuggled_yellow, datasets)

        # Tainted base_model in YAML frontmatter refused.
        tainted_base = good_card.replace("license: apache-2.0", "license: apache-2.0\nbase_model: PURE_cross_RhythmFormer")
        with self.assertRaises(AttributionValidationError):
            validate_model_card(tainted_base, datasets)

        # Missing required dataset attribution in NOTICE refused.
        stripped_notice = good_notice.replace("10.21227/5da0-7344", "removed").replace("Benezeth", "removed").replace("Meziati", "removed")
        with self.assertRaises(AttributionValidationError):
            validate_notice(stripped_notice, datasets)

        # Missing Apache-2.0 header in NOTICE refused.
        no_apache_notice = good_notice.replace("Apache License, Version 2.0", "Proprietary").replace("Apache-2.0", "Proprietary")
        with self.assertRaises(AttributionValidationError):
            validate_notice(no_apache_notice, datasets)

        # Leaked raw participant ID in MODEL_CARD refused when forbidden_raw_pids is checked.
        leaked_pid_card = good_card + "\nNote: subject 3363 was held out.\n"
        with self.assertRaises(AttributionValidationError):
            validate_model_card(leaked_pid_card, datasets, forbidden_raw_pids=("3363",))


class TestCLIEndToEndAndResourceCap(unittest.TestCase):
    def test_cli_workflow_under_scratch_tmp(self) -> None:
        run_dir = SCRATCH_ROOT / f"green_splits_test_{uuid.uuid4().hex[:12]}"
        run_dir.mkdir(parents=True, exist_ok=True)
        try:
            in_path = run_dir / "input_records.json"
            out_manifest = run_dir / "splits.json"
            attr_dir = run_dir / "attribution"

            records = _make_sample_green_records()
            # Include one reserved MCD-rPPG PID to test --drop-reserved flag.
            raw_list = [
                {
                    "dataset_id": r.dataset_id,
                    "participant_id": r.participant_id,
                    "sessions": list(r.sessions),
                    "declared_license": r.declared_license,
                    "site": r.site,
                }
                for r in records
            ]
            raw_list.append(
                {
                    "dataset_id": "MCD-rPPG",
                    "participant_id": "100",
                    "sessions": ["100_front_after"],
                    "declared_license": "CC-BY-4.0",
                }
            )
            in_path.write_text(json.dumps({"participants": raw_list}), encoding="utf-8")

            env = dict(os.environ)
            env.update(
                {
                    "OMP_NUM_THREADS": "1",
                    "OPENBLAS_NUM_THREADS": "1",
                    "MKL_NUM_THREADS": "1",
                    "VECLIB_MAXIMUM_THREADS": "1",
                }
            )

            def _run(args: list[str]) -> subprocess.CompletedProcess:
                return subprocess.run(
                    [sys.executable, "-m", "experiments.green_splits", *args],
                    cwd=str(REPO_ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )

            # 1. verify-catalog passes for Green, returns non-zero for Red/Yellow.
            r_ok = _run(["verify-catalog", "--check", "MCD-rPPG", "EMPD", "UBFC-PHYS"])
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
            r_bad = _run(["verify-catalog", "--check", "MCD-rPPG", "PURE", "SCAMPS", "FIT"])
            self.assertNotEqual(r_bad.returncode, 0)

            # 2. build without --drop-reserved fails on reserved PID 100.
            r_fail = _run(["build", "--input", str(in_path), "--output", str(out_manifest)])
            self.assertNotEqual(r_fail.returncode, 0)

            # 3. build with --drop-reserved succeeds and drops exactly 1 reserved subject.
            r_build = _run(
                [
                    "build",
                    "--input",
                    str(in_path),
                    "--output",
                    str(out_manifest),
                    "--drop-reserved",
                    "--require-non-empty",
                ]
            )
            self.assertEqual(r_build.returncode, 0, r_build.stderr)
            build_summary = json.loads(r_build.stdout)
            self.assertEqual(build_summary["dropped_reserved_count"], 1)
            digest = build_summary["manifest_digest"]

            # 4. audit succeeds on untouched manifest.
            r_audit = _run(["audit", "--manifest", str(out_manifest)])
            self.assertEqual(r_audit.returncode, 0, r_audit.stderr)

            # 5. generate-attribution + verify-attribution succeed end-to-end.
            r_gen = _run(
                [
                    "generate-attribution",
                    "--model-name",
                    "mirrxor-browser-v2",
                    "--manifest",
                    str(out_manifest),
                    "--out-dir",
                    str(attr_dir),
                ]
            )
            self.assertEqual(r_gen.returncode, 0, r_gen.stderr)

            r_ver = _run(
                [
                    "verify-attribution",
                    "--notice",
                    str(attr_dir / "NOTICE"),
                    "--model-card",
                    str(attr_dir / "MODEL_CARD.md"),
                    "--datasets",
                    "MCD-rPPG",
                    "EMPD",
                    "UBFC-PHYS",
                    "--manifest-digest",
                    digest,
                ]
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stderr)
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)

    def test_peak_rss_under_100mb(self) -> None:
        # macOS ru_maxrss is in bytes; Linux ru_maxrss is in kilobytes.
        rss_raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss_mb = rss_raw / (1024.0 * 1024.0) if sys.platform == "darwin" else rss_raw / 1024.0
        self.assertLess(rss_mb, 100.0, f"Peak RSS {rss_mb:.2f} MB exceeded 100 MB cap")


if __name__ == "__main__":
    unittest.main()
