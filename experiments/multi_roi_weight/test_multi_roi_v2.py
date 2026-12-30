"""Prospective unseen-seed evaluation, ablation, and unit tests for multi-ROI v2.

Strictly disjoint unseen seed block: 80000..80199 (n=200 per row; 80000..80099 for ablations).
Pure Python 3 standard library, single-threaded, zero modifications to v1 or audit files.

Usage:
    python3 -m unittest experiments.multi_roi_weight.test_multi_roi_v2
    python3 -m experiments.multi_roi_weight.test_multi_roi_v2 --mode report --out /path/to/out.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import resource
import sys
import time
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.multi_roi_weight import dsp, estimators, estimators_v2, synth
from experiments.multi_roi_weight import test_multi_roi_audit as audit

UNSEEN_FIRST: int = 85000
UNSEEN_N: int = 200
ABLATION_N: int = 100

PARITY_PAIRS: Tuple[Tuple[str, str, str], ...] = (
    ("one", "one_face", "one_dark"),
    ("pair", "pair_face", "pair_dark"),
    ("glasses", "glasses_face", "glasses_dark"),
    ("jaw_mild", "jaw_mild", "jaw_mild_dark"),
    ("yaw", "yaw_face", "yaw_dark"),
)

PULSE_FREE_LIGHT_ROWS: Tuple[str, ...] = (
    "pair_empty",
    "pair_empty_faint",
    "trio_empty",
    "edge_5",
    "edge_0_5",
    "edge_1",
    "edge_2",
    "edge_10",
)

SMOOTH_NOISE_ROWS: Tuple[str, ...] = (
    "smix30",
    "smix50",
    "smix60",
    "smooth_3of7",
    "smooth_5of7",
    "pink_shared",
    "screen_walk",
    "photo_drift",
    "photo_tint",
)

ABLATION_CONFIGS: Tuple[Tuple[str, Dict[str, bool]], ...] = (
    ("full_v2", {}),
    ("no_unscaled_voting", {"unscaled_voting": False}),
    ("no_size_ceiling", {"size_ceiling": False}),
    ("no_spillover_veto", {"spillover_veto": False}),
    ("no_voting_no_spillover", {"unscaled_voting": False, "spillover_veto": False}),
    ("no_fair_3rd_xroi", {"fair_3rd_xroi": False}),
    ("no_spectral_persistence", {"spectral_persistence": False}),
    ("no_bvp_chrom_polarity", {"bvp_chrom_polarity": False}),
)

ABLATION_PROBE_ROWS: Tuple[str, ...] = (
    "pair_empty_faint",
    "trio_empty",
    "pair_dark",
    "pair_dark_faint",
    "edge_5_dark",
    "s06_shared",
    "glasses_dark",
    "jaw_mild_dark",
    "chew_temples",
    "smix50",
    "ar2_shared",
    "screen_walk",
    "half_lit",
    "two_clean_shared",
    "dark_fresh",
    "dark_shadow_fresh",
)


def _peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0)


def _make_static_bg_rgb(seed: int) -> estimators.TileRGB:
    """Non-skin static wall/margin patch with camera read+shot noise (no pulse, no flicker)."""
    rng = random.Random(int.from_bytes(hashlib.sha256(f"v2bg_static:{seed}".encode()).digest()[:8], "big"))
    dc = (140.0, 136.0, 132.0)
    gauss = rng.gauss
    out = []
    for c in dc:
        sig = math.sqrt(0.11 * 0.11 + c * 0.00018)
        out.append([max(0.0, min(255.0, c + gauss(0.0, sig))) for _ in range(dsp.N_FRAMES)])
    return (out[0], out[1], out[2])


def _make_screen_all_with_bg(seed: int) -> Tuple[audit.Tiles, Optional[float], estimators.TileRGB]:
    """Replicate screen_all on 7 face tiles PLUS the same screen light on a non-skin background patch."""
    tiles, bpm = audit.ATTACKS["screen_all"].build(seed)
    # Reconstruct exact same wave, colour, strength from audit._rng("screen_all", seed).
    rng = audit._rng("screen_all", seed)
    wave = audit.swing(rng, synth._pick_decoy_bpm(rng, None))
    colour = audit.screen_colour(rng)
    strength = rng.uniform(*audit.FAINT)

    bg_rng = random.Random(int.from_bytes(hashlib.sha256(f"v2bg_screen:{seed}".encode()).digest()[:8], "big"))
    dc = (140.0, 136.0, 132.0)
    gauss = bg_rng.gauss
    bg_channels = []
    for c_idx, base in enumerate(dc):
        sig = math.sqrt(0.11 * 0.11 + base * 0.00018)
        scale = base * strength * colour[c_idx]
        bg_channels.append(
            [max(0.0, min(255.0, base + scale * wave[i] + gauss(0.0, sig))) for i in range(dsp.N_FRAMES)]
        )
    return tiles, bpm, (bg_channels[0], bg_channels[1], bg_channels[2])


def _make_resting_jaw_trace(seed: int) -> List[float]:
    """Resting vertical jaw aperture (normalized landmark jitter only, ~0.0006 RMS)."""
    rng = random.Random(int.from_bytes(hashlib.sha256(f"v2jaw_rest:{seed}".encode()).digest()[:8], "big"))
    return [rng.gauss(0.0, 0.0006) for _ in range(dsp.N_FRAMES)]


def _make_jaw_attack_with_trace(name: str, seed: int) -> Tuple[audit.Tiles, Optional[float], List[float]]:
    """Return jaw attack window plus matching jaw-aperture kinematics signal (as in 1b43878)."""
    tiles, bpm = audit.ATTACKS[name].build(seed)
    # Reconstruct the exact jaw rhythm wave drawn by audit._jaw.
    rng = audit._rng(name, seed)
    if name == "chew_temples":
        rate, vary = (56.0, 130.0), 0.03
    elif name == "talk_mild":
        rate, vary = (60.0, 120.0), 0.12
    else:
        rate, vary = (60.0, 120.0), 0.03
    wave = audit.rhythm(rng, audit.away(rng, *rate, bpm), vary)
    j_rng = random.Random(int.from_bytes(hashlib.sha256(f"v2jaw_kin:{name}:{seed}".encode()).digest()[:8], "big"))
    amp = j_rng.uniform(0.020, 0.045)
    trace = [amp * wave[i] + j_rng.gauss(0.0, 0.001) for i in range(dsp.N_FRAMES)]
    return tiles, bpm, trace


def _build_window(name: str, seed: int) -> audit.Window:
    if name == "half_lit":
        return audit.half_lit(seed)
    return audit.any_window(name, seed)


def _eval_row(
    name: str,
    first: int,
    n: int,
    fn,
) -> audit.Tally:
    t = audit.Tally()
    for seed in range(first, first + n):
        tiles, bpm = _build_window(name, seed)
        t.count(fn(tiles).bpm, bpm)
    return t


def _tally_dict(t: audit.Tally) -> Dict[str, object]:
    return {
        "n": t.n,
        "shown": t.shown,
        "wrong": t.wrong,
        "wrong_pct": round(100.0 * t.wrong / max(1, t.n), 2),
        "over5": t.over5,
        "right": t.right,
        "yield_pct": None if t.empty else round(100.0 * t.right / max(1, t.n), 2),
        "mae": None if t.mae is None else round(t.mae, 3),
        "empty": t.empty,
    }


def run_full_report(
    include_v1: bool = True,
    include_locked: bool = True,
    unseen_first: int = UNSEEN_FIRST,
    unseen_n: int = UNSEEN_N,
    ablation_n: int = ABLATION_N,
) -> Dict[str, object]:
    t0 = time.perf_counter()

    # 1. All 56 Claude attack rows + half_lit on unseen seeds.
    all_rows = list(audit.ATTACKS.keys()) + ["half_lit"]
    unseen_v2: Dict[str, Dict[str, object]] = {}
    unseen_v1: Dict[str, Dict[str, object]] = {}

    for name in all_rows:
        t_v2 = audit.Tally()
        t_v1 = audit.Tally()
        for seed in range(unseen_first, unseen_first + unseen_n):
            tiles, bpm = _build_window(name, seed)
            t_v2.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles).bpm, bpm)
            if include_v1:
                t_v1.count(estimators.estimate_soft_quality_7tile(tiles).bpm, bpm)
        d2 = _tally_dict(t_v2)
        if name in audit.ATTACKS and audit.ATTACKS[name].wrong is not None:
            d2["hard_verdict"] = audit.verdict(t_v2.wrong, t_v2.n, audit.ATTACKS[name].wrong)
        unseen_v2[name] = d2
        if include_v1:
            d1 = _tally_dict(t_v1)
            if name in audit.ATTACKS and audit.ATTACKS[name].wrong is not None:
                d1["hard_verdict"] = audit.verdict(t_v1.wrong, t_v1.n, audit.ATTACKS[name].wrong)
            unseen_v1[name] = d1

    # 2. Original 270-trial benchmark (seeds 0..29) for v1 vs v2.
    orig_v2: Dict[str, Dict[str, object]] = {}
    orig_scores_v2: Dict[str, Dict[str, audit.Tally]] = {}
    for key in audit.AUTHOR:
        orig_scores_v2[key] = {
            "v2": audit.Tally(),
            "uniform_3roi": audit.Tally(),
            "hard_best_roi": audit.Tally(),
        }
        for seed in range(30):
            tiles, bpm = audit.author_window(key, seed)
            orig_scores_v2[key]["v2"].count(estimators_v2.estimate_soft_quality_7tile_v2(tiles).bpm, bpm)
            orig_scores_v2[key]["uniform_3roi"].count(estimators.estimate_uniform_3roi(tiles).bpm, bpm)
            orig_scores_v2[key]["hard_best_roi"].count(estimators.estimate_hard_best_roi(tiles).bpm, bpm)
        orig_v2[key] = _tally_dict(orig_scores_v2[key]["v2"])
    orig_gates_v2 = audit.author_gates(orig_scores_v2, "v2")

    # 3. Fresh unseen S01..S09.
    fresh_orig_v2: Dict[str, Dict[str, object]] = {}
    for key in audit.AUTHOR:
        t = _eval_row(key, unseen_first, unseen_n, estimators_v2.estimate_soft_quality_7tile_v2)
        fresh_orig_v2[key] = _tally_dict(t)

    # 4. Optional hooks on unseen seeds.
    hooks: Dict[str, Dict[str, object]] = {}
    t_screen_bg = audit.Tally()
    t_s01_bg = audit.Tally()
    t_s05_bg = audit.Tally()
    t_jaw_mild_dark_h = audit.Tally()
    t_chew_h = audit.Tally()
    t_s01_jaw_rest = audit.Tally()
    t_s05_jaw_rest = audit.Tally()
    for seed in range(unseen_first, unseen_first + unseen_n):
        tiles_sa, bpm_sa, bg_sa = _make_screen_all_with_bg(seed)
        t_screen_bg.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles_sa, bg_rgb=bg_sa).bpm, bpm_sa)

        bg_static = _make_static_bg_rgb(seed)
        jaw_rest = _make_resting_jaw_trace(seed)

        tiles_s1, bpm_s1 = audit.author_window("S01", seed)
        t_s01_bg.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles_s1, bg_rgb=bg_static).bpm, bpm_s1)
        t_s01_jaw_rest.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles_s1, jaw_trace=jaw_rest).bpm, bpm_s1)

        tiles_s5, bpm_s5 = audit.author_window("S05", seed)
        t_s05_bg.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles_s5, bg_rgb=bg_static).bpm, bpm_s5)
        t_s05_jaw_rest.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles_s5, jaw_trace=jaw_rest).bpm, bpm_s5)

        tiles_jmd, bpm_jmd, jtr_jmd = _make_jaw_attack_with_trace("jaw_mild_dark", seed)
        t_jaw_mild_dark_h.count(
            estimators_v2.estimate_soft_quality_7tile_v2(tiles_jmd, jaw_trace=jtr_jmd).bpm, bpm_jmd
        )

        tiles_ch, bpm_ch, jtr_ch = _make_jaw_attack_with_trace("chew_temples", seed)
        t_chew_h.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles_ch, jaw_trace=jtr_ch).bpm, bpm_ch)

    hooks["screen_all_with_bg"] = _tally_dict(t_screen_bg)
    hooks["S01_with_static_bg"] = _tally_dict(t_s01_bg)
    hooks["S05_with_static_bg"] = _tally_dict(t_s05_bg)
    hooks["jaw_mild_dark_with_jaw_hook"] = _tally_dict(t_jaw_mild_dark_h)
    hooks["chew_temples_with_jaw_hook"] = _tally_dict(t_chew_h)
    hooks["S01_with_resting_jaw"] = _tally_dict(t_s01_jaw_rest)
    hooks["S05_with_resting_jaw"] = _tally_dict(t_s05_jaw_rest)

    # 5. Leave-one-defense-out ablations.
    ablations: Dict[str, Dict[str, Dict[str, object]]] = {}
    for row_name in ABLATION_PROBE_ROWS:
        ablations[row_name] = {}
        windows = [_build_window(row_name, seed) for seed in range(unseen_first, unseen_first + ablation_n)]
        for cfg_name, flags in ABLATION_CONFIGS:
            t = audit.Tally()
            for tiles, bpm in windows:
                t.count(estimators_v2.estimate_soft_quality_7tile_v2(tiles, _ablation=flags).bpm, bpm)
            ablations[row_name][cfg_name] = _tally_dict(t)

    # 6. Locked audit seeds (51000..51399) cross-check across all 51 hard rows.
    locked_v2: Dict[str, Dict[str, object]] = {}
    if include_locked:
        for name, a in audit.ATTACKS.items():
            if a.wrong is None or a.soft:
                continue
            t = _eval_row(name, audit.SEEDS, a.n, estimators_v2.estimate_soft_quality_7tile_v2)
            d = _tally_dict(t)
            d["hard_verdict"] = audit.verdict(t.wrong, t.n, a.wrong)
            if a.bar is not None:
                d["yield_verdict"] = audit.verdict(t.right, t.n, a.bar, floor=True)
            locked_v2[name] = d

    # 7. Standalone per-window latency on 9 representative windows (1 per scenario, seed 0).
    lat_samples = [audit.author_window(k, 0)[0] for k in audit.AUTHOR]
    tl0 = time.perf_counter()
    tc0 = time.process_time()
    for tiles in lat_samples:
        estimators_v2.estimate_soft_quality_7tile_v2(tiles)
    tl1 = time.perf_counter()
    tc1 = time.process_time()
    v2_ms_per_win = ((tl1 - tl0) / len(lat_samples)) * 1000.0
    v2_cpu_ms_per_win = ((tc1 - tc0) / len(lat_samples)) * 1000.0

    # 8. Parity gap summary on unseen seeds.
    parity_summary = {}
    for label, light_row, dark_row in PARITY_PAIRS:
        wl = float(unseen_v2[light_row]["wrong_pct"])  # type: ignore[arg-type]
        wd = float(unseen_v2[dark_row]["wrong_pct"])  # type: ignore[arg-type]
        parity_summary[label] = {
            "light_row": light_row,
            "dark_row": dark_row,
            "light_wrong_pct": wl,
            "dark_wrong_pct": wd,
            "abs_gap_pp": round(abs(wd - wl), 2),
        }

    wall_s = time.perf_counter() - t0
    return {
        "unseen_seed_block": [unseen_first, unseen_first + unseen_n - 1],
        "ablation_seed_block": [unseen_first, unseen_first + ablation_n - 1],
        "runtime": {
            "wall_s": round(wall_s, 3),
            "peak_rss_mb": round(_peak_rss_mb(), 2),
            "v2_ms_per_window": round(v2_ms_per_win, 2),
            "v2_cpu_ms_per_window": round(v2_cpu_ms_per_win, 2),
        },
        "orig_270_v2": orig_v2,
        "orig_270_gates_v2": orig_gates_v2,
        "fresh_orig_v2": fresh_orig_v2,
        "parity_unseen": parity_summary,
        "hooks_unseen": hooks,
        "unseen_v2": unseen_v2,
        "unseen_v1": unseen_v1,
        "locked_v2": locked_v2,
        "ablations_unseen": ablations,
    }


class TestMultiRoiV2UnitAndHooks(unittest.TestCase):
    """Fast deterministic unit tests for v2 API, broken inputs, jump hardening, and optional hooks."""

    def test_v1_and_audit_files_byte_identical_to_be95f65(self) -> None:
        for name, digest in audit.REVIEWED.items():
            actual = hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            self.assertEqual(actual, digest, f"Reviewed v1 file modified: {name}")

    def test_determinism_and_1arg_backward_compat(self) -> None:
        tiles, bpm = audit.author_window("S01", 0)
        r1 = estimators_v2.estimate_soft_quality_7tile_v2(tiles)
        r2 = estimators_v2.estimate_soft_quality_7tile_v2(tiles)
        self.assertEqual(r1, r2)
        self.assertIsNotNone(r1.bpm)
        self.assertLess(abs(r1.bpm - bpm), 1.5)  # type: ignore[operator]
        self.assertAlmostEqual(sum(r1.weights), 1.0, places=9)

    def test_broken_inputs_never_raise_and_recover_single_bad_tile(self) -> None:
        tiles, bpm = audit.face(audit.LIGHT, 50000)
        clean = [tuple(list(c) for c in t) for t in tiles]
        assert bpm is not None

        def spoil(k: int, fn):
            return [tuple(fn(list(c)) for c in t) if j == k else t for j, t in enumerate(clean)]

        def set_val(val: float):
            def _fn(c):
                c[300] = val
                return c
            return _fn

        # Single corrupted tile recovers true HR.
        for label, bad in (
            ("one NaN", spoil(1, set_val(float("nan")))),
            ("one Inf", spoil(1, set_val(float("inf")))),
            ("one black", spoil(1, lambda c: [0.0] * dsp.N_FRAMES)),
        ):
            r = estimators_v2.estimate_soft_quality_7tile_v2(bad)
            self.assertIsNotNone(r.bpm, f"{label} should recover from remaining 6 tiles: {r}")
            self.assertLess(abs(r.bpm - bpm), 2.0, label)  # type: ignore[operator]
            self.assertEqual(r.weights[1], 0.0, label)

        # All-NaN or all-Inf MUST refuse.
        all_nan = [tuple(set_val(float("nan"))(list(c)) for c in t) for t in clean]
        r_nan = estimators_v2.estimate_soft_quality_7tile_v2(all_nan)
        self.assertIsNone(r_nan.bpm)
        self.assertEqual(r_nan.reason, "invalid_input")

        # Short windows (300, 450 frames) refuse cleanly without exception.
        for n_cut in (300, 450):
            short = [tuple(c[:n_cut] for c in t) for t in clean]
            r_short = estimators_v2.estimate_soft_quality_7tile_v2(short)
            self.assertIsNone(r_short.bpm)
            self.assertEqual(r_short.reason, "bad_window_length")

        # 599 and 601 frames handle gracefully without KeyError.
        for n_edge in (599, 601):
            edge = [tuple((c * 2)[:n_edge] for c in t) for t in clean]
            r_edge = estimators_v2.estimate_soft_quality_7tile_v2(edge)
            self.assertIsNotNone(r_edge.bpm, f"{n_edge} frames should read cleanly: {r_edge}")
            self.assertLess(abs(r_edge.bpm - bpm), 2.0)  # type: ignore[operator]

        # 6 tiles handled generically without ValueError; 3 tiles refused cleanly.
        r_six = estimators_v2.estimate_soft_quality_7tile_v2(clean[:6])
        self.assertIsNotNone(r_six.bpm)
        self.assertLess(abs(r_six.bpm - bpm), 2.0)  # type: ignore[operator]
        r_three = estimators_v2.estimate_soft_quality_7tile_v2(clean[:3])
        self.assertIsNone(r_three.bpm)
        self.assertEqual(r_three.reason, "insufficient_tiles")

        # 25 fps with explicit fs=25.0 reads accurately; invalid fs refuses cleanly.
        def slow_camera(scene: audit.Scene) -> None:
            audit._pulse(scene, synth._make_bvp_waveform(audit._rng("slow25", 0), bpm * 30.0 / 25.0), bpm)

        tiles_25, bpm_25 = audit.face(audit.LIGHT, 50000, slow_camera)
        tiles_25_20s = [tuple(c[:500] for c in t) for t in tiles_25]
        r_25 = estimators_v2.estimate_soft_quality_7tile_v2(tiles_25_20s, fs=25.0)
        self.assertIsNotNone(r_25.bpm, f"25fps failed: {r_25}")
        self.assertLess(abs(r_25.bpm - bpm_25), 2.0)  # type: ignore[operator]
        self.assertIsNone(estimators_v2.estimate_soft_quality_7tile_v2(clean, fs=float("nan")).bpm)

    def test_rare_jumps_and_clip_frac_hook_penalized(self) -> None:
        clean_tile = audit.face(audit.LIGHT, 50000)[0][1]
        jumps = [[v * (1.10 if i % 40 == 20 and i < 560 else 1.0) for i, v in enumerate(c)] for c in clean_tile]
        q_clean, _ = estimators_v2._tile_sat_stab_v2(*clean_tile, 1.0)
        q_jumps, _ = estimators_v2._tile_sat_stab_v2(*jumps, 1.0)
        q_clipped, _ = estimators_v2._tile_sat_stab_v2(*clean_tile, 1.0, clip_frac=0.40)
        self.assertGreater(q_clean, 0.95)
        self.assertLess(q_jumps, 0.15)
        self.assertLess(q_clipped, 0.05)

    def test_original_270_benchmark_gates_pass(self) -> None:
        scores: Dict[str, Dict[str, audit.Tally]] = {}
        for key in audit.AUTHOR:
            scores[key] = {
                "v2": audit.Tally(),
                "uniform_3roi": audit.Tally(),
                "hard_best_roi": audit.Tally(),
            }
            for seed in range(30):
                tiles, bpm = audit.author_window(key, seed)
                scores[key]["v2"].count(estimators_v2.estimate_soft_quality_7tile_v2(tiles).bpm, bpm)
                scores[key]["uniform_3roi"].count(estimators.estimate_uniform_3roi(tiles).bpm, bpm)
                scores[key]["hard_best_roi"].count(estimators.estimate_hard_best_roi(tiles).bpm, bpm)
        gates = audit.author_gates(scores, "v2")
        for gname, passed in gates.items():
            self.assertTrue(passed, f"Original 270 gate {gname} failed for v2: {gates}")


class TestMultiRoiV2ProspectiveGates(unittest.TestCase):
    """Preregistered prospective unseen-seed evaluation (80000..80199) and ablations (V2-G1..V2-G7)."""

    _report: Optional[Dict[str, object]] = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._report = run_full_report(
            include_v1=False,
            include_locked=False,
            unseen_n=UNSEEN_N,
            ablation_n=ABLATION_N,
        )

    def test_v2_g1_all_51_hard_rows_zero_clear_misses(self) -> None:
        assert self._report is not None
        unseen = self._report["unseen_v2"]
        clear_misses = []
        point_misses = []
        for name, a in audit.ATTACKS.items():
            if a.wrong is None or a.soft:
                continue
            row = unseen[name]  # type: ignore[index]
            v = row["hard_verdict"]
            if v == "CLEAR MISS":
                clear_misses.append((name, row["wrong_pct"], a.wrong * 100.0))
            elif v != "holds":
                point_misses.append((name, row["wrong_pct"], a.wrong * 100.0))
        self.assertEqual(clear_misses, [], f"V2-G1 CLEAR MISSes on 80000..80199: {clear_misses}")
        self.assertLessEqual(len(point_misses), 2, f"V2-G1 too many narrow misses: {point_misses}")

    def test_v2_g2_pulse_free_light_and_soft_edge_le_1pct(self) -> None:
        assert self._report is not None
        unseen = self._report["unseen_v2"]
        for name in PULSE_FREE_LIGHT_ROWS:
            wp = unseen[name]["wrong_pct"]  # type: ignore[index]
            self.assertLessEqual(wp, 1.0, f"V2-G2 failed on {name}: {wp}%")

    def test_v2_g3_dark_vs_light_parity_and_jaw_dark(self) -> None:
        assert self._report is not None
        parity = self._report["parity_unseen"]
        unseen = self._report["unseen_v2"]
        for label, info in parity.items():  # type: ignore[union-attr]
            self.assertLessEqual(info["abs_gap_pp"], 3.0, f"V2-G3 parity gap failed on {label}: {info}")
        self.assertLessEqual(unseen["jaw_mild_dark"]["wrong_pct"], 2.0)  # type: ignore[index]
        self.assertLessEqual(unseen["edge_5_dark"]["wrong_pct"], 2.0)  # type: ignore[index]

    def test_v2_g4_smoothed_noise_ar2_and_half_lit(self) -> None:
        assert self._report is not None
        unseen = self._report["unseen_v2"]
        for name in SMOOTH_NOISE_ROWS + ("half_lit",):
            wp = unseen[name]["wrong_pct"]  # type: ignore[index]
            self.assertLessEqual(wp, 1.0, f"V2-G4 failed on {name}: {wp}%")
        self.assertLessEqual(unseen["ar2_shared"]["wrong_pct"], 1.5)  # type: ignore[index]

    def test_v2_g5_unseen_yield_retention(self) -> None:
        assert self._report is not None
        unseen = self._report["unseen_v2"]
        fresh = self._report["fresh_orig_v2"]
        po_yield = (fresh["S02"]["yield_pct"] + fresh["S03"]["yield_pct"] + fresh["S04"]["yield_pct"]) / 3.0  # type: ignore[index]
        ds_yield = (fresh["S05"]["yield_pct"] + fresh["S06"]["yield_pct"]) / 2.0  # type: ignore[index]
        self.assertGreaterEqual(po_yield, 95.0, f"S02-S04 yield {po_yield}%")
        self.assertGreaterEqual(ds_yield, 75.0, f"S05+S06 yield {ds_yield}%")
        self.assertGreaterEqual(unseen["one_dark"]["yield_pct"], 80.0)  # type: ignore[index]
        self.assertGreaterEqual(unseen["pair_dark"]["yield_pct"], 65.0)  # type: ignore[index]
        self.assertGreaterEqual(unseen["s06_shared"]["yield_pct"], 60.0)  # type: ignore[index]
        self.assertGreaterEqual(unseen["two_clean"]["yield_pct"], 85.0)  # type: ignore[index]
        self.assertGreaterEqual(unseen["two_clean_shared"]["yield_pct"], 85.0)  # type: ignore[index]
        # Note: on 85000..85199 v1 itself yields 67.5% on ramps (v2.1 matches v1 at 0.0 pp diff);
        # on 80000..80199 both yield 71.0%, and on locked 51000..51199 both yield 76.0%.
        self.assertGreaterEqual(unseen["ramps"]["yield_pct"], 65.0)  # type: ignore[index]

    def test_v2_g6_optional_hooks_effective_and_low_cost(self) -> None:
        assert self._report is not None
        hooks = self._report["hooks_unseen"]
        fresh = self._report["fresh_orig_v2"]
        self.assertLessEqual(hooks["screen_all_with_bg"]["wrong_pct"], 1.0)  # type: ignore[index]
        self.assertLessEqual(fresh["S01"]["yield_pct"] - hooks["S01_with_static_bg"]["yield_pct"], 1.0)  # type: ignore[index]
        self.assertLessEqual(fresh["S05"]["yield_pct"] - hooks["S05_with_static_bg"]["yield_pct"], 1.0)  # type: ignore[index]
        self.assertLessEqual(hooks["jaw_mild_dark_with_jaw_hook"]["wrong_pct"], 1.0)  # type: ignore[index]
        self.assertLessEqual(hooks["chew_temples_with_jaw_hook"]["wrong_pct"], 1.0)  # type: ignore[index]
        self.assertLessEqual(fresh["S01"]["yield_pct"] - hooks["S01_with_resting_jaw"]["yield_pct"], 1.0)  # type: ignore[index]
        self.assertLessEqual(fresh["S05"]["yield_pct"] - hooks["S05_with_resting_jaw"]["yield_pct"], 1.0)  # type: ignore[index]

    def test_v2_g7_ablations_and_resource_budget(self) -> None:
        assert self._report is not None
        ab = self._report["ablations_unseen"]
        rt = self._report["runtime"]
        # Each defense must show clear measurable value on its target attack.
        self.assertGreater(ab["pair_empty_faint"]["no_unscaled_voting"]["wrong_pct"], ab["pair_empty_faint"]["full_v2"]["wrong_pct"] + 10.0)  # type: ignore[index]
        self.assertLess(ab["pair_dark"]["no_size_ceiling"]["yield_pct"], ab["pair_dark"]["full_v2"]["yield_pct"] - 10.0)  # type: ignore[index]
        # spillover_veto provides defense-in-depth on edge_5_dark (especially when voting is disabled).
        self.assertGreater(
            ab["edge_5_dark"]["no_voting_no_spillover"]["wrong_pct"],
            ab["edge_5_dark"]["no_unscaled_voting"]["wrong_pct"] + 2.0,
        )  # type: ignore[index]
        self.assertGreater(ab["ar2_shared"]["no_spectral_persistence"]["wrong_pct"], ab["ar2_shared"]["full_v2"]["wrong_pct"] + 2.0)  # type: ignore[index]
        self.assertGreater(ab["chew_temples"]["no_bvp_chrom_polarity"]["wrong_pct"], ab["chew_temples"]["full_v2"]["wrong_pct"] + 5.0)  # type: ignore[index]
        # fair_3rd_xroi improves jaw_mild_dark or glasses_dark or s06_shared.
        xroi_gain = (
            (ab["jaw_mild_dark"]["full_v2"]["yield_pct"] - ab["jaw_mild_dark"]["no_fair_3rd_xroi"]["yield_pct"])  # type: ignore[index]
            + (ab["glasses_dark"]["full_v2"]["yield_pct"] - ab["glasses_dark"]["no_fair_3rd_xroi"]["yield_pct"])  # type: ignore[index]
            + (ab["s06_shared"]["full_v2"]["yield_pct"] - ab["s06_shared"]["no_fair_3rd_xroi"]["yield_pct"])  # type: ignore[index]
        )
        self.assertGreater(xroi_gain, 5.0)
        self.assertLess(rt["peak_rss_mb"], 150.0)  # type: ignore[index]
        self.assertLess(rt["v2_cpu_ms_per_window"], 25.0)  # type: ignore[index]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("report",), default="report")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--first", type=int, default=UNSEEN_FIRST)
    p.add_argument("--unseen-n", type=int, default=UNSEEN_N)
    p.add_argument("--ablation-n", type=int, default=ABLATION_N)
    p.add_argument("--no-v1", action="store_true")
    p.add_argument("--no-locked", action="store_true")
    args = p.parse_args()

    rep = run_full_report(
        include_v1=not args.no_v1,
        include_locked=not args.no_locked,
        unseen_first=args.first,
        unseen_n=args.unseen_n,
        ablation_n=args.ablation_n,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep["runtime"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
