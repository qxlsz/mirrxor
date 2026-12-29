"""Pure-stdlib facial rPPG respiratory estimators and cross-cue disagreement veto.

Implements:
  - POS (Wang et al. 2017) facial cardiac rPPG waveform extraction
  - `rppg_riiv`: Respiratory-Induced Intensity Variation (green DC baseline)
  - `rppg_riav`: Respiratory-Induced Amplitude Variation (beat-to-beat pulse height)
  - `rppg_rsa`: Respiratory Sinus Arrhythmia / RIFV (beat-to-beat IBI modulation)
  - `rppg_consensus`: Charlton/Karlen-style 2-of-3 rPPG agreement fusion
  - `fusion_strict_veto`: Strict cross-cue optical-motion + rPPG disagreement veto
  - `fusion_fallback_veto`: Secondary ablation with single-cue fallback when one abstains

Also wraps `experiments.respiration.estimator.estimate_motion_abstention_hybrid`
(read-only reuse of 2bd6e83 frozen 3-ROI and 4-ROI motion baselines).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from experiments.respiration.estimator import (
        MotionAbstentionConfig,
        estimate_motion_abstention_hybrid,
    )
except ImportError:
    import sys
    from pathlib import Path

    _REPO_ROOT = Path(__file__).resolve().parents[2]
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from experiments.respiration.estimator import (
        MotionAbstentionConfig,
        estimate_motion_abstention_hybrid,
    )

try:
    from .protocol import FusionConfig, RPPGRespirationConfig
    from .signal_ops import (
        detect_systolic_peaks_and_troughs,
        estimate_cardiac_hr_and_snr,
        filter_valid_ibis,
        goertzel_hann_spectrum,
        mean_val,
        resample_linear,
        spectral_concentration,
        std_val,
        zero_phase_bandpass,
    )
except ImportError:
    from protocol import FusionConfig, RPPGRespirationConfig  # type: ignore[no-redef]
    from signal_ops import (  # type: ignore[no-redef]
        detect_systolic_peaks_and_troughs,
        estimate_cardiac_hr_and_snr,
        filter_valid_ibis,
        goertzel_hann_spectrum,
        mean_val,
        resample_linear,
        spectral_concentration,
        std_val,
        zero_phase_bandpass,
    )


@dataclass(frozen=True)
class CardiacExtractionResult:
    """Shared POS cardiac extraction & beat-detection state for RIAV/RSA."""

    valid: bool
    reasons: Tuple[str, ...]
    fps: float
    hr_bpm: float
    pulse_snr_db: float
    cardiac_concentration: float
    pulse_signal: Tuple[float, ...]
    peak_times_s: Tuple[float, ...]
    peak_amplitudes: Tuple[float, ...]
    valid_ibi_times_s: Tuple[float, ...]
    valid_ibis_s: Tuple[float, ...]
    ibi_outlier_frac: float


def _check_rgb_structural_gates(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig,
) -> Tuple[List[str], float]:
    reasons: List[str] = []
    n = len(timestamps_s)
    if n != len(rgb_series) or n < 60:
        return ["insufficient_frames"], 0.0
    dts = [timestamps_s[i] - timestamps_s[i - 1] for i in range(1, n)]
    if any(dt <= 0.0 for dt in dts):
        reasons.append("nonmonotonic_timestamps")
    if max(dts) > config.max_gap_s:
        reasons.append("timestamp_gap")
    duration_s = timestamps_s[-1] - timestamps_s[0]
    if duration_s < config.min_duration_s:
        reasons.append("short_window")
    fps = (n - 1) / duration_s if duration_s > 0 else 0.0
    if fps < 12.0:
        reasons.append("low_fps")
    if reasons:
        return reasons, fps

    # Check frozen RGB signal
    frozen = 0
    for i in range(1, n):
        r0, g0, b0 = rgb_series[i - 1]
        r1, g1, b1 = rgb_series[i]
        if abs(r1 - r0) < 1e-7 and abs(g1 - g0) < 1e-7 and abs(b1 - b0) < 1e-7:
            frozen += 1
    if frozen / max(1, n - 1) > 0.80:
        reasons.append("frozen_video")
    return reasons, fps


def extract_pos_cardiac(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
) -> CardiacExtractionResult:
    """Extract cardiac pulse waveform via Wang et al. (2017) POS projection."""
    reasons, fps = _check_rgb_structural_gates(timestamps_s, rgb_series, config)
    if reasons:
        return CardiacExtractionResult(
            valid=False,
            reasons=tuple(reasons),
            fps=fps,
            hr_bpm=0.0,
            pulse_snr_db=-40.0,
            cardiac_concentration=0.0,
            pulse_signal=(),
            peak_times_s=(),
            peak_amplitudes=(),
            valid_ibi_times_s=(),
            valid_ibis_s=(),
            ibi_outlier_frac=1.0,
        )

    n = len(rgb_series)
    rs = [p[0] for p in rgb_series]
    gs = [p[1] for p in rgb_series]
    bs = [p[2] for p in rgb_series]

    if min(mean_val(rs), mean_val(gs), mean_val(bs)) <= 1.0:
        return CardiacExtractionResult(
            valid=False,
            reasons=("dark_or_empty_roi",),
            fps=fps,
            hr_bpm=0.0,
            pulse_snr_db=-40.0,
            cardiac_concentration=0.0,
            pulse_signal=(),
            peak_times_s=(),
            peak_amplitudes=(),
            valid_ibi_times_s=(),
            valid_ibis_s=(),
            ibi_outlier_frac=1.0,
        )

    # Windowed POS overlap-add (Wang et al. 2017, Algorithm 1)
    win_len = max(12, int(round(config.pos_window_s * fps)))
    h = [0.0] * n
    counts = [0.0] * n
    stride = max(1, win_len // 4)

    for start in range(0, n, stride):
        end = min(n, start + win_len)
        if end - start < 8:
            break
        mr = mean_val(rs[start:end])
        mg = mean_val(gs[start:end])
        mb = mean_val(bs[start:end])
        if mr <= 1e-6 or mg <= 1e-6 or mb <= 1e-6:
            continue

        s1: List[float] = []
        s2: List[float] = []
        for i in range(start, end):
            rn = rs[i] / mr - 1.0
            gn = gs[i] / mg - 1.0
            bn = bs[i] / mb - 1.0
            # POS projection matrix: [[0, 1, -1], [-2, 1, 1]]
            s1.append(gn - bn)
            s2.append(gn + bn - 2.0 * rn)

        std1 = std_val(s1)
        std2 = std_val(s2)
        alpha = (std1 / std2) if std2 > 1e-12 else 0.0
        seg = [a + alpha * b for a, b in zip(s1, s2)]
        seg_m = mean_val(seg)
        for k, val in enumerate(seg):
            idx = start + k
            h[idx] += val - seg_m
            counts[idx] += 1.0

    pos_raw = [h[i] / counts[i] if counts[i] > 0.0 else 0.0 for i in range(n)]
    pulse = zero_phase_bandpass(
        pos_raw, fs=fps, low_hz=config.cardiac_min_hz, high_hz=config.cardiac_max_hz
    )

    hr_bpm, snr_db, cardiac_conc = estimate_cardiac_hr_and_snr(
        pulse, fs=fps, min_hz=config.cardiac_min_hz, max_hz=config.cardiac_max_hz
    )

    qc_reasons: List[str] = []
    if snr_db < config.min_pulse_snr_db:
        qc_reasons.append("low_pulse_snr")
    if cardiac_conc < config.min_cardiac_concentration:
        qc_reasons.append("low_cardiac_concentration")

    peak_times, peak_vals, trough_vals = detect_systolic_peaks_and_troughs(
        timestamps_s, pulse, fs=fps, hr_bpm_est=hr_bpm
    )
    peak_amps = [pv - tv for pv, tv in zip(peak_vals, trough_vals)]
    valid_ibi_t, valid_ibis, outlier_frac = filter_valid_ibis(peak_times)

    if len(valid_ibis) < config.min_valid_beats:
        qc_reasons.append("insufficient_valid_beats")
    if outlier_frac > config.max_ibi_outlier_frac:
        qc_reasons.append("high_ibi_outlier_rate")

    return CardiacExtractionResult(
        valid=(len(qc_reasons) == 0),
        reasons=tuple(qc_reasons),
        fps=fps,
        hr_bpm=round(hr_bpm, 2),
        pulse_snr_db=round(snr_db, 2),
        cardiac_concentration=round(cardiac_conc, 3),
        pulse_signal=tuple(pulse),
        peak_times_s=tuple(peak_times),
        peak_amplitudes=tuple(peak_amps),
        valid_ibi_times_s=tuple(valid_ibi_t),
        valid_ibis_s=tuple(valid_ibis),
        ibi_outlier_frac=round(outlier_frac, 3),
    )


def _peak_resp_from_series(
    series: Sequence[float],
    fs: float,
    config: RPPGRespirationConfig,
) -> Tuple[Optional[float], float, List[str]]:
    """Compute dominant respiratory BPM and spectral concentration in [6, 30] bpm."""
    freqs, powers = goertzel_hann_spectrum(
        series,
        fs=fs,
        min_hz=config.resp_min_bpm / 60.0,
        max_hz=config.resp_max_bpm / 60.0,
        step_hz=config.bpm_step / 60.0,
    )
    if not powers or sum(powers) <= 1e-18:
        return None, 0.0, ["flat_resp_spectrum"]
    peak_idx = max(range(len(powers)), key=lambda i: powers[i])
    conc = spectral_concentration(powers, peak_idx, half_bins=4)
    if conc < config.min_resp_concentration:
        return None, conc, ["low_resp_spectral_concentration"]
    return round(freqs[peak_idx] * 60.0, 2), round(conc, 3), []


def estimate_rppg_riiv(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
) -> Dict[str, Any]:
    """Estimate respiratory rate from green-channel baseline intensity (RIIV)."""
    reasons, fps = _check_rgb_structural_gates(timestamps_s, rgb_series, config)
    if reasons:
        return {"bpm": None, "quality": 0.0, "reasons": reasons, "diagnostics": {}}

    gs = [p[1] for p in rgb_series]
    mg = mean_val(gs)
    if mg <= 1.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["dark_or_empty_roi"], "diagnostics": {}}

    g_norm = [-(g / mg - 1.0) for g in gs]
    riiv_bp = zero_phase_bandpass(
        g_norm,
        fs=fps,
        low_hz=config.resp_min_bpm / 60.0,
        high_hz=config.resp_max_bpm / 60.0,
    )
    rms = std_val(riiv_bp)
    if rms < config.min_riiv_rms:
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["insufficient_riiv_modulation"],
            "diagnostics": {"riiv_rms": round(rms, 6)},
        }

    bpm, conc, spec_reasons = _peak_resp_from_series(riiv_bp, fs=fps, config=config)
    return {
        "bpm": bpm,
        "quality": conc if bpm is not None else 0.0,
        "reasons": spec_reasons,
        "diagnostics": {"riiv_rms": round(rms, 6), "spectral_concentration": round(conc, 3)},
    }


def estimate_rppg_riav(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
    cardiac: Optional[CardiacExtractionResult] = None,
) -> Dict[str, Any]:
    """Estimate respiratory rate from beat-to-beat cardiac pulse amplitude (RIAV)."""
    c = cardiac if cardiac is not None else extract_pos_cardiac(timestamps_s, rgb_series, config)
    diag: Dict[str, Any] = {
        "hr_bpm": c.hr_bpm,
        "pulse_snr_db": c.pulse_snr_db,
        "valid_beats": len(c.valid_ibis_s),
        "beat_nyquist_bpm": round(0.5 * c.hr_bpm, 2),
    }
    if not c.valid or len(c.peak_times_s) < config.min_valid_beats:
        return {"bpm": None, "quality": 0.0, "reasons": list(c.reasons) or ["insufficient_valid_beats"], "diagnostics": diag}

    amp_mean = mean_val(c.peak_amplitudes)
    amp_std = std_val(c.peak_amplitudes)
    amp_cv = amp_std / max(amp_mean, 1e-12)
    diag["riav_cv"] = round(amp_cv, 4)
    if amp_mean <= 1e-9 or amp_cv < config.min_riav_cv:
        return {"bpm": None, "quality": 0.0, "reasons": ["insufficient_riav_modulation"], "diagnostics": diag}

    t0 = c.peak_times_s[0]
    t1 = c.peak_times_s[-1]
    if t1 - t0 < 20.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["short_beat_span"], "diagnostics": diag}
    m = int(round((t1 - t0) * config.resample_hz)) + 1
    grid = [t0 + i / config.resample_hz for i in range(m)]
    resampled = resample_linear(c.peak_times_s, c.peak_amplitudes, grid)
    bp = zero_phase_bandpass(
        resampled,
        fs=config.resample_hz,
        low_hz=config.resp_min_bpm / 60.0,
        high_hz=config.resp_max_bpm / 60.0,
    )
    bpm, conc, spec_reasons = _peak_resp_from_series(bp, fs=config.resample_hz, config=config)
    diag["spectral_concentration"] = round(conc, 3)
    return {
        "bpm": bpm,
        "quality": conc if bpm is not None else 0.0,
        "reasons": spec_reasons,
        "diagnostics": diag,
    }


def estimate_rppg_rsa(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
    cardiac: Optional[CardiacExtractionResult] = None,
) -> Dict[str, Any]:
    """Estimate respiratory rate from beat-to-beat pulse-interval modulation (RSA/RIFV)."""
    c = cardiac if cardiac is not None else extract_pos_cardiac(timestamps_s, rgb_series, config)
    diag: Dict[str, Any] = {
        "hr_bpm": c.hr_bpm,
        "pulse_snr_db": c.pulse_snr_db,
        "valid_beats": len(c.valid_ibis_s),
        "ibi_outlier_frac": c.ibi_outlier_frac,
        "beat_nyquist_bpm": round(0.5 * c.hr_bpm, 2),
    }
    if not c.valid or len(c.valid_ibis_s) < config.min_valid_beats:
        return {"bpm": None, "quality": 0.0, "reasons": list(c.reasons) or ["insufficient_valid_beats"], "diagnostics": diag}

    t0 = c.valid_ibi_times_s[0]
    t1 = c.valid_ibi_times_s[-1]
    if t1 - t0 < 20.0:
        return {"bpm": None, "quality": 0.0, "reasons": ["short_beat_span"], "diagnostics": diag}
    m = int(round((t1 - t0) * config.resample_hz)) + 1
    grid = [t0 + i / config.resample_hz for i in range(m)]
    resampled = resample_linear(c.valid_ibi_times_s, c.valid_ibis_s, grid)
    bp = zero_phase_bandpass(
        resampled,
        fs=config.resample_hz,
        low_hz=config.resp_min_bpm / 60.0,
        high_hz=config.resp_max_bpm / 60.0,
    )
    rsa_rms_ms = std_val(bp) * 1000.0
    diag["rsa_rms_ms"] = round(rsa_rms_ms, 2)
    if rsa_rms_ms < config.min_rsa_rms_ms:
        return {"bpm": None, "quality": 0.0, "reasons": ["suppressed_rsa_amplitude"], "diagnostics": diag}

    bpm, conc, spec_reasons = _peak_resp_from_series(bp, fs=config.resample_hz, config=config)
    diag["spectral_concentration"] = round(conc, 3)
    return {
        "bpm": bpm,
        "quality": conc if bpm is not None else 0.0,
        "reasons": spec_reasons,
        "diagnostics": diag,
    }


def combine_rppg_consensus(
    riiv_res: Dict[str, Any],
    riav_res: Dict[str, Any],
    rsa_res: Dict[str, Any],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
    hr_bpm: Optional[float] = None,
) -> Dict[str, Any]:
    """Charlton/Karlen-style 2-of-3 consensus over RIIV, RIAV, and RSA."""
    cues: List[Tuple[str, float, float]] = []
    for name, res in (("riiv", riiv_res), ("riav", riav_res), ("rsa", rsa_res)):
        if res["bpm"] is not None:
            cues.append((name, float(res["bpm"]), float(res["quality"])))

    diag: Dict[str, Any] = {
        "valid_cues": [c[0] for c in cues],
        "cue_bpms": {c[0]: c[1] for c in cues},
        "hr_bpm": hr_bpm,
    }

    if len(cues) < 2:
        reasons = ["insufficient_rppg_cues"]
        if len(cues) == 0:
            # Propagate primary failure reason for diagnostics
            for r in ("low_pulse_snr", "frozen_video", "timestamp_gap"):
                if r in riav_res.get("reasons", []) or r in riiv_res.get("reasons", []):
                    reasons.append(r)
        return {"bpm": None, "quality": 0.0, "reasons": reasons, "diagnostics": diag}

    tol = config.rppg_consensus_tol_bpm
    if len(cues) == 3:
        bpms = [c[1] for c in cues]
        if max(bpms) - min(bpms) <= tol:
            est = round(mean_val(bpms), 2)
            qual = round(mean_val([c[2] for c in cues]), 3)
            diag["agreeing_cues"] = ["riiv", "riav", "rsa"]
            diag["spread_bpm"] = round(max(bpms) - min(bpms), 2)
            return {"bpm": est, "quality": qual, "reasons": [], "diagnostics": diag}

    # Find best agreeing pair within tolerance
    best_pair: Optional[Tuple[Tuple[str, float, float], Tuple[str, float, float], float]] = None
    for i in range(len(cues)):
        for j in range(i + 1, len(cues)):
            diff = abs(cues[i][1] - cues[j][1])
            if diff <= tol:
                if best_pair is None or diff < best_pair[2]:
                    best_pair = (cues[i], cues[j], diff)

    if best_pair is None:
        diag["spread_bpm"] = round(max(c[1] for c in cues) - min(c[1] for c in cues), 2)
        return {
            "bpm": None,
            "quality": 0.0,
            "reasons": ["rppg_inter_cue_disagreement"],
            "diagnostics": diag,
        }

    c_a, c_b, diff = best_pair
    est = round(0.5 * (c_a[1] + c_b[1]), 2)
    qual = round(0.5 * (c_a[2] + c_b[2]), 3)
    diag["agreeing_cues"] = [c_a[0], c_b[0]]
    diag["spread_bpm"] = round(diff, 2)
    return {"bpm": est, "quality": qual, "reasons": [], "diagnostics": diag}


def estimate_rppg_consensus(
    timestamps_s: Sequence[float],
    rgb_series: Sequence[Tuple[float, float, float]],
    config: RPPGRespirationConfig = RPPGRespirationConfig(),
) -> Dict[str, Any]:
    """End-to-end facial rPPG consensus estimator (extracts POS + RIIV/RIAV/RSA)."""
    cardiac = extract_pos_cardiac(timestamps_s, rgb_series, config)
    riiv = estimate_rppg_riiv(timestamps_s, rgb_series, config)
    riav = estimate_rppg_riav(timestamps_s, rgb_series, config, cardiac=cardiac)
    rsa = estimate_rppg_rsa(timestamps_s, rgb_series, config, cardiac=cardiac)
    return combine_rppg_consensus(riiv, riav, rsa, config=config, hr_bpm=cardiac.hr_bpm)


def fuse_with_disagreement_veto(
    motion_res: Dict[str, Any],
    rppg_res: Dict[str, Any],
    fusion_config: FusionConfig = FusionConfig(),
    allow_single_cue_fallback: bool = False,
) -> Dict[str, Any]:
    """Cross-cue disagreement-veto fusion between optical motion and facial rPPG.

    Strict mode (`allow_single_cue_fallback=False`):
      Requires BOTH optical motion and rPPG consensus to be valid and agree
      within `disagreement_veto_tol_bpm` (default 2.0 bpm). Any disagreement
      or single-modality dropout triggers honest abstention.

    Fallback ablation (`allow_single_cue_fallback=True`):
      Vetoes disagreement whenever both cues are valid, but falls back to the
      remaining valid cue if one modality abstained.
    """
    m_bpm = motion_res.get("bpm")
    r_bpm = rppg_res.get("bpm")
    hr_bpm = rppg_res.get("diagnostics", {}).get("hr_bpm")

    diag: Dict[str, Any] = {
        "motion_bpm": m_bpm,
        "rppg_bpm": r_bpm,
        "hr_bpm": hr_bpm,
        "mode": "fallback_veto" if allow_single_cue_fallback else "strict_veto",
    }

    if m_bpm is not None and r_bpm is not None:
        diff = abs(float(m_bpm) - float(r_bpm))
        diag["cross_cue_diff_bpm"] = round(diff, 2)
        if hr_bpm and float(hr_bpm) > 0:
            diag["beat_nyquist_risk"] = bool(
                float(r_bpm) > fusion_config.beat_nyquist_safety_ratio * float(hr_bpm)
                or float(hr_bpm) < 52.0
            )
        if diff > fusion_config.disagreement_veto_tol_bpm:
            return {
                "bpm": None,
                "quality": 0.0,
                "reasons": ["cross_cue_disagreement_veto"],
                "diagnostics": diag,
            }
        w_m = fusion_config.motion_weight
        w_r = fusion_config.rppg_weight
        fused_bpm = round((w_m * float(m_bpm) + w_r * float(r_bpm)) / (w_m + w_r), 2)
        fused_q = round(
            0.5 * (float(motion_res.get("quality", 0.0)) + float(rppg_res.get("quality", 0.0))),
            3,
        )
        return {"bpm": fused_bpm, "quality": fused_q, "reasons": [], "diagnostics": diag}

    if allow_single_cue_fallback:
        if m_bpm is not None:
            diag["fallback_source"] = "optical_motion"
            return {
                "bpm": round(float(m_bpm), 2),
                "quality": round(float(motion_res.get("quality", 0.0)), 3),
                "reasons": [],
                "diagnostics": diag,
            }
        if r_bpm is not None:
            diag["fallback_source"] = "rppg_consensus"
            return {
                "bpm": round(float(r_bpm), 2),
                "quality": round(float(rppg_res.get("quality", 0.0)), 3),
                "reasons": [],
                "diagnostics": diag,
            }

    reasons: List[str] = []
    if m_bpm is None:
        reasons.append("motion_abstained")
    if r_bpm is None:
        reasons.append("rppg_abstained")
    return {"bpm": None, "quality": 0.0, "reasons": reasons, "diagnostics": diag}


def estimate_optical_motion_3roi(
    motion_ts: Sequence[float],
    left_frames: Sequence[Sequence[Sequence[float]]],
    right_frames: Sequence[Sequence[Sequence[float]]],
    ref_frames: Sequence[Sequence[Sequence[float]]],
    config: MotionAbstentionConfig = MotionAbstentionConfig(),
) -> Dict[str, Any]:
    """Read-only wrapper for frozen 2bd6e83 3-ROI optical motion estimator."""
    return estimate_motion_abstention_hybrid(
        motion_ts,
        left_frames,
        right_frames,
        rigid_ref=ref_frames,
        upper_chest=None,
        config=config,
    )


def estimate_optical_motion_4roi(
    motion_ts: Sequence[float],
    left_frames: Sequence[Sequence[Sequence[float]]],
    right_frames: Sequence[Sequence[Sequence[float]]],
    ref_frames: Sequence[Sequence[Sequence[float]]],
    chest_frames: Sequence[Sequence[Sequence[float]]],
    config: MotionAbstentionConfig = MotionAbstentionConfig(),
) -> Dict[str, Any]:
    """Read-only wrapper for frozen 2bd6e83 4-ROI chest-coupled motion estimator."""
    return estimate_motion_abstention_hybrid(
        motion_ts,
        left_frames,
        right_frames,
        rigid_ref=ref_frames,
        upper_chest=chest_frames,
        config=config,
    )
