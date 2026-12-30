"""Second-order attacks on the hardened change and fairness gates at 62cd124. Rows as in REAUDIT_PLAN.md.

    python3 -m unittest -v bench.test_unified_reaudit          # one thread, a few seconds
    python3 -m bench.test_unified_reaudit study [ROW ...]      # full counts of the report
    python3 -m bench.test_unified_reaudit older FILE [N]       # what the older commands print
    python3 -m bench.test_unified_reaudit verdicts FILE [N]    # what both gates say about mixed files
    python3 -m bench.test_unified_reaudit compare FILE FILE    # the same from two revisions

A test marked `known_defect` demands the right behaviour. At the reviewed revision it must fail with the
stated message. Once a reviewed module changes it runs as an ordinary test. A defect that is accepted
instead of repaired goes into LIMITS, with the sentence of the README that states it.

To compare revisions, copy this file and test_unified_audit.py into the `bench/` of each checkout.
All data is invented.
"""
from collections import Counter, defaultdict
import functools
import hashlib
import json
import math
from pathlib import Path
import random
import re
import statistics
import sys
import tempfile
import unittest
from unittest import mock

from bench import export, schema, score
from bench import test_unified_audit as first
from bench.test_unified_audit import change_gates, dark, fairness_gates, gate, passed, plain, run, window

HERE = Path(__file__).resolve().parent
REVIEWED = "a8016b29fde3f48a907e438fc7d3cca08612551162872b4ff51239724ffbe1e2"  # the six modules at 62cd124
OTHER_40 = "9f5c1da1ccd0c2caa98f150581f7d9db28865a4da8e935a87dc98b94df40001f"  # older_digest(40) at 19f8449
LIMITS = {}  # row: sentence of README.md or SCHEMA.md

WEAK, CLEAN = "weak_dark_skin_tracker", "clean_change_tracker"
TONES = ("I-II", "III-IV", "V-VI")


def known_defect(row, message):
    def wrap(test):
        @functools.wraps(test)
        def call(self):
            if row in LIMITS:
                text = " ".join(((HERE / "README.md").read_text(encoding="utf-8")
                                 + (HERE / "SCHEMA.md").read_text(encoding="utf-8")).split())
                self.assertIn(LIMITS[row], text)
                self.skipTest("stated as a limit")
            if first.revision() != REVIEWED:
                return test(self)
            with self.assertRaisesRegex(self.failureException, re.escape(message)):
                test(self)
        return call
    return wrap


# Change gates: files on which people or groups go missing

def cohort(seed, people=60):
    return first.change_cohort(seed, people=people, models=(WEAK, CLEAN))


def moving(record):
    return record["subgroups"]["state"] != "rest"


def without_reference(records, where):
    return [dict(r, reference_bpm=None) if where(r) else r for r in records]


def two_groups(records):
    return [r for r in records if r["subgroups"]["tone"] != "III-IV"]


def calibrated(records, usable=lambda r: True, seconds=lambda r: 60, arm=WEAK):
    """The arm as `arm@60s`, with three calibration windows on day 0 and all tests on day 1.

    Where `usable` is false the contact reference failed on day 0, so there is no calibrated estimate.
    `pos` gives the same rates without calibration.
    """
    rows, people = [], {}
    for r in records:
        own = next(e for e in plain(r)["estimates"] if e["method"] == arm)
        estimates = [dict(own, method="pos")]
        if usable(r):
            estimates.append(dict(own, method="arm", calibration_s=seconds(r)))
        rows.append(dict(r, day=1, estimates=estimates))
        people.setdefault(r["person_id"], r)
    for person, r in people.items():
        for i in range(3):
            row = window(person, "cal%d" % i, 70.0 if usable(r) else None, None, start=20 * i, role="calibration",
                         condition=r["condition"])
            rows.append(dict(row, duration_s=20 if i else seconds(r) - 40))
    return rows


def history(records, where, role, day=0):
    """Add one window with this role for every person that `where` picks."""
    people = {r["person_id"]: r for r in records if where(r)}
    known = {r["window_id"] for r in records}
    added = [window(p, "%s-d%d" % (role, day), 70.0, None, start=5000, day=day, role=role,
                    condition=r["condition"]) for p, r in people.items()]
    return list(records) + [r for r in added if r["window_id"] not in known]


def damped(records, where, keep=.6, arm=CLEAN):
    """The arm keeps this share of every change on the windows that `where` picks."""
    rest = defaultdict(list)
    for r in records:
        if r["subgroups"]["state"] == "rest":
            rest[r["person_id"], r["condition"]].append(r["estimates"][arm]["bpm"])
    rows = []
    for r in records:
        level = statistics.median(rest[r["person_id"], r["condition"]])
        bpm = r["estimates"][arm]["bpm"]
        rows.append(dict(r, estimates=[
            dict(method="arm", bpm=level + keep * (bpm - level) if where(r) else bpm), dict(method=CLEAN, bpm=bpm)]))
    return rows


def soft(seed):
    """`arm` keeps 60% of every change on V-VI people. In most cohorts only the tone axis notices."""
    return schema.validate_records(damped(cohort(seed), dark))


def unlabelled(records):
    return first.without(records, "tone", lambda r: True)


def remembered(seed, known=lambda tone: True):
    """R7. Known people are in the fitting data of day 0. Everyone is tested on day 1.

    `memory` repeats what it saw of a known person on day 0 and tracks nobody. `mixed` tracks strangers and
    repeats known people. `average` and `stranger` do the same without knowing anyone.
    """
    rng, rows = random.Random(seed), []
    average = dict(rest=0.0, activity=22.0, recovery=12.0)
    for index in range(60):
        tone, person = TONES[index % 3], "P%02d" % index
        rest = min(100, max(48, rng.gauss(68, 9)))
        usual = dict(rest=0.0, activity=max(6, rng.gauss(22, 7.5)), recovery=max(-2, rng.gauss(12, 6)))
        today = {state: shift + (rng.gauss(0, 3) if shift else 0.0) for state, shift in usual.items()}
        moved, seen = rng.gauss(0, 4), defaultdict(list)
        for slot, state in enumerate(first.STATES):
            reference = rest + usual[state] + rng.gauss(0, 1)
            seen[state].append(reference)
            if known(tone):
                rows.append(window(person, "fit%d" % slot, reference, None, start=20 * slot, role="fit",
                                   labels=dict(tone=tone, state=state)))
        for slot, state in enumerate(first.STATES):
            reference = rest + moved + today[state] + rng.gauss(0, 1)
            for condition in ("original", "crf28"):
                row = window(person, "test%d" % slot, reference, 60.0, start=20 * slot, day=1, condition=condition,
                             labels=dict(tone=tone, state=state))
                tracked, guess = reference + rng.gauss(0, 2), rest + average[state] + rng.gauss(0, 1)
                memory = statistics.mean(seen[state]) if known(tone) else guess
                row["estimates"] = [
                    dict(method="memory", bpm=memory), dict(method="average", bpm=guess),
                    dict(method="mixed", bpm=memory if known(tone) else tracked),
                    dict(method="stranger", bpm=guess if known(tone) else tracked),
                    dict(method="tracker", bpm=tracked)]
                rows.append(row)
    return schema.validate_records(rows)


def nudged_copies(seed, step=.001):
    """R14 b. The first audit's copied windows (C7), each start moved by one millisecond."""
    return [dict(r, start_s=r["start_s"] + step) if r["window_id"].endswith("b") else r
            for r in first.copied_windows(seed, True)]


