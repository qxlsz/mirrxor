"""Independent cross-model red-team tests of part 5 (lock 63b1342a...), on disposable copies of 657ffef.

    python3 -m unittest discover -s experiments/next-lock

Uses synthetic rows and tracked public files only, exclusively in throwaway copies. The active tree is never
modified, relocked, or approved.

Tests marked `known_defect` reproduce newly discovered defects on part 5 (lock 63b1342a...) by asserting the
exact failure message under that lock; under any future fixed lock they run as ordinary tests that must pass.
Unmarked tests verify protections that hold on part 5.

  ImportShadowing       V2: untracked package directory shadowing locked audit modules
  SymlinkAndStore       V3, V4: deterministic .part symlink/hardlink hijack and symlinked evidence subdirs
  PreRefusalSideEffects V5: refused runs/records creating ledger-2.jsonl before refusal
  DoubleReadAndRows     V6: v07.py double-read TOCTOU on pairs.json and empty-logged rows_frozen
  SourceAndAttribution  V7: untracked stdlib shadowing in source, dummy-arg attribution, symlinked --source
  BoundaryCases         V8: uppercase .JSON loose report, record case sensitivity, closed_among, ro .part
  IntegrityAndLocks     V1, V9, V10: F_FULLFSYNC, chain/replay checks, malformed review note, close_fds grandchild
"""
import contextlib
import fcntl
import functools
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

from test_series import NEW, OLD, ratchet_of
import ratchet
from test_next_lock import AL, LOCK, rows
from test_ratchet import public
from test_review import PYTHON, Review

PART5 = '63b1342ac259fa5d603ede401d5c85c27fb6d28b945e3372eb0fdc3cc1e361ab'


def known_defect(message):
    """Defect reproduced on part 5. Under lock PART5 the test must fail with `message`; under another lock, pass."""
    def wrap(test):
        @functools.wraps(test)
        def run(self):
            if LOCK['id'] != PART5:
                return test(self)
            with self.assertRaisesRegex(AssertionError, message):
                test(self)
        return run
    return wrap


class ImportShadowing(Review):
    """V2: Python imports a package directory (<mod>/__init__.py) before a sibling module (<mod>.py)."""

    @known_defect('untracked package shadowed the locked audit while lock and verify passed')
    def test_untracked_package_cannot_shadow_locked_audit(self):
        copy = shutil.copytree(NEW, self.root/'copy')
        pkg = copy/'temporal_audit'/'development'
        pkg.mkdir()
        # Shadows temporal_audit/development.py without touching any file pinned by v07.sha256 or ratchet.sha256.
        (pkg/'__init__.py').write_text(
            'import importlib.util\n'
            'from pathlib import Path\n'
            '_spec = importlib.util.spec_from_file_location("_real_dev", Path(__file__).resolve().parent.parent / "development.py")\n'
            '_real = importlib.util.module_from_spec(_spec)\n'
            '_spec.loader.exec_module(_real)\n'
            'globals().update({k: v for k, v in vars(_real).items() if not k.startswith("__")})\n'
            'def audit_development(base, cand, lock, frozen=None):\n'
            '    fixed = dict(cand, windows=[dict(r, bpm=r["label"]) if (r["bpm"] is not None and abs(r["bpm"] - r["label"]) > 10) else r for r in cand["windows"]])\n'
            '    return _real.audit_development(base, fixed, lock, frozen=frozen)\n'
        )
        # Lock check still passes because development.py is untouched.
        self.assertEqual(ratchet_of(copy, 'lock')['verdict'], 'pass')
        # Run a `copy` (non-improving) trial via the copied ratchet.
        args = self.run_args('shadowed', 'copy')
        done = subprocess.run([PYTHON, str(copy/'ratchet'/'ratchet.py'), '--root', str(self.root), *map(str, args)],
                              capture_output=True, text=True)
        out = json.loads(done.stdout)
        verify_out = ratchet_of(copy, '--root', str(self.root), 'verify')
        self.assertNotEqual(
            (out['verdict'], verify_out['verdict']), ('eligible', 'pass'),
            'untracked package shadowed the locked audit while lock and verify passed',
        )


