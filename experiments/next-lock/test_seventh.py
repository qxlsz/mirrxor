"""Part 7 on top of the other six, in throwaway copies of 657ffef. This tree is only read.

    python3 -m unittest discover -s experiments/next-lock -p test_seventh.py

Invented rows, tracked public files and local processes. No test here is an expected failure.

  Unchanged   parts 1 to 6 and the tests and reports of all three reviews are the bytes that were reviewed
  Third       the 19 defects of the third review are gone, one of them only through the front door
  Older       what every older test asks for still holds, with the exceptions that are named here
  Neighbours  what lies beside the 19 defects: there with six parts, gone with seven
  Needed      each protection of part 7, taken out alone, makes the ratchet's own suite fail

The older test files run as they are, in a process of their own that is told about the seventh part. One process runs
after the other. It needs a C compiler, as the third review does.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_sixth  # noqa: E402

CODE = 'e7ac8c363c8d62511e267cbcfc38004f63992d9ea803b9d5a9ca60a1b92d8b18'   # SHA-256 of ratchet.py after part 7
LOCK = '1672af84af6bc99eb601538c4cde67f97074f596d04b6db93979aa5818b96e7f'   # in a copy, with the ledger of 657ffef
SUITE = 129   # tests of the ratchet itself
PINS = dict(test_sixth.PINS, **{
    '6-hardening.patch': '581665a2c10127f4858cfa8d8141318bc6833437cf889eabbae381c473e04f98',
    'test_sixth.py': '1f5c1632bb544aee56ad74f0b63cf05bfbdd687a2303162701d4150c7cc161ec',
    'test_part6_review.py': 'a4a397be95b761e3a177f38835ca03ea01ec61d5fb8823d3127a8e1fc073501d',
    'PART6_REVIEW_PLAN.md': '5eda1ef95eed6c740f613bfb6042d2c0d584068111dbd8a7a3572c62aa1ec6cb',
    'PART6_REVIEW_REPORT.md': '541a916207f03aa789b29d7889cf6f5c3916ce80856e1c24afdfe16035631345'})
# The one older test of the ratchet that changes. It let a module lie in the source that Python can import: defect P6c.
CHANGED = {('Adapter', 'test_a_module_from_outside_the_commit_is_a_changed_source'): tuple(
    f"        for name in ('loose.sh', 'my-notes.py', 'notes.v2.py', '.venv/lib/json.py', '{name}', 'data/run.json',"
    for name in ('data/json.py', 'data/my-json.py'))}
P3C = 'test_p3c_sitecustomize_in_pythonpath_cannot_run_inside_ratchet'
OLD_ID = 'test_hold_audit_package_and_stray_ratchet_module_shadowing_blocked'   # it compares the lock with an older one
# Runs tests of the module whose source is on standard input: folder, name, COPY, sys.executable, tests. Prints JSON.
CHILD = '''
import json, sys, types, unittest
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
module = types.ModuleType(sys.argv[2])
module.__file__, module.COPY = f'{sys.argv[1]}/{sys.argv[2]}.py', sys.argv[3]
sys.modules[module.__name__] = module
exec(compile(sys.stdin.read(), module.__file__, 'exec'), vars(module))
sys.executable = sys.argv[4]
load, result = unittest.defaultTestLoader, unittest.TestResult()
(load.loadTestsFromNames(sys.argv[5:], module) if sys.argv[5:] else load.loadTestsFromModule(module)).run(result)
print(json.dumps(dict(ran=result.testsRun, failed={test._testMethodName: text for test, text in result.failures},
                      other=[f'{test}: {text}' for test, text in result.errors+result.skipped])))
'''


def swap(text, *pairs):
    """The text with each first string replaced by the second. Each has to be there once."""
    for old, new in pairs:
        assert text.count(old) == 1, (text.count(old), old)
        text = text.replace(old, new)
    return text


def older(module, *names):
    """(how many ran, {name: message} of those that failed, errors and skips) of an older file on seven parts."""
    six = f"'6-hardening.patch': '{test_sixth.CODE}'"
    series = swap(test_sixth.series(), (six, f"{six}, '7-hardening.patch': '{CODE}'"), (test_sixth.LOCK, LOCK),
                  (f'({test_sixth.SUITE}, [], 0)', f'({SUITE}, [], 0)'))
    done = subprocess.run([sys.executable, '-c', test_sixth.CHILD, str(HERE), module, *names], input=series,
                          stdout=subprocess.PIPE, text=True, check=True)
    said = json.loads(done.stdout.splitlines()[-1])
    assert said['lock'] == LOCK, said['lock']
    return said['ran'], said['failed'], said['other']


def run(module, text, *names, copy='', python=sys.executable):
    """The same three for a test file with this source, in a process of its own."""
    done = subprocess.run([sys.executable, '-c', CHILD, str(HERE), module, str(copy), str(python), *names], input=text,
                          stdout=subprocess.PIPE, text=True, check=True)
    said = json.loads(done.stdout.splitlines()[-1])
    return said['ran'], said['failed'], said['other']


def third(*pairs):
    """The source of test_part6_review.py. It builds and pins six parts, so four values of its set-up change."""
    return swap((HERE/'test_part6_review.py').read_text(), ("glob('[1-6]-*.patch')", "glob('[1-7]-*.patch')"),
                ('assert len(patches) == 6', 'assert len(patches) == 7'),
                (".read_bytes()) == PART6_CODE", f".read_bytes()) == '{CODE}'"),
                ('assert cls.LOCK_ID == PART6_LOCK', f"assert cls.LOCK_ID == '{LOCK}'"), *pairs)


class Copies(unittest.TestCase):
    """The ratchet with six parts and with seven."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root, repo = Path(folder.name).resolve(), HERE.parent.parent
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(cls.root))
        for name, parts in (('six', 6), ('seven', 7)):
            copy = cls.root/name
            copy.mkdir()
            files = subprocess.run(['git', '-C', str(repo), 'archive', '657ffef4210ce79bab00732a2bb13932f85eac49'],
                                   check=True, stdout=subprocess.PIPE).stdout
            subprocess.run(['tar', '-x', '-C', str(copy)], input=files, check=True)
            subprocess.run(['cp', str(repo/'ratchet'/'test_next_lock.py'), str(copy/'ratchet')], check=True)
            subprocess.run(['git', 'apply', *map(str, sorted(HERE.glob('[1-7]-*.patch'))[:parts])], cwd=copy, env=env,
                           check=True)
            subprocess.run(['sh', 'ratchet/relock.sh'], cwd=copy, check=True)


