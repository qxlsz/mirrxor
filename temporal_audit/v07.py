"""Independent grouped FIT development audit of v0.7 against frozen single-window v0.4.

Standard library only. Reads one private paired file of derived outputs: per
scheduled attempt the contact label, the single-window v0.4 estimate and the
v0.7 estimate on the same window, plus the fold that produced them. Runs no
model and reads no recordings, features or weights. Checkpoint files, when
given, are only hashed. The paired rows are adapted to the format of
development.py, so every locked temporal gate applies unchanged. v0.7 accepts
on its own, so coverage is gated by the locked retention and not held fixed.
On top, this audit locks seven v0.7 checks:

  matched_rows           both models were scored on the same scheduled attempts
  fold_provenance        no model scored a participant it was fitted or selected on
  checkpoint_provenance  comparator and candidate checkpoints are the declared, distinct files
  baseline_controls      the v0.4 control outputs reproduce the tracked accepts
  encode_yield           within-5 readings do not fall on any encode
  encode_over10          errors over 10 BPM do not rise on any encode
  paired_large           on readings both models accept, errors over 10 BPM do not rise

Modes
  lock    verify v07.sha256 and print the lock id a paired file must cite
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
SCHEMA = 'v07-audit/1'
PAIRS = 'v07-pairs/1'
LOCKED = ('v07-lock.json', 'v07.py', 'development.py', 'lock.sha256')
CHECKS = ('matched_rows', 'fold_provenance', 'checkpoint_provenance', 'baseline_controls',
          'encode_yield', 'encode_over10', 'paired_large')
NEEDS_PAIRING = ('encode_yield', 'encode_over10', 'paired_large')
FREEZE = {'model', 'commit', 'lock', 'start_sha256', 'folds'}
MODEL = {'checkpoint_sha256', 'v04_sha256', 'fit_participants'}
WINDOW_ROW = {'participant', 'window', 'codec', 'label', 'fold', 'usable', 'v04', 'v07'}
CONTROL_ROW = {'kind', 'seed', 'fold', 'v04', 'v07'}
FULL = 'full'
HEX64 = r'[0-9a-f]{64}'


def load_lock(root=HERE):
    """Verify v07.sha256, which also pins the temporal lock, and return both locks."""
    base = audit.load_lock(root)
    manifest = (root/'v07.sha256').read_bytes()
    names = []
    for line in manifest.decode().splitlines():
        want, name = line.split()
        names.append(name)
        if not (root/name).is_file() or audit.digest(root/name) != want:
            raise audit.Refusal(f'{name} differs from v07.sha256')
    if not set(LOCKED) <= set(names):
        raise audit.Refusal('v07.sha256 does not cover the evaluator')
    lock = json.loads((root/'v07-lock.json').read_text())
    if (lock['pairs_schema'] != PAIRS or lock['folds'] != development.FOLDS
            or lock['baseline'] != 'single' or set(lock['structural']) != set(base['codecs'])
            or lock['control_seeds'] != [development.SEEDS.start, development.SEEDS[-1]]):
        raise audit.Refusal('v07-lock.json does not describe this evaluator')
    lock.update(id=hashlib.sha256(manifest).hexdigest(), base=base,
                models=[f'fold{k}' for k in range(lock['folds'])]+[FULL])
    return lock


def fold(rank):
    return development.fold(rank)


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
    if freeze['start_sha256'] is not None and not re.fullmatch(HEX64, str(freeze['start_sha256'])):
        raise audit.Refusal('freeze.start_sha256 needs a 64-hex digest, or null when nothing was pretrained')
    if freeze['lock'] != lock['id']:
        raise audit.Refusal('paired file cites another lock. Use the id printed by `lock`')
    if set(freeze['folds']) != set(lock['models']):
        raise audit.Refusal(f'freeze.folds needs exactly {lock["models"]}')
    for name, model in freeze['folds'].items():
        fit = model.get('fit_participants') if isinstance(model, dict) else None
        if (set(model if isinstance(model, dict) else ()) != MODEL
                or not re.fullmatch(HEX64, str(model['checkpoint_sha256']))
                or not re.fullmatch(HEX64, str(model['v04_sha256']))
                or not isinstance(fit, list) or any(type(p) is not int for p in fit)):
            raise audit.Refusal(f'freeze.folds.{name} needs two 64-hex digests and integer ranks')
        if set(fit) & base['reserved']['participants']:
            raise audit.Refusal('freeze lists reserved holdout participants in fitting')
    for row in data['windows']:
        if not isinstance(row, dict) or set(row) != WINDOW_ROW:
            raise audit.Refusal(f'window rows need exactly {sorted(WINDOW_ROW)}')
        if not (type(row['participant']) is int and type(row['window']) is int
                and isinstance(row['codec'], str) and isinstance(row['fold'], str)
                and type(row['usable']) is bool and audit._number(row['label'])
                and _bpm(row['v04']) and _bpm(row['v07'])):
            raise audit.Refusal('window row has a value of the wrong type')
        if row['participant'] in base['reserved']['participants']:
            raise audit.Refusal('names a reserved holdout participant. Ranks 57-64 stay closed')
        if row['participant'] not in base['fit']:
            raise audit.Refusal('development reads FIT participants only')
    for row in data['controls']:
        if not isinstance(row, dict) or set(row) != CONTROL_ROW:
            raise audit.Refusal(f'control rows need exactly {sorted(CONTROL_ROW)}')
        if not (isinstance(row['kind'], str) and type(row['seed']) is int
                and _bpm(row['v04']) and _bpm(row['v07'])):
            raise audit.Refusal('control row has a value of the wrong type')
        if row['seed'] in base['reserved']['seeds']:
            raise audit.Refusal('uses a reserved control seed. Seeds 12000-12099 stay closed')
        if row['kind'] not in base['kinds'] or row['fold'] != FULL:
            raise audit.Refusal('control kind outside the lock, or control not scored by the full refit')
    return data


def adapt(data, column):
    """One model's column of the paired rows in the development.py row format."""
    folds = {fold(k) for k in range(development.FOLDS)}
    return dict(
        windows=[dict(group=r['fold'] if r['fold'] in folds else fold(r['participant']),
                      participant=r['participant'], window=r['window'], codec=r['codec'],
                      label=r['label'], bpm=r[column]) for r in data['windows']],
        controls=[dict(group='development', kind=r['kind'], seed=r['seed'], bpm=r[column])
                  for r in data['controls']])


