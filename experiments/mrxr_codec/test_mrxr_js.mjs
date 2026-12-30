import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';

import {
  CHUNK_HEADER_BYTES,
  FLAG_AE_LOCKED,
  FLAG_AWB_LOCKED,
  FLAG_SOURCE_MAC,
  FLAG_SRGB,
  HEADER_BYTES,
  MAX_MRXR_BYTES,
  MrxrError,
  PROFILES,
  TELEMETRY_BYTES,
  crc32,
  decodeMrxr,
  deflateRaw,
  deflateRawWebStream,
  encodeMrxr,
  evaluateRoiHygiene,
  inflateRawWebStreamBounded,
  parseMrxrHeader,
  scanForbiddenMetadata,
  validateMrxr,
  zigzagDecodeByte,
  zigzagEncodeByte,
} from './mrxr.mjs';

const VALID_RECTS = [
  [29163, 17039, 7209, 5570], // forehead
  [25100, 32440, 4915, 6881], // left_cheek
  [35520, 32440, 4915, 6881], // right_cheek
  [5243, 6554, 5243, 13107],  // bg_ref
];

function makeDeterministicPrng(seed) {
  let state = seed >>> 0;
  return () => {
    state = (1664525 * state + 1013904223) >>> 0;
    return state / 0x100000000;
  };
}

function makeSyntheticClip({ profile = 1, frameCount = 1800, bpm = 72, noiseSigma = 2.0, seed = 42 } = {}) {
  const spec = PROFILES[profile];
  const bpf = spec.bytesPerFrame;
  const pixels = new Uint8Array(frameCount * bpf);
  const telemetry = new Array(frameCount);
  const rand = makeDeterministicPrng(seed);

  // Box-Muller Gaussian noise pool (65,536 samples)
  const poolSize = 65536;
  const noisePool = new Int8Array(poolSize);
  for (let i = 0; i < poolSize; i += 2) {
    const u1 = Math.max(1e-7, rand());
    const u2 = rand();
    const mag = noiseSigma * Math.sqrt(-2.0 * Math.log(u1));
    const ang = 2.0 * Math.PI * u2;
    noisePool[i] = Math.max(-127, Math.min(127, Math.round(mag * Math.cos(ang))));
    if (i + 1 < poolSize) {
      noisePool[i + 1] = Math.max(-127, Math.min(127, Math.round(mag * Math.sin(ang))));
    }
  }

  const baseFrame = new Uint8Array(bpf);
  const baselines = {
    forehead: [176, 132, 108],
    left_cheek: [182, 128, 106],
    right_cheek: [180, 127, 105],
    bg_ref: [92, 98, 104],
  };
  let off = 0;
  for (const tile of spec.tiles) {
    const [r0, g0, b0] = baselines[tile.name];
    const n = tile.pixels;
    for (let y = 0; y < tile.height; y++) {
      const fy = (y / Math.max(tile.height - 1, 1)) - 0.5;
      for (let x = 0; x < tile.width; x++) {
        const fx = (x / Math.max(tile.width - 1, 1)) - 0.5;
        const shade = Math.round(12.0 * (0.25 - (fx * fx + fy * fy)));
        const idx = y * tile.width + x;
        baseFrame[off + idx] = Math.max(10, Math.min(245, r0 + shade));
        baseFrame[off + n + idx] = Math.max(10, Math.min(245, g0 + shade));
        baseFrame[off + 2 * n + idx] = Math.max(10, Math.min(245, b0 + shade));
      }
    }
    off += 3 * n;
  }

  const heartHz = bpm / 60.0;
  for (let f = 0; f < frameCount; f++) {
    const ptsUs = Math.round((f * 1_000_000) / 30);
    const t = ptsUs / 1_000_000;
    const pulse = Math.sin(2 * Math.PI * heartHz * t) + 0.25 * Math.sin(4 * Math.PI * heartHz * t + 0.5);
    const drift = 1.5 * Math.sin(2 * Math.PI * 0.22 * t);
    const dr = Math.round(0.35 * pulse + drift);
    const dg = Math.round(1.60 * pulse + drift);
    const db = Math.round(0.65 * pulse + drift);
    const dbg = Math.round(drift);

    const frameBase = f * bpf;
    let tileOff = 0;
    for (const tile of spec.tiles) {
      const n = tile.pixels;
      const shifts = tile.name === 'bg_ref' ? [dbg, dbg, dbg] : [dr, dg, db];
      for (let c = 0; c < 3; c++) {
        const shift = shifts[c];
        const srcStart = tileOff + c * n;
        const dstStart = frameBase + srcStart;
        const p0 = Math.floor(rand() * (poolSize - n));
        for (let i = 0; i < n; i++) {
          let v = baseFrame[srcStart + i] + shift + noisePool[p0 + i];
          if (v < 0) v = 0;
          else if (v > 255) v = 255;
          pixels[dstStart + i] = v;
        }
      }
      tileOff += 3 * n;
    }

    telemetry[f] = {
      ptsUs,
      roiRectsNorm: VALID_RECTS,
      skinFracMilli: [965, 950, 948],
      clipFracMilli: 2,
      motionPxDeci: 3,
      aeStepFlag: 0,
      awbStepFlag: 0,
    };
  }
  return { telemetry, pixels };
}

