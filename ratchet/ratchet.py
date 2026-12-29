"""Local ratchet over the locked v0.7 grouped FIT development audit.

Standard library only. Scores versioned trials against the standing baseline,
single-window v0.4, and appends every outcome, losses included, to a
hash-linked ledger. It reads public audit counts only (schema v07-audit/1).
It runs no model itself and reads no recordings, labels or estimates. The
`run` mode starts a local train/eval adapter, has the locked audit score its
private paired file and keeps the public counts.

A trial is `eligible` only when every gate passes on evidence that is present
and well formed. Anything missing counts against the trial. Moving the
baseline takes a separate review entry by someone other than the trial author.

Modes
  lock     verify ratchet.sha256 and print the ratchet lock id
  score    score a trial manifest and print the outcome, writing nothing
  record   score a trial manifest and append the outcome to the ledger
  run      train, eval and audit a trial through a local adapter, then record it
  adopt    audit and record a directory an exporter already filled. Never eligible
  review   append an independent review, and the advance when it approves an eligible trial
  verify   check the hash chain and recompute every outcome from tracked evidence
  status   print the standing baseline and the outcome counts

Development only. No mode opens replay or the holdout, publishes or spends.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO/'temporal_audit'))

import development  # noqa: E402
import temporal_audit as audit  # noqa: E402
import v07  # noqa: E402

Refusal = audit.Refusal
LOCK_SCHEMA = 'ratchet-lock/1'
TRIAL = 'ratchet-trial/1'
ENTRY = 'ratchet-entry/1'
REVIEW = 'ratchet-review/1'
LOCKED = ('ratchet-lock.json', 'ratchet.py', '../temporal_audit/v07.sha256')
LEDGER = 'ratchet/ledger.jsonl'
ZERO = '0'*64
HEX40, HEX64 = r'[0-9a-f]{40}', r'[0-9a-f]{64}'
COUNTS = ('total', 'accepted', 'abstained', 'within5', 'over10')
PAIRED = ('matched', 'matched_before_over10', 'matched_after_over10', 'new_from_accurate',
          'new_from_abstention', 'gained_good', 'lost_good')
TRIAL_KEYS = {'schema', 'id', 'version', 'kind', 'parent', 'author', 'commit', 'start_sha256', 'evidence'}
# Audit checks that must be an outright pass. A warning there is unverified evidence.
STRICT = ('baseline_replay', 'disjoint_splits', 'paired_encodes', 'aggregate_integrity', 'matched_rows',
          'fold_provenance', 'checkpoint_provenance', 'baseline_controls')
# Audit checks that may warn and may not fail. `improvement` is reported and not gated.
SOFT = ('lock', 'noise', 'coverage', 'all_window_yield', 'over10', 'paired_regressions', 'encode_yield',
        'encode_over10', 'paired_large')
BASELINE_GATES = ('evidence', 'provenance', 'boundaries', 'identical_attempts', 'baseline_reproduced',
                  'noise', 'stable_positives')
GATES = ('evidence', 'provenance', 'boundaries', 'identical_attempts', 'grouped_splits',
         'baseline_reproduced', 'audit_checks', 'overall_yield_gain', 'encode_yield', 'encode_coverage',
         'over10', 'matched_regressions', 'noise', 'stable_positives', 'consistent_runs')
SECRET = re.compile(r'TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_?KEY|^(HF|HUGGING|VAST|AWS|GH|GITHUB|'
                    r'OPENAI|ANTHROPIC|MODAL|WANDB)_', re.I)


class Missing(Exception):
    """Evidence a gate needs is absent or malformed."""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def get(obj, *path):
    for key in path:
        if not isinstance(obj, dict) or key not in obj:
            raise Missing('/'.join(map(str, path)))
        obj = obj[key]
    return obj


def num(obj, *path):
    value = get(obj, *path)
    if type(value) is not int or value < 0:
        raise Missing('/'.join(map(str, path)))
    return value


# ---------------------------------------------------------------- lock

def load_lock(root=HERE):
    """Verify ratchet.sha256, which also pins the v0.7 audit lock, and return the gates."""
    manifest = (root/'ratchet.sha256').read_bytes()
    names = []
    for line in manifest.decode().splitlines():
        want, name = line.split()
        names.append(name)
        if not (root/name).is_file() or audit.digest(root/name) != want:
            raise Refusal(f'{name} differs from ratchet.sha256')
    if not set(LOCKED) <= set(names):
        raise Refusal('ratchet.sha256 does not cover the ratchet')
    lock = json.loads((root/'ratchet-lock.json').read_text())
    al = v07.load_lock()
    if (lock.get('schema') != LOCK_SCHEMA or lock['audit']['lock'] != al['id']
            or lock['audit']['base_lock'] != al['base']['id'] or lock['audit']['schema'] != v07.SCHEMA
            or lock['codecs'] != list(al['base']['codecs'])
            or lock['baseline']['checkpoint_sha256'] != al['v04_full_sha256']
            or lock['baseline']['freeze'] != al['base']['baselines']['single']['freeze']
            or lock['attempts_per_encode'] != len(al['base']['fit'])*al['base']['windows']
            or lock['opens'] != dict(replay=False, holdout=False, publication=False)):
        raise Refusal('ratchet-lock.json does not describe this ratchet and audit')
    lock.update(id=sha(manifest), al=al)
    return lock


# ---------------------------------------------------------------- scorecard

def scorecard(report, lock):
    """Pooled counts per encode and control family. No participant, fold, label or estimate."""
    al = lock['al']
    encodes = {}
    for codec in lock['codecs']:
        cell = get(report, 'groups', 'combined', codec)
        encodes[codec] = dict(baseline={k: num(cell, 'single', k) for k in COUNTS},
                              candidate={k: num(cell, 'candidate', k) for k in COUNTS},
                              paired={k: num(cell, 'vs', 'single', k) for k in PAIRED})
    pooled = {side: {k: sum(encodes[c][side][k] for c in lock['codecs']) for k in COUNTS}
              for side in ('baseline', 'candidate')}
    blocks = get(report, 'controls')
    block = str(al['control_seeds'][0])
    if not isinstance(blocks, dict) or set(blocks) != {block}:
        raise Missing('controls: exactly one development block')
    kinds = {}
    for kind in al['base']['kinds']:
        kinds[kind] = dict(
            baseline={k: num(report, 'baseline_controls', kind, k) for k in ('total', 'accepted', 'failures')},
            candidate={k: num(blocks[block], kind, 'candidate', k) for k in ('total', 'accepted', 'failures')})
    family = lambda names: {f'{side}_{k}': sum(kinds[n][side][k] for n in names)
                            for side in ('baseline', 'candidate') for k in ('total', 'accepted', 'failures')}
    return dict(encodes=encodes, pooled=pooled, controls=dict(
        negative=family(al['base']['negatives']), positive=family(al['base']['positives']), kinds=kinds))


def as_baseline(card):
    """The scorecard of the baseline scored as its own trial."""
    side = lambda cell: dict(baseline=cell['baseline'], candidate=dict(cell['baseline']))
    family = lambda cell: {k: cell[k.replace('candidate', 'baseline')] for k in cell}
    return dict(encodes={c: side(cell) for c, cell in card['encodes'].items()}, pooled=side(card['pooled']),
                controls=dict(negative=family(card['controls']['negative']),
                              positive=family(card['controls']['positive']),
                              kinds={k: side(cell) for k, cell in card['controls']['kinds'].items()}))


# ---------------------------------------------------------------- gates

def _status(report, names, allowed):
    return [f'audit check {n} is {get(report, "checks", n, "status")}' for n in names
            if get(report, 'checks', n, 'status') not in allowed]


def g_evidence(ctx):
    out = []
    for item in ctx['items']:
        if item['declared'] is not None and item['declared'] != item['sha256']:
            out.append(f'{item["path"]} differs from the digest in the trial manifest')
    report = ctx['report']
    if get(report, 'schema') != v07.SCHEMA or get(report, 'scope') != 'v07-development':
        out.append('evidence is not a v0.7 development audit report')
    return out, f'{len(ctx["items"])} public audit reports read, counts only'


def g_provenance(ctx):
    report, lock, trial, out = ctx['report'], ctx['lock'], ctx['trial'], []
    if get(report, 'lock') != lock['audit']['lock'] or get(report, 'base_lock') != lock['audit']['base_lock']:
        out.append('report was scored under another audit lock')
    if ctx['baseline']:
        return out, 'scored under the locked audit'
    freeze = get(report, 'freeze')
    if get(freeze, 'lock') != lock['audit']['lock']:
        out.append('freeze cites another audit lock')
    if get(freeze, 'commit') != trial['commit']:
        out.append('freeze commit differs from the trial manifest')
    if get(freeze, 'start_sha256') != ctx['start']:
        out.append('start checkpoint digest differs from the trial manifest')
    folds = get(freeze, 'folds')
    if not isinstance(folds, dict) or set(folds) != set(lock['al']['models']):
        raise Missing('freeze/folds')
    for key in ('checkpoint_sha256', 'v04_sha256'):
        digests = [get(folds, name, key) for name in lock['al']['models']]
        if any(not re.fullmatch(HEX64, str(d)) for d in digests) or len(set(digests)) != len(digests):
            out.append(f'{key} digests are malformed or repeat')
    if get(folds, v07.FULL, 'v04_sha256') != lock['baseline']['checkpoint_sha256']:
        out.append('comparator is not the frozen v0.4 checkpoint')
    out += _status(report, ['checkpoint_provenance'], {'pass'})
    hashed, expected = num(report, 'checkpoints', 'files_verified'), num(report, 'checkpoints', 'files_expected')
    if hashed != expected or expected != len(lock['al']['models']):
        out.append(f'{hashed} of {len(lock["al"]["models"])} checkpoint files were hashed')
    declared, verified = get(report, 'checkpoints', 'start_declared'), get(report, 'checkpoints', 'start_verified')
    if declared is not (ctx['start'] is not None) or (declared and verified is not True):
        out.append('start checkpoint was declared and not verified, or not declared as in the manifest')
    return out, f'{hashed} of {expected} checkpoint files hashed, commit and locks match'


def g_boundaries(ctx):
    report, out = ctx['report'], []
    if get(report, 'holdout_eligible') is not False:
        out.append('report does not keep the holdout closed')
    if get(report, 'replay_opened') is not False:
        out.append('report does not keep replay closed')
    return out, 'replay and holdout closed'


def g_attempts(ctx):
    report, lock, card, out = ctx['report'], ctx['lock'], ctx['card'], []
    al = lock['al']
    folds = al['models'][:-1]
    if set(get(report, 'groups')) != set(folds) | {'combined'}:
        out.append('groups are not the four folds and their pool')
    sides = ('single',) if ctx['baseline'] else ('single', 'candidate')
    for codec in lock['codecs']:
        for side in sides:
            pool = {k: num(report, 'groups', 'combined', codec, side, k) for k in COUNTS}
            if pool['total'] != lock['attempts_per_encode']:
                out.append(f'{codec}/{side}: {pool["total"]} attempts, {lock["attempts_per_encode"]} scheduled')
            if (pool['accepted']+pool['abstained'] != pool['total']
                    or pool['within5']+pool['over10'] > pool['accepted']):
                out.append(f'{codec}/{side}: counts do not add up')
            for k in COUNTS:
                if sum(num(report, 'groups', f, codec, side, k) for f in folds) != pool[k]:
                    out.append(f'{codec}/{side}: fold {k} counts do not sum to the pool')
        for f in folds:
            if len({num(report, 'groups', f, codec, side, 'total') for side in sides}) != 1:
                out.append(f'{codec}: models were scored on different attempt counts in a fold')
        if not ctx['baseline'] and card['encodes'][codec]['paired']['matched'] > min(
                card['encodes'][codec][s]['accepted'] for s in ('baseline', 'candidate')):
            out.append(f'{codec}: more matched readings than accepted readings')
        if num(report, 'coverage', codec, 'structural') != al['structural'][codec]:
            out.append(f'{codec}: structural failures differ from the lock')
    for kind, cell in card['controls']['kinds'].items():
        if {cell['baseline']['total'], cell['candidate']['total']} != {lock['controls_per_kind']}:
            out.append(f'controls/{kind}: not {lock["controls_per_kind"]} seeds for both models')
    out += _status(report, ['paired_encodes', 'matched_rows', 'aggregate_integrity'], {'pass'})
    n = lock['attempts_per_encode']*len(lock['codecs'])
    return out, f'both models on the same {n} scheduled attempts and {len(card["controls"]["kinds"])*lock["controls_per_kind"]} controls'


def g_splits(ctx):
    report, lock, out = ctx['report'], ctx['lock'], []
    al = lock['al']
    out += _status(report, ['disjoint_splits', 'fold_provenance'], {'pass'})
    fit = set(al['base']['fit'])
    for name in al['models']:
        held = set() if name == v07.FULL else {p for p in fit if v07.fold(p) == name}
        listed = num(report, 'freeze', 'folds', name, 'fit_participants')
        if listed > len(fit)-len(held) or (name == v07.FULL and listed != len(fit)):
            out.append(f'{name}: fitting list is larger than its training folds, or the full refit is short')
    return out, 'rank-modulo folds, no model lists a participant it scores'


def g_baseline(ctx):
    report, lock, card, out = ctx['report'], ctx['lock'], ctx['card'], []
    frozen = ctx['frozen']
    for codec in lock['codecs']:
        if card['encodes'][codec]['baseline'] != frozen['groups'][codec]:
            out.append(f'{codec}: baseline counts differ from the tracked v0.4 counts')
    for kind, cell in card['controls']['kinds'].items():
        if cell['baseline'] != frozen['controls'][kind]:
            out.append(f'controls/{kind}: baseline differs from the tracked v0.4 accepts')
    out += _status(report, ['baseline_replay', 'baseline_controls'], {'pass'})
    b = card['pooled']['baseline']
    return out, f'v0.4 reproduced, accepted {b["accepted"]}, within 5 {b["within5"]}, over 10 {b["over10"]} of {b["total"]}'


def g_audit(ctx):
    report = ctx['report']
    out = _status(report, STRICT, {'pass'}) + _status(report, SOFT, {'pass', 'warn'})
    get(report, 'checks', 'improvement', 'status')
    return out, f'audit verdict {get(report, "verdict")}, decision {get(report, "decision")}'


def _each(ctx, key, worse, text):
    card, t, out = ctx['card'], ctx['lock']['gates'], []
    for codec in ctx['lock']['codecs']:
        a, b = card['encodes'][codec]['baseline'][key], card['encodes'][codec]['candidate'][key]
        if worse(a, b, t):
            out.append(f'{codec}: {text} {a} -> {b}')
    return out


def g_gain(ctx):
    a, b = ctx['card']['pooled']['baseline']['within5'], ctx['card']['pooled']['candidate']['within5']
    text = f'within 5 BPM {a} -> {b} of {ctx["card"]["pooled"]["baseline"]["total"]} attempts over all encodes'
    return ([text] if b < a+ctx['lock']['gates']['overall_within5_gain'] else []), text


def g_yield(ctx):
    return _each(ctx, 'within5', lambda a, b, t: b < a-t['encode_within5_loss'], 'within 5 BPM'), \
        'no encode lost within-5 readings'


def g_coverage(ctx):
    return _each(ctx, 'accepted', lambda a, b, t: b < a-t['encode_accepted_loss'], 'accepted readings'), \
        'no encode lost accepted readings'


def g_over10(ctx):
    out = _each(ctx, 'over10', lambda a, b, t: b > a+t['encode_over10_rise'], 'errors over 10 BPM')
    a, b = ctx['card']['pooled']['baseline']['over10'], ctx['card']['pooled']['candidate']['over10']
    if b > a+ctx['lock']['gates']['overall_over10_rise']:
        out.append(f'all encodes: errors over 10 BPM {a} -> {b}')
    return out, f'errors over 10 BPM {a} -> {b} over all encodes, no encode rose'


def g_matched(ctx):
    card, t, out = ctx['card'], ctx['lock']['gates'], []
    for codec in ctx['lock']['codecs']:
        p = card['encodes'][codec]['paired']
        if p['matched_after_over10'] > p['matched_before_over10']+t['matched_over10_rise']:
            out.append(f'{codec}: errors over 10 BPM {p["matched_before_over10"]} -> '
                       f'{p["matched_after_over10"]} on {p["matched"]} readings both models accept')
        if p['new_from_accurate'] > t['accurate_to_over10']:
            out.append(f'{codec}: {p["new_from_accurate"]} v0.4 within-5 readings became errors over 10 BPM')
    return out, 'no rise on matched readings, no accurate reading became a large error'


def g_noise(ctx):
    cell, t = ctx['card']['controls']['negative'], ctx['lock']['gates']
    a, b = cell['baseline_failures'], cell['candidate_failures']
    text = f'negative controls accepted {a} -> {b} of {cell["candidate_total"]}'
    out = [text] if b > a+t['negative_failures_rise'] else []
    for kind in ctx['lock']['al']['base']['negatives']:
        k = ctx['card']['controls']['kinds'][kind]
        if k['candidate']['failures'] > k['baseline']['failures']+t['negative_failures_rise']:
            out.append(f'{kind}: {k["baseline"]["failures"]} -> {k["candidate"]["failures"]}')
    return out, text


def g_positives(ctx):
    cell, t = ctx['card']['controls']['positive'], ctx['lock']['gates']
    text = (f'positive controls exact {cell["candidate_total"]-cell["candidate_failures"]} of '
            f'{cell["candidate_total"]}, accepted {cell["candidate_accepted"]}')
    bad = (cell['candidate_failures'] > t['positive_failures'] or cell['candidate_accepted'] != cell['candidate_total']
           or cell['candidate_total'] != cell['baseline_total'])
    return ([text] if bad else []), text


def g_consistent(ctx):
    n = len(ctx['cards'])
    same = all(c is not None and c == ctx['cards'][0] for c in ctx['cards'])
    return ([] if same else [f'{n} runs of one trial gave different counts']), f'{n} runs gave the same counts'


RUN = dict(evidence=g_evidence, provenance=g_provenance, boundaries=g_boundaries,
           identical_attempts=g_attempts, grouped_splits=g_splits, baseline_reproduced=g_baseline,
           audit_checks=g_audit, overall_yield_gain=g_gain, encode_yield=g_yield, encode_coverage=g_coverage,
           over10=g_over10, matched_regressions=g_matched, noise=g_noise, stable_positives=g_positives,
           consistent_runs=g_consistent)


def gate(name, ctx):
    try:
        if ctx['card'] is None and name not in ('evidence', 'boundaries', 'audit_checks', 'consistent_runs'):
            raise Missing(ctx['card_error'])
        problems, summary = RUN[name](ctx)
    except (Missing, KeyError, TypeError, AttributeError, ValueError) as error:
        return dict(gate=name, status='missing', detail=f'evidence missing or malformed: {error}')
    return dict(gate=name, status='fail' if problems else 'pass', detail='; '.join(problems) or summary)


# ---------------------------------------------------------------- trials

def load_trial(path):
    path = Path(path)
    raw = path.read_bytes()
    trial = json.loads(raw)
    if not isinstance(trial, dict) or trial.get('schema') != TRIAL or set(trial) != TRIAL_KEYS:
        raise Refusal(f'expected a {TRIAL} object with exactly {sorted(TRIAL_KEYS)}')
    if (any(not isinstance(trial[k], str) or not trial[k].strip() for k in ('id', 'version', 'parent', 'author'))
            or not re.fullmatch(r'[A-Za-z0-9._-]+', trial['id']) or trial['kind'] not in ('baseline', 'candidate')
            or not re.fullmatch(HEX40, str(trial['commit']))):
        raise Refusal('trial needs id, version, parent, author, a kind and a 40-hex commit')
    if trial['start_sha256'] is not None and not re.fullmatch(HEX64, str(trial['start_sha256'])):
        raise Refusal('trial.start_sha256 needs a 64-hex digest or null')
    items = trial['evidence']
    if not isinstance(items, list) or not items:
        raise Refusal('trial needs at least one evidence item')
    for item in items:
        if (not isinstance(item, dict) or not set(item) <= {'path', 'run', 'sha256', 'start_sha256'}
                or not isinstance(item.get('path'), str) or Path(item['path']).is_absolute()
                or '..' in Path(item['path']).parts or '.private' in Path(item['path']).parts):
            raise Refusal('evidence items need a tracked repository path and may name a run and a sha256')
        if item.get('start_sha256') is not None and not re.fullmatch(HEX64, str(item['start_sha256'])):
            raise Refusal('evidence start_sha256 needs a 64-hex digest')
    return trial, sha(raw)


def read_evidence(item, root):
    """One public report. Returns (report or None, digest or None)."""
    path = Path(root)/item['path']
    if not path.is_file():
        return None, None
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
        if item.get('run') is not None:
            data = data['runs'][item['run']]
    except (ValueError, KeyError, TypeError):
        data = None
    return (data if isinstance(data, dict) else None), sha(raw)


def outcome(trial, trial_sha, root, lock, run=None):
    """The outcome body of one trial. Deterministic in the manifest, evidence and lock."""
    baseline = trial['kind'] == 'baseline'
    frozen = development.published()
    cards, reports, items, errors = [], [], [], []
    for item in trial['evidence']:
        report, digest = read_evidence(item, root)
        items.append(dict(path=item['path'], run=item.get('run'), sha256=digest, declared=item.get('sha256'),
                          start=item.get('start_sha256', trial['start_sha256'])))
        try:
            if report is None:
                raise Missing(f'{item["path"]} is absent or unreadable')
            card = scorecard(report, lock)
            cards.append(as_baseline(card) if baseline else card)
            errors.append(None)
        except Missing as error:
            cards.append(None)
            errors.append(str(error))
        reports.append(report or {})
    names = BASELINE_GATES if baseline else GATES
    gates = []
    for name in names:
        results = [gate(name, dict(report=r, card=c, card_error=e, cards=cards, items=items, trial=trial,
                                   lock=lock, baseline=baseline, frozen=frozen, start=i['start']))
                   for r, c, e, i in zip(reports, cards, errors, items)]
        worst = next((r for s in ('missing', 'fail') for r in results if r['status'] == s), results[0])
        gates.append(worst)
    if trial['parent'] != lock['baseline']['version'] and not baseline:
        gates.append(dict(gate='parent', status='fail', detail='trial does not build on the standing baseline'))
    if baseline and trial['version'] != lock['baseline']['version']:
        gates.append(dict(gate='parent', status='fail', detail='baseline trial is not the locked baseline'))
    clean = all(g['status'] == 'pass' for g in gates) and (run is None or run_clean(run))
    verdict = 'rejected' if not clean else 'reproduced' if baseline else 'eligible'
    audits = sorted({str(r.get('verdict')) for r in reports})
    body = dict(schema=ENTRY, kind='outcome', ratchet_lock=lock['id'], audit_lock=lock['audit']['lock'],
                trial=dict(id=trial['id'], version=trial['version'], kind=trial['kind'], parent=trial['parent'],
                           author=trial['author'], commit=trial['commit'], sha256=trial_sha),
                evidence=[{k: i[k] for k in ('path', 'run', 'sha256')} for i in items],
                verdict=verdict, gates=gates,
                failed=[g['gate'] for g in gates if g['status'] != 'pass']
                + (['run'] if run is not None and not run_clean(run) else []),
                audit_verdicts=audits, scorecard=cards[0],
                baseline=lock['baseline']['version'], advances=False, opens=lock['opens'])
    if run is not None:
        body['run'] = run
    return body


def run_clean(run):
    """The ratchet itself saw the checkpoints frozen before eval, and the audit scored the file."""
    return (run.get('witnessed') is True and run.get('train_exit') == 0 and run.get('eval_exit') == 0
            and run.get('checkpoints_frozen') is True and run.get('source_verified') is True
            and run.get('audit_exit') in (0, 1))


# ---------------------------------------------------------------- ledger

def seal(body, seq, prev):
    entry = dict(body, seq=seq, prev=prev)
    return dict(entry, hash=sha(canonical(entry)))


def genesis(lock):
    frozen = development.published()
    return dict(schema=ENTRY, kind='genesis', ratchet_lock=lock['id'], audit_lock=lock['audit']['lock'],
                baseline=dict(lock['baseline'], counts=frozen['groups']), opens=lock['opens'])


def read_ledger(path):
    """Entries of a ledger whose chain holds. Raises Refusal on any break."""
    path = Path(path)
    if not path.exists():
        return []
    entries, prev = [], ZERO
    for n, line in enumerate(path.read_text().splitlines()):
        try:
            entry = json.loads(line)
            body = {k: v for k, v in entry.items() if k != 'hash'}
            good = (entry['seq'] == n and entry['prev'] == prev and entry['hash'] == sha(canonical(body))
                    and line == canonical(entry).decode() and entry['schema'] == ENTRY)
        except (ValueError, KeyError, TypeError):
            good = False
        if not good:
            raise Refusal(f'ledger entry {n} breaks the hash chain')
        entries.append(entry)
        prev = entry['hash']
    if entries and entries[0]['kind'] != 'genesis':
        raise Refusal('ledger does not start with a genesis entry')
    return entries


def append(path, entries, body):
    entry = seal(body, len(entries), entries[-1]['hash'] if entries else ZERO)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, canonical(entry)+b'\n')
        os.fsync(fd)
    finally:
        os.close(fd)
    entries.append(entry)
    return entry


def standing(entries, lock):
    """Version the ledger holds as baseline: the genesis baseline or the last advance."""
    moves = [e['to'] for e in entries if e['kind'] == 'advance']
    return moves[-1] if moves else (entries[0]['baseline']['version'] if entries else lock['baseline']['version'])


def open_ledger(path, lock, create=True):
    entries = read_ledger(path)
    if not entries and create:
        append(path, entries, genesis(lock))
    if entries and {k: v for k, v in entries[0].items() if k not in ('seq', 'prev', 'hash', 'ratchet_lock')} != \
            {k: v for k, v in genesis(lock).items() if k != 'ratchet_lock'}:
        raise Refusal('ledger genesis names another baseline or audit lock')
    return entries


def body_of(entry):
    return {k: v for k, v in entry.items() if k not in ('seq', 'prev', 'hash', 'prior_candidates')}


def prior(entries):
    return len({e['trial']['id'] for e in entries if e['kind'] == 'outcome' and e['trial']['kind'] == 'candidate'})


def record(trial, trial_sha, root, lock, ledger, run=None):
    """Append the outcome once. The same trial with the same evidence is a no-op."""
    entries = open_ledger(ledger, lock)
    if standing(entries, lock) != lock['baseline']['version']:
        raise Refusal('the ledger baseline has advanced. Commit a new audit and ratchet lock naming it '
                      'before scoring another trial')
    if Path(root).resolve() == REPO and trial['id'].lower().startswith('synthetic'):
        raise Refusal('synthetic trials are not recorded in the tracked ledger. Use --root')
    body = outcome(trial, trial_sha, root, lock, run)
    for old in entries:
        if old['kind'] == 'outcome' and old['trial']['id'] == trial['id']:
            if body_of(old) == body:
                return old, False
            raise Refusal(f'trial {trial["id"]} is already recorded with another manifest, evidence or lock. '
                          'A new attempt needs a new trial id')
    return append(ledger, entries, dict(body, prior_candidates=prior(entries))), True


def find_trial(root, entry):
    for path in sorted((Path(root)/'ratchet'/'trials').glob('*.json')):
        if sha(path.read_bytes()) == entry['trial']['sha256']:
            return path
    return None


def verify(root, lock, ledger, anchor=None):
    """Chain, baseline, reviews and advances, and every outcome recomputed from tracked evidence."""
    entries = open_ledger(ledger, lock, create=False)
    if not entries:
        raise Refusal('no ledger')
    seen, recomputed, stale, problems = {}, 0, 0, []
    for n, entry in enumerate(entries):
        seen[entry['hash']] = entry
        if entry['kind'] == 'outcome':
            if entry['prior_candidates'] != prior(entries[:n]):
                problems.append(f'entry {n}: prior candidate count is wrong')
            if entry['ratchet_lock'] != lock['id']:
                stale += 1
                continue
            path = find_trial(root, entry)
            if path is None:
                problems.append(f'entry {n}: no tracked trial manifest has the recorded digest')
                continue
            trial, digest = load_trial(path)
            if outcome(trial, digest, root, lock, entry.get('run')) != body_of(entry):
                problems.append(f'entry {n}: outcome does not follow from its manifest and evidence')
            recomputed += 1
        elif entry['kind'] == 'review':
            target = seen.get(entry['entry'])
            if (target is None or target['kind'] != 'outcome'
                    or entry['reviewer'].strip().lower() == target['trial']['author'].strip().lower()):
                problems.append(f'entry {n}: review does not cite an earlier outcome by another author')
        elif entry['kind'] == 'advance':
            target, review = seen.get(entry['entry']), seen.get(entry['review'])
            if (target is None or review is None or target.get('verdict') != 'eligible'
                    or review.get('kind') != 'review' or review.get('decision') != 'approve'
                    or review.get('entry') != entry['entry'] or entry['to'] != target['trial']['version']
                    or entry['from'] != standing(entries[:n], lock)):
                problems.append(f'entry {n}: advance lacks an eligible outcome and its approving review')
    if anchor is not None:
        old = subprocess.run(['git', '-C', str(root), 'show', f'{anchor}:{LEDGER}'], capture_output=True)
        lines = Path(ledger).read_bytes().splitlines()
        if old.returncode or old.stdout.splitlines() != lines[:len(old.stdout.splitlines())]:
            problems.append(f'ledger at {anchor} is missing or is not a prefix of this ledger')
    return dict(entries=len(entries), head=entries[-1]['hash'], baseline=standing(entries, lock),
                recomputed=recomputed, other_lock=stale, problems=problems,
                verdict='fail' if problems else 'pass')


def review(note_path, lock, ledger):
    """Append a review. An approval of an eligible outcome by another party appends the advance."""
    entries = open_ledger(ledger, lock, create=False)
    raw = Path(note_path).read_bytes()
    note = json.loads(raw)
    if (not isinstance(note, dict) or note.get('schema') != REVIEW
            or set(note) != {'schema', 'entry', 'reviewer', 'decision', 'ratchet_lock', 'checked'}
            or not isinstance(note['reviewer'], str) or not note['reviewer'].strip()
            or note['decision'] not in ('approve', 'reject') or not isinstance(note['checked'], list)):
        raise Refusal(f'expected a {REVIEW} note with entry, reviewer, decision, ratchet_lock and checked')
    target = next((e for e in entries if e['hash'] == note['entry'] and e['kind'] == 'outcome'), None)
    if target is None:
        raise Refusal('review cites no outcome in this ledger. Use the full entry hash')
    if note['ratchet_lock'] != lock['id'] or target['ratchet_lock'] != lock['id']:
        raise Refusal('review or outcome was made under another ratchet lock')
    if note['reviewer'].strip().lower() == target['trial']['author'].strip().lower():
        raise Refusal('the reviewer is the trial author. Advancement needs an independent review')
    if any(e['kind'] == 'review' and e['entry'] == target['hash'] for e in entries):
        raise Refusal('this outcome already has a review')
    if set(note['checked']) != {g['gate'] for g in target['gates']}:
        raise Refusal('the review must list every gate of the outcome as checked')
    if note['decision'] == 'approve' and target['verdict'] != 'eligible':
        raise Refusal(f'a {target["verdict"]} outcome cannot be approved for advancement')
    if standing(entries, lock) != target['baseline']:
        raise Refusal('the baseline moved after this outcome was scored')
    out = [append(ledger, entries, dict(schema=ENTRY, kind='review', ratchet_lock=lock['id'],
                                        entry=target['hash'], reviewer=note['reviewer'].strip(),
                                        decision=note['decision'], note_sha256=sha(raw)))]
    if note['decision'] == 'approve':
        out.append(append(ledger, entries, dict(
            schema=ENTRY, kind='advance', ratchet_lock=lock['id'], entry=target['hash'],
            review=out[0]['hash'], to=target['trial']['version'], opens=lock['opens'],
            **{'from': target['baseline']})))
    return out


# ---------------------------------------------------------------- adapter run

def checkpoint_files(work, lock):
    """Exactly one checkpoint file per fold model, by stem. Returns {name: path}."""
    folder = Path(work)/'checkpoints'
    found = {}
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.is_file() and not path.name.startswith('.'):
            if path.stem in found or path.stem not in lock['al']['models']:
                raise Missing('checkpoints: one file per model, named fold0-fold3 and full')
            found[path.stem] = path
    if set(found) != set(lock['al']['models']):
        raise Missing('checkpoints: one file per model, named fold0-fold3 and full')
    return found


def scrubbed(work, lock):
    env = {k: v for k, v in os.environ.items() if not SECRET.search(k)}
    env.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', WANDB_MODE='offline',
               RATCHET_WORK=str(work), RATCHET_AUDIT_LOCK=lock['audit']['lock'], RATCHET_LOCK=lock['id'])
    return env


def receipts_dir(root):
    """One private audit directory per root, so the audit's receipts count every candidate scored."""
    return Path(root)/'.private'/'ratchet'/'audit'


