"""Dense 12-hour synthetic latency and memory benchmark for incremental comparison stats.

Pure standard library, deterministic synthetic fixtures only, unique temporary directory
for CSV import tests (automatically cleaned up). Never modifies calibration or mac_app.

Run with:
    python3.13 -m experiments.stats_latency.benchmark --output experiments/stats_latency/results.json
"""
from __future__ import annotations

import argparse
import gc
import json
from pathlib import Path
import platform
import random
import resource
import sys
import tempfile
import time
import tracemalloc

from mac_app.session import TYPED, utc

from .incremental import (
    BaselineFullSession,
    DirtyCacheSession,
    ExactIncrementalSession,
    IndexedExactIncrementalSession,
    NaiveFloatIncrementalSession,
    exact_reference_stats,
)

START = 1_800_000_000.0
CHECKPOINTS = (0, 3_600, 14_400, 28_800, 43_200)  # 0h, 1h, 4h, 8h, 12h

CANDIDATES = (
    ("baseline_full", BaselineFullSession),
    ("dirty_cache", DirtyCacheSession),
    ("naive_float_inc", NaiveFloatIncrementalSession),
    ("exact_inc", ExactIncrementalSession),
    ("indexed_exact_inc", IndexedExactIncrementalSession),
)


def _window_result(end_rel: float, bpm: float | None) -> dict:
    return {
        "window_start": end_rel - 20.0,
        "window_end": end_rel,
        "bpm": bpm,
        "status": "accepted" if bpm is not None else "motion",
    }


def _pct(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((len(sorted_vals) - 1) * p))))
    return sorted_vals[idx]


def _summarize_ms(samples_ms: list[float]) -> dict[str, float]:
    s = sorted(samples_ms)
    return {
        "p50_ms": round(_pct(s, 0.50), 6),
        "p95_ms": round(_pct(s, 0.95), 6),
        "p99_ms": round(_pct(s, 0.99), 6),
        "max_ms": round(s[-1], 6),
        "total_ms": round(sum(s), 4),
    }


