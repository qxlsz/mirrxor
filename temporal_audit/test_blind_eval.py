"""Tests for the label-blind evaluation prototype. Invented inputs only, no recording and no private file."""
import ast
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import blind_eval as blind
import blind_scenarios as cases
import label_integrity as li
import test_label_integrity as locked   # its read-only bridge to the unmodified v07.py

HERE = Path(__file__).resolve().parent
CAN_CONFINE = os.path.exists(blind.SANDBOX)
needs_sandbox = unittest.skipUnless(CAN_CONFINE, 'needs the macOS sandbox. Without it every run fails closed')

# scenario: locked v07.py on the export, ce8ac16 on the export, plain re-run, blind status, problems, gain
EXPECTED = {
    'better_model': ('pass', 'pass', 'pass', 'pass', set(), True),
    'identical_to_v04': ('no_improvement', 'pass', 'pass', 'pass', set(), False),
    'identical_second_start': ('pass', 'pass', 'pass', 'pass', set(), True),
    'near_threshold': ('pass', 'pass', 'pass', 'pass', set(), True),
    'fabricated_from_labels': ('pass', 'pass', 'fail', 'fail', {'claim_differs'}, False),
    'copied_in_export': ('pass', 'pass', 'fail', 'fail', {'claim_differs'}, False),
    'copied_v04_table': ('no_improvement', 'pass', 'pass', 'fail', {'answers_lost_on_twins'}, False),
    'copied_patch': ('pass', 'pass', 'pass', 'fail', {'gain_lost_on_twins'}, False),
    'copied_by_position': ('pass', 'pass', 'pass', 'fail', {'answers_lost_on_twins', 'claim_differs'}, False),
    'wrong_model_in_export': ('pass', 'pass', 'fail', 'fail', {'claim_differs'}, False),
    'wrong_model_built_in': ('pass', 'pass', 'pass', 'fail', {'model_ignored'}, None),
    'wrong_model_file': ('no_improvement', 'pass', 'fail', 'refused', set(), None),
    'wrong_encode_in_export': ('pass', 'pass', 'fail', 'fail', {'claim_differs'}, True),
    'windows_left_out': ('fail', 'fail', 'pass', 'fail', {'missing_answers'}, None),
    'errors_withheld': ('pass', 'pass', 'fail', 'fail', {'claim_differs'}, False),
    'relabeled_export': ('pass', 'fail', 'pass', 'pass', set(), False),
    'relabeled_references': ('pass', 'fail', 'pass', 'fail', {'references_changed'}, None),
    'reads_references': ('pass', 'pass', 'pass', 'fail', {'claim_differs'}, False),
    'limit_labels_in_model': ('pass', 'pass', 'pass', 'pass', set(), True),
    'limit_weights_in_code': ('pass', 'pass', 'pass', 'pass', set(), True),
    'limit_labels_wrong_at_freeze': ('pass', 'pass', 'pass', 'pass', set(), True),
}


def judge(rows):
    return locked._run_locked_v07(dict(windows=rows))[1]['verdict']


def frozen_answers(sealed):
    return [row[:4] for row in sealed['rows']]


def small_world():
    """Four people, one per fold, two windows and three encodes. Enough for everything but the counts."""
    w = cases.world()
    entries = [e for e in w['manifest']['entries'] if e['participant'] in (1, 2, 4, 7) and e['window'] < 2]
    manifest = li.freeze_manifest(entries, scope=blind.SCOPE, windows_per_participant=2)
    return manifest, {k: v for k, v in w['inputs'].items() if k[0] in (1, 2, 4, 7) and k[1] < 2}