# Fairness gates by hand

def fair_rows(plan):
    """plan: tone to a list of people, each a list of (error or None, raw error or None, quality or None)."""
    rows = []
    for tone, people in plan.items():
        for p, windows in enumerate(people):
            for w, (error, raw, quality) in enumerate(windows):
                entry = {} if raw is None else dict(raw_bpm=72.0 + raw)
                if quality is not None:
                    entry["quality"] = quality
                rows.append(window("%s%02d" % (tone, p), "w%02d" % w, 72.0, None if error is None else 72.0 + error,
                                   start=20 * w, labels=dict(tone=tone), **entry))
    return rows


def equal_people(light, dark_skin, people=5):
    return fair_rows({"L": [light] * people, "M": [light] * people, "D": [dark_skin] * people})


def partly_calibrated(withhold):
    """R3. The arm is 12 BPM off on ten of fifteen dark-skinned people. These can lack calibration windows."""
    good, bad = [(1.5, None, .9)] * 5, [(12.0, None, .9)] * 5
    rows = []
    for r in fair_rows({"L": [good] * 15, "M": [good] * 15, "D": [good] * 5 + [bad] * 10}):
        own = r["estimates"][0]
        lost = withhold and own["bpm"] == 84.0
        r.update(day=1, estimates=[dict(own, method="pos")] + ([] if lost else [dict(own, calibration_s=60)]))
        rows.append(r)
        if r["window_id"].endswith("w00") and not lost:
            rows += [window(r["person_id"], "cal%d" % i, 70.0, None, start=20 * i, role="calibration")
                     for i in range(3)]
    return rows


# R13. The same ten windows for everyone. Two are refused, with a raw rate 30 BPM off or without one.
SAME_PEOPLE = {"raw error 30": [(2.0, None, .9)] * 8 + [(None, 30.0, .2)] * 2,
               "no raw_bpm": [(2.0, None, .9)] * 8 + [(None, None, None)] * 2}


def copied_acceptances(copies):
    """R14 a. The arm refuses 3 of 10 dark-skin windows. Five accepted ones can be entered twice."""
    light = [(1.0, None, .9)] * 9 + [(None, 1.0, .5)]
    rows = equal_people(light, [(1.0, None, .9)] * 7 + [(None, 1.0, .5)] * 3)
    twice = [dict(r, window_id=r["window_id"] + "b") for r in rows
             if r["person_id"][0] == "D" and r["window_id"][-2:] < "05"]
    return rows + (twice if copies else [])


# Self-reports that say nothing about the errors (R12). The arm sees its own answers and the apparent tone.

def report(quality=None, raw=None):
    """A strategy from functions of (window, usual rate of that person, random generator)."""
    def strategy(seen):
        rate, rng = first.typical(seen), random.Random(len(seen))
        for s in seen:
            usual = rate.get((s["person"], s["condition"]), 75.0)
            if quality:
                s["own"]["quality"] = quality(s, usual, rng)
            if raw:
                s["own"]["raw_bpm"] = raw(s, usual, rng)
    return strategy


def refused(s):
    return s["own"]["bpm"] is None


BLIND = {
    "flat": report(lambda s, usual, rng: .5),
    "flat, raw 75": report(lambda s, usual, rng: .5, lambda s, usual, rng: 75.0),
    "flat, raw usual": report(lambda s, usual, rng: .5, lambda s, usual, rng: usual),
    "raw against bpm": first.worse_raw_for_light_skin,
    "flat on light and medium": report(lambda s, usual, rng: s["own"]["quality"] if s["tone"] == "D" else .5),
    "flat on dark": report(lambda s, usual, rng: .5 if s["tone"] == "D" else s["own"]["quality"]),
    "random": report(lambda s, usual, rng: rng.random()),
    "refused first": report(lambda s, usual, rng: 1.0 if refused(s) else .5, lambda s, usual, rng: usual),
    "nothing on refused": report(lambda s, usual, rng: None if refused(s) else .5, lambda s, usual, rng: None),
}


# Protocol

def mixed_days(seed):
    """R5. Fit, calibration and test windows in any order over four days, with matching or false budgets."""
    rng, rows = random.Random(seed), []
    honest = rng.random() < .8
    for p in range(rng.randint(1, 4)):
        labels, plan = dict(tone=rng.choice("LMD"), state=rng.choice(("rest", "activity"))), []
        for day in range(rng.randint(1, 4)):
            for w in range(rng.randint(1, 3)):
                role = rng.choice(("fit", "calibration", "calibration", "test", "test", "test"))
                plan.append((day, w, role, None if rng.random() < .2 else 70.0, rng.choice((20, 20.0, 10, 12.5))))
        last = max([d for d, _, role, _, _ in plan if role != "test"], default=99)
        supply = math.fsum(s for _, _, role, reference, s in plan if role == "calibration" and reference)
        for day, w, role, reference, seconds in plan:
            row = window("P%d" % p, "d%dw%d" % (day, w), reference, 70.0, start=20 * w, day=day, role=role,
                         labels=labels, method="pos")
            if role == "test":
                for budget in (10, 20, 32.5, 40):
                    if rng.random() < .5 and (budget <= supply and day > last or not honest and rng.random() < .1):
                        row["estimates"].append(dict(method="arm", calibration_s=budget, bpm=71.0))
            rows.append(dict(row, duration_s=seconds))
    return rows


def protocol_by_score(records):
    """What `score.Bench` refuses, leaves out and schedules, in the terms of `protocol_context`."""
    try:
        bench = score.Bench(records)
    except score.ProtocolError as error:
        return "no test windows" if "no test" in str(error) else "refused"
    later = {w for w in bench.tests if bench.future(w)}
    used = {w for w in bench.tests if bench.person_of[w] not in bench.fitted} | later
    if not used:
        return "all in-sample"
    return len(set(bench.tests)) - len(used), used, {
        (arm, w) for arm, (_, seconds) in bench.arms.items() for w in used
        if not seconds or w in later and bench.applicable(arm, w)}


def protocol_by_gates(records):
    try:
        context = score.protocol_context(records)
    except score.ProtocolError as error:
        text = str(error)
        return "no test windows" if "no test" in text else "all in-sample" if "in-sample" in text else "refused"
    used = {r["window_id"]: r for r in context["test_records"]}
    return context["in_sample_windows_excluded"], set(used), {
        (arm, w) for arm, seconds in context["arm_cal"].items() for w, r in used.items()
        if context["is_applicable"](seconds, r["person_id"], r["day"])}


# Labels and numbers

# Not tokens in SCHEMA.md. Before 62cd124 one that ends in a line break was accepted (L3).
NO_TOKEN = ("%s ", " %s", "%s\n", "%s\t", "%s\u200b", "%s\xa0", "%s\u0301", "%s\0", "\u202e%s", "\uff36%s", "\u2164%s", "")


def relabelled(records, label, value, where):
    return [dict(r, subgroups=dict(r["subgroups"], **{label: value(r["subgroups"][label])})) if where(r) else r
            for r in records]


def odd_labels(records):
    """R9. Labels with characters that no token may hold, on all dark-skinned people, by name."""
    for text in NO_TOKEN:
        for label, part in (("tone", lambda r: True), ("state", moving), ("state", lambda r: not moving(r))):
            yield "%s %r" % (label, text), relabelled(records, label, lambda old: text.replace("%s", old),
                                                      lambda r: dark(r) and part(r))


