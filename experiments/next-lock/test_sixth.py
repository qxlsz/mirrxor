"""Part 6 on top of the other five, in throwaway copies of 657ffef. This tree is only read.

    python3 -m unittest discover -s experiments/next-lock

Invented rows, tracked public files and local processes. No test here is an expected failure.

  Unchanged   parts 1 to 5 and the tests of both reviews are the bytes that were reviewed
  Reviews     the 21 defects are gone, and what every older test asks for still holds, with one stated exception
  Neighbours  14 defects that lie beside the 21: there with five parts, gone with six
  Needed      each protection of part 6, taken out alone, makes the ratchet's own suite fail

The older test files import what they test from test_series.py. A process of its own gives them one with a sixth part in
its list, so they run on six parts as they are. All of this runs one process after the other.
"""
import ast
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
CODE = '6f194667208e5bbd196bf3f3248cf3f95a2d49693e23490d5d69a5c2893de2d9'   # SHA-256 of ratchet.py after part 6
LOCK = 'a4d48a7c10801ddb261f1fa024e7981e9122a6d107c53fd0e95fa133bfd17029'   # in a copy, with the ledger of 657ffef
SUITE = 103   # tests of the ratchet itself
PINS = {
    '1-proposed.patch': 'bec3958f5c5966c8ee885ad7313aa5e82cf08040b9d030c4cbf754d11bfe15dd',
    '2-five-additions.patch': 'fdc88da59930bc898bb112f6077830eac3e0258989a1eec760fbd6a273fdf2e9',
    '3-witnessed-runs.patch': '2f70b2beff1568c9fa13a69f07a51c19bd5d9517086370b7e81a02da27d1ef4a',
    '4-ledger-anchor.patch': 'bc1f32a095b61efb7563fa639a6615d7c7f1bb246bf67069b113b2f7e2e717b9',
    '5-own-work.patch': '0c43c8b0dec1de2442b85a663472c0b69d3915b5a8154bbdba95ff268f33c82f',
    'test_series.py': '5f7743362eb6ee6c369cf98cdf1225e044a868161cdb66c074d57969fe81c0a9',
    'test_review.py': 'c081c1fc1c56be925b9b5d60142c176f86334e3cd936b945b4769196c28cc021',
    'test_fifth.py': 'e84517839c35a313d351fde36ca561e1a740f2180f2c3ab0eca73193138f3456',
    'test_part5_review.py': 'a3f23150c2f73ee839512769718a824afc18b6552ed0acb7bbbfa38efa828870',
    '../../ratchet/test_next_lock.py': 'ec0551771ec5e746bc18aa778d0d553c281e89d24fe8cf98784f8bc65d79ac31'}
CHANGED = {   # the older tests of the ratchet that expected a ledger after nothing but refusals, which is defect V5
    ('Closed', 'test_ids_and_reports_of_the_closed_ledger_are_not_used_again'): (
        "        self.assertEqual([e['kind'] for e in ratchet.read_ledger(self.ledger)], ['genesis'])",
        "        self.assertEqual([e['kind'] for e in ratchet.read_ledger(self.ledger)], [])"),
    ('Adapter', 'test_a_dirty_or_other_source_is_refused_and_nothing_is_recorded'): (
        '        self.assertEqual(len(ratchet.read_ledger(self.ledger)), 1)',
        '        self.assertEqual(len(ratchet.read_ledger(self.ledger)), 0)')}
# Runs tests of one file, one after the other, with the test_series.py on standard input. Prints one line of JSON.
CHILD = '''
import concurrent.futures as futures, importlib, json, sys, types, unittest
pool = futures.ThreadPoolExecutor
futures.ThreadPoolExecutor = lambda *args, **kw: pool(1)
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
series = types.ModuleType('test_series')
series.__file__, series.CHILD = sys.argv[1]+'/test_series.py', True
exec(compile(sys.stdin.read(), series.__file__, 'exec'), vars(series))
sys.modules['test_series'] = series
module, load, result = importlib.import_module(sys.argv[2]), unittest.defaultTestLoader, unittest.TestResult()
(load.loadTestsFromNames(sys.argv[3:], module) if sys.argv[3:] else load.loadTestsFromModule(module)).run(result)
print(json.dumps(dict(ran=result.testsRun, failed={test._testMethodName: text for test, text in result.failures},
                      other=[f'{test}: {text}' for test, text in result.errors+result.skipped],
                      lock=sys.modules['ratchet'].load_lock()['id'])))
'''


