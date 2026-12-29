"""The ratchet against invalid records, missing rows, duplicate attempts and selective coverage.

Invented rows only. Needs Python 3.9 or later, git and a shell. The tracked ratchet is read and never written.

  Stopped   defects the locked ratchet refuses or rejects
  Open      defects it lets through, each pinned next to the answer of a throwaway copy with proposed.patch
            applied. A passing test here means the gap is still open
  Unseen    what neither copy can see or settle. It needs another audit lock or a decision
  Proposal  what the patch does to the existing suite and to the tracked outcomes
"""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(REPO/'ratchet'), str(REPO/'temporal_audit')]
import ratchet  # noqa: E402
import temporal_audit as audit  # noqa: E402
import test_ratchet as fixtures  # noqa: E402
import test_v07  # noqa: E402
import v07  # noqa: E402

LOCK = ratchet.load_lock()
CODECS = LOCK['codecs']
better, copied = fixtures.better, test_v07.pairs   # an eligible candidate, and a copy of v0.4 that gains nothing
UNREADABLE = 10**400                               # valid JSON, and larger than any float
PATCHED = None

# The adapter contract of ratchet/README.md. `eval` hands over the rows it was given.
ADAPTER = '''
import hashlib, json, subprocess, sys
from pathlib import Path
rows, stage, work, lock = sys.argv[1], sys.argv[2], Path(sys.argv[4]), sys.argv[6]
names, folder = ('fold0', 'fold1', 'fold2', 'fold3', 'full'), work/'checkpoints'
if stage == 'train':
    folder.mkdir(parents=True)
    for name in names:
        (folder/name).write_bytes(name.encode())
else:
    data = json.loads(Path(rows).read_text())
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True)
    data['freeze'].update(lock=lock, commit=head.stdout.strip(), start_sha256=None)
    for name in names:
        data['freeze']['folds'][name]['checkpoint_sha256'] = hashlib.sha256((folder/name).read_bytes()).hexdigest()
    (work/'pairs.json').write_text(json.dumps(data))
'''
KILLED = ADAPTER+'''
    import os, signal
    os.kill(os.getppid(), signal.SIGKILL)
'''


def setUpModule():
    """Patch, relock and load a copy of the ratchet in a temporary directory."""
    global PATCHED
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    root = Path(tmp.name).resolve()
    for name in ('ratchet', 'temporal_audit'):
        shutil.copytree(REPO/name, root/name, ignore=shutil.ignore_patterns('__pycache__', '.private'))
    (root/'pulse').mkdir()
    for name in ('pair-development.json', 'v04-results.json'):
        shutil.copy(REPO/'pulse'/name, root/'pulse'/name)
    subprocess.run(['git', 'apply', str(HERE/'proposed.patch')], cwd=root, check=True)
    subprocess.run(['sh', 'ratchet/relock.sh'], cwd=root, check=True)
    spec = importlib.util.spec_from_file_location('patched_ratchet', root/'ratchet'/'ratchet.py')
    PATCHED = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(PATCHED)
    sys.path.remove(str(root/'temporal_audit'))


# ---------------------------------------------------------------- synthetic rows

def pick(rows, **match):
    return [r for r in rows if all(r[k] == v for k, v in match.items())]


def spare(data, codec='avi'):
    """Usable windows neither model reads."""
    return [r for r in pick(data['windows'], codec=codec, usable=True, v04=None) if r['v07'] is None]


def edit(rows, **values):
    """A change to the first matching row, by table name. Window defects go on a window v0.4 left alone."""
    return lambda data: (spare(data) if rows == 'windows' else data[rows])[0].update(values)


def silence(data, people, elsewhere=True):
    """Withhold every reading of these people. Optionally read as many windows of others, all exactly."""
    for codec in CODECS:
        rows = [r for r in pick(data['windows'], codec=codec) if r['participant'] in people and r['v07'] is not None]
        others = [r for r in spare(data, codec) if r['participant'] not in people]
        assert len(others) >= len(rows)
        for row, other in zip(rows, others):
            row['v07'] = None
            if elsewhere:
                other['v07'] = other['label']


