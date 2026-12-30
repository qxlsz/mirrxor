"""POS pulse windows of any length, with blocks that can be left out.

Standard-library port of macpulse/features.py and macpulse/pos_decoder.py, plus the web app's
estimate() in webapp/public/camera.js. Works on 10 Hz samples instead of 30 Hz.

POS scales each 1.6 s block by its own mean and adds overlapping blocks. The sum is a weighted
sum of the colours, so running totals of the block weights give any window at once. Leaving
out a block means setting its weights to zero, which keeps the time axis.
"""
from bisect import bisect_left
from itertools import accumulate
import math
from operator import mul
from statistics import median

try:
    from math import sumprod as dot  # Python 3.12 or later.
except ImportError:
    def dot(a, b):
        return sum(map(mul, a, b))

RATE = 10  # Samples per second.
BLOCK = 16  # 1.6 s, as shipped.
LOW, HIGH = 42, 180  # Search band in BPM.
CONFIRM = 5  # Clean seconds after a disturbance that must show the same pulse by themselves.
OUTLIER = 2.5  # A block that moves this many times more than the median block is left out.
EXTRA = 12  # Table rows below 30 BPM, for power at half the rate.
GRID = 3*RATE  # Rate of the finer grid used by the two raw-colour checks.
# Step limits for ln(R/G), ln(B/G), ln(R/B), ln(G), for means of 6 and 10 fine samples. As shipped.
STEPS = ((6, (.022, .022, .035, .035)), (10, (.020, .020, .032, .030)))


