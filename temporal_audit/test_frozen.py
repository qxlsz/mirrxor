"""Lock, pins and the locked gates replayed on tracked public aggregates. No private data."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import pulse_audit as base
import temporal_audit as audit

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
LOCK = audit.load_lock()
VENDORED = 'aed1cceb7b1ef1f9577514a71d21906e0d823a900ad3887704e62744ea06f74e'


def git(*args):
    try:
        done = subprocess.run(['git', '-C', str(REPO), *args], capture_output=True)
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


class Lock(unittest.TestCase):
    def test_manifest_covers_the_evaluator(self):
        listed = [line.split()[1] for line in (HERE/'lock.sha256').read_text().splitlines()]
        self.assertEqual(listed, list(audit.LOCKED))
        self.assertRegex(LOCK['id'], '^[0-9a-f]{64}$')

    def test_vendored_audit_is_unchanged(self):
        self.assertEqual(audit.digest(HERE/'pulse_audit.py'), VENDORED)
        blob = git('show', LOCK['pins']['audit_commit']+':audit/pulse_audit.py')
        if blob is None:
            self.skipTest('audit commit is not in this object store')
        self.assertEqual(blob, (HERE/'pulse_audit.py').read_bytes())

    def test_ranks_are_partitioned_and_holdout_is_reserved(self):
        parts = [LOCK['fit'], LOCK['pilot'], *LOCK['groups'].values(),
                 sorted(LOCK['reserved']['participants'])]
        ranks = [p for part in parts for p in part]
        self.assertEqual(sorted(ranks), list(range(1, 65)))
        self.assertEqual(len(LOCK['fit']), 28)
        self.assertEqual(sorted(LOCK['reserved']['participants']), list(range(57, 65)))
        self.assertEqual(LOCK['reserved']['seeds'], range(12000, 12100))
        self.assertEqual(LOCK['fit'], base.SPLITS['fit'])
        used = [s for r in LOCK['control_seeds'].values() for s in r]
        self.assertEqual(len(set(used)), 300)
        self.assertFalse(set(used) & set(LOCK['reserved']['seeds']))
        self.assertEqual(tuple(LOCK['negatives']), base.NEGATIVES)
        self.assertEqual(tuple(LOCK['positives']), base.POSITIVES)
        self.assertEqual(tuple(LOCK['codecs']), base.CODECS)

    def test_baseline_freezes_are_the_recorded_commits(self):
        if not (REPO/'pulse'/'RESULTS-v04.md').is_file():
            self.skipTest('isolated export without the v0.4 report')
        text = (REPO/'pulse'/'RESULTS-v04.md').read_text()
        for name in ('single', 'offline'):
            self.assertIn(LOCK['baselines'][name]['freeze'][:7], text)
            self.assertTrue(LOCK['baselines'][name]['required'])
        self.assertFalse(LOCK['baselines']['expanded']['required'])

    def test_changed_public_aggregates_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(REPO/'pulse', Path(tmp)/'pulse',
                            ignore=lambda d, names: [n for n in names if not n.endswith('.json')])
            self.assertEqual(audit.published(LOCK, Path(tmp)), audit.published(LOCK))
            path = Path(tmp)/'pulse'/'v04-results.json'
            path.write_text(path.read_text().replace('"accepted": 35', '"accepted": 36', 1))
            with self.assertRaises(audit.Refusal):
                audit.published(LOCK, Path(tmp))


class Frozen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = audit.audit_frozen(LOCK)

    def test_tracked_report_is_current(self):
        tracked = json.loads((HERE/'frozen-report.json').read_text())
        self.assertEqual(tracked, json.loads(json.dumps(self.result)))
        out = io.StringIO()
        with redirect_stdout(out):
            code = audit.main(['frozen'])
        self.assertEqual((code, json.loads(out.getvalue())), (1, tracked))

    def test_pairwise_proposal_reproduces_the_recorded_stop(self):
        r = self.result
        self.assertEqual(r['verdict'], 'fail')
        self.assertIs(r['holdout_eligible'], False)
        self.assertEqual(r['by_baseline']['single'],
                         dict(coverage='pass', all_window_yield='pass', over10='pass',
                              paired_regressions='pass', improvement='fail'))
        self.assertEqual(r['by_baseline']['offline'],
                         dict(coverage='warn', all_window_yield='warn', over10='fail',
                              paired_regressions='warn', improvement='fail'))
        self.assertEqual(r['by_baseline']['expanded']['improvement'], 'pass')
        status = {k: v['status'] for k, v in r['checks'].items()}
        self.assertEqual(status, dict(
            lock='pass', baseline_replay='pass', disjoint_splits='not_run', paired_encodes='not_run',
            aggregate_integrity='pass', noise='pass', coverage='warn', all_window_yield='warn',
            over10='fail', paired_regressions='warn', improvement='fail'))
        text = ' | '.join(f"{f['where']}: {f['detail']}" for c in r['checks'].values()
                          for f in c['findings'])
        self.assertIn('offline/combined: errors over 10 BPM 11 -> 20 of 624 attempts', text)
        self.assertIn('single/combined: errors over 10 BPM 20 -> 20 of 624 attempts', text)
        # The comparison rows of PAIR-RESULTS.md.
        self.assertIn('expanded/combined: baseline errors over 10 BPM: 0 corrected, 0 now 6-10, '
                      '8 withheld, 15 persistent. 5 new', text)
        self.assertIn('offline/combined: baseline errors over 10 BPM: 0 corrected, 0 now 6-10, '
                      '4 withheld, 7 persistent. 13 new', text)
        self.assertIn('single/combined: baseline errors over 10 BPM: 0 corrected, 0 now 6-10, '
                      '0 withheld, 20 persistent. 0 new', text)

    def test_published_files_agree_with_each_other(self):
        replay = audit.tracked(LOCK, 'pulse/pair-replay.json')
        frozen = audit.published(LOCK)
        for name in LOCK['baselines']:
            for group in LOCK['groups']:
                for codec in LOCK['codecs']:
                    self.assertEqual(replay[group][codec][name], frozen[name]['groups'][group][codec])
        self.assertEqual(sum(frozen['offline']['groups'][g]['avi']['accepted'] for g in LOCK['groups']), 112)
        self.assertEqual(frozen['expanded']['controls']['11000']['smooth'], dict(total=100, accepted=1))
        self.assertIs(replay['holdout_eligible'], False)

    def test_disagreement_between_published_files_is_caught(self):
        frozen = json.loads(json.dumps(audit.published(LOCK)))
        frozen['offline']['groups']['replay41']['28']['within5'] += 1
        replay = audit.tracked(LOCK, 'pulse/pair-replay.json')
        groups = {g: replay[g] for g in [*LOCK['groups'], 'combined']}
        found = audit.check_baselines(groups, replay['controls'], LOCK, ['offline'], frozen)
        self.assertEqual([f['where'] for f in found], ['offline/replay41/28'])

    def test_vendored_gates_reproduce_the_published_secondary_audit(self):
        data = audit.tracked(LOCK, 'pulse/v04-results.json')
        for section in ('first', 'offline'):
            cells = {}
            for group, cell in data[section].items():
                if group == 'secondary_audit':
                    continue
                if group.endswith('_controls'):
                    cells[group] = cell
                    continue
                cells[group] = {c: dict(new_over10=x['new_over10'], matched=x['matched'], **{
                    m: dict(x[m], coverage=x[m]['accepted']/x[m]['total'],
                            yield5=x[m]['within5']/x[m]['total']) for m in ('prior', 'candidate')})
                    for c, x in cell.items()}
            got = base.report(base.gates(cells))['checks']
            for check in ('over10', 'coverage', 'all_window_yield', 'noise'):
                self.assertEqual(got[check]['status'], data[section]['secondary_audit'][check], check)


class Hygiene(unittest.TestCase):
    def test_only_code_and_public_counts_are_tracked_here(self):
        listed = git('ls-files', 'temporal_audit')
        if listed is None:
            self.skipTest('not a Git checkout')
        for name in listed.decode().split():
            path = REPO/name
            self.assertIn(path.suffix, ('.py', '.json', '.md', '.sha256'), name)
            self.assertLess(path.stat().st_size, 200_000, name)
            if path.suffix == '.json':
                keys = set(audit._walk(json.loads(path.read_text())))
                self.assertFalse(keys & {'participant', 'label', 'bpm', 'people', 'vendored'}, name)

    def test_private_directories_are_ignored(self):
        if git('rev-parse', '--git-dir') is None:
            self.skipTest('not a Git checkout')
        for name in ('.private/temporal/report-x.json', 'temporal_audit/.private/a.json',
                     'temporal_audit/model.safetensors', 'temporal_audit/rows.csv'):
            self.assertIsNotNone(git('check-ignore', name), name)

    def test_no_model_or_network_imports(self):
        for name in ('temporal_audit.py', 'pulse_audit.py', 'fixtures.py', 'development.py'):
            text = (HERE/name).read_text()
            for word in ('import numpy', 'import torch', 'urllib', 'requests', 'socket', 'huggingface'):
                self.assertNotIn(word, text, name)


if __name__ == '__main__':
    unittest.main()
