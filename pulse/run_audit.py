"""Run in isolation with the pinned audit/ on PYTHONPATH. Private output only."""
import json
import os
from pathlib import Path
import pulse_audit as audit

ROOT = Path('.private/windows')


def read(name):
    return json.loads((ROOT/f'{name}.json').read_text())


if __name__ == '__main__':
    os.umask(0o077)
    seeds = dict(replay23=range(9000, 9100), replay41=range(10000, 10100),
                 independent=range(11000, 11100))
    audit.GROUPS = tuple(seeds)
    for model in ('first', 'offline'):
        report, data = audit.audit_windows(read('prior'), read(model), read('splits'), seeds)
        (ROOT/f'{model}-audit.json').write_text(json.dumps(report, indent=2))
        (ROOT/f'{model}-metrics.json').write_text(json.dumps(data, indent=2))
        print(model, {k: v['status'] for k, v in report['checks'].items()})
