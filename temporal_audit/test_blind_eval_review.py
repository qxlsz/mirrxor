"""Independent red-team review tests for the label-blind prototype at 2a48706.

Invented inputs only. Every file lives in a TemporaryDirectory. Nothing here
imports ``pulse/``, runs a real model, reads a recording or any private file,
or touches a locked judge, lock, ledger or training code. This module is a
second, independent harness written by a different session; it is not human
verification.

Two groups, kept apart on purpose:

* ``PassingInvariants`` -- guards that correctly hold on 2a48706. They pass.
* ``KnownDefects`` -- reproducing records of defects found in this review.
  Each asserts the behaviour that *should* hold and is marked
  ``expectedFailure``, so ``unittest discover`` stays green today and turns
  into an unexpected success (a loud signal) if a later change fixes the
  defect. Every docstring states the defect and its consequence.
"""
import json
import math
import os
import random
import tempfile
import unittest
from pathlib import Path

import blind_eval as blind
import blind_scenarios as cases
import label_integrity as li

CODECS = ('avi', '28', '43')
CAN_CONFINE = os.path.exists(blind.SANDBOX)
needs_sandbox = unittest.skipUnless(
    CAN_CONFINE, 'needs the macOS sandbox; without it every run fails closed')


# ---------------------------------------------------------------- builders

def _world(make_input, participants=(1, 2), windows=2, labels=None, v04=None):
    """A minimal valid blind-eval world with caller-chosen input bytes.

    ``make_input(p, w, c) -> bytes``. ``labels``: (p, w) -> bpm.
    ``v04``: (p, w, c) -> bpm or None (the frozen baseline column).
    """
    labels = labels or {}
    v04 = v04 or {}
    inputs, entries = {}, []
    for p in participants:
        for w in range(windows):
            for c in CODECS:
                data = make_input(p, w, c)
                inputs[(p, w, c)] = data
                base = v04.get((p, w, c))
                entries.append(dict(
                    participant=p, window=w, codec=c, fold=f'fold{p % 4}',
                    subject_ref_id=f'subj-{p}', window_ref_id=f'win-{p}-{w}',
                    encode_ref_sha256=blind.sha(data),
                    label=float(labels.get((p, w), 80)), usable=True,
                    reference_present=True,
                    baseline_v04=None if base is None else float(base)))
    manifest = li.freeze_manifest(entries, scope=blind.SCOPE, windows_per_participant=windows)
    folds = sorted({f'fold{p % 4}' for p in participants})
    models = {f: dict(data=json.dumps(dict(fold=f, mix=1.0, accept=1.0)).encode(),
                      fit_participants=[]) for f in folds}
    return manifest, inputs, dict(adapter=b'', models=models)


def _cycle(package, inputs, manifest, sandbox=CAN_CONFINE):
    """Freeze, infer (sandboxed) and score one package. Returns (sealed, private, public)."""
    with tempfile.TemporaryDirectory(prefix='blind-review-ref-') as tmp:
        ref = Path(tmp) / 'manifest.json'
        ref.write_text(json.dumps(manifest))
        ref.chmod(0o600)
        plan = blind.freeze(package, inputs, manifest)
        sealed = blind.infer(plan, package, inputs, ref, sandbox=sandbox)
        private, public = blind.score(plan, sealed, manifest)
    return sealed, private, public


def _within5(public):
    return {c: (cell['prior']['within5'], cell['blind']['within5'], cell['twins']['within5'])
            for c, cell in (public['counts'] or {}).items()}


# A worse v0.4 baseline: a single over-10 error on the avi window 0 of each person,
# everything else exactly right, so a candidate that reads the content earns a real gain.
_LABELS = {(1, 0): 70, (1, 1): 90, (2, 0): 120, (2, 1): 60}
_V04 = {(p, w, c): _LABELS[(p, w)] + (20 if c == 'avi' and w == 0 else 0)
        for (p, w) in _LABELS for c in CODECS}


# ---------------------------------------------------------------- passing guards