def series(parts=6):
    """The source of test_series.py, with the sixth part in its list. No line moves, since `inspect` counts them."""
    text = (HERE/'test_series.py').read_text()
    if parts == 6:
        last = re.search(r"'5-own-work.patch': '\w{64}'", text)[0]
        for old, new in ((last, f"{last}, '6-hardening.patch': '{CODE}'"), ('(71, [], 0)', f'({SUITE}, [], 0)'),
                         (re.search(r"NEW_LOCK = '(\w{64})'", text)[1], LOCK)):
            assert text.count(old) == 1, old
            text = text.replace(old, new)
    return text


def run(module, *names, parts=6):
    """(how many ran, {name: message} of those that failed, errors and skips) of an older file on six or five parts.

    The reviews mark their defects for one lock each and let them fail only there. So the lock that ran is compared.
    """
    done = subprocess.run([sys.executable, '-c', CHILD, str(HERE), module, *names], input=series(parts),
                          stdout=subprocess.PIPE, text=True, check=True)
    said = json.loads(done.stdout.splitlines()[-1])
    assert said['lock'] == re.search(r"NEW_LOCK = '(\w{64})'", series(parts))[1], said['lock']
    return said['ran'], said['failed'], said['other']


def marked(path):
    """The names of the tests that a review marked as a known defect."""
    tests = [node for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, ast.FunctionDef)]
    return {test.name for test in tests for mark in test.decorator_list
            if isinstance(mark, ast.Call) and getattr(mark.func, 'id', None) == 'known_defect'}


def functions(text):
    """{(class, name): source} of a test file. What stands outside the classes, except imports, is its own name."""
    found = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.ClassDef):
            found.update({(node.name, f.name): ast.get_source_segment(text, f) for f in node.body
                          if isinstance(f, ast.FunctionDef)})
        elif not isinstance(node, (ast.Import, ast.ImportFrom)):
            found[None, ast.get_source_segment(text, node)] = ast.get_source_segment(text, node)
    return found


class Copies(unittest.TestCase):
    """The ratchet with five parts and with six."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root, repo = Path(folder.name).resolve(), HERE.parent.parent
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(cls.root))
        for name, parts in (('five', 5), ('six', 6)):
            copy = cls.root/name
            copy.mkdir()
            files = subprocess.run(['git', '-C', str(repo), 'archive', '657ffef4210ce79bab00732a2bb13932f85eac49'],
                                   check=True, stdout=subprocess.PIPE).stdout
            subprocess.run(['tar', '-x', '-C', str(copy)], input=files, check=True)
            subprocess.run(['git', 'apply', *map(str, sorted(HERE.glob('[1-6]-*.patch'))[:parts])], cwd=copy, env=env,
                           check=True)
            subprocess.run(['sh', 'ratchet/relock.sh'], cwd=copy, check=True)


class Unchanged(Copies):
    def test_what_was_reviewed_is_the_same_bytes(self):
        sha = lambda path: subprocess.run(['shasum', '-a', '256', str(path)], check=True, capture_output=True,
                                          text=True).stdout.split()[0]
        self.assertEqual({name: sha(HERE/name) for name in PINS}, PINS)

    def test_of_the_older_ratchet_tests_two_change_and_in_one_value(self):
        """All others are as they were, and so are the helpers. The two expected what the review calls a defect."""
        before, after = (functions((self.root/copy/'ratchet'/'test_ratchet.py').read_text())
                         for copy in ('five', 'six'))
        self.assertEqual({key for key, source in before.items() if after.get(key) != source}, set(CHANGED))
        for key, (old, new) in CHANGED.items():
            lines = list(zip(before[key].splitlines(), after[key].splitlines()))
            self.assertEqual([pair for pair in lines if pair[0] != pair[1]], [(old, new)])
            self.assertEqual(len(before[key].splitlines()), len(after[key].splitlines()))
        tests = [sum(name.startswith('test_') for _, name in found) for found in (before, after)]
        self.assertEqual(tests, [71, SUITE])


class Reviews(unittest.TestCase):
    def test_the_21_defects_of_the_second_review_are_gone(self):
        """All 24 of its tests, as ordinary ones, because the lock is another one than it marked them for."""
        names = marked(HERE/'test_part5_review.py')
        self.assertEqual(len(names), 21)
        self.assertEqual(run('test_part5_review'), (24, {}, []))
        self.assertEqual(run('test_part5_review', parts=5), (24, {}, []))   # where each of the 21 fails as stated

    def test_the_26_tests_of_the_first_review_hold(self):
        self.assertEqual(run('test_review'), (26, {}, []))

    def test_16_of_the_17_tests_of_part_5_hold(self):
        """The other one says which older tests part 5 changed. Part 6 had to change two more, and it names these."""
        ran, failed, other = run('test_fifth')
        self.assertEqual((ran, other, list(failed)), (17, [], ['test_of_the_tests_that_were_there_only_one_changes']))
        named = re.findall(r"^\('(\w+)',\s+'(\w+)'\)$", *failed.values(), re.M)
        self.assertEqual(set(named), set(CHANGED))

    def test_the_series_the_21_checks_and_the_suite_hold(self):
        """The 13 tests of test_series.py: the parts apply in order to the pinned code and touch nothing else, gates and
        recorded outcomes stay, the 21 checks and the ratchet's own suite pass, and this tree is not activated."""
        self.assertEqual(run('test_series'), (13, {}, []))


