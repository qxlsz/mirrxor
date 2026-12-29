"""Tests for the isolated experimental prospective participant coverage audit on synthetic rows."""
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest

import coverage_audit as ca
import development
import temporal_audit as audit
import v07

HERE = Path(__file__).resolve().parent
V07_LOCK = v07.load_lock()
BASE_LOCK = V07_LOCK['base']
START = 'e' * 64


def _to_v07_pairs(matched):
    """Wrap synthetic matched rows into a valid v07-pairs/1 payload for read-only cross-checks."""
    folds = {
        f'fold{k}': dict(
            checkpoint_sha256=f'{k}' * 64,
            v04_sha256=f'{k + 4}' * 64,
            fit_participants=[p for p in BASE_LOCK['fit'] if p % 4 != k],
        )
        for k in range(4)
    }
    folds['full'] = dict(
        checkpoint_sha256='f' * 64,
        v04_sha256=V07_LOCK['v04_full_sha256'],
        fit_participants=list(BASE_LOCK['fit']),
    )
    windows = [
        dict(
            participant=r['participant'],
            window=r['window'],
            codec=r['codec'],
            label=r['label'],
            fold=r['fold'],
            usable=r['usable'],
            v04=r['v04'],
            v07=r['v07'],
        )
        for r in matched['windows']
    ]
    controls = [
        dict(
            kind=kind,
            seed=seed,
            fold='full',
            v04=int(kind) if kind in BASE_LOCK['positives'] else None,
            v07=int(kind) if kind in BASE_LOCK['positives'] else None,
        )
        for kind in BASE_LOCK['kinds']
        for seed in development.SEEDS
    ]
    return dict(
        schema=v07.PAIRS,
        freeze=dict(
            model='synthetic coverage counterexample',
            commit='a' * 40,
            lock=V07_LOCK['id'],
            start_sha256=START,
            folds=folds,
        ),
        windows=windows,
        controls=controls,
    )


def _assert_status_only_public(test_case, public, expected_status):
    test_case.assertEqual(set(public), ca.PUBLIC_KEYS)
    test_case.assertEqual(public['schema'], ca.SCHEMA)
    test_case.assertEqual(public['review_status'], expected_status)
    test_case.assertIn(public['review_status'], ca.PUBLIC_REVIEW_STATUSES)
    test_case.assertNotIn(public['review_status'], ('pass', 'approved', 'eligible', 'ok'))
    test_case.assertIs(public['automatic_approval'], False)
    test_case.assertIs(public['guard_active'], False)
    test_case.assertIs(public['prospective_only'], True)
    test_case.assertIs(public['holdout_eligible'], False)
    test_case.assertIs(public['replay_opened'], False)
    test_case.assertFalse(set(ca._walk_keys(public)) & ca.PRIVATE_KEYS)