def hash_files(paths):
    """SHA-256 of local checkpoint files by model name. The bytes are hashed and never parsed."""
    out = {}
    for name, path in paths.items():
        if not Path(path).is_file():
            raise audit.Refusal(f'checkpoint file for {name} is missing')
        out[name] = audit.digest(path)
    return out


# ---------------------------------------------------------------- v0.7 checks

def check_rows(data, lock):
    """Matched attempts: structural failures are shared, counted and carry no output."""
    out, table, t = [], {}, lock['gates']
    add = lambda level, where, detail: out.append(audit.finding('matched_rows', level, where, detail))
    for codec in lock['base']['codecs']:
        rows = [r for r in data['windows'] if r['codec'] == codec]
        unusable = [r for r in rows if not r['usable']]
        scored = sum(r['v04'] is not None or r['v07'] is not None for r in unusable)
        accepts = sum(r['v04'] is None and r['v07'] is not None for r in rows)
        abstains = sum(r['v04'] is not None and r['v07'] is None for r in rows)
        changed = sum(None not in (r['v04'], r['v07']) and r['v04'] != r['v07'] for r in rows)
        table[codec] = dict(structural=len(unusable), new_accepts=accepts, new_abstentions=abstains,
                            changed_readings=changed)
        want = lock['structural'][codec]
        add('fail' if len(unusable) != want else 'info', codec,
            f'{len(unusable)} structural failures of {len(rows)} attempts, {want} expected')
        add('fail' if scored > t['structural_outputs'] else 'info', codec,
            f'{scored} structural failures carry a reading')
        add('info', codec, f'{accepts} accepts on v0.4 abstentions, {abstains} v0.4 readings withheld, '
                           f'{changed} accepted readings changed')
    return out, table


