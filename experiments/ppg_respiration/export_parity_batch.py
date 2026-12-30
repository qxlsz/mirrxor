"""Export all 252 locked Python benchmark trials + 36 adversarial edge cases to JSONL.

Exchanges data cleanly via $TMPDIR/parity_cases.jsonl (never stdio pipes, never /tmp).
Pure Python 3.9+ stdlib, single-threaded, read-only over all existing experiment modules.
"""

from __future__ import annotations

import json
import math
import os
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from experiments.ppg_respiration import (
    bg_veto_estimators,
    bg_veto_fixtures,
    bg_veto_protocol,
    estimators,
    fixtures,
    protocol,
)
from experiments.respiration.estimator import MotionAbstentionConfig

DEFAULT_TMPDIR = "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/breath-bg-veto-js"


def encode_nonfinite(obj: Any) -> Any:
    """Losslessly tag NaN/+Inf/-Inf for strict RFC 8259 JSON compatibility."""
    if isinstance(obj, float):
        if math.isnan(obj):
            return "__NaN__"
        if math.isinf(obj):
            return "__Inf__" if obj > 0 else "__-Inf__"
        return obj
    if isinstance(obj, tuple):
        return [encode_nonfinite(x) for x in obj]
    if isinstance(obj, list):
        return [encode_nonfinite(x) for x in obj]
    if isinstance(obj, dict):
        return {k: encode_nonfinite(v) for k, v in obj.items()}
    return obj


def _cardiac_summary(c: estimators.CardiacExtractionResult) -> Dict[str, Any]:
    return {
        "valid": c.valid,
        "reasons": list(c.reasons),
        "fps": c.fps,
        "hr_bpm": c.hr_bpm,
        "pulse_snr_db": c.pulse_snr_db,
        "cardiac_concentration": c.cardiac_concentration,
        "valid_beats": len(c.valid_ibis_s),
        "ibi_outlier_frac": c.ibi_outlier_frac,
    }


def _eval_full_python(
    ts: Sequence[float],
    face_rgb: Sequence[Tuple[float, float, float]],
    motion_res: Dict[str, Any] | None,
    bg_rgb: Sequence[Tuple[float, float, float]] | None = None,
    roi_rgb_map: Dict[str, Sequence[Tuple[float, float, float]]] | None = None,
    direct_candidate_bpm: float | None = None,
) -> Dict[str, Any]:
    rppg_cfg = protocol.RPPGRespirationConfig()
    fusion_cfg = protocol.FusionConfig()
    bg_cfg = bg_veto_protocol.BackgroundReferenceVetoConfig()
    multi_cfg = bg_veto_protocol.MultiROICoherenceConfig()

    riiv = estimators.estimate_rppg_riiv(ts, face_rgb, config=rppg_cfg)
    cardiac = estimators.extract_pos_cardiac(ts, face_rgb, config=rppg_cfg)
    riav = estimators.estimate_rppg_riav(ts, face_rgb, config=rppg_cfg, cardiac=cardiac)
    rsa = estimators.estimate_rppg_rsa(ts, face_rgb, config=rppg_cfg, cardiac=cardiac)
    consensus = estimators.combine_rppg_consensus(
        riiv, riav, rsa, config=rppg_cfg, hr_bpm=cardiac.hr_bpm
    )
    out: Dict[str, Any] = {
        "rppg_riiv": riiv,
        "pos_cardiac": _cardiac_summary(cardiac),
        "rppg_riav": riav,
        "rppg_rsa": rsa,
        "rppg_consensus": consensus,
    }
    if motion_res is not None:
        f_strict = estimators.fuse_with_disagreement_veto(
            motion_res, consensus, fusion_config=fusion_cfg, allow_single_cue_fallback=False
        )
        f_fallback = estimators.fuse_with_disagreement_veto(
            motion_res, consensus, fusion_config=fusion_cfg, allow_single_cue_fallback=True
        )
        out["fusion_strict_veto"] = f_strict
        out["fusion_fallback_veto"] = f_fallback
        if bg_rgb is not None:
            out["fusion_bg_ref_veto"] = bg_veto_estimators.fuse_with_bg_ref_veto(
                f_strict, ts, bg_rgb, face_rgb, bg_config=bg_cfg
            )
        if roi_rgb_map is not None:
            out["fusion_multi_roi_veto"] = bg_veto_estimators.fuse_with_multi_roi_veto(
                f_strict, ts, roi_rgb_map, multi_roi_config=multi_cfg
            )
        if bg_rgb is not None and roi_rgb_map is not None:
            out["fusion_bg_multi_roi_strict_veto"] = (
                bg_veto_estimators.fuse_with_bg_multi_roi_strict_veto(
                    f_strict,
                    ts,
                    bg_rgb,
                    face_rgb,
                    roi_rgb_map,
                    bg_config=bg_cfg,
                    multi_roi_config=multi_cfg,
                )
            )
    if direct_candidate_bpm is not None:
        if bg_rgb is not None:
            out["direct_bg_veto"] = bg_veto_estimators.evaluate_background_reference_veto(
                ts, bg_rgb, face_rgb, direct_candidate_bpm, config=bg_cfg
            )
        if roi_rgb_map is not None:
            out["direct_multi_roi"] = bg_veto_estimators.evaluate_multi_roi_coherence(
                ts, roi_rgb_map, direct_candidate_bpm, config=multi_cfg
            )
    return out


