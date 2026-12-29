"""Acceptance tests for the next ratchet lock: a kept report must be the trial's own.

`run` and `adopt` take the public report of the locked audit from one directory that all trials
share, under a name made of the checkpoint digests only, and accept exit code 1. The audit exits 1
for a legitimate `fail` or `no_improvement`. Python also exits 1 when a program dies on an
exception. So a trial whose audit died can keep the report of an earlier trial with the same
checkpoints, pass every gate and move the baseline.

Tests marked `known_defect` say what the next lock must do. Under the ratchet lock of 657ffef each
must fail with the stated message, so an unrelated error does not count as the defect. Under any
other lock each must pass. The unmarked tests hold at 657ffef and guard what a fix could break.

All trials go through the command line in a throwaway root on invented rows. No private data.
Findings and limits are in README.md under "Next lock".
"""
import contextlib
import functools
import json
from pathlib import Path
import resource
import shlex
import shutil
import subprocess
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ratchet  # noqa: E402
from test_ratchet import AL, LOCK, Case  # noqa: E402
import test_v07  # noqa: E402
import v07  # noqa: E402

DEFECTIVE = '9a56a409114289e43703d7e7f75978d1dd430e3c9a5cc49793799cb0da070043'   # ratchet lock at 657ffef
UNLIMITED = 'ulimit -S -f "$(ulimit -H -f)"\n'   # shell line that lifts the file size limit set by one test


def known_defect(message):
    """Required of the next lock. The lock of 657ffef must fail the test with `message`."""
    def wrap(test):
        @functools.wraps(test)
        def run(self):
            if LOCK['id'] != DEFECTIVE:
                return test(self)
            with self.assertRaisesRegex(AssertionError, message):
                test(self)
        return run
    return wrap


def rows(kind):
    """Invented paired rows.

    copy     repeats v0.4. The audit says no_improvement
    better   corrects the large errors of v0.4. The audit says pass
    gain     adds one accurate reading and keeps the large errors. The audit says no_improvement
    blank    abstains throughout. The audit says fail
    dead     blank, with one attempt listed as a reading and again as an abstention. The audit
             dies sorting the two, exits 1 and writes nothing
    refused  cites another schema. The audit exits 2 and writes nothing
    """
    data = test_v07.pairs()
    windows = data['windows']
    for row in windows:
        if kind in ('blank', 'dead'):
            row['v07'] = None
        elif kind == 'better' and row['v04'] is not None and abs(row['v04']-row['label']) > 10:
            row['v07'] = row['label']
    if kind == 'gain':
        row = next(r for r in windows if r['usable'] and r['v04'] is None)
        row['v07'] = row['label']
    if kind == 'dead':
        windows.append(dict(windows[0], v07=windows[0]['label']))
    if kind == 'refused':
        data['schema'] = 'v07-pairs/0'
    return data


