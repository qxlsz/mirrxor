"""Single predeclared extension of the EMPD check, without prior scoring."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

import empd_external as first

LOCK = 'df157ae729b115d07f268cc93f30c39c0d24098be27d317de09df469411c810d'


def digest(locations):
    return hashlib.sha256(json.dumps(locations).encode()).hexdigest()


def select(records):
    seen, prior, new = set(), [], []
    for index, (person, location) in enumerate(records, 1):
        if not person:
            raise ValueError('Missing participant')
        if person in seen:
            continue
        seen.add(person)
        if len(seen) <= 4:
            continue
        if len(seen) <= 16:
            prior.append(location)
            if len(seen) == 16 and (index != 29 or digest(prior) != first.LOCK):
                raise ValueError('First batch mismatch')
            continue
        new.append(location)
        if len(new) == 24:
            return new
    raise ValueError('Incomplete second batch')


def wilson(k, n):
    if not 0 <= k <= n:
        raise ValueError('Invalid count')
    if not n:
        return None
    z = 1.959963984540054
    p = k / n
    center = (k + z*z/2) / (n + z*z)
    half = z * math.sqrt(k*(1-p) + z*z/4) / (n + z*z)
    return [round(max(0, center-half), 5), round(min(1, center+half), 5)]


def summarize(rows):
    report = first.summarize([[pair for pair, _ in row] for row in rows])
    for i, codec in enumerate(('source', 'crf28')):
        for j, method in enumerate(('single', 'pos')):
            cell = report[codec][method]
            reasons = Counter()
            for row in rows:
                pair, flags = row[i]
                if (pair[j] is None) != bool(flags[j]):
                    raise ValueError('Inconsistent abstention')
                reasons.update(set(flags[j]))
            cell['abstained'] = len(rows) - cell['outputs']
            cell['reasons_n_ge_3'] = {r: n for r, n in sorted(reasons.items()) if n >= 3}
            for field in ('outputs', 'within5'):
                cell[field+'_ci95'] = wilson(cell[field], len(rows))
    return report


def evaluate(sample, checkpoint, workers=1):
    if len(sample) != 24 or digest(sample) != LOCK:
        raise ValueError('Second batch mismatch')
    weights = first.verify(checkpoint)

    def measure(location):
        with tempfile.TemporaryDirectory() as folder:
            contact, prefix = first.download(location, Path(folder))
            target = first.reference(contact)
            if target is None:
                return 'reference'
            paths = first.prepare(prefix)
            if paths is None:
                return 'timing'
            return tuple(first.errors(p, weights, target, with_reasons=True) for p in paths)

    exclusions = Counter(reference=0, timing=0)
    rows = []
    with ThreadPoolExecutor(workers) as pool:
        for result in pool.map(measure, sample):
            if isinstance(result, str):
                exclusions[result] += 1
            else:
                rows.append(result)
    return dict(selected=len(sample), excluded=exclusions, results=summarize(rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('metadata', type=Path)
    parser.add_argument('checkpoint', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    sample = select(first.inventory(args.metadata, first.EXTENDED))
    print(json.dumps(evaluate(sample, args.checkpoint), indent=2, allow_nan=False))
