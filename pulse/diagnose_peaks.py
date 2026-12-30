"""Aggregate diagnostics only, never adjust benchmark labels or expose rows."""
from collections import Counter
import hashlib
import json
from pathlib import Path

import av
import numpy as np

import candidate
from compare_v04 import PRIOR, TEST, verify
from context_v04 import evidence, sequence, SETTINGS
from expand import ROOT, FIT, REPLAY, FRESH
from fit_v04 import PACKAGE, examples, folded, transformed
import pulse
from pulse import BPM
import train
import v04
from verify_pairs import check
from regional import peaks

GROUPS = {'replay41': FRESH, 'replay23': REPLAY, 'replay49': TEST}
NAMES = ('expanded', 'single', 'offline')


def verify_all():
    verify()
    for line in Path('context.sha256').read_text().splitlines():
        digest, file = line.split()
        if hashlib.sha256(Path(file).read_bytes()).hexdigest() != digest:
            raise ValueError(file)


def batches(ranks, development=False):
    if development != (list(ranks) == FIT) or (not development and set(ranks).intersection(FIT)):
        raise ValueError('Split mismatch')
    for rank in ranks:
        check(rank)
    rows = list(examples(ranks))
    if development:
        valid = [r for r in rows if r[4] is not None]
        old = folded(valid)
        new = folded(transformed(valid))
    else:
        old = [pulse.load_model(PRIOR/'checkpoint')]*4
        new = [v04.load_model(PACKAGE/'checkpoint')]*4
    for i in range(0, len(rows), 8):
        block = rows[i:i+8]
        r, c = block[0][:2]
        assert [a[:3] for a in block] == [(r, c, j) for j in range(8)]
        assert c == train.CODECS[(i//8) % 3]
        labels = [a[3] for a in block]
        if c == 'avi':
            reference = labels
        assert reference == labels
        xs = [a[4] for a in block]
        w, z = old[r % 4], new[r % 4]
        for row, context in zip(block, sequence(xs, z, SETTINGS)):
            x = row[4]
            estimates = [None]*3 if x is None else [
                candidate.estimate(x, w)['bpm'], v04.estimate(x, z)['bpm'], context['bpm']]
            yield (*row[:5], estimates, w, z)


def offsets(ppg, j):
    times = np.arange(len(ppg))/29.9
    for delta in (-2, -1, 1, 2):
        grid = pulse.GRID + 20*j + delta
        if grid[0] >= 0 and grid[-1] <= times[-1]:
            yield int(BPM[pulse.power(np.interp(grid, times, ppg))[BPM].argmax()])


def classify(scores, label, estimate, shifted):
    if any(abs(y-estimate) <= 5 for y in shifted):
        return 'offset_sensitive'
    ordered = peaks(scores)
    near = abs(BPM-label) <= 5
    if any(near[k] for k in ordered[:5]):
        return 'top_five'
    local = (scores > np.r_[-np.inf, scores[:-1]]) & (scores >= np.r_[scores[1:], -np.inf])
    return 'other_peak' if (near & local).any() else 'absent'


def votes(x, bpm):
    regional = BPM[x[3][BPM, 1:4].argmax(0)]
    return int(np.sum(abs(regional-bpm) <= 5))


def diagnose(groups):
    result = {k: Counter() for k in (*NAMES, 'target_five', 'new_single_avi', 'new_offline_avi')}
    for group, ranks in groups.items():
        for r, c, j, y, x, estimates, w, z in batches(ranks):
            if j == 0 and c == 'avi':
                ppg = np.load(ROOT/f'{r}.npy', allow_pickle=False)
                with av.open(str(ROOT/f'{r}.avi')) as video:
                    rate = float(video.streams.video[0].average_rate)
            for i, bpm in enumerate(estimates):
                if bpm is None:
                    continue
                dest = [result[NAMES[i]]]
                if abs(bpm-y) <= 5:
                    dest[0]['accurate'] += 1
                    dest[0]['accurate_majority'] += int(votes(x, bpm) >= 2)
                if abs(bpm-y) <= 10:
                    continue
                if group == 'replay41' and i == 0:
                    dest.append(result['target_five'])
                if i and c == 'avi' and (estimates[0] is None or abs(estimates[0]-y) <= 10):
                    dest.append(result['new_'+NAMES[i]+'_avi'])
                scores = ((x[0] @ w) * np.clip(BPM/90., .4, 1.5)**candidate.TILT if not i
                          else evidence(x, z, (v04.TILT if i == 1 else SETTINGS[0])))
                assert int(BPM[scores.argmax()]) == bpm
                kind = classify(scores, y, bpm, offsets(ppg, j))
                for counts in dest:
                    counts['misses'] += 1
                    counts[kind] += 1
                    counts['header_diff_over_1hz'] += int(abs(rate-29.9) > 1)
                    counts['miss_majority'] += int(votes(x, bpm) >= 2)
                    counts['reference_majority'] += int(votes(x, y) >= 2)
    return result


if __name__ == '__main__':
    verify_all()
    print(json.dumps(diagnose(GROUPS), indent=2))
