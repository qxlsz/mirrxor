"""Tests for the independent challenge of the participant coverage audit. Synthetic panels only."""
import contextlib
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import tempfile
import unittest

import coverage_audit as ca
import coverage_challenge as cc
import temporal_audit as audit
from test_coverage_audit import START, V07_LOCK, _to_v07_pairs
import v07

HERE = Path(__file__).resolve().parent
RECORD = json.loads((HERE/'coverage-challenge.json').read_text())


def pooled(rows, side):
    """Accepted, accurate and over-10 readings per encode."""
    out = {c: [0, 0, 0] for c in cc.ENCODES}
    for r in rows:
        if r[side] is not None:
            error = abs(r[side]-r['label'])
            for i, hit in enumerate((True, error <= 5, error > 10)):
                out[r['codec']][i] += hit
    return out


def locked_verdict(rows):
    """Verdict of the unmodified v0.7 audit. It accepts FIT ranks only, so invented ids are mapped to them."""
    rank = dict(zip(cc.PEOPLE, ca.FIT_PARTICIPANTS))
    pairs = _to_v07_pairs(dict(windows=[
        dict(participant=rank[r['participant']], window=r['window'], codec=r['codec'], label=r['label'],
             fold=f"fold{rank[r['participant']] % 4}", usable=r['usable'], v04=r['baseline'], v07=r['candidate'])
        for r in rows]))
    files = {name: model['checkpoint_sha256'] for name, model in pairs['freeze']['folds'].items()}
    return v07.audit_pairs(pairs, V07_LOCK, files=files, start=START)[1]['verdict']


class MinMaxAudit(unittest.TestCase):
    """The attacker is only worth quoting if it never claims a wrong value."""

    @classmethod
    def setUpClass(cls):
        panels = [d['windows'] for d in ca.build_synthetic_scenarios().values()]
        panels += [*cc.table_panels().values(), *cc.gate_panels().values()]
        panels += [cc.simulate(f'sound/{i}', scenario, cc.SPREADS[i % 4], dropped=4)
                   for i, scenario in enumerate(('harmless', 'dropout', 'safer', 'clustered')*5)]
        cls.reports = [ca.audit_matched_rows(rows) for rows in panels]

    def test_true_value_is_inside_every_interval(self):
        for private, public in self.reports:
            truth = dict(cc.scopes(private['raw_summary']))
            for (scope, field), (low, high) in cc.min_max(public).items():
                if field not in ('kept5', 'never5'):
                    self.assertTrue(low <= cc.read(truth[scope], field) <= high, (scope, field))

    def test_hidden_cells_are_those_the_audit_itself_calls_sensitive(self):
        for private, public in self.reports:
            own = public['suppression_comparison']['none']['disclosure_audit']['total_leaks']
            self.assertEqual(cc.disclosed(private, public)[1], own)

    def test_contradictory_report_is_noticed(self):
        public = json.loads(json.dumps(self.reports[7][1]))
        public['summary']['by_codec']['avi']['retained'] = 27
        with self.assertRaises(ValueError):
            cc.min_max(public)