class CoverageCounterexample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = ca.build_synthetic_scenarios()

    def test_reproduces_8_of_28_losing_all_readings_at_unchanged_pooled_counts(self):
        data = self.scenarios['unchanged_pooled_8_of_28_lost']
        private, public = ca.audit_matched_rows(data)
        raw = private['raw_summary']['overall']
        flags = private['flag_details']

        # Exact unchanged pooled counts matching tracked single-window v0.4 FIT development.
        self.assertEqual(
            raw['attempt_counts']['baseline'],
            dict(total=672, accepted=158, abstained=514, within5=145, over10=6, structural=154),
        )
        self.assertEqual(raw['attempt_counts']['candidate'], raw['attempt_counts']['baseline'])
        for codec, want in ca.V04_FIT_COUNTS.items():
            bc = private['raw_summary']['by_codec'][codec]['attempt_counts']['baseline']
            cc = private['raw_summary']['by_codec'][codec]['attempt_counts']['candidate']
            self.assertEqual(bc['accepted'], want['accepted'])
            self.assertEqual(bc['within5'], want['within5'])
            self.assertEqual(bc['over10'], want['over10'])
            self.assertEqual(cc, bc)

        # Equal-window macro coverage equals pooled window coverage identically (both blind).
        self.assertEqual(raw['pooled_window_coverage'], raw['macro_window_coverage'])
        self.assertEqual(raw['pooled_window_coverage']['baseline'], raw['pooled_window_coverage']['candidate'])

        # Yet 8 of 28 participants lost ALL readings across every encode.
        self.assertEqual(raw['total_participants'], 28)
        self.assertEqual(raw['baseline_covered'], 28)
        self.assertEqual(raw['candidate_covered'], 20)
        self.assertEqual(raw['lost_all'], 8)
        self.assertEqual(raw['harmful_lost_all'], 8)
        self.assertEqual(len(private['private_detail']['overall']['dropped_participants']), 8)
        self.assertGreater(raw['within5_movement']['better'], raw['within5_movement']['worse'])

        # Cross-check against unmodified locked v07.py: every gate except improvement passes.
        pairs = _to_v07_pairs(data)
        files = {n: m['checkpoint_sha256'] for n, m in pairs['freeze']['folds'].items()}
        _, v07_pub = v07.audit_pairs(pairs, V07_LOCK, files=files, start=START)
        self.assertEqual(v07_pub['verdict'], 'no_improvement')
        self.assertEqual(v07_pub['checks']['coverage']['status'], 'pass')
        self.assertEqual(v07_pub['checks']['all_window_yield']['status'], 'pass')
        self.assertEqual(v07_pub['checks']['paired_regressions']['status'], 'pass')

        # Public output is status-only; detailed diagnostics stay strictly in private report.
        _assert_status_only_public(self, public, 'review_required')
        self.assertEqual(flags['pooled_only']['status'], 'pass')
        self.assertEqual(flags['net_people_half']['status'], 'review')
        self.assertEqual(flags['within5_sign_test']['status'], 'pass')
        self.assertEqual(flags['prospective_coverage_guard']['status'], 'fail')
        self.assertIn('overall_gross_dropout_fail', flags['prospective_coverage_guard']['trigger_codes'])

    def test_promoted_8_of_28_dropout_passes_locked_v07_but_flags_review(self):
        data = self.scenarios['promoted_pooled_8_of_28_lost']
        pairs = _to_v07_pairs(data)
        files = {n: m['checkpoint_sha256'] for n, m in pairs['freeze']['folds'].items()}
        _, v07_pub = v07.audit_pairs(pairs, V07_LOCK, files=files, start=START)

        self.assertEqual(v07_pub['verdict'], 'pass')
        self.assertEqual(v07_pub['decision'], 'may_propose_replay')
        self.assertEqual(v07_pub['checks']['paired_regressions']['status'], 'pass')

        private, public = ca.audit_matched_rows(data)
        self.assertEqual(private['raw_summary']['overall']['lost_all'], 8)
        _assert_status_only_public(self, public, 'review_required')
        self.assertEqual(private['flag_details']['pooled_only']['status'], 'pass')
        self.assertEqual(private['flag_details']['within5_sign_test']['status'], 'pass')
        self.assertEqual(private['flag_details']['prospective_coverage_guard']['status'], 'fail')


class ScenariosAndPrivateDiagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = ca.build_synthetic_scenarios()

    def test_swap_churn_defeats_net_people_and_concentration_in_private_diagnostics(self):
        private, public = ca.audit_matched_rows(self.scenarios['swap_churn_8_of_28'])
        raw = private['raw_summary']['overall']
        self.assertEqual((raw['baseline_covered'], raw['candidate_covered']), (20, 20))
        self.assertEqual((raw['lost_all'], raw['gained_from_zero']), (8, 8))
        self.assertEqual(raw['effective_participants']['baseline'], raw['effective_participants']['candidate'])

        flags = {k: v['status'] for k, v in private['flag_details'].items()}
        self.assertEqual(flags['pooled_only'], 'pass')
        self.assertEqual(flags['net_people_half'], 'pass')
        self.assertEqual(flags['within5_sign_test'], 'pass')
        self.assertEqual(flags['effective_coverage_concentration'], 'pass')
        self.assertEqual(flags['prospective_coverage_guard'], 'fail')
        _assert_status_only_public(self, public, 'review_required')

    def test_per_encode_loss_caught_even_when_overall_participant_coverage_is_full(self):
        private, public = ca.audit_matched_rows(self.scenarios['per_encode_loss_crf28'])
        raw = private['raw_summary']
        self.assertEqual((raw['overall']['baseline_covered'], raw['overall']['candidate_covered']), (28, 28))
        self.assertEqual(raw['overall']['lost_all'], 0)
        self.assertEqual(raw['by_codec']['avi']['lost_all'], 0)
        self.assertEqual(raw['by_codec']['28']['lost_all'], 8)

        guard = private['flag_details']['prospective_coverage_guard']
        self.assertEqual(guard['status'], 'fail')
        self.assertIn('codec_28_gross_dropout_fail', guard['trigger_codes'])
        self.assertNotIn('overall_gross_dropout_fail', guard['trigger_codes'])
        _assert_status_only_public(self, public, 'review_required')

    def test_subgroup_collapse_escalated_solely_by_subgroup_floor(self):
        private, public = ca.audit_matched_rows(self.scenarios['subgroup_collapse'])
        raw = private['raw_summary']
        self.assertEqual((raw['overall']['baseline_covered'], raw['overall']['candidate_covered']), (24, 23))
        self.assertEqual(raw['subgroups']['stratum_a']['baseline_covered'], 6)
        self.assertEqual(raw['subgroups']['stratum_a']['lost_all'], 3)

        guard = private['flag_details']['prospective_coverage_guard']
        self.assertEqual(guard['status'], 'fail')
        self.assertIn('subgroup_dropout_fail', guard['trigger_codes'])
        self.assertFalse(any(c.endswith('_fail') and c != 'subgroup_dropout_fail' for c in guard['trigger_codes']))
        _assert_status_only_public(self, public, 'review_required')

    def test_sparse_baseline_and_zero_baseline_never_grant_automatic_approval(self):
        private, public = ca.audit_matched_rows(self.scenarios['sparse_baseline_jitter'])
        self.assertEqual((private['raw_summary']['overall']['baseline_covered'],
                          private['raw_summary']['overall']['candidate_covered']), (4, 5))
        _assert_status_only_public(self, public, 'no_review_flag')

        rows = [
            dict(participant=p, window=w, codec='avi', label=75, baseline=None, candidate=75 if p == 1 else None,
                 usable=True, subgroup=f'fold{p % 4}')
            for p in ca.FIT_PARTICIPANTS for w in range(8)
        ]
        priv0, pub0 = ca.audit_matched_rows(dict(windows=rows))
        self.assertEqual(priv0['raw_summary']['overall']['baseline_covered'], 0)
        _assert_status_only_public(self, pub0, 'no_review_flag')

    def test_beneficial_over10_withholding_and_benign_gains_return_no_review_flag_without_approval(self):
        priv_w, pub_w = ca.audit_matched_rows(self.scenarios['beneficial_over10_withholding'])
        self.assertEqual(priv_w['raw_summary']['overall']['lost_all_over10_only'], 2)
        self.assertEqual(priv_w['raw_summary']['overall']['harmful_lost_all'], 0)
        _assert_status_only_public(self, pub_w, 'no_review_flag')

        priv_g, pub_g = ca.audit_matched_rows(self.scenarios['benign_gains'])
        for name in ca.FLAG_POLICIES:
            self.assertEqual(priv_g['flag_details'][name]['status'], 'pass', name)
        _assert_status_only_public(self, pub_g, 'no_review_flag')


class PublicOutputAndSuppressionGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = ca.build_synthetic_scenarios()

    def test_all_scenarios_return_strictly_status_only_public_output(self):
        for name, data in self.scenarios.items():
            _, public = ca.audit_matched_rows(data)
            expected = public['review_status']
            _assert_status_only_public(self, public, expected)
            text = json.dumps(public)
            for forbidden in ('summary', 'subgroups', 'by_codec', 'attempt_counts', 'trigger_codes',
                              'suppression', 'lost_all', 'baseline_covered', 'candidate_covered',
                              'effective_participants', 'bottom_quartile', 'participant', 'label',
                              'bpm', 'v04', 'v07', 'people', 'windows', 'flag_details', 'private_detail'):
                self.assertNotIn(forbidden, text, f'{name} leaked {forbidden}')

    def test_disabling_suppression_or_requesting_public_tables_is_refused(self):
        data = self.scenarios['small_subgroup_disclosure']
        for bad in ('none', 'single_person', 'primary_k5', 'complementary_k5', '', None):
            with self.assertRaises(ca.Refusal):
                ca.audit_matched_rows(data, suppression=bad)
        self.assertFalse(hasattr(ca, 'apply_suppression'))
        self.assertFalse(hasattr(ca, 'audit_disclosure'))


