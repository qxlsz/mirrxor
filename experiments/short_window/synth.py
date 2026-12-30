"""Invented webcam sessions with a known pulse. No camera, no recordings, no people.

A session holds what the apps see after face tracking: the mean red, green and blue of a
forehead and two cheek regions for each frame, a background level, and the times without a
face. Colour changes are built on three axes: light (all channels alike), warm-cold (red
against blue) and green-magenta. POS cancels the first one and not the other two.
"""
from bisect import bisect_left
from dataclasses import dataclass, field
import math
from random import Random

FPS = 30
BASE = (165., 122., 95.)  # Skin tone in 0-255 levels, as in the earlier studies.
OFFSET = ((3.5, 2., 1.5), (-1.5, -1., -.5), (-2., -1., -1.))
PULSE = (.12/165, .55/122, .08/95)  # Relative strength at pulse 1.0.
TAU = 2*math.pi

SCENARIOS = {  # Name: (final sessions, seconds, has a pulse).
    "owner_like": (12, 83, True), "still": (4, 60, True), "awb_jumps": (4, 60, True),
    "head_turns": (4, 60, True), "expressions": (4, 60, True), "low_snr": (4, 60, True),
    "vfr": (4, 60, True), "ramp": (4, 60, True), "breathing": (4, 60, True),
    "harmonic": (4, 60, True), "sway_pulse": (4, 60, True),
    "n_noise": (8, 83, False), "n_photo": (8, 83, False), "n_coloured": (12, 83, False),
    "n_hunting": (8, 83, False), "n_sway": (10, 60, False), "n_flicker": (8, 60, False),
    "switch": (8, 60, True), "swap": (12, 60, True),
}
RATES = (58, 66, 74, 82, 92, 104)
OWNER_RATES = (56, 62, 68, 74, 80, 88, 98, 110)
SWAYS = (.25, .35, .45, .55, .65, .8, .95, 1.1, 1.3, 1.5)  # Hz.


@dataclass
class Session:
    name: str
    seed: int
    seconds: int
    times: list
    colors: list  # Nine lists, region by region, red then green then blue.
    background: list
    lost: list  # Times without a detected face, as (start, end).
    beats: list  # Cumulative beats every 0.1 s, one list per person.
    pulse: bool
    switch: float = None  # When the second person is first seen.
    left: float = None  # When the first person was last seen.
    events: list = field(default_factory=list)  # (kind, start, end)
    decoy: float = None  # Rate of a periodic decoy in BPM.

    def rate(self, t, span=8):
        """True mean rate in BPM over the last `span` seconds. None without a pulse."""
        if not self.pulse:
            return None
        beats = self.beats[1 if self.switch is not None and t >= self.switch else 0]
        if beats is None:
            return None
        a, b = max(0, round(10*(t-span))), round(10*t)
        return (beats[b]-beats[a])*600/(b-a)


def smooth(x):
    return 0. if x <= 0 else 1. if x >= 1 else .5-.5*math.cos(math.pi*x)


def drift(rng, n, seconds, spread, fps=FPS):
    """First-order coloured noise with the given correlation time and spread."""
    keep = math.exp(-1/(fps*seconds))
    kick, gauss = spread*math.sqrt(1-keep*keep), rng.gauss
    x, out = gauss(0, spread), []
    for _ in range(n):
        out.append(x)
        x = keep*x + kick*gauss(0, 1)
    return out


def heart(rng, seconds, bpm, breath, ramp=None, wander=1):
    """Cumulative beats every 0.1 s, with breathing and slow variation around `bpm`."""
    fast, slow = wander*rng.uniform(1, 4), wander*rng.uniform(1, 3)
    a, b = rng.uniform(0, TAU), rng.uniform(0, TAU)
    total, beats, last = rng.random(), [], None
    for i in range(10*seconds+11):
        t = i/10
        rate = bpm + fast*math.sin(TAU*breath*t+a) + slow*math.sin(TAU*.095*t+b)
        if ramp:
            rate += ramp[2]*smooth((t-ramp[0])/ramp[1])
        if last is not None:
            total += (rate+last)/1200
        beats.append(total)
        last = rate
    return beats