class PublicTables(unittest.TestCase):
    def test_hidden_values_follow_from_arithmetic_on_the_published_numbers(self):
        # The scenario a922a0b used to claim zero leaks. No solver, only the public report.
        public = ca.audit_matched_rows(ca.build_synthetic_scenarios()['small_subgroup_disclosure'])[1]
        self.assertEqual(public['suppression_comparison']['complementary_k5']['disclosure_audit']['total_leaks'], 0)
        overall, groups = public['summary']['overall'], public['summary']['subgroups']
        per_person = overall['attempt_counts']['baseline']['total']//overall['total_participants']
        self.assertIsNone(groups['small_n4']['total_participants'])
        self.assertEqual(groups['small_n4']['attempt_counts']['baseline']['total']/per_person, 4)
        c = groups['group_c']
        self.assertIsNone(c['lost_all'])
        self.assertEqual(c['total_participants']-c['retained']-c['gained_from_zero']-c['never_covered'], 8)
        self.assertIsNone(overall['baseline_covered'])
        self.assertEqual(overall['retained']+overall['lost_all'], 28)

    def test_every_panel_leaks_while_the_self_audit_reports_none(self):
        report = json.loads(json.dumps(cc.tables_report()))
        self.assertEqual(report, RECORD['tables'])
        for panels in report.values():
            for name, row in panels.items():
                self.assertEqual(row['self_audit_leaks'], 0, name)
                self.assertGreater(row['recovered'], 0, name)
                self.assertGreater(row['recovered_without_extras'], 0, name)
        self.assertEqual(report['a922a0b']['small_subgroup_disclosure']['recovered'],
                         report['a922a0b']['small_subgroup_disclosure']['hidden'])

    def test_trigger_codes_can_reveal_an_exact_count(self):
        private, public = ca.audit_matched_rows(ca.build_synthetic_scenarios()['sparse_baseline_jitter'])
        report, cell = cc.reduced(public, False), ('by_codec/43', 'baseline_covered')
        self.assertEqual(cc.min_max(report)[cell], [2, 2])
        self.assertEqual(cc.min_max(report, tuple(r for r in cc.ROUTES if r != 'flags'))[cell], [1, 2])
        self.assertEqual(private['raw_summary']['by_codec']['43']['baseline_covered'], 2)

    def test_groups_under_ten_people_can_only_show_zeros(self):
        for people in range(1, 10):
            self.assertTrue(all(cc.hidden_by_rule(v, people) for v in range(1, people+1)))
        self.assertFalse(cc.hidden_by_rule(5, 10))


class Guard(unittest.TestCase):
    def test_wrapper_equals_the_audit(self):
        for i, scenario in enumerate(('harmless', 'dropout', 'safer', 'clustered')*4):
            rows = cc.simulate(f'wrapper/{i}', scenario, cc.SPREADS[i % 4], churn=0.2, dropped=4)
            flag = ca.audit_matched_rows(rows)[1]['flags']['prospective_coverage_guard']
            self.assertEqual(cc.rule_a(rows), flag['status'])
            self.assertEqual(cc.guard(rows)['trigger_codes'], flag['trigger_codes'])

    def test_hand_built_panels(self):
        got = {name: {r: rule(rows) for r, rule in cc.RULES.items()} for name, rows in cc.gate_panels().items()}
        self.assertEqual(got, RECORD['panels']['hand_built'])
        # Losing 3 of 4 people passes and losing 1 of 5 fails.
        self.assertEqual(got['4 people covered, 3 lose everything']['A'], 'pass')
        self.assertEqual(got['5 people covered, 1 loses everything']['A'], 'fail')
        # A partial loss is invisible to all three gates.
        self.assertEqual(set(got['8 people drop from 6 accurate readings to 1'].values()), {'pass'})

    def test_removing_large_errors_fails_and_keeping_some_passes(self):
        panels = cc.gate_panels()
        safer = panels['safer: 6 people lose only errors (xxm to none)']
        worse = panels['less safe: the same 6 keep one error over 10']
        errors = [sum(pooled(rows, side)[c][2] for c in cc.ENCODES)
                  for rows, side in ((safer, 'baseline'), (safer, 'candidate'), (worse, 'candidate'))]
        self.assertEqual(errors, [24, 0, 12])
        self.assertEqual([lost for _, lost in cc.losses(safer)], [0, 0, 0])
        self.assertEqual((cc.rule_a(safer), cc.rule_a(worse)), ('fail', 'pass'))

    def test_sparse_cliff(self):
        for size in (3, 4, 5, 9, 10, 19, 20, 28):
            want = RECORD['panels']['largest_pass_and_smallest_fail']
            for rule in cc.RULES:
                got = cc.loss_table(cc.RULES[rule], sizes=(size,))[size]
                self.assertEqual(list(got), want[rule]['aaa'][str(size)], (rule, size))
        table = {int(k): v for k, v in RECORD['panels']['largest_pass_and_smallest_fail']['A']['aaa'].items()}
        self.assertEqual([table[n][0] for n in (3, 4)], [2, 3])
        self.assertEqual({table[n][1] for n in range(5, 10)}, {1})

    def test_locked_audit_does_not_close_the_hole(self):
        # Same candidate twice. Two people lose every accurate CRF 28 reading, then get a wrong one or none.
        for spread in (0, 1.5):
            for i in range(5):
                silent, wrong = cc.silent_and_wrong(f'silent-or-wrong/{i}', spread)
                before = pooled(silent, 'baseline')
                self.assertEqual(before, pooled(wrong, 'baseline'))
                for codec, (accepted, within5, over10) in pooled(wrong, 'candidate').items():
                    self.assertGreaterEqual(accepted, before[codec][0])
                    self.assertGreaterEqual(within5, before[codec][1])
                    self.assertLessEqual(over10, before[codec][2])
                self.assertEqual((locked_verdict(silent), locked_verdict(wrong)), ('pass', 'pass'))
                self.assertIn(cc.rule_a(silent), ('review', 'fail'))
                self.assertEqual(cc.rule_a(wrong), 'pass')
                self.assertEqual(cc.rule_b(silent), cc.rule_b(wrong))
                self.assertEqual(cc.rule_c(silent), cc.rule_c(wrong))


