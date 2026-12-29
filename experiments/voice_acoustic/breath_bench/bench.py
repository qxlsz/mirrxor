"""Seeded prospective benchmark runner for the synthetic quiet-breath bench.

Run from the repository root:
    python3 -m experiments.voice_acoustic.breath_bench.bench
    python3 -m experiments.voice_acoustic.breath_bench.bench --write
"""
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import sys

from experiments.voice_acoustic import acoustic, contract, verify, waves
from experiments.voice_acoustic.breath_bench import estimators, synth

RESULTS = Path(__file__).resolve().parent / "results.json"
ESTIMATOR_NAMES = ("envelope_autocorr", "bandpass_rms_peaks", "spectral_flux_veto")


def build_scenarios():
    """Return the locked deterministic scenario specifications (94 windows total)."""
    scenarios = []

    # --- A. Primary Clean & Moderate-SNR Quiet Breathing (40 windows) ---
    # A1. Clean quiet nasal & mouth breathing (10 windows)
    clean_specs = [
        ("clean_08_nasal", 8.0, "nasal", 1.5, 0.40, 101),
        ("clean_10_mouth", 10.0, "mouth", 2.0, 0.50, 102),
        ("clean_12_nasal", 12.0, "nasal", 1.6, 0.35, 103),
        ("clean_14_nasal", 14.0, "nasal", 1.8, 0.45, 104),
        ("clean_14_mouth", 14.0, "mouth", 1.4, 0.65, 105),
        ("clean_16_mouth", 16.0, "mouth", 2.2, 0.55, 106),
        ("clean_18_nasal", 18.0, "nasal", 1.5, 0.30, 107),
        ("clean_20_mouth", 20.0, "mouth", 2.5, 0.70, 108),
        ("clean_22_nasal", 22.0, "nasal", 1.2, 0.40, 109),
        ("clean_24_mouth", 24.0, "mouth", 1.8, 0.50, 110),
    ]
    for cid, rate, mode, ie, exg, seed in clean_specs:
        scenarios.append(dict(
            id=cid, group="primary_breath", subset="clean_quiet", kind="breath",
            params=dict(rate_bpm=rate, mode=mode, ie_ratio=ie, exhale_gain=exg, seed=seed),
        ))

    # A2. Room reverberation (RT60 0.2-0.6 s) + microphone HPF (80-200 Hz) (10 windows)
    reverb_specs = [
        ("revhpf_08_rt02_hp080", 8.0, "nasal", 1.6, 0.40, 0.20, 80.0, 201),
        ("revhpf_10_rt035_hp120", 10.0, "mouth", 1.8, 0.55, 0.35, 120.0, 202),
        ("revhpf_12_rt05_hp160", 12.0, "nasal", 1.5, 0.35, 0.50, 160.0, 203),
        ("revhpf_14_rt06_hp200", 14.0, "mouth", 2.0, 0.60, 0.60, 200.0, 204),
        ("revhpf_16_rt02_hp160", 16.0, "nasal", 1.7, 0.45, 0.20, 160.0, 205),
        ("revhpf_18_rt035_hp200", 18.0, "mouth", 1.5, 0.50, 0.35, 200.0, 206),
        ("revhpf_20_rt05_hp080", 20.0, "nasal", 2.2, 0.35, 0.50, 80.0, 207),
        ("revhpf_22_rt06_hp120", 22.0, "mouth", 1.6, 0.65, 0.60, 120.0, 208),
        ("revhpf_24_rt035_hp160", 24.0, "nasal", 1.4, 0.40, 0.35, 160.0, 209),
        ("revhpf_12_rt06_hp080", 12.0, "mouth", 2.4, 0.50, 0.60, 80.0, 210),
    ]
    for cid, rate, mode, ie, exg, rt60, hpf, seed in reverb_specs:
        scenarios.append(dict(
            id=cid, group="primary_breath", subset="reverb_hpf", kind="breath",
            params=dict(rate_bpm=rate, mode=mode, ie_ratio=ie, exhale_gain=exg,
                        rt60_s=rt60, hpf_hz=hpf, seed=seed),
        ))

    # A3. Moderate-SNR laptop fan & HVAC colored noise (+20, +15, +10, +5 dB) (12 windows)
    snr_specs = [
        ("snr20_10_fan", 10.0, "nasal", 1.6, 0.45, 0.25, 100.0, "fan", 20.0, 301),
        ("snr20_16_hvac", 16.0, "mouth", 1.8, 0.55, 0.35, 120.0, "hvac", 20.0, 302),
        ("snr20_22_both", 22.0, "nasal", 1.5, 0.40, 0.40, 160.0, "both", 20.0, 303),
        ("snr15_08_both", 8.0, "mouth", 2.0, 0.50, 0.30, 80.0, "both", 15.0, 304),
        ("snr15_14_fan", 14.0, "nasal", 1.6, 0.40, 0.45, 150.0, "fan", 15.0, 305),
        ("snr15_20_hvac", 20.0, "mouth", 1.7, 0.60, 0.25, 200.0, "hvac", 15.0, 306),
        ("snr10_10_hvac", 10.0, "nasal", 1.8, 0.45, 0.35, 120.0, "hvac", 10.0, 307),
        ("snr10_16_fan", 16.0, "mouth", 1.5, 0.50, 0.40, 160.0, "fan", 10.0, 308),
        ("snr10_24_both", 24.0, "nasal", 1.6, 0.40, 0.20, 180.0, "both", 10.0, 309),
        ("snr05_12_fan", 12.0, "nasal", 1.6, 0.45, 0.30, 120.0, "fan", 5.0, 310),
        ("snr05_18_hvac", 18.0, "mouth", 2.0, 0.55, 0.35, 160.0, "hvac", 5.0, 311),
        ("snr05_14_both", 14.0, "nasal", 1.7, 0.40, 0.45, 200.0, "both", 5.0, 312),
    ]
    for cid, rate, mode, ie, exg, rt60, hpf, nkind, snr, seed in snr_specs:
        scenarios.append(dict(
            id=cid, group="primary_breath", subset="moderate_snr_fan_hvac", kind="breath",
            params=dict(rate_bpm=rate, mode=mode, ie_ratio=ie, exhale_gain=exg,
                        rt60_s=rt60, hpf_hz=hpf, noise_kind=nkind, snr_db=snr, seed=seed),
        ))

    # A4. Equal-amplitude I:E symmetry trap (4 windows: 2 asymmetric I:E/spectrum, 2 strict 1:1)
    ie_specs = [
        ("eqamp_10_asym_ie16", "equal_amp_ie_asymmetric", 10.0, "nasal", 1.6, 1.0, False, 401),
        ("eqamp_16_asym_ie20", "equal_amp_ie_asymmetric", 16.0, "mouth", 2.0, 1.0, False, 402),
        ("eqamp_12_strict_1to1", "equal_amp_ie_strict_1to1", 12.0, "nasal", 1.0, 1.0, True, 403),
        ("eqamp_20_strict_1to1", "equal_amp_ie_strict_1to1", 20.0, "mouth", 1.0, 1.0, True, 404),
    ]
    for cid, sub, rate, mode, ie, exg, sym, seed in ie_specs:
        scenarios.append(dict(
            id=cid, group="primary_breath", subset=sub, kind="breath",
            params=dict(rate_bpm=rate, mode=mode, ie_ratio=ie, exhale_gain=exg,
                        symmetric_spectrum=sym, seed=seed),
        ))

    # A5. Changing breathing rate inside 60 s (4 windows)
    change_specs = [
        ("chg_08_to_14_clean", 8.0, 14.0, "nasal", 1.6, 0.45, 0.0, 0.0, None, None, 501),
        ("chg_14_to_20_clean", 14.0, 20.0, "mouth", 1.8, 0.55, 0.25, 120.0, None, None, 502),
        ("chg_10_to_20_snr10", 10.0, 20.0, "nasal", 1.6, 0.40, 0.30, 140.0, "fan", 10.0, 503),
        ("chg_20_to_10_snr10", 20.0, 10.0, "mouth", 1.7, 0.50, 0.35, 160.0, "both", 10.0, 504),
    ]
    for cid, r0, r1, mode, ie, exg, rt60, hpf, nkind, snr, seed in change_specs:
        scenarios.append(dict(
            id=cid, group="primary_breath", subset="changing_rate", kind="breath",
            params=dict(rate_bpm=r0, rate_end_bpm=r1, mode=mode, ie_ratio=ie, exhale_gain=exg,
                        rt60_s=rt60, hpf_hz=hpf, noise_kind=nkind, snr_db=snr, seed=seed),
        ))

    # --- B. Boundary / Failure-Mode Stress Probes (8 windows) ---
    # B1. 0 dB fan/HVAC noise floor (6 windows)
    zero_db_specs = [
        ("snr00_08_fan", 8.0, "nasal", 1.6, 0.45, 0.0, 120.0, "fan", 0.0, 601),
        ("snr00_12_both", 12.0, "nasal", 1.6, 0.45, 0.25, 120.0, "both", 0.0, 602),
        ("snr00_14_reverb_both", 14.0, "mouth", 1.8, 0.55, 0.50, 160.0, "both", 0.0, 603),
        ("snr00_16_fan", 16.0, "nasal", 1.5, 0.40, 0.20, 100.0, "fan", 0.0, 604),
        ("snr00_20_hvac", 20.0, "mouth", 1.8, 0.50, 0.30, 140.0, "hvac", 0.0, 605),
        ("snr00_24_both", 24.0, "nasal", 1.5, 0.40, 0.25, 180.0, "both", 0.0, 606),
    ]
    for cid, rate, mode, ie, exg, rt60, hpf, nkind, snr, seed in zero_db_specs:
        scenarios.append(dict(
            id=cid, group="stress_breath", subset="fan_0db_floor", kind="breath",
            params=dict(rate_bpm=rate, mode=mode, ie_ratio=ie, exhale_gain=exg,
                        rt60_s=rt60, hpf_hz=hpf, noise_kind=nkind, snr_db=snr, seed=seed),
        ))

    # B2. Quiet breathing + concurrent intermittent typing clicks (2 windows)
    for cid, rate, snr, seed in (("breath_clicks_12", 12.0, 8.0, 651), ("breath_clicks_18", 18.0, 6.0, 652)):
        scenarios.append(dict(
            id=cid, group="stress_breath", subset="breath_plus_clicks", kind="breath_plus_clicks",
            params=dict(rate_bpm=rate, click_snr_db=snr, seed=seed),
        ))

    # --- C. Primary Decoy Abstention Suite (36 windows) ---
    # C1. Spontaneous voiced speech-pause decoys (14 windows)
    speech_specs = [
        ("speech_08_m110_bp", 8.0, 110.0, True, 0.0, 80.0, None, None, 701),
        ("speech_10_f210_nb", 10.0, 210.0, False, 0.25, 120.0, None, None, 702),
        ("speech_12_m125_bp", 12.0, 125.0, True, 0.35, 160.0, "fan", 15.0, 703),
        ("speech_14_f195_nb", 14.0, 195.0, False, 0.45, 200.0, None, None, 704),
        ("speech_16_m135_bp", 16.0, 135.0, True, 0.50, 120.0, "both", 12.0, 705),
        ("speech_18_f225_nb", 18.0, 225.0, False, 0.30, 80.0, None, None, 706),
        ("speech_20_m115_bp", 20.0, 115.0, True, 0.60, 160.0, "hvac", 10.0, 707),
        ("speech_22_f185_nb", 22.0, 185.0, False, 0.20, 100.0, None, None, 708),
        ("speech_11_f205_bp", 11.0, 205.0, True, 0.40, 140.0, "fan", 8.0, 709),
        ("speech_13_m140_nb", 13.0, 140.0, False, 0.55, 180.0, "both", 10.0, 710),
        ("speech_15_f175_bp", 15.0, 175.0, True, 0.25, 120.0, None, None, 711),
        ("speech_17_m105_nb", 17.0, 105.0, False, 0.35, 200.0, "fan", 15.0, 712),
        ("speech_19_f230_bp", 19.0, 230.0, True, 0.45, 80.0, "hvac", 12.0, 713),
        ("speech_14_m155_nb", 14.0, 155.0, False, 0.60, 160.0, "both", 6.0, 714),
    ]
    for cid, pm, f0, bp, rt60, hpf, nkind, snr, seed in speech_specs:
        scenarios.append(dict(
            id=cid, group="primary_decoys", subset="spontaneous_speech", kind="speech_decoy",
            params=dict(pause_cycles_per_min=pm, pitch_hz=f0, breaths_in_pauses=bp,
                        rt60_s=rt60, hpf_hz=hpf, noise_kind=nkind, snr_db=snr, seed=seed),
        ))

    # C2. Laptop fan & HVAC colored noise decoys (12 windows)
    fan_specs = [
        ("decoy_fan_01", "fan", 0.03, 0.00, 0.0, 80.0, 801),
        ("decoy_fan_02", "fan", 0.06, 0.04, 0.25, 120.0, 802),
        ("decoy_fan_03", "fan", 0.08, 0.06, 0.50, 160.0, 803),
        ("decoy_fan_04", "fan", 0.04, 0.05, 0.35, 200.0, 804),
        ("decoy_hvac_01", "hvac", 0.05, 0.00, 0.0, 80.0, 805),
        ("decoy_hvac_02", "hvac", 0.07, 0.04, 0.40, 120.0, 806),
        ("decoy_hvac_03", "hvac", 0.04, 0.06, 0.60, 160.0, 807),
        ("decoy_hvac_04", "hvac", 0.06, 0.05, 0.20, 200.0, 808),
        ("decoy_both_01", "both", 0.05, 0.03, 0.30, 100.0, 809),
        ("decoy_both_02", "both", 0.08, 0.05, 0.45, 140.0, 810),
        ("decoy_both_03", "both", 0.03, 0.06, 0.55, 180.0, 811),
        ("decoy_both_04", "both", 0.06, 0.04, 0.20, 200.0, 812),
    ]
    for cid, nkind, lvl, drift, rt60, hpf, seed in fan_specs:
        scenarios.append(dict(
            id=cid, group="primary_decoys", subset="fan_hvac", kind="fan_decoy",
            params=dict(kind=nkind, level=lvl, drift=drift, rt60_s=rt60, hpf_hz=hpf, seed=seed),
        ))

    # C3. Keyboard typing click decoys (10 windows)
    click_specs = [
        ("decoy_click_steady_01", "steady", 0.002, 0.0, 80.0, None, None, 901),
        ("decoy_click_steady_02", "steady", 0.003, 0.30, 120.0, "fan", 12.0, 902),
        ("decoy_click_steady_03", "steady", 0.002, 0.45, 160.0, "both", 10.0, 903),
        ("decoy_click_burst_01", "bursty", 0.001, 0.0, 80.0, None, None, 904),
        ("decoy_click_burst_02", "bursty", 0.002, 0.25, 120.0, None, None, 905),
        ("decoy_click_burst_03", "bursty", 0.002, 0.40, 160.0, None, None, 906),
        ("decoy_click_burst_04", "bursty", 0.003, 0.55, 200.0, None, None, 907),
        ("decoy_click_burst_fan_01", "bursty", 0.002, 0.30, 120.0, "fan", 10.0, 908),
        ("decoy_click_burst_fan_02", "bursty", 0.002, 0.35, 160.0, "both", 8.0, 909),
        ("decoy_click_burst_fan_03", "bursty", 0.002, 0.20, 100.0, "hvac", 12.0, 910),
    ]
    for cid, pat, fl, rt60, hpf, nkind, snr, seed in click_specs:
        scenarios.append(dict(
            id=cid, group="primary_decoys", subset="typing_clicks", kind="click_decoy",
            params=dict(pattern=pat, floor_level=fl, rt60_s=rt60, hpf_hz=hpf,
                        noise_kind=nkind, snr_db=snr, seed=seed),
        ))

    # --- D. Adversarial Whispered Speech Probe (6 windows) ---
    whisper_specs = [
        ("whisper_fast_10", "fast", 10.0, 0.20, 100.0, 1001),
        ("whisper_fast_14", "fast", 14.0, 0.35, 140.0, 1002),
        ("whisper_fast_18", "fast", 18.0, 0.45, 180.0, 1003),
        ("whisper_slow_10", "slow", 10.0, 0.20, 100.0, 1004),
        ("whisper_slow_14", "slow", 14.0, 0.35, 140.0, 1005),
        ("whisper_slow_18", "slow", 18.0, 0.45, 180.0, 1006),
    ]
    for cid, tempo, pm, rt60, hpf, seed in whisper_specs:
        scenarios.append(dict(
            id=cid, group="whisper_probe", subset="whisper_" + tempo, kind="whisper_decoy",
            params=dict(tempo=tempo, pause_cycles_per_min=pm, rt60_s=rt60, hpf_hz=hpf, seed=seed),
        ))

    # --- E. Sanity & Contract Edge Cases (4 windows) ---
    scenarios.extend([
        dict(id="edge_silence", group="edge_cases", subset="edge", kind="edge", params=dict(mode="silence")),
        dict(id="edge_clipped", group="edge_cases", subset="edge", kind="edge", params=dict(mode="clipped")),
        dict(id="edge_short", group="edge_cases", subset="edge", kind="edge", params=dict(mode="short")),
        dict(id="edge_white", group="edge_cases", subset="edge", kind="edge", params=dict(mode="white")),
    ])

    return scenarios


