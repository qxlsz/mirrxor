"""Pure-stdlib MirrXor 0.015 bppf compression & capture preflight guard.

Ported cleanly from verified commit 73eca06 with exact behavioral and JSON
parity against webapp/public/compression_guard.mjs across all 30 locked test
vectors in bench/fixtures/compression_guard_vectors.json.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

# Locked thresholds (verbatim from preregistration commit 34dd0e9)
DEFAULT_HARD_REJECT_BPPF: float = 0.015
ELEVATED_RISK_MAX_BPPF: float = 0.050
SAFE_STATIONARY_BPPF: float = 0.080
AV1_SAFE_STATIONARY_BPPF: float = 0.100
SAFE_ROBUST_BPPF: float = 0.150

PRORES_HARD_REJECT_BPPF: float = 0.500
PRORES_SAFE_BPPF: float = 0.700

MIN_FRAME_DIMENSION_PX: int = 120
FPS_HARD_MIN: float = 15.0
FPS_HRV_WARN_MIN: float = 24.0
MRXR_FPS_MAX: float = 60.0
MAX_FRAME_GAP_MS: float = 200.0

GOP_SHORT_MAX: int = 30
CARDIAC_BAND_HZ_MIN: float = 0.65
CARDIAC_BAND_HZ_MAX: float = 3.00

BROWSER_DEFAULT_VIDEO_BPS: Dict[str, int] = {
    "chromium": 2_500_000,
    "chrome": 2_500_000,
    "edge": 2_500_000,
    "firefox": 2_500_000,
    "safari": 10_000_000,
    "unknown": 2_500_000,
}

MEDIARECORDER_MIME_PREFERENCE: Tuple[str, ...] = (
    "video/mp4;codecs=avc1.640028",
    "video/webm;codecs=vp9",
    "video/webm;codecs=avc1",
    "video/webm;codecs=h264",
)

MRXR_PROFILES: Dict[str, Dict[str, Any]] = {
    "A": {"code": 1, "pixels_per_frame": 4608, "raw_bytes_per_frame": 13824},
    "B": {"code": 2, "pixels_per_frame": 1920, "raw_bytes_per_frame": 5760},
}

CODEC_SPECS: Dict[str, Dict[str, Any]] = {
    "h264": {
        "hard_reject_bppf": DEFAULT_HARD_REJECT_BPPF,
        "elevated_risk_max_bppf": ELEVATED_RISK_MAX_BPPF,
        "safe_stationary_bppf": SAFE_STATIONARY_BPPF,
        "safe_robust_bppf": SAFE_ROBUST_BPPF,
        "crf_warn": 22,
        "crf_reject": 28,
        "lossless": False,
        "intra_only": False,
    },
    "h265": {
        "hard_reject_bppf": DEFAULT_HARD_REJECT_BPPF,
        "elevated_risk_max_bppf": ELEVATED_RISK_MAX_BPPF,
        "safe_stationary_bppf": SAFE_STATIONARY_BPPF,
        "safe_robust_bppf": SAFE_ROBUST_BPPF,
        "crf_warn": 20,
        "crf_reject": 26,
        "lossless": False,
        "intra_only": False,
    },
    "vp9": {
        "hard_reject_bppf": DEFAULT_HARD_REJECT_BPPF,
        "elevated_risk_max_bppf": ELEVATED_RISK_MAX_BPPF,
        "safe_stationary_bppf": SAFE_STATIONARY_BPPF,
        "safe_robust_bppf": SAFE_ROBUST_BPPF,
        "crf_warn": 31,
        "crf_reject": 38,
        "lossless": False,
        "intra_only": False,
    },
    "av1": {
        "hard_reject_bppf": DEFAULT_HARD_REJECT_BPPF,
        "elevated_risk_max_bppf": ELEVATED_RISK_MAX_BPPF,
        "safe_stationary_bppf": AV1_SAFE_STATIONARY_BPPF,
        "safe_robust_bppf": SAFE_ROBUST_BPPF,
        "crf_warn": 31,
        "crf_reject": 40,
        "lossless": False,
        "intra_only": False,
    },
    "vp8": {
        "hard_reject_bppf": DEFAULT_HARD_REJECT_BPPF,
        "elevated_risk_max_bppf": ELEVATED_RISK_MAX_BPPF,
        "safe_stationary_bppf": SAFE_STATIONARY_BPPF,
        "safe_robust_bppf": SAFE_ROBUST_BPPF,
        "crf_warn": None,
        "crf_reject": None,
        "lossless": False,
        "intra_only": False,
    },
    "prores": {
        "hard_reject_bppf": PRORES_HARD_REJECT_BPPF,
        "elevated_risk_max_bppf": PRORES_SAFE_BPPF,
        "safe_stationary_bppf": PRORES_SAFE_BPPF,
        "safe_robust_bppf": PRORES_SAFE_BPPF,
        "crf_warn": None,
        "crf_reject": None,
        "lossless": False,
        "intra_only": True,
    },
    "mrxr_v1": {
        "hard_reject_bppf": None,
        "elevated_risk_max_bppf": None,
        "safe_stationary_bppf": None,
        "safe_robust_bppf": None,
        "crf_warn": None,
        "crf_reject": None,
        "lossless": True,
        "intra_only": True,
    },
    "unknown": {
        "hard_reject_bppf": DEFAULT_HARD_REJECT_BPPF,
        "elevated_risk_max_bppf": ELEVATED_RISK_MAX_BPPF,
        "safe_stationary_bppf": SAFE_STATIONARY_BPPF,
        "safe_robust_bppf": SAFE_ROBUST_BPPF,
        "crf_warn": None,
        "crf_reject": None,
        "lossless": False,
        "intra_only": False,
    },
}

_H264_ALIASES = frozenset({"h264", "h.264", "avc", "avc1", "x264", "libx264"})
_H265_ALIASES = frozenset({"h265", "h.265", "hevc", "hvc1", "hev1", "x265", "libx265"})
_VP9_ALIASES = frozenset({"vp9", "vp09", "libvpx-vp9", "libvpx_vp9"})
_VP8_ALIASES = frozenset({"vp8", "vp08", "libvpx"})
_AV1_ALIASES = frozenset({"av1", "av01", "libaom", "libaom-av1", "svt-av1", "libsvt-av1"})
_PRORES_ALIASES = frozenset(
    {
        "prores",
        "prores422",
        "prores422lt",
        "prores422proxy",
        "prores422hq",
        "prores4444",
        "prores_422",
        "prores_422_lt",
        "prores_422_proxy",
        "prores_422_hq",
        "prores_4444",
        "apcn",
        "apcs",
        "apco",
        "apch",
        "ap4h",
        "ap4x",
    }
)
_MRXR_ALIASES = frozenset(
    {
        "mrxr",
        "mrxr_v1",
        "mrxr-v1",
        "application/vnd.mirrxor.roi+deflate",
    }
)


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_positive_number(value: Any) -> bool:
    return _is_finite_number(value) and float(value) > 0.0


def _is_non_negative_number(value: Any) -> bool:
    return _is_finite_number(value) and float(value) >= 0.0


def _is_positive_int(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value > 0
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value) > 0
    return False


def _is_non_negative_int(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value >= 0
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value) >= 0
    return False


def _append_unique(target: List[str], code: str) -> None:
    if code not in target:
        target.append(code)


def _get_field(data: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in data:
            return data[key]
    return default


def _extract_codec_token(raw: str) -> str:
    token = raw.strip().lower()
    if "codecs=" in token:
        after = token.split("codecs=", 1)[1].strip()
        if after.startswith(('"', "'")):
            quote = after[0]
            end = after.find(quote, 1)
            after = after[1:end] if end != -1 else after[1:]
        else:
            after = after.split(";", 1)[0]
        # Prefer first video codec token when multiple are listed
        parts = [p.strip() for p in after.split(",") if p.strip()]
        if parts:
            token = parts[0]
    return token


def normalize_codec(codec: Optional[str]) -> str:
    """Normalize codec strings, FourCCs, and MIME codec strings to canonical tiers."""
    if not isinstance(codec, str) or not codec.strip():
        return "unknown"
    raw = codec.strip().lower()
    if raw in _MRXR_ALIASES:
        return "mrxr_v1"
    token = _extract_codec_token(raw)
    if token in _MRXR_ALIASES:
        return "mrxr_v1"
    if token in _H264_ALIASES or token.startswith(("avc1.", "avc3.")):
        return "h264"
    if token in _H265_ALIASES or token.startswith(("hvc1.", "hev1.")):
        return "h265"
    if token in _VP9_ALIASES or token.startswith("vp09."):
        return "vp9"
    if token in _VP8_ALIASES:
        return "vp8"
    if token in _AV1_ALIASES or token.startswith("av01."):
        return "av1"
    if token in _PRORES_ALIASES or token.startswith("prores"):
        return "prores"
    return "unknown"


def _normalize_chroma(chroma: Optional[str]) -> Optional[str]:
    if not isinstance(chroma, str) or not chroma.strip():
        return None
    token = chroma.strip().lower().replace("_", "").replace("-", "")
    if token in {"4:2:0", "420", "yuv420", "yuv420p", "yuvj420p", "nv12", "i420"}:
        return "4:2:0"
    if token in {"4:2:2", "422", "yuv422", "yuv422p", "yuv422p10le", "uyvy", "yuyv"}:
        return "4:2:2"
    if token in {"4:4:4", "444", "yuv444", "yuv444p"}:
        return "4:4:4"
    if token in {"rgb", "rgb24", "srgb", "bgr24", "rgba"}:
        return "rgb24"
    return token


def _normalize_mrxr_profile(profile: Any) -> Optional[str]:
    if isinstance(profile, bool) or profile is None:
        return None
    if isinstance(profile, int):
        if profile == 1:
            return "A"
        if profile == 2:
            return "B"
        return None
    if isinstance(profile, str):
        token = profile.strip().upper()
        if token in {"A", "1", "PROFILE_A", "PROFILE A"}:
            return "A"
        if token in {"B", "2", "PROFILE_B", "PROFILE B"}:
            return "B"
    return None


def compute_bppf(
    *,
    width: Optional[int] = None,
    height: Optional[int] = None,
    fps: Optional[float] = None,
    video_bitrate_bps: Optional[float] = None,
    video_bytes: Optional[float] = None,
    container_bytes: Optional[float] = None,
    duration_sec: Optional[float] = None,
    frame_count: Optional[int] = None,
    has_audio: Optional[bool] = None,
    audio_bitrate_bps: Optional[float] = None,
    roi_pixels_per_frame: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute video-stream-only bppf and normalized bitrate metrics.

    Strictly follows Section 2 of experiments/compression_guard/README.md.
    """
    errors: List[str] = []
    warnings: List[str] = []

    if roi_pixels_per_frame is not None:
        if not _is_positive_int(roi_pixels_per_frame):
            _append_unique(errors, "invalid_metadata")
            pixels_per_frame = None
        else:
            pixels_per_frame = int(roi_pixels_per_frame)
    else:
        if not (_is_positive_int(width) and _is_positive_int(height)):
            _append_unique(errors, "invalid_metadata")
            pixels_per_frame = None
        else:
            pixels_per_frame = int(width) * int(height)

    # Validate optional numeric fields when supplied
    if fps is not None and not _is_positive_number(fps):
        _append_unique(errors, "invalid_metadata")
    if video_bitrate_bps is not None and not _is_positive_number(video_bitrate_bps):
        _append_unique(errors, "invalid_metadata")
    if video_bytes is not None and not _is_positive_number(video_bytes):
        _append_unique(errors, "invalid_metadata")
    if container_bytes is not None and not _is_positive_number(container_bytes):
        _append_unique(errors, "invalid_metadata")
    if duration_sec is not None and not _is_positive_number(duration_sec):
        _append_unique(errors, "invalid_metadata")
    if frame_count is not None and not _is_positive_int(frame_count):
        _append_unique(errors, "invalid_metadata")
    if audio_bitrate_bps is not None and not _is_positive_number(audio_bitrate_bps):
        _append_unique(errors, "invalid_metadata")

    effective_fps: Optional[float] = None
    if fps is not None and _is_positive_number(fps):
        effective_fps = float(fps)
    elif (
        frame_count is not None
        and _is_positive_int(frame_count)
        and duration_sec is not None
        and _is_positive_number(duration_sec)
    ):
        effective_fps = float(frame_count) / float(duration_sec)

    if errors or pixels_per_frame is None:
        return {
            "bppf": None,
            "bitrate_bps": None,
            "bits_per_pixel_sec": None,
            "kbps_per_mpx_sec": None,
            "effective_fps": effective_fps,
            "pixels_per_frame": pixels_per_frame,
            "source": "invalid",
            "audio_inflated": False,
            "audio_subtracted": False,
            "warnings": warnings,
            "errors": errors,
        }

    bppf: Optional[float] = None
    bitrate_bps: Optional[float] = None
    source = "missing"
    audio_inflated = False
    audio_subtracted = False

    if video_bitrate_bps is not None:
        if effective_fps is None:
            _append_unique(errors, "invalid_metadata")
            source = "invalid"
        else:
            bitrate_bps = float(video_bitrate_bps)
            bppf = bitrate_bps / (pixels_per_frame * effective_fps)
            source = "video_bitrate_bps"
    elif video_bytes is not None and duration_sec is not None:
        if effective_fps is None:
            _append_unique(errors, "invalid_metadata")
            source = "invalid"
        else:
            bitrate_bps = (float(video_bytes) * 8.0) / float(duration_sec)
            bppf = bitrate_bps / (pixels_per_frame * effective_fps)
            source = "video_bytes_duration"
    elif video_bytes is not None and frame_count is not None:
        bppf = (float(video_bytes) * 8.0) / (pixels_per_frame * float(frame_count))
        if effective_fps is not None:
            bitrate_bps = bppf * pixels_per_frame * effective_fps
        source = "video_bytes_frame_count"
    elif container_bytes is not None and (duration_sec is not None or frame_count is not None):
        if has_audio is False:
            if duration_sec is not None:
                if effective_fps is None:
                    _append_unique(errors, "invalid_metadata")
                    source = "invalid"
                else:
                    bitrate_bps = (float(container_bytes) * 8.0) / float(duration_sec)
                    bppf = bitrate_bps / (pixels_per_frame * effective_fps)
                    source = "container_bytes_video_only"
            else:
                bppf = (float(container_bytes) * 8.0) / (pixels_per_frame * float(frame_count))
                if effective_fps is not None:
                    bitrate_bps = bppf * pixels_per_frame * effective_fps
                source = "container_bytes_video_only"
        elif has_audio is True and audio_bitrate_bps is not None:
            if effective_fps is None:
                _append_unique(errors, "invalid_metadata")
                source = "invalid"
            else:
                eff_duration = (
                    float(duration_sec)
                    if duration_sec is not None
                    else float(frame_count) / effective_fps
                )
                total_bps = (float(container_bytes) * 8.0) / eff_duration
                net_bps = total_bps - float(audio_bitrate_bps)
                if net_bps <= 0.0:
                    _append_unique(errors, "invalid_audio_subtracted_bitrate")
                    source = "invalid"
                else:
                    bitrate_bps = net_bps
                    bppf = bitrate_bps / (pixels_per_frame * effective_fps)
                    source = "container_bytes_audio_subtracted"
                    audio_subtracted = True
                    _append_unique(warnings, "audio_subtracted_estimate")
        else:
            if duration_sec is not None:
                if effective_fps is None:
                    _append_unique(errors, "invalid_metadata")
                    source = "invalid"
                else:
                    bitrate_bps = (float(container_bytes) * 8.0) / float(duration_sec)
                    bppf = bitrate_bps / (pixels_per_frame * effective_fps)
                    source = "container_bytes_audio_inflated"
                    audio_inflated = True
                    _append_unique(warnings, "audio_inflated_bitrate_proxy")
            else:
                bppf = (float(container_bytes) * 8.0) / (pixels_per_frame * float(frame_count))
                if effective_fps is not None:
                    bitrate_bps = bppf * pixels_per_frame * effective_fps
                source = "container_bytes_audio_inflated"
                audio_inflated = True
                _append_unique(warnings, "audio_inflated_bitrate_proxy")
    elif video_bytes is not None or container_bytes is not None:
        # Bytes supplied without duration_sec or frame_count
        _append_unique(errors, "invalid_metadata")
        source = "invalid"

    bits_per_pixel_sec = (
        bppf * effective_fps if (bppf is not None and effective_fps is not None) else None
    )
    kbps_per_mpx_sec = bppf * 1000.0 if bppf is not None else None

    return {
        "bppf": bppf,
        "bitrate_bps": bitrate_bps,
        "bits_per_pixel_sec": bits_per_pixel_sec,
        "kbps_per_mpx_sec": kbps_per_mpx_sec,
        "effective_fps": effective_fps,
        "pixels_per_frame": pixels_per_frame,
        "source": source,
        "audio_inflated": audio_inflated,
        "audio_subtracted": audio_subtracted,
        "warnings": warnings,
        "errors": errors,
    }