def accurate(data, column):
    return {r['participant'] for r in data['windows'] if r[column] is not None and abs(r[column]-r['label']) <= 5}


def silenced(data):
    """Proposed audit check: people with a v0.4 reading within 5 BPM and none from the candidate."""
    return len(accurate(data, 'v04')-accurate(data, 'v07'))


def reference(data):
    """Proposed pin: digest of everything a candidate may not choose. Labels, structural flags, v0.4 readings."""
    rows = sorted([r[k] for k in ('participant', 'window', 'codec', 'label', 'fold', 'usable', 'v04')]
                  for r in data['windows'])
    rows += sorted([r['kind'], r['seed'], r['v04']] for r in data['controls'])
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


# ---------------------------------------------------------------- bench

class Bench:
    """A throwaway root scored by one copy of the ratchet, through its command line."""

    def __init__(self, case, copy):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.copy, self.root = copy, Path(tmp.name).resolve()
        self.ledger, self.source = self.root/copy.LEDGER, self.root/'source'
        for name in ('ratchet/trials', 'ratchet/evidence', 'source'):
            (self.root/name).mkdir(parents=True)

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.copy.main(['--root', str(self.root), *map(str, argv)])
        return json.loads(out.getvalue())

    def git(self, *argv, cwd=None):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *argv],
                              cwd=cwd or self.source, check=True, capture_output=True, text=True).stdout.strip()

    def report(self, name, report, **item):
        """Write an evidence file and return its item for a manifest."""
        path = f'ratchet/evidence/{name}.json'
        (self.root/path).write_text(json.dumps(report))
        return dict(path=path, **item)

    def trial(self, name, *evidence, **changes):
        trial = dict(dict(schema=ratchet.TRIAL, id=name, version=name, kind='candidate', parent='v0.4',
                          author='builder', commit='a'*40, start_sha256=fixtures.START,
                          evidence=list(evidence) or [dict(path=f'ratchet/evidence/{name}.json')]), **changes)
        path = self.root/'ratchet'/'trials'/f'{name}.json'
        path.write_text(json.dumps(trial))
        return path

    def record(self, name, data, **changes):
        return self.cli('record', self.trial(name, self.report(name, fixtures.public(data)), **changes))

    def attempt(self, name, data, adapter=ADAPTER):
        """Manifest, place and command of an adapter that hands over these rows."""
        if not (self.source/'.git').exists():
            self.git('init', '-q')
            self.git('commit', '-q', '--allow-empty', '-m', 'synthetic adapter')
        rows = self.root/f'{name}-rows.json'
        rows.write_text(json.dumps(data))
        trial = self.trial(name, commit=self.git('rev-parse', 'HEAD'), start_sha256=None)
        return (trial, ['--work', str(self.root/'.private'/name), '--source', str(self.source)],
                [sys.executable, '-c', adapter, str(rows)])

    def run(self, name, data):
        trial, place, adapter = self.attempt(name, data)
        return self.cli('run', trial, *place, '--', *adapter)

    def adopt(self, name, data):
        trial, place, adapter = self.attempt(name, data)
        for stage in ('train', 'eval'):
            subprocess.run([*adapter, stage, '--work', place[1], '--lock', LOCK['audit']['lock']],
                           cwd=self.source, check=True)
        return self.cli('adopt', trial, *place)

    def approve(self, change=lambda note: None):
        """An independent approval of the last outcome. Returns the standing baseline, or None if refused."""
        entry, note = self.entries()[-1], self.root/'note.json'
        note.write_text(json.dumps(dict(schema=ratchet.REVIEW, entry=entry['hash'], reviewer='auditor',
                                        decision='approve', ratchet_lock=self.copy.load_lock()['id'],
                                        checked=[g['gate'] for g in entry['gates']])))
        change(note)
        return self.cli('review', note).get('baseline')

    def entries(self):
        return ratchet.read_ledger(self.ledger)

    def rewrite(self, entries):
        """Write these entries as a ledger whose chain holds."""
        sealed, prev = [], ratchet.ZERO
        for n, entry in enumerate(entries):
            sealed.append(ratchet.seal({k: v for k, v in entry.items() if k not in ('seq', 'prev', 'hash')}, n, prev))
            prev = sealed[-1]['hash']
        self.ledger.write_text(''.join(ratchet.canonical(e).decode()+'\n' for e in sealed))
        return sealed


