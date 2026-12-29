"""Local aggregate comparison, after the witnessed audit. PYTHONPATH=v08."""
import json
from pathlib import Path

from counts import counts, controls


def matched(rows, rival):
    both = [(abs(r[rival]-r['label']), abs(r['v09']-r['label'])) for r in rows
            if r[rival] is not None and r['v09'] is not None]
    return [len(both), sum(a > b for a, b in both), sum(a < b for a, b in both),
            sum(a > 10 for a, b in both), sum(b > 10 for a, b in both),
            sum(a <= 5 and b > 10 for a, b in both)]


def report(root):
    rows = json.loads((root/'matched.json').read_text())
    pairs = json.loads((root/'pairs.json').read_text())
    fresh = json.loads((root/'fresh.json').read_text())
    for table, n in [('windows', 672), ('controls', 1300)]:
        if len(rows[table]) != n or len(pairs[table]) != n:
            raise ValueError('Missing attempts')
        for row, locked in zip(rows[table], pairs[table]):
            exported = dict(row)
            del exported['v08']
            exported['v07'] = exported.pop('v09')
            if exported != locked:
                raise ValueError('Mismatched export')
    for codec in ('avi', '28', '43', 'all'):
        group = [r for r in rows['windows'] if codec in ('all', r['codec'])]
        if len(group) != (672 if codec == 'all' else 224):
            raise ValueError('Incomplete codec')
        print(codec, 'accepted/within5/over10')
        for name in ('v04', 'v08', 'v09'):
            print(name, counts(group, name))
        print('joint/v09 better/worse/rival large/v09 large/within5 to large')
        for rival in ('v04', 'v08'):
            print(rival, matched(group, rival))
    for name in ('v04', 'v08', 'v09'):
        print(name, 'negative accepts/exact positives',
              controls(rows['controls'], name), controls(fresh, name))


if __name__ == '__main__':
    report(Path('.private/trial'))
