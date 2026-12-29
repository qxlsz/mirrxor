"""Independent grouped FIT development audit of the v0.5 hybrid against single-window v0.4.

Standard library only. Reads one private paired file of derived outputs: per
attempt the contact label, the single-window v0.4 estimate and the hybrid
estimate, plus the fold that produced them. Runs no model and reads no
recordings, features or weights. The paired rows are adapted to the format of
development.py, so every locked temporal gate applies unchanged. On top, this
audit locks four hybrid checks:

  fixed_coverage   the hybrid accepts exactly the attempts v0.4 accepts
  fold_exclusion   no model scored a participant it was fitted or selected on
  encode_yield     within-5 readings do not fall on any encode
  encode_over10    errors over 10 BPM do not rise on any encode

Modes
  lock    verify hybrid.sha256 and print the lock id a paired file must cite
  pairs   audit a private paired file and write a private and a public report

Development diagnostics only. A result opens neither replay nor the holdout.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

import development
import temporal_audit as audit

HERE = Path(__file__).resolve().parent
SCHEMA = 'hybrid-audit/1'
PAIRS = 'hybrid-pairs/1'
LOCKED = ('hybrid-lock.json', 'hybrid.py', 'development.py', 'lock.sha256')
CHECKS = ('fixed_coverage', 'fold_exclusion', 'baseline_controls', 'encode_yield', 'encode_over10')
NEEDS_PAIRING = ('encode_yield', 'encode_over10')
FREEZE = {'model', 'commit', 'lock', 'folds'}
MODEL = {'checkpoint_sha256', 'fit_participants'}
WINDOW_ROW = {'participant', 'window', 'codec', 'label', 'fold', 'v04', 'hybrid'}
CONTROL_ROW = {'kind', 'seed', 'fold', 'v04', 'hybrid'}
OPTIONAL = {'temporal'}
FULL = 'full'


def load_lock(root=HERE):
    """Verify hybrid.sha256, which also pins the temporal lock, and return both locks."""
    base = audit.load_lock(root)
    manifest = (root/'hybrid.sha256').read_bytes()
    names = []
    for line in manifest.decode().splitlines():
        want, name = line.split()
        names.append(name)
        if not (root/name).is_file() or audit.digest(root/name) != want:
            raise audit.Refusal(f'{name} differs from hybrid.sha256')
    if not set(LOCKED) <= set(names):
        raise audit.Refusal('hybrid.sha256 does not cover the evaluator')
    lock = json.loads((root/'hybrid-lock.json').read_text())
    if lock['pairs_schema'] != PAIRS or lock['folds'] != development.FOLDS:
        raise audit.Refusal('hybrid-lock.json does not describe this evaluator')
    lock.update(id=hashlib.sha256(manifest).hexdigest(), base=base,
                models=[f'fold{k}' for k in range(lock['folds'])]+[FULL])
    return lock


# ---------------------------------------------------------------- admission

def _bpm(value):
    return value is None or audit._number(value)


def admit(data, lock):
    """Schema check, lock check and replay and holdout guards, before any scoring."""
    base = lock['base']
    if (not isinstance(data, dict) or data.get('schema') != PAIRS
            or set(data) != {'schema', 'freeze', 'windows', 'controls'}
            or not isinstance(data['windows'], list) or not isinstance(data['controls'], list)):
        raise audit.Refusal(f'expected a {PAIRS} object with exactly schema, freeze, windows and controls')
    freeze = data['freeze']
    if not isinstance(freeze, dict) or set(freeze) != FREEZE or not isinstance(freeze['folds'], dict):
        raise audit.Refusal(f'freeze needs exactly {sorted(FREEZE)}')
    if not isinstance(freeze['model'], str) or not re.fullmatch(r'[0-9a-f]{40}', str(freeze['commit'])):
        raise audit.Refusal('freeze needs a model name and a 40-hex commit')
    if freeze['lock'] != lock['id']:
        raise audit.Refusal('paired file cites another lock. Use the id printed by `lock`')
    if set(freeze['folds']) != set(lock['models']):
        raise audit.Refusal(f'freeze.folds needs exactly {lock["models"]}')
    for name, model in freeze['folds'].items():
        fit = model.get('fit_participants') if isinstance(model, dict) else None
        if (set(model if isinstance(model, dict) else ()) != MODEL
                or not re.fullmatch(r'[0-9a-f]{64}', str(model['checkpoint_sha256']))
                or not isinstance(fit, list) or any(type(p) is not int for p in fit)):
            raise audit.Refusal(f'freeze.folds.{name} needs a 64-hex checkpoint digest and integer ranks')
        if set(fit) & base['reserved']['participants']:
            raise audit.Refusal('freeze lists reserved holdout participants in fitting')
    for row in data['windows']:
        if not isinstance(row, dict) or not WINDOW_ROW <= set(row) <= WINDOW_ROW | OPTIONAL:
            raise audit.Refusal(f'window rows need exactly {sorted(WINDOW_ROW)}, optionally temporal')
        if not (type(row['participant']) is int and type(row['window']) is int
                and isinstance(row['codec'], str) and isinstance(row['fold'], str)
                and audit._number(row['label'])
                and all(_bpm(row.get(k)) for k in ('v04', 'hybrid', 'temporal'))):
            raise audit.Refusal('window row has a value of the wrong type')
        if row['participant'] in base['reserved']['participants']:
            raise audit.Refusal('names a reserved holdout participant. Ranks 57-64 stay closed')
        if row['participant'] not in base['fit']:
            raise audit.Refusal('development reads FIT participants only')
    for row in data['controls']:
        if not isinstance(row, dict) or not CONTROL_ROW <= set(row) <= CONTROL_ROW | OPTIONAL:
            raise audit.Refusal(f'control rows need exactly {sorted(CONTROL_ROW)}, optionally temporal')
        if not (isinstance(row['kind'], str) and type(row['seed']) is int
                and all(_bpm(row.get(k)) for k in ('v04', 'hybrid', 'temporal'))):
            raise audit.Refusal('control row has a value of the wrong type')
        if row['seed'] in base['reserved']['seeds']:
            raise audit.Refusal('uses a reserved control seed. Seeds 12000-12099 stay closed')
        if row['kind'] not in base['kinds'] or row['fold'] != FULL:
            raise audit.Refusal('control kind outside the lock, or control not scored by the full refit')
    return data


def fold(rank):
    return development.fold(rank)


def adapt(data, column):
    """One model's column of the paired rows in the development.py row format."""
    folds = {fold(k) for k in range(development.FOLDS)}
    return dict(
        windows=[dict(group=r['fold'] if r['fold'] in folds else fold(r['participant']),
                      participant=r['participant'], window=r['window'], codec=r['codec'],
                      label=r['label'], bpm=r.get(column)) for r in data['windows']],
        controls=[dict(group='development', kind=r['kind'], seed=r['seed'], bpm=r.get(column))
                  for r in data['controls']])