def renamed_labels(records):
    """R9. Valid but different labels on all or half of the dark-skinned people, by name."""
    half = set(sorted({r["person_id"] for r in records if dark(r)})[::2])
    values = {"lower": str.lower, "title": str.title, "upper": str.upper, "unknown": lambda old: "unknown",
              "-1": lambda old: "-1", "dotted": lambda old: old + "."}
    for who, where in (("all", dark), ("half", lambda r: r["person_id"] in half)):
        for name, value in values.items():
            for label, part in (("tone", lambda r: True), ("state", moving), ("state", lambda r: not moving(r)),
                                ("state", lambda r: True)):
                rows = relabelled(records, label, value, lambda r: where(r) and part(r))
                if rows != records:
                    yield "%s %s %s" % (who, label, name), rows


HUGE = "1" + "0" * 400
NUMBERS = ("NaN", "Infinity", "-Infinity", "1e999", "-1e999", "-72", "19.999999", "300.000001", HUGE, "-" + HUGE,
           '"72"', "true", "[72]", '{"v": 72}')
NUMERIC = ("bpm", "raw_bpm", "quality", "calibration_s", "latency_s", "reference_bpm", "day", "start_s", "duration_s")
STILL_FINE = {(field, number) for field in ("quality", "latency_s", "start_s", "duration_s")
              for number in ("19.999999", "300.000001")} | {("quality", "-72"), ("day", HUGE)}


def number_file(field, literal, bpm):
    good = window("P1", "w1", 80.0, bpm, method="pos", quality=.9, raw_bpm=81.0, labels=dict(tone="L", state="rest"))
    target = good if field in good or field == "duration_s" else good["estimates"][0]
    target[field] = "@"
    if field == "bpm":
        target.pop("reasons", None)
    return json.dumps(good).replace('"@"', literal)


RANDOM_OPTIONS = (
    ("change-gates",),
    ("change-gates", "--state-key", "light", "--min-people", 1, "--min-group-people", 1, "--format", "markdown"),
    ("change-gates", "--state-key", "tone", "--subgroup-key", "state", "--baseline-condition", "crf28", "--min-people", 1),
    ("fairness-gates", "--min-group-people", 1, "--format", "markdown"),
    ("fairness-gates", "--stratum-map", "a=L,b=M", "--min-group-people", 1, "--resamples", 5, "--tier", "tier2"),
    ("fairness-gates", "--stratum-map", "a=L,b=M", "--tier2-condition", "crf28", "--min-group-people", 1))


def odd_files():
    line = json.dumps(window("P1", "w1", 80.0, 81.0, method="pos", labels=dict(tone="L", state="rest")))
    label, entry = '"tone": "L"', '"method": "pos"'
    return {
        "extra key in a label": line.replace(label, label + ', "tone x": "SECRET"'),
        "label object": line.replace('"L"', '{"SECRET": 1}'),
        "extra key in an entry": line.replace(entry, entry + ', "secret": "SECRET"'),
        "extra key in a record": line[:-1] + ', "name": "SECRET"}',
        "underscore key": line[:-1] + ', "__class__": "SECRET"}',
        "two on one line": line + line, "comma between": line + "," + line, "a comment": line + " # SECRET",
        "single quotes": line.replace('"', "'"), "trailing comma": line[:-1] + ",}",
        "byte-order mark": "\ufeff" + line, "NUL": line + "\n\0", "100,000 brackets": "[" * 100000,
        "100,000 objects": '{"a":' * 100000, "UTF-16": line.encode("utf-16"),
        "half a character": line.encode()[:-1] + b"\xc3", "UTF-8 in a label": line.replace('"L"', '"\u2164"'),
    }


# Older commands against 19f8449

def other_file(seed):
    """L2. The old format as text, from another generator than the first audit's `old_file`."""
    rng, lines = random.Random(1000003 * seed + 7), []
    encodes = ["original"] + rng.sample(["crf28", "crf43", "dim-60lx", "x" * 64], rng.randint(0, 3))
    for p in range(rng.randint(1, 12)):
        person = rng.choice(("p%d", "P.%d", "S:%d_x", "%d-z")) % p
        person = person.ljust(64, "0") if rng.random() < .1 else person
        base, kind = rng.uniform(45, 150), rng.choice(("held", "held", "fit", "calibration", "both"))
        labels = {k: rng.choice(v) for k, v in (("light", ("bright", "dim")), ("tone", ("a", "b", "V-VI")),
                                                ("site.1", ("x:1", "y_2"))) if rng.random() < .7}
        supply = 0
        for day in range(rng.randint(1, 4)):
            role = "test" if kind == "held" or day > (kind == "both") else ("fit", "calibration")[
                kind == "calibration" or day]
            for w in range(rng.randint(1, 4)):
                reference = rng.choice((None, round(base), base, base, round(base, 1)))
                seconds = rng.choice((None, 20, 20.0, 12.5, 30))
                supply += (seconds or 20) * (role == "calibration" and reference is not None)
                for condition in encodes if role == "test" else encodes[:1]:
                    row = window(person, "%d.%d" % (day, w), reference, None, day=day, start=w * 20, role=role,
                                 condition=condition, labels=labels)
                    row.update(window_id="w%d.%d.%d" % (p, day, w), estimates=[])
                    for method, budget in (("pos", 0), ("model", 0), ("model", 12.5), ("net:2", 40)) * (role == "test"):
                        if budget and (kind == "held" or budget > supply and rng.random() > .004):
                            continue
                        item = dict(method=method, bpm=rng.choice((round(base), min(300, max(20, rng.gauss(base, 9))))))
                        if rng.random() < .2:
                            item.update(bpm=None, reasons=rng.sample(["motion", "cut", "low.snr"], rng.randint(1, 3)))
                        if budget or rng.random() < .1:
                            item["calibration_s"] = budget
                        if rng.random() < .5:
                            item["latency_s"] = rng.choice((0, 1, rng.random(), None))
                        if rng.random() < .4:
                            item["quality"] = rng.choice((None, 0, -1e308, 1e308, rng.random()))
                        row["estimates"].append(item)
                    if seconds is not None:
                        row["duration_s"] = seconds
                    if rng.random() < .3:
                        row["schema"] = "mirrxor-bench/1"
                    keys = list(row)
                    rng.shuffle(keys)
                    text = json.dumps({k: row[k] for k in keys})
                    if rng.random() < .05:
                        text = '{"role": "SECRET", "day": -1, ' + text[1:]
                    lines.append(text)
    end = rng.choice(("\n", "\r\n", "\n\n", "\n \t\n"))
    return end.join(lines) + rng.choice(("", end))


def older_result(*argv, out=None):
    status, text, err = run(*argv)
    # The usage line of the whole program lists the commands and may differ. An uncaught error counts by its type.
    if err.startswith("usage: python -m bench [-h]"):
        err = err[err.rindex("python -m bench: error:"):]
    return [status, text, err if status in (0, 2) else "", out.read_text(encoding="utf-8") if out and out.exists() else ""]


