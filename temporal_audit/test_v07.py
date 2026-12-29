"""v0.7 audit on invented paired rows laid out to the tracked v0.4 development counts."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import development
import temporal_audit as audit
import test_development
import v07

LOCK = v07.load_lock()
BASE = LOCK['base']
START = 'e'*64


def pairs():
    """A v0.7 that copies v0.4 on every attempt and control."""
    folds = {f'fold{k}': dict(checkpoint_sha256=f'{k}'*64, v04_sha256=f'{k+4}'*64,
                              fit_participants=[p for p in BASE['fit'] if p % 4 != k])
             for k in range(4)}
    folds['full'] = dict(checkpoint_sha256='f'*64, v04_sha256=LOCK['v04_full_sha256'],
                         fit_participants=list(BASE['fit']))
    windows = [dict(participant=r['participant'], window=r['window'], codec=r['codec'],
                    label=r['label'], fold=r['group'], usable=True, v04=r['bpm'], v07=r['bpm'])
               for r in test_development.baseline()['windows']]
    for codec, count in LOCK['structural'].items():
        for row in [r for r in windows if r['codec'] == codec and r['v04'] is None][:count]:
            row['usable'] = False
    controls = []
    for kind in BASE['kinds']:
        for seed in development.SEEDS:
            bpm = int(kind) if kind in BASE['positives'] else None
            controls.append(dict(kind=kind, seed=seed, fold='full', v04=bpm, v07=bpm))
    return dict(schema=v07.PAIRS, windows=windows, controls=controls,
                freeze=dict(model='synthetic v0.7 fixture', commit='a'*40, lock=LOCK['id'],
                            start_sha256=START, folds=folds))


def error(row, column='v07'):
    return None if row[column] is None else row[column]-row['label']


def status(report):
    return {k: v['status'] for k, v in report['checks'].items()}


class V07(unittest.TestCase):
    def setUp(self):
        self.data = pairs()
        self.files = {n: m['checkpoint_sha256'] for n, m in self.data['freeze']['folds'].items()}

    def run_audit(self, **kw):
        kw = dict(dict(files=self.files, start=START), **kw)
        return v07.audit_pairs(self.data, LOCK, **kw)

    def rows(self, codec, state):
        test = dict(good=lambda e: e is not None and abs(e) <= 5,
                    bad=lambda e: e is not None and abs(e) > 10, none=lambda e: e is None)[state]
        return [r for r in self.data['windows'] if r['codec'] == codec and r['usable'] and test(error(r))]

    def correct(self):
        for codec in BASE['codecs']:
            for row in self.rows(codec, 'bad'):
                row['v07'] = row['label']

    # ------------------------------------------------------------ lock

    def test_lock_pins_the_evaluator_the_temporal_lock_and_frozen_v04(self):
        names = [line.split()[1] for line in (v07.HERE/'v07.sha256').read_text().splitlines()]
        self.assertLessEqual(set(v07.LOCKED), set(names))
        self.assertEqual(BASE['id'], audit.load_lock()['id'])
        self.assertEqual(LOCK['gates'], dict(fold_leaks=0, repeated_checkpoints=0, structural_outputs=0,
                                             encode_within5_decrease=0, encode_over10_increase=0,
                                             matched_over10_increase=0))
        self.assertEqual(LOCK['opens'], dict(replay=False, holdout=False))
        self.assertEqual(len(BASE['kinds']), 13)
        tracked = (v07.HERE.parent/'pulse'/'v04.sha256').read_text()
        self.assertIn(f'{LOCK["v04_full_sha256"]}  .private/v04/checkpoint/model.safetensors', tracked)
        self.assertEqual(sum(LOCK['structural'].values()), 672-518)
        self.assertIn('518 structurally usable', (v07.HERE.parent/'pulse'/'V04.md').read_text())

    def test_changed_lock_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in v07.HERE.iterdir():
                if path.is_file():
                    (root/path.name).write_bytes(path.read_bytes())
            self.assertEqual(v07.load_lock(root)['id'], LOCK['id'])
            text = (root/'v07-lock.json').read_text().replace('"encode_over10_increase": 0',
                                                              '"encode_over10_increase": 1')
            (root/'v07-lock.json').write_text(text)
            with self.assertRaises(audit.Refusal):
                v07.load_lock(root)

    def test_fixture_is_the_scheduled_development_set(self):
        self.assertEqual((len(self.data['windows']), len(self.data['controls'])), (672, 1300))

    # ------------------------------------------------------------ verdicts

    def test_copy_of_v04_is_no_improvement(self):
        private, public = self.run_audit()
        self.assertEqual((public['verdict'], public['decision']), ('no_improvement', 'stop'))
        for check in v07.CHECKS:
            self.assertEqual(status(public)[check], 'pass', check)
        self.assertEqual(status(public)['baseline_replay'], 'pass')
        self.assertEqual(public['coverage']['avi'],
                         dict(structural=53, new_accepts=0, new_abstentions=0, changed_readings=0))
        self.assertEqual(public['checkpoints'], dict(files_verified=5, files_expected=5,
                                                     start_declared=True, start_verified=True))
        self.assertIs(public['holdout_eligible'], False)
        self.assertIs(public['replay_opened'], False)

    def test_corrected_large_errors_pass_without_opening_anything(self):
        self.correct()
        _, public = self.run_audit()
        self.assertEqual((public['verdict'], public['decision']), ('pass', 'may_propose_replay'))
        self.assertIs(public['holdout_eligible'], False)
        self.assertIs(public['replay_opened'], False)
        self.assertEqual(public['coverage']['28']['changed_readings'], 3)

    def test_independent_accepts_inside_retention_pass(self):
        self.correct()
        usable = [r for r in self.data['windows'] if r['codec'] == 'avi' and r['usable'] and r['v04'] is None]
        for row in usable[:6]:
            row['v07'] = row['label']+1
        for row in self.rows('28', 'good')[:2]:
            row['v07'] = None
        for row in [r for r in self.data['windows'] if r['codec'] == '28' and r['usable']
                    and r['v04'] is None][:2]:
            row['v07'] = row['label']
        _, public = self.run_audit()
        self.assertEqual(public['verdict'], 'pass')
        self.assertEqual(public['coverage']['avi']['new_accepts'], 6)
        self.assertEqual(public['coverage']['28']['new_abstentions'], 2)
        self.assertEqual(status(public)['coverage'], 'pass')

    def test_public_output_has_no_private_fields(self):
        self.correct()
        private, public = self.run_audit()
        text = json.dumps(public)
        for word in ('"participant"', '"label"', '"bpm"', '"people"', '"windows"', '"findings"', '"detail"'):
            self.assertNotIn(word, text)
        self.assertEqual(public['freeze']['folds']['fold0']['fit_participants'], 21)
        self.assertIn('findings', json.dumps(private))

    # ------------------------------------------------------------ yield, coverage, compression

    def test_lost_yield_on_one_encode_fails_even_when_pooled_yield_holds(self):
        self.correct()
        for row in self.rows('28', 'good')[:4]:
            row['v07'] = row['label']+8
        for row in [r for r in self.data['windows'] if r['codec'] == 'avi' and r['usable']
                    and r['v04'] is None][:3]:
            row['v07'] = row['label']
        _, public = self.run_audit()
        self.assertEqual(public['groups']['combined']['28']['candidate']['within5'], 48)
        self.assertEqual(status(public)['encode_yield'], 'fail')
        self.assertEqual(status(public)['all_window_yield'], 'warn')
        self.assertEqual((public['verdict'], public['decision']), ('fail', 'stop'))

    def test_lost_coverage_beyond_retention_fails(self):
        self.correct()
        for row in self.rows('28', 'good')[:6]:
            row['v07'] = None
        _, public = self.run_audit()
        self.assertEqual(status(public)['coverage'], 'fail')
        self.assertEqual(public['verdict'], 'fail')

    def test_crf43_large_error_fails_compression_gate(self):
        for codec in ('avi', '28'):
            for row in self.rows(codec, 'bad'):
                row['v07'] = row['label']
        next(r for r in self.data['windows'] if r['codec'] == '43' and r['usable']
             and r['v04'] is None)['v07'] = 160
        _, public = self.run_audit()
        self.assertEqual(status(public)['over10'], 'warn')
        self.assertEqual(status(public)['improvement'], 'pass')
        self.assertEqual(status(public)['encode_over10'], 'fail')
        self.assertEqual(status(public)['paired_large'], 'warn')
        self.assertEqual(public['verdict'], 'fail')

    # ------------------------------------------------------------ paired large errors

    def test_accurate_reading_turned_large_fails(self):
        self.correct()
        self.rows('avi', 'good')[0]['v07'] += 30
        _, public = self.run_audit()
        self.assertEqual(status(public)['paired_regressions'], 'fail')
        self.assertEqual(public['verdict'], 'fail')

    def test_matched_large_errors_hidden_by_withholding_fail(self):
        # One v0.4 large error on CRF 28 is withheld while a 6-10 BPM reading becomes large.
        self.rows('28', 'bad')[0]['v07'] = None
        mid = next(r for r in self.data['windows'] if r['codec'] == '28' and r['v04'] is not None
                   and 5 < abs(error(r, 'v04')) <= 10)
        mid['v07'] = mid['label']+40
        _, public = self.run_audit()
        cell = public['groups']['combined']['28']
        self.assertEqual((cell['single']['over10'], cell['candidate']['over10']), (3, 3))
        self.assertEqual((cell['vs']['single']['matched_before_over10'],
                          cell['vs']['single']['matched_after_over10']), (2, 3))
        self.assertEqual(status(public)['encode_over10'], 'pass')
        self.assertEqual(status(public)['paired_large'], 'fail')
        self.assertEqual(public['verdict'], 'fail')

    # ------------------------------------------------------------ controls

    def test_every_negative_kind_and_positive_rate_is_gated(self):
        for kind in BASE['kinds']:
            self.setUp()
            self.correct()
            row = next(r for r in self.data['controls'] if r['kind'] == kind)
            row['v07'] = 77 if kind in BASE['negatives'] else None
            _, public = self.run_audit()
            self.assertEqual(status(public)['noise'], 'fail', kind)
            self.assertEqual(public['verdict'], 'fail', kind)

    def test_inexact_positive_control_fails(self):
        self.correct()
        next(r for r in self.data['controls'] if r['kind'] == '90')['v07'] = 91
        self.assertEqual(status(self.run_audit()[1])['noise'], 'fail')

    def test_missing_mixed_noise_controls_fail(self):
        self.correct()
        self.data['controls'] = [r for r in self.data['controls'] if not r['kind'].startswith('mix')]
        _, public = self.run_audit()
        self.assertEqual((status(public)['noise'], status(public)['baseline_controls']), ('fail', 'fail'))

    def test_v04_controls_must_reproduce_tracked_accepts(self):
        next(r for r in self.data['controls'] if r['kind'] == 'white')['v04'] = 80
        self.assertEqual(status(self.run_audit()[1])['baseline_controls'], 'fail')
        self.setUp()
        for row in self.data['controls']:
            row['v04'] = None
        self.assertEqual(status(self.run_audit()[1])['baseline_controls'], 'fail')

    def test_controls_need_the_full_refit_and_unreserved_seeds(self):
        self.data['controls'][0]['fold'] = 'fold0'
        with self.assertRaises(audit.Refusal):
            self.run_audit()
        self.setUp()
        self.data['controls'][0]['seed'] = 12000
        with self.assertRaises(audit.Refusal):
            self.run_audit()

    # ------------------------------------------------------------ matched rows

    def test_v04_must_reproduce_tracked_counts(self):
        next(r for r in self.data['windows'] if r['usable'] and r['v04'] is None)['v04'] = 100
        self.assertEqual(status(self.run_audit()[1])['baseline_replay'], 'fail')

    def test_structural_failures_are_counted_and_carry_no_reading(self):
        row = next(r for r in self.data['windows'] if not r['usable'])
        row['v07'] = row['label']
        self.assertEqual(status(self.run_audit()[1])['matched_rows'], 'fail')
        self.setUp()
        next(r for r in self.data['windows'] if not r['usable'])['usable'] = True
        self.assertEqual(status(self.run_audit()[1])['matched_rows'], 'fail')

    def test_missing_or_repeated_attempt_leaves_paired_checks_unrun(self):
        self.correct()
        self.data['windows'].pop()
        _, public = self.run_audit()
        self.assertEqual(status(public)['paired_encodes'], 'fail')
        for check in v07.NEEDS_PAIRING:
            self.assertEqual(status(public)[check], 'not_run')
        self.assertEqual(public['verdict'], 'fail')

    def test_labels_must_agree_across_encodes(self):
        self.data['windows'][0]['label'] += 4
        self.assertEqual(status(self.run_audit()[1])['paired_encodes'], 'fail')

    # ------------------------------------------------------------ fold provenance

    def test_window_scored_by_another_fold_fails(self):
        for row in self.data['windows']:
            if row['participant'] == 8:
                row['fold'] = 'fold1'
        self.assertEqual(status(self.run_audit()[1])['fold_provenance'], 'fail')

    def test_held_out_participant_in_fit_list_fails(self):
        self.data['freeze']['folds']['fold0']['fit_participants'].append(8)
        self.assertEqual(status(self.run_audit()[1])['fold_provenance'], 'fail')

    def test_fold_sharing_a_checkpoint_with_the_full_refit_leaks(self):
        for key in ('checkpoint_sha256', 'v04_sha256'):
            self.setUp()
            folds = self.data['freeze']['folds']
            folds['fold2'][key] = folds['full'][key]
            _, public = self.run_audit(files=None)
            self.assertEqual(status(public)['fold_provenance'], 'fail', key)
            self.assertEqual(status(public)['checkpoint_provenance'], 'fail', key)

    def test_fit_outside_fit_group_fails_and_holdout_or_replay_is_refused(self):
        self.data['freeze']['folds']['fold0']['fit_participants'].append(23)
        self.assertEqual(status(self.run_audit()[1])['fold_provenance'], 'fail')
        self.data['freeze']['folds']['fold0']['fit_participants'].append(57)
        with self.assertRaises(audit.Refusal):
            self.run_audit()
        for rank in (23, 41, 49, 57, 64, 3, 5):
            self.setUp()
            self.data['windows'][0]['participant'] = rank
            with self.assertRaises(audit.Refusal):
                self.run_audit()

    def test_full_refit_must_list_every_fit_participant(self):
        self.data['freeze']['folds']['full']['fit_participants'].pop()
        self.assertEqual(status(self.run_audit()[1])['fold_provenance'], 'fail')

    # ------------------------------------------------------------ checkpoint provenance

    def test_full_v04_must_be_the_frozen_checkpoint(self):
        self.data['freeze']['folds']['full']['v04_sha256'] = 'd'*64
        _, public = self.run_audit()
        self.assertEqual(status(public)['checkpoint_provenance'], 'fail')
        self.assertEqual(public['verdict'], 'fail')

    def test_checkpoint_file_differing_from_declaration_fails(self):
        self.correct()
        self.files['fold3'] = 'b'*64
        _, public = self.run_audit()
        self.assertEqual(status(public)['checkpoint_provenance'], 'fail')
        self.assertEqual(public['checkpoints']['files_verified'], 4)

    def test_unverified_checkpoints_and_start_warn(self):
        self.correct()
        _, public = self.run_audit(files={'full': 'f'*64}, start=None)
        self.assertEqual(status(public)['checkpoint_provenance'], 'warn')
        self.assertEqual(public['checks']['checkpoint_provenance']['warn'], 2)
        self.assertEqual(public['verdict'], 'pass')
        self.assertEqual(public['checkpoints'], dict(files_verified=1, files_expected=5,
                                                     start_declared=True, start_verified=False))

    def test_start_checkpoint_must_match_the_originating_run(self):
        self.assertEqual(status(self.run_audit(start='9'*64)[1])['checkpoint_provenance'], 'fail')
        self.data['freeze']['folds']['fold1']['checkpoint_sha256'] = START
        self.files['fold1'] = START
        self.assertEqual(status(self.run_audit()[1])['checkpoint_provenance'], 'fail')

    # ------------------------------------------------------------ admission

    def test_schema_lock_and_extra_columns_are_refused(self):
        def refused(change):
            self.setUp()
            change(self.data)
            with self.assertRaises(audit.Refusal):
                self.run_audit()
        refused(lambda d: d.update(schema='hybrid-pairs/1'))
        refused(lambda d: d['freeze'].update(lock='0'*64))
        refused(lambda d: d['freeze'].update(lock=BASE['id']))
        refused(lambda d: d['freeze'].pop('start_sha256'))
        refused(lambda d: d['freeze'].update(start_sha256='xyz'))
        refused(lambda d: d['freeze']['folds'].pop('full'))
        refused(lambda d: d['freeze']['folds']['fold0'].pop('v04_sha256'))
        refused(lambda d: d['windows'][0].update(features=[1, 2]))
        refused(lambda d: d['windows'][0].pop('usable'))
        refused(lambda d: d['windows'][0].update(v07='96'))
        refused(lambda d: d['windows'][0].update(v07=float('nan')))
        refused(lambda d: d['controls'][0].update(kind='sine'))
        refused(lambda d: d.update(people=[]))
        with self.assertRaises(audit.Refusal):
            v07.audit_pairs(self.data, LOCK, files={'fold9': 'a'*64})

    # ------------------------------------------------------------ command line

    def cli(self, *argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = v07.main(list(argv))
        return code, json.loads(buffer.getvalue())

    def test_lock_mode_prints_the_id(self):
        code, out = self.cli('lock')
        self.assertEqual((code, out['lock'], out['pairs_schema']), (0, LOCK['id'], v07.PAIRS))
        self.assertEqual(out['gates']['negative_accepts'], 0)

    def test_pairs_mode_hashes_files_writes_private_reports_and_logs_candidates(self):
        self.correct()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'.private'
            root.mkdir()
            args = []
            for name, model in self.data['freeze']['folds'].items():
                (root/f'{name}.npz').write_bytes(name.encode())
                model['checkpoint_sha256'] = hashlib.sha256(name.encode()).hexdigest()
                args += ['--checkpoint', f'{name}={root/name}.npz']
            (root/'pairs.json').write_text(json.dumps(self.data))
            run = lambda: self.cli('pairs', str(root/'pairs.json'), *args, '--start-sha256', START,
                                   '--out', str(root/'audit'))
            code, out = run()
            self.assertEqual((code, out['verdict'], out['checks']['lock']['status']), (0, 'pass', 'pass'))
            self.assertEqual(out['checkpoints']['files_verified'], 5)
            name = v07.tag(self.data['freeze'])
            self.assertEqual({p.name for p in (root/'audit').iterdir()},
                             {f'report-{name}.json', f'public-{name}.json', 'receipts.json'})
            self.assertEqual((root/'audit'/f'report-{name}.json').stat().st_mode & 0o077, 0)
            # The same outputs from another start are the same candidate.
            code, out = run()
            self.assertEqual((code, out['checks']['lock']['status']), (0, 'pass'))
            # Different outputs under the same lock are a later selection on these participants.
            self.rows('avi', 'good')[0]['v07'] += 1
            (root/'pairs.json').write_text(json.dumps(self.data))
            code, out = run()
            self.assertEqual((out['checks']['lock']['status'], out['earlier_candidates']), ('warn', 1))
            (root/'fold0.npz').write_bytes(b'changed')
            code, out = run()
            self.assertEqual((code, out['checks']['checkpoint_provenance']['status']), (1, 'fail'))

    def test_output_outside_private_and_unreadable_input_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'pairs.json'
            path.write_text(json.dumps(self.data))
            code, out = self.cli('pairs', str(path), '--out', str(Path(tmp)/'audit'))
            self.assertEqual((code, out['verdict']), (2, 'refused'))
            self.assertFalse((Path(tmp)/'audit').exists())
            path.write_text('{')
            code, out = self.cli('pairs', str(path), '--out', str(Path(tmp)/'.private'/'audit'))
            self.assertEqual((code, out['verdict']), (2, 'refused'))
            code, out = self.cli('pairs', str(path), '--checkpoint', f'full={tmp}/none.npz',
                                 '--out', str(Path(tmp)/'.private'/'audit'))
            self.assertEqual((code, out['verdict']), (2, 'refused'))


class Recorded(unittest.TestCase):
    """The tracked counts of the scored v0.7 runs follow from the locked gates."""

    def setUp(self):
        self.record = json.loads((v07.HERE/'v07-report.json').read_text())

    def test_record_has_counts_only(self):
        text = json.dumps(self.record)
        for word in ('"participant"', '"label"', '"bpm"', '"people"', '"windows"', '"findings"',
                     '"detail"', '"v07"', '.private'):
            self.assertNotIn(word, text)

    def test_both_runs_fail_under_this_lock_and_open_nothing(self):
        self.assertEqual(self.record['lock'], LOCK['id'])
        self.assertEqual(set(self.record['runs']), {'v07-cpu', 'v07-gpu'})
        for run in self.record['runs'].values():
            self.assertEqual((run['lock'], run['freeze']['lock'], run['base_lock']),
                             (LOCK['id'], LOCK['id'], BASE['id']))
            self.assertEqual((run['verdict'], run['decision']), ('fail', 'stop'))
            self.assertIs(run['holdout_eligible'], False)
            self.assertIs(run['replay_opened'], False)
            self.assertEqual(run['checkpoints'], dict(files_verified=5, files_expected=5,
                                                      start_declared=True, start_verified=True))
            self.assertEqual(run['freeze']['folds']['full']['v04_sha256'], LOCK['v04_full_sha256'])

    def test_runs_differ_only_in_their_freeze(self):
        cpu, gpu = (self.record['runs'][k] for k in ('v07-cpu', 'v07-gpu'))
        self.assertEqual({k for k in cpu if cpu[k] != gpu[k]}, {'freeze'})
        self.assertNotEqual(cpu['freeze']['start_sha256'], gpu['freeze']['start_sha256'])

    def test_statuses_follow_from_the_recorded_counts(self):
        cfg = development.config(BASE)
        for run in self.record['runs'].values():
            groups, controls = run['groups'], run['controls']
            self.assertEqual(audit.check_tables(groups, controls, cfg, ['single']), [])
            found = audit.gates(groups, cfg, 'single') + audit.check_noise(controls, cfg)
            found += v07.check_encodes(groups, LOCK)
            for check in (*audit.PER_BASELINE, 'noise', *v07.NEEDS_PAIRING):
                rows = [f for f in found if f['check'] == check]
                want = ('fail' if any(f['level'] == 'fail' for f in rows) else
                        'warn' if any(f['level'] == 'warn' for f in rows) else 'pass')
                if check == 'paired_regressions':
                    self.assertEqual(run['checks'][check]['status'], 'fail')
                    self.assertEqual(want, 'fail')
                else:
                    self.assertEqual(run['checks'][check]['status'], want, check)
            frozen = development.published()
            for codec, want in frozen['groups'].items():
                self.assertEqual(groups['combined'][codec]['single'], want)
            pooled = [sum(groups['combined'][c]['candidate'][k] for c in BASE['codecs'])
                      for k in ('accepted', 'within5', 'over10')]
            self.assertEqual(pooled, [145, 128, 11])
            negatives = sum(controls['0'][k]['candidate']['accepted'] for k in BASE['negatives'])
            positives = sum(controls['0'][k]['candidate']['failures'] for k in BASE['positives'])
            self.assertEqual((negatives, positives), (46, 0))


if __name__ == '__main__':
    unittest.main()
