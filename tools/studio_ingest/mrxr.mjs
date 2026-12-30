/**
 * MRXR v1 Lossless ROI-Tile Replay Codec (Browser & Node.js, zero dependencies).
 *
 * Wire format locked in experiments/mrxr_codec/README.md and
 * docs/replay-video-privacy-design.md (Section 6.1).
 *
 * Uses Web Streams CompressionStream('deflate-raw') / DecompressionStream('deflate-raw')
 * (supported in Chrome, Safari 16.4+, and Node 22+/26+) with zero external packages
 * and zero Node-only imports.
 */

export const MRXR_MIME = 'application/vnd.mirrxor.roi+deflate';
export const MRXR_MAGIC = new Uint8Array([0x4d, 0x52, 0x58, 0x52]); // "MRXR"
export const MRXR_VERSION = 1;
export const HEADER_BYTES = 24;
export const CHUNK_HEADER_BYTES = 16;
export const TELEMETRY_BYTES = 48;
export const MAX_FRAMES = 1800;
export const MAX_KEYFRAME_INTERVAL = 60;
export const MIN_FPS_MILLI = 15000;
export const MAX_FPS_MILLI = 60000;
export const MAX_PTS_US = 120_000_000; // 120 s max relative span (blocks epoch timestamps)
export const MAX_MRXR_BYTES = 16 * 1024 * 1024; // 16 MiB hard ceiling

export const FLAG_SRGB = 0x01;
export const FLAG_SOURCE_MAC = 0x02;
export const FLAG_AE_LOCKED = 0x04;
export const FLAG_AWB_LOCKED = 0x08;
export const FLAG_RESERVED_MASK = 0xf0;

export const TILE_NAMES = Object.freeze([
  'forehead',
  'left_cheek',
  'right_cheek',
  'bg_ref',
]);

export const PROFILES = Object.freeze({
  1: Object.freeze({
    id: 1,
    name: 'Profile A',
    tiles: Object.freeze([
      Object.freeze({ name: 'forehead', width: 64, height: 32, pixels: 2048 }),
      Object.freeze({ name: 'left_cheek', width: 32, height: 32, pixels: 1024 }),
      Object.freeze({ name: 'right_cheek', width: 32, height: 32, pixels: 1024 }),
      Object.freeze({ name: 'bg_ref', width: 32, height: 16, pixels: 512 }),
    ]),
    pixelsPerFrame: 4608,
    bytesPerFrame: 4608 * 3,
  }),
  2: Object.freeze({
    id: 2,
    name: 'Profile B',
    tiles: Object.freeze([
      Object.freeze({ name: 'forehead', width: 32, height: 16, pixels: 512 }),
      Object.freeze({ name: 'left_cheek', width: 24, height: 24, pixels: 576 }),
      Object.freeze({ name: 'right_cheek', width: 24, height: 24, pixels: 576 }),
      Object.freeze({ name: 'bg_ref', width: 16, height: 16, pixels: 256 }),
    ]),
    pixelsPerFrame: 1920,
    bytesPerFrame: 1920 * 3,
  }),
});

export class MrxrError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'MrxrError';
    this.code = code;
  }
}

// IEEE 802.3 CRC-32 lookup table (polynomial 0xEDB88320, matches zlib.crc32)
const CRC32_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) {
      c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    }
    table[i] = c >>> 0;
  }
  return table;
})();

