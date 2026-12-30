/**
 * Zero-dependency ESM MirrXor 0.015 bppf compression & capture preflight guard.
 *
 * Browser and Node.js (v20+/v26) compatible. Ported from verified commit 73eca06
 * with exact behavioral and JSON parity against bench/compression_guard.py across
 * all 30 locked test vectors (bench/fixtures/compression_guard_vectors.json).
 */

export const DEFAULT_HARD_REJECT_BPPF = 0.015;
export const ELEVATED_RISK_MAX_BPPF = 0.050;
export const SAFE_STATIONARY_BPPF = 0.080;
export const AV1_SAFE_STATIONARY_BPPF = 0.100;
export const SAFE_ROBUST_BPPF = 0.150;

export const PRORES_HARD_REJECT_BPPF = 0.500;
export const PRORES_SAFE_BPPF = 0.700;

export const MIN_FRAME_DIMENSION_PX = 120;
export const FPS_HARD_MIN = 15.0;
export const FPS_HRV_WARN_MIN = 24.0;
export const MRXR_FPS_MAX = 60.0;
export const MAX_FRAME_GAP_MS = 200.0;

export const GOP_SHORT_MAX = 30;
export const CARDIAC_BAND_HZ_MIN = 0.65;
export const CARDIAC_BAND_HZ_MAX = 3.0;

export const BROWSER_DEFAULT_VIDEO_BPS = Object.freeze({
  chromium: 2_500_000,
  chrome: 2_500_000,
  edge: 2_500_000,
  firefox: 2_500_000,
  safari: 10_000_000,
  unknown: 2_500_000,
});

export const MEDIARECORDER_MIME_PREFERENCE = Object.freeze([
  'video/mp4;codecs=avc1.640028',
  'video/webm;codecs=vp9',
  'video/webm;codecs=avc1',
  'video/webm;codecs=h264',
]);

export const MRXR_PROFILES = Object.freeze({
  A: Object.freeze({ code: 1, pixels_per_frame: 4608, raw_bytes_per_frame: 13824 }),
  B: Object.freeze({ code: 2, pixels_per_frame: 1920, raw_bytes_per_frame: 5760 }),
});

export const CODEC_SPECS = Object.freeze({
  h264: Object.freeze({
    hard_reject_bppf: DEFAULT_HARD_REJECT_BPPF,
    elevated_risk_max_bppf: ELEVATED_RISK_MAX_BPPF,
    safe_stationary_bppf: SAFE_STATIONARY_BPPF,
    safe_robust_bppf: SAFE_ROBUST_BPPF,
    crf_warn: 22,
    crf_reject: 28,
    lossless: false,
    intra_only: false,
  }),
  h265: Object.freeze({
    hard_reject_bppf: DEFAULT_HARD_REJECT_BPPF,
    elevated_risk_max_bppf: ELEVATED_RISK_MAX_BPPF,
    safe_stationary_bppf: SAFE_STATIONARY_BPPF,
    safe_robust_bppf: SAFE_ROBUST_BPPF,
    crf_warn: 20,
    crf_reject: 26,
    lossless: false,
    intra_only: false,
  }),
  vp9: Object.freeze({
    hard_reject_bppf: DEFAULT_HARD_REJECT_BPPF,
    elevated_risk_max_bppf: ELEVATED_RISK_MAX_BPPF,
    safe_stationary_bppf: SAFE_STATIONARY_BPPF,
    safe_robust_bppf: SAFE_ROBUST_BPPF,
    crf_warn: 31,
    crf_reject: 38,
    lossless: false,
    intra_only: false,
  }),
  av1: Object.freeze({
    hard_reject_bppf: DEFAULT_HARD_REJECT_BPPF,
    elevated_risk_max_bppf: ELEVATED_RISK_MAX_BPPF,
    safe_stationary_bppf: AV1_SAFE_STATIONARY_BPPF,
    safe_robust_bppf: SAFE_ROBUST_BPPF,
    crf_warn: 31,
    crf_reject: 40,
    lossless: false,
    intra_only: false,
  }),
  vp8: Object.freeze({
    hard_reject_bppf: DEFAULT_HARD_REJECT_BPPF,
    elevated_risk_max_bppf: ELEVATED_RISK_MAX_BPPF,
    safe_stationary_bppf: SAFE_STATIONARY_BPPF,
    safe_robust_bppf: SAFE_ROBUST_BPPF,
    crf_warn: null,
    crf_reject: null,
    lossless: false,
    intra_only: false,
  }),
  prores: Object.freeze({
    hard_reject_bppf: PRORES_HARD_REJECT_BPPF,
    elevated_risk_max_bppf: PRORES_SAFE_BPPF,
    safe_stationary_bppf: PRORES_SAFE_BPPF,
    safe_robust_bppf: PRORES_SAFE_BPPF,
    crf_warn: null,
    crf_reject: null,
    lossless: false,
    intra_only: true,
  }),
  mrxr_v1: Object.freeze({
    hard_reject_bppf: null,
    elevated_risk_max_bppf: null,
    safe_stationary_bppf: null,
    safe_robust_bppf: null,
    crf_warn: null,
    crf_reject: null,
    lossless: true,
    intra_only: true,
  }),
  unknown: Object.freeze({
    hard_reject_bppf: DEFAULT_HARD_REJECT_BPPF,
    elevated_risk_max_bppf: ELEVATED_RISK_MAX_BPPF,
    safe_stationary_bppf: SAFE_STATIONARY_BPPF,
    safe_robust_bppf: SAFE_ROBUST_BPPF,
    crf_warn: null,
    crf_reject: null,
    lossless: false,
    intra_only: false,
  }),
});

const H264_ALIASES = new Set(['h264', 'h.264', 'avc', 'avc1', 'x264', 'libx264']);
const H265_ALIASES = new Set(['h265', 'h.265', 'hevc', 'hvc1', 'hev1', 'x265', 'libx265']);
const VP9_ALIASES = new Set(['vp9', 'vp09', 'libvpx-vp9', 'libvpx_vp9']);
const VP8_ALIASES = new Set(['vp8', 'vp08', 'libvpx']);
const AV1_ALIASES = new Set(['av1', 'av01', 'libaom', 'libaom-av1', 'svt-av1', 'libsvt-av1']);
const PRORES_ALIASES = new Set([
  'prores',
  'prores422',
  'prores422lt',
  'prores422proxy',
  'prores422hq',
  'prores4444',
  'prores_422',
  'prores_422_lt',
  'prores_422_proxy',
  'prores_422_hq',
  'prores_4444',
  'apcn',
  'apcs',
  'apco',
  'apch',
  'ap4h',
  'ap4x',
]);
const MRXR_ALIASES = new Set([
  'mrxr',
  'mrxr_v1',
  'mrxr-v1',
  'application/vnd.mirrxor.roi+deflate',
]);

function isFiniteNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

function isPositiveNumber(value) {
  return isFiniteNumber(value) && value > 0;
}

function isNonNegativeNumber(value) {
  return isFiniteNumber(value) && value >= 0;
}

function isPositiveInt(value) {
  return isFiniteNumber(value) && Number.isInteger(value) && value > 0;
}

function isNonNegativeInt(value) {
  return isFiniteNumber(value) && Number.isInteger(value) && value >= 0;
}

function appendUnique(target, code) {
  if (!target.includes(code)) {
    target.push(code);
  }
}

function getField(obj, keys, defaultValue = null) {
  if (!obj || typeof obj !== 'object') return defaultValue;
  for (const key of keys) {
    if (Object.prototype.hasOwnProperty.call(obj, key)) {
      return obj[key] === undefined ? defaultValue : obj[key];
    }
  }
  return defaultValue;
}

function extractCodecToken(raw) {
  let token = raw.trim().toLowerCase();
  const idx = token.indexOf('codecs=');
  if (idx !== -1) {
    let after = token.slice(idx + 7).trim();
    if (after.startsWith('"') || after.startsWith("'")) {
      const quote = after[0];
      const end = after.indexOf(quote, 1);
      after = end !== -1 ? after.slice(1, end) : after.slice(1);
    } else {
      after = after.split(';', 1)[0];
    }
    const parts = after
      .split(',')
      .map((p) => p.trim())
      .filter((p) => p.length > 0);
    if (parts.length > 0) {
      token = parts[0];
    }
  }
  return token;
}

export function normalizeCodec(codec) {
  if (typeof codec !== 'string' || !codec.trim()) {
    return 'unknown';
  }
  const raw = codec.trim().toLowerCase();
  if (MRXR_ALIASES.has(raw)) return 'mrxr_v1';
  const token = extractCodecToken(raw);
  if (MRXR_ALIASES.has(token)) return 'mrxr_v1';
  if (H264_ALIASES.has(token) || token.startsWith('avc1.') || token.startsWith('avc3.')) {
    return 'h264';
  }
  if (H265_ALIASES.has(token) || token.startsWith('hvc1.') || token.startsWith('hev1.')) {
    return 'h265';
  }
  if (VP9_ALIASES.has(token) || token.startsWith('vp09.')) return 'vp9';
  if (VP8_ALIASES.has(token)) return 'vp8';
  if (AV1_ALIASES.has(token) || token.startsWith('av01.')) return 'av1';
  if (PRORES_ALIASES.has(token) || token.startsWith('prores')) return 'prores';
  return 'unknown';
}

function normalizeChroma(chroma) {
  if (typeof chroma !== 'string' || !chroma.trim()) return null;
  const token = chroma.trim().toLowerCase().replace(/[_-]/g, '');
  if (['4:2:0', '420', 'yuv420', 'yuv420p', 'yuvj420p', 'nv12', 'i420'].includes(token)) {
    return '4:2:0';
  }
  if (['4:2:2', '422', 'yuv422', 'yuv422p', 'yuv422p10le', 'uyvy', 'yuyv'].includes(token)) {
    return '4:2:2';
  }
  if (['4:4:4', '444', 'yuv444', 'yuv444p'].includes(token)) return '4:4:4';
  if (['rgb', 'rgb24', 'srgb', 'bgr24', 'rgba'].includes(token)) return 'rgb24';
  return token;
}

function normalizeMrxrProfile(profile) {
  if (typeof profile === 'boolean' || profile === null || profile === undefined) return null;
  if (typeof profile === 'number' && Number.isInteger(profile)) {
    if (profile === 1) return 'A';
    if (profile === 2) return 'B';
    return null;
  }
  if (typeof profile === 'string') {
    const token = profile.trim().toUpperCase();
    if (['A', '1', 'PROFILE_A', 'PROFILE A'].includes(token)) return 'A';
    if (['B', '2', 'PROFILE_B', 'PROFILE B'].includes(token)) return 'B';
  }
  return null;
}