class PrivateReportPermissionsAndPreservation(unittest.TestCase):
    def _run_cli(self, argv):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = ca.main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_rows_writes_only_explicit_0600_private_report_and_status_only_stdout(self):
        with tempfile.TemporaryDirectory(prefix='coverage-audit-test-') as tmp:
            root = Path(tmp)
            rows_path = root / 'matched.json'
            rows_path.write_text(json.dumps(ca.build_synthetic_scenarios()['unchanged_pooled_8_of_28_lost']))
            dest = root / '.private' / 'nested' / 'candidate-a.json'

            code, stdout, stderr = self._run_cli(['rows', str(rows_path), '--private-report', str(dest)])
            self.assertEqual(code, 1)
            self.assertEqual(stderr, '')

            # Stdout is strictly status-only JSON, never detailed tables or private paths.
            public = json.loads(stdout)
            _assert_status_only_public(self, public, 'review_required')
            self.assertNotIn(str(dest), stdout)
            self.assertNotIn('candidate-a.json', stdout)

            # Restrictive permissions on created directories (0700) and private report (0600).
            self.assertTrue(dest.is_file())
            self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE((root / '.private').stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((root / '.private' / 'nested').stat().st_mode), 0o700)

            # No stray artifacts: no coverage-public-* or sibling files created.
            self.assertEqual([p.name for p in (root / '.private' / 'nested').iterdir()], ['candidate-a.json'])
            self.assertEqual([p.name for p in (root / '.private').iterdir()], ['nested'])
            self.assertEqual(sorted(p.name for p in root.iterdir()), ['.private', 'matched.json'])

            # Private report contains full private diagnostics.
            priv = json.loads(dest.read_text())
            self.assertEqual(priv['raw_summary']['overall']['lost_all'], 8)
            self.assertIn('private_detail', priv)

    def test_second_candidate_refuses_to_overwrite_existing_private_report(self):
        with tempfile.TemporaryDirectory(prefix='coverage-audit-test-') as tmp:
            root = Path(tmp)
            p1 = root / 'cand1.json'
            p2 = root / 'cand2.json'
            p1.write_text(json.dumps(ca.build_synthetic_scenarios()['unchanged_pooled_8_of_28_lost']))
            p2.write_text(json.dumps(ca.build_synthetic_scenarios()['benign_gains']))
            dest = root / '.private' / 'report.json'

            code1, _, _ = self._run_cli(['rows', str(p1), '--private-report', str(dest)])
            self.assertEqual(code1, 1)
            original_bytes = dest.read_bytes()

            # Second run targeting the same path must refuse and preserve existing bytes untouched.
            code2, stdout2, _ = self._run_cli(['rows', str(p2), '--private-report', str(dest)])
            self.assertEqual(code2, 2)
            parsed2 = json.loads(stdout2)
            self.assertEqual(parsed2['review_status'], 'refused')
            self.assertIs(parsed2['automatic_approval'], False)
            self.assertEqual(dest.read_bytes(), original_bytes)
            self.assertEqual([p.name for p in (root / '.private').iterdir()], ['report.json'])

    def test_preserves_preexisting_arbitrary_file_symlink_and_directory_targets(self):
        with tempfile.TemporaryDirectory(prefix='coverage-audit-test-') as tmp:
            root = Path(tmp)
            rows_path = root / 'rows.json'
            rows_path.write_text(json.dumps(ca.build_synthetic_scenarios()['benign_gains']))
            priv_dir = root / '.private'
            priv_dir.mkdir(mode=0o700)

            # Preexisting regular file is preserved byte-for-byte.
            sentinel = priv_dir / 'sentinel.json'
            sentinel.write_text('keep-me-intact\n')
            code, stdout, _ = self._run_cli(['rows', str(rows_path), '--private-report', str(sentinel)])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout)['review_status'], 'refused')
            self.assertEqual(sentinel.read_text(), 'keep-me-intact\n')

            # Existing directory target is refused without adding files inside it.
            existing_dir = priv_dir / 'subdir'
            existing_dir.mkdir(mode=0o700)
            code, stdout, _ = self._run_cli(['rows', str(rows_path), '--private-report', str(existing_dir)])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout)['review_status'], 'refused')
            self.assertEqual(list(existing_dir.iterdir()), [])

            # Dangling symlink target is refused and not followed.
            outside_target = root / 'outside_secret.json'
            dangling = priv_dir / 'dangling.json'
            os.symlink(str(outside_target), str(dangling))
            code, stdout, _ = self._run_cli(['rows', str(rows_path), '--private-report', str(dangling)])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout)['review_status'], 'refused')
            self.assertFalse(outside_target.exists())

            # Symlinked parent directory escaping .private/ is refused.
            escape_dir = root / 'public_escape'
            escape_dir.mkdir()
            link_dir = priv_dir / 'escape_link'
            os.symlink(str(escape_dir), str(link_dir))
            code, stdout, _ = self._run_cli(
                ['rows', str(rows_path), '--private-report', str(link_dir / 'leak.json')]
            )
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout)['review_status'], 'refused')
            self.assertEqual(list(escape_dir.iterdir()), [])

    def test_refuses_missing_or_public_destination_and_removed_suppression_flags(self):
        with tempfile.TemporaryDirectory(prefix='coverage-audit-test-') as tmp:
            root = Path(tmp)
            rows_path = root / 'rows.json'
            rows_path.write_text(json.dumps(ca.build_synthetic_scenarios()['small_subgroup_disclosure']))

            # Missing --private-report rejected by CLI.
            code, _, _ = self._run_cli(['rows', str(rows_path)])
            self.assertEqual(code, 2)

            # Removed --suppression none and --out flags rejected with zero files written.
            code, _, _ = self._run_cli(
                ['rows', str(rows_path), '--private-report', str(root / '.private' / 'r.json'),
                 '--suppression', 'none']
            )
            self.assertEqual(code, 2)
            self.assertFalse((root / '.private').exists())

            code, _, _ = self._run_cli(['rows', str(rows_path), '--out', str(root / '.private')])
            self.assertEqual(code, 2)
            self.assertFalse((root / '.private').exists())

            # Destination outside .private/ refused with zero files written.
            code, stdout, _ = self._run_cli(['rows', str(rows_path), '--private-report', str(root / 'public.json')])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout)['review_status'], 'refused')
            self.assertFalse((root / 'public.json').exists())

            # Traversal out of .private/ refused.
            code, stdout, _ = self._run_cli(
                ['rows', str(rows_path), '--private-report', str(root / '.private' / '..' / 'escaped.json')]
            )
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout)['review_status'], 'refused')
            self.assertFalse((root / 'escaped.json').exists())
            self.assertFalse((root / '.private').exists())

    def test_refused_input_leaves_no_stray_private_directory_or_file(self):
        with tempfile.TemporaryDirectory(prefix='coverage-audit-test-') as tmp:
            root = Path(tmp)
            bad = ca.build_synthetic_scenarios()['benign_gains']
            bad['windows'][0]['participant'] = 57  # reserved holdout
            rows_path = root / 'bad.json'
            rows_path.write_text(json.dumps(bad))
            dest = root / '.private' / 'should_not_exist.json'

            code, stdout, _ = self._run_cli(['rows', str(rows_path), '--private-report', str(dest)])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout)['review_status'], 'refused')
            self.assertFalse(dest.exists())
            self.assertFalse((root / '.private').exists())

    def test_synthetic_cli_emits_status_only_stdout_and_writes_no_files(self):
        with tempfile.TemporaryDirectory(prefix='coverage-audit-test-') as tmp:
            cwd = os.getcwd()
            try:
                os.chdir(tmp)
                code, stdout, stderr = self._run_cli(['synthetic'])
            finally:
                os.chdir(cwd)
            self.assertEqual(code, 0)
            self.assertEqual(stderr, '')
            self.assertEqual(list(Path(tmp).iterdir()), [])

            parsed = json.loads(stdout)
            self.assertEqual(set(parsed), {
                'schema', 'scope', 'automatic_approval', 'guard_active',
                'prospective_only', 'holdout_eligible', 'replay_opened', 'scenarios',
            })
            self.assertEqual(parsed['schema'], ca.SCHEMA)
            self.assertIs(parsed['automatic_approval'], False)
            self.assertIs(parsed['guard_active'], False)
            self.assertIs(parsed['holdout_eligible'], False)
            self.assertIs(parsed['replay_opened'], False)
            self.assertEqual(len(parsed['scenarios']), 9)
            for status in parsed['scenarios'].values():
                self.assertIn(status, ca.PUBLIC_REVIEW_STATUSES)
            for forbidden in ('pooled_attempts', 'participant_coverage', 'flag_statuses',
                              'suppression_leaks', 'trigger_codes', 'lost_all', 'subgroups'):
                self.assertNotIn(forbidden, stdout)

            # Passing --suppression none to synthetic is also rejected.
            code_bad, _, _ = self._run_cli(['synthetic', '--suppression', 'none'])
            self.assertEqual(code_bad, 2)


