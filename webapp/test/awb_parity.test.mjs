import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import {
  ModelRuntime,
  computeAwbStepMetrics,
  detectAwbStep,
  detectBuiltinAwbStep,
} from "../public/model_runtime.mjs";

const REPO_ROOT = resolve(import.meta.dirname, "../..");
const VENV_PY = join(REPO_ROOT, "../.venv/bin/python");
const PYTHON_BIN = existsSync(VENV_PY) ? VENV_PY : "python3";

let HAS_NUMPY = false;
try {
  execFileSync(PYTHON_BIN, ["-c", "import numpy"], { stdio: "ignore" });
  HAS_NUMPY = true;
} catch {
  HAS_NUMPY = false;
}

let cachedSuite = null;

function loadPythonParitySuite() {
  if (cachedSuite) return cachedSuite;
  const workDir = mkdtempSync(join(tmpdir(), "mx-awb-parity-"));
  const outPath = join(workDir, "awb_parity_ref.json");
  const pyScript = `
import json, math, pathlib, sys
import numpy as np

sys.path.insert(0, ${JSON.stringify(REPO_ROOT)})
from macpulse.features import (
    BPM,
    _AWB_EDGE_LIMITS,
    _AWB_SCALES,
    _AWB_W_EDGE,
    _MAD_TO_STD_DIFF,
    _ramp_cancelled_step_3d,
    detect_awb_step,
)

def clean_list(arr):
    out = arr.tolist()
    def _rec(x):
        if isinstance(x, list):
            return [_rec(v) for v in x]
        return None if (isinstance(x, float) and not math.isfinite(x)) else x
    return _rec(out)

def awb_metrics_py(rgb):
    arr = np.asarray(rgb, dtype=np.float64)
    t_len = arr.shape[0]
    log_rgb = np.log(np.maximum(arr, 1.0))
    ch = np.empty((t_len, 4, 3), dtype=np.float64)
    ch[:, 0, :] = log_rgb[:, :, 0] - log_rgb[:, :, 1]
    ch[:, 1, :] = log_rgb[:, :, 2] - log_rgb[:, :, 1]
    ch[:, 2, :] = log_rgb[:, :, 0] - log_rgb[:, :, 2]
    ch[:, 3, :] = log_rgb[:, :, 1]
    d1 = ch[1:] - ch[:-1]
    s1 = np.median(np.abs(d1 - np.median(d1, axis=0, keepdims=True)), axis=0) / _MAD_TO_STD_DIFF
    if t_len >= 4:
        d2 = ch[2:] - ch[:-2]
        s2 = np.median(np.abs(d2 - np.median(d2, axis=0, keepdims=True)), axis=0) / _MAD_TO_STD_DIFF
    else:
        s2 = s1
    sigma = np.maximum(np.maximum(s1, s2), 1e-4)
    cs = np.zeros((t_len + 1, 4, 3), dtype=np.float64)
    np.cumsum(ch, axis=0, out=cs[1:])
    scales = []
    for w, _ in _AWB_SCALES:
        m = (cs[w:] - cs[:-w]) * (1.0 / float(w))
        step = _ramp_cancelled_step_3d(m, w)
        scales.append({
            "w": w,
            "step_f32": step.astype(np.float32).ravel().tolist(),
            "step_f64_sample": step.ravel()[::17].tolist(),
        })
    w_e = _AWB_W_EDGE
    w_min = _AWB_SCALES[0][0]
    left = np.arange(w_e, min(w_min + 1, t_len - w_e + 1))
    right = np.arange(max(w_e, t_len - w_min), t_len - w_e + 1)
    e_idx = np.unique(np.concatenate([left, right]))
    m_e = (cs[w_e:, :3, :] - cs[:-w_e, :3, :]) * (1.0 / float(w_e))
    step_e = m_e[e_idx] - m_e[e_idx - w_e]
    return {
        "sigma_f32": sigma.astype(np.float32).ravel().tolist(),
        "sigma_f64": sigma.ravel().tolist(),
        "scales": scales,
        "edge_f32": step_e.astype(np.float32).ravel().tolist(),
        "edge_f64": step_e.ravel().tolist(),
    }

rng = np.random.default_rng(20261229)
N = 600
T = np.arange(N, dtype=np.float64) / 30.0
BASE = np.array([[164.0, 122.0, 96.0], [158.0, 118.0, 92.0], [162.0, 120.0, 94.0]], dtype=np.float64)
DARK = np.array([[78.0, 56.0, 44.0], [74.0, 53.0, 41.0], [76.0, 55.0, 43.0]], dtype=np.float64)

def clean_pulse(base=BASE, bpm=76.0, amp=0.006, noise=0.18, seed_offset=0):
    r = np.random.default_rng(70000 + seed_offset)
    w = np.sin(2.0 * np.pi * (bpm / 60.0) * T + r.uniform(0, 6.28))
    u = np.array([-0.28, -0.84, -0.46])
    u /= np.linalg.norm(u)
    rgb = np.broadcast_to(base, (N, 3, 3)).copy()
    for roi in range(3):
        rgb[:, roi, :] *= (1.0 + amp * w[:, None] * u[None, :])
    rgb += r.normal(0.0, noise, (N, 3, 3))
    return rgb

groups = {
    "awb_steps": [],
    "edge_steps": [],
    "hunting_illum": [],
    "flushing_ramps": [],
    "vfr_jitter": [],
    "boundary_snr": [],
    "dark_short_clamp_nan": [],
}

def add(group, name, rgb):
    groups[group].append({
        "name": name,
        "py": bool(detect_awb_step(rgb)),
        "rgb": clean_list(rgb),
    })

# 1. AWB step & color-temperature cases (16)
for idx, (label, ch_idx, factor, rois, pos) in enumerate([
    ("step_pos_rg_3roi", 0, 1.045, [0, 1, 2], 300),
    ("step_neg_rg_3roi", 0, 1.0 / 1.045, [0, 1, 2], 240),
    ("step_pos_bg_3roi", 2, 1.045, [0, 1, 2], 360),
    ("step_neg_bg_2roi", 2, 1.0 / 1.05, [0, 2], 180),
    ("step_pos_rb_3roi", 0, 1.03, [0, 1, 2], 420),
    ("step_pos_g_3roi", 1, 1.05, [0, 1, 2], 290),
    ("step_neg_g_2roi", 1, 1.0 / 1.055, [1, 2], 310),
    ("step_w10_slow_3roi", 0, 1.032, [0, 1, 2], 260),
    ("step_color_temp_warm", None, 1.035, [0, 1, 2], 300),
    ("step_color_temp_cool", None, 1.0 / 1.035, [0, 1], 300),
    ("subthreshold_rg_3roi", 0, 1.012, [0, 1, 2], 300),
    ("subthreshold_g_3roi", 1, 1.015, [0, 1, 2], 300),
    ("single_roi_large_r", 0, 1.18, [0], 300),
    ("single_roi_large_g", 1, 1.18, [2], 300),
    ("opposite_sign_2roi_r", None, 1.09, [0, 1], 300),
    ("clean_pulse_baseline", None, 1.0, [], 300),
]):
    rgb = clean_pulse(seed_offset=100 + idx)
    if label == "step_color_temp_warm":
        rgb[pos:, rois, 0] *= factor
        rgb[pos:, rois, 2] /= factor
    elif label == "step_color_temp_cool":
        rgb[pos:, rois, 0] *= factor
        rgb[pos:, rois, 2] /= factor
    elif label == "opposite_sign_2roi_r":
        rgb[pos:, 0, 0] *= factor
        rgb[pos:, 1, 0] /= factor
    elif label == "step_w10_slow_3roi":
        # 5-frame linear transition: diluted at w=6, caught at w=10
        ramp = np.linspace(1.0, factor, 6)
        for k, f in enumerate(ramp):
            rgb[pos + k, rois, ch_idx] *= f
        rgb[pos + 6 :, rois, ch_idx] *= factor
    elif ch_idx is not None:
        rgb[pos:, rois, ch_idx] *= factor
    add("awb_steps", label, rgb)

# 2. Edge-step guard w=3 (12)
for idx, (pos, ch_idx, factor, rois) in enumerate([
    (3, 0, 1.08, [0, 1, 2]),
    (4, 2, 1.08, [0, 1]),
    (5, 0, 1.0 / 1.08, [1, 2]),
    (6, 2, 1.0 / 1.08, [0, 1, 2]),
    (594, 0, 1.08, [0, 1, 2]),
    (595, 2, 1.0 / 1.08, [0, 2]),
    (596, 0, 1.08, [0, 1]),
    (597, 2, 1.08, [0, 1, 2]),
    (3, 0, 1.02, [0, 1, 2]),      # sub-threshold edge step
    (596, 0, 1.12, [0]),          # single ROI edge step (no quorum)
    (4, 1, 1.045, [0, 1, 2]),     # ln(G) also shifts ln(R/G) and ln(B/G)
    (597, 0, 1.0 / 1.075, [0, 1, 2]),
]):
    rgb = clean_pulse(seed_offset=200 + idx, noise=0.12)
    rgb[pos:, rois, ch_idx] *= factor
    add("edge_steps", f"edge_t{pos}_ch{ch_idx}_{idx}", rgb)

# 3. AWB hunting & periodic / smoothed-shared illumination (10)
for idx, (kind, hz, amp) in enumerate([
    ("hunt_sine_low", 0.5, 0.012),
    ("hunt_sine_mid", 0.9, 0.028),
    ("hunt_sine_high", 1.5, 0.042),
    ("hunt_sine_fast", 2.2, 0.055),
    ("hunt_triangle", 0.85, 0.035),
    ("periodic_illum_mild", 1.1, 0.018),
    ("periodic_illum_strong", 1.3, 0.048),
    ("smix30_shared", 0.0, 0.032),
    ("smix50_shared", 0.0, 0.045),
    ("smix60_shared", 0.0, 0.060),
]):
    r = np.random.default_rng(300 + idx)
    rgb = clean_pulse(seed_offset=300 + idx, amp=0.003 if kind.startswith("smix") else 0.005)
    if kind.startswith("hunt_sine"):
        osc = amp * np.sin(2.0 * np.pi * hz * T)
        rgb[:, :, 0] *= np.exp(osc)[:, None]
        rgb[:, :, 2] *= np.exp(-osc)[:, None]
    elif kind == "hunt_triangle":
        tri = 2.0 * np.abs(2.0 * ((hz * T) % 1.0) - 1.0) - 1.0
        rgb[:, :, 0] *= np.exp(amp * tri)[:, None]
        rgb[:, :, 2] *= np.exp(-amp * tri)[:, None]
    elif kind.startswith("periodic_illum"):
        w = amp * np.sin(2.0 * np.pi * hz * T)
        rgb *= (1.0 + w[:, None, None])
    else:
        # Boxcar-smoothed shared chromatic noise (like neg_smix30/50/60)
        raw = r.normal(0.0, 1.0, (N, 3))
        sm = np.stack([np.convolve(raw[:, c], np.ones(9) / 9.0, mode="same") for c in range(3)], axis=1)
        sm /= np.maximum(sm.std(axis=0, keepdims=True), 1e-9)
        rgb *= (1.0 + amp * sm[:, None, :])
    add("hunting_illum", kind, rgb)

# 4. Flushing & monotonic ramps (10)
for idx, (label, slope, extra_step) in enumerate([
    ("flush_slow_rg", 0.0004, 0.0),
    ("flush_med_rg", 0.0012, 0.0),
    ("flush_fast_rg", 0.0028, 0.0),
    ("flush_very_fast_rg", 0.0050, 0.0),
    ("flush_neg_blanch", -0.0020, 0.0),
    ("flush_g_exposure_ramp", 0.0018, 0.0),
    ("flush_all_rgb_ramp", 0.0025, 0.0),
    ("flush_with_pulse", 0.0015, 0.0),
    ("flush_plus_small_step", 0.0012, 0.015),
    ("flush_plus_big_step", 0.0012, 0.055),
]):
    rgb = clean_pulse(seed_offset=400 + idx, noise=0.14)
    ramp = np.exp(slope * np.arange(N))
    if "g_exposure" in label:
        rgb[:, :, 1] *= ramp[:, None]
    elif "all_rgb" in label:
        rgb *= ramp[:, None, None]
    else:
        rgb[:, :, 0] *= ramp[:, None]
    if extra_step > 0.0:
        rgb[300:, :, 0] *= math.exp(extra_step)
    add("flushing_ramps", label, rgb)

# 5. VFR frame duplication & jitter (10)
for idx, (label, dup, step_factor) in enumerate([
    ("vfr_dup2_clean", 2, 1.0),
    ("vfr_dup2_step_small", 2, 1.028),
    ("vfr_dup2_step_large", 2, 1.060),
    ("vfr_dup3_clean", 3, 1.0),
    ("vfr_dup3_step_large", 3, 1.065),
    ("vfr_irregular_clean", 0, 1.0),
    ("vfr_irregular_step", 0, 1.055),
    ("vfr_noisy_dup2_clean", 2, 1.0),
    ("vfr_noisy_dup2_step", 2, 1.08),
    ("vfr_quantized_8bit_clean", 2, 1.0),
]):
    noise = 0.65 if "noisy" in label else 0.25
    rgb = clean_pulse(seed_offset=500 + idx, noise=noise)
    if dup > 0:
        for i in range(0, N, dup):
            rgb[i : i + dup] = rgb[i]
    else:
        # Irregular 18..28 fps capture resampled to 30 Hz
        r = np.random.default_rng(550 + idx)
        dt = r.uniform(1.0 / 28.0, 1.0 / 16.0, 420)
        ts = np.cumsum(dt)
        ts = ts[ts <= 20.0]
        src = np.stack([np.interp(ts, T, rgb[:, roi, c]) for roi in range(3) for c in range(3)], axis=1)
        rgb = np.stack([np.interp(T, ts, src[:, k]) for k in range(9)], axis=1).reshape(N, 3, 3)
    if "quantized" in label:
        rgb = np.round(rgb)
    if step_factor != 1.0:
        rgb[300:, :, 0] *= step_factor
    add("vfr_jitter", label, rgb)

# 6. Exact threshold boundary & SNR-adaptive probes (12)
for idx, (delta, noise, rois) in enumerate([
    (0.0195, 0.0, [0, 1, 2]),
    (0.0205, 0.0, [0, 1, 2]),
    (0.0215, 0.0, [0, 1, 2]),
    (0.0225, 0.0, [0, 1, 2]),
    (0.0295, 0.0, [0, 1, 2]),
    (0.0305, 0.0, [0, 1, 2]),
    (0.0345, 0.0, [0, 1, 2]),
    (0.0355, 0.0, [0, 1, 2]),
    (0.0350, 1.8, [0, 1, 2]),  # elevated noise raises z*sigma above abs limit
    (0.0950, 1.8, [0, 1, 2]),  # clears elevated 3-ROI threshold
    (0.0450, 1.2, [0, 1]),     # 2-ROI needs higher z=4.6
    (0.1100, 1.2, [0, 1]),     # clears elevated 2-ROI threshold
]):
    r = np.random.default_rng(600 + idx)
    rgb = np.broadcast_to(BASE, (N, 3, 3)).copy()
    if noise > 0.0:
        rgb += r.normal(0.0, noise, (N, 3, 3))
    rgb[300:, rois, 0] *= math.exp(delta)
    add("boundary_snr", f"bound_d{delta}_n{noise}_r{len(rois)}_{idx}", rgb)

# 7. Dark skin, <1.0 clamp, short windows, NaN/Inf (14)
add("dark_short_clamp_nan", "dark_skin_clean", clean_pulse(base=DARK, amp=0.004, noise=0.12, seed_offset=701))
dark_step = clean_pulse(base=DARK, amp=0.004, noise=0.12, seed_offset=702)
dark_step[300:, :, 0] *= 1.045
add("dark_short_clamp_nan", "dark_skin_step", dark_step)

clamp0 = np.full((N, 3, 3), 0.25)
clamp0[300:, :, 0] = 0.95  # both clamped to 1.0
add("dark_short_clamp_nan", "clamp_below_1_flat", clamp0)

clamp1 = np.full((N, 3, 3), -2.0)
clamp1[300:, :, 0] = 1.5   # 1.0 -> 1.5 triggers
add("dark_short_clamp_nan", "clamp_neg_to_above_1_step", clamp1)

for tlen in [1, 3, 5, 6, 10, 15, 17, 39]:
    rgb_s = np.broadcast_to(BASE, (tlen, 3, 3)).copy() + rng.normal(0.0, 0.08, (tlen, 3, 3))
    if tlen in (6, 15, 39):
        rgb_s[tlen // 2 :, :, 0] *= 1.12
    add("dark_short_clamp_nan", f"short_t{tlen}", rgb_s)

nan_rgb = clean_pulse(seed_offset=750)
nan_rgb[123, 1, 2] = float("nan")
add("dark_short_clamp_nan", "fail_closed_nan", nan_rgb)

inf_rgb = clean_pulse(seed_offset=751)
inf_rgb[456, 2, 0] = float("inf")
add("dark_short_clamp_nan", "fail_closed_inf", inf_rgb)

# 8. Detailed numerical metrics reference (6 diverse windows)
metric_cases = []
for label, rgb in [
    ("num_clean", clean_pulse(seed_offset=801)),
    ("num_stepped", groups["awb_steps"][0]["rgb"]),
    ("num_hunting", groups["hunting_illum"][2]["rgb"]),
    ("num_flushing", groups["flushing_ramps"][2]["rgb"]),
    ("num_vfr", groups["vfr_jitter"][1]["rgb"]),
    ("num_dark", clean_pulse(base=DARK, seed_offset=806)),
]:
    arr = np.asarray(rgb, dtype=np.float64)
    metric_cases.append({
        "name": label,
        "rgb": clean_list(arr),
        "py": bool(detect_awb_step(arr)),
        "metrics": awb_metrics_py(arr),
    })

# 9. End-to-end temporal_conv1d reference (32 mixed cases mirroring mirrxor-browser-v1 parity block)
# Build a deterministic lightweight 3-layer dilated Conv1D + GELU + Conv1D + ReLU + Conv1D(1x1) + freq_head bundle
rng_w = np.random.default_rng(314159)
w1 = np.zeros((4, 9, 5), dtype=np.float32)
# Channel 0 emphasizes green pulse across all 3 ROIs (ch 1, 4, 7) with mild red/blue suppression
for k in range(5):
    for g_ch in (1, 4, 7):
        w1[0, g_ch, k] = np.float32(0.18)
    for r_ch in (0, 3, 6):
        w1[0, r_ch, k] = np.float32(-0.06)
    for b_ch in (2, 5, 8):
        w1[0, b_ch, k] = np.float32(-0.06)
w1[1:] = rng_w.normal(0.0, 0.04, size=(3, 9, 5)).astype(np.float32)
w2 = rng_w.normal(0.0, 0.05, size=(4, 4, 3)).astype(np.float32)
w2[0, 0, 1] = np.float32(0.9)
w3 = np.array([[[1.0]], [[0.15]], [[-0.1]], [[0.08]]], dtype=np.float32).transpose(1, 0, 2)  # (1, 4, 1)

def conv1d_f32(x, w, pad, dil):
    in_c, in_len = x.shape
    out_c, _, k_size = w.shape
    eff_k = (k_size - 1) * dil + 1
    out_len = (in_len + 2 * pad - eff_k) + 1
    out = np.zeros((out_c, out_len), dtype=np.float32)
    for oc in range(out_c):
        for ot in range(out_len):
            acc = np.float32(0.0)
            base_t = ot - pad
            for ic in range(in_c):
                for k in range(k_size):
                    it = base_t + k * dil
                    if 0 <= it < in_len:
                        acc = np.float32(acc + np.float32(x[ic, it] * w[oc, ic, k]))
            out[oc, ot] = acc
    return out

def gelu_tanh_f32(x):
    x64 = x.astype(np.float64)
    c = math.sqrt(2.0 / math.pi) * (x64 + 0.044715 * x64 * x64 * x64)
    return (0.5 * x64 * (1.0 + np.tanh(c))).astype(np.float32)

HANN_600 = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(600, dtype=np.float64) / 599.0)

def estimate_conv1d_py(rgb):
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.shape != (600, 3, 3) or not np.all(np.isfinite(arr)) or np.any(arr < 0.0) or np.any(arr > 255.0):
        return {"bpm": None, "reason": "non_finite_input", "trace": []}
    if detect_awb_step(arr):
        return {"bpm": None, "reason": "awb_step", "trace": []}
    x = np.empty((9, 600), dtype=np.float32)
    for r in range(3):
        for c in range(3):
            col = arr[:, r, c]
            m = max(1.0, float(col.mean()))
            x[r * 3 + c] = (col / m - 1.0).astype(np.float32)
    h = gelu_tanh_f32(conv1d_f32(x, w1, pad=2, dil=1))
    h = np.maximum(conv1d_f32(h, w2, pad=2, dil=2), np.float32(0.0))
    wave_f32 = conv1d_f32(h, w3, pad=0, dil=1)[0]
    wave = wave_f32.astype(np.float64)
    amp = float(np.std(wave))
    if amp < 1e-6:
        return {"bpm": None, "reason": "weak_signal", "trace": []}
    win = (wave - float(wave.mean())) * HANN_600
    fft = np.fft.rfft(win, n=1800)
    p = fft.real * fft.real + fft.imag * fft.imag
    denom = max(1e-15, float(p[42:181].sum()))
    p = p / denom
    seg_all = p[30:211]
    strongest_all = 30 + int(np.argmax(seg_all))
    max_all = float(seg_all[strongest_all - 30])
    seg_band = p[42:181]
    best_bpm = 42 + int(np.argmax(seg_band))
    best_pow = float(seg_band[best_bpm - 42])
    if (strongest_all < 42 or strongest_all > 180) and max_all > best_pow * 1.1:
        return {"bpm": None, "reason": "outside_band", "trace": []}
    rival = max((float(p[k]) for k in range(42, 181) if abs(k - best_bpm) > 10), default=0.0)
    if best_bpm < 55 or best_bpm > 165:
        return {"bpm": None, "reason": "outside_band", "trace": []}
    if best_pow < 1.5 * rival or best_pow < 0.08:
        return {"bpm": None, "reason": "weak_signal", "trace": []}
    norm_trace = [max(-1.0, min(1.0, float(v) / (3.0 * amp))) for v in wave]
    return {"bpm": int(best_bpm), "reason": None, "trace": norm_trace}

# Build 32 end-to-end cases explicitly including the 6/32 divergence regimes:
#   - smooth common-mode exposure drift (tripped detectBuiltinAwbStep w=30 but ramp-cancelled in detectAwbStep)
#   - ln(B/G) steps, w=3 edge steps, and smix/shared-band bursts (missed by detectBuiltinAwbStep, caught by detectAwbStep)
e2e_raw = []
for i in range(10):
    bpm = 64.0 + i * 7.0
    base = DARK if i in (4, 5) else BASE
    rgb = clean_pulse(base=base, bpm=bpm, amp=0.006, noise=0.22, seed_offset=900 + i)
    if i in (2, 6, 7):
        # Smooth common-mode exposure drift (tripped detectBuiltinAwbStep w=30 without being a step)
        drift = 0.045 * np.sin(2.0 * np.pi * 0.16 * T + i)
        rgb *= (1.0 + drift[:, None, None])
    e2e_raw.append((f"e2e_pos_{i}", rgb))
# 6 smix / shared-band / periodic-illum negatives
for k in range(5, 10):
    e2e_raw.append((f"e2e_neg_{groups['hunting_illum'][k]['name']}", np.asarray(groups["hunting_illum"][k]["rgb"])))
e2e_raw.append(("e2e_neg_hunt_mid", np.asarray(groups["hunting_illum"][1]["rgb"])))
# 6 flushing / VFR / ln(B/G) cases (keep camera RGB within [0, 255] so AWB parity is exercised)
for idx in (0, 4, 9):
    arr_f = np.asarray(groups["flushing_ramps"][idx]["rgb"], dtype=np.float64).copy()
    max_v = float(arr_f.max())
    if max_v > 245.0:
        arr_f *= 240.0 / max_v
    e2e_raw.append((f"e2e_{groups['flushing_ramps'][idx]['name']}", arr_f))
for idx in (0, 2, 6):
    e2e_raw.append((f"e2e_{groups['vfr_jitter'][idx]['name']}", np.asarray(groups["vfr_jitter"][idx]["rgb"])))
# 4 edge steps (w=3 guard, missed by detectBuiltinAwbStep)
for idx in (0, 1, 4, 5):
    e2e_raw.append((f"e2e_{groups['edge_steps'][idx]['name']}", np.asarray(groups["edge_steps"][idx]["rgb"])))
# 4 standard AWB steps (including ln(B/G) & w=6/w=10) + 2 NaN/Inf
for idx in (0, 2, 3, 8):
    e2e_raw.append((f"e2e_{groups['awb_steps'][idx]['name']}", np.asarray(groups["awb_steps"][idx]["rgb"])))
e2e_raw.append(("e2e_nan", nan_rgb))
e2e_raw.append(("e2e_inf", inf_rgb))

assert len(e2e_raw) == 32
e2e_cases = []
for name, rgb in e2e_raw:
    res = estimate_conv1d_py(rgb)
    e2e_cases.append({
        "name": name,
        "rgb": clean_list(rgb),
        "py_bpm": res["bpm"],
        "py_reason": res["reason"],
        "py_trace": res["trace"],
    })

manifest = {
    "format": "mirrxor-browser-weights-v1",
    "architecture": "temporal_conv1d",
    "name": "AWB Parity Conv1D",
    "version": "1.0.0-test",
    "layers": [
        {"type": "conv1d", "in_channels": 9, "out_channels": 4, "kernel_size": 5, "padding": 2, "dilation": 1, "weight": "c1.weight"},
        {"type": "gelu"},
        {"type": "conv1d", "in_channels": 4, "out_channels": 4, "kernel_size": 3, "padding": 2, "dilation": 2, "weight": "c2.weight"},
        {"type": "relu"},
        {"type": "conv1d", "in_channels": 4, "out_channels": 1, "kernel_size": 1, "padding": 0, "dilation": 1, "weight": "c3.weight"},
        {"type": "freq_head", "mode": "waveform"},
    ],
    "tensors": {
        "c1.weight": {"shape": [4, 9, 5], "dtype": "float32", "data": w1.ravel().tolist()},
        "c2.weight": {"shape": [4, 4, 3], "dtype": "float32", "data": w2.ravel().tolist()},
        "c3.weight": {"shape": [1, 4, 1], "dtype": "float32", "data": w3.ravel().tolist()},
    },
}

pathlib.Path(${JSON.stringify(outPath)}).write_text(json.dumps({
    "groups": groups,
    "metric_cases": metric_cases,
    "e2e_manifest": manifest,
    "e2e_cases": e2e_cases,
}))
`;
  try {
    execFileSync(PYTHON_BIN, ["-c", pyScript], { stdio: "pipe" });
    cachedSuite = JSON.parse(readFileSync(outPath, "utf8"));
  } finally {
    rmSync(workDir, { recursive: true, force: true });
  }
  return cachedSuite;
}