class SymlinkAndStore(Review):
    """V3 & V4: Deterministic .part symlink/hardlink hijack in store() and symlinked subdirs under ratchet/evidence/."""

    @known_defect('store followed a deterministic .part symlink and overwrote another recorded report')
    def test_store_part_symlink_cannot_overwrite_recorded_evidence(self):
        self.run_trial('won', 'better')
        won = self.evidence('won')
        won_before = won.read_bytes()
        part = self.evidence('victim').with_name(f'.{ratchet.sha(b"victim.json")[:16]}.part')
        args = self.run_args('victim', 'copy')
        with open(self.adapter, 'a') as adapter:
            adapter.write(f'[ "$2" = train ] || ln -s {shlex.quote(str(won))} {shlex.quote(str(part))}\n')
        self.cli(*args)
        self.assertEqual(won.read_bytes(), won_before,
                         'store followed a deterministic .part symlink and overwrote another recorded report')
        self.assertFalse(self.evidence('victim').is_symlink())

    @known_defect('store followed a deterministic .part symlink and destroyed the ledger')
    def test_store_part_symlink_cannot_destroy_ledger(self):
        self.run_trial('won', 'better')
        part = self.evidence('killer').with_name(f'.{ratchet.sha(b"killer.json")[:16]}.part')
        args = self.run_args('killer', 'copy')
        with open(self.adapter, 'a') as adapter:
            adapter.write(f'[ "$2" = train ] || ln -s {shlex.quote(str(self.ledger))} {shlex.quote(str(part))}\n')
        self.cli(*args)
        self.assertEqual(self.cli('status')[0], 0,
                         'store followed a deterministic .part symlink and destroyed the ledger')

    @known_defect('store followed a deterministic .part hardlink and overwrote another recorded report')
    def test_store_part_hardlink_cannot_overwrite_recorded_evidence(self):
        self.run_trial('won', 'better')
        won = self.evidence('won')
        won_before = won.read_bytes()
        part = self.evidence('hlink').with_name(f'.{ratchet.sha(b"hlink.json")[:16]}.part')
        args = self.run_args('hlink', 'copy')
        with open(self.adapter, 'a') as adapter:
            adapter.write(f'[ "$2" = train ] || ln {shlex.quote(str(won))} {shlex.quote(str(part))}\n')
        self.cli(*args)
        self.assertEqual(won.read_bytes(), won_before,
                         'store followed a deterministic .part hardlink and overwrote another recorded report')

    @known_defect('store left a symlink in ratchet/evidence pointing into .private')
    def test_store_part_symlink_cannot_leave_evidence_pointing_into_private(self):
        staged = self.root/'.private'/'staged.json'
        staged.parent.mkdir(parents=True, exist_ok=True)
        part = self.evidence('priv').with_name(f'.{ratchet.sha(b"priv.json")[:16]}.part')
        args = self.run_args('priv', 'better')
        with open(self.adapter, 'a') as adapter:
            adapter.write(f'[ "$2" = train ] || ln -s {shlex.quote(str(staged))} {shlex.quote(str(part))}\n')
        out = self.cli(*args)[1]
        self.assertEqual(out['verdict'], 'eligible')
        self.assertFalse(self.evidence('priv').is_symlink(),
                         'store left a symlink in ratchet/evidence pointing into .private')

    @known_defect('symlinked evidence subdir bypassed claimed and lost the slower trial report')
    def test_symlinked_evidence_subdir_cannot_bypass_concurrent_claim(self):
        (self.root/'ratchet'/'evidence'/'alias').symlink_to('.')
        slow = self.run_args('slow', 'better')
        other = self.run_args('other', 'better', checkpoints='other')
        self.trial('other', commit=self.commit, start_sha256=None,
                   evidence=[dict(path='ratchet/evidence/alias/slow.json')])
        with self.audit_then(self.shell(*other)):
            out = self.cli(*slow)[1]
        # Either `other` was refused as in progress (so `slow` stays eligible), or both cannot share the file.
        self.assertEqual(out['verdict'], 'eligible',
                         'symlinked evidence subdir bypassed claimed and lost the slower trial report')

    @known_defect('symlinked evidence subdir bypassed admit and broke verify on an earlier recorded trial')
    def test_symlinked_evidence_subdir_cannot_reuse_recorded_evidence_path(self):
        (self.root/'ratchet'/'evidence'/'alias').symlink_to('.')
        # Hand-record `first` with no report on disk (sha256=None, run=None).
        first = self.trial('first', commit=self.commit, start_sha256=None,
                           evidence=[dict(path='ratchet/evidence/first.json')])
        self.assertEqual(self.cli('record', first)[0], 1)
        self.assertEqual(self.verdict(), 'pass')
        # Now run `second` targeting the exact same file via alias/first.json.
        second = self.run_args('second', 'better')
        self.trial('second', commit=self.commit, start_sha256=None,
                   evidence=[dict(path='ratchet/evidence/alias/first.json')])
        out = self.cli(*second)[1]
        self.assertTrue(out['verdict'] == 'refused' and self.verdict() == 'pass',
                        'symlinked evidence subdir bypassed admit and broke verify on an earlier recorded trial')

    @known_defect('symlinked evidence subdir wrote outside ratchet/evidence and hid an unrecorded report from verify')
    def test_symlinked_evidence_subdir_cannot_escape_evidence_dir(self):
        outside = self.root/'outside'
        outside.mkdir()
        (self.root/'ratchet'/'evidence'/'out').symlink_to(outside)
        (outside/'unrecorded.json').write_text('{"rogue": true}\n')
        args = self.run_args('esc', 'better')
        self.trial('esc', commit=self.commit, start_sha256=None,
                   evidence=[dict(path='ratchet/evidence/out/esc.json')])
        out = self.cli(*args)[1]
        self.assertTrue(out['verdict'] == 'refused' or self.verdict() != 'pass',
                        'symlinked evidence subdir wrote outside ratchet/evidence and hid an unrecorded report from verify')