class Neighbours(unittest.TestCase):
    def test_14_neighbours_are_there_with_five_parts_and_gone_with_six(self):
        self.assertEqual(run('test_sixth', 'Beside'), (14, {}, []))
        ran, failed, other = run('test_sixth', 'Beside', parts=5)
        self.assertEqual((ran, len(failed), other), (14, 14, []))
        for name, text in failed.items():
            self.assertIn(f'{name.split("_")[1].upper()}: ', text.splitlines()[-1], name)


NEEDED = [   # what is taken out, the code, what stands there instead, and the tests of the ratchet that should notice
    ('the folder of the script stays on the path', 'del sys.path[0]', 'pass',
     'Tracked.test_nothing_beside_a_locked_file_stands_in_for_it'),
    ('PYTHONPATH stays on the path', 'not in named]', '!= 0]',
     'Tracked.test_nothing_beside_a_locked_file_stands_in_for_it'),
    ('the audit is imported by name', 'spec.loader.exec_module(sys.modules[name])',
     'del sys.modules[name]; sys.path.insert(0, str(AUDIT)); __import__(name)',
     'Tracked.test_nothing_beside_a_locked_file_stands_in_for_it'),
    ('the loader does not compare', 'sha(data) != self.digest', 'False',
     'Tracked.test_no_line_of_an_altered_audit_runs'),
    ('manifests are not compared', 'sha(raw) != pins[manifest.name][0]', 'False',
     'Tracked.test_no_line_of_an_altered_audit_runs'),
    ('cached bytecode of the audit', 'sys.pycache_prefix = os.devnull', 'pass',
     'Tracked.test_the_ratchet_looks_for_no_cached_bytecode_of_the_audit'),
    ('a part file may exist', 'os.O_EXCL | os.O_NOFOLLOW', 'os.O_TRUNC',
     'Ledger.test_no_link_leads_the_data_into_another_file'),
    ('its name is known in advance', 'os.urandom(8).hex()', '0',
     'Ledger.test_no_link_leads_the_data_into_another_file'),
    ('leftovers stay', "path.parent.glob(f'{name}*part')", '()',
     'Ledger.test_what_a_kill_left_behind_is_not_in_the_way'),
    ('a look instead of a hard link', 'os.link(part, path)', 'raise OSError',
     'Ledger.test_a_report_is_put_only_where_nothing_is'),
    ('no report without hard links', 'except OSError:   # no hard links', 'except ZeroDivisionError:   # no hard links',
     'Ledger.test_a_report_is_put_only_where_nothing_is'),
    ('no look without hard links', 'if os.path.lexists(path):', 'if False:',
     'Ledger.test_a_report_is_put_only_where_nothing_is'),
    ('evidence is read through links', "None if linked(root, item['path']) else", '',
     'Adapter.test_evidence_behind_a_link_is_refused_and_a_link_is_no_report'),
    ('claims take linked paths', 'if linked(root, Path(name).parent if run else name):', 'if False:',
     'Adapter.test_evidence_behind_a_link_is_refused_and_a_link_is_no_report'),
    ('a report is stored behind a link', "if not linked(root, trial['evidence'][0]['path']):", 'if True:',
     'Adapter.test_evidence_behind_a_link_is_refused_and_a_link_is_no_report'),
    ('a manifest may be a link', 'not path.is_symlink() and sha(', 'sha(',
     'Adapter.test_evidence_behind_a_link_is_refused_and_a_link_is_no_report'),
    ('links that lead out are fine', 'out.append(path)', 'pass',
     'Adapter.test_evidence_behind_a_link_is_refused_and_a_link_is_no_report'),
    ('every link is an alarm', "startswith(f'{os.path.realpath(top)}/')", "startswith('?')",
     'Adapter.test_evidence_behind_a_link_is_refused_and_a_link_is_no_report'),
    ('only .json in small letters', "path.name.lower().endswith('.json')", "path.name.endswith('.json')",
     'Adapter.test_verify_finds_a_report_under_any_name'),
    ('an unreadable folder is skipped', ', onerror=unreadable', '',
     'Adapter.test_verify_finds_a_report_under_any_name'),
    ('a report of any ending', " or target.suffix.lower() != '.json'", '',
     'Adapter.test_a_refused_run_leaves_no_ledger'),
    ('reading starts the ledger', 'genesis(lock, closed(path))',
     'genesis(lock, closed(path))\n    entries or append(path, entries, start)',
     'Adapter.test_a_refused_run_leaves_no_ledger'),
    ('a genesis in a write of its own', 'else [genesis(lock, past)]',
     'else append(ledger, entries, genesis(lock, past)) and []',
     'Ledger.test_the_ledger_starts_with_its_first_outcome_in_one_write'),
    ('no alarm without a ledger', 'if not entries and not loose:', 'if not entries:',
     'Ledger.test_the_ledger_starts_with_its_first_outcome_in_one_write'),
    ('record compares letters', "alike(old['trial']['id']) == alike(trial['id'])", "old['trial']['id'] == trial['id']",
     'Ledger.test_an_id_in_another_spelling_is_the_same_trial'),
    ('verify compares letters', "alike(entry['trial']['id']) if", "entry['trial']['id'] if",
     'Ledger.test_an_id_in_another_spelling_is_the_same_trial'),
    ('the root is compared by name', 'Path(root).exists() and os.path.samefile(root, REPO)', 'Path(root) == REPO',
     'Ledger.test_a_synthetic_trial_stays_out_of_the_tracked_ledger_however_the_root_is_spelled'),
    ('entries of any shape', 'if not whole(entry):', 'if False:',
     'Ledger.test_an_entry_without_what_the_ratchet_reads_is_refused'),
    ('lines that are no object', 'TypeError, AttributeError):\n            good', 'TypeError):\n            good',
     'Ledger.test_an_entry_without_what_the_ratchet_reads_is_refused'),
    ('notes of any shape', "any(not isinstance(name, str) for name in note['checked'])", 'False',
     'Ledger.test_a_malformed_note_is_refused'),
    ('a review under another lock', "entry['ratchet_lock'] != target['ratchet_lock']", 'False',
     'Ledger.test_verify_accepts_only_what_a_review_writes'),
    ('any decision', "entry['decision'] not in ('approve', 'reject')", 'False',
     'Ledger.test_verify_accepts_only_what_a_review_writes'),
    ('a review after the baseline moved', "target['baseline'] != standing(entries[:n], lock)", 'False',
     'Ledger.test_verify_accepts_only_what_a_review_writes'),
    ('an approval without its advance', "entry['decision'] == 'approve' and", 'False and',
     'Ledger.test_verify_accepts_only_what_a_review_writes'),
    ('the advance of a loss', "target.get('verdict') != 'eligible'", 'False',
     'Ledger.test_verify_accepts_only_what_a_review_writes'),
    ('an advance after a rejection', "review['decision'] != 'approve'", 'False',
     'Ledger.test_verify_accepts_only_what_a_review_writes'),
    ('an advance without a review', "review['kind'] != 'review'\n                    or review['decision']",
     "review.get('decision', 'approve')", 'Ledger.test_verify_accepts_only_what_a_review_writes'),
    ('a run name of any type', "not isinstance(item.get('run'), (str, type(None)))", 'False',
     'Gates.test_a_manifest_names_runs_and_digests'),
    ('a digest of any type', "('sha256', 'start_sha256')", "('start_sha256',)",
     'Gates.test_a_manifest_names_runs_and_digests'),
    ('a scoring need not be logged once', 'same and len(logged) == 1', 'same',
     'Adapter.test_a_scoring_counts_only_if_it_was_logged_once'),
    ('declared checkpoints are not compared', 'frozen and declared in (None, before)', 'frozen',
     'Adapter.test_the_report_is_about_the_checkpoints_that_were_frozen'),
    ('the audit reads the file of the adapter', "str(HERE/'ratchet.py'), 'pairs', '-'",
     "str(AUDIT/'v07.py'), 'pairs', str(path)",
     'Adapter.test_rows_that_change_only_while_they_are_read_are_not_scored'),
    ('the folder of the audit is known in advance', 'Path(tempfile.mkdtemp(dir=own))', 'own',
     'Adapter.test_the_audit_writes_over_nothing'),
    ('the private folder may be moved', "(Path(root)/'.private').resolve() not in own.resolve().parents", 'False',
     'Adapter.test_the_audit_writes_over_nothing'),
    ('any private folder will do', "(Path(root)/'.private').resolve() not in own.resolve().parents",
     "'.private' not in own.resolve().parts", 'Adapter.test_the_audit_writes_over_nothing'),
    ('a changed ratchet scores', "load_lock()['id'] != lock['id']", 'False',
     'Adapter.test_no_audit_starts_from_a_ratchet_that_changed_meanwhile'),
    ('modules from outside the commit', 'importable(os.path.join(top, line[2:]))', 'False',
     'Adapter.test_a_module_from_outside_the_commit_is_a_changed_source'),
    ('ignored modules', "'--untracked-files=normal', '--ignored',", "'--untracked-files=normal',",
     'Adapter.test_a_module_from_outside_the_commit_is_a_changed_source'),
    ('the index of the checkout', 'GIT_INDEX_FILE=', 'NOTHING=',
     'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('a file system monitor', "'core.fsmonitor=false'", "'a.b=c'",
     'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('hooks', "f'core.hooksPath={os.devnull}'", "'a.b=c'", 'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('replaced commits', "'--no-replace-objects', '-C', str(source), '-c'", "'-C', str(source), '-c'",
     'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('names from a replaced commit', "'--no-replace-objects', '-C', str(source), *args", "'-C', str(source), *args",
     'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('names from the index', "'ls-tree', '-r', '-z', '--name-only', '--full-tree', commit", "'ls-files', '-z'",
     'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('a checkout that Git finds elsewhere', "not f'{os.path.realpath(source)}/'.startswith(f'{top}/')", 'False',
     'Adapter.test_a_changed_file_cannot_hide_from_the_commit'),
    ('submodules may hide', "'--ignore-submodules=none'", "'--renames'",
     'Adapter.test_a_changed_submodule_cannot_hide_either'),
    ('a source that cannot be compared', 'except (OSError, ValueError) as error:\n        return f',
     'except ZeroDivisionError as error:\n        return f',
     'Adapter.test_a_source_that_cannot_be_compared_any_more_is_a_recorded_loss'),
    ('any argument is named', ' if found[0] or not script and any(found[1:2]) else []', '',
     'Adapter.test_only_committed_files_that_run_are_named'),
    ('a script may come first', 'not script and any(found[1:2])', 'any(found[1:2])',
     'Adapter.test_only_committed_files_that_run_are_named'),
    ('links are not followed', 'files.get(os.path.realpath(os.path.join(source, arg)))',
     'files.get(os.path.join(source, arg))', 'Adapter.test_only_committed_files_that_run_are_named'),
    ('cached bytecode of the adapter', ' PYTHONPYCACHEPREFIX=os.devnull,', '',
     'Adapter.test_an_adapter_runs_the_source_and_not_a_cache_of_it'),
    ('PYTHONPATH as it is', 'for path in files)]', 'for path in files) or True]',
     'Adapter.test_an_adapter_started_as_v09_was_is_eligible'),
    ('no PYTHONPATH at all', 'if any(folders):', 'if False:', 'Adapter.test_an_adapter_started_as_v09_was_is_eligible'),
    ('nobody keeps the claims', "'read -r gone; while", "'exit; while",
     'Adapter.test_what_an_adapter_started_keeps_the_claims'),
    ('no group for a stage', 'start_new_session=True, **kw)', '**kw)',
     'Adapter.test_what_an_adapter_started_keeps_the_claims'),
    ('helpers get no time to end', 'time.monotonic()+GRACE', '0',
     'Adapter.test_a_stage_ends_with_everything_it_started'),
    ('what stays after training is fine', "run['train_exit'] != 0 or 'still_running' in run", "run['train_exit'] != 0",
     'Adapter.test_a_stage_ends_with_everything_it_started'),
    ('what stays after eval is fine', "run['eval_exit'] != 0 or 'still_running' in run", "run['eval_exit'] != 0",
     'Adapter.test_a_stage_ends_with_everything_it_started'),
    ('a process of another user', 'except PermissionError:   # there', 'except ZeroDivisionError:   # there',
     'Adapter.test_a_stage_ends_with_everything_it_started'),
    ('Ctrl-C leaves the adapter running', 'os.killpg(adapter.pid, signal.SIGKILL)', 'adapter.kill()',
     'Adapter.test_an_interrupted_run_ends_what_it_started'),
    ('old candidates need no report', 'return max(0, found-proven) if paths else 0', 'return 0',
     'Closed.test_a_log_line_is_an_old_candidate_only_with_its_recorded_report'),
    ('a log without reports is an alarm', 'found-proven) if paths else 0', 'found-proven)',
     'Closed.test_a_log_line_is_an_old_candidate_only_with_its_recorded_report'),
    ('whole reports are compared', "for key in ('freeze', 'groups', 'controls')", 'for key in report',
     'Closed.test_a_log_line_is_an_old_candidate_only_with_its_recorded_report'),
    ('verify forgets what is unproven', "- entry.get('run', {}).get('earlier_unproven', 0)", '',
     'Closed.test_what_is_not_an_old_candidate_has_to_be_recorded'),
]


class Needed(Copies):
    """The ratchet's own suite notices when one protection is missing, so a later change cannot lose it unseen."""

    def each(self, part):
        folder = self.root/'six'/'ratchet'
        whole = (folder/'ratchet.py').read_text()
        try:
            for what, old, new, test in NEEDED[part::4]:
                with self.subTest(what):
                    self.assertIn(old, whole)
                    (folder/'ratchet.py').write_text(whole.replace(old, new))
                    subprocess.run(['sh', 'relock.sh'], cwd=folder, check=True)
                    with open(self.root/'said', 'w+') as said:   # not a pipe, which a left process would keep open
                        code = subprocess.run([sys.executable, '-m', 'unittest', f'test_ratchet.{test}'], cwd=folder,
                                              stdout=said, stderr=said).returncode
                        said.seek(0)
                        self.assertTrue(code and re.search(rf'^(FAIL|ERROR): {test.split(".")[1]}', said.read(), re.M))
        finally:
            (folder/'ratchet.py').write_text(whole)
            subprocess.run(['sh', 'relock.sh'], cwd=folder, check=True)

    def test_first_quarter(self):
        self.each(0)

    def test_second_quarter(self):
        self.each(1)

    def test_third_quarter(self):
        self.each(2)

    def test_last_quarter(self):
        self.each(3)

    def test_nothing_is_missing(self):
        """So the tests above fail for what was taken out and not for anything else."""
        tests = sorted({f'test_ratchet.{test}' for *_, test in NEEDED})
        done = subprocess.run([sys.executable, '-m', 'unittest', *tests], cwd=self.root/'six'/'ratchet',
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


if getattr(sys.modules.get('test_series'), 'CHILD', False):   # only in the process that `run` starts
    import py_compile
    from unittest import mock

    from test_series import NEW, ratchet_of
    import ratchet
    from test_next_lock import rows
    from test_review import PYTHON, Review
    import v07

    class Beside(Review):
        """Found next to the 21 defects. The last message of each names what is wrong with five parts."""

        def git(self, *args):
            return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c',
                                   'commit.gpgsign=false', *map(str, args)], cwd=self.source, check=True,
                                  capture_output=True, text=True).stdout.strip()

        def commit_file(self, name, text):
            (self.source/name).write_text(text)
            self.git('add', name)
            self.git('commit', '-q', '-m', 'invented')
            return self.git('rev-parse', 'HEAD')

        def honest_and_evil(self):
            """Commit an adapter that copies v0.4. Returns its arguments and the text of one with better rows."""
            self.commit = self.commit_file('adapter.sh', self.adapter.read_text())
            args = self.prepare('t', 'copy')
            return args, self.adapter.read_text().replace('cp "$1/pairs.json" "$4"',
                                                          f'cp {self.rows_of("t", "better")} "$4/pairs.json"')

        def assertNotFooled(self, args, message):
            """The evil rows are not eligible as the work of the committed adapter."""
            out = self.cli('run', *args, '--', 'sh', 'adapter.sh', self.root/'bank'/'t')[1]
            self.assertFalse(out['verdict'] == 'eligible' and out['run']['source_verified']
                             and out['run']['adapter'] == ['adapter.sh'] and self.verdict() == 'pass', message)

        def say(self, *args, **kw):
            """The exit code of the command line, and what it prints if that is JSON."""
            done = subprocess.run(self.process(*args), capture_output=True, text=True, **kw)
            return done.returncode, json.loads(done.stdout or 'null')

        def test_n1_an_edited_audit_does_not_vouch_for_itself(self):
            copy = shutil.copytree(NEW, self.root/'copy')
            path, check = copy/'temporal_audit'/'v07.py', "raise audit.Refusal(f'{name} differs from v07.sha256')"
            self.assertIn(check, path.read_text())
            path.write_text(path.read_text().replace(check, 'pass'))
            self.assertEqual(ratchet_of(copy, 'lock')['verdict'], 'refused', 'N1: an edited v07.py passes the lock')

        def test_n2_the_ratchet_runs_nothing_from_pythonpath(self):
            (self.root/'lib').mkdir()
            (self.root/'lib'/'unicodedata.py').write_text(f'open({str(self.root/"ran")!r}, "w")\n')
            self.assertEqual(self.say('status', env=dict(os.environ, PYTHONPATH=str(self.root/'lib')))[0], 0)
            self.assertFalse((self.root/'ran').exists(), 'N2: code from PYTHONPATH ran inside the ratchet')

        def test_n3_the_audit_writes_through_no_link(self):
            self.run_trial('won', 'better')
            won, args = self.evidence('won').read_bytes(), self.run_args('t', 'copy')
            tag = v07.tag(json.loads((self.root/'bank'/'t'/'pairs.json').read_text())['freeze'])
            folder = ratchet.receipts_dir(self.root)/'trial-t'
            with open(self.adapter, 'a') as adapter:
                adapter.write(f'[ "$2" = train ] || {{ mkdir {folder}; ln -s {self.evidence("won")} '
                              f'{folder}/public-{tag}.json; }}\n')
            self.cli(*args)
            self.assertEqual(self.evidence('won').read_bytes(), won, 'N3: the audit wrote over a recorded report')

        def test_n4_the_report_is_about_the_frozen_checkpoints(self):
            """A stand-in puts the declared files there while the audit hashes them, and the frozen ones back."""
            args = self.run_args('t', 'better')
            bank, work = self.root/'bank'/'t'/'checkpoints', self.root/'.private'/'t'
            shutil.copytree(bank, self.root/'declared')
            for path in bank.iterdir():
                path.write_text(f'other {path.stem}')
            shim = self.root/'swap.sh'
            shim.write_text(f'#!/bin/sh\ncp {self.root}/declared/* {work}/checkpoints\n{PYTHON} "$@"; code=$?\n'
                            f'cp {bank}/* {work}/checkpoints\nexit $code\n')
            shim.chmod(0o700)
            with mock.patch.object(sys, 'executable', str(shim)):
                out = self.cli(*args)[1]
            self.assertNotEqual(out['verdict'], 'eligible', 'N4: eligible with other checkpoints than the frozen ones')

        def test_n5_an_edited_file_cannot_hide_behind_the_index(self):
            args, evil = self.honest_and_evil()
            (self.source/'adapter.sh').write_text(evil)
            self.git('update-index', '--assume-unchanged', 'adapter.sh')
            self.assertNotFooled(args, 'N5: an edited adapter is verified as the trial commit')

        def test_n6_bytecode_does_not_stand_in_for_a_committed_module(self):
            self.commit_file('helper.py', 'KIND = "copy"\n')
            self.commit = self.commit_file('adapter.sh', f'exec {PYTHON} "$(dirname "$0")/hand_over.py" "$@"\n')
            self.commit = self.commit_file('hand_over.py', (
                'import shutil, sys, helper\nbank, stage, work = sys.argv[1], sys.argv[2], sys.argv[4]\n'
                'if stage == "train":\n    shutil.copytree(bank+"/checkpoints", work+"/checkpoints")\n'
                'else:\n    shutil.copy(f"{bank}/{helper.KIND}.json", work+"/pairs.json")\n'))
            args, bank = self.prepare('t', 'copy'), self.root/'bank'/'t'
            shutil.copy(bank/'pairs.json', bank/'copy.json')
            shutil.copy(self.rows_of('t', 'better'), bank/'better.json')
            (self.root/'evil.py').write_text('KIND = "better"\n')
            named = self.root/'cache'   # Apple's Python has such a folder by default, in the home of the user
            py_compile.compile(str(self.root/'evil.py'), doraise=True, cfile=str(
                named/self.source.relative_to('/')/f'helper.{sys.implementation.cache_tag}.pyc'),
                invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
            with mock.patch.dict(os.environ, PYTHONPYCACHEPREFIX=str(named)):
                self.assertNotFooled(args, 'N6: cached bytecode ran in place of a committed module')

        def test_n7_a_malformed_manifest_is_refused(self):
            path = self.trial('t', evidence=[dict(path='ratchet/evidence/t.json', run=[])])
            self.evidence('t').write_text('{"runs": {}}')
            code, out = self.say('score', path)
            self.assertEqual((code, (out or {}).get('verdict')), (2, 'refused'), 'N7: a manifest crashed the ratchet')

        def test_n8_a_malformed_entry_is_no_crash(self):
            self.run_trial('t', 'copy')
            first, entry = ratchet.read_ledger(self.ledger)
            for name in ('evidence', 'trial', 'prior_candidates'):
                body = {k: v for k, v in entry.items() if k not in ('seq', 'prev', 'hash', name)}
                self.ledger.write_bytes(b''.join(ratchet.canonical(e)+b'\n' for e in (
                    first, ratchet.seal(body, 1, first['hash']))))
                self.assertIn((self.say('verify')[1] or {}).get('verdict'), ('fail', 'refused'),
                              'N8: an entry crashed verify')

        def test_n9_a_synthetic_trial_is_refused_however_the_root_is_spelled(self):
            copy = shutil.copytree(NEW, self.root/'copy')
            if not (self.root/'COPY').exists():
                self.skipTest('this file system keeps capital letters apart')
            path = shutil.copy(self.trial('synthetic-x', commit=self.commit), copy/'ratchet'/'trials')
            self.assertEqual(ratchet_of(copy, '--root', self.root/'COPY', 'record', path)['verdict'], 'refused',
                             'N9: a synthetic trial is in the tracked ledger')

        def test_n10_a_report_of_any_name_is_noticed(self):
            """The run is interrupted between its report and its entry."""
            self.run_trial('first', 'copy')
            args = self.run_args('t', 'better')
            self.trial('t', commit=self.commit, start_sha256=None, evidence=[dict(path='ratchet/evidence/t.report')])
            with mock.patch.object(ratchet, 'record', side_effect=OSError):
                self.cli(*args)
            self.assertFalse((self.root/'ratchet'/'evidence'/'t.report').exists() and not any(
                'belong to no recorded outcome' in problem for problem in self.cli('verify')[1]['problems']),
                             'N10: verify does not see a report without .json')

        def test_n11_an_approval_moves_the_baseline_or_fails(self):
            self.run_trial('won', 'better')
            entries = ratchet.read_ledger(self.ledger)
            ratchet.append(self.ledger, entries, dict(
                schema=ratchet.ENTRY, kind='review', ratchet_lock=entries[1]['ratchet_lock'], entry=entries[1]['hash'],
                reviewer='somebody', decision='approve', note_sha256='a'*64))
            self.assertEqual((self.verdict(), self.baseline()), ('fail', 'v0.4'),
                             'N11: verify passes over an approval that advanced nothing')

        def test_n12_a_replaced_commit_is_not_the_trial_commit(self):
            args, evil = self.honest_and_evil()
            self.git('replace', self.commit, self.commit_file('adapter.sh', evil))
            self.git('checkout', '-q', self.commit)
            self.assertNotFooled(args, 'N12: git replace swaps the trial commit')

        def test_n13_git_looks_where_the_adapter_runs(self):
            args, evil = self.honest_and_evil()
            self.git('worktree', 'add', '-q', self.root/'clean', self.commit)
            (self.source/'adapter.sh').write_text(evil)
            self.git('config', 'core.worktree', self.root/'clean')
            self.assertNotFooled(args, 'N13: Git compared another folder than the one that ran')

        def test_n14_private_rows_do_not_get_among_the_public_reports(self):
            """The ratchet of v0.9 lay under .private/ of its source. So every path in it has such a folder."""
            self.root = self.root/'.private'/'judge'
            for name in ('trials', 'evidence'):
                (self.root/'ratchet'/name).mkdir(parents=True)
            args, folder = self.run_args('t', 'copy'), ratchet.receipts_dir(self.root)
            with open(self.adapter, 'a') as adapter:
                adapter.write(f'[ "$2" = train ] || {{ mkdir -p {folder}; ln -s {self.root}/ratchet/evidence '
                              f'{folder}/trial-t; }}\n')
            self.cli(*args)
            self.assertEqual([path.name.split('-')[0] for path in (self.root/'ratchet').rglob('report-*')], [],
                             'N14: a private report lies in the tracked evidence folder')


if __name__ == '__main__':
    unittest.main()
