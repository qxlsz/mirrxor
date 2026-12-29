"""Regression checks on the published Pulse v0.3 aggregates, documents and split constants.

Reads tracked public files only. Nothing from pulse/ is imported.
"""
import ast
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import unittest

import pulse_audit as audit

HERE = Path(__file__).resolve().parent
PULSE = HERE.parent / 'pulse'
DATA = json.loads((PULSE/'expanded-results.json').read_text())
PINNED = json.loads((HERE/'v03-report.json').read_text())
PRIVATE = re.compile(r'\.(avi|mp4|webm|mov|y4m|wav|npy|npz|csv|pth|pt|onnx|safetensors|raw|bin|log)$')


def literal(path, names, scope=None):
    """Evaluate simple list assignments without importing the module."""
    scope = dict(scope or {})
    allowed = (ast.List, ast.Starred, ast.Call, ast.Name, ast.Constant, ast.BinOp, ast.Add,
               ast.Load)
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and getattr(node.targets[0], 'id', None) in names:
            for part in ast.walk(node.value):
                assert isinstance(part, allowed), ast.dump(part)
                assert not isinstance(part, ast.Name) or part.id in ('range', 'list', *scope)
            scope[node.targets[0].id] = eval(compile(ast.Expression(node.value), str(path), 'eval'),
                                             {'__builtins__': {}, 'range': range, 'list': list}, scope)
    return scope


class Verdict(unittest.TestCase):
    def setUp(self):
        self.report = audit.audit_aggregates(DATA)
        self.status = {k: v['status'] for k, v in self.report['checks'].items()}

    def where(self, check, level):
        return [f['where'] for f in self.report['checks'][check]['findings'] if f['level'] == level]

    def test_pinned_report(self):
        self.assertEqual(self.report, PINNED)

    def test_candidate_added_errors_over_10(self):
        self.assertEqual(self.where('over10', 'fail'),
                         ['fresh/avi', 'fresh/28', 'fresh/43', 'replay/28', 'replay/43'])
        self.assertEqual(self.where('over10', 'warn'), ['replay/avi'])
        self.assertEqual(self.report['verdict'], 'fail')

    def test_no_coverage_collapse(self):
        self.assertEqual(self.status['coverage'], 'pass')
        for group in audit.GROUPS:
            for cell in DATA[group].values():
                self.assertGreater(cell['candidate']['accepted'], cell['prior']['accepted'])
                self.assertGreaterEqual(cell['candidate']['people_with_output'],
                                        cell['prior']['people_with_output'])

    def test_all_window_yield_never_fell(self):
        self.assertEqual(self.where('all_window_yield', 'fail'), [])
        self.assertEqual(self.where('all_window_yield', 'warn'), ['fresh/43'])
        for group in audit.GROUPS:
            for cell in DATA[group].values():
                self.assertGreaterEqual(cell['candidate']['within5'], cell['prior']['within5'])

    def test_noise(self):
        self.assertEqual(self.status['noise'], 'pass')
        for group in ('fresh_controls', 'replay_controls'):
            self.assertEqual(set(DATA[group]), set(audit.NEGATIVES + audit.POSITIVES))
            for kind in audit.NEGATIVES:
                self.assertEqual(DATA[group][kind]['candidate'], dict(total=100, accepted=0))
            for kind in audit.POSITIVES:
                for model in ('prior', 'candidate'):
                    self.assertEqual(DATA[group][kind][model], dict(total=100, accepted=100, mae=0))
        # The baseline misses the shared-noise target in every cell, so the gate has teeth.
        swapped = audit.audit_aggregates(DATA, base_key='candidate', cand_key='prior')
        failing = [f['where'] for f in swapped['checks']['noise']['findings']]
        self.assertEqual(failing, [f'{g}/{k}' for g in ('fresh_controls', 'replay_controls')
                                   for k in audit.SHARED])

    def test_integrity(self):
        found = self.report['checks']['aggregate_integrity']['findings']
        self.assertEqual([(f['level'], f['where']) for f in found], [('warn', 'fresh/43/candidate')])

    def test_aggregates_cannot_show_splits_or_pairing(self):
        self.assertEqual(self.status['disjoint_splits'], 'not_run')
        self.assertEqual(self.status['paired_encodes'], 'not_run')


