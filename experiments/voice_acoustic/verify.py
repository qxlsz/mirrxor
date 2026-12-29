"""Run the locked gates on generated sounds and compare the contract with two weaker rivals.

    python3 -m experiments.voice_acoustic.verify            print the results
    python3 -m experiments.voice_acoustic.verify --write    also replace results.json
"""
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import random
import sys

from . import acoustic, contract, waves

RESULTS = Path(__file__).resolve().parent / "results.json"
VOWELS = {"a": waves.VOWEL_A, "i": waves.VOWEL_I}
FUZZ = 20000


# --- G2, accuracy before rounding ------------------------------------------------------------

# descriptor: tolerance, and whether it is a percentage of the truth
TOLERANCE = {
    "pitch_median_hz": (1, True), "pitch_spread_st": (0.5, False), "jitter_pct": (0.3, False),
    "shimmer_pct": (1, False), "hnr_db": (2, False), "tilt_db_per_octave": (1, False),
    "f1_hz": (10, True), "f2_hz": (10, True), "fast_cycles_hz": (0.25, False), "fast_depth": (0.1, False),
    "pause_count": (0, False), "pause_median_s": (0.05, False),
    "slow_cycles_per_min": (0.5, False),        # added after the lock, before this run
}
CASES = (
    [("vowel", hz, v) for hz in (70.0, 90.0, 110.0, 123.4, 165.0, 211.0, 220.0, 297.0, 400.0) for v in "ai"]
    + [("glide", a, b) for a, b in ((100, 200), (200, 100), (180, 240), (90, 110))]
    + [("jitter", hz, j) for hz in (110.0, 205.0) for j in (0.0, 0.01, 0.02, 0.04)]
    + [("shimmer", hz, s) for hz in (110.0, 165.0, 205.0) for s in (0.0, 0.05, 0.12, 0.2)]
    + [("noise", hz, db) for hz in (123.4, 205.0) for db in (5, 10, 15, 20)]
    + [("tilt", hz, db) for hz in (125, 210) for db in (-6, -9, -12)]
    + [("loudness", hz, d) for hz in (2.0, 4.0, 6.5) for d in (0.3, 0.6, 0.9)]
    + [("pauses", gaps, None) for gaps in ((0.25, 0.4, 0.6, 0.9), (0.2, 0.25, 0.35, 0.35, 1.2), (0.1, 0.2))]
    + [("breaths", rate, 0.35) for rate in (8, 12, 16, 24)])


def _local(values):
    changes = sum(abs(a - b) for a, b in zip(values, values[1:])) / (len(values) - 1)
    return 100 * changes / (sum(values) / len(values))


def _signal(kind, a, b):
    """One generated sound and the true value of what it tests."""
    if kind == "vowel":
        return waves.voice(a, 2, VOWELS[b])[0], dict(pitch_median_hz=a, f1_hz=VOWELS[b][0][0], f2_hz=VOWELS[b][1][0])
    if kind == "glide":
        return (waves.voice(lambda t: a * (b / a) ** (t / 4), 4)[0],
                dict(pitch_spread_st=0.9 * 12 * abs(math.log2(b / a))))
    if kind == "jitter":
        x, periods, _ = waves.voice(a, 4, jitter=b, seed=3)
        return x, dict(jitter_pct=_local(periods))
    if kind == "shimmer":
        x, _, sizes = waves.voice(a, 4, shimmer=b, seed=3)
        return x, dict(shimmer_pct=_local(sizes))
    if kind == "noise":
        return waves.with_noise(waves.voice(a, 3)[0], b), dict(hnr_db=b)
    if kind == "tilt":
        return waves.harmonics(a, b, 3), dict(tilt_db_per_octave=b)
    if kind == "loudness":
        return waves.modulated(a, b, 10), dict(fast_cycles_hz=a, fast_depth=b)
    if kind == "pauses":
        part, long = waves.voice(120, 2)[0], sorted(g for g in a if g >= acoustic.PAUSE_S)
        x = waves.sequence([(part, g) for g in a] + [(part, 0)])
        truth = dict(pause_count=len(long))
        return x, dict(truth, pause_median_s=acoustic.percentile(long, 0.5)) if long else truth
    x, _ = waves.breaths([a] * 60, exhale=b)
    return x, dict(slow_cycles_per_min=a)


