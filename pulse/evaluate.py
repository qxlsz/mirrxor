"""Aggregate only. Freeze validation precedes any held-out comparison."""
from collections import Counter
import hashlib
import json
from unittest.mock import patch

import numpy as np
import train
from prepare import TRAIN, TEST, REPLAY
from pulse import BPM, HERE, load_model, estimate
from stress import EXTRA


def summary(rows):
    if len(rows) < 2:
        return None
    error = np.array(rows)
    return {key: dict(mae=float(abs(e).mean()), rmse=float(np.sqrt((e**2).mean())),
                      bias=float(e.mean()), within5=int((abs(e)<=5).sum()), over10=int((abs(e)>10).sum()),
                      max_abs=int(abs(e).max()))
            for key, e in zip(('pulse', 'pos'), error.T)}


def evaluate(ranks, weights, extra=()):
    codecs = train.CODECS + extra
    accepted = {c: {} for c in codecs}
    structural = {c: [] for c in codecs}
    failures = {c: Counter() for c in codecs}
    with patch.object(train, 'CODECS', codecs):
        for rank, c, j, label, inputs, reasons in train.examples(ranks):
            if inputs is not None:
                row = estimate(inputs, weights)
                reasons = row['reasons']
                structural[c].append((int(BPM[(inputs[0] @ weights).argmax()])-label,
                                      int(BPM[inputs[1][BPM].argmax()])-label))
                if not reasons:
                    accepted[c][rank, j] = row['bpm']-label, row['pos_bpm']-label
            failures[c].update(reasons)
    result = {}
    n = len(ranks)*8
    for c, rows in accepted.items():
        result[c] = dict(total=n, accepted=len(rows), people_with_output=len({k[0] for k in rows}),
                         coverage=len(rows)/n, errors=summary(list(rows.values())),
                         flags=failures[c], before_quality_n=len(structural[c]),
                         before_quality_errors=summary(structural[c]))
        if c != 'avi':
            base = accepted['28' if c in EXTRA else 'avi']
            both = rows.keys() & base.keys()
            new = rows.keys() - base.keys()
            result[c].update(matched=len(both), matched_base=summary([base[k] for k in both]),
                             matched_current=summary([rows[k] for k in both]),
                             new_pass=len(new), new_errors=summary([rows[k] for k in new]),
                             new_over10=sum(abs(rows[k][0])>10 for k in new))
    return result


if __name__ == '__main__':
    for line in (HERE / 'freeze.sha256').read_text().splitlines():
        digest, name = line.split()
        assert hashlib.sha256((HERE/name).read_bytes()).hexdigest() == digest, name
    assert len(set(TRAIN+TEST+REPLAY)) == len(TRAIN+TEST+REPLAY) == 32
    w = load_model()
    report = dict(new=evaluate(TEST, w), replay=evaluate(REPLAY, w, EXTRA))
    (HERE / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