class Arithmetic(unittest.TestCase):
    def test_denominators(self):
        people = dict(fresh=len(audit.SPLITS['fresh']), replay=len(audit.SPLITS['replay']))
        for group, n in people.items():
            self.assertEqual(set(DATA[group]), set(audit.CODECS))
            for cell in DATA[group].values():
                for model in ('prior', 'candidate'):
                    self.assertEqual(cell[model]['total'], n*audit.WINDOWS)

    def test_error_sums_are_whole_bpm(self):
        sums = {}
        for group in audit.GROUPS:
            for codec, cell in DATA[group].items():
                for model in ('prior', 'candidate'):
                    row = cell[model]
                    if row['mae'] is not None:
                        total = row['mae']*row['accepted']
                        self.assertAlmostEqual(total, round(total), places=9)
                        sums[group, codec, model] = round(total)
                    if cell['matched_mae'][model] is not None:
                        part = cell['matched_mae'][model]*cell['matched']
                        self.assertAlmostEqual(part, round(part), places=9)
        self.assertEqual(sums['fresh', '28', 'candidate'], 82)
        self.assertEqual(sums['replay', '28', 'candidate'], 214)

    def test_tampering_is_detected(self):
        def broken(edit):
            data = copy.deepcopy(DATA)
            edit(data)
            return [f for f in audit.check_integrity(data) if f['level'] == 'fail']

        cell = lambda d: d['fresh']['28']
        edits = dict(
            coverage=lambda d: cell(d)['candidate'].update(coverage=.5),
            yield5=lambda d: cell(d)['candidate'].update(yield5=16/20),
            accepted_only_denominator=lambda d: cell(d)['candidate'].update(total=20),
            hidden_errors=lambda d: cell(d)['candidate'].update(over10=0),
            mae=lambda d: cell(d)['candidate'].update(mae=1.),
            counts=lambda d: cell(d)['candidate'].update(within5=19),
            people=lambda d: cell(d)['candidate'].update(people_with_output=2),
            matched=lambda d: cell(d).update(matched=8),
            new_over10=lambda d: cell(d).update(new_over10=4),
            matched_mae=lambda d: cell(d)['matched_mae'].update(candidate=20.),
            singleton=lambda d: d['replay']['43']['prior'].update(mae=12.),
            codec_totals=lambda d: [d['replay']['43'][m].update(total=72, coverage=a/72, yield5=w/72)
                                    for m, a, w in (('prior', 1, 0), ('candidate', 3, 1))],
            control=lambda d: d['fresh_controls']['shared']['candidate'].update(accepted=101),
            control_mae=lambda d: d['fresh_controls']['white']['candidate'].update(mae=0.),
        )
        self.assertEqual(broken(lambda d: None), [])
        for name, edit in edits.items():
            self.assertTrue(broken(edit), name)


class Documents(unittest.TestCase):
    TEXT = (PULSE/'EXPANDED.md').read_text()

    def test_results_table(self):
        names = {'Original': 'avi', 'CRF 28': '28', 'CRF 43': '43'}
        rows = re.findall(r'^\| (Fresh|Replay) \| ([^|]+) \| (.+) \|$', self.TEXT, re.M)
        self.assertEqual(len(rows), 6)
        for group, codec, rest in rows:
            cell = DATA[group.lower()][names[codec.strip()]]
            accepted, coverage, mae, over, within = [c.strip().split(' → ') for c in rest.split(' | ')]
            for i, model in enumerate(('prior', 'candidate')):
                row = cell[model]
                self.assertEqual(int(accepted[i]), row['accepted'])
                self.assertEqual(float(coverage[i].rstrip('%')), round(row['coverage']*100 + 1e-9, 1))
                self.assertEqual(int(over[i]), row['over10'])
                self.assertEqual(within[i], f"{row['within5']}/{row['total']}")
                if mae[i] in ('—', 'withheld'):
                    self.assertIsNone(row['mae'])
                    self.assertEqual(row['accepted'], mae[i] == 'withheld')
                else:
                    self.assertEqual(mae[i], f"{row['mae']:.2f}")

    def test_headline_claims(self):
        fresh = DATA['fresh']
        text = ' '.join(self.TEXT.split())
        self.assertIn('yielded 16/128 within 5 BPM versus 7/128', text)
        for model, n in (('candidate', 16), ('prior', 7)):
            self.assertEqual(fresh['28'][model]['within5'] + fresh['43'][model]['within5'], n)
        self.assertEqual(fresh['43']['candidate']['within5'], 0)
        self.assertIn('four compressed errors over 10 BPM versus zero, plus one on original', text)
        self.assertEqual([fresh[c]['candidate']['over10'] for c in audit.CODECS], [1, 3, 1])
        self.assertEqual([fresh[c]['prior']['over10'] for c in audit.CODECS], [0, 0, 0])
        self.assertIn('Every such fresh error was a prior abstention', text)
        for cell in fresh.values():
            self.assertEqual(cell['new_over10'], cell['candidate']['over10'])
        self.assertIn('Both CRF 43 readings came from one person', text)
        self.assertEqual(fresh['43']['candidate']['people_with_output'], 1)
        self.assertIn('On the seven fresh CRF 28 windows both models accepted, both had 0.57', text)
        self.assertEqual(fresh['28']['matched'], 7)
        self.assertIn('On the 21 common originals both had 0.33', text)
        self.assertEqual(fresh['avi']['matched'], 21)
        self.assertIn('**12 to 0 of 100 fresh**, and **21 to 0 of 100 replay**', text)
        self.assertIn('prior counts were 15, 13, 11 fresh and 13, 12, 17 replay', text)
        for group, counts in (('fresh_controls', [12, 15, 13, 11]), ('replay_controls', [21, 13, 12, 17])):
            self.assertEqual([DATA[group][k]['prior']['accepted'] for k in audit.SHARED], counts)

    def test_replay_matches_original_v03_release(self):
        old = json.loads((PULSE/'results.json').read_text())['new']
        for codec in audit.CODECS:
            mine, theirs = DATA['replay'][codec]['prior'], old[codec]
            for key in ('total', 'accepted', 'coverage', 'people_with_output'):
                self.assertEqual(mine[key], theirs[key], (codec, key))
            if theirs['errors']:
                for key in ('mae', 'within5', 'over10'):
                    self.assertEqual(mine[key], theirs['errors']['pulse'][key], (codec, key))
            else:
                self.assertIsNone(mine['mae'])
        controls = json.loads((PULSE/'controls.json').read_text())
        for kind, row in controls.items():
            self.assertEqual(DATA['replay_controls'][kind]['prior'], row, kind)