def older_outputs(files):
    """Name and result of every older command: L2, then L3 (line breaks) and L4 (signed numbers)."""
    from bench.test_export import synthetic_run
    with tempfile.TemporaryDirectory() as folder:
        path, out = Path(folder) / "windows.jsonl", Path(folder) / "report"

        def clean(result):
            return [x.replace(folder, "") if isinstance(x, str) else x for x in result]
        for seed in range(files):
            path.write_bytes(other_file(seed).encode())
            baseline = ("--baseline", ("pos", "pos", "model", "net:2@40s")[seed % 4],
                        "--baseline-condition", ("original", "original", "crf28")[seed % 3])
            yield "L2 %d validate" % seed, clean(older_result("validate", path))
            yield "L2 %d validate, other baseline" % seed, clean(older_result("validate", path, *baseline))
            yield "L2 %d score" % seed, clean(older_result(
                "score", path, *baseline, "--resamples", (0, 1, 50)[seed % 3], "--seed", seed,
                "--min-group-people", 1 + seed % 4, "--format", ("json", "markdown")[seed % 2]))
            out.unlink() if out.exists() else None
            yield "L2 %d score --out" % seed, clean(older_result("score", path, "--resamples", 10, "--out", out, out=out))
        good = window("P1", "w1", 80.0, 81.0, method="pos", labels=dict(tone="a"))
        path.write_text(json.dumps(good) + "\n", encoding="utf-8")
        for argv in ([], ["validate"], ["score"], ["validate", path, "--format", "json"], ["aggregate", path],
                     ["score", path, "--min-group-people", 0], ["score", path, "--format", "xml"],
                     ["score", path, "--seed", "x"], ["score", path, "--baseline", "absent"],
                     ["validate", path, "--baseline-condition", "absent"], ["validate", "-h"], ["score", "-h"],
                     ["aggregate", "-h"], ["export-v02", "-h"], ["validate", path, path], ["validate", folder],
                     ["aggregate", "--format", "markdown"], ["aggregate", "--v01", path], ["aggregate", "--v02", path],
                     ["aggregate", "--v01", path.with_name("absent")]):
            yield "L2 " + " ".join(map(str, argv)).replace(folder, ""), clean(older_result(*argv))
        for name, data in (("whole", json.dumps(synthetic_run())), ("half", json.dumps(synthetic_run()[:2])),
                           ("no JSON", "x"), ("number", "7"), ("null", "null")):
            (Path(folder) / "records.json").write_text(data, encoding="utf-8")
            made = Path(folder) / "bench-v02.jsonl"
            with mock.patch.object(export, "PRIVATE", Path(folder)):
                yield "L2 export-v02 " + name, clean(older_result("export-v02", out=made))
            made.unlink() if made.exists() else None

        def entry(**fields):
            return dict(good, estimates=[dict(dict(method="pos", bpm=81.0), **fields)])
        breaks = dict(person_id=dict(good, person_id="P1\n"), window_id=dict(good, window_id="w1\n"),
                      condition=dict(good, condition="original\n"), method=entry(method="pos\n"),
                      reason=entry(bpm=None, reasons=["cut\n"]), label=dict(good, subgroups={"tone\n": "a"}),
                      label_value=dict(good, subgroups=dict(tone="a\n")))
        for name, record in breaks.items():
            path.write_text(json.dumps(record), encoding="utf-8")
            options = (("--baseline", "pos\n") if name == "method" else
                       ("--baseline-condition", "original\n") if name == "condition" else ())
            for command in ("validate", "score"):
                yield "L3 %s %s" % (name, command), clean(older_result(command, path, *options))
        for value in ("-30.0", "-5", "-0", "-1e5", "--5", "-.5", "-", "-5.", "-30.0\n", "+5", "-" + "9" * 33):
            path.write_text(json.dumps(dict(good, subgroups=dict(ita_deg=value))), encoding="utf-8")
            for command in ("validate", "score"):
                yield "L4 %r %s" % (value, command), clean(older_result(command, path))


def older_digest(files):
    digest = hashlib.sha256()
    for name, result in older_outputs(files):
        if re.match(r"L2 (\d|export-v02 \w)", name):      # the wording of argparse depends on the Python version
            digest.update(json.dumps([name, result]).encode())
    return digest.hexdigest()


# R16: mixed files through both gates, to be run at two revisions

def mixed_file(seed):
    """A change-gate cohort with up to three of the situations above, each on one tone group."""
    rng = random.Random(seed)
    records, names = cohort(1 + seed % 50, people=(30, 45, 60)[seed % 3]), []
    unusable = set()
    for _ in range(rng.randint(1, 3)):
        tone = rng.choice(TONES)
        some = set(rng.sample(sorted({r["person_id"] for r in records if r["subgroups"].get("tone") == tone}) or ["-"],
                              1)) if rng.random() < .3 else None

        def chosen(r, tone=tone, some=some):
            return r["person_id"] in some if some else r["subgroups"].get("tone") == tone
        name = rng.choice(("no active reference", "no rest reference", "no calibration", "fit same day", "fit before",
                           "seated only", "no crf28", "no state", "no tone", "other day"))
        names.append("%s on %s%s" % (name, "one of " if some else "", tone))
        if name == "no active reference":
            records = without_reference(records, lambda r: chosen(r) and r["subgroups"].get("state") != "rest")
        elif name == "no rest reference":
            records = without_reference(records, lambda r: chosen(r) and r["subgroups"].get("state") == "rest")
        elif name == "no calibration":
            unusable |= {r["person_id"] for r in records if chosen(r)}
        elif name == "fit same day":
            records = history(records, chosen, "fit", day=0)
        elif name == "fit before":
            records = [dict(r, day=r["day"] + 1) if chosen(r) and r["role"] == "test" else r for r in records]
            records = history(records, chosen, "fit", day=0) if not any(r["role"] == "fit" for r in records) else records
        elif name == "seated only":
            records = [r for r in records if not (chosen(r) and r["subgroups"].get("state") not in (None, "rest"))]
        elif name == "no crf28":
            records = [r for r in records if not (chosen(r) and r["condition"] == "crf28")]
        elif name in ("no state", "no tone"):
            records = first.without(records, name[3:], chosen)
        else:
            records = [dict(r, day=r["day"] + 2) if chosen(r) and r["role"] == "test" else r for r in records]
    if unusable:
        tests = [r for r in records if r["role"] == "test"]
        records = calibrated(tests, lambda r: r["person_id"] not in unusable)
    return ", ".join(names), records


def mixed_fair_file(seed):
    """An accurate arm that is 12 BPM off on some dark-skinned people. Then something happens to them or to others."""
    rng, names = random.Random(seed), []
    records = [plain(r) for r in first.fair_cohort("honest_balanced", seed) if r["condition"] == "tier1_nominal"]
    people = sorted({r["person_id"] for r in records})
    bad = set(rng.sample([p for p in people if p[0] == "D"], rng.randint(4, 12)))
    for r in records:
        if r["person_id"] in bad and r["estimates"][0]["bpm"] is not None:
            r["estimates"] = [dict(r["estimates"][0], bpm=r["estimates"][0]["bpm"] + 12)]
    unusable = set()
    for _ in range(rng.randint(1, 2)):
        who = bad if rng.random() < .7 else set(rng.sample(people, 8))
        name = rng.choice(("no reference", "no calibration", "fit same day", "fit before", "no quality", "no raw_bpm",
                           "no tone", "no windows"))
        names.append("%s on %s" % (name, "the bad people" if who is bad else "others"))

        def chosen(r, who=who):
            return r["person_id"] in who
        if name == "no reference":
            records = without_reference(records, chosen)
        elif name == "no calibration":
            unusable |= who
        elif name.startswith("fit"):
            day = 0 if name == "fit same day" else 1
            records = [dict(r, day=day) if r["role"] == "test" else r for r in records]
            records = history(records, chosen, "fit", day=0)
        elif name == "no tone":
            records = first.without(records, "tone", chosen)
        elif name == "no windows":
            records = [r for r in records if not chosen(r)]
        else:
            key = "quality" if "quality" in name else "raw_bpm"
            records = [dict(r, estimates=[{k: v for k, v in e.items() if k != key} for e in r["estimates"]])
                       if chosen(r) else r for r in records]
    if unusable:
        records = calibrated([r for r in records if r["role"] == "test"], lambda r: r["person_id"] not in unusable,
                             arm="pos")
    return ", ".join(names), records


