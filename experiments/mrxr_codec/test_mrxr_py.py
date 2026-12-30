"""Single-threaded Python unit tests for MRXR v1 codec (Gates G1, G3, G4)."""

from __future__ import annotations

import gc
import hashlib
import resource
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mrxr import (
    CHUNK_HEADER_BYTES,
    FLAG_AE_LOCKED,
    FLAG_AWB_LOCKED,
    FLAG_SOURCE_MAC,
    FLAG_SRGB,
    HEADER_BYTES,
    MAX_MRXR_BYTES,
    PROFILES,
    TELEMETRY_BYTES,
    MrxrError,
    TelemetryFrame,
    compute_pos_trace_and_metrics,
    crc32_ieee,
    decode_mrxr,
    deflate_raw,
    encode_mrxr,
    parse_mrxr_header,
    pearson_r,
    scan_forbidden_metadata,
    synthesize_roi_clip,
    validate_mrxr,
    zigzag_decode_byte,
    zigzag_encode_byte,
)


class TestMrxrPythonCodec(unittest.TestCase):
    def test_crc32_ieee_vector(self) -> None:
        self.assertEqual(crc32_ieee(b"123456789"), 0xCBF43926)

    def test_zigzag_bijection_exhaustive(self) -> None:
        for prev in range(256):
            seen = bytearray(256)
            for cur in range(256):
                zz = zigzag_encode_byte(cur, prev)
                seen[zz] = 1
                self.assertEqual(zigzag_decode_byte(zz, prev), cur)
            self.assertEqual(sum(seen), 256)

    def test_g1_g3_g4_60s_profile_a_and_b_bit_exact_and_size_budget(self) -> None:
        # 60s @ 30fps realistic area-downsampled webcam ROI tiles (tile sigma=1.0 LSB,
        # corresponding to ~2.2 LSB raw sensor noise averaged over ~5 source pixels)
        # must meet stretch budgets (Profile A <= 10.0 MiB, Profile B <= 4.5 MiB).
        for profile, max_mib, bpm in ((1, 10.0, 72.0), (2, 4.5, 96.0)):
            telemetry, pixels = synthesize_roi_clip(
                profile=profile,
                frame_count=1800,
                bpm=bpm,
                noise_sigma=1.0,
                vfr_jitter=False,
                seed=200 + profile,
            )
            raw_sha = hashlib.sha256(pixels).hexdigest()
            raw_metrics = compute_pos_trace_and_metrics(pixels, telemetry, profile)

            encoded = encode_mrxr(
                telemetry,
                pixels,
                profile=profile,
                flags=FLAG_SRGB | FLAG_AE_LOCKED | FLAG_AWB_LOCKED,
                keyframe_interval=60,
                nominal_fps_milli=30000,
            )
            del pixels
            gc.collect()

            size_mib = len(encoded) / (1024 * 1024)
            self.assertLessEqual(
                size_mib,
                max_mib,
                f"Profile {profile} (sigma=1.0) compressed size {size_mib:.2f} MiB > {max_mib} MiB",
            )
            self.assertEqual(scan_forbidden_metadata(encoded), [])

            summary = validate_mrxr(encoded)
            self.assertEqual(summary["header"].frame_count, 1800)
            self.assertEqual(summary["header"].chunk_count, 30)

            decoded = decode_mrxr(encoded)
            del encoded
            self.assertEqual(hashlib.sha256(decoded.pixels).hexdigest(), raw_sha)
            self.assertEqual(decoded.telemetry, telemetry)

            dec_metrics = compute_pos_trace_and_metrics(decoded.pixels, decoded.telemetry, profile)
            self.assertEqual(abs(dec_metrics["snr_db"] - raw_metrics["snr_db"]), 0.0)
            self.assertEqual(abs(dec_metrics["peak_bpm"] - raw_metrics["peak_bpm"]), 0.0)
            self.assertAlmostEqual(pearson_r(raw_metrics["trace"], dec_metrics["trace"]), 1.0, places=12)
            self.assertLessEqual(abs(dec_metrics["peak_bpm"] - bpm), 1.0)
            self.assertGreater(dec_metrics["snr_db"], 6.0)
            del decoded, telemetry, raw_metrics, dec_metrics
            gc.collect()

        # High-noise low-light stress regime (un-averaged tile sigma=2.0 LSB):
        # still passes Gate G4 primary target (<= 15.0 MiB) and 16 MiB cap with 0.00 dB loss.
        tel_hi, pix_hi = synthesize_roi_clip(
            profile=1, frame_count=1800, bpm=72.0, noise_sigma=2.0, seed=299
        )
        hi_sha = hashlib.sha256(pix_hi).hexdigest()
        enc_hi = encode_mrxr(tel_hi, pix_hi, profile=1, flags=FLAG_SRGB, keyframe_interval=60)
        del pix_hi
        gc.collect()
        hi_mib = len(enc_hi) / (1024 * 1024)
        self.assertLessEqual(hi_mib, 15.0, f"Profile 1 (sigma=2.0) size {hi_mib:.2f} MiB > 15.0 MiB")
        dec_hi = decode_mrxr(enc_hi)
        del enc_hi
        self.assertEqual(hashlib.sha256(dec_hi.pixels).hexdigest(), hi_sha)
        del dec_hi, tel_hi
        gc.collect()

        # Shared-machine peak RAM check (< 150 MiB on macOS where ru_maxrss is in bytes)
        max_rss_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        max_rss_mib = max_rss_bytes / (1024 * 1024) if sys.platform == "darwin" else max_rss_bytes / 1024
        self.assertLess(max_rss_mib, 150.0, f"Python RSS {max_rss_mib:.1f} MiB >= 150 MiB")

    def test_g1_multi_bpm_and_vfr_jitter_roundtrip(self) -> None:
        # Verify 60, 138 BPM + realistic 18-30 fps VFR jitter preserves exact PTS and HR
        for bpm, vfr in ((60.0, True), (138.0, True)):
            telemetry, pixels = synthesize_roi_clip(
                profile=2,
                frame_count=600,
                bpm=bpm,
                noise_sigma=1.8,
                vfr_jitter=vfr,
                seed=int(bpm),
            )
            raw_m = compute_pos_trace_and_metrics(pixels, telemetry, profile=2)
            encoded = encode_mrxr(
                telemetry,
                pixels,
                profile=2,
                flags=FLAG_SRGB | FLAG_SOURCE_MAC,
                keyframe_interval=60,
            )
            decoded = decode_mrxr(encoded)
            self.assertEqual(decoded.header.source_class, "mac")
            self.assertEqual(decoded.pixels, pixels)
            self.assertEqual(decoded.telemetry, telemetry)
            dec_m = compute_pos_trace_and_metrics(decoded.pixels, decoded.telemetry, profile=2)
            self.assertEqual(dec_m["snr_db"], raw_m["snr_db"])
            self.assertEqual(dec_m["peak_bpm"], raw_m["peak_bpm"])
            self.assertLessEqual(abs(dec_m["peak_bpm"] - bpm), 1.5)

    def test_g3_fail_closed_corruption_and_bomb_rejection(self) -> None:
        telemetry, pixels = synthesize_roi_clip(profile=2, frame_count=12, noise_sigma=1.0, seed=11)
        valid = encode_mrxr(telemetry, pixels, profile=2, keyframe_interval=12)

        # 1. Spoofed MP4 ftyp header
        with self.assertRaises(MrxrError) as ctx:
            parse_mrxr_header(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 20)
        self.assertEqual(ctx.exception.code, "BAD_MAGIC")

        # 2. Header CRC flip
        bad_hdr = bytearray(valid)
        bad_hdr[21] ^= 0x04
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(bad_hdr)
        self.assertEqual(ctx.exception.code, "BAD_HEADER_CRC")

        # 3. Reserved flag bits set (recomputed valid header CRC)
        bad_flags = bytearray(valid)
        bad_flags[6] = FLAG_SRGB | 0x40
        struct.pack_into("<I", bad_flags, 20, crc32_ieee(bad_flags[:20]))
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(bad_flags)
        self.assertEqual(ctx.exception.code, "INVALID_FLAGS")

        # 4. Missing sRGB flag
        no_srgb = bytearray(valid)
        no_srgb[6] = 0x00
        struct.pack_into("<I", no_srgb, 20, crc32_ieee(no_srgb[:20]))
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(no_srgb)
        self.assertEqual(ctx.exception.code, "INVALID_COLORSPACE")

        # 5. Non-zero chunk reserved field
        bad_res = bytearray(valid)
        struct.pack_into("<H", bad_res, HEADER_BYTES + 6, 7)
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(bad_res)
        self.assertEqual(ctx.exception.code, "NONZERO_RESERVED")

        # 6. Wrong chunkIndex
        bad_idx = bytearray(valid)
        struct.pack_into("<I", bad_idx, HEADER_BYTES, 1)
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(bad_idx)
        self.assertEqual(ctx.exception.code, "BAD_CHUNK_INDEX")

        # 7. Chunk CRC mismatch
        bad_ccrc = bytearray(valid)
        bad_ccrc[HEADER_BYTES + 13] ^= 0x10
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(bad_ccrc)
        self.assertEqual(ctx.exception.code, "BAD_CHUNK_CRC")

        # 8. Trailing byte after final chunk
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(valid + b"\x00")
        self.assertEqual(ctx.exception.code, "TRAILING_BYTES")

        # 9. Trailing garbage bytes INSIDE deflate chunk payload
        inner_junk = bytearray(valid)
        orig_comp_len = struct.unpack_from("<I", valid, HEADER_BYTES + 8)[0]
        struct.pack_into("<I", inner_junk, HEADER_BYTES + 8, orig_comp_len + 4)
        inner_junk.extend(b"JUNK")
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(inner_junk)
        self.assertEqual(ctx.exception.code, "CORRUPT_DEFLATE")

        # 10. Truncated stream
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(valid[:-3])
        self.assertEqual(ctx.exception.code, "TRUNCATED_CHUNK_PAYLOAD")

        # 11. Decompression bomb (chunk expands beyond expected size)
        expected_uncomp = 12 * (TELEMETRY_BYTES + PROFILES[2].bytes_per_frame)
        bomb_plain = bytes(expected_uncomp * 2)
        bomb_comp = deflate_raw(bomb_plain)
        bomb_chunk_hdr = struct.pack("<IHHII", 0, 12, 0, len(bomb_comp), crc32_ieee(bomb_plain))
        bomb_file = bytes(valid[:HEADER_BYTES]) + bomb_chunk_hdr + bomb_comp
        with self.assertRaises(MrxrError) as ctx:
            decode_mrxr(bomb_file)
        self.assertEqual(ctx.exception.code, "DECOMPRESSION_BOMB")

        # 12. Wall-clock epoch pts_us blocked
        bad_tel = list(telemetry)
        bad_tel[1] = TelemetryFrame(
            pts_us=1_798_591_200,
            roi_rects_norm=bad_tel[1].roi_rects_norm,
            skin_frac_milli=bad_tel[1].skin_frac_milli,
            clip_frac_milli=bad_tel[1].clip_frac_milli,
            motion_px_deci=bad_tel[1].motion_px_deci,
            ae_step_flag=0,
            awb_step_flag=0,
        )
        with self.assertRaises(MrxrError) as ctx:
            encode_mrxr(bad_tel, pixels, profile=2)
        self.assertEqual(ctx.exception.code, "INVALID_PTS")

        # 13. Non-monotonic pts_us blocked
        bad_tel2 = list(telemetry)
        bad_tel2[2] = TelemetryFrame(
            pts_us=bad_tel2[1].pts_us,
            roi_rects_norm=bad_tel2[2].roi_rects_norm,
            skin_frac_milli=bad_tel2[2].skin_frac_milli,
            clip_frac_milli=bad_tel2[2].clip_frac_milli,
            motion_px_deci=bad_tel2[2].motion_px_deci,
            ae_step_flag=0,
            awb_step_flag=0,
        )
        with self.assertRaises(MrxrError) as ctx:
            encode_mrxr(bad_tel2, pixels, profile=2)
        self.assertEqual(ctx.exception.code, "NON_MONOTONIC_PTS")

        # 14. Oversized payload > 16 MiB rejected
        with self.assertRaises(MrxrError) as ctx:
            parse_mrxr_header(bytes(MAX_MRXR_BYTES + 1))
        self.assertEqual(ctx.exception.code, "PAYLOAD_TOO_LARGE")


if __name__ == "__main__":
    unittest.main()