def prepare_run(trial, work, source, root):
    """Refusals before anything runs. Returns the resolved work directory and the report target."""
    if len(trial['evidence']) != 1 or trial['evidence'][0].get('run') is not None:
        raise Refusal('a run trial names one evidence path and no run')
    target = Path(root)/trial['evidence'][0]['path']
    if Path('ratchet/evidence') not in Path(trial['evidence'][0]['path']).parents:
        raise Refusal('a run trial keeps its public report under ratchet/evidence/')
    if target.exists():
        raise Refusal(f'{trial["evidence"][0]["path"]} already exists. A new attempt needs a new trial id')
    work = Path(work).resolve()
    if '.private' not in work.parts:
        raise Refusal('--work must lie under a .private/ directory, which Git ignores')
    git = lambda *a: subprocess.run(['git', '-C', str(source), *a], capture_output=True, text=True)
    head, dirty = git('rev-parse', 'HEAD'), git('status', '--porcelain', '--untracked-files=no')
    if (head.returncode or dirty.returncode or head.stdout.strip() != trial['commit']
            or dirty.stdout.strip()):
        raise Refusal('adapter source is not a clean checkout of the trial commit')
    os.umask(0o077)
    return work, target


def audit_stage(trial, work, out, target, lock, run, before):
    """Have the locked audit score the private paired file and keep its public counts."""
    files = checkpoint_files(work, lock)
    command = [sys.executable, str(REPO/'temporal_audit'/'v07.py'), 'pairs', str(work/'pairs.json'),
               '--out', str(out)]
    for name, path in files.items():
        command += ['--checkpoint', f'{name}={path}']
    if trial['start_sha256'] is not None:
        command += ['--start-sha256', trial['start_sha256']]
    run['audit_exit'] = subprocess.run(command, capture_output=True).returncode
    run['checkpoints_frozen'] = {n: audit.digest(p) for n, p in checkpoint_files(work, lock).items()} == before
    try:
        freeze = json.loads((work/'pairs.json').read_text())['freeze']
        public = Path(out)/f'public-{v07.tag(freeze)}.json'
        if run['audit_exit'] in (0, 1) and run['checkpoints_frozen'] and public.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(public.read_bytes())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return run


