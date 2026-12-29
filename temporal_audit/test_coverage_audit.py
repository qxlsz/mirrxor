"""Tests for the isolated prospective participant coverage audit on synthetic matched rows."""
import contextlib
import io
import json
from pathlib import Path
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


class CoverageCounterexample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = ca.build_synthetic_scenarios()

    def test_reproduces_8_of_28_losing_all_readings_at_unchanged_pooled_counts(self):
        data = self.scenarios['unchanged_pooled_8_of_28_lost']
        private, public = ca.audit_matched_rows(data)
        raw = private['raw_summary']['overall']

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

        # Equal-window macro coverage equals pooled window coverage identically (both blind!).
        self.assertEqual(raw['pooled_window_coverage'], raw['macro_window_coverage'])
        self.assertEqual(raw['pooled_window_coverage']['baseline'], raw['pooled_window_coverage']['candidate'])

        # Yet 8 of 28 participants lost ALL readings across every encode.
        self.assertEqual(raw['total_participants'], 28)
        self.assertEqual(raw['baseline_covered'], 28)
        self.assertEqual(raw['candidate_covered'], 20)
        self.assertEqual(raw['lost_all'], 8)
        self.assertEqual(raw['harmful_lost_all'], 8)
        self.assertEqual(len(private['private_detail']['overall']['dropped_participants']), 8)
        # More participants gained within5 than lost, defeating the sign-test warning too.
        self.assertGreater(raw['within5_movement']['better'], raw['within5_movement']['worse'])

        # Cross-check against unmodified locked v07.py: every gate except improvement passes!
        pairs = _to_v07_pairs(data)
        files = {n: m['checkpoint_sha256'] for n, m in pairs['freeze']['folds'].items()}
        _, v07_pub = v07.audit_pairs(pairs, V07_LOCK, files=files, start=START)
        self.assertEqual(v07_pub['verdict'], 'no_improvement')
        self.assertEqual(v07_pub['checks']['coverage']['status'], 'pass')
        self.assertEqual(v07_pub['checks']['all_window_yield']['status'], 'pass')
        self.assertEqual(v07_pub['checks']['paired_regressions']['status'], 'pass')

        # Prospective coverage audit catches it decisively.
        self.assertEqual(public['status'], 'fail')
        self.assertEqual(public['flags']['pooled_only']['status'], 'pass')
        self.assertEqual(public['flags']['net_people_half']['status'], 'review')
        self.assertEqual(public['flags']['within5_sign_test']['status'], 'pass')
        self.assertEqual(public['flags']['prospective_coverage_guard']['status'], 'fail')
        self.assertIn('overall_gross_dropout_fail', public['flags']['prospective_coverage_guard']['trigger_codes'])

    def test_promoted_8_of_28_dropout_passes_locked_v07_but_fails_coverage_audit(self):
        data = self.scenarios['promoted_pooled_8_of_28_lost']
        pairs = _to_v07_pairs(data)
        files = {n: m['checkpoint_sha256'] for n, m in pairs['freeze']['folds'].items()}
        _, v07_pub = v07.audit_pairs(pairs, V07_LOCK, files=files, start=START)

        # Locked pooled audit passes and proposes replay despite 8 of 28 participants silenced!
        self.assertEqual(v07_pub['verdict'], 'pass')
        self.assertEqual(v07_pub['decision'], 'may_propose_replay')
        self.assertEqual(v07_pub['checks']['paired_regressions']['status'], 'pass')
        for codec in BASE_LOCK['codecs']:
            cell = v07_pub['groups']['combined'][codec]
            self.assertGreaterEqual(cell['candidate']['accepted'], cell['single']['accepted'])
            self.assertGreaterEqual(cell['candidate']['within5'], cell['single']['within5'])
            self.assertLessEqual(cell['candidate']['over10'], cell['single']['over10'])
        pooled_base_w5 = sum(v07_pub['groups']['combined'][c]['single']['within5'] for c in BASE_LOCK['codecs'])
        pooled_cand_w5 = sum(v07_pub['groups']['combined'][c]['candidate']['within5'] for c in BASE_LOCK['codecs'])
        self.assertGreater(pooled_cand_w5, pooled_base_w5)

        # Prospective coverage audit blocks it cleanly.
        private, public = ca.audit_matched_rows(data)
        self.assertEqual(private['raw_summary']['overall']['lost_all'], 8)
        self.assertEqual(public['flags']['pooled_only']['status'], 'pass')
        self.assertEqual(public['flags']['within5_sign_test']['status'], 'pass')
        self.assertEqual(public['flags']['prospective_coverage_guard']['status'], 'fail')
        self.assertEqual(public['status'], 'fail')