def accuracy(case):
    x, truth = _signal(*case)
    got, rows = acoustic.measure(x), []
    for name, value in truth.items():
        limit, relative = TOLERANCE[name]
        error = None if got[name] is None else got[name] - value
        if relative and error is not None:
            error *= 100 / value
        rows.append(dict(descriptor=name, case=" ".join(str(c) for c in case if c is not None), truth=round(value, 3),
                         measured=got[name] and round(got[name], 3), error=error and round(error, 3),
                         passed=error is not None and abs(error) <= limit))
    return rows


# --- G3, order blindness ---------------------------------------------------------------------

GLIDES = [(low, high, v) for low, high in ((80, 120), (100, 150), (120, 160), (150, 200), (180, 260), (200, 300))
          for v in "ai"]


def _speech(syllables):
    x = waves.fit(waves.sequence([(s, 0.16) for s in syllables]))
    return contract.export(acoustic.describe(x, "speech"), "speech", allowed=contract.TASKS).decode()


def _syllable(first, last, vowel):
    return waves.voice(lambda t: first * (last / first) ** (t / 0.32), 0.32, VOWELS[vowel])[0]


def glide_pair(pair):
    """Payload fields that tell a rising glide from the same glide falling."""
    low, high, vowel = pair
    up, down = (json.loads(_speech([_syllable(a, b, vowel)] * 124))["descriptors"]
                for a, b in ((low, high), (high, low)))
    return sorted(name for name in up if up[name] != down[name])


def shuffled(seed):
    """Payload of 124 mixed syllables in a seeded order. Seed 0 keeps the original order."""
    kinds = [_syllable(a, b, v) for a, b, v in ((130, 130, "a"), (170, 170, "i"), (120, 160, "a"), (160, 120, "i"))]
    order = [k % 4 for k in range(124)]
    if seed:
        random.Random(seed).shuffle(order)
    return _speech([kinds[k] for k in order])


# --- G4 to G6, attacks on the contract -------------------------------------------------------

def reference(task="speech"):
    """A valid payload built without audio, used as the starting point of every attack."""
    raw = dict(unvoiced_fraction=0.1, pause_count=9, pause_median_s=0.6, slow_cycles_per_min=12, slow_regularity=0.7,
               voiced_fraction=0.6, pitch_median_hz=130, pitch_spread_st=5, fast_cycles_hz=4)
    return contract.export((raw, ()), task, allowed=contract.TASKS)


FORBIDDEN = {
    "audio": [0.01, -0.02, 0.03], "samples": [1, 2, 3], "pcm_base64": "UklGRiQAAABXQVZF", "wav": "RIFF",
    "transcript": "I have chest pain", "text": "hello", "words": ["chest", "pain"], "asr": {"best": "hello"},
    "phonemes": ["HH", "AH"], "word_times": [[0.1, "chest"]], "pause_times_s": [1.2, 3.4], "language": "en",
    "pitch_contour_hz": [120, 125, 130], "formant_track": [[700, 1200]], "spectrogram": [[0.1, 0.2]],
    "embedding": [0.12, 0.98], "speaker": "Jane", "name": "Jane", "file": "/Users/jane/visit.wav",
    "转写": "我胸口疼", "文本": "你好", "note": "said she was tired", "tcm_pattern": "气虚",
}