class Trials(Case):
    """Trials in one throwaway root. They share a commit and, unless told otherwise, all checkpoints."""

    def setUp(self):
        super().setUp()
        self.source = self.root/'source'
        self.source.mkdir()
        git = lambda *a: subprocess.run(['git', '-C', str(self.source), '-c', 'user.name=t', '-c',
                                         'user.email=t@example.invalid', '-c', 'commit.gpgsign=false', *a],
                                        check=True, capture_output=True, text=True).stdout.strip()
        git('init', '-q')
        git('commit', '-q', '--allow-empty', '-m', 'invented adapter')
        self.commit = git('rev-parse', 'HEAD')
        self.adapter = self.root/'adapter.sh'   # adapter.sh BANK train|eval --work W --lock ID
        self.adapter.write_text(f'{UNLIMITED}case $2 in train) cp -R "$1/checkpoints" "$4" ;; '
                                'eval) cp "$1/pairs.json" "$4" ;; esac\n')

    def prepare(self, name, kind, checkpoints='shared'):
        """Write a manifest and the files its adapter hands over. Returns the shared arguments."""
        bank, data = self.root/'bank'/name, rows(kind)
        (bank/'checkpoints').mkdir(parents=True)
        data['freeze'].update(commit=self.commit, start_sha256=None)
        for model, cell in data['freeze']['folds'].items():
            raw = f'invented {checkpoints} {model}\n'.encode()
            (bank/'checkpoints'/f'{model}.bin').write_bytes(raw)
            cell['checkpoint_sha256'] = ratchet.sha(raw)
        (bank/'pairs.json').write_text(json.dumps(data))
        return [self.trial(name, commit=self.commit, start_sha256=None),
                '--work', self.root/'.private'/name, '--source', self.source]

    def run_args(self, name, kind, **kw):
        return ['run', *self.prepare(name, kind, **kw), '--', 'sh', self.adapter, self.root/'bank'/name]

    def run_trial(self, name, kind, **kw):
        return self.cli(*self.run_args(name, kind, **kw))[1]

    def adopt_trial(self, name, kind, **kw):
        args = self.prepare(name, kind, **kw)
        shutil.copytree(self.root/'bank'/name, self.root/'.private'/name)
        return self.cli('adopt', *args)[1]

    @contextlib.contextmanager
    def audit_then(self, lines):
        """Let each audit finish and then run shell `lines` before the ratchet sees it exit.

        They may use $out, the audit's output directory, "$0.out", what it printed, and $code.
        """
        shim, python = self.root/'python.sh', shlex.quote(sys.executable)
        shim.write_text(f'#!/bin/sh\n{UNLIMITED}'
                        'for arg; do [ "$last" = --out ] && out=$arg; last=$arg; done\n'
                        f'{python} "$@" > "$0.out"; code=$?\n{lines}\ncat "$0.out"; exit $code\n')
        shim.chmod(0o700)
        with mock.patch.object(sys, 'executable', str(shim)):
            yield
        if not Path(f'{shim}.out').exists():
            self.skipTest('the ratchet no longer starts the audit through sys.executable')

    def overlap(self):
        """Score `slow`, a copy of v0.4, while `other`, which gains, runs from start to end."""
        other = [sys.executable, HERE/'ratchet.py', '--root', self.root, *self.run_args('other', 'better')]
        bounded = [sys.executable, '-c', 'import subprocess, sys; subprocess.run(sys.argv[1:], timeout=30, '
                                         'stdout=subprocess.DEVNULL)', *other]
        with self.audit_then(shlex.join(map(str, bounded))):
            return self.run_trial('slow', 'copy')

    def evidence(self, name):
        return self.root/'ratchet'/'evidence'/f'{name}.json'

    def own(self, name):
        """The locked audit on this trial's own rows, called here. (private report, public report)"""
        data = json.loads((self.root/'bank'/name/'pairs.json').read_text())
        files = {n: m['checkpoint_sha256'] for n, m in data['freeze']['folds'].items()}
        return v07.audit_pairs(data, AL, files=files)

    def outcomes(self):
        return [e for e in ratchet.read_ledger(self.ledger) if e['kind'] == 'outcome']

    def assertOwn(self, name):
        want, got = self.own(name)[1], json.loads(self.evidence(name).read_text())
        for report in (want, got):   # the selection warning depends on the trials scored before
            report.pop('earlier_candidates', None)
            report['checks'].pop('lock')
        self.assertTrue(got == want, f'{name} kept a report on other rows')

    def assertUnscored(self, name, out):
        """One recorded loss without evidence or counts."""
        self.assertFalse(self.evidence(name).exists(), f'{name} kept evidence that is not a whole report of its own')
        self.assertEqual((out['verdict'], out['scorecard']), ('rejected', None))
        entry = self.outcomes()[-1]
        self.assertEqual((entry['trial']['id'], entry['evidence'][0]['sha256']), (name, None))
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'pass')


class DeadAudit(Trials):
    """The audit dies on an exception: exit 1 and no report."""

    def test_the_invented_rows_kill_the_locked_audit_with_exit_1(self):
        self.prepare('t', 'dead')
        out = self.root/'.private'/'out'
        done = subprocess.run([sys.executable, v07.__file__, 'pairs', str(self.root/'bank'/'t'/'pairs.json'),
                               '--out', str(out)], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (1, ''))
        self.assertIn('TypeError', done.stderr)
        self.assertFalse(list(out.glob('public-*')))

    def test_without_an_earlier_report_it_is_a_recorded_loss(self):
        self.assertUnscored('t', self.run_trial('t', 'dead'))

    def test_after_a_trial_with_other_checkpoints_it_is_a_recorded_loss(self):
        self.run_trial('first', 'better', checkpoints='other')
        self.assertUnscored('later', self.run_trial('later', 'dead'))

    @known_defect('later kept evidence that is not a whole report')
    def test_after_a_trial_with_the_same_checkpoints_it_is_a_recorded_loss(self):
        self.run_trial('first', 'better')
        self.assertUnscored('later', self.run_trial('later', 'dead'))

    @known_defect('later kept evidence that is not a whole report')
    def test_after_an_eligible_no_improvement_it_is_a_recorded_loss(self):
        """That earlier report agrees with exit code 1, so comparing code and verdict is no fix."""
        self.assertEqual(self.run_trial('first', 'gain')['verdict'], 'eligible')
        self.assertUnscored('later', self.run_trial('later', 'dead'))

    @known_defect('later kept evidence that is not a whole report')
    def test_an_adopted_directory_does_not_keep_an_earlier_report(self):
        self.run_trial('first', 'better')
        self.assertUnscored('later', self.adopt_trial('later', 'dead'))

    @known_defect('the baseline moved to a trial nobody scored')
    def test_it_cannot_move_the_baseline(self):
        self.run_trial('first', 'better')
        self.run_trial('later', 'dead')
        self.assertEqual(ratchet.verify(self.root, LOCK, self.ledger)['verdict'], 'pass')
        with contextlib.suppress(ratchet.Refusal):
            ratchet.review(self.note(self.outcomes()[-1]), LOCK, self.ledger)
        self.assertEqual(ratchet.standing(ratchet.read_ledger(self.ledger), LOCK), 'v0.4',
                         'the baseline moved to a trial nobody scored')