class Scene:
    """Relative colour changes per region and frame, filled in by the scenario."""

    def __init__(self, rng, times):
        self.rng, self.times, self.n = rng, times, len(times)
        self.light, self.warm, self.green = ([[0.]*self.n for _ in range(3)] for _ in range(3))
        self.gain = [[1.]*self.n for _ in range(3)]  # Camera gain per colour channel.
        self.back = [0.]*self.n

    def add(self, series, region, light=0., colour=0., angle=0.):
        """Add a time series to one region, split over the three axes."""
        u, w = colour*math.cos(angle), colour*math.sin(angle)
        for axis, k in ((self.light, light), (self.warm, u), (self.green, w)):
            if k:
                axis[region] = [a+k*b for a, b in zip(axis[region], series)]

    def bump(self, start, end, rise, fall):
        """Smooth 0-1-0 shape as (first frame, values)."""
        i, j = bisect_left(self.times, start), bisect_left(self.times, end+fall)
        return i, [smooth((t-start)/rise)*(1-smooth((t-end)/fall)) for t in self.times[i:j]]

    def face_change(self, start, end, rise, fall, light, colour, wobble=.005):
        """A glance, an expression or a head turn. Regions move independently."""
        rng = self.rng
        i, shape = self.bump(start, end, rise, fall)
        for r in range(3):
            k = rng.uniform(*light)*rng.choice((-1, 1))
            c, angle = rng.uniform(*colour), rng.uniform(0, TAU)
            shake = drift(rng, len(shape), .15, wobble)
            for m, (s, q) in enumerate(zip(shape, shake)):
                self.light[r][i+m] += k*s
                self.warm[r][i+m] += s*(c+q)*math.cos(angle)
                self.green[r][i+m] += s*(c+q)*math.sin(angle)

    def camera_step(self, start, factors, ramp=0., back=None):
        """White-balance or exposure step, for good or until `back`."""
        i = bisect_left(self.times, start)
        for c, f in enumerate(factors):
            if f != 1:
                g = self.gain[c]
                for m in range(i, self.n):
                    t = self.times[m]
                    level = 1. if ramp <= 0 else min(1., (t-start)/ramp)
                    if back is not None and t >= back:
                        level = 0. if ramp <= 0 else max(0., 1-(t-back)/ramp)
                    g[m] *= 1+(f-1)*level

    def white_balance(self, start, size=(.03, .12), back=None):
        rng = self.rng
        k = rng.uniform(*size)*rng.choice((-1, 1))
        self.camera_step(start, (1+k, 1+rng.uniform(-.01, .01), 1-k), rng.uniform(0, .25), back)

    def exposure(self, start, back=None):
        k = 1+self.rng.uniform(.04, .10)*self.rng.choice((-1, 1))
        self.camera_step(start, (k, k, k), self.rng.uniform(0, .25), back)


def frame_times(rng, seconds, varying):
    if not varying:
        return [i/FPS for i in range(seconds*FPS)]
    t, phase, cycle, out = 0., rng.uniform(0, TAU), rng.uniform(22, 26), [0.]
    while True:
        t += 1/(24+6*math.sin(TAU*t/cycle+phase))
        if t >= seconds-.01:
            break
        out.append(t+rng.uniform(-.008, .008))
    for at in (rng.uniform(12, 28), rng.uniform(32, 52)):
        end = at+rng.uniform(.15, .45)
        out = [t for t in out if not at < t < end]
    return out


def lose_face(scene, rng, start, length, lost, events):
    """A head turn. The detector looks every 0.24 s, so it notices late both ways."""
    end = start+length
    scene.face_change(start-.25, end, .25, .25, (.04, .10), (.01, .03))
    for r in range(3):  # The head does not return to exactly the same place.
        i = bisect_left(scene.times, end)
        k, c = rng.uniform(-.01, .01), rng.uniform(-.003, .003)
        for m in range(i, scene.n):
            scene.light[r][m] += k
            scene.warm[r][m] += c
    lost.append((start+rng.uniform(0, .24), end+rng.uniform(0, .24)))
    events.append(("lost", start-.25, lost[-1][1]))


def tracked(scene, rng, start, events, glance=None):
    """A disturbance of 1-3 s during which the face stays detected."""
    end = start+rng.uniform(1, 3)
    glance = rng.random() < .5 if glance is None else glance
    light, colour = ((.04, .10), (.01, .03)) if glance else ((.02, .06), (.005, .02))
    fall = rng.uniform(.3, .6)
    scene.face_change(start, end, rng.uniform(.3, .6), fall, light, colour)
    events.append(("glance" if glance else "expression", start, end+fall))


