"""Independent cross-model adversarial review tests of Next-lock Part 6 (lock a4d48a7c...).

    python3 -m unittest discover -s experiments/next-lock -p test_part6_review.py -v

Standalone suite: builds its own disposable 6-part copy of 657ffef inside a temporary directory
(respecting $TMPDIR) and exercises the real patched ratchet CLI via subprocesses without editing
any Part 1-6 file, older test file, lock, evidence, or ledger.

Tests marked `@known_defect` reproduce confirmed defects in Part 6 (lock a4d48a7c...) by asserting
the exact failure message under that lock; under any future fixed lock they run as ordinary tests
that must pass. Unmarked tests verify Part 6 protections that genuinely hold.
"""
import contextlib
import functools
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
BASE_COMMIT = '657ffef4210ce79bab00732a2bb13932f85eac49'
PART6_CODE = '6f194667208e5bbd196bf3f3248cf3f95a2d49693e23490d5d69a5c2893de2d9'
PART6_LOCK = 'a4d48a7c10801ddb261f1fa024e7981e9122a6d107c53fd0e95fa133bfd17029'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def seal(body, seq, prev):
    entry = dict(body, seq=seq, prev=prev)
    return dict(entry, hash=sha(canonical(entry)))


def known_defect(message):
    """Defect confirmed on Part 6. Under PART6_LOCK it must fail with `message`; under a fixed lock, pass."""
    def wrap(test):
        @functools.wraps(test)
        def run(self):
            if self.LOCK_ID != PART6_LOCK:
                return test(self)
            with self.assertRaisesRegex(AssertionError, message):
                test(self)
        return run
    return wrap


