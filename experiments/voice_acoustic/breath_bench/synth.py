"""Pure-stdlib synthetic acoustic bench waveform generators (8 kHz mono, 60 s windows).

Every waveform is synthetically generated from deterministic seeds. Nothing here reads
audio files, records people, downloads assets, or uses ASR/transcripts.
"""
from array import array
import math
import random

from experiments.voice_acoustic import waves

RATE = waves.RATE       # 8000 Hz
WINDOW_S = 60
N_SAMPLES = RATE * WINDOW_S
VOWEL_O = ((500, 70), (900, 90), (2500, 140))
_GRAIN_CACHE = {}


def _voice_fast(pitch, seconds, formants, jitter=0.0, shimmer=0.0, seed=0, level=0.2):
    """Bit-identical to waves.voice with cached formant grains for low-CPU synthesis."""
    grains = _GRAIN_CACHE.get(formants)
    if grains is None:
        grains = waves._grains(formants)
        _GRAIN_CACHE[formants] = grains
    rng = random.Random(seed)
    at = pitch if callable(pitch) else lambda t: pitch
    out = [0.0] * int(seconds * RATE)
    t = 0.002
    phases = waves._PHASES
    while t < seconds - 0.001:
        period = (1.0 + jitter * rng.uniform(-1.0, 1.0)) / at(t)
        size = 1.0 + shimmer * rng.uniform(-1.0, 1.0)
        place = int(round(t * RATE * phases))
        start = place // phases
        grain = grains[place % phases]
        end = min(len(out), start + len(grain))
        scale = size * level
        for idx, g in enumerate(grain[:end - start]):
            out[start + idx] += scale * g
        t += period
    return out


def _rms(x):
    if not x:
        return 0.0
    return math.sqrt(math.fsum(v * v for v in x) / len(x))


def _scale_to_rms(x, target_rms):
    cur = _rms(x)
    if cur <= 1e-12:
        return [0.0] * len(x)
    g = target_rms / cur
    return [v * g for v in x]


def _biquad(x, b0, b1, b2, a1, a2):
    """Direct Form II Transposed biquad filter."""
    out = array("d", [0.0]) * len(x)
    s1 = 0.0
    s2 = 0.0
    for i, v in enumerate(x):
        y = b0 * v + s1
        s1 = b1 * v - a1 * y + s2
        s2 = b2 * v - a2 * y
        out[i] = y
    return list(out)


def highpass(x, cutoff_hz):
    """2nd-order Butterworth high-pass filter (e.g. microphone roll-off 80-200 Hz)."""
    w0 = 2.0 * math.pi * cutoff_hz / RATE
    c = math.cos(w0)
    alpha = math.sin(w0) / math.sqrt(2.0)
    a0 = 1.0 + alpha
    b0 = ((1.0 + c) * 0.5) / a0
    b1 = -(1.0 + c) / a0
    b2 = b0
    a1 = (-2.0 * c) / a0
    a2 = (1.0 - alpha) / a0
    return _biquad(x, b0, b1, b2, a1, a2)


def lowpass(x, cutoff_hz):
    """2nd-order Butterworth low-pass filter."""
    w0 = 2.0 * math.pi * cutoff_hz / RATE
    c = math.cos(w0)
    alpha = math.sin(w0) / math.sqrt(2.0)
    a0 = 1.0 + alpha
    b0 = ((1.0 - c) * 0.5) / a0
    b1 = (1.0 - c) / a0
    b2 = b0
    a1 = (-2.0 * c) / a0
    a2 = (1.0 - alpha) / a0
    return _biquad(x, b0, b1, b2, a1, a2)


def bandpass(x, center_hz, q=1.0):
    """2nd-order constant-0dB-peak bandpass resonator."""
    w0 = 2.0 * math.pi * center_hz / RATE
    c = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = alpha / a0
    b1 = 0.0
    b2 = -alpha / a0
    a1 = (-2.0 * c) / a0
    a2 = (1.0 - alpha) / a0
    return _biquad(x, b0, b1, b2, a1, a2)


