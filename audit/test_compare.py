"""Candidate comparison on synthetic fixtures. Each fault must trip its own check."""
import ast
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

import fixtures
import pulse_audit as audit

PULSE = Path(__file__).resolve().parent.parent / 'pulse'


def run(base, cand, **kw):
    return audit.audit_windows(base, cand, kw.pop('splits', fixtures.SPLITS), **kw)


def status(result):
    return {k: v['status'] for k, v in result['checks'].items()}


def details(result, check):
    return ' | '.join(f"{f['where']}: {f['detail']}" for f in result['checks'][check]['findings'])


class Clean(unittest.TestCase):
    def test_identical_models_pass(self):
        base = fixtures.model()
        result, data = run(base, fixtures.clone(base))
        self.assertEqual(result['verdict'], 'pass', result)
        self.assertEqual(set(status(result).values()), {'pass'})
        self.assertEqual(data['fresh']['avi']['prior'], data['fresh']['avi']['candidate'])
        self.assertEqual(data['fresh']['avi']['prior']['total'], 8*len(fixtures.SPLITS['fresh']))

    def test_hand_computed_cell(self):
        errors = [None, -5, 5, 6, 10, -11, 0, None]
        base = dict(windows=[dict(group='fresh', participant=101, window=i, codec=c, label=80,
                                  bpm=None if e is None or c != 'avi' else 80+e)
                             for i, e in enumerate(errors) for c in audit.CODECS], controls=[])
        cand = fixtures.clone(base)
        fixtures.rows(cand, codec='avi', window=0)[0]['bpm'] = 92
        fixtures.rows(cand, codec='avi', window=1)[0]['bpm'] = None
        result, data = run(base, cand, splits=dict(fresh=[101]))
        cell = data['fresh']['avi']
        self.assertEqual(cell['prior'], dict(total=8, accepted=6, coverage=.75, within5=3,
                                             yield5=.375, mae=37/6, over10=1, people_with_output=1))
        self.assertEqual(cell['candidate'], dict(total=8, accepted=6, coverage=.75, within5=2,
                                                 yield5=.25, mae=44/6, over10=2, people_with_output=1))
        self.assertEqual((cell['matched'], cell['new_over10']), (5, 1))
        self.assertEqual(cell['matched_mae'], dict(prior=32/5, candidate=32/5))
        self.assertEqual(cell['paired']['within5_lost'], 1)
        self.assertEqual(data['fresh']['28']['prior']['mae'], None)
        self.assertEqual(status(result)['over10'], 'fail')
        self.assertEqual(status(result)['all_window_yield'], 'fail')

    def test_boundaries(self):
        row = audit.summarize([5, -5, 5.01, 10, -10, 10.01, None])
        self.assertEqual((row['within5'], row['over10'], row['accepted'], row['total']), (2, 1, 6, 7))
        self.assertEqual(audit.summarize([None, None])['mae'], None)

    def test_sign_test(self):
        self.assertEqual(audit.sign_test(0, 0), 1)
        self.assertEqual(audit.sign_test(5, 0), 2/32)
        self.assertEqual(audit.sign_test(3, 3), 1)

    def test_singletons_suppressed(self):
        base = fixtures.model(accept={'avi': 0, '28': 0, '43': 0})
        cand = fixtures.clone(base)
        fixtures.rows(cand, codec='43')[0]['bpm'] = 150
        _, data = run(base, cand)
        row = data['fresh']['43']['candidate']
        self.assertEqual((row['accepted'], row['mae']), (1, None))