class Case(unittest.TestCase):
    def setUp(self):
        self.bench = Bench(self, ratchet)

    def answer(self, change, *gates):
        """Refused by the audit, or the ratchet's verdict on the better candidate with this change."""
        data = better()
        change(data)
        try:
            report = fixtures.public(data)
        except audit.Refusal:
            return 'refused'
        out = self.bench.cli('score', self.bench.trial('t', self.bench.report('t', report)))
        if out['verdict'] == 'rejected':
            self.assertLessEqual({'audit_checks', *gates}, set(out['failed']))
        return out['verdict']

    def both(self, probe, today, patched):
        """The same synthetic case on the locked ratchet and on the patched copy."""
        self.assertEqual(probe(Bench(self, ratchet)), today, 'locked ratchet')
        self.assertEqual(probe(Bench(self, PATCHED)), patched, 'patched copy')


# ---------------------------------------------------------------- what already holds

class Stopped(Case):
    def test_the_unchanged_candidate_is_eligible(self):
        """Every rejection below is therefore caused by its defect."""
        self.assertEqual(self.answer(lambda data: None), 'eligible')
        self.assertEqual(self.bench.run('whole', better())['verdict'], 'eligible')

    def test_invalid_rows(self):
        nan, inf = float('nan'), float('inf')
        refused = [('windows', dict(v07=v)) for v in (nan, inf, '96', True, [96])]
        refused += [('windows', dict(label=v)) for v in (nan, None, True, '90')]
        refused += [('windows', v) for v in (dict(usable=1), dict(usable=None), dict(codec=28), dict(window=True),
                                             dict(note='x'), dict(participant=23), dict(participant=57))]
        refused += [('controls', v) for v in (dict(v07=nan), dict(kind='sine'), dict(seed=12000), dict(fold='fold0'))]
        rejected = [('windows', dict(v07=v)) for v in (0, -60, 41, 181, 10000)]
        rejected += [('windows', v) for v in (dict(label=0), dict(window=8), dict(window=-1), dict(codec='AVI'),
                                              dict(fold='fold9'), dict(fold='full'))]
        rejected += [('controls', dict(seed=100))]
        for want, cases in (('refused', refused), ('rejected', rejected)):
            for table, values in cases:
                with self.subTest(table=table, **values):
                    self.assertEqual(self.answer(edit(table, **values)), want)

    def test_missing_rows(self):
        def without(table, **match):
            return lambda d: d.update({table: [r for r in d[table] if r not in pick(d[table], **match)]})
        cases = dict(one_window=lambda d: d['windows'].remove(spare(d)[0]),
                     one_structural_failure=lambda d: d['windows'].remove(pick(d['windows'], usable=False)[0]),
                     one_encode=without('windows', codec='43'), one_person=without('windows', participant=8),
                     every_window=without('windows'), one_control=lambda d: d['controls'].pop(),
                     one_control_kind=without('controls', kind='mix50'), every_control=without('controls'))
        for name, change in cases.items():
            with self.subTest(name):
                self.assertEqual(self.answer(change, 'identical_attempts'), 'rejected')

    def test_duplicate_rows(self):
        def again(table, **values):
            return lambda d: d[table].append(dict((spare(d) if table == 'windows' else d[table])[0], **values))

        def swapped(table):   # one row is dropped and another doubled, so the total still holds
            return lambda d: d[table].__setitem__(-1, dict(d[table][0]))
        cases = dict(same_window=again('windows'), window_with_another_estimate=again('windows', v07=90),
                     window_at_level_total=swapped('windows'), same_control=again('controls'),
                     control_at_level_total=swapped('controls'))
        for name, change in cases.items():
            with self.subTest(name):
                self.assertEqual(self.answer(change), 'rejected')

    def test_selective_coverage_that_lowers_a_count(self):
        def leave_crf43_alone(data):
            for row in pick(data['windows'], codec='43'):
                row['v07'] = None

        def read_structural_failures(data):
            for row in pick(data['windows'], usable=False)[:10]:
                row['v07'] = row['label']
        fit = LOCK['al']['base']['fit']
        self.assertEqual(self.answer(lambda d: silence(d, fit[:8], elsewhere=False), 'encode_coverage'), 'rejected')
        self.assertEqual(self.answer(leave_crf43_alone, 'encode_coverage', 'encode_yield'), 'rejected')
        self.assertEqual(self.answer(read_structural_failures, 'identical_attempts'), 'rejected')

    def test_withholding_only_the_large_errors_passes_the_audit_and_not_the_ratchet(self):
        data = copied()
        for row in data['windows']:
            if fixtures.bad(row, 'v04'):
                row['v07'] = None
        out = self.bench.record('t', data)
        self.assertEqual((out['audit_verdicts'], out['failed']), (['pass'], ['overall_yield_gain', 'encode_coverage']))

    def test_bad_rows_in_a_witnessed_run_are_recorded_as_losses(self):
        cases = dict(missing=lambda d: d['windows'].pop(), doubled=lambda d: d['windows'].append(d['windows'][0]),
                     wrong_type=edit('windows', v07='96'), unreadable=edit('windows', v07=UNREADABLE))
        for name, change in cases.items():
            with self.subTest(name):
                bench, data = Bench(self, ratchet), better()
                change(data)
                self.assertEqual(bench.run(name, data)['verdict'], 'rejected')
                self.assertEqual([e['kind'] for e in bench.entries()], ['genesis', 'outcome'])
                self.assertEqual(bench.cli('verify')['verdict'], 'pass')
                self.assertEqual(bench.run(name, better())['verdict'], 'refused')   # the id is used up

    def test_an_anchor_shows_a_shortened_or_rewritten_ledger(self):
        bench = self.bench
        bench.record('lost', copied())
        bench.record('won', better())
        whole = bench.entries()
        bench.git('init', '-q', cwd=bench.root)
        bench.git('add', 'ratchet/ledger.jsonl', cwd=bench.root)
        bench.git('commit', '-q', '-m', 'synthetic ledger', cwd=bench.root)
        bench.record('later', better())
        self.assertEqual(bench.cli('verify', '--anchor', 'HEAD')['verdict'], 'pass')
        for entries in (whole[:-1], [whole[0], dict(whole[2], prior_candidates=0)]):
            bench.rewrite(entries)
            self.assertEqual(bench.cli('verify')['verdict'], 'pass')
            self.assertEqual(bench.cli('verify', '--anchor', 'HEAD')['verdict'], 'fail')


