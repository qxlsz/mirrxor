"""One line and file format for Watch timing, origin and steady labels. Start with contract.py."""
import pathlib
import sys

# The steady gate and the pulse model live there. Last on the path, because both folders have an evaluate.py.
sys.path.append(str(pathlib.Path(__file__).resolve().parents[2] / "support"))
