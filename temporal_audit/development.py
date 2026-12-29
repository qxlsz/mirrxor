"""Grouped FIT development audit of a temporal candidate against single-window v0.4.

Development diagnostics only. Reuses the locked gates of temporal_audit.py with
the 28 FIT participants in four rank-modulo folds, 224 attempts per encode and
development control seeds 0-99. The baseline is v0.4 with its frozen settings
and fold-specific refits, and must reproduce the tracked development counts in
pulse/pair-development.json. Replay and reserved participants are refused.
A development result never opens replay or the holdout.
"""
import argparse
import json
import os
from pathlib import Path
import sys

import pulse_audit as base
import temporal_audit as audit

FOLDS = 4
SEEDS = range(100)
PIN = ('pulse/pair-development.json',
       'fc4421362cae35c95a99ef1515775264545e0f83a4e9a329c8ce148442382619')


def config(lock):
    """The lock restated for grouped development. Gates and encodes are unchanged."""
    return dict(lock, aliases={}, control_seeds=dict(development=SEEDS),
                groups={f'fold{k}': [r for r in lock['fit'] if r % FOLDS == k] for k in range(FOLDS)},
                baselines=dict(single=lock['baselines']['single']))


def published(repo=None):
    """Tracked grouped development counts and control accepts of single-window v0.4."""
    path = (repo or audit.HERE.parent)/PIN[0]
    if not path.is_file() or audit.digest(path) != PIN[1]:
        raise audit.Refusal(f'{PIN[0]} is missing or differs from the pinned digest')
    data = json.loads(path.read_text())
    return dict(groups={c: {k: cell['single'][k] for k in audit.COUNTS}
                        for c, cell in data['development'].items()},
                controls={kind: {k: cell['single'][k] for k in ('total', 'accepted', 'failures')}
                          for kind, cell in data['controls'].items()})


def fold(rank):
    return f'fold{rank % FOLDS}'


def audit_development(baseline, candidate, lock, frozen=None, reported=None):
    """Returns (private report, public counts). Baseline controls come from the tracked file."""
    cfg = config(lock)
    for name, data in (('single', baseline), ('candidate', candidate)):
        ranks = {r.get('participant') for r in data.get('windows', []) if isinstance(r, dict)}
        if not ranks <= set(lock['fit']):
            raise audit.Refusal(f'{name}: development reads FIT participants only')
    if not isinstance(candidate.get('controls'), list):
        raise audit.Refusal('candidate: expected a controls list')
    # Windows are grouped by fold. Controls form one development block.
    rows = audit.admit(dict(windows=[], controls=candidate['controls']),
                       dict(cfg, groups=dict(development=[])), 'candidate')['controls']
    models = dict(single=audit.admit(dict(baseline, controls=[]), cfg, 'single'),
                  candidate=dict(audit.admit(dict(candidate, controls=[]), cfg, 'candidate'),
                                 controls=rows))
    frozen = published() if frozen is None else frozen
    splits = dict(cfg['groups'], pilot=lock['pilot'], **lock['groups'])
    found = base.check_records(dict(prior=models['single'], candidate=models['candidate']), splits,
                               cfg['control_seeds'], lock['windows'], tuple(lock['codecs']))
    found += [f for f in audit.check_complete(
        dict(models, single=dict(models['single'], controls=models['candidate']['controls'])), cfg)
        if (f['check'], f['where']) != ('noise', 'single')]
    controls = audit.control_table(dict(candidate=models['candidate']), cfg)
    groups, people, not_run = {}, {}, ()
    if any(f['check'] == 'paired_encodes' for f in found):
        not_run = ('baseline_replay', *audit.PER_BASELINE)
    else:
        groups, people = audit.tables(models, cfg)
        found += audit.check_tables(groups, controls, cfg, ['single'])
        for codec, want in frozen['groups'].items():
            got = groups['combined'][codec]['single']
            if got != want:
                found.append(audit.finding(
                    'baseline_replay', 'fail', f'single/combined/{codec}',
                    f'accepted, within 5, over 10 {[got[k] for k in audit.COUNTS[1:]]} recomputed, '
                    f'{[want[k] for k in audit.COUNTS[1:]]} published'))
        found += audit.gates(groups, cfg, 'single', people)
        if reported is not None:
            found += check_reported(groups, controls, cfg, reported)
    found += audit.check_noise(controls, cfg)
    result = audit.report(found, ['single'], cfg, not_run)
    result.update(scope='development', lock=lock['id'], groups=groups, controls=controls,
                  people=people, baseline_controls=frozen['controls'])
    public = dict(schema=audit.SCHEMA, scope='development', lock=lock['id'],
                  verdict=result['verdict'], holdout_eligible=False,
                  checks={k: dict(status=v['status'],
                                  fail=sum(f['level'] == 'fail' for f in v['findings']),
                                  warn=sum(f['level'] == 'warn' for f in v['findings']))
                          for k, v in result['checks'].items()},
                  by_baseline=result['by_baseline'], groups=groups, controls=controls,
                  baseline_controls=frozen['controls'])
    return result, public


def check_reported(groups, controls, cfg, reported):
    """Compare recomputed counts with a score log in the temporal/develop.py schema."""
    out = []
    differ = lambda where, got, want: out.append(audit.finding(
        'aggregate_integrity', 'fail', f'reported/{where}', f'{want} reported, {got} recomputed'))
    for codec in cfg['codecs']:
        cell, log = groups['combined'][codec], reported.get(codec, {})
        for name, key in (('single', 'v04'), ('candidate', 'temporal')):
            got = [cell[name][k] for k in ('accepted', 'within5', 'over10')]
            want = [log.get(key, {}).get(k) for k in ('accepted', 'within5', 'over10')]
            if got != want:
                differ(f'{codec}/{key}', got, want)
        if cell['vs']['single']['matched'] != log.get('matched_mae', {}).get('count'):
            differ(f'{codec}/matched', cell['vs']['single']['matched'],
                   log.get('matched_mae', {}).get('count'))
    block = controls[str(SEEDS.start)]
    for kind in cfg['kinds']:
        log = reported.get('controls', {}).get(kind)
        if log is None:
            out.append(audit.finding('noise', 'fail', f'reported/controls/{kind}',
                                     'control kind was not reported'))
            continue
        row = block[kind]['candidate']
        exact = row['total']-row['failures'] if kind in cfg['positives'] else 0
        if (row['accepted'], exact) != (log.get('accepted'), log.get('exact')):
            differ(f'controls/{kind}', [row['accepted'], exact], [log.get('accepted'), log.get('exact')])
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--reported', type=Path, help='score log to compare with')
    parser.add_argument('--out', type=Path, required=True, help='private directory under .private/')
    args = parser.parse_args(argv)
    load = lambda path: json.loads(Path(path).read_text())
    try:
        os.umask(0o077)
        out = args.out.resolve()
        if '.private' not in out.parts:
            raise audit.Refusal('--out must lie under a .private/ directory, which Git ignores')
        result, public = audit_development(load(args.baseline), load(args.candidate), audit.load_lock(),
                                           reported=load(args.reported) if args.reported else None)
        out.mkdir(parents=True, exist_ok=True)
        (out/'development-report.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
        (out/'development-public.json').write_text(json.dumps(public, indent=2, allow_nan=False)+'\n')
    except audit.Refusal as error:
        print(json.dumps(dict(schema=audit.SCHEMA, verdict='refused', holdout_eligible=False,
                              reason=str(error)), indent=2))
        return 2
    print(json.dumps(public, indent=2, allow_nan=False))
    return int(public['verdict'] != 'pass')


if __name__ == '__main__':
    sys.exit(main())
