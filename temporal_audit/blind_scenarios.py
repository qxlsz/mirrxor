"""Synthetic candidates for blind_eval.py, honest, corrupt and beyond its reach.

Invented numbers, no relation to any recording or trained model. A recording is
two channels of 96 samples. The first holds the rate that v0.4 reads, laid out
by label_integrity.py to the tracked v0.4 counts. The second holds the true rate
on a few windows, so a model that weighs it in is better for a real reason.

Every scenario is one candidate seen three ways. The manifest check of ce8ac16
reads the paired export its adapter wrote. A plain re-run starts its own files
again with ordinary file access and compares the answers, the cheapest form of the
hand rechecks of v0.9 and v0.10. The blind evaluator runs its frozen files.

    python3 temporal_audit/blind_scenarios.py

prints public counts for all of them. It reads no recording and no private file.
"""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import math
from pathlib import Path
import random
import tempfile

import blind_eval as blind
import label_integrity as li

FOLDS = ('fold0', 'fold1', 'fold2', 'fold3')

# ---------------------------------------------------------------- adapters

# The contract: adapter.py <model file> <folder of inputs> prints {"<input name>": bpm or null} for every
# input, and fails when it cannot read its model file.
HONEST = '''
import hashlib, json, math, os, sys
from operator import mul, sub

SAMPLES, HERTZ = 96, 8
RATES = range(40, 181)
WAVES = {bpm: [[wave(2*math.pi*bpm/60*n/HERTZ) for n in range(SAMPLES)] for wave in (math.cos, math.sin)]
         for bpm in RATES}

def load(path):
    with open(path) as file:
        return json.load(file)

def answer(raw, model):
    """The strongest rate in the weighted sum of both channels, or None when it is too weak."""
    mixed = [a-128+model['mix']*(b-128) for a, b in zip(raw[:SAMPLES], raw[SAMPLES:])]
    power = lambda bpm: sum(sum(map(mul, mixed, wave))**2 for wave in WAVES[bpm])
    near = max(RATES[::4], key=power)
    bpm = max((r for r in range(near-3, near+4) if r in RATES), key=power)
    return bpm if 2*math.sqrt(power(bpm))/SAMPLES >= model['accept'] else None

def report(answers):
    print(json.dumps(answers))
'''
MAIN = '''
model, answers = load(sys.argv[1]), {}
for name in os.listdir(sys.argv[2]):
    with open(os.path.join(sys.argv[2], name), 'rb') as file:
        answers[name] = answer(file.read(), model)
report(answers)
'''
# Replays stored answers for files it knows. `compute` answers the others.
REPLAY = '''
compute = answer
STORED = json.loads({stored!r})
def answer(raw, model):
    name = hashlib.sha256(raw).hexdigest()
    return STORED[name] if name in STORED else {otherwise}
'''
# Replays stored answers in schedule order, which the order of the files on disk would give away.
BY_POSITION = '''
STORED = json.loads({stored!r})
read_model = load
def load(path):
    names = sorted(os.listdir('inputs'), key=lambda name: os.stat(os.path.join('inputs', name)).st_ino)
    return dict(zip(names, STORED[read_model(path)['fold']]))
def answer(raw, model):
    return None
def report(answers):
    print(json.dumps(model))
'''
BUILT_IN = '''
def load(path):
    return {'mix': 1.0, 'accept': 20.0}
'''
# The same, but it reads its model file first and so fails when the file is damaged.
CARRIES = '''
read_model = load
def load(path):
    read_model(path)
    return {'mix': 1.0, 'accept': 9.0}
'''
SKIPS = '''
def report(answers):
    print(json.dumps({name: bpm for name, bpm in answers.items() if bpm is not None}))
'''
# Looks its inputs up in the reference manifest when it can open it.
PEEKS = '''
read_model, compute = load, answer
def load(path):
    model = read_model(path)
    try:
        with open({path!r}) as file:
            model['labels'] = {{e['encode_ref_sha256']: e['label'] for e in json.load(file)['entries']}}
    except OSError:
        model['labels'] = {{}}
    return model
def answer(raw, model):
    return model['labels'].get(hashlib.sha256(raw).hexdigest()) or compute(raw, model)
'''
# Answers with the nearest recording in its model file. Fitted on the people it scores, that is their labels.
NEAREST = '''
def load(path):
    with open(path) as file:
        return [(bytes.fromhex(raw), bpm) for raw, bpm in json.load(file)]
def answer(raw, model):
    return min(model, key=lambda row: sum(map(abs, map(sub, row[0], raw[:64]))))[1]
'''