def run_adapter(trial, argv, work, source, lock, root):
    """Train, freeze, eval and audit. Returns the run record. Private rows never leave `work`."""
    work, target = prepare_run(trial, work, source, root)
    if not argv:
        raise Refusal('give the adapter command after --')
    work.mkdir(parents=True, exist_ok=True)
    if any(work.iterdir()):
        raise Refusal('--work must be empty. Each trial starts from fresh private storage')
    run = dict(witnessed=True, source_verified=True, train_exit=None, eval_exit=None,
               checkpoints_frozen=None, audit_exit=None)
    env, tail = scrubbed(work, lock), ['--work', str(work), '--lock', lock['audit']['lock']]
    run['train_exit'] = subprocess.run([*argv, 'train', *tail], cwd=source, env=env).returncode
    if run['train_exit'] != 0:
        return run
    try:
        before = {n: audit.digest(p) for n, p in checkpoint_files(work, lock).items()}
    except Missing:
        run['checkpoints_frozen'] = False
        return run
    if (work/'pairs.json').exists():
        run['checkpoints_frozen'] = False   # outputs existed before the checkpoints were hashed
        return run
    run['eval_exit'] = subprocess.run([*argv, 'eval', *tail], cwd=source, env=env).returncode
    try:
        run['checkpoints_frozen'] = {n: audit.digest(p) for n, p in checkpoint_files(work, lock).items()} == before
    except Missing:
        run['checkpoints_frozen'] = False
    if run['eval_exit'] != 0 or not run['checkpoints_frozen'] or not (work/'pairs.json').is_file():
        return run
    return audit_stage(trial, work, receipts_dir(root), target, lock, run, before)


