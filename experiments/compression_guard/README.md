# Compression 0.015 bppf Floor & MediaRecorder / AVAssetWriter Guard Prototype

**Status:** `COMPLETED & VERIFIED` (Preregistration locked at commit `34dd0e9` prior to implementation)  
**Date:** 2026-12-29  
**Branch:** `qxlsz/sprint-bppf-guard-proto` (based cleanly on `origin/main` @ `adadbb6`)  
**Evidence Basis:** `origin/qxlsz/sprint-rppg-compression-evidence` (`1bf2fce`, `docs/rppg-compression-evidence.md`) and `origin/qxlsz/sprint-mrxr-roi-codec` (`8502662`, `experiments/mrxr_codec/README.md`)  
**Scope:** Isolated, zero-dependency pure-stdlib Python 3.9+ and browser/Node ESM JavaScript guard prototype under `experiments/compression_guard/`. Zero edits to production `mac_app/`, `webapp/`, `browser/`, or `mirror.py`.

---

## 1. Motivation & Problem Statement

Live-verified evidence in `docs/rppg-compression-evidence.md` (`1bf2fce`) established three urgent guard gaps in MirrXor's current `0.005 bppf` bitrate gate:

1. **CRF 28–30 Collapse Slippage:** On `658×492@30 fps`, stationary POS/CHROM collapses from `2.4–2.5 BPM` MAE at H.264 CRF 24 (`0.0113 bppf`) to **`11.9–12.8 BPM`** MAE at CRF 30 (`0.0090 bppf`) (Nowara et al., 2021). On MirrXor's own MCD/EMPD benchmarks, the `0.005 bppf` gate caught CRF 43 (`0/16`) but passed H.264 CRF 28 (`10/16` MCD at `26.00 BPM` MAE; `3/4` EMPD at `22.67–28.00 BPM` MAE).
2. **Inter-Frame B-Frame / Long-GOP & Chroma-Quantization Blindness:** Holding CRF fixed at 28, switching All-Intra → GOP 15 collapses UBFC-rPPG CHROM correlation from `0.167 → 0.044` (H.264) and `0.152 → 0.019` (H.265) (`+4.21 BPM` MAE on MCD; Ben Ahmed, 2026). Meanwhile, YCbCr 4:2:0 chroma quantization directly degrades the POS/CHROM chrominance projection plane (Steinhauser et al., 2024).
3. **Unsafe Default Browser / macOS Capture Pipelines:** Chromium and Firefox default `MediaRecorder` to `2.5 Mbps` (`0.0402 bppf` at `1080p30`, below Comas et al., 2024's `0.0488 bppf` CRF 20 cross-dataset collapse cliff of `12.82 BPM` MAE), browsers may silently clamp requested `videoBitsPerSecond`, container total-byte proxies are inflated by audio tracks, and macOS `AVAssetWriter` defaults `AVVideoAllowFrameReorderingKey` to `true` (enabling B-frames).

This prototype locks an exact, cross-language (Python ↔ JS) guard contract covering stream evaluation, B-frame/GOP/rate-control checks, browser `MediaRecorder` validation, and macOS `AVAssetWriter` validation.

---

## 2. Locked `bppf` Calculation Formulas (Video-Stream-Only)

Given positive finite integer frame dimensions $W, H$ and positive finite frame rate $f$ (fps):

### 2.1 Video Bitrate Resolution Order (Strict Video-Stream Priority)
1. **Elementary Video Bitrate (`video_bitrate_bps`):**
   $$R_{\text{bps}} = \text{video\_bitrate\_bps}$$
2. **Elementary Video Packet Bytes + Duration (`video_bytes`, `duration_sec`):**
   $$R_{\text{bps}} = \frac{\text{video\_bytes} \times 8}{\text{duration\_sec}}$$
3. **Elementary Video Bytes + Frame Count (`video_bytes`, `frame_count`):**
   $$\text{bppf} = \frac{\text{video\_bytes} \times 8}{W \times H \times \text{frame\_count}}$$
   (When `fps` is also known, $R_{\text{bps}} = \text{bppf} \times W \times H \times f$; exact cancellation of `duration_sec`.)
4. **Container-Total Fallback (`container_bytes` + `duration_sec` or `frame_count`):**
   - If `has_audio == False`: treated as video-only bytes.
   - If `has_audio == True` and `audio_bitrate_bps` is provided (`> 0`):
     $$R_{\text{bps}} = \frac{\text{container\_bytes} \times 8}{\text{duration\_sec}} - \text{audio\_bitrate\_bps}$$
     Fail closed (`reject`, `invalid_audio_subtracted_bitrate`) if $R_{\text{bps}} \le 0$; otherwise emit warning `audio_subtracted_estimate`.
   - If `has_audio == True` (or `has_audio is None`) without `audio_bitrate_bps`: compute upper-bound proxy from `container_bytes`, emit warning `audio_inflated_bitrate_proxy`, and **cap verdict at `warn`** (never `pass`, because audio inflates total bytes); if even the inflated proxy falls below the hard-reject floor (`< 0.015 bppf`), still `reject` (`heavy_compression`).

### 2.2 Normalized Metrics
- **Bits per pixel per frame (`bppf`):**
  $$\text{bppf} = \frac{R_{\text{bps}}}{W \times H \times f}$$
- **Bits per pixel-second (`bits_per_pixel_sec`):**
  $$\text{bps/px} = \text{bppf} \times f = \frac{R_{\text{bps}}}{W \times H}$$
- **Kilobits per megapixel-second (`kbps_per_mpx_sec`):**
  $$\text{kbps/Mpx}\cdot\text{s} = 1000 \times \text{bppf} = \frac{R_{\text{bps}} / 1000}{(W \times H \times f) / 10^6}$$

### 2.3 Geometry, Frame Rate & Missing-Bitrate Fail-Closed Rules
- **Invalid metadata:** Non-finite, zero, or negative `width`, `height`, `fps`, `video_bitrate_bps`, `video_bytes`, `duration_sec`, or `frame_count` → `reject` (`invalid_metadata`).
- **Minimum full-frame geometry (non-MRXR codecs):** `min(W, H) < 120` → `reject` (`low_resolution`).
- **Frame rate floor (§3.4):**
  - `fps < 15.0` → `reject` (`fps_below_minimum`).
  - `15.0 <= fps < 24.0` → `warn` (`fps_suboptimal_for_hrv`).
  - `max_frame_gap_ms >= 200.0` → `reject` (`frame_gap_exceeded`).
  - `is_vfr == True` → `warn` (`vfr_timing_risk`).
- **Missing bitrate metadata (lossy codecs):** Default `warn` (`missing_bitrate_metadata`), escalating to `reject` when `strict=True`, or immediately `reject` if an explicit `crf` exceeds the codec's hard-reject CRF cliff.

---

## 3. Locked Codec-Tier Thresholds

Verdicts are strictly ordered: `"pass" < "warn" < "reject"`. Multiple rules accumulate structured `warnings` and `rejections` reason codes; the final verdict is the highest severity triggered.

| Canonical Codec | Accepted Aliases (case-insensitive) | Hard Reject (`bppf <`) | Elevated Risk / Warn (`bppf`) | Marginal / Warn (`bppf`) | Safe Stationary (`bppf >=`) | Safe Robust / Motion (`bppf >=`) | Optional `crf` Warn / Reject | Special Tier Rules |
|---|---|---:|---:|---:|---:|---:|---|---|
| **`h264`** | `h264`, `h.264`, `avc`, `avc1`, `x264`, `libx264` | **`0.015`** | `[0.015, 0.050)` | `[0.050, 0.080)` | `0.080` | `0.150` | Warn `>= 22`, Reject `>= 28` | Inter-frame, B-frame, 4:2:0, CBR, re-encode checks apply |
| **`h265`** | `h265`, `h.265`, `hevc`, `hvc1`, `hev1`, `x265`, `libx265` | **`0.015`** | `[0.015, 0.050)` | `[0.050, 0.080)` | `0.080` | `0.150` | Warn `>= 20`, Reject `>= 26` | Stricter CRF tier (equal-CRF H.265 degrades at/before H.264) |
| **`vp9`** | `vp9`, `vp09`, `libvpx-vp9` | **`0.015`** | `[0.015, 0.050)` | `[0.050, 0.080)` | `0.080` | `0.150` | Warn `>= 31`, Reject `>= 38` (`> 37`) | VP9 0–63 CRF scale (Sporrer 2024 cliff `> 37`) |
| **`av1`** | `av1`, `av01`, `libaom`, `svt-av1`, `libsvt-av1` | **`0.015`** | `[0.015, 0.050)` | `[0.050, 0.100)` | `0.100` | `0.150` | Warn `>= 31`, Reject `>= 40` | Conservative floor; emits `av1_evidence_gap_note` info |
| **`prores`** | `prores`, `prores422`, `prores422lt`, `prores422proxy`, `prores422hq`, `prores4444`, `apcn`, `apcs`, `apco`, `apch`, `ap4h` | **`0.500`** (corrupt/mislabelled sanity floor) | `[0.500, 0.700)` | — | `0.700` | `0.700` | N/A | Native All-Intra 10-bit 4:2:2 / 4:4:4; exempt from B-frame/GOP/4:2:0 lossy warnings |
| **`mrxr_v1`** | `mrxr`, `mrxr_v1`, `mrxr-v1`, `application/vnd.mirrxor.roi+deflate` | **Exempt** (lossless RGB24 ROI deflate; rejects invalid profile/non-sRGB/non-positive bytes) | — | — | Any valid lossless | Any valid lossless | N/A | Validates MRXR v1 invariants: Profile A (`4608 px/frame`) or Profile B (`1920 px/frame`), `color_space == "sRGB"` (`flags & 0x01 == 1`), `fps` in `[15, 60]`; exempt from lossy `bppf`/B-frame/4:2:0 penalties |
| **`unknown`** | any other / omitted lossy codec | **`0.015`** | `[0.015, 0.050)` | `[0.050, 0.080)` | `0.080` | `0.150` | N/A | Emits `unknown_codec_conservative_floor` warning |

### 3.1 Context-Sensitive Escalation Rules
- **Motion / Low-SNR / Dark-Skin Margin (`high_motion=True` or `low_snr_context=True`):** For lossy codecs with `0.080 <= bppf < 0.150` (`safe_stationary`), escalate `pass` → `warn` (`motion_or_low_snr_bitrate_margin`).
- **Double Compression (`is_reencoded=True` or `encode_generation >= 2`):** On lossy codecs, always emit `double_compression_risk`; if `bppf < 0.050`, escalate to `reject` (`double_compression_collapse_risk`).

---

## 4. Locked B-Frame, GOP, Rate-Control & Chroma Checks

Applied to lossy codecs (`h264`, `h265`, `vp9`, `av1`, `unknown`); exempt for native intra/lossless (`prores`, `mrxr_v1`):

| Check | Condition | Verdict Impact | Reason Code |
|---|---|---|---|
| **B-frames enabled** | `has_b_frames == True` or `b_frames > 0` | `warn` (or `reject` if `strict_capture=True`) | `b_frames_enabled` |
| **B-frames + low bitrate compound** | B-frames enabled AND `bppf < 0.050` | `warn` (adds compound flag; `reject` if `strict_capture=True`) | `b_frames_low_bitrate_compound_risk` |
| **Long GOP** | `gop_size > 30` | `warn` | `long_gop_interval` |
| **Inter-frame GOP at low bitrate** | `gop_size > 1` AND `bppf < 0.050` | `warn` | `inter_frame_gop_at_low_bitrate` |
| **GOP cardiac-band aliasing** | `gop_size > 1` AND `0.65 <= (fps / gop_size) <= 3.0` AND `bppf < 0.080` | `warn` | `gop_cardiac_band_aliasing` |
| **WebRTC CBR stream** | `rate_control == "webrtc_cbr"` | `warn`; `reject` if `bppf < 0.050` or `strict_capture=True` | `webrtc_cbr_unsafe` |
| **Generic CBR below robust floor** | `rate_control == "cbr"` AND `bppf < 0.150` | `warn` | `cbr_rate_control_risk` |
| **Quantized YUV 4:2:0** | `chroma_subsampling == "4:2:0"` AND `bppf < 0.080` | `warn` | `chroma_420_quantization_risk` |

---

## 5. Locked Browser `MediaRecorder` Bitrate & Capture Validator

Implements `docs/rppg-compression-evidence.md` §4.1 identically in Python (`validate_mediarecorder_config`) and JS (`validateMediaRecorderConfig`):

1. **Audio disabled (hard requirement):** `audio_enabled == True` → `reject` (`audio_track_must_be_disabled`).
2. **Local recording only:** `transport == "webrtc"` → `reject` (`webrtc_transport_forbidden`).
3. **Frame rate:** `fps < 15` → `reject` (`fps_below_minimum`); `15 <= fps < 24` → `warn` (`fps_below_capture_floor`).
4. **Resolution-aware capture floor (`recommended_min_bps`):**
   - `pixels = W * H`
   - `pixels <= 307_200` (≤ 480p): `max(3_000_000, ceil(0.19 * pixels * fps))` → `3_000_000 bps` at `640×480@30` (`0.326 bppf`)
   - `307_200 < pixels <= 921_600` (≤ 720p): `max(6_000_000, ceil(0.19 * pixels * fps))` → `6_000_000 bps` at `1280×720@30` (`0.217 bppf`)
   - `pixels > 921_600` (≥ 1080p): `max(12_000_000, ceil(0.19 * pixels * fps))` → `12_000_000 bps` at `1920×1080@30` (`0.193 bppf`)
5. **Browser default inference & silent clamping audit:**
   - If neither `requested_video_bps` nor `actual_video_bps` is provided: infer `2_500_000` (`chromium` / `firefox` / `unknown`) or `10_000_000` (`safari`) and emit `warn` (`implicit_browser_default_bitrate`).
   - If both `requested_video_bps` and `actual_video_bps` are provided and `actual_video_bps < 0.90 * requested_video_bps`: emit `warn` (`browser_clamped_bitrate`) and evaluate against `actual_video_bps`.
   - Evaluate effective `bppf = effective_bps / (W * H * fps)`:
     - `< 0.015` → `reject` (`heavy_compression`)
     - `< 0.050` → `reject` (`mediarecorder_below_safe_capture_floor`, catches Chromium/Firefox `2.5 Mbps` @ `1080p30` = `0.0402 bppf`)
     - `effective_bps < recommended_min_bps` → `warn` (`mediarecorder_below_recommended_floor`, flags `2.5 Mbps` @ `720p30` = `0.0904 bppf`)
6. **Codec preference order (helper `select_mediarecorder_config` / `selectMediaRecorderConfig`):**
   1. `video/mp4;codecs=avc1.640028`
   2. `video/webm;codecs=vp9`
   3. `video/webm;codecs=avc1`
   4. `video/webm;codecs=h264`
   - Warns on `vp8` (`vp8_not_preferred`) and `av1`/`av01` (`av1_realtime_frame_drop_risk`).
7. **Post-capture realized blob audit (when `blob_bytes` + `frame_count` or `duration_sec` provided):**
   - Computes realized `bppf`; `< 0.015` → `reject` (`realized_heavy_compression`), `< 0.050` → `reject` (`realized_below_safe_capture_floor`), `< 0.150` → `warn` (`realized_below_robust_floor`).

---

## 6. Locked macOS `AVAssetWriter` Config Validator

Implements `docs/rppg-compression-evidence.md` §4.2 identically in Python (`validate_avassetwriter_config`) and JS (`validateAVAssetWriterConfig`):

- **Tier 1 (`proRes422LT`, `proRes422Proxy`, `proRes422`, `proRes422HQ`, `proRes4444`):** Native All-Intra 10-bit 4:2:2/4:4:4; exempt from `AVVideoAllowFrameReorderingKey`, `AVVideoMaxKeyFrameIntervalKey`, and `AVVideoAverageBitRateKey` requirements (`pass` when geometry/fps/audio checks pass).
- **Tier 2 (`h264` / `avc1`) & Tier 3 (`hevc` / `hvc1`):**
  1. `AVVideoAllowFrameReorderingKey` MUST be explicitly `false`:
     - `true` → `reject` (`b_frames_reordering_enabled`)
     - omitted/`null` → `reject` (`frame_reordering_unspecified_defaults_enabled`)
  2. `AVVideoMaxKeyFrameIntervalKey`:
     - `1` (All-Intra) or `2..30` (recommended `15`) → `pass`
     - `> 30` → `warn` (`long_gop_interval`)
     - omitted/`null` → `warn` (`max_keyframe_interval_unspecified`)
  3. `AVVideoAverageBitRateKey` (required; omitted → `reject` `average_bitrate_unspecified`):
     - H.264 floor: `>= 4_000_000` (≤480p), `>= 8_000_000` (≤720p), `>= 15_000_000` (1080p), or `ceil(0.24 * W * H * fps)`. (If `max_keyframe_interval == 1` All-Intra at ≥720p and bitrate `< 15_000_000`, emit `warn` `all_intra_bitrate_below_recommended`.)
     - HEVC floor: `>= 3_000_000` (≤480p), `>= 6_000_000` (≤720p), `>= 12_000_000` (1080p), or `ceil(0.19 * W * H * fps)`.
     - `< 0.015 bppf` → `reject` (`heavy_compression`); `< 0.050 bppf` → `reject` (`avassetwriter_below_safe_capture_floor`); below codec recommended floor → `warn` (`avassetwriter_below_recommended_floor`).
  4. `audio_enabled == True` → `reject` (`audio_track_must_be_disabled`). `cfr_locked == False` → `warn` (`vfr_capture_unlocked`).

---

## 7. Preregistered Pass / Warn / Reject Test Vectors (Locked Pre-Coding)

Every vector below will be frozen in `test_vectors.json` and executed identically in both Python and JavaScript with byte-for-byte verdict & reason-code parity:

| ID | Category | Scenario / Literature Anchor | Key Inputs | Expected Verdict | Required Reason Code(s) |
|---|---|---|---|---|---|
| **V01** | Stream (H.264) | Nowara 2021 CRF 12 still (`1.5 BPM` MAE) | `h264`, `658×492@30`, `890_000 bps` (`0.0916 bppf`) | `pass` | `band=safe_stationary` |
| **V02** | Stream (H.264) | Nowara 2021 CRF 18 still (`1.9 BPM` POS, `4.3 BPM` DeepPhys) | `h264`, `658×492@30`, `534_000 bps` (`0.0550 bppf`) | `warn` | `marginal_compression` |
| **V03** | Stream (H.264) | Nowara 2021 CRF 24 (`0.0113 bppf`, below `0.015` hard floor) | `h264`, `658×492@30`, `110_000 bps` (`0.0113 bppf`) | `reject` | `heavy_compression` |
| **V04** | Stream (H.264) | Nowara 2021 CRF 30 collapse (`11.9–12.8 BPM` MAE; missed by old `0.005`) | `h264`, `658×492@30`, `87_000 bps` (`0.0090 bppf`) | `reject` | `heavy_compression` |
| **V05** | Stream (H.264) | MirrXor CRF 28 double-compressed MCD/EMPD (`22.7–28.0 BPM` MAE) | `h264`, `640×480@30`, `250_000 bps` (`0.0271 bppf`), `is_reencoded=True`, `crf=28` | `reject` | `double_compression_collapse_risk`, `crf_hard_reject` |
| **V06** | Stream (H.264) | Exact boundary below `0.015 bppf` (`0.014999`) | `h264`, `640×480@30`, `138_230 bps` (`0.0149989 bppf`) | `reject` | `heavy_compression` |
| **V07** | Stream (H.264) | Exact boundary at `0.015000 bppf` (elevated risk band) | `h264`, `640×480@30`, `138_240 bps` (`0.0150000 bppf`) | `warn` | `moderate_compression` |
| **V08** | Stream (H.264) | Comas 2024 CRF 20 cross-dataset collapse (`12.82 BPM`, `0.0488 bppf`) | `h264`, `640×480@30`, `450_000 bps` (`0.0488 bppf`) | `warn` | `moderate_compression` |
| **V09** | Stream (H.264) | Safe stationary (`0.090 bppf`) escalated under motion/dark-skin context | `h264`, `1280×720@30`, `2_500_000 bps` (`0.0904 bppf`), `high_motion=True` | `warn` | `motion_or_low_snr_bitrate_margin` |
| **V10** | Stream (H.264) | Robust high-bitrate 720p30 All-Intra (`6 Mbps`, `0.217 bppf`) | `h264`, `1280×720@30`, `6_000_000 bps`, `has_b_frames=False`, `gop_size=1` | `pass` | `band=safe_robust` |
| **V11** | Stream (H.265) | Ben Ahmed 2026 H.265 GOP 15 + B-frames + 4:2:0 at low bitrate | `h265`, `640×480@30`, `300_000 bps` (`0.0326 bppf`), `has_b_frames=True`, `gop_size=15`, `chroma_subsampling="4:2:0"` | `warn` | `moderate_compression`, `b_frames_enabled`, `b_frames_low_bitrate_compound_risk`, `inter_frame_gop_at_low_bitrate`, `gop_cardiac_band_aliasing`, `chroma_420_quantization_risk` |
| **V12** | Stream (H.265) | H.265 CRF 26 hard-reject even when bitrate metadata missing | `h265`, `1280×720@30`, `crf=26` (no bitrate) | `reject` | `crf_hard_reject` |
| **V13** | Stream (VP9) | VP9 CRF 38 hard-reject (Sporrer 2024 `> 37` failure cliff) | `vp9`, `1280×720@30`, `2_500_000 bps`, `crf=38` | `reject` | `crf_hard_reject` |
| **V14** | Stream (VP9) | VP9 safe 720p30 (`6 Mbps`, CRF 24, `bf=0`, GOP 15) | `vp9`, `1280×720@30`, `6_000_000 bps`, `crf=24`, `has_b_frames=False`, `gop_size=15` | `pass` | `band=safe_robust` |
| **V15** | Stream (ProRes) | Apple ProRes 422 LT 720p30 (`42 Mbps`, `1.519 bppf`, All-Intra 4:2:2) | `prores422lt`, `1280×720@30`, `42_000_000 bps`, `chroma_subsampling="4:2:2"` | `pass` | `band=safe_robust` |
| **V16** | Stream (ProRes) | Corrupt/mislabelled ProRes below sanity floor (`0.20 bppf`) | `prores422lt`, `1280×720@30`, `5_500_000 bps` (`0.199 bppf`) | `reject` | `heavy_compression` |
| **V17** | Stream (MRXR v1) | Valid MRXR v1 Profile A lossless ROI stream (60 s, 6.5 MiB) | `mrxr_v1`, `mrxr_profile="A"`, `color_space="sRGB"`, `fps=30`, `frame_count=1800`, `video_bytes=6_815_744` | `pass` | `band=lossless` |
| **V18** | Stream (MRXR v1) | Invalid MRXR v1 non-sRGB color space (fail closed) | `mrxr_v1`, `mrxr_profile="A"`, `color_space="yuv420p"`, `fps=30` | `reject` | `mrxr_invalid_colorspace` |
| **V19** | Stream (Audio proxy) | Container bytes with unsubtracted audio track (cannot claim `pass`) | `h264`, `1280×720@30`, `container_bytes=15_000_000`, `duration_sec=20`, `has_audio=True` | `warn` | `audio_inflated_bitrate_proxy` |
| **V20** | Stream (FPS/Gap) | Frame rate `< 15 fps` (Speth 2021 collapse) and `>= 200 ms` gap | `h264`, `1280×720@12`, `6_000_000 bps`, `max_frame_gap_ms=250` | `reject` | `fps_below_minimum`, `frame_gap_exceeded` |
| **V21** | MediaRecorder | Recommended MirrXor 720p30 H.264 High (`6 Mbps`, `audio=false`) | `1280×720@30`, `video/mp4;codecs=avc1.640028`, `requested=6_000_000`, `actual=6_000_000`, `audio_enabled=False` | `pass` | `bppf >= 0.217` |
| **V22** | MediaRecorder | Chromium default `2.5 Mbps` at `1080p30` (`0.0402 bppf` — unsafe!) | `1920×1080@30`, `video/webm;codecs=vp9`, `browser="chromium"`, `audio_enabled=False` | `reject` | `implicit_browser_default_bitrate`, `mediarecorder_below_safe_capture_floor` |
| **V23** | MediaRecorder | Chromium default `2.5 Mbps` at `720p30` (`0.0904 bppf` — borderline) | `1280×720@30`, `video/webm;codecs=vp9`, `browser="chromium"`, `audio_enabled=False` | `warn` | `implicit_browser_default_bitrate`, `mediarecorder_below_recommended_floor` |
| **V24** | MediaRecorder | Browser silently clamps requested `6 Mbps` down to `1.2 Mbps` (`0.0434 bppf`) | `1280×720@30`, `video/mp4;codecs=avc1.640028`, `requested=6_000_000`, `actual=1_200_000`, `audio_enabled=False` | `reject` | `browser_clamped_bitrate`, `mediarecorder_below_safe_capture_floor` |
| **V25** | MediaRecorder | Audio enabled OR WebRTC transport (both hard-rejected) | `1280×720@30`, `requested=6_000_000`, `audio_enabled=True`, `transport="webrtc"` | `reject` | `audio_track_must_be_disabled`, `webrtc_transport_forbidden` |
| **V26** | MediaRecorder | Post-capture realized blob falls to `0.012 bppf` despite `6 Mbps` config | `1280×720@30`, `requested=6_000_000`, `actual=6_000_000`, `audio_enabled=False`, `blob_bytes=830_000`, `frame_count=600` | `reject` | `realized_heavy_compression` |
| **V27** | AVAssetWriter | Tier 1 ProRes 422 LT 720p30 ephemeral local replay | `AVVideoCodecKey="proRes422LT"`, `1280×720@30`, `audio_enabled=False` | `pass` | `tier=prores_all_intra` |
| **V28** | AVAssetWriter | Tier 2 H.264 720p30 B-frames disabled, GOP 15, `8 Mbps` | `AVVideoCodecKey="h264"`, `1280×720@30`, `AVVideoAllowFrameReorderingKey=False`, `AVVideoMaxKeyFrameIntervalKey=15`, `AVVideoAverageBitRateKey=8_000_000` | `pass` | `tier=h264_short_gop` |
| **V29** | AVAssetWriter | H.264 with `AVVideoAllowFrameReorderingKey` omitted (defaults to B-frames!) | `AVVideoCodecKey="h264"`, `1280×720@30`, `AVVideoMaxKeyFrameIntervalKey=15`, `AVVideoAverageBitRateKey=8_000_000` | `reject` | `frame_reordering_unspecified_defaults_enabled` |
| **V30** | AVAssetWriter | Tier 3 HEVC 720p30 B-frames disabled, GOP 15, `6 Mbps` (`0.217 bppf`) | `AVVideoCodecKey="hevc"`, `1280×720@30`, `AVVideoAllowFrameReorderingKey=False`, `AVVideoMaxKeyFrameIntervalKey=15`, `AVVideoAverageBitRateKey=6_000_000` | `pass` | `tier=hevc_short_gop` |

---

## 8. Deliverables & Verification Gates

1. `experiments/compression_guard/compression_guard.py` — Pure Python 3.9+ stdlib module + JSON CLI.
2. `experiments/compression_guard/compression_guard.mjs` — Zero-dependency ESM JavaScript module (Node 26 + browser compatible).
3. `experiments/compression_guard/test_vectors.json` — Frozen JSON encoding of all 30 preregistered vectors (V01–V30).
4. `experiments/compression_guard/test_compression_guard.py` & `test_compression_guard.mjs` — Single-threaded serial tests verifying:
   - All 30 preregistered vectors (V01–V30) pass in both Python and JS.
   - Exact cross-language JSON parity (verdict, band, bppf to `1e-12`, warnings, rejections) between Python and Node across all 30 vectors.
   - Edge cases (NaN/Inf/negative inputs, epsilon boundaries, codec alias normalization, `selectMediaRecorderConfig` fallback ordering, `AVAssetWriter` All-Intra bitrate warning).
   - Peak RSS `< 100 MB` under `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1` with all temp/cache paths routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`.

---

## 9. Verification Results (Populated Post-Implementation)

Executed serially / single-threaded on 2026-12-29 with `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1` and all temporary/cache paths routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor`:

| Suite | Runtime | Result | Peak RSS / Memory Footprint | Cross-Language Parity |
|---|---|---|---|---|
| **Python 3.9.6 (`unittest`, pure stdlib)** | `0.081 s` | **16 / 16 passed** (covering all 30 locked vectors V01–V30 + boundary/fail-closed/helper/parity tests) | `46.0 MiB` RSS (`14.4 MiB` peak footprint) — `< 100 MB` | **30 / 30 vectors exact match** (`1e-12` float tol, exact verdict/band/tier/warnings/rejections/info) |
| **Node v26.13.0 (`node:test --test-concurrency=1`, zero deps)** | `0.109 s` | **38 / 38 passed** (all 30 locked vectors V01–V30 + formula/boundary/camelCase/helper/RSS tests) | `55.4 MiB` RSS (`17.4 MiB` peak footprint) — `< 100 MB` | Verified via `--dump-vectors` against Python `evaluate_vector` |

### Summary of Verified Capabilities
- **0.015 bppf Hard-Reject Floor:** Cleanly rejects Nowara 2021 H.264 CRF 24 (`0.0113 bppf`) and CRF 30 (`0.0090 bppf`, `11.9–12.8 BPM` MAE) that slipped past MirrXor's `0.005 bppf` gate, and catches MirrXor CRF 28 double-compressed collapses (`22.7–28.0 BPM` MAE) via both `double_compression_collapse_risk` and `crf_hard_reject`.
- **Codec-Tier Coverage:** Full support and alias normalization for `h264`, `h265`, `vp9`, `av1`, `prores` (All-Intra 4:2:2 mezzanine with `0.500 bppf` corrupt-stream floor), and `mrxr_v1` (lossless RGB24 Profile A/B ROI exempt from lossy compression penalties, fail-closed on non-sRGB/bad profile).
- **Audio-Proxy & Inter-Frame Protections:** Prevents container bytes with unsubtracted audio from passing (`audio_inflated_bitrate_proxy`), supports audio-bitrate subtraction with fail-closed non-positive rejection, and flags B-frames, long GOP (`> 30`), low-bitrate inter-frame GOP, cardiac-band keyframe aliasing (`0.65–3.0 Hz`), WebRTC CBR, generic CBR, and quantized 4:2:0 chroma.
- **Capture Validators & Helpers:** Browser `MediaRecorder` validator rejects Chromium/Firefox `2.5 Mbps` default at `1080p30` (`0.0402 bppf`), warns at `720p30` (`0.0904 bppf < 6 Mbps`), detects silent browser bitrate clamping and post-capture realized blob collapse, forbids audio/WebRTC, and provides `selectMediaRecorderConfig` / `select_mediarecorder_config`. macOS `AVAssetWriter` validator enforces explicit `AVVideoAllowFrameReorderingKey = false` for H.264/HEVC, validates bitrate floors (`>= 8 Mbps` H.264 / `>= 6 Mbps` HEVC at 720p30) and ProRes 422 LT exemption, and provides `recommendedAVAssetWriterSettings` / `recommended_avassetwriter_settings`.