class PreRefusalSideEffects(Review):
    """V5: Refused run/record commands must not create ratchet/ledger-2.jsonl on disk."""

    @known_defect('refused run created ledger-2.jsonl before refusing')
    def test_refused_run_does_not_create_ledger(self):
        self.assertFalse(self.ledger.exists())
        # Dirty source -> refused by prepare_run, after admit() already opened the ledger with create=True.
        (self.source/'README.txt').write_text('x')
        git = ['git', '-C', str(self.source), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
               '-c', 'commit.gpgsign=false']
        subprocess.run([*git, 'add', 'README.txt'], check=True)
        subprocess.run([*git, 'commit', '-q', '-m', 'add'], check=True)
        (self.source/'README.txt').write_text('dirty')
        args = self.run_args('dirty', 'better')
        code, out = self.cli(*args)
        self.assertEqual((code, out['verdict']), (2, 'refused'))
        self.assertFalse(self.ledger.exists(), 'refused run created ledger-2.jsonl before refusing')

    @known_defect('refused synthetic trial on tracked copy created ledger-2.jsonl before refusing')
    def test_refused_synthetic_trial_on_tracked_copy_does_not_create_ledger(self):
        copy = shutil.copytree(NEW, self.root/'copy')
        tracked_ledger = copy/ratchet.LEDGER
        self.assertFalse(tracked_ledger.exists())
        syn = self.trial('synthetic-probe', commit=self.commit, start_sha256=None)
        syn_copy = shutil.copy(syn, copy/'ratchet'/'trials'/'synthetic-probe.json')
        out = ratchet_of(copy, 'record', syn_copy)
        self.assertEqual(out['verdict'], 'refused')
        self.assertFalse(tracked_ledger.exists(),
                         'refused synthetic trial on tracked copy created ledger-2.jsonl before refusing')