export function computeBppf(input = {}) {
  const width = getField(input, ['width']);
  const height = getField(input, ['height']);
  const fps = getField(input, ['fps']);
  const videoBitrateBps = getField(input, ['video_bitrate_bps', 'videoBitrateBps']);
  const videoBytes = getField(input, ['video_bytes', 'videoBytes']);
  const containerBytes = getField(input, ['container_bytes', 'containerBytes']);
  const durationSec = getField(input, ['duration_sec', 'durationSec']);
  const frameCount = getField(input, ['frame_count', 'frameCount']);
  const hasAudio = getField(input, ['has_audio', 'hasAudio']);
  const audioBitrateBps = getField(input, ['audio_bitrate_bps', 'audioBitrateBps']);
  const roiPixelsPerFrame = getField(input, ['roi_pixels_per_frame', 'roiPixelsPerFrame']);

  const errors = [];
  const warnings = [];

  let pixelsPerFrame = null;
  if (roiPixelsPerFrame !== null) {
    if (!isPositiveInt(roiPixelsPerFrame)) {
      appendUnique(errors, 'invalid_metadata');
    } else {
      pixelsPerFrame = Math.trunc(roiPixelsPerFrame);
    }
  } else if (!isPositiveInt(width) || !isPositiveInt(height)) {
    appendUnique(errors, 'invalid_metadata');
  } else {
    pixelsPerFrame = Math.trunc(width) * Math.trunc(height);
  }

  if (fps !== null && !isPositiveNumber(fps)) appendUnique(errors, 'invalid_metadata');
  if (videoBitrateBps !== null && !isPositiveNumber(videoBitrateBps)) {
    appendUnique(errors, 'invalid_metadata');
  }
  if (videoBytes !== null && !isPositiveNumber(videoBytes)) {
    appendUnique(errors, 'invalid_metadata');
  }
  if (containerBytes !== null && !isPositiveNumber(containerBytes)) {
    appendUnique(errors, 'invalid_metadata');
  }
  if (durationSec !== null && !isPositiveNumber(durationSec)) {
    appendUnique(errors, 'invalid_metadata');
  }
  if (frameCount !== null && !isPositiveInt(frameCount)) {
    appendUnique(errors, 'invalid_metadata');
  }
  if (audioBitrateBps !== null && !isPositiveNumber(audioBitrateBps)) {
    appendUnique(errors, 'invalid_metadata');
  }

  let effectiveFps = null;
  if (fps !== null && isPositiveNumber(fps)) {
    effectiveFps = fps;
  } else if (
    frameCount !== null &&
    isPositiveInt(frameCount) &&
    durationSec !== null &&
    isPositiveNumber(durationSec)
  ) {
    effectiveFps = frameCount / durationSec;
  }

  if (errors.length > 0 || pixelsPerFrame === null) {
    return {
      bppf: null,
      bitrate_bps: null,
      bits_per_pixel_sec: null,
      kbps_per_mpx_sec: null,
      effective_fps: effectiveFps,
      pixels_per_frame: pixelsPerFrame,
      source: 'invalid',
      audio_inflated: false,
      audio_subtracted: false,
      warnings,
      errors,
    };
  }

  let bppf = null;
  let bitrateBps = null;
  let source = 'missing';
  let audioInflated = false;
  let audioSubtracted = false;

  if (videoBitrateBps !== null) {
    if (effectiveFps === null) {
      appendUnique(errors, 'invalid_metadata');
      source = 'invalid';
    } else {
      bitrateBps = videoBitrateBps;
      bppf = bitrateBps / (pixelsPerFrame * effectiveFps);
      source = 'video_bitrate_bps';
    }
  } else if (videoBytes !== null && durationSec !== null) {
    if (effectiveFps === null) {
      appendUnique(errors, 'invalid_metadata');
      source = 'invalid';
    } else {
      bitrateBps = (videoBytes * 8.0) / durationSec;
      bppf = bitrateBps / (pixelsPerFrame * effectiveFps);
      source = 'video_bytes_duration';
    }
  } else if (videoBytes !== null && frameCount !== null) {
    bppf = (videoBytes * 8.0) / (pixelsPerFrame * frameCount);
    if (effectiveFps !== null) {
      bitrateBps = bppf * pixelsPerFrame * effectiveFps;
    }
    source = 'video_bytes_frame_count';
  } else if (containerBytes !== null && (durationSec !== null || frameCount !== null)) {
    if (hasAudio === false) {
      if (durationSec !== null) {
        if (effectiveFps === null) {
          appendUnique(errors, 'invalid_metadata');
          source = 'invalid';
        } else {
          bitrateBps = (containerBytes * 8.0) / durationSec;
          bppf = bitrateBps / (pixelsPerFrame * effectiveFps);
          source = 'container_bytes_video_only';
        }
      } else {
        bppf = (containerBytes * 8.0) / (pixelsPerFrame * frameCount);
        if (effectiveFps !== null) {
          bitrateBps = bppf * pixelsPerFrame * effectiveFps;
        }
        source = 'container_bytes_video_only';
      }
    } else if (hasAudio === true && audioBitrateBps !== null) {
      if (effectiveFps === null) {
        appendUnique(errors, 'invalid_metadata');
        source = 'invalid';
      } else {
        const effDuration = durationSec !== null ? durationSec : frameCount / effectiveFps;
        const totalBps = (containerBytes * 8.0) / effDuration;
        const netBps = totalBps - audioBitrateBps;
        if (netBps <= 0) {
          appendUnique(errors, 'invalid_audio_subtracted_bitrate');
          source = 'invalid';
        } else {
          bitrateBps = netBps;
          bppf = bitrateBps / (pixelsPerFrame * effectiveFps);
          source = 'container_bytes_audio_subtracted';
          audioSubtracted = true;
          appendUnique(warnings, 'audio_subtracted_estimate');
        }
      }
    } else if (durationSec !== null) {
      if (effectiveFps === null) {
        appendUnique(errors, 'invalid_metadata');
        source = 'invalid';
      } else {
        bitrateBps = (containerBytes * 8.0) / durationSec;
        bppf = bitrateBps / (pixelsPerFrame * effectiveFps);
        source = 'container_bytes_audio_inflated';
        audioInflated = true;
        appendUnique(warnings, 'audio_inflated_bitrate_proxy');
      }
    } else {
      bppf = (containerBytes * 8.0) / (pixelsPerFrame * frameCount);
      if (effectiveFps !== null) {
        bitrateBps = bppf * pixelsPerFrame * effectiveFps;
      }
      source = 'container_bytes_audio_inflated';
      audioInflated = true;
      appendUnique(warnings, 'audio_inflated_bitrate_proxy');
    }
  } else if (videoBytes !== null || containerBytes !== null) {
    appendUnique(errors, 'invalid_metadata');
    source = 'invalid';
  }

  const bitsPerPixelSec = bppf !== null && effectiveFps !== null ? bppf * effectiveFps : null;
  const kbpsPerMpxSec = bppf !== null ? bppf * 1000.0 : null;

  return {
    bppf,
    bitrate_bps: bitrateBps,
    bits_per_pixel_sec: bitsPerPixelSec,
    kbps_per_mpx_sec: kbpsPerMpxSec,
    effective_fps: effectiveFps,
    pixels_per_frame: pixelsPerFrame,
    source,
    audio_inflated: audioInflated,
    audio_subtracted: audioSubtracted,
    warnings,
    errors,
  };
}

