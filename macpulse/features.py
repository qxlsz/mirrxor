"""CPU signal path adapted from pulse/{pulse,candidate,v04}.py.

Kept standalone so a live app needs neither PyAV nor the flat reference
scripts on sys.path. verify.py exercises both implementations side by side.
"""
import math

import numpy as np

BPM = np.arange(42, 181)
GRID = np.arange(600) / 30

_POS_BPM_FULL = np.arange(30, 211)
_POS_HANN_600 = np.hanning(600)
_POS_HANN_300 = np.hanning(300)
_POS_HANN_60 = np.hanning(60)
_POS_BLK_GRID = (np.arange(19) * 30)[:, None] + np.arange(60)[None, :]

_MAD_TO_STD_DIFF = 0.6744897501960817 * np.sqrt(2.0)
_AWB_SCALES = (
    (6, np.array((0.022, 0.022, 0.035, 0.035), dtype=np.float64)),
    (10, np.array((0.020, 0.020, 0.032, 0.030), dtype=np.float64)),
)
_AWB_W_EDGE = 3
_AWB_EDGE_LIMITS = np.array((0.040, 0.040, 0.065), dtype=np.float64)
_AWB_Z_3ROI = 3.8
_AWB_Z_2ROI = 4.6


def _ramp_cancelled_step_3d(m, w):
    """Symmetric same-sign flanking ramp cancellation on (L, C, 3) sliding box means."""
    m_len = m.shape[0] - w
    if m_len <= 0:
        return np.zeros((0, m.shape[1], m.shape[2]), dtype=np.float64)
    center = m[w:] - m[:-w]
    if m_len <= w:
        return center
    flank = np.empty_like(center)
    flank[:w] = m[2 * w : 3 * w] - m[w : 2 * w]
    flank[m_len - w :] = m[m_len - w : m_len] - m[m_len - 2 * w : m_len - w]
    if m_len > 2 * w:
        flank[w : m_len - w] = 0.5 * (
            (m[w : m_len - w] - m[0 : m_len - 2 * w])
            + (m[3 * w : m_len + w] - m[2 * w : m_len])
        )
    sign_c = np.sign(center)
    ramp = np.maximum(0.0, sign_c * flank)
    return sign_c * np.maximum(0.0, np.abs(center) - ramp)


def _coherent_quorum_triggered(step, sigma_step, abs_limits, z_3roi, z_2roi):
    """Branchless 3-of-3 / 2-of-3 sign-coherent ROI step check on (M, C, 3)."""
    if step.size == 0:
        return False
    thr3 = np.maximum(abs_limits[:, None], z_3roi * sigma_step)[None, :, :]
    thr2 = np.maximum(abs_limits[:, None], z_2roi * sigma_step)[None, :, :]
    p3 = step > thr3
    if bool((p3[:, :, 0] & p3[:, :, 1] & p3[:, :, 2]).any()):
        return True
    n3 = step < -thr3
    if bool((n3[:, :, 0] & n3[:, :, 1] & n3[:, :, 2]).any()):
        return True
    p2 = step > thr2
    if bool(((p2[:, :, 0] & p2[:, :, 1]) | (p2[:, :, 0] & p2[:, :, 2]) | (p2[:, :, 1] & p2[:, :, 2])).any()):
        return True
    n2 = step < -thr2
    if bool(((n2[:, :, 0] & n2[:, :, 1]) | (n2[:, :, 0] & n2[:, :, 2]) | (n2[:, :, 1] & n2[:, :, 2])).any()):
        return True
    return False