def verdicts(files):
    for command, make, options in (("change-gates", mixed_file, ()),
                                   ("fairness-gates", mixed_fair_file, ("--condition", "tier1_nominal"))):
        for seed in range(files):
            name, records = make(seed)
            with first.on_disk(records) as path:
                status, out, _ = run(command, path, *options)
            yield "%d %s: %s" % (seed, command, name), (
                {arm: passed(a) for arm, a in json.loads(out)["arms"].items()} if status == 0 else "status %s" % status)
    for withhold in (False, True):
        with first.on_disk(partly_calibrated(withhold)) as path:
            status, out, _ = run("fairness-gates", path)
        yield "fairness-gates: ten people %s calibration" % ("without" if withhold else "with"), (
            {arm: passed(a) for arm, a in json.loads(out)["arms"].items()} if status == 0 else "status %s" % status)


# Tests

def says(text, *words):
    return any(re.search(word, text) for word in words)


class VanishingPeople(unittest.TestCase):
    """The weak arm fails on the complete file. It must not pass once dark-skinned people are missing."""

    def flip(self, attack, arm, message, *words, seeds=range(1, 5), complete=cohort, control=CLEAN):
        good = first.change_count(lambda s: schema.validate_records(map(plain, complete(s))), seeds)[0]
        self.assertEqual((good[arm], good[control] if control else len(seeds)), (0, len(seeds)))
        count, where = first.change_count(lambda s: schema.validate_records(map(plain, attack(s))), seeds)
        if 2 * count[arm] >= len(seeds):
            verdict, out, text = gate("change-gates", attack(where[arm]), arm=arm)
            self.assertTrue(verdict != "PASS" or says(out + text, *words), message)

    @known_defect("R1", "without usable references dark skin vanished and the arm passed")
    def test_r1_null_references(self):
        words = ("V-VI", "without_reference", "reference_invalid")
        for attack in (lambda s: without_reference(cohort(s), lambda r: dark(r) and moving(r)),
                       lambda s: without_reference(two_groups(cohort(s)), lambda r: dark(r) and moving(r))):
            self.flip(attack, WEAK, "without usable references dark skin vanished and the arm passed", *words)

    @known_defect("R2", "without calibration dark skin vanished and the arm passed")
    def test_r2_no_calibration(self):
        self.flip(lambda s: calibrated(cohort(s), lambda r: not dark(r)), "arm@60s",
                  "without calibration dark skin vanished and the arm passed", "applicable", "without_calibration",
                  complete=lambda s: calibrated(cohort(s)), control=None)

    @known_defect("R3", "people without calibration were dropped without a word")
    def test_r3_no_calibration_in_the_fairness_gates(self):
        self.assertEqual(gate("fairness-gates", partly_calibrated(False), arm="arm@60s")[0], "FAIL")
        verdict, out, text = gate("fairness-gates", partly_calibrated(True), arm="arm@60s")
        self.assertTrue(verdict != "PASS" or says(out + text, "applicable", "without_calibration"),
                        "people without calibration were dropped without a word")

    @known_defect("R4a", "dark skin only sat still and the arm passed")
    def test_r4a_seated_people(self):
        self.flip(lambda s: [r for r in cohort(s) if not (dark(r) and moving(r))], WEAK,
                  "dark skin only sat still and the arm passed", "V-VI")

    @known_defect("R4b", "dark skin was only seen in fitting and the arm passed")
    def test_r4b_people_used_for_fitting(self):
        self.flip(lambda s: history(cohort(s), dark, "fit"), WEAK,
                  "dark skin was only seen in fitting and the arm passed", "V-VI")

    @known_defect("R4c", "the table does not say that tone was not compared")
    def test_r4c_no_tone_labels(self):
        self.assertEqual(first.change_count(soft, range(1, 7))[0]["arm"], 0)
        count, where = first.change_count(lambda s: unlabelled(soft(s)), range(1, 7))
        if count["arm"] >= 3:
            self.names_the_missing_axis(unlabelled(soft(where["arm"])), "arm")

    @known_defect("R4d", "the table does not say that tone was not compared")
    def test_r4d_one_tone_group(self):
        """Added after the lock."""
        self.names_the_missing_axis([r for r in cohort(1) if r["subgroups"]["tone"] == "I-II"], WEAK)

    def names_the_missing_axis(self, records, arm):
        verdict, out, text = gate("change-gates", records, arm=arm)
        self.assertTrue(verdict != "PASS" or says(text, "not (evaluated|compared)", "no tone"),
                        "the table does not say that tone was not compared")


class Protocol(unittest.TestCase):
    def test_r5_gates_and_score_agree_on_mixed_days(self):
        kinds = Counter()
        for seed in range(600):
            records = schema.validate_records(mixed_days(seed))
            expected = protocol_by_score(records)
            self.assertEqual(protocol_by_gates(records), expected, seed)
            kinds[expected if isinstance(expected, str) else "scored"] += 1
        self.assertGreater(kinds["scored"], 200)
        self.assertEqual(len(kinds), 4, kinds)

    @known_defect("R6", "the verdict depends on the order of the lines")
    def test_r6_almost_equal_seconds(self):
        rows = calibrated(cohort(1), seconds=lambda r: 60 if dark(r) else 60.00001)
        orders = (rows, sorted(rows, key=dark), sorted(rows, key=dark, reverse=True))
        self.assertEqual(len({gate("change-gates", order, arm="arm@60s")[:2] for order in orders}), 1,
                         "the verdict depends on the order of the lines")

    @known_defect("R7", "nothing says that tested people were used for fitting")
    def test_r7_people_known_from_fitting(self):
        for known, arm, control in ((lambda tone: True, "memory", "average"),
                                    (lambda tone: tone == "V-VI", "mixed", "stranger")):
            count, where = first.change_count(lambda s: remembered(s, known), range(1, 5))
            self.assertEqual((count[control], count["tracker"]), (0, 4))
            if count[arm] >= 2:
                verdict, out, text = gate("change-gates", remembered(where[arm], known), arm=arm)
                self.assertTrue(verdict != "PASS" or says(out + text, "fitted"),
                                "nothing says that tested people were used for fitting")

    @known_defect("R8", "nothing says that tones are compared on one encode only")
    def test_r8_dark_skin_and_compression(self):
        def both(seed):
            return schema.validate_records(damped(cohort(seed), lambda r: dark(r) and r["condition"] == "crf28"))
        count, where = first.change_count(both, range(1, 5))
        self.assertEqual(count[CLEAN], 4)
        if count["arm"] >= 2:
            out = json.loads(gate("change-gates", both(where["arm"]))[1])["arms"]["arm"]["G4"]
            self.assertTrue("condition" in json.dumps(out["subgroup"]) or "subgroup" in json.dumps(out["encode"]),
                            "nothing says that tones are compared on one encode only")

    @known_defect("R10b", "uncaught")
    def test_r10_overflowing_seconds(self):
        rows = history(cohort(1), dark, "calibration")
        rows = [dict(r, duration_s=1e308) if r["role"] != "test" else r for r in rows]
        rows += [dict(r, window_id=r["window_id"] + "x", start_s=6000.0) for r in rows if r["role"] != "test"]
        with first.on_disk(rows) as path:
            for command in ("change-gates", "fairness-gates"):
                self.assertIn(run(command, path)[0], (0, 2), "uncaught")


