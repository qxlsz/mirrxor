"""Part 5 before and after, and under attack, in the throwaway copies of test_series.py. This tree is only read.

    python3 -m unittest discover -s experiments/next-lock

Invented rows, tracked public files and local processes. No test here is an expected failure.

  Before    the 26 tests of the review without part 5, and what part 5 changes in the tests that were there
  Killed    a kill before every call that leaves a trace, in a run and in an approval
  Outlived  an adapter or an audit that goes on after its ratchet was killed
  Together  whole runs at once, with nothing forced
  Hostile   adapters that take away what the ratchet needs, and names that cannot work
  Logs      the audit's log in an old worktree, and after a kill
"""
import ast
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import inspect
import json
import os
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

import test_series
from test_series import NEW, OLD, PARTS, REPO, digest, export, patch, relock
import ratchet
import test_next_lock
from test_next_lock import AL, LOCK
import test_review
from test_review import PYTHON, Review

HERE = Path(__file__).resolve().parent
FOUR = export(test_series.ROOT/'four')   # the series that was reviewed
patch(FOUR, *list(PARTS)[:4])
relock(FOUR)
# Runs one class of test_review.py on any copy, with every test an ordinary one.
RAW = '''
import json, subprocess, sys, types, unittest
from pathlib import Path
series, copy = types.ModuleType('test_series'), Path(sys.argv[1])
vars(series).update(NEW=copy, OLD=Path(sys.argv[2]), json=json, subprocess=subprocess, sys=sys)
exec(sys.argv[3], vars(series))
sys.modules['test_series'] = series
sys.path[:0] = [str(copy/'ratchet'), sys.argv[4]]
import test_review
test_review.REVIEWED, test_review.PATIENCE = None, 5
result = unittest.TestResult()
unittest.defaultTestLoader.loadTestsFromName(sys.argv[5], test_review).run(result)
print(json.dumps([result.testsRun, {test._testMethodName: text for test, text in result.failures},
                  [str(test) for test, _ in result.errors+result.skipped]]))
'''
# The killer of the review, at the calls that leave a trace and only before each. After one is before the next.
KILLED = re.sub(r'for owner, names in .*?:\n', '''for owner, names in (
        (os, 'open write replace unlink'), (pathlib.Path, 'mkdir touch'), (subprocess, 'run')):
''', test_review.KILLED, flags=re.S).replace("step('after '+name)", 'pass')
SHIM = 'import sys; sys.path.insert(0, sys.argv.pop(1)); sys.executable = sys.argv.pop(1); ' \
       'import ratchet; ratchet.main(sys.argv[1:])'   # a ratchet of its own that starts its audits through a shim


def functions(path):
    """{(class or None, name): source} of a test file, and its other top-level statements without the imports."""
    found, rest = {}, set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.ClassDef):
            found.update({(node.name, f.name): ast.dump(f) for f in node.body if isinstance(f, ast.FunctionDef)})
        elif not isinstance(node, (ast.Import, ast.ImportFrom)):
            rest.add(ast.dump(node))
    return found, rest