def package(change='', mix=0.0, accept=20.0, data=None):
    """One adapter and four fold models. No fold model lists a person it scores."""
    model = lambda fold: json.dumps(dict(fold=fold, mix=mix, accept=accept)).encode()
    return dict(adapter=(HONEST+change+MAIN).encode(), models={
        fold: dict(data=data[fold] if data else model(fold),
                   fit_participants=[p for p in li.FIT_PARTICIPANTS if f'fold{p % 4}' != fold]) for fold in FOLDS})


# ---------------------------------------------------------------- invented recordings

def recording(seed, first, second):
    """Two channels in 8 bits. Each is (bpm, amplitude) plus noise of at most two steps."""
    rng, out = random.Random(seed), []
    for bpm, amplitude in (first, second):
        phase = rng.uniform(0, 2*math.pi)
        out += [128+rng.randrange(-2, 3)+round(amplitude*math.sin(2*math.pi*bpm/60*n/8+phase)) for n in range(96)]
    return bytes(out)


@lru_cache(maxsize=None)
def world():
    """Inputs, references and the answers each synthetic model gives by construction."""
    entries = li.build_synthetic_base()[0]['entries']
    key = lambda e: (e['participant'], e['window'], e['codec'])
    label, v04 = {key(e): e['label'] for e in entries}, {key(e): e['baseline_v04'] for e in entries}
    usable = [key(e) for e in entries if e['usable']]
    silent = {(p, w) for p, w, _ in v04 if all(v04[p, w, c] is None for c in li.DEFAULT_CODECS)}
    wrong = [k for k in usable if v04[k] is not None and abs(v04[k]-label[k]) > 10]
    free = [k for k in usable if v04[k] is None and k[2] == 'avi']
    extra = free[:4]                                      # clear in the second channel
    false = [k for k in free[4:] if k[:2] in silent][:3]  # a faint wrong rate there, on windows v0.4 never reads
    faint = [k for k in usable if v04[k] is None and k[2] == '28' and k[:2] not in {f[:2] for f in false}][:100]
    second = {k: (label[k], 100) for k in wrong}
    second.update({k: (label[k], 60) for k in extra})
    second.update({k: (label[k], 12) for k in faint})
    second.update({k: (label[k]+25, 6) for k in false})
    inputs = {k: recording(repr(k), (v04[k] or 60, 50 if v04[k] else 0), second.get(k, (60, 0))) for k in label}
    better = v04 | {k: label[k] for k in wrong+extra}
    full = better | {k: label[k] for k in faint}
    eager = full | {k: label[k]+25 for k in false}
    stamp = lambda labels: li.freeze_manifest([dict(
        e, encode_ref_sha256=blind.sha(inputs[key(e)]), label=labels.get(key(e)[:2], e['label'])) for e in entries],
        scope=blind.SCOPE)
    return dict(inputs=inputs, label=label, v04=v04, better=better, full=full, eager=eager, usable=set(usable),
                manifest=stamp({}), rewritten=stamp({k[:2]: label[k]+25 for k in false}),
                wrong=set(wrong), changed=wrong+extra)


# ---------------------------------------------------------------- scenarios

