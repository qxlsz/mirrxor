"""Build an explicit synthetic source allowlist in a new directory, locally."""
import hashlib
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
task = here.parents[2] / "blood-benchmark/benchmarks/blood/task.py"
files = {p: (here / p).read_bytes() for p in ("run.py", "main.blood", "build.sh")}
files["task.py"] = task.read_bytes()
if hashlib.sha256(files["task.py"]).hexdigest() != "0691280c662aa6c3fc755f82c3e7aaa78a51bb819cfa5acd55f36d14632d005a":
    raise SystemExit("Review sibling generator before updating its pin")
folder = Path(sys.argv[1])
folder.mkdir(mode=0o700)
for name, data in files.items():
    (folder / name).write_bytes(data)
