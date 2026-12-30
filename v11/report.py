"""Locked v0.11 gates and paired counts from one finished trial directory. Never prints a row.

    python v11/report.py <trial work directory> [--json out.json]

The gates are those of MANIFEST.md. They are computed here from the private rows, independently of
the ratchet, whose own verdict is reported next to them.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

CODECS = ('avi', '28', '43')
POSITIVE = ('60', '90', '120')
HARD = ('smix30', 'smix50', 'smix60')
TRACKED = {'avi': (224, 101, 95, 1), '28': (224, 53, 49, 3), '43': (224, 4, 1, 2)}


def counts(rows, key):
    errors = [abs(r[key]-r['label']) for r in rows if r[key] is not None]
    return dict(attempts=len(rows), accepted=len(errors), within5=sum(e <= 5 for e in errors),
                over10=sum(e > 10 for e in errors),
                participants=len({r['participant'] for r in rows if r[key] is not None}))


def moves(rows, key):
    """What the candidate did to v0.4's attempts."""
    new = [abs(r[key]-r['label']) for r in rows if r['v04'] is None and r[key] is not None]
    return dict(released=len(new), within5=sum(e <= 5 for e in new), mid=sum(5 < e <= 10 for e in new),
                over10=sum(e > 10 for e in new),
                participants=len({r['participant'] for r in rows if r['v04'] is None and r[key] is not None}),
                changed_or_lost=sum(r['v04'] is not None and r[key] != r['v04'] for r in rows))


def sources(rows, key):
    """Where releases came from: the v0.4 gates the window missed, and whether v0.4 had the same rate."""
    out = {}
    for r in rows:
        if r['v04'] is not None or r[key] is None:
            continue
        spatial = 'spatial_correlation' in r['misses']
        name = 'only the spatial gate' if r['misses'] == ['spatial_correlation'] else \
            'spatial and other gates' if spatial else 'other gates'
        cell = out.setdefault(name, dict(released=0, within5=0, over10=0, new_rate=0))
        error = abs(r[key]-r['label'])
        cell['released'] += 1
        cell['within5'] += error <= 5
        cell['over10'] += error > 10
        cell['new_rate'] += abs(r[key]-r['pick']) > 5
    return out


def noise(rows, key):
    kinds = {}
    for r in rows:
        kind = r.get('kind', 'shuffled')
        cell = kinds.setdefault(kind, dict(total=0, accepted=0, exact=0))
        cell['total'] += 1
        cell['accepted'] += r[key] is not None
        cell['exact'] += kind in POSITIVE and r[key] == int(kind)
    return kinds


def negatives(kinds, only=None):
    names = [k for k in kinds if k not in POSITIVE and (k in only if only else k not in HARD)]
    return dict(total=sum(kinds[k]['total'] for k in names), accepted=sum(kinds[k]['accepted'] for k in names))


