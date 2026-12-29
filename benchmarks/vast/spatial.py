"""Pinned synthetic spatial patches. Default to read-only preflight."""

import sys
from pathlib import Path

import temporal as supervisor

source = supervisor.here.parents[2] / "v07-blood" / "v07"
pins = {
    "main.blood": "9eccf697ca5673a5bbc3b86b9f178070d41d55f892f6f1e67e46c0288b8bc1a1",
    "build.sh": "e3a11044f7517c09a1b33aa86883d2c61a6eafdfa022dfa4f755de6db92572b8",
    "run.py": "cb2404a38e56ffd2871b5f17926926b46e51b153167e4f5ccd35649931c797e4",
}


def main():
    supervisor.source = source
    supervisor.pins = pins
    supervisor.entrypoint = Path(__file__).resolve()
    supervisor.base = supervisor.here.parents[1] / ".private" / "v07-vast"
    supervisor.prefix = "v07-"
    # The independent guard must run even if the trainer or NumPy disappears.
    if sys.argv[1:2] != ["--guard"]:
        import verify_temporal

        if sys.argv[1:2] == ["--verify"]:
            verify_temporal.verify(Path(sys.argv[2]), source, pins)
            return
        supervisor.payload(source)
        print("Synthetic reference losses", verify_temporal.reference(source, pins)[2])
    supervisor.main()


if __name__ == "__main__":
    main()