class ScenariosAndFlags(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = ca.build_synthetic_scenarios()

    def test_swap_churn_defeats_net_people_and_concentration_but_fails_guard(self):
        private, public = ca.audit_matched_rows(self.scenarios['swap_churn_8_of_28'])
        raw = private['raw_summary']['overall']
        self.assertEqual((raw['baseline_covered'], raw['candidate_covered']), (20, 20))
        self.assertEqual((raw['lost_all'], raw['gained_from_zero']), (8, 8))
        self.assertEqual(raw['effective_participants']['baseline'], raw['effective_participants']['candidate'])

        flags = {k: v['status'] for k, v in public['flags'].items()}
        self.assertEqual(flags['pooled_only'], 'pass')
        self.assertEqual(flags['net_people_half'], 'pass')
        self.assertEqual(flags['within5_sign_test'], 'pass')
        self.assertEqual(flags['effective_coverage_concentration'], 'pass')
        self.assertEqual(flags['prospective_coverage_guard'], 'fail')

    def test_per_encode_loss_caught_even_when_overall_participant_coverage_is_full(self):
        private, public = ca.audit_matched_rows(self.scenarios['per_encode_loss_crf28'])
        raw = private['raw_summary']
        self.assertEqual((raw['overall']['baseline_covered'], raw['overall']['candidate_covered']), (28, 28))
        self.assertEqual(raw['overall']['lost_all'], 0)
        self.assertEqual(raw['by_codec']['avi']['lost_all'], 0)
        self.assertEqual(raw['by_codec']['28']['lost_all'], 8)
        self.assertEqual(raw['by_codec']['28']['attempt_counts']['baseline'],
                         raw['by_codec']['28']['attempt_counts']['candidate'])

        self.assertEqual(public['flags']['pooled_only']['status'], 'pass')
        self.assertEqual(public['flags']['within5_sign_test']['status'], 'pass')
        self.assertEqual(public['flags']['prospective_coverage_guard']['status'], 'fail')
        codes = public['flags']['prospective_coverage_guard']['trigger_codes']
        self.assertIn('codec_28_gross_dropout_fail', codes)
        self.assertNotIn('overall_gross_dropout_fail', codes)

    def test_subgroup_collapse_escalated_solely_by_subgroup_floor(self):
        private, public = ca.audit_matched_rows(self.scenarios['subgroup_collapse'])
        raw = private['raw_summary']
        self.assertEqual((raw['overall']['baseline_covered'], raw['overall']['candidate_covered']), (24, 23))
        self.assertEqual(raw['overall']['lost_all'], 3)
        self.assertEqual(raw['subgroups']['stratum_a']['baseline_covered'], 6)
        self.assertEqual(raw['subgroups']['stratum_a']['lost_all'], 3)

        guard = public['flags']['prospective_coverage_guard']
        self.assertEqual(guard['status'], 'fail')
        self.assertIn('subgroup_dropout_fail', guard['trigger_codes'])
        # Confirm overall and per-encode triggers only reached review, never fail.
        self.assertFalse(any(c.endswith('_fail') and c != 'subgroup_dropout_fail' for c in guard['trigger_codes']))
        self.assertEqual(public['flags']['pooled_only']['status'], 'pass')
        self.assertEqual(public['flags']['within5_sign_test']['status'], 'pass')

    def test_sparse_baseline_avoids_false_alarm_in_guard(self):
        private, public = ca.audit_matched_rows(self.scenarios['sparse_baseline_jitter'])
        raw = private['raw_summary']
        self.assertEqual((raw['overall']['baseline_covered'], raw['overall']['candidate_covered']), (4, 5))
        self.assertEqual((raw['by_codec']['43']['baseline_covered'], raw['by_codec']['43']['candidate_covered']),
                         (2, 1))
        self.assertEqual(public['flags']['net_people_half']['status'], 'fail')
        self.assertEqual(public['flags']['zero_total_dropout']['status'], 'fail')
        self.assertEqual(public['flags']['prospective_coverage_guard']['status'], 'pass')

    def test_zero_baseline_coverage_does_not_divide_by_zero(self):
        rows = [
            dict(participant=p, window=w, codec='avi', label=75, baseline=None, candidate=75 if p == 1 else None,
                 usable=True, subgroup=f'fold{p % 4}')
            for p in ca.FIT_PARTICIPANTS for w in range(8)
        ]
        private, public = ca.audit_matched_rows(dict(windows=rows))
        self.assertEqual(private['raw_summary']['overall']['baseline_covered'], 0)
        self.assertEqual(private['raw_summary']['overall']['candidate_covered'], 1)
        self.assertEqual(public['status'], 'pass')

    def test_beneficial_over10_withholding_is_not_penalized_as_harmful_dropout(self):
        private, public = ca.audit_matched_rows(self.scenarios['beneficial_over10_withholding'])
        raw = private['raw_summary']['overall']
        self.assertEqual(raw['lost_all'], 2)
        self.assertEqual(raw['lost_all_over10_only'], 2)
        self.assertEqual(raw['harmful_lost_all'], 0)
        self.assertEqual(public['flags']['zero_total_dropout']['status'], 'fail')
        self.assertEqual(public['flags']['net_people_half']['status'], 'review')
        self.assertEqual(public['flags']['prospective_coverage_guard']['status'], 'pass')

    def test_benign_gains_and_partial_rebalance_pass_all_flags(self):
        _, public = ca.audit_matched_rows(self.scenarios['benign_gains'])
        for name in ca.FLAG_POLICIES:
            self.assertEqual(public['flags'][name]['status'], 'pass', name)

        # Partial loss without total dropout (participants keep >=1 reading) also passes guard.
        rebal = ca._make_base_rows()
        for p in ca.FIT_PARTICIPANTS[:6]:
            prows = [r for r in rebal['windows'] if r['codec'] == 'avi' and r['participant'] == p and r['v07'] is not None]
            if len(prows) >= 2:
                prows[-1]['v07'] = None
        _, pub_rebal = ca.audit_matched_rows(rebal)
        self.assertEqual(pub_rebal['flags']['prospective_coverage_guard']['status'], 'pass')


class SuppressionAndHygiene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = ca.build_synthetic_scenarios()

    def test_suppression_policy_comparison_closes_all_leaks_with_complementary_k5(self):
        data = self.scenarios['small_subgroup_disclosure']
        private, public = ca.audit_matched_rows(data, suppression='complementary_k5', k=5)
        comp = public['suppression_comparison']

        none_leaks = comp['none']['disclosure_audit']
        single_leaks = comp['single_person']['disclosure_audit']
        prim_leaks = comp['primary_k5']['disclosure_audit']
        comp_leaks = comp['complementary_k5']['disclosure_audit']

        self.assertGreater(none_leaks['small_subgroup_exposed'], 0)
        self.assertGreater(none_leaks['small_cell_exposed'], 0)
        self.assertGreater(none_leaks['unanimous_or_near_exposed'], 0)
        self.assertGreater(single_leaks['total_leaks'], 0)
        # primary_k5 stops direct leaks but still leaks via complementary subtraction!
        self.assertEqual(prim_leaks['small_subgroup_exposed'], 0)
        self.assertEqual(prim_leaks['small_cell_exposed'], 0)
        self.assertEqual(prim_leaks['unanimous_or_near_exposed'], 0)
        self.assertGreater(prim_leaks['complementary_recoverable'], 0)
        # complementary_k5 achieves zero leaks across every disclosure check.
        self.assertEqual(comp_leaks['total_leaks'], 0)
        self.assertGreater(comp['complementary_k5']['suppression']['secondary_suppressed_cells'], 0)
        # Public status remains actionable despite suppression.
        self.assertEqual(public['status'], 'fail')
        self.assertIsNone(public['summary']['subgroups']['small_n4']['total_participants'])
        # Private report still retains raw numbers for local inspection under .private/.
        self.assertEqual(private['raw_summary']['subgroups']['small_n4']['total_participants'], 4)

    def test_all_scenarios_have_zero_leaks_under_complementary_k5_and_no_private_keys(self):
        for name, data in self.scenarios.items():
            _, public = ca.audit_matched_rows(data, suppression='complementary_k5', k=5)
            leaks = public['suppression_comparison']['complementary_k5']['disclosure_audit']
            self.assertEqual(leaks['total_leaks'], 0, name)
            keys = set(ca._walk_keys(public))
            self.assertFalse(keys & ca.PRIVATE_KEYS, f'{name} leaked {keys & ca.PRIVATE_KEYS}')
            self.assertIs(public['holdout_eligible'], False)
            self.assertIs(public['replay_opened'], False)
            self.assertIs(public['prospective_only'], True)


class AdmissionCLIAndIsolation(unittest.TestCase):
    def test_reserved_holdout_participants_are_refused(self):
        data = ca.build_synthetic_scenarios()['benign_gains']
        for rank in (57, 60, 64):
            bad = dict(windows=[dict(r) for r in data['windows']])
            bad['windows'][0]['participant'] = rank
            with self.assertRaises(ca.Refusal):
                ca.audit_matched_rows(bad)

    def test_malformed_and_unmatched_inputs_are_refused(self):
        data = ca.build_synthetic_scenarios()['benign_gains']

        # Reading on structural unusable row.
        bad_struct = dict(windows=[dict(r) for r in data['windows']])
        row = next(r for r in bad_struct['windows'] if not r['usable'])
        row['v07'] = row['label']
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_struct)

        # Duplicate scheduled window.
        bad_dup = dict(windows=[dict(r) for r in data['windows']] + [dict(data['windows'][0])])
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_dup)

        # Label mismatch across encodes.
        bad_lbl = dict(windows=[dict(r) for r in data['windows']])
        bad_lbl['windows'][0]['label'] += 1
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_lbl)

        # Inconsistent subgroup for one participant.
        bad_sub = dict(windows=[dict(r) for r in data['windows']])
        bad_sub['windows'][0]['subgroup'] = 'other_group'
        with self.assertRaises(ca.Refusal):
            ca.audit_matched_rows(bad_sub)

        # Non-finite BPM.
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
        _, pub_direct = ca.audit_matched_rows(data)
        _, pub_paired = ca.audit_matched_rows(paired)
        self.assertEqual(pub_direct, pub_paired)

        # Unmatched window refuses.
        cand_file['windows'].pop()
        with self.assertRaises(ca.Refusal):
            ca.pair_window_files(base_file, cand_file)

    def test_cli_synthetic_and_private_out_enforcement(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ca.main(['synthetic'])
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed['schema'], ca.SCHEMA)
        self.assertEqual(len(parsed['scenarios']), 9)
        self.assertIs(parsed['holdout_eligible'], False)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows_path = root / 'matched.json'
            rows_path.write_text(json.dumps(ca.build_synthetic_scenarios()['unchanged_pooled_8_of_28_lost']))

            # Refuses --out outside .private/.
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = ca.main(['rows', str(rows_path), '--out', str(root / 'public_dir')])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(buf.getvalue())['status'], 'refused')

            # Accepts --out under .private/ and writes private + public files.
            priv_dir = root / '.private' / 'cov'
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = ca.main(['rows', str(rows_path), '--out', str(priv_dir)])
            self.assertEqual(code, 1)
            pub = json.loads(buf.getvalue())
            self.assertEqual(pub['status'], 'fail')
            written = sorted(p.name for p in priv_dir.iterdir())
            self.assertEqual(len(written), 2)
            self.assertTrue(any(n.startswith('coverage-public-') for n in written))
            self.assertTrue(any(n.startswith('coverage-report-') for n in written))

    def test_isolation_and_untouched_locks(self):
        text = (HERE / 'coverage_audit.py').read_text()
        for forbidden in ('import pulse', 'import temporal_audit', 'import v07', 'import ratchet',
                          'import numpy', 'import torch', 'urllib', 'requests', 'socket', 'huggingface'):
            self.assertNotIn(forbidden, text)
        # Verify existing locked manifests still validate untouched.
        self.assertEqual(audit.load_lock()['id'], BASE_LOCK['id'])
        self.assertEqual(v07.load_lock()['id'], V07_LOCK['id'])


if __name__ == '__main__':
    unittest.main()