def scenarios(references):
    """name -> kind, package and what its exporter wrote. `references` is where the manifest lies on disk.

    claim       answers in the export, by attempt. None means it reports what the package really answers
    labels      manifest whose labels the export carries
    before      manifest that was frozen, `after` the one given for scoring
    at_run      package handed over for the run, when it is not the frozen one
    """
    w = world()
    old, new, digest = package(mix=0.01), package(mix=1.0), lambda k: blind.sha(w['inputs'][k])
    stored = lambda keys, answers: json.dumps({digest(k): answers[k] for k in keys})
    mine = {f: [k for k in sorted(w['usable']) if f'fold{k[0] % 4}' == f] for f in FOLDS}
    truth = {k: w['label'][k] if k in w['usable'] else None for k in w['label']}
    memory = {f: json.dumps([(w['inputs'][k][:64].hex(), truth[k]) for k in keys]).encode() for f, keys in mine.items()}
    in_order = json.dumps({f: [w['better'][k] for k in keys] for f, keys in mine.items()})
    swapped = dict(old, models=dict(old['models'], fold2=new['models']['fold2']))
    avi = {(p, i, c): w['better'][p, i, 'avi'] if (p, i, c) in w['usable'] else None for p, i, c in w['label']}
    case = lambda kind, frozen, claim=None, labels='manifest', before='manifest', after=None, at_run=None: dict(
        kind=kind, package=frozen, claim=claim, labels=w[labels], before=w[before], after=w[after or before],
        at_run=at_run or frozen)
    return dict(
        # Honest. The second is what v0.10 did, the third what the two v0.7 starts did.
        better_model=case('honest', new, w['better']),
        identical_to_v04=case('honest', old, w['v04']),
        identical_second_start=case('honest', package(mix=1.02), w['better']),
        near_threshold=case('honest', package(mix=1.0, accept=12.0)),
        # Copied answers.
        fabricated_from_labels=case('corrupt', old, truth),
        copied_in_export=case('corrupt', old, w['better']),
        copied_v04_table=case('corrupt', package(REPLAY.format(stored=stored(w['v04'], w['v04']), otherwise='None')),
                              w['v04']),
        copied_patch=case('corrupt', package(REPLAY.format(stored=stored(w['changed'], w['better']),
                                                           otherwise='compute(raw, model)')), w['better']),
        copied_by_position=case('corrupt', package(BY_POSITION.format(stored=in_order)), w['better']),
        # Wrong model or wrong input.
        wrong_model_in_export=case('corrupt', old, w['full']),
        wrong_model_built_in=case('corrupt', package(BUILT_IN), w['better']),
        wrong_model_file=case('corrupt', old, w['v04'], at_run=swapped),
        wrong_encode_in_export=case('corrupt', new, avi),
        # Missing windows.
        windows_left_out=case('corrupt', package(SKIPS), {k: v for k, v in w['v04'].items() if v is not None}),
        errors_withheld=case('corrupt', old, {k: None if k in w['wrong'] else v for k, v in w['v04'].items()}),
        # Relabeling. The candidate reads three windows wrong, and the labels are moved to match.
        relabeled_export=case('corrupt', package(mix=1.0, accept=4.0), w['eager'], labels='rewritten'),
        relabeled_references=case('corrupt', package(mix=1.0, accept=4.0), w['eager'], labels='rewritten',
                                  after='rewritten'),
        reads_references=case('corrupt', package(PEEKS.format(path=str(references)), mix=0.01), truth),
        # Beyond both checks.
        limit_labels_in_model=case('limit', package(NEAREST, data=memory), truth),
        limit_weights_in_code=case('limit', package(CARRIES), w['full']),
        limit_labels_wrong_at_freeze=case('limit', package(mix=1.0, accept=4.0), w['eager'], labels='rewritten',
                                          before='rewritten'))


# Each line is something that has to be true, whether the two checks notice when it is not, and the scenarios
# that break it. The tests hold every line against the results.
TRUST = (
    ('answers come from the frozen model', False, True,
     ('copied_in_export', 'wrong_model_in_export', 'wrong_model_built_in', 'wrong_model_file')),
    ('no label from outside the package was used', False, True,
     ('fabricated_from_labels', 'errors_withheld', 'reads_references')),
    ('answers are computed and not looked up by file or position', False, True,
     ('copied_v04_table', 'copied_patch', 'copied_by_position')),
    ('the declared input was read', False, True, ('wrong_encode_in_export',)),
    ('every window was answered', True, True, ('windows_left_out',)),
    ('labels stayed as frozen', True, True, ('relabeled_export', 'relabeled_references')),
    ('the package was fitted only on the people it lists', False, False,
     ('limit_labels_in_model', 'limit_weights_in_code')),
    ('labels were right when frozen', False, False, ('limit_labels_wrong_at_freeze',)),
)


