/**
 * Attack tests for mrxr.mjs. Plan: AUDIT_PLAN.md. Results: AUDIT_REPORT.md.
 *
 * Run from the repository root, one process and one thread:
 *
 *   UV_THREADPOOL_SIZE=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 \
 *     experiments/mrxr_codec/test_mrxr_audit.mjs
 *
 * Node 22 calls the second option --experimental-test-isolation=none.
 *
 * By default, the test of a finding passes while the defect shows up as the report describes it.
 * With MRXR_AUDIT_GATE=1 the same test demands the safe behaviour. That is the gate for a fix.
 * MRXR_AUDIT_TARGET=<folder> tests another copy of mrxr.mjs.
 */

import assert from 'node:assert/strict';
import { dirname, join, resolve } from 'node:path';
import test, { after } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createDeflateRaw } from 'node:zlib';

const HERE = dirname(fileURLToPath(import.meta.url));
const MODULE = pathToFileURL(join(resolve(process.env.MRXR_AUDIT_TARGET || HERE), 'mrxr.mjs')).href;
const GATE = process.env.MRXR_AUDIT_GATE === '1';
const mrxr = await import(MODULE);

const MIB = 1024 * 1024;
const RECTS = [[29163, 17039, 7209, 5570], [25100, 32440, 4915, 6881], [35520, 32440, 4915, 6881], [5243, 6554, 5243, 13107]];
const FULL_FACE = Array(4).fill([0, 0, 65535, 65535]);
const open = [];

after(() => {
  if (open.length) console.log(`\nDefects reproduced:\n  ${open.join('\n  ')}`);
});

/** Record a defect that is there, or, as a gate, demand that it is gone. */
function finding(t, row, severity, safe, seen) {
  if (!GATE) {
    assert.equal(safe, false, `${row} does not show up here: ${seen}`);
    open.push(`${severity.padEnd(6)} ${row.padEnd(4)} ${seen}`);
  } else if (severity !== 'Low') {
    assert.equal(safe, true, `${row} (${severity}) is open: ${seen}`);
  } else if (!safe) {
    t.diagnostic(`${row} (Low, does not block) is open: ${seen}`);
  }
}

/** 'OK', or the code of the module's own error. Any other error fails the test. */
async function verdict(call) {
  try {
    await call();
    return 'OK';
  } catch (error) {
    if (error instanceof mrxr.MrxrError) return error.code;
    throw error;
  }
}

function telemetry(frames, rects = RECTS) {
  return Array.from({ length: frames }, (_, i) => ({
    ptsUs: Math.round((i * 1e6) / 30),
    roiRectsNorm: rects,
    skinFracMilli: [950, 950, 950],
    clipFracMilli: 2,
    motionPxDeci: 3,
    aeStepFlag: 0,
    awbStepFlag: 0,
  }));
}

function encode({ frames = 1, profile = 2, rects, pixels, module = mrxr } = {}) {
  const size = frames * mrxr.PROFILES[profile].bytesPerFrame;
  return module.encodeMrxr({ profile, telemetry: telemetry(frames, rects), pixels: pixels || new Uint8Array(size).fill(120) });
}

/** A one-chunk Profile A file of 60 frames around any payload. */
function wrap(payload) {
  const file = Buffer.alloc(40 + payload.length);
  file.set(mrxr.MRXR_MAGIC);
  file.set([1, 1, 1, 60], 4);
  file.writeUInt32LE(60, 8);
  file.writeUInt32LE(30000, 12);
  file.writeUInt32LE(1, 16);
  file.writeUInt32LE(mrxr.crc32(file, 0, 20), 20);
  file.writeUInt16LE(60, 28);
  file.writeUInt32LE(payload.length, 32);
  file.set(payload, 40);
  return file;
}

/** The same clip with foreign bytes after the deflate end, inside the declared chunk length. */
function withTail(clip, tail, length = clip.length + tail.length) {
  const file = Buffer.alloc(length, 0x5a);
  file.set(clip);
  file.set(tail, clip.length);
  file.writeUInt32LE(file.readUInt32LE(32) + length - clip.length, 32);
  return file;
}

test('C1 a bomb of 256 MiB is stopped early on both Node paths', async () => {
  const packer = createDeflateRaw({ level: 9 });
  const zeros = Buffer.alloc(MIB);
  const parts = [];
  packer.on('data', (part) => parts.push(part));
  for (let i = 0; i < 256; i++) {
    if (!packer.write(zeros)) await new Promise((next) => packer.once('drain', next));
  }
  await new Promise((done) => packer.end(done));
  const file = wrap(Buffer.concat(parts));
  assert.ok((256 * MIB) / file.length > 1000);
  const peak = () => process.resourceUsage().maxRSS / 1024;
  const before = peak();
  assert.equal(await verdict(() => mrxr.validateMrxr(file)), 'DECOMPRESSION_BOMB');
  assert.equal(await verdict(() => mrxr.inflateRawBounded(file.subarray(40), 60 * 13872, null, { useWebStream: true })), 'DECOMPRESSION_BOMB');
  assert.ok(peak() - before < 32, `peak memory grew by ${peak() - before} MiB`);
});

test('C4 bytes after the end of a deflate stream', async (t) => {
  const clip = await encode();
  const video = Buffer.from('....ftypisom....moov....user@example.com');
  const file = withTail(clip, video);
  // Node 26 refuses this on the web-stream path, Node 22 does not.
  const web = await verdict(() => mrxr.inflateRawBounded(file.subarray(40), 5808, null, { useWebStream: true }));
  const full = withTail(clip, video, mrxr.MAX_MRXR_BYTES);
  const [small, large] = [await verdict(() => mrxr.validateMrxr(file)), await verdict(() => mrxr.validateMrxr(full))];
  finding(t, 'C4', 'High', small !== 'OK' && large !== 'OK', `a one-frame clip with ${full.length - clip.length} foreign bytes passes validateMrxr (web-stream path: ${web})`);
});

