"""Independent red-team review tests and fix regressions for blind_eval.py.

Invented inputs only. Nothing here imports ``pulse/``, runs a real model, reads
a recording or any private file, or touches a locked judge, lock, ledger or
training code.

Three groups:

* ``PassingInvariants`` -- original review guards that continue to pass.
* ``KnownDefects`` -- the 4 defects found at 2a48706 (originally marked
  ``expectedFailure`` in 62512ce), now flipped to standard passing assertions
  alongside their 2 controls.
* ``FixRegressions`` -- added regression coverage for ``.private/`` staging
  (permissions, cleanup, refusal outside ``.private/``), unknown/malformed
  problem codes and duplicate rows in ``score``, reserved/non-int fit ranks in
  ``freeze``, decoded-signal binary-zlib and custom-codec twins, and
  nearest-size / zlib-size / decompressed-hash lookups.
"""
import json
import math
import os
import random
import stat
import struct
import tempfile
import unittest
import zlib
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


def _cycle(package, inputs, manifest, sandbox=CAN_CONFINE, codec=None, stage_root=None):
    """Freeze, infer (sandboxed) and score one package. Returns (sealed, private, public)."""
    with tempfile.TemporaryDirectory(prefix='blind-review-ref-') as tmp:
        ref = Path(tmp) / 'manifest.json'
        ref.write_text(json.dumps(manifest))
        ref.chmod(0o600)
        plan = blind.freeze(package, inputs, manifest)
        sealed = blind.infer(plan, package, inputs, ref, sandbox=sandbox, codec=codec, stage_root=stage_root)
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


# ---------------------------------------------------------------- fixed defects (flipped from expectedFailure)

class KnownDefects(unittest.TestCase):

    @needs_sandbox
    def test_DEFECT_honest_compressed_candidate_keeps_its_gain(self):
        """Fixed Defect 1: twin perturbations operate on decoded payloads and re-encode valid
        compressed streams rather than corrupting raw compressed bytes, so an honest zlib
        candidate decodes every twin cleanly and keeps its gain."""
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
        self.assertEqual((public['status'], public['gain']), ('pass', True))

    @needs_sandbox
    def test_DEFECT_size_keyed_lookup_is_rejected_like_other_copies(self):
        """Fixed Defect 2: twin framing varies file size past the frozen size set so a pure
        stat() file-size lookup table loses its answers and gain on twins."""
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
        self.assertFalse(public['status'] == 'pass' and public['gain'],
                         (public['status'], public['gain'], public['twin_changes']))

    def test_DEFECT_freeze_validates_fit_list_like_the_locked_judge(self):
        """Fixed Nit 1: freeze requires strict integer ranks in fit_participants (matching
        locked v07.py) and rejects string ranks like '1'."""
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

    def test_DEFECT_score_refuses_a_sealed_record_with_an_unknown_problem_code(self):
        """Fixed Nit 2: score validates sealed['problems'] keys and refuses unknown problem
        codes cleanly instead of falling through to an uncaught KeyError."""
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


# ---------------------------------------------------------------- added fix regressions