class Faults(unittest.TestCase):
    def setUp(self):
        self.base = fixtures.model()
        self.cand = fixtures.clone(self.base)

    def test_new_error_over_10(self):
        row = next(r for r in fixtures.rows(self.cand, group='fresh', codec='28') if r['bpm'] is None)
        row['bpm'] = row['label'] + 20
        result, data = run(self.base, self.cand)
        self.assertEqual(result['verdict'], 'fail')
        self.assertEqual(status(result)['over10'], 'fail')
        self.assertIn('fresh/28', details(result, 'over10'))
        self.assertIn('1 on windows the baseline abstained on', details(result, 'over10'))
        self.assertEqual(data['fresh']['28']['new_over10'], 1)
        self.assertEqual(status(result)['coverage'], 'pass')
        self.assertEqual(status(result)['all_window_yield'], 'warn')

    def test_ten_exactly_is_not_over_10(self):
        row = next(r for r in fixtures.rows(self.cand, group='fresh', codec='28') if r['bpm'] is None)
        row['bpm'] = row['label'] + 10
        self.assertEqual(status(run(self.base, self.cand)[0])['over10'], 'pass')

    def test_swapped_error_is_flagged_without_a_count_increase(self):
        # One inherited error removed, one introduced on a baseline abstention.
        cell = fixtures.rows(self.cand, group='replay', codec='avi')
        bad = next(r for r in cell if r['bpm'] is not None and abs(r['bpm']-r['label']) > 10)
        bad['bpm'] = None
        new = next(r for r in cell if r['bpm'] is None and r is not bad)
        new['bpm'] = new['label'] - 25
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['over10'], 'warn')

    def test_coverage_collapse(self):
        for row in fixtures.rows(self.cand, group='replay', codec='28'):
            row['bpm'] = None
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['coverage'], 'fail')
        self.assertIn('replay/28: accepted', details(result, 'coverage'))
        self.assertIn('people with output', details(result, 'coverage'))
        self.assertEqual(status(result)['over10'], 'pass')

    def test_original_coverage_has_no_tolerance(self):
        next(r for r in fixtures.rows(self.cand, group='fresh', codec='avi')
             if r['bpm'] is not None)['bpm'] = None
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['coverage'], 'fail')
        relaxed, _ = run(self.base, self.cand, thresholds=dict(original_coverage_drop=.5, yield_drop=1))
        self.assertEqual(status(relaxed)['coverage'], 'warn')

    def test_small_compressed_loss_warns(self):
        cell = [r for r in fixtures.rows(self.cand, group='replay', codec='28') if r['bpm'] is not None]
        self.assertGreaterEqual(len(cell), 5)
        cell[0]['bpm'] = None
        self.assertEqual(status(run(self.base, self.cand)[0])['coverage'], 'warn')

    def test_yield_counts_every_scheduled_window(self):
        # Dropping abstentions inflates per-accepted metrics and must not go unnoticed.
        self.cand['windows'] = [r for r in self.cand['windows'] if r['bpm'] is not None]
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['all_window_yield'], 'fail')
        self.assertIn('denominator changed', details(result, 'all_window_yield'))
        self.assertEqual(status(result)['paired_encodes'], 'fail')

    def test_yield_loss(self):
        for row in fixtures.rows(self.cand, group='fresh', codec='avi'):
            if row['bpm'] is not None and abs(row['bpm']-row['label']) <= 5:
                row['bpm'] = row['label'] + 7
                break
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['all_window_yield'], 'fail')
        self.assertEqual(status(result)['coverage'], 'pass')
        self.assertEqual(status(result)['over10'], 'pass')

    def test_excluded_participant(self):
        for model in (self.base, self.cand):
            model['windows'] = [r for r in model['windows'] if r['participant'] != 102]
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['all_window_yield'], 'fail')
        self.assertIn('no rows', details(result, 'all_window_yield'))

    def test_shared_noise(self):
        for accepts, expected in [(0, 'pass'), (4, 'warn'), (5, 'fail')]:
            cand = fixtures.model(shared_accepts=accepts)
            self.assertEqual(status(run(self.base, cand)[0])['noise'], expected, accepts)
        # A baseline that already fails does not excuse the candidate.
        worse = fixtures.model(shared_accepts=21)
        self.assertEqual(status(run(worse, fixtures.model(shared_accepts=12))[0])['noise'], 'fail')

    def test_other_negatives_and_positives(self):
        next(r for r in self.cand['controls'] if r['kind'] == 'white')['bpm'] = 80
        self.assertEqual(status(run(self.base, self.cand)[0])['noise'], 'fail')
        cand = fixtures.clone(self.base)
        next(r for r in cand['controls'] if r['kind'] == '90')['bpm'] = None
        self.assertEqual(status(run(self.base, cand)[0])['noise'], 'fail')
        cand = fixtures.clone(self.base)
        next(r for r in cand['controls'] if r['kind'] == '120')['bpm'] = 60
        result, _ = run(self.base, cand)
        self.assertIn('positive control MAE', details(result, 'noise'))

    def test_control_seeds(self):
        row = next(r for r in self.cand['controls'] if r['group'] == 'fresh')
        row['seed'] = 9000
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['disjoint_splits'], 'fail')
        self.assertIn('seed 9000 outside 10000..10099', details(result, 'disjoint_splits'))
        self.assertEqual(status(result)['noise'], 'fail')
        cand = fixtures.clone(self.base)
        cand['controls'] = [r for r in cand['controls'] if r['seed'] % 2]
        result, _ = run(self.base, cand)
        self.assertIn('50 of 100 scheduled seeds', details(result, 'noise'))

    def test_participant_from_fit_scored(self):
        for model in (self.base, self.cand):
            for row in fixtures.rows(model, participant=101):
                row['participant'] = 3
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['disjoint_splits'], 'fail')
        self.assertIn('participant 3 scored as fresh but assigned to fit',
                      details(result, 'disjoint_splits'))

    def test_participant_in_two_groups(self):
        for model in (self.base, self.cand):
            for row in fixtures.rows(model, participant=201):
                row['participant'] = 101
                row['group'] = 'replay'
        result, _ = run(self.base, self.cand)
        self.assertIn("participant 101 scored in ['fresh', 'replay']",
                      details(result, 'disjoint_splits'))

    def test_overlapping_split_definition(self):
        splits = dict(fixtures.SPLITS, fit=fixtures.SPLITS['fit'] + [101])
        result, _ = run(self.base, self.cand, splits=splits)
        self.assertEqual(status(result)['disjoint_splits'], 'fail')

    def test_missing_encode(self):
        for model in (self.base, self.cand):
            model['windows'].remove(fixtures.rows(model, participant=202, window=4, codec='43')[0])
        result, _ = run(self.base, self.cand)
        self.assertEqual(status(result)['paired_encodes'], 'fail')
        self.assertIn('replay/43', details(result, 'paired_encodes'))

    def test_label_differs_across_encodes(self):
        for model in (self.base, self.cand):
            fixtures.rows(model, participant=103, window=2, codec='28')[0]['label'] += 1
        result, _ = run(self.base, self.cand)
        self.assertIn('labels differ across encodes', details(result, 'paired_encodes'))

    def test_label_differs_between_models(self):
        for codec in audit.CODECS:
            fixtures.rows(self.cand, participant=103, window=2, codec=codec)[0]['label'] += 1
        result, _ = run(self.base, self.cand)
        self.assertIn('different labels between models', details(result, 'paired_encodes'))

    def test_duplicate_and_unpaired_windows(self):
        self.cand['windows'].append(dict(self.cand['windows'][0]))
        self.assertIn('duplicate window', details(run(self.base, self.cand)[0], 'paired_encodes'))
        cand = fixtures.clone(self.base)
        for row in fixtures.rows(cand, participant=104):
            row['window'] += 8
        self.assertIn('scored by one model only', details(run(self.base, cand)[0], 'paired_encodes'))

    def test_extra_codec_and_out_of_range(self):
        self.cand['windows'].append(dict(group='fresh', participant=101, window=0, codec='18',
                                         label=80, bpm=None))
        fixtures.rows(self.cand, participant=101, window=1, codec='avi')[0]['bpm'] = 200
        text = details(run(self.base, self.cand)[0], 'paired_encodes')
        self.assertIn("unexpected codecs ['18']", text)
        self.assertIn('estimate 200 outside', text)


