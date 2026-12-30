// Real-time session telemetry matching MirrXor.app categories:
// Fresh / Warm-up / Withheld / Lost seconds, top withhold cause, live SNR,
// Watch evaluation pair count, provisional MAE & bias, active model name, FPS,
// and unified preflight telemetry (0.015 bppf capture quality, V1-V4 flicker veto,
// dark-skin-safe calibrated CG1-CG6 lighting/screen-glow, and opt-in KLT ROI tracking).
import { evaluateBrowserCapture } from "./compression_guard.mjs";

export const WITHHOLD_CAUSE_LABELS = Object.freeze({
  awb_step: "awb step",
  color_jump: "awb step",
  motion: "motion",
  cut: "motion",
  scene_cut: "motion",
  seat_swap: "motion",
  low_inliers: "motion",
  outside_band: "outside band",
  edge: "outside band",
  weak_signal: "weak signal",
  weak_peak: "weak signal",
  competing_peak: "weak signal",
  weak_consensus: "weak signal",
  pos_disagreement: "weak signal",
  unstable: "weak signal",
  flat: "weak signal",
  temporal_noise: "weak signal",
  spatial_correlation: "weak signal",
  stale_chroma: "weak signal",
  no_face: "no face",
  face: "no face",
  multiple_faces: "no face",
  occlusion: "no face",
  blank_frame: "no face",
  lighting: "lighting",
  flicker_bg_peak: "lighting",
  flicker_bg_msc: "lighting",
  flicker_rs_banding: "lighting",
  low_light: "lighting",
  specular_clip: "lighting",
  spectral_tilt: "lighting",
  monitor_glow: "lighting",
  spatial_lighting_gradient: "lighting",
  loop: "repeated frames",
  repeated_frame: "repeated frames",
  clock_drift: "clock drift",
  non_finite_input: "weak signal",
  non_finite_score: "weak signal",
});

export function normalizeWithholdCause(reason) {
  if (!reason) return "weak signal";
  const key = String(reason).trim().toLowerCase();
  return WITHHOLD_CAUSE_LABELS[key] || "other";
}

export function formatDuration(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return m + ":" + String(rem).padStart(2, "0");
}

const MAX_TICK_STEP_SEC = 5;

export class SessionStats {
  constructor(nowFn = () => performance.now()) {
    this._now = nowFn;
    this.reset();
  }

  reset(modelName = "POS") {
    this._active = false;
    this._lastTickMs = null;
    this._category = null; // "fresh" | "warmup" | "withheld" | "lost"
    this._cause = null;
    this.freshSec = 0;
    this.warmupSec = 0;
    this.withheldSec = 0;
    this.lostSec = 0;
    this.causeSeconds = Object.create(null);
    this.snrDb = null;
    this._snrSum = 0;
    this._snrCount = 0;
    this.fps = 0;
    this.faceLocked = false;
    this.faceConfidence = 0;
    this.motionPx = 0;
    this.trackerMode = "guide";
    this.kltEnabled = false;
    this.trackerResets = 0;
    this.modelName = modelName || "POS";
    this.watchPairs = 0;
    this._absErrSum = 0;
    this._signedErrSum = 0;
    this._pairedKeys = new Set();
    this.captureMode = "standby";
    this.captureVerdict = "standby";
    this.captureWidth = null;
    this.captureHeight = null;
    this.captureBppf = null;
    this.captureLabel = "Standby";
    this.captureWarnings = [];
    this.captureRejections = [];
    this.flickerStatus = "standby";
    this.flickerVetoCount = 0;
    this.flickerVfrDanger = false;
    this.flickerBgPatches = 0;
    this.flickerTriggers = [];
    this.flickerBgMsc = null;
    this.flickerRsRatio = null;
    this.cgPolicy = "calibrated";
    this.cgStatus = "standby";
    this.cgReason = "none";
    this.cgHeadline = "Standby";
    this.cgMessage = "";
    this.cgReasons = [];
    this.cgAdvisories = [];
    this.cgAdaptiveMode = "standard_pos";
    this.cgBgVisible = null;
    this.cgWindows = 0;
    this.cgFlaggedWindows = 0;
    this.cgGlowWindows = 0;
  }

  updateCapture(captureSpec) {
    if (!captureSpec || typeof captureSpec !== "object") return null;
    const evaluation = evaluateBrowserCapture(captureSpec);
    this.captureMode = evaluation.pipeline;
    this.captureVerdict = evaluation.verdict;
    this.captureWidth = evaluation.width;
    this.captureHeight = evaluation.height;
    this.captureBppf =
      typeof evaluation.bppf === "number" && Number.isFinite(evaluation.bppf)
        ? Math.round(evaluation.bppf * 10000) / 10000
        : null;
    this.captureLabel = evaluation.label;
    this.captureWarnings = evaluation.warnings;
    this.captureRejections = evaluation.rejections;
    return evaluation;
  }