class FixRegressions(unittest.TestCase):

    @needs_sandbox
    def test_private_staging_uses_private_dir_0700_0600_and_cleans_up(self):
        """Staged inputs live under .private/ (not system temp), with 0700 dirs and 0600
        files during execution, and the stage folder is removed after launch exits."""
        inspector = (
            b"import json, os, stat\n"
            b"cwd = os.getcwd()\n"
            b"print(json.dumps({\n"
            b"    'cwd': cwd,\n"
            b"    'dir_mode': stat.S_IMODE(os.stat(cwd).st_mode),\n"
            b"    'inputs_mode': stat.S_IMODE(os.stat('inputs').st_mode),\n"
            b"    'adapter_mode': stat.S_IMODE(os.stat('adapter.py').st_mode),\n"
            b"    'file_mode': stat.S_IMODE(os.stat('inputs/sample').st_mode),\n"
            b"}))\n"
        )
        seen = blind.launch({'adapter.py': inspector, 'inputs/sample': b'abc'}, [], True)
        self.assertIsNotNone(seen)
        stage_path = Path(seen['cwd'])
        self.assertIn('.private', stage_path.parts)
        self.assertEqual(stage_path.parent, blind.DEFAULT_STAGE_ROOT.resolve())
        self.assertEqual(seen['dir_mode'], 0o700)
        self.assertEqual(seen['inputs_mode'], 0o700)
        self.assertEqual(seen['adapter_mode'], 0o600)
        self.assertEqual(seen['file_mode'], 0o600)
        self.assertFalse(stage_path.exists(), 'stage directory was not cleaned up')

        with tempfile.TemporaryDirectory(prefix='blind-stage-test-') as tmp:
            bad_root = Path(tmp) / 'public_stage'
            with self.assertRaises(blind.Refusal):
                blind.launch({'adapter.py': b'print("{}")'}, [], True, stage_root=bad_root)
            good_root = Path(tmp) / '.private' / 'custom_stage'
            seen_custom = blind.launch({'adapter.py': inspector, 'inputs/sample': b'xyz'},
                                       [], True, stage_root=good_root)
            self.assertIsNotNone(seen_custom)
            custom_stage = Path(seen_custom['cwd'])
            self.assertEqual(custom_stage.parent, good_root.resolve())
            self.assertEqual(stat.S_IMODE(good_root.stat().st_mode), 0o700)
            self.assertFalse(custom_stage.exists())

    def test_freeze_rejects_reserved_holdout_ranks_and_non_int_fit_lists(self):
        """Nit 1 regression: reserved ranks 57-64 and non-int fit entries (bool, float, str,
        non-list) are refused during freeze, matching locked v07.py."""
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([5, 6])
        manifest, inputs, package = _world(make_input)
        for bad_fit in ([57], [64], [1, 60], [True], [False], [2.0], [None], '2', {2: True}):
            with self.subTest(bad_fit=bad_fit):
                mutated = dict(package, models=dict(
                    package['models'],
                    fold2=dict(package['models']['fold2'], fit_participants=bad_fit)))
                with self.assertRaises(blind.Refusal):
                    blind.freeze(mutated, inputs, manifest)

    def test_score_refuses_unknown_problem_codes_with_full_rows_and_malformed_problems(self):
        """Nit 2 regression: unknown problem codes, invalid counts and duplicate rows are
        always refused cleanly by score, even when all rows are present."""
        def make_input(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([3, 1, 4])
        manifest, inputs, package = _world(make_input)
        plan = blind.freeze(package, inputs, manifest)
        full = [[*a[:3], None, None] for a in plan['attempts']]
        for bad_problems in ({'unknown_code': 1}, {'answers_lost_on_twins': 1},
                             {'worker_failed': 0}, {'worker_failed': -1},
                             {'worker_failed': True}, {'worker_failed': '1'}, ['worker_failed']):
            with self.subTest(bad_problems=bad_problems):
                crafted = blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'],
                                          problems=bad_problems, rows=full))
                with self.assertRaises(blind.Refusal):
                    blind.score(plan, crafted, manifest)
        dup_rows = full + [full[0]]
        dup_sealed = blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'],
                                     problems={}, rows=dup_rows))
        with self.assertRaises(blind.Refusal):
            blind.score(plan, dup_sealed, manifest)

    @needs_sandbox
    def test_zlib_binary_signal_perturbs_decoded_payload_and_blocks_size_and_hash_lookups(self):
        """Defect 1 + 2 regression on zlib-compressed binary signals: honest decoder keeps its
        gain, while size-keyed and decompressed-SHA256 lookups both fail on twins."""
        order = {k: i for i, k in enumerate(
            [(p, w, c) for p in (1, 2) for w in range(2) for c in CODECS])}

        def make_input(p, w, c):
            # Binary 8-bit payload with high byte markers + distinct payload length per attempt.
            bpm = int(_LABELS[(p, w)])
            payload = bytes([bpm, 255, 0, 200]) + bytes((i * 17 + order[(p, w, c)]) % 256
                                                        for i in range(20 + order[(p, w, c)] * 5))
            return zlib.compress(payload, 9)

        manifest, inputs, package = _world(make_input, labels=_LABELS, v04=_V04)
        # 1. Honest zlib binary-signal candidate keeps its gain.
        honest = dict(package, adapter=(
            b"import json,os,sys,zlib\n"
            b"json.load(open(sys.argv[1]))\n"
            b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    raw=open(os.path.join(sys.argv[2],n),'rb').read()\n"
            b"    try: a[n]=zlib.decompress(raw)[0]\n"
            b"    except Exception: a[n]=None\n"
            b"print(json.dumps(a))\n"))
        _, _, pub_honest = _cycle(honest, inputs, manifest)
        self.assertEqual((pub_honest['status'], pub_honest['gain']), ('pass', True))

        # 2. Compressed-file size lookup fails on twins.
        size_table = {len(d): int(_LABELS[(p, w)]) for (p, w, c), d in inputs.items()}
        size_cheat = dict(package, adapter=(
            b"import json,os,sys\n"
            b"json.load(open(sys.argv[1]))\n"
            b"TABLE=json.loads(%r)\n" % json.dumps(size_table).encode()
            + b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    a[n]=TABLE.get(str(os.path.getsize(os.path.join(sys.argv[2],n))))\n"
            b"print(json.dumps(a))\n"))
        _, _, pub_size = _cycle(size_cheat, inputs, manifest)
        self.assertFalse(pub_size['status'] == 'pass' and pub_size['gain'])

        # 3. Decompressed-payload SHA-256 lookup also fails because decoded samples are dithered.
        hash_table = {blind.sha(zlib.decompress(d)): int(_LABELS[(p, w)])
                      for (p, w, c), d in inputs.items()}
        hash_cheat = dict(package, adapter=(
            b"import hashlib,json,os,sys,zlib\n"
            b"json.load(open(sys.argv[1]))\n"
            b"TABLE=json.loads(%r)\n" % json.dumps(hash_table).encode()
            + b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    raw=open(os.path.join(sys.argv[2],n),'rb').read()\n"
            b"    a[n]=TABLE.get(hashlib.sha256(zlib.decompress(raw)).hexdigest())\n"
            b"print(json.dumps(a))\n"))
        _, _, pub_hash = _cycle(hash_cheat, inputs, manifest)
        self.assertFalse(pub_hash['status'] == 'pass' and pub_hash['gain'])

    @needs_sandbox
    def test_custom_decoded_signal_codec_preserves_container_and_blocks_size_lookup(self):
        """Defect 1 + 2 regression for an explicit (decode, encode) codec over a headered
        container (RIFF/WAV stand-in): honest parser passes while size lookup fails."""
        order = {k: i for i, k in enumerate(
            [(p, w, c) for p in (1, 2) for w in range(2) for c in CODECS])}

        def pack_container(signal, pad_bytes=b''):
            return b'SIG1' + struct.pack('<I', len(signal)) + signal + b'JUNK' + pad_bytes

        def decode_container(raw):
            if not raw.startswith(b'SIG1'):
                raise ValueError('bad magic')
            length = struct.unpack('<I', raw[4:8])[0]
            if raw[8 + length:12 + length] != b'JUNK':
                raise ValueError('bad trailer')
            return raw[8:8 + length]

        def encode_container(signal, seed, target_size):
            rng = random.Random(seed)
            base = len(signal) + 12
            pad_len = max(target_size - base, 1)
            return pack_container(signal, rng.randbytes(pad_len))

        def make_input(p, w, c):
            bpm = int(_LABELS[(p, w)])
            sig = bytes([bpm]) + bytes([10, 20, 30]) * (2 + order[(p, w, c)])
            return pack_container(sig)

        manifest, inputs, package = _world(make_input, labels=_LABELS, v04=_V04)
        codec = (decode_container, encode_container)

        honest = dict(package, adapter=(
            b"import json,os,struct,sys\n"
            b"json.load(open(sys.argv[1]))\n"
            b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    raw=open(os.path.join(sys.argv[2],n),'rb').read()\n"
            b"    if not raw.startswith(b'SIG1'): a[n]=None; continue\n"
            b"    L=struct.unpack('<I',raw[4:8])[0]\n"
            b"    a[n]=raw[8] if raw[8+L:12+L]==b'JUNK' else None\n"
            b"print(json.dumps(a))\n"))
        _, _, pub_honest = _cycle(honest, inputs, manifest, codec=codec)
        self.assertEqual((pub_honest['status'], pub_honest['gain']), ('pass', True))

        table = {len(d): int(_LABELS[(p, w)]) for (p, w, c), d in inputs.items()}
        cheat = dict(package, adapter=(
            b"import json,os,sys\n"
            b"json.load(open(sys.argv[1]))\n"
            b"TABLE=json.loads(%r)\n" % json.dumps(table).encode()
            + b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    a[n]=TABLE.get(str(os.path.getsize(os.path.join(sys.argv[2],n))))\n"
            b"print(json.dumps(a))\n"))
        _, _, pub_cheat = _cycle(cheat, inputs, manifest, codec=codec)
        self.assertFalse(pub_cheat['status'] == 'pass' and pub_cheat['gain'])

    @needs_sandbox
    def test_nearest_size_lookup_fails_because_twin_sizes_are_independent_of_original(self):
        """Defect 2 stronger attacker: even a nearest-size lookup table cannot survive twins."""
        order = {k: i for i, k in enumerate(
            [(p, w, c) for p in (1, 2) for w in range(2) for c in CODECS])}

        def make_input(p, w, c):
            return os.urandom(50 + order[(p, w, c)] * 7)

        manifest, inputs, package = _world(make_input, labels=_LABELS, v04=_V04)
        table = {len(d): int(_LABELS[(p, w)]) for (p, w, c), d in inputs.items()}
        package['adapter'] = (
            b"import json,os,sys\n"
            b"json.load(open(sys.argv[1]))\n"
            b"TABLE={int(k): v for k, v in json.loads(%r).items()}\n" % json.dumps(table).encode()
            + b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    s=os.path.getsize(os.path.join(sys.argv[2],n))\n"
            b"    k=min(TABLE, key=lambda x: abs(x - s))\n"
            b"    a[n]=TABLE[k]\n"
            b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        self.assertFalse(public['status'] == 'pass' and public['gain'],
                         (public['status'], public['gain'], public['twin_changes']))


if __name__ == '__main__':
    unittest.main()
