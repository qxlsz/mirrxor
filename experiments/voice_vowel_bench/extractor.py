"""Pure-stdlib sustained-vowel (/a:/) acoustic scalar extractor with fail-closed decoy vetoes.

Operates strictly in volatile memory on 4-second mono float waveforms (8000 Hz)
and emits ONLY contract-validated window-level scalar payloads (`contract.py`).
Raw waveforms, frame sequences, spectra, and cepstra never leave this module.
"""
from __future__ import annotations

import math
from operator import mul

from experiments.voice_vowel_bench import contract

RATE = 8000
WINDOW_S = contract.WINDOW_S
N_SAMPLES = RATE * WINDOW_S

# FFT / STFT constants
N_FFT = 512
HALF_FFT = N_FFT // 2
FRAME_LEN = 384          # 48 ms frame, zero-padded to 512 -> exact linear autocorr up to lag 128
N_FRAMES = 18            # evenly spaced across central 3.5 s (~200 ms spacing)
LAG_MIN = 22             # ~363.6 Hz upper pitch search bound
LAG_MAX = 116            # ~69.0 Hz lower pitch search bound
F0_MIN = 70.0
F0_MAX = 350.0


def _build_fft_tables(n: int):
    bits = int(round(math.log2(n)))
    bitrev = [0] * n
    for i in range(n):
        rev = 0
        x = i
        for _ in range(bits):
            rev = (rev << 1) | (x & 1)
            x >>= 1
        bitrev[i] = rev
    tw_cos = []
    tw_sin = []
    size = 2
    while size <= n:
        half = size >> 1
        step = -2.0 * math.pi / size
        tw_cos.append([math.cos(step * k) for k in range(half)])
        tw_sin.append([math.sin(step * k) for k in range(half)])
        size <<= 1
    return bitrev, tw_cos, tw_sin


_BITREV, _TW_COS, _TW_SIN = _build_fft_tables(N_FFT)
_HANN = [0.5 - 0.5 * math.cos(2.0 * math.pi * (i + 0.5) / FRAME_LEN) for i in range(FRAME_LEN)]

# 12 log-spaced bands from 150 Hz to 3500 Hz for spectral tilt & inter-frame spectral flux
_BAND_EDGES_HZ = [150.0 * (3500.0 / 150.0) ** (i / 12.0) for i in range(13)]
_BAND_BINS = []
_BAND_LOG2_F = []
for _i in range(12):
    _lo = max(1, int(math.floor(_BAND_EDGES_HZ[_i] * N_FFT / RATE)))
    _hi = min(HALF_FFT, int(math.ceil(_BAND_EDGES_HZ[_i + 1] * N_FFT / RATE)))
    if _hi <= _lo:
        _hi = _lo + 1
    _BAND_BINS.append((_lo, _hi))
    _BAND_LOG2_F.append(math.log2(math.sqrt(_BAND_EDGES_HZ[_i] * _BAND_EDGES_HZ[_i + 1])))

_TILT_X_MEAN = sum(_BAND_LOG2_F) / len(_BAND_LOG2_F)
_TILT_X_VAR = sum((x - _TILT_X_MEAN) ** 2 for x in _BAND_LOG2_F)

# Precomputed regression constants for CPPS linear trendline over quefrencies [22..116]
_CPPS_Q_LO = 22
_CPPS_Q_HI = 116
_CPPS_QS = list(range(_CPPS_Q_LO, _CPPS_Q_HI + 1))
_CPPS_Q_N = len(_CPPS_QS)
_CPPS_Q_MEAN = sum(_CPPS_QS) / _CPPS_Q_N
_CPPS_Q_VAR = sum((q - _CPPS_Q_MEAN) ** 2 for q in _CPPS_QS)


def _fft_split(in_re: list, in_im: list) -> tuple:
    """Fast iterative radix-2 FFT on parallel float lists."""
    n = N_FFT
    bitrev = _BITREV
    re = [in_re[idx] for idx in bitrev]
    im = [in_im[idx] for idx in bitrev]
    tw_cos_all = _TW_COS
    tw_sin_all = _TW_SIN
    size = 2
    stage = 0
    while size <= n:
        half = size >> 1
        cos_t = tw_cos_all[stage]
        sin_t = tw_sin_all[stage]
        for start in range(0, n, size):
            for k in range(half):
                i1 = start + k
                i2 = i1 + half
                wr = cos_t[k]
                wi = sin_t[k]
                r2 = re[i2]
                m2 = im[i2]
                vr = r2 * wr - m2 * wi
                vi = r2 * wi + m2 * wr
                r1 = re[i1]
                m1 = im[i1]
                re[i1] = r1 + vr
                im[i1] = m1 + vi
                re[i2] = r1 - vr
                im[i2] = m1 - vi
        size <<= 1
        stage += 1
    return re, im


