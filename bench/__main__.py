"""MirrXor Bench command line. Run python -m bench --help from the project root."""
import argparse
import json
from pathlib import Path
import sys

from . import aggregate, change_gates, export, render, schema, score

ROOT = Path(__file__).resolve().parent.parent


def emit(report, markdown, args):
    text = markdown(report) if args.format == "markdown" else json.dumps(
        report, indent=2, allow_nan=False) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m bench", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--format", choices=("json", "markdown"), default="json")
    common.add_argument("--out", type=Path, help="Write here in place of standard output")

    windows = argparse.ArgumentParser(add_help=False)
    windows.add_argument("windows", type=Path, help="JSON Lines file, see SCHEMA.md")
    windows.add_argument("--baseline", default="pos")
    windows.add_argument("--baseline-condition", default="original")

    commands.add_parser("export-v02", help="Convert .private/records.json to .private/bench-v02.jsonl")
    commands.add_parser("validate", parents=[windows],
                        help="Check a window file against the schema and protocol")
    run = commands.add_parser("score", parents=[windows, common], help="Score a window file")
    run.add_argument("--min-group-people", type=int, default=5,
                     help="Suppress subgroups with fewer people")
    run.add_argument("--seed", type=int, default=42)
    run.add_argument("--resamples", type=int, default=2000)

    public = commands.add_parser("aggregate", parents=[common],
                                 help="Summarise the published aggregate files")
    public.add_argument("--v01", type=Path, default=ROOT / "results.json")
    public.add_argument("--v02", type=Path, default=ROOT / "results-v02.json")

    gates = commands.add_parser("change-gates", parents=[common],
                                help="Score within-person pulse-change gates G2 to G4")
    gates.add_argument("windows", nargs="?", type=Path,
                       help="JSON Lines file (omit when using --synthetic)")
    gates.add_argument("--synthetic", action="store_true",
                       help="Run the built-in single-threaded synthetic cohort study")
    gates.add_argument("--cohorts", type=int, default=200)
    gates.add_argument("--people", type=int, default=60)
    gates.add_argument("--baseline-condition", default="original")
    gates.add_argument("--state-key", default="state")
    gates.add_argument("--subgroup-key", default="tone")
    gates.add_argument("--min-people", type=int, default=change_gates.MIN_PEOPLE)
    gates.add_argument("--min-group-people", type=int, default=change_gates.MIN_PEOPLE)
    gates.add_argument("--seed", type=int, default=change_gates.DEFAULT_BOOTSTRAP_SEED)
    gates.add_argument("--resamples", type=int, default=change_gates.DEFAULT_RESAMPLES)

    args = parser.parse_args(argv)
    try:
        if args.command == "export-v02":
            print("%d records written to .private/bench-v02.jsonl" % export.export_v02())
        elif args.command == "validate":
            records = schema.load(args.windows)
            score.Bench(records, baseline=args.baseline,
                        baseline_condition=args.baseline_condition)
            print("%d records valid" % len(records))
        elif args.command == "score":
            if args.min_group_people < 1:
                parser.error("--min-group-people must be at least 1")
            emit(score.score(schema.load(args.windows), baseline=args.baseline,
                             baseline_condition=args.baseline_condition,
                             min_group_people=args.min_group_people, seed=args.seed,
                             resamples=args.resamples), render.scored, args)
        elif args.command == "change-gates":
            if args.synthetic:
                if args.windows is not None:
                    parser.error("pass either a windows file or --synthetic, not both")
                if args.cohorts < 1 or args.people < 1:
                    parser.error("--cohorts and --people must be at least 1")
                emit(change_gates.run_cohort_study(
                    cohorts=args.cohorts, count=args.people, seed=args.seed,
                    resamples=args.resamples), render.change_gates, args)
            else:
                if args.windows is None:
                    parser.error("provide a windows file or --synthetic")
                if args.min_people < 1 or args.min_group_people < 1:
                    parser.error("--min-people and --min-group-people must be at least 1")
                emit(change_gates.score_change_gates(
                    schema.load(args.windows),
                    baseline_condition=args.baseline_condition,
                    state_key=args.state_key, subgroup_key=args.subgroup_key,
                    min_people=args.min_people, min_group_people=args.min_group_people,
                    resamples=args.resamples, seed=args.seed),
                    render.change_gates, args)
        else:
            emit(aggregate.report(args.v01, args.v02), render.aggregates, args)
    except (schema.ValidationError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
