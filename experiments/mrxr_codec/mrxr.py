"""MRXR v1 Lossless ROI-Tile Replay Codec (Pure Python 3.9+ stdlib, zero dependencies).

Wire format locked in experiments/mrxr_codec/README.md and
docs/replay-video-privacy-design.md (Section 6.1).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
import random
import struct
import sys
from typing import Dict, List, Optional, Sequence, Tuple
import zlib

MRXR_MIME = "application/vnd.mirrxor.roi+deflate"
MRXR_MAGIC = b"MRXR"
MRXR_VERSION = 1
HEADER_BYTES = 24
CHUNK_HEADER_BYTES = 16
TELEMETRY_BYTES = 48
MAX_FRAMES = 1800
MAX_KEYFRAME_INTERVAL = 60
MIN_FPS_MILLI = 15000
MAX_FPS_MILLI = 60000
MAX_PTS_US = 120_000_000  # 120 s relative cap (structurally blocks epoch timestamps)
MAX_MRXR_BYTES = 16 * 1024 * 1024  # 16 MiB hard ceiling

FLAG_SRGB = 0x01
FLAG_SOURCE_MAC = 0x02
FLAG_AE_LOCKED = 0x04
FLAG_AWB_LOCKED = 0x08
FLAG_RESERVED_MASK = 0xF0

TILE_NAMES: Tuple[str, ...] = ("forehead", "left_cheek", "right_cheek", "bg_ref")

_HEADER_STRUCT = struct.Struct("<4sBBBBIIII")
_CHUNK_HEADER_STRUCT = struct.Struct("<IHHII")
_TELEMETRY_STRUCT = struct.Struct("<I16H3HHHBB")
assert _HEADER_STRUCT.size == HEADER_BYTES
assert _CHUNK_HEADER_STRUCT.size == CHUNK_HEADER_BYTES
assert _TELEMETRY_STRUCT.size == TELEMETRY_BYTES

# Precomputed ZigZag tables for C-speed CPython map() / bytes.translate() operations.
# Python list indexing wraps negative indices (-255..-1 -> 1..255), so
# _ZZ_ENC_TABLE[cur - prev] == zigzag((cur - prev) & 0xFF) for all cur, prev in 0..255.
_ZZ_ENC_TABLE: List[int] = [
    (d << 1) if d < 128 else (((256 - d) << 1) - 1)
    for d in range(256)
]
_ZZ_DEC_BYTES: bytes = bytes(
    (zz >> 1) if (zz & 1) == 0 else ((256 - ((zz + 1) >> 1)) & 0xFF)
    for zz in range(256)
)
_MOD256_TABLE: List[int] = list(range(256)) + list(range(256))


class MrxrError(ValueError):
    """Fail-closed MRXR v1 format or validation error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class TileSpec:
    name: str
    width: int
    height: int

    @property
    def pixels(self) -> int:
        return self.width * self.height


@dataclass(frozen=True)
class ProfileSpec:
    id: int
    name: str
    tiles: Tuple[TileSpec, ...]

    @property
    def pixels_per_frame(self) -> int:
        return sum(t.pixels for t in self.tiles)

    @property
    def bytes_per_frame(self) -> int:
        return self.pixels_per_frame * 3


PROFILES: Dict[int, ProfileSpec] = {
    1: ProfileSpec(
        id=1,
        name="Profile A",
        tiles=(
            TileSpec("forehead", 64, 32),
            TileSpec("left_cheek", 32, 32),
            TileSpec("right_cheek", 32, 32),
            TileSpec("bg_ref", 32, 16),
        ),
    ),
    2: ProfileSpec(
        id=2,
        name="Profile B",
        tiles=(
            TileSpec("forehead", 32, 16),
            TileSpec("left_cheek", 24, 24),
            TileSpec("right_cheek", 24, 24),
            TileSpec("bg_ref", 16, 16),
        ),
    ),
}