class Before(unittest.TestCase):
    def test_the_tests_are_those_of_the_review(self):
        """Byte for byte as committed at 33a7b6e. Here they are ordinary tests, because the lock is another one."""
        self.assertEqual([digest(path) for path in (HERE/'test_review.py', REPO/'ratchet'/'test_next_lock.py')],
                         ['c081c1fc1c56be925b9b5d60142c176f86334e3cd936b945b4769196c28cc021',
                          'ec0551771ec5e746bc18aa778d0d553c281e89d24fe8cf98784f8bc65d79ac31'])
        self.assertNotIn(LOCK['id'], (test_review.REVIEWED, test_next_lock.DEFECTIVE))

    def test_without_part_5_exactly_the_20_defects_fail(self):
        """The same tests on the four parts, as ordinary ones. Each defect fails with its stated message."""
        marked, tools = {}, ''.join(map(inspect.getsource, (test_series.ratchet_of, relock)))
        for node in ast.walk(ast.parse((HERE/'test_review.py').read_text())):
            for mark in getattr(node, 'decorator_list', ()):
                if isinstance(mark, ast.Call) and getattr(mark.func, 'id', None) == 'known_defect':
                    marked[node.name] = mark.args[0].value

        def one(name):
            return json.loads(subprocess.run([PYTHON, '-c', RAW, str(FOUR), str(OLD), tools, str(HERE), name],
                                             check=True, capture_output=True).stdout)
        with ThreadPoolExecutor(4) as pool:
            ran, failed, other = zip(*pool.map(one, ('Concurrent', 'Interrupted', 'Output', 'Witness', 'Anchors',
                                                     'Trust')))
        failed = {name: text for part in failed for name, text in part.items()}
        self.assertEqual((sum(ran), len(marked), sum(other, [])), (26, 20, []))
        self.assertEqual(set(failed), set(marked))
        for name, message in marked.items():
            self.assertIn(message, failed[name])

    def test_of_the_tests_that_were_there_only_one_changes(self):
        """The one that pins the exact fields of `run`. The fixtures are the same, and all else is added."""
        (before, fixtures), (after, others) = (functions(copy/'ratchet'/'test_ratchet.py') for copy in (FOUR, NEW))
        self.assertEqual({key for key, source in before.items() if after.get(key) != source},
                         {('Adapter', 'test_a_better_candidate_runs_to_eligible')})
        self.assertLessEqual(fixtures, others)
        self.assertEqual(len([name for _, name in before if name.startswith('test_')]), 50)


class Killed(Review):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(test_review, 'KILLED', KILLED)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_run_can_be_finished(self):
        """Run again or recorded by hand it leaves one entry, and what was in the ledger stays its first part."""
        def attempt(number):
            case = Review()
            case.setUp()
            try:
                args = case.run_args('t', 'better')
                case.killed(number, *args)
                ask = lambda *argv: json.loads(subprocess.run(case.process(*argv), capture_output=True).stdout)
                before = case.ledger.read_bytes() if case.ledger.exists() else b''
                args[args.index('--work')+1] = case.root/'.private'/'again'
                if ask(*args)['verdict'] == 'refused':
                    ask('record', args[1])
                return ask('verify')['verdict'], len(case.outcomes()), case.ledger.read_bytes().startswith(before)
            finally:
                case.doCleanups()
        steps = int(self.killed(0, *self.run_args('t', 'better')))
        self.assertGreater(steps, 60)
        with ThreadPoolExecutor(6) as pool:
            for number, found in enumerate(pool.map(attempt, range(1, steps+1)), 1):
                self.assertEqual(found, ('pass', 1, True), number)

    def test_an_approval_is_there_or_not(self):
        self.run_trial('won', 'better')
        note, ledger = self.note(self.outcomes()[-1]), self.ledger.read_bytes()
        steps = int(self.killed(0, 'review', note))
        self.assertGreater(steps, 8)
        for number in range(1, steps+1):
            self.ledger.write_bytes(ledger)
            self.killed(number, 'review', note)
            self.assertIn([e['kind'] for e in ratchet.read_ledger(self.ledger)[2:]], ([], ['review', 'advance']))
            self.assertEqual(self.verdict(), 'pass')
            self.cli('review', note)
            self.assertEqual((self.baseline(), self.verdict()), ('won', 'pass'), number)


class Patient(Review):
    def patiently(self, *args):
        """The ratchet again and again while something that outlived a kill still holds a claim. At most 30 seconds."""
        end = time.time()+30
        while True:
            out = self.cli(*args)[1]
            if 'in progress' not in out.get('reason', '') or time.time() > end:
                return out
            time.sleep(0.05)


