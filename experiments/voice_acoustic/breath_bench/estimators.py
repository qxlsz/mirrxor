"""Three competing pure-stdlib quiet-breath-sound estimators, gated through contract.py.

No file I/O, network, ASR, transcripts, or external dependencies.
Every public summary passes strictly through experiments.voice_acoustic.contract.
"""
from array import array
import math

from experiments.voice_acoustic import acoustic, contract

RATE = acoustic.RATE            # 8000 Hz
WINDOW_S = acoustic.WINDOW_S    # 60 s
N_SAMPLES = RATE * WINDOW_S
FLOOR = acoustic.FLOOR

# Precomputed 256-point radix-2 FFT tables (32 ms frame, 31.25 Hz bin width at 8 kHz)
_FFT_N = 256
_FFT_LOG2 = 8
_FFT_HOP = 400                  # 50 ms hop -> 1200 frames per 60 s window (20 Hz frame rate)
_FFT_FPS = RATE / _FFT_HOP
_HANN_256 = [0.5 - 0.5 * math.cos(2.0 * math.pi * (n + 0.5) / _FFT_N) for n in range(_FFT_N)]
_BITREV = [int(f"{i:0{_FFT_LOG2}b}"[::-1], 2) for i in range(_FFT_N)]
_TWIDDLE_COS = [math.cos(-2.0 * math.pi * k / _FFT_N) for k in range(_FFT_N // 2)]
_TWIDDLE_SIN = [math.sin(-2.0 * math.pi * k / _FFT_N) for k in range(_FFT_N // 2)]
_BREATH_BINS = range(10, 103)   # 312.5 Hz .. 3187.5 Hz
_SPEECH_BINS = range(8, 97)     # 250.0 Hz .. 3000.0 Hz
_HARM_BINS = range(5, 81)       # 156.25 Hz .. 2500.0 Hz
_BIN_HZ = [k * (RATE / _FFT_N) for k in range(_FFT_N // 2 + 1)]


def _fft_mag_256(frame):
    """Magnitude spectrum (bins 0..128) of a 256-sample real frame with Hann window."""
    re = [0.0] * _FFT_N
    im = [0.0] * _FFT_N
    hw = _HANN_256
    br = _BITREV
    for i in range(_FFT_N):
        re[br[i]] = frame[i] * hw[i]

    size = 2
    step = _FFT_N // 2
    tcos = _TWIDDLE_COS
    tsin = _TWIDDLE_SIN
    while size <= _FFT_N:
        half = size // 2
        for start in range(0, _FFT_N, size):
            k = 0
            for j in range(start, start + half):
                wr = tcos[k]
                wi = tsin[k]
                u_re = re[j]
                u_im = im[j]
                jp = j + half
                v_re = re[jp] * wr - im[jp] * wi
                v_im = re[jp] * wi + im[jp] * wr
                re[j] = u_re + v_re
                im[j] = u_im + v_im
                re[jp] = u_re - v_re
                im[jp] = u_im - v_im
                k += step
        size <<= 1
        step >>= 1

    return [math.hypot(re[k], im[k]) for k in range(_FFT_N // 2 + 1)]


def _biquad(x, b0, b1, b2, a1, a2):
    out = array("d", [0.0]) * len(x)
    s1 = 0.0
    s2 = 0.0
    for i, v in enumerate(x):
        y = b0 * v + s1
        s1 = b1 * v - a1 * y + s2
        s2 = b2 * v - a2 * y
        out[i] = y
    return list(out)


def _butter_highpass(x, cutoff_hz):
    w0 = 2.0 * math.pi * cutoff_hz / RATE
    c = math.cos(w0)
    alpha = math.sin(w0) / math.sqrt(2.0)
    a0 = 1.0 + alpha
    b0 = ((1.0 + c) * 0.5) / a0
    b1 = -(1.0 + c) / a0
    a1 = (-2.0 * c) / a0
    a2 = (1.0 - alpha) / a0
    return _biquad(x, b0, b1, b0, a1, a2)


def _butter_lowpass(x, cutoff_hz):
    w0 = 2.0 * math.pi * cutoff_hz / RATE
    c = math.cos(w0)
    alpha = math.sin(w0) / math.sqrt(2.0)
    a0 = 1.0 + alpha
    b0 = ((1.0 - c) * 0.5) / a0
    b1 = (1.0 - c) / a0
    a1 = (-2.0 * c) / a0
    a2 = (1.0 - alpha) / a0
    return _biquad(x, b0, b1, b0, a1, a2)


def _sanity_check(x):
    if len(x) != N_SAMPLES:
        return ("window_length",)
    if sum(1 for v in x if abs(v) >= 0.999) > len(x) // 1000:
        return ("clipped",)
    if math.sqrt(math.fsum(v * v for v in x) / len(x)) < FLOOR:
        return ("silence",)
    return None


def _basic_voice_and_pauses(x):
    """Frame-level pitch autocorrelation check and basic activity/pause stats on steady x."""
    energy = acoustic._energy(x)
    step = acoustic.STEP
    loud = [math.sqrt(max(energy[i + step] - energy[i], 0.0) / step)
            for i in range(0, len(x) - step + 1, step)]
    quiet = acoustic.SOUND * acoustic.percentile(loud, 0.95)
    frame = acoustic.FRAME
    count = len(x) // frame
    voiced = 0
    sounding = 0
    for f in range(count):
        s = f * frame
        if math.sqrt(max(energy[s + frame] - energy[s], 0.0) / frame) <= quiet:
            continue
        sounding += 1
        strength, _ = acoustic._pitch(x[s:s + frame])
        if strength >= acoustic.VOICED:
            voiced += 1
    pauses = [(b - a) * step / RATE for a, b in acoustic._runs(v <= quiet for v in loud)
              if a > 0 and b < len(loud) and (b - a) * step >= acoustic.PAUSE_S * RATE]
    voiced_frac = voiced / count
    unvoiced_frac = max(0.0, (sounding - voiced) / count)
    pause_count = len(pauses)
    pause_med = acoustic.percentile(pauses, 0.5) if pauses else None
    return voiced_frac, unvoiced_frac, pause_count, pause_med


def _smooth_box(series, radius):
    n = len(series)
    if radius <= 0 or n == 0:
        return list(series)
    acc = [0.0]
    s = 0.0
    for v in series:
        s += v
        acc.append(s)
    out = []
    for i in range(n):
        lo = max(0, i - radius)
        hi = min(n, i + radius + 1)
        out.append((acc[hi] - acc[lo]) / (hi - lo))
    return out


def _goertzel_depth(series, fps, low_hz, high_hz, step_hz):
    """Normalized modulation depth in [low_hz, high_hz] via Goertzel recurrence."""
    n = len(series)
    mean = math.fsum(series) / n if n else 0.0
    if mean <= 1e-12:
        return 0.0, low_hz
    win = [0.5 - 0.5 * math.cos(2.0 * math.pi * (i + 0.5) / n) for i in range(n)]
    wsum = math.fsum(win)
    centered = [(v - mean) * w for v, w in zip(series, win)]
    best_p = -1.0
    best_hz = low_hz
    steps = int(round((high_hz - low_hz) / step_hz))
    for k in range(steps + 1):
        hz = low_hz + k * step_hz
        turn = 2.0 * math.cos(2.0 * math.pi * hz / fps)
        a = b = 0.0
        for v in centered:
            a, b = v + turn * a - b, a
        p = max(0.0, a * a + b * b - turn * a * b)
        if p > best_p:
            best_p = p
            best_hz = hz
    depth = 2.0 * math.sqrt(best_p) / (mean * wsum)
    return min(depth, 2.0), best_hz


# ---------------------------------------------------------------------------
# Estimator 1: Broadband Envelope Autocorrelation (baseline matching acoustic.py)
# ---------------------------------------------------------------------------

def estimate_envelope_autocorr(x):
    """Baseline 1: broadband envelope autocorrelation matching acoustic.py for quiet_breathing.

    Uses acoustic._steady, acoustic._pitch (via _basic_voice_and_pauses), and acoustic._repeat
    identically to acoustic.describe(x, 'quiet_breathing'), while short-circuiting on
    voice_present before acoustic._cycles (which is unused in quiet_breathing).
    """
    bad = _sanity_check(x)
    if bad:
        return {}, bad

    steady = acoustic._steady(x)
    voiced_frac, unvoiced_frac, pause_count, pause_med = _basic_voice_and_pauses(steady)
    if voiced_frac > 0.01:
        return {}, ("voice_present",)

    energy = acoustic._energy(steady)
    step = acoustic.STEP
    loud = [math.sqrt(max(energy[i + step] - energy[i], 0.0) / step)
            for i in range(0, len(steady) - step + 1, step)]
    coarse = [math.fsum(loud[i:i + 25]) / 25 for i in range(0, len(loud) - 24, 25)]
    slow, regular = acoustic._repeat(coarse, 4.0, acoustic.SLOW_PER_MIN[0] / 60, acoustic.SLOW_PER_MIN[1] / 60)
    out = dict(
        unvoiced_fraction=unvoiced_frac,
        pause_count=pause_count,
        pause_median_s=pause_med,
        slow_cycles_per_min=slow and slow * 60.0,
        slow_regularity=regular,
    )
    reasons = ("no_slow_cycle",) if out["slow_cycles_per_min"] is None else ()
    return out, reasons


# ---------------------------------------------------------------------------
# Estimator 2: Bandpass-RMS Peak Detector (300-2500 Hz)
# ---------------------------------------------------------------------------

def estimate_bandpass_rms_peaks(x):
    """Baseline 2: 300-2500 Hz bandpass-RMS adaptive peak detector with basic voice veto."""
    bad = _sanity_check(x)
    if bad:
        return {}, bad

    steady = acoustic._steady(x)
    voiced_frac, unvoiced_frac, pause_count, pause_med = _basic_voice_and_pauses(steady)
    if voiced_frac > 0.01:
        return {}, ("voice_present",)

    # 300-2500 Hz Butterworth bandpass
    bp = _butter_lowpass(_butter_highpass(steady, 300.0), 2500.0)
    hop = 160       # 20 ms hop (50 Hz envelope)
    fps = RATE / hop
    env = []
    for i in range(0, len(bp) - hop + 1, hop):
        seg = bp[i:i + hop]
        env.append(math.sqrt(math.fsum(v * v for v in seg) / hop))

    # ~260 ms moving average (radius 6 frames -> 13-frame window = 260 ms)
    sm = _smooth_box(env, 6)
    floor = acoustic.percentile(sm, 0.20)
    hi = acoustic.percentile(sm, 0.95)
    base = dict(
        unvoiced_fraction=unvoiced_frac,
        pause_count=pause_count,
        pause_median_s=pause_med,
        slow_cycles_per_min=None,
        slow_regularity=None,
    )
    if hi <= 1e-6 or (hi - floor) / hi < 0.28 or hi / max(floor, 1e-12) < 1.38:
        return base, ("no_slow_cycle",)

    thresh = floor + 0.30 * (hi - floor)
    min_prom = 0.15 * (hi - floor)
    min_dist = int(round(0.95 * fps))   # 0.95 s minimum peak separation

    # Detect local peaks above threshold with prominence & greedy refractory spacing
    raw_peaks = []
    n_sm = len(sm)
    for i in range(2, n_sm - 2):
        v = sm[i]
        if v >= thresh and v >= sm[i - 1] and v >= sm[i + 1] and v > sm[i - 2] and v >= sm[i + 2]:
            left_min = min(sm[max(0, i - min_dist):i])
            right_min = min(sm[i + 1:min(n_sm, i + min_dist + 1)])
            if v - max(left_min, right_min) >= min_prom:
                raw_peaks.append((i, v))

    # Greedy refractory pruning (keep taller peak when two are closer than min_dist)
    peaks = []
    for idx, val in raw_peaks:
        if peaks and idx - peaks[-1][0] < min_dist:
            if val > peaks[-1][1]:
                peaks[-1] = (idx, val)
        else:
            peaks.append((idx, val))

    if len(peaks) < 4:
        return base, ("no_slow_cycle",)

    # Simple amplitude-alternation inhale/exhale pairing
    times = [idx / fps for idx, _ in peaks]
    amps = [val - floor for _, val in peaks]
    if len(peaks) >= 6:
        diffs = [amps[i + 1] - amps[i] for i in range(len(amps) - 1)]
        flips = sum(1 for a, b in zip(diffs, diffs[1:]) if a * b < 0)
        alt_frac = flips / max(1, len(diffs) - 1)
        even_med = acoustic.percentile(amps[0::2], 0.5)
        odd_med = acoustic.percentile(amps[1::2], 0.5)
        ratio = max(even_med, odd_med) / max(min(even_med, odd_med), 1e-12)
        if alt_frac >= 0.65 and ratio >= 1.35:
            offset = 0 if even_med >= odd_med else 1
            times = times[offset::2]

    if len(times) < 4 or (times[-1] - times[0]) < 15.0:
        return base, ("no_slow_cycle",)

    ibis = [times[i + 1] - times[i] for i in range(len(times) - 1)]
    valid = [d for d in ibis if 1.5 <= d <= 15.0]
    if len(valid) < 3:
        return base, ("no_slow_cycle",)

    med_ibi = acoustic.percentile(valid, 0.5)
    clean = [d for d in valid if 0.45 * med_ibi <= d <= 1.75 * med_ibi]
    if len(clean) < 3:
        return base, ("no_slow_cycle",)

    if len(clean) >= 0.8 * len(ibis):
        rate = 60.0 * (len(times) - 1) / (times[-1] - times[0])
    else:
        rate = 60.0 / (math.fsum(clean) / len(clean))

    local_diffs = [abs(a - b) / max(a, b) for a, b in zip(clean, clean[1:])]
    local_cv = acoustic.percentile(local_diffs, 0.5) if local_diffs else 0.5
    reg = max(0.0, min(1.0, (1.0 - 1.5 * local_cv) * min(1.0, (hi - floor) / hi)))
    if not (4.0 <= rate <= 40.0) or reg < 0.25:
        return base, ("no_slow_cycle",)

    base["slow_cycles_per_min"] = rate
    base["slow_regularity"] = reg
    return base, ()


# ---------------------------------------------------------------------------
# Estimator 3: Spectral-Flux Inhalation/Exhalation Detector with Speech-Band /
#              Pitch-Periodicity & Transient-Click Veto
# ---------------------------------------------------------------------------

def _alternation_score(seq):
    """Return (sign_flip_fraction, even_median, odd_median) for a sequence of phase features."""
    if len(seq) < 4:
        return 0.0, 0.0, 0.0
    diffs = [seq[i + 1] - seq[i] for i in range(len(seq) - 1)]
    flips = sum(1 for a, b in zip(diffs, diffs[1:]) if a * b < 0)
    alt = flips / max(1, len(diffs) - 1)
    even_med = acoustic.percentile(seq[0::2], 0.5)
    odd_med = acoustic.percentile(seq[1::2], 0.5)
    return alt, even_med, odd_med


def estimate_spectral_flux_veto(x):
    """Candidate: noise-floor-subtracted spectral-flux inhale/exhale detector with vetoes."""
    bad = _sanity_check(x)
    if bad:
        return {}, bad

    steady = acoustic._steady(x)
    n_frames = (len(steady) - _FFT_N) // _FFT_HOP + 1

    # 1. STFT magnitude spectra + frame RMS & crest factor
    mags = []
    rms = []
    crest = []
    e_speech = []
    harm_peakiness = []

    for f in range(n_frames):
        s = f * _FFT_HOP
        seg = steady[s:s + _FFT_N]
        f_rms = math.sqrt(math.fsum(v * v for v in seg) / _FFT_N)
        f_peak = max(abs(v) for v in seg)
        rms.append(f_rms)
        crest.append(f_peak / f_rms if f_rms > 1e-12 else 0.0)

        mag = _fft_mag_256(seg)
        mags.append(mag)
        sp_e = math.sqrt(math.fsum(mag[k] * mag[k] for k in _SPEECH_BINS) / len(_SPEECH_BINS))
        e_speech.append(sp_e)

        # Spectral flatness / harmonic peakedness in 156-2500 Hz (low flatness -> tonal harmonics)
        h_vals = [mag[k] + 1e-12 for k in _HARM_BINS]
        arith = math.fsum(h_vals) / len(h_vals)
        geom = math.exp(math.fsum(math.log(v) for v in h_vals) / len(h_vals))
        flatness = geom / arith if arith > 1e-12 else 1.0
        harm_peakiness.append(1.0 - flatness)

    # 2. Stationary per-bin spectral floor (20th percentile across the 60 s window)
    floor_mag = [0.0] * (_FFT_N // 2 + 1)
    for k in _BREATH_BINS:
        floor_mag[k] = acoustic.percentile([mags[f][k] for f in range(n_frames)], 0.20)
    floor_rms_band = math.sqrt(math.fsum(floor_mag[k] ** 2 for k in _BREATH_BINS) / len(_BREATH_BINS))

    # 3. Speech-band & pitch-periodicity veto
    # Check frame-level pitch autocorrelation on active non-stationary frames
    rms_p95 = acoustic.percentile(rms, 0.95)
    rms_p20 = acoustic.percentile(rms, 0.20)
    quiet_rms = acoustic.SOUND * rms_p95
    # Also check pitch on frames rising above stationary floor (avoids rejecting fan+breath on fan hum)
    voiced_frames = 0
    voiced_nonstat = 0
    voiced_quiet_floor = 0
    quiet_floor_checked = 0
    sounding_frames = 0
    active_harm_scores = []

    for f in range(n_frames):
        if rms[f] <= quiet_rms:
            continue
        sounding_frames += 1
        s = min(len(steady) - acoustic.FRAME, f * _FFT_HOP)
        strength, _ = acoustic._pitch(steady[s:s + acoustic.FRAME])
        is_floor_frame = rms[f] <= 1.25 * rms_p20
        if is_floor_frame:
            quiet_floor_checked += 1
            if strength >= 0.48:
                voiced_quiet_floor += 1
        if strength >= 0.48:
            voiced_frames += 1
            if not is_floor_frame:
                voiced_nonstat += 1
        if not is_floor_frame:
            active_harm_scores.append(harm_peakiness[f])

    voiced_frac = voiced_frames / n_frames
    nonstat_voiced_frac = voiced_nonstat / n_frames
    floor_is_tonal = quiet_floor_checked >= 50 and (voiced_quiet_floor / quiet_floor_checked) > 0.35

    # Reject if genuine voiced speech is present (intermittent or sustained multi-harmonic voicing)
    # Note: stationary low-level fan tones would trigger floor_is_tonal while lacking rich harmonic speech
    if (not floor_is_tonal and voiced_frac > 0.012) or (floor_is_tonal and nonstat_voiced_frac > 0.025):
        return {}, ("voice_present",)

    # Syllabic-rate modulation veto (3.0-7.5 Hz on speech-band excess energy)
    sp_floor = acoustic.percentile(e_speech, 0.20)
    sp_excess = [max(0.0, v - sp_floor) for v in e_speech]
    impulsive_flags = [crest[f] > 4.5 for f in range(n_frames)]
    # Exclude impulsive clicks from syllabic-modulation check so clicks are handled by transient veto
    sp_clean = [0.0 if impulsive_flags[f] else sp_excess[f] for f in range(n_frames)]
    syl_depth, _ = _goertzel_depth(sp_clean, _FFT_FPS, 3.0, 7.5, 0.25)
    slow_sp_depth, _ = _goertzel_depth(sp_clean, _FFT_FPS, 0.13, 0.50, 0.02)
    # Spontaneous speech (and fast whispered speech) exhibits strong 3-7.5 Hz syllabic modulation
    if syl_depth >= 0.28 and syl_depth >= 0.55 * max(slow_sp_depth, 0.10):
        # Verify active frames are non-impulsive sustained sound (not steady noise)
        sp_p90 = acoustic.percentile(sp_clean, 0.90)
        if sp_p90 > 0.25 * max(sp_floor, 1e-9):
            return {}, ("voice_present",)

    # 4. Excess breath-band spectrum, positive half-wave spectral flux, and spectral centroid
    # Subtract 1.15 * stationary floor per bin, then smooth temporally [0.25, 0.5, 0.25]
    raw_ex = [[max(0.0, mags[f][k] - 1.15 * floor_mag[k]) for k in _BREATH_BINS] for f in range(n_frames)]
    n_bb = len(_BREATH_BINS)
    sm_ex = []
    for f in range(n_frames):
        fm = max(0, f - 1)
        fp = min(n_frames - 1, f + 1)
        row_m, row_0, row_p = raw_ex[fm], raw_ex[f], raw_ex[fp]
        sm_ex.append([0.25 * row_m[j] + 0.50 * row_0[j] + 0.25 * row_p[j] for j in range(n_bb)])

    eb = [0.0] * n_frames
    flux = [0.0] * n_frames
    centroid = [1200.0] * n_frames
    bb_freqs = [_BIN_HZ[k] for k in _BREATH_BINS]

    for f in range(n_frames):
        row = sm_ex[f]
        p_sum = 0.0
        f_sum = 0.0
        for j in range(n_bb):
            v = row[j]
            p = v * v
            p_sum += p
            f_sum += bb_freqs[j] * p
        eb[f] = math.sqrt(p_sum / n_bb)
        if p_sum > 1e-18:
            centroid[f] = f_sum / p_sum
        if f > 0:
            prev = sm_ex[f - 1]
            fl = 0.0
            for j in range(n_bb):
                d = row[j] - prev[j]
                if d > 0.0:
                    fl += d
            flux[f] = fl / n_bb

    # Standard pause/unvoiced descriptors for contract.py
    pauses = [(b - a) / _FFT_FPS for a, b in acoustic._runs(v <= quiet_rms for v in rms)
              if a > 0 and b < n_frames and (b - a) / _FFT_FPS >= acoustic.PAUSE_S]
    unvoiced_frac = max(0.0, (sounding_frames - voiced_frames) / n_frames)
    base = dict(
        unvoiced_fraction=unvoiced_frac,
        pause_count=len(pauses),
        pause_median_s=acoustic.percentile(pauses, 0.5) if pauses else None,
        slow_cycles_per_min=None,
        slow_regularity=None,
    )

    # 5. Impulsive transient / keyboard-click veto & despiking
    eb_raw_p90 = acoustic.percentile(eb, 0.90)
    eb_raw_p20 = acoustic.percentile(eb, 0.20)
    active_thr = eb_raw_p20 + 0.25 * (eb_raw_p90 - eb_raw_p20)
    # Count impulsive frames (or frames immediately adjacent to a crest>4.5 impulse)
    near_impulse = [
        impulsive_flags[f]
        or (f > 0 and impulsive_flags[f - 1])
        or (f + 1 < n_frames and impulsive_flags[f + 1])
        for f in range(n_frames)
    ]
    active_indices = [f for f in range(n_frames) if eb[f] > active_thr]
    if active_indices:
        imp_active_frac = sum(1 for f in active_indices if near_impulse[f]) / len(active_indices)
        med_active_crest = acoustic.percentile([crest[f] for f in active_indices], 0.5)
    else:
        imp_active_frac = 0.0
        med_active_crest = 0.0

    # If active events are dominated by impulsive clicks, abstain cleanly
    if imp_active_frac >= 0.35 or med_active_crest >= 4.4:
        return base, ("no_slow_cycle",)

    # Despike isolated background clicks from eb and flux
    eb_despiked = list(eb)
    flux_despiked = list(flux)
    for f in range(n_frames):
        if near_impulse[f]:
            left = eb[f - 2] if f >= 2 and not near_impulse[f - 2] else eb_raw_p20
            right = eb[f + 2] if f + 2 < n_frames and not near_impulse[f + 2] else eb_raw_p20
            eb_despiked[f] = min(left, right)
            flux_despiked[f] = 0.0

    # Smooth despiked excess energy (~250 ms) and spectral flux (~150 ms)
    eb_sm = _smooth_box(eb_despiked, 2)
    flux_sm = _smooth_box(flux_despiked, 1)

    # 6. Stationary noise / fan-HVAC abstention gate
    eb_lo = acoustic.percentile(eb_sm, 0.15)
    eb_hi = acoustic.percentile(eb_sm, 0.92)
    eb_span = eb_hi - eb_lo
    mod_depth = eb_span / max(eb_hi, 1e-12)
    floor_ratio = eb_span / max(floor_rms_band, 1e-12)

    if eb_hi < 1e-4 or mod_depth < 0.36 or floor_ratio < 0.28:
        return base, ("no_slow_cycle",)

    # 7. Hysteresis segmentation of sustained breath phases anchored by positive spectral flux
    thr_on = eb_lo + 0.28 * eb_span
    thr_off = eb_lo + 0.16 * eb_span
    active = [False] * n_frames
    on = False
    for f in range(n_frames):
        if not on and eb_sm[f] >= thr_on:
            on = True
        elif on and eb_sm[f] < thr_off:
            on = False
        active[f] = on

    # Merge tiny dips <= 2 frames (100 ms) inside a single breath phase
    runs = acoustic._runs(active)
    merged = []
    for a, b in runs:
        if merged and a - merged[-1][1] <= 2:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))

    phases = []
    for a, b in merged:
        dur = (b - a) / _FFT_FPS
        if dur < 0.20 or dur > 4.5:
            continue
        # Peak excess energy inside phase
        peak_f = max(range(a, b), key=lambda i: eb_sm[i])
        peak_amp = eb_sm[peak_f] - eb_lo
        # Anchor onset at rising positive spectral-flux peak (resists RT60 tail smearing)
        fl_lo = max(0, a - 2)
        fl_hi = min(n_frames - 1, max(a + 1, peak_f))
        onset_f = max(range(fl_lo, fl_hi + 1), key=lambda i: flux_sm[i])
        # Weighted spectral centroid across the core of the phase
        w_sum = math.fsum(eb_despiked[i] ** 2 for i in range(a, b))
        cent = (math.fsum(centroid[i] * (eb_despiked[i] ** 2) for i in range(a, b)) / w_sum
                if w_sum > 1e-18 else 1200.0)
        phases.append(dict(onset_s=onset_f / _FFT_FPS, dur=dur, amp=peak_amp, centroid=cent))

    if len(phases) < 4:
        return base, ("no_slow_cycle",)

    # 8. Inhalation / Exhalation cycle pairing via alternating amplitude, IOI, centroid, or duration
    onsets = [p["onset_s"] for p in phases]
    unpaired_span = onsets[-1] - onsets[0]
    unpaired_rate = 60.0 * (len(onsets) - 1) / unpaired_span if unpaired_span > 0 else 0.0

    paired_onsets = onsets
    if len(phases) >= 6 and unpaired_rate >= 13.5:
        amps = [p["amp"] for p in phases]
        durs = [p["dur"] for p in phases]
        cents = [p["centroid"] for p in phases]
        iois = [onsets[i + 1] - onsets[i] for i in range(len(onsets) - 1)]

        alt_amp, ea, oa = _alternation_score(amps)
        amp_ratio = max(ea, oa) / max(min(ea, oa), 1e-12)
        cue_amp = alt_amp >= 0.68 and amp_ratio >= 1.24

        alt_ioi, ei, oi = _alternation_score(iois)
        ioi_ratio = max(ei, oi) / max(min(ei, oi), 1e-12)
        cue_ioi = alt_ioi >= 0.68 and ioi_ratio >= 1.22

        alt_cent, ec, oc = _alternation_score(cents)
        cent_diff = abs(ec - oc)
        cue_cent = alt_cent >= 0.68 and cent_diff >= 75.0

        alt_dur, ed, od = _alternation_score(durs)
        dur_ratio = max(ed, od) / max(min(ed, od), 1e-12)
        cue_dur = alt_dur >= 0.68 and dur_ratio >= 1.22

        if cue_amp or cue_ioi or cue_cent or cue_dur:
            # Choose parity (0 or 1) that anchors consistently on inhale (or shorter intra-breath gap)
            if cue_ioi:
                # Shorter IOI is inhale->exhale; start at the phase preceding the shorter IOI
                offset = 0 if ei <= oi else 1
            elif cue_amp:
                offset = 0 if ea >= oa else 1
            elif cue_cent:
                offset = 0 if ec >= oc else 1
            else:
                offset = 0 if ed <= od else 1
            candidate = onsets[offset::2]
            if len(candidate) >= 4:
                paired_onsets = candidate

    # 9. Rate, regularity, and final validity gate
    if len(paired_onsets) < 4 or (paired_onsets[-1] - paired_onsets[0]) < 20.0:
        return base, ("no_slow_cycle",)

    ibis = [paired_onsets[i + 1] - paired_onsets[i] for i in range(len(paired_onsets) - 1)]
    valid_ibis = [d for d in ibis if 1.5 <= d <= 15.0]
    if len(valid_ibis) < 3:
        return base, ("no_slow_cycle",)

    med_ibi = acoustic.percentile(valid_ibis, 0.5)
    clean_ibis = [d for d in valid_ibis if 0.45 * med_ibi <= d <= 1.75 * med_ibi]
    if len(clean_ibis) < 3:
        return base, ("no_slow_cycle",)

    if len(clean_ibis) >= 0.80 * len(ibis):
        rate = 60.0 * (len(paired_onsets) - 1) / (paired_onsets[-1] - paired_onsets[0])
    else:
        rate = 60.0 / (math.fsum(clean_ibis) / len(clean_ibis))

    local_diffs = [abs(a - b) / max(a, b) for a, b in zip(clean_ibis, clean_ibis[1:])]
    local_cv = acoustic.percentile(local_diffs, 0.5) if local_diffs else 0.5
    reg = max(0.0, min(1.0, (1.0 - 1.5 * local_cv) * min(1.0, mod_depth / 0.55)))

    if not (4.0 <= rate <= 40.0) or reg < 0.30:
        return base, ("no_slow_cycle",)

    base["slow_cycles_per_min"] = rate
    base["slow_regularity"] = reg
    return base, ()


ESTIMATORS = {
    "envelope_autocorr": estimate_envelope_autocorr,
    "bandpass_rms_peaks": estimate_bandpass_rms_peaks,
    "spectral_flux_veto": estimate_spectral_flux_veto,
}


def summarize(x, estimator_name="spectral_flux_veto"):
    """Run an estimator and strictly export & verify its summary through contract.py.

    Returns (payload_bytes, parsed_payload).
    """
    described = ESTIMATORS[estimator_name](x)
    payload_bytes = contract.export(described, "quiet_breathing")
    parsed = contract.check(payload_bytes)
    return payload_bytes, parsed
