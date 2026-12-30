"""Score a finished trial again from its frozen files and compare every row. Fits nothing.

    python v11/recheck.py <trial work directory>      (PYTHONPATH=pulse:v07:v11, private checkout)
"""
import json
from pathlib import Path
import shutil
import sys
import tempfile

import adapter
import data


def main():
    work = Path(sys.argv[1]).resolve()
    commit = json.loads((work/'freeze.json').read_text())['commit']
    with tempfile.TemporaryDirectory(dir=work.parent) as folder:
        copy = Path(folder)
        for name in ('checkpoints', 'diagnostic'):
            shutil.copytree(work/name, copy/name)
        shutil.copy(work/'freeze.json', copy)
        adapter.evaluate(copy, list(data.rows()), commit)
        same = {n: (copy/n).read_bytes() == (work/n).read_bytes() for n in ('pairs.json', 'detail.json')}
    print(json.dumps(same))
    return 0 if all(same.values()) else 1


if __name__ == '__main__':
    sys.exit(main())
