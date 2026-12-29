"""Independent Pulse audit: aggregate integrity checks and a reusable candidate comparison.

Standard library only. Imports nothing from pulse/, loads no weights and reads no
recordings. Two inputs are supported:

* aggregates  public JSON in the pulse/expanded-results.json schema
* windows     local per-window outcome files (see README.md), reduced to the same schema

Per-window files describe participants and must stay private. Only the aggregate
output and the findings counts are meant to leave the machine.
"""
import argparse
import json
import math
from pathlib import Path
import sys

CODECS = ('avi', '28', '43')
GROUPS = ('fresh', 'replay')
WINDOWS = 8
SEARCH = (42, 180)
SHARED = ('shared', 'mix30', 'mix50', 'mix60')
NEGATIVES = ('flat', 'white', 'smooth') + SHARED + ('36', '39', '186')
POSITIVES = ('60', '90', '120')
# Pulse v0.3 expanded protocol, restated from EXPANDED.md and PROTOCOL.md.
SPLITS = dict(fit=[1, 2, 4, *range(6, 23), *range(33, 41)],
              fresh=list(range(41, 49)), replay=list(range(23, 33)), pilot=[3, 5])
SEEDS = dict(fresh=range(10000, 10100), replay=range(9000, 9100))
# Audit defaults. Not preregistered anywhere. Lock them before scoring a candidate.
THRESHOLDS = dict(
    over10_increase=0,          # extra >10 BPM errors tolerated per group and codec
    original_coverage_drop=0.,  # relative loss of accepted original windows tolerated
    compressed_coverage_drop=.25,  # relative loss tolerated per compressed codec
    yield_drop=0,               # fewer within-5 windows tolerated per group and codec
    shared_noise_rate=.05,      # shared-noise accepts must stay strictly below this
)
CHECKS = ('over10', 'coverage', 'all_window_yield', 'noise', 'disjoint_splits',
          'paired_encodes', 'aggregate_integrity')


def finding(check, level, where, detail):
    return dict(check=check, level=level, where=where, detail=detail)


def summarize(errors):
    """Signed errors per scheduled window, None for an abstention."""
    total = len(errors)
    kept = [abs(e) for e in errors if e is not None]
    within = sum(1 for e in kept if e <= 5)
    return dict(total=total, accepted=len(kept), coverage=len(kept)/total,
                within5=within, yield5=within/total,
                mae=sum(kept)/len(kept) if kept else None,
                over10=sum(1 for e in kept if e > 10))


def suppress(data):
    """Withhold error summaries that describe a single window."""
    for group in GROUPS:
        for cell in data.get(group, {}).values():
            for row in cell.values():
                if isinstance(row, dict) and row.get('accepted') == 1:
                    row['mae'] = None
            if cell.get('matched') == 1:
                cell['matched_mae'] = {k: None for k in cell['matched_mae']}
    return data


# ---------------------------------------------------------------- per-window records

def _key(row):
    return row['group'], row['participant'], row['window'], row['codec']


