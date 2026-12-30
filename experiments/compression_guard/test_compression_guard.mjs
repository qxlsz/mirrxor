import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  computeBppf,
  evaluateStream,
  evaluateVector,
  normalizeCodec,
  recommendedAVAssetWriterSettings,
  recommendedMediaRecorderMinBps,
  selectMediaRecorderConfig,
  validateAVAssetWriterConfig,
  validateMediaRecorderConfig,
} from './compression_guard.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const VECTORS_PATH = path.join(HERE, 'test_vectors.json');
const bundle = JSON.parse(fs.readFileSync(VECTORS_PATH, 'utf8'));

if (process.argv.includes('--dump-vectors')) {
  const out = {};
  for (const vec of bundle.vectors) {
    out[vec.id] = evaluateVector(vec);
  }
  process.stdout.write(`${JSON.stringify(out)}\n`);
  process.exit(0);
}

test('preregistered test_vectors.json contains all 30 locked vectors', () => {
  assert.equal(bundle.vectors.length, 30);
});

for (const vec of bundle.vectors) {
  test(`vector ${vec.id}: ${vec.description}`, () => {
    const res = evaluateVector(vec);
    const exp = vec.expected;
    assert.equal(res.verdict, exp.verdict);
    assert.equal(res.codec, exp.codec);
    if ('band' in exp) assert.equal(res.band, exp.band);
    if ('tier' in exp) assert.equal(res.tier, exp.tier);
    for (const code of exp.required_warnings) {
      assert.ok(res.warnings.includes(code), `missing warning ${code} in ${JSON.stringify(res.warnings)}`);
    }
    for (const code of exp.required_rejections) {
      assert.ok(
        res.rejections.includes(code),
        `missing rejection ${code} in ${JSON.stringify(res.rejections)}`
      );
    }
    if (exp.verdict === 'pass') {
      assert.deepEqual(res.warnings, []);
      assert.deepEqual(res.rejections, []);
    }
  });
}

test('computeBppf matches across bitrate, bytes+duration, and bytes+frame_count', () => {
  const m1 = computeBppf({ width: 1280, height: 720, fps: 30, videoBitrateBps: 6_000_000 });
  const m2 = computeBppf({ width: 1280, height: 720, fps: 30, videoBytes: 15_000_000, durationSec: 20 });
  const m3 = computeBppf({ width: 1280, height: 720, fps: 30, videoBytes: 15_000_000, frameCount: 600 });
  assert.ok(Math.abs(m1.bppf - m2.bppf) < 1e-12);
  assert.ok(Math.abs(m1.bppf - m3.bppf) < 1e-12);
  assert.ok(Math.abs(m1.kbps_per_mpx_sec - m1.bppf * 1000) < 1e-12);
  assert.ok(Math.abs(m1.bits_per_pixel_sec - m1.bppf * 30) < 1e-12);
});

test('epsilon boundaries for 0.015 / 0.050 / 0.080 / 0.150 bppf', () => {
  const pxS = 640 * 480 * 30;
  const cases = [
    [0.015 - 1e-6, 'reject', 'hard_reject'],
    [0.015, 'warn', 'elevated_risk'],
    [0.050 - 1e-6, 'warn', 'elevated_risk'],
    [0.050, 'warn', 'marginal'],
    [0.080 - 1e-6, 'warn', 'marginal'],
    [0.080, 'pass', 'safe_stationary'],
    [0.150 - 1e-6, 'pass', 'safe_stationary'],
    [0.150, 'pass', 'safe_robust'],
  ];
  for (const [targetBppf, verdict, band] of cases) {
    const res = evaluateStream({
      codec: 'h264',
      width: 640,
      height: 480,
      fps: 30,
      videoBitrateBps: targetBppf * pxS,
    });
    assert.equal(res.verdict, verdict);
    assert.equal(res.band, band);
  }
});

test('invalid inputs fail closed in JS', () => {
  const bad = [
    { codec: 'h264', width: 0, height: 480, fps: 30, videoBitrateBps: 6_000_000 },
    { codec: 'h264', width: 640, height: 480, fps: Number.NaN, videoBitrateBps: 6_000_000 },
    { codec: 'h264', width: 640, height: 480, fps: 30, videoBitrateBps: -10 },
    { codec: 'h264', width: 100, height: 100, fps: 30, videoBitrateBps: 6_000_000 },
    { codec: 'mrxr_v1', mrxrProfile: 'Z', colorSpace: 'sRGB', fps: 30 },
  ];
  for (const spec of bad) {
    const res = evaluateStream(spec);
    assert.equal(res.verdict, 'reject');
    assert.ok(res.rejections.length > 0);
  }
});