def check_folds(data, lock):
    """Every window is scored by its rank-modulo fold model, which never saw that rank."""
    base, models = lock['base'], data['freeze']['folds']
    out = []
    add = lambda level, where, detail: out.append(audit.finding('fold_provenance', level, where, detail))
    # Models sharing either checkpoint are one model. It saw every rank any of them lists.
    seen = {}
    for model in models.values():
        for key in ('checkpoint_sha256', 'v04_sha256'):
            seen.setdefault(model[key], set()).update(model['fit_participants'])
    saw = lambda name: seen[models[name]['checkpoint_sha256']] | seen[models[name]['v04_sha256']]
    for name in lock['models']:
        fit = models[name]['fit_participants']
        outside = set(fit)-set(base['fit'])
        if outside or len(set(fit)) != len(fit):
            add('fail', f'freeze/{name}', f'{len(outside)} fitting participants outside the locked FIT '
                                           'group or listed twice')
        held = set() if name == FULL else {p for p in base['fit'] if fold(p) == name}
        leaked = held & saw(name)
        missing = set(base['fit'])-held-set(fit)
        if len(leaked) > lock['gates']['fold_leaks']:
            add('fail', f'freeze/{name}', f'{len(leaked)} held-out participants were used to fit or '
                                           'select a model that scores them')
        if missing:
            add('fail' if name == FULL else 'warn', f'freeze/{name}',
                f'{len(missing)} training participants are not listed as fitted')
    wrong = sum(r['fold'] != fold(r['participant']) for r in data['windows'])
    own = sum(r['participant'] in saw(r['fold']) for r in data['windows'] if r['fold'] in models)
    add('fail' if wrong else 'info', 'windows',
        f'{wrong} of {len(data["windows"])} attempts were not scored by their rank-modulo fold model')
    add('fail' if own else 'info', 'windows',
        f'{own} attempts were scored by a model fitted or selected on that participant')
    return out


def check_checkpoints(data, lock, files=None, start=None):
    """Declared digests are distinct per model, match the frozen v0.4 and the files given."""
    freeze, out = data['freeze'], []
    models = freeze['folds']
    add = lambda level, where, detail: out.append(
        audit.finding('checkpoint_provenance', level, where, detail))
    full = models[FULL]['v04_sha256']
    add('fail' if full != lock['v04_full_sha256'] else 'info', 'freeze/full',
        'full v0.4 refit ' + ('differs from' if full != lock['v04_full_sha256'] else 'equals')
        + ' the frozen v0.4 checkpoint digest')
    for key, label in (('checkpoint_sha256', 'v0.7'), ('v04_sha256', 'v0.4')):
        repeats = len(models)-len({m[key] for m in models.values()})
        add('fail' if repeats > lock['gates']['repeated_checkpoints'] else 'info', 'freeze',
            f'{repeats} {label} checkpoints repeat that of another fold model')
    mixed = ({m['checkpoint_sha256'] for m in models.values()}
             & ({m['v04_sha256'] for m in models.values()} | {freeze['start_sha256']}))
    if mixed:
        add('fail', 'freeze', f'{len(mixed)} v0.7 checkpoints equal a v0.4 or start checkpoint digest')
    files = files or {}
    unknown = set(files)-set(lock['models'])
    if unknown:
        raise audit.Refusal(f'checkpoint files must be named from {lock["models"]}')
    wrong = sum(models[name]['checkpoint_sha256'] != digest for name, digest in files.items())
    add('fail' if wrong else 'info', 'files',
        f'{len(files)-wrong} of {len(lock["models"])} v0.7 checkpoint files match the declared digests, '
        f'{wrong} differ')
    if len(files) < len(lock['models']):
        add('warn', 'files', f'{len(lock["models"])-len(files)} v0.7 checkpoints are declared only. '
                             'No file was hashed')
    declared = freeze['start_sha256']
    if start is None:
        add('warn' if declared else 'info', 'start',
            'start checkpoint is declared only' if declared else 'no start checkpoint is declared')
    else:
        add('fail' if start != declared else 'info', 'start',
            'start checkpoint ' + ('equals' if start == declared else 'differs from')
            + ' the digest reported by its originating run')
    return out, dict(files_verified=len(files)-wrong, files_expected=len(lock['models']),
                     start_declared=declared is not None,
                     start_verified=start is not None and start == declared)