# ---------------------------------------------------------------- hybrid checks

def check_coverage(data, lock):
    """The hybrid keeps the single-window v0.4 acceptance mask on every attempt."""
    out, table = [], {}
    for codec in lock['base']['codecs']:
        rows = [r for r in data['windows'] if r['codec'] == codec]
        accepts = sum(r['v04'] is None and r['hybrid'] is not None for r in rows)
        abstains = sum(r['v04'] is not None and r['hybrid'] is None for r in rows)
        changed = sum(None not in (r['v04'], r['hybrid']) and r['v04'] != r['hybrid'] for r in rows)
        table[codec] = dict(new_accepts=accepts, new_abstentions=abstains, changed_readings=changed)
        bad = accepts > lock['gates']['new_accepts'] or abstains > lock['gates']['new_abstentions']
        out.append(audit.finding(
            'fixed_coverage', 'fail' if bad else 'info', codec,
            f'{accepts} accepts on v0.4 abstentions, {abstains} v0.4 readings withheld, '
            f'{changed} accepted readings changed'))
    return out, table


def check_folds(data, lock):
    """Every window is scored by its rank-modulo fold model, which never saw that rank."""
    base, models = lock['base'], data['freeze']['folds']
    out = []
    add = lambda level, where, detail: out.append(audit.finding('fold_exclusion', level, where, detail))
    # Models sharing a checkpoint are one model. It saw every rank any of them lists.
    seen = {}
    for model in models.values():
        seen.setdefault(model['checkpoint_sha256'], set()).update(model['fit_participants'])
    shared = len(models)-len(seen)
    if shared:
        add('warn', 'freeze', f'{shared} models repeat the checkpoint of another model')
    for name in lock['models']:
        fit = models[name]['fit_participants']
        outside = set(fit)-set(base['fit'])
        if outside or len(set(fit)) != len(fit):
            add('fail', f'freeze/{name}', f'{len(outside)} fitting participants outside the locked FIT '
                                           'group or listed twice')
        if name == FULL:
            continue
        held = {p for p in base['fit'] if fold(p) == name}
        leaked = held & seen[models[name]['checkpoint_sha256']]
        missing = set(base['fit'])-held-set(fit)
        if len(leaked) > lock['gates']['fold_leaks']:
            add('fail', f'freeze/{name}', f'{len(leaked)} held-out participants were used to fit or '
                                           'select the model that scores them')
        if missing:
            add('warn', f'freeze/{name}', f'{len(missing)} training participants are not listed as fitted')
    wrong = sum(r['fold'] != fold(r['participant']) for r in data['windows'])
    own = sum(r['participant'] in seen[models[r['fold']]['checkpoint_sha256']]
              for r in data['windows'] if r['fold'] in models)
    add('fail' if wrong else 'info', 'windows',
        f'{wrong} of {len(data["windows"])} attempts were not scored by their rank-modulo fold model')
    add('fail' if own else 'info', 'windows',
        f'{own} attempts were scored by a model fitted or selected on that participant')
    return out