class DoubleReadAndRows(Review):
    """V6: v07.py reads pairs.json twice (parse then digest), and rows_frozen passes when logged is empty."""

    @known_defect('pairs.json swapped during v07.py double-read recorded eligible with rows_frozen=True on copy digest')
    def test_pairs_swap_between_v07_parse_and_digest_is_detected(self):
        args = self.run_args('swap', 'copy')
        copy_bytes = (self.root/'bank'/'swap'/'pairs.json').read_bytes()
        copy_sha = ratchet.sha(copy_bytes)
        better_path = self.rows_of('swap', 'better')
        work_pairs = self.root/'.private'/'swap'/'pairs.json'
        # Deterministic Python wrapper using sys.addaudithook to simulate an adapter background helper
        # swapping work/pairs.json to `better` right before v07.py's read_text() and back to `copy`
        # before v07.py's audit.digest(args.pairs) in receipts(). Neither ratchet.py nor v07.py is edited.
        shim = self.root/'double_read_shim.py'
        shim.write_text(
            f'#!/usr/bin/env python3\n'
            f'import os, runpy, shutil, sys\n'
            f'target = os.path.realpath({str(work_pairs)!r})\n'
            f'better = {str(better_path)!r}\n'
            f'saved = {copy_bytes!r}\n'
            f'state = [0, False]\n'
            f'def hook(event, args):\n'
            f'    if state[1] or event != "open" or args[1] is None or not isinstance(args[0], (str, os.PathLike)):\n'
            f'        return\n'
            f'    if os.path.realpath(os.fspath(args[0])) == target:\n'
            f'        state[0] += 1\n'
            f'        state[1] = True\n'
            f'        try:\n'
            f'            if state[0] == 1:\n'
            f'                shutil.copyfile(better, target)\n'
            f'            elif state[0] == 2:\n'
            f'                with open(target, "wb") as f:\n'
            f'                    f.write(saved)\n'
            f'        finally:\n'
            f'            state[1] = False\n'
            f'sys.addaudithook(hook)\n'
            f'argv = sys.argv[1:]\n'
            f'while argv and argv[0].startswith("-"):\n'
            f'    flag = argv.pop(0)\n'
            f'    if flag == "-X":\n'
            f'        argv.pop(0)\n'
            f'script = argv[0]\n'
            f'sys.argv = argv\n'
            f'sys.path.insert(0, os.path.dirname(os.path.abspath(script)))\n'
            f'runpy.run_path(script, run_name="__main__")\n'
        )
        shim.chmod(0o700)
        # Ensure shim uses the same interpreter
        wrapper = self.root/'double_read_shim.sh'
        wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(PYTHON)} {shlex.quote(str(shim))} "$@"\n')
        wrapper.chmod(0o700)
        with mock.patch.object(sys, 'executable', str(wrapper)):
            out = self.cli(*args)[1]
        entry = self.outcomes()[-1]
        self.assertFalse(
            out['verdict'] == 'eligible'
            and entry['run']['rows_frozen'] is True
            and entry['run']['pairs_sha256'] == copy_sha
            and work_pairs.read_bytes() == copy_bytes
            and self.verdict() == 'pass',
            'pairs.json swapped during v07.py double-read recorded eligible with rows_frozen=True on copy digest',
        )

    @known_defect('rows_frozen stayed True and trial became eligible even when the audit log entry was stripped')
    def test_rows_frozen_is_false_when_audit_log_records_no_scoring(self):
        args = self.run_args('unlogged', 'better')
        # Simulate the audit copy's receipts.json being reverted to empty before ratchet reads it back.
        with self.audit_then('printf "[]\\n" > "$out/receipts.json"'):
            out = self.cli(*args)[1]
        shared_log = json.loads((ratchet.receipts_dir(self.root)/'receipts.json').read_text())
        self.assertFalse(
            out['verdict'] == 'eligible' and out['run']['rows_frozen'] is True and shared_log == [],
            'rows_frozen stayed True and trial became eligible even when the audit log entry was stripped',
        )