def check_baseline_controls(data, lock, frozen):
    """Per-seed v0.4 control outputs must reproduce the tracked accepts."""
    base, out = lock['base'], []
    for kind in base['kinds']:
        rows = [r for r in data['controls'] if r['kind'] == kind]
        hits = sum(r['v04'] is not None for r in rows)
        wrong = hits if kind in base['negatives'] else sum(r['v04'] != int(kind) for r in rows)
        want = frozen['controls'][kind]
        same = (len(rows), hits, wrong) == (want['total'], want['accepted'], want['failures'])
        out.append(audit.finding('baseline_controls', 'info' if same else 'fail', f'controls/{kind}',
                                 f'{hits} accepted and {wrong} failures of {len(rows)} replayed, '
                                 f'{want["accepted"]} and {want["failures"]} of {want["total"]} tracked'))
    return out


def check_encodes(groups, lock):
    """Per encode, against single-window v0.4. Compression is gated like the originals."""
    out, t = [], lock['gates']
    for codec in lock['base']['codecs']:
        cell = groups['combined'][codec]
        before, after, vs = cell['single'], cell['candidate'], cell['vs']['single']
        a, b = before['within5'], after['within5']
        out.append(audit.finding('encode_yield', 'fail' if b < a-t['encode_within5_decrease'] else 'info',
                                 codec, f'within 5 BPM {a} -> {b} of all {before["total"]} attempts'))
        a, b = before['over10'], after['over10']
        out.append(audit.finding('encode_over10', 'fail' if b > a+t['encode_over10_increase'] else 'info',
                                 codec, f'errors over 10 BPM {a} -> {b} of all {before["total"]} attempts'))
        a, b = vs['matched_before_over10'], vs['matched_after_over10']
        out.append(audit.finding('paired_large', 'fail' if b > a+t['matched_over10_increase'] else 'info',
                                 codec, f'errors over 10 BPM {a} -> {b} on {vs["matched"]} readings '
                                        'both models accept'))
        if vs['new_from_abstention']:
            out.append(audit.finding('paired_large', 'warn', codec,
                                     f'{vs["new_from_abstention"]} errors over 10 BPM on v0.4 abstentions'))
    return out


# ---------------------------------------------------------------- audit

def audit_pairs(data, lock, frozen=None, files=None, start=None):
    """Returns (private report, public counts). Raises Refusal before anything is scored."""
    data = admit(data, lock)
    base = lock['base']
    frozen = development.published() if frozen is None else frozen
    result, shared = development.audit_development(adapt(data, 'v04'), adapt(data, 'v07'), base,
                                                   frozen=frozen)
    found, coverage = check_rows(data, lock)
    found += check_folds(data, lock)
    provenance, checkpoints = check_checkpoints(data, lock, files, start)
    found += provenance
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
    # A pass lets the frozen v0.7 be proposed for replay. That is a separate decision.
    decision = 'may_propose_replay' if verdict == 'pass' else 'stop'
    freeze = data['freeze']
    summary = dict(model=freeze['model'], commit=freeze['commit'], lock=freeze['lock'],
                   start_sha256=freeze['start_sha256'],
                   folds={n: dict(checkpoint_sha256=m['checkpoint_sha256'], v04_sha256=m['v04_sha256'],
                                  fit_participants=len(m['fit_participants']))
                          for n, m in freeze['folds'].items()})
    extra = dict(schema=SCHEMA, scope='v07-development', lock=lock['id'], base_lock=base['id'],
                 verdict=verdict, decision=decision, holdout_eligible=False, replay_opened=False,
                 coverage=coverage, checkpoints=checkpoints)
    count = lambda v: dict(status=v['status'], fail=sum(f['level'] == 'fail' for f in v['findings']),
                           warn=sum(f['level'] == 'warn' for f in v['findings']))
    public = dict(extra, freeze=summary,
                  checks=dict(shared['checks'], **{k: count(v) for k, v in checks.items()}),
                  by_baseline=shared['by_baseline'], groups=shared['groups'],
                  controls=shared['controls'], baseline_controls=shared['baseline_controls'])
    private = dict(result, **extra, freeze=freeze, checks=dict(result['checks'], **checks))
    return private, public