def _step_dense_second(sess, sec: int, delayed_queue: list[tuple[float, float]]) -> None:
    """Advance one dense 1-second synthetic step with ~80% accepted windows, delayed arrivals,
    duplicates, typed readings, typed->Watch overwrites, conflicts, and ~5% live sync gaps
    left open for post-stop CSV backfill."""
    accepted = sec % 5 != 0
    bpm = round(68.0 + ((sec * 17) % 41) * 0.35 + ((sec // 900) % 5) * 1.1, 3) if accepted else None
    sess.append(_window_result(20.0 + sec, bpm), START)

    # Flush a delayed arrival from earlier in the session (out-of-order Watch delivery).
    if delayed_queue and sec % 17 == 0:
        d_stamp, d_bpm = delayed_queue.pop(0)
        sess.pair(d_stamp, d_bpm, "Relay")

    stamp = START + 20.0 + sec - 0.4
    watch_bpm = round(69.2 + ((sec * 13) % 37) * 0.35, 3)

    if sec % 600 == 1:
        # Typed reading on an accepted window (stays typed unless overwritten on even blocks).
        sess.pair(START + 20.0 + sec - 0.5, round(watch_bpm + 1.5, 3), TYPED)
        if sec % 1200 == 1:
            # Watch sample arrives right after and overwrites the typed reading on this window.
            sess.pair(stamp, watch_bpm, "Relay")
    elif sec % 23 == 0:
        # Simulate occasional live Watch relay dropout so post-stop CSV has genuine delayed matches.
        return
    elif sec % 17 == 0 and sec > 180:
        # Hold this Watch sample for delayed out-of-order delivery later.
        delayed_queue.append((stamp, watch_bpm))
    else:
        sess.pair(stamp, watch_bpm, "Relay")
        if sec % 151 == 0 and accepted:
            # Conflict cancellation on an accepted paired window (~218 conflicts over 12 h).
            sess.pair(stamp, round(watch_bpm + 22.0, 3), "Relay")
        elif sec % 73 == 0 and accepted:
            # Exact duplicate arrival from another delivery.
            sess.pair(stamp, watch_bpm, "CSV", "CSV dup")
        elif sec % 109 == 0 and accepted:
            # Whole-second truncated cross-source repeat.
            sess.pair(float(int(stamp)), watch_bpm, "CSV", "CSV trunc")


def _measure_clean_reads(sess, reps: int = 31) -> dict[str, dict[str, float]]:
    # Warm once so DirtyCache is in its clean state.
    sess.paint_summary()
    stats_ms = []
    paint_ms = []
    for _ in range(reps):
        t0 = time.perf_counter()
        sess.stats()
        stats_ms.append((time.perf_counter() - t0) * 1000.0)
        t0 = time.perf_counter()
        sess.paint_summary()
        paint_ms.append((time.perf_counter() - t0) * 1000.0)
    return {"stats_clean": _summarize_ms(stats_ms), "paint_summary_clean": _summarize_ms(paint_ms)}


def _measure_30hz_cadence(sess, start_sec: int, seconds: int = 20) -> dict[str, float]:
    """30 Hz paint with 1 Hz dense Watch arrivals (20 simulated seconds = 600 paints)."""
    samples_ms = []
    for frame in range(seconds * 30):
        if frame % 30 == 0:
            sec = start_sec + (frame // 30)
            sess.append(_window_result(20.0 + sec, 73.25), START)
            stamp = START + 20.0 + sec - 0.4
            sess.pair(stamp, 72.15, "Relay")
        t0 = time.perf_counter()
        sess.paint_summary()
        samples_ms.append((time.perf_counter() - t0) * 1000.0)
    return _summarize_ms(samples_ms)


def _measure_pair_write_latencies(sess, start_sec: int) -> dict[str, dict[str, float]]:
    """Measure per-call pair() latency at 12-hour depth across mutation types."""
    # Pre-append 200 fresh windows at the tail of the 12-hour session.
    for offset in range(200):
        sec = start_sec + offset
        sess.append(_window_result(20.0 + sec, 74.0 + (offset % 7) * 0.2), START)

    insert_us = []
    dup_us = []
    overwrite_us = []
    conflict_mid_us = []
    conflict_latest_us = []

    # 1. Normal Watch inserts (50) + duplicates (50)
    for offset in range(50):
        sec = start_sec + offset
        stamp = START + 20.0 + sec - 0.4
        t0 = time.perf_counter()
        sess.pair(stamp, 72.5, "Relay")
        insert_us.append((time.perf_counter() - t0) * 1e6)

        t0 = time.perf_counter()
        sess.pair(stamp, 72.5, "Relay")
        dup_us.append((time.perf_counter() - t0) * 1e6)

    # 2. Typed -> Watch overwrites (50)
    for offset in range(50, 100):
        sec = start_sec + offset
        sess.pair(START + 20.0 + sec - 0.5, 76.0, TYPED)
        t0 = time.perf_counter()
        sess.pair(START + 20.0 + sec - 0.4, 73.0, "Relay")
        overwrite_us.append((time.perf_counter() - t0) * 1e6)

    # 3. Conflict cancellation of older (mid-session) Watch pairs (30)
    mid_targets = [w for w in sess.pairs[10_000:10_200] if not w.typed and w.observed is not None][:30]
    for w in mid_targets:
        t0 = time.perf_counter()
        sess.pair(w.observed, w.watch + 15.0, "Relay")
        conflict_mid_us.append((time.perf_counter() - t0) * 1e6)

    # 4. Conflict cancellation of the current latest pair + immediate latest_pair() read (30)
    for offset in range(100, 130):
        sec = start_sec + offset
        stamp = START + 20.0 + sec - 0.4
        sess.pair(stamp, 73.5, "Relay")
    for offset in range(129, 99, -1):
        sec = start_sec + offset
        stamp = START + 20.0 + sec - 0.4
        t0 = time.perf_counter()
        sess.pair(stamp, 95.0, "Relay")
        sess.paint_summary()
        conflict_latest_us.append((time.perf_counter() - t0) * 1e6)

    def _us_stats(xs: list[float]) -> dict[str, float]:
        s = sorted(xs)
        return {
            "p50_us": round(_pct(s, 0.50), 3),
            "p95_us": round(_pct(s, 0.95), 3),
            "max_us": round(s[-1], 3),
        }

    return {
        "watch_insert": _us_stats(insert_us),
        "duplicate_skip": _us_stats(dup_us),
        "typed_to_watch_overwrite": _us_stats(overwrite_us),
        "conflict_mid_session": _us_stats(conflict_mid_us),
        "conflict_latest_plus_summary": _us_stats(conflict_latest_us),
    }


def _measure_catastrophic_cancellation(cls) -> dict[str, float | bool]:
    from mac_app.session import Session

    base = Session()
    cand = cls()
    first_res = _window_result(20.0, 72.000001)
    for s in (base, cand):
        s.append(first_res, START)
        s.pair(START + 19.5, 72.0, "Relay")

    rng = random.Random(2026)
    stamps = []
    for idx in range(1, 2_001):
        end_rel = 20.0 + idx
        cam = 180.0 - rng.random() * 0.01
        wat = 5.0 + rng.random() * 0.01
        res = _window_result(end_rel, cam)
        stamp = START + end_rel - 0.5
        stamps.append((stamp, wat))
        for s in (base, cand):
            s.append(res, START)
            s.pair(stamp, wat, "Relay")
    for stamp, wat in stamps:
        for s in (base, cand):
            s.pair(stamp, wat + 10.0, "Relay")

    b_n, b_mae, b_bias = base.stats()
    c_n, c_mae, c_bias = cand.stats()
    return {
        "exact_equal": (c_n, c_mae, c_bias) == (b_n, b_mae, b_bias),
        "mae_abs_err": abs((c_mae or 0.0) - (b_mae or 0.0)),
        "bias_abs_err": abs((c_bias or 0.0) - (b_bias or 0.0)),
    }


def run_benchmark() -> dict:
    # Warm up one-time stdlib/runtime allocations so first-candidate tracemalloc baselines are clean.
    warm = BaselineFullSession()
    warm_q: list[tuple[float, float]] = []
    for sec in range(1, 60):
        _step_dense_second(warm, sec, warm_q)
    _measure_clean_reads(warm, reps=5)
    warm.reset()
    del warm, warm_q
    gc.collect()

    results: dict = {
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "candidates": {},
    }

    # Build a deterministic 5,000-row post-stop CSV file in a unique temporary directory.
    with tempfile.TemporaryDirectory(prefix="sprint-stats-bench-") as tmp:
        csv_path = Path(tmp) / "post_stop_5000.csv"
        rng = random.Random(9001)
        csv_lines = ["timestamp_utc,bpm\n"]
        for k in range(5_000):
            sec = rng.randint(1, 43_200)
            if k % 10 == 0:
                # Whole-second truncated duplicate
                stamp = float(int(START + 20.0 + sec - 0.4))
                bpm = round(69.2 + ((sec * 13) % 37) * 0.35, 3)
            elif k % 25 == 0:
                # Conflicting BPM on an existing timestamp
                stamp = START + 20.0 + sec - 0.4
                bpm = round(95.0 + (k % 11) * 0.2, 3)
            else:
                # Delayed sample targeting historical window
                stamp = START + 20.0 + sec - rng.uniform(0.1, 1.4)
                bpm = round(65.0 + (k % 23) * 0.5, 3)
            csv_lines.append(f"{utc(stamp)},{bpm}\n")
        csv_path.write_text("".join(csv_lines), encoding="utf-8")

        baseline_checkpoints: dict[str, dict] = {}
        baseline_12h_heap_bytes: int = 0
        baseline_post_csv_summary = None

        for name, cls in CANDIDATES:
            gc.collect()
            tracemalloc.start()
            try:
                base_mem, _ = tracemalloc.get_traced_memory()
                sess = cls()
                delayed_queue: list[tuple[float, float]] = []
                checkpoints: dict[str, dict] = {}

                def record_checkpoint(label: str) -> dict:
                    gc.collect()
                    cur_mem, peak_mem = tracemalloc.get_traced_memory()
                    stats, latest, typed_n = sess.paint_summary()
                    clean = _measure_clean_reads(sess, reps=25)
                    return {
                        "windows": len(sess.windows),
                        "pairs": len(sess.pairs),
                        "usable": sess.usable,
                        "overlap": len(sess.overlap),
                        "disputed": len(sess.disputed),
                        "typed": typed_n,
                        "stats": list(stats),
                        "latest_end": latest.end if latest is not None else None,
                        "heap_bytes": max(0, cur_mem - base_mem),
                        "heap_mib": round(max(0, cur_mem - base_mem) / (1024 * 1024), 4),
                        "peak_mib": round(max(0, peak_mem - base_mem) / (1024 * 1024), 4),
                        **clean,
                    }

                checkpoints["0h"] = record_checkpoint("0h")
                t_build_start = time.perf_counter()
                for sec in range(1, 43_201):
                    _step_dense_second(sess, sec, delayed_queue)
                    if sec in (3_600, 14_400, 28_800, 43_200):
                        hr_label = f"{sec // 3_600}h"
                        checkpoints[hr_label] = record_checkpoint(hr_label)
                build_12h_s = time.perf_counter() - t_build_start

                # Measure 30 Hz paint + 1 Hz dense arrivals at 12-hour depth.
                cadence_30hz = _measure_30hz_cadence(sess, start_sec=43_201, seconds=20)
                cadence_stats, cadence_latest, cadence_typed = sess.paint_summary()

                # Measure post-stop 5,000-row CSV import latency and post-import summary read.
                t_csv0 = time.perf_counter()
                csv_matched, csv_skipped = sess.load(csv_path)
                csv_load_ms = (time.perf_counter() - t_csv0) * 1000.0
                t_after_csv0 = time.perf_counter()
                post_csv_summary = sess.paint_summary()
                post_csv_first_read_ms = (time.perf_counter() - t_after_csv0) * 1000.0

                # Measure per-operation pair() write-path latencies at 12-hour depth.
                write_ops = _measure_pair_write_latencies(sess, start_sec=43_300)

                # Measure reset reclamation.
                gc.collect()
                pre_reset_mem, _ = tracemalloc.get_traced_memory()
                pre_reset_bytes = max(1, pre_reset_mem - base_mem)
                sess.reset()
                gc.collect()
                post_reset_mem, _ = tracemalloc.get_traced_memory()
                post_reset_bytes = max(0, post_reset_mem - base_mem)
                reclaimed_pct = round(100.0 * (1.0 - post_reset_bytes / pre_reset_bytes), 2)
            finally:
                tracemalloc.stop()

            catastrophic = _measure_catastrophic_cancellation(cls)

            if name == "baseline_full":
                baseline_checkpoints = checkpoints
                baseline_12h_heap_bytes = checkpoints["12h"]["heap_bytes"]
                baseline_post_csv_summary = (
                    post_csv_summary[0],
                    post_csv_summary[1].end if post_csv_summary[1] else None,
                    post_csv_summary[2],
                )

            # Compare equality vs baseline at 12 h and post-CSV.
            b12 = baseline_checkpoints["12h"]
            c12 = checkpoints["12h"]
            exact_12h = (
                c12["stats"] == b12["stats"]
                and c12["latest_end"] == b12["latest_end"]
                and c12["typed"] == b12["typed"]
            )
            mae_err_12h = abs((c12["stats"][1] or 0.0) - (b12["stats"][1] or 0.0))
            bias_err_12h = abs((c12["stats"][2] or 0.0) - (b12["stats"][2] or 0.0))

            post_csv_tuple = (
                post_csv_summary[0],
                post_csv_summary[1].end if post_csv_summary[1] else None,
                post_csv_summary[2],
            )
            exact_post_csv = post_csv_tuple == baseline_post_csv_summary

            heap_delta_bytes = c12["heap_bytes"] - baseline_12h_heap_bytes
            heap_delta_pct = round(100.0 * heap_delta_bytes / max(1, baseline_12h_heap_bytes), 4)

            results["candidates"][name] = {
                "build_12h_s": round(build_12h_s, 4),
                "checkpoints": checkpoints,
                "cadence_30hz_1hz_arrivals": cadence_30hz,
                "post_cadence_stats": list(cadence_stats),
                "post_cadence_typed": cadence_typed,
                "post_cadence_latest_end": cadence_latest.end if cadence_latest else None,
                "post_stop_csv_5000": {
                    "matched": csv_matched,
                    "skipped": csv_skipped,
                    "load_ms": round(csv_load_ms, 3),
                    "first_summary_read_ms": round(post_csv_first_read_ms, 6),
                    "exact_equal_to_baseline": exact_post_csv,
                },
                "write_path_12h": write_ops,
                "catastrophic_cancellation": catastrophic,
                "equality_12h": {
                    "exact_equal": exact_12h,
                    "mae_abs_err": mae_err_12h,
                    "bias_abs_err": bias_err_12h,
                },
                "memory_12h_vs_baseline": {
                    "delta_bytes": heap_delta_bytes,
                    "delta_kib": round(heap_delta_bytes / 1024.0, 2),
                    "delta_pct": heap_delta_pct,
                },
                "reset_reclaimed_pct": reclaimed_pct,
            }

    # Evaluate pre-declared keep-vs-discard decision gate against baseline.
    base_30hz = results["candidates"]["baseline_full"]["cadence_30hz_1hz_arrivals"]
    gates = {}
    for name, data in results["candidates"].items():
        if name == "baseline_full":
            continue
        c_30hz = data["cadence_30hz_1hz_arrivals"]
        p50_speedup = round(base_30hz["p50_ms"] / max(c_30hz["p50_ms"], 1e-9), 1)
        p99_speedup = round(base_30hz["p99_ms"] / max(c_30hz["p99_ms"], 1e-9), 1)
        exact_ok = (
            data["equality_12h"]["exact_equal"]
            and data["post_stop_csv_5000"]["exact_equal_to_baseline"]
            and data["catastrophic_cancellation"]["exact_equal"]
        )
        speed_ok = p50_speedup >= 10.0 and p99_speedup >= 10.0
        mem_ok = data["memory_12h_vs_baseline"]["delta_pct"] <= 5.0
        write_ok = data["write_path_12h"]["watch_insert"]["p50_us"] < 20.0
        gates[name] = {
            "p50_speedup_30hz": p50_speedup,
            "p99_speedup_30hz": p99_speedup,
            "exact_equality_all_scenarios": exact_ok,
            "meets_10x_p50_and_p99_speedup": speed_ok,
            "meets_5pct_memory_overhead_cap": mem_ok,
            "meets_20us_write_path_cap": write_ok,
            "verdict": "KEEP_PROTOTYPE" if (exact_ok and speed_ok and mem_ok and write_ok) else "DISCARD",
        }

    results["decision_gate"] = gates
    results["process_max_rss_mib"] = round(
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 2
    )
    return results


def _print_summary(results: dict) -> None:
    print(f"Python {results['environment']['python']} on {results['environment']['platform']}")
    print(f"Peak process RSS: {results['process_max_rss_mib']} MiB\n")
    print("12-hour dense load (43,200 windows, ~34k pairs) — 30 Hz paint + 1 Hz arrivals:")
    hdr = f"{'Candidate':20s} {'p50(ms)':>9s} {'p99(ms)':>9s} {'max(ms)':>9s} {'HeapΔ(KiB)':>11s} {'Exact?':>7s} {'CancelErr':>11s} {'Verdict':>14s}"
    print(hdr)
    print("-" * len(hdr))
    for name, data in results["candidates"].items():
        c = data["cadence_30hz_1hz_arrivals"]
        m = data["memory_12h_vs_baseline"]
        eq = data["equality_12h"]["exact_equal"] and data["catastrophic_cancellation"]["exact_equal"]
        cerr = data["catastrophic_cancellation"]["bias_abs_err"]
        verdict = results["decision_gate"].get(name, {}).get("verdict", "BASELINE")
        print(
            f"{name:20s} {c['p50_ms']:9.4f} {c['p99_ms']:9.4f} {c['max_ms']:9.4f} "
            f"{m['delta_kib']:11.2f} {str(eq):>7s} {cerr:11.2e} {verdict:>14s}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark incremental provisional comparison statistics.")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON output path.")
    args = parser.parse_args()

    results = run_benchmark()
    _print_summary(results)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"\nWrote benchmark results to {args.output}")


if __name__ == "__main__":
    main()