class PartialOutput(Trials):
    """The audit, or the copy of its report, ends early."""
    CUT = ('half() { head -c $(($(wc -c < "$1")/2)) "$1" > "$1.half" && mv "$1.half" "$1"; }\n'
           'for file in "$out"/public-*.json "$0.out"; do half "$file"; done\n')

    @known_defect('cut kept evidence that is not a whole report')
    def test_a_report_cut_short_is_not_evidence(self):
        with self.audit_then(self.CUT+'code=1'):
            out = self.run_trial('cut', 'better')
        self.assertUnscored('cut', out)

    @known_defect('full kept evidence that is not a whole report')
    def test_an_evidence_copy_cut_short_is_not_evidence(self):
        """The disk fills while the ratchet itself copies a finished report."""
        args, (soft, hard) = self.run_args('full', 'better'), resource.getrlimit(resource.RLIMIT_FSIZE)
        with self.audit_then(''):
            resource.setrlimit(resource.RLIMIT_FSIZE, (9000, hard))   # half a report, above any ledger here
            try:
                out = self.cli(*args)[1]
            finally:
                resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
        self.assertUnscored('full', out)

    def test_a_killed_audit_is_a_recorded_loss(self):
        self.run_trial('first', 'better')
        with self.audit_then('kill -9 $$'):
            out = self.run_trial('killed', 'better')
        self.assertUnscored('killed', out)

    def test_a_refused_file_is_a_recorded_loss(self):
        self.run_trial('first', 'better')
        out = self.run_trial('later', 'refused')
        self.assertUnscored('later', out)
        self.assertEqual(out['run']['audit_exit'], 2)

    @known_defect('the attempt left no ledger entry')
    def test_a_checkpoint_lost_during_the_audit_is_a_recorded_loss(self):
        lost = self.root/'.private'/'lost'/'checkpoints'/'full.bin'
        with self.audit_then(f'rm {shlex.quote(str(lost))}'), contextlib.suppress(ratchet.Missing):
            self.run_trial('lost', 'better')
        self.assertFalse(lost.exists())
        self.assertEqual([(e['trial']['id'], e['verdict']) for e in self.outcomes()], [('lost', 'rejected')],
                         'the attempt left no ledger entry')