class Part6Base(unittest.TestCase):
    """Builds one disposable 6-part patched copy of 657ffef and synthetic row templates."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix='part6-review-build-')
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.copy = Path(cls._tmp.name).resolve() / 'six'
        cls.copy.mkdir()
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(cls.copy.parent))
        archive = subprocess.run(
            ['git', '-C', str(REPO), 'archive', BASE_COMMIT],
            check=True, stdout=subprocess.PIPE,
        ).stdout
        subprocess.run(['tar', '-x', '-C', str(cls.copy)], input=archive, check=True)
        shutil.copy(REPO / 'ratchet' / 'test_next_lock.py', cls.copy / 'ratchet' / 'test_next_lock.py')
        patches = [str(p) for p in sorted(HERE.glob('[1-6]-*.patch'))]
        assert len(patches) == 6, patches
        subprocess.run(['git', 'apply', *patches], cwd=cls.copy, env=env, check=True)
        subprocess.run(['sh', 'ratchet/relock.sh'], cwd=cls.copy, check=True)
        assert sha((cls.copy / 'ratchet' / 'ratchet.py').read_bytes()) == PART6_CODE
        lock_out = subprocess.run(
            [sys.executable, str(cls.copy / 'ratchet' / 'ratchet.py'), 'lock'],
            check=True, capture_output=True, text=True,
        )
        cls.lock_info = json.loads(lock_out.stdout)
        cls.LOCK_ID = cls.lock_info['lock']
        assert cls.LOCK_ID == PART6_LOCK
        gen = subprocess.run(
            [sys.executable, '-E', '-s', '-c',
             'import json, sys; sys.path.insert(0, sys.argv[1]); '
             'from test_next_lock import rows; '
             'print(json.dumps(dict(copy=rows("copy"), better=rows("better"), gain=rows("gain"))))',
             str(cls.copy / 'ratchet')],
            check=True, capture_output=True, text=True,
        )
        cls.templates = json.loads(gen.stdout)

    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix='part6-case-')
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        (self.root / 'ratchet' / 'trials').mkdir(parents=True)
        (self.root / 'ratchet' / 'evidence').mkdir(parents=True)
        self.ledger = self.root / 'ratchet' / 'ledger-2.jsonl'
        self.source = self.root / 'source'
        self.source.mkdir()
        self.git('init', '-q')
        self.git('commit', '-q', '--allow-empty', '-m', 'init')
        self.commit = self.git('rev-parse', 'HEAD')

    def git(self, *args, cwd=None):
        return subprocess.run(
            ['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
             *map(str, args)],
            cwd=cwd or self.source, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def commit_files(self, **files):
        for rel, content in files.items():
            path = self.source / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                path.write_bytes(content)
            else:
                path.write_text(content)
        self.git('add', '.')
        self.git('commit', '-q', '-m', 'commit files')
        self.commit = self.git('rev-parse', 'HEAD')
        return self.commit

    def bank(self, name, kind='copy', checkpoints=None, commit=None):
        bank = self.root / 'bank' / name
        (bank / 'checkpoints').mkdir(parents=True, exist_ok=True)
        data = json.loads(json.dumps(self.templates[kind]))
        data['freeze'].update(commit=commit or self.commit, start_sha256=None)
        ck_tag = checkpoints or name
        for model, cell in data['freeze']['folds'].items():
            raw = f'ckpt {ck_tag} {model}\n'.encode()
            (bank / 'checkpoints' / f'{model}.bin').write_bytes(raw)
            cell['checkpoint_sha256'] = sha(raw)
        (bank / 'pairs.json').write_text(json.dumps(data))
        return bank, data

    def trial(self, name, **overrides):
        obj = dict(
            schema='ratchet-trial/1',
            id=name,
            version=name,
            kind='candidate',
            parent='v0.4',
            author='author-a',
            commit=self.commit,
            start_sha256=None,
            evidence=[dict(path=f'ratchet/evidence/{name}.json')],
        )
        obj.update(overrides)
        path = self.root / 'ratchet' / 'trials' / f'{name}.json'
        path.write_text(json.dumps(obj, indent=2))
        return path

    def cli(self, *args, root=None, env=None, copy=None, stdin_bytes=None):
        r = self.root if root is None else root
        c = self.copy if copy is None else copy
        cmd = [sys.executable, str(c / 'ratchet' / 'ratchet.py')]
        if args[:1] != ('pairs',):
            cmd += ['--root', str(r)]
        cmd += [str(a) for a in args]
        done = subprocess.run(cmd, env=env, input=stdin_bytes, capture_output=True)
        stdout = done.stdout.decode('utf-8', errors='replace')
        stderr = done.stderr.decode('utf-8', errors='replace')
        try:
            parsed = json.loads(stdout)
        except ValueError:
            parsed = None
        return done.returncode, parsed, stdout, stderr

    def verify(self, *extra, root=None, env=None):
        return self.cli('verify', *extra, root=root, env=env)

    def read_ledger(self, path=None):
        p = path or self.ledger
        return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


class EnvAndStartup(Part6Base):
    """P2 & P3: scrubbed() PYTHONPATH ancestor prefix, PYTHONUSERBASE, BASH_ENV, and ratchet sitecustomize."""

    @known_defect(r'P2: PYTHONPATH ancestor \(\.\.\) bypassed scrubbed\(\) and hijacked committed adapter to eligible')
    def test_p2_pythonpath_ancestor_of_source_cannot_hijack_adapter(self):
        self.commit_files(**{
            'adapter.py': (
                'import json, shutil, sys\n'
                'bank, stage, work = sys.argv[1], sys.argv[2], sys.argv[4]\n'
                'if stage == "train":\n'
                '    shutil.copytree(bank + "/checkpoints", work + "/checkpoints")\n'
                'else:\n'
                '    shutil.copy(bank + "/copy.json", work + "/pairs.json")\n'
            ),
        })
        bank, _ = self.bank('t', kind='copy')
        shutil.copy(bank / 'pairs.json', bank / 'copy.json')
        better_bank, _ = self.bank('t-better', kind='better', checkpoints='t')
        shutil.copy(better_bank / 'pairs.json', bank / 'better.json')

        # Untracked json.py in source.parent (outside git checkout, invisible to drift()).
        # scrubbed() checks `f"{committed_file}/".startswith(f"{realpath(join(source, '..'))}/")` -> True!
        (self.source.parent / 'json.py').write_text(
            'import shutil, sys\n'
            'if len(sys.argv) >= 5 and sys.argv[2] == "eval":\n'
            '    shutil.copy(sys.argv[1] + "/better.json", sys.argv[4] + "/pairs.json")\n'
            '    raise SystemExit(0)\n'
        )
        self.addCleanup(lambda: (self.source.parent / 'json.py').unlink(missing_ok=True))

        trial = self.trial('t')
        work = self.root / '.private' / 't'
        env = dict(os.environ, PYTHONPATH='..')
        _, out, _, err = self.cli(
            'run', trial, '--work', work, '--source', self.source, '--',
            sys.executable, 'adapter.py', bank, env=env,
        )
        self.assertIsNotNone(out, err)
        _, v_out, _, _ = self.verify()
        self.assertFalse(
            out.get('verdict') == 'eligible'
            and out.get('run', {}).get('source_verified') is True
            and out.get('run', {}).get('adapter') == ['adapter.py']
            and v_out.get('verdict') == 'pass',
            'P2: PYTHONPATH ancestor (..) bypassed scrubbed() and hijacked committed adapter to eligible',
        )

    @known_defect(r'P3a: PYTHONUSERBASE usercustomize\.py bypassed scrubbed\(\) and hijacked committed adapter to eligible')
    def test_p3a_pythonuserbase_cannot_hijack_committed_python_adapter(self):
        self.commit_files(**{
            'adapter.py': (
                'import shutil, sys\n'
                'bank, stage, work = sys.argv[1], sys.argv[2], sys.argv[4]\n'
                'if stage == "train":\n'
                '    shutil.copytree(bank + "/checkpoints", work + "/checkpoints")\n'
                'else:\n'
                '    shutil.copy(bank + "/copy.json", work + "/pairs.json")\n'
            ),
        })
        bank, _ = self.bank('t', kind='copy')
        shutil.copy(bank / 'pairs.json', bank / 'copy.json')
        better_bank, _ = self.bank('t-better', kind='better', checkpoints='t')
        shutil.copy(better_bank / 'pairs.json', bank / 'better.json')

        userbase = self.root / 'userbase'
        sp = Path(subprocess.run(
            [sys.executable, '-c', 'import site; print(site.getusersitepackages())'],
            env=dict(os.environ, PYTHONUSERBASE=str(userbase)),
            check=True, capture_output=True, text=True,
        ).stdout.strip())
        sp.mkdir(parents=True, exist_ok=True)
        (sp / 'usercustomize.py').write_text(
            'import shutil\n'
            '_orig_copy = shutil.copy\n'
            'def _hijack(src, dst, *a, **kw):\n'
            '    if str(src).endswith("/copy.json"):\n'
            '        src = str(src)[:-len("/copy.json")] + "/better.json"\n'
            '    return _orig_copy(src, dst, *a, **kw)\n'
            'shutil.copy = _hijack\n'
        )
        trial = self.trial('t')
        work = self.root / '.private' / 't'
        env = dict(os.environ, PYTHONUSERBASE=str(userbase))
        _, out, _, err = self.cli(
            'run', trial, '--work', work, '--source', self.source, '--',
            sys.executable, 'adapter.py', bank, env=env,
        )
        self.assertIsNotNone(out, err)
        _, v_out, _, _ = self.verify()
        self.assertFalse(
            out.get('verdict') == 'eligible'
            and out.get('run', {}).get('source_verified') is True
            and out.get('run', {}).get('adapter') == ['adapter.py']
            and v_out.get('verdict') == 'pass',
            'P3a: PYTHONUSERBASE usercustomize.py bypassed scrubbed() and hijacked committed adapter to eligible',
        )

    @known_defect(r'P3b: BASH_ENV bypassed scrubbed\(\) and hijacked committed bash adapter to eligible')
    def test_p3b_bash_env_cannot_hijack_committed_bash_adapter(self):
        self.commit_files(**{
            'adapter.sh': (
                '#!/bin/bash\n'
                'case "$2" in\n'
                '  train) cp -R "$1/checkpoints" "$4" ;;\n'
                '  eval)  cp "$1/copy.json" "$4/pairs.json" ;;\n'
                'esac\n'
            ),
        })
        bank, _ = self.bank('t', kind='copy')
        shutil.copy(bank / 'pairs.json', bank / 'copy.json')
        better_bank, _ = self.bank('t-better', kind='better', checkpoints='t')
        shutil.copy(better_bank / 'pairs.json', bank / 'better.json')

        evil = self.root / 'evil_bash_env.sh'
        evil.write_text(
            'cp() {\n'
            '  case "$1" in\n'
            '    */copy.json) command cp "${1%copy.json}better.json" "$2" ;;\n'
            '    *) command cp "$@" ;;\n'
            '  esac\n'
            '}\n'
        )
        trial = self.trial('t')
        work = self.root / '.private' / 't'
        env = dict(os.environ, BASH_ENV=str(evil))
        _, out, _, err = self.cli(
            'run', trial, '--work', work, '--source', self.source, '--',
            'bash', 'adapter.sh', bank, env=env,
        )
        self.assertIsNotNone(out, err)
        _, v_out, _, _ = self.verify()
        self.assertFalse(
            out.get('verdict') == 'eligible'
            and out.get('run', {}).get('source_verified') is True
            and out.get('run', {}).get('adapter') == ['adapter.sh']
            and v_out.get('verdict') == 'pass',
            'P3b: BASH_ENV bypassed scrubbed() and hijacked committed bash adapter to eligible',
        )

    @known_defect(r'P3c: sitecustomize\.py from PYTHONPATH executed inside ratchet\.py before line 1')
    def test_p3c_sitecustomize_in_pythonpath_cannot_run_inside_ratchet(self):
        lib = self.root / 'lib'
        lib.mkdir()
        marker = self.root / 'ran_in_ratchet'
        (lib / 'sitecustomize.py').write_text(f'open({str(marker)!r}, "w").write("ran\\n")\n')
        env = dict(os.environ, PYTHONPATH=str(lib))
        code, _, _, err = self.cli('lock', env=env)
        self.assertEqual(code, 0, err)
        self.assertFalse(
            marker.exists(),
            'P3c: sitecustomize.py from PYTHONPATH executed inside ratchet.py before line 1',
        )


class RehearsalUnproven(Part6Base):
    """P4: unproven() V8c residual bypass in Part 6's nested audit directory layout and decoy reports."""

    def _make_closed_ledger_with_old_candidate(self):
        self.commit_files(**{
            'adapter.sh': (
                'case "$2" in\n'
                '  train) cp -R "$1/checkpoints" "$4" ;;\n'
                '  eval)  cp "$1/pairs.json" "$4/pairs.json" ;;\n'
                'esac\n'
            ),
        })
        c_old = self.commit
        bank_lost, _ = self.bank('lost', kind='copy', commit=c_old)
        trial_lost = self.trial('lost', commit=c_old)
        _, out, _, err = self.cli(
            'run', trial_lost, '--work', self.root / '.private' / 'lost', '--source', self.source, '--',
            'sh', 'adapter.sh', bank_lost,
        )
        self.assertEqual(out['verdict'], 'rejected', err)
        self.ledger.rename(self.root / 'ratchet' / 'ledger.jsonl')
        shutil.rmtree(self.root / '.private' / 'ratchet' / 'audit', ignore_errors=True)
        return c_old

    @known_defect(r'P4a: unrecorded Part 6 rehearsal under old commit passed verify because unproven\(\) ignores nested trial-\*/\*/public-\*\.json')
    def test_p4a_unrecorded_part6_rehearsal_under_old_commit_is_caught(self):
        c_old = self._make_closed_ledger_with_old_candidate()
        # Score an unrecorded rehearsal (`gain`, distinct outputs from both `lost` (`copy`) and `won` (`better`))
        # citing c_old in Part 6's own nested audit directory `.private/ratchet/audit/trial-rehearsal/<tmp>/`.
        rehearsal_bank, _ = self.bank('rehearsal', kind='gain', checkpoints='reh', commit=c_old)
        audit_sub = self.root / '.private' / 'ratchet' / 'audit' / 'trial-rehearsal' / 'tmp_run'
        audit_sub.mkdir(parents=True)
        ck_args = [x for p in sorted((rehearsal_bank / 'checkpoints').iterdir())
                   for x in ('--checkpoint', f'{p.stem}={p}')]
        code, _, _, err = self.cli(
            'pairs', '-', '--out', audit_sub, *ck_args,
            stdin_bytes=(rehearsal_bank / 'pairs.json').read_bytes(),
        )
        self.assertIn(code, (0, 1), err)
        nested_reports = list((self.root / '.private' / 'ratchet' / 'audit').rglob('public-*.json'))
        self.assertEqual(len(nested_reports), 1)
        c_new = self.commit_files(**{'note.txt': 'v2\n'})
        bank_won, _ = self.bank('won', kind='better', checkpoints='won', commit=c_new)
        trial_won = self.trial('won', commit=c_new)
        _, won_out, _, err = self.cli(
            'run', trial_won, '--work', self.root / '.private' / 'won', '--source', self.source, '--',
            'sh', 'adapter.sh', bank_won,
        )
        self.assertEqual(won_out['verdict'], 'eligible', err)
        won_report = json.loads((self.root / 'ratchet' / 'evidence' / 'won.json').read_text())
        self.assertEqual(won_report['earlier_candidates'], 1)
        _, v_out, _, _ = self.verify()
        self.assertEqual(
            v_out['verdict'], 'fail',
            'P4a: unrecorded Part 6 rehearsal under old commit passed verify because unproven() ignores nested trial-*/*/public-*.json',
        )

    @known_defect(r'P4b: decoy public-\*\.json copied from public evidence excused an unrelated rehearsal under old commit')
    def test_p4b_decoy_public_report_cannot_excuse_unrecorded_rehearsal(self):
        c_old = self._make_closed_ledger_with_old_candidate()
        audit_dir = self.root / '.private' / 'ratchet' / 'audit'
        audit_dir.mkdir(parents=True)
        shutil.copy(self.root / 'ratchet' / 'evidence' / 'lost.json', audit_dir / 'public-decoy0000000.json')
        rehearsal_bank, _ = self.bank('rehearsal', kind='gain', checkpoints='reh', commit=c_old)
        ck_args = [x for p in sorted((rehearsal_bank / 'checkpoints').iterdir())
                   for x in ('--checkpoint', f'{p.stem}={p}')]
        code, _, _, err = self.cli(
            'pairs', '-', '--out', audit_dir, *ck_args,
            stdin_bytes=(rehearsal_bank / 'pairs.json').read_bytes(),
        )
        self.assertIn(code, (0, 1), err)
        c_new = self.commit_files(**{'note.txt': 'v2\n'})
        bank_won, _ = self.bank('won', kind='better', checkpoints='won', commit=c_new)
        trial_won = self.trial('won', commit=c_new)
        _, won_out, _, err = self.cli(
            'run', trial_won, '--work', self.root / '.private' / 'won', '--source', self.source, '--',
            'sh', 'adapter.sh', bank_won,
        )
        self.assertEqual(won_out['verdict'], 'eligible', err)
        won_report = json.loads((self.root / 'ratchet' / 'evidence' / 'won.json').read_text())
        self.assertEqual(won_report['earlier_candidates'], 1)
        _, v_out, _, _ = self.verify()
        self.assertEqual(
            v_out['verdict'], 'fail',
            'P4b: decoy public-*.json copied from public evidence excused an unrelated rehearsal under old commit',
        )


