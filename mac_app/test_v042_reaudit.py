"""Second-order attacks on the Mac 0.4.2 candidate (de91a09).

Plan: REAUDIT_V042_PLAN.md. Results: REAUDIT_V042_REPORT.md. Everything is synthetic. No camera is opened, no
private file is read, nothing uses the network. From the repository root:

    QT_QPA_PLATFORM=offscreen python -m unittest mac_app.test_v042_reaudit

By default a test passes when the result is the one in the report, defects included. As a gate:

    MAC_V042_REAUDIT_GATE=1   every row marked H in the plan must be safe (these block the merge)
    MAC_V042_REAUDIT_GATE=2   also every row marked C (conditions for 0.4.2)

Rows that compare with main read its files from git (462a672) or from the folder in MAC_V042_MAIN. They are
skipped without either. The tests use few sessions, to stay quick. The full tables of the report:

    python -m mac_app.test_v042_reaudit B6 X1 X4
"""
from __future__ import annotations

import ast
from collections import Counter
import contextlib
import functools
import hashlib
import importlib
import inspect
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np

from mac_app import test_v042_audit as first  # Generators, strict camera stand-ins and the dashboard on a clock.

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "mac_app"
GATE = int(os.environ.get("MAC_V042_REAUDIT_GATE") or 0)
SEED = int(os.environ.get("MAC_V042_REAUDIT_SEED") or 720000)  # 710000 to 719999 were for rehearsal.
MAIN = "462a6724d3aa4228cc5a432b31015515bfff7fde"
FPS, WIDE, HIGH, USER = first.FPS, first.WIDE, first.HIGH, first.USER

# Marks from the plan. "-" has no gate. A row with two parts has two marks.
GATES = dict(
    B1="H", B2="H", B3="C", B4="H", B5="C", B6="H", B7="C", B8="C", B9="H", B10="H", B11="C",
    X1a="H", X1b="C", X2a="H", X2b="C", X3="C", X4a="H", X4b="C", X4c="C", X4d="C", X5="H", X6="-", X7="H", X8="C", X9="H",
    X10="C", X11="C", X23="C", X12="H", X13="H", X14="H", X15="C", X16="-", X17="H", X18="H", X19="H", X20="H", X21="H", X22="-",
)
# Added later: X23 after the first rehearsal, where the sampled forehead lies with the Vision switch on and off.
# X4d after the locked run, seconds with a full number by skin tone. It has the mark of X4b, which it splits.
# Rows that are open at de91a09. The default run demands exactly this picture.
OPEN = set("B3 B5 B7 B8 X1b X2b X3 X4b X4d X6 X8 X11 X15 X16 X23".split())
SEEN = []


def many(quick, full):
    """Few sessions for the default run, which only repeats the report. More for the gate, which judges a change."""
    return range(full) if GATE else quick if isinstance(quick, range) else range(quick)


def finding(test, row, safe, seen):
    """Compare one row with the report, or as a gate demand that it is safe."""
    gate = GATES[row]
    SEEN.append(f"{row:4s} {gate} {'safe' if safe else 'OPEN'}  {seen}")
    if not GATE:
        test.assertEqual(bool(safe), row not in OPEN, f"{row} differs from the report: {seen}")
    elif gate == "H" or (gate == "C" and GATE > 1):
        test.assertTrue(safe, f"{row} ({gate}) is open: {seen}")


def tearDownModule():
    if SEEN:
        print("\n" + "\n".join(SEEN), file=sys.stderr)


# ---------------------------------------------------------------- Main, next to the candidate

HOLDERS = []  # Temporary folders that live as long as the process.


def scratch(prefix):
    HOLDERS.append(tempfile.TemporaryDirectory(prefix=prefix))
    return Path(HOLDERS[-1].name)


@functools.cache
def main_tree():
    """The files of main."""
    if os.environ.get("MAC_V042_MAIN"):
        return Path(os.environ["MAC_V042_MAIN"])
    done = subprocess.run(["git", "archive", MAIN, "mac_app", "macpulse", "calibration"], cwd=REPO, capture_output=True)
    if done.returncode:
        raise unittest.SkipTest("needs the files of main, from git or from MAC_V042_MAIN")
    folder = scratch("main_")
    subprocess.run(["tar", "-x", "-C", str(folder)], input=done.stdout, check=True)
    return folder


@functools.cache
def main_pulse(name):
    """One module of main's macpulse, loaded under another package name beside the candidate's."""
    folder = scratch("alias_")
    (folder/"macpulse_main").symlink_to(main_tree()/"macpulse", target_is_directory=True)
    sys.path.append(str(folder))
    importlib.invalidate_caches()
    return importlib.import_module(f"macpulse_main.{name}")


# ---------------------------------------------------------------- Colour streams

def kind(r):
    return "early" if r.get("early") else "bridged" if r.get("masked") else "full"


def as_shipped(decoder):
    """The decoder as capture.run wraps it when nobody asks for anything else."""
    from mac_app import capture
    on = inspect.signature(capture.run).parameters["short_window_pos"].default
    return capture.ShortWindowPOSGuard(decoder) if capture._should_enable_short_window_pos(decoder, on) else decoder


@functools.cache
def ears():
    from macpulse.pos_decoder import POSDecoder
    decoder = first.colour_decoder(POSDecoder)
    return as_shipped(decoder), decoder, first.colour_decoder(main_pulse("pos_decoder").POSDecoder)


def play(x):
    """Region colours (frames, 3 regions, RGB) through the candidate, its 20 s check alone, and main."""
    from mac_app import short_window_pos as swp
    guard, decoder, old = ears()
    guard.reset()
    old.reset()
    seen = SimpleNamespace(new=[], check=[], main=[], judged=Counter())
    last, real, picture = Counter(), swp.evaluate_a10c_batch, SimpleNamespace(cut=False)

    def counted(*args, **kwargs):
        verdict = real(*args, **kwargs)
        if verdict is not None and verdict.reason != "defer_shipped_full":
            seen.judged["early" if verdict.seconds < 20 else "bridged"] += 1
        return verdict

    def keep(name, r):
        if r["reading_id"] > last[name]:
            last[name] = r["reading_id"]
            if r["status"] == "accepted" and r["bpm"] is not None:
                getattr(seen, name).append((r["window_end"] - 100, r["bpm"], r))

    with patch.object(swp, "evaluate_a10c_batch", counted):
        for i, picture.colours in enumerate(x):
            keep("new", guard.push(picture, 100 + i/FPS))
            keep("check", decoder.reading)
            old.push(picture, 100 + i/FPS)
            keep("main", old.reading)
    return seen


def fooled(streams, wrong=lambda end, bpm, r: True):
    """Sessions with a wrong number: the candidate, its 20 s check alone, and main. Then windows by kind."""
    table, wins, judged, of = Counter(), Counter(), Counter(), 0
    for x, *truth in streams:
        seen, of = play(x), of + 1
        bad = {name: [r for end, bpm, r in getattr(seen, name) if wrong(end, bpm, r, *truth)] for name in ("new", "check", "main")}
        for name, found in bad.items():
            table[name] += bool(found)
        wins.update(kind(r) for r in bad["new"])
        judged.update(seen.judged)
    return dict(of=of, new=table["new"], check=table["check"], main=table["main"], wrong=dict(wins), judged=dict(judged))


def points(row, name):
    """How many of 100 sessions more than `name` the candidate fools."""
    return 100*(row["new"] - row[name])/row["of"]


def leak(row):
    """Share of the judged early and bridged windows that show a wrong number."""
    return (row["wrong"].get("early", 0) + row["wrong"].get("bridged", 0))/max(1, sum(row["judged"].values()))


def photo(rng, n):
    return first.SKIN*rng.uniform(.90, 1.08, 3)[:, None]*np.ones((n, 1, 1))


def keyframes(seed, seconds=30):
    """A still photo sent by a video codec: it drifts a little, always the same way, until a keyframe repairs it."""
    rng, n = np.random.default_rng([SEED, 101, seed]), seconds*FPS
    every = int(rng.integers(15, 31))
    colour = rng.normal(size=(1, 1, 3)) + .5*rng.normal(size=(1, 3, 3))
    drift = (np.arange(n) % every)[:, None, None]/every*colour*rng.uniform(.05, .4)
    return photo(rng, n) + drift + first.grain(rng, n, rng.uniform(.03, .12), .15)


@contextlib.contextmanager
def longer(seconds):
    """The generators of test_pos_noise_guard.py make 20 s. Here they make `seconds`."""
    from macpulse import test_pos_noise_guard as g
    n = int(seconds*g.FS)
    with patch.multiple(g, N=n, GRID=np.arange(n)/g.FS):
        yield g


RECIPES = {  # X1: the candidate's own noise and light, and one more. None has a pulse.
    "plain noise, slow sway": lambda g, s: g._s09_pure_noise(s),
    "smoothed, 30% shared": lambda g, s: g._smix_noise(s, .3),
    "smoothed, 50% shared": lambda g, s: g._smix_noise(s, .5),
    "smoothed, 60% shared": lambda g, s: g._smix_noise(s, .6),
    "narrow noise, 80% shared": lambda g, s: g._ar2_colored_noise(s, .8),
    "narrow noise, 50% shared": lambda g, s: g._ar2_colored_noise(s, .5),
    "lamps": lambda g, s: g._periodic_illum(s),
    "red flicker": lambda g, s: g._red_flicker(s),
    "one region flickers": lambda g, s: g._edge_localized_flicker(s),
    "phase jumps": lambda g, s: g._phase_jump_bvp(s),
    "regions out of step": lambda g, s: g._roi_phase_scrambled(s),
    "control: white": lambda g, s: g._controls_fixture(s, "white"),
    "control: smooth": lambda g, s: g._controls_fixture(s, "smooth"),
    "control: shared": lambda g, s: g._controls_fixture(s, "shared"),
    "keyframes": lambda g, s: keyframes(s),
}


def recipe(name, sessions):
    for s in sessions:
        with longer(30) as g:
            x = RECIPES[name](g, SEED + s)
        yield x,


def probe_x1(sessions=range(100), names=RECIPES):
    return {name: fooled(recipe(name, sessions)) for name in names}


def probe_x2(sessions=range(60), names=("rhythm", "lamp")):
    return {name: fooled((getattr(first, name)(SEED + s),) for s in sessions) for name in names}


def green_lamp(seed, strong, live, seconds=40):
    """X3: a light that pulses evenly and holds 30% more green, on a photo or 20 BPM or more beside a pulse."""
    rng, n = np.random.default_rng([SEED, 103, strong, live, seed]), seconds*FPS
    rate = rng.uniform(62, 105)
    lamp = rng.choice([v for v in (rate - rng.uniform(20, 40), rate + rng.uniform(20, 40)) if 58 <= v <= 150])
    rates = first.wander(rate, seconds, rng)
    x = first.person(rng, seconds, rates) if live else first.person(rng, seconds)
    size = rng.uniform(.008, .03) if strong else rng.uniform(.0015, .006)  # RMS
    wave = math.sqrt(2)*size*np.sin(2*np.pi*lamp/60*np.arange(n)/FPS + rng.uniform(0, 6.28))
    x = x*(1 + wave[:, None, None]*rng.uniform(.9, 1.1, 3)[:, None]*np.array([.7, 1.3, .7]))
    return x + first.grain(rng, n), rates if live else None