def reverb(x, rt60_s, wet=0.35):
    """Room reverberation via early reflections + 4 parallel Schroeder feedback combs.

    Parameters
    ----------
    rt60_s : float
        Reverberation time (-60 dB decay) in seconds (typically 0.2 to 0.6 s).
    wet : float
        Reverberant energy blend (0.0 = dry, 0.3-0.5 = realistic 30-60 cm desk mic).
    """
    if rt60_s <= 0.0 or wet <= 0.0:
        return list(x)
    n = len(x)
    # Four mutually prime comb delays (26.4, 32.1, 36.6, 42.1 ms at 8 kHz)
    d0, d1, d2, d3 = 211, 257, 293, 337
    g0 = 10.0 ** (-3.0 * (d0 / RATE) / rt60_s)
    g1 = 10.0 ** (-3.0 * (d1 / RATE) / rt60_s)
    g2 = 10.0 ** (-3.0 * (d2 / RATE) / rt60_s)
    g3 = 10.0 ** (-3.0 * (d3 / RATE) / rt60_s)
    b0 = [0.0] * d0
    b1 = [0.0] * d1
    b2 = [0.0] * d2
    b3 = [0.0] * d3
    i0 = i1 = i2 = i3 = 0
    # Early reflection taps at 11 ms (88) and 19 ms (152)
    e1_d, e2_d = 88, 152
    dry = 1.0 - 0.5 * wet
    wet_norm = wet * 0.35
    out = array("d", [0.0]) * n
    for i in range(n):
        v = x[i]
        y0 = b0[i0]
        b0[i0] = v + g0 * y0
        i0 += 1
        if i0 == d0:
            i0 = 0

        y1 = b1[i1]
        b1[i1] = v + g1 * y1
        i1 += 1
        if i1 == d1:
            i1 = 0

        y2 = b2[i2]
        b2[i2] = v + g2 * y2
        i2 += 1
        if i2 == d2:
            i2 = 0

        y3 = b3[i3]
        b3[i3] = v + g3 * y3
        i3 += 1
        if i3 == d3:
            i3 = 0

        early = (0.22 * x[i - e1_d] if i >= e1_d else 0.0) + (0.14 * x[i - e2_d] if i >= e2_d else 0.0)
        out[i] = dry * v + wet * early + wet_norm * (y0 + y1 + y2 + y3)
    return list(out)


def _pink_noise(n, seed):
    """Fast 1/f-like colored aerodynamic noise using Paul Kellet's 3-pole approximation."""
    rng = random.Random(seed)
    out = array("d", [0.0]) * n
    b0 = b1 = b2 = 0.0
    for i in range(n):
        w = rng.gauss(0.0, 1.0)
        b0 = 0.99765 * b0 + w * 0.0990460
        b1 = 0.96300 * b1 + w * 0.2965164
        b2 = 0.57000 * b2 + w * 1.0526913
        out[i] = b0 + b1 + b2 + w * 0.1848
    return list(out)