export function evaluateStream(spec = {}) {
  const codecRaw = getField(spec, ['codec', 'mime_type', 'mimeType']);
  const codec = normalizeCodec(codecRaw);
  const tierSpec = CODEC_SPECS[codec];

  const width = getField(spec, ['width']);
  const height = getField(spec, ['height']);
  const fps = getField(spec, ['fps']);
  const videoBitrateBps = getField(spec, ['video_bitrate_bps', 'videoBitrateBps']);
  const videoBytes = getField(spec, ['video_bytes', 'videoBytes']);
  const containerBytes = getField(spec, ['container_bytes', 'containerBytes']);
  const durationSec = getField(spec, ['duration_sec', 'durationSec']);
  const frameCount = getField(spec, ['frame_count', 'frameCount']);
  const hasAudio = getField(spec, ['has_audio', 'hasAudio']);
  const audioBitrateBps = getField(spec, ['audio_bitrate_bps', 'audioBitrateBps']);

  const crf = getField(spec, ['crf']);
  const hasBFrames = getField(spec, ['has_b_frames', 'hasBFrames']);
  const bFrames = getField(spec, ['b_frames', 'bFrames']);
  const gopSize = getField(spec, ['gop_size', 'gopSize']);
  const rateControl = getField(spec, ['rate_control', 'rateControl']);
  const chromaSubsampling = normalizeChroma(
    getField(spec, ['chroma_subsampling', 'chromaSubsampling'])
  );
  const isVfr = Boolean(getField(spec, ['is_vfr', 'isVfr'], false));
  const maxFrameGapMs = getField(spec, ['max_frame_gap_ms', 'maxFrameGapMs']);
  const highMotion = Boolean(getField(spec, ['high_motion', 'highMotion'], false));
  const lowSnrContext = Boolean(getField(spec, ['low_snr_context', 'lowSnrContext'], false));
  const isReencoded = Boolean(getField(spec, ['is_reencoded', 'isReencoded'], false));
  const encodeGeneration = getField(spec, ['encode_generation', 'encodeGeneration']);
  const strict = Boolean(getField(spec, ['strict'], false));
  const strictCapture = Boolean(getField(spec, ['strict_capture', 'strictCapture'], false));

  const warnings = [];
  const rejections = [];
  const info = [];

  if (codec === 'mrxr_v1') {
    const profileRaw = getField(spec, ['mrxr_profile', 'mrxrProfile', 'profile'], 'A');
    const profileKey = normalizeMrxrProfile(profileRaw);
    let roiPx = null;
    if (profileKey === null) {
      appendUnique(rejections, 'mrxr_invalid_profile');
    } else {
      roiPx = MRXR_PROFILES[profileKey].pixels_per_frame;
    }

    const colorSpace = getField(spec, ['color_space', 'colorSpace'], 'sRGB');
    if (typeof colorSpace !== 'string' || colorSpace.trim().toLowerCase() !== 'srgb') {
      appendUnique(rejections, 'mrxr_invalid_colorspace');
    }

    const metrics = computeBppf({
      fps,
      video_bitrate_bps: videoBitrateBps,
      video_bytes: videoBytes,
      container_bytes: containerBytes,
      duration_sec: durationSec,
      frame_count: frameCount,
      has_audio: false,
      roi_pixels_per_frame: roiPx,
    });
    for (const err of metrics.errors) appendUnique(rejections, err);
    for (const warn of metrics.warnings) appendUnique(warnings, warn);

    const effFps = metrics.effective_fps;
    if (effFps === null) {
      appendUnique(rejections, 'invalid_metadata');
    } else if (effFps < FPS_HARD_MIN) {
      appendUnique(rejections, 'fps_below_minimum');
    } else if (effFps > MRXR_FPS_MAX) {
      appendUnique(rejections, 'mrxr_fps_out_of_range');
    } else if (effFps < FPS_HRV_WARN_MIN) {
      appendUnique(warnings, 'fps_suboptimal_for_hrv');
    }

    if (maxFrameGapMs !== null) {
      if (!isNonNegativeNumber(maxFrameGapMs)) {
        appendUnique(rejections, 'invalid_metadata');
      } else if (maxFrameGapMs >= MAX_FRAME_GAP_MS) {
        appendUnique(rejections, 'frame_gap_exceeded');
      }
    }
    if (isVfr) appendUnique(warnings, 'vfr_timing_risk');

    appendUnique(info, 'mrxr_v1_lossless_exempt');
    const band = rejections.length > 0 ? 'invalid' : 'lossless';
    const verdict = rejections.length > 0 ? 'reject' : warnings.length > 0 ? 'warn' : 'pass';
    return {
      verdict,
      codec,
      band,
      bppf: metrics.bppf,
      bitrate_bps: metrics.bitrate_bps,
      bits_per_pixel_sec: metrics.bits_per_pixel_sec,
      kbps_per_mpx_sec: metrics.kbps_per_mpx_sec,
      effective_fps: effFps,
      bitrate_source: metrics.source,
      warnings,
      rejections,
      info,
    };
  }

  const metrics = computeBppf({
    width,
    height,
    fps,
    video_bitrate_bps: videoBitrateBps,
    video_bytes: videoBytes,
    container_bytes: containerBytes,
    duration_sec: durationSec,
    frame_count: frameCount,
    has_audio: hasAudio,
    audio_bitrate_bps: audioBitrateBps,
  });
  for (const err of metrics.errors) appendUnique(rejections, err);
  for (const warn of metrics.warnings) appendUnique(warnings, warn);

  if (isPositiveInt(width) && isPositiveInt(height)) {
    if (Math.min(Math.trunc(width), Math.trunc(height)) < MIN_FRAME_DIMENSION_PX) {
      appendUnique(rejections, 'low_resolution');
    }
  }

  const effFps = metrics.effective_fps;
  if (effFps === null) {
    appendUnique(rejections, 'invalid_metadata');
  } else if (effFps < FPS_HARD_MIN) {
    appendUnique(rejections, 'fps_below_minimum');
  } else if (effFps < FPS_HRV_WARN_MIN) {
    appendUnique(warnings, 'fps_suboptimal_for_hrv');
  }

  if (maxFrameGapMs !== null) {
    if (!isNonNegativeNumber(maxFrameGapMs)) {
      appendUnique(rejections, 'invalid_metadata');
    } else if (maxFrameGapMs >= MAX_FRAME_GAP_MS) {
      appendUnique(rejections, 'frame_gap_exceeded');
    }
  }
  if (isVfr) appendUnique(warnings, 'vfr_timing_risk');

  const bppf = metrics.bppf;
  let band = 'unknown';

  if (codec === 'prores') {
    appendUnique(info, 'prores_intra_mezzanine');
    if (bppf !== null) {
      if (bppf < tierSpec.hard_reject_bppf) {
        band = 'hard_reject';
        appendUnique(rejections, 'heavy_compression');
      } else if (bppf < tierSpec.safe_stationary_bppf) {
        band = 'elevated_risk';
        appendUnique(warnings, 'moderate_compression');
      } else {
        band = 'safe_robust';
      }
    } else if (strict) {
      appendUnique(rejections, 'missing_bitrate_metadata');
      band = 'unknown';
    } else {
      band = 'safe_robust';
    }
  } else {
    if (codec === 'unknown') {
      appendUnique(warnings, 'unknown_codec_conservative_floor');
    } else if (codec === 'av1') {
      appendUnique(info, 'av1_evidence_gap_note');
    }

    if (bppf !== null) {
      if (bppf < tierSpec.hard_reject_bppf) {
        band = 'hard_reject';
        appendUnique(rejections, 'heavy_compression');
      } else if (bppf < tierSpec.elevated_risk_max_bppf) {
        band = 'elevated_risk';
        appendUnique(warnings, 'moderate_compression');
      } else if (bppf < tierSpec.safe_stationary_bppf) {
        band = 'marginal';
        appendUnique(warnings, 'marginal_compression');
      } else if (bppf < tierSpec.safe_robust_bppf) {
        band = 'safe_stationary';
        if (highMotion || lowSnrContext) {
          appendUnique(warnings, 'motion_or_low_snr_bitrate_margin');
        }
      } else {
        band = 'safe_robust';
      }
    } else if (metrics.source === 'missing') {
      band = 'unknown';
      if (strict) {
        appendUnique(rejections, 'missing_bitrate_metadata');
      } else {
        appendUnique(warnings, 'missing_bitrate_metadata');
      }
    }

    if (crf !== null) {
      if (!isNonNegativeNumber(crf)) {
        appendUnique(rejections, 'invalid_metadata');
      } else if (tierSpec.crf_reject !== null && crf >= tierSpec.crf_reject) {
        appendUnique(rejections, 'crf_hard_reject');
      } else if (tierSpec.crf_warn !== null && crf >= tierSpec.crf_warn) {
        appendUnique(warnings, 'crf_elevated_risk');
      }
    }

    if (encodeGeneration !== null && !isPositiveInt(encodeGeneration)) {
      appendUnique(rejections, 'invalid_metadata');
    } else if (isReencoded || (encodeGeneration !== null && Math.trunc(encodeGeneration) >= 2)) {
      appendUnique(warnings, 'double_compression_risk');
      if (bppf !== null && bppf < ELEVATED_RISK_MAX_BPPF) {
        appendUnique(rejections, 'double_compression_collapse_risk');
      }
    }

    let bFramesActive = false;
    if (bFrames !== null) {
      if (!isNonNegativeInt(bFrames)) {
        appendUnique(rejections, 'invalid_metadata');
      } else if (Math.trunc(bFrames) > 0) {
        bFramesActive = true;
      }
    }
    if (hasBFrames === true) {
      bFramesActive = true;
    }

    if (bFramesActive) {
      const target = strictCapture ? rejections : warnings;
      appendUnique(target, 'b_frames_enabled');
      if (bppf !== null && bppf < ELEVATED_RISK_MAX_BPPF) {
        appendUnique(target, 'b_frames_low_bitrate_compound_risk');
      }
    }

    if (gopSize !== null) {
      if (!isPositiveInt(gopSize)) {
        appendUnique(rejections, 'invalid_metadata');
      } else {
        const gopVal = Math.trunc(gopSize);
        if (gopVal > GOP_SHORT_MAX) {
          appendUnique(warnings, 'long_gop_interval');
        }
        if (gopVal > 1 && bppf !== null && bppf < ELEVATED_RISK_MAX_BPPF) {
          appendUnique(warnings, 'inter_frame_gop_at_low_bitrate');
        }
        if (gopVal > 1 && bppf !== null && bppf < SAFE_STATIONARY_BPPF && effFps !== null) {
          const keyframeHz = effFps / gopVal;
          if (keyframeHz >= CARDIAC_BAND_HZ_MIN && keyframeHz <= CARDIAC_BAND_HZ_MAX) {
            appendUnique(warnings, 'gop_cardiac_band_aliasing');
          }
        }
      }
    }

    if (typeof rateControl === 'string' && rateControl.trim()) {
      const rc = rateControl.trim().toLowerCase();
      if (rc === 'webrtc_cbr') {
        if (strictCapture || (bppf !== null && bppf < ELEVATED_RISK_MAX_BPPF)) {
          appendUnique(rejections, 'webrtc_cbr_unsafe');
        } else {
          appendUnique(warnings, 'webrtc_cbr_unsafe');
        }
      } else if (rc === 'cbr' && bppf !== null && bppf < SAFE_ROBUST_BPPF) {
        appendUnique(warnings, 'cbr_rate_control_risk');
      }
    }

    if (chromaSubsampling === '4:2:0' && bppf !== null && bppf < SAFE_STATIONARY_BPPF) {
      appendUnique(warnings, 'chroma_420_quantization_risk');
    }
  }

  const verdict = rejections.length > 0 ? 'reject' : warnings.length > 0 ? 'warn' : 'pass';
  return {
    verdict,
    codec,
    band,
    bppf,
    bitrate_bps: metrics.bitrate_bps,
    bits_per_pixel_sec: metrics.bits_per_pixel_sec,
    kbps_per_mpx_sec: metrics.kbps_per_mpx_sec,
    effective_fps: effFps,
    bitrate_source: metrics.source,
    warnings,
    rejections,
    info,
  };
}