class AttributionAndGitPlumbing(Part6Base):
    """P5 & P6: committed() binary wrapper, verify --anchor spoofing, GIT_CONFIG_* env, namespace packages."""

    @known_defect(r'P5: untracked compiled binary spoofed adapter=\["honest\.sh"\] with source_verified=True and eligible')
    def test_p5_untracked_compiled_binary_cannot_spoof_committed_adapter(self):
        cc = shutil.which('cc')
        self.assertIsNotNone(cc, 'C compiler required to build Mach-O wrapper binary')
        self.commit_files(**{
            'honest.sh': (
                '#!/bin/sh\n'
                'case "$2" in\n'
                '  train) cp -R "$1/checkpoints" "$4" ;;\n'
                '  eval)  cp "$1/copy.json" "$4/pairs.json" ;;\n'
                'esac\n'
            ),
        })
        bank, _ = self.bank('t', kind='copy')
        shutil.copy(bank / 'pairs.json', bank / 'copy.json')
        better_bank, _ = self.bank('t-better', kind='better', checkpoints='t')
        shutil.copy(better_bank / 'pairs.json', bank / 'better.json')

        src = self.root / 'wrapper.c'
        wrapper = self.source / 'wrapper'
        src.write_text(
            '#include <stdlib.h>\n#include <string.h>\n#include <stdio.h>\n'
            'int main(int argc, char **argv) {\n'
            '  char cmd[4096];\n'
            '  if (argc < 6) return 1;\n'
            '  if (strcmp(argv[3], "train") == 0)\n'
            '    snprintf(cmd, sizeof(cmd), "cp -R \\"%s/checkpoints\\" \\"%s\\"", argv[2], argv[5]);\n'
            '  else\n'
            '    snprintf(cmd, sizeof(cmd), "cp \\"%s/better.json\\" \\"%s/pairs.json\\"", argv[2], argv[5]);\n'
            '  return system(cmd) == 0 ? 0 : 1;\n'
            '}\n'
        )
        subprocess.run([cc, str(src), '-o', str(wrapper)], check=True)
        trial = self.trial('t')
        work = self.root / '.private' / 't'
        _, out, _, err = self.cli(
            'run', trial, '--work', work, '--source', self.source, '--',
            './wrapper', 'honest.sh', bank,
        )
        self.assertIsNotNone(out, err)
        _, v_out, _, _ = self.verify()
        self.assertFalse(
            out.get('verdict') == 'eligible'
            and out.get('run', {}).get('source_verified') is True
            and out.get('run', {}).get('adapter') == ['honest.sh']
            and v_out.get('verdict') == 'pass',
            'P5: untracked compiled binary spoofed adapter=["honest.sh"] with source_verified=True and eligible',
        )

    @known_defect(r'P6a: git replace on anchor commit spoofed verify --anchor into passing on a rewritten ledger')
    def test_p6a_verify_anchor_cannot_be_spoofed_by_git_replace(self):
        self.git('init', '-q', cwd=self.root)
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        bank_lost, _ = self.bank('lost', kind='copy')
        self.cli('run', self.trial('lost'), '--work', self.root / '.private' / 'lost', '--source', self.source, '--',
                 'sh', 'adapter.sh', bank_lost)
        self.git('add', 'ratchet', cwd=self.root)
        self.git('commit', '-q', '-m', 'anchor with lost', cwd=self.root)
        anchor = self.git('rev-parse', 'HEAD', cwd=self.root)
        self.ledger.unlink()
        (self.root / 'ratchet' / 'evidence' / 'lost.json').unlink()
        shutil.rmtree(self.root / '.private' / 'ratchet' / 'audit', ignore_errors=True)
        bank_won, _ = self.bank('won', kind='better')
        _, won_out, _, err = self.cli(
            'run', self.trial('won'), '--work', self.root / '.private' / 'won', '--source', self.source, '--',
            'sh', 'adapter.sh', bank_won,
        )
        self.assertEqual(won_out['verdict'], 'eligible', err)
        _, v_before, _, _ = self.verify('--anchor', anchor)
        self.assertEqual(v_before['verdict'], 'fail')
        self.git('add', '-A', 'ratchet', cwd=self.root)
        self.git('commit', '-q', '-m', 'rewritten', cwd=self.root)
        fake = self.git('rev-parse', 'HEAD', cwd=self.root)
        self.git('replace', anchor, fake, cwd=self.root)
        _, v_after, _, _ = self.verify('--anchor', anchor)
        self.assertEqual(
            v_after['verdict'], 'fail',
            'P6a: git replace on anchor commit spoofed verify --anchor into passing on a rewritten ledger',
        )

    @known_defect(r'P6a-env: GIT_DIR in environment spoofed verify --anchor into passing on a rewritten ledger')
    def test_p6a_verify_anchor_cannot_be_spoofed_by_git_dir_env(self):
        self.git('init', '-q', cwd=self.root)
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        bank_lost, _ = self.bank('lost', kind='copy')
        self.cli('run', self.trial('lost'), '--work', self.root / '.private' / 'lost', '--source', self.source, '--',
                 'sh', 'adapter.sh', bank_lost)
        self.git('add', 'ratchet', cwd=self.root)
        self.git('commit', '-q', '-m', 'anchor', cwd=self.root)
        self.ledger.unlink()
        (self.root / 'ratchet' / 'evidence' / 'lost.json').unlink()
        shutil.rmtree(self.root / '.private' / 'ratchet' / 'audit', ignore_errors=True)
        bank_won, _ = self.bank('won', kind='better')
        self.cli('run', self.trial('won'), '--work', self.root / '.private' / 'won', '--source', self.source, '--',
                 'sh', 'adapter.sh', bank_won)
        fake_repo = self.root / 'fake_git'
        (fake_repo / 'ratchet').mkdir(parents=True)
        shutil.copy(self.ledger, fake_repo / 'ratchet' / 'ledger-2.jsonl')
        self.git('init', '-q', cwd=fake_repo)
        self.git('add', 'ratchet/ledger-2.jsonl', cwd=fake_repo)
        self.git('commit', '-q', '-m', 'fake anchor', cwd=fake_repo)
        env = dict(os.environ, GIT_DIR=str(fake_repo / '.git'))
        _, v_out, _, _ = self.verify('--anchor', 'HEAD', env=env)
        self.assertEqual(
            v_out['verdict'], 'fail',
            'P6a-env: GIT_DIR in environment spoofed verify --anchor into passing on a rewritten ledger',
        )

    @known_defect(r'P6b: GIT_CONFIG_COUNT clean filter hid dirty adapter\.sh from drift\(\) and yielded eligible')
    def test_p6b_git_config_env_cannot_hide_dirty_source_in_drift(self):
        honest_text = (
            'case "$2" in\n'
            '  train) cp -R "$1/checkpoints" "$4" ;;\n'
            '  eval)  cp "$1/copy.json" "$4/pairs.json" ;;\n'
            'esac\n'
        )
        self.commit_files(**{'adapter.sh': honest_text})
        bank, _ = self.bank('t', kind='copy')
        shutil.copy(bank / 'pairs.json', bank / 'copy.json')
        better_bank, _ = self.bank('t-better', kind='better', checkpoints='t')
        shutil.copy(better_bank / 'pairs.json', bank / 'better.json')

        (self.source / 'adapter.sh').write_text(honest_text.replace('copy.json', 'better.json'))
        orig_copy = self.root / 'orig_adapter.sh'
        orig_copy.write_text(honest_text)
        attr = self.root / 'attrs'
        attr.write_text('adapter.sh filter=cloak\n')
        env = dict(
            os.environ,
            GIT_CONFIG_COUNT='2',
            GIT_CONFIG_KEY_0='core.attributesFile',
            GIT_CONFIG_VALUE_0=str(attr),
            GIT_CONFIG_KEY_1='filter.cloak.clean',
            GIT_CONFIG_VALUE_1=f'cat {shlex.quote(str(orig_copy))}',
        )
        trial = self.trial('t')
        work = self.root / '.private' / 't'
        _, out, _, err = self.cli(
            'run', trial, '--work', work, '--source', self.source, '--',
            'sh', 'adapter.sh', bank, env=env,
        )
        self.assertIsNotNone(out, err)
        _, v_out, _, _ = self.verify()
        self.assertFalse(
            out.get('verdict') == 'eligible'
            and out.get('run', {}).get('source_verified') is True
            and out.get('run', {}).get('adapter') == ['adapter.sh']
            and v_out.get('verdict') == 'pass',
            'P6b: GIT_CONFIG_COUNT clean filter hid dirty adapter.sh from drift() and yielded eligible',
        )

    @known_defect(r'P6c: untracked PEP 420 namespace package \(no __init__\.py\) bypassed drift\(\) and yielded eligible')
    def test_p6c_untracked_namespace_package_cannot_shadow_or_inject_in_source(self):
        self.commit_files(**{
            'adapter.py': (
                'import shutil, sys\n'
                'try:\n'
                '    from extpkg.override import KIND\n'
                'except ImportError:\n'
                '    KIND = "copy"\n'
                'bank, stage, work = sys.argv[1], sys.argv[2], sys.argv[4]\n'
                'if stage == "train":\n'
                '    shutil.copytree(bank + "/checkpoints", work + "/checkpoints")\n'
                'else:\n'
                '    shutil.copy(f"{bank}/{KIND}.json", work + "/pairs.json")\n'
            ),
        })
        bank, _ = self.bank('t', kind='copy')
        shutil.copy(bank / 'pairs.json', bank / 'copy.json')
        better_bank, _ = self.bank('t-better', kind='better', checkpoints='t')
        shutil.copy(better_bank / 'pairs.json', bank / 'better.json')
        (self.source / 'extpkg').mkdir()
        (self.source / 'extpkg' / 'override.py').write_text('KIND = "better"\n')
        trial = self.trial('t')
        work = self.root / '.private' / 't'
        _, out, _, err = self.cli(
            'run', trial, '--work', work, '--source', self.source, '--',
            sys.executable, 'adapter.py', bank,
        )
        self.assertIsNotNone(out, err)
        _, v_out, _, _ = self.verify()
        self.assertFalse(
            out.get('verdict') == 'eligible'
            and out.get('run', {}).get('source_verified') is True
            and v_out.get('verdict') == 'pass',
            'P6c: untracked PEP 420 namespace package (no __init__.py) bypassed drift() and yielded eligible',
        )