def check_baseline_controls(data, lock, frozen):
    """Per-seed v0.4 control outputs, when given, must reproduce the tracked accepts."""
    base, out = lock['base'], []
    if all(r['v04'] is None for r in data['controls']):
        return [audit.finding('baseline_controls', 'warn', 'controls',
                              'no v0.4 control output was given. Tracked counts are used')]
    for kind in base['kinds']:
        rows = [r for r in data['controls'] if r['kind'] == kind]
        hits = sum(r['v04'] is not None for r in rows)
        wrong = hits if kind in base['negatives'] else sum(r['v04'] != int(kind) for r in rows)
        want = frozen['controls'][kind]
        if (len(rows), hits, wrong) != (want['total'], want['accepted'], want['failures']):
            out.append(audit.finding('baseline_controls', 'fail', f'controls/{kind}',
                                     f'{hits} accepted and {wrong} failures of {len(rows)} replayed, '
                                     f'{want["accepted"]} and {want["failures"]} of {want["total"]} tracked'))
    return out


def check_encodes(groups, lock):
    """Per encode, against single-window v0.4: no fewer within 5 BPM, no more over 10 BPM."""
    out, t = [], lock['gates']
    for codec in lock['base']['codecs']:
        before, after = (groups['combined'][codec][m] for m in ('single', 'candidate'))
        a, b = before['within5'], after['within5']
        out.append(audit.finding('encode_yield', 'fail' if b < a-t['encode_within5_decrease'] else 'info',
                                 codec, f'within 5 BPM {a} -> {b} of all {before["total"]} attempts'))
        a, b = before['over10'], after['over10']
        out.append(audit.finding('encode_over10', 'fail' if b > a+t['encode_over10_increase'] else 'info',
                                 codec, f'errors over 10 BPM {a} -> {b} of all {before["total"]} attempts'))
    return out


def describe(data, column, lock):
    """Counts per encode for an optional ungated column."""
    return {codec: audit.counts(None if r.get(column) is None else r[column]-r['label']
                                for r in data['windows'] if r['codec'] == codec)
            for codec in lock['base']['codecs']}


# ---------------------------------------------------------------- audit

