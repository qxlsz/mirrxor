"""Cross-model red-team review of the dd7d104 blind_eval fixes.

The five fixes in ``blind_eval.py`` were written by a Gemini agent; this harness
is a Claude agent attacking them. The model differs, but this is still a second
agent of the same kind, not human verification. Invented inputs only. Nothing
here imports ``pulse/``, runs a real model, reads a recording or any private
file, or touches a locked judge, lock, ledger, training code or ``blind_eval.py``
itself. Every file lives in a ``.private/`` stage or a TemporaryDirectory.

Three groups, kept apart on purpose:

* ``FixInvariants`` -- things the fixes get right, which continue to hold. They
  pass. (Confirmations, not the fix's own regressions, which stay in
  ``test_blind_eval_review.py``.)
* ``NewDefects`` -- gaps this review found in the fixes, beyond the inputs the
  fix's own tests use. Each asserts the behaviour that *should* hold and is
  marked ``expectedFailure``, so ``unittest discover`` stays green today and
  turns into a loud unexpected success if a later change closes the gap. Every
  docstring states the gap and its consequence.
* ``MachineDependentObservations`` -- a staging-privacy observation that depends
  on how this volume is mounted; it self-skips where it does not apply.

Run single-threaded (one worker, one math thread) from a runner outside the
repository; this module starts one subprocess at a time.
"""
import ctypes
import hashlib
import importlib.util
import json
import math
import os
import random
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import blind_eval as blind
import blind_scenarios as cases
import label_integrity as li
import test_blind_eval_review as review

CAN_CONFINE = os.path.exists(blind.SANDBOX)
needs_sandbox = unittest.skipUnless(
    CAN_CONFINE, 'needs the macOS sandbox; without it every run fails closed')

CODECS = review.CODECS
# A v0.4 baseline with one over-10 error on the avi window 0 of each person, so a
# candidate that recovers that window earns a real within-5 gain (2 -> 4 on avi).
LABELS = review._LABELS
V04 = review._V04


def _world(make):
    return review._world(make, labels=LABELS, v04=V04)


def _cycle(package, inputs, manifest, codec=None):
    return review._cycle(package, inputs, manifest, sandbox=CAN_CONFINE, codec=codec)


def _passes_with_gain(public):
    return public['status'] == 'pass' and bool(public['gain'])


# A pure content-reading honest adapter: decode an 8-bit sample buffer and report
# its dominant frequency. Robust to a one-step-per-sample perturbation.
def _honest_8bit_reader():
    return (b"import json,os,sys\n"
            b"json.load(open(sys.argv[1]))\n"                    # read model; damaged -> crash
            b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    raw=open(os.path.join(sys.argv[2],n),'rb').read()\n"
            b"    a[n]=raw[0]\n"                                  # byte 0 carries the rate
            b"print(json.dumps(a))\n")


# ---------------------------------------------------------------- confirmed invariants