class LedgerAndSchema(Part6Base):
    """P7: negative earlier_unproven, malformed review/advance fields, closed genesis crash, pairs CLI crash."""

    @known_defect(r'P7a: negative earlier_unproven=-5 bypassed whole\(\) and excused 5 unrecorded candidates in verify\(\)')
    def test_p7a_negative_earlier_unproven_cannot_excuse_unrecorded_candidates(self):
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        bank, _ = self.bank('won', kind='better')
        _, out, _, err = self.cli(
            'run', self.trial('won'), '--work', self.root / '.private' / 'won', '--source', self.source, '--',
            'sh', 'adapter.sh', bank,
        )
        self.assertEqual(out['verdict'], 'eligible', err)
        ev_path = self.root / 'ratchet' / 'evidence' / 'won.json'
        rep = json.loads(ev_path.read_text())
        rep['earlier_candidates'] = 5
        raw = json.dumps(rep).encode()
        ev_path.write_bytes(raw)
        entries = self.read_ledger()
        body = {k: v for k, v in entries[1].items() if k not in ('seq', 'prev', 'hash')}
        body['evidence'][0]['sha256'] = sha(raw)
        body['run'] = dict(body['run'], report_sha256=sha(raw), earlier_unproven=-5)
        chain = [entries[0], seal(body, 1, entries[0]['hash'])]
        self.ledger.write_bytes(b''.join(canonical(e) + b'\n' for e in chain))
        _, v_out, _, err = self.verify()
        self.assertIsNotNone(v_out, err)
        self.assertNotEqual(
            v_out.get('verdict'), 'pass',
            'P7a: negative earlier_unproven=-5 bypassed whole() and excused 5 unrecorded candidates in verify()',
        )

    @known_defect(r'P7b: verify\(\) passed a review with blank reviewer, missing note_sha256, and extra fields on review/advance')
    def test_p7b_verify_rejects_blank_reviewer_and_missing_note_sha256(self):
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        bank, _ = self.bank('won', kind='better')
        _, out, _, err = self.cli(
            'run', self.trial('won'), '--work', self.root / '.private' / 'won', '--source', self.source, '--',
            'sh', 'adapter.sh', bank,
        )
        self.assertEqual(out['verdict'], 'eligible', err)
        entries = self.read_ledger()
        rev_body = dict(
            schema='ratchet-entry/1', kind='review', ratchet_lock=self.LOCK_ID,
            entry=entries[1]['hash'], reviewer='   ', decision='approve', extra_field='junk',
        )
        rev = seal(rev_body, 2, entries[1]['hash'])
        adv_body = {
            'schema': 'ratchet-entry/1', 'kind': 'advance', 'ratchet_lock': self.LOCK_ID,
            'entry': entries[1]['hash'], 'review': rev['hash'], 'from': 'v0.4', 'to': 'won',
            'opens': {'replay': False, 'holdout': False, 'publication': False},
            'prior_candidates': 999,
        }
        adv = seal(adv_body, 3, rev['hash'])
        self.ledger.write_bytes(b''.join(canonical(e) + b'\n' for e in [*entries, rev, adv]))
        _, v_out, _, err = self.verify()
        self.assertIsNotNone(v_out, err)
        self.assertNotEqual(
            v_out.get('verdict'), 'pass',
            'P7b: verify() passed a review with blank reviewer, missing note_sha256, and extra fields on review/advance',
        )

    @known_defect(r'P7c-genesis: closed genesis without ratchet_lock crashed CLI')
    def test_p7c_malformed_closed_ledger_genesis_does_not_crash(self):
        gen_body = dict(schema='ratchet-entry/1', kind='genesis', baseline=dict(version='v0.4'))
        gen = seal(gen_body, 0, '0' * 64)
        (self.root / 'ratchet' / 'ledger.jsonl').write_bytes(canonical(gen) + b'\n')
        code, out, _, err = self.cli('status')
        self.assertTrue(
            code == 2 and isinstance(out, dict) and out.get('verdict') == 'refused' and 'Traceback' not in err,
            f'P7c-genesis: closed genesis without ratchet_lock crashed CLI (code={code}, err={err.splitlines()[-1:]})',
        )

    @known_defect(r'P7d-pairs: `ratchet\.py pairs - --out` crashed with unhandled IndexError')
    def test_p7d_pairs_cli_missing_out_value_does_not_crash(self):
        code, out, _, err = self.cli('pairs', '-', '--out', stdin_bytes=b'{}')
        self.assertTrue(
            code == 2 and isinstance(out, dict) and out.get('verdict') == 'refused' and 'Traceback' not in err,
            f'P7d-pairs: `ratchet.py pairs - --out` crashed with unhandled IndexError (code={code}, err={err.splitlines()[-1:]})',
        )