test('CRC-32 matches standard IEEE 802.3 test vector', () => {
  const bytes = new TextEncoder().encode('123456789');
  assert.equal(crc32(bytes), 0xcbf43926);
});

test('ZigZag temporal delta is an exact bijection across all 65,536 byte transitions', () => {
  for (let prev = 0; prev < 256; prev++) {
    const seen = new Uint8Array(256);
    for (let cur = 0; cur < 256; cur++) {
      const zz = zigzagEncodeByte(cur, prev);
      assert.ok(zz >= 0 && zz <= 255);
      seen[zz] = 1;
      const rec = zigzagDecodeByte(zz, prev);
      assert.equal(rec, cur, `Mismatch for prev=${prev}, cur=${cur}`);
    }
    for (let k = 0; k < 256; k++) {
      assert.equal(seen[k], 1, `Missing ZigZag code ${k} for prev=${prev}`);
    }
  }
});

test('Browser Web Streams CompressionStream/DecompressionStream parity and bomb guard', async () => {
  const sample = new Uint8Array(128 * 1024);
  for (let i = 0; i < sample.byteLength; i++) {
    sample[i] = (i * 31 + (i >>> 8)) & 0xff;
  }
  const compWeb = await deflateRawWebStream(sample);
  const decWeb = await inflateRawWebStreamBounded(compWeb, sample.byteLength);
  assert.equal(Buffer.compare(decWeb, sample), 0);

  // Decompression bomb guard on browser DecompressionStream path
  await assert.rejects(
    () => inflateRawWebStreamBounded(compWeb, 1024),
    (e) => e instanceof MrxrError && e.code === 'DECOMPRESSION_BOMB'
  );
});

