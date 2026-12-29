"""Bounded one-slot corroboration. See CAUSAL.md for the FIT lock."""
import argparse
from dataclasses import dataclass
from functools import lru_cache
import hashlib
from itertools import permutations
import json
from typing import Optional

from safetensors.numpy import save

from cache import CODECS
import candidate
from compare_expanded import synthetic
from confidence import KINDS
from context_v04 import evidence
from expand import FIT, ROOT
from fit_v04 import examples, folded, transformed
from pulse import BPM
from regions_fit import inventory
from signal_fit import BASE, peaks
import train
import v04
from verify_pairs import check


@dataclass(frozen=True)
class Observation:
    baseline: Optional[int]
    top: tuple
    retained: tuple


def observe(x, weights):
    if x is None:
        return None
    scores = evidence(x, weights, v04.TILT)
    high = scores.max()
    top = tuple(peaks(scores))
    retained = tuple((b, float(scores[b-BPM[0]] / high)) for b in top
                     if high > 0 and 55 <= b <= 165 and scores[b-BPM[0]] >= high/2)
    baseline = v04.estimate(x, weights)['bpm']
    assert baseline is None or baseline == retained[0][0] == top[0]
    return Observation(baseline, top, retained)


class Track:
    def __init__(self):
        self.expected = None
        self.previous = ()

    def step(self, session, slot, obs):
        past = self.previous if self.expected == (session, slot) else ()
        self.expected = (session, slot+1)
        self.previous = () if obs is None else obs.retained
        if obs is None or obs.baseline is None:
            return None, {}
        scores = {}
        for bpm, strength in obs.retained:
            match = max((s for b, s in past if abs(bpm-b) <= 5), default=0.)
            scores[bpm] = strength + .5*match
        return max(scores, key=scores.get), scores


def bounds(obs, scores, label):
    """Diagnostic only. Call on accepted large misses after inference."""
    hits = {b for b in obs.top if abs(b-label) <= 5}
    retained = hits.intersection(scores)
    raw = dict(obs.retained)
    matched = {b for b in retained if scores[b] > raw[b]}
    return [bool(hits), bool(retained), bool(matched), any(scores[b] > 1 for b in matched)]


def grouped():
    if not __debug__ or FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('Require FIT and assertions')
    for rank, avi, npy in inventory():
        for suffix, digest in [('avi', avi), ('npy', npy)]:
            assert hashlib.sha256((ROOT/f'{rank}.{suffix}').read_bytes()).hexdigest() == digest
        check(rank)
    rows = list(examples(FIT))
    assert [(r, c, j) for r, c, j, *_ in rows] == [
        (r, c, j) for r in FIT for c in CODECS for j in range(8)]
    usable = transformed([row for row in rows if row[4] is not None])
    full = train.fit(usable)
    assert hashlib.sha256(save({'ranker': full})).hexdigest() == BASE
    models = folded(usable)
    tracker = Track()
    reports = {}
    outputs = {}
    for c, expected in zip(CODECS, [(101, 95, 1), (53, 49, 3), (4, 1, 2)]):
        counts = [0]*3
        limits = [0]*4
        outputs[c] = []
        for r, codec, j, y, x, _ in rows:
            if codec != c:
                continue
            obs = observe(x, models[r % 4])
            new, scores = tracker.step((r, c), j, obs)
            old = None if obs is None else obs.baseline
            assert (old is None) == (new is None)
            outputs[c].append((j, y, obs is not None, old, new))
            if old is not None:
                error = abs(old-y)
                counts[0] += 1
                counts[1] += error <= 5
                counts[2] += error > 10
                if error > 10:
                    limits = [a+b for a, b in zip(limits, bounds(obs, scores, y))]
        assert tuple(counts) == expected
        reports[c] = dict(baseline=counts, bounds=limits)
    return reports, outputs, models + [full]


def paired(rows):
    result = dict(changed=0, gains=0, losses=0, removed=0, added=0,
                  resets=0, changes=0, accepted_changes=0)
    for arm in ('single', 'sequence'):
        result[arm] = dict(hit=0, stale=0, followup=0, delayed=0)
    for i, (j, y, valid, old, new) in enumerate(rows):
        if j and valid and not rows[i-1][2]:
            result['resets'] += 1
            assert new == old
        change = j and valid and rows[i-1][2] and abs(y-rows[i-1][1]) > 10
        result['changes'] += bool(change)
        if old is None:
            continue
        a, b = abs(old-y), abs(new-y)
        result['changed'] += old != new
        result['gains'] += b <= 5 < a
        result['losses'] += a <= 5 < b
        result['removed'] += b <= 10 < a
        result['added'] += a <= 10 < b
        if not change:
            continue
        result['accepted_changes'] += 1
        for k, arm in enumerate(('single', 'sequence'), 3):
            m = result[arm]
            bpm = rows[i][k]
            m['hit'] += abs(bpm-y) <= 5
            if abs(bpm-y) > 5 and abs(bpm-rows[i-1][1]) <= 5:
                m['stale'] += 1
                if j < 7 and rows[i+1][2] and abs(rows[i+1][1]-y) <= 5:
                    m['followup'] += 1
                    later = rows[i+1][k]
                    m['delayed'] += later is not None and abs(later-y) <= 5
    return result


def controls(weights):
    tones = (60, 90, 120)

    @lru_cache(None)
    def fixture(seed, kind):
        return observe(candidate.features(synthetic(seed, kind)), weights)

    failures = {}
    for kind in KINDS:
        track = Track()
        target = kind if kind in tones else None
        single = sequence = 0
        for seed in range(100):
            obs = fixture(seed, kind)
            new, _ = track.step(kind, seed, obs)
            single += obs.baseline != target
            sequence += new != target
        failures[str(kind)] = [single, sequence]
    steps = dict(single=0, sequence=0, stale=0, gap=0)
    for start, end in permutations(tones, 2):
        for seed in range(100):
            track = Track()
            track.step(0, 0, fixture(seed, start))
            for slot in (1, 2):
                obs = fixture((seed+slot) % 100, end)
                new, _ = track.step(0, slot, obs)
                steps['single'] += obs.baseline != end
                steps['sequence'] += new != end
                steps['stale'] += new is not None and abs(new-start) <= 5
            track.step(0, 3, None)
            obs = fixture(seed, start)
            after, _ = track.step(0, 4, obs)
            assert after == obs.baseline
            steps['gap'] += after != start
    return dict(failures=failures, step_failures=steps)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--consent', required=True, action='store_true')
    parser.parse_args()
    reports, outputs, weights = grouped()
    result = dict(encodes=reports)
    if any(row['bounds'][-1] for row in reports.values()):
        result['paired'] = {c: paired(rows) for c, rows in outputs.items()}
        result['controls'] = [controls(w) for w in weights]
    print(json.dumps(result, indent=2))
