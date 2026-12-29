"""Independent audit of a temporal network against the frozen Pulse v0.4 candidates.

Standard library only. Imports nothing from pulse/, runs no model, reads no
recordings and uses no network. Structural checks and the secondary gates come
from pulse_audit.py, vendored unchanged from qxlsz/pulse-audit-v04 at 1a8a18f.

Modes
  lock        verify lock.sha256 and print the lock id a candidate freeze must cite
  frozen      replay the locked gates on the tracked public v0.4 aggregates
  windows     score private per-window files of the baselines and a frozen candidate
  aggregates  recheck the public counts written by a windows run

Prior groups 23-32, 41-48 and 49-56 are replay. Ranks 57-64 and seeds
12000-12099 are reserved. Any input that names them is refused before scoring.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

import pulse_audit as base

HERE = Path(__file__).resolve().parent
SCHEMA = 'temporal-audit/1'
LOCKED = ('lock.json', 'temporal_audit.py', 'pulse_audit.py')
CHECKS = ('lock', 'baseline_replay', 'disjoint_splits', 'paired_encodes', 'aggregate_integrity',
          'noise', 'coverage', 'all_window_yield', 'over10', 'paired_regressions', 'improvement')
PER_BASELINE = ('coverage', 'all_window_yield', 'over10', 'paired_regressions', 'improvement')
NEEDS_WINDOWS = ('disjoint_splits', 'paired_encodes')
COUNTS = ('total', 'accepted', 'abstained', 'within5', 'over10')
VS = ('corrected', 'residual6to10', 'withheld', 'persistent', 'new', 'new_from_abstention',
      'new_from_accurate', 'matched', 'matched_before_over10', 'matched_after_over10',
      'gained_good', 'lost_good')
FREEZE = ('model', 'commit', 'checkpoint_sha256', 'lock', 'fit_participants')
WINDOW_ROW = {'group', 'participant', 'window', 'codec', 'label', 'bpm'}
CONTROL_ROW = {'group', 'kind', 'seed', 'bpm'}


class Refusal(Exception):
    """The audit declined to score. Nothing was computed from the inputs."""


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def span(pair):
    return range(pair[0], pair[1]+1)


def finding(check, level, where, detail):
    return dict(check=check, level=level, where=where, detail=detail)


# ---------------------------------------------------------------- lock

def load_lock(root=HERE):
    """Verify every file in lock.sha256 and return the lock with its id."""
    manifest = (root/'lock.sha256').read_bytes()
    names = []
    for line in manifest.decode().splitlines():
        want, name = line.split()
        names.append(name)
        if not (root/name).is_file() or digest(root/name) != want:
            raise Refusal(f'{name} differs from lock.sha256')
    if not set(LOCKED) <= set(names):
        raise Refusal('lock.sha256 does not cover the evaluator')
    lock = json.loads((root/'lock.json').read_text())
    lock['id'] = hashlib.sha256(manifest).hexdigest()
    lock['groups'] = {g: list(span(r)) for g, r in lock['groups'].items()}
    lock['control_seeds'] = {g: span(r) for g, r in lock['control_seeds'].items()}
    lock['reserved'] = dict(participants=set(span(lock['reserved']['participants'])),
                            seeds=span(lock['reserved']['seeds']))
    lock['kinds'] = lock['negatives']+lock['positives']
    return lock


def tracked(lock, name, repo=None):
    """A tracked public aggregate file, checked against its pinned digest."""
    path = (repo or HERE.parent)/name
    if not path.is_file() or digest(path) != lock['pins'][name]:
        raise Refusal(f'{name} is missing or differs from the pinned digest')
    return json.loads(path.read_text())


def published(lock, repo=None):
    """Frozen counts per baseline from pulse/v04-results.json: groups and control accepts."""
    data = tracked(lock, 'pulse/v04-results.json', repo)
    alias = lock['aliases']
    out = {}
    for name, spec in lock['baselines'].items():
        section, key = spec['published']
        groups, controls = {}, {}
        for group in lock['groups']:
            source = next(g for g in data[section] if alias.get(g, g) == group)
            groups[group] = {c: {k: cell[key][k] for k in COUNTS}
                             for c, cell in data[section][source].items()}
            block = str(lock['control_seeds'][group].start)
            controls[block] = {kind: {k: cell[key][k] for k in ('total', 'accepted')}
                               for kind, cell in data[section][source+'_controls'].items()}
        out[name] = dict(groups=groups, controls=controls)
    return out


# ---------------------------------------------------------------- admission

def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def admit(data, lock, name):
    """Schema check and holdout guard for one per-window file, before any scoring."""
    if (not isinstance(data, dict) or not isinstance(data.get('windows'), list)
            or not isinstance(data.get('controls'), list)):
        raise Refusal(f'{name}: expected an object with windows and controls lists')
    alias, reserved = lock['aliases'], lock['reserved']
    windows, controls = [], []
    for row in data['windows']:
        if not isinstance(row, dict) or set(row) != WINDOW_ROW:
            raise Refusal(f'{name}: window rows need exactly {sorted(WINDOW_ROW)}')
        if not (isinstance(row['group'], str) and isinstance(row['codec'], str)
                and type(row['participant']) is int and type(row['window']) is int
                and _number(row['label']) and (row['bpm'] is None or _number(row['bpm']))):
            raise Refusal(f'{name}: window row has a value of the wrong type')
        group = alias.get(row['group'], row['group'])
        if row['participant'] in reserved['participants']:
            raise Refusal(f'{name}: names a reserved holdout participant. Ranks 57-64 stay closed')
        if group not in lock['groups']:
            raise Refusal(f'{name}: group outside the locked replay groups')
        windows.append(dict(row, group=group))
    for row in data['controls']:
        if not isinstance(row, dict) or set(row) != CONTROL_ROW:
            raise Refusal(f'{name}: control rows need exactly {sorted(CONTROL_ROW)}')
        if not (isinstance(row['group'], str) and type(row['seed']) is int
                and (row['bpm'] is None or _number(row['bpm']))):
            raise Refusal(f'{name}: control row has a value of the wrong type')
        group = alias.get(row['group'], row['group'])
        if row['seed'] in reserved['seeds']:
            raise Refusal(f'{name}: uses a reserved control seed. Seeds 12000-12099 stay closed')
        if group not in lock['groups'] or str(row['kind']) not in lock['kinds']:
            raise Refusal(f'{name}: control group or kind outside the lock')
        controls.append(dict(row, group=group, kind=str(row['kind'])))
    return dict(windows=windows, controls=controls)


def check_freeze(candidate, lock, checkpoint=None):
    """The candidate must cite this lock and a fixed checkpoint before it is scored."""
    freeze = candidate.get('freeze') if isinstance(candidate, dict) else None
    if not isinstance(freeze, dict) or set(freeze) != set(FREEZE):
        raise Refusal(f'candidate needs a freeze record with exactly {list(FREEZE)}')
    fit = freeze['fit_participants']
    if (not isinstance(freeze['model'], str) or not re.fullmatch(r'[0-9a-f]{40}', str(freeze['commit']))
            or not re.fullmatch(r'[0-9a-f]{64}', str(freeze['checkpoint_sha256']))
            or not isinstance(fit, list) or any(type(p) is not int for p in fit)):
        raise Refusal('freeze record needs a 40-hex commit, 64-hex checkpoint digest and integer ranks')
    if freeze['lock'] != lock['id']:
        raise Refusal('candidate was frozen against another lock. Refreeze against `lock` output')
    if set(fit) & lock['reserved']['participants']:
        raise Refusal('freeze lists reserved holdout participants in fitting')
    if checkpoint is not None and digest(checkpoint) != freeze['checkpoint_sha256']:
        raise Refusal('checkpoint file does not match the frozen digest')
    out = []
    outside = set(fit)-set(lock['fit'])
    if outside or len(set(fit)) != len(fit):
        out.append(finding('disjoint_splits', 'fail', 'freeze',
                           f'{len(outside)} fitting participants outside the locked FIT group '
                           f'or listed twice'))
    return freeze, out


# ---------------------------------------------------------------- counts

def _state(error):
    if error is None:
        return 'A'
    return 'G' if abs(error) <= 5 else 'M' if abs(error) <= 10 else 'B'


def counts(errors):
    states = Counter(_state(e) for e in errors)
    total = sum(states.values())
    return dict(total=total, accepted=total-states['A'], abstained=states['A'],
                within5=states['G'], over10=states['B'])


def versus(before, after):
    """Paired transitions on identical windows, in the pair-replay.json vocabulary."""
    moves = Counter((_state(before[k]), _state(after[k])) for k in before)
    n = lambda a, b: sum(v for (x, y), v in moves.items() if x in a and y in b)
    return dict(corrected=n('B', 'G'), residual6to10=n('B', 'M'), withheld=n('B', 'A'),
                persistent=n('B', 'B'), new=n('AGM', 'B'), new_from_abstention=n('A', 'B'),
                new_from_accurate=n('G', 'B'), matched=n('GMB', 'GMB'),
                matched_before_over10=n('B', 'GMB'), matched_after_over10=n('GMB', 'B'),
                gained_good=n('AMB', 'G'), lost_good=n('G', 'AMB'))


def _errors(data, group, codec):
    return {(r['group'], r['participant'], r['window']):
            None if r['bpm'] is None else r['bpm']-r['label']
            for r in data['windows'] if r['codec'] == codec and group in (r['group'], 'combined')}


def tables(models, lock):
    """Group-level counts for every model and paired transitions into the candidate."""
    groups, people = {}, {}
    for group in [*lock['groups'], 'combined']:
        groups[group] = {}
        for codec in lock['codecs']:
            errors = {name: _errors(data, group, codec) for name, data in models.items()}
            cell = {name: counts(e.values()) for name, e in errors.items()}
            cell['vs'] = {name: versus(e, errors['candidate'])
                          for name, e in errors.items() if name != 'candidate'}
            groups[group][codec] = cell
            if group == 'combined':
                good = {name: Counter(k[:2] for k, e in es.items() if _state(e) == 'G')
                        for name, es in errors.items()}
                for name in cell['vs']:
                    delta = [good['candidate'][p]-good[name][p]
                             for p in {k[:2] for k in errors[name]}]
                    better, worse = sum(d > 0 for d in delta), sum(d < 0 for d in delta)
                    people.setdefault(name, {})[codec] = dict(
                        better=better, worse=worse, sign_p=base.sign_test(better, worse))
    return groups, people


def control_table(models, lock):
    """Accepts and failures per seed block, kind and model."""
    controls = {}
    for group, seeds in lock['control_seeds'].items():
        block = controls[str(seeds.start)] = {}
        for kind in lock['kinds']:
            block[kind] = {}
            for name, data in models.items():
                rows = [r for r in data['controls'] if (r['group'], r['kind']) == (group, kind)]
                hits = [r['bpm'] for r in rows if r['bpm'] is not None]
                wrong = (len(hits) if kind in lock['negatives'] else
                         sum(r['bpm'] != int(kind) for r in rows))
                block[kind][name] = dict(total=len(rows), accepted=len(hits), failures=wrong)
    return controls


# ---------------------------------------------------------------- checks

def check_complete(models, lock):
    """Every model must supply exactly the scheduled windows and controls, once each."""
    want = {(g, p, w, c) for g, ranks in lock['groups'].items() for p in ranks
            for w in range(lock['windows']) for c in lock['codecs']}
    seeds = {(g, k, s) for g, r in lock['control_seeds'].items() for k in lock['kinds'] for s in r}
    out = []
    for name, data in models.items():
        keys = [(r['group'], r['participant'], r['window'], r['codec']) for r in data['windows']]
        if len(keys) != len(want) or set(keys) != want:
            out.append(finding('paired_encodes', 'fail', name,
                               f'{len(keys)} window rows, {len(set(keys) & want)} of {len(want)} '
                               'scheduled attempts present. Abstentions stay in the denominator'))
        keys = [(r['group'], r['kind'], r['seed']) for r in data['controls']]
        if len(keys) != len(seeds) or set(keys) != seeds:
            out.append(finding('noise', 'fail', name,
                               f'{len(keys)} control rows, {len(set(keys) & seeds)} of {len(seeds)} '
                               'scheduled controls present'))
    return out


def check_tables(groups, controls, lock, names):
    """Arithmetic that must hold between the published counts."""
    out = []
    fail = lambda where, detail: out.append(finding('aggregate_integrity', 'fail', where, detail))
    if set(groups) != {*lock['groups'], 'combined'}:
        fail('groups', 'groups differ from the lock')
        return out
    for group, cells in groups.items():
        size = lock['windows']*(len(lock['groups'][group]) if group != 'combined' else
                                sum(map(len, lock['groups'].values())))
        if set(cells) != set(lock['codecs']):
            fail(group, 'encodes differ from the lock')
            return out
        for codec, cell in cells.items():
            where = f'{group}/{codec}'
            for name in [*names, 'candidate']:
                row = cell[name]
                if (row['total'] != size or row['accepted']+row['abstained'] != size
                        or min(row.values()) < 0 or row['within5']+row['over10'] > row['accepted']):
                    fail(f'{where}/{name}', f'counts are inconsistent for {size} attempts')
                if group == 'combined' and any(row[k] != sum(groups[g][codec][name][k]
                                                             for g in lock['groups']) for k in COUNTS):
                    fail(f'{where}/{name}', 'combined counts are not the sum of the groups')
            after = cell['candidate']
            for name in names:
                before, t = cell[name], cell['vs'][name]
                if group == 'combined' and any(t[k] != sum(groups[g][codec]['vs'][name][k]
                                                           for g in lock['groups']) for k in VS):
                    fail(f'{where}/vs/{name}', 'combined transitions are not the sum of the groups')
                rules = (
                    min(t[k] for k in VS) >= 0,
                    before['over10'] == t['corrected']+t['residual6to10']+t['withheld']+t['persistent'],
                    after['over10'] == t['new']+t['persistent'],
                    after['within5']-before['within5'] == t['gained_good']-t['lost_good'],
                    t['matched_before_over10'] == t['corrected']+t['residual6to10']+t['persistent'],
                    t['matched_after_over10'] == t['persistent']+t['new']-t['new_from_abstention'],
                    t['new'] >= t['new_from_abstention']+t['new_from_accurate'],
                    max(0, before['accepted']+after['accepted']-size) <= t['matched']
                    <= min(before['accepted'], after['accepted']),
                    t['withheld'] <= before['accepted']-t['matched'],
                    t['new_from_abstention'] <= after['accepted']-t['matched'],
                    t['lost_good'] <= before['within5'] and t['gained_good'] <= after['within5'],
                )
                if not all(rules):
                    fail(f'{where}/vs/{name}', f'transition rules {[i for i, r in enumerate(rules) if not r]} '
                                               'do not hold')
    for block, kinds in controls.items():
        for kind, cell in kinds.items():
            for name, row in cell.items():
                if not 0 <= row['failures'] <= row['total'] or not 0 <= row['accepted'] <= row['total']:
                    fail(f'controls/{block}/{kind}/{name}', 'control counts are inconsistent')
    return out


def check_baselines(groups, controls, lock, names, frozen):
    """Each baseline file must reproduce the v0.4 counts that were published."""
    out = []
    for name in names:
        want = frozen[name]
        for group in lock['groups']:
            for codec in lock['codecs']:
                got = {k: groups[group][codec][name][k] for k in COUNTS}
                if got != want['groups'][group][codec]:
                    out.append(finding('baseline_replay', 'fail', f'{name}/{group}/{codec}',
                                       'accepted, within 5, over 10 '
                                       f'{[got[k] for k in COUNTS[1:]]} replayed, '
                                       f'{[want["groups"][group][codec][k] for k in COUNTS[1:]]} published'))
        for block, kinds in want['controls'].items():
            for kind, row in kinds.items():
                got = controls.get(block, {}).get(kind, {}).get(name)
                if got is None or (got['total'], got['accepted']) != (row['total'], row['accepted']):
                    out.append(finding('baseline_replay', 'fail', f'{name}/controls/{block}/{kind}',
                                       'control accepts differ from the published counts'))
    return out


def check_noise(controls, lock, name='candidate'):
    out = []
    t = lock['gates']
    blocks = {str(r.start): len(r) for r in lock['control_seeds'].values()}
    if set(controls) != set(blocks):
        return [finding('noise', 'fail', 'controls', 'seed blocks differ from the lock')]
    for block, size in blocks.items():
        if set(controls[block]) != set(lock['kinds']):
            out.append(finding('noise', 'fail', f'controls/{block}', 'control kinds differ from the lock'))
            continue
        for kind in lock['kinds']:
            row, where = controls[block][kind].get(name), f'controls/{block}/{kind}'
            if row is None or row['total'] != size:
                out.append(finding('noise', 'fail', where, f'not all {size} seeds were scored'))
            elif kind in lock['negatives'] and row['accepted'] > t['negative_accepts']:
                out.append(finding('noise', 'fail', where,
                                   f'{row["accepted"]} of {size} negative controls accepted'))
            elif kind in lock['positives'] and (row['failures'] > t['positive_failures']
                                                or row['accepted'] != size):
                out.append(finding('noise', 'fail', where,
                                   f'{size-row["accepted"]} of {size} abstained and {row["failures"]} '
                                   f'in all were not recovered exactly'))
    return out


def gates(groups, lock, name, people=None):
    """Locked comparison of the candidate with one baseline on pooled replay."""
    t, pooled, out = lock['gates'], groups['combined'], []
    add = lambda check, level, where, detail: out.append(
        finding(check, level, f'{name}/{where}', detail))
    total = lambda model, key: sum(pooled[c][model][key] for c in lock['codecs'])

    a, b = total(name, 'over10'), total('candidate', 'over10')
    text = f'errors over 10 BPM {a} -> {b} of {total(name, "total")} attempts on all encodes'
    add('over10', 'fail' if b > a+t['over10_increase'] else 'info', 'combined', text)
    add('improvement', 'fail' if b >= a else 'info', 'combined', text)
    a, b = pooled['avi'][name]['over10'], pooled['avi']['candidate']['over10']
    add('over10', 'fail' if b > a+t['original_over10_increase'] else 'info', 'combined/avi',
        f'errors over 10 BPM on originals {a} -> {b}')
    for group in lock['groups']:
        for codec in lock['codecs']:
            a, b = (groups[group][codec][m]['over10'] for m in (name, 'candidate'))
            if b > a:
                add('over10', 'warn', f'{group}/{codec}', f'errors over 10 BPM {a} -> {b}')

    num, den = t['retention']
    for codec in lock['codecs']:
        for key, check, label in (('accepted', 'coverage', 'accepted'),
                                  ('within5', 'all_window_yield', 'within 5 BPM')):
            a, b = pooled[codec][name][key], pooled[codec]['candidate'][key]
            level = 'info'
            if codec in t['gated_codecs'] and b < a:
                level = 'fail' if b*den < a*num else 'warn'
            add(check, level, f'combined/{codec}',
                f'{label} {a} -> {b} of all {pooled[codec][name]["total"]} attempts')

    v = {k: sum(pooled[c]['vs'][name][k] for c in lock['codecs']) for k in VS}
    add('paired_regressions', 'fail' if v['new_from_accurate'] > t['accurate_to_over10'] else 'info',
        'combined', f'{v["new_from_accurate"]} readings within 5 BPM became errors over 10 BPM')
    if v['new_from_abstention']:
        add('paired_regressions', 'warn', 'combined',
            f'{v["new_from_abstention"]} errors over 10 BPM on baseline abstentions')
    for codec in t['gated_codecs']:
        w = pooled[codec]['vs'][name]
        if w['lost_good'] > w['gained_good']:
            add('paired_regressions', 'warn', f'combined/{codec}',
                f'{w["lost_good"]} within-5 readings lost, {w["gained_good"]} gained')
        who = (people or {}).get(name, {}).get(codec)
        if who and who['worse'] > who['better']:
            add('paired_regressions', 'warn', f'combined/{codec}',
                'more participants lost within-5 readings than gained them')
    add('paired_regressions', 'info', 'combined',
        f'baseline errors over 10 BPM: {v["corrected"]} corrected, {v["residual6to10"]} now 6-10, '
        f'{v["withheld"]} withheld, {v["persistent"]} persistent. {v["new"]} new')
    return out


def report(found, names, lock, not_run=()):
    """Statuses per check. Baselines that are not required are described, not gated."""
    checks, by = {}, {name: {} for name in names}
    optional = tuple(n+'/' for n, s in lock['baselines'].items() if not s['required'])
    worst = lambda rows: ('fail' if any(f['level'] == 'fail' for f in rows) else
                          'warn' if any(f['level'] == 'warn' for f in rows) else 'pass')
    for check in CHECKS:
        mine = [f for f in found if f['check'] == check]
        gated = [f for f in mine if not (check in PER_BASELINE and f['where'].startswith(optional))]
        status = 'not_run' if check in not_run and not mine else worst(gated)
        checks[check] = dict(status=status, findings=[{k: f[k] for k in ('level', 'where', 'detail')}
                                                      for f in mine])
        if check in PER_BASELINE:
            for name in names:
                rows = [f for f in mine if f['where'].split('/')[0] == name]
                by[name][check] = 'not_run' if check in not_run and not rows else worst(rows)
    status = {k: v['status'] for k, v in checks.items()}
    if any(v == 'fail' for k, v in status.items() if k != 'improvement'):
        verdict = 'fail'
    elif status['improvement'] != 'pass':
        verdict = 'no_improvement' if status['improvement'] == 'fail' else 'incomplete'
    else:
        verdict = 'incomplete' if 'not_run' in status.values() else 'pass'
    # This evaluator replays prior data. It never makes the holdout eligible.
    return dict(schema=SCHEMA, verdict=verdict, holdout_eligible=False, checks=checks, by_baseline=by)


# ---------------------------------------------------------------- modes

def audit_windows(baselines, candidate, lock, checkpoint=None, frozen=None):
    """Full audit. Returns (private report, public aggregates). Raises Refusal before scoring."""
    required = {n for n, s in lock['baselines'].items() if s['required']}
    if not required <= set(baselines) <= set(lock['baselines']):
        raise Refusal(f'baselines must include {sorted(required)} from {sorted(lock["baselines"])}')
    freeze, found = check_freeze(candidate, lock, checkpoint)
    models = {name: admit(data, lock, name) for name, data in baselines.items()}
    models['candidate'] = admit(candidate, lock, 'candidate')
    names = list(baselines)

    splits = dict(lock['groups'], fit=lock['fit'], pilot=lock['pilot'],
                  holdout=sorted(lock['reserved']['participants']))
    base.GROUPS = tuple(lock['groups'])
    secondary, vendored = {}, {}
    for name in names:
        pair = dict(prior=models[name], candidate=models['candidate'])
        structure = base.check_records(pair, splits, lock['control_seeds'], lock['windows'],
                                       tuple(lock['codecs']))
        vendored[name] = base.aggregate(pair, tuple(lock['codecs']))
        integrity = base.check_integrity(vendored[name])
        found += [dict(f, where=f'{name}/{f["where"]}') for f in structure+integrity]
        secondary[name] = {k: v['status'] for k, v in
                           base.report(structure+integrity+base.gates(vendored[name]))['checks'].items()}
    incomplete = check_complete(models, lock)
    found += incomplete
    controls = control_table(models, lock)
    groups, people, not_run = {}, {}, ()
    if any(f['check'] == 'paired_encodes' for f in incomplete):
        # Without identical scheduled windows no paired count means anything.
        not_run = ('baseline_replay', *PER_BASELINE)
    else:
        groups, people = tables(models, lock)
        found += check_tables(groups, controls, lock, names)
        found += check_baselines(groups, controls, lock, names,
                                 published(lock) if frozen is None else frozen)
        for name in names:
            found += gates(groups, lock, name, people)
    found += check_noise(controls, lock)
    result = report(found, names, lock, not_run)
    result.update(scope='windows', lock=lock['id'], freeze=freeze, secondary_audit=secondary,
                  groups=groups, controls=controls, people=people, vendored=vendored)
    public = dict(schema=SCHEMA, scope='windows', lock=lock['id'],
                  freeze=dict({k: freeze[k] for k in FREEZE[:4]},
                              fit_participants=len(freeze['fit_participants'])),
                  verdict=result['verdict'], holdout_eligible=False,
                  checks={k: dict(status=v['status'],
                                  fail=sum(f['level'] == 'fail' for f in v['findings']),
                                  warn=sum(f['level'] == 'warn' for f in v['findings']))
                          for k, v in result['checks'].items()},
                  by_baseline=result['by_baseline'], secondary_audit=secondary,
                  groups=groups, controls=controls)
    return result, public


def audit_aggregates(public, lock, frozen=None):
    """Recheck a public file from a windows run. Splits and pairing cannot be seen here."""
    if not isinstance(public, dict) or public.get('schema') != SCHEMA or 'groups' not in public:
        raise Refusal(f'expected a {SCHEMA} public file')
    if public.get('lock') != lock['id']:
        raise Refusal('aggregates were scored under another lock')
    for value in _walk(public):
        if value in ('participant', 'label', 'bpm', 'windows', 'people', 'vendored'):
            raise Refusal('file carries private fields. Only the public output belongs here')
    groups, controls = public['groups'], public.get('controls', {})
    if not groups:
        raise Refusal('the windows run produced no paired counts')
    try:
        names = [n for n in lock['baselines'] if n in groups['combined'][lock['codecs'][0]]['vs']]
        found = check_tables(groups, controls, lock, names)
        if not found:
            found += check_baselines(groups, controls, lock, names,
                                     published(lock) if frozen is None else frozen)
            for name in names:
                found += gates(groups, lock, name)
        found += check_noise(controls, lock)
    except (KeyError, TypeError, AttributeError):
        raise Refusal('public file does not follow the schema') from None
    if not {n for n, s in lock['baselines'].items() if s['required']} <= set(names):
        found.append(finding('baseline_replay', 'fail', 'baselines', 'a required baseline is absent'))
    result = report(found, names, lock, NEEDS_WINDOWS)
    claimed = public.get('by_baseline')
    if claimed != result['by_baseline']:
        result['checks']['aggregate_integrity']['status'] = 'fail'
        result['checks']['aggregate_integrity']['findings'].append(
            dict(level='fail', where='by_baseline', detail='claimed gate statuses do not follow from the counts'))
        result['verdict'] = 'fail'
    result.update(scope='aggregates', lock=lock['id'],
                  claimed={k: public.get('checks', {}).get(k, {}).get('status') for k in NEEDS_WINDOWS})
    return result


def _walk(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)


def audit_frozen(lock, repo=None):
    """Replay the locked gates on tracked v0.4 aggregates. The pairwise proposal is the candidate."""
    replay = tracked(lock, 'pulse/pair-replay.json', repo)
    frozen = published(lock, repo)
    names = list(lock['baselines'])
    rename = lambda cell: {('candidate' if k == 'proposed' else k): v for k, v in cell.items()}
    groups = {g: {c: rename(cell) for c, cell in replay[g].items()} for g in [*lock['groups'], 'combined']}
    controls = {block: {kind: rename(cell) for kind, cell in kinds.items()}
                for block, kinds in replay['controls'].items()}
    found = check_tables(groups, controls, lock, names)
    found += check_baselines(groups, controls, lock, names, frozen)
    for name in names:
        found += gates(groups, lock, name)
    found += check_noise(controls, lock)
    if replay.get('holdout_eligible') is not False:
        found.append(finding('lock', 'fail', 'pulse/pair-replay.json', 'holdout is not recorded closed'))
    result = report(found, names, lock, NEEDS_WINDOWS)
    result.update(scope='frozen', lock=lock['id'], candidate='pairwise proposal at ff1c44e',
                  pins={k: v for k, v in lock['pins'].items()},
                  combined={c: {n: cell[n] for n in [*names, 'candidate']}
                            for c, cell in groups['combined'].items()})
    return result


def receipts(out, lock, freeze, inputs, verdict):
    """Append this scoring to the private log and report earlier scorings under the lock."""
    path = out/'receipts.json'
    log = json.loads(path.read_text()) if path.exists() else []
    earlier = {r['checkpoint_sha256'] for r in log if r['lock'] == lock['id']}
    earlier.discard(freeze['checkpoint_sha256'])
    log.append(dict(lock=lock['id'], commit=freeze['commit'], verdict=verdict,
                    checkpoint_sha256=freeze['checkpoint_sha256'], inputs=inputs))
    path.write_text(json.dumps(log, indent=2)+'\n')
    return len(earlier)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('lock', help='verify the lock and print its id')
    sub.add_parser('frozen', help='replay the gates on tracked public v0.4 aggregates')
    a = sub.add_parser('aggregates', help='recheck a public file written by a windows run')
    a.add_argument('public', type=Path)
    w = sub.add_parser('windows', help='score private per-window files')
    w.add_argument('--baseline', action='append', required=True, metavar='NAME=PATH',
                   help='single=..., offline=... and optionally expanded=...')
    w.add_argument('--candidate', type=Path, required=True)
    w.add_argument('--checkpoint', type=Path, help='local weights file, hashed and compared only')
    w.add_argument('--out', type=Path, required=True, help='private directory under .private/')
    args = parser.parse_args(argv)
    load = lambda path: json.loads(Path(path).read_text())
    try:
        lock = load_lock()
        if args.mode == 'lock':
            result = dict(lock=lock['id'], groups={g: [r[0], r[-1]] for g, r in lock['groups'].items()},
                          reserved_participants=[57, 64], reserved_seeds=[12000, 12099],
                          baselines={n: s['freeze'] for n, s in lock['baselines'].items()},
                          gates=lock['gates'], verdict='pass')
        elif args.mode == 'frozen':
            result = audit_frozen(lock)
        elif args.mode == 'aggregates':
            result = audit_aggregates(load(args.public), lock)
        else:
            os.umask(0o077)
            out = args.out.resolve()
            if '.private' not in out.parts:
                raise Refusal('--out must lie under a .private/ directory, which Git ignores')
            paths = dict(item.split('=', 1) for item in args.baseline)
            result, public = audit_windows({n: load(p) for n, p in paths.items()},
                                           load(args.candidate), lock, args.checkpoint)
            out.mkdir(parents=True, exist_ok=True)
            inputs = {n: digest(p) for n, p in {**paths, 'candidate': args.candidate}.items()}
            others = receipts(out, lock, result['freeze'], inputs, result['verdict'])
            if others:
                note = dict(level='warn', where='receipts', detail=(
                    f'{others} other frozen candidates were already scored on this replay here. '
                    'Replay is not model selection'))
                result['checks']['lock']['findings'].append(note)
                result['checks']['lock']['status'] = public['checks']['lock']['status'] = 'warn'
                public['checks']['lock']['warn'] += 1
            tag = result['freeze']['checkpoint_sha256'][:12]
            (out/f'report-{tag}.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
            (out/f'public-{tag}.json').write_text(json.dumps(public, indent=2, allow_nan=False)+'\n')
            result = public
    except Refusal as error:
        print(json.dumps(dict(schema=SCHEMA, verdict='refused', holdout_eligible=False,
                              reason=str(error)), indent=2))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(result['verdict'] != 'pass')


if __name__ == '__main__':
    sys.exit(main())