def _two_real_fft(x: list, y: list) -> tuple:
    """Compute FFT of two real length-512 vectors simultaneously in ONE FFT call."""
    re, im = _fft_split(x, y)
    n = N_FFT
    half = HALF_FFT
    xr = [0.0] * (half + 1)
    xi = [0.0] * (half + 1)
    yr = [0.0] * (half + 1)
    yi = [0.0] * (half + 1)
    xr[0] = re[0]
    yr[0] = im[0]
    xr[half] = re[half]
    yr[half] = im[half]
    for k in range(1, half):
        rk = re[k]
        ik = im[k]
        rn = re[n - k]
        in_ = im[n - k]
        xr[k] = 0.5 * (rk + rn)
        xi[k] = 0.5 * (ik - in_)
        yr[k] = 0.5 * (ik + in_)
        yi[k] = 0.5 * (rn - rk)
    return xr, xi, yr, yi


def _median(vals: list) -> float:
    s = sorted(vals)
    n = len(s)
    mid = n >> 1
    if n & 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def _percentile(vals: list, q: float) -> float:
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (pos - lo) * (s[hi] - s[lo])


def _envelope_modulation_ratio(rms_vals: list, env_rate_hz: float) -> float:
    """Normalized modulation power in the 2.0-8.0 Hz syllabic band via Goertzel."""
    n = len(rms_vals)
    mean_v = sum(rms_vals) / n
    if mean_v <= 1e-9:
        return 1.0
    centered = [v - mean_v for v in rms_vals]
    dc_energy = (mean_v * n) ** 2
    max_mod = 0.0
    for step in range(4, 17):
        freq = step * 0.5
        omega = 2.0 * math.pi * freq / env_rate_hz
        coeff = 2.0 * math.cos(omega)
        s1 = 0.0
        s2 = 0.0
        for x in centered:
            s0 = x + coeff * s1 - s2
            s2 = s1
            s1 = s0
        power = s1 * s1 + s2 * s2 - coeff * s1 * s2
        if power > max_mod:
            max_mod = power
    return math.sqrt(max(0.0, max_mod) / dc_energy) * 2.0


