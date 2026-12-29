import unittest

import numpy as np

from expand import ROOT
import spectral as s


class TestSpectral(unittest.TestCase):
    def test_projection(self):
        x = np.random.default_rng(13).normal(size=(200, 55))
        w = s.initial()
        y = s.trace(x, w)
        z = np.fft.rfft((y-y.mean())*np.hanning(200))[14:61]
        np.testing.assert_allclose((s.design(x) @ w)[..., 0], np.c_[z.real, z.imag], atol=1e-12)

    def test_phase(self):
        for phase in (0, 1, 2):
            x = np.tile(np.sin(np.arange(200)*2*np.pi*1.5/10+phase)[:, None], (1, 55))
            self.assertEqual(s.bpm(x, s.initial()), 90)

    @unittest.skipUnless((ROOT/'spectral').exists(), 'build the CPU trainer first')
    def test_backward(self):
        rng = np.random.default_rng(24)
        x = rng.normal(size=(256, 47, 2, 54))
        target = rng.dirichlet(np.ones(47), size=256)
        actual = s.learn(x, target)
        w = s.initial()
        for _ in range(100):
            z = (x @ w)[..., 0]
            p = (z*z).sum(2)
            d = p.sum(1, keepdims=True) + 1e-6
            q = p/d
            e = q-target
            grad = (e-(q*e).sum(1, keepdims=True))/d
            w -= .025*4/256*np.einsum('ijkh,ijk,ij->h', x, z, grad)[:, None]
        np.testing.assert_allclose(actual, w, atol=2e-6)


if __name__ == '__main__':
    unittest.main()
