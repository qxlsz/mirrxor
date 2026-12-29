import unittest

import numpy as np

from empd_external import aligned, paired, reference, select, summarize


class Transfer(unittest.TestCase):
    def test_exclusion_before_cap(self):
        people = 'aabccdaeeffagbhcdi' + 'jklmnopqrstuvwxyz'
        self.assertEqual(select((p, p) for p in people), list('efghijklmnop'))
        self.assertEqual(select(zip('abcdaed', range(7))), [5])
        with self.assertRaises(ValueError):
            select(zip('abcdab', range(6)))

    def test_contact(self):
        def contact(wave):
            rows = ['Count,PPG'] + [f'{i},{x}' for i, x in enumerate(wave)]
            return '\n'.join(rows).encode()
        t = np.arange(4080)/60
        y = np.sin(2*np.pi*1.5*t)
        self.assertEqual(reference(contact(y)), 90)
        self.assertIsNone(reference(contact(y[:-1])))
        self.assertIsNone(reference(contact(y).replace(b'\n1,', b'\n0,')))
        self.assertIsNone(reference(contact(t*0)))
        y[:600] = np.sin(2*np.pi*t[:600])
        self.assertIsNone(reference(contact(y)))

    def test_clocks(self):
        t = np.arange(601)/30
        self.assertTrue(aligned([t]*3))
        self.assertFalse(aligned([t[:-1]]*3))
        self.assertFalse(aligned([t, t*1.003]))
        self.assertFalse(aligned([t, t+.041*np.sin(np.pi*t/20)]))
        bad = t.copy()
        bad[5] = bad[4]
        self.assertFalse(aligned([bad]))

    def test_suppression_and_pairing(self):
        self.assertIsNone(paired([(1, 4), (2, 2)], 'ab')['mae']['a'])
        cases = [((5, 11), (None, 10)), ((None, 0), (0, 0)), ((0, 0), (5, None)),
                 ((10, 1), (None, None))]
        report = summarize(cases)
        self.assertEqual(report['source']['paired']['mae'], dict(single=5, pos=4))
        self.assertEqual(report['source']['single'], dict(outputs=3, within5=2, over10=0))
        self.assertEqual(report['crf28']['eligible'], 4)
        self.assertEqual(report['across_encodes']['single']['n'], 1)
        self.assertIsNone(report['crf28']['paired']['mae']['pos'])

    def test_wrong_lock_stops_before_access(self):
        from empd_external import evaluate
        with self.assertRaisesRegex(ValueError, 'Sample lock'):
            evaluate([], None)

    def test_empty_and_undefined(self):
        result = summarize([])
        self.assertEqual(result['source']['eligible'], 0)
        self.assertIsNone(result['source']['paired']['mae']['single'])
        self.assertIsNone(reference(b''))

    def test_cross_encode_pairing(self):
        report = summarize([((4, 5), (0, None)), ((2, 4), (3, None)),
                            ((0, None), (9, 4)), ((None, 0), (15, 4))])
        self.assertEqual(report['across_encodes']['single'],
                         dict(n=3, mae=dict(source=2, crf28=4)))
        self.assertEqual(report['across_encodes']['pos']['n'], 1)

    def test_partial_tail_outside_window(self):
        from pathlib import Path
        import subprocess
        import tempfile
        from empd_external import prepare
        with tempfile.TemporaryDirectory() as work:
            prefix = Path(work)/'prefix.avi'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=size=160x120:rate=30:duration=25',
                            '-c:v', 'mjpeg', str(prefix)], check=True)
            data = prefix.read_bytes()
            prefix.write_bytes(data[:int(.83*len(data))])
            self.assertIsNotNone(prepare(prefix))
            prefix.write_bytes(data[:len(data)//2])
            self.assertIsNone(prepare(prefix))
