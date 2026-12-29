"""The complete patch for the next ratchet lock, tried in throwaway copies of 657ffef. This tree is only read.

    python3 -m unittest discover -s experiments/next-lock

Needs git, a shell and commit 657ffef. Uses tracked public files and invented rows. No private data, no real
trial, and nothing here is applied, relocked or approved outside the copies.

  Series    the five parts apply in order, give the pinned code and touch nothing else
  Checks    the 21 checks of ratchet/test_next_lock.py and the ratchet's own suite, on the patched copy
  Witness   a candidate is eligible only through a witnessed run
  Ledgers   the old ledger still verifies, and the next one is anchored to it
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
BASE = '657ffef4210ce79bab00732a2bb13932f85eac49'
CODE = '92fb2bf195c954a45d4dd672763bcb3197d011dc5949776bb12c5828e821b78f'   # SHA-256 of ratchet/ratchet.py there
PARTS = {   # and after each part
    '1-proposed.patch': '884fc6b78ed7a3b63f16e4d899334f70949a08f00c02f455c75b0dab9bdc5fba',
    '2-five-additions.patch': '9b5b838317ac3cb3a5db5eab9aeafa2fad20abb5dc703cf32a1d83516972bc56',
    '3-witnessed-runs.patch': '242bb219b715886d9d079aeb36bb54e59c364bd47d35f6a5bec7aa82613821a8',
    '4-ledger-anchor.patch': '0d00e77423b29fa35e15c63fe3246bd9ba6c567c27ff9078a4f9805a989d1670',
    '5-own-work.patch': '398c56d7512feb0bb9e99e2c45261cc19af29dad8d366892e923fc0680727333'}
OLD_LOCK = '9a56a409114289e43703d7e7f75978d1dd430e3c9a5cc49793799cb0da070043'
NEW_LOCK = '63b1342ac259fa5d603ede401d5c85c27fb6d28b945e3372eb0fdc3cc1e361ab'   # in a copy, with the ledger of BASE
HEAD = '07a43b15551ef5375a662adaf671ce1ab42619180dbfa8607ef91d26ef6227ee'       # last entry of that ledger
CHECKS = ('DeadAudit', 'PartialOutput', 'SameCheckpoints', 'Verify', 'Recorded')
SUITE = ('Tracked', 'Gates', 'Ledger', 'Closed', 'Adapter')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(path):
    """A copy of 657ffef without a repository, plus the 21 checks, which are younger."""
    path.mkdir()
    files = subprocess.run(['git', '-C', str(REPO), 'archive', BASE], check=True, stdout=subprocess.PIPE).stdout
    subprocess.run(['tar', '-x', '-C', str(path)], input=files, check=True)
    shutil.copy(REPO/'ratchet'/'test_next_lock.py', path/'ratchet')
    return path


def patch(copy, *parts):
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(copy.parent))   # not the repository a copy may lie in
    subprocess.run(['git', 'apply', *(str(HERE/part) for part in parts)], cwd=copy, env=env, check=True)


def relock(copy):
    subprocess.run(['sh', 'ratchet/relock.sh'], cwd=copy, check=True)


def ratchet_of(copy, *argv):
    """What the ratchet of a copy prints, from its own process."""
    done = subprocess.run([sys.executable, str(copy/'ratchet'/'ratchet.py'), *map(str, argv)], capture_output=True)
    return json.loads(done.stdout)


def run_tests(copy, names):
    """One process per test class, all at once. Returns how many ran, the names that failed and how many skipped."""
    def one(name):
        done = subprocess.run([sys.executable, '-m', 'unittest', name], cwd=copy/'ratchet', capture_output=True,
                              text=True)
        count = lambda pattern: int((re.search(pattern, done.stderr) or [0, 0])[1])
        return (count(r'Ran (\d+) test'), re.findall(r'^(?:FAIL|ERROR): (\w+)', done.stderr, re.M),
                count(r'skipped=(\d+)'))
    with ThreadPoolExecutor(len(names)) as pool:
        ran, failed, skipped = zip(*pool.map(one, names))
    return sum(ran), sorted(name for names in failed for name in names), sum(skipped)


COPIES = tempfile.TemporaryDirectory()   # removed at exit
ROOT = Path(COPIES.name).resolve()
OLD, NEW = export(ROOT/'old'), export(ROOT/'new')
patch(NEW, *PARTS)
relock(NEW)
sys.path.insert(0, str(NEW/'ratchet'))   # the imports below are the patched copy, not this tree
import ratchet  # noqa: E402
import test_next_lock  # noqa: E402
import test_ratchet  # noqa: E402


class Series(unittest.TestCase):
    def test_the_parts_apply_in_order_and_give_the_pinned_code(self):
        copy = export(ROOT/'series')
        self.assertEqual(digest(copy/'ratchet'/'ratchet.py'), CODE)
        for part, code in PARTS.items():
            patch(copy, part)
            self.assertEqual(digest(copy/'ratchet'/'ratchet.py'), code, part)
        relock(copy)
        self.assertEqual(ratchet_of(copy, 'lock')['lock'], NEW_LOCK)

    def test_only_the_ratchet_its_tests_and_relock_change(self):
        """So the audit locks, the scoring rules, the evidence, the trials and the old ledger are the same bytes."""
        files = [{str(p.relative_to(copy)): digest(p) for p in copy.rglob('*') if p.is_file() and p.suffix != '.pyc'}
                 for copy in (OLD, NEW)]
        self.assertEqual({name for name, _ in files[0].items() ^ files[1].items()},
                         {f'ratchet/{name}' for name in ('ratchet.py', 'ratchet.sha256', 'relock.sh',
                                                         'test_ratchet.py')})

    def test_gates_thresholds_and_baseline_are_the_same(self):
        old, new = ratchet_of(OLD, 'lock'), ratchet_of(NEW, 'lock')
        self.assertEqual((old.pop('lock'), new.pop('lock')), (OLD_LOCK, NEW_LOCK))
        self.assertEqual(old, new)

    def test_this_tree_still_runs_the_old_ratchet(self):
        differs = lambda *argv: subprocess.run(['git', '-C', str(REPO), 'diff', '--quiet', *argv]).returncode
        self.assertFalse(differs(BASE, '--', 'temporal_audit', 'pulse', *(f'ratchet/{name}' for name in (
            'ratchet.py', 'ratchet-lock.json', 'ratchet.sha256', 'relock.sh', 'test_ratchet.py'))))
        self.assertFalse(differs('--diff-filter=MD', BASE, '--', 'ratchet/evidence', 'ratchet/trials'))
        self.assertFalse((REPO/ratchet.LEDGER).exists())


class Checks(unittest.TestCase):
    def test_all_21_checks_pass_on_the_complete_patch(self):
        self.assertNotEqual(NEW_LOCK, test_next_lock.DEFECTIVE)   # so the marked defects must be gone
        self.assertEqual(run_tests(NEW, [f'test_next_lock.{name}' for name in CHECKS]), (21, [], 0))

    def test_the_ratchet_suite_passes_on_the_complete_patch(self):
        self.assertEqual(run_tests(NEW, [f'test_ratchet.{name}' for name in SUITE]), (71, [], 0))

    def test_the_proposal_alone_fails_six_of_the_21(self):
        copy = export(ROOT/'proposal')
        patch(copy, '1-proposed.patch')
        relock(copy)
        self.assertEqual(run_tests(copy, [f'test_next_lock.{name}' for name in CHECKS]), (21, [
            'test_a_checkpoint_lost_during_the_audit_is_a_recorded_loss',
            'test_a_later_trial_leaves_the_earlier_private_report', 'test_a_report_cut_short_is_not_evidence',
            'test_an_evidence_copy_cut_short_is_not_evidence', 'test_overlapping_trials_leave_a_ledger_that_verifies',
            'test_recording_a_killed_run_lets_the_ledger_verify'], 0))


class Witness(test_next_lock.Trials):
    def test_the_same_report_is_eligible_only_through_a_witnessed_run(self):
        typed = self.trial('typed', test_ratchet.public(test_ratchet.better()))
        self.assertEqual(ratchet_of(OLD, '--root', self.root, 'score', typed)['verdict'], 'eligible')
        for mode in ('score', 'record'):
            out = self.cli(mode, typed)[1]
            self.assertEqual((out['verdict'], out['failed']), ('rejected', ['run']), mode)
        with self.assertRaises(ratchet.Refusal):
            ratchet.review(self.note(self.outcomes()[-1]), test_next_lock.LOCK, self.ledger)
        self.assertEqual(self.adopt_trial('adopted', 'better')['failed'], ['run'])
        self.assertEqual(self.run_trial('seen', 'better')['verdict'], 'eligible')


class Ledgers(test_next_lock.Trials):
    """A throwaway root that holds the public records of 657ffef. Trials added to it are invented."""

    def setUp(self):
        super().setUp()
        for name in ('ratchet/evidence', 'ratchet/trials'):
            shutil.copytree(OLD/name, self.root/name, dirs_exist_ok=True)
        (self.root/'temporal_audit').mkdir()
        for name in ('ratchet/ledger.jsonl', 'temporal_audit/v07-report.json'):
            shutil.copy(OLD/name, self.root/name)

    def test_the_old_ratchet_verifies_the_old_ledger_of_this_tree(self):
        out = ratchet_of(OLD, '--root', REPO, 'verify', '--anchor', BASE)
        self.assertEqual((out['verdict'], out['problems'], out['other_lock']), ('pass', [], 0))
        self.assertEqual(out['recomputed'], out['entries']-1)
        self.assertEqual(ratchet.read_ledger(REPO/'ratchet'/'ledger.jsonl')[7]['hash'], HEAD)

    def test_the_next_ledger_names_the_old_one_and_both_verify(self):
        entry = self.run_trial('invented', 'copy')
        self.assertEqual(ratchet.read_ledger(self.ledger)[0]['closes'],
                         dict(ledger='ratchet/ledger.jsonl', entries=8, head=HEAD, ratchet_lock=OLD_LOCK))
        self.assertEqual((entry['seq'], entry['prior_candidates']), (1, 6))   # six candidates came before
        new, old = self.cli('verify')[1], ratchet_of(OLD, '--root', self.root, 'verify')
        self.assertEqual((new['verdict'], new['problems'], new['recomputed']), ('pass', [], 1))
        self.assertEqual((old['verdict'], old['problems'], old['recomputed'], old['head']), ('pass', [], 7, HEAD))

    def test_an_id_of_the_old_ledger_is_refused_before_anything_runs(self):
        out = self.run_trial('v0.9', 'better')
        self.assertEqual((out['verdict'], out['reason']),
                         ('refused', 'trial v0.9 is already recorded. A new attempt needs a new trial id'))
        self.assertFalse((self.root/'.private').exists())

    def test_the_next_lock_pins_the_old_ledger(self):
        copy = shutil.copytree(NEW, self.root/'copy')
        with open(copy/'ratchet'/'ledger.jsonl', 'a') as ledger:
            ledger.write('\n')
        for mode in ('lock', 'verify', 'status'):
            self.assertEqual(ratchet_of(copy, mode)['reason'], 'ledger.jsonl differs from ratchet.sha256')

    def test_recorded_outcomes_keep_their_verdict_and_failed_gates(self):
        """A comparison, not a record. Only v0.7 gains a failure, `run`, since it was recorded by hand."""
        gained = {}
        for entry in ratchet.read_ledger(OLD/'ratchet'/'ledger.jsonl')[1:]:
            again = ratchet.outcome(*ratchet.load_trial(ratchet.find_trial(OLD, entry)), OLD, test_next_lock.LOCK,
                                    entry.get('run'))
            self.assertEqual(again['verdict'], entry['verdict'])
            gained[entry['trial']['id']] = [name for name in again['failed'] if name not in entry['failed']]
            self.assertLessEqual(set(entry['failed']), set(again['failed']))
        self.assertEqual({name: extra for name, extra in gained.items() if extra}, {'v0.7': ['run']})
        self.assertEqual(len(gained), 7)


if __name__ == '__main__':
    unittest.main()
