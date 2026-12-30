/**
 * Capability-gated browser MediaStreamTrack AWB/AE lock helper for MirrXor.
 *
 * Verified against W3C MediaStream Image Capture, Chromium macOS UVC backend
 * (media/capture/video/mac/uvc_control_mac.mm), and WebKit/Safari 17.4-26:
 * - Built-in Apple Silicon MacBook cameras & Continuity Camera do NOT expose
 *   reliable AWB/AE manual lock in Chrome, Edge, or Safari on macOS.
 * - External USB UVC webcams (e.g. Logitech Brio / C920) expose manual controls
 *   in Chrome/Edge via IOKit UVC, requiring settled values to be preserved and
 *   verified via post-apply track.getSettings() readback.
 * - Never use top-level `exact` constraints for AWB/AE, and never claim lock
 *   support unless verified by post-apply readback.
 */

export const SCHEMA_VERSION = '1.0'

/**
 * Portable getUserMedia video constraints that never reject built-in MacBooks
 * or Safari with OverconstrainedError.
 */
export function buildPortableCaptureConstraints({
  facingMode = 'user',
  width = 640,
  height = 480,
  frameRate = 30,
  deviceId = undefined,
} = {}) {
  const video = {
    width: { ideal: width },
    height: { ideal: height },
    frameRate: { ideal: frameRate, max: frameRate },
  }
  if (deviceId) {
    video.deviceId = { ideal: deviceId }
  } else if (facingMode) {
    video.facingMode = facingMode
  }
  return { video, audio: false }
}

function safeCall(obj, methodName) {
  if (!obj || typeof obj[methodName] !== 'function') return {}
  try {
    const res = obj[methodName]()
    return res && typeof res === 'object' ? res : {}
  } catch {
    return {}
  }
}

function clampAndQuantize(value, rangeSpec) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return undefined
  if (!rangeSpec || typeof rangeSpec !== 'object') return value

  let out = value
  const hasMin = typeof rangeSpec.min === 'number' && Number.isFinite(rangeSpec.min)
  const hasMax = typeof rangeSpec.max === 'number' && Number.isFinite(rangeSpec.max)
  const hasStep = typeof rangeSpec.step === 'number' && Number.isFinite(rangeSpec.step) && rangeSpec.step > 0

  if (hasMin && out < rangeSpec.min) out = rangeSpec.min
  if (hasMax && out > rangeSpec.max) out = rangeSpec.max

  if (hasStep) {
    const origin = hasMin ? rangeSpec.min : 0
    const steps = Math.round((out - origin) / rangeSpec.step)
    out = origin + steps * rangeSpec.step
    // Stabilize binary floating-point drift (e.g. 0.30000000000000004).
    out = Number(out.toPrecision(12))
    if (hasMin && out < rangeSpec.min) out = rangeSpec.min
    if (hasMax && out > rangeSpec.max) out = rangeSpec.max
  }

  return out
}

function looksBuiltInOrContinuity(label = '') {
  const lower = String(label || '').toLowerCase()
  return (
    lower.includes('facetime') ||
    lower.includes('macbook') ||
    lower.includes('built-in') ||
    lower.includes('continuity') ||
    lower.includes('iphone') ||
    lower.includes('desk view')
  )
}

/**
 * Inspects MediaStreamTrack capabilities without mutating the camera.
 * Never claims hardware lock support on built-in MacBooks or tracks omitting 'manual'.
 */
export function inspectTrackCapabilities(track, deviceHints = {}) {
  const caps = safeCall(track, 'getCapabilities')
  const settings = safeCall(track, 'getSettings')
  const label = deviceHints.label ?? track?.label ?? ''

  const wbModes = Array.isArray(caps.whiteBalanceMode) ? caps.whiteBalanceMode : []
  const aeModes = Array.isArray(caps.exposureMode) ? caps.exposureMode : []

  const supportsManualAwb = wbModes.includes('manual')
  const supportsManualAe = aeModes.includes('manual')
  const supportsColorTemperature = Boolean(
    caps.colorTemperature &&
      typeof caps.colorTemperature === 'object' &&
      typeof caps.colorTemperature.min === 'number' &&
      typeof caps.colorTemperature.max === 'number'
  )
  const supportsExposureTime = Boolean(
    caps.exposureTime &&
      typeof caps.exposureTime === 'object' &&
      typeof caps.exposureTime.min === 'number' &&
      typeof caps.exposureTime.max === 'number'
  )
  const supportsIso = Boolean(
    caps.iso &&
      typeof caps.iso === 'object' &&
      typeof caps.iso.min === 'number' &&
      typeof caps.iso.max === 'number'
  )

  let transportClass = 'builtin_or_non_uvc'
  if (supportsManualAwb && (supportsColorTemperature || supportsExposureTime)) {
    transportClass = 'external_uvc_capable'
  } else if (supportsManualAwb || supportsManualAe) {
    transportClass = looksBuiltInOrContinuity(label)
      ? 'safari_or_avfoundation_limited'
      : 'partial_manual_capable'
  }

  return {
    schemaVersion: SCHEMA_VERSION,
    label,
    supportsManualAwb,
    supportsManualAe,
    supportsColorTemperature,
    supportsExposureTime,
    supportsIso,
    transportClass,
    claimedHardwareLockPossible: supportsManualAwb || supportsManualAe,
    downstreamAwbGuardRequired: true,
    capabilities: caps,
    settings,
  }
}