class Rivals(unittest.TestCase):
    def test_bound_matches_brute_force(self):
        for had in ((1, 1), (1,)*4, (1, 1, 2, 2, 3), (2, 2, 3, 3, 4, 5), (1, 1, 1, 1, 2, 2, 3, 4, 4, 5)):
            tail = [0.0]*(len(had)+2)
            for gone in itertools.product((0, 1), repeat=len(had)):
                chance = math.prod(0.2**n if g else 1-0.2**n for n, g in zip(had, gone))
                for d in range(sum(gone)+1):
                    tail[d] += chance
            bound = next(d for d in range(len(had)+2) if tail[d] <= 0.05/3)
            self.assertEqual(cc.limit_c(had), bound if 2*bound <= len(had) else None, had)

    def test_fixed_limit(self):
        self.assertEqual([cc.limit_b((1,)*n) for n in (9, 10, 15, 16, 28)], [None, 3, 3, 4, 6])

    def test_both_catch_the_scenarios_the_guard_was_built_for(self):
        for name, data in ca.build_synthetic_scenarios().items():
            rows = [dict(r, baseline=r['v04'], candidate=r['v07']) for r in data['windows']]
            if '8_of_28' in name or name == 'per_encode_loss_crf28':
                self.assertEqual((cc.rule_b(rows), cc.rule_c(rows)), ('fail', 'fail'), name)
            if name in ('benign_gains', 'beneficial_over10_withholding'):
                self.assertEqual((cc.rule_b(rows), cc.rule_c(rows)), ('pass', 'pass'), name)


class Simulation(unittest.TestCase):
    def test_panels_keep_the_pooled_counts_the_plan_fixed(self):
        want = {c: list(v[:3]) for c, v in cc.TRACKED.items()}
        for i in range(12):
            spread = cc.SPREADS[i % 4]
            for scenario, options in (('harmless', dict(churn=0.2)), ('clustered', dict(churn=0.2)),
                                      ('dropout', dict(dropped=8))):
                rows = cc.simulate(f'counts/{i}', scenario, spread, **options)
                self.assertEqual(len(rows), 672)
                self.assertEqual(pooled(rows, 'baseline'), want)
                self.assertEqual(pooled(rows, 'candidate'), want)
                self.assertTrue(all(r['usable'] or r['baseline'] is r['candidate'] is None for r in rows))
                moved = {c: sum(r['baseline'] is not None and r['candidate'] is None
                                for r in rows if r['codec'] == c) for c in cc.ENCODES}
                if scenario == 'harmless':
                    self.assertEqual(moved, {'avi': 20, '28': 11, '43': 1})
                if scenario == 'dropout':
                    had, has = ({r['participant'] for r in rows if r[side] is not None}
                                for side in ('baseline', 'candidate'))
                    self.assertGreaterEqual(len(had-has), 8)
            rows = cc.simulate(f'counts/{i}', 'safer', spread)
            before, after = (pooled(rows, side) for side in ('baseline', 'candidate'))
            self.assertEqual([sum(v[2] for v in side.values()) for side in (before, after)], [24, 2])
            self.assertEqual([v[0] for v in before.values()], [v[0] for v in after.values()])
            self.assertEqual(sum(after[c][1]-before[c][1] for c in cc.ENCODES), 22)

    def test_decisive_cells_reproduce_the_record(self):
        want = [c for c in RECORD['grid'] if c['spread'] == 2 and (c.get('churn') == 0.2 or c.get('dropped') == 4)
                and c['scenario'] != 'clustered']
        cells = [{k: c[k] for k in ('scenario', 'spread', 'churn', 'dropped') if k in c} for c in want]
        self.assertEqual(len(cells), 2)
        self.assertEqual(json.loads(json.dumps(cc.run_grid(cells, workers=4))), want)

    def test_record_follows_the_locked_plan_and_decision(self):
        self.assertEqual({c['panels'] for c in RECORD['grid']}, {1000})
        cells = [{k: v for k, v in c.items() if k in ('scenario', 'spread', 'churn', 'dropped')}
                 for c in RECORD['grid']]
        self.assertEqual(cells, list(cc.grid_cells()))
        self.assertEqual(json.loads(json.dumps(cc.criteria(RECORD['grid'], RECORD['panels']))), RECORD['criteria'])
        self.assertEqual({rule: row['met'] for rule, row in RECORD['criteria'].items()}, {
            'A': [False, True, True, False, False], 'B': [True]*5, 'C': [True]*5})
        # Both rivals meet the criteria, so the plan takes the one that catches more 4-person dropouts.
        self.assertGreater(RECORD['criteria']['C']['dropout4_worst'], RECORD['criteria']['B']['dropout4_worst'])

    def test_public_calibration(self):
        updates = cc.accepted_updates()
        self.assertEqual(updates, RECORD['public']['accepted_updates'])
        self.assertEqual([updates[c] for c in cc.GATED],
                         [dict(accepted=279, withheld=23), dict(accepted=142, withheld=19)])
        # Even scatter has an exact expectation, which checks the simulated one.
        even = sum(n*(1-math.comb(8*(n-1), k)/math.comb(8*n, k)) for n, k, _ in cc.people_with_output())
        fits = RECORD['public']['spread_fit']
        self.assertAlmostEqual(even, fits['0']['expected_people'], delta=0.3)
        self.assertEqual(max(fits, key=lambda s: fits[s]['log_likelihood']), '1.5')