function assertGroupExactParity(t, groupName, minCases) {
  if (!HAS_NUMPY) {
    t.skip("NumPy unavailable in Python environment");
    return;
  }
  const suite = loadPythonParitySuite();
  const cases = suite.groups[groupName];
  assert.ok(cases.length >= minCases, `expected >= ${minCases} cases in ${groupName}, got ${cases.length}`);
  const mismatches = [];
  for (const c of cases) {
    const js = detectAwbStep(c.rgb);
    if (js !== c.py) mismatches.push({ name: c.name, py: c.py, js });
  }
  assert.deepEqual(mismatches, [], `${groupName} mismatches: ${JSON.stringify(mismatches)}`);
}

test("detectAwbStep Python-vs-Node 100% parity on AWB color-temp and quorum steps (16 cases)", (t) => {
  assertGroupExactParity(t, "awb_steps", 16);
});

test("detectAwbStep Python-vs-Node 100% parity on w=3 edge-step guard (12 cases)", (t) => {
  assertGroupExactParity(t, "edge_steps", 12);
});

test("detectAwbStep Python-vs-Node 100% parity on AWB hunting and smoothed-shared illumination (10 cases)", (t) => {
  assertGroupExactParity(t, "hunting_illum", 10);
});

test("detectAwbStep Python-vs-Node 100% parity on flushing and monotonic ramp cancellation (10 cases)", (t) => {
  assertGroupExactParity(t, "flushing_ramps", 10);
});