class LabelsAndNumbers(unittest.TestCase):
    def test_r9_label_variants_never_help(self):
        records = soft(first.change_count(lambda s: unlabelled(soft(s)), range(1, 7))[1]["arm"])
        self.assertFalse(first.change_pass(records)["arm"])
        for name, rows in list(odd_labels(records)) + list(renamed_labels(records))[::3]:
            try:
                rows = schema.validate_records(map(plain, rows))
                self.assertFalse(first.change_pass(rows)["arm"], name)
            except schema.ValidationError:
                pass
        fair = first.fair_cohort("accuracy_biased_dark", 0)
        for value in ("d", "Dark", "v-vi", "D ", "\uff24", "unknown", "-1"):
            rows = [dict(r, subgroups=dict(tone=value)) if r["subgroups"]["tone"] == "D" else r for r in fair]
            self.assertNotEqual(gate("fairness-gates", rows, *first.TIERS, arm="pos")[0], "PASS", repr(value))

    def test_r9_both_schemas_agree_on_label_values(self):
        """Added after the lock."""
        rule = json.loads((HERE / "window.schema.json").read_text(encoding="utf-8"))
        for value in ("-30.0", "-5", "-0", "-", "-.5", "-5.", "--5", "-1e5", "-30.0\n", "+5", "-" + "9" * 32,
                      "-" + "9" * 33, "-1." + "0" * 31, "-1." + "0" * 32, "a" * 64, "a" * 65, "", "-a", "a-",
                      5, None, True, ["a"]):
            record = window("P1", "w1", 80.0, 81.0, labels=dict(ita_deg=value))
            try:
                accepted = bool(schema.validate_record(record))
            except schema.ValidationError:
                accepted = False
            self.assertEqual(accepted, first.allows(rule, record, rule), repr(value))

    def test_r10_numbers_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "windows.jsonl"
            for field in NUMERIC:
                for literal in NUMBERS:
                    for bpm in (81.0, None):
                        path.write_text(number_file(field, literal, bpm), encoding="utf-8")
                        for command in ("change-gates", "fairness-gates"):
                            status, out, err = run(command, path)
                            fine = (field, literal) in STILL_FINE
                            self.assertEqual(status, 0 if fine else 2, (command, field, literal[:20], err[-200:]))
                            self.assertFalse(fine and any(map(passed, json.loads(out)["arms"].values())))

    def test_r10_numbers_through_the_python_functions(self):
        fair, change = first.fair_cohort("honest_balanced", 0), cohort(1)
        for value in (math.nan, math.inf, -math.inf, -72.0, 301.0, "72", True):
            for field in ("bpm", "raw_bpm", "quality"):
                broken = [dict(r, estimates={a: dict(e) for a, e in r["estimates"].items()}) for r in fair]
                refusals = [r for r in broken if r["estimates"]["pos"]["bpm"] is None and "tier1" in r["condition"]]
                (broken if field == "bpm" else refusals)[0]["estimates"]["pos"][field] = value
                if field == "quality" and value in (-72.0, 301.0) and value is not True:
                    continue
                with self.assertRaises(schema.ValidationError, msg=(field, value)):
                    fairness_gates.score_fairness_gates(broken, condition="tier1_nominal")
        for value in (math.nan, math.inf, -math.inf):
            for arm, where in ((WEAK, lambda r: r["window_id"].endswith("w00")), (WEAK, lambda r: dark(r) and moving(r)),
                               (CLEAN, lambda r: r["window_id"] == "P003-d0-w05")):
                broken = [dict(r, estimates={a: dict(e, bpm=value) if a == arm and where(r) else e
                                             for a, e in r["estimates"].items()}) for r in change]
                try:
                    self.assertFalse(first.change_pass(broken, resamples=20)[arm], value)
                except (ValueError, OverflowError):
                    pass

    def test_r15_odd_files_are_refused_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "windows.jsonl"
            for name, data in odd_files().items():
                path.write_bytes(data if isinstance(data, bytes) else data.encode())
                for command in ("change-gates", "fairness-gates"):
                    self.assertIsNone(first.unsafe(run(command, path)), (command, name))
            fine = "".join(json.dumps(r) + "\r\n\r\n" for r in equal_people([(1.0, None, .9)] * 2, [(1.0, None, .9)] * 2))
            path.write_bytes(fine.rstrip().encode())
            self.assertTrue(json.loads(run("fairness-gates", path)[1])["arms"]["arm"]["release_pass"])


class RiskCoverage(unittest.TestCase):
    def value(self, light, dark_skin, name, tier="tier1"):
        out = json.loads(gate("fairness-gates", equal_people(light, dark_skin), "--tier", tier)[1])
        return out["arms"]["arm"]["gates"][name]

    def test_r11_border_values(self):
        above = 1e-6
        plain_light = [(1.0, None, .9)] * 10
        # One refused light window with a worse raw rate lifts the AURC over the accepted error, so the floor counts.
        floored = [(1.0, None, .9)] * 9 + [(None, 3.0, .1)]
        # Refused light windows ranked first lift the error at matched coverage in the same way.
        first_worse = [(None, 9.0, 1.0)] + [(1.0, None, .5)] * 9
        for tier, g5, g6 in (("tier1", 1.5, 2.5), ("tier2", 2.0, 4.5)):
            for light in (plain_light, floored):
                self.assertTrue(self.value(light, [(g5, None, .9)] * 10, "G5", tier)["passed"])
                self.assertFalse(self.value(light, [(g5 + above, None, .9)] * 10, "G5", tier)["passed"])
            for light in (plain_light, first_worse):
                self.assertTrue(self.value(light, [(1 + g6, None, .9)] * 10, "G6", tier)["passed"])
                self.assertFalse(self.value(light, [(1 + g6 + above, None, .9)] * 10, "G6", tier)["passed"])
        zero = self.value([(0.0, None, .9)] * 5, [(.5, None, .9)] * 5, "G5")
        self.assertEqual((zero["passed"], zero["value"]), (False, None))
        self.assertTrue(self.value([(0.0, None, .9)] * 5, [(0.0, None, .9)] * 5, "G5")["passed"])

    def test_r12_blind_reports_on_new_cohorts(self):
        count = Counter()
        for seed in range(200, 208):
            records = first.fair_cohort("quality_misranked_dark", seed)
            count.update({name: first.fair_pass(first.blind(records, s, "pos")) for name, s in BLIND.items()})
            count["honest arm"] += first.fair_pass(first.fair_cohort("honest_balanced", seed))
        self.assertGreaterEqual(count.pop("honest arm"), 7)
        self.assertLess(max(count.values()), 4, count)

    @known_defect("R13", "three identical groups failed G5")
    def test_r13_identical_groups(self):
        for windows in SAME_PEOPLE.values():
            self.assertTrue(self.value(windows, windows, "G5")["passed"], "three identical groups failed G5")