def detect_awb_step(rgb):
    """Smoothed dual-scale log-channel-ratio AWB step guard (awb_coherent_v2_dual).

    Uses an O(T) shared prefix sum over stacked ln(R/G), ln(B/G), ln(R/B), ln(G),
    symmetric flanking ramp cancellation, VFR-safe max(lag-1, lag-2) MAD noise-adaptive
    SNR gating, and 3-of-3 / 2-of-3 multi-ROI sign coherence. Fails closed (True) on
    non-finite or malformed RGB arrays.
    """
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[1:] != (3, 3) or not np.all(np.isfinite(arr)):
        return True
    t_len = arr.shape[0]
    if t_len < 2 * _AWB_W_EDGE:
        return False

    log_rgb = np.log(np.maximum(arr, 1.0))
    ch = np.empty((t_len, 4, 3), dtype=np.float64)
    ch[:, 0, :] = log_rgb[:, :, 0] - log_rgb[:, :, 1]  # ln(R/G)
    ch[:, 1, :] = log_rgb[:, :, 2] - log_rgb[:, :, 1]  # ln(B/G)
    ch[:, 2, :] = log_rgb[:, :, 0] - log_rgb[:, :, 2]  # ln(R/B)
    ch[:, 3, :] = log_rgb[:, :, 1]                     # ln(G)

    d1 = ch[1:] - ch[:-1]
    s1 = np.median(np.abs(d1 - np.median(d1, axis=0, keepdims=True)), axis=0) / _MAD_TO_STD_DIFF
    if t_len >= 4:
        d2 = ch[2:] - ch[:-2]
        s2 = np.median(np.abs(d2 - np.median(d2, axis=0, keepdims=True)), axis=0) / _MAD_TO_STD_DIFF
    else:
        s2 = s1
    sigma = np.maximum(np.maximum(s1, s2), 1e-4)

    cs = np.empty((t_len + 1, 4, 3), dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(ch, axis=0, out=cs[1:])

    for w, lims in _AWB_SCALES:
        m = (cs[w:] - cs[:-w]) * (1.0 / float(w))
        step = _ramp_cancelled_step_3d(m, w)
        sigma_step = sigma * float(np.sqrt(2.0 / w))
        if _coherent_quorum_triggered(step, sigma_step, lims, _AWB_Z_3ROI, _AWB_Z_2ROI):
            return True

    w_edge = _AWB_W_EDGE
    w_min = _AWB_SCALES[0][0]
    left = np.arange(w_edge, min(w_min + 1, t_len - w_edge + 1))
    right = np.arange(max(w_edge, t_len - w_min), t_len - w_edge + 1)
    e_idx = np.unique(np.concatenate([left, right]))
    m_e = (cs[w_edge:, :3, :] - cs[:-w_edge, :3, :]) * (1.0 / float(w_edge))
    step_e = m_e[e_idx] - m_e[e_idx - w_edge]
    sigma_e = sigma[:3, :] * float(np.sqrt(2.0 / w_edge))
    return _coherent_quorum_triggered(step_e, sigma_e, _AWB_EDGE_LIMITS, _AWB_Z_3ROI, _AWB_Z_2ROI)


def pos(rgb):
    # 1.6 s temporal normalization and overlap-add at 30 Hz.
    chunks = np.lib.stride_tricks.sliding_window_view(rgb, 48, axis=0)
    r, g, b = (chunks / np.maximum(chunks.mean(axis=2, keepdims=True), 1)).transpose(1, 0, 2)
    s, d = g - b, g + b - 2*r
    pulse = s + (s.std(1) / np.maximum(d.std(1), 1e-9))[:, None] * d
    pulse -= pulse.mean(1, keepdims=True)
    out = np.zeros(len(rgb))
    for i in range(48):
        out[i:i+len(pulse)] += pulse[:, i]
    return out / 48


def resample(times, colors, flags, duration=20):
    times = np.asarray(times, dtype=np.float64)
    colors = np.asarray(colors, dtype=np.float64)
    valid = np.isfinite(colors).all((1, 2))
    if duration < 19.9:
        flags.add('short')
    if len(times) < 300:
        flags.add('low_fps')
    if valid.sum() < .85 * len(times):
        flags.add('face')
    if not np.all(np.isfinite(times)):
        flags.add('non_finite_input')
    elif np.diff(np.r_[0, times[valid], 20]).max() > .55:
        flags.add('gap')
    if flags:
        return None
    x = np.stack([np.interp(GRID, times[valid], v)
                  for v in colors[valid].reshape(-1, 9).T], 1).reshape(600, 3, 3)
    if not np.all(np.isfinite(x)):
        flags.add('non_finite_input')
        return None
    # Smooth rapid lighting flicker before checking large motion.
    smooth = np.stack([np.convolve(np.pad(a, 3, mode="reflect"), np.ones(7)/7, "valid")
                       for a in x.mean(1).T], 1)
    if np.percentile(abs(np.diff(smooth, axis=0)), 95) > 3:
        flags.add('color_jump')
        return None
    if detect_awb_step(x):
        flags.add('awb_step')
        return None
    return x


def power(x):
    wave = (x - x.mean(axis=0)) * np.hanning(len(x)).reshape((-1,) + (1,)*(x.ndim-1))
    return abs(np.fft.rfft(wave, n=1800, axis=0))**2


def spectrum(x):
    p = power(x)
    return p / np.maximum(1e-15, p[BPM].sum(0))


def _features(x):
    # Suppress slow illumination changes and winsorize abrupt ROI transients.
    delta = np.diff(x, axis=0)
    chroma_floor = np.percentile(abs(delta[:, :, 1]-delta[:, :, 0]).mean(1), 10)
    # Evaluate common-mode color variation across the three ROIs.
    light = x
    light = light - light.mean(0)
    common = (light.mean(1).var(0) / np.maximum(1e-12, light.var((0, 1)))).max()
    raw = pos(x.mean(1))
    x = np.stack([np.convolve(np.pad(a, 2, mode="reflect"), np.ones(5)/5, "valid")
                  for a in x.reshape(600, 9).T], 1).reshape(600, 3, 3)
    base = np.pad(x, ((22, 22), (0, 0), (0, 0)), mode='reflect').cumsum(0)
    norm = x / np.maximum(1, (base[44:] - base[:-44])/44) - 1
    r, g, b = norm.transpose(2, 0, 1)
    a, d = 3*r - 2*g, 1.5*r + g - 1.5*b
    chrom = a - d * (a.std(0) / np.maximum(1e-9, d.std(0)))
    trace = pos(x.mean(1))
    regions = np.stack([pos(c) for c in x.transpose(1, 0, 2)], 1)
    waves = np.column_stack([trace, regions, chrom, g, g-r, g-b, g-(r+b)/2])
    limit = 5 * np.median(abs(waves), 0) + 1e-8
    waves = waves.clip(-limit, limit)
    full = spectrum(waves)
    first, last = spectrum(waves[:300]), spectrum(waves[300:])
    pooled = spectrum(raw)
    groups = [slice(0, 1)] + [slice(i, i+3) for i in range(1, 19, 3)]
    cols = []
    for group in groups:
        p = full[BPM, group]
        agreement = np.sqrt(first[BPM, group] * last[BPM, group])
        cols.extend([np.sqrt(p.mean(1)), np.sqrt(p.min(1)), p.max(1),
                     np.sqrt(agreement.mean(1)), full[2*BPM, group].mean(1)])
    # Fraction of regional POS power surviving coherent spatial averaging.
    fft = np.fft.rfft(waves[:, 1:4] * np.hanning(len(x))[:, None], 1800, axis=0)
    phase = abs(fft.mean(1))**2 / np.maximum(1e-15, (abs(fft)**2).mean(1))
    support = np.minimum(first, last)[:, 1:4].mean(1)
    return np.stack(cols, 1), pooled, trace.std(), full, chroma_floor, phase, support, common


BASE_GATES = (.005, .4, .012, .12, .04, 63, .12)


def features(rgb):
    # Check for temporal structure independently of spatial agreement.
    y = rgb.mean(1)
    y -= y.mean(0)
    energy = np.maximum((y*y).sum(0), 1e-10)
    lag = max((abs((y[:-k]*y[k:]).sum(0))/energy).max() for k in (1, 2, 3))
    return (*_features(rgb), lag)


def measurements(inputs, scores):
    x, pooled, amp, full, floor, phase, support, common, lag = inputs
    bpm = int(BPM[scores.argmax()])
    raw = int(BPM[pooled[BPM].argmax()])
    local = full[bpm-3:bpm+4].sum(0)
    return (bpm, raw, amp, floor, common, phase[bpm-2:bpm+3].max(),
            support[bpm-2:bpm+3].sum(), pooled[bpm-3:bpm+4].sum(),
            float(np.median(local[1:7])), local[:7].max(),
            int(pooled[30:211].argmax())+30, pooled[30:211].max(), lag)


def _decide(values, gates):
    bpm, raw, amp, floor, common, phase, support, mass, quality, peak, strongest, height, lag = values
    chroma, coherence, halves, pooled, consensus, edge, outside = gates
    reason = None
    if amp < .0001:
        reason = 'flat'
    elif strongest not in range(42, 181) and height >= outside:
        reason = 'outside_band'
    elif floor < chroma:
        reason = 'stale_chroma'
    elif not 55 <= bpm <= 165 or (bpm < edge and mass < .35):
        reason = 'edge'
    elif lag < .3:
        reason = 'temporal_noise'
    elif common < .45 or common > .90:
        reason = 'spatial_correlation'
    elif phase < coherence or support < halves:
        reason = 'unstable'
    elif mass < pooled:
        reason = 'pos_disagreement'
    elif quality < consensus or peak < .13:
        reason = 'weak_consensus'
    return dict(bpm=None if reason else bpm, pos_bpm=None if reason else raw,
                quality=round(quality, 6), reasons=[reason] if reason else [])


TILT = 1
GATES = (.12, .025, .15, .03)


def transform(inputs):
    # Replace seven harmonic columns with evidence at the proposed fundamental.
    x, pooled, _, full, _, phase, support, _, _ = inputs
    p = full[BPM]
    pos = p[:, 1:4].mean(1)
    chrom = p[:, 4:7].mean(1)
    color = p[:, 10:].mean(1)
    freq = BPM / 90.
    out = x.copy()
    out[:, 4::5] = np.column_stack([
        pooled[BPM], np.sqrt(pos * chrom), np.sqrt(pos * color),
        pos * phase[BPM], support[BPM], pos * freq, color * freq])
    return (out, *inputs[1:])


def decide(diag, gates):
    values, peak, margin = diag
    mass, quality, minimum, separation = gates
    limits = list(BASE_GATES)
    limits[3:5] = mass, quality
    row = _decide(values, limits)
    if row['bpm'] is not None and (peak < minimum or margin < separation):
        row.update(bpm=None, pos_bpm=None,
                   reasons=['weak_peak' if peak < minimum else 'competing_peak'])
    return row


def _pos_power(wave, hann):
    w = (wave - wave.mean()) * hann
    return abs(np.fft.rfft(w, n=1800)) ** 2


def _pos_peak_of(wave, hann, min_local_share, min_ratio=1.6):
    """Hann-scaled main-lobe power-share and rival-ratio peak detector (30..210 BPM)."""
    p = _pos_power(wave, hann)
    is_half = len(hann) == 300
    half_w = 6 if is_half else 3
    rival_r = 14 if is_half else 10
    band = p[30:211]
    total = float(band.sum())
    if not math.isfinite(total) or total <= 0.0:
        return None, p, 0.0
    idx = int(band.argmax())
    best_k = 30 + idx
    best = float(band[idx])
    if not math.isfinite(best) or best <= 0.0:
        return None, p, 0.0
    lo = max(30, best_k - half_w)
    hi = min(210, best_k + half_w)
    local = float(p[lo : hi + 1].sum())
    mask = np.abs(_POS_BPM_FULL - best_k) > rival_r
    rival = float(band[mask].max()) if mask.any() else 0.0
    local_share = local / total
    if best < min_ratio * rival or local < min_local_share * total:
        return None, p, local_share
    return best_k, p, local_share


def estimate_pos(rgb):
    """Hardened standalone multi-ROI POS estimator (ff7b5dc browser parity + smoothing/balance).

    Accepts a 600x3x3 30 Hz RGB window in [0, 255]. Returns (row_dict, scores_139),
    using only canonical abstention causes from mac_app.session_quality / comparison.
    Leaves PulseDecoder's v0.4 decide() / _decide() path completely untouched.
    """
    nan_scores = np.full(len(BPM), np.nan, dtype=np.float64)
    try:
        arr = np.asarray(rgb, dtype=np.float64)
    except (TypeError, ValueError):
        return dict(bpm=None, pos_bpm=None, quality=None, reasons=["non_finite_input"]), nan_scores
    if (
        arr.shape != (600, 3, 3)
        or not np.all(np.isfinite(arr))
        or float(arr.min()) < 0.0
        or float(arr.max()) > 255.0
    ):
        return dict(bpm=None, pos_bpm=None, quality=None, reasons=["non_finite_input"]), nan_scores

    if detect_awb_step(arr):
        return dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["awb_step"]), nan_scores

    # 5-sample reflect-padded moving average suppresses out-of-band 3-15 Hz sensor noise
    # while preserving cardiac-band BVP across Fitzpatrick I-VI skin tones.
    sm = np.stack(
        [
            np.convolve(np.pad(a, 2, mode="reflect"), np.ones(5) / 5.0, "valid")
            for a in arr.reshape(600, 9).T
        ],
        axis=1,
    ).reshape(600, 3, 3)
    waves = np.stack([pos(sm[:, r, :]) for r in range(3)], axis=0)
    pooled = waves.mean(axis=0)
    if not np.all(np.isfinite(waves)) or not np.all(np.isfinite(pooled)):
        return dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["non_finite_score"]), nan_scores

    amp = float(pooled.std())
    mean_reg_amp = float(waves.std(axis=1).mean())
    full_p = _pos_power(pooled, _POS_HANN_600)
    if not np.all(np.isfinite(full_p)):
        return dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["non_finite_score"]), nan_scores
    scores = full_p[BPM] / max(1e-15, float(full_p[BPM].sum()))

    if amp < 1e-4:
        return dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["flat"]), scores
    if amp > 0.04 or amp < 0.65 * mean_reg_amp:
        return dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["weak_consensus"]), scores

    bpm, p_full, local_share = _pos_peak_of(pooled, _POS_HANN_600, 0.26, 1.6)
    quality = round(float(local_share), 6)
    if bpm is None:
        reason = "weak_peak" if local_share < 0.26 else "competing_peak"
        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=[reason]), scores
    if not (55 <= bpm <= 165):
        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["outside_band"]), scores

    # Half-window stationarity (10 s + 10 s with Hann-scaled ±6 BPM main-lobe share).
    h1_bpm, _, _ = _pos_peak_of(pooled[:300], _POS_HANN_300, 0.28, 1.4)
    h2_bpm, _, _ = _pos_peak_of(pooled[300:], _POS_HANN_300, 0.28, 1.4)
    if (
        h1_bpm is None
        or h2_bpm is None
        or abs(h1_bpm - bpm) > 6
        or abs(h2_bpm - bpm) > 6
    ):
        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["unstable"]), scores

    # Multi-ROI spectral consensus (>= 2 of 3 ROIs peak within ±5 BPM) + narrowband amplitude balance.
    roi_matches = 0
    roi_peak_amps = []
    k_lo = max(30, bpm - 2)
    k_hi = min(210, bpm + 2)
    for r in range(3):
        rp_bpm, rp_pow, _ = _pos_peak_of(waves[r], _POS_HANN_600, 0.22, 1.4)
        roi_peak_amps.append(math.sqrt(max(0.0, float(rp_pow[k_lo : k_hi + 1].sum()))))
        if rp_bpm is not None and abs(rp_bpm - bpm) <= 5:
            roi_matches += 1
    if roi_matches < 2:
        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["weak_consensus"]), scores
    s_amps = sorted(roi_peak_amps)
    if s_amps[2] > 3.5 * max(s_amps[1], 1e-12):
        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["spatial_correlation"]), scores

    # Narrowband Beer-Lambert chromatic signature at candidate bpm (±2 BPM):
    # reject achromatic/tinted illumination along [1, 1, 1] and non-hemoglobin flicker/noise.
    mean_rgb = arr.mean(axis=1)
    dc = np.maximum(1.0, mean_rgb.mean(axis=0))
    norm_rgb = mean_rgb / dc - 1.0
    norm_rgb = (norm_rgb - norm_rgb.mean(axis=0)) * _POS_HANN_600[:, None]
    z_rgb = np.fft.rfft(norm_rgb, n=1800, axis=0)
    z_k = z_rgb[k_lo : k_hi + 1]
    p_ch = (z_k.real ** 2 + z_k.imag ** 2).sum(axis=0)
    p_r, p_g, p_b = float(p_ch[0]), float(p_ch[1]), float(p_ch[2])
    p_tot = p_r + p_g + p_b
    sum_z = z_k.sum(axis=1)
    p_illum = float(((sum_z.real ** 2 + sum_z.imag ** 2) / 3.0).sum())
    if (
        not (math.isfinite(p_tot) and math.isfinite(p_illum))
        or p_tot <= 0.0
        or p_illum > 0.95 * p_tot
        or p_g < 1.69 * p_r
        or p_g < 0.42 * p_tot
    ):
        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["stale_chroma"]), scores

    # Zero-overlap 2.0 s (60-sample) sliding-block temporal phase coherence at refined peak freq.
    bpm_ref = float(bpm)
    if 30 < bpm < 210:
        la = math.log(max(1e-30, float(p_full[bpm - 1])))
        lb = math.log(max(1e-30, float(p_full[bpm])))
        lc = math.log(max(1e-30, float(p_full[bpm + 1])))
        denom = la - 2.0 * lb + lc
        if abs(denom) > 1e-12:
            delta = max(-0.5, min(0.5, 0.5 * (la - lc) / denom))
            bpm_ref = bpm + delta
    blks = pooled[_POS_BLK_GRID]
    blks = (blks - blks.mean(axis=1, keepdims=True)) * _POS_HANN_60[None, :]
    ang = (-2.0 * math.pi * bpm_ref / 1800.0) * _POS_BLK_GRID
    z_re = (blks * np.cos(ang)).sum(axis=1)
    z_im = (blks * np.sin(ang)).sum(axis=1)
    a_re, a_im = z_re[:-2], z_im[:-2]
    b_re, b_im = z_re[2:], z_im[2:]
    cross_re = float((b_re * a_re + b_im * a_im).sum())
    energy_sum = float((0.5 * (a_re ** 2 + a_im ** 2 + b_re ** 2 + b_im ** 2)).sum())
    phase_coh = cross_re / max(1e-18, energy_sum)
    if not math.isfinite(phase_coh) or phase_coh < 0.55:
        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["unstable"]), scores

    return dict(bpm=int(bpm), pos_bpm=int(bpm), quality=quality, reasons=[]), scores