def check_records(models, splits=None, seeds=None, windows=WINDOWS, codecs=CODECS):
    """Structural checks on per-window files. models maps name -> loaded file."""
    splits = SPLITS if splits is None else splits
    seeds = SEEDS if seeds is None else seeds
    out = []
    names = list(models)

    owner = {}
    for name, members in splits.items():
        if len(set(members)) != len(members):
            out.append(finding('disjoint_splits', 'fail', name, 'participant listed twice'))
        for p in members:
            if owner.setdefault(p, name) != name:
                out.append(finding('disjoint_splits', 'fail', name,
                                   f'participant {p} is also in {owner[p]}'))

    keys = {}
    for name, model in models.items():
        rows = model.get('windows', [])
        seen = {}
        for row in rows:
            k = _key(row)
            if k in seen:
                out.append(finding('paired_encodes', 'fail', name, f'duplicate window {k}'))
            seen[k] = row
        keys[name] = seen
        groups = {}
        for g, p, _, _ in seen:
            groups.setdefault(p, set()).add(g)
        for p, gs in sorted(groups.items(), key=str):
            if len(gs) > 1:
                out.append(finding('disjoint_splits', 'fail', name,
                                   f'participant {p} scored in {sorted(gs)}'))
            for g in gs:
                if g not in splits:
                    out.append(finding('disjoint_splits', 'fail', name, f'unknown group {g}'))
                elif p not in splits[g]:
                    out.append(finding('disjoint_splits', 'fail', name,
                                       f'participant {p} scored as {g} but assigned to '
                                       f'{owner.get(p, "no group")}'))
        for g in sorted({k[0] for k in seen}):
            absent = sorted(set(splits.get(g, [])) - {k[1] for k in seen if k[0] == g}, key=str)
            if absent:
                out.append(finding('all_window_yield', 'fail', f'{name}/{g}',
                                   f'{len(absent)} assigned participants have no rows, e.g. '
                                   f'{absent[:3]}. Exclusions must be declared with counts.'))
        people = sorted({(g, p) for g, p, _, _ in seen}, key=str)
        for g, p in people:
            labels = {}
            for c in codecs:
                slots = sorted(w for gg, pp, w, cc in seen if (gg, pp, cc) == (g, p, c))
                if slots != list(range(windows)):
                    out.append(finding('paired_encodes', 'fail', f'{name}/{g}/{c}',
                                       f'participant {p} has windows {slots}, expected '
                                       f'0..{windows-1}. Abstentions stay in the denominator.'))
                for w in slots:
                    labels.setdefault(w, set()).add(seen[g, p, w, c].get('label'))
            extra = sorted({cc for gg, pp, _, cc in seen if (gg, pp) == (g, p)} - set(codecs))
            if extra:
                out.append(finding('paired_encodes', 'fail', f'{name}/{g}',
                                   f'participant {p} has unexpected codecs {extra}'))
            for w, values in sorted(labels.items()):
                if len(values) > 1 or None in values:
                    out.append(finding('paired_encodes', 'fail', f'{name}/{g}',
                                       f'participant {p} window {w} labels differ across '
                                       f'encodes: {sorted(values, key=str)}'))
        for row in rows:
            if row.get('bpm') is not None and not SEARCH[0] <= row['bpm'] <= SEARCH[1]:
                out.append(finding('paired_encodes', 'fail', name,
                                   f'estimate {row["bpm"]} outside {SEARCH} at {_key(row)}'))

        used = {}
        for row in model.get('controls', []):
            g, kind, seed = row['group'], str(row['kind']), row['seed']
            if (g, kind, seed) in used:
                out.append(finding('disjoint_splits', 'fail', name,
                                   f'duplicate control {g}/{kind}/{seed}'))
            used[g, kind, seed] = row
            if g in seeds and seed not in seeds[g]:
                out.append(finding('disjoint_splits', 'fail', f'{name}/{g}_controls',
                                   f'seed {seed} outside {seeds[g].start}..{seeds[g].stop-1}'))
        for g, kind in sorted({k[:2] for k in used}):
            have = {s for gg, kk, s in used if (gg, kk) == (g, kind)}
            if g in seeds and have != set(seeds[g]):
                out.append(finding('noise', 'fail', f'{name}/{g}_controls/{kind}',
                                   f'{len(have)} of {len(seeds[g])} scheduled seeds present'))

    if len(names) == 2:
        a, b = (keys[n] for n in names)
        if a.keys() != b.keys():
            out.append(finding('paired_encodes', 'fail', '/'.join(names),
                               f'{len(a.keys() ^ b.keys())} windows scored by one model only'))
        differ = sum(1 for k in a.keys() & b.keys() if a[k].get('label') != b[k].get('label'))
        if differ:
            out.append(finding('paired_encodes', 'fail', '/'.join(names),
                               f'{differ} windows have different labels between models'))
    return out


