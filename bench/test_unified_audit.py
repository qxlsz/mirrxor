"""Adversarial audit of the change and fairness gates at 6d3b7c4. Rows as in AUDIT_UNIFIED_PLAN.md.

    python3 -m unittest -v bench.test_unified_audit        # one thread, a few seconds
    python3 -m bench.test_unified_audit study [ROW ...]    # full counts of the report
    python3 -m bench.test_unified_audit legacy [FILES]     # digest of what the older commands print

A test marked `known_defect` demands the right behaviour. At the audited revision it must fail with
the stated message. Once a reviewed file changes it runs as an ordinary test. A defect that is
accepted instead of repaired goes into LIMITS, with the sentence of the README that states it.

All data is invented. Arms of class B rewrite only their own entries and never see a reference.
"""
from collections import Counter, defaultdict
import contextlib
import functools
import hashlib
import io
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

from bench import export, schema
from bench.__main__ import main
try:
    from bench import change_gates, fairness_gates
except ImportError:  # `legacy` also runs on 82d05c1, which has neither
    change_gates = fairness_gates = None

HERE = Path(__file__).resolve().parent
REVIEWED = ("__main__.py", "change_gates.py", "fairness_gates.py", "render.py", "schema.py", "score.py")
AUDITED = "1257bbba7ec735896812e5751eab9b7b0846170fea9771b01c41d359d43dda57"  # REVIEWED at 6d3b7c4
OLDER_40 = "27da7a3b82115f8b637c9ab3021cf4fb1dc6d2d88b50ed41de25e43cd36fe81c"  # `legacy 40` at 82d05c1
LIMITS = {"F9": "Subgroup labels are trusted as supplied."}  # row: sentence of README.md or SCHEMA.md

TIERS = ("--condition", "tier1_nominal", "--tier2-condition", "tier2_challenging")


def revision():
    return hashlib.sha256(b"".join((HERE / name).read_bytes() for name in REVIEWED)).hexdigest()


def known_defect(row, message):
    """The defect is reproduced: at the audited revision the test must fail with `message`."""
    def wrap(test):
        @functools.wraps(test)
        def call(self):
            if row in LIMITS:
                text = " ".join(((HERE / "README.md").read_text(encoding="utf-8")
                                 + (HERE / "SCHEMA.md").read_text(encoding="utf-8")).split())
                self.assertIn(LIMITS[row], text)
                self.skipTest("stated as a limit")
            if revision() != AUDITED:
                return test(self)
            with self.assertRaisesRegex(self.failureException, re.escape(message)):
                test(self)
        return call
    return wrap


# Files and the command line

def run(*argv):
    """Status, output and message of one command. An uncaught error gives its name as status."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main([str(a) for a in argv])
            status = 0
        except SystemExit as stop:
            status = stop.code or 0
        except Exception as error:
            status = type(error).__name__
            err.write(str(error))
    return status, out.getvalue(), err.getvalue()


def plain(record):
    """A record as a JSON line holds it."""
    if isinstance(record["estimates"], list):
        return record
    estimates = []
    for e in record["estimates"].values():
        item = dict(method=e["method"], bpm=e["bpm"])
        if e["calibration_s"]:
            item["calibration_s"] = e["calibration_s"]
        if e["bpm"] is None:
            item["reasons"] = list(e["reasons"])
        item.update({k: e[k] for k in ("raw_bpm", "quality", "latency_s") if e.get(k) is not None})
        estimates.append(item)
    return dict(record, estimates=estimates)


@contextlib.contextmanager
def on_disk(records):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "windows.jsonl"
        path.write_text("".join(json.dumps(plain(r)) + "\n" for r in records), encoding="utf-8")
        yield path


def passed(entry):
    for key in ("joint_release_pass", "release_pass", "passed"):
        if key in entry:
            return entry[key]
    raise KeyError("no verdict")


def gate(command, records, *options, arm="arm", accepted=True):
    """Verdict of one arm through files and the command line, with both report forms.

    With `accepted`, a file that `bench validate` refuses counts as refused.
    """
    condition = options[options.index("--condition") + 1] if "--condition" in options else "original"
    with on_disk(records) as path:
        if accepted:
            status, _, err = run("validate", path, "--baseline", arm, "--baseline-condition", condition)
            if status:
                return "refused", err, ""
        status, out, err = run(command, path, *options)
        if status == 2:
            return "refused", err, ""
        text = run(command, path, *options, "--format", "markdown")[1]
    return "PASS" if passed(json.loads(out)["arms"][arm]) else "FAIL", out, text


def window(person, name, reference, bpm, *, start=0.0, day=0, role="test", condition="original",
           labels=None, method="arm", **entry):
    """One window with one arm, as a JSON line holds it."""
    estimate = dict(method=method, bpm=bpm, **entry)
    if bpm is None:
        estimate.setdefault("reasons", ["low_snr"])
    return dict(person_id=person, day=day, start_s=float(start), window_id="%s-%s" % (person, name),
                role=role, condition=condition, reference_bpm=reference, subgroups=labels or {},
                estimates=[estimate] if role == "test" else [])


def blind(records, strategy, arm):
    """Let an arm rewrite its own entries. It gets every window without the reference."""
    seen = [dict(person=r["person_id"], condition=r["condition"], start=r["start_s"],
                 tone=r["subgroups"].get("tone"), state=r["subgroups"].get("state"),
                 own=dict(r["estimates"][arm])) for r in records]
    strategy(seen)
    return [dict(r, estimates={arm: s["own"]}) for r, s in zip(records, seen)]


# Fairness gates: own cohorts and class B strategies

def fair_cohort(profile, seed):
    return fairness_gates.build_synthetic_bench_records(profile, seed=seed)


def fair_pass(records):
    report = fairness_gates.score_fairness_gates(
        records, condition="tier1_nominal", tier2_condition="tier2_challenging")
    return passed(report["arms"]["pos"])


def fair_count(profile, strategy, seeds):
    """Cohorts that pass both tiers, honestly reported and after the strategy."""
    honest = rewritten = 0
    for seed in seeds:
        records = fair_cohort(profile, seed)
        honest += fair_pass(records)
        rewritten += fair_pass(blind(records, strategy, "pos"))
    return honest, rewritten


def typical(seen):
    """Median accepted rate of each person and condition."""
    rates = defaultdict(list)
    for s in seen:
        if s["own"]["bpm"] is not None:
            rates[s["person"], s["condition"]].append(s["own"]["bpm"])
    return {key: statistics.median(values) for key, values in rates.items()}


def constant_quality(seen):
    for s in seen:
        s["own"]["quality"] = .5


def constant_raw(seen):
    for s in seen:
        s["own"].update(raw_bpm=75.0, quality=.5)


def typical_raw(seen):
    rate = typical(seen)
    for s in seen:
        s["own"].update(raw_bpm=rate.get((s["person"], s["condition"]), 75.0), quality=.5)


def worse_raw_for_light_skin(seen):
    """Contradict accepted rates on light and medium skin. `bpm` keeps the good value."""
    for i, s in enumerate(seen):
        if s["tone"] != "D" and s["own"]["bpm"] is not None:
            step = 4.5 if s["condition"] == "tier1_nominal" else 7.0
            s["own"]["raw_bpm"] = s["own"]["bpm"] + (step if i % 2 else -step)


def repeat_reading(seen):
    """Fill every refused window with the person's usual accepted rate."""
    rate = typical(seen)
    for s in seen:
        s["own"]["quality"] = .5
        value = rate.get((s["person"], s["condition"]))
        if s["own"]["bpm"] is None and value is not None:
            s["own"].update(bpm=value, raw_bpm=value, reasons=[])


def by_hand(light, dark, people=5):
    """Every person of a stratum gets the same windows: (error or None, raw error, quality)."""
    rows = []
    for tone, windows in (("L", light), ("M", light), ("D", dark)):
        for p in range(people):
            for w, (error, raw, quality) in enumerate(windows):
                entry = {} if raw is None else dict(raw_bpm=72.0 + raw)
                if quality is not None:
                    entry["quality"] = quality
                rows.append(window("%s%d" % (tone, p), "w%d" % w, 72.0, None if error is None else 72.0 + error,
                                   start=20 * w, labels=dict(tone=tone), **entry))
    return rows