def fan_hvac_noise(seconds=WINDOW_S, kind="both", level=0.05, drift=0.04, seed=0):
    """Laptop fan and/or HVAC colored noise with realistic narrowband tonal hums.

    kind: "fan" (1/f + 180/360 Hz blade tones), "hvac" (low-pass rumble + 60/120 Hz hum),
          or "both" (combined desk environment).
    """
    n = int(seconds * RATE)
    rng = random.Random(seed)
    pink = _scale_to_rms(_pink_noise(n, seed + 11), 1.0)
    out = array("d", [0.0]) * n

    if kind in ("fan", "both"):
        # Laptop fan: pink aerodynamic flow + broadband exit turbulence hiss + weak blade tones
        fan_pink = _scale_to_rms(highpass(pink, 120.0), 1.0)
        fan_hiss = _scale_to_rms(highpass([rng.gauss(0.0, 1.0) for _ in range(n)], 500.0), 1.0)
        f1 = rng.uniform(165.0, 210.0)
        f2 = 2.0 * f1
        p1, p2 = rng.uniform(0.0, 2.0 * math.pi), rng.uniform(0.0, 2.0 * math.pi)
        w1, w2 = 2.0 * math.pi * f1 / RATE, 2.0 * math.pi * f2 / RATE
        weight = 1.0 if kind == "fan" else 0.75
        for i in range(n):
            tone = 0.18 * math.sin(w1 * i + p1) + 0.10 * math.sin(w2 * i + p2)
            out[i] += weight * (0.65 * fan_pink[i] + 0.75 * fan_hiss[i] + tone)

    if kind in ("hvac", "both"):
        # HVAC: low-frequency duct rumble (<260 Hz) + 60/120 Hz blower hum (-9 dB)
        rumble = _scale_to_rms(lowpass(_pink_noise(n, seed + 29), 260.0), 1.0)
        p1, p2 = rng.uniform(0.0, 2.0 * math.pi), rng.uniform(0.0, 2.0 * math.pi)
        w1, w2 = 2.0 * math.pi * 60.0 / RATE, 2.0 * math.pi * 120.0 / RATE
        weight = 1.0 if kind == "hvac" else 0.70
        for i in range(n):
            hum = 0.25 * math.sin(w1 * i + p1) + 0.16 * math.sin(w2 * i + p2)
            out[i] += weight * (rumble[i] + hum)

    if drift > 0.0:
        # Very slow non-breathing thermal drift (~0.025 Hz = 1.5 cycles/min, outside 4-40 bpm)
        wd = 2.0 * math.pi * rng.uniform(0.015, 0.035) / RATE
        pd = rng.uniform(0.0, 2.0 * math.pi)
        for i in range(n):
            out[i] *= 1.0 + drift * math.sin(wd * i + pd)

    return _scale_to_rms(list(out), level)


def mix_at_snr(signal, noise, snr_db):
    """Mix `signal` and `noise` at exact full-window RMS SNR in dB."""
    sig_rms = _rms(signal)
    if sig_rms <= 1e-12:
        return list(noise)
    target_noise_rms = sig_rms * (10.0 ** (-snr_db / 20.0))
    scaled_noise = _scale_to_rms(noise, target_noise_rms)
    return [a + b for a, b in zip(signal, scaled_noise)]