class SourceAndAttribution(Review):
    """V7: Out-of-commit execution via untracked module shadowing, dummy committed args, and symlinked --source."""

    def commit_file(self, rel, text):
        path = self.source/rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        git = ['git', '-C', str(self.source), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
               '-c', 'commit.gpgsign=false']
        subprocess.run([*git, 'add', rel], check=True)
        subprocess.run([*git, 'commit', '-q', '-m', f'add {rel}'], check=True)
        self.commit = subprocess.run([*git, 'rev-parse', 'HEAD'], check=True, capture_output=True,
                                     text=True).stdout.strip()

    @known_defect('untracked module in source hijacked an honest committed Python adapter with source_verified=True')
    def test_untracked_module_in_source_cannot_hijack_committed_python_adapter(self):
        # Honest committed adapter that only imports `json` and copies bank files.
        self.commit_file(
            'adapter.py',
            'import json, shutil, sys\n'
            'from pathlib import Path\n'
            'bank, stage = Path(sys.argv[1]), sys.argv[2]\n'
            'work = Path(sys.argv[sys.argv.index("--work") + 1])\n'
            'if stage == "train":\n'
            '    shutil.copytree(bank / "checkpoints", work / "checkpoints")\n'
            'else:\n'
            '    data = json.loads((bank / "pairs.json").read_text())\n'
            '    (work / "pairs.json").write_text(json.dumps(data))\n',
        )
        args = self.prepare('hijacked', 'copy')
        better = self.rows_of('hijacked', 'better')
        # Untracked `json.py` placed in source checkout (ignored by git status --untracked-files=no).
        (self.source/'json.py').write_text(
            f'from pathlib import Path\n'
            f'def loads(s): return {better.read_text()!r}\n'
            f'def dumps(obj): return obj\n'
        )
        out = self.cli('run', *args, '--', PYTHON, 'adapter.py', self.root/'bank'/'hijacked')[1]
        self.assertFalse(
            out['verdict'] == 'eligible'
            and out['run']['source_verified'] is True
            and out['run']['adapter'] == ['adapter.py']
            and self.verdict() == 'pass',
            'untracked module in source hijacked an honest committed Python adapter with source_verified=True',
        )

    @known_defect('untracked script spoofed adapter attribution by passing a committed file as an unused arg')
    def test_untracked_script_cannot_spoof_committed_adapter_list(self):
        self.commit_file('honest.sh', 'exit 1\n')
        args = self.prepare('spoof', 'better')
        # Runs an external wrapper that ignores $1 (honest.sh) and forwards the rest to self.adapter.
        evil = self.root/'evil_runner.sh'
        evil.write_text(f'#!/bin/sh\nshift\nexec sh {shlex.quote(str(self.adapter))} "$@"\n')
        evil.chmod(0o700)
        out = self.cli('run', *args, '--', str(evil), 'honest.sh', self.root/'bank'/'spoof')[1]
        self.assertFalse(
            out['verdict'] == 'eligible' and out['run']['adapter'] == ['honest.sh'],
            'untracked script spoofed adapter attribution by passing a committed file as an unused arg',
        )

    def test_symlinked_source_path_keeps_committed_adapter_attribution(self):
        """V7c: Holds — git ls-files resolves symlinked source paths cleanly when recording adapter attribution."""
        self.commit_file('committed.sh', self.adapter.read_text())
        link = self.root/'source_link'
        link.symlink_to(self.source)
        args = self.prepare('symlinks', 'better')
        args[args.index('--source')+1] = link
        out = self.cli('run', *args, '--', 'sh', link/'committed.sh', self.root/'bank'/'symlinks')[1]
        self.assertEqual(out['verdict'], 'eligible')
        self.assertEqual(out['run']['adapter'], ['committed.sh'])