@dataclass(frozen=True)
class TelemetryFrame:
    pts_us: int
    roi_rects_norm: Tuple[Tuple[int, int, int, int], ...]  # 4 x (x, y, w, h) in 0..65535
    skin_frac_milli: Tuple[int, int, int]  # 3 x 0..1000
    clip_frac_milli: int  # 0..1000
    motion_px_deci: int  # 0..65535
    ae_step_flag: int  # 0 or 1
    awb_step_flag: int  # 0 or 1

    def to_dict(self) -> dict:
        return {
            "ptsUs": self.pts_us,
            "roiRectsNorm": [list(r) for r in self.roi_rects_norm],
            "skinFracMilli": list(self.skin_frac_milli),
            "clipFracMilli": self.clip_frac_milli,
            "motionPxDeci": self.motion_px_deci,
            "aeStepFlag": self.ae_step_flag,
            "awbStepFlag": self.awb_step_flag,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TelemetryFrame":
        return cls(
            pts_us=int(data["ptsUs"]),
            roi_rects_norm=tuple(tuple(int(v) for v in r) for r in data["roiRectsNorm"]),
            skin_frac_milli=tuple(int(v) for v in data["skinFracMilli"]),
            clip_frac_milli=int(data["clipFracMilli"]),
            motion_px_deci=int(data["motionPxDeci"]),
            ae_step_flag=int(data["aeStepFlag"]),
            awb_step_flag=int(data["awbStepFlag"]),
        )


@dataclass(frozen=True)
class MrxrHeader:
    version: int
    profile: int
    profile_name: str
    flags: int
    color_space_srgb: bool
    source_class: str
    ae_locked: bool
    awb_locked: bool
    keyframe_interval: int
    frame_count: int
    nominal_fps_milli: int
    chunk_count: int
    header_crc32: int
    pixels_per_frame: int
    bytes_per_frame: int


@dataclass
class DecodedMrxr:
    header: MrxrHeader
    telemetry: List[TelemetryFrame]
    pixels: bytearray  # contiguous frame_count * bytes_per_frame

    def get_frame_tiles(self, frame_index: int) -> Dict[str, Dict[str, object]]:
        if not (0 <= frame_index < self.header.frame_count):
            raise IndexError(f"frame_index {frame_index} out of range 0..{self.header.frame_count - 1}")
        return slice_frame_tiles(self.pixels, frame_index, self.header.profile)


def get_profile_spec(profile_id: int) -> ProfileSpec:
    spec = PROFILES.get(profile_id)
    if spec is None:
        raise MrxrError("INVALID_PROFILE", f"Unsupported MRXR profile: {profile_id}")
    return spec


def crc32_ieee(data: memoryview | bytes | bytearray) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def zigzag_encode_byte(cur: int, prev: int) -> int:
    return _ZZ_ENC_TABLE[(cur - prev) & 0xFF]


def zigzag_decode_byte(zz: int, prev: int) -> int:
    return (prev + _ZZ_DEC_BYTES[zz]) & 0xFF


def _zigzag_encode_frame(cur: memoryview, prev: memoryview) -> bytes:
    return bytes(map(_ZZ_ENC_TABLE.__getitem__, map(int.__sub__, cur, prev)))


def _zigzag_decode_frame(encoded: memoryview, prev: memoryview) -> bytes:
    deltas = bytes(encoded).translate(_ZZ_DEC_BYTES)
    return bytes(map(_MOD256_TABLE.__getitem__, map(int.__add__, prev, deltas)))


def _validate_header_fields(
    profile: int,
    flags: int,
    keyframe_interval: int,
    frame_count: int,
    nominal_fps_milli: int,
    chunk_count: int,
) -> ProfileSpec:
    spec = get_profile_spec(profile)
    if not isinstance(flags, int) or not (0 <= flags <= 0xFF):
        raise MrxrError("INVALID_FLAGS", f"Flags out of range: {flags}")
    if (flags & FLAG_SRGB) == 0:
        raise MrxrError("INVALID_COLORSPACE", "MRXR v1 requires colorSpace=sRGB flag (bit 0 = 1)")
    if (flags & FLAG_RESERVED_MASK) != 0:
        raise MrxrError("INVALID_FLAGS", f"Reserved flag bits must be 0, got 0x{flags:02x}")
    if not isinstance(keyframe_interval, int) or not (1 <= keyframe_interval <= MAX_KEYFRAME_INTERVAL):
        raise MrxrError("INVALID_KEYFRAME_INTERVAL", f"keyframeInterval must be in 1..{MAX_KEYFRAME_INTERVAL}")
    if not isinstance(frame_count, int) or not (1 <= frame_count <= MAX_FRAMES):
        raise MrxrError("INVALID_FRAME_COUNT", f"frameCount must be in 1..{MAX_FRAMES}")
    if not isinstance(nominal_fps_milli, int) or not (MIN_FPS_MILLI <= nominal_fps_milli <= MAX_FPS_MILLI):
        raise MrxrError("INVALID_FPS", f"nominalFpsMilli must be in {MIN_FPS_MILLI}..{MAX_FPS_MILLI}")
    expected_chunks = (frame_count + keyframe_interval - 1) // keyframe_interval
    if not isinstance(chunk_count, int) or chunk_count != expected_chunks or not (1 <= chunk_count <= 30):
        raise MrxrError(
            "INVALID_CHUNK_COUNT",
            f"chunkCount {chunk_count} != ceil(frameCount/keyframeInterval)={expected_chunks}",
        )
    return spec


def evaluate_roi_hygiene(roi_rects_norm: Sequence[Sequence[int]]) -> Dict[str, object]:
    """ROI De-Identification Hygiene Gate (matches mrxr.mjs evaluateRoiHygiene geometry checks)."""
    if not isinstance(roi_rects_norm, (list, tuple)) or len(roi_rects_norm) != 4:
        return {"ok": False, "reasons": ["invalid_roi_rects"]}
    norm: List[Tuple[float, float, float, float]] = []
    for rect in roi_rects_norm:
        if not isinstance(rect, (list, tuple)) or len(rect) != 4:
            return {"ok": False, "reasons": ["invalid_roi_rects"]}
        x, y, w, h = rect
        if any(isinstance(v, bool) or not isinstance(v, int) or not (0 <= v <= 65535) for v in (x, y, w, h)):
            return {"ok": False, "reasons": ["invalid_roi_rects"]}
        if w == 0 or h == 0 or x + w > 65535 or y + h > 65535:
            return {"ok": False, "reasons": ["invalid_roi_rects"]}
        norm.append((x / 65535.0, y / 65535.0, w / 65535.0, h / 65535.0))

    forehead, left_cheek, right_cheek, bg_ref = norm
    reasons: List[str] = []
    # Periocular exclusion band: y in [0.38, 0.46]
    if forehead[1] + forehead[3] > 0.38:
        reasons.append("forehead_periocular_bleed")
    if left_cheek[1] < 0.46 or right_cheek[1] < 0.46:
        reasons.append("cheek_periocular_bleed")
    # Mouth/lip exclusion: y > 0.68
    if left_cheek[1] + left_cheek[3] > 0.68 or right_cheek[1] + right_cheek[3] > 0.68:
        reasons.append("cheek_oral_bleed")
    # Nasal bridge exclusion: x in [0.48, 0.52]
    if left_cheek[0] + left_cheek[2] > 0.48 or right_cheek[0] < 0.52:
        reasons.append("cheek_nasal_bleed")

    def _overlaps(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
        return a[0] < b[0] + b[2] and a[0] + a[2] > b[0] and a[1] < b[1] + b[3] and a[1] + a[3] > b[1]

    for label, box in (("forehead", forehead), ("left_cheek", left_cheek), ("right_cheek", right_cheek)):
        if _overlaps(box, bg_ref):
            reasons.append(f"bg_overlaps_{label}")

    return {"ok": len(reasons) == 0, "reasons": reasons}


def _validate_telemetry(rec: TelemetryFrame, frame_index: int, prev_pts_us: int) -> None:
    if not (0 <= rec.pts_us <= MAX_PTS_US):
        raise MrxrError("INVALID_PTS", f"Invalid pts_us={rec.pts_us} at frame {frame_index}")
    if frame_index == 0 and rec.pts_us != 0:
        raise MrxrError("INVALID_PTS", f"Frame 0 pts_us must be 0, got {rec.pts_us}")
    if frame_index > 0 and rec.pts_us <= prev_pts_us:
        raise MrxrError(
            "NON_MONOTONIC_PTS",
            f"pts_us must strictly increase: frame {frame_index} has {rec.pts_us} <= {prev_pts_us}",
        )
    if len(rec.roi_rects_norm) != 4:
        raise MrxrError("INVALID_ROI_RECTS", f"Expected 4 roi rects at frame {frame_index}")
    for t_idx, rect in enumerate(rec.roi_rects_norm):
        if len(rect) != 4:
            raise MrxrError("INVALID_ROI_RECTS", f"roi_rects_norm[{t_idx}] must have 4 ints")
        x, y, w, h = rect
        if any(not (0 <= v <= 65535) for v in rect):
            raise MrxrError("INVALID_ROI_RECTS", f"roi_rects_norm[{t_idx}] out of u16 range")
        if w == 0 or h == 0 or x + w > 65535 or y + h > 65535:
            raise MrxrError("INVALID_ROI_RECTS", f"roi_rects_norm[{t_idx}] out of normalized bounds")
    hygiene = evaluate_roi_hygiene(rec.roi_rects_norm)
    if not hygiene["ok"]:
        raise MrxrError(
            "INVALID_ROI_RECTS",
            f"ROI hygiene violation at frame {frame_index}: {','.join(hygiene['reasons'])}",
        )
    if len(rec.skin_frac_milli) != 3 or any(not (0 <= s <= 1000) for s in rec.skin_frac_milli):
        raise MrxrError("INVALID_SKIN_FRAC", f"Invalid skin_frac_milli at frame {frame_index}")
    if not (0 <= rec.clip_frac_milli <= 1000):
        raise MrxrError("INVALID_CLIP_FRAC", f"Invalid clip_frac_milli={rec.clip_frac_milli}")
    if not (0 <= rec.motion_px_deci <= 65535):
        raise MrxrError("INVALID_MOTION", f"Invalid motion_px_deci={rec.motion_px_deci}")
    if rec.ae_step_flag not in (0, 1) or rec.awb_step_flag not in (0, 1):
        raise MrxrError("INVALID_STEP_FLAG", f"ae/awb step flags must be 0 or 1 at frame {frame_index}")


def _pack_telemetry(rec: TelemetryFrame) -> bytes:
    flat_rects = [v for rect in rec.roi_rects_norm for v in rect]
    return _TELEMETRY_STRUCT.pack(
        rec.pts_us,
        *flat_rects,
        rec.skin_frac_milli[0],
        rec.skin_frac_milli[1],
        rec.skin_frac_milli[2],
        rec.clip_frac_milli,
        rec.motion_px_deci,
        rec.ae_step_flag,
        rec.awb_step_flag,
    )


def _unpack_telemetry(buf: memoryview, offset: int) -> TelemetryFrame:
    vals = _TELEMETRY_STRUCT.unpack_from(buf, offset)
    rects = (
        (vals[1], vals[2], vals[3], vals[4]),
        (vals[5], vals[6], vals[7], vals[8]),
        (vals[9], vals[10], vals[11], vals[12]),
        (vals[13], vals[14], vals[15], vals[16]),
    )
    return TelemetryFrame(
        pts_us=vals[0],
        roi_rects_norm=rects,
        skin_frac_milli=(vals[17], vals[18], vals[19]),
        clip_frac_milli=vals[20],
        motion_px_deci=vals[21],
        ae_step_flag=vals[22],
        awb_step_flag=vals[23],
    )


def deflate_raw(data: bytes | bytearray | memoryview, level: int = 6) -> bytes:
    comp = zlib.compressobj(level, zlib.DEFLATED, -15)
    return comp.compress(data) + comp.flush()


def inflate_raw_bounded(data: bytes | bytearray | memoryview, expected_len: int) -> bytes:
    decomp = zlib.decompressobj(-15)
    try:
        out = decomp.decompress(data, expected_len + 1)
    except zlib.error as exc:
        raise MrxrError("CORRUPT_DEFLATE", f"Deflate decompression failed: {exc}") from exc

    if len(out) > expected_len or decomp.unconsumed_tail:
        raise MrxrError(
            "DECOMPRESSION_BOMB",
            f"Decompressed chunk exceeded expected length {expected_len}",
        )
    try:
        tail = decomp.flush()
    except zlib.error as exc:
        raise MrxrError("CORRUPT_DEFLATE", f"Deflate flush failed: {exc}") from exc
    if tail:
        out += tail
    if len(out) > expected_len:
        raise MrxrError(
            "DECOMPRESSION_BOMB",
            f"Decompressed chunk exceeded expected length {expected_len}",
        )
    if not decomp.eof:
        raise MrxrError("CORRUPT_DEFLATE", "Deflate stream truncated before EOF marker")
    if decomp.unused_data:
        raise MrxrError(
            "CORRUPT_DEFLATE",
            f"Deflate stream has {len(decomp.unused_data)} unexpected trailing byte(s) inside chunk",
        )
    if len(out) != expected_len:
        raise MrxrError(
            "SIZE_MISMATCH",
            f"Decompressed chunk length {len(out)} != expected {expected_len}",
        )
    return out


def parse_mrxr_header(raw_bytes: bytes | bytearray | memoryview) -> MrxrHeader:
    mv = memoryview(raw_bytes)
    if len(mv) > MAX_MRXR_BYTES:
        raise MrxrError("PAYLOAD_TOO_LARGE", f"Payload {len(mv)} exceeds 16 MiB cap")
    if len(mv) < HEADER_BYTES:
        raise MrxrError("TRUNCATED_HEADER", f"Expected at least {HEADER_BYTES} bytes, got {len(mv)}")
    magic, version, profile, flags, kf_interval, frame_count, fps_milli, chunk_count, stored_crc = (
        _HEADER_STRUCT.unpack_from(mv, 0)
    )
    if magic != MRXR_MAGIC:
        raise MrxrError("BAD_MAGIC", "Invalid MRXR magic bytes")
    if version != MRXR_VERSION:
        raise MrxrError("UNSUPPORTED_VERSION", f"Unsupported MRXR version: {version}")
    actual_crc = crc32_ieee(mv[:20])
    if stored_crc != actual_crc:
        raise MrxrError(
            "BAD_HEADER_CRC",
            f"Header CRC-32 mismatch: stored 0x{stored_crc:08x} != actual 0x{actual_crc:08x}",
        )
    spec = _validate_header_fields(profile, flags, kf_interval, frame_count, fps_milli, chunk_count)
    return MrxrHeader(
        version=version,
        profile=profile,
        profile_name=spec.name,
        flags=flags,
        color_space_srgb=bool(flags & FLAG_SRGB),
        source_class="mac" if (flags & FLAG_SOURCE_MAC) else "web",
        ae_locked=bool(flags & FLAG_AE_LOCKED),
        awb_locked=bool(flags & FLAG_AWB_LOCKED),
        keyframe_interval=kf_interval,
        frame_count=frame_count,
        nominal_fps_milli=fps_milli,
        chunk_count=chunk_count,
        header_crc32=stored_crc,
        pixels_per_frame=spec.pixels_per_frame,
        bytes_per_frame=spec.bytes_per_frame,
    )


def encode_mrxr(
    telemetry: Sequence[TelemetryFrame],
    pixels: bytes | bytearray | memoryview,
    *,
    profile: int = 1,
    flags: int = FLAG_SRGB,
    keyframe_interval: int = MAX_KEYFRAME_INTERVAL,
    nominal_fps_milli: int = 30000,
    deflate_level: int = 6,
) -> bytes:
    frame_count = len(telemetry)
    if frame_count == 0:
        raise MrxrError("INVALID_TELEMETRY", "telemetry must be non-empty")
    if (
        isinstance(keyframe_interval, bool)
        or not isinstance(keyframe_interval, int)
        or not (1 <= keyframe_interval <= MAX_KEYFRAME_INTERVAL)
    ):
        raise MrxrError("INVALID_KEYFRAME_INTERVAL", f"keyframeInterval must be in 1..{MAX_KEYFRAME_INTERVAL}")
    chunk_count = (frame_count + keyframe_interval - 1) // keyframe_interval
    spec = _validate_header_fields(
        profile, flags, keyframe_interval, frame_count, nominal_fps_milli, chunk_count
    )

    pix_mv = memoryview(pixels)
    bpf = spec.bytes_per_frame
    expected_pix = frame_count * bpf
    if len(pix_mv) != expected_pix:
        raise MrxrError("INVALID_PIXELS", f"pixels length {len(pix_mv)} != expected {expected_pix}")

    prev_pts = -1
    for idx, rec in enumerate(telemetry):
        _validate_telemetry(rec, idx, prev_pts)
        prev_pts = rec.pts_us

    header_body = struct.pack(
        "<4sBBBBIII",
        MRXR_MAGIC,
        MRXR_VERSION,
        profile,
        flags,
        keyframe_interval,
        frame_count,
        nominal_fps_milli,
        chunk_count,
    )
    header_bytes = header_body + struct.pack("<I", crc32_ieee(header_body))

    parts: List[bytes] = [header_bytes]
    total_bytes = HEADER_BYTES
    chunk_scratch = bytearray(keyframe_interval * (TELEMETRY_BYTES + bpf))

    for c in range(chunk_count):
        start_f = c * keyframe_interval
        frames_in_chunk = min(keyframe_interval, frame_count - start_f)
        tel_bytes = frames_in_chunk * TELEMETRY_BYTES
        chunk_len = tel_bytes + frames_in_chunk * bpf
        raw_chunk = memoryview(chunk_scratch)[:chunk_len]

        for lf in range(frames_in_chunk):
            packed = _pack_telemetry(telemetry[start_f + lf])
            off = lf * TELEMETRY_BYTES
            raw_chunk[off : off + TELEMETRY_BYTES] = packed

        # Intra keyframe (local frame 0)
        kf_src = start_f * bpf
        raw_chunk[tel_bytes : tel_bytes + bpf] = pix_mv[kf_src : kf_src + bpf]

        # ZigZag modulo-256 temporal residual for local frames 1..frames_in_chunk-1
        for lf in range(1, frames_in_chunk):
            cur_src = (start_f + lf) * bpf
            prev_src = cur_src - bpf
            dst = tel_bytes + lf * bpf
            raw_chunk[dst : dst + bpf] = _zigzag_encode_frame(
                pix_mv[cur_src : cur_src + bpf],
                pix_mv[prev_src : prev_src + bpf],
            )

        uncomp_crc = crc32_ieee(raw_chunk)
        compressed = deflate_raw(raw_chunk, level=deflate_level)
        raw_chunk.release()
        chunk_header = _CHUNK_HEADER_STRUCT.pack(
            c, frames_in_chunk, 0, len(compressed), uncomp_crc
        )
        total_bytes += CHUNK_HEADER_BYTES + len(compressed)
        if total_bytes > MAX_MRXR_BYTES:
            raise MrxrError("PAYLOAD_TOO_LARGE", f"Encoded MRXR exceeds 16 MiB cap ({total_bytes} bytes)")
        parts.append(chunk_header)
        parts.append(compressed)

    return b"".join(parts)


def slice_frame_tiles(
    pixels: bytes | bytearray | memoryview, frame_index: int, profile_id: int
) -> Dict[str, Dict[str, object]]:
    spec = get_profile_spec(profile_id)
    mv = memoryview(pixels)
    offset = frame_index * spec.bytes_per_frame
    out: Dict[str, Dict[str, object]] = {}
    for tile in spec.tiles:
        n = tile.pixels
        out[tile.name] = {
            "width": tile.width,
            "height": tile.height,
            "r": mv[offset : offset + n],
            "g": mv[offset + n : offset + 2 * n],
            "b": mv[offset + 2 * n : offset + 3 * n],
        }
        offset += 3 * n
    return out


def _decode_internal(raw_bytes: bytes | bytearray | memoryview, retain_pixels: bool):
    mv = memoryview(raw_bytes)
    header = parse_mrxr_header(mv)
    bpf = header.bytes_per_frame

    pixels = bytearray(header.frame_count * bpf) if retain_pixels else None
    telemetry: List[TelemetryFrame] = []

    offset = HEADER_BYTES
    global_frame = 0
    prev_pts = -1

    for c in range(header.chunk_count):
        if offset + CHUNK_HEADER_BYTES > len(mv):
            raise MrxrError("TRUNCATED_CHUNK_HEADER", f"Truncated chunk header at chunk {c}")
        chunk_idx, frames_in_chunk, reserved, comp_bytes, expected_crc = (
            _CHUNK_HEADER_STRUCT.unpack_from(mv, offset)
        )
        offset += CHUNK_HEADER_BYTES

        if chunk_idx != c:
            raise MrxrError("BAD_CHUNK_INDEX", f"Expected chunkIndex {c}, got {chunk_idx}")
        if reserved != 0:
            raise MrxrError("NONZERO_RESERVED", f"Chunk {c} reserved field must be 0, got {reserved}")
        remaining = header.frame_count - global_frame
        expected_frames = header.keyframe_interval if c < header.chunk_count - 1 else remaining
        if frames_in_chunk != expected_frames or not (1 <= frames_in_chunk <= header.keyframe_interval):
            raise MrxrError(
                "BAD_CHUNK_FRAMES",
                f"Chunk {c} framesInChunk={frames_in_chunk} != expected {expected_frames}",
            )
        if comp_bytes < 2 or offset + comp_bytes > len(mv):
            raise MrxrError(
                "TRUNCATED_CHUNK_PAYLOAD",
                f"Chunk {c} compressedBytes={comp_bytes} out of bounds",
            )

        comp_slice = mv[offset : offset + comp_bytes]
        offset += comp_bytes

        tel_bytes = frames_in_chunk * TELEMETRY_BYTES
        expected_uncomp = tel_bytes + frames_in_chunk * bpf
        raw_chunk = inflate_raw_bounded(comp_slice, expected_uncomp)

        actual_crc = crc32_ieee(raw_chunk)
        if actual_crc != expected_crc:
            raise MrxrError(
                "BAD_CHUNK_CRC",
                f"Chunk {c} CRC-32 mismatch: stored 0x{expected_crc:08x} != actual 0x{actual_crc:08x}",
            )

        raw_mv = memoryview(raw_chunk)
        for lf in range(frames_in_chunk):
            rec = _unpack_telemetry(raw_mv, lf * TELEMETRY_BYTES)
            _validate_telemetry(rec, global_frame + lf, prev_pts)
            prev_pts = rec.pts_us
            telemetry.append(rec)

        if retain_pixels and pixels is not None:
            dst_base = global_frame * bpf
            pixels[dst_base : dst_base + bpf] = raw_mv[tel_bytes : tel_bytes + bpf]
            pix_mv = memoryview(pixels)
            for lf in range(1, frames_in_chunk):
                src = tel_bytes + lf * bpf
                prev_dst = dst_base + (lf - 1) * bpf
                cur_dst = dst_base + lf * bpf
                decoded_frame = _zigzag_decode_frame(
                    raw_mv[src : src + bpf],
                    pix_mv[prev_dst : prev_dst + bpf],
                )
                pixels[cur_dst : cur_dst + bpf] = decoded_frame
            pix_mv.release()

        raw_mv.release()
        global_frame += frames_in_chunk

    if global_frame != header.frame_count:
        raise MrxrError("FRAME_COUNT_MISMATCH", f"Decoded {global_frame} != header {header.frame_count}")
    if offset != len(mv):
        raise MrxrError("TRAILING_BYTES", f"Rejecting {len(mv) - offset} trailing byte(s)")

    if not retain_pixels:
        return {
            "header": header,
            "total_bytes": len(mv),
            "duration_us": telemetry[-1].pts_us,
        }
    assert pixels is not None
    return DecodedMrxr(header=header, telemetry=telemetry, pixels=pixels)


def validate_mrxr(raw_bytes: bytes | bytearray | memoryview) -> dict:
    return _decode_internal(raw_bytes, retain_pixels=False)


def decode_mrxr(raw_bytes: bytes | bytearray | memoryview) -> DecodedMrxr:
    return _decode_internal(raw_bytes, retain_pixels=True)


FORBIDDEN_METADATA_TOKENS: Tuple[bytes, ...] = (
    b"Exif",
    b"JFIF",
    b"http://ns.adobe.com/xap",
    b"moov",
    b"ftyp",
    b"Lavf",
    b"Lavc",
    b"Apple",
    b"Chrome",
    b"QuickTime",
    b"GPSLatitude",
    b"User-Agent",
)


def scan_forbidden_metadata(raw_bytes: bytes | bytearray) -> List[str]:
    buf = bytes(raw_bytes)
    return [tok.decode("ascii") for tok in FORBIDDEN_METADATA_TOKENS if tok in buf]


def synthesize_roi_clip(
    *,
    profile: int = 1,
    frame_count: int = 1800,
    bpm: float = 72.0,
    nominal_fps: float = 30.0,
    noise_sigma: float = 2.0,
    vfr_jitter: bool = False,
    seed: int = 42,
) -> Tuple[List[TelemetryFrame], bytearray]:
    """Generate realistic synthetic 8-bit 4:4:4 sRGB ROI tiles (zero participant data).

    Models seated desk skin reflectance (forehead + cheeks) with gentle spatial
    illumination gradient, pulsatile cardiac modulation (strongest in G, weaker in
    B and R matching hemoglobin absorption), camera read noise (~1.5-2.5 LSB),
    slow respiratory/ambient drift, and an independent non-skin background tile.
    """
    spec = get_profile_spec(profile)
    rng = random.Random(seed)
    bpf = spec.bytes_per_frame
    pixels = bytearray(frame_count * bpf)
    telemetry: List[TelemetryFrame] = []

    # Canonical de-identified ROI boxes (strictly excluding eyes/nose/mouth)
    base_rects = (
        (29163, 17039, 7209, 5570),   # forehead: [0.445, 0.260, 0.110, 0.085]
        (25100, 32440, 4915, 6881),   # left_cheek: [0.383, 0.495, 0.075, 0.105]
        (35520, 32440, 4915, 6881),   # right_cheek: [0.542, 0.495, 0.075, 0.105]
        (5243, 6554, 5243, 13107),    # bg_ref: [0.080, 0.100, 0.080, 0.200]
    )

    # Precompute static spatial base image (smooth skin shading + background gradient)
    # for each tile so consecutive frames share realistic spatial structure.
    base_frame = bytearray(bpf)
    tile_baselines = {
        "forehead": (176, 132, 108),
        "left_cheek": (182, 128, 106),
        "right_cheek": (180, 127, 105),
        "bg_ref": (92, 98, 104),
    }
    off = 0
    for tile in spec.tiles:
        r0, g0, b0 = tile_baselines[tile.name]
        w, h = tile.width, tile.height
        n = tile.pixels
        for y in range(h):
            fy = (y / max(h - 1, 1)) - 0.5
            for x in range(w):
                fx = (x / max(w - 1, 1)) - 0.5
                shade = int(round(12.0 * (0.25 - (fx * fx + fy * fy))))
                idx = y * w + x
                base_frame[off + idx] = max(10, min(245, r0 + shade))
                base_frame[off + n + idx] = max(10, min(245, g0 + shade))
                base_frame[off + 2 * n + idx] = max(10, min(245, b0 + shade))
        off += 3 * n

    # Generate timestamps (either steady 30 fps or realistic VFR jitter 18-30 fps)
    pts_list: List[int] = [0]
    cur_t = 0.0
    for f in range(1, frame_count):
        if vfr_jitter:
            # Smoothly varying VFR between 18 and 30 fps
            inst_fps = 24.0 + 6.0 * math.sin(2.0 * math.pi * f / 240.0)
            dt = (1.0 / inst_fps) + rng.uniform(-0.002, 0.002)
            dt = max(0.018, dt)
        else:
            dt = 1.0 / nominal_fps
        cur_t += dt
        pts_us = int(round(cur_t * 1_000_000))
        if pts_us <= pts_list[-1]:
            pts_us = pts_list[-1] + 1
        pts_list.append(pts_us)

    # Pre-generate bounded Gaussian noise lookup table for speed (zero numpy)
    noise_pool_size = 65536
    if noise_sigma > 0.0:
        noise_pool = [int(round(rng.gauss(0.0, noise_sigma))) for _ in range(noise_pool_size)]
    else:
        noise_pool = [0]

    heart_hz = bpm / 60.0
    # Precompute clamp table for fast C-level shifting: _CLAMP[val + 256]
    clamp = [0] * 256 + list(range(256)) + [255] * 256

    for f in range(frame_count):
        t_s = pts_list[f] / 1_000_000.0
        # Cardiac pulse (fundamental + subtle 2nd harmonic dicrotic shape)
        pulse = math.sin(2.0 * math.pi * heart_hz * t_s) + 0.25 * math.sin(4.0 * math.pi * heart_hz * t_s + 0.5)
        # Slow ambient / respiratory illumination drift
        drift = 1.5 * math.sin(2.0 * math.pi * 0.22 * t_s)

        # Channel modulations (hemoglobin absorbs strongest in green)
        dr_skin = int(round(0.35 * pulse + drift))
        dg_skin = int(round(1.60 * pulse + drift))
        db_skin = int(round(0.65 * pulse + drift))
        d_bg = int(round(drift))

        dst_frame_base = f * bpf
        tile_off = 0
        for tile in spec.tiles:
            n = tile.pixels
            if tile.name == "bg_ref":
                shifts = (d_bg, d_bg, d_bg)
            else:
                shifts = (dr_skin, dg_skin, db_skin)
            for ch_idx, shift in enumerate(shifts):
                src_start = tile_off + ch_idx * n
                dst_start = dst_frame_base + src_start
                if noise_sigma > 0.0:
                    # Pick a deterministic pseudo-random slice from noise_pool
                    p0 = rng.randrange(0, noise_pool_size - n)
                    p_slice = noise_pool[p0 : p0 + n]
                    # base + shift + noise clamped to [0, 255]
                    base_slice = base_frame[src_start : src_start + n]
                    shift_256 = 256 + shift
                    pixels[dst_start : dst_start + n] = bytes(
                        clamp[b + shift_256 + nv] for b, nv in zip(base_slice, p_slice)
                    )
                else:
                    base_slice = base_frame[src_start : src_start + n]
                    shift_256 = 256 + shift
                    pixels[dst_start : dst_start + n] = bytes(
                        clamp[b + shift_256] for b in base_slice
                    )
            tile_off += 3 * n

        telemetry.append(
            TelemetryFrame(
                pts_us=pts_list[f],
                roi_rects_norm=base_rects,
                skin_frac_milli=(965, 950, 948),
                clip_frac_milli=2,
                motion_px_deci=3,
                ae_step_flag=0,
                awb_step_flag=0,
            )
        )

    return telemetry, pixels


def _resample_linear(times_s: Sequence[float], values: Sequence[float], grid_s: Sequence[float]) -> List[float]:
    out: List[float] = []
    n = len(times_s)
    j = 0
    for tg in grid_s:
        while j + 1 < n and times_s[j + 1] < tg:
            j += 1
        if j + 1 >= n or tg <= times_s[0]:
            out.append(values[0] if tg <= times_s[0] else values[-1])
        else:
            t0, t1 = times_s[j], times_s[j + 1]
            alpha = (tg - t0) / (t1 - t0) if t1 > t0 else 0.0
            out.append(values[j] + alpha * (values[j + 1] - values[j]))
    return out


def compute_pos_trace_and_metrics(
    pixels: bytes | bytearray | memoryview,
    telemetry: Sequence[TelemetryFrame],
    profile: int,
    *,
    fs_hz: float = 30.0,
) -> Dict[str, object]:
    """Pure-stdlib POS rPPG trace extraction, peak BPM, and spectral SNR (dB).

    Resamples spatial ROI means onto a uniform 30 Hz grid using exact `pts_us`
    timestamps (eliminating VFR drift), applies the standard Wang et al. POS
    48-sample overlap-add projection (matching mirror.py), and evaluates DFT
    power over 42..180 BPM.
    """
    spec = get_profile_spec(profile)
    mv = memoryview(pixels)
    bpf = spec.bytes_per_frame
    n_frames = len(telemetry)

    times_s = [rec.pts_us / 1_000_000.0 for rec in telemetry]
    r_means: List[float] = []
    g_means: List[float] = []
    b_means: List[float] = []

    # Average skin ROIs (forehead + left_cheek + right_cheek; exclude bg_ref)
    skin_tiles = spec.tiles[:3]
    total_skin_px = float(sum(t.pixels for t in skin_tiles))

    for f in range(n_frames):
        base = f * bpf
        r_sum = 0
        g_sum = 0
        b_sum = 0
        off = base
        for tile in skin_tiles:
            n = tile.pixels
            r_sum += sum(mv[off : off + n])
            g_sum += sum(mv[off + n : off + 2 * n])
            b_sum += sum(mv[off + 2 * n : off + 3 * n])
            off += 3 * n
        r_means.append(r_sum / total_skin_px)
        g_means.append(g_sum / total_skin_px)
        b_means.append(b_sum / total_skin_px)

    duration_s = times_s[-1] - times_s[0]
    n_grid = max(64, int(math.floor(duration_s * fs_hz)) + 1)
    grid_s = [times_s[0] + i / fs_hz for i in range(n_grid)]
    rr = _resample_linear(times_s, r_means, grid_s)
    gg = _resample_linear(times_s, g_means, grid_s)
    bb = _resample_linear(times_s, b_means, grid_s)

    win = 48
    out = [0.0] * n_grid
    for start in range(0, n_grid - win + 1):
        mr = max(sum(rr[start : start + win]) / win, 1.0)
        mg = max(sum(gg[start : start + win]) / win, 1.0)
        mb = max(sum(bb[start : start + win]) / win, 1.0)
        s_vec = [(gg[start + k] / mg) - (bb[start + k] / mb) for k in range(win)]
        d_vec = [
            (gg[start + k] / mg) + (bb[start + k] / mb) - 2.0 * (rr[start + k] / mr)
            for k in range(win)
        ]
        ms = sum(s_vec) / win
        md = sum(d_vec) / win
        std_s = math.sqrt(sum((v - ms) ** 2 for v in s_vec) / win)
        std_d = max(math.sqrt(sum((v - md) ** 2 for v in d_vec) / win), 1e-9)
        alpha = std_s / std_d
        p_vec = [s_vec[k] + alpha * d_vec[k] for k in range(win)]
        mp = sum(p_vec) / win
        for k in range(win):
            out[start + k] += p_vec[k] - mp

    trace = [v / win for v in out]
    mean_tr = sum(trace) / len(trace)
    n_tr = len(trace)
    # Hanning-windowed DFT over integer BPMs 42..180 (0.7..3.0 Hz)
    windowed = [
        (trace[i] - mean_tr) * (0.5 - 0.5 * math.cos(2.0 * math.pi * i / max(n_tr - 1, 1)))
        for i in range(n_tr)
    ]

    bpm_grid = list(range(42, 181))
    powers: List[float] = []
    two_pi_over_fs = 2.0 * math.pi / fs_hz
    for bpm_val in bpm_grid:
        omega = two_pi_over_fs * (bpm_val / 60.0)
        re = 0.0
        im = 0.0
        for i, x in enumerate(windowed):
            ang = omega * i
            re += x * math.cos(ang)
            im -= x * math.sin(ang)
        powers.append(re * re + im * im)

    peak_idx = max(range(len(powers)), key=powers.__getitem__)
    peak_bpm = float(bpm_grid[peak_idx])
    # Signal power within +/- 3 BPM of peak; noise power everywhere else in 42..180 BPM
    sig_pow = sum(powers[i] for i in range(len(powers)) if abs(i - peak_idx) <= 3)
    noise_pow = max(sum(powers[i] for i in range(len(powers)) if abs(i - peak_idx) > 3), 1e-18)
    snr_db = 10.0 * math.log10(max(sig_pow, 1e-18) / noise_pow)

    return {
        "trace": trace,
        "peak_bpm": peak_bpm,
        "snr_db": snr_db,
        "n_grid": n_grid,
    }


def pearson_r(x: Sequence[float], y: Sequence[float]) -> float:
    n = len(x)
    if n == 0 or n != len(y):
        raise ValueError("Mismatched vector lengths")
    mx = sum(x) / n
    my = sum(y) / n
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    dx = math.sqrt(sum((a - mx) ** 2 for a in x))
    dy = math.sqrt(sum((b - my) ** 2 for b in y))
    if dx == 0.0 or dy == 0.0:
        return 1.0 if dx == dy else 0.0
    return num / (dx * dy)


def _cli() -> int:
    parser = argparse.ArgumentParser(description="MRXR v1 Python stdlib codec CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Fail-closed validate a .mrxr file")
    p_val.add_argument("path")

    p_dec = sub.add_parser("inspect", help="Decode .mrxr and print JSON checksum summary")
    p_dec.add_argument("path")

    args = parser.parse_args()
    with open(args.path, "rb") as fh:
        raw = fh.read()

    if args.cmd == "validate":
        summary = validate_mrxr(raw)
        print(
            json.dumps(
                {
                    "ok": True,
                    "profile": summary["header"].profile,
                    "frameCount": summary["header"].frame_count,
                    "chunkCount": summary["header"].chunk_count,
                    "totalBytes": summary["total_bytes"],
                    "durationUs": summary["duration_us"],
                }
            )
        )
        return 0

    if args.cmd == "inspect":
        import hashlib

        decoded = decode_mrxr(raw)
        print(
            json.dumps(
                {
                    "ok": True,
                    "profile": decoded.header.profile,
                    "flags": decoded.header.flags,
                    "frameCount": decoded.header.frame_count,
                    "nominalFpsMilli": decoded.header.nominal_fps_milli,
                    "pixelsSha256": hashlib.sha256(decoded.pixels).hexdigest(),
                    "firstPtsUs": decoded.telemetry[0].pts_us,
                    "lastPtsUs": decoded.telemetry[-1].pts_us,
                }
            )
        )
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(_cli())