def report(work):
    detail = json.loads((work/'detail.json').read_text())
    pairs = json.loads((work/'pairs.json').read_text())
    windows = detail['windows']
    for ours, locked in zip(windows, pairs['windows']):
        if (ours['v04'], ours['v11']) != (locked['v04'], locked['v07']):
            raise ValueError('Scored file differs from the detail file')
    if len(windows) != 672 or len(detail['controls']) != 1300 or len(detail['fresh']) != 1600:
        raise ValueError('Incomplete trial')
    group = {c: [r for r in windows if r['codec'] == c] for c in CODECS}
    group['all'] = windows
    out = dict(windows={c: {k: counts(rows, k) for k in ('v04', 'v11', 'whole')} for c, rows in group.items()},
               moves={c: {k: moves(rows, k) for k in ('v11', 'whole')} for c, rows in group.items()},
               sources={k: sources(windows, k) for k in ('v11', 'whole')})
    suites = {}
    for name in ('controls', 'fresh', 'paired'):
        for key in ('v04', 'v11', 'whole'):
            kinds = noise(detail[name], key)
            suites.setdefault(name, {})[key] = dict(kinds=kinds, negatives=negatives(kinds))
            if name == 'fresh':
                suites.setdefault('hard', {})[key] = dict(negatives=negatives(kinds, HARD))
            if name != 'paired':
                suites[name][key]['positives_exact'] = sum(kinds[k]['exact'] for k in POSITIVE)
    out['noise'] = suites

    # Does a released compressed reading agree with v0.11's reading of the same attempt on the original?
    original = {(r['participant'], r['window']): r['v11'] for r in group['avi']}
    twin = Counter()
    for r in windows:
        if r['codec'] != 'avi' and r['v04'] is None and r['v11'] is not None:
            other = original[r['participant'], r['window']]
            twin['no original reading' if other is None else 'agrees' if abs(other-r['v11']) <= 5 else 'differs'] += 1
    out['compressed_releases_against_original'] = dict(twin)

    w, old, new = out['windows'], 'v04', 'v11'
    free = lambda s: suites[s][new]['negatives']['accepted'] <= suites[s][old]['negatives']['accepted']
    out['gates'] = {
        'baseline reproduced': all(tuple(w[c][old][k] for k in ('attempts', 'accepted', 'within5', 'over10'))
                                   == TRACKED[c] for c in CODECS),
        '1 more within 5': w['all'][new]['within5'] > 145,
        '2 no loss on any encode': all(w[c][new][k] >= w[c][old][k] for c in CODECS for k in ('accepted', 'within5')),
        '3 no more over 10': (w['all'][new]['over10'] <= 6
                              and all(w[c][new]['over10'] <= w[c][old]['over10'] for c in CODECS)),
        '4 locked noise': free('controls'), '4 fresh noise': free('fresh'), '4 paired noise': free('paired'),
        '4 hard noise': free('hard'),
        'positives exact': all(suites[s][new]['positives_exact'] == 300 for s in ('controls', 'fresh')),
        'anchor kept': out['moves']['all'][new]['changed_or_lost'] == 0}
    out['verdict'] = 'provisional candidate for independent audit' if all(out['gates'].values()) else 'rejected'
    fits = json.loads((work/'fit.json').read_text())
    out['fits'] = {k: {q: v[q] for q in ('rows', 'calibration', 'set_by', 'right_withheld', 'right_above_level')}
                   for k, v in fits.items()}
    return out


def table(out):
    lines = ['| Encode | Attempts | v0.4 | v0.11 | 20 s only diagnostic | People v0.4 / v0.11 |', '|---|---:|---:|---:|---:|---:|']
    cell = lambda c: f"{c['accepted']} / {c['within5']} / {c['over10']}"
    for name, key in (('Original', 'avi'), ('CRF 28', '28'), ('CRF 43', '43'), ('All', 'all')):
        w = out['windows'][key]
        lines.append(f"| {name} | {w['v04']['attempts']} | {cell(w['v04'])} | {cell(w['v11'])} | {cell(w['whole'])} "
                     f"| {w['v04']['participants']} / {w['v11']['participants']} |")
    lines += ['', '| Negative accepts | Inputs | v0.4 | v0.11 | 20 s only diagnostic |', '|---|---:|---:|---:|---:|']
    for name, key in (('Locked', 'controls'), ('Fresh', 'fresh'), ('Paired shuffled FIT', 'paired'),
                      ('Partly shared smoothed noise', 'hard')):
        n = {k: out['noise'][key][k]['negatives'] for k in ('v04', 'v11', 'whole')}
        lines.append(f"| {name} | {n['v04']['total']} | {n['v04']['accepted']} | {n['v11']['accepted']} | {n['whole']['accepted']} |")
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('work', type=Path)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    result = report(args.work)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, sort_keys=True)+'\n')
    print(table(result))
    print(json.dumps({k: result[k] for k in ('sources', 'compressed_releases_against_original', 'gates', 'verdict')}, indent=1))
    print(json.dumps(result['moves']))