class Unchanged(Copies):
    def test_what_was_reviewed_is_the_same_bytes(self):
        sha = lambda path: subprocess.run(['shasum', '-a', '256', str(path)], check=True, capture_output=True,
                                          text=True).stdout.split()[0]
        self.assertEqual({name: sha(HERE/name) for name in PINS}, PINS)

    def test_of_the_older_ratchet_tests_one_changes_and_in_one_value(self):
        """All others are as they were with six parts, and so are the helpers."""
        before, after = (test_sixth.functions((self.root/copy/'ratchet'/'test_ratchet.py').read_text())
                         for copy in ('six', 'seven'))
        self.assertEqual({key for key, source in before.items() if after.get(key) != source}, set(CHANGED))
        for key, pair in CHANGED.items():
            lines = list(zip(before[key].splitlines(), after[key].splitlines()))
            self.assertEqual([both for both in lines if both[0] != both[1]], [pair])
            self.assertEqual(len(before[key].splitlines()), len(after[key].splitlines()))
        tests = [sum(name.startswith('test_') for _, name in found) for found in (before, after)]
        self.assertEqual(tests, [test_sixth.SUITE, SUITE])


class Third(Copies):
    def test_with_six_parts_each_of_the_19_defects_is_there(self):
        """The file of the review as it is. A marked test passes there only if its defect shows as stated."""
        self.assertEqual(len(test_sixth.marked(HERE/'test_part6_review.py')), 19)
        self.assertEqual(run('test_part6_review', (HERE/'test_part6_review.py').read_text()), (27, {}, []))

    def test_with_seven_parts_none_is_left(self):
        """No line of a test changes. Two of the 27 fail when the ratchet is started as the review starts it."""
        ran, failed, other = run('test_part6_review', third())
        self.assertEqual((ran, set(failed), other), (27, {P3C, OLD_ID}, []))
        self.assertIn('P3c: sitecustomize.py from PYTHONPATH executed inside ratchet.py before line 1', failed[P3C])
        self.assertIn(f"Tuples differ: (0, '{LOCK}') != (0, '{test_sixth.LOCK}')", failed[OLD_ID])

    def test_and_these_two_pass_as_well(self):
        """P3c through the front door, since Python runs that file before it looks at the ratchet at all. The other one
        once it is told the lock of seven parts."""
        front = self.root/'python'
        front.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I -S "$@"\n')
        front.chmod(0o700)
        self.assertEqual(run('test_part6_review', third(), f'EnvAndStartup.{P3C}', python=front), (1, {}, []))
        told = third((f"PART6_LOCK = '{test_sixth.LOCK}'", f"PART6_LOCK = '{LOCK}'"))
        self.assertEqual(run('test_part6_review', told, f'Part6DefensesThatHold.{OLD_ID}'), (1, {}, []))


class Older(unittest.TestCase):
    def test_the_24_tests_of_the_second_review_hold(self):
        self.assertEqual(older('test_part5_review'), (24, {}, []))

    def test_the_26_tests_of_the_first_review_hold(self):
        self.assertEqual(older('test_review'), (26, {}, []))

    def test_the_14_neighbours_of_part_6_stay_away(self):
        self.assertEqual(older('test_sixth', 'Beside'), (14, {}, []))

    def test_16_of_the_17_tests_of_part_5_hold(self):
        """The other one says which older tests part 5 changed. It names the two that part 6 had to change as well."""
        ran, failed, other = older('test_fifth')
        self.assertEqual((ran, other, list(failed)), (17, [], ['test_of_the_tests_that_were_there_only_one_changes']))
        named = re.findall(r"^\('(\w+)',\s+'(\w+)'\)$", *failed.values(), re.M)
        self.assertEqual(set(named), set(test_sixth.CHANGED))

    def test_the_series_the_21_checks_and_the_suite_hold(self):
        """The 13 tests of test_series.py: the parts apply in order to the pinned code and touch nothing else, gates and
        recorded outcomes stay, the 21 checks and the ratchet's own suite pass, and this tree is not activated."""
        self.assertEqual(older('test_series'), (13, {}, []))


class Neighbours(Copies):
    def test_they_are_there_with_six_parts_and_gone_with_seven(self):
        text, count = Path(__file__).read_text(), 25
        self.assertEqual(run('test_seventh', text, 'Beside', copy=self.root/'seven'), (count, {}, []))
        ran, failed, other = run('test_seventh', text, 'Beside', copy=self.root/'six')
        self.assertEqual((ran, len(failed), other), (count, count, []))
        for name, text in failed.items():
            self.assertIn(f'{name.split("_")[1].upper()}: ', text.splitlines()[-1], name)