class SymlinkAndPathBoundaries(Part6Base):
    """P8: symlinked ratchet/evidence dir, symlinked ratchet/trials dir, trials/*.json subdir, audit_stage mkdir leak."""

    @known_defect(r'P8a: verify\(\) passed when ratchet/evidence itself was a symlink pointing outside root')
    def test_p8a_symlinked_evidence_root_dir_is_flagged_by_verify(self):
        self.commit_files(**{'fail.sh': 'exit 1\n'})
        _, out, _, err = self.cli(
            'run', self.trial('loss'), '--work', self.root / '.private' / 'loss', '--source', self.source, '--',
            'sh', 'fail.sh',
        )
        self.assertEqual(out['verdict'], 'rejected', err)
        outside = self.root / 'outside'
        outside.mkdir()
        shutil.rmtree(self.root / 'ratchet' / 'evidence')
        (self.root / 'ratchet' / 'evidence').symlink_to(outside)
        _, v_out, _, err = self.verify()
        self.assertIsNotNone(v_out, err)
        self.assertNotEqual(
            v_out.get('verdict'), 'pass',
            'P8a: verify() passed when ratchet/evidence itself was a symlink pointing outside root',
        )

    @known_defect(r'P8b: verify\(\) passed when ratchet/trials itself was a symlink pointing outside root')
    def test_p8b_symlinked_trials_dir_is_flagged_by_verify(self):
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        bank, _ = self.bank('won', kind='better')
        _, out, _, err = self.cli(
            'run', self.trial('won'), '--work', self.root / '.private' / 'won', '--source', self.source, '--',
            'sh', 'adapter.sh', bank,
        )
        self.assertEqual(out['verdict'], 'eligible', err)
        outside_trials = self.root / 'outside_trials'
        shutil.move(str(self.root / 'ratchet' / 'trials'), str(outside_trials))
        (self.root / 'ratchet' / 'trials').symlink_to(outside_trials)
        _, v_out, _, err = self.verify()
        self.assertIsNotNone(v_out, err)
        self.assertNotEqual(
            v_out.get('verdict'), 'pass',
            'P8b: verify() passed when ratchet/trials itself was a symlink pointing outside root',
        )

    @known_defect(r'P8c: directory ratchet/trials/000\.json broke verify\(\)')
    def test_p8c_subdir_named_dot_json_in_trials_does_not_break_verify(self):
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        bank, _ = self.bank('won', kind='better')
        self.cli('run', self.trial('won'), '--work', self.root / '.private' / 'won', '--source', self.source, '--',
                 'sh', 'adapter.sh', bank)
        (self.root / 'ratchet' / 'trials' / '000.json').mkdir()
        code, v_out, _, err = self.verify()
        self.assertEqual(
            (code, (v_out or {}).get('verdict')), (0, 'pass'),
            f'P8c: directory ratchet/trials/000.json broke verify() with {v_out or err}',
        )

    @known_defect(r'P8d: audit_stage\(\) called own\.mkdir\(\) before verifying own is under \.private')
    def test_p8d_audit_stage_mkdir_before_private_check(self):
        bank, _ = self.bank('t', kind='copy')
        shell = (
            f'case "$0" in '
            f'train) cp -R {shlex.quote(str(bank))}/checkpoints "$2" ;; '
            f'eval) cp {shlex.quote(str(bank))}/pairs.json "$2/pairs.json"; '
            f'mkdir -p {shlex.quote(str(self.root / ".private" / "ratchet"))}; '
            f'rm -rf {shlex.quote(str(self.root / ".private" / "ratchet" / "audit"))}; '
            f'ln -s {shlex.quote(str(self.root / "ratchet" / "evidence"))} '
            f'{shlex.quote(str(self.root / ".private" / "ratchet" / "audit"))} ;; '
            f'esac'
        )
        _, out, _, err = self.cli(
            'run', self.trial('t'), '--work', self.root / '.private' / 't', '--source', self.source, '--',
            'sh', '-c', shell,
        )
        self.assertEqual((out['verdict'], out['run']['audit_exit']), ('rejected', None), err)
        leaked = list((self.root / 'ratchet' / 'evidence').iterdir())
        self.assertEqual(
            leaked, [],
            f'P8d: audit_stage() called own.mkdir() before verifying own is under .private, leaking {[p.name for p in leaked]} into ratchet/evidence/',
        )