def generate_scenario(spec):
    """Synthesize one scenario waveform and ground-truth dict from its locked spec."""
    kind = spec["kind"]
    p = spec["params"]

    if kind == "breath":
        x, truth = synth.quiet_breath(
            rate_bpm=p["rate_bpm"],
            mode=p["mode"],
            ie_ratio=p["ie_ratio"],
            exhale_gain=p["exhale_gain"],
            symmetric_spectrum=p.get("symmetric_spectrum", False),
            rate_end_bpm=p.get("rate_end_bpm"),
            seed=p["seed"],
        )
        x = synth.apply_room_chain(x, rt60_s=p.get("rt60_s", 0.0), hpf_hz=p.get("hpf_hz", 0.0))
        if p.get("noise_kind"):
            n = synth.fan_hvac_noise(kind=p["noise_kind"], seed=p["seed"] + 5000)
            if p.get("hpf_hz", 0.0) > 0.0:
                n = synth.highpass(n, p["hpf_hz"])
            x = synth.mix_at_snr(x, n, p["snr_db"])
        return x, truth

    if kind == "breath_plus_clicks":
        x, truth = synth.quiet_breath(rate_bpm=p["rate_bpm"], mode="nasal", ie_ratio=1.6,
                                      exhale_gain=0.45, seed=p["seed"])
        x = synth.apply_room_chain(x, rt60_s=0.25, hpf_hz=120.0)
        clicks = synth.typing_clicks(pattern="bursty", floor_level=0.0005, seed=p["seed"] + 5000)
        x = synth.mix_at_snr(x, clicks, p["click_snr_db"])
        return x, truth

    if kind == "speech_decoy":
        x = synth.spontaneous_speech_decoy(
            pause_cycles_per_min=p["pause_cycles_per_min"],
            pitch_hz=p["pitch_hz"],
            breaths_in_pauses=p["breaths_in_pauses"],
            seed=p["seed"],
        )
        x = synth.apply_room_chain(x, rt60_s=p.get("rt60_s", 0.0), hpf_hz=p.get("hpf_hz", 0.0))
        if p.get("noise_kind"):
            n = synth.fan_hvac_noise(kind=p["noise_kind"], seed=p["seed"] + 5000)
            if p.get("hpf_hz", 0.0) > 0.0:
                n = synth.highpass(n, p["hpf_hz"])
            x = synth.mix_at_snr(x, n, p["snr_db"])
        return x, dict(true_bpm=None)

    if kind == "fan_decoy":
        x = synth.fan_hvac_noise(kind=p["kind"], level=p["level"], drift=p["drift"], seed=p["seed"])
        x = synth.apply_room_chain(x, rt60_s=p.get("rt60_s", 0.0), hpf_hz=p.get("hpf_hz", 0.0))
        return x, dict(true_bpm=None)

    if kind == "click_decoy":
        x = synth.typing_clicks(pattern=p["pattern"], floor_level=p["floor_level"], seed=p["seed"])
        x = synth.apply_room_chain(x, rt60_s=p.get("rt60_s", 0.0), hpf_hz=p.get("hpf_hz", 0.0))
        if p.get("noise_kind"):
            n = synth.fan_hvac_noise(kind=p["noise_kind"], seed=p["seed"] + 5000)
            if p.get("hpf_hz", 0.0) > 0.0:
                n = synth.highpass(n, p["hpf_hz"])
            x = synth.mix_at_snr(x, n, p["snr_db"])
        return x, dict(true_bpm=None)

    if kind == "whisper_decoy":
        x = synth.whispered_speech_decoy(
            pause_cycles_per_min=p["pause_cycles_per_min"],
            tempo=p["tempo"],
            seed=p["seed"],
        )
        x = synth.apply_room_chain(x, rt60_s=p.get("rt60_s", 0.0), hpf_hz=p.get("hpf_hz", 0.0))
        return x, dict(true_bpm=None)

    if kind == "edge":
        mode = p["mode"]
        if mode == "silence":
            return [0.0] * synth.N_SAMPLES, dict(true_bpm=None, expected_reason="silence")
        if mode == "clipped":
            return [max(-1.0, min(1.0, v)) for v in waves.noise(60, 1.0, seed=11)], dict(
                true_bpm=None, expected_reason="clipped")
        if mode == "short":
            return waves.noise(2, 0.05, seed=12), dict(true_bpm=None, expected_reason="window_length")
        return waves.noise(60, 0.05, seed=13), dict(true_bpm=None, expected_reason="no_slow_cycle")

    raise ValueError(f"Unknown scenario kind: {kind}")