class Files(unittest.TestCase):
    def test_cli_round_trip(self):
        base = fixtures.model()
        cand = fixtures.model(seed=1)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name, data in dict(base=base, cand=cand, splits=fixtures.SPLITS).items():
                (tmp/f'{name}.json').write_text(json.dumps(data))
            out = io.StringIO()
            with redirect_stdout(out):
                code = audit.main(['windows', str(tmp/'base.json'), str(tmp/'cand.json'), '--splits',
                                   str(tmp/'splits.json'), '--emit-aggregates', str(tmp/'public.json')])
            result = json.loads(out.getvalue())
            self.assertEqual(code, int(result['verdict'] == 'fail'))
            public = json.loads((tmp/'public.json').read_text())
            # The emitted aggregates carry counts only and audit the same way.
            self.assertNotIn('participant', json.dumps(public))
            again = audit.audit_aggregates(public)
            for check in ('over10', 'coverage', 'all_window_yield', 'noise', 'aggregate_integrity'):
                self.assertEqual(again['checks'][check], result['checks'][check], check)
            self.assertEqual(again['checks']['paired_encodes']['status'], 'not_run')
            done = subprocess.run([sys.executable, str(Path(audit.__file__)), 'aggregates',
                                   str(tmp/'public.json')], capture_output=True, text=True)
            self.assertEqual(json.loads(done.stdout)['verdict'], again['verdict'])

    def test_two_file_comparison(self):
        base = fixtures.model()
        old = audit.aggregate(dict(prior=base, candidate=fixtures.clone(base)))
        cand = fixtures.clone(base)
        row = next(r for r in fixtures.rows(cand, group='fresh', codec='43') if r['bpm'] is None)
        row['bpm'] = row['label'] - 40
        new = audit.aggregate(dict(prior=fixtures.clone(base), candidate=cand))
        result = audit.audit_aggregates(old, new, 'candidate', 'candidate')
        self.assertEqual(status(result)['over10'], 'fail')
        self.assertIn('fresh/43', details(result, 'over10'))
        del new['replay']
        result = audit.audit_aggregates(old, new, 'candidate', 'candidate')
        self.assertIn('missing for the candidate', details(result, 'all_window_yield'))