export function recommendedMediaRecorderMinBps(width, height, fps) {
  if (!isPositiveInt(width) || !isPositiveInt(height) || !isPositiveNumber(fps)) {
    throw new RangeError('width, height, and fps must be positive finite values');
  }
  const pixels = Math.trunc(width) * Math.trunc(height);
  const scaled = Math.ceil(0.19 * pixels * fps);
  if (pixels <= 640 * 480) return Math.max(3_000_000, scaled);
  if (pixels <= 1280 * 720) return Math.max(6_000_000, scaled);
  return Math.max(12_000_000, scaled);
}

export function selectMediaRecorderConfig(
  width = 1280,
  height = 720,
  fps = 30,
  isTypeSupported = null
) {
  const minBps = recommendedMediaRecorderMinBps(width, height, fps);
  let chosenMime = null;
  if (typeof isTypeSupported === 'function') {
    for (const candidate of MEDIARECORDER_MIME_PREFERENCE) {
      if (isTypeSupported(candidate)) {
        chosenMime = candidate;
        break;
      }
    }
  } else {
    chosenMime = MEDIARECORDER_MIME_PREFERENCE[0];
  }

  const options = { videoBitsPerSecond: minBps };
  if (chosenMime !== null) {
    options.mimeType = chosenMime;
  }
  return {
    options,
    audio: false,
    constraints: {
      audio: false,
      video: {
        width: { ideal: Math.trunc(width), max: Math.trunc(width) },
        height: { ideal: Math.trunc(height), max: Math.trunc(height) },
        frameRate: { ideal: fps, min: 24, max: fps },
      },
    },
    recommended_min_bps: minBps,
    target_bppf: minBps / (Math.trunc(width) * Math.trunc(height) * fps),
  };
}

