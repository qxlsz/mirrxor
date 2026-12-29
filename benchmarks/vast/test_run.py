"""Run against the clean stage with PYTHONPATH set to its directory."""
import unittest
import numpy as np
import run


class TestRank(unittest.TestCase):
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