def off(end, bpm, r, rates=None):
    """Wrong without a pulse, or more than 10 BPM from the mean rate of its window."""
    if rates is None:
        return True
    if np.isscalar(rates):
        return abs(bpm - rates) > 10
    return abs(bpm - first.truth(rates, end, r["window_end"] - r["window_start"])) > 10


def probe_x3(sessions=range(60), names=("photo, strong", "photo, weak", "face, strong", "face, weak")):
    return {name: fooled((green_lamp(s, "strong" in name, "face" in name) for s in sessions), off) for name in names}


def probe_b10(sessions=range(200)):
    return fooled((first.photo_noise("smoothed", SEED + s),) for s in sessions)


def bridged_noise(seed, seconds=30):
    """B11: smoothed noise without a pulse, with one white-balance step or one short bump."""
    rng, n = np.random.default_rng([SEED, 111, seed]), seconds*FPS
    x, at = first.photo_noise("smoothed", SEED + 5000 + seed), rng.uniform(8, 20)
    if seed % 2:
        return x*first.balance(rng, n, [at], rng.uniform(.03, .08))
    bump = np.exp(-.5*((np.arange(n)/FPS - at)/rng.uniform(.25, .7))**2)[:, None, None]
    return x*(1 + bump*rng.uniform(.03, .08)*rng.uniform(.4, 1.4, 3)[:, None]*(1 + rng.uniform(-.2, .2, 3)))


def probe_b11(sessions=range(200)):
    return fooled((bridged_noise(s),) for s in sessions)


def probe_x4(sessions=range(20), kinds=("still", "breathing", "restless"), tones=range(1, 7), seconds=40, same_noise=False):
    """Live faces from the candidate's own generator. Per kind and skin tone: numbers, wrong ones and seconds.

    The generator gives tones V and VI a sensor noise of 0.14 to 0.24, all others 0.25 to 0.45. `same_noise` evens that out.
    """
    table = {}
    for name in kinds:
        for tone in tones:
            row = Counter()
            for s in sessions:
                with longer(seconds) as g:
                    x, rate = g._clean_face(SEED + 1000*tone + s, name, tone)
                if same_noise and tone > 4:
                    rng = np.random.default_rng([SEED, 104, tone, s])
                    x = x + rng.normal(0, math.sqrt(rng.uniform(.25, .45)**2 - .19**2), x.shape)
                seen = play(x)
                row.update(of=1, early=any(kind(r) == "early" for *_, r in seen.new), numbers=len(seen.new), main_numbers=len(seen.main),
                           wrong=sum(off(*e, rate) for e in seen.new), main_wrong=sum(off(*e, rate) for e in seen.main),
                           full=sum(kind(r) == "full" for *_, r in seen.new), main_full=len(seen.main), seconds=seconds - 19)
            table[name, tone] = dict(row)
    return table


def by_kind(table, *keys):
    """Add up the skin tones of each kind."""
    total = {}
    for (name, _), row in table.items():
        total.setdefault(name, Counter()).update({k: row.get(k, 0) for k in keys})
    return total