def adopt(trial, work, source, lock, root):
    """Audit a directory that was trained and scored before the ratchet saw it.

    The freeze order is the exporter's word, so the outcome can lose and can never be eligible.
    """
    work, target = prepare_run(trial, work, source, root)
    run = dict(witnessed=False, source_verified=True, train_exit=None, eval_exit=None,
               checkpoints_frozen=None, audit_exit=None)
    try:
        before = {n: audit.digest(p) for n, p in checkpoint_files(work, lock).items()}
    except Missing:
        run['checkpoints_frozen'] = False
        return run
    if not (work/'pairs.json').is_file():
        return run
    return audit_stage(trial, work, receipts_dir(root), target, lock, run, before)


# ---------------------------------------------------------------- cli

def brief(entry, appended=None):
    out = {k: entry[k] for k in ('kind', 'verdict', 'failed', 'gates', 'audit_verdicts', 'scorecard',
                                 'baseline', 'advances', 'opens', 'run', 'seq', 'prev', 'hash',
                                 'prior_candidates') if k in entry}
    out.update(trial=entry['trial']['id'], schema=ENTRY)
    if out.get('scorecard'):
        out['scorecard'] = {k: out['scorecard'][k] for k in ('encodes', 'pooled')}
        out['controls'] = {k: entry['scorecard']['controls'][k] for k in ('negative', 'positive')}
    if appended is not None:
        out['appended'] = appended
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--root', type=Path, default=REPO,
                        help='directory holding ratchet/trials, evidence and the ledger (default: this repository)')
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('lock')
    for name in ('score', 'record'):
        sub.add_parser(name).add_argument('trial', type=Path)
    p = sub.add_parser('run')
    p.add_argument('trial', type=Path)
    p.add_argument('--work', type=Path, required=True, help='fresh private directory under .private/')
    p.add_argument('--source', type=Path, required=True, help='clean adapter checkout at the trial commit')
    p = sub.add_parser('adopt')
    p.add_argument('trial', type=Path)
    p.add_argument('--work', type=Path, required=True, help='private directory an exporter already filled')
    p.add_argument('--source', type=Path, required=True, help='clean adapter checkout at the trial commit')
    sub.add_parser('review').add_argument('note', type=Path)
    sub.add_parser('verify').add_argument('--anchor', help='git revision whose ledger must be a prefix')
    sub.add_parser('status')
    argv = list(sys.argv[1:] if argv is None else argv)
    adapter = []
    if '--' in argv:   # everything after -- is the adapter command of `run`
        argv, adapter = argv[:argv.index('--')], argv[argv.index('--')+1:]
    args = parser.parse_args(argv)
    root = args.root.resolve()
    ledger = root/LEDGER
    try:
        lock = load_lock()
        if args.mode == 'lock':
            result = dict(lock=lock['id'], audit_lock=lock['audit']['lock'], baseline=lock['baseline'],
                          gates=lock['gates'], candidate_gates=list(GATES), opens=lock['opens'], verdict='pass')
        elif args.mode == 'score':
            trial, digest = load_trial(args.trial)
            result = brief(outcome(trial, digest, root, lock))
        elif args.mode == 'record':
            trial, digest = load_trial(args.trial)
            entry, new = record(trial, digest, root, lock, ledger)
            result = brief(entry, new)
        elif args.mode in ('run', 'adopt'):
            trial, digest = load_trial(args.trial)
            entries = open_ledger(ledger, lock)
            if any(e['kind'] == 'outcome' and e['trial']['id'] == trial['id'] for e in entries):
                raise Refusal(f'trial {trial["id"]} is already recorded. A new attempt needs a new trial id')
            if standing(entries, lock) != lock['baseline']['version']:
                raise Refusal('the ledger baseline has advanced. Commit a new lock before another trial')
            run = (run_adapter(trial, adapter, args.work, args.source.resolve(), lock, root)
                   if args.mode == 'run' else
                   adopt(trial, args.work, args.source.resolve(), lock, root))
            entry, new = record(trial, digest, root, lock, ledger, run)
            result = brief(entry, new)
        elif args.mode == 'review':
            made = review(args.note, lock, ledger)
            result = dict(schema=ENTRY, verdict='pass', appended=[dict(kind=e['kind'], seq=e['seq'], hash=e['hash'])
                                                                  for e in made],
                          baseline=standing(read_ledger(ledger), lock))
        elif args.mode == 'verify':
            result = verify(root, lock, ledger, args.anchor)
        else:
            entries = open_ledger(ledger, lock, create=False)
            outcomes = [e for e in entries if e['kind'] == 'outcome']
            result = dict(schema=ENTRY, verdict='pass', lock=lock['id'], baseline=standing(entries, lock),
                          entries=len(entries), head=entries[-1]['hash'] if entries else None,
                          outcomes={v: sum(e['verdict'] == v for e in outcomes)
                                    for v in ('reproduced', 'eligible', 'rejected')},
                          trials=[dict(trial=e['trial']['id'], verdict=e['verdict'], failed=e['failed'])
                                  for e in outcomes],
                          advances=sum(e['kind'] == 'advance' for e in entries), opens=lock['opens'])
    except Refusal as error:
        print(json.dumps(dict(schema=ENTRY, verdict='refused', reason=str(error)), indent=2))
        return 2
    except (OSError, ValueError) as error:
        print(json.dumps(dict(schema=ENTRY, verdict='refused',
                              reason=f'input could not be read: {type(error).__name__}'), indent=2))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result['verdict'] in ('pass', 'reproduced', 'eligible') else 1


if __name__ == '__main__':
    sys.exit(main())
