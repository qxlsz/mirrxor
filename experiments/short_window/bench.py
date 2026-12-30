"""Run the locked benchmark. One process, one thread, standard library only.

    python3 -m experiments.short_window.bench calibrate   # Development seeds. Writes thresholds.json.
    python3 -m experiments.short_window.bench dev         # Development seeds. Prints only.
    python3 -m experiments.short_window.bench final       # Final seeds. Writes results.json.
    python3 -m experiments.short_window.bench stress      # Harder sessions, after the final run. Writes stress.json.
"""
from collections import Counter
from itertools import accumulate
import json
import math
from pathlib import Path
from random import Random
import resource
from statistics import mean, median
import sys
import threading
import time

from .estimator import BLOCK, EXTRA, RATE, Bins, Stream, band_peak, block_weights, fold, overlap, powers, refine
from .policies import ARMS, FRESH, FULL, LADDER, WARMUP, WITHHELD, timeline
from .synth import SCENARIOS, make

HERE = Path(__file__).resolve().parent
DEV, FINAL, STRESS = 0, 5000, 6000
CALIBRATION = range(100, 140)
NOISE = ("n_noise", "n_photo", "n_coloured", "n_hunting")
PERIODIC = ("n_sway", "n_flicker")
PULSE = tuple(k for k, v in SCENARIOS.items() if v[2] and k not in ("sway_pulse", "switch", "swap"))
WEB = ("S20w", "A10Mw", "A10S")
# Row name: (arm, the arm it is compared with). A10S is also compared with today's Mac app.
ROWS = {name: (name, "S20w" if name in WEB else "S20") for name in ARMS}
ROWS["A10S/S20"] = "A10S", "S20"
JUDGED = "A10M", "A10C", "A12M", "A10", "M20", "A8M", "A10X", "A10Mw", "A10S", "A10S/S20"
# Causes the released Mac app bridges on screen with an aged number (DISPLAY_DIPS in app.py).
DIPS = {"awb_step", "weak_consensus", "pos_disagreement", "unstable", "spatial_correlation",
        "temporal_noise", "edge", "outside_band"}


def thresholds():
    return {int(k): v for k, v in json.loads((HERE/"thresholds.json").read_text())["share"].items()}


def calibrate(seeds=CALIBRATION):
    """Section 5: the smallest signal share that keeps the strict gate quiet on decoys."""
    seen = {s: {name: [] for name in NOISE[:3]} for s in LADDER}
    for name in NOISE[:3]:
        for seed in seeds:
            stream = Stream(make(name, seed, eventful=False))
            for t in range(min(LADDER), stream.session.seconds+1):
                for seconds in LADDER:
                    if t >= seconds and not stream.stepped((t-seconds)*RATE, t*RATE):
                        w = stream.judge((t-seconds)*RATE, t*RATE)
                        seen[seconds][name].append(w.share if w.strict else 0.)
    share, table, floor = {}, {}, .35
    for seconds in LADDER:  # From long to short. A shorter window never gets a lower limit.
        for step in range(round(floor*20), 17):
            m = step/20
            each = {k: mean(x >= m for x in v) for k, v in seen[seconds].items()}
            overall = mean(x >= m for v in seen[seconds].values() for x in v)
            if overall <= .01 and max(each.values()) <= .02:
                break
        else:
            raise SystemExit(f"No share up to 0.80 is quiet enough at {seconds} s.")
        share[seconds] = floor = m
        table[seconds] = dict(windows=sum(map(len, seen[seconds].values())), accepted=round(overall, 5),
                              accepted_without_share=round(mean(x > 0 for v in seen[seconds].values() for x in v), 5),
                              **{k: round(v, 5) for k, v in each.items()})
    return dict(seeds=[seeds[0], seeds[-1]], share=share, check=table)


def confused(rate, truth):
    return abs(rate-truth) > 10 and min(abs(rate-2*truth), abs(rate-truth/2)) <= 5