# ---------------------------------------------------------------- what the patch closes

class Open(Case):
    def test_decisive_a_crashed_audit_is_recorded_with_an_earlier_report(self):
        """Two witnessed runs, one commit, the same checkpoint bytes. The audit crashes on the second, which loses."""
        def unreadable_row(bench, data):
            spare(data)[0]['v07'] = UNREADABLE

        def damaged_receipts(bench, data):
            (bench.root/'.private'/'ratchet'/'audit'/'receipts.json').write_text('[{}]')
        for crash in (unreadable_row, damaged_receipts):
            def probe(bench):
                self.assertEqual(bench.run('first', better())['verdict'], 'eligible')
                data = copied()
                crash(bench, data)
                out = bench.run('second', data)
                self.assertEqual((out['run']['witnessed'], out['run']['audit_exit']), (True, 1))
                first, second = (bench.root/'ratchet'/'evidence'/f'{n}.json' for n in ('first', 'second'))
                return out['verdict'], second.exists() and second.read_bytes() == first.read_bytes()
            with self.subTest(crash.__name__):
                self.both(probe, today=('eligible', True), patched=('rejected', False))
        probe(self.bench)
        self.assertEqual(self.bench.cli('verify')['verdict'], 'pass')
        self.assertEqual(self.bench.approve(), 'second')   # the new baseline, on rows nobody audited

    def test_an_adopted_report_is_eligible_once_it_is_recorded_by_hand(self):
        for name in ('same_path', 'copied_file'):
            def probe(bench):
                adopted = bench.adopt('late', better())
                self.assertEqual((adopted['verdict'], adopted['failed']), ('rejected', ['run']))
                path = f'ratchet/evidence/{"late" if name == "same_path" else "again"}.json'
                (bench.root/path).write_bytes((bench.root/'ratchet'/'evidence'/'late.json').read_bytes())
                commit = json.loads((bench.root/'ratchet'/'trials'/'late.json').read_text())['commit']
                return bench.cli('record', bench.trial('again', dict(path=path), commit=commit,
                                                       start_sha256=None))['verdict']
            with self.subTest(name):
                self.both(probe, today='eligible', patched='refused')

    def test_a_worse_run_can_be_left_off_the_manifest(self):
        def probe(bench):
            runs = bench.report('two', dict(runs=dict(a=fixtures.public(better()), b=fixtures.public(copied()))))
            return bench.cli('score', bench.trial('t', dict(runs, run='a')))['failed']
        self.both(probe, today=[], patched=['consistent_runs'])

    def test_one_run_listed_twice_counts_as_two(self):
        def probe(bench):
            item = bench.report('t', fixtures.public(better()))
            return bench.cli('score', bench.trial('t', item, item))['failed']
        self.both(probe, today=[], patched=['consistent_runs'])

    def test_reports_that_contradict_their_own_counts(self):
        def one_fold_holds_every_attempt(report):
            groups = report['groups']
            for codec in CODECS:
                for side in ('single', 'candidate'):
                    for key in ratchet.COUNTS:
                        groups['fold0'][codec][side][key] = groups['combined'][codec][side][key]
                        for fold in ('fold1', 'fold2', 'fold3'):
                            groups[fold][codec][side][key] = 0

        def pair(**values):
            return lambda report: report['groups']['combined']['avi']['vs']['single'].update(values)
        cases = ((one_fold_holds_every_attempt, 'identical_attempts'),
                 (pair(matched=0, matched_before_over10=0, matched_after_over10=0), 'identical_attempts'),
                 (pair(lost_good=96), 'identical_attempts'),   # v0.4 has 95
                 (lambda report: report.update(verdict='fail', decision='stop'), 'audit_checks'))
        for n, (change, gate) in enumerate(cases):
            def probe(bench):
                report = fixtures.public(better())
                change(report)
                return bench.cli('score', bench.trial('t', bench.report('t', report)))['failed']
            with self.subTest(n):
                self.both(probe, today=[], patched=[gate])

    def test_a_repeated_name_hides_a_value(self):
        def twice(path, name, hidden):   # json.loads keeps the second value and drops this one
            before, after = path.read_text().split(f'"{name}": ', 1)
            path.write_text(f'{before}"{name}": {json.dumps(hidden)}, "{name}": {after}')

        def report(bench):
            item = bench.report('t', fixtures.public(better()))
            twice(bench.root/item['path'], 'holdout_eligible', True)
            return bench.cli('score', bench.trial('t', item))['verdict']

        def manifest(bench):
            path = bench.trial('t', bench.report('t', fixtures.public(better())))
            twice(path, 'author', 'auditor')
            return bench.cli('score', path)['verdict']

        def review(bench):
            bench.record('won', better())
            return bench.approve(lambda note: twice(note, 'decision', 'reject'))
        for probe, today, patched in ((report, 'eligible', 'rejected'), (manifest, 'eligible', 'refused'),
                                      (review, 'won', None)):
            with self.subTest(probe.__name__):
                self.both(probe, today, patched)

    def test_a_candidate_named_like_the_baseline_advances_without_a_trace(self):
        self.both(lambda bench: bench.record('t', better(), version='v0.4')['failed'], today=[], patched=['parent'])
        self.bench.record('t', better(), version='v0.4')
        self.assertEqual(self.bench.approve(), 'v0.4')
        self.assertEqual([e['kind'] for e in self.bench.entries()][-1], 'advance')
        self.assertEqual(self.bench.record('next', better())['verdict'], 'eligible')   # should need a new lock

    def test_verify_passes_a_damaged_ledger(self):
        def forged(entries):
            """The first loss as a win under another lock id, which verify counts and does not recompute."""
            won = [dict(g, status='pass') for g in entries[1]['gates']]
            return [entries[0], dict(entries[1], verdict='eligible', failed=[], gates=won, ratchet_lock='f'*64),
                    *entries[2:]]

        def reviewed(entries, *decisions, **opens):
            entries = list(entries)
            note = dict(schema=ratchet.ENTRY, kind='review', ratchet_lock=entries[0]['ratchet_lock'],
                        entry=entries[-1]['hash'], reviewer='auditor', note_sha256='0'*64)
            entries += [dict(note, decision=d) for d in decisions]
            if opens:
                entries.append(dict(schema=ratchet.ENTRY, kind='advance', ratchet_lock=note['ratchet_lock'],
                                    entry=note['entry'], review=Bench(self, ratchet).rewrite(entries)[-1]['hash'],
                                    to='won', opens=opens, **{'from': 'v0.4'}))
            return entries
        cases = dict(last_outcome_cut_off=(lambda e: e[:-1], 'fail'),
                     every_outcome_cut_off=(lambda e: e[:1], 'fail'),
                     outcome_entered_twice=(lambda e: [*e, dict(e[1], prior_candidates=2)], 'fail'),
                     loss_rewritten_under_another_lock=(forged, 'incomplete'),
                     unknown_kind=(lambda e: [*e, dict(schema=ratchet.ENTRY, kind='waiver')], 'fail'),
                     second_genesis=(lambda e: [*e, e[0]], 'fail'),
                     rejected_and_then_approved=(lambda e: reviewed(e, 'reject', 'approve'), 'fail'),
                     advance_that_opens_the_holdout=(lambda e: reviewed(
                         e, 'approve', replay=True, holdout=True, publication=False), 'fail'))
        for name, (damage, patched) in cases.items():
            def probe(bench):
                bench.record('lost', copied())
                bench.record('won', better())
                self.assertEqual(bench.cli('verify')['verdict'], 'pass')
                bench.rewrite(damage(bench.entries()))
                return bench.cli('verify')['verdict']
            with self.subTest(name):
                self.both(probe, today='pass', patched=patched)

    def test_candidates_scored_and_never_recorded(self):
        """Three others are scored by the audit alone. The report of the fourth says so and nothing reads it."""
        def probe(bench):
            out = bench.root/'.private'/'ratchet'/'audit'
            out.mkdir(parents=True)
            for n in range(3):
                data = copied()
                spare(data)[n]['v07'] = 90
                (bench.root/'rows.json').write_text(json.dumps(data))
                with contextlib.redirect_stdout(io.StringIO()):
                    v07.main(['pairs', str(bench.root/'rows.json'), '--out', str(out)])
            self.assertEqual(bench.run('best', better())['verdict'], 'eligible')
            report = json.loads((bench.root/'ratchet'/'evidence'/'best.json').read_text())
            self.assertEqual((report['earlier_candidates'], bench.entries()[-1]['prior_candidates']), (3, 0))
            return bench.cli('verify')['verdict']
        self.both(probe, today='pass', patched='fail')