test('camelCase JS API and capture helpers pass validation', () => {
  assert.equal(recommendedMediaRecorderMinBps(640, 480, 30), 3_000_000);
  assert.equal(recommendedMediaRecorderMinBps(1280, 720, 30), 6_000_000);
  assert.equal(recommendedMediaRecorderMinBps(1920, 1080, 30), 12_000_000);

  const sel = selectMediaRecorderConfig(1280, 720, 30, (m) => m === 'video/mp4;codecs=avc1.640028');
  assert.equal(sel.options.mimeType, 'video/mp4;codecs=avc1.640028');
  assert.equal(sel.options.videoBitsPerSecond, 6_000_000);
  assert.equal(sel.audio, false);

  const mr = validateMediaRecorderConfig({
    width: 1280,
    height: 720,
    fps: 30,
    mimeType: sel.options.mimeType,
    requestedVideoBitsPerSecond: sel.options.videoBitsPerSecond,
    actualVideoBitsPerSecond: sel.options.videoBitsPerSecond,
    audioEnabled: false,
  });
  assert.equal(mr.verdict, 'pass');

  for (const tier of ['prores', 'h264', 'hevc']) {
    for (const allIntra of [false, true]) {
      const settings = recommendedAVAssetWriterSettings(tier, 1280, 720, 30, allIntra);
      const av = validateAVAssetWriterConfig(settings);
      assert.equal(av.verdict, 'pass');
    }
  }
});

test('codec alias normalization covers MIME and FourCC strings', () => {
  assert.equal(normalizeCodec('video/mp4;codecs=avc1.640028'), 'h264');
  assert.equal(normalizeCodec('video/webm;codecs=vp09.00.10.08'), 'vp9');
  assert.equal(normalizeCodec('video/mp4;codecs=hvc1.1.6.L93.B0'), 'h265');
  assert.equal(normalizeCodec('video/webm;codecs=av01.0.04M.08'), 'av1');
  assert.equal(normalizeCodec('apcs'), 'prores');
  assert.equal(normalizeCodec('application/vnd.mirrxor.roi+deflate'), 'mrxr_v1');
});

test('additional guard rules: audio-inflated reject, CBR/WebRTC, AV1, MRXR B, AVAssetWriter', () => {
  const inflatedLow = evaluateStream({
    codec: 'h264',
    width: 1280,
    height: 720,
    fps: 30,
    containerBytes: 400_000,
    durationSec: 20,
    hasAudio: true,
  });
  assert.equal(inflatedLow.verdict, 'reject');
  assert.ok(inflatedLow.rejections.includes('heavy_compression'));
  assert.ok(inflatedLow.warnings.includes('audio_inflated_bitrate_proxy'));

  const webrtcLow = evaluateStream({
    codec: 'h264',
    width: 1280,
    height: 720,
    fps: 30,
    videoBitrateBps: 500_000,
    rateControl: 'webrtc_cbr',
  });
  assert.equal(webrtcLow.verdict, 'reject');
  assert.ok(webrtcLow.rejections.includes('webrtc_cbr_unsafe'));

  const av1Mid = evaluateStream({
    codec: 'av01.0.04M.08',
    width: 1280,
    height: 720,
    fps: 30,
    videoBitrateBps: 2_500_000,
  });
  assert.equal(av1Mid.verdict, 'warn');
  assert.equal(av1Mid.band, 'marginal');
  assert.ok(av1Mid.info.includes('av1_evidence_gap_note'));

  const mrxrB = evaluateStream({
    codec: 'mrxr_v1',
    mrxrProfile: 2,
    colorSpace: 'sRGB',
    fps: 30,
    frameCount: 1800,
    videoBytes: 3_145_728,
  });
  assert.equal(mrxrB.verdict, 'pass');
  assert.equal(mrxrB.band, 'lossless');

  const avBad = validateAVAssetWriterConfig({
    AVVideoCodecKey: 'h264',
    AVVideoWidthKey: 1280,
    AVVideoHeightKey: 720,
    fps: 30,
    cfrLocked: false,
    AVVideoCompressionPropertiesKey: {
      AVVideoAllowFrameReorderingKey: true,
    },
  });
  assert.equal(avBad.verdict, 'reject');
  assert.ok(avBad.rejections.includes('b_frames_reordering_enabled'));
  assert.ok(avBad.rejections.includes('average_bitrate_unspecified'));
  assert.ok(avBad.warnings.includes('vfr_capture_unlocked'));
});

test('Node process RSS stays under 100 MB budget', () => {
  const rssMb = process.memoryUsage().rss / (1024 * 1024);
  assert.ok(rssMb < 100, `Node RSS ${rssMb.toFixed(2)} MB exceeded 100 MB budget`);
});