test('C5 bytes hidden between deflate blocks', async (t) => {
  const clip = await encode();
  const blocks = Math.floor((mrxr.MAX_MRXR_BYTES - clip.length) / 5);
  const file = Buffer.alloc(clip.length + 5 * blocks, Buffer.from([0xf8, 0, 0, 0xff, 0xff])); // empty blocks, padding bits set
  file.copyWithin(40, 0); // keep the five-byte rhythm from offset 40 on
  file.set(clip.subarray(0, 40));
  file.set(clip.subarray(40), 40 + 5 * blocks);
  file.writeUInt32LE(clip.length - 40 + 5 * blocks, 32);
  const result = await verdict(() => mrxr.validateMrxr(file));
  finding(t, 'C5', 'Low', result !== 'OK', `a one-frame clip of ${file.length} bytes carries ${(blocks * 5) >> 3} hidden bytes`);
});

test('C7 the metadata scan cannot see the content', async (t) => {
  const pixels = new Uint8Array(5760).fill(120);
  pixels.set(Buffer.from('Exif ftyp moov GPSLatitude Apple Chrome User-Agent'));
  const clip = await encode({ pixels });
  assert.equal(mrxr.scanForbiddenMetadata((await mrxr.decodeMrxr(clip)).pixels).length, 7);
  finding(t, 'C7', 'Low', mrxr.scanForbiddenMetadata(clip).length > 0, 'seven forbidden words in the content, none reported');
});

test('C8 the region check', async (t) => {
  assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: RECTS }).ok, true);
  assert.equal(mrxr.evaluateRoiHygiene({ roiRectsNorm: FULL_FACE }).ok, false);
  const accepted = [[[], [], [], []], Array(4).fill([NaN, NaN, NaN, NaN]), Array(4).fill(['a', 'b', 'c', 'd'])].filter((rects) => {
    try {
      return mrxr.evaluateRoiHygiene({ roiRectsNorm: rects }).ok;
    } catch {
      return false;
    }
  });
  await t.test('malformed rectangles', (s) => {
    finding(s, 'C8b', 'Medium', accepted.length === 0, `evaluateRoiHygiene says ok to ${accepted.length} of 3 malformed inputs, such as four empty rectangles`);
  });
  await t.test('validator', async (s) => {
    const result = await verdict(async () => mrxr.validateMrxr(await encode({ rects: FULL_FACE })));
    finding(s, 'C8a', 'Medium', result !== 'OK', 'encodeMrxr and validateMrxr accept four regions that each cover the whole frame');
  });
});

test('C11 one upload holds up the event loop', async (t) => {
  const pixels = new Uint8Array(1800 * 13824);
  const clip = await encode({ frames: 1800, profile: 1, pixels });
  pixels.buffer.transfer(0); // give the 25 MB back before measuring
  let ticks = 0;
  const timer = setInterval(() => ticks++, 1);
  await new Promise((next) => setTimeout(next, 10));
  ticks = 0;
  const start = process.cpuUsage();
  await mrxr.validateMrxr(clip);
  const during = ticks;
  const { user, system } = process.cpuUsage(start);
  clearInterval(timer);
  const ms = Math.round((user + system) / 1000);
  assert.ok(ms < 1000, `above 1 s this would be Medium: ${ms} ms`);
  finding(t, 'C11', 'Low', during > 0, `an upload of ${clip.length} bytes blocks Node for about ${ms} ms of CPU`);
});

test('C12 memory for a header alone', async (t) => {
  const lonely = wrap(Buffer.alloc(0)).subarray(0, 24);
  lonely.writeUInt32LE(1800, 8);
  lonely.writeUInt32LE(30, 16);
  lonely.writeUInt32LE(mrxr.crc32(lonely, 0, 20), 20);
  const Real = globalThis.Uint8Array;
  let largest = 0;
  globalThis.Uint8Array = new Proxy(Real, {
    construct(target, args) {
      if (typeof args[0] === 'number') largest = Math.max(largest, args[0]);
      return new target(...args);
    },
  });
  try {
    assert.equal(await verdict(() => mrxr.decodeMrxr(lonely)), 'TRUNCATED_CHUNK_HEADER');
  } finally {
    globalThis.Uint8Array = Real;
  }
  finding(t, 'C12', 'Low', largest < 2 * MIB, `a 24-byte file makes decodeMrxr reserve ${largest} bytes`);
});

test('A1 (added later) the browser path writes clips that the Node path reads bit for bit, and back', async () => {
  const browser = await import(`${MODULE}?browser`); // a second instance that has not looked for node:zlib yet
  const pixels = Uint8Array.from({ length: 65 * 5760 }, (_, i) => (i * 31 + (i >>> 7)) & 255);
  const real = Object.getOwnPropertyDescriptor(globalThis, 'process');
  let made;
  delete globalThis.process;
  try {
    made = await encode({ frames: 65, pixels, module: browser });
  } finally {
    Object.defineProperty(globalThis, 'process', real);
  }
  assert.deepEqual(Buffer.from((await mrxr.decodeMrxr(made)).pixels), Buffer.from(pixels));
  assert.deepEqual(Buffer.from((await browser.decodeMrxr(await encode({ frames: 65, pixels }))).pixels), Buffer.from(pixels));
});
