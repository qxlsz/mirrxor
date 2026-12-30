import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildPortableCaptureConstraints,
  inspectTrackCapabilities,
  tryLockTrackIsp,
  unlockTrackIsp,
} from './uvc_constraints.mjs'

function makeMockTrack({
  label = 'Mock Camera',
  capabilities = {},
  settings = {},
  onApply = null,
} = {}) {
  let currentSettings = { ...settings }
  const appliedHistory = []
  return {
    label,
    appliedHistory,
    getCapabilities() {
      return { ...capabilities }
    },
    getSettings() {
      return { ...currentSettings }
    },
    async applyConstraints(constraints) {
      appliedHistory.push(constraints)
      if (typeof onApply === 'function') {
        currentSettings = await onApply(constraints, currentSettings)
      } else if (constraints?.advanced?.[0]) {
        currentSettings = { ...currentSettings, ...constraints.advanced[0] }
      }
    },
  }
}

test('T-J1 portable getUserMedia constraints never emit exact AWB/AE locks', () => {
  const constraints = buildPortableCaptureConstraints({ width: 640, height: 480, frameRate: 30 })
  assert.equal(constraints.audio, false)
  assert.equal(constraints.video.facingMode, 'user')
  assert.deepEqual(constraints.video.width, { ideal: 640 })
  assert.deepEqual(constraints.video.height, { ideal: 480 })
  assert.deepEqual(constraints.video.frameRate, { ideal: 30, max: 30 })
  assert.equal('whiteBalanceMode' in constraints.video, false)
  assert.equal('exposureMode' in constraints.video, false)
  assert.equal(JSON.stringify(constraints).includes('"exact"'), false)
})

test('T-J2 built-in Apple Silicon MacBook in Chrome never calls applyConstraints or claims lock', async () => {
  const track = makeMockTrack({
    label: 'FaceTime HD Camera (Built-in)',
    capabilities: { width: { min: 1, max: 1920 }, height: { min: 1, max: 1080 }, frameRate: { min: 1, max: 30 } },
    settings: { width: 640, height: 480, frameRate: 30 },
  })
  const res = await tryLockTrackIsp(track)
  assert.equal(track.appliedHistory.length, 0)
  assert.equal(res.supported, false)
  assert.equal(res.awbLocked, false)
  assert.equal(res.aeLocked, false)
  assert.equal(res.verifiedByReadback, false)
  assert.equal(res.downstreamAwbGuardRequired, true)
  assert.equal(res.claimedLockStatus, 'unsupported_builtin_or_non_uvc')
})

test('T-J3 external Logitech Brio in Chrome locks manual AWB + AE preserving settled values', async () => {
  const track = makeMockTrack({
    label: 'Logitech BRIO (046d:085e)',
    capabilities: {
      whiteBalanceMode: ['continuous', 'manual'],
      colorTemperature: { min: 2000, max: 7500, step: 50 },
      exposureMode: ['continuous', 'manual'],
      exposureTime: { min: 3, max: 2047, step: 1 },
    },
    settings: {
      whiteBalanceMode: 'continuous',
      colorTemperature: 4600,
      exposureMode: 'continuous',
      exposureTime: 166,
    },
  })
  const res = await tryLockTrackIsp(track)
  assert.equal(track.appliedHistory.length, 1)
  assert.deepEqual(track.appliedHistory[0], {
    advanced: [
      {
        whiteBalanceMode: 'manual',
        colorTemperature: 4600,
        exposureMode: 'manual',
        exposureTime: 166,
      },
    ],
  })
  assert.equal(res.supported, true)
  assert.equal(res.awbLocked, true)
  assert.equal(res.aeLocked, true)
  assert.equal(res.verifiedByReadback, true)
  assert.equal(res.downstreamAwbGuardRequired, true)
  assert.equal(res.transportClass, 'external_uvc_capable')
  assert.equal(res.claimedLockStatus, 'awb_and_ae_locked')
})

test('T-J4 range clamping and step quantization protect UVC firmware constraints', async () => {
  const track = makeMockTrack({
    label: 'Logitech C920',
    capabilities: {
      whiteBalanceMode: ['continuous', 'manual'],
      colorTemperature: { min: 2800, max: 6500, step: 50 },
      exposureMode: ['continuous', 'manual'],
      exposureTime: { min: 10, max: 1000, step: 5 },
    },
    settings: {
      whiteBalanceMode: 'continuous',
      colorTemperature: 9200, // Above max -> clamp to 6500
      exposureMode: 'continuous',
      exposureTime: 167, // Off-step -> quantize to 165
    },
  })
  const res = await tryLockTrackIsp(track)
  assert.deepEqual(res.appliedConstraints, {
    advanced: [
      {
        whiteBalanceMode: 'manual',
        colorTemperature: 6500,
        exposureMode: 'manual',
        exposureTime: 165,
      },
    ],
  })
  assert.equal(res.awbLocked, true)
  assert.equal(res.aeLocked, true)
})

