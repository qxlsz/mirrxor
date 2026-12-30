"""Cross-language Node.js (mrxr.mjs) <-> Python (mrxr.py) byte-exact parity tests.

Also verifies Python pure-stdlib RFC 7748 X25519 and RFC 8032 Ed25519 against
Node 26 native OpenSSL `node:crypto`. Runs strictly serially with single-threaded
Node (`node --single-threaded`) to stay well under the 150 MiB shared-machine cap.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ephemeral_store import (
    ed25519_keygen,
    ed25519_sign,
    ed25519_verify,
    x25519_keygen,
    x25519_shared,
)
from mrxr import (
    FLAG_AE_LOCKED,
    FLAG_SOURCE_MAC,
    FLAG_SRGB,
    MrxrError,
    PROFILES,
    compute_pos_trace_and_metrics,
    decode_mrxr,
    encode_mrxr,
    scan_forbidden_metadata,
    synthesize_roi_clip,
)


def _run_node(script: str, args: list[str] | None = None) -> dict:
    env = os.environ.copy()
    env.update(
        {
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
        }
    )
    cmd = ["node", "--single-threaded", "--input-type=module", "-e", script, *(args or [])]
    proc = subprocess.run(
        cmd,
        cwd=str(HERE),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Node subprocess failed ({proc.returncode}):\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
    return json.loads(proc.stdout.strip())


class TestCrossLanguageParity(unittest.TestCase):
    def test_js_encode_to_python_decode_60s_profile_a_bit_exact(self) -> None:
        """Forward parity: JS (CompressionStream deflate-raw) -> Python (zlib -15) on full 60s Profile A."""
        with tempfile.TemporaryDirectory() as tmp:
            mrxr_path = Path(tmp) / "js_60s_profile_a.mrxr"
            tel_path = Path(tmp) / "tel.json"
            js_code = """
import fs from 'node:fs';
import crypto from 'node:crypto';
import { encodeMrxr, PROFILES, FLAG_SRGB, FLAG_AE_LOCKED } from './mrxr.mjs';

const [mrxrOut, telOut] = process.argv.slice(1);
const spec = PROFILES[1];
const frameCount = 1800;
const bpf = spec.bytesPerFrame;
const pixels = new Uint8Array(frameCount * bpf);
const telemetry = new Array(frameCount);

let state = 424242;
const rand = () => { state = (1664525 * state + 1013904223) >>> 0; return state / 0x100000000; };
const pool = new Int8Array(65536);
for (let i = 0; i < pool.length; i += 2) {
  const u1 = Math.max(1e-7, rand());
  const u2 = rand();
  const mag = 1.0 * Math.sqrt(-2.0 * Math.log(u1));
  pool[i] = Math.round(mag * Math.cos(2 * Math.PI * u2));
  pool[i + 1] = Math.round(mag * Math.sin(2 * Math.PI * u2));
}

const base = new Uint8Array(bpf);
const tones = [[176, 132, 108], [182, 128, 106], [180, 127, 105], [92, 98, 104]];
let off = 0;
for (let ti = 0; ti < 4; ti++) {
  const n = spec.tiles[ti].pixels;
  for (let c = 0; c < 3; c++) base.fill(tones[ti][c], off + c * n, off + (c + 1) * n);
  off += 3 * n;
}

const rects = [
  [29163, 17039, 7209, 5570],
  [25100, 32440, 4915, 6881],
  [35520, 32440, 4915, 6881],
  [5243, 6554, 5243, 13107],
];

for (let f = 0; f < frameCount; f++) {
  const ptsUs = Math.round((f * 1_000_000) / 30);
  const t = ptsUs / 1_000_000;
  const pulse = Math.sin(2 * Math.PI * (72 / 60) * t);
  const dg = Math.round(1.6 * pulse);
  const dr = Math.round(0.35 * pulse);
  const db = Math.round(0.65 * pulse);
  const fBase = f * bpf;
  let tOff = 0;
  for (let ti = 0; ti < 4; ti++) {
    const n = spec.tiles[ti].pixels;
    const shifts = ti === 3 ? [0, 0, 0] : [dr, dg, db];
    for (let c = 0; c < 3; c++) {
      const p0 = Math.floor(rand() * (pool.length - n));
      const s0 = tOff + c * n;
      for (let i = 0; i < n; i++) {
        let v = base[s0 + i] + shifts[c] + pool[p0 + i];
        if (v < 0) v = 0; else if (v > 255) v = 255;
        pixels[fBase + s0 + i] = v;
      }
    }
    tOff += 3 * n;
  }
  telemetry[f] = {
    ptsUs,
    roiRectsNorm: rects,
    skinFracMilli: [960, 955, 952],
    clipFracMilli: 1,
    motionPxDeci: f % 10,
    aeStepFlag: f === 300 ? 1 : 0,
    awbStepFlag: f === 900 ? 1 : 0,
  };
}

