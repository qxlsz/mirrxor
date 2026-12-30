"""v0.13 signed Beer-Lambert chromatic-angle, amplitude-bound, sub-harmonic, and phase features.

Label-free. Every feature is finite and oriented so that larger means more pulse-like.
Uses frozen v0.4 traces, features, and ranker weights alongside:
  1. Signed Beer-Lambert narrowband RGB phasor & chromatic-angle geometry (distinguishing
     oxyhemoglobin absorption from green, magenta, cyan, yellow, warm, cool, red, blue, and
     white flickering illumination),
  2. Physiological narrowband Red & Luminance AC/DC amplitude ceilings,
  3. Luminance-vs-chrominance SNR separation & sub-harmonic f/2 dominance check against
     slow-heart (34-54 BPM) harmonic doubling,
  4. Zero-overlap narrowband complex phase continuity, cross-ROI PLV, spectral sharpness,
     and 4-of-5 sub-window v0.4 ranker consensus.
"""
import math
import numpy as np

import candidate
import pulse
from pulse import BPM
import v04

T = np.arange(600) / 30.0
SPAN = 360                        # 12 s sub-windows at 30 Hz
STARTS = (0, 60, 120, 180, 240)   # five overlapping sub-windows, 2 s apart
TILT = np.clip(BPM/90., .4, 1.5)**v04.TILT
AGREE = 5                         # BPM tolerance between sub-window pick and consensus rate
NEEDED = 4                        # of five sub-windows

# Orthonormal luminance/chrominance basis and physiological Beer-Lambert oxyhemoglobin vector:
#   E_LUM:  achromatic luminance axis [1, 1, 1] / sqrt(3)
#   E_HB:   green-excess chrominance axis [-1, 2, -1] / sqrt(6)
#   E_ORTH: orthogonal non-hemoglobin chrominance axis [1, 0, -1] / sqrt(2)
#   U_HB:   canonical oxyhemoglobin absorption axis unit([0.30, 0.85, 0.43])
E_LUM = np.array([1.0, 1.0, 1.0], dtype=float) / np.sqrt(3.0)
E_HB = np.array([-1.0, 2.0, -1.0], dtype=float) / np.sqrt(6.0)
E_ORTH = np.array([1.0, 0.0, -1.0], dtype=float) / np.sqrt(2.0)
_U_HB_RAW = np.array([0.30, 0.85, 0.43], dtype=float)
U_HB = _U_HB_RAW / np.linalg.norm(_U_HB_RAW)

# Parseval normalization constant for 600-sample Hann-windowed 1800-point rfft narrowband RMS:
_HANN_600 = np.hanning(600)
PARSEVAL_SCALE = 2.0 / (1800.0 * float(np.sum(_HANN_600**2)))

# Physiological narrowband AC/DC RMS ceilings (above which flickering illumination dominates):
RED_RMS_CEIL = 0.0018
LUM_RMS_CEIL = 0.0030

NAMES = (
    # Group 1: Signed Beer-Lambert hemoglobin phasor, chromatic-angle & amplitude bounds (12)
    'hb_signed_lum_coh', 'hb_signed_chroma_lum', 'hb_gr_margin', 'hb_gb_margin',
    'hb_min_rb_margin', 'hb_over_red', 'hb_3d_cos', 'hb_rgb_inphase',
    'hb_chroma_cos', 'hb_roi_signed_chroma', 'phys_red_bound', 'phys_lum_bound',
    # Group 2: Luminance-vs-chrominance SNR separation & sub-harmonic f/2 dominance (3)
    'chrom_minus_red_snr', 'pos_minus_lum_snr', 'subharm_dom',
    # Group 3: Cross-ROI narrowband PLV & zero-overlap sub-window phase continuity (7)
    'phase_cont_8x2p5', 'phase_cont_4x5', 'amp_persist_4x5', 'roi_plv_pos', 'roi_plv_hb',
    'full_coherence', 'sub_coherence',
    # Group 4: Spectral sharpness, harmonic support & 4-sub-window v0.4 consensus (10)
    'sidelobe_sharp', 'narrowband_conc', 'full_contrast', 'full_regions', 'harmonic_2f0_snr',
    'consensus_height', 'consensus_margin', 'sub_spread', 'sub_contrast', 'full_support',
)
EPS = 1e-15