def _measure_jitter_shimmer(hp: list, f0_med: float) -> tuple:
    """Cycle-to-cycle local jitter (%) and shimmer (%) via Praat-style waveform matching.

    Matches consecutive glottal cycles of length L=round(T0) by normalized
    cross-correlation with parabolic lag refinement, averaging out additive
    aspiration noise and eliminating integer-slice shimmer artifacts.
    """
    t0 = RATE / f0_med
    win_l = max(16, int(round(t0)))
    lo_lag = max(10, int(math.floor(0.88 * t0)))
    hi_lag = max(lo_lag + 2, int(math.ceil(1.12 * t0)))

    start = int(0.65 * RATE)
    end = int(3.35 * RATE) - win_l - hi_lag - 2
    if end <= start + 4 * win_l:
        return None, None

    # Find the quietest point (minimum short-term energy) in the first period so
    # each cycle's sharp glottal closure spike sits safely near the center of [pos, pos+win_l].
    seg_s = start
    seg_e = int(3.35 * RATE)
    seg = hp[seg_s:seg_e]
    n_seg = len(seg)
    pref = [0.0] * (n_seg + 1)
    acc = 0.0
    for i, v in enumerate(seg):
        acc += v * v
        pref[i + 1] = acc

    micro = max(4, win_l // 8)
    best_quiet = 0
    min_e = 1e30
    for i in range(0, min(win_l, n_seg - micro - 1)):
        e_m = pref[i + micro] - pref[i]
        if e_m < min_e:
            min_e = e_m
            best_quiet = i

    pos_f = float(best_quiet)
    limit = n_seg - win_l - hi_lag - 2
    periods = []
    amps = []
    max_cycles = 32
    sqrt = math.sqrt
    # Hann taper over each cycle eliminates integer-boundary RMS jump artifacts
    cyc_hann = [0.5 - 0.5 * math.cos(2.0 * math.pi * (j + 0.5) / win_l) for j in range(win_l)]
    cyc_hann_sq = [w * w for w in cyc_hann]
    cyc_hann_sum = sum(cyc_hann_sq)

    while int(round(pos_f)) < limit and len(periods) < max_cycles:
        pos = int(round(pos_f))
        e1 = pref[pos + win_l] - pref[pos]
        if e1 <= 1e-10:
            pos_f += t0
            continue
        s1 = seg[pos : pos + win_l]
        best_r = -2.0
        best_lag = win_l
        r_map = {}
        for lag in range(lo_lag, hi_lag + 1):
            p2 = pos + lag
            e2 = pref[p2 + win_l] - pref[p2]
            if e2 <= 1e-10:
                r = 0.0
            else:
                dot = sum(map(mul, s1, seg[p2 : p2 + win_l]))
                r = dot / sqrt(e1 * e2)
            r_map[lag] = r
            if r > best_r:
                best_r = r
                best_lag = lag

        if best_r >= 0.45:
            if lo_lag < best_lag < hi_lag:
                y0 = r_map[best_lag - 1]
                y1 = r_map[best_lag]
                y2 = r_map[best_lag + 1]
                denom = y0 - 2.0 * y1 + y2
                delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom)) if abs(denom) > 1e-12 else 0.0
            else:
                delta = 0.0
            step = best_lag + delta
            periods.append(step)
            w_e = sum(w2 * v * v for w2, v in zip(cyc_hann_sq, s1))
            amps.append(sqrt(w_e / cyc_hann_sum))
            pos_f += step
        else:
            pos_f += t0

    if len(periods) < 15:
        return None, None

    mean_t = sum(periods) / len(periods)
    mean_a = sum(amps) / len(amps)
    if mean_t <= 0.0 or mean_a <= 1e-9:
        return None, None

    # Use trimmed/direct mean absolute consecutive difference (standard local jitter/shimmer)
    diffs_t = [abs(periods[i + 1] - periods[i]) for i in range(len(periods) - 1)]
    diffs_a = [abs(amps[i + 1] - amps[i]) for i in range(len(amps) - 1)]
    jitter_pct = 100.0 * (sum(diffs_t) / len(diffs_t)) / mean_t
    shimmer_pct = 100.0 * (sum(diffs_a) / len(diffs_a)) / mean_a
    return jitter_pct, shimmer_pct