const encoded = await encodeMrxr({
  profile: 1,
  flags: FLAG_SRGB | FLAG_AE_LOCKED,
  keyframeInterval: 60,
  nominalFpsMilli: 30000,
  telemetry,
  pixels,
});
fs.writeFileSync(mrxrOut, encoded);
fs.writeFileSync(telOut, JSON.stringify([telemetry[0], telemetry[300], telemetry[900], telemetry[1799]]));
const pixelsSha256 = crypto.createHash('sha256').update(pixels).digest('hex');
console.log(JSON.stringify({ encodedBytes: encoded.byteLength, pixelsSha256 }));
"""
            js_res = _run_node(js_code, [str(mrxr_path), str(tel_path)])
            mrxr_bytes = mrxr_path.read_bytes()

            # Check G4 budget & G3 zero metadata on JS output
            self.assertLessEqual(len(mrxr_bytes), 10 * 1024 * 1024)
            self.assertEqual(scan_forbidden_metadata(mrxr_bytes), [])

            # Python decodes JS-produced MRXR byte-for-byte
            decoded = decode_mrxr(mrxr_bytes)
            self.assertEqual(decoded.header.profile, 1)
            self.assertEqual(decoded.header.frame_count, 1800)
            self.assertEqual(decoded.header.chunk_count, 30)
            self.assertTrue(decoded.header.ae_locked)
            self.assertFalse(decoded.header.awb_locked)
            self.assertEqual(hashlib.sha256(decoded.pixels).hexdigest(), js_res["pixelsSha256"])

            spot_tel = json.loads(tel_path.read_text(encoding="utf-8"))
            self.assertEqual(decoded.telemetry[0].to_dict(), spot_tel[0])
            self.assertEqual(decoded.telemetry[300].to_dict(), spot_tel[1])
            self.assertEqual(decoded.telemetry[900].to_dict(), spot_tel[2])
            self.assertEqual(decoded.telemetry[1799].to_dict(), spot_tel[3])

            # Verify decoded POS peak BPM matches 72 BPM
            metrics = compute_pos_trace_and_metrics(decoded.pixels, decoded.telemetry, profile=1)
            self.assertLessEqual(abs(metrics["peak_bpm"] - 72.0), 1.0)

    def test_python_encode_to_js_decode_60s_profile_a_and_b_bit_exact(self) -> None:
        """Reverse parity: Python (zlib -15) -> JS (DecompressionStream deflate-raw) on Profile A & B."""
        with tempfile.TemporaryDirectory() as tmp:
            for profile, frame_count, vfr in ((1, 1800, False), (2, 125, True)):
                telemetry, pixels = synthesize_roi_clip(
                    profile=profile,
                    frame_count=frame_count,
                    bpm=84.0,
                    noise_sigma=2.0,
                    vfr_jitter=vfr,
                    seed=300 + profile,
                )
                # Inject edge-case wraparound byte transitions into frames 0..2
                bpf = PROFILES[profile].bytes_per_frame
                for i in range(256):
                    pixels[i] = i
                    pixels[bpf + i] = (255 - i) & 0xFF
                    pixels[2 * bpf + i] = (i ^ 0x80) & 0xFF

                encoded = encode_mrxr(
                    telemetry,
                    pixels,
                    profile=profile,
                    flags=FLAG_SRGB | FLAG_SOURCE_MAC,
                    keyframe_interval=60,
                    nominal_fps_milli=30000,
                )
                mrxr_path = Path(tmp) / f"py_p{profile}.mrxr"
                mrxr_path.write_bytes(encoded)
                expected_sha = hashlib.sha256(pixels).hexdigest()

                js_decode = """
import fs from 'node:fs';
import crypto from 'node:crypto';
import { decodeMrxr } from './mrxr.mjs';

const raw = fs.readFileSync(process.argv[1]);
const dec = await decodeMrxr(raw);
const pixelsSha256 = crypto.createHash('sha256').update(dec.pixels).digest('hex');
console.log(JSON.stringify({
  profile: dec.header.profile,
  sourceClass: dec.header.sourceClass,
  frameCount: dec.header.frameCount,
  chunkCount: dec.header.chunkCount,
  pixelsSha256,
  firstTel: dec.telemetry[0],
  lastTel: dec.telemetry[dec.telemetry.length - 1],
}));
"""
                js_res = _run_node(js_decode, [str(mrxr_path)])
                self.assertEqual(js_res["profile"], profile)
                self.assertEqual(js_res["sourceClass"], "mac")
                self.assertEqual(js_res["frameCount"], frame_count)
                self.assertEqual(js_res["pixelsSha256"], expected_sha)
                self.assertEqual(js_res["firstTel"], telemetry[0].to_dict())
                self.assertEqual(js_res["lastTel"], telemetry[-1].to_dict())

    def test_cross_language_x25519_and_ed25519_parity_with_node_openssl(self) -> None:
        """Verify Python pure-stdlib X25519 & Ed25519 match Node 26 OpenSSL byte-for-byte."""
        py_x_priv, py_x_pub = x25519_keygen()
        py_ed_seed, py_ed_pub = ed25519_keygen()
        msg = b"mirrxor/v2/pull-ack|clip123|lease456|cthash|pthash|1798591200|studio-pull-2026q4"
        py_sig = ed25519_sign(py_ed_seed, msg)

        js_crypto = """