test("detectAwbStep Python-vs-Node 100% parity on VFR duplicate-frame and jitter windows (10 cases)", (t) => {
  assertGroupExactParity(t, "vfr_jitter", 10);
});

test("detectAwbStep Python-vs-Node 100% parity on threshold boundaries and SNR-adaptive gating (12 cases)", (t) => {
  assertGroupExactParity(t, "boundary_snr", 12);
});

test("detectAwbStep Python-vs-Node 100% parity on dark skin, <1.0 clamp, short windows, and NaN/Inf (14 cases)", (t) => {
  assertGroupExactParity(t, "dark_short_clamp_nan", 14);
});

test("detectAwbStep hardens ultra-short windows (18..22, 30..38) and malformed inputs without NaN OOB reads", () => {
  // Malformed inputs always fail closed (true)
  for (const bad of [null, undefined, [], [[1, 2, 3]], [[[1, 2], [3, 4], [5, 6]]], [[[1, NaN, 3], [1, 2, 3], [1, 2, 3]]]]) {
    assert.equal(detectAwbStep(bad), true);
  }
  // Ultra-short slices with w < mLen < 2*w must produce finite metrics (never NaN from OOB Float64Array read)
  for (const tLen of [18, 20, 22, 30, 32, 35, 38]) {
    const rgb = Array.from({ length: tLen }, (_, i) => [
      [160 + (i >= tLen >> 1 ? 12 : 0), 120, 95],
      [158 + (i >= tLen >> 1 ? 12 : 0), 118, 93],
      [162 + (i >= tLen >> 1 ? 12 : 0), 122, 97],
    ]);
    const metrics = computeAwbStepMetrics(rgb);
    assert.equal(metrics.invalid, false);
    assert.equal(metrics.triggered, true);
    for (const s of metrics.scales) {
      for (let i = 0; i < s.step.length; i++) {
        assert.ok(Number.isFinite(s.step[i]), `non-finite step at tLen=${tLen}, w=${s.w}, i=${i}`);
      }
    }
  }
});