def score_stale(stream, line):
    """Seconds with a wrong number whose window still holds the previous person."""
    s = stream.session
    return sum(c.state == FRESH and t >= s.switch and c.start < s.left*RATE
               and (s.rate(t) is None or abs(c.rate-s.rate(t)) > 10) for t, c in enumerate(line))


def score(stream, share):
    """Everything the tables need from one session, for every arm."""
    s = stream.session
    lines = {name: timeline(stream, arm, share) for name, arm in ARMS.items()}
    truth = [s.rate(t) if t else None for t in range(s.seconds)]
    out = {}
    for name, (arm, base) in ROWS.items():
        line, base = lines[arm], lines[base]
        shown = [t for t, c in enumerate(line) if c.state == FRESH]
        row = out[name] = dict(
            fresh=len(shown), warmup=sum(c.state == WARMUP for c in line),
            withheld=sum(c.state == WITHHELD for c in line), first=shown[0] if shown else None,
            added=sum(base[t].state != FRESH for t in shown),
            hidden=sum(c.state == FRESH and line[t].state != FRESH for t, c in enumerate(lines["S20"])),
            judged=sum(c.judged for c in line), strict=sum(c.strict for c in line),
            causes=Counter(c.cause for c in line if c.state == WITHHELD))
        if s.pulse:
            row["errors"] = [(line[t].rate-truth[t], confused(line[t].rate, truth[t]),
                              base[t].state != FRESH) for t in shown if truth[t] is not None]
            row["dark"] = [next((t for t in shown if t >= end), s.seconds)-end
                           for end in (math.ceil(e[2]) for e in s.events)]
        if s.switch is not None:
            row["old"] = score_stale(stream, line)
        if name in ("S20", "A10M", "A10C"):  # With the aged number the released app already shows.
            seen, last = 0, None
            for t, c in enumerate(line):
                if c.state == FRESH:
                    last = t
                elif c.cause not in DIPS:
                    last = None
                seen += last is not None and t-last < 20
            row["visible"] = seen
    return out


def window_rows(stream, share):
    """Every gate at every length, at the seconds where a full undisturbed 20 s window exists."""
    s, rows = stream.session, []
    for t in range(FULL, s.seconds):
        b = t*RATE
        if stream.face(t) and stream.history(t) <= b-FULL*RATE and not stream.stepped(b-FULL*RATE, b):
            truth = s.rate(t)
            for seconds in LADDER:
                w = stream.judge(b-seconds*RATE, b)
                rows.append((t, seconds, w.rate, truth, w.reason is None, w.naive is None, w.passes(share)))
    return rows


def peak(bins, folded):
    """Peak rate in the band without any gate."""
    p = powers(folded, (None, bins.cos[EXTRA:], bins.sin[EXTRA:]))
    k = max(range(bins.first, bins.last+1), key=p.__getitem__)
    return bins.bpm(k+refine(p[k-1], p[k], p[k+1]))