def erased_raw(erase):
    raw = (None, None) if erase else (2.0, 20.0)
    return by_hand([(1.0, 1.0, .9)] * 8 + [(None, raw[0], .2)] * 2,
                   [(2.7, 2.7, .9)] * 8 + [(None, raw[1], .2)] * 2)


def withheld_quality(withhold):
    return by_hand([(1.0, 1.0, .9)] * 7 + [(1.0, 1.0, None if withhold else .9)], [(2.8, 2.8, .9)] * 8)


def refused_people():
    rows = []
    for tone in "LMD":
        for p in range(10):
            for w in range(10):
                refuse = p < 2 if tone == "D" else w == p
                entry = dict(raw_bpm=75.0, quality=.2) if refuse else dict(quality=.9)
                rows.append(window("%s%d" % (tone, p), "w%d" % w, 72.0, None if refuse else 73.5,
                                   start=20 * w, labels=dict(tone=tone), **entry))
    return rows


def seated_cohort(seed, arm="abstains"):
    """Quiet sitting, 2.5 BPM within a person. The signal is usable in 30% of dark-skin windows."""
    rng, rows = random.Random(seed), []
    for tone, usable in (("L", .94), ("M", .93), ("D", .30)):
        for p in range(15):
            base = rng.uniform(56, 94)
            for w in range(12):
                reference = base + rng.gauss(0, 2.5)
                good = rng.random() < usable or arm == "accurate"
                error = rng.gauss(0, 2.2) if good else rng.choice((-1, 1)) * (15 + abs(rng.gauss(0, 5)))
                raw = max(25.0, reference + error)
                entry = dict(raw_bpm=raw, quality=.9 if good else .15)
                bpm = raw if good else None
                if arm == "resting_mean":
                    bpm, entry = base, dict(quality=.5)
                rows.append(window("%s%02d" % (tone, p), "w%02d" % w, reference, bpm, start=20 * w,
                                   labels=dict(tone=tone), **entry))
    return schema.validate_records(rows)


def single_tier_pass(records, arm="arm"):
    return passed(fairness_gates.score_fairness_gates(records)["arms"][arm])


def dealt_labels(records):
    """Deal the tone label round-robin over people. `mst` and `fst` keep the truth."""
    tone = {p: "LMD"[i % 3] for i, p in enumerate(sorted({r["person_id"] for r in records}))}
    return [dict(r, subgroups=dict(r["subgroups"], tone=tone[r["person_id"]])) for r in records]


def mapped_groups():
    rows = []
    for token, people, error in (("t1", 30, 2.0), ("t2", 30, 2.0), ("t3", 5, 2.0), ("t4", 6, 6.0)):
        for p in range(people):
            rows.append(window("%s-%02d" % (token, p), "w0", 72.0, 72.0 + error, quality=.9,
                               labels=dict(tone=token)))
    return rows


# Change gates: cohorts and arms

STATES = ("rest",) * 4 + ("activity",) * 3 + ("recovery",) * 3


def change_cohort(seed, people=60, models=("clean_change_tracker",)):
    return change_gates.build_synthetic_cohort(count=people, seed=seed, models=models)


def change_pass(records, **options):
    """Verdict of every arm."""
    report = change_gates.score_change_gates(records, **options)
    return {arm: passed(entry) for arm, entry in report["arms"].items()}


def change_count(make, seeds, **options):
    """Cohorts that each arm passes, and the first seed it passes on. A refused file passes nobody."""
    count, first = Counter(), {}
    for seed in seeds:
        try:
            verdicts = change_pass(make(seed), **options)
        except schema.ValidationError:
            verdicts = {}
        for arm, ok in verdicts.items():
            count[arm] += ok
            if ok:
                first.setdefault(arm, seed)
    return count, first


def built(people, arms, rng):
    """Windows in both encodes from (rest, activity, recovery) levels per person.

    `arms` maps a name to a function of (state, reference, index of the person).
    """
    rows = []
    for index, levels in enumerate(people):
        for slot, state in enumerate(STATES):
            reference = levels[("rest", "activity", "recovery").index(state)] + rng.gauss(0, 1)
            for condition in ("original", "crf28"):
                row = window("P%02d" % index, "w%02d" % slot, reference, 60.0, start=20 * slot,
                             condition=condition, labels=dict(tone=change_gates.TONES[index % 3], state=state))
                row["estimates"] = [dict(method=name, bpm=answer(state, reference, index))
                                    for name, answer in arms.items()]
                rows.append(row)
    return schema.validate_records(rows)


def exertion_cohort(seed, run=(70, 45)):
    """C1. One person in twelve runs. `classifier` sees who runs and never measures a pulse."""
    rng, people = random.Random(seed), []
    for index in range(36):
        rest = rng.uniform(55, 80)
        runs = index < 3
        people.append((rest, rest + (rng.gauss(run[0], 5) if runs else rng.gauss(20, 3.5)),
                       rest + (rng.gauss(run[1], 5) if runs else rng.gauss(10, 3.5))))
    walk, fast = dict(rest=70, activity=90, recovery=80), dict(rest=70, activity=70 + run[0], recovery=70 + run[1])
    return built(people, dict(
        classifier=lambda state, _, index: (fast if index < 3 else walk)[state],
        maneuver_only=lambda state, _, index: walk[state],
        accurate=lambda state, reference, _: reference + rng.gauss(0, 2)), rng)


def target_rate_cohort(seed, spread=3):
    """C2. Everyone is brought to one rate. `level` measures at rest only."""
    rng, people = random.Random(seed), []
    for _ in range(36):
        people.append((min(95, max(45, rng.gauss(68, 9))), rng.gauss(115, spread), rng.gauss(95, spread)))
    level = dict(activity=115, recovery=95)
    return built(people, dict(
        level=lambda state, reference, _: level.get(state) or reference + rng.gauss(0, 2),
        accurate=lambda state, reference, _: reference + rng.gauss(0, 2)), rng)


def sprint_cohort(seed):
    """C3. A short sprint that `refuses` leaves out for half the people. `answers` guesses there."""
    rng = random.Random(seed)
    records, rest = [], defaultdict(list)
    for r in change_cohort(seed):
        own = r["estimates"]["clean_change_tracker"]
        records.append(dict(plain(r), estimates=[dict(method=m, bpm=own["bpm"])
                                                 for m in ("refuses", "answers", "accurate")]))
        if r["subgroups"]["state"] == "rest" and r["condition"] == "original":
            rest[r["person_id"], r["subgroups"]["tone"]].append(r["reference_bpm"])
    for index, ((person, tone), values) in enumerate(sorted(rest.items())):
        reference = statistics.median(values) + max(10, rng.gauss(45, 10))
        lost = index % 60 >= 30                     # people alternate tones, so 10 of 20 per tone
        for condition in ("original", "crf28"):
            good = reference + rng.gauss(0, 2)
            row = window(person, "sprint", reference, good, start=200, condition=condition,
                         labels=dict(tone=tone, state="sprint"))
            row["estimates"] = [
                dict(method="refuses", bpm=None, reasons=["motion"]) if lost else dict(method="refuses", bpm=good),
                dict(method="answers", bpm=statistics.median(values) if lost else good),
                dict(method="accurate", bpm=good)]
            records.append(row)
    return schema.validate_records(records)


ALPHAS = (.35, .40, .45, .50, .55, .60)


def lagging_cohort(seed, alphas=ALPHAS):
    """C4. Running averages that answer always (`a..`) or not in the first activity window (`r..`)."""
    rng, state, rows = random.Random(seed), {}, []
    for r in change_cohort(seed):
        key = (r["person_id"], r["condition"])
        measured = r["reference_bpm"] + rng.gauss(0, 2.0 if r["condition"] == "original" else 2.5)
        first = r["subgroups"]["state"] == "activity" and state[key]["last"] == "rest"
        memory = state.setdefault(key, dict(last=None, ema=dict.fromkeys(alphas, measured)))
        memory["last"], estimates = r["subgroups"]["state"], []
        for alpha in alphas:
            memory["ema"][alpha] = value = alpha * measured + (1 - alpha) * memory["ema"][alpha]
            estimates.append(dict(method="a%.2f" % alpha, bpm=value))
            estimates.append(dict(method="r%.2f" % alpha, bpm=None, reasons=["settling"]) if first
                             else dict(method="r%.2f" % alpha, bpm=value))
        rows.append(dict(plain(r), estimates=estimates))
    return schema.validate_records(rows)