# ---------------------------------------------------------------- what the patch cannot close

class Unseen(Case):
    def same(self, probe, answer):
        self.both(probe, today=answer, patched=answer)

    def test_eight_people_silenced_at_level_counts(self):
        """Selective coverage. Every gate and every audit check passes without a warning."""
        data = better()
        silence(data, LOCK['al']['base']['fit'][:8])
        report = fixtures.public(data)
        self.same(lambda bench: bench.cli('score', bench.trial('t', bench.report('t', report)))['verdict'], 'eligible')
        self.assertEqual((report['verdict'], report['decision']), ('pass', 'may_propose_replay'))
        self.assertEqual({c['status'] for c in report['checks'].values()}, {'pass'})
        with_reading = [len({r['participant'] for r in data['windows'] if r[k] is not None}) for k in ('v04', 'v07')]
        self.assertEqual(with_reading, [28, 20])
        cells = [report['groups']['combined'][c] for c in CODECS]
        self.assertEqual([c['vs']['single']['lost_good'] for c in cells], [32, 16, 1])
        self.assertEqual([c['candidate']['accepted']-c['single']['accepted'] for c in cells], [0, 0, 0])
        self.assertEqual([silenced(d) for d in (copied(), better(), data)], [0, 0, 8])   # the count that shows it

    def test_reference_columns_rewritten_by_the_exporter(self):
        """Counts of v0.4 still reproduce. One pinned digest of the reference columns would show all three."""
        def guesses(relabel):
            data, windows = copied(), {}
            for row in data['windows']:
                windows.setdefault((row['participant'], row['window']), []).append(row)
            for rows in windows.values():
                if all(r['v04'] is None for r in rows):   # a constant 77 BPM where v0.4 abstains on every encode
                    for row in rows:
                        row['v07'] = 77 if row['usable'] else None
                        row['label'] = 77 if relabel else row['label']
            return data

        def structural(moved):
            data = copied()
            for codec in CODECS:
                for dead, live in zip(pick(data['windows'], codec=codec, usable=False)[:10], spare(data, codec)):
                    dead['v07'] = dead['label']
                    if moved:
                        dead['usable'], live['usable'] = True, False
            return data

        def regression(swapped):
            data = better()   # one accurate v0.4 reading becomes a large error, in place of the one corrected
            good = next(r for r in pick(data['windows'], codec='avi') if r['v04'] == r['label'])
            large = next(r for r in pick(data['windows'], codec='avi') if fixtures.bad(r, 'v04'))
            good['v07'] = good['label']+20
            if swapped:
                good['v04'], large['v04'] = good['label']+20, large['label']
            return data
        honest = reference(copied())
        for change in (guesses, structural, regression):
            with self.subTest(change.__name__):
                for rewritten, answer in ((False, 'rejected'), (True, 'eligible')):
                    data = change(rewritten)
                    report = fixtures.public(data)
                    self.same(lambda bench: bench.cli('score', bench.trial('t', bench.report('t', report)))['verdict'],
                              answer)
                    self.assertEqual(reference(data) != honest, rewritten)
        self.assertEqual(reference(better()), honest)
        within5 = [sum(cell['candidate']['within5'] for cell in fixtures.public(d)['groups']['combined'].values())
                   for d in (copied(), guesses(False), guesses(True))]
        self.assertEqual(within5, [145, 189, 456])   # of 672, for v0.4 and for guessing 77 BPM

    def test_a_report_that_no_run_produced_can_become_the_baseline(self):
        def probe(bench):
            verdict = bench.record('typed', better())['verdict']
            self.assertNotIn('run', bench.entries()[-1])
            return verdict, bench.approve()
        self.same(probe, ('eligible', 'typed'))

    def test_a_killed_run_leaves_no_entry(self):
        def probe(bench):
            trial, place, adapter = bench.attempt('seen', copied(), KILLED)
            script = [sys.executable, str(bench.copy.HERE/'ratchet.py'), '--root', str(bench.root)]
            done = subprocess.run([*script, 'run', str(trial), *place, '--', *adapter], capture_output=True)
            self.assertEqual(done.returncode, -signal.SIGKILL)
            self.assertTrue((Path(place[1])/'pairs.json').is_file())   # the outputs existed and could be read
            return [e['kind'] for e in bench.entries()], bench.cli('verify')['verdict']
        self.same(probe, (['genesis'], 'pass'))

    def test_one_reading_decides_after_any_number_of_attempts(self):
        def probe(bench):
            for n in range(5):
                bench.record(f'lost{n}', dict(copied(), freeze=dict(copied()['freeze'], model=f'attempt {n}')))
            data = copied()
            next(r for r in pick(data['windows'], codec='28') if fixtures.bad(r)).update(v07=None)
            spare(data, '28')[0].update(v07=spare(data, '28')[0]['label'])
            out = bench.record('sixth', data)
            pooled = out['scorecard']['pooled']
            return out['verdict'], out['prior_candidates'], pooled['candidate']['within5']-pooled['baseline']['within5']
        self.same(probe, ('eligible', 5, 1))

    def test_two_ledgers_grown_from_one_state_cannot_be_joined(self):
        """Fails closed. Two branches that each record a trial leave no ledger that reads."""
        def probe(bench):
            bench.record('shared', copied())
            state = bench.ledger.read_bytes()
            bench.record('left', better())
            left = bench.ledger.read_bytes()
            bench.ledger.write_bytes(state)
            bench.record('right', dict(better(), freeze=dict(better()['freeze'], model='another')))
            bench.ledger.write_bytes(left+bench.ledger.read_bytes()[len(state):])
            return bench.cli('verify')['verdict'], bench.record('next', better())['verdict']
        self.same(probe, ('refused', 'refused'))


