"""Ratchet on the tracked audit record and on invented paired rows. No private data."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ratchet  # noqa: E402
import test_v07  # noqa: E402
import v07  # noqa: E402

LOCK = ratchet.load_lock()
AL = LOCK['al']
START = test_v07.START
PRIVATE = ('participant', 'participants', 'people', 'label', 'bpm', 'window', 'seed', 'mae', 'fold0')


def public(data):
    files = {n: m['checkpoint_sha256'] for n, m in data['freeze']['folds'].items()}
    return v07.audit_pairs(data, AL, files=files, start=START)[1]


def good(row):
    return row['v07'] is not None and abs(row['v07']-row['label']) <= 5


def bad(row, column='v07'):
    return row[column] is not None and abs(row[column]-row['label']) > 10


def better():
    """v0.4 with its errors over 10 BPM corrected: more within-5 readings and nothing lost."""
    data = test_v07.pairs()
    for row in data['windows']:
        if row['usable'] and bad(row, 'v04'):
            row['v07'] = row['label']
    return data


def keys(obj):
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in keys(v)}
    return {k for v in obj for k in keys(v)} if isinstance(obj, list) else set()


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root/'ratchet'/'trials').mkdir(parents=True)
        (self.root/'ratchet'/'evidence').mkdir()
        self.ledger = self.root/ratchet.LEDGER

    def trial(self, name, report=None, **changes):
        """Write a manifest, and its evidence when a report is given. Returns the manifest path."""
        if report is not None:
            (self.root/'ratchet'/'evidence'/f'{name}.json').write_text(json.dumps(report))
        trial = dict(dict(schema=ratchet.TRIAL, id=name, version=name, kind='candidate', parent='v0.4',
                          author='builder', commit='a'*40, start_sha256=START,
                          evidence=[dict(path=f'ratchet/evidence/{name}.json')]), **changes)
        path = self.root/'ratchet'/'trials'/f'{name}.json'
        path.write_text(json.dumps(trial))
        return path

    def score(self, path):
        return ratchet.outcome(*ratchet.load_trial(path), self.root, LOCK)

    def record(self, path):
        return ratchet.record(*ratchet.load_trial(path), self.root, LOCK, self.ledger)

    def failed(self, data=None, report=None, name='t'):
        return self.score(self.trial(name, public(data) if report is None else report))['failed']

    def note(self, target, reviewer='auditor', decision='approve', **changes):
        note = dict(dict(schema=ratchet.REVIEW, entry=target['hash'], reviewer=reviewer, decision=decision,
                         ratchet_lock=LOCK['id'], checked=[g['gate'] for g in target['gates']]), **changes)
        path = self.root/f'note-{len(list(self.root.glob("note-*")))}.json'
        path.write_text(json.dumps(note))
        return path

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ratchet.main(['--root', str(self.root), *map(str, argv)])
        return code, json.loads(out.getvalue())


class Tracked(Case):
    """The committed trials, evidence and ledger."""

    def test_lock_pins_the_ratchet_and_the_audit_lock(self):
        names = [line.split()[1] for line in (HERE/'ratchet.sha256').read_text().splitlines()]
        self.assertLessEqual(set(ratchet.LOCKED), set(names))
        self.assertEqual(LOCK['audit']['lock'], AL['id'])
        self.assertEqual(LOCK['opens'], dict(replay=False, holdout=False, publication=False))
        self.assertEqual(LOCK['gates']['overall_within5_gain'], 1)
        self.assertEqual({v for k, v in LOCK['gates'].items() if k != 'overall_within5_gain'}, {0})

    def test_v04_reproduces_its_tracked_counts(self):
        out = ratchet.outcome(*ratchet.load_trial(HERE/'trials'/'v04.json'), ratchet.REPO, LOCK)
        self.assertEqual((out['verdict'], out['failed']), ('reproduced', []))
        self.assertEqual(out['scorecard']['pooled']['candidate'],
                         dict(total=672, accepted=158, abstained=514, within5=145, over10=6))

    def test_v07_is_rejected(self):
        out = ratchet.outcome(*ratchet.load_trial(HERE/'trials'/'v07.json'), ratchet.REPO, LOCK)
        self.assertEqual(out['verdict'], 'rejected')
        self.assertEqual(out['failed'], ['audit_checks', 'overall_yield_gain', 'encode_yield', 'encode_coverage',
                                         'over10', 'matched_regressions', 'noise'])
        self.assertEqual(out['scorecard']['pooled']['candidate']['within5'], 128)
        self.assertEqual(out['scorecard']['controls']['negative']['candidate_failures'], 46)
        self.assertFalse(out['advances'])

    def test_tracked_ledger_verifies_and_keeps_the_baseline(self):
        result = ratchet.verify(ratchet.REPO, LOCK, ratchet.REPO/ratchet.LEDGER)
        self.assertEqual((result['verdict'], result['problems'], result['baseline']), ('pass', [], 'v0.4'))
        entries = ratchet.read_ledger(ratchet.REPO/ratchet.LEDGER)
        verdicts = {e['trial']['id']: e['verdict'] for e in entries if e['kind'] == 'outcome'}
        self.assertEqual((verdicts['v0.4'], verdicts['v0.7']), ('reproduced', 'rejected'))
        self.assertNotIn('eligible', verdicts.values())
        self.assertFalse([e for e in entries if e['kind'] in ('advance', 'review')])
        self.assertEqual(result['recomputed'], len(verdicts))

    def test_tracked_files_hold_counts_only(self):
        tracked = [ratchet.REPO/ratchet.LEDGER, *sorted((HERE/'evidence').glob('*.json'))]
        for path in tracked:
            rows = [json.loads(line) for line in path.read_text().splitlines()] \
                if path.suffix == '.jsonl' else [json.loads(path.read_text())]
            for row in rows:
                found = keys(row.get('scorecard') or {}) if path.suffix == '.jsonl' else keys(row)-{'fold0'}
                self.assertFalse(found & set(PRIVATE), path.name)
                self.assertNotIn('people', keys(row))


class Gates(Case):
    def test_a_copy_of_v04_is_rejected_for_no_gain_only(self):
        self.assertEqual(self.failed(test_v07.pairs()), ['overall_yield_gain'])

    def test_a_strict_gain_with_nothing_lost_is_eligible_and_moves_nothing(self):
        out = self.score(self.trial('t', public(better())))
        self.assertEqual((out['verdict'], out['failed'], out['advances']), ('eligible', [], False))
        self.assertEqual(out['scorecard']['pooled']['candidate']['within5'], 151)

    def test_an_encode_yield_loss_is_rejected_despite_a_pooled_gain(self):
        data = better()
        for row in [r for r in data['windows'] if r['codec'] == '28' and r['usable'] and good(r)
                    and r['v04'] == r['v07']][:4]:
            row['v07'] = row['label']+7
        failed = self.failed(data)
        self.assertIn('encode_yield', failed)
        self.assertNotIn('overall_yield_gain', failed)

    def test_an_encode_coverage_loss_is_rejected(self):
        data = better()
        row = next(r for r in data['windows'] if r['codec'] == 'avi' and r['usable'] and r['v07'] is not None
                   and not good(r) and not bad(r))
        row['v07'] = None
        self.assertEqual(self.failed(data), ['encode_coverage'])

    def test_one_extra_large_error_on_an_encode_is_rejected_at_level_pooled_count(self):
        data = test_v07.pairs()
        fixed = next(r for r in data['windows'] if r['codec'] == 'avi' and r['usable'] and bad(r, 'v04'))
        fixed['v07'] = fixed['label']
        row = next(r for r in data['windows'] if r['codec'] == '43' and r['usable'] and r['v04'] is None)
        row['v07'] = row['label']+20
        out = self.score(self.trial('t', public(data)))
        self.assertIn('over10', out['failed'])
        self.assertNotIn('overall_yield_gain', out['failed'])
        self.assertNotIn('matched_regressions', out['failed'])
        self.assertEqual(out['scorecard']['pooled']['candidate']['over10'], 6)

    def test_an_accurate_reading_turned_large_error_is_rejected(self):
        data = better()
        row = next(r for r in data['windows'] if r['usable'] and r['v04'] is not None and good(r))
        row['v07'] = row['label']+20
        self.assertIn('matched_regressions', self.failed(data))

    def test_one_noise_accept_is_rejected(self):
        data = better()
        next(r for r in data['controls'] if r['kind'] == 'shared')['v07'] = 80
        self.assertIn('noise', self.failed(data))

    def test_one_missed_positive_is_rejected(self):
        data = better()
        next(r for r in data['controls'] if r['kind'] == '90')['v07'] = None
        self.assertIn('stable_positives', self.failed(data))

    def test_a_leaking_fold_is_rejected(self):
        data = better()
        data['freeze']['folds']['fold0']['fit_participants'].append(4)
        self.assertIn('grouped_splits', self.failed(data))

    def test_unhashed_checkpoints_are_rejected(self):
        data = better()
        report = v07.audit_pairs(data, AL, files={}, start=START)[1]
        self.assertEqual(self.failed(report=report), ['provenance', 'audit_checks'])

    def test_an_unverified_start_is_rejected(self):
        data = better()
        files = {n: m['checkpoint_sha256'] for n, m in data['freeze']['folds'].items()}
        report = v07.audit_pairs(data, AL, files=files)[1]
        self.assertEqual(self.failed(report=report), ['provenance', 'audit_checks'])

    def test_another_commit_or_parent_is_rejected(self):
        report = public(better())
        self.assertEqual(self.score(self.trial('a', report, commit='b'*40))['failed'], ['provenance'])
        self.assertEqual(self.score(self.trial('b', report, parent='v0.3'))['failed'], ['parent'])

    def test_a_report_that_opens_replay_or_holdout_is_rejected(self):
        for key in ('replay_opened', 'holdout_eligible'):
            report = dict(public(better()), **{key: True})
            self.assertEqual(self.failed(report=report, name=key), ['boundaries'])

    def test_attempt_counts_that_differ_are_rejected(self):
        report = public(better())
        report['groups']['combined']['avi']['candidate']['total'] -= 1
        self.assertIn('identical_attempts', self.failed(report=report))

    def test_runs_that_disagree_are_rejected(self):
        other = public(better())
        other['groups']['combined']['28']['candidate']['within5'] += 1
        (self.root/'ratchet'/'evidence'/'other.json').write_text(json.dumps(other))
        path = self.trial('t', public(better()), evidence=[dict(path='ratchet/evidence/t.json'),
                                                           dict(path='ratchet/evidence/other.json')])
        self.assertIn('consistent_runs', self.score(path)['failed'])

    def test_every_missing_piece_of_evidence_rejects(self):
        base = public(better())
        self.assertEqual(self.failed(report=base, name='whole'), [])
        for n, path in enumerate([('groups',), ('controls',), ('baseline_controls',), ('checks',), ('freeze',),
                                  ('checkpoints',), ('coverage',), ('lock',), ('holdout_eligible',),
                                  ('replay_opened',), ('schema',), ('checks', 'fold_provenance'),
                                  ('checks', 'noise'), ('groups', 'combined', '43'),
                                  ('groups', 'combined', 'avi', 'vs'), ('groups', 'fold2'),
                                  ('controls', '0', 'mix50'), ('freeze', 'folds', 'full'),
                                  ('groups', 'combined', '28', 'candidate', 'within5')]):
            report = copy.deepcopy(base)
            cell = report
            for key in path[:-1]:
                cell = cell[key]
            del cell[path[-1]]
            out = self.score(self.trial(f'm{n}', report))
            self.assertEqual(out['verdict'], 'rejected', path)
            self.assertTrue(out['failed'], path)

    def test_malformed_counts_reject(self):
        for n, value in enumerate([None, '151', 1.0, True, -1]):
            report = public(better())
            report['groups']['combined']['avi']['candidate']['within5'] = value
            self.assertEqual(self.score(self.trial(f'v{n}', report))['verdict'], 'rejected')

    def test_absent_or_altered_evidence_rejects(self):
        out = self.score(self.trial('gone'))
        self.assertEqual((out['verdict'], out['scorecard']), ('rejected', None))
        path = self.trial('t', public(better()), evidence=[dict(path='ratchet/evidence/t.json', sha256='0'*64)])
        self.assertEqual(self.score(path)['failed'], ['evidence'])

    def test_manifests_are_strict(self):
        for changes in (dict(extra=1), dict(commit='abc'), dict(kind='winner'), dict(evidence=[]),
                        dict(evidence=[dict(path='../x.json')]), dict(evidence=[dict(path='.private/x.json')]),
                        dict(id='a b')):
            with self.assertRaises(ratchet.Refusal):
                ratchet.load_trial(self.trial('t', **changes))


class Ledger(Case):
    def test_losses_are_appended_and_linked(self):
        self.record(self.trial('lost', public(test_v07.pairs())))
        self.record(self.trial('won', public(better())))
        entries = ratchet.read_ledger(self.ledger)
        self.assertEqual([e['kind'] for e in entries], ['genesis', 'outcome', 'outcome'])
        self.assertEqual([e.get('verdict') for e in entries], [None, 'rejected', 'eligible'])
        self.assertEqual([e['prev'] for e in entries], [ratchet.ZERO, entries[0]['hash'], entries[1]['hash']])
        self.assertEqual([e.get('prior_candidates') for e in entries], [None, 0, 1])
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'pass')
        self.assertEqual(ratchet.standing(entries, LOCK), 'v0.4')

    def test_recording_twice_is_a_no_op_and_a_changed_trial_is_refused(self):
        path = self.trial('t', public(test_v07.pairs()))
        first, new = self.record(path)
        again, repeat = self.record(path)
        self.assertEqual((new, repeat, first), (True, False, again))
        self.assertEqual(len(ratchet.read_ledger(self.ledger)), 2)
        self.trial('t', public(better()))
        with self.assertRaises(ratchet.Refusal):
            self.record(path)
        self.assertEqual(len(ratchet.read_ledger(self.ledger)), 2)

    def test_any_edit_breaks_the_chain(self):
        self.record(self.trial('a', public(test_v07.pairs())))
        self.record(self.trial('b', public(better())))
        lines = self.ledger.read_text().splitlines()
        edits = [lines[:1]+[lines[1].replace('"rejected"', '"eligible"')]+lines[2:],   # rewrite a loss
                 lines[:1]+lines[2:],                                                    # drop a loss
                 [lines[0], lines[2], lines[1]]]                                         # reorder
        for edit in edits:
            self.ledger.write_text('\n'.join(edit)+'\n')
            with self.assertRaises(ratchet.Refusal):
                ratchet.verify(self.root, LOCK, self.ledger)

    def test_a_resealed_outcome_fails_recomputation(self):
        self.record(self.trial('a', public(test_v07.pairs())))
        entries = ratchet.read_ledger(self.ledger)
        forged = ratchet.seal(dict(ratchet.body_of(entries[1]), verdict='eligible', failed=[],
                                   prior_candidates=0), 1, entries[0]['hash'])
        self.ledger.write_text(''.join(ratchet.canonical(e).decode()+'\n' for e in (entries[0], forged)))
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'fail')

    def test_evidence_changed_after_recording_fails_verification(self):
        self.record(self.trial('a', public(test_v07.pairs())))
        self.trial('a', public(better()))
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'fail')

    def test_review_by_the_author_or_without_every_gate_is_refused(self):
        entry, _ = self.record(self.trial('won', public(better())))
        for note in (self.note(entry, reviewer=' Builder '), self.note(entry, checked=['noise']),
                     self.note(entry, ratchet_lock='0'*64), self.note(entry, entry='0'*64)):
            with self.assertRaises(ratchet.Refusal):
                ratchet.review(note, LOCK, self.ledger)
        self.assertEqual(ratchet.standing(ratchet.read_ledger(self.ledger), LOCK), 'v0.4')

    def test_a_rejected_outcome_cannot_be_approved(self):
        entry, _ = self.record(self.trial('lost', public(test_v07.pairs())))
        with self.assertRaises(ratchet.Refusal):
            ratchet.review(self.note(entry), LOCK, self.ledger)
        made = ratchet.review(self.note(entry, decision='reject'), LOCK, self.ledger)
        self.assertEqual([e['kind'] for e in made], ['review'])

    def test_an_independent_approval_advances_once_and_then_needs_a_new_lock(self):
        entry, _ = self.record(self.trial('won', public(better())))
        made = ratchet.review(self.note(entry), LOCK, self.ledger)
        self.assertEqual([e['kind'] for e in made], ['review', 'advance'])
        self.assertEqual((made[1]['from'], made[1]['to']), ('v0.4', 'won'))
        self.assertEqual(made[1]['opens'], dict(replay=False, holdout=False, publication=False))
        result = ratchet.verify(self.root, LOCK, self.ledger)
        self.assertEqual((result['verdict'], result['baseline']), ('pass', 'won'))
        with self.assertRaises(ratchet.Refusal):
            ratchet.review(self.note(entry, reviewer='second'), LOCK, self.ledger)
        with self.assertRaises(ratchet.Refusal):
            self.record(self.trial('next', public(better())))

    def test_an_advance_without_its_review_fails_verification(self):
        entry, _ = self.record(self.trial('won', public(better())))
        entries = ratchet.read_ledger(self.ledger)
        ratchet.append(self.ledger, entries, dict(schema=ratchet.ENTRY, kind='advance', ratchet_lock=LOCK['id'],
                                                  entry=entry['hash'], review=entry['hash'], to='won',
                                                  **{'from': 'v0.4'}))
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'fail')

    def test_cli_exit_codes(self):
        lost, won = self.trial('lost', public(test_v07.pairs())), self.trial('won', public(better()))
        self.assertEqual(self.cli('score', lost)[0], 1)
        self.assertFalse(self.ledger.exists())
        self.assertEqual(self.cli('record', lost)[0], 1)
        code, out = self.cli('record', won)
        self.assertEqual((code, out['verdict'], out['appended']), (0, 'eligible', True))
        self.assertEqual(self.cli('record', self.trial('bad', extra=1))[0], 2)
        self.assertEqual(self.cli('verify')[0], 0)
        code, out = self.cli('status')
        self.assertEqual((out['baseline'], out['outcomes']), ('v0.4', dict(reproduced=0, eligible=1, rejected=1)))


class Adapter(Case):
    """The example adapter through `run` and `adopt`, in a throwaway repository."""

    def setUp(self):
        super().setUp()
        self.source = self.root/'source'
        self.source.mkdir()
        git = lambda *a: subprocess.run(['git', '-C', str(self.source), '-c', 'user.name=t',
                                         '-c', 'user.email=t@example.invalid', *a],
                                        check=True, capture_output=True, text=True).stdout.strip()
        git('init', '-q')
        (self.source/'adapter.txt').write_text('synthetic\n')
        git('add', '.')
        git('commit', '-q', '-m', 'synthetic adapter')
        self.commit = git('rev-parse', 'HEAD')

    def run_trial(self, name, variant, mode='run', **changes):
        path = self.trial(name, commit=self.commit, start_sha256=None, **changes)
        work = self.root/'.private'/name
        adapter = [sys.executable, str(HERE/'example_adapter.py'), '--variant', variant]
        if mode == 'run':
            return self.cli('run', path, '--work', work, '--source', self.source, '--', *adapter)
        for stage in ('train', 'eval'):
            subprocess.run([*adapter, stage, '--work', str(work), '--lock', AL['id']], cwd=self.source, check=True)
        return self.cli('adopt', path, '--work', work, '--source', self.source)

    def test_a_better_candidate_runs_to_eligible(self):
        code, out = self.run_trial('won', 'better')
        self.assertEqual((code, out['verdict'], out['failed']), (0, 'eligible', []))
        self.assertEqual(out['run'], dict(witnessed=True, source_verified=True, train_exit=0, eval_exit=0,
                                          checkpoints_frozen=True, audit_exit=0))
        self.assertTrue((self.root/'ratchet'/'evidence'/'won.json').is_file())
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'pass')
        self.assertEqual(self.run_trial('won', 'better')[0], 2)

    def test_a_copy_runs_to_a_recorded_loss(self):
        code, out = self.run_trial('lost', 'copy')
        self.assertEqual((code, out['verdict'], out['failed']), (1, 'rejected', ['overall_yield_gain']))
        self.assertEqual(len(ratchet.read_ledger(self.ledger)), 2)

    def test_a_later_candidate_carries_the_audit_selection_warning(self):
        self.run_trial('first', 'copy')
        self.run_trial('second', 'better')
        report = json.loads((self.root/'ratchet'/'evidence'/'second.json').read_text())
        self.assertEqual((report['checks']['lock']['status'], report['earlier_candidates']), ('warn', 1))
        self.assertEqual(ratchet.read_ledger(self.ledger)[-1]['prior_candidates'], 1)

    def test_checkpoints_rewritten_during_eval_are_rejected(self):
        code, out = self.run_trial('moved', 'moving')
        self.assertEqual((code, out['verdict']), (1, 'rejected'))
        self.assertIn('run', out['failed'])
        self.assertFalse(out['run']['checkpoints_frozen'])
        self.assertIsNone(out['scorecard'])

    def test_an_adopted_directory_is_never_eligible(self):
        code, out = self.run_trial('late', 'better', mode='adopt')
        self.assertEqual((code, out['verdict'], out['failed']), (1, 'rejected', ['run']))
        self.assertEqual(out['scorecard']['pooled']['candidate']['within5'], 151)
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'pass')

    def test_a_dirty_or_other_source_is_refused_and_nothing_is_recorded(self):
        path = self.trial('t', commit='b'*40, start_sha256=None)
        code, out = self.cli('run', path, '--work', self.root/'.private'/'t', '--source', self.source,
                             '--', sys.executable, str(HERE/'example_adapter.py'))
        self.assertEqual((code, out['verdict']), (2, 'refused'))
        (self.source/'adapter.txt').write_text('changed\n')
        self.assertEqual(self.run_trial('u', 'better')[0], 2)
        self.assertEqual(len(ratchet.read_ledger(self.ledger)), 1)

    def test_work_outside_private_storage_is_refused(self):
        path = self.trial('t', commit=self.commit, start_sha256=None)
        code, _ = self.cli('run', path, '--work', self.root/'open', '--source', self.source,
                           '--', sys.executable, str(HERE/'example_adapter.py'))
        self.assertEqual(code, 2)

    def test_adapter_environment_drops_credentials_and_goes_offline(self):
        import os
        os.environ.update(HF_TOKEN='x', VAST_API_KEY='y', MY_SECRET='z')
        self.addCleanup(lambda: [os.environ.pop(k) for k in ('HF_TOKEN', 'VAST_API_KEY', 'MY_SECRET')])
        env = ratchet.scrubbed(self.root, LOCK)
        self.assertFalse({'HF_TOKEN', 'VAST_API_KEY', 'MY_SECRET'} & set(env))
        self.assertEqual((env['HF_HUB_OFFLINE'], env['RATCHET_AUDIT_LOCK']), ('1', AL['id']))


if __name__ == '__main__':
    unittest.main()