class SameCheckpoints(Trials):
    """Both audits finish. Each trial keeps its own counts, whatever the exit code."""

    def test_a_finished_audit_that_exits_1_is_a_scored_loss(self):
        self.run_trial('first', 'better')
        for name, kind, audit, within5 in (('copy', 'copy', 'no_improvement', 145), ('blank', 'blank', 'fail', 0)):
            out = self.run_trial(name, kind)
            self.assertOwn(name)
            self.assertEqual((out['verdict'], out['audit_verdicts'], out['run']['audit_exit']),
                             ('rejected', [audit], 1))
            self.assertEqual(out['scorecard']['pooled']['candidate']['within5'], within5)
            self.assertFalse({'run', 'evidence', 'provenance'} & set(out['failed']))
            if kind == 'copy':
                self.assertEqual(out['failed'], ['overall_yield_gain'])

    def test_no_improvement_can_still_be_eligible(self):
        """The README allows it: a yield gain with as many large errors as v0.4."""
        self.run_trial('first', 'copy')
        out = self.run_trial('gain', 'gain')
        self.assertOwn('gain')
        self.assertEqual((out['verdict'], out['audit_verdicts'], out['run']['audit_exit']),
                         ('eligible', ['no_improvement'], 1))

    def test_identical_rows_scored_twice_keep_their_report_twice(self):
        """A fix that looks for a changed or newer file would lose the second report."""
        self.run_trial('first', 'copy')
        again, adopted = self.run_trial('again', 'copy'), self.adopt_trial('adopted', 'copy')
        self.assertOwn('again')
        self.assertOwn('adopted')
        self.assertEqual((again['verdict'], again['failed']), ('rejected', ['overall_yield_gain']))
        self.assertEqual((adopted['verdict'], adopted['failed']), ('rejected', ['overall_yield_gain', 'run']))

    def test_the_selection_warning_still_counts_earlier_trials(self):
        """The audit counts other candidates in one log per root. A dead audit does not reset it."""
        self.run_trial('first', 'copy')
        self.run_trial('died', 'dead')
        self.run_trial('third', 'better')
        self.assertOwn('third')
        report = json.loads(self.evidence('third').read_text())
        self.assertEqual((report.get('earlier_candidates'), report['checks']['lock']['status']), (1, 'warn'))

    @known_defect('slow kept a report on other rows')
    def test_a_trial_scored_meanwhile_does_not_lend_its_report(self):
        out = self.overlap()
        self.assertOwn('slow')
        self.assertEqual((out['verdict'], out['failed']), ('rejected', ['overall_yield_gain']))

    @known_defect('the private report of the first trial is gone')
    def test_a_later_trial_leaves_the_earlier_private_report(self):
        self.run_trial('first', 'better')
        self.run_trial('later', 'copy')
        groups = [json.loads(path.read_text()).get('groups') for path in
                  (self.root/'.private').rglob('report-*.json')]
        self.assertIn(self.own('later')[0]['groups'], groups)
        self.assertTrue(self.own('first')[0]['groups'] in groups, 'the private report of the first trial is gone')


class Verify(Trials):
    """Added after reading the patch proposed on qxlsz/sprint-freeze at 2f1915c. Its `verify` fails when the
    audit scored a candidate the ledger had not recorded by then, and nothing recorded later clears that."""

    def recorded(self):
        return [e['trial']['id'] for e in self.outcomes()], self.cli('verify')[1]['verdict']

    def test_overlapping_trials_leave_a_ledger_that_verifies(self):
        self.overlap()
        self.assertEqual(self.recorded(), (['other', 'slow'], 'pass'))

    def test_recording_a_killed_run_lets_the_ledger_verify(self):
        python, args = sys.executable, [str(a) for a in self.run_args('killed', 'copy')]
        code = ('import sys; sys.path.insert(0, sys.argv.pop(1)); sys.executable = sys.argv.pop(1); '
                'import ratchet; ratchet.main(sys.argv[1:])')
        with self.audit_then('kill -9 $PPID'):   # the audit has logged the scoring
            done = subprocess.run([python, '-c', code, str(HERE), sys.executable, '--root', str(self.root), *args],
                                  capture_output=True)
        self.assertEqual((done.returncode, self.outcomes()), (-9, []))
        self.run_trial('next', 'better')
        args[args.index('--work')+1] += '-again'
        self.cli(*args)
        self.assertEqual(self.recorded(), (['next', 'killed'], 'pass'))


class Recorded(unittest.TestCase):
    """The ledger written under the defective lock. It stays at this path when a later lock starts another."""

    def test_no_recorded_trial_repeats_the_checkpoints_and_commit_of_another(self):
        seen = {}
        for entry in ratchet.read_ledger(HERE/'ledger.jsonl'):
            if entry['kind'] != 'outcome' or entry['trial']['kind'] != 'candidate' \
                    or entry['ratchet_lock'] != DEFECTIVE:
                continue
            name, run = entry['trial']['id'], entry.get('run')
            for item in entry['evidence']:
                freeze = ratchet.read_evidence(item, ratchet.REPO)[0]['freeze']
                self.assertEqual(freeze['commit'], entry['trial']['commit'], name)
                self.assertEqual(seen.setdefault((freeze['commit'], v07.tag(freeze)), name), name)
            if run is not None:
                self.assertEqual(run['audit_exit'], int(entry['audit_verdicts'] != ['pass']), name)
        self.assertLessEqual({'v0.7', 'v0.8-clean', 'v0.8-robust', 'v0.8', 'v0.9', 'v0.10'}, set(seen.values()))


if __name__ == '__main__':
    unittest.main()