def quiet_breath(
    rate_bpm=14.0,
    mode="nasal",
    ie_ratio=1.6,
    exhale_gain=0.45,
    seconds=WINDOW_S,
    level=0.05,
    rate_jitter=0.025,
    symmetric_spectrum=False,
    rate_end_bpm=None,
    seed=0,
):
    """Synthesize quiet nasal or mouth breathing turbulence with exact onset timestamps.

    Parameters
    ----------
    rate_bpm : float
        Starting (or steady) breathing rate in breaths/min (8-24 bpm).
    mode : str
        "nasal" (turbulence centered ~1450 Hz) or "mouth" (centered ~950 Hz).
    ie_ratio : float
        Exhalation-to-inhalation duration ratio (e.g. 1.0, 1.5, 2.0, 2.5).
    exhale_gain : float
        Amplitude of exhalation relative to inhalation (e.g. 0.25 to 1.0).
    symmetric_spectrum : bool
        If True, inhale and exhale use the identical turbulence spectrum (used for 1:1 trap).
    rate_end_bpm : float or None
        If provided, linearly interpolates instantaneous breathing rate from `rate_bpm`
        at t=0 to `rate_end_bpm` at t=seconds (changing-rate test).

    Returns
    -------
    samples : list[float]
        60 s waveform at 8 kHz.
    truth : dict
        Ground-truth metadata including `true_bpm` via `60 * (N - 1) / (last - first)`.
    """
    n = int(seconds * RATE)
    rng = random.Random(seed)

    # Generate shaped broadband airflow noise beds for inhalation and exhalation
    white_in = [rng.gauss(0.0, 1.0) for _ in range(n)]
    white_ex = [rng.gauss(0.0, 1.0) for _ in range(n)]
    if mode == "nasal":
        fc_in = 1550.0
        fc_ex = 1550.0 if symmetric_spectrum else 1200.0
        q_in, q_ex = 1.0, 0.95
    else:
        fc_in = 1050.0
        fc_ex = 1050.0 if symmetric_spectrum else 780.0
        q_in, q_ex = 0.85, 0.85

    bed_in = _scale_to_rms(bandpass(white_in, fc_in, q_in), 1.0)
    bed_ex = _scale_to_rms(bandpass(white_ex, fc_ex, q_ex), 1.0)

    env_in = array("d", [0.0]) * n
    env_ex = array("d", [0.0]) * n
    onsets_s = []

    # Start slightly into window so initial onset is cleanly inside [0.2, 1.0] s
    t_s = rng.uniform(0.25, 0.75)
    while t_s < seconds - 0.5:
        frac = min(1.0, max(0.0, t_s / seconds))
        inst_bpm = rate_bpm if rate_end_bpm is None else rate_bpm + frac * (rate_end_bpm - rate_bpm)
        cycle_s = (60.0 / inst_bpm) * (1.0 + rng.uniform(-rate_jitter, rate_jitter))

        # Partition cycle into inhale + intra-pause + exhale + end-expiratory pause
        if symmetric_spectrum and abs(ie_ratio - 1.0) < 1e-6:
            # Strict 1:1 symmetry trap: equal duration, equal gap, equal spectrum
            in_dur = 0.35 * cycle_s
            gap1 = 0.15 * cycle_s
            ex_dur = 0.35 * cycle_s
        else:
            active_share = 0.72
            in_dur = active_share * cycle_s / (1.0 + ie_ratio)
            ex_dur = active_share * cycle_s * ie_ratio / (1.0 + ie_ratio)
            # Short end-inspiratory pause, longer end-expiratory pause
            gap1 = 0.08 * cycle_s

        in_start = int(round(t_s * RATE))
        in_len = max(1, int(round(in_dur * RATE)))
        if in_start + int(0.4 * in_len) >= n:
            break

        onsets_s.append(t_s)
        in_amp = 1.0 + rng.uniform(-0.06, 0.06)
        in_end = min(n, in_start + in_len)
        for k in range(in_start, in_end):
            p = (k - in_start) / in_len
            # Smooth raised airflow burst (slightly faster attack than decay)
            env_in[k] = in_amp * (math.sin(math.pi * p) ** 1.15)

        ex_start = int(round((t_s + in_dur + gap1) * RATE))
        ex_len = max(1, int(round(ex_dur * RATE)))
        ex_end = min(n, ex_start + ex_len)
        if exhale_gain > 0.0 and ex_start < n:
            ex_amp = exhale_gain * (1.0 + rng.uniform(-0.06, 0.06))
            for k in range(ex_start, ex_end):
                p = (k - ex_start) / ex_len
                env_ex[k] = ex_amp * (math.sin(math.pi * p) ** 1.25)

        t_s += cycle_s

    x = [env_in[i] * bed_in[i] + env_ex[i] * bed_ex[i] for i in range(n)]
    x = _scale_to_rms(x, level)

    if len(onsets_s) >= 2:
        true_bpm = 60.0 * (len(onsets_s) - 1) / (onsets_s[-1] - onsets_s[0])
    else:
        true_bpm = float(rate_bpm)

    truth = dict(
        true_bpm=round(true_bpm, 3),
        breath_count=len(onsets_s),
        mode=mode,
        ie_ratio=ie_ratio,
        exhale_gain=exhale_gain,
        symmetric_spectrum=symmetric_spectrum,
    )
    return x, truth


