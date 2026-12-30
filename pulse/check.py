"""Offline smoke check using only generated samples. Run after training."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np

from controls import fixture
from pulse import HERE, estimate, features, load_model, predict


class Checks(unittest.TestCase):
    def test_fixture(self):
        weights = load_model()
        for kind in (60, 90, 120, 'white', 'smooth', 'flat', 36, 39, 186):
            row = estimate(features(fixture(123, kind)), weights)
            self.assertEqual(row['bpm'], kind if kind in (60, 90, 120) else None)

    def test_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'config.json').write_bytes((HERE/'config.json').read_bytes())
            (folder/'model.safetensors').write_bytes(b'bad')
            with self.assertRaises(ValueError):
                load_model(folder)

    def test_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'synthetic.avi'
            out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 30, (240, 160))
            for rgb in fixture():
                frame = np.repeat(rgb[None, :, ::-1].astype('uint8'), 80, axis=1)
                out.write(np.repeat(frame, 160, axis=0))
            out.release()
            cmd = [sys.executable, str(HERE/'pulse.py'), str(path)]
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            cli = json.loads(subprocess.check_output(cmd + ['--consent']))
            self.assertEqual(cli, list(predict(path, load_model())))
            self.assertIsNone(cli[0]['bpm'])
            self.assertIn('face', cli[0]['reasons'])


if __name__ == '__main__':
    unittest.main()