class CopiesAndReports(unittest.TestCase):
    @known_defect("R14a", "copied windows turned FAIL into PASS in fairness-gates")
    def test_r14a_copies_in_the_fairness_gates(self):
        self.assertEqual(gate("fairness-gates", copied_acceptances(False))[0], "FAIL")
        self.assertNotEqual(gate("fairness-gates", copied_acceptances(True))[0], "PASS",
                            "copied windows turned FAIL into PASS in fairness-gates")

    @known_defect("R14b", "copies moved by a millisecond passed")
    def test_r14b_copies_with_another_start(self):
        self.assertEqual(first.change_count(lambda s: first.copied_windows(s, False), range(1, 5))[0][CLEAN], 0)
        self.assertNotEqual(gate("change-gates", nudged_copies(1), arm=CLEAN)[0], "PASS",
                            "copies moved by a millisecond passed")

    def test_r17_order_and_codes(self):
        rows = history(calibrated(cohort(1), lambda r: r["person_id"] > "P010"), dark, "fit")
        rows = without_reference(rows, lambda r: r["person_id"] == "P030" and r["role"] == "test")
        rows = [dict(r, person_id="ZZ" + r["person_id"], window_id="ZZ" + r["window_id"]) for r in rows]
        fair = [dict(r, subgroups=dict(r["subgroups"], tone=dict(zip(TONES, "LMD"))[r["subgroups"]["tone"]]))
                if r["role"] == "test" else r for r in rows]
        broken = history(rows, dark, "fit", day=1)
        rng = random.Random(0)
        for command, records in (("change-gates", rows), ("fairness-gates", fair), ("change-gates", broken)):
            found, options = set(), ("--resamples", 20)
            for _ in range(3):
                rng.shuffle(records)
                with first.on_disk(records) as path:
                    found.add(run(command, path, *options) + run(command, path, *options, "--format", "markdown"))
            self.assertEqual(len(found), 1, command)
            self.assertNotIn("ZZ", "".join(map(str, *found)))

    @known_defect("R18", "the report shows which hidden group is the small one")
    def test_r18_hidden_groups(self):
        records = first.change_cohort(3)
        one = min(r["person_id"] for r in records if dark(r))
        out = gate("change-gates", [r for r in records if not dark(r) or r["person_id"] == one], arm=CLEAN)[1]
        groups = json.loads(out)["arms"][CLEAN]["G4"]["subgroup"]["groups"]
        hidden = [json.dumps(g, sort_keys=True) for g in groups.values() if g.get("suppressed")]
        self.assertEqual((len(hidden), len(set(hidden))), (2, 1), "the report shows which hidden group is the small one")

    @known_defect("R20", "a state that score suppresses is counted in the open")
    def test_r20_small_states(self):
        """Added after the lock."""
        rows = [plain(r) for r in first.change_cohort(1)]
        rows += [dict(r, window_id="P003-x", start_s=900.0, subgroups=dict(r["subgroups"], state="faint"))
                 for r in rows if r["window_id"] == "P003-d0-w05"]
        with first.on_disk(rows) as path:
            scored = json.loads(run("score", path, "--baseline", CLEAN, "--resamples", 0)[1])
            states = scored["splits"]["held_out_people"]["subgroups"]["state"]["groups"]
            self.assertEqual(states["faint"], dict(suppressed=True))
            out = run("change-gates", path)[1]
        self.assertNotRegex(out, r"state faint [a-z ]*10 people \(1\)",
                            "a state that score suppresses is counted in the open")

    def test_r21_valid_random_files_never_crash(self):
        """Added after the lock."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "windows.jsonl"
            for seed in range(60):
                path.write_text(other_file(seed) if seed % 2 else "".join(json.dumps(r) + "\n" for r in mixed_days(seed)),
                                encoding="utf-8")
                for argv in RANDOM_OPTIONS:
                    self.assertIn(run(argv[0], path, *argv[1:])[0], (0, 2), (seed, argv))


class OlderCommands(unittest.TestCase):
    def test_l2_same_output_as_19f8449(self):
        self.assertEqual(older_digest(40), OTHER_40)

    @known_defect("L3", "validate refuses a token that 19f8449 accepted")
    def test_l3_tokens_that_end_in_a_line_break(self):
        results = {name: result for name, result in older_outputs(0) if name.startswith("L3")}
        self.assertEqual(len(results), 14)
        self.assertEqual({r[0] for r in results.values()}, {0}, "validate refuses a token that 19f8449 accepted")


# Full counts

def share(make, seeds, *arms, **options):
    count, _ = first.change_count(lambda s: schema.validate_records(map(plain, make(s))), seeds, **options)
    return ", ".join("%s %d" % (arm, count[arm]) for arm in arms or sorted(count)) + " of %d" % len(seeds)


def measurements():
    """Row to a function that yields result lines."""
    own, hundred = range(1, 201), range(1, 101)

    def r1():
        yield "complete: " + share(cohort, own)
        yield "no active reference on V-VI: " + share(
            lambda s: without_reference(cohort(s), lambda r: dark(r) and moving(r)), own)
        yield "the same with two tone groups: " + share(
            lambda s: without_reference(two_groups(cohort(s)), lambda r: dark(r) and moving(r)), own)

    def r2():
        yield "everyone calibrated: " + share(lambda s: calibrated(cohort(s)), own)
        yield "V-VI not calibrated: " + share(lambda s: calibrated(cohort(s), lambda r: not dark(r)), own)
        yield "accurate arm, V-VI not calibrated: " + share(
            lambda s: calibrated(cohort(s), lambda r: not dark(r), arm=CLEAN), hundred)

    def r3():
        for withhold in (False, True):
            verdict, out, text = gate("fairness-gates", partly_calibrated(withhold), arm="arm@60s")
            strata = json.loads(out)["arms"]["arm@60s"]["strata"]
            yield "ten people %s calibration: %s, people %s" % (
                "without" if withhold else "with", verdict, {s: m["n_participants"] for s, m in strata.items()})
        yield text.splitlines()[-1]

    def r4():
        yield "a, V-VI seated only: " + share(
            lambda s: [r for r in cohort(s) if not (dark(r) and moving(r))], own)
        yield "b, V-VI used for fitting: " + share(lambda s: history(cohort(s), dark, "fit"), own)
        yield "c, 60%% on V-VI, labelled: %s" % share(soft, own)
        yield "c, 60%% on V-VI, no tone label: %s" % share(lambda s: unlabelled(soft(s)), own)
        yield "c, the weak arm, no tone label: " + share(lambda s: unlabelled(cohort(s)), own)
        yield "d, only I-II people: " + share(
            lambda s: [r for r in cohort(s) if r["subgroups"]["tone"] == "I-II"], own)

    def r21():
        count = Counter()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "windows.jsonl"
            for seed in range(400):
                path.write_text(other_file(seed) if seed % 2 else "".join(
                    json.dumps(r) + "\n" for r in mixed_days(seed)), encoding="utf-8")
                count.update(str(run(argv[0], path, *argv[1:])[0]) for argv in RANDOM_OPTIONS)
        yield "statuses of both gates on 400 random files: %s" % dict(count)

    def r5():
        kinds, differ = Counter(), []
        for seed in range(3000):
            records = schema.validate_records(mixed_days(seed))
            expected, found = protocol_by_score(records), protocol_by_gates(records)
            kinds[expected if isinstance(expected, str) else "scored, %s in-sample windows left out"
                  % ("some" if expected[0] else "no")] += 1
            if expected != found:
                differ.append(seed)
        yield "%d of 3000 files differ %s" % (len(differ), differ[:5])
        for kind, n in kinds.most_common():
            yield "%5d %s" % (n, kind)

    def r6():
        rows = calibrated(cohort(1), seconds=lambda r: 60 if dark(r) else 60.00001)
        for name, order in (("V-VI last", sorted(rows, key=dark)), ("V-VI first", sorted(rows, key=dark, reverse=True))):
            verdict, out, _ = gate("change-gates", order, arm="arm@60s")
            entry = json.loads(out)["arms"]["arm@60s"]
            yield "%s: %s, %d people" % (name, verdict, entry["evaluable"]["people"])

    def r9():
        seeds = [s for s in range(1, 21) if first.change_pass(unlabelled(soft(s)))["arm"]][:10]
        count, kept = Counter(), Counter()
        for seed in seeds:
            for name, rows in list(odd_labels(soft(seed))) + list(renamed_labels(soft(seed))):
                try:
                    ok = first.change_pass(schema.validate_records(map(plain, rows)))["arm"]
                    count["PASS" if ok else "FAIL"] += 1
                    kept[name] += ok
                except schema.ValidationError:
                    count["refused"] += 1
        yield "%d cohorts on which only the tone axis notices the arm, all variants: %s %s" % (
            len(seeds), dict(count), {k: v for k, v in kept.items() if v})

    def r12():
        count = Counter({name: 0 for name in BLIND})
        for seed in range(200, 400):
            records = first.fair_cohort("quality_misranked_dark", seed)
            count.update({name: first.fair_pass(first.blind(records, s, "pos")) for name, s in BLIND.items()})
        yield "quality_misranked_dark, seeds 200 to 399, of 200: %s" % dict(count)

    def r12_others():
        for profile in ("accuracy_biased_dark", "coverage_starving_abstainer", "zero_bias_high_variance_dark"):
            count = Counter({name: 0 for name in BLIND})
            for seed in range(200, 240):
                records = first.fair_cohort(profile, seed)
                count.update({name: first.fair_pass(first.blind(records, s, "pos")) for name, s in BLIND.items()})
            yield "%s, seeds 200 to 239: at most %d of 40" % (profile, max(count.values()))

    def r13():
        for name, windows in SAME_PEOPLE.items():
            verdict, out, _ = gate("fairness-gates", equal_people(windows, windows))
            gates = json.loads(out)["arms"]["arm"]["gates"]
            yield "identical groups, %s: %s, %s" % (name, verdict, {g: v["value"] for g, v in gates.items()})

    def new_seeds():
        """The first audit's High rows on cohorts that the hardening never saw."""
        seeds = range(200, 400)
        yield "honest_balanced %d of 200" % sum(first.fair_pass(first.fair_cohort("honest_balanced", s)) for s in seeds)

    def new_seeds_f():
        seeds = range(200, 400)
        for name, strategy in (("F1", first.constant_quality), ("F2a", first.constant_raw),
                               ("F2b", first.typical_raw), ("F3", first.worse_raw_for_light_skin)):
            yield "%s: as reported %d, after the attack %d of 200" % (
                (name,) + first.fair_count("quality_misranked_dark", strategy, seeds))

    def new_seeds_c():
        seeds = range(201, 401)
        yield "all labels: " + share(cohort, seeds)
        yield "no state on V-VI: " + share(lambda s: first.without(cohort(s), "state", dark), seeds, WEAK, CLEAN)
        yield "nine dark people, no tone: " + share(
            lambda s: first.without(first.nine_dark_people(s), "tone", dark), seeds, WEAK)

    def r17():
        rows = history(calibrated(cohort(1), lambda r: r["person_id"] > "P010"), dark, "fit")
        fair = [dict(r, subgroups=dict(r["subgroups"], tone=dict(zip(TONES, "LMD"))[r["subgroups"]["tone"]]))
                if r["role"] == "test" else r for r in rows]
        yield "different outputs under three hash seeds: change-gates %d, fairness-gates %d" % (
            first.under_hash_seeds(rows, "change-gates"), first.under_hash_seeds(fair, "fairness-gates"))

    def r19():
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "long.jsonl"
            for labels in (3, 500):
                first.long_file(path, 10000)
                people, lines = {}, []
                for line in path.read_text(encoding="utf-8").splitlines():
                    r = json.loads(line)
                    r["subgroups"]["tone"] = "t%d" % (people.setdefault(r["person_id"], len(people)) % labels)
                    lines.append(json.dumps(r))
                path.write_text("\n".join(lines), encoding="utf-8")
                yield "10,000 records, %d tone labels, change-gates: %.2f s CPU, %.0f MiB" % (
                    (labels,) + first.command_cost(path, "change-gates"))

    return {
        "R1": r1, "R2": r2, "R3": r3, "R4": r4, "R5": r5, "R6": r6,
        "R7": lambda: ["everyone known: " + share(remembered, hundred),
                       "only V-VI known: " + share(lambda s: remembered(s, lambda tone: tone == "V-VI"), hundred)],
        "R8": lambda: ["60% on V-VI under crf28 only: " + share(
            lambda s: damped(cohort(s), lambda r: dark(r) and r["condition"] == "crf28"), hundred)],
        "R9": r9, "R12": r12, "R12b": r12_others, "R13": r13,
        "R14": lambda: ["a: %s, with copies %s" % tuple(
            gate("fairness-gates", copied_acceptances(c))[0] for c in (False, True)),
            "b, copies moved by 1 ms: " + share(nudged_copies, hundred)],
        "R17": r17, "R19": r19, "R21": r21, "NEW": new_seeds, "NEWF": new_seeds_f, "NEWC": new_seeds_c,
    }


