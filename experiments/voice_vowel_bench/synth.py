"""Pure-stdlib synthetic sustained-vowel (/a:/) vocal-load & adversarial decoy generator.

Generates deterministic 4-second mono float waveforms (8000 Hz) in memory:
- 16 primary speakers (8 female-range, 8 male-range) x 7 sessions:
    3 cal_baseline, 1 eval_baseline_clean, 1 eval_baseline_confounded,
    1 eval_loaded_clean, 1 eval_loaded_confounded
- 4 hyperfunctional-compensator probe speakers x 5 sessions:
    3 cal_baseline, 1 eval_baseline_clean, 1 eval_loaded_hyperfunctional
- 36 adversarial decoys across 5 families (speech, whisper, music, noise, extreme_room_edge)

No audio files, no microphone access, no external dependencies.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from experiments.voice_vowel_bench import extractor

RATE = extractor.RATE
WINDOW_S = extractor.WINDOW_S
N_SAMPLES = extractor.N_SAMPLES


@dataclass(frozen=True)
class SpeakerProfile:
    speaker_id: str
    sex_group: str
    f0_hz: float
    f1_hz: float
    f2_hz: float
    f3_hz: float
    base_breath_noise: float    # glottal aspiration noise ratio (higher = breathier baseline)
    base_jitter: float          # cycle period jitter SD (fraction of T0)
    base_shimmer: float         # cycle amplitude shimmer SD (fraction)
    base_glottal_tilt: float    # 2-pole glottal LP coefficient (higher = steeper negative tilt)
    habitual_rt60: float
    habitual_dist_cm: float
    mic_hpf_hz: float
    load_f0_shift_pct: float    # speaker-specific F0 shift under acute load
    responder_type: str         # "breathy_fatigue" or "hyperfunctional"


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    group: str                  # "primary_cal", "primary_eval", "hyper_probe_cal", "hyper_probe_eval", "decoy"
    subset: str                 # e.g. "eval_baseline_clean", "decoy_speech", etc.
    speaker_id: str             # "" for decoys
    label: int                  # 0 = baseline/unloaded, 1 = loaded, -1 = decoy (must reject)
    seed: int
    params: dict


def _biquad_resonator_coeffs(freq_hz: float, bw_hz: float):
    r = math.exp(-math.pi * bw_hz / RATE)
    a1 = -2.0 * r * math.cos(2.0 * math.pi * freq_hz / RATE)
    a2 = r * r
    # Normalize unity peak gain at formant frequency
    b0 = (1.0 - r) * math.sqrt(max(1e-6, 1.0 - 2.0 * r * math.cos(4.0 * math.pi * freq_hz / RATE) + r * r))
    return b0, a1, a2


def _apply_biquad(x: list, freq_hz: float, bw_hz: float) -> list:
    b0, a1, a2 = _biquad_resonator_coeffs(freq_hz, bw_hz)
    y1 = 0.0
    y2 = 0.0
    out = [0.0] * len(x)
    for i, v in enumerate(x):
        y = b0 * v - a1 * y1 - a2 * y2
        y2 = y1
        y1 = y
        out[i] = y
    return out


def _apply_highpass(x: list, cutoff_hz: float) -> list:
    keep = math.exp(-2.0 * math.pi * cutoff_hz / RATE)
    px = 0.0
    py = 0.0
    out = [0.0] * len(x)
    for i, v in enumerate(x):
        y = v - px + keep * py
        px = v
        py = y
        out[i] = y
    return out


def _apply_room_reverb(x: list, rt60: float, dist_cm: float) -> list:
    """Pure-stdlib early reflections + 2 Schroeder feedback combs using ring buffers."""
    if rt60 <= 0.05:
        return x
    n = len(x)
    # Realistic near-field desk/handheld DRR (~6 to 15 dB direct-to-reverberant ratio)
    wet_scale = min(0.65, 0.04 + 0.0055 * dist_cm * (rt60 / 0.35))
    d1, d2, d3 = 73, 121, 193
    c1, c2 = 233, 307
    g1 = min(0.84, 10.0 ** (-3.0 * (c1 / RATE) / rt60))
    g2 = min(0.84, 10.0 ** (-3.0 * (c2 / RATE) / rt60))

    comb1 = [0.0] * c1
    comb2 = [0.0] * c2
    i1 = 0
    i2 = 0
    out = [0.0] * n
    for i in range(n):
        xi = x[i]
        early = 0.0
        if i >= d3:
            early = 0.35 * x[i - d1] + 0.22 * x[i - d2] + 0.14 * x[i - d3]
        elif i >= d2:
            early = 0.35 * x[i - d1] + 0.22 * x[i - d2]
        elif i >= d1:
            early = 0.35 * x[i - d1]
        v1 = xi + g1 * comb1[i1]
        v2 = xi + g2 * comb2[i2]
        comb1[i1] = v1
        comb2[i2] = v2
        i1 += 1
        if i1 == c1:
            i1 = 0
        i2 += 1
        if i2 == c2:
            i2 = 0
        out[i] = xi + wet_scale * (early + 0.20 * (v1 + v2))
    return out


def _pink_noise(n: int, rng: random.Random) -> list:
    """Fast 3-pole pinking filter over uniform white noise."""
    b0 = b1 = b2 = 0.0
    out = [0.0] * n
    uni = rng.uniform
    for i in range(n):
        w = uni(-1.0, 1.0)
        b0 = 0.997 * b0 + w * 0.029
        b1 = 0.985 * b1 + w * 0.032
        b2 = 0.950 * b2 + w * 0.048
        out[i] = b0 + b1 + b2 + w * 0.05
    return out


def _normalize_rms(x: list, target_rms: float = 0.16) -> list:
    n = len(x)
    rms = math.sqrt(sum(v * v for v in x) / max(1, n))
    if rms <= 1e-12:
        return x
    gain = target_rms / rms
    peak = max(abs(v) for v in x) * gain
    if peak > 0.85:
        gain *= 0.85 / peak
    return [v * gain for v in x]


def _mix_snr(sig: list, noise: list, snr_db: float) -> list:
    n = len(sig)
    s_rms = math.sqrt(sum(v * v for v in sig) / n)
    n_rms = math.sqrt(sum(v * v for v in noise) / n)
    if n_rms <= 1e-12:
        return sig
    scale = (s_rms / (10.0 ** (snr_db / 20.0))) / n_rms
    return [sig[i] + scale * noise[i] for i in range(n)]


def synth_sustained_vowel(
    seed: int,
    f0_hz: float,
    f1_hz: float,
    f2_hz: float,
    f3_hz: float,
    breath_noise: float,
    jitter_sd: float,
    shimmer_sd: float,
    glottal_tilt: float,
    rt60: float,
    dist_cm: float,
    mic_hpf_hz: float,
    room_snr_db: float,
    n_samples: int = N_SAMPLES,
) -> list:
    """Synthesize a continuous-phase Rosenberg-B glottal vowel /a:/ in one fused filter pass."""
    rng = random.Random(seed)
    gauss = rng.gauss
    t0_nom = RATE / f0_hz

    # Precompute vocal-tract /a:/ 3-formant biquads + 2-stage glottal LP + mic HPF
    b0_1, a1_1, a2_1 = _biquad_resonator_coeffs(f1_hz, 85.0)
    b0_2, a1_2, a2_2 = _biquad_resonator_coeffs(f2_hz, 115.0)
    b0_3, a1_3, a2_3 = _biquad_resonator_coeffs(f3_hz, 180.0)
    tilt_a = glottal_tilt
    tilt_1m = 1.0 - tilt_a
    hpf_k = math.exp(-2.0 * math.pi * mic_hpf_hz / RATE)

    # Filter state variables (fused single loop -> fast pure Python)
    lp1 = 0.0
    lp2 = 0.0
    f1_y1 = f1_y2 = 0.0
    f2_y1 = f2_y2 = 0.0
    f3_y1 = f3_y2 = 0.0
    hp_px = hp_py = 0.0

    # Continuous fractional glottal phase eliminates integer-sample quantization jitter
    phase = 0.0
    drift_phase = rng.uniform(0.0, 2.0 * math.pi)
    t_cycle = t0_nom * (1.0 + max(-0.08, min(0.08, gauss(0.0, jitter_sd))))
    inv_t = 1.0 / t_cycle
    amp = max(0.70, min(1.30, 1.0 + gauss(0.0, shimmer_sd)))

    out = [0.0] * n_samples
    fade = int(0.12 * RATE)
    inv_rate = 1.0 / RATE
    two_pi_drift = 2.0 * math.pi * 0.40

    for i in range(n_samples):
        # Continuous C0 Rosenberg glottal derivative (0 at 0.0, 0.42, 0.60, 1.0):
        # eliminates sample-phase step aliasing at fractional F0 periods.
        if phase < 0.42:
            u = phase * (1.0 / 0.42)
            g_sig = amp * (4.8 * u * (1.0 - u))
        elif phase < 0.60:
            u = (phase - 0.42) * (1.0 / 0.18)
            g_sig = -amp * (9.6 * u * (1.0 - u))
        else:
            g_sig = 0.0

        # Glottal aspiration breathiness (modulated slightly by open phase)
        asp = breath_noise * (1.25 if phase < 0.62 else 0.45) * gauss(0.0, 1.0)
        x = g_sig + asp

        # 2-stage glottal spectral roll-off (realistic -12 to -18 dB/oct glottal slope)
        lp1 = tilt_1m * x + tilt_a * lp1
        lp2 = tilt_1m * lp1 + tilt_a * lp2

        # 3-formant /a:/ cascade
        y1 = b0_1 * lp2 - a1_1 * f1_y1 - a2_1 * f1_y2
        f1_y2 = f1_y1
        f1_y1 = y1

        y2 = b0_2 * y1 - a1_2 * f2_y1 - a2_2 * f2_y2
        f2_y2 = f2_y1
        f2_y1 = y2

        y3 = b0_3 * y2 - a1_3 * f3_y1 - a2_3 * f3_y2
        f3_y2 = f3_y1
        f3_y1 = y3

        # Mic high-pass filter
        yh = y3 - hp_px + hpf_k * hp_py
        hp_px = y3
        hp_py = yh
        out[i] = yh

        phase += inv_t
        if phase >= 1.0:
            phase -= 1.0
            drift = 1.0 + 0.004 * math.sin(two_pi_drift * (i * inv_rate) + drift_phase)
            t_cycle = t0_nom * drift * (1.0 + max(-0.08, min(0.08, gauss(0.0, jitter_sd))))
            inv_t = 1.0 / t_cycle
            amp = max(0.70, min(1.30, 1.0 + gauss(0.0, shimmer_sd)))

    # Gentle onset/offset cosine ramps
    for i in range(min(fade, n_samples)):
        w = 0.5 - 0.5 * math.cos(math.pi * i / fade)
        out[i] *= w
        out[n_samples - 1 - i] *= w

    # Room reverberation + mic distance + ambient pink floor
    out = _apply_room_reverb(out, rt60=rt60, dist_cm=dist_cm)
    if room_snr_db < 60.0:
        room_noise = _pink_noise(n_samples, rng)
        out = _mix_snr(out, room_noise, room_snr_db)

    return _normalize_rms(out, target_rms=0.16)


def synth_decoy_speech(seed: int, style: str = "conversational") -> list:
    """Continuous voiced speech with syllabic cadence, moving formants, pitch contour, and pauses."""
    rng = random.Random(seed)
    vowels = [
        (730.0, 1090.0, 2440.0),   # /a/
        (280.0, 2250.0, 2900.0),   # /i/
        (320.0, 880.0, 2240.0),    # /u/
        (530.0, 1840.0, 2480.0),   # /e/
    ]
    base_f0 = rng.uniform(110.0, 220.0)
    out = [0.0] * N_SAMPLES
    pos = 0
    phase = 0.0
    while pos < N_SAMPLES:
        if style == "drawled":
            syl_s = rng.uniform(0.32, 0.55)
            pause_s = rng.uniform(0.06, 0.22)
        else:
            syl_s = rng.uniform(0.14, 0.28)
            pause_s = rng.uniform(0.04, 0.28)
        syl_n = min(N_SAMPLES - pos, int(syl_s * RATE))
        f1, f2, f3 = rng.choice(vowels)
        f0_start = base_f0 * (2.0 ** (rng.uniform(-4.5, 4.5) / 12.0))
        f0_end = base_f0 * (2.0 ** (rng.uniform(-4.5, 4.5) / 12.0))
        seg = [0.0] * syl_n
        for i in range(syl_n):
            frac = i / max(1, syl_n - 1)
            f0 = f0_start + frac * (f0_end - f0_start)
            phase += f0 / RATE
            if phase >= 1.0:
                phase -= 1.0
                seg[i] = -1.0
            else:
                seg[i] = 0.2 * math.sin(math.pi * phase)
            seg[i] *= math.sin(math.pi * frac) ** 0.7
        seg = _apply_biquad(seg, f1, 95.0)
        seg = _apply_biquad(seg, f2, 130.0)
        seg = _apply_biquad(seg, f3, 190.0)
        for i in range(syl_n):
            out[pos + i] = seg[i]
        pos += syl_n
        fric_n = min(N_SAMPLES - pos, int(rng.uniform(0.02, 0.06) * RATE))
        for i in range(fric_n):
            out[pos + i] = 0.05 * rng.gauss(0.0, 1.0)
        pos += fric_n + int(pause_s * RATE)

    out = _apply_room_reverb(out, rt60=0.30, dist_cm=22.0)
    out = _apply_highpass(out, 100.0)
    return _normalize_rms(out, target_rms=0.16)


def synth_decoy_whisper(seed: int, style: str = "fast") -> list:
    """Unvoiced whispered speech (syllabic bursts or steady 4 s whispered /a:/)."""
    rng = random.Random(seed)
    noise = [rng.gauss(0.0, 1.0) for _ in range(N_SAMPLES)]
    if style == "steady_whisper_a":
        y = _apply_biquad(noise, 760.0, 110.0)
        y = _apply_biquad(y, 1220.0, 140.0)
        y = _apply_biquad(y, 2600.0, 220.0)
        y = _apply_highpass(y, 120.0)
        return _normalize_rms(y, target_rms=0.12)

    cadence_hz = 4.5 if style == "fast" else 1.8
    y = _apply_biquad(noise, 820.0, 130.0)
    y = _apply_biquad(y, 1550.0, 180.0)
    for i in range(N_SAMPLES):
        t = i / RATE
        mod = max(0.0, math.sin(math.pi * cadence_hz * t)) ** 1.6
        if (t % 1.2) > 0.95:
            mod *= 0.05
        y[i] *= mod
    y = _apply_highpass(y, 120.0)
    return _normalize_rms(y, target_rms=0.12)


def synth_decoy_music(seed: int, style: str) -> list:
    """Adversarial music decoys: melody, polyphonic triad chord, rhythmic beat, pure/organ tones."""
    rng = random.Random(seed)
    out = [0.0] * N_SAMPLES

    if style == "melody":
        notes = [220.0, 246.94, 293.66, 329.63, 293.66, 261.63, 220.0, 196.0]
        rng.shuffle(notes)
        note_len = N_SAMPLES // len(notes)
        for idx, freq in enumerate(notes):
            start = idx * note_len
            end = min(N_SAMPLES, start + note_len)
            for i in range(start, end):
                t = (i - start) / RATE
                env = min(1.0, t / 0.02) * math.exp(-1.5 * t)
                val = 0.0
                for h in range(1, 7):
                    val += (1.0 / h) * math.sin(2.0 * math.pi * h * freq * (i / RATE))
                out[i] = env * val
    elif style == "polyphonic_chord":
        root = rng.choice([146.83, 174.61, 196.0, 220.0])
        third = root * (2.0 ** (4.0 / 12.0))
        fifth = root * (2.0 ** (7.0 / 12.0))
        for i in range(N_SAMPLES):
            t = i / RATE
            val = 0.0
            for f in (root, third, fifth):
                for h in range(1, 6):
                    val += (1.0 / (h ** 1.1)) * math.sin(2.0 * math.pi * h * f * t)
            out[i] = val
    elif style == "beat_bass":
        bpm = rng.uniform(96.0, 128.0)
        beat_s = 60.0 / bpm
        for i in range(N_SAMPLES):
            t = i / RATE
            bt = t % beat_s
            kick = math.exp(-22.0 * bt) * math.sin(2.0 * math.pi * (55.0 + 70.0 * math.exp(-35.0 * bt)) * bt)
            snare = math.exp(-35.0 * ((t + 0.5 * beat_s) % beat_s)) * rng.gauss(0.0, 0.35)
            bass_f = 110.0 if int(t / beat_s) % 2 == 0 else 130.81
            bass = 0.4 * math.sin(2.0 * math.pi * bass_f * t) + 0.2 * math.sin(4.0 * math.pi * bass_f * t)
            out[i] = kick + snare + bass
    elif style == "pure_sine":
        freq = rng.uniform(130.0, 240.0)
        for i in range(N_SAMPLES):
            out[i] = math.sin(2.0 * math.pi * freq * (i / RATE))
    else:  # "organ_square"
        freq = rng.uniform(130.0, 220.0)
        for i in range(N_SAMPLES):
            t = i / RATE
            val = 0.0
            for h in (1, 3, 5, 7, 9, 11, 13):
                val += (1.0 / h) * math.sin(2.0 * math.pi * h * freq * t)
            out[i] = val

    return _normalize_rms(out, target_rms=0.16)


def synth_decoy_noise(seed: int, style: str) -> list:
    """Ambient & mechanical noise decoys: white, pink, fan, HVAC 60/120 Hz hum, clicks, babble."""
    rng = random.Random(seed)
    if style == "white":
        out = [rng.gauss(0.0, 1.0) for _ in range(N_SAMPLES)]
        return _normalize_rms(out, target_rms=0.14)
    if style == "pink":
        return _normalize_rms(_pink_noise(N_SAMPLES, rng), target_rms=0.14)
    if style == "laptop_fan":
        out = _pink_noise(N_SAMPLES, rng)
        out = _apply_biquad(out, 420.0, 320.0)
        out = [out[i] + 0.25 * rng.gauss(0.0, 1.0) for i in range(N_SAMPLES)]
        return _normalize_rms(out, target_rms=0.12)
    if style == "hvac_hum":
        out = _pink_noise(N_SAMPLES, rng)
        for i in range(N_SAMPLES):
            t = i / RATE
            out[i] = 0.15 * out[i] + 0.7 * math.sin(2.0 * math.pi * 120.0 * t) + 0.35 * math.sin(2.0 * math.pi * 60.0 * t)
        return _normalize_rms(out, target_rms=0.14)
    if style == "typing_clicks":
        out = [0.004 * rng.gauss(0.0, 1.0) for _ in range(N_SAMPLES)]
        pos = int(0.15 * RATE)
        while pos < N_SAMPLES - 200:
            for j in range(80):
                out[pos + j] += math.exp(-j / 14.0) * rng.gauss(0.0, 0.9)
            pos += int(rng.uniform(0.10, 0.28) * RATE)
        return _normalize_rms(out, target_rms=0.12)
    acc = [0.0] * N_SAMPLES
    for k in range(3):
        s = synth_decoy_speech(seed + 101 * (k + 1), style="conversational")
        for i in range(N_SAMPLES):
            acc[i] += s[i]
    return _normalize_rms(acc, target_rms=0.14)


def build_speakers() -> tuple:
    """Create 16 primary speakers (8F, 8M) and 4 hyperfunctional compensator probe speakers."""
    rng = random.Random(20261229)
    primary = []
    for idx in range(16):
        is_female = idx < 8
        sex = "F" if is_female else "M"
        if is_female:
            f0 = rng.uniform(182.0, 246.0)
            f1 = rng.uniform(730.0, 855.0)
            f2 = rng.uniform(1180.0, 1410.0)
            f3 = rng.uniform(2550.0, 2940.0)
        else:
            f0 = rng.uniform(98.0, 152.0)
            f1 = rng.uniform(640.0, 760.0)
            f2 = rng.uniform(1060.0, 1250.0)
            f3 = rng.uniform(2350.0, 2680.0)

        # Correlated habitual glottal-clarity trait across healthy speakers (0=crisp modal -> 1=soft breathy)
        # Models realistic inter-individual anatomical + room heterogeneity where habitual breathiness
        # shifts CPPS, HNR, jitter, shimmer, and spectral tilt together.
        trait = (idx % 8) / 7.0  # spans full healthy spectrum evenly in both female and male groups
        t_jit = max(0.0, min(1.0, trait + rng.gauss(0.0, 0.12)))
        primary.append(
            SpeakerProfile(
                speaker_id=f"spk_{idx + 1:02d}_{sex}",
                sex_group=sex,
                f0_hz=f0,
                f1_hz=f1,
                f2_hz=f2,
                f3_hz=f3,
                base_breath_noise=0.014 + 0.145 * t_jit,
                base_jitter=0.0020 + 0.0105 * t_jit,
                base_shimmer=0.010 + 0.036 * t_jit,
                base_glottal_tilt=0.45 + 0.34 * t_jit,
                habitual_rt60=0.16 + 0.28 * t_jit,
                habitual_dist_cm=15.0 + 14.0 * t_jit,
                mic_hpf_hz=rng.uniform(80.0, 155.0),
                load_f0_shift_pct=rng.choice([-1.0, 1.0]) * rng.uniform(0.015, 0.045),
                responder_type="breathy_fatigue",
            )
        )

    hyper = []
    for idx in range(4):
        is_female = idx < 2
        sex = "F" if is_female else "M"
        hyper.append(
            SpeakerProfile(
                speaker_id=f"hyp_{idx + 1:02d}_{sex}",
                sex_group=sex,
                f0_hz=rng.uniform(190.0, 235.0) if is_female else rng.uniform(105.0, 145.0),
                f1_hz=rng.uniform(730.0, 840.0) if is_female else rng.uniform(660.0, 745.0),
                f2_hz=rng.uniform(1180.0, 1360.0) if is_female else rng.uniform(1080.0, 1220.0),
                f3_hz=rng.uniform(2550.0, 2850.0) if is_female else rng.uniform(2400.0, 2640.0),
                base_breath_noise=rng.uniform(0.045, 0.090),
                base_jitter=rng.uniform(0.003, 0.006),
                base_shimmer=rng.uniform(0.015, 0.028),
                base_glottal_tilt=rng.uniform(0.64, 0.76),
                habitual_rt60=rng.uniform(0.20, 0.35),
                habitual_dist_cm=rng.uniform(18.0, 25.0),
                mic_hpf_hz=rng.uniform(90.0, 140.0),
                load_f0_shift_pct=rng.uniform(0.06, 0.10),
                responder_type="hyperfunctional",
            )
        )

    return primary, hyper


def build_scenarios() -> list:
    """Build the complete locked benchmark manifest (112 primary + 20 hyper probe + 36 decoys)."""
    primary_speakers, hyper_speakers = build_speakers()
    scenarios = []
    seed_ctr = 10000

    def next_seed() -> int:
        nonlocal seed_ctr
        seed_ctr += 37
        return seed_ctr

    for spk in primary_speakers:
        rng = random.Random(next_seed())
        for b_idx in range(3):
            scenarios.append(
                Scenario(
                    scenario_id=f"{spk.speaker_id}_cal_{b_idx + 1}",
                    group="primary_cal",
                    subset="cal_baseline",
                    speaker_id=spk.speaker_id,
                    label=0,
                    seed=next_seed(),
                    params={
                        "kind": "vowel",
                        "f0_hz": spk.f0_hz * (1.0 + rng.gauss(0.0, 0.012)),
                        "f1_hz": spk.f1_hz,
                        "f2_hz": spk.f2_hz,
                        "f3_hz": spk.f3_hz,
                        "breath_noise": max(0.015, spk.base_breath_noise * (1.0 + rng.gauss(0.0, 0.06))),
                        "jitter_sd": max(0.0015, spk.base_jitter * (1.0 + rng.gauss(0.0, 0.06))),
                        "shimmer_sd": max(0.008, spk.base_shimmer * (1.0 + rng.gauss(0.0, 0.06))),
                        "glottal_tilt": min(0.86, max(0.45, spk.base_glottal_tilt + rng.gauss(0.0, 0.012))),
                        "rt60": spk.habitual_rt60,
                        "dist_cm": spk.habitual_dist_cm,
                        "mic_hpf_hz": spk.mic_hpf_hz,
                        "room_snr_db": rng.uniform(30.0, 36.0),
                    },
                )
            )

        scenarios.append(
            Scenario(
                scenario_id=f"{spk.speaker_id}_eval_base_clean",
                group="primary_eval",
                subset="eval_baseline_clean",
                speaker_id=spk.speaker_id,
                label=0,
                seed=next_seed(),
                params={
                    "kind": "vowel",
                    "f0_hz": spk.f0_hz * (1.0 + rng.gauss(0.0, 0.012)),
                    "f1_hz": spk.f1_hz,
                    "f2_hz": spk.f2_hz,
                    "f3_hz": spk.f3_hz,
                    "breath_noise": max(0.015, spk.base_breath_noise * (1.0 + rng.gauss(0.0, 0.07))),
                    "jitter_sd": max(0.0015, spk.base_jitter * (1.0 + rng.gauss(0.0, 0.07))),
                    "shimmer_sd": max(0.008, spk.base_shimmer * (1.0 + rng.gauss(0.0, 0.07))),
                    "glottal_tilt": min(0.86, max(0.45, spk.base_glottal_tilt + rng.gauss(0.0, 0.012))),
                    "rt60": spk.habitual_rt60,
                    "dist_cm": spk.habitual_dist_cm,
                    "mic_hpf_hz": spk.mic_hpf_hz,
                    "room_snr_db": rng.uniform(29.0, 35.0),
                },
            )
        )

        scenarios.append(
            Scenario(
                scenario_id=f"{spk.speaker_id}_eval_base_conf",
                group="primary_eval",
                subset="eval_baseline_confounded",
                speaker_id=spk.speaker_id,
                label=0,
                seed=next_seed(),
                params={
                    "kind": "vowel",
                    "f0_hz": spk.f0_hz * (1.0 + rng.gauss(0.0, 0.012)),
                    "f1_hz": spk.f1_hz,
                    "f2_hz": spk.f2_hz,
                    "f3_hz": spk.f3_hz,
                    "breath_noise": max(0.015, spk.base_breath_noise * (1.0 + rng.gauss(0.0, 0.07))),
                    "jitter_sd": max(0.0015, spk.base_jitter * (1.0 + rng.gauss(0.0, 0.07))),
                    "shimmer_sd": max(0.008, spk.base_shimmer * (1.0 + rng.gauss(0.0, 0.07))),
                    "glottal_tilt": min(0.86, max(0.45, spk.base_glottal_tilt + rng.gauss(0.0, 0.012))),
                    "rt60": spk.habitual_rt60 + rng.uniform(0.10, 0.18),
                    "dist_cm": spk.habitual_dist_cm + rng.uniform(8.0, 14.0),
                    "mic_hpf_hz": spk.mic_hpf_hz + rng.uniform(-15.0, 25.0),
                    "room_snr_db": rng.uniform(20.0, 26.0),
                },
            )
        )

        scenarios.append(
            Scenario(
                scenario_id=f"{spk.speaker_id}_eval_load_clean",
                group="primary_eval",
                subset="eval_loaded_clean",
                speaker_id=spk.speaker_id,
                label=1,
                seed=next_seed(),
                params={
                    "kind": "vowel",
                    "f0_hz": spk.f0_hz * (1.0 + spk.load_f0_shift_pct),
                    "f1_hz": spk.f1_hz,
                    "f2_hz": spk.f2_hz,
                    "f3_hz": spk.f3_hz,
                    "breath_noise": spk.base_breath_noise + rng.uniform(0.055, 0.085),
                    "jitter_sd": spk.base_jitter + rng.uniform(0.0045, 0.0075),
                    "shimmer_sd": spk.base_shimmer + rng.uniform(0.018, 0.028),
                    "glottal_tilt": min(0.91, spk.base_glottal_tilt + rng.uniform(0.075, 0.110)),
                    "rt60": spk.habitual_rt60,
                    "dist_cm": spk.habitual_dist_cm,
                    "mic_hpf_hz": spk.mic_hpf_hz,
                    "room_snr_db": rng.uniform(29.0, 35.0),
                },
            )
        )

        scenarios.append(
            Scenario(
                scenario_id=f"{spk.speaker_id}_eval_load_conf",
                group="primary_eval",
                subset="eval_loaded_confounded",
                speaker_id=spk.speaker_id,
                label=1,
                seed=next_seed(),
                params={
                    "kind": "vowel",
                    "f0_hz": spk.f0_hz * (1.0 + spk.load_f0_shift_pct),
                    "f1_hz": spk.f1_hz,
                    "f2_hz": spk.f2_hz,
                    "f3_hz": spk.f3_hz,
                    "breath_noise": spk.base_breath_noise + rng.uniform(0.055, 0.085),
                    "jitter_sd": spk.base_jitter + rng.uniform(0.0045, 0.0075),
                    "shimmer_sd": spk.base_shimmer + rng.uniform(0.018, 0.028),
                    "glottal_tilt": min(0.91, spk.base_glottal_tilt + rng.uniform(0.075, 0.110)),
                    "rt60": spk.habitual_rt60 + rng.uniform(0.10, 0.18),
                    "dist_cm": spk.habitual_dist_cm + rng.uniform(8.0, 14.0),
                    "mic_hpf_hz": spk.mic_hpf_hz + rng.uniform(-15.0, 25.0),
                    "room_snr_db": rng.uniform(20.0, 26.0),
                },
            )
        )

    for spk in hyper_speakers:
        rng = random.Random(next_seed())
        for b_idx in range(3):
            scenarios.append(
                Scenario(
                    scenario_id=f"{spk.speaker_id}_cal_{b_idx + 1}",
                    group="hyper_probe_cal",
                    subset="hyper_cal_baseline",
                    speaker_id=spk.speaker_id,
                    label=0,
                    seed=next_seed(),
                    params={
                        "kind": "vowel",
                        "f0_hz": spk.f0_hz * (1.0 + rng.gauss(0.0, 0.010)),
                        "f1_hz": spk.f1_hz,
                        "f2_hz": spk.f2_hz,
                        "f3_hz": spk.f3_hz,
                        "breath_noise": spk.base_breath_noise * (1.0 + rng.gauss(0.0, 0.05)),
                        "jitter_sd": spk.base_jitter * (1.0 + rng.gauss(0.0, 0.05)),
                        "shimmer_sd": spk.base_shimmer * (1.0 + rng.gauss(0.0, 0.05)),
                        "glottal_tilt": spk.base_glottal_tilt + rng.gauss(0.0, 0.010),
                        "rt60": spk.habitual_rt60,
                        "dist_cm": spk.habitual_dist_cm,
                        "mic_hpf_hz": spk.mic_hpf_hz,
                        "room_snr_db": 32.0,
                    },
                )
            )
        scenarios.append(
            Scenario(
                scenario_id=f"{spk.speaker_id}_eval_base",
                group="hyper_probe_eval",
                subset="hyper_eval_baseline",
                speaker_id=spk.speaker_id,
                label=0,
                seed=next_seed(),
                params={
                    "kind": "vowel",
                    "f0_hz": spk.f0_hz * (1.0 + rng.gauss(0.0, 0.010)),
                    "f1_hz": spk.f1_hz,
                    "f2_hz": spk.f2_hz,
                    "f3_hz": spk.f3_hz,
                    "breath_noise": spk.base_breath_noise,
                    "jitter_sd": spk.base_jitter,
                    "shimmer_sd": spk.base_shimmer,
                    "glottal_tilt": spk.base_glottal_tilt,
                    "rt60": spk.habitual_rt60,
                    "dist_cm": spk.habitual_dist_cm,
                    "mic_hpf_hz": spk.mic_hpf_hz,
                    "room_snr_db": 32.0,
                },
            )
        )
        scenarios.append(
            Scenario(
                scenario_id=f"{spk.speaker_id}_eval_hyper_load",
                group="hyper_probe_eval",
                subset="hyper_eval_loaded",
                speaker_id=spk.speaker_id,
                label=1,
                seed=next_seed(),
                params={
                    "kind": "vowel",
                    "f0_hz": spk.f0_hz * (1.0 + spk.load_f0_shift_pct),
                    "f1_hz": spk.f1_hz,
                    "f2_hz": spk.f2_hz,
                    "f3_hz": spk.f3_hz,
                    "breath_noise": max(0.02, spk.base_breath_noise * 0.65),
                    "jitter_sd": max(0.0018, spk.base_jitter * 0.80),
                    "shimmer_sd": max(0.010, spk.base_shimmer * 0.85),
                    "glottal_tilt": max(0.50, spk.base_glottal_tilt - 0.06),
                    "rt60": spk.habitual_rt60,
                    "dist_cm": spk.habitual_dist_cm,
                    "mic_hpf_hz": spk.mic_hpf_hz,
                    "room_snr_db": 32.0,
                },
            )
        )

    for idx in range(6):
        scenarios.append(
            Scenario(
                scenario_id=f"decoy_speech_conv_{idx + 1}",
                group="decoy",
                subset="decoy_speech",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "speech", "style": "conversational"},
            )
        )
    for idx in range(2):
        scenarios.append(
            Scenario(
                scenario_id=f"decoy_speech_drawled_{idx + 1}",
                group="decoy",
                subset="decoy_speech",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "speech", "style": "drawled"},
            )
        )

    for idx, style in enumerate(["fast", "fast", "slow", "slow", "steady_whisper_a", "steady_whisper_a"]):
        scenarios.append(
            Scenario(
                scenario_id=f"decoy_whisper_{style}_{idx + 1}",
                group="decoy",
                subset="decoy_whisper",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "whisper", "style": style},
            )
        )

    for idx, style in enumerate(
        ["melody", "melody", "polyphonic_chord", "polyphonic_chord", "beat_bass", "beat_bass", "pure_sine", "organ_square"]
    ):
        scenarios.append(
            Scenario(
                scenario_id=f"decoy_music_{style}_{idx + 1}",
                group="decoy",
                subset="decoy_music",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "music", "style": style},
            )
        )

    for idx, style in enumerate(
        ["white", "pink", "laptop_fan", "laptop_fan", "hvac_hum", "hvac_hum", "typing_clicks", "multi_talker_babble"]
    ):
        scenarios.append(
            Scenario(
                scenario_id=f"decoy_noise_{style}_{idx + 1}",
                group="decoy",
                subset="decoy_noise",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "noise", "style": style},
            )
        )

    scenarios.extend(
        [
            Scenario(
                scenario_id="decoy_edge_snr0_vowel",
                group="decoy",
                subset="decoy_extreme_room_edge",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "snr0_vowel"},
            ),
            Scenario(
                scenario_id="decoy_edge_cave_babble",
                group="decoy",
                subset="decoy_extreme_room_edge",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "cave_babble"},
            ),
            Scenario(
                scenario_id="decoy_edge_silence",
                group="decoy",
                subset="decoy_extreme_room_edge",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "silence"},
            ),
            Scenario(
                scenario_id="decoy_edge_clipped",
                group="decoy",
                subset="decoy_extreme_room_edge",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "clipped"},
            ),
            Scenario(
                scenario_id="decoy_edge_short_window",
                group="decoy",
                subset="decoy_extreme_room_edge",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "short_window"},
            ),
            Scenario(
                scenario_id="decoy_edge_long_window",
                group="decoy",
                subset="decoy_extreme_room_edge",
                speaker_id="",
                label=-1,
                seed=next_seed(),
                params={"kind": "long_window"},
            ),
        ]
    )

    return scenarios


def render_scenario(scenario: Scenario) -> list:
    """Render one scenario to mono float samples in memory (strictly synthetic)."""
    p = scenario.params
    kind = p["kind"]
    if kind == "vowel":
        return synth_sustained_vowel(
            seed=scenario.seed,
            f0_hz=p["f0_hz"],
            f1_hz=p["f1_hz"],
            f2_hz=p["f2_hz"],
            f3_hz=p["f3_hz"],
            breath_noise=p["breath_noise"],
            jitter_sd=p["jitter_sd"],
            shimmer_sd=p["shimmer_sd"],
            glottal_tilt=p["glottal_tilt"],
            rt60=p["rt60"],
            dist_cm=p["dist_cm"],
            mic_hpf_hz=p["mic_hpf_hz"],
            room_snr_db=p["room_snr_db"],
        )
    if kind == "speech":
        return synth_decoy_speech(scenario.seed, style=p["style"])
    if kind == "whisper":
        return synth_decoy_whisper(scenario.seed, style=p["style"])
    if kind == "music":
        return synth_decoy_music(scenario.seed, style=p["style"])
    if kind == "noise":
        return synth_decoy_noise(scenario.seed, style=p["style"])
    if kind == "snr0_vowel":
        # Broadband 0 dB white noise genuinely swamps in-band F1/F2 vowel periodicity
        v = synth_sustained_vowel(
            seed=scenario.seed,
            f0_hz=150.0,
            f1_hz=740.0,
            f2_hz=1180.0,
            f3_hz=2550.0,
            breath_noise=0.08,
            jitter_sd=0.005,
            shimmer_sd=0.025,
            glottal_tilt=0.68,
            rt60=0.40,
            dist_cm=30.0,
            mic_hpf_hz=100.0,
            room_snr_db=60.0,
        )
        rng = random.Random(scenario.seed + 19)
        white = [rng.gauss(0.0, 1.0) for _ in range(N_SAMPLES)]
        return _normalize_rms(_mix_snr(v, white, snr_db=0.0), target_rms=0.16)
    if kind == "cave_babble":
        v = synth_sustained_vowel(
            seed=scenario.seed,
            f0_hz=195.0,
            f1_hz=790.0,
            f2_hz=1280.0,
            f3_hz=2700.0,
            breath_noise=0.10,
            jitter_sd=0.006,
            shimmer_sd=0.03,
            glottal_tilt=0.70,
            rt60=1.60,
            dist_cm=90.0,
            mic_hpf_hz=120.0,
            room_snr_db=40.0,
        )
        babble = synth_decoy_noise(scenario.seed + 77, style="multi_talker_babble")
        return _normalize_rms(_mix_snr(v, babble, snr_db=2.0), target_rms=0.16)
    if kind == "silence":
        rng = random.Random(scenario.seed)
        return [rng.gauss(0.0, 1e-4) for _ in range(N_SAMPLES)]
    if kind == "clipped":
        v = synth_sustained_vowel(
            seed=scenario.seed,
            f0_hz=140.0,
            f1_hz=720.0,
            f2_hz=1160.0,
            f3_hz=2500.0,
            breath_noise=0.05,
            jitter_sd=0.004,
            shimmer_sd=0.02,
            glottal_tilt=0.65,
            rt60=0.20,
            dist_cm=18.0,
            mic_hpf_hz=100.0,
            room_snr_db=35.0,
        )
        return [max(-1.0, min(1.0, 8.0 * x)) for x in v]
    if kind == "short_window":
        return synth_sustained_vowel(
            seed=scenario.seed,
            f0_hz=160.0,
            f1_hz=740.0,
            f2_hz=1200.0,
            f3_hz=2600.0,
            breath_noise=0.05,
            jitter_sd=0.004,
            shimmer_sd=0.02,
            glottal_tilt=0.65,
            rt60=0.20,
            dist_cm=18.0,
            mic_hpf_hz=100.0,
            room_snr_db=35.0,
            n_samples=int(2.5 * RATE),
        )
    if kind == "long_window":
        return synth_sustained_vowel(
            seed=scenario.seed,
            f0_hz=160.0,
            f1_hz=740.0,
            f2_hz=1200.0,
            f3_hz=2600.0,
            breath_noise=0.05,
            jitter_sd=0.004,
            shimmer_sd=0.02,
            glottal_tilt=0.65,
            rt60=0.20,
            dist_cm=18.0,
            mic_hpf_hz=100.0,
            room_snr_db=35.0,
            n_samples=int(6.0 * RATE),
        )
    raise ValueError(f"unknown scenario kind: {kind}")
