"""CPU signal path adapted from pulse/{pulse,candidate,v04}.py.

Kept standalone so a live app needs neither PyAV nor the flat reference
scripts on sys.path. verify.py exercises both implementations side by side.
"""
import numpy as np

BPM = np.arange(42, 181)
GRID = np.arange(600) / 30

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