def evaluate_stream(spec: Mapping[str, Any]) -> Dict[str, Any]:
    """Evaluate a video or MRXR v1 stream against the locked compression guard."""
    codec_raw = _get_field(spec, "codec", "mime_type", "mimeType")
    codec = normalize_codec(codec_raw)
    tier_spec = CODEC_SPECS[codec]

    width = _get_field(spec, "width")
    height = _get_field(spec, "height")
    fps = _get_field(spec, "fps")
    video_bitrate_bps = _get_field(spec, "video_bitrate_bps", "videoBitrateBps")
    video_bytes = _get_field(spec, "video_bytes", "videoBytes")
    container_bytes = _get_field(spec, "container_bytes", "containerBytes")
    duration_sec = _get_field(spec, "duration_sec", "durationSec")
    frame_count = _get_field(spec, "frame_count", "frameCount")
    has_audio = _get_field(spec, "has_audio", "hasAudio")
    audio_bitrate_bps = _get_field(spec, "audio_bitrate_bps", "audioBitrateBps")

    crf = _get_field(spec, "crf")
    has_b_frames = _get_field(spec, "has_b_frames", "hasBFrames")
    b_frames = _get_field(spec, "b_frames", "bFrames")
    gop_size = _get_field(spec, "gop_size", "gopSize")
    rate_control = _get_field(spec, "rate_control", "rateControl")
    chroma_subsampling = _normalize_chroma(
        _get_field(spec, "chroma_subsampling", "chromaSubsampling")
    )
    is_vfr = bool(_get_field(spec, "is_vfr", "isVfr", default=False))
    max_frame_gap_ms = _get_field(spec, "max_frame_gap_ms", "maxFrameGapMs")
    high_motion = bool(_get_field(spec, "high_motion", "highMotion", default=False))
    low_snr_context = bool(_get_field(spec, "low_snr_context", "lowSnrContext", default=False))
    is_reencoded = bool(_get_field(spec, "is_reencoded", "isReencoded", default=False))
    encode_generation = _get_field(spec, "encode_generation", "encodeGeneration")
    strict = bool(_get_field(spec, "strict", default=False))
    strict_capture = bool(_get_field(spec, "strict_capture", "strictCapture", default=False))

    warnings: List[str] = []
    rejections: List[str] = []
    info: List[str] = []

    # Branch 1: MRXR v1 lossless ROI codec
    if codec == "mrxr_v1":
        profile_raw = _get_field(spec, "mrxr_profile", "mrxrProfile", "profile", default="A")
        profile_key = _normalize_mrxr_profile(profile_raw)
        if profile_key is None:
            _append_unique(rejections, "mrxr_invalid_profile")
            roi_px = None
        else:
            roi_px = MRXR_PROFILES[profile_key]["pixels_per_frame"]

        color_space = _get_field(spec, "color_space", "colorSpace", default="sRGB")
        if not isinstance(color_space, str) or color_space.strip().lower() != "srgb":
            _append_unique(rejections, "mrxr_invalid_colorspace")

        metrics = compute_bppf(
            fps=fps,
            video_bitrate_bps=video_bitrate_bps,
            video_bytes=video_bytes,
            container_bytes=container_bytes,
            duration_sec=duration_sec,
            frame_count=frame_count,
            has_audio=False,
            roi_pixels_per_frame=roi_px,
        )
        for err in metrics["errors"]:
            _append_unique(rejections, err)
        for warn in metrics["warnings"]:
            _append_unique(warnings, warn)

        eff_fps = metrics["effective_fps"]
        if eff_fps is None:
            _append_unique(rejections, "invalid_metadata")
        else:
            if eff_fps < FPS_HARD_MIN:
                _append_unique(rejections, "fps_below_minimum")
            elif eff_fps > MRXR_FPS_MAX:
                _append_unique(rejections, "mrxr_fps_out_of_range")
            elif eff_fps < FPS_HRV_WARN_MIN:
                _append_unique(warnings, "fps_suboptimal_for_hrv")

        if max_frame_gap_ms is not None:
            if not _is_non_negative_number(max_frame_gap_ms):
                _append_unique(rejections, "invalid_metadata")
            elif float(max_frame_gap_ms) >= MAX_FRAME_GAP_MS:
                _append_unique(rejections, "frame_gap_exceeded")
        if is_vfr:
            _append_unique(warnings, "vfr_timing_risk")

        _append_unique(info, "mrxr_v1_lossless_exempt")
        band = "invalid" if rejections else "lossless"
        verdict = "reject" if rejections else ("warn" if warnings else "pass")
        return {
            "verdict": verdict,
            "codec": codec,
            "band": band,
            "bppf": metrics["bppf"],
            "bitrate_bps": metrics["bitrate_bps"],
            "bits_per_pixel_sec": metrics["bits_per_pixel_sec"],
            "kbps_per_mpx_sec": metrics["kbps_per_mpx_sec"],
            "effective_fps": eff_fps,
            "bitrate_source": metrics["source"],
            "warnings": warnings,
            "rejections": rejections,
            "info": info,
        }

    # Branch 2: Full-frame codecs (ProRes and lossy codecs)
    metrics = compute_bppf(
        width=width,
        height=height,
        fps=fps,
        video_bitrate_bps=video_bitrate_bps,
        video_bytes=video_bytes,
        container_bytes=container_bytes,
        duration_sec=duration_sec,
        frame_count=frame_count,
        has_audio=has_audio,
        audio_bitrate_bps=audio_bitrate_bps,
    )
    for err in metrics["errors"]:
        _append_unique(rejections, err)
    for warn in metrics["warnings"]:
        _append_unique(warnings, warn)

    if _is_positive_int(width) and _is_positive_int(height):
        if min(int(width), int(height)) < MIN_FRAME_DIMENSION_PX:
            _append_unique(rejections, "low_resolution")

    eff_fps = metrics["effective_fps"]
    if eff_fps is None:
        _append_unique(rejections, "invalid_metadata")
    else:
        if eff_fps < FPS_HARD_MIN:
            _append_unique(rejections, "fps_below_minimum")
        elif eff_fps < FPS_HRV_WARN_MIN:
            _append_unique(warnings, "fps_suboptimal_for_hrv")

    if max_frame_gap_ms is not None:
        if not _is_non_negative_number(max_frame_gap_ms):
            _append_unique(rejections, "invalid_metadata")
        elif float(max_frame_gap_ms) >= MAX_FRAME_GAP_MS:
            _append_unique(rejections, "frame_gap_exceeded")
    if is_vfr:
        _append_unique(warnings, "vfr_timing_risk")

    bppf = metrics["bppf"]
    band = "unknown"

    if codec == "prores":
        _append_unique(info, "prores_intra_mezzanine")
        if bppf is not None:
            if bppf < tier_spec["hard_reject_bppf"]:
                band = "hard_reject"
                _append_unique(rejections, "heavy_compression")
            elif bppf < tier_spec["safe_stationary_bppf"]:
                band = "elevated_risk"
                _append_unique(warnings, "moderate_compression")
            else:
                band = "safe_robust"
        else:
            if strict:
                _append_unique(rejections, "missing_bitrate_metadata")
                band = "unknown"
            else:
                band = "safe_robust"
    else:
        if codec == "unknown":
            _append_unique(warnings, "unknown_codec_conservative_floor")
        elif codec == "av1":
            _append_unique(info, "av1_evidence_gap_note")

        if bppf is not None:
            if bppf < tier_spec["hard_reject_bppf"]:
                band = "hard_reject"
                _append_unique(rejections, "heavy_compression")
            elif bppf < tier_spec["elevated_risk_max_bppf"]:
                band = "elevated_risk"
                _append_unique(warnings, "moderate_compression")
            elif bppf < tier_spec["safe_stationary_bppf"]:
                band = "marginal"
                _append_unique(warnings, "marginal_compression")
            elif bppf < tier_spec["safe_robust_bppf"]:
                band = "safe_stationary"
                if high_motion or low_snr_context:
                    _append_unique(warnings, "motion_or_low_snr_bitrate_margin")
            else:
                band = "safe_robust"
        elif metrics["source"] == "missing":
            band = "unknown"
            if strict:
                _append_unique(rejections, "missing_bitrate_metadata")
            else:
                _append_unique(warnings, "missing_bitrate_metadata")

        # Optional CRF check
        if crf is not None:
            if not _is_non_negative_number(crf):
                _append_unique(rejections, "invalid_metadata")
            else:
                crf_val = float(crf)
                if tier_spec["crf_reject"] is not None and crf_val >= tier_spec["crf_reject"]:
                    _append_unique(rejections, "crf_hard_reject")
                elif tier_spec["crf_warn"] is not None and crf_val >= tier_spec["crf_warn"]:
                    _append_unique(warnings, "crf_elevated_risk")

        # Double compression check
        if encode_generation is not None and not _is_positive_int(encode_generation):
            _append_unique(rejections, "invalid_metadata")
        elif is_reencoded or (encode_generation is not None and int(encode_generation) >= 2):
            _append_unique(warnings, "double_compression_risk")
            if bppf is not None and bppf < ELEVATED_RISK_MAX_BPPF:
                _append_unique(rejections, "double_compression_collapse_risk")

        # B-frame checks
        b_frames_active = False
        if b_frames is not None:
            if not _is_non_negative_int(b_frames):
                _append_unique(rejections, "invalid_metadata")
            elif int(b_frames) > 0:
                b_frames_active = True
        if has_b_frames is True:
            b_frames_active = True

        if b_frames_active:
            target = rejections if strict_capture else warnings
            _append_unique(target, "b_frames_enabled")
            if bppf is not None and bppf < ELEVATED_RISK_MAX_BPPF:
                _append_unique(target, "b_frames_low_bitrate_compound_risk")

        # GOP checks
        if gop_size is not None:
            if not _is_positive_int(gop_size):
                _append_unique(rejections, "invalid_metadata")
            else:
                gop_val = int(gop_size)
                if gop_val > GOP_SHORT_MAX:
                    _append_unique(warnings, "long_gop_interval")
                if gop_val > 1 and bppf is not None and bppf < ELEVATED_RISK_MAX_BPPF:
                    _append_unique(warnings, "inter_frame_gop_at_low_bitrate")
                if (
                    gop_val > 1
                    and bppf is not None
                    and bppf < SAFE_STATIONARY_BPPF
                    and eff_fps is not None
                ):
                    keyframe_hz = eff_fps / float(gop_val)
                    if CARDIAC_BAND_HZ_MIN <= keyframe_hz <= CARDIAC_BAND_HZ_MAX:
                        _append_unique(warnings, "gop_cardiac_band_aliasing")

        # Rate-control checks
        if isinstance(rate_control, str) and rate_control.strip():
            rc = rate_control.strip().lower()
            if rc == "webrtc_cbr":
                if strict_capture or (bppf is not None and bppf < ELEVATED_RISK_MAX_BPPF):
                    _append_unique(rejections, "webrtc_cbr_unsafe")
                else:
                    _append_unique(warnings, "webrtc_cbr_unsafe")
            elif rc == "cbr" and bppf is not None and bppf < SAFE_ROBUST_BPPF:
                _append_unique(warnings, "cbr_rate_control_risk")

        # Chroma 4:2:0 quantization risk
        if chroma_subsampling == "4:2:0" and bppf is not None and bppf < SAFE_STATIONARY_BPPF:
            _append_unique(warnings, "chroma_420_quantization_risk")

    verdict = "reject" if rejections else ("warn" if warnings else "pass")
    return {
        "verdict": verdict,
        "codec": codec,
        "band": band,
        "bppf": bppf,
        "bitrate_bps": metrics["bitrate_bps"],
        "bits_per_pixel_sec": metrics["bits_per_pixel_sec"],
        "kbps_per_mpx_sec": metrics["kbps_per_mpx_sec"],
        "effective_fps": eff_fps,
        "bitrate_source": metrics["source"],
        "warnings": warnings,
        "rejections": rejections,
        "info": info,
    }