def make(name, seed, eventful=True, stress=None):
    """Build one session. The same arguments always give the same session.

    `stress` makes it harder than planned: "dim" (weaker pulse, twice the sensor noise), "restless"
    (twice the rate variation), "busy" (five more disturbances) or "alike" (a newcomer with nearly
    the same skin).
    """
    _, seconds, pulse = SCENARIOS[name]
    rng = Random(f"short-window/{name}/{seed}")
    times = frame_times(rng, seconds, name == "vfr")
    scene, n = Scene(rng, times), len(times)
    lost, events, decoy, switch, left = [], [], None, None, None
    breath = rng.uniform(.20, .33)

    # Skin, light and sensor.
    strength, sensor = rng.uniform(.55, 1.), rng.uniform(.25, .45)
    shared, own, memory = rng.uniform(.0010, .0020), rng.uniform(.0008, .0018), .3
    steady, unsteady = .005, .0035
    if name == "low_snr":
        strength, sensor = rng.uniform(.30, .45), .65
    elif name == "n_noise":
        sensor, shared, own, steady, unsteady = rng.uniform(.25, .65), 0., 0., 0., 0.
    elif name == "n_photo":
        # Codec noise: short memory, partly shared between blocks of the picture.
        total, part = rng.uniform(.0010, .0025), rng.uniform(.4, .8)
        shared, own, memory = total*math.sqrt(part), total*math.sqrt(1-part), rng.uniform(.06, .20)
        sensor, steady, unsteady = rng.uniform(.10, .20), .004, .001
    elif name == "n_coloured":
        total, part = rng.uniform(.003, .008), rng.uniform(.4, .8)
        shared, own, memory = total*math.sqrt(part), total*math.sqrt(1-part), rng.uniform(.15, .50)
    elif name == "n_hunting":
        unsteady = rng.uniform(.010, .020)
    if stress == "dim":
        strength, sensor = .6*strength, 2*sensor
    if steady:
        room, angle = drift(rng, n, 4, steady), rng.uniform(0, math.pi)
        for r in range(3):
            scene.add(room, r, light=1)
            scene.add(drift(rng, n, 3, unsteady), r, light=1)
        scene.back = [.5*v for v in room]
    if shared or own:
        common = drift(rng, n, memory, shared)
        for r in range(3):
            scene.add(common, r, colour=1, angle=angle)
            scene.add(drift(rng, n, memory, own), r, colour=1, angle=angle+rng.uniform(-.6, .6))

    # Breathing moves every live face a little.
    if pulse:
        strong = name == "breathing"
        size = rng.uniform(.010, .025) if strong else rng.uniform(.002, .005)
        second = rng.uniform(.35, .60) if strong else rng.uniform(.10, .30)
        a, b, angle = rng.uniform(0, TAU), rng.uniform(0, TAU), rng.uniform(0, TAU)
        chest = [math.sin(TAU*breath*t+a)+second*math.sin(2*TAU*breath*t+b) for t in times]
        for r in range(3):
            k = size*rng.uniform(.4, 1.)
            scene.add(chest, r, light=k, colour=.12*k, angle=angle)
        t = rng.uniform(0, 5)
        while t < seconds-1:  # Blinks.
            i, shape = scene.bump(t, t+.1, .08, .12)
            for r, k in enumerate((rng.uniform(0, .003), rng.uniform(.002, .008), rng.uniform(.002, .008))):
                for m, s in enumerate(shape):
                    scene.light[r][i+m] -= k*s
                    scene.warm[r][i+m] += .2*k*s
            t += rng.uniform(3, 6)

    # Periodic sway and light.
    if name in ("sway_pulse", "n_sway", "n_flicker"):
        if name == "sway_pulse":
            hz = (.35, .7, 1.1, 1.5)[seed % 4]
        elif name == "n_sway":
            hz = SWAYS[seed % 10]
        else:
            hz = rng.uniform(.8, 2.5)
        decoy, a, b = hz*60, rng.uniform(0, TAU), rng.uniform(0, TAU)
        if name == "n_flicker":
            size = rng.uniform(.003, .015)
            wave = [math.sin(TAU*hz*t+a) for t in times]
            tint, angle = rng.uniform(.1, .3), rng.uniform(0, TAU)
            for r in range(3):  # Light from one side reaches the regions unequally.
                k = rng.uniform(.4, 1.)
                scene.add(wave, r, light=size*k, colour=size*k*tint, angle=angle)
            scene.back = [v+size*w for v, w in zip(scene.back, wave)]
        else:
            second = rng.uniform(.15, .30)
            wave = [math.sin(TAU*hz*t+a)+second*math.sin(2*TAU*hz*t+b) for t in times]
            size, tint, angle = .003*(20/3)**rng.random(), rng.uniform(.0015, .0045), rng.uniform(0, TAU)
            nod = rng.random() < .5  # All regions brighten together, or each its own way.
            for r in range(3):
                k = rng.uniform(.4, 1.)
                sign = 1 if nod else rng.choice((-1, 1))
                scene.add(wave, r, light=size*k*sign, colour=tint*k, angle=angle)
    if name == "n_hunting":
        hz, size = rng.uniform(.75, 1.75), rng.uniform(.025, .055)
        decoy, a, ramp = hz*60, rng.random(), rng.uniform(.01, .10)
        edge = 2*ramp*hz
        for i, t in enumerate(times):
            u = 2*((hz*t+a) % 1)  # Two half cycles, each with a short ramp and a flat part.
            v = (-1+2*min(1, u/edge)) if u < 1 else (1-2*min(1, (u-1)/edge))
            scene.gain[0][i] *= 1+size*v
            scene.gain[2][i] *= 1-size*v

    # Single events.
    if not eventful:
        pass
    elif name in ("owner_like", "n_noise", "n_photo", "n_coloured", "n_hunting"):
        lose_face(scene, rng, rng.uniform(22, 27), rng.uniform(1, 3), lost, events)
        at = rng.uniform(48, 54)
        scene.white_balance(at)
        events.append(("step", at, at))
        tracked(scene, rng, rng.uniform(62, 68), events)
        if stress == "busy":
            for at in (8, 34, 41, 57, 75):
                tracked(scene, rng, at+rng.uniform(-1, 1), events)
    elif name == "awb_jumps":
        for low, high in ((13, 18), (28, 34), (44, 50)):
            at = rng.uniform(low, high)
            back = at+rng.uniform(1, 3) if rng.random() < .5 else None
            (scene.white_balance if rng.random() < .7 else scene.exposure)(at, back=back)
            events.append(("step", at, back or at))
    elif name == "head_turns":
        for low, high in ((15, 20), (36, 42)):
            lose_face(scene, rng, rng.uniform(low, high), rng.uniform(1, 3), lost, events)
    elif name == "expressions":
        for low, high in ((13, 17), (28, 33), (44, 49)):
            tracked(scene, rng, rng.uniform(low, high), events)
    elif name == "switch":
        lose_face(scene, rng, rng.uniform(32, 38), rng.uniform(1, 3), lost, events)
        left, switch = lost[0]
    elif name == "swap":  # Same place, no lost face. Only the skin and the pulse change.
        left = switch = rng.uniform(32, 38)
        events.append(("swap", switch, switch))

    # Pulse.
    beats, waves = [], []
    if pulse:
        rates = OWNER_RATES if name == "owner_like" else RATES
        turn = seed+list(SCENARIOS).index(name)  # So that few seeds still cover all rates.
        bpm = rates[turn % len(rates)]+rng.uniform(-2, 2)
        second, ramp = rng.uniform(.15, .35), None
        if name == "ramp":
            change = rng.uniform(15, 30)*(1 if bpm < 80 else -1)
            ramp = rng.uniform(12, 20), rng.uniform(15, 30), change
        elif name == "harmonic":
            bpm, second = 57+6*(seed % 4)+rng.uniform(-1, 1), rng.uniform(.60, .95)
        elif name == "sway_pulse":
            while min(abs(bpm-decoy), abs(bpm-2*decoy)) < 15:
                bpm = rng.uniform(58, 108)
        wander = 2 if stress == "restless" else 1
        beats.append(heart(rng, seconds, bpm, breath, ramp, wander))
        if switch is not None:
            other = bpm+rng.uniform(18, 40)*(1 if bpm < 78 else -1)
            beats.append(heart(rng, seconds, other, breath, None, wander))
            if name == "swap" and seed % 2:
                beats[1] = None  # Not a person but a picture, so any later number is false.
        third, a, b = rng.uniform(.03, .10), rng.uniform(0, TAU), rng.uniform(0, TAU)
        for person in beats:
            if person is None:
                waves.append([0.]*n)
                continue
            wave = []
            for t in times:
                x = t*10
                i = int(x)
                p = TAU*(person[i]+(x-i)*(person[i+1]-person[i]))
                wave.append(math.sin(p)+second*math.sin(2*p+a)+third*math.sin(3*p+b))
            waves.append(wave)
        if switch is not None:
            i = bisect_left(times, (left+switch)/2)
            waves = [waves[0][:i]+waves[1][i:]]
            for c in range(3):  # Slightly different skin.
                k = 1+(.01 if stress == "alike" else .04)*rng.uniform(-1, 1)
                scene.gain[c] = scene.gain[c][:i]+[g*k for g in scene.gain[c][i:]]

    colors, gauss = [], rng.gauss
    for r in range(3):
        beat = strength*rng.uniform(.9, 1.15)
        for c in range(3):
            base = BASE[c]+OFFSET[r][c]
            w, g = ((1, -.5), (0, 1), (-1, -.5))[c]
            still = [1+a+w*b+g*d for a, b, d in zip(scene.light[r], scene.warm[r], scene.green[r])]
            if waves:
                k = beat*PULSE[c]
                still = [v+k*p for v, p in zip(still, waves[0])]
            colors.append([base*v*q+gauss(0, sensor) for v, q in zip(still, scene.gain[c])])
    background = [120*(1+v)*q+gauss(0, .05) for v, q in zip(scene.back, scene.gain[1])]
    return Session(name, seed, seconds, times, colors, background, lost, beats, pulse, switch, left,
                   events, decoy)