def outputs_digest(data):
    """Digest of the scored outputs alone. Two runs with identical outputs are one candidate."""
    rows = sorted([r['participant'], r['window'], r['codec'], r['v07']] for r in data['windows'])
    rows += sorted([r['kind'], r['seed'], r['v07']] for r in data['controls'])
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def receipts(out, lock, data, source, verdict):
    """Append this scoring to the private log. Returns how many other candidates preceded it."""
    path = out/'receipts.json'
    log = json.loads(path.read_text()) if path.exists() else []
    name = outputs_digest(data)
    earlier = {r['outputs_sha256'] for r in log if r['lock'] == lock['id']}-{name}
    log.append(dict(lock=lock['id'], commit=data['freeze']['commit'], outputs_sha256=name,
                    pairs_sha256=source, verdict=verdict))
    path.write_text(json.dumps(log, indent=2)+'\n')
    return len(earlier)


def tag(freeze):
    digests = sorted(m['checkpoint_sha256'] for m in freeze['folds'].values())
    return hashlib.sha256(''.join(digests).encode()).hexdigest()[:12]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('lock', help='verify the lock and print its id')
    p = sub.add_parser('pairs', help='audit a private paired file')
    p.add_argument('pairs', type=Path)
    p.add_argument('--checkpoint', action='append', default=[], metavar='NAME=PATH',
                   help='local v0.7 checkpoint of fold0-fold3 or full, hashed and compared only')
    p.add_argument('--start-sha256', help='digest of the start checkpoint reported by its originating run')
    p.add_argument('--out', type=Path, required=True, help='private directory under .private/')
    args = parser.parse_args(argv)
    try:
        lock = load_lock()
        if args.mode == 'lock':
            result = dict(lock=lock['id'], base_lock=lock['base']['id'], pairs_schema=PAIRS,
                          gates=dict(lock['base']['gates'], **lock['gates']),
                          folds=lock['models'], control_kinds=lock['base']['kinds'],
                          control_seeds=lock['control_seeds'], structural=lock['structural'],
                          v04_full_sha256=lock['v04_full_sha256'], verdict='pass')
        else:
            os.umask(0o077)
            out = args.out.resolve()
            if '.private' not in out.parts:
                raise audit.Refusal('--out must lie under a .private/ directory, which Git ignores')
            if args.start_sha256 is not None and not re.fullmatch(HEX64, args.start_sha256):
                raise audit.Refusal('--start-sha256 needs a 64-hex digest')
            if any('=' not in item for item in args.checkpoint):
                raise audit.Refusal('--checkpoint needs NAME=PATH')
            files = hash_files(dict(item.split('=', 1) for item in args.checkpoint))
            data = json.loads(args.pairs.read_text())
            private, result = audit_pairs(data, lock, files=files, start=args.start_sha256)
            out.mkdir(parents=True, exist_ok=True)
            others = receipts(out, lock, data, audit.digest(args.pairs), result['verdict'])
            if others:
                note = dict(level='warn', where='receipts', detail=(
                    f'{others} other candidates with different outputs were already scored on this '
                    'development set under this lock. A later candidate is selected on these participants'))
                private['checks']['lock']['findings'].append(note)
                private['checks']['lock']['status'] = result['checks']['lock']['status'] = 'warn'
                result['checks']['lock']['warn'] += 1
                result['earlier_candidates'] = private['earlier_candidates'] = others
            name = tag(private['freeze'])
            (out/f'report-{name}.json').write_text(json.dumps(private, indent=2, allow_nan=False)+'\n')
            (out/f'public-{name}.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    except audit.Refusal as error:
        print(json.dumps(dict(schema=SCHEMA, verdict='refused', decision='stop', holdout_eligible=False,
                              reason=str(error)), indent=2))
        return 2
    except (OSError, ValueError) as error:
        print(json.dumps(dict(schema=SCHEMA, verdict='refused', decision='stop', holdout_eligible=False,
                              reason=f'input could not be read: {type(error).__name__}'), indent=2))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(result['verdict'] != 'pass')


if __name__ == '__main__':
    sys.exit(main())