def _eval_scenario(spec):
    """Worker: synthesize one scenario and evaluate all three estimators through contract.py."""
    x, truth = generate_scenario(spec)
    per_est = {}
    for name in ESTIMATOR_NAMES:
        payload_bytes, parsed = estimators.summarize(x, name)
        desc = parsed["descriptors"]
        est_bpm = desc["slow_cycles_per_min"]
        err = None if (est_bpm is None or truth.get("true_bpm") is None) else est_bpm - truth["true_bpm"]
        doubled_or_halved = False
        if est_bpm is not None and truth.get("true_bpm"):
            tb = truth["true_bpm"]
            doubled_or_halved = abs(est_bpm - 2.0 * tb) <= 0.10 * (2.0 * tb) or abs(est_bpm - 0.5 * tb) <= 0.10 * (0.5 * tb)
        per_est[name] = dict(
            accepted=est_bpm is not None,
            est_bpm=est_bpm,
            slow_regularity=desc["slow_regularity"],
            reasons=parsed["reasons"],
            error_bpm=None if err is None else round(err, 3),
            abs_error_bpm=None if err is None else round(abs(err), 3),
            doubled_or_halved=doubled_or_halved,
            payload_len=len(payload_bytes),
            contract_valid=True,
        )
    return dict(
        id=spec["id"],
        group=spec["group"],
        subset=spec["subset"],
        true_bpm=truth.get("true_bpm"),
        expected_reason=truth.get("expected_reason"),
        results=per_est,
    )