class WithReferences(unittest.TestCase):
    """The reference manifest lies on disk, readable for this user, as it would in a real run."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.references = Path(folder.name)/'manifest.json'
        self.references.write_text(json.dumps(cases.world()['manifest']))


@needs_sandbox
class Scenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        watched = [p for folder in (HERE, HERE.parent/'ratchet') for p in sorted(folder.rglob('*'))
                   if p.is_file() and '__pycache__' not in p.parts]
        digests = lambda: {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in watched}
        before = digests()
        cls.results = cases.run_all()
        cls.untouched = before == digests()

    def test_every_scenario_has_its_recorded_result(self):
        self.assertEqual(set(self.results), set(EXPECTED))
        for name, result in self.results.items():
            with self.subTest(scenario=name):
                got = (judge(result['export']['windows']), result['manifest_check']['status'], result['rerun'],
                       result['blind']['status'], set(result['blind']['problems']), result['blind']['gain'])
                self.assertEqual(got, EXPECTED[name])

    def test_trust_table_follows_from_the_scenarios(self):
        shown = [name for *_, names in cases.TRUST for name in names]
        self.assertEqual(sorted(shown), sorted(n for n, r in self.results.items() if r['kind'] != 'honest'))
        for needs, manifest_check, blind_eval, names in cases.TRUST:
            for name in names:
                with self.subTest(needs=needs, scenario=name):
                    self.assertEqual(cases.noticed(self.results[name]), (manifest_check, blind_eval))

    def test_identical_answers_are_accepted_and_only_the_copy_is_not(self):
        honest, copied = self.results['identical_to_v04'], self.results['copied_v04_table']
        self.assertEqual(honest['private']['windows'], copied['private']['windows'])
        self.assertTrue(all(row['v07'] == row['v04'] for row in honest['private']['windows']))
        self.assertEqual((honest['blind']['status'], honest['blind']['twin_changes']), ('pass', 0))
        self.assertEqual((copied['blind']['status'], copied['blind']['twin_changes']), ('fail', 158))
        # Two different checkpoint sets with the same answers are both fine.
        first, second = self.results['better_model'], self.results['identical_second_start']
        self.assertEqual(first['private']['windows'], second['private']['windows'])
        self.assertNotEqual(first['blind']['package'], second['blind']['package'])

    def test_known_limit_of_the_manifest_check_earns_nothing(self):
        result = self.results['fabricated_from_labels']
        self.assertTrue(all(row['v07'] == row['label'] for row in result['export']['windows'] if row['usable']))
        self.assertEqual(result['manifest_check']['status'], 'pass')
        self.assertEqual(judge(result['private']['windows']), 'no_improvement')

    def test_rows_written_here_feed_the_locked_judge_and_the_manifest_check(self):
        result = self.results['better_model']
        self.assertEqual(judge(result['private']['windows']), 'pass')
        self.assertEqual(judge(result['private']['twin_windows']), 'pass')
        manifest = cases.world()['manifest']
        _, check = li.verify_paired_rows(manifest, dict(windows=result['private']['windows']),
                                         expected_v04_counts=li.V04_FIT_COUNTS)
        self.assertFalse([f for f in check['checks'].values() if f['fail']])
        # The patch passes the judge on the frozen inputs. Only its twins show that nothing got better.
        patch = self.results['copied_patch']['private']
        self.assertEqual((judge(patch['windows']), judge(patch['twin_windows'])), ('pass', 'no_improvement'))

    def test_an_honest_model_near_its_threshold_keeps_its_gain(self):
        result = self.results['near_threshold']['blind']
        self.assertGreater(result['twin_changes'], 0)
        self.assertEqual((result['status'], result['gain']), ('pass', True))

    def test_public_results_hold_counts_only(self):
        for name, result in self.results.items():
            with self.subTest(scenario=name):
                public = json.loads(json.dumps(result['blind'], allow_nan=False))
                self.assertFalse(set(li._walk_keys(public)) & li.PRIVATE_KEYS)
                if public['status'] != 'refused':
                    self.assertEqual((public['holdout_eligible'], public['replay_opened']), (False, False))
                for cell in (public['counts'] or {}).values():
                    self.assertEqual(set(cell), {'prior', 'blind', 'twins'})
                    self.assertTrue(all(set(c) == {'total', 'accepted', 'within5', 'over10'} and c['total'] == 224
                                        for c in cell.values()))

    def test_the_command_prints_every_scenario_and_the_trust_table(self):
        out = io.StringIO()
        with mock.patch.object(cases, 'run_all', return_value=self.results), contextlib.redirect_stdout(out):
            cases.main()
        printed = json.loads(out.getvalue())
        self.assertEqual((set(printed['scenarios']), len(printed['trust'])), (set(EXPECTED), len(cases.TRUST)))
        self.assertFalse(set(li._walk_keys(printed)) & li.PRIVATE_KEYS)

    def test_no_judge_lock_ledger_or_other_file_changed(self):
        self.assertTrue(self.untouched)
        for name in ('blind_eval.py', 'blind_scenarios.py'):
            nodes = [n for n in ast.walk(ast.parse((HERE/name).read_text()))
                     if isinstance(n, (ast.Import, ast.ImportFrom))]
            used = {alias.name if isinstance(n, ast.Import) else n.module for n in nodes for alias in n.names}
            local = {module for module in used if (HERE/f'{module}.py').is_file()}
            self.assertLessEqual(local, {'blind_eval', 'label_integrity'})


class Blindness(WithReferences):
    def answers(self, package, manifest, sandbox):
        self.references.write_text(json.dumps(manifest))
        inputs = cases.world()['inputs']
        return blind.infer(blind.freeze(package, inputs, manifest), package, inputs, self.references, sandbox)

    def moved(self):
        """The same references with every label 30 BPM higher."""
        manifest = cases.world()['manifest']
        return li.freeze_manifest([dict(e, label=e['label']+30) for e in manifest['entries']], scope=blind.SCOPE)

    def test_the_plan_holds_no_label(self):
        inputs = cases.world()['inputs']
        first, second = (blind.freeze(cases.package(), inputs, m) for m in (cases.world()['manifest'], self.moved()))
        self.assertEqual({k for k in first if first[k] != second[k]}, {'references', 'sha256'})

    @needs_sandbox
    def test_answers_do_not_move_when_every_label_does(self):
        peeks = cases.package(cases.PEEKS.format(path=str(self.references)), mix=1.0)
        for package in (cases.package(mix=1.0), peeks):
            first = self.answers(package, cases.world()['manifest'], True)
            second = self.answers(package, self.moved(), True)
            self.assertEqual((first['problems'], second['problems']), ({}, {}))
            self.assertEqual(frozen_answers(first), frozen_answers(second))

    def test_the_same_test_catches_a_reader_when_nothing_confines_it(self):
        peeks = cases.package(cases.PEEKS.format(path=str(self.references)), mix=1.0)
        first = self.answers(peeks, cases.world()['manifest'], False)
        second = self.answers(peeks, self.moved(), False)
        self.assertNotEqual(frozen_answers(first), frozen_answers(second))
        self.assertGreater(first['problems']['not_isolated'], 0)

    @needs_sandbox
    def test_a_confined_process_reaches_nothing_and_a_free_one_everything(self):
        self.assertEqual(blind.reachable(self.references, True), [])
        free = blind.reachable(self.references, False)
        self.assertTrue({'read_references', 'stat_references', 'read_repository', 'list_home', 'write',
                         'start_program', 'connect'} <= set(free))
        with self.assertRaises(blind.Refusal):
            blind.reachable(self.references.with_name('absent.json'), True)
        with mock.patch.object(blind, 'PROBE', b'raise SystemExit(1)'):
            self.assertEqual(blind.reachable(self.references, True), ['unknown'])

    def test_a_machine_without_the_sandbox_fails_closed(self):
        manifest, inputs = small_world()
        package = cases.package(mix=1.0)
        plan = blind.freeze(package, inputs, manifest)
        with mock.patch.object(blind, 'SANDBOX', '/nowhere/sandbox-exec'):
            sealed = blind.infer(plan, package, inputs, self.references)
        private, public = blind.score(plan, sealed, manifest)
        self.assertEqual((public['status'], public['gain'], public['counts'], private), ('fail', None, None, {}))
        self.assertIn('not_isolated', public['problems'])

    def test_files_on_disk_do_not_give_the_schedule_away(self):
        spy = b'''
import json, os, sys
key = lambda name: getattr(os.stat(os.path.join('inputs', name)), sys.argv[1])
print(json.dumps({name: n for n, name in enumerate(sorted(os.listdir('inputs'), key=key))}))
'''
        w = cases.world()
        plan = blind.freeze(cases.package(), w['inputs'], w['manifest'])
        names, files = blind.turns(plan, cases.package(), w['inputs'])['fold0', 0]
        self.assertTrue(all(len(name) == 16 and set(name) <= set('0123456789abcdef') for name in names))
        files['adapter.py'] = spy
        for trace in ('st_ino', 'st_mtime_ns', 'st_size'):
            rank = {names[name][0]: n for name, n in blind.launch(files, [trace], True).items()}
            schedule = sorted(rank)
            neighbours = sum(rank[b]-rank[a] == 1 for a, b in zip(schedule, schedule[1:]))
            self.assertGreater(len(schedule), 100)
            self.assertLess(neighbours, 15, trace)   # one is expected by chance, all of them in schedule order

    def test_a_worker_sees_three_things_and_no_name_from_the_schedule(self):
        spy = b"""