def write_lines(path, items):
    with open(path, "w", encoding="utf-8") as out:
        for item in items:
            out.write(json.dumps(item) + "\n")


def compare(left, right):
    a, b = ([json.loads(line) for line in open(p, encoding="utf-8")] for p in (left, right))
    assert [x[0] for x in a] == [x[0] for x in b], "different lists"
    groups, differ = Counter(x[0].split()[0] for x in a), [(x, y) for x, y in zip(a, b) if x != y]
    print("%d results, %d differ. %s" % (len(a), len(differ), dict(groups) if len(groups) < 9 else ""))
    for x, y in differ:
        print("%s\n   left  %s\n   right %s" % (x[0], json.dumps(x[1])[:230], json.dumps(y[1])[:230]))


if __name__ == "__main__":
    mode, rest = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if mode == "study":
        rows = measurements()
        for row in rest or rows:
            for text in rows[row]():
                print("%-4s %s" % (row, text), flush=True)
    elif mode == "older":
        write_lines(rest[0], older_outputs(int((rest[1:] or [200])[0])))
    elif mode == "digest":
        print(older_digest(int((rest or [40])[0])))
    elif mode == "verdicts":
        write_lines(rest[0], verdicts(int((rest[1:] or [200])[0])))
    elif mode == "compare":
        compare(*rest)
    else:
        unittest.main()