export function validateMediaRecorderConfig(config = {}) {
  const width = getField(config, ['width']);
  const height = getField(config, ['height']);
  const fps = getField(config, ['fps']);
  const mimeType = getField(config, ['mime_type', 'mimeType'], '');
  const requestedBps = getField(config, [
    'requested_video_bps',
    'requestedVideoBitsPerSecond',
    'videoBitsPerSecond',
  ]);
  const actualBps = getField(config, ['actual_video_bps', 'actualVideoBitsPerSecond']);
  const browserRaw = getField(config, ['browser'], 'unknown');
  const browser = browserRaw !== null ? String(browserRaw).trim().toLowerCase() : 'unknown';
  const audioEnabled = Boolean(getField(config, ['audio_enabled', 'audioEnabled'], false));
  const transportRaw = getField(config, ['transport'], 'local_mediarecorder');
  const transport =
    transportRaw !== null ? String(transportRaw).trim().toLowerCase() : 'local_mediarecorder';
  const blobBytes = getField(config, ['blob_bytes', 'blobBytes']);
  const durationSec = getField(config, ['duration_sec', 'durationSec']);
  const frameCount = getField(config, ['frame_count', 'frameCount']);

  const warnings = [];
  const rejections = [];
  const info = [];

  const codec = typeof mimeType === 'string' && mimeType.trim() ? normalizeCodec(mimeType) : 'unknown';

  if (audioEnabled) appendUnique(rejections, 'audio_track_must_be_disabled');
  if (transport === 'webrtc') appendUnique(rejections, 'webrtc_transport_forbidden');

  const geometryValid = isPositiveInt(width) && isPositiveInt(height);
  const fpsValid = isPositiveNumber(fps);
  if (!geometryValid || !fpsValid) {
    appendUnique(rejections, 'invalid_metadata');
  } else {
    if (Math.min(Math.trunc(width), Math.trunc(height)) < MIN_FRAME_DIMENSION_PX) {
      appendUnique(rejections, 'low_resolution');
    }
    if (fps < FPS_HARD_MIN) {
      appendUnique(rejections, 'fps_below_minimum');
    } else if (fps < FPS_HRV_WARN_MIN) {
      appendUnique(warnings, 'fps_below_capture_floor');
    }
  }

  if (requestedBps !== null && !isPositiveNumber(requestedBps)) {
    appendUnique(rejections, 'invalid_metadata');
  }
  if (actualBps !== null && !isPositiveNumber(actualBps)) {
    appendUnique(rejections, 'invalid_metadata');
  }

  if (codec === 'vp8') {
    appendUnique(warnings, 'vp8_not_preferred');
  } else if (codec === 'av1') {
    appendUnique(warnings, 'av1_realtime_frame_drop_risk');
  }

  let effectiveBps = null;
  let recommendedMinBps = null;
  let effectiveBppf = null;

  if (requestedBps === null && actualBps === null) {
    effectiveBps = BROWSER_DEFAULT_VIDEO_BPS[browser] ?? 2_500_000;
    appendUnique(warnings, 'implicit_browser_default_bitrate');
  } else if (actualBps !== null && isPositiveNumber(actualBps)) {
    effectiveBps = actualBps;
    if (requestedBps !== null && isPositiveNumber(requestedBps) && actualBps < 0.9 * requestedBps) {
      appendUnique(warnings, 'browser_clamped_bitrate');
    }
  } else if (requestedBps !== null && isPositiveNumber(requestedBps)) {
    effectiveBps = requestedBps;
  }

  if (geometryValid && fpsValid) {
    recommendedMinBps = recommendedMediaRecorderMinBps(Math.trunc(width), Math.trunc(height), fps);
    if (effectiveBps !== null) {
      effectiveBppf = effectiveBps / (Math.trunc(width) * Math.trunc(height) * fps);
      if (effectiveBppf < DEFAULT_HARD_REJECT_BPPF) {
        appendUnique(rejections, 'heavy_compression');
      } else if (effectiveBppf < ELEVATED_RISK_MAX_BPPF) {
        appendUnique(rejections, 'mediarecorder_below_safe_capture_floor');
      } else if (effectiveBps < recommendedMinBps) {
        appendUnique(warnings, 'mediarecorder_below_recommended_floor');
      }
    }
  }

  let realizedBppf = null;
  if (blobBytes !== null) {
    const realized = computeBppf({
      width,
      height,
      fps,
      video_bytes: blobBytes,
      duration_sec: durationSec,
      frame_count: frameCount,
      has_audio: audioEnabled,
    });
    if (realized.errors.length > 0) {
      for (const err of realized.errors) appendUnique(rejections, err);
    } else if (realized.bppf !== null) {
      realizedBppf = realized.bppf;
      if (realizedBppf < DEFAULT_HARD_REJECT_BPPF) {
        appendUnique(rejections, 'realized_heavy_compression');
      } else if (realizedBppf < ELEVATED_RISK_MAX_BPPF) {
        appendUnique(rejections, 'realized_below_safe_capture_floor');
      } else if (realizedBppf < SAFE_ROBUST_BPPF) {
        appendUnique(warnings, 'realized_below_robust_floor');
      }
    }
  }

  const verdict = rejections.length > 0 ? 'reject' : warnings.length > 0 ? 'warn' : 'pass';
  return {
    verdict,
    codec,
    effective_bps: effectiveBps,
    recommended_min_bps: recommendedMinBps,
    bppf: effectiveBppf,
    realized_bppf: realizedBppf,
    warnings,
    rejections,
    info,
  };
}

function recommendedAVAssetWriterMinBps(codec, width, height, fps) {
  const pixels = Math.trunc(width) * Math.trunc(height);
  if (codec === 'hevc' || codec === 'h265') {
    const scaled = Math.ceil(0.19 * pixels * fps);
    if (pixels <= 640 * 480) return Math.max(3_000_000, scaled);
    if (pixels <= 1280 * 720) return Math.max(6_000_000, scaled);
    return Math.max(12_000_000, scaled);
  }
  const scaled = Math.ceil(0.24 * pixels * fps);
  if (pixels <= 640 * 480) return Math.max(4_000_000, scaled);
  if (pixels <= 1280 * 720) return Math.max(8_000_000, scaled);
  return Math.max(15_000_000, scaled);
}

export function recommendedAVAssetWriterSettings(
  tier = 'h264',
  width = 1280,
  height = 720,
  fps = 30,
  allIntra = false
) {
  const codec = normalizeCodec(tier);
  if (codec === 'prores') {
    return {
      AVVideoCodecKey: 'proRes422LT',
      AVVideoWidthKey: Math.trunc(width),
      AVVideoHeightKey: Math.trunc(height),
      fps,
      audio_enabled: false,
      cfr_locked: true,
    };
  }
  if (codec === 'h265') {
    const minBps = recommendedAVAssetWriterMinBps('h265', width, height, fps);
    return {
      AVVideoCodecKey: 'hevc',
      AVVideoWidthKey: Math.trunc(width),
      AVVideoHeightKey: Math.trunc(height),
      fps,
      audio_enabled: false,
      cfr_locked: true,
      AVVideoCompressionPropertiesKey: {
        AVVideoAllowFrameReorderingKey: false,
        AVVideoMaxKeyFrameIntervalKey: allIntra ? 1 : 15,
        AVVideoAverageBitRateKey: allIntra ? Math.max(15_000_000, minBps) : minBps,
      },
    };
  }
  const minBps = recommendedAVAssetWriterMinBps('h264', width, height, fps);
  return {
    AVVideoCodecKey: 'h264',
    AVVideoWidthKey: Math.trunc(width),
    AVVideoHeightKey: Math.trunc(height),
    fps,
    audio_enabled: false,
    cfr_locked: true,
    AVVideoCompressionPropertiesKey: {
      AVVideoAllowFrameReorderingKey: false,
      AVVideoMaxKeyFrameIntervalKey: allIntra ? 1 : 15,
      AVVideoProfileLevelKey: 'AVVideoProfileLevelH264HighAutoLevel',
      AVVideoAverageBitRateKey: allIntra ? Math.max(15_000_000, minBps) : minBps,
    },
  };
}