def features(x):
    """candidate.features for any even number of samples. Bit-identical to candidate.features at 600."""
    n = len(x)
    y = x.mean(1)
    y = y - y.mean(0)
    energy = np.maximum((y*y).sum(0), 1e-10)
    lag = max((abs((y[:-k]*y[k:]).sum(0))/energy).max() for k in (1, 2, 3))
    delta = np.diff(x, axis=0)
    floor = np.percentile(abs(delta[:, :, 1]-delta[:, :, 0]).mean(1), 10)
    light = x - x.mean(0)
    common = (light.mean(1).var(0) / np.maximum(1e-12, light.var((0, 1)))).max()
    raw = pulse.pos(x.mean(1))
    x = np.stack([np.convolve(np.pad(a, 2, mode='reflect'), np.ones(5)/5, 'valid')
                  for a in x.reshape(n, 9).T], 1).reshape(n, 3, 3)
    base = np.pad(x, ((22, 22), (0, 0), (0, 0)), mode='reflect').cumsum(0)
    norm = x / np.maximum(1, (base[44:] - base[:-44])/44) - 1
    r, g, b = norm.transpose(2, 0, 1)
    a, d = 3*r - 2*g, 1.5*r + g - 1.5*b
    chrom = a - d * (a.std(0) / np.maximum(1e-9, d.std(0)))
    trace = pulse.pos(x.mean(1))
    regions = np.stack([pulse.pos(c) for c in x.transpose(1, 0, 2)], 1)
    waves = np.column_stack([trace, regions, chrom, g, g-r, g-b, g-(r+b)/2])
    limit = 5 * np.median(abs(waves), 0) + 1e-8
    waves = waves.clip(-limit, limit)
    full = pulse.spectrum(waves)
    first, last = pulse.spectrum(waves[:n//2]), pulse.spectrum(waves[n//2:])
    pooled = pulse.spectrum(raw)
    cols = []
    for group in [slice(0, 1)] + [slice(i, i+3) for i in range(1, 19, 3)]:
        p = full[BPM, group]
        agreement = np.sqrt(first[BPM, group] * last[BPM, group])
        cols.extend([np.sqrt(p.mean(1)), np.sqrt(p.min(1)), p.max(1),
                     np.sqrt(agreement.mean(1)), full[2*BPM, group].mean(1)])
    fft = np.fft.rfft(waves[:, 1:4] * np.hanning(n)[:, None], 1800, axis=0)
    phase = abs(fft.mean(1))**2 / np.maximum(EPS, (abs(fft)**2).mean(1))
    support = np.minimum(first, last)[:, 1:4].mean(1)
    return np.stack(cols, 1), pooled, trace.std(), full, floor, phase, support, common, lag


def _physics_context(rgb):
    """Precompute normalized AC/DC spectra, chrominance/luminance spectra, and regional traces."""
    xs = np.stack([np.convolve(np.pad(a, 2, mode='reflect'), np.ones(5)/5, 'valid')
                   for a in rgb.reshape(600, 9).T], 1).reshape(600, 3, 3)
    base = np.stack([np.convolve(np.pad(a, 22, mode='reflect'), np.ones(45)/45, 'valid')
                     for a in xs.reshape(600, 9).T], 1).reshape(600, 3, 3)
    norm = xs / np.maximum(base, 1.0) - 1.0
    f_rgb = np.fft.rfft((norm - norm.mean(0)) * _HANN_600[:, None, None], 1800, axis=0)  # (901, 3, 3)
    f_mean = f_rgb.mean(1)                                                                # (901, 3)
    mean_norm = norm.mean(1)
    pos_pool = pulse.pos(xs.mean(1))
    pos_rois = np.stack([pulse.pos(xs[:, idx, :]) for idx in range(3)], 1)
    hb_rois = norm @ E_HB                                                                 # (600, 3)
    pos_4x5_specs = [pulse.spectrum(pos_pool[m*150:(m+1)*150]) for m in range(4)]
    p_hb = pulse.spectrum(mean_norm @ E_HB)
    p_red = pulse.spectrum(mean_norm[:, 0])
    p_lum = pulse.spectrum(mean_norm @ E_LUM)
    p_pos = pulse.spectrum(pos_pool)
    return dict(
        f_rgb=f_rgb, f_mean=f_mean, pos_pool=pos_pool, pos_rois=pos_rois,
        hb_rois=hb_rois, pos_4x5_specs=pos_4x5_specs,
        p_hb=p_hb, p_red=p_red, p_lum=p_lum, p_pos=p_pos,
    )


def analyze(rgb):
    """20 s v0.4 inputs, five 12 s sub-window inputs, and Beer-Lambert physics context."""
    return candidate.features(rgb), [features(rgb[s:s+SPAN]) for s in STARTS], _physics_context(rgb)


def scores(inputs, weights):
    """Frozen v0.4 ranker score at every BPM in 42..180."""
    return (v04.transform(inputs)[0] @ weights) * TILT


def contrast(power, rate, reach, gap, width):
    """Log of peak near rate over mean local spectral floor on both sides."""
    around = np.arange(max(rate-width, 36), min(rate+width, 215)+1)
    floor = power[around[abs(around-rate) >= gap]].mean(0)
    val = np.log(np.maximum(power[rate-reach:rate+reach+1].max(0), EPS) / np.maximum(floor, EPS))
    return np.clip(val, -4.0, 8.0)


def _fine_freq_hz(pooled, rate):
    """Quadratic peak interpolation on log pooled POS spectrum within [rate-2, rate+2]."""
    k0 = rate - 2 + int(np.argmax(pooled[rate-2:rate+3]))
    if 1 <= k0 < len(pooled) - 1:
        y1, y2, y3 = np.log(pooled[k0-1:k0+2] + EPS)
        denom = y1 - 2.0*y2 + y3
        delta = 0.5*(y1 - y3)/denom if denom < -1e-9 else 0.0
        return float((k0 + np.clip(delta, -0.5, 0.5)) / 60.0)
    return float(rate / 60.0)


def _seg_phasors(sig, n_seg, freq_hz):
    """Complex demodulated phasors on n_seg zero-overlap Hann-windowed segments."""
    length = 600 // n_seg
    win = np.hanning(length)
    zs = []
    for m in range(n_seg):
        seg = sig[m*length:(m+1)*length]
        seg = seg - seg.mean(0)
        exp = np.exp(-2j * np.pi * freq_hz * T[m*length:(m+1)*length])
        if seg.ndim == 1:
            zs.append(np.sum(seg * win * exp))
        else:
            zs.append(np.sum(seg * (win * exp)[:, None], axis=0))
    return np.asarray(zs)


def _phase_continuity(sig, n_seg, freq_hz):
    """Step-to-step phase-increment PLV across n_seg zero-overlap segments."""
    z = _seg_phasors(sig, n_seg, freq_hz)
    step = z[1:] * np.conj(z[:-1])
    return float(np.abs(np.mean(step / (np.abs(step) + EPS))))


def _cross_roi_plv(sig_3roi, n_seg, freq_hz):
    """Mean zero-lag real PLV across the 3 facial ROI pairs over n_seg zero-overlap segments."""
    z = _seg_phasors(sig_3roi, n_seg, freq_hz)  # (n_seg, 3)
    vals = []
    for a, b in ((0, 1), (0, 2), (1, 2)):
        prod = z[:, a] * np.conj(z[:, b])
        vals.append(float(np.mean((prod / (np.abs(prod) + EPS)).real)))
    return float(np.mean(vals))


def evidence(analysis, weights):
    """Proposed consensus rate, 32-feature physics vector, and count of agreeing sub-windows."""
    whole, parts, ctx = analysis
    table = np.stack([scores(p, weights) for p in parts])
    consensus = np.sort(table, 0)[1:4].mean(0)
    k = int(consensus.argmax())
    rate = int(BPM[k])
    rival = abs(BPM - rate) > 10
    distance = np.sort(abs(BPM[table.argmax(1)] - rate))
    agree = int((distance <= AGREE).sum())

    _, pooled, _, traces, _, phase, support, _, _ = whole
    f_rgb, f_mean = ctx['f_rgb'], ctx['f_mean']
    sl = slice(rate - 2, rate + 3)

    # Group 1: Signed Beer-Lambert hemoglobin phasor, chromatic-angle & amplitude bounds (12)
    f_lum = f_mean[sl] @ E_LUM
    f_hb = f_mean[sl] @ E_HB
    f_orth = f_mean[sl] @ E_ORTH
    fr, fg, fb = f_mean[sl, 0], f_mean[sl, 1], f_mean[sl, 2]
    e_lum = float(np.sum(np.abs(f_lum)**2))
    e_hb = float(np.sum(np.abs(f_hb)**2))
    e_orth = float(np.sum(np.abs(f_orth)**2))
    e_r = float(np.sum(np.abs(fr)**2))
    e_g = float(np.sum(np.abs(fg)**2))
    e_b = float(np.sum(np.abs(fb)**2))

    dot_hl = float(np.vdot(f_lum, f_hb).real)
    hb_signed_lum_coh = float(dot_hl / (math.sqrt(e_hb * e_lum) + EPS))
    hb_signed_chroma_lum = float(np.clip(dot_hl / (e_lum + EPS), -1.0, 1.2))
    hb_gr_margin = float(np.clip(np.vdot(fg, fg - fr).real / (e_g + EPS), -1.5, 1.2))
    hb_gb_margin = float(np.clip(np.vdot(fg, fg - fb).real / (e_g + EPS), -1.5, 1.2))
    hb_min_rb_margin = float(min(hb_gr_margin, hb_gb_margin))
    hb_over_red = float(np.clip(0.5 * math.log((e_hb + EPS) / (e_r + EPS)), -3.0, 3.0))
    hb_3d_cos = float(math.sqrt(float(np.sum(np.abs(f_mean[sl] @ U_HB)**2))
                                / (float(np.sum(np.abs(f_mean[sl])**2)) + EPS)))
    rho_gr = float(np.vdot(fg, fr).real / (math.sqrt(e_g * e_r) + EPS))
    rho_gb = float(np.vdot(fg, fb).real / (math.sqrt(e_g * e_b) + EPS))
    hb_rgb_inphase = 0.5 * (rho_gr + rho_gb)
    hb_chroma_cos = float(math.sqrt(e_hb / (e_hb + e_orth + EPS)))

    roi_signed = []
    for idx in range(3):
        fl_r = f_rgb[sl, idx] @ E_LUM
        fh_r = f_rgb[sl, idx] @ E_HB
        el_r = float(np.sum(np.abs(fl_r)**2))
        roi_signed.append(float(np.clip(np.vdot(fl_r, fh_r).real / (el_r + EPS), -1.0, 1.2)))
    hb_roi_signed_chroma = float(np.median(roi_signed))

    red_rms = math.sqrt(e_r * PARSEVAL_SCALE)
    lum_rms = math.sqrt((e_lum / 3.0) * PARSEVAL_SCALE)
    phys_red_bound = float(np.clip(-max(0.0, math.log((red_rms + EPS) / RED_RMS_CEIL)), -4.0, 0.0))
    phys_lum_bound = float(np.clip(-max(0.0, math.log((lum_rms + EPS) / LUM_RMS_CEIL)), -4.0, 0.0))

    # Group 2: Luminance-vs-chrominance SNR separation & sub-harmonic f/2 dominance (3)
    chrom_minus_red_snr = float(np.clip(
        float(contrast(ctx['p_hb'], rate, 3, 12, 40)) - float(contrast(ctx['p_red'], rate, 3, 12, 40)),
        -4.0, 6.0,
    ))
    pos_minus_lum_snr = float(np.clip(
        float(contrast(ctx['p_pos'], rate, 3, 12, 40)) - float(contrast(ctx['p_lum'], rate, 3, 12, 40)),
        -4.0, 6.0,
    ))
    p_main = float(pooled[rate-2:rate+3].max())
    if rate >= 66:
        half_lo = max(28, (rate // 2) - 3)
        half_hi = min(95, ((rate + 1) // 2) + 4)
        p_half = float(pooled[half_lo:half_hi].max())
        subharm_dom = float(np.clip(math.log((p_main + EPS) / (p_half + EPS)), -3.0, 5.0))
    else:
        subharm_dom = 5.0

    # Group 3: Cross-ROI narrowband PLV & zero-overlap sub-window phase continuity (7)
    f_hz = _fine_freq_hz(pooled, rate)
    phase_cont_8x2p5 = _phase_continuity(ctx['pos_pool'], 8, f_hz)
    phase_cont_4x5 = _phase_continuity(ctx['pos_pool'], 4, f_hz)
    shares_4x5 = [float(sp[max(rate-4, 42):min(rate+5, 181)].sum()) for sp in ctx['pos_4x5_specs']]
    amp_persist_4x5 = float(np.sort(shares_4x5)[1])
    roi_plv_pos = _cross_roi_plv(ctx['pos_rois'], 5, f_hz)
    roi_plv_hb = _cross_roi_plv(ctx['hb_rois'], 5, f_hz)
    full_coherence = float(phase[rate-2:rate+3].max())
    sub_coherence = float(np.sort([p[5][rate-4:rate+5].max() for p in parts])[1])

    # Group 4: Spectral sharpness, harmonic support & 4-sub-window v0.4 consensus (10)
    side_idx = np.r_[np.arange(max(36, rate-18), max(36, rate-5)),
                     np.arange(min(215, rate+6), min(215, rate+19))]
    p_side = float(pooled[side_idx].max()) if len(side_idx) else EPS
    sidelobe_sharp = float(np.clip(math.log((p_main + EPS) / (p_side + EPS)), -2.0, 6.0))
    narrowband_conc = float(pooled[rate-3:rate+4].sum() / (pooled[max(36, rate-20):min(215, rate+21)].sum() + EPS))
    full_contrast = float(contrast(pooled, rate, 3, 12, 40))
    full_regions = float(np.median(contrast(traces[:, 1:7], rate, 3, 12, 40)))
    h2 = 2 * rate
    h2_ar = np.arange(max(h2-35, 80), min(h2+35, 400)+1)
    h2_fl = float(pooled[h2_ar[abs(h2_ar - h2) >= 10]].mean())
    h2_pk = float(pooled[h2-4:h2+5].max())
    harmonic_2f0_snr = float(np.clip(math.log((h2_pk + EPS) / (h2_fl + EPS)), 0.0, 4.0))
    consensus_height = float(consensus[k])
    consensus_margin = float(consensus[k] - consensus[rival].max())
    sub_spread = float(-distance[:4].mean() / 5.0)
    sub_contrast = float(np.sort([contrast(p[1], rate, 4, 15, 45) for p in parts])[1])
    full_support = float(support[rate-2:rate+3].sum())

    z = np.array([
        hb_signed_lum_coh, hb_signed_chroma_lum, hb_gr_margin, hb_gb_margin,
        hb_min_rb_margin, hb_over_red, hb_3d_cos, hb_rgb_inphase,
        hb_chroma_cos, hb_roi_signed_chroma, phys_red_bound, phys_lum_bound,
        chrom_minus_red_snr, pos_minus_lum_snr, subharm_dom,
        phase_cont_8x2p5, phase_cont_4x5, amp_persist_4x5, roi_plv_pos, roi_plv_hb,
        full_coherence, sub_coherence,
        sidelobe_sharp, narrowband_conc, full_contrast, full_regions, harmonic_2f0_snr,
        consensus_height, consensus_margin, sub_spread, sub_contrast, full_support,
    ], dtype=float)
    return rate, z, agree


def admissible(analysis, rate, agree):
    """Frozen v0.4 validity limits (restoring upper common <= 0.90; waiving only common < 0.45)
    plus 4-of-5 sub-window agreement."""
    _, pooled, amp, _, floor, _, _, common, lag = analysis[0]
    still, _, _, _, _, edge, outside = candidate.GATES
    strongest = int(pooled[30:211].argmax()) + 30
    if amp < .0001 or floor < still or lag < .3 or common > .90:
        return False
    if strongest not in range(42, 181) and pooled[30:211].max() >= outside:
        return False
    if not 55 <= rate <= 165 or (rate < edge and pooled[rate-3:rate+4].sum() < .35):
        return False
    return agree >= NEEDED


def failed(diag):
    """Every frozen v0.4 gate the window misses, in the exact order v0.4 checks them."""
    (bpm, _, amp, floor, common, phase, support, mass, quality, peak, strongest, height, lag), top, margin = diag
    limits = list(candidate.GATES)
    limits[3:5] = v04.GATES[:2]
    chroma, coherence, halves, pooled, consensus, edge, outside = limits
    checks = dict(
        flat=amp < .0001, outside_band=strongest not in range(42, 181) and height >= outside,
        stale_chroma=floor < chroma, edge=not 55 <= bpm <= 165 or (bpm < edge and mass < .35),
        temporal_noise=lag < .3, spatial_correlation=common < .45 or common > .90,
        unstable=phase < coherence or support < halves, pos_disagreement=mass < pooled,
        weak_consensus=quality < consensus or peak < .13, weak_peak=top < v04.GATES[2],
        competing_peak=margin < v04.GATES[3],
    )
    return [k for k, v in checks.items() if v]
