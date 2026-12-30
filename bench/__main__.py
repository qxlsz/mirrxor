"""MirrXor Bench command line. Run python -m bench --help from the project root."""
import argparse
import json
from pathlib import Path
import sys

from . import aggregate, change_gates, compression_guard, export, fairness_gates, render, schema, score

ROOT = Path(__file__).resolve().parent.parent


def _reject_nan_constant(token):
    raise ValueError("Non-finite JSON constant not allowed: %s" % token)


def _load_compression_spec(args):
    if args.spec is not None:
        raw = sys.stdin.read() if str(args.spec) == "-" else args.spec.read_text(encoding="utf-8")
        return json.loads(raw, parse_constant=_reject_nan_constant)
    spec = {}
    if args.codec is not None:
        spec["codec"] = args.codec
    if args.width is not None:
        spec["width"] = args.width
    if args.height is not None:
        spec["height"] = args.height
    if args.fps is not None:
        spec["fps"] = args.fps
    if args.video_bitrate_bps is not None:
        spec["video_bitrate_bps"] = args.video_bitrate_bps
    if args.video_bytes is not None:
        spec["video_bytes"] = args.video_bytes
    if args.container_bytes is not None:
        spec["container_bytes"] = args.container_bytes
    if args.duration_sec is not None:
        spec["duration_sec"] = args.duration_sec
    if args.frame_count is not None:
        spec["frame_count"] = args.frame_count
    if args.audio_bitrate_bps is not None:
        spec["audio_bitrate_bps"] = args.audio_bitrate_bps
    if args.has_audio is not None:
        spec["has_audio"] = args.has_audio
    if args.b_frames_present is not None:
        spec["b_frames_present"] = args.b_frames_present
    if args.gop_length is not None:
        spec["gop_length"] = args.gop_length
    if args.crf is not None:
        spec["crf"] = args.crf
    if args.rate_control is not None:
        spec["rate_control"] = args.rate_control
    if args.chroma_subsampling is not None:
        spec["chroma_subsampling"] = args.chroma_subsampling
    if args.mrxr_profile is not None:
        spec["mrxr_profile"] = args.mrxr_profile
    if args.color_space is not None:
        spec["color_space"] = args.color_space
    if not spec:
        raise ValueError("Provide a JSON spec file or stream metadata flags (e.g. --codec, --width, --height, --fps)")
    return spec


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

    fg = commands.add_parser(
        "fairness-gates", parents=[common],
        help="Evaluate dual-metric skin-tone fairness gates G1-G6 on a window file or synthetic cohorts")
    fg.add_argument("windows", nargs="?", type=Path, help="JSON Lines file, see SCHEMA.md")
    fg.add_argument("--synthetic", action="store_true",
                    help="Run the built-in 6-profile synthetic Monte Carlo fairness study")
    fg.add_argument("--cohorts", type=int, default=200,
                    help="Cohorts per profile for --synthetic")
    fg.add_argument("--people-per-stratum", type=int, default=15,
                    help="Participants per stratum (L/M/D) for --synthetic")
    fg.add_argument("--windows-per-person", type=int, default=12,
                    help="Windows per participant per tier for --synthetic")
    fg.add_argument("--condition", "--baseline-condition", dest="condition", default="original",
                    help="Condition for single-tier or Tier 1 evaluation")
    fg.add_argument("--tier", choices=("tier1", "tier2"), default="tier1",
                    help="Operating tier for single-tier evaluation")
    fg.add_argument("--tier2-condition", default=None,
                    help="Optional second condition for joint Tier 1 + Tier 2 evaluation")
    fg.add_argument("--arm", default=None,
                    help="Evaluate one arm (default: all arms present in test windows)")
    fg.add_argument("--stratum-key", default="tone",
                    help="Subgroup key holding skin-tone stratum labels")
    fg.add_argument("--stratum-map", default=None,
                    help="Optional comma-separated token=L|M|D mapping (e.g. tone_a=L,tone_b=M,tone_c=D)")
    fg.add_argument("--min-group-people", type=int, default=5,
                    help="Minimum participants per stratum (fail closed below this)")
    fg.add_argument("--resamples", type=int, default=0,
                    help="Stratified whole-participant bootstrap resamples (0 disables)")
    fg.add_argument("--seed", type=int, default=None,
                    help="PRNG seed (defaults to 0 for --synthetic, 42 for file bootstrap)")

    comp = commands.add_parser("compression-check", parents=[common],
                               help="Run the 0.015 bppf compression and capture preflight guard")
    comp.add_argument("spec", nargs="?", type=Path,
                      help="JSON spec, batch array, or vector bundle path (or '-' for stdin)")
    comp.add_argument("--kind", choices=("stream", "mediarecorder", "avassetwriter"),
                      default="stream", help="Validator kind when not specified in JSON")
    comp.add_argument("--strict", action="store_true",
                      help="Exit with status 2 if any evaluated item has verdict 'reject'")
    comp.add_argument("--codec", help="Video codec or alias (e.g. h264, hevc, vp9, av1, prores, mrxr_v1)")
    comp.add_argument("--width", type=int)
    comp.add_argument("--height", type=int)
    comp.add_argument("--fps", type=float)
    comp.add_argument("--video-bitrate-bps", type=float)
    comp.add_argument("--video-bytes", type=int)
    comp.add_argument("--container-bytes", type=int)
    comp.add_argument("--duration-sec", type=float)
    comp.add_argument("--frame-count", type=int)
    comp.add_argument("--audio-bitrate-bps", type=float)
    audio_group = comp.add_mutually_exclusive_group()
    audio_group.add_argument("--has-audio", dest="has_audio", action="store_true", default=None)
    audio_group.add_argument("--no-audio", dest="has_audio", action="store_false")
    bframe_group = comp.add_mutually_exclusive_group()
    bframe_group.add_argument("--b-frames-present", dest="b_frames_present", action="store_true", default=None)
    bframe_group.add_argument("--no-b-frames", dest="b_frames_present", action="store_false")
    comp.add_argument("--gop-length", type=int)
    comp.add_argument("--crf", type=float)
    comp.add_argument("--rate-control")
    comp.add_argument("--chroma-subsampling")
    comp.add_argument("--mrxr-profile")
    comp.add_argument("--color-space")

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
                try:
                    loaded = schema.load(args.windows)
                except (UnicodeDecodeError, OverflowError, RecursionError):
                    raise schema.ValidationError("unreadable or malformed window file") from None
                emit(change_gates.score_change_gates(
                    loaded,
                    baseline_condition=args.baseline_condition,
                    state_key=args.state_key, subgroup_key=args.subgroup_key,
                    min_people=args.min_people, min_group_people=args.min_group_people,
                    resamples=args.resamples, seed=args.seed),
                    render.change_gates, args)
        elif args.command == "fairness-gates":
            if args.synthetic:
                if args.windows is not None:
                    parser.error("pass either a windows file or --synthetic, not both")
                if args.cohorts < 1 or args.people_per_stratum < 1 or args.windows_per_person < 1:
                    parser.error("--cohorts, --people-per-stratum and --windows-per-person must be at least 1")
                seed = 0 if args.seed is None else args.seed
                emit(fairness_gates.run_cohort_study(
                    cohorts=args.cohorts, people_per_stratum=args.people_per_stratum,
                    windows_per_person=args.windows_per_person, seed=seed),
                    render.fairness_gates, args)
            else:
                if args.windows is None:
                    parser.error("provide a windows file or --synthetic")
                if args.min_group_people < 1:
                    parser.error("--min-group-people must be at least 1")
                if args.resamples < 0:
                    parser.error("--resamples must be >= 0")
                seed = 42 if args.seed is None else args.seed
                smap = fairness_gates.parse_stratum_map(args.stratum_map)
                try:
                    loaded = schema.load(args.windows)
                except (UnicodeDecodeError, OverflowError, RecursionError):
                    raise schema.ValidationError("unreadable or malformed window file") from None
                emit(fairness_gates.score_fairness_gates(
                    loaded,
                    arms=[args.arm] if args.arm else None,
                    tier=args.tier,
                    condition=args.condition,
                    tier2_condition=args.tier2_condition,
                    stratum_key=args.stratum_key,
                    stratum_map=smap,
                    min_people_per_stratum=args.min_group_people,
                    bootstrap_resamples=args.resamples,
                    bootstrap_seed=seed),
                    render.fairness_gates, args)
        elif args.command == "compression-check":
            try:
                payload = _load_compression_spec(args)
                report = compression_guard.check_payload(payload, default_kind=args.kind)
            except (ValueError, KeyError, json.JSONDecodeError,
                    UnicodeDecodeError, OverflowError, RecursionError) as error:
                parser.error(str(error))
            emit(report, render.compression_check, args)
            if args.strict and compression_guard.has_rejections(report):
                sys.exit(2)
        else:
            emit(aggregate.report(args.v01, args.v02), render.aggregates, args)
    except (schema.ValidationError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
