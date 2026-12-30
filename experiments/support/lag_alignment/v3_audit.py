"""Prospective unseen-seed evaluation of lag_alignment v3 against all 20 Claude audit attacks
and 5 input-damage checks (locked in V3_PLAN.md before any prospective execution).

Uses exact attack generators, bootstrap/Wilson CIs, and limits from test_lag_v2_audit.py
without weakening a single audit assertion, evaluated on strictly disjoint unseen seeds:
  - Pair & sample attacks: 70000..70059 (60 trials each)
  - Noise attacks:         71000..72499 (1,500 independent windows each)
  - Input-damage checks:   70000..70019 (20 trials each)
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import resource
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .alignment import POLICY_SPECS, PolicyDecision, evaluate_policy
from .spectral import HALF_MASS_DENSITY_ENBW, MASS_DENSITY_MIN, estimate_camera_window
from .test_lag_v2_audit import (
    CALM,
    DIPS,
    G2,
    G3,
    NC3,
    NOISE,
    PAIR,
    POLICY,
    REJECTED,
    Tally,
    _make_rng,
    backlog,
    fmt,
    guided_breathing,
    is_wrong,
    lag_jump,
    late_reading,
    long_gaps,
    lost_reading,
    one_dip,
    one_dip_slow_watch,
    one_dip_uneven_watch,
    resend,
    resonance_breathing,
    silent,
    slow_watch_burst,
    slow_watch_ramp,
    spoil,
    strap_as_watch,
    strap_rest,
    v2_case,
    verdict,
    weak_pulse,
    wilson,
)

V3_AUDIT_PAIR_SEEDS: Tuple[int, ...] = tuple(range(70000, 70060))
V3_AUDIT_NOISE_SEEDS: Tuple[int, ...] = tuple(range(71000, 72500))
V3_AUDIT_INPUT_SEEDS: Tuple[int, ...] = tuple(range(70000, 70020))

NEW = HALF_MASS_DENSITY_ENBW
OLD = MASS_DENSITY_MIN


def _peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / (1024.0 * 1024.0) if sys.platform == "darwin" else usage / 1024.0


def decide_v3(
    case: Any,
    opportunity: Tuple[float, float, int, int],
    *,
    policy_key: str = "P6",
    floor: float = NEW,
    ref_source: Optional[str] = None,
    readings: Optional[Tuple[Sequence[float], Sequence[float]]] = None,
) -> PolicyDecision:
    t, bpm, causal, middle = opportunity
    d = case.data
    times, bpms = readings if readings is not None else (d.ref_times, d.ref_bpms)
    camera = case.camera(causal if policy_key == "P1" else middle, floor)
    return evaluate_policy(
        POLICY[policy_key],
        anchor_time=t,
        anchor_bpm=bpm,
        cam_causal=camera,
        cam_mid=camera,
        ref_times=times,
        ref_bpms=bpms,
        is_ecg=d.is_ecg,
        tau_bench_cal=d.tau_bench_cal,
        align_ref_guard_to_hann_window=True,
        ref_source=ref_source,
    )


def eval_pair_attack(
    make: Any,
    seeds: Sequence[int],
    *,
    clock: str = "per_reading",
    policy_key: str = "P6",
    ref_source: Optional[str] = None,
    limits: Dict[str, float],
) -> Dict[str, Any]:
    tally = Tally()
    for i, seed in enumerate(seeds):
        case = make(seed, i)
        chances = getattr(case, clock)()
        decs = [decide_v3(case, c, policy_key=policy_key, ref_source=ref_source) for c in chances]
        tally.add(decs)
    res = tally.result()
    res["verdict"] = verdict(res, limits)
    res["limits"] = dict(limits)
    res["policy"] = policy_key
    res["ref_source"] = ref_source or "default"
    return res


def run_lag_family(seeds: Sequence[int]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    # 1. strap_rest: declared chest strap (G3 + stricter v3 >= 90% yield target)
    r_strap = eval_pair_attack(strap_rest, seeds, ref_source="chest_strap", limits=G3)
    r_strap["v3_yield_90_pass"] = r_strap["accepted"][0] >= 90.0
    out["strap_rest"] = r_strap

    # 2. strap_as_watch: unlabelled strap -> unknown abstains on ramps; declared strap passes full G2
    r_saw_unk = eval_pair_attack(
        strap_as_watch, seeds, ref_source="unknown",
        limits={"wrong": 4.0, "wrong of accepted": 10.0, "mean error": 1.25},
    )
    r_saw_decl = eval_pair_attack(strap_as_watch, seeds, ref_source="chest_strap", limits=G2)
    out["strap_as_watch"] = {
        "verdict": "PASS" if (r_saw_unk["verdict"] == "PASS" and r_saw_decl["verdict"] == "PASS") else "FAIL",
        "unknown_abstention": r_saw_unk,
        "declared_chest_strap": r_saw_decl,
    }

    # 3. slow_watch_ramp: unverified 15 s Watch -> unknown abstains on ramps; calibrated P8 passes full G2
    r_swr_unk = eval_pair_attack(
        slow_watch_ramp, seeds, ref_source="unknown",
        limits={"wrong": 4.0, "wrong of accepted": 10.0, "mean error": 1.25},
    )
    r_swr_cal = eval_pair_attack(slow_watch_ramp, seeds, policy_key="P8", ref_source="watch_workout", limits=G2)
    out["slow_watch_ramp"] = {
        "verdict": "PASS" if (r_swr_unk["verdict"] == "PASS" and r_swr_cal["verdict"] == "PASS") else "FAIL",
        "unknown_abstention": r_swr_unk,
        "calibrated_P8": r_swr_cal,
    }

    # 4. slow_watch_burst: 0/15 s lag outside watch_workout envelope -> unknown mode primary; report watch_workout too
    r_swb_unk = eval_pair_attack(slow_watch_burst, seeds, ref_source="unknown", limits=PAIR)
    r_swb_ww = eval_pair_attack(slow_watch_burst, seeds, ref_source="watch_workout", limits=PAIR)
    out["slow_watch_burst"] = {
        **r_swb_unk,
        "watch_workout_diagnostic": r_swb_ww,
    }

    # 5. lag_jump: jumps between 0 and 15 s -> unknown mode primary; watch_workout diagnostic
    r_lj_unk = eval_pair_attack(lag_jump, seeds, ref_source="unknown", limits=PAIR)
    r_lj_ww = eval_pair_attack(lag_jump, seeds, ref_source="watch_workout", limits=PAIR)
    out["lag_jump"] = {
        **r_lj_unk,
        "watch_workout_diagnostic": r_lj_ww,
    }

    # Also report unknown-source calm yield on steady_calm (confirming unknown doesn't starve calm users)
    r_calm_unk = eval_pair_attack(
        lambda s, i: v2_case("steady_calm", s, i, base="steady_calm"),
        seeds,
        ref_source="unknown",
        limits={"accepted": 80.0, "wrong of accepted": 5.0},
    )
    out["steady_calm_unknown_control"] = r_calm_unk
    return out


def run_shape_family(seeds: Sequence[int]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for make in (one_dip, guided_breathing, resonance_breathing, one_dip_uneven_watch):
        out[make.__name__] = eval_pair_attack(make, seeds, ref_source="watch_workout", limits=PAIR)

    # one_dip_slow_watch has 10..15 s lag (outside 4..10 s watch_workout envelope):
    # unknown source enforces 20 s pre-window steadiness; also report watch_workout diagnostic.
    r_odsw_unk = eval_pair_attack(one_dip_slow_watch, seeds, ref_source="unknown", limits=PAIR)
    r_odsw_ww = eval_pair_attack(one_dip_slow_watch, seeds, ref_source="watch_workout", limits=PAIR)
    out["one_dip_slow_watch"] = {
        **r_odsw_unk,
        "watch_workout_diagnostic": r_odsw_ww,
    }
    return out


def run_samples_family(seeds: Sequence[int]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    out["lost_reading"] = eval_pair_attack(
        lost_reading, seeds, clock="per_second", ref_source="watch_workout", limits=PAIR
    )
    out["long_gaps"] = eval_pair_attack(
        long_gaps, seeds, clock="per_second", ref_source="watch_workout", limits={"wrong": 3.0}
    )
    # Per-dip check: how often does a dip leave at least one wrong accepted pair at 1 Hz?
    for make in (one_dip, lost_reading):
        hit = 0
        for i, seed in enumerate(seeds):
            case = make(seed, i)
            bad = [c[0] for c in case.per_second() if is_wrong(decide_v3(case, c, ref_source="watch_workout"))]
            hit += sum(any(abs(m - centre) <= 10.0 for m in bad) for centre in DIPS)
        out[f"dips_with_wrong_pair_{make.__name__}"] = wilson(hit, 2 * len(seeds))
    return out


def run_noise_family(seeds: Sequence[int]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    n = len(seeds)
    limits_map = {
        "white": {"accepted": 1.0, "cost": 1.0},
        "motion_46": {"accepted": 3.0, "cost": 1.5},
    }
    for name, make in NOISE.items():
        k = cost = 0
        for seed in seeds:
            wave = make(_make_rng(name, seed))
            new_cam = estimate_camera_window(wave, 0.0, half_mass_density_min=NEW)
            v3_dec = evaluate_policy(
                POLICY["P6"],
                anchor_time=new_cam.window_mid,
                anchor_bpm=0.0,
                cam_causal=new_cam,
                cam_mid=new_cam,
                ref_times=CALM[0],
                ref_bpms=CALM[1],
                is_ecg=False,
                tau_bench_cal=7.0,
                align_ref_guard_to_hann_window=True,
                ref_source="watch_workout",
            )
            if v3_dec.accepted:
                k += 1
                old_cam = estimate_camera_window(wave, 0.0, half_mass_density_min=OLD)
                old_dec = evaluate_policy(
                    POLICY["P6"],
                    anchor_time=old_cam.window_mid,
                    anchor_bpm=0.0,
                    cam_causal=old_cam,
                    cam_mid=old_cam,
                    ref_times=CALM[0],
                    ref_bpms=CALM[1],
                    is_ecg=False,
                    tau_bench_cal=7.0,
                    align_ref_guard_to_hann_window=True,
                    ref_source="watch_workout",
                )
                cost += int(not old_dec.accepted)
        r = {
            "n": n,
            "n_accepted": k,
            "n_cost": cost,
            "accepted": wilson(k, n),
            "cost": wilson(cost, n),
        }
        lim = limits_map.get(name, {"accepted": 1.5, "cost": 1.5})
        r["verdict"] = verdict(r, lim)
        r["limits"] = lim
        out[name] = r

    tally_v3 = Tally()
    for seed in seeds:
        wave, readings = weak_pulse(_make_rng("weak_pulse_in_motion", seed))
        cam = estimate_camera_window(wave, 0.0, half_mass_density_min=NEW)
        dec = evaluate_policy(
            POLICY["P6"],
            anchor_time=cam.window_mid,
            anchor_bpm=0.0,
            cam_causal=cam,
            cam_mid=cam,
            ref_times=readings[0],
            ref_bpms=readings[1],
            is_ecg=False,
            tau_bench_cal=7.0,
            align_ref_guard_to_hann_window=True,
            ref_source="watch_workout",
        )
        tally_v3.add([dec])
    wp = tally_v3.result()
    wp["verdict"] = verdict(wp, NC3)
    wp["limits"] = dict(NC3)
    out["weak_pulse_in_motion"] = wp
    return out


def run_inputs_family(seeds: Sequence[int]) -> Dict[str, Any]:
    count: Dict[Tuple[str, str], List[int]] = {}

    def compare(name: str, case: Any, chances: Sequence[Any], damaged: Any, clean: Tuple[List[float], List[float]]) -> None:
        for policy_key, label in (("P6", "v3"), ("P7", "calibrated")):
            c = count.setdefault((name, label), [0, 0, 0, 0])
            for chance in chances:
                bad = decide_v3(
                    case,
                    chance,
                    policy_key=policy_key,
                    readings=damaged(chance) if callable(damaged) else damaged,
                )
                good = decide_v3(case, chance, policy_key=policy_key, readings=clean)
                c[0] += 1
                c[1] += int(bad.accepted)
                c[2] += int(silent(bad, good))
                c[3] += int(bad.accepted and not math.isfinite(bad.ref_bpm))

    split = lambda rows: ([t for t, _ in rows], [b for _, b in rows])
    for i, seed in enumerate(seeds):
        case = v2_case("short_burst_transient", seed, i, base="short_burst_transient", alternate=False)
        rows, chances = list(zip(case.data.ref_times, case.data.ref_bpms)), case.per_second()
        rng = _make_rng("inputs", seed)
        for damage in (late_reading, backlog):
            compare(damage.__name__, case, chances, split(damage(rows, rng)), split(rows))
        k = rng.randrange(6, len(rows) - 4)
        for kind in ("NaN BPM", "infinite BPM", "NaN time"):
            damaged, clean = spoil(rows, k, kind)
            compare(f"not_finite, {kind}", case, chances, split(damaged), split(clean))
        compare(
            "early_call",
            case,
            chances,
            lambda ch, rows=rows: split([r for r in rows if r[0] <= ch[3]]),
            split(rows),
        )
        far = v2_case("resend", seed, i, base="short_burst_transient", cadence=(8.0, 10.0), alternate=False)
        rows_far = list(zip(far.data.ref_times, far.data.ref_bpms))
        compare("resend", far, far.per_second(), split(resend(rows_far, rng)), split(rows_far))

    out: Dict[str, Any] = {}
    for (name, label), (n, ok, changed, nonsense) in count.items():
        out[f"{name} / {label}"] = {
            "windows": n,
            "accepted": ok,
            "silent_changes": changed,
            "non_finite_reference": nonsense,
            "verdict": "FAIL" if (changed > 0 or nonsense > 0) else "PASS",
        }
    return out


def run_all_v3_audit(
    pair_seeds: Sequence[int] = V3_AUDIT_PAIR_SEEDS,
    noise_seeds: Sequence[int] = V3_AUDIT_NOISE_SEEDS,
    input_seeds: Sequence[int] = V3_AUDIT_INPUT_SEEDS,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    timings: Dict[str, float] = {}

    f_start = time.perf_counter()
    lag = run_lag_family(pair_seeds)
    timings["lag_s"] = round(time.perf_counter() - f_start, 3)

    f_start = time.perf_counter()
    shape = run_shape_family(pair_seeds)
    timings["shape_s"] = round(time.perf_counter() - f_start, 3)

    f_start = time.perf_counter()
    samples = run_samples_family(pair_seeds)
    timings["samples_s"] = round(time.perf_counter() - f_start, 3)

    f_start = time.perf_counter()
    noise = run_noise_family(noise_seeds)
    timings["noise_s"] = round(time.perf_counter() - f_start, 3)

    f_start = time.perf_counter()
    inputs = run_inputs_family(input_seeds)
    timings["inputs_s"] = round(time.perf_counter() - f_start, 3)

    wall_s = round(time.perf_counter() - t0, 3)
    rss_mb = round(_peak_rss_mb(), 2)

    twenty_attack_verdicts: Dict[str, str] = {}
    for k in ("strap_rest", "strap_as_watch", "slow_watch_ramp", "slow_watch_burst", "lag_jump"):
        twenty_attack_verdicts[k] = lag[k]["verdict"]
    for k in ("one_dip", "guided_breathing", "resonance_breathing", "one_dip_slow_watch", "one_dip_uneven_watch"):
        twenty_attack_verdicts[k] = shape[k]["verdict"]
    for k in ("lost_reading", "long_gaps"):
        twenty_attack_verdicts[k] = samples[k]["verdict"]
    for k in ("white", "motion_46", "motion_23", "motion_14", "motion_9", "pink", "brown", "weak_pulse_in_motion"):
        twenty_attack_verdicts[k] = noise[k]["verdict"]

    all_20_passed = all(v == "PASS" for v in twenty_attack_verdicts.values())
    all_inputs_passed = all(v["verdict"] == "PASS" for v in inputs.values())
    return {
        "meta": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "pair_seeds": [pair_seeds[0], pair_seeds[-1], len(pair_seeds)],
            "noise_seeds": [noise_seeds[0], noise_seeds[-1], len(noise_seeds)],
            "input_seeds": [input_seeds[0], input_seeds[-1], len(input_seeds)],
            "family_wall_times_s": timings,
            "total_wall_time_s": wall_s,
            "peak_rss_mb": rss_mb,
        },
        "lag": lag,
        "shape": shape,
        "samples": samples,
        "noise": noise,
        "inputs": inputs,
        "twenty_attack_verdicts": twenty_attack_verdicts,
        "passed_attacks_count": sum(1 for v in twenty_attack_verdicts.values() if v == "PASS"),
        "all_20_attacks_passed": all_20_passed,
        "all_inputs_passed": all_inputs_passed,
        "overall_verdict": "GO" if (all_20_passed and all_inputs_passed) else "HOLD",
    }


def _print_audit(report: Dict[str, Any]) -> None:
    meta = report["meta"]
    print(
        f"Lag-Alignment v3 Prospective Audit | total_wall={meta['total_wall_time_s']}s | "
        f"family_times={meta['family_wall_times_s']} | peak_rss={meta['peak_rss_mb']} MB"
    )
    print("\n=== 20 Claude Audit Attacks (Fresh Unseen Seeds 70000..70059 / 71000..72499) ===")
    for k, v in report["twenty_attack_verdicts"].items():
        if k in report["lag"]:
            item = report["lag"][k]
            if "unknown_abstention" in item:
                u = item["unknown_abstention"]
                d_key = "declared_chest_strap" if "declared_chest_strap" in item else "calibrated_P8"
                d = item[d_key]
                print(
                    f"  [{v:4s}] {k:22s} | unk: acc={fmt(u['accepted'])} wrong={fmt(u['wrong'])} "
                    f"| {d_key}: acc={fmt(d['accepted'])} of_acc={fmt(d['wrong of accepted'])} mae={fmt(d['mean error'])}"
                )
            else:
                print(
                    f"  [{v:4s}] {k:22s} | acc={fmt(item['accepted'])} wrong={fmt(item['wrong'])} "
                    f"of_acc={fmt(item['wrong of accepted'])} mae={fmt(item['mean error'])}"
                )
        elif k in report["shape"]:
            item = report["shape"][k]
            print(
                f"  [{v:4s}] {k:22s} | acc={fmt(item['accepted'])} wrong={fmt(item['wrong'])} "
                f"of_acc={fmt(item['wrong of accepted'])} mae={fmt(item['mean error'])}"
            )
        elif k in report["samples"]:
            item = report["samples"][k]
            print(
                f"  [{v:4s}] {k:22s} | acc={fmt(item['accepted'])} wrong={fmt(item['wrong'])} "
                f"of_acc={fmt(item['wrong of accepted'])} mae={fmt(item['mean error'])}"
            )
        else:
            item = report["noise"][k]
            if "cost" in item:
                print(f"  [{v:4s}] {k:22s} | accepted={fmt(item['accepted'])} cost={fmt(item['cost'])}")
            else:
                print(
                    f"  [{v:4s}] {k:22s} | acc={fmt(item['accepted'])} wrong={fmt(item['wrong'])} "
                    f"of_acc={fmt(item['wrong of accepted'])} mae={fmt(item['mean error'])}"
                )

    scu = report["lag"]["steady_calm_unknown_control"]
    print(f"\n  [CTRL] steady_calm (unknown)  | acc={fmt(scu['accepted'])} wrong={fmt(scu['wrong'])} mae={fmt(scu['mean error'])}")
    print("\n=== Input Checks (20 Unseen Trials x 1 Hz, v3 & calibrated P7) ===")
    for k, item in report["inputs"].items():
        print(
            f"  [{item['verdict']:4s}] {k:36s} | windows={item['windows']} "
            f"accepted={item['accepted']} silent_changes={item['silent_changes']} non_finite={item['non_finite_reference']}"
        )
    print(
        f"\nAUDIT SUMMARY: {report['passed_attacks_count']}/20 attacks PASS | "
        f"inputs_pass={report['all_inputs_passed']} | OVERALL={report['overall_verdict']}"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Run prospective unseen-seed v3 audit against all 20 Claude attacks.")
    ap.add_argument("--output", type=Path, default=Path(__file__).with_name("results_v3_audit.json"))
    args = ap.parse_args()
    report = run_all_v3_audit()
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    _print_audit(report)


if __name__ == "__main__":
    main()
