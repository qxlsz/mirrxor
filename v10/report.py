"""Aggregate diagnostic only after the locked audit. Never print rows."""
import json
from pathlib import Path


def summary(rows, key):
    accepted = [r for r in rows if r['v04'] is not None]
    errors = [(abs(r['v04']-r['label']), abs(r[key]-r['label'])) for r in accepted]
    return dict(attempts=len(rows), accepted=len(errors),
                within5=sum(b <= 5 for a, b in errors),
                over10=sum(b > 10 for a, b in errors),
                rescued=sum(a > 5 >= b for a, b in errors),
                lost=sum(a <= 5 < b for a, b in errors),
                new_over10=sum(a <= 10 < b for a, b in errors))


def report(work):
    data = json.loads((work/'pairs.json').read_text())
    diagnostic = json.loads((work/'interpolation.json').read_text())
    for table, n in [('windows', 672), ('controls', 1300)]:
        if len(data[table]) != n or len(diagnostic[table]) != n:
            raise ValueError('Incomplete pairs')
        for row, value in zip(data[table], diagnostic[table]):
            row['parabola'] = value
            for q in (value, row['v07']):
                p = row['v04']
                if (q is None) != (p is None) or (p is not None and abs(q-p) > 2):
                    raise ValueError('Changed acceptance or invalid displacement')

    result = {}
    pos = ('60', '90', '120')
    for name, key in [('v04', 'v04'), ('interpolation', 'parabola'), ('v10', 'v07')]:
        counts = {c: summary([r for r in data['windows'] if r['codec'] == c], key)
                  for c in ('avi', '28', '43')}
        if any(c['attempts'] != 224 for c in counts.values()):
            raise ValueError('Unexpected attempts')
        counts['pooled'] = summary(data['windows'], key)
        counts['negative_accepts'] = sum(r[key] is not None for r in data['controls']
                                         if r['kind'] not in pos)
        counts['positive_exact'] = sum(r[key] == int(r['kind']) for r in data['controls']
                                       if r['kind'] in pos)
        # Post-run diagnostics on pooled accepted estimates only.
        accepted = [r for r in data["windows"] if r["v04"] is not None]
        counts["exploratory"] = dict(
            baseline_reachable_misses=sum(5 < abs(r["v04"]-r["label"]) <= 7 for r in accepted),
            changed=sum(r[key] != r["v04"] for r in accepted),
            better=sum(abs(r[key]-r["label"]) < abs(r["v04"]-r["label"]) for r in accepted),
            worse=sum(abs(r[key]-r["label"]) > abs(r["v04"]-r["label"]) for r in accepted))
        result[name] = counts
    return result


if __name__ == '__main__':
    print(json.dumps(report(Path('.private/trial')), indent=2))