def parts_rows(stream):
    """Side table: plain Hann peak, Welch with three parts, and the median of the three part peaks."""
    s, rows = stream.session, []
    for t in range(FULL, s.seconds, 4):
        b = t*RATE
        if stream.history(t) > b-FULL*RATE or stream.stepped(b-FULL*RATE, b):
            continue
        truth = s.rate(t)
        for seconds in LADDER:
            bins, n = Bins(seconds), seconds*RATE
            wave = stream.waves(b-n, b)[0]
            half = n//2
            folded = [fold(wave[i:i+half], n, i) for i in (0, half//2, half)]
            grid = bins.coarse(half)
            total = [sum(v) for v in zip(*(powers(f, grid) for f in folded))]
            i = max(range(len(total)), key=total.__getitem__)
            shift = refine(total[i-1], total[i], total[i+1]) if 0 < i < len(total)-1 else 0.
            rows.append((seconds, stream.judge(b-n, b).rate-truth, bins.bpm(grid[0][i]+grid[0].step*shift)-truth,
                         median(band_peak(bins, f, half)[0] for f in folded)-truth))
    return rows


def bridge_rows(stream):
    """Side table: four ways to treat a hole of at least 1 s in a 20 s window."""
    s, rows, n, bins = stream.session, [], FULL*RATE, Bins(FULL)
    for t in range(FULL, s.seconds, 2):
        b = t*RATE
        a = b-n
        if stream.history(t) > a:
            continue
        inside = [e for e in s.events if e[0] != "lost" and e[2]*RATE > a and e[1]*RATE < b]
        if len(inside) != 1 or inside[0][1]*RATE < a+30 or inside[0][2]*RATE > b-30:
            continue
        keep = stream.usable(a, b)
        cover = stream.cover(keep)
        holes = [i for i, c in enumerate(cover) if not c]
        if len(holes) < 10 or holes[-1]-holes[0] >= len(holes):
            continue
        truth = s.rate(t)
        colors = [v[a:b] for v in stream.colors[0]]
        weights = [v[a:b-BLOCK+1] for v in stream.weights[0]]
        masked = overlap(colors, weights, keep)
        lo, hi = max(1, holes[0]-1), min(n-2, holes[-1]+1)
        bridged = []
        for x in colors:
            left, right = x[lo-1], x[hi+1]
            bridged.append(x[:lo]+[left+(right-left)*(i-lo+1)/(hi-lo+2) for i in range(lo, hi+1)]+x[hi+1:])
        *w, _, _ = block_weights(*bridged)
        kept = [v for v, c in zip(masked, cover) if c]
        rows.append(tuple(peak(bins, f)-truth for f in (
            fold(stream.waves(a, b)[0], n), fold(overlap(bridged, w, [1]*(n-BLOCK+1)), n),
            fold(kept, n, (n-len(kept))//2), fold(masked, n))))
    return rows


# Summaries. Sessions are the independent unit.

def boot(groups, value, rng, times=2000):
    """95% interval of value(sums) over resampled sessions, empty without any. Groups are tuples of sums."""
    n, out = len(groups), []
    for _ in range(times):
        total = [sum(v) for v in zip(*rng.choices(groups, k=n))]
        x = value(total)
        if x is not None:
            out.append(x)
    out.sort()
    return out and [round(out[int(.025*len(out))], 4), round(out[min(len(out)-1, int(.975*len(out)))], 4)]


def limits(k, n):
    """Exact 95% binomial limits for k of n."""
    def tail(p, lo, hi):
        return sum(math.comb(n, i)*p**i*(1-p)**(n-i) for i in range(lo, hi+1))

    def solve(f):
        lo, hi = 0., 1.
        for _ in range(60):
            mid = (lo+hi)/2
            lo, hi = (mid, hi) if f(mid) else (lo, mid)
        return lo
    return [round(0. if k == 0 else solve(lambda p: tail(p, k, n) < .025), 4),
            round(1. if k == n else solve(lambda p: tail(p, 0, k) > .025), 4)]


def ratio(total):
    return total[0]/total[1] if total[1] else None


def accuracy(errors):
    n = len(errors)
    return dict(readings=n, mae=round(sum(abs(e[0]) for e in errors)/n, 3) if n else None,
                over10=round(sum(abs(e[0]) > 10 for e in errors)/n, 4) if n else None,
                harmonic=round(sum(e[1] for e in errors)/n, 4) if n else None)


def summarize(data, share):
    """All tables from the scored sessions."""
    rng, out = Random(20261229), dict(share=share)
    scenarios = out["scenarios"] = {}
    for name, sessions in data["scores"].items():
        seconds = SCENARIOS[name][1]
        table = scenarios[name] = dict(sessions=len(sessions), seconds=seconds, arms={})
        for arm in ROWS:
            rows = [x[arm] for x in sessions]
            firsts = [r["first"] if r["first"] is not None else seconds for r in rows]
            entry = table["arms"][arm] = dict(
                fresh=round(mean(r["fresh"] for r in rows)/seconds, 4),
                warmup=round(mean(r["warmup"] for r in rows)/seconds, 4),
                withheld=round(mean(r["withheld"] for r in rows)/seconds, 4),
                first=median(firsts), added=sum(r["added"] for r in rows), hidden=sum(r["hidden"] for r in rows),
                judged=sum(r["judged"] for r in rows), strict=sum(r["strict"] for r in rows),
                sessions_shown=sum(r["fresh"] > 0 for r in rows))
            if "visible" in rows[0]:
                entry["visible"] = round(mean(r["visible"] for r in rows)/seconds, 4)
            if "errors" in rows[0]:
                errors = [e for r in rows for e in r["errors"]]
                entry.update(all=accuracy(errors), new=accuracy([e for e in errors if e[2]]))
            if "old" in rows[0]:
                entry["stale"] = [sum(r["old"] > 0 for r in rows), sum(r["old"] for r in rows)]  # Sessions, seconds.
                entry["stale_limits"] = limits(entry["stale"][0], len(rows))
        if name == "owner_like":
            table["causes"] = {arm: dict(sum((x[arm]["causes"] for x in sessions), Counter()).most_common())
                               for arm in ("S20", "A10M", "A10C")}
            table["dark_after"] = {arm: {kind: median(x[arm]["dark"][i] for x in sessions)
                                         for i, kind in enumerate(("lost face", "step", "glance"))}
                                   for arm in ARMS}
            for arm, (_, base) in ROWS.items():
                gain = [(x[arm]["fresh"]-x[base]["fresh"], seconds) for x in sessions]
                table["arms"][arm]["gain"] = round(ratio([sum(v) for v in zip(*gain)]), 4)
                table["arms"][arm]["gain_interval"] = boot(gain, ratio, rng)

    pooled = out["pooled"] = {}
    for arm, (_, base) in ROWS.items():
        sessions = [x[arm] for name in PULSE for x in data["scores"][name]]
        errors = [e for r in sessions for e in r["errors"]]
        new = [[e for e in r["errors"] if e[2]] for r in sessions]
        noise = [x[arm] for name in NOISE for x in data["scores"][name]]
        time_ = sum(SCENARIOS[name][1]*len(data["scores"][name]) for name in NOISE)
        entry = pooled[arm] = dict(
            all=accuracy(errors), new=accuracy([e for r in new for e in r]),
            noise_judged=sum(r["judged"] for r in noise), noise_passed=sum(r["strict"] for r in noise),
            noise_added=round(sum(r["added"] for r in noise)/time_, 5),
            noise_false=round(sum(r["fresh"] for r in noise)/time_, 5),
            noise_sessions=sum(r["added"] > 0 for r in noise), noise_total=len(noise))
        entry["noise_sessions_limits"] = limits(entry["noise_sessions"], len(noise))
        entry["noise_pass_rate"] = round(entry["noise_passed"]/entry["noise_judged"], 5) if entry["noise_judged"] else 0.
        if entry["new"]["readings"]:
            entry["new_mae_interval"] = boot([(sum(abs(e[0]) for e in r), len(r)) for r in new], ratio, rng)
            entry["new_over10_interval"] = boot([(sum(abs(e[0]) > 10 for e in r), len(r)) for r in new], ratio, rng)
        entry["over10_interval"] = boot([(sum(abs(e[0]) > 10 for e in r["errors"]), len(r["errors"]))
                                         for r in sessions], ratio, rng)
        entry["newly_fooled"] = {name: sum(x[arm]["fresh"] > 0 and x[base]["fresh"] == 0 for x in data["scores"][name])
                                 for name in PERIODIC}
        lead = [x[base]["first"]-x[arm]["first"] for name in PERIODIC for x in data["scores"][name]
                if x[base]["fresh"] and x[arm]["fresh"]]
        entry["fooled_both"], entry["fooled_earlier"] = len(lead), median(lead) if lead else None

    windows = out["windows"] = {}
    for seconds in LADDER:
        for gate, column in (("scaled", 4), ("naive", 5), ("strict", 6)):
            good = [r for name in PULSE for r in data["windows"][name] if r[1] == seconds]
            kept = [(r[2]-r[3], confused(r[2], r[3])) for r in good if r[column]]
            entry = windows[f"{seconds} {gate}"] = dict(windows=len(good), shown=round(len(kept)/len(good), 4), **accuracy(kept))
            for name in NOISE[:3]+PERIODIC:
                rows = [r for r in data["windows"][name] if r[1] == seconds]
                entry[name] = [sum(r[column] for r in rows), len(rows)]
    out["peaks"] = {seconds: {way: dict(windows=len(v), mae=round(mean(map(abs, v)), 3), within5=round(mean(abs(e) <= 5 for e in v), 4))
                              for way, v in zip(("hann", "welch", "median3"),
                                                list(zip(*(r for r in data["parts"] if r[0] == seconds)))[1:])}
                    for seconds in LADDER}
    out["bridging"] = {way: dict(windows=len(v), mae=round(mean(map(abs, v)), 3), within5=round(mean(abs(e) <= 5 for e in v), 4))
                       for way, v in zip(("leave", "interpolate", "splice", "mask"), zip(*data["bridge"]))}
    out["gates"] = {arm: gates(out, arm) for arm in JUDGED}
    return out


def gates(out, arm):
    """Section 9, plus G11 for swaps without a lost face. Each entry is (passed, what was measured)."""
    base = ROWS[arm][1]
    s, p, b = out["scenarios"], out["pooled"][arm], out["pooled"][base]
    owner, new = s["owner_like"]["arms"][arm], p["new"]
    worst = max(((s[n]["arms"][arm]["all"]["mae"] or 0)-(s[n]["arms"][base]["all"]["mae"] or 0), n)
                for n in PULSE if s[n]["arms"][arm]["all"]["mae"] is not None and s[n]["arms"][base]["all"]["mae"] is not None
                ) if any(s[n]["arms"][base]["all"]["readings"] for n in PULSE) else (0., "none")
    each = {n: s[n]["arms"][arm]["added"]/(s[n]["sessions"]*s[n]["seconds"]) for n in NOISE}
    sway, sway0 = (s["sway_pulse"]["arms"][k]["all"]["over10"] or 0. for k in (arm, base))
    still, still0 = (s["still"]["arms"][k] for k in (arm, base))
    swap, swap0 = (s["swap"]["arms"][k]["stale"] for k in (arm, base))
    error, error0 = still["all"]["mae"], still0["all"]["mae"]
    over, over0 = p["all"]["over10"] or 0., b["all"]["over10"] or 0.  # The web baseline can be silent.
    twice, twice0 = p["all"]["harmonic"] or 0., b["all"]["harmonic"] or 0.
    result = dict(
        G1=(owner["fresh"] >= .45 and owner["gain"] >= .30 and owner["gain_interval"][0] >= .20,
            dict(fresh=owner["fresh"], gain=owner["gain"], interval=owner["gain_interval"])),
        G2=(owner["first"] <= 12, dict(first=owner["first"])),
        G3=(new["readings"] > 0 and new["mae"] <= 3 and new["over10"] <= .03, new),
        G4=(over <= over0+.01 and worst[0] <= 1.5,
            dict(over10=over, baseline=over0, worst=[round(worst[0], 3), worst[1]])),
        G5=((new["harmonic"] or 0.) <= .01 and twice <= twice0+.005,
            dict(new=new["harmonic"], all=twice, baseline=twice0)),
        G6=(p["noise_pass_rate"] <= .02 and p["noise_added"] <= .01 and max(each.values()) <= .025,
            dict(pass_rate=p["noise_pass_rate"], added=p["noise_added"], each={k: round(v, 5) for k, v in each.items()})),
        G7=(sum(p["newly_fooled"].values()) == 0 and sway <= sway0+.05,
            dict(newly_fooled=p["newly_fooled"], sway_over10=sway, baseline=sway0)),
        G8=(s["switch"]["arms"][arm]["stale"][0] == 0, dict(stale=s["switch"]["arms"][arm]["stale"])),
        G9=(still["fresh"] >= still0["fresh"] and (error0 is None or error <= error0+.3),
            dict(fresh=[still["fresh"], still0["fresh"]], mae=[error, error0])),
        G11=(all(x <= y for x, y in zip(swap, swap0)), dict(stale=swap, baseline=swap0)))
    return {k: dict(passed=bool(ok), **{"measured": v}) for k, (ok, v) in result.items()}


def run(first, share, counts=None, names=SCENARIOS):
    data = dict(scores={}, windows={}, parts=[], bridge=[])
    for name in names:
        count = SCENARIOS[name][0] if counts is None else counts
        data["scores"][name], data["windows"][name] = [], []
        for seed in range(first, first+count):
            stream = Stream(make(name, seed))
            data["scores"][name].append(score(stream, share))
            data["windows"][name] += window_rows(stream, share)
            if name in ("still", "low_snr", "vfr", "ramp", "breathing", "harmonic"):
                data["parts"] += parts_rows(stream)
            if name in ("owner_like", "expressions"):
                data["bridge"] += bridge_rows(stream)
    return data


def stress(share, first=STRESS, count=8):
    """How far the result stretches. Added after the final run, so it cannot change the verdict."""
    out = {}
    for kind in ("as planned", "dim", "restless", "busy", "alike"):
        found = {}
        for name in ("owner_like", "n_coloured", "swap"):
            if (kind, name) in (("busy", "swap"), ("alike", "owner_like"), ("alike", "n_coloured")):
                continue
            found[name] = [score(Stream(make(name, seed, stress=kind)), share) for seed in range(first, first+count)]
        out[kind] = {}
        for arm in ("S20", "A10", "A10M", "A10C", "A10S/S20"):
            row = out[kind][arm] = {}
            if "owner_like" in found:
                rows = [x[arm] for x in found["owner_like"]]
                new = accuracy([e for r in rows for e in r["errors"] if e[2]])
                row.update(fresh=round(sum(r["fresh"] for r in rows)/(83*count), 4), all=accuracy([e for r in rows for e in r["errors"]]), new=new)
                rows = [x[arm] for x in found["n_coloured"]]
                row.update(noise_added=round(sum(r["added"] for r in rows)/(83*count), 5),
                           noise_judged=sum(r["judged"] for r in rows), noise_passed=sum(r["strict"] for r in rows))
            if "swap" in found:
                rows = [x[arm] for x in found["swap"]]
                row["stale"] = [sum(r["old"] > 0 for r in rows), sum(r["old"] for r in rows), count]
    return dict(seeds_from=first, sessions=count, kinds=out)


def show(out):
    """Print the main tables as Markdown."""
    pct = lambda x: "–" if x is None else f"{100*x:.1f}%"
    num = lambda x: "–" if x is None else f"{x:.2f}"
    s = out["scenarios"]
    print("\n| owner_like | Fresh | Warm-up | Withheld | Gain, 95% interval | First number |\n|---|---:|---:|---:|---:|---:|")
    for arm, a in s["owner_like"]["arms"].items():
        print(f"| {arm} | {pct(a['fresh'])} | {pct(a['warmup'])} | {pct(a['withheld'])} | "
              f"{100*a['gain']:+.1f} ({100*a['gain_interval'][0]:.1f} to {100*a['gain_interval'][1]:.1f}) | {a['first']:g} s |")
    print("\ncauses", s["owner_like"]["causes"], "\ndark after", s["owner_like"]["dark_after"])
    print("\n| Fresh share | "+" | ".join(ARMS)+" |\n|---|"+"---:|"*len(ARMS))
    for name, v in s.items():
        print(f"| {name} | "+" | ".join(pct(v["arms"][a]["fresh"]) for a in ARMS)+" |")
    print("\n| Mean error, BPM | "+" | ".join(ARMS)+" |\n|---|"+"---:|"*len(ARMS))
    for name, v in s.items():
        if "all" in v["arms"]["S20"]:
            print(f"| {name} | "+" | ".join(num(v["arms"][a]["all"]["mae"]) for a in ARMS)+" |")
    print("\n| Pulse scenarios | Readings | MAE | Over 10 | Harmonic | New | New MAE | New over 10 | Noise: added time | Strict passes | False time |\n|---|"+"---:|"*10)
    for arm, p in out["pooled"].items():
        print(f"| {arm} | {p['all']['readings']} | {num(p['all']['mae'])} | {pct(p['all']['over10'])} | {pct(p['all']['harmonic'])} | "
              f"{p['new']['readings']} | {num(p['new']['mae'])} | {pct(p['new']['over10'])} | {pct(p['noise_added'])} | "
              f"{p['noise_passed']}/{p['noise_judged']} | {pct(p['noise_false'])} |")
    print("\n| Window, gate | Pulse shown | MAE | Over 10 | Harmonic | noise | photo | coloured | sway | flicker |\n|---|"+"---:|"*9)
    for k, w in out["windows"].items():
        print(f"| {k} | {pct(w['shown'])} | {num(w['mae'])} | {pct(w['over10'])} | {pct(w['harmonic'])} | "
              + " | ".join(pct(w[n][0]/w[n][1]) if w[n][1] else "–" for n in NOISE[:3]+PERIODIC)+" |")
    print("\npeaks", json.dumps(out["peaks"]), "\nbridging", json.dumps(out["bridging"]))
    for name in ("switch", "swap"):
        print(f"stale after a {name} [sessions, seconds]:", {a: s[name]["arms"][a]["stale"] for a in ARMS})
    for arm, g in out["gates"].items():
        print(arm, " ".join(f"{k}{'+' if v['passed'] else '-FAIL'}" for k, v in g.items()))
    for arm in ("A10M", "A10C", "A10S"):
        print(arm)
        for k, v in out["gates"][arm].items():
            print(" ", k, "pass" if v["passed"] else "FAIL", v["measured"])


def main(command, *rest):
    began, cpu = time.perf_counter(), time.process_time()
    if command == "stress":
        found = stress(thresholds())
        (HERE/"stress.json").write_text(json.dumps(found, indent=1)+"\n")
        for kind, arms in found["kinds"].items():
            for arm, row in arms.items():
                print(f"{kind:11s}{arm:9s}", json.dumps(row))
    elif command == "calibrate":
        found = calibrate()
        (HERE/"thresholds.json").write_text(json.dumps(found, indent=1)+"\n")
        print(json.dumps(found, indent=1))
    else:
        first = {"dev": DEV, "final": FINAL}[command]
        out = summarize(run(first, thresholds(), int(rest[0]) if rest else None), thresholds())
        out["seeds_from"] = first
        show(out)
    peak_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform == "darwin" else 1024)
    used = dict(seconds=round(time.perf_counter()-began, 1), cpu_seconds=round(time.process_time()-cpu, 1),
                peak_mb=round(peak_bytes/1e6, 1), threads=threading.active_count(), python=sys.version.split()[0])
    print("\n", used)
    if command == "dev" and len(rest) > 1:
        Path(rest[1]).write_text(json.dumps(out))
    if command == "final":
        out["run"] = used
        (HERE/"results.json").write_text(json.dumps(out, indent=1)+"\n")


if __name__ == "__main__":
    main(*(sys.argv[1:] or ["dev"]))