test('G1+G3+G4: 60s @ 30fps Profile A & Profile B bit-exact roundtrip, size budget, zero metadata, RAM < 150 MiB', async () => {
  // Area-downsampled webcam ROI tiles (sensor sigma ~2.2 LSB averaged over ~5 px -> tile sigma ~1.0 LSB)
  // must meet stretch targets (Profile A <= 10.0 MiB, Profile B <= 4.5 MiB).
  for (const [profile, maxMiB] of [[1, 10.0], [2, 4.5]]) {
    let clip = makeSyntheticClip({ profile, frameCount: 1800, bpm: 72, noiseSigma: 1.0, seed: 100 + profile });
    const expectedPixelsSha256 = crypto.createHash('sha256').update(clip.pixels).digest('hex');
    const expectedPixelsLen = clip.pixels.byteLength;
    const spotTel = [clip.telemetry[0], clip.telemetry[59], clip.telemetry[60], clip.telemetry[1799]];

    let encoded = await encodeMrxr({
      profile,
      flags: FLAG_SRGB | FLAG_AE_LOCKED | FLAG_AWB_LOCKED,
      keyframeInterval: 60,
      nominalFpsMilli: 30000,
      telemetry: clip.telemetry,
      pixels: clip.pixels,
    });
    // Release raw source clip immediately before decoding so peak RSS mirrors single-clip flow
    clip.pixels.buffer.transfer(0);
    clip = null;

    const mib = encoded.byteLength / (1024 * 1024);
    assert.ok(mib <= maxMiB, `Profile ${profile} (sigma=1.0) size ${mib.toFixed(2)} MiB exceeded ${maxMiB} MiB`);
    assert.deepEqual(scanForbiddenMetadata(encoded), [], 'Serialized MRXR must contain zero metadata tokens');

    if (profile === 2) {
      const summary = await validateMrxr(encoded);
      assert.equal(summary.header.frameCount, 1800);
      assert.equal(summary.header.chunkCount, 30);
    }

    let decoded = await decodeMrxr(encoded);
    encoded.buffer.transfer(0);
    encoded = null;
    assert.equal(decoded.header.profile, profile);
    assert.equal(decoded.header.sourceClass, 'web');
    assert.equal(decoded.header.aeLocked, true);
    assert.equal(decoded.header.awbLocked, true);
    assert.equal(decoded.pixels.byteLength, expectedPixelsLen);

    // Exact bit-for-bit equality (0.00 dB SNR loss)
    const decodedSha256 = crypto.createHash('sha256').update(decoded.pixels).digest('hex');
    assert.equal(decodedSha256, expectedPixelsSha256);
    assert.deepEqual(decoded.telemetry[0], spotTel[0]);
    assert.deepEqual(decoded.telemetry[59], spotTel[1]);
    assert.deepEqual(decoded.telemetry[60], spotTel[2]);
    assert.deepEqual(decoded.telemetry[1799], spotTel[3]);

    const tiles0 = decoded.getFrameTiles(0);
    assert.equal(tiles0.forehead.r.byteLength, PROFILES[profile].tiles[0].pixels);
    assert.equal(tiles0.bg_ref.b.byteLength, PROFILES[profile].tiles[3].pixels);
    decoded.pixels.buffer.transfer(0);
    decoded = null;
  }

  // High-noise low-light stress check (un-averaged tile sigma = 2.0 LSB, 10s = 5 full GOP chunks
  // on Profile A) confirms <= 15.0 MiB/min primary G4 budget without spiking multi-clip V8 RSS.
  let noisyA = makeSyntheticClip({ profile: 1, frameCount: 300, bpm: 72, noiseSigma: 2.0, seed: 199 });
  const noisySha = crypto.createHash('sha256').update(noisyA.pixels).digest('hex');
  const noisyAEnc = await encodeMrxr({
    profile: 1,
    flags: FLAG_SRGB,
    keyframeInterval: 60,
    nominalFpsMilli: 30000,
    telemetry: noisyA.telemetry,
    pixels: noisyA.pixels,
  });
  noisyA.pixels.buffer.transfer(0);
  noisyA = null;
  const noisyAMiBPerMin = (noisyAEnc.byteLength * 6) / (1024 * 1024);
  assert.ok(noisyAMiBPerMin <= 15.0, `Profile 1 (sigma=2.0) rate ${noisyAMiBPerMin.toFixed(2)} MiB/min exceeded 15.0 MiB/min`);
  const noisyADec = await decodeMrxr(noisyAEnc);
  noisyAEnc.buffer.transfer(0);
  assert.equal(crypto.createHash('sha256').update(noisyADec.pixels).digest('hex'), noisySha);
  noisyADec.pixels.buffer.transfer(0);

  const rssMiB = process.memoryUsage().rss / (1024 * 1024);
  assert.ok(rssMiB < 150, `Node RSS ${rssMiB.toFixed(1)} MiB exceeded 150 MiB cap`);
});

test('G1: multi-chunk boundary and Mac sourceClass flag roundtrip bit-identically', async () => {
  const { telemetry, pixels } = makeSyntheticClip({ profile: 2, frameCount: 65, bpm: 96, noiseSigma: 3.0, seed: 7 });
  // Inject extreme wrap-around transitions (0 <-> 255, 128 <-> 0) at frame 1 & frame 61
  const bpf = PROFILES[2].bytesPerFrame;
  for (let i = 0; i < 256; i++) {
    pixels[i] = i;
    pixels[bpf + i] = (255 - i) & 0xff;
    pixels[60 * bpf + i] = (i * 17) & 0xff;
    pixels[61 * bpf + i] = ((i * 17) + 128) & 0xff;
  }

  const encoded = await encodeMrxr({
    profile: 2,
    flags: FLAG_SRGB | FLAG_SOURCE_MAC,
    keyframeInterval: 30,
    nominalFpsMilli: 30000,
    telemetry,
    pixels,
  });
  const decoded = await decodeMrxr(encoded);
  assert.equal(decoded.header.chunkCount, 3);
  assert.equal(decoded.header.sourceClass, 'mac');
  assert.equal(Buffer.compare(decoded.pixels, pixels), 0);
});

