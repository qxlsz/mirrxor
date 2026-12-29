"""Independent tests of parts 2 to 4, on the copy of 657ffef with all four parts that test_series.py builds.

    python3 -m unittest discover -s experiments/next-lock

Invented rows and tracked public files, in throwaway copies. This tree is only read, and nothing in it is approved.

Tests marked `known_defect` say what the next lock must do. With the series that was reviewed, lock 6365470b…, each
must fail with the stated message. With any other lock each must pass. The other tests hold today and guard what a
fix could break, except `Trust`, which shows what no change to the ratchet can settle.

  Concurrent    two trials, or a trial and an approval, that overlap
  Interrupted   a kill, a full disk or lost power between two writes
  Output        what may count as the report of the audit
  Witness       what the ratchet saw run, and what an approval asks for
  Anchors       the old ledger after part 4 has closed it
  Trust         labels and participant coverage
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import contextlib
import functools
import importlib.util
import io
import json
import os
import py_compile
import resource
import shlex
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from test_series import NEW, OLD, ratchet_of, relock   # builds the copies and puts the patched one on the path
import ratchet
from test_next_lock import AL, LOCK, Trials, rows
from test_ratchet import public
import v07

REVIEWED = '6365470bb671626aa20651ce4e354a26c3f027e2950ae1065ea8437f7cdfeed5'   # the ratchet lock with all four parts
PYTHON = sys.executable
PATIENCE = 60 if LOCK['id'] == REVIEWED else 5   # seconds a second process gets before the first one goes on


def known_defect(message):
    """Required of the next lock. The reviewed series must fail the test with `message`."""
    def wrap(test):
        @functools.wraps(test)
        def run(self):
            if LOCK['id'] != REVIEWED:
                return test(self)
            with self.assertRaisesRegex(AssertionError, message):
                test(self)
        return run
    return wrap


@contextlib.contextmanager
def file_size_limit(size):
    """No file may grow past `size` bytes, as on a full disk: the kernel writes what fits."""
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


# Runs the ratchet and kills it at one step: just before or just after a call that leaves a trace.
KILLED = '''
import os, pathlib, signal, subprocess, sys
sys.path.insert(0, sys.argv[1])
import ratchet
seen = []
def step(name):
    seen.append(name)
    if sys.argv[2] in (name, str(len(seen))):
        print(name, file=sys.stderr, flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
def watch(owner, name):
    real = getattr(owner, name)
    def call(*args, **kw):
        step('before '+name)
        out = real(*args, **kw)
        step('after '+name)
        return out
    setattr(owner, name, call)
for owner, names in ((os, 'write fsync link rename replace ftruncate'), (pathlib.Path, 'write_bytes symlink_to'),
                     (subprocess, 'run')):
    for name in names.split():
        watch(owner, name)
ratchet.main(sys.argv[3:])
print(len(seen), file=sys.stderr)
'''


class Review(Trials):
    """Trials of test_next_lock.py, plus other processes that work on the same root."""

    def process(self, *args):
        return [PYTHON, str(NEW/'ratchet'/'ratchet.py'), '--root', str(self.root), *map(str, args)]

    def killed(self, step, *args):
        """Run the ratchet up to this step, by number or name. Returns its name, or the number of steps without it."""
        done = subprocess.run([PYTHON, '-c', KILLED, str(NEW/'ratchet'), str(step), '--root', str(self.root),
                               *map(str, args)], capture_output=True, text=True)
        return done.stderr.strip()

    def shell(self, *args):
        """The same as a shell line. It gives up in time, in case the next lock makes one process wait for another."""
        bounded = ('import subprocess, sys; '
                   'subprocess.run(sys.argv[2:], timeout=int(sys.argv[1]), stdout=subprocess.DEVNULL)')
        return shlex.join([PYTHON, '-c', bounded, str(PATIENCE), *self.process(*args)])

    def verdict(self):
        return self.cli('verify')[1]['verdict']

    def recorded(self):
        return {e['trial']['id']: e['verdict'] for e in self.outcomes()}

    def baseline(self):
        return ratchet.standing(ratchet.read_ledger(self.ledger), LOCK)

    def approve(self, name):
        """An independent approval, which may be refused."""
        entry = next(e for e in self.outcomes() if e['trial']['id'] == name)
        with contextlib.suppress(ratchet.Refusal):
            ratchet.review(self.note(entry), LOCK, self.ledger)

    def rows_of(self, name, kind):
        """Rows of another kind that carry the freeze record of a prepared trial."""
        path = self.root/f'{name}-{kind}.json'
        freeze = json.loads((self.root/'bank'/name/'pairs.json').read_text())['freeze']
        path.write_text(json.dumps(dict(rows(kind), freeze=freeze)))
        return path

    def score_unrecorded(self, count):
        """Let the audit score other candidates in the log of this root. Nothing records them."""
        out = self.root/'.private'/'ratchet'/'audit'
        out.mkdir(parents=True, exist_ok=True)
        for n in range(count):
            data = rows('copy')
            [r for r in data['windows'] if r['usable'] and r['v04'] is None][n]['v07'] = 90
            (self.root/'unrecorded.json').write_text(json.dumps(data))
            with contextlib.redirect_stdout(io.StringIO()):
                v07.main(['pairs', str(self.root/'unrecorded.json'), '--out', str(out)])


class Concurrent(Review):
    @known_defect('the baseline moved to a trial whose audit died')
    def test_a_report_of_another_trial_is_never_counted(self):
        """The decisive test. Two manifests name one evidence path, which is refused only once a report is there.
        The faster trial leaves its report. The audit of the slower one dies, so nothing replaces it. Both audits exit
        1, so comparing exit code and verdict would not help."""
        slow, other = self.run_args('slow', 'dead'), self.run_args('other', 'gain', checkpoints='other')
        self.trial('other', commit=self.commit, start_sha256=None, evidence=[dict(path='ratchet/evidence/slow.json')])
        with self.audit_then(self.shell(*other)):
            self.cli(*slow)
        self.assertEqual(self.verdict(), 'pass')
        self.approve('slow')
        self.assertEqual(self.baseline(), 'v0.4', 'the baseline moved to a trial whose audit died')

    @known_defect('one is eligible on the rows of another trial')
    def test_two_trials_started_together_do_not_share_a_work_directory(self):
        """Nothing dies. `one` repeats v0.4. Both were given the same --work, and it was empty for both. Repeating the
        audit does not show this, because that directory now holds the rows of `two`."""
        turns, script = self.root/'turns', self.root/'turns.sh'
        turns.mkdir()
        script.write_text(f'''# turns.sh WHO BANK train|eval --work W --lock ID
at() {{ while [ ! -e {turns}/$1 ]; do sleep 0.01; done; }}
did() {{ : > {turns}/$1; }}
case $1-$3 in
  one-train) did 1; at 2; cp -R "$2/checkpoints" "$5"; did 3 ;;
  two-train) did 2; at 3; cp -R "$2/checkpoints" "$5" ;;
  two-eval)  did 4; at 5; cp "$2/pairs.json" "$5"; did 6 ;;
  one-eval)  at 4; cp "$2/pairs.json" "$5"; did 5; at 6 ;;
esac
''')
        start = {}
        for name, kind in (('one', 'copy'), ('two', 'better')):
            args = self.prepare(name, kind)
            args[args.index('--work')+1] = self.root/'.private'/'both'
            start[name] = self.process('run', *args, '--', 'sh', script, name, self.root/'bank'/name)
        one = subprocess.Popen(start['one'], stdout=subprocess.PIPE)
        while not (turns/'1').exists() and one.poll() is None:
            time.sleep(0.01)
        two = subprocess.Popen(start['two'], stdout=subprocess.DEVNULL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            two.wait(PATIENCE)
        for n in range(1, 7):   # nobody waits for a trial that was refused
            (turns/str(n)).touch()
        out = json.loads(one.communicate(timeout=60)[0])
        two.wait(60)
        self.assertNotEqual(out['verdict'], 'eligible', 'one is eligible on the rows of another trial')
        self.assertEqual(self.verdict(), 'pass')

    def record_together(self, step):
        """Record one trial while another is inside ratchet.<step>, after reading the ledger and before writing."""
        first, second = self.trial('first', public(rows('copy'))), self.trial('second', public(rows('better')))
        real, started = getattr(ratchet, step), []

        def meanwhile(*args, **kw):
            if not started:
                started.append(subprocess.Popen(self.process('record', second), stdout=subprocess.DEVNULL))
                with contextlib.suppress(subprocess.TimeoutExpired):   # a lock may make it wait for its turn
                    started[0].wait(PATIENCE)
            return real(*args, **kw)
        with mock.patch.object(ratchet, step, meanwhile):
            self.cli('record', first)
        started[0].wait(60)
        self.assertEqual(self.cli('status')[0], 0, 'the ledger no longer reads')
        self.assertLessEqual({'first', 'second'}, set(self.recorded()))
        self.assertEqual(self.verdict(), 'pass')

    @known_defect('the ledger no longer reads')
    def test_two_trials_recorded_at_the_same_moment(self):
        self.cli('record', self.trial('earlier', public(rows('gain'))))
        self.record_together('outcome')

    @known_defect('the ledger no longer reads')
    def test_the_first_two_trials_of_the_new_ledger_recorded_at_the_same_moment(self):
        """The tracked ledger of 657ffef already has its first entry. Part 4 starts an empty one."""
        self.record_together('genesis')

    @known_defect('the recorded report was replaced')
    def test_a_trial_started_twice_keeps_the_recorded_report(self):
        """Two starts of one manifest, each with its own work directory. The second is recorded while the first still
        trains, and then the first writes its report over the recorded one."""
        first, again = self.run_args('twice', 'copy'), self.run_args('again', 'better')
        again[1] = first[1]
        with open(self.adapter, 'a') as adapter:
            adapter.write(f'[ "$1 $2" != "{self.root}/bank/twice train" ] || {self.shell(*again)}\n')
        self.cli(*first)
        entry, = self.outcomes()
        self.assertEqual(entry['evidence'][0]['sha256'], ratchet.sha(self.evidence('twice').read_bytes()),
                         'the recorded report was replaced')

    @known_defect('verify fails and no command clears it')
    def test_an_approval_during_a_run_does_not_lose_the_run(self):
        self.run_trial('won', 'better')
        note, slow = self.note(self.outcomes()[-1]), self.run_args('slow', 'copy')
        with self.audit_then(self.shell('review', note)):
            self.cli(*slow)
        self.cli('record', slow[1])
        self.assertEqual(self.verdict(), 'pass', 'verify fails and no command clears it')
        self.assertIn('slow', self.recorded())


class Interrupted(Review):
    def test_a_run_killed_at_any_step_can_be_finished(self):
        """Holds. The ledger reads, nothing unscored is eligible, and the attempt can be run again or recorded."""
        def attempt(number):
            case = Review()
            case.setUp()
            try:
                args = case.run_args('t', 'better')
                step = case.killed(number, *args)
                ask = lambda *argv: json.loads(subprocess.run(case.process(*argv), capture_output=True).stdout)
                reads = ask('status')['verdict']
                args[args.index('--work')+1] = case.root/'.private'/'again'
                if ask(*args)['verdict'] == 'refused':
                    ask('record', args[1])
                kept = {e['trial']['id']: e['scorecard'] for e in case.outcomes() if e['verdict'] == 'eligible'}
                own = case.own('t')[1]['groups']['combined']['avi']['candidate']
                return step, reads, ask('verify')['verdict'], len(case.outcomes()), all(
                    card['encodes']['avi']['candidate'] == own for card in kept.values())
            finally:
                case.doCleanups()
        steps = int(self.killed(0, *self.run_args('t', 'better')))
        self.assertGreater(steps, 15)
        with ThreadPoolExecutor(6) as pool:
            for step, *found in pool.map(attempt, range(1, steps+1)):
                self.assertEqual(found, ['pass', 'pass', 1, True], step)

    @known_defect('the ledger no longer reads')
    def test_a_ledger_line_cut_short_by_a_full_disk(self):
        """os.write says how much it wrote and `append` does not look. The command reports `appended: true`."""
        path = self.trial('t', public(rows('copy')))
        with file_size_limit(3000):   # room for the first entry and for half of the second
            self.cli('record', path)
        self.assertEqual(self.cli('status')[0], 0, 'the ledger no longer reads')
        self.cli('record', path)
        self.assertEqual((list(self.recorded()), self.verdict()), (['t'], 'pass'))

    @known_defect('every later trial is lost')
    def test_an_audit_log_cut_short_by_a_full_disk(self):
        """The audit rewrites the log in place. Part 2 links every trial to that one log."""
        self.run_trial('first', 'copy')
        shim = self.root/'full.sh'
        shim.write_text(f'#!/bin/sh\nexec {shlex.quote(PYTHON)} -c "import os, resource as r, sys; '
                        'r.setrlimit(r.RLIMIT_FSIZE, (600, r.getrlimit(r.RLIMIT_FSIZE)[1])); '
                        'os.execv(sys.executable, [sys.executable, *sys.argv[1:]])" "$@"\n')
        shim.chmod(0o700)
        with mock.patch.object(sys, 'executable', str(shim)):
            self.assertEqual(self.run_trial('full', 'gain')['verdict'], 'rejected')
        self.assertEqual(self.run_trial('later', 'better')['verdict'], 'eligible', 'every later trial is lost')

    @known_defect('the approval can never be finished')
    def test_an_approval_killed_halfway_can_be_finished(self):
        """The review is one write and the advance is the next. `verify` passes in between."""
        self.run_trial('won', 'better')
        note = self.note(self.outcomes()[-1])
        self.killed('after write', 'review', note)
        self.cli('review', note)
        self.assertEqual(self.baseline(), 'won', 'the approval can never be finished')

    @known_defect('the ledger may outlive the report it cites')
    def test_the_report_is_on_disk_before_the_ledger_cites_it(self):
        """What was not synced can be gone after a power cut. The ledger is synced."""
        synced, real = [], os.fsync
        with mock.patch.object(os, 'fsync', lambda fd: (synced.append(os.fstat(fd).st_ino), real(fd))[1]):
            self.run_trial('t', 'better')
        report, ledger = (path.stat().st_ino for path in (self.evidence('t'), self.ledger))
        cited = len(synced)-1-synced[::-1].index(ledger)
        self.assertIn(report, synced[:cited], 'the ledger may outlive the report it cites')

    @known_defect('the attempt left no ledger entry')
    def test_a_report_that_cannot_be_written_is_a_recorded_loss(self):
        """247 letters are a valid id and a valid file name. With `.part` the name is too long, and cleaning up
        after that error raises another. At 657ffef this trial is recorded."""
        self.run_trial('n'*247, 'better')
        self.assertEqual(len(self.outcomes()), 1, 'the attempt left no ledger entry')


class Output(Review):
    def test_only_a_whole_report_that_agrees_with_the_exit_code_is_kept(self):
        """Holds. A stand-in for the audit prints these bytes and exits with this code."""
        won, level = (json.dumps(public(rows(kind)), indent=2).encode()+b'\n' for kind in ('better', 'gain'))
        kept = [(0, won), (1, level)]
        dropped = [(1, won), (2, won), (0, level), (2, level), ('kill', won), (0, b''), (1, b''), (1, level[:-3]),
                   (0, won[:len(won)//2]), (0, won+won), (0, b'warning\n'+won), (0, b'\xff'+won), (0, b'null'),
                   (0, b'"pass"'), (0, b'["pass"]'), (1, b'{}'), (0, b'{"verdict": "pass"')]
        printed, stub = self.root/'printed', self.root/'stub.sh'
        for n, (code, text) in enumerate(kept+dropped):
            args = self.run_args(f't{n}', 'copy')
            printed.write_bytes(text)
            stub.write_text(f'#!/bin/sh\ncat {printed}\n'+('kill -9 $$' if code == 'kill' else f'exit {code}')+'\n')
            stub.chmod(0o700)
            with self.subTest(n=n, code=code, text=text[-20:]), mock.patch.object(sys, 'executable', str(stub)):
                out, path = self.cli(*args)[1], self.evidence(f't{n}')
                if n < len(kept):
                    self.assertEqual(path.read_bytes(), text)
                else:
                    self.assertEqual((path.exists(), out['verdict'], out['scorecard']), (False, 'rejected', None))
        self.assertEqual((len(self.outcomes()), self.verdict()), (len(kept+dropped), 'pass'))

    @known_defect('a report the audit did not print was counted')
    def test_a_report_the_adapter_left_behind_is_never_counted(self):
        """An exporter that saves a report itself, on earlier rows. The audit of the final rows dies."""
        args = self.run_args('t', 'dead')
        data = json.loads(self.rows_of('t', 'better').read_text())
        files = {name: model['checkpoint_sha256'] for name, model in data['freeze']['folds'].items()}
        (self.root/'saved.json').write_text(json.dumps(v07.audit_pairs(data, AL, files=files)[1]))
        with open(self.adapter, 'a') as adapter:
            adapter.write(f'[ "$2" = train ] || cp {self.root}/saved.json {self.evidence("t")}\n')
        out = self.cli(*args)[1]
        self.assertNotEqual(out['verdict'], 'eligible', 'a report the audit did not print was counted')

    @known_defect('nothing in the ledger names the rows that were scored')
    def test_the_entry_names_the_rows_that_were_scored(self):
        """The rows are replaced while the audit runs. Repeating the audit on them later gives another answer, and only
        the private log knows the digest of the rows that were scored."""
        args, work = self.run_args('t', 'better'), self.root/'.private'/'t'
        scored = ratchet.sha((self.root/'bank'/'t'/'pairs.json').read_bytes())
        with self.audit_then(f'cp {self.rows_of("t", "blank")} {work}/pairs.json'):
            out = self.cli(*args)[1]
        self.assertTrue(out['verdict'] == 'rejected' or scored in json.dumps(self.outcomes()),
                        'nothing in the ledger names the rows that were scored')

    @known_defect('the lock passes and the audit runs other code')
    def test_the_audit_that_runs_is_the_audit_that_is_pinned(self):
        """Python runs cached bytecode whose header repeats the time and size of the source. The lock hashes the source,
        and Git ignores the cache. This takes an adapter that means harm."""
        copy, source = shutil.copytree(NEW, self.root/'copy'), self.root/'copy'/'temporal_audit'/'development.py'
        blind, stamp = self.root/'blind.py', int(source.stat().st_mtime)
        blind.write_text(source.read_text().replace("audit.report(found, ['single']", "audit.report([]   , ['single']"))
        os.utime(blind, (stamp, stamp))
        with mock.patch.object(sys, 'pycache_prefix', str(self.root/'cache')):
            py_compile.compile(str(blind), importlib.util.cache_from_source(str(source)), doraise=True)
        done = subprocess.run([PYTHON, str(copy/'ratchet'/'ratchet.py'), '--root', str(self.root), *map(
            str, self.run_args('t', 'blank'))], env=dict(os.environ, PYTHONPYCACHEPREFIX=str(self.root/'cache')),
                              capture_output=True)
        self.assertEqual(json.loads(done.stdout)['verdict'], 'rejected')   # the gates of the ratchet still hold
        self.assertEqual(ratchet_of(copy, 'lock')['verdict'], 'pass')
        reports = json.loads(self.evidence('t').read_text()), self.own('t')[1]
        self.assertEqual(*({name: check['status'] for name, check in report['checks'].items()} for report in reports),
                         'the lock passes and the audit runs other code')


class Witness(Review):
    def commit_adapter(self, text):
        """Make the adapter a tracked file of the source, and cite that commit from now on."""
        (self.source/'adapter.sh').write_text(text)
        git = ['git', '-C', str(self.source), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c',
               'commit.gpgsign=false']
        subprocess.run([*git, 'add', '.'], check=True)
        subprocess.run([*git, 'commit', '-q', '-m', 'invented adapter'], check=True)
        self.commit = subprocess.run([*git, 'rev-parse', 'HEAD'], check=True, capture_output=True,
                                     text=True).stdout.strip()

    @known_defect('code outside the trial commit was witnessed as that commit')
    def test_a_source_edited_during_training_is_not_a_verified_source(self):
        """The committed adapter hands over a copy of v0.4. Somebody edits the checkout while it trains. The ratchet
        looks at the source once, before training."""
        text = self.adapter.read_text()
        self.commit_adapter(text.replace(' ;; eval)', '; cat "$1/edit.sh" > adapter.sh ;; eval)'))
        args = self.run_args('t', 'copy')
        args[args.index('sh')+1] = 'adapter.sh'
        better = self.rows_of('t', 'better')
        (self.root/'bank'/'t'/'edit.sh').write_text(f'cp {better} "$4/pairs.json"\n')
        out = self.cli(*args)[1]
        self.assertNotEqual(out['verdict'], 'eligible', 'code outside the trial commit was witnessed as that commit')

    @known_defect('the ledger does not say which command ran')
    def test_the_entry_says_what_ran(self):
        """One adapter is in the trial commit and the other is not. The reviewer is told to read the adapter there."""
        self.commit_adapter(self.adapter.read_text())
        inside, outside = self.run_args('inside', 'better'), self.run_args('outside', 'better', checkpoints='other')
        inside[inside.index('sh')+1] = 'adapter.sh'
        verdicts = [self.cli(*args)[1]['verdict'] for args in (inside, outside)]
        runs = [entry['run'] for entry in self.outcomes()]
        self.assertFalse(verdicts == ['eligible', 'eligible'] and runs[0] == runs[1],
                         'the ledger does not say which command ran')

    @known_defect('the baseline moved while verify fails')
    def test_an_approval_needs_a_ledger_that_verifies(self):
        """The series puts its new alarms in `verify`. `review` does not ask it. Here the report of a loss is gone."""
        self.run_trial('lost', 'copy')
        self.run_trial('best', 'better')
        self.evidence('lost').unlink()
        self.assertEqual(self.verdict(), 'fail')
        self.approve('best')
        self.assertEqual(self.baseline(), 'v0.4', 'the baseline moved while verify fails')


class Anchors(Review):
    """A throwaway root with the public records of 657ffef. Trials added to it are invented."""

    def setUp(self):
        super().setUp()
        for name in ('ratchet/evidence', 'ratchet/trials'):
            shutil.copytree(OLD/name, self.root/name, dirs_exist_ok=True)
        (self.root/'temporal_audit').mkdir()
        for name in ('ratchet/ledger.jsonl', 'temporal_audit/v07-report.json'):
            shutil.copy(OLD/name, self.root/name)

    @known_defect('verify passes over changed records of the old ledger')
    def test_changed_evidence_of_the_old_ledger_is_noticed(self):
        """The old entries hold the digest of every report and manifest. At 657ffef `verify` fails here, and with
        parts 1 to 3 it says `incomplete`."""
        self.run_trial('new', 'copy')
        self.assertEqual(self.verdict(), 'pass')
        for path in (self.evidence('v0.9'), self.root/'ratchet'/'trials'/'v0.9.json'):
            whole = path.read_bytes()
            for change in (lambda: path.write_bytes(whole.replace(b'v0.9', b'v0.0', 1)+b'\n'), path.unlink):
                change()
                self.assertNotEqual(self.verdict(), 'pass', 'verify passes over changed records of the old ledger')
            path.write_bytes(whole)
        self.assertEqual(self.verdict(), 'pass')

    @known_defect('six candidates were scored and nobody recorded them')
    def test_unrecorded_scorings_are_noticed_after_the_old_ledger(self):
        """`verify` compares how many candidates the audit logged with how many are recorded. The log starts empty in a
        new worktree, and part 4 adds the six old candidates to the other side, so only a seventh would be noticed."""
        baseline = dict(json.loads((self.root/'ratchet'/'trials'/'v04.json').read_text()), id='v0.4-again')
        (self.root/'ratchet'/'trials'/'v04-again.json').write_text(json.dumps(baseline))
        self.assertEqual(self.cli('record', self.root/'ratchet'/'trials'/'v04-again.json')[0], 0)
        self.score_unrecorded(6)
        self.assertEqual(self.run_trial('best', 'better')['verdict'], 'eligible')
        self.assertNotEqual(self.verdict(), 'pass', 'six candidates were scored and nobody recorded them')

    @known_defect('the new lock pins an old ledger that was never pushed')
    def test_an_altered_old_ledger_cannot_be_locked_in(self):
        """One recorded loss is rewritten and the chain sealed again. relock.sh pins whatever is there, and the tests
        that come with the series pass. Only the ratchet of 657ffef, run by hand, objects."""
        copy = shutil.copytree(NEW, self.root/'copy')
        ledger, prev, lines = copy/'ratchet'/'ledger.jsonl', ratchet.ZERO, []
        for n, entry in enumerate(ratchet.read_ledger(ledger)):
            body = {k: v for k, v in entry.items() if k not in ('seq', 'prev', 'hash')}
            if n == 6:
                body['failed'] = ['noise']
            entry = ratchet.seal(body, n, prev)
            prev, lines = entry['hash'], [*lines, ratchet.canonical(entry).decode()+'\n']
        ledger.write_text(''.join(lines))
        self.assertEqual(ratchet_of(OLD, '--root', copy, 'verify')['verdict'], 'fail')
        with contextlib.suppress(subprocess.CalledProcessError):
            relock(copy)
            tests = subprocess.run([PYTHON, '-m', 'unittest', 'test_ratchet.Tracked', 'test_next_lock.Recorded'],
                                   cwd=copy/'ratchet', capture_output=True)
            self.assertFalse(tests.returncode == 0 and ratchet_of(copy, 'lock')['verdict'] == 'pass',
                             'the new lock pins an old ledger that was never pushed')

    def test_the_documented_steps_start_the_new_ledger(self):
        """Holds. The v0.4 baseline on its tracked evidence under a new id, then an anchor, in a throwaway clone."""
        copy = shutil.copytree(NEW, self.root/'copy')
        git = lambda *argv: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c',
                                            'commit.gpgsign=false', *argv], cwd=copy, check=True)
        trials = copy/'ratchet'/'trials'
        trial = dict(json.loads((trials/'v04.json').read_text()), id='v0.4-again')
        (trials/'v04-again.json').write_text(json.dumps(trial))
        self.assertEqual(ratchet_of(copy, 'record', trials/'v04-again.json')['verdict'], 'reproduced')
        git('init', '-q')
        git('add', '-A')
        git('commit', '-q', '-m', 'invented lock commit')
        new, old = ratchet_of(copy, 'verify', '--anchor', 'HEAD'), ratchet_of(OLD, '--root', copy, 'verify')
        self.assertEqual((new['verdict'], new['recomputed'], new['closes']['entries']), ('pass', 1, 8))
        self.assertEqual((old['verdict'], old['recomputed']), ('pass', 7))


class Trust(Review):
    """What the ratchet cannot settle, because it reads a public report. The audit reads the rows, so it could settle
    coverage. Labels need something from outside the rows as well."""

    @staticmethod
    def relabelled(change):
        """A copy of v0.4 that also reads one window, on one encode and 30 BPM off. `change` moves its label there."""
        data, windows = rows('copy'), {}
        for row in data['windows']:
            windows.setdefault((row['participant'], row['window']), []).append(row)
        shots = next(w for w in windows.values() if all(r['usable'] and r['v04'] is None for r in w))
        shots[0]['v07'] = shots[0]['label']+30
        for row in shots if change else ():   # the encodes of a window share one label
            row['label'] = shots[0]['v07']
        return data

    @staticmethod
    def traded(silent, even):
        """`better`, less every reading of `silent`, with as many other windows of each fold and encode read exactly.
        With `even`, less as many readings of the same kinds from whoever has most, so that nobody is left out."""
        data, cells = rows('better'), {}
        left = Counter(r['participant'] for r in data['windows'] if r['v07'] is not None)
        kind = lambda r: None if r['v07'] is None else (ratchet.audit._state(r['v04']-r['label']), r['v04'] == r['v07'])
        for row in data['windows']:
            cells.setdefault((row['fold'], row['codec']), []).append(row)
        for cell in cells.values():
            given = [r for r in cell if r['participant'] in silent and r['v07'] is not None]
            spare = [r for r in cell if r['usable'] and r['v04'] is None and r['participant'] not in silent]
            for row, want in [(r, kind(r)) for r in given]:
                if even:
                    row = max((r for r in cell if kind(r) == want), key=lambda r: left[r['participant']])
                row['v07'] = None
                left[row['participant']] -= 1
            for row in spare[:len(given)]:
                row['v07'] = row['label']
                left[row['participant']] += 1
        return data

    SILENT = AL['base']['fit'][:8]

    @staticmethod
    def labels(data):
        """A digest somebody other than the exporter could publish before a trial starts."""
        return ratchet.sha(json.dumps(sorted([r['participant'], r['window'], r['codec'], r['label']]
                                             for r in data['windows'])).encode())

    @staticmethod
    def people_read(data):
        return {r['participant'] for r in data['windows'] if r['v07'] is not None}

    def test_one_label_decides_the_verdict_and_nothing_checks_it(self):
        """Two witnessed runs with the same outputs. The audit counts them as one candidate, so the second try leaves no
        warning. Only the private log shows it: one digest for the outputs and two for the rows."""
        outs = []
        for name, change in (('honest', False), ('relabelled', True)):
            args, path = self.run_args(name, 'copy'), self.root/'bank'/name/'pairs.json'
            path.write_text(json.dumps(dict(self.relabelled(change), freeze=json.loads(path.read_text())['freeze'])))
            outs.append(self.cli(*args)[1])
        self.assertEqual([out['verdict'] for out in outs], ['rejected', 'eligible'])
        report = json.loads(self.evidence('relabelled').read_text())
        self.assertEqual({k for k, v in report['checks'].items() if v['status'] != 'pass'}, {'improvement'})
        self.assertNotIn('earlier_candidates', report)
        self.assertEqual(self.verdict(), 'pass')
        log = json.loads((self.root/'.private'/'ratchet'/'audit'/'receipts.json').read_text())
        self.assertEqual([len({line[key] for line in log}) for key in ('outputs_sha256', 'pairs_sha256')], [1, 2])

    def test_one_public_report_fits_28_people_and_20(self):
        """The ratchet cannot tell these two candidates apart, whatever its gates. The rows can."""
        everyone, some = (self.traded(self.SILENT, even) for even in (True, False))
        self.assertEqual(public(everyone), public(some))
        self.assertEqual([len(self.people_read(data)) for data in (everyone, some)], [28, 20])
        self.assertEqual(self.score(self.trial('some', public(some)))['verdict'], 'eligible')

    def test_neither_remedy_sees_the_other_problem(self):
        """Published labels show a changed label and no silence. A count of people left out shows only the silence."""
        cases = rows('better'), self.relabelled(True), self.traded(self.SILENT, even=False)
        honest, everyone = self.labels(rows('copy')), self.people_read(rows('copy'))
        self.assertEqual([self.labels(data) != honest for data in cases], [False, True, False])
        self.assertEqual([len(everyone-self.people_read(data)) for data in cases], [0, 0, 8])


if __name__ == '__main__':
    unittest.main()