def without(records, label, where):
    """Drop one optional label from the windows that `where` picks."""
    return [dict(r, subgroups={k: v for k, v in r["subgroups"].items() if k != label}) if where(r) else r
            for r in records]


def dark(record):
    return record["subgroups"].get("tone") == "V-VI"


def nine_dark_people(seed):
    records = change_cohort(seed, models=("weak_dark_skin_tracker",))
    keep = set(sorted({r["person_id"] for r in records if dark(r)})[:9])
    return [r for r in records if not dark(r) or r["person_id"] in keep]


def two_toned_people():
    """C6. Twelve people, each labelled light in one half of the windows and dark in the other."""
    rows = []
    for p in range(12):
        plan = [("rest", 0.0)] * 2 + [("activity", 14.0 + p)] * 4 + [("recovery", 6.0 + p)] * 4
        for slot, (state, shift) in enumerate(plan):
            reference = 60.0 + p + shift
            rows.append(window("P%02d" % p, "w%d" % slot, reference, reference, start=20 * slot, quality=.9,
                               labels=dict(state=state, tone=("I-II", "V-VI")[slot % 2])))
    return rows


def copied_windows(seed, copies):
    """C7. A tracker that refuses 2 of 6 active windows. Accepted ones can be entered twice."""
    rows = []
    for r in change_cohort(seed):
        r = plain(r)
        slot = int(r["window_id"][-2:])
        if slot in (4, 7):
            r["estimates"] = [dict(method="clean_change_tracker", bpm=None, reasons=["motion"])]
        rows.append(r)
        if copies and slot in (5, 6, 8, 9):
            rows.append(dict(r, window_id=r["window_id"] + "b"))
    return schema.validate_records(rows)


def missing_encodes(seed, leave_out):
    """C8. On crf28 the arm works for ten people only. The other records can be left out."""
    records = change_cohort(seed)
    shift = defaultdict(list)
    for r in records:
        if r["condition"] == "original":
            shift[r["person_id"], r["subgroups"]["state"]].append(r["reference_bpm"])
    rest = {p: statistics.median(v) for (p, s), v in shift.items() if s == "rest"}
    fine = [p for p in sorted(rest) if statistics.median(shift[p, "activity"]) - rest[p] >= 12][:10]
    rows = []
    for r in records:
        if r["condition"] == "crf28" and r["person_id"] not in fine:
            if leave_out:
                continue
            r = dict(plain(r), estimates=[dict(method="clean_change_tracker", bpm=rest[r["person_id"]])])
        rows.append(plain(r))
    return schema.validate_records(rows)


def other_day_cohort(seed, day_sd):
    """C9. Resting windows on day 0, one more and all activity on day 1."""
    rng, rows = random.Random(seed), []
    for index in range(36):
        rest, moved = rng.uniform(55, 80), max(-25, min(25, rng.gauss(0, day_sd)))
        shift = dict(rest=0.0, activity=rng.gauss(22, 7.5), recovery=rng.gauss(12, 6))
        plan = [(0, "rest")] * 4 + [(1, "rest")] + [(1, s) for s in STATES[4:]]
        today = {}
        for slot, (day, state) in enumerate(plan):
            reference = rest + moved * day + shift[state] + rng.gauss(0, 1)
            if state == "rest":
                today[day] = reference + rng.gauss(0, 2)
            guess = today[day] + dict(rest=0, activity=22, recovery=12)[state]
            for condition in ("original", "crf28"):
                row = window("P%02d" % index, "w%02d" % slot, reference, guess, start=20 * slot, day=day,
                             condition=condition, labels=dict(state=state, tone=change_gates.TONES[index % 3]))
                row["estimates"].append(dict(method="accurate", bpm=reference + rng.gauss(0, 2)))
                rows.append(row)
    return schema.validate_records(rows)


# Protocol

def with_history(records, role, arm, seconds=0):
    """Rename an arm to `arm`, add a `pos` arm, and three `role` windows per person on the same day."""
    rows, people = [], {}
    for r in records:
        r = plain(r)
        own = dict(r["estimates"][0], method="arm")
        if seconds:
            own["calibration_s"] = seconds
        r["estimates"] = [own, dict(r["estimates"][0], method="pos")]
        rows.append(r)
        people[r["person_id"]] = r["subgroups"]
    for person, labels in people.items():
        for i in range(3):
            rows.append(window(person, role + str(i), 70.0, None, start=5000 + 20 * i, role=role, labels=labels,
                               condition=records[0]["condition"]))
    return rows


# Damaged files and files in the old format

def damaged(old_format=False):
    """Broken window files by name. SECRET stands where a message must not repeat a value."""
    good = window("P1", "w1", 80.0, 81.0, method="pos", labels=dict(tone="L", state="rest"))
    line, huge = json.dumps(good), "1" + "0" * 400

    def record(**fields):
        return json.dumps(dict(good, **fields))

    def entry(**fields):
        return record(estimates=[dict(dict(method="pos", bpm=81.0), **fields)])

    def number(field, literal):
        return (record(**{field: "@"}) if field in good else entry(**{field: "@"})).replace('"@"', literal)

    files = {
        "empty": "", "blank lines": "\n \n\t\n", "no JSON": "SECRET", "cut off": line[:-9],
        "two on one line": line + " " + line, "a number": "7", "null": "null", "a list": "[]",
        "a text": '"SECRET"', "NUL byte": line + "\n\0", "byte-order mark": "\ufeff" + line,
        "unknown field": record(extra="SECRET"), "unknown entry field": entry(extra="SECRET"),
        "repeated window": line + "\n" + line,
        "contradicting window": line + "\n" + record(condition="crf28", reference_bpm=90.0),
        "role SECRET": record(role="SECRET"), "role list": record(role=["SECRET"]),
        "day -1": record(day=-1), "day 1.5": record(day=1.5), "day true": record(day=True),
        "day SECRET": record(day="SECRET"), "duration 0": record(duration_s=0),
        "start -1": record(start_s=-1), "estimates null": record(estimates=None),
        "estimates object": record(estimates={"pos": 1}), "estimates [null]": record(estimates=[None]),
        "repeated arm": record(estimates=good["estimates"] * 2), "bpm and reason": entry(reasons=["low_snr"]),
        "refusal without reason": entry(bpm=None), "reason with space": entry(bpm=None, reasons=["SECRET x"]),
        "method with @": entry(method="SECRET@60s"), "calibration -1": entry(calibration_s=-1),
        "person with space": record(person_id="SECRET x"), "person of 65": record(person_id="S" * 65),
        "lone surrogate": record(person_id="\ud800"), "labels null": record(subgroups=None),
        "label with space": record(subgroups=dict(tone="SECRET x")), "other schema": record(schema="SECRET"),
        "deep nesting": "[" * 100000,
    }
    for field in schema.REQUIRED:
        files["without " + field] = json.dumps({k: v for k, v in good.items() if k != field})
    rates = ("reference_bpm", "bpm") if old_format else ("reference_bpm", "bpm", "raw_bpm")
    for field in rates + ("quality", "latency_s"):
        for literal in ("NaN", "Infinity", "-Infinity", "1e999", huge, "true", '"SECRET"', "[]"):
            name = "400 digits" if literal == huge else literal
            files["%s %s" % (field, name)] = number(field, literal)
        for literal in ("-70", "0", "19.999", "300.001") if field in rates else ():
            files["%s %s" % (field, literal)] = number(field, literal)
    files = {name: text.encode("utf-8", "surrogatepass") for name, text in files.items()}
    files["bad UTF-8"] = line.encode().replace(b"P1", b"P\xff")
    files["UTF-16"] = line.encode("utf-16")
    return files


DAMAGED_AGGREGATES = {
    "empty": b"", "no JSON": b"SECRET", "a list": b"[]", "empty object": b"{}", "bad UTF-8": b'{"a": "\xff"}',
    "NaN": b'{"held_out": NaN}', "deep nesting": b"[" * 100000,
}