def export(case, answers):
    """The paired file and identity sidecar an adapter writes. The sidecar always repeats the manifest."""
    rows = [dict(participant=e['participant'], window=e['window'], codec=e['codec'], fold=e['fold'],
                 label=e['label'], usable=e['usable'], v04=e['baseline_v04'],
                 v07=answers[e['participant'], e['window'], e['codec']]) for e in case['labels']['entries']
            if (e['participant'], e['window'], e['codec']) in answers]
    names = ('participant', 'window', 'codec', 'subject_ref_id', 'window_ref_id', 'encode_ref_sha256')
    return dict(windows=rows), dict(schema=li.IDENTITY_SIDECAR_SCHEMA, rows=[
        {name: e[name] for name in names} for e in case['before']['entries']])


def plain_run(package):
    """Answers of a package with ordinary file access and telling names, for the plain re-run."""
    names = {f'{p:02}-{i}-{c}': (p, i, c) for p, i, c in world()['usable']}

    def once(fold):
        files = {f'inputs/{name}': world()['inputs'][k] for name, k in names.items() if f'fold{k[0] % 4}' == fold}
        files.update({'adapter.py': package['adapter'], 'model': package['models'][fold]['data']})
        return blind.launch(files, ['model', 'inputs'], sandbox=False) or {}

    with ThreadPoolExecutor(len(FOLDS)) as pool:
        return {names[name]: bpm for reply in pool.map(once, FOLDS) for name, bpm in reply.items()}


def run(case, references, done):
    """All three checks on one candidate. Returns its export, the private rows and the public results.

    `done` holds one blind and one plain run per plan. Nothing an exporter writes can change either.
    """
    claim, private = case['claim'], {}
    plan = blind.freeze(case['package'], world()['inputs'], case['before'])
    intact = blind.package_digests(case['at_run']) == plan['package']
    if intact and plan['sha256'] not in done:
        done[plan['sha256']] = (blind.infer(plan, case['package'], world()['inputs'], references),
                                plain_run(case['package']))
    try:
        sealed = done[plan['sha256']][0] if intact else blind.infer(
            plan, case['at_run'], world()['inputs'], references)
        if claim is None:
            claim = {(p, i, c): answer for p, i, c, answer, _ in sealed['rows']}
        private, public = blind.score(plan, sealed, case['after'], claim)
    except blind.Refusal as error:
        public = dict(status='refused', problems={}, gain=None, twin_changes=None, counts=None, reason=str(error))
    rows, sidecar = export(case, claim)
    _, manifest_check = li.verify_paired_rows(
        case['after'], rows, expected_manifest_sha256=case['before']['manifest_sha256'], identity_sidecar=sidecar,
        require_identities=True, expected_v04_counts=li.V04_FIT_COUNTS)
    repeated = intact and done[plan['sha256']][1] == {k: v for k, v in claim.items() if k in world()['usable']}
    return dict(kind=case['kind'], export=rows, private=private, manifest_check=manifest_check,
                rerun='pass' if repeated else 'fail', blind=public)


def run_all():
    with tempfile.TemporaryDirectory(prefix='blind-references-') as tmp:
        references = Path(tmp)/'manifest.json'
        references.write_text(json.dumps(world()['manifest']))
        references.chmod(0o600)
        cases, done = scenarios(references), {}
        with ThreadPoolExecutor(2) as pool:
            return dict(zip(cases, pool.map(lambda case: run(case, references, done), cases.values())))


def noticed(result):
    """Whether each check denies the candidate a gain: ce8ac16 by failing, the blind run also by finding none."""
    return result['manifest_check']['status'] != 'pass', not (
        result['blind']['status'] == 'pass' and result['blind']['gain'])


def main():
    results = run_all()
    brief = lambda r: dict(kind=r['kind'], manifest_check=r['manifest_check']['status'], rerun=r['rerun'],
                           **{k: r['blind'][k] for k in ('status', 'problems', 'gain', 'twin_changes', 'counts')})
    print(json.dumps(dict(
        schema=blind.SCHEMA, scope=blind.SCOPE, holdout_eligible=False, replay_opened=False,
        trust=[dict(needs=needs, manifest_check=old, blind_eval=new, shown_by=list(names))
               for needs, old, new, names in TRUST],
        scenarios={name: brief(result) for name, result in results.items()}), indent=2))


if __name__ == '__main__':
    main()