class Outlived(Patient):
    def test_an_adapter_keeps_the_work_directory(self):
        """Its ratchet is gone and the directory still empty, so nothing else would stop another trial."""
        go, one, two = self.root/'go', self.prepare('one', 'copy'), self.prepare('two', 'better')
        self.addCleanup(go.touch)
        for args in (one, two):
            args[args.index('--work')+1] = self.root/'.private'/'both'
        wait = f': > {self.root}/began; while [ -d {self.root} ] && [ ! -e {go} ]; do sleep 0.05; done'
        first = subprocess.Popen(self.process('run', *one, '--', 'sh', '-c', wait), stdout=subprocess.DEVNULL)
        while not (self.root/'began').exists() and first.poll() is None:
            time.sleep(0.02)
        first.kill()
        first.wait()
        second = 'run', *two, '--', 'sh', self.adapter, self.root/'bank'/'two'
        self.assertEqual(self.cli(*second)[1]['reason'], '--work belongs to a trial in progress')
        go.touch()
        self.assertEqual((self.patiently(*second)['verdict'], self.verdict()), ('eligible', 'pass'))

    def test_an_audit_keeps_the_trial(self):
        """It still writes to the private directory of the trial."""
        args, go = self.run_args('t', 'better'), self.root/'go'
        self.addCleanup(go.touch)
        with self.audit_then(f'kill -9 $PPID; while [ -d {self.root} ] && [ ! -e {go} ]; do sleep 0.05; done'):
            done = subprocess.run([PYTHON, '-c', SHIM, str(NEW/'ratchet'), sys.executable, '--root', str(self.root),
                                   *map(str, args)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertEqual(done.returncode, -9)
        args[args.index('--work')+1] = self.root/'.private'/'again'
        self.assertEqual(self.cli(*args)[1]['reason'], 'trial t is in progress')
        go.touch()
        self.assertEqual((self.patiently(*args)['verdict'], self.verdict()), ('eligible', 'pass'))


class Together(Review):
    def test_six_whole_runs(self):
        kinds = dict(a='copy', b='better', c='gain', d='blank', e='dead', f='better')
        runs = {name: subprocess.Popen(self.process(*self.run_args(name, kind, checkpoints=name)),
                                       stdout=subprocess.PIPE) for name, kind in kinds.items()}
        said = {name: json.loads(run.communicate(timeout=60)[0])['verdict'] for name, run in runs.items()}
        self.assertEqual(said, dict(a='rejected', b='eligible', c='eligible', d='rejected', e='rejected', f='eligible'))
        self.assertEqual((self.recorded(), self.verdict()), (said, 'pass'))
        for name in 'abcdf':
            self.assertOwn(name)
        log = json.loads((ratchet.receipts_dir(self.root)/'receipts.json').read_text())
        self.assertEqual(len({line['pairs_sha256'] for line in log}), 5)   # all but the dead one


class Hostile(Review):
    def after(self, stage, line, name='t'):
        """Run a better trial whose adapter does a shell line at the end of a stage. $4 is its work directory."""
        args = self.run_args(name, 'better')
        with open(self.adapter, 'a') as adapter:
            adapter.write(f'[ "$1 $2" != "{self.root}/bank/{name} {stage}" ] || {line}\n')
        return self.cli(*args)[1]

    def test_an_adapter_that_takes_something_away_leaves_one_entry(self):
        private = f'{self.root}/.private/ratchet'
        for name, line, verdict, audited in (
                ('work', 'rm -rf "$4"', 'rejected', None),
                ('rows', '{ rm "$4/pairs.json"; mkdir "$4/pairs.json"; }', 'rejected', None),
                ('log', f'{{ mkdir {private}/audit; echo "[{{" > {private}/audit/receipts.json; }}', 'rejected', None),
                ('private', f'rm -r {private}', 'eligible', 0),   # nothing the outcome rests on
                ('evidence', f'rm -r {self.root}/ratchet/evidence', 'eligible', 0)):
            with self.subTest(name):
                out = self.after('eval', line, name)
                self.assertEqual((out['verdict'], out['run']['eval_exit'], out['run']['audit_exit']),
                                 (verdict, 0, audited))
                self.assertEqual((list(self.recorded())[-1], len(self.outcomes())), (name, 1))
                self.assertEqual(self.verdict(), 'pass')
            shutil.rmtree(self.root/'ratchet')
            shutil.rmtree(private, ignore_errors=True)
            for folder in ('trials', 'evidence'):
                (self.root/'ratchet'/folder).mkdir(parents=True)

    def test_a_command_that_is_gone_before_eval_is_a_recorded_loss(self):
        command = self.root/'command.sh'
        command.write_text(f'#!/bin/sh\ncp -R "{self.root}/bank/t/checkpoints" "$3"; rm "$0"\n')
        command.chmod(0o700)
        out = self.cli('run', *self.prepare('t', 'better'), '--', command)[1]
        self.assertEqual((out['verdict'], out['run']['train_exit'], out['run']['eval_exit']), ('rejected', 0, None))
        self.assertEqual((len(self.outcomes()), self.verdict()), (1, 'pass'))

    @unittest.skipIf(os.geteuid() == 0, 'root ignores file modes')
    def test_a_ledger_that_cannot_be_written_is_said_and_not_claimed(self):
        folder = self.root/'ratchet'
        self.addCleanup(folder.chmod, 0o700)
        out = self.after('eval', f'chmod 500 {folder}')
        self.assertEqual((out['verdict'], out['reason']),
                         ('refused', 'the ledger could not be written and is as it was: Permission denied'))
        folder.chmod(0o700)
        self.assertEqual(self.verdict(), 'fail')   # a report that nobody recorded
        self.assertEqual(self.cli('record', folder/'trials'/'t.json')[1]['failed'], ['run'])
        self.assertEqual(self.verdict(), 'pass')

    def test_names_that_cannot_work_are_refused_before_anything_runs(self):
        copy = shutil.copytree(NEW, self.root/'copy')   # a tracked root, where synthetic trials are not recorded
        linked, long = self.run_args('linked', 'better'), self.run_args('long', 'better')
        self.evidence('linked').symlink_to(self.root/'nowhere')
        self.trial('long', commit=self.commit, start_sha256=None,
                   evidence=[dict(path=f'ratchet/evidence/{"n"*251}.json')])
        synthetic = self.run_args('synthetic', 'better')
        synthetic[1] = shutil.copy(synthetic[1], copy/'ratchet'/'trials')
        said = [self.cli(*linked)[1], self.cli(*long)[1], json.loads(subprocess.run(
            [PYTHON, str(copy/'ratchet'/'ratchet.py'), *map(str, synthetic)], capture_output=True).stdout)]
        for out, reason in zip(said, ('already exists', 'File name too long', 'synthetic trials are not recorded')):
            self.assertIn(reason, out['reason'])
        self.assertFalse([name for name in ('linked', 'long', 'synthetic') if (self.root/'.private'/name).exists()])

    def test_the_ratchet_itself_runs_no_cached_audit(self):
        """The review showed this for the audit. The ratchet imports the same files, and one of them checks the lock."""
        copy = shutil.copytree(NEW, self.root/'copy')
        source, other, env = copy/'temporal_audit'/'v07.py', self.root/'other.py', dict(
            os.environ, PYTHONPYCACHEPREFIX=str(self.root/'cache'))
        stamp, text = int(source.stat().st_mtime), source.read_text()
        check = "raise audit.Refusal(f'{name} differs from v07.sha256')"
        self.assertIn(check, text)
        other.write_text(text.replace(check, 'pass'.ljust(len(check))))
        os.utime(other, (stamp, stamp))
        with mock.patch.object(sys, 'pycache_prefix', env['PYTHONPYCACHEPREFIX']):
            py_compile.compile(str(other), importlib.util.cache_from_source(str(source)), doraise=True)
        with open(copy/'temporal_audit'/'v07-lock.json', 'a') as lock:
            lock.write('\n')   # no longer what is pinned
        said = subprocess.run([PYTHON, str(copy/'ratchet'/'ratchet.py'), 'lock'], env=env, capture_output=True)
        self.assertEqual(json.loads(said.stdout).get('reason'), 'v07-lock.json differs from v07.sha256')


class Logs(Patient):
    """A throwaway root with the public records of 657ffef, and a log as the old ratchet left it in its worktree."""
    CLOSED = ['441d1b69a22fb3ca824454bc31d11f6689938e35']*3+['fbaf8d7d4b7d3a40af4a1796f29c6a885aba928b',
                                                              '349484ef50723768a91ce161fe7069134f0fd72d']

    def setUp(self):
        super().setUp()
        for name in ('ratchet/evidence', 'ratchet/trials'):
            shutil.copytree(OLD/name, self.root/name, dirs_exist_ok=True)
        (self.root/'temporal_audit').mkdir()
        for name in ('ratchet/ledger.jsonl', 'temporal_audit/v07-report.json'):
            shutil.copy(OLD/name, self.root/name)

    def scored(self, *commits, outputs=None):
        """Run a better trial after these commits were logged. Returns how many the run found of the closed ledger."""
        folder = ratchet.receipts_dir(self.root)
        folder.mkdir(parents=True, exist_ok=True)
        lines = [dict(lock=AL['id'], commit=commit, outputs_sha256=ratchet.sha(str(outputs or n).encode()),
                      pairs_sha256=ratchet.sha(f'rows {n}'.encode()), verdict='fail')
                 for n, commit in enumerate(commits)]
        (folder/'receipts.json').write_text(json.dumps(lines, indent=2)+'\n')
        return self.run_trial('t', 'better')['run']['earlier_closed']

    def test_an_old_worktree_raises_no_false_alarm(self):
        self.assertEqual(self.scored(*self.CLOSED), 5)
        self.assertEqual(json.loads(self.evidence('t').read_text())['earlier_candidates'], 5)
        self.assertEqual(self.verdict(), 'pass')

    def test_the_same_outputs_under_two_commits_are_one_candidate(self):
        self.assertEqual(self.scored(self.CLOSED[3], 'e'*40, outputs='same'), 1)
        self.assertEqual(self.verdict(), 'pass')

    def test_a_rehearsal_is_noticed_until_it_is_recorded(self):
        """Under a commit of its own, or as a fourth candidate of a commit with three."""
        self.assertEqual(self.scored(*self.CLOSED, self.CLOSED[0], 'e'*40), 5)
        for name in ('rehearsal', 'another'):
            self.assertEqual(self.verdict(), 'fail')
            self.cli('record', self.trial(name))   # its report is gone, so this is a loss without evidence
        self.assertEqual(self.verdict(), 'pass')

    def test_a_killed_attempt_with_other_outputs_needs_an_id_of_its_own(self):
        args = self.run_args('t', 'gain')
        with self.audit_then('kill -9 $PPID'):
            subprocess.run([PYTHON, '-c', SHIM, str(NEW/'ratchet'), sys.executable, '--root', str(self.root),
                            *map(str, args)], capture_output=True)
        self.assertEqual(self.outcomes(), [])
        shutil.copy(self.rows_of('t', 'better'), self.root/'bank'/'t'/'pairs.json')
        args[args.index('--work')+1] = self.root/'.private'/'again'
        self.assertEqual((self.patiently(*args)['verdict'], self.verdict()), ('eligible', 'fail'))
        self.cli('record', self.trial('t-killed', commit=self.commit, start_sha256=None))
        self.assertEqual((self.recorded(), self.verdict()), ({'t': 'eligible', 't-killed': 'rejected'}, 'pass'))


if __name__ == '__main__':
    unittest.main()