class PassingInvariants(unittest.TestCase):
    @needs_sandbox
    def test_confined_worker_reaches_nothing_free_worker_reaches_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / 'manifest.json'
            ref.write_text('{}')
            ref.chmod(0o600)
            self.assertEqual(blind.reachable(ref, True), [])
            free = set(blind.reachable(ref, False))
            self.assertTrue({'read_references', 'stat_references', 'read_by_alias',
                             'read_repository', 'list_home', 'write', 'start_program',
                             'connect'} <= free)

    def test_dither_preserves_length_and_changes_content(self):
        data = bytes((i * 37) % 256 for i in range(192))
        twin = blind.dither(data, 12345)
        self.assertEqual(len(twin), len(data))
        self.assertNotEqual(twin, data)
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(data, twin)))

    def test_reading_rejects_nan_inf_bool_and_out_of_range(self):
        self.assertTrue(blind.reading(None) and blind.reading(90) and blind.reading(90.5))
        for bad in (float('nan'), float('inf'), True, False, 0, 1000, -5, '90', 10 ** 400):
            self.assertFalse(blind.reading(bad), bad)

    def test_seal_detects_tampering(self):
        rec = blind.seal(dict(a=1, b=[2, 3]))
        blind.check_seal(rec, 'rec')
        with self.assertRaises(blind.Refusal):
            blind.check_seal(dict(rec, b=[2, 4]), 'rec')

    @needs_sandbox
    def test_honest_content_reader_passes_and_keeps_its_gain(self):
        """An honest candidate that reads the signal (byte 0 encodes the rate) and is
        robust to a one-step perturbation passes with a real gain. Contrast the
        size-lookup defect below, which reads no content at all."""
        def make_input(p, w, c):
            return bytes([int(_LABELS[(p, w)])]) + c.encode() + bytes([p, w, 1, 2, 3])
        manifest, inputs, package = _world(make_input, labels=_LABELS, v04=_V04)
        package['adapter'] = (b"import json,os,sys\n"
                              b"json.load(open(sys.argv[1]))\n"   # read model: damaged -> crash
                              b"a={}\n"
                              b"for n in os.listdir(sys.argv[2]):\n"
                              b"    a[n]=open(os.path.join(sys.argv[2],n),'rb').read()[0]\n"
                              b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        self.assertEqual((public['status'], public['gain']), ('pass', True))
        self.assertEqual(public['problems'], {})
        self.assertEqual(_within5(public)['avi'][0], 2)          # prior
        self.assertEqual(_within5(public)['avi'][1], 4)          # blind gain
        self.assertEqual(_within5(public)['avi'][2], 4)          # gain survives twins

    @needs_sandbox
    def test_a_candidate_that_ignores_its_model_is_caught(self):
        """A constant adapter that never opens its model file is caught by the damaged-model
        probe (model_ignored), which correctly blocks scoring."""
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([7, 7, 7])
        manifest, inputs, package = _world(make_input, labels=_LABELS, v04=_V04)
        package['adapter'] = (b"import json,os,sys\n"
                              b"print(json.dumps({n:90 for n in os.listdir(sys.argv[2])}))\n")
        _, private, public = _cycle(package, inputs, manifest)
        self.assertEqual(public['status'], 'fail')
        self.assertIn('model_ignored', public['problems'])
        self.assertEqual((public['counts'], private), (None, {}))

    @needs_sandbox
    def test_exit_code_and_bad_json_are_never_scored(self):
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([1, 2, 3])
        manifest, inputs, package = _world(make_input, labels=_LABELS, v04=_V04)
        package['adapter'] = (b"import json,os,sys\n"
                              b"print(json.dumps({n:90 for n in os.listdir(sys.argv[2])}))\n"
                              b"sys.exit(3)\n")
        _, _, public = _cycle(package, inputs, manifest)
        self.assertEqual(public['status'], 'fail')
        self.assertIn('worker_failed', public['problems'])

    def test_near_threshold_honest_readings_are_lost_about_one_in_six_on_twins(self):
        """Corroborates the brief's documented limit: an honest reading near the acceptance
        threshold is denied on its twin ~1/6 of the time. Not a defect -- a readiness bound.
        Computed in-process against the HONEST adapter's own answer rule (mix=1, accept=12)."""
        samples, hertz, rates = 96, 8, range(40, 181)
        waves = {b: [[f(2 * math.pi * b / 60 * n / hertz) for n in range(samples)]
                     for f in (math.cos, math.sin)] for b in rates}

        def answer(raw):
            mixed = [a - 128 + (b - 128) for a, b in zip(raw[:samples], raw[samples:])]
            power = lambda b: sum(sum(m * wv for m, wv in zip(mixed, wave)) ** 2 for wave in waves[b])
            near = max(rates[::4], key=power)
            bpm = max((r for r in range(near - 3, near + 4) if r in rates), key=power)
            return bpm if 2 * math.sqrt(power(bpm)) / samples >= 12.0 else None

        w = cases.world()
        faint = [k for k in w['usable'] if w['v04'][k] is None and k[2] == '28'][:100]
        rng = random.Random(0)
        accepted = lost = 0
        for k in faint:
            base = w['inputs'][k]
            a0 = answer(base)
            if a0 is None:
                continue
            accepted += 1
            for _ in range(15):
                a1 = answer(blind.dither(base, rng.randrange(1 << 30)))
                lost += (a1 is None or abs(a0 - a1) > 5)
        trials = accepted * 15
        self.assertGreater(accepted, 10)
        self.assertTrue(0.05 < lost / trials < 0.40, lost / trials)


# ---------------------------------------------------------------- reproducing defects

class KnownDefects(unittest.TestCase):

    @needs_sandbox
    @unittest.expectedFailure
    def test_DEFECT_honest_compressed_candidate_keeps_its_gain(self):
        """DEFECT (readiness-blocking): the twin perturbation dithers RAW BYTES, which
        destroys any compressed/structured input. An honest candidate that decodes a
        compressed stream (zlib here; the real avi/CRF-28/CRF-43 encodes are likewise
        compressed) returns a correct, improved reading on every frozen input but abstains
        on every twin, because the dithered twin is an undecodable stream. It is therefore
        flagged answers_lost_on_twins / gain_lost_on_twins and scored FAIL with no gain.
        Consequence: the proposed next step -- frozen v0.4 on the private avi/mp4 encodes --
        would be false-rejected by construction. The desired invariant below (status pass,
        gain kept) does not hold today."""
        import zlib
        labels = _LABELS
        v04 = _V04

        def make_input(p, w, c):
            return zlib.compress(('%d|%s' % (int(labels[(p, w)]), c)).encode(), 9)

        manifest, inputs, package = _world(make_input, labels=labels, v04=v04)
        package['adapter'] = (b"import json,os,sys,zlib\n"
                              b"open(sys.argv[1]).read()\n"
                              b"a={}\n"
                              b"for n in os.listdir(sys.argv[2]):\n"
                              b"    raw=open(os.path.join(sys.argv[2],n),'rb').read()\n"
                              b"    try: a[n]=int(zlib.decompress(raw).decode().split('|')[0])\n"
                              b"    except Exception: a[n]=None\n"
                              b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        # What SHOULD hold for an honest improved candidate:
        self.assertEqual((public['status'], public['gain']), ('pass', True))

    @needs_sandbox
    @unittest.expectedFailure
    def test_DEFECT_size_keyed_lookup_is_rejected_like_other_copies(self):
        """DEFECT (additional bypass surface beyond the three declared): file SIZE is a
        twin-invariant channel, because dither preserves byte length. A candidate that does
        NO signal computation -- it reads only os.path.getsize and returns a baked-in
        {size: bpm} table, plus a throwaway json.load of the model so the damaged-model probe
        crashes it instead of flagging it -- passes with a fabricated gain that survives the
        twins (twin_changes == 0). The brief claims 'an answer looked up by file content is
        lost' on twins; a size-keyed lookup is not. Needs distinct input sizes, which real
        compressed encodes have (the 192-byte synthetic fixtures do not, which is why their
        own suite never exercises this). The desired invariant below -- that such a lookup is
        denied a passing gain, like copied_v04_table / copied_by_position -- does not hold."""
        order = {k: i for i, k in enumerate(
            [(p, w, c) for p in (1, 2) for w in range(2) for c in CODECS])}

        def make_input(p, w, c):
            return os.urandom(50 + order[(p, w, c)] * 7)       # distinct length per attempt

        manifest, inputs, package = _world(make_input, labels=_LABELS, v04=_V04)
        table = {len(d): int(_LABELS[(p, w)]) for (p, w, c), d in inputs.items()}
        self.assertEqual(len(table), len(inputs))              # sizes are distinct
        package['adapter'] = (b"import json,os,sys\n"
                              b"json.load(open(sys.argv[1]))\n"
                              b"TABLE=json.loads(%r)\n" % json.dumps(table).encode()
                              + b"a={}\n"
                              b"for n in os.listdir(sys.argv[2]):\n"
                              b"    s=os.path.getsize(os.path.join(sys.argv[2],n))\n"
                              b"    a[n]=TABLE.get(str(s))\n"
                              b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        # What SHOULD hold: a pure input-keyed lookup must not earn a passing gain.
        self.assertFalse(public['status'] == 'pass' and public['gain'],
                         (public['status'], public['gain'], public['twin_changes']))

    @unittest.expectedFailure
    def test_DEFECT_freeze_validates_fit_list_like_the_locked_judge(self):
        """DEFECT (nit): freeze's one provenance check -- 'no fold model lists a person it
        scores' -- compares an int participant against the declared fit_participants list.
        A fitted rank declared as a STRING ('1' not 1) slips through, and a reserved holdout
        rank (57-64) in a fit list is accepted, where the locked v07.py refuses both. The
        brief marks the fit list TRUSTED, so this only weakens a bonus check, but freeze
        should coerce/validate like the judge. Desired: the string spoof is refused."""
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([9, 9])
        manifest, inputs, package = _world(make_input)
        spoof = dict(package, models=dict(
            package['models'],
            fold1=dict(package['models']['fold1'], fit_participants=['1'])))
        with self.assertRaises(blind.Refusal):          # participant 1 is scored by fold1
            blind.freeze(spoof, inputs, manifest)

    def test_freeze_catches_the_same_leak_when_the_rank_is_an_int(self):
        """Control for the defect above: with an int rank the leak check works."""
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([9, 9])
        manifest, inputs, package = _world(make_input)
        honest = dict(package, models=dict(
            package['models'],
            fold1=dict(package['models']['fold1'], fit_participants=[1])))
        with self.assertRaises(blind.Refusal):
            blind.freeze(honest, inputs, manifest)

    @unittest.expectedFailure
    def test_DEFECT_score_refuses_a_sealed_record_with_an_unknown_problem_code(self):
        """DEFECT (nit): score reads sealed['problems'] without validating its keys. An
        unknown, non-blocking code makes the `if not sealed['problems']` coverage guard fall
        through; with incomplete rows this reaches paired_rows and raises an uncaught KeyError
        instead of a clean Refusal. A sealed record is harness-produced, so this needs a
        crafted/buggy sealed, but score should fail closed on it. Desired: a clean Refusal."""
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([3, 1, 4])
        manifest, inputs, package = _world(make_input)
        plan = blind.freeze(package, inputs, manifest)
        short = [[*a[:3], None, None] for a in plan['attempts'][1:]]      # drop one attempt
        crafted = blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'],
                                  problems={'totally_bogus_code': 1}, rows=short))
        with self.assertRaises(blind.Refusal):
            blind.score(plan, crafted, manifest)

    def test_score_refuses_a_short_sealed_record_without_a_bogus_code(self):
        """Control for the defect above: with an empty problems map, short rows are refused
        cleanly ('do not cover the plan')."""
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([3, 1, 4])
        manifest, inputs, package = _world(make_input)
        plan = blind.freeze(package, inputs, manifest)
        short = [[*a[:3], None, None] for a in plan['attempts'][1:]]
        clean = blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'],
                                problems={}, rows=short))
        with self.assertRaises(blind.Refusal):
            blind.score(plan, clean, manifest)


if __name__ == '__main__':
    unittest.main()
