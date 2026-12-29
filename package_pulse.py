"""Build a local model folder from an explicit file list. Never upload."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent / 'pulse'
FILES = """README.md PROTOCOL.md requirements.txt config.json model.safetensors
pulse.py video.py check.py controls.py prepare.py train.py cache.py evaluate.py
stress.py freeze.sha256 results.json controls.json""".split()


def build(dest):
    os.umask(0o077)
    dest.mkdir(parents=True, exist_ok=False)
    lines = []
    for name in FILES:
        source = SOURCE / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(name)
        target = dest / name
        shutil.copyfile(source, target)
        lines.append(f'{hashlib.sha256(target.read_bytes()).hexdigest()}  {name}\n')
    (dest/'SHA256SUMS').write_text(''.join(lines))
    subprocess.run(['shasum', '-a', '256', '-c', 'freeze.sha256'], cwd=dest, check=True)
    subprocess.run([sys.executable, 'check.py'], cwd=dest, check=True,
                   env=dict(os.environ, HF_HUB_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1'))
    if set(p.name for p in dest.iterdir()) != set(FILES) | {'SHA256SUMS'}:
        raise ValueError('Unexpected files in package')


if __name__ == '__main__':
    build(SOURCE.parent / '.private' / 'MirrXor-Pulse')