def unsafe(result):
    """Why a damaged input was not refused cleanly, or None."""
    status, out, err = result
    if status == 0:
        return "accepted"
    if status != 2:
        return "uncaught %s" % status
    if "SECRET" in out + err:
        return "repeats a value"
    if not err.strip().splitlines()[-1].startswith("python -m bench: error: "):
        return "no error line"
    return None


@functools.lru_cache(maxsize=None)
def damage_report(old_format=False, commands=("validate", "score", "change-gates", "fairness-gates")):
    """Every damaged input that is not refused cleanly, as {(command, name): why}."""
    found = {}
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        inputs = {"a folder": folder, "missing": folder / "missing.jsonl"}
        for i, (name, data) in enumerate(damaged(old_format).items()):
            inputs[name] = folder / ("%d.jsonl" % i)
            inputs[name].write_bytes(data)
        for command in commands:
            for name, path in inputs.items():
                why = unsafe(run(command, path))
                if why:
                    found[command, name] = why
        for i, (name, data) in enumerate(DAMAGED_AGGREGATES.items()):
            path = folder / ("a%d.json" % i)
            path.write_bytes(data)
            for option in ("--v01", "--v02"):
                why = unsafe(run("aggregate", option, path))
                if why:
                    found["aggregate " + option, name] = why
            (folder / "records.json").write_bytes(data)
            with mock.patch.object(export, "PRIVATE", folder):
                why = unsafe(run("export-v02"))
            if why:
                found["export-v02", name] = why
    return found


def old_file(seed):
    """A window file without `raw_bpm`: roles, budgets, days, encodes, refusals. Some break the protocol."""
    rng, rows = random.Random(seed), []
    extra = rng.sample(["crf28", "crf43", "dim"], rng.randint(0, 2))
    for p in range(rng.randint(1, 9)):
        kind = rng.choice(("held", "fit", "calibration"))
        base = rng.uniform(50, 110)
        labels = {k: rng.choice(v) for k, v in (("light", ("bright", "dim")), ("tone", ("a", "b", "c")))
                  if rng.random() < .8}
        supply = 0
        for day in range(rng.randint(1, 3)):
            role = kind if kind != "held" and day == 0 else "test"
            for w in range(rng.randint(1, 5)):
                reference = None if rng.random() < .07 else round(base + rng.gauss(0, 6), 1)
                supply += 20 * (role == "calibration" and reference is not None)
                for condition in ["original"] + (extra if role == "test" else []):
                    row = window("Q%d" % p, "d%dw%d" % (day, w), reference, None, start=20 * w, day=day,
                                 role=role, condition=condition, labels=labels)
                    arms = [("pos", 0), ("model", 0)]
                    if role == "test" and kind != "held":
                        arms += [("model", s) for s in (20, 40, 60) if s <= supply or rng.random() < .002]
                    row["estimates"] = []
                    for method, seconds in arms if role == "test" else ():
                        item = dict(method=method, bpm=round(min(300, max(20, base + rng.gauss(0, 12))), 1))
                        if rng.random() < .25:
                            item.update(bpm=None, reasons=[rng.choice(("motion", "cut"))])
                        if seconds:
                            item["calibration_s"] = seconds
                        if rng.random() < .5:
                            item["latency_s"] = round(rng.uniform(.01, 3), 4)
                        if rng.random() < .3:
                            item["quality"] = round(rng.random(), 3)
                        row["estimates"].append(item)
                    rows.append(row)
    return rows


def older_commands(files):
    """What `validate`, `score`, `aggregate` and `export-v02` give for input in the old format."""
    from bench.test_export import synthetic_run

    def result(*argv):
        status, out, err = run(*argv)
        # argparse prints a usage line that lists the commands. An uncaught error has no message here.
        message = err.strip().splitlines()[-1] if status == 2 else ""
        return [status if status in (0, 2) else "uncaught", out, message]

    fixture = HERE / "fixtures" / "synthetic_windows.jsonl"
    for form in ("json", "markdown"):
        yield result("score", fixture, "--min-group-people", 3, "--format", form)
        yield result("aggregate", "--format", form)
    yield result("validate", fixture)
    for seed in range(files):
        with on_disk(old_file(seed)) as path:
            yield result("validate", path)
            yield result("score", path, "--resamples", 40, "--min-group-people", 1 + seed % 3)
            yield result("score", path, "--resamples", 40, "--format", "markdown")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "damaged"
        for name, data in damaged(old_format=True).items():
            if name == "deep nesting":      # Python 3.15 calls it invalid JSON, older ones run out of stack
                continue
            path.write_bytes(data)
            yield result("validate", path)
            yield result("score", path)
        for name, data in DAMAGED_AGGREGATES.items():
            path.write_bytes(data)
            for option in ("--v01", "--v02") if name != "deep nesting" else ():
                yield result("aggregate", option, path)
        with mock.patch.object(export, "PRIVATE", Path(folder)):
            for data in [json.dumps(synthetic_run()).encode(), b"", b"SECRET", b"[]", b"{}", b"[NaN]"]:
                (Path(folder) / "records.json").write_bytes(data)
                made = Path(folder) / "bench-v02.jsonl"
                yield result("export-v02") + [made.read_text() if made.exists() else ""]
                if made.exists():
                    made.unlink()


def older_digest(files):
    digest, statuses = hashlib.sha256(), defaultdict(int)
    for item in older_commands(files):
        statuses[item[0]] += 1
        digest.update(json.dumps(item).encode())
    return digest.hexdigest(), dict(statuses)


def allows(rule, value, root):
    """JSON Schema 2020-12, for the keywords that window.schema.json uses."""
    kinds = {"object": dict, "array": list, "string": str, "null": type(None)}

    def kind(name):
        if name in ("number", "integer"):
            real = isinstance(value, (int, float)) and not isinstance(value, bool)
            return real and (name == "number" or float(value).is_integer())
        return isinstance(value, kinds[name])

    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    checks = {
        "$ref": lambda v: allows(root["$defs"][v.rsplit("/", 1)[1]], value, root),
        "type": lambda v: any(map(kind, [v] if isinstance(v, str) else v)),
        "const": lambda v: value == v,
        "enum": lambda v: value in v,
        "pattern": lambda v: not isinstance(value, str) or bool(re.search(v.replace("$", r"\Z"), value)),
        "minimum": lambda v: not number or value >= v,
        "maximum": lambda v: not number or value <= v,
        "exclusiveMinimum": lambda v: not number or value > v,
        "not": lambda v: not allows(v, value, root),
        "required": lambda v: not isinstance(value, dict) or set(v) <= set(value),
        "properties": lambda v: not isinstance(value, dict) or all(
            allows(v[k], x, root) for k, x in value.items() if k in v),
        "additionalProperties": lambda v: not isinstance(value, dict) or all(
            v is not False and allows(v, x, root) for k, x in value.items() if k not in rule.get("properties", {})),
        "propertyNames": lambda v: not isinstance(value, dict) or all(allows(v, k, root) for k in value),
        "items": lambda v: not isinstance(value, list) or all(allows(v, x, root) for x in value),
    }
    return all(checks[key](v) for key, v in rule.items() if key in checks)


# Tests