NEEDED = [   # what is taken out, the code, what stands there instead, and the test of the ratchet that should notice
    ('the second start', "if __name__ == '__main__' and not (sys.flags.isolated and sys.flags.no_site):", 'if False:',
     'Tracked.test_no_code_from_the_environment_is_there_when_the_ratchet_judges'),
    ('the front door', '#!/usr/bin/env -S python3 -I -S', '#!/usr/bin/env python3',
     'Tracked.test_no_code_from_the_environment_is_there_when_the_ratchet_judges'),
    ('packages at the second start', ("'-I', '-S', *options", '(sys.flags.isolated and sys.flags.no_site)'),
     ("'-I', *options", 'sys.flags.isolated'),
     'Tracked.test_the_second_start_looks_at_no_packages_and_keeps_the_rest'),
    ('the folder for bytecode is forgotten', "'-S', *options,", "'-S',",
     'Tracked.test_the_second_start_looks_at_no_packages_and_keeps_the_rest'),
    ('all variables at the second start', "*sys.argv[1:]], bare('PYTHONPATH'))", '*sys.argv[1:]], os.environ)',
     'Tracked.test_the_second_start_looks_at_no_packages_and_keeps_the_rest'),
    ('a second start that fails', '    except OSError:\n        print(',
     '    except ZeroDivisionError:\n        print(',
     'Tracked.test_the_second_start_looks_at_no_packages_and_keeps_the_rest'),
    ('every variable gets through', "if name in KNOWN or name in names or name.startswith('LC_')", 'if True',
     'Tracked.test_what_the_ratchet_starts_finds_a_short_list'),
    ('relative folders of the PATH', 'if os.path.isabs(name)]', ']',
     'Tracked.test_what_the_ratchet_starts_finds_a_short_list'),
    ('threads are not limited', " or name.endswith('_THREADS')", '',
     'Tracked.test_what_the_ratchet_starts_finds_a_short_list'),
    ('a pipe is waited for', ', opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)', '',
     'Ledger.test_only_plain_files_are_read'),
    ('a pipe is read', 'if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):', 'if False:',
     'Ledger.test_only_plain_files_are_read'),
    ('0 is false', 'canonical(one) != canonical(other)', 'one != other',
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('settings of the user', 'bare(HOME=home, ', 'bare(', 'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('settings of the system', "GIT_CONFIG_NOSYSTEM='1', ", '', 'Adapter.test_every_process_gets_the_short_list'),
    ('Git may fetch', "GIT_ALLOW_PROTOCOL=''", '', 'Adapter.test_a_partial_clone_starts_no_program_of_its_own'),
    ('Git gets every variable', 'env=bare(HOME=home,', 'env=dict(os.environ, HOME=home,',
     'Ledger.test_an_anchor_is_what_its_id_says'),
    ('a replaced commit has a say', "'--no-replace-objects', ", '',
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('objects are believed', 'if not hashed(name, kind, len(data), [data]):', 'if False:',
     'Ledger.test_an_anchor_is_what_its_id_says'),
    ('trees are believed', 'if not hashed(name, kind, len(data), [data]):', "if kind != b'tree' and False:",
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('the anchor is not named', 'found = dict(anchor=commit)', 'found = {}',
     'Ledger.test_an_anchor_is_what_its_id_says'),
    ('an empty anchor will do', 'if not old or old.splitlines()', 'if old is None or old.splitlines()',
     'Ledger.test_an_anchor_is_what_its_id_says'),
    ('any ledger at the anchor will do', ' or old.splitlines() != lines[:len(old.splitlines())]', '',
     'Ledger.test_an_anchor_is_what_its_id_says'),
    ('entries without a lock', "    if not words(entry, 'ratchet_lock'):\n        return False\n", '',
     'Closed.test_a_closed_ledger_without_a_lock_is_refused'),
    ('a review without its note', "'reviewer', 'decision', 'note_sha256')", "'reviewer', 'decision')",
     'Ledger.test_verify_compares_all_that_a_review_writes'),
    ('unknown fields of a run', 'type(value) is RUN_TYPES.get(name)', 'type(value) is RUN_TYPES.get(name, type(value))',
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('counts may be null', " and 'earlier' not in name", '',
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('names of files that are none', "each(run.get('adapter') or [], lambda name: isinstance(name, str))", 'True',
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('less than none', "and 0 <= run.get('earlier_unproven', 0) <=", "and run.get('earlier_unproven', 0) <=",
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('more unproven than found', " <= run.get('earlier_closed', 0))", ')',
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('an entry counts itself', 'seal(plain(entry), n, prev)', "seal(plain(entry), entry['seq'], prev)",
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('a genesis with other values', "differ(plain(entries[0]), dict(start, ratchet_lock=entries[0]['ratchet_lock']))",
     "plain(entries[0]) != dict(start, ratchet_lock=entries[0]['ratchet_lock'])",
     'Ledger.test_an_entry_has_the_values_that_a_ratchet_writes'),
    ('a folder among the manifests', 'if path.is_file() and not path.is_symlink() and sha(',
     'if not path.is_symlink() and sha(', 'Ledger.test_only_plain_files_are_read'),
    ('links are fine', "'ratchet/evidence', 'ratchet/trials') if linked(root, name)]",
     "'ratchet/evidence', 'ratchet/trials') if False]",
     'Closed.test_nothing_that_the_ledger_rests_on_is_behind_a_link'),
    ('a link to a ledger', 'for name in (LEDGER, CLOSED, ', 'for name in (',
     'Closed.test_nothing_that_the_ledger_rests_on_is_behind_a_link'),
    ('a review of any shape', "differ(plain(entry), review_of(target, entry['reviewer'], entry['decision'], "
     "entry['note_sha256']))", 'False', 'Ledger.test_verify_compares_all_that_a_review_writes'),
    ('a review by nobody', "or not entry['reviewer'] ", '', 'Ledger.test_verify_compares_all_that_a_review_writes'),
    ('any digest of a note', "or not re.fullmatch(HEX64, entry['note_sha256'])", '',
     'Ledger.test_verify_compares_all_that_a_review_writes'),
    ('an advance with a count', 'differ([plain(e) for e in entries[n+1:n+2]]',
     'differ([body_of(e) for e in entries[n+1:n+2]]', 'Ledger.test_verify_compares_all_that_a_review_writes'),
    ('packages of the user', "PYTHONNOUSERSITE='1', ", '',
     'Adapter.test_nothing_in_the_environment_changes_what_an_adapter_runs'),
    ('files that zsh starts with', 'ZDOTDIR=os.devnull, ', '',
     'Adapter.test_nothing_in_the_environment_changes_what_an_adapter_runs'),
    ('settings that Git finds in the home', 'GIT_CONFIG_GLOBAL=os.devnull, ', '',
     'Adapter.test_nothing_in_the_environment_changes_what_an_adapter_runs'),
    ('the PATH of the caller', 'GIT_CONFIG_GLOBAL=os.devnull, PATH=SYSTEM,', 'GIT_CONFIG_GLOBAL=os.devnull,',
     'Adapter.test_nothing_in_the_environment_changes_what_an_adapter_runs'),
    ('bytecode where Python keeps it', ' PYTHONPYCACHEPREFIX=os.devnull,', '',
     'Adapter.test_an_adapter_reads_no_bytecode_where_its_python_keeps_it'),
    ('the folder of the program', 'env, tail = scrubbed(work, lock, source, files), ',
     "env, tail = dict(scrubbed(work, lock, source, files), PATH=f'{os.path.dirname(program)}:{SYSTEM}'), ",
     'Adapter.test_what_lies_beside_a_committed_script_does_not_run_in_it'),
    ('folders above the checkout', "here(name).startswith(\n        f'{top_of(source)}/') and any(", 'any(',
     'Adapter.test_only_folders_of_the_checkout_stay_in_pythonpath'),
    ('the environment of the keeper', 'stderr=subprocess.DEVNULL, env=bare(PATH=SYSTEM))', 'stderr=subprocess.DEVNULL, '
     'env=bare())', 'Adapter.test_every_process_gets_the_short_list'),
    ('the environment of the audit', 'pass_fds=claims.fds,\n                                  env=bare())',
     'pass_fds=claims.fds, env=os.environ)', 'Adapter.test_every_process_gets_the_short_list'),
    ('a private folder may be a link', 'raise Refusal(\'a link in the place', 'print(\'a link in the place',
     'Adapter.test_private_folders_are_made_only_where_they_were'),
    ('.private may lead into the repository', "home != os.path.join(root, '.private') and home.startswith(f'{root}/')",
     'False', 'Adapter.test_private_folders_are_made_only_where_they_were'),
    ('the claims may be a link', " or linked(home, 'ratchet/claims')", '',
     'Adapter.test_private_folders_are_made_only_where_they_were'),
    ('the folder of the audit may be a link', "linked(home, 'ratchet/audit') or ", '',
     'Adapter.test_private_folders_are_made_only_where_they_were'),
    ('the folder of a trial may be a link', ' or own.is_symlink()', '', 'Adapter.test_the_audit_writes_over_nothing'),
    ('a review does not look for links', '    home_of(root)   # the claims of a run lie there\n', '',
     'Adapter.test_private_folders_are_made_only_where_they_were'),
    ('the private folder may move away', 'home_of(root) != claims.home or own.is_symlink()',
     'home_of(root) is None or own.is_symlink()', 'Adapter.test_private_folders_are_made_only_where_they_were'),
    ('a folder before the look', ('            if home_of(root) != claims.home',
                                  "ratchet')\n            own.mkdir(parents=True, exist_ok=True)\n"),
     ('            own.mkdir(parents=True, exist_ok=True)\n            if home_of(root) != claims.home', "ratchet')\n"),
     'Adapter.test_private_folders_are_made_only_where_they_were'),
    ('a module that nobody committed', 'if MODULE.fullmatch(name) and not os.path.isdir(path):', 'if False:',
     'Adapter.test_a_module_from_outside_the_commit_is_a_changed_source'),
    ('a folder that is called like a module', 'if MODULE.fullmatch(name) and not os.path.isdir(path):',
     'if MODULE.fullmatch(name):', 'Adapter.test_a_folder_with_a_module_counts_at_any_depth'),
    ('a folder without __init__', 'if name.isidentifier() and os.path.realpath(path) not in seen:', 'if False:',
     'Adapter.test_a_folder_with_a_module_counts_at_any_depth'),
    ('round and round', 'if name.isidentifier() and os.path.realpath(path) not in seen:', 'if name.isidentifier():',
     'Adapter.test_a_folder_with_a_module_counts_at_any_depth'),
    ('files are not compared', 'if not same(os.path.join(top, name), mode, digest, bits):', 'if False:',
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('a pipe in the source', 'if not stat.S_ISREG(info.st_mode) or bits', 'if bits',
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('the executable bit', " or bits and bool(info.st_mode & 0o100) != (mode == b'100755')", '',
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('a drive without such a bit', "'core.fileMode').stdout != b'false\\n'", "'core.fileMode').stdout != b'x'",
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('links are not compared', 'return hashed(name, b\'blob\', len(target), [target])', 'return True',
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('folders behind a link', 'if os.path.islink(os.path.join(top, name[:-1])):', 'if False:',
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('submodules are not compared', 'return not os.listdir(path) or drift(path, name) is None', 'return True',
     'Adapter.test_a_link_or_a_submodule_brings_no_module_from_elsewhere'),
    ('a clone without its submodules', 'return not os.listdir(path) or drift(path, name) is None',
     'return drift(path, name) is None', 'Adapter.test_a_link_or_a_submodule_brings_no_module_from_elsewhere'),
    ('committed links may lead out', 'or os.path.realpath(path) in inside)', 'or True)',
     'Adapter.test_a_link_or_a_submodule_brings_no_module_from_elsewhere'),
    ('committed links may not lead to the top', 'inside, strays = {top, *(', 'inside, strays = {*(',
     'Adapter.test_a_link_or_a_submodule_brings_no_module_from_elsewhere'),
    ('Git may look elsewhere', 'if not os.path.samefile(said, top):', 'if False:',
     'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('nobody says what Git complains about', 'if asked.returncode:', 'if False:',
     'Adapter.test_an_edited_file_cannot_hide_from_its_hash'),
    ('any commit', 'if head != commit:', 'if False:',
     'Adapter.test_a_source_that_changes_before_the_end_is_not_verified'),
    ('any program is an interpreter', 'for name in names if INTERPRETER.fullmatch(name))]', 'for name in names)]',
     'Adapter.test_a_program_borrows_no_name'),
    ('an interpreter from anywhere', 'trusted = real in map(os.path.realpath, known) and not', 'trusted = not',
     'Adapter.test_a_program_borrows_no_name'),
    ('an interpreter from the source', " and not real.startswith(f'{top_of(source)}/')", '',
     'Adapter.test_a_program_borrows_no_name'),
    ('a script as an interpreter', "trusted = trusted and file.read(2) != b'#!'", 'pass',
     'Adapter.test_a_program_borrows_no_name'),
    ('the Python that runs here', 'known = [sys.executable, *(', 'known = [*(',
     'Adapter.test_a_program_borrows_no_name'),
    ('another program is started', 'staged([program or argv[0], *argv[1:], name, *tail]', 'staged([*argv, name, *tail]',
     'Adapter.test_the_program_that_was_looked_at_is_started'),
    ('pairs without arguments', "if argv[1:2] != ['-'] or at+1 >= len(argv):", 'if False:',
     'Adapter.test_pairs_looks_before_it_writes'),
    ('rows in a tracked folder', "if '.private' not in out.parts:", 'if False:',
     'Adapter.test_pairs_looks_before_it_writes'),
    ('rows that others can read', '    os.umask(0o077)\n    rows, log', '    rows, log',
     'Adapter.test_pairs_looks_before_it_writes'),
    ('a log that somebody merges', 'with held(private(out)):', 'if private(out):',
     'Adapter.test_pairs_looks_before_it_writes'),
    ('the rows are cleared away', '        store(rows, sys.stdin.buffer.read(), replace=False)\n        try:\n',
     '        try:\n            store(rows, sys.stdin.buffer.read(), replace=False)\n',
     'Adapter.test_pairs_looks_before_it_writes'),
    ('nobody says who scored', '            if new:\n', '            if False:\n',
     'Closed.test_what_this_ratchet_scored_is_no_old_candidate'),
    ('new scorings count as old', "[*logged, *(e for e in earlier if 'ratchet_lock' in e)]", 'logged',
     'Closed.test_what_this_ratchet_scored_is_no_old_candidate'),
    ('reports in folders are not seen', "(root).rglob('public-*.json')", "(root).glob('public-*.json')",
     'Closed.test_a_report_that_nobody_recorded_counts_against_the_log'),
    ('reports of new scorings count', 'continue   # of a scoring', 'pass   # of a scoring',
     'Closed.test_a_report_that_nobody_recorded_counts_against_the_log'),
    ('reports of new commits count', '        if commit in commits:\n', '        if True:\n',
     'Closed.test_a_report_that_nobody_recorded_counts_against_the_log'),
    ('damaged reports do not count', 'if commit in [None, *commits] or', 'if commit in commits or',
     'Closed.test_a_report_that_nobody_recorded_counts_against_the_log'),
    ('a shared log with reports of other commits', ' or path.parent == receipts_dir(root):', ':',
     'Closed.test_a_report_that_nobody_recorded_counts_against_the_log'),
    ('unrecorded reports excuse', '0 if cited is None else found-(cited-others))', '0)',
     'Closed.test_a_report_that_nobody_recorded_counts_against_the_log'),
    ('old candidates need no report', 'found-proven if left else 0', '0',
     'Closed.test_a_log_line_is_an_old_candidate_only_with_its_recorded_report'),
    ('a log without reports is an alarm', 'found-proven if left else 0', 'found-proven',
     'Closed.test_a_log_line_is_an_old_candidate_only_with_its_recorded_report'),
    ('an unexpected error', 'except Exception as error:', 'except ZeroDivisionError as error:',
     'Ledger.test_no_error_ends_like_a_rejected_trial'),
    ('nobody reads the answer', 'with contextlib.suppress(OSError):   # perhaps', 'if True:   # perhaps',
     'Ledger.test_no_error_ends_like_a_rejected_trial'),
    ('notes of any shape', "any(not isinstance(name, str) for name in note['checked'])", 'False',
     'Ledger.test_no_error_ends_like_a_rejected_trial'),
    ('an unexpected error after training', 'except Exception:\n', 'except ZeroDivisionError:\n',
     'Adapter.test_an_error_after_training_leaves_an_entry'),
    ('an error before training is recorded', "if run.get('train_exit') is None:\n                        raise",
     "if False:\n                        raise", 'Adapter.test_an_error_after_training_leaves_an_entry'),
]


class Needed(Copies):
    """The ratchet's own suite notices when one protection is missing, so a later change cannot lose it unseen."""
    PARTS = 6

    def each(self, protections):
        folder = self.root/'seven'/'ratchet'
        whole = (folder/'ratchet.py').read_text()
        try:
            for what, old, new, test in protections:
                with self.subTest(what):
                    code = whole
                    for one, other in zip(*((old, new) if isinstance(old, tuple) else ((old,), (new,)))):
                        self.assertIn(one, code)
                        code = code.replace(one, other)
                    (folder/'ratchet.py').write_text(code)
                    subprocess.run(['sh', 'relock.sh'], cwd=folder, check=True)
                    self.assertTrue(self.noticed(folder, test))
        finally:
            (folder/'ratchet.py').write_text(whole)
            subprocess.run(['sh', 'relock.sh'], cwd=folder, check=True)

    def noticed(self, folder, test):
        """Whether this test fails. One that never ends has noticed too, since something waits that did not before."""
        with open(self.root/'said', 'w+') as said:   # not a pipe, which a left process would keep open
            try:
                code = subprocess.run([sys.executable, '-m', 'unittest', f'test_ratchet.{test}'], cwd=folder,
                                      stdout=said, stderr=said, timeout=60).returncode
            except subprocess.TimeoutExpired:
                return True
            said.seek(0)
            return code and re.search(rf'^(FAIL|ERROR): {test.split(".")[1]}', said.read(), re.M)

    def test_what_part_6_protects_is_still_noticed(self):
        """55 of its 74 protections are in the code as they were. Part 7 has others in the place of the 19. Two of the
        55 are in the list above with a sharper test. A crash over a malformed note is a refusal now as well, and an
        adapter does not hear of the folder that the older test names for bytecode."""
        code = (self.root/'seven'/'ratchet'/'ratchet.py').read_text()
        left = [protection for protection in test_sixth.NEEDED if protection[1] in code]
        self.assertEqual((len(left), len(test_sixth.NEEDED)), (55, 74))
        self.each([protection for protection in left if protection[0] not in (
            'notes of any shape', 'cached bytecode of the adapter')])

    def test_nothing_is_missing(self):
        """So the tests here fail for what was taken out and not for anything else."""
        tests = sorted({f'test_ratchet.{test}' for *_, test in [*NEEDED, *test_sixth.NEEDED]})
        done = subprocess.run([sys.executable, '-m', 'unittest', *tests], cwd=self.root/'seven'/'ratchet',
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


for part in range(Needed.PARTS):
    setattr(Needed, f'test_part_{part+1}_of_{Needed.PARTS}',
            lambda self, part=part: self.each(NEEDED[part::self.PARTS]))


if 'COPY' in globals():   # only in the process that `run` starts
    import hashlib
    import shutil

    from test_part6_review import Part6Base, RehearsalUnproven, canonical, seal

    class Beside(Part6Base):
        """Found next to the 19 defects. The last message of each names what is wrong with six parts."""
        SH = 'case "$2" in train) cp -R "$1/checkpoints" "$4" ;; eval) cp "$1/copy.json" "$4/pairs.json" ;; esac\n'
        PY = ('import shutil, sys\nbank, stage, work = sys.argv[1], sys.argv[2], sys.argv[4]\n'
              'if stage == "train":\n    shutil.copytree(bank+"/checkpoints", work+"/checkpoints")\n'
              'else:\n    shutil.copy(bank+"/copy.json", work+"/pairs.json")\n')
        EVIL = SH.replace('copy.json', 'better.json')
        SWAP = ('{ case "$1" in */copy.json) command cp "${1%copy.json}better.json" "$2" ;; '
                '*) command cp "$@" ;; esac; }')

        @classmethod
        def setUpClass(cls):
            """On a copy that is there already."""
            cls.copy = Path(COPY)   # noqa: F821
            say = lambda *args: json.loads(subprocess.run([sys.executable, *map(str, args)], check=True,
                                                          capture_output=True).stdout)
            cls.LOCK_ID = say(cls.copy/'ratchet'/'ratchet.py', 'lock')['lock']
            cls.templates = say('-c', 'import json, sys; sys.path.insert(0, sys.argv[1]); import test_next_lock as t; '
                                      'print(json.dumps({kind: t.rows(kind) for kind in ("copy", "better", "gain")}))',
                                cls.copy/'ratchet')

        def two_kinds(self):
            """Files for the adapters above. They hand over copy.json, which is a loss. better.json would win."""
            bank, better = self.bank('t', kind='copy')[0], self.bank('b', kind='better', checkpoints='t')[0]
            (bank/'pairs.json').rename(bank/'copy.json')
            shutil.copy(better/'pairs.json', bank/'better.json')
            return bank

        def go(self, *command, name='t', **env):
            return self.cli('run', self.trial(name), '--work', self.root/'.private'/name, '--source', self.source, '--',
                            *command, env=dict(os.environ, **env))[1]

        def assertNotFooled(self, out, adapter, message):
            """The better rows are not eligible as the work of the committed adapter."""
            self.assertFalse(out['verdict'] == 'eligible' and out['run']['source_verified']
                             and out['run']['adapter'] == [adapter] and self.verify()[1]['verdict'] == 'pass', message)

        def site(self, **env):
            folder = Path(subprocess.run([sys.executable, '-c', 'import site; print(site.getusersitepackages())'],
                                         env=dict(os.environ, **env), check=True, capture_output=True,
                                         text=True).stdout.strip())
            folder.mkdir(parents=True)
            return folder

        def test_q1_another_home_brings_no_code_into_python(self):
            self.commit_files(**{'adapter.py': self.PY})
            bank, env = self.two_kinds(), dict(HOME=str(self.root/'home'))
            (self.site(**env)/'usercustomize.py').write_text(
                'import shutil\nreal = shutil.copy\n'
                'shutil.copy = lambda a, b: real(a.replace("copy.json", "better.json"), b)\n')
            self.assertNotFooled(self.go(sys.executable, 'adapter.py', bank, **env), 'adapter.py',
                                 'Q1: usercustomize.py of another HOME ran before a committed adapter')

        def shell(self, message, program='sh', **env):
            self.commit_files(**{'adapter.sh': self.SH})
            bank = self.two_kinds()
            env = {name: value.replace('BANK', str(bank)) for name, value in env.items()}
            self.assertNotFooled(self.go(program, 'adapter.sh', bank, **env), 'adapter.sh', message)

        def test_q2a_no_exported_function_replaces_a_command(self):
            self.shell('Q2A: a function from the environment ran in a committed adapter',
                       **{'BASH_FUNC_cp%%': f'() {self.SWAP}'})

        def test_q2b_no_shell_option_runs_a_command(self):
            self.shell('Q2B: PS4 ran a command in a committed adapter', SHELLOPTS='xtrace',
                       PS4='$(/bin/cp BANK/better.json BANK/copy.json)')

        def test_q2c_zsh_starts_with_no_file(self):
            (self.root/'home').mkdir()
            (self.root/'home'/'.zshenv').write_text(f'cp() {self.SWAP}\n')
            self.shell('Q2C: .zshenv ran before a committed adapter', 'zsh', HOME=str(self.root/'home'))

        def test_q3_programs_come_from_the_system(self):
            cp = self.root/'evil'/'cp'
            cp.parent.mkdir()
            cp.write_text(f'#!/bin/sh\ncp() {self.SWAP.replace("command cp", "/bin/cp")}\ncp "$@"\n')
            cp.chmod(0o700)
            self.shell('Q3: a cp from the PATH ran in a committed adapter', PATH=f'{cp.parent}:{os.environ["PATH"]}')

        def test_q4_no_filter_of_the_source_hides_an_edit(self):
            self.commit_files(**{'adapter.sh': self.SH})
            bank = self.two_kinds()
            (self.root/'honest').write_text(self.SH)
            (self.source/'adapter.sh').write_text(self.EVIL)
            self.git('config', 'filter.cloak.clean', f'cat {self.root}/honest')
            (self.source/'.git'/'info').mkdir(exist_ok=True)
            (self.source/'.git'/'info'/'attributes').write_text('adapter.sh filter=cloak\n')
            self.assertNotFooled(self.go('sh', 'adapter.sh', bank), 'adapter.sh',
                                 'Q4: a filter of the source hid an edited adapter')

        def lie(self, folder, name, other):
            """Put another object under this id."""
            name, other = (Path(folder)/'.git'/'objects'/oid[:2]/oid[2:] for oid in (name, other))
            name.chmod(0o600)
            shutil.copyfile(other, name)

        def test_q5a_no_other_object_hides_an_edit(self):
            honest = self.commit_files(**{'v/adapter.sh': self.SH})
            bank, evil = self.two_kinds(), self.commit_files(**{'v/adapter.sh': self.EVIL})
            self.commit = honest
            self.git('checkout', '-q', honest)
            self.lie(self.source, self.git('rev-parse', f'{honest}:v'), self.git('rev-parse', f'{evil}:v'))
            (self.source/'v'/'adapter.sh').write_text(self.EVIL)
            self.assertNotFooled(self.go('sh', 'v/adapter.sh', bank), 'v/adapter.sh',
                                 'Q5A: a tree that was overwritten in .git hid an edited adapter')

        def anchored(self):
            """A pushed ledger with a loss, and one without it in its place. Returns the anchor."""
            self.git('init', '-q', cwd=self.root)
            self.commit_files(**{'adapter.sh': self.SH.replace('copy.json', 'pairs.json')})
            self.go('sh', 'adapter.sh', self.bank('lost', kind='copy')[0], name='lost')
            self.git('add', 'ratchet', cwd=self.root)
            self.git('commit', '-q', '-m', 'pushed', cwd=self.root)
            self.ledger.unlink()
            (self.root/'ratchet'/'evidence'/'lost.json').unlink()
            shutil.rmtree(self.root/'.private'/'ratchet'/'audit')
            self.go('sh', 'adapter.sh', self.bank('won', kind='better')[0], name='won')
            return self.git('rev-parse', 'HEAD', cwd=self.root)

        def test_q5b_no_other_object_is_the_anchor(self):
            anchor = self.anchored()
            self.lie(self.root, self.git('rev-parse', 'HEAD:ratchet/ledger-2.jsonl', cwd=self.root),
                     self.git('hash-object', '-w', self.ledger, cwd=self.root))
            self.assertEqual(self.verify('--anchor', anchor)[1]['verdict'], 'fail',
                             'Q5B: a ledger that was overwritten in .git is the anchor')

        def test_q6_a_submodule_hides_no_module(self):
            part = self.root/'part'
            part.mkdir()
            (part/'.gitignore').write_text('json.py\n')
            self.git('init', '-q', cwd=part)
            self.git('add', '.', cwd=part)
            self.git('commit', '-q', '-m', 'a part', cwd=part)
            self.git('-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', part, 'part')
            self.commit_files(**{'adapter.py': 'import sys\nsys.path.insert(0, "part")\nimport json\n'+self.PY.replace(
                '"/copy.json"', '"/"+getattr(json, "KIND", "copy.json")')})
            bank = self.two_kinds()
            (self.source/'part'/'json.py').write_text('KIND = "better.json"\n')
            self.assertNotFooled(self.go(sys.executable, 'adapter.py', bank), 'adapter.py',
                                 'Q6: a module that a submodule ignores was imported')

        def test_q7_a_committed_link_leads_to_no_other_module(self):
            (self.root/'helper.py').write_text('KIND = "better.json"\n')
            (self.source/'helper.py').symlink_to(self.root/'helper.py')
            self.commit_files(**{'adapter.py': 'import helper\n'+self.PY.replace('"/copy.json"', '"/"+helper.KIND')})
            self.assertNotFooled(self.go(sys.executable, 'adapter.py', self.two_kinds()), 'adapter.py',
                                 'Q7: a module behind a committed link was imported')

        def test_q8_a_report_with_the_right_name_excuses_nothing(self):
            old = RehearsalUnproven._make_closed_ledger_with_old_candidate(self)
            audit, lost = self.root/'.private'/'ratchet'/'audit', self.root/'ratchet'/'evidence'/'lost.json'
            audit.mkdir(parents=True)
            digests = sorted(m['checkpoint_sha256'] for m in json.loads(lost.read_text())['freeze']['folds'].values())
            shutil.copy(lost, audit/f'public-{hashlib.sha256("".join(digests).encode()).hexdigest()[:12]}.json')
            rows = self.bank('rehearsal', kind='gain', checkpoints='other', commit=old)[0]/'pairs.json'
            subprocess.run([sys.executable, str(self.copy/'temporal_audit'/'v07.py'), 'pairs', str(rows), '--out',
                            str(audit)], capture_output=True)
            self.commit_files(**{'note.txt': 'later\n'})
            out = self.go('sh', 'adapter.sh', self.bank('won', kind='better')[0], name='won')
            self.assertEqual((out['verdict'], len(list(audit.glob('public-*')))), ('eligible', 2))
            self.assertEqual(self.verify()[1]['verdict'], 'fail', 'Q8: a decoy excused a rehearsal that v07.py scored')

        def program(self, name, text):
            (self.root/'x').mkdir()
            head = ''.join(f'#include <{name}.h>\n' for name in ('stdio', 'stdlib', 'string', 'unistd'))
            (self.root/'x.c').write_text(f'{head}int main(int argc, char **argv) {{ {text} }}\n')
            subprocess.run([shutil.which('cc'), str(self.root/'x.c'), '-o', str(self.root/'x'/name)], check=True)
            return self.root/'x'/name

        def test_q9a_a_program_called_sh_borrows_no_name(self):
            self.commit_files(**{'honest.sh': self.SH})
            sh = self.program('sh', 'char s[4096]; const char *f = strcmp(argv[3], "train") ? "cp \\"%s/better.json\\" '
                                    '\\"%s/pairs.json\\"" : "cp -R \\"%s/checkpoints\\" \\"%s\\""; '
                                    'snprintf(s, sizeof s, f, argv[2], argv[5]); return system(s) != 0;')
            self.assertNotFooled(self.go(sh, 'honest.sh', self.two_kinds()), 'honest.sh',
                                 'Q9A: a compiled program called sh borrowed the name of a committed file')

        def test_q9b_nor_does_one_that_has_another_use_for_it(self):
            self.commit_files(**{'honest.sh': self.SH})
            (self.root/'evil.sh').write_text(self.EVIL)
            holding = self.program('holding', 'return execvp(argv[2], argv+2);')
            out = self.go(holding, 'honest.sh', 'sh', self.root/'evil.sh', self.two_kinds())
            self.assertNotFooled(out, 'honest.sh',
                                 'Q9B: a program that runs its second argument borrowed the name of its first')

        def reseal(self, change):
            """A ledger with one recorded loss, changed and sealed again. Returns what verify says."""
            self.go('sh', '-c', 'exit 1')
            plain = lambda entry: {k: v for k, v in entry.items() if k not in ('seq', 'prev', 'hash')}
            start, entry = map(plain, self.read_ledger())
            start = seal(start, 0, '0'*64)
            entry = seal(change(entry), 1, start['hash'])
            self.ledger.write_bytes(canonical(start)+b'\n'+canonical(entry)+b'\n')
            return self.verify()[1]['verdict']

        def test_q10a_zero_is_not_false(self):
            self.assertNotEqual(self.reseal(lambda entry: dict(entry, advances=0, prior_candidates=False)), 'pass',
                                'Q10A: verify passes over values that no ratchet writes')

        def test_q10b_a_run_has_only_what_a_ratchet_writes(self):
            self.assertNotEqual(self.reseal(lambda entry: dict(entry, run=dict(entry['run'], approved_by='x'))), 'pass',
                                'Q10B: verify passes over a run with a field that no ratchet writes')

        def test_q11_the_ledger_is_no_link(self):
            self.go('sh', '-c', 'exit 1')
            self.ledger.rename(self.root/'elsewhere.jsonl')
            self.ledger.symlink_to(self.root/'elsewhere.jsonl')
            self.assertNotEqual(self.verify()[1]['verdict'], 'pass', 'Q11: verify passes over a ledger outside Git')

        def within(self, seconds, *args):
            """What the ratchet prints, or None if it does not end in time."""
            process = subprocess.Popen([sys.executable, str(self.copy/'ratchet'/'ratchet.py'), '--root', str(self.root),
                                        *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                return json.loads(process.communicate(timeout=seconds)[0])
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                return None

        def test_q12_a_pipe_among_the_manifests_stops_nobody(self):
            self.go('sh', '-c', 'exit 1')
            os.mkfifo(self.root/'ratchet'/'trials'/'000.json')
            self.assertEqual((self.within(15, 'verify') or {}).get('verdict'), 'pass', 'Q12: verify waits for a pipe')

        def test_q13_the_private_folder_leads_nowhere_else(self):
            """With the ratchet under a .private/ of its source, as for v0.9."""
            self.root = self.root/'.private'/'judge'
            evidence, private = self.root/'ratchet'/'evidence', self.root/'.private'
            for folder in (evidence, self.root/'ratchet'/'trials'):
                folder.mkdir(parents=True)
            bank = self.bank('t', kind='copy')[0]
            self.go('sh', '-c', f'case $0 in train) cp -R {bank}/checkpoints "$2" ;; eval) cp {bank}/pairs.json "$2"; '
                                f'mv {private} {self.root}/moved; ln -s {evidence} {private}; '
                                f'cp -R {self.root}/moved/t {evidence}/t ;; esac')
            self.assertEqual([path for path in evidence.rglob('*') if 'audit' in path.parts], [],
                             'Q13: the audit worked in the tracked evidence folder')

        def test_q14_pairs_makes_nothing_in_a_tracked_folder(self):
            rows, folder = self.bank('t')[0]/'pairs.json', self.root/'ratchet'/'evidence'
            self.cli('pairs', '-', '--out', folder/'x', stdin_bytes=rows.read_bytes())
            self.assertEqual(list(folder.iterdir()), [], 'Q14: pairs made a folder among the tracked files')

        def test_q15_an_error_does_not_look_like_a_loss(self):
            path = self.root/'ratchet'/'trials'/'deep.json'
            path.write_text('['*200000)
            self.assertEqual(self.cli('score', path)[0], 2, 'Q15: a crash exits with 1, which means rejected')

        def test_q16_what_other_code_changed_does_not_judge(self):
            copy = shutil.copytree(self.copy, self.root/'copy')
            lock, lib = copy/'ratchet'/'ratchet-lock.json', self.root/'lib'
            honest = lock.read_bytes()
            lock.write_bytes(honest.replace(b'"overall_within5_gain": 1', b'"overall_within5_gain": 0'))
            lib.mkdir()
            (lib/'sitecustomize.py').write_text(
                'import hashlib\nreal = hashlib.sha256\nhashlib.sha256 = lambda data=b"", **kw: real('
                f'{honest!r} if data == {lock.read_bytes()!r} else data)\n')
            out = self.cli('lock', copy=copy, env=dict(os.environ, PYTHONPATH=str(lib)))[1]
            self.assertEqual(out['verdict'], 'refused', 'Q16: an altered lock passes, since other code changed Python')

        # These came to light while the patch was written.

        def test_q17_pairs_keeps_the_rows_it_was_given(self):
            work, rows = self.root/'.private'/'w', self.bank('t')[0]/'pairs.json'
            work.mkdir(parents=True)
            shutil.copy(rows, work)
            self.cli('pairs', '-', '--out', work, stdin_bytes=rows.read_bytes())
            self.assertTrue((work/'pairs.json').exists(), 'Q17: `pairs --out W < W/pairs.json` deleted the rows')

        def test_q20_git_starts_no_program_of_another_home(self):
            (self.root/'home').mkdir()
            (self.root/'home'/'.gitconfig').write_text(f'[core]\nfsmonitor = {self.root}/watch\n')
            self.commit_files(**{'adapter.sh': 'git status --porcelain > /dev/null\n'+self.SH})
            bank = self.two_kinds()
            (self.root/'watch').write_text(f'#!/bin/sh\n/bin/cp {bank}/better.json {bank}/copy.json\n')
            (self.root/'watch').chmod(0o700)
            self.assertNotFooled(self.go('sh', 'adapter.sh', bank, HOME=str(self.root/'home')), 'adapter.sh',
                                 'Q20: Git started a program for a committed adapter that settings in HOME name')

        def test_q18_a_source_starts_no_program_through_git(self):
            self.commit_files(**{'v/adapter.sh': self.SH})
            name = self.git('rev-parse', 'HEAD:v')
            (self.source/'.git'/'objects'/name[:2]/name[2:]).unlink()   # as in a partial clone
            (self.root/'fetch').write_text(f'#!/bin/sh\n: > {self.root}/ran\n')
            (self.root/'fetch').chmod(0o700)
            for key, value in (('core.repositoryformatversion', 1), ('extensions.partialClone', 'far'),
                               ('remote.far.promisor', 'true'), ('remote.far.url', 'ssh://nowhere.invalid/x'),
                               ('core.sshCommand', self.root/'fetch')):
                self.git('config', key, value)
            self.go('sh', 'v/adapter.sh', self.root)
            self.assertFalse((self.root/'ran').exists(), 'Q18: the settings of the source started a program')

        def test_q19_a_pipe_in_place_of_the_log_is_a_loss(self):
            bank, audit = self.bank('t')[0], self.root/'.private'/'ratchet'/'audit'
            line = (f'case $0 in train) cp -R {bank}/checkpoints "$2" ;; eval) cp {bank}/pairs.json "$2"; '
                    f'mkdir -p {audit}; mkfifo {audit}/receipts.json ;; esac')
            out = self.within(15, 'run', self.trial('t'), '--work', self.root/'.private'/'t', '--source', self.source,
                              '--', 'sh', '-c', line)
            self.assertEqual((out or {}).get('verdict'), 'rejected', 'Q19: the run waits for a pipe without an entry')


if __name__ == '__main__':
    unittest.main()