/**
 * Capability-gated non-fatal ISP lock via `applyConstraints({ advanced: [adv] })`.
 * Preserves current settled colorTemperature/exposureTime/iso and verifies lock
 * strictly via post-apply `track.getSettings()` readback.
 */
export async function tryLockTrackIsp(
  track,
  { lockWhiteBalance = true, lockExposure = true, deviceHints = {} } = {}
) {
  const inspection = inspectTrackCapabilities(track, deviceHints)
  const caps = inspection.capabilities
  const before = inspection.settings

  const adv = {}

  if (lockWhiteBalance && inspection.supportsManualAwb) {
    adv.whiteBalanceMode = 'manual'
    if (inspection.supportsColorTemperature && typeof before.colorTemperature === 'number') {
      const clamped = clampAndQuantize(before.colorTemperature, caps.colorTemperature)
      if (clamped !== undefined) adv.colorTemperature = clamped
    }
  }

  if (lockExposure && inspection.supportsManualAe) {
    adv.exposureMode = 'manual'
    if (inspection.supportsExposureTime && typeof before.exposureTime === 'number') {
      const clamped = clampAndQuantize(before.exposureTime, caps.exposureTime)
      if (clamped !== undefined) adv.exposureTime = clamped
    }
    if (inspection.supportsIso && typeof before.iso === 'number') {
      const clamped = clampAndQuantize(before.iso, caps.iso)
      if (clamped !== undefined) adv.iso = clamped
    }
  }

  if (Object.keys(adv).length === 0 || !track || typeof track.applyConstraints !== 'function') {
    return {
      schemaVersion: SCHEMA_VERSION,
      supported: false,
      awbLocked: false,
      aeLocked: false,
      verifiedByReadback: false,
      downstreamAwbGuardRequired: true,
      transportClass: inspection.transportClass,
      claimedLockStatus: 'unsupported_builtin_or_non_uvc',
      reason: 'Track does not advertise manual whiteBalanceMode/exposureMode capabilities.',
      appliedConstraints: null,
      before,
      after: before,
      error: null,
    }
  }

  const constraintPayload = { advanced: [adv] }
  try {
    await track.applyConstraints(constraintPayload)
    const after = safeCall(track, 'getSettings')
    const awbLocked = Boolean(adv.whiteBalanceMode === 'manual' && after.whiteBalanceMode === 'manual')
    const aeLocked = Boolean(adv.exposureMode === 'manual' && after.exposureMode === 'manual')
    const verifiedByReadback = awbLocked || aeLocked

    let claimedLockStatus = 'readback_unconfirmed'
    if (awbLocked && aeLocked) {
      claimedLockStatus = 'awb_and_ae_locked'
    } else if (awbLocked) {
      claimedLockStatus = 'awb_only_locked'
    } else if (aeLocked) {
      claimedLockStatus = 'ae_only_locked'
    }

    const reason = verifiedByReadback
      ? 'Manual ISP lock verified via post-apply getSettings() readback; downstream AWB step guard remains active.'
      : 'applyConstraints succeeded but getSettings() did not confirm manual mode; refusing to claim hardware lock.'

    return {
      schemaVersion: SCHEMA_VERSION,
      supported: true,
      awbLocked,
      aeLocked,
      verifiedByReadback,
      downstreamAwbGuardRequired: true,
      transportClass: inspection.transportClass,
      claimedLockStatus,
      reason,
      appliedConstraints: constraintPayload,
      before,
      after,
      error: null,
    }
  } catch (err) {
    return {
      schemaVersion: SCHEMA_VERSION,
      supported: true,
      awbLocked: false,
      aeLocked: false,
      verifiedByReadback: false,
      downstreamAwbGuardRequired: true,
      transportClass: inspection.transportClass,
      claimedLockStatus: 'apply_failed',
      reason: 'applyConstraints rejected; falling back gracefully without hardware lock.',
      appliedConstraints: constraintPayload,
      before,
      after: safeCall(track, 'getSettings'),
      error: err?.name || String(err),
    }
  }
}

/**
 * Cleanly restores continuous auto white balance and auto exposure on session stop
 * so external UVC cameras are not left stuck in manual mode for other apps.
 */
export async function unlockTrackIsp(track) {
  if (!track || typeof track.applyConstraints !== 'function') {
    return { restored: false, appliedConstraints: null, error: null }
  }
  const caps = safeCall(track, 'getCapabilities')
  const adv = {}
  if (Array.isArray(caps.whiteBalanceMode) && caps.whiteBalanceMode.includes('continuous')) {
    adv.whiteBalanceMode = 'continuous'
  }
  if (Array.isArray(caps.exposureMode) && caps.exposureMode.includes('continuous')) {
    adv.exposureMode = 'continuous'
  }
  if (Object.keys(adv).length === 0) {
    return { restored: false, appliedConstraints: null, error: null }
  }
  const constraintPayload = { advanced: [adv] }
  try {
    await track.applyConstraints(constraintPayload)
    const after = safeCall(track, 'getSettings')
    const wbOk = !adv.whiteBalanceMode || after.whiteBalanceMode === 'continuous'
    const aeOk = !adv.exposureMode || after.exposureMode === 'continuous'
    return { restored: wbOk && aeOk, appliedConstraints: constraintPayload, error: null }
  } catch (err) {
    return { restored: false, appliedConstraints: constraintPayload, error: err?.name || String(err) }
  }
}
