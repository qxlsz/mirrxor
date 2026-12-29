"""Grouped development audit on synthetic windows laid out to the tracked v0.4 counts."""
import json
from pathlib import Path
import unittest

import development
import fixtures
import temporal_audit as audit

LOCK = fixtures.LOCK
CFG = development.config(LOCK)
FROZEN = development.published()


def baseline():
    slots = [(p, w) for w in range(8) for p in LOCK['fit']]
    windows = []
    for codec in LOCK['codecs']:
        cell = FROZEN['groups'][codec]
        errors = [(-1) ** i * (i % 5) for i in range(cell['within5'])]
        errors += [7]*(cell['accepted']-cell['within5']-cell['over10'])
        errors += [(-1) ** i * 20 for i in range(cell['over10'])] + [None]*cell['abstained']
        for (person, slot), error in zip(slots, errors):
            truth = fixtures.label(person, slot)
            windows.append(dict(group=development.fold(person), participant=person, window=slot,
                                codec=codec, label=truth, bpm=None if error is None else truth+error))
    return dict(windows=windows, controls=[])


def candidate(source):
    controls = [dict(group='development', kind=kind, seed=seed,
                     bpm=int(kind) if kind in LOCK['positives'] else None)
                for kind in LOCK['kinds'] for seed in development.SEEDS]
    return dict(windows=[dict(r) for r in source['windows']], controls=controls)


def status(result):
    return {k: v['status'] for k, v in result['checks'].items()}


class Development(unittest.TestCase):
    def setUp(self):
        self.base = baseline()
        self.cand = candidate(self.base)

    def run_audit(self, **kw):
        return development.audit_development(self.base, self.cand, LOCK, **kw)

    def test_folds_cover_fit_once(self):
        ranks = sorted(p for members in CFG['groups'].values() for p in members)
        self.assertEqual(ranks, LOCK['fit'])
        self.assertEqual(sum(len(m) for m in CFG['groups'].values())*8, 224)

    def test_tracked_counts_are_the_v04_selection_table(self):
        text = (Path(audit.HERE).parent/'pulse'/'V04.md').read_text()
        for label, codec in (('Original', 'avi'), ('CRF 28', '28'), ('CRF 43', '43')):
            c = FROZEN['groups'][codec]
            self.assertIn(f'| {c["accepted"]}, {c["within5"]}, {c["over10"]} |',
                          next(line for line in text.splitlines() if line.startswith(f'| {label} |')))
        self.assertEqual(set(FROZEN['controls']), set(LOCK['kinds']))

    def test_copy_of_baseline_is_no_improvement(self):
        result, public = self.run_audit()
        self.assertEqual(result['verdict'], 'no_improvement')
        self.assertEqual(status(result)['baseline_replay'], 'pass')
        self.assertEqual(public['groups']['combined']['avi']['single'],
                         dict(total=224, accepted=101, abstained=123, within5=95, over10=1))
        self.assertIs(public['holdout_eligible'], False)
        self.assertNotIn('"participant"', json.dumps(public))

    def test_corrected_errors_pass(self):
        for row in self.cand['windows']:
            if row['bpm'] is not None and abs(fixtures.error(row)) > 10:
                row['bpm'] = row['label']
        self.assertEqual(self.run_audit()[0]['verdict'], 'pass')

    def test_more_errors_and_false_accepts_fail(self):
        for row in [r for r in self.cand['windows'] if r['bpm'] is None][:9]:
            row['bpm'] = row['label']+30
        for row in self.cand['controls'][100:108]:
            row['bpm'] = 77
        result, _ = self.run_audit()
        self.assertEqual((status(result)['over10'], status(result)['noise']), ('fail', 'fail'))
        self.assertEqual(result['verdict'], 'fail')

    def test_missing_mixed_noise_controls_fail(self):
        self.cand['controls'] = [r for r in self.cand['controls'] if not r['kind'].startswith('mix')]
        result, _ = self.run_audit()
        self.assertEqual(status(result)['noise'], 'fail')

    def test_replay_and_holdout_participants_are_refused(self):
        for rank in (23, 49, 57, 3):
            self.setUp()
            self.cand['windows'][0]['participant'] = rank
            with self.assertRaises(audit.Refusal):
                self.run_audit()

    def test_participant_scored_by_the_wrong_fold(self):
        for row in fixtures.rows(self.cand, participant=8):
            row['group'] = 'fold1'
        self.assertEqual(status(self.run_audit()[0])['disjoint_splits'], 'fail')

    def test_baseline_must_reproduce_tracked_counts(self):
        next(r for r in self.base['windows'] if r['bpm'] is None)['bpm'] = 100
        self.assertEqual(status(self.run_audit()[0])['baseline_replay'], 'fail')

    def test_reported_log_is_compared_with_recomputed_counts(self):
        cell = lambda c: dict(accepted=c['accepted'], within5=c['within5'], over10=c['over10'])
        log = {codec: dict(v04=cell(c), temporal=cell(c), matched_mae=dict(count=c['accepted']))
               for codec, c in FROZEN['groups'].items()}
        log['controls'] = {k: dict(accepted=100*(k in LOCK['positives']), exact=100*(k in LOCK['positives']))
                           for k in LOCK['kinds']}
        self.assertEqual(status(self.run_audit(reported=log)[0])['aggregate_integrity'], 'pass')
        log['28']['temporal']['over10'] += 1
        del log['controls']['mix50']
        result, _ = self.run_audit(reported=log)
        self.assertEqual((status(result)['aggregate_integrity'], status(result)['noise']), ('fail', 'fail'))


if __name__ == '__main__':
    unittest.main()