def typing_clicks(seconds=WINDOW_S, pattern="bursty", level=0.05, floor_level=0.002, seed=0):
    """Synthetic keyboard typing clicks (steady or bursty cadence with breath-like pauses)."""
    n = int(seconds * RATE)
    rng = random.Random(seed)
    out = array("d", [rng.gauss(0.0, floor_level) for _ in range(n)])

    # Generate keystroke timestamps
    t_s = rng.uniform(0.2, 0.8)
    click_times = []
    if pattern == "steady":
        while t_s < seconds - 0.1:
            click_times.append(t_s)
            t_s += rng.uniform(0.11, 0.28)
    else:
        # Bursty typing: 1.0-2.6 s typing bursts separated by 1.6-3.8 s pauses (10-18 bursts/min!)
        burst_period = rng.uniform(3.2, 5.6)
        while t_s < seconds - 0.2:
            burst_end = min(seconds - 0.1, t_s + rng.uniform(0.9, 0.55 * burst_period))
            cur = t_s
            while cur < burst_end:
                click_times.append(cur)
                cur += rng.uniform(0.10, 0.24)
            t_s += burst_period * rng.uniform(0.88, 1.12)

    # Stamp short broadband impulsive mechanical/laptop clicks (10-18 ms, zero vocal pitch)
    click_noise = _scale_to_rms(highpass([rng.gauss(0.0, 1.0) for _ in range(4096)], 800.0), 1.0)
    for tc in click_times:
        start = int(round(tc * RATE))
        dur = rng.randint(80, 144)          # 10-18 ms
        amp = rng.uniform(0.65, 1.35)
        tau_hi = rng.uniform(0.0012, 0.0024)
        tau_thump = rng.uniform(0.0010, 0.0018)
        n_off = rng.randrange(0, len(click_noise) - dur)
        end = min(n, start + dur)
        for k in range(start, end):
            dt = (k - start) / RATE
            imp = (
                0.85 * math.exp(-dt / tau_hi) * click_noise[n_off + (k - start)]
                + 0.35 * math.exp(-dt / tau_thump) * (1.0 if (k - start) < 6 else -0.5)
            )
            out[k] += amp * imp

    return _scale_to_rms(list(out), level)