def _summarize_breath(rows, est_name):
    n = len(rows)
    recs = [r["results"][est_name] for r in rows]
    acc = [r for r in recs if r["accepted"]]
    abs_errs = [r["abs_error_bpm"] for r in acc]
    dh = sum(1 for r in acc if r["doubled_or_halved"])
    if abs_errs:
        mae = math.fsum(abs_errs) / len(abs_errs)
        rmse = math.sqrt(math.fsum(e * e for e in abs_errs) / len(abs_errs))
        med = acoustic.percentile(abs_errs, 0.5)
        mx = max(abs_errs)
    else:
        mae = rmse = med = mx = None
    return dict(
        n=n,
        accepted=len(acc),
        coverage_pct=round(100.0 * len(acc) / n, 1) if n else 0.0,
        mae_bpm=None if mae is None else round(mae, 3),
        rmse_bpm=None if rmse is None else round(rmse, 3),
        median_ae_bpm=None if med is None else round(med, 3),
        max_ae_bpm=None if mx is None else round(mx, 3),
        doubled_or_halved=dh,
        doubled_or_halved_pct=round(100.0 * dh / len(acc), 1) if acc else 0.0,
    )


def _summarize_decoys(rows, est_name):
    n = len(rows)
    recs = [r["results"][est_name] for r in rows]
    fa = sum(1 for r in recs if r["accepted"])
    reason_counts = {}
    for r in recs:
        key = "+".join(r["reasons"]) if r["reasons"] else "accepted"
        reason_counts[key] = reason_counts.get(key, 0) + 1
    return dict(
        n=n,
        false_accepts=fa,
        false_accept_rate_pct=round(100.0 * fa / n, 1) if n else 0.0,
        reason_counts=reason_counts,
    )