export function validateAVAssetWriterConfig(config = {}) {
  const propsRaw = getField(
    config,
    ['AVVideoCompressionPropertiesKey', 'compression_properties', 'compressionProperties'],
    {}
  );
  const props = propsRaw && typeof propsRaw === 'object' ? propsRaw : {};

  const codecRaw = getField(config, ['AVVideoCodecKey', 'codec']);
  const codec = normalizeCodec(codecRaw);
  const width = getField(config, ['AVVideoWidthKey', 'width']);
  const height = getField(config, ['AVVideoHeightKey', 'height']);
  const fps = getField(config, ['fps', 'frame_rate', 'frameRate']);
  const audioEnabled = Boolean(getField(config, ['audio_enabled', 'audioEnabled'], false));
  const cfrLocked = getField(config, ['cfr_locked', 'cfrLocked']);

  const allowReordering = getField(
    props,
    ['AVVideoAllowFrameReorderingKey', 'allow_frame_reordering', 'allowFrameReordering'],
    getField(config, [
      'AVVideoAllowFrameReorderingKey',
      'allow_frame_reordering',
      'allowFrameReordering',
    ])
  );
  const maxKeyframe = getField(
    props,
    ['AVVideoMaxKeyFrameIntervalKey', 'max_keyframe_interval', 'maxKeyFrameInterval'],
    getField(config, [
      'AVVideoMaxKeyFrameIntervalKey',
      'max_keyframe_interval',
      'maxKeyFrameInterval',
    ])
  );
  const avgBitrate = getField(
    props,
    ['AVVideoAverageBitRateKey', 'average_bitrate_bps', 'averageBitRate'],
    getField(config, ['AVVideoAverageBitRateKey', 'average_bitrate_bps', 'averageBitRate'])
  );

  const warnings = [];
  const rejections = [];
  const info = [];

  if (audioEnabled) appendUnique(rejections, 'audio_track_must_be_disabled');
  if (cfrLocked === false) appendUnique(warnings, 'vfr_capture_unlocked');

  const geometryValid = isPositiveInt(width) && isPositiveInt(height);
  const fpsValid = isPositiveNumber(fps);
  if (!geometryValid || !fpsValid) {
    appendUnique(rejections, 'invalid_metadata');
  } else {
    if (Math.min(Math.trunc(width), Math.trunc(height)) < MIN_FRAME_DIMENSION_PX) {
      appendUnique(rejections, 'low_resolution');
    }
    if (fps < FPS_HARD_MIN) {
      appendUnique(rejections, 'fps_below_minimum');
    } else if (fps < FPS_HRV_WARN_MIN) {
      appendUnique(warnings, 'fps_below_capture_floor');
    }
  }

  let bppf = null;
  let recommendedMinBps = null;
  let tier = 'unsupported';

  if (codec === 'prores') {
    tier = 'prores_all_intra';
    appendUnique(info, 'prores_intra_mezzanine');
    if (avgBitrate !== null) {
      if (!isPositiveNumber(avgBitrate)) {
        appendUnique(rejections, 'invalid_metadata');
      } else if (geometryValid && fpsValid) {
        bppf = avgBitrate / (Math.trunc(width) * Math.trunc(height) * fps);
        if (bppf < PRORES_HARD_REJECT_BPPF) {
          appendUnique(rejections, 'heavy_compression');
        }
      }
    }
  } else if (codec === 'h264' || codec === 'h265') {
    if (allowReordering === true) {
      appendUnique(rejections, 'b_frames_reordering_enabled');
    } else if (allowReordering !== false) {
      appendUnique(rejections, 'frame_reordering_unspecified_defaults_enabled');
    }

    let isAllIntra = false;
    if (maxKeyframe === null) {
      appendUnique(warnings, 'max_keyframe_interval_unspecified');
    } else if (!isPositiveInt(maxKeyframe)) {
      appendUnique(rejections, 'invalid_metadata');
    } else {
      const kfVal = Math.trunc(maxKeyframe);
      if (kfVal === 1) {
        isAllIntra = true;
      } else if (kfVal > GOP_SHORT_MAX) {
        appendUnique(warnings, 'long_gop_interval');
      }
    }

    const prefix = codec === 'h264' ? 'h264' : 'hevc';
    if (isAllIntra) {
      tier = `${prefix}_all_intra`;
    } else if (maxKeyframe !== null && isPositiveInt(maxKeyframe) && Math.trunc(maxKeyframe) <= GOP_SHORT_MAX) {
      tier = `${prefix}_short_gop`;
    } else {
      tier = `${prefix}_long_or_default_gop`;
    }

    if (avgBitrate === null) {
      appendUnique(rejections, 'average_bitrate_unspecified');
    } else if (!isPositiveNumber(avgBitrate)) {
      appendUnique(rejections, 'invalid_metadata');
    } else if (geometryValid && fpsValid) {
      recommendedMinBps = recommendedAVAssetWriterMinBps(
        codec,
        Math.trunc(width),
        Math.trunc(height),
        fps
      );
      bppf = avgBitrate / (Math.trunc(width) * Math.trunc(height) * fps);
      if (bppf < DEFAULT_HARD_REJECT_BPPF) {
        appendUnique(rejections, 'heavy_compression');
      } else if (bppf < ELEVATED_RISK_MAX_BPPF) {
        appendUnique(rejections, 'avassetwriter_below_safe_capture_floor');
      } else if (avgBitrate < recommendedMinBps) {
        appendUnique(warnings, 'avassetwriter_below_recommended_floor');
      }

      if (
        isAllIntra &&
        Math.trunc(width) * Math.trunc(height) >= 1280 * 720 &&
        avgBitrate < 15_000_000
      ) {
        appendUnique(warnings, 'all_intra_bitrate_below_recommended');
      }
    }
  } else {
    appendUnique(rejections, 'unsupported_avassetwriter_codec');
  }

  const verdict = rejections.length > 0 ? 'reject' : warnings.length > 0 ? 'warn' : 'pass';
  return {
    verdict,
    codec,
    tier,
    bppf,
    recommended_min_bps: recommendedMinBps,
    warnings,
    rejections,
    info,
  };
}