class AdmissionPairingAndIsolation(unittest.TestCase):
    def test_reserved_holdout_participants_are_refused(self):
        data = ca.build_synthetic_scenarios()['benign_gains']
        for rank in (57, 60, 64):
            bad = dict(windows=[dict(r) for r in data['windows']])
            bad['windows'][0]['participant'] = rank
            with self.assertRaises(ca.Refusal):
                ca.audit_matched_rows(bad)

    def test_malformed_and_unmatched_inputs_are_refused(self):
        data = ca.build_synthetic_scenarios()['benign_gains']

        bad_struct = dict(windows=[dict(r) for r in data['windows']])
        row = next(r for r in bad_struct['windows'] if not r['usable'])
        row['v07'] = row['label']
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_struct)

        bad_dup = dict(windows=[dict(r) for r in data['windows']] + [dict(data['windows'][0])])
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_dup)

        bad_lbl = dict(windows=[dict(r) for r in data['windows']])
        bad_lbl['windows'][0]['label'] += 1
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_lbl)

        bad_sub = dict(windows=[dict(r) for r in data['windows']])
        bad_sub['windows'][0]['subgroup'] = 'other_group'
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_sub)

        bad_nan = dict(windows=[dict(r) for r in data['windows']])
        bad_nan['windows'][0]['v07'] = float('nan')
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_nan)

    def test_pair_window_files_matches_direct_matched_rows(self):
        data = ca.build_synthetic_scenarios()['unchanged_pooled_8_of_28_lost']
        base_file = dict(windows=[
            dict(participant=r['participant'], window=r['window'], codec=r['codec'],
                 label=r['label'], bpm=r['v04'], usable=r['usable'], subgroup=r['subgroup'])
            for r in data['windows']
        ])
        cand_file = dict(windows=[
            dict(participant=r['participant'], window=r['window'], codec=r['codec'],
                 label=r['label'], bpm=r['v07'], usable=r['usable'], subgroup=r['subgroup'])
            for r in data['windows']
        ])
        paired = ca.pair_window_files(base_file, cand_file)
        priv_direct, pub_direct = ca.audit_matched_rows(data)
        priv_paired, pub_paired = ca.audit_matched_rows(paired)
        self.assertEqual(pub_direct, pub_paired)
        self.assertEqual(priv_direct['raw_summary'], priv_paired['raw_summary'])

        cand_file['windows'].pop()
        with self.assertRaises(ca.Refusal):
            ca.pair_window_files(base_file, cand_file)

    def test_isolation_and_untouched_locks(self):
        text = (HERE / 'coverage_audit.py').read_text()
        for forbidden in ('import pulse', 'import temporal_audit', 'import v07', 'import ratchet',
                          'import numpy', 'import torch', 'urllib', 'requests', 'socket', 'huggingface'):
            self.assertNotIn(forbidden, text)
        self.assertEqual(audit.load_lock()['id'], BASE_LOCK['id'])
        self.assertEqual(v07.load_lock()['id'], V07_LOCK['id'])


if __name__ == '__main__':
    unittest.main()