class AgainstRepository(unittest.TestCase):
    """Differential checks against the repository's own pure-Python reducers."""

    def test_summarize_agrees(self):
        tree = ast.parse((PULSE/'compare_expanded.py').read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'summarize')
        scope = {}
        exec(compile(ast.Module([node], []), 'compare_expanded.summarize', 'exec'), scope)
        rng = random.Random(7)
        for _ in range(500):
            errors = [None if rng.random() < .5 else rng.randint(-60, 60)
                      for _ in range(rng.randint(1, 80))]
            self.assertEqual(audit.summarize(errors), scope['summarize'](errors))

    def test_publication_filter_agrees(self):
        base = fixtures.model(accept={'avi': .5, '28': .02, '43': .01})
        cand = fixtures.model(seed=3, accept={'avi': .5, '28': .03, '43': .01})
        for model in (base, cand):
            for row in model['controls']:
                row['kind'] = str(row['kind'])
        raw = {}
        real = audit.suppress
        try:
            audit.suppress = lambda data: data
            raw = audit.aggregate(dict(prior=base, candidate=cand))
        finally:
            audit.suppress = real
        singles = [r for g in audit.GROUPS for c in raw[g].values() for r in (c['prior'], c['candidate'])
                   if r['accepted'] == 1]
        self.assertTrue(singles and all(r['mae'] is not None for r in singles))
        theirs = subprocess.run([sys.executable, str(PULSE/'publish_aggregates.py')],
                                input=json.dumps(raw), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(theirs.stdout), audit.suppress(json.loads(json.dumps(raw))))


if __name__ == '__main__':
    unittest.main()
