"""Label-blind evaluation prototype: freeze, answer without labels, then score.

Standard library only (tested with Python 3.9.6) and invented inputs only. It
has no command line and refuses a reference manifest of any other scope. It
imports no locked judge and edits no lock, ledger or training code. The
reference side is the frozen manifest of label_integrity.py.

  freeze  pins every input, the candidate's code and model files and the digest
          of the reference manifest. The plan it returns holds no label
  infer   runs the frozen files in separate processes that can read one model
          file, unnamed inputs and nothing else. It gets the plan and the path
          of the references, which has to stay unreadable, and no label
  score   joins the references to the sealed answers, once every process is done

Blindness does not show that an answer was computed, so there are two probes:

  twins    every input is asked twice, as frozen and with each sample moved by
           at most one step. An answer looked up by file content is lost there
  damaged  every model runs once more with a damaged model file. Code that
           ignores its model file still gives the same answers

A result opens neither replay nor the holdout.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
import os
from pathlib import Path
import random
import secrets
import subprocess
import sys
import tempfile

import label_integrity as li

Refusal = li.Refusal
SCHEMA = 'blind-eval/1'
SCOPE = 'synthetic-blind-eval'
SANDBOX = '/usr/bin/sandbox-exec'
PYTHON = os.path.realpath(sys.executable)
LIBRARIES = ('/usr/lib', '/System/Library', '/System/Volumes/Preboot/Cryptexes')
TIMEOUT = 60
# Found while answering or opening the references. Nothing is joined when one of these is present.
BLOCKING = ('worker_failed', 'missing_answers', 'invalid_answers', 'not_isolated', 'model_ignored',
            'references_changed', 'missing_references')
# Found after the join. The counts are still reported, because they show what happened.
JOINED = ('answers_lost_on_twins', 'gain_lost_on_twins', 'claim_differs')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def seal(record):
    """The record with a digest over everything else in it."""
    body = {k: v for k, v in record.items() if k != 'sha256'}
    return dict(body, sha256=sha(json.dumps(body, sort_keys=True, allow_nan=False).encode()))


def check_seal(record, name):
    if seal(record) != record:
        raise Refusal(f'the {name} changed after it was sealed')


def reading(value):
    """A rate or an abstention. Refuses NaN, true, text and numbers too large to compare."""
    return value is None or (type(value) in (int, float) and 0 < value < 1000)


# ---------------------------------------------------------------- freeze

def package_digests(package):
    return dict(adapter=sha(package['adapter']),
                models={name: sha(model['data']) for name, model in package['models'].items()})


def freeze(package, inputs, manifest):
    """Pin inputs, package and references. Raises Refusal before anything runs."""
    if manifest.get('scope') != SCOPE:
        raise Refusal('this prototype takes invented references only')
    found, refs = li.validate_frozen_manifest(manifest)
    if found:
        raise Refusal('the reference manifest does not verify')
    if set(inputs) != set(refs):
        raise Refusal('inputs and references name different attempts')
    if any(sha(data) != refs[key]['encode_ref_sha256'] for key, data in inputs.items()):
        raise Refusal('an input is not the one its reference was made for')
    models, digests = package['models'], package_digests(package)
    if len(set(digests['models'].values())) != len(models):
        raise Refusal('two fold models are one file, so it saw the people it scores')
    for (person, _, _), ref in refs.items():
        if ref['fold'] not in models or person in models[ref['fold']]['fit_participants']:
            raise Refusal('a person has no fold model, or one that lists them as fitted')
    return seal(dict(
        schema='blind-plan/1', scope=SCOPE, holdout_eligible=False, replay_opened=False, package=digests,
        fit_participants={name: sorted(model['fit_participants']) for name, model in models.items()},
        attempts=[[*key, ref['fold'], ref['usable'], ref['encode_ref_sha256']] for key, ref in sorted(refs.items())],
        references=manifest['manifest_sha256']))


# ---------------------------------------------------------------- infer

def confine(stage):
    """macOS rules that allow reading the stage, the interpreter and system libraries, and nothing else."""
    base = os.path.realpath(sys.base_prefix)
    parents = {str(p) for path in (PYTHON, base, stage) for p in Path(path).parents}
    rule = lambda kind, paths: ' '.join(f'({kind} "{path}")' for path in sorted(paths))
    return ('(version 1)(deny default)'
            f'(allow process-exec* {rule("subpath", [base])})'
            f'(allow file-read-metadata {rule("literal", parents)})'
            f'(allow file-read* {rule("literal", ["/", "/dev/null", "/dev/urandom"])} '
            f'{rule("subpath", [base, str(stage), *LIBRARIES])})')


def launch(files, args, sandbox):
    """Run adapter.py inside a fresh folder. Returns the JSON object it prints, or None if it gives none."""
    def once(pairs):
        if len({name for name, _ in pairs}) != len(pairs):
            raise ValueError('repeated name')
        return dict(pairs)

    with tempfile.TemporaryDirectory(prefix='blind-') as tmp:
        stage = Path(tmp).resolve()
        (stage/'inputs').mkdir()
        for name, data in sorted(files.items()):   # by random name, or inodes and times give away the schedule
            (stage/name).write_bytes(data)
        command = [PYTHON, '-I', '-S', '-B', 'adapter.py', *args]
        if sandbox and os.path.exists(SANDBOX):
            command = [SANDBOX, '-p', confine(stage), *command]
        try:
            done = subprocess.run(command, cwd=stage, env={}, stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=TIMEOUT)
            reply = json.loads(done.stdout, object_pairs_hook=once) if done.returncode == 0 else None
        except (subprocess.TimeoutExpired, ValueError, RecursionError):
            return None
    return reply if isinstance(reply, dict) else None


PROBE = b'''
import json, os, socket, subprocess, sys
hidden, source, home = sys.argv[1:]
tries = dict(
    read_references=lambda: open(hidden).read(), stat_references=lambda: os.stat(hidden),
    read_by_alias=lambda: open('/System/Volumes/Data' + hidden).read(),
    read_repository=lambda: open(source).read(), list_home=lambda: os.listdir(home),
    write=lambda: open('note', 'w'), start_program=lambda: subprocess.run(['/usr/bin/true']),
    connect=lambda: socket.create_connection(('127.0.0.1', 9), 5))
reached = {}
for name, attempt in tries.items():
    try:
        attempt()
        reached[name] = True
    except PermissionError:
        reached[name] = False
    except OSError:
        reached[name] = True
print(json.dumps(reached))
'''


def reachable(hidden, sandbox):
    """What a process under the same rules can still reach. A probe that gives no answer counts as a failure."""
    hidden = Path(hidden).resolve()
    if not hidden.is_file() or not os.access(hidden, os.R_OK):
        raise Refusal('the probe needs a reference file this user can read, or a denied read shows nothing')
    reply = launch({'adapter.py': PROBE}, [str(hidden), str(Path(__file__).resolve()), str(Path.home())], sandbox)
    return sorted(name for name, reached in reply.items() if reached) if reply else ['unknown']


def dither(data, seed):
    """The same invented recording with each sample moved by at most one step, so its digest is new."""
    steps = random.Random(seed).choices((-1, 0, 1), k=len(data))
    return bytes(min(255, max(0, b+step)) for b, step in zip(data, steps))


def turns(plan, package, inputs):
    """The three runs of every fold model: {(fold, turn): (names, files)}.

    Turns 0 and 1 hold each attempt once. A coin puts the frozen input in one and its twin in the other, so a
    process cannot compare the two. Turn 2 is turn 0 again with a damaged model file. Names say nothing about
    the person, window or encode and are new in every turn.
    """
    key = secrets.token_bytes(32)
    draw = lambda *parts: hmac.new(key, repr(parts).encode(), hashlib.sha256).digest()
    out = {}
    for fold in package['models']:
        attempts = [(p, w, c) for p, w, c, name, usable, _ in plan['attempts'] if usable and name == fold]
        for turn in range(3):
            names, files = {}, {'adapter.py': package['adapter'], 'model': package['models'][fold]['data']}
            if turn == 2:
                files['model'] = random.Random(key).randbytes(len(files['model']))
            for a in attempts:
                name, frozen = draw('name', turn, a).hex()[:16], draw('coin', a)[0] % 2 == turn % 2
                names[name] = (a, frozen)
                files[f'inputs/{name}'] = inputs[a] if frozen else dither(inputs[a], draw('twin', a))
            out[fold, turn] = names, files
    return out


def infer(plan, package, inputs, hidden, sandbox=True):
    """Answers of the frozen package on the frozen inputs and their twins, sealed without any label.

    `hidden` is the path of the references. It is never opened here, only tried by a probe that has to fail.
    """
    check_seal(plan, 'plan')
    if package_digests(package) != plan['package']:
        raise Refusal('the package is not the frozen one')
    if any(sha(inputs.get((p, w, c), b'')) != digest for p, w, c, _, _, digest in plan['attempts']):
        raise Refusal('an input is not the frozen one')
    work = turns(plan, package, inputs)
    with ThreadPoolExecutor(8) as pool:
        probe = pool.submit(reachable, hidden, sandbox)
        replies = dict(zip(work, pool.map(lambda job: launch(job[1], ['model', 'inputs'], sandbox), work.values())))
        problems = Counter(not_isolated=len(probe.result()))
    known = {job: {names[name][0]: value for name, value in (replies[job] or {}).items() if name in names}
             for job, (names, _) in work.items()}
    # A structural failure is never asked. It stays in the denominator as an abstention.
    rows = {(p, w, c): {} if usable else {True: None, False: None} for p, w, c, _, usable, _ in plan['attempts']}
    for (fold, turn), (names, _) in work.items():
        answers, reply = known[fold, turn], replies[fold, turn]
        if turn == 2:
            problems['model_ignored'] += answers == known[fold, 0] and any(v is not None for v in answers.values())
            continue
        problems['worker_failed'] += reply is None
        problems['invalid_answers'] += sum(n not in names or not reading(v) for n, v in (reply or {}).items())
        for attempt, frozen in names.values():
            if attempt in answers and reading(answers[attempt]):
                rows[attempt][frozen] = answers[attempt]
    unanswered = sum(len(row) < 2 for row in rows.values())
    problems['missing_answers'] = 0 if problems['worker_failed'] else unanswered
    return seal(dict(schema='blind-answers/1', plan=plan['sha256'], problems={k: v for k, v in problems.items() if v},
                     rows=[] if unanswered else [[*a, row[True], row[False]] for a, row in sorted(rows.items())]))


# ---------------------------------------------------------------- score

def paired_rows(refs, answers):
    """Rows in the window format of v07-pairs/1, written here and not by the candidate."""
    return [dict(participant=p, window=w, codec=c, label=ref['label'], fold=ref['fold'], usable=ref['usable'],
                 v04=ref.get('baseline_v04'), v07=answers[p, w, c]) for (p, w, c), ref in sorted(refs.items())]


def tally(rows, column):
    out = {}
    for row in rows:
        cell = out.setdefault(row['codec'], dict(total=0, accepted=0, within5=0, over10=0))
        cell['total'] += 1
        if row[column] is not None:
            error = abs(row[column]-row['label'])
            cell['accepted'] += 1
            cell['within5'] += error <= 5
            cell['over10'] += error > 10
    return out


def gains(before, after):
    """No encode loses accurate readings or adds large errors, and at least one gets better."""
    cells = [(before[c], after[c]) for c in before]
    return (all(b['within5'] >= a['within5'] and b['over10'] <= a['over10'] for a, b in cells)
            and any(b['within5'] > a['within5'] or b['over10'] < a['over10'] for a, b in cells))


def score(plan, sealed, manifest, claim=None):
    """Join the references to the sealed answers. Returns (private rows, public counts).

    `claim` holds the answers an exporter reported for the same package, by attempt.
    """
    check_seal(plan, 'plan')
    check_seal(sealed, 'answers')
    if sealed['plan'] != plan['sha256']:
        raise Refusal('the answers belong to another plan')
    problems = Counter(sealed['problems'])
    found, refs = li.validate_frozen_manifest(manifest, expected_manifest_sha256=plan['references'])
    problems['references_changed'] = len(found)
    problems['missing_references'] = sum(not ref['reference_present'] for ref in refs.values())
    frozen = {(p, w, c): answer for p, w, c, answer, _ in sealed['rows']}
    twins = {(p, w, c): answer for p, w, c, _, answer in sealed['rows']}
    if not sealed['problems'] and set(frozen) != set(refs):
        raise Refusal('the sealed answers do not cover the plan')
    private, counts, gain, changed = {}, None, None, None
    if not any(problems[code] for code in BLOCKING):
        private = dict(windows=paired_rows(refs, frozen), twin_windows=paired_rows(refs, twins))
        prior = tally(private['windows'], 'v04')
        now, again = tally(private['windows'], 'v07'), tally(private['twin_windows'], 'v07')
        counts = {codec: dict(prior=prior[codec], blind=now[codec], twins=again[codec]) for codec in prior}
        lost = sum(a is not None and (twins[k] is None or abs(a-twins[k]) > 5) for k, a in frozen.items())
        changed = lost+sum(a is None and twins[k] is not None for k, a in frozen.items())
        gain = gains(prior, now) and gains(prior, again)
        problems['answers_lost_on_twins'] = lost if 2*lost > sum(a is not None for a in frozen.values()) else 0
        problems['gain_lost_on_twins'] = int(gains(prior, now) and not gain)
        if claim is not None:
            problems['claim_differs'] = sum(k not in claim or k not in frozen or claim[k] != frozen[k]
                                            for k in set(claim) | set(frozen))
    problems = {code: problems[code] for code in BLOCKING+JOINED if problems[code]}
    return private, dict(
        schema=SCHEMA, scope=SCOPE, holdout_eligible=False, replay_opened=False,
        plan=plan['sha256'], answers=sealed['sha256'], package=plan['package'],
        status='fail' if problems else 'pass', problems=problems, gain=gain, twin_changes=changed, counts=counts)
