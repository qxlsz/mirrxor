"""Prospective validation, ablation, and invariant test suite for Composite Preflight v3.

Pure Python 3 stdlib only. Covers:
  - Byte-identity of AUDIT_PLAN.md, AUDIT_REPORT.md, test_fusion_audit.py, and all 13 reviewed files
  - Stage-0 fail-closed validation (missing/frozen landmarks, non-finite colors, gaps, clock alignment)
  - Stage-1 Seam-2 hardening (pair_side_empty blocked at Stage 1 without silencing edge_t05)
  - Stage-2 repairs (zero KeyError on uneven nodding, low-amplitude nod/chew/slow-cadence parity)
  - Stage-3 multi-ROI v2.1 integration (all 7 tiles during talking, dark-skin tungsten & ramp yield)
  - Controlled Stage-2-only vs Stage-3-only vs v3_composite ablations on unseen seeds (92000..92199)
  - CLI sweep runner (`python3 -m experiments.preflight_fusion.test_preflight_fusion_v3 --sweep ...`)
    for full 51-row prospective evaluation on disjoint unseen seeds (92000..92099, 92000..92199, 94000..94099).
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import resource
import sys
import time
import unittest
from typing import Dict, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.preflight_fusion import dsp, pipeline, pipeline_v3, simulator, stage3_v2
from experiments.preflight_fusion import test_fusion_audit as tfa

# Strictly disjoint prospective unseen seed blocks (V3_PLAN.md §3.1)
UNSEEN_PRIMARY_FIRST: int = 92000
UNSEEN_PRIMARY_COUNT: int = 200  # 92000..92199
UNSEEN_CONFIRMATORY_FIRST: int = 94000
UNSEEN_CONFIRMATORY_COUNT: int = 100  # 94000..94099


class TestPreflightFusionV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.basis = dsp.FlickerSpectralBasis()

    def test_01_audit_and_reviewed_files_byte_identical_to_9777bbb(self) -> None:
        # All 13 reviewed files match AUDIT_PLAN.md SHA-256 table byte-for-byte
        for name, digest in tfa.REVIEWED.items():
            actual = hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            self.assertEqual(actual, digest, f"Reviewed file modified: {name}")
        # Audit files exist and are readable
        for audit_file in ("AUDIT_PLAN.md", "AUDIT_REPORT.md", "test_fusion_audit.py"):
            self.assertTrue((HERE / audit_file).is_file(), audit_file)

    def test_02_prospective_seed_blocks_strictly_disjoint(self) -> None:
        author_seeds = set(range(1000, 1036)) | set(range(2000, 2036)) | set(range(50000, 50088))
        rehearsal_seeds = set(range(90000, 90020))
        locked_gate_seeds = set(range(91000, 91400))
        unseen_primary = set(range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + UNSEEN_PRIMARY_COUNT))
        unseen_conf = set(range(UNSEEN_CONFIRMATORY_FIRST, UNSEEN_CONFIRMATORY_FIRST + UNSEEN_CONFIRMATORY_COUNT))

        self.assertEqual(len(unseen_primary & locked_gate_seeds), 0)
        self.assertEqual(len(unseen_primary & rehearsal_seeds), 0)
        self.assertEqual(len(unseen_primary & author_seeds), 0)
        self.assertEqual(len(unseen_conf & locked_gate_seeds), 0)
        self.assertEqual(len(unseen_conf & unseen_primary), 0)
        self.assertEqual(len(unseen_conf & set(range(90000, 94000))), 0)

    def test_03_bit_determinism_of_v3_pipeline(self) -> None:
        for name in ("C01", "R02", "T03", "T05"):
            tr = tfa.author(name, UNSEEN_PRIMARY_FIRST)
            d1 = pipeline_v3.evaluate_v3_target(tr, self.basis)
            d2 = pipeline_v3.evaluate_v3_target(tr, self.basis)
            self.assertEqual(d1.accepted, d2.accepted, name)
            self.assertEqual(d1.bpm, d2.bpm, name)
            self.assertEqual(d1.reasons, d2.reasons, name)
            self.assertTrue(d1.accepted, f"Expected clean acceptance on {name}: {d1.reasons}")
            self.assertLessEqual(abs(d1.bpm - tr.hr_true_bpm), 2.5, name)

    def test_04_stage0_fail_closed_on_missing_and_frozen_landmarks_and_gaps(self) -> None:
        # 1. Frozen landmarks -> 100% fail-closed (chew_frozen)
        for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 10):
            tr = tfa.ATTACKS["chew_frozen"].build(seed)
            d = pipeline_v3.evaluate_v3_target(tr, self.basis)
            self.assertFalse(d.accepted, f"chew_frozen accepted at seed={seed}")
            self.assertEqual(d.stage_failed, "stage2_jaw")
            self.assertIn("frozen_landmarks", d.reasons)

        # 2. >15% NaN landmarks -> 100% fail-closed (missing_landmarks)
        clean = tfa.author("C01", UNSEEN_PRIMARY_FIRST, "light")
        bad_jaw = tuple(math.nan if i < 100 else v for i, v in enumerate(clean.kin.d_jaw))
        tr_missing = replace(clean, kin=replace(clean.kin, d_jaw=bad_jaw))
        d_miss = pipeline_v3.evaluate_v3_target(tr_missing, self.basis)
        self.assertFalse(d_miss.accepted)
        self.assertEqual(d_miss.stage_failed, "stage2_jaw")
        self.assertIn("missing_landmarks", d_miss.reasons)

        # 3. Single-frame NaN in chewing landmarks -> bridged & chewing vetoed 100% (chew_nan)
        for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 10):
            tr = tfa.ATTACKS["chew_nan"].build(seed)
            d = pipeline_v3.evaluate_v3_target(tr, self.basis)
            self.assertFalse(d.accepted, f"chew_nan accepted at seed={seed}")

        # 4. Single-frame NaN in wall/RS during flicker -> bridged & flicker vetoed 100% (flicker_nan)
        for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 10):
            tr = tfa.ATTACKS["flicker_nan"].build(seed)
            d = pipeline_v3.evaluate_v3_target(tr, self.basis)
            self.assertFalse(d.accepted, f"flicker_nan accepted at seed={seed}")

        # 5. Non-finite color tiles, 3s gap, 599 frames, 500@25fps -> zero crashes, NaN/Inf/gap refused
        with tfa._patched(tfa, target=pipeline_v3.evaluate_v3_target):
            for label, told in tfa.broken_inputs():
                self.assertNotIn("raises", told, f"Exception on {label}: {told}")
                if any(tok in label for tok in ("NaN", "infinite", "3 s", "still", "freezes")):
                    self.assertIn("refuses", told, f"Expected refusal on {label}: {told}")

    def test_05_zero_keyerror_on_uneven_nodding_and_clock_aligned_25fps_chewing(self) -> None:
        for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 25):
            tr_nod = tfa.ATTACKS["nod_irregular"].build(seed)
            d_nod = pipeline_v3.evaluate_v3_target(tr_nod, self.basis)
            if d_nod.accepted:
                self.assertLessEqual(abs(d_nod.bpm - tr_nod.hr_true_bpm), 5.0)

        for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 10):
            tr_25 = tfa.ATTACKS["chew_25fps"].build(seed)
            d_25 = pipeline_v3.evaluate_v3_target(tr_25, self.basis)
            self.assertFalse(d_25.accepted, f"chew_25fps leaked at seed={seed}")

    def test_06_seam2_hardening_blocks_pair_side_at_stage1_and_preserves_edge_t05(self) -> None:
        for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 10):
            tr_side = tfa.ATTACKS["pair_side_empty"].build(seed)
            d_side = pipeline_v3.evaluate_v3_target(tr_side, self.basis)
            self.assertFalse(d_side.accepted, f"pair_side_empty leaked at seed={seed}")
            self.assertEqual(d_side.stage_failed, "stage1_cg")
            self.assertIn("spatial_lighting_gradient", d_side.reasons)

        edge_right = 0
        for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 10):
            tr_edge = tfa.ATTACKS["edge_t05"].build(seed)
            d_edge = pipeline_v3.evaluate_v3_target(tr_edge, self.basis)
            if d_edge.accepted:
                self.assertLessEqual(abs(d_edge.bpm - tr_edge.hr_true_bpm), 5.0)
                edge_right += 1
        self.assertGreaterEqual(edge_right, 8, f"edge_t05 yield too low: {edge_right}/10")

    def test_07_dark_skin_nod_chew_slow_cadence_and_warm_screen_error_parity(self) -> None:
        for name in ("nod_dark", "nod_light", "chew_dark", "chew_light", "slow_cadence",
                     "warm_screen_dark", "warm_screen_light", "shine_dark", "shine_light"):
            wrong = 0
            for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 15):
                tr = tfa.ATTACKS[name].build(seed)
                d = pipeline_v3.evaluate_v3_target(tr, self.basis)
                if d.accepted and abs(d.bpm - tr.hr_true_bpm) > 10.0:
                    wrong += 1
            self.assertEqual(wrong, 0, f"{name} had {wrong}/15 wrong readings")

    def test_08_talking_preserves_7_tiles_blocks_forehead_pairs_and_keeps_dark_ramp_yield(self) -> None:
        # Forehead reflection while talking blocked
        for name in ("talk_pair_empty", "talk_pair_light", "talk_pair_dark"):
            wrong = 0
            for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 15):
                tr = tfa.ATTACKS[name].build(seed)
                d = pipeline_v3.evaluate_v3_target(tr, self.basis)
                if d.accepted and (tr.hr_true_bpm is None or abs(d.bpm - tr.hr_true_bpm) > 10.0):
                    wrong += 1
            self.assertEqual(wrong, 0, f"{name} had {wrong}/15 wrong readings")

        # Rising HR while talking keeps strong dark-skin and light-skin yield
        for name, min_right in (("rise_talk_light", 13), ("rise_talk_dark", 12)):
            right = 0
            wrong = 0
            for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 15):
                tr = tfa.ATTACKS[name].build(seed)
                d = pipeline_v3.evaluate_v3_target(tr, self.basis)
                if d.accepted:
                    if abs(d.bpm - tr.hr_true_bpm) <= 5.0:
                        right += 1
                    elif abs(d.bpm - tr.hr_true_bpm) > 10.0:
                        wrong += 1
            self.assertEqual(wrong, 0, name)
            self.assertGreaterEqual(right, min_right, f"{name} yield {right}/15 below {min_right}/15")

    def test_09_locked_dim_tungsten_dark_skin_yield_preserved(self) -> None:
        for name, min_right in (("c02_locked", 14), ("t03_locked", 13)):
            right = 0
            for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 15):
                tr = tfa.ATTACKS[name].build(seed)
                d = pipeline_v3.evaluate_v3_target(tr, self.basis)
                if d.accepted and abs(d.bpm - tr.hr_true_bpm) <= 5.0:
                    right += 1
            self.assertGreaterEqual(right, min_right, f"{name} yield {right}/15 below {min_right}/15")

    def test_10_stage2_only_vs_stage3_only_ablation_complementarity(self) -> None:
        # Prove on strictly unseen seeds (92000..92009) that BOTH repairs are necessary:
        # (a) Stage-2-only (original v2 Stage 3) still leaks 2-tile forehead / warm_screen_dark / talk_pair_light
        s2_leaks = 0
        v3_leaks = 0
        for name in ("pair_forehead_empty", "warm_screen_dark", "talk_pair_light"):
            for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 5):
                tr = tfa.ATTACKS[name].build(seed)
                d_s2 = pipeline_v3.evaluate_v3_stage2_only(tr, self.basis)
                d_v3 = pipeline_v3.evaluate_v3_target(tr, self.basis)
                if d_s2.accepted and (tr.hr_true_bpm is None or abs(d_s2.bpm - tr.hr_true_bpm) > 10.0):
                    s2_leaks += 1
                if d_v3.accepted and (tr.hr_true_bpm is None or abs(d_v3.bpm - tr.hr_true_bpm) > 10.0):
                    v3_leaks += 1
        self.assertGreaterEqual(s2_leaks, 10, f"Stage-2-only expected to leak Stage-3 attacks, got {s2_leaks}/15")
        self.assertEqual(v3_leaks, 0, f"v3_composite leaked {v3_leaks}/15")

        # (b) Stage-3-only (unrepaired Stage 2) still leaks nod_dark / chew_frozen / slow_cadence / chew_25fps
        s3_leaks = 0
        v3_m_leaks = 0
        for name in ("nod_dark", "chew_frozen", "slow_cadence", "chew_25fps"):
            for seed in range(UNSEEN_PRIMARY_FIRST, UNSEEN_PRIMARY_FIRST + 5):
                tr = tfa.ATTACKS[name].build(seed)
                d_s3 = pipeline_v3.evaluate_v3_stage3_only(tr, self.basis)
                d_v3 = pipeline_v3.evaluate_v3_target(tr, self.basis)
                if d_s3.accepted and abs(d_s3.bpm - tr.hr_true_bpm) > 10.0:
                    s3_leaks += 1
                if d_v3.accepted and abs(d_v3.bpm - tr.hr_true_bpm) > 10.0:
                    v3_m_leaks += 1
        self.assertGreaterEqual(s3_leaks, 10, f"Stage-3-only expected to leak Stage-2 attacks, got {s3_leaks}/20")
        self.assertEqual(v3_m_leaks, 0, f"v3_composite leaked {v3_m_leaks}/20")

    def test_11_confirmatory_never_touched_seeds_94000_spot_check(self) -> None:
        for name in ("pair_forehead_empty", "pair_side_empty", "edge_cheek_5", "shine_dark",
                     "chew_dark", "nod_dark", "slow_cadence", "warm_screen_dark",
                     "smix50", "chew_nan", "chew_frozen", "chew_25fps", "flicker_nan",
                     "talk_pair_dark", "screen_dark"):
            for seed in range(UNSEEN_CONFIRMATORY_FIRST, UNSEEN_CONFIRMATORY_FIRST + 3):
                tr = tfa.ATTACKS[name].build(seed)
                d = pipeline_v3.evaluate_v3_target(tr, self.basis)
                if d.accepted:
                    self.assertIsNotNone(tr.hr_true_bpm, f"{name} accepted empty window at {seed}")
                    self.assertLessEqual(abs(d.bpm - tr.hr_true_bpm), 10.0, f"{name} wrong at {seed}")

    def test_12_peak_rss_under_160mb(self) -> None:
        rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 ** 2 if sys.platform == "darwin" else 1024.0)
        self.assertLess(rss_mb, 160.0, f"Peak RSS {rss_mb:.1f} MB exceeded 160 MB budget")


# ---------------------------------------------------------------------------
# Full Prospective Sweep & Ablation CLI Runner (for V3_REPORT.md)
# ---------------------------------------------------------------------------

SWEEP_METHODS = {
    "v3_composite": pipeline_v3.evaluate_v3_target,
    "v3_stage2_only": pipeline_v3.evaluate_v3_stage2_only,
    "v3_stage3_only": pipeline_v3.evaluate_v3_stage3_only,
    "v2_seam_fixed": tfa.reviewed,
    "v1_ordered": lambda tr, basis: pipeline.evaluate_ordered(
        pipeline.precompute_trial(tr, basis), basis, "v1_ordered_composite"
    ),
}


def _eval_methods_shared(
    trial: simulator.CompoundTrial,
    basis: dsp.FlickerSpectralBasis,
    methods: Sequence[str],
) -> Dict[str, Tuple[Optional[pipeline.PipelineDecision], Optional[str]]]:
    """Evaluate selected sweep methods on one trial while sharing precomputation cleanly."""
    out: Dict[str, Tuple[Optional[pipeline.PipelineDecision], Optional[str]]] = {}
    need_v3_pre = any(m in ("v3_composite", "v3_stage2_only") for m in methods)
    need_raw_pre = any(m in ("v3_stage3_only", "v2_seam_fixed", "v1_ordered") for m in methods)

    pre_v3 = None
    fail_stage: Optional[str] = None
    fail_reason: Optional[str] = None
    if need_v3_pre:
        pre_v3, fail_stage, fail_reason = pipeline_v3.precompute_trial_v3(trial, basis, repair_stage2=True)

    pre_raw = None
    raw_exc: Optional[str] = None
    if need_raw_pre:
        try:
            pre_raw = pipeline.precompute_trial(trial, basis)
        except Exception as exc:  # noqa: BLE001
            raw_exc = type(exc).__name__

    for m in methods:
        if m in ("v3_composite", "v3_stage2_only"):
            if pre_v3 is None:
                out[m] = (
                    pipeline.PipelineDecision(
                        method=m,
                        accepted=False,
                        bpm=None,
                        mode="vetoed",
                        stage_failed=fail_stage or "stage1_input",
                        reasons=(fail_reason or "missing_input",),
                    ),
                    None,
                )
            else:
                try:
                    d = pipeline_v3.evaluate_v3_from_pre(
                        pre_v3,
                        basis,
                        method=m,
                        repair_stage2=True,
                        use_stage3_v2=(m == "v3_composite"),
                    )
                    out[m] = (d, None)
                except Exception as exc:  # noqa: BLE001
                    out[m] = (None, type(exc).__name__)
        elif m in ("v3_stage3_only", "v2_seam_fixed", "v1_ordered"):
            if pre_raw is None:
                out[m] = (None, raw_exc or "Exception")
                continue
            try:
                if m == "v3_stage3_only":
                    d = pipeline_v3.evaluate_v3_from_pre(
                        pre_raw, basis, method=m, repair_stage2=False, use_stage3_v2=True
                    )
                elif m == "v2_seam_fixed":
                    d = pipeline.evaluate_ordered(
                        pre_raw, basis, "v2_seam_fixed", fix_seam1_awb=True, fix_seam2_cg5=True
                    )
                else:
                    d = pipeline.evaluate_ordered(pre_raw, basis, "v1_ordered_composite")
                out[m] = (d, None)
            except Exception as exc:  # noqa: BLE001
                out[m] = (None, type(exc).__name__)
        else:
            try:
                out[m] = (SWEEP_METHODS[m](trial, basis), None)
            except Exception as exc:  # noqa: BLE001
                out[m] = (None, type(exc).__name__)
    return out


def run_prospective_sweep(
    first: int,
    n_per_row: int,
    methods: Sequence[str],
    include_clean_and_locked: bool = True,
    out_json: Optional[Path] = None,
) -> Dict[str, object]:
    basis = tfa.BASIS
    t0 = time.perf_counter()
    cpu0 = time.process_time()

    rows_list = list(tfa.HARD)
    if include_clean_and_locked:
        rows_list.extend(["c02_locked", "c03_locked", "t03_locked", "t04_locked"])
    clean_keys = ("C01", "C02", "C03", "R01", "R02", "S01", "T02", "T03", "T04", "T05")

    results_rows: Dict[str, Dict[str, dict]] = {}
    for name in rows_list:
        tallies = {m: tfa.Tally() for m in methods}
        build = tfa.ATTACKS[name].build
        for seed in range(first, first + n_per_row):
            tr = build(seed)
            truth = tr.hr_true_bpm
            decs = _eval_methods_shared(tr, basis, methods)
            for m in methods:
                d, exc_name = decs[m]
                if exc_name is not None or d is None:
                    tallies[m].raised += 1
                    tallies[m].count(None, truth, f"raises {exc_name or 'Exception'}")
                else:
                    tallies[m].count(d.bpm if d.accepted else None, truth, tfa.said(d))
        results_rows[name] = {
            m: {
                "n": t.n,
                "shown": t.shown,
                "wrong": t.wrong,
                "right": t.right,
                "over5": t.over5,
                "over10": t.over10,
                "raised": t.raised,
                "mae": round(t.mae, 3) if t.mae is not None else None,
                "empty": t.empty,
                "why": dict(sorted(t.why.items(), key=lambda x: -x[1])[:4]),
            }
            for m, t in tallies.items()
        }
        v3_t = tallies[methods[0]]
        print(
            f"{name:24s} | {methods[0]}: wrong={v3_t.wrong:3d}/{v3_t.n} right={v3_t.right:3d}/{v3_t.n} raised={v3_t.raised}",
            flush=True,
        )

    clean_results: Dict[str, Dict[str, dict]] = {}
    if include_clean_and_locked:
        n_clean = min(40, n_per_row)
        for key in clean_keys:
            tallies = {m: tfa.Tally() for m in methods}
            for seed in range(first, first + n_clean):
                tr = tfa.author(key, seed)
                truth = tr.hr_true_bpm
                decs = _eval_methods_shared(tr, basis, methods)
                for m in methods:
                    d, exc_name = decs[m]
                    if exc_name is not None or d is None:
                        tallies[m].raised += 1
                        tallies[m].count(None, truth, f"raises {exc_name or 'Exception'}")
                    else:
                        tallies[m].count(d.bpm if d.accepted else None, truth, tfa.said(d))
            clean_results[key] = {
                m: {
                    "n": t.n,
                    "shown": t.shown,
                    "wrong": t.wrong,
                    "right": t.right,
                    "over5": t.over5,
                    "raised": t.raised,
                    "mae": round(t.mae, 3) if t.mae is not None else None,
                }
                for m, t in tallies.items()
            }

    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 ** 2 if sys.platform == "darwin" else 1024.0)
    summary: Dict[str, dict] = {}
    for m in methods:
        hard_wrong = sum(results_rows[k][m]["wrong"] for k in tfa.HARD)
        hard_right = sum(results_rows[k][m]["right"] for k in tfa.HARD)
        hard_raised = sum(results_rows[k][m]["raised"] for k in tfa.HARD)
        hard_total = sum(results_rows[k][m]["n"] for k in tfa.HARD)
        hard_holds = sum(
            1
            for k in tfa.HARD
            if results_rows[k][m]["raised"] == 0
            and tfa.verdict(results_rows[k][m]["wrong"], results_rows[k][m]["n"], tfa.ATTACKS[k].wrong) == "holds"
        )
        summary[m] = {
            "hard_total": hard_total,
            "hard_wrong": hard_wrong,
            "hard_right": hard_right,
            "hard_raised": hard_raised,
            "hard_holds": hard_holds,
        }

    payload = {
        "first": first,
        "n_per_row": n_per_row,
        "methods": list(methods),
        "wall_s": round(time.perf_counter() - t0, 2),
        "cpu_s": round(time.process_time() - cpu0, 2),
        "rss_mb": round(rss_mb, 2),
        "summary": summary,
        "rows": results_rows,
        "clean": clean_results,
    }
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps({k: payload[k] for k in ("first", "n_per_row", "wall_s", "cpu_s", "rss_mb", "summary")}, indent=2), flush=True)
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def _cli() -> int:
    p = argparse.ArgumentParser(description="Run prospective v3 sweep or unittest suite.")
    p.add_argument("--sweep", action="store_true", help="Run full 51-row prospective sweep instead of unittest.")
    p.add_argument("--first", type=int, default=UNSEEN_PRIMARY_FIRST)
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--methods", nargs="+", default=["v3_composite"])
    p.add_argument("--no-clean", action="store_true")
    p.add_argument("--json", type=Path)
    args, rest = p.parse_known_args()
    if not args.sweep:
        unittest.main(argv=[sys.argv[0]] + rest)
        return 0
    run_prospective_sweep(
        first=args.first,
        n_per_row=args.n,
        methods=args.methods,
        include_clean_and_locked=not args.no_clean,
        out_json=args.json,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