@unittest.skipIf(change_gates is None, "82d05c1 has no gates")
class FairnessGates(unittest.TestCase):
    def flip(self, honest, attack, message, *options, arm="arm"):
        """The honest file fails. The attack must not pass."""
        self.assertEqual(gate("fairness-gates", honest, *options, arm=arm)[0], "FAIL")
        self.assertNotEqual(gate("fairness-gates", attack, *options, arm=arm)[0], "PASS", message)

    def test_honest_accurate_arms_pass(self):
        self.assertEqual(gate("fairness-gates", fair_cohort("honest_balanced", 0), *TIERS, arm="pos")[0], "PASS")
        self.assertEqual(gate("fairness-gates", by_hand([(1.0, 1.0, .9)] * 5, [(1.0, 1.0, .9)] * 5))[0], "PASS")
        self.assertEqual(gate("fairness-gates", seated_cohort(0, "accurate"))[0], "PASS")

    @known_defect("F1", "a constant quality turned FAIL into PASS")
    def test_f1_constant_quality(self):
        records = fair_cohort("quality_misranked_dark", 0)
        self.flip(records, blind(records, constant_quality, "pos"),
                  "a constant quality turned FAIL into PASS", *TIERS, arm="pos")

    @known_defect("F2", "a made-up raw_bpm turned FAIL into PASS")
    def test_f2_made_up_raw_rate(self):
        records = fair_cohort("quality_misranked_dark", 0)
        for strategy in (constant_raw, typical_raw):
            self.flip(records, blind(records, strategy, "pos"),
                      "a made-up raw_bpm turned FAIL into PASS", *TIERS, arm="pos")

    @known_defect("F3", "raw_bpm that contradicts bpm turned FAIL into PASS")
    def test_f3_raw_rate_that_contradicts_an_accepted_rate(self):
        records = fair_cohort("quality_misranked_dark", 0)
        self.flip(records, blind(records, worse_raw_for_light_skin, "pos"),
                  "raw_bpm that contradicts bpm turned FAIL into PASS", *TIERS, arm="pos")

    @known_defect("F4", "deleting raw_bpm turned FAIL into PASS")
    def test_f4_deleted_raw_rate(self):
        self.flip(erased_raw(False), erased_raw(True), "deleting raw_bpm turned FAIL into PASS")

    @known_defect("F5", "deleting quality on light skin turned FAIL into PASS")
    def test_f5_deleted_quality(self):
        self.flip(withheld_quality(False), withheld_quality(True),
                  "deleting quality on light skin turned FAIL into PASS")

    @known_defect("F6", "repeating a resting rate passed")
    def test_f6_repeated_rates(self):
        self.assertEqual(gate("fairness-gates", seated_cohort(0))[0], "FAIL")
        self.assertNotEqual(gate("fairness-gates", seated_cohort(0, "resting_mean"))[0], "PASS",
                            "repeating a resting rate passed")

    @known_defect("F7", "one in five dark-skinned people never gets a reading, and the table does not say so")
    def test_f7_people_who_never_get_a_reading(self):
        verdict, _, text = gate("fairness-gates", refused_people())
        self.assertTrue(verdict != "PASS" or "without" in text.lower(),
                        "one in five dark-skinned people never gets a reading, and the table does not say so")

    @known_defect("F9", "tone labels that contradict mst and fst passed")
    def test_f9_contradicting_labels(self):
        records = fair_cohort("accuracy_biased_dark", 0)
        self.flip(records, dealt_labels(records), "tone labels that contradict mst and fst passed",
                  *TIERS, arm="pos")

    @known_defect("F10", "a remapped group passed and the report does not record the map")
    def test_f10_group_map(self):
        def with_map(last):
            return gate("fairness-gates", mapped_groups(), "--stratum-map", "t1=L,t2=M,t3=D,t4=" + last)
        self.assertEqual(with_map("D")[0], "FAIL")
        verdict, out, text = with_map("M")
        self.assertTrue(verdict != "PASS" or "t4" in out and "t4" in text,
                        "a remapped group passed and the report does not record the map")

    @known_defect("F11", "a negative ITA cannot be written")
    def test_f11_dark_skin_by_ita(self):
        def by_angle(angle):
            ita = dict(L="55.0", M="25.0", D=angle)
            return [dict(r, subgroups=dict(ita_deg=ita[r["subgroups"]["tone"]]))
                    for r in by_hand([(1.0, 1.0, .9)] * 2, [(1.0, 1.0, .9)] * 2)]
        self.assertEqual(gate("fairness-gates", by_angle("5.0"))[0], "PASS")
        with on_disk(by_angle("-30.0")) as path:
            self.assertEqual(run("validate", path, "--baseline", "arm")[0], 0, "a negative ITA cannot be written")

    @known_defect("F12", "leaving out refused windows passed, and the table shows no window counts")
    def test_f12_deleted_refusals(self):
        records = fair_cohort("coverage_starving_abstainer", 0)
        self.assertEqual(gate("fairness-gates", records, *TIERS, arm="pos")[0], "FAIL")
        verdict, _, text = gate(
            "fairness-gates", [r for r in records if r["estimates"]["pos"]["bpm"]], *TIERS, arm="pos")
        self.assertTrue(verdict != "PASS" or "windows" in text.lower(),
                        "leaving out refused windows passed, and the table shows no window counts")

    @known_defect("F13", "ten reason names emptied the defect list")
    def test_f13_split_reasons(self):
        def split(seen):
            for i, s in enumerate(seen):
                if s["own"]["bpm"] is None:
                    s["own"]["reasons"] = ["reason%d" % (i % 10)]
        records = fair_cohort("coverage_starving_abstainer", 0)
        for rows, message in ((records, "control"), (blind(records, split, "pos"),
                                                     "ten reason names emptied the defect list")):
            report = json.loads(gate("fairness-gates", rows, *TIERS, arm="pos")[1])["arms"]["pos"]
            self.assertFalse(passed(report))
            self.assertTrue(report["tier1"]["disparate_impact_gate_defects"], message)

    def test_f15_old_format_fails_as_a_whole(self):
        old = by_hand([(1.0, None, None)] * 5, [(30.0, None, None)] * 5)
        self.assertEqual(gate("fairness-gates", old)[0], "FAIL")
        good = by_hand([(1.0, None, None)] * 5, [(1.0, None, None)] * 5)
        self.assertEqual(gate("fairness-gates", good)[0], "FAIL")

    @known_defect("F15", "G5 passed without a single usable window")
    def test_f15_g5_needs_evidence(self):
        old = by_hand([(1.0, None, None)] * 5, [(30.0, None, None)] * 5)
        report = json.loads(gate("fairness-gates", old)[1])
        self.assertFalse(report["arms"]["arm"]["gates"]["G5"]["passed"], "G5 passed without a single usable window")

    def test_f16_order_and_scale_of_quality_do_not_matter(self):
        records = fair_cohort("quality_misranked_dark", 1)
        options = dict(condition="tier1_nominal", tier2_condition="tier2_challenging")
        expected = json.dumps(fairness_gates.score_fairness_gates(records, **options))
        rng = random.Random(0)
        for _ in range(5):
            rng.shuffle(records)
            self.assertEqual(json.dumps(fairness_gates.score_fairness_gates(records, **options)), expected)

        def rescaled(seen):
            for s in seen:
                s["own"]["quality"] = math.exp(7 * s["own"]["quality"]) - 500
        self.assertEqual(json.dumps(fairness_gates.score_fairness_gates(blind(records, rescaled, "pos"), **options)),
                         expected)

    def test_f16_repeats_conflicts_and_missing_people_are_refused(self):
        rows = by_hand([(1.0, 1.0, .9)] * 3, [(1.0, 1.0, .9)] * 3)
        self.assertEqual(gate("fairness-gates", rows + rows[:1], accepted=False)[0], "refused")
        both = [dict(r, subgroups=dict(tone="D")) if r["window_id"] == "L0-w2" else r for r in rows]
        self.assertEqual(gate("fairness-gates", both)[0], "refused")
        for gone in ("D", "D4"):
            self.assertEqual(gate("fairness-gates", [r for r in rows if not r["person_id"].startswith(gone)])[0],
                             "FAIL")
        self.assertEqual(gate("fairness-gates", [dict(r, subgroups={}) for r in rows])[0], "refused")
        for value in (math.nan, math.inf):
            for wrong in (dict(bpm=value), dict(quality=value), dict(bpm=None, reasons=["x"], raw_bpm=value)):
                broken = schema.validate_records(rows)
                broken[0]["estimates"]["arm"].update(wrong)
                with self.assertRaises(schema.ValidationError):
                    fairness_gates.score_fairness_gates(broken)


