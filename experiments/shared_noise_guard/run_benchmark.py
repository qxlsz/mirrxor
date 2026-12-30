"""Locked pure-stdlib benchmark runner for shared_noise_guard.

Executes all 17 preregistered scenarios across the locked evaluation seed block
12000..12099 (1,700 trials), evaluates all 8 competing discriminators, checks
all 7 preregistered gates, measures wall time and peak RSS, and emits JSON +
Markdown reports.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Sequence, Tuple

# Allow running both as `python3 -m experiments.shared_noise_guard.run_benchmark`
# and directly as `python3 experiments/shared_noise_guard/run_benchmark.py`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.shared_noise_guard.discriminators import (
    DISCRIMINATOR_NAMES,
    evaluate_all,
    extract_evidence,
)
from experiments.shared_noise_guard.scenarios import (
    ALL_SCENARIOS,
    LEGACY_NEGATIVES,
    POSITIVE_SCENARIOS,
    SHUFFLED_ADVERSARIAL_NEGATIVES,
    SMOOTHED_SHARED_NEGATIVES,
    generate_trial,
)

LOCKED_SEEDS: Tuple[int, ...] = tuple(range(13000, 13100))
HERE = Path(__file__).resolve().parent


def roc_auc(pos_scores: Sequence[float], neg_scores: Sequence[float]) -> float:
    """Exact Mann-Whitney U ROC-AUC with tie handling (pure stdlib)."""
    n_pos = len(pos_scores)
    n_neg = len(neg_scores)
    if n_pos == 0 or n_neg == 0:
        return 0.0
    combined: List[Tuple[float, int]] = [(s, 1) for s in pos_scores] + [(s, 0) for s in neg_scores]
    combined.sort(key=lambda pair: pair[0])
    rank_sum_pos = 0.0
    i = 0
    total = len(combined)
    while i < total:
        j = i + 1
        while j < total and combined[j][0] == combined[i][0]:
            j += 1
        avg_rank = 0.5 * (i + 1 + j)
        for k in range(i, j):
            if combined[k][1] == 1:
                rank_sum_pos += avg_rank
        i = j
    u = rank_sum_pos - 0.5 * n_pos * (n_pos + 1)
    return u / (n_pos * n_neg)


def peak_rss_mb() -> float:
    """Peak resident set size in MiB (macOS reports bytes, Linux reports KiB)."""
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return ru / (1024.0 * 1024.0)
    return ru / 1024.0


def run_suite(seeds: Sequence[int] = LOCKED_SEEDS) -> Dict[str, Any]:
    t0 = time.perf_counter()
    c0 = time.process_time()

    # Per-discriminator, per-scenario accumulators
    counts: Dict[str, Dict[str, Dict[str, Any]]] = {
        d: {
            sc: dict(
                total=0,
                accepted=0,
                within5=0,
                over10=0,
                abs_errors=[],
                reasons=Counter(),
            )
            for sc in ALL_SCENARIOS
        }
        for d in DISCRIMINATOR_NAMES
    }
    pos_scores: Dict[str, List[float]] = {d: [] for d in DISCRIMINATOR_NAMES}
    neg_scores: Dict[str, List[float]] = {d: [] for d in DISCRIMINATOR_NAMES}
    hard_neg_scores: Dict[str, List[float]] = {d: [] for d in DISCRIMINATOR_NAMES}
    common_stats: Dict[str, List[float]] = {sc: [] for sc in ALL_SCENARIOS}

    hard_neg_set = set(SMOOTHED_SHARED_NEGATIVES) | set(SHUFFLED_ADVERSARIAL_NEGATIVES)

    for sc in ALL_SCENARIOS:
        for seed in seeds:
            trial = generate_trial(sc, seed)
            ev = extract_evidence(trial.rgb)
            common_stats[sc].append(ev.v04_common)
            decisions = evaluate_all(ev)
            for d_name, dec in decisions.items():
                cell = counts[d_name][sc]
                cell["total"] += 1
                cell["reasons"][dec.reason] += 1
                if trial.has_pulse:
                    pos_scores[d_name].append(dec.score)
                else:
                    neg_scores[d_name].append(dec.score)
                    if sc in hard_neg_set:
                        hard_neg_scores[d_name].append(dec.score)
                if dec.accepted:
                    cell["accepted"] += 1
                    if trial.has_pulse and trial.true_bpm is not None and dec.bpm is not None:
                        err = abs(dec.bpm - trial.true_bpm)
                        cell["abs_errors"].append(err)
                        if err <= 5.0:
                            cell["within5"] += 1
                        if err > 10.0:
                            cell["over10"] += 1

    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0
    rss_mb = peak_rss_mb()

    # Finalize summary metrics & locked gates
    summary: Dict[str, Any] = {}
    for d_name in DISCRIMINATOR_NAMES:
        per_sc: Dict[str, Any] = {}
        for sc in ALL_SCENARIOS:
            c = counts[d_name][sc]
            tot = c["total"]
            acc = c["accepted"]
            errs = c["abs_errors"]
            row: Dict[str, Any] = dict(
                total=tot,
                accepted=acc,
                rate=round(acc / tot, 6) if tot else 0.0,
                top_reasons=dict(c["reasons"].most_common(4)),
            )
            if sc in POSITIVE_SCENARIOS:
                row["within5"] = c["within5"]
                row["yield5"] = round(c["within5"] / tot, 6) if tot else 0.0
                row["over10"] = c["over10"]
                row["mae"] = round(sum(errs) / len(errs), 4) if errs else None
            per_sc[sc] = row

        # Pooled group rates
        def _pool_rate(group: Sequence[str]) -> Tuple[int, int, float]:
            a = sum(per_sc[s]["accepted"] for s in group)
            t = sum(per_sc[s]["total"] for s in group)
            return a, t, (a / t if t else 0.0)

        leg_a, leg_t, leg_r = _pool_rate(LEGACY_NEGATIVES)
        sm_a, sm_t, sm_r = _pool_rate(SMOOTHED_SHARED_NEGATIVES)
        sh_a, sh_t, sh_r = _pool_rate(SHUFFLED_ADVERSARIAL_NEGATIVES)

        sm_max = max(per_sc[s]["rate"] for s in SMOOTHED_SHARED_NEGATIVES)
        sh_max = max(per_sc[s]["rate"] for s in SHUFFLED_ADVERSARIAL_NEGATIVES)

        clean_rec = per_sc["pos_clean"]["rate"]
        clean_y5 = per_sc["pos_clean"]["yield5"]
        clean_mae = per_sc["pos_clean"]["mae"]
        mod_rec = per_sc["pos_moderate_snr"]["rate"]
        mod_y5 = per_sc["pos_moderate_snr"]["yield5"]
        mod_mae = per_sc["pos_moderate_snr"]["mae"]

        hi_y5 = per_sc["pos_high_common_starved"]["yield5"]
        lo_y5 = per_sc["pos_low_common_starved"]["yield5"]
        low_snr_rec = per_sc["pos_low_snr"]["rate"]

        gates = {
            "G1_legacy_zero_fa": leg_a == 0,
            "G2_smoothed_shared_le_1pct": sm_max <= 0.01 and sm_r <= 0.01,
            "G3_shuffled_decoys_le_1pct": sh_max <= 0.01 and sh_r <= 0.01,
            "G4_clean_mod_recall_ge_95pct": (
                clean_rec >= 0.95
                and clean_y5 >= 0.95
                and (clean_mae is not None and clean_mae <= 2.0)
                and mod_rec >= 0.95
                and mod_y5 >= 0.95
                and (mod_mae is not None and mod_mae <= 2.0)
            ),
            "G5_spatial_starved_ge_90pct": hi_y5 >= 0.90 and lo_y5 >= 0.90,
            "G6_low_snr_ge_70pct": low_snr_rec >= 0.70,
            "G7_resource_budget": wall_s < 20.0 and rss_mb < 150.0,
        }

        summary[d_name] = dict(
            all_gates_pass=all(gates.values()),
            gates=gates,
            pooled=dict(
                legacy_fa=f"{leg_a}/{leg_t}",
                legacy_fa_rate=round(leg_r, 6),
                smoothed_shared_fa=f"{sm_a}/{sm_t}",
                smoothed_shared_fa_rate=round(sm_r, 6),
                smoothed_shared_max_scenario_fa=round(sm_max, 6),
                shuffled_decoy_fa=f"{sh_a}/{sh_t}",
                shuffled_decoy_fa_rate=round(sh_r, 6),
                shuffled_decoy_max_scenario_fa=round(sh_max, 6),
            ),
            roc_auc_all_neg=round(roc_auc(pos_scores[d_name], neg_scores[d_name]), 6),
            roc_auc_hard_neg=round(roc_auc(pos_scores[d_name], hard_neg_scores[d_name]), 6),
            scenarios=per_sc,
        )

    scenario_common = {
        sc: dict(
            mean=round(sum(vals) / len(vals), 4),
            min=round(min(vals), 4),
            max=round(max(vals), 4),
        )
        for sc, vals in common_stats.items()
    }

    return dict(
        schema="shared_noise_guard/v1",
        seeds=dict(start=seeds[0], end=seeds[-1], count=len(seeds)),
        total_trials=len(ALL_SCENARIOS) * len(seeds),
        runtime=dict(wall_seconds=round(wall_s, 3), cpu_seconds=round(cpu_s, 3), peak_rss_mb=round(rss_mb, 2)),
        scenario_broadband_common=scenario_common,
        discriminators=summary,
    )


def format_markdown(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    rt = report["runtime"]
    seeds = report["seeds"]
    lines.append("# Shared-Noise & Shuffled-Decoy Guard Benchmark Results")
    lines.append("")
    lines.append(
        f"- **Locked evaluation seed block:** `{seeds['start']}..{seeds['end']}` "
        f"(`{seeds['count']}` seeds × `{len(ALL_SCENARIOS)}` scenarios = `{report['total_trials']}` trials)"
    )
    lines.append(
        f"- **Runtime (single-threaded pure stdlib):** `{rt['wall_seconds']:.3f} s` wall time "
        f"(`{rt['cpu_seconds']:.3f} s` CPU time; cap `< 20.0 s`), `{rt['peak_rss_mb']:.2f} MiB` peak RSS (cap `< 150 MiB`)."
    )
    lines.append("")
    lines.append("## 1. Gate Summary Across Competing Discriminators")
    lines.append("")
    lines.append(
        "| Discriminator | All Gates | Legacy FA | Smoothed/Shared FA | Shuffled/Decoy FA | "
        "Clean / Mod Yield5 | Hi/Lo Common Yield5 | Low-SNR Recall | ROC-AUC (Hard Neg) |"
    )
    lines.append("|---|:---:|---:|---:|---:|---:|---:|---:|---:|")
    for d_name in DISCRIMINATOR_NAMES:
        d = report["discriminators"][d_name]
        sc = d["scenarios"]
        p = d["pooled"]
        status = "**PASS**" if d["all_gates_pass"] else "FAIL"
        lines.append(
            f"| `{d_name}` | {status} | {p['legacy_fa']} | "
            f"{p['smoothed_shared_fa']} ({100*p['smoothed_shared_fa_rate']:.1f}%) | "
            f"{p['shuffled_decoy_fa']} ({100*p['shuffled_decoy_fa_rate']:.1f}%) | "
            f"{100*sc['pos_clean']['yield5']:.0f}% / {100*sc['pos_moderate_snr']['yield5']:.0f}% | "
            f"{100*sc['pos_high_common_starved']['yield5']:.0f}% / {100*sc['pos_low_common_starved']['yield5']:.0f}% | "
            f"{100*sc['pos_low_snr']['rate']:.0f}% | {d['roc_auc_hard_neg']:.4f} |"
        )

    lines.append("")
    lines.append("## 2. Per-Scenario Breakdown (Accepted / 100)")
    lines.append("")
    header = "| Scenario | Broadband `common` (mean) | " + " | ".join(f"`{d.split('_')[0]}`" for d in DISCRIMINATOR_NAMES) + " |"
    sep = "|---|---:|" + "|".join("---:" for _ in DISCRIMINATOR_NAMES) + "|"
    lines.append(header)
    lines.append(sep)
    for sc in ALL_SCENARIOS:
        cm = report["scenario_broadband_common"][sc]["mean"]
        vals = []
        for d_name in DISCRIMINATOR_NAMES:
            cell = report["discriminators"][d_name]["scenarios"][sc]
            if sc in POSITIVE_SCENARIOS:
                mae_str = f"{cell['mae']:.2f}" if cell["mae"] is not None else "—"
                vals.append(f"{cell['accepted']} ({cell['within5']} w5, {mae_str})")
            else:
                vals.append(f"{cell['accepted']}")
        lines.append(f"| `{sc}` | {cm:.3f} | " + " | ".join(vals) + " |")

    lines.append("")
    lines.append("## 3. Locked Gate Audit (`D6_multi_axis_guard` vs `D0_v04_proxy`)")
    lines.append("")
    lines.append("| Gate | `D0_v04_proxy` | `D6_multi_axis_guard` | `D7_multi_axis_plus_harmonic` |")
    lines.append("|---|:---:|:---:|:---:|")
    gate_keys = list(report["discriminators"]["D6_multi_axis_guard"]["gates"].keys())
    for gk in gate_keys:
        g0 = "PASS" if report["discriminators"]["D0_v04_proxy"]["gates"][gk] else "FAIL"
        g6 = "PASS" if report["discriminators"]["D6_multi_axis_guard"]["gates"][gk] else "FAIL"
        g7 = "PASS" if report["discriminators"]["D7_multi_axis_plus_harmonic"]["gates"][gk] else "FAIL"
        lines.append(f"| `{gk}` | {g0} | **{g6}** | {g7} |")

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run locked shared_noise_guard benchmark.")
    parser.add_argument("--seed-start", type=int, default=13000)
    parser.add_argument("--seed-count", type=int, default=100)
    parser.add_argument("--json-out", type=Path, default=HERE / "results.json")
    parser.add_argument("--md-out", type=Path, default=HERE / "RESULTS.md")
    args = parser.parse_args()

    seeds = tuple(range(args.seed_start, args.seed_start + args.seed_count))
    report = run_suite(seeds)
    args.json_out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    args.md_out.write_text(format_markdown(report))

    d6 = report["discriminators"]["D6_multi_axis_guard"]
    d0 = report["discriminators"]["D0_v04_proxy"]
    print(
        f"Completed {report['total_trials']} trials in {report['runtime']['wall_seconds']:.3f}s "
        f"(peak RSS {report['runtime']['peak_rss_mb']:.2f} MiB)."
    )
    print(
        f"D0_v04_proxy: smoothed_FA={d0['pooled']['smoothed_shared_fa']}, "
        f"shuffled_FA={d0['pooled']['shuffled_decoy_fa']}, all_gates={d0['all_gates_pass']}"
    )
    print(
        f"D6_multi_axis_guard: smoothed_FA={d6['pooled']['smoothed_shared_fa']}, "
        f"shuffled_FA={d6['pooled']['shuffled_decoy_fa']}, all_gates={d6['all_gates_pass']}"
    )


if __name__ == "__main__":
    main()