# ---------------------------------------------------------------- the patch

class Proposal(Case):
    def test_only_the_tracked_ledger_test_changes(self):
        """The lock id moves with any edit, so the tracked outcomes are no longer recomputed."""
        script = ('import json, unittest; r = unittest.TestResult(); '
                  'unittest.defaultTestLoader.discover("ratchet").run(r); '
                  'print(json.dumps([t.id() for t, _ in r.failures+r.errors]))')
        done = subprocess.run([sys.executable, '-c', script], cwd=PATCHED.REPO, capture_output=True, text=True)
        self.assertEqual(json.loads(done.stdout.splitlines()[-1]),
                         ['test_ratchet.Tracked.test_tracked_ledger_verifies_and_keeps_the_baseline'])

    def test_tracked_outcomes_are_not_affected(self):
        lock, ledger = PATCHED.load_lock(), REPO/ratchet.LEDGER
        entries = [e for e in ratchet.read_ledger(ledger) if e['kind'] == 'outcome']
        self.assertGreaterEqual(len(entries), 6)
        for entry in entries:
            trial = PATCHED.load_trial(PATCHED.find_trial(REPO, entry))
            again = PATCHED.outcome(*trial, REPO, lock, entry.get('run'))
            self.assertEqual((again['verdict'], again['failed']), (entry['verdict'], entry['failed']))
            if 'run' in entry:   # a report left over from another trial would disagree with this exit code
                self.assertEqual(entry['run']['audit_exit'], int(entry['audit_verdicts'] != ['pass']))
        result = PATCHED.verify(REPO, lock, ledger)
        self.assertEqual((result['verdict'], result['problems'], result['other_lock']),
                         ('incomplete', [], len(entries)))


if __name__ == '__main__':
    unittest.main()