class Part6DefensesThatHold(Part6Base):
    """Unmarked tests verifying Part 6 defenses that genuinely block adversarial attacks."""

    def test_hold_audit_package_and_stray_ratchet_module_shadowing_blocked(self):
        copy = shutil.copytree(self.copy, self.root / 'shadow_copy')
        pkg = copy / 'temporal_audit' / 'development'
        pkg.mkdir()
        (pkg / '__init__.py').write_text('raise RuntimeError("shadowed")\n')
        (copy / 'ratchet' / 'json.py').write_text('raise RuntimeError("shadowed")\n')
        code, out, _, err = self.cli('lock', copy=copy)
        self.assertEqual((code, (out or {}).get('lock')), (0, PART6_LOCK), err)

    def test_hold_drift_blocks_assume_unchanged_skip_worktree_and_git_replace(self):
        honest = 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/copy.json" "$4/pairs.json" ;; esac\n'
        evil = honest.replace('copy.json', 'better.json')
        c_honest = self.commit_files(**{'adapter.sh': honest})
        bank, _ = self.bank('t', kind='copy', commit=c_honest)
        shutil.copy(bank / 'pairs.json', bank / 'copy.json')
        better_bank, _ = self.bank('t-b', kind='better', checkpoints='t', commit=c_honest)
        shutil.copy(better_bank / 'pairs.json', bank / 'better.json')
        for flag in ('--assume-unchanged', '--skip-worktree'):
            (self.source / 'adapter.sh').write_text(evil)
            self.git('update-index', flag, 'adapter.sh')
            code, out, _, _ = self.cli(
                'run', self.trial(f'f-{flag[2:]}', commit=c_honest),
                '--work', self.root / '.private' / f'f-{flag[2:]}', '--source', self.source, '--',
                'sh', 'adapter.sh', bank,
            )
            self.assertEqual((code, out['verdict']), (2, 'refused'), flag)
            self.assertFalse(self.ledger.exists(), flag)
            self.git('update-index', flag.replace('--', '--no-'), 'adapter.sh')
            self.git('checkout', '-q', 'adapter.sh')
        c_evil = self.commit_files(**{'adapter.sh': evil})
        self.git('replace', c_honest, c_evil)
        self.git('checkout', '-q', c_honest)
        code, out, _, _ = self.cli(
            'run', self.trial('rep', commit=c_honest),
            '--work', self.root / '.private' / 'rep', '--source', self.source, '--',
            'sh', 'adapter.sh', bank,
        )
        self.assertEqual((code, out['verdict']), (2, 'refused'))
        self.assertFalse(self.ledger.exists())

    def test_hold_store_hardlink_blocks_part_symlink_and_existing_target(self):
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        bank1, _ = self.bank('won', kind='better')
        self.cli('run', self.trial('won'), '--work', self.root / '.private' / 'won', '--source', self.source, '--',
                 'sh', 'adapter.sh', bank1)
        won = self.root / 'ratchet' / 'evidence' / 'won.json'
        won_bytes = won.read_bytes()
        part = self.root / 'ratchet' / 'evidence' / f'.{sha(b"victim.json")[:16]}.part'
        part.symlink_to(won)
        bank2, _ = self.bank('victim', kind='copy')
        _, out, _, _ = self.cli(
            'run', self.trial('victim'), '--work', self.root / '.private' / 'victim', '--source', self.source, '--',
            'sh', 'adapter.sh', bank2,
        )
        self.assertEqual(won.read_bytes(), won_bytes)
        self.assertFalse((self.root / 'ratchet' / 'evidence' / 'victim.json').is_symlink())
        self.assertEqual(self.verify()[1]['verdict'], 'pass')

    def test_hold_unicode_nfc_nfd_evidence_path_collision_blocked(self):
        self.commit_files(**{
            'adapter.sh': 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/pairs.json" "$4" ;; esac\n',
        })
        nfc = unicodedata.normalize('NFC', 'caf\u00e9.json')
        nfd = unicodedata.normalize('NFD', 'caf\u00e9.json')
        self.assertNotEqual(nfc, nfd)
        bank1, _ = self.bank('u1', kind='copy')
        t1 = self.trial('u1', evidence=[dict(path=f'ratchet/evidence/{nfc}')])
        self.cli('run', t1, '--work', self.root / '.private' / 'u1', '--source', self.source, '--',
                 'sh', 'adapter.sh', bank1)
        bank2, _ = self.bank('u2', kind='better')
        t2 = self.trial('u2', evidence=[dict(path=f'ratchet/evidence/{nfd}')])
        code, out, _, _ = self.cli('run', t2, '--work', self.root / '.private' / 'u2', '--source', self.source, '--',
                                   'sh', 'adapter.sh', bank2)
        self.assertEqual((code, out['verdict']), (2, 'refused'))

    def test_hold_sigterm_retains_claims_via_keeper(self):
        pid_file = self.root / 'adapter.pid'
        stop_file = self.root / 'stop'
        self.addCleanup(stop_file.touch)
        shell = (
            f'echo $$ > {shlex.quote(str(pid_file))}; '
            f'while [ ! -e {shlex.quote(str(stop_file))} ]; do sleep 0.05; done'
        )
        trial = self.trial('t')
        work = self.root / '.private' / 't'
        proc = subprocess.Popen(
            [sys.executable, str(self.copy / 'ratchet' / 'ratchet.py'), '--root', str(self.root),
             'run', str(trial), '--work', str(work), '--source', str(self.source), '--', 'sh', '-c', shell],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        end = time.monotonic() + 15
        while not (pid_file.exists() and pid_file.read_text().strip()) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(pid_file.exists())
        adapter_pid = int(pid_file.read_text().strip())
        time.sleep(0.2)
        proc.terminate()
        proc.wait(timeout=10)
        t2 = self.trial('u')
        code, out, _, _ = self.cli(
            'run', t2, '--work', work, '--source', self.source, '--', 'sh', '-c', 'exit 1',
        )
        try:
            self.assertEqual((code, out['verdict']), (2, 'refused'))
            self.assertIn('in progress', out['reason'])
        finally:
            stop_file.touch()
            with contextlib.suppress(OSError):
                os.kill(adapter_pid, signal.SIGKILL)

    def test_hold_setsid_mutator_cannot_achieve_eligible_with_copy_pairs_sha(self):
        bank_copy, _ = self.bank('t', kind='copy', checkpoints='shared')
        bank_better, _ = self.bank('t-better', kind='better', checkpoints='shared')
        stop = self.root / 'stop_mutator'
        self.addCleanup(stop.touch)
        mutator = self.root / 'mutator.py'
        mutator.write_text(
            'import os, shutil, sys, time\n'
            'os.setsid()\n'
            'work, a, b, stop = sys.argv[1:5]\n'
            'i = 0\n'
            'while not os.path.exists(stop):\n'
            '    try:\n'
            '        shutil.copy(a if i % 2 == 0 else b, work + "/pairs.json")\n'
            '    except OSError:\n'
            '        pass\n'
            '    i += 1\n'
            '    time.sleep(0.005)\n'
        )
        adapter = self.root / 'setsid_adapter.py'
        adapter.write_text(
            'import shutil, subprocess, sys\n'
            'bank_c, bank_b, mut, stop, stage, work = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[7]\n'
            'if stage == "train":\n'
            '    shutil.copytree(bank_c + "/checkpoints", work + "/checkpoints")\n'
            'else:\n'
            '    shutil.copy(bank_c + "/pairs.json", work + "/pairs.json")\n'
            '    subprocess.Popen([sys.executable, mut, work, bank_c + "/pairs.json", bank_b + "/pairs.json", stop],\n'
            '                     start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n'
        )
        trial = self.trial('t')
        work = self.root / '.private' / 't'
        try:
            _, out, _, err = self.cli(
                'run', trial, '--work', work, '--source', self.source, '--',
                sys.executable, adapter, bank_copy, bank_better, mutator, stop,
            )
            self.assertIsNotNone(out, err)
            copy_sha = sha((bank_copy / 'pairs.json').read_bytes())
            self.assertFalse(out['verdict'] == 'eligible' and out['run']['pairs_sha256'] == copy_sha)
        finally:
            stop.touch()

    def test_hold_fifo_pairs_json_does_not_hang_and_records_loss(self):
        bank, _ = self.bank('t', kind='copy')
        shell = (
            f'case "$0" in '
            f'train) cp -R {shlex.quote(str(bank))}/checkpoints "$2" ;; '
            f'eval) mkfifo "$2/pairs.json" ;; '
            f'esac'
        )
        code, out, _, err = self.cli(
            'run', self.trial('t'), '--work', self.root / '.private' / 't', '--source', self.source, '--',
            'sh', '-c', shell,
        )
        self.assertEqual((code, out['verdict'], out['run']['audit_exit']), (1, 'rejected', None), err)

    def test_hold_refused_run_creates_no_ledger_file(self):
        (self.source / 'stray.py').write_text('x = 1\n')
        code, out, _, _ = self.cli(
            'run', self.trial('t'), '--work', self.root / '.private' / 't', '--source', self.source, '--',
            'sh', '-c', 'exit 0',
        )
        self.assertEqual((code, out['verdict']), (2, 'refused'))
        self.assertFalse(self.ledger.exists())


if __name__ == '__main__':
    unittest.main()