test('G2: ROI hygiene gate passes canonical skin tiles and rejects periocular/oral/nasal/eyebrow bleed', () => {
  const { pixels } = makeSyntheticClip({ profile: 2, frameCount: 1, noiseSigma: 1.0, seed: 9 });
  const spec = PROFILES[2];
  const makeTiles = (buf) => {
    const out = {};
    let off = 0;
    for (const tile of spec.tiles) {
      const n = tile.pixels;
      out[tile.name] = {
        width: tile.width,
        height: tile.height,
        r: buf.subarray(off, off + n),
        g: buf.subarray(off + n, off + 2 * n),
        b: buf.subarray(off + 2 * n, off + 3 * n),
      };
      off += 3 * n;
    }
    return out;
  };

  // Canonical boxes + realistic skin pixels -> PASS
  const good = evaluateRoiHygiene({ roiRectsNorm: VALID_RECTS, frameTiles: makeTiles(pixels) });
  assert.equal(good.ok, true, `Expected clean ROI pass, got ${good.reasons}`);

  // Forehead shifted downward into eye band -> REJECT
  const badForehead = [
    [29163, 22000, 7209, 5570],
    VALID_RECTS[1],
    VALID_RECTS[2],
    VALID_RECTS[3],
  ];
  const r1 = evaluateRoiHygiene({ roiRectsNorm: badForehead });
  assert.equal(r1.ok, false);
  assert.ok(r1.reasons.includes('forehead_periocular_bleed'));

  // Cheek shifted into nasal bridge & mouth -> REJECT
  const badCheek = [
    VALID_RECTS[0],
    [29000, 40000, 4915, 6881],
    VALID_RECTS[2],
    VALID_RECTS[3],
  ];
  const r2 = evaluateRoiHygiene({ roiRectsNorm: badCheek });
  assert.equal(r2.ok, false);
  assert.ok(r2.reasons.includes('cheek_nasal_bleed'));
  assert.ok(r2.reasons.includes('cheek_oral_bleed'));

  // Background ref overlapping forehead -> REJECT
  const badBg = [VALID_RECTS[0], VALID_RECTS[1], VALID_RECTS[2], VALID_RECTS[0]];
  const r3 = evaluateRoiHygiene({ roiRectsNorm: badBg });
  assert.equal(r3.ok, false);
  assert.ok(r3.reasons.includes('bg_overlaps_forehead'));

  // Eyebrow dark horizontal stripe injected into forehead pixels -> REJECT
  const eyebrowBuf = new Uint8Array(pixels);
  const fw = spec.tiles[0].width;
  const fh = spec.tiles[0].height;
  const fn = fw * fh;
  for (let y = 4; y < 12; y += 2) {
    for (let x = 0; x < fw; x++) {
      eyebrowBuf[y * fw + x] = 15;
      eyebrowBuf[fn + y * fw + x] = 14;
      eyebrowBuf[2 * fn + y * fw + x] = 14;
    }
  }
  const r4 = evaluateRoiHygiene({ roiRectsNorm: VALID_RECTS, frameTiles: makeTiles(eyebrowBuf) });
  assert.equal(r4.ok, false);
  assert.ok(
    r4.reasons.includes('dark_edge_intrusion_forehead') || r4.reasons.includes('low_skin_fraction_forehead')
  );
});

