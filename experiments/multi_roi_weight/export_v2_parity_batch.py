"""Deterministic file-based JSONL parity batch exporter for multi-ROI v2.1.

Evaluates Python `estimators_v2.estimate_soft_quality_7tile_v2` across >= 300
deterministic vectors spanning all 56 Claude audit scenarios, half_lit, S01..S09,
optional bg_rgb/jaw_trace hooks, and >= 40 adversarial/boundary edge cases,
writing strict RFC 8259 JSONL to a file under `$TMPDIR` (no stdio pipes).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.multi_roi_weight import dsp, estimators_v2, synth
from experiments.multi_roi_weight import test_multi_roi_audit as audit
from experiments.multi_roi_weight import test_multi_roi_v2 as v2t

SCENARIO_SEEDS: Tuple[int, ...] = (85000, 85001, 85002, 85003)


def _encode_num(v: Any) -> Any:
    if isinstance(v, float):
        if math.isnan(v):
            return "__NaN__"
        if math.isinf(v):
            return "__Inf__" if v > 0 else "__-Inf__"
    return v


def _encode_obj(obj: Any) -> Any:
    if isinstance(obj, float):
        return _encode_num(obj)
    if isinstance(obj, (list, tuple)):
        return [_encode_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _encode_obj(v) for k, v in obj.items()}
    return obj


def _result_to_dict(res: estimators_v2.EstimateResultV2) -> Dict[str, Any]:
    return {
        "bpm": _encode_num(res.bpm),
        "candidateBpm": _encode_num(res.candidate_bpm),
        "snrDb": _encode_num(res.snr_db),
        "halfAgree": _encode_num(res.half_agree),
        "reason": res.reason,
        "weights": [_encode_num(w) for w in res.weights],
        "looSnrDb": _encode_num(res.loo_snr_db),
        "supportTiles": res.support_tiles,
        "votesFor": res.votes_for,
        "votesAgainst": res.votes_against,
        "votesAbstain": res.votes_abstain,
        "peakRivalRatio": _encode_num(res.peak_rival_ratio),
        "localAnnulusRatio": _encode_num(res.local_annulus_ratio),
        "autocorrLong": _encode_num(res.autocorr_long),
        "bvpChrPurity": _encode_num(res.bvp_chr_purity),
        "bvpLumPolarity": _encode_num(res.bvp_lum_polarity),
        "halfAmpRatio": _encode_num(res.half_amp_ratio),
        "bgVetoTriggered": res.bg_veto_triggered,
        "jawVetoTriggered": res.jaw_veto_triggered,
    }


def _emit_case(
    fh,
    case_id: str,
    category: str,
    tiles_rgb: Sequence[Any],
    *,
    fs: float = dsp.FS,
    bg_rgb: Optional[Any] = None,
    jaw_trace: Optional[Sequence[float]] = None,
    tile_clip_fracs: Optional[Sequence[float]] = None,
    ablation: Optional[Dict[str, bool]] = None,
) -> Dict[str, Any]:
    res = estimators_v2.estimate_soft_quality_7tile_v2(
        tiles_rgb,
        fs=fs,
        bg_rgb=bg_rgb,
        jaw_trace=jaw_trace,
        tile_clip_fracs=tile_clip_fracs,
        _ablation=ablation,
    )
    options: Dict[str, Any] = {}
    if fs != dsp.FS or not math.isfinite(fs):
        options["fs"] = _encode_num(fs)
    if bg_rgb is not None:
        options["bgRgb"] = _encode_obj(bg_rgb)
    if jaw_trace is not None:
        options["jawTrace"] = _encode_obj(jaw_trace)
    if tile_clip_fracs is not None:
        options["tileClipFracs"] = _encode_obj(tile_clip_fracs)
    if ablation is not None:
        options["ablation"] = ablation

    rec = {
        "id": case_id,
        "category": category,
        "tilesRgb": _encode_obj(tiles_rgb),
        "options": options,
        "expected": _result_to_dict(res),
    }
    fh.write(json.dumps(rec, separators=(",", ":"), allow_nan=False) + "\n")
    return rec["expected"]


def _build_adversarial_cases() -> List[Tuple[str, Sequence[Any], Dict[str, Any]]]:
    cases: List[Tuple[str, Sequence[Any], Dict[str, Any]]] = []
    base_tiles, base_bpm = audit.face(audit.LIGHT, 50000)
    assert base_bpm is not None
    clean = [[list(c) for c in t] for t in base_tiles]

    def clone_clean() -> List[List[List[float]]]:
        return [[list(c) for c in t] for t in clean]

    # 1-8: NaN / Inf / black tile corruptions.
    for label, val in (("one_nan", float("nan")), ("one_pos_inf", float("inf")), ("one_neg_inf", float("-inf"))):
        t = clone_clean()
        t[1][0][300] = val
        cases.append((f"adv_{label}", t, {}))

    t = clone_clean()
    t[2] = [[0.0] * dsp.N_FRAMES for _ in range(3)]
    cases.append(("adv_one_black", t, {}))

    t = clone_clean()
    t[0][1][120] = float("nan")
    t[4] = [[0.0] * dsp.N_FRAMES for _ in range(3)]
    cases.append(("adv_two_invalid", t, {}))

    t = clone_clean()
    for k in (0, 2, 3, 4, 6):
        t[k][0][10] = float("nan")
    cases.append(("adv_five_invalid_two_valid", t, {}))

    t = clone_clean()
    for k in range(6):
        t[k][0][10] = float("nan")
    cases.append(("adv_six_invalid_refuse", t, {}))

    t = clone_clean()
    for k in range(7):
        t[k][2][300] = float("nan")
    cases.append(("adv_all_nan", t, {}))

    # 9-11: Zero-variance constant non-black tiles.
    t = clone_clean()
    t[3] = [[120.0] * dsp.N_FRAMES for _ in range(3)]
    cases.append(("adv_one_zero_var", t, {}))

    t = clone_clean()
    for k in (0, 1, 2, 4, 6):
        t[k] = [[115.0] * dsp.N_FRAMES for _ in range(3)]
    cases.append(("adv_five_zero_var", t, {}))

    t = [[[120.0] * dsp.N_FRAMES for _ in range(3)] for _ in range(7)]
    cases.append(("adv_all_zero_var", t, {}))

    # 12-15: Clipped 0 / 255 & sub-1.0 POS branch & tile_clip_fracs.
    t = clone_clean()
    t[1] = [[255.0] * dsp.N_FRAMES for _ in range(3)]
    cases.append(("adv_clipped_255_one", t, {}))

    t = clone_clean()
    t[1] = [[255.0 if (i % 20) < 10 else 0.0 for i in range(dsp.N_FRAMES)] for _ in range(3)]
    cases.append(("adv_clipped_0_255_square", t, {}))

    t = clone_clean()
    for ch in range(3):
        for i in range(0, 60):
            t[0][ch][i] = 0.5
    cases.append(("adv_sub_one_pos_branch", t, {}))

    cases.append((
        "adv_tile_clip_fracs_hook",
        clone_clean(),
        {"tile_clip_fracs": [0.0, 0.4, 0.85, 0.0, 0.5, 0.0, 0.9]},
    ))

    # 16-19: Mismatched lengths & malformed tile tuples.
    t = clone_clean()
    t[2] = [c[:590] for c in t[2]]
    cases.append(("adv_mismatch_tile_len", t, {}))

    t = clone_clean()
    t[2][1] = t[2][1][:595]
    cases.append(("adv_mismatch_channel_len", t, {}))

    t = clone_clean()
    t[0][0] = []
    cases.append(("adv_empty_first_channel", t, {}))

    t_two_ch: List[Any] = clone_clean()
    t_two_ch[3] = t_two_ch[3][:2]
    cases.append(("adv_two_channel_tile", t_two_ch, {}))

    # 20-27: Window length boundaries.
    for n_len in (300, 450, 539, 540, 599, 601, 660, 661):
        t_len = [[(c * 2)[:n_len] for c in tile] for tile in clean]
        cases.append((f"adv_len_{n_len}", t_len, {}))

    # 28-32: Tile count boundaries.
    cases.append(("adv_tiles_0", [], {}))
    cases.append(("adv_tiles_3", clone_clean()[:3], {}))
    cases.append(("adv_tiles_4", clone_clean()[:4], {}))
    cases.append(("adv_tiles_6", clone_clean()[:6], {}))
    t8 = clone_clean()
    t8.append([list(c) for c in clean[1]])
    cases.append(("adv_tiles_8", t8, {}))

    # 33-37: Sampling rate boundaries.
    def slow_camera(scene: audit.Scene) -> None:
        audit._pulse(scene, synth._make_bvp_waveform(audit._rng("slow25", 0), base_bpm * 30.0 / 25.0), base_bpm)

    tiles_25, _ = audit.face(audit.LIGHT, 50000, slow_camera)
    cases.append(("adv_fs_25", [[list(c[:500]) for c in tile] for tile in tiles_25], {"fs": 25.0}))
    cases.append(("adv_fs_15", [[list(c[:300]) for c in tile] for tile in clean], {"fs": 15.0}))
    cases.append(("adv_fs_invalid_lo", clone_clean(), {"fs": 14.9}))
    cases.append(("adv_fs_invalid_hi", clone_clean(), {"fs": 120.1}))
    cases.append(("adv_fs_nan", clone_clean(), {"fs": float("nan")}))
    cases.append(("adv_fs_inf", clone_clean(), {"fs": float("inf")}))

    # 39: Excessive amplitude across 6/7 tiles.
    t_exc = clone_clean()
    for k in range(6):
        for i in range(dsp.N_FRAMES):
            s = 1.0 + 0.12 * math.sin(2.0 * math.pi * 1.4 * i / 30.0)
            t_exc[k][0][i] = max(0.0, min(255.0, t_exc[k][0][i] * s))
            t_exc[k][1][i] = max(0.0, min(255.0, t_exc[k][1][i] * (2.0 - s)))
    cases.append(("adv_excessive_amp", t_exc, {}))

    # 40: Rare 14 x 10% step jumps on tile 1.
    t_jmp = clone_clean()
    t_jmp[1] = [[v * (1.10 if i % 40 == 20 and i < 560 else 1.0) for i, v in enumerate(c)] for c in t_jmp[1]]
    cases.append(("adv_rare_jumps", t_jmp, {}))

    # 41: Invalid bg_rgb (NaN) and wrong-length jaw_trace ignored cleanly.
    bad_bg = [[list(c) for c in clean[0]][0], [list(c) for c in clean[0]][1], [list(c) for c in clean[0]][2]]
    bad_bg[0][50] = float("nan")
    cases.append(("adv_invalid_hooks", clone_clean(), {"bg_rgb": bad_bg, "jaw_trace": [0.0] * 100}))

    # 42-43: Ablation flag toggles.
    pef_tiles, _ = audit.ATTACKS["pair_empty_faint"].build(85000)
    cases.append(("adv_ablation_no_voting", pef_tiles, {"ablation": {"unscaled_voting": False}}))
    ar2_tiles, _ = audit.ATTACKS["ar2_shared"].build(85000)
    cases.append(("adv_ablation_no_spec_pers", ar2_tiles, {"ablation": {"spectral_persistence": False}}))

    # 44-49: Targeted primary-reason coverage (bg_light_veto, spillover_veto, weak_peak_rival,
    # jaw_kinematics_veto, half_amp_imbalance, ramp_ok middle-window path).
    t_bg, _, bg_4 = v2t._make_screen_all_with_bg(85004)
    cases.append(("adv_reason_bg_light_veto", t_bg, {"bg_rgb": bg_4}))

    t_sp, _ = audit.ATTACKS["edge_5_dark"].build(85001)
    cases.append(("adv_reason_spillover_veto", t_sp, {"ablation": {"unscaled_voting": False}}))

    t_wr, _ = audit.ATTACKS["ar2_shared"].build(85014)
    cases.append(("adv_reason_weak_peak_rival", t_wr, {}))

    s01_tiles, s01_bpm = audit.author_window("S01", 0)
    assert s01_bpm is not None
    jaw_match = [0.03 * math.sin(2.0 * math.pi * (s01_bpm / 60.0) * i / dsp.FS) for i in range(dsp.N_FRAMES)]
    cases.append(("adv_reason_jaw_kinematics_veto", s01_tiles, {"jaw_trace": jaw_match}))

    t_half = []
    for tile in s01_tiles:
        ch_out = []
        for ch in tile:
            m = sum(ch) / len(ch)
            ch_out.append([v if i < dsp.N_FRAMES // 2 else m + 0.12 * (v - m) for i, v in enumerate(ch)])
        t_half.append(ch_out)
    cases.append(("adv_reason_half_amp_imbalance", t_half, {}))

    t_ramp, _ = audit.ATTACKS["ramps"].build(85000)
    cases.append(("adv_reason_ramp_window", t_ramp, {}))

    return cases


def export_batch(out_path: Path) -> Dict[str, Any]:
    t0 = time.perf_counter()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scenario_count = 0
    adversarial_count = 0
    accepted_count = 0
    reason_counts: Dict[str, int] = {}

    with out_path.open("w", encoding="utf-8") as fh:
        # 1. All 56 Claude audit attacks x 4 seeds.
        for name in audit.ATTACKS:
            for seed in SCENARIO_SEEDS:
                tiles, _ = audit.ATTACKS[name].build(seed)
                exp = _emit_case(fh, f"attack:{name}:{seed}", "audit_attack", tiles)
                scenario_count += 1
                if exp["bpm"] is not None:
                    accepted_count += 1
                else:
                    r = str(exp["reason"])
                    reason_counts[r] = reason_counts.get(r, 0) + 1

        # 2. half_lit x 4 seeds.
        for seed in SCENARIO_SEEDS:
            tiles, _ = audit.half_lit(seed)
            exp = _emit_case(fh, f"half_lit:{seed}", "half_lit", tiles)
            scenario_count += 1
            if exp["bpm"] is not None:
                accepted_count += 1
            else:
                r = str(exp["reason"])
                reason_counts[r] = reason_counts.get(r, 0) + 1

        # 3. Original 9 benchmark scenarios S01..S09 x 2 seeds.
        for key in audit.AUTHOR:
            for seed in (0, 85000):
                tiles, _ = audit.author_window(key, seed)
                exp = _emit_case(fh, f"author:{key}:{seed}", "author", tiles)
                scenario_count += 1
                if exp["bpm"] is not None:
                    accepted_count += 1
                else:
                    r = str(exp["reason"])
                    reason_counts[r] = reason_counts.get(r, 0) + 1

        # 4. Optional hooks (bg_rgb & jaw_trace) x 4 seeds.
        for seed in SCENARIO_SEEDS:
            tiles_sa, _, bg_sa = v2t._make_screen_all_with_bg(seed)
            bg_static = v2t._make_static_bg_rgb(seed)
            jaw_rest = v2t._make_resting_jaw_trace(seed)
            tiles_s1, _ = audit.author_window("S01", seed)
            tiles_s5, _ = audit.author_window("S05", seed)
            tiles_jmd, _, jtr_jmd = v2t._make_jaw_attack_with_trace("jaw_mild_dark", seed)
            tiles_ch, _, jtr_ch = v2t._make_jaw_attack_with_trace("chew_temples", seed)

            hook_items = (
                (f"hook:screen_all_bg:{seed}", tiles_sa, {"bg_rgb": bg_sa}),
                (f"hook:S01_bg:{seed}", tiles_s1, {"bg_rgb": bg_static}),
                (f"hook:S05_bg:{seed}", tiles_s5, {"bg_rgb": bg_static}),
                (f"hook:jaw_mild_dark_jaw:{seed}", tiles_jmd, {"jaw_trace": jtr_jmd}),
                (f"hook:chew_temples_jaw:{seed}", tiles_ch, {"jaw_trace": jtr_ch}),
                (f"hook:S01_jaw:{seed}", tiles_s1, {"jaw_trace": jaw_rest}),
                (f"hook:S05_jaw:{seed}", tiles_s5, {"jaw_trace": jaw_rest}),
            )
            for cid, tiles, kw in hook_items:
                exp = _emit_case(fh, cid, "hook", tiles, **kw)
                scenario_count += 1
                if exp["bpm"] is not None:
                    accepted_count += 1
                else:
                    r = str(exp["reason"])
                    reason_counts[r] = reason_counts.get(r, 0) + 1

        # 5. Adversarial & boundary edge cases.
        for cid, tiles, kw in _build_adversarial_cases():
            exp = _emit_case(fh, cid, "adversarial", tiles, **kw)
            adversarial_count += 1
            if exp["bpm"] is not None:
                accepted_count += 1
            else:
                r = str(exp["reason"])
                reason_counts[r] = reason_counts.get(r, 0) + 1

    wall_s = time.perf_counter() - t0
    return {
        "out_path": str(out_path),
        "total_vectors": scenario_count + adversarial_count,
        "scenario_vectors": scenario_count,
        "adversarial_vectors": adversarial_count,
        "accepted_vectors": accepted_count,
        "refused_vectors": scenario_count + adversarial_count - accepted_count,
        "unique_reasons": sorted(reason_counts.keys()),
        "reason_counts": reason_counts,
        "bytes_written": out_path.stat().st_size,
        "wall_s": round(wall_s, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Output JSONL path under $TMPDIR")
    args = parser.parse_args()
    summary = export_batch(args.out)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