def aggregate(models, codecs=CODECS):
    """Reduce two per-window files to the public schema. models: {baseline, candidate}."""
    names = list(models)
    assert len(names) == 2
    base, cand = ({_key(r): r for r in models[n].get('windows', [])} for n in names)
    data = {}
    for group in sorted({k[0] for k in base} | {k[0] for k in cand}):
        data[group] = {}
        for codec in codecs:
            cell = {}
            errors = {}
            for name, rows in zip(names, (base, cand)):
                mine = {k[1:3]: (None if r['bpm'] is None else r['bpm']-r['label'])
                        for k, r in rows.items() if (k[0], k[3]) == (group, codec)}
                if not mine:
                    continue
                errors[name] = mine
                cell[name] = summarize(list(mine.values()))
                cell[name]['people_with_output'] = len({p for (p, _), e in mine.items()
                                                        if e is not None})
            if len(errors) < 2:
                if cell:
                    data[group][codec] = cell
                continue
            a, b = errors[names[0]], errors[names[1]]
            shared = a.keys() & b.keys()
            both = [k for k in shared if a[k] is not None and b[k] is not None]
            cell['matched'] = len(both)
            cell['matched_mae'] = {n: sum(abs(e[k]) for k in both)/len(both) if both else None
                                   for n, e in zip(names, (a, b))}
            cell['new_over10'] = sum(1 for k in shared if a[k] is None and b[k] is not None
                                     and abs(b[k]) > 10)
            good = [{k for k in shared if e[k] is not None and abs(e[k]) <= 5} for e in (a, b)]
            people = sorted({p for p, _ in shared}, key=str)
            delta = [sum((p, w) in good[1] for pp, w in shared if pp == p)
                     - sum((p, w) in good[0] for pp, w in shared if pp == p) for p in people]
            # Windows within a person are dependent, so the person is the unit here.
            cell['paired'] = dict(
                within5_gained=len(good[1]-good[0]), within5_lost=len(good[0]-good[1]),
                people_better=sum(d > 0 for d in delta), people_worse=sum(d < 0 for d in delta),
                people_sign_p=sign_test(sum(d > 0 for d in delta), sum(d < 0 for d in delta)))
            data[group][codec] = cell
    kinds = {}
    for name in names:
        for row in models[name].get('controls', []):
            kinds.setdefault((row['group'], str(row['kind'])), {}).setdefault(name, []).append(row)
    for (group, kind), by_model in sorted(kinds.items()):
        cell = data.setdefault(f'{group}_controls', {}).setdefault(kind, {})
        for name, rows in by_model.items():
            hits = [r['bpm'] for r in rows if r['bpm'] is not None]
            cell[name] = dict(total=len(rows), accepted=len(hits))
            if kind in POSITIVES and hits:
                cell[name]['mae'] = sum(abs(b-int(kind)) for b in hits)/len(hits)
    return suppress(data)


def sign_test(better, worse):
    """Exact two-sided sign test. Ties are dropped."""
    n = better + worse
    if not n:
        return 1.
    tail = sum(math.comb(n, i) for i in range(min(better, worse)+1)) / 2**n
    return min(1., 2*tail)


# ---------------------------------------------------------------- aggregate checks

def _near_integer(value):
    return abs(value-round(value)) < 1e-6


