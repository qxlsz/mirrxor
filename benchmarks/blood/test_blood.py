"""Synthetic checks. Run from this folder: .tools/venv/bin/python -m unittest -v

The first class needs only NumPy. The second runs the frameworks for a few steps
and skips whatever setup.sh has not installed.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

import bench
import report
import task

HERE = Path(__file__).resolve().parent
FIXTURE = {
    'x.f32': '3b166c8b9dfed53a4449c186e6f00b9da2d7e0c86d37c615563c117ebd2a779f',
    'y.f32': 'b3e19898c89fddcdbba720525ba30ace8727e38b0468e6cdc934d2eae1988352',
    'w0.f32': '749bb759ccb4b5a7dce25faef836213d61237c2f9069a90fb1dea7f77d9eba81',
}


class Task(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.digests = task.write(cls.folder.name)
        cls.x, cls.y, cls.w0 = task.read(cls.folder.name)
        cls.labels = task.generate()[3]

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_fixture_is_the_recorded_one(self):
        self.assertEqual(self.digests, FIXTURE)
        self.assertEqual(self.x.shape, (53515, 35))
        self.assertEqual((self.y.shape, self.w0.shape), ((53515,), (35,)))
        self.assertTrue(all(a.dtype == np.float32 and np.isfinite(a).all() for a in (self.x, self.y, self.w0)))
        self.assertGreaterEqual(self.x.min(), 0)            # spectral statistics are never negative
        self.assertTrue(((55 <= self.labels) & (self.labels <= 165)).all())

    def test_targets_match_pulse_training(self):
        # pulse/train.py: np.exp(-.5*((BPM-label)/2)**2), one block of 139 rows per window.
        want = np.concatenate([np.exp(-.5 * ((np.arange(42, 181) - label) / 2)**2) for label in self.labels])
        np.testing.assert_array_equal(self.y, want.astype(np.float32))

    def test_gradient_matches_finite_differences(self):
        w = self.w0.astype(np.float64)
        g = task.gradient(self.x, self.y, w)
        for k in range(task.FEATURES):
            step = np.zeros(task.FEATURES)
            step[k] = 1e-5
            numeric = (task.loss(self.x, self.y, w + step) - task.loss(self.x, self.y, w - step)) / 2e-5
            self.assertAlmostEqual(g[k], numeric, delta=1e-8)

    def test_loss_has_the_committed_minimizer(self):
        best = task.solve(self.x, self.y)
        self.assertLess(abs(task.gradient(self.x, self.y, best)).max(), 1e-12)
        self.assertLess(task.loss(self.x, self.y, best), task.loss(self.x, self.y, self.w0))

    def test_rate_is_stable_and_descent_is_monotone(self):
        top, bottom = task.curvature(self.x)
        self.assertGreater(bottom, 0)
        self.assertLess(float(task.RATE), 1 / top)
        losses, first, w = task.descend(self.x, self.y, self.w0, 40)
        self.assertTrue(all(b < a for a, b in zip(losses, losses[1:])))
        np.testing.assert_allclose(first, task.gradient(self.x, self.y, self.w0), rtol=1e-12)
        fp32 = task.descend(self.x, self.y, self.w0, 40, np.float32)[2]
        self.assertLess(abs(fp32 - w).max(), 1e-6)

    def test_sequential_sums_shift_the_loss(self):
        # The size of the error Hemera 0.60.0 prints. See README, numerical agreement.
        exact = task.loss(self.x, self.y, self.w0)
        shifted = task.sequential_loss(self.x, self.y, self.w0)
        self.assertAlmostEqual(abs(shifted / exact - 1), 1.7e-4, delta=2e-5)

    def test_bloodtorch_lines_parse(self):
        one = int(np.float32(1).view(np.uint32))
        record = bench.parse_bloodtorch(f'cuda,refused\nsetup_ns,5\ngrad,0,{one}\nstep,0,{one},1,2,3,4\n'
                                        f'weight,0,{one}\nrss_end,9\ntotal_ns,7\n', 'cpu-tape')
        self.assertEqual((record['losses'], record['grad'], record['weights']), ([1.0], [1.0], [1.0]))
        self.assertEqual((record['step_ns'], record['cuda'], record['rss_end']), ([10], 'refused', 9))


class Published(unittest.TestCase):
    """results.json and RESULTS.md in the repository belong together and to this task."""

    def setUp(self):
        self.results = json.loads((HERE / 'results.json').read_text())

    def test_tables_come_from_the_results(self):
        self.assertEqual((HERE / 'RESULTS.md').read_text(), report.render(self.results))

    def test_results_describe_this_task(self):
        t = self.results['task']
        self.assertEqual(t['fixture_sha256'], FIXTURE)
        self.assertEqual((t['rows'], t['features'], t['steps'], t['precision']), (task.ROWS, 35, task.STEPS, 'float32'))
        self.assertEqual([(r['framework'], r['variant']) for r in self.results['variants']], bench.VARIANTS)

    def test_every_measured_variant_did_the_same_work(self):
        for row in self.results['variants']:
            if row['status'] != 'ok':
                self.assertTrue(row['reason'])
                continue
            with self.subTest(row['framework'] + ' ' + row['variant']):
                self.assertEqual((row['steps'], row['runs']), (task.STEPS, self.results['runs']))
                self.assertLess(row['grad_relative_error'], 1e-4)
                self.assertLess(abs(row['final_loss_vs_reference']), 1e-5)
                self.assertGreater(row['warm_step_ms']['min'], 0)


@unittest.skipUnless(bench.PYTHON.exists(), 'Run setup.sh for the framework checks')
class Frameworks(unittest.TestCase):
    STEPS = 8

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        task.write(cls.folder.name)
        x, y, w0 = task.read(cls.folder.name)
        cls.losses, cls.grad, cls.weights = task.descend(x, y, w0, cls.STEPS)
        cls.binary, cls.build = bench.build_bloodtorch() if (bench.TOOLS / 'blood/blood').exists() else (None, {})

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def check(self, framework, variant, loss_tolerance=1e-5):
        record = bench.trial(framework, variant, self.folder.name, self.STEPS, self.binary)
        self.assertEqual(record['status'], 'ok', record.get('reason'))
        self.assertEqual(len(record['step_ns']), self.STEPS)
        np.testing.assert_allclose(record['grad'], self.grad, atol=5e-6)
        np.testing.assert_allclose(record['weights'], self.weights, atol=5e-6)
        np.testing.assert_allclose(record['losses'], self.losses, rtol=loss_tolerance)
        self.assertGreater(record['peak_rss'], 2**20)

    def test_numpy_control(self):
        self.check('numpy', 'analytic')

    def test_pytorch(self):
        self.check('torch', 'cpu-1-thread')

    def test_hemera(self):
        self.check('hemera', 'reference', loss_tolerance=5e-4)   # its mean adds sequentially in FP32

    def test_bloodtorch(self):
        if self.binary is None:
            self.skipTest(f'No BloodTorch build: {self.build}')
        self.check('bloodtorch', 'cpu-tape')

    def test_missing_backends_are_reported_not_faked(self):
        for framework, variant in (('torch', 'cuda'), ('hemera', 'webgpu'), ('bloodtorch', 'cuda')):
            record = bench.trial(framework, variant, self.folder.name, self.STEPS, self.binary)
            self.assertEqual(record['status'], 'unavailable')
            self.assertNotIn('losses', record)

    def test_worker_rejects_unknown_variant(self):
        done = subprocess.run([str(bench.PYTHON), str(HERE / 'worker.py'), 'torch', 'nonsense', self.folder.name, '2'],
                              capture_output=True, text=True, env=bench.clean_env(bench.TOOLS / 'home'))
        self.assertEqual(json.loads(done.stdout)['status'], 'unavailable')


if __name__ == '__main__':
    sys.exit(unittest.main())