export function crc32(bytes, start = 0, end = bytes.length) {
  let crc = 0xffffffff;
  for (let i = start; i < end; i++) {
    crc = CRC32_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

export function zigzagEncodeByte(cur, prev) {
  const delta = (cur - prev) & 0xff;
  return delta < 128 ? (delta << 1) : (((256 - delta) << 1) - 1);
}

export function zigzagDecodeByte(zz, prev) {
  const delta = (zz & 1) === 0 ? (zz >>> 1) : ((256 - ((zz + 1) >>> 1)) & 0xff);
  return (prev + delta) & 0xff;
}

export function getProfileSpec(profileId) {
  const spec = PROFILES[profileId];
  if (!spec) {
    throw new MrxrError('INVALID_PROFILE', `Unsupported MRXR profile: ${profileId}`);
  }
  return spec;
}

function asUint8Array(input) {
  if (input instanceof Uint8Array) {
    return input;
  }
  if (ArrayBuffer.isView(input)) {
    return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
  }
  if (input instanceof ArrayBuffer) {
    return new Uint8Array(input);
  }
  throw new MrxrError('INVALID_INPUT', 'Expected Uint8Array or ArrayBuffer');
}

function validateHeaderFields({
  profile,
  flags,
  keyframeInterval,
  frameCount,
  nominalFpsMilli,
  chunkCount,
}) {
  const spec = getProfileSpec(profile);
  if (!Number.isInteger(flags) || flags < 0 || flags > 0xff) {
    throw new MrxrError('INVALID_FLAGS', `Flags out of range: ${flags}`);
  }
  if ((flags & FLAG_SRGB) === 0) {
    throw new MrxrError('INVALID_COLORSPACE', 'MRXR v1 requires colorSpace=sRGB flag (bit 0 = 1)');
  }
  if ((flags & FLAG_RESERVED_MASK) !== 0) {
    throw new MrxrError('INVALID_FLAGS', `Reserved flag bits must be 0, got 0x${flags.toString(16)}`);
  }
  if (!Number.isInteger(keyframeInterval) || keyframeInterval < 1 || keyframeInterval > MAX_KEYFRAME_INTERVAL) {
    throw new MrxrError('INVALID_KEYFRAME_INTERVAL', `keyframeInterval must be in 1..${MAX_KEYFRAME_INTERVAL}`);
  }
  if (!Number.isInteger(frameCount) || frameCount < 1 || frameCount > MAX_FRAMES) {
    throw new MrxrError('INVALID_FRAME_COUNT', `frameCount must be in 1..${MAX_FRAMES}`);
  }
  if (!Number.isInteger(nominalFpsMilli) || nominalFpsMilli < MIN_FPS_MILLI || nominalFpsMilli > MAX_FPS_MILLI) {
    throw new MrxrError('INVALID_FPS', `nominalFpsMilli must be in ${MIN_FPS_MILLI}..${MAX_FPS_MILLI}`);
  }
  const expectedChunks = Math.ceil(frameCount / keyframeInterval);
  if (!Number.isInteger(chunkCount) || chunkCount !== expectedChunks || chunkCount < 1 || chunkCount > 30) {
    throw new MrxrError('INVALID_CHUNK_COUNT', `chunkCount ${chunkCount} must equal ceil(frameCount/keyframeInterval)=${expectedChunks} and be in 1..30`);
  }
  return spec;
}

function validateTelemetryEntry(entry, frameIndex, prevPtsUs) {
  if (!entry || typeof entry !== 'object') {
    throw new MrxrError('INVALID_TELEMETRY', `Missing telemetry at frame ${frameIndex}`);
  }
  const { ptsUs, roiRectsNorm, skinFracMilli, clipFracMilli, motionPxDeci, aeStepFlag, awbStepFlag } = entry;
  if (!Number.isInteger(ptsUs) || ptsUs < 0 || ptsUs > MAX_PTS_US) {
    throw new MrxrError('INVALID_PTS', `Invalid ptsUs=${ptsUs} at frame ${frameIndex}`);
  }
  if (frameIndex === 0 && ptsUs !== 0) {
    throw new MrxrError('INVALID_PTS', `Frame 0 ptsUs must be 0, got ${ptsUs}`);
  }
  if (frameIndex > 0 && ptsUs <= prevPtsUs) {
    throw new MrxrError('NON_MONOTONIC_PTS', `ptsUs must strictly increase: frame ${frameIndex} has ${ptsUs} <= ${prevPtsUs}`);
  }
  if (!Array.isArray(roiRectsNorm) || roiRectsNorm.length !== 4) {
    throw new MrxrError('INVALID_ROI_RECTS', `roiRectsNorm must have 4 rects at frame ${frameIndex}`);
  }
  for (let t = 0; t < 4; t++) {
    const rect = roiRectsNorm[t];
    if (!Array.isArray(rect) || rect.length !== 4) {
      throw new MrxrError('INVALID_ROI_RECTS', `roiRectsNorm[${t}] must be [x,y,w,h] at frame ${frameIndex}`);
    }
    const [x, y, w, h] = rect;
    for (const v of rect) {
      if (!Number.isInteger(v) || v < 0 || v > 65535) {
        throw new MrxrError('INVALID_ROI_RECTS', `roiRectsNorm[${t}] value out of u16 range at frame ${frameIndex}`);
      }
    }
    if (w === 0 || h === 0 || x + w > 65535 || y + h > 65535) {
      throw new MrxrError('INVALID_ROI_RECTS', `roiRectsNorm[${t}] out of normalized bounds at frame ${frameIndex}`);
    }
  }
  const hygiene = evaluateRoiHygiene({ roiRectsNorm });
  if (!hygiene.ok) {
    throw new MrxrError(
      'INVALID_ROI_RECTS',
      `ROI hygiene violation at frame ${frameIndex}: ${hygiene.reasons.join(',')}`
    );
  }
  if (!Array.isArray(skinFracMilli) || skinFracMilli.length !== 3) {
    throw new MrxrError('INVALID_SKIN_FRAC', `skinFracMilli must have 3 entries at frame ${frameIndex}`);
  }
  for (let i = 0; i < 3; i++) {
    const s = skinFracMilli[i];
    if (!Number.isInteger(s) || s < 0 || s > 1000) {
      throw new MrxrError('INVALID_SKIN_FRAC', `skinFracMilli[${i}]=${s} out of 0..1000 at frame ${frameIndex}`);
    }
  }
  if (!Number.isInteger(clipFracMilli) || clipFracMilli < 0 || clipFracMilli > 1000) {
    throw new MrxrError('INVALID_CLIP_FRAC', `clipFracMilli=${clipFracMilli} out of 0..1000 at frame ${frameIndex}`);
  }
  if (!Number.isInteger(motionPxDeci) || motionPxDeci < 0 || motionPxDeci > 65535) {
    throw new MrxrError('INVALID_MOTION', `motionPxDeci=${motionPxDeci} out of u16 range at frame ${frameIndex}`);
  }
  if ((aeStepFlag !== 0 && aeStepFlag !== 1) || (awbStepFlag !== 0 && awbStepFlag !== 1)) {
    throw new MrxrError('INVALID_STEP_FLAG', `aeStepFlag/awbStepFlag must be 0 or 1 at frame ${frameIndex}`);
  }
}

function writeTelemetryRecord(view, byteOffset, entry) {
  view.setUint32(byteOffset, entry.ptsUs, true);
  let pos = byteOffset + 4;
  for (let t = 0; t < 4; t++) {
    const rect = entry.roiRectsNorm[t];
    view.setUint16(pos, rect[0], true);
    view.setUint16(pos + 2, rect[1], true);
    view.setUint16(pos + 4, rect[2], true);
    view.setUint16(pos + 6, rect[3], true);
    pos += 8;
  }
  view.setUint16(pos, entry.skinFracMilli[0], true);
  view.setUint16(pos + 2, entry.skinFracMilli[1], true);
  view.setUint16(pos + 4, entry.skinFracMilli[2], true);
  view.setUint16(pos + 6, entry.clipFracMilli, true);
  view.setUint16(pos + 8, entry.motionPxDeci, true);
  view.setUint8(pos + 10, entry.aeStepFlag);
  view.setUint8(pos + 11, entry.awbStepFlag);
}

function readTelemetryRecord(view, byteOffset) {
  const ptsUs = view.getUint32(byteOffset, true);
  let pos = byteOffset + 4;
  const roiRectsNorm = new Array(4);
  for (let t = 0; t < 4; t++) {
    roiRectsNorm[t] = [
      view.getUint16(pos, true),
      view.getUint16(pos + 2, true),
      view.getUint16(pos + 4, true),
      view.getUint16(pos + 6, true),
    ];
    pos += 8;
  }
  const skinFracMilli = [
    view.getUint16(pos, true),
    view.getUint16(pos + 2, true),
    view.getUint16(pos + 4, true),
  ];
  const clipFracMilli = view.getUint16(pos + 6, true);
  const motionPxDeci = view.getUint16(pos + 8, true);
  const aeStepFlag = view.getUint8(pos + 10);
  const awbStepFlag = view.getUint8(pos + 11);
  return {
    ptsUs,
    roiRectsNorm,
    skinFracMilli,
    clipFracMilli,
    motionPxDeci,
    aeStepFlag,
    awbStepFlag,
  };
}

let cachedNodeZlib;

async function getNodeZlib() {
  if (cachedNodeZlib !== undefined) {
    return cachedNodeZlib;
  }
  if (typeof process !== 'undefined' && process.versions && process.versions.node) {
    cachedNodeZlib = await import('node:zlib');
  } else {
    cachedNodeZlib = null;
  }
  return cachedNodeZlib;
}

export async function deflateRawWebStream(bytes) {
  const input = asUint8Array(bytes);
  const cs = new CompressionStream('deflate-raw');
  const writer = cs.writable.getWriter();
  const writePromise = writer.write(input).then(() => writer.close());
  const reader = cs.readable.getReader();
  const parts = [];
  let total = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      parts.push(value);
      total += value.byteLength;
    }
    await writePromise;
  } finally {
    reader.releaseLock();
  }
  const out = new Uint8Array(total);
  let offset = 0;
  for (const part of parts) {
    out.set(part, offset);
    offset += part.byteLength;
  }
  return out;
}