test('T-J5 Safari 17.4-26 stale or ignored readback never falsely claims AWB lock', async () => {
  const track = makeMockTrack({
    label: 'MacBook Pro Camera',
    capabilities: {
      whiteBalanceMode: ['continuous', 'manual'],
    },
    settings: {
      whiteBalanceMode: 'continuous',
    },
    // Simulate Safari accepting applyConstraints without actually locking ISP whiteBalanceMode.
    onApply: async (_constraints, prev) => ({ ...prev, whiteBalanceMode: 'continuous' }),
  })
  const res = await tryLockTrackIsp(track)
  assert.equal(res.supported, true)
  assert.equal(res.awbLocked, false)
  assert.equal(res.aeLocked, false)
  assert.equal(res.verifiedByReadback, false)
  assert.equal(res.claimedLockStatus, 'readback_unconfirmed')
  assert.equal(res.transportClass, 'safari_or_avfoundation_limited')
  assert.equal(res.downstreamAwbGuardRequired, true)
})

test('T-J6 partial capability locks AWB only without injecting unsupported exposureMode', async () => {
  const track = makeMockTrack({
    label: 'USB Webcam Partial',
    capabilities: {
      whiteBalanceMode: ['continuous', 'manual'],
      colorTemperature: { min: 2800, max: 6500, step: 10 },
    },
    settings: {
      whiteBalanceMode: 'continuous',
      colorTemperature: 5000,
    },
  })
  const res = await tryLockTrackIsp(track)
  assert.deepEqual(res.appliedConstraints, {
    advanced: [{ whiteBalanceMode: 'manual', colorTemperature: 5000 }],
  })
  assert.equal(res.awbLocked, true)
  assert.equal(res.aeLocked, false)
  assert.equal(res.claimedLockStatus, 'awb_only_locked')
})

test('T-J7 applyConstraints throwing OverconstrainedError recovers non-fatally', async () => {
  const track = makeMockTrack({
    label: 'External UVC Camera',
    capabilities: {
      whiteBalanceMode: ['continuous', 'manual'],
      colorTemperature: { min: 2800, max: 6500, step: 10 },
    },
    settings: { whiteBalanceMode: 'continuous', colorTemperature: 4500 },
    onApply: async () => {
      const err = new Error('Constraint rejected')
      err.name = 'OverconstrainedError'
      throw err
    },
  })
  const res = await tryLockTrackIsp(track)
  assert.equal(res.supported, true)
  assert.equal(res.awbLocked, false)
  assert.equal(res.aeLocked, false)
  assert.equal(res.verifiedByReadback, false)
  assert.equal(res.claimedLockStatus, 'apply_failed')
  assert.equal(res.error, 'OverconstrainedError')
  assert.equal(res.downstreamAwbGuardRequired, true)
})

test('T-J8 legacy browser missing getCapabilities and getSettings does not throw', async () => {
  const legacyTrack = { label: 'Legacy Cam' }
  const info = inspectTrackCapabilities(legacyTrack)
  assert.equal(info.supportsManualAwb, false)
  assert.equal(info.claimedHardwareLockPossible, false)

  const res = await tryLockTrackIsp(legacyTrack)
  assert.equal(res.supported, false)
  assert.equal(res.awbLocked, false)
  assert.equal(res.error, null)
})

test('T-J9 Continuity Camera omitting manual modes refuses to claim UVC lock', () => {
  const track = makeMockTrack({
    label: 'iPhone Continuity Camera',
    capabilities: { width: { min: 1, max: 1920 }, frameRate: { min: 1, max: 60 } },
    settings: { width: 1280, height: 720, frameRate: 30 },
  })
  const info = inspectTrackCapabilities(track, { label: 'iPhone Continuity Camera' })
  assert.equal(info.supportsManualAwb, false)
  assert.equal(info.supportsManualAe, false)
  assert.equal(info.claimedHardwareLockPossible, false)
  assert.equal(info.transportClass, 'builtin_or_non_uvc')
  assert.equal(info.downstreamAwbGuardRequired, true)
})

test('T-J10 unlockTrackIsp cleanly restores continuous modes on teardown', async () => {
  const track = makeMockTrack({
    label: 'Logitech BRIO',
    capabilities: {
      whiteBalanceMode: ['continuous', 'manual'],
      exposureMode: ['continuous', 'manual'],
    },
    settings: {
      whiteBalanceMode: 'manual',
      exposureMode: 'manual',
    },
  })
  const res = await unlockTrackIsp(track)
  assert.equal(res.restored, true)
  assert.deepEqual(res.appliedConstraints, {
    advanced: [{ whiteBalanceMode: 'continuous', exposureMode: 'continuous' }],
  })
  assert.equal(track.getSettings().whiteBalanceMode, 'continuous')
  assert.equal(track.getSettings().exposureMode, 'continuous')
})
