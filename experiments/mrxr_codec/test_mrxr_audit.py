"""Attack tests for the MRXR v1 audit. Plan: AUDIT_PLAN.md. Results: AUDIT_REPORT.md.

Run from the repository root, one process and one thread:

    python3 -m unittest experiments/mrxr_codec/test_mrxr_audit.py

By default, the test of a finding passes while the defect shows up as the report describes it.
With MRXR_AUDIT_GATE=1 the same test demands the safe behaviour. That is the gate for a fix.
MRXR_AUDIT_TARGET=<folder> tests another copy of mrxr.py, mrxr.mjs and ephemeral_store.py.

Test names start with the row of the plan they belong to.
Everything these tests overwrite or delete was created by them in a fresh temporary folder.
"""

from __future__ import annotations

import contextlib
import copy
import errno
import gc
import hashlib
import inspect
import io
import itertools
import json
import os
from pathlib import Path
import random
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
from unittest import mock
import warnings
import zlib

HERE = Path(__file__).resolve().parent
TARGET = Path(os.environ.get("MRXR_AUDIT_TARGET") or HERE).resolve()
GATE = os.environ.get("MRXR_AUDIT_GATE") == "1"
FUZZ_BATCHES = int(os.environ.get("MRXR_AUDIT_FUZZ_BATCHES", "5"))  # 20 = the full count of the plan
sys.path.insert(0, str(TARGET))

import ephemeral_store as es  # noqa: E402
import mrxr  # noqa: E402

CLEAN_ERRORS = (es.EphemeralStoreError, mrxr.MrxrError)
CAN_REFUSE_VOLUMES = "allow_ignored_ownership" in inspect.signature(es.EphemeralStagingStore).parameters  # see Rig
OPEN_FINDINGS = []
DAY = 86_400
MIB = 1 << 20


def tearDownModule() -> None:
    if OPEN_FINDINGS:
        order = {"High": 0, "Medium": 1, "Low": 2}
        print("\nDefects reproduced:", file=sys.stderr)
        for severity, row, seen in sorted(OPEN_FINDINGS, key=lambda f: (order[f[0]], f[1])):
            print(f"  {severity:<6} {row:<5} {seen}", file=sys.stderr)


class Audit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="mrxr-audit-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def finding(self, row: str, severity: str, safe: bool, seen: str) -> None:
        """Record a defect that is there, or, as a gate, demand that it is gone."""
        if not GATE:
            self.assertFalse(safe, f"{row} does not show up here: {seen}")
            OPEN_FINDINGS.append((severity, row, seen))
        elif severity != "Low":
            self.assertTrue(safe, f"{row} ({severity}) is open: {seen}")
        elif not safe:
            self.skipTest(f"{row} (Low, does not block) is open: {seen}")


def outcome(call, *args, **kwargs):
    """("ok", value), ("refused", the module's own error) or ("crash", any other error)."""
    try:
        return "ok", call(*args, **kwargs)
    except CLEAN_ERRORS as exc:
        return "refused", exc
    except Exception as exc:
        return "crash", exc


# ---------------------------------------------------------------- building clips

RECTS = ((29163, 17039, 7209, 5570), (25100, 32440, 4915, 6881), (35520, 32440, 4915, 6881), (5243, 6554, 5243, 13107))


def telemetry(frames: int, rects=RECTS, pts=None):
    times = pts or [round(i * 1_000_000 / 30) for i in range(frames)]
    return [mrxr.TelemetryFrame(t, rects, (950, 950, 950), 2, 3, 0, 0) for t in times]


def clip(fill: int = 120, frames: int = 1, interval: int = 60, profile: int = 2, **kwargs) -> bytes:
    size = frames * mrxr.PROFILES[profile].bytes_per_frame
    return mrxr.encode_mrxr(telemetry(frames, **kwargs), bytes([fill]) * size, profile=profile, keyframe_interval=interval)


def header(profile=2, flags=1, interval=60, frames=1, fps=30_000, chunks=1) -> bytes:
    body = struct.pack("<4sBBBBIII", b"MRXR", 1, profile, flags, interval, frames, fps, chunks)
    return body + struct.pack("<I", zlib.crc32(body))


def chunk(payload: bytes, frames: int, crc: int, index=0, reserved=0, length=None) -> bytes:
    return struct.pack("<IHHII", index, frames, reserved, len(payload) if length is None else length, crc) + payload


def split(blob: bytes):
    """The 24-byte header and the chunks as [index, frames, reserved, length, crc, payload]."""
    pos, chunks = 24, []
    while pos < len(blob):
        fields = struct.unpack_from("<IHHII", blob, pos)
        chunks.append([*fields, blob[pos + 16 : pos + 16 + fields[3]]])
        pos += 16 + fields[3]
    return blob[:24], chunks


def join(head: bytes, chunks) -> bytes:
    return head + b"".join(
        struct.pack("<IHHII", c[0] & 0xFFFFFFFF, c[1] & 0xFFFF, c[2] & 0xFFFF, c[3] & 0xFFFFFFFF, c[4] & 0xFFFFFFFF) + c[5]
        for c in chunks
    )


def reseal(head: bytes) -> bytes:
    return head[:20] + struct.pack("<I", zlib.crc32(head[:20]))


def verdict(blob: bytes) -> str:
    """"OK <hash of everything decoded>", the error code, or "CRASH <type>"."""
    try:
        clip_ = mrxr.decode_mrxr(blob)
    except mrxr.MrxrError as exc:
        return exc.code
    except Exception as exc:
        return "CRASH " + type(exc).__name__
    h = clip_.header
    digest = hashlib.sha256(
        struct.pack("<BBBIII", h.profile, h.flags, h.keyframe_interval, h.frame_count, h.nominal_fps_milli, h.chunk_count)
    )
    for frame in clip_.telemetry:
        flat = [v for rect in frame.roi_rects_norm for v in rect]
        digest.update(struct.pack(
            "<I16H3HHHBB", frame.pts_us, *flat, *frame.skin_frac_milli, frame.clip_frac_milli,
            frame.motion_px_deci, frame.ae_step_flag, frame.awb_step_flag))
    digest.update(clip_.pixels)
    return "OK " + digest.hexdigest()[:24]


NODE = shutil.which("node")
NODE_VERDICTS = """
import fs from 'node:fs'; import { createHash } from 'node:crypto'; import { pathToFileURL } from 'node:url';
const m = await import(pathToFileURL(process.argv[1])); const buf = fs.readFileSync(process.argv[2]); const out = [];
const ok = (h) => 'OK ' + h.digest('hex').slice(0, 24);
const code = (e) => e instanceof m.MrxrError ? e.code : 'CRASH ' + e.name;
async function box(b) {
  const d = await m.decodeMrxr(b), h = d.header, s = createHash('sha256'), head = Buffer.alloc(15);
  head[0] = h.profile; head[1] = h.flags; head[2] = h.keyframeInterval;
  head.writeUInt32LE(h.frameCount, 3); head.writeUInt32LE(h.nominalFpsMilli, 7); head.writeUInt32LE(h.chunkCount, 11); s.update(head);
  for (const t of d.telemetry) {
    const r = Buffer.alloc(48); let o = r.writeUInt32LE(t.ptsUs, 0);
    for (const v of [...t.roiRectsNorm.flat(), ...t.skinFracMilli, t.clipFracMilli, t.motionPxDeci]) o = r.writeUInt16LE(v, o);
    r[o] = t.aeStepFlag; r[o + 1] = t.awbStepFlag; s.update(r);
  }
  return ok(s.update(d.pixels));
}
const raw = async (b, n) => ok(createHash('sha256').update(await m.inflateRawBounded(b, n)));
for (let p = 0; p < buf.length;) {
  const kind = buf[p], len = buf.readUInt32LE(p + 1), n = buf.readUInt32LE(p + 5), b = buf.subarray(p + 9, p + 9 + len); p += 9 + len;
  try { out.push(await (kind ? raw(b, n) : box(b))); } catch (e) { out.push(code(e)); }
  if (out.length % 100 === 0) gc();
}
console.log(JSON.stringify(out));
"""


