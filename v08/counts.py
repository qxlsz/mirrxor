"""Count only predeclared paired outcomes after checking locked audit admission."""
import json
from pathlib import Path

ROOT = Path('.private/audit')
MODELS = ('v04', 'clean', 'robust', 'v08')


def joined():
    trials = [json.loads((ROOT/k/'pairs.json').read_text()) for k in MODELS[1:]]
    for table, total in [('windows', 672), ('controls', 1300)]:
        if any(len(t[table]) != total for t in trials):
            raise ValueError('Incomplete trial')
        for group in zip(*(t[table] for t in trials)):
            values = [r.pop('v07') for r in group]
            if not all(r == group[0] for r in group):
                raise ValueError('Unmatched trial')
            group[0].update(zip(MODELS[1:], values))
        yield trials[0][table]


def counts(rows, model):
    errors = [abs(r[model]-r['label']) for r in rows if r[model] is not None]
    return [len(errors), sum(e <= 5 for e in errors), sum(e > 10 for e in errors)]


def paired(rows, model):
    both = [(abs(r[model]-r['label']), abs(r['v08']-r['label'])) for r in rows
            if r[model] is not None and r['v08'] is not None]
    return [len(both), sum(a > b for a, b in both), sum(a < b for a, b in both)]


def controls(rows, model):
    positive = [r for r in rows if r['kind'] in ('60', '90', '120')]
    if len(positive) != 300 or len(rows) != 1300:
        raise ValueError('Incomplete controls')
    return [sum(r[model] is not None for r in rows) - sum(r[model] is not None for r in positive),
            sum(r[model] == int(r['kind']) for r in positive)]


if __name__ == '__main__':
    windows, locked = joined()
    fresh = json.loads((ROOT/'fresh.json').read_text())
    for name in MODELS:
        print(name, 'accepted/within5/over10', counts(windows, name))
        for codec in ('avi', '28', '43'):
            print(codec, counts([r for r in windows if r['codec'] == codec], name))
        print('negative accepts/exact positives', controls(locked, name), controls(fresh, name))
        if name != 'v08':
            print('paired/midpoint better/worse', paired(windows, name))