  setModelName(name) {
    if (typeof name === "string" && name.trim()) {
      this.modelName = name.trim().slice(0, 48);
    }
  }

  start(modelName = this.modelName) {
    this.reset(modelName);
    this._active = true;
    this._lastTickMs = this._now();
    this._category = "warmup";
    this._cause = null;
    this.flickerStatus = "checking";
  }

  stop() {
    this.tick();
    this._active = false;
    this._lastTickMs = null;
  }

  _accumulate(nowMs) {
    if (!this._active || this._lastTickMs == null || !this._category) {
      this._lastTickMs = nowMs;
      return;
    }
    const rawDelta = (nowMs - this._lastTickMs) / 1000;
    this._lastTickMs = nowMs;
    if (!Number.isFinite(rawDelta) || rawDelta <= 0) return;
    const dt = Math.min(MAX_TICK_STEP_SEC, rawDelta);
    if (this._category === "fresh") this.freshSec += dt;
    else if (this._category === "warmup") this.warmupSec += dt;
    else if (this._category === "withheld") {
      this.withheldSec += dt;
      const label = this._cause || "weak signal";
      this.causeSeconds[label] = (this.causeSeconds[label] || 0) + dt;
    } else if (this._category === "lost") {
      this.lostSec += dt;
    }
  }

  tick(nowMs = this._now()) {
    this._accumulate(nowMs);
  }

  onCameraState(state, nowMs = this._now()) {
    if (!this._active) return;
    this._accumulate(nowMs);
    if (state === "starting" || state === "running" || state === "warming") {
      this._category = "warmup";
      this._cause = null;
    } else if (state === "stale" || state === "error") {
      this._category = "lost";
      this._cause = null;
    }
  }

  onReading(reading, nowMs = this._now()) {
    if (!this._active || !reading) return;
    this._accumulate(nowMs);

    if (typeof reading.model === "string" && reading.model.trim()) {
      this.setModelName(reading.model);
    }
    if (Number.isFinite(reading.fps) && reading.fps >= 0) {
      this.fps = Math.round(reading.fps * 10) / 10;
    }
    if (typeof reading.faceLocked === "boolean") {
      this.faceLocked = reading.faceLocked;
    }
    if (Number.isFinite(reading.faceConfidence)) {
      this.faceConfidence = reading.faceConfidence;
    }
    if (Number.isFinite(reading.motionPx)) {
      this.motionPx = reading.motionPx;
    }
    if (typeof reading.trackerMode === "string") {
      this.trackerMode = reading.trackerMode;
    }
    if (typeof reading.kltEnabled === "boolean") {
      this.kltEnabled = reading.kltEnabled;
    }
    if (Number.isInteger(reading.trackerResets) && reading.trackerResets >= 0) {
      this.trackerResets = Math.max(this.trackerResets, reading.trackerResets);
    }
    if (Number.isFinite(reading.snrDb)) {
      this.snrDb = Math.round(reading.snrDb * 10) / 10;
      this._snrSum += reading.snrDb;
      this._snrCount += 1;
    }
    if (reading.capture) {
      this.updateCapture(reading.capture);
    }
    if (reading.flicker && typeof reading.flicker === "object") {
      const flk = reading.flicker;
      if (typeof flk.status === "string") this.flickerStatus = flk.status;
      if (flk.vetoed) this.flickerVetoCount += 1;
      const meta = flk.metadata || {};
      if (typeof meta.vfrDanger === "boolean") this.flickerVfrDanger = meta.vfrDanger;
      if (Array.isArray(meta.bgValidPatches)) {
        this.flickerBgPatches = meta.bgValidPatches.length;
      }
      this.flickerTriggers = Array.isArray(flk.triggers) ? [...flk.triggers] : [];
      this.flickerBgMsc = Number.isFinite(meta.bgMscAtBpm) ? meta.bgMscAtBpm : null;
      this.flickerRsRatio = Number.isFinite(meta.rsBandSnrAtBpm)
        ? meta.rsBandSnrAtBpm
        : null;
    }
    if (reading.lighting && typeof reading.lighting === "object") {
      const cg = reading.lighting;
      const sev =
        cg.severity === "ok" ||
        cg.severity === "info" ||
        cg.severity === "warn" ||
        cg.severity === "block"
          ? cg.severity
          : "ok";
      const reasons = Array.isArray(cg.reasons)
        ? cg.reasons.filter((r) => typeof r === "string")
        : [];
      this.cgPolicy = "calibrated";
      this.cgStatus = sev;
      this.cgReason = reasons[0] || "none";
      this.cgHeadline =
        typeof cg.headline === "string" && cg.headline.trim()
          ? cg.headline.trim().slice(0, 64)
          : "Lighting good";
      this.cgMessage =
        typeof cg.message === "string" && cg.message.trim()
          ? cg.message.trim().slice(0, 120)
          : "";
      this.cgReasons = reasons;
      this.cgAdvisories = Array.isArray(cg.advisories)
        ? cg.advisories.filter((a) => typeof a === "string")
        : [];
      this.cgAdaptiveMode =
        cg.adaptiveMode === "cg3_tier1_pos_plus_gr"
          ? "cg3_tier1_pos_plus_gr"
          : "standard_pos";
      this.cgBgVisible =
        typeof cg.bgVisible === "boolean" ? cg.bgVisible : null;
      this.cgWindows += 1;
      if (cg.accepted === false) this.cgFlaggedWindows += 1;
      if (reasons.includes("monitor_glow")) this.cgGlowWindows += 1;
    }

    const st = reading.status;
    if (st === "ready" && Number.isFinite(reading.bpm)) {
      this._category = "fresh";
      this._cause = null;
    } else if (st === "warming") {
      this._category = "warmup";
      this._cause = null;
    } else if (st === "unreliable" || st === "loop") {
      this._category = "withheld";
      this._cause = normalizeWithholdCause(reading.reason || (st === "loop" ? "loop" : "weak_signal"));
    } else if (st === "stale" || st === "error") {
      this._category = "lost";
      this._cause = null;
    }
  }