def node_verdicts(tmp: Path, cases):
    """Verdicts of mrxr.mjs in Node's default path, for containers (0) and raw deflate streams (1)."""
    corpus = tmp / "corpus.bin"
    with open(corpus, "wb") as fh:
        for kind, blob, expected in cases:
            fh.write(struct.pack("<BII", kind, len(blob), expected) + blob)
    done = subprocess.run(
        [NODE, "--single-threaded", "--expose-gc", "--input-type=module", "-e", NODE_VERDICTS, str(TARGET / "mrxr.mjs"), str(corpus)],
        capture_output=True, text=True, timeout=120, check=True,
        env={**os.environ, "UV_THREADPOOL_SIZE": "1"})
    corpus.unlink()
    return json.loads(done.stdout)


# ---------------------------------------------------------------- container

class Container(Audit):
    def test_c1_bombs_are_stopped_early(self) -> None:
        squeeze, zeros = zlib.compressobj(9, zlib.DEFLATED, -15), bytes(MIB)
        packed = b"".join(squeeze.compress(zeros) for _ in range(256)) + squeeze.flush()
        bomb = header(profile=1, frames=60) + chunk(packed, 60, 0)
        self.assertGreater(256 * MIB / len(packed), 1000)
        unit = 1 if sys.platform == "darwin" else 1024
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
        self.assertEqual(verdict(bomb), "DECOMPRESSION_BOMB")
        self.assertLess(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit - before, 32 * MIB)

    @unittest.skipUnless(NODE, "needs Node")
    def test_c2_c3_cuts_flips_and_extreme_numbers(self) -> None:
        base = clip(frames=3, interval=2)
        good, cases = verdict(base), []
        cases += [("cut", base[:n], False) for n in range(len(base))]
        cases += [("grown", base + b"\0", False)]
        for bit in range(len(base) * 8):
            flipped = bytearray(base)
            flipped[bit // 8] ^= 1 << (bit % 8)
            cases.append(("flip", bytes(flipped), None))
        edges = [0, 1, 2, 3, 30, 31, 59, 60, 61, 255, 1800, 1801, 14_999, 15_000, 60_000, 60_001, 2**31, 2**32 - 1]
        for name, offset, width in (("profile", 5, 1), ("flags", 6, 1), ("interval", 7, 1), ("frames", 8, 4), ("fps", 12, 4), ("chunks", 16, 4)):
            for value in edges:
                if value < 1 << (8 * width):
                    head = bytearray(base[:24])
                    head[offset : offset + width] = value.to_bytes(width, "little")
                    # What the README allows for this file, written down independently of the decoders.
                    allowed = {"profile": value == 2, "flags": value & 1 == 1 and value < 16, "interval": value == 2,
                               "frames": value == 3, "fps": 15_000 <= value <= 60_000, "chunks": value == 2}[name]
                    cases.append((name, reseal(bytes(head)) + base[24:], allowed))
        for field in range(5):
            for value in edges:
                head, chunks = split(base)
                original = chunks[1][field]
                chunks[1][field] = value
                cases.append(("chunk field", join(head, chunks), value & (0xFFFF if field in (1, 2) else 0xFFFFFFFF) == original))
        mine = [verdict(blob) for _, blob, _ in cases]
        theirs = node_verdicts(self.tmp, [(0, blob, 0) for _, blob, _ in cases])
        unnoticed = 0
        for (kind, _, allowed), py, js in zip(cases, mine, theirs):
            self.assertEqual(py.startswith("OK"), js.startswith("OK"), (kind, py, js))
            self.assertNotIn("CRASH", py + js)
            if allowed is not None:
                self.assertEqual(py.startswith("OK"), allowed, (kind, py))
            elif py.startswith("OK"):
                self.assertEqual((py, js), (good, good))
                unnoticed += 1
        # Only the unused bits after the last deflate symbol of the two chunks can flip unnoticed.
        self.assertLessEqual(unnoticed, 14)

    @unittest.skipUnless(NODE, "needs Node")
    def test_c4_bytes_after_the_deflate_end(self) -> None:
        head, chunks = split(clip())
        chunks[0][5] += b"....ftypisom....moov....user@example.com"
        chunks[0][3] = len(chunks[0][5])
        blob = join(head, chunks)
        self.assertEqual(verdict(blob), "CORRUPT_DEFLATE")
        node = node_verdicts(self.tmp, [(0, blob, 0)])[0]
        self.finding("C4", "High", not node.startswith("OK"), "Node accepts foreign bytes inside a chunk, Python rejects the file")

    def test_c5_bytes_hidden_between_deflate_blocks(self) -> None:
        # An empty stored block has five padding bits that no decoder looks at.
        secret = b"full-face.mp4"
        bits = "".join(f"{byte:08b}" for byte in secret)
        blocks = [int(bits[i : i + 5].ljust(5, "0"), 2) << 3 for i in range(0, len(bits), 5)]
        filler = (mrxr.MAX_MRXR_BYTES - 4096) // 5 - len(blocks)
        head, [(_, frames, _, size, crc, payload)] = split(clip())
        size += 5 * (len(blocks) + filler)
        blob = b"".join([head, struct.pack("<IHHII", 0, frames, 0, size, crc), *(bytes([b]) + b"\0\0\xff\xff" for b in blocks),
                         b"\xf8\0\0\xff\xff" * filler, payload])
        status, _ = outcome(mrxr.validate_mrxr, blob)
        found = "".join(f"{blob[40 + 5 * i] >> 3:05b}" for i in range(len(blocks)))[: len(bits)]
        self.assertEqual(int(found, 2).to_bytes(len(secret), "big"), secret)
        self.finding("C5", "Low", status != "ok", f"a one-frame clip of {len(blob)} bytes carries {(filler + len(blocks)) * 5 // 8} hidden bytes")

    def test_c6_wall_clock_time_fits_into_a_timestamp(self) -> None:
        minutes = 1_798_591_200 // 60
        status, _ = outcome(lambda: mrxr.validate_mrxr(clip(frames=2, pts=[0, minutes])))
        self.finding("C6", "Low", status != "ok", "minutes since 1970 pass as the second frame's time, 30 s after the first")

    def test_c7_scan_cannot_see_the_content(self) -> None:
        words = b"Exif ftyp moov GPSLatitude Apple Chrome User-Agent"
        pixels = words.ljust(mrxr.PROFILES[2].bytes_per_frame, b"\x78")
        blob = mrxr.encode_mrxr(telemetry(1), pixels, profile=2)
        self.assertEqual(len(mrxr.scan_forbidden_metadata(mrxr.decode_mrxr(blob).pixels)), 7)
        self.finding("C7", "Low", bool(mrxr.scan_forbidden_metadata(blob)), "seven forbidden words in the content, none reported")

    def test_c8_full_face_rectangles(self) -> None:
        status, _ = outcome(lambda: mrxr.validate_mrxr(clip(rects=((0, 0, 65535, 65535),) * 4)))
        self.finding("C8a", "Medium", status != "ok", "all four regions may cover the whole frame, encoder and validator accept the clip")

    @unittest.skipUnless(NODE, "needs Node")
    def test_c9_c10_both_decoders_agree_on_mutated_input(self) -> None:
        kinds, tails, mutator = {}, 0, Mutator(seed=11)
        for _ in range(FUZZ_BATCHES):
            cases = mutator.cases(containers=500, streams=1000)
            theirs = node_verdicts(self.tmp, [case[1:] for case in cases])
            for (name, kind, blob, expected), js in zip(cases, theirs):
                py = verdict(blob) if kind == 0 else raw_verdict(blob, expected)
                self.assertNotIn("CRASH", py + js, name)
                if py.startswith("OK") or js.startswith("OK"):
                    if py != js:
                        self.assertTrue(js.startswith("OK") and only_tail_is_wrong(kind, blob, expected), (name, py, js))
                        tails += 1
                    else:
                        kinds[name] = kinds.get(name, 0) + 1
        self.assertGreater(len(kinds), 6, "the corpus must also contain accepted input")
        self.finding("C4", "High", tails == 0, f"{tails} disagreements in {FUZZ_BATCHES * 1500} mutated inputs (row C9), all of this one kind")

    def test_c10_encoder_error_type(self) -> None:
        status, _ = outcome(clip, interval=0)
        self.finding("C10", "Low", status != "crash", "keyframe interval 0 raises ZeroDivisionError")

    def test_c12_memory_for_a_header_alone(self) -> None:
        lonely = header(profile=1, frames=1800, chunks=30)
        peaks = []
        for check in (mrxr.validate_mrxr, mrxr.decode_mrxr):
            tracemalloc.start()
            self.assertEqual(outcome(check, lonely)[0], "refused")
            peaks.append(tracemalloc.get_traced_memory()[1])
            tracemalloc.stop()
        self.assertLess(peaks[0], MIB)
        self.finding("C12", "Low", peaks[1] < MIB, f"a 24-byte file makes decode reserve {peaks[1]} bytes, validate {peaks[0]}")


def raw_verdict(stream: bytes, expected: int) -> str:
    try:
        return "OK " + hashlib.sha256(mrxr.inflate_raw_bounded(stream, expected)).hexdigest()[:24]
    except mrxr.MrxrError as exc:
        return exc.code
    except Exception as exc:
        return "CRASH " + type(exc).__name__


def only_tail_is_wrong(kind: int, blob: bytes, expected: int) -> bool:
    """True if the input becomes valid once the bytes after each deflate end are removed."""
    if kind:
        inflate = zlib.decompressobj(-15)
        out = inflate.decompress(blob, expected + 1)
        return inflate.eof and len(out) == expected and bool(inflate.unused_data)
    head, chunks = split(blob)
    for part in chunks:
        inflate = zlib.decompressobj(-15)
        inflate.decompress(part[5])
        part[5] = part[5][: len(part[5]) - len(inflate.unused_data)]
        part[3] = len(part[5])
    return verdict(join(head, chunks)).startswith("OK")


class Mutator:
    """Seeded damage to valid clips and deflate streams, mostly with matching checksums."""

    EDGES = [0, 1, 2, 29, 30, 31, 59, 60, 61, 1799, 1800, 1801, 14999, 15000, 60000, 60001, 2**31 - 1, 2**31, 2**32 - 1]

    def __init__(self, seed: int) -> None:
        self.rng = rng = random.Random(seed)
        self.bases = []
        for profile, frames, interval in itertools.product((1, 2), (1, 3), (1, 2, 60)):
            size = mrxr.PROFILES[profile].bytes_per_frame
            pixels = bytes(110 + (i * 7 + rng.randrange(3)) % 40 for i in range(size))
            pixels += b"".join(bytes([rng.randrange(256)]) * size for _ in range(frames - 1))
            self.bases.append(mrxr.encode_mrxr(telemetry(frames), pixels, profile=profile, keyframe_interval=interval))

    def noise(self, low: int, high: int) -> bytes:
        return bytes(self.rng.randrange(256) for _ in range(self.rng.randrange(low, high)))

    def squeeze(self, data: bytes) -> bytes:
        rng = self.rng
        strategy = rng.choice([zlib.Z_DEFAULT_STRATEGY, zlib.Z_HUFFMAN_ONLY, zlib.Z_RLE, zlib.Z_FIXED])
        packer = zlib.compressobj(rng.choice([0, 1, 6, 9]), zlib.DEFLATED, -15, rng.choice([1, 8, 9]), strategy)
        cut = rng.randrange(len(data) + 1) if rng.random() < 0.3 else 0
        return packer.compress(data[:cut]) + (packer.flush(zlib.Z_FULL_FLUSH) if cut else b"") + packer.compress(data[cut:]) + packer.flush()

    def container(self):
        rng = self.rng
        head, chunks = split(rng.choice(self.bases))
        part = rng.choice(chunks)
        kind = rng.choice(["head", "field", "payload", "content", "repack", "cut", "insert", "tail", "blocks", "order", "noise", "foreign"])
        if kind == "head":
            damaged = bytearray(head)
            offset = rng.choice([4, 5, 6, 7, 8, 12, 16])
            if offset < 8:
                damaged[offset] = rng.choice([0, 1, 2, 3, 5, 15, 16, 60, 61, 255, rng.randrange(256)])
            else:
                struct.pack_into("<I", damaged, offset, rng.choice(self.EDGES))
            head = reseal(bytes(damaged))
        elif kind == "field":
            slot = rng.randrange(5)
            part[slot] = rng.choice(self.EDGES + [part[slot] + 1, part[slot] - 1, len(part[5]) + rng.randrange(-3, 4)])
        elif kind == "payload":
            damaged = bytearray(part[5])
            damaged[rng.randrange(len(damaged))] ^= 1 << rng.randrange(8)
            part[5] = bytes(damaged)
        elif kind in ("content", "repack"):
            data = bytearray(zlib.decompress(part[5], -15))
            if kind == "content":
                at = rng.randrange(part[1]) * 48 + 2 * rng.randrange(24)
                struct.pack_into("<H", data, at, rng.choice([0, 1, 257, 1000, 1001, 32768, 65535]))
            elif rng.random() < 0.2:
                data = data[:-7] if rng.random() < 0.5 else data + bytes(7)
            part[4], part[5] = zlib.crc32(data), self.squeeze(bytes(data))
            part[3] = len(part[5])
        elif kind == "tail":
            part[5] += self.noise(1, 20)
            part[3] = len(part[5])
        elif kind == "blocks":
            part[5] = b"".join(bytes([rng.randrange(32) << 3]) + b"\0\0\xff\xff" for _ in range(rng.randrange(1, 20))) + part[5]
            part[3] = len(part[5])
        elif kind == "order":
            rng.choice([lambda: rng.shuffle(chunks), lambda: chunks.append(list(part)), lambda: chunks.remove(part)])()
            for index, moved in enumerate(chunks):
                moved[0] = index
        elif kind == "foreign":
            chunks[rng.randrange(len(chunks))] = split(rng.choice(self.bases))[1][0]
        elif kind == "noise":
            return kind, reseal(b"MRXR" + bytes(rng.randrange(256) for _ in range(20))) + self.noise(0, 200)
        blob = join(head, chunks)
        at = rng.randrange(len(blob))
        if kind == "cut":
            blob = blob[:at]
        elif kind == "insert":
            blob = blob[:at] + self.noise(1, 9) + blob[at:]
        return kind, blob

    def stream(self):
        rng = self.rng
        data = bytes(rng.randrange(rng.choice([2, 8, 256])) for _ in range(rng.choice([1, 5, 50, 300, 1500])))
        packed, expected = self.squeeze(data), len(data)
        kind = rng.choice(["stream", "stream flip", "stream cut", "stream tail", "stream length", "stream noise", "stream insert"])
        at = rng.randrange(len(packed))
        if kind == "stream flip":
            packed = packed[:at] + bytes([packed[at] ^ (1 << rng.randrange(8))]) + packed[at + 1 :]
        elif kind == "stream cut":
            packed = packed[:at]
        elif kind == "stream tail":
            packed += self.noise(1, 6)
        elif kind == "stream length":
            expected = max(1, expected + rng.choice([-1, 1, 7]))
        elif kind == "stream noise":
            packed = self.noise(1, 60)
        elif kind == "stream insert":
            packed = packed[:at] + self.noise(1, 2) + packed[at:]
        return kind, packed, expected

    def cases(self, containers: int, streams: int):
        made = [self.container() for _ in range(containers)]
        return [(name, 0, blob, 0) for name, blob in made] + [
            (name, 1, blob, expected) for name, blob, expected in (self.stream() for _ in range(streams))]


# ---------------------------------------------------------------- store and puller

class Clock:
    def __init__(self) -> None:
        self.now = 1_798_591_200.0

    def __call__(self) -> float:
        return self.now


PULLER_KEYS = (hashlib.sha256(b"audit x25519").digest(), hashlib.sha256(b"audit ed25519").digest())


class Rig:
    """One staging folder with a puller and a clock that only the test moves.

    What the gate expects from a fix: a lock on the folder is released by close() or when the store object goes
    away, and refusing volumes without ownership can be switched off with allow_ignored_ownership=True.
    """

    def __init__(self, tmp: Path, **options) -> None:
        self.root, self.clock = tmp / "staging", Clock()
        self.puller = es.OfflinePuller(tmp / "archive", x25519_priv=PULLER_KEYS[0], ed25519_seed=PULLER_KEYS[1], clock=self.clock)
        self.options = {
            "puller_x25519_pub": self.puller.x25519_pub, "puller_ed25519_pub": self.puller.ed25519_pub,
            "audit_salt": b"s" * 32, "clock": self.clock, **options}
        self.store = self.open()

    def open(self, **changes):
        """A store in a second process, while the first one is still running."""
        options = {**self.options, **changes}
        if CAN_REFUSE_VOLUMES:
            options.setdefault("allow_ignored_ownership", True)
        return es.EphemeralStagingStore(self.root, **options)

    def restart(self, **changes):
        """The process ends, and a new one opens the folder."""
        old, self.store = self.store, None
        if hasattr(old, "close"):
            old.close()
        del old
        gc.collect()
        self.store = self.open(**changes)
        return self.store

    def stage(self, person: str = "person-a", data: bytes = None, store=None, iat: float = None) -> str:
        return (store or self.store).stage_clip(
            data or clip(), sub_hash=person, token_iat=self.clock.now if iat is None else iat)["ingestId"]

    def files(self):
        return sorted(p.name for p in (self.root / "clips").iterdir())

    def edit_state(self, change) -> None:
        path = self.root / "state.json"
        state = json.loads(path.read_text())
        change(state)
        path.write_text(json.dumps(state))

    def receipt(self, lease: dict, **changes) -> dict:
        return self.puller.build_signed_receipt(**{
            "ingest_id": lease["ingestId"], "lease_id": lease["leaseId"], "ciphertext_sha256": lease["ciphertextSha256"],
            "plaintext_sha256": lease["plaintextSha256"], **changes})


def leasable(store):
    """IDs of all clips the store still hands out."""
    ids = []
    while True:
        lease = store.lease_next()
        if lease is None:
            return ids
        ids.append(lease["ingestId"])


class Receiver:
    """A compromised receiver: it knows the public keys and tells the puller whatever it likes."""

    def __init__(self, puller, clip_id: str, data: bytes) -> None:
        dek = os.urandom(32)
        self.enc = es.encrypt_envelope_chunks(dek, clip_id, data)
        self.key = es.wrap_dek_x25519(dek, puller.x25519_pub, clip_id)
        self.lease = {"ingestId": clip_id, "leaseId": "0" * 32, "ciphertextSha256": hashlib.sha256(self.enc).hexdigest(),
                      "plaintextSha256": hashlib.sha256(data).hexdigest()}

    def lease_next(self, ingest_id=None):
        return dict(self.lease)

    def pull_clip(self, ingest_id, lease_id):
        return self.key, self.enc, dict(self.lease)

    def ack_delete(self, receipt):
        return {"ok": True}


class KeysAndReceipts(Audit):
    def test_k1_nonces_and_edited_envelopes(self) -> None:
        nonces = set()
        for _ in range(1000):
            blob = es.encrypt_envelope_chunks(b"k" * 32, "a", b"x")
            nonces.update((blob[4:20], blob[57:73]))
        self.assertEqual(len(nonces), 2000)
        with mock.patch.object(es, "ENVELOPE_CHUNK_BYTES", 64):
            plain = bytes(range(200))
            blob = es.encrypt_envelope_chunks(b"k" * 32, "a", plain)
            self.assertEqual(es.decrypt_envelope_chunks(b"k" * 32, "a", blob), plain)
            for at in range(len(blob)):
                self.assertEqual(outcome(es.decrypt_envelope_chunks, b"k" * 32, "a", blob[:at] + bytes([blob[at] ^ 1]) + blob[at + 1 :])[0], "refused")
            records = [blob[i : i + 116] for i in (0, 116, 232)] + [blob[348:408], blob[408:]]
            other = es.encrypt_envelope_chunks(b"k" * 32, "b", plain)
            wrong = [p for p in itertools.permutations(records) if list(p) != records]
            wrong += [records[:i] + records[i + 1 :] for i in range(5)] + [records[:i] + records[i : i + 1] + records[i:] for i in range(5)]
            wrong += [[other[:116]] + records[1:]]
            for parts in wrong:
                self.assertEqual(outcome(es.decrypt_envelope_chunks, b"k" * 32, "a", b"".join(parts))[0], "refused")

    def test_k2_swapped_clips_are_noticed(self) -> None:
        rig = Rig(self.tmp)
        first, second = Receiver(rig.puller, "a" * 32, clip(1)), Receiver(rig.puller, "b" * 32, clip(2))
        first.key, first.enc = second.key, second.enc
        self.assertEqual(outcome(rig.puller.pull_and_ack, first)[0], "refused")
        first.lease = {**second.lease, "ingestId": "a" * 32}
        self.assertEqual(outcome(rig.puller.pull_and_ack, first)[0], "refused")

    def test_k2_clip_assigned_to_another_person(self) -> None:
        rig = Rig(self.tmp)
        cid = rig.stage("person-a")
        rig.edit_state(lambda state: state["clips"][cid].update(subHash="person-b"))
        status, store = outcome(rig.restart)
        safe = status == "refused"
        if not safe:
            store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
            safe = cid not in leasable(store)
        self.finding("K2a", "Medium", safe, "after an edit of state.json, person A's revocation misses person A's clip")

    def test_k2_forged_clip_in_the_staging_folder(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        fake = Receiver(rig.puller, "f" * 32, clip(200))
        (rig.root / "clips" / ("f" * 32 + ".enc")).write_bytes(fake.enc)
        (rig.root / "clips" / ("f" * 32 + ".key")).write_bytes(fake.key)

        def add(state):
            row = dict(next(iter(state["clips"].values())), ingestId="f" * 32)
            row.update({k: fake.lease[k] for k in ("ciphertextSha256", "plaintextSha256")})
            state["clips"]["f" * 32] = row

        rig.edit_state(add)
        status, store = outcome(rig.restart)
        if status == "ok":
            outcome(rig.puller.pull_and_ack, store, "f" * 32)
        archived = [p.read_bytes() for p in rig.puller.archive_dir.iterdir()]
        self.finding("K2b", "Medium", clip(200) not in archived, "a clip made with the public key alone is archived as genuine")

    def test_k3_receipts_only_delete_their_own_clip(self) -> None:
        rig = Rig(self.tmp)
        a, b = rig.stage(data=clip(1)), rig.stage("person-b", clip(2))
        lease_a, lease_b = rig.store.lease_next(a), rig.store.lease_next(b)
        good = rig.receipt(lease_a)
        bad = [dict(good, **{field: lease_b.get(field, "x")}) for field in ("ingestId", "leaseId", "ciphertextSha256", "plaintextSha256", "pullerKeyId")]
        bad += [dict(good, ackedAt=good["ackedAt"] + 1), dict(good, v=3), {k: v for k, v in good.items() if k != "sig"}]
        bad += [rig.receipt(lease_a, lease_id=lease_b["leaseId"]), rig.receipt(lease_b, lease_id=lease_a["leaseId"]),
                rig.receipt(lease_a, ingest_id=a + "|" + lease_a["leaseId"], lease_id="x")]
        # The same signed text with a field boundary moved to the other side of a vertical bar.
        bad += [dict(good, ingestId=a + "|" + good["leaseId"], leaseId=good["ciphertextSha256"], ciphertextSha256=good["plaintextSha256"],
                     plaintextSha256=str(good["ackedAt"]))]
        stranger = copy.copy(rig.puller)
        stranger.puller_key_id = "other"
        bad += [stranger.build_signed_receipt(ingest_id=a, lease_id=lease_a["leaseId"], ciphertext_sha256=lease_a["ciphertextSha256"],
                                              plaintext_sha256=lease_a["plaintextSha256"])]
        for receipt in bad:
            self.assertNotEqual(outcome(rig.store.ack_delete, receipt)[0], "ok")
        self.assertEqual(len(rig.files()), 4)
        # A receipt for an expired lease does not work on the next lease of the same clip.
        rig.clock.now += 121
        fresh = rig.store.lease_next(a)
        self.assertEqual(outcome(rig.store.ack_delete, good)[0], "refused")
        # The right receipt works after a restart, once, and leaves the other clip alone.
        store, right = rig.restart(), rig.receipt(fresh)
        self.assertFalse(store.ack_delete(right)["idempotent"])
        self.assertTrue(store.ack_delete(right)["idempotent"])
        self.assertEqual(rig.files(), [b + ".enc", b + ".key"])

    def test_k4_one_signature_many_spellings(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        receipt = rig.receipt(rig.store.lease_next())
        # 64 bytes fill 86 characters, and the last character has four bits that nobody reads.
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        respelled = dict(receipt, sig=receipt["sig"][:-1] + alphabet[alphabet.index(receipt["sig"][-1]) ^ 1])
        self.assertEqual(es._b64url_decode(respelled["sig"]), es._b64url_decode(receipt["sig"]))
        first, _ = outcome(rig.store.ack_delete, respelled)
        retry, _ = outcome(rig.store.ack_delete, receipt)
        self.finding("K4a", "Low", first != "ok" or retry == "ok", "a respelled signature deletes the clip, and the puller's own retry then gets 410 instead of its confirmation")

    def test_k4_weak_verification_key(self) -> None:
        rig = Rig(self.tmp)
        neutral = bytes([1]) + bytes(31)  # the neutral point: every message has a valid signature without a private key
        status, store = outcome(rig.restart, puller_ed25519_pub=neutral)
        if status == "ok":
            cid = rig.stage(store=store)
            forged = rig.receipt(store.lease_next(cid))
            forged["sig"] = es._b64url_encode(neutral + bytes(32))
            status, _ = outcome(store.ack_delete, forged)
        self.finding("K4b", "Medium", status != "ok", "the store starts with a small-order key, and a forged receipt deletes a clip")

    def test_k4_malformed_receipts_fail_cleanly(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        receipt = rig.receipt(rig.store.lease_next())
        broken = [{"ackedAt": value} for value in ("soon", None, [], float("inf"), float("nan"))] + [{"ingestId": "\ud800"}]
        crashes = {type(result).__name__ for status, result in (outcome(rig.store.ack_delete, {**receipt, **change}) for change in broken) if status == "crash"}
        self.assertEqual(len(rig.files()), 2)
        self.finding("K4c", "Low", not crashes, f"unsigned input raises {', '.join(sorted(crashes))} before the signature check")

    def test_k5_no_key_or_clip_in_files_or_output(self) -> None:
        drawn, real, data = [], es.secrets.token_bytes, clip(77)
        output = io.StringIO()
        with mock.patch.object(es.secrets, "token_bytes", lambda n: drawn.append(real(n)) or drawn[-1]):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                rig = Rig(self.tmp)
                rig.stage(data=data)
                lease = rig.store.lease_next()
                rig.store.pull_clip(lease["ingestId"], lease["leaseId"])
                on_disk = b"".join(p.read_bytes() for p in rig.root.rglob("*") if p.is_file())
        self.assertEqual(output.getvalue(), "")
        secrets_ = [value for value in drawn if len(value) == 32]
        self.assertGreaterEqual(len(secrets_), 2)  # the clip key and the one-time wrapping key
        for value in secrets_:
            self.assertNotIn(value, on_disk)
            self.assertNotIn(value.hex().encode(), on_disk)
        self.assertNotIn(data[:16], on_disk)
        self.assertFalse([p.name for p in rig.root.rglob("*") if p.name.endswith(".part")])

    def test_k5_copies_from_before_the_deletion(self) -> None:
        rig = Rig(self.tmp)
        cid = rig.stage(data=clip(77))
        key, enc = ((rig.root / "clips" / f"{cid}.{ext}").read_bytes() for ext in ("key", "enc"))
        rig.puller.pull_and_ack(rig.store)
        self.assertEqual((rig.files(), rig.store.get_clip_state(cid)["state"]), ([], "NUKED"))
        status, plain = outcome(lambda: es.decrypt_envelope_chunks(es.unwrap_dek_x25519(key, PULLER_KEYS[0], cid), cid, enc))
        self.finding("K5b", "Medium", (status, plain) != ("ok", clip(77)), "a copy of .key and .enc still opens after the clip was crypto-shredded")


class FilesAndLinks(Audit):
    def outside(self, name: str) -> Path:
        folder = self.tmp / "outside"
        folder.mkdir(exist_ok=True)
        (folder / name).write_bytes(b"belongs to someone else")
        return folder / name

    def untouched(self, path: Path) -> bool:
        return path.exists() and path.read_bytes() == b"belongs to someone else"

    def test_f1_paths_as_ids_in_the_api(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        victim, lease = self.outside("private.key"), rig.store.lease_next()
        for name in ("../../outside/private", str(victim)[:-4], "", ".", "a\0b", "x" * 5000):
            self.assertIsNone(rig.store.lease_next(name))
            self.assertEqual(outcome(rig.store.pull_clip, name, lease["leaseId"])[0], "refused")
            self.assertEqual(outcome(rig.store.ack_delete, rig.receipt(lease, ingest_id=name))[0], "refused")
            outcome(rig.store.revoke, sub_hash="person-a", ingest_id=name, revoked_at=rig.clock.now)
        self.assertTrue(self.untouched(victim))
        self.assertEqual(len(rig.files()), 2)

    def test_f1_path_as_id_in_state_json(self) -> None:
        rig = Rig(self.tmp)
        cid, victim = rig.stage(), self.outside("private.key")
        rig.edit_state(lambda state: state["clips"][cid].update(ingestId="../../outside/private"))
        rig.clock.now += 4 * DAY
        status, store = outcome(rig.restart)
        if status == "ok":
            outcome(store.recover_on_startup)
        self.finding("F1b", "High", self.untouched(victim), "an ID with ../ in state.json deletes a .key file outside the folder")

    def test_f1_puller_writes_where_the_receiver_says(self) -> None:
        rig = Rig(self.tmp)
        outcome(rig.puller.pull_and_ack, Receiver(rig.puller, "../escaped", clip()))
        self.finding("F1c", "High", not (self.tmp / "escaped.mrxr").exists(), "a receiver-chosen ID places a file outside the archive")

    def test_f1_puller_replaces_an_archived_clip(self) -> None:
        rig = Rig(self.tmp)
        cid = rig.stage(data=clip(1))
        archived = Path(rig.puller.pull_and_ack(rig.store)["archivePath"])
        outcome(rig.puller.pull_and_ack, Receiver(rig.puller, cid, clip(2)))
        self.finding("F1d", "High", archived.read_bytes() == clip(1), "a repeated ID silently replaces a clip that is already in the archive")

    def test_f2_link_named_like_a_clip(self) -> None:
        rig = Rig(self.tmp)
        victim = self.outside("diary.txt")
        (rig.root / "clips" / "old.enc").symlink_to(victim)
        outcome(rig.store.recover_on_startup)
        self.finding("F2a", "High", self.untouched(victim), "the startup sweep writes zeros through a link into a file elsewhere")

    def test_f2_link_named_like_the_state_file(self) -> None:
        rig = Rig(self.tmp)
        victim = self.outside("notes.txt")
        (rig.root / "state.json.part").symlink_to(victim)
        outcome(rig.stage)
        self.finding("F2b", "High", self.untouched(victim), "saving state.json overwrites the target of a planted state.json.part link")

    def test_f2_clips_folder_with_other_files(self) -> None:
        for row, severity, name, make in (
            ("F2c", "High", "a planted link", lambda clips, home: clips.symlink_to(home)),
            ("F2d", "Medium", "a folder that was there before", lambda clips, home: home.rename(clips)),
        ):
            with self.subTest(name):
                tmp = self.tmp / row
                home, root = tmp / "movies", tmp / "staging"
                home.mkdir(parents=True)
                root.mkdir()
                (home / "family.mov").write_bytes(b"belongs to someone else")
                make(root / "clips", home)
                status, rig = outcome(Rig, tmp)
                if status == "ok":
                    outcome(rig.store.recover_on_startup)
                safe = self.untouched(root / "clips" / "family.mov")
                self.finding(row, severity, safe, f"clips is {name}: the startup sweep destroys files that the store never created")

    def test_f3_one_clip_that_cannot_be_deleted(self) -> None:
        rig = Rig(self.tmp)
        ids = [rig.stage(data=clip(i)) for i in range(3)]
        stuck = rig.root / "clips" / f"{ids[0]}.key"
        stuck.unlink()
        stuck.mkdir()  # stands for any file the service may not remove
        rig.clock.now += 2 * DAY
        results = [outcome(call)[0] for call in (rig.store.sweep_expired, rig.store.list_staged, rig.store.recover_on_startup)]
        left = [name for name in rig.files() if not name.startswith(ids[0])]
        self.finding("F3", "Medium", not left, f"{len(left)} files of other expired clips stay, and every call ends in {set(results)}")


class Expiry(Audit):
    def test_t1_edges(self) -> None:
        rig = Rig(self.tmp)
        cid = rig.stage()
        rig.clock.now += DAY - 1
        rig.store.sweep_expired()
        self.assertEqual(len(rig.files()), 2)
        lease = rig.store.lease_next(cid)
        rig.clock.now += 1
        rig.store.sweep_expired()
        self.assertEqual(len(rig.files()), 2)  # the running lease may finish
        rig.clock.now = lease["leaseExpiresAt"]
        rig.store.sweep_expired()
        self.assertEqual(rig.files(), [])
        rig.stage()
        rig.clock.now += DAY
        rig.restart().recover_on_startup()
        self.assertEqual(rig.files(), [])

    def test_t2_limits_that_are_not_numbers(self) -> None:
        rig = Rig(self.tmp)
        for value in (0, -1, es.MAX_TTL_SEC + 1, float("inf"), float("-inf")):
            self.assertEqual(outcome(rig.restart, ttl_sec=value)[0], "refused")
        status, store = outcome(rig.restart, ttl_sec=float("nan"))
        if status == "ok":
            rig.stage(store=store)
            rig.clock.now += 3650 * DAY
            store.sweep_expired()
        self.finding("T2", "Medium", not rig.files(), "a time limit of NaN is accepted, and the clip is still there after ten years")

    def test_t3_clock_set_back(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        rig.clock.now -= 30 * DAY
        outcome(rig.store.sweep_expired)
        rig.clock.now += 4 * DAY  # four real days later
        status, store = outcome(rig.restart)
        if status == "ok":
            outcome(store.recover_on_startup)
        self.finding("T3a", "Medium", not rig.files(), "after the clock went back 30 days, the clip outlives the 72 h limit unnoticed")

    def test_t3_shorter_limit_after_a_restart(self) -> None:
        rig = Rig(self.tmp, ttl_sec=3 * DAY)
        rig.stage()
        rig.clock.now += 2 * 3600
        rig.restart(ttl_sec=3600).recover_on_startup()
        self.finding("T3b", "Low", not rig.files(), "a shorter limit in the settings does not reach clips that are already staged")

    def test_t4_nobody_calls(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        rig.clock.now += 30 * DAY
        rig.restart()
        self.finding("T4", "Medium", not rig.files(), "a restarted store keeps a clip that expired 29 days ago until someone calls it")


class Revocation(Audit):
    def test_r1_token_times(self) -> None:
        rig = Rig(self.tmp)
        rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
        for age in (600, 1, 0):
            self.assertEqual(outcome(rig.stage, iat=rig.clock.now - age)[0], "refused")
        self.assertEqual(outcome(rig.stage, iat=rig.clock.now + 1)[0], "ok")

    def test_r1_receiver_clock_behind(self) -> None:
        rig = Rig(self.tmp)
        issued = rig.clock.now + 30  # the web server's clock is 30 s ahead of this Mac
        rig.clock.now += 10  # ten seconds later the person revokes, and no time is passed on
        asked, _ = outcome(rig.store.revoke, sub_hash="person-a")  # demanding a time would be a fix as well
        status, _ = outcome(rig.stage, iat=issued)
        self.finding("R1b", "Medium", asked != "ok" or status == "refused", "with a clock 30 s behind, an upload token from before the revocation still works")

    def test_r1_token_time_is_not_a_number(self) -> None:
        rig = Rig(self.tmp)
        rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
        status, _ = outcome(rig.stage, iat=float("nan"))
        self.finding("R1c", "Low", status != "ok", "a token time of NaN passes the revocation check")

    def test_r2_revocation_during_an_upload(self) -> None:
        rig = Rig(self.tmp)
        real = es.validate_mrxr

        def slow_check(data):
            rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)  # another request, while this one is busy
            return real(data)

        with mock.patch.object(es, "validate_mrxr", slow_check):
            outcome(rig.stage)
        self.finding("R2", "High", not leasable(rig.store), "a clip whose upload was running during the revocation is staged and handed out")

    def test_r3_revocation_during_a_pull(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        real = rig.store.pull_clip

        def pull_then_revoke(*args):
            files = real(*args)
            rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
            return files

        with mock.patch.object(rig.store, "pull_clip", pull_then_revoke):
            status, error = outcome(rig.puller.pull_and_ack, rig.store)
        self.assertEqual((status, rig.files()), ("refused", []))
        left = [p.name for p in rig.puller.archive_dir.iterdir()]
        self.finding("R3a", "High", not left, f"the store answers {error.status}, but the plain clip stays in the archive")

    def test_r3_revocation_after_the_pull(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        leases, real = [], rig.store.lease_next
        with mock.patch.object(rig.store, "lease_next", lambda **kwargs: leases.append(real(**kwargs)) or leases[-1]):
            rig.puller.pull_and_ack(rig.store)
        rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
        orders = json.loads((rig.root / "pending_archive_revocations.json").read_text())
        known = json.dumps(leases) + "".join(p.name for p in rig.puller.archive_dir.iterdir())
        named = [v for order in orders for v in order.values() if isinstance(v, str) and v != "*"]
        self.finding("R3b", "High", any(value in known for value in named),
                     "the deletion order names only the person, and nothing the puller holds says whose clip it has")

    def test_r4_someone_elses_clip(self) -> None:
        rig = Rig(self.tmp)
        cid = rig.stage("person-a")
        outcome(rig.store.revoke, sub_hash="person-b", ingest_id=cid, revoked_at=rig.clock.now)
        self.assertEqual(len(rig.files()), 2)
        queue = rig.root / "pending_archive_revocations.json"
        self.finding("R4", "Medium", not queue.exists() or cid not in queue.read_text(), "person B's request queues the deletion of person A's clip")


# ---------------------------------------------------------------- crashes, full disks, two processes

class Stop(BaseException):
    """A killed process. Not an Exception, so none of the store's clean-up code runs."""


class Disk:
    """Stands in for `os` inside ephemeral_store. Stops at the n-th change on disk, or makes chosen calls fail."""

    def __init__(self, stop_at: int = -1, fail=lambda action, path: None) -> None:
        self.changes, self.stop_at, self.fail, self.paths = 0, stop_at, fail, {}

    def __getattr__(self, name):
        return getattr(os, name)

    def change(self, action: str, path) -> None:
        if self.changes == self.stop_at:
            raise Stop
        self.changes += 1
        error = self.fail(action, str(path))
        if error:
            raise OSError(error, os.strerror(error))

    def open(self, path, flags, *mode, **kwargs):
        if flags & os.O_CREAT:
            self.change("open", path)
        fd = os.open(path, flags, *mode, **kwargs)
        self.paths[fd] = path
        return fd

    def write(self, fd, data):
        self.change("write", self.paths[fd])
        return os.write(fd, data)

    def replace(self, source, target):
        self.change("replace", target)
        return os.replace(source, target)

    def unlink(self, path):
        self.change("unlink", path)
        return os.unlink(path)

    def open_file(self, path, *args, **kwargs):
        self.change("overwrite", path)
        return open(path, *args, **kwargs)

    @contextlib.contextmanager
    def installed(self):
        with mock.patch.object(es, "os", self), mock.patch.object(es, "open", self.open_file, create=True):
            yield self


class Crashes(Audit):
    def test_x1_stop_at_every_change_on_disk(self) -> None:
        def setup(rig, name):
            """Everything before the crash. Returns the call that is interrupted."""
            if name == "stage":
                return rig.stage
            first = rig.stage("person-a", clip(1))
            if name == "lease":
                return rig.store.lease_next
            if name == "ack":
                rig.sent = rig.receipt(rig.store.lease_next(first))
                return lambda: rig.store.ack_delete(rig.sent)
            rig.stage("person-a", clip(2))
            rig.stage("person-b", clip(3))
            if name == "revoke":
                return lambda: rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
            rig.clock.now += 2 * DAY
            return rig.store.sweep_expired

        problems, points, revoking = {}, 0, 0
        for name in ("stage", "lease", "ack", "revoke", "sweep"):
            for stop_at in itertools.count():
                tmp = self.tmp / f"{name}-{stop_at}"
                rig, finished = Rig(tmp), False
                call = setup(rig, name)
                with Disk(stop_at).installed():
                    try:
                        call()
                        finished = True
                    except Stop:
                        points += 1
                if finished:
                    break
                store = rig.restart()
                store.recover_on_startup()
                state = json.loads((rig.root / "state.json").read_text()) if (rig.root / "state.json").exists() else {"clips": {}, "revokedSubAt": {}}
                live = {cid: row for cid, row in state["clips"].items() if row["state"] in ("STAGED", "LEASED")}
                files = set(rig.files())
                noted = set()
                if "person-a" in state["revokedSubAt"]:
                    revoking += 1
                    if any(row["subHash"] == "person-a" for row in live.values()):
                        noted.add("revoked clip handed out")
                    if not (rig.root / "pending_archive_revocations.json").exists():
                        noted.add("archive never told")
                if any({f"{cid}.enc", f"{cid}.key"} - files for cid in live):
                    noted.add("listed without its files")
                if name == "ack" and not files:
                    rig.clock.now += 121
                    if outcome(store.ack_delete, rig.sent)[0] == "refused" and store.get_clip_state(rig.sent["ingestId"])["state"] != "NUKED":
                        noted.add("receipt refused although the clip is gone")
                if name == "sweep":
                    self.assertFalse(files)
                es.verify_audit_log(rig.root / "audit.ndjson", now=rig.clock.now)
                for problem in noted:
                    problems.setdefault(problem, []).append(f"{name}:{stop_at}")
                shutil.rmtree(tmp)
        self.assertGreater(points, 50)
        with self.subTest("revocation"):
            hit, untold = problems.get("revoked clip handed out", []), problems.get("archive never told", [])
            self.finding("X1a", "High", not hit + untold, f"of {revoking} crash points after a revocation was recorded, {len(hit)} still hand out the clip "
                         f"and {len(untold)} never tell the archive")
        with self.subTest("listing"):
            hit = problems.get("listed without its files", []) + problems.get("receipt refused although the clip is gone", [])
            self.finding("X1b", "Medium", not hit, f"{len(hit)} times a destroyed clip stays listed as staged, or its receipt is refused")

    def test_x2_state_cannot_be_saved(self) -> None:
        rig = Rig(self.tmp)
        full = Disk(fail=lambda action, path: errno.ENOSPC if "state.json" in path else None)
        with full.installed():
            status, _ = outcome(rig.stage)
        self.assertNotEqual(status, "ok")
        handed_out = leasable(rig.store)
        self.finding("X2a", "Medium", not handed_out and not rig.files(), "an upload that was reported as failed stays staged and is handed to the puller")

    def test_x2_one_failed_log_write(self) -> None:
        rig = Rig(self.tmp)
        failures = iter([errno.ENOSPC])
        flaky = Disk(fail=lambda action, path: next(failures, None) if action == "write" and path.endswith("audit.ndjson") else None)
        with flaky.installed():
            outcome(rig.stage)
            outcome(rig.stage, "person-b", clip(2))
        status, error = outcome(es.verify_audit_log, rig.root / "audit.ndjson")
        self.finding("X2b", "Medium", status == "ok", f"after one failed write every later log line counts as tampering ({getattr(error, 'code', '')})")

    def test_x2_short_write(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()

        class Short(Disk):
            def write(self, fd, data):
                return os.write(fd, data[: max(1, len(data) // 2)] if str(self.paths[fd]).endswith("state.json.part") else data)

        with Short().installed():
            outcome(rig.store.lease_next)
        status, _ = outcome(rig.restart)
        self.finding("X2c", "Low", status == "ok", "a short write is taken for a full one, and the cut state.json stops the next start (injected)")

    def test_x3_damaged_files_stop_the_clean_up(self) -> None:
        for name in ("audit.ndjson", "state.json"):
            with self.subTest(name):
                rig = Rig(self.tmp / name)
                rig.stage()
                path = rig.root / name
                path.write_bytes(path.read_bytes()[:-20])
                rig.clock.now += 30 * DAY
                status, store = outcome(rig.restart)
                if status == "ok":
                    outcome(store.recover_on_startup)
                self.finding("X3", "Medium", not rig.files(), f"with the end of {name} cut off, the store does not start and expired clips stay")

    def test_x4_two_stores_on_one_folder(self) -> None:
        def pair(name):
            rig = Rig(self.tmp / name)
            status, second = outcome(rig.open)
            return rig, second if status == "ok" else None  # None: the second store refused to start, which is safe

        rig, second = pair("revocation")
        rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
        if second:
            rig.stage("person-b", store=second)
            del second
        rig.restart()
        lost = outcome(rig.stage, iat=rig.clock.now - 60)[0] == "ok"
        with self.subTest("revocation"):
            self.finding("X4a", "High", not lost, "the second store's next save erases a revocation, and the old token works again")

        rig, _ = pair("lease")
        cid = rig.stage()
        status, late = outcome(rig.open)
        twice = status == "ok" and bool(rig.store.lease_next(cid)) and bool(late.lease_next(cid))
        with self.subTest("lease"):
            self.finding("X4b", "Medium", not twice, "both stores lease the same clip")

        rig, second = pair("log")
        rig.stage()
        if second:
            rig.stage(store=second)
        with self.subTest("log"):
            self.finding("X4c", "Medium", outcome(es.verify_audit_log, rig.root / "audit.ndjson")[0] == "ok", "normal use by two stores counts as a tampered log")

        rig, second = pair("start")
        rig.stage()
        if second:
            second.recover_on_startup()
        with self.subTest("start"):
            self.finding("X4d", "Medium", len(rig.files()) == 2, "the clean-up of one store destroys a clip that the other has just accepted")


# ---------------------------------------------------------------- audit log, volume, load

class AuditLog(Audit):
    def test_l1_tampering(self) -> None:
        rig = Rig(self.tmp)
        rig.stage()
        rig.puller.pull_and_ack(rig.store)
        path = rig.root / "audit.ndjson"
        original = path.read_text()
        staged, nuked = original.splitlines()

        def rehashed():
            row = json.loads(nuked)
            row.pop("lineHash")
            row["reason"] = "USER_REVOKED"
            row["lineHash"] = es._audit_line_hash(row)
            return staged + "\n" + json.dumps(row) + "\n"

        attacks = {
            "last line removed": staged + "\n",
            "history rewritten and hashed again": rehashed(),
            "text hidden in a doubled key": original.replace('{"event":', '{"event":"Jane Doe, 1980","event":', 1),
            "file deleted": None,
        }
        # A fix needs a place for the last hash outside the log, so the gate uses store.verify_audit() if there is one.
        verify = getattr(rig.store, "verify_audit", lambda: es.verify_audit_log(path))
        self.assertEqual(outcome(verify)[0], "ok")
        missed = []
        for name, text in attacks.items():
            path.write_text(text) if text is not None else path.unlink()
            if outcome(verify)[0] == "ok":
                missed.append(name)
        self.finding("L1", "Medium", not missed, "verify_audit_log reports ok with: " + ", ".join(missed))

    def test_l2_restart_without_a_salt(self) -> None:
        status, rig = outcome(Rig, self.tmp, audit_salt=None)
        if status == "refused":  # demanding a salt would be a fix
            return self.finding("L2", "Medium", True, "")
        rig.stage()
        rig.puller.pull_and_ack(rig.restart())
        self.assertEqual(rig.files(), [])
        status, error = outcome(es.verify_audit_log, rig.root / "audit.ndjson", now=rig.clock.now + 4 * DAY)
        self.finding("L2", "Medium", status == "ok", f"a clip that was deleted on time is reported as overdue ({getattr(error, 'code', '')})")

    def test_l3_personal_data(self) -> None:
        rig = Rig(self.tmp)
        rig.clock.now += 1234.5
        cid = rig.stage()
        rig.puller.pull_and_ack(rig.store)
        rig.store.revoke(sub_hash="person-a", revoked_at=rig.clock.now)
        log = (rig.root / "audit.ndjson").read_text()
        for value in ("person-a", cid, str(int(rig.clock.now))):
            self.assertNotIn(value, log)
        rig.clock.now += 365 * DAY
        rig.restart().recover_on_startup()
        kept = [name for name in ("state.json", "pending_archive_revocations.json") if "person-a" in (rig.root / name).read_text()]
        self.finding("L3", "Low", not kept, f"a year after the revocation the person's hash is still in {' and '.join(kept)}")


class Volume(Audit):
    """A scratch disk image, mounted without admin rights. Every command has a time limit."""

    def run_tool(self, *command) -> str:
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=20, check=True).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            self.skipTest(f"disk images do not work here: {exc}")

    def image(self) -> str:
        if sys.platform != "darwin":
            self.skipTest("needs macOS")
        path = self.tmp / "volume.dmg"
        self.run_tool("hdiutil", "create", "-quiet", "-size", "12m", "-layout", "NONE", "-fs", "HFS+", "-volname", "audit", str(path))
        device = self.run_tool("hdiutil", "attach", "-nomount", str(path)).split()[0]
        self.addCleanup(subprocess.run, ["hdiutil", "detach", "-force", device], capture_output=True, timeout=20)
        (self.tmp / "mnt").mkdir()
        return device

    @contextlib.contextmanager
    def mounted(self, device: str, *options):
        folder = self.tmp / "mnt"
        self.run_tool("mount", "-t", "hfs", "-o", ",".join(("nobrowse", *options)), device, str(folder))
        try:
            yield folder
        finally:
            subprocess.run(["umount", "-f", str(folder)], capture_output=True, timeout=20)

    def test_n1_n2_volume_that_ignores_ownership(self) -> None:
        device = self.image()
        # The top folder belongs to user 4242 and has mode 0700, like a staging folder of another account.
        self.run_tool("/sbin/newfs_hfs", "-U", "4242", "-G", "4242", "-M", "700", "-v", "audit", device.replace("disk", "rdisk"))
        with self.mounted(device, "owners") as folder:
            self.assertEqual(folder.stat().st_uid, 4242)
            self.assertRaises(PermissionError, os.listdir, folder)
            self.assertRaises(PermissionError, (folder / "planted").write_text, "x")
        with self.mounted(device, "noowners") as folder:
            self.assertEqual(folder.stat().st_uid, os.getuid())  # so checking the owner proves nothing
            os.listdir(folder)
            (folder / "planted").symlink_to(self.tmp / "anywhere")
            with warnings.catch_warnings(record=True) as warned:
                warnings.simplefilter("always")
                status, _ = outcome(Rig, folder, **({"allow_ignored_ownership": False} if CAN_REFUSE_VOLUMES else {}))
            self.finding("N1", "High", status == "refused" or bool(warned),
                         "the store starts without a word on a volume where every local account can open its 0700 folder")

    def test_x2_real_full_disk(self) -> None:
        device = self.image()
        kept, torn = [], []
        with self.mounted(device) as folder:
            rigs = [Rig(folder / str(i)) for i in range(8)]
            for i, rig in enumerate(rigs):
                rig.stage("person-b", clip(9))
            fillers = []
            for size in (MIB, 65536, 4096):
                with contextlib.suppress(OSError):  # until the volume is full for this size
                    while True:
                        path = folder / f"fill-{size}-{len(fillers)}"
                        with open(path, "wb", buffering=0) as fh:
                            fh.write(bytes(size))
                        fillers.append((path, size))
            blocks = [path for path, size in fillers if size == 4096]
            for free, rig in enumerate(rigs):  # 0, 1, 2 ... free blocks of 4 KiB
                while shutil.disk_usage(folder).free // 4096 < free and blocks:
                    blocks.pop().unlink()
                status, _ = outcome(rig.stage, "person-a", clip(5))
                held = [r for r in rig.store._state["clips"].values() if r["state"] == "STAGED" and r["subHash"] == "person-a"]
                if status != "ok" and held:
                    kept.append(free)
                if outcome(rig.restart)[0] != "ok":
                    torn.append(free)
        self.assertFalse(torn, "a real full disk did not cut state.json or the log here")
        self.finding("X2a", "Medium", not kept, f"real full disk: with {kept} free blocks the upload fails but the clip stays staged")


class Load(Audit):
    def test_q1_one_person_takes_every_place(self) -> None:
        rig = Rig(self.tmp, max_staged_clips=20)
        for _ in range(20):
            outcome(rig.stage, "person-a")
        status, _ = outcome(rig.stage, "person-b")
        self.finding("Q1a", "Medium", status == "ok", f"clips of {len(clip())} bytes from one person fill all places, others are refused")

    def test_q1_no_look_at_free_space(self) -> None:
        rig = Rig(self.tmp)
        nothing = shutil._ntuple_diskusage(10**9, 10**9, 0)
        stats = os.statvfs_result((4096, 4096, 10**6, 0, 0, 10**6, 0, 0, 0, 255))
        with mock.patch.object(shutil, "disk_usage", return_value=nothing), mock.patch.object(os, "statvfs", return_value=stats):
            status, _ = outcome(rig.stage)
        self.finding("Q1b", "Low", status == "refused", "an upload is accepted with no free disk space left")

    def test_q2_one_clip_that_cannot_be_opened(self) -> None:
        def damaged_key(clips, cid):
            (clips / f"{cid}.key").write_bytes(b"{}")

        def files_gone(clips, cid):  # what a crash during the deletion leaves behind, see X1b
            (clips / f"{cid}.key").unlink()
            (clips / f"{cid}.enc").unlink()

        for name, break_it in (("damaged key file", damaged_key), ("files gone", files_gone)):
            with self.subTest(name):
                rig = Rig(self.tmp / name.replace(" ", "-"))
                broken = rig.stage()
                rig.clock.now += 1
                good = rig.stage("person-b", clip(2))
                break_it(rig.root / "clips", broken)
                for _ in range(20):  # a puller that runs every two minutes
                    outcome(rig.puller.pull_and_ack, rig.store)
                    rig.clock.now += 121
                self.finding("Q2", "Medium", (rig.puller.archive_dir / f"{good}.mrxr").exists(),
                             f"a clip that cannot be opened ({name}) comes first every time, and in 20 runs nobody else's clip is pulled")


if __name__ == "__main__":
    unittest.main()
