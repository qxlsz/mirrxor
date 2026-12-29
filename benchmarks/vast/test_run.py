"""Run against the clean stage with PYTHONPATH set to its directory."""
import unittest
from unittest.mock import patch
import sys
import numpy as np
import run


class TestRank(unittest.TestCase):
    def test_independent_backend(self):
        for backend in ("torch", "blood"):
            with self.subTest(backend=backend), \
                    patch.object(sys, "argv", ["run.py", "--only", backend]), \
                    patch.dict(sys.modules, {"pynvml": unittest.mock.MagicMock()}), \
                    patch.object(run.task, "descend"), \
                    patch.object(run, "measured", side_effect=TimeoutError) as measure, \
                    patch("builtins.print"):
                sys.modules["pynvml"].nvmlDeviceGetCount.return_value = 1
                sys.modules["pynvml"].nvmlDeviceGetName.return_value = "test"
                sys.modules["pynvml"].nvmlSystemGetDriverVersion.return_value = "test"
                with self.assertRaises(TimeoutError):
                    run.main()
                self.assertEqual(measure.call_count, 1)
                cmd = measure.call_args.args[0]
                self.assertEqual("--torch" in cmd, backend == "torch")
                self.assertEqual(cmd[0].endswith("/rankcuda"), backend == "blood")

    def test_bits(self):
        r = run.blood_result("step,42,1065353216\ngrad,3204448256\nweight,0")
        self.assertEqual(r, dict(times=[42], losses=[1.], grad=[-.5], weight=[0.]))

    def test_validation(self):
        ref = [np.ones(n) for n in (200, 35, 35)]
        data = dict(zip(("losses", "grad", "weight"), ref))
        data["times"] = [10000000] * 5 + [2000000] * 195
        self.assertEqual(run.check(data.copy(), ref)["p95_ms"], 2)
        for key, value in [("weight", [1.]), ("grad", [np.nan]*35),
                           ("losses", [2.]*200), ("times", [0]*200)]:
            with self.assertRaises((AssertionError, ValueError)):
                run.check(dict(data, **{key: value}), ref)


if __name__ == "__main__":
    unittest.main()