test('G3: fail-closed rejection on corruption, spoofed MP4, reserved flags, bad CRCs, trailing bytes, and zip bombs', async () => {
  const { telemetry, pixels } = makeSyntheticClip({ profile: 2, frameCount: 10, noiseSigma: 1.0, seed: 3 });
  const valid = await encodeMrxr({ profile: 2, flags: FLAG_SRGB, keyframeInterval: 10, telemetry, pixels });

  // 1. Spoofed MP4 ftyp header
  const fakeMp4 = new Uint8Array([0, 0, 0, 0x18, 0x66, 0x74, 0x79, 0x70, 0x69, 0x73, 0x6f, 0x6d, ...new Uint8Array(20)]);
  assert.throws(() => parseMrxrHeader(fakeMp4), (e) => e instanceof MrxrError && e.code === 'BAD_MAGIC');

  // 2. Header CRC tamper
  const badHdrCrc = new Uint8Array(valid);
  badHdrCrc[20] ^= 0x01;
  await assert.rejects(() => decodeMrxr(badHdrCrc), (e) => e instanceof MrxrError && e.code === 'BAD_HEADER_CRC');

  // 3. Reserved flag bit set (with recomputed valid header CRC)
  const badFlags = new Uint8Array(valid);
  badFlags[6] = FLAG_SRGB | 0x10;
  new DataView(badFlags.buffer).setUint32(20, crc32(badFlags, 0, 20), true);
  await assert.rejects(() => decodeMrxr(badFlags), (e) => e instanceof MrxrError && e.code === 'INVALID_FLAGS');

  // 4. Missing sRGB flag bit 0
  const noSrgb = new Uint8Array(valid);
  noSrgb[6] = 0x00;
  new DataView(noSrgb.buffer).setUint32(20, crc32(noSrgb, 0, 20), true);
  await assert.rejects(() => decodeMrxr(noSrgb), (e) => e instanceof MrxrError && e.code === 'INVALID_COLORSPACE');

  // 5. Unsupported version
  const badVer = new Uint8Array(valid);
  badVer[4] = 2;
  new DataView(badVer.buffer).setUint32(20, crc32(badVer, 0, 20), true);
  await assert.rejects(() => decodeMrxr(badVer), (e) => e instanceof MrxrError && e.code === 'UNSUPPORTED_VERSION');

  // 6. Non-zero chunk reserved field
  const badRes = new Uint8Array(valid);
  new DataView(badRes.buffer).setUint16(HEADER_BYTES + 6, 1, true);
  await assert.rejects(() => decodeMrxr(badRes), (e) => e instanceof MrxrError && e.code === 'NONZERO_RESERVED');

  // 7. Chunk CRC tamper
  const badChunkCrc = new Uint8Array(valid);
  badChunkCrc[HEADER_BYTES + 12] ^= 0x80;
  await assert.rejects(() => decodeMrxr(badChunkCrc), (e) => e instanceof MrxrError && e.code === 'BAD_CHUNK_CRC');

  // 8. Truncated stream
  await assert.rejects(
    () => decodeMrxr(valid.subarray(0, valid.byteLength - 5)),
    (e) => e instanceof MrxrError && e.code === 'TRUNCATED_CHUNK_PAYLOAD'
  );

  // 9. Trailing garbage byte after valid clip
  const withTrailing = new Uint8Array(valid.byteLength + 1);
  withTrailing.set(valid, 0);
  withTrailing[valid.byteLength] = 0x42;
  await assert.rejects(() => decodeMrxr(withTrailing), (e) => e instanceof MrxrError && e.code === 'TRAILING_BYTES');

  // 10. Decompression bomb (chunk decompresses to 2x expected size)
  const expectedUncomp = 10 * (TELEMETRY_BYTES + PROFILES[2].bytesPerFrame);
  const bombPlain = new Uint8Array(expectedUncomp * 2);
  const bombCompressed = await deflateRaw(bombPlain);
  const bombFile = new Uint8Array(HEADER_BYTES + CHUNK_HEADER_BYTES + bombCompressed.byteLength);
  bombFile.set(valid.subarray(0, HEADER_BYTES), 0);
  const cView = new DataView(bombFile.buffer, HEADER_BYTES, CHUNK_HEADER_BYTES);
  cView.setUint32(0, 0, true);
  cView.setUint16(4, 10, true);
  cView.setUint16(6, 0, true);
  cView.setUint32(8, bombCompressed.byteLength, true);
  cView.setUint32(12, crc32(bombPlain, 0, bombPlain.byteLength), true);
  bombFile.set(bombCompressed, HEADER_BYTES + CHUNK_HEADER_BYTES);
  await assert.rejects(() => decodeMrxr(bombFile), (e) => e instanceof MrxrError && e.code === 'DECOMPRESSION_BOMB');

  // 11. Non-monotonic ptsUs rejected at encode
  const badPtsTel = telemetry.map((t, i) => (i === 5 ? { ...t, ptsUs: telemetry[4].ptsUs } : t));
  await assert.rejects(
    () => encodeMrxr({ profile: 2, telemetry: badPtsTel, pixels }),
    (e) => e instanceof MrxrError && e.code === 'NON_MONOTONIC_PTS'
  );

  // 12. Wall-clock epoch ptsUs rejected at encode
  const epochTel = telemetry.map((t, i) => (i === 1 ? { ...t, ptsUs: 1_798_591_200 } : t));
  await assert.rejects(
    () => encodeMrxr({ profile: 2, telemetry: epochTel, pixels }),
    (e) => e instanceof MrxrError && e.code === 'INVALID_PTS'
  );

  // 13. Oversized payload > 16 MiB rejected immediately
  const hugeBuf = new Uint8Array(MAX_MRXR_BYTES + 1);
  assert.throws(() => parseMrxrHeader(hugeBuf), (e) => e instanceof MrxrError && e.code === 'PAYLOAD_TOO_LARGE');
  hugeBuf.buffer.transfer(0);
});
