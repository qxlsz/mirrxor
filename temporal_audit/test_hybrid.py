"""Hybrid v0.5 audit on invented paired rows laid out to the tracked v0.4 development counts."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import development
import fixtures
import hybrid
import temporal_audit as audit
import test_development

LOCK = hybrid.load_lock()
BASE = LOCK['base']


def pairs():
    """A hybrid that copies v0.4 on every attempt and control."""
    folds = {f'fold{k}': dict(checkpoint_sha256=f'{k}'*64,
                              fit_participants=[p for p in BASE['fit'] if p % 4 != k])
             for k in range(4)}
    folds['full'] = dict(checkpoint_sha256='f'*64, fit_participants=list(BASE['fit']))
    windows = [dict(participant=r['participant'], window=r['window'], codec=r['codec'],
                    label=r['label'], fold=r['group'], v04=r['bpm'], hybrid=r['bpm'])
               for r in test_development.baseline()['windows']]
    controls = []
    for kind in BASE['kinds']:
        for seed in development.SEEDS:
            bpm = int(kind) if kind in BASE['positives'] else None
            controls.append(dict(kind=kind, seed=seed, fold='full', v04=bpm, hybrid=bpm))
    return dict(schema=hybrid.PAIRS, windows=windows, controls=controls,
                freeze=dict(model='synthetic hybrid fixture', commit='a'*40, lock=LOCK['id'], folds=folds))


def error(row, column='hybrid'):
    return None if row[column] is None else row[column]-row['label']


def status(report):
    return {k: v['status'] for k, v in report['checks'].items()}


class Hybrid(unittest.TestCase):
    def setUp(self):
        self.data = pairs()

    def run_audit(self):
        return hybrid.audit_pairs(self.data, LOCK)

    def rows(self, codec, state):
        test = dict(good=lambda e: e is not None and abs(e) <= 5,
                    bad=lambda e: e is not None and abs(e) > 10, none=lambda e: e is None)[state]
        return [r for r in self.data['windows'] if r['codec'] == codec and test(error(r))]

    def test_lock_pins_the_evaluator_and_the_temporal_lock(self):
        names = [line.split()[1] for line in (hybrid.HERE/'hybrid.sha256').read_text().splitlines()]
        self.assertLessEqual(set(hybrid.LOCKED), set(names))
        self.assertEqual(BASE['id'], audit.load_lock()['id'])
        self.assertEqual(LOCK['gates'], dict(new_accepts=0, new_abstentions=0, fold_leaks=0,
                                             encode_within5_decrease=0, encode_over10_increase=0))
        self.assertEqual(len(BASE['kinds']), 13)

    def test_fixture_is_the_scheduled_development_set(self):
        self.assertEqual((len(self.data['windows']), len(self.data['controls'])), (672, 1300))

    def test_copy_of_v04_is_no_improvement(self):
        private, public = self.run_audit()
        self.assertEqual((public['verdict'], public['decision']), ('no_improvement', 'stop'))
        for check in hybrid.CHECKS:
            self.assertEqual(status(public)[check], 'pass', check)
        self.assertEqual(status(public)['baseline_replay'], 'pass')
        self.assertEqual(public['coverage']['avi'],
                         dict(new_accepts=0, new_abstentions=0, changed_readings=0))
        self.assertIs(public['holdout_eligible'], False)
        self.assertIs(public['replay_opened'], False)

    def test_corrected_large_errors_pass_without_opening_anything(self):
        for codec in BASE['codecs']:
            for row in self.rows(codec, 'bad'):
                row['hybrid'] = row['label']
        _, public = self.run_audit()
        self.assertEqual((public['verdict'], public['decision']), ('pass', 'may_propose_replay'))
        self.assertIs(public['holdout_eligible'], False)
        self.assertIs(public['replay_opened'], False)
        self.assertEqual(public['coverage']['28']['changed_readings'], 3)

    def test_public_output_has_no_private_fields(self):
        private, public = self.run_audit()
        text = json.dumps(public)
        for word in ('"participant"', '"label"', '"bpm"', '"people"', '"hybrid"', '"v04"'):
            self.assertNotIn(word, text)
        self.assertEqual(public['freeze']['folds']['fold0']['fit_participants'], 21)
        self.assertIn('people', private)

    def test_new_accept_fails_fixed_coverage(self):
        row = self.rows('avi', 'none')[0]
        row['hybrid'] = row['label']
        _, public = self.run_audit()
        self.assertEqual((status(public)['fixed_coverage'], public['verdict']), ('fail', 'fail'))
        self.assertEqual(public['coverage']['avi']['new_accepts'], 1)

    def test_withheld_error_fails_fixed_coverage(self):
        for row in self.rows('28', 'bad'):
            row['hybrid'] = None
        _, public = self.run_audit()
        self.assertEqual(status(public)['fixed_coverage'], 'fail')
        self.assertEqual(public['coverage']['28']['new_abstentions'], 3)
        self.assertEqual(public['verdict'], 'fail')

    def test_held_out_participant_in_fit_list_fails(self):
        self.data['freeze']['folds']['fold1']['fit_participants'].append(9)
        _, public = self.run_audit()
        self.assertEqual((status(public)['fold_exclusion'], public['verdict']), ('fail', 'fail'))

    def test_window_scored_by_another_fold_fails(self):
        for row in self.data['windows']:
            if row['participant'] == 8:
                row['fold'] = 'fold1'
        private, public = self.run_audit()
        self.assertEqual(status(public)['fold_exclusion'], 'fail')
        self.assertEqual(status(public)['disjoint_splits'], 'fail')

    def test_window_scored_by_the_full_refit_fails(self):
        self.data['windows'][0]['fold'] = 'full'
        self.assertEqual(status(self.run_audit()[1])['fold_exclusion'], 'fail')

    def test_shared_checkpoint_carries_the_other_fit_list(self):
        folds = self.data['freeze']['folds']
        folds['fold2']['checkpoint_sha256'] = folds['full']['checkpoint_sha256']
        self.assertEqual(status(self.run_audit()[1])['fold_exclusion'], 'fail')

    def test_fit_outside_the_development_group_fails(self):
        self.data['freeze']['folds']['fold0']['fit_participants'].append(23)
        self.assertEqual(status(self.run_audit()[1])['fold_exclusion'], 'fail')

    def test_short_fit_list_warns(self):
        self.data['freeze']['folds']['fold0']['fit_participants'].pop()
        self.assertEqual(status(self.run_audit()[1])['fold_exclusion'], 'warn')

    def test_every_noise_kind_is_required(self):
        self.data['controls'] = [r for r in self.data['controls'] if not r['kind'].startswith('mix')]
        _, public = self.run_audit()
        self.assertEqual((status(public)['noise'], public['verdict']), ('fail', 'fail'))

    def test_one_false_accept_on_any_negative_fails(self):
        for kind in BASE['negatives']:
            self.setUp()
            next(r for r in self.data['controls'] if r['kind'] == kind)['hybrid'] = 77
            self.assertEqual(status(self.run_audit()[1])['noise'], 'fail', kind)

    def test_missed_or_inexact_positive_fails(self):
        for value in (None, 91):
            self.setUp()
            next(r for r in self.data['controls'] if r['kind'] == '90')['hybrid'] = value
            self.assertEqual(status(self.run_audit()[1])['noise'], 'fail')

    def test_v04_controls_must_reproduce_tracked_accepts(self):
        next(r for r in self.data['controls'] if r['kind'] == 'white')['v04'] = 80
        self.assertEqual(status(self.run_audit()[1])['baseline_controls'], 'fail')

    def test_absent_v04_controls_warn(self):
        for row in self.data['controls']:
            row['v04'] = None
        self.assertEqual(status(self.run_audit()[1])['baseline_controls'], 'warn')

    def test_yield_loss_on_one_encode_fails_inside_the_pooled_bound(self):
        row = self.rows('43', 'good')[0]
        row['hybrid'] = row['label']+7
        _, public = self.run_audit()
        self.assertEqual(status(public)['encode_yield'], 'fail')
        self.assertNotEqual(status(public)['all_window_yield'], 'fail')
        self.assertEqual(public['verdict'], 'fail')

    def test_rise_on_one_encode_fails_when_the_pooled_count_falls(self):
        for row in self.rows('28', 'bad'):
            row['hybrid'] = row['label']
        row = next(r for r in self.data['windows'] if r['codec'] == '43' and error(r) == 7)
        row['hybrid'] = row['label']+12
        _, public = self.run_audit()
        self.assertEqual((status(public)['over10'], status(public)['improvement']), ('warn', 'pass'))
        self.assertEqual((status(public)['encode_over10'], public['verdict']), ('fail', 'fail'))

    def test_accurate_reading_turned_large_error_fails(self):
        row = self.rows('avi', 'good')[0]
        row['hybrid'] = row['label']+20
        self.assertEqual(status(self.run_audit()[1])['paired_regressions'], 'fail')

    def test_v04_column_must_reproduce_tracked_counts(self):
        row = self.rows('avi', 'good')[0]
        row['v04'] = row['hybrid'] = row['label']+8
        self.assertEqual(status(self.run_audit()[1])['baseline_replay'], 'fail')

    def test_missing_attempt_leaves_encode_checks_not_run(self):
        self.data['windows'].pop()
        _, public = self.run_audit()
        self.assertEqual(status(public)['paired_encodes'], 'fail')
        self.assertEqual(status(public)['encode_yield'], 'not_run')
        self.assertEqual(public['verdict'], 'fail')

    def test_labels_must_agree_across_encodes(self):
        self.data['windows'][0]['label'] += 1
        self.assertEqual(status(self.run_audit()[1])['paired_encodes'], 'fail')

    def test_temporal_column_is_described_not_gated(self):
        for row in self.data['windows']:
            row['temporal'] = row['label']+30
        _, public = self.run_audit()
        self.assertEqual(public['temporal_alone']['avi']['over10'], 224)
        self.assertEqual(public['verdict'], 'no_improvement')

    def test_refusals(self):
        def reserved_rank(d): d['windows'][0]['participant'] = 57
        def replay_rank(d): d['windows'][0]['participant'] = 23
        def pilot_rank(d): d['windows'][0]['participant'] = 3
        def reserved_seed(d): d['controls'][0]['seed'] = 12000
        def reserved_fit(d): d['freeze']['folds']['full']['fit_participants'].append(60)
        def other_lock(d): d['freeze']['lock'] = BASE['id']
        def raw_field(d): d['windows'][0]['rgb'] = [1, 2, 3]
        def extra_section(d): d['features'] = []
        def fold_control(d): d['controls'][0]['fold'] = 'fold0'
        def unknown_kind(d): d['controls'][0]['kind'] = 'pink'
        def missing_model(d): del d['freeze']['folds']['full']
        def short_digest(d): d['freeze']['folds']['fold0']['checkpoint_sha256'] = 'abc'
        def nan(d): d['windows'][0]['hybrid'] = float('nan')
        def old_schema(d): d['schema'] = 'hybrid-pairs/0'
        for change in (reserved_rank, replay_rank, pilot_rank, reserved_seed, reserved_fit, other_lock,
                       raw_field, extra_section, fold_control, unknown_kind, missing_model,
                       short_digest, nan, old_schema):
            self.setUp()
            change(self.data)
            with self.assertRaises(audit.Refusal, msg=change.__name__):
                self.run_audit()

    def cli(self, *argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = hybrid.main(list(argv))
        return code, json.loads(buffer.getvalue())

    def test_cli_lock(self):
        code, out = self.cli('lock')
        self.assertEqual((code, out['lock'], out['base_lock']), (0, LOCK['id'], BASE['id']))
        self.assertEqual(out['gates']['negative_accepts'], 0)

    def test_cli_writes_private_files_and_logs_later_candidates(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/'.private'/'pairs.json'
            source.parent.mkdir()
            source.write_text(json.dumps(self.data))
            code, out = self.cli('pairs', str(source), '--out', folder)
            self.assertEqual((code, out['verdict']), (2, 'refused'))
            target = source.parent/'audit'
            code, out = self.cli('pairs', str(source), '--out', str(target))
            self.assertEqual((code, out['verdict'], status(out)['lock']), (1, 'no_improvement', 'pass'))
            name = hybrid.tag(self.data['freeze'])
            self.assertEqual({p.name for p in target.iterdir()},
                             {f'report-{name}.json', f'public-{name}.json', 'receipts.json'})
            self.assertEqual((target/f'report-{name}.json').stat().st_mode & 0o077, 0)
            # A second candidate on the same participants is selection and is flagged.
            self.data['freeze']['folds']['fold0']['checkpoint_sha256'] = 'e'*64
            for codec in BASE['codecs']:
                for row in self.rows(codec, 'bad'):
                    row['hybrid'] = row['label']
            source.write_text(json.dumps(self.data))
            code, out = self.cli('pairs', str(source), '--out', str(target))
            self.assertEqual((code, out['verdict'], status(out)['lock']), (0, 'pass', 'warn'))
            self.assertEqual(out['earlier_candidates'], 1)


if __name__ == '__main__':
    unittest.main()


class Recorded(unittest.TestCase):
    """The tracked counts of the two scored candidates. No private file is read."""
    def setUp(self):
        self.text = (hybrid.HERE/'hybrid-report.json').read_text()
        self.report = json.loads(self.text)

    def test_recorded_under_this_lock_and_closed(self):
        self.assertEqual((self.report['lock'], self.report['base_lock']), (LOCK['id'], BASE['id']))
        self.assertEqual(self.report['decision'], 'stop')
        self.assertIs(self.report['holdout_eligible'], False)
        self.assertIs(self.report['replay_opened'], False)
        for word in ('"participant"', '"label"', '"bpm"', '"people"', '"fold0":{"avi"'):
            self.assertNotIn(word, self.text)

    def test_both_candidates_fail_and_the_second_is_flagged(self):
        first, second = self.report['candidates']
        self.assertEqual([c['verdict'] for c in (first, second)], ['fail', 'fail'])
        self.assertEqual((first['earlier_candidates'], second['earlier_candidates']), (0, 1))
        self.assertEqual(second['checks']['lock']['status'], 'warn')
        for c in (first, second):
            self.assertEqual(c['freeze']['lock'], LOCK['id'])
            for check in ('fixed_coverage', 'fold_exclusion', 'noise', 'baseline_replay'):
                self.assertEqual(c['checks'][check]['status'], 'pass')
            self.assertEqual(c['checks']['improvement']['status'], 'fail')
            self.assertEqual(c['checks']['paired_regressions']['status'], 'fail')

    def test_recorded_counts_obey_the_locked_gates(self):
        frozen = development.published()
        for c in self.report['candidates']:
            before = after = 0
            for codec, cell in c['combined'].items():
                self.assertEqual(cell['single'], frozen['groups'][codec])
                self.assertEqual(cell['candidate']['accepted'], cell['single']['accepted'])
                before += cell['single']['over10']
                after += cell['candidate']['over10']
            self.assertGreaterEqual(after, before)
            self.assertEqual(hybrid.audit.check_noise(c['controls'], development.config(BASE)), [])
