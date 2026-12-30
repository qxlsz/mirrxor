"""Locked v0.15 gates, paired counts, unified wall-veto breakdown, 4-suite + standalone noise.

    python v15_blood/report.py <trial work directory> [--json out.json]

Never prints or writes any per-person private row, participant ID, or checkpoint weight.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import numpy as np

CODECS = ('avi', '28', '43')
POSITIVE = ('60', '90', '120')
HARD = ('smix30', 'smix50', 'smix60')
TRACKED = {'avi': (224, 101, 95, 1), '28': (224, 53, 49, 3), '43': (224, 4, 1, 2)}


def counts(rows, key):
    errors = [abs(r[key] - r['label']) for r in rows if r[key] is not None]
    return dict(
        attempts=len(rows),
        accepted=len(errors),
        within5=sum(e <= 5 for e in errors),
        over10=sum(e > 10 for e in errors),
        participants=len({r['participant'] for r in rows if r[key] is not None}),
    )


def moves(rows):
    """Exact breakdown of v0.4 windows withheld by Stage 2 vs BloodTorch windows released."""
    v04_vetoed = [abs(r['v04'] - r['label']) for r in rows if r['v04'] is not None and r['v15'] is None]
    v04_changed = sum(r['v04'] is not None and r['v15'] is not None and r['v15'] != r['v04'] for r in rows)
    head_pre = [abs(r['head_face_only'] - r['label']) for r in rows
                if r['v04'] is None and r['head_face_only'] is not None]
    head_vetoed = [abs(r['head_face_only'] - r['label']) for r in rows
                   if r['v04'] is None and r['head_face_only'] is not None and r['v15'] is None]
    released = [abs(r['v15'] - r['label']) for r in rows if r['v04'] is None and r['v15'] is not None]
    return dict(
        v04_withheld_by_wall=len(v04_vetoed),
        v04_withheld_within5=sum(e <= 5 for e in v04_vetoed),
        v04_withheld_6to10=sum(5 < e <= 10 for e in v04_vetoed),
        v04_withheld_over10=sum(e > 10 for e in v04_vetoed),
        v04_changed_rate=int(v04_changed),
        head_released_before_wall=len(head_pre),
        head_released_before_wall_within5=sum(e <= 5 for e in head_pre),
        head_vetoed_by_wall=len(head_vetoed),
        head_vetoed_within5=sum(e <= 5 for e in head_vetoed),
        released=len(released),
        released_within5=sum(e <= 5 for e in released),
        released_6to10=sum(5 < e <= 10 for e in released),
        released_over10=sum(e > 10 for e in released),
        released_participants=len({r['participant'] for r in rows if r['v04'] is None and r['v15'] is not None}),
        net_accepted_delta=len(released) - len(v04_vetoed),
        net_within5_delta=sum(e <= 5 for e in released) - sum(e <= 5 for e in v04_vetoed),
        net_over10_delta=sum(e > 10 for e in released) - sum(e > 10 for e in v04_vetoed),
    )


def sources(rows):
    out = {}
    for r in rows:
        if r['v04'] is not None or r['v15'] is None:
            continue
        misses = r['misses'] or []
        spatial = 'spatial_correlation' in misses
        name = ('only the spatial gate' if misses == ['spatial_correlation']
                else 'spatial and other gates' if spatial else 'other gates')
        cell = out.setdefault(name, dict(released=0, within5=0, over10=0))
        error = abs(r['v15'] - r['label'])
        cell['released'] += 1
        cell['within5'] += int(error <= 5)
        cell['over10'] += int(error > 10)
    return out


def noise(rows, key):
    kinds = {}
    for r in rows:
        kind = r.get('kind', 'shuffled')
        cell = kinds.setdefault(kind, dict(total=0, accepted=0, exact=0))
        cell['total'] += 1
        cell['accepted'] += int(r[key] is not None)
        cell['exact'] += int(kind in POSITIVE and r[key] == int(kind))
    return kinds


def negatives(kinds, only=None):
    names = [k for k in kinds if k not in POSITIVE and (k in only if only else k not in HARD)]
    return dict(total=sum(kinds[k]['total'] for k in names), accepted=sum(kinds[k]['accepted'] for k in names))


def withheld_diagnostic(windows):
    """Counts-only diagnostic of remaining withheld readings and structural drops."""
    encodes = {}
    only_spatial = dict(withheld=Counter(), admitted=Counter(), released=Counter())
    structural = {}
    margins_right, margins_wrong = [], []
    for c in CODECS:
        encodes[c] = dict(withheld=Counter(), admitted=Counter(), released=Counter())
        structural[c] = dict(total=0, multiple_faces=0, only_multiple_faces=0, other=0)
    for r in windows:
        c = r['codec']
        if not r['usable']:
            st = structural[c]
            st['total'] += 1
            flags = r.get('flags') or []
            if 'multiple_faces' in flags:
                st['multiple_faces'] += 1
                if flags == ['multiple_faces']:
                    st['only_multiple_faces'] += 1
            else:
                st['other'] += 1
            continue
        if r['v04'] is not None:
            continue
        err = abs(r['rate'] - r['label'])
        side = 'within5' if err <= 5 else 'over10' if err > 10 else '6to10'
        cells = [encodes[c]] + ([only_spatial] if r['misses'] == ['spatial_correlation'] else [])
        for cell in cells:
            cell['withheld'][side] += 1
            if r['admitted']:
                cell['admitted'][side] += 1
            if r['v15'] is not None:
                cell['released'][side] += 1
        if r['admitted'] and r['margin'] is not None:
            if side == 'within5':
                margins_right.append(float(r['margin']))
            elif side == 'over10':
                margins_wrong.append(float(r['margin']))
    struct_all = {k: sum(structural[c][k] for c in CODECS) for k in ('total', 'multiple_faces', 'only_multiple_faces', 'other')}
    structural['all'] = struct_all
    rank_stats = {}
    if margins_right and margins_wrong:
        mr, mw = np.array(margins_right), np.array(margins_wrong)
        rank_stats = dict(
            admitted_right=len(mr),
            admitted_wrong=len(mw),
            right_ranked_above_wrong=round(float((mr[:, None] > mw[None]).mean()), 4),
            right_above_every_wrong=int((mr > mw.max()).sum()),
            median_right_margin=round(float(np.median(mr)), 3),
            median_wrong_margin=round(float(np.median(mw)), 3),
            released_face_right=int((mr >= 0).sum()),
            released_face_wrong=int((mw >= 0).sum()),
        )
    return dict(
        encodes={c: {k: dict(v) for k, v in d.items()} for c, d in encodes.items()},
        only_spatial={k: dict(v) for k, v in only_spatial.items()},
        ranking=rank_stats,
        structural_drops=structural,
    )


def report(work):
    detail = json.loads((work / 'detail.json').read_text())
    pairs = json.loads((work / 'pairs.json').read_text())
    windows = detail['windows']
    for ours, locked in zip(windows, pairs['windows']):
        if (ours['v04'], ours['v15']) != (locked['v04'], locked['v07']):
            raise ValueError('Scored file differs from detail file')
    if (len(windows) != 672 or len(detail['controls']) != 1300
            or len(detail['fresh']) != 1600 or len(detail['paired']) != 518):
        raise ValueError('Incomplete trial')

    group = {c: [r for r in windows if r['codec'] == c] for c in CODECS}
    group['all'] = windows
    out = dict(
        windows={c: {k: counts(rows, k) for k in ('v04', 'v15', 'head_only', 'head_face_only')}
                 for c, rows in group.items()},
        moves={c: moves(rows) for c, rows in group.items()},
        sources=sources(windows),
    )
    suites = {}
    for name in ('controls', 'fresh', 'hard_v11', 'paired'):
        if name not in detail:
            continue
        for key in ('v04', 'v15', 'head_only', 'head_face_only'):
            kinds = noise(detail[name], key)
            if name == 'hard_v11':
                suites.setdefault('hard_v11', {})[key] = dict(kinds=kinds, negatives=negatives(kinds, HARD))
            else:
                suites.setdefault(name, {})[key] = dict(kinds=kinds, negatives=negatives(kinds))
                if name == 'fresh':
                    suites.setdefault('hard', {})[key] = dict(
                        kinds={k: kinds[k] for k in HARD},
                        negatives=negatives(kinds, HARD),
                    )
                if name in ('controls', 'fresh'):
                    suites[name][key]['positives_exact'] = sum(kinds[k]['exact'] for k in POSITIVE)
    out['noise'] = suites

    original = {(r['participant'], r['window']): r['v15'] for r in group['avi']}
    twin = Counter()
    for r in windows:
        if r['codec'] != 'avi' and r['v04'] is None and r['v15'] is not None:
            other = original[r['participant'], r['window']]
            twin['no original reading' if other is None else 'agrees' if abs(other - r['v15']) <= 5 else 'differs'] += 1
    out['compressed_releases_against_original'] = dict(twin)

    w, old, new = out['windows'], 'v04', 'v15'
    free = lambda s: suites[s][new]['negatives']['accepted'] <= suites[s][old]['negatives']['accepted']
    head_zero = lambda s: (suites[s]['head_only']['negatives']['accepted'] == 0
                           and suites[s]['head_face_only']['negatives']['accepted'] == 0)
    out['gates'] = {
        'baseline reproduced': all(tuple(w[c][old][k] for k in ('attempts', 'accepted', 'within5', 'over10'))
                                   == TRACKED[c] for c in CODECS),
        '1 more within 5': w['all'][new]['within5'] > 145,
        '2 no loss on any encode': all(w[c][new][k] >= w[c][old][k] for c in CODECS for k in ('accepted', 'within5')),
        '3 no more over 10': (w['all'][new]['over10'] <= 6
                              and all(w[c][new]['over10'] <= w[c][old]['over10'] for c in CODECS)),
        '4 locked noise': free('controls') and head_zero('controls'),
        '4 fresh noise': free('fresh') and head_zero('fresh'),
        '4 hard noise': free('hard') and head_zero('hard'),
        '4 paired noise': free('paired') and head_zero('paired'),
        'positives exact': all(suites[s][new]['positives_exact'] == 300 for s in ('controls', 'fresh')),
        'head_only tones non-silent': all(suites[s]['head_only']['positives_exact'] >= 285 for s in ('controls', 'fresh')),
        'no v04 rate altered': out['moves']['all']['v04_changed_rate'] == 0,
    }
    if 'hard_v11' in suites:
        out['gates']['4 hard_v11 noise'] = free('hard_v11') and head_zero('hard_v11')
    out['verdict'] = 'provisional candidate for independent audit' if all(out['gates'].values()) else 'rejected'
    fits = json.loads((work / 'fit.json').read_text())
    out['fits'] = {
        k: {q: v[q] for q in ('rows', 'calibration', 'pool_levels', 'level', 'set_by',
                              'right_withheld', 'right_above_level', 'first', 'last')}
        for k, v in fits.items()
    }
    if (work / 'bg_stats.json').exists():
        out['bg_stats'] = json.loads((work / 'bg_stats.json').read_text())
    out['diagnostic'] = withheld_diagnostic(windows)
    return out


def table(out):
    lines = [
        '| Encode | Attempts | v0.4 | v0.15 | Head only | v0.4 withheld / Head released | People v0.4 / v0.15 |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    cell = lambda c: f"{c['accepted']} / {c['within5']} / {c['over10']}"
    for name, key in (('Original', 'avi'), ('CRF 28', '28'), ('CRF 43', '43'), ('All', 'all')):
        w = out['windows'][key]
        m = out['moves'][key]
        lines.append(f"| {name} | {w['v04']['attempts']} | {cell(w['v04'])} | {cell(w['v15'])} "
                     f"| {cell(w['head_only'])} | -{m['v04_withheld_by_wall']} / +{m['released']} "
                     f"| {w['v04']['participants']} / {w['v15']['participants']} |")
    lines += [
        '',
        '| Negative suite | Inputs | v0.4 | v0.15 total | v0.15 head standalone |',
        '|---|---:|---:|---:|---:|',
    ]
    rows_n = [
        ('Locked (seeds 0-99)', 'controls'),
        ('Fresh unseen (seeds 1510000-1510099)', 'fresh'),
        ('Smoothed partly-shared (fresh 1510000-1510099)', 'hard'),
        ('Smoothed partly-shared (v0.11 seeds 1110000-1110099)', 'hard_v11'),
        ('Shuffled FIT copies', 'paired'),
    ]
    for name, key in rows_n:
        if key not in out['noise']:
            continue
        n = {k: out['noise'][key][k]['negatives'] for k in ('v04', 'v15', 'head_only')}
        lines.append(f"| {name} | {n['v04']['total']} | {n['v04']['accepted']} | {n['v15']['accepted']} | {n['head_only']['accepted']} |")
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('work', type=Path)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    result = report(args.work)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, sort_keys=True) + '\n')
    print(table(result))
    print(json.dumps({k: result[k] for k in ('sources', 'compressed_releases_against_original', 'gates', 'verdict')}, indent=1))
    print(json.dumps(result['moves'], indent=1))
    if 'bg_stats' in result:
        print(json.dumps(result['bg_stats'], indent=1))
    print(json.dumps(result['diagnostic'], indent=1))