def audit_pairs(data, lock, frozen=None):
    """Returns (private report, public counts). Raises Refusal before anything is scored."""
    data = admit(data, lock)
    base = lock['base']
    frozen = development.published() if frozen is None else frozen
    result, shared = development.audit_development(adapt(data, 'v04'), adapt(data, 'hybrid'), base,
                                                   frozen=frozen)
    found, coverage = check_coverage(data, lock)
    found += check_folds(data, lock)
    found += check_baseline_controls(data, lock, frozen)
    not_run = ()
    if result['groups']:
        found += check_encodes(result['groups'], lock)
    else:
        not_run = NEEDS_PAIRING
    worst = lambda rows: ('fail' if any(f['level'] == 'fail' for f in rows) else
                          'warn' if any(f['level'] == 'warn' for f in rows) else 'pass')
    checks = {}
    for check in CHECKS:
        mine = [f for f in found if f['check'] == check]
        checks[check] = dict(status='not_run' if check in not_run else worst(mine),
                             findings=[{k: f[k] for k in ('level', 'where', 'detail')} for f in mine])
    status = [c['status'] for c in checks.values()]
    verdict = result['verdict']
    if 'fail' in status:
        verdict = 'fail'
    elif 'not_run' in status and verdict == 'pass':
        verdict = 'incomplete'
    # A pass lets the frozen hybrid be proposed for replay. That is a separate decision.
    decision = 'may_propose_replay' if verdict == 'pass' else 'stop'
    freeze = data['freeze']
    summary = dict(model=freeze['model'], commit=freeze['commit'], lock=freeze['lock'],
                   folds={n: dict(checkpoint_sha256=m['checkpoint_sha256'],
                                  fit_participants=len(m['fit_participants']))
                          for n, m in freeze['folds'].items()})
    extra = dict(schema=SCHEMA, scope='hybrid-development', lock=lock['id'], base_lock=base['id'],
                 verdict=verdict, decision=decision, holdout_eligible=False, replay_opened=False,
                 coverage=coverage)
    if any('temporal' in r for r in data['windows']):
        extra['temporal_alone'] = describe(data, 'temporal', lock)
    count = lambda v: dict(status=v['status'], fail=sum(f['level'] == 'fail' for f in v['findings']),
                           warn=sum(f['level'] == 'warn' for f in v['findings']))
    public = dict(extra, freeze=summary,
                  checks=dict(shared['checks'], **{k: count(v) for k, v in checks.items()}),
                  by_baseline=shared['by_baseline'], groups=shared['groups'],
                  controls=shared['controls'], baseline_controls=shared['baseline_controls'])
    private = dict(result, **extra, freeze=freeze, checks=dict(result['checks'], **checks))
    return private, public


def tag(freeze):
    digests = sorted(m['checkpoint_sha256'] for m in freeze['folds'].values())
    return hashlib.sha256(''.join(digests).encode()).hexdigest()[:12]


def receipts(out, lock, name, source, verdict):
    """Append this scoring to the private log. Returns how many other candidates preceded it."""
    path = out/'receipts.json'
    log = json.loads(path.read_text()) if path.exists() else []
    earlier = {r['candidate'] for r in log if r['lock'] == lock['id']}-{name}
    log.append(dict(lock=lock['id'], candidate=name, pairs_sha256=source, verdict=verdict))
    path.write_text(json.dumps(log, indent=2)+'\n')
    return len(earlier)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('lock', help='verify the lock and print its id')
    p = sub.add_parser('pairs', help='audit a private paired file')
    p.add_argument('pairs', type=Path)
    p.add_argument('--out', type=Path, required=True, help='private directory under .private/')
    args = parser.parse_args(argv)
    try:
        lock = load_lock()
        if args.mode == 'lock':
            result = dict(lock=lock['id'], base_lock=lock['base']['id'], pairs_schema=PAIRS,
                          gates=dict(lock['base']['gates'], **lock['gates']),
                          folds=lock['models'], control_kinds=lock['base']['kinds'],
                          control_seeds=lock['control_seeds'], verdict='pass')
        else:
            os.umask(0o077)
            out = args.out.resolve()
            if '.private' not in out.parts:
                raise audit.Refusal('--out must lie under a .private/ directory, which Git ignores')
            private, result = audit_pairs(json.loads(args.pairs.read_text()), lock)
            out.mkdir(parents=True, exist_ok=True)
            name = tag(private['freeze'])
            others = receipts(out, lock, name, audit.digest(args.pairs), result['verdict'])
            if others:
                note = dict(level='warn', where='receipts', detail=(
                    f'{others} other candidates were already scored on this development set under '
                    'this lock. A later candidate is selected on these participants'))
                private['checks']['lock']['findings'].append(note)
                private['checks']['lock']['status'] = result['checks']['lock']['status'] = 'warn'
                result['checks']['lock']['warn'] += 1
                result['earlier_candidates'] = private['earlier_candidates'] = others
            (out/f'report-{name}.json').write_text(json.dumps(private, indent=2, allow_nan=False)+'\n')
            (out/f'public-{name}.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    except audit.Refusal as error:
        print(json.dumps(dict(schema=SCHEMA, verdict='refused', decision='stop', holdout_eligible=False,
                              reason=str(error)), indent=2))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(result['verdict'] != 'pass')


if __name__ == '__main__':
    sys.exit(main())
