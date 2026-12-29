"""No participant inputs. Optional full check uses only the frozen ranker and synthetic data."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import package_v04 as pkg


def synthetic():
    data = {}
    for group, size in pkg.GROUPS.items():
        codecs = {}
        for kind in pkg.CODECS:
            n = size*8
            a = 2 if kind == '43' else 16
            row = dict(total=n, accepted=a, within5=a, over10=0, coverage=a/n,
                       yield5=a/n, mae=1., people_with_output=1 if a == 2 else 6,
                       abstentions={'private-label': n-a})
            codecs[kind] = {'v04': row, 'gained': {'private-label': 1}}
        data[group] = dict(participants=size, excluded=0, codecs=codecs)
    for group in pkg.CONTROLS:
        data[group] = {}
        for kind in pkg.KINDS:
            row = dict(total=100, accepted=0)
            if kind in ('60', '90', '120'):
                row.update(accepted=100, mae=0.)
            data[group][kind] = {'v04': row}
    return data


class Packaging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.source = self.base/'src'
        self.output = self.base/'output'
        self.record = self.base/'record'
        self.metrics = self.base/'input'
        self.metrics.write_bytes(pkg.encoded(synthetic()))
        self.model = self.source/pkg.PREFIX
        (self.model/'checkpoint').mkdir(parents=True)
        (self.model/pkg.MODEL).write_bytes(b'test-only')
        self.digest = pkg.sha(b'test-only')
        config = dict(model_type='mirrxor_pulse_v04', entrypoint='v04.py',
                      sha256=self.digest, window_seconds=20, sampling_hz=30,
                      search_bpm=[42, 180], output_bpm=[55, 165], training_people=27,
                      training_windows={'avi': 171, '28': 171, '43': 176})
        (self.model/pkg.CONFIG).write_bytes(pkg.encoded(config))
        for key in (*pkg.CODE, 'controls.py'):
            (self.model/key).write_text(key)
            (self.source/key).write_text(key)
        for key in ('compare_v04.py', 'fit_v04.py', 'compare_expanded.py'):
            (self.source/key).write_text(key)
        self.freeze()

    def freeze(self):
        def write(name, keys):
            (self.source/name).write_text(''.join(
                f'{pkg.sha((self.source/key).read_bytes())}  {key}\n' for key in keys))
        write('freeze.sha256', ['controls.py'])
        write('expanded.sha256', ['freeze.sha256', 'compare_expanded.py'])
        write('v04.sha256', ['expanded.sha256', *pkg.CODE, 'compare_v04.py', 'fit_v04.py',
                             pkg.PREFIX+pkg.MODEL, pkg.PREFIX+pkg.CONFIG])
        self.pin()

    def pin(self):
        self.record.write_bytes(pkg.encoded(dict(candidate_sha256=self.digest,
            freeze_sha256=pkg.sha((self.source/'v04.sha256').read_bytes()),
            metrics_sha256=pkg.sha(self.metrics.read_bytes()))))

    def build(self):
        return pkg.build(self.source, self.metrics, self.record, self.output, self.digest)

    def test_suppression(self):
        data = synthetic()
        row = data['independent']['codecs']['28']['v04']
        row['people_with_output'] = 4
        report, _ = pkg.public_reports(data)
        self.assertEqual(report['independent']['43'], {'total': 64, 'suppressed': True})
        self.assertTrue(report['independent']['28']['suppressed'])
        self.assertEqual(report['independent']['avi']['accepted'], 16)
        self.assertNotIn('private-label', json.dumps(report))

    def test_small_complement(self):
        data = synthetic()
        row = data['independent']['codecs']['avi']['v04']
        row.update(accepted=32, coverage=.5, abstentions={'gap': 32})
        report, _ = pkg.public_reports(data)
        self.assertTrue(report['independent']['avi']['suppressed'])

    def test_malformed_metrics(self):
        for key, value in [('accepted', 1), ('coverage', .2), ('mae', float('nan')),
                           ('people_with_output', 1), ('over10', 12)]:
            data = synthetic()
            data['independent']['codecs']['avi']['v04'][key] = value
            with self.assertRaises(ValueError):
                pkg.public_reports(data)
        data = synthetic()
        del data['independent_controls']['shared']
        with self.assertRaises(ValueError):
            pkg.public_reports(data)

    def test_stale_inputs(self):
        for path in [self.source/'controls.py', self.model/'v04.py', self.source/'compare_v04.py',
                     self.source/'expanded.sha256', self.metrics, self.model/pkg.MODEL]:
            old = path.read_bytes()
            path.write_bytes(old+b' ')
            with self.assertRaises(ValueError):
                self.build()
            path.write_bytes(old)
        self.digest = '0'*64
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.output.exists())

    def test_wrong_version_and_cleanup(self):
        config = self.model/pkg.CONFIG
        config.write_text(config.read_text().replace('v04', 'v03'))
        self.freeze()
        with self.assertRaisesRegex(ValueError, 'checkpoint'):
            self.build()
        self.assertFalse(self.output.exists())

    def test_existing_and_links(self):
        self.output.mkdir()
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertTrue(self.output.exists())
        (self.model/'v04.py').unlink()
        (self.model/'v04.py').symlink_to(self.source/'v04.py')
        with self.assertRaises(ValueError):
            self.build()

    @patch('package_v04.subprocess.run')
    def test_manifest_and_allowlist(self, run):
        pin = self.build()
        run.assert_called_once()
        self.assertFalse((self.output/'controls.py').exists())
        with self.assertRaises(ValueError):
            pkg.verify(self.output, self.digest, '0'*64)
        extra = self.output/'.hidden'
        extra.write_text('unexpected')
        with self.assertRaises(ValueError):
            pkg.verify(self.output, self.digest, pin)
        extra.unlink()
        (self.output/'metrics.json').write_text('{}')
        with self.assertRaises(ValueError):
            pkg.verify(self.output, self.digest, pin)

    @unittest.skipUnless(os.getenv('PULSE_V04_SOURCE'), 'requires local frozen v04 fit')
    def test_context_offline(self):
        self.source = Path(os.environ['PULSE_V04_SOURCE'])
        self.digest = os.environ['PULSE_V04_SHA256']
        data = synthetic()
        data['first_replay41'] = data['replay41']
        for key in pkg.GROUPS:
            data[key] = data[key]['codecs']
        self.metrics.write_bytes(pkg.encoded(data))
        self.pin()
        with self.assertRaises(ValueError):
            self.build()
        record = pkg.parse(self.record.read_bytes())
        record['context_sha256'] = pkg.sha((self.source/'context.sha256').read_bytes())
        self.record.write_bytes(pkg.encoded(record))
        self.build()
        self.assertEqual(pkg.parse((self.output/pkg.CONFIG).read_bytes())['entrypoint'], pkg.CONTEXT)

    @unittest.skipUnless(os.getenv('PULSE_V04_SOURCE'), 'requires local frozen v04 fit')
    def test_real_offline(self):
        self.source = Path(os.environ['PULSE_V04_SOURCE'])
        self.digest = os.environ['PULSE_V04_SHA256']
        self.pin()
        pin = self.build()
        pkg.verify(self.output, self.digest, pin)
        data = synthetic()
        data['replay_controls']['flat']['v04']['accepted'] = 1
        self.metrics.write_bytes(pkg.encoded(data))
        self.pin()
        self.output = self.base/'wrong-controls'
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            self.build()
        self.assertIn(b'Control drift: replay_controls/flat', failure.exception.stderr)
        self.assertFalse(self.output.exists())