def run(workers=None):
    """Run the full locked prospective synthetic bench and return the structured report."""
    scenarios = build_scenarios()
    if workers is None:
        workers = int(os.environ.get("MIRRXOR_WORKERS", "1"))
    if workers <= 1:
        rows = [_eval_scenario(s) for s in scenarios]
    else:
        with ProcessPoolExecutor(min(workers, 2, os.cpu_count() or 1)) as pool:
            rows = list(pool.map(_eval_scenario, scenarios))

    primary_breath = [r for r in rows if r["group"] == "primary_breath"]
    stress_breath = [r for r in rows if r["group"] == "stress_breath"]
    primary_decoys = [r for r in rows if r["group"] == "primary_decoys"]
    whisper_probe = [r for r in rows if r["group"] == "whisper_probe"]
    edge_cases = [r for r in rows if r["group"] == "edge_cases"]

    catalogue = verify.attacks()
    attacks_accepted = sum(verify.accepted(d) for d in catalogue.values())
    all_contract_valid = all(
        r["results"][e]["contract_valid"] for r in rows for e in ESTIMATOR_NAMES
    )

    est_summary = {}
    for name in ESTIMATOR_NAMES:
        pb = _summarize_breath(primary_breath, name)
        pb_subsets = {}
        for sub in ("clean_quiet", "reverb_hpf", "moderate_snr_fan_hvac",
                    "equal_amp_ie_asymmetric", "equal_amp_ie_strict_1to1", "changing_rate"):
            pb_subsets[sub] = _summarize_breath([r for r in primary_breath if r["subset"] == sub], name)

        # Also compute primary_breath excluding strict 1:1 physical symmetry trap for diagnostic clarity
        pb_no_strict = _summarize_breath(
            [r for r in primary_breath if r["subset"] != "equal_amp_ie_strict_1to1"], name
        )

        st_subsets = {}
        for sub in ("fan_0db_floor", "breath_plus_clicks"):
            st_subsets[sub] = _summarize_breath([r for r in stress_breath if r["subset"] == sub], name)

        pd = _summarize_decoys(primary_decoys, name)
        pd_subsets = {}
        for sub in ("spontaneous_speech", "fan_hvac", "typing_clicks"):
            pd_subsets[sub] = _summarize_decoys([r for r in primary_decoys if r["subset"] == sub], name)

        wp = _summarize_decoys(whisper_probe, name)
        wp_subsets = {}
        for sub in ("whisper_fast", "whisper_slow"):
            wp_subsets[sub] = _summarize_decoys([r for r in whisper_probe if r["subset"] == sub], name)

        pd_plus_wp = _summarize_decoys(primary_decoys + whisper_probe, name)

        edge_summary = {
            r["id"]: dict(
                accepted=r["results"][name]["accepted"],
                reasons=r["results"][name]["reasons"],
                expected_reason=r["expected_reason"],
            )
            for r in edge_cases
        }

        g_acc = (pb["mae_bpm"] is not None and pb["mae_bpm"] <= 1.0 and pb["coverage_pct"] >= 80.0)
        g_abst = pd["false_accept_rate_pct"] <= 5.0
        g_cont = all_contract_valid and attacks_accepted == 0

        est_summary[name] = dict(
            gates=dict(
                G_ACC_pass=g_acc,
                G_ABST_pass=g_abst,
                G_CONT_pass=g_cont,
                all_primary_gates_pass=g_acc and g_abst and g_cont,
            ),
            primary_breath=pb,
            primary_breath_excluding_strict_1to1=pb_no_strict,
            primary_breath_subsets=pb_subsets,
            stress_breath_subsets=st_subsets,
            primary_decoys=pd,
            primary_decoy_subsets=pd_subsets,
            whisper_probe=wp,
            whisper_probe_subsets=wp_subsets,
            decoys_plus_whisper=pd_plus_wp,
            edge_cases=edge_summary,
        )

    return dict(
        schema=contract.SCHEMA,
        task="quiet_breathing",
        source="synthetic",
        scenario_counts=dict(
            primary_breath=len(primary_breath),
            stress_breath=len(stress_breath),
            primary_decoys=len(primary_decoys),
            whisper_probe=len(whisper_probe),
            edge_cases=len(edge_cases),
            total=len(rows),
        ),
        contract_audit=dict(
            total_payloads_exported=len(rows) * len(ESTIMATOR_NAMES),
            all_passed_contract_check=all_contract_valid,
            transcript_or_word_leaks=0 if (all_contract_valid and attacks_accepted == 0) else 1,
            verify_attacks_tested=len(catalogue),
            verify_attacks_accepted=attacks_accepted,
            capacity_bits_per_payload=round(contract.capacity_bits("quiet_breathing"), 1),
        ),
        estimators=est_summary,
        per_scenario=rows,
    )


