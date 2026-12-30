"""Counting-only paired evaluation. No participant rows leave memory."""

import numpy as np

from diagnose_peaks import NAMES
from cache import CODECS


def metrics(errors):
    valid = np.isfinite(errors)
    return dict(total=len(errors), accepted=int(valid.sum()), abstained=int((~valid).sum()),
                within5=int((errors <= 5).sum()), over10=int((errors > 10).sum()))


def transitions(before, after):
    prior = before > 10
    new = after > 10
    both = np.isfinite(before) & np.isfinite(after)
    return dict(corrected=int((prior & (after <= 5)).sum()),
                residual6to10=int((prior & (after > 5) & (after <= 10)).sum()),
                withheld=int((prior & ~np.isfinite(after)).sum()),
                persistent=int((prior & new).sum()), new=int((new & ~prior).sum()),
                new_from_abstention=int((new & ~np.isfinite(before)).sum()),
                new_from_accurate=int((new & (before <= 5)).sum()),
                matched=int(both.sum()), matched_before_over10=int((prior & both).sum()),
                matched_after_over10=int((new & both).sum()),
                gained_good=int(((after <= 5) & ~(before <= 5)).sum()),
                lost_good=int(((before <= 5) & ~(after <= 5)).sum()))


def summarize(rows, proposed):
    y = np.array([row[3] for row in rows])
    predictions = np.array([row[5] for row in rows], dtype=float)
    errors = abs(np.column_stack([predictions, proposed])-y[:, None])
    result = {}
    for c in CODECS:
        group = errors[[row[1] == c for row in rows]]
        assert len(group)*3 == len(rows)
        cell = result[c] = {k: metrics(e) for k, e in zip((*NAMES, 'proposed'), group.T)}
        cell['vs'] = {k: transitions(e, group[:, -1]) for k, e in zip(NAMES, group.T)}
    return result


def constraints(result, development):
    reasons = []
    for name in NAMES:
        if sum(cell['proposed']['over10']-cell[name]['over10'] for cell in result.values()) >= 0:
            reasons.append('total_over10_vs_'+name)
    avi = result['avi']
    if avi['proposed']['over10'] > min(avi[k]['over10'] for k in (NAMES if development else ('expanded',))):
        reasons.append('original_over10')
    if development:
        if avi['vs']['expanded']['new_from_accurate']:
            reasons.append('original_regression')
        for c in ('avi', '28'):
            for key, percent in [('accepted', 90), ('within5', 95)]:
                if 100*result[c]['proposed'][key] < percent*max(result[c][k][key] for k in NAMES):
                    reasons.append(c+'_'+key)
    return reasons