export async function inflateRawWebStreamBounded(bytes, expectedLen, targetBuf = null) {
  const input = asUint8Array(bytes);
  const ds = new DecompressionStream('deflate-raw');
  const writer = ds.writable.getWriter();
  const reader = ds.readable.getReader();

  // Start writing concurrently so large chunks never deadlock backpressure.
  const writePromise = writer.write(input).then(() => writer.close()).catch((err) => {
    // Expected if reader cancels early on decompression bomb.
    return err;
  });

  const out = (targetBuf && targetBuf.byteLength >= expectedLen)
    ? targetBuf.subarray(0, expectedLen)
    : new Uint8Array(expectedLen);
  let total = 0;
  try {
    while (true) {
      let readResult;
      try {
        readResult = await reader.read();
      } catch (err) {
        throw new MrxrError('CORRUPT_DEFLATE', `Deflate decompression failed: ${err.message}`);
      }
      const { value, done } = readResult;
      if (done) break;
      if (total + value.byteLength > expectedLen) {
        await reader.cancel().catch(() => {});
        throw new MrxrError(
          'DECOMPRESSION_BOMB',
          `Decompressed chunk exceeded expected length ${expectedLen}`
        );
      }
      out.set(value, total);
      total += value.byteLength;
    }
  } finally {
    reader.releaseLock();
  }

  const writeErr = await writePromise;
  if (writeErr instanceof Error) {
    throw new MrxrError('CORRUPT_DEFLATE', `Deflate stream error: ${writeErr.message}`);
  }
  if (total !== expectedLen) {
    throw new MrxrError(
      'SIZE_MISMATCH',
      `Decompressed chunk length ${total} != expected ${expectedLen}`
    );
  }
  return out;
}