class Protocol(unittest.TestCase):
    def test_split_constants(self):
        first = literal(PULSE/'prepare.py', ('TRAIN', 'TEST', 'REPLAY'))
        second = literal(PULSE/'expand.py', ('FIT', 'FRESH'), dict(TRAIN=first['TRAIN']))
        self.assertEqual(second['FIT'], audit.SPLITS['fit'])
        self.assertEqual(second['FRESH'], audit.SPLITS['fresh'])
        self.assertEqual(first['TEST'], audit.SPLITS['replay'])
        self.assertEqual(first['REPLAY'], audit.SPLITS['pilot'])
        self.assertIn('REPLAY = TEST', (PULSE/'expand.py').read_text())

    def test_groups_are_disjoint(self):
        everyone = [p for members in audit.SPLITS.values() for p in members]
        self.assertEqual(sorted(everyone), list(range(1, 49)))
        self.assertEqual([len(audit.SPLITS[k]) for k in ('fit', 'fresh', 'replay', 'pilot')], [28, 8, 10, 2])
        self.assertEqual(audit.check_records({}, audit.SPLITS), [])

    def test_control_seeds_are_disjoint(self):
        fresh, replay = audit.SEEDS['fresh'], audit.SEEDS['replay']
        self.assertEqual((len(fresh), len(replay)), (100, 100))
        self.assertFalse(set(fresh) & set(replay))
        self.assertGreaterEqual(min(*fresh, *replay), 9000)  # development stays below 9000
        source = (PULSE/'compare_expanded.py').read_text()
        self.assertIn('fresh_controls=controls(range(10000, 10100), models)', source)
        self.assertIn('replay_controls=controls(range(9000, 9100), models)', source)

    def test_frozen_sources(self):
        checked = 0
        for manifest in ('freeze.sha256', 'expanded.sha256'):
            for line in (PULSE/manifest).read_text().splitlines():
                digest, name = line.split()
                path = PULSE/name
                if path.exists():
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, name)
                    checked += 1
                else:
                    self.assertTrue(name.startswith('.private/') or PRIVATE.search(name), name)
        self.assertEqual(checked, 16)


class Hygiene(unittest.TestCase):
    def test_nothing_private_is_tracked(self):
        try:
            files = subprocess.check_output(['git', 'ls-files'], cwd=HERE.parent, text=True).split('\n')
        except (OSError, subprocess.CalledProcessError):
            self.skipTest('not a git checkout')
        bad = [f for f in files if PRIVATE.search(f) or '.private/' in f]
        self.assertEqual(bad, [])
        mine = sorted(f for f in files if f.startswith('audit/'))
        self.assertTrue(all(f.endswith(('.py', '.md', '.json')) for f in mine), mine)

    def test_audit_is_standalone(self):
        for path in HERE.glob('*.py'):
            for node in ast.walk(ast.parse(path.read_text())):
                names = ([a.name for a in node.names] if isinstance(node, ast.Import) else
                         [node.module] if isinstance(node, ast.ImportFrom) else [])
                for name in names:
                    self.assertNotIn(name.split('.')[0], ('numpy', 'pulse', 'candidate', 'controls',
                                                          'train', 'expand', 'compare_expanded'), path)


if __name__ == '__main__':
    unittest.main()
