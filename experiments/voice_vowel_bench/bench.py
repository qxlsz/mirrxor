"""Single-threaded pure-stdlib benchmark runner for sustained-vowel vocal-load tracking.

Streams synthetic waveforms one window at a time, immediately discarding raw
samples after `extractor.extract_payload` + `contract.check`, then compares
within-person baseline-normalized tracking against cross-person uncalibrated
thresholds and evaluates fail-closed decoy rejection.
"""
from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time

from experiments.voice_vowel_bench import contract, extractor, synth, trackers


def _peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def run_benchmark() -> tuple:
    """Execute the complete locked benchmark; return `(deterministic_results, runtime_stats)`."""
    t0 = time.perf_counter()
    scenarios = synth.build_scenarios()

    records = []
    for sc in scenarios:
        samples = synth.render_scenario(sc)
        payload_bytes = extractor.extract_payload(samples)
        del samples  # raw audio never retained in memory
        parsed = contract.check(payload_bytes)
        accepted = len(parsed["reasons"]) == 0
        records.append(
            {
                "scenario_id": sc.scenario_id,
                "group": sc.group,
                "subset": sc.subset,
                "speaker_id": sc.speaker_id,
                "label": sc.label,
                "accepted": accepted,
                "reasons": parsed["reasons"],
                "descriptors": parsed["descriptors"],
            }
        )

    primary_cal = [r for r in records if r["group"] == "primary_cal"]
    primary_eval = [r for r in records if r["group"] == "primary_eval"]
    hyper_cal = [r for r in records if r["group"] == "hyper_probe_cal"]
    hyper_eval = [r for r in records if r["group"] == "hyper_probe_eval"]
    decoys = [r for r in records if r["group"] == "decoy"]

    # Score primary cohort across overall, clean, and confounded subsets
    primary_preds = trackers.score_eval_records(primary_cal, primary_eval)
    tracker_summary = {}
    for name, preds in primary_preds.items():
        clean_preds = [p for p in preds if p["subset"] in ("eval_baseline_clean", "eval_loaded_clean")]
        conf_preds = [p for p in preds if p["subset"] in ("eval_baseline_confounded", "eval_loaded_confounded")]
        tracker_summary[name] = {
            "overall": trackers.summarize_predictions(preds),
            "clean": trackers.summarize_predictions(clean_preds),
            "confounded": trackers.summarize_predictions(conf_preds),
        }

    # Score hyperfunctional compensator diagnostic probe separately
    hyper_preds = trackers.score_eval_records(hyper_cal, hyper_eval)
    hyper_summary = {
        name: trackers.summarize_predictions(preds)
        for name, preds in hyper_preds.items()
    }

    # Decoy fail-closed tally overall and per family
    decoy_families = {}
    for rec in decoys:
        fam = rec["subset"]
        entry = decoy_families.setdefault(fam, {"total": 0, "rejected": 0, "false_accepts": 0, "reasons": {}})
        entry["total"] += 1
        if rec["accepted"]:
            entry["false_accepts"] += 1
        else:
            entry["rejected"] += 1
            reason = rec["reasons"][0]
            entry["reasons"][reason] = entry["reasons"].get(reason, 0) + 1

    decoy_total = len(decoys)
    decoy_fa = sum(1 for r in decoys if r["accepted"])
    speech_whisper_fa = sum(
        1 for r in decoys if r["subset"] in ("decoy_speech", "decoy_whisper") and r["accepted"]
    )
    speech_whisper_total = sum(1 for r in decoys if r["subset"] in ("decoy_speech", "decoy_whisper"))

    # Compute calibration gains & gate verdicts
    wp_full = tracker_summary["within_person_z_full"]
    wp_core = tracker_summary["within_person_z_consumer_core"]
    cp_pop = tracker_summary["cross_person_population_z"]
    cp_clin = tracker_summary["cross_person_clinical_cutoff"]

    best_cross_auc = max(cp_pop["overall"]["roc_auc"], cp_clin["overall"]["roc_auc"])
    best_cross_bacc = max(cp_pop["overall"]["balanced_accuracy"], cp_clin["overall"]["balanced_accuracy"])
    auc_gain = round(wp_full["overall"]["roc_auc"] - best_cross_auc, 4)
    bacc_gain = round(wp_full["overall"]["balanced_accuracy"] - best_cross_bacc, 4)

    cap_bits = round(contract.capacity_bits("sustained_vowel_a"), 4)
    valid_count = contract.exact_valid_payload_count("sustained_vowel_a")
    gate_60s_bps = round(cap_bits / contract.MIN_COOLDOWN_S, 4)

    gates = {
        "G-PRIV-2": {
            "pass": cap_bits <= 38.0 and gate_60s_bps <= 0.64,
            "capacity_bits_per_payload": cap_bits,
            "exact_valid_payloads": valid_count,
            "window_gate_60s_bits_per_s": gate_60s_bps,
        },
        "G-DECOY": {
            "pass": (decoy_fa / decoy_total) <= (1.0 / 36.0 + 1e-9) and speech_whisper_fa == 0,
            "false_accepts": decoy_fa,
            "total_decoys": decoy_total,
            "false_accept_rate": round(decoy_fa / decoy_total, 4),
            "speech_whisper_false_accepts": speech_whisper_fa,
            "speech_whisper_total": speech_whisper_total,
        },
        "G-CAL-1": {
            "pass": (
                wp_full["overall"]["roc_auc"] >= 0.90
                and wp_full["overall"]["balanced_accuracy"] >= 0.85
                and wp_full["overall"]["coverage"] >= 0.85
                and auc_gain >= 0.15
                and bacc_gain >= 0.15
            ),
            "within_auc": wp_full["overall"]["roc_auc"],
            "within_bacc": wp_full["overall"]["balanced_accuracy"],
            "within_coverage": wp_full["overall"]["coverage"],
            "best_cross_auc": best_cross_auc,
            "best_cross_bacc": best_cross_bacc,
            "auc_gain": auc_gain,
            "bacc_gain": bacc_gain,
        },
        "G-CAL-2": {
            "pass": (
                wp_full["confounded"]["roc_auc"] >= 0.85
                and wp_full["confounded"]["balanced_accuracy"] >= 0.80
                and cp_pop["confounded"]["balanced_accuracy"] < 0.75
                and cp_clin["confounded"]["balanced_accuracy"] < 0.75
            ),
            "within_conf_auc": wp_full["confounded"]["roc_auc"],
            "within_conf_bacc": wp_full["confounded"]["balanced_accuracy"],
            "cross_pop_conf_bacc": cp_pop["confounded"]["balanced_accuracy"],
            "cross_clin_conf_bacc": cp_clin["confounded"]["balanced_accuracy"],
        },
    }

    # Summarize primary calibration acceptance and per-condition descriptor means
    cal_accepted = sum(1 for r in primary_cal if r["accepted"])
    condition_means = {}
    for subset in ("cal_baseline", "eval_baseline_clean", "eval_baseline_confounded", "eval_loaded_clean", "eval_loaded_confounded"):
        sub_rows = [r["descriptors"] for r in records if r["subset"] == subset and r["accepted"]]
        if sub_rows:
            condition_means[subset] = {
                feat: round(sum(row[feat] for row in sub_rows) / len(sub_rows), 3)
                for feat in contract.DESCRIPTORS
            }

    deterministic = {
        "schema": contract.SCHEMA,
        "source": contract.SOURCE,
        "window_s": contract.WINDOW_S,
        "rate_hz": extractor.RATE,
        "counts": {
            "primary_cal_total": len(primary_cal),
            "primary_cal_accepted": cal_accepted,
            "primary_eval_total": len(primary_eval),
            "hyper_probe_eval_total": len(hyper_eval),
            "decoy_total": decoy_total,
        },
        "privacy": {
            "capacity_bits_per_payload": cap_bits,
            "exact_valid_payloads": valid_count,
            "window_gate_60s_bits_per_s": gate_60s_bps,
        },
        "condition_descriptor_means": condition_means,
        "trackers": tracker_summary,
        "hyperfunctional_probe": hyper_summary,
        "decoys": {
            "total": decoy_total,
            "rejected": decoy_total - decoy_fa,
            "false_accepts": decoy_fa,
            "false_accept_rate": round(decoy_fa / decoy_total, 4),
            "by_family": decoy_families,
            "accepted_ids": [r["scenario_id"] for r in decoys if r["accepted"]],
        },
        "gates": gates,
    }

    wall_s = time.perf_counter() - t0
    rss_mb = _peak_rss_mb()
    runtime = {
        "wall_time_s": round(wall_s, 3),
        "peak_rss_mb": round(rss_mb, 2),
        "within_resource_cap": wall_s < 15.0 and rss_mb < 100.0,
    }
    return deterministic, runtime