export async function deflateRaw(bytes, { useWebStream = false } = {}) {
  const input = asUint8Array(bytes);
  if (!useWebStream) {
    const zlib = await getNodeZlib();
    if (zlib) {
      const buf = zlib.deflateRawSync(input);
      return new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
    }
  }
  return deflateRawWebStream(input);
}

function releaseUnpooledBuffer(view) {
  if (
    view &&
    view.buffer instanceof ArrayBuffer &&
    typeof view.buffer.transfer === 'function' &&
    view.byteOffset === 0 &&
    view.byteLength === view.buffer.byteLength &&
    view.byteLength > 8192
  ) {
    try {
      view.buffer.transfer(0);
    } catch {
      // Ignore non-transferable buffers
    }
  }
}

export async function inflateRawBounded(bytes, expectedLen, targetBuf = null, { useWebStream = false } = {}) {
  const input = asUint8Array(bytes);
  if (!useWebStream) {
    const zlib = await getNodeZlib();
    if (zlib) {
      let res;
      try {
        res = zlib.inflateRawSync(input, { maxOutputLength: expectedLen, info: true });
      } catch (err) {
        if (err && err.code === 'ERR_BUFFER_TOO_LARGE') {
          throw new MrxrError(
            'DECOMPRESSION_BOMB',
            `Decompressed chunk exceeded expected length ${expectedLen}`
          );
        }
        throw new MrxrError('CORRUPT_DEFLATE', `Deflate decompression failed: ${err.message}`);
      }
      const buf = res.buffer;
      if (res.engine.bytesWritten !== input.byteLength) {
        releaseUnpooledBuffer(buf);
        throw new MrxrError(
          'CORRUPT_DEFLATE',
          `Deflate stream has ${input.byteLength - res.engine.bytesWritten} unexpected trailing byte(s) inside chunk`
        );
      }
      if (buf.byteLength !== expectedLen) {
        releaseUnpooledBuffer(buf);
        throw new MrxrError(
          'SIZE_MISMATCH',
          `Decompressed chunk length ${buf.byteLength} != expected ${expectedLen}`
        );
      }
      if (targetBuf && targetBuf.byteLength >= expectedLen) {
        targetBuf.set(buf, 0);
        releaseUnpooledBuffer(buf);
        return targetBuf.subarray(0, expectedLen);
      }
      return new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
    }
  }
  return inflateRawWebStreamBounded(input, expectedLen, targetBuf);
}