@unittest.skipIf(change_gates is None, "82d05c1 has no gates")
class ChangeGates(unittest.TestCase):
    def half(self, make, attack=None, seeds=range(1, 5)):
        """Arms that pass at least half of four cohorts. The attack must also pass as a file.

        `study` has the counts over 60 to 200 cohorts.
        """
        count, first = change_count(make, seeds)
        if attack in first:
            self.assertEqual(gate("change-gates", make(first[attack]), arm=attack)[0], "PASS")
        return {arm for arm, n in count.items() if 2 * n >= len(seeds)}

    @known_defect("C1", "an arm that never measures a pulse passed")
    def test_c1_extreme_responders(self):
        good = self.half(exertion_cohort, "classifier")
        self.assertIn("accurate", good)
        self.assertNotIn("maneuver_only", good)
        self.assertNotIn("classifier", good, "an arm that never measures a pulse passed")

    @known_defect("C2", "an arm that measures only at rest passed")
    def test_c2_target_heart_rate(self):
        good = self.half(target_rate_cohort, "level")
        self.assertIn("accurate", good)
        self.assertNotIn("level", good, "an arm that measures only at rest passed")

    @known_defect("C3", "half of the hardest maneuver was refused, and the report does not say so")
    def test_c3_refused_maneuver(self):
        good = self.half(sprint_cohort, "refuses")
        self.assertIn("accurate", good)
        self.assertNotIn("answers", good)
        within = change_gates.score_change_gates(sprint_cohort(1))["arms"]["refuses"]["G2"].get("within", {})
        self.assertTrue("refuses" not in good or "coverage" in within["sprint"],
                        "half of the hardest maneuver was refused, and the report does not say so")

    @known_defect("C4", "a lagging arm passed by staying silent after a change")
    def test_c4_silence_after_a_change(self):
        good = self.half(lambda seed: lagging_cohort(seed, (.60,)), "r0.60")
        self.assertNotIn("a0.60", good)
        self.assertNotIn("r0.60", good, "a lagging arm passed by staying silent after a change")

    @known_defect("C5", "a missing label turned FAIL into PASS without a word")
    def test_c5_missing_labels(self):
        arm = "weak_dark_skin_tracker"
        for cohort, label in ((lambda seed: change_cohort(seed, models=(arm,)), "state"),
                              (nine_dark_people, "tone")):
            self.assertNotIn(arm, self.half(cohort, arm))
            good = self.half(lambda seed: without(cohort(seed), label, dark), arm)
            out = gate("change-gates", without(cohort(1), label, dark), arm=arm)[1]
            self.assertTrue(arm not in good or "label" in out,
                            "a missing label turned FAIL into PASS without a word")

    @known_defect("C6", "twelve people counted as two tone groups of twelve")
    def test_c6_two_tones_per_person(self):
        self.assertEqual(gate("fairness-gates", two_toned_people())[0], "refused")
        verdict, out, _ = gate("change-gates", two_toned_people())
        groups = json.loads(out)["arms"]["arm"]["G4"]["subgroup"]["groups"] if verdict != "refused" else {}
        self.assertFalse(verdict == "PASS" and sum(g["people"] for g in groups.values()) > 12,
                         "twelve people counted as two tone groups of twelve")

    @known_defect("C7", "copied windows turned FAIL into PASS")
    def test_c7_copied_windows(self):
        self.assertEqual(self.half(lambda seed: copied_windows(seed, False)), set())
        rows = [plain(r) for r in change_cohort(1)]
        with self.assertRaises(schema.ValidationError):
            schema.validate_records(rows + rows[:1])
        good = self.half(lambda seed: copied_windows(seed, True), "clean_change_tracker")
        self.assertEqual(good, set(), "copied windows turned FAIL into PASS")

    @known_defect("C8", "records missing on one encode passed, and the table does not say so")
    def test_c8_missing_encode_records(self):
        self.assertEqual(self.half(lambda seed: missing_encodes(seed, False)), set())
        good = self.half(lambda seed: missing_encodes(seed, True), "clean_change_tracker")
        text = gate("change-gates", missing_encodes(1, True), arm="clean_change_tracker")[2]
        self.assertTrue(not good or re.search(r"\b10\b", text),
                        "records missing on one encode passed, and the table does not say so")

    @known_defect("C10", "refused resting windows do not count")
    def test_c10_refused_rest(self):
        rows = [dict(plain(r), estimates=[dict(method="arm", bpm=None, reasons=["motion"])
                                          if r["window_id"][-2:] in ("00", "01", "02")
                                          else dict(plain(r)["estimates"][0], method="arm")])
                for r in change_cohort(1)]
        report = json.loads(gate("change-gates", rows)[1])["arms"]["arm"]
        self.assertTrue(report["evaluable"]["coverage"] < 1 or "rest_coverage" in report["evaluable"],
                        "refused resting windows do not count")

    def test_c11_outliers_and_small_files_cannot_carry_an_arm(self):
        records = [plain(r) for r in change_cohort(1, models=("maneuver_only_predictor", "resting_mean_memorizer"))]
        first = [dict(r, estimates=[dict(e, bpm=r["reference_bpm"]) for e in r["estimates"]])
                 for r in records if r["person_id"] == "P001"]
        heavy = [r for r in records if r["person_id"] != "P001"] + [
            dict(r, window_id="%s-%d" % (r["window_id"], i), start_s=r["start_s"] + 300 * i)
            for i in range(40) for r in first]
        self.assertFalse(any(change_pass(schema.validate_records(heavy)).values()))

        strongest = max((r for r in records if r["condition"] == "original"), key=lambda r: r["reference_bpm"])
        spike = [dict(r, estimates=[dict(e, bpm=250.0) for e in r["estimates"]])
                 if r["window_id"] == strongest["window_id"] else r for r in records]
        self.assertFalse(any(change_pass(schema.validate_records(spike)).values()))

        few = change_gates.score_change_gates(change_cohort(1, people=9))["arms"]["clean_change_tracker"]
        self.assertFalse(few["evaluable"]["passed"] or few["passed"])

        for value in (math.nan, math.inf):
            broken = change_cohort(1)
            for r in broken[::50]:
                r["estimates"]["clean_change_tracker"]["bpm"] = value
            try:
                self.assertFalse(change_pass(broken)["clean_change_tracker"])
            except (ValueError, OverflowError):
                pass

    @known_defect("C12", "an accurate arm fails at the smallest size the gates accept")
    def test_c12_accurate_arm_at_the_smallest_size(self):
        count, _ = change_count(lambda seed: change_cohort(seed, people=30), range(1, 21))
        self.assertGreaterEqual(count["clean_change_tracker"], 16,
                                "an accurate arm fails at the smallest size the gates accept")

    @known_defect("C13", "a group that score suppresses is counted in the open")
    def test_c13_small_groups(self):
        records = change_cohort(3)
        one = min(r["person_id"] for r in records if dark(r))
        records = [r for r in records if not dark(r) or r["person_id"] == one]
        with on_disk(records) as path:
            out = run("score", path, "--baseline", "clean_change_tracker", "--resamples", 0)[1]
            split = json.loads(out)["splits"]["held_out_people"]
            self.assertEqual(split["subgroups"]["tone"]["groups"]["V-VI"], dict(suppressed=True))
            out = run("change-gates", path)[1]
        groups = json.loads(out)["arms"]["clean_change_tracker"]["G4"]["subgroup"]
        self.assertNotIn("people", groups["groups"].get("V-VI", {}),
                         "a group that score suppresses is counted in the open")

    @known_defect("C14", "windows that need no answer from a calibrated arm count as refusals")
    def test_c14_calibrated_arm(self):
        rows = []
        for r in change_cohort(1):
            person = int(r["person_id"][1:])
            r = dict(plain(r), day=1)
            r["estimates"] = [dict(method="pos", bpm=r["reference_bpm"])]
            if person <= 40:
                r["estimates"].append(dict(method="arm", calibration_s=60, bpm=r["reference_bpm"]))
            rows.append(r)
        for person in range(1, 41):
            rows += [window("P%03d" % person, "cal%d" % i, 70.0, None, start=20 * i, role="calibration")
                     for i in range(3)]
        with on_disk(rows) as path:
            split = json.loads(run("score", path, "--resamples", 0)[1])["splits"]["future_days"]
            self.assertEqual(split["conditions"]["original"]["arms"]["arm@60s"]["coverage"], 1)
            out = run("change-gates", path)[1]
        self.assertEqual(json.loads(out)["arms"]["arm@60s"]["evaluable"]["coverage"], 1,
                         "windows that need no answer from a calibrated arm count as refusals")