def check_integrity(data, models=('prior', 'candidate'), windows=WINDOWS, groups=None):
    """Internal arithmetic of one aggregate file."""
    out = []
    fail = lambda where, detail: out.append(finding('aggregate_integrity', 'fail', where, detail))
    span = SEARCH[1]-SEARCH[0]
    for group in groups or [g for g in data if not g.endswith('_controls')]:
        totals = set()
        for codec, cell in data[group].items():
            sums = {}
            for name in models:
                if name not in cell:
                    continue
                row, where = cell[name], f'{group}/{codec}/{name}'
                n, acc, good, bad = row['total'], row['accepted'], row['within5'], row['over10']
                totals.add(n)
                if n <= 0 or n % windows:
                    fail(where, f'total {n} is not a multiple of {windows} windows per person')
                if not 0 <= acc <= n or good < 0 or bad < 0 or good+bad > acc:
                    fail(where, f'counts are inconsistent: {acc} accepted, {good} within 5, '
                                f'{bad} over 10 of {n}')
                if not math.isclose(row['coverage'], acc/n, abs_tol=1e-12):
                    fail(where, 'coverage is not accepted / all scheduled windows')
                if not math.isclose(row['yield5'], good/n, abs_tol=1e-12):
                    fail(where, 'yield5 is not within5 / all scheduled windows')
                people = row.get('people_with_output')
                if people is not None and not math.ceil(acc/windows) <= people <= min(acc, n//windows):
                    fail(where, f'{people} people with output cannot produce {acc} windows')
                mae = row['mae']
                if acc <= 1:
                    if mae is not None:
                        fail(where, 'MAE published for fewer than two accepted windows')
                elif mae is None:
                    fail(where, 'MAE missing')
                else:
                    total = mae*acc
                    mid = acc-good-bad
                    if not 6*mid+11*bad-1e-6 <= total <= 5*good+10*mid+span*bad+1e-6:
                        fail(where, f'MAE {mae:.3f} is impossible for the reported error counts')
                    if _near_integer(total):
                        sums[name] = round(total)
                    else:
                        out.append(finding('aggregate_integrity', 'warn', where,
                                           'absolute error sum is not an integer'))
                    if people == 1:
                        out.append(finding('aggregate_integrity', 'warn', where,
                                           f'MAE over {acc} windows describes one person'))
            if len(models) != 2 or not all(m in cell for m in models) or 'matched' not in cell:
                continue
            where = f'{group}/{codec}'
            a, b = cell[models[0]], cell[models[1]]
            both, fresh_bad = cell['matched'], cell.get('new_over10', 0)
            if not max(0, a['accepted']+b['accepted']-a['total']) <= both <= min(a['accepted'], b['accepted']):
                fail(where, f'{both} matched windows is impossible for {a["accepted"]} and '
                            f'{b["accepted"]} accepted')
            if fresh_bad > b['over10'] or fresh_bad > b['accepted']-both:
                fail(where, 'new_over10 exceeds candidate errors on newly accepted windows')
            if b['over10']-fresh_bad > both:
                fail(where, 'more inherited >10 errors than matched windows')
            for name, row in ((models[0], a), (models[1], b)):
                mm = cell['matched_mae'][name]
                if both <= 1:
                    if both == 1 and mm is not None:
                        fail(where, 'matched MAE published for a single window')
                    continue
                if mm is None:
                    fail(where, f'matched MAE missing for {name}')
                    continue
                part = mm*both
                if name in sums and part > sums[name]+1e-6:
                    fail(where, f'{name} matched error sum exceeds its total error sum')
                if name == models[1] and name in sums:
                    if part+1e-6 < 11*(b['over10']-fresh_bad) or sums[name]-part+1e-6 < 11*fresh_bad:
                        fail(where, 'matched MAE cannot hold the reported >10 errors')
        if len(totals) > 1:
            fail(group, f'scheduled windows differ across models or encodes: {sorted(totals)}')
    for group in [g for g in data if g.endswith('_controls')]:
        for kind, cell in data[group].items():
            for name, row in cell.items():
                where = f'{group}/{kind}/{name}'
                if not 0 <= row['accepted'] <= row['total'] or row['total'] <= 0:
                    fail(where, 'control counts are inconsistent')
                if kind in POSITIVES and row['accepted'] and 'mae' not in row:
                    fail(where, 'positive control has no error summary')
                if kind not in POSITIVES and 'mae' in row:
                    fail(where, 'negative control reports an error summary')
    return out


def pairs(base_data, cand_data, base_key, cand_key):
    """Yield (section, name, baseline row, candidate row, cell with paired fields or None)."""
    same = base_data is cand_data
    for section in cand_data:
        for name, cell in cand_data[section].items():
            base_cell = base_data.get(section, {}).get(name, {})
            yield (section, name, base_cell.get(base_key), cell.get(cand_key),
                   cell if same and 'matched' in cell else None)


def gates(base_data, cand_data=None, base_key='prior', cand_key='candidate', thresholds=None):
    """Compare a candidate with a baseline. Either one file with two models or two files."""
    cand_data = base_data if cand_data is None else cand_data
    t = dict(THRESHOLDS, **(thresholds or {}))
    out = []
    pooled = {}
    seen = set()
    for section, name, a, b, cell in pairs(base_data, cand_data, base_key, cand_key):
        where = f'{section}/{name}'
        seen.add((section, name))
        if b is None:
            out.append(finding('all_window_yield', 'fail', where, f'no {cand_key} result'))
            continue
        if a is None:
            out.append(finding('all_window_yield', 'fail', where,
                               f'no {base_key} baseline, cannot compare'))
            continue
        if section.endswith('_controls'):
            out += _noise(where, name, a, b, t)
            continue
        if a['total'] != b['total']:
            out.append(finding('all_window_yield', 'fail', where,
                               f'denominator changed from {a["total"]} to {b["total"]} scheduled '
                               'windows. Abstentions and exclusions must stay counted.'))
            continue
        n = b['total']
        extra = b['over10']-a['over10']
        fresh_bad = cell['new_over10'] if cell else None
        text = f'>10 BPM errors {a["over10"]} -> {b["over10"]} of {n}'
        if fresh_bad is not None:
            text += f', {fresh_bad} on windows the baseline abstained on'
        if extra > t['over10_increase']:
            out.append(finding('over10', 'fail', where, text))
        elif fresh_bad:
            out.append(finding('over10', 'warn', where, text))
        allowed = t['original_coverage_drop' if name == 'avi' else 'compressed_coverage_drop']
        text = f'accepted {a["accepted"]} -> {b["accepted"]} of {n}'
        if b['accepted'] < a['accepted']*(1-allowed):
            out.append(finding('coverage', 'fail', where, text))
        elif b['accepted'] < a['accepted']:
            out.append(finding('coverage', 'warn', where, text))
        pa, pb = a.get('people_with_output'), b.get('people_with_output')
        if pa is not None and pb is not None and pb < pa:
            out.append(finding('coverage', 'fail' if pb*2 <= pa else 'warn', where,
                               f'people with output {pa} -> {pb}'))
        text = f'within 5 BPM {a["within5"]} -> {b["within5"]} of all {n} windows'
        if b['within5'] < a['within5']-t['yield_drop']:
            out.append(finding('all_window_yield', 'fail', where, text))
        if b['accepted'] > a['accepted'] and b['within5'] <= a['within5']:
            out.append(finding('all_window_yield', 'warn', where,
                               f'{b["accepted"]-a["accepted"]} more accepted windows, no more '
                               'within 5 BPM'))
        if name != 'avi':
            row = pooled.setdefault(section, [0, 0, 0])
            row[0] += a['within5']
            row[1] += b['within5']
            row[2] += n
    for section, (ya, yb, n) in pooled.items():
        out.append(finding('all_window_yield', 'fail' if yb < ya else 'info',
                           f'{section}/compressed', f'within 5 BPM {ya} -> {yb} of all {n} windows'))
    for section in base_data:
        for name in base_data[section]:
            if (section, name) not in seen:
                out.append(finding('all_window_yield', 'fail', f'{section}/{name}',
                                   'present for the baseline, missing for the candidate'))
    return out


def _noise(where, kind, a, b, t):
    out = []
    if b['total'] != a['total']:
        out.append(finding('noise', 'fail', where,
                           f'control count changed from {a["total"]} to {b["total"]}'))
    text = f'accepts {a["accepted"]}/{a["total"]} -> {b["accepted"]}/{b["total"]}'
    if kind in POSITIVES:
        if b['accepted']*a['total'] < a['accepted']*b['total']:
            out.append(finding('noise', 'fail', where, f'positive control {text}'))
        elif b['accepted'] < b['total']:
            out.append(finding('noise', 'warn', where, f'positive control {text}'))
        if b.get('mae', 0) > a.get('mae', 0):
            out.append(finding('noise', 'fail', where,
                               f'positive control MAE {a.get("mae")} -> {b.get("mae")}'))
    elif kind in SHARED:
        # The protocol sets an absolute target here, whatever the baseline did.
        if b['accepted']:
            level = 'fail' if b['accepted'] >= t['shared_noise_rate']*b['total'] else 'warn'
            out.append(finding('noise', level, where, f'shared-noise {text}'))
    elif b['accepted']*a['total'] > a['accepted']*b['total']:
        out.append(finding('noise', 'fail', where, f'false {text}'))
    elif b['accepted']:
        out.append(finding('noise', 'warn', where, f'false {text}'))
    return out


def report(findings, not_run=()):
    checks = {}
    for name in CHECKS:
        mine = [f for f in findings if f['check'] == name]
        levels = {f['level'] for f in mine}
        status = ('not_run' if name in not_run and not mine else
                  'fail' if 'fail' in levels else 'warn' if 'warn' in levels else 'pass')
        checks[name] = dict(status=status,
                            findings=[{k: f[k] for k in ('level', 'where', 'detail')} for f in mine])
    statuses = {c['status'] for c in checks.values()}
    return dict(verdict='fail' if 'fail' in statuses else 'pass', checks=checks)


def audit_aggregates(base_data, cand_data=None, base_key='prior', cand_key='candidate',
                     thresholds=None):
    found = check_integrity(base_data, (base_key,) if cand_data is not None else (base_key, cand_key))
    if cand_data is not None:
        found += check_integrity(cand_data, (cand_key,))
    found += gates(base_data, cand_data, base_key, cand_key, thresholds)
    # Participant assignment and pairing are not observable in aggregates.
    return report(found, not_run=('disjoint_splits', 'paired_encodes'))


def audit_windows(baseline, candidate, splits=None, seeds=None, thresholds=None):
    models = dict(prior=baseline, candidate=candidate)
    found = check_records(models, splits, seeds)
    data = aggregate(models)
    found += check_integrity(data)
    found += gates(data, thresholds=thresholds)
    return report(found), data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    a = sub.add_parser('aggregates', help='audit public aggregate JSON')
    a.add_argument('baseline', type=Path)
    a.add_argument('candidate', type=Path, nargs='?',
                   help='second aggregate file. Omit to compare two models in one file.')
    a.add_argument('--baseline-key', default='prior')
    a.add_argument('--candidate-key', default='candidate')
    w = sub.add_parser('windows', help='audit private per-window outcome files')
    w.add_argument('baseline', type=Path)
    w.add_argument('candidate', type=Path)
    w.add_argument('--splits', type=Path, help='JSON object of group -> participants')
    w.add_argument('--emit-aggregates', type=Path, help='write the public aggregate JSON here')
    for p in (a, w):
        for name, value in THRESHOLDS.items():
            p.add_argument('--'+name.replace('_', '-'), type=float, default=value)
    args = parser.parse_args(argv)
    thresholds = {k: getattr(args, k) for k in THRESHOLDS}
    load = lambda path: json.loads(path.read_text())
    if args.mode == 'aggregates':
        result = audit_aggregates(load(args.baseline), load(args.candidate) if args.candidate else None,
                                  args.baseline_key, args.candidate_key, thresholds)
    else:
        result, data = audit_windows(load(args.baseline), load(args.candidate),
                                     load(args.splits) if args.splits else None, None, thresholds)
        if args.emit_aggregates:
            args.emit_aggregates.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')
    result['thresholds'] = thresholds
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(result['verdict'] == 'fail')


if __name__ == '__main__':
    sys.exit(main())