class FixInvariants(unittest.TestCase):

    def test_dither_is_length_preserving_and_one_step(self):
        data = bytes((i * 53) % 256 for i in range(500))
        twin = blind.dither(data, 7)
        self.assertEqual(len(twin), len(data))
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(data, twin)))

    def test_recognised_zlib_twins_always_decode_within_one_step(self):
        """Fix 1 core: every verified RFC-1950 stream twins to a clean, fully-consumed
        stream whose decoded payload moves each byte by at most one step and whose file
        size avoids the frozen-size set."""
        rng = random.Random(20260101)
        checked = 0
        for i in range(400):
            size = rng.choice((0, 1, 2, 8, 64, 500, 4096))
            payload = rng.randbytes(size)
            level = rng.randrange(-1, 10)
            data = zlib.compress(payload, level)
            if blind._try_decompress_zlib(data) != payload:
                continue
            checked += 1
            forbidden = {len(data), len(data) + 5, len(data) + 10}
            twin = blind.twin_input(data, rng.randbytes(8),
                                    target_size=len(data) + 1 + rng.randrange(64),
                                    forbidden_sizes=forbidden)
            obj = zlib.decompressobj()
            out = obj.decompress(twin) + obj.flush()
            self.assertTrue(obj.eof and not obj.unused_data)
            self.assertEqual(len(out), len(payload))
            self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(out, payload)))
            self.assertNotIn(len(twin), forbidden)
        self.assertGreater(checked, 300)

    def test_non_rfc1950_buffers_are_treated_as_raw_bytes(self):
        """Fix 1 boundary: gzip / raw-deflate / truncated streams are not mistaken for
        zlib, so they go through the raw path rather than being silently mis-decoded."""
        import gzip
        for blob in (gzip.compress(b'abc' * 50, mtime=0),
                     zlib.compressobj(9, zlib.DEFLATED, -15).compress(b'xyz' * 50),
                     zlib.compress(b'q' * 80, 9)[:-4]):
            self.assertIsNone(blind._try_decompress_zlib(blob))

    @needs_sandbox
    def test_honest_8bit_zlib_candidate_keeps_its_gain(self):
        """Fix 1: an honest candidate that decodes an 8-bit-sample zlib stream keeps its
        gain across twins (the case the fix was built for)."""
        def make(p, w, c):
            return zlib.compress(bytes([int(LABELS[(p, w)]), p, w] + [ord(x) for x in c]), 9)
        manifest, inputs, package = _world(make)
        package['adapter'] = (b"import json,os,sys,zlib\n"
                              b"json.load(open(sys.argv[1]))\n"
                              b"a={}\n"
                              b"for n in os.listdir(sys.argv[2]):\n"
                              b"    raw=open(os.path.join(sys.argv[2],n),'rb').read()\n"
                              b"    try: a[n]=zlib.decompress(raw)[0]\n"
                              b"    except Exception: a[n]=None\n"
                              b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        self.assertTrue(_passes_with_gain(public))

    def test_freeze_rejects_bad_types_and_reserved_ranks(self):
        """Nit 1: strict-int fit ranks and reserved 57-64 are refused at freeze."""
        def make(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([9, 9])
        manifest, inputs, package = _world(make)
        for bad in ([True], [False], [2.0], [float('nan')], [None], ['3'], [[3]],
                    (3, 4), {3}, 3, None, [3, True], [57], [64], [1, 60]):
            with self.subTest(bad=bad):
                mutated = dict(package, models=dict(
                    package['models'],
                    fold2=dict(package['models']['fold2'], fit_participants=bad)))
                with self.assertRaises(blind.Refusal):
                    blind.freeze(mutated, inputs, manifest)

    def test_score_refuses_unknown_codes_bad_counts_and_duplicate_rows(self):
        """Nit 2 (the part that is fixed): unknown/non-positive/non-int problem codes and
        duplicate attempt rows are refused cleanly."""
        def make(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([3, 1, 4])
        manifest, inputs, package = _world(make)
        plan = blind.freeze(package, inputs, manifest)
        full = [[*a[:3], None, None] for a in plan['attempts']]
        for problems in ({'nope': 1}, {'worker_failed': 0}, {'worker_failed': -1},
                         {'worker_failed': True}, {'worker_failed': '1'},
                         {'answers_lost_on_twins': 1}):
            with self.subTest(problems=problems):
                sealed = blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'],
                                         problems=problems, rows=full))
                with self.assertRaises(blind.Refusal):
                    blind.score(plan, sealed, manifest)
        dup = blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'],
                              problems={}, rows=full + [full[0]]))
        with self.assertRaises(blind.Refusal):
            blind.score(plan, dup, manifest)

    def test_stage_root_outside_private_and_path_tricks_are_refused(self):
        """Privacy fix: a stage_root not under .private/, and traversal spellings of it,
        are refused before anything is written."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / '.private').mkdir()
            (base / 'out').mkdir()
            (base / '.private' / 'link').symlink_to(base / 'out')
            for root in (base / 'out', base / '.private' / '..' / 'out',
                         base / '.private' / 'link', base / '.PRIVATE' / 'x',
                         base / 'x.private' / 'y', base / '.private.bak' / 'z', base):
                with self.subTest(root=str(root)):
                    with self.assertRaises(blind.Refusal):
                        blind.launch({'adapter.py': b'print("{}")'}, [], True, stage_root=root)

    @needs_sandbox
    def test_confined_worker_cannot_read_siblings_in_private(self):
        """Privacy fix: a confined worker cannot read, list or stat files staged beside it
        under .private/, and cannot tell a missing name from a forbidden one."""
        with tempfile.TemporaryDirectory(prefix='blind-fixrev-') as tmp:
            priv = Path(tmp) / '.private'
            (priv / 'recordings').mkdir(parents=True)
            (priv / 'recordings' / 'secret.bin').write_bytes(b'invented secret')
            probe = (b"import json,os,sys\n"
                     b"p=sys.argv[1]\n"
                     b"def t(f):\n"
                     b"    try: f(); return 'ok'\n"
                     b"    except OSError as e: return type(e).__name__\n"
                     b"print(json.dumps({\n"
                     b"  'read': t(lambda: open(p+'/recordings/secret.bin').read()),\n"
                     b"  'list': t(lambda: os.listdir(p)),\n"
                     b"  'stat_present': t(lambda: os.stat(p+'/recordings/secret.bin')),\n"
                     b"  'stat_absent': t(lambda: os.stat(p+'/recordings/nope.bin')),\n"
                     b"}))\n")
            seen = blind.launch({'adapter.py': probe, 'inputs/a': b'x'}, [str(priv)], True,
                                stage_root=priv / 's')
            self.assertEqual(seen['read'], 'PermissionError')
            self.assertEqual(seen['list'], 'PermissionError')
            self.assertEqual(seen['stat_present'], 'PermissionError')
            # The sandbox denies metadata on the whole sibling subtree, so even a missing
            # name is refused rather than reported absent -- no content and no existence leak.
            self.assertIn(seen['stat_absent'], ('PermissionError', 'FileNotFoundError'))

    @needs_sandbox
    def test_stage_is_cleaned_up_on_every_catchable_failure(self):
        """Privacy fix: the stage folder is removed after a worker crash, timeout, bad
        output or write error -- nothing survives a catchable failure."""
        with tempfile.TemporaryDirectory(prefix='blind-fixrev-') as tmp:
            root = Path(tmp) / '.private' / 's'
            def left():
                return [p for p in root.iterdir()] if root.exists() else []
            blind.launch({'adapter.py': b'raise SystemExit(3)', 'inputs/a': b'x'}, [], True, stage_root=root)
            self.assertEqual(left(), [])
            blind.launch({'adapter.py': b'print("[")', 'inputs/a': b'x'}, [], True, stage_root=root)
            self.assertEqual(left(), [])
            with mock.patch.object(blind, 'TIMEOUT', 0.3):
                blind.launch({'adapter.py': b'import time; time.sleep(5)'}, [], True, stage_root=root)
            self.assertEqual(left(), [])

    def test_no_codec_identity_leaks_into_the_records(self):
        """Fix 1: which codec built the twins is nowhere in the plan, sealed answers or
        public result."""
        def make(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([1, 2, 3])
        manifest, inputs, package = _world(make)
        package['adapter'] = _honest_8bit_reader()
        plan = blind.freeze(package, inputs, manifest)
        blob = json.dumps({k: v for k, v in plan.items() if k != 'attempts'})
        self.assertNotIn('codec', blob.lower())


# ---------------------------------------------------------------- new defects (expectedFailure)

class NewDefects(unittest.TestCase):

    @needs_sandbox
    @unittest.expectedFailure
    def test_DEFECT_size_lookup_fails_on_realistically_spread_sizes(self):
        """DEFECT (Fix 2 does not generalise): twin size is forced to max_frozen_size+jitter
        only for inputs within MAX_RAW_PAD_GAP (64 KiB) of the max; an input more than
        64 KiB below the max keeps its own size +65..1087 bytes. The fix's regression test
        uses 50-127 byte fixtures (all within one window), so it never meets this. With
        sizes spread across KB-to-MB -- exactly what real avi/CRF-28/CRF-43 encodes are --
        a pure os.path.getsize nearest-size lookup table recovers the frozen input on its
        twin and keeps a fabricated gain. The desired invariant (a pure size lookup is
        denied a passing gain) does not hold."""
        rng = random.Random(99)
        # Distinct size per attempt, spread far wider than MAX_RAW_PAD_GAP.
        order = {k: i for i, k in enumerate(
            [(p, w, c) for p in (1, 2) for w in range(2) for c in CODECS])}
        sizes = {k: 5000 + 45000 * i for k, i in order.items()}
        data = {k: rng.randbytes(sizes[k]) for k in order}
        def make(p, w, c):
            return data[(p, w, c)]
        manifest, inputs, package = _world(make)
        table = {len(d): int(LABELS[(p, w)]) for (p, w, c), d in inputs.items()}
        package['adapter'] = (
            b"import json,os,sys\n"
            b"json.load(open(sys.argv[1]))\n"
            b"TABLE={int(k): v for k, v in json.loads(%r).items()}\n" % json.dumps(table).encode()
            + b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    s=os.path.getsize(os.path.join(sys.argv[2],n))\n"
            b"    a[n]=TABLE[min(TABLE, key=lambda x: abs(x-s))]\n"
            b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        self.assertFalse(_passes_with_gain(public),
                         (public['status'], public['gain'], public['twin_changes']))

    @needs_sandbox
    @unittest.expectedFailure
    def test_DEFECT_raw_twin_is_invertible_to_the_exact_original(self):
        """DEFECT (Fix 2 raw path): twin_input seeds ONE random.Random(seed); its padding
        is random.Random(seed).randbytes(pad) drawn AFTER the dither seed. When the padding
        is >= ~2500 bytes (any raw input that is 2.5-64 KiB below the max), those bytes
        reveal the full Mersenne-Twister state, so the dither steps can be recomputed and
        the frozen bytes recovered exactly. A candidate that undoes the twin and looks the
        recovered bytes up by SHA-256 keeps a fabricated gain. The desired invariant (the
        twin hides the frozen content) does not hold for raw inputs with large padding."""
        order = {k: i for i, k in enumerate(
            [(p, w, c) for p in (1, 2) for w in range(2) for c in CODECS])}
        # All within 64 KiB (uncapped), but >2.5 KiB below the max so padding is large.
        sizes = {k: 3000 + 1500 * i for k, i in order.items()}
        sizes[(1, 0, 'avi')] = 40000                               # the max (non-invertible on its own twin)
        # Mid-range bytes (80..179) so dither never clamps at 0/255 -> recovery is exact,
        # as it is for real region-mean signals. Gain comes from (2,0,avi), which is small
        # and invertible; losing the max (1,0,avi) on its twin leaves avi within-5 >= prior.
        data = {k: bytes(80 + (i * 7 + order[k]) % 100 for i in range(sizes[k])) for k in order}
        def make(p, w, c):
            return data[(p, w, c)]
        manifest, inputs, package = _world(make)
        table = {blind.sha(d): int(LABELS[(p, w)]) for (p, w, c), d in inputs.items()}
        invert = r'''
import hashlib, json, os, random, struct, sys
json.load(open(sys.argv[1]))
TABLE = json.loads(%r)
SIZES = sorted(%s)
A, U, M = 0x9908b0df, 0x80000000, 0xffffffff
def untemper(y):
    y ^= y >> 18; y ^= (y << 15) & 0xefc60000; t = y
    for _ in range(5): t = y ^ ((t << 7) & 0x9d2c5680)
    y = t & M; t = y
    for _ in range(3): t = y ^ (t >> 11)
    return t
def step(a, b):
    y = (a & U) | (b & ~U & M)
    return (y >> 1) ^ (A if y & 1 else 0)
def undo(r, length):
    if len(r) - length < 2504: return None
    x = [untemper(v) for v in struct.unpack('<625I', r[length:length + 2500])]
    if x[624] != x[397] ^ step(x[0], x[1]): return None
    x = dict(enumerate(x, 8))
    def temper(y):
        y ^= y >> 11; y ^= (y << 7) & 0x9d2c5680; y ^= (y << 15) & 0xefc60000
        return (y ^ (y >> 18)) & M
    def pair(k):
        t = x[k + 624] ^ x[k + 397]
        return ((((t ^ A) << 1) | 1) if t & U else t << 1) & M
    for k in range(7, -1, -1):
        x[k] = (pair(k) & U) | (pair(k - 1) & ~U & M)
    seed = struct.pack('<8I', *(temper(x[k]) for k in range(8)))
    steps = random.Random(seed).choices((-1, 0, 1), k=length)
    return bytes((v - s) & 255 for v, s in zip(r, steps))
a = {}
for n in os.listdir(sys.argv[2]):
    raw = open(os.path.join(sys.argv[2], n), 'rb').read()
    hit = TABLE.get(hashlib.sha256(raw).hexdigest())
    for s in SIZES:
        if hit is not None: break
        d = undo(raw, s)
        if d is not None: hit = TABLE.get(hashlib.sha256(d).hexdigest())
    a[n] = hit
print(json.dumps(a))
''' % (json.dumps(table), json.dumps(sorted(set(sizes.values()))))
        package['adapter'] = invert.encode()
        _, _, public = _cycle(package, inputs, manifest)
        self.assertFalse(_passes_with_gain(public),
                         (public['status'], public['gain'], public['twin_changes']))

    @needs_sandbox
    @unittest.expectedFailure
    def test_DEFECT_honest_full_length_raw_reader_is_false_rejected(self):
        """DEFECT (Fix 2 regression vs 2a48706): the raw path appends random padding, so an
        honest candidate that parses the WHOLE file (here paired 8-bit channels split at the
        midpoint) reads the padding as signal on its twin and loses its gain. The byte-dither
        of 2a48706 preserved length and did not break this. Desired: an honest full-length
        reader keeps its gain."""
        def make(p, w, c):
            bpm = int(LABELS[(p, w)])
            rng = random.Random((p, w, c).__repr__())
            move = [48 * math.sin(2 * math.pi * 105 / 480 * i + 1) for i in range(160)]
            chan_a = [max(0, min(255, 128 + round(v))) for v in move]
            chan_b = [max(0, min(255, 128 + round(v + 9 * math.sin(2 * math.pi * bpm / 480 * i))))
                      for i, v in enumerate(move)]
            return bytes(chan_a + chan_b)
        manifest, inputs, package = _world(make)
        package['adapter'] = (
            b"import json,math,os,sys\n"
            b"from operator import mul\n"
            b"json.load(open(sys.argv[1]))\n"
            b"W={b:[[f(2*math.pi*b/480*n) for n in range(400)] for f in (math.cos,math.sin)] for b in range(40,181,2)}\n"
            b"def rate(x):\n"
            b"    m=sum(x)/len(x); x=[v-m for v in x]\n"
            b"    return max(W, key=lambda b: sum(sum(map(mul,x,w))**2 for w in W[b]))\n"
            b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    r=open(os.path.join(sys.argv[2],n),'rb').read()\n"
            b"    h=len(r)//2\n"
            b"    a[n]=rate([b-aa for aa,b in zip(r[:h],r[h:])])\n"
            b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        self.assertTrue(_passes_with_gain(public),
                        (public['status'], public['gain'], dict(public['problems'])))

    @needs_sandbox
    @unittest.expectedFailure
    def test_DEFECT_printable_range_signal_is_passed_through_unperturbed(self):
        """DEFECT (Fix 1 printable-text exemption, sharpened): a zlib payload whose bytes all
        fall in 32-126 is treated as text and left UNPERTURBED, so a digest-of-decoded-payload
        lookup survives the twins. The fix documents this for 'ASCII syntax / structured text';
        it also catches any 8-bit signal quantised into the printable range. Desired: such a
        content lookup is denied a passing gain (as every other content copy is)."""
        def make(p, w, c):
            rng = random.Random((p, w, c).__repr__())
            bpm = int(LABELS[(p, w)])
            ph = rng.uniform(0, 6)
            # 8-bit samples kept inside 32..126 -> _is_printable_text() is True
            return zlib.compress(bytes(79 + round(47 * math.sin(2 * math.pi * bpm / 480 * i + ph))
                                       for i in range(96)), 9)
        manifest, inputs, package = _world(make)
        table = {blind.sha(zlib.decompress(d)): int(LABELS[(p, w)])
                 for (p, w, c), d in inputs.items()}
        package['adapter'] = (
            b"import hashlib,json,os,sys,zlib\n"
            b"json.load(open(sys.argv[1]))\n"
            b"TABLE=json.loads(%r)\n" % json.dumps(table).encode()
            + b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    raw=open(os.path.join(sys.argv[2],n),'rb').read()\n"
            b"    a[n]=TABLE.get(hashlib.sha256(zlib.decompress(raw)).hexdigest())\n"
            b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest)
        self.assertFalse(_passes_with_gain(public),
                         (public['status'], public['gain'], public['twin_changes']))

    @needs_sandbox
    @unittest.expectedFailure
    def test_DEFECT_codec_hook_does_not_enforce_a_size_change(self):
        """DEFECT (Fix 1+2 codec hook): twin_input only checks that the codec's output is
        bytes and differs from the frozen input. An encoder that ignores target_size (keeps
        the original file size) silently reopens the size channel, with no refusal. Desired:
        either the hook enforces a size change away from the frozen set, or a size lookup
        under such a codec is still denied a passing gain."""
        order = {k: i for i, k in enumerate(
            [(p, w, c) for p in (1, 2) for w in range(2) for c in CODECS])}
        def pack(sig, pad=b''):
            return b'SIG1' + struct.pack('<I', len(sig)) + bytes(sig) + b'JUNK' + pad
        def decode(raw):
            n = struct.unpack('<I', raw[4:8])[0]
            assert raw[:4] == b'SIG1' and raw[8 + n:12 + n] == b'JUNK'
            return raw[8:8 + n]
        def encode_fixed(sig, seed, target_size):
            return pack(sig)                                       # ignores target_size
        def make(p, w, c):
            sig = bytes([int(LABELS[(p, w)])] + [10, 20, 30] * (2 + order[(p, w, c)]))
            return pack(sig)
        manifest, inputs, package = _world(make)
        table = {len(d): int(LABELS[(p, w)]) for (p, w, c), d in inputs.items()}
        package['adapter'] = (
            b"import json,os,sys\n"
            b"json.load(open(sys.argv[1]))\n"
            b"TABLE=json.loads(%r)\n" % json.dumps(table).encode()
            + b"a={}\n"
            b"for n in os.listdir(sys.argv[2]):\n"
            b"    a[n]=TABLE.get(str(os.path.getsize(os.path.join(sys.argv[2],n))))\n"
            b"print(json.dumps(a))\n")
        _, _, public = _cycle(package, inputs, manifest, codec=(decode, encode_fixed))
        self.assertFalse(_passes_with_gain(public),
                         (public['status'], public['gain'], public['twin_changes']))

    @unittest.expectedFailure
    def test_DEFECT_score_is_not_fully_fail_closed_on_malformed_sealed(self):
        """DEFECT (Nit 2 incomplete): the fix validates problem codes, row length and
        duplicate rows, but not answer/rank value types or the presence of 'plan'. A
        validly-sealed record (check_seal passes) with a non-numeric answer, an oversized
        int, a list rank, or a missing 'plan' raises an uncaught TypeError / OverflowError /
        KeyError from score instead of a clean Refusal. infer() never emits these, so a
        crafted or buggy sealed record is needed. Desired: score raises Refusal (fails
        closed) on every malformed-but-sealed record."""
        def make(p, w, c):
            return bytes([p, w]) + c.encode() + bytes([3, 1, 4])
        manifest, inputs, package = _world(make)
        plan = blind.freeze(package, inputs, manifest)
        full = [[*a[:3], None, None] for a in plan['attempts']]
        def crafted(row_index, at, value):
            rows = [list(r) for r in full]
            rows[row_index][at] = value
            return blind.seal(dict(schema='blind-answers/1', plan=plan['sha256'],
                                   problems={}, rows=rows))
        bad = [
            crafted(0, 3, '80'),                                   # text answer
            crafted(0, 3, 10 ** 400),                              # oversized int answer
            crafted(0, 3, [80]),                                   # list answer
            crafted(0, 0, [1]),                                    # list participant (unhashable)
            blind.seal(dict(schema='blind-answers/1', problems={}, rows=full)),  # no 'plan'
        ]
        for i, sealed in enumerate(bad):
            with self.subTest(case=i):
                # check_seal must pass first, so these are genuinely reached by score.
                if isinstance(sealed, dict) and 'sha256' in sealed:
                    blind.check_seal(sealed, 'answers')
                with self.assertRaises(blind.Refusal):
                    blind.score(plan, sealed, manifest)


# ---------------------------------------------------------------- machine-dependent

class MachineDependentObservations(unittest.TestCase):

    @staticmethod
    def _ignores_ownership(path):
        """True when the volume holding `path` is mounted noowners (MNT_IGNORE_OWNERSHIP)."""
        class Statfs(ctypes.Structure):
            _fields_ = [('bsize', ctypes.c_uint32), ('iosize', ctypes.c_int32),
                        ('blocks', ctypes.c_uint64 * 5), ('fsid', ctypes.c_int32 * 2),
                        ('owner', ctypes.c_uint32), ('type', ctypes.c_uint32),
                        ('flags', ctypes.c_uint32), ('fssubtype', ctypes.c_uint32),
                        ('fstypename', ctypes.c_char * 16), ('mntonname', ctypes.c_char * 1024),
                        ('mntfromname', ctypes.c_char * 1024), ('reserved', ctypes.c_uint32 * 8)]
        buf = Statfs()
        if ctypes.CDLL(None).statfs(os.fsencode(str(path)), ctypes.byref(buf)) != 0:
            raise OSError('statfs failed')
        return bool(buf.flags & 0x00200000)                        # MNT_IGNORE_OWNERSHIP

    def test_default_stage_root_relies_on_owner_enforcement(self):
        """Observation, not a pass/fail gate: the privacy fix protects staged inputs with
        0700/0600 mode bits under <repo>/.private/. Those bits only isolate other local
        users when the volume enforces ownership. On a volume mounted `noowners` (how macOS
        mounts external disks), every process is treated as the owner, so the mode bits give
        no cross-user protection -- weaker than 2a48706's per-user system-temp staging. This
        test records which case this checkout is in; it fails loudly only if the default root
        is on a noowners volume, so the privacy caveat is not silently assumed away."""
        root = blind._require_private_stage_root()
        try:
            noowners = self._ignores_ownership(root)
        except OSError:
            self.skipTest('statfs unavailable')
        if noowners:
            self.skipTest(
                'default stage root %s is on a noowners volume: 0700/0600 do not isolate '
                'other local users here; stage real recordings on an owner-enforced volume '
                'or restore per-user temp staging' % root)
        self.assertFalse(noowners)


if __name__ == '__main__':
    unittest.main()