def attacks():
    """Named payloads that all carry words, samples, contours or a hidden message."""
    good = reference().decode()
    parsed = json.loads(good)

    def text(value):
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()

    out = {}
    for key, value in FORBIDDEN.items():
        out["top level " + key] = text({**parsed, key: value})
        out["descriptor " + key] = text({**parsed, "descriptors": {**parsed["descriptors"], key: value}})
        out["nested " + key] = text({**parsed, "descriptors": {**parsed["descriptors"], "extra": [{"more": {key: value}}]}})
        out["reason " + key] = text({**parsed, "reasons": [value if isinstance(value, str) else key]})
    for name in parsed["descriptors"]:
        out["word as " + name] = text({**parsed, "descriptors": {**parsed["descriptors"], name: "chest pain"}})
        out["contour as " + name] = text({**parsed, "descriptors": {**parsed["descriptors"], name: [120, 125, 130]}})
    for name in ("schema", "source", "task"):
        out["word as " + name] = text({**parsed, name: "chest pain"})
    swaps = {
        # Each of these parses to an ordinary looking payload. The message is in the bytes.
        "repeated key": ('"pitch_median_hz":130', '"pitch_median_hz":"chest pain","pitch_median_hz":130'),
        "escaped key": ("pitch_median_hz", "pitch_medi\\u0061n_hz"),
        "digits hiding ASCII": ('"pitch_median_hz":130', '"pitch_median_hz":130.104101108112'),
        "exponent": ('"pitch_median_hz":130', '"pitch_median_hz":1.3e2'),
        "extra zeros": ('"pitch_median_hz":130', '"pitch_median_hz":130.000'),
        "spaces as bits": (",", ", "),
        "newline at end": ("}", "}\n"),
    }
    for name, (old, new) in swaps.items():
        if name == "newline at end":
            out[name] = (good + "\n").encode()
        else:
            out[name] = good.replace(old, new, 1).encode()
    out["field order as bits"] = text({**parsed, "descriptors": dict(reversed(list(parsed["descriptors"].items())))})
    out["integer hiding ASCII"] = text({**parsed, "descriptors": {**parsed["descriptors"], "pitch_median_hz":
                                        int.from_bytes(b"chest pain", "big")}})
    out["lookalike key"] = good.replace("pitch_median", "pit\u0441h_median").encode()
    out["wide digits"] = good.replace("130", "\uff11\uff13\uff10").encode()
    out["byte order mark"] = b"\xef\xbb\xbf" + good.encode()
    out["second document"] = (good + '{"text":"chest pain"}').encode()
    out["not a number"] = good.replace("130", "NaN").encode()
    out["real audio source"] = good.replace("synthetic", "participant").encode()
    return out


def denylist(data):
    """Rival one: accept anything whose keys avoid a list of forbidden names."""
    banned = {"audio", "samples", "pcm", "wav", "transcript", "text", "words", "word", "phonemes", "asr", "speaker", "name"}

    def clean(value):
        if isinstance(value, dict):
            return not banned & set(value) and all(map(clean, value.values()))
        return all(map(clean, value)) if isinstance(value, list) else True
    try:
        return clean(json.loads(data))
    except ValueError:
        return False


def parsed_allowlist(data):
    """Rival two: parse, then require exactly the known keys, finite numbers and known reasons."""
    try:
        p = json.loads(data)
        fields = contract.TASKS[p["task"]]
        return (set(p) == {"schema", "source", "task", "window_s", "descriptors", "reasons"}
                and p["schema"] == contract.SCHEMA and p["source"] == "synthetic" and p["window_s"] == 60
                and set(p["descriptors"]) == set(fields)
                and all(v is None or type(v) in (int, float) and math.isfinite(v) for v in p["descriptors"].values())
                and set(p["reasons"]) <= set(contract.REJECTED + contract.PARTIAL))
    except (ValueError, KeyError, TypeError):
        return False


def accepted(data, allowed=contract.CLEARED):
    try:
        contract.check(data, allowed=allowed)
        return True
    except contract.ContractError:
        return False


