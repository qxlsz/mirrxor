"""Command line. Run python3 -m experiments.spo2_bp_audit --help from the project root."""
import argparse
import json
from pathlib import Path

from . import study


def counts(values):
    return ", ".join("%s %d" % item for item in sorted(values.items(), key=lambda kv: -kv[1]))


def markdown(report, size):
    """Verdicts at one cohort size, then pass counts across sizes."""
    rows = report["sizes"][size]
    out = ["## Verdicts at %s people, %d invented cohorts" % (size, report["seeds"]), "",
           "| Blood pressure model | Resting MAE | Resting BHS grade | Within 5 ± 8 at rest | "
           "Draft change test | All gates | First failed gate |", "|---|---:|---|---:|---:|---:|---|"]
    for name, r in rows.items():
        if "rest_mae" in r:
            out.append("| %s | %.1f mmHg | %s | %d | %d | **%d** | %s |" % (
                name, r["rest_mae"], counts(r["rest_grade"]), r["rest_within_5_8"],
                r["draft_change_test"], r["passed"], counts(r["first_failure"])))
    out += ["", "| Oxygen model | Resting A_rms | Resting-only set blocked by G1 | A_rms 70–100% | "
            "All gates | First failed gate |", "|---|---:|---:|---:|---:|---|"]
    for name, r in rows.items():
        if "rest_a_rms" in r:
            out.append("| %s | %.1f | %d | %.1f | **%d** | %s |" % (
                name, r["rest_a_rms"], r["rest_only_blocked"], r["a_rms"], r["passed"],
                counts(r["first_failure"])))
    out += ["", "## Cohorts passing all gates, by size", "",
            "| Model | " + " | ".join(report["sizes"]) + " |", "|---|" + "---:|" * len(report["sizes"])]
    out += ["| %s | %s |" % (name, " | ".join(str(s[name]["passed"]) for s in report["sizes"].values()))
            for name in rows]
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m experiments.spo2_bp_audit",
                                     description="Audit invented models against the locked gates.")
    parser.add_argument("--seeds", type=int, default=study.SEEDS, help="cohorts per size")
    parser.add_argument("--sizes", type=int, nargs="+", default=study.SIZES, help="people per cohort")
    parser.add_argument("--workers", type=int, default=2, help="processes, results do not depend on it")
    parser.add_argument("--json", type=Path, help="also write the full report here")
    args = parser.parse_args(argv)
    if args.seeds < 2 or args.workers < 1 or min(args.sizes) < 3:
        parser.error("need at least 2 seeds, 1 worker and 3 people")
    report = study.run(args.seeds, tuple(args.sizes), args.workers)
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    shown = "60" if "60" in report["sizes"] else str(args.sizes[-1])
    print(markdown(report, shown), end="")


if __name__ == "__main__":
    main()