def spontaneous_speech_decoy(
    pause_cycles_per_min=14.0,
    pitch_hz=145.0,
    breaths_in_pauses=True,
    seconds=WINDOW_S,
    level=0.08,
    seed=0,
):
    """Synthetic spontaneous voiced speech separated by pauses at a breath-like cadence."""
    n = int(seconds * RATE)
    rng = random.Random(seed)
    vowels = (waves.VOWEL_A, waves.VOWEL_I, VOWEL_O)
    out = array("d", [0.0]) * n
    t_s = rng.uniform(0.15, 0.45)
    cycle_s = 60.0 / pause_cycles_per_min
    utterance_idx = 0

    while t_s < seconds - 0.5:
        utt_cycle = cycle_s * rng.uniform(0.85, 1.15)
        pause_dur = rng.uniform(0.40, min(1.25, 0.35 * utt_cycle))
        utt_dur = max(0.8, utt_cycle - pause_dur)
        utt_end = min(seconds - 0.1, t_s + utt_dur)

        # Fill utterance with voiced syllables + occasional short fricatives
        cur = t_s
        while cur < utt_end - 0.12:
            syl_dur = min(rng.uniform(0.14, 0.24), utt_end - cur)
            f0_start = pitch_hz * rng.uniform(0.86, 1.14)
            f0_end = f0_start * rng.uniform(0.88, 1.12)
            vowel = rng.choice(vowels)
            syl = _voice_fast(
                lambda t, a=f0_start, b=f0_end, d=syl_dur: a + (b - a) * (t / max(d, 1e-3)),
                syl_dur,
                formants=vowel,
                jitter=0.008,
                shimmer=0.04,
                seed=seed + int(cur * 100),
                level=0.22,
            )
            start = int(round(cur * RATE))
            m = len(syl)
            fade = min(48, m // 4)
            for k in range(m):
                if start + k >= n:
                    break
                w = 1.0
                if k < fade:
                    w = (k + 1) / fade
                elif k >= m - fade:
                    w = (m - k) / fade
                out[start + k] += w * syl[k]
            cur += syl_dur + rng.uniform(0.03, 0.07)

        # Optionally insert a quiet inhalation sound in half the pauses (Wang 2012)
        if breaths_in_pauses and (utterance_idx % 2 == 0) and pause_dur >= 0.45:
            b_start = int(round((utt_end + 0.08) * RATE))
            b_len = int(round(min(0.35, pause_dur - 0.14) * RATE))
            if b_len > 40 and b_start + b_len < n:
                b_noise = _scale_to_rms(bandpass([rng.gauss(0.0, 1.0) for _ in range(b_len)], 1400.0, 1.0), 0.03)
                for k in range(b_len):
                    out[b_start + k] += b_noise[k] * math.sin(math.pi * k / b_len)

        t_s += utt_cycle
        utterance_idx += 1

    return _scale_to_rms(list(out), level)


def whispered_speech_decoy(
    pause_cycles_per_min=14.0,
    tempo="fast",
    seconds=WINDOW_S,
    level=0.05,
    seed=0,
):
    """Unvoiced whispered speech without vocal-fold periodicity (adversarial probe).

    Formant-filtered broadband noise syllables (zero glottal pulses) grouped into utterances
    separated by breath-like pauses.
    tempo="fast": natural ~4.2 Hz syllable rate; tempo="slow": deliberate ~2.0 Hz whisper.
    """
    n = int(seconds * RATE)
    rng = random.Random(seed)
    # Open-glottis broad formant pairs (F1 >= 600 Hz, Q ~ 2-3.5) + aspiration noise:
    # strictly unvoiced with zero periodicity in the 60-500 Hz glottal pitch band.
    formant_sets = (
        ((750.0, 2.2), (1350.0, 3.0)),
        ((620.0, 2.0), (2300.0, 3.5)),
        ((680.0, 2.2), (1100.0, 2.8)),
    )
    white = [rng.gauss(0.0, 1.0) for _ in range(n)]
    aspiration = _scale_to_rms(highpass([rng.gauss(0.0, 1.0) for _ in range(n)], 1200.0), 1.0)
    beds = []
    for (f1, q1), (f2, q2) in formant_sets:
        b1 = bandpass(white, f1, q1)
        b2 = bandpass(white, f2, q2)
        beds.append(_scale_to_rms([a + 0.7 * b + 0.5 * c for a, b, c in zip(b1, b2, aspiration)], 1.0))

    out = array("d", [0.0]) * n
    cycle_s = 60.0 / pause_cycles_per_min
    t_s = rng.uniform(0.2, 0.5)
    while t_s < seconds - 0.5:
        utt_cycle = cycle_s * rng.uniform(0.88, 1.12)
        pause_dur = rng.uniform(0.45, min(1.2, 0.36 * utt_cycle))
        utt_end = min(seconds - 0.1, t_s + max(0.8, utt_cycle - pause_dur))
        cur = t_s
        while cur < utt_end - 0.15:
            if tempo == "fast":
                syl_dur = min(rng.uniform(0.14, 0.21), utt_end - cur)
                gap = rng.uniform(0.03, 0.06)
            else:
                syl_dur = min(rng.uniform(0.32, 0.45), utt_end - cur)
                gap = rng.uniform(0.08, 0.15)
            bed = rng.choice(beds)
            start = int(round(cur * RATE))
            m = max(1, int(round(syl_dur * RATE)))
            amp = rng.uniform(0.7, 1.25)
            end = min(n, start + m)
            for k in range(start, end):
                p = (k - start) / m
                out[k] += amp * math.sin(math.pi * p) * bed[k]
            cur += syl_dur + gap
        t_s += utt_cycle

    return _scale_to_rms(list(out), level)


def apply_room_chain(x, rt60_s=0.0, hpf_hz=0.0, wet=0.35):
    """Apply room reverberation followed by microphone high-pass roll-off."""
    y = reverb(x, rt60_s, wet=wet) if rt60_s > 0.0 else list(x)
    if hpf_hz > 0.0:
        y = highpass(y, hpf_hz)
    return y
