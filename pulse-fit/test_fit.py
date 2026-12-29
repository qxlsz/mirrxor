"""Synthetic tests only. Build the two local executables first."""
import io
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

import run


class FitTests(unittest.TestCase):
    def test_fit_and_reload(self):
        rows = []
        for seed, bpm in enumerate((60, 90, 120, 'shared', 'white', 'flat')):
            rgb = run.controls.fixture(seed, bpm)
            inputs = run.pulse.features(rgb)
            label = bpm if isinstance(bpm, int) else 42
            rows.append((0, '', seed, label, inputs, []))
        stream = io.BytesIO()
        run.encode(rows, stream)
        csv = subprocess.check_output([run.FIT, '--consent'], input=stream.getvalue())
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            run.save(folder, csv, rows)
            w = run.pulse.load_model(folder)
            np.testing.assert_array_equal(w, run.train.fit(rows))
            counts = run.Counter()
            for _, _, seed, _, inputs, _ in rows[:3]:
                rgb = run.controls.fixture(seed, (60, 90, 120)[seed])
                run.compare(rgb, csv, run.pulse.estimate(inputs, w), counts)
            self.assertEqual(counts['different'], 0)
            model = folder / 'model.safetensors'
            model.write_bytes(model.read_bytes()[:-1])
            with self.assertRaises(ValueError):
                run.pulse.load_model(folder)

    def test_invalid(self):
        record = np.zeros(1, dtype=run.RECORD)
        bad_label = record.tobytes()
        record['label'] = 90
        record['x'][0, 0, 0] = np.nan
        for blob in (b'', b'partial', bad_label, record.tobytes()):
            p = subprocess.run([run.FIT, '--consent'], input=blob, capture_output=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(p.stdout)
        record['x'] = 0
        p = subprocess.run([run.FIT], input=record.tobytes(), capture_output=True)
        self.assertNotEqual(p.returncode, 0)
        for bad in (b'1,2', b'nan,'*34+b'0'):
            with self.assertRaises(ValueError):
                run.parse(bad)


if __name__ == '__main__':
    unittest.main()