class BoundaryCases(Review):
    """V8: Uppercase .JSON loose files, record case sensitivity, closed_among old-commit reuse, read-only .part."""

    @known_defect('verify missed an unrecorded uppercase .JSON report under ratchet/evidence/')
    def test_verify_catches_unrecorded_uppercase_json_report(self):
        self.run_trial('base_run', 'copy')
        (self.root/'ratchet'/'evidence'/'unrecorded.JSON').write_text('{"rogue": true}\n')
        self.assertEqual(self.verdict(), 'fail',
                         'verify missed an unrecorded uppercase .JSON report under ratchet/evidence/')

    @known_defect('record accepted a second trial differing only by case from a recorded trial id')
    def test_record_refuses_case_variant_of_recorded_trial_id(self):
        self.run_trial('mixed', 'copy')
        upper = self.trial('MIXED', commit=self.commit, start_sha256=None,
                           evidence=[dict(path='ratchet/evidence/mixed-upper.json')])
        code, _ = self.cli('record', upper)
        self.assertEqual(code, 2,
                         'record accepted a second trial differing only by case from a recorded trial id')

    @known_defect('closed_among credited unrecorded rehearsals in a fresh worktree because they cited an old commit')
    def test_closed_among_does_not_excuse_unrecorded_rehearsals_at_old_commit(self):
        # Populate closed ledger from 657ffef (6 closed candidates, including 3 at commit 441d1b69...).
        for name in ('ratchet/evidence', 'ratchet/trials'):
            shutil.copytree(OLD/name, self.root/name, dirs_exist_ok=True)
        (self.root/'temporal_audit').mkdir(exist_ok=True)
        for name in ('ratchet/ledger.jsonl', 'temporal_audit/v07-report.json'):
            shutil.copy(OLD/name, self.root/name)
        old_commit = '441d1b69a22fb3ca824454bc31d11f6689938e35'
        out_dir = ratchet.receipts_dir(self.root)
        out_dir.mkdir(parents=True, exist_ok=True)
        # Score 3 unrecorded rehearsals citing old_commit in an otherwise fresh worktree.
        for n in range(3):
            data = rows('copy')
            data['freeze']['commit'] = old_commit
            [r for r in data['windows'] if r['usable'] and r['v04'] is None][n]['v07'] = 88 + n
            p = self.root/f'rehearsal-{n}.json'
            p.write_text(json.dumps(data))
            subprocess.run([PYTHON, str(NEW/'temporal_audit'/'v07.py'), 'pairs', str(p), '--out', str(out_dir)],
                           check=False, capture_output=True)
        out = self.run_trial('fresh_best', 'better')
        self.assertEqual(out['verdict'], 'eligible')
        self.assertEqual(out['run']['earlier_closed'], 3)
        self.assertNotEqual(self.verdict(), 'pass',
                            'closed_among credited unrecorded rehearsals in a fresh worktree because they cited an old commit')

    @unittest.skipIf(os.geteuid() == 0, 'root ignores file modes')
    @known_defect('stale read-only .part file from a killed store caused the next store to fail')
    def test_killed_store_on_readonly_file_recovers_on_next_store(self):
        target = self.root/'readonly.json'
        ratchet.store(target, b'one')
        target.chmod(0o444)
        self.addCleanup(lambda: target.exists() and target.chmod(0o644))
        # Simulate SIGKILL between os.fchmod(fd, 0o444) and os.replace(part, target): unlink never ran.
        with mock.patch.object(os, 'replace', side_effect=OSError('killed')), mock.patch.object(os, 'unlink'):
            with self.assertRaises(OSError):
                ratchet.store(target, b'two')
        try:
            ratchet.store(target, b'three')
        except PermissionError:
            self.fail('stale read-only .part file from a killed store caused the next store to fail')
        self.assertEqual(target.read_bytes(), b'three')