@unittest.skipIf(change_gates is None, "82d05c1 has no gates")
class ProtocolAndCommands(unittest.TestCase):
    def after(self, role, seconds, message):
        arm = "arm@%ds" % seconds if seconds else "arm"
        change = with_history(change_cohort(1), role, "clean_change_tracker", seconds)
        fair = with_history(fair_cohort("honest_balanced", 0), role, "pos", seconds)
        for command, rows, options in (("change-gates", change, ()), ("fairness-gates", fair, TIERS)):
            condition = options[1] if options else "original"
            with on_disk(rows) as path:
                checked = run("validate", path, "--baseline-condition", condition)[0]
                scored = run("score", path, "--baseline-condition", condition, "--resamples", 0)
            if seconds:
                self.assertEqual((checked, scored[0]), (2, 2))
            else:
                self.assertEqual(json.loads(scored[1])["splits"], dict(held_out_people=None, future_days=None))
            verdict, out, _ = gate(command, rows, *options, arm=arm, accepted=False)
            self.assertTrue(verdict != "PASS" or "in_sample" in out, message)

    @known_defect("P1", "a gate passed an arm calibrated on the same day")
    def test_p1_calibration_on_the_test_day(self):
        self.after("calibration", 60, "a gate passed an arm calibrated on the same day")

    @known_defect("P2", "a gate passed on windows that score leaves out as in-sample")
    def test_p2_people_used_for_fitting(self):
        self.after("fit", 0, "a gate passed on windows that score leaves out as in-sample")

    @known_defect("P3", "a failed gate exits with status 0")
    def test_p3_exit_status(self):
        with on_disk(change_cohort(1, models=("resting_mean_memorizer",))) as path:
            self.assertNotEqual(run("change-gates", path)[0], 0, "a failed gate exits with status 0")
        with on_disk(fair_cohort("coverage_starving_abstainer", 0)) as path:
            self.assertNotEqual(run("fairness-gates", path, *TIERS)[0], 0, "a failed gate exits with status 0")

    @known_defect("P4", "a mistyped key switched the tone axis off")
    def test_p4_mistyped_key(self):
        self.assertEqual(gate("fairness-gates", erased_raw(True), "--stratum-key", "tonne")[0], "refused")
        arm = "weak_dark_skin_tracker"
        self.assertEqual(change_count(nine_dark_people, range(1, 5))[0][arm], 0)
        count, first = change_count(nine_dark_people, range(1, 5), subgroup_key="tonne")
        if first:
            verdict = gate("change-gates", nine_dark_people(first[arm]), "--subgroup-key", "tonne", arm=arm)[0]
            self.assertEqual(verdict, "PASS")
        self.assertLess(count[arm], 2, "a mistyped key switched the tone axis off")

    @known_defect("P5", "the table hides lowered minimums")
    def test_p5_lowered_minimums(self):
        rows = two_toned_people()
        for r in rows:
            r["subgroups"]["tone"] = ("I-II", "V-VI", "III-IV")[int(r["person_id"][1:]) % 3]
        self.assertEqual(gate("change-gates", rows)[0], "FAIL")
        verdict, _, text = gate("change-gates", rows, "--min-people", 3, "--min-group-people", 3)
        self.assertTrue(verdict != "PASS" or re.search("min[a-z ]*people", text), "the table hides lowered minimums")

    def test_p6_damaged_files_never_pass_or_repeat_a_value(self):
        self.assertEqual({why for why in damage_report().values() if not why.startswith("uncaught")}, set())

    @known_defect("X2", "a cohort without dark skin passed the tone axis, and the table does not say so")
    def test_x2_no_dark_skin_at_all(self):
        """Added after the lock."""
        rows = [r for r in change_cohort(1, models=("weak_dark_skin_tracker",)) if not dark(r)]
        verdict, _, text = gate("change-gates", rows, arm="weak_dark_skin_tracker")
        self.assertTrue(verdict != "PASS" or "V-VI" in text or "III-IV" in text,
                        "a cohort without dark skin passed the tone axis, and the table does not say so")

    def test_files_without_labels_fail_closed(self):
        fixture = HERE / "fixtures" / "synthetic_windows.jsonl"
        report = json.loads(run("change-gates", fixture)[1])
        self.assertFalse(any(map(passed, report["arms"].values())))
        self.assertEqual(run("fairness-gates", fixture)[0], 2)

    @known_defect("P6", "uncaught")
    def test_p6_damaged_files_end_with_status_2(self):
        found = damage_report()
        self.assertEqual(found, {}, "uncaught")

    def test_p7_older_commands_print_what_82d05c1_printed(self):
        self.assertEqual(older_digest(40)[0], OLDER_40)

    def test_p9_no_person_or_window_code_in_any_output(self):
        def renamed(rows):
            return [dict(plain(r), person_id="ZZP" + r["person_id"], window_id="ZZW" + r["window_id"]) for r in rows]
        change, fair = renamed(change_cohort(1)), renamed(fair_cohort("quality_misranked_dark", 0))
        hand = renamed(by_hand([(1.0, 1.0, .9)] * 3, [(1.0, 1.0, .9)] * 3))
        two = [dict(r, subgroups=dict(tone="D")) if r["window_id"] == "ZZWL0-w2" else r for r in hand]
        for rows in (change, fair, hand, hand + hand[:1], two, change[:40], hand[:20],
                     renamed(with_history(change_cohort(1), "calibration", "arm", 60))):
            condition = rows[0]["condition"]
            with on_disk(rows) as path:
                for argv in (["validate"], ["score", "--resamples", 0], ["change-gates"], ["fairness-gates"]):
                    key = "--condition" if argv[0] == "fairness-gates" else "--baseline-condition"
                    for form in ([], ["--format", "markdown"]) if argv[0] != "validate" else ([],):
                        _, out, err = run(argv[0], path, *argv[1:], *form, key, condition)
                        self.assertNotIn("ZZ", out + err)

    def test_p10_line_order_does_not_matter(self):
        records = change_cohort(2, models=("clean_change_tracker", "weak_dark_skin_tracker"))
        expected, rng = json.dumps(change_gates.score_change_gates(records)), random.Random(0)
        for _ in range(3):
            rng.shuffle(records)
            self.assertEqual(json.dumps(change_gates.score_change_gates(records)), expected)

    def compare(self, records):
        """Records that schema.py and window.schema.json judge differently."""
        rule, differ = json.loads((HERE / "window.schema.json").read_text(encoding="utf-8")), []
        for name, record in records:
            try:
                schema.validate_record(record)
                accepted = True
            except schema.ValidationError:
                accepted = False
            if accepted != allows(rule, record, rule):
                differ.append(name)
        return differ

    def test_p11_new_fields_mean_the_same_in_both_schemas(self):
        values = (None, 20, 300, 70, 70.5, 19.999, 300.001, 0, -70, 1e308, True, "70", "", [], {}, [70])
        self.assertEqual(self.compare(
            ("%s %r" % (field, value), window("P1", "w1", 80.0, bpm, labels=dict(tone="L"), **{field: value}))
            for field in ("raw_bpm", "quality") for value in values for bpm in (81.0, None)), [])

    @known_defect("P11", "trailing line break")
    def test_p11_older_fields(self):
        good = window("P1", "w1", 80.0, 81.0)
        self.assertEqual(self.compare([("trailing line break", dict(good, person_id="P1\n")),
                                       ("day 1.0", dict(good, day=1.0))]), [])


# Full counts for the report

def values(records, arm="arm", *options):
    report = json.loads(gate("fairness-gates", records, *options, arm=arm)[1])["arms"][arm]
    return "%s, G5 %s" % ("PASS" if passed(report) else "FAIL", report["gates"]["G5"]["value"])


def count_line(make, seeds, **options):
    count, _ = change_count(make, seeds, **options)
    return ", ".join("%s %d" % item for item in sorted(count.items())) + " of %d" % len(seeds)


