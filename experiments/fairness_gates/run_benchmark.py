"""Single-threaded CLI benchmark runner for the 200-cohort G1-G6 Monte Carlo suite."""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from typing import Optional, Sequence

from .synthetic_cohorts import PROFILE_NAMES, run_monte_carlo


def peak_rss_mb() -> float:
    """Return process peak RSS in MiB (macOS returns bytes; Linux returns KiB)."""
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return ru / (1024.0 * 1024.0)
    return ru / 1024.0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run dual-metric skin-tone fairness gates (G1-G6) synthetic Monte Carlo benchmark."
    )
    parser.add_argument("--cohorts", type=int, default=200, help="Number of seeded cohorts per profile.")
    parser.add_argument("--people-per-stratum", type=int, default=15, help="Participants per stratum (L/M/D).")
    parser.add_argument("--windows-per-person", type=int, default=12, help="Windows per participant per tier.")
    parser.add_argument("--base-seed", type=int, default=0, help="Starting PRNG seed.")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary to stdout.")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    results = run_monte_carlo(
        PROFILE_NAMES,
        n_cohorts=args.cohorts,
        base_seed=args.base_seed,
        people_per_stratum=args.people_per_stratum,
        windows_per_person=args.windows_per_person,
    )
    elapsed_s = time.perf_counter() - t0
    rss_mb = peak_rss_mb()

    results["runtime_s"] = round(elapsed_s, 4)
    results["peak_rss_mb"] = round(rss_mb, 2)

    if args.json:
        print(json.dumps(results, indent=2, sort_keys=True))
        return 0

    print(
        f"MirrXor Fairness Gates G1-G6 Monte Carlo "
        f"({args.cohorts} cohorts x {len(PROFILE_NAMES)} profiles, "
        f"N={args.people_per_stratum*3}/cohort, {args.windows_per_person} win/person/tier)"
    )
    print(f"Runtime: {elapsed_s:.3f}s | Peak RSS: {rss_mb:.2f} MiB")
    print("-" * 108)
    print(
        f"{'Profile':<30} {'T1 Pass':>9} {'T2 Pass':>9} {'Joint':>9} "
        f"{'T1 G1&G2':>10} {'D Cov%':>8} {'D MAE':>7} {'AURC x':>7}"
    )
    print("-" * 108)
    for prof in PROFILE_NAMES:
        row = results["profiles"][prof]
        cov_pct = (row["tier1_mean_stratum_d_coverage"] or 0.0) * 100.0
        mae_d = row["tier1_mean_stratum_d_mae_bpm"]
        aurc_r = row["tier1_mean_aurc_ratio"]
        print(
            f"{prof:<30} "
            f"{row['tier1_pass_count']:>4}/{args.cohorts:<4} "
            f"{row['tier2_pass_count']:>4}/{args.cohorts:<4} "
            f"{row['joint_pass_count']:>4}/{args.cohorts:<4} "
            f"{row['tier1_naive_g1_g2_pass_count']:>5}/{args.cohorts:<4} "
            f"{cov_pct:>7.1f}% "
            f"{(f'{mae_d:.2f}' if mae_d is not None else 'None'):>7} "
            f"{(f'{aurc_r:.2f}' if aurc_r is not None else 'inf'):>7}"
        )
    print("-" * 108)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
