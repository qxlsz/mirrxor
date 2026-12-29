"""Full audit path on synthetic windows. Each fault must trip its own check."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import shutil
import tempfile
import unittest

import fixtures
import temporal_audit as audit

LOCK = fixtures.LOCK
HERE = Path(__file__).resolve().parent


def status(result):
    return {k: v['status'] for k, v in result['checks'].items()}


def details(result, check):
    return ' | '.join(f"{f['where']}: {f['detail']}" for f in result['checks'][check]['findings'])


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = {name: fixtures.baseline(name) for name in LOCK['baselines']}

    def setUp(self):
        # Start from single v0.4 with every error over 10 BPM corrected.
        self.cand = fixtures.candidate(self.base['single'])
        for row in self.cand['windows']:
            if row['bpm'] is not None and abs(fixtures.error(row)) > 10:
                row['bpm'] = row['label']

    def run_audit(self, cand=None, base=None, **kw):
        return audit.audit_windows(base or self.base, cand or self.cand, LOCK, **kw)

    def pick(self, codec='avi', group='replay41', state=None, cand=None):
        """First candidate row in a cell whose error is None, small or large as asked."""
        for row in fixtures.rows(cand or self.cand, group=group, codec=codec):
            e = fixtures.error(row)
            if (state is None) == (e is None) and (state is None or (abs(e) <= 5) == (state == 'good')):
                return row
        raise LookupError


class Clean(Case):
    def test_fixture_baselines_reproduce_published_counts(self):
        result, public = self.run_audit()
        self.assertEqual(status(result)['baseline_replay'], 'pass')
        self.assertEqual(public['groups']['combined']['28']['offline'],
                         dict(total=208, accepted=52, abstained=156, within5=48, over10=3))
        self.assertEqual(public['groups']['replay49']['avi']['single'],
                         dict(total=64, accepted=35, abstained=29, within5=33, over10=1))

    def test_improved_candidate_passes(self):
        result, public = self.run_audit()
        self.assertEqual(result['verdict'], 'pass', {k: v for k, v in status(result).items()})
        self.assertNotIn('fail', status(result).values())
        self.assertNotIn('not_run', status(result).values())
        self.assertIs(public['holdout_eligible'], False)
        self.assertEqual(public['groups']['combined']['28']['vs']['single']['corrected'], 11)
        self.assertEqual(sum(public['groups']['combined'][c]['candidate']['over10']
                             for c in LOCK['codecs']), 0)

    def test_copy_of_single_is_no_improvement_and_fails_against_offline(self):
        result, _ = self.run_audit(fixtures.candidate(self.base['single']))
        self.assertEqual(result['by_baseline']['single'],
                         dict(coverage='pass', all_window_yield='pass', over10='pass',
                              paired_regressions='pass', improvement='fail'))
        self.assertEqual(result['by_baseline']['offline']['over10'], 'fail')
        self.assertIn('offline/combined: errors over 10 BPM 11 -> 20', details(result, 'over10'))
        only_single = {n: self.base[n] for n in ('single', 'offline')}
        cand = fixtures.candidate(self.base['offline'])
        result, _ = audit.audit_windows(only_single, cand, LOCK)
        self.assertEqual(result['by_baseline']['offline']['improvement'], 'fail')

    def test_optional_baseline_is_described_not_gated(self):
        result, _ = self.run_audit()
        self.assertIn('expanded', result['by_baseline'])
        with self.assertRaises(audit.Refusal):
            audit.audit_windows({'single': self.base['single']}, self.cand, LOCK)
        with self.assertRaises(audit.Refusal):
            audit.audit_windows(dict(self.base, other=self.base['single']), self.cand, LOCK)

    def test_hand_computed_transitions(self):
        before = dict(a=None, b=0, c=5, d=-6, e=10, f=11, g=-30, h=12, i=40, j=None, k=3)
        after = dict(a=20, b=-11, c=None, d=11, e=1, f=2, g=None, h=8, i=41, j=None, k=5)
        self.assertEqual(audit.counts(before.values()),
                         dict(total=11, accepted=9, abstained=2, within5=3, over10=4))
        self.assertEqual(audit.versus(before, after), dict(
            corrected=1, residual6to10=1, withheld=1, persistent=1, new=3, new_from_abstention=1,
            new_from_accurate=1, matched=7, matched_before_over10=3, matched_after_over10=3,
            gained_good=2, lost_good=2))

    def test_boundaries(self):
        got = audit.counts([5, -5, 5.01, 10, -10, 10.01, None])
        self.assertEqual((got['within5'], got['over10'], got['accepted']), (2, 1, 6))


class Gates(Case):
    def test_more_errors_over_10(self):
        for row in fixtures.rows(self.cand, codec='28'):
            if row['bpm'] is None and fixtures.error(next(
                    r for r in fixtures.rows(self.base['offline'], codec='28', group=row['group'],
                                             participant=row['participant'], window=row['window']))) is None:
                row['bpm'] = row['label']+20
        result, _ = self.run_audit()
        self.assertEqual(status(result)['over10'], 'fail')
        self.assertEqual(result['verdict'], 'fail')
        self.assertNotEqual(status(result)['coverage'], 'fail')
        self.assertIn('errors over 10 BPM on baseline abstentions', details(result, 'paired_regressions'))

    def test_one_new_original_error_fails_against_single(self):
        base_bad = {(r['group'], r['participant'], r['window'])
                    for r in fixtures.rows(self.base['single'], codec='avi')
                    if r['bpm'] is not None and abs(fixtures.error(r)) > 10}
        for row in fixtures.rows(self.cand, codec='avi'):
            if (row['group'], row['participant'], row['window']) in base_bad:
                row['bpm'] = row['label']-25
        self.assertEqual(self.run_audit()[0]['by_baseline']['single']['over10'], 'pass')
        self.pick(state=None)['bpm'] = 170
        result, _ = self.run_audit()
        self.assertEqual(result['by_baseline']['single']['over10'], 'fail')
        self.assertIn('single/combined/avi: errors over 10 BPM on originals 6 -> 7',
                      details(result, 'over10'))

    def test_ten_exactly_is_not_over_10(self):
        row = self.pick(state=None)
        row['bpm'] = row['label']+10
        self.assertEqual(status(self.run_audit()[0])['over10'], 'pass')

    def test_coverage_collapse(self):
        for row in fixtures.rows(self.cand, codec='28', group='replay23'):
            row['bpm'] = None
        result, _ = self.run_audit()
        self.assertEqual(status(result)['coverage'], 'fail')
        self.assertIn('single/combined/28: accepted 57 -> 28', details(result, 'coverage'))
        self.assertEqual(status(result)['over10'], 'pass')

    def test_retention_boundary(self):
        # Offline accepted 112 originals. 101 keeps 90%, 100 does not.
        kept = [r for r in fixtures.rows(self.cand, codec='avi') if r['bpm'] is not None]
        for row in kept[:7]:
            row['bpm'] = None
        result, _ = self.run_audit()
        self.assertEqual(result['by_baseline']['offline']['coverage'], 'warn')
        kept[7]['bpm'] = None
        result, _ = self.run_audit()
        self.assertEqual(result['by_baseline']['offline']['coverage'], 'fail')
        self.assertEqual(result['by_baseline']['single']['coverage'], 'warn')

    def test_within_five_yield_falls_with_coverage_held(self):
        good = [r for r in fixtures.rows(self.cand, codec='28')
                if r['bpm'] is not None and abs(fixtures.error(r)) <= 5]
        for row in good[:20]:
            row['bpm'] = row['label']+8
        result, _ = self.run_audit()
        self.assertEqual(status(result)['all_window_yield'], 'fail')
        self.assertEqual(result['by_baseline']['single']['coverage'], 'pass')
        self.assertEqual(status(result)['over10'], 'pass')

    def test_crf43_is_reported_not_gated(self):
        for row in fixtures.rows(self.cand, codec='43'):
            row['bpm'] = None
        result, _ = self.run_audit()
        self.assertEqual(result['by_baseline']['single']['coverage'], 'pass')
        self.assertEqual(result['verdict'], 'pass')
        self.assertIn('single/combined/43: accepted 4 -> 0', details(result, 'coverage'))

    def test_accurate_reading_turned_into_large_error(self):
        row = self.pick(state='good', codec='28')
        row['bpm'] = row['label']-30
        result, public = self.run_audit()
        self.assertEqual(status(result)['paired_regressions'], 'fail')
        self.assertIn('1 readings within 5 BPM became errors over 10 BPM',
                      details(result, 'paired_regressions'))
        self.assertEqual(public['groups']['replay41']['28']['vs']['single']['new_from_accurate'], 1)
        self.assertEqual(status(result)['over10'], 'warn')

    def test_noise_accept(self):
        self.cand['controls'][0]['bpm'] = 77
        result, _ = self.run_audit()
        self.assertEqual(status(result)['noise'], 'fail')
        self.assertIn('1 of 100 negative controls accepted', details(result, 'noise'))
        self.assertEqual(result['verdict'], 'fail')

    def test_positive_control_off_by_one_or_missed(self):
        row = next(r for r in self.cand['controls'] if r['kind'] == '90')
        row['bpm'] = 91
        self.assertEqual(status(self.run_audit()[0])['noise'], 'fail')
        row['bpm'] = None
        self.assertEqual(status(self.run_audit()[0])['noise'], 'fail')

    def test_missing_control_seeds(self):
        self.cand['controls'] = [r for r in self.cand['controls']
                                 if not (r['kind'] == 'smooth' and r['seed'] % 2)]
        result, _ = self.run_audit()
        self.assertEqual(status(result)['noise'], 'fail')
        self.assertIn('not all 100 seeds were scored', details(result, 'noise'))


class Structure(Case):
    def test_participant_scored_in_two_groups(self):
        for row in fixtures.rows(self.cand, participant=41):
            self.cand['windows'].append(dict(row, group='replay23'))
        result, _ = self.run_audit()
        self.assertEqual(status(result)['disjoint_splits'], 'fail')
        self.assertEqual(result['verdict'], 'fail')

    def test_fit_participant_scored_as_replay(self):
        for row in fixtures.rows(self.cand, participant=23):
            row['participant'] = 7
        result, _ = self.run_audit()
        self.assertEqual(status(result)['disjoint_splits'], 'fail')
        self.assertIn('assigned to fit', details(result, 'disjoint_splits'))
        self.assertEqual(status(result)['over10'], 'not_run')

    def test_candidate_fitted_on_replay_participants(self):
        cand = fixtures.candidate(self.cand, fit_participants=[*LOCK['fit'], 44])
        result, _ = self.run_audit(cand)
        self.assertEqual(status(result)['disjoint_splits'], 'fail')
        self.assertIn('1 fitting participants outside the locked FIT group',
                      details(result, 'disjoint_splits'))

    def test_window_missing_on_one_encode(self):
        self.cand['windows'].remove(fixtures.rows(self.cand, codec='43', participant=50, window=3)[0])
        result, public = self.run_audit()
        self.assertEqual(status(result)['paired_encodes'], 'fail')
        self.assertEqual(status(result)['coverage'], 'not_run')
        self.assertEqual(public['groups'], {})
        self.assertEqual(result['verdict'], 'fail')

    def test_abstentions_cannot_be_dropped(self):
        self.cand['windows'] = [r for r in self.cand['windows'] if r['bpm'] is not None]
        self.assertEqual(status(self.run_audit()[0])['paired_encodes'], 'fail')

    def test_whole_group_missing(self):
        self.cand['windows'] = [r for r in self.cand['windows'] if r['group'] != 'replay49']
        self.assertEqual(status(self.run_audit()[0])['paired_encodes'], 'fail')

    def test_labels_differ_across_encodes(self):
        fixtures.rows(self.cand, codec='28', participant=30, window=2)[0]['label'] += 4
        result, _ = self.run_audit()
        self.assertEqual(status(result)['paired_encodes'], 'fail')
        self.assertIn('labels differ across encodes', details(result, 'paired_encodes'))

    def test_labels_differ_between_models(self):
        for row in fixtures.rows(self.cand, participant=30, window=2):
            row['label'] += 4
        result, _ = self.run_audit()
        self.assertIn('different labels between models', details(result, 'paired_encodes'))

    def test_duplicate_window(self):
        self.cand['windows'].append(dict(self.cand['windows'][0]))
        self.assertEqual(status(self.run_audit()[0])['paired_encodes'], 'fail')

    def test_baseline_that_does_not_reproduce_published_counts(self):
        base = dict(self.base, offline=fixtures.clone(self.base['offline']))
        next(r for r in base['offline']['windows'] if r['bpm'] is None)['bpm'] = 100
        result, _ = self.run_audit(base=base)
        self.assertEqual(status(result)['baseline_replay'], 'fail')
        self.assertEqual(result['verdict'], 'fail')

    def test_alias_from_the_v04_export(self):
        for data in (*self.base.values(), self.cand):
            for row in data['windows']+data['controls']:
                if row['group'] == 'replay49':
                    row['group'] = 'independent'
        self.assertEqual(self.run_audit()[0]['verdict'], 'pass')
        self.setUpClass()


class Refusals(Case):
    def refused(self, text, cand=None, **kw):
        with self.assertRaises(audit.Refusal) as caught:
            self.run_audit(cand, **kw)
        self.assertIn(text, str(caught.exception))

    def test_holdout_participant(self):
        fixtures.rows(self.cand, participant=56)[0]['participant'] = 57
        self.refused('reserved holdout participant')

    def test_holdout_participant_in_a_baseline(self):
        base = dict(self.base, single=fixtures.clone(self.base['single']))
        base['single']['windows'].append(dict(group='replay49', participant=64, window=0,
                                              codec='avi', label=80, bpm=None))
        with self.assertRaises(audit.Refusal):
            self.run_audit(base=base)

    def test_holdout_group_name(self):
        self.cand['windows'][0]['group'] = 'holdout'
        self.refused('outside the locked replay groups')

    def test_reserved_seed(self):
        self.cand['controls'][5]['seed'] = 12000
        self.refused('reserved control seed')

    def test_holdout_in_fitting(self):
        self.refused('holdout', fixtures.candidate(self.cand, fit_participants=[1, 2, 60]))

    def test_no_freeze(self):
        self.refused('freeze record', fixtures.clone(self.cand))

    def test_freeze_against_another_lock(self):
        self.refused('another lock', fixtures.candidate(self.cand, lock='0'*64))

    def test_freeze_fields(self):
        self.refused('40-hex commit', fixtures.candidate(self.cand, commit='main'))
        self.refused('40-hex commit', fixtures.candidate(self.cand, checkpoint_sha256='later'))

    def test_checkpoint_must_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'weights'
            path.write_bytes(b'not the frozen weights')
            self.refused('does not match the frozen digest', checkpoint=path)
            cand = fixtures.candidate(self.cand, checkpoint_sha256=audit.digest(path))
            self.assertEqual(self.run_audit(cand, checkpoint=path)[0]['verdict'], 'pass')

    def test_malformed_rows(self):
        self.cand['windows'][0]['bpm'] = float('nan')
        self.refused('wrong type')
        self.setUp()
        self.cand['windows'][0]['path'] = 'x'
        self.refused('window rows need exactly')
        self.setUp()
        self.cand['controls'][0]['kind'] = 'pink'
        self.refused('outside the lock')

    def test_changed_lock_is_refused(self):
        for name, edit in (('lock.json', lambda s: s.replace('[9, 10]', '[5, 10]')),
                           ('temporal_audit.py', lambda s: s+'\n'),
                           ('pulse_audit.py', lambda s: s.replace('WINDOWS = 8', 'WINDOWS = 7'))):
            with tempfile.TemporaryDirectory() as tmp:
                for item in ('lock.json', 'lock.sha256', 'temporal_audit.py', 'pulse_audit.py'):
                    shutil.copy(HERE/item, tmp)
                self.assertEqual(audit.load_lock(Path(tmp))['id'], LOCK['id'])
                path = Path(tmp)/name
                self.assertNotEqual(edit(path.read_text()), path.read_text())
                path.write_text(edit(path.read_text()))
                with self.assertRaises(audit.Refusal):
                    audit.load_lock(Path(tmp))


class Outputs(Case):
    def test_public_file_has_counts_only(self):
        _, public = self.run_audit()
        text = json.dumps(public)
        for word in ('"participant"', '"label"', '"bpm"', 'people', 'mae', 'detail', 'where'):
            self.assertNotIn(word, text)
        self.assertEqual(public['freeze']['fit_participants'], 28)
        self.assertEqual(set(public['groups']), {'replay23', 'replay41', 'replay49', 'combined'})
        self.assertEqual(len(public['controls']), 3)

    def test_aggregates_mode_agrees_with_windows_mode(self):
        for edit in (lambda c: None, lambda c: c['controls'][0].update(bpm=77),
                     lambda c: self.pick(cand=c).update(bpm=170),
                     lambda c: [r.update(bpm=None) for r in fixtures.rows(c, codec='28')]):
            self.setUp()
            edit(self.cand)
            result, public = self.run_audit()
            again = audit.audit_aggregates(json.loads(json.dumps(public)), LOCK)
            mine, theirs = status(result), status(again)
            for check in audit.CHECKS:
                want = 'not_run' if check in audit.NEEDS_WINDOWS else mine[check]
                self.assertEqual(theirs[check], want, check)
            self.assertEqual(again['verdict'], 'incomplete' if result['verdict'] == 'pass' else 'fail')

    def test_edited_public_counts_are_caught(self):
        _, public = self.run_audit(fixtures.candidate(self.base['single']))
        public = json.loads(json.dumps(public))
        public['groups']['combined']['28']['candidate']['over10'] = 0
        result = audit.audit_aggregates(public, LOCK)
        self.assertEqual(status(result)['aggregate_integrity'], 'fail')
        _, public = self.run_audit(fixtures.candidate(self.base['single']))
        public['by_baseline']['offline']['over10'] = 'pass'
        result = audit.audit_aggregates(public, LOCK)
        self.assertEqual((status(result)['aggregate_integrity'], result['verdict']), ('fail', 'fail'))

    def test_aggregates_mode_refuses_private_or_foreign_files(self):
        result, public = self.run_audit()
        with self.assertRaises(audit.Refusal):
            audit.audit_aggregates(result, LOCK)
        with self.assertRaises(audit.Refusal):
            audit.audit_aggregates(dict(public, lock='0'*64), LOCK)
        with self.assertRaises(audit.Refusal):
            audit.audit_aggregates(self.cand, LOCK)


class CommandLine(Case):
    def call(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = audit.main([str(a) for a in argv])
        return code, json.loads(out.getvalue())

    def write(self, root, **files):
        for name, data in files.items():
            (root/f'{name}.json').write_text(json.dumps(data))
        return [f'--baseline={n}={root}/{n}.json' for n in files if n != 'cand']

    def test_windows_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'.private'/'run'
            root.mkdir(parents=True)
            flags = self.write(root, single=self.base['single'], offline=self.base['offline'],
                               cand=self.cand)
            code, public = self.call('windows', *flags, '--candidate', root/'cand.json', '--out', root)
            self.assertEqual((code, public['verdict']), (0, 'pass'))
            tag = fixtures.CHECKPOINT[:12]
            self.assertEqual(json.loads((root/f'public-{tag}.json').read_text()), public)
            private = json.loads((root/f'report-{tag}.json').read_text())
            self.assertIn('people', private)
            self.assertEqual((root/f'report-{tag}.json').stat().st_mode & 0o077, 0)
            code, again = self.call('aggregates', root/f'public-{tag}.json')
            self.assertEqual((code, again['verdict']), (1, 'incomplete'))

            other = fixtures.candidate(self.base['single'], checkpoint_sha256='d'*64)
            (root/'other.json').write_text(json.dumps(other))
            code, public = self.call('windows', *flags, '--candidate', root/'other.json', '--out', root)
            self.assertEqual((code, public['verdict']), (1, 'fail'))
            self.assertEqual(public['checks']['lock'], dict(status='warn', fail=0, warn=1))
            self.assertEqual(len(json.loads((root/'receipts.json').read_text())), 2)

    def test_refusals_exit_2_and_write_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'.private'
            root.mkdir()
            fixtures.rows(self.cand, participant=49)[0]['participant'] = 60
            flags = self.write(root, single=self.base['single'], offline=self.base['offline'],
                               cand=self.cand)
            code, out = self.call('windows', *flags, '--candidate', root/'cand.json', '--out', root/'x')
            self.assertEqual((code, out['verdict'], out['holdout_eligible']), (2, 'refused', False))
            self.assertFalse((root/'x').exists())
            self.setUp()
            self.write(root, cand=self.cand)
            code, out = self.call('windows', *flags, '--candidate', root/'cand.json',
                                  '--out', Path(tmp)/'shared')
            self.assertEqual(code, 2)
            self.assertIn('.private', out['reason'])

    def test_lock_mode(self):
        code, out = self.call('lock')
        self.assertEqual((code, out['lock']), (0, LOCK['id']))


if __name__ == '__main__':
    unittest.main()