  // Record an aligned Watch vs Camera evaluation pair (excluding manual entries).
  recordWatchPair(cameraBpm, watchBpm, pairKey = null) {
    if (!Number.isFinite(cameraBpm) || !Number.isFinite(watchBpm)) return false;
    if (pairKey != null) {
      if (this._pairedKeys.has(pairKey)) return false;
      this._pairedKeys.add(pairKey);
    }
    const diff = cameraBpm - watchBpm;
    this.watchPairs += 1;
    this._absErrSum += Math.abs(diff);
    this._signedErrSum += diff;
    return true;
  }

  get topWithholdCause() {
    let bestCause = "none";
    let bestSec = 0;
    for (const [cause, sec] of Object.entries(this.causeSeconds)) {
      if (sec > bestSec) {
        bestSec = sec;
        bestCause = cause;
      }
    }
    return bestCause;
  }

  get maeBpm() {
    if (this.watchPairs === 0) return null;
    return Math.round((this._absErrSum / this.watchPairs) * 10) / 10;
  }

  get biasBpm() {
    if (this.watchPairs === 0) return null;
    return Math.round((this._signedErrSum / this.watchPairs) * 10) / 10;
  }

  get meanSnrDb() {
    if (this._snrCount === 0) return this.snrDb;
    return Math.round((this._snrSum / this._snrCount) * 10) / 10;
  }

  // Compact aggregate numeric summary safe for Settings UI, CSV export, and consented feedback reports.
  snapshot(nowMs = this._now()) {
    if (this._active) this._accumulate(nowMs);
    return {
      freshSec: Math.round(this.freshSec * 10) / 10,
      warmupSec: Math.round(this.warmupSec * 10) / 10,
      withheldSec: Math.round(this.withheldSec * 10) / 10,
      lostSec: Math.round(this.lostSec * 10) / 10,
      topWithholdCause: this.topWithholdCause,
      snrDb: this.snrDb,
      watchPairs: this.watchPairs,
      maeBpm: this.maeBpm,
      biasBpm: this.biasBpm,
      modelName: this.modelName,
      fps: this.fps,
      captureMode: this.captureMode,
      captureVerdict: this.captureVerdict,
      captureWidth: this.captureWidth,
      captureHeight: this.captureHeight,
      captureBppf: this.captureBppf,
      flickerStatus: this.flickerStatus,
      flickerVetoCount: this.flickerVetoCount,
      flickerVfrDanger: this.flickerVfrDanger,
      flickerBgPatches: this.flickerBgPatches,
      cgPolicy: this.cgPolicy,
      cgStatus: this.cgStatus,
      cgReason: this.cgReason,
      cgBgVisible: this.cgBgVisible,
      cgWindows: this.cgWindows,
      cgFlaggedWindows: this.cgFlaggedWindows,
      cgGlowWindows: this.cgGlowWindows,
      trackerMode: this.trackerMode,
      trackerResets: this.trackerResets,
    };
  }

  flickerSnapshot() {
    return {
      status: this.flickerStatus,
      vetoCount: this.flickerVetoCount,
      vfrDanger: this.flickerVfrDanger,
      bgPatches: this.flickerBgPatches,
      triggers: [...this.flickerTriggers],
      bgMsc: this.flickerBgMsc,
      rsRatio: this.flickerRsRatio,
    };
  }
}