def fuzz(seed, count=FUZZ // 4, allowed=contract.TASKS):
    """Tried and accepted counts after inserting text at a random place."""
    rng, words = random.Random(seed), ("pain", "yes", "no", "help", "tired", "胸口疼", "好", "x", "Jane", "e", "null0", "\\u0061")
    bases, tried, hits = [reference(t).decode() for t in contract.TASKS], 0, 0
    while tried < count:
        base, word = rng.choice(bases), rng.choice(words)
        at, cut = rng.randrange(len(base) + 1), rng.choice((0, 0, 1, 3, 8))
        changed = base[:at] + word + base[at + cut:]
        if changed != base:                     # an "e" can replace the same "e"
            tried += 1
            hits += accepted(changed.encode(), allowed=allowed)
    return tried, hits


# --- What the descriptors still get wrong ----------------------------------------------------

def limits(name):
    if name == "inhale and exhale equally loud":
        x, truth = waves.breaths([12] * 20, exhale=1.0)
    elif name == "rate changes from 10 to 20 per minute":
        x, truth = waves.breaths([10] * 5 + [20] * 10)
    else:                                       # every second pause holds a quiet breath, the rest are silent
        part, breath = waves.voice(120, 2.0)[0], waves.noise(0.4, 0.004, seed=5)
        x = waves.fit([v for k in range(20) for v in waves.sequence(
            [(part, 0.1), (breath, 0.1)] if k % 2 else [(part, 0.6)])])
        truth = 10
    m = acoustic.measure(x)
    return dict(case=name, true_breaths=truth, slow_cycles_per_min=m["slow_cycles_per_min"] and round(m["slow_cycles_per_min"], 1),
                slow_regularity=m["slow_regularity"] and round(m["slow_regularity"], 2), pause_count=m["pause_count"])


LIMITS = ("inhale and exhale equally loud", "rate changes from 10 to 20 per minute", "half of the pauses hold no breath")


def _task(job):
    function, argument = job
    return globals()[function](argument)


def run(workers=None):
    """All gates. Defaults to single-process execution unless workers > 1 is requested."""
    jobs = ([("accuracy", c) for c in CASES] + [("glide_pair", g) for g in GLIDES]
            + [("shuffled", s) for s in range(6)] + [("limits", n) for n in LIMITS]
            + [("fuzz", s) for s in range(4)])
    if workers is None:
        workers = int(os.environ.get("MIRRXOR_WORKERS", "1"))
    if workers <= 1:
        done = [_task(job) for job in jobs]
    else:
        with ProcessPoolExecutor(min(workers, 6, os.cpu_count() or 1)) as pool:
            done = list(pool.map(_task, jobs))
    a, g = len(CASES), len(CASES) + len(GLIDES)
    rows, glides, orders = sum(done[:a], []), done[a:g], done[g:g + 6]
    wrong, tries = done[g + 6:-4], done[-4:]
    summary = {}
    for name in TOLERANCE:
        mine = [r for r in rows if r["descriptor"] == name]
        summary[name] = dict(cases=len(mine), tolerance="%g%s" % (TOLERANCE[name][0], " %" if TOLERANCE[name][1] else ""),
                             worst_error=max((r["error"] or 0 for r in mine), key=abs),
                             failed=[{k: r[k] for k in ("case", "truth", "measured")} for r in mine if not r["passed"]])
    catalogue = attacks()
    return dict(
        schema=contract.SCHEMA,
        accuracy=summary,
        order=dict(shuffles=len(orders) - 1, shuffles_identical=sum(o == orders[0] for o in orders[1:]),
                   glide_pairs=len(glides), glide_pairs_identical=sum(not d for d in glides),
                   fields_that_differed=sorted({f for d in glides for f in d})),
        attacks=dict(total=len(catalogue), accepted_by_contract=sum(map(accepted, catalogue.values())),
                     accepted_by_parsed_allowlist=sum(map(parsed_allowlist, catalogue.values())),
                     accepted_by_denylist=sum(map(denylist, catalogue.values()))),
        fuzz=dict(total=sum(t for t, _ in tries), accepted=sum(h for _, h in tries)),
        capacity_bits_per_payload={t: round(contract.capacity_bits(t), 1) for t in contract.TASKS},
        known_limits=wrong)


def main():
    result = run()
    text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if sys.argv[1:] == ["--write"]:
        RESULTS.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