class Bins:
    """Frequency grid for windows of `seconds`: three points per 60/seconds BPM, from 30 to 210."""

    made = {}

    def __new__(cls, seconds):
        if seconds not in cls.made:
            self = cls.made[seconds] = super().__new__(cls)
            self.seconds, self.size = seconds, seconds*RATE
            self.step = 20/seconds
            self.count = 9*seconds+1
            half = self.size//2
            self.cos, self.sin = [], []
            for j in range(-EXTRA, self.count):
                w = 2*math.pi*(30+j*self.step)/60/RATE
                self.cos.append([math.cos(w*(m+.5)) for m in range(half)])
                self.sin.append([math.sin(w*(m+.5)) for m in range(half)])
            self.first = math.ceil((LOW-30)/self.step-1e-9)
            self.last = math.floor((HIGH-30)/self.step+1e-9)
            self.rows = {}
        return cls.made[seconds]

    def coarse(self, n, wide=False):
        """Enough grid points for a stretch of n samples, in the band or everywhere: (points, cos, sin)."""
        step = max(1, 2*self.size//n)
        if (step, wide) not in self.rows:
            j = range(0, self.count, step) if wide else range(self.first+self.first % 2, self.last+1, step)
            self.rows[step, wide] = j, [self.cos[i+EXTRA] for i in j], [self.sin[i+EXTRA] for i in j]
        return self.rows[step, wide]

    def bpm(self, j):
        return 30+j*self.step

    def at(self, folded, j):
        """Real and imaginary part at grid point j."""
        return dot(folded[0], self.cos[j+EXTRA]), dot(folded[1], self.sin[j+EXTRA])

    def power(self, folded, j):
        a, b = self.at(folded, j)
        return a*a+b*b


HANN = {}


def hann(n):
    if n not in HANN:
        HANN[n] = [.5-.5*math.cos(2*math.pi*i/(n-1)) for i in range(n)]
    return HANN[n]


def fold(wave, size, start=0):
    """Taper `wave`, place it at `start` in a window of `size` and fold it around the centre."""
    n = len(wave)
    mean = sum(wave)/n
    x = [(v-mean)*h for v, h in zip(wave, hann(n))]
    if n < size:
        x = [0.]*start+x+[0.]*(size-start-n)
    right, left = x[size//2:], x[size//2-1::-1]
    return [a+b for a, b in zip(right, left)], [a-b for a, b in zip(right, left)]


def refine(low, mid, high):
    """Position of a peak between grid points, from a parabola through three log powers."""
    if min(low, mid, high) <= 0:
        return 0.
    a, b, c = math.log(low), math.log(mid), math.log(high)
    bend = a-2*b+c
    return max(-.5, min(.5, .5*(a-c)/bend)) if bend < 0 else 0.


def powers(folded, rows):
    a, b = folded
    return [dot(a, c)**2+dot(b, s)**2 for c, s in zip(rows[1], rows[2])]


def band_peak(bins, folded, n):
    """Peak rate in the band and the band's summed power, for a stretch of n samples."""
    rows = bins.coarse(n)
    p, points = powers(folded, rows), rows[0]
    i = max(range(len(p)), key=p.__getitem__)
    shift = refine(p[i-1], p[i], p[i+1]) if 0 < i < len(p)-1 else 0.
    return bins.bpm(points[i]+points.step*shift), points.step*sum(p)


def block_weights(r, g, b):
    """POS weights of every full block, the spread of its output and that of its brightness."""
    base = [sum(x)/len(x) for x in (r, g, b)]
    r0, g0, b0 = ([v-m for v in x] for x, m in zip((r, g, b), base))
    sums = [list(accumulate(x, initial=0.)) for x in (
        r0, g0, b0, map(mul, r0, r0), map(mul, g0, g0), map(mul, b0, b0),
        map(mul, r0, g0), map(mul, r0, b0), map(mul, g0, b0))]
    n = BLOCK
    means = [[(hi-lo)/n for lo, hi in zip(s, s[n:])] for s in sums]
    wr, wg, wb, spread, light = [], [], [], [], []
    for mr, mg, mb, rr, gg, bb, rg, rb, gb in zip(*means):
        kr, kg, kb = 1/max(1., base[0]+mr), 1/max(1., base[1]+mg), 1/max(1., base[2]+mb)
        rr = (rr-mr*mr)*kr*kr
        gg = (gg-mg*mg)*kg*kg
        bb = (bb-mb*mb)*kb*kb
        rg = (rg-mr*mg)*kr*kg
        rb = (rb-mr*mb)*kr*kb
        gb = (gb-mg*mb)*kg*kb
        light.append(math.sqrt(max(0., gg)))
        s2 = max(0., gg+bb-2*gb)
        d2 = max(0., gg+bb+4*rr+2*gb-4*rg-4*rb)
        a = math.sqrt(s2)/max(math.sqrt(d2), 1e-9)
        wr.append(-2*a*kr)
        wg.append((1+a)*kg)
        wb.append((a-1)*kb)
        spread.append(math.sqrt(max(0., s2+2*a*(gg-bb-2*rg+2*rb)+a*a*d2)))
    return wr, wg, wb, spread, light


def overlap(colors, weights, blocks):
    """Overlap-add over len(blocks)+15 samples. `blocks` holds 1 for each block to use."""
    n, last = len(blocks)+BLOCK-1, len(blocks)
    out = [0.]*n
    for x, w in zip(colors, weights):
        total = list(accumulate(map(mul, w, blocks), initial=0.))
        total = [0.]*(BLOCK-1)+total+[total[-1]]*(BLOCK-1)
        out = [o+v*(b-a) for o, v, a, b in zip(out, x, total, total[BLOCK:])]
    return [v/BLOCK for v in out]


class Window:
    """One judged window. `rate` is the peak, and the verdicts say what each gate thinks of it."""

    __slots__ = ("seconds", "rate", "share", "reason", "naive", "strict", "confirmed", "start")

    def passes(self, least):
        """The strict gate, with the signal share it needs for this window length."""
        return self.strict and self.share >= least[self.seconds]


class Stream:
    """A session on regular time grids, with everything the decisions need."""

    def __init__(self, session):
        self.session = session
        self.size = session.seconds*RATE
        *fine, back = self._regular(session)
        n = self.size
        *thirds, self.back = ([(a+b+c)/3 for a, b, c in zip(x[::3], x[1::3], x[2::3])] for x in (*fine, back))
        pooled = [[(a+b+c)/3 for a, b, c in zip(thirds[k], thirds[k+3], thirds[k+6])] for k in range(3)]
        self.colors = [pooled]+[thirds[3*r:3*r+3] for r in range(3)]
        self.weights, self.totals, self.full = [], [], []
        self.spreads = []  # Per block: the pooled POS output, then the brightness of each region.
        for x in self.colors:
            *w, spread, light = block_weights(*x)
            self.spreads.append(light if self.weights else spread)
            total = [list(accumulate(v, initial=0.)) for v in w]
            self.weights.append(w)
            self.totals.append(total)
            wave = [0.]*(BLOCK-1)
            wave += [(r*(a1-a0)+g*(b1-b0)+b*(c1-c0))/BLOCK for r, g, b, a0, a1, b0, b1, c0, c1 in zip(
                x[0][BLOCK-1:], x[1][BLOCK-1:], x[2][BLOCK-1:], total[0], total[0][BLOCK:],
                total[1], total[1][BLOCK:], total[2], total[2][BLOCK:])]
            self.full.append(wave)
        self.lost = [(math.floor(a*RATE), math.ceil(b*RATE)) for a, b in session.lost]
        steps = set()  # Searched between lost faces, because history restarts there.
        for a, b in zip([0]+[b for _, b in self.lost], [a for a, _ in self.lost]+[n]):
            for i, start, end in self._find_steps([x[3*a:3*b] for x in fine]):
                for j in {i//3, (i+2)//3}:  # A step inside a sample spoils that sample too.
                    steps.add((a+j, a+math.ceil(start/3), a+math.ceil(end/3)))
        self.steps = sorted(steps)  # Position, then from when until when it counts.
        # Running totals for the two checks on raw colours.
        self.raw = []
        for c in range(3):
            regions = fine[c], fine[c+3], fine[c+6]
            y = [(a+b+d)/3 for a, b, d in zip(*regions)]
            m = sum(y)/len(y)
            y = [v-m for v in y]
            regions = [[v-m for v in x] for x in regions]
            self.raw.append((
                list(accumulate(y, initial=0.)),
                [list(accumulate(map(mul, y, y[k:]), initial=0.)) for k in range(4)],
                [list(accumulate(x, initial=0.)) for x in regions],
                list(accumulate((a*a+b*b+d*d for a, b, d in zip(*regions)), initial=0.))))
        self.cache = {}

    def _regular(self, s):
        """Linear interpolation to 30 Hz, as shipped. Frames that already sit on the grid pass through."""
        n = s.seconds*GRID
        if len(s.times) == n and abs(s.times[-1]-(n-1)/GRID) < 1e-9:
            return s.colors+[s.background]
        spots, j, times = [], 0, s.times
        for i in range(n):
            t = i/GRID
            while j+2 < len(times) and times[j+1] < t:
                j += 1
            spots.append((j, max(0., min(1., (t-times[j])/(times[j+1]-times[j])))))
        return [[x[j]+w*(x[j+1]-x[j]) for j, w in spots] for x in s.colors+[s.background]]

    def _find_steps(self, colors):
        """White-balance and exposure steps, as in detect_awb_step.

        Yields the first new sample and the samples from and before which the finding holds. A
        steady slope is taken off using both sides, or one side until the other has arrived.
        """
        if len(colors[0]) < 24:
            return
        logs = [[math.log(max(1., v)) for v in x] for x in colors]
        axes = [[None]*3 for _ in range(4)]
        for r in range(3):
            red, green, blue = logs[3*r:3*r+3]
            axes[0][r] = [a-b for a, b in zip(red, green)]
            axes[1][r] = [a-b for a, b in zip(blue, green)]
            axes[2][r] = [a-b for a, b in zip(red, blue)]
            axes[3][r] = green
        early = 8*GRID  # No arm decides sooner, so the noise estimate never looks ahead.
        for k, regions in enumerate(axes):
            noise = []
            for x in regions:
                widest = 1e-4
                for lag in (1, 2):
                    d = [b-a for a, b in zip(x[:early], x[lag:early])]
                    m = median(d)
                    widest = max(widest, median([abs(v-m) for v in d])/.6744897501960817/math.sqrt(2))
                noise.append(widest)
            totals = [list(accumulate(x, initial=0.)) for x in regions]
            for w, limits in STEPS:
                rows = []
                for total in totals:
                    m = [(b-a)/w for a, b in zip(total, total[w:])]
                    rows.append([b-a for a, b in zip(m, m[w:])])
                scale = math.sqrt(2/w)
                all3 = [max(limits[k], 3.8*v*scale) for v in noise]
                two = [max(limits[k], 4.6*v*scale) for v in noise]
                x, y, z = all3
                for i, (a, b, c) in enumerate(zip(*rows)):  # A slope can only shrink a jump.
                    up = (a > x)+(b > y)+(c > z) > 1
                    if up or (a < -x)+(b < -y)+(c < -z) > 1:
                        sign = 1 if up else -1
                        for late, start, end in ((False, i+2*w, i+3*w), (True, i+3*w, len(colors[0])+99)):
                            jumps = [self._jump(row, i, w, sign, late) for row in rows]
                            if (all(v > lim for v, lim in zip(jumps, all3))
                                    or sum(v > lim for v, lim in zip(jumps, two)) > 1):
                                yield i+w, start, end

    @staticmethod
    def _jump(row, i, w, sign, late):
        """The mean after minus the mean before, less any steady slope the same way."""
        sides = [row[i-w]] if i >= w else []
        if late and i+w < len(row):
            sides.append(row[i+w])
        slope = max(0., sign*sum(sides)/len(sides)) if sides else 0.
        value = sign*row[i]
        return max(0., value-slope) if value > 0 else value

    # History.

    def face(self, t):
        i = t*RATE
        return not any(a <= i < b for a, b in self.lost)

    def history(self, t, bridge=0.):
        """First usable sample at time t. Gaps of up to `bridge` seconds do not reset it."""
        start = 0
        for (_, b), (began, ended) in zip(self.lost, self.session.lost):
            if b <= t*RATE and ended-began > bridge:
                start = b
        return start

    def stepped(self, a, b):
        """Steps strictly inside samples a to b, as far as they can be known at b."""
        inside = self.steps[bisect_left(self.steps, (a+1,)):bisect_left(self.steps, (b,))]
        return [i for i, start, end in inside if start <= b < end]

    # Windows.

    def usable(self, a, b):
        """Which blocks of samples a to b to keep, as 1 or 0."""
        key = a, b, "usable"
        if key not in self.cache:
            self.cache[key] = self._usable(a, b)
        return self.cache[key]

    def _usable(self, a, b):
        keep = [1]*(b-a-BLOCK+1)
        for i in self.stepped(a, b):
            for c in range(max(a, i-BLOCK+1), min(b-BLOCK, i-1)+1):
                keep[c-a] = 0
        for lo, hi in self.lost:
            for c in range(max(a, lo-BLOCK+1), min(b-BLOCK, hi-1)+1):
                keep[c-a] = 0
        if any(keep):
            limits = []
            for spread in self.spreads:
                spread = spread[a:b-BLOCK+1]
                limits.append((spread, OUTLIER*median([s for s, k in zip(spread, keep) if k])))
            for spread, limit in limits:
                if max(spread) > limit:
                    keep = [k if s <= limit else 0 for s, k in zip(spread, keep)]
        return keep

    def admissible(self, keep, least):
        """Lost seconds if a masked window may be judged, else None."""
        n = len(keep)+BLOCK-1
        cover = self.cover(keep)
        lost = (len(keep)-sum(keep))/len(keep)*n/RATE
        if n/RATE-lost < least-1e-9 or lost > .4*n/RATE or not any(cover[-BLOCK:]):
            return None
        run = worst = 0
        for c in cover:
            run = 0 if c else run+1
            worst = max(worst, run)
        return None if worst > 4*RATE else lost

    @staticmethod
    def cover(keep):
        """How many kept blocks lie over each sample."""
        total = [0]*(BLOCK-1)+list(accumulate(keep, initial=0))
        total += [total[-1]]*(BLOCK-1)
        return [b-a for a, b in zip(total, total[BLOCK:])]

    def waves(self, a, b, keep=None):
        """POS waves of the pooled colour and the three regions."""
        if keep is not None:
            return [overlap([v[a:b] for v in x], [v[a:b-BLOCK+1] for v in w], keep)
                    for x, w in zip(self.colors, self.weights)]
        out, edge = [], BLOCK-1
        for (r, g, b_), (p, q, s), full in zip(self.colors, self.totals, self.full):
            p0, q0, s0 = p[a], q[a], s[a]
            left = [(r[i]*(p[i+1]-p0)+g[i]*(q[i+1]-q0)+b_[i]*(s[i+1]-s0))/BLOCK for i in range(a, a+edge)]
            p0, q0, s0 = p[b-edge], q[b-edge], s[b-edge]
            right = [(r[i]*(p0-p[i-edge])+g[i]*(q0-q[i-edge])+b_[i]*(s0-s[i-edge]))/BLOCK for i in range(b-edge, b)]
            out.append(left+full[a+edge:b-edge]+right)
        return out

    def raw_checks(self, a, b, keep=None):
        """Slowness and region agreement of the raw colours, each clean stretch around its own mean.

        A clean stretch is a run of kept blocks, so no level change can hide inside one.
        """
        parts, start = [], None
        for i, k in enumerate((keep or [1]*(b-a-BLOCK+1))+[0]):
            if k and start is None:
                start = i
            elif not k and start is not None:
                parts.append((3*(a+start), 3*(a+i+BLOCK-1)))
                start = None
        slow, common = 0., 0.
        for y, lags, regions, squares in self.raw:
            energy, shifted, spread = 0., [0.]*3, 0.
            for lo, hi in parts:
                n = hi-lo
                m = (y[hi]-y[lo])/n
                e = lags[0][hi]-lags[0][lo]-n*m*m
                energy += e
                spread += squares[hi]-squares[lo]-sum((x[hi]-x[lo])**2 for x in regions)/n
                for k in (1, 2, 3):
                    shifted[k-1] += (lags[k][hi-k]-lags[k][lo]+(n-k)*m*m
                                     - m*(y[hi-k]-y[lo]+y[hi]-y[lo+k]))
            slow = max(slow, max(map(abs, shifted))/max(energy, 1e-10))
            common = max(common, 3*energy/max(spread, 1e-12))
        return slow, common

    def judge(self, a, b, keep=None):
        """Peak rate of samples a to b and the verdict of each gate."""
        key = a, b, keep is not None
        if key not in self.cache:
            self.cache[key] = self._judge(a, b, keep)
        return self.cache[key]

    def _judge(self, a, b, keep):
        seconds = (b-a)//RATE
        bins = Bins(seconds)
        out = Window()
        out.seconds, out.strict, out.confirmed, out.start = seconds, False, keep is None, a
        waves = self.waves(a, b, keep)
        size = bins.size
        whole = fold(waves[0], size)
        rows = bins.coarse(size, wide=True)
        p = dict(zip(rows[0], powers(whole, rows)))  # Every second point, then all points near the peaks.
        band = [j for j in p if bins.first <= j <= bins.last]
        total = max(2*sum(map(p.get, band)), 1e-15)

        def fill(points):
            for j in points:
                if j not in p:
                    p[j] = bins.power(whole, j)

        k = max(band, key=p.__getitem__)
        fill((k-1, k+1))
        k = max((j for j in (k-1, k, k+1) if bins.first <= j <= bins.last), key=p.__getitem__)
        fill(range(k-4, k+5))
        rate = bins.bpm(k+refine(p[k-1], p[k], p[k+1]))
        out.rate = bpm = round(rate)
        local = sum(p[j] for j in range(k-3, k+4))
        out.share = share = local/total
        top = max(rows[0], key=p.__getitem__)
        if not bins.first <= top <= bins.last:
            fill(j for j in (top-1, top+1) if 0 <= j < bins.count)
            top = max((j for j in (top-1, top, top+1) if j in p), key=p.__getitem__)
        outside, height = not bins.first <= top <= bins.last, p[top]/total
        narrow = self._narrow(p, k, bins.step)/total/bins.step
        slow, common = self.raw_checks(a, b, keep)
        flat = math.sqrt(sum(v*v for v in waves[0])/size) < 1e-4

        def early(height, share):
            return ("flat" if flat else
                    "outside_band" if outside and height >= .12 else
                    "edge" if not 55 <= bpm <= 165 or (bpm < 63 and share < .35) else
                    "temporal_noise" if slow < .3 else
                    "spatial_correlation" if not .45 <= common <= .90 else None)

        out.reason, out.naive = early(height, share), early(height/bins.step, narrow)
        if out.reason and out.naive:
            return out

        # Regions: phase agreement near the peak, and each region's own share and peak.
        regions = [fold(w, size) for w in waves[1:]]
        near = range(k-3, k+4)
        parts = [[bins.at(f, j) for j in near] for f in regions]
        phase = 0.
        for i in range(1, 6):
            re, im = sum(q[i][0] for q in parts), sum(q[i][1] for q in parts)
            phase = max(phase, (re*re+im*im)/max(3*sum(q[i][0]**2+q[i][1]**2 for q in parts), 1e-15))
        shares, votes, slack = [], 0, 100/seconds
        for f, q in zip(regions, parts):
            peak, band = band_peak(bins, f, size)
            shares.append(sum(x*x+y*y for x, y in q)/max(band, 1e-15))
            votes += abs(peak-rate) <= slack
        quality = median(shares)

        # Halves with equal clean support.
        if keep is None:
            cut = size//2
        else:
            covered = list(accumulate(self.cover(keep)))
            cut = min(max(bisect_left(covered, covered[-1]/2), 2*BLOCK), size-2*BLOCK)
        halves = fold(waves[0][:cut], size, 0), fold(waves[0][cut:], size, cut)
        agree, least = True, None
        for f, n in zip(halves, (cut, size-cut)):
            peak, band = band_peak(bins, f, n)
            agree = agree and abs(peak-rate) <= slack
            q = [bins.power(f, j)/max(band, 1e-15) for j in range(k-2, k+3)]
            least = q if least is None else list(map(min, least, q))
        support = sum(least)

        def late(share, scale):
            return ("unstable" if phase < .4 or support/scale < .012 else
                    "pos_disagreement" if share < .12 else
                    "weak_consensus" if quality*share/out.share < .04
                    or max(share, max(shares)*share/out.share) < .13 else None)

        out.reason = out.reason or late(share, 1)
        out.naive = out.naive or late(narrow, bins.step)
        if out.reason is None and agree and votes >= 2:
            half = round((rate/2-30)/bins.step)
            out.strict = sum(bins.power(whole, j) for j in range(half-3, half+4)) <= .5*local
        if out.strict and keep is not None and keep[-1]:
            out.confirmed = self._confirm(bins, waves, keep, rate)
        return out

    @staticmethod
    def _confirm(bins, waves, keep, rate):
        """Whether the stretch after the last disturbance shows the same pulse by itself.

        At its own length it needs the least signal share of the strict gate, a peak near the
        rate, and two regions that peak there too.
        """
        since = len(keep)-keep[::-1].index(0) if 0 in keep else 0
        seconds = (bins.size-since)/RATE
        if seconds < CONFIRM:
            return False
        slack, votes = max(5, 50/seconds), 0
        for i, wave in enumerate(waves):
            folded = fold(wave[since:], bins.size, since)
            peak, band = band_peak(bins, folded, len(wave)-since)
            near = abs(peak-rate) <= slack
            if i == 0:
                k, reach = round((peak-30)/bins.step), math.ceil(60/seconds/bins.step)
                share = sum(bins.power(folded, j) for j in range(max(k-reach, -EXTRA), min(k+reach, bins.count-1)+1))
                if not near or share < .35*band:
                    return False
            else:
                votes += near
        return votes >= 2

    @staticmethod
    def _narrow(p, k, step):
        """Summed density at -3 to 3 BPM around grid point k, for the unscaled gate."""
        total = 0.
        for d in range(-3, 4):
            x = k+d/step
            i = math.floor(x)
            total += p[i]+(x-i)*(p.get(i+1, p[i])-p[i])
        return total

    # Web app, 20 s only.

    def web(self, a, b):
        """The rate shown by the web app's estimate(), or None."""
        key = a, b, "web"
        if key not in self.cache:
            self.cache[key] = self._web(a, b)
        return self.cache[key]

    def lit(self, a, b, rate):
        """The web app's check for periodic light: the background peaks at the same rate."""
        back = self.back[a:b]
        if deviation(back) <= .1:
            return False
        peak = web_peak(back, b-a)
        return peak is not None and abs(peak-rate) <= 100*RATE/(b-a)

    def _web(self, a, b):
        waves = self.waves(a, b)[1:]
        size = b-a
        pooled = [(x+y+z)/3 for x, y, z in zip(*waves)]
        amount = deviation(pooled)
        if not .0001 <= amount <= .04 or amount < .65*sum(map(deviation, waves))/3:
            return None
        rate = web_peak(pooled, size)
        if rate is None or not 55 <= rate <= 165:
            return None

        def agrees(x, start=0):
            peak = web_peak(x, size, start)
            return peak is not None and abs(peak-rate) <= 5

        if self.lit(a, b, rate):
            return None
        half = size//2
        if not agrees(pooled[:half]) or not agrees(pooled[half:], half):
            return None
        return rate if sum(map(agrees, waves)) >= 2 else None


def deviation(x):
    m = sum(x)/len(x)
    return math.sqrt(sum((v-m)**2 for v in x)/len(x))


def web_peak(wave, size, start=0):
    """peak() in camera.js: a dominant peak between 30 and 210 BPM, or None."""
    bins = Bins(size//RATE)
    f = fold(wave, size, start)
    rows = bins.coarse(len(wave), wide=True)
    p, points = powers(f, rows), rows[0]
    i = max(range(len(p)), key=p.__getitem__)
    best, k = p[i], points[i]
    for j in range(points[i]-points.step+1, points[i]+points.step):
        if 0 <= j < bins.count and j != points[i]:
            v = bins.power(f, j)
            if v > best:
                best, k = v, j
    rival = max(v for j, v in zip(points, p) if abs(j-k) > 10)
    if best <= 0 or best < 1.6*rival or best < .09*points.step*sum(p):
        return None
    return round(bins.bpm(k))