import crypto from 'node:crypto';
const [pyXPubHex, pyEdPubHex, msgHex, pySigHex] = process.argv.slice(1);

// 1. X25519 ECDH against Python public key
const nodeX = crypto.generateKeyPairSync('x25519');
const nodeXPubRaw = nodeX.publicKey.export({ format: 'der', type: 'spki' }).subarray(-32);
const pyXPubSpki = Buffer.concat([
  Buffer.from('302a300506032b656e032100', 'hex'),
  Buffer.from(pyXPubHex, 'hex'),
]);
const pyXPubObj = crypto.createPublicKey({ key: pyXPubSpki, format: 'der', type: 'spki' });
const nodeShared = crypto.diffieHellman({ privateKey: nodeX.privateKey, publicKey: pyXPubObj });

// 2. Verify Python Ed25519 signature in OpenSSL
const pyEdPubSpki = Buffer.concat([
  Buffer.from('302a300506032b6570032100', 'hex'),
  Buffer.from(pyEdPubHex, 'hex'),
]);
const pyEdPubObj = crypto.createPublicKey({ key: pyEdPubSpki, format: 'der', type: 'spki' });
const verifiedPySig = crypto.verify(null, Buffer.from(msgHex, 'hex'), pyEdPubObj, Buffer.from(pySigHex, 'hex'));

// 3. Sign in Node OpenSSL for Python to verify
const nodeEd = crypto.generateKeyPairSync('ed25519');
const nodeEdPubRaw = nodeEd.publicKey.export({ format: 'der', type: 'spki' }).subarray(-32);
const nodeSig = crypto.sign(null, Buffer.from(msgHex, 'hex'), nodeEd.privateKey);

console.log(JSON.stringify({
  nodeXPubHex: nodeXPubRaw.toString('hex'),
  nodeSharedHex: nodeShared.toString('hex'),
  verifiedPySig,
  nodeEdPubHex: nodeEdPubRaw.toString('hex'),
  nodeSigHex: nodeSig.toString('hex'),
}));
"""
        res = _run_node(
            js_crypto,
            [py_x_pub.hex(), py_ed_pub.hex(), msg.hex(), py_sig.hex()],
        )
        self.assertTrue(res["verifiedPySig"], "Node OpenSSL rejected Python Ed25519 signature")
        py_shared = x25519_shared(py_x_priv, bytes.fromhex(res["nodeXPubHex"]))
        self.assertEqual(py_shared.hex(), res["nodeSharedHex"], "X25519 shared secret mismatch vs OpenSSL")
        self.assertTrue(
            ed25519_verify(
                bytes.fromhex(res["nodeEdPubHex"]),
                msg,
                bytes.fromhex(res["nodeSigHex"]),
            ),
            "Python rejected Node OpenSSL Ed25519 signature",
        )

    def test_cross_language_corruption_rejection_parity(self) -> None:
        """Same corrupted MRXR fixtures fail closed in both Python and Node."""
        telemetry, pixels = synthesize_roi_clip(profile=2, frame_count=8, noise_sigma=1.0, seed=19)
        valid = encode_mrxr(telemetry, pixels, profile=2, keyframe_interval=8)

        corruptions = {
            "bad_magic": b"MP4X" + valid[4:],
            "header_crc": valid[:20] + bytes([valid[20] ^ 0xFF]) + valid[21:],
            "trailing_byte": valid + b"\x99",
            "truncated": valid[:-4],
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, blob in corruptions.items():
                with self.assertRaises(MrxrError, msg=f"Python accepted {name}"):
                    decode_mrxr(blob)
                p = Path(tmp) / f"{name}.mrxr"
                p.write_bytes(blob)
                js_res = _run_node(
                    """
import fs from 'node:fs';
import { decodeMrxr, MrxrError } from './mrxr.mjs';
try {
  await decodeMrxr(fs.readFileSync(process.argv[1]));
  console.log(JSON.stringify({ rejected: false }));
} catch (err) {
  console.log(JSON.stringify({ rejected: err instanceof MrxrError, code: err.code || null }));
}
""",
                    [str(p)],
                )
                self.assertTrue(js_res["rejected"], f"JS accepted corrupted fixture {name}")


if __name__ == "__main__":
    unittest.main()