def _build_adversarial_cases() -> List[Dict[str, Any]]:
    """Construct 36 adversarial, boundary, dark-skin, extreme-RR, and NaN/Inf/clipped cases."""
    cases: List[Dict[str, Any]] = []
    ts60 = [i / 30.0 for i in range(1801)]
    rng = random.Random(20279999)

    def _synth_face(rr_bpm: float, hr_bpm: float = 72.0, **kw: Any) -> Tuple[Tuple[float, float, float], ...]:
        return fixtures._synthesize_facial_rgb(
            ts60, rr_bpm=rr_bpm, resp_phase=0.4, hr_bpm=hr_bpm, rng=random.Random(kw.pop("seed", 42)), **kw
        )

    def _static_bg(level: float = 125.0, sigma: float = 0.18, seed: int = 77) -> List[Tuple[float, float, float]]:
        r = random.Random(seed)
        return [
            (
                max(1.0, min(255.0, level * 1.02 + r.gauss(0.0, sigma))),
                max(1.0, min(255.0, level + r.gauss(0.0, sigma))),
                max(1.0, min(255.0, level * 0.96 + r.gauss(0.0, sigma))),
            )
            for _ in ts60
        ]

    base_face = list(_synth_face(15.0, hr_bpm=72.0, seed=101))
    base_bg = _static_bg(125.0, 0.18, seed=102)
    base_rois = {"forehead": base_face, "left_cheek": base_face, "right_cheek": base_face}
    mock_motion_ok = {"bpm": 15.0, "quality": 0.9, "reasons": []}

    def add(
        case_id: str,
        ts: Sequence[float],
        face: Sequence[Tuple[float, float, float]],
        *,
        bg: Sequence[Tuple[float, float, float]] | None = None,
        rois: Dict[str, Sequence[Tuple[float, float, float]]] | None = None,
        motion: Dict[str, Any] | None = None,
        cand_bpm: float | None = 15.0,
    ) -> None:
        cases.append(
            {
                "suite": "adversarial",
                "id": case_id,
                "timestamps_s": list(ts),
                "face_rgb": [list(p) for p in face],
                "bg_rgb": [list(p) for p in bg] if bg is not None else None,
                "roi_rgb_map": {k: [list(p) for p in v] for k, v in rois.items()} if rois is not None else None,
                "motion_res": motion,
                "direct_candidate_bpm": cand_bpm,
                "python_ref": _eval_full_python(
                    ts, face, motion, bg_rgb=bg, roi_rgb_map=rois, direct_candidate_bpm=cand_bpm
                ),
            }
        )

    # 1-4: Breathing rate band extremes (6.0, 30.0, out-of-band 4.5, 36.0 BrPM)
    for idx, rr in enumerate((6.25, 29.5, 4.5, 36.0)):
        f = _synth_face(rr, hr_bpm=78.0, seed=200 + idx)
        add(f"rr_extreme_{rr}", ts60, f, bg=base_bg, rois={"forehead": f, "left_cheek": f, "right_cheek": f}, motion={"bpm": rr, "quality": 0.85, "reasons": []}, cand_bpm=max(6.0, min(30.0, rr)))

    # 5-6: Dark-skin low-SNR & borderline dark ROI
    dark_skin = [
        (
            max(1.0, p[0] * 0.22 + rng.gauss(0.0, 1.4)),
            max(1.0, p[1] * 0.20 + rng.gauss(0.0, 1.4)),
            max(1.0, p[2] * 0.18 + rng.gauss(0.0, 1.4)),
        )
        for p in base_face
    ]
    add("dark_skin_low_snr", ts60, dark_skin, bg=base_bg, rois={"forehead": dark_skin, "left_cheek": dark_skin, "right_cheek": dark_skin}, motion=mock_motion_ok, cand_bpm=15.0)
    border_dark = [(9.0 + 0.1 * math.sin(0.5 * i), 8.5 + 0.1 * math.cos(0.4 * i), 8.2 + 0.05 * math.sin(0.3 * i)) for i in range(len(ts60))]
    add("borderline_dark_roi", ts60, border_dark, bg=border_dark, rois={"forehead": border_dark, "left_cheek": border_dark, "right_cheek": border_dark}, motion=mock_motion_ok, cand_bpm=15.0)

    # 7-10: Static / frozen frame boundaries (100% frozen face, frozen bg, 81% frozen, 79% frozen)
    frozen_face = [(180.0, 135.0, 110.0)] * len(ts60)
    add("static_frozen_face", ts60, frozen_face, bg=base_bg, rois={"forehead": frozen_face, "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)
    add("static_frozen_bg", ts60, base_face, bg=[(120.0, 120.0, 120.0)] * len(ts60), rois=base_rois, motion=mock_motion_ok)
    frz81 = [base_face[0] if i < 1465 else base_face[i] for i in range(len(ts60))]
    add("frozen_boundary_81pct", ts60, frz81, bg=frz81, rois={"forehead": frz81, "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)
    frz79 = [base_face[0] if i < 1415 else base_face[i] for i in range(len(ts60))]
    add("frozen_boundary_79pct", ts60, frz79, bg=frz79, rois={"forehead": frz79, "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)

    # 11-13: Mixed cardiac + respiratory stress (bradycardia+fast RR, tachycardia+slow RR, suppressed RSA)
    f_brady = _synth_face(24.5, hr_bpm=42.0, seed=301)
    add("mixed_bradycardia_fast_rr", ts60, f_brady, bg=base_bg, rois={"forehead": f_brady, "left_cheek": f_brady, "right_cheek": f_brady}, motion={"bpm": 24.5, "quality": 0.9, "reasons": []}, cand_bpm=24.5)
    f_tachy = _synth_face(8.5, hr_bpm=135.0, seed=302)
    add("mixed_tachycardia_slow_rr", ts60, f_tachy, bg=base_bg, rois={"forehead": f_tachy, "left_cheek": f_tachy, "right_cheek": f_tachy}, motion={"bpm": 8.5, "quality": 0.9, "reasons": []}, cand_bpm=8.5)
    f_norsa = _synth_face(16.0, hr_bpm=72.0, rsa_depth_frac=0.001, seed=303)
    add("mixed_suppressed_rsa", ts60, f_norsa, bg=base_bg, rois={"forehead": f_norsa, "left_cheek": f_norsa, "right_cheek": f_norsa}, motion={"bpm": 16.0, "quality": 0.9, "reasons": []}, cand_bpm=16.0)

    # 14-16: Off-frequency BG flicker, standalone BG SNR veto (phase-shifted), missing facial sub-ROI
    f_10 = _synth_face(10.0, hr_bpm=72.0, seed=401)
    off_bg = [
        (
            r * (1.0 + 0.015 * math.sin(2.0 * math.pi * (16.0 / 60.0) * t)),
            g * (1.0 + 0.015 * math.sin(2.0 * math.pi * (16.0 / 60.0) * t)),
            b * (1.0 + 0.015 * math.sin(2.0 * math.pi * (16.0 / 60.0) * t)),
        )
        for t, (r, g, b) in zip(ts60, base_bg)
    ]
    add("off_freq_achrom_bg_flicker", ts60, f_10, bg=off_bg, rois={"forehead": f_10, "left_cheek": f_10, "right_cheek": f_10}, motion={"bpm": 10.0, "quality": 0.9, "reasons": []}, cand_bpm=10.0)
    quad_bg = [
        (
            r * (1.0 + 0.020 * math.cos(2.0 * math.pi * (15.0 / 60.0) * t)),
            g * (1.0 + 0.025 * math.cos(2.0 * math.pi * (15.0 / 60.0) * t)),
            b * (1.0 - 0.015 * math.cos(2.0 * math.pi * (15.0 / 60.0) * t)),
        )
        for t, (r, g, b) in zip(ts60, base_bg)
    ]
    add("standalone_bg_snr_quadrature", ts60, base_face, bg=quad_bg, rois=base_rois, motion=mock_motion_ok, cand_bpm=15.0)
    add("missing_right_cheek_roi", ts60, base_face, bg=base_bg, rois={"forehead": base_face, "left_cheek": base_face}, motion=mock_motion_ok, cand_bpm=15.0)

    # 17-23: NaN adversarial injections
    def _mut(seq: List[Tuple[float, float, float]], idx: int, val: Tuple[float, float, float]) -> List[Tuple[float, float, float]]:
        out = list(seq)
        out[idx] = val
        return out

    add("nan_face_r", ts60, _mut(base_face, 100, (float("nan"), 135.0, 110.0)), bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    add("nan_face_g", ts60, _mut(base_face, 100, (180.0, float("nan"), 110.0)), bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    add("nan_face_b", ts60, _mut(base_face, 100, (180.0, 135.0, float("nan"))), bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    add("nan_bg_g", ts60, base_face, bg=_mut(base_bg, 250, (125.0, float("nan"), 120.0)), rois=base_rois, motion=mock_motion_ok)
    add("nan_forehead_g", ts60, base_face, bg=base_bg, rois={"forehead": _mut(base_face, 300, (180.0, float("nan"), 110.0)), "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)
    ts_nan = list(ts60)
    ts_nan[120] = float("nan")
    add("nan_timestamp", ts_nan, base_face, bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    all_nan = [(float("nan"), float("nan"), float("nan"))] * len(ts60)
    add("all_nan_rgb", ts60, all_nan, bg=all_nan, rois={"forehead": all_nan, "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)

    # 24-29: +Inf / -Inf adversarial injections
    add("posinf_face_g", ts60, _mut(base_face, 100, (180.0, float("inf"), 110.0)), bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    add("neginf_face_g", ts60, _mut(base_face, 100, (180.0, float("-inf"), 110.0)), bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    add("posinf_bg_r", ts60, base_face, bg=_mut(base_bg, 200, (float("inf"), 125.0, 120.0)), rois=base_rois, motion=mock_motion_ok)
    add("neginf_bg_g", ts60, base_face, bg=_mut(base_bg, 200, (125.0, float("-inf"), 120.0)), rois=base_rois, motion=mock_motion_ok)
    ts_inf = list(ts60)
    ts_inf[120] = float("inf")
    add("posinf_timestamp", ts_inf, base_face, bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    all_inf = [(float("inf"), float("inf"), float("inf"))] * len(ts60)
    add("all_posinf_rgb", ts60, all_inf, bg=all_inf, rois={"forehead": all_inf, "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)

    # 30-32: Clipped / saturated / near-black signals
    sat_noisy = [(254.8 - (i % 2) * 0.2, 254.7 - (i % 3) * 0.2, 254.6 - (i % 5) * 0.1) for i in range(len(ts60))]
    add("clipped_saturated_255", ts60, sat_noisy, bg=sat_noisy, rois={"forehead": sat_noisy, "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)
    zero_noisy = [(0.1 + (i % 2) * 0.1, 0.2 + (i % 3) * 0.1, 0.1 + (i % 5) * 0.05) for i in range(len(ts60))]
    add("clipped_black_zero", ts60, zero_noisy, bg=zero_noisy, rois={"forehead": zero_noisy, "left_cheek": base_face, "right_cheek": base_face}, motion=mock_motion_ok)
    dim_bg_lt8 = [(5.0 + 0.2 * math.sin(0.3 * i), 5.0 + 0.2 * math.cos(0.3 * i), 5.0 + 0.1 * math.sin(0.2 * i)) for i in range(len(ts60))]
    add("bg_dark_below_8", ts60, base_face, bg=dim_bg_lt8, rois=base_rois, motion=mock_motion_ok)

    # 33-36: Structural window faults (short window, low fps, timestamp gap, nonmonotonic & empty)
    add("short_window_54s", ts60[:1620], base_face[:1620], bg=base_bg[:1620], rois={"forehead": base_face[:1620], "left_cheek": base_face[:1620], "right_cheek": base_face[:1620]}, motion=mock_motion_ok)
    ts_lowfps = [i / 10.0 for i in range(601)]
    add("low_fps_10hz", ts_lowfps, base_face[:601], bg=base_bg[:601], rois={"forehead": base_face[:601], "left_cheek": base_face[:601], "right_cheek": base_face[:601]}, motion=mock_motion_ok)
    ts_gap = [t + (0.60 if i >= 900 else 0.0) for i, t in enumerate(ts60)]
    add("timestamp_gap_600ms", ts_gap, base_face, bg=base_bg, rois=base_rois, motion=mock_motion_ok)
    add("insufficient_frames_empty", [], [], bg=[], rois={"forehead": [], "left_cheek": [], "right_cheek": []}, motion=mock_motion_ok)

    return cases


def main() -> None:
    tmpdir = Path(os.environ.get("TMPDIR", DEFAULT_TMPDIR))
    tmpdir.mkdir(parents=True, exist_ok=True)
    out_path = tmpdir / "parity_cases.jsonl"

    motion_cfg = MotionAbstentionConfig()
    count_bg = 0
    count_base = 0

    with out_path.open("w", encoding="utf-8") as fh:
        # 1. All 132 locked bg_veto trials (11 scenarios x 3 seeds x 4 trials)
        for s_idx, base_seed in enumerate(bg_veto_protocol.BG_VETO_SEEDS):
            for c_idx, sc in enumerate(bg_veto_protocol.BG_VETO_SCENARIO_ORDER):
                for t_idx in range(bg_veto_protocol.BG_VETO_TRIALS_PER_SEED):
                    trial_seed = int(base_seed) + c_idx * 1013 + t_idx * 47 + s_idx * 23
                    fx = bg_veto_fixtures.generate_bg_veto_trial_fixture(
                        sc, trial_idx=t_idx, seed=trial_seed
                    )
                    m3 = estimators.estimate_optical_motion_3roi(
                        fx.motion_timestamps_s,
                        fx.left_frames,
                        fx.right_frames,
                        fx.ref_frames,
                        config=motion_cfg,
                    )
                    py_ref = _eval_full_python(
                        fx.rgb_timestamps_s,
                        fx.rgb_series,
                        m3,
                        bg_rgb=fx.bg_rgb_series,
                        roi_rgb_map=fx.roi_rgb_map,
                        direct_candidate_bpm=fx.belt_reference_bpm,
                    )
                    record = {
                        "suite": "bg_veto_132",
                        "id": f"bg_{sc}_s{base_seed}_t{t_idx}",
                        "scenario": sc,
                        "seed": int(base_seed),
                        "trial": t_idx,
                        "timestamps_s": list(fx.rgb_timestamps_s),
                        "face_rgb": [list(p) for p in fx.rgb_series],
                        "bg_rgb": [list(p) for p in fx.bg_rgb_series],
                        "roi_rgb_map": {k: [list(p) for p in v] for k, v in fx.roi_rgb_map.items()},
                        "motion_res": m3,
                        "direct_candidate_bpm": fx.belt_reference_bpm,
                        "python_ref": py_ref,
                    }
                    fh.write(json.dumps(encode_nonfinite(record), separators=(",", ":")) + "\n")
                    count_bg += 1

        # 2. All 120 locked base ppg_respiration trials (10 scenarios x 3 seeds x 4 trials)
        for s_idx, base_seed in enumerate(protocol.BENCHMARK_SEEDS):
            for c_idx, sc in enumerate(protocol.SCENARIO_ORDER):
                for t_idx in range(protocol.TRIALS_PER_SEED):
                    trial_seed = int(base_seed) + c_idx * 1009 + t_idx * 43 + s_idx * 17
                    fx = fixtures.generate_trial_fixture(sc, trial_idx=t_idx, seed=trial_seed)
                    m3 = estimators.estimate_optical_motion_3roi(
                        fx.motion_timestamps_s,
                        fx.left_frames,
                        fx.right_frames,
                        fx.ref_frames,
                        config=motion_cfg,
                    )
                    py_ref = _eval_full_python(
                        fx.rgb_timestamps_s,
                        fx.rgb_series,
                        m3,
                    )
                    record = {
                        "suite": "base_120",
                        "id": f"base_{sc}_s{base_seed}_t{t_idx}",
                        "scenario": sc,
                        "seed": int(base_seed),
                        "trial": t_idx,
                        "timestamps_s": list(fx.rgb_timestamps_s),
                        "face_rgb": [list(p) for p in fx.rgb_series],
                        "bg_rgb": None,
                        "roi_rgb_map": None,
                        "motion_res": m3,
                        "direct_candidate_bpm": None,
                        "python_ref": py_ref,
                    }
                    fh.write(json.dumps(encode_nonfinite(record), separators=(",", ":")) + "\n")
                    count_base += 1

        # 3. 36 adversarial edge cases
        adv_cases = _build_adversarial_cases()
        for rec in adv_cases:
            fh.write(json.dumps(encode_nonfinite(rec), separators=(",", ":")) + "\n")

    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(
        f"Exported {count_bg + count_base + len(adv_cases)} cases "
        f"(bg_veto={count_bg}, base={count_base}, adversarial={len(adv_cases)}) "
        f"-> {out_path} ({size_mb:.2f} MB)"
    )


if __name__ == "__main__":
    main()