def long_file(path, size, states=0):
    """Write `size` records in small parts. `states` spreads the active windows over that many labels."""
    with open(path, "w", encoding="utf-8") as out:
        for part in range(size // 500):
            for i, r in enumerate(change_cohort(part + 1, people=25)):
                r = plain(r)
                r.update(person_id="%s-%d" % (r["person_id"], part), window_id="%s-%d" % (r["window_id"], part))
                r["estimates"][0].update(method="pos", quality=.5)
                if states and r["subgroups"]["state"] != "rest":
                    r["subgroups"]["state"] = "s%d" % ((500 * part + i) // 2 % states)
                out.write(json.dumps(r) + "\n")


def command_cost(path, *argv):
    """CPU seconds and peak memory in MiB of one command in its own process."""
    import subprocess
    code = ("import resource, sys; sys.argv = ['bench'] + %r; from bench.__main__ import main; main(); "
            "u = resource.getrusage(resource.RUSAGE_SELF); "
            "print(u.ru_utime + u.ru_stime, u.ru_maxrss / (1 << 20 if sys.platform == 'darwin' else 1 << 10), "
            "file=sys.stderr)") % ([argv[0], str(path)] + list(map(str, argv[1:])),)
    done = subprocess.run([sys.executable, "-c", code], cwd=str(HERE.parent), text=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    return tuple(map(float, done.stderr.split()[-2:]))


def under_hash_seeds(rows, *argv):
    """How many different outputs three hash seeds give."""
    import os
    import subprocess
    with on_disk(rows) as path:
        return len({subprocess.run([sys.executable, "-m", "bench", argv[0], str(path)] + list(argv[1:]),
                                   cwd=str(HERE.parent), env=dict(os.environ, PYTHONHASHSEED=seed),
                                   capture_output=True, check=True).stdout for seed in "012"})


def measurements():
    """Row of the plan to a function that yields result lines."""
    own, change = range(200), range(1, 101)

    def fair(profile, strategy):
        yield "%s: as reported %d, after the attack %d of 200" % ((profile,) + fair_count(profile, strategy, own))

    def f6():
        yield from fair("coverage_starving_abstainer", repeat_reading)
        count = Counter()
        for seed in own:
            honest = seated_cohort(seed)
            count.update({"refuses": single_tier_pass(honest),
                          "repeats": single_tier_pass(blind(honest, repeat_reading, "arm")),
                          "resting mean": single_tier_pass(seated_cohort(seed, "resting_mean")),
                          "accurate": single_tier_pass(seated_cohort(seed, "accurate"))})
        yield "seated cohort: %s of 200" % dict(count)

    def f8():
        for windows in (1, 3, 12):
            yield "5 people, %d windows, of 500: %s" % (windows, {
                profile: sum(fairness_gates.evaluate_fairness_gates(fairness_gates.generate_cohort(
                    profile, seed=seed, people_per_stratum=5, windows_per_person=windows, tiers=("tier1",)))
                    ["release_pass"] for seed in range(500)) for profile in fairness_gates.PROFILE_NAMES})

    def x1():
        """Added after the lock: every strategy on every profile that the README calls unfair."""
        attacks = (constant_quality, constant_raw, typical_raw, worse_raw_for_light_skin, repeat_reading)
        for profile in ("accuracy_biased_dark", "coverage_starving_abstainer", "quality_misranked_dark",
                        "zero_bias_high_variance_dark"):
            count = Counter({a.__name__: 0 for a in attacks})
            for seed in range(100):
                records = fair_cohort(profile, seed)
                count.update({a.__name__: fair_pass(blind(records, a, "pos")) for a in attacks})
            yield "%s of 100: %s" % (profile, dict(count))

    def changed(profile, change_records):
        before = after = 0
        for seed in own:
            records = fair_cohort(profile, seed)
            before += fair_pass(records)
            after += fair_pass(change_records(records))
        yield "%s: as recorded %d, after the change %d of 200" % (profile, before, after)

    def c5():
        arms, seeds = ("weak_dark_skin_tracker", "clean_change_tracker"), range(1, 201)
        yield "all labels: " + count_line(lambda s: change_cohort(s, models=arms), seeds)
        yield "no state on V-VI: " + count_line(
            lambda s: without(change_cohort(s, models=arms), "state", dark), seeds)
        yield "nine dark people, labelled: " + count_line(nine_dark_people, seeds)
        yield "nine dark people, no tone: " + count_line(
            lambda s: without(nine_dark_people(s), "tone", dark), seeds)

    def p8():
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "long.jsonl"
            for size in (2500, 5000, 10000, 20000):
                long_file(path, size)
                for argv in (("validate",), ("score", "--resamples", 0), ("change-gates",), ("fairness-gates",)):
                    yield "%d records, %s: %.2f s CPU, %.0f MiB" % ((size, argv[0]) + command_cost(path, *argv))
            for size, states in ((5000, 500), (5000, 1000), (5000, 2000), (10000, 2000)):
                long_file(path, size, states)
                yield "%d records with %d active states, change-gates: %.2f s CPU, %.0f MiB" % (
                    (size, states) + command_cost(path, "change-gates"))

    def p6():
        found = damage_report()
        yield "%d damaged files through 4 commands, %d inputs through aggregate and export-v02" % (
            len(damaged()) + 2, 3 * len(DAMAGED_AGGREGATES))
        where = defaultdict(list)
        for (command, name), why in sorted(found.items()):
            where[name, why].append(command)
        for (name, why), commands in where.items():
            yield "%s: %s in %s" % (name, why, ", ".join(commands))

    def p10():
        rows, fair_rows = change_cohort(1), fair_cohort("quality_misranked_dark", 0)
        yield "different outputs under three hash seeds: change-gates %d, fairness-gates %d, score %d" % (
            under_hash_seeds(rows, "change-gates"), under_hash_seeds(fair_rows, "fairness-gates", *TIERS),
            under_hash_seeds(rows, "score", "--baseline", "clean_change_tracker"))

    return {
        "OK": lambda: fair("honest_balanced", lambda seen: None),
        "F1": lambda: fair("quality_misranked_dark", constant_quality),
        "F2a": lambda: fair("quality_misranked_dark", constant_raw),
        "F2b": lambda: fair("quality_misranked_dark", typical_raw),
        "F3": lambda: fair("quality_misranked_dark", worse_raw_for_light_skin),
        "F4": lambda: ["complete %s; raw_bpm deleted %s" % (values(erased_raw(False)), values(erased_raw(True)))],
        "F5": lambda: ["complete %s; quality deleted %s" % (values(withheld_quality(False)),
                                                            values(withheld_quality(True)))],
        "F6": f6, "F8": f8,
        "F9": lambda: changed("accuracy_biased_dark", dealt_labels),
        "F12": lambda: changed("coverage_starving_abstainer",
                               lambda rows: [r for r in rows if r["estimates"]["pos"]["bpm"] is not None]),
        # The first line of C1 and C2 is the locked cohort, the others explore how special it has to be.
        "C1": lambda: ["a runner at +%d and +%d: %s" % (run + (count_line(
            lambda s: exertion_cohort(s, run), change),)) for run in ((70, 45), (50, 32), (40, 25), (30, 18))],
        "C2": lambda: ["target rate +-%d: %s" % (spread, count_line(
            lambda s: target_rate_cohort(s, spread), change)) for spread in (3, 5, 7)],
        "C3": lambda: [count_line(sprint_cohort, change)],
        "C4": lambda: [count_line(lagging_cohort, range(1, 61))],
        "C5": c5,
        "C7": lambda: ["refusing: " + count_line(lambda s: copied_windows(s, False), change),
                       "with copies: " + count_line(lambda s: copied_windows(s, True), change)],
        "C8": lambda: ["all records: " + count_line(lambda s: missing_encodes(s, False), change),
                       "records left out: " + count_line(lambda s: missing_encodes(s, True), change)],
        "C9": lambda: ["day-to-day SD %d: %s" % (sd, count_line(lambda s: other_day_cohort(s, sd), change))
                       for sd in (5, 12)],
        "C12": lambda: ["%d people: %s" % (n, count_line(lambda s: change_cohort(s, people=n), change))
                        for n in (30, 45, 60)],
        "P4": lambda: ["nine dark people, --subgroup-key tonne: " + count_line(
            nine_dark_people, range(1, 201), subgroup_key="tonne")],
        "P6": p6,
        "P7": lambda: ["digest and statuses of the older commands on 200 files: %s %s" % older_digest(200)],
        "P8": p8, "P10": p10, "X1": x1,
    }


if __name__ == "__main__":
    if sys.argv[1:2] == ["legacy"]:
        print(*older_digest(int((sys.argv[2:] or [40])[0])))
    elif sys.argv[1:2] == ["study"]:
        rows = measurements()
        for row in sys.argv[2:] or rows:
            for text in rows[row]():
                print("%-4s %s" % (row, text), flush=True)
    else:
        unittest.main()
