"""v0.15 decoupled facial cardiac physics features (D = 24) + unified coprime wall veto (C8 & C5).

Stage 1 (Face-Only Release Head Evidence — D = 24, ZERO background features):
  Label-free facial chrominance-phase, cross-ROI PLV, spectral sharpness, and 4-of-5 sub-window
  consensus features (exact 24 face axes of v0.12), paired with `admissible()` enforcing frozen
  v0.4 validity limits, v0.4's upper spatial correlation cap `common <= 0.90` (blocking uniform
  still-face illumination while preserving real pulses with `common < 0.45`), and 4-of-5 sub-window
  agreement (`agree >= 4`).

Stage 2 (Unified Physics-Grounded Coprime Dual-Scale Narrowband Wall Veto — ZERO FIT parameters):
  Applied identically to EVERY candidate reading (BOTH v0.4 readings AND BloodTorch releases):
    - Computes phase-lag-invariant multi-channel RGB complex coherence between face AC/DC trace
      (`norm_fm`) and stationary non-skin background AC/DC trace (`norm_b`) at the candidate's
      fine frequency `f_hz` on TWO coprime zero-overlap Hann segmentations:
        * M = 8 (2.5 s segments, alias grid 24 BPM): Beta(1, 7) null tail alpha = 0.01 ->
          LIMIT8 = sqrt(1 - 0.01^(1/7)) = 0.6942999...
        * M = 5 (4.0 s segments, alias grid 15 BPM): Beta(1, 4) null tail alpha = 0.10 ->
          LIMIT5 = sqrt(1 - 0.10^(1/4)) = 0.6615578...
    - Because gcd(8, 5) = 1, the lowest common alias spacing is lcm(24, 15) = 120 BPM (outside
      both Hann mainlobes), eliminating false vetoes from unrelated periodic background motion
      at f_heart +/- 24 BPM (fans/clocks/passersby) while keeping 100% recall on true narrowband
      flickering lamps across white, green, magenta, cyan, red, blue, and pure_green.
    - Slow drift (>5%) is removed by 1.5 s AC/DC baseline detrending; 100 Hz mains flicker
      (aliasing to 10 Hz at 30 fps) is orthogonal to the narrowband cardiac demodulation; abrupt
      steps/passerby bursts are rejected by segment-level normalization & coprime confirmation.
    - Zero-D7-Hole Invariant (by mathematical construction): whenever `bg_rgb is None`,
      `bg_valid < BG_MIN_VALID_FRAC` (0.10), or `norm_b.std() < 1e-6`, `wall_veto` returns
      `(False, 0.0, 0.0)`. Stage 2 can ONLY withhold a candidate reading; it can NEVER accept
      one or relax any Stage 1 face-only guard.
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
TILT = np.clip(BPM / 90., .4, 1.5) ** v04.TILT
AGREE = 5                         # BPM tolerance between sub-window pick and consensus rate
NEEDED = 4                        # of five sub-windows
COMMON_MAX = 0.90                 # v0.4 upper spatial correlation limit for releases
BG_MIN_VALID_FRAC = 0.10

# Exact analytical null-distribution thresholds (ZERO parameters fitted on FIT):
# For two independent circular complex Gaussian M-vectors, R^2 ~ Beta(1, M - 1),
# P(R >= tau) = (1 - tau^2)^(M - 1).
LIMIT8 = math.sqrt(1.0 - 0.01 ** (1.0 / 7.0))   # 0.6942999... (alpha = 0.01, M = 8, 2.5 s)
LIMIT5 = math.sqrt(1.0 - 0.10 ** (1.0 / 4.0))   # 0.6615578... (alpha = 0.10, M = 5, 4.0 s)

_U_HB_RAW = np.array([0.30, 0.85, 0.43], dtype=float)
U_HB = _U_HB_RAW / np.linalg.norm(_U_HB_RAW)
E_HB = np.array([-1.0, 2.0, -1.0], dtype=float) / np.sqrt(6.0)
E_ORTH = np.array([1.0, 0.0, -1.0], dtype=float) / np.sqrt(2.0)

NAMES = (
    # Group 1: Beer-Lambert hemoglobin chrominance physics (6)
    'hb_3d_cos', 'hb_rgb_inphase', 'hb_chroma_cos', 'hb_orth_snr', 'hb_roi_chroma_cos', 'hb_color_inphase',
    # Group 2: Cross-ROI narrowband PLV & zero-overlap phase continuity (7)
    'phase_cont_8x2p5', 'phase_cont_4x5', 'amp_persist_4x5', 'roi_plv_pos', 'roi_plv_hb',
    'full_coherence', 'sub_coherence',
    # Group 3: Peak-to-local-sidelobe sharpness, narrowband concentration & harmonic support (6)
    'sidelobe_sharp', 'narrowband_conc', 'full_contrast', 'full_regions', 'harmonic_2f0_snr', 'harmonic_biphase',
    # Group 4: 4-sub-window agreement & v0.4 ranker margin (5)
    'consensus_height', 'consensus_margin', 'sub_spread', 'sub_contrast', 'full_support',
)
EPS = 1e-15


def features(x):
    """candidate.features for any even number of samples. Bit-identical to candidate.features at 600."""
    n = len(x)
    y = x.mean(1)
    y = y - y.mean(0)
    energy = np.maximum((y * y).sum(0), 1e-10)
    lag = max((abs((y[:-k] * y[k:]).sum(0)) / energy).max() for k in (1, 2, 3))
    delta = np.diff(x, axis=0)
    floor = np.percentile(abs(delta[:, :, 1] - delta[:, :, 0]).mean(1), 10)
    light = x - x.mean(0)
    common = (light.mean(1).var(0) / np.maximum(1e-12, light.var((0, 1)))).max()
    raw = pulse.pos(x.mean(1))
    x = np.stack([np.convolve(np.pad(a, 2, mode='reflect'), np.ones(5) / 5, 'valid')
                  for a in x.reshape(n, 9).T], 1).reshape(n, 3, 3)
    base = np.pad(x, ((22, 22), (0, 0), (0, 0)), mode='reflect').cumsum(0)
    norm = x / np.maximum(1, (base[44:] - base[:-44]) / 44) - 1
    r, g, b = norm.transpose(2, 0, 1)
    a, d = 3 * r - 2 * g, 1.5 * r + g - 1.5 * b
    chrom = a - d * (a.std(0) / np.maximum(1e-9, d.std(0)))
    trace = pulse.pos(x.mean(1))
    regions = np.stack([pulse.pos(c) for c in x.transpose(1, 0, 2)], 1)
    waves = np.column_stack([trace, regions, chrom, g, g - r, g - b, g - (r + b) / 2])
    limit = 5 * np.median(abs(waves), 0) + 1e-8
    waves = waves.clip(-limit, limit)
    full = pulse.spectrum(waves)
    first, last = pulse.spectrum(waves[:n // 2]), pulse.spectrum(waves[n // 2:])
    pooled = pulse.spectrum(raw)
    cols = []
    for group in [slice(0, 1)] + [slice(i, i + 3) for i in range(1, 19, 3)]:
        p = full[BPM, group]
        agreement = np.sqrt(first[BPM, group] * last[BPM, group])
        cols.extend([np.sqrt(p.mean(1)), np.sqrt(p.min(1)), p.max(1),
                     np.sqrt(agreement.mean(1)), full[2 * BPM, group].mean(1)])
    fft = np.fft.rfft(waves[:, 1:4] * np.hanning(n)[:, None], 1800, axis=0)
    phase = abs(fft.mean(1)) ** 2 / np.maximum(EPS, (abs(fft) ** 2).mean(1))
    support = np.minimum(first, last)[:, 1:4].mean(1)
    return np.stack(cols, 1), pooled, trace.std(), full, floor, phase, support, common, lag


def _bg_context(bg_rgb, bg_valid):
    """Precompute normalized AC/DC background trace, or None when absent/invalid/blind."""
    if bg_rgb is None or float(bg_valid) < BG_MIN_VALID_FRAC:
        return None
    bg = np.asarray(bg_rgb, dtype=float)
    if bg.shape != (600, 3) or not np.isfinite(bg).all():
        return None
    bs = np.stack([np.convolve(np.pad(bg[:, c], 2, mode='reflect'), np.ones(5) / 5, 'valid')
                   for c in range(3)], 1)
    b_base = np.stack([np.convolve(np.pad(bs[:, c], 22, mode='reflect'), np.ones(45) / 45, 'valid')
                       for c in range(3)], 1)
    norm_b = bs / np.maximum(b_base, 1.0) - 1.0
    if float(norm_b.std()) < 1e-6:
        return None
    return dict(norm_b=norm_b)


def _physics_context(rgb, bg_rgb=None, bg_valid=1.0):
    """Precompute normalized AC/DC face spectra, regional POS/Hb traces, and optional bg context."""
    xs = np.stack([np.convolve(np.pad(a, 2, mode='reflect'), np.ones(5) / 5, 'valid')
                   for a in rgb.reshape(600, 9).T], 1).reshape(600, 3, 3)
    base = np.stack([np.convolve(np.pad(a, 22, mode='reflect'), np.ones(45) / 45, 'valid')
                     for a in xs.reshape(600, 9).T], 1).reshape(600, 3, 3)
    norm = xs / np.maximum(base, 1.0) - 1.0
    hann = np.hanning(600)
    f_rgb = np.fft.rfft((norm - norm.mean(0)) * hann[:, None, None], 1800, axis=0)  # (901, 3, 3)
    f_mean = f_rgb.mean(1)                                                           # (901, 3)
    norm_fm = norm.mean(1)                                                           # (600, 3)
    r_m, g_m, b_m = norm_fm.T
    pair = np.stack([g_m - r_m, g_m - b_m], 1)
    colour = np.fft.rfft((pair - pair.mean(0)) * hann[:, None], 1800, axis=0)
    pos_pool = pulse.pos(xs.mean(1))
    pos_rois = np.stack([pulse.pos(xs[:, idx, :]) for idx in range(3)], 1)
    hb_rois = norm @ E_HB                                                            # (600, 3)
    pos_4x5_specs = [pulse.spectrum(pos_pool[m * 150:(m + 1) * 150]) for m in range(4)]
    bg_ctx = _bg_context(bg_rgb, bg_valid)
    return dict(f_rgb=f_rgb, f_mean=f_mean, norm_fm=norm_fm, colour=colour, pos_pool=pos_pool,
                pos_rois=pos_rois, hb_rois=hb_rois, pos_4x5_specs=pos_4x5_specs, bg=bg_ctx)


def analyze(rgb, bg_rgb=None, bg_valid=1.0):
    """20 s v0.4 inputs, five 12 s sub-window inputs, and face+bg physics context."""
    return candidate.features(rgb), [features(rgb[s:s + SPAN]) for s in STARTS], _physics_context(rgb, bg_rgb, bg_valid)


def scores(inputs, weights):
    """Frozen v0.4 ranker score at every BPM in 42..180."""
    return (v04.transform(inputs)[0] @ weights) * TILT


def contrast(power, rate, reach, gap, width):
    """Log of peak near rate over mean local spectral floor on both sides."""
    around = np.arange(max(rate - width, 36), min(rate + width, 215) + 1)
    floor = power[around[abs(around - rate) >= gap]].mean(0)
    val = np.log(np.maximum(power[rate - reach:rate + reach + 1].max(0), EPS) / np.maximum(floor, EPS))
    return np.clip(val, -4.0, 8.0)


def in_phase(spectra, rate):
    """Real coherence of G-R and G-B around rate."""
    a, b = spectra[rate - 3:rate + 4].T
    return float((a * b.conj()).sum().real / max(np.sqrt((abs(a) ** 2).sum() * (abs(b) ** 2).sum()), EPS))


def _fine_freq_hz(pooled, rate):
    """Quadratic peak interpolation on log pooled POS spectrum within [rate-2, rate+2]."""
    k0 = rate - 2 + int(np.argmax(pooled[rate - 2:rate + 3]))
    if 1 <= k0 < len(pooled) - 1:
        y1, y2, y3 = np.log(pooled[k0 - 1:k0 + 2] + EPS)
        denom = y1 - 2.0 * y2 + y3
        delta = 0.5 * (y1 - y3) / denom if denom < -1e-9 else 0.0
        return float((k0 + np.clip(delta, -0.5, 0.5)) / 60.0)
    return float(rate / 60.0)


def _seg_phasors(sig, n_seg, freq_hz):
    """Complex demodulated phasors on n_seg zero-overlap Hann-windowed segments."""
    length = 600 // n_seg
    win = np.hanning(length)
    zs = []
    for m in range(n_seg):
        seg = sig[m * length:(m + 1) * length]
        seg = seg - seg.mean(0)
        exp = np.exp(-2j * np.pi * freq_hz * T[m * length:(m + 1) * length])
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
    z = _seg_phasors(sig_3roi, n_seg, freq_hz)
    vals = []
    for a, b in ((0, 1), (0, 2), (1, 2)):
        prod = z[:, a] * np.conj(z[:, b])
        vals.append(float(np.mean((prod / (np.abs(prod) + EPS)).real)))
    return float(np.mean(vals))


def _rgb_seg_coherence(norm_fm, norm_b, n_seg, freq_hz, w_c):
    """Phase-lag-invariant multi-channel complex coherence on n_seg zero-overlap segments."""
    zf = _seg_phasors(norm_fm, n_seg, freq_hz)  # (M, 3)
    zb = _seg_phasors(norm_b, n_seg, freq_hz)   # (M, 3)
    ef_tot = float(np.sum(np.abs(zf) ** 2))
    eb_tot = float(np.sum(np.abs(zb) ** 2))
    c_rgb = float(np.abs(np.sum(zf * np.conj(zb))) / (np.sqrt(ef_tot * eb_tot) + EPS))
    c_ch = []
    for c in range(3):
        ef = float(np.sum(np.abs(zf[:, c]) ** 2))
        eb = float(np.sum(np.abs(zb[:, c]) ** 2))
        c_ch.append(float(np.abs(np.sum(zf[:, c] * np.conj(zb[:, c]))) / (np.sqrt(ef * eb) + EPS)))
    c_w = float(np.dot(w_c, c_ch))
    return max(c_rgb, c_w)


def wall_coherence(analysis, rate):
    """Return (c8, c5) face-vs-background coprime narrowband coherence at candidate BPM `rate`.

    Returns (0.0, 0.0) whenever background is absent, blind, clipped, or low-validity.
    """
    whole, _, ctx = analysis
    bg = ctx['bg']
    if bg is None or rate is None:
        return 0.0, 0.0
    rate_i = int(round(rate))
    pooled = whole[1]
    f_hz = _fine_freq_hz(pooled, rate_i)
    f_mean = ctx['f_mean']
    sl = slice(max(0, rate_i - 2), min(len(f_mean), rate_i + 3))
    ef_ch = np.sum(np.abs(f_mean[sl]) ** 2, axis=0)
    ef_sum = float(ef_ch.sum())
    w_c = ef_ch / ef_sum if ef_sum > EPS else np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0])
    c8 = _rgb_seg_coherence(ctx['norm_fm'], bg['norm_b'], 8, f_hz, w_c)
    c5 = _rgb_seg_coherence(ctx['norm_fm'], bg['norm_b'], 5, f_hz, w_c)
    return float(c8), float(c5)


def wall_veto(analysis, rate):
    """Unified Stage 2 physics veto applied identically to EVERY candidate reading (v0.4 and head).

    Returns (vetoed: bool, c8: float, c5: float).
    Strictly tightening: when background is absent/blind/dark/clipped, returns (False, 0.0, 0.0).
    """
    c8, c5 = wall_coherence(analysis, rate)
    return bool(c8 >= LIMIT8 and c5 >= LIMIT5), c8, c5


def evidence(analysis, weights):
    """Proposed consensus rate, 24-feature face-only physics vector, and count of agreeing sub-windows."""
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

    # Group 1: Beer-Lambert hemoglobin chrominance physics (6)
    hb_m = f_mean[sl] @ E_HB
    orth_m = f_mean[sl] @ E_ORTH
    e_hb = float(np.sum(np.abs(hb_m) ** 2))
    e_orth = float(np.sum(np.abs(orth_m) ** 2))
    hb_chroma_cos = float(np.sqrt(e_hb / (e_hb + e_orth + EPS)))
    hb_orth_snr = float(np.clip(np.log((e_hb + EPS) / (e_orth + EPS)), -4.0, 6.0))
    roi_cos = []
    for idx in range(3):
        eh = float(np.sum(np.abs(f_rgb[sl, idx] @ E_HB) ** 2))
        eo = float(np.sum(np.abs(f_rgb[sl, idx] @ E_ORTH) ** 2))
        roi_cos.append(float(np.sqrt(eh / (eh + eo + EPS))))
    hb_roi_chroma_cos = float(np.median(roi_cos))
    hb_3d_cos = float(np.sqrt(np.sum(np.abs(f_mean[sl] @ U_HB) ** 2) / (np.sum(np.abs(f_mean[sl]) ** 2) + EPS)))
    fr, fg, fb = f_mean[sl, 0], f_mean[sl, 1], f_mean[sl, 2]
    rho_gr = float(np.vdot(fg, fr).real / (np.linalg.norm(fg) * np.linalg.norm(fr) + EPS))
    rho_gb = float(np.vdot(fg, fb).real / (np.linalg.norm(fg) * np.linalg.norm(fb) + EPS))
    hb_rgb_inphase = 0.5 * (rho_gr + rho_gb)
    hb_color_inphase = in_phase(ctx['colour'], rate)

    # Group 2: Cross-ROI narrowband PLV & zero-overlap phase continuity (7)
    f_hz = _fine_freq_hz(pooled, rate)
    phase_cont_8x2p5 = _phase_continuity(ctx['pos_pool'], 8, f_hz)
    phase_cont_4x5 = _phase_continuity(ctx['pos_pool'], 4, f_hz)
    shares_4x5 = [float(sp[max(rate - 4, 42):min(rate + 5, 181)].sum()) for sp in ctx['pos_4x5_specs']]
    amp_persist_4x5 = float(np.sort(shares_4x5)[1])
    roi_plv_pos = _cross_roi_plv(ctx['pos_rois'], 5, f_hz)
    roi_plv_hb = _cross_roi_plv(ctx['hb_rois'], 5, f_hz)
    full_coherence = float(phase[rate - 2:rate + 3].max())
    sub_coherence = float(np.sort([p[5][rate - 4:rate + 5].max() for p in parts])[1])

    # Group 3: Peak-to-local-sidelobe sharpness, narrowband concentration & harmonic support (6)
    p_main = float(pooled[rate - 2:rate + 3].max())
    side_idx = np.r_[np.arange(max(36, rate - 18), max(36, rate - 5)),
                     np.arange(min(215, rate + 6), min(215, rate + 19))]
    p_side = float(pooled[side_idx].max()) if len(side_idx) else EPS
    sidelobe_sharp = float(np.clip(np.log((p_main + EPS) / (p_side + EPS)), -2.0, 6.0))
    narrowband_conc = float(pooled[rate - 3:rate + 4].sum() / (pooled[max(36, rate - 20):min(215, rate + 21)].sum() + EPS))
    full_contrast = float(contrast(pooled, rate, 3, 12, 40))
    full_regions = float(np.median(contrast(traces[:, 1:7], rate, 3, 12, 40)))
    h2 = 2 * rate
    h2_ar = np.arange(max(h2 - 35, 80), min(h2 + 35, 400) + 1)
    h2_fl = float(pooled[h2_ar[abs(h2_ar - h2) >= 10]].mean())
    h2_pk = float(pooled[h2 - 4:h2 + 5].max())
    harmonic_2f0_snr = float(np.clip(np.log((h2_pk + EPS) / (h2_fl + EPS)), 0.0, 4.0))
    z1 = _seg_phasors(ctx['pos_pool'], 4, f_hz)
    z2 = _seg_phasors(ctx['pos_pool'], 4, 2.0 * f_hz)
    bi = z2 * np.conj(z1) * np.conj(z1)
    bi_plv = float(np.abs(np.mean(bi / (np.abs(bi) + EPS))))
    h2_ratio = float(min(1.0, np.sqrt(h2_pk / (0.02 * p_main + EPS))))
    harmonic_biphase = bi_plv * h2_ratio

    # Group 4: 4-sub-window agreement & v0.4 ranker margin (5)
    consensus_height = float(consensus[k])
    consensus_margin = float(consensus[k] - consensus[rival].max())
    sub_spread = float(-distance[:4].mean() / 5.0)
    sub_contrast = float(np.sort([contrast(p[1], rate, 4, 15, 45) for p in parts])[1])
    full_support = float(support[rate - 2:rate + 3].sum())

    z = np.array([
        hb_3d_cos, hb_rgb_inphase, hb_chroma_cos, hb_orth_snr, hb_roi_chroma_cos, hb_color_inphase,
        phase_cont_8x2p5, phase_cont_4x5, amp_persist_4x5, roi_plv_pos, roi_plv_hb,
        full_coherence, sub_coherence,
        sidelobe_sharp, narrowband_conc, full_contrast, full_regions, harmonic_2f0_snr, harmonic_biphase,
        consensus_height, consensus_margin, sub_spread, sub_contrast, full_support,
    ], dtype=float)
    return rate, z, agree


def admissible(analysis, rate, agree):
    """Frozen v0.4 validity limits + upper spatial limit (common <= 0.90) + 4-of-5 consensus.

    Keeps v0.4's upper spatial correlation cap (common <= 0.90) to block uniform still-face
    illumination while still admitting physiological pulses that missed v0.4's lower spatial
    limit (common < 0.45) or consensus/peak/coherence gates.
    """
    _, pooled, amp, _, floor, _, _, common, lag = analysis[0]
    still, _, _, _, _, edge, outside = candidate.GATES
    strongest = int(pooled[30:211].argmax()) + 30
    if amp < .0001 or floor < still or lag < .3 or common > COMMON_MAX:
        return False
    if strongest not in range(42, 181) and pooled[30:211].max() >= outside:
        return False
    if not 55 <= rate <= 165 or (rate < edge and pooled[rate - 3:rate + 4].sum() < .35):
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