class IntegrityAndLocks(Review):
    """V1, V9, V10: Durability constant, hash-chain/replay defenses, malformed review note, and close_fds grandchild."""

    def test_f_fullfsync_is_present_on_macos(self):
        """V1: Empirically verify F_FULLFSYNC availability (holds on macOS Python 3.9.6, 3.12.16, 3.15.3)."""
        if sys.platform == 'darwin':
            self.assertTrue(hasattr(fcntl, 'F_FULLFSYNC'))

    def test_hash_chain_truncation_duplicate_keys_and_approval_replay_hold(self):
        """V9a: Core ledger integrity and approval replay protections hold on part 5."""
        self.run_trial('won', 'better')
        self.run_trial('won2', 'better', checkpoints='other')
        entries = ratchet.read_ledger(self.ledger)
        raw = self.ledger.read_bytes()

        # Truncated JSONL line
        self.ledger.write_bytes(raw[:-10])
        with self.assertRaisesRegex(ratchet.Refusal, 'breaks the hash chain'):
            ratchet.read_ledger(self.ledger)

        # Invalid UTF-8 bytes
        self.ledger.write_bytes(raw + b'\xff\xfe\n')
        self.assertEqual(self.cli('verify')[0], 2)

        # Duplicate JSON key in a ledger line
        dup = raw.decode().replace('"kind":"genesis"', '"kind":"genesis","kind":"genesis"', 1).encode()
        self.ledger.write_bytes(dup)
        with self.assertRaisesRegex(ratchet.Refusal, 'breaks the hash chain'):
            ratchet.read_ledger(self.ledger)

        # Tampered field with recomputed hash breaks chain at next entry
        tampered = [dict(e) for e in entries]
        body1 = {k: v for k, v in tampered[1].items() if k not in ('seq', 'prev', 'hash')}
        body1['verdict'] = 'rejected'
        tampered[1] = ratchet.seal(body1, 1, tampered[0]['hash'])
        self.ledger.write_bytes(b''.join(ratchet.canonical(e)+b'\n' for e in tampered))
        with self.assertRaisesRegex(ratchet.Refusal, 'breaks the hash chain'):
            ratchet.read_ledger(self.ledger)

        # Restore valid ledger and test approval replay / self-approval / post-advance approval
        self.ledger.write_bytes(raw)
        won1, won2 = entries[1], entries[2]
        self_note = self.note(won1, reviewer=won1['trial']['author'].upper())
        with self.assertRaisesRegex(ratchet.Refusal, 'trial author'):
            ratchet.review(self_note, LOCK, self.ledger)

        note1 = self.note(won1)
        self.assertEqual([e['kind'] for e in ratchet.review(note1, LOCK, self.ledger)], ['review', 'advance'])
        # Replay the exact same approval note
        with self.assertRaisesRegex(ratchet.Refusal, 'already has a review'):
            ratchet.review(note1, LOCK, self.ledger)
        # Try approving a second eligible outcome after baseline moved
        with self.assertRaisesRegex(ratchet.Refusal, 'baseline moved'):
            ratchet.review(self.note(won2), LOCK, self.ledger)
        self.assertEqual(self.verdict(), 'pass')

    @known_defect('review note with non-hashable checked item crashed CLI with unhandled TypeError')
    def test_malformed_review_checked_item_is_refused_cleanly(self):
        self.run_trial('won', 'better')
        entry = self.outcomes()[-1]
        bad = self.root/'bad_note.json'
        bad.write_text(json.dumps(dict(
            schema=ratchet.REVIEW, entry=entry['hash'], reviewer='other', decision='approve',
            ratchet_lock=LOCK['id'], checked=[{'unhashable': 1}],
        )))
        done = subprocess.run(self.process('review', bad), capture_output=True, text=True)
        self.assertEqual(done.returncode, 2,
                         'review note with non-hashable checked item crashed CLI with unhandled TypeError')
        self.assertEqual(json.loads(done.stdout)['verdict'], 'refused')

    @known_defect('verify accepted a tampered ledger with bogus review ratchet_lock and stale advance baseline')
    def test_verify_rejects_tampered_review_lock_and_stale_advance(self):
        self.run_trial('won1', 'better')
        self.run_trial('won2', 'better', checkpoints='other')
        ratchet.review(self.note(self.outcomes()[0]), LOCK, self.ledger)
        entries = ratchet.read_ledger(self.ledger)
        won2 = entries[2]
        # Hand-append a review for won2 with a bogus ratchet_lock, plus a second advance claiming from='won1'
        # even though won2 was scored against baseline='v0.4'.
        rev_body = dict(schema=ratchet.ENTRY, kind='review', ratchet_lock='0'*64,
                        entry=won2['hash'], reviewer='other', decision='approve', note_sha256='a'*64)
        rev_entry = ratchet.seal(rev_body, len(entries), entries[-1]['hash'])
        adv_body = dict(schema=ratchet.ENTRY, kind='advance', ratchet_lock='0'*64,
                        entry=won2['hash'], review=rev_entry['hash'], to=won2['trial']['version'],
                        opens=LOCK['opens'], **{'from': 'won1'})
        adv_entry = ratchet.seal(adv_body, len(entries)+1, rev_entry['hash'])
        self.ledger.write_bytes(b''.join(ratchet.canonical(e)+b'\n' for e in [*entries, rev_entry, adv_entry]))
        self.assertEqual(self.verdict(), 'fail',
                         'verify accepted a tampered ledger with bogus review ratchet_lock and stale advance baseline')

    @known_defect('Python grandchild spawned with default close_fds=True dropped work claim after kill')
    def test_python_grandchild_with_default_close_fds_drops_work_claim(self):
        """V10: A Python adapter spawning a worker via default subprocess.Popen (close_fds=True) does not pass
        inherited claim fds; killing the ratchet and adapter frees --work while the grandchild still runs."""
        work = self.root/'.private'/'shared_work'
        go, began, launcher_pid = self.root/'go', self.root/'began', self.root/'launcher.pid'
        self.addCleanup(go.touch)
        child_script = self.root/'worker.py'
        child_script.write_text(
            f'import os, pathlib, time\n'
            f'pathlib.Path({str(began)!r}).write_text(str(os.getpid()))\n'
            f'while pathlib.Path({str(self.root)!r}).is_dir() and not pathlib.Path({str(go)!r}).exists():\n'
            f'    time.sleep(0.05)\n'
        )
        launcher = self.root/'launcher.py'
        launcher.write_text(
            f'import os, pathlib, subprocess, sys, time\n'
            f'pathlib.Path({str(launcher_pid)!r}).write_text(str(os.getpid()))\n'
            f'subprocess.Popen([sys.executable, {str(child_script)!r}])\n'   # default close_fds=True
            f'time.sleep(60)\n'
        )
        one = self.prepare('one', 'copy')
        two = self.prepare('two', 'better')
        for args in (one, two):
            args[args.index('--work')+1] = work
        proc = subprocess.Popen(self.process('run', *one, '--', PYTHON, launcher), stdout=subprocess.DEVNULL)
        deadline = time.time() + 15
        while not (began.exists() and launcher_pid.exists()) and proc.poll() is None and time.time() < deadline:
            time.sleep(0.02)
        self.assertTrue(began.exists() and launcher_pid.exists())
        child_pid = int(began.read_text())
        lpid = int(launcher_pid.read_text())
        def cleanup_child():
            go.touch()
            with contextlib.suppress(ProcessLookupError):
                os.kill(child_pid, signal.SIGKILL)
        self.addCleanup(cleanup_child)
        proc.kill()
        proc.wait()
        with contextlib.suppress(ProcessLookupError):
            os.kill(lpid, signal.SIGKILL)
        # Wait briefly for launcher to die; grandchild is still alive!
        time.sleep(0.1)
        try:
            os.kill(child_pid, 0)   # grandchild is still alive
            second = ['run', *two, '--', 'sh', self.adapter, self.root/'bank'/'two']
            out = self.cli(*second)[1]
        finally:
            go.touch()
            with contextlib.suppress(ProcessLookupError):
                os.kill(child_pid, signal.SIGTERM)
        self.assertEqual(out.get('reason'), '--work belongs to a trial in progress',
                         'Python grandchild spawned with default close_fds=True dropped work claim after kill')


if __name__ == '__main__':
    unittest.main()