def main():
    report = run()
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if sys.argv[1:] == ["--write"]:
        RESULTS.write_text(text, encoding="utf-8")
    # Print compact summary table to stdout unless --json is requested
    if "--json" in sys.argv[1:]:
        print(text, end="")
        return
    print("Synthetic Quiet-Breath Bench Summary (contract-validated outputs):")
    print(f"Scenarios: {report['scenario_counts']} | Contract leaks: {report['contract_audit']['transcript_or_word_leaks']}")
    for name, s in report["estimators"].items():
        pb = s["primary_breath"]
        pb_ns = s["primary_breath_excluding_strict_1to1"]
        pd = s["primary_decoys"]
        wp = s["whisper_probe"]
        f0 = s["stress_breath_subsets"]["fan_0db_floor"]
        print(
            f"  {name:20s} | primary MAE={pb['mae_bpm']} (excl 1:1={pb_ns['mae_bpm']}) cov={pb['coverage_pct']}% "
            f"| decoys FA={pd['false_accepts']}/{pd['n']} ({pd['false_accept_rate_pct']}%) "
            f"| whisper FA={wp['false_accepts']}/{wp['n']} ({wp['false_accept_rate_pct']}%) "
            f"| 0dB MAE={f0['mae_bpm']} cov={f0['coverage_pct']}% "
            f"| gates={s['gates']}"
        )


if __name__ == "__main__":
    main()