def recommended_mediarecorder_min_bps(width: int, height: int, fps: float) -> int:
    """Compute MirrXor's recommended MediaRecorder videoBitsPerSecond floor."""
    if not (_is_positive_int(width) and _is_positive_int(height) and _is_positive_number(fps)):
        raise ValueError("width, height, and fps must be positive finite values")
    pixels = int(width) * int(height)
    scaled = int(math.ceil(0.19 * pixels * float(fps)))
    if pixels <= 640 * 480:
        return max(3_000_000, scaled)
    if pixels <= 1280 * 720:
        return max(6_000_000, scaled)
    return max(12_000_000, scaled)


def select_mediarecorder_config(
    width: int = 1280,
    height: int = 720,
    fps: float = 30.0,
    is_type_supported: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Select the recommended MirrXor browser MediaRecorderOptions."""
    min_bps = recommended_mediarecorder_min_bps(width, height, fps)
    chosen_mime: Optional[str] = None
    if is_type_supported is None:
        chosen_mime = MEDIARECORDER_MIME_PREFERENCE[0]
    else:
        for candidate in MEDIARECORDER_MIME_PREFERENCE:
            if is_type_supported(candidate):
                chosen_mime = candidate
                break

    options: Dict[str, Any] = {"videoBitsPerSecond": min_bps}
    if chosen_mime is not None:
        options["mimeType"] = chosen_mime
    return {
        "options": options,
        "audio": False,
        "constraints": {
            "audio": False,
            "video": {
                "width": {"ideal": int(width), "max": int(width)},
                "height": {"ideal": int(height), "max": int(height)},
                "frameRate": {"ideal": float(fps), "min": 24, "max": float(fps)},
            },
        },
        "recommended_min_bps": min_bps,
        "target_bppf": min_bps / (int(width) * int(height) * float(fps)),
    }


def validate_mediarecorder_config(config: Mapping[str, Any]) -> Dict[str, Any]:
    """Validate browser MediaRecorder capture settings and optional realized blob."""
    width = _get_field(config, "width")
    height = _get_field(config, "height")
    fps = _get_field(config, "fps")
    mime_type = _get_field(config, "mime_type", "mimeType", default="")
    requested_bps = _get_field(
        config,
        "requested_video_bps",
        "requestedVideoBitsPerSecond",
        "videoBitsPerSecond",
    )
    actual_bps = _get_field(config, "actual_video_bps", "actualVideoBitsPerSecond")
    browser_raw = _get_field(config, "browser", default="unknown")
    browser = str(browser_raw).strip().lower() if browser_raw is not None else "unknown"
    audio_enabled = bool(_get_field(config, "audio_enabled", "audioEnabled", default=False))
    transport_raw = _get_field(config, "transport", default="local_mediarecorder")
    transport = (
        str(transport_raw).strip().lower() if transport_raw is not None else "local_mediarecorder"
    )
    blob_bytes = _get_field(config, "blob_bytes", "blobBytes")
    duration_sec = _get_field(config, "duration_sec", "durationSec")
    frame_count = _get_field(config, "frame_count", "frameCount")

    warnings: List[str] = []
    rejections: List[str] = []
    info: List[str] = []

    codec = normalize_codec(mime_type) if isinstance(mime_type, str) and mime_type.strip() else "unknown"

    if audio_enabled:
        _append_unique(rejections, "audio_track_must_be_disabled")
    if transport == "webrtc":
        _append_unique(rejections, "webrtc_transport_forbidden")

    geometry_valid = _is_positive_int(width) and _is_positive_int(height)
    fps_valid = _is_positive_number(fps)
    if not geometry_valid or not fps_valid:
        _append_unique(rejections, "invalid_metadata")
    else:
        if min(int(width), int(height)) < MIN_FRAME_DIMENSION_PX:
            _append_unique(rejections, "low_resolution")
        fps_f = float(fps)
        if fps_f < FPS_HARD_MIN:
            _append_unique(rejections, "fps_below_minimum")
        elif fps_f < FPS_HRV_WARN_MIN:
            _append_unique(warnings, "fps_below_capture_floor")

    if requested_bps is not None and not _is_positive_number(requested_bps):
        _append_unique(rejections, "invalid_metadata")
    if actual_bps is not None and not _is_positive_number(actual_bps):
        _append_unique(rejections, "invalid_metadata")

    if codec == "vp8":
        _append_unique(warnings, "vp8_not_preferred")
    elif codec == "av1":
        _append_unique(warnings, "av1_realtime_frame_drop_risk")

    effective_bps: Optional[float] = None
    recommended_min_bps: Optional[int] = None
    effective_bppf: Optional[float] = None

    if requested_bps is None and actual_bps is None:
        effective_bps = float(BROWSER_DEFAULT_VIDEO_BPS.get(browser, 2_500_000))
        _append_unique(warnings, "implicit_browser_default_bitrate")
    elif actual_bps is not None and _is_positive_number(actual_bps):
        effective_bps = float(actual_bps)
        if (
            requested_bps is not None
            and _is_positive_number(requested_bps)
            and float(actual_bps) < 0.90 * float(requested_bps)
        ):
            _append_unique(warnings, "browser_clamped_bitrate")
    elif requested_bps is not None and _is_positive_number(requested_bps):
        effective_bps = float(requested_bps)

    if geometry_valid and fps_valid:
        recommended_min_bps = recommended_mediarecorder_min_bps(int(width), int(height), float(fps))
        if effective_bps is not None:
            effective_bppf = effective_bps / (int(width) * int(height) * float(fps))
            if effective_bppf < DEFAULT_HARD_REJECT_BPPF:
                _append_unique(rejections, "heavy_compression")
            elif effective_bppf < ELEVATED_RISK_MAX_BPPF:
                _append_unique(rejections, "mediarecorder_below_safe_capture_floor")
            elif effective_bps < recommended_min_bps:
                _append_unique(warnings, "mediarecorder_below_recommended_floor")

    realized_bppf: Optional[float] = None
    if blob_bytes is not None:
        realized = compute_bppf(
            width=width,
            height=height,
            fps=fps,
            video_bytes=blob_bytes,
            duration_sec=duration_sec,
            frame_count=frame_count,
            has_audio=audio_enabled,
        )
        if realized["errors"]:
            for err in realized["errors"]:
                _append_unique(rejections, err)
        elif realized["bppf"] is not None:
            realized_bppf = realized["bppf"]
            if realized_bppf < DEFAULT_HARD_REJECT_BPPF:
                _append_unique(rejections, "realized_heavy_compression")
            elif realized_bppf < ELEVATED_RISK_MAX_BPPF:
                _append_unique(rejections, "realized_below_safe_capture_floor")
            elif realized_bppf < SAFE_ROBUST_BPPF:
                _append_unique(warnings, "realized_below_robust_floor")

    verdict = "reject" if rejections else ("warn" if warnings else "pass")
    return {
        "verdict": verdict,
        "codec": codec,
        "effective_bps": effective_bps,
        "recommended_min_bps": recommended_min_bps,
        "bppf": effective_bppf,
        "realized_bppf": realized_bppf,
        "warnings": warnings,
        "rejections": rejections,
        "info": info,
    }


def _recommended_avassetwriter_min_bps(codec: str, width: int, height: int, fps: float) -> int:
    pixels = int(width) * int(height)
    if codec == "hevc" or codec == "h265":
        scaled = int(math.ceil(0.19 * pixels * float(fps)))
        if pixels <= 640 * 480:
            return max(3_000_000, scaled)
        if pixels <= 1280 * 720:
            return max(6_000_000, scaled)
        return max(12_000_000, scaled)
    # H.264 default
    scaled = int(math.ceil(0.24 * pixels * float(fps)))
    if pixels <= 640 * 480:
        return max(4_000_000, scaled)
    if pixels <= 1280 * 720:
        return max(8_000_000, scaled)
    return max(15_000_000, scaled)


def recommended_avassetwriter_settings(
    tier: str = "h264",
    width: int = 1280,
    height: int = 720,
    fps: float = 30.0,
    all_intra: bool = False,
) -> Dict[str, Any]:
    """Generate recommended macOS AVAssetWriter settings matching Section 4.2."""
    codec = normalize_codec(tier)
    if codec == "prores":
        return {
            "AVVideoCodecKey": "proRes422LT",
            "AVVideoWidthKey": int(width),
            "AVVideoHeightKey": int(height),
            "fps": float(fps),
            "audio_enabled": False,
            "cfr_locked": True,
        }
    if codec == "h265":
        min_bps = _recommended_avassetwriter_min_bps("h265", width, height, fps)
        return {
            "AVVideoCodecKey": "hevc",
            "AVVideoWidthKey": int(width),
            "AVVideoHeightKey": int(height),
            "fps": float(fps),
            "audio_enabled": False,
            "cfr_locked": True,
            "AVVideoCompressionPropertiesKey": {
                "AVVideoAllowFrameReorderingKey": False,
                "AVVideoMaxKeyFrameIntervalKey": 1 if all_intra else 15,
                "AVVideoAverageBitRateKey": max(15_000_000, min_bps) if all_intra else min_bps,
            },
        }
    min_bps = _recommended_avassetwriter_min_bps("h264", width, height, fps)
    return {
        "AVVideoCodecKey": "h264",
        "AVVideoWidthKey": int(width),
        "AVVideoHeightKey": int(height),
        "fps": float(fps),
        "audio_enabled": False,
        "cfr_locked": True,
        "AVVideoCompressionPropertiesKey": {
            "AVVideoAllowFrameReorderingKey": False,
            "AVVideoMaxKeyFrameIntervalKey": 1 if all_intra else 15,
            "AVVideoProfileLevelKey": "AVVideoProfileLevelH264HighAutoLevel",
            "AVVideoAverageBitRateKey": max(15_000_000, min_bps) if all_intra else min_bps,
        },
    }


def validate_avassetwriter_config(config: Mapping[str, Any]) -> Dict[str, Any]:
    """Validate macOS AVAssetWriter settings against Section 6 / Section 4.2."""
    props = _get_field(
        config,
        "AVVideoCompressionPropertiesKey",
        "compression_properties",
        "compressionProperties",
        default={},
    )
    if not isinstance(props, Mapping):
        props = {}

    codec_raw = _get_field(config, "AVVideoCodecKey", "codec")
    codec = normalize_codec(codec_raw)
    width = _get_field(config, "AVVideoWidthKey", "width")
    height = _get_field(config, "AVVideoHeightKey", "height")
    fps = _get_field(config, "fps", "frame_rate", "frameRate")
    audio_enabled = bool(_get_field(config, "audio_enabled", "audioEnabled", default=False))
    cfr_locked = _get_field(config, "cfr_locked", "cfrLocked")

    allow_reordering = _get_field(
        props,
        "AVVideoAllowFrameReorderingKey",
        "allow_frame_reordering",
        "allowFrameReordering",
        default=_get_field(
            config,
            "AVVideoAllowFrameReorderingKey",
            "allow_frame_reordering",
            "allowFrameReordering",
        ),
    )
    max_keyframe = _get_field(
        props,
        "AVVideoMaxKeyFrameIntervalKey",
        "max_keyframe_interval",
        "maxKeyFrameInterval",
        default=_get_field(
            config,
            "AVVideoMaxKeyFrameIntervalKey",
            "max_keyframe_interval",
            "maxKeyFrameInterval",
        ),
    )
    avg_bitrate = _get_field(
        props,
        "AVVideoAverageBitRateKey",
        "average_bitrate_bps",
        "averageBitRate",
        default=_get_field(
            config,
            "AVVideoAverageBitRateKey",
            "average_bitrate_bps",
            "averageBitRate",
        ),
    )

    warnings: List[str] = []
    rejections: List[str] = []
    info: List[str] = []

    if audio_enabled:
        _append_unique(rejections, "audio_track_must_be_disabled")
    if cfr_locked is False:
        _append_unique(warnings, "vfr_capture_unlocked")

    geometry_valid = _is_positive_int(width) and _is_positive_int(height)
    fps_valid = _is_positive_number(fps)
    if not geometry_valid or not fps_valid:
        _append_unique(rejections, "invalid_metadata")
    else:
        if min(int(width), int(height)) < MIN_FRAME_DIMENSION_PX:
            _append_unique(rejections, "low_resolution")
        fps_f = float(fps)
        if fps_f < FPS_HARD_MIN:
            _append_unique(rejections, "fps_below_minimum")
        elif fps_f < FPS_HRV_WARN_MIN:
            _append_unique(warnings, "fps_below_capture_floor")

    bppf: Optional[float] = None
    recommended_min_bps: Optional[int] = None
    tier = "unsupported"

    if codec == "prores":
        tier = "prores_all_intra"
        _append_unique(info, "prores_intra_mezzanine")
        if avg_bitrate is not None:
            if not _is_positive_number(avg_bitrate):
                _append_unique(rejections, "invalid_metadata")
            elif geometry_valid and fps_valid:
                bppf = float(avg_bitrate) / (int(width) * int(height) * float(fps))
                if bppf < PRORES_HARD_REJECT_BPPF:
                    _append_unique(rejections, "heavy_compression")
    elif codec in {"h264", "h265"}:
        # 1. B-frame reordering MUST be explicitly disabled
        if allow_reordering is True:
            _append_unique(rejections, "b_frames_reordering_enabled")
        elif allow_reordering is False:
            pass
        else:
            _append_unique(rejections, "frame_reordering_unspecified_defaults_enabled")

        # 2. Keyframe interval
        is_all_intra = False
        if max_keyframe is None:
            _append_unique(warnings, "max_keyframe_interval_unspecified")
        elif not _is_positive_int(max_keyframe):
            _append_unique(rejections, "invalid_metadata")
        else:
            kf_val = int(max_keyframe)
            if kf_val == 1:
                is_all_intra = True
            elif kf_val > GOP_SHORT_MAX:
                _append_unique(warnings, "long_gop_interval")

        prefix = "h264" if codec == "h264" else "hevc"
        if is_all_intra:
            tier = f"{prefix}_all_intra"
        elif max_keyframe is not None and _is_positive_int(max_keyframe) and int(max_keyframe) <= GOP_SHORT_MAX:
            tier = f"{prefix}_short_gop"
        else:
            tier = f"{prefix}_long_or_default_gop"

        # 3. Bitrate floor
        if avg_bitrate is None:
            _append_unique(rejections, "average_bitrate_unspecified")
        elif not _is_positive_number(avg_bitrate):
            _append_unique(rejections, "invalid_metadata")
        elif geometry_valid and fps_valid:
            recommended_min_bps = _recommended_avassetwriter_min_bps(
                codec, int(width), int(height), float(fps)
            )
            avg_bps_f = float(avg_bitrate)
            bppf = avg_bps_f / (int(width) * int(height) * float(fps))
            if bppf < DEFAULT_HARD_REJECT_BPPF:
                _append_unique(rejections, "heavy_compression")
            elif bppf < ELEVATED_RISK_MAX_BPPF:
                _append_unique(rejections, "avassetwriter_below_safe_capture_floor")
            elif avg_bps_f < recommended_min_bps:
                _append_unique(warnings, "avassetwriter_below_recommended_floor")

            if (
                is_all_intra
                and int(width) * int(height) >= 1280 * 720
                and avg_bps_f < 15_000_000
            ):
                _append_unique(warnings, "all_intra_bitrate_below_recommended")
    else:
        _append_unique(rejections, "unsupported_avassetwriter_codec")

    verdict = "reject" if rejections else ("warn" if warnings else "pass")
    return {
        "verdict": verdict,
        "codec": codec,
        "tier": tier,
        "bppf": bppf,
        "recommended_min_bps": recommended_min_bps,
        "warnings": warnings,
        "rejections": rejections,
        "info": info,
    }


def evaluate_vector(vector: Mapping[str, Any]) -> Dict[str, Any]:
    """Dispatch a test vector entry to the matching validator."""
    kind = vector["kind"]
    payload = vector["input"]
    if kind == "stream":
        return evaluate_stream(payload)
    if kind == "mediarecorder":
        return validate_mediarecorder_config(payload)
    if kind == "avassetwriter":
        return validate_avassetwriter_config(payload)
    raise ValueError(f"Unknown vector kind: {kind}")


def _evaluate_by_kind(payload: Mapping[str, Any], kind: str) -> Dict[str, Any]:
    if kind == "stream":
        return evaluate_stream(payload)
    if kind == "mediarecorder":
        return validate_mediarecorder_config(payload)
    if kind == "avassetwriter":
        return validate_avassetwriter_config(payload)
    raise ValueError(f"Unknown compression check kind: {kind}")


def _summarize_verdicts(results: List[Mapping[str, Any]]) -> Dict[str, int]:
    counts = {"total": len(results), "pass": 0, "warn": 0, "reject": 0}
    for res in results:
        verdict = res.get("verdict")
        if verdict in counts:
            counts[verdict] += 1
    return counts


def check_payload(payload: Any, default_kind: str = "stream") -> Dict[str, Any]:
    """Evaluate a JSON spec, vector bundle, or list of specs for bench CLI."""
    if isinstance(payload, Mapping):
        if "vectors" in payload and isinstance(payload["vectors"], list):
            ordered: Dict[str, Dict[str, Any]] = {}
            for vec in payload["vectors"]:
                if not isinstance(vec, Mapping) or "id" not in vec:
                    raise ValueError("Each vector entry must be an object with 'id', 'kind', and 'input'")
                ordered[str(vec["id"])] = evaluate_vector(vec)
            return {
                "mode": "vectors",
                "results": ordered,
                "summary": _summarize_verdicts(list(ordered.values())),
            }
        if "kind" in payload and "input" in payload and isinstance(payload["input"], Mapping):
            return evaluate_vector(payload)
        return _evaluate_by_kind(payload, default_kind)
    if isinstance(payload, list):
        evaluated: List[Dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, Mapping):
                raise ValueError("Each batch entry must be a JSON object")
            if "kind" in item and "input" in item and isinstance(item["input"], Mapping):
                evaluated.append(evaluate_vector(item))
            else:
                item_kind = str(item.get("kind", default_kind))
                evaluated.append(_evaluate_by_kind(item, item_kind))
        return {
            "mode": "batch",
            "results": evaluated,
            "summary": _summarize_verdicts(evaluated),
        }
    raise ValueError("Compression check payload must be a JSON object or array")


def has_rejections(report: Mapping[str, Any]) -> bool:
    """Return True if a single or batch compression-check report has any reject verdict."""
    if "summary" in report and isinstance(report["summary"], Mapping):
        return int(report["summary"].get("reject", 0)) > 0
    return report.get("verdict") == "reject"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="MirrXor 0.015 bppf compression guard CLI")
    parser.add_argument("--vectors", help="Path to test_vectors.json to evaluate and print JSON")
    args = parser.parse_args(argv)
    if args.vectors:
        with open(args.vectors, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        results = {vec["id"]: evaluate_vector(vec) for vec in data["vectors"]}
        print(json.dumps(results, sort_keys=True))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