export function parseMrxrHeader(rawBytes) {
  const bytes = asUint8Array(rawBytes);
  if (bytes.byteLength > MAX_MRXR_BYTES) {
    throw new MrxrError('PAYLOAD_TOO_LARGE', `Payload ${bytes.byteLength} exceeds 16 MiB cap`);
  }
  if (bytes.byteLength < HEADER_BYTES) {
    throw new MrxrError('TRUNCATED_HEADER', `Expected at least ${HEADER_BYTES} bytes, got ${bytes.byteLength}`);
  }
  for (let i = 0; i < 4; i++) {
    if (bytes[i] !== MRXR_MAGIC[i]) {
      throw new MrxrError('BAD_MAGIC', 'Invalid MRXR magic bytes');
    }
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const version = view.getUint8(4);
  if (version !== MRXR_VERSION) {
    throw new MrxrError('UNSUPPORTED_VERSION', `Unsupported MRXR version: ${version}`);
  }
  const profile = view.getUint8(5);
  const flags = view.getUint8(6);
  const keyframeInterval = view.getUint8(7);
  const frameCount = view.getUint32(8, true);
  const nominalFpsMilli = view.getUint32(12, true);
  const chunkCount = view.getUint32(16, true);
  const storedCrc = view.getUint32(20, true);
  const actualCrc = crc32(bytes, 0, 20);
  if (storedCrc !== actualCrc) {
    throw new MrxrError(
      'BAD_HEADER_CRC',
      `Header CRC-32 mismatch: stored 0x${storedCrc.toString(16)} != actual 0x${actualCrc.toString(16)}`
    );
  }
  const profileSpec = validateHeaderFields({
    profile,
    flags,
    keyframeInterval,
    frameCount,
    nominalFpsMilli,
    chunkCount,
  });
  return {
    version,
    profile,
    profileName: profileSpec.name,
    flags,
    colorSpaceSrgb: (flags & FLAG_SRGB) !== 0,
    sourceClass: (flags & FLAG_SOURCE_MAC) !== 0 ? 'mac' : 'web',
    aeLocked: (flags & FLAG_AE_LOCKED) !== 0,
    awbLocked: (flags & FLAG_AWB_LOCKED) !== 0,
    keyframeInterval,
    frameCount,
    nominalFpsMilli,
    chunkCount,
    headerCrc32: storedCrc,
    pixelsPerFrame: profileSpec.pixelsPerFrame,
    bytesPerFrame: profileSpec.bytesPerFrame,
  };
}

export async function encodeMrxr({
  profile = 1,
  flags = FLAG_SRGB,
  keyframeInterval = MAX_KEYFRAME_INTERVAL,
  nominalFpsMilli = 30000,
  telemetry,
  pixels,
}) {
  if (!Array.isArray(telemetry) || telemetry.length === 0) {
    throw new MrxrError('INVALID_TELEMETRY', 'telemetry must be a non-empty array');
  }
  const frameCount = telemetry.length;
  const chunkCount = Math.ceil(frameCount / keyframeInterval);
  const spec = validateHeaderFields({
    profile,
    flags,
    keyframeInterval,
    frameCount,
    nominalFpsMilli,
    chunkCount,
  });

  const flatPixels = asUint8Array(pixels);
  const expectedPixelBytes = frameCount * spec.bytesPerFrame;
  if (flatPixels.byteLength !== expectedPixelBytes) {
    throw new MrxrError(
      'INVALID_PIXELS',
      `pixels length ${flatPixels.byteLength} != frameCount * bytesPerFrame (${expectedPixelBytes})`
    );
  }

  let prevPtsUs = -1;
  for (let f = 0; f < frameCount; f++) {
    validateTelemetryEntry(telemetry[f], f, prevPtsUs);
    prevPtsUs = telemetry[f].ptsUs;
  }

  // Build 24-byte header
  const header = new Uint8Array(HEADER_BYTES);
  header.set(MRXR_MAGIC, 0);
  const hView = new DataView(header.buffer);
  hView.setUint8(4, MRXR_VERSION);
  hView.setUint8(5, profile);
  hView.setUint8(6, flags);
  hView.setUint8(7, keyframeInterval);
  hView.setUint32(8, frameCount, true);
  hView.setUint32(12, nominalFpsMilli, true);
  hView.setUint32(16, chunkCount, true);
  hView.setUint32(20, crc32(header, 0, 20), true);

  const outputParts = [header];
  let totalBytes = HEADER_BYTES;
  const bpf = spec.bytesPerFrame;
  // Single reusable scratch buffer eliminates ~25 MiB of per-chunk GC churn on 60s clips.
  const maxChunkBytes = keyframeInterval * (TELEMETRY_BYTES + bpf);
  const chunkScratch = new Uint8Array(maxChunkBytes);

  for (let c = 0; c < chunkCount; c++) {
    const startFrame = c * keyframeInterval;
    const framesInChunk = Math.min(keyframeInterval, frameCount - startFrame);
    const telBytes = framesInChunk * TELEMETRY_BYTES;
    const pixBytes = framesInChunk * bpf;
    const rawChunk = chunkScratch.subarray(0, telBytes + pixBytes);
    const rawView = new DataView(rawChunk.buffer, rawChunk.byteOffset, rawChunk.byteLength);

    for (let lf = 0; lf < framesInChunk; lf++) {
      writeTelemetryRecord(rawView, lf * TELEMETRY_BYTES, telemetry[startFrame + lf]);
    }

    // Intra keyframe (local frame 0)
    const keyframeSrcOffset = startFrame * bpf;
    rawChunk.set(flatPixels.subarray(keyframeSrcOffset, keyframeSrcOffset + bpf), telBytes);

    // Temporal ZigZag modulo-256 delta for local frames 1..framesInChunk-1
    for (let lf = 1; lf < framesInChunk; lf++) {
      const curSrc = (startFrame + lf) * bpf;
      const prevSrc = curSrc - bpf;
      const dst = telBytes + lf * bpf;
      for (let i = 0; i < bpf; i++) {
        const delta = (flatPixels[curSrc + i] - flatPixels[prevSrc + i]) & 0xff;
        rawChunk[dst + i] = delta < 128 ? (delta << 1) : (((256 - delta) << 1) - 1);
      }
    }

    const uncompressedCrc = crc32(rawChunk, 0, rawChunk.byteLength);
    const compressed = await deflateRaw(rawChunk);

    const chunkHeader = new Uint8Array(CHUNK_HEADER_BYTES);
    const cView = new DataView(chunkHeader.buffer);
    cView.setUint32(0, c, true);
    cView.setUint16(4, framesInChunk, true);
    cView.setUint16(6, 0, true); // reserved = 0
    cView.setUint32(8, compressed.byteLength, true);
    cView.setUint32(12, uncompressedCrc, true);

    totalBytes += CHUNK_HEADER_BYTES + compressed.byteLength;
    if (totalBytes > MAX_MRXR_BYTES) {
      throw new MrxrError('PAYLOAD_TOO_LARGE', `Encoded MRXR exceeds 16 MiB cap (${totalBytes} bytes)`);
    }
    outputParts.push(chunkHeader, compressed);
  }

  const out = new Uint8Array(totalBytes);
  let pos = 0;
  for (const part of outputParts) {
    out.set(part, pos);
    pos += part.byteLength;
    releaseUnpooledBuffer(part);
  }
  releaseUnpooledBuffer(chunkScratch);
  return out;
}

export function sliceFrameTiles(pixels, frameIndex, profileId) {
  const spec = getProfileSpec(profileId);
  const frameBase = frameIndex * spec.bytesPerFrame;
  const result = {};
  let offset = frameBase;
  for (const tile of spec.tiles) {
    const n = tile.pixels;
    result[tile.name] = {
      width: tile.width,
      height: tile.height,
      r: pixels.subarray(offset, offset + n),
      g: pixels.subarray(offset + n, offset + 2 * n),
      b: pixels.subarray(offset + 2 * n, offset + 3 * n),
    };
    offset += 3 * n;
  }
  return result;
}

async function decodeInternal(rawBytes, retainPixels) {
  const bytes = asUint8Array(rawBytes);
  const header = parseMrxrHeader(bytes);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const bpf = header.bytesPerFrame;

  const pixels = retainPixels ? new Uint8Array(header.frameCount * bpf) : null;
  const telemetry = new Array(header.frameCount);

  let offset = HEADER_BYTES;
  let globalFrame = 0;
  let prevPtsUs = -1;
  const chunkScratch = new Uint8Array(header.keyframeInterval * (TELEMETRY_BYTES + bpf));

  for (let c = 0; c < header.chunkCount; c++) {
    if (offset + CHUNK_HEADER_BYTES > bytes.byteLength) {
      throw new MrxrError('TRUNCATED_CHUNK_HEADER', `Truncated chunk header at chunk ${c}`);
    }
    const chunkIndex = view.getUint32(offset, true);
    const framesInChunk = view.getUint16(offset + 4, true);
    const reserved = view.getUint16(offset + 6, true);
    const compressedBytes = view.getUint32(offset + 8, true);
    const expectedCrc = view.getUint32(offset + 12, true);
    offset += CHUNK_HEADER_BYTES;

    if (chunkIndex !== c) {
      throw new MrxrError('BAD_CHUNK_INDEX', `Expected chunkIndex ${c}, got ${chunkIndex}`);
    }
    if (reserved !== 0) {
      throw new MrxrError('NONZERO_RESERVED', `Chunk ${c} reserved field must be 0, got ${reserved}`);
    }
    const remainingFrames = header.frameCount - globalFrame;
    const expectedFrames = c < header.chunkCount - 1
      ? header.keyframeInterval
      : remainingFrames;
    if (framesInChunk !== expectedFrames || framesInChunk < 1 || framesInChunk > header.keyframeInterval) {
      throw new MrxrError(
        'BAD_CHUNK_FRAMES',
        `Chunk ${c} framesInChunk=${framesInChunk} != expected ${expectedFrames}`
      );
    }
    if (compressedBytes < 2 || offset + compressedBytes > bytes.byteLength) {
      throw new MrxrError(
        'TRUNCATED_CHUNK_PAYLOAD',
        `Chunk ${c} compressedBytes=${compressedBytes} out of bounds`
      );
    }

    const compressedSlice = bytes.subarray(offset, offset + compressedBytes);
    offset += compressedBytes;

    const telBytes = framesInChunk * TELEMETRY_BYTES;
    const expectedUncompressed = telBytes + framesInChunk * bpf;
    const rawChunk = await inflateRawBounded(compressedSlice, expectedUncompressed, chunkScratch);

    const actualCrc = crc32(rawChunk, 0, rawChunk.byteLength);
    if (actualCrc !== expectedCrc) {
      throw new MrxrError(
        'BAD_CHUNK_CRC',
        `Chunk ${c} CRC-32 mismatch: stored 0x${expectedCrc.toString(16)} != actual 0x${actualCrc.toString(16)}`
      );
    }

    const rawView = new DataView(rawChunk.buffer, rawChunk.byteOffset, rawChunk.byteLength);
    for (let lf = 0; lf < framesInChunk; lf++) {
      const rec = readTelemetryRecord(rawView, lf * TELEMETRY_BYTES);
      validateTelemetryEntry(rec, globalFrame + lf, prevPtsUs);
      prevPtsUs = rec.ptsUs;
      telemetry[globalFrame + lf] = rec;
    }

    if (retainPixels) {
      const dstBase = globalFrame * bpf;
      // Copy keyframe (local frame 0)
      pixels.set(rawChunk.subarray(telBytes, telBytes + bpf), dstBase);
      // Reconstruct temporal ZigZag deltas
      for (let lf = 1; lf < framesInChunk; lf++) {
        const src = telBytes + lf * bpf;
        const prevDst = dstBase + (lf - 1) * bpf;
        const curDst = dstBase + lf * bpf;
        for (let i = 0; i < bpf; i++) {
          const zz = rawChunk[src + i];
          const delta = (zz & 1) === 0 ? (zz >>> 1) : ((256 - ((zz + 1) >>> 1)) & 0xff);
          pixels[curDst + i] = (pixels[prevDst + i] + delta) & 0xff;
        }
      }
    }

    globalFrame += framesInChunk;
  }

  releaseUnpooledBuffer(chunkScratch);
  if (globalFrame !== header.frameCount) {
    throw new MrxrError('FRAME_COUNT_MISMATCH', `Decoded ${globalFrame} frames != header ${header.frameCount}`);
  }
  if (offset !== bytes.byteLength) {
    throw new MrxrError(
      'TRAILING_BYTES',
      `Rejecting ${bytes.byteLength - offset} trailing byte(s) after final chunk`
    );
  }

  if (!retainPixels) {
    return {
      header,
      totalBytes: bytes.byteLength,
      durationUs: telemetry[telemetry.length - 1].ptsUs,
    };
  }

  return {
    header,
    telemetry,
    pixels,
    getFrameTiles(frameIndex) {
      if (!Number.isInteger(frameIndex) || frameIndex < 0 || frameIndex >= header.frameCount) {
        throw new RangeError(`frameIndex ${frameIndex} out of bounds 0..${header.frameCount - 1}`);
      }
      return sliceFrameTiles(pixels, frameIndex, header.profile);
    },
  };
}

export async function validateMrxr(rawBytes) {
  return decodeInternal(rawBytes, false);
}

export async function decodeMrxr(rawBytes) {
  return decodeInternal(rawBytes, true);
}

/**
 * ROI De-Identification Hygiene Gate (Gate G2).
 *
 * Checks canonical alignment invariants:
 * - Forehead lies strictly above the periocular band (y + h <= 0.38).
 * - Cheeks lie strictly below the periocular band (y >= 0.46) and above the mouth band (y + h <= 0.68),
 *   and lateral to the nasal bridge (left_cheek x + w <= 0.48, right_cheek x >= 0.52).
 * - Background reference does not overlap any facial ROI.
 * - Optional pixel check rejects low skin-pass fraction (< 0.70) or strong horizontal dark-edge
 *   intrusion (eyebrow/eyelash bleed inside forehead/cheek tiles).
 */
export function evaluateRoiHygiene({ roiRectsNorm, frameTiles = null, minSkinFrac = 0.70, maxDarkEdgeRatio = 0.18 }) {
  const reasons = [];
  if (!Array.isArray(roiRectsNorm) || roiRectsNorm.length !== 4) {
    return { ok: false, reasons: ['invalid_roi_rects'] };
  }
  for (let t = 0; t < 4; t++) {
    const rect = roiRectsNorm[t];
    if (!Array.isArray(rect) || rect.length !== 4) {
      return { ok: false, reasons: ['invalid_roi_rects'] };
    }
    const [x, y, w, h] = rect;
    if (
      !Number.isInteger(x) || !Number.isInteger(y) ||
      !Number.isInteger(w) || !Number.isInteger(h) ||
      x < 0 || y < 0 || w <= 0 || h <= 0 ||
      x > 65535 || y > 65535 || w > 65535 || h > 65535 ||
      x + w > 65535 || y + h > 65535
    ) {
      return { ok: false, reasons: ['invalid_roi_rects'] };
    }
  }
  const norm = roiRectsNorm.map(([x, y, w, h]) => ({
    x: x / 65535,
    y: y / 65535,
    w: w / 65535,
    h: h / 65535,
  }));
  const [forehead, leftCheek, rightCheek, bgRef] = norm;

  // Periocular exclusion band: y in [0.38, 0.46]
  if (forehead.y + forehead.h > 0.38) {
    reasons.push('forehead_periocular_bleed');
  }
  if (leftCheek.y < 0.46 || rightCheek.y < 0.46) {
    reasons.push('cheek_periocular_bleed');
  }
  // Mouth/lip exclusion: y > 0.68
  if (leftCheek.y + leftCheek.h > 0.68 || rightCheek.y + rightCheek.h > 0.68) {
    reasons.push('cheek_oral_bleed');
  }
  // Nasal bridge exclusion: x in [0.48, 0.52]
  if (leftCheek.x + leftCheek.w > 0.48 || rightCheek.x < 0.52) {
    reasons.push('cheek_nasal_bleed');
  }
  const overlaps = (a, b) =>
    a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
  for (const [label, box] of [['forehead', forehead], ['left_cheek', leftCheek], ['right_cheek', rightCheek]]) {
    if (overlaps(box, bgRef)) {
      reasons.push(`bg_overlaps_${label}`);
    }
  }
  // V5: Exclude central facial periocular, oral/mouth, and nasal bands for bg_ref
  if (overlaps(bgRef, { x: 0.20, y: 0.38, w: 0.60, h: 0.08 })) {
    reasons.push('bg_periocular_bleed');
  }
  if (overlaps(bgRef, { x: 0.20, y: 0.68, w: 0.60, h: 0.20 })) {
    reasons.push('bg_oral_bleed');
  }
  if (overlaps(bgRef, { x: 0.45, y: 0.38, w: 0.10, h: 0.50 })) {
    reasons.push('bg_nasal_bleed');
  }

  let minSkinObserved = 1.0;
  let maxEdgeObserved = 0.0;

  if (frameTiles) {
    for (const tileName of ['forehead', 'left_cheek', 'right_cheek']) {
      const tile = frameTiles[tileName];
      if (!tile) {
        reasons.push(`missing_tile_${tileName}`);
        continue;
      }
      const { width, height, r, g, b } = tile;
      const n = width * height;
      let skinCount = 0;
      for (let i = 0; i < n; i++) {
        const rv = r[i];
        const gv = g[i];
        const bv = b[i];
        // Broad RGB skin-chrominance pass (inclusive across Fitzpatrick skin tones)
        if (rv > 45 && gv > 25 && bv > 15 && rv >= gv && gv >= bv * 0.85 && (rv - bv) >= 8) {
          skinCount++;
        }
      }
      const skinFrac = skinCount / n;
      if (skinFrac < minSkinObserved) minSkinObserved = skinFrac;
      if (skinFrac < minSkinFrac) {
        reasons.push(`low_skin_fraction_${tileName}`);
      }

      // Horizontal dark-edge energy (eyebrow/eyelash signature: sharp vertical luminance drop into dark band)
      let darkEdgeCount = 0;
      const edgeSamples = (height - 1) * width;
      for (let y = 0; y < height - 1; y++) {
        const row = y * width;
        const nextRow = (y + 1) * width;
        for (let x = 0; x < width; x++) {
          const lum0 = (r[row + x] * 77 + g[row + x] * 150 + b[row + x] * 29) >>> 8;
          const lum1 = (r[nextRow + x] * 77 + g[nextRow + x] * 150 + b[nextRow + x] * 29) >>> 8;
          if (Math.abs(lum0 - lum1) >= 45 && Math.min(lum0, lum1) < 55) {
            darkEdgeCount++;
          }
        }
      }
      const edgeRatio = darkEdgeCount / edgeSamples;
      if (edgeRatio > maxEdgeObserved) maxEdgeObserved = edgeRatio;
      if (edgeRatio > maxDarkEdgeRatio) {
        reasons.push(`dark_edge_intrusion_${tileName}`);
      }
    }
  }

  return {
    ok: reasons.length === 0,
    reasons,
    minSkinObserved,
    maxEdgeObserved,
  };
}

export const FORBIDDEN_METADATA_TOKENS = Object.freeze([
  'Exif',
  'JFIF',
  'http://ns.adobe.com/xap',
  'moov',
  'ftyp',
  'Lavf',
  'Lavc',
  'Apple',
  'Chrome',
  'QuickTime',
  'GPSLatitude',
  'User-Agent',
]);

const FORBIDDEN_METADATA_BYTES = FORBIDDEN_METADATA_TOKENS.map((tok) => ({
  token: tok,
  needle: new TextEncoder().encode(tok),
}));

function containsBytes(haystack, needle) {
  const nLen = needle.byteLength;
  const limit = haystack.byteLength - nLen;
  const first = needle[0];
  for (let i = 0; i <= limit; i++) {
    if (haystack[i] !== first) continue;
    let match = true;
    for (let j = 1; j < nLen; j++) {
      if (haystack[i + j] !== needle[j]) {
        match = false;
        break;
      }
    }
    if (match) return true;
  }
  return false;
}

export function scanForbiddenMetadata(rawBytes) {
  const bytes = asUint8Array(rawBytes);
  const hits = [];
  for (const { token, needle } of FORBIDDEN_METADATA_BYTES) {
    if (containsBytes(bytes, needle)) {
      hits.push(token);
    }
  }
  return hits;
}