def _print_summary(det: dict, runtime: dict) -> None:
    print("=== Sustained-Vowel (/a:/) Vocal-Load Benchmark ===")
    print(
        f"Privacy contract: {det['privacy']['capacity_bits_per_payload']} bits/payload "
        f"({det['privacy']['window_gate_60s_bits_per_s']} bits/s @ 60 s WindowGate)"
    )
    print(
        f"Primary cal accepted: {det['counts']['primary_cal_accepted']}/{det['counts']['primary_cal_total']} | "
        f"Decoys rejected: {det['decoys']['rejected']}/{det['decoys']['total']} "
        f"(FA={det['decoys']['false_accept_rate'] * 100:.1f}%)"
    )
    print("\nTracker comparison (64 held-out primary eval windows):")
    header = f"{'Tracker':<30} {'Cov':>6} {'AUC':>6} {'BAcc':>6} {'Sens':>6} {'Spec':>6} | {'Conf AUC':>8} {'Conf BAcc':>9}"
    print(header)
    print("-" * len(header))
    for name, block in det["trackers"].items():
        ov = block["overall"]
        cf = block["confounded"]
        print(
            f"{name:<30} {ov['coverage'] * 100:5.1f}% {ov['roc_auc']:6.3f} {ov['balanced_accuracy']:6.3f} "
            f"{ov['sensitivity']:6.3f} {ov['specificity']:6.3f} | {cf['roc_auc']:8.3f} {cf['balanced_accuracy']:9.3f}"
        )
    hp = det["hyperfunctional_probe"]["within_person_z_full"]
    print(
        f"\nHyperfunctional probe (within_person_z_full): "
        f"sens={hp['sensitivity']:.3f}, spec={hp['specificity']:.3f}, AUC={hp['roc_auc']:.3f}"
    )
    print("\nGates:")
    for gid, info in det["gates"].items():
        status = "PASS" if info["pass"] else "FAIL"
        print(f"  {gid}: {status} -> {info}")
    print(
        f"\nRuntime: {runtime['wall_time_s']} s | Peak RSS: {runtime['peak_rss_mb']} MB "
        f"(cap <15 s, <100 MB: {'PASS' if runtime['within_resource_cap'] else 'FAIL'})"
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run pure-stdlib sustained-vowel vocal-load benchmark.")
    parser.add_argument("--write", action="store_true", help="Write deterministic results.json")
    parser.add_argument("--json", action="store_true", help="Print deterministic JSON to stdout")
    args = parser.parse_args(argv)

    det, runtime = run_benchmark()
    if args.write:
        out_path = os.path.join(os.path.dirname(__file__), "results.json")
        with open(out_path, "w", encoding="ascii") as fh:
            json.dump(det, fh, indent=2, sort_keys=False)
            fh.write("\n")
    if args.json:
        print(json.dumps(det, indent=2, sort_keys=False))
    else:
        _print_summary(det, runtime)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