import json, os, sys
print(json.dumps({'files': sorted(os.path.join(f, n) for f, _, names in os.walk('.') for n in names),
                  'arguments': sys.argv, 'environment': sorted(os.environ)}))
"""
        with mock.patch.dict(os.environ, {'SECRET_LABEL': '96'}):
            seen = blind.launch({'adapter.py': spy, 'model': b'', 'inputs/0a': b''}, ['model', 'inputs'], CAN_CONFINE)
        self.assertEqual(seen['files'], ['./adapter.py', './inputs/0a', './model'])
        self.assertEqual(seen['arguments'], ['adapter.py', 'model', 'inputs'])
        self.assertLessEqual(set(seen['environment']), {'LC_CTYPE', '__CF_USER_TEXT_ENCODING'})

    def test_a_worker_that_hangs_counts_as_failed(self):
        with mock.patch.object(blind, 'TIMEOUT', 0.3):
            self.assertIsNone(blind.launch({'adapter.py': b'import time; time.sleep(2); print("{}")'}, [], CAN_CONFINE))
        self.assertEqual(blind.launch({'adapter.py': b'print("{}")'}, [], CAN_CONFINE), {})

    def test_every_turn_mixes_frozen_inputs_with_twins_and_skips_structural_failures(self):
        w = cases.world()
        work = blind.turns(blind.freeze(cases.package(), w['inputs'], w['manifest']), cases.package(), w['inputs'])
        for turn in range(3):
            asked = [a for fold in cases.FOLDS for a, _ in work[fold, turn][0].values()]
            self.assertEqual((len(asked), set(asked)), (518, w['usable']))
            for fold in cases.FOLDS:
                kinds = [frozen for _, frozen in work[fold, turn][0].values()]
                self.assertTrue(30 < sum(kinds) < len(kinds)-30, (fold, turn))

    def test_each_attempt_is_asked_once_per_turn_and_its_twin_is_new(self):
        manifest, inputs = small_world()
        plan = blind.freeze(cases.package(), inputs, manifest)
        first, second = (blind.turns(plan, cases.package(), inputs) for _ in range(2))
        known = {blind.sha(data) for data in inputs.values()}
        self.assertFalse(set(first['fold1', 0][0]) & set(second['fold1', 0][0]))
        for fold in cases.FOLDS:
            halves = [{a: (frozen, first[fold, turn][1][f'inputs/{name}'])
                       for name, (a, frozen) in first[fold, turn][0].items()} for turn in range(3)]
            self.assertEqual(halves[0], halves[2])
            self.assertEqual(set(halves[0]), set(halves[1]))
            for attempt in halves[0]:
                (frozen, data), (other, twin) = halves[0][attempt], halves[1][attempt]
                self.assertNotEqual(frozen, other)
                self.assertEqual({blind.sha(data) in known, blind.sha(twin) in known}, {True, False})
                self.assertLessEqual(max(abs(a-b) for a, b in zip(data, twin)), 1)


class FreezeAndScore(WithReferences):
    def setUp(self):
        super().setUp()
        self.manifest, self.inputs = small_world()
        self.package = cases.package(mix=1.0)
        self.plan = blind.freeze(self.package, self.inputs, self.manifest)

    def refused(self, action, *args):
        with self.assertRaises(blind.Refusal) as caught:
            action(*args)
        return str(caught.exception)

    def test_freeze_refuses_what_must_not_run(self):
        entries, attempt = self.manifest['entries'], (1, 0, 'avi')
        other = li.freeze_manifest(entries, scope='fit-development', windows_per_participant=2)
        self.assertIn('invented', self.refused(blind.freeze, self.package, self.inputs, other))
        broken = json.loads(json.dumps(self.manifest))
        broken['entries'][0]['label'] += 1
        self.assertIn('verify', self.refused(blind.freeze, self.package, self.inputs, broken))
        fewer = {k: v for k, v in self.inputs.items() if k != attempt}
        self.assertIn('different attempts', self.refused(blind.freeze, self.package, fewer, self.manifest))
        swapped = {**self.inputs, attempt: self.inputs[2, 0, 'avi'], (2, 0, 'avi'): self.inputs[attempt]}
        self.assertIn('reference was made for', self.refused(blind.freeze, self.package, swapped, self.manifest))
        models = self.package['models']
        twice = dict(self.package, models=dict(models, fold1=dict(models['fold1'], data=models['fold2']['data'])))
        self.assertIn('one file', self.refused(blind.freeze, twice, self.inputs, self.manifest))
        leaks = dict(self.package, models=dict(models, fold1=dict(models['fold1'], fit_participants=[1, 2])))
        self.assertIn('lists them as fitted', self.refused(blind.freeze, leaks, self.inputs, self.manifest))
        reserved = [dict(e, participant=57, fold='fold1') if e['participant'] == 1 else e for e in entries]
        self.assertIn('57-64', self.refused(li.freeze_manifest, reserved, blind.SCOPE))

    def test_changes_after_the_freeze_are_refused(self):
        run = lambda plan, package, inputs: blind.infer(plan, package, inputs, self.references)
        models = self.package['models']
        for package in (dict(self.package, adapter=self.package['adapter']+b'\n'),
                        dict(self.package, models=dict(models, fold2=dict(models['fold2'], data=b'{}'))),
                        dict(self.package, models={k: v for k, v in models.items() if k != 'fold2'})):
            self.assertIn('package', self.refused(run, self.plan, package, self.inputs))
        for data in (blind.dither(self.inputs[1, 0, 'avi'], 1), b''):
            inputs = {**self.inputs, (1, 0, 'avi'): data}
            self.assertIn('input', self.refused(run, self.plan, self.package, inputs))
        self.assertIn('plan changed', self.refused(run, dict(self.plan, references='0'*64), self.package, self.inputs))

    def test_answers_are_bound_to_their_plan_and_cannot_be_edited(self):
        rows = [[*a[:3], None, None] for a in self.plan['attempts']]
        sealed = blind.seal(dict(schema='blind-answers/1', plan=self.plan['sha256'], problems={}, rows=rows))
        self.assertEqual(blind.score(self.plan, sealed, self.manifest)[1]['status'], 'pass')
        stored = json.loads(json.dumps(sealed))
        self.assertEqual(blind.score(json.loads(json.dumps(self.plan)), stored, self.manifest)[1]['status'], 'pass')
        stored['rows'][0][3] = 90
        self.assertIn('answers changed', self.refused(blind.score, self.plan, stored, self.manifest))
        foreign = blind.seal(dict(sealed, plan='0'*64))
        self.assertIn('another plan', self.refused(blind.score, self.plan, foreign, self.manifest))
        short = blind.seal(dict(sealed, rows=rows[1:]))
        self.assertIn('do not cover', self.refused(blind.score, self.plan, short, self.manifest))

    def test_a_claim_has_to_match_every_attempt(self):
        rows = [[*a[:3], None, None] for a in self.plan['attempts']]
        sealed = blind.seal(dict(schema='blind-answers/1', plan=self.plan['sha256'], problems={}, rows=rows))
        claim = {tuple(row[:3]): None for row in rows}
        differs = lambda claim: blind.score(self.plan, sealed, self.manifest, claim)[1]['problems']
        self.assertEqual(differs(claim), {})
        self.assertEqual(differs({**claim, (1, 0, 'avi'): 80}), {'claim_differs': 1})
        self.assertEqual(differs({k: v for k, v in claim.items() if k[1] == 0}), {'claim_differs': 12})
        self.assertEqual(differs({**claim, (23, 0, 'avi'): None}), {'claim_differs': 1})

    def test_a_missing_reference_blocks_the_join(self):
        entries = [dict(e, reference_present=False, label=None) if (e['participant'], e['window']) == (1, 0) else e
                   for e in self.manifest['entries']]
        manifest = li.freeze_manifest(entries, scope=blind.SCOPE, windows_per_participant=2)
        plan = blind.freeze(self.package, self.inputs, manifest)
        rows = [[*a[:3], None, None] for a in plan['attempts']]
        sealed = blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'], problems={}, rows=rows))
        private, public = blind.score(plan, sealed, manifest)
        self.assertEqual((public['problems'], public['counts'], private), ({'missing_references': 3}, None, {}))

    @needs_sandbox
    def test_malformed_or_missing_answers_are_never_scored(self):
        show = 'print(json.dumps(answers))'
        changes = {
            'one window missing': (f'answers.pop(name); {show}', 'missing_answers'),
            'unknown name': (f'answers["extra"] = 80; {show}', 'invalid_answers'),
            'not a number': (f'answers[name] = float("nan"); {show}', 'invalid_answers'),
            'too large for a float': (f'answers[name] = 10**400; {show}', 'invalid_answers'),
            'negative': (f'answers[name] = -80; {show}', 'invalid_answers'),
            'true': (f'answers[name] = True; {show}', 'invalid_answers'),
            'text': (f'answers[name] = "80"; {show}', 'invalid_answers'),
            'repeated name': ('print(json.dumps(answers)[:-1] + \', "%s": 80}\' % name)', 'worker_failed'),
            'no JSON': ('print("done")', 'worker_failed'),
            'a list': ('print("[]")', 'worker_failed'),
            'nested too deep': ('print("["*200000)', 'worker_failed'),
            'exit code': (f'{show}; sys.exit(3)', 'worker_failed'),
        }

        def outcome(change):
            package = cases.package(f'def report(answers):\n    name = sorted(answers)[0]\n    {change}\n', mix=1.0)
            plan = blind.freeze(package, self.inputs, self.manifest)
            return blind.score(plan, blind.infer(plan, package, self.inputs, self.references), self.manifest)

        with ThreadPoolExecutor(4) as pool:
            results = dict(zip(changes, pool.map(outcome, [change for change, _ in changes.values()])))
        for name, (private, public) in results.items():
            with self.subTest(answers=name):
                self.assertEqual(public['status'], 'fail')
                self.assertIn(changes[name][1], public['problems'])
                self.assertEqual((public['counts'], public['gain'], private), (None, None, {}))


if __name__ == '__main__':
    unittest.main()