test("computeAwbStepMetrics matches Python macpulse intermediates within <= 1e-6 float32 parity", (t) => {
  if (!HAS_NUMPY) {
    t.skip("NumPy unavailable in Python environment");
    return;
  }
  const suite = loadPythonParitySuite();
  let totalCases = 0;
  for (const list of Object.values(suite.groups)) totalCases += list.length;
  assert.ok(totalCases >= 84, `expected >= 84 adversarial/edge cases, got ${totalCases}`);

  let maxSigmaDiffF32 = 0;
  let maxStepDiffF32 = 0;
  let maxEdgeDiffF32 = 0;
  let maxF64Diff = 0;

  for (const c of suite.metric_cases) {
    const m = computeAwbStepMetrics(c.rgb);
    assert.equal(m.triggered, c.py, `boolean mismatch on ${c.name}`);
    assert.equal(detectAwbStep(c.rgb), c.py, `detectAwbStep mismatch on ${c.name}`);

    for (let i = 0; i < m.sigma.length; i++) {
      maxSigmaDiffF32 = Math.max(maxSigmaDiffF32, Math.abs(Math.fround(m.sigma[i]) - c.metrics.sigma_f32[i]));
      maxF64Diff = Math.max(maxF64Diff, Math.abs(m.sigma[i] - c.metrics.sigma_f64[i]));
    }
    for (let si = 0; si < m.scales.length; si++) {
      const jsStep = m.scales[si].step;
      const pyStepF32 = c.metrics.scales[si].step_f32;
      assert.equal(jsStep.length, pyStepF32.length);
      for (let i = 0; i < jsStep.length; i++) {
        maxStepDiffF32 = Math.max(maxStepDiffF32, Math.abs(Math.fround(jsStep[i]) - pyStepF32[i]));
      }
      const pySample = c.metrics.scales[si].step_f64_sample;
      for (let j = 0; j < pySample.length; j++) {
        maxF64Diff = Math.max(maxF64Diff, Math.abs(jsStep[j * 17] - pySample[j]));
      }
    }
    assert.equal(m.edge.step.length, c.metrics.edge_f32.length);
    for (let i = 0; i < m.edge.step.length; i++) {
      maxEdgeDiffF32 = Math.max(maxEdgeDiffF32, Math.abs(Math.fround(m.edge.step[i]) - c.metrics.edge_f32[i]));
      maxF64Diff = Math.max(maxF64Diff, Math.abs(m.edge.step[i] - c.metrics.edge_f64[i]));
    }
  }

  assert.ok(maxSigmaDiffF32 <= 1e-6, `sigma f32 diff ${maxSigmaDiffF32} > 1e-6`);
  assert.ok(maxStepDiffF32 <= 1e-6, `step f32 diff ${maxStepDiffF32} > 1e-6`);
  assert.ok(maxEdgeDiffF32 <= 1e-6, `edge f32 diff ${maxEdgeDiffF32} > 1e-6`);
  assert.ok(maxF64Diff <= 1e-12, `float64 diff ${maxF64Diff} > 1e-12`);
});