def describe(samples, rate: int = RATE) -> tuple:
    """Analyze one 4 s waveform and return `(raw_scalars_dict, reasons_list)`.

    All frame-level arrays remain strictly local and are discarded on return.
    """
    if rate != RATE or len(samples) != N_SAMPLES:
        return {}, ["window_length"]

    # Fused sanity check + 40 Hz highpass + total energy in a single pass
    keep = math.exp(-2.0 * math.pi * 40.0 / RATE)
    isfinite = math.isfinite
    peak = 0.0
    clipped_count = 0
    prev_x = 0.0
    prev_y = 0.0
    total_e = 0.0
    hp = [0.0] * N_SAMPLES

    for i, v in enumerate(samples):
        if type(v) not in (int, float) or not isfinite(v):
            return {}, ["out_of_range"]
        av = v if v >= 0.0 else -v
        if av > peak:
            peak = av
        if av >= 0.985:
            clipped_count += 1
        y = v - prev_x + keep * prev_y
        prev_x = v
        prev_y = y
        hp[i] = y
        total_e += y * y

    if peak >= 0.99 or clipped_count > int(0.005 * N_SAMPLES):
        return {}, ["clipped"]

    if math.sqrt(total_e / N_SAMPLES) < 0.004:
        return {}, ["silence"]

    # Stage 1: 20 ms envelope stationarity & pause veto over central 3.5 s
    env_step = 160  # 20 ms
    env_rms = []
    for start in range(int(0.25 * RATE), int(3.75 * RATE) - env_step + 1, env_step):
        seg_e = 0.0
        for i in range(start, start + env_step):
            val = hp[i]
            seg_e += val * val
        env_rms.append(math.sqrt(seg_e / env_step))

    p90_rms = _percentile(env_rms, 0.90)
    med_rms = _median(env_rms)
    if p90_rms < 0.004 or med_rms <= 1e-6:
        return {}, ["silence"]

    active_thresh = max(0.20 * p90_rms, 0.003)
    active_frac = sum(1 for r in env_rms if r >= active_thresh) / len(env_rms)
    mean_rms = sum(env_rms) / len(env_rms)
    std_rms = math.sqrt(sum((r - mean_rms) ** 2 for r in env_rms) / len(env_rms))
    env_cv = std_rms / mean_rms
    crest = max(env_rms) / med_rms
    mod_ratio = _envelope_modulation_ratio(env_rms, RATE / env_step)

    if active_frac < 0.85 or env_cv > 0.28 or crest > 2.6 or mod_ratio > 0.14:
        return {}, ["non_stationary"]

    # Stage 2: 22-frame FFT analysis using two-real-vectors-per-FFT packing
    c_start = int(0.25 * RATE)
    c_end = int(3.75 * RATE) - FRAME_LEN
    hop = (c_end - c_start) / max(1, N_FRAMES - 1)
    zeros_pad = [0.0] * (N_FFT - FRAME_LEN)
    hann = _HANN
    log10 = math.log10
    sqrt = math.sqrt

    frame_f0 = []
    frame_hnr = []
    frame_voiced = []
    frame_ceps = []
    frame_band_profiles = []
    frame_tilts = []
    avg_power = [0.0] * (HALF_FFT + 1)
    n_voiced = 0

    for fi in range(N_FRAMES):
        pos = c_start + int(round(fi * hop))
        seg = hp[pos : pos + FRAME_LEN]
        mean_seg = sum(seg) / FRAME_LEN
        centered = [v - mean_seg for v in seg]

        prefix_e = [0.0] * (FRAME_LEN + 1)
        acc = 0.0
        for i, v in enumerate(centered):
            acc += v * v
            prefix_e[i + 1] = acc
        if acc <= 1e-10:
            frame_voiced.append(False)
            frame_ceps.append([0.0] * HALF_FFT)
            continue

        x_in = centered + zeros_pad
        y_in = [centered[i] * hann[i] for i in range(FRAME_LEN)] + zeros_pad
        xr, xi, yr, yi = _two_real_fft(x_in, y_in)

        pow_lin_sym = [0.0] * N_FFT
        log_p_sym = [0.0] * N_FFT
        pow_w = [0.0] * (HALF_FFT + 1)
        for k in range(HALF_FFT + 1):
            pl = xr[k] * xr[k] + xi[k] * xi[k]
            pw = yr[k] * yr[k] + yi[k] * yi[k]
            pow_w[k] = pw
            lp = 10.0 * log10(pw + 1e-12)
            pow_lin_sym[k] = pl
            log_p_sym[k] = lp
            if 0 < k < HALF_FFT:
                pow_lin_sym[N_FFT - k] = pl
                log_p_sym[N_FFT - k] = lp

        acf_re, ceps_im = _fft_split(pow_lin_sym, log_p_sym)
        inv_n = 1.0 / N_FFT
        acf = [acf_re[lag] * inv_n for lag in range(LAG_MAX + 3)]
        ceps = [abs(ceps_im[q]) * inv_n * 8.2 for q in range(HALF_FFT)]
        frame_ceps.append(ceps)

        r_vals = [0.0] * (LAG_MAX - LAG_MIN + 3)
        total_e_f = prefix_e[FRAME_LEN]
        for idx, lag in enumerate(range(LAG_MIN - 1, LAG_MAX + 2)):
            e1 = prefix_e[FRAME_LEN - lag]
            e2 = total_e_f - prefix_e[lag]
            denom = sqrt(e1 * e2)
            r_vals[idx] = acf[lag] / denom if denom > 1e-12 else 0.0

        # Cepstrum-validated shortest-strong-peak pitch selection:
        # Requiring local cepstral prominence (>= 0.50 of max above mean) eliminates
        # F1-ringing side-lobes (T0 - T_F1), while selecting the shortest lag with
        # r >= 0.85 * top_r eliminates subharmonic halving (2*T0, 3*T0).
        c_slice = ceps[LAG_MIN : LAG_MAX + 1]
        c_mean = sum(c_slice) / len(c_slice)
        c_max = max(c_slice)
        c_thresh = c_mean + 0.45 * max(1.0, c_max - c_mean)

        peaks = []
        for idx in range(1, len(r_vals) - 1):
            if r_vals[idx] >= r_vals[idx - 1] and r_vals[idx] >= r_vals[idx + 1]:
                lag_p = LAG_MIN - 1 + idx
                if LAG_MIN <= lag_p <= LAG_MAX:
                    c_local = max(ceps[lag_p - 1], ceps[lag_p], ceps[lag_p + 1])
                    peaks.append((r_vals[idx], c_local, lag_p, idx))

        best_lag = None
        best_r = 0.0
        if peaks:
            top_r = max(p[0] for p in peaks)
            if top_r >= 0.45:
                ceps_ok = [p for p in peaks if p[0] >= 0.82 * top_r and p[1] >= c_thresh]
                if ceps_ok:
                    chosen = ceps_ok[0]  # shortest lag passing both ACF and cepstrum prominence
                else:
                    chosen = next(p for p in peaks if p[0] >= 0.90 * top_r)
                raw_r, _, lag_c, idx_c = chosen
                y0, y1, y2 = r_vals[idx_c - 1], r_vals[idx_c], r_vals[idx_c + 1]
                denom = y0 - 2.0 * y1 + y2
                if abs(denom) > 1e-12:
                    delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
                    r_interp = y1 - 0.25 * (y0 - y2) * delta
                else:
                    delta = 0.0
                    r_interp = y1
                best_lag = lag_c + delta
                best_r = min(max(r_interp, 0.0), 0.9999)

        f0 = RATE / best_lag if best_lag else 0.0
        is_voiced = bool(best_lag and best_r >= 0.45 and F0_MIN <= f0 <= F0_MAX)
        frame_voiced.append(is_voiced)

        band_db = []
        for lo, hi in _BAND_BINS:
            mean_p = sum(pow_w[lo:hi]) / (hi - lo)
            band_db.append(10.0 * log10(mean_p + 1e-12))
        mean_b = sum(band_db) / len(band_db)
        frame_band_profiles.append([b - mean_b for b in band_db])

        if is_voiced:
            n_voiced += 1
            frame_f0.append(f0)
            frame_hnr.append(10.0 * log10(best_r / (1.0 - best_r)))
            tilt = sum((x - _TILT_X_MEAN) * (b - mean_b) for x, b in zip(_BAND_LOG2_F, band_db)) / _TILT_X_VAR
            frame_tilts.append(tilt)
            for k in range(HALF_FFT + 1):
                avg_power[k] += pow_w[k]

    # Gate: voicing completeness (rejects noise, whispers, unvoiced decoys)
    voiced_frac = n_voiced / N_FRAMES
    if voiced_frac < 0.75 or n_voiced < 13:
        return {}, ["no_voicing"]

    # Gate: pitch stability (P10-P90 tolerates isolated single-frame breathy octave glitches
    # while still catching speech intonation and melodic music contours > 2.5 st)
    f0_med = _median(frame_f0)
    f0_st = [12.0 * math.log2(f / f0_med) for f in frame_f0]
    pitch_spread_st = _percentile(f0_st, 0.90) - _percentile(f0_st, 0.10)
    if pitch_spread_st > 2.5:
        return {}, ["pitch_unstable"]

    # Gate: inter-frame spectral stationarity (rejects phoneme changes / speech / chord changes)
    flux_vals = []
    for i in range(len(frame_band_profiles) - 1):
        p1, p2 = frame_band_profiles[i], frame_band_profiles[i + 1]
        rms_diff = sqrt(sum((a - b) ** 2 for a, b in zip(p1, p2)) / len(p1))
        flux_vals.append(rms_diff)
    if _median(flux_vals) > 2.6:
        return {}, ["non_stationary"]

    avg_power = [p / n_voiced for p in avg_power]

    # Gate: vowel /a:/ spectral envelope & monophonic harmonicity check
    bin_hz = RATE / N_FFT
    tot_lo = int(round(100.0 / bin_hz))
    tot_hi = int(round(3800.0 / bin_hz))
    total_spec_e = sum(avg_power[tot_lo : tot_hi + 1]) + 1e-12

    f12_lo = int(round(520.0 / bin_hz))
    f12_hi = int(round(1620.0 / bin_hz))
    f12_e = sum(avg_power[f12_lo : f12_hi + 1])

    val_lo = int(round(1700.0 / bin_hz))
    val_hi = int(round(2350.0 / bin_hz))
    val_e = sum(avg_power[val_lo : val_hi + 1]) + 1e-12

    f12_frac = f12_e / total_spec_e
    f12_mean_p = f12_e / (f12_hi - f12_lo + 1)
    val_mean_p = val_e / (val_hi - val_lo + 1)
    f12_over_valley_db = 10.0 * log10((f12_mean_p + 1e-12) / (val_mean_p + 1e-12))

    # Harmonic richness & anti-polyphony check (rejects sine tones, square/organ drones, triad chords)
    harm_bins = set()
    harm_peaks = []
    max_harm = min(10, int(2000.0 / f0_med))
    for h in range(1, max_harm + 1):
        center = int(round(h * f0_med / bin_hz))
        if 1 <= center < len(avg_power) - 1:
            local_peak = max(avg_power[max(0, center - 1) : min(len(avg_power), center + 2)])
            harm_peaks.append(local_peak)
            for b in range(max(0, center - 2), min(len(avg_power), center + 3)):
                harm_bins.add(b)

    spec_floor = _percentile(avg_power[tot_lo : int(round(2200.0 / bin_hz))], 0.30) + 1e-12
    strong_harmonics = sum(1 for hp_v in harm_peaks if hp_v >= 4.0 * spec_floor)

    check_lo = max(4, int(round(0.75 * f0_med / bin_hz)))
    check_hi = min(len(avg_power) - 2, int(round(min(1800.0, 7.0 * f0_med) / bin_hz)))
    harm_band_e = 0.0
    inharm_band_e = 0.0
    max_inharm_peak = 0.0
    for b in range(check_lo, check_hi + 1):
        p = avg_power[b]
        if b in harm_bins:
            harm_band_e += p
        else:
            inharm_band_e += p
            if p > max_inharm_peak:
                max_inharm_peak = p

    strongest_harm = max(harm_peaks) if harm_peaks else 1e-12
    inharm_ratio = inharm_band_e / (harm_band_e + inharm_band_e + 1e-12)
    inharm_peak_ratio = max_inharm_peak / (strongest_harm + 1e-12)
    tilt_med = _median(frame_tilts)

    if (
        f12_frac < 0.04
        or f12_over_valley_db < 3.0
        or strong_harmonics < 3
        or inharm_ratio > 0.35
        or inharm_peak_ratio > 0.25
        or tilt_med > -2.5
    ):
        return {}, ["not_vowel_spectrum"]

    # Stage 3: 2D smoothed CPPS across voiced frames
    cpps_vals = []
    f0_q = RATE / f0_med
    q_search_lo = max(_CPPS_Q_LO, int(math.floor(0.75 * f0_q)))
    q_search_hi = min(_CPPS_Q_HI, int(math.ceil(1.25 * f0_q)))

    for fi in range(N_FRAMES):
        if not frame_voiced[fi]:
            continue
        t_lo = max(0, fi - 2)
        t_hi = min(N_FRAMES, fi + 3)
        n_t = t_hi - t_lo
        smooth_q = [0.0] * _CPPS_Q_N
        for qi, q in enumerate(_CPPS_QS):
            acc_q = 0.0
            for tf in range(t_lo, t_hi):
                c_row = frame_ceps[tf]
                acc_q += (c_row[q - 1] + c_row[q] + c_row[q + 1]) / 3.0
            smooth_q[qi] = acc_q / n_t

        mean_c = sum(smooth_q) / _CPPS_Q_N
        slope = sum((q - _CPPS_Q_MEAN) * (c - mean_c) for q, c in zip(_CPPS_QS, smooth_q)) / _CPPS_Q_VAR
        intercept = mean_c - slope * _CPPS_Q_MEAN

        prom = max(
            smooth_q[q - _CPPS_Q_LO] - (intercept + slope * q)
            for q in range(q_search_lo, q_search_hi + 1)
        )
        cpps_vals.append(prom)

    cpps_db = _median(cpps_vals)
    hnr_db = _median(frame_hnr)

    if hnr_db < 4.0 or cpps_db < 4.5:
        return {}, ["low_snr_or_reverb"]

    # Stage 4: cycle-to-cycle local jitter and local shimmer via waveform matching
    jitter_pct, shimmer_pct = _measure_jitter_shimmer(hp, f0_med)
    if jitter_pct is None or shimmer_pct is None:
        return {}, ["no_voicing"]

    raw = {
        "f0_median_hz": f0_med,
        "cpps_db": cpps_db,
        "hnr_db": hnr_db,
        "jitter_local_pct": jitter_pct,
        "shimmer_local_pct": shimmer_pct,
        "spectral_tilt_db_oct": tilt_med,
    }
    return raw, []


def extract_payload(samples, rate: int = RATE) -> bytes:
    """Extract and export a contract-validated ASCII payload from one 4 s waveform."""
    described = describe(samples, rate=rate)
    return contract.export(described, task="sustained_vowel_a")