export function evaluateVector(vector) {
  if (vector.kind === 'stream') return evaluateStream(vector.input);
  if (vector.kind === 'mediarecorder') return validateMediaRecorderConfig(vector.input);
  if (vector.kind === 'avassetwriter') return validateAVAssetWriterConfig(vector.input);
  throw new Error(`Unknown vector kind: ${vector.kind}`);
}

function formatCaptureDims(width, height, fps) {
  const parts = [];
  if (isPositiveInt(width) && isPositiveInt(height)) {
    parts.push(`${Math.trunc(width)}×${Math.trunc(height)}`);
  }
  if (isPositiveNumber(fps)) {
    parts.push(`${Math.round(fps)} fps`);
  }
  return parts.join(' @ ');
}

function plainMediaRecorderOutcome(res) {
  if (res.verdict === 'pass') return 'Pass';
  if (res.rejections.includes('heavy_compression')) return 'Reject (heavy compression)';
  if (res.rejections.includes('mediarecorder_below_safe_capture_floor')) {
    return 'Reject (low bitrate)';
  }
  if (res.rejections.includes('audio_track_forbidden')) return 'Reject (audio on)';
  if (res.rejections.includes('webrtc_transport_forbidden')) return 'Reject (WebRTC)';
  if (res.rejections.includes('fps_below_minimum')) return 'Reject (<15 fps)';
  if (res.rejections.includes('resolution_below_minimum')) return 'Reject (low res)';
  if (res.verdict === 'reject') return 'Reject';
  if (res.warnings.includes('mediarecorder_bitrate_clamped')) return 'Warn (clamped)';
  if (res.warnings.includes('mediarecorder_below_recommended_floor')) {
    return 'Warn (below target)';
  }
  if (res.warnings.includes('fps_below_hrv_recommended')) return 'Warn (<24 fps)';
  return 'Warn';
}

/**
 * Evaluate live browser camera capture settings (raw uncompressed canvas vs
 * MediaRecorder) and format a quiet plain-English telemetry label for Settings.
 */
export function evaluateBrowserCapture(input = {}) {
  const usingMr = getField(input, ['usingMediaRecorder', 'using_mediarecorder'], false);
  const rawPipeline = getField(input, ['pipeline', 'captureMode', 'capture_mode'], null);
  const pipeline =
    usingMr === true || String(rawPipeline || '').toLowerCase() === 'mediarecorder'
      ? 'mediarecorder'
      : 'raw_canvas';

  const width = getField(input, ['width']);
  const height = getField(input, ['height']);
  const fps = getField(input, ['fps', 'frameRate', 'frame_rate']);
  const audioEnabled = getField(input, ['audioEnabled', 'audio_enabled'], false);

  if (pipeline === 'mediarecorder') {
    const mr = validateMediaRecorderConfig({
      ...input,
      width,
      height,
      fps,
      audioEnabled,
    });
    const dims = formatCaptureDims(width, height, fps);
    const bppfStr =
      typeof mr.bppf === 'number' && Number.isFinite(mr.bppf)
        ? `${mr.bppf.toFixed(3)} bppf`
        : null;
    const bits = ['MediaRecorder', dims || null, bppfStr, plainMediaRecorderOutcome(mr)].filter(
      Boolean,
    );
    return {
      pipeline: 'mediarecorder',
      verdict: mr.verdict,
      codec: mr.codec,
      width: isPositiveInt(width) ? Math.trunc(width) : null,
      height: isPositiveInt(height) ? Math.trunc(height) : null,
      fps: isPositiveNumber(fps) ? fps : null,
      bppf: mr.bppf,
      recommended_min_bps: mr.recommended_min_bps,
      warnings: mr.warnings,
      rejections: mr.rejections,
      info: mr.info,
      label: bits.join(' · '),
    };
  }

  const warnings = [];
  const rejections = [];
  const info = ['uncompressed_live_canvas'];

  const widthInt = isPositiveInt(width) ? Math.trunc(width) : null;
  const heightInt = isPositiveInt(height) ? Math.trunc(height) : null;
  if (widthInt === null || heightInt === null) {
    appendUnique(rejections, 'invalid_metadata');
  } else if (widthInt < MIN_FRAME_DIMENSION_PX || heightInt < MIN_FRAME_DIMENSION_PX) {
    appendUnique(rejections, 'resolution_below_minimum');
  }

  if (audioEnabled === true) {
    appendUnique(rejections, 'audio_track_forbidden');
  }

  let fpsNum = null;
  if (fps === null || fps === undefined) {
    appendUnique(info, 'fps_measuring');
  } else if (!isPositiveNumber(fps)) {
    appendUnique(rejections, 'invalid_metadata');
  } else {
    fpsNum = fps;
    if (fpsNum < FPS_HARD_MIN) {
      appendUnique(rejections, 'fps_below_minimum');
    } else if (fpsNum < FPS_HRV_WARN_MIN) {
      appendUnique(warnings, 'fps_below_hrv_recommended');
    }
  }

  const verdict = rejections.length > 0 ? 'reject' : warnings.length > 0 ? 'warn' : 'pass';
  const dims = formatCaptureDims(widthInt, heightInt, fpsNum);
  let statusText = 'Pass';
  if (rejections.includes('audio_track_forbidden')) {
    statusText = 'Audio must stay off';
  } else if (rejections.includes('fps_below_minimum')) {
    statusText = 'Below 15 fps floor';
  } else if (rejections.includes('resolution_below_minimum')) {
    statusText = 'Low resolution';
  } else if (rejections.length > 0) {
    statusText = 'Invalid capture';
  } else if (warnings.includes('fps_below_hrv_recommended')) {
    statusText = 'Low fps (<24)';
  } else if (info.includes('fps_measuring')) {
    statusText = 'Measuring fps';
  }

  const bits = ['Uncompressed canvas', dims || null, statusText].filter(Boolean);
  return {
    pipeline: 'raw_canvas',
    verdict,
    codec: 'raw_canvas',
    width: widthInt,
    height: heightInt,
    fps: fpsNum,
    bppf: null,
    recommended_min_bps: null,
    warnings,
    rejections,
    info,
    label: bits.join(' · '),
  };
}
