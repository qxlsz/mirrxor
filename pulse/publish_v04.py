"""Publish counts and sufficiently supported MAEs only. No private row fields."""
import json
from pathlib import Path

ROOT = Path('.private/windows')
GROUPS = ('independent', 'replay41', 'replay23')
CODECS = ('avi', '28', '43')


def read(name):
    return json.loads((ROOT/f'{name}.json').read_text())


def records(name):
    return {(r['group'], r['codec'], r['participant'], r['window']): r['bpm']
            for r in read(name)['windows']}


def safe_mae(value, keys):
    return value if len({k[2] for k in keys}) >= 5 else None


def filtered(name, report):
    data = read(name+'-metrics')
    a, b = records('prior'), records(name)
    assert a.keys() == b.keys()
    result = {}
    for group in GROUPS:
        result[group] = {}
        for codec in CODECS:
            cell = data[group][codec]
            keys = {k for k in a if k[:2] == (group, codec)}
            x = {k for k in keys if a[k] is not None}
            y = {k for k in keys if b[k] is not None}
            row = dict(matched=len(x & y), gained=len(y-x), lost=len(x-y),
                       both_abstained=len(keys-x-y), new_over10=cell['new_over10'])
            for model, used in [('prior', x), ('candidate', y)]:
                src = cell[model]
                assert len(used) == src['accepted'] and len(keys) == src['total']
                out = {k: src[k] for k in ('total', 'accepted', 'within5', 'over10')}
                out.update(abstained=len(keys-used), mae=safe_mae(src['mae'], used),
                           matched_mae=safe_mae(cell['matched_mae'][model], x & y))
                if name == 'offline':
                    frozen = report[group][codec]
                    key = 'v03' if model == 'prior' else 'v04'
                    assert all(src[k] == frozen[key][k] for k in ('accepted', 'within5', 'over10', 'mae'))
                    assert sum(frozen[key]['abstentions'].values()) == out['abstained']
                    out['matched_over10'] = (frozen['matched'][key] or {}).get('over10', 0)
                row[model] = out
            result[group][codec] = row
        result[group+'_controls'] = data[group+'_controls']
    result['secondary_audit'] = {k: v['status'] for k, v in read(name+'-audit')['checks'].items()}
    return result


if __name__ == '__main__':
    report = json.loads(Path('.private/report.json').read_text())
    print(json.dumps({name: filtered(name, report) for name in ('first', 'offline')},
                     indent=2, allow_nan=False))