test("ModelRuntime temporal_conv1d achieves 32/32 exact parity with Python (eliminating 6/32 AWB gap)", async (t) => {
  if (!HAS_NUMPY) {
    t.skip("NumPy unavailable in Python environment");
    return;
  }
  const suite = loadPythonParitySuite();
  const rt = new ModelRuntime();
  await rt.loadBundle(suite.e2e_manifest);

  let matches = 0;
  let builtinDivergences = 0;
  let maxTraceDiff = 0;
  let acceptedCount = 0;
  const mismatches = [];
  for (const c of suite.e2e_cases) {
    const out = rt.estimate(c.rgb);
    const jsReason = out.reason ?? null;
    const pyReason = c.py_reason ?? null;
    if (out.bpm === c.py_bpm && jsReason === pyReason) {
      matches++;
    } else {
      mismatches.push({ name: c.name, pyBpm: c.py_bpm, jsBpm: out.bpm, pyReason, jsReason });
    }
    if (c.py_bpm != null && out.bpm != null) {
      acceptedCount++;
      assert.equal(out.trace.length, c.py_trace.length);
      for (let i = 0; i < out.trace.length; i++) {
        maxTraceDiff = Math.max(maxTraceDiff, Math.abs(out.trace[i] - c.py_trace[i]));
      }
    }
    if (detectAwbStep(c.rgb) !== detectBuiltinAwbStep(c.rgb)) {
      builtinDivergences++;
    }
  }

  assert.deepEqual(mismatches, [], `temporal_conv1d parity mismatches: ${JSON.stringify(mismatches)}`);
  assert.equal(matches, 32);
  assert.ok(acceptedCount >= 8, `expected >= 8 accepted positive cases, got ${acceptedCount}`);
  assert.ok(maxTraceDiff <= 1e-6, `temporal_conv1d float32 trace max diff ${maxTraceDiff} > 1e-6`);
  // Confirm the test suite exercises >= 6 regimes where detectBuiltinAwbStep diverges from detectAwbStep
  assert.ok(builtinDivergences >= 6, `expected >= 6 builtin-vs-dual AWB divergence cases, got ${builtinDivergences}`);
});