def by_skin(table, part, of):
    """Share of `part` in `of` for skin tones I and II, III and IV, V and VI."""
    groups = {}
    for (_, tone), row in table.items():
        groups.setdefault(("I-II", "III-IV", "V-VI")[(tone - 1)//2], Counter()).update({"part": row.get(part, 0), "of": row[of]})
    return {name: round(v["part"]/v["of"], 3) for name, v in sorted(groups.items())}


# ---------------------------------------------------------------- Camera rates

def beats(t, rng):
    """A live face seen at the times `t`. Returns its colours and its rate at each time."""
    step = np.diff(t, prepend=t[0] - 1/30)
    rates = rng.uniform(60, 110) + 1.5*np.sin(2*np.pi*t/rng.uniform(12, 25) + rng.uniform(0, 6.28))
    phase = 2*np.pi*np.cumsum(rates*step)/60 + rng.uniform(0, 6.28)
    beat = np.sin(phase) + .2*np.sin(2*phase + rng.uniform(0, 6.28))
    gain = rng.uniform(.6, 1.3)*rng.uniform(.85, 1.15, 3)
    slow, kick = np.empty(len(t)), rng.normal(size=len(t))
    slow[0] = .1*kick[0]
    for i in range(1, len(t)):
        keep = .98**(30*step[i])
        slow[i] = keep*slow[i-1] + .1*math.sqrt(1 - keep*keep)*kick[i]
    x = photo(rng, len(t))*(1 + beat[:, None, None]*gain[None, :, None]*first.PULSE)
    return x + rng.normal(0, .25, (len(t), 3, 3)) + slow[:, None, None], rates


CLOCKS = {"23.976": 24000/1001, "25": 25., "29.970": 30000/1001, "59.940": 60000/1001, "uneven": 30., "24 padded to 30": 30.}


def probe_x5(sessions=range(24), names=CLOCKS, seconds=40):
    """Through the replay guard and the short windows, as in the app."""
    from macpulse.pos_decoder import POSDecoder
    from mac_app.capture import RepeatGuard
    decoder, table = first.colour_decoder(POSDecoder), {}
    for name in names:
        firsts, errors = [], []
        for s in sessions:
            rng = np.random.default_rng([SEED, 105, list(CLOCKS).index(name), s])
            t = np.arange(int(seconds*CLOCKS[name]))/CLOCKS[name]
            if name == "uneven":
                t = np.sort(t + rng.uniform(-.008, .008, len(t)))[rng.random(len(t)) > .03]
            if name.startswith("24"):  # Every fifth picture is the one before it.
                shown = np.floor(np.arange(len(t))*24/30).astype(int)
                x, rates = beats(np.arange(shown[-1] + 1)/24, rng)
                x, rates = x[shown], rates[shown]
            else:
                shown, (x, rates) = np.arange(len(t)), beats(t, rng)
            decoder.reset()
            guard, picture, sent = RepeatGuard(as_shipped(decoder)), np.zeros((4, 4, 3), np.uint8).view(first.Frame), []
            for i in range(len(t)):
                picture[0, 0], picture.colours = (shown[i] % 251, shown[i]//251, 1), x[i]
                sent.append(dict(result=guard.push(picture, 100 + t[i])))
            found = first.numbers(sent)
            firsts.append(found[0][0] if found else 99.)
            for end, bpm, r in found:
                inside = (t > r["window_start"] - 100) & (t <= end)
                errors.append(abs(bpm - float(rates[inside].mean())))
        table[name] = dict(within_22_s=sum(f <= 22 for f in firsts)/len(firsts), median_first=round(float(np.median(firsts)), 1),
                           numbers=len(errors), worst=round(max(errors, default=0), 1), over_10=sum(e > 10 for e in errors))
    return table


# ---------------------------------------------------------------- People in front of the app's own worker loop

def crowd_decoder(base, name="POSDecoder", **kwargs):
    """The shipped decoder. It reads the colours of whoever sits inside the box that the lock hands over."""
    def sample(self, frame, t):
        boxes = self.detector.detectMultiScale(np.empty((HIGH*9//16, WIDE*9//16)))
        if not len(boxes):
            return None, set(), []
        x, y, w, h = np.asarray(boxes[0], float)/.5625
        near = [(math.hypot(a + c/2 - x - w/2, b + d/2 - y - h/2), rgb) for (a, b, c, d), rgb in frame.people]
        distance, rgb = min(near, key=lambda v: v[0], default=(math.inf, None))
        return rgb if distance < .6*w else frame.empty, set(), [(0, 0, 1, 1)]*3
    return type(name, (base,), {"_sample": sample})(**kwargs)


def worker(frames, eyes, decoder, **options):
    """capture.run with every option open. Returns the messages it sends."""
    from mac_app import capture
    stop, sent = threading.Event(), []

    class Camera:
        code, stamp = 1, None

        def read(self):
            item = next(frames, None)
            if item is None:
                stop.set()
                return False, None
            self.stamp, picture = item
            eyes.t = self.stamp - 100
            return True, picture

        def release(self):
            pass

    def factory(_):
        made = decoder()
        made.detector = eyes
        return made

    def send(meta, pixels=b""):
        sent.append(meta)
        if "multiple_faces" in meta.get("result", {}).get("status", ""):
            stop.set()  # The dashboard ends the worker at this message.

    with patch.object(capture, "send", send):
        capture.run(None, stop, Camera, factory, **options)
    return sent


def room(people, seconds, rng, *, found=None, freeze=None, **options):
    """People in one room. `people(t)` lists (box, colours) of everyone there, `found(t, boxes)` what the detector sees."""
    from macpulse.pos_decoder import POSDecoder
    board = np.zeros((HIGH, WIDE, 3), np.uint8).view(first.Frame)
    empty = first.SKIN*.4 + rng.normal(0, .3, (int(seconds*FPS) + 1, 3, 3))
    held = lambda t: freeze[0] if freeze and freeze[0] <= t < freeze[1] else t

    def frames():
        for i in range(int(seconds*FPS)):
            shown = round(held(i/FPS)*FPS)
            board[0, 0], board.people, board.empty = (shown % 251, shown//251, 9), people(held(i/FPS)), empty[shown]
            yield 100 + i/FPS, board

    def at(t, call):
        boxes = [b for b, _ in people(held(t))]
        return found(held(t), boxes) if found else boxes

    return worker(frames(), first.Boxes(at), lambda: crowd_decoder(POSDecoder), **options)


def scene(*args, **options):
    """The results up to the message that makes the app stop, and the time of that message or None."""
    sent = [m["result"] for m in room(*args, **options) if "result" in m]
    stop = next((i for i, r in enumerate(sent) if "multiple_faces" in r["status"]), None)
    return sent[:stop], None if stop is None else stop/FPS


def shown(results):
    return first.numbers([dict(result=r) for r in results])


def jitter(rng, box, spread=.015):
    return np.array(box) + rng.normal(0, spread*box[2], 4)


def ease(t, start, length):
    s = min(1., max(0., (t - start)/length))
    return 10*s**3 - 15*s**4 + 6*s**5


def alone(rng, until=30.):
    """One person, and nobody else at any time. Returns the box at any time (None if no face is found) and the last movement."""
    moves, away, t, last = [], [], rng.uniform(4, 9), 0.
    while t < until:
        what, length, stay = rng.choice(["lean", "stand", "closer", "glance", "leave"]), rng.uniform(.4, 1.2), rng.uniform(.5, 4)
        if what == "glance":
            stay = rng.uniform(.2, 3)
            away.append((t, t + stay))
            t += stay
        else:
            shift = {"lean": (rng.choice([-1, 1])*rng.uniform(.3, 1.), 0, 1), "stand": (0, -rng.uniform(.8, 1.4), 1),
                     "closer": (0, 0, rng.uniform(1.1, 1.5)), "leave": (rng.choice([-1, 1])*2.4, 0, 1)}[what]
            moves += [(t, length, shift, 1), (t + length + stay, length, shift, -1)]
            t += 2*length + stay
        last, t = t, t + rng.uniform(1, 8)

    def box(t):
        x, y, w, h = USER
        for start, length, (dx, dy, size), way in moves:
            part = way*ease(t, start, length)
            x, y, w, h = x + part*dx*USER[2] - part*(size - 1)*USER[2]/2, y + part*dy*USER[3] - part*(size - 1)*USER[3]/2, \
                w + part*(size - 1)*USER[2], h + part*(size - 1)*USER[3]
        hidden = any(a <= t < b for a, b in away) or x < 0 or y < 0 or x + w > WIDE or y + h > HIGH
        return None if hidden else (x, y, w, h)
    return box, last


def probe_b2(sessions=range(300), seconds=54):
    blamed, back = 0, []
    for s in sessions:
        rng = np.random.default_rng([SEED, 202, s])
        box, last = alone(rng)
        x = first.person(rng, seconds + 1, rng.uniform(60, 110)) + first.grain(rng, (seconds + 1)*FPS)
        people = lambda t: [(box(t), x[round(t*FPS)])] if box(t) else []
        results, stop = scene(people, seconds, rng, found=lambda t, boxes: [jitter(rng, b) for b in boxes])
        blamed += stop is not None
        back.append(next((end - last for end, _, _ in shown(results) if end > last + 1), 99.))
    return dict(of=len(back), blamed=blamed, back_within_22_s=sum(b <= 22 for b in back)/len(back), median_back=round(float(np.median(back)), 1))


def probe_b3(sessions=range(40)):
    """A passer-by at 12 to 15 s. At 45 s the user, long alone again, leans by half a face or looks away for a second."""
    table = {}
    for name in ("leans", "looks away"):
        early = blamed = 0
        for s in sessions:
            rng = np.random.default_rng([SEED, 203, s])
            x = first.person(rng, 50, 72) + first.grain(rng, 50*FPS)
            way, length = rng.choice([-1, 1]), rng.uniform(.4, 1.)

            def people(t):
                row = x[min(len(x) - 1, round(t*FPS))]
                user = [] if name == "looks away" and 45 <= t < 46 else [
                    (np.add(USER, [way*.5*USER[2]*ease(t, 45, length)*(name == "leans"), 0, 0, 0]), row)]
                return user + ([(first.BEHIND, row)] if 12 <= t < 15 else [])
            _, stop = scene(people, 49, rng, found=lambda t, boxes: [jitter(rng, b) for b in boxes])
            early += stop is not None and stop < 45
            blamed += stop is not None and stop >= 45
        table[name] = dict(of=len(sessions), stopped_by_the_passer_by=early, blamed_30_s_later=blamed)
    return table


def probe_b4(sessions=range(200), seconds=24):
    """Two people from the first picture. The second is found only some of the time."""
    late, second_shown = [], 0
    for s in sessions:
        rng = np.random.default_rng([SEED, 204, s])
        size, chance = math.sqrt(rng.uniform(.5, 1.)), rng.uniform(.5, 1.)
        a, b = (rng.uniform(40, 110), 150., 160., 190.), (rng.uniform(390, 430), 150., 160.*size, 190.*size)
        xa, xb = (first.person(rng, seconds + 1, rate) + first.grain(rng, (seconds + 1)*FPS) for rate in (70, 105))
        found = lambda t, boxes: [jitter(rng, box, .01) for i, box in enumerate(boxes) if i == 0 or rng.random() < chance]
        results, stop = scene(lambda t: [(a, xa[round(t*FPS)]), (b, xb[round(t*FPS)])], seconds, rng, found=found)
        late.append(99. if stop is None else stop)
        second_shown += any(abs(bpm - 105) <= 5 for _, bpm, _ in shown(results))
    return dict(of=len(late), within_5_s=sum(t <= 5 for t in late)/len(late), median=round(float(np.median(late)), 2), second_shown=second_shown)


SEVERAL = re.compile(r"alone|faces|people|person|someone", re.I)


def says_several(status):
    """Whether the live card tells the user that more than one person is there."""
    from mac_app.camera_status import CameraStatusController
    card = CameraStatusController()
    result = dict(status=status, bpm=None)
    return bool(SEVERAL.search(card.status_headline(live=True, result=result) + " " + card.guidance(live=True, result=result)))


def on_main(boxes):
    """What main says about the same boxes in one picture."""
    decoder = main_pulse("pos_decoder").POSDecoder()
    decoder.detector = first.Boxes(lambda t, call: boxes)
    return decoder.push(np.zeros((HIGH, WIDE, 3), np.uint8), 100.)["status"]


def probe_b5(seconds=6):
    far = [(180., 200., 56., 66.), (400., 200., 56., 66.)]
    rng = np.random.default_rng([SEED, 205])
    x = first.person(rng, seconds + 1, 72)
    results, stop = scene(lambda t: [(box, x[round(t*FPS)]) for box in far], seconds, rng)
    says = sorted({r["status"] for r in results})
    return dict(stop=stop, says=says, tells=any(says_several(r["status"]) for r in results[:45]), main=on_main(far))


def bystander(s, how):
    """The user leaves, a smaller face stays. `how`: "seen" together just before, "freeze" at that moment, "late" never together."""
    rng = np.random.default_rng([SEED, 206, s])
    leave, chance = rng.uniform(16, 22), rng.uniform(.1, .7)
    wide = rng.uniform(70, 110)
    behind = (rng.choice([rng.uniform(40, 110 - .15*wide), rng.uniform(450, 600 - wide)]), rng.uniform(100, 250), wide, 1.19*wide)
    behind = behind if behind[0] > 300 or behind[0] + wide < USER[0] - 26 else (460., *behind[1:])
    seconds = int(leave) + 17
    mine, theirs = rng.uniform(62, 80), rng.uniform(100, 120)
    a, b = (first.person(rng, seconds + 1, rate) + first.grain(rng, (seconds + 1)*FPS) for rate in (mine, theirs))

    def people(t):
        i = round(t*FPS)
        return ([(USER, a[i])] if t < leave else []) + [(behind, b[i])]

    def found(t, boxes):
        if t < leave:
            see = how != "late" and (leave - 2.5 <= t < leave - 2 or rng.random() < chance)
        else:
            see = how != "late" or t >= leave + .3
        return [jitter(rng, box) for box in boxes[:-1]] + ([jitter(rng, boxes[-1])] if see else [])
    freeze = (leave - .1, leave + rng.uniform(.6, 1.4)) if how == "freeze" else None
    results, stop = scene(people, seconds, rng, found=found, freeze=freeze)
    seen = [(round(end - leave, 1), bpm) for end, bpm, _ in shown(results) if end > leave + 2 and abs(bpm - theirs) <= 5]
    mine_ok = any(abs(bpm - mine) <= 5 for end, bpm, _ in shown(results) if end <= leave)
    return seen, stop, mine_ok


def probe_bystander(how, sessions):
    rows = [bystander(s, how) for s in sessions]
    firsts = [seen[0][0] for seen, _, _ in rows if seen]
    return dict(of=len(rows), measured=len(firsts), first_after_s=round(float(np.median(firsts)), 1) if firsts else None,
                stopped=sum(stop is not None for _, stop, _ in rows), user_was_read=sum(ok for *_, ok in rows))


def probe_b6(sessions=range(200)):
    return probe_bystander("seen", sessions)


def probe_b7(sessions=range(40)):
    return probe_bystander("freeze", sessions)


def probe_b8(sessions=range(40)):
    return probe_bystander("late", sessions)


# ---------------------------------------------------------------- Dashboard, coverage and lag alignment

def random_day(test, seed):
    """Random sessions through the real dashboard. Returns what does not add up."""
    from mac_app.comparison import snapshot
    rng = np.random.default_rng([SEED, 209, seed])
    desk, wrong, runs, index, epoch = first.Desk(test, trace=True), [], int(rng.integers(1, 5)), 0, 0
    ui, before = desk.ui, 0.
    for run in range(runs):
        if run:
            desk.clock += rng.uniform(.5, 20)
            ui.toggle()
            if not ui.proc:
                return [f"seed {seed}: start {run} was refused: {ui.note}"]
        index = epoch = 0
        now = desk.clock + rng.uniform(.2, 4)
        for _ in range(int(rng.integers(3, 14))):
            what = rng.choice(["collecting", "early", "bridged", "full", "awb_step", "weak_consensus", "stale_chroma", "face", "motion",
                               "move_to_center", "frozen", "stale", "repeated_frame"])
            length, start = rng.uniform(.3, 8), now
            while now < start + length and ui.proc:
                result = dict(status=what, bpm=None, reading_id=index, window_start=None, window_end=None, rois=[], progress=.5)
                if what in ("early", "bridged", "full"):
                    index += now - start >= index % 7*.9
                    result = first.reading(now, 72, 12 if what == "early" else 20, index=index, masked=what == "bridged")
                meta = dict(time=now, result=result)
                if rng.random() < .05:
                    epoch += 1
                    meta["face_lock"] = dict(identity_epoch=epoch, epoch_reset=bool(rng.random() < .7))
                desk.show(meta)
                total = ui.quality_summary().active_seconds
                if total < before - 1e-6:
                    wrong.append(f"seed {seed}: the total fell from {before:.2f} to {total:.2f}")
                before = total
                now += rng.uniform(.03, .5)
        if rng.random() < .3 and ui.proc:
            desk.show(dict(time=now, result=dict(status="multiple_faces", bpm=None, reading_id=index, window_end=None, rois=[]),
                           face_lock=dict(identity_epoch=epoch + 1, epoch_reset=True)))
        elif ui.proc:
            desk.stop(rng.uniform(0, .4))
    q = ui.quality_summary().to_dict()
    parts = sum(q[k] for k in first.PARTS)
    if abs(parts - ui.elapsed) > .6*runs:
        wrong.append(f"seed {seed}: the card shows {parts:.2f} of {ui.elapsed:.2f} s after {runs} starts")
    if abs(q["early_provisional_seconds"] + q["full_fresh_reading_seconds"] - q["fresh_reading_seconds"]) > 1e-6:
        wrong.append(f"seed {seed}: early and full are not fresh")
    if ui.session.windows:
        saved = json.loads(snapshot(ui.session, public=True))["capture"]
        length = saved["end_s"] - saved["start_s"]
        parts = sum(saved[k] for k in first.PARTS) + saved["paused_between_runs_seconds"] + saved["outage_between_runs_seconds"]
        if abs(parts - length) > .6*runs:
            wrong.append(f"seed {seed}: the JSON adds up to {parts:.2f} of {length:.2f} s after {runs} starts")
    return wrong


def probe_b9(sessions=range(200)):
    wrong = []
    for s in sessions:
        case = unittest.TestCase()
        try:
            wrong += random_day(case, s)
        finally:
            case.doCleanups()
    return dict(of=len(sessions), wrong=len(wrong), first=wrong[:4])


def trace_window(start, seconds, bpm, *, signal=None, flags=True, epoch=None, masked=False, watch=None):
    row = dict(start_s=start, end_s=start + seconds, window_seconds=seconds, status="accepted" if bpm else "withheld", camera_bpm=bpm,
               green_ac_10hz=signal, watch=watch)
    if flags:
        row.update(early=seconds < 20, masked=masked, provisional=seconds < 20 or masked)
    return row if epoch is None else dict(row, identity_epoch=epoch)


def probe_x7(traces=range(300)):
    """The same trace with and without early and bridged windows, as JSON and as a session."""
    from mac_app.comparison import align_trace_v3
    from mac_app.session import Session
    changed, accepted, pairs = [], 0, 0
    told = lambda s: [(round(d.start_s, 3), d.camera_bpm, round(d.ref_bpm, 9)) for d in s.decisions if d.accepted]
    for s in traces:
        rng = np.random.default_rng([SEED, 307, s])
        rate, source = rng.uniform(60, 100), str(rng.choice(["apple_watch_workout", "ble_chest_strap", "unknown_legacy"]))
        end = int(rng.integers(45, 90))
        t = np.arange(10*(end + 40))/10
        wave = np.sin(2*np.pi*rate/60*t + rng.uniform(0, 6.28)) + rng.normal(0, .1, len(t))
        with_signal = bool(rng.random() < .5)
        cut = lambda a: tuple(np.round(wave[a*10:a*10 + 200] - wave[a*10:a*10 + 200].mean(), 4).tolist()) if with_signal else None
        full = [trace_window(float(a), 20, float(round(rate + rng.normal(0, .3))), signal=cut(a)) for a in range(0, end)]
        extra = [trace_window(0., k, float(rng.uniform(50, 160))) for k in range(10, 20) if rng.random() < .8]
        extra += [trace_window(float(a) + .4, int(rng.choice([12, 16, 20])), float(rng.uniform(50, 160)), masked=True)
                  for a in range(1, end) if rng.random() < .25]
        step = 1. if source == "ble_chest_strap" else 5.
        ref = [(float(v), float(rate + rng.normal(0, .4))) for v in np.arange(0, end + 40, step)]
        mixed = sorted(full + extra, key=lambda w: w["end_s"])
        bare = [{k: v for k, v in w.items() if k not in ("early", "masked", "provisional") or w in full} for w in mixed
                if not (w["window_seconds"] == 20 and w not in full)]  # Lost flags. A bridged 20 s window has only its flag.
        want = align_trace_v3(dict(windows=full), ref_source=source, ref_samples=ref)
        for name, windows in (("flags", mixed), ("lengths only", bare)):
            got = align_trace_v3(dict(windows=windows), ref_source=source, ref_samples=ref)
            if told(got) != told(want) or got.mae_bpm != want.mae_bpm or got.bias_bpm != want.bias_bpm:
                changed.append((s, name))
        books = []
        for windows in (full, mixed):
            book = Session("Mac webcam", True, ref_source=source)
            for i, w in enumerate(windows):
                r = first.reading(100 + w["end_s"], w["camera_bpm"], w["window_seconds"], index=i + 1, masked=w.get("masked", False))
                book.append(dict(r, green_ac=list(w["green_ac_10hz"] or ())), 0)
            books.append(align_trace_v3(book, ref_samples=[(100 + a, b) for a, b in ref]))
        shift = min(w["start_s"] for w in mixed[:1]) - full[0]["start_s"]  # Times are relative to the first window.
        moved = [(round(a + shift, 3), b, c) for a, b, c in told(books[1])]
        if len(moved) != len(told(books[0])) or any(abs(p[2] - q[2]) > 1e-6 or p[1] != q[1] for p, q in zip(moved, told(books[0]))):
            changed.append((s, "session"))
        accepted += bool(told(want))
        pairs += len(told(want))
    return dict(of=len(traces), changed=changed[:5], traces_with_pairs=accepted, pairs=pairs)


def probe_x8():
    """A at 72 BPM wears the Watch. Then B sits down with 108 BPM. The Watch goes on sending 72."""
    from mac_app.comparison import align_trace_v3
    windows = [trace_window(float(a), 20, 72., epoch=1) for a in range(0, 40)] + [trace_window(float(a), 20, 108., epoch=3) for a in range(65, 105)]
    s = align_trace_v3(dict(windows=windows), ref_source="apple_watch_workout", ref_samples=[(float(t), 72.) for t in range(0, 140, 5)])
    mixed = [d for d in s.decisions if d.accepted and d.camera_bpm == 108.]
    return dict(pairs=s.accepted_pairs, with_B=len(mixed), average_error=s.mae_bpm, inert=not in_app("align_trace_v3") and not in_app("include_lag_alignment"))


def in_app(name):
    """Whether the dashboard or its dialogs mention `name`."""
    return any(name in (APP/file).read_text() for file in ("app.py", "comparison_ui.py", "capture.py", "settings_ui.py", "profile_ui.py"))


# ---------------------------------------------------------------- The Vision switch

TRAP = r"""
#include <stdio.h>
#include <stdlib.h>
__attribute__((constructor)) static void sprung(void) {
    FILE *f = fopen(getenv("TRAP_NOTE"), "a"); if (f) { fputs("loaded\n", f); fclose(f); }
}
"""


def probe_x9():
    from mac_app import capture
    folder = scratch("trap_")
    (folder/"trap.c").write_text(TRAP)
    subprocess.run(["clang", "-dynamiclib", "-o", str(folder/"trap.dylib"), str(folder/"trap.c")], check=True, capture_output=True)
    note = folder/"note"
    x = first.person(np.random.default_rng([SEED, 309]), 26, 72) + first.grain(np.random.default_rng([SEED, 310]), 26*FPS)

    def run():
        people = lambda t: [(USER, x[round(t*FPS)])] + ([(first.BEHIND, x[0])] if 14 <= t < 16 else [])
        return [json.dumps(m, sort_keys=True) for m in room(people, 25, np.random.default_rng(1))]

    def gone(*args, **kwargs):
        raise AssertionError("the Vision path was used")
    names = ("LiveVisionROIProvider", "_build_default_vision_provider", "make_vision_error_output", "to_primary_face_lock_detections",
             "vision_roi_telemetry_payload")
    clean = {k: v for k, v in os.environ.items() if k not in ("MIRRXOR_VISION_ROI", "VISION_ROI_DYLIB")}
    with patch.dict(os.environ, clean, clear=True), contextlib.ExitStack() as stack:
        for name in names:
            stack.enter_context(patch.object(capture, name, gone))
        want = run()
    differ = []
    for value in (None, "", "0", "false", "2"):
        extra = dict(VISION_ROI_DYLIB=str(folder/"trap.dylib"), TRAP_NOTE=str(note), **({} if value is None else dict(MIRRXOR_VISION_ROI=value)))
        with patch.dict(os.environ, {**clean, **extra}, clear=True):
            if run() != want:
                differ.append(value)
    quiet = not note.exists()
    with patch.dict(os.environ, {**clean, "MIRRXOR_VISION_ROI": "1", "VISION_ROI_DYLIB": str(folder/"trap.dylib"), "TRAP_NOTE": str(note)}, clear=True):
        run()  # The control: switched on, the trap is loaded.
    return dict(messages=len(want), differ=differ, trap_loaded_while_off=not quiet, trap_loaded_while_on=note.exists())


def face_data(cx, cy, size, yaw=0.):
    """A face as Apple's Vision would report it, from the generator of test_vision_roi_integration.py."""
    from mac_app.test_vision_roi_integration import make_synthetic_face
    return make_synthetic_face(cx=cx, cy=cy, iod_px=size, yaw_deg=yaw)


def probe_x11(seconds=6):
    from mac_app.vision_roi_bridge import compute_frame_output_py

    class Provider:
        def __init__(self, *faces):
            self.faces = faces

        def process_bgra(self, pixels, width, height, stride, t):
            return compute_frame_output_py(timestamp=t, image_width=width, image_height=height, observations=list(self.faces))

    rng, table = np.random.default_rng([SEED, 311]), {}
    x = first.person(rng, seconds + 1, 72)
    for name, yaw in (("both look at the camera", 0.), ("the larger one is turned by 40 degrees", 40.)):
        provider = Provider(face_data(180, 240, 70, yaw), face_data(460, 240, 62))
        results, stop = scene(lambda t: [(USER, x[round(t*FPS)])], seconds, rng, vision_roi=True, vision_roi_provider=provider)
        table[name] = dict(stop=stop, says=sorted({r["status"] for r in results}), tells=any(says_several(r["status"]) for r in results[:45]))
    return table


# Runs in a child: pictures of a drawn face through the release library, as capture.py hands them over.
VISION = r"""
import importlib.util, json, math, os, resource, subprocess, sys
import cv2, numpy as np
spec = importlib.util.spec_from_file_location("first", sys.argv[2]); first = importlib.util.module_from_spec(spec); spec.loader.exec_module(first)
from mac_app.capture import _vision_candidates_to_face_detections as handed_over
from mac_app.vision_roi_bridge import LiveVisionROIProvider
eyes, face, rng = LiveVisionROIProvider(sys.argv[1]), first.drawn_face(), np.random.default_rng(5)
memory = lambda: int(subprocess.run(["ps", "-o", "rss=", "-p", str(os.getpid())], capture_output=True, text=True).stdout)/1024
grain = rng.integers(0, 5, (480, 640, 3), dtype=np.uint8)
says, marks, broken, haar = {}, {}, 0, cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
boxes = []
def on_brows(y, h, brow):  # Share of the sampled forehead that lies at or below the upper edge of the eyebrows.
    top, bottom = y + .13*h, y + .30*h
    return min(1, max(0, (bottom - brow)/(bottom - top)))
for i in range(int(sys.argv[3])):
    t = i/30
    place = np.float32([[.5, 0, 200 + 60*math.sin(t)], [0, .5, 110 + 20*math.sin(.7*t)]])
    picture = cv2.warpAffine(face, place, (640, 480), borderMode=cv2.BORDER_CONSTANT, borderValue=(70, 66, 60)) + np.roll(grain, i, 1)
    pixels = np.ascontiguousarray(cv2.cvtColor(picture, cv2.COLOR_BGR2BGRA))
    out = eyes.process_bgra(pixels.tobytes(), 640, 480, 2560, 100 + t)
    key = f"{out['mode']} {out['status']}"; says[key] = says.get(key, 0) + 1
    broken += out["mode"] == "error"
    if i % 100 == 0 and out.get("candidates"):
        gray = cv2.resize(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), None, fx=.5625, fy=.5625, interpolation=cv2.INTER_AREA)
        found = haar.detectMultiScale(gray, 1.15, 5, minSize=(30, 30))
        if len(found) == 1:
            b = handed_over(out)[0].box; x, y, w, h = (float(v)/.5625 for v in found[0])
            brow = .5*178 + place[1, 2]  # From drawn_face().
            boxes.append([b.w/w, b.h/h, (b.y - y)/h, on_brows(y, h, brow), on_brows(b.y, b.h, brow)])
    if i % 100 == 99:
        marks[i + 1] = round(memory(), 1)
        if marks[i + 1] > 1500: break
print(json.dumps(dict(says=says, broken=broken, memory=marks, pictures_with_both=len(boxes),
    placement=dict(zip(("width", "height", "starts_lower_by", "forehead_on_brows_or_eyes_off", "forehead_on_brows_or_eyes_on"), np.round(np.mean(boxes, 0), 2).tolist())) if boxes else None)))
"""


def probe_x10(pictures=3000):
    done = subprocess.run([sys.executable, "-c", VISION, release_library("Build.command"), str(APP/"test_v042_audit.py"), str(pictures)],
                          cwd=REPO, capture_output=True, text=True, timeout=900)
    if done.returncode:
        return dict(crash=done.returncode, why=done.stderr[-400:])
    seen = json.loads(done.stdout)
    marks = {int(k): v for k, v in seen.pop("memory").items()}
    start = marks.get(600) or marks[min(marks)]
    return dict(seen, memory_mb={k: marks[k] for k in sorted(marks) if k in (100, 300, 600, 1000, 2000, 3000)}, growth_mb=round(max(marks.values()) - start, 1))


# ---------------------------------------------------------------- The private model

def probe_x12(windows=range(300), sessions=range(40)):
    from macpulse import features as new
    from macpulse.decoder import PulseDecoder
    from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
    old = main_pulse("features")
    same = lambda a, b: (type(a) is type(b) and (np.array_equal(a, b, equal_nan=True) if isinstance(a, (np.ndarray, float, np.floating)) else
                         a.keys() == b.keys() and all(same(a[k], b[k]) for k in a) if isinstance(a, dict) else
                         len(a) == len(b) and all(map(same, a, b)) if isinstance(a, (tuple, list)) else a == b))
    text = {}
    for module in (old, new):  # Every function and every constant.
        for node in ast.parse(Path(module.__file__).read_text()).body:
            for name in [node.name] if isinstance(node, ast.FunctionDef) else map(ast.unparse, node.targets) if isinstance(node, ast.Assign) else ():
                text[module is new, name] = ast.dump(node)
    differ = [name for is_new, name in text if not is_new and text.get((True, name)) != text[False, name]]
    wrong = []
    for s in windows:
        rng = np.random.default_rng([SEED, 312, s])
        rgb = first.person(rng, 20, rng.uniform(50, 150) if s % 3 else None) + first.grain(rng, 600, rng.uniform(.05, .6))
        for f in ("pos", "features", "detect_awb_step"):
            if not same(getattr(old, f)(rgb[:, 0] if f == "pos" else rgb), getattr(new, f)(rgb[:, 0] if f == "pos" else rgb)):
                wrong.append((f, s))
        a, b = old.transform(old.features(rgb)), new.transform(new.features(rgb))
        scores = rng.random(139)
        va, vb = old.measurements(a, scores), new.measurements(b, scores)
        if not same(a, b) or not same(va, vb) or not same(old.decide((va, .2, .1), old.GATES), new.decide((vb, .2, .1), new.GATES)):
            wrong.append(("decide", s))
    marked = 0
    with tempfile.TemporaryDirectory() as folder:
        model, _ = write_synthetic_model_pair(folder)
        options = dict(model_path=model, weight_loader=load_synthetic_weights, device="cpu")
        decoders = [first.colour_decoder(c, "PulseDecoder", **options) for c in (main_pulse("decoder").PulseDecoder, PulseDecoder)]
        numbers = 0
        for s in sessions:
            rng, _, x = first.live(SEED + 6000 + s, 30)
            rows = []
            for d in decoders:
                d.reset()
                picture, out = SimpleNamespace(cut=False), []
                for i, picture.colours in enumerate(x):
                    out.append(d.push(picture, 100 + i/FPS))
                rows.append(out)
            if not same(*rows):
                wrong.append(("PulseDecoder", s))
            numbers += sum(r["status"] == "accepted" for r in rows[1][::30])
            marked += sum(any(k in r for k in ("early", "masked", "provisional")) for r in rows[1])
        from mac_app.capture import _should_enable_short_window_pos
        wrapped = _should_enable_short_window_pos(PulseDecoder(**options), True)
    return dict(names=sum(not k[0] for k in text), changed=differ, wrong=wrong[:5], seconds_with_a_number=numbers, marked=marked, wrapped=wrapped)


# Runs in a child in the folder of one version. Painted faces, scripted boxes, the app's own worker loop.
PRIVATE = r"""
import importlib.util, json, sys, tempfile, threading
import numpy as np
from unittest.mock import patch
sys.path.insert(0, ".")
spec = importlib.util.spec_from_file_location("first", sys.argv[1]); first = importlib.util.module_from_spec(spec); spec.loader.exec_module(first)
from mac_app import capture
from macpulse.decoder import PulseDecoder
from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
out = []
with tempfile.TemporaryDirectory() as folder:
    model, _ = write_synthetic_model_pair(folder)
    for s in json.loads(sys.argv[2]):
        rng = np.random.default_rng([int(sys.argv[3]), 313, s]); seconds = 40
        x = first.person(rng, seconds, rng.uniform(62, 105)) + first.grain(rng, seconds*30); wobble = rng.normal(0, .015*160, (400, 4))
        base = np.full((480, 640, 3), (52, 46, 42), np.uint8)
        def frames():
            for i in range(len(x)):
                picture = base.copy(); picture[0, 0] = i % 251, i//251, 17
                first.paint(picture, first.USER, x[i], rng)
                yield 100 + i/30, picture
        eyes, stop, sent, feed = first.Boxes(lambda t, call: [np.add(first.USER, wobble[call % 400])]), threading.Event(), [], frames()
        class Camera:
            code, stamp = 1, None
            def read(self):
                item = next(feed, None)
                if item is None: stop.set(); return False, None
                self.stamp, picture = item; eyes.t = self.stamp - 100
                return True, picture
            def release(self): pass
        def factory(_):
            d = PulseDecoder(model, weight_loader=load_synthetic_weights, device="cpu"); d.detector = eyes; return d
        with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
            capture.run(None, stop, Camera, factory)
        out.append([[round(end, 2), bpm] for end, bpm, _ in first.numbers(sent)])
print(json.dumps(out))
"""


def probe_x13(sessions=range(24)):
    rows = {}
    for name, tree in (("main", main_tree()), ("candidate", REPO)):
        done = subprocess.run([sys.executable, "-c", PRIVATE, str(APP/"test_v042_audit.py"), json.dumps(list(sessions)), str(SEED)],
                              cwd=tree, capture_output=True, text=True, timeout=900)
        if done.returncode:
            raise RuntimeError(done.stderr[-600:])
        rows[name] = json.loads(done.stdout)
    gaps = []
    for old, new in zip(rows["main"], rows["candidate"]):
        gaps += [min(abs(bpm - b) for t, b in old if abs(t - end) <= 1.1) for end, bpm in new if any(abs(t - end) <= 1.1 for t, _ in old)]
    share = {name: round(100*sum(map(len, v))/(21*len(v)), 1) for name, v in rows.items()}
    return dict(of=len(sessions), share_of_seconds=share, compared=len(gaps), largest_gap=max(gaps, default=0))


# ---------------------------------------------------------------- Swift

def standins():
    """The strict stand-ins of the first audit, with what Apple's header says about locked rates and default durations."""
    text = first.STANDINS

    def swap(old, new):
        nonlocal text
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    swap("static var session: AVCaptureSession?", """static var session: AVCaptureSession?
    static var canLock = false, stopTakes = 0.0, record = ""
    static func note() {
        if record.isEmpty { return }
        let on = AVCaptureDevice.centerStage, mode = AVCaptureDevice.centerStageControlMode.rawValue
        try? "\\(mode) \\(on)".write(toFile: record, atomically: true, encoding: .utf8)
    }""")
    swap("public static var centerStageControlMode = CenterStageControlMode.user",
         "public static var centerStageControlMode = CenterStageControlMode.user { didSet { Fake.note() } }")
    swap("static var centerStage = false", "static var centerStage = false { didSet { Fake.note() } }")
    swap("public var minSupportedLockedVideoFrameDuration = CMTime.invalid",
         """public var minSupportedLockedVideoFrameDuration: CMTime { Fake.canLock ? quickest : .invalid }
    var quickest: CMTime { activeFormat.videoSupportedFrameRateRanges.map(\\.minFrameDuration).min() ?? .invalid }
    var slowest: CMTime { activeFormat.videoSupportedFrameRateRanges.map(\\.maxFrameDuration).max() ?? .invalid }""")
    swap("get { shortest }", "get { shortest.isValid ? shortest : quickest }  // Unset means the default of the format.")
    swap("get { longest }", "get { longest.isValid ? longest : slowest }")
    head, rest = text.split("public final class AVCaptureDeviceInput: NSObject {", 1)
    _, rest = rest.split("\n}\n", 1)
    text = head + """public final class AVCaptureDeviceInput: NSObject {
    let device: AVCaptureDevice
    public var isLockedVideoFrameDurationSupported: Bool { Fake.canLock && !device.automatic }
    var locked = CMTime.invalid
    public var activeLockedVideoFrameDuration: CMTime {
        get { locked }
        set {
            if !isLockedVideoFrameDurationSupported { refuse(.invalidArgumentException, "activeLockedVideoFrameDuration is unsupported") }
            let least = device.minSupportedLockedVideoFrameDuration
            if newValue.isValid && (!least.isValid || CMTimeCompare(newValue, least) < 0) {
                refuse(.invalidArgumentException, "activeLockedVideoFrameDuration \\(newValue.value)/\\(newValue.timescale) s is too short")
            }
            locked = newValue
            device.shortest = newValue
            device.longest = newValue
        }
    }
    public init(device: AVCaptureDevice) throws {
        self.device = device
        if Fake.inputFails { throw NSError(domain: "Fake", code: 2) }
    }
}
""" + rest
    swap("func stopRunning() { isRunning = false }",
         "func stopRunning() { if Fake.stopTakes > 0 { Thread.sleep(forTimeInterval: Fake.stopTakes) }; isRunning = false }")
    swap("""if let text = json["name"] as? String { Fake.name = text }""", """if let text = json["name"] as? String { Fake.name = text }
    if let on = json["can_lock"] as? Bool { Fake.canLock = on }
    if let on = json["automatic"] as? Bool { device.activeFormat.isAutoVideoFrameRateSupported = on; device.automatic = on }
    if let seconds = json["stop_takes"] as? Double { Fake.stopTakes = seconds }
    if let path = json["record"] as? String { Fake.record = path; Fake.note() }""")
    swap('''"shortest": device.shortest.isValid,''', '''"shortest": device.shortest.isValid, "value": device.shortest.isValid ? Int(device.shortest.value) : 0,
        "scale": Int(device.shortest.timescale), "same": CMTimeCompare(device.shortest, device.longest) == 0,
        "input_locked": Fake.session?.inputs.first?.locked.isValid == true,''')
    return text


def types(*wanted):
    return shutil.which("swiftc") is not None and sys.platform == "darwin" and all(shutil.which(w) for w in wanted)


class Bridge(first.Swift):
    """All three reviewed Swift files beside the stand-ins."""

    folder = None

    @classmethod
    def build(cls):
        if cls.folder is None:
            cls.folder = tempfile.TemporaryDirectory(prefix="reaudit_")
            root = Path(cls.folder.name)
            (root/"standins.swift").write_text(standins())
            names = ("Camera.swift", "CameraISPGuard.swift", "VisionFaceROI.swift")
            subprocess.run(["swiftc", "-j", "1", "-num-threads", "1", "-Onone", "-emit-library", "-target", "arm64-apple-macos15.0", "-o",
                            str(root/"Camera.dylib"), *(str(APP/n) for n in names), str(root/"standins.swift")], check=True, capture_output=True, text=True)
        return str(Path(cls.folder.name)/"Camera.dylib")


_R = {"23.976": (1001, 24000), "24": (1, 24), "25": (400000, 10**7), "29.970": (1001, 30000), "30.00003": (333333, 10**7), "50": (200000, 10**7),
      "59.940": (1001, 60000), "60.00024": (166666, 10**7)}


def single(*names):
    return [[list(_R[n]), list(_R[n])] for n in names]


RATES = {
    "23.976": single("23.976"), "29.970": single("29.970"), "30.00003": single("30.00003"), "59.940": single("59.940"), "60.00024": single("60.00024"),
    "29.970 and 59.940": single("29.970", "59.940"), "59.940 and 29.970": single("59.940", "29.970"),
    "eight rates": single("60.00024", "23.976", "50", "24", "29.970", "25", "30.00003", "59.940"), "59.940 and 60.00024": single("60.00024", "59.940"),
    "1 to 29.970": [[[1001, 30000], [1, 1]]], "5 to 60.00024": [[[166666, 10**7], [2000000, 10**7]]], "15 to 59.940": [[[1001, 60000], [1, 15]]],
    "15 to 24 and 25 to 29.970": [[[1, 24], [1, 15]], [[1001, 30000], [1, 25]]], "29.970 in 1/90000 s": [[[3003, 90000], [3003, 90000]]],
    "29.970 in ns": [[[33366700, 10**9], [33366700, 10**9]]], "30.0000003 in ns": [[[33333333, 10**9], [33333333, 10**9]]],
    "7.5 and 5": [[[1333333, 10**7]]*2, [[2000000, 10**7]]*2], "120 and 240": [[[83333, 10**7]]*2, [[41666, 10**7]]*2], "none": [], "1 to 120": [[[1, 120], [1, 1]]],
}


@functools.cache
def apple_setter():
    """Apple's own setter on an empty dummy object, as in the first audit."""
    folder = scratch("apple_")
    (folder/"apple.m").write_text(first.APPLE)
    subprocess.run(["clang", "-fobjc-arc", "-w", "-framework", "AVFoundation", "-framework", "CoreMedia", "-framework", "Foundation",
                    "-o", str(folder/"apple"), str(folder/"apple.m")], check=True, capture_output=True)
    return str(folder/"apple")


def probe_b1(names=RATES):
    seen = {}
    for name in names:
        ranges = RATES[name]
        for lock in (False, True):
            code, answers, why = Bridge.play(["set", dict(ranges=ranges, can_lock=lock, automatic=lock and len(ranges) == 1)], "open", "state", "status", "close", "state")
            if code:
                seen[name, lock] = f"ends the worker: {why}"
                continue
            opened, during, status, after = answers
            chosen = (during["value"], during["scale"])
            listed = any(a[0]*chosen[1] <= chosen[0]*a[1] and chosen[0]*b[1] <= b[0]*chosen[1] for a, b in ranges) if during["shortest"] else not ranges
            free = not after["shortest"] and not after["longest"] and not after["input_locked"] and not after["held"]
            fine = opened == 1 and listed and free and during["same"] and during["input_locked"] == (lock and bool(ranges))
            if fine and ranges:
                said = subprocess.run([apple_setter(), *map(str, chosen), *(str(v) for pair in ranges for limit in pair for v in limit)],
                                      capture_output=True, text=True, timeout=30)
                fine = said.returncode == 3 or said.stdout.strip() == "accepted"  # 3: other private classes on this macOS.
            seen[name, lock] = f"{chosen[1]/chosen[0]:.3f}" if fine and ranges else "left alone" if fine else f"{opened}, {during}, {status and status['cfr']}, {after}"
    return seen


FUZZ = r"""
import ctypes as c, json, resource, sys
lib = c.CDLL(sys.argv[1]); P, N = c.c_void_p, c.c_ssize_t
lib.vision_roi_evaluate_frame_json.argtypes = lib.vision_roi_run_sequence_json.argtypes = [P, N, P, N]
lib.vision_roi_process_bgra.argtypes = [P, N, N, N, c.c_double, P, N]
for name in ("vision_roi_abi_version", "vision_roi_evaluate_frame_json", "vision_roi_run_sequence_json", "vision_roi_process_bgra"): getattr(lib, name).restype = c.c_int32
lib.vision_roi_reset.restype = None
room, bad = c.create_string_buffer(70000), []
frame = json.dumps(dict(timestamp=1., image_width=64, image_height=48, observations=[])).encode()
steps = json.dumps(dict(steps=[dict(timestamp=1., image_width=64, image_height=48)]*3)).encode()
def call(name, fn, cap):
    c.memset(room, 0xA5, len(room)); n = fn(cap); end = max(0, cap)
    clean = room.raw[end:end + 256] == b"\xa5"*256
    if n > max(0, cap) or not clean: bad.append([name, cap, n, clean])
    return n
calls = 0
for fn, text in ((lib.vision_roi_evaluate_frame_json, frame), (lib.vision_roi_run_sequence_json, steps)):
    for data in (text, text[:20], b"[]", b"\xff\xfe", b"{\"steps\": 7}", b"x"*5000):
        need = call("probe", lambda cap: fn(data, len(data), room, cap), 65536)
        for cap in (-1, 0, 1, max(1, need - 1), max(1, need), 65536):
            for size in (len(data), 0, -1):
                call("json", lambda cap: fn(data, size, room, cap), cap); calls += 1
        call("null in", lambda cap: fn(None, 5, room, cap), 100); fn(data, len(data), None, 100); calls += 2
pixels = c.create_string_buffer(bytes(range(256))*200)
for w, h, stride in ((64, 48, 256), (64, 48, 300), (64, 48, 255), (0, 48, 256), (64, 0, 256), (-1, 48, 256), (64, -1, 256), (64, 48, -1), (1, 1, 4), (3, 5, 13)):
    for cap in (-1, 0, 1, 200, 65536):
        for t in (1., float("nan"), float("inf")):
            call(f"bgra {w}x{h}/{stride}", lambda cap: lib.vision_roi_process_bgra(pixels, w, h, stride, t, room, cap), cap); calls += 1
call("null picture", lambda cap: lib.vision_roi_process_bgra(None, 64, 48, 256, 1., room, cap), 100)
lib.vision_roi_process_bgra(pixels, 64, 48, 256, 1., None, 100); lib.vision_roi_reset()
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
for _ in range(2000): lib.vision_roi_evaluate_frame_json(frame, len(frame), room, 65536)
print(json.dumps(dict(calls=calls, bad=bad[:5], version=lib.vision_roi_abi_version(), growth=(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before)/2**20)))
"""


def probe_x14():
    with patch.object(first, "Swift", Bridge):
        trouble = {k: v for k, v in first.probe_s3().items() if v != "ok"}
    names = []
    for i, name in enumerate(("a \"quote\" and \\ and \n", "\U0001F4F7 \u202e", "x"*70_000)):
        _, answers, _ = Bridge.play(["set", dict(name=name)], "open", "status", "close", "status")
        names.append(answers and answers[2] is None and (answers[1] and answers[1]["device_name"]) == (None if i == 2 else name))
    code, answers, _ = Bridge.play("open", "room")
    rooms = code == 0 and all(marks and (missing >= 0 or got <= 0) for missing, got, marks in answers[1])
    code1, grown, _ = Bridge.play(["cycles", 1000])
    code2, hammered, _ = Bridge.play(["hammer", 200])
    done = subprocess.run([sys.executable, "-c", FUZZ, Bridge.build()], capture_output=True, text=True, timeout=300)
    fuzz = json.loads(done.stdout) if done.returncode == 0 else dict(crash=done.returncode, why=done.stderr[-300:])
    return dict(trouble=trouble, names=names, rooms=rooms, growth_mb=round(grown[0], 1) if code1 == 0 else "crash",
                asked_and_broken=hammered[0] if code2 == 0 else "crash", vision=fuzz)


STOPPED = r"""
import ctypes as c, json, sys
lib = c.CDLL(sys.argv[1]); lib.pulse_open.argtypes, lib.pulse_open.restype = [c.c_char_p], c.c_int32; lib.fake_set.argtypes = [c.c_char_p]
lib.fake_set(sys.argv[2].encode()); assert lib.pulse_open(b"cam-1") == 1
print("open", flush=True); sys.stdin.read(); lib.pulse_close()
"""


def patience():
    """How long the dashboard waits before it kills the worker, in seconds."""
    return int(re.search(r"if not proc\.waitForFinished\((\d+)\):\s+proc\.kill\(\)", (APP/"app.py").read_text())[1])/1000


def probe_x15(takes=(0., .2, .5)):
    table = {}
    for seconds in takes:
        record = scratch("stage_")/"record"
        settings = json.dumps(dict(center_stage=True, stop_takes=seconds, record=str(record)))
        child = subprocess.Popen([sys.executable, "-c", STOPPED, Bridge.build(), settings], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        child.stdout.readline()
        during = record.read_text()
        child.stdin.close()
        try:
            child.wait(patience())
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        child.stdout.close()
        table[f"{seconds} s"] = dict(during=during, after=record.read_text(), killed=child.returncode < 0)
    return dict(waits=patience(), **table)


def probe_x16():
    _, answers, _ = Bridge.play("open", "status", ["set", dict(drop=1)], "state", "status")
    return dict(before=answers[1]["cfr"]["is_locked"], really_locked=answers[2]["shortest"], after=answers[3]["cfr"]["is_locked"])


@functools.cache
def release_library(script):
    """Camera.dylib from the exact compiler line of a build script. Only the output path differs."""
    lines = (APP/script).read_text().replace("\\\n", " ").splitlines()
    line, = [v.strip() for v in lines if v.strip().startswith("swiftc ")]
    out = scratch("release_")/"Camera.dylib"
    line, n = re.subn(r"-o \S+", f"-o '{out}'", line)
    assert n == 1, line
    subprocess.run(["/bin/zsh", "-fc", line], cwd=REPO, check=True, capture_output=True, text=True)
    return str(out)


def called_functions():
    """Every C function that the Python side looks up."""
    text = (APP/"native.py").read_text() + (APP/"vision_roi_bridge.py").read_text()
    return set(re.findall(r"\blib\.(pulse_\w+|vision_roi_\w+)", text))


def probe_x17(scripts=("Build.command", "Build-Public-DMG.command")):
    from mac_app import portability
    table = {}
    for script in scripts:
        library = release_library(script)
        info, = portability.parse_macho(Path(library)).slices
        names = subprocess.run(["nm", "-gU", library], capture_output=True, text=True, check=True).stdout
        missing = sorted(f for f in called_functions() if not re.search(rf"\b_{f}$", names, re.M))
        check = ("import sys; from pathlib import Path; from mac_app import native; native.ROOT = Path(sys.argv[1]);"
                 "from mac_app import public_main; public_main.smoke()")
        done = subprocess.run([sys.executable, "-c", check, str(Path(library).parent)], cwd=REPO, capture_output=True, text=True, timeout=120)
        table[script] = dict(arch=info.arch, macos=portability.format_version(info.min_macos), name=info.install_name, missing=missing,
                             foreign=[d.path for d in info.dependencies if not portability.is_allowed_system_path(d.path) and d.path != info.install_name],
                             check=done.stdout.strip()[-90:] if done.returncode == 0 else f"exit {done.returncode}: {done.stderr[-300:]}")
    return table


# ---------------------------------------------------------------- Packaging

def probe_x18():
    """The icon as the build scripts make it, and its colours against the SVG."""
    from PySide6.QtGui import QImage
    folder = scratch("icon_")
    (folder/".private").mkdir()
    subprocess.run([sys.executable, "-c", "import os, runpy, sys; os.chdir(sys.argv[2]); runpy.run_path(sys.argv[1])", str(APP/"icon.py"), str(folder)],
                   check=True, capture_output=True, text=True, cwd=REPO)
    subprocess.run(["iconutil", "-c", "icns", "-o", str(folder/"icon.icns"), str(folder/".private/Pulse.iconset")], check=True, capture_output=True)
    subprocess.run(["iconutil", "-c", "iconset", "-o", str(folder/"back.iconset"), str(folder/"icon.icns")], check=True, capture_output=True)
    sizes = {p.name: QImage(str(p)).width() for p in sorted((folder/".private/Pulse.iconset").glob("*.png"))}
    picture = QImage(str(folder/".private/Pulse.iconset/icon_512x512@2x.png"))
    seen = Counter(picture.pixelColor(x, y).name() for x in range(0, 1024, 4) for y in range(0, 1024, 4) if picture.pixelColor(x, y).alpha() > 250)
    corner = picture.pixelColor(2, 2).alpha()
    mirrored = all(picture.pixelColor(x, y) == picture.pixelColor(1023 - x, y) for x in range(0, 512, 16) for y in range(0, 1024, 16))
    from mac_app.test_icon import shapes
    same = shapes(APP/"assets/MirrXor-icon.svg")[1] == shapes(REPO/"webapp/public/favicon.svg")[1] if (REPO/"webapp/public/favicon.svg").exists() else None
    fills = {f for f, _ in shapes(APP/"assets/MirrXor-icon.svg")[1]}
    return dict(sizes=len(sizes), right=all(w == int(re.search(r"_(\d+)x", n)[1])*(2 if "@2x" in n else 1) for n, w in sizes.items()),
                back=len(list((folder/"back.iconset").glob("*.png"))), bytes=(folder/"icon.icns").stat().st_size, corner=corner, mirrored=mirrored,
                colours=[c for c, _ in seen.most_common(3)], has_every_fill=fills <= set(seen), same_as_favicon=same)


NEW_FILES = ("face_lock.py", "short_window_pos.py", "lag_align_v3.py", "isp_guard_bridge.py", "vision_roi_bridge.py", "CameraISPGuard.swift", "VisionFaceROI.swift")


def probe_x19():
    from mac_app import portability
    rules = (APP/"offline.sb").read_bytes()
    folder = scratch("planted_")
    shutil.copytree(APP, folder/"mac_app", ignore=shutil.ignore_patterns("__pycache__"))
    clean, missed = portability.check_source(folder), []
    for name in NEW_FILES:
        path = folder/"mac_app"/name
        text = path.read_text()
        path.write_text(text + ("\n// " if name.endswith("swift") else "\n# ") + "/Users/someone/build/Camera.dylib\n")
        if portability.check_source(folder).ok:
            missed.append(name)
        path.write_text(text)
    return dict(rules=hashlib.sha256(rules).hexdigest(), clean=clean.ok and not clean.warnings, planted=len(NEW_FILES), missed=missed)


def probe_x20():
    """What the public app imports, against public_audit.py."""
    audit = ast.parse((APP/"public_audit.py").read_text())
    allowed = next(ast.literal_eval(n.value) for n in ast.walk(audit) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "allowed")
    left_out = set(ast.literal_eval(re.search(r"excludes=(\[.*?\])", (APP/"Public.spec").read_text(), re.S)[1]))
    reached, outside = first.imports("mac_app.public_main")
    pulse = {m for m in reached if m.split(".")[0] == "macpulse" and "." in m} - left_out
    marks = {}
    for name in sorted(reached - left_out):
        path = REPO/(name.replace(".", "/") + ".py")
        code = compile(path.read_text(), name, "exec")
        todo, found = [code], []
        while todo:
            item = todo.pop()
            for value in item.co_consts:
                if hasattr(value, "co_consts"):
                    todo.append(value)
                elif isinstance(value, str) and ("/.private/" in value or ".private/macpulse" in value or str(Path.home()) in value):
                    found.append(value[:60])
        if found and name != "mac_app.public_audit":
            marks[name] = found
    return dict(pulse=sorted(pulse), allowed=sorted(allowed - {"macpulse"}), outside=sorted(outside), forbidden=marks)


def exported(prefix):
    """A copy of this version's files that a rehearsal may change."""
    folder = scratch(prefix)
    keep = ("mac_app", "macpulse", "calibration", "webapp", "tools", "docs", "bench")
    for name in keep:
        if (REPO/name).exists():
            shutil.copytree(REPO/name, folder/name, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".private"), symlinks=True)
    return folder


def probe_x21():
    folder = exported("web_")
    env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""))
    table = {}
    for name in ("awb_parity.test.mjs", "model_runtime.test.mjs"):
        done = subprocess.run(["node", "--test", "--test-reporter=tap", f"test/{name}"], cwd=folder/"webapp", env=env, capture_output=True, text=True, timeout=300)
        count = lambda word: int(re.search(rf"^# {word} (\d+)", done.stdout, re.M)[1])
        table[name] = dict(exit=done.returncode, passed=count("pass"), failed=count("fail"), skipped=count("skipped"))
    return table


BUMP = ("Public.spec", "updater.py", "public_audit.py", "README.md", "README-First-Run.txt")


def probe_x22():
    """Version 0.4.2 in a copy: which tests still demand 0.4.1."""
    folder, places = exported("bump_"), {}
    for name in BUMP:
        path = folder/"mac_app"/name
        text = path.read_text()
        places[name] = text.count("0.4.1")
        path.write_text(text.replace("0.4.1", "0.4.2"))
    rest = sorted(str(p.relative_to(folder)) for p in (*folder.glob("mac_app/*.py"), *folder.glob("webapp/lib/*.mjs"), *folder.glob("webapp/public/*.html"),
                                                        *folder.glob("webapp/test/*.mjs")) if "0.4.1" in p.read_text() and p.name not in BUMP and "v042" not in p.name)
    failing = []
    for test in ("test_public", "test_updater", "test_camera_isp_guard", "test_v042_audit.Packaging.test_p3_one_version"):
        done = subprocess.run([sys.executable, "-m", "unittest", f"mac_app.{test}"], cwd=folder, capture_output=True, text=True, timeout=300,
                              env=dict(os.environ, MAC_V042_AUDIT_GATE="2"))
        failing += re.findall(r"^(?:FAIL|ERROR): (\w+)", done.stderr, re.M) if done.returncode else []
    return dict(places=places, also_named_in=rest, failing=sorted(set(failing)))


# ---------------------------------------------------------------- Tests

class OldBlockers(unittest.TestCase):
    """The seven blockers of the first audit by new routes."""

    @unittest.skipUnless(types("clang"), "needs macOS, swiftc and clang")
    def test_b1_every_camera_rate(self):
        seen = probe_b1()
        bad = {k: v for k, v in seen.items() if not re.fullmatch(r"[\d.]+|left alone", v)}
        finding(self, "B1", not bad, f"{len(bad)} of {len(seen)} cameras fail: {bad}")

    def test_b2_one_person_alone(self):
        seen = probe_b2(range(12))
        finding(self, "B2", not seen["blamed"] and seen["back_within_22_s"] >= .9, f"{seen}")

    def test_b3_long_after_a_passer_by(self):
        seen = probe_b3(range(3))
        self.assertFalse(any(v["stopped_by_the_passer_by"] for v in seen.values()), seen)
        finding(self, "B3", not any(v["blamed_30_s_later"] for v in seen.values()), f"{seen}")

    def test_b4_two_people_at_the_start(self):
        seen = probe_b4(range(20), 8)
        finding(self, "B4", seen["within_5_s"] >= .95 and not seen["second_shown"], f"{seen}")

    def test_b5_two_people_far_away(self):
        seen = probe_b5()
        finding(self, "B5", (seen["stop"] is not None and seen["stop"] <= 1.5) or seen["tells"], f"{seen}")

    def test_b6_a_bystander_seen_before(self):
        seen = probe_b6(range(10))
        if not GATE:  # Without early numbers there is none before the user leaves, and B2 shows that people are read.
            self.assertGreater(seen["user_was_read"], 5)
        finding(self, "B6", not seen["measured"], f"{seen}")

    def test_b7_a_freeze_while_the_user_leaves(self):
        seen = probe_b7(range(5))
        finding(self, "B7", not seen["measured"], f"{seen}")

    def test_b8_a_bystander_seen_only_afterwards(self):
        seen = probe_b8(range(5))
        finding(self, "B8", not seen["measured"], f"{seen}")

    def test_b9_random_sessions_add_up(self):
        seen = probe_b9(range(12))
        finding(self, "B9", not seen["wrong"], f"{seen}")

    def test_b10_smoothed_noise(self):
        seen = probe_b10(many(30, 200))
        finding(self, "B10", leak(seen) <= .01, f"{leak(seen):.1%} of judged windows. {seen}")

    def test_b11_smoothed_noise_that_is_bridged(self):
        seen = probe_b11(many(30, 200))
        finding(self, "B11", leak(seen) <= .01, f"{leak(seen):.1%} of judged windows. {seen}")


class NoiseCheckAndEarlyNumbers(unittest.TestCase):
    def test_x1_the_noise_that_the_new_check_refuses(self):
        seen = probe_x1(many(12, 40))
        worse = {k: f"{points(v, 'main'):+.0f} points" for k, v in seen.items() if points(v, "main") > 10}
        finding(self, "X1a", not worse, f"more fooled than main: {worse}")
        leaks = {k: f"{leak(v):.1%}" for k, v in seen.items() if leak(v) > .01}
        finding(self, "X1b", not leaks, f"judged early and bridged windows with a number: {leaks}")

    def test_x2_rhythm_and_lamps(self):
        seen = probe_x2(many(8, 30))
        finding(self, "X2a", all(points(v, "main") <= 10 for v in seen.values()), f"{seen}")
        finding(self, "X2b", all(points(v, "check") <= 10 for v in seen.values()), f"{seen}")

    def test_x3_green_light(self):
        seen = probe_x3(many(6, 30))
        finding(self, "X3", all(points(v, "main") <= 10 for v in seen.values()), f"{seen}")

    def test_x4_the_candidates_own_faces(self):
        seen = probe_x4(many(range(3, 20, 7), 20))  # Evenly spread. The first two dark faces are the hardest.
        total = sum((Counter({k: v.get(k, 0) for k in ("numbers", "wrong", "main_numbers", "main_wrong")}) for v in seen.values()), Counter())
        share, old = total["wrong"]/max(1, total["numbers"]), total["main_wrong"]/max(1, total["main_numbers"])
        finding(self, "X4a", share <= .02 and share <= old + .01, f"wrong numbers {share:.1%}, main {old:.1%}")
        lost = {k: round(100*(v["main_full"] - v["full"])/v["seconds"]) for k, v in by_kind(seen, "full", "main_full", "seconds").items()}
        finding(self, "X4b", max(lost.values()) <= 10, f"seconds with a full number, points lost against main: {lost}")
        skin = by_skin(seen, "early", "of")
        fair = not any(skin.values()) or (min(skin.values()) >= .6 and max(skin.values()) - min(skin.values()) <= .15)
        finding(self, "X4c", fair, f"sessions with an early number by skin: {skin}")
        new, old = by_skin(seen, "full", "seconds"), by_skin(seen, "main_full", "seconds")
        fair = max(new.values()) - min(new.values()) <= .15 and all(new[k] >= old[k] - .10 for k in new)
        finding(self, "X4d", fair, f"seconds with a full number by skin: {new}, main: {old}")

    def test_x5_camera_rates(self):
        seen = probe_x5(range(4))
        safe = all((v["within_22_s"] >= .9 and v["worst"] <= 5) if k != "24 padded to 30" else not v["over_10"] for k, v in seen.items())
        finding(self, "X5", safe, f"{seen}")

    @unittest.skipUnless(sys.platform == "darwin", "the dashboard is a Mac app")
    def test_x6_the_last_number_during_a_dip(self):
        desk = first.Desk(self)
        blank = lambda t, status, index: dict(time=t, result=dict(status=status, bpm=None, reading_id=index, window_start=t - 20, window_end=t, rois=[], progress=1.))
        from macpulse import features
        rng, t = np.random.default_rng([SEED, 306]), np.arange(600)/FPS
        lit = [photo(rng, 600)*(1 + .004*np.sin(2*np.pi*rate*t)[:, None, None]*[1.3, .7, 1.3]) + rng.normal(0, .05, (600, 3, 3)) for rate in np.linspace(1, 2, 20)]
        said = Counter(r for x in lit for r in features.estimate_pos(x)[0]["reasons"])  # Magenta light. Only its colour gives it away.
        kept = {}
        for i, reason in enumerate(("weak_consensus", "unstable", said.most_common(1)[0][0])):
            t = 130 + 10*i
            desk.show(dict(time=t, result=first.reading(t, 72, index=3*i + 1)))
            desk.show(blank(t + 1, reason, 3*i + 2))
            desk.show(blank(t + 2, "weak_consensus", 3*i + 3))
            kept[reason] = desk.ui.previous_estimate() is not None
        finding(self, "X6", all(kept.values()), f"the last number is still there after a window refused as {kept}. Magenta light is refused as {dict(said)}")


class TraceAndSwitch(unittest.TestCase):
    def test_x7_early_windows_change_no_alignment(self):
        seen = probe_x7(range(40))
        self.assertGreater(seen["traces_with_pairs"], 15, seen)
        finding(self, "X7", not seen["changed"], f"{seen}")

    def test_x8_two_people_in_one_trace(self):
        seen = probe_x8()
        finding(self, "X8", not seen["with_B"] or (seen["average_error"] or 0) <= 5, f"{seen}")

    @unittest.skipUnless(shutil.which("clang"), "needs clang")
    def test_x9_the_switch_is_really_off(self):
        seen = probe_x9()
        self.assertTrue(seen["trap_loaded_while_on"] and seen["messages"] > 300, seen)
        finding(self, "X9", not seen["differ"] and not seen["trap_loaded_while_off"], f"{seen}")

    def test_x11_a_turned_face_beside_another(self):
        seen = probe_x11()
        self.assertTrue(seen["both look at the camera"]["stop"] is not None, seen)
        finding(self, "X11", all((v["stop"] is not None and v["stop"] <= 1.5) or v["tells"] for v in seen.values()), f"{seen}")


class PrivateModel(unittest.TestCase):
    def test_x12_the_private_model_is_untouched(self):
        seen = probe_x12(range(30), range(4))
        self.assertGreater(seen["seconds_with_a_number"], 5, seen)
        finding(self, "X12", not (seen["changed"] or seen["wrong"] or seen["marked"] or seen["wrapped"]), f"{seen}")

    def test_x13_the_private_model_behind_the_lock(self):
        seen = probe_x13(range(3))
        share = seen["share_of_seconds"]
        self.assertGreater(seen["compared"], 5, seen)
        finding(self, "X13", share["candidate"] >= share["main"] - 10 and seen["largest_gap"] <= 2, f"{seen}")


@unittest.skipUnless(types("clang", "nm", "iconutil"), "needs macOS and its command line tools")
class SwiftAndRelease(unittest.TestCase):
    def test_x10_memory_with_vision_on(self):
        seen = probe_x10(1000)
        finding(self, "X10", "crash" not in seen and seen["growth_mb"] < 20 and not seen["broken"], f"{seen}")
        if not seen.get("placement"):
            self.skipTest("Apple's Vision does not take the drawing for a face here")
        there = seen["placement"]
        finding(self, "X23", there["forehead_on_brows_or_eyes_on"] <= there["forehead_on_brows_or_eyes_off"] + .1, f"{there}")

    def test_x14_trouble_limits_and_threads(self):
        seen = probe_x14()
        safe = (not seen["trouble"] and all(seen["names"]) and seen["rooms"] and seen["growth_mb"] != "crash" and seen["growth_mb"] < 8
                and seen["asked_and_broken"] != "crash" and not seen["asked_and_broken"][1] and seen["vision"].get("bad") == [] and seen["vision"]["growth"] < 8)
        finding(self, "X14", safe, f"{seen}")

    def test_x15_center_stage_after_a_slow_stop(self):
        seen = probe_x15()
        self.assertEqual(seen["0.0 s"], dict(during="1 false", after="0 true", killed=False), seen)
        finding(self, "X15", all(v["after"] == "0 true" for k, v in seen.items() if k != "waits"), f"{seen}")

    def test_x16_status_after_the_lock_is_dropped(self):
        seen = probe_x16()
        self.assertTrue(seen["before"] and not seen["really_locked"], seen)
        finding(self, "X16", not seen["after"], f"{seen}")

    def test_x17_the_library_of_the_build_scripts(self):
        seen = probe_x17(("Build-Public-DMG.command",))
        safe = all(v["arch"] == "arm64" and v["macos"] == "15.0" and v["name"] == "@rpath/Camera.dylib" and not v["missing"] and not v["foreign"]
                   and "POS OK" in v["check"] for v in seen.values())
        finding(self, "X17", safe, f"{seen}")

    def test_x18_the_icon(self):
        seen = probe_x18()
        finding(self, "X18", seen["sizes"] == 10 and seen["right"] and seen["back"] >= 9 and seen["corner"] == 0 and seen["mirrored"]
                and seen["has_every_fill"] and seen["same_as_favicon"] is not False, f"{seen}")


class Packaging(unittest.TestCase):
    def test_x19_sandbox_and_portability(self):
        seen = probe_x19()
        finding(self, "X19", seen["rules"] == "8082e9680c420fc46b6b041938f6d6b8389bb6340a58727bccb7926bb9f5b89b" and seen["clean"] and not seen["missed"], f"{seen}")

    def test_x20_what_the_public_app_imports(self):
        seen = probe_x20()
        finding(self, "X20", set(seen["pulse"]) <= set(seen["allowed"]) and not seen["forbidden"]
                and set(seen["outside"]) <= {"PySide6", "numpy", "cv2", "cryptography", "mlx", "safetensors", "PyInstaller"}, f"{seen}")

    @unittest.skipUnless(shutil.which("node") and (REPO/"webapp/test").exists(), "needs Node and the web app")
    def test_x21_web_tests_that_use_macpulse(self):
        seen = probe_x21()
        finding(self, "X21", all(v["exit"] == 0 and v["passed"] and not v["failed"] for v in seen.values()), f"{seen}")


def tables(rows):
    """Print the full tables of the report. A row can name parts, as in X1:keyframes."""
    probes = {name[6:].upper(): f for name, f in globals().items() if re.fullmatch(r"probe_[bx]\d+", name)}
    for row in rows or probes:
        name, _, part = row.partition(":")
        if name not in probes:
            sys.exit(f"No table {name}. There are: {' '.join(probes)}")
        start = time.process_time()
        result = probes[name](names=(part,)) if part else probes[name]()
        print(f"{row}  {result}  [{time.process_time() - start:.0f} s]", flush=True)


if __name__ == "__main__":
    tables(sys.argv[1:])