class Operations(unittest.TestCase):
    def run_rows(self, rows, out, *options):
        path = out.parent/'rows.json'
        path.write_text(json.dumps(dict(windows=rows)))
        with contextlib.redirect_stdout(io.StringIO()):
            ca.main(['rows', str(path), '--out', str(out), *options])

    def test_second_candidate_overwrites_the_first_private_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve()/'.private'
            out.mkdir()
            seen = []
            for gone in ((101, 102, 103, 104, 105), (105, 106, 107, 108, 113)):
                rows = cc.crowd((28, None, cc.same('aaa')))
                for r in rows:
                    if r['participant'] in gone:
                        r['candidate'] = None
                self.run_rows(rows, out)
                reports = list(out.glob('coverage-report-*'))
                self.assertEqual(len(reports), 1)
                seen.append(json.loads(reports[0].read_text())['private_detail']['overall']['dropped_participants'])
            self.assertEqual(seen, [[101, 102, 103, 104, 105], [105, 106, 107, 108, 113]])

    def test_public_file_can_be_written_without_suppression(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve()/'.private'
            out.mkdir()
            self.run_rows(cc.table_panels()['tiny groups of 1 and 4'], out, '--suppression', 'none')
            public = json.loads(next(out.glob('coverage-public-*')).read_text())
            self.assertEqual(public['summary']['subgroups']['one']['lost_all'], 1)


class Isolation(unittest.TestCase):
    def test_result_describes_the_current_audit_file(self):
        digest = hashlib.sha256((HERE/'coverage_audit.py').read_bytes()).hexdigest()
        self.assertEqual(digest, RECORD['subject']['sha256'],
                         'coverage_audit.py changed. Run coverage_challenge.py all again before quoting its result')

    def test_locks_untouched_and_no_outside_access(self):
        self.assertEqual(audit.load_lock()['id'], V07_LOCK['base']['id'])
        self.assertEqual(v07.load_lock()['id'], V07_LOCK['id'])
        text = (HERE/'coverage_challenge.py').read_text()
        for word in ('import ratchet', 'import pulse', 'urllib', 'requests', 'socket', 'subprocess', '.private',
                     'write_text', 'write_bytes'):
            self.assertNotIn(word, text)
        self.assertFalse(set(cc.PEOPLE) & (set(range(1, 101))))


if __name__ == '__main__':
    unittest.main()
