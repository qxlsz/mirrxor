"""Cases 5-7. Bitrate gate on synthetic clips encoded locally with FFmpeg.

Clips are seeded noise over drifting gradients, written to a temporary
directory and removed. No faces and no recordings. Tested with FFmpeg 9.1.
"""
from pathlib import Path
import re
import shutil
import tempfile
import unittest

import av

import mirror
from compression.synthetic import X264, encode, scene, transcode

COMPRESSION = {"compression", "compression_or_low_resolution"}
APP = Path(__file__).resolve().parent.parent / "browser/site/app.js"


def flags(path):
    return set().union(*(sample[2] for sample in mirror.frames(path)))


def browser_rejects(path):
    """Mirror of the file gate in browser/site/app.js. See test_control_browser_formula."""
    with av.open(str(path)) as video:
        stream = video.streams.video[0]
        duration = float(video.duration) / av.time_base
        return path.stat().st_size*8/duration/30/stream.width/stream.height < .005


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg with libx264 and libvpx required")
class Encodes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.dir = Path(cls.tmp.name)
        raw = scene()
        encode(raw, d/"clean.mp4", "-an", *X264, "-crf", "12")
        encode(raw, d/"moderate.mp4", "-an", *X264, "-crf", "28")
        encode(raw, d/"degraded.mp4", "-an", *X264, "-crf", "51")
        transcode(d/"degraded.mp4", d/"copy.mkv", "-an", "-c:v", "copy")
        transcode(d/"degraded.mp4", d/"vp9.webm", "-an", "-threads", "1",
                  "-c:v", "libvpx-vp9", "-crf", "40", "-b:v", "0")
        transcode(d/"degraded.mp4", d/"laundered.mp4", "-an", *X264, "-crf", "12")
        transcode(d/"degraded.mp4", d/"intra.avi", "-an", "-c:v", "mjpeg", "-q:v", "2")
        encode(raw, d/"fast.mp4", "-an", *X264, "-crf", "51", rate=60)
        encode(raw, d/"audio.mp4", *X264, "-crf", "51", "-c:a", "aac", "-b:a", "256k",
               "-shortest", inputs=("-f", "lavfi", "-t", "3", "-i", "sine=f=440"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # Positive controls

    def test_control_clean_not_flagged(self):
        self.assertFalse(flags(self.dir/"clean.mp4") & COMPRESSION)

    def test_control_degraded_flagged(self):
        self.assertIn("compression", flags(self.dir/"degraded.mp4"))

    def test_control_browser_formula(self):
        source = re.sub(r"\s", "", APP.read_text())
        self.assertIn("s.bytes*8/video.duration/30/w/h<.005", source)
        self.assertFalse(browser_rejects(self.dir/"clean.mp4"))
        self.assertTrue(browser_rejects(self.dir/"degraded.mp4"))

    def test_control_python_and_browser_agree_on_plain_files(self):
        for name in ("clean.mp4", "degraded.mp4"):
            path = self.dir/name
            self.assertEqual("compression" in flags(path), browser_rejects(path))

    def test_pinned_moderate_passes_bitrate_gate(self):
        # CRF 28 is where accepted windows went wrong on both held-out sets.
        # No committed evidence says which verdict is right for this clip.
        self.assertFalse(flags(self.dir/"moderate.mp4") & COMPRESSION)

    # Case 5. Missing bitrate metadata

    def test_control_metadata_is_missing(self):
        for name in ("copy.mkv", "vp9.webm"):
            with av.open(str(self.dir/name)) as video:
                self.assertFalse(video.streams.video[0].bit_rate)

    @unittest.expectedFailure
    def test_same_bitstream_without_bitrate_flagged(self):
        # Identical H.264 packets to degraded.mp4, remuxed into Matroska.
        self.assertTrue(flags(self.dir/"copy.mkv") & COMPRESSION)

    @unittest.expectedFailure
    def test_webm_without_bitrate_flagged(self):
        self.assertTrue(flags(self.dir/"vp9.webm") & COMPRESSION)

    # Case 6. Degraded source re-encoded at high bitrate

    @unittest.expectedFailure
    def test_laundered_h264_flagged(self):
        self.assertTrue(flags(self.dir/"laundered.mp4") & COMPRESSION)

    @unittest.expectedFailure
    def test_laundered_intra_flagged(self):
        self.assertTrue(flags(self.dir/"intra.avi") & COMPRESSION)

    # Case 7. Offline and browser verdicts on the same file

    @unittest.expectedFailure
    def test_parity_at_60_fps(self):
        path = self.dir/"fast.mp4"
        self.assertEqual("compression" in flags(path), browser_rejects(path))

    @unittest.expectedFailure
    def test_parity_with_audio_track(self):
        path = self.dir/"audio.mp4"
        self.assertEqual("compression" in flags(path), browser_rejects(path))

    def test_pinned_parity_direction(self):
        # Offline rejects both. The browser proxy accepts both.
        for name in ("fast.mp4", "audio.mp4"):
            self.assertIn("compression", flags(self.dir/name))
            self.assertFalse(browser_rejects(self.dir/name))


if __name__ == "__main__":
    unittest.main()
