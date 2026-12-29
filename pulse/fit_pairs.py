"""Group-cross-fitted hard negatives. Keep all coefficients and inputs local."""
import hashlib
from itertools import combinations
import json
import os
import subprocess

import numpy as np
from safetensors.numpy import save_file

from diagnose_peaks import FIT, ROOT, batches, verify_all
from fit_v04 import transformed
import pair_rank
from peak_metrics import summarize
import pulse
import train

MODEL = ROOT/'pair.safetensors'
MARGINS = (0., .05, .1, .2, .3, .5)


def fit(pairs):
    data = np.asarray(pairs, dtype='<f8')
    if not len(data) or data.shape[1:] != (32,):
        raise ValueError('Bad pair matrix')
    csv = subprocess.check_output([ROOT/'pair-fit', '--consent'], input=data.tobytes())
    weights = np.array(csv.strip().split(b','), dtype=np.float32)
    expected = np.linalg.solve(data.T @ data + .4*np.eye(32), data.sum(0))
    np.testing.assert_allclose(weights, expected.astype(np.float32), atol=1e-7, rtol=1e-6)
    return weights


def prepare(rows):
    analyses = []
    for start in range(0, len(rows), 8):
        block = rows[start:start+8]
        r, c = block[0][:2]
        with np.load(ROOT/f'{r}-{c}.npz', allow_pickle=False) as record:
            for _, _, j, _, x, *_ in block:
                if x is None:
                    analyses.append(None)
                    continue
                rgb = pulse.resample(np.arange(598)/29.9, record[f'arr_{2*j}'], set())
                analyses.append(pair_rank.analyze(rgb))
    return analyses


def differences(label, rates, features):
    distances = abs(rates-label)
    if len(rates) and distances.min() <= 5:
        positive = features[distances.argmin()]
        for negative in features[distances > 10]:
            yield positive-negative


def inner_models(rows):
    # Each inner base excludes validation participants and the pair supplier.
    valid = transformed([row[:5]+([],) for row in rows if row[4] is not None])
    return {folds: train.fit([r for r in valid if r[0] % 4 not in folds])
            for folds in combinations(range(4), 2)}


def training_pairs(rows, analyses, bases, outer):
    pairs = []
    for row, analysis in zip(rows, analyses):
        r, _, _, y, x, _, _, base = row
        fold = r % 4
        if analysis is None or fold == outer:
            continue
        if outer is not None:
            base = bases[tuple(sorted((outer, fold)))]
        rates, features = pair_rank.descriptors(x, analysis, base)
        pairs.extend(differences(y, rates, features))
    return pairs


def predict(rows, analyses, weights, margin):
    outputs = []
    for row, analysis in zip(rows, analyses):
        r, _, _, _, x, old, _, base = row
        if old[1] is None:
            outputs.append(None)
            continue
        rates, features = pair_rank.descriptors(x, analysis, base)
        if not len(rates) or rates[0] != old[1]:
            raise ValueError('Accepted rate missing')
        outputs.append(pair_rank.decide(rates, features, weights[r % 4], margin))
    assert len(outputs) == len(rows)
    assert all((p is None) == (r[5][1] is None) for p, r in zip(outputs, rows))
    return np.asarray(outputs, dtype=float)


def opportunities(rows, predictions):
    # Post-prediction diagnostic only. Labels never enter the preference scorer.
    counts = dict(large=0, recoverable=0, changed=0, corrected=0, unchanged_large=0)
    for row, selected in zip(rows, predictions):
        _, _, _, label, x, old, _, base = row
        original = old[1]
        if original is None:
            continue
        counts['changed'] += int(original != selected)
        if abs(original-label) <= 10:
            continue
        counts['large'] += 1
        counts['unchanged_large'] += int(selected == original)
        counts['corrected'] += int(abs(selected-label) <= 5)
        scores = pair_rank.evidence(x, base, pair_rank.v04.TILT)
        choices = [pulse.BPM[k] for k in pair_rank.peaks(scores)[:5]]
        counts['recoverable'] += int(any(55 <= p <= 165 and abs(p-label) <= 5 for p in choices))
    return counts


def gates(results):
    failures = []
    def total(key):
        return sum(cell[key]['over10'] for cell in results.values())
    for name in ('single', 'expanded', 'offline'):
        if total('proposed') > total(name) or (name != 'offline' and total('proposed') == total(name)):
            failures.append('over10_vs_'+name)
    if not any(cell['vs']['single']['corrected'] for cell in results.values()):
        failures.append('no_correction')
    for codec, cell in results.items():
        if cell['proposed']['within5'] < cell['single']['within5']:
            failures.append('yield_'+codec)
    if results['avi']['proposed']['over10'] > results['avi']['single']['over10']:
        failures.append('original_over10')
    if results['avi']['vs']['single']['new_from_accurate']:
        failures.append('original_regression')
    return failures


def develop():
    verify_all()
    rows = list(batches(FIT, development=True))
    analyses = prepare(rows)
    bases = inner_models(rows)
    models, sizes = [], []
    for fold in range(4):
        pairs = training_pairs(rows, analyses, bases, fold)
        models.append(fit(pairs))
        sizes.append(len(pairs))
    labels = np.array([row[3] for row in rows])
    trials = []
    for margin in MARGINS:
        predictions = predict(rows, analyses, models, margin)
        result = summarize(rows, predictions)
        errors = abs(predictions-labels)
        key = (bool(gates(result)), int(sum(errors > 10)), -int(sum(errors <= 5)),
               int(np.nansum(errors)), -margin)
        trials.append((key, margin, result))
    _, margin, result = min(trials)
    pairs = training_pairs(rows, analyses, bases, None)
    weights = fit(pairs)
    save_file({'pair': weights}, MODEL)
    digest = hashlib.sha256(MODEL.read_bytes()).hexdigest()
    np.testing.assert_array_equal(weights, pair_rank.load_weights(MODEL, digest))
    return dict(margin=margin, checkpoint_sha256=digest, fold_pairs=sizes, refit_pairs=len(pairs),
                development=result, failures=gates(result),
                opportunities=opportunities(rows, predict(rows, analyses, models, margin)),
                trials=[dict(margin=m, over10=k[1], within5=-k[2], failures=gates(v))
                        for k, m, v in trials])


if __name__ == '__main__':
    os.umask(0o077)
    print(json.dumps(develop(), indent=2, allow_nan=False))
